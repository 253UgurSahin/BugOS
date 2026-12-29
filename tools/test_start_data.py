#!/usr/bin/env python3
"""Test van bugos-start-data (de gegevens achter het startmenu en snelmenu), zonder Qt.

Nep-programma's (nmcli, wpctl, kreadconfig6, ...) staan vooraan op PATH en schrijven op wat ze
aangeroepen werden, zodat we kunnen controleren wat het script doet.

Gebruik:  python3 tools/test_start_data.py
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "system_files" / "usr" / "bin" / "bugos-start-data"
TMP = Path(tempfile.mkdtemp(prefix="bugos-start-data-test-"))
NEP = TMP / "nep"
LOG = TMP / "aanroepen.log"
NEP.mkdir()
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def nep(naam: str, uitvoer: str = "") -> None:
    """Een nep-programma dat zijn naam en argumenten in het logboek zet en vaste uitvoer geeft."""
    pad = NEP / naam
    pad.write_text("#!/usr/bin/bash\n"
                   f"printf '%s\\n' \"{naam} $*\" >> '{LOG}'\n"
                   f"cat <<'UIT'\n{uitvoer}\nUIT\n")
    pad.chmod(0o755)


def bluez(*powered: bool, first: int = 1, meanwhile: str = "") -> None:
    """A busctl that answers for BlueZ: its adapters hci0, hci1, ... (on or off), the newest first, as BlueZ does.
    They are there from the first-th question on. meanwhile: what happens during every question (bash)."""
    adapters = {f"/org/bluez/hci{i}": {"org.bluez.Adapter1": {"Powered": {"type": "b", "data": on}}}
                for i, on in reversed(list(enumerate(powered)))}
    (NEP / "busctl").write_text(
        f"#!/usr/bin/bash\nprintf '%s\\n' \"busctl $*\" >> '{LOG}'\n"
        f'case "$*" in *org.bluez*GetManagedObjects*) ;; *org.bluez*) exit 0 ;; *) exit 1 ;; esac\n{meanwhile}\n'
        f"if [ \"$(grep -c GetManagedObjects '{LOG}')\" -lt {first} ]; then echo '{{\"data\":[{{}}]}}'; exit 0; fi\n"
        f"cat <<'UIT'\n{json.dumps({'type': 'a{oa{sa{sv}}}', 'data': [adapters]})}\nUIT\n")
    (NEP / "busctl").chmod(0o755)


def bluez_power() -> list[str]:
    """What BlueZ was told since the log was emptied: "hci0 true"."""
    return [f"{r.split('/org/bluez/')[1].split()[0]} {r.split()[-1]}" for r in logboek().splitlines()
            if r.startswith("busctl --system set-property org.bluez ")]


def schoon_pad() -> str:
    """PATH zonder de echte BugOS-programma's (bugos-*): op BugOS zelf staan die in /usr/bin, en dan zou de
    test die vinden in plaats van zijn eigen nep-versies. Per map een schaduwmap met al het andere."""
    mappen = []
    for i, m in enumerate(p for p in os.environ.get("PATH", "").split(os.pathsep) if p):
        bron = Path(m)
        try:
            namen = [x.name for x in bron.iterdir()]
        except OSError:
            continue
        if not any(n.startswith("bugos-") for n in namen):
            mappen.append(m)
            continue
        schaduw = TMP / f"pad-{i}"
        schaduw.mkdir(exist_ok=True)
        for n in namen:
            if not n.startswith("bugos-") and not (schaduw / n).exists():
                (schaduw / n).symlink_to(bron / n)
        mappen.append(str(schaduw))
    return os.pathsep.join(mappen)


PAD = schoon_pad()


def draai(*args: str, env_extra: dict | None = None) -> str:
    env = dict(os.environ, PATH=f"{NEP}:{PAD}", HOME=str(TMP / "thuis"), LC_ALL="nl_NL.UTF-8",
               XDG_DATA_HOME=str(TMP / "data"), XDG_DATA_DIRS=str(TMP / "sys-share"),
               BUGOS_SYS=str(TMP / "sys"), XDG_CURRENT_DESKTOP="KDE",
               # No systemd user manager unless a check gives one (env_extra): the CI runner has a real one, and
               # then apps would start through systemd-run and 'keep awake' would be offered.
               XDG_RUNTIME_DIR=str(TMP / "run-none"),
               # The CI runner sets XDG_CONFIG_HOME and XDG_CACHE_HOME to the runner's own home: use the test's.
               XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"), XDG_CACHE_HOME=str(TMP / "thuis" / ".cache"),
               XDG_STATE_HOME=str(TMP / "thuis" / ".local" / "state"))
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=30, env=env,
                       check=False)
    return r.stdout


def logboek() -> str:
    try:
        return LOG.read_text()
    except OSError:
        return ""


# Een paar .desktop-bestanden
apps = TMP / "sys-share" / "applications"
apps.mkdir(parents=True)
(apps / "steam.desktop").write_text("[Desktop Entry]\nType=Application\nName=Steam\nCategories=Game;\nIcon=steam\n")
(apps / "firefox.desktop").write_text("[Desktop Entry]\nType=Application\nName=Firefox\nName[nl]=Firefox\n"
                                      "GenericName[nl]=Webbrowser\nCategories=Network;\nIcon=firefox\n")
(apps / "bugos-files.desktop").write_text("[Desktop Entry]\nType=Application\nName=Files\nName[nl]=Bestanden\n"
                                              "Categories=System;\nIcon=folder\n")
(apps / "tr.desktop").write_text("[Desktop Entry]\nType=Application\nName=Sistem İzleyicisi\nCategories=System;\n")
(apps / "geheim.desktop").write_text("[Desktop Entry]\nType=Application\nName=Geheim\nNoDisplay=true\n")
# Een programma met een eigen BugOS-naam, en een waarvan de uitleg de naam herhaalt.
(apps / "org.kde.spectacle.desktop").write_text("[Desktop Entry]\nType=Application\nName=Spectacle\n"
                                                 "GenericName=Screenshot Capture Utility\nCategories=Utility;\n")
(apps / "org.kde.ark.desktop").write_text("[Desktop Entry]\nType=Application\nName=Ark\n"
                                           "GenericName=Archiving Tool\nCategories=Utility;\nIcon=ark\n")
(apps / "org.kde.okular.desktop").write_text("[Desktop Entry]\nType=Application\nName=Okular\n"
                                              "GenericName=Document Viewer\nCategories=Office;\nIcon=okular\n")
(apps / "dubbel.desktop").write_text("[Desktop Entry]\nType=Application\nName=Terminal\nGenericName=Terminal\n"
                                     "Categories=System;\n")
(TMP / "thuis").mkdir()
(TMP / "data").mkdir()

# 1. de gegevens voor het startmenu
data = json.loads(draai())
soorten = {a["soort"] for a in data["apps"]}
klopt(soorten == {"app", "instelling"}, "gegevens: elke app heeft een soort (app of instelling)")
wifi = next((a for a in data["apps"] if a["pad"] == "instelling:wifi"), None)
klopt(wifi is not None and wifi["naam"] == "Wifi en internet" and wifi["uitleg"] == "Instellingen"
      and "wlan" in wifi["zoek"], "gegevens: de pagina 'Wifi en internet' is te vinden met 'wlan'")
_mist = [w for w in ["night light", "night", "sleep", "screen reader", "sticky keys", "do not disturb", "version", "mute", "font", "scale", "game mode", "left-handed", "lid", "screen off", "about", "magnifier", "lock screen"]
         if not any(all(d in a["zoek"] for d in w.split()) for a in data["apps"] if a["soort"] == "instelling")]
_mist2 = [w for w in ("opslag", "fps", "dubbelklik", "lettergrootte", "taakbalk") if not any(w in a["zoek"] for a in data["apps"] if a["soort"] == "instelling")]
klopt(not _mist2, f"U358: het startmenu vindt ook 'opslag', 'fps', 'dubbelklik', 'lettergrootte' en 'taakbalk' (niet: {_mist2})")
# 2026-12: what Start shows below Pinned is set on Settings > Start menu: searching for it finds that page.
_start_keus = [w for w in ("recently used", "onlangs gebruikt", "grid", "raster")
               if not any(all(d in a["zoek"] for d in w.split()) for a in data["apps"] if a["pad"] == "instelling:startmenu")]
klopt(not _start_keus, f"start menu choices: 'recently used' and 'grid' find the page Start menu (not: {_start_keus})")
# All apps in the start menu reuses this list (no second scan): each app has the name its letter comes from, and the
# list holds only apps and pages of Settings (Start leaves the pages out of All apps itself).
klopt(all(isinstance(a.get("naam"), str) and a["naam"] for a in data["apps"]),
      "start menu: every entry has a name (All apps sorts and groups by it)")
klopt(not _mist and any(a["pad"] == "instelling:over" for a in data["apps"]),
      f"U069: startmenu vindt instellingen ook in het Engels, en 'Over deze computer' (niet: {_mist})")
# Console mode only once Steam is installed (as in Settings): without Steam none of its settings are found.
_no_steam = {"BUGOS_FLATPAK_SYSTEM": str(TMP / "no-system-flatpak")}
_console = [a["pad"] for a in json.loads(draai(env_extra=_no_steam))["apps"]
            if a["pad"].startswith("instelling:console-mode#")]
_steam_dir = TMP / "thuis" / ".local/share/flatpak/app/com.valvesoftware.Steam/current"
_steam_dir.mkdir(parents=True)
_console_steam = [a["pad"] for a in json.loads(draai(env_extra=_no_steam))["apps"]
                  if a["pad"].startswith("instelling:console-mode#")]
shutil.rmtree(TMP / "thuis" / ".local/share/flatpak")
klopt(not _console and _console_steam,
      f"settings search: Console mode's settings only with Steam installed ({len(_console)}, {len(_console_steam)})")
_tr = next((a for a in data["apps"] if a["naam"] == "Sistem İzleyicisi"), None)
klopt(_tr is not None and "izleyici" in _tr["zoek"],
      f"U268: de zoektekst van 'Sistem İzleyicisi' bevat 'izleyici' (Turkse İ), zodat het startmenu hem vindt ({_tr and _tr['zoek']!r})")
namen = [a["naam"] for a in data["apps"] if a["soort"] == "app"]
klopt(namen == ["Ark", "Bestanden", "Firefox", "Okular", "Schermafbeelding (KDE)", "Sistem İzleyicisi", "Steam",
                "Terminal"], f"gegevens: apps op naam, verborgen niet ({namen})")
_sp = next((a for a in data["apps"] if a["id"] == "org.kde.spectacle.desktop"), {})
klopt(_sp.get("uitleg") == "Een foto van je scherm maken" and "spectacle" in _sp.get("zoek", ""),
      f"startmenu: Spectacle heet 'Schermafbeelding (KDE)' met een eigen uitleg, en is als 'spectacle' te vinden ({_sp})")
_ok = next((a for a in data["apps"] if a["id"] == "org.kde.ark.desktop"), {})
klopt(_ok.get("naam") == "Ark", f"startmenu: Ark heet gewoon Ark ('Uitpakken' is die van BugOS) ({_ok.get('naam')})")
_okl = next((a for a in data["apps"] if a["id"] == "org.kde.okular.desktop"), {})
klopt(_okl.get("naam") == "Okular", f"startmenu: Okular heet gewoon Okular ('PDF-lezer' is die van BugOS) ({_okl.get('naam')})")
_db = next((a for a in data["apps"] if a["id"] == "dubbel.desktop"), {})
klopt(_db.get("uitleg") == "", f"startmenu: een uitleg die alleen de naam herhaalt, valt weg ({_db.get('uitleg')!r})")
fav = [a["id"] for a in data["favorieten"]]
klopt(fav == ["firefox.desktop", "bugos-files.desktop", "steam.desktop"],
      f"favorieten: Firefox en Steam ook onder hun rpm-naam, zonder dubbelen ({fav})")
klopt(all(a["soort"] == "app" for a in data["favorieten"]), "favorieten: geen instellingenpagina's")
# U414: een favorietenbestand dat geen lijst is (null), maakt het startmenu niet leeg.
(TMP / "thuis" / ".config" / "bugos").mkdir(parents=True, exist_ok=True)
(TMP / "thuis" / ".config" / "bugos" / "favorieten.json").write_text("null")
try:
    _d414 = json.loads(draai())
except ValueError:
    _d414 = {}
(TMP / "thuis" / ".config" / "bugos" / "favorieten.json").unlink()
klopt(bool(_d414.get("apps")) and bool(_d414.get("favorieten")), "U414: favorieten.json met 'null': het startmenu blijft gevuld")

# 2. snelmenu-status
# U061: without a Bluetooth adapter BlueZ is not asked (bluetoothctl waited for it for 5 s).
# Zonder wifi in de computer (een pc aan een kabel): geen wifi-tegel, ook al zegt nmcli 'enabled' (U111).
(NEP / "nmcli").write_text("#!/usr/bin/bash\ncase \"$*\" in *TYPE*device*) printf 'ethernet\\nloopback\\n' ;; *) echo enabled ;; esac\n")
(NEP / "nmcli").chmod(0o755)
bluez()
LOG.write_text("")
s = json.loads(draai("--snel"))
klopt(s["wifi"] is None, f"U111: snelmenu: geen wifi in de computer: geen wifi-tegel ({s['wifi']})")
(NEP / "nmcli").write_text("#!/usr/bin/bash\ncase \"$*\" in *TYPE*device*) exit 8 ;; *) echo enabled ;; esac\n")
(NEP / "nmcli").chmod(0o755)
s = json.loads(draai("--snel"))
klopt(s["wifi"] is True, f"U123: snelmenu: nmcli antwoordt (nog) niet: de wifi-tegel blijft, net als in Instellingen ({s['wifi']})")
(NEP / "nmcli").write_text("#!/usr/bin/bash\ncase \"$*\" in *TYPE*device*) printf 'wifi\\nethernet\\n' ;; *) echo enabled ;; esac\n")
(NEP / "nmcli").chmod(0o755)
s = json.loads(draai("--snel"))
klopt(s["bluetooth"] is None and "org.bluez" not in LOG.read_text(),
      "U061: geen bluetooth in de computer: geen tegel, en BlueZ wordt niet gevraagd")
(TMP / "sys" / "class" / "bluetooth" / "hci0").mkdir(parents=True, exist_ok=True)
bluez(True)
nep("wpctl", "Volume: 0.40 [MUTED]")
(NEP / "kreadconfig6").write_text("#!/usr/bin/bash\n"
                                  f"printf '%s\\n' \"kreadconfig6 $*\" >> '{LOG}'\n"
                                  "case \"$*\" in *ColorScheme*) echo BugOSDark ;; *Until*) echo '2999,12,31,0,0,0' ;; esac\n")
(NEP / "kreadconfig6").chmod(0o755)
s = json.loads(draai("--snel"))
klopt(s["wifi"] is True and s["bluetooth"] is True and s["volume"] == 40 and s["stil"] is True,
      "snel: wifi, bluetooth, volume 40% en stil uit nmcli, BlueZ en wpctl")
# B483: a computer with Bluetooth and a USB stick with it has two adapters. bluetoothctl told only about the newest.
_two = {}
for _on in ((True, False), (False, True), (False, False)):
    bluez(*_on)
    _two[_on] = json.loads(draai("--snel"))["bluetooth"]
bluez(True, True)
LOG.write_text("")
draai("--zet", "bluetooth", "uit")
klopt(_two == {(True, False): True, (False, True): True, (False, False): False}
      and sorted(bluez_power()) == ["hci0 false", "hci1 false"],
      f"B483: quick menu: on while one Bluetooth adapter is on, and Off is for all of them ({_two}, {bluez_power()})")
bluez(True)
klopt(s["donker"] is True and s["niet_storen"] is True, "snel: donker (BugOSDark) en niet storen (tot 2999)")
klopt(s["spel"] is None, "snel: game-modus is 'onbekend' (knop uit) als bugos-game-mode ontbreekt")
(NEP / "kreadconfig6").write_text("#!/usr/bin/bash\n"
                                  "case \"$*\" in *ColorScheme*) echo BreezeDark ;; *Until*) echo '2001,1,1,0,0,0' ;; esac\n")
nep("bugos-game-mode", "aan")
s = json.loads(draai("--snel"))
klopt(s["donker"] is False and s["niet_storen"] is False and s["spel"] is True,
      "snel: BreezeDark telt niet als BugOS-donker, een verlopen 'tot' is niet meer niet storen, game-modus aan")

s = json.loads(draai("--snel", env_extra={"BUGOS_SNEL_VOORBEELD": "1"}))
klopt(s["wifi"] is True and s["volume"] == 60 and s["donker"] is False, "snel: voorbeeldstatus voor foto's")

# 2026-11: het nieuwe snelmenu en de taakbalk: of je internet hebt (het icoontje rechtsonder), Nachtlampje, en welke
# knoppen je verborg (het potlood).
(NEP / "nmcli").write_text("#!/usr/bin/bash\ncase \"$*\" in *TYPE*device*) printf 'wifi:connected\\nethernet:unavailable\\n' ;; *) echo enabled ;; esac\n")
(NEP / "nmcli").chmod(0o755)
s = json.loads(draai("--snel"))
klopt(s["internet"] == "wifi" and s["wifi"] is True and s["nachtlicht"] is False and s["verborgen"] == [],
      f"snel: internet via wifi, nachtlampje uit, niets verborgen ({s['internet']}, {s['nachtlicht']}, {s['verborgen']})")
(NEP / "nmcli").write_text("#!/usr/bin/bash\ncase \"$*\" in *TYPE*device*) printf 'wifi:disconnected\\nethernet:connected (externally)\\n' ;; *) echo enabled ;; esac\n")
(NEP / "nmcli").chmod(0o755)
s = json.loads(draai("--zet", "verborgen", "spel,wifi,rm -rf,../x"))
klopt(s["internet"] == "kabel" and s["verborgen"] == ["wifi", "spel"],
      f"snel: internet via de kabel; verbergen bewaart alleen bekende knoppen, in vaste volgorde ({s['internet']}, {s['verborgen']})")
s = json.loads(draai("--zet", "verborgen", ""))
klopt(s["verborgen"] == [], "snel: alles weer tonen")
LOG.write_text("")
nep("kwriteconfig6")
nep("busctl")
draai("--zet", "nachtlicht", "aan")
_lines = LOG.read_text().splitlines()
_at = next((i for i, x in enumerate(_lines) if x == "kwriteconfig6 --file kwinrc --group NightColor --key Active true"), None)
klopt(_at is not None and _lines[_at + 1].startswith("busctl --user emit /kwinrc org.kde.kconfig.notify ConfigChanged a{saay} 1 NightColor 1 6 "),
      f"snel: Nachtlampje aanzetten gaat via kwriteconfig6, and KWin hears it (zoals Instellingen > Scherm) ({_lines[:6]})")

# 3. tray-status
nep("nmcli", "wifi:connected\nethernet:unavailable\nloopback:unmanaged")
(TMP / "sys" / "class" / "power_supply" / "BAT0").mkdir(parents=True)
(TMP / "sys" / "class" / "power_supply" / "BAT0" / "capacity").write_text("64\n")
(TMP / "sys" / "class" / "power_supply" / "BAT0" / "status").write_text("Charging\n")
nep("wpctl", "Volume: 0.75")
tray = json.loads(draai("--tray"))
klopt(tray["internet"] == "wifi" and tray["volume"] == 75 and tray["stil"] is False and tray["batterij"] == 64
      and tray["laadt"] is True, f"tray: internet via wifi, volume 75%, batterij 64% aan het laden ({tray})")

# U346: een batterij die niet BAT0 heet (CMB0) staat toch in het snelmenu; die van een muis (scope=Device) niet.
import shutil as _sh  # noqa: E402

_sh.rmtree(TMP / "sys" / "class" / "power_supply" / "BAT0")
for _n, _w in (("CMB0", {"type": "Battery", "capacity": "55", "status": "Discharging"}),
               ("hidpp_battery_0", {"type": "Battery", "scope": "Device", "capacity": "10", "status": "Discharging"})):
    (TMP / "sys" / "class" / "power_supply" / _n).mkdir(parents=True)
    for _k, _v in _w.items():
        (TMP / "sys" / "class" / "power_supply" / _n / _k).write_text(_v + "\n")
# B265: a battery that holds a little more than its own 'full' is 100 %, not 104 %; two together too.
_supply = TMP / "sys" / "class" / "power_supply"
(_supply / "CMB0" / "capacity").write_text("104\n")
_one = json.loads(draai("--tray"))["batterij"]
(_supply / "CMB1").mkdir()
for _n, _now, _full in (("CMB0", 52, 50), ("CMB1", 26, 20)):
    for _k, _v in (("type", "Battery"), ("capacity", 100), ("status", "Full"), ("energy_now", _now), ("energy_full", _full)):
        (_supply / _n / _k).write_text(f"{_v}\n")
_two = json.loads(draai("--tray"))["batterij"]
klopt((_one, _two) == (100, 100), f"B265: a battery above its own 'full': 100% on the taskbar ({_one}, {_two})")
_sh.rmtree(_supply / "CMB1")
for _k, _v in (("capacity", "55"), ("status", "Discharging")):
    (_supply / "CMB0" / _k).write_text(_v + "\n")
# U347: zonder geluid (geen standaard-luidspreker) is ook 'Geluid uit' grijs.
nep("wpctl", "")
_s = json.loads(draai("--snel"))
klopt(_s["batterij"] == 55 and _s["volume"] is None and _s["stil"] is None,
      f"U346/U347: batterij CMB0 telt (muisbatterij niet); zonder geluid is ook 'Geluid uit' grijs ({_s['batterij']}, {_s['stil']})")
# U352: in recente bestanden wordt alleen het begin van het pad '~' (niet een map die ook zo heet).
klopt('.replace(str(HOME), "~")' not in SCRIPT.read_text(), "U352: in recente bestanden wordt alleen het begin van het pad '~'")

# 4. knoppen omzetten
LOG.write_text("")
nep("kwriteconfig6")
nep("plasma-apply-colorscheme")
nep("plasma-apply-desktoptheme")
draai("--zet", "volume", "40")
klopt("wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.40" in logboek() and "set-mute" not in logboek(),
      "zet volume: alleen het volume, niet stil/aan")
LOG.write_text("")
_donker = json.loads(draai("--zet", "donker", "aan"))
klopt(_donker["donker"] is True, "U128: Donker aantikken in het snelmenu toont meteen 'aan' (bugos-theme loopt nog)")
draai("--zet", "niet_storen", "aan")
_told = "busctl --user emit /plasmanotifyrc org.kde.kconfig.notify ConfigChanged a{saay} 1 DoNotDisturb 1 5 85 110 116 105 108"
klopt("kwriteconfig6 --file plasmanotifyrc --group DoNotDisturb --key Until 2999,12,31,0,0,0" in logboek() and _told in logboek(),
      "zet niet storen: dezelfde waarde als Instellingen, and the KDE programs hear it")
LOG.write_text("")
draai("--zet", "niet_storen", "uit")
klopt("kwriteconfig6 --file plasmanotifyrc --group DoNotDisturb --key Until --delete" in logboek() and _told in logboek(),
      "zet niet storen uit: weg, and the KDE programs hear it")
LOG.write_text("")
nep("bugos-theme")
draai("--zet", "donker", "aan")
import time  # noqa: E402
for _ in range(50):  # bugos-theme start los (op de achtergrond): even wachten tot hij in het logboek staat
    if "bugos-theme donker" in logboek():
        break
    time.sleep(0.1)
klopt("bugos-theme donker" in logboek(),
      "zet donker: via bugos-theme (kleuren, KDE-programma's en Plasma-stijl in één keer, net als Instellingen)")

# U504: bluetooth aan in het snelmenu na de vliegtuigstand: eerst wachten tot de kaart er is, dan 'power on'.
LOG.write_text("")
bluez(False, first=2)
nep("rfkill")
draai("--zet", "bluetooth", "aan")
klopt(logboek().startswith("rfkill unblock bluetooth\n") and logboek().count("GetManagedObjects") >= 2
      and bluez_power() == ["hci0 true"],
      f"U504: bluetooth aan in het snelmenu wacht op de kaart ({logboek().splitlines()})")
# U517: tijdens het wachten klik je 'uit': dan niet daarna alsnog 'aan'.
_run517 = TMP / "run517"
_run517.mkdir()
LOG.write_text("")
bluez(False, meanwhile=f'echo nieuwer >"{_run517}/bugos-bt-wens-$(id -u)"')
draai("--zet", "bluetooth", "aan", env_extra={"XDG_RUNTIME_DIR": str(_run517)})
klopt("GetManagedObjects" in logboek() and not bluez_power(),
      "U517: bluetooth: de laatste klik telt (geen 'aan' na een nieuwere klik)")
# U529: 'uit' terwijl de kaart er nog niet is (vliegtuigstand): blokkeren, zodat BlueZ hem straks niet vanzelf aanzet.
LOG.write_text("")
bluez()
draai("--zet", "bluetooth", "uit", env_extra={"XDG_RUNTIME_DIR": str(_run517)})
klopt("rfkill block bluetooth" in logboek(), f"U529: bluetooth uit zonder kaart: blokkeren ({logboek().splitlines()})")
bluez(True)
# U260: game-modus vanuit het snelmenu wordt niet na 5 s afgebroken (dan bleef 'volle kracht' half aan staan).
LOG.write_text("")
(NEP / "bugos-game-mode").write_text(f'#!/usr/bin/bash\n[ "$1" = aan ] && sleep 6\necho "bugos-game-mode $*" >>"{LOG}"\necho uit\n')
(NEP / "bugos-game-mode").chmod(0o755)
_t0 = time.time()
_spel = json.loads(draai("--zet", "spel", "aan"))
_duur = time.time() - _t0
for _ in range(100):
    if "bugos-game-mode aan" in logboek():
        break
    time.sleep(0.1)
klopt(_spel["spel"] is True and _duur < 5 and "bugos-game-mode aan" in logboek(),
      f"U260: game-modus aan vanuit het snelmenu loopt helemaal door (los gestart) en toont meteen 'aan' ({_duur:.1f} s)")

# 5. starten
LOG.write_text("")
nep("bugos-settings")
draai("--start", "instelling:wifi")
import time  # noqa: E402

time.sleep(0.5)
klopt("bugos-settings wifi" in logboek(), "start: 'instelling:wifi' opent BugOS Instellingen op de wifi-pagina")

# B260: the starter Wine makes for a Windows program runs Wine itself, not bugos-exe. The text size of Windows programs
# follows the display before it starts, also when the size changed since the last time (another monitor).
_prefix = TMP / "thuis" / ".local" / "share" / "bugos" / "windows"
(_prefix / "drive_c").mkdir(parents=True)
(_prefix / "system.reg").write_text("WINE REGISTRY Version 2\n")
_starter = TMP / "data" / "applications" / "wine" / "Programs" / "Notepad++.desktop"
_starter.parent.mkdir(parents=True)
_starter.write_text("[Desktop Entry]\nType=Application\nName=Notepad++\n"
                    f'Exec=env "WINEPREFIX={_prefix}" wine "C:\\\\\\\\Notepad++.lnk"\n')
_plain = TMP / "data" / "applications" / "plain.desktop"
_plain.write_text("[Desktop Entry]\nType=Application\nName=Plain\nExec=plain\n")
_kread = (NEP / "kreadconfig6").read_text()
(NEP / "kreadconfig6").write_text("#!/usr/bin/bash\ncase \"$*\" in *Xwayland*Scale*) echo 1.5 ;; esac\n")
(NEP / "wine").write_text("#!/usr/bin/bash\n"
                          f"printf 'wine %s %s\\n' \"$*\" \"$(grep -a LogPixels \"$WINEPREFIX/drive_c/bugos-scaling.reg\")\" >>'{LOG}'\n")
(NEP / "wine").chmod(0o755)
nep("kioclient")
_started = []
for _what in (_starter, _starter, _plain):
    LOG.write_text("")
    draai("--start", str(_what), env_extra={"WINEPREFIX": "", "BUGOS_WINE": "wine"})
    for _ in range(50):
        if "kioclient" in logboek():
            break
        time.sleep(0.1)
    _started.append(logboek().replace("\r", "").splitlines())
(NEP / "kreadconfig6").write_text(_kread)
(NEP / "wine").unlink()
(NEP / "kioclient").unlink()
shutil.rmtree(TMP / "data" / "applications" / "wine")
_plain.unlink()
klopt(_started[0] == [r'wine regedit /S C:\bugos-scaling.reg "LogPixels"=dword:00000090', f"kioclient exec {_starter}"],
      f"B260: start of a Windows program at 150 %: first its text size (144 DPI), then the program ({_started[0]})")
klopt(_started[1:] == [[f"kioclient exec {_starter}"], [f"kioclient exec {_plain}"]],
      f"B260: nothing changed, or another app: it starts right away ({_started[1:]})")

# U112: de foto van de gebruiker met zijn tijd (dan laadt het startmenu een nieuwe foto opnieuw).
# U113: ook recente bestanden van apps uit de Winkel (Flatpak, met een eigen lijst in ~/.var/app).
import getpass  # noqa: E402

_iconen = TMP / "accounts-iconen"
_iconen.mkdir()
(_iconen / getpass.getuser()).write_bytes(b"png")
_doc = TMP / "thuis" / "brief.odt"
_doc.parent.mkdir(parents=True, exist_ok=True)
_doc.write_text("x")
_flatpak = TMP / "thuis" / ".var" / "app" / "org.libreoffice.LibreOffice" / "data"
_flatpak.mkdir(parents=True)
(_flatpak / "recently-used.xbel").write_text(
    '<?xml version="1.0"?><xbel version="1.0"><bookmark href="file://' + str(_doc) +
    '" added="2026-11-09T10:00:00Z" modified="2026-11-09T10:00:00Z" visited="2026-11-09T10:00:00Z"/></xbel>')
_d = json.loads(draai(env_extra={"BUGOS_ACCOUNTS_ICONEN": str(_iconen)}))
klopt(_d["gebruiker"]["foto"] == str(_iconen / getpass.getuser()) and _d["gebruiker"].get("foto_tijd", 0) > 0,
      f"U112: de foto van de gebruiker, met de tijd erbij ({_d['gebruiker']})")
klopt(any(r["pad"] == str(_doc) for r in _d["recent"]), f"U113: recente bestanden van een Winkel-app staan erbij ({_d['recent'][:2]})")
_sm = (ROOT / "system_files/usr/share/plasma/plasmoids/org.bugos.startmenu/contents/ui/StartMenu.qml").read_text()
klopt("foto_tijd" in _sm, "U112: the Start menu takes the time into the address of the photo (that a new photo comes: tools/test_shell.py)")

# U072: 'niet storen tot' zoals KDE het echt schrijft (seconden met komma-deel, soms een tijdzone erachter).
import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
_lader = importlib.machinery.SourceFileLoader("bugos_start_data_mod", str(SCRIPT))
sd = importlib.util.module_from_spec(importlib.util.spec_from_loader(_lader.name, _lader))
_lader.exec_module(sd)
sys.path.insert(0, str(SCRIPT.parent.parent / "lib" / "bugos" / "python"))
import bugos_base as _bb  # noqa: E402

klopt(all(sd.zoeksleutel(w) == _bb.zoeksleutel(w) for w in ("größe", "οδηγός", "İstanbul", "がぞう", "Café")),
      "U280: bugos-start-data en de apps maken dezelfde zoeksleutel")
_kde = lambda d, sec="7.913": f"{d.year},{d.month},{d.day},{d.hour},{d.minute},{sec}"  # noqa: E731
_u = datetime.now(timezone.utc)
klopt(sd.niet_storen_tot_in_toekomst(_kde(datetime.now() + timedelta(hours=1)))
      and not sd.niet_storen_tot_in_toekomst(_kde(datetime.now() - timedelta(minutes=10)))
      and sd.niet_storen_tot_in_toekomst(_kde(_u + timedelta(hours=2), "12.345") + ",UTC")
      and not sd.niet_storen_tot_in_toekomst(_kde(_u - timedelta(hours=2)) + ",UTC"),
      "U072: snelmenu leest 'niet storen tot' met komma-seconden en tijdzone goed")

# Browser kiezen in Welkom (2026-11-24): de gekozen browser staat in het startmenu op de plek van Firefox.
_oud_home = sd.HOME
sd.HOME = TMP / "browser-thuis"
(sd.HOME / ".config" / "bugos").mkdir(parents=True)
try:
    _zonder = sd.favoriet_ids()
    (sd.HOME / ".config" / "bugos" / "browser").write_text("com.google.Chrome\n")
    _met = sd.favoriet_ids()
    (sd.HOME / ".config" / "bugos" / "browser").write_text("rm -rf ~\n")
    _kapot = sd.favoriet_ids()
finally:
    sd.HOME = _oud_home
klopt("org.mozilla.firefox.desktop" in _zonder and _met[0] == "com.google.Chrome.desktop"
      and "org.mozilla.firefox.desktop" not in _met and _kapot == _zonder,
      f"Browser: Chrome gekozen staat in het startmenu op de plek van Firefox ({_met[:2]})")
# Files pins an installed app by its desktop id (the same tile as from the start menu), a starter elsewhere by path.
_oud_mappen = sd.app_mappen
sd.app_mappen = lambda: [apps]
(apps / "kde").mkdir(exist_ok=True)
(apps / "kde" / "x.desktop").write_text("[Desktop Entry]\nType=Application\nName=X\nExec=true\n")
try:
    _ids = (sd.desktop_id(apps / "steam.desktop"), sd.desktop_id(apps / "kde" / "x.desktop"),
            sd.desktop_id(TMP / "thuis" / "steam.desktop"), sd.desktop_id(apps / "steam.txt"))
finally:
    sd.app_mappen = _oud_mappen
    (apps / "kde" / "x.desktop").unlink()
klopt(_ids == ("steam.desktop", "kde-x.desktop", "", ""),
      f"desktop_id: an installed app's id (subfolders with '-'), nothing for a starter elsewhere ({_ids})")
klopt(sd.is_pin_path("/home/x/Werk") and sd.is_pin_path("/") and not sd.is_pin_path("home/x")
      and not sd.is_pin_path("/home/x/../y") and not sd.is_pin_path("/home/x/") and not sd.is_pin_path("firefox.desktop")
      and not sd.is_pin_path("/a\nb"), "is_pin_path: only a clean absolute path counts as a pinned folder or file")
# A-07 (VM-test): op Kinoite is /home een koppeling naar /var/home. HOME zegt '/home/test', recently-used.xbel
# '/var/home/test/Documenten/...'. Het startmenu moet dan gewoon 'Documenten' tonen, niet het technische pad.
_echt = TMP / "a07" / "var" / "home" / "test"
(_echt / "Documenten" / "Werk").mkdir(parents=True)
(TMP / "a07" / "home").symlink_to(_echt.parent)   # zoals Kinoite: /home -> var/home
_oud_home = sd.HOME
sd.HOME = TMP / "a07" / "home" / "test"
try:
    _namen = {
        "via /var/home": sd.map_naam(_echt / "Documenten"),
        "via /home": sd.map_naam(sd.HOME / "Documenten"),
        "dieper": sd.map_naam(_echt / "Documenten" / "Werk"),
        "thuismap": sd.map_naam(_echt),
        "buiten": sd.map_naam(Path("/tmp")),
        "lijkt erop": sd.map_naam(_echt.parent / "testen"),   # '/var/home/testen' is niet de thuismap van 'test'
    }
finally:
    sd.HOME = _oud_home
klopt(_namen["via /var/home"] == "Documenten" and _namen["via /home"] == "Documenten"
      and _namen["dieper"] == "Documenten/Werk" and _namen["thuismap"] in ("Thuismap", "Home folder")
      and _namen["buiten"] == "/tmp" and _namen["lijkt erop"].endswith("/testen"),
      f"A-07: recente bestanden tonen 'Documenten', ook als het pad via /var/home loopt ({_namen})")
# B128: 'Invoice_<U+202E>fdp.exe' looked like 'Invoice_exe.pdf' in Start too: a recent file, a pinned one, and what a starter
# from outside calls itself. Such a character is shown as a mark; what opens is still that file.
_turned, _marked = "Invoice_\u202efdp.exe", "Invoice_\ufffdfdp.exe"
_b128 = TMP / "thuis" / "Photos \u202egpj"
_b128.mkdir()
(_b128 / _turned).write_text("x")
(_b128 / "starter.desktop").write_text(
    f"[Desktop Entry]\nType=Application\nName={_turned}\nGenericName={_turned}\nComment=About {_turned}\nExec=true\nActions=new;\n\n"
    f"[Desktop Action new]\nName=New {_turned}\nExec=true\n", encoding="utf-8")
(_flatpak / "recently-used.xbel").write_text(
    '<?xml version="1.0"?><xbel version="1.0"><bookmark href="' + (_b128 / _turned).as_uri() +
    '" added="2026-11-09T10:00:00Z" modified="2026-11-09T10:00:00Z" visited="2026-11-09T10:00:00Z"/></xbel>')
_rec128 = [r for r in json.loads(draai())["recent"] if r["pad"] == str(_b128 / _turned)]
klopt([(r["naam"], r["map"]) for r in _rec128] == [(_marked, "Photos \ufffdgpj")],
      f"B128: a recent file whose name turns itself around has a mark in it ({ascii(_rec128)})")
_pins128 = [sd.path_pin(str(p)) for p in (_b128, _b128 / _turned, _b128 / "starter.desktop")]
klopt([p["naam"] for p in _pins128] == ["Photos \ufffdgpj", _marked, _marked]
      and [Path(p["uitleg"]).name for p in _pins128[1:]] == ["Photos \ufffdgpj", f"About {_marked}"]
      and [a["naam"] for a in _pins128[2]["acties"]] == [f"New {_marked}"]
      and [p["pad"] for p in _pins128] == [str(_b128), str(_b128 / _turned), str(_b128 / "starter.desktop")],
      f"B128: and so has a pinned folder, file or starter ({ascii(_pins128)})")
# B627: a network drive whose server is off does not answer: whoever looks at a file on it waits for good. With a recent file or a
# pinned folder on such a drive Start got no apps at all. The same with a starter that is a link to it, or that has its program or its
# icon there, and with the photo of the user.
_nas, _here, _home627 = TMP / "nas", TMP / "thuis627" / "Documenten", TMP / "thuis627"
_apps627 = _home627 / ".local" / "share" / "applications"
for _d627 in (_nas / "Photos", _here, _apps627, _home627 / ".config" / "bugos"):
    _d627.mkdir(parents=True)
for _f627 in (_nas / "report.odt", _nas / "Photos" / "sea.jpg", _nas / "icon.png", _here / "letter.odt", _here / "icon.png"):
    _f627.write_text("x")
for _n627, _more627 in (("Here", f"Icon={_here / 'icon.png'}"),
                        ("Icon there", f"Icon={_nas / 'icon.png'}\nActions=new;\n[Desktop Action new]\nName=New\nExec=true\n"
                                       f"Icon={_nas / 'icon.png'}"),
                        ("Program there", f"TryExec={_nas / 'tool.AppImage'}")):
    (_apps627 / f"{_n627}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={_n627}\nExec=true\n{_more627}\n")
(_nas / "tool.AppImage").write_text("#!/bin/sh\n")
(_nas / "tool.AppImage").chmod(0o755)
(_nas / "link.desktop").write_text("[Desktop Entry]\nType=Application\nName=Link\nExec=true\n")
(_apps627 / "link.desktop").symlink_to(_nas / "link.desktop")
(_home627 / "NAS").symlink_to(_nas)
(_nas / "applications").mkdir()
(_nas / "applications" / "shared.desktop").write_text("[Desktop Entry]\nType=Application\nName=Shared\nExec=true\n")
(_home627 / "share").mkdir()
(_home627 / "share" / "applications").symlink_to(_nas / "applications")
(_nas / "me.png").write_text("x")
(_home627 / ".face.icon").symlink_to(_nas / "me.png")
(_home627 / "run").mkdir(0o700)
(_home627 / ".local" / "share" / "recently-used.xbel").write_text('<?xml version="1.0"?><xbel version="1.0">' + "".join(
    f'<bookmark href="{p.as_uri()}" modified="2026-11-0{n}T10:00:00Z"/>'
    for n, p in ((9, _nas / "report.odt"), (8, _nas / "Photos" / "sea.jpg"), (7, _here / "letter.odt"), (6, _here / "gone.odt")))
    + "</xbel>")
_pinned627 = _home627 / ".config" / "bugos" / "favorieten.json"
_pinned627.write_text(json.dumps([str(_nas / "Photos"), str(_home627 / "NAS"), str(_here), "firefox.desktop"]))
# Runs a program for which nothing on that drive answers, also not through a link. A signal does not end the wait, as on a FUSE drive;
# it ends when the drive is gone.
_silent627, _drive_gone627 = TMP / "silent.py", TMP / "drive-gone"
_silent627.write_text(f"""import builtins, ctypes, io, os, runpy, sys, time
readlink, exists = os.readlink, os.path.exists
def silent(real, follows):
    def ask(path, *a, **k):
        where = "" if isinstance(path, int) else os.fspath(path)
        try:
            where = readlink(where) if follows and where and k.get("follow_symlinks", True) else where
        except OSError:
            pass
        if where.startswith({str(_nas)!r}):
            ctypes.CDLL(None).signal(14, ctypes.c_void_p(1))
            while not exists({str(_drive_gone627)!r}):
                time.sleep(0.1)
            raise OSError
        return real(path, *a, **k)
    return ask
