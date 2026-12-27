#!/usr/bin/env python3
"""Test van de OS-fouten in BugOS Instellingen (U001 en verder): schrijven we de juiste dingen weg,
en lezen we de uitvoer goed, ook als de computer een andere taal spreekt?

Er verandert niets aan je computer: de opdrachten worden opgevangen (bi.draai vervangen) of draaien
met nep-programma's in een tijdelijke map.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_os_settings.py
"""

from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import json
import os
import pwd
import re
import resource
import shutil
import struct
import subprocess
import sys
import threading
import time
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-os-settings-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="nl_NL.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

import bugos_config as bi  # noqa: E402
import fake_kconfig  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def vang(functie, *args, antwoord=lambda cmd: (0, "")):
    """Roep functie aan zonder voorbeeldstand, en geef de opdrachten die ze wilde draaien."""
    oud = (bi.VOORBEELD, bi.draai, shutil.which)
    opdrachten: list = []
    bi.VOORBEELD = False
    bi.draai = lambda *cmd, **kw: (opdrachten.append(cmd), antwoord(cmd))[1]
    shutil.which = lambda naam, *a, **k: "/usr/bin/" + naam
    try:
        uit = functie(*args)
    finally:
        bi.VOORBEELD, bi.draai, shutil.which = oud
    return opdrachten, uit


def kde_sleutels(opdrachten) -> dict:
    """{(groep/groep, sleutel): waarde} uit de kwriteconfig6-opdrachten."""
    uit = {}
    for c in opdrachten:
        if c[0] != "kwriteconfig6":
            continue
        groepen = [c[i + 1] for i, x in enumerate(c) if x == "--group"]
        sleutel = c[c.index("--key") + 1]
        uit[("/".join(groepen), sleutel)] = c[-1]
    return uit


# U001: scherm uit 'Nooit' moet ook echt nooit zijn (TurnOffDisplayWhenIdle=false), en niet meteen dimmen.
opdr, _ = vang(bi.zet_scherm_uit_na, 0)
s = kde_sleutels(opdr)
klopt(s.get(("AC/Display", "TurnOffDisplayWhenIdle")) == "false" and s.get(("AC/Display", "DimDisplayWhenIdle")) == "false",
      "U001: scherm uit 'nooit' zet uitzetten en dimmen echt uit")
# U461: de deksel en de aan/uit-knop gelden aan de lader én op de accu (geen 'tijden van nu').
opdr461, _ = vang(bi.zet_deksel, bi.KNOP_NIETS)
s461 = kde_sleutels(opdr461)
klopt(all(s461.get((f"{p}/SuspendAndShutdown", "LidAction")) == str(bi.KNOP_NIETS) for p in bi.PROFIELGROEPEN),
      f"U461: 'als je de laptop dichtklapt' geldt ook op de accu ({s461})")
# U454: alleen de stand die nu geldt (hier: aan de lader); de accutijden van KDE blijven.
klopt(not any(k[0].startswith(("Battery/", "LowBattery/")) for k in s),
      f"U454: scherm uit kiezen aan de lader laat de accutijden staan ({sorted(k for k in s if not k[0].startswith('AC/'))})")
opdr, _ = vang(bi.zet_scherm_uit_na, 600)
s = kde_sleutels(opdr)
klopt(s.get(("AC/Display", "TurnOffDisplayWhenIdle")) == "true" and s.get(("AC/Display", "DimDisplayWhenIdle")) == "true"
      and s.get(("AC/Display", "TurnOffDisplayIdleTimeoutSec")) == "--delete",   # KDE's eigen 10 min: weer de standaard (U454)
      "U001: scherm uit na 10 minuten zet het weer aan")
_, na = vang(bi.scherm_uit_na, antwoord=lambda c: (0, "false" if "TurnOffDisplayWhenIdle" in c else "30"))
klopt(na == 0, "U001: staat uitzetten uit, dan leest Instellingen 'nooit'")
_, na = vang(bi.scherm_uit_na, antwoord=lambda c: (0, "true" if "TurnOffDisplayWhenIdle" in c else "300"))
klopt(na == 300, "U001: staat uitzetten aan, dan de tijd")
opdr, na = vang(bi.scherm_uit_na, antwoord=lambda c: (0, "true" if "WhenIdle" in c else "0"))
s = kde_sleutels(opdr)
klopt(na == 0 and s.get(("AC/Display", "TurnOffDisplayWhenIdle")) == "false",
      "U001: 'nooit' van een oudere BugOS (tijd 0, uitzetten nog aan) wordt bij het lezen goed gezet")

# B482: nothing chosen yet: Power says what KDE does by itself (PowerDevil's ProfileDefaults). It does not put a virtual machine to
# sleep, nor a PC that cannot sleep; there closing the lid turns the screen off. What you chose counts everywhere.
def _sleeps(virtual, can, **chosen):
    def answer(c):
        for word, value in (("Virtualization", virtual), ("CanSuspend", can)):
            if word in c:
                return (1, "") if value is None else (0, f's "{value}"\n')
        return 0, chosen.get(c[c.index("--key") + 1], c[-1]) if "--key" in c else ""
    return [vang(f, antwoord=answer)[1] for f in (bi.slaap_na, bi.deksel, bi.can_sleep)]


_got482 = {name: _sleeps(*state, **chosen) for name, state, chosen in (
    ("a PC", ("", "yes"), {}), ("a virtual machine", ("kvm", "yes"), {}), ("cannot sleep", ("", "na"), {}), ("may not sleep", ("", "no"), {}),
    ("a virtual machine that cannot", ("kvm", "na"), {}), ("a program holds sleep back", ("", "inhibitor-blocked"), {}),
    ("no answer", (None, None), {}), ("chosen in a virtual machine", ("kvm", "yes"), {"AutoSuspendAction": "1", "LidAction": "1"}))}
klopt(_got482 == {
    "a PC": [900, bi.KNOP_SLAPEN, True], "a virtual machine": [0, bi.KNOP_NIETS, True], "cannot sleep": [0, bi.KNOP_SCHERM_UIT, False],
    "may not sleep": [0, bi.KNOP_SCHERM_UIT, False], "a virtual machine that cannot": [0, bi.KNOP_NIETS, False],
    "a program holds sleep back": [900, bi.KNOP_SLAPEN, True], "no answer": [900, bi.KNOP_SLAPEN, True],
    "chosen in a virtual machine": [900, bi.KNOP_SLAPEN, True]},
    f"B482: Sleep and the lid as KDE does it where nothing was chosen, also in a virtual machine and on a PC that cannot sleep ({_got482})")

# U336: licht/donker zegt of het lukte (niet altijd 'Klaar'). U338: een wifi-netwerk vergeten. U335: een eigen
# achtergrondfoto wordt gekopieerd (van een stick verdween hij anders).
_, _ok = vang(bi.zet_donker, True, antwoord=lambda c: (1, ""))
opdr, _ = vang(bi.vergeet_netwerk, "Thuis wifi")
klopt(_ok is False and ("nmcli", "connection", "delete", "id", "Thuis wifi") in opdr,
      f"U336/U338: mislukt licht/donker zegt 'mislukt'; 'Vergeten' gooit het opgeslagen netwerk weg ({opdr})")
def _nm(c):
    if c[-1] == "show" and "UUID,TYPE" in c:
        return 0, "1234-abcd:802-11-wireless\n5678-ef01:802-11-wireless\n9999-0000:802-11-wireless\nkabel-1:802-3-ethernet\n"
    if "802-11-wireless.ssid" in c:
        return 0, {"1234-abcd": "Thuis", "5678-ef01": "Thuis", "9999-0000": "Thuis Ouders"}[c[-1]] + "\n"
    return 0, ""


# U366: een netwerknaam met ':' (nmcli schrijft 'Cafe\:Gast') wordt ook gevonden.
opdr2, _ = vang(bi.vergeet_netwerk, "Cafe:Gast", antwoord=lambda c: (0, "aaaa:802-11-wireless\n") if (c[-1] == "show" and "UUID,TYPE" in c)
                 else ((0, "Cafe\\:Gast\n") if "802-11-wireless.ssid" in c else (0, "")))
klopt(("nmcli", "connection", "delete", "uuid", "aaaa") in opdr2,
      f"U366: 'Vergeten' vindt ook een netwerk met een ':' in de naam ({opdr2[-1:]})")
opdr, _ = vang(bi.vergeet_netwerk, "Thuis", antwoord=_nm)
_weg = [c[-1] for c in opdr if c[:3] == ("nmcli", "connection", "delete")]
klopt(_weg == ["1234-abcd", "5678-ef01"],
      f"U345/U357: 'Vergeten' gooit elk profiel van dit netwerk weg ('Thuis' en 'Thuis 1'), niet 'Thuis Ouders' ({_weg})")
_stick = Path(tempfile.mkdtemp(prefix="bugos-stick-"))


def _photo(path: Path, colour: str = "orange") -> bytes:
    """A small real picture: a file that is not one is refused (B283)."""
    from PySide6.QtGui import QColor, QImage
    img = QImage(64, 36, QImage.Format.Format_RGB32)
    img.fill(QColor(colour))
    img.save(str(path), "JPG")
    return path.read_bytes()


_photo(_stick / "vakantie.jpg")
_oud_data = os.environ.get("XDG_DATA_HOME")
_data = Path(tempfile.mkdtemp(prefix="bugos-data-"))
os.environ["XDG_DATA_HOME"] = str(_data)
opdr, _ = vang(bi.zet_achtergrond, str(_stick / "vakantie.jpg"))
_eigen = _data / "wallpapers" / "bugos-eigen"
_kopie = next(iter(sorted(_eigen.glob("vakantie*.jpg"))), None)
klopt(_kopie is not None and any(c[0] == "plasma-apply-wallpaperimage" and c[1] == str(_kopie) for c in opdr),
      f"U335: een eigen foto (van een stick) wordt eerst gekopieerd, zodat de achtergrond blijft ({opdr})")
# U343: een andere foto met dezelfde naam krijgt een nieuwe plek (anders ziet Plasma geen verandering); de oude gaat weg.
(_stick / "ander").mkdir()
_photo(_stick / "ander" / "vakantie.jpg", "teal")
import time as _tm  # noqa: E402
_tm.sleep(1.1)
opdr2, _ = vang(bi.zet_achtergrond, str(_stick / "ander" / "vakantie.jpg"))
_nu = sorted(_eigen.iterdir())
klopt(len(_nu) == 1 and opdr2 and opdr2[-1][1] == str(_nu[0]) and str(_nu[0]) != str(_kopie),
      f"U343: een andere foto met dezelfde naam wordt echt de nieuwe achtergrond ({[p.name for p in _nu]})")
# B391: a photo with a long name is copied too (its name got longer than the 255 bytes a name can have).
_long = _photo(_stick / ("n" * 251 + ".jpg"), "navy")
opdr2, _ = vang(bi.zet_achtergrond, str(_stick / ("n" * 251 + ".jpg")))
klopt([p.read_bytes() for p in _eigen.iterdir()] == [_long] and opdr2[-1][1].startswith(str(_eigen)),
      f"B391: a photo with a name of 255 bytes is copied as well, and stays when the stick is out ({opdr2[-1][1][:60]})")
# B283: a web page saved as a photo, an empty file, a download that broke off and a picture that is too big for the desktop
# (Qt's limit there is 256 MB; Photos, which sets the background too, reads more) give an empty desktop: refused, and the
# photo that you have stays.
from PySide6.QtGui import QImage as _QImage, QImageReader as _QImageReader  # noqa: E402
_chosen = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "achtergrond"
_kept, _choice = sorted(_eigen.iterdir()), _chosen.read_text()
(_stick / "party.jpg").write_text("<html><title>Sign in to see this photo</title></html>")
(_stick / "empty.jpg").touch()
_QImage(800, 450, _QImage.Format.Format_RGB32).save(str(_stick / "whole.png"))
(_stick / "half.png").write_bytes((_stick / "whole.png").read_bytes()[:-60])


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


_side, _z = 16400, zlib.compressobj(1)
_rows = b"".join(_z.compress(bytes(_side + 1)) for _ in range(_side)) + _z.flush()
(_stick / "big.png").write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", _side, _side, 8, 0, 0, 0, 0))
                                 + _chunk(b"IDAT", _rows) + _chunk(b"IEND", b""))
_limit = _QImageReader.allocationLimit()
_QImageReader.setAllocationLimit(1024)   # as in Photos
_said = {n: vang(bi.zet_achtergrond, str(_stick / n)) for n in ("party.jpg", "empty.jpg", "half.png", "big.png")}
_QImageReader.setAllocationLimit(_limit)
klopt(all(v == ([], False) for v in _said.values()) and sorted(_eigen.iterdir()) == _kept
      and _chosen.read_text() == _choice,
      f"B283: a file that the desktop cannot show is refused, and the photo that was your background stays ({_said})")
# B637: an SVG becomes a PNG, large enough for every screen: then it is drawn only once. One that asks for hours of work is refused in
# time, and so is a photo that is really an SVG, or a PNG that unpacks to gigabytes.
import bugos_pictures as _pictures  # noqa: E402
import hostile_pictures as _hostile  # noqa: E402
_kept, _choice, _read = sorted(_eigen.iterdir()), _chosen.read_text(), _pictures.read
_pictures.read = lambda *a, **k: _read(*a, **{**k, "limit": 1})
for _n, _d in (("hours.svg", _hostile.svg()), ("really-svg.jpg", _hostile.svg(1)), ("gigabytes.png", _hostile.png()), ("good.svg", _hostile.svg(1))):
    (_stick / _n).write_bytes(_d)
_start = time.monotonic()
_said = {n: vang(bi.zet_achtergrond, str(_stick / n)) for n in ("hours.svg", "really-svg.jpg", "gigabytes.png")}
_took, _pictures.read = time.monotonic() - _start, _read
klopt(all(v == ([], False) for v in _said.values()) and _took < 8 and _pictures.LIMIT <= 10 and sorted(_eigen.iterdir()) == _kept
      and _chosen.read_text() == _choice, f"B637: a picture that asks for hours or gigabytes is refused in time, and your background stays ({_took:.1f} s, {_said})")
_limits = resource.getrlimit(resource.RLIMIT_FSIZE)
resource.setrlimit(resource.RLIMIT_FSIZE, (1000, _limits[1]))   # (as on a full disk: Qt does not say so)
_said = vang(bi.zet_achtergrond, str(_stick / "good.svg"))
resource.setrlimit(resource.RLIMIT_FSIZE, _limits)
klopt(_said == ([], False) and sorted(_eigen.iterdir()) == _kept, f"B637: nor does a full disk take your background away ({_said})")
opdr2, _said = vang(bi.zet_achtergrond, str(_stick / "good.svg"))
_nu = sorted(_eigen.iterdir())
_drawn = _QImage(str(_nu[0]))
klopt(_said and len(_nu) == 1 and re.fullmatch(r"good-\d+\.png", _nu[0].name) and opdr2[-1][1] == str(_nu[0]) == _chosen.read_text().strip()
      and _drawn.size().toTuple() == (3840, 3840) and _drawn.pixelColor(1900, 1900).name() == "#ff0000" and _drawn.pixelColor(1940, 1940).alpha() == 0,
      f"B637: an SVG can be your background: the desktop gets its pixels ({_nu}, {_drawn.size().toTuple()}, {opdr2})")
# U356: de huidige eigen foto via een andere weg (een symlink, zoals /home -> /var/home) nog eens kiezen: hij blijft.
_echt = Path(tempfile.mkdtemp(prefix="bugos-echt-"))
(_echt / "wallpapers" / "bugos-eigen").mkdir(parents=True)
_photo(_echt / "wallpapers" / "bugos-eigen" / "nu-1.jpg")
_link = Path(tempfile.mkdtemp(prefix="bugos-link-")) / "data"
_link.symlink_to(_echt)
os.environ["XDG_DATA_HOME"] = str(_echt)
vang(bi.zet_achtergrond, str(_link / "wallpapers" / "bugos-eigen" / "nu-1.jpg"))
klopt((_echt / "wallpapers" / "bugos-eigen" / "nu-1.jpg").exists(),
      "U356: de huidige eigen foto via een andere weg nog eens kiezen gooit hem niet weg")
# Fase 2 van de eigen schil (docs/STANDALONE.md): de keuze staat ook in ~/.config/bugos/achtergrond, en in de
# proefsessie (BUGOS_SCHIL=1, geen Plasma) is dat genoeg: dan geen plasma-apply-wallpaperimage.
_conf = Path(tempfile.mkdtemp(prefix="bugos-conf-"))
_oud_conf = os.environ.get("XDG_CONFIG_HOME")
os.environ["XDG_CONFIG_HOME"] = str(_conf)
opdr3, _ = vang(bi.zet_achtergrond, "/usr/share/wallpapers/bugos")
klopt((_conf / "bugos" / "achtergrond").read_text().strip() == "/usr/share/wallpapers/bugos"
      and any(c[0] == "plasma-apply-wallpaperimage" for c in opdr3),
      "schil: de achtergrond staat ook in ~/.config/bugos/achtergrond (en Plasma krijgt hem gewoon)")
os.environ["BUGOS_SCHIL"] = "1"
opdr4, gelukt4 = vang(bi.zet_achtergrond, "/usr/share/wallpapers/bugos/contents/images/3840x2160.jpg")
os.environ.pop("BUGOS_SCHIL", None)
klopt(not any(c[0] == "plasma-apply-wallpaperimage" for c in opdr4)
      and (_conf / "bugos" / "achtergrond").read_text().strip().endswith("3840x2160.jpg"),
      f"schil: in de proefsessie zonder Plasma alleen het bestand ({opdr4})")


# B284: which background is in use, for the mark in Settings: what the BugOS desktop reads itself, or KDE's own choice on
# the classic desktop (there you can also change it outside BugOS).
def _in_use(shell: str, kept: str, kde: str = "") -> str:
    os.environ["BUGOS_SCHIL"] = shell
    (_conf / "bugos" / "achtergrond").write_text(kept)
    (_conf / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
        f"[Containments][1][Wallpaper][org.kde.image][General]\nImage={kde}\n")
    try:
        return vang(bi.background_in_use)[1]
    finally:
        os.environ.pop("BUGOS_SCHIL", None)


_own, _package = str(_stick / "whole.png"), "/usr/share/wallpapers/bugos"
_now = [_in_use("1", _own + "\n"), _in_use("1", ""), _in_use("1", "/gone/photo.jpg\n"), _in_use("1", "", "file://" + _own),
        _in_use("", "", f"file://{_package}/"), _in_use("", _package, "file://" + _own.replace("whole", "%77hole"))]
klopt(_now == [_own, _package, _package, _package, _package, _own],
      f"B284: the background in use: your choice, else BugOS's own; on the classic desktop what KDE has ({_now})")
if _oud_conf is None:
    os.environ.pop("XDG_CONFIG_HOME", None)
else:
    os.environ["XDG_CONFIG_HOME"] = _oud_conf
if _oud_data is None:
    os.environ.pop("XDG_DATA_HOME", None)
else:
    os.environ["XDG_DATA_HOME"] = _oud_data

# U235: een laptop op de accu: Instellingen toont de accu-tijden (KDE: 5 min scherm uit), niet die van de lader.
_sys235 = Path(tempfile.mkdtemp(prefix="bugos-sys-"))
(_sys235 / "class" / "power_supply" / "BAT0").mkdir(parents=True)
for _b, _w in (("type", "Battery"), ("capacity", "60"), ("status", "Discharging")):
    (_sys235 / "class" / "power_supply" / "BAT0" / _b).write_text(_w + "\n")
_oud_sys = os.environ.get("BUGOS_SYS")
os.environ["BUGOS_SYS"] = str(_sys235)
opdr, na = vang(bi.scherm_uit_na, antwoord=lambda c: (0, "true" if "WhenIdle" in c else c[-1]))
if _oud_sys is None:
    os.environ.pop("BUGOS_SYS", None)
