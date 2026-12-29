#!/usr/bin/env python3
"""Test van Geluid, Scherm, Energie en Uiterlijk in BugOS Instellingen, zonder KDE: de microfoon, de schermen
(resolutie, draaien, een tweede scherm, 'Dit beeld houden?' met een vangnet), de tijd op de batterij en de achtergrond.

Er verandert niets aan je computer: de opdrachten (pactl, kscreen-doctor, systemd-run, busctl,
plasma-apply-wallpaperimage) worden opgevangen (bi.draai vervangen); de pagina's draaien in de voorbeeldstand.
De voorbeelduitvoer is echte uitvoer uit de test-VM (zie de spec sound-display).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_native_sound_display.py
"""

from __future__ import annotations

import copy
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-sound-display-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="nl_NL.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"),
                  XDG_CONFIG_HOME=str(TMP / ".config"), XDG_DATA_HOME=str(TMP / ".local" / "share"),
                  BUGOS_ACHTERGRONDEN=str(ROOT / "system_files" / "usr" / "share" / "wallpapers" / "bugos" / "contents"))
os.environ.pop("BUGOS_VB_SCHERMEN", None)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

import bugos_config as bi  # noqa: E402
import bugos_config_scherm as bcs  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import fake_kscreen  # noqa: E402

bcs.HERLEES_WACHT = 0   # niet echt wachten tussen twee keer kijken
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


# ------------------------------------------------------------------ echte uitvoer uit de test-VM ---
# kscreen-doctor -j (KDE 6.8.2, QEMU 'Virtual-1'): 26 standen, id's als tekst en niet op volgorde; de voorkeur is '1'
# (2880x1800@75), nu staat '12' (1920x1200 @ 59,88); refreshRate is soms een geheel getal.
_VM_STANDEN = [("1", 2880, 1800, 75), ("2", 2880, 1800, 59.95899963378906), ("3", 2560, 1600, 59.987998962402344),
               ("4", 2560, 1440, 59.95100021362305), ("5", 2048, 1536, 60), ("6", 1920, 1440, 60),
               ("7", 1856, 1392, 60), ("8", 1792, 1344, 60), ("9", 2048, 1152, 60), ("10", 1920, 1200, 74.93000030517578),
               ("11", 1920, 1080, 74.9729995727539), ("12", 1920, 1200, 59.8849983215332),
               ("13", 1920, 1080, 60), ("14", 1600, 1200, 60), ("15", 1680, 1050, 59.95399856567383),
               ("16", 1400, 1050, 59.97800064086914), ("17", 1600, 900, 59.946998596191406), ("18", 1280, 1024, 60),
               ("19", 1440, 900, 59.887001037597656), ("20", 1280, 960, 60), ("21", 1280, 800, 59.81000137329102),
               ("22", 1280, 768, 59.869998931884766), ("23", 1280, 720, 60), ("24", 1024, 768, 60),
               ("25", 800, 600, 60.31700134277344), ("26", 640, 480, 59.94000244140625)]
_volgorde = [12, 1, 26, 3, 2, 5, 4, 7, 6, 9, 8, 11, 10, 13, 15, 14, 17, 16, 19, 18, 21, 20, 23, 22, 25, 24]
VM_KSCREEN = {
    "outputs": [{
        "brightness": 1, "clones": [], "connected": True, "currentModeId": "12", "enabled": True,
        "followPreferredMode": False, "iccProfilePath": "", "icon": "", "id": 1,
        "modes": [{"id": i, "name": f"{b}x{h}@{round(hz)}", "refreshRate": hz, "size": {"height": h, "width": b}}
                  for n in _volgorde for i, b, h, hz in [_VM_STANDEN[n - 1]]],
        "name": "Virtual-1", "pos": {"x": 0, "y": 0}, "preferredModes": ["1"], "priority": 1, "replicationSource": 0,
        "rotation": 1, "scale": 1.25, "size": {"height": 1200, "width": 1920}, "sizeMM": {"height": 457, "width": 731},
        "type": 0}],
    "screen": {"currentSize": {"height": 960, "width": 1536}, "id": 0, "maxActiveOutputsCount": 1,
               "maxSize": {"height": 64000, "width": 64000}, "minSize": {"height": 0, "width": 0}},
    "tabletModeAvailable": False, "tabletModeEngaged": False}
os.environ["BUGOS_VB_SCHERMEN"] = "2"
TWEE = bcs._voorbeeld_schermen()
del os.environ["BUGOS_VB_SCHERMEN"]
EEN_VB = copy.deepcopy(bi._VB["kscreen"])


def ks(data) -> str:
    return json.dumps(data)


def ks_fake(staat: dict, log: list | None = None, tekst: str = ""):
    """Een nep-kscreen-doctor: '-j' geeft 'staat'; een verandering doet hij echt op 'staat' (zoals KWin)."""
    def antwoord(cmd):
        if cmd[0] != "kscreen-doctor":
            return 0, ""
        if cmd[1:] == ("-j",):
            return 0, json.dumps(staat)
        if cmd[1:] == ("-o",):
            return 0, "".join(f"Output: {o['id']} {o['name']} uuid-{o['name']}\n" for o in staat["outputs"])
        if log is not None:
            log.append(cmd[1:])
        oud = bi._VB.get("kscreen")
        bi._VB["kscreen"] = staat
        bcs._voorbeeld_toepassen(list(cmd[1:]))
        bi._VB["kscreen"] = oud
        return 0, tekst
    return antwoord


# ====================================================================================== schermen: basis ===
# 17: de echte VM-uitvoer lezen
_vm = bi.lees_beeldschermen(ks(VM_KSCREEN))
_s = _vm[0] if _vm else None
klopt(len(_vm) == 1 and _s.naam == "Virtual-1" and _s.stand_id == "12" and len(_s.standen) == 26 and _s.schaal == 1.25
      and _s.hoofd and (_s.breed, _s.hoog) == (1920, 1200) and _s.soort == "anders" and _s.logisch == (1536, 960)
      and _s.voorkeur_id == "1", "17: kscreen-doctor -j uit de VM: één scherm, stand 12, 26 standen, 125 %, 1536x960 logisch")
klopt(bi.lees_beeldschermen("geen json") == [] and bi.lees_beeldschermen("{}") == [] and
      bi.lees_beeldschermen(ks({"outputs": [{"name": "X", "connected": False}]})) == [],
      "17: rare uitvoer, geen schermen of alleen losgekoppelde: geen schermen (geen fout)")
_opd, _uit = vang(bi.beeldschermen, antwoord=lambda c: (0, ks(VM_KSCREEN)))
klopt(_opd == [("kscreen-doctor", "-j")] and _uit and _uit[0].naam == "Virtual-1", "17: beeldschermen vraagt kscreen-doctor -j")
_opd, _uit = vang(bi.beeldschermen, antwoord=lambda c: (127, ""))
klopt(_uit is None, "17: zonder kscreen-doctor: None (dan alleen de grootte, zoals vroeger)")

# 20: de grootste grootte uit de echte beeldpunten (P2)
def _met_maat(b, h):
    s = copy.deepcopy(_s)
    s.breed, s.hoog = b, h
    return s


_gs = [bi.grootste_schaal(_met_maat(*m)) for m in ((1920, 1200), (1280, 800), (3840, 2160), (1200, 1920), (1366, 768))]
klopt(_gs == [1.5, 1.0, 2.0, 1.0, 1.0], f"20: grootste grootte: 1920x1200 150 %, 1280x800 100 %, 4K 200 %, gedraaid 100 % ({_gs})")

# 23: alleen stappen uit de lijst; met één stap die niet mag, draait er niets
for _stap in ("output.X.scale.0.1", "output.-X.enable", "output.a b.enable", "output.X.mode.1;rm", "output.X.rotation.sideways",
              "output.X.scale.1.1", "output.X.mirror.-d", "output.X.position.1,2;x", "output.X.Y.enable", "--help"):
    klopt(not bi.geldige_stap(_stap), f"23: geen geldige stap: {_stap!r}")
for _stap in ("output.HDMI-A-1.mode.12", "output.eDP-1.rotation.left", "output.eDP-1.scale.1.25", "output.eDP-1.scale.2",
              "output.DP-2.position.-1920,0", "output.HDMI-A-1.mirror.eDP-1", "output.HDMI-A-1.mirror.none",
              "output.eDP-1.primary", "output.eDP-1.priority.100", "output.eDP-1.disable"):
    klopt(bi.geldige_stap(_stap), f"23: geldige stap: {_stap!r}")
_opd, _ok = vang(bi.pas_toe, ["output.Virtual-1.mode.12", "output.Virtual-1.scale.0.1"])
klopt(_ok is False and _opd == [], "23: pas_toe met één stap die niet mag: niets gedraaid")
# I2: terugzetten mag de grootte van nu (ook 110 % uit KDE), maar nog steeds niets geks
klopt(bi.geldige_herstel("output.eDP-1.scale.1.1") and bi.geldige_herstel("output.eDP-1.scale.2.25")
      and not bi.geldige_herstel("output.eDP-1.scale.0.1") and not bi.geldige_herstel("output.eDP-1.scale.9")
      and not bi.geldige_herstel("output.-x.enable") and not bi.geldige_herstel("output.x.mode.1;y"),
      "I2: herstel-stappen: 110 % en 225 % mogen, 10 %, 900 % en rare namen niet")

# 24b: elke aanroep van kscreen-doctor (lezen, toepassen, controleren, grootte) krijgt KSCREEN_TIJD. In de VM duurde
# 'kscreen-doctor -j' 12 s; met 8 s voor de controle zette BugOS gelukt spiegelen en uitbreiden weer terug.
def _tijden(functie, *args):
    """Roep functie aan met een nep-draai en geef de timeout van elke kscreen-doctor-aanroep."""
    oud = (bi.VOORBEELD, bi.draai, shutil.which)
    tijden: list = []
    staat = copy.deepcopy(VM_KSCREEN)
    nep = ks_fake(staat)

    def draai(*cmd, **kw):
        if cmd[0] == "kscreen-doctor":
            tijden.append(kw.get("timeout"))
        return nep(cmd)
    bi.VOORBEELD, bi.draai = False, draai
    shutil.which = lambda naam, *a, **k: "/usr/bin/" + naam
    try:
        functie(*args)
    finally:
        bi.VOORBEELD, bi.draai, shutil.which = oud
    return tijden


klopt(bcs.KSCREEN_TIJD >= 20, f"24b: kscreen-doctor krijgt ruim de tijd ({bcs.KSCREEN_TIJD} s, in de VM duurde het 12 s)")
for _naam, _f, _a in (("beeldschermen", bi.beeldschermen, ()), ("schaal", bcs.schaal, ()),
                      ("pas_toe", bi.pas_toe, (["output.Virtual-1.mode.21"],)),
                      ("scherm_wijzigen", bi.scherm_wijzigen, (["output.Virtual-1.mirror.none"],))):
    _t = _tijden(_f, *_a)
    klopt(_t and all(x == bcs.KSCREEN_TIJD for x in _t),
          f"24b: {_naam}: elke kscreen-doctor-aanroep krijgt {bcs.KSCREEN_TIJD} s ({_t})")

# 24: kscreen-doctor zegt altijd 'gelukt'; pas_toe kijkt zelf
_staat = copy.deepcopy(VM_KSCREEN)
_opd, _ok = vang(bi.pas_toe, ["output.Virtual-1.mode.21"],
                 antwoord=lambda c: (0, "Output mode 1x1@60 not found.\n") if c[1:] != ("-j",) else (0, ks(_staat)))
klopt(_ok is False, "24: 'Output mode … not found.' met code 0: niet gelukt")
_opd, _ok = vang(bi.pas_toe, ["output.Virtual-1.mode.21"],
                 antwoord=lambda c: (0, "") if c[1:] != ("-j",) else (0, ks(_staat)))
klopt(_ok is False and _opd.count(("kscreen-doctor", "-j")) == 2,
      f"24: na de stap staat het er niet (twee keer gekeken): niet gelukt ({len(_opd)} opdrachten)")
_staat = copy.deepcopy(VM_KSCREEN)
_opd, _ok = vang(bi.pas_toe, ["output.Virtual-1.mode.21"], antwoord=ks_fake(_staat))
klopt(_ok is True and ("kscreen-doctor", "output.Virtual-1.mode.21") in _opd, "24: de stap staat er echt: gelukt")
_staat = copy.deepcopy(VM_KSCREEN)
_opd, _ok = vang(bi.zet_schaal, 1.5, antwoord=lambda c: (0, "") if c[1:] != ("-j",) else (0, ks(_staat)))
klopt(_ok is False, "24/P1: zet_schaal(1.5) en kscreen-doctor deed niets (wel code 0): niet gelukt")
_opd, _ok = vang(bi.zet_schaal, 1.5, antwoord=ks_fake(_staat))
klopt(_ok is True and ("kscreen-doctor", "output.Virtual-1.scale.1.5") in _opd, "24: zet_schaal(1.5) lukt echt")
_opd, _ok = vang(bi.zet_schaal, 1.3, antwoord=ks_fake(_staat))
klopt(_ok is False and _opd == [], "24/P4: zet_schaal met een grootte die niet in de lijst staat: niets gedraaid")
_opd, _ok = vang(bi.pas_toe, ["output.Virtual-1.scale.1.1"], antwoord=ks_fake(copy.deepcopy(VM_KSCREEN)))
klopt(_ok is False and _opd == [], "I2: 110 % mag niet als keuze (alleen als herstel)")