for name in ("lstat", "readlink", "stat", "access", "listdir", "scandir", "open"):
    real = getattr(os, name)
    setattr(os, name, silent(real, name not in ("lstat", "readlink")))
    if real in os.supports_follow_symlinks:   # (shutil looks there)
        os.supports_follow_symlinks.add(getattr(os, name))
builtins.open = io.open = silent(open, True)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
""")


def _start627(*through: str, do: tuple = ()) -> dict | None:
    """What is in Start; None without an answer."""
    env = dict(os.environ, HOME=str(_home627), PATH=f"{NEP}:{PAD}", XDG_DATA_DIRS=f"{TMP / 'sys-share'}:{_home627 / 'share'}",
               LC_ALL="nl_NL.UTF-8", BUGOS_ACCOUNTS_ICONEN=str(TMP / "no-icons"), PYTHONIOENCODING="utf-8:strict", XDG_RUNTIME_DIR=str(_home627 / "run"),
               **{f"XDG_{x}_HOME": str(_home627 / y) for x, y in (("DATA", ".local/share"), ("CONFIG", ".config"), ("CACHE", ".cache"))})
    try:
        out = subprocess.run([sys.executable, *through, str(SCRIPT), *do], capture_output=True, text=True, timeout=20, env=env, check=True)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        return None
    data = json.loads(out.stdout)
    return {"recent": [(r["naam"], r["map"], r["icoon"]) for r in data["recent"]], "pinned": [f["naam"] for f in data["favorieten"]],
            "apps": {a["naam"]: [Path(x["icoon"]).name for x in (a, *a["acties"])] for a in data["apps"]
                     if a["naam"] in ("Here", "Icon there", "Program there", "Link", "Shared", "Odd")},
            "photo": Path(data["gebruiker"]["foto"]).name, **({"said": data["kop"]} if "kop" in data else {})}


def _waiting627() -> list[str]:
    """The processes of Start that are still there."""
    found = []
    for p in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError):
            if f"\0HOME={_home627}\0".encode() in b"\0" + (p / "environ").read_bytes():
                found.append(p.name)
    return found


_letter627, _app627 = ("letter.odt", "Documenten", "application-vnd.oasis.opendocument.text"), "application-x-executable"
_seen627 = _start627()
klopt(_seen627 == {"recent": [("report.odt", str(_nas), _letter627[2]), ("sea.jpg", str(_nas / "Photos"), "image-jpeg"), _letter627],
                   "pinned": ["Photos", "NAS", "Documenten", "Firefox"], "photo": ".face.icon",
                   "apps": {"Here": ["icon.png"], "Icon there": ["icon.png"] * 2,
                            **dict.fromkeys(("Link", "Program there", "Shared"), [_app627])}},
      f"B627: with the drive on, Start has what is on it ({_seen627})")
_rest627 = {"recent": [_letter627], "pinned": ["Documenten", "Firefox"], "photo": "",
            "apps": {"Here": ["icon.png"], "Icon there": [_app627] * 2}}
shutil.rmtree(_home627 / ".cache")
_first627 = []
for _time627 in ("the first time", "with the list of apps from the last time"):
    _now627 = _start627(str(_silent627))
    klopt(_now627 == _rest627, f"B627: a drive that does not answer, {_time627}: Start has the rest ({_now627})")
    _first627 = _first627 or _waiting627()
_now627 = _start627(str(_silent627), do=("--vastzetten", str(_nas / "report.odt")))
klopt(_now627 == _rest627 | {"said": "Vastmaken aan Start lukte niet"}, f"B627: pinning a file on it says that it did not work ({_now627})")
_until627 = time.monotonic() + 8
while len(_now627 := _waiting627()) > len(_first627) and time.monotonic() < _until627:
    time.sleep(0.1)
klopt(0 < len(_now627) <= len(_first627), "B627: a look that waits for good is there once, not once more each time Start opens "
      f"(after once {len(_first627)}, after three times {len(_now627)})")
_drive_gone627.write_text("")
_until627 = time.monotonic() + 8
while _waiting627() and time.monotonic() < _until627:
    time.sleep(0.1)
klopt(not _waiting627(), f"B627: and it ends with the drive ({_waiting627()})")
_now627 = _start627()
klopt(_now627 == _seen627, f"B627: when the drive answers again, everything is back ({_now627})")

# B629: a name on a drive need not be UTF-8 (an old zip, an old Linux computer). One starter with such a name, or one pinned folder, and
# bugos-start-data stopped with an error: Start had nothing at all. It may cost that one item, no more.
# (PYTHONIOENCODING above: as in a real session. In C.UTF-8, and where the language is not installed, Python lets such bytes through.)
_odd629 = os.fsdecode(b"caf\xe9")
(_apps627 / _odd629).mkdir()
for _f629 in (_apps627 / f"{_odd629}.desktop", _apps627 / _odd629 / "x.desktop"):
    _f629.write_text("[Desktop Entry]\nType=Application\nName=Odd\nExec=true\n")
(_home627 / _odd629).mkdir()
(_home627 / f"{_odd629}.txt").write_text("x")
for _time629 in ("the first time", "with the list of apps from the last time"):
    _now629 = _start627()
    klopt(_now629 == _seen627, f"B629: a starter whose name is not UTF-8, {_time629}: Start has the rest ({_now629})")
_now629 = _start627(do=("--vastzetten", str(_home627 / f"{_odd629}.txt")))
klopt(_now629 == _seen627 | {"said": "Vastmaken aan Start lukte niet"}, f"B629: such a file cannot be pinned, and it says so ({_now629})")
_pinned627.write_text(json.dumps([str(_home627 / _odd629), *json.loads(_pinned627.read_text())]))
_now629 = _start627()
klopt(_now629 == _seen627, f"B629: a pinned folder with such a name is not shown ({_now629})")
(TMP / "odd_user.py").write_text("import pwd, runpy, sys, types\nsys.argv = sys.argv[1:]\n"
                                 "pwd.getpwnam = lambda name: types.SimpleNamespace(pw_gecos='Andr\\udce9')\n"
                                 "runpy.run_path(sys.argv[0], run_name='__main__')\n")
_now629 = _start627(str(TMP / "odd_user.py"))
klopt(_now629 == _seen627, f"B629: your own full name with such a byte ({_now629})")

# B679: opening what is on a drive that does not answer (a shortcut on the desktop to a network drive that is off) did nothing for good, and
# so did dropping something in such a folder. What cannot be opened says why now, in the words of Files; so does a shortcut that leads
# nowhere (KDE's program for opening files has a window of its own for that).
_desk679, _to679 = _home627 / "Bureaublad", TMP / "sent"
(_desk679 / "Here").mkdir(parents=True)
for _n679, _target679 in (("NAS", _nas / "Photos"), ("<b>Report.odt", "../gone/Report.odt"), ("round", "round"), ("letter", _here / "letter.odt"),
                          ("Game.desktop", _nas / "link.desktop")):
    (_desk679 / _n679).symlink_to(_target679)
(_desk679 / "budget.ods").write_text("x")
for _n679 in ("notify-send", "xdg-open", "kioclient"):
    nep(_n679)


def _run679(*do: str, silent: bool = False) -> subprocess.Popen:
    env = dict(os.environ, HOME=str(_home627), PATH=f"{NEP}:{PAD}", LC_ALL="nl_NL.UTF-8", XDG_RUNTIME_DIR=str(_home627 / "run"))
    return subprocess.Popen([sys.executable, *([str(_silent627)] if silent else []), str(SCRIPT), *do], stdout=subprocess.PIPE, text=True, env=env)


def _said679(*running: subprocess.Popen) -> tuple[list[str], list[str]]:
    """What these answered, and what they started. One that does not stop: "waits"."""
    answers = []
    for r in running:
        try:
            answers.append(r.communicate(timeout=20)[0].strip())
        except subprocess.TimeoutExpired:
            r.kill()
            answers.append("waits")
    time.sleep(0.3)   # (what is opened starts on its own)
    started = sorted(logboek().replace("notify-send --app-name=BugOS --icon=bugos-files Openen lukte niet ", "says ").splitlines())
    LOG.unlink(missing_ok=True)
    return answers, started


_said679()
_drive_gone627.unlink()
_open679 = _said679(_run679("--open", str(_desk679 / "NAS"), silent=True), _run679("--start", str(_desk679 / "Game.desktop"), silent=True),
                    _run679("--naar-map", "verplaats", str(_desk679 / "NAS"), str(_desk679 / "budget.ods"), silent=True),
                    _run679("--naar-map", "kopieer", str(_desk679 / "Here"), str(_nas / "report.odt"), str(_desk679 / "budget.ods"),
                            str(_desk679 / "NAS"), silent=True))
_drive_gone627.write_text("")
klopt(_open679[1] == [f"says '{n}' staat op een schijf die niet reageert." for n in ("Game.desktop", "NAS")] and _open679[0][:2] == ["", ""],
      f"B679: opening a shortcut to a drive that does not answer says so, and opens nothing ({_open679})")
_drops679 = [json.loads(a) if a.startswith("{") else {} for a in _open679[0][2:]]
klopt([(d.get("kop"), d.get("tekst"), len(d.get("nieuw", []))) for d in _drops679]
      == [("Verplaatsen lukte niet", "'NAS' staat op een schijf die niet reageert.", 0),
          ("Niet alles is gekopieerd", "2 van 3 gekopieerd, 1 niet. 'report.odt' staat op een schijf die niet reageert.", 2)]
      and (_desk679 / "Here" / "budget.ods").is_file() and (_desk679 / "budget.ods").is_file() and (_desk679 / "Here" / "NAS").is_symlink(),
      f"B679: so does dropping something in a folder there, or from there, and the rest is done, also with a shortcut itself ({_drops679})")
_open679 = _said679(*(_run679("--open", str(_desk679 / n)) for n in ("<b>Report.odt", "round", "gone.txt")))[1]
klopt(_open679 == ["says '&lt;b&gt;Report.odt' verwijst naar iets dat er niet meer is.", "says 'gone.txt' is er niet meer.",
                   "says 'round' verwijst naar zichzelf."], f"B679: opening a shortcut that leads nowhere says why ({_open679})")
_open679 = _said679(*(_run679("--open", str(p)) for p in (_desk679 / "NAS", _desk679 / "letter", _desk679 / "budget.ods")),
                    *(_run679("--start", p) for p in (str(_desk679 / "Game.desktop"), "/usr/share/applications/not-there.desktop")))[1]
klopt(_open679 == sorted([f"kioclient exec {p}" for p in ("/usr/share/applications/not-there.desktop", _desk679 / "Game.desktop")]
                         + [f"xdg-open {_desk679 / n}" for n in ("NAS", "budget.ods", "letter")]),
      f"B679: everything else opens as before, and nobody looks first at a program of the system ({_open679})")
for _n679 in ("notify-send", "xdg-open", "kioclient"):
    (NEP / _n679).unlink()

# A-11 (VM-test): 'Game mode' (twee woorden), 'gamemode' en 'gamen' vinden ook 'Game-modus aan/uit', niet alleen
# de pagina van Instellingen. Het startmenu zoekt elk woord los in 'zoek', dus elk woord moet erin staan.
_spel = sd.lees_desktop(ROOT / "system_files/usr/share/applications/bugos-game-mode.desktop")
_mist = [z for z in ("game mode", "gamemode", "gamen", "game-modus", "spelmodus")
         if not _spel or not all(w in _spel["zoek"] for w in sd.zoeksleutel(z).split())]
klopt(not _mist, f"A-11: zoeken op 'game mode', 'gamemode' en 'gamen' vindt 'Game-modus aan/uit' (mist: {_mist})")
# A-14: 'Teksteditor' in het startmenu is die van BugOS zelf (bugos-teksteditor), ook voor code. Kate is verborgen
# als reserve; zet je hem zelf terug, dan heet hij gewoon Kate. sd.TAAL bepaalt de taal van t().
_a14 = TMP / "a14" / "applications"
_a14.mkdir(parents=True)
(_a14 / "org.kde.kate.desktop").write_text("[Desktop Entry]\nType=Application\nName=Kate\nExec=kate %U\n")
_kate = sd.lees_desktop(_a14 / "org.kde.kate.desktop") or {}
_eigen = sd.lees_desktop(ROOT / "system_files/usr/share/applications/bugos-teksteditor.desktop") or {}
klopt(_kate.get("naam", "") == "Kate" and "kate" in _kate.get("zoek", "")
      and _eigen.get("naam") in ("Teksteditor", "Text editor")
      and all(w in _eigen.get("zoek", "") for w in ("kladblok", "notepad", "txt")),
      f"A-14: de Teksteditor is van BugOS (vindbaar als kladblok/notepad), Kate heet Kate ({_eigen.get('naam')!r}, "
      f"{_kate.get('naam')!r})")
_mime = (ROOT / "system_files/etc/xdg/kde-mimeapps.list").read_text(encoding="utf-8")
_pakk = (ROOT / "build_files/packages.txt").read_text(encoding="utf-8").split("\n")
_stijl = (ROOT / "build_files/style.sh").read_text(encoding="utf-8")
klopt("text/plain=bugos-teksteditor.desktop;org.kde.kwrite.desktop;" in _mime and "kwrite" in _pakk
      and "verberg org.kde.kwrite.desktop" in _stijl and 'hernoem org.kde.kwrite.desktop "Teksteditor"' not in _stijl,
      "A-14: een .txt opent in de BugOS Teksteditor; KWrite blijft als reserve, maar niet in het startmenu")
klopt("verberg org.kde.kate.desktop" in _stijl and "hernoem org.kde.kate.desktop" not in _stijl
      and all(f"{m}=bugos-teksteditor.desktop;" in _mime for m in ("text/x-python", "text/x-csrc", "text/javascript"))
      and "text/html=bugos-teksteditor" not in _mime,
      "Kate is verborgen (reserve); code (.py, .c, .js) opent in de Teksteditor, een webpagina niet")
# B212: the pages of Settings come from the index too; a damaged index costs only the pages in it, never the rest of Start.
_index = TMP / "settings-index.json"
_path, sd.settings_index_path = sd.settings_index_path, lambda: _index
_by_index = {}
for _text in ('{"pages": {"a": null, "b": {}, "c": {"title": {"en": "C page"}}, "wifi": {"title": {"en": "x"}}}, "settings": [3]}',
              '{"pages": ["a"], "settings": null}', '[1]', '{', None):
    _index.unlink(missing_ok=True)
    if _text is not None:
        _index.write_text(_text)
    sd.settings_index.cache_clear()
    try:
        _by_index[_text] = [a["pad"] for a in sd.instellingen_apps() if a["pad"] not in {f"instelling:{x[0]}" for x in sd.INSTELLINGEN}] \
            + sd.instellingen_los() + [sum(a["pad"] == "instelling:wifi" for a in sd.instellingen_apps())]
    except Exception as e:  # noqa: BLE001
        _by_index[_text] = f"{type(e).__name__}: {e}"
sd.settings_index_path = _path
sd.settings_index.cache_clear()
klopt(list(_by_index.values()) == [["instelling:c", 1], [1], [1], [1], [1]],
      f"settings search: a damaged or missing index leaves out only its own pages ({list(_by_index.values())})")

# 6. Het menu van de rechtermuisknop op een app (StartMenu.qml, appMenu).
def wacht_op(tekst: str) -> bool:
    """Wacht tot een los gestart programma in het logboek staat (los_starten wacht er niet op)."""
    for _ in range(50):
        if tekst in logboek():
            return True
        time.sleep(0.1)
    return False


# Firefox als Flatpak, zoals Flatpak hem klaarzet: in de exports-map in je thuismap (een Flatpak voor alleen jou),
# met X-Flatpak, twee eigen acties en de Exec-regel van flatpak (met @@u %u @@). De Exec van de acties gebruikt
# hier een nep-flatpak (op PATH), zodat we zien wat er echt gestart wordt.
_fp = TMP / "thuis" / ".local" / "share" / "flatpak" / "exports" / "share" / "applications"
_fp.mkdir(parents=True)
(_fp / "org.mozilla.firefox.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=Firefox\nCategories=Network;\nIcon=org.mozilla.firefox\n"
    "Exec=flatpak run --branch=stable --arch=x86_64 --command=firefox --file-forwarding org.mozilla.firefox @@u %u @@\n"
    "Actions=new-window;new-private-window;kapot;zonder-exec;\nX-Flatpak=org.mozilla.firefox\n\n"
    "[Desktop Action new-window]\nName=Open a New Window\nName[nl]=Nieuw venster\n"
    "Exec=flatpak run --branch=stable --arch=x86_64 --command=firefox --file-forwarding org.mozilla.firefox --new-window @@u %u @@\n\n"
    "[Desktop Action new-private-window]\nName=Open a New Private Window\nName[nl]=Nieuw privévenster\n"
    "Exec=flatpak run --branch=stable --arch=x86_64 --command=firefox --file-forwarding org.mozilla.firefox --private-window @@u %u @@\n\n"
    "[Desktop Action zonder-exec]\nName=Zonder Exec\n\n"
    "[Desktop Action niet-genoemd]\nName=Staat niet in Actions\nExec=flatpak run iets\n",
    encoding="utf-8")
nep("flatpak")
_d6 = json.loads(draai())
_ff6 = next((a for a in _d6["apps"] if a["id"] == "org.mozilla.firefox.desktop"), {})
klopt([a["naam"] for a in _ff6.get("acties", [])] == ["Nieuw venster", "Nieuw privévenster"],
      f"app-menu: Firefox uit de Flatpak-map met zijn eigen acties in het Nederlands, zonder kapotte ({_ff6.get('acties')})")
klopt(_ff6.get("verwijder") == "org.mozilla.firefox", f"app-menu: een Flatpak kun je verwijderen ({_ff6.get('verwijder')!r})")
_st6 = next((a for a in _d6["apps"] if a["id"] == "steam.desktop"), {})
klopt(_st6.get("acties") == [] and _st6.get("verwijder") == "",
      f"app-menu: een gewone app zonder acties: geen acties en niet te verwijderen ({_st6.get('acties')}, {_st6.get('verwijder')!r})")
_en6 = json.loads(draai(env_extra={"LC_ALL": "en_US.UTF-8", "LANGUAGE": ""}))
_ffen = next((a for a in _en6["apps"] if a["id"] == "org.mozilla.firefox.desktop"), {})
klopt([a["naam"] for a in _ffen.get("acties", [])] == ["Open a New Window", "Open a New Private Window"],
      f"app-menu: in het Engels de gewone namen (Name) ({_ffen.get('acties')})")

# De opdracht van een actie: veldcodes weg (%u), @@u @@ van flatpak blijft (zo verwacht flatpak het zonder bestand).
klopt(sd.exec_argumenten("flatpak run --command=firefox --file-forwarding org.mozilla.firefox --private-window @@u %u @@")
      == ["flatpak", "run", "--command=firefox", "--file-forwarding", "org.mozilla.firefox", "--private-window", "@@u", "@@"],
      "app-menu: Exec van een Flatpak-actie: %u weg, de rest precies zoals het er staat")
_ex = sd.exec_argumenten('prog %F --naam=%c %c %i "met spatie" --bestand=%f 100%% %k "a\\sb" c\\sd', "Mijn App", "mijn-icoon", "/pad/x.desktop")
# \s is een spatie: tussen aanhalingstekens hoort hij bij het argument ("a b"), zonder splitst hij (c en d).
klopt(_ex == ["prog", "--naam=", "Mijn App", "--icon", "mijn-icoon", "met spatie", "--bestand=", "100%", "/pad/x.desktop",
              "a b", "c", "d"],
      f"app-menu: veldcodes zoals de specificatie: %F/%f weg, %c naam, %i --icon, %% wordt %, %k het pad, \\s spatie ({_ex})")
klopt(sd.exec_argumenten('prog "kapot') == [] and sd.exec_argumenten("prog; rm -rf ~") == ["prog;", "rm", "-rf", "~"],
      "app-menu: een kapotte Exec start niets, en een ; is gewoon tekst (er komt geen shell aan te pas)")
klopt(sd.actie_opdracht(_fp / "org.mozilla.firefox.desktop", "niet-genoemd") == []
      and sd.actie_opdracht(_fp / "org.mozilla.firefox.desktop", "bestaat-niet") == []
      and sd.actie_opdracht(TMP / "geen.desktop", "new-window") == [],
      "app-menu: alleen acties die in Actions= staan kunnen starten (en geen bestand: niets)")
LOG.write_text("")
draai("--actie", str(_fp / "org.mozilla.firefox.desktop"), "new-private-window")
klopt(wacht_op("flatpak run --branch=stable --arch=x86_64 --command=firefox --file-forwarding org.mozilla.firefox --private-window @@u @@"),
      f"app-menu: 'Nieuw privévenster' start flatpak met --private-window ({logboek().splitlines()})")
LOG.write_text("")
draai("--actie", str(_fp / "org.mozilla.firefox.desktop"), "zonder-exec")
time.sleep(0.3)
klopt("flatpak" not in logboek(), "app-menu: een actie zonder Exec start niets")

# Vastmaken aan Start en losmaken. Nu is er ook de Flatpak van Firefox: die telt voor 'org.mozilla.firefox.desktop'.
_favb = TMP / "thuis" / ".config" / "bugos" / "favorieten.json"
_v = json.loads(draai("--vastzetten", "tr.desktop"))
_ids = [a["id"] for a in _v["favorieten"]]
klopt(_ids[-1:] == ["tr.desktop"] and json.loads(_favb.read_text())[-1] == "tr.desktop"
      and next(a for a in _v["apps"] if a["id"] == "tr.desktop")["vastgezet"] is True,
      f"vastmaken aan Start: achteraan, in favorieten.json, en de app weet dat hij vastgezet is ({_ids})")
klopt("org.mozilla.firefox.desktop" in json.loads(_favb.read_text()) and "bugos-store.desktop" in json.loads(_favb.read_text()),
      "vastmaken aan Start: de standaardlijst blijft erin staan (ook apps die er nu niet zijn)")
_v = json.loads(draai("--vastzetten", "tr.desktop"))
klopt([a["id"] for a in _v["favorieten"]].count("tr.desktop") == 1, "vastmaken aan Start: twee keer vastmaken geeft geen dubbele tegel")
_v = json.loads(draai("--losmaken", "firefox.desktop"))
_ids = [a["id"] for a in _v["favorieten"]]
_opgeslagen = json.loads(_favb.read_text())
klopt("org.mozilla.firefox.desktop" not in _opgeslagen and "firefox.desktop" not in _ids and "org.mozilla.firefox.desktop" not in _ids
      and all(not a.get("vastgezet") for a in _v["apps"] if "firefox" in a["id"]),
      f"losmaken van Start: onder elke naam weg (rpm en Flatpak) ({_ids})")
_voor = _favb.read_text()
draai("--vastzetten", "../../etc/passwd")
draai("--losmaken", "tr desktop")
klopt(_favb.read_text() == _voor, "vastmaken aan Start: een vreemde naam (met / of een spatie) verandert niets")
_v = json.loads(draai("--losmaken", "tr.desktop"))
klopt("tr.desktop" not in [a["id"] for a in _v["favorieten"]], "losmaken van Start: de tegel is weg")

# Pin to Start from Files: a folder, a file and a starter (.desktop) outside the app folders, by their path.
_pins = TMP / "thuis" / "Pins"
(_pins / "Werk map").mkdir(parents=True)
(_pins / "plan.pdf").write_text("%PDF")
(_pins / "tool.desktop").write_text("[Desktop Entry]\nType=Application\nName=Tool\nExec=true\nIcon=tool\n")
for _p in ("Werk map", "plan.pdf", "tool.desktop"):
    _v = json.loads(draai("--vastzetten", str(_pins / _p)))
_pf = {a["id"]: a for a in _v["favorieten"]}
_opgeslagen = json.loads(_favb.read_text())
klopt([str(_pins / p) for p in ("Werk map", "plan.pdf", "tool.desktop")] == _opgeslagen[-3:]
      and "bugos-store.desktop" in _opgeslagen,
      f"pin to Start (path): stored at the end of favorieten.json next to the apps ({_opgeslagen[-3:]})")
_m, _b, _s = (_pf.get(str(_pins / p), {}) for p in ("Werk map", "plan.pdf", "tool.desktop"))
klopt(_m.get("soort") == "map" and _m.get("naam") == "Werk map" and _m.get("icoon") == "folder" and _m.get("vastgezet"),
      f"pin to Start (path): a folder is a tile with its name and a folder icon ({_m})")
klopt(_b.get("soort") == "bestand" and _b.get("naam") == "plan.pdf" and _b.get("icoon") == "application-pdf"
      and _b.get("uitleg") == "Pins",
      f"pin to Start (path): a file is a tile with its file-type icon and its folder ({_b})")
klopt(_s.get("soort") == "app" and _s.get("naam") == "Tool" and _s.get("pad") == str(_pins / "tool.desktop"),
      f"pin to Start (path): a starter on the desktop is an app tile that starts it ({_s})")
klopt(not any(a["id"].startswith("/") for a in _v["apps"]),
      "pin to Start (path): a pinned folder or file does not show up in All apps")
draai("--vastzetten", str(_pins / "plan.pdf"))
klopt(json.loads(_favb.read_text()).count(str(_pins / "plan.pdf")) == 1, "pin to Start (path): pinning twice: one tile")
_voor = _favb.read_text()
for _slecht in (str(_pins / "bestaat-niet"), str(_pins) + "/../Pins/plan.pdf", "Pins/plan.pdf", str(_pins) + "//plan.pdf"):
    draai("--vastzetten", _slecht)
klopt(_favb.read_text() == _voor, "pin to Start (path): a missing, relative or unclean path is not pinned")
(_pins / "plan.pdf").rename(_pins / "plan-weg.pdf")
_v = json.loads(draai())
klopt(str(_pins / "plan.pdf") not in [a["id"] for a in _v["favorieten"]]
      and str(_pins / "plan.pdf") in json.loads(_favb.read_text()),
      "pin to Start (path): a pinned file that is gone has no tile, but stays in the list (a USB stick that is out)")
(_pins / "plan-weg.pdf").rename(_pins / "plan.pdf")
_v = json.loads(draai("--losmaken", str(_pins / "Werk map")))
klopt(str(_pins / "Werk map") not in [a["id"] for a in _v["favorieten"]]
      and str(_pins / "Werk map") not in json.loads(_favb.read_text()) and (_pins / "Werk map").is_dir(),
      "pin to Start (path): unpin removes the tile; the folder itself stays")
for _p in ("plan.pdf", "tool.desktop"):
    draai("--losmaken", str(_pins / _p))
klopt(not any(i.startswith("/") for i in json.loads(_favb.read_text())), "pin to Start (path): all unpinned again")

# Vastmaken aan de taakbalk: de lijst van KDE's takenlijst uit het bestand van Plasma; veranderen via bugos-panel.
_cfg = TMP / "cfg"
_cfg.mkdir()
_rc = _cfg / "plasma-org.kde.plasma.desktop-appletsrc"
_rc.write_text("[Containments][2]\nplugin=org.kde.panel\n\n[Containments][2][Applets][5]\nplugin=org.kde.plasma.icontasks\n\n"
               "[Containments][2][Applets][5][Configuration][General]\n"
               "launchers=applications:bugos-files.desktop,file:///usr/share/applications/steam.desktop,preferred://browser\n"
               "[Containments][2][Applets][6]\nplugin=org.bugos.taskbar\n")
_tb = {"XDG_CONFIG_HOME": str(_cfg), "XDG_CACHE_HOME": str(TMP / "cache")}
_g = json.loads(draai(env_extra=_tb))
klopt(_g.get("taakbalk_kan") is False, "taakbalk: zonder bugos-panel geen 'Vastmaken aan taakbalk'")
nep("bugos-panel", "ok:bugos-files.desktop,steam.desktop,tr.desktop")
_g = json.loads(draai(env_extra=_tb))
_op = {a["id"]: a.get("op_taakbalk") for a in _g["apps"] if a["soort"] == "app"}
klopt(_g.get("taakbalk_kan") is True and _op.get("bugos-files.desktop") is True and _op.get("steam.desktop") is True
      and _op.get("tr.desktop") is False,
      f"taakbalk: leest de vastgezette apps van de takenlijst (ook als file://) ({_op})")
LOG.write_text("")
_g = json.loads(draai("--taakbalk", "vastmaken", "tr.desktop", env_extra=_tb))
klopt("bugos-panel taakbalk vastmaken tr.desktop" in logboek()
      and next(a for a in _g["apps"] if a["id"] == "tr.desktop")["op_taakbalk"] is True,
      "taakbalk: vastmaken gaat via bugos-panel, en het menu ziet het meteen (ook voor Plasma zijn bestand bijwerkt)")
_g = json.loads(draai(env_extra=_tb))
klopt(next(a for a in _g["apps"] if a["id"] == "tr.desktop")["op_taakbalk"] is True,
      "taakbalk: ook bij de volgende keer openen (Plasma schrijft zijn bestand pas later)")
os.utime(_rc, (time.time() + 5, time.time() + 5))   # nu heeft Plasma zijn bestand bijgewerkt (zonder tr.desktop)
_g = json.loads(draai(env_extra=_tb))
klopt(next(a for a in _g["apps"] if a["id"] == "tr.desktop")["op_taakbalk"] is False,
      "taakbalk: is het bestand van Plasma nieuwer, dan telt dat weer")
LOG.write_text("")
draai("--taakbalk", "losmaken", "org.mozilla.firefox.desktop", env_extra=_tb)
klopt("bugos-panel taakbalk losmaken org.mozilla.firefox.desktop" in logboek()
      and "bugos-panel taakbalk losmaken firefox.desktop" in logboek(),
      "taakbalk: losmaken onder elke naam van de app (rpm en Flatpak)")
LOG.write_text("")
draai("--taakbalk", "vastmaken", "x';y.desktop", env_extra=_tb)
klopt("bugos-panel" not in logboek(), "taakbalk: een vreemde naam gaat niet naar bugos-panel")
_rc.write_text("[Containments][2]\nplugin=org.kde.panel\n")
klopt(json.loads(draai(env_extra=_tb)).get("taakbalk_kan") is False,
      "taakbalk: geen takenlijst op de taakbalk: geen 'Vastmaken aan taakbalk'")

# Verwijderen: opent de Winkel op die app (met zijn eigen 'Weet je het zeker?'), verwijdert zelf niets.
LOG.write_text("")
nep("bugos-store")
draai("--verwijder", "org.mozilla.firefox")
klopt(wacht_op("bugos-store appstream://org.mozilla.firefox") and "flatpak" not in logboek(),
      "verwijderen: opent de Winkel op die app (en roept zelf geen flatpak uninstall aan)")
LOG.write_text("")
draai("--verwijder", "org.mozilla.firefox; rm -rf ~")
time.sleep(0.3)
klopt("bugos-store" not in logboek(), "verwijderen: een vreemde naam opent niets")

# A Windows program (a starter Wine made in applications/wine): Uninstall opens its uninstall window
# (bugos-windows uninstall --starter), like Uninstall in Windows' Start. A path outside that folder opens nothing.
_wm = TMP / "data" / "applications" / "wine" / "Programs" / "Bug Tool"
_wm.mkdir(parents=True)
(_wm / "Bug Tool.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=Bug Tool\nExec=env WINEPREFIX=\"/x\" wine C:\\\\x.lnk\n", encoding="utf-8")
_bt = next((a for a in json.loads(draai())["apps"] if a["naam"] == "Bug Tool"), {})
klopt(_bt.get("verwijder") == f"wine:{_wm / 'Bug Tool.desktop'}",
      f"app menu: a Windows program can be uninstalled from Start ({_bt.get('verwijder')!r})")
nep("bugos-quarantaine")
_plain = TMP / "data" / "applications" / "plain.desktop"
_plain.write_text("[Desktop Entry]\nType=Application\nName=Plain\nExec=plain %f\n")
_can = {a["naam"]: a["quarantaine"] for a in json.loads(draai())["apps"] if a["naam"] in ("Bug Tool", "Plain")}
klopt(_can == {"Bug Tool": False, "Plain": True},
      f"B255: 'Open in quarantine' for an app, not for a Windows program: Wine's folder is not in quarantine ({_can})")
_plain.unlink()
(NEP / "bugos-quarantaine").unlink()
# B202: Wine names a program after its menu entry, so its id has spaces, and other signs too. It can be pinned to Start.
_file = _wm / "Bug Tool (x86) & Co.desktop"
_file.write_text((_wm / "Bug Tool.desktop").read_text().replace("Name=Bug Tool", "Name=Bug Tool Co"), encoding="utf-8")
_pinned_before = _favb.read_text()
for _id in ("wine-Programs-Bug Tool-Bug Tool.desktop", "wine-Programs-Bug Tool-Bug Tool (x86) & Co.desktop"):
    _v = json.loads(draai("--vastzetten", _id))
_ids = [a["id"] for a in _v["favorieten"]]
klopt(_ids[-2:] == ["wine-Programs-Bug Tool-Bug Tool.desktop", "wine-Programs-Bug Tool-Bug Tool (x86) & Co.desktop"],
      f"B202: a Windows program can be pinned to Start ({_ids[-2:]})")
for _id in ("wine/Programs/x.desktop", "../x.desktop", "a\nb.desktop", "x.desktop\n", ".desktop"):
    draai("--vastzetten", _id)
klopt([a["id"] for a in json.loads(draai())["favorieten"]] == _ids and len(json.loads(_favb.read_text())) == len(json.loads(_pinned_before)) + 2,
      "B202: an id with a folder or a line break in it is not pinned")
for _id in _ids[-2:]:
    draai("--losmaken", _id)
klopt(json.loads(_favb.read_text()) == json.loads(_pinned_before), "B202: and unpinned again")
_file.unlink()
LOG.write_text("")
nep("bugos-windows")
draai("--verwijder", _bt.get("verwijder", "-"))
klopt(wacht_op(f"bugos-windows uninstall --starter {_wm / 'Bug Tool.desktop'}"),
      "uninstall from Start: a Windows program opens its uninstall window")
LOG.write_text("")
draai("--verwijder", f"wine:{TMP / 'elders.desktop'}")
time.sleep(0.3)
klopt("bugos-windows" not in logboek(), "uninstall from Start: a starter outside Wine's folder opens nothing")

# Slepen op het bureaublad (de schil): naar een map, met dezelfde code als Bestanden (nooit overschrijven).
_py = {"PYTHONPATH": str(ROOT / "system_files/usr/lib/bugos/python")}
_bb = TMP / "thuis" / "Bureaublad"
(_bb / "Map").mkdir(parents=True, exist_ok=True)
(_bb / "brief.txt").write_text("hoi")
(_bb / "Map" / "brief.txt").write_text("al daar")
(TMP / "elders").mkdir(exist_ok=True)
(TMP / "elders" / "foto.jpg").write_text("jpg")
uit = json.loads(draai("--naar-map", "verplaats", str(_bb / "Map"), str(_bb / "brief.txt"), env_extra=_py) or "{}")
klopt(uit.get("nieuw") == [str(_bb / "Map" / "brief (2).txt")] and not (_bb / "brief.txt").exists()
      and (_bb / "Map" / "brief.txt").read_text() == "al daar",
      f"bureaublad: op een map slepen verplaatst, en overschrijft nooit (brief (2).txt) ({uit})")
uit = json.loads(draai("--naar-map", "kopieer", str(_bb), str(TMP / "elders" / "foto.jpg"), env_extra=_py) or "{}")
klopt(uit.get("nieuw") == [str(_bb / "foto.jpg")] and (TMP / "elders" / "foto.jpg").exists(),
      f"bureaublad: uit een ander venster hierheen: kopiëren (het origineel blijft) ({uit})")
uit = json.loads(draai("--naar-map", "verplaats", str(_bb / "Map"), str(_bb / "Map"), env_extra=_py) or "{}")
klopt(not uit.get("nieuw") and uit.get("fouten") and (_bb / "Map").is_dir(),
      f"bureaublad: een map kan niet in zichzelf ({uit})")
uit = json.loads(draai("--naar-map", "kopieer", str(_bb), "relatief.txt", "/bestaat/niet", env_extra=_py) or "{}")
klopt(not uit.get("nieuw") and len(uit.get("fouten", [])) == 2,
      f"bureaublad: een relatief of onbekend pad doet niets ({uit})")
# B089: what did not work goes to the desktop in the words of Files, so it can say it. A full drive, one that is gone, a
# folder in itself and a name that is not UTF-8.
klopt("tekst" not in json.loads(draai("--naar-map", "kopieer", str(_bb / "Map"), str(_bb / "foto.jpg"), env_extra=_py) or "{}"),
      "B089: everything copied: nothing to say")
_full = TMP / "full"
_full.mkdir()
(_full / "sitecustomize.py").write_text("""import errno, os
def full(real):
    def write(a, b, *k):
        if any(isinstance(fd, int) and "film" in os.readlink(f"/proc/self/fd/{fd}") for fd in (a, b)):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(a, b, *k)
    return write
