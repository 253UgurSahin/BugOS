"""BugOS Instellingen: geluid (pactl), scherm (kscreen-doctor, logind, KWin), energie
(powerprofilesctl, batterij, powerdevilrc: scherm uit, slapen) en uiterlijk.

Hoort bij bugos_config (importeer het via daar). draai, VOORBEELD, _VB en de KDE-hulpjes komen via
bugos_config (_c.draai), zodat een test die bi.draai of bi.VOORBEELD vervangt dat ook hier ziet.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

import bugos_audio_devices as _audio
import bugos_brightness as _brightness
import bugos_config as _c
import bugos_power as _power
import bugos_screen_order as _screen_order
from bugos_base import fit_name, t


# ================================================================== geluid ===

@dataclass
class Uitgang:
    naam: str           # technische naam (voor pactl)
    omschrijving: str   # wat je ziet, bv. "Ingebouwde luidsprekers"
    standaard: bool
    icoon: str = "geluid"   # the line icon: speakers, headphones or a TV


def output_icon(s: dict) -> str:
    """The line icon of this sink of pactl: what it says about itself, or about the connector that is in use."""
    own = s.get("properties") if isinstance(s.get("properties"), dict) else {}
    text = " ".join(str(x) for x in (s.get("name"), s.get("description"), s.get("active_port"), own.get("device.form_factor"),
                                     own.get("device.icon_name"))).lower()
    if re.search(r"hdmi|displayport|\btv\b", text):
        return "tv"
    return "koptelefoon" if re.search(r"head(phone|set)|koptelefoon|earbud|\bbuds\b|airpods", text) else "geluid"


def _aangesloten(s: dict, standaard: str) -> bool:
    """Hangt er iets aan? Een HDMI-uitgang zonder scherm eraan staat er bij bijna elke laptop; kies je hem, dan is
    alles stil. Zoals KDE: alleen tonen als er iets aan hangt (of als hij nu gekozen is) (U496). Ook voor microfoons
    (een koptelefoonaansluiting zonder headset)."""
    poorten = [p for p in s.get("ports") or [] if isinstance(p, dict)]
    return s.get("name") == standaard or not poorten or any(p.get("availability") != "not available" for p in poorten)


def lees_uitgangen(json_tekst: str, standaard: str) -> list[Uitgang]:
    """Uit: pactl -f json list sinks (en pactl get-default-sink). Not auto_null, the "Dummy Output" that PipeWire makes
    when there is no sound card: it plays nowhere (B310; the quick menu leaves it out, too)."""
    try:
        data = json.loads(json_tekst or "[]")
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    return [Uitgang(s.get("name", ""), s.get("description") or s.get("name", ""), s.get("name") == standaard, output_icon(s))
            for s in data if isinstance(s, dict) and s.get("name") not in (None, "", "auto_null")
            and _aangesloten(s, standaard)]


def lees_volume(json_tekst: str, naam: str) -> tuple[int, bool]:
    """(volume in procent, stil) van één uitgang, uit pactl -f json list sinks."""
    try:
        data = json.loads(json_tekst or "[]")
    except ValueError:
        return 0, False
    for s in data:
        if isinstance(s, dict) and s.get("name") == naam:
            kanalen = [v.get("value_percent", "0%") for v in (s.get("volume") or {}).values() if isinstance(v, dict)]
            procent = [int(str(k).rstrip("%")) for k in kanalen if str(k).rstrip("%").isdigit()]
            return (round(sum(procent) / len(procent)) if procent else 0), bool(s.get("mute"))
    return 0, False


def geluid() -> tuple[int, bool, list[Uitgang] | None]:
    """(volume, stil, uitgangen). Outputs None: the sound server does not answer."""
    if _c.VOORBEELD:
        return _c._VB["volume"], _c._VB["stil"], [
            Uitgang("speakers", "Built-in speakers", _c._VB["uitgang"] == "speakers"),
            Uitgang("hdmi", "TV (HDMI)", _c._VB["uitgang"] == "hdmi", "tv"),
            Uitgang("headset", "Bugie's headphones", _c._VB["uitgang"] == "headset", "koptelefoon")]
    standaard = _c.draai("pactl", "get-default-sink", timeout=5)[1].strip()
    code, uit = _c.draai("pactl", "-f", "json", "list", "sinks", timeout=5)
    if code != 0:
        return 0, False, None
    volume, stil = lees_volume(uit, standaard)
    return volume, stil, lees_uitgangen(uit, standaard)


LOUDEST = 150   # other mixers go this far; our slider only as far as the volume already is (Regelaar)


def zet_volume(procent: int) -> None:
    if _c.VOORBEELD:
        _c._VB["volume"] = procent
        return
    _c.draai("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{max(0, min(procent, LOUDEST))}%", timeout=5)


def zet_stil(stil: bool) -> None:
    if _c.VOORBEELD:
        _c._VB["stil"] = stil
        return
    _c.draai("pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if stil else "0", timeout=5)


def kies_uitgang(naam: str) -> None:
    if _c.VOORBEELD:
        _c._VB["uitgang"] = naam
        return
    # The way of the quick menu: apps that were moved to another output by hand come along (B314).
    if not _audio.set_default_output(naam, lambda *cmd: _c.draai(*cmd, timeout=5)[1]):
        _c.draai("pactl", "set-default-sink", naam, timeout=5)


# --------------------------------------------------------------- microfoon ---

@dataclass
class Ingang:
    naam: str           # technische naam (voor pactl), bv. alsa_input.pci-0000_00_1f.3.analog-stereo
    omschrijving: str   # wat je ziet, bv. "Ingebouwde microfoon"
    standaard: bool


@dataclass
class Headset:
    """Een bluetooth-headset die nu alleen muziek doet (A2DP): zijn microfoon werkt pas in de stand 'bellen' (I6)."""
    kaart: str          # bluez_card.AA_BB_CC_DD_EE_FF
    omschrijving: str
    profiel: str        # het profiel voor bellen, bv. headset-head-unit


@dataclass
class Microfoon:
    bereikbaar: bool    # reageert het geluid (PipeWire)?
    volume: int
    stil: bool
    ingangen: list[Ingang]
    headsets: list[Headset] = field(default_factory=list)


def geldige_bron(naam: str) -> bool:
    """Een naam van pactl (alsa_input.pci-0000_00_03.0.analog-stereo, bluez_input.AA_BB.0, @DEFAULT_SOURCE@)."""
    return isinstance(naam, str) and re.fullmatch(r"[A-Za-z0-9_.:@+-]+", naam) is not None and not naam.startswith("-")


def is_monitor(s: dict) -> bool:
    """De 'monitor' van een luidspreker (wat eruit komt) is geen microfoon."""
    eigen = s.get("properties") if isinstance(s.get("properties"), dict) else {}
    return bool(s.get("monitor_source")) or eigen.get("device.class") == "monitor" or \
        str(s.get("name", "")).endswith(".monitor")


def lees_ingangen(json_tekst: str, standaard: str) -> list[Ingang]:
    """Uit: pactl -f json list sources (en pactl get-default-source): de echte microfoons."""
    try:
        data = json.loads(json_tekst or "[]")
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    return [Ingang(s["name"], s.get("description") or s["name"], s["name"] == standaard)
            for s in data if isinstance(s, dict) and s.get("name") and not is_monitor(s) and _aangesloten(s, standaard)]


def lees_headsets(json_tekst: str) -> list[Headset]:
    """Uit: pactl -f json list cards: bluetooth-headsets die nu op 'muziek' staan maar ook kunnen bellen."""
    try:
        data = json.loads(json_tekst or "[]")
    except ValueError:
        return []
    uit = []
    for k in data if isinstance(data, list) else []:
        if not isinstance(k, dict) or not str(k.get("name", "")).startswith("bluez_card."):
            continue
        if not str(k.get("active_profile", "")).startswith("a2dp"):
            continue
        profielen = k.get("profiles") if isinstance(k.get("profiles"), dict) else {}
        bellen = [(p.get("priority", 0) if isinstance(p, dict) else 0, naam) for naam, p in profielen.items()
                  if str(naam).startswith("headset-head-unit") and isinstance(p, dict) and p.get("available", True)
                  and p.get("sources", 1)]
        if not bellen or not geldige_bron(k["name"]):
            continue
        profiel = max(bellen)[1]
        if not geldige_bron(profiel):
            continue
        eigen = k.get("properties") if isinstance(k.get("properties"), dict) else {}
        uit.append(Headset(k["name"], eigen.get("device.description") or eigen.get("device.alias") or k["name"], profiel))
    return uit


def _vb_ingangen() -> list[Ingang]:
    gekozen = _c._VB["ingang"]
    return [Ingang("builtin-mic", t("Ingebouwde microfoon", "Built-in microphone"), gekozen == "builtin-mic"),
            Ingang("webcam-mic", t("Microfoon van de webcam", "Webcam microphone"), gekozen == "webcam-mic"),
            Ingang("headset-mic", t("Headset van Bugie", "Bugie's headset"), gekozen == "headset-mic")]


_c._VB.setdefault("mic_volume", 80)
_c._VB.setdefault("mic_stil", False)
_c._VB.setdefault("ingang", "builtin-mic")


def microfoon() -> Microfoon:
    if _c.VOORBEELD:
        return Microfoon(True, _c._VB["mic_volume"], _c._VB["mic_stil"], _vb_ingangen())
    standaard = _c.draai("pactl", "get-default-source", timeout=5)[1].strip()
    code, uit = _c.draai("pactl", "-f", "json", "list", "sources", timeout=5)
    ingangen = lees_ingangen(uit, standaard) if code == 0 else []
    if any(i.standaard for i in ingangen):
        volume, stil = lees_volume(uit, standaard)
    else:   # de standaard is een 'monitor' of staat er niet bij: niets gekozen
        volume, stil = 0, False
    headsets = lees_headsets(_c.draai("pactl", "-f", "json", "list", "cards", timeout=5)[1]) if code == 0 else []
    return Microfoon(code == 0, volume, stil, ingangen, headsets)


def zet_microfoon_volume(procent: int) -> None:
    if _c.VOORBEELD:
        _c._VB["mic_volume"] = procent
        return
    _c.draai("pactl", "set-source-volume", "@DEFAULT_SOURCE@", f"{max(0, min(procent, LOUDEST))}%", timeout=5)


def zet_microfoon_stil(stil: bool) -> None:
    if _c.VOORBEELD:
        _c._VB["mic_stil"] = stil
        return
    _c.draai("pactl", "set-source-mute", "@DEFAULT_SOURCE@", "1" if stil else "0", timeout=5)


def kies_ingang(naam: str) -> bool:
    if not geldige_bron(naam) or naam.startswith("@"):
        return False
    if _c.VOORBEELD:
        _c._VB["ingang"] = naam
        return True
    return _c.draai("pactl", "set-default-source", naam, timeout=5)[0] == 0


def headset_bellen(kaart: str, profiel: str) -> bool:
    """Zet een bluetooth-headset op 'bellen' (dan werkt zijn microfoon). Alleen een profiel dat de kaart zelf noemt."""
    if not geldige_bron(kaart) or not geldige_bron(profiel):
        return False
    if _c.VOORBEELD:
        return True
    bekend = lees_headsets(_c.draai("pactl", "-f", "json", "list", "cards", timeout=5)[1])
    if not any(h.kaart == kaart and h.profiel == profiel for h in bekend):
        return False
    return _c.draai("pactl", "set-card-profile", kaart, profiel, timeout=8)[0] == 0


def microfoon_klaar() -> str:
    """Vlak voor de test: 'ok', 'stil' (de microfoon staat uit) of 'weg' (de gekozen microfoon is er niet meer:
    parec neemt dan stilletjes een andere op, I9)."""
    m = microfoon()
    if not m.bereikbaar or not any(i.standaard for i in m.ingangen):
        return "weg"
    return "stil" if m.stil else "ok"


def microfoon_test_opdracht(naam: str = "@DEFAULT_SOURCE@") -> list[str]:
    """parec: 8000 keer per seconde, mono, 16 bits. Plasma toont dan 'BugOS Settings gebruikt de microfoon'.
    Er wordt niets opgeslagen: alleen de hoogste waarde van elk stukje telt."""
    if not geldige_bron(naam) or shutil.which("parec") is None:
        return []
    return ["parec", "-d", naam, "-n", "BugOS Settings", "--stream-name=Microphone test", "--raw", "--format=s16le",
            "--channels=1", "--rate=8000", "--latency-msec=50"]


def niveau(data: bytes) -> int:
    """Hoe hard (0..100) een stukje geluid is: de hoogste uitslag, in decibel, van -60 dB (0) tot 0 dB (100)."""
    import array
    import math
    import sys
    if len(data) < 2:
        return 0
    getallen = array.array("h")
    getallen.frombytes(bytes(data[:len(data) - len(data) % 2]))
    if sys.byteorder == "big":
        getallen.byteswap()
    piek = max(abs(x) for x in getallen)
    if piek <= 0:
        return 0
    db = 20 * math.log10(min(piek, 32767) / 32767)
    return round(min(max((db + 60) / 60, 0), 1) * 100)


# ---------------------------------------------------- apps die geluid maken ---

def lees_apps(json_tekst: str) -> list[tuple[int, str, int, str]]:
    """Uit: pactl -f json list sink-inputs -> [(nummer, naam, volume, icon)]. Niet: gepauzeerd of meldingsgeluidjes."""
    try:
        data = json.loads(json_tekst or "[]")
    except ValueError:
        return []
    uit = []
    for s in data if isinstance(data, list) else []:
        if not isinstance(s, dict) or s.get("corked") or not str(s.get("index", "")).isdigit():
            continue
        eigen = s.get("properties") if isinstance(s.get("properties"), dict) else {}
        if eigen.get("media.role") == "event":
            continue
        kanalen = [str(v.get("value_percent", "0%")).rstrip("%") for v in (s.get("volume") or {}).values()
                   if isinstance(v, dict)]
        procent = [int(k) for k in kanalen if k.isdigit()]
        naam = eigen.get("application.name") or eigen.get("application.process.binary") or t("Onbekende app", "Unknown app")
        icon = next((str(eigen[k]) for k in ("application.icon_name", "pipewire.access.portal.app_id", "application.id",
                                             "application.process.binary") if eigen.get(k)), "")
        uit.append((int(s["index"]), str(naam), min(100, round(sum(procent) / len(procent))) if procent else 0, icon))
    return uit


_c._VB.setdefault("apps_geluid", None)


def apps_geluid() -> list[tuple[int, str, int, str]]:
    if _c.VOORBEELD:
        if _c._VB["apps_geluid"] is None:
            _c._VB["apps_geluid"] = [(1, "Firefox", 80, "firefox"), (2, t("Muziek", "Music"), 45, "bugos-muziek")]
        return list(_c._VB["apps_geluid"])
    code, uit = _c.draai("pactl", "-f", "json", "list", "sink-inputs", timeout=5)
    return lees_apps(uit) if code == 0 else []


def zet_app_volume(nummer: int, procent: int) -> bool:
    if _c.VOORBEELD:
        _c._VB["apps_geluid"] = [(n, a, procent if n == nummer else v, i) for n, a, v, i in apps_geluid()]
        return True
    return _c.draai("pactl", "set-sink-input-volume", str(int(nummer)), f"{max(0, min(int(procent), 100))}%",
                    timeout=5)[0] == 0


# ================================================================== scherm ===

def backlight() -> Path | None:
    """De schermverlichting van een laptop (een losse monitor heeft dit meestal niet)."""
    basis = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "backlight"
    for pad in sorted(basis.glob("*")):
        if (pad / "max_brightness").exists():
            return pad
    return None


def _run(*cmd: str) -> str:
    return _c.draai(*cmd, timeout=3)[1]


def helderheid() -> int | None:
    """Brightness in percent, the same as the quick menu's slider: PowerDevil's org.kde.ScreenBrightness first (a
    laptop panel, an external monitor over DDC/CI: bugos_brightness), else the laptop backlight; None: nothing can
    change it (the row is hidden)."""
    if _c.VOORBEELD:
        return _c._VB["helderheid"]
    scherm = _brightness.main_display(_run)
    if scherm is not None:
        return _brightness.percent(scherm)
    pad = backlight()
    if pad is None:
        return None
    try:
        return round(int((pad / "brightness").read_text()) / max(int((pad / "max_brightness").read_text()), 1) * 100)
    except (OSError, ValueError):
        return None


def zet_helderheid(procent: int) -> None:
    """Through PowerDevil when it is there (one owner, like the quick menu), else via logind: dat mag zonder
    wachtwoord voor wie achter de computer zit."""
    if _c.VOORBEELD:
        _c._VB["helderheid"] = procent
        return
    scherm = _brightness.main_display(_run)
    if scherm is not None:
        _brightness.set_percent(_run, scherm, procent)
        return
    pad = backlight()
    if pad is None:
        return
    try:
        maximum = int((pad / "max_brightness").read_text())
    except (OSError, ValueError):
        return
    waarde = max(1, round(maximum * max(5, min(procent, 100)) / 100))
    _c.draai("gdbus", "call", "--system", "--dest", "org.freedesktop.login1", "--object-path",
          "/org/freedesktop/login1/session/auto", "--method", "org.freedesktop.login1.Session.SetBrightness",
          "backlight", pad.name, str(waarde), timeout=5)


def lees_schalen(json_tekst: str) -> list[tuple[str, float]]:
    """Uit: kscreen-doctor -j -> [(naam, schaal)] van de schermen die aan staan."""
    try:
        data = json.loads(json_tekst or "{}")
    except ValueError:
        return []
    return [(o.get("name", ""), float(o.get("scale", 1.0))) for o in data.get("outputs", [])
            if isinstance(o, dict) and o.get("enabled") and o.get("connected", True)]


def schaal() -> float:
    if _c.VOORBEELD:
        return _c._VB["schaal"]
    schermen = lees_schalen(_c.draai("kscreen-doctor", "-j", timeout=KSCREEN_TIJD)[1])
    return schermen[0][1] if schermen else 1.0


def zet_schaal(waarde: float, naam: str | None = None) -> bool:
    """Alles groter of kleiner: voor één scherm (naam), of voor elk scherm dat aan staat. kscreen-doctor zegt altijd
    'gelukt' (ook als het niet lukte), dus pas_toe kijkt daarna of het echt zo staat (P1)."""
    if waarde not in SCHALEN:
        return False
    if _c.VOORBEELD:
        _c._VB["schaal"] = waarde
    lijst = beeldschermen()
    if not lijst:
        return False
    namen = [s.naam for s in lijst if s.aan and (naam is None or s.naam == naam)]
    if not namen:
        return False
    stappen = [x for n in namen for x in stappen_schaal(n, waarde)]
    return pas_toe(stappen + plekken_na(lijst, stappen))


# ------------------------------------------------------------ beeldschermen ---
# kscreen-doctor -j: alles over de schermen. Let op: kscreen-doctor geeft ALTIJD code 0, ook als het niet lukte, en
# neemt ook onzin aan (scale.0.1). Daarom sturen we alleen waarden uit vaste lijsten en lezen we daarna opnieuw.

SCHALEN = (1.0, 1.25, 1.5, 1.75, 2.0)
# Bij een grootte moet er minstens zoveel (logische) ruimte overblijven, anders past niets meer, ook de knop terug
# niet (U397). Eén getal: wil je 125 % op een laptop van 1280x800, zet MIN_HOOGTE dan op 600.
MIN_BREEDTE, MIN_HOOGTE = 1024, 700
DRAAI_NAAM = {1: "none", 2: "left", 4: "inverted", 8: "right", 16: "flipped", 32: "flipped90", 64: "flipped180",
              128: "flipped270"}
NAAM_DRAAI = {v: k for k, v in DRAAI_NAAM.items()}
GEKANTELD = (2, 8, 32, 128)   # op zijn kant: breedte en hoogte wisselen
RISICO = (".mode.", ".rotation.", ".enable", ".disable", ".mirror.")   # hiermee kan het scherm zwart worden
HERLEES_WACHT = 0.7   # seconden tussen twee keer kijken of een verandering er echt is (tests: 0)
# Hoe lang kscreen-doctor mag duren, voor elke aanroep hetzelfde (lezen, toepassen en daarna controleren). In de VM
# duurde 'kscreen-doctor -j' 12 s (2026-11-27). Lezen kreeg toen al 20 s, maar het controleren na spiegelen of
# uitbreiden nog 8 s: dan liep die controle af terwijl het beeld al goed stond, BugOS dacht dat het mislukt was en
# zette alles terug. Zo leek 'hetzelfde beeld' en 'uitbreiden' niet meer te werken. Eén getal voorkomt dat weer.
KSCREEN_TIJD = 25


@dataclass
class Stand:
    """Een stand van een scherm: resolutie en verversing (kscreen 'mode')."""
    id: str
    breed: int
    hoog: int
    hz: float


@dataclass
class Beeldscherm:
    id: int
    naam: str                  # de aansluiting, bv. eDP-1 of HDMI-A-1
    soort: str                 # "ingebouwd" | "hdmi" | "anders"
    aan: bool
    hoofd: bool                # het hoofdscherm (taakbalk, nieuwe vensters)
    stand_id: str
    standen: list[Stand]
    voorkeur_id: str
    draai: int                 # 1 gewoon, 2 links, 4 omgekeerd, 8 rechts (16..128 gespiegeld)
    schaal: float
    x: int
    y: int
    breed: int                 # echte beeldpunten, na het draaien
    hoog: int
    kopie_van: int = 0         # id van het scherm dat dit scherm nadoet (0: niets)
    number: int = 0            # KWin's number for this screen, also when it is off (bugos_screen_order)
    hdr: bool | None = None    # HDR is on or off; None: this monitor cannot do HDR (hdr_state)
    model: str = ""

    @property
    def logisch(self) -> tuple[int, int]:
        s = self.schaal or 1.0
        return round(self.breed / s), round(self.hoog / s)

    def stand(self, stand_id: str | None = None) -> Stand | None:
        sid = self.stand_id if stand_id is None else stand_id
        return next((m for m in self.standen if m.id == sid), None)


def _getal(waarde, standaard: int = 0) -> int:
    try:
        return int(waarde)
    except (TypeError, ValueError):
        return standaard


def hdr_state(o: dict) -> bool | None:
    """HDR of one screen of 'kscreen-doctor -j': on (with wide colour gamut, as KDE switches it), off, or None: it cannot
    do HDR. The keys are only there for what a monitor can do."""
    hdr, wide = o.get("hdr"), o.get("wcg")
    return hdr and wide if isinstance(hdr, bool) and isinstance(wide, bool) else None


def lees_beeldschermen(json_tekst: str) -> list[Beeldscherm]:
    """Uit: kscreen-doctor -j -> de aangesloten schermen: eerst die aan staan (van links naar rechts), dan de rest."""
    try:
        data = json.loads(json_tekst or "{}")
    except ValueError:
        return []
    if not isinstance(data, dict) or not isinstance(data.get("outputs"), list):
        return []
    lijst: list[Beeldscherm] = []
    for o in data["outputs"]:
        if not isinstance(o, dict) or not o.get("name") or not o.get("connected", True):
            continue
        standen = []
        for m in o.get("modes") or []:
            if not isinstance(m, dict) or not str(m.get("id", "")).isdigit():
                continue
            maat = m.get("size") or {}
            b, h = _getal(maat.get("width")), _getal(maat.get("height"))
            try:
                hz = float(m.get("refreshRate") or 0)
            except (TypeError, ValueError):
                hz = 0.0
            if b > 0 and h > 0:
                standen.append(Stand(str(m["id"]), b, h, hz))
        stand_id = str(o.get("currentModeId") or "")
        voorkeur = [str(p) for p in o.get("preferredModes") or [] if str(p).isdigit()]
        naam = str(o["name"])
        soort = o.get("type")
        if soort == 7 or naam.startswith(("eDP", "LVDS", "DSI")):
            soort_naam = "ingebouwd"
        elif soort == 6 or naam.startswith("HDMI"):
            soort_naam = "hdmi"
        else:
            soort_naam = "anders"
        maat = o.get("size") or {}
        pos = o.get("pos") or {}
        try:
            schaal_ = round(float(o.get("scale") or 1.0), 4)
        except (TypeError, ValueError):
            schaal_ = 1.0
        lijst.append(Beeldscherm(
            id=_getal(o.get("id")), naam=naam, soort=soort_naam, aan=bool(o.get("enabled")),
            hoofd=False, stand_id=stand_id, standen=standen, number=_screen_order.number(o),
            voorkeur_id=voorkeur[0] if voorkeur else stand_id, draai=_getal(o.get("rotation"), 1) or 1,
            schaal=schaal_ if schaal_ > 0 else 1.0, x=_getal(pos.get("x")), y=_getal(pos.get("y")),
            breed=_getal(maat.get("width")), hoog=_getal(maat.get("height")),
            kopie_van=_getal(o.get("replicationSource")), hdr=hdr_state(o)))
    aan = sorted((s for s in lijst if s.aan), key=lambda s: (s.x, s.y))
    uit = sorted((s for s in lijst if not s.aan), key=lambda s: s.naam)
    if aan:
        min(aan, key=lambda s: s.number).hoofd = True
    return aan + uit


def _voorbeeld_schermen() -> dict:
    """Voorbeeld in de vorm van kscreen-doctor -j (zodat dezelfde lezer draait). BUGOS_VB_SCHERMEN=2: met een tv."""
    ingebouwd = {"id": 1, "name": "eDP-1", "type": 7, "connected": True, "enabled": True, "priority": 1,
                 "pos": {"x": 0, "y": 0}, "scale": 1.25, "rotation": 1, "currentModeId": "1", "preferredModes": ["1"],
                 "replicationSource": 0, "size": {"width": 1920, "height": 1200},
                 "modes": [{"id": "1", "name": "1920x1200@60", "refreshRate": 60.0, "size": {"width": 1920, "height": 1200}},
                           {"id": "2", "name": "1920x1200@48", "refreshRate": 48.0, "size": {"width": 1920, "height": 1200}},
                           {"id": "3", "name": "1680x1050@60", "refreshRate": 59.95, "size": {"width": 1680, "height": 1050}},
                           {"id": "4", "name": "1280x800@60", "refreshRate": 59.81, "size": {"width": 1280, "height": 800}}]}
    tv = {"id": 2, "name": "HDMI-A-1", "type": 6, "connected": True, "enabled": True, "priority": 2,
          "pos": {"x": 1536, "y": 0}, "scale": 1.0, "rotation": 1, "currentModeId": "13", "preferredModes": ["12"],
          "replicationSource": 0, "size": {"width": 1920, "height": 1080},
          "modes": [{"id": "11", "name": "3840x2160@30", "refreshRate": 30.0, "size": {"width": 3840, "height": 2160}},
                    {"id": "12", "name": "3840x2160@60", "refreshRate": 59.94, "size": {"width": 3840, "height": 2160}},
                    {"id": "13", "name": "1920x1080@60", "refreshRate": 60.0, "size": {"width": 1920, "height": 1080}},
                    {"id": "14", "name": "1920x1080@50", "refreshRate": 50.0, "size": {"width": 1920, "height": 1080}},
                    {"id": "15", "name": "1280x720@60", "refreshRate": 60.0, "size": {"width": 1280, "height": 720}}]}
    return {"outputs": [ingebouwd, tv] if os.environ.get("BUGOS_VB_SCHERMEN") == "2" else [ingebouwd]}


_c._VB.setdefault("kscreen", _voorbeeld_schermen())


def beeldschermen() -> list[Beeldscherm] | None:
    """De schermen; None als kscreen-doctor er niet is, niet werkt of geen scherm kent (dan toont de pagina alleen
    de grootte, zoals vroeger)."""
    if _c.VOORBEELD:
        return lees_beeldschermen(json.dumps(_c._VB["kscreen"])) or None
    # Ruim de tijd (het gebeurt op de achtergrond) en één keer opnieuw: net na het inloggen of op een trage computer
    # duurde kscreen-doctor langer dan de 8 s van vroeger, en dan verdwenen spiegelen en uitbreiden zonder uitleg
    # (VM-test 2026-11-27: 12 s).
    for poging in range(2):
        code, uit = _c.draai("kscreen-doctor", "-j", timeout=KSCREEN_TIJD)
        if code == 127:
            return None   # kscreen-doctor is er niet
        lijst = lees_beeldschermen(uit) if code == 0 else []
        if lijst:
            return lijst
        if not poging:
            time.sleep(1.5)
    return None


def grootste_schaal(s: Beeldscherm) -> float:
    """De grootste grootte waarbij dit scherm nog minstens 1024x700 logische beeldpunten heeft (U397), uit de echte
    beeldpunten van kscreen-doctor. (Qt zegt onder Wayland bij 125 % dat het scherm 2x zo groot is: P2.)"""
    b, h = s.breed, s.hoog
    if b <= 0 or h <= 0:
        st = s.stand() or s.stand(s.voorkeur_id)
        if st is None:
            return 1.0
        b, h = (st.hoog, st.breed) if s.draai in GEKANTELD else (st.breed, st.hoog)
    beste = 1.0
    for w in SCHALEN:
        if b / w >= MIN_BREEDTE and h / w >= MIN_HOOGTE:
            beste = w
    return beste


# Een stap voor kscreen-doctor die BugOS zelf maakt uit wat je kiest: alleen deze waarden.
_NAAM = r"(?!-)[A-Za-z0-9_-]+"   # kscreen-doctor splitst op '.', dus een punt kan niet in de naam
_STAP = re.compile(r"output\.(" + _NAAM + r")\.(enable|disable|primary|priority\.\d{1,3}|mode\.\d{1,4}|"
                   r"rotation\.(?:none|left|right|"
                   r"inverted|flipped|flipped90|flipped180|flipped270)|scale\.(?:1|1\.25|1\.5|1\.75|2)|"
                   r"position\.-?\d{1,5},-?\d{1,5}|mirror\.(?:" + _NAAM + r"))")
# Een stap om terug te zetten wat er stond: die waarden komen uit kscreen-doctor -j zelf (een grootte van 110 % uit
# KDE kan dus ook), maar nog steeds niets geks (I2). The resolution is written out: see _mode_numbers.
_HERSTEL = re.compile(r"output\.(" + _NAAM + r")\.(enable|disable|primary|priority\.\d{1,3}|"
                      r"mode\.(?:\d{1,5}|\d{2,5}x\d{2,5}@\d{1,3}(?:\.\d{1,4})?)|"
                      r"rotation\.(?:none|left|right|"
                      r"inverted|flipped|flipped90|flipped180|flipped270)|scale\.(\d(?:\.\d{1,4})?)|"
                      r"position\.-?\d{1,5},-?\d{1,5}|mirror\.(?:" + _NAAM + r")|hdrAndWcg\.(?:enable|disable))")


def geldige_stap(stap: str) -> bool:
    return isinstance(stap, str) and _STAP.fullmatch(stap) is not None


def geldige_herstel(stap: str) -> bool:
    if not isinstance(stap, str):
        return False
    m = _HERSTEL.fullmatch(stap)
    if m is None:
        return False
    return m.group(3) is None or 0.5 <= float(m.group(3)) <= 4.0


def _ontleed(stap: str) -> tuple[str, str, str]:
    """'output.HDMI-A-1.mode.12' -> ('HDMI-A-1', 'mode', '12'); 'output.X.enable' -> ('X', 'aan', 'ja')."""
    _o, naam, rest = stap.split(".", 2)
    if rest in ("enable", "disable"):
        return naam, "aan", "ja" if rest == "enable" else "nee"
    if rest == "primary":
        return naam, "hoofd", "ja"
    soort, _p, waarde = rest.partition(".")
    return naam, soort, waarde


def _mode_numbers(stappen: list[str], lijst: list[Beeldscherm]) -> list[str]:
    """The same steps with the number that a resolution has in this list ('mode.1920x1080@59.94' -> 'mode.13').

    kscreen-doctor counts the resolutions of all the connected screens together, again in every call. So a number from
    before is another resolution, or none, as soon as a screen is gone; what goes back later names the resolution itself.
    A resolution that the screen does not have now stays written out."""
    standen = {s.naam: s.standen for s in lijst}
    uit = []
    for stap in stappen:
        naam, soort, waarde = _ontleed(stap)
        if soort == "mode" and "@" in waarde:
            maat, _at, hz = waarde.partition("@")
            zelfde = [m for m in standen.get(naam, []) if f"{m.breed}x{m.hoog}" == maat and abs(m.hz - float(hz)) < 0.5]
            if zelfde:
                stap = f"output.{naam}.mode.{min(zelfde, key=lambda m: abs(m.hz - float(hz))).id}"
        uit.append(stap)
    return uit


def _verwacht(stappen: list[str]) -> dict[tuple[str, str], str]:
    """Per scherm en eigenschap: wat de laatste stap ervan zegt."""
    uit: dict[tuple[str, str], str] = {}
    for stap in stappen:
        naam, soort, waarde = _ontleed(stap)
        uit[(naam, soort)] = waarde
    return uit


def klopt_na(stappen: list[str], lijst: list[Beeldscherm]) -> bool:
    """Staat alles nu zoals de stappen zeiden? (kscreen-doctor zegt het zelf niet eerlijk.)"""
    per_naam = {s.naam: s for s in lijst}
    id_van = {s.naam: s.id for s in lijst}
    verwacht = _verwacht(stappen)
    numbers: list[int] = []
    for (naam, soort), waarde in verwacht.items():
        s = per_naam.get(naam)
        if s is None:
            return False
        if soort == "priority":
            if s.aan:
                numbers.append(s.number)   # these steps are in the wanted order; the numbers themselves are KWin's
            continue
        if soort == "aan":
            if s.aan != (waarde == "ja"):
                return False
            continue
        if soort == "hdrAndWcg":      # KWin keeps it for a screen that is off too
            if bool(s.hdr) != (waarde == "enable"):
                return False
            continue
        if not s.aan:
            if verwacht.get((naam, "aan")) == "nee":
                continue   # het staat uit: de rest doet er niet toe
            return False
        if soort == "hoofd" and not s.hoofd:
            return False
        if soort == "mode" and s.stand_id != waarde:
            return False
        if soort == "rotation" and s.draai != NAAM_DRAAI.get(waarde):
            return False
        if soort == "scale" and abs(s.schaal - float(waarde)) >= 0.01:
            return False
        if soort == "position" and (s.x, s.y) != tuple(int(v) for v in waarde.split(",")):
            return False
        if soort == "mirror" and s.kopie_van != (0 if waarde == "none" else id_van.get(waarde, -1)):
            return False
    return numbers == sorted(numbers)


def _voorbeeld_toepassen(stappen: list[str]) -> None:
    """Voorbeeldstand: doe de stappen op het voorbeeld (_VB['kscreen']), zoals KWin het zou doen."""
    outputs = {o["name"]: o for o in _c._VB["kscreen"]["outputs"]}
    for stap in stappen:
        naam, soort, waarde = _ontleed(stap)
        o = outputs.get(naam)
        if o is None:
            continue
        if soort == "aan":
            o["enabled"] = waarde == "ja"
        elif soort == "hoofd":
            o["priority"] = 1
            for i, ander in enumerate(x for x in outputs.values() if x is not o):
                ander["priority"] = i + 2
        elif soort == "priority":
            o["priority"] = int(waarde)
            on = [x for x in outputs.values() if x["enabled"]]
            for i, x in enumerate(sorted(on, key=lambda x: (x["priority"], x is o)), 1):
                x["priority"] = i
        elif soort == "mode":
            m = next((m for m in o["modes"] if m["id"] == waarde), None)
            if m is not None:
                o["currentModeId"] = waarde
                b, h = m["size"]["width"], m["size"]["height"]
                o["size"] = {"width": h, "height": b} if o["rotation"] in GEKANTELD else {"width": b, "height": h}
        elif soort == "rotation":
            oud, nieuw = o["rotation"], NAAM_DRAAI[waarde]
            if (oud in GEKANTELD) != (nieuw in GEKANTELD):
                o["size"] = {"width": o["size"]["height"], "height": o["size"]["width"]}
            o["rotation"] = nieuw
        elif soort == "scale":
            o["scale"] = float(waarde)
        elif soort == "position":
            x, y = (int(v) for v in waarde.split(","))
            o["pos"] = {"x": x, "y": y}
        elif soort == "mirror":
            o["replicationSource"] = 0 if waarde == "none" else outputs.get(waarde, {}).get("id", 0)
        elif soort == "hdrAndWcg" and hdr_state(o) is not None:
            o["hdr"] = o["wcg"] = waarde == "enable"


def pas_toe(stappen: list[str], herstel: bool = False, nu: list[Beeldscherm] | None = None) -> bool:
    """Geef de stappen aan kscreen-doctor en kijk daarna of het echt zo staat. Eén stap die niet mag: niets doen.
    herstel=True: stappen die terugzetten wat er stond (uit kscreen-doctor -j zelf, zie geldige_herstel); nu: the screens
    as they are now, when you just read them."""
    if not stappen:
        return True
    toets = geldige_herstel if herstel else geldige_stap
    if not all(toets(s) for s in stappen):
        return False
    opdracht = stappen
    if herstel:
        # One step that kscreen-doctor cannot do, and it does nothing at all: a resolution that is not there any more is
        # left out, so that the rest goes back. The look afterwards sees that it is not all there.
        opdracht = [s for s in _mode_numbers(stappen, nu if nu is not None else beeldschermen() or []) if "@" not in s]
    if _c.VOORBEELD:
        _voorbeeld_toepassen(opdracht)
        return True
    if not opdracht:
        return False
    # Toepassen en controleren met dezelfde ruime tijd (KSCREEN_TIJD): een te korte controle maakte van een
    # gelukte verandering een mislukte, en dan zette BugOS je scherm terug.
    code, uit = _c.draai("kscreen-doctor", *opdracht, timeout=KSCREEN_TIJD)
    if code != 0 or "not found" in uit.lower() or "failed" in uit.lower():
        # 'Output mode 9999x9999@60 not found.', 'applying config failed! ...' (met code 0)
        return False
    for poging in range(2):
        if poging:
            time.sleep(HERLEES_WACHT)   # KWin kan net even later klaar zijn
        code, uit = _c.draai("kscreen-doctor", "-j", timeout=KSCREEN_TIJD)
        lijst = lees_beeldschermen(uit) if code == 0 else []
        if lijst and klopt_na(_mode_numbers(stappen, lijst), lijst):
            return True
    return False


# ------------------------------------------------------------- de stappen ---

def resoluties(s: Beeldscherm) -> list[tuple[int, int, bool]]:
    """[(breed, hoog, aanbevolen)], de grootste eerst."""
    voorkeur = s.stand(s.voorkeur_id)
    maten = sorted({(m.breed, m.hoog) for m in s.standen}, key=lambda bh: (bh[0] * bh[1], bh[0]), reverse=True)
    return [(b, h, voorkeur is not None and (b, h) == (voorkeur.breed, voorkeur.hoog)) for b, h in maten]


def huidige_resolutie(s: Beeldscherm) -> tuple[int, int]:
    """De resolutie van nu (zoals het scherm hem kent, niet gedraaid)."""
    st = s.stand()
    if st is not None:
        return st.breed, st.hoog
    return (s.hoog, s.breed) if s.draai in GEKANTELD else (s.breed, s.hoog)


def verversingen(s: Beeldscherm, breed: int, hoog: int) -> list[tuple[str, int]]:
    """[(stand_id, Hz afgerond)] bij deze resolutie, oplopend. 59,94 en 60 zijn allebei '60 Hz' (de hoogste telt).
    Meer dan 4: de 4 hoogste en die van nu (nooit meer dan 5 knoppen)."""
    emmers: dict[int, Stand] = {}
    for m in s.standen:
        if (m.breed, m.hoog) == (breed, hoog) and m.hz > 0:
            k = round(m.hz)
            if k not in emmers or m.hz > emmers[k].hz:
                emmers[k] = m
    hz = sorted(emmers)
    if len(hz) > 4:
        nu = s.stand()
        houden = set(hz[-4:])
        if nu is not None and (nu.breed, nu.hoog) == (breed, hoog) and round(nu.hz) in emmers:
            houden.add(round(nu.hz))
        hz = sorted(houden)
    return [(emmers[k].id, k) for k in hz]


def stand_voor(s: Beeldscherm, breed: int, hoog: int, hz: int | None = None) -> str:
    """De stand voor deze resolutie: met deze Hz; anders de Hz van nu als die er is; anders de hoogste."""
    passend = [m for m in s.standen if (m.breed, m.hoog) == (breed, hoog)]
    if not passend:
        return ""
    if hz is None:
        nu = s.stand()
        if nu is not None and any(round(m.hz) == round(nu.hz) for m in passend):
            hz = round(nu.hz)
    if hz is not None:
        zelfde = [m for m in passend if round(m.hz) == hz]
        if zelfde:
            return max(zelfde, key=lambda m: m.hz).id
    return max(passend, key=lambda m: m.hz).id


def schermstand(lijst: list[Beeldscherm]) -> str:
    """'uitbreiden', 'kopie' (hetzelfde beeld) of 'alleen:<naam>'."""
    aan = [s for s in lijst if s.aan]
    if len(aan) == 1 and len(lijst) > 1:
        return "alleen:" + aan[0].naam
    if any(s.kopie_van for s in aan):
        return "kopie"
    return "uitbreiden"


def schermnummers(lijst: list[Beeldscherm]) -> dict[str, int]:
    """Het nummer dat je ziet ('Scherm 1', 'Alleen 2'): vast per scherm, het ingebouwde eerst, dan op aansluiting.
    Niet op plek: anders werd de tv na 'Alleen 2' of na 'Links' ineens scherm 1, en wisselde 'Alleen 1' van scherm."""
    volgorde = sorted(lijst, key=lambda s: (s.soort != "ingebouwd", s.naam))
    return {s.naam: i + 1 for i, s in enumerate(volgorde)}


def _hoofd(lijst: list[Beeldscherm]) -> Beeldscherm | None:
    return next((s for s in lijst if s.hoofd and s.aan), next((s for s in lijst if s.aan), lijst[0] if lijst else None))


def _with_all_on(lijst: list[Beeldscherm]) -> list[Beeldscherm]:
    """Every screen, the main one first: also when that one is off now ('Only screen 2')."""
    return sorted(lijst, key=lambda s: _screen_order.with_all_on(s.number, s.aan))


def _order_steps(lijst: list[Beeldscherm], on: set[str], first: str = "") -> list[str]:
    """The screens in the order they have ('first' in front): the main screen stays the main screen."""
    names = [s.naam for s in _with_all_on(lijst)]
    return _screen_order.steps(sorted(names, key=lambda naam: naam != first), on)


def _aanzet_stand(s: Beeldscherm) -> str:
    """De stand voor een scherm dat aan gaat: die van nu als die bestaat, anders de aanbevolen, anders de grootste.
    (Of KWin bij een scherm dat uit staat nog een stand en maat geeft, weet niemand zeker: I5.)"""
    for sid in (s.stand_id, s.voorkeur_id):
        if s.stand(sid) is not None:
            return sid
    if s.standen:
        return max(s.standen, key=lambda m: (m.breed * m.hoog, m.hz)).id
    return ""


def _logische_maat(s: Beeldscherm, stand_id: str | None = None) -> tuple[int, int] | None:
    """Hoe groot het scherm is in logische punten. Een scherm dat uit staat: uit zijn stand berekend. None: onbekend."""
    if stand_id is None and s.aan and s.breed > 0 and s.hoog > 0:
        return s.logisch
    st = s.stand(stand_id if stand_id is not None else _aanzet_stand(s))
    if st is None:
        return None
    b, h = (st.hoog, st.breed) if s.draai in GEKANTELD else (st.breed, st.hoog)
    sc = s.schaal or 1.0
    return round(b / sc), round(h / sc)


def _overlappen(rechthoeken: list[tuple[int, int, int, int]]) -> bool:
    for i, (x1, y1, b1, h1) in enumerate(rechthoeken):
        for x2, y2, b2, h2 in rechthoeken[i + 1:]:
            if x1 < x2 + b2 and x2 < x1 + b1 and y1 < y2 + h2 and y2 < y1 + h1:
                return True
    return False


def stappen_uitbreiden(lijst: list[Beeldscherm]) -> list[str]:
    """Elk scherm aan, niets nadoen. Lagen ze over elkaar (of stond er een uit of deed er een na), dan naast elkaar:
    het hoofdscherm links, de rest rechts ervan."""
    stappen: list[str] = []
    maten: dict[str, tuple[int, int] | None] = {}
    opnieuw = False
    for s in lijst:
        stappen += [f"output.{s.naam}.enable", f"output.{s.naam}.mirror.none"]
        if not s.aan:
            opnieuw = True
            sid = _aanzet_stand(s)
            if sid:
                stappen.append(f"output.{s.naam}.mode.{sid}")
            maten[s.naam] = _logische_maat(s, sid) if sid else None
        else:
            maten[s.naam] = _logische_maat(s)
            opnieuw = opnieuw or bool(s.kopie_van)
    if not opnieuw:
        rechthoeken = [(s.x, s.y, *maten[s.naam]) for s in lijst if maten[s.naam]]
        opnieuw = _overlappen(rechthoeken)
    if opnieuw:
        hoofd = _with_all_on(lijst)[0]
        x = 0
        for s in [hoofd] + [s for s in lijst if s is not hoofd]:
            if maten.get(s.naam) is None:
                continue   # geen stand bekend: aanzetten zonder plek (klopt_na kijkt er dan ook niet naar)
            stappen.append(f"output.{s.naam}.position.{x},0")
            x += maten[s.naam][0]
    return stappen + _order_steps(lijst, {s.naam for s in lijst})


def stappen_kopie(lijst: list[Beeldscherm]) -> list[str]:
    """Overal hetzelfde beeld: elk scherm doet het hoofdscherm na."""
    hoofd = next(iter(_with_all_on(lijst)), None)
    stappen: list[str] = []
    for s in lijst:
        stappen.append(f"output.{s.naam}.enable")
        if not s.aan and _aanzet_stand(s):
            stappen.append(f"output.{s.naam}.mode.{_aanzet_stand(s)}")
        stappen.append(f"output.{s.naam}.mirror." + ("none" if s is hoofd else hoofd.naam))
    return stappen + _order_steps(lijst, {s.naam for s in lijst})


def stappen_alleen(lijst: list[Beeldscherm], naam: str) -> list[str]:
    """Alleen dit scherm aan (de rest uit). Het hoofdscherm van daarvoor is dat weer zodra het aan gaat."""
    s = next((x for x in lijst if x.naam == naam), None)
    if s is None:
        return []
    stappen = [f"output.{naam}.enable"]
    if not s.aan and _aanzet_stand(s):
        stappen.append(f"output.{naam}.mode.{_aanzet_stand(s)}")
    stappen += [f"output.{naam}.mirror.none", f"output.{naam}.position.0,0"]
    stappen += [f"output.{x.naam}.disable" for x in lijst if x.naam != naam]
    return stappen + _order_steps(lijst, {naam})


def stappen_hoofd(lijst: list[Beeldscherm], naam: str) -> list[str]:
    """Dit scherm wordt het hoofdscherm; de rest houdt zijn volgorde."""
    return _order_steps(lijst, {s.naam for s in lijst if s.aan}, first=naam)


def stappen_stand(naam: str, stand_id: str) -> list[str]:
    return [f"output.{naam}.mode.{stand_id}"] if stand_id else []


def stappen_draai(naam: str, code: int) -> list[str]:
    return [f"output.{naam}.rotation.{DRAAI_NAAM[code]}"] if code in DRAAI_NAAM else []


def stappen_schaal(naam: str, waarde: float) -> list[str]:
    return [f"output.{naam}.scale.{waarde:g}"]


def huidige_kant(lijst: list[Beeldscherm], naam: str) -> str | None:
    """Aan welke kant van het hoofdscherm staat dit scherm? None voor het hoofdscherm zelf."""
    hoofd = _hoofd(lijst)
    s = next((x for x in lijst if x.naam == naam), None)
    if s is None or hoofd is None or s is hoofd or not s.aan:
        return None
    hb, hh = hoofd.logisch
    sb, sh = s.logisch
    dx = (s.x + sb / 2) - (hoofd.x + hb / 2)
    dy = (s.y + sh / 2) - (hoofd.y + hh / 2)
    if abs(dx) >= abs(dy):
        return "rechts" if dx >= 0 else "links"
    return "onder" if dy >= 0 else "boven"


def _indeling(lijst: list[Beeldscherm], kanten: dict[str, str]) -> dict[str, tuple[int, int]]:
    """Plekken voor elk scherm dat aan staat (en niets nadoet): het hoofdscherm blijft, elk ander scherm komt aan zijn
    kant voorbij alles wat er al staat (dus nooit over elkaar, en zonder gat). Daarna begint alles bij 0,0."""
    hoofd = _hoofd(lijst)
    if hoofd is None:
        return {}
    hb, hh = hoofd.logisch
    plek: dict[str, tuple[int, int, int, int]] = {hoofd.naam: (hoofd.x, hoofd.y, hb, hh)}
    for s in lijst:
        if s is hoofd or not s.aan or s.kopie_van:
            continue
        b, h = s.logisch
        links = min(r[0] for r in plek.values())
        rechts = max(r[0] + r[2] for r in plek.values())
        boven = min(r[1] for r in plek.values())
        onder = max(r[1] + r[3] for r in plek.values())
        kant = kanten.get(s.naam) or "rechts"
        x, y = {"rechts": (rechts, hoofd.y), "links": (links - b, hoofd.y), "boven": (hoofd.x, boven - h),
                "onder": (hoofd.x, onder)}[kant]
        plek[s.naam] = (x, y, b, h)
    dx = -min(r[0] for r in plek.values())
    dy = -min(r[1] for r in plek.values())
    return {n: (r[0] + dx, r[1] + dy) for n, r in plek.items()}


def stappen_plek(lijst: list[Beeldscherm], naam: str, kant: str) -> list[str]:
    """Zet dit scherm links, rechts, boven of onder het hoofdscherm, zodat de muis de goede kant op gaat."""
    if kant not in ("links", "rechts", "boven", "onder") or huidige_kant(lijst, naam) is None:
        return []
    kanten = {s.naam: huidige_kant(lijst, s.naam) for s in lijst}
    kanten[naam] = kant
    # Het scherm dat verplaatst wordt als laatste, zodat het voorbij de andere komt.
    volgorde = [s for s in lijst if s.naam != naam] + [s for s in lijst if s.naam == naam]
    plek = _indeling(volgorde, kanten)
    return [f"output.{s.naam}.position.{plek[s.naam][0]},{plek[s.naam][1]}" for s in lijst if s.naam in plek]


def _na(lijst: list[Beeldscherm], stappen: list[str]) -> list[Beeldscherm]:
    """Hoe de schermen eruitzien na deze stappen (voor de plekken)."""
    nieuw = copy.deepcopy(lijst)
    per_naam = {s.naam: s for s in nieuw}
    for stap in stappen:
        naam, soort, waarde = _ontleed(stap)
        s = per_naam.get(naam)
        if s is None:
            continue
        if soort == "mode" and s.stand(waarde) is not None:
            st = s.stand(waarde)
            s.stand_id = waarde
            s.breed, s.hoog = (st.hoog, st.breed) if s.draai in GEKANTELD else (st.breed, st.hoog)
        elif soort == "rotation" and waarde in NAAM_DRAAI:
            nieuw_ = NAAM_DRAAI[waarde]
            if (s.draai in GEKANTELD) != (nieuw_ in GEKANTELD):
                s.breed, s.hoog = s.hoog, s.breed
            s.draai = nieuw_
        elif soort == "scale":
            s.schaal = float(waarde)
    return nieuw


def plekken_na(lijst: list[Beeldscherm], stappen: list[str]) -> list[str]:
    """Wordt een scherm groter of kleiner (resolutie, draaien, grootte) terwijl er meer schermen naast elkaar staan,
    dan schuiven de andere mee: anders ontstaat er een gat (de muis kan niet over) of liggen ze over elkaar (I4).
    Alleen de plekken die veranderen."""
    if not stappen or len([s for s in lijst if s.aan]) < 2 or schermstand(lijst) != "uitbreiden":
        return []
    if not any(_ontleed(s)[1] in ("mode", "rotation", "scale") for s in stappen):
        return []
    kanten = {s.naam: huidige_kant(lijst, s.naam) for s in lijst}
    na = _na(lijst, stappen)
    plek = _indeling(na, kanten)
    return [f"output.{s.naam}.position.{plek[s.naam][0]},{plek[s.naam][1]}" for s in na
            if s.naam in plek and plek[s.naam] != (s.x, s.y)]


def stappen_herstel(lijst: list[Beeldscherm]) -> list[str]:
    """Alles weer zoals het nu staat (voor 'Terugzetten' en het vangnet)."""
    stappen: list[str] = []
    id_naar_naam = {s.id: s.naam for s in lijst}
    for s in lijst:
        if not s.aan:
            continue
        stappen.append(f"output.{s.naam}.enable")
        st = s.stand()
        if st is not None:
            stappen.append(f"output.{s.naam}.mode.{st.breed}x{st.hoog}@{st.hz:g}")
        if s.draai in DRAAI_NAAM:
            stappen.append(f"output.{s.naam}.rotation.{DRAAI_NAAM[s.draai]}")
        stappen.append(f"output.{s.naam}.scale.{s.schaal:g}")
        stappen.append(f"output.{s.naam}.position.{s.x},{s.y}")
        stappen.append(f"output.{s.naam}.mirror.{id_naar_naam.get(s.kopie_van, 'none') if s.kopie_van else 'none'}")
    stappen += [f"output.{s.naam}.disable" for s in lijst if not s.aan]
    return stappen + _order_steps(lijst, {s.naam for s in lijst if s.aan})


# ---------------------------------------------------------------- vangnet ---
# Wordt het scherm zwart (de tv op de verkeerde ingang), dan zet BugOS het na 15 s vanzelf terug. En als Instellingen
# in die tijd vastloopt of dichtgaat, doet een timer van systemd het: die loopt los van Instellingen. The timer runs
# bugos-display-revert (bugos_display_revert), which also waits for a monitor that is away and works after a restart.

# s: ruim meer dan toepassen + twee keer kijken (3 x KSCREEN_TIJD) + de vraag (15 s). Was 60 bij de oude, kortere
# tijden; met 25 s per aanroep kon de timer anders afgaan terwijl het toepassen nog bezig was.
EERSTE_VANGNET = max(120, 3 * KSCREEN_TIJD + 30)
_teller = 0


def vangnet_aan(herstel: list[str], seconden: int = EERSTE_VANGNET) -> str | None:
    """Zet een timer die over 'seconden' alles terugzet. Geeft de naam van de timer, of None (dan beschermt alleen
    de vraag in Instellingen)."""
    global _teller
    import bugos_display_revert as _revert
    if not herstel or not all(_revert.valid(s) for s in herstel):
        return None
    if _c.VOORBEELD:
        return "voorbeeld"
    _teller += 1
    eenheid = f"bugos-scherm-terug-{os.getpid()}-{int(time.time())}-{_teller}"
    extra = []
    wayland = os.environ.get("WAYLAND_DISPLAY", "")
    if re.fullmatch(r"[A-Za-z0-9._/-]+", wayland):
        extra = [f"--setenv=WAYLAND_DISPLAY={wayland}"]
    _revert.save(eenheid, herstel)
    # AccuracySec: without it systemd takes up to a minute longer, and that is a minute with a black screen. PartOf: a
    # timer of this session does not go off in the next one; what is left then is what 'save' wrote.
    code, _u = _c.draai("systemd-run", "--user", "--quiet", f"--unit={eenheid}", f"--on-active={int(seconden)}",
                        "--timer-property=AccuracySec=1s", "--timer-property=PartOf=graphical-session.target",
                        "--property=PartOf=graphical-session.target", *extra, "--", _revert.PROGRAM, eenheid, *herstel,
                        timeout=10)
    if code != 0:
        _revert.forget(eenheid)
        return None
    return eenheid


def vangnet_uit(eenheid: str | None) -> bool:
    """Zet de timer uit (het nieuwe beeld blijft). True als er geen timer meer loopt."""
    if eenheid is None or eenheid == "voorbeeld":
        return True
    if not re.fullmatch(r"bugos-scherm-terug-[0-9-]+", eenheid):
        return False
    import bugos_display_revert as _revert
    vergeten = _revert.forget(eenheid)
    gestopt = _c.draai("systemctl", "--user", "stop", f"{eenheid}.timer", timeout=5)[0] == 0
    # It may be busy already, or wait for a monitor. Not in one call with the timer: the service is often gone together with
    # its timer, and then systemctl says that it went wrong.
    _c.draai("systemctl", "--user", "stop", f"{eenheid}.service", timeout=5)
    return gestopt and vergeten


def vangnet_opnieuw(eenheid: str | None, herstel: list[str], seconden: int) -> str | None:
    """De vraag 'Beeld houden?' gaat open: een nieuwe timer die pas ná de vraag afgaat (I3). Eerst de nieuwe, dan de
    oude uit: er is nooit een moment zonder vangnet. Lukt de nieuwe niet, dan blijft de oude."""
    nieuw = vangnet_aan(herstel, seconden)
    if nieuw is None:
        return eenheid
    vangnet_uit(eenheid)
    return nieuw


@dataclass
class Wijziging:
    gelukt: bool
    herstel: list[str] = field(default_factory=list)
    vangnet: str | None = None
    risico: bool = False
    terug: bool = True   # mislukt: staat alles weer zoals het was?


def scherm_wijzigen(stappen: list[str]) -> Wijziging:
    """Verander iets aan de schermen. Met risico (resolutie, draaien, aan/uit, hetzelfde beeld) eerst een vangnet."""
    risico = any(r in s for s in stappen for r in RISICO)
    oud = beeldschermen()
    if oud is None or not stappen:
        return Wijziging(False, [], None, risico)
    stappen = list(stappen) + plekken_na(oud, stappen)
    herstel = stappen_herstel(oud)
    if risico:
        import bugos_display_revert as _revert
        herstel += _revert.monitor_lines()
    vangnet = vangnet_aan(herstel) if risico else None
    if pas_toe(stappen):
        return Wijziging(True, herstel, vangnet, risico)
    # Half gelukt? Terugzetten. Alleen als dat lukte, de timer uit: anders is die de tweede kans (I2).
    terug = scherm_terug(herstel, vangnet)
    return Wijziging(False, herstel, None if terug else vangnet, risico, terug)


def scherm_terug(herstel: list[str], vangnet: str | None) -> bool:
    """'Terugzetten' (of de 15 s zijn om). Lukt het niet, dan blijft de timer als tweede kans. A monitor that is away by now
    gets a timer of its own, which starts at once and waits until it is connected again."""
    import bugos_display_revert as _revert
    revert = _revert.Revert(herstel)
    if not revert.once():
        return False
    if revert.finished:
        vangnet_uit(vangnet)
    else:
        vangnet_opnieuw(vangnet, revert.lines(), 1)
    return True


def nachtlicht() -> bool:
    if _c.VOORBEELD:
        return _c._VB["nachtlicht"]
    return _c.kde_lees("kwinrc", "NightColor", "Active", "false") == "true"


def zet_nachtlicht(aan: bool) -> bool:
    """Warmer licht 's avonds (zoals 'Nachtlampje' in Windows); KWin regelt de tijden zelf."""
    if _c.VOORBEELD:
        _c._VB["nachtlicht"] = aan
        return True
    # Via kde_schrijf, die het tegen KWin zegt: anders ziet KWin het pas na opnieuw inloggen.
    saved = _c.kde_schrijf("kwinrc", "NightColor", "Active", "true" if aan else "false")
    _c.draai("gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/KWin", "--method",
          "org.kde.KWin.reconfigure", timeout=5)
    return saved