else:
    os.environ["BUGOS_SYS"] = _oud_sys
klopt(na == 300 and any("Battery" in c for c in opdr),
      f"U235: op de accu toont Instellingen de accu-tijd (KDE: 5 minuten), niet die van de lader ({na})")
# U399: twee batterijen (ThinkPad), stekker eruit: BAT0 'Not charging', BAT1 'Discharging': op de accu, samen geteld.
_sys399 = Path(tempfile.mkdtemp(prefix="bugos-sys-"))
for _n, _w in (("AC", {"type": "Mains", "online": "0"}),
               ("BAT0", {"type": "Battery", "capacity": "90", "status": "Not charging", "energy_now": "18000000", "energy_full": "20000000"}),
               ("BAT1", {"type": "Battery", "capacity": "40", "status": "Discharging", "energy_now": "8000000", "energy_full": "20000000"})):
    (_sys399 / "class" / "power_supply" / _n).mkdir(parents=True)
    for _k, _v in _w.items():
        (_sys399 / "class" / "power_supply" / _n / _k).write_text(_v + "\n")
_oud399 = os.environ.get("BUGOS_SYS")
os.environ["BUGOS_SYS"] = str(_sys399)
_vb, bi.VOORBEELD = bi.VOORBEELD, False
_b399, _p399 = bi.batterij(), __import__("bugos_config_scherm")._profiel()
bi.VOORBEELD = _vb
if _oud399 is None:
    os.environ.pop("BUGOS_SYS", None)
else:
    os.environ["BUGOS_SYS"] = _oud399
klopt(_b399 is not None and _b399.procent == 65 and not _b399.aan_lader and _p399 == "Battery",
      f"U399: twee batterijen zonder lader: 65% samen, 'op de accu', accu-tijden ({_b399}, {_p399})")
# U405: alleen via USB-C geladen (type USB online), de oude AC-ingang offline, laadgrens 80% ('Not charging'): aan de lader.
_sys404 = Path(tempfile.mkdtemp(prefix="bugos-sys-"))
for _n, _w in (("AC", {"type": "Mains", "online": "0"}), ("ucsi-source-psy-USBC000:001", {"type": "USB", "online": "1"}),
               ("BAT0", {"type": "Battery", "capacity": "80", "status": "Not charging"})):
    (_sys404 / "class" / "power_supply" / _n).mkdir(parents=True)
    for _k, _v in _w.items():
        (_sys404 / "class" / "power_supply" / _n / _k).write_text(_v + "\n")
_oud404 = os.environ.get("BUGOS_SYS")
os.environ["BUGOS_SYS"] = str(_sys404)
_vb, bi.VOORBEELD = bi.VOORBEELD, False
_b404, _p404 = bi.batterij(), __import__("bugos_config_scherm")._profiel()
bi.VOORBEELD = _vb
if _oud404 is None:
    os.environ.pop("BUGOS_SYS", None)
else:
    os.environ["BUGOS_SYS"] = _oud404
klopt(_b404 is not None and _b404.aan_lader and _p404 == "AC",
      f"U405: laden via USB-C telt als 'aan de lader' ({_b404}, {_p404})")
# U243: met de lader erin (de accu zegt 'Unknown' door een laadgrens) gelden de tijden van de lader; en 10 min slapen
# (KDE op de accu) staat als keuze in Instellingen.
(_sys235 / "class" / "power_supply" / "BAT0" / "status").write_text("Unknown\n")
(_sys235 / "class" / "power_supply" / "AC").mkdir()
(_sys235 / "class" / "power_supply" / "AC" / "type").write_text("Mains\n")
(_sys235 / "class" / "power_supply" / "AC" / "online").write_text("1\n")
os.environ["BUGOS_SYS"] = str(_sys235)
_pr = bi._profiel() if hasattr(bi, "_profiel") else __import__("bugos_config_scherm")._profiel()
if _oud_sys is None:
    os.environ.pop("BUGOS_SYS", None)
else:
    os.environ["BUGOS_SYS"] = _oud_sys
klopt(_pr == "AC", f"U243: lader erin (accu 'Unknown'): de tijden van de lader ({_pr})")

# B265: the Battery line says the same as the times: with the charger in it is never 'on battery'. And a battery that holds a
# little more than its own 'full' (the kernel does not stop at 100) is 100 %, alone and together with a second one.
_supply = _sys235 / "class" / "power_supply"
os.environ["BUGOS_SYS"] = str(_sys235)
for _what, _charger, _batteries, _expected in (
        ("'Unknown', charger in", 1, [("Unknown", 80, 40, 50)], (80, "plugged in")),
        ("'Unknown', charger out", 0, [("Unknown", 80, 40, 50)], (80, "on battery")),
        ("'Unknown', no charger known", None, [("Unknown", 80, 40, 50)], (80, "on battery")),
        ("a charger that is too weak", 1, [("Discharging", 60, 30, 50)], (60, "plugged in")),
        ("on battery", 0, [("Discharging", 60, 30, 50)], (60, "on battery")),
        ("charging", 1, [("Charging", 60, 30, 50)], (60, "charging")),
        ("full, a little above 'full'", 1, [("Full", 104, 52, 50)], (100, "full")),
        ("at the limit, no charger known", None, [("Not charging", 80, 40, 50)], (80, "plugged in")),
        ("two batteries above 'full'", 1, [("Full", 100, 52, 50), ("Not charging", 100, 26, 20)], (100, "plugged in")),
        ("two batteries, one empties, charger in", 1, [("Not charging", 90, 18, 20), ("Discharging", 50, 10, 20)], (70, "plugged in")),
        ("two batteries, one empties, charger out", 0, [("Not charging", 90, 18, 20), ("Discharging", 50, 10, 20)], (70, "on battery"))):
    shutil.rmtree(_supply)
    for _i, (_status, _capacity, _now, _full) in enumerate(_batteries):
        (_supply / f"BAT{_i}").mkdir(parents=True)
        for _k, _v in (("type", "Battery"), ("status", _status), ("capacity", _capacity), ("energy_now", _now), ("energy_full", _full)):
            (_supply / f"BAT{_i}" / _k).write_text(f"{_v}\n")
    if _charger is not None:
        (_supply / "AC").mkdir()
        (_supply / "AC" / "type").write_text("Mains\n")
        (_supply / "AC" / "online").write_text(f"{_charger}\n")
    _b = vang(bi.batterij)[1]
    _state = "charging" if _b.laadt else "full" if _b.vol else "plugged in" if _b.aan_lader else "on battery"
    _times = vang(bi.tijden_profiel)[1]
    klopt((_b.procent, _state) == _expected and (_state != "on battery" or _charger is None or _times == "Battery"),
          f"B265: {_what}: {_expected[0]}% · {_expected[1]} ({_b.procent}% · {_state}, times of {_times})")
if _oud_sys is None:
    os.environ.pop("BUGOS_SYS", None)
else:
    os.environ["BUGOS_SYS"] = _oud_sys


# U061: Instellingen vraagt BlueZ niets op een computer zonder bluetooth (geen 5 s wachten per vraag).
_BLUEZ = ('{"data": [{"/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": {"type": "b", "data": true}}}}]}')
_sys = Path(tempfile.mkdtemp(prefix="bugos-sys-"))
os.environ["BUGOS_SYS"] = str(_sys)
opdr, aan = vang(bi.bt_aan)
opdr2, lijst = vang(bi.bt_apparaten)
klopt(aan is False and lijst == [] and opdr + opdr2 == [],
      "U061: geen bluetooth-hardware: bluetooth 'uit', geen apparaten, en BlueZ niet gevraagd")
(_sys / "class" / "bluetooth" / "hci0").mkdir(parents=True)
opdr, aan = vang(bi.bt_aan, antwoord=lambda c: (0, _BLUEZ))
klopt(aan is True and any("org.bluez" in c for c in opdr), "U061: met bluetooth-hardware wordt BlueZ wel gevraagd")
del os.environ["BUGOS_SYS"]


# U063: de namen van de achtergronden staan ook in het Engels (en niet altijd "Stip (licht)").
import bugos_config_scherm as _bcs  # noqa: E402
_bron = (ROOT / "system_files" / "usr" / "lib" / "bugos" / "python" / "bugos_config_scherm.py").read_text(encoding="utf-8")
klopt('t("Stip (licht)", "Dot (light)")' in _bron and 't("Stip (donker)", "Dot (dark)")' in _bron,
      "U063: de achtergrondnamen worden vertaald (Dot (light) / Dot (dark))")
os.environ["BUGOS_ACHTERGRONDEN"] = str(ROOT / "system_files/usr/share/wallpapers/bugos/contents")
_lijst = bi.bugos_achtergronden()
del os.environ["BUGOS_ACHTERGRONDEN"]
klopt(_lijst and Path(_lijst[0][1]).is_dir() and (Path(_lijst[0][1]) / "metadata.json").exists() and len(_lijst) == 3,
      f"U131: eerst de BugOS-achtergrond die meewisselt met licht en donker (het hele pakket) ({[n for n, _p in _lijst]})")


# U002: inloggen zonder wachtwoord op Fedora 44 (Plasma Login); SDDM alleen als Plasma Login er niet is.
def login_hulpje(wortel: Path) -> Path:
    """bugos-login, maar met /etc en /usr/lib/plasmalogin in een tijdelijke map, en 'id -u' zegt 0 (beheerder)."""
    (wortel / "bin").mkdir(parents=True, exist_ok=True)
    tekst = (BIN / "bugos-login").read_text(encoding="utf-8")
    tekst = tekst.replace("/usr/lib/plasmalogin", f"{wortel}/usr/lib/plasmalogin").replace("/etc/", f"{wortel}/etc/")
    # Of SDDM er ook staat, bepaalt de test zelf (in het image staat het er echt, voor de proef met het inlogscherm).
    tekst = tekst.replace("/usr/bin/sddm", f"{wortel}/usr/bin/sddm")
    (wortel / "login").write_text(tekst, encoding="utf-8")
    nep_id = wortel / "bin" / "id"
    # 'id -u' (wie ben ik): 0; 'id -u <naam>' (de gebruiker die vanzelf inlogt): een gewone gebruiker (U247)
    nep_id.write_text('#!/usr/bin/bash\nif [ "$1" = -u ] && [ -z "${2:-}" ]; then echo 0; '
                      'elif [ "$1" = -u ]; then echo 1000; else exec /usr/bin/id "$@"; fi\n')
    nep_id.chmod(0o755)
    return wortel / "login"


def login(wortel: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(wortel / "login"), *args], capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{wortel}/bin:{os.environ['PATH']}"})


ik = pwd.getpwuid(os.getuid()).pw_name
wortel = TMP / "login-pl"
login_hulpje(wortel)
(wortel / "usr" / "lib" / "plasmalogin").mkdir(parents=True)
r = login(wortel, "aan", ik)
pl = wortel / "etc" / "plasmalogin.conf.d" / "50-bugos-login.conf"
klopt(r.returncode == 0 and pl.is_file() and f"User={ik}" in pl.read_text() and "[Autologin]" in pl.read_text()
      and not (wortel / "etc" / "sddm.conf.d").exists(),
      "U002: met Plasma Login komt 'zonder wachtwoord' in /etc/plasmalogin.conf.d")
klopt(login(wortel, "status", ik).stdout.strip() == "aan", "U002: status leest Plasma Login")
# Staat SDDM er ook (de proef met het BugOS-inlogscherm), dan daar hetzelfde: zo blijft het werken na een wissel.
(wortel / "usr" / "bin").mkdir(parents=True)
(wortel / "usr" / "bin" / "sddm").write_text("#!/usr/bin/bash\n")
(wortel / "usr" / "bin" / "sddm").chmod(0o755)
r = login(wortel, "aan", ik)
sd = wortel / "etc" / "sddm.conf.d" / "50-bugos-login.conf"
klopt(r.returncode == 0 and sd.is_file() and sd.read_text() == pl.read_text(),
      "U002: staat SDDM er ook, dan daar hetzelfde (wisselen van inlogscherm houdt het aan)")
r = login(wortel, "uit", ik)
klopt(r.returncode == 0 and not pl.exists() and not sd.exists() and login(wortel, "status", ik).stdout.strip() == "uit",
      "U002: weer uit haalt het bestand weg (bij allebei)")
wortel = TMP / "login-sddm"
login_hulpje(wortel)
r = login(wortel, "aan", ik)
klopt(r.returncode == 0 and (wortel / "etc" / "sddm.conf.d" / "50-bugos-login.conf").is_file()
      and login(wortel, "status", ik).stdout.strip() == "aan", "U002: zonder Plasma Login nog steeds via SDDM")
# Een geldige inlognaam met een punt (jan.jansen) mag; rare namen niet. Of hij bestaat checkt 'id'.
regel = next(r for r in (BIN / "bugos-login").read_text().splitlines() if "=~" in r)
patroon = re.search(r"\^\S*\$", regel).group(0)
klopt(re.fullmatch(patroon, "jan.jansen") and re.fullmatch(patroon, "bugie")
      and not re.fullmatch(patroon, "-root") and not re.fullmatch(patroon, ".x") and not re.fullmatch(patroon, "a b")
      and not re.fullmatch(patroon, "a;rm"), "U002: inlognaam jan.jansen mag, rare namen niet")
klopt(login(TMP / "login-sddm", "status", "bestaat.niet.echt").returncode == 2, "U002: een naam die niet bestaat: nee")
# Instellingen leest wat het inlogscherm echt gebruikt.
import bugos_config_account as acc  # noqa: E402
oud = (acc.PLASMALOGIN, acc.PLASMALOGIN_BESTANDEN, acc.SDDM_BESTANDEN, bi.VOORBEELD)
wortel = TMP / "login-lees"
(wortel / "etc" / "plasmalogin.conf.d").mkdir(parents=True)
(wortel / "etc" / "sddm.conf.d").mkdir(parents=True)
(wortel / "etc" / "plasmalogin.conf.d" / "50-bugos-login.conf").write_text(f"[Autologin]\nUser={ik}\nSession=plasma\n")
acc.PLASMALOGIN = str(wortel / "usr" / "lib" / "plasmalogin")
acc.PLASMALOGIN_BESTANDEN = tuple(f"{wortel}{p}" for p in acc.PLASMALOGIN_BESTANDEN)
acc.SDDM_BESTANDEN = tuple(f"{wortel}{p}" for p in acc.SDDM_BESTANDEN)
bi.VOORBEELD = False
zonder_pl = bi.gebruiker().auto_inloggen
# B161: SDDM reads the folder in the order of the names, and /etc/sddm.conf last (ConfigReader.cpp).
(wortel / "etc" / "sddm.conf.d" / "50-bugos-login.conf").write_text(f"[Autologin]\nUser={ik}\nSession=plasma\n")
_order = [bi.gebruiker().auto_inloggen]
(wortel / "etc" / "sddm.conf").write_text("[Autologin]\nUser=\n")
_order.append(bi.gebruiker().auto_inloggen)
klopt(_order == [True, False], f"sign-in: /etc/sddm.conf counts more than the files in its folder ({_order})")
Path(acc.PLASMALOGIN).mkdir(parents=True)
met_pl = bi.gebruiker().auto_inloggen
acc.PLASMALOGIN, acc.PLASMALOGIN_BESTANDEN, acc.SDDM_BESTANDEN, bi.VOORBEELD = oud
klopt(met_pl and not zonder_pl, "U002: Instellingen leest Plasma Login als dat er is (en anders SDDM)")


# U008: uitvoer lezen we in het Engels, ook als jij Nederlands of Duits hebt (nep-nmcli en nep-lpstat praten
# Nederlands/Duits, net als de echte, tenzij LC_ALL=C.UTF-8; nmcli -t vertaalt nooit).
nep = TMP / "nep-bin"
nep.mkdir()
for naam, tekst in {
    "nmcli": 'case "$*" in *TYPE*device*) echo wifi; exit;; esac\n'
             'if [ "$1" = -t ] || [ "$LC_ALL" = C.UTF-8 ]; then echo enabled; else echo ingeschakeld; fi',
    "lpstat": 'if [ "$LC_ALL" != C.UTF-8 ]; then d=Drucker; i="ist im Leerlauf"; else d=printer; i="is idle"; fi\n'
              'case "$1" in -d) echo "system default destination: HP";; *) printf "%s HP %s.  enabled since Mon\\n" '
              '"$d" "$i";; esac',
    "bluetoothctl": 'echo "Controller AA"; printf "\\tPowered: yes\\n"',
    "bugos-taal": 'echo "${LC_ALL:-leeg}"',
}.items():
    (nep / naam).write_text(f"#!/usr/bin/bash\n{tekst}\n")
    (nep / naam).chmod(0o755)
oud_pad = os.environ["PATH"]
os.environ.update(PATH=f"{nep}:{oud_pad}", LC_ALL="nl_NL.UTF-8", LANGUAGE="nl")
bi.VOORBEELD = False
klopt(bi.wifi_aan(), "U008: Instellingen ziet wifi aan, ook in het Nederlands")
klopt([p.naam for p in bi.printers()] == ["HP"], "U008: printers verschijnen, ook als CUPS Duits praat")
klopt(bi.draai("bugos-taal")[1].strip() == "nl_NL.UTF-8", "U008: onze eigen bugos-hulpjes houden je taal (meldingen)")
bi.VOORBEELD = True
lader = importlib.machinery.SourceFileLoader("startdata", str(BIN / "bugos-start-data"))
spec = importlib.util.spec_from_loader("startdata", lader)
sd = importlib.util.module_from_spec(spec)
lader.exec_module(sd)
klopt(sd.snel_status()["wifi"] is True and sd.tray_status()["wifi"] is True,
      "U008: het snelmenu en het taakbalk-icoontje zien wifi aan, ook in het Nederlands")
klopt(sd.draai("bugos-taal").strip() == "nl_NL.UTF-8", "U008: bugos-start-data laat bugos-hulpjes in je taal")
os.environ["PATH"] = oud_pad
os.environ.pop("LANGUAGE")


# U009, B273: KWin and the other KDE programs that run hear at once that a setting changed (KConfig's change notice). Not
# through 'kwriteconfig6 --notify': that stops right after its notice, which then sometimes never arrives. busctl waits until
# the bus has it.
def _notice(file: str, group: str, key: str) -> tuple:
    return ("busctl", "--user", "emit", file, "org.kde.kconfig.notify", "ConfigChanged", "a{saay}", "1", group, "1",
            str(len(key)), *(str(b) for b in key.encode()))


opdr, _ = vang(bi.zet_nachtlicht, True)
klopt(opdr[:2] == [("kwriteconfig6", "--file", "kwinrc", "--group", "NightColor", "--key", "Active", "true"),
                   _notice("/kwinrc", "NightColor", "Active")],
      f"U009: nachtlicht aan zegt het meteen tegen KWin ({opdr[:2]})")
opdr, _ = vang(bi.kde_schrijf, "powerdevilrc", ["AC", "SuspendAndShutdown"], "AutoSuspendAction", None)
klopt(opdr[:2] == [("kwriteconfig6", "--file", "powerdevilrc", "--group", "AC", "--group", "SuspendAndShutdown", "--key",
                    "AutoSuspendAction", "--delete"), _notice("/powerdevilrc", "AC\x1dSuspendAndShutdown", "AutoSuspendAction")],
      f"B273: a group in a group, and a setting that goes away ({opdr[:2]})")
opdr, _ = vang(bi.kde_schrijf, "plasma-localerc", "Formats", "LANG", "nl_NL.UTF-8")
klopt(opdr[1:2] == [_notice("/plasma_localerc", "Formats", "LANG")], f"B273: a file with a dash: the path KDE listens on ({opdr[1:2]})")
opdr, _ = vang(bi.kde_schrijf, "kwinrc", "NightColor", "Active", "true", antwoord=lambda c: (2, "") if c[0] == "kwriteconfig6" else (0, ""))
klopt([c[0] for c in opdr] == ["kwriteconfig6"], f"B273: nothing written: nothing to tell ({opdr})")
opdr, _ = vang(bi.reset_kde_value, "kdeglobals", "WM", "activeFont")
klopt(opdr[-1] == _notice("/kdeglobals", "WM", "activeFont"), f"B273: back to the system's value: the programs hear that too ({opdr})")