os.copy_file_range, os.pwrite = full(os.copy_file_range), full(os.pwrite)
""")
_pfull = {"PYTHONPATH": f"{_full}:{_py['PYTHONPATH']}"}
for _n in ("film.mp4", "film 2.mp4", "small.txt"):
    (TMP / "elders" / _n).write_text("x")
(TMP / "elders" / "Trip").mkdir()
for _n in ("film.mp4", os.fsdecode(b"caf\xe9.txt")):
    (TMP / "elders" / "Trip" / _n).write_text("x")
_said89 = {}
for _what, _args in {
    "one": ("kopieer", str(_bb), str(TMP / "elders" / "film.mp4")),
    "some": ("kopieer", str(_bb), str(TMP / "elders" / "small.txt"), str(TMP / "elders" / "film.mp4")),
    "folder": ("kopieer", str(_bb), str(TMP / "elders" / "Trip")),
    "gone": ("verplaats", str(_bb / "Map"), "/not/there.txt"),
    "itself": ("verplaats", str(_bb / "Map"), str(_bb / "Map")),
    "no folder": ("verplaats", str(_bb / "No such map"), str(_bb / "foto.jpg")),
}.items():
    _u = json.loads(draai("--naar-map", *_args, env_extra={**_pfull, "LANGUAGE": "en", "LANG": "en_US.UTF-8"}) or "{}")
    _said89[_what] = (_u.get("kop"), _u.get("tekst"))
klopt(_said89 == {
    "one": ("Could not copy", "'film.mp4' did not work: the drive is full."),
    "some": ("Not everything was copied", "1 of 2 copied, 1 not. 'film.mp4' did not work: the drive is full."),
    "folder": ("Could not copy", "'Trip' did not work: the drive is full."),
    "gone": ("Could not move", "'there.txt' is no longer there."),
    "itself": ("Could not move", "'Map' cannot go inside itself."),
    "no folder": ("Could not move", "The folder 'No such map' does not exist (any more).")},
      f"B089: dropping on the desktop: what did not work, in plain words ({_said89})")
# Undo on the desktop: what the last thing was, comes back from the shell as JSON.
_ud = TMP / "undo"
(_ud / "Map").mkdir(parents=True)
(_ud / "a.txt").write_text("a")
_en_undo = {**_py, "LC_ALL": "en_US.UTF-8", "LANGUAGE": "en"}
_moved = json.loads(draai("--naar-map", "verplaats", str(_ud / "Map"), str(_ud / "a.txt"), env_extra=_en_undo) or "{}")
klopt(_moved.get("move") is True and _moved.get("pairs") == [[str(_ud / "a.txt"), str(_ud / "Map" / "a.txt")]],
      f"desktop: after a move the shell knows what went where ({_moved})")


def _undo(**what) -> dict:
    return json.loads(draai("--desktop-undo", json.dumps(what), env_extra=_en_undo) or "null")


klopt(_undo(move=True, pairs=_moved["pairs"]) == {} and (_ud / "a.txt").read_text() == "a" and not (_ud / "Map" / "a.txt").exists(),
      "desktop: Undo move puts it back")
_copied = json.loads(draai("--naar-map", "kopieer", str(_ud / "Map"), str(_ud / "a.txt"), env_extra=_en_undo) or "{}")
klopt(_undo(move=False, pairs=_copied["pairs"]) == {} and (_ud / "a.txt").exists() and not (_ud / "Map" / "a.txt").exists(),
      "desktop: Undo copy takes the copy away and leaves the file")
(_ud / "New").mkdir()
klopt(_undo(made=str(_ud / "New")) == {} and not (_ud / "New").exists(), "desktop: Undo new removes the empty folder")
_answer = _undo(made=str(_ud / "a.txt"))
klopt(_answer == {"kop": "Could not undo", "tekst": "'a.txt' is not empty, so it stays."} and (_ud / "a.txt").exists(),
      f"desktop: Undo new never deletes something with work in it ({_answer})")
_answer = _undo(deleted=[str(_ud / "never.txt")])
klopt(_answer.get("kop") == "Could not undo" and _answer.get("tekst"), f"desktop: Undo delete of a file that is not in the trash says so ({_answer})")
draai("--naar-prullenbak", str(_ud / "a.txt"), env_extra=_en_undo)
klopt(not (_ud / "a.txt").exists() and _undo(deleted=[str(_ud / "a.txt")]) == {} and (_ud / "a.txt").read_text() == "a",
      "desktop: Undo delete brings the file back from the trash")

# End task on the taskbar: only programs of your own, and one that does not listen has to stop too.
_stubborn = subprocess.Popen([sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(1, flush=True); time.sleep(60)"],
                             stdout=subprocess.PIPE)
_stubborn.stdout.readline()
_reaped: list[int] = []
_reaper = __import__("threading").Thread(target=lambda: _reaped.append(_stubborn.wait()))
_reaper.start()
draai("--end-task", str(_stubborn.pid), "1", env_extra=_py)
_reaper.join(5)
klopt(_reaped == [-9], f"taskbar: End task also stops a program that does not listen ({_reaped})")

# The menu of an app on the taskbar: the files you last opened in that app.
_jump_home = TMP / "jump"
(_jump_home / "share").mkdir(parents=True)
for _n in ("one.txt", "two.txt"):
    (_jump_home / _n).write_text("x")
_write = """import sys, bugos_recent as r
from pathlib import Path
print([r.write_recent(p, a) for p, a in zip(sys.argv[1::2], sys.argv[2::2])], oct(r.recent_list().stat().st_mode & 0o777))"""
_out = subprocess.run([sys.executable, "-c", _write, str(_jump_home / "one.txt"), "own", str(_jump_home / "two.txt"), "own",
                       str(_jump_home / "one.txt"), "other"], capture_output=True, text=True, timeout=30,
                      env=dict(os.environ, **_py, XDG_DATA_HOME=str(_jump_home / "share")))
klopt(_out.stdout.strip() == "[True, True, True] 0o600", f"recent files: the apps of BugOS write in the shared list ({_out.stdout}{_out.stderr[-300:]})")
sys.path.insert(0, _py["PYTHONPATH"])
_loader = __import__("importlib.machinery", fromlist=["x"]).SourceFileLoader("start_data_jump", str(SCRIPT))
_sd = __import__("importlib.util", fromlist=["x"]).module_from_spec(
    __import__("importlib.util", fromlist=["x"]).spec_from_loader("start_data_jump", _loader))
_loader.exec_module(_sd)
_apps = [{"id": "own.desktop", "naam": "Own"}, {"id": "org.x.Other.desktop", "naam": "Something"}, {"id": "third.desktop", "naam": "Third"}]
_items = {str(_jump_home / "one.txt"): ("2026-01-02", 1, {"own", "other"}), str(_jump_home / "two.txt"): ("2026-01-03", 1, {"own"}),
          str(_jump_home / "gone.txt"): ("2026-01-04", 1, {"own"})}
_lists = {k: [r["naam"] for r in v] for k, v in _sd.jump_lists(_items, _apps).items()}
klopt(_lists == {"own.desktop": ["two.txt", "one.txt"], "org.x.Other.desktop": ["one.txt"]},
      f"taskbar: each app has its own last files, the newest first, without the ones that are gone ({_lists})")

# B205: a delete from the desktop, and a pin, that did not work (the drive takes no more bytes: a file may have 0 of them).
_en = dict(_py, LC_ALL="en_US.UTF-8")


def _full_drive(*args):
    env = dict(os.environ, PATH=f"{NEP}:{PAD}", HOME=str(TMP / "thuis"), XDG_DATA_HOME=str(TMP / "data"),
               XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"), XDG_CACHE_HOME=str(TMP / "thuis" / ".cache"),
               XDG_STATE_HOME=str(TMP / "thuis" / ".local" / "state"), XDG_RUNTIME_DIR=str(TMP / "run-none"),
               PYTHONDONTWRITEBYTECODE="1", **_en)
    r = subprocess.run(["bash", "-c", 'trap "" XFSZ; ulimit -f 0; exec "$@"', "-", sys.executable, str(SCRIPT), *args],
                       capture_output=True, text=True, timeout=30, env=env, check=False)
    return r.returncode, json.loads(r.stdout or "{}")


(_bb / "old.txt").write_text("x")
_info205 = TMP / "data" / "Trash" / "info"
_before205 = set(_info205.iterdir())   # (an undone copy went there)
_code, uit = _full_drive("--naar-prullenbak", str(_bb / "foto.jpg"), str(_bb / "old.txt"))
klopt(_code == 1 and uit.get("kop") == "Could not delete" and str(uit.get("tekst")).startswith("'foto.jpg' did not work: ")
      and uit["tekst"].endswith(". And 1 more.") and "Errno" not in uit["tekst"] and (_bb / "foto.jpg").exists()
      and set(_info205.iterdir()) == _before205,
      f"B205: a delete from the desktop on a full drive says so; the files are still there, and nothing is left in the trash "
      f"({_code}, {uit})")
uit = json.loads(draai("--naar-prullenbak", str(_bb / "old.txt"), str(_bb / "was-gone.txt"), env_extra=_en) or "[]")
klopt(uit == {} and not (_bb / "old.txt").exists() and (TMP / "data" / "Trash" / "files" / "old.txt").exists(),
      f"B205: delete puts it in the trash; what is gone already is not an error ({str(uit)[:200]})")
# What gio refuses: a folder that came from a CD (read-only), and a desktop on another drive without a trash.
(_bb / "From a CD").mkdir()
(_bb / "From a CD" / "photo.jpg").write_text("x")
(_bb / "From a CD").chmod(0o555)
(_bb / "far.txt").write_text("x")
(TMP / "far").mkdir()
(TMP / "far" / "sitecustomize.py").write_text("""import errno, os
real = os.rename
def rename(a, b, **k):
    if os.path.basename(str(a)) == "far.txt":
        raise OSError(errno.EXDEV, os.strerror(errno.EXDEV), str(a), None, str(b))
    return real(a, b, **k)