# ================================================================= energie ===

# The power mode: the same backend as the quick menu (bugos_power; tuned-ppd on D-Bus, powerprofilesctl if present).
PROFIELEN = _power.POWER_MODES
STROOM = _power.POWER_PROFILES
lees_busctl_tekst = _power.parse_busctl_string


def _power_runner(*cmd: str, timeout: int = 10) -> tuple[int, str, str]:
    """bugos_power's commands through draai (tests replace bugos_config.draai)."""
    code, out = _c.draai(*cmd, timeout=timeout)
    return code, out, ""


def energieprofiel() -> str | None:
    if _c.VOORBEELD:
        return _c._VB["profiel"]
    return _power.power_mode(_power_runner)


def zet_energieprofiel(profiel: str) -> bool:
    if _c.VOORBEELD:
        _c._VB["profiel"] = profiel
        return True
    ok, detail = _power.set_power_mode(profiel, _power_runner)
    if not ok:
        _power.log(f"power mode: {detail}", warning=True)
    return ok


def keep_awake() -> bool | None:
    """Is Keep awake on? None on a PC without the programs for it."""
    if _c.VOORBEELD:
        return _c._VB.get("keep_awake", False)
    return _power.keeps_awake(_power_runner) if _power.can_keep_awake() else None


def set_keep_awake(on: bool) -> bool:
    if _c.VOORBEELD:
        _c._VB["keep_awake"] = on
        return True
    ok, detail = _power.set_keep_awake(on, _power_runner)
    if not ok:
        _power.log(f"keep awake: {detail}", warning=True)
    return ok