# The scripts have the same in lib.sh: kde_write FILE GROUP KEY VALUE (or --delete).
_fakes = TMP / "b273"
_fakes.mkdir()
for _name in ("kwriteconfig6", "busctl"):
    (_fakes / _name).write_text(f'#!/bin/sh\nprintf "%s|" {_name} "$@" >> "{_fakes}/log"\necho >> "{_fakes}/log"\n[ ! -e "{_fakes}/full" ]\n')
    (_fakes / _name).chmod(0o755)


def _in_bash(*args: str) -> tuple[int, list[tuple]]:
    (_fakes / "log").write_text("")
    r = subprocess.run(["bash", "-c", f'. "{ROOT}/system_files/usr/share/bugos/lib.sh"; kde_write "$@"', "x", *args],
                       env={**os.environ, "PATH": f"{_fakes}:/usr/bin:/bin"}, capture_output=True, text=True, timeout=30)
    return r.returncode, [tuple(x.split("|")[:-1]) for x in (_fakes / "log").read_text().splitlines()]


for _file, _group, _key, _value in (("plasmanotifyrc", "DoNotDisturb", "Until", "2999,12,31,0,0,0"), ("plasma-localerc", "Formats", "LANG", None),
                                    ("kaccessrc", "Mouse Keys", "StickyKeys", "")):
    _python = vang(bi.kde_schrijf, _file, _group, _key, _value)[0][:2]
    _code, _bash = _in_bash(_file, _group, _key, "--delete" if _value is None else _value)
    klopt(_code == 0 and _bash == _python, f"B273: the scripts write and tell exactly the same as Settings ({_bash}, {_python})")
(_fakes / "full").touch()
_code, _bash = _in_bash("kwinrc", "NightColor", "Active", "true")
klopt(_code != 0 and [c[0] for c in _bash] == ["kwriteconfig6"], f"B273: not written: kde_write says so and tells nobody ({_code}, {_bash})")
_lossy = [f"{p.relative_to(ROOT)}:{n}" for p in (ROOT / "system_files").rglob("*") if p.is_file() and p.suffix != ".pyc"
          for n, line in enumerate(p.read_bytes().split(b"\n"), 1)
          if re.search(rb"kwriteconfig6.*--notify|\"--notify\"", line) and not re.search(rb"^\s*#|kwriteconfig6 --notify['`]? ", line)]
klopt(not _lossy, f"B273: nothing uses kwriteconfig6 --notify any more ({_lossy})")

# B261: 'Sound with a notification' is the switch that KDE's notification library listens to in every KDE app
# (KNotifications, NotifyByAudio): kdeglobals [Sounds] Enable, on unless it says false.
_sounds = ("--file", "kdeglobals", "--group", "Sounds", "--key", "Enable")
_wrote = [next((c for c in vang(bi.zet_meldingsgeluid, _on)[0] if c[0] == "kwriteconfig6"), ()) for _on in (False, True)]
klopt(_wrote == [("kwriteconfig6", *_sounds, x) for x in ("false", "true")],
      f"B261: the sound of notifications off and on: kdeglobals [Sounds] Enable ({_wrote})")
_read = [vang(bi.meldingsgeluid, antwoord=lambda c, v=v: (0, v if c[1:7] == _sounds else c[-1]))[1] for v in ("false\n", "true\n")]
klopt(_read == [False, True], f"B261: and Settings reads it there ({_read})")

# B264: a setting is saved when it is in the file. On a full disk kwriteconfig6 ends with 0 and saves nothing. Only the key that
# was written is looked up, in the user's own file; KDE's own reader is only asked when it is not there as written: KDE leaves
# out what is the default already, and a program may write it in another form.
_conf = TMP / "saved"
_conf.mkdir()


def _kde(work, *args, disk="works", effective="", reader=True):
    """What work(*args) says, and the programs it ran. disk: 'works' (kwriteconfig6 saves), 'full' (it says so and saves
    nothing), 'locked' (it ends with 2), or the text that the file has afterwards. effective: what kreadconfig6 answers."""
    ran = []

    def run(*cmd, **_kw):
        cmd = cmd[2:] if cmd[0] == "env" else cmd
        ran.append(cmd[0])
        if cmd[0] == "kreadconfig6":
            return 0, effective + "\n"
        if cmd[0] == "gdbus":
            return 0, "(true,)\n"   # KWin: the effect is loaded
        if cmd[0] != "kwriteconfig6":
            return 0, ""
        if disk == "works":
            fake_kconfig.save(cmd)
        elif disk not in ("full", "locked"):
            (_conf / cmd[cmd.index("--file") + 1]).write_text(disk)
        return (2 if disk == "locked" else 0), ""

    before = (bi.VOORBEELD, bi.draai, shutil.which, os.environ.get("XDG_CONFIG_HOME"), subprocess.Popen)
    for f in _conf.iterdir():
        if f.is_file():
            f.unlink()
    bi.VOORBEELD, bi.draai, os.environ["XDG_CONFIG_HOME"] = False, run, str(_conf)
    shutil.which = lambda name, *a, **k: "/usr/bin/" + name if reader or name != "kreadconfig6" else None
    subprocess.Popen = lambda *a, **k: None
    try:
        return work(*args), ran
    finally:
        bi.VOORBEELD, bi.draai, shutil.which, _old, subprocess.Popen = before
        os.environ.pop("XDG_CONFIG_HOME") if _old is None else os.environ.update(XDG_CONFIG_HOME=_old)


_night = ("kwinrc", "NightColor", "Active", "true")
_popup = ("plasmanotifyrc", ["Applications", "firefox"], "ShowPopups")
_cases = {
    "as it was written": (_night, {}, True),
    "a full disk, nothing there": (_night, {"disk": "full"}, False),
    "a full disk, the old choice still there": (_night, {"disk": "[NightColor]\nActive=false\n", "effective": "false"}, False),
    "a locked file": (_night, {"disk": "locked"}, False),
    "True is true": (_night, {"disk": "[NightColor]\nActive=True\n", "effective": "True"}, True),
    "1 is true": (_night, {"disk": "[NightColor]\nActive=1\n", "effective": "1"}, True),
    "the system's default already, left out": (_night, {"disk": "[NightColor]\nMode=Times\n", "effective": "true"}, True),
    "only in another group": (_night, {"disk": "[Other]\nActive=true\n"}, False),
    "a group in a group": ((*_popup, "false"), {"disk": "[Applications]\nShowPopups=true\n\n[Applications][firefox]\nSeen=true\n"
                                                "ShowPopups=false\n\n[Applications][vlc]\nShowPopups=true\n"}, True),
    "taken away": ((*_popup, None), {"disk": "[Applications][firefox]\nSeen=true\n"}, True),
    "taken away, a system file has it": ((*_popup, None), {"disk": "[Applications][firefox]\nShowPopups[$d]\n"}, True),
    "taken away, no file": ((*_popup, None), {"disk": "full"}, True),
    "taking away did not work": ((*_popup, None), {"disk": "[Applications][firefox]\nShowPopups=false\n", "effective": "false"}, False),
    "no kreadconfig6 here: the exit code counts": (_night, {"disk": "full", "reader": False}, True),
}
_got = {name: _kde(bi.kde_schrijf, *what, **how)[0] for name, (what, how, _want) in _cases.items()}
klopt(all(_got[name] is want for name, (_w, _h, want) in _cases.items()),
      f"B264: a KDE setting is saved when it is really in the file "
      f"({[name for name, (_w, _h, want) in _cases.items() if _got[name] is not want]})")
_ran = _kde(bi.kde_schrijf, *_night)[1]
klopt("kreadconfig6" not in _ran and _ran.count("kwriteconfig6") == 1, f"B264: and looking costs no extra program ({_ran})")

import bugos_settings_multitasking as _mt  # noqa: E402

_apps_dir = TMP / "vk-apps"
_apps_dir.mkdir()
(_apps_dir / "org.kde.plasma.keyboard.desktop").touch()
os.environ["BUGOS_APPLICATIONS"] = str(_apps_dir)
_setters = [(bi.zet_niet_storen, True), (bi.zet_stil_bij_games, False), (bi.zet_meldingsgeluid, False), (bi.zet_nachtlicht, True),
            (bi.zet_scherm_uit_na, 300), (bi.zet_scherm_uit_na, 0), (bi.zet_slaap_na, 1800), (bi.zet_slaap_na, 0),
            (bi.zet_aanuit_knop, bi.KNOP_UIT), (bi.zet_deksel, bi.KNOP_NIETS), (bi.zet_slot_na, 5), (bi.zet_slot_na, 0),
            (bi.zet_slot_na_slapen, False), (bi.zet_dubbelklik, False), (bi.zet_grote_tekst, True), (bi.zet_grote_aanwijzer, True),
            (bi.zet_schud_aanwijzer, False), (bi.zet_toetshulp, "plaktoetsen", True), (bi.zet_animaties, False),
            (bi.zet_aanwijzer_kleur, "wit"), (bi.zet_kleurfilter, "grijs"), (bi.zet_flits, True), (bi.zet_schermtoetsenbord, "always"),
            (bi.zet_onthoud_recent, False), (_mt.set_snap_windows, False), (_mt.set_snap_assist, False)]
_answers = {f"{f.__name__}{tuple(a)}": [_kde(f, *a, disk=d)[0] for d in ("works", "full", "locked")] for f, *a in _setters}
_wrong = {k: v for k, v in _answers.items() if v != [True, False, False]}
klopt(not _wrong, f"B264: every setting of KDE says whether it was saved: yes, not on a full disk, not when it is locked ({_wrong})")
os.environ.pop("BUGOS_APPLICATIONS")


# U011, B334: a known network whose password was changed: ask for it again, and connect with BugOS' own helper (nmcli
# --ask did not use it with WPA3); the password goes through its input, never on the command line.
oud = (bi.VOORBEELD, bi.draai_nm)
opdr = []
bi.VOORBEELD = False
bi.draai_nm = lambda *cmd, **kw: (opdr.append((cmd, kw.get("invoer"))), (0, '{"gelukt": true}', ""))[1]
_uit011 = bi.verbind("Thuis", "nieuw-geheim", True)
bi.VOORBEELD, bi.draai_nm = oud
klopt(_uit011[0] and opdr[0][0][:5] == ("python3", "-I", bi.AGENT, "--ssid", "Thuis")
      and not any("nieuw-geheim" in x for x in opdr[0][0]) and opdr[0][1] == "nieuw-geheim",
      f"U011: known network, new password: bugos_wifi_agent, with the password through its input ({opdr})")