os.rename = rename
""")
uit = json.loads(draai("--naar-prullenbak", str(_bb / "From a CD"), str(_bb / "far.txt"),
                       env_extra=dict(_en, PYTHONPATH=f"{TMP / 'far'}:{_en['PYTHONPATH']}")) or "{}")
klopt(not (_bb / "From a CD").exists() and (TMP / "data" / "Trash" / "files" / "From a CD" / "photo.jpg").exists(),
      f"B205: a read-only folder, from a CD, can be deleted from the desktop too ({uit})")
klopt((uit.get("kop"), uit.get("tekst")) == ("Could not delete", "'far.txt' did not work: something went wrong.")
      and (_bb / "far.txt").exists(), f"B205: a desktop on another drive without a trash: it says so, and nothing is lost ({uit})")
(_bb / "far.txt").unlink()
_code, uit = _full_drive("--vastzetten", "tr.desktop")
_code2, uit2 = _full_drive("--losmaken", json.loads(_favb.read_text())[0])
klopt((uit.get("kop"), uit2.get("kop")) == ("Could not pin to Start", "Could not unpin from Start") and uit.get("apps") and uit2.get("apps"),
      f"B205: a pin that could not be saved is not silent ({uit.get('kop')!r}, {uit2.get('kop')!r})")
klopt("kop" not in json.loads(draai("--vastzetten", "tr.desktop", env_extra=_en)) and "kop" not in json.loads(draai("--losmaken", "tr.desktop", env_extra=_en)),
      "B205: and one that worked says nothing")
# B128: a name that turns itself around has a mark in it in those messages too.
(_bb / _turned).write_text("x")
_drop128 = json.loads(draai("--naar-map", "kopieer", str(_bb / "Map"), f"/not/there/{_turned}", env_extra=_en) or "{}")
_del128 = _full_drive("--naar-prullenbak", str(_bb / _turned))[1]
klopt(_drop128.get("tekst") == f"'{_marked}' is no longer there." and str(_del128.get("tekst")).startswith(f"'{_marked}' did not work: "),
      f"B128: and what did not work on the desktop is said with that mark ({ascii(_drop128)}, {ascii(_del128)})")
(_bb / _turned).unlink()
with open(TMP / "elders" / "disk.img", "wb") as _f:   # B112: the disk of a virtual machine, mostly empty
    _f.write(b"x")
    _f.truncate(40 << 20)
draai("--naar-map", "kopieer", str(_bb), str(TMP / "elders" / "disk.img"), env_extra=_py)
_st112 = (_bb / "disk.img").stat()
klopt(_st112.st_size == 40 << 20 and _st112.st_blocks * 512 < 1 << 20,
      f"B112: a file with empty parts dropped on the desktop takes no more space there ({_st112})")
(_bb / "disk.img").unlink()
uit = json.loads(draai("--naar-map", "wis", str(_bb), str(_bb / "foto.jpg"), env_extra=_py) or "{}")
klopt("nieuw" not in uit and (_bb / "foto.jpg").exists(), "bureaublad: alleen kopieer of verplaats")

# The media card of the quick menu: what plays, read from the MPRIS players on the session bus (busctl, JSON).
# Firefox is paused, KDE's browser plug-in shows the same video again, Spotify plays, and one player has no title.
(NEP / "busctl").write_text(f"""#!{sys.executable}
import json, sys
args = sys.argv[1:]
open({str(LOG)!r}, "a").write("busctl " + " ".join(args) + "\\n")
def v(t, d):
    return {{"type": t, "data": d}}