@dataclass
class Batterij:
    procent: int
    laadt: bool
    vol: bool
    aan_lader: bool = False   # aan de lader, maar laadt niet (bijv. een laadgrens van 80%) (U155)


def batterij() -> Batterij | None:
    """De batterij van deze computer. Een laptop met twee batterijen (veel ThinkPads) telt ze samen: anders zei BugOS
    'aan de lader, laadt niet' terwijl hij op de andere batterij liep (U399)."""
    if _c.VOORBEELD:
        return Batterij(76, False, False)
    basis = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "power_supply"
    gevonden = []
    # Een batterij herken je aan type=Battery (niet alleen 'BAT0': sommige laptops noemen hem anders), maar niet
    # die van een muis of toetsenbord (scope=Device) (U155).
    for pad in sorted(basis.glob("*")):
        try:
            soort = (pad / "type").read_text().strip() if (pad / "type").exists() else \
                ("Battery" if pad.name.startswith("BAT") else "")
            if soort != "Battery":
                continue
            if (pad / "scope").exists() and (pad / "scope").read_text().strip() == "Device":
                continue
            procent = int((pad / "capacity").read_text().strip())
            staat = (pad / "status").read_text().strip()
        except (OSError, ValueError):
            continue
        nu = vol = None
        for a, b_ in (("energy_now", "energy_full"), ("charge_now", "charge_full")):
            try:
                nu, vol = int((pad / a).read_text()), int((pad / b_).read_text())
                break
            except (OSError, ValueError):
                continue
        gevonden.append((procent, staat, nu, vol))
    if not gevonden:
        return None
    staten = [g[1] for g in gevonden]
    if len(gevonden) > 1 and all(g[2] is not None and g[3] for g in gevonden):
        procent = round(100 * sum(g[2] for g in gevonden) / sum(g[3] for g in gevonden))
    else:
        procent = round(sum(g[0] for g in gevonden) / len(gevonden))
    laadt, vol = "Charging" in staten, all(st == "Full" for st in staten)
    # 'Discharging' with the charger in is a charger that is too weak; 'Unknown' is what some laptops say at a charge
    # limit. Then only a charger that says so counts, as for the times (_profiel).
    aan_lader = _aan_stroom() if {"Discharging", "Unknown"} & set(staten) else _aan_stroom_kaal()
    # A battery can hold a little more than its own 'full', and the kernel then gives more than 100.
    return Batterij(min(procent, 100), laadt, vol, aan_lader and not laadt and not vol)