# Het venster (voorbeeldstand), voor de pagina's hieronder.
lader = importlib.machinery.SourceFileLoader("instellingen", str(BIN / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
venster = mod.Instellingen("start")

# Start's 'Update ready' card: only a newer version on top waits for a restart. After 'Go back' the older version is on
# top; Start said 'Update ready, restart to use the new version' while a restart went back to the old one.


def _klaar_met(deployments):
    oud = (bi.VOORBEELD, mod.subprocess.run, mod.shutil.which)
    bi.VOORBEELD = False
    mod.shutil.which = lambda naam, *a, **k: "/usr/bin/" + naam
    mod.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps({"deployments": deployments}), "")
    try:
        return mod.update_klaar()
    finally:
        bi.VOORBEELD, mod.subprocess.run, mod.shutil.which = oud


_nu_dep = {"booted": True, "timestamp": 2000}
klopt(_klaar_met([{"booted": False, "timestamp": 3000}, _nu_dep]) is True,
      "Start: a newer version on top waits for a restart -> 'Update ready'")
klopt(_klaar_met([{"booted": False, "timestamp": 1000}, _nu_dep]) is False,
      "Start: after 'Go back' (an older version on top) -> no 'Update ready'")
klopt(_klaar_met([_nu_dep, {"booted": False, "timestamp": 3000}]) is False,
      "Start: the version you went back from, below the running one -> no 'Update ready'")


def wacht() -> None:
    for _ in range(5):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


venster.ga_naar("wifi")
wacht()
wifi = venster.paginas["wifi"]
pogingen: list = []
gevraagd: list = []
oud_verbind = bi.verbind
bi.verbind = lambda naam, ww="", bekend=False: (pogingen.append((naam, ww, bekend)),
                                                (True, "") if len(pogingen) > 1 else (False, "inloggen"))[1]
wifi.vraag_wachtwoord = lambda n, veranderd=False: (gevraagd.append(veranderd), "nieuw-geheim")[1]
wifi.verbind_met(bi.Netwerk("Home", 86, True, False), True)
wacht()
bi.verbind = oud_verbind
klopt(pogingen == [("Home", "", True), ("Home", "nieuw-geheim", True)] and gevraagd == [True],
      "U011: lukt een bekend netwerk niet, dan vraagt Instellingen het (nieuwe) wachtwoord en probeert opnieuw")


# U006: 'Nu updaten' en 'Terug' zeggen hoe het ging; Annuleren bij het wachtwoord zet de schakelaar terug.
# Nep-pkexec doet wat in het bestand 'code' staat; nep-bugos-updates zegt 'auto'.
nep_pk = TMP / "nep-pk"
nep_pk.mkdir()
(nep_pk / "pkexec").write_text(f'#!/usr/bin/bash\necho "$2" >>"{nep_pk}/gedaan"\necho "uitvoer van $2"\n'
                               f'exit "$(cat "{nep_pk}/code")"\n')
(nep_pk / "bugos-updates").write_text("#!/usr/bin/bash\necho auto\n")
for f in ("pkexec", "bugos-updates"):
    (nep_pk / f).chmod(0o755)
# U093: op de USB-stick om te proberen geen updateknoppen (die werken daar niet), wel de rest van de pagina.
import bugos_settings_systeem as _sys  # noqa: E402
from PySide6.QtWidgets import QLabel, QPushButton  # noqa: E402

(TMP / "cmdline").write_text("BOOT_IMAGE=/images/pxeboot/vmlinuz root=live:CDLABEL=BugOS rd.live.image quiet\n")
os.environ["BUGOS_CMDLINE"] = str(TMP / "cmdline")
_live = _sys.UpdatesPagina(venster)
del os.environ["BUGOS_CMDLINE"]
_knoppen = [k.text() for k in _live.findChildren(QPushButton)]
klopt(_live.auto is None and "Nu updaten" not in _knoppen and "Update now" not in _knoppen
      and any("nadat BugOS is geïnstalleerd" in r.text() for r in _live.findChildren(QLabel))
      and len(_live.findChildren(_sys.QWidget)) > 20,
      "U093: live-USB: Updates zegt dat het daar niet kan, zonder knoppen; de rest van de pagina staat er wel")
_live.deleteLater()
venster.ga_naar("updates")
wacht()
upd = venster.paginas["updates"]


def update_proef(wat: str, code: int) -> str:
    (nep_pk / "code").write_text(str(code))
    upd.melding.hide()
    upd.updates(wat)
    for _ in range(200):
        app.processEvents()
        time.sleep(0.02)
        if upd.nu.isEnabled() and not upd.melding.isHidden():
            break
    return upd.melding.tekst.text()


# (LC_ALL=C.UTF-8: in deze testomgeving bestaat nl_NL niet, en dan klaagt bash op stderr; de taal van
# Instellingen zelf ligt al vast.)
os.environ.update(PATH=f"{nep_pk}:{oud_pad}", LC_ALL="C.UTF-8")
bi.VOORBEELD = False
mislukt = update_proef("nu", 1)
gelukt = update_proef("nu", 0)
herstart_knop = upd.melding.knop.isVisibleTo(upd.melding)
terug_tekst = update_proef("terug", 0)   # nep-pkexec zegt "uitvoer van terug": dat moet Instellingen tonen
geen_vorige = update_proef("terug", 3)   # bugos-updates: er is nog geen vorige versie
(nep_pk / "pkexec").write_text(f'#!/usr/bin/bash\necho "$2" >>"{nep_pk}/gedaan"\necho bugos-update-klaar\n'
                               f'exit "$(cat "{nep_pk}/code")"\n')
al_klaar = update_proef("nu", 0)
(nep_pk / "pkexec").write_text(f'#!/usr/bin/bash\necho "$2" >>"{nep_pk}/gedaan"\necho "uitvoer van $2"\n'
                               f'exit "$(cat "{nep_pk}/code")"\n')
geannuleerd = update_proef("terug", 126)
upd.auto.setChecked(False)        # jij zet 'Updates vanzelf' uit, en klikt dan Annuleren bij het wachtwoord
for _ in range(200):
    app.processEvents()
    QThreadPool.globalInstance().waitForDone(20)
    time.sleep(0.02)
    if upd.auto.isChecked():
        break
# Instellingen sluiten terwijl een update loopt: niet stoppen, wachten en daarna vanzelf dicht.
# ("nu" duurt even; een schakelaar die tussendoor klaar is, mag de update niet als klaar laten tellen.)
(nep_pk / "pkexec").write_text(f'#!/usr/bin/bash\n[ "$2" = nu ] && sleep 2\necho "$2" >>"{nep_pk}/gedaan"\nexit 0\n')
(nep_pk / "code").write_text("0")
(nep_pk / "notify-send").write_text(f'#!/usr/bin/bash\necho "$*" >"{nep_pk}/melding"\n')
(nep_pk / "notify-send").chmod(0o755)
venster.show()
upd.updates("nu")
upd.updates("auto")
for _ in range(50):
    app.processEvents()
    time.sleep(0.02)
klopt(upd.bezig, "U006: een schakelaar die klaar is terwijl 'Nu updaten' loopt, laat de update niet als klaar tellen")
venster.close()
bleef_open = venster.isVisible() and upd.bezig
for _ in range(300):
    app.processEvents()
    time.sleep(0.02)
    if not venster.isVisible():
        break
dicht_na_afloop = not venster.isVisible() and not upd.bezig
# ... en mislukt de update, dan blijft Instellingen open met de foutmelding (niet stil dicht).
(nep_pk / "pkexec").write_text(f'#!/usr/bin/bash\nsleep 1\necho "$2" >>"{nep_pk}/gedaan"\nexit 1\n')
venster.show()
venster.sluit_na_update = False
upd.updates("nu")
app.processEvents()
venster.close()
for _ in range(300):
    app.processEvents()
    time.sleep(0.02)
    if not upd.bezig:
        break
for _ in range(10):
    app.processEvents()
open_na_fout = venster.isVisible() and "lukte niet" in upd.melding.tekst.text()
venster.close()
bi.VOORBEELD = True
os.environ.update(PATH=oud_pad, LC_ALL="nl_NL.UTF-8")
klopt(bleef_open, "U006: Instellingen sluiten tijdens 'Nu updaten': het venster blijft open, de update loopt door")
klopt(dicht_na_afloop, "U006: daarna gaat Instellingen vanzelf dicht")
klopt(open_na_fout, "U046: mislukt de update nadat je Instellingen sloot, dan blijft het open met de foutmelding")
klopt((nep_pk / "melding").exists() and "opnieuw op" in (nep_pk / "melding").read_text(),
      "U046: gaat Instellingen vanzelf dicht na de update, dan zie je de uitkomst als melding (opnieuw opstarten)")
# U017: under Game mode (page Gaming and coding) is the performance overlay (it replaced "FPS counter ready at once").
from PySide6.QtWidgets import QLabel  # noqa: E402
_teksten = [w.text() for w in venster.paginas["spelen"].findChildren(QLabel)]
klopt(any(x in ("Prestatie-overlay", "Performance overlay") for x in _teksten),
      "U017: Settings has the performance overlay choice under Game mode")
# B131: 'Previous version kept', with Go back, only when there is a version to go back to. A new installation
# has one version, and the row was there too; only after a click it said that there is no older version.
_real = _sys.versies, _sys.kan_terug
_rows = {}
try:
    for _what, _versions, _can in (("new installation", (None, None), False), ("after an update", (None, "44.20261201.0"), True),
                                   ("the older one chosen at start-up", (None, None), True), ("not known", (None, None), None)):
        _sys.versies, _sys.kan_terug = (lambda v=_versions: v), (lambda c=_can: c)
        bi.VOORBEELD = False
        _page = _sys.UpdatesPagina(venster)
        _at_first = _page.terug.isVisibleTo(_page)
        _page.lees_versies()
        QThreadPool.globalInstance().waitForDone(3000)
        app.processEvents()
        bi.VOORBEELD = True
        _rows[_what] = (_at_first, _page.terug.isVisibleTo(_page),
                        any("Vorige versie" in r.text() and r.isVisibleTo(_page) for r in _page.findChildren(QLabel)))
        _page.deleteLater()
finally:
    bi.VOORBEELD = True
    _sys.versies, _sys.kan_terug = _real
klopt(_rows == {"new installation": (False, False, False), "after an update": (False, True, True),
                "the older one chosen at start-up": (False, True, True), "not known": (False, True, True)},
      f"B131: Updates offers 'Go back' only when there is a version to go back to ({_rows})")
klopt("lukte niet" in mislukt, "U006: 'Nu updaten' mislukt: dat zegt Instellingen ook")
klopt("opnieuw op" in gelukt and herstart_knop, "U006: 'Nu updaten' gelukt: klaar, met een knop om opnieuw op te starten")
klopt("toestemming" in geannuleerd, "U006: Annuleren bij het wachtwoord: niets gedaan")
klopt(geen_vorige == "uitvoer van terug" and "online" not in geen_vorige,
      "U041: 'Terug' zonder vorige versie: Instellingen zegt wat bugos-updates zegt, niet 'Ben je online?'")
klopt("klaar" in al_klaar and "opnieuw op" in al_klaar,
      "U041: 'Nu updaten' terwijl er al een update klaarstaat: zegt 'staat al klaar, start opnieuw op'")
klopt(terug_tekst == "uitvoer van terug", "U033: na 'Terug' toont Instellingen wat bugos-updates zegt (bijv. dat updates nu uit staan)")
klopt(upd.auto.isChecked() and (nep_pk / "gedaan").read_text().split()[:7] == ["nu", "nu", "terug", "terug", "nu", "terug", "hand"],
      "U006: Annuleren bij 'Updates vanzelf' uit: de schakelaar springt terug")


# U065: de grote aanwijzer altijd in kcminputrc schrijven (plasma-apply-cursortheme negeert --size als het
# thema al het huidige is) en KDE laten weten dat de aanwijzer veranderd is.
opd, _ = vang(bi.zet_grote_aanwijzer, True)
klopt(kde_sleutels(opd).get(("Mouse", "cursorSize")) == "48" and not any(c[0] == "plasma-apply-cursortheme" for c in opd)
      and any(c[0] == "gdbus" and "org.kde.KGlobalSettings.notifyChange" in c and c[-2:] == ("5", "0") for c in opd),
      "U065: grote aanwijzer: cursorSize=48 geschreven en KDE verteld dat de aanwijzer veranderde")
opd, _ = vang(bi.zet_grote_aanwijzer, False)
klopt(kde_sleutels(opd).get(("Mouse", "cursorSize")) == "--delete", "U065/U455: grote aanwijzer uit: terug naar KDE's standaard (24)")
# U455: je eigen grootte (32, uit KDE's eigen scherm) komt terug na grote aanwijzer aan en uit.
_lees455 = lambda cmd: (0, "32\n") if cmd[0] == "kreadconfig6" else (0, "")
vang(bi.zet_grote_aanwijzer, True, antwoord=_lees455)
opd, _ = vang(bi.zet_grote_aanwijzer, False, antwoord=_lees455)
klopt(kde_sleutels(opd).get(("Mouse", "cursorSize")) == "32", f"U455: grote aanwijzer uit: je eigen grootte (32) komt terug ({kde_sleutels(opd)})")

# U066: de schermlezer via de kded-module van Plasma 6.8 (kaccess start Orca niet meer).
opd, _ = vang(bi.zet_toetshulp, "schermlezer", True)
klopt(any(c[0] == "gdbus" and "/modules/screenreader" in c and c[-2:] == ("org.kde.screenreader.setEnabled", "true")
          for c in opd) and not kde_sleutels(opd), "U066: schermlezer aan via org.kde.kded6 /modules/screenreader")
_, aan = vang(bi.toetshulp, "schermlezer", antwoord=lambda c: (0, "(true,)\n") if c[0] == "gdbus" else (0, "false"))
_, uit = vang(bi.toetshulp, "schermlezer", antwoord=lambda c: (0, "(false,)\n") if c[0] == "gdbus" else (0, "true"))
klopt(aan is True and uit is False, "U066: de schermlezer-schakelaar leest de kded-module, niet kaccessrc")
opd, _ = vang(bi.zet_toetshulp, "schermlezer", True, antwoord=lambda c: (1, "") if c[0] == "gdbus" else (0, ""))
klopt(kde_sleutels(opd).get(("ScreenReader", "Enabled")) == "true", "U066: zonder de kded-module: zoals vroeger via kaccessrc")
opd, _ = vang(bi.zet_toetshulp, "plaktoetsen", True)
klopt(kde_sleutels(opd).get(("Keyboard", "StickyKeys")) == "true" and not any(c[0] == "gdbus" for c in opd),
      "U066: plaktoetsen blijven via kaccessrc")

# U069: in het Engels zoeken vindt de gewone instellingen ook (en elk woord los, in welke taal dan ook).
from PySide6.QtWidgets import QWidget  # noqa: E402
_start = venster.paginas["start"]
_mist = []
for _w in ["night light", "night", "sleep", "screen reader", "sticky keys", "do not disturb", "version", "mute", "font", "scale", "game mode", "left-handed", "lid", "screen off", "about", "magnifier", "lock screen"]:
    _start.zoek(_w)
    _rijen = [r for r in _start.zoek_kaart.findChildren(QWidget) if hasattr(r, "titel")]
    if not _rijen or any(r.titel.text() in ("Niks gevonden", "Nothing found") for r in _rijen):
        _mist.append(_w)
_start.zoek("")
klopt(not _mist, f"U069: Engelse zoekwoorden in Instellingen vinden iets (niet: {_mist})")

# U109-U111: wifi: een verborgen netwerk (wachtwoord via de invoer), en een computer zonder wifi.
_typed109 = []
_real109, bi.draai_nm = bi.draai_nm, lambda *cmd, invoer=None, **kw: (_typed109.append(invoer), (*bi.draai(*cmd, **kw), ""))[1]
opd, _ = vang(bi.verbind, "Thuis", "geheim123", False, True)
bi.draai_nm = _real109
klopt(len(opd) == 1 and opd[0][-3:-1] == ("--hidden", "Thuis") and "geheim123" not in opd[0] and _typed109 == ["geheim123"],
      f"U109: verborgen netwerk: BugOS' eigen hulpje zoekt het op naam, het wachtwoord niet op de opdrachtregel ({opd})")
_, geen = vang(bi.heeft_wifi, antwoord=lambda c: (0, "ethernet\nloopback\n"))
_, wel = vang(bi.heeft_wifi, antwoord=lambda c: (0, "wifi\nethernet\n"))
# B331: NetworkManager does not answer: the kernel knows whether there is Wi-Fi. It was always 'yes' then.
_sys331, _no_answer = TMP / "sys-b331", []
for _there in ("enp1s0", "wlp2s0/wireless"):
    (_sys331 / "class" / "net" / _there).mkdir(parents=True)
    os.environ["BUGOS_SYS"] = str(_sys331)
    _no_answer.append(vang(bi.heeft_wifi, antwoord=lambda c: (8, ""))[1])
    del os.environ["BUGOS_SYS"]
klopt(_no_answer == [False, True],
      f"B331: no answer from NetworkManager: Wi-Fi is there when the kernel has it ({_no_answer})")
klopt(geen is False and wel is True, "U111: Instellingen ziet of de computer wifi heeft")
venster.ga_naar("wifi")
wacht()
_wp = venster.paginas["wifi"]
_wp.toon((True, [], False, False))
klopt(_wp.lijst.isHidden() and _wp.schakel.isHidden() and _wp.hoofd.isHidden(),
      "U111: the Wi-Fi page without Wi-Fi in the computer: no Wi-Fi row, switch or list (hidden, no 'no Wi-Fi' line)")
_wp.toon((True, [], False, True))
klopt(not _wp.lijst.isHidden() and not _wp.ander.isHidden(), "U109: met wifi: de lijst en 'Ander netwerk…' staan er")
_oud_verbind = bi.verbind
bi.verbind = lambda *a, **k: (False, "")
_wp.verbind_met(bi.Netwerk("Bibliotheek", 50, False, False), bekend=True)
wacht()
wacht()
bi.verbind = _oud_verbind
klopt("wachtwoord" not in _wp.melding.tekst.text().lower() and "password" not in _wp.melding.tekst.text().lower(),
      f"U110: een open netwerk dat niet lukt vraagt niet naar een wachtwoord ({_wp.melding.tekst.text()})")

# U114: 'Eigen foto kiezen' begint in de echte map Afbeeldingen (uit user-dirs.dirs), niet altijd ~/Pictures.
import bugos_settings_scherm as _scherm  # noqa: E402

_xdg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
_xdg.mkdir(parents=True, exist_ok=True)
_echte = Path.home() / "Mijn Fotos"
_echte.mkdir(exist_ok=True)
_oud_dirs = (_xdg / "user-dirs.dirs").read_text() if (_xdg / "user-dirs.dirs").exists() else None
(_xdg / "user-dirs.dirs").write_text('XDG_PICTURES_DIR="$HOME/Mijn Fotos"\n')
_gevraagd: list = []
# De BugOS-bestandskiezer nagedaan: onthoud waar hij begint (het derde argument, net als vroeger) en 'Annuleren' ('').
_oud_dlg = _scherm.kiezer.kies_bestand
_scherm.kiezer.kies_bestand = lambda *a, **k: (_gevraagd.append(a[2]), "")[1]
venster.ga_naar("uiterlijk")
wacht()
venster.paginas["uiterlijk"].kies_foto()
_scherm.kiezer.kies_bestand = _oud_dlg
if _oud_dirs is None:
    (_xdg / "user-dirs.dirs").unlink()
else:
    (_xdg / "user-dirs.dirs").write_text(_oud_dirs)
klopt(_gevraagd == [str(_echte)], f"U114: 'Eigen foto kiezen' begint in de map Afbeeldingen van de gebruiker ({_gevraagd})")

# U126: Gamen en programmeren: een schakelaar gaat op slot tijdens het omzetten en leest daarna wat er echt staat
# (lukt het niet, bijv. offline, dan springt hij terug).
_nep_ls = TMP / "nep-lichte-stand"
_nep_ls.mkdir()
(_nep_ls / "bugos-light-mode").write_text(f"#!/bin/sh\n[ \"$1\" = status ] && {{ cat {_nep_ls}/stand; exit 0; }}\n"
                                            f"sleep 0.3; echo $1 >{_nep_ls}/$(cat {_nep_ls}/waar); exit $(cat {_nep_ls}/code)\n")
(_nep_ls / "bugos-light-mode").chmod(0o755)
_oud_path = os.environ["PATH"]


def _zet_om(code: int, bewaart: bool) -> tuple[bool, bool, bool, str]:
    """Light mode on with a script that ends with this code: (locked meanwhile, usable again, on, the message)."""
    for _naam, _inhoud in (("stand", "uit"), ("code", str(code)), ("waar", "stand" if bewaart else "nergens")):
        (_nep_ls / _naam).write_text(_inhoud + "\n")
    os.environ["PATH"] = f"{_nep_ls}:{_oud_path}"
    bi.VOORBEELD = False
    pagina = _sys.SpelenPagina(venster)
    schuif = pagina.schakels[("bugos-light-mode", ())]
    schuif.setChecked(True)
    op_slot = not schuif.isEnabled()
    for _ in range(60):
        wacht()
        if schuif.isEnabled():
            break
        time.sleep(0.1)
    bi.VOORBEELD = True
    os.environ["PATH"] = _oud_path
    uit = op_slot, schuif.isEnabled(), schuif.isChecked(), pagina.melding.tekst.text()
    pagina.deleteLater()
    return uit


_mis = _zet_om(1, False)
klopt(_mis[:3] == (True, True, False),
      "U126: lichte stand aanzetten lukt niet: de schakelaar was op slot en springt daarna terug naar uit")
klopt(_mis[3] == "Kan de instelling niet opslaan.", f"B282: and Settings says that it was not saved ({_mis[3]!r})")
klopt(_zet_om(0, False)[2:] == (False, "Kan de instelling niet opslaan."),
      "B282: a script that says it worked while nothing changed: the same")
_goed = _zet_om(0, True)
klopt(_goed == (True, True, True, ""), f"B282: it worked: on, without a message ({_goed})")
klopt(_zet_om(126, False) == (True, True, False, ""),
      "B282: you closed the password window yourself (pkexec: 126): off again, without a message")

# U133/U136: past een pagina niet (smal venster, grote letters), dan kun je opzij schuiven; de zijbalk groeit mee.
import bugos_shell as _shell  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

venster.resize(920, 600)
venster.ga_naar("scherm")
wacht()
_pag = venster.paginas["scherm"]
_hb = _pag.horizontalScrollBar()
_past = _pag.widget().minimumSizeHint().width() <= _pag.viewport().width()
klopt(_pag.horizontalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff and (_past or _hb.maximum() > 0),
      f"U133: Scherm op 920 breed: alles past, of je kunt opzij schuiven (max {_hb.maximum()})")
_oud_s = _shell.bugos_ui.SCHAAL
_shell.bugos_ui.SCHAAL = 1.2
_v2 = _shell.Venster("x")
_shell.bugos_ui.SCHAAL = _oud_s
klopt(_v2.zij.width() == round(_shell.ZIJBALK_BREEDTE * 1.2) or _v2.zij.minimumWidth() == round(_shell.ZIJBALK_BREEDTE * 1.2),
      "U136: met grote letters is de zijbalk breder (de namen passen)")
_v2.deleteLater()
venster.resize(1120, 760)

# U155: aan de lader maar laadt niet (laadgrens 80%), en een batterij die niet 'BAT0' heet.
_ps = TMP / "sys-u155" / "class" / "power_supply" / "axp288_fuel_gauge"
_ps.mkdir(parents=True)
for _k, _v in (("type", "Battery"), ("capacity", "80"), ("status", "Not charging")):
    (_ps / _k).write_text(_v + "\n")
_muis = _ps.parent / "hid-muis-battery"
_muis.mkdir()
for _k, _v in (("type", "Battery"), ("scope", "Device"), ("capacity", "10"), ("status", "Discharging")):
    (_muis / _k).write_text(_v + "\n")
os.environ["BUGOS_SYS"] = str(TMP / "sys-u155")
bi.VOORBEELD = False
_bat = bi.batterij()
bi.VOORBEELD = True
del os.environ["BUGOS_SYS"]
klopt(_bat is not None and _bat.procent == 80 and _bat.aan_lader and not _bat.laadt,
      f"U155: batterij met een andere naam, aan de lader maar niet laden (niet de batterij van de muis) ({_bat})")
# U157: zonder bluetooth in de computer: geen tegel en geen schakelaar die niets doen, en niet 8 s wachten.
_oud_hw = bi.bt_hardware
bi.bt_hardware = lambda: False
_opd, _gelukt = vang(bi.zet_bt, True)
bi.bt_hardware = _oud_hw
klopt(_gelukt is False and _opd == [], "U157: geen bluetooth: niets aan BlueZ vragen")
venster.ga_naar("bluetooth")
wacht()
_btp = venster.paginas["bluetooth"]
_btp.toon((False, [], False))
klopt(_btp.schakel.isHidden() and _btp.nieuw.isHidden() and _btp.hoofd_kaart.isHidden() and _btp.sub.isHidden(),
      "U157: the Bluetooth page without Bluetooth: no Bluetooth row, switch or Pair button, and no 'Click a device to "
      "connect' (hidden)")
_btp.toon((False, [], True))
klopt(not _btp.schakel.isHidden() and not _btp.sub.isHidden(), "with Bluetooth: the switch and the line under the title")
# B133: without Bluetooth that page was a title with nothing under it. It is not there at all then, unless a mouse or
# keyboard with its own receiver has a battery to show.
_sys133 = TMP / "sys-b133"
(_sys133 / "class" / "power_supply" / "AC").mkdir(parents=True)
os.environ["BUGOS_SYS"], bi.VOORBEELD = str(_sys133), False
_page_without = type(_btp).shown()
_mouse = _sys133 / "class" / "power_supply" / "hidpp_battery_0"
_mouse.mkdir()
(_mouse / "scope").write_text("Device\n")
_page_mouse = type(_btp).shown()
(_mouse / "scope").write_text("System\n")
_page_laptop = type(_btp).shown()
(_sys133 / "class" / "bluetooth" / "hci0").mkdir(parents=True)
_page_with = type(_btp).shown()
bi.VOORBEELD = True
del os.environ["BUGOS_SYS"]
klopt((_page_without, _page_mouse, _page_laptop, _page_with) == (False, True, False, True),
      "B133: no Bluetooth page on a computer without Bluetooth; with a wireless mouse's battery or an adapter there is "
      f"one ({_page_without}, {_page_mouse}, {_page_laptop}, {_page_with})")
# U165: met de vliegtuigstand uit (hci0 weg, de rfkill-schakelaar niet): wel bluetooth, en weer aan te zetten.
_rf = TMP / "sys-u165"
(_rf / "class" / "rfkill" / "rfkill0").mkdir(parents=True)
(_rf / "class" / "rfkill" / "rfkill0" / "type").write_text("bluetooth\n")
(_rf / "class" / "rfkill" / "rfkill0" / "soft").write_text("1\n")
(_rf / "class" / "bluetooth").mkdir(parents=True)
os.environ["BUGOS_SYS"] = str(_rf)
_heeft = bi.bt_hardware()
_opd, _ = vang(bi.zet_bt, True)
del os.environ["BUGOS_SYS"]
klopt(_heeft and any(c[:2] == ("rfkill", "unblock") for c in _opd),
      "U165: bluetooth uit met de vliegtuigstand: Instellingen ziet bluetooth en zet hem weer aan (rfkill unblock)")
(_rf / "class" / "rfkill" / "rfkill0" / "soft").write_text("0\n")
os.environ["BUGOS_SYS"] = str(_rf)
_spook = bi.bt_hardware()
del os.environ["BUGOS_SYS"]
klopt(not _spook, "U188: een bluetooth-schakelaar die niet uit staat en geen kaart: geen bluetooth (geen nep-tegel)")
# B134: a PC without a battery, Wi-Fi, Bluetooth and a screen that can be dimmed showed 'Battery', 'When you close the
# laptop', 'Brightness 70%', 'Networks nearby' and 'Pair a controller' until everything on the page was read, and then they
# went away again. Now they are not there at first either; on a laptop they are. And Home does not say 'All good' before it
# looked.
from bugos_settings_controllers import ControllersPage  # noqa: E402
from bugos_settings_netwerk import WifiPagina  # noqa: E402
from bugos_settings_scherm import EnergiePagina, SchermPagina  # noqa: E402

_first = {}
for _what in ("pc", "laptop"):
    _sys134 = TMP / f"sys-b134-{_what}" / "class"
    _sys134.mkdir(parents=True)
    if _what == "laptop":
        for _file, _text in (("power_supply/BAT0/type", "Battery"), ("backlight/panel/max_brightness", "100"),
                             ("net/wlan0/wireless/x", ""), ("bluetooth/hci0/x", "")):
            (_sys134 / _file).parent.mkdir(parents=True)
            (_sys134 / _file).write_text(_text + "\n")
    os.environ["BUGOS_SYS"], bi.VOORBEELD = str(_sys134.parent), False
    _power, _display, _wifi, _pads, _home = [k(venster) for k in (EnergiePagina, SchermPagina, WifiPagina, ControllersPage,
                                                                 mod.StartPagina)]   # built, nothing read yet
    bi.VOORBEELD = True
    del os.environ["BUGOS_SYS"]
    _first[_what] = {
        "battery": _power.batterij.isVisibleTo(_power), "lid": _power.deksel_rij.isVisibleTo(_power),
        "battery usage": _power.usage_row.isVisibleTo(_power),
        "battery in the line at the top": any(x in _power.sub.text() for x in ("batterij", "battery")),
        "brightness": _display.helder_rij.isVisibleTo(_display),
        "wifi": any(w.isVisibleTo(_wifi) for w in (_wifi.hoofd, _wifi.opgeslagen, _wifi.lijst, _wifi.ander, _wifi.sub)),
        "pair a controller": _pads.pair_row.isVisibleTo(_pads),
        "pair in the line without controllers": "Bluetooth" in _pads.empty_row.uitleg.text(),
        "battery on Home": not _home.stats["batterij"].isHidden()}
    _all_good = [r.titel.text() for r in _home.voor_jou.findChildren(mod.Rij) if r.isVisibleTo(_home)]
    _home.toon({"klaar": False, "backup": 1})
    _then = [r.titel.text() for r in _home.voor_jou.findChildren(mod.Rij) if r.isVisibleTo(_home)]
    klopt(_all_good == [] and _then == ["Alles in orde"],
          f"B134: Home says nothing for you until it looked ({_what}: {_all_good}, then {_then})")
    for _page in (_power, _display, _wifi, _pads, _home):
        _page.deleteLater()
klopt(not any(_first["pc"].values()) and all(_first["laptop"].values()),
      "B134: battery, lid, brightness, Wi-Fi and Bluetooth are there from the first moment on a laptop, and never on a PC "
      f"without them ({_first})")
# B135: nothing made up while a page is still reading. Sound said 50% and 80% before it knew, Display 70%, Updates 'You
# choose when' while updates are automatic, and Graphics card showed sliders that a card without tuning does not have.
from bugos_settings_gpu import GraphicsCardPage  # noqa: E402
from bugos_settings_headset import HeadsetPage  # noqa: E402
from bugos_settings_scherm import GeluidPagina  # noqa: E402

_sound, _display = GeluidPagina(venster), SchermPagina(venster)
_sliders = [_sound.regelaar, _sound.mic_regelaar, _display.helder, HeadsetPage(venster).sidetone]
_before = [(r.getal.text(), r.balk.isEnabled()) for r in _sliders]
_sound.toon((40, False, [], bi.Microfoon(True, 100, False, [bi.Ingang("mic", "Mic", True)])))
klopt(_before == [("", False)] * 4 and (_sound.regelaar.getal.text(), _sound.regelaar.balk.value(),
                                        _sound.mic_regelaar.getal.text()) == ("40%", 40, "100%")
      and _sound.regelaar.balk.isEnabled(), f"B135: a slider has no number until the real one is known ({_before})")

_real, _lines = (_sys.versies, _sys.kan_terug, _sys.status_van, _sys.bestaat), {}
try:
    _sys.versies, _sys.kan_terug, _sys.bestaat = (lambda: (None, None)), (lambda: False), (lambda _program: True)
    for _is_auto in (True, False):
        _sys.status_van = lambda _program, a=_is_auto: a
        bi.VOORBEELD = False
        _page = _sys.UpdatesPagina(venster)
        _page.kijk_lopend = _page.zoek = lambda *_a, **_k: None   # no question to a real update server
        _page.zet_held()
        _line = _page.held_zin.text()
        _page.ververs()
        QThreadPool.globalInstance().waitForDone(3000)
        app.processEvents()
        bi.VOORBEELD = True
        _lines[_is_auto] = (_line, _page.held_zin.text(), _page.auto.isEnabled())
        _page.deleteLater()
finally:
    bi.VOORBEELD = True
    _sys.versies, _sys.kan_terug, _sys.status_van, _sys.bestaat = _real
klopt(_lines == {True: ("", "Updates worden automatisch geïnstalleerd.", True),
                 False: ("", "Je krijgt een melding als er een update is.", True)},
      f"B135: Updates says how updates go when it knows, not the opposite first ({_lines})")

_card = GraphicsCardPage(venster)
klopt(not any(w.isVisibleTo(_card) for w in (_card.tuning_title, _card.tuning_card, _card.buttons)),
      "B135: Graphics card shows no tuning until it knows that the card can do it")
for _page in (_sound, _display, _card):
    _page.deleteLater()

# U156: een energieprofiel dat niet lukt: de pagina leest opnieuw wat echt aan staat.
venster.ga_naar("energie")
wacht()
_ep = venster.paginas["energie"]
_oud_ez = bi.zet_energieprofiel
bi.zet_energieprofiel = lambda p: False
_ep.profielen["performance"].click()
_gekozen = _ep.profielen["performance"].isChecked()
wacht()
wacht()
bi.zet_energieprofiel = _oud_ez
_staat = [p for p, kaart in _ep.profielen.items() if kaart.isChecked()]
klopt(_gekozen and _staat == [bi.energieprofiel()] != ["performance"],
      f"U156: energieprofiel lukt niet: de keuze springt terug naar wat echt aan staat ({_staat})")
# U158: de wachtrij telt alleen je eigen documenten, en leegmaken vraagt CUPS alleen om die (cancel -u jij).
import getpass as _gp  # noqa: E402

_ik = _gp.getuser()
_, _aantal = vang(bi.wachtrij, antwoord=lambda c: (0, f"HP-12 {_ik} 1024 Mon\nHP-13 iemand 2048 Mon\n"))
_opd, _ = vang(bi.wachtrij_leegmaken)
klopt(_aantal == 1 and _opd and _opd[-1] == ("cancel", "-u", _ik),
      f"U158: wachtrij: alleen je eigen documenten tellen en weghalen ({_aantal}, {_opd[-1:]})")
# U159: een scanprogramma uit de Winkel (Flatpak) wordt gevonden.
_, _scan = vang(bi.scanprogramma, antwoord=lambda c: (0, "") if c[:3] == ("flatpak", "info", "org.kde.skanpage") else (1, ""))
_which = shutil.which
shutil.which = lambda n, *a, **k: "/usr/bin/flatpak" if n == "flatpak" else None
bi.VOORBEELD, _oud_d = False, bi.draai
bi.draai = lambda *c, **k: (0, "") if c[:3] == ("flatpak", "info", "org.kde.skanpage") else (1, "")
_scan = bi.scanprogramma()
bi.VOORBEELD, bi.draai, shutil.which = True, _oud_d, _which
klopt(_scan == "flatpak:org.kde.skanpage", f"U159: Skanpage uit de Winkel (Flatpak) telt als scanprogramma ({_scan})")

# U010: wie geen beheerder is, verandert zijn eigen wachtwoord via passwd (PAM), in een nep-terminal;
# geen wachtwoord op de opdrachtregel, en geen vraag om het wachtwoord van een beheerder.
nep_pw = TMP / "nep-pw"
nep_pw.mkdir()
(nep_pw / "passwd").write_text(f"""#!/usr/bin/bash
[ -t 0 ] || {{ echo "geen terminal"; exit 3; }}
echo "$*" >"{nep_pw}/argv"
echo "Changing password for user jan."
printf "Current password: "; read -r a
printf "New password: "; read -r b
if [ "${{#b}}" -lt 8 ]; then echo "BAD PASSWORD: The password is shorter than 8 characters"
    printf "New password: "; read -r b; exit 1; fi
printf "Retype new password: "; read -r c
[ "$a" = "oud-geheim" ] || {{ echo "passwd: Authentication token manipulation error"; exit 1; }}
[ "$b" = "$c" ] || exit 1
echo "$b" >"{nep_pw}/nieuw"
echo "passwd: all authentication tokens updated successfully."
""")
(nep_pw / "passwd").chmod(0o755)
os.environ.update(PATH=f"{nep_pw}:{oud_pad}", LC_ALL="C.UTF-8")
bi.VOORBEELD = False
goed = bi.zet_eigen_wachtwoord("oud-geheim", "nieuw-geheim-123", timeout=10)
fout_oud = bi.zet_eigen_wachtwoord("verkeerd", "nieuw-geheim-123", timeout=10)
simpel = bi.zet_eigen_wachtwoord("oud-geheim", "kort", timeout=10)
bi.VOORBEELD = True
os.environ.update(PATH=oud_pad, LC_ALL="nl_NL.UTF-8")
klopt(goed == (True, "") and (nep_pw / "nieuw").read_text().strip() == "nieuw-geheim-123"
      and (nep_pw / "argv").read_text().strip() == "",
      "U010: eigen wachtwoord via passwd in een nep-terminal (niets op de opdrachtregel)")
klopt(fout_oud == (False, "fout"), "U010: verkeerd huidig wachtwoord: lukt niet")
klopt(simpel == (False, "simpel"), "U010: te makkelijk wachtwoord: dat zeggen we (en we blijven niet hangen)")
w = mod.WachtwoordDialoog(venster, huidig=True)
w.een.setText("nieuw-geheim")
w.twee.setText("nieuw-geheim")
zonder = w.ok.isEnabled()
w.nu.setText("oud-geheim")
klopt(not zonder and w.ok.isEnabled() and w.huidig_wachtwoord == "oud-geheim",
      "U010: wie geen beheerder is, typt ook zijn huidige wachtwoord in het venster")
import bugos_settings_account as sa  # noqa: E402
import bugos_settings_onderdelen as mod_onderdelen  # noqa: E402
venster.ga_naar("inloggen")
wacht()
inl = venster.paginas["inloggen"]
aanroepen: list = []


class NepDialoog:
    def __init__(self, ouder, huidig=False):
        aanroepen.append(("dialoog", huidig))
        self.wachtwoord, self.huidig_wachtwoord = "nieuw-geheim", "oud-geheim" if huidig else ""


# Zoals QDialog: het venster "uitvoeren" geeft 1 (OK). (Met setattr, zodat de codecheck dit niet voor
# het uitvoeren van tekst als code aanziet: dat gebeurt hier niet.)
setattr(NepDialoog, "exec", lambda self: 1)


oud_dlg, oud_eigen, oud_ww = sa.WachtwoordDialoog, bi.zet_eigen_wachtwoord, bi.zet_wachtwoord
sa.WachtwoordDialoog = NepDialoog
bi.zet_eigen_wachtwoord = lambda h, n: (aanroepen.append(("passwd", h, n)), (True, ""))[1]
bi.zet_wachtwoord = lambda n: (aanroepen.append(("accounts", n)), (True, ""))[1]
inl.gebruiker = bi.Gebruiker("jan", "Jan", False, False)
inl.wijzig_wachtwoord()
wacht()
inl.gebruiker = bi.Gebruiker("bugie", "Bugie", True, False)
inl.wijzig_wachtwoord()
wacht()
sa.WachtwoordDialoog, bi.zet_eigen_wachtwoord, bi.zet_wachtwoord = oud_dlg, oud_eigen, oud_ww
klopt(aanroepen == [("dialoog", True), ("passwd", "oud-geheim", "nieuw-geheim"), ("dialoog", False),
                    ("accounts", "nieuw-geheim")],
      "U010: geen beheerder: via passwd; beheerder: zoals eerst via AccountsService")


# U070: lukt "tijd vanzelf" of de schermgrootte niet (bijv. Annuleren bij het wachtwoord), dan opnieuw lezen,
# zodat het schuifje en de keuze terugspringen naar wat echt is ingesteld.
# U068: na een andere tijdzone time.tzset(), anders toont Instellingen de klok nog in de oude tijdzone.
for naam in ("tijd", "scherm"):
    venster.ga_naar(naam)
    wacht()
tp, sp = venster.paginas["tijd"], venster.paginas["scherm"]
gelezen: list = []
oud_auto, oud_schaal, oud_zone = bi.zet_tijd_auto, bi.zet_schaal, bi.zet_tijdzone
oud_kies, oud_tzset = sa.KiesDialoog, time.tzset
tp.ververs = lambda: gelezen.append("tijd")
bi.zet_tijd_auto, bi.zet_schaal = (lambda aan: False), (lambda w: False)
_schaal = next(w for w, k in sp.grootte.knoppen.items() if k.isChecked())
sp.grootte.zet(1.5)
tp.zet_auto(True)
_ss = sys.modules["bugos_settings_scherm"]
_oud_gg = _ss.groot_genoeg
_ss.groot_genoeg = lambda: 2.0   # een groot scherm: dan mag 150% (zie U397)
sp.zet_grootte(1.5)
_ss.groot_genoeg = _oud_gg
wacht()
wacht()
_gekozen = [w for w, k in sp.grootte.knoppen.items() if k.isChecked()]
klopt("tijd" in gelezen and _gekozen == [_schaal] != [1.5],
      f"U070: mislukt: tijd en schermgrootte worden opnieuw gelezen ({gelezen}, {_gekozen})")


class NepKies:
    def __init__(self, *a, **k):
        self.gekozen = "Europe/London"


setattr(NepKies, "exec", lambda self: 1)
tz: list = []
sa.KiesDialoog, time.tzset = NepKies, (lambda: tz.append(1))
bi.zet_tijdzone = lambda z: True
tp.kies_zone_uit(("Europe/Amsterdam", ["Europe/Amsterdam", "Europe/London"]))
wacht()
wacht()
klopt(tz == [1], "U068: na een gelukte nieuwe tijdzone leest Instellingen de tijdzone opnieuw (time.tzset)")
bi.zet_tijd_auto, bi.zet_schaal, bi.zet_tijdzone = oud_auto, oud_schaal, oud_zone
sa.KiesDialoog, time.tzset = oud_kies, oud_tzset
del tp.ververs


# U025: het snelmenu start Instellingen via bugos-start-data --start instelling:<pagina> (los van Plasma).
qml = (ROOT / "system_files/usr/share/plasma/plasmoids/org.bugos.quickmenu/contents/ui/main.qml").read_text()
open_regels = qml[qml.index("onOpen:"):]
klopt('"bugos-start-data --start " + root.aanhalen("instelling:" + pagina)' in open_regels
      and 'voerUit(wat === "instellingen" ? "bugos-settings"' not in qml,
      "U025: het snelmenu opent Instellingen via bugos-start-data (los, en elke klik werkt)")
gestart: list = []
oud_los = sd.los_starten
sd.los_starten = lambda *cmd: (gestart.append(cmd), True)[1]
sd.start("instelling:")
sd.start("instelling:wifi")
sd.los_starten = oud_los
klopt(gestart == [("bugos-settings",), ("bugos-settings", "wifi")],
      "U025: instelling: opent de startpagina, instelling:wifi de wifi-pagina")


# U026: een bluetooth-apparaat dat niet verbonden is, kun je ook vergeten ('…'-menu op elke regel).
venster.ga_naar("bluetooth")
wacht()
bt = venster.paginas["bluetooth"]
bt.toon((True, [bi.Apparaat("AA:BB:CC:DD:EE:02", "Oude koptelefoon", "audio-headset", False, None)]))
rijen = [r for r in bt.lijst.findChildren(mod.Rij) if r.titel.text() == "Oude koptelefoon"]
klopt(len(rijen) == 1 and rijen[0].rechts is not None, "U026: een apparaat dat niet verbonden is, heeft ook een '…'-menu")
vergeten: list = []
oud_menu, oud_vergeet = mod_onderdelen.menu_bij, bi.bt_vergeet
mod_onderdelen.menu_bij = lambda knop, items: [f() for _ic, tekst, f in items if tekst == "Vergeten"]
bi.bt_vergeet = lambda adres: vergeten.append(adres)
if rijen:
    rijen[0].rechts.click()
wacht()
mod_onderdelen.menu_bij, bi.bt_vergeet = oud_menu, oud_vergeet
klopt(vergeten == ["AA:BB:CC:DD:EE:02"], "U026: 'Vergeten' werkt ook als het apparaat niet verbonden is")


# U022: het start- en snelmenu volgen de taal die je in KDE koos (LANGUAGE), behalve bij C/POSIX.
def start_data_taal(**env) -> str:
    oud_env = dict(os.environ)
    for k in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        os.environ.pop(k, None)
    os.environ.update(env)
    try:
        return sd._taal()
    finally:
        os.environ.clear()
        os.environ.update(oud_env)


klopt(start_data_taal(LANG="en_US.UTF-8", LANGUAGE="nl:en_US") == "nl"
      and start_data_taal(LC_ALL="en_US.UTF-8", LANGUAGE="de") == "de"
      and start_data_taal(LANG="nl_NL.UTF-8") == "nl"
      and start_data_taal(LANG="C.UTF-8", LANGUAGE="nl") != "nl"
      and start_data_taal(LC_ALL="POSIX", LANGUAGE="nl") != "nl",
      "U022: bugos-start-data: de eerste taal uit LANGUAGE wint, behalve bij C/POSIX")


# U027: de live-stick in twee talen: eerst Engels, dan Nederlands (opstartmenu en de vensters bij installeren).
iso_yaml = (ROOT / "iso_live/src/iso.yaml").read_text(encoding="utf-8")
namen = re.findall(r'name: "([^"]*)"', iso_yaml)
klopt(len(namen) == 2 and all(" / " in n for n in namen) and namen[0].startswith("Try or install BugOS")
      and "proberen of installeren" in namen[0] and "veilige stand" in namen[1] and "safe mode" in namen[1],
      "U027: opstartmenu van de stick: Engels / Nederlands")
iso_bouw = (ROOT / "iso_live/src/build.sh").read_text(encoding="utf-8")
teksten = re.findall(r'--text(?:-info)?[^"]*?--text="([^"]*)"|--text="([^"]*)"', iso_bouw)
teksten = [a or b for a, b in teksten]
paren = (("Installing BugOS did not work", "is niet gelukt"), ("One more step", "Nog één stap"),
         ("could not be added", "kon niet worden toegevoegd"))
klopt(len(teksten) == 3 and all(0 <= x.find(en) < x.find(nl) for x, (en, nl) in zip(teksten, paren)),
      "U027: de vensters bij het installeren: eerst Engels, dan Nederlands")
klopt("mokutil --timeout -1" in iso_bouw and "Press a key" in iso_bouw and "Druk op een toets" in iso_bouw
      and "'Something is not working' after the restart" not in iso_bouw,
      "U289: Nvidia en Secure Boot: het blauwe scherm wacht op je, de uitleg zegt 'druk op een toets', geen dood spoor naar Hulp")


venster.close()
# U227: na een KDE-venster (koptelefoon koppelen, printer toevoegen) terug in Instellingen: opnieuw kijken.
from PySide6.QtCore import QEvent as _QE  # noqa: E402

venster.ga_naar("printers")
wacht()
_pr = venster.paginas["printers"]
_tel = []
_pr.ververs = lambda: _tel.append(1)
_actief = [False]
venster.isActiveWindow = lambda: _actief[0]
app.sendEvent(venster, _QE(_QE.Type.ActivationChange))   # weg: het KDE-venster heeft de aandacht
_actief[0] = True
app.sendEvent(venster, _QE(_QE.Type.ActivationChange))   # terug
app.sendEvent(venster, _QE(_QE.Type.ActivationChange))   # nog eens actief, zonder weg te zijn geweest
klopt(_tel == [1], f"U227: terug in Instellingen na een KDE-venster: de printers worden opnieuw bekeken ({_tel})")
del _pr.ververs
del venster.isActiveWindow

# U368: 'Terug naar de vorige versie' vraagt het eerst, en zegt dat wachtwoord, nieuwe gebruikers en wifi ook teruggaan.
# (De vraag is de gedeelde BugOS-vraag, bugos_shell.VraagDialoog, niet meer een QMessageBox.)
from bugos_shell import VraagDialoog as _QMB2  # noqa: E402

_up = venster.paginas["updates"]
_teksten, _gestart, _std = [], [], []
_oud_exec, _oud_up = _QMB2.exec, _up.updates
_QMB2.exec = lambda self: (_teksten.append(self.uitleg.text()), _std.append(self.standaard))[0] or 0   # 'Annuleren'
_up.updates = lambda wat: _gestart.append(wat)
_up.vraag_terug()
_QMB2.exec, _up.updates = _oud_exec, _oud_up
klopt(_teksten and "Wachtwoorden" in _teksten[0] and "wifi" in _teksten[0] and not _gestart,
      f"U368: 'terug' waarschuwt eerst dat wachtwoord, gebruikers en wifi ook teruggaan; Annuleren doet niets ({_gestart})")
klopt(_std == ["Annuleren"], f"U380: in de vraag 'terug' doet Enter uit gewoonte niets (Annuleren is de standaard) ({_std})")

# U374: 'Grote letters' uit zet terug wat er stond (eigen grootte en menulettertype), niet altijd 10 punten.
_cfg = Path(tempfile.mkdtemp(prefix="bugos-cfg-"))
_oud_cfg = os.environ.get("XDG_CONFIG_HOME")
os.environ["XDG_CONFIG_HOME"] = str(_cfg)
_eigen = {"font": "Inter,11,-1,5,400,0,0,0,0,0,0,0,0,0,0,1", "menuFont": "Noto Sans,12,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"}
vang(bi.zet_grote_tekst, True, antwoord=lambda c: (0, next((v for k, v in _eigen.items() if c[c.index("--key") + 1] == k), "")) if "--key" in c else (0, ""))
opdr, _ = vang(bi.zet_grote_tekst, False)
if _oud_cfg is None:
    os.environ.pop("XDG_CONFIG_HOME", None)
else:
    os.environ["XDG_CONFIG_HOME"] = _oud_cfg
_terug = kde_sleutels(opdr)
klopt(_terug.get(("General", "font")) == _eigen["font"] and _terug.get(("General", "menuFont")) == _eigen["menuFont"],
      f"U374: 'Grote letters' uit zet je eigen lettertypes terug ({_terug.get(('General', 'menuFont'))})")

# U383: een oude momentopname van de lettertypes wordt vernieuwd als 'Grote letters' weer aangaat.
_cfg2 = Path(tempfile.mkdtemp(prefix="bugos-cfg-"))
(_cfg2 / "bugos").mkdir()
(_cfg2 / "bugos" / "grote-letters-voor.json").write_text('{"General/menuFont": "Oud,9,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"}')
_oud_cfg2 = os.environ.get("XDG_CONFIG_HOME")
os.environ["XDG_CONFIG_HOME"] = str(_cfg2)
vang(bi.zet_grote_tekst, True, antwoord=lambda c: (0, "Nieuw,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1") if "--key" in c else (0, ""))
_snap = (_cfg2 / "bugos" / "grote-letters-voor.json").read_text()
if _oud_cfg2 is None:
    os.environ.pop("XDG_CONFIG_HOME", None)
else:
    os.environ["XDG_CONFIG_HOME"] = _oud_cfg2
klopt("Oud" not in _snap and "Nieuw" in _snap, f"U383: 'Grote letters' aan maakt een nieuwe momentopname (geen oude) ({_snap[:60]})")

# Large text saves only the user's own values (kreadconfig6 without /etc/xdg), and turning it off deletes a BugOS
# system default from an older snapshot instead of pinning it: the old 10 pt window title would stay for good.
_cfg3 = Path(tempfile.mkdtemp(prefix="bugos-cfg-"))
_oud_cfg3 = os.environ.get("XDG_CONFIG_HOME")
os.environ["XDG_CONFIG_HOME"] = str(_cfg3)
_lees, _ = vang(bi.zet_grote_tekst, True)
_snap_lees = [c for c in _lees if "kreadconfig6" in c and c[c.index("--key") + 1] == "activeFont"]
_leeg = next((x.split("=", 1)[1] for c in _snap_lees for x in c if x.startswith("XDG_CONFIG_DIRS=")), "")
klopt(bool(_snap_lees) and _leeg != "" and _snap_lees[0][0] == "env",
      f"Large text on: the snapshot reads only the user's own kdeglobals (XDG_CONFIG_DIRS={_leeg!r})")
(_cfg3 / "bugos" / "grote-letters-voor.json").write_text(json.dumps({
    "WM/activeFont": "Inter,10,-1,5,500,0,0,0,0,0,0,0,0,0,0,1",
    "General/font": "Inter,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1",
    "General/menuFont": "Noto Sans,11,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"}))
opdr3, _ = vang(bi.zet_grote_tekst, False)
# A key that goes back to the system default is deleted without /etc/xdg in sight ('env XDG_CONFIG_DIRS=<empty>
# kwriteconfig6 ... --delete'): a plain --delete writes 'key[$d]', which hides the system default too.
_zonder3 = [c for c in opdr3 if c[0] == "env" and c[2] == "kwriteconfig6" and c[1].split("=", 1)[1]]
_terug3 = {**kde_sleutels(opdr3), **kde_sleutels([c[2:] for c in _zonder3])}
if _oud_cfg3 is None:
    os.environ.pop("XDG_CONFIG_HOME", None)
else:
    os.environ["XDG_CONFIG_HOME"] = _oud_cfg3
klopt(_terug3.get(("WM", "activeFont")) == "--delete" and _terug3.get(("General", "font")) == "--delete"
      and not any(c[0] == "kwriteconfig6" and "--delete" in c for c in opdr3)
      and _terug3.get(("General", "menuFont")) == "Noto Sans,11,-1,5,400,0,0,0,0,0,0,0,0,0,0,1",
      f"Large text off with an older snapshot: the old system title font is deleted (not pinned), the user's own "
      f"menu font comes back ({_terug3.get(('WM', 'activeFont'))}, {_terug3.get(('General', 'menuFont'))})")

# U490: teruggezet maar 'zelf updaten' niet bewaard: een waarschuwing (geen groen 'gelukt'), en niet vanzelf dicht.
_up.niet_sluiten = False
_up.klaar_met("terug", 0, "bugos-niet-bewaard\nTeruggezet, maar let op: kon niet bewaard worden.\n")
klopt(_up.melding.property("soort") == "let_op" and _up.niet_sluiten and "bugos-niet-bewaard" not in _up.melding.tekst.text(),
      f"U490: 'terug' zonder bewaarde keuze is een waarschuwing ({_up.melding.property('soort')}, {_up.melding.tekst.text()!r})")
_up.niet_sluiten = False
# U393: 'terug' terwijl je de oude versie al draait: de melding zegt dat hij blijft (en niet de merktekst).
_up.klaar_met("terug", 0, "Klaar. Deze versie blijft nu ook na opnieuw opstarten.\nbugos-blijft\n")
klopt(_up.melding.tekst.text() == "Klaar. Deze versie blijft nu ook na opnieuw opstarten.",
      f"U393: na 'terug' op de oude versie: 'deze versie blijft' ({_up.melding.tekst.text()!r})")
# U389: 'Nu updaten' terwijl er al een update loopt: zeg dat, niet 'ben je online?'.
_up.klaar_met("nu", 1, "error: Transaction in progress: (null)\n")
klopt("al een update" in _up.melding.tekst.text(), f"U389: er loopt al een update: dat wordt gezegd ({_up.melding.tekst.text()!r})")
# U422: 'hand' lukte niet omdat bewaren mislukte: Instellingen toont wat bugos-updates zegt.
_t422 = sys.modules["bugos_settings_systeem"].t
# B242: 'Go back' while another update is busy: bugos-updates says so in plain words (code 4). Not "Are you online?".
_busy242 = _t422("Er loopt al een update. Probeer het over een paar minuten nog eens.",
                 "An update is already running. Try again in a few minutes.")
_up.klaar_met("terug", 4, _busy242 + "\n")
klopt(_up.melding.tekst.text() == _busy242 and _up.melding.property("soort") == "let_op",
      f"B242: 'Go back' while another update is busy says so ({_up.melding.property('soort')}, {_up.melding.tekst.text()!r})")
_up.klaar_met("hand", 1, _t422("Dat lukte niet: de keuze kon niet bewaard worden (is je computer vol?).",
                               "That did not work: the choice could not be saved (is your computer full?).") + "\n")
klopt("could not be saved" in _up.melding.tekst.text() or "kon niet bewaard" in _up.melding.tekst.text(),
      f"U422: updatekeuze niet bewaard: Instellingen zegt waarom ({_up.melding.tekst.text()!r})")
_up.klaar_met("nu", 1, "error: Writing objects: No space left on device\n")
klopt("niet genoeg ruimte" in _up.melding.tekst.text() and "online" not in _up.melding.tekst.text(),
      f"U411: updaten met een volle computer: dat wordt gezegd ({_up.melding.tekst.text()!r})")
# A nearly full disk (B038): ostree keeps 3 % of the disk free (15 GB of 500 GB) and refuses with other words than 'No
# space left on device'. Also for an update this page only followed (from the notification), which has its own path.
_ostree_full = ("error: Importing: Unencapsulating base: Importing commit: Importing object 02/72459716317b.file: "
                "Processing content object 0272459716317b: Importing regfile small: Writing content object: "
                "min-free-space-percent '3%' would be exceeded, at least 4.1 kB requested")
_up.klaar_met("nu", 1, _ostree_full + "\n")
klopt("niet genoeg ruimte" in _up.melding.tekst.text() and "online" not in _up.melding.tekst.text(),
      f"Update now with too little free space: 'not enough space on this computer' ({_up.melding.tekst.text()!r})")
_up.extern_klaar({"state": "failed", "tail": [_ostree_full]})
klopt("niet genoeg ruimte" in _up.melding.tekst.text() and "online" not in _up.melding.tekst.text(),
      f"an update this page followed, with too little free space: the same ({_up.melding.tekst.text()!r})")
# What the programs in the image say: the Python apps (bugos_ui.disk_full) and the scripts (bugos_disk_full in lib.sh)
# know the same sentences.
import bugos_ui as _bugos_ui  # noqa: E402
_FULL = (_ostree_full, "error: Writing content object: min-free-space-size 500MB would be exceeded, at least 4.1 kB requested",
         "error: Not enough disk space to complete this operation",                           # flatpak
         "error: Not enough free space in /var: needed 3.1 GB, available 1.2 GB",             # rpm-ostree
         "error: Insufficient free space for ghcr.io/253ugursahin/bugos (available: 1.2 GB required: 3.1 GB)",   # bootc
         "Error: writing blob: No space left on device", "write failed: Disk quota exceeded")
_NOT_FULL = ("error: Unable to connect", "error: While fetching https://example.org/space: [6] Could not resolve host", "")


def _script_says_full(text: str) -> bool:
    said = Path(tempfile.mkdtemp(prefix="bugos-full-")) / "said"
    said.write_text(text + "\n")
    return subprocess.run(["bash", "-c", '. "$1"; bugos_disk_full "$2"', "test",
                           str(ROOT / "system_files/usr/share/bugos/lib.sh"), str(said)],
                          capture_output=True).returncode == 0


_seen = [(t[:60], _bugos_ui.disk_full(t), _script_says_full(t)) for t in _FULL + _NOT_FULL]
klopt([x[1:] for x in _seen] == [(True, True)] * len(_FULL) + [(False, False)] * len(_NOT_FULL),
      f"a full disk: the apps and the scripts recognise the same sentences ({_seen})")

# Turning 'Automatic updates' off and then cancelling the password: the switch jumps back on, and the sentence at the
# top follows it (it kept saying what belongs to 'off' under a switch that was on, until the page was opened again).
_oud_sv = _sys.status_van
_sys.status_van = lambda script, *voor: script == "bugos-updates" and not voor   # still automatic
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
_oud_nieuw = (_up.nieuw, _up.gevonden)
_up.nieuw = _up.gevonden = None
_up.auto.setChecked(False)   # the click (updates() is replaced here; the sentence follows the switch)
_zin_uit = _up.held_zin.text()
_up.klaar_met("hand", 126, "")
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
klopt(_up.auto.isChecked() and _up.held_zin.text() != _zin_uit and "automatisch" in _up.held_zin.text(),
      f"Updates: password cancelled -> the switch is back on and the sentence at the top says so ({_up.held_zin.text()!r})")
_sys.status_van = _oud_sv
_up.nieuw, _up.gevonden = _oud_nieuw
_up.zet_held()

# B-01: 'Nu updaten' lukt niet omdat de updateserver deze versie niet kent (de VM: een image met de tag 'lokaal'):
# niet 'Ben je online?' zeggen, want het internet werkt. Wel 'niet online' als dat echt zo is.
_reg = ("error: Upgrading: Preparing import: Fetching manifest: failed to invoke method OpenImage: unable to retrieve "
        "auth token: invalid username/password: unauthorized: authentication required\n")
_dns = "error: pinging container registry ghcr.io: Get \"https://ghcr.io/v2/\": dial tcp: lookup ghcr.io: no such host\n"
_uf = _sys.update_fout
klopt("updateserver" in _uf(_reg) and "internet" not in _uf(_reg) and "updateserver" in _uf(_reg, True),
      f"B-01: de updateserver kent deze versie niet: dat wordt gezegd, niets over internet ({_uf(_reg)!r})")
klopt("niet online" in _uf(_dns) and "niet online" in _uf("error: x\n", False) and "niet online" in _uf(_reg, False),
      f"B-01: geen internet (in de uitvoer, of NetworkManager zegt het): 'je computer is niet online' ({_uf(_dns)!r})")
klopt("internet" not in _uf("error: something else\n", True) and "internetverbinding" in _uf("error: something else\n"),
      "B-01: een andere fout terwijl het internet werkt: niets over internet; weten we niets, dan wel")
_oud_online = _sys.online
_sys.online = lambda: True
_up.klaar_met("nu", 1, _reg)
_eerst01 = _up.melding.tekst.text()
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
klopt("updateserver" in _eerst01 and "updateserver" in _up.melding.tekst.text() and _up.melding.property("soort") == "fout",
      f"B-01: Instellingen zegt na 'Nu updaten' dat de updateserver deze versie niet kent ({_up.melding.tekst.text()!r})")
_up.klaar_met("nu", 1, "error: something else\n")
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
klopt(_up.melding.tekst.text() == _uf("", True) and "internet" not in _up.melding.tekst.text(),
      f"B-01: daarna gevraagd: het internet werkt, dus niets over internet ({_up.melding.tekst.text()!r})")
_sys.online = _oud_online

# VM test 2026-12-12: rpm-ostree's own service did not start ('error: Loading sysroot: exit status 1'). Settings said
# 'That did not work, although your internet works', with nothing to go on. Now: what is wrong, and Details.
_sysroot = ("Job for rpm-ostreed.service failed because the control process exited with error code.\n"
            "error: Loading sysroot: exit status 1\n")
klopt("updatedienst" in _uf(_sysroot) and "updatedienst" in _uf(_sysroot, True) and "online" not in _uf(_sysroot, True),
      f"update service: rpm-ostreed does not start -> 'the update service of BugOS does not start' ({_uf(_sysroot, True)!r})")
_up.klaar_met("nu", 1, _sysroot)
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
klopt("updatedienst" in _up.melding.tekst.text() and not _up.melding.knop.isHidden() and _up.melding.knop.text() == "Details",
      f"update service: the message has a Details button ({_up.melding.tekst.text()!r}, {_up.melding.knop.text()!r})")
from PySide6.QtWidgets import QDialog as _QDialogD, QPlainTextEdit as _QPTE  # noqa: E402
_up.melding.knop.click()
for _ in range(3):
    app.processEvents()
_dlg = [d for d in _up.findChildren(_QDialogD) if d.isVisible()]
_vak = _dlg[-1].findChild(_QPTE) if _dlg else None
klopt(_vak is not None and "Loading sysroot" in _vak.toPlainText(), "update service: Details shows what rpm-ostree said, to copy")
for _d in _dlg:
    _d.close()

# Check for updates: the page asks the update server itself, and has a button for it (VM test 2026-12-12: a new
# version was out, and the Updates page did not say so).
_oud_zoek = _sys.zoek_update


def _zoek(uitkomst, handmatig=True):
    _sys.zoek_update = lambda: uitkomst
    _up.melding.hide()
    _up.zoek(handmatig=handmatig)
    QThreadPool.globalInstance().waitForDone(5000)
    for _ in range(5):
        app.processEvents()


klopt(_up.zoek_knop.isHidden(), "check for updates: no button while a downloaded version waits for a restart")
_up.nieuw = None
_up.zet_held()
klopt(not _up.zoek_knop.isHidden() and _up.zoek_knop.text() == "Zoeken naar updates", "check for updates: the button is there")
_up.gevonden = None
_up.zet_held()
klopt(_up.nu.isHidden(), "update now: no 'Update now' while no update is known to be available")
_zoek(("nieuw", "2026.12.121"))
klopt(_up.held_klein.text() == "Er is een update" and _up.held_versie.text() == "BugOS 2026.12.121" and not _up.nu.isHidden(),
      f"check for updates: a new version is named at the top, with 'Update now' ({_up.held_versie.text()!r})")
_zoek(("nieuw", "44.20261212"))
klopt(_up.held_versie.text() == "BugOS 2026.12.12", f"check for updates: an old-style version reads as BugOS's ({_up.held_versie.text()!r})")
_zoek(("bij", ""))
klopt(_up.held_klein.text() == "Je bent helemaal bij" and "Laatst gekeken" in _up.zoek_regel.text()
      and not _up.zoek_regel.isHidden() and _up.nu.isHidden() and not _up.zoek_knop.isHidden(),
      f"check for updates: up to date -> 'You're up to date', when it last checked, only 'Check for updates' "
      f"({_up.held_klein.text()!r}, {_up.zoek_regel.text()!r})")
_zoek(("server", "unauthorized: authentication required"))
klopt(_up.nu.isHidden() and _up.held_klein.text() == "Je gebruikt",
      "check for updates: the server does not answer -> still no 'Update now', and no 'up to date' either")
klopt("geen antwoord" in _up.zoek_regel.text() and _up.melding.knop.text() == "Details" and not _up.melding.isHidden(),
      f"check for updates: the server does not answer -> said, with Details when you asked ({_up.melding.tekst.text()!r})")
_zoek(("offline", ""))
klopt("niet online" in _up.zoek_regel.text(), f"check for updates: not online ({_up.zoek_regel.text()!r})")
_zoek(("dienst", "error: Loading sysroot: exit status 1"))
klopt("updatedienst" in _up.zoek_regel.text() and "updatedienst" in _up.melding.tekst.text() and _up.melding.knop.text() == "Details",
      f"check for updates: the update service does not start -> said, with Details ({_up.melding.tekst.text()!r})")
_zoek(("dienst", "x"), handmatig=False)
klopt(not _up.zoekt and not _up.melding.isVisible(), "check for updates: by itself again within 15 minutes: no new question")
_up.gezocht = 0.0
_zoek(("dienst", "x"), handmatig=False)
klopt("updatedienst" in _up.zoek_regel.text() and not _up.melding.isVisible(),
      "check for updates: by itself (on opening the page) only a quiet line, no red message")
_up.updates = lambda wat: None
_up.gevonden = "2026.12.121"
_up.klaar_met("nu", 0, "")
klopt(_up.gevonden is None, "check for updates: after a finished update, 'an update is available' is gone")
_up.updates = _oud_up
_sys.zoek_update = _oud_zoek
_up.zoek_regel.hide()
_up.zet_held()

# B-24: 'Terug naar de vorige versie' op een computer met maar één versie: meteen zeggen dat er geen oudere is, zonder
# eerst de ernstige waarschuwing (wachtwoord, gebruikers en wifi gaan terug).
from bugos_shell import VraagDialoog as _QDialog24  # noqa: E402  (de vraag van BugOS zelf)

_gevraagd24: list = []
_echt_exec24 = _QDialog24.exec
_QDialog24.exec = lambda self: (_gevraagd24.append(self), 0)[1]   # Annuleren
_oud_kt, _oud_vb = _sys.kan_terug, bi.VOORBEELD
_sys.kan_terug = lambda: False
bi.VOORBEELD = False
_up.melding.hide()
_up.vraag_terug()
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
klopt(not _gevraagd24 and "geen oudere versie" in _up.melding.tekst.text() and _up.terug.isEnabled(),
      f"B-24: geen vorige versie: meteen gezegd, zonder waarschuwing ({_up.melding.tekst.text()!r})")
_sys.kan_terug = lambda: True
_up.vraag_terug()
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
klopt(len(_gevraagd24) == 1, "B-24: is er wel een vorige versie, dan eerst de waarschuwing (zoals altijd)")
_sys.kan_terug = lambda: None
_up.vraag_terug()
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(5):
    app.processEvents()
klopt(len(_gevraagd24) == 2, "B-24: weten we het niet (rpm-ostree zegt niets), dan ook de waarschuwing")
_sys.kan_terug, bi.VOORBEELD = _oud_kt, _oud_vb
_QDialog24.exec = _echt_exec24

# Updates: how far an update is (the progress file of 'bugos-updates nu'), also one this page did not start, and what
# the new version brings. (New tests: English names, as CLAUDE.md asks.)
import json as _json  # noqa: E402
import bugos_update_progress as _upr  # noqa: E402

progress_file = TMP / "progress" / "progress.json"
state_home = TMP / "state-home"
os.environ.update(BUGOS_UPDATE_PROGRESS=str(progress_file), XDG_STATE_HOME=str(state_home))


def write_progress(**fields) -> None:
    state = {"version": 1, "pid": os.getpid(), "state": "running", "started": time.time() - 90, "updated": time.time(),
             "step": "download", "bytes_total": 1_200_000_000, "bytes_done": 412_000_000, "layers_total": 17,
             "layers_done": 5, "fraction": 0.0, "percent": 34.3, "eta": 200, "tail": []}
    state.update(fields)
    _upr.write_state(state, progress_file)


def settle(rounds: int = 10) -> None:
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone(50)
        app.processEvents()


# 1. 'Update now' from this page: the progress under the buttons instead of 'Updating... keep Settings open'.
(nep_pk / "pkexec").write_text(
    "#!/usr/bin/bash\n"
    f"printf '%s' '{{\"version\":1,\"pid\":'$$',\"state\":\"running\",\"started\":'\"$(date +%s)\"',\"updated\":'\"$(date +%s)\"',"
    f"\"step\":\"download\",\"bytes_total\":300000000,\"bytes_done\":100000000,\"layers_total\":3,\"layers_done\":1,"
    f"\"percent\":33.3}}' >\"{progress_file}.new\"; mkdir -p \"{progress_file.parent}\"; mv \"{progress_file}.new\" \"{progress_file}\"\n"
    "sleep 1.5\nexit 0\n")
os.environ.update(PATH=f"{nep_pk}:{oud_pad}", LC_ALL="C.UTF-8")
bi.VOORBEELD = False
progress_file.parent.mkdir(parents=True, exist_ok=True)
_up.melding.hide()
_up.updates("nu")
seen_title, seen_detail, panel_shown = "", "", False
for _ in range(150):
    settle(1)
    time.sleep(0.02)
    if not _up.voortgang.isHidden():
        panel_shown = True
        seen_title, seen_detail = _up.voortgang.titel.text(), _up.voortgang.detail.text()
    if "MB" in seen_detail:
        break
ok_running = panel_shown and _up.melding.isHidden() and not _up.nu.isEnabled()
for _ in range(400):
    settle(1)
    time.sleep(0.02)
    if not _up.bezig:
        break
settle()
klopt(ok_running and seen_title == "Downloaden…" and seen_detail.startswith("33%") and "100 MB van 300 MB" in seen_detail,
      f"progress: 'Update now' shows what it does and how far, under the buttons ({seen_title!r}, {seen_detail!r})")
klopt(_up.voortgang.isHidden() and not _up.bezig and "opnieuw op" in _up.melding.tekst.text(),
      f"progress: done -> the bar goes away and the outcome is said as before ({_up.melding.tekst.text()!r})")

# 2. An update this page did not start (the notification, or Settings closed and opened again): picked up.
write_progress()
_up.melding.hide()
_up.kijk_lopend()
klopt(_up.extern and not _up.voortgang.isHidden() and not _up.nu.isEnabled() and not _up.terug.isEnabled()
      and _up.voortgang.detail.text() == "34% · 412 MB van 1,2 GB"
      and "nog ongeveer 3 min" in _up.voortgang.tijd.text(),
      f"pick up: a running update shows its progress, the buttons wait ({_up.voortgang.detail.text()!r}, {_up.voortgang.tijd.text()!r})")
write_progress(step="install", percent=100)
_up.volg()
klopt(_up.voortgang.balk.maximum() == 0 and _up.voortgang.titel.text() == "Installeren…",
      f"pick up: setting up the new version -> a busy bar and its own words ({_up.voortgang.titel.text()!r})")
write_progress(state="done", result="staged", finished=time.time())
_up.volg()
settle()
klopt(not _up.extern and _up.voortgang.isHidden() and _up.nu.isEnabled() and "opnieuw op" in _up.melding.tekst.text()
      and _up.melding.property("soort") == "goed" and not _up.melding.knop.isHidden(),
      f"pick up: done -> 'restart to use it', with Restart now ({_up.melding.tekst.text()!r})")
write_progress()
_up.kijk_lopend()
write_progress(state="failed", code=1, tail=["Pulling manifest: x", "error: reading manifest: unauthorized: authentication required"])
_up.volg()
settle()
klopt(_up.melding.property("soort") == "fout" and "updateserver" in _up.melding.tekst.text() and _up.melding.knop.text() == "Details",
      f"pick up: failed -> said in plain words, with Details ({_up.melding.tekst.text()!r})")
_dead = subprocess.Popen(["true"])
_dead.wait()
write_progress()
_up.kijk_lopend()
write_progress(pid=_dead.pid)
_up.volg()
settle()
klopt(_up.melding.property("soort") == "let_op" and "stopte" in _up.melding.tekst.text() and _up.nu.isEnabled(),
      f"pick up: the update process is gone -> 'stopped before it was done' ({_up.melding.tekst.text()!r})")
progress_file.unlink()
_up.melding.hide()
_up.kijk_lopend()
klopt(not _up.extern and _up.voortgang.isHidden(), "pick up: nothing running -> no progress")

# 3. What the new version brings: the label of the available update (kept by 'Check for updates').
(state_home / "bugos").mkdir(parents=True)
check_file = state_home / "bugos" / "update-check.json"
check_file.write_text(_json.dumps({"checked": time.time(), "result": "nieuw", "version": "2026.12.14", "changes": _json.dumps(
    {"format": 1, "version": "2026.12.14", "more": 0, "changes": [
        "Files: zoom with Ctrl and the mouse wheel", "Tests: a lock", "Docs: zoom", "Store: Minecraft Launcher",
        "Taskbar: drag to reorder", "Bluetooth: headset explanation", "Music: gapless playback"]})}))
_up.nieuw, _up.gevonden = None, "2026.12.14"
_up.zet_held()
notes_lines = [r.text() for r in _up.update_notes.regels]
shown_lines = [r.text() for r in _up.update_notes.regels if not r.isHidden()]
klopt(not _up.update_notes.isHidden() and _up.update_notes.kop.text() == "Wat zit er in BugOS 2026.12.14"
      and len(notes_lines) == 5 and len(shown_lines) == 4 and "Tests: a lock" not in " ".join(notes_lines)
      and "2 kleinere" in _up.update_notes.klein.text() and _up.update_notes.meer.text() == "Alles tonen (5)",
      f"what's in the update: the real changes, the first four, tests and docs only counted ({shown_lines})")
_up.update_notes.meer.click()
klopt(all(not r.isHidden() for r in _up.update_notes.regels) and _up.update_notes.meer.text() == "Minder tonen",
      "what's in the update: 'Show all' shows every line")
_up.gevonden = "2026.12.20"
_up.zet_held()
klopt(_up.update_notes.isHidden(), "what's in the update: notes of another version are not shown")
check_file.unlink()
_up.gevonden = "2026.12.14"
_up.zet_held()
klopt(_up.update_notes.isHidden(), "what's in the update: no notes (no network, an older image without the label) -> nothing")
_up.nieuw, _up.gevonden = "44.20261214", None
_up._na_nieuw_notes({"version": "2026.12.14", "built": "", "more": 0, "subjects": ["Files: zoom"]})
klopt(not _up.update_notes.isHidden() and _up.update_notes.kop.text() == "Nieuw in BugOS 2026.12.14",
      f"downloaded, waiting for a restart: what is new in it ({_up.update_notes.kop.text()!r})")
_up.nieuw = None
_up.zet_held()
bi.VOORBEELD = True
os.environ.update(PATH=oud_pad, LC_ALL="nl_NL.UTF-8")
klopt(not _up.huidige_notes.isHidden() and _up.huidige_notes.kop.text().startswith("Nieuw in jouw versie (BugOS ")
      and sum(not r.isHidden() for r in _up.huidige_notes.regels) == 3,
      f"what's new in your version: the first three lines, the rest behind 'Show all' ({_up.huidige_notes.kop.text()!r})")
# A big update: Settings goes on when you open its whole list (B754). Every line that came made the page count again.
_up.huidige_notes.zet("Long", {"version": "", "built": "", "more": 525, "subjects": [f"Area {i}: this works better now" for i in range(200)]})
_was_shown = venster.isVisible()
venster.ga_naar("updates")
venster.show()   # only a page on the screen has something to count
settle()
_long_times = []
for _ in range(3):
    _t0 = time.monotonic()
    _up.huidige_notes.meer.click()
    app.processEvents()
    _long_times.append(time.monotonic() - _t0)
    _all_shown = all(r.isVisibleTo(_up) for r in _up.huidige_notes.regels)
    _up.huidige_notes.meer.click()
    app.processEvents()
klopt(_all_shown and min(_long_times) < 0.6 and sum(r.isVisibleTo(_up) for r in _up.huidige_notes.regels) == 3
      and "525" in _up.huidige_notes.klein.text(),
      f"what's new: a list of 200 lines opens and closes at once ({min(_long_times):.2f} s; {_up.huidige_notes.klein.text()!r})")
venster.setVisible(_was_shown)

# 4. Update details (for advanced users): reached from Updates, the versions, history, packages and apps.
from bugos_shell import Rij as _Rij  # noqa: E402

_link = next(r for r in _up.findChildren(_Rij) if r.titel.text() == "Updatedetails")
_link.geklikt.emit()
settle()
_det = venster.paginas["updatedetails"]
klopt(venster.huidige() == "updatedetails", f"update details: the row on Updates opens it ({venster.huidige()})")
_versions = [r.titel.text() for r in _det.versies.findChildren(_Rij)]
klopt(_versions == ["BugOS 2026.12.9", "BugOS 2026.11.10", "BugOS 2026.10.27"]
      and "Wacht op opnieuw opstarten" in _det.versies.findChildren(_Rij)[0].uitleg.text()
      and "image 4f1c0a8e5d2b" in _det.versies.findChildren(_Rij)[0].uitleg.text(),
      f"update details: every version with its role, build date and short image id ({_versions})")
klopt(_det.gezocht.uitleg.text().startswith("vandaag om") and "BugOS 2026.12.9" in _det.bijgewerkt.uitleg.text(),
      f"update details: last check and last install ({_det.gezocht.uitleg.text()!r}, {_det.bijgewerkt.uitleg.text()!r})")
_det.pakket_zoek.setText("kern")
klopt([_det.pakketten.topLevelItem(i).text(0) for i in range(_det.pakketten.topLevelItemCount())
       if not _det.pakketten.topLevelItem(i).isHidden()] == ["kernel"] and _det.pakket_niets.isHidden(),
      "update details: search the packages")
_det.pakket_zoek.setText("zzzz")
klopt(not _det.pakket_niets.isHidden(), "update details: nothing found is said")
_det.pakket_zoek.setText("")
QApplication = _sys.QApplication
_det.kopieer.click()
_copied = QApplication.clipboard().text()
klopt(_copied.startswith("BugOS ") and "Wacht op opnieuw opstarten: BugOS 2026.12.9" in _copied
      and "sha256:4f1c0a8e5d2b" in _copied and "Laatst gezocht naar updates" in _copied and "org.mozilla.firefox" in _copied,
      "update details: Copy details puts versions, digests, history and apps on the clipboard")
_det.vul(None)
klopt([r.titel.text() for r in _det.versies.findChildren(_Rij) if not r.isHidden()][-1:] == ["Niet te zien"]
      and _det.pakketten.isHidden() and _det.gezocht.uitleg.text() == "Nog niet bekend",
      "update details: rpm-ostree and rpm do not answer -> said, no empty lists")
klopt(_det.veranderd.isHidden() and _det.veranderd_kop.isHidden(),
      "update details: rpm-ostree does not answer -> no 'No packages changed' card (that is not known)")
import bugos_update_details as _ud  # noqa: E402
_det.vul(_ud.gather(lambda cmd, timeout=0: (0, _json.dumps({"deployments": [
    {"booted": True, "timestamp": 2000, "version": "2026.12.12", "requested-packages": ["htop"], "packages": ["htop"]}]}))
    if cmd[0] == "rpm-ostree" else (0, "bash\t5.3\tx86_64\n") if cmd[0] == "rpm" else (1, "")))
settle()
klopt(any(r.titel.text() == "Toegevoegd" and r.uitleg.text() == "htop" for r in _det.veranderd.findChildren(_Rij))
      and _det.pakket_kop.text() == "Systeempakketten (1)" and _det.apps.isHidden(),
      "update details: a package added on this computer is listed; no Flatpak -> no app list")
klopt(not _det.veranderd.isHidden() and not _det.veranderd_kop.isHidden(),
      "update details: rpm-ostree answers again -> the Changed on this computer card is back")
venster.ga_naar("updates")
os.environ.pop("BUGOS_UPDATE_PROGRESS", None)
os.environ.pop("XDG_STATE_HOME", None)

# U445: de klok in het Engels volgt je regio: 2:05 PM in de VS, 9 November met 24 uur in Ierland.
_uit445 = {}
for _l445 in ("en_US.UTF-8", "en_IE.UTF-8", "de_DE.UTF-8"):
    _uit445[_l445] = __import__("subprocess").run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from datetime import datetime; "
         "import bugos_settings_account as a; print(a._engels_nu(datetime(2026, 11, 9, 14, 5)))",
         str(ROOT / "system_files/usr/lib/bugos/python")],
        capture_output=True, text=True, env=dict(os.environ, LANG=_l445, LC_ALL=_l445), timeout=60).stdout.strip()