spelers = {{
    "org.mpris.MediaPlayer2.firefox.instance_1": ("Paused", {{"xesam:title": v("s", "Een video")}}, "firefox", False),
    "org.mpris.MediaPlayer2.plasma-browser-integration": ("Paused", {{"xesam:title": v("s", "Een video")}}, "", False),
    "org.mpris.MediaPlayer2.spotify": ("Playing", {{"xesam:title": v("s", "Liedje"), "xesam:artist": v("as", ["A", "B"]),
        "mpris:artUrl": v("s", "https://i.scdn.co/image/ab"), "mpris:length": v("x", 200000000)}}, "spotify", True),
    "org.mpris.MediaPlayer2.leeg": ("Playing", {{}}, "", False),
}}
if "ListNames" in args:
    print(json.dumps(v("as", [["org.freedesktop.DBus", ":1.7", "org.kde.KWin"] + list(spelers)])))
elif "GetAll" in args:
    naam, interface = args[args.index("call") + 1], args[-1]
    status, meta, desktop, volgende = spelers[naam]
    if interface.endswith(".Player"):
        props = {{"PlaybackStatus": v("s", status), "Metadata": v("a{{sv}}", meta), "CanControl": v("b", True),
                  "CanGoNext": v("b", volgende), "CanGoPrevious": v("b", False)}}
    else:
        props = {{"Identity": v("s", naam.split(".")[3].title()), "DesktopEntry": v("s", desktop), "CanRaise": v("b", True)}}
    print(json.dumps(v("a{{sv}}", [props])))