# ================================================================================ schermen: één scherm ===
# 19: resoluties en verversingen
_r = bi.resoluties(_s)
klopt(_r[0] == (2880, 1800, True) and len(_r) == len({(b, h) for b, h, _a in _r}) == 23
      and [b * h for b, h, _a in _r] == sorted((b * h for b, h, _a in _r), reverse=True)
      and sum(1 for *_x, a in _r if a) == 1, f"19: resoluties: uniek, de grootste eerst, 'aanbevolen' bij de voorkeur ({_r[:3]})")
klopt(bi.verversingen(_s, 1920, 1200) == [("12", 60), ("10", 75)], f"19: verversingen bij 1920x1200 ({bi.verversingen(_s, 1920, 1200)})")
_tv = [x for x in bi.lees_beeldschermen(ks(TWEE)) if x.naam == "HDMI-A-1"][0]
klopt(bi.verversingen(_tv, 3840, 2160) == [("11", 30), ("12", 60)], "19: 4K-tv: 30 en 60 Hz (59,94 heet 60)")
_veel = copy.deepcopy(_tv)
_veel.standen = [bi.Stand(i, 1920, 1080, hz) for i, hz in (("a", 60.0), ("b", 59.94), ("c", 50.0), ("d", 30.0),
                                                           ("e", 24.0), ("f", 120.0), ("g", 144.0))]
_veel.stand_id = "e"
_v = bi.verversingen(_veel, 1920, 1080)
klopt(_v == [("e", 24), ("c", 50), ("a", 60), ("f", 120), ("g", 144)],
      f"19: 59,94 en 60 zijn één knop (de hoogste telt); meer dan 4: de 4 hoogste en die van nu ({_v})")
klopt(bi.stand_voor(_s, 1920, 1080) == "13" and bi.stand_voor(_s, 1920, 1200, 75) == "10"
      and bi.stand_voor(_s, 2880, 1800) == "2" and bi.stand_voor(_s, 999, 1) == "",
      "19: stand_voor: de Hz van nu als het kan, anders de hoogste; een onbekende resolutie: niets")

# 22: terugzetten precies zoals in de VM getest (één opdracht, 144 ms, niets veranderd)
_h = bi.stappen_herstel(_vm)
klopt(_h == ["output.Virtual-1.enable", "output.Virtual-1.mode.1920x1200@59.885", "output.Virtual-1.rotation.none",
             "output.Virtual-1.scale.1.25", "output.Virtual-1.position.0,0", "output.Virtual-1.mirror.none",
             "output.Virtual-1.priority.100"] and all(bi.geldige_herstel(x) for x in _h), f"22: herstel-stappen voor de VM ({_h})")
_110 = copy.deepcopy(VM_KSCREEN)
_110["outputs"][0]["scale"] = 1.1
_h110 = bi.stappen_herstel(bi.lees_beeldschermen(ks(_110)))
klopt("output.Virtual-1.scale.1.1" in _h110 and all(bi.geldige_herstel(x) for x in _h110),
      "I2: een grootte van 110 % (uit KDE) kan terug")

# 25: het vangnet van systemd
_opd, _e = vang(bi.vangnet_aan, _h)
_c = _opd[0] if _opd else ()
klopt(_e and _e.startswith("bugos-scherm-terug-") and _c[:4] == ("systemd-run", "--user", "--quiet", f"--unit={_e}")
      and f"--on-active={bcs.EERSTE_VANGNET}" in _c
      and list(_c[_c.index("--") + 1:]) == ["/usr/libexec/bugos-display-revert", _e, *_h],
      f"25: vangnet: systemd-run --user … --on-active={bcs.EERSTE_VANGNET} -- bugos-display-revert <naam> <herstel> ({_c[:6]})")
klopt("--timer-property=AccuracySec=1s" in _c, f"25: the timer goes off when it says, not up to a minute later ({_c[4:9]})")
# Het vangnet mag pas afgaan als toepassen en twee keer controleren (elk KSCREEN_TIJD) en de vraag (15 s) voorbij
# zijn; anders zet de timer een gelukte verandering terug terwijl BugOS nog kijkt.
klopt(bcs.EERSTE_VANGNET >= 3 * bcs.KSCREEN_TIJD + 15,
      f"25: het vangnet ({bcs.EERSTE_VANGNET} s) wacht langer dan toepassen + controleren + de vraag")
_opd, _e2 = vang(bi.vangnet_aan, _h)
klopt(_e2 != _e, "25: elk vangnet heeft een eigen naam (ook binnen dezelfde seconde)")
klopt(vang(bi.vangnet_aan, _h, antwoord=lambda c: (1, ""))[1] is None, "25: systemd-run lukt niet: geen vangnet (None)")
_opd, _ = vang(bi.vangnet_aan, _h + ["output.x.scale.0.1"])
klopt(_ == None and _opd == [], "I2c: het vangnet zet alleen geldige herstel-stappen")  # noqa: E711
_opd, _ok = vang(bi.vangnet_uit, "bugos-scherm-terug-1-2-3")
klopt(_ok and _opd == [("systemctl", "--user", "stop", f"bugos-scherm-terug-1-2-3.{x}") for x in ("timer", "service")],
      f"25: vangnet uit: systemctl --user stop ….timer, and ….service: it may be busy or wait for a monitor ({_opd})")
klopt(vang(bi.vangnet_uit, "bugos-scherm-terug-1-2-3", antwoord=lambda c: (5, "") if c[-1].endswith(".service") else (0, ""))[1] is True
      and vang(bi.vangnet_uit, "bugos-scherm-terug-1-2-3", antwoord=lambda c: (5, "") if c[-1].endswith(".timer") else (0, ""))[1] is False,
      "25: only the timer says whether it was still there: without its timer systemd forgets the service")
klopt(vang(bi.vangnet_uit, None)[1] is True and vang(bi.vangnet_uit, "x; rm")[0] == [], "25: geen vangnet: niets; een rare naam: niets")
# I3: als de vraag opengaat een verse timer (eerst de nieuwe, dan de oude uit)
_opd, _n = vang(bi.vangnet_opnieuw, "bugos-scherm-terug-1-2-3", _h, 30)
klopt(_n and _n != "bugos-scherm-terug-1-2-3" and _opd[0][0] == "systemd-run" and "--on-active=30" in _opd[0]
      and _opd[1][:4] == ("systemctl", "--user", "stop", "bugos-scherm-terug-1-2-3.timer"),
      "I3: de vraag gaat open: eerst een nieuwe timer (30 s), dan de oude uit")
_opd, _n = vang(bi.vangnet_opnieuw, "bugos-scherm-terug-1-2-3", _h, 30, antwoord=lambda c: (1, ""))
klopt(_n == "bugos-scherm-terug-1-2-3" and not any(c[0] == "systemctl" for c in _opd), "I3: lukt de nieuwe niet, dan blijft de oude")

# 26: een verandering die niet lukt
_staat = copy.deepcopy(VM_KSCREEN)


def _mislukt_dan_herstel(cmd):
    if cmd[0] == "kscreen-doctor" and cmd[1:] == ("-j",):
        return 0, ks(_staat)
    if cmd[0] == "kscreen-doctor" and "output.Virtual-1.mode.21" in cmd:
        return 0, "applying config failed!\n"
    return 0, ""


_opd, _w = vang(bi.scherm_wijzigen, ["output.Virtual-1.mode.21"], antwoord=_mislukt_dan_herstel)
_na = [c for c in _opd if c[1:] not in (("-j",), ("-o",))]
_h_now = [x.replace("1920x1200@59.885", "12") for x in _h]     # with the number that the resolution has now
klopt(_w.gelukt is False and _w.terug and _w.vangnet is None and _na[0][0] == "systemd-run"
      and _na[1] == ("kscreen-doctor", "output.Virtual-1.mode.21") and _na[2] == ("kscreen-doctor", *_h_now)
      and _na[3][:3] == ("systemctl", "--user", "stop"),
      f"26: mislukt: vangnet aan, de stap, terugzetten, en dan pas het vangnet uit ({[c[:2] for c in _na]})")
_opd, _w = vang(bi.scherm_wijzigen, ["output.Virtual-1.mode.21"],
                antwoord=lambda c: (0, ks(_staat)) if c[1:] == ("-j",) else (0, "failed\n") if c[0] == "kscreen-doctor" else (0, ""))
klopt(_w.gelukt is False and not _w.terug and _w.vangnet and not any(c[0] == "systemctl" for c in _opd),
      "I2: mislukt en terugzetten lukt ook niet: het vangnet blijft staan (geen systemctl stop)")
_opd, _w = vang(bi.scherm_wijzigen, ["output.Virtual-1.primary"], antwoord=ks_fake(copy.deepcopy(VM_KSCREEN)))
klopt(_w.gelukt and not _w.risico and not any(c[0] == "systemd-run" for c in _opd), "26: hoofdscherm kiezen is geen risico: geen vangnet")
_staat = copy.deepcopy(VM_KSCREEN)
_opd, _w = vang(bi.scherm_wijzigen, ["output.Virtual-1.rotation.left"], antwoord=ks_fake(_staat))
klopt(_w.gelukt and _w.risico and _w.vangnet and _staat["outputs"][0]["rotation"] == 2
      and _staat["outputs"][0]["size"] == {"width": 1200, "height": 1920}, "26: draaien lukt (met vangnet); breedte en hoogte wisselen")
_opd, _ok = vang(bi.scherm_terug, _w.herstel, _w.vangnet, antwoord=ks_fake(_staat))
klopt(_ok and _staat["outputs"][0]["rotation"] == 1 and _opd[-1][:3] == ("systemctl", "--user", "stop"),
      "26: 'Terugzetten': weer gewoon, en het vangnet uit")


# ============================================================================== schermen: meer schermen ===
def twee(**anders) -> dict:
    """Het voorbeeld met een tv; anders={'HDMI-A-1': {...}} verandert velden van een scherm."""
    d = copy.deepcopy(TWEE)
    for o in d["outputs"]:
        o.update(anders.get(o["name"], {}))
    return d


# 18: twee schermen lezen: volgorde, soort, hoofdscherm, en hoe ze samen staan
_l2 = bi.lees_beeldschermen(ks(TWEE))
klopt([s.naam for s in _l2] == ["eDP-1", "HDMI-A-1"] and [s.soort for s in _l2] == ["ingebouwd", "hdmi"]
      and _l2[0].hoofd and not _l2[1].hoofd and bi.schermstand(_l2) == "uitbreiden" and _l2[0].logisch == (1536, 960),
      "18: twee schermen: eerst de laptop, dan de tv; de laptop is het hoofdscherm; uitgebreid")
klopt(bi.schermstand(bi.lees_beeldschermen(ks(twee(**{"HDMI-A-1": {"replicationSource": 1}})))) == "kopie"
      and bi.schermstand(bi.lees_beeldschermen(ks(twee(**{"HDMI-A-1": {"enabled": False}})))) == "alleen:eDP-1",
      "18: de tv doet de laptop na: 'kopie'; de tv uit: 'alleen:eDP-1'")
_l2r = bi.lees_beeldschermen(ks(twee(**{"eDP-1": {"pos": {"x": 1920, "y": 0}}, "HDMI-A-1": {"pos": {"x": 0, "y": 0}}})))
klopt([s.naam for s in _l2r] == ["HDMI-A-1", "eDP-1"] and bi.schermnummers(_l2r) == {"eDP-1": 1, "HDMI-A-1": 2}
      and bi.schermnummers(bi.lees_beeldschermen(ks(twee(**{"eDP-1": {"enabled": False}})))) == {"eDP-1": 1, "HDMI-A-1": 2},
      "18: de nummers blijven vast (de laptop 1, de tv 2), ook als de tv links staat of de laptop uit is")
_lu = bi.lees_beeldschermen(ks(twee(**{"eDP-1": {"enabled": False}})))
klopt([s.naam for s in _lu] == ["HDMI-A-1", "eDP-1"] and _lu[0].hoofd and not _lu[1].hoofd
      and bi.lees_beeldschermen(ks(twee(**{"eDP-1": {"enabled": False, "priority": 1}, "HDMI-A-1": {"priority": 2}})))[0].hoofd,
      "18: staat het hoofdscherm uit, dan is het eerste scherm dat aan staat het hoofdscherm")

# 21: de stappen, precies
klopt(bi.stappen_alleen(_l2, "HDMI-A-1") == ["output.HDMI-A-1.enable", "output.HDMI-A-1.mirror.none",
                                              "output.HDMI-A-1.position.0,0", "output.eDP-1.disable",
                                              "output.eDP-1.priority.1", "output.HDMI-A-1.priority.100"],
      f"21: alleen de tv ({bi.stappen_alleen(_l2, 'HDMI-A-1')})")