klopt("2:05" in _uit445["en_US.UTF-8"] and "PM" in _uit445["en_US.UTF-8"] and "9 November" in _uit445["en_IE.UTF-8"]
      and "14:05" in _uit445["en_IE.UTF-8"], f"U445: de klok in het Engels volgt je regio ({_uit445})")
klopt("November 2026" in _uit445["de_DE.UTF-8"] and "9." in _uit445["de_DE.UTF-8"],
      f"U452: in het Duits de datum zoals Duitsers hem schrijven ({_uit445['de_DE.UTF-8']!r})")
# U483: a screen reader hears too that a time is for the battery ('Op de batterij'), and Sleep says it as well.
_ep483 = venster.paginas["energie"]
klopt(600 in _ep483.slaap.knoppen, "U243: 10 minutes, KDE's own time on the battery, is one of the choices for Sleep")
_ep483.toon((bi.Batterij(50, False, False, False), None, 300, 600, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "Battery"))
_knop483 = next(iter(_ep483.scherm_uit.knoppen.values()))
klopt("Op de batterij" in _knop483.accessibleDescription() and "Op de batterij" in _ep483.slaap_rij.uitleg.text(),
      f"U483: de uitleg over lader/accu hoort ook de schermlezer, en staat ook bij slapen ({_knop483.accessibleDescription()!r})")