UPOWER = ("org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device")
_c._VB.setdefault("accu_tijd", (12000, 0))


def lees_busctl_getallen(uit: str) -> list[int]:
    """'x 12000\\nx 0' (busctl get-property met twee eigenschappen) wordt [12000, 0]."""
    getallen = []
    for regel in (uit or "").splitlines():
        delen = regel.split()
        if len(delen) == 2 and delen[0] == "x" and delen[1].lstrip("-").isdigit():
            getallen.append(int(delen[1]))
    return getallen


def batterij_tijd() -> tuple[int, int]:
    """(seconden tot leeg, seconden tot vol) volgens UPower; (0, 0) als het niet bekend is."""
    if _c.VOORBEELD:
        return tuple(_c._VB["accu_tijd"])
    code, uit = _c.draai("busctl", "--system", "get-property", *UPOWER, "TimeToEmpty", "TimeToFull", timeout=5)
    getallen = lees_busctl_getallen(uit) if code == 0 else []
    if len(getallen) != 2:
        return 0, 0
    return max(getallen[0], 0), max(getallen[1], 0)


def duur_tekst(seconden: int) -> str:
    """'3 u 20 min', '45 min', '2 u': op 5 minuten afgerond (eerst alles samen, dus nooit '60 min': review I8)."""
    return minutes_text(max(1, round(seconden / 300)) * 5)