_order2 = ["output.eDP-1.priority.100", "output.HDMI-A-1.priority.100"]   # the laptop first (bugos_screen_order.steps)
klopt(bi.stappen_kopie(_l2) == ["output.eDP-1.enable", "output.eDP-1.mirror.none", "output.HDMI-A-1.enable",
                                "output.HDMI-A-1.mirror.eDP-1"] + _order2, f"21: hetzelfde beeld ({bi.stappen_kopie(_l2)})")
klopt(bi.stappen_uitbreiden(_l2) == ["output.eDP-1.enable", "output.eDP-1.mirror.none", "output.HDMI-A-1.enable",
                                     "output.HDMI-A-1.mirror.none"] + _order2,
      "21: uitbreiden terwijl ze al netjes naast elkaar staan: geen nieuwe plekken")
_over = bi.lees_beeldschermen(ks(twee(**{"HDMI-A-1": {"pos": {"x": 0, "y": 0}, "replicationSource": 1}})))
klopt(bi.stappen_uitbreiden(_over)[-4:] == ["output.eDP-1.position.0,0", "output.HDMI-A-1.position.1536,0"] + _order2,
      f"21: uitbreiden na 'hetzelfde beeld': de tv rechts naast de laptop ({bi.stappen_uitbreiden(_over)[-4:]})")
_plek = {k: bi.stappen_plek(_l2, "HDMI-A-1", k) for k in ("rechts", "links", "boven", "onder")}
klopt(_plek["links"] == ["output.eDP-1.position.1920,0", "output.HDMI-A-1.position.0,0"]
      and _plek["rechts"] == ["output.eDP-1.position.0,0", "output.HDMI-A-1.position.1536,0"]
      and _plek["boven"] == ["output.eDP-1.position.0,1080", "output.HDMI-A-1.position.0,0"]
      and _plek["onder"] == ["output.eDP-1.position.0,0", "output.HDMI-A-1.position.0,960"]
      and bi.stappen_plek(_l2, "eDP-1", "links") == [] and bi.stappen_plek(_l2, "HDMI-A-1", "schuin") == [],
      f"21: waar staat de tv: links, rechts, boven, onder (alles begint bij 0,0); het hoofdscherm zelf: niets ({_plek})")
klopt(bi.huidige_kant(_l2, "HDMI-A-1") == "rechts" and bi.huidige_kant(_l2, "eDP-1") is None
      and bi.huidige_kant(_l2r, "HDMI-A-1") == "links", "21: huidige_kant: de tv staat rechts (of links)")
_drie = twee()
_drie["outputs"].append(dict(copy.deepcopy(TWEE["outputs"][1]), id=3, name="DP-2", type=0, pos={"x": 3456, "y": 0}))
_l3 = bi.lees_beeldschermen(ks(_drie))
_p3 = bi.stappen_plek(_l3, "DP-2", "links")
klopt(_p3 == ["output.eDP-1.position.1920,0", "output.HDMI-A-1.position.3456,0", "output.DP-2.position.0,0"],
      f"C4: drie schermen, de derde naar links: voorbij alles wat er al staat, niets over elkaar ({_p3})")

# I4: een scherm wordt groter of kleiner: de andere schuiven mee (geen gat, niet over elkaar)
klopt(bi.plekken_na(_l2, ["output.HDMI-A-1.scale.2"]) == [],
      "I4: de tv naar 200 %: de tv blijft op x=1536 (hij staat rechts; links verandert niets)")
klopt(bi.plekken_na(_l2, ["output.eDP-1.mode.4", "output.eDP-1.scale.1"]) == ["output.HDMI-A-1.position.1280,0"],
      f"I4: de laptop naar 1280x800 op 100 %: de tv schuift naar x=1280 ({bi.plekken_na(_l2, ['output.eDP-1.mode.4', 'output.eDP-1.scale.1'])})")
klopt(bi.plekken_na(_l2r, ["output.HDMI-A-1.scale.2"]) == ["output.eDP-1.position.960,0"],
      "I4: de tv links naar 200 % (960 breed): de laptop schuift mee naar x=960")
klopt(bi.plekken_na(_l2, ["output.eDP-1.rotation.left"]) == ["output.HDMI-A-1.position.960,0"],
      "I4: de laptop op zijn kant (960 breed): de tv schuift naar x=960")
klopt(bi.plekken_na(bi.lees_beeldschermen(ks(twee(**{"HDMI-A-1": {"replicationSource": 1}}))),
                    ["output.eDP-1.scale.1"]) == [] and bi.plekken_na(_vm, ["output.Virtual-1.scale.1"]) == [],
      "I4: hetzelfde beeld of maar één scherm: geen plekken")
_staat = twee()
_opd, _ok = vang(bi.zet_schaal, 1.0, "eDP-1", antwoord=ks_fake(_staat))
klopt(_ok and ("kscreen-doctor", "output.eDP-1.scale.1", "output.HDMI-A-1.position.1920,0") in _opd
      and _staat["outputs"][1]["pos"] == {"x": 1920, "y": 0} and _staat["outputs"][1]["scale"] == 1.0,
      "I4: de laptop naar 100 % (1920 breed): in dezelfde opdracht schuift de tv naar x=1920")
_staat = twee()
_opd, _w = vang(bi.scherm_wijzigen, ["output.eDP-1.mode.4"], antwoord=ks_fake(_staat))
klopt(_w.gelukt and _staat["outputs"][1]["pos"]["x"] == 1024, "I4: andere resolutie op de laptop: de tv schuift mee (x=1024)")

# I5: 'Uitbreiden' na 'Alleen 1': de tv staat uit; zonder bruikbare stand de aanbevolen stand
_uit = bi.lees_beeldschermen(ks(twee(**{"HDMI-A-1": {"enabled": False, "currentModeId": "", "size": {"width": 0, "height": 0}}})))
_u = bi.stappen_uitbreiden(_uit)
klopt(_u == ["output.eDP-1.enable", "output.eDP-1.mirror.none", "output.HDMI-A-1.enable", "output.HDMI-A-1.mirror.none",
             "output.HDMI-A-1.mode.12", "output.eDP-1.position.0,0", "output.HDMI-A-1.position.1536,0"] + _order2,
      f"I5: de tv weer aan met zijn aanbevolen stand (4K), rechts van de laptop ({_u})")
_geen = bi.lees_beeldschermen(ks(twee(**{"HDMI-A-1": {"enabled": False, "currentModeId": "", "modes": [],
                                                       "preferredModes": [], "size": {"width": 0, "height": 0}}})))
_g = bi.stappen_uitbreiden(_geen)
klopt("output.HDMI-A-1.enable" in _g and not any(s.startswith("output.HDMI-A-1.position") for s in _g)
      and not any(".mode." in s for s in _g), f"I5: zonder enige stand: aanzetten zonder plek ({_g})")
_staat = twee(**{"HDMI-A-1": {"enabled": False}})
_opd, _w = vang(bi.scherm_wijzigen, bi.stappen_uitbreiden(bi.lees_beeldschermen(ks(_staat))), antwoord=ks_fake(_staat))
klopt(_w.gelukt and _w.risico and _staat["outputs"][1]["enabled"], "I5: 'Uitbreiden' na 'Alleen 1' lukt (met vangnet)")
_h2 = bi.stappen_herstel(_uit)
klopt(_h2[-3:] == ["output.HDMI-A-1.disable", "output.eDP-1.priority.100", "output.HDMI-A-1.priority.2"]
      and all(bi.geldige_herstel(x) for x in _h2),
      f"22: terugzetten met een scherm dat uit staat: dat gaat weer uit, en het hoofdscherm blijft ({_h2[-3:]})")


# B207: which screen is the main one. KWin counts from 0 until the screens are changed for the first time.
_new = fake_kscreen.Screens([fake_kscreen.output(1, "eDP-1", 0), fake_kscreen.output(2, "HDMI-A-1", 1, x=1920)])
klopt([(s.naam, s.hoofd) for s in bi.lees_beeldschermen(_new.json())] == [("eDP-1", True), ("HDMI-A-1", False)],
      f"B207: screens that were never changed (0 and 1): the one with 0 is the main one, and only that one "
      f"({[(s.naam, s.hoofd) for s in bi.lees_beeldschermen(_new.json())]})")
_none = [{k: v for k, v in o.items() if k != "priority"} for o in fake_kscreen.starts()[0]]
klopt([s.hoofd for s in bi.lees_beeldschermen(ks({"outputs": _none}))] == [True, False],
      "B207: without numbers the first screen is the main one")


def _doctor(screens):
    """The answers of kscreen-doctor for these screens."""
    def answer(cmd):
        if cmd[0] != "kscreen-doctor":
            return 0, ""
        if cmd[1:] == ("-j",):
            return 0, screens.json()
        if cmd[1:] == ("-o",):
            return 0, screens.text()
        return 0, screens.apply(list(cmd[1:]))
    return answer


_opd, _w = vang(bi.scherm_wijzigen, bi.stappen_hoofd(bi.lees_beeldschermen(_new.json()), "HDMI-A-1"), antwoord=_doctor(_new))
klopt(_w.gelukt and not _w.risico and _new.order() == ["HDMI-A-1", "eDP-1"]
      and sum(1 for c in _opd if c[:1] == ("kscreen-doctor",) and c[1:] != ("-j",)) == 1,
      f"B207: 'Make main screen' works the first time, with one call and no safety net ({_w.gelukt}, {_new.order()})")
_wrong = []
for _start in fake_kscreen.starts():
    for _name in [o["name"] for o in _start]:
        for _off in [None] + [o["name"] for o in _start if o["name"] != _name]:
            _s3 = fake_kscreen.Screens(_start)
            if _off:
                _s3.apply(bi.stappen_alleen(bi.lees_beeldschermen(_s3.json()), _name) if len(_start) == 2
                          else [f"output.{_off}.disable"])
            _opd, _ok = vang(bi.pas_toe, bi.stappen_hoofd(bi.lees_beeldschermen(_s3.json()), _name), antwoord=_doctor(_s3))
            _s3.apply([f"output.{o['name']}.enable" for o in _start])
            if not _ok or _s3.order()[0] != _name:
                _wrong.append((_start, _name, _off, _s3.order()))
klopt(not _wrong, f"B207: any screen can become the main one, also while another one is off ({len(_wrong)} wrong: {_wrong[:1]})")


def _choice_steps(text, choice):
    lijst = bi.lees_beeldschermen(text)
    if choice == "uitbreiden":
        return bi.stappen_uitbreiden(lijst)
    if choice == "kopie":
        return bi.stappen_kopie(lijst)
    name = sorted(s.naam for s in lijst)[choice % len(lijst)]
    return bi.stappen_alleen(lijst, name)


_moved = fake_kscreen.main_screen_moves(_choice_steps, ["uitbreiden", "kopie", 0, 1, 2])
klopt(not _moved, f"B207: extend, duplicate and one screen only, two after each other: the main screen stays the main one "
                  f"({len(_moved)} wrong: {_moved[:2]})")
# Put back what was there (also what the timer of systemd does, in one call): the same screens on, the same order.
_wrong = []
for _start in fake_kscreen.starts():
    for _first in ("uitbreiden", 0, 1):
        for _second in ("uitbreiden", "kopie", 0, 1):
            _s3 = fake_kscreen.Screens(_start)
            _s3.apply(_choice_steps(_s3.json(), _first))
            _before, _back = _s3.order(), bi.stappen_herstel(bi.lees_beeldschermen(_s3.json()))
            _s3.apply(_choice_steps(_s3.json(), _second))
            _opd, _ok = vang(bi.pas_toe, _back, True, antwoord=_doctor(_s3))
            if not _ok or _s3.order() != _before:
                _wrong.append((_start, _first, _second, _before, _s3.order()))
klopt(not _wrong, f"B207: put back in one call: the same screens, in the same order ({len(_wrong)} wrong: {_wrong[:1]})")


# B269: a monitor goes away while 'Keep this display?' is open: the picture is wrong, so you pull the cable. What is connected
# goes back at once, and the monitor that was away as soon as it is there again.
SMALL, TWIN = (1280, 720, 60.0), (1920, 1080, 59.94)


def _with_more(start: list[dict]) -> list[dict]:
    return [fake_kscreen.output(o["id"], o["name"], o["priority"], x=o["pos"]["x"], more=(TWIN, SMALL)) for o in start]


def _new_mode(screens, name: str, size: tuple) -> list[str]:
    s = next(s for s in bi.lees_beeldschermen(screens.json()) if s.naam == name)
    return bi.stappen_stand(name, next(m.id for m in s.standen if (m.breed, m.hoog, m.hz) == size))


# the resolution by itself: the numbers are other resolutions as soon as a screen is gone, and 59.94 is not 60 Hz
_s4 = fake_kscreen.Screens(_with_more(fake_kscreen.starts()[0]))
_s4.apply(_new_mode(_s4, "DP-1", TWIN))
_back = bi.stappen_herstel(bi.lees_beeldschermen(_s4.json()))
_numbers = [_new_mode(_s4, "DP-1", TWIN)]
_s4.apply(_new_mode(_s4, "DP-1", SMALL))
_s4.unplug("eDP-1")
_numbers.append(_new_mode(_s4, "DP-1", TWIN))
_opd, _ok = vang(bi.pas_toe, [x for x in _back if "DP-1" in x and "eDP" not in x and "position" not in x], True, antwoord=_doctor(_s4))
klopt("output.DP-1.mode.1920x1080@59.94" in _back and all(bi.geldige_herstel(x) for x in _back) and _numbers[0] != _numbers[1]
      and _ok and [x[:2] for x in _s4.state().values()] == [("1920x1080@60", 59.94)],
      f"B269: going back names the resolution itself, and 59.94 Hz does not become 60 Hz ({_back[1]}, {_numbers}, {_ok}, "
      f"{[x[:2] for x in _s4.state().values()]})")