""")
(NEP / "busctl").chmod(0o755)
(apps / "spotify.desktop").write_text("[Desktop Entry]\nType=Application\nName=Spotify\nIcon=spotify-client\n"
                                       "Exec=spotify\n")
s = json.loads(draai("--snel"))
m = s.get("media") or {}
klopt(m.get("naam") == "org.mpris.MediaPlayer2.spotify" and m.get("titel") == "Liedje" and m.get("artiest") == "A, B"
      and m.get("speelt") is True and m.get("app") == "Spotify" and m.get("icoon") == "spotify-client"
      and m.get("kunst") == "https://i.scdn.co/image/ab" and m.get("volgende") is True and m.get("vorige") is False
      and m.get("naar_voren") is True,
      f"media: the player that plays wins over a paused one; artists, cover, app name and icon from its .desktop ({m})")
LOG.write_text("")
s = json.loads(draai("--zet", "media", "PlayPause:org.mpris.MediaPlayer2.spotify"))
klopt("busctl --user --timeout=2 call org.mpris.MediaPlayer2.spotify /org/mpris/MediaPlayer2 "
      "org.mpris.MediaPlayer2.Player PlayPause" in logboek(), "media: play/pause goes to that player")
LOG.write_text("")
draai("--zet", "media", "Raise:org.mpris.MediaPlayer2.spotify")
klopt("org.mpris.MediaPlayer2.spotify /org/mpris/MediaPlayer2 org.mpris.MediaPlayer2 Raise" in logboek(),
      "media: 'bring forward' goes to the player itself (org.mpris.MediaPlayer2.Raise)")
LOG.write_text("")
draai("--zet", "media", "Quit:org.mpris.MediaPlayer2.spotify")
draai("--zet", "media", "PlayPause:org.kde.KWin")
draai("--zet", "media", "PlayPause:org.mpris.MediaPlayer2.x;rm -rf ~")
klopt(not any(r.endswith((" Quit", " PlayPause")) for r in logboek().splitlines()),
      "media: only play/pause, next, previous and raise, and only to an MPRIS player")
# Only Firefox (paused) and its double: one card, for Firefox.
(NEP / "busctl").write_text((NEP / "busctl").read_text().replace('"org.mpris.MediaPlayer2.spotify": ("Playing"',
                                                                 '"org.mpris.MediaPlayer2.spotify": ("Stopped"'))
m = json.loads(draai("--snel")).get("media") or {}
klopt(m.get("naam") == "org.mpris.MediaPlayer2.firefox.instance_1" and m.get("speelt") is False
      and m.get("artiest") == "" and m.get("app") == "Firefox",
      f"media: nothing plays: the paused player, not its double from the browser plug-in ({m})")
(NEP / "busctl").write_text("#!/usr/bin/bash\nexit 1\n")
klopt(json.loads(draai("--snel")).get("media") is None, "media: no session bus: no card")
s = json.loads(draai("--snel", env_extra={"BUGOS_SNEL_VOORBEELD": "1"}))
klopt((s.get("media") or {}).get("titel") == "Zomeravond", "media: the example status has a song (for pictures)")

# Brightness in the quick menu ("misschien scherm helderheid toevoegen", a desktop with one external monitor):
# PowerDevil's org.kde.ScreenBrightness lists every display that can change brightness, an external monitor over DDC/CI
# too. One slider (Windows 11): the built-in screen when there is one, else the first display. Without the service:
# the laptop backlight as before, and no slider at all on a desktop.
_helder = TMP / "helder.json"
(NEP / "busctl").write_text(f"""#!{sys.executable}
import json, sys
args = sys.argv[1:]
open({str(LOG)!r}, "a").write("busctl " + " ".join(args) + "\\n")
displays = json.load(open({str(_helder)!r}))
if displays is None:
    sys.exit(1)
def v(t, d):
    return {{"type": t, "data": d}}
if "get-property" in args and args[-1] == "DisplaysDBusNames":
    print(json.dumps(v("as", list(displays))))
elif "GetAll" in args:
    d = displays[args[args.index("call") + 2].rsplit("/", 1)[1]]
    print(json.dumps(v("a{{sv}}", [{{"Label": v("s", d[0]), "IsInternal": v("b", d[1]), "Brightness": v("i", d[2]),
                                     "MaxBrightness": v("i", d[3])}}])))