def minutes_text(minutes: int) -> str:
    """'45 min', '2 h', '1 h 30 min'."""
    uren, minuten = divmod(minutes, 60)
    if not uren:
        return t("{m} min", "{m} min").format(m=minuten)
    if not minuten:
        return t("{u} u", "{u} h").format(u=uren)
    return t("{u} u {m} min", "{u} h {m} min").format(u=uren, m=minuten)


# =============================================================== uiterlijk ===

def donker() -> bool:
    if _c.VOORBEELD:
        return _c._VB["donker"]
    schema = _c.kde_lees("kdeglobals", "General", "ColorScheme", "BugOSLight")
    if schema in ("BugOSDark", "BugOSBlack", "BugOSLight", ""):
        return schema in ("BugOSDark", "BugOSBlack")
    if schema.startswith("BugOSContrast"):   # a contrast theme: Desert is the light one
        return schema != "BugOSContrastDesert"
    # Een ander kleurenschema (Breeze Dark in de KDE-instellingen): donker als de vensters donker zijn (U325).
    try:
        r, g, b = (int(x) for x in _c.kde_lees("kdeglobals", "Colors:Window", "BackgroundNormal", "").split(",")[:3])
    except ValueError:
        return False
    return r * 299 + g * 587 + b * 114 < 128000