# U495: school/werk-wifi (eduroam) en Enhanced Open herkennen.
_n495 = bi.lees_netwerken("  :eduroam:70:WPA2 802.1X\n  :Station:60:OWE\n  :Thuis:50:WPA2\n")
_z495 = {n.naam: (n.beveiligd, n.zakelijk) for n in _n495}
klopt(_z495 == {"eduroam": (True, True), "Station": (False, False), "Thuis": (True, False)},
      f"U495: eduroam is school/werk-wifi, OWE is open ({_z495})")
_edu495 = _n495[0] if _n495[0].naam == "eduroam" else next(n for n in _n495 if n.zakelijk)
venster.paginas["wifi"].verbind_met(_edu495, False)
_d495 = getattr(venster.paginas["wifi"], "zakelijk_dialoog", None)
klopt(_d495 is not None and _d495.isVisible() and "eduroam" in _d495.windowTitle(),
      "U495: eduroam opent BugOS' eigen venster voor wifi van school of werk (gebruikersnaam en wachtwoord, geen KDE)")
if _d495 is not None:
    _d495.reject()
# U496: een HDMI-uitgang zonder scherm eraan staat niet in de lijst (dan is alles stil); de gekozen wel.
_j496 = __import__("json").dumps([{"name": "speakers", "description": "Speakers", "ports": [{"availability": "available"}]},
                    {"name": "hdmi1", "description": "HDMI 1", "ports": [{"availability": "not available"}]},
                    {"name": "hdmi2", "description": "HDMI 2", "ports": [{"availability": "not available"}]}])