def _program(command: tuple, screens, moments: list) -> list:
    """Run the command of the safety timer: the real program, with the fake kscreen-doctor. Each time it waits for a monitor, the next
    one of 'moments' happens. Returns the programs that it started."""
    import bugos_display_revert as revert
    old = revert._wait
    revert._wait = lambda pause: (moments.pop(0)() if moments else sys.exit("it waits for ever"), pause)[1]
    try:
        return vang(revert.main, list(command[command.index("--") + 2:]), antwoord=_doctor(screens))[0]
    except SystemExit:
        return [("waits for ever",)]
    finally:
        revert._wait = old


def _changes(screens) -> dict:
    """What you can do on the Display page that asks 'Keep this display?'."""
    lijst = bi.lees_beeldschermen(screens.json())
    on = [s.naam for s in lijst if s.aan]
    out = {f"{n} to 1280 x 720": _new_mode(screens, n, SMALL) for n in on}
    out |= {f"turn {on[-1]}": bi.stappen_draai(on[-1], 2), "duplicate": bi.stappen_kopie(lijst),
            "extend": bi.stappen_uitbreiden(lijst)}
    return out | {f"only {n}": bi.stappen_alleen(lijst, n) for n in screens.outputs}


_wrong, _count = [], 0
_real_sleep, time.sleep = time.sleep, lambda seconds: None      # no second look after 1.5 s when no monitor is connected
for _start in fake_kscreen.starts():
    _names = [o["name"] for o in _start]
    for _first in ("", "duplicate", "only " + _names[-1]):
        def _begin():
            screens = fake_kscreen.Screens(_with_more(_start))
            if _first:
                screens.apply(_changes(screens)[_first])
            return screens
        for _change in _changes(_begin()):
            for _gone in [(n,) for n in _names] + [tuple(_names[1:]), tuple(_names)]:
                _s4 = _begin()
                _as_it_was = _s4.state()
                _opd, _w = vang(bi.scherm_wijzigen, _changes(_s4)[_change], antwoord=_doctor(_s4))
                if not _w.risico or not _w.gelukt:
                    _wrong.append((_first, _change, "the change itself", _w))
                    continue
                _s4.unplug(*_gone)
                _opd, _ok = vang(bi.scherm_terug, _w.herstel, _w.vangnet, antwoord=_doctor(_s4))
                _here = _s4.state()
                # What is connected goes back at once: resolution, scale and rotation. Which screens are on and where belongs
                # to all of them together; without one of them that is as KWin has it for the others, never everything off.
                _bad = [(u, x, _as_it_was[u]) for u, x in _here.items()
                        if ("off",) not in (x, _as_it_was[u]) and x[:4] != _as_it_was[u][:4]]
                _bad += [("nothing is on",)] if _here and all(x == ("off",) for x in _here.values()) else []
                _bad += [("the page says", _ok)] if _ok != bool(_here) else []
                # The timer that goes on: started by going back, or the first one when no monitor was left.
                _timers = [c for c in _opd if c[0] == "systemd-run"]
                _run = (_timers or [("systemd-run", "--", "x", "bugos-scherm-terug-1-2-3", *_w.herstel)])[-1]
                _program(_run, _s4, [lambda n=n: _s4.plug(n) for n in _gone])
                _bad += [(_s4.state(), _as_it_was)] if _s4.state() != _as_it_was else []
                _count += 1
                if _bad:
                    _wrong.append((_start and [(o["name"], o["priority"]) for o in _start], _first, _change, _gone, _bad))
time.sleep = _real_sleep
klopt(not _wrong, f"B269: a change nobody keeps, while one or more monitors go away: what is connected is as it was at once, and "
                  f"everything is as it was when they are back ({len(_wrong)} of {_count} wrong: {str(_wrong[:1])[:700]})")

# On another connector it is still the same monitor (KWin's name for it stays); another monitor on that connector is left alone.
_s4 = fake_kscreen.Screens(_with_more(fake_kscreen.starts()[0]))
_as_it_was = _s4.state()
_opd, _w = vang(bi.scherm_wijzigen, _new_mode(_s4, "DP-1", SMALL), antwoord=_doctor(_s4))
_s4.unplug("DP-1")
_opd, _ok = vang(bi.scherm_terug, _w.herstel, _w.vangnet, antwoord=_doctor(_s4))
_run = [c for c in _opd if c[0] == "systemd-run"][-1:]
klopt(_ok and len(_run) == 1 and "--on-active=1" in _run[0] and "done.eDP-1" in _run[0]
      and any(c[:3] == ("systemctl", "--user", "stop") and c[3] == f"{_w.vangnet}.timer" for c in _opd),
      f"B269: going back leaves the monitor that is away to a timer of its own, which starts at once; the first one stops ({_run})")
_other = fake_kscreen.Screens([fake_kscreen.output(3, "DP-1", 1, x=1920, width=2560, height=1440, more=(TWIN, SMALL))])


def _another_monitor() -> None:
    _s4.outputs["DP-1"], _s4.uuids["DP-1"] = _other.outputs["DP-1"], "0000000f-0000-4000-8000-000000000000"
    _s4._connected()


def _look_at_it() -> None:
    _seen.append(_s4.state()["0000000f-0000-4000-8000-000000000000"][0])
    del _s4.outputs["DP-1"], _s4.uuids["DP-1"]
    _s4._connected()
    _s4.plug("DP-1", "HDMI-A-2")


_seen: list = []
_done = _program(_run[0], _s4, [_another_monitor, _look_at_it]) if _run else [("no timer",)]
klopt(_seen == ["2560x1440@60"] and _s4.state() == _as_it_was and "HDMI-A-2" in _s4.outputs,
      f"B269: another monitor on that connector keeps its own resolution, and the monitor itself goes back on another connector too "
      f"({_seen}, {_s4.state()}, {_done[-1:]})")

# What you change in the meantime stays: only what did not go back yet goes back. The two stand next to each other.
for _change in ("DP-1 to 1280 x 720", "only DP-1", "duplicate"):
    _s4 = fake_kscreen.Screens(_with_more(fake_kscreen.starts()[0]))
    _opd, _w = vang(bi.scherm_wijzigen, _changes(_s4)[_change], antwoord=_doctor(_s4))
    _s4.unplug("DP-1")
    _opd, _ok = vang(bi.scherm_terug, _w.herstel, _w.vangnet, antwoord=_doctor(_s4))
    _run = [c for c in _opd if c[0] == "systemd-run"][-1:]
    _s4.apply(_new_mode(_s4, "eDP-1", SMALL))
    _done = _program(_run[0], _s4, [lambda: _s4.plug("DP-1")]) if _run else []
    _now = [(x[0], x[4] if x != ("off",) else None) for x in _s4.state().values()]
    klopt(_now == [("1280x720@60", 0), ("1920x1080@60", 1280)],
          f"B269: {_change}: a resolution that you choose while the other monitor is away stays ({_now})")

# After a restart: with a black screen you hold the power button, and KWin already keeps the new resolution. What has to go
# back is on the disk before the change, until somebody keeps it or it went back.
import bugos_display_revert as revert  # noqa: E402

_folder = TMP / ".local" / "state" / "bugos" / "display-revert"
shutil.rmtree(_folder, ignore_errors=True)
_s4 = fake_kscreen.Screens(_with_more(fake_kscreen.starts()[0]))
_as_it_was, _on_disk = _s4.state(), []


def _watch_folder(cmd):
    if cmd[0] == "kscreen-doctor" and cmd[1:] not in (("-j",), ("-o",)):
        _on_disk.append([p.name for p in _folder.glob("*")])
    return _doctor(_s4)(cmd)


_opd, _w = vang(bi.scherm_wijzigen, _new_mode(_s4, "DP-1", SMALL), antwoord=_watch_folder)
_files = {p.name: p.read_text().splitlines() for p in _folder.glob("*")}
klopt(_on_disk == [[_w.vangnet]] and _files == {_w.vangnet: _w.herstel} and any(x.startswith("monitor.DP-1.") for x in _w.herstel),
      f"B269: what has to go back is on the disk before the change is made ({_on_disk}, {_files})")
_s4.unplug("DP-1")       # the computer is off and starts again without that monitor
_started = []
_old_wait, revert._wait = revert._wait, lambda pause: (_started.append(revert.left()), _s4.plug("DP-1") if _s4.away else sys.exit(1), pause)[2]
vang(revert.main, [], antwoord=_doctor(_s4))
klopt(_s4.state() == _as_it_was and len(_started) == 1 and "done.eDP-1" in _started[0][0][1] and not list(_folder.glob("*")),
      f"B269: at the next sign-in it goes back, the monitor that is away too, and then nothing is left ({_s4.state()}, {_started})")
_opd, _w = vang(bi.scherm_wijzigen, _new_mode(_s4, "DP-1", SMALL), antwoord=_doctor(_s4))
_new = vang(bi.vangnet_opnieuw, _w.vangnet, _w.herstel, 30)[1]
klopt([p.name for p in _folder.glob("*")] == [_new] != [_w.vangnet], "B269: the question opens: one list, that of the new timer")
klopt(vang(bi.vangnet_uit, _new)[1] is True and not list(_folder.glob("*")) and vang(revert.main, [])[0] == [],
      "B269: 'Keep': nothing goes back at the next sign-in")
klopt(vang(bi.vangnet_aan, _w.herstel, antwoord=lambda c: (1, ""))[1] is None and not list(_folder.glob("*")),
      "B269: no timer: then only the question protects, and nothing goes back at the next sign-in either")
_real_unlink, Path.unlink = Path.unlink, lambda self, missing_ok=False: (_ for _ in ()).throw(PermissionError(13, "no"))
_kept = vang(bi.vangnet_uit, "bugos-scherm-terug-1-2-3")[1]
Path.unlink = _real_unlink
klopt(_kept is False, "B269: 'Keep', but the list cannot be removed: Settings does not say that the new display stays")
for _name, _lines, _age in (("bugos-scherm-terug-1-1-1", _w.herstel, 31), ("bugos-scherm-terug-1-1-2", ["output.x.mode.1;reboot"], 0),
                            ("bugos-scherm-terug-1-1-3", [], 0), (".bugos-scherm-terug-1-1-4", _w.herstel, 0)):
    (_folder / _name).write_text("\n".join(_lines))
    os.utime(_folder / _name, (time.time() - _age * 86400,) * 2)
_opd, _ = vang(revert.main, [])
klopt(_opd == [] and not list(_folder.iterdir()), f"B269: a monitor that stays away for a month, a list that BugOS did not make, an empty "
                                                  f"one and half a file: forgotten, nothing is done ({_opd}, {list(_folder.iterdir())})")
revert._wait = _old_wait
_opd, _ = vang(revert.main, ["../../x", *_w.herstel])
klopt(_opd == [], f"B269: the program only takes a name that BugOS makes ({_opd})")

# Without KWin's names for the monitors the connector counts, and one line that is not there does not make a monitor 'away'.
for _lines in ([x for x in _w.herstel if not x.startswith("monitor.")], [x for x in _w.herstel if not x.startswith("monitor.DP")]):
    _s4 = fake_kscreen.Screens(_with_more(fake_kscreen.starts()[0]))
    _s4.apply(_new_mode(_s4, "DP-1", SMALL))
    _r = revert.Revert(_lines)
    _opd, _ok = vang(_r.once, antwoord=_doctor(_s4))
    klopt(_ok and _r.finished and _s4.state() == _as_it_was, f"B269: goes back by connector ({len(_lines)} lines, {_ok}, {_r.finished})")

# B271: turning HDR on asks the same question, because a screen can stay dark. So it has the same safety net.
import bugos_display_hdr as hdr  # noqa: E402

DP1 = "00000002-0000-4000-8000-000000000000"


def _with_hdr() -> fake_kscreen.Screens:
    """The laptop and a monitor that can do HDR."""
    return fake_kscreen.Screens([dict(o, hdr=False, wcg=False) if o["name"] == "DP-1" else o for o in _with_more(fake_kscreen.starts()[0])])


def _hdr_on(screens, answer=None) -> tuple[list, list, tuple]:
    """HDR on, as the switch does it: (what was started, in that order; what was on the disk before HDR went on; the answer)."""
    answer, done, kept = answer or _doctor(screens), [], []

    def everything(cmd):
        done.append(tuple(cmd))
        if any(str(x).endswith("hdrAndWcg.enable") for x in cmd):
            kept.append([p.read_text().splitlines() for p in _folder.glob("*")])
        return answer(cmd)

    old, hdr.RUN = hdr.RUN, lambda *cmd, timeout=0: everything(cmd)
    try:
        result = vang(hdr.turn_on, "DP-1", antwoord=everything)[1]
    except AttributeError as e:      # (before B271)
        result = (hdr.Result(False, str(e)), bcs.Wijziging(False))
    finally:
        hdr.RUN = old
    return done, kept, result