def zet_donker(aan: bool) -> bool:
    if _c.VOORBEELD:
        _c._VB["donker"] = aan
        return True
    # Eén plek voor licht/donker: kleuren, KDE-programma's (Kvantum) en de Plasma-stijl. Zeg of het lukte (U336).
    return _c.draai("bugos-theme", "donker" if aan else "licht", timeout=30)[0] == 0


def _zwart_bestand() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "zwart"


def zwart() -> bool:
    """True black (OLED) chosen: dark then uses pure black behind everything (bugos-theme, BugOSBlack)."""
    if _c.VOORBEELD:
        return _c._VB["zwart"]
    return _zwart_bestand().exists()


def zet_zwart(aan: bool) -> bool:
    if _c.VOORBEELD:
        _c._VB["zwart"] = aan
        return True
    # bugos-theme remembers it and, when dark is on, switches every part over right away.
    return _c.draai("bugos-theme", "zwart", "aan" if aan else "uit", timeout=30)[0] == 0


# Contrast themes (Settings > Easier to see > Contrast themes). bugos-theme writes the chosen one to
# ~/.config/bugos/contrast and applies its colour scheme (BugOSContrast*); 'none' goes back to light or dark.
CONTRAST_KEYS = ("aquatic", "desert", "dusk", "night-sky")