_u496 = [u.naam for u in bi.lees_uitgangen(_j496, "hdmi2")]
klopt(_u496 == ["speakers", "hdmi2"], f"U496: HDMI zonder scherm staat niet tussen de uitgangen ({_u496})")
# U497: verbreken op het profiel dat echt verbonden is ('Thuis 1' voor het netwerk 'Thuis').
def _antw497(cmd):
    if cmd[:2] == ("nmcli", "-t") and "--active" in cmd:
        return 0, "uuid-1:802-11-wireless\n"
    if "802-11-wireless.ssid" in cmd:
        return 0, "Thuis\n"
    return 0, ""
_o497, _ok497 = vang(bi.verbreek, "Thuis", antwoord=_antw497)
klopt(_ok497 and ("nmcli", "connection", "down", "uuid", "uuid-1") in _o497, f"U497: verbreken op UUID ({_o497[-1]})")
# U498, U503, U518: a new network (hidden or not) with a wrong password is forgotten again, and only then: that is in
# bugos_wifi_agent, see tools/test_native_network.py. Here: what the page asks for a hidden network, and does with it.
_asked518 = []
_oud518, bi.verbind = bi.verbind, lambda *a, **kw: (_asked518.append((a, kw)), (True, ""))[1]
from PySide6.QtWidgets import QInputDialog as _QID518
_oud_exec518, _oud_tv518 = _QID518.exec, _QID518.textValue
_gevraagd518 = []
_QID518.exec = lambda self: (_gevraagd518.append(self.labelText()), 1)[1]
_wp518 = venster.paginas["wifi"]
_teller518 = {"n": 0}
_QID518.textValue = lambda self: (_teller518.__setitem__("n", _teller518["n"] + 1), "Tom & Jerry" if _teller518["n"] <= 2 else "geheim")[1]
_wp518.verbind_verborgen()
wacht()
_QID518.exec, _QID518.textValue = _oud_exec518, _oud_tv518
bi.verbind = _oud518
klopt(_asked518 == [(("Tom & Jerry", "geheim"), {"verborgen": True})] and "Tom & Jerry" in _wp518.melding.tekst.text(),
      f"U109: 'Ander netwerk…' verbindt met de naam en het wachtwoord die je typt ({_asked518}, {_wp518.melding.tekst.text()})")