""")
(NEP / "busctl").chmod(0o755)
_helder.write_text(json.dumps({"display0": ["LG OLED", False, 70, 100]}))
s = json.loads(draai("--snel"))
klopt(s.get("helderheid") == 70, f"brightness: an external monitor over DDC/CI (PowerDevil) gives the slider ({s.get('helderheid')})")
LOG.write_text("")
draai("--zet", "helderheid", "40")
klopt("busctl --user --timeout=2 call org.kde.ScreenBrightness /org/kde/ScreenBrightness/display0 "
      "org.kde.ScreenBrightness.Display SetBrightness iu 40 1" in logboek() and "login1" not in logboek(),
      "brightness: the slider sets it through PowerDevil, without its own on-screen indicator")
LOG.write_text("")
draai("--zet", "helderheid", "0")
klopt("SetBrightness iu 5 1" in logboek(), "brightness: never below 5 %, so the screen does not go dark by accident")
_helder.write_text(json.dumps({"display0": ["LG OLED", False, 70, 100], "display1": ["Built-in", True, 120, 400]}))
LOG.write_text("")
s = json.loads(draai("--zet", "helderheid", "50"))
klopt(s.get("helderheid") == 30 and "/org/kde/ScreenBrightness/display1 org.kde.ScreenBrightness.Display "
      "SetBrightness iu 200 1" in logboek(),
      f"brightness: with a built-in screen and a monitor the one slider is the built-in screen's, like Windows 11 "
      f"({s.get('helderheid')})")
_helder.write_text(json.dumps({"display0": ["Monitor", False, 0, 0], "../x": ["Rare", False, 5, 10]}))
klopt(json.loads(draai("--snel")).get("helderheid") is None,
      "brightness: a display without a range or with a strange name gives no slider")
_helder.write_text("null")
klopt(json.loads(draai("--snel")).get("helderheid") is None,
      "brightness: no PowerDevil and no backlight (a desktop): no slider")
_bl = TMP / "sys" / "class" / "backlight" / "intel_backlight"
_bl.mkdir(parents=True)
(_bl / "brightness").write_text("300\n")
(_bl / "max_brightness").write_text("600\n")
klopt(json.loads(draai("--snel")).get("helderheid") == 50,
      "brightness: no PowerDevil on a laptop: the backlight as before")
shutil.rmtree(TMP / "sys" / "class" / "backlight")
(NEP / "busctl").write_text("#!/usr/bin/bash\nexit 1\n")

# The start menu keeps what it read from the .desktop files (~/.cache/bugos/startmenu-apps.json) and reads a file
# again only when it changed.
cache_apps = TMP / "cache-apps" / "applications"
cache_apps.mkdir(parents=True)
cache_env = {"XDG_DATA_HOME": str(TMP / "cache-apps"), "XDG_CACHE_HOME": str(TMP / "cache-c")}
cache_bestand = TMP / "cache-c" / "bugos" / "startmenu-apps.json"


def cache_app(naam: str, oud: float = 60) -> Path:
    pad = cache_apps / "cachetest.desktop"
    pad.write_text(f"[Desktop Entry]\nType=Application\nName={naam}\nCategories=Utility;\n")
    t = __import__("time").time() - oud
    os.utime(pad, (t, t))
    return pad


def cache_naam(env_extra: dict | None = None) -> str | None:
    apps_nu = json.loads(draai(env_extra={**cache_env, **(env_extra or {})}))["apps"]
    return next((a["naam"] for a in apps_nu if a["id"] == "cachetest.desktop"), None)


cache_pad = cache_app("Eerste")
zonder_cache = json.loads(draai(env_extra=cache_env))
klopt(cache_bestand.is_file() and str(cache_pad) in cache_bestand.read_text(),
      "app cache: written after the first run, with the .desktop file in it")
klopt(json.loads(draai(env_extra=cache_env)) == zonder_cache, "app cache: the second run gives exactly the same data")
# Change the cached name by hand: if the menu shows it, the cache is really used.
_c = json.loads(cache_bestand.read_text())
_c["bestanden"][str(cache_pad)][1]["naam"] = "Uit de cache"
cache_bestand.write_text(json.dumps(_c))
klopt(cache_naam() == "Uit de cache", "app cache: an unchanged file is not read again")
klopt(cache_naam({"LC_ALL": "en_US.UTF-8"}) == "Eerste", "app cache: another language reads every file again")
# B256: on a real computer the programs of BugOS have no date (ostree sets it to 0), so after an update Start kept what the
# older version had read of a Windows program or a web app. ostree writes down which version of the system runs.
_booted = TMP / "ostree-booted"
_booted.write_bytes(b"backing-root-device-inode\0%\x84\xdf\x04")
cache_naam({"BUGOS_OSTREE_BOOTED": str(_booted)})
cache_bestand.write_text(cache_bestand.read_text().replace("Eerste", "Uit de cache"))
_same_version = cache_naam({"BUGOS_OSTREE_BOOTED": str(_booted)})
_booted.write_bytes(b"backing-root-device-inode\0%\x99\xe0\x04")
klopt((_same_version, cache_naam({"BUGOS_OSTREE_BOOTED": str(_booted)})) == ("Uit de cache", "Eerste"),
      f"B256: app cache: after an update of BugOS every file is read again ({_same_version})")
cache_app("Tweede", oud=30)
klopt(cache_naam() == "Tweede", "app cache: a changed file is read again")
cache_app("Derde", oud=0)
klopt(cache_naam() == "Derde", "app cache: a file changed just now (same second) is read again")
cache_pad.unlink()
klopt(cache_naam() is None and str(cache_pad) not in cache_bestand.read_text(),
      "app cache: a removed app leaves the menu and the cache")
cache_bestand.write_text("{kapot")
cache_app("Vierde")
klopt(cache_naam() == "Vierde", "app cache: a broken cache file is ignored and rewritten")

# TryExec (Steam Big Picture): installing Steam does not touch the .desktop file, so the cache must check the
# TryExec target again. Hidden first, visible once the program is there, hidden again once it is gone: same cache.
try_exec_target = TMP / "try-exec-target" / "com.valvesoftware.Steam"
try_exec_desktop = cache_apps / "trytest.desktop"
try_exec_desktop.write_text("[Desktop Entry]\nType=Application\nName=Try test\nCategories=Game;\n"
                            f"Exec={try_exec_target}\nTryExec={try_exec_target}\n")
_t = __import__("time").time() - 60
os.utime(try_exec_desktop, (_t, _t))


def try_exec_shown() -> bool:
    return any(a["id"] == "trytest.desktop" for a in json.loads(draai(env_extra=cache_env))["apps"])


klopt(not try_exec_shown(), "app cache: an app whose TryExec program is missing stays hidden")
klopt(str(try_exec_desktop) in cache_bestand.read_text(), "app cache: the hidden TryExec app is in the cache")
try_exec_target.parent.mkdir(parents=True)
try_exec_target.write_text("#!/bin/sh\n")
try_exec_target.chmod(0o755)
klopt(try_exec_shown(), "app cache: the TryExec app appears once its program is installed (cache not thrown away)")
try_exec_target.unlink()
klopt(not try_exec_shown(), "app cache: the TryExec app hides again once its program is removed")

# ------------------------------------------------------------------------------------------------------------------
# 2026-12 quick menu: the sound output list (arrow next to the volume slider), more buttons, and edit mode (order).
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
import bugos_audio_devices as _ad  # noqa: E402
import bugos_quick_tiles as _qt  # noqa: E402


# The journal: systemd-cat takes the line on stdin (journalctl -t bugos-quickmenu).
JOURNAL = TMP / "journal.log"
(NEP / "systemd-cat").write_text(f"#!/usr/bin/bash\n{{ printf '%s: ' \"$*\"; cat; }} >> '{JOURNAL}'\n")
(NEP / "systemd-cat").chmod(0o755)


def journal() -> str:
    try:
        return JOURNAL.read_text()
    except OSError:
        return ""


def _dev(i: int, props: dict, routes: list) -> dict:
    return {"id": i, "type": "PipeWire:Interface:Device", "info": {"props": props, "params": {"Route": routes}}}


def _node(i: int, props: dict) -> dict:
    return {"id": i, "type": "PipeWire:Interface:Node", "info": {"props": props, "params": {}}}


# A desktop like the owner's: onboard analog (speakers), the graphics card's HDMI/DP audio with a monitor on port 1
# (its ELD gives the name) and nothing on port 2, a Bluetooth headset, and a USB headset. Plus the stream of a player
# that was moved to the USB headset by hand (pavucontrol), and PipeWire's dummy output.
_DUMP = [
    _dev(40, {"device.api": "alsa", "device.bus": "pci", "device.description": "Ryzen HD Audio Controller",
              "device.form-factor": "internal"},
         [{"index": 1, "direction": "Output", "device": 0, "name": "analog-output-speaker", "description": "Speakers",
           "available": "unknown", "info": [1, "port.type", "speaker"]}]),
    _dev(41, {"device.api": "alsa", "device.bus": "pci", "device.description": "Navi 48 HDMI/DP Audio Controller"},
         [{"index": 2, "direction": "Output", "device": 3, "name": "hdmi-output-0", "description": "HDMI / DisplayPort 1",
           "available": "yes", "info": [3, "port.type", "hdmi", "port.availability-group", "Legacy 1",
                                        "device.product.name", "LG ULTRAGEAR"]},
          {"index": 3, "direction": "Output", "device": 7, "name": "hdmi-output-1", "description": "HDMI / DisplayPort 2",
           "available": "no", "info": [1, "port.type", "hdmi"]}]),
    _dev(42, {"device.api": "bluez5", "device.bus": "bluetooth", "device.description": "WH-1000XM5",
              "device.form-factor": "headset"}, []),
    _dev(43, {"device.api": "alsa", "device.bus": "usb", "device.description": "Arctis 7",
              "device.form-factor": "headset"},
         [{"index": 0, "direction": "Output", "device": 0, "name": "analog-output", "description": "Analog Output",
           "available": "unknown", "info": [1, "port.type", "headset"]}]),
    _node(51, {"media.class": "Audio/Sink", "node.name": "alsa_output.pci-0000_0e_00.6.analog-stereo",
               "node.description": "Ryzen HD Audio Controller Analog Stereo", "device.id": 40, "card.profile.device": 0}),
    _node(58, {"media.class": "Audio/Sink", "node.name": "alsa_output.pci-0000_03_00.1.hdmi-stereo",
               "node.description": "Navi 48 HDMI/DP Audio Controller Digital Stereo (HDMI)", "device.id": 41,
               "card.profile.device": 3}),
    _node(59, {"media.class": "Audio/Sink", "node.name": "alsa_output.pci-0000_03_00.1.hdmi-stereo-extra1",
               "node.description": "Navi 48 HDMI/DP Audio Controller Digital Stereo (HDMI 2)", "device.id": 41,
               "card.profile.device": 7}),
    _node(77, {"media.class": "Audio/Sink", "node.name": "bluez_output.AC_80_0A_00_00_01.1",
               "node.description": "WH-1000XM5", "device.id": 42, "device.api": "bluez5"}),
    _node(80, {"media.class": "Audio/Sink", "node.name": "alsa_output.usb-SteelSeries_Arctis_7-00.analog-stereo",
               "node.description": "Arctis 7 Analog Stereo", "device.id": 43, "card.profile.device": 0}),
    _node(90, {"media.class": "Audio/Sink", "node.name": "auto_null", "node.description": "Dummy Output"}),
    _node(63, {"media.class": "Stream/Output/Audio", "node.name": "Firefox", "application.name": "Firefox"}),
    _node(64, {"media.class": "Stream/Output/Audio", "node.name": "spotify"}),
    _node(70, {"media.class": "Audio/Source", "node.name": "alsa_input.pci-0000_0e_00.6.analog-stereo"}),
    {"id": 37, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"},
     "metadata": [{"subject": 0, "key": "default.audio.sink", "type": "Spa:String:JSON",
                   "value": {"name": "alsa_output.pci-0000_0e_00.6.analog-stereo"}},
                  {"subject": 0, "key": "default.configured.audio.sink", "type": "Spa:String:JSON",
                   "value": "{ \"name\": \"alsa_output.pci-0000_0e_00.6.analog-stereo\" }"},
                  {"subject": 63, "key": "target.object", "type": "Spa:Id", "value": "80"},
                  {"subject": 63, "key": "target.node", "type": "Spa:Id", "value": "80"},
                  {"subject": 70, "key": "target.object", "type": "Spa:Id", "value": "1"}]},
]
_outputs = _ad.read_outputs(_DUMP)
_by_id = {o["id"]: o for o in _outputs}
klopt(sorted(_by_id) == [51, 58, 77, 80],
      f"sound outputs: speakers, the HDMI monitor, the Bluetooth and USB headsets; not an HDMI port without a screen, "
      f"not the dummy ({sorted(_by_id)})")
klopt(_by_id[51]["name"] == "Speakers" and _by_id[51]["detail"] == "Ryzen HD Audio Controller" and _by_id[51]["default"]
      and _by_id[51]["icon"] == "audio-speakers",
      f"sound outputs: the speakers by their port name with the sound card under it, marked as default ({_by_id[51]})")
klopt(_by_id[58]["name"] == "LG ULTRAGEAR" and _by_id[58]["kind"] == "screen" and _by_id[58]["icon"] == "video-display"
      and _by_id[58]["detail"] == "HDMI / DisplayPort 1",
      f"sound outputs: HDMI by the monitor's own name (ELD), with a screen icon ({_by_id[58]})")
klopt(_by_id[77]["kind"] == "bluetooth" and _by_id[77]["name"] == "WH-1000XM5" and _by_id[77]["icon"] == "audio-headset-bluetooth",
      f"sound outputs: the Bluetooth headset by its name ({_by_id[77]})")
klopt(_by_id[80]["name"] == "Arctis 7" and _by_id[80]["kind"] == "headset" and _by_id[80]["icon"] == "audio-headset",
      f"sound outputs: the USB headset by its name with a headset icon ({_by_id[80]})")
klopt(not any(o["default"] for o in _outputs if o["id"] != 51), "sound outputs: only one default")
klopt(_ad.stream_targets(_DUMP) == [63],
      f"sound outputs: the stream that was moved by hand is found (not a microphone target) ({_ad.stream_targets(_DUMP)})")
_d59 = [dict(o) for o in _DUMP]
_d59[-1] = dict(_d59[-1], metadata=[{"subject": 0, "key": "default.audio.sink",
                                      "value": {"name": "alsa_output.pci-0000_03_00.1.hdmi-stereo-extra1"}}])
klopt(59 in {o["id"] for o in _ad.read_outputs(_d59)},
      "sound outputs: an HDMI port without a screen stays in the list while it is the default (like Settings, U496)")
klopt(_ad.read_outputs(_ad.parse_dump("not json")) == [] and _ad.read_outputs(_ad.parse_dump("{}")) == [],
      "sound outputs: broken pw-dump output gives an empty list (the arrow stays hidden)")

# Through bugos-start-data: --snel lists them, --zet output switches with wpctl and frees the hand-moved stream.
(TMP / "pw-dump.json").write_text(json.dumps(_DUMP))
(NEP / "pw-dump").write_text(f"#!/usr/bin/bash\ncat '{TMP / 'pw-dump.json'}'\n")
(NEP / "pw-dump").chmod(0o755)
nep("wpctl", "Volume: 0.40")
nep("pw-metadata")
# B629: another program can give a name with a byte that is not UTF-8 as well. That took the whole quick menu with it.
(TMP / "pw-dump.json").write_bytes(json.dumps(_DUMP, ensure_ascii=False).replace("WH-1000XM5", "WH\udce9").encode("utf-8", "surrogateescape"))
s = json.loads(draai("--snel") or "{}")
klopt(s.get("volume") == 40 and [o["name"] for o in s.get("outputs", [])][2:] == ["WH\ufffd", "Arctis 7"],
      f"B629: --snel: a sound device whose name has such a byte ({s and (s['volume'], [o['name'] for o in s['outputs']])})")
(TMP / "pw-dump.json").write_text(json.dumps(_DUMP))
LOG.write_text("")
s = json.loads(draai("--snel"))
klopt([o["id"] for o in s["outputs"]] == [51, 58, 77, 80] and s["outputs"][0]["default"] is True,
      f"--snel: the sound outputs for the list next to the volume slider ({[o['id'] for o in s['outputs']]})")
LOG.write_text("")
s = json.loads(draai("--zet", "output", "58"))
_log = logboek()
klopt("wpctl set-default 58" in _log and "pw-metadata -n default -d 63 target.object" in _log
      and "pw-metadata -n default -d 63 target.node" in _log and "-d 64" not in _log and "-d 70" not in _log,
      f"--zet output 58: wpctl set-default, and the stream moved by hand follows too ({_log.splitlines()})")
klopt("error" not in s, "--zet output: no error line when it worked")
LOG.write_text("")
s = json.loads(draai("--zet", "output", "59"))
klopt("set-default" not in logboek() and s.get("error") == "Dit geluidsapparaat is er niet meer.",
      f"--zet output: an output that is not in the list (HDMI without screen) is refused with a short message ({s.get('error')!r})")
klopt("bugos-quickmenu" in journal() and "'59' is not an output" in journal(),
      f"--zet output: the reason goes to the journal, not on screen ({journal().splitlines()[-1:]})")
s = json.loads(draai("--zet", "output", "58; rm -rf ~"))
klopt("set-default" not in logboek(), "--zet output: only a number")

# Edit mode: the pinned buttons and their order in snelmenu.json; an old file (only 'verborgen') is migrated.
_tiles_file = TMP / "thuis" / ".config" / "bugos" / "snelmenu.json"
_tiles_file.write_text(json.dumps({"verborgen": ["spel", "nachtlicht"]}))
s = json.loads(draai("--snel"))
klopt(s["tiles"] == ["wifi", "bluetooth", "niet_storen", "donker"] and s["verborgen"] == ["nachtlicht", "spel"],
      f"tiles: an old file with only 'verborgen' becomes the standard buttons minus those ({s['tiles']})")
s = json.loads(draai("--zet", "tiles", "spel,airplane,wifi,../x,wifi,rm -rf"))
_saved = json.loads(_tiles_file.read_text())
klopt(s["tiles"] == ["spel", "airplane", "wifi"] and _saved["tiles"] == ["spel", "airplane", "wifi"]
      and _saved["verborgen"] == ["bluetooth", "niet_storen", "nachtlicht", "donker"],
      f"tiles: the new order is kept (only known buttons, each once), and 'verborgen' for an older BugOS ({_saved})")
s = json.loads(draai("--zet", "verborgen", "spel"))
klopt(s["tiles"] == ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "airplane"],
      f"tiles: the old '--zet verborgen' still works and keeps an added button ({s['tiles']})")
s = json.loads(draai("--zet", "tiles", ""))
klopt(s["tiles"] == [] and s["verborgen"] == list(_qt.LEGACY_ORDER), "tiles: everything unpinned is a valid choice")
_tiles_file.unlink()
klopt(json.loads(draai("--snel"))["tiles"] == list(_qt.DEFAULT_TILES), "tiles: no file: the standard buttons")
# Edit mode sends a burst of saves (each Ctrl+arrow step or drop is its own process): they share no temporary file,
# every save succeeds and the file stays whole (it used to come out as broken JSON, and the layout was reset).
_burst_code = (
    "import sys; from pathlib import Path\n"
    f"sys.path.insert(0, {str(ROOT / 'system_files/usr/lib/bugos/python')!r})\n"
    "import bugos_quick_tiles as q\n"
    "p = Path(sys.argv[1]); n = int(sys.argv[2])\n"
    "order = ['wifi', 'bluetooth', 'airplane', 'spel'] if n % 2 else ['spel', 'airplane', 'bluetooth', 'wifi']\n"
    "bad = sum(1 for _ in range(40) if not q.write_pinned(p, order))\n"
    "bad += sum(1 for _ in range(10) if not q.update_pinned(p, lambda cur: q.pinned_from_hidden(cur, 'donker')))\n"
    "print(bad)\n")
_burst_bad, _burst_broken = 0, 0
for _round in range(6):
    _procs = [subprocess.Popen([sys.executable, "-c", _burst_code, str(_tiles_file), str(_n)], stdout=subprocess.PIPE,
                               text=True) for _n in range(4)]
    _burst_bad += sum(int(_proc.communicate(timeout=60)[0].strip() or 99) for _proc in _procs)
    try:
        _saved = json.loads(_tiles_file.read_text())
        _burst_broken += 0 if isinstance(_saved.get("tiles"), list) and len(_saved["tiles"]) >= 4 else 1
    except ValueError:
        _burst_broken += 1
_leftovers = [x.name for x in _tiles_file.parent.iterdir() if x.name.endswith(".tmp")]
klopt(_burst_bad == 0 and _burst_broken == 0 and not _leftovers,
      f"tiles: four processes saving at once: every save works, the file is whole, no temporary files left "
      f"({_burst_bad} failed, {_burst_broken} broken, {_leftovers})")
_tiles_file.unlink()

# The added buttons: each is null (not offered) when the computer cannot do it.
_rfkill = TMP / "sys" / "class" / "rfkill"
for _i, (_kind, _soft) in enumerate((("wlan", "1"), ("bluetooth", "1"))):
    (_rfkill / f"rfkill{_i}").mkdir(parents=True, exist_ok=True)
    (_rfkill / f"rfkill{_i}" / "type").write_text(_kind + "\n")
    (_rfkill / f"rfkill{_i}" / "soft").write_text(_soft + "\n")
    (_rfkill / f"rfkill{_i}" / "hard").write_text("0\n")
nep("wpctl", "Volume: 0.40 [MUTED]")
nep("busctl", 's "performance"')
s = json.loads(draai("--snel"))
klopt(s["airplane"] is True, f"airplane mode: on when every radio is switched off (rfkill) ({s['airplane']})")
klopt(s["mic_mute"] is True, f"mute mic: the default microphone is muted (wpctl) ({s['mic_mute']})")
klopt(s["power_mode"] == "performance", f"power mode: read from power-profiles-daemon / tuned-ppd on D-Bus ({s['power_mode']})")
(_rfkill / "rfkill1" / "soft").write_text("0\n")
klopt(json.loads(draai("--snel"))["airplane"] is False, "airplane mode: off when a radio is still on")
shutil.rmtree(_rfkill)
for _name in ("pw-dump", "wpctl", "busctl"):
    (NEP / _name).unlink()
(NEP / "busctl").write_text("#!/usr/bin/bash\nexit 1\n")
(NEP / "busctl").chmod(0o755)
s = json.loads(draai("--snel"))
klopt(s["airplane"] is None and s["outputs"] == [] and s["power_mode"] is None and s["energy_saver"] is None
      and s["keyboard"] is None and s["project"] is None and s["vpn"] is None,
      "added buttons: no radios, no PipeWire, no power profiles, one keyboard layout, one screen, no VPN: none offered")
LOG.write_text("")
nep("rfkill")
_air_run = TMP / "air-run"
_air_run.mkdir(exist_ok=True)
_air_env = {"XDG_RUNTIME_DIR": str(_air_run)}
draai("--zet", "airplane", "aan", env_extra=_air_env)
draai("--zet", "airplane", "uit", env_extra=_air_env)
klopt("rfkill block all" in logboek() and "rfkill unblock all" in logboek(),
      "airplane mode: every radio at once with rfkill (NetworkManager and BlueZ follow); nothing was on: all back on")


def _radio(i: int, kind: str, name: str, soft: str) -> None:
    (_rfkill / f"rfkill{i}").mkdir(parents=True, exist_ok=True)
    for _file, _value in (("type", kind), ("name", name), ("soft", soft), ("hard", "0"), ("index", str(i))):
        (_rfkill / f"rfkill{i}" / _file).write_text(_value + "\n")


# Wi-Fi on, Bluetooth switched off before airplane mode: turning airplane mode off gives back Wi-Fi only. (rfkill
# unblock all switched Bluetooth on as well, and BlueZ powered it on by itself, AutoEnable.)
_radio(0, "wlan", "phy0", "0")
_radio(1, "bluetooth", "hci0", "1")
LOG.write_text("")
draai("--zet", "airplane", "aan", env_extra=_air_env)
_radio(0, "wlan", "phy0", "1")   # what rfkill block all did
draai("--zet", "airplane", "uit", env_extra=_air_env)
_rfkill_calls = [x for x in logboek().splitlines() if x.startswith("rfkill")]
klopt(_rfkill_calls == ["rfkill block all", "rfkill unblock wlan"],
      f"airplane mode: off again gives back only the radios that were on (Wi-Fi, not Bluetooth) ({_rfkill_calls})")
# Bluetooth's switch on but the adapter powered off in BlueZ (switched off in Settings): it stays off too.
_radio(0, "wlan", "phy0", "0")
_radio(1, "bluetooth", "hci0", "0")
(TMP / "sys" / "class" / "bluetooth" / "hci0").mkdir(parents=True, exist_ok=True)
bluez(False)
LOG.write_text("")
draai("--zet", "airplane", "aan", env_extra=_air_env)
_radio(0, "wlan", "phy0", "1")
_radio(1, "bluetooth", "hci0", "1")
draai("--zet", "airplane", "uit", env_extra=_air_env)
klopt("rfkill unblock wlan" in logboek() and "unblock bluetooth" not in logboek() and "unblock all" not in logboek(),
      f"airplane mode: Bluetooth that was off in BlueZ stays off afterwards ({logboek().splitlines()})")
# Both on before: both come back.
_radio(0, "wlan", "phy0", "0")
_radio(1, "bluetooth", "hci0", "0")
bluez(True)
LOG.write_text("")
draai("--zet", "airplane", "aan", env_extra=_air_env)
_radio(0, "wlan", "phy0", "1")
_radio(1, "bluetooth", "hci0", "1")
draai("--zet", "airplane", "aan", env_extra=_air_env)   # a second click while it is on keeps what was saved
draai("--zet", "airplane", "uit", env_extra=_air_env)
klopt("rfkill unblock wlan" in logboek() and "rfkill unblock bluetooth" in logboek(),
      f"airplane mode: Wi-Fi and Bluetooth that were both on both come back ({logboek().splitlines()})")
shutil.rmtree(_rfkill)
shutil.rmtree(TMP / "sys" / "class" / "bluetooth")
# rfkill fails: a short message, and its error output in the journal.
(NEP / "rfkill").write_text("#!/usr/bin/bash\necho 'rfkill: cannot open /dev/rfkill: Permission denied' >&2\nexit 1\n")
JOURNAL.write_text("")
s = json.loads(draai("--zet", "airplane", "aan", env_extra=_air_env))
klopt(s.get("error") == "Vliegtuigstand werkt niet op deze computer."
      and "-t bugos-quickmenu" in journal() and "rfkill block all exited with 1" in journal()
      and "cannot open /dev/rfkill: Permission denied" in journal(),
      f"airplane mode: a failing rfkill leaves its error in the journal ({journal().strip()!r})")
# Power mode refused (polkit): the reason in the journal.
(NEP / "busctl").write_text("#!/usr/bin/bash\necho 'Failed to set property ActiveProfile: Access denied' >&2\nexit 1\n")
JOURNAL.write_text("")
s = json.loads(draai("--zet", "power_mode", "performance"))
klopt(s.get("error") and "power mode: busctl --system set-property" in journal() and "Access denied" in journal(),
      f"power mode: a refusal shows a short message, the details go to the journal ({journal().strip()!r})")
LOG.write_text("")
nep("busctl")
draai("--zet", "power_mode", "power-saver")
draai("--zet", "power_mode", "turbo")
klopt("busctl --system set-property net.hadess.PowerProfiles /net/hadess/PowerProfiles net.hadess.PowerProfiles "
      "ActiveProfile s power-saver" in logboek() and "turbo" not in logboek(),
      "power mode: set on D-Bus (works with tuned-ppd, which has no powerprofilesctl); an unknown mode is refused")
LOG.write_text("")
draai("--zet", "energy_saver", "aan")
draai("--zet", "energy_saver", "uit")
klopt("ActiveProfile s power-saver" in logboek() and "ActiveProfile s balanced" in logboek(),
      "energy saver: the power-saver profile on, back to balanced off")
LOG.write_text("")
nep("wpctl")
draai("--zet", "mic_mute", "aan")
klopt("wpctl set-mute @DEFAULT_AUDIO_SOURCE@ 1" in logboek(), "mute mic: the default microphone (wpctl)")

# Keep awake: a user service that holds the inhibitor, so it lasts after the menu closes.
_run = TMP / "run"
(_run / "systemd" / "private").mkdir(parents=True, exist_ok=True)
_awake_env = {"XDG_RUNTIME_DIR": str(_run)}
# A real transient unit: systemd-run fails while one with that name is loaded; systemctl reads and stops it.
_unit = TMP / "keep-awake-unit"
(NEP / "systemd-run").write_text("#!/usr/bin/bash\n"
                                 f"printf '%s\\n' \"systemd-run $*\" >> '{LOG}'\n"
                                 f"if [ -e '{_unit}' ]; then echo 'Failed to start transient service unit: Unit "
                                 f"bugos-keep-awake.service was already loaded or has a fragment file.' >&2; exit 1; fi\n"
                                 f"touch '{_unit}'\n")
(NEP / "systemd-run").chmod(0o755)
nep("kde-inhibit")
(NEP / "systemctl").write_text("#!/usr/bin/bash\n"
                               f"printf '%s\\n' \"systemctl $*\" >> '{LOG}'\n"
                               "case \"$*\" in\n"
                               f"  *is-active*) [ -e '{_unit}' ] && echo active || {{ echo inactive; exit 3; }} ;;\n"
                               f"  *stop*) rm -f '{_unit}' ;;\nesac\n")
(NEP / "systemctl").chmod(0o755)
LOG.write_text("")
s = json.loads(draai("--zet", "keep_awake", "aan", env_extra=_awake_env))
klopt("systemd-run --user --collect --quiet --unit=bugos-keep-awake --description=Keep awake -- "
      "kde-inhibit --power --screenSaver sleep infinity" in logboek() and s["keep_awake"] is True,
      f"keep awake: a user service holds kde-inhibit (no sleep, no screen off) ({logboek().splitlines()[:1]})")
# A second click before the menu has the new state sends 'aan' again: it is already awake, no error.
LOG.write_text("")
s = json.loads(draai("--zet", "keep_awake", "aan", env_extra=_awake_env))
klopt("error" not in s and s["keep_awake"] is True and "systemd-run" not in logboek(),
      f"keep awake: 'on' while it is already on is fine, not 'Couldn't keep this PC awake.' ({s.get('error')!r})")
LOG.write_text("")
draai("--zet", "keep_awake", "uit", env_extra=_awake_env)
klopt("systemctl --user stop bugos-keep-awake.service" in logboek(), "keep awake: off stops the service")
LOG.write_text("")
s = json.loads(draai("--zet", "keep_awake", "uit", env_extra=_awake_env))
klopt("error" not in s and "stop" not in logboek(), "keep awake: 'off' while it is off does nothing")
klopt(json.loads(draai("--snel"))["keep_awake"] is None, "keep awake: not offered without a user systemd")
# B268: without kde-inhibit it is systemd-inhibit, for idle only: a block on 'sleep' also refuses closing the laptop.
(NEP / "kde-inhibit").unlink()
nep("systemd-inhibit")
if not shutil.which("kde-inhibit", path=os.pathsep.join([str(NEP), schoon_pad()])):
    LOG.write_text("")
    draai("--zet", "keep_awake", "aan", env_extra=_awake_env)
    klopt(" -- systemd-inhibit --what=idle --who=BugOS --why=Keep awake --mode=block sleep infinity" in logboek(),
          f"keep awake: without kde-inhibit it blocks idle, not a sleep that you ask for ({logboek().splitlines()[:1]})")
    draai("--zet", "keep_awake", "uit", env_extra=_awake_env)
nep("kde-inhibit")

# Keyboard layout, Project, VPN and hotspot through their own programs.
(NEP / "gdbus").write_text("#!/usr/bin/bash\n"
                           f"printf '%s\\n' \"gdbus $*\" >> '{LOG}'\n"
                           "case \"$*\" in *getLayoutsList*) echo \"([('us', '', 'English (US)'), ('nl', '', 'Dutch')],)\" ;;"
                           " *getLayout*) echo '(uint32 1,)' ;; esac\n")
(NEP / "gdbus").chmod(0o755)
_ks = {"outputs": [
    {"id": 1, "name": "DP-1", "connected": True, "enabled": True, "priority": 1, "pos": {"x": 0, "y": 0},
     "size": {"width": 5120, "height": 2160}, "scale": 1.25, "rotation": 1, "replicationSource": 0},
    {"id": 2, "name": "HDMI-A-1", "connected": True, "enabled": True, "priority": 2, "pos": {"x": 4096, "y": 0},
     "size": {"width": 1920, "height": 1080}, "scale": 1, "rotation": 1, "replicationSource": 0},
    {"id": 3, "name": "DP-2", "connected": False, "enabled": False}]}
nep("kscreen-doctor", json.dumps(_ks))
(NEP / "nmcli").write_text("#!/usr/bin/bash\n"
                           f"printf '%s\\n' \"nmcli $*\" >> '{LOG}'\n"
                           "case \"$*\" in\n"
                           # B628: nmcli puts a '\\' before every ':' and '\\' in a value, with -t and with -g (this is what 1.56 gives)
                           "  *NAME,UUID,TYPE,ACTIVE*) printf '%s\\n' Home:1111-aaaa:802-11-wireless:no 'Office\\: Amsterdam:2222-bbbb:vpn:yes' "
                           "Hotspot:3333-cccc:802-11-wireless:yes wg0:4444-dddd:wireguard:no 'Work\\\\:5555-eeee:vpn:no' ;;\n"
                           "  *NAME,TYPE*) printf '%s\\n' lo:loopback 'Jan\\: 5\\\\GHz\\\\:802-11-wireless' ;;\n"
                           "  *802-11-wireless.mode*) echo ap ;;\n"
                           "  *ssid*) printf '%s\\n' ' a\\:b\\\\c ' ' abc\\:de\\\\fgh' ;;\n"
                           "  *TYPE,STATE*) printf 'wifi:connected\\n' ;;\n"
                           "  *) echo enabled ;;\nesac\n")
(NEP / "nmcli").chmod(0o755)
s = json.loads(draai("--snel"))
klopt(s["keyboard"] == {"current": 1, "layouts": [
          {"index": 0, "short": "us", "display": "", "name": "English (US)", "label": "US"},
          {"index": 1, "short": "nl", "display": "", "name": "Dutch", "label": "NL"}]},
      f"keyboard layout: the layouts and the current one from KWin (org.kde.KeyboardLayouts) ({s['keyboard']})")
klopt(s["project"] == {"mode": "extend", "screens": 2}, f"Project: two screens side by side is Extend ({s['project']})")
klopt(s["vpn"] == {"connections": [{"id": "2222-bbbb", "name": "Office: Amsterdam", "active": True},
                                   {"id": "4444-dddd", "name": "wg0", "active": False},
                                   {"id": "5555-eeee", "name": "Work\\", "active": False}]},
      f"VPN: NetworkManager's VPN and WireGuard connections, which one is on ({s['vpn']})")
klopt(s["hotspot"] is True and s["hotspot_info"]["ssid"] == " a:b\\c " and s["hotspot_info"]["password"] == " abc:de\\fgh",
      f"hotspot: an active Wi-Fi connection in AP mode, with its network name and password ({s.get('hotspot_info')})")
klopt(s["wifi_naam"] == "Jan: 5\\GHz\\", f"B628: the name of the Wi-Fi as it is ({s['wifi_naam']})")
LOG.write_text("")
draai("--zet", "keyboard", "0")
draai("--zet", "keyboard", "0; reboot")
klopt("org.kde.KeyboardLayouts.setLayout 0" in logboek() and "reboot" not in logboek(),
      "keyboard layout: setLayout with the number of the layout (nothing else)")
LOG.write_text("")
draai("--zet", "project", "duplicate")
klopt("kscreen-doctor output.DP-1.enable output.HDMI-A-1.enable output.HDMI-A-1.mirror.DP-1" in logboek(),
      f"Project: Duplicate mirrors the second screen onto the main one ({logboek().splitlines()[-1:]})")
LOG.write_text("")
draai("--zet", "vpn", "2222-bbbb")
draai("--zet", "vpn", "4444-dddd")
draai("--zet", "vpn", "9999-zzzz")
klopt("nmcli connection down 2222-bbbb" in logboek() and "nmcli connection up 4444-dddd" in logboek()
      and "9999" not in logboek().replace("NAME,UUID", ""),
      "VPN: a click disconnects the active one or connects another; an unknown id is refused")
LOG.write_text("")
draai("--zet", "hotspot", "uit")
klopt("nmcli connection down 3333-cccc" in logboek(), "hotspot: off takes the AP connection down")


def _network(devices: str, route_dev: str | None, radio: str = "enabled", hotspot_fails: bool = False) -> None:
    """A fake NetworkManager (nmcli) with these devices, and `ip` with a default route over route_dev."""
    (NEP / "nmcli").write_text("#!/usr/bin/bash\n"
                               f"printf '%s\\n' \"nmcli $*\" >> '{LOG}'\n"
                               "case \"$*\" in\n"
                               + ("  *hotspot*) echo 'Error: device does not support AP mode' >&2; exit 4 ;;\n"
                                  if hotspot_fails else "")
                               + f"  *DEVICE,TYPE,STATE*) printf '{devices}' ;;\n"
                               "  *TYPE,STATE*) printf 'wifi:connected\\n' ;;\n  *NAME,UUID*) ;;\n"
                               f"  *WIFI*) echo {radio} ;;\n  *) echo enabled ;;\nesac\n")
    (NEP / "nmcli").chmod(0o755)
    route = json.dumps([{"dst": "default", "gateway": "192.168.1.1", "dev": route_dev, "metric": 100}]) \
        if route_dev else "[]"
    nep("ip", route)


# The PC's internet is over its only Wi-Fi adapter: a hotspot would take that adapter and drop the PC's own Wi-Fi.
_network("wlp4s0:wifi:connected\\nlo:loopback:connected (externally)\\n", "wlp4s0")
LOG.write_text("")
s = json.loads(draai("--zet", "hotspot", "aan"))
klopt("device wifi hotspot" not in logboek() and s.get("error") == "Verbind met een kabel om internet te delen.",
      f"hotspot: not over the Wi-Fi adapter that carries the internet; a short message instead ({s.get('error')!r})")
# Internet over a cable, the Wi-Fi adapter free: the hotspot goes on that adapter, by name.
_network("enp5s0:ethernet:connected\\nwlp4s0:wifi:disconnected\\n", "enp5s0")
LOG.write_text("")
s = json.loads(draai("--zet", "hotspot", "aan"))
klopt("nmcli device wifi hotspot ifname wlp4s0" in logboek() and "error" not in s,
      f"hotspot: with internet over a cable it starts on the free Wi-Fi adapter ({logboek().splitlines()[-1:]})")
# Two Wi-Fi adapters, internet over the first: the second one shares it.
_network("wlp4s0:wifi:connected\\nwlx00c0ca:wifi:disconnected\\n", "wlp4s0")
LOG.write_text("")
draai("--zet", "hotspot", "aan")
klopt("nmcli device wifi hotspot ifname wlx00c0ca" in logboek(),
      "hotspot: with a second Wi-Fi adapter, that one shares the first one's internet")
# Wi-Fi radio off: say so, instead of blaming the adapter.
_network("enp5s0:ethernet:connected\\nwlp4s0:wifi:unavailable\\n", "enp5s0", radio="disabled")
LOG.write_text("")
s = json.loads(draai("--zet", "hotspot", "aan"))
klopt("device wifi hotspot" not in logboek() and s.get("error") == "Zet eerst wifi aan.",
      f"hotspot: with Wi-Fi off, 'Turn on Wi-Fi first.' ({s.get('error')!r})")
# No internet at all.
_network("wlp4s0:wifi:disconnected\\n", None)
s = json.loads(draai("--zet", "hotspot", "aan"))
klopt(s.get("error") == "Er is geen internetverbinding om te delen.",
      f"hotspot: without internet there is nothing to share ({s.get('error')!r})")
# An adapter without AP mode: a short message, NetworkManager's reason in the journal.
_network("enp5s0:ethernet:connected\\nwlp4s0:wifi:disconnected\\n", "enp5s0", hotspot_fails=True)
JOURNAL.write_text("")
s = json.loads(draai("--zet", "hotspot", "aan"))
klopt(s["hotspot"] is False and "hotspot" in s.get("error", "").lower() and "does not support AP mode" in journal(),
      f"hotspot: an adapter without AP mode gives a short message, the reason goes to the journal ({s.get('error')!r})")
(NEP / "ip").unlink()
(NEP / "kscreen-doctor").write_text("#!/usr/bin/bash\n"
                                    f"case \"$*\" in -j) printf '%s' '{json.dumps(_ks)}' ;;"
                                    " *) echo 'kscreen-doctor: output HDMI-A-1 cannot be mirrored' >&2; exit 1 ;; esac\n")
JOURNAL.write_text("")
s = json.loads(draai("--zet", "project", "duplicate"))
klopt(s.get("error") and "Project: kscreen-doctor output.DP-1.enable" in journal() and "cannot be mirrored" in journal(),
      f"Project: a kscreen-doctor error leaves its message in the journal ({journal().strip()!r})")
for _name in ("gdbus", "kscreen-doctor", "nmcli", "busctl", "systemctl", "systemd-run", "kde-inhibit", "rfkill"):
    (NEP / _name).unlink(missing_ok=True)

# Project: the kscreen-doctor arguments for each Win+P choice.
_s2 = _qt.connected_outputs(json.dumps(_ks))
klopt([x["name"] for x in _s2] == ["DP-1", "HDMI-A-1"] and _s2[0]["width"] == 4096,
      f"Project: the connected screens, main one first, with their logical width ({_s2})")
klopt(_qt.project_args(_s2, "pc") == ["output.DP-1.enable", "output.HDMI-A-1.disable",
                                      "output.DP-1.priority.100", "output.HDMI-A-1.priority.2"]
      and _qt.project_args(_s2, "second") == ["output.HDMI-A-1.enable", "output.HDMI-A-1.mirror.none", "output.DP-1.disable",
                                              "output.DP-1.priority.1", "output.HDMI-A-1.priority.100"],
      "Project: PC screen only and Second screen only")
_same_place = [dict(x, x=0, y=0, mirror=0) for x in _s2]
klopt(_qt.project_mode(_same_place) == "duplicate" and _qt.project_args(_same_place, "extend")[-3:]
      == ["output.HDMI-A-1.position.4096,0", "output.DP-1.priority.100", "output.HDMI-A-1.priority.100"],
      f"Project: from Duplicate, Extend puts the second screen to the right of the main one ({_qt.project_args(_same_place, 'extend')})")
klopt(_qt.project_mode([dict(_s2[0], enabled=False), _s2[1]]) == "second" and _qt.project_mode(_s2[:1]) is None
      and _qt.project_args(_s2, "rm") == [],
      "Project: second screen only is recognised; one screen offers nothing; an unknown mode does nothing")
# After 'Second screen only' libkscreen numbers only the enabled screens again: the disabled PC screen keeps
# priority 1 and the second screen gets priority 1 too. The PC screen is still the disabled one, in either id order.
for _ids in ((1, 2), (2, 1)):
    _tie = {"outputs": [
        {"id": _ids[0], "name": "DP-1", "connected": True, "enabled": False, "priority": 1, "pos": {"x": 0, "y": 0},
         "size": {"width": 5120, "height": 2160}, "scale": 1.25},
        {"id": _ids[1], "name": "HDMI-A-1", "connected": True, "enabled": True, "priority": 1, "pos": {"x": 0, "y": 0},
         "size": {"width": 1920, "height": 1080}, "scale": 1}]}
    _tie["outputs"].sort(key=lambda o: o["id"])   # kscreen-doctor lists them by id
    _tied = _qt.connected_outputs(json.dumps(_tie))
    klopt([x["name"] for x in _tied] == ["DP-1", "HDMI-A-1"] and _qt.project_mode(_tied) == "second"
          and _qt.project_args(_tied, "pc") == ["output.DP-1.enable", "output.HDMI-A-1.disable",
                                                "output.DP-1.priority.100", "output.HDMI-A-1.priority.2"],
          f"Project: after Second screen only it still reads 'Second screen only', and PC screen only goes back to "
          f"DP-1 (ids {_ids}) ({[x['name'] for x in _tied]}, {_qt.project_mode(_tied)})")

# B207: KWin counts from 0 until the screens are changed for the first time, and the main screen stays the main one.
sys.path.insert(0, str(ROOT / "tools"))
import fake_kscreen  # noqa: E402

_new = fake_kscreen.Screens([fake_kscreen.output(1, "HDMI-A-1", 1, x=1920), fake_kscreen.output(2, "eDP-1", 0)])
klopt([x["name"] for x in _qt.connected_outputs(_new.json())] == ["eDP-1", "HDMI-A-1"],
      f"Project: B207: screens that were never changed (0 and 1): the one with 0 is the PC screen "
      f"({[x['name'] for x in _qt.connected_outputs(_new.json())]})")
_moved = fake_kscreen.main_screen_moves(lambda text, mode: _qt.project_args(_qt.connected_outputs(text), mode),
                                        ["pc", "duplicate", "extend", "second"])
klopt(not _moved, f"Project: B207: two choices after each other: the main screen stays the main one "
                  f"({len(_moved)} wrong: {_moved[:2]})")
_wrong = []
for _start in fake_kscreen.starts():
    for _first in ("pc", "second", "duplicate", "extend"):
        for _mode in ("pc", "second", "extend"):
            _s3 = fake_kscreen.Screens(_start)
            _main = _s3.order()[0]
            for _m in (_first, _mode):
                _s3.apply(_qt.project_args(_qt.connected_outputs(_s3.json()), _m))
            _now = _qt.project_mode(_qt.connected_outputs(_s3.json()))
            if _now != _mode or (_mode == "pc") != (_s3.order() == [_main]) or (_mode == "second") != (_main not in _s3.order()):
                _wrong.append((_start, _first, _mode, _now, _s3.order()))
klopt(not _wrong, f"Project: B207: 'PC screen only' is the main screen, from every state ({len(_wrong)} wrong: {_wrong[:1]})")

# Keyboard layout: a name with a single quote is printed in double quotes by gdbus (GVariant text); it stays in the
# list, so the numbers match KWin's.
_layouts = _qt.parse_layouts("([('us', '', 'English (US)'), ('gn', '', \"N'Ko (AZERTY)\"), "
                             "('in', 'TA', \"Tamil (TamilNet '99)\"), ('nl', '', 'Dutch')],)")
klopt([(x["index"], x["short"], x["name"], x["label"]) for x in _layouts]
      == [(0, "us", "English (US)", "US"), (1, "gn", "N'Ko (AZERTY)", "GN"), (2, "in", "Tamil (TamilNet '99)", "TA"),
          (3, "nl", "Dutch", "NL")],
      f"keyboard layout: names with an apostrophe are kept, each with KWin's own number; the label is the display "
      f"name or the short code ({[(x['index'], x['name'], x['label']) for x in _layouts]})")

# The quick menu asks its programs at the same time: with each taking 0.4 s, the whole is far below the sum. They write
# down how long they really took, so that a busy machine (everything slower) does not look like one after the other.
for _naam in ("nmcli", "wpctl", "kreadconfig6", "busctl"):
    (NEP / _naam).write_text("#!/usr/bin/bash\nLC_ALL=C; b=$EPOCHREALTIME; sleep 0.4\n"
                             f'echo "$b $EPOCHREALTIME" >> "{TMP}/took"\n')
    (NEP / _naam).chmod(0o755)
(TMP / "sys" / "class" / "bluetooth" / "hci0").mkdir(parents=True, exist_ok=True)
_begin = __import__("time").monotonic()
draai("--snel")
_duur = __import__("time").monotonic() - _begin
_sum = sum(float(e) - float(b) for b, e in map(str.split, (TMP / "took").read_text().splitlines()))
klopt(_duur < _sum / 2,
      f"quick menu: its programs run at the same time ({_duur:.2f} s, together they took {_sum:.1f} s)")

# A program that does not answer in time (a busy computer) says nothing about the network or the sound: the taskbar
# showed "no internet" and lost its sound icon. Those keys are named in 'late', so the shell keeps what it showed.
import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

_loader = importlib.machinery.SourceFileLoader("start_data_module", str(SCRIPT))
_sd = importlib.util.module_from_spec(importlib.util.spec_from_loader("start_data_module", _loader))
_loader.exec_module(_sd)
_path = os.environ["PATH"]
os.environ["PATH"] = f"{NEP}:{schoon_pad()}"
nep("nmcli", "ethernet:connected")
nep("wpctl", "Volume: 0.75")
_answered = (_sd.tray_status(), _sd.snel_status())
# B201: a SIM card (NetworkManager says gsm or cdma, modem as long as it does not know which) or a phone over Bluetooth (bt)
# is internet too; the taskbar said "no internet". What only looks connected (a VPN, a bridge of containers, lo) is not.
_kinds = {}
for _devices, _kind in (("wifi:disconnected\ngsm:connected", "mobiel"), ("cdma:connected", "mobiel"), ("modem:connected", "mobiel"),
                        ("bt:connected\nwifi:unavailable", "mobiel"), ("gsm:connected\nwifi:connected", "wifi"),
                        ("gsm:connected\nethernet:connected", "kabel"), ("gsm:disconnected\nbt:disconnected", "geen"),
                        ("wifi:disconnected\ntun:connected (externally)\nbridge:connected (externally)\nloopback:connected (externally)", "geen")):
    nep("nmcli", _devices)
    _got = (_sd.tray_status()["internet"], _sd.snel_status()["internet"])
    if _got != (_kind, _kind):
        _kinds[_devices] = _got
klopt(not _kinds, f"B201: internet over a SIM card or a phone counts as internet, on the taskbar and in the quick menu (wrong: {_kinds})")
nep("nmcli", "ethernet:connected")
_sd.ANSWER_TIME = 0.3
for _naam in ("nmcli", "wpctl"):
    (NEP / _naam).write_text("#!/usr/bin/bash\nexec sleep 3\n")
_late = (_sd.tray_status(), _sd.snel_status())
os.environ["PATH"] = _path
klopt(all(x["internet"] == "kabel" and x["volume"] == 75 and not x.get("late") for x in _answered),
      f"status: nothing is late when every program answers ({[(x['internet'], x['volume'], x.get('late')) for x in _answered]})")
klopt(all({"internet", "wifi", "volume", "stil"} <= set(x.get("late") or []) and x["internet"] is None
          and x["volume"] is None for x in _late),
      f"status: a program that does not answer in time is 'late', not 'no internet' or 'no sound' "
      f"({[(x['internet'], x['volume'], x.get('late')) for x in _late]})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