def _contrast_bestand() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "contrast"


def contrast() -> str:
    """The contrast theme in use ('aquatic', 'desert', 'dusk', 'night-sky'), or '' for none."""
    if _c.VOORBEELD:
        return _c._VB.get("contrast", "")
    try:
        naam = _contrast_bestand().read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return naam if naam in CONTRAST_KEYS else ""


def zet_contrast(naam: str) -> bool:
    """Turn a contrast theme on ('' or 'none': off, back to light or dark). True when it worked."""
    naam = naam or "none"
    if naam != "none" and naam not in CONTRAST_KEYS:
        return False
    if _c.VOORBEELD:
        _c._VB["contrast"] = "" if naam == "none" else naam
        return True
    return _c.draai("bugos-theme", "contrast", naam, timeout=30)[0] == 0


def bugos_achtergronden() -> list[tuple[str, str]]:
    """[(naam, pad)] van de achtergronden van BugOS zelf."""
    basis = Path(os.environ.get("BUGOS_ACHTERGRONDEN", "/usr/share/wallpapers/bugos/contents"))
    lijst = []
    # Eerst die van het begin: het hele pakket, dat zelf meewisselt met licht en donker (U131).
    if (basis / "images").is_dir() and (basis / "images_dark").is_dir():
        lijst.append((t("Stip (licht en donker)", "Dot (light and dark)"), str(basis.parent)))
    for naam, map_ in ((t("Stip (licht)", "Dot (light)"), "images"), (t("Stip (donker)", "Dot (dark)"), "images_dark")):
        beelden = sorted((basis / map_).glob("*.jpg"))
        if beelden:
            lijst.append((naam, str(beelden[0])))
    return lijst


def eigen_achtergrond_map() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "wallpapers" / "bugos-eigen"


def bewaar_schil_achtergrond(pad: str) -> bool:
    """Bewaar de gekozen achtergrond voor de eigen BugOS-schil: ~/.config/bugos/achtergrond (één regel, het pad).
    Veilig: eerst een tijdelijk bestand, dan in één keer op zijn plek."""
    try:
        map_ = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "bugos"
        map_.mkdir(parents=True, exist_ok=True)
        tijdelijk = map_ / ".achtergrond.nieuw"
        tijdelijk.write_text(pad + "\n", encoding="utf-8")
        os.replace(tijdelijk, map_ / "achtergrond")
        return True
    except OSError:
        return False


# De taakbalk van de eigen BugOS-schil (Shell.qml leest ~/.config/bugos/taakbalkstijl en ziet het meteen veranderen).
TAAKBALK_GROOTTES = ("klein", "normaal", "groot")
TAAKBALK_UITLIJNINGEN = ("links", "midden")
# Every choice of the bugos-shell taskbar (Settings > Appearance > Taskbar); the first value is the default. Shell.qml
# checks the same values. The owner's decision (December 2026): a fixed bar at the edge by default, floating and the
# dock are options, and so is hiding it until the mouse reaches the edge. No left-hand vertical bar in bugos-shell.
TAAKBALK_KEUZES: dict[str, tuple[str, ...]] = {
    "stijl": ("vast", "zwevend", "dock"),
    "plek": ("bottom", "top"),
    "grootte": ("normaal", "klein", "groot"),
    "uitlijning": ("midden", "links"),
    "verbergen": ("none", "dodgewindows", "autohide"),
    "namen": ("icoon", "met"),
    "zoeken": ("uit", "vak", "knop"),
    "achtergrond": ("translucent", "opaque"),
    "klok": ("tijd-datum", "tijd", "seconden"),
    "groeperen": ("samen", "los"),
    "schermen": ("elk", "hoofd"),
    "tray": ("corner", "with-apps"),   # dock only: the quick menu and clock in the corner, or next to the apps
}


def _taakbalkstijl_pad() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "taakbalkstijl"