from PySide6.QtGui import QTextDocument as _QTD393
_vraag393 = _QTD393()
_vraag393.setHtml(_gevraagd518[1])   # (platte_tip: with an & in it the text is HTML, so that Qt does not take the & as 'Alt key')
_vraag393 = _vraag393.toPlainText()
klopt("'Tom & Jerry'" in _vraag393, f"B393: the question for the password names the network with its & ({_vraag393!r})")
# U499: bluetooth aan na de vliegtuigstand: eerst wachten tot de kaart er is, dan pas aanzetten.
_sys499 = Path(tempfile.mkdtemp(prefix="bugos-sys-"))
(_sys499 / "class" / "bluetooth" / "hci0").mkdir(parents=True)
_oudsys499 = os.environ.get("BUGOS_SYS")
os.environ["BUGOS_SYS"] = str(_sys499)
_n499 = []
def _antw499(cmd):
    if cmd[-1] == "GetManagedObjects":
        _n499.append(1)
        return 0, _BLUEZ if len(_n499) >= 2 else '{"data": [{}]}'
    return 0, ""
_oud_nm499, bi.draai_nm = bi.draai_nm, lambda *cmd, **kw: (*bi.draai(*cmd, **kw), "")
_o499, _ = vang(bi.zet_bt, True, antwoord=_antw499)
bi.draai_nm = _oud_nm499
if _oudsys499 is None:
    os.environ.pop("BUGOS_SYS", None)
else:
    os.environ["BUGOS_SYS"] = _oudsys499
_volg499 = [c[:2] if c[0] == "rfkill" else c[-4:] for c in _o499]
klopt(_volg499[:1] == [("rfkill", "unblock")] and _volg499[-1][1:] == ("Powered", "b", "true") and len(_n499) >= 2,
      f"U499: bluetooth aan wacht tot de kaart terug is ({_volg499})")
# U474: klok niet vanzelf: 'Klok zelf instellen…' opent het BugOS-venster om de klok te zetten (geen KDE meer).
_tp474 = venster.paginas["tijd"]
_tp474.toon((sys.modules["bugos_config_account"].Tijd("Europe/Amsterdam", False, False), "nl_NL"))
_sa474 = sys.modules["bugos_settings_account"]
_open474 = []


class _NepKlok474:
    def __init__(self, ouder):
        _open474.append("klok")


setattr(_NepKlok474, "exec", lambda self: 0)
_oud474, _sa474.KlokDialoog = _sa474.KlokDialoog, _NepKlok474
_tp474.zelf_rij.geklikt.emit()
_sa474.KlokDialoog = _oud474
klopt(not _tp474.zelf_rij.isHidden() and _open474 == ["klok"] and "Meer instellingen" not in _tp474.klok_rij.uitleg.text(),
      f"U474: klok zelf instellen opent het BugOS-venster ({_open474}, {_tp474.klok_rij.uitleg.text()!r})")
# U475/U480: 'Nu updaten' werkt daarna ook je eigen apps bij, en zegt pas dan 'Klaar' (geen herstart midden in die update).
_nep480 = Path(tempfile.mkdtemp(prefix="bugos-nep480-"))
(_nep480 / "flatpak").write_text(f"#!/usr/bin/bash\necho \"$*\" >>{_nep480}/log\n")
(_nep480 / "flatpak").chmod(0o755)
_pad480 = os.environ["PATH"]
os.environ["PATH"] = f"{_nep480}:{_pad480}"
_na480 = []
venster.paginas["updates"].eigen_bijwerken(lambda: _na480.append(1))
_t0 = time.time()
while not _na480 and time.time() - _t0 < 10:
    app.processEvents()
    time.sleep(0.05)
os.environ["PATH"] = _pad480
_log480 = (_nep480 / "log").read_text() if (_nep480 / "log").exists() else ""
klopt("timeout 30m flatpak update --user" in (ROOT / "system_files/usr/lib/bugos/python/bugos_settings_systeem.py").read_text(),
      "U487: je eigen apps bijwerken heeft een tijdslimiet (Instellingen blijft niet voor altijd bezig)")
klopt(_na480 == [1] and "update --user" in _log480 and "startDetached" not in
      (ROOT / "system_files/usr/lib/bugos/python/bugos_settings_systeem.py").read_text(),
      f"U475/U480: 'Nu updaten' werkt je eigen apps bij en wacht daarop ({_log480.strip()!r})")
# U397: op een klein scherm (hier 800×600) worden groottes waarbij niets meer past, niet aangeboden.
_sp2 = venster.paginas["scherm"]
_sp2.show_screens((1.0, None, {}))
_aan = {w: k.isEnabled() for w, k in _sp2.grootte.knoppen.items()}
klopt(_aan[1.0] and not _aan[2.0] and not _aan[1.5], f"U397: op een klein scherm geen 150-200% (dan past niets meer) ({_aan})")
# B-03: en dat staat er ook: de regel zegt waarom, en elke grijze knop heeft een tip (eerst gebeurde er gewoon niets).
_uitleg03 = _sp2.grootte_rij.uitleg.text()
klopt("past niet op dit scherm" in _uitleg03 and "100%" in _uitleg03
      and all(k.toolTip() for w, k in _sp2.grootte.knoppen.items() if not k.isEnabled())
      and not _sp2.grootte.knoppen[1.0].toolTip(),
      f"B-03: de regel zegt waarom 125-200% niet kan, en de grijze knoppen hebben een tip ({_uitleg03!r})")
klopt("QPushButton#keus:disabled" in mod_onderdelen.stijl(),
      "B-03: een keuze die niet kan, is grijs (niet net zo als een knop die wel werkt)")
# U407: een grootte kiezen vraagt de huidige schaal niet opnieuw (kscreen-doctor, tot 8 s): het venster blijft vlot.
_oud407 = sys.modules["bugos_settings_scherm"].bi.schaal
_gevraagd407 = []
sys.modules["bugos_settings_scherm"].bi.schaal = lambda: (_gevraagd407.append(1), 1.0)[1]
_sp2.zet_grootte(2.0)
sys.modules["bugos_settings_scherm"].bi.schaal = _oud407
klopt(not _gevraagd407 and "te groot" in _sp2.melding.tekst.text(),
      f"U407: een grootte kiezen wacht niet op kscreen-doctor ({len(_gevraagd407)} keer gevraagd)")

# U353: zoeken in Instellingen vindt ook woorden die op de pagina's staan (taakbalk, fps, opslag, dubbelklikken…).
_mist = []
for _w in ("taakbalk", "dubbelklikken", "fps", "opslag", "schijfruimte", "computernaam", "lettergrootte", "tekstgrootte",
           "vergroten", "standaardapps"):
    venster.paginas["start"].zoek(_w)
    _lay = venster.paginas["start"].zoek_kaart.lay
    _rijen = [_lay.itemAt(i).widget() for i in range(_lay.count())]
    _rijen = [w for w in _rijen if isinstance(w, mod.Rij) and w.titel.text() not in ("Niks gevonden", "Nothing found")]
    if not _rijen:
        _mist.append(_w)
venster.paginas["start"].zoek("")
klopt(not _mist, f"U353: zoeken in Instellingen vindt ook woorden van de pagina's zelf (niet: {_mist})")
# U350: muis/touchpad: lukt het omzetten niet, dan springt de schakelaar terug (Instellingen kijkt opnieuw).
_mp = venster.paginas["muis"]
_ververst = []
_oud_v, _oud_z = _mp.ververs, bi.zet_aanwijzer
_mp.ververs = lambda: _ververst.append(1)
bi.zet_aanwijzer = lambda *a: False
_mp.zet(bi.Aanwijzer("touchpad", "Touchpad", True, True, False, False, 50, True, {"tikken"}), "tikken", True)
wacht()
_mp.ververs, bi.zet_aanwijzer = _oud_v, _oud_z
klopt(_ververst == [1], f"U350: lukt een muis- of touchpadinstelling niet, dan staat de schakelaar weer zoals het echt is ({_ververst})")

# Authentiek BugOS: ontwikkelaarsmodus heeft een eigen pagina (niet verstopt in Updates), en geen pagina stuurt je
# met 'Meer instellingen' naar KDE; dat kan alleen nog via Over deze computer > Geavanceerde instellingen.
from PySide6.QtWidgets import QLabel as _QL, QPushButton as _QPB  # noqa: E402
_v2 = mod.Instellingen("spelen")
_spel_teksten = " ".join(w.text() for w in _v2.paginas["spelen"].findChildren(_QL))
klopt(_v2.stapel.currentWidget().sleutel == "spelen" and ("Ontwikkelaarsmodus" in _spel_teksten or "Developer mode" in _spel_teksten),
      "Gamen en programmeren: eigen pagina met de ontwikkelaarsmodus")
_upd_teksten = " ".join(w.text() for w in _v2.paginas["updates"].findChildren(_QL))
klopt("Ontwikkelaarsmodus" not in _upd_teksten and "Developer mode" not in _upd_teksten,
      "Updates gaat alleen over updates (geen ontwikkelaarsmodus meer)")
_ui_teksten = " ".join(w.text() for w in _v2.paginas["taakbalk"].findChildren(_QL))
klopt("startmenu" in _ui_teksten.lower() or "start menu" in _ui_teksten.lower(), "the taskbar switches are on the Taskbar page (Appearance > Taskbar)")
_kde_knoppen = [k.text() for pg in _v2.paginas.values() for k in pg.findChildren(_QPB)
                if "Meer instellingen" in k.text() or "More settings" in k.text()]
klopt(not _kde_knoppen, f"geen 'Meer instellingen'-knop naar KDE op de pagina's ({_kde_knoppen})")
_over_teksten = " ".join(w.text() for w in _v2.paginas["over"].findChildren(_QL))
klopt("Geavanceerde instellingen" in _over_teksten or "Advanced settings" in _over_teksten,
      "Over deze computer heeft de enige weg naar alle KDE-instellingen")
_v2.close()

# Went back to an older version, with the newer one still below it as the rollback entry (2026-12-18: 12.16 booted on
# top, 12.17 below). Settings said "Restart required, BugOS 2026.12.17" and hid 'Update now'; a restart kept 12.16.
_oud_versies = (bi.VOORBEELD, _sys.bestaat, _sys.draai)
_deploys = {"deployments": [{"booted": True, "version": "2026.12.16", "timestamp": 1765890472},
                            {"booted": False, "version": "2026.12.17", "timestamp": 1765996567}]}
bi.VOORBEELD, _sys.bestaat = False, (lambda naam: True)
_sys.draai = lambda *cmd, **kw: (0, json.dumps(_deploys))
klopt(_sys.versies() == (None, None),
      f"went back: the newer rollback entry is not 'waiting for a restart' ({_sys.versies()!r})")
_deploys["deployments"].insert(0, {"booted": False, "staged": True, "version": "2026.12.18", "timestamp": 1766046800})
klopt(_sys.versies() == ("2026.12.18", None),
      f"went back, then updated: the update on top waits for a restart ({_sys.versies()!r})")
_deploys["deployments"] = [{"booted": False, "version": "2026.12.18", "timestamp": 1766046800},
                           {"booted": True, "version": "2026.12.17", "timestamp": 1765996567}]
klopt(_sys.versies() == ("2026.12.18", None), f"normal update: waits for a restart ({_sys.versies()!r})")
_deploys["deployments"] = [{"booted": True, "version": "2026.12.18", "timestamp": 1766046800},
                           {"booted": False, "version": "2026.12.17", "timestamp": 1765996567}]
klopt(_sys.versies() == (None, "2026.12.17"), f"updated: the previous version to go back to ({_sys.versies()!r})")
bi.VOORBEELD, _sys.bestaat, _sys.draai = _oud_versies

# B264: a setting that could not be saved: a short message, and the page shows again what is really set.
_rows = {
    "Screen off": ("energie", "zet_scherm_uit_na", lambda p: (p.scherm_uit.knoppen[300], p.scherm_uit.knoppen[600])),
    "Sleep": ("energie", "zet_slaap_na", lambda p: (p.slaap.knoppen[3600], p.slaap.knoppen[1800])),
    "Power button": ("energie", "zet_aanuit_knop", lambda p: (p.aanuit.knoppen[bi.KNOP_UIT], p.aanuit.knoppen[bi.KNOP_VRAGEN])),
    "Close the laptop": ("energie", "zet_deksel", lambda p: (p.deksel.knoppen[bi.KNOP_NIETS], p.deksel.knoppen[bi.KNOP_SLAPEN])),
    "Night light": ("scherm", "zet_nachtlicht", lambda p: (p.nacht, None)),
    "Do not disturb": ("meldingen", "zet_niet_storen", lambda p: (p.storen, None)),
    "Quiet during games": ("meldingen", "zet_stil_bij_games", lambda p: (p.games, None)),
    "Sound with a notification": ("meldingen", "zet_meldingsgeluid", lambda p: (p.geluidje, None)),
    "Incoming calls": ("meldingen", "set_priority_calls", lambda p: (p.calls, None)),
    "Notifications of an app": ("meldingen", "zet_app_meldingen", lambda p: (next(iter(p.app_schuifjes.values())), None)),
    "Lock": ("inloggen", "zet_slot_na", lambda p: (p.slot.knoppen[5], p.slot.knoppen[15])),
    "Password after sleep": ("inloggen", "zet_slot_na_slapen", lambda p: (p.slot_slaap, None)),
    "Double-click": ("muis", "zet_dubbelklik", lambda p: (p.dubbel, None)),
    "Snap windows": ("multitasking", "set_snap_windows", lambda p: (p.snap, None)),
    "Extracted files": ("multitasking", "set_extracted_way", lambda p: (p.extracted.knoppen["tab"], p.extracted.knoppen["window"])),
    "Snap suggestions": ("multitasking", "set_snap_assist", lambda p: (p.assist, None)),
}
_message = "Kan de instelling niet opslaan."
_bad = {}
for _name, (_page, _setter, _find) in _rows.items():
    _module = _mt if hasattr(_mt, _setter) else bi
    _real = getattr(_module, _setter)
    venster.ga_naar(_page)
    wacht()
    _p = venster.paginas[_page]
    _p.melding.hide()
    _p.melding.tekst.setText("")
    _button, _was = _find(_p)
    _state = _button.isChecked()
    setattr(_module, _setter, lambda *a: False)
    try:
        _button.click()
        wacht()
    finally:
        setattr(_module, _setter, _real)
    _button, _was = _find(_p)
    _back = _was.isChecked() if _was is not None else _button.isChecked() == _state
    if not _back or _p.melding.isHidden() or _p.melding.tekst.text() != _message:
        _bad[_name] = (f"shows what is set: {_back}", _p.melding.tekst.text())
klopt(not _bad, f"B264: not saved: '{_message}', and the page shows what is really set ({_bad})")

# B480: changed twice in a moment (an arrow key held down on a choice, a double click on a switch): the last one is saved last,
# also when the first takes longer to save.
_choose = {key: (page, setter, lambda p, find=find: [b for b in find(p) if b is not None] * 2)
           for key, (page, setter, find) in _rows.items()}
_choose |= {
    "Power mode": ("energie", "zet_energieprofiel", lambda p: list(p.profielen.values())[:2]),
    "Brightness": ("scherm", "zet_helderheid", lambda p: [(p.helder.veranderd.emit, x) for x in (30, 70)]),
    "Size": ("scherm", "zet_schaal", lambda p: [(p.zet_grootte, x) for x in (1.0, 1.25)]),
    "Light or dark": ("uiterlijk", "zet_donker", lambda p: [(p.zet_thema, x) for x in (True, False)]),
    "True black": ("uiterlijk", "zet_zwart", lambda p: [(p.zet_zwart, x) for x in (True, False)]),
    "Background": ("uiterlijk", "zet_achtergrond", lambda p: [(p.zet_achtergrond, x) for x in ("/a.png", "/b.png")]),
    "Typing": ("toetsenbord", "zet_typen", lambda p: [p.numlock, p.numlock]),
    "Starts by itself": ("opstarten", "zet_opstart", lambda p: [p.lijst.findChild(_bugos_ui.Schuif)] * 2),
    "Pointer": ("muis", "zet_aanwijzer", lambda p: [(p.zet, bi.aanwijzers()[0], "snelheid", x) for x in (0.1, 0.4)]),
}


def _twice(page: str, setter: str, clicks) -> list:
    """Two quick changes, the first slow to save: what was asked, in the order in which it was saved."""
    module = _mt if hasattr(_mt, setter) else bi
    real, asked, saved, lock = getattr(module, setter), [], [], threading.Lock()

    def save(*a, **_k):
        with lock:
            asked.append(a)
            first = len(asked) == 1
        time.sleep(0.12 if first else 0)
        saved.append(a)
        return True

    venster.ga_naar(page)
    wacht()
    setattr(module, setter, save)
    try:
        for click in clicks(venster.paginas[page]):
            click[0](*click[1:]) if isinstance(click, tuple) else click.click()
            app.processEvents()
        wacht()
    finally:
        setattr(module, setter, real)
    venster.paginas[page].ververs()
    wacht()
    return [asked, saved]


_bad = {name: r for name, x in _choose.items() if not ((r := _twice(*x))[0] == r[1] and len(r[1]) >= 2)}
klopt(not _bad, f"B480: changed twice in a moment: saved in that order, so the last one counts ({_bad})")

# While a change is being saved, the page can still read how it was. It reads again after that.
_p = venster.paginas["energie"]
_p.slaap.knoppen[600].click()
wacht()
_save, _read = bi.zet_slaap_na, bi.slaap_na


def _slow_save(s: int) -> bool:
    time.sleep(0.15)
    return _save(s)


def _slow_read() -> int:
    s = _read()
    time.sleep(0.15)
    return s


_shown = {}
for _name in ("reads while it saves", "saves while it reads"):
    _to = 3600 if _name.startswith("reads") else 1800
    bi.zet_slaap_na, bi.slaap_na = (_slow_save, _read) if _name.startswith("reads") else (_save, _slow_read)
    try:
        if _name.startswith("reads"):
            _p.slaap.knoppen[_to].click()
            _p.ververs()
        else:
            _p.ververs()
            time.sleep(0.05)
            _p.slaap.knoppen[_to].click()
        wacht()
        wacht()
    finally:
        bi.zet_slaap_na, bi.slaap_na = _save, _read
    _shown[_name] = (_read() == _to, next((v for v, b in _p.slaap.knoppen.items() if b.isChecked()), None) == _to)
klopt(all(x == (True, True) for x in _shown.values()),
      f"B480: a page that reads and saves at the same moment shows what is set in the end (saved, shown: {_shown})")

# And the next setting does it too: what a page changes goes through in_order (or save_setting), unless the control is off until
# it is saved, or a window asked first.
_ASKED = {"kies_regio", "zet_toetsenborden", "zet_inlogscherm", "klok_zetten", "kies_zone_uit", "kies_taal", "zet_foto", "weg_foto",
          "wijzig_naam", "wijzig_wachtwoord", "zet_soort", "nieuw_wachtwoord_voor", "zet_auto", "kies_programma", "bewaren", "menu",
          "klaar", "rename", "_kies"}
_loose = []
for _file in sorted(PY.glob("bugos_settings_*.py")):
    _tree = ast.parse(_file.read_text(encoding="utf-8"))
    for _fn in (n for n in ast.walk(_tree) if isinstance(n, ast.FunctionDef)):
        _text = ast.unparse(_fn)
        if re.search(r"setEnabled\(False\)|set_busy\(True\)|zet_slot\(True\)|self\.(busy|bezig|_sdr_busy|shortcuts_busy) = True", _text):
            continue
        for _call in (n for n in ast.walk(_fn) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "op_achtergrond"):
            if re.search(r"\.(zet|set|kies)_|\bwerk\(", ast.unparse(_call.args[1])) and _fn.name not in _ASKED:
                _loose.append(f"{_file.name}:{_call.lineno} {_fn.name}: {ast.unparse(_call.args[1])}")
klopt(not _loose, f"B480: every change of a page goes in order ({sorted(set(_loose))})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