_real_sleep, time.sleep = time.sleep, lambda seconds: None
_s4 = _with_hdr()
_as_it_was = _s4.state()
_opd, _on_disk, (_r, _w) = _hdr_on(_s4)
_what = [c[0] if c[0] != "kscreen-doctor" else c[1] for c in _opd]
klopt(_r.ok and _w.gelukt and _w.risico and _s4.state()[DP1][-1] is True and "systemd-run" in _what
      and _what.index("systemd-run") < _what.index("output.DP-1.hdrAndWcg.enable")
      and _w.herstel == ["output.DP-1.hdrAndWcg.disable", f"monitor.DP-1.{DP1}"] and _on_disk == [[_w.herstel]],
      f"B271: HDR on: first the timer, and on the disk what has to go back ({_r}, {_what}, {_w.herstel}, {_on_disk})")
_opd, _ok = vang(bi.scherm_terug, _w.herstel, _w.vangnet, antwoord=_doctor(_s4))
klopt(_ok and _s4.state() == _as_it_was and any(c == ("systemctl", "--user", "stop", f"{_w.vangnet}.timer") for c in _opd)
      and not list(_folder.glob("*")), f"B271: nobody keeps it: HDR is off again, the timer stops ({_ok}, {_s4.state()[DP1]})")

# Settings is gone, or the monitor is: the program of the timer. HDR of another monitor on that connector stays on.
_got = []
for _moments in (lambda: [], lambda: [lambda: _s4.plug("DP-1")], lambda: [lambda: _s4.plug("DP-1", "HDMI-A-2")]):
    _s4 = _with_hdr()
    _opd, _on_disk, (_r, _w) = _hdr_on(_s4)
    _run = [c for c in _opd if c[0] == "systemd-run"][-1:]
    if len(_moments()):
        _s4.unplug("DP-1")
    _done = _program(_run[0], _s4, _moments()) if _run else [("no timer",)]
    _got.append((_s4.state().get(DP1, ("away",))[-1], _s4.state()["00000001-0000-4000-8000-000000000000"][0], len(list(_folder.glob("*")))))
klopt(_got == [(False, "1920x1080@60", 0)] * 3, f"B271: Settings stopped while it asked, and the cable was pulled: the timer turns HDR off, on "
                                               f"another connector too ({_got})")
_s4 = _with_hdr()
_opd, _on_disk, (_r, _w) = _hdr_on(_s4)
_s4.unplug("DP-1")
_other = fake_kscreen.Screens([fake_kscreen.output(3, "DP-1", 1, x=1920, more=(TWIN, SMALL), hdr=True)])
_seen = []


def _look_at_hdr() -> None:
    _seen.append(_s4.state()["0000000f-0000-4000-8000-000000000000"][-1])
    del _s4.outputs["DP-1"], _s4.uuids["DP-1"]
    _s4._connected()
    _s4.plug("DP-1")


_run = [c for c in _opd if c[0] == "systemd-run"][-1:]
_done = _program(_run[0], _s4, [_another_monitor, _look_at_hdr]) if _run else []
klopt(_seen == [True] and _s4.state().get(DP1, ("away",))[-1] is False, f"B271: HDR of another monitor on that connector stays on ({_seen}, {_s4.state().get(DP1)})")
_s4 = _with_hdr()
_opd, _on_disk, (_r, _w) = _hdr_on(_s4)
_was_on = _s4.state()[DP1][-1]
vang(revert.main, [], antwoord=_doctor(_s4))
klopt(_was_on is True and _s4.state()[DP1][-1] is False and not list(_folder.glob("*")), f"B271: after a restart it is off at the next sign-in ({_was_on}, {_s4.state()[DP1]})")
_s4 = _with_hdr()
_opd, _on_disk, (_r, _w) = _hdr_on(_s4, lambda cmd: (0, "applying config failed! no") if "hdrAndWcg.enable" in str(cmd) else _doctor(_s4)(cmd))
klopt(_r.reason == "refused" and not _w.gelukt and _w.terug and _w.vangnet is None and not list(_folder.glob("*"))
      and _opd[-1:] and _opd[-1][:3] == ("systemctl", "--user", "stop"), f"B271: the monitor refuses HDR: nothing changed, and the timer stops ({_r}, {_w}, {_opd[-1:]})")
_s4 = _with_hdr()
_opd, _on_disk, (_r, _w) = _hdr_on(_s4, lambda cmd: (124, "") if cmd[0] == "kscreen-doctor" else (0, ""))
klopt(_r.reason == "no_answer" and not _w.gelukt and not _w.terug and _w.vangnet and len(list(_folder.glob("*"))) == 1,
      f"B271: KWin does not answer: the timer stays, as a second chance ({_r}, {_w})")
shutil.rmtree(_folder, ignore_errors=True)
time.sleep = _real_sleep

# KWin refuses: a few tries, and then it stops instead of trying for ever.
_s4 = fake_kscreen.Screens(_with_more(fake_kscreen.starts()[0]))
_tries: list = []
revert._wait = lambda pause: (_tries.append(pause), sys.exit("for ever") if len(_tries) > 20 else None, pause)[2]
vang(revert.main, ["bugos-scherm-terug-1-2-3", *_w.herstel], antwoord=lambda c: (0, _s4.json()) if c[1:] == ("-j",) else (0, _s4.text())
     if c[1:] == ("-o",) else (0, "applying config failed! The driver rejected the output configuration") if c[0] == "kscreen-doctor" else (0, ""))
revert._wait = _old_wait
klopt(len(_tries) == revert.TRIES - 1, f"B269: KWin refuses: {revert.TRIES} tries, then it stops ({len(_tries)} pauses)")

# Waiting: it looks at the connectors of the kernel, and stops waiting as soon as a monitor is connected.
_drm = TMP / "sys" / "class" / "drm"
for _c4, _status in (("card1-eDP-1", "connected"), ("card1-DP-1", "disconnected")):
    (_drm / _c4).mkdir(parents=True, exist_ok=True)
    (_drm / _c4 / "status").write_text(_status + "\n")
_slept: list = []
_clock = [0.0]
_real_time = time.sleep, time.monotonic
time.sleep, time.monotonic = lambda s: (_slept.append(s), _clock.__setitem__(0, _clock[0] + s))[0], lambda: _clock[0]
_next = [revert._wait(2), revert._wait(4), revert._wait(revert.LAST)]
_long = sum(_slept)
_slept.clear()


def _plugged_in(seconds) -> None:
    _slept.append(seconds)
    _clock[0] += seconds
    if len(_slept) == 3:
        (_drm / "card1-DP-1" / "status").write_text("connected\n")


time.sleep = _plugged_in
_next.append(revert._wait(revert.LAST))
time.sleep, time.monotonic = _real_time
shutil.rmtree(_drm)
klopt(_next == [4, 8, revert.LAST, revert.FIRST] and _long == 2 + 4 + revert.LAST and len(_slept) == 3,
      f"B269: it waits longer and longer ({_long} s), and looks at once when a monitor is connected ({_next}, {len(_slept)} looks)")

# The program and its unit, as they are in the image.
_program_file = ROOT / "system_files/usr/libexec/bugos-display-revert"
_r = subprocess.run([sys.executable, str(_program_file)], env={**os.environ, "BUGOS_PYTHON": str(PY)}, capture_output=True, text=True, timeout=60)
klopt(_program_file.stat().st_mode & 0o111 == 0o111 and revert.PROGRAM == "/usr/libexec/" + _program_file.name
      and (_r.returncode, _r.stdout, _r.stderr) == (0, "", ""), f"B269: the program runs and stops when nothing is left ({_r})")
_units = ROOT / "system_files/usr/lib/systemd/user"
_unit = (_units / "bugos-display-revert.service").read_text().splitlines()
klopt(f"ExecStart={revert.PROGRAM}" in _unit and "ConditionDirectoryNotEmpty=%S/bugos/display-revert" in _unit
      and "PartOf=graphical-session.target" in _unit and [x for x in _unit if x.startswith("After=")] == ["After=plasma-workspace.target"]
      and "Wants=bugos-display-revert.service" in (_units / "plasma-workspace.target.d/50-bugos-display-revert.conf").read_text().splitlines(),
      "B269: the desktop session starts it, and only when there is something to put back")


# =========================================================================================== energie ===
# 31: hoe lang de batterij nog gaat (UPower; in de VM zonder batterij 'x 0' en 'x 0')
klopt(bi.lees_busctl_getallen("x 12000\nx 0\n") == [12000, 0] and bi.lees_busctl_getallen("rommel\nx\nx 5 6\n") == [],
      "31: busctl-getallen lezen ('x 12000'); rommel telt niet")
_opd, _bt = vang(bi.batterij_tijd, antwoord=lambda c: (0, "x 12000\nx 0\n"))
klopt(_opd == [("busctl", "--system", "get-property", "org.freedesktop.UPower",
                "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device", "TimeToEmpty",
                "TimeToFull")] and _bt == (12000, 0), "31: batterij_tijd vraagt UPower TimeToEmpty en TimeToFull")
klopt(vang(bi.batterij_tijd, antwoord=lambda c: (0, "x 5\n"))[1] == (0, 0)
      and vang(bi.batterij_tijd, antwoord=lambda c: (1, "x 5\nx 6\n"))[1] == (0, 0),
      "31: één getal, of busctl mislukt: (0, 0), dan zeggen we niets over de tijd")
# 32 en I8: afronden op 5 minuten, eerst alles samen (nooit '60 min' of '1 u 60 min')
_d = {s: bi.duur_tekst(s) for s in (12000, 2700, 7200, 3500, 7100, 3300, 61, 100)}
klopt(_d == {12000: "3 u 20 min", 2700: "45 min", 7200: "2 u", 3500: "1 u", 7100: "2 u", 3300: "55 min", 61: "5 min",
             100: "5 min"}, f"32/I8: duur_tekst ({_d})")


# ========================================================================================= microfoon ===
# pactl -f json list sources uit de VM (PipeWire 1.6.11): de 'monitor' van de luidspreker en de echte ingang.
VM_BRONNEN = [
    {"index": 51, "name": "alsa_output.pci-0000_00_03.0.analog-stereo.monitor",
     "description": "Monitor of Built-in Audio Analog Stereo", "mute": False,
     "volume": {"front-left": {"value": 65536, "value_percent": "100%", "db": "0.00 dB"},
                "front-right": {"value": 65536, "value_percent": "100%", "db": "0.00 dB"}},
     "monitor_source": "alsa_output.pci-0000_00_03.0.analog-stereo", "active_port": "analog-output-lineout",
     "ports": [{"name": "analog-output-lineout", "description": "Line Out", "type": "Line", "priority": 9000,
                "availability_group": "Legacy 2", "availability": "availability unknown"}],
     "state": "SUSPENDED", "properties": {"device.class": "monitor", "media.class": "Audio/Sink",
                                          "device.form_factor": "internal"}},
    {"index": 52, "name": "alsa_input.pci-0000_00_03.0.analog-stereo", "description": "Built-in Audio Analog Stereo",
     "mute": False, "volume": {"front-left": {"value": 65536, "value_percent": "100%", "db": "0.00 dB"},
                               "front-right": {"value": 45875, "value_percent": "70%", "db": "-9.29 dB"}},
     "monitor_source": "", "active_port": "analog-input-linein",
     "ports": [{"name": "analog-input-linein", "description": "Line In", "type": "Line", "priority": 8100,
                "availability_group": "Legacy 1", "availability": "availability unknown"}],
     "state": "SUSPENDED", "properties": {"device.class": "sound", "media.class": "Audio/Source",
                                          "device.form_factor": "internal"}}]
VM_STANDAARD = "alsa_input.pci-0000_00_03.0.analog-stereo"
_i = bi.lees_ingangen(json.dumps(VM_BRONNEN), VM_STANDAARD)
klopt(len(_i) == 1 and _i[0].naam == VM_STANDAARD and _i[0].standaard and _i[0].omschrijving == "Built-in Audio Analog Stereo",
      f"1: de echte VM-bronnen: één microfoon (de 'monitor' van de luidspreker telt niet), in gebruik ({_i})")
for _wat, _bron in (("monitor_source", {"name": "a", "monitor_source": "x"}),
                    ("device.class monitor", {"name": "b", "properties": {"device.class": "monitor"}}),
                    ("naam .monitor", {"name": "c.monitor"})):
    klopt(bi.lees_ingangen(json.dumps([_bron, {"name": "echt"}]), "") == [bi.Ingang("echt", "echt", False)],
          f"2: een monitor valt weg ({_wat})")
_weg = {"name": "jack", "description": "Headset-aansluiting", "ports": [{"availability": "not available"}]}
klopt([i.naam for i in bi.lees_ingangen(json.dumps([_weg, {"name": "ingebouwd"}]), "ingebouwd")] == ["ingebouwd"]
      and [i.naam for i in bi.lees_ingangen(json.dumps([_weg]), "jack")] == ["jack"],
      "3: een aansluiting zonder headset erin valt weg, behalve als hij gekozen is (zoals U496)")