def taakbalkstijl() -> dict[str, str]:
    """Every taskbar choice of bugos-shell ({'stijl': 'vast', 'grootte': 'normaal', ...}); a missing or unknown value
    is the default (the first of TAAKBALK_KEUZES)."""
    try:
        import json
        gegevens = json.loads(_taakbalkstijl_pad().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        gegevens = {}
    if not isinstance(gegevens, dict):
        gegevens = {}
    return {sleutel: gegevens.get(sleutel) if gegevens.get(sleutel) in waarden else waarden[0]
            for sleutel, waarden in TAAKBALK_KEUZES.items()}


def zet_taakbalkstijl(**wat: str) -> bool:
    """Change one or more choices (stijl=..., grootte=..., ...). An unknown key or value changes nothing and returns
    False. Safe: a temporary file first."""
    import json
    stijl = taakbalkstijl()
    for sleutel, waarde in wat.items():
        geldig = TAAKBALK_KEUZES.get(sleutel, ())
        if waarde not in geldig:
            return False
        stijl[sleutel] = waarde
    try:
        pad = _taakbalkstijl_pad()
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_name(".taakbalkstijl.nieuw")
        tijdelijk.write_text(json.dumps(stijl) + "\n", encoding="utf-8")
        os.replace(tijdelijk, pad)
        return True
    except OSError:
        return False


# What the start menu of bugos-shell shows below Pinned, and how All apps looks. Shell.qml reads
# ~/.config/bugos/start-menu and sees a change at once, like the taskbar style above. The first value is the default.
# Below Pinned: Recently used by default (the apps you used last, up to 15); a saved "all" or "none" stays.
START_MENU_CHOICES = {"below_pinned": ("recent", "all", "none"), "all_apps_view": ("list", "grid")}


def _start_menu_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "start-menu"


def start_menu_style() -> dict[str, str]:
    """{'below_pinned': recent|all|none, 'all_apps_view': list|grid}; what is missing or wrong: the default."""
    try:
        data = json.loads(_start_menu_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {key: data.get(key) if data.get(key) in values else values[0] for key, values in START_MENU_CHOICES.items()}


def set_start_menu_style(**changes: str) -> bool:
    """Change one or both (below_pinned=..., all_apps_view=...). Safe: a temporary file first, then one rename.
    Choosing something else than 'recent' also makes the shell forget the recently used apps (Shell.qml)."""
    style = start_menu_style()
    for key, value in changes.items():
        if value not in START_MENU_CHOICES.get(key, ()):
            return False
        style[key] = value
    try:
        path = _start_menu_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(".start-menu.new")
        temporary.write_text(json.dumps(style) + "\n", encoding="utf-8")
        os.replace(temporary, path)
        return True
    except OSError:
        return False


def background_in_use() -> str:
    """The background of the desktop now: a picture, or BugOS's own package (as bugos_achtergronden() has it)."""
    own = str(Path(os.environ.get("BUGOS_ACHTERGRONDEN", "/usr/share/wallpapers/bugos/contents")).parent)
    if _c.VOORBEELD:
        return _c._VB.get("achtergrond", own)
    if os.environ.get("BUGOS_SCHIL") == "1":
        try:
            config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
            path = (config / "bugos" / "achtergrond").read_text(encoding="utf-8").split("\n", 1)[0].strip()
        except (OSError, ValueError):
            path = ""
    else:   # the classic desktop: KDE's own window can change it too
        from urllib.parse import unquote

        from bugos_overstap_logboek import lees_achtergrond
        path = unquote(lees_achtergrond().removeprefix("file://"))
    return path.rstrip("/") if path and os.path.exists(path) else own


def _desktop_can_show(pad: str) -> bool:
    """Read the picture small, as the desktop does it. A web page with the name of a photo and a download that broke off give
    an empty desktop (B283). So does one of more than 256 MB in memory, Qt's limit there (Photos reads more); a JPEG is
    made smaller while it is read. The desktop also stops after 10 seconds of work, at 1 GB of memory, 500 megapixels and
    256 MB on the disk (B638); less here, for when the computer is busy then."""
    import bugos_pictures
    found = bugos_pictures.look(pad, 256, 256, drawings=False, limit=5, memory=900)
    return (not found.image.isNull() and (found.kind in ("jpeg", "jpg") or found.megabytes <= bugos_pictures.MOST)
            and found.width * found.height <= 500e6 and os.path.getsize(pad) <= 256 * 2**20)


def zet_achtergrond(pad: str) -> bool:
    if _c.VOORBEELD:
        _c._VB["achtergrond"] = pad
        return True
    # Een eigen foto eerst kopiëren: van een USB-stick of uit Downloads verdween hij anders zodra de stick eruit
    # ging of je de foto weggooide (U335). BugOS' eigen achtergronden staan in /usr en blijven.
    if not pad.startswith("/usr/"):
        drawing = None
        if pad.lower().endswith((".svg", ".svgz")):   # drawn once: the desktop gets its pixels, as many as the largest screens have (B637)
            import bugos_pictures
            drawing = bugos_pictures.read(pad, 3840, 3840, bugos_pictures.ICON)
            if drawing.isNull():
                return False
        elif not _desktop_can_show(pad):
            return False
        try:
            eigen = eigen_achtergrond_map()
            eigen.mkdir(parents=True, exist_ok=True)
            if drawing is not None or Path(pad).resolve().parent != eigen.resolve():
                # Elke keer een nieuwe naam: anders ziet Plasma bij een andere foto met dezelfde naam (IMG_0001.jpg)
                # geen verandering en blijft de oude staan (U343).
                import time
                bron = Path(pad)
                doel = eigen / fit_name(bron.stem, ".png" if drawing else bron.suffix, f"-{int(time.time())}")
                if drawing is None:
                    shutil.copy2(bron, doel)
                elif not drawing.save(str(doel)) or not _desktop_can_show(str(doel)):   # (Qt does not see that a disk is full)
                    doel.unlink(missing_ok=True)
                    return False
                pad = str(doel)
        except OSError:
            if drawing is not None:
                return False
            pass   # kopiëren lukt niet (vol?): dan het origineel gebruiken
    # De eigen BugOS-schil (bugos-shell, docs/STANDALONE.md) leest de achtergrond uit ~/.config/bugos/achtergrond.
    # Altijd bewaren, ook in de gewone sessie: dan klopt hij ook in de proefsessie met de nieuwe schil.
    bewaard = bewaar_schil_achtergrond(pad)
    if os.environ.get("BUGOS_SCHIL") == "1":
        gelukt = bewaard   # geen Plasma in deze sessie: de schil ziet het bestand veranderen
    else:
        gelukt = _c.draai("plasma-apply-wallpaperimage", pad, timeout=15)[0] == 0
    if gelukt:
        # Pas na het instellen de oude eigen foto's weg (lukte het niet, dan blijft de vorige gewoon staan) (U343).
        try:
            for oud in eigen_achtergrond_map().iterdir():
                if oud.is_file() and oud.resolve() != Path(pad).resolve():   # ook via /home -> /var/home (U356)
                    oud.unlink(missing_ok=True)
        except OSError:
            pass
    return gelukt


# ======================================================= scherm uit, slapen ===

PROFIELGROEPEN = ("AC", "Battery", "LowBattery")
KNOP_VRAGEN, KNOP_SLAPEN, KNOP_UIT, KNOP_NIETS, KNOP_SCHERM_UIT = 16, 1, 8, 0, 64


def energie_herlees() -> None:
    _c.draai("gdbus", "call", "--session", "--dest", "org.kde.Solid.PowerManagement", "--object-path",
          "/org/kde/Solid/PowerManagement", "--method", "org.kde.Solid.PowerManagement.refreshStatus", timeout=5)


# KDE's eigen tijden als je niets koos: op de accu korter dan aan het stopcontact.
_KDE_STANDAARD = {("AC", "TurnOffDisplayIdleTimeoutSec"): 600, ("AC", "AutoSuspendIdleTimeoutSec"): 900,
                  ("Battery", "TurnOffDisplayIdleTimeoutSec"): 300, ("Battery", "AutoSuspendIdleTimeoutSec"): 600}


def tijden_profiel() -> str:
    """Welke tijden de pagina nu toont en verandert: 'AC' of 'Battery' (U462)."""
    return _profiel()


def _profiel() -> str:
    """Welke tijden gelden nu: een laptop die op de accu loopt, gebruikt die van 'Battery' (U235)."""
    accu = batterij()
    if accu is None or accu.laadt or accu.vol or accu.aan_lader or _aan_stroom():
        return "AC"
    return "Battery"


def _laders() -> list[bool]:
    """Elke lader die de computer kent (stekker 'Mains', of USB-C 'USB'), met: zit hij erin? (U405)"""
    basis = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "power_supply"
    uit: list[bool] = []
    for pad in basis.glob("*"):
        try:
            if (pad / "type").read_text().strip() not in ("Mains", "USB"):
                continue
            if (pad / "scope").exists() and (pad / "scope").read_text().strip() == "Device":
                continue
            uit.append((pad / "online").read_text().strip() == "1")
        except OSError:
            continue
    return uit


def _aan_stroom_kaal() -> bool:
    """Zit de lader erin? Zonder melding van een lader (sommige laptops): ja, zoals vroeger."""
    laders = _laders()
    return not laders or any(laders)


def _aan_stroom() -> bool:
    """Zit de lader erin? Sommige laptops met een laadgrens zeggen bij de accu 'Unknown' (U243)."""
    return any(_laders())


def _energie_getal(groep: str, sleutel: str, standaard: int) -> int:
    profiel = _profiel()
    standaard = _KDE_STANDAARD.get((profiel, sleutel), standaard)
    try:
        return int(_c.kde_lees_groepen("powerdevilrc", [profiel, groep], sleutel, str(standaard)))
    except ValueError:
        return standaard


def _zet_energie(groep: str, sleutel: str, waarde: int, alle: bool = False) -> bool:
    """Alleen voor de stand die nu geldt (aan de lader of op de accu), zoals de pagina hem toont. Eerst schreven we alle
    drie, en dan waren KDE's kortere accutijden voor altijd weg, en sliep een bijna lege laptop niet meer (U454).
    Is de keuze KDE's eigen tijd, dan de sleutel weghalen: dan geldt KDE's standaard weer.
    alle: voor de deksel en de aan/uit-knop, die geen 'tijden van nu' zijn: overal hetzelfde (U461)."""
    return all([_c.kde_schrijf("powerdevilrc", [profiel, groep], sleutel,
                               None if _KDE_STANDAARD.get((profiel, sleutel)) == waarde else str(waarde))
                for profiel in (PROFIELGROEPEN if alle else (_profiel(),))])


def scherm_uit_na() -> int:
    if _c.VOORBEELD:
        return _c._VB["scherm_uit"]
    # Staat 'scherm uitzetten' helemaal uit, dan is het 'nooit' (welke tijd er ook staat).
    if _c.kde_lees_groepen("powerdevilrc", [_profiel(), "Display"], "TurnOffDisplayWhenIdle", "true") == "false":
        return 0
    seconden = _energie_getal("Display", "TurnOffDisplayIdleTimeoutSec", 600)
    if seconden <= 0:
        # Zo schreef een oudere BugOS 'nooit' weg, maar KDE zet het scherm dan toch na 30 s uit.
        # Je koos 'nooit': dat zetten we nu goed, zodat het ook echt nooit is.
        zet_scherm_uit_na(0)
        return 0
    return seconden


def zet_scherm_uit_na(seconden: int) -> bool:
    if _c.VOORBEELD:
        _c._VB["scherm_uit"] = seconden
        return True
    # Een tijd van 0 is voor KDE niet 'nooit': dan zet hij het scherm toch uit (na 30 s) en dimt hij meteen.
    # Daarom voor 'nooit' het uitzetten en dimmen zelf uitzetten, en anders weer aan.
    aan = "true" if seconden else "false"
    profiel = _profiel()   # alleen de stand die nu geldt (U454)
    saved = [_c.kde_schrijf("powerdevilrc", [profiel, "Display"], key, aan)
             for key in ("TurnOffDisplayWhenIdle", "DimDisplayWhenIdle")]
    if seconden:
        saved.append(_zet_energie("Display", "TurnOffDisplayIdleTimeoutSec", seconden))
        saved.append(_zet_energie("Display", "DimDisplayIdleTimeoutSec", max(60, seconden - 60)))
    energie_herlees()
    return all(saved)


def _system_says(*question: str) -> str:
    """The one text in what a service on the system bus answers; '' when it does not."""
    code, out = _c.draai("busctl", "--system", "--timeout=5", *question, timeout=8)
    return lees_busctl_tekst(out) if code == 0 else ""


def can_sleep() -> bool:
    """Can this PC sleep at all? logind says 'na' when it cannot and 'no' when it may not. A program that holds sleep back for
    now, or no answer, does not count."""
    if _c.VOORBEELD:
        return _c._VB.get("can_sleep", True)
    return _system_says("call", "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
                        "CanSuspend") not in ("na", "no")


def _sleep_action(key: str, cannot_sleep: int) -> int:
    """AutoSuspendAction or LidAction. Nothing chosen: what KDE does by itself (PowerDevil's ProfileDefaults), which is sleep, but
    nothing in a virtual machine and 'cannot_sleep' on a PC that cannot sleep (B482)."""
    action = _energie_getal("SuspendAndShutdown", key, -1)
    if action != -1:
        return action
    if _system_says("get-property", "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
                    "Virtualization"):
        return KNOP_NIETS
    return KNOP_SLAPEN if can_sleep() else cannot_sleep


def slaap_na() -> int:
    if _c.VOORBEELD:
        return _c._VB["slaap"]
    if _sleep_action("AutoSuspendAction", KNOP_NIETS) == KNOP_NIETS:
        return 0
    return _energie_getal("SuspendAndShutdown", "AutoSuspendIdleTimeoutSec", 900)


def zet_slaap_na(seconden: int) -> bool:
    if _c.VOORBEELD:
        _c._VB["slaap"] = seconden
        return True
    saved = _zet_energie("SuspendAndShutdown", "AutoSuspendAction", KNOP_SLAPEN if seconden else KNOP_NIETS)
    if seconden:
        saved = _zet_energie("SuspendAndShutdown", "AutoSuspendIdleTimeoutSec", seconden) and saved
    energie_herlees()
    return saved


def aanuit_knop() -> int:
    if _c.VOORBEELD:
        return _c._VB["aanuit"]
    return _energie_getal("SuspendAndShutdown", "PowerButtonAction", KNOP_VRAGEN)


def zet_aanuit_knop(waarde: int) -> bool:
    if _c.VOORBEELD:
        _c._VB["aanuit"] = waarde
        return True
    saved = _zet_energie("SuspendAndShutdown", "PowerButtonAction", waarde, alle=True)
    energie_herlees()
    return saved


def deksel() -> int:
    """Wat gebeurt er als je de laptop dichtklapt."""
    if _c.VOORBEELD:
        return _c._VB["deksel"]
    return _sleep_action("LidAction", KNOP_SCHERM_UIT)


def zet_deksel(waarde: int) -> bool:
    if _c.VOORBEELD:
        _c._VB["deksel"] = waarde
        return True
    saved = _zet_energie("SuspendAndShutdown", "LidAction", waarde, alle=True)
    energie_herlees()
    return saved