klopt(bi.lees_ingangen("kapot", "") == [] and bi.lees_ingangen("", "") == [] and bi.lees_ingangen("{}", "") == [],
      "4: rare uitvoer: geen microfoons (geen fout)")


def _pactl(lijst_code=0, kaarten="[]", standaard=VM_STANDAARD):
    def antwoord(cmd):
        if cmd[:2] == ("pactl", "get-default-source"):
            return 0, standaard + "\n"
        if cmd[:5] == ("pactl", "-f", "json", "list", "sources"):
            return lijst_code, json.dumps(VM_BRONNEN) if lijst_code == 0 else ""
        if cmd[:5] == ("pactl", "-f", "json", "list", "cards"):
            return 0, kaarten
        return 0, ""
    return antwoord


_opd, _m = vang(bi.microfoon, antwoord=_pactl())
klopt(("pactl", "get-default-source") in _opd and ("pactl", "-f", "json", "list", "sources") in _opd
      and _m.bereikbaar and _m.volume == 85 and not _m.stil and len(_m.ingangen) == 1,
      f"5: microfoon: pactl get-default-source en list sources; volume is het gemiddelde ({_m.volume})")
_opd, _m = vang(bi.microfoon, antwoord=_pactl(lijst_code=1))
klopt(_m.bereikbaar is False and _m.ingangen == [], "5: pactl list sources mislukt: het geluid reageert niet")
_opd, _m = vang(bi.microfoon, antwoord=_pactl(standaard="alsa_output.pci-0000_00_03.0.analog-stereo.monitor"))
klopt(_m.bereikbaar and not any(i.standaard for i in _m.ingangen) and _m.volume == 0,
      "5: de standaard is een 'monitor': geen microfoon gekozen")
_set = [vang(f, p)[0] for f in (bi.zet_microfoon_volume, bi.zet_volume) for p in (120, 200, -5)]
klopt(_set == [[("pactl", f"set-{what}-volume", f"@DEFAULT_{what.upper()}@", p)] for what in ("source", "sink")
               for p in ("120%", "150%", "0%")],
      f"6, B313: a volume above 100 % stays possible, to 150 % as in other mixers; -5 becomes 0 % ({_set})")
_loud = json.dumps(VM_BRONNEN).replace('"70%"', '"160%"')   # with 100 % on the other side
_opd, _m = vang(bi.microfoon, antwoord=lambda c: (0, _loud) if "sources" in c else _pactl()(c))
klopt(_m.volume == 130, f"B313: a microphone above 100 % is read as it is ({_m.volume})")
# B314: an output chosen in Settings takes along the apps that were moved to another one by hand, like the quick menu.
_node = {"type": "PipeWire:Interface:Node"}
_dump = json.dumps([
    {"id": 41, **_node, "info": {"props": {"media.class": "Audio/Sink", "node.name": "speakers"}}},
    {"id": 42, **_node, "info": {"props": {"media.class": "Audio/Sink", "node.name": "headset"}}},
    {"id": 70, **_node, "info": {"props": {"media.class": "Stream/Output/Audio", "node.name": "Music"}}},
    {"id": 30, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"},
     "metadata": [{"subject": 70, "key": "target.object", "value": "41"}]}])
_opd, _ = vang(bi.kies_uitgang, "headset", antwoord=lambda c: (0, _dump if c == ("pw-dump",) else ""))
_opd2, _ = vang(bi.kies_uitgang, "headset", antwoord=lambda c: (1, ""))
klopt(_opd[1:3] == [("wpctl", "set-default", "42"), ("pw-metadata", "-n", "default", "-d", "70", "target.object")]
      and _opd2[-1] == ("pactl", "set-default-sink", "headset"), f"B314: the playing apps follow ({_opd}, {_opd2})")
_opd, _ = vang(bi.zet_microfoon_stil, True)
klopt(_opd == [("pactl", "set-source-mute", "@DEFAULT_SOURCE@", "1")], "7: microfoon uit: pactl set-source-mute … 1")
for _naam in ("-d", "a b", "x;y", "@DEFAULT_SOURCE@", ""):
    _opd, _ok = vang(bi.kies_ingang, _naam)
    klopt(_ok is False and _opd == [], f"8: kies_ingang({_naam!r}) draait niets")
_opd, _ok = vang(bi.kies_ingang, "bluez_input.AA_BB_CC_DD_EE_FF.0")
klopt(_ok and _opd == [("pactl", "set-default-source", "bluez_input.AA_BB_CC_DD_EE_FF.0")], "8: een echte naam: pactl set-default-source")
_opd, _ok = vang(bi.kies_ingang, VM_STANDAARD, antwoord=lambda c: (1, ""))
klopt(_ok is False, "8: pactl zegt 'No such entity' (code 1): niet gelukt")

# I6: een bluetooth-headset op 'muziek' (A2DP): niet 'geen microfoon', maar 'Gebruik voor bellen'
KAARTEN = json.dumps([
    {"index": 40, "name": "alsa_card.pci-0000_00_03.0", "active_profile": "output:analog-stereo+input:analog-stereo",
     "profiles": {"off": {"available": True}}, "properties": {"device.description": "Built-in Audio"}},
    {"index": 77, "name": "bluez_card.AA_BB_CC_DD_EE_FF", "active_profile": "a2dp-sink",
     "properties": {"device.description": "Bugie's koptelefoon"},
     "profiles": {"off": {"sinks": 0, "sources": 0, "priority": 0, "available": True},
                  "a2dp-sink": {"sinks": 1, "sources": 0, "priority": 18, "available": True},
                  "headset-head-unit-cvsd": {"sinks": 1, "sources": 1, "priority": 1, "available": True},
                  "headset-head-unit": {"sinks": 1, "sources": 1, "priority": 30, "available": True}}},
    {"index": 78, "name": "bluez_card.11_22_33_44_55_66", "active_profile": "headset-head-unit",
     "profiles": {"headset-head-unit": {"sources": 1, "available": True}}}])
_h = bi.lees_headsets(KAARTEN)
klopt(_h == [bi.Headset("bluez_card.AA_BB_CC_DD_EE_FF", "Bugie's koptelefoon", "headset-head-unit")],
      f"I6: een headset op muziek wordt gevonden, met het beste profiel om te bellen ({_h})")
_opd, _ok = vang(bi.headset_bellen, "bluez_card.AA_BB_CC_DD_EE_FF", "headset-head-unit", antwoord=_pactl(kaarten=KAARTEN))
klopt(_ok and _opd[-1] == ("pactl", "set-card-profile", "bluez_card.AA_BB_CC_DD_EE_FF", "headset-head-unit"),
      "I6: 'Gebruik voor bellen': pactl set-card-profile met het profiel uit de lijst")
_opd, _ok = vang(bi.headset_bellen, "bluez_card.AA_BB_CC_DD_EE_FF", "off", antwoord=_pactl(kaarten=KAARTEN))
klopt(not _ok and not any(c[1] == "set-card-profile" for c in _opd), "I6: een profiel dat de kaart niet noemt: niets")
_opd, _ok = vang(bi.headset_bellen, "-x", "headset-head-unit", antwoord=_pactl(kaarten=KAARTEN))
klopt(not _ok and _opd == [], "I6: een rare kaartnaam: niets")
klopt(bi.lees_headsets("kapot") == [] and bi.lees_headsets("{}") == [], "I6: rare uitvoer van cards: geen headsets")
klopt("kde_instelling(" not in (PY / "bugos_settings_scherm.py").read_text(encoding="utf-8"),
      "11: Geluid, Scherm, Energie en Uiterlijk openen geen KDE-scherm meer")


# 9: hoe hard een stukje geluid is (16 bits, little-endian; -60 dB is 0, 0 dB is 100)
import struct  # noqa: E402

_n = [bi.niveau(b""), bi.niveau(b"\x01\x00" * 400), bi.niveau(struct.pack("<h", 32767) * 4),
      bi.niveau(struct.pack("<h", -12702) * 9), bi.niveau(struct.pack("<h", 328) * 3), bi.niveau(b"\x00\x40\x01")]
klopt(_n[:5] == [0, 0, 100, 86, 33] and 0 <= _n[5] <= 100,
      f"9: niveau: stil 0, piek 1 is 0, de hoogste 100, 12702 is 86, 328 is 33; een oneven lengte geeft geen fout ({_n})")
# 10 (en I9): de test neemt op van de microfoon die gesprekken gebruiken
_opd, _cmd = vang(bi.microfoon_test_opdracht)
klopt(_cmd == ["parec", "-d", "@DEFAULT_SOURCE@", "-n", "BugOS Settings", "--stream-name=Microphone test", "--raw",
               "--format=s16le", "--channels=1", "--rate=8000", "--latency-msec=50"],
      "10/I9: de testopdracht: parec van @DEFAULT_SOURCE@, 8000 Hz mono, met de naam 'BugOS Settings'")
klopt(vang(bi.microfoon_test_opdracht, "-x")[1] == [], "10: een rare naam: geen opdracht")
_w = shutil.which
shutil.which = lambda n, *a, **k: None
klopt(bi.microfoon_test_opdracht() == [], "10: zonder parec: geen opdracht")
shutil.which = _w
klopt(vang(bi.microfoon_klaar, antwoord=_pactl())[1] == "ok"
      and vang(bi.microfoon_klaar, antwoord=_pactl(standaard="weg.mic"))[1] == "weg"
      and vang(bi.microfoon_klaar, antwoord=_pactl(lijst_code=1))[1] == "weg",
      "I9: vlak voor de test: is de gekozen microfoon er nog (anders neemt parec stilletjes een andere)")


# ======================================================================================== het venster ===
lader = importlib.machinery.SourceFileLoader("instellingen", str(BIN / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
from PySide6.QtCore import QPoint, QThreadPool, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
import bugos_settings_scherm as ss  # noqa: E402

venster = mod.Instellingen("start")
venster.resize(1120, 760)
venster.show()


def wacht(keer: int = 5) -> None:
    for _ in range(keer):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


def rijen_in(g) -> list:
    """De regels die nu in een kaart staan (leeg_groep haalt ze eruit; weg zijn ze pas later, deleteLater)."""
    return [g.lay.itemAt(i).widget() for i in range(g.lay.count()) if isinstance(g.lay.itemAt(i).widget(), mod.Rij)]


def wacht_ms(ms: int) -> None:
    eind = time.monotonic() + ms / 1000
    while time.monotonic() < eind:
        QThreadPool.globalInstance().waitForDone(20)
        app.processEvents()
        time.sleep(0.01)


# 30: de oude vorm (3 waarden) werkt nog, en dan geldt de grens van Qt (offscreen 800x600: geen 150/200 %)
venster.ga_naar("scherm")
wacht()
sp = venster.paginas["scherm"]
klopt(sp._schermen is not None and sp.grens() == 1.5, f"P2: met de schermen van kscreen: grens uit de echte beeldpunten ({sp.grens()})")
sp.show_light(None)
sp.show_screens((1.0, None, {}))
_aan = {w: k.isEnabled() for w, k in sp.grootte.knoppen.items()}
klopt(sp._schermen is None and _aan[1.0] and not _aan[1.5] and not _aan[2.0],
      f"30/U397: oude vorm: de schermen zijn vergeten en de grens is die van Qt ({_aan})")
klopt(callable(ss.groot_genoeg) and ss.groot_genoeg() == 1.0, "30: groot_genoeg() bestaat nog en werkt zonder argumenten")
sp.ververs()
wacht()


# 12, 15, I6: de pagina Geluid (voorbeeld)
venster.ga_naar("geluid")
wacht()
gp = venster.paginas["geluid"]
_rijen = rijen_in(gp.mic_lijst)
_chips = [r for r in _rijen if isinstance(r.rechts, ss.Chip)]
_teksten = " ".join(w.text() for w in gp.findChildren(ss.QLabel)).lower()
klopt(len(_rijen) == 3 and len(_chips) == 1 and gp.mic_kaart.isVisibleTo(gp),
      f"12: Geluid: drie microfoons, één 'In gebruik', en de microfoonkaart ({len(_rijen)}, {len(_chips)})")
klopt("geluidscherm" not in _teksten and "sound screen" not in _teksten, "12: geen regel meer naar het geluidscherm van KDE")
# B333: the words of an OS: "Output" and "Input", and what there is. No questions, and nothing about where to click.
_nothing = {"geluid": (0, False, [], bi.Microfoon(True, 0, False, [], bi.lees_headsets(KAARTEN))),
            "wifi": (True, [], ("los", "enp3s0"), True), "bluetooth": (True, [], True)}
_texts = {}
for _key, _empty in _nothing.items():
    venster.ga_naar(_key)
    wacht()
    _page = venster.paginas[_key]
    for _state in ("read", "nothing there"):
        if _state != "read":
            _page.toon(_empty)
            wacht()
        _texts[_key, _state] = [w.text() for w in _page.findChildren(ss.QLabel) if w.isVisibleTo(_page)]
    _page.ververs()
_teaching = [(k[0], x) for k, xs in _texts.items() for x in xs
             if re.search(r"\?|\b(Klik|Druk|Kies|Zet|steek|Hier kun je)\b", x)]
klopt(not _teaching and {"Uitvoer", "Invoer"} <= set(_texts["geluid", "read"]),
      f"B333: Sound, Wi-Fi and Bluetooth name things and do not explain how to click ({_teaching})")
venster.ga_naar("geluid")
wacht()
_rijen = rijen_in(gp.mic_lijst)
_klik = [r for r in _rijen if r.property("klikbaar") == "true"]
_klik[0].geklikt.emit()
wacht()
klopt(bi._VB["ingang"] == "webcam-mic" and "gekozen" in gp.melding.tekst.text().lower(),
      f"12: een andere microfoon kiezen ({bi._VB['ingang']}, {gp.melding.tekst.text()!r})")
gp.toon_microfoon(bi.Microfoon(True, 0, False, []))
_r = rijen_in(gp.mic_lijst)
klopt(len(_r) == 1 and "Geen microfoon gevonden" in _r[0].titel.text() and not gp.mic_kaart.isVisibleTo(gp)
      and not gp.mic_lijst_kop.isVisibleTo(gp), "15: geen microfoon: 'Geen microfoon gevonden', geen microfoonkaart")
gp.toon_microfoon(bi.Microfoon(False, 0, False, []))
_r = rijen_in(gp.mic_lijst)
klopt(len(_r) == 1 and "reageert nu niet" in _r[0].titel.text() and not gp.mic_kaart.isVisibleTo(gp),
      "15: het geluid reageert niet: dat zeggen we, geen microfoonkaart")
gp.toon_microfoon(None)
klopt("reageert nu niet" in rijen_in(gp.mic_lijst)[0].titel.text(), "15: lezen mislukt (None): ook 'reageert nu niet'")
gp.toon_microfoon(bi.Microfoon(True, 0, False, [], bi.lees_headsets(KAARTEN)))
_r = rijen_in(gp.mic_lijst)
klopt(len(_r) == 1 and "Geen microfoon" not in _r[0].titel.text() and isinstance(_r[0].rechts, ss.Knop),
      "I6: alleen een headset op muziek: een knop 'Gebruik voor bellen', niet 'Sluit een headset aan'")
# B310: without a sound card PipeWire plays into a stand-in ("Dummy Output"). That is no speaker, and has no volume.
_dummy = json.dumps([{"name": "auto_null", "description": "Dummy Output", "volume": {"mono": {"value_percent": "100%"}}}])
_opd, _sound = vang(bi.geluid, antwoord=lambda c: (0, "auto_null\n") if c[1] == "get-default-sink" else (0, _dummy))
gp.toon((*_sound, bi.Microfoon(True, 0, False, [])))
_r = rijen_in(gp.lijst)
klopt(_sound[2] == [] and [r.titel.text() for r in _r] == ["Geen luidsprekers gevonden"]
      and not gp.regelaar.isVisibleTo(gp) and not gp.stil.isVisibleTo(gp),
      f"B310: no sound card: no speakers found, and no volume to set ({_sound}, {[r.titel.text() for r in _r]})")
# B312: the sound server does not answer: the page sent you to the cables ("No speakers found"), with the volume at 0 %.
_opd, _sound = vang(bi.geluid, antwoord=lambda _c: (1, ""))
gp.toon((*_sound, bi.Microfoon(False, 0, False, [])))
_r = [[r.titel.text() for r in rijen_in(g)] for g in (gp.lijst, gp.mic_lijst)]
klopt(_r == [["Het geluid reageert nu niet"]] * 2 and not gp.regelaar.isVisibleTo(gp),
      f"B312: no answer: the outputs say so as well, without a volume that is not known ({_sound}, {_r})")
gp.ververs()
wacht()
klopt(gp.regelaar.isVisibleTo(gp) and gp.stil.isVisibleTo(gp), "B310: with speakers the volume is there")
# 13, 14, 16: de microfoon testen (voorbeeldstand: een balk die beweegt, zonder echte microfoon)
ss.TEST_SECONDEN = 1.5
bi._VB["mic_stil"] = False
gp.ververs()
wacht()
gp.test_knop.click()
wacht()
wacht_ms(500)
klopt(gp.test_bezig and gp.meter.isVisibleTo(gp) and gp.meter.value() > 0 and gp.test_knop.text() == "Stoppen",
      f"13: Testen: de balk staat er en beweegt ({gp.meter.value()}), de knop heet 'Stoppen'")
wacht_ms(1400)
klopt(not gp.test_bezig and not gp.meter.isVisibleTo(gp) and "werkt" in gp.melding.tekst.text(),
      f"13: na de test: 'Je microfoon werkt.' ({gp.melding.tekst.text()!r})")
_oud_niv = ss.VB_NIVEAUS
ss.VB_NIVEAUS = (30, 32, 31, 30, 33, 30, 34, 36, 35, 33)   # alleen het geruis van de kamer (I10)
gp.test_knop.click()
wacht()
wacht_ms(1700)
ss.VB_NIVEAUS = _oud_niv
klopt("Geen geluid gehoord" in gp.melding.tekst.text(),
      f"I10: alleen geruis van de kamer telt niet als 'gehoord' ({gp.melding.tekst.text()!r})")
bi._VB["mic_stil"] = True
gp.ververs()
wacht()
gp.test_knop.click()
wacht()
klopt(not gp.test_bezig and not gp.meter.isVisibleTo(gp) and "staat uit" in gp.melding.tekst.text(),
      "14: de microfoon staat uit: de test begint niet, 'Zet hem eerst aan'")
bi._VB["mic_stil"] = False
gp.ververs()
wacht()
ss.TEST_SECONDEN = 20
gp.test_knop.click()
wacht()
wacht_ms(200)
_was = gp.test_bezig
venster.ga_naar("meldingen")   # een ander tabje: de pagina gaat weg
wacht()
klopt(_was and not gp.test_bezig and gp._proces is None and not gp._test_klok.isActive(),
      "16: weg van de pagina tijdens de test: de test stopt (BugOS luistert niet stiekem door)")
venster.ga_naar("geluid")
wacht()
gp.test_knop.click()
wacht()
wacht_ms(200)
gp.mic_uit.setChecked(True)
klopt(not gp.test_bezig, "A: 'Microfoon uit' tijdens de test: de test stopt")
gp.mic_uit.setChecked(False)
wacht()

# B311: what happens outside the page while it is open: a headset is plugged in (the sound server moves to it at once),
# the volume keys. The page looks again every few seconds, draws only what is different, and leaves alone what you hold.
_outside = {"volume": 40, "outputs": [("Speakers", True), ("TV", False)], "takes": 0.0, "now": 0, "most": 0, "reads": 0}


def _sound_outside():
    _outside["reads"] += 1
    _outside["now"] += 1
    _outside["most"] = max(_outside["most"], _outside["now"])
    answer = _outside["volume"], False, [bi.Uitgang(n, n, d) for n, d in _outside["outputs"]]
    time.sleep(_outside["takes"])   # a late answer says how it was when it was asked
    _outside["now"] -= 1
    return answer


def _seen() -> tuple:
    return [(r.titel.text(), r.property("klikbaar") != "true") for r in rijen_in(gp.lijst)], gp.regelaar.getal.text()


_real_sound = bi.geluid, bi.zet_volume
bi.geluid, bi.zet_volume = _sound_outside, lambda p: _outside.update(volume=p)
gp.ververs()
wacht()
if hasattr(gp, "follow"):
    gp.follow.timer.setInterval(30)
_at_first, _rows = _seen(), rijen_in(gp.lijst)
wacht_ms(200)
_still = rijen_in(gp.lijst)
_outside["volume"] = 60
wacht_ms(200)
klopt(_seen() == (_at_first[0], "60%") and all(a is b for a, b in zip(_rows, _still + rijen_in(gp.lijst))),
      f"B311: the volume keys move the slider of the open page, and the outputs keep their place ({_seen()})")
venster.activateWindow()
rijen_in(gp.lijst)[1].setFocus()
wacht()
_outside.update(volume=85, outputs=[("Speakers", False), ("TV", False), ("USB headset", True)])
wacht_ms(200)
klopt(_seen() == ([("Speakers", False), ("TV", False), ("USB headset", True)], "85%"),
      f"B311: a headset that is plugged in is there, in use, with its own volume ({_seen()})")
_focus = [r.titel.text() for r in rijen_in(gp.lijst) if r.hasFocus()]
_outside.update(outputs=[("Speakers", False), ("TV", True), ("USB headset", False)])   # chosen: no longer a button
wacht_ms(200)
_next = [r.titel.text() for r in rijen_in(gp.lijst) if r.hasFocus()]
klopt((_focus, _next) == (["TV"], ["Speakers"]),
      f"B311: the keyboard stays on the same output when the list changes, or goes to the nearest one ({_focus}, {_next})")
# App volume (the volume mixer): the apps that play something, each with its own slider; nothing plays: no heading and no card.
_inputs = json.dumps([
    {"index": 7, "corked": False, "volume": {"l": {"value_percent": "40%"}}, "properties": {"application.name": "Firefox",
                                                                                              "application.icon_name": "firefox"}},
    {"index": 8, "corked": True, "volume": {}, "properties": {"application.name": "Paused"}},
    {"index": 9, "corked": False, "volume": {}, "properties": {"application.name": "Ding", "media.role": "event"}}])
klopt(bi.lees_apps(_inputs) == [(7, "Firefox", 40, "firefox")], f"App volume: only what plays now, without sounds of notifications ({bi.lees_apps(_inputs)})")
_real_apps, _set_apps, _playing = (bi.apps_geluid, bi.zet_app_volume), [], [(7, "Firefox", 40, "firefox")]
bi.apps_geluid, bi.zet_app_volume = lambda: list(_playing), lambda n, v: _set_apps.append((n, v))
wacht_ms(200)
_slider = gp.app_sliders.get(7)
klopt(gp.apps_card.isVisibleTo(gp) and gp.apps_head.isVisibleTo(gp) and _slider is not None and _slider.balk.value() == 40
      and _slider.balk.accessibleName() == "Firefox", "App volume: an app that plays has its own slider, with its name for a screen reader")
if _slider is not None:
    _slider.balk.setValue(25)
    wacht_ms(300)
klopt(_set_apps == [(7, 25)], f"App volume: the slider sets the volume of that app only ({_set_apps})")
_playing.clear()
wacht_ms(200)
klopt(not gp.apps_card.isVisibleTo(gp) and not gp.apps_head.isVisibleTo(gp) and not gp.app_sliders, "App volume: hidden while nothing plays")
bi.apps_geluid, bi.zet_app_volume = _real_apps
klopt([bi.output_icon(s) for s in ({"name": "alsa_output.pci.hdmi-stereo"}, {"name": "bluez_output.1", "description": "WH-1000 Headphones"},
                                   {"name": "alsa_output.analog", "active_port": "analog-output-headphones"}, {"name": "alsa_output.analog"})]
      == ["tv", "koptelefoon", "koptelefoon", "geluid"], "Sound: a TV, headphones and speakers each have their own icon")
gp.regelaar.balk.setSliderDown(True)
_outside["volume"] = 10
wacht_ms(200)
_held = gp.regelaar.getal.text()
gp.regelaar.balk.setSliderDown(False)
wacht_ms(200)
klopt((_held, gp.regelaar.getal.text()) == ("85%", "10%"),
      f"B311: a slider that you hold stays under the mouse ({_held}, then {gp.regelaar.getal.text()})")
# B313: another mixer set the volume above 100 %: 100 % is a place on the slider then, so that you can go back to it.
_outside["volume"] = 130
wacht_ms(200)
_loud = _seen()[1], gp.regelaar.balk.value()
gp.regelaar.balk.setValue(100)
wacht_ms(400)
klopt(_loud == ("130%", 130) and _outside["volume"] == 100 and gp.regelaar.balk.maximum() == 100,
      f"B313: from 130 % back to 100 % ({_loud}, then {_outside['volume']}%)")
_outside.update(takes=0.15, most=0)
wacht_ms(100)
gp.regelaar.balk.setValue(70)
_numbers = set()
for _ in range(60):
    wacht_ms(10)
    _numbers.add(gp.regelaar.getal.text())
klopt(_numbers == {"70%"} and _outside["volume"] == 70 and _outside["most"] == 1,
      f"B311: an answer from before your change is not shown, and slow answers do not pile up ({_numbers}, {_outside['most']} at once)")
_outside["takes"] = 0.0
wacht_ms(200)
venster.showMinimized()
wacht_ms(100)
_count = _outside["reads"]
wacht_ms(200)
_minimised = _outside["reads"] - _count
venster.showNormal()
venster.ga_naar("meldingen")
wacht_ms(100)
_count = _outside["reads"]
wacht_ms(200)
_away = _outside["reads"] - _count
venster.ga_naar("geluid")
wacht_ms(200)
klopt((_minimised, _away) == (0, 0) and _outside["reads"] > _count + 2,
      f"B311: nothing is read while the window is minimised or another page is open ({_minimised}, {_away})")
bi.geluid, bi.zet_volume = _real_sound
if hasattr(gp, "follow"):
    gp.follow.timer.setInterval(3000)
gp.ververs()
wacht()

# 33: de pagina Energie (voorbeeld: 76 %, op de batterij, 12000 s)
venster.ga_naar("energie")
wacht()
ep = venster.paginas["energie"]
klopt(ep.batterij.uitleg.text() == "76% · op batterij · nog ongeveer 3 u 20 min",
      f"33: Energie: 'nog ongeveer 3 u 20 min' ({ep.batterij.uitleg.text()!r})")
ep.toon((bi.Batterij(50, True, False), None, 300, 600, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "AC", (0, 2700)))
klopt(ep.batterij.uitleg.text() == "50% · wordt opgeladen · vol over ongeveer 45 min",
      f"33: aan de lader: 'vol over ongeveer 45 min' ({ep.batterij.uitleg.text()!r})")
ep.toon((bi.Batterij(50, False, False), None, 300, 600, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "Battery", (30, 0)))
_u1 = ep.batterij.uitleg.text()
ep.toon((bi.Batterij(50, False, False), None, 300, 600, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "Battery", (60 * 3600, 0)))
_u2 = ep.batterij.uitleg.text()
ep.toon((bi.Batterij(50, False, False), None, 300, 600, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "Battery"))
klopt(_u1 == _u2 == ep.batterij.uitleg.text() == "50% · op batterij",
      "33: een tijd die niet kan (30 s, 60 uur) of de oude vorm zonder tijd: geen tijd erbij")
_titel_x = ep.titel.mapTo(ep.widget(), QPoint(0, 0)).x()
_kaart_x = ep.profielen["balanced"].parentWidget().mapTo(ep.widget(), QPoint(0, 0)).x() + \
    min(k.x() for k in ep.profielen.values())
klopt(_kaart_x == _titel_x, f"D06: de drie profielkaarten beginnen op de lijn van de titel ({_kaart_x} en {_titel_x})")
ep.ververs()
wacht()

# 27, 28 (één scherm), 29: de pagina Scherm
venster.ga_naar("scherm")
wacht()
sp = venster.paginas["scherm"]
klopt("1920 × 1200" in sp.resolutie_rij.uitleg.text() and sp.hz_rij.isVisibleTo(sp)
      and sorted(sp.hz.inhoud.knoppen) == [48, 60] and sp.hz.inhoud.knoppen[60].isChecked()
      and len(sp.draai.knoppen) == 4 and sp.draai.knoppen[1].isChecked() and sp.beeld_kop.text() == "Beeld",
      f"27: één scherm: resolutie 'nu 1920 × 1200', 48 en 60 Hz, vier knoppen om te draaien ({sp.resolutie_rij.uitleg.text()!r})")


def houden_klikken(knop: str, na_ms: int = 300) -> None:
    """Klik straks op een knop van 'Dit beeld houden?' (die opent in een eigen lus, binnen een terugroep)."""
    def doe():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, ss.HoudenDialoog) and w.isVisible():
                getattr(w, knop).click()
                return
        QTimer.singleShot(100, doe)   # nog niet open
    QTimer.singleShot(na_ms, doe)


def kscreen_vb() -> dict:
    return {o["name"]: o for o in bi._VB["kscreen"]["outputs"]}


houden_klikken("houden")
sp.draai.knoppen[2].click()
wacht()
wacht()
klopt(kscreen_vb()["eDP-1"]["rotation"] == 2 and "blijft" in sp.melding.tekst.text() and not sp.bezig,
      f"28: draaien naar links en 'Houden': het blijft ({sp.melding.tekst.text()!r})")
ss.TERUG_NA = 1
sp.draai.knoppen[8].click()
wacht()
wacht_ms(1600)
wacht()
klopt(kscreen_vb()["eDP-1"]["rotation"] == 2 and "zoals het was" in sp.melding.tekst.text(),
      f"28: draaien naar rechts en niets doen: na de tijd weer zoals het was ({sp.melding.tekst.text()!r})")
_oud_uit = bi.vangnet_uit
bi.vangnet_uit = lambda e: False
houden_klikken("houden")
sp.draai.knoppen[1].click()
wacht()
wacht()
bi.vangnet_uit = _oud_uit
klopt(kscreen_vb()["eDP-1"]["rotation"] == 1 and "misschien" in sp.melding.tekst.text(),
      f"I3: 'Houden', maar de timer stopt niet: 'blijft misschien niet' ({sp.melding.tekst.text()!r})")
ss.TERUG_NA = 15


class NepKies:
    gekozen = (1280, 800)

    def __init__(self, ouder, titel, items, huidig=None, zoek_hint=""):
        NepKies.items, NepKies.huidig = items, huidig

    def exec(self):
        return 1


_oud_kies = ss.KiesDialoog
ss.KiesDialoog = NepKies
houden_klikken("terug")
sp.kies_resolutie()
wacht()
wacht()
ss.KiesDialoog = _oud_kies
klopt(NepKies.huidig == (1920, 1200) and NepKies.items[0] == ((1920, 1200), "1920 × 1200 (aanbevolen)")
      and kscreen_vb()["eDP-1"]["currentModeId"] == "1" and "zoals het was" in sp.melding.tekst.text(),
      f"28: resolutie kiezen (1280 × 800) en 'Terugzetten': weer 1920 × 1200 ({NepKies.items[:1]})")
# 29: de vraag zelf: Esc gaat terug, Enter ook (Terugzetten is de standaardknop)
from PySide6.QtCore import Qt as _Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

_d = ss.HoudenDialoog(sp)
_d.show()
QTest.keyClick(_d, _Qt.Key.Key_Escape)
klopt(_d.result() == ss.QDialog.DialogCode.Rejected and not _d.isVisible(), "29: Esc: terugzetten")
_d = ss.HoudenDialoog(sp)
klopt(_d.terug.isDefault() and not _d.houden.isDefault() and _d.terug.text() == "Terugzetten"
      and "15 seconden" in _d.teller.text(), "29: 'Terugzetten' is de standaardknop (Enter); 'Terug over 15 seconden'")
_d.close()
klopt(_d.result() == ss.QDialog.DialogCode.Rejected, "29: het kruisje: terugzetten")
sp.verander([])   # niets te doen: geen fout
wacht()

# 28: twee schermen (de laptop en een tv)
bi._VB["kscreen"] = twee()
sp.ververs()
wacht()
klopt(sp.schermen_kaart.isVisibleTo(sp) and sp.schermen_kop.isVisibleTo(sp)
      and list(sp.stand.inhoud.knoppen) == ["uitbreiden", "kopie", "alleen:eDP-1", "alleen:HDMI-A-1"]
      and [k.text() for k in sp.stand.inhoud.knoppen.values()] == ["Uitbreiden", "Hetzelfde beeld", "Alleen 1", "Alleen 2"]
      and sp.stand.inhoud.knoppen["uitbreiden"].isChecked() and sp.kies.inhoud.knoppen["eDP-1"].isChecked()
      and sp.kies_rij.uitleg.text() == "Ingebouwd scherm",
      "28: twee schermen: 'Je schermen' met vier keuzes (uitgebreid gekozen), instellen voor scherm 1 (de laptop)")
klopt(sp.beeld_kop.text() == "Scherm 1 · Ingebouwd scherm" and sp.hoofd_rij.isVisibleTo(sp)
      and sp.hoofd_chip.isVisibleTo(sp) and not sp.hoofd_knop.isVisibleTo(sp) and not sp.plek_rij.isVisibleTo(sp),
      f"28: de laptop is het hoofdscherm; geen 'Positie' voor het hoofdscherm ({sp.beeld_kop.text()!r})")
sp.kies.inhoud.knoppen["HDMI-A-1"].click()
klopt(sp.beeld_kop.text() == "Scherm 2 · Scherm of tv (HDMI)" and sp.hoofd_knop.isVisibleTo(sp)
      and sp.plek_rij.isVisibleTo(sp) and sp.plek.knoppen["rechts"].isChecked()
      and "1920 × 1080" in sp.resolutie_rij.uitleg.text() and sorted(sp.hz.inhoud.knoppen) == [50, 60]
      and sp.grootte.knoppen[1.5].isEnabled() and not sp.grootte.knoppen[1.75].isEnabled()
      and sp.grootte.knoppen[1.0].isChecked(),
      "28: de tv kiezen: zijn eigen resolutie (1920 × 1080), 50/60 Hz, 100 %, rechts van de laptop; tot 150 %")
sp.zet_grootte(1.5)
wacht()
wacht()
klopt(kscreen_vb()["HDMI-A-1"]["scale"] == 1.5 and kscreen_vb()["eDP-1"]["scale"] == 1.25
      and sp.kies.inhoud.knoppen["HDMI-A-1"].isChecked() and sp.grootte.knoppen[1.5].isChecked(),
      "28: de grootte geldt alleen voor het gekozen scherm (de tv 150 %, de laptop blijft 125 %)")
# B267: KWin picks the size of a new screen in steps of 5 % (13.3 inch full HD: 135 %). No button is chosen then, and the row says
# the real size; it looked as if 125 % was chosen, and a click on that changed the size.
_line = sp.grootte_rij.uitleg.text()
_sizes = {}
for _scale in (1.35, 1.7, 1.25):
    kscreen_vb()["HDMI-A-1"]["scale"] = _scale
    sp.ververs()
    wacht()
    _sizes[_scale] = ([k.text() for k in sp.grootte.knoppen.values() if k.isChecked()], sp.grootte_rij.uitleg.text())
klopt(_sizes == {1.35: ([], f"Nu: 135% · {_line}"), 1.7: ([], f"Nu: 170% · {_line}"), 1.25: (["125%"], _line)},
      f"B267: a size that is none of the buttons: none is chosen and the row says 135% ({_sizes})")
kscreen_vb()["HDMI-A-1"]["scale"] = 1.5
sp.ververs()
wacht()
sp.plek.knoppen["links"].click()
wacht()
wacht()
klopt(kscreen_vb()["HDMI-A-1"]["pos"] == {"x": 0, "y": 0} and kscreen_vb()["eDP-1"]["pos"] == {"x": 1280, "y": 0}
      and sp.plek.knoppen["links"].isChecked() and sp.beeld_kop.text().startswith("Scherm 2")
      and "Klaar" in sp.melding.tekst.text(),
      f"28: de tv links: de tv op 0,0, de laptop ernaast; hij blijft 'Scherm 2' ({kscreen_vb()['eDP-1']['pos']})")
sp.hoofd_knop.click()
wacht()
wacht()
klopt(kscreen_vb()["HDMI-A-1"]["priority"] == 1 and kscreen_vb()["eDP-1"]["priority"] == 2
      and sp.hoofd_chip.isVisibleTo(sp) and not sp.plek_rij.isVisibleTo(sp),
      "28: 'Maak hoofdscherm': de tv is nu het hoofdscherm (zonder 'Dit beeld houden?': dat is geen risico)")
ss.TERUG_NA = 1
houden_klikken("houden")
sp.stand.inhoud.knoppen["alleen:HDMI-A-1"].click()
wacht()
wacht()
klopt(kscreen_vb()["eDP-1"]["enabled"] is False and kscreen_vb()["HDMI-A-1"]["enabled"]
      and sp.stand.inhoud.knoppen["alleen:HDMI-A-1"].isChecked() and "blijft" in sp.melding.tekst.text()
      and not sp.bezig and sp.schermen_kaart.isEnabled(),
      f"28: 'Alleen 2' en 'Houden': de laptop staat uit ({sp.melding.tekst.text()!r})")
sp.kies.inhoud.knoppen["eDP-1"].click()
klopt(sp.uit_rij.isVisibleTo(sp) and not sp.resolutie_rij.isVisibleTo(sp) and not sp.grootte_rij.isVisibleTo(sp)
      and sp.beeld_kop.text() == "Scherm 1 · Ingebouwd scherm",
      "28: de laptop kiezen terwijl hij uit staat: 'Dit scherm staat uit' met 'Aanzetten'")
houden_klikken("houden")
sp.uit_rij.rechts.click()
wacht()
wacht()
klopt(kscreen_vb()["eDP-1"]["enabled"] and sp.stand.inhoud.knoppen["uitbreiden"].isChecked()
      and not sp.uit_rij.isVisibleTo(sp),
      f"28/I5: 'Aanzetten': weer uitgebreid, de laptop staat weer aan ({kscreen_vb()['eDP-1'].get('pos')})")
sp.kies.inhoud.knoppen["HDMI-A-1"].click()
sp.draai.knoppen[2].click()
wacht()
wacht_ms(1600)
wacht()
klopt(kscreen_vb()["HDMI-A-1"]["rotation"] == 1 and "zoals het was" in sp.melding.tekst.text(),
      f"28: de tv draaien en niets doen: na de tijd weer gewoon ({sp.melding.tekst.text()!r})")
ss.TERUG_NA = 15
sp.hide()
sp.schermen_anders()   # een scherm erbij terwijl de pagina weg is: niets
klopt(True, "28: een scherm in- of uitpluggen terwijl de pagina dicht is: geen fout")
bi._VB["kscreen"] = copy.deepcopy(EEN_VB)
venster.ga_naar("geluid")
venster.ga_naar("scherm")
wacht()
klopt(not sp.schermen_kaart.isVisibleTo(sp) and sp.beeld_kop.text() == "Beeld",
      "28: weer één scherm: geen 'Je schermen', het kopje is 'Beeld'")
print(f"\n{fouten} fout(en).")
venster.close()
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fouten else 0)
