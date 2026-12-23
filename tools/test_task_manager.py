#!/usr/bin/env python3
"""Test van BugOS Taakbeheer met een nep-/proc: er wordt niets op je eigen computer gestopt.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_task_manager.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))

TMP = Path(tempfile.mkdtemp(prefix="bugos-taken-test-"))
PROC = TMP / "proc"
os.environ.update(BUGOS_PROC=str(PROC), BUGOS_SYS=str(TMP / "sys"), LC_ALL="nl_NL.UTF-8", HOME=str(TMP / "thuis"),
                  XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"), XDG_CONFIG_DIRS=str(TMP / "etc"),
                  XDG_DATA_HOME=str(TMP / "thuis" / ".local" / "share"), XDG_DATA_DIRS=str(TMP / "share"))
os.environ.pop("BUGOS_TAKEN_VOORBEELD", None)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def schrijf(pad: Path, tekst: str) -> None:
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(tekst, encoding="utf-8")


GEBRUIKER = f"/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service"   # jijzelf (U441)


def proces(pid: int, naam: str, groep: str, tijd: int = 10, rss: int = 1000, pss_kb: int = 0, kernel: bool = False,
           ppid: int = 1, start: int = 100) -> None:
    vlaggen = 0x00200000 if kernel else 0x00400100
    velden = ["S", str(ppid), "0", "0", "0", "-1", str(vlaggen), "0", "0", "0", "0", str(tijd), "0", "0", "0",
              "20", "0", "1", "0", str(start), "1000000", str(rss)] + ["0"] * 10
    schrijf(PROC / str(pid) / "stat", f"{pid} ({naam}) " + " ".join(velden) + "\n")
    schrijf(PROC / str(pid) / "task" / str(pid) / "stat", f"{pid} ({naam}) " + " ".join(velden) + "\n")
    schrijf(PROC / str(pid) / "cgroup", f"0::{groep}\n")
    if pss_kb:
        schrijf(PROC / str(pid) / "smaps_rollup", f"Rss: {pss_kb * 2} kB\nPss: {pss_kb} kB\n")


def processor(bezig: int, rust: int) -> None:
    schrijf(PROC / "stat", f"cpu  {bezig} 0 0 {rust} 0 0 0 0 0 0\ncpu0 1 0 0 1 0 0 0 0 0 0\ncpu1 1 0 0 1 0 0 0 0 0 0\n")


# --- een nep-computer
processor(1000, 9000)
schrijf(PROC / "meminfo", "MemTotal:       16000000 kB\nMemFree:  500000 kB\nMemAvailable:    8000000 kB\n")
schrijf(PROC / "diskstats", "   8       0 sda 100 0 2000 0 50 0 4000 0 0 120 0 0 0\n"
                            "   8       1 sda1 90 0 1800 0 40 0 3000 0 0 100 0 0 0\n"
                            "   7       0 loop0 5 0 80 0 0 0 0 0 0 1 0 0 0\n")
schrijf(PROC / "net" / "dev", "Inter-|   Receive\n face |bytes\n"
                              "    lo: 999999 1 0 0 0 0 0 0 999999 1 0 0 0 0 0 0\n"
                              "  eth0: 5000 10 0 0 0 0 0 0 3000 8 0 0 0 0 0 0\n"
                              "docker0: 70000 1 0 0 0 0 0 0 70000 1 0 0 0 0 0 0\n")
(TMP / "sys" / "class" / "net" / "eth0" / "device").mkdir(parents=True)   # (a real adapter has a device behind it)
FIREFOX = f"{GEBRUIKER}/app.slice/app-flatpak-org.mozilla.firefox-12345.scope"
proces(100, "firefox", FIREFOX, tijd=100, pss_kb=200_000)
proces(101, "Isolated Web Co", FIREFOX, tijd=50, pss_kb=100_000, ppid=100)
proces(150, "notitie", f"{GEBRUIKER}/app.slice/app-org.voorbeeld.Notities-77.scope", tijd=5, pss_kb=20_000)
proces(200, "plasmashell", f"{GEBRUIKER}/session.slice/plasma-plasmashell.service", tijd=40, pss_kb=300_000)
proces(250, "discord", f"{GEBRUIKER}/app.slice/app-discord@autostart.service", tijd=3, pss_kb=90_000)
proces(300, "NetworkManager", "/system.slice/NetworkManager.service", tijd=7, rss=4000)
proces(2, "kthreadd", "/", kernel=True)
schrijf(TMP / "share" / "applications" / "org.mozilla.firefox.desktop",
        "[Desktop Entry]\nType=Application\nName=Firefox\nName[nl]=Firefox webbrowser\nIcon=org.mozilla.firefox\n")
schrijf(TMP / "share" / "applications" / "discord.desktop", "[Desktop Entry]\nName=Discord\nIcon=discord\n")

import fake_user_systemd  # noqa: E402

import bugos_memory as bmem  # noqa: E402
import bugos_tasks as bt  # noqa: E402

# 1. de computer meten
klopt(bt.cpu_tijden() == (1000, 10000), "processor: bezig en totaal uit /proc/stat")
klopt(bt.aantal_kernen() == 2, "processor: 2 kernen")
klopt(bt.geheugen() == (16000000 * 1024, 8000000 * 1024), "geheugen: totaal en beschikbaar")
klopt(bt.disk_counters() == {"sda": (2000 * 512, 4000 * 512, 120)}, "schijf: alleen hele schijven (geen sda1, geen loop)")
klopt(bt.net_counters() == {"eth0": (5000, 3000)}, "internet: zonder lo en docker")
klopt(bt.temperatuur() is None and bt.videokaart() is None, "temperatuur en videokaart: niet aanwezig, geen fout")
# U400: acpitz (moederbord) als hwmon0 en de echte processor als hwmon1: de processor telt.
schrijf(TMP / "sys" / "class" / "hwmon" / "hwmon0" / "name", "acpitz\n")
schrijf(TMP / "sys" / "class" / "hwmon" / "hwmon0" / "temp1_input", "27800\n")
schrijf(TMP / "sys" / "class" / "hwmon" / "hwmon1" / "name", "coretemp\n")
schrijf(TMP / "sys" / "class" / "hwmon" / "hwmon1" / "temp1_input", "61000\n")
klopt(bt.temperatuur() == 61.0, f"U400: de processorsensor gaat voor acpitz ({bt.temperatuur()})")
import shutil as _sh
_sh.rmtree(TMP / "sys" / "class" / "hwmon" / "hwmon1")
schrijf(TMP / "sys" / "class" / "hwmon" / "hwmon0" / "name", "k10temp\n")
schrijf(TMP / "sys" / "class" / "hwmon" / "hwmon0" / "temp1_input", "52000\n")
schrijf(TMP / "sys" / "class" / "drm" / "card0" / "device" / "gpu_busy_percent", "37\n")
klopt(bt.temperatuur() == 52.0 and bt.videokaart() == 37.0, "temperatuur (52 °C) en videokaart (37%) als ze er zijn")
# U406: twee AMD-kaarten (ingebouwd en los): de drukste telt, niet de eerste.
schrijf(TMP / "sys" / "class" / "drm" / "card1" / "device" / "gpu_busy_percent", "88\n")
klopt(bt.videokaart() == 88.0, f"U406: met twee videokaarten telt de drukste ({bt.videokaart()})")
import shutil as _sh406
_sh406.rmtree(TMP / "sys" / "class" / "drm" / "card1")
# U421: Intel (geen gpu_busy_percent) met een slapende Nvidia: nvidia-smi niet aanroepen (dat wekt de kaart).
_kaarten421 = TMP / "sys421"
schrijf(_kaarten421 / "class" / "drm" / "card0" / "device" / "vendor", "0x8086\n")
schrijf(_kaarten421 / "class" / "drm" / "card1" / "device" / "vendor", "0x10de\n")
schrijf(_kaarten421 / "class" / "drm" / "card1" / "device" / "power" / "runtime_status", "suspended\n")
_oud_sys421, _oud_proc421 = bt.sys_map, os.environ.pop("BUGOS_PROC", None)
_oud_bestaat421, _oud_run421 = bt.Path.exists, bt.subprocess.run
_smi421 = []
bt.sys_map = lambda: _kaarten421
bt.Path.exists = lambda self: True if str(self) == "/usr/bin/nvidia-smi" else _oud_bestaat421(self)
bt.subprocess.run = lambda cmd, *a, **k: (_smi421.append(cmd), _oud_run421(["true"], *a, **k))[1]
_v421 = bt.videokaart()
bt.sys_map, bt.Path.exists, bt.subprocess.run = _oud_sys421, _oud_bestaat421, _oud_run421
if _oud_proc421 is not None:
    os.environ["BUGOS_PROC"] = _oud_proc421
klopt(not _smi421 and _v421 is None, f"U421: Intel met een slapende Nvidia: nvidia-smi wordt niet gestart ({_smi421})")

# 2. processen
lijst = bt.processen()
klopt(sorted(p.pid for p in lijst) == [100, 101, 150, 200, 250, 300], "processen: alles behalve de kernel zelf")
ff = next(p for p in lijst if p.pid == 100)
klopt(ff.geheugen == 200_000 * 1024 and ff.tijd == 100, "processen: geheugen (Pss) en processortijd")
klopt(next(p for p in lijst if p.pid == 300).geheugen == 4000 * bt.PAGINA, "processen: zonder Pss telt RSS")

# 3. soorten
klopt(bt.soort_van(FIREFOX)[:2] == ("app", "org.mozilla.firefox"), "soort: Flatpak-app")
klopt(bt.soort_van(f"{GEBRUIKER}/app.slice/app-org.kde.konsole@0b3e9c.service")[:2] == ("app", "org.kde.konsole"),
      "soort: app als dienst (KDE)")
klopt(bt.soort_van(f"{GEBRUIKER}/app.slice/app-org.kde.plasma\\x2dsystemmonitor-7.scope")[1]
      == "org.kde.plasma-systemmonitor", "soort: \\x2d wordt weer een streepje")
klopt(bt.soort_van(f"{GEBRUIKER}/session.slice/plasma-plasmashell.service")[0] == "achtergrond",
      "soort: bureaublad is achtergrond")
klopt(bt.soort_van("/system.slice/NetworkManager.service")[0] == "systeem", "soort: systeemdienst")

# 4. meten en groeperen (twee keer, zodat er 'per seconde' uit komt)
meter = bt.Meter()
meter.meet()
processor(1500, 9500)  # 500 bezig van 1000
proces(100, "firefox", FIREFOX, tijd=300, pss_kb=200_000)  # Firefox: 200 tikjes erbij
m = meter.meet()
klopt(abs(m["processor"] - 50.0) < 0.01, "meting: processor 50% (500 van 1000 tikjes)")
taken = {x.naam: x for x in m["taken"]}
firefox = taken.get("Firefox webbrowser")
klopt(firefox is not None and firefox.soort == "app" and sorted(firefox.pids) == [100, 101],
      "groeperen: Firefox met al zijn onderdelen als één programma (naam uit het .desktop-bestand)")
klopt(firefox is not None and abs(firefox.processor - 20.0) < 0.01 and firefox.geheugen == 300_000 * 1024,
      "groeperen: Firefox 20% kracht en 300 MB samen")
klopt("Notities" in taken and taken["Notities"].soort == "app", "groeperen: zonder .desktop een nette naam (Notities)")
klopt(taken["Bureaublad (Plasma)"].beschermd and taken["Bureaublad (Plasma)"].soort == "achtergrond",
      "groeperen: het bureaublad heeft een gewone naam en kan niet per ongeluk dicht")
klopt(taken["Netwerk"].soort == "systeem" and taken["Netwerk"].beschermd, "groeperen: systeem (Netwerk) beschermd")
klopt(next(x for x in m["taken"]).soort == "app", "volgorde: eerst de programma's")
# Twee metingen vlak na elkaar (het venster komt in beeld en meet meteen opnieuw): 2 tikjes voor de hele computer, maar
# Firefox kreeg er 6 bij. Dat gaf '300%' (gezien op een verse installatie). Nu: de vorige getallen, en nooit boven 100%.
_m2 = bt.Meter()
_m2.meet()
processor(1501, 9501)
proces(100, "firefox", FIREFOX, tijd=306, pss_kb=200_000)
_kort = _m2.meet()
_ff_kort = next((x for x in _kort["taken"] if x.naam == "Firefox webbrowser"), None)
klopt(_ff_kort is not None and _ff_kort.processor <= 100 and _kort["processor"] <= 100,
      f"meting vlak na de vorige: nooit meer dan 100% ({_ff_kort.processor if _ff_kort else None}%)")
processor(2001, 10001)
_lang = _m2.meet()
_ff_lang = next((x for x in _lang["taken"] if x.naam == "Firefox webbrowser"), None)
klopt(_ff_lang is not None and abs(_ff_lang.processor - 0.6) < 0.01 and abs(_lang["processor"] - 50.0) < 0.5,
      f"de meting daarna telt vanaf de oude basis: Firefox 0,6% en de computer 50% ({_ff_lang.processor if _ff_lang else None}, {_lang['processor']})")
processor(1500, 9500)
proces(100, "firefox", FIREFOX, tijd=300, pss_kb=200_000)
# Lange namen kort de kernel in tot 15 tekens; die moeten toch beschermd zijn.
SESSIE = f"{GEBRUIKER}/session.slice"
lang = [bt.Proces(400, "xdg-desktop-por", 1, 1, 1, True, f"{SESSIE}/xdg-desktop-portal-kde.service"),
        bt.Proces(401, "polkit-kde-auth", 1, 1, 1, True, f"{SESSIE}/plasma-polkit-agent.service"),
        bt.Proces(402, "kwin_wayland_wr", 1, 1, 1, True, f"{SESSIE}/plasma-kwin_wayland.service"),
        bt.Proces(403, "startplasma-way", 1, 1, 1, True, f"/user.slice/user-{os.getuid()}.slice/session-2.scope"),
        bt.Proces(404, "spotify", 1, 1, 1, True, f"{SESSIE}/spotify-helper.service")]
beschermd = {x.pids[0]: x.beschermd for x in bt.groepeer(lang, {})}
klopt(all(beschermd[p] for p in (400, 401, 402, 403)) and not beschermd[404],
      "beschermd: ook lange namen (xdg-desktop-portal-kde, kwin_wayland_wrapper, startplasma) en plasma-diensten")
# B002: de rest van wat de sessie nodig heeft (gezien in de echte BugOS live-sessie, met hun eenheden).
GEB = GEBRUIKER
kern = [bt.Proces(500, "dbus-broker-lau", 1, 1, 1, True, f"{GEB}/session.slice/dbus-broker.service"),
        bt.Proces(501, "(sd-pam)", 1, 1, 1, True, f"{GEB}/init.scope"),
        bt.Proces(502, "at-spi-bus-laun", 1, 1, 1, True, f"{GEB}/session.slice/at-spi-dbus-bus.service"),
        bt.Proces(503, "at-spi2-registr", 1, 1, 1, True,
                  f"{GEB}/session.slice/dbus-:1.28-org.a11y.atspi.Registry@0.service"),
        bt.Proces(504, "dconf-service", 1, 1, 1, True, f"{GEB}/session.slice/dconf.service"),
        bt.Proces(505, "xdg-document-po", 1, 1, 1, True, f"{GEB}/app.slice/xdg-document-portal.service"),
        bt.Proces(506, "xdg-permission-", 1, 1, 1, True, f"{GEB}/app.slice/xdg-permission-store.service"),
        bt.Proces(507, "ssh-agent", 1, 1, 1, True, f"{GEB}/app.slice/ssh-agent.service"),
        bt.Proces(508, "kdeconnectd", 1, 1, 1, True, f"{GEB}/app.slice/app-org.kde.kdeconnect.daemon@autostart.service")]
beschermd = {x.pids[0]: x.beschermd for x in bt.groepeer(kern, {})}
klopt(all(beschermd[p] for p in range(500, 507)),
      "beschermd: sessie-berichtenbus, gebruikersbeheer, toegankelijkheid, dconf en de Flatpak-portalen")
klopt(not beschermd[507] and not beschermd[508], "niet beschermd: gewone achtergrondhulpjes (ssh-agent, KDE Connect)")
# B545: in a program of yours a name says nothing. A game that runs in gamescope (bugos-scope) has an X server of its own
# next to it, also called Xwayland, and that made Steam 'Part of BugOS': no Close, no Force close, no End task. However
# Steam was started: from Start, as a Flatpak, by KDE, or together with the session.
_dicht_545 = {}
for _unit in ("app-steam-4711.scope", "app-flatpak-com.valvesoftware.Steam-4711.scope", "app-steam@3f2a9c.service",
              "app-steam@autostart.service"):
    _spel = [bt.Proces(750 + i, naam, 749 + i, 1, 1, True, f"{GEB}/app.slice/{_unit}") for i, naam in enumerate(
        ("steam", "bugos-scope", "gamescope-wl", "Xwayland", "Game.exe"))]
    _dicht_545[_unit] = [x.beschermd for x in bt.groepeer(_spel, {})] + [bt.proces_beschermd(p) for p in _spel]
klopt(all(x == [False] * 6 for x in _dicht_545.values()),
      f"B545: Steam with a game in gamescope can be closed, and each of its processes too ({_dicht_545})")
# What is really a part of BugOS stays protected, also with such a name: KWin's own Xwayland, the shell, sound, the
# password window, the sign-in screen, the recorder of Captures, and Task Manager itself.
_bugos_545 = [bt.Proces(760, "Xwayland", 1, 1, 1, True, f"{GEB}/session.slice/plasma-kwin_wayland.service"),
              bt.Proces(761, "bugos-shell", 1, 1, 1, True, f"{GEB}/session.slice/plasma-plasmashell.service"),
              bt.Proces(762, "pipewire", 1, 1, 1, True, f"{GEB}/session.slice/pipewire.service"),
              bt.Proces(763, "bugos-wachtwoor", 1, 1, 1, True, f"{GEB}/session.slice/plasma-polkit-agent.service"),
              bt.Proces(764, "polkit-kde-auth", 1, 1, 1, True,
                        f"{GEB}/app.slice/app-polkit\\x2dkde\\x2dauthentication\\x2dagent\\x2d1@autostart.service"),
              bt.Proces(765, "sddm-helper", 1, 1, 1, True, f"/user.slice/user-{os.getuid()}.slice/session-2.scope"),
              bt.Proces(766, "sddm", 1, 1, 1, False, "/system.slice/sddm.service"),
              bt.Proces(767, "gpu-screen-reco", 1, 1, 1, True, f"{GEB}/app.slice/app-bugos\\x2dcaptures-9.scope"),
              bt.Proces(os.getpid(), "bugos-task-mana", 1, 1, 1, True, f"{GEB}/app.slice/app-bugos-task-manager-8.scope")]
_open_545 = [x.naam for x in bt.groepeer(_bugos_545, {}) if not x.beschermd]
_open_545 += [p.naam for p in _bugos_545 if not bt.proces_beschermd(p)]
klopt(not _open_545, f"B545: parts of BugOS stay protected: KWin's Xwayland, the shell, sound, the password window, the "
                     f"sign-in screen, Captures, Task Manager itself (not protected: {_open_545})")
# B580: every service of BugOS in the session is a part of BugOS here too, as on Services. A game that Steam starts through
# 'Add my other games to Steam' runs in a unit with such a name as well, and that is a game.
def _my_unit(unit: str, name: str, slice_: str = "app.slice") -> bt.Proces:
    return bt.Proces(970, name[:15], 1, 1, 1, True, f"{GEB}/{slice_}/{unit}")


_units_580 = {p.name: re.search(r"^ExecStart=[-+!:@]*(\S+)", p.read_text(), re.M)[1].rsplit("/", 1)[-1]
              for p in sorted((ROOT / "system_files/usr/lib/systemd/user").glob("bugos-*.service")) if "@" not in p.name}
_loose_580 = [u for u, name in _units_580.items() for s in ("app.slice", "background.slice", "session.slice")
              for p in [_my_unit(u, name, s)] if not (bt.groepeer([p], {})[0].beschermd and bt.proces_beschermd(p))]
klopt(len(_units_580) > 15 and not _loose_580,
      f"B580: Processes protects the same parts of BugOS as Services does ({len(_units_580)} units, not protected: "
      f"{sorted(set(_loose_580))})")
_game_580 = _my_unit("bugos-steam-game-1f2e3d.service", "HollowKnight")
klopt(not bt.groepeer([_game_580], {})[0].beschermd and not bt.proces_beschermd(_game_580)
      and not bt.PROTECTED_SERVICE.match("bugos-steam-game-1f2e3d.service"),
      "B580: a game that Steam starts through BugOS is not a part of BugOS: you can end it")
# What BugOS starts together with the session is no program that you opened, except Welcome (that has a window).
_start_580 = {}
for _p in sorted((ROOT / "system_files/etc/xdg/autostart").glob("bugos-*.desktop")):
    _command = re.search(r"^Exec=(\S+)", _p.read_text(), re.M)[1].rsplit("/", 1)[-1]
    _unit = f"app-{_p.stem.replace('-', chr(92) + 'x2d')}@autostart.service"
    _start_580[_p.stem] = (bt.soort_van(f"{GEB}/app.slice/{_unit}")[0], _command)
klopt(len(_start_580) > 8 and all((kind == "app") == (command == "bugos-welcome")
                                  for kind, command in _start_580.values()),
      f"B580: what BugOS starts with the session is in the background, Welcome is a program ({_start_580})")
_drive_580 = _my_unit(r"app-bugos\x2ddrive\x2dnotify@autostart.service", "bugos-drive-notify")
klopt(bt.groepeer([_drive_580], {})[0].beschermd and bt.proces_beschermd(_drive_580),
      "B580: the notifications about drives are a part of BugOS (they stay away until you sign in again)")
# Hulpjes die vanzelf starten en geen venster hebben, staan niet bij 'Open programma's' (gezien in de VM:
# Geoclue, KDE Connect en de Xwayland-brug stonden er tussen). BugOS Welkom start ook vanzelf, maar is wel een programma.
_soort = {x.pids[0]: x.soort for x in bt.groepeer([
    bt.Proces(800, "kdeconnectd", 1, 1, 1, True, f"{GEB}/app.slice/app-org.kde.kdeconnect.daemon@autostart.service"),
    bt.Proces(801, "agent", 1, 1, 1, True, f"{GEB}/app.slice/app-geoclue\\x2ddemo\\x2dagent@autostart.service"),
    bt.Proces(802, "xwaylandvideob", 1, 1, 1, True, f"{GEB}/app.slice/app-org.kde.xwaylandvideobridge@autostart.service"),
    bt.Proces(803, "python3", 1, 1, 1, True, f"{GEB}/app.slice/app-bugos\\x2dwelcome@autostart.service")], {})}
klopt(_soort[800] == _soort[801] == _soort[802] == "achtergrond" and _soort[803] == "app",
      f"vanzelf gestarte hulpjes zonder venster zijn achtergrond, BugOS Welkom is een programma ({_soort})")
# U433: Firefox van mama (ander account, snel wisselen) en die van jou: jouw Firefox blijft van jou (en te sluiten).
_ff = "app.slice/app-flatpak-org.mozilla.firefox-1234.scope"
_ik = os.getuid()
_ander = _ik + 1
_twee = [bt.Proces(600, "firefox", 1, 1, 1, True, f"/user.slice/user-{_ik}.slice/user@{_ik}.service/{_ff}"),
         bt.Proces(601, "firefox", 1, 1, 1, False, f"/user.slice/user-{_ander}.slice/user@{_ander}.service/{_ff}"),
         # U441: kwin_wayland (extra rechten) staat in /proc op naam van root, maar is van jou.
         bt.Proces(602, "kwin_wayland", 1, 1, 1, False,
                   f"/user.slice/user-{_ik}.slice/user@{_ik}.service/session.slice/plasma-kwin_wayland.service")]
_g433 = {x.pids[0]: x for x in bt.groepeer(_twee, {})}
# U451: een 'sudo' (van root) in je eigen Konsole: Konsole blijft te sluiten.
_kons = f"/user.slice/user-{_ik}.slice/user@{_ik}.service/app.slice/app-org.kde.konsole-99.scope"
_g447 = bt.groepeer([bt.Proces(700, "konsole", 1, 1, 1, True, _kons), bt.Proces(701, "sudo", 700, 1, 1, False, _kons)], {})
_g463 = bt.groepeer([bt.Proces(690, "sudo", 1, 1, 1, False, _kons), bt.Proces(700, "konsole", 1, 1, 1, True, _kons)], {})
klopt(len(_g463) == 1 and _g463[0].eigen, "U463: ook als de sudo vóór Konsole in de lijst staat, blijft Konsole te sluiten")
klopt(len(_g447) == 1 and _g447[0].pids == [700, 701] and _g447[0].eigen,
      f"U451: een sudo in je eigen Konsole maakt Konsole niet onsluitbaar ({[(x.naam, x.pids, x.eigen) for x in _g447]})")
# U451: 'van jou' volgens de echte gebruiker (Uid: in status), niet volgens de eigenaar van de map in /proc.
proces(900, "ssh-agent", f"{GEBRUIKER}/app.slice/ssh-agent.service")
schrijf(PROC / "900" / "status", f"Name:\tssh-agent\nUid:\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\t{os.getuid()}\n")
proces(901, "iets", f"{GEBRUIKER}/app.slice/iets.service")
schrijf(PROC / "901" / "status", "Name:\tiets\nUid:\t4242\t4242\t4242\t4242\n")
_p447 = {p.pid: p.eigen for p in bt.processen() if p.pid in (900, 901)}
import shutil as _sh447
_sh447.rmtree(PROC / "900"); _sh447.rmtree(PROC / "901")
klopt(_p447 == {900: True, 901: False}, f"U451: 'van jou' volgens de echte gebruiker in /proc/<pid>/status ({_p447})")
klopt(_g433[602].naam != "Andere accounts" and _g433[602].pids == [602],
      f"U441: je eigen kwin_wayland (in /proc van root) staat niet onder 'Andere accounts' ({_g433[602].naam})")
klopt(_g433[600].pids == [600] and _g433[600].eigen and _g433[601].soort == "systeem" and _g433[601].beschermd,
      f"U433: een app van een ander account telt niet bij die van jou ({[(x.naam, x.pids, x.eigen) for x in _g433.values()]})")

# 5. advies in gewone woorden
klopt(bt.advies([10, 20, 30], 4, 16, m["taken"])[0] == "goed", "advies: rustig -> 'Alles loopt soepel'")
soort, zin = bt.advies([90, 95, 99], 4, 16, m["taken"])
klopt(soort == "let_op" and "Firefox webbrowser" in zin, "advies: druk -> noemt wie de meeste kracht gebruikt")
soort, zin = bt.advies([10], 15, 16, m["taken"])
klopt(soort == "let_op" and "geheugen" in zin and "Firefox webbrowser" in zin,
      "advies: geheugen bijna vol -> sluit iets, en noemt de grootste")
# The breakdown of the memory in use: every part capped by what is left, so together exactly the memory in use.
_kb = 1024
_bd = bmem.memory_breakdown({"MemTotal": 64_000_000 * _kb, "MemAvailable": 26_000_000 * _kb,
                           "AnonPages": 4_000_000 * _kb, "Shmem": 1_000_000 * _kb, "SUnreclaim": 250_000 * _kb,
                           "KernelStack": 30_000 * _kb, "PageTables": 70_000 * _kb, "VmallocUsed": 150_000 * _kb,
                           "Percpu": 30_000 * _kb}, gpu_ram=30_000_000 * _kb, zram=0)
klopt(_bd["in_use"] == 38_000_000 * _kb and _bd["programs"] == 4_000_000 * _kb and _bd["files"] == 1_000_000 * _kb
      and _bd["kernel"] == 500_000 * _kb and _bd["gpu"] == 30_000_000 * _kb
      and _bd["unaccounted"] == 38_000_000 * _kb - 4_000_000 * _kb - 1_000_000 * _kb - 500_000 * _kb - 30_000_000 * _kb
      and sum(_bd[d] for d in bmem.BREAKDOWN_PARTS) == _bd["in_use"]
      and _bd["outside_programs"] == _bd["kernel"] + _bd["gpu"] + _bd["unaccounted"],
      f"memory breakdown: programs, files, kernel (vmalloc'd stacks once), graphics card and the rest add up to the "
      f"memory in use ({_bd})")
_bd = bmem.memory_breakdown({"MemTotal": 64 * _kb, "MemAvailable": 30 * _kb, "AnonPages": 4 * _kb, "Shmem": 1 * _kb,
                           "Hugetlb": 16 * _kb, "Zswap": 3 * _kb}, zram=2 * _kb)
klopt(_bd["hugepages"] == 16 * _kb and _bd["zram"] == 5 * _kb and _bd["unaccounted"] == 34 * _kb - 26 * _kb
      and _bd["outside_programs"] == 16 * _kb + 8 * _kb,
      f"memory breakdown: the huge page pool and zswap have parts of their own, not 'not accounted for' ({_bd})")
# Lots of shared memory and compressed swap: that is the programs' (it goes when they close), not 'no program'.
_bd = bmem.memory_breakdown({"MemTotal": 16 * _kb, "MemAvailable": 1 * _kb, "AnonPages": 7 * _kb, "Shmem": 4 * _kb,
                           "SUnreclaim": 1 * _kb}, zram=2 * _kb)
klopt(_bd["outside_programs"] == 2 * _kb,
      f"memory breakdown: files in memory and compressed swap do not count as 'no program' ({_bd})")
klopt(bmem.memory_breakdown({})["in_use"] == 0 and all(v == 0 for v in bmem.memory_breakdown({}).values()),
      "memory breakdown: an unreadable /proc/meminfo gives zeros, not an error")
# C-15: de zin volgt de echte drukte, met hysterese (erin bij een hogere waarde dan eruit), en zegt wat er druk is.
soort, zin = bt.advies([5, 86], 4, 16, m["taken"])
klopt(soort == "druk" and "Alles loopt soepel" not in zin and "Firefox webbrowser" in zin,
      f"C-15: een processor op 86 % na een rustige meting: niet meer 'Alles loopt soepel', wel wie het is ({zin!r})")
klopt(bt.advies([90, 86], 4, 16, m["taken"])[0] == "let_op", "C-15: twee keer boven 80 %: 'Je computer heeft het druk'")
klopt(bt.advies([45, 45, 45], 4, 16, m["taken"], vorige="druk")[0] == "druk"
      and bt.advies([45, 45, 45], 4, 16, m["taken"], vorige="goed")[0] == "goed",
      "C-15: hysterese: 45 % blijft 'druk' als het druk was, maar wordt het niet vanuit rustig")
klopt(bt.advies([70, 70, 70], 4, 16, m["taken"], vorige="let_op")[0] == "let_op"
      and bt.advies([60, 60, 60], 4, 16, m["taken"], vorige="let_op")[0] == "druk"
      and bt.advies([20, 20, 20], 4, 16, m["taken"], vorige="druk")[0] == "goed",
      "C-15: hysterese: pas onder 65 % van 'heel druk' naar 'druk', onder 35 % weer rustig")
# C-17: een script dat door een tolk draait (python3 /usr/bin/bugos-task-manager) heet voluit, niet 'bugos-task-mana'.
proces(870, "bugos-task-mana", f"{GEBRUIKER}/app.slice/app-bugos\\x2dtask\\x2dmanager-5.scope")
schrijf(PROC / "870" / "cmdline", "/usr/bin/python3\0/usr/bin/bugos-task-manager\0")
proces(871, "Isolated Web Co", FIREFOX, ppid=100)
schrijf(PROC / "871" / "cmdline", "/usr/lib64/firefox/firefox\0-contentproc\0")
klopt(bt.volle_naam(870, "bugos-task-mana") == "bugos-task-manager" and bt.volle_naam(871, "Isolated Web Co")
      == "Isolated Web Co", "C-17: de hele naam van een script (niet de 15 tekens van de kernel); Firefox' eigen titel blijft")
import shutil as _sh17  # noqa: E402

_sh17.rmtree(PROC / "870")
_sh17.rmtree(PROC / "871")

# 6. sluiten (veilig: alleen met nep-nummers)
klopt("w.closeWindow()" in bt.sluit_script([100, 101]) and "[100, 101]" in bt.sluit_script([101, 100]),
      "sluiten: KWin-scriptje sluit de vensters van precies deze programma's")
klopt(bt.stop([999999999]) == 0, "stoppen: een proces dat niet bestaat geeft geen fout")
klopt(bt.leeft([(100, 100), (150, 7), (999999, 1)]) == [(100, 100)],
      "nog open: kijkt in /proc, naar nummer en starttijd (B541: a number can be another program's by now)")

# 7. opstarten
# The programs of the entries below are there: an entry without its program is no startup app (B280).
_programs = TMP / "programs"
_programs.mkdir()
for _p in ("discord", "notities", "chat", "x", "VBoxClient-all", "kdeconnectd", "mijn-spice", "long"):
    (_programs / _p).write_text("#!/bin/sh\n")
    (_programs / _p).chmod(0o755)
os.environ["PATH"] = f"{_programs}:{os.environ['PATH']}"
etc = TMP / "etc" / "autostart"
schrijf(etc / "discord.desktop", "[Desktop Entry]\nType=Application\nName=Discord\nIcon=discord\nExec=discord\n")
schrijf(etc / "intern.desktop", "[Desktop Entry]\nType=Application\nName=Intern\nExec=x\nNoDisplay=true\n")
schrijf(etc / "gnome.desktop", "[Desktop Entry]\nType=Application\nName=Gnome\nExec=x\nOnlyShowIn=GNOME;\n")
eigen = TMP / "thuis" / ".config" / "autostart"
schrijf(eigen / "notities.desktop", "[Desktop Entry]\nType=Application\nName=Notities\nExec=notities\n")
lijst = {x.naam: x for x in bt.opstart_lijst()}
klopt(sorted(lijst) == ["Discord", "Notities"] and all(x.aan for x in lijst.values()),
      "opstarten: Discord en Notities staan aan; systeemonderdelen en GNOME-dingen zie je niet")
bt.zet_opstart(lijst["Discord"], False)
klopt((eigen / "discord.desktop").read_text().strip().endswith("Hidden=true") and (etc / "discord.desktop").exists(),
      "opstarten uit: alleen voor jou (het origineel blijft heel)")
klopt(not {x.naam: x for x in bt.opstart_lijst()}["Discord"].aan, "opstarten: Discord staat nu uit")
bt.zet_opstart({x.naam: x for x in bt.opstart_lijst()}["Discord"], True)
klopt(not (eigen / "discord.desktop").exists() and {x.naam: x for x in bt.opstart_lijst()}["Discord"].aan,
      "opstarten weer aan: zoals het was")
bt.zet_opstart(lijst["Notities"], False)
klopt("Hidden=true" in (eigen / "notities.desktop").read_text() and "Exec=notities" in (eigen / "notities.desktop")
      .read_text(), "opstarten uit (eigen programma): Hidden=true, de rest blijft")
# Een eigen aangepaste versie van een systeem-programma (andere opdracht, commentaar) blijft heel.
aangepast = "# mijn eigen versie\n[Desktop Entry]\nType=Application\nName=Discord\nExec=discord --start-minimized\n"
schrijf(eigen / "discord.desktop", aangepast)
d = {x.naam: x for x in bt.opstart_lijst()}["Discord"]
bt.zet_opstart(d, False)
tekst = (eigen / "discord.desktop").read_text()
klopt("Exec=discord --start-minimized" in tekst and "# mijn eigen versie" in tekst and "Hidden=true" in tekst,
      "opstarten uit (eigen aangepaste versie): eigen opdracht en commentaar blijven, alleen Hidden=true erbij")
bt.zet_opstart({x.naam: x for x in bt.opstart_lijst()}["Discord"], True)
tekst = (eigen / "discord.desktop").read_text()
klopt((eigen / "discord.desktop").exists() and "Exec=discord --start-minimized" in tekst and "Hidden=false" in tekst,
      "opstarten weer aan (eigen aangepaste versie): het bestand blijft, met Hidden=false")
klopt(not list(eigen.glob(".*bugos-nieuw")), "opstarten: geen tijdelijke bestanden achtergebleven")
# B391: a name can be 255 bytes long, and the temporary name beside it was longer than the name itself.
_long = eigen / ("n" * 247 + ".desktop")
schrijf(_long, "[Desktop Entry]\nType=Application\nName=Long\nExec=long\n")
try:
    bt.zet_opstart({x.naam: x for x in bt.opstart_lijst()}["Long"], False)
except OSError as e:
    print(e)
klopt("Hidden=true" in _long.read_text(), "B391: a program with a file name of 255 bytes can be switched off too")
_long.unlink()
# U075: staat een systeem-programma voor de hele computer uit (Hidden=true), dan kun je hem voor jezelf aanzetten.
schrijf(etc / "chat.desktop", "[Desktop Entry]\nType=Application\nName=Chat\nExec=chat --stil\nHidden=true\n")
c = {x.naam: x for x in bt.opstart_lijst()}["Chat"]
klopt(not c.aan, "U075: systeem-programma met Hidden=true staat uit")
bt.zet_opstart(c, True)
tekst = (eigen / "chat.desktop").read_text() if (eigen / "chat.desktop").exists() else ""
klopt({x.naam: x for x in bt.opstart_lijst()}["Chat"].aan and "Exec=chat --stil" in tekst and "Hidden=false" in tekst,
      "U075: aanzetten maakt een eigen kopie met Hidden=false (en hij staat echt aan)")
bt.zet_opstart({x.naam: x for x in bt.opstart_lijst()}["Chat"], False)
klopt(not {x.naam: x for x in bt.opstart_lijst()}["Chat"].aan, "U075: en weer uit")
# C-16: technische onderdelen van het systeem staan niet bij Opstarten, wat er wel staat heet gewoon; een eigen
# opstartprogramma met zo'n naam blijft altijd staan.
schrijf(etc / "org.kde.kunifiedpush-distributor.desktop",
        "[Desktop Entry]\nType=Application\nName=Geünificeerde push-verdeler\nExec=x\n")
schrijf(etc / "vboxclient.desktop", "[Desktop Entry]\nType=Application\nName=vboxclient\nExec=VBoxClient-all\n")
schrijf(etc / "org.kde.kdeconnect.daemon.desktop", "[Desktop Entry]\nType=Application\nExec=kdeconnectd\n")
schrijf(eigen / "spice-vdagent.desktop", "[Desktop Entry]\nType=Application\nName=Mijn spice\nExec=mijn-spice\n")
_n16 = [x.naam for x in bt.opstart_lijst()]
klopt("Geünificeerde push-verdeler" not in _n16 and "vboxclient" not in _n16
      and "KDE Connect (je telefoon koppelen)" in _n16 and "org.kde.kdeconnect.daemon" not in _n16
      and "Mijn spice" in _n16,
      f"C-16: Opstarten zonder technische onderdelen, met gewone namen, en je eigen programma's blijven ({_n16})")
for _w16 in ("org.kde.kunifiedpush-distributor.desktop", "vboxclient.desktop", "org.kde.kdeconnect.daemon.desktop"):
    (etc / _w16).unlink()
(eigen / "spice-vdagent.desktop").unlink()
bt.zet_opstart({x.naam: x for x in bt.opstart_lijst()}["Chat"], True)
klopt({x.naam: x for x in bt.opstart_lijst()}["Chat"].aan, "U075: na uit weer aan: staat aan")

# U125: wat BugOS start, krijgt zijn eigen systemd-scope (zoals KDE dat doet): dan staat het in Taakbeheer onder
# zijn eigen naam, en niet onder wie het startte (het snelmenu, Welkom, Instellingen).
import bugos_base  # noqa: E402

_rt = TMP / "runtime"
(_rt / "systemd").mkdir(parents=True)
(_rt / "systemd" / "private").write_text("")
_apps = TMP / "share-u125" / "applications"
_apps.mkdir(parents=True)
(_apps / "bugos-settings.desktop").write_text("[Desktop Entry]\nName=Settings\nExec=bugos-settings\n")
_oud_env = {k: os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "XDG_DATA_DIRS")}
os.environ.update(XDG_RUNTIME_DIR=str(_rt), XDG_DATA_DIRS=str(TMP / "share-u125"))
_which = bugos_base.shutil.which
bugos_base.shutil.which = lambda n, *a, **k: "/usr/bin/" + n
_cmd = bugos_base.eigen_plek(("bugos-settings", "tijd"))
_niet = bugos_base.eigen_plek(("pkexec", "bugos-updates", "nu"))
(_apps / "rare naam+x.desktop").write_text("[Desktop Entry]\nName=X\nExec=x\n")
_raar = bugos_base.eigen_plek(("rare naam+x",))
bugos_base.shutil.which = _which
for _k, _v in _oud_env.items():
    if _v is None:
        os.environ.pop(_k, None)
    else:
        os.environ[_k] = _v
_eenheid = _cmd[5].split("=", 1)[1] if len(_cmd) > 6 else ""
klopt(_cmd[:3] == ["systemd-run", "--user", "--scope"] and _cmd[-2:] == ["bugos-settings", "tijd"]
      and bt.soort_van(f"/user.slice/user-1000.slice/user@1000.service/app.slice/{_eenheid}")[:2] == ("app", "bugos-settings")
      and _niet == ["pkexec", "bugos-updates", "nu"],
      f"U125: Instellingen starten in een eigen scope, die Taakbeheer als 'Instellingen' ziet ({_eenheid})")
klopt(_raar == ["rare naam+x"], "U146: een naam die systemd niet toestaat (spatie, +): gewoon starten, niet via systemd-run")

# 7b. Advanced views (data): every number comes from a second fake /proc and /sys, nothing is stopped or changed on
# this computer (signals and renice are replaced by recorders).
import dataclasses as _dc  # noqa: E402
import signal as _signal  # noqa: E402
import types as _types  # noqa: E402

PROC2, SYS2 = TMP / "proc2", TMP / "sys2"
FF2 = f"{GEBRUIKER}/app.slice/app-flatpak-org.mozilla.firefox-999.scope"


def _vang(vraag):
    """What it gives, or what went wrong: a check that fails says so, and the others go on."""
    try:
        return vraag()
    except Exception as e:  # noqa: BLE001
        return repr(e)


def proc2(pid: int, naam: str, groep: str, ppid: int = 1, tijd: int = 10, nice: int = 0, threads: int = 1,
          start: int = 100, io: tuple[int, int] | None = (0, 0), uid: int | None = None, cmd: str = "",
          staat: str = "S", job: int = 0, terminal: int = 0) -> None:
    velden = [staat, str(ppid), str(job), "0", str(terminal), "-1", str(0x00400100), "0", "0", "0", "0", str(tijd), "0", "0", "0",
              str(20 + nice), str(nice), str(threads), "0", str(start), "1000000", "2500"] + ["0"] * 10
    schrijf(PROC2 / str(pid) / "stat", f"{pid} ({naam}) " + " ".join(velden) + "\n")
    schrijf(PROC2 / str(pid) / "task" / str(pid) / "stat", f"{pid} ({naam}) " + " ".join(velden) + "\n")
    schrijf(PROC2 / str(pid) / "cgroup", f"0::{groep}\n")
    schrijf(PROC2 / str(pid) / "smaps_rollup", "Rss: 10000 kB\nPss: 6000 kB\nPrivate_Clean: 1000 kB\n"
                                                "Private_Dirty: 3000 kB\n")
    schrijf(PROC2 / str(pid) / "cmdline", cmd.replace(" ", "\0") + "\0" if cmd else "")
    if uid is not None:
        schrijf(PROC2 / str(pid) / "status", f"Name:\t{naam}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
    if io is not None:
        schrijf(PROC2 / str(pid) / "io", f"rchar: 1\nwchar: 2\nread_bytes: {io[0]}\nwrite_bytes: {io[1]}\n")


def stat2(cpu0: tuple[int, int], cpu1: tuple[int, int]) -> None:
    bezig, rust = cpu0[0] + cpu1[0], cpu0[1] + cpu1[1]
    schrijf(PROC2 / "stat", f"cpu  {bezig} 0 0 {rust} 0 0 0 0 0 0\ncpu0 {cpu0[0]} 0 0 {cpu0[1]} 0 0 0 0 0 0\n"
                            f"cpu1 {cpu1[0]} 0 0 {cpu1[1]} 0 0 0 0 0 0\n")


def schijven2(gelezen: int, geschreven: int, ms: int) -> None:
    schrijf(PROC2 / "diskstats", f" 259 0 nvme0n1 10 0 {gelezen} 0 10 0 {geschreven} 0 0 {ms} 0 0 0\n"
                                 " 259 1 nvme0n1p1 10 0 99999 0 10 0 99999 0 0 99999 0 0 0\n")


def netwerk2(binnen: int, buiten: int) -> None:
    schrijf(PROC2 / "net" / "dev", "Inter-|   Receive\n face |bytes\n"
                                   "    lo: 999 1 0 0 0 0 0 0 999 1 0 0 0 0 0 0\n"
                                   f"wlp2s0: {binnen} 10 0 0 0 0 0 0 {buiten} 8 0 0 0 0 0 0\n"
                                   "  eth0: 5000 10 0 0 0 0 0 0 3000 8 0 0 0 0 0 0\n")


stat2((1000, 9000), (1000, 9000))
schijven2(1000, 2000, 500)
netwerk2(10_000, 4_000)
schrijf(PROC2 / "meminfo", "MemTotal: 16000000 kB\nMemFree: 2000000 kB\nMemAvailable: 9000000 kB\nBuffers: 500000 kB\n"
                           "Cached: 6000000 kB\nSReclaimable: 500000 kB\nDirty: 100000 kB\nWriteback: 0 kB\n"
                           "SwapTotal: 8000000 kB\nSwapFree: 7000000 kB\nShmem: 300000 kB\nCommitted_AS: 12000000 kB\n"
                           "CommitLimit: 16000000 kB\nHugePages_Total: 0\n")
schrijf(SYS2 / "class" / "net" / "wlp2s0" / "operstate", "up\n")
(SYS2 / "class" / "net" / "wlp2s0" / "wireless").mkdir(parents=True)
(SYS2 / "class" / "net" / "wlp2s0" / "device").mkdir()
(SYS2 / "class" / "net" / "eth0" / "device").mkdir(parents=True)
schrijf(SYS2 / "class" / "net" / "eth0" / "operstate", "down\n")   # a cable that is not plugged in
proc2(10, "firefox", FF2, tijd=300, threads=40, io=(1_000_000, 0), cmd="/app/lib/firefox/firefox --new-window")
proc2(11, "Isolated Web Co", FF2, ppid=10, tijd=100, threads=20, nice=5, io=(0, 0))
proc2(12, "Web Content", FF2, ppid=11, tijd=50, threads=10, io=(0, 0))
proc2(13, "Socket Process", FF2, ppid=10, tijd=5, threads=4, io=(0, 0))
proc2(20, "plasmashell", f"{GEBRUIKER}/session.slice/plasma-plasmashell.service", tijd=40, threads=30)
proc2(30, "NetworkManager", "/system.slice/NetworkManager.service", tijd=7, io=None, uid=4321)
schrijf(SYS2 / "fs" / "cgroup" / FF2.lstrip("/") / "cpu.weight", "33\n")

_oud_omgeving = {k: os.environ.get(k) for k in ("BUGOS_PROC", "BUGOS_SYS")}
os.environ.update(BUGOS_PROC=str(PROC2), BUGOS_SYS=str(SYS2))
_klok = [1000.0]
_echte_tijd = bt.time
bt.time = _types.SimpleNamespace(**{n: getattr(_echte_tijd, n) for n in dir(_echte_tijd) if not n.startswith("_")})
bt.time.monotonic = lambda: _klok[0]
try:
    _p2 = {p.pid: p for p in bt.processen()}
    klopt(_p2[10].threads == 40 and _p2[10].rss == 2500 * bt.PAGINA
          and _p2[10].private == 4000 * 1024 and _p2[10].io_read == 1_000_000 and _p2[30].io_read == -1,
          "advanced: threads, RSS, private memory and disk counters per process from /proc")
    _meter2 = bt.Meter()
    _m2a = _meter2.meet()
    # Two seconds later: cpu0 busy all the time, cpu1 idle; Firefox read 2 MB; the disk and Wi-Fi moved too.
    _klok[0] += 2.0
    stat2((3000, 9000), (1000, 11000))
    schijven2(1000 + 4000, 2000 + 2000, 500 + 1000)
    netwerk2(10_000 + 200_000, 4_000 + 20_000)
    proc2(10, "firefox", FF2, tijd=500, threads=40, io=(3_000_000, 0), cmd="/app/lib/firefox/firefox --new-window")
    _m2 = _meter2.meet()
    klopt([round(x) for x in _m2["cores"]] == [100, 0],
          f"advanced: processor use per core from the cpuN lines ({_m2['cores']})")
    _nvme = _m2["disks"].get("nvme0n1", {})
    klopt(list(_m2["disks"]) == ["nvme0n1"] and _nvme.get("read") == 4000 * 512 / 2 and _nvme.get("write") == 2000 * 512 / 2
          and round(_nvme.get("active", 0)) == 50,
          f"advanced: read, write and active time per whole disk, not per partition ({_m2['disks']})")
    klopt(list(_m2["nets"]) == ["wlp2s0"] and _m2["nets"]["wlp2s0"] == {"rx": 100_000.0, "tx": 10_000.0}
          and bt.net_wireless("wlp2s0") and not bt.net_wireless("eth0"),
          f"advanced: per adapter receive and send, without lo and an unplugged cable; Wi-Fi recognised ({_m2['nets']})")
    _r2 = {r.pid: r for r in _m2["processen"]}
    _ff2 = next((x for x in _m2["taken"] if x.pids and 10 in x.pids), None)
    klopt(_r2[10].disk == 1_000_000.0 and _r2[11].disk == 0.0 and _r2[30].disk == -1.0
          and _ff2 is not None and _ff2.disk == 1_000_000.0 and _ff2.threads == 74,
          "advanced: disk use per second per process (-1 when /proc/<pid>/io cannot be read), added up per program")
    klopt(_r2[10].cmdline == "/app/lib/firefox/firefox --new-window" and _r2[10].threads == 40
          and [getattr(_r2[p], "weight", None) for p in (10, 11, 12, 13, 20, 30)] == [33] * 4 + [100] * 2
          and _r2[11].ppid == 10 and _r2[10].private == 4000 * 1024 and _r2[10].staat == "S"
          and bt.state_text("S") in ("Wacht", "Sleeping") and _m2["threads"] == 40 + 20 + 10 + 4 + 30 + 1,
          "advanced: Details rows have command line, threads, parent, private memory, state and the priority of their "
          "program (the weight of its unit)")
    _mem = _m2["memory"]
    klopt(_mem["in_use"] + _mem["modified"] + _mem["standby"] + _mem["free"] == _mem["total"]
          and _mem["modified"] == 100_000 * 1024 and _mem["swap_used"] == 1_000_000 * 1024
          and _mem["committed"] == 12_000_000 * 1024 and bt.meminfo()["HugePages_Total"] == 0,
          f"advanced: memory composition (in use, modified, standby, free) adds up to the total ({_mem})")
    # B561: shared memory (games, browsers, files in /tmp) is in "Cached" of the kernel, but nobody gives it back.
    _mi = bt.meminfo()
    _shm = bt.memory_composition({**_mi, **{k: _mi[k] + 400_000_000 for k in ("Cached", "Shmem")},
                                  **{k: _mi[k] - 400_000_000 for k in ("MemFree", "MemAvailable")}})
    klopt({k: _shm[k] - _mem[k] for k in ("in_use", "modified", "standby", "cached")}
          == {"in_use": 400_000_000, "modified": 0, "standby": 0, "cached": 0}
          and _mem["in_use"] == _m2["geheugen_gebruikt"] and _mem["standby"] + _mem["modified"] + _mem["free"] == _mem["available"]
          and _mem["cached"] == 6_700_000 * 1024,
          f"B561: 400 MB of shared memory counts as in use, not as cache, and 'In use' is one number on the page "
          f"({_shm}, {_m2['geheugen_gebruikt']})")
    # Right after the start there is more free than the kernel calls available: nothing goes below zero.
    _new = bt.memory_composition({"MemTotal": 16000, "MemFree": 15000, "MemAvailable": 14800, "Cached": 500, "Dirty": 20})
    klopt(_new["in_use"] + _new["modified"] + _new["standby"] + _new["free"] == 16000 and min(_new.values()) >= 0,
          f"B561: also with nearly everything free the parts add up ({_new})")
    _h = {h.naam: h for h in _m2["history"]}
    _hff = _h.get(_ff2.naam) if _ff2 else None
    klopt(_hff is not None and _hff.running and abs(_hff.cpu_time - (500 + 100 + 50 + 5) / bt.CLK_TCK) < 1e-9
          and _hff.disk_total == 3_000_000,
          "App history: processor time and disk use per program")
    # Firefox is closed: it stays in App history (closed), like Windows.
    for _pid in (10, 11, 12, 13):
        shutil.rmtree(PROC2 / str(_pid))
    _klok[0] += 2.0
    stat2((5000, 9000), (1000, 13000))
    _h = {h.naam: h for h in _meter2.meet()["history"]}
    # B559: two disks. The system disk has worked an hour in all and sleeps now; the disk with the games is busy all the
    # time. 'Busy' is about the busiest disk now, not about the one that did most since the computer started. And a
    # stick that is pulled out does not make the disks that stay look idle.
    _stat_559 = "8 {} {} 9 0 {} 0 9 0 0 0 0 {} 0 0 0\n".format
    schrijf(PROC2 / "diskstats", _stat_559(0, "sda", 900_000, 3_600_000) + _stat_559(16, "sdb", 0, 5_000)
            + _stat_559(32, "sdc", 800_000, 9))
    _meter559 = bt.Meter()
    _meter559.meet()
    _klok[0] += 2.0
    stat2((7000, 9000), (1000, 15000))
    schrijf(PROC2 / "diskstats", _stat_559(0, "sda", 900_000, 3_600_000) + _stat_559(16, "sdb", 40_000, 7_000))
    _m559 = _meter559.meet()
    klopt(round(_m559["schijf_bezig"]) == 100 and _m559["schijf"] == 40_000 * 512 / 2,
          f"B559: Disk: busy and speed are those of the disk that works now ({_m559['schijf_bezig']:.0f}%, "
          f"{_m559['schijf']:.0f} bytes per second; per disk {_m559['disks']})")
    # B560: only adapters with a real device count. What goes through a VPN, a bridge or a container goes over a real
    # adapter too, so it would count twice. A virtual machine, a phone on USB or Bluetooth and a mobile modem are real.
    _real_560 = ("wlp2s0", "enp1s0", "usb0", "bnep0", "wwan0")
    _virtual_560 = ("lo", "home", "proton0", "tailscale0", "ppp0", "tun0", "wg0", "docker0", "br-lan", "virbr0", "veth1a2b")
    for _n in _real_560 + _virtual_560:
        (SYS2 / "class" / "net" / _n).mkdir(parents=True, exist_ok=True)
        schrijf(SYS2 / "class" / "net" / _n / "operstate", "up\n" if _n in ("wlp2s0", "enp1s0") else "unknown\n")
        if _n in _real_560:
            (SYS2 / "class" / "net" / _n / "device").mkdir(exist_ok=True)

    def adapters_560(each: int) -> None:
        schrijf(PROC2 / "net" / "dev", "Inter-|   Receive\n face |bytes\n"
                + "".join(f"{n}: {each} 9 0 0 0 0 0 0 {each // 10} 8 0 0 0 0 0 0\n" for n in _real_560 + _virtual_560))

    adapters_560(5_000_000)
    _meter560 = bt.Meter()
    _meter560.meet()
    _klok[0] += 2.0
    stat2((9000, 9000), (1000, 17000))
    adapters_560(6_000_000)
    _m560 = _meter560.meet()
    klopt(tuple(_m560["nets"]) == _real_560 and _m560["binnen"] == 500_000 * len(_real_560)
          and _m560["buiten"] == 50_000 * len(_real_560),
          f"B560: a VPN, a bridge and a container do not count next to the real adapters ({list(_m560['nets'])}, "
          f"{_m560['binnen']:.0f} in and {_m560['buiten']:.0f} out per second)")
    klopt(_hff is not None and _hff.naam in _h and not _h[_hff.naam].running
          and _h[_hff.naam].cpu_time == _hff.cpu_time,
          "App history: a program that closed stays in the list, with what it used")
    proc2(10, "firefox", FF2, tijd=500, threads=40, io=(3_000_000, 0), cmd="/app/lib/firefox/firefox --new-window")
    proc2(11, "Isolated Web Co", FF2, ppid=10, tijd=100, threads=20, nice=5, io=(0, 0))
    proc2(12, "Web Content", FF2, ppid=11, tijd=50, threads=10, io=(0, 0))
    proc2(13, "Socket Process", FF2, ppid=10, tijd=5, threads=4, io=(0, 0))
    # A program that starts a short helper every second (an editor running git, a browser's utility processes):
    # App history keeps adding up what they used, but does not keep every process that ever ran in memory.
    _hist = bt.AppHistory()
    _editor = bt.Taak("app:editor", "Editor", "", "app", "app-editor.scope", pids=[])
    _main = bt.Proces(500, "editor", 1, 100, 0, True, "", start=50, io_read=1000, io_write=0)
    for _i in range(3000):
        _helper = bt.Proces(10_000 + _i, "git", 500, 2, 0, True, "", start=60 + _i, io_read=10, io_write=5)
        _editor.pids = [500, _helper.pid]
        _hrows = _hist.update([_editor], [_main, _helper])
    _kept = sum(len(b) for b in _hist.per_app.values())
    klopt(_kept <= 10 and abs(_hrows[0].cpu_time - (100 + 3000 * 2) / bt.CLK_TCK) < 1e-9
          and _hrows[0].disk_total == 1000 + 3000 * 15,
          f"App history: processes that ended are added up per program, not kept one by one ({_kept} kept "
          f"after 3000 helpers; {_hrows[0].cpu_time:.2f} s, {_hrows[0].disk_total} bytes)")

    # Graphics cards: amdgpu tells load and video memory; Intel tells nothing (left out, not 0 %); a connector is
    # not a card.
    _drm = SYS2 / "class" / "drm"
    schrijf(_drm / "card0" / "device" / "vendor", "0x1002\n")
    schrijf(_drm / "card0" / "device" / "gpu_busy_percent", "37\n")
    schrijf(_drm / "card0" / "device" / "mem_info_vram_used", f"{512 * 1024 * 1024}\n")
    schrijf(_drm / "card0" / "device" / "mem_info_vram_total", f"{8 * 1024 ** 3}\n")
    schrijf(_drm / "card1" / "device" / "vendor", "0x8086\n")
    (_drm / "card0-HDMI-A-1").mkdir(parents=True)
    _g = bt.gpu_stats()
    klopt(len(_g) == 1 and _g[0].card == "card0" and _g[0].vendor == "amd" and _g[0].busy == 37.0
          and _g[0].vram_used == 512 * 1024 * 1024 and _g[0].vram_total == 8 * 1024 ** 3,
          f"GPU: amdgpu load and video memory; Intel and connectors left out ({_g})")
    # The memory breakdown: system memory the graphics card borrowed (amdgpu GTT; a connector and Intel add nothing)
    # and compressed swap (zram mm_stat, third number).
    schrijf(_drm / "card0" / "device" / "mem_info_gtt_used", f"{300 * 1024 * 1024}\n")
    schrijf(SYS2 / "block" / "zram0" / "mm_stat", f"4096 2048 {50 * 1024 * 1024} 0 {60 * 1024 * 1024} 0 0 0 0\n")
    klopt(bmem.gpu_system_memory() == 300 * 1024 * 1024 and bmem.zram_memory() == 50 * 1024 * 1024,
          f"memory breakdown: GTT of the graphics card and zram read from /sys "
          f"({bmem.gpu_system_memory()}, {bmem.zram_memory()})")
    # The memory log (bugos-memory-log, every five minutes): one line with the parts, 'no program' and the biggest
    # processes.
    _memproc = TMP / "memproc"
    schrijf(_memproc / "meminfo", (PROC2 / "meminfo").read_text())
    schrijf(_memproc / "41" / "status", "Name:\tchrome\nUmask:\t0022\nVmRSS:\t  600000 kB\n")
    schrijf(_memproc / "42" / "status", "Name:\tbugos-shell\nVmRSS:\t  250000 kB\n")
    schrijf(_memproc / "43" / "status", "Name:\tkthreadd\n")   # a kernel thread: no VmRSS, left out
    os.environ["BUGOS_PROC"] = str(_memproc)
    try:
        _regel = bmem.log_line(0)
        _top = bmem.top_processes()
    finally:
        os.environ["BUGOS_PROC"] = str(PROC2)
    klopt(_regel.startswith("1970-01-01") and " in_use=" in _regel and " gpu=300M" in _regel and " zram=50M" in _regel
          and " no_program=" in _regel and _regel.endswith("| top: chrome 586M, bugos-shell 244M")
          and _top == [("chrome", 600000 * 1024), ("bugos-shell", 250000 * 1024)],
          f"memory log: one line with every part, 'no program' and the biggest processes ({_regel})")
    # Only unusual memory is worth a warning: a lot that belongs to no program, or almost none available.
    _gb = 1 << 30
    klopt(bmem.unusual({"outside_programs": 2 * _gb, "in_use": 10 * _gb}, 64 * _gb) == ""
          and bmem.unusual({"outside_programs": 30 * _gb, "in_use": 34 * _gb}, 64 * _gb) == "no_program"
          and bmem.unusual({"outside_programs": 3 * _gb, "in_use": 60 * _gb}, 64 * _gb) == "low"
          and bmem.unusual({"outside_programs": 3 * _gb, "in_use": 6 * _gb}, 8 * _gb) == ""
          and bmem.unusual({}, 0) == "",
          "memory log: unusual = at least 4 GB and 10 % belongs to no program, or under 10 % available")
    # check(): silent while normal; a warning when unusual, not again within half an hour, again after it; one notice
    # when it is back to normal. The fake /proc of the test says 30 GB in use of 64 GB, with little in programs.
    _state = TMP / "memstate" / "state"
    _leak = ("MemTotal: 67108864 kB\nMemAvailable: 35651584 kB\nAnonPages: 2097152 kB\nShmem: 65536 kB\n"
             "SUnreclaim: 262144 kB\n")
    _fine = ("MemTotal: 67108864 kB\nMemAvailable: 60000000 kB\nAnonPages: 4194304 kB\nShmem: 65536 kB\n"
             "SUnreclaim: 262144 kB\n")
    os.environ["BUGOS_PROC"] = str(_memproc)
    try:
        schrijf(_memproc / "meminfo", _fine)
        _c0 = bmem.check(1000, _state)
        schrijf(_memproc / "meminfo", _leak)
        _c1 = bmem.check(1000, _state)
        _c2 = bmem.check(1000 + 600, _state)
        _c3 = bmem.check(1000 + bmem.REPEAT_SECONDS + 1, _state)
        schrijf(_memproc / "meminfo", _fine)
        _c4 = bmem.check(5000, _state)
        _c5 = bmem.check(5300, _state)
        schrijf(_memproc / "meminfo", _leak)
        _r = subprocess.run([sys.executable, str(ROOT / "system_files/usr/libexec/bugos-memory-log")],
                            env={**os.environ, "XDG_RUNTIME_DIR": str(TMP / "memruntime"),
                                 "BUGOS_PYTHON": str(ROOT / "system_files/usr/lib/bugos/python")},
                            capture_output=True, text=True, timeout=60)
        schrijf(_memproc / "meminfo", _fine)
        _r2 = subprocess.run([sys.executable, str(ROOT / "system_files/usr/libexec/bugos-memory-log")],
                             env={**os.environ, "XDG_RUNTIME_DIR": str(TMP / "memruntime2"),
                                  "BUGOS_PYTHON": str(ROOT / "system_files/usr/lib/bugos/python")},
                             capture_output=True, text=True, timeout=60)
    finally:
        os.environ["BUGOS_PROC"] = str(PROC2)
    klopt(_c0 == ("", "") and _c1[0] == "warning" and "belongs to no program" in _c1[1] and " no_program=" in _c1[1]
          and _c2 == ("", "") and _c3[0] == "warning" and _c4[0] == "notice" and "back to normal" in _c4[1]
          and _c5 == ("", "") and not _state.exists(),
          f"memory log: silent when normal, a warning when unusual (again after half an hour), once 'back to normal' "
          f"({_c0} {_c1[0]} {_c2} {_c3[0]} {_c4[0]} {_c5})")
    klopt(_r.returncode == 0 and _r.stdout.startswith("<4>memory unusual") and "| top: chrome" in _r.stdout
          and _r2.returncode == 0 and _r2.stdout == "",
          f"bugos-memory-log: a warning line for the journal when unusual, nothing when normal "
          f"({_r.returncode} {_r.stdout[:120]!r} {_r2.stdout!r} {_r.stderr[-200:]})")
    # The temperature: amdgpu's hwmon temp1 ('edge', in millidegrees); nvidia-smi's temperature.gpu column.
    schrijf(_drm / "card0" / "device" / "hwmon" / "hwmon4" / "temp1_input", "52000\n")
    _gt = bt.gpu_stats()
    _nt7 = bt.nvidia_stats("0, 45, 1024, 8192, NVIDIA GeForce RTX 3060, 00000000:01:00.0, 63\n")
    klopt(_gt[0].temp == 52.0 and _nt7[0].temp == 63.0 and _g[0].temp is None,
          f"GPU: temperature from hwmon and nvidia-smi; unknown without a sensor ({_gt[0].temp}, {_nt7[0].temp})")
    _n = bt.nvidia_stats("0, 45, 1024, 8192, NVIDIA GeForce RTX 3060, 00000000:01:00.0\n1, [N/A], 0, 0, x, y\n")
    klopt(len(_n) == 1 and _n[0].busy == 45.0 and _n[0].vram_used == 1024 * 1024 * 1024
          and _n[0].name == "NVIDIA GeForce RTX 3060" and _n[0].slot == "0000:01:00.0"
          and _n[0].temp is None,
          f"GPU: nvidia-smi output read (load, memory, name, PCI slot); a card without numbers is skipped ({_n})")

    # Disks: what kind and which model (from /sys/block).
    schrijf(SYS2 / "block" / "nvme9n1" / "device" / "model", "Samsung SSD 980 PRO 1TB   \n")
    schrijf(SYS2 / "block" / "nvme9n1" / "size", "1953525168\n")
    schrijf(SYS2 / "block" / "sdx" / "queue" / "rotational", "1\n")
    schrijf(SYS2 / "block" / "sdy" / "queue" / "rotational", "0\n")
    schrijf(SYS2 / "block" / "sdz" / "removable", "1\n")
    _d = {n: bt.disk_device(n) for n in ("nvme9n1", "sdx", "sdy", "sdz")}
    klopt(_d["nvme9n1"].kind == "nvme" and _d["nvme9n1"].model == "Samsung SSD 980 PRO 1TB"
          and _d["nvme9n1"].size == 1953525168 * 512 and _d["sdx"].kind == "hdd" and _d["sdy"].kind == "ssd"
          and _d["sdz"].kind == "usb",
          f"disks: NVMe, hard disk, SSD and USB recognised, with model and size ({[x.kind for x in _d.values()]})")

    # Details: sorting on the new columns (threads, disk) with the same model and filter as the page.
    import bugos_tasks_ui as _tu2  # noqa: E402
    from PySide6.QtCore import Qt as _Qt2  # noqa: E402
    _klok[0] += 2.0
    stat2((7000, 9000), (1000, 15000))
    _regels2 = list(_meter2.meet()["processen"])
    _pm = _tu2.ProcesModel()
    _pf = _tu2.ProcesFilter()
    _pf.setSourceModel(_pm)
    _pm.zet(_regels2)

    def _volgorde(kolom: int, orde) -> list[int]:
        _pf.sort(kolom, orde)
        return [_pf.index(i, 0).data(_tu2.REGEL_ROL).pid for i in range(_pf.rowCount())]

    klopt(_volgorde(7, _Qt2.SortOrder.DescendingOrder) == [10, 20, 11, 12, 13, 30],
          f"Details: sorting on threads ({_volgorde(7, _Qt2.SortOrder.DescendingOrder)})")
    klopt(_volgorde(1, _Qt2.SortOrder.AscendingOrder) == [10, 11, 12, 13, 20, 30]
          and _volgorde(11, _Qt2.SortOrder.AscendingOrder)[0] == 30,
          "Details: sorting on number, and on disk (unreadable disk use sorts lowest)")
    _pf.in_command = True
    _pf.zet_zoek("new-window")
    _gevonden = [_pf.index(i, 0).data(_tu2.REGEL_ROL).pid for i in range(_pf.rowCount())]
    _pf.in_command = False
    _pf.zet_zoek("new-window")
    klopt(_gevonden == [10] and _pf.rowCount() == 0,
          f"Details: the advanced search also looks in the command line, the simple one does not ({_gevonden})")
    _pf.zet_zoek("")

    # End process tree: the deepest first, the process itself last; what is protected is skipped; a protected root
    # sends nothing at all.
    _gestuurd: list = []
    _echt_signaal = bt._signaal
    bt._signaal = lambda pid, start, sig: _gestuurd.append((pid, sig))
    try:
        _rs = {r.pid: r for r in _regels2}
        klopt([r.pid for r in bt.descendants(10, _regels2)] == [11, 13, 12], "process tree: children and grandchildren")
        _uit = bt.end_tree(_rs[10], _regels2)
        klopt([p for p, _s in _gestuurd] == [12, 13, 11, 10] and all(s == _signal.SIGTERM for _p, s in _gestuurd)
              and _uit == {"klaar": 4},
              f"End process tree: deepest first, the process itself last ({_gestuurd})")
        _gestuurd.clear()
        _regels3 = [_dc.replace(r, beschermd=True) if r.pid == 11 else r for r in _regels2]
        _uit = bt.end_tree(next(r for r in _regels3 if r.pid == 10), _regels3, hard=True)
        klopt(11 not in [p for p, _s in _gestuurd] and 12 in [p for p, _s in _gestuurd]
              and all(s == _signal.SIGKILL for _p, s in _gestuurd) and _uit.get("beschermd") == 1,
              f"End process tree: a protected process in the tree is skipped ({_gestuurd}, {_uit})")
        _gestuurd.clear()
        klopt(bt.end_tree(_rs[20], _regels2) == {"beschermd": 1} and not _gestuurd,
              "End process tree: on a part of BugOS (plasmashell) nothing is sent at all")
        _weg = _dc.replace(_rs[12], start=555)
        klopt(bt.end_tree(_weg, _regels2) == {"weg": 1} and not _gestuurd,
              "End process tree: a number that is now another process (other start time) is left alone")
    finally:
        bt._signaal = _echt_signaal

    # B607: Set priority. A nice value makes no difference between two programs: each has a unit of its own, and the
    # kernel first divides the processor between the units. So the unit gets another weight, down and up, without a
    # password. The stand-in for the user's own systemd does what the real one does (tools/fake_user_systemd.py).
    _sd = fake_user_systemd.UserSystemd(PROC2, SYS2)
    _FF_UNIT = FF2.rsplit("/", 1)[-1]
    _sd.unit(f"app.slice/{_FF_UNIT}")
    _gezegd_607: list = []
    _echt_607 = (bt.journal, getattr(bt, "PRIORITY_SECONDS", 0))
    bt.journal, bt.PRIORITY_SECONDS = _gezegd_607.append, 0.2

    def _rijen_607() -> dict:
        alle = bt.processen()
        return {r.pid: r for r in bt.details(alle, {}, bt.groepeer(alle, {}))}

    def _zet(pids: list[int], niveau: str, commands=_sd) -> tuple[str, list[str]]:
        """Set priority on these rows: (how it went, what systemd was asked)."""
        _sd.calls.clear()
        _gezegd_607.clear()
        rijen = _rijen_607()
        try:
            uit = bt.set_priority([rijen[p] for p in pids], niveau, commands)
        except Exception as e:  # noqa: BLE001  (a check that fails says why, and the others go on)
            uit = repr(e)
        return uit, list(_sd.calls)

    def _niveaus(*pids: int) -> list[str]:
        """What the list shows for these processes."""
        rijen = _rijen_607()
        return [bt.priority_level(getattr(rijen[p], "weight", 0)) for p in pids]

    try:
        klopt([w for _n, w in bt.PRIORITIES] == [932, 305, 100, 33, 2]
              and [bt.priority_level(w) for w in (10000, 932, 300, 100, 30, 2, 1, 0)] ==
              ["high", "high", "above_normal", "normal", "below_normal", "low", "low", "low"],
              "B607: the levels are the weights that the kernel gives nice -10, -5, 0, 5 and 19; a weight shows as the "
              "closest level")
        # One of its processes is chosen: the whole program gets it, so all its rows show the same level.
        _uit = [(_zet([11], n), _niveaus(10, 11, 12, 13)) for n in ("low", "high", "normal")]
        klopt([x[0] for x in _uit] == [("klaar", [f"{_FF_UNIT} CPUWeight={w}"]) for w in ("2", "932", "")]
              and [x[1] for x in _uit] == [[n] * 4 for n in ("low", "high", "normal")],
              f"B607: a program gets another share of the processor, up and down, without a password; Normal takes it off "
              f"again ({_uit})")
        # Fedora's uresourced gives a program that plays sound more, and takes that off again after the sound.
        _zet([10], "low")
        _sd.sound(_FF_UNIT)
        _tijdens = _niveaus(10)
        _sd.sound(_FF_UNIT, False)
        _na = _niveaus(10)
        _sd.sound(_sd.unit("app.slice/app-mpv-1.scope").rsplit("/", 1)[-1])
        klopt(_tijdens == _na == ["low"] and _sd.weight("app-mpv-1.scope") == 300 and _zet([10], "high")[0] == "klaar"
              and _niveaus(10) == ["high"],
              f"B607: a program keeps the priority that you gave it, also when it plays sound; you can still change it "
              f"({_tijdens}, {_na}, {_niveaus(10)})")
        klopt(_zet([20], "low") == ("beschermd", []) and _zet([30], "low") == ("beschermd", []),
              "B607: never for a part of BugOS or for what is not yours")
        _oude = _dc.replace(_rijen_607()[10], start=1)
        _sd.calls.clear()
        klopt(_vang(lambda: bt.set_priority([_oude], "low", _sd)) == "weg" and not _sd.calls,
              "B607: not for a number that another program has now")

        # What you start in a terminal shares the unit of that terminal: that program gets a unit of its own, with what it
        # started. Meanwhile one child ends (46) and another one starts (47).
        _KONS = "app-org.kde.konsole-5a.scope"
        _kons = _sd.unit(f"app.slice/{_KONS}")
        for _pid, _naam, _ouder, _start, _job, _tty in (
                (40, "konsole", 1, 200, 40, 0), (41, "bash", 40, 210, 41, 34816), (42, "make", 41, 220, 42, 34816),
                (43, "gcc", 42, 230, 42, 34816), (44, "sleep", 41, 225, 44, 34816), (45, "server", 1, 240, 45, 0),
                (46, "cc1", 43, 235, 42, 34816), (48, "kioworker", 40, 205, 40, 0)):
            proc2(_pid, _naam, _kons, ppid=_ouder, start=_start, job=_job, terminal=_tty)
        _sd.meanwhile = [lambda: None, lambda: (
            shutil.rmtree(PROC2 / "46"), proc2(47, "as", _kons, ppid=43, start=250, job=42, terminal=34816))]
        _uit, _vragen_607 = _zet([42], "low")
        _nieuw = (_vragen_607 or ["- -"])[0].split()[1]
        klopt(_uit == "apart" and re.fullmatch(r"app-org\.kde\.konsole-[0-9a-f]+\.scope", _nieuw) is not None
              and _vragen_607 == [f"start {_nieuw} 42 2", f"attach {_nieuw} 43", f"attach {_nieuw} 46",
                                  f"attach {_nieuw} 47"]
              and _niveaus(42, 43, 47) == ["low"] * 3 and _niveaus(40, 41, 44, 45, 48) == ["normal"] * 5,
              f"B607: a program in a terminal gets a unit of its own with everything it started, and the rest of the "
              f"terminal stays as it was ({_uit}, {_vragen_607})")
        klopt(_rijen_607()[42].groep == f"{GEBRUIKER}/app.slice/{_nieuw}"
              and [sorted(x.pids) for x in bt.groepeer(bt.processen(), {}) if x.sleutel == "org.kde.konsole"] ==
              [[40, 41, 42, 43, 44, 45, 47, 48]],
              "B607: the list still shows it under its terminal, so End task on the terminal finds it")
        klopt(_zet([43], "high") == ("klaar", [f"{_nieuw} CPUWeight=932"]) and _niveaus(42, 43, 47) == ["high"] * 3,
              "B607: the next time that unit just gets another weight")
        klopt(_zet([41], "normal") == ("apart", []) and _niveaus(41, 44) == ["normal"] * 2,
              "B607: nothing to do for a program that shares a unit with the weight that you choose")
        _uit = {p: _zet([p], "below_normal") for p in (45, 41, 48)}
        klopt([_uit[p][0] for p in (45, 41, 48)] == ["apart", "apart", "klaar"]
              and [x.split()[0] + " " + x.split()[2] for x in _uit[45][1] + _uit[41][1]] == ["start 45", "start 41", "attach 44"]
              and _uit[48][1] == [f"{_KONS} CPUWeight=33"] and _niveaus(42) == ["high"],
              f"B607: also a program that left its terminal, or a whole tab; the terminal's own processes belong to the "
              f"terminal ({_uit})")
        # The row of a program with several processes: every unit of it, so its rows show one level.
        _uit = _zet([40, 41, 42, 43, 44, 45, 47, 48], "above_normal")
        klopt(_uit[0] == "klaar" and len(_uit[1]) == 4 and all(x.endswith(" CPUWeight=305") for x in _uit[1])
              and set(_niveaus(40, 41, 42, 43, 44, 45, 47, 48)) == {"above_normal"},
              f"B607: the whole program at once: every unit of it ({_uit})")
        # A program in a box (an app from a .deb) shares the unit of the box, which does not stand next to the other programs.
        _box = _sd.unit("user.slice/libpod-0a1b.scope") + "/container"
        proc2(50, "distrobox-init", _box, start=300, job=50)
        proc2(51, "gimp", _box, start=310, job=51)
        _uit = _zet([51], "low")
        klopt(_uit[0] == "apart" and len(_uit[1]) == 1 and _uit[1][0].startswith("start app-gimp-")
              and _niveaus(51, 50) == ["low", "normal"],
              f"B607: a program in a box gets a unit of its own, next to the other programs ({_uit})")

        # It did not work: that is said, and the reason goes to the journal. Systemd says no; there is no such weight.
        proc2(60, "lost", f"{GEBRUIKER}/app.slice/app-lost-1.scope")
        _uit = _zet([60], "low")
        klopt(_uit[0] == "fout" and len(_gezegd_607) == 1 and "Unit app-lost-1.scope not found" in _gezegd_607[0]
              and "lost (60)" in _gezegd_607[0], f"B607: systemd refuses: the reason is in the journal ({_uit}, {_gezegd_607})")
        _sd.controller = False
        _sd.unit("app.slice/app-lost-1.scope")
        _uit = _zet([60], "low")
        klopt(_uit[0] == "fout" and len(_gezegd_607) == 1 and "cpu.weight" in _gezegd_607[0],
              f"B607: systemd says yes but nothing changed: that is not 'done' ({_uit}, {_gezegd_607})")
        _sd.controller = True
        proc2(61, "short", _kons, ppid=41, start=260, job=61, terminal=34816)
        _sd.meanwhile = [lambda: shutil.rmtree(PROC2 / "61")]
        klopt(_zet([61], "low")[0] == "weg" and not _gezegd_607, f"B607: the program ended meanwhile ({_gezegd_607})")
        _dicht = bt.Commands()
        _dicht.stop()
        klopt(_zet([10], "low", _dicht) == ("fout", []) and not _gezegd_607,
              f"B546: nothing starts any more for a closed window ({_gezegd_607})")
    finally:
        bt.journal, bt.PRIORITY_SECONDS = _echt_607
        for _pid in (40, 41, 42, 43, 44, 45, 47, 48, 50, 51, 60):
            shutil.rmtree(PROC2 / str(_pid), ignore_errors=True)

    # Users: per account from 1000 up, yours first.
    _echt_uid = bt.mijn_uid
    bt.mijn_uid = lambda: 1001
    try:
        _ur = [bt.ProcesRegel(1, "a", 1000, "", "", 10.0, 100, False, False, 1, disk=50.0),
               bt.ProcesRegel(2, "b", 1001, "", "", 5.0, 200, True, False, 1, disk=-1.0),
               bt.ProcesRegel(3, "c", 1001, "", "", 1.0, 300, True, False, 1, disk=10.0),
               bt.ProcesRegel(4, "d", 0, "", "", 50.0, 900, False, True, 1)]
        _u = bt.users(_ur)
    finally:
        bt.mijn_uid = _echt_uid
    klopt([u.uid for u in _u] == [1001, 1000] and _u[0].jij and _u[0].processen == 2 and _u[0].processor == 6.0
          and _u[0].geheugen == 500 and _u[0].disk == 10.0,
          f"Users: per person (not root), yours first, processes, processor, memory and disk added up ({_u})")
finally:
    bt.time = _echte_tijd
    for _k, _v in _oud_omgeving.items():
        os.environ[_k] = _v

# Services through a fake systemctl: JSON first, the plain table when JSON does not work, the unit files for the
# startup type; protected services are never started or stopped.
_nep = TMP / "nep-systemctl"
_log = TMP / "systemctl.log"
schrijf(_nep, f"""#!{sys.executable}
import json, os, sys
a = sys.argv[1:]
open({str(_log)!r}, "a").write(" ".join(a) + "\\n")
user = "--user" in a
if os.environ.get("NEP_PLAIN") and "--output=json" in a:
    sys.exit(1)
if a and a[-2:-1] == ["--"]:
    if a[-1] == "locked.service":
        sys.stderr.write("Failed to stop locked.service: Access denied\\n")
        sys.exit(1)
    if a[-1] == "broken.service":
        sys.stderr.write("Job for broken.service failed because the control process exited with error code.\\n"
                         "See \\"systemctl status broken.service\\" and \\"journalctl -xeu broken.service\\" for details.\\n")
        sys.exit(3)
    sys.exit(0)
units = ([{{"unit": "pipewire.service", "load": "loaded", "active": "active", "sub": "running", "description": "Sound"}},
          {{"unit": "syncthing.service", "load": "loaded", "active": "inactive", "sub": "dead",
           "description": "Syncthing"}}] if user else
         [{{"unit": "NetworkManager.service", "load": "loaded", "active": "active", "sub": "running",
           "description": "Network Manager"}},
          {{"unit": "systemd-journald.service", "load": "loaded", "active": "active", "sub": "running",
           "description": "Journal"}},
          {{"unit": "getty@tty1.service", "load": "loaded", "active": "active", "sub": "running", "description": "TTY"}},
          {{"unit": "broken.service", "load": "loaded", "active": "failed", "sub": "failed", "description": "Broken"}},
          {{"unit": "ntpd.service", "load": "not-found", "active": "inactive", "sub": "dead", "description": "ntpd.service"}},
          {{"unit": "removed.service", "load": "not-found", "active": "active", "sub": "running", "description": "Removed"}},
          {{"unit": "nfs-server.service", "load": "masked", "active": "inactive", "sub": "dead",
           "description": "nfs-server.service"}}])
files = ([{{"unit_file": "syncthing.service", "state": "enabled"}}] if user else
         [{{"unit_file": "NetworkManager.service", "state": "enabled"}}, {{"unit_file": "sshd.service", "state": "disabled"}},
          {{"unit_file": "getty@.service", "state": "static"}}, {{"unit_file": "hidden.service", "state": "masked"}},
          {{"unit_file": "nfs-server.service", "state": "masked"}}])
if "list-units" in a:
    rows = units
elif "list-unit-files" in a:
    rows = files
else:
    sys.exit(1)
if "--output=json" in a:
    print(json.dumps(rows))
elif "list-units" in a:
    for r in rows:
        print(("\\u25cf " if r["active"] == "failed" else "  ") + " ".join([r["unit"], r["load"], r["active"], r["sub"],
                                                                          r["description"]]))
else:
    for r in rows:
        print(r["unit_file"], r["state"], r["state"])
""")
_nep.chmod(0o755)
os.environ["BUGOS_SYSTEMCTL"] = str(_nep)
_s_json = {d.name: d for d in bt.services(False) + bt.services(True)}
os.environ["NEP_PLAIN"] = "1"
_s_plain = {d.name: d for d in bt.services(False) + bt.services(True)}
os.environ.pop("NEP_PLAIN")


def _diensten_samen(s: dict) -> tuple:
    return tuple(sorted((d.name, d.active, d.sub, d.user, d.enabled, d.protected, d.description) for d in s.values()))


klopt(sorted(_s_json) == ["NetworkManager.service", "broken.service", "getty@tty1.service", "nfs-server.service",
                          "pipewire.service", "removed.service", "sshd.service", "syncthing.service",
                          "systemd-journald.service"],
      f"Services: system and user services, installed but not started ones too; no templates, none that only another "
      f"service names (B563: ntpd), unless it still runs ({sorted(_s_json)})")
klopt(_diensten_samen(_s_json) == _diensten_samen(_s_plain),
      "Services: the plain table (older systemd without JSON) gives the same list")
klopt(_s_json["systemd-journald.service"].protected and _s_json["getty@tty1.service"].protected
      and _s_json["pipewire.service"].protected and not _s_json["NetworkManager.service"].protected
      and not _s_json["syncthing.service"].protected,
      "Services: parts of the system (journal, login prompt, sound) are protected")
klopt(_s_json["sshd.service"].active == "inactive" and _s_json["sshd.service"].enabled == "disabled"
      and _s_json["NetworkManager.service"].enabled == "enabled" and _s_json["syncthing.service"].user
      and bt.service_state_text(_s_json["broken.service"]) in ("Mislukt", "Failed")
      and bt.service_state_text(_s_json["NetworkManager.service"]) in ("Draait", "Running")
      and bt.service_startup_text(_s_json["sshd.service"]) in ("Handmatig", "Manual"),
      "Services: state and startup type in plain words")
klopt(all(bt.service_state_text(bt.Service("x.service", "", "loaded", a, "running")) in ("Draait", "Running")
          and bt.service_running(bt.Service("x.service", "", "loaded", a, "running"))
          for a in ("reloading", "refreshing")),
      "Services: a service that is reloading its configuration shows Running, not Stopped")
klopt(bt.service_command(_s_json["syncthing.service"], "restart") == [str(_nep), "--user", "restart", "--",
                                                                      "syncthing.service"]
      and bt.service_command(_s_json["NetworkManager.service"], "stop") == [str(_nep), "stop", "--",
                                                                             "NetworkManager.service"],
      "Services: your own through systemctl --user, the computer's through systemctl (polkit asks the password)")
_fouten_cmd = []
for _dienst, _actie in ((_s_json["systemd-journald.service"], "stop"), (_s_json["pipewire.service"], "restart"),
                        (bt.Service("evil.service", "", protected=False), "kill"),
                        (bt.Service("x.service; rm -rf", "", protected=False), "stop"),
                        (bt.Service("systemd-logind.service", "", protected=False), "stop")):
    try:
        bt.service_command(_dienst, _actie)
    except (ValueError, PermissionError) as _e:
        _fouten_cmd.append(type(_e).__name__)
klopt(_fouten_cmd == ["PermissionError", "PermissionError", "ValueError", "ValueError", "PermissionError"],
      f"Services: protected services, odd actions and odd names are refused ({_fouten_cmd})")
# B547: these end in a restart of the computer (all of them are in the image; the last one is the program behind a
# restart with kexec). Services never starts them. What you may well want to start or stop stays possible.
def _can_547(name: str) -> bool:
    try:
        return bool(bt.service_command(bt.Service(name + ".service", "", "loaded", "inactive", "dead"), "start"))
    except PermissionError:
        return False


_restart_547 = [x for x in ("selinux-autorelabel", "selinux-autorelabel-mark", "dnf5-offline-transaction",
                            "dnf5-offline-transaction-cleanup", "packagekit-offline-update", "system-update-cleanup",
                            "systemd-reboot", "plymouth-kexec") if _can_547(x)]
_normal_547 = [x for x in ("cups", "NetworkManager", "sshd", "chronyd", "libvirt-guests", "tailscaled", "dnf-makecache",
                           "bluetooth", "docker") if not _can_547(x)]
klopt(not _restart_547 and not _normal_547,
      f"B547: Services does not start what restarts the computer (still possible: {_restart_547}; not possible any more: "
      f"{_normal_547})")
_log.write_text("")
_ok1 = bt.service_action(_s_json["NetworkManager.service"], "restart")
_ok2 = bt.service_action(_s_json["broken.service"], "start")
_ok3 = bt.service_action(_s_json["systemd-journald.service"], "stop")
klopt(_ok1[0] and not _ok2[0] and not _ok3[0]
      and _log.read_text().splitlines() == ["restart -- NetworkManager.service", "start -- broken.service"],
      f"Services: Start/Stop/Restart runs systemctl and reports failure; a protected one is not even tried "
      f"({_log.read_text().splitlines()})")
_logged = []
_bt_journal = bt.journal
bt.journal = _logged.append
_ok4 = bt.service_action(bt.Service("locked.service", "", "loaded", "active", "running"), "stop")
_ok2 = bt.service_action(_s_json["broken.service"], "start")
bt.journal = _bt_journal
klopt(_ok2[1] in ("Starten lukte niet.", "Couldn't start the service.") and _ok4 == (False, "")
      and any("broken.service" in x and "journalctl" in x for x in _logged),
      f"Services: a failure says one short line (systemctl's text goes to the journal); a cancelled password says "
      f"nothing ({_ok2}, {_ok4}, {_logged})")

# 8. het venster (zonder scherm)
lader = importlib.machinery.SourceFileLoader("taakbeheer", str(ROOT / "system_files" / "usr" / "bin" /
                                                               "bugos-task-manager"))
spec = importlib.util.spec_from_loader("taakbeheer", lader)
tb = importlib.util.module_from_spec(spec)
sys.modules["taakbeheer"] = tb
lader.exec_module(tb)
app = tb.maak_app("bugos-task-manager", "bugos-task-manager", ["test"])
# B544: the script tells how many windows there were (over D-Bus: a KWin script cannot return anything). KWin 6.8 also
# lists the hidden helper window of an X11 program in the tray (not managed) and an open menu: those are not windows.
from PySide6.QtQml import QJSEngine  # noqa: E402

_WINDOWS_544 = """
var closed = [], told = [];
function win(name, pid, managed, popupWindow) {
    return {pid: pid, managed: managed, popupWindow: popupWindow, closeWindow: function() { closed.push(name); }};
}
var workspace = {windowList: function() { return [
    win("editor", 100, true, false), win("its question", 101, true, false), win("a menu of the tray program", 250, true, true),
    win("a helper of the tray program", 250, false, false), win("another program", 150, true, false)]; }};
function callDBus() { told.push(Array.prototype.slice.call(arguments)); }
"""


def _script_544(*args) -> tuple:
    """Run sluit_script(*args) with KWin's window list from above: (names of the closed windows, what it told us)."""
    js = QJSEngine()
    js.evaluate(_WINDOWS_544)
    uit = js.evaluate(bt.sluit_script(*args))
    if uit.isError():
        return (uit.toString(),)
    return js.evaluate("closed").toVariant(), js.evaluate("told").toVariant()


try:
    _dicht_544 = _script_544([100, 101], True, ":1.7", "/answer")
    _geen_544 = _script_544([250], True, ":1.7", "/answer")
    _kijk_544 = _script_544([100, 101, 150], False, ":1.7", "/answer")
except TypeError as _e:
    _dicht_544 = _geen_544 = _kijk_544 = (str(_e),)
_plek_544 = [":1.7", "/answer", "org.bugos.KWinAnswer", "Windows"]
klopt(_dicht_544 == (["editor", "its question"], [[*_plek_544, "2"]]),
      f"B544: the KWin script closes the windows of these programs and tells how many there were ({_dicht_544})")
klopt(_geen_544[1:] == ([[*_plek_544, "0"]],) and _kijk_544 == ([], [[*_plek_544, "3"]]),
      f"B544: a program in the tray has no window, also with a helper window or a menu; only looking closes nothing "
      f"({_geen_544}, {_kijk_544})")
venster = tb.Taakbeheer()
try:
    venster.stop_meten()  # de test geeft zelf de metingen
    app.processEvents()
    venster.nieuwe_meting(m)
    app.processEvents()
    # Performance: what is in this computer, like Windows (bugos_hardware), and the facts under the graphs.
    venster.ga_naar("prestaties")
    venster.nieuwe_meting(m)
    app.processEvents()
    _feiten = list(venster.kaart_processor._regels)
    klopt("Kernen" in _feiten and "Logische processors" in _feiten and "Actief sinds" in _feiten
          and venster.over_kaart is not None and any(n == "Processor" for n, _w in venster.specs()),
          f"Performance: 'About this computer' and the processor facts (cores, threads, up time) ({_feiten})")
    _plak: list = []
    _oud_klembord = tb.QApplication.clipboard
    tb.QApplication.clipboard = staticmethod(lambda: type("K", (), {"setText": lambda _s, x: _plak.append(x)})())
    venster.kopieer_specs()
    tb.QApplication.clipboard = _oud_klembord
    klopt(bool(_plak) and "Geheugen:" in _plak[0], f"Performance: Copy puts the details on the clipboard ({_plak})")
    # B577: memory counts in units of 1024, as on the box, in Settings > About and in Windows. Linux has a little less than
    # what is in the computer: the hardware keeps a part.
    _env577 = {k: os.environ.get(k) for k in ("BUGOS_PROC", "BUGOS_UDEV_DATA")}
    os.environ.update(BUGOS_PROC=str(TMP / "proc577"), BUGOS_UDEV_DATA=str(TMP / "proc577"))
    _hw577, _seen577 = venster.hw, []
    for _kb577 in (16_250_116, 32_774_732, 65_703_208):
        schrijf(TMP / "proc577" / "meminfo", f"MemTotal: {_kb577} kB\nMemFree: 1000 kB\nMemAvailable: {_kb577 // 2} kB\n")
        venster.hw = venster.perf.hw = tb.bh.hardware()
        _meting577 = dict(m, geheugen_totaal=_kb577 * 1024, geheugen_gebruikt=_kb577 * 512,
                          memory=bt.memory_composition(bt.meminfo()))
        venster.nieuwe_meting(_meting577)
        venster.perf.bijwerken(_meting577, {})
        _perf577 = venster.perf.panelen["memory"]
        _seen577.append((venster.ringen["geheugen"].waarde.text(), _perf577.held.onderschrift.text(),
                         _perf577.apparaat.text(), dict(venster.specs())["Geheugen"]))
    venster.hw = venster.perf.hw = _hw577
    for _k, _w in _env577.items():
        os.environ.pop(_k) if _w is None else os.environ.update({_k: _w})
    venster.nieuwe_meting(m)
    klopt([x[:2] for x in _seen577] == [("7,7 GB van 15,5 GB", "van 15,5 GB in gebruik"),
                                        ("15,6 GB van 31,3 GB", "van 31,3 GB in gebruik"),
                                        ("31,3 GB van 62,7 GB", "van 62,7 GB in gebruik")]
          and [x[2:] for x in _seen577] == [("16 GB",) * 2, ("32 GB",) * 2, ("64 GB",) * 2],
          f"B577: a computer with 16, 32 or 64 GB of memory has that in Task Manager too ({_seen577})")
    _maat577 = {a for f in (ROOT / "system_files/usr/lib/bugos/python").glob("bugos_tasks*.py")
                for a in re.findall(r"\bbt\.maat\(((?:[^()]|\([^()]*\))*)\)", f.read_text())}
    _maat577 |= set(re.findall(r"\bbt\.maat\(((?:[^()]|\([^()]*\))*)\)",
                               (ROOT / "system_files/usr/bin/bugos-task-manager").read_text()))
    klopt([getattr(bt, "memory_size", bt.maat)(n) for n in (0, 350 * 1024**2, 1010 * 1024**2, 8 * 1024**3, 32 * 1024**2, 200 * 1024)]
          == ["0 bytes", "350 MB", "1,0 GB", "8,0 GB", "32 MB", "200 kB"] and bt.maat(512 * 10**9) == "512 GB"
          and _maat577 == {"apparaat.size", "h.disk_total", "max(n, 0.0)", "schijf.free", "schijf.size", "vrij"},
          f"B577: only disks and speeds count in units of 1000 ({sorted(_maat577)})")
    venster.ga_naar("programmas")
    namen = sorted(r.taak.naam for r in venster.rijen.values())
    klopt(namen == ["Discord", "Firefox webbrowser", "Notities"],
          "venster: de open programma's staan in de lijst (ook Discord, dat vanzelf meestartte)")
    klopt(all(r.property("klikbaar") == "true" for r in venster.rijen.values()),
          "venster: elk programma is aan te klikken (dan komt 'Sluiten' onderin)")
    klopt(not venster.achter_rijen, "the background list is not built while it is hidden (it cost the most)")
    venster.wissel_achtergrond()
    achter = {r.taak.naam: r for r in venster.achter_rijen.values()}
    klopt("Bureaublad (Plasma)" in achter and achter["Bureaublad (Plasma)"].property("klikbaar") == "false"
          and achter["Netwerk"].property("klikbaar") == "false",
          "venster: het bureaublad en het netwerk kun je niet kiezen (horen bij BugOS)")
    _volgorde = [venster.achter_lay.itemAt(i).widget() for i in range(venster.achter_lay.count())]
    klopt([r.taak.sleutel for r in _volgorde] == [x.sleutel for x in venster.achter_taken(m["taken"])],
          "the background rows are shown in the order of the list (busiest first)")
    # A new order: the rows move, nothing is built again.
    _m2 = dict(m)
    _m2["taken"] = [bt.Taak(**{**x.__dict__, "processor": 50.0}) if x.naam == "Netwerk" else x for x in m["taken"]]
    _zelfde = dict(venster.achter_rijen)
    venster.nieuwe_meting(_m2)
    _volgorde = [venster.achter_lay.itemAt(i).widget() for i in range(venster.achter_lay.count())]
    klopt([r.taak.sleutel for r in _volgorde] == [x.sleutel for x in venster.achter_taken(_m2["taken"])]
          and all(venster.achter_rijen[k] is r for k, r in _zelfde.items()),
          "a new order moves the same rows (no row is made again)")
    venster.wissel_achtergrond()
    klopt(not venster.achter_rijen and venster.achter_lay.count() == 0, "hiding the background empties the list")
    # Bij 50 % zegt Taakbeheer niet meer 'Alles loopt soepel.' (C-15), maar dat hij flink bezig is.
    klopt(venster.statussen[0].tekst.text().startswith("Je computer is flink bezig")
          and venster.held.procent.text() == "50",
          f"venster: bovenaan hoe het gaat, en de processor ({venster.statussen[0].tekst.text()!r})")
    firefox_sleutel = next(s for s, r in venster.rijen.items() if r.taak.naam == "Firefox webbrowser")
    venster.kies(firefox_sleutel)
    _ff = venster.rijen[firefox_sleutel]
    klopt(not _ff.open_deel.isHidden() and _ff.property("gekozen") == "true" and _ff.k_sluiten.text() == "Sluiten",
          "choosing: Firefox's row opens up, with Details, Force close and Close right under it")
    venster.kies(None)
    klopt(_ff.open_deel.isHidden() and venster.gekozen is None, "choosing nothing: the row closes again")
    venster.nieuwe_meting(m)
    klopt(len(venster.rijen) == 3, "venster: een nieuwe meting werkt de regels bij (geen dubbele)")
    venster.ga_naar("opstarten")
    app.processEvents()
    rijen = venster.paginas["opstarten"].findChildren(tb.OpstartRij)
    klopt(len(rijen) == 3, "venster: Opstarten toont de programma's met een schuifje")
    # B606: the same list is in Settings, so it has the same words here.
    _kop606 = venster.paginas["opstarten"].kop
    _bron606 = (ROOT / "system_files/usr/lib/bugos/python/bugos_settings_meer.py").read_text()
    _bron606 = _bron606[_bron606.index("class OpstartenPagina"):]
    _echt606, tb.bt.opstart_lijst = tb.bt.opstart_lijst, lambda: []
    venster.vul_opstarten()
    _leeg606 = venster.opstart_kaart.lay.itemAt(0).widget().text()
    tb.bt.opstart_lijst = _echt606
    venster.vul_opstarten()
    _zet606, tb.bt.zet_opstart = tb.bt.zet_opstart, lambda item, aan: None
    _app606 = _dc.replace(venster._opstart_lijst[0], naam="{n}")
    _zegt606 = []
    for _aan606 in (True, False):
        venster.zet_opstart(_app606, _aan606)
        _zegt606.append(venster.opstart_pagina.melding.tekst.text())
    tb.bt.zet_opstart = _zet606
    klopt(f'titel_nl, titel_en = "{_kop606.titel.text()}", ' in _bron606
          and f'uitleg_nl = "{_kop606.sub.text()}"' in _bron606
          and all(f't("{x}", ' in _bron606 for x in (_leeg606, *_zegt606)),
          f"B606: Startup has the words of Settings > Startup apps ({_kop606.titel.text()!r}, {_kop606.sub.text()!r}, "
          f"{_leeg606!r}, {_zegt606})")
    # C-17: Details legt uit wat de grijze regels zijn (onder de tabel, en als tip op elke kolom).
    _r17 = bt.ProcesRegel(1, "plasmashell", 1000, "jij", "", 0.0, 1, True, True, 5)
    venster.proces_model.zet([_r17])
    from PySide6.QtCore import Qt as _Qt17
    _tip17 = venster.proces_model.data(venster.proces_model.index(0, 4), _Qt17.ItemDataRole.ToolTipRole)
    klopt("Grijze regels" in venster.details_legenda.text() and "niet te beëindigen" in (_tip17 or ""),
          f"C-17: Details zegt wat grijze regels betekenen ({_tip17!r})")
    venster.proces_model.zet([])
    # Sluiten mag het venster niet laten vastlopen, ook als KWin traag antwoordt.
    import time as _tijd  # noqa: E402
    _gestopt: list = []
    tb.Taakbeheer.sluit_vensters = staticmethod(lambda pids: (_tijd.sleep(1.5), True)[1])
    tb.Taakbeheer.heeft_vensters = staticmethod(lambda pids: True)   # never ask the real KWin
    venster.CLOSE_SECONDS = venster.END_SECONDS = 0.5   # (so that this has said its last word before the next check)
    _oud_stop = tb.bt.stop
    tb.bt.stop = lambda pids, hard=False: _gestopt.append((sorted(pids), hard)) or len(pids)
    begin = _tijd.monotonic()
    venster.sluiten(venster.rijen[firefox_sleutel].taak)
    klopt(_tijd.monotonic() - begin < 0.5, "sluiten: het venster loopt niet vast terwijl KWin de vensters sluit")
    while venster.draden and _tijd.monotonic() - begin < 10:
        app.processEvents()
        _tijd.sleep(0.02)
    klopt(not venster.draden and "wordt gesloten" in venster.opstart_pagina.melding.tekst.text(),
          "sluiten: daarna de melding 'wordt gesloten', op de pagina waar je bent")
    # 'Geforceerd sluiten' kijkt pas bij het klikken welke processen er nu bij horen.
    venster.forceren_sleutel("bestaat-niet-meer", "Weg")
    klopt("al gesloten" in venster.opstart_pagina.melding.tekst.text() and not _gestopt,
          "geforceerd sluiten: programma is intussen weg, dan wordt er niets gestopt")
    venster.forceren_sleutel(firefox_sleutel, "Firefox webbrowser")
    while venster.draden and _tijd.monotonic() - begin < 20:
        app.processEvents()
        _tijd.sleep(0.02)
    klopt(_gestopt == [([100, 101], True)], "geforceerd sluiten: precies de processen die er nu bij Firefox horen")
    tb.bt.stop = _oud_stop
    # Advanced view (Windows 11 style): off by default, so Bugie sees the simple tabs first.
    import bugos_tasks_views as _tv  # noqa: E402
    from PySide6.QtCore import Qt as _QtA  # noqa: E402

    def _wacht(tot: float = 10.0) -> None:
        _eind = _tijd.monotonic() + tot
        while venster.draden and _tijd.monotonic() < _eind:
            app.processEvents()
            _tijd.sleep(0.02)
        app.processEvents()

    klopt(venster.is_geavanceerd() and not venster.zij.isHidden() and venster.tabs.isHidden()
          and not tb.settings_path().exists(),
          "advanced: on by default (the sidebar with every page), nothing saved yet")
    venster.geavanceerd.setChecked(False)
    _tabs_te_zien = [k for i, k in enumerate(venster._tab_sleutels) if not venster.tabs.knoppen[i].isHidden()]
    klopt(not venster.is_geavanceerd() and venster.zij.isHidden() and not venster.tabs.isHidden()
          and _tabs_te_zien == list(tb.SIMPLE_TABS),
          f"advanced off: the simple tabs only ({_tabs_te_zien})")
    venster.geavanceerd.setChecked(True)   # 'Advanced view' in the ≡ menu
    app.processEvents()
    klopt(venster.is_geavanceerd() and not venster.zij.isHidden() and venster.tabs.isHidden()
          and venster.menu_geavanceerd.isChecked() and tb.read_settings().get("advanced") is True,
          "advanced: the switch shows the sidebar with every page, and it is remembered for next time")
    klopt(not venster.tabel.isColumnHidden(7) and not venster.tabel.isColumnHidden(12) and venster.tabel.isColumnHidden(3)
          and venster.proces_model.heat and venster.proces_filter.in_command,
          "advanced: Details gets threads and the command line, heat shading and search in the command line")

    # The window's own title bar (design step 9): ≡ + name in a 232 px zone, the segment truly centred, search
    # right against minimize, maximize and close, no hairline; no old tab row, no Advanced switch.
    import bugos_titlebar as _tbar  # noqa: E402
    from PySide6.QtCore import QPoint as _QP  # noqa: E402
    from PySide6.QtWidgets import QWidget as _QW  # noqa: E402
    venster.resize(1264, 640)
    venster.show()
    venster.zet_geavanceerd(False, bewaar=False)
    app.processEvents()
    _bar = venster.titlebar
    _pos = lambda w: (w.mapTo(venster, _QP(0, 0)).x(), w.mapTo(venster, _QP(0, 0)).y(), w.width(), w.height())  # noqa: E731
    klopt(isinstance(_bar, _tbar.TitleBar) and _pos(_bar) == (0, 0, venster.width(), 38) and not _bar.line,
          f"title bar: on top, full width, 38 px, no hairline ({_pos(_bar)})")
    _oud = [x.objectName() for x in venster.findChildren(_QW) if x.isVisible()
            and x.objectName() in ("tabbalk", "vensterkop", "appmenu")]
    klopt(not _oud and not [x for x in venster.findChildren(tb.Schuif) if x.isVisible() and x.y() < 38
                            and x.window() is venster and x.mapTo(venster, _QP(0, 0)).y() < 38],
          f"title bar: no old tab row and no Advanced switch ({_oud})")
    klopt(_pos(venster.k_menu) == (8, 6, 28, 26) and venster.k_menu is _bar.menu_button
          and venster.k_menu.menu_ is venster.app_menu and _bar.title.text() == "Taakbeheer"
          and _pos(_bar.title)[0] == 44 and venster.naam_label is _bar.title,
          f"title bar: ≡ 28x26 at x=8, then 'Taakbeheer' at x=44 ({_pos(venster.k_menu)}, {_pos(_bar.title)})")
    _seg = venster.tabs
    _sp = _pos(_seg)
    _zien = [k.text() for k in _seg.knoppen if not k.isHidden()]
    klopt(_seg.parentWidget() is _bar.centre_zone and abs(_sp[0] + _sp[2] / 2 - venster.width() / 2) <= 1
          and _sp[3] == 28 and all(k.height() == 24 for k in _seg.knoppen)
          and _zien == ["Overzicht", "Prestaties", "Opstarten"],
          f"title bar: the segment Overzicht/Prestaties/Opstarten (24 px) centred on the window ({_sp}, {_zien})")
    # The chosen item stands out from the track as in the canvas: vlak on light, knop_druk on dark and true black
    # (the canvas' #34373F on #1F2127; the generic segment's knop_hover is half that step).
    import bugos_ui as _ui9  # noqa: E402
    _gekozen = next(k for k in _seg.knoppen if k.isChecked() and not k.isHidden())
    _uit = []
    for _donker, _zwart, _naam in ((False, False, "light"), (True, False, "dark"), (True, True, "black")):
        _ui9.zet_thema(_donker, app, zwart=_zwart)
        app.processEvents()
        _beeld = _seg.grab()
        _r = _beeld.devicePixelRatio()
        _img = _beeld.toImage()
        _k = _gekozen.mapTo(_seg, _QP(4, _gekozen.height() // 2))
        _baan = _img.pixelColor(int(2 * _r), int(_seg.height() / 2 * _r))   # the track in the 2 px padding
        _uit.append((_naam, _img.pixelColor(int(_k.x() * _r), int(_k.y() * _r)).name(), _baan.name(),
                     _ui9.K["vlak" if not _donker else "knop_druk"].lower(), _ui9.K["knop"].lower()))
    _ui9.zet_thema(False, app)
    app.processEvents()
    # A theme switch must not wait for the measuring thread (it runs until the app quits): a stray draad.wait(3000)
    # in thema_veranderd froze the window for 3 s on every switch, seen in a real KWin session. Quitting does wait.
    class _Draad9:
        def __init__(self):
            self.calls = []

        def wait(self, ms=0):
            self.calls.append(("wait", ms))
            return True

        def stop(self):
            self.calls.append(("stop",))

    _echte_draad, venster.draad = venster.draad, _Draad9()
    try:
        _ui9.zet_thema(True, app)
        _ui9.zet_thema(False, app)
        app.processEvents()
        _bij_thema = list(venster.draad.calls)
        venster.stop_meten()
        _bij_stop = venster.draad.calls[len(_bij_thema):]
    finally:
        venster.draad = _echte_draad
    klopt(not _bij_thema and _bij_stop == [("stop",), ("wait", 3000)],
          f"theme switch: no wait for the measuring thread ({_bij_thema}); quitting stops it and waits ({_bij_stop})")
    klopt(all(x[1] == x[3] and x[2] == x[4] for x in _uit),
          f"title bar: the chosen segment item on vlak (light) or knop_druk (dark, black), over a knop track ({_uit})")
    _knoppen = _bar.window_buttons.buttons()
    _zk = _pos(venster.zoek_knop)
    klopt(len(_knoppen) == 3 and _pos(_knoppen[-1])[0] + 32 == venster.width() - 6
          and _zk == (_pos(_knoppen[0])[0] - 32, 6, 32, 26) and venster.zoek_knop in _bar.actions,
          f"title bar: search 32x26 right against minimize, maximize, close flush right ({_zk})")
    _acties = [a.text() for a in venster.app_menu.actions() if a.text()]
    klopt(venster.menu_geavanceerd in venster.app_menu.actions() and venster.menu_geavanceerd.isCheckable()
          and venster.geavanceerd is venster.menu_geavanceerd and "Alle processen (Details)" in _acties
          and "Zoeken" in _acties,
          f"≡ menu: Advanced view (checkable), All processes (Details) and Search ({_acties})")
    venster.zoek_knop.click()
    app.processEvents()
    klopt(venster.huidige() == "details" and (venster.details_zoek.hasFocus() or app.focusWidget() is venster.details_zoek),
          "search in the bar (simple view): Details with the focus in its search field")
    venster.zet_geavanceerd(True, bewaar=False)
    venster.ga_naar("programmas")
    venster.zoek_knop.click()
    app.processEvents()
    klopt(venster.huidige() == "processes" and app.focusWidget() is venster.processen_zoek,
          "search in the bar (advanced view): Processes with the focus in its search field")
    klopt(_seg.isHidden() and not venster.zij.isHidden() and _pos(venster.zij)[1] == 38,
          "advanced view: no segment in the bar, the sidebar right under it")
    import screen_reader
    venster.nav.setCurrentRow(0)
    _wrong = screen_reader.wrong_rows(venster.nav, *[_QtA.Key.Key_Down] * 4, *[_QtA.Key.Key_Up] * 2)
    klopt(not _wrong, f"B406: advanced view: the screen reader hears the page you are on in the sidebar ({_wrong})")
    venster.ga_naar("programmas")

    # Processes: grouped, sorted inside the groups, the groups never move.
    venster.ga_naar("processes")
    venster.nieuwe_meting(m)
    app.processEvents()
    _bf = venster.boom_filter

    def _groepen() -> list:
        return [_bf.index(i, 0).data(_tv.KEY_ROLE) for i in range(_bf.rowCount())]

    def _rijen(groep: int) -> list:
        g = _bf.index(groep, 0)
        return [_bf.index(j, 0, g).data(_tv.KEY_ROLE) for j in range(_bf.rowCount(g))]

    _cpu = {x.sleutel: x.processor for x in m["taken"]}
    _ff_taak = next(x for x in m["taken"] if x.naam == "Firefox webbrowser")
    _plasma = next(x for x in m["taken"] if x.naam == "Bureaublad (Plasma)")
    _ff_index = next(_bf.index(j, 0, _bf.index(0, 0)) for j in range(_bf.rowCount(_bf.index(0, 0)))
                     if _bf.index(j, 0, _bf.index(0, 0)).data(_tv.KEY_ROLE) == _ff_taak.sleutel)
    klopt(_groepen() == ["app", "background", "system"] and len(_rijen(0)) == 3 and _bf.rowCount(_ff_index) == 2,
          f"Processes: apps, background and BugOS/system groups; Firefox shows its 2 processes ({_groepen()})")
    _bf.sort(1, _QtA.SortOrder.AscendingOrder)
    _op = _rijen(0)
    _groep_op = _groepen()
    _bf.sort(1, _QtA.SortOrder.DescendingOrder)
    _af = _rijen(0)
    klopt(_groep_op == _groepen() == ["app", "background", "system"]
          and [_cpu[s] for s in _op] == sorted(_cpu[s] for s in _op)
          and [_cpu[s] for s in _af] == sorted((_cpu[s] for s in _af), reverse=True),
          "Processes: sorting on processor works inside each group, the groups stay in their order")
    venster.processen_zoek.setText("fire")
    _na_zoek = (_bf.rowCount(), _rijen(0))
    venster.processen_zoek.setText("101")
    _na_nummer = (_bf.rowCount(), _rijen(0))
    venster.processen_zoek.setText("")
    klopt(_na_zoek == (1, [_ff_taak.sleutel]) and _na_nummer == (1, [_ff_taak.sleutel]) and _bf.rowCount() == 3,
          f"Processes: search by name, and by process number (finds the program it belongs to) ({_na_zoek}, {_na_nummer})")
    venster.nieuwe_meting(m)
    klopt(_bf.rowCount(_ff_index) == 2 and len(_rijen(0)) == 3, "Processes: a new measurement updates in place")

    # Right-click menu: End task, End process tree, Set priority, Open file location, Go to details, Properties.
    def _aan(menu) -> list:
        return [a.isEnabled() for a in menu.actions() if not a.isSeparator()]

    _regels_m = {r.pid: r for r in m["processen"]}
    _menu_ff = venster.maak_proces_menu(_ff_taak, None)
    _menu_plasma = venster.maak_proces_menu(_plasma, None)
    _menu_een = venster.maak_proces_menu(None, _regels_m[150])
    _prio = next(a.menu() for a in _menu_een.actions() if a.menu() is not None)
    klopt(_aan(_menu_ff) == [True, True, True, True, True, True]
          and _aan(_menu_plasma)[:3] == [False, False, False]
          and _aan(_menu_een) == [True, True, True, True, True, True]
          and len(_prio.actions()) == 5 and [a.isChecked() for a in _prio.actions()] == [False, False, True, False, False],
          "right-click: six actions; BugOS parts cannot be ended; the priority of a program or of one process, with the "
          "current one ticked")

    # B579: what is grey in that menu says why, in a few words, when the mouse rests on it.
    from PySide6.QtCore import QEvent as _QEvent579, QPoint as _QPoint579  # noqa: E402
    from PySide6.QtGui import QHelpEvent as _QHelp579  # noqa: E402
    from PySide6.QtWidgets import QToolTip as _QToolTip579  # noqa: E402

    def _why_grey(menu) -> dict[str, str]:
        menu.popup(venster.mapToGlobal(_QPoint579(200, 200)))
        app.processEvents()
        gezien = {}
        for a in [a for a in menu.actions() if not a.isSeparator() and not a.isEnabled()]:
            _QToolTip579.hideText()
            tot = _tijd.monotonic() + 2
            while _QToolTip579.text() and _tijd.monotonic() < tot:
                app.processEvents()
                _tijd.sleep(0.02)
            plek = menu.actionGeometry(a).center()
            app.sendEvent(menu, _QHelp579(_QEvent579.Type.ToolTip, plek, menu.mapToGlobal(plek)))
            gezien[a.text()] = _QToolTip579.text()
        menu.close()
        return gezien

    _grijs = ("Taak beëindigen", "Procesboom beëindigen", "Prioriteit instellen")
    _why_579 = [_why_grey(venster.maak_proces_menu(_plasma, None)),
                _why_grey(venster.maak_proces_menu(None, _dc.replace(_regels_m[150], eigen=False, beschermd=True)))]
    klopt(_why_579 == [dict.fromkeys(_grijs, "Hoort bij BugOS"), dict.fromkeys(_grijs, "Niet van jou")],
          f"B579: right-click: End task, End process tree and Set priority say why they are grey ({_why_579})")

    # End process tree from the window: asks first, then the deepest first (signals are recorded, not sent).
    _gestuurd_w: list = []
    _echt_signaal_w, _echt_vraag = bt._signaal, _tv.vraag_ja
    _vragen: list = []
    bt._signaal = lambda pid, start, sig: _gestuurd_w.append((pid, sig))
    _tv.vraag_ja = lambda *a, **k: _vragen.append(a[1]) or True
    try:
        venster.beeindig_boom(_ff_taak, venster.hoofdproces(_ff_taak))
        _wacht()
        klopt(len(_vragen) == 1 and _gestuurd_w == [(101, _signal.SIGTERM), (100, _signal.SIGTERM)],
              f"End process tree (window): asks first, then ends the tabs before Firefox itself ({_gestuurd_w})")
        _gestuurd_w.clear()
        venster.beeindig_boom(_plasma, venster.hoofdproces(_plasma))
        _wacht()
        klopt(not _gestuurd_w and len(_vragen) == 1, "End process tree (window): never on a part of BugOS")
    finally:
        bt._signaal, _tv.vraag_ja = _echt_signaal_w, _echt_vraag

    # B541: ending a program tells how it went on the page you are looking at (also when you went to another page
    # meanwhile), looks again a few seconds later, and offers Force close there. The process numbers are those of the
    # fake /proc; nothing is sent.
    def _balk() -> tuple[str, str]:
        """What the message bar of the page you are on says: (text, button)."""
        b = venster.melding_hier()
        return ("", "") if b.isHidden() else (b.tekst.text(), "" if b.knop.isHidden() else b.knop.text())

    def _zegt(woord: str, tot: float = 4.0) -> bool:
        _eind = _tijd.monotonic() + tot
        while woord not in _balk()[0] and _tijd.monotonic() < _eind:
            app.processEvents()
            _tijd.sleep(0.02)
        return woord in _balk()[0]

    def _firefox(start: int = 100) -> None:
        for pid, naam, ouder in ((100, "firefox", 1), (101, "Isolated Web Co", 100)):
            proces(pid, naam, FIREFOX, tijd=100, pss_kb=100_000, ppid=ouder, start=start)

    _oud_541 = (tb.Taakbeheer.sluit_vensters, tb.bt.stop, venster.CLOSE_SECONDS, venster.END_SECONDS)
    tb.Taakbeheer.sluit_vensters = staticmethod(lambda pids: True)
    _gestopt.clear()
    tb.bt.stop = lambda pids, hard=False: _gestopt.append((sorted(pids), hard)) or len(pids)
    venster.CLOSE_SECONDS = venster.END_SECONDS = 0.5
    try:
        _zonder = [k for k, p in venster.paginas.items() if not hasattr(p, "melding")]
        klopt(not _zonder, f"B541: every page has a message bar ({_zonder})")
        venster.ga_naar("processes")
        venster.beeindig_taak(_ff_taak)
        klopt(_zegt("nog open") and _balk()[1] == "Geforceerd sluiten",
              f"B541: End task on Processes: a program that stays open is named there, with Force close ({_balk()})")
        for _pagina in ("performance", "history"):
            venster.ga_naar("processes")
            venster.beeindig_taak(_ff_taak)
            venster.ga_naar(_pagina)
            klopt(_zegt("nog open") and _balk()[1] == "Geforceerd sluiten" and venster.melding_hier().isVisible(),
                  f"B541: ... and on the page that you went to meanwhile: {_pagina} ({_balk()})")
        # Force close: the program that is there now, whichever list is on the screen.
        venster.melding_hier().knop.click()
        klopt(_zegt("lukte niet") and _gestopt == [([100, 101], True)],
              f"B541: Force close stops exactly its processes, and does not say that it worked while they run "
              f"({_balk()}, {_gestopt})")
        tb.bt.stop = lambda pids, hard=False: [shutil.rmtree(PROC / str(p), ignore_errors=True) for p in pids]
        venster.forceren(_ff_taak)
        klopt(_zegt("geforceerd gesloten"), f"B541: once it is gone: 'was force closed' ({_balk()})")
        # The same numbers, given to other programs meanwhile: Firefox itself is gone.
        _firefox()
        tb.bt.stop = lambda pids, hard=False: _gestopt.append((sorted(pids), hard)) or len(pids)
        _gestopt.clear()
        venster.sluiten(_ff_taak)
        _firefox(start=900)
        klopt(_zegt("is gesloten"), f"B541: a number that another program got is not the old program ({_balk()})")
        venster.forceren(_ff_taak)
        _wacht()
        klopt(_gestopt in ([], [([], True)]), f"B541: Force close never touches that other program ({_gestopt})")
        # B544: a program without a window (Steam or Discord in the tray): KWin has nothing to close, so it is asked to
        # stop itself; and nobody has to look at a window that is not there.
        _firefox()
        tb.Taakbeheer.sluit_vensters = staticmethod(lambda pids: False)
        _gestopt.clear()
        venster.ga_naar("processes")
        venster.sluiten(_ff_taak)
        klopt(_zegt("draait nog") and "venster" not in _balk()[0] and _balk()[1] == "Geforceerd sluiten"
              and _gestopt == [([100, 101], False)],
              f"B544: no window: a request to stop, and the message says nothing about a window ({_balk()}, {_gestopt})")
        # It had a window, that closed, and it goes on in the tray: also no window to look at.
        tb.Taakbeheer.sluit_vensters = staticmethod(lambda pids: True)
        tb.Taakbeheer.heeft_vensters = staticmethod(lambda pids: False)
        _gestopt.clear()
        for _hoe, _doe in (("End task on a program", lambda: venster.sluiten(_ff_taak)),
                           ("End on its main process", lambda: venster.beeindig_regel(_regels_m[100]))):
            venster.melding_hier().hide()
            _doe()
            klopt(_zegt("draait nog") and "venster" not in _balk()[0] and _balk()[1].startswith("Geforceerd")
                  and not _gestopt, f"B544: {_hoe} that goes on without its window: the message does not send you to a "
                                    f"window ({_balk()})")
        tb.Taakbeheer.heeft_vensters = staticmethod(lambda pids: True)
        venster.beeindig_regel(_regels_m[100])
        klopt(_zegt("Kijk dan even in dat venster"), f"B544: its window is still there: look at it ({_balk()})")
        # B542: End process tree only says 'stopped' about what is gone, and offers Force close for the rest.
        _signalen_542: list = []
        _echt_542 = (bt._signaal, _tv.vraag_ja)
        _tv.vraag_ja = lambda *a, **k: True

        def _boom_542(luistert: set) -> None:
            """What a signal does here: TERM ends the processes in luistert, KILL ends every process."""
            def signaal(pid, _start, sig) -> None:
                _signalen_542.append((pid, sig))
                if sig == _signal.SIGKILL or pid in luistert:
                    shutil.rmtree(PROC / str(pid), ignore_errors=True)
            _firefox()
            _signalen_542.clear()
            bt._signaal = signaal
            venster.melding_hier().hide()
            venster.beeindig_boom(_ff_taak, venster.hoofdproces(_ff_taak))

        try:
            _boom_542({100, 101})
            klopt(_zegt("2 processen gestopt") and _balk()[1] == "", f"B542: a tree that listens: stopped ({_balk()})")
            _boom_542({101})
            klopt(_zegt("draait nog") and "gestopt" not in _balk()[0] and _balk()[1] == "Geforceerd sluiten",
                  f"B542: one process stays: the program still runs, with Force close ({_balk()})")
            _signalen_542.clear()
            venster.melding_hier().knop.click()
            klopt(_zegt("geforceerd gesloten") and _signalen_542 == [(100, _signal.SIGKILL)],
                  f"B542: Force close ends what was left, and only that ({_balk()}, {_signalen_542})")
        finally:
            bt._signaal, _tv.vraag_ja = _echt_542
        # A program without a row on the Overview (a background task while that list is hidden) is not 'closed'.
        _firefox()
        _discord = next(x for x in m["taken"] if x.naam == "Discord")
        _rij = venster.rijen.pop(_discord.sleutel)
        _gestopt.clear()
        venster.forceren_sleutel(_discord.sleutel, "Discord")
        _wacht()
        venster.rijen[_discord.sleutel] = _rij
        klopt(_gestopt == [([250], True)], f"B541: Force close finds a program that has no row right now ({_gestopt})")
    finally:
        tb.Taakbeheer.sluit_vensters, tb.bt.stop, venster.CLOSE_SECONDS, venster.END_SECONDS = _oud_541
        _firefox()
        venster.ga_naar("processes")

    # Set priority, Open file location, Go to details, Properties.
    # B607: Set priority from the menu of a program (every process of it), and of one of its processes.
    _sd_w = fake_user_systemd.UserSystemd(PROC, TMP / "sys")
    _ff_unit = FIREFOX.rsplit("/", 1)[-1]
    _sd_w.unit(f"app.slice/{_ff_unit}")
    _gezegd_w, _echt_journal_w = [], bt.journal
    bt.journal = _gezegd_w.append
    venster.commands.run = _sd_w.run

    def _kies_607(taak, regel, nummer: int) -> list[str]:
        """Choose one of the five levels in the menu; what systemd was asked."""
        _sd_w.calls.clear()
        venster.melding_hier().hide()
        submenu = next(a.menu() for a in venster.maak_proces_menu(taak, regel).actions() if a.menu() is not None)
        for actie in submenu.actions()[nummer:nummer + 1]:
            actie.trigger()
        _zegt(" ", 1.0)
        return list(_sd_w.calls)

    try:
        _uit = _kies_607(_ff_taak, None, 4)
        klopt(_uit == [f"{_ff_unit} CPUWeight=2"] and "Firefox webbrowser: prioriteit Laag." in _balk()[0],
              f"B607: Set priority on a program with several processes ({_uit}, {_balk()})")
        _uit = _kies_607(None, _regels_m[101], 0)
        klopt(_uit == [f"{_ff_unit} CPUWeight=932"] and "Firefox webbrowser: prioriteit Hoog." in _balk()[0],
              f"B607: one of its processes: up as well, no question and no password, and it says that the program has it "
              f"({_uit}, {_balk()})")
        _vinkje = [a.isChecked() for a in next(x.menu() for x in venster.maak_proces_menu(_ff_taak, None).actions()
                                               if x.menu() is not None).actions()]
        venster.nieuwe_meting(dict(m, processen=bt.details(bt.processen(), {}, m["taken"])))
        _rij_607 = {r.pid: r for r in venster.laatste["processen"]}
        _eig_607 = _tv.ProcessProperties(venster, _rij_607[101])
        klopt(_vinkje == [True, False, False, False, False]
              and [_tu2.ProcesModel.sorteer(_rij_607[p], 8) for p in (100, 101)] == [-932] * 2
              and dict(_eig_607.regels)["Prioriteit"] == "Hoog",
              f"B607: the menu shows at once what the program has now, and so do the Priority column and Properties "
              f"({_vinkje}, {_rij_607[101]})")
        _eig_607.deleteLater()
        _sd_w.places.clear()
        _uit = _kies_607(None, _regels_m[150], 4)
        klopt(_balk()[0] == "Dat lukte niet." and len(_gezegd_w) == 1 and "not found" in _gezegd_w[0],
              f"B607: it did not work: short on the screen, the reason in the journal ({_balk()}, {_gezegd_w})")
    finally:
        del venster.commands.run
        bt.journal = _echt_journal_w
        venster.nieuwe_meting(m)
    _gestart: list = []
    _echt_start, _echt_plek = _tv.start, bt.file_location
    _tv.start = lambda *a: _gestart.append(a)
    bt.file_location = lambda pid: Path("/usr/bin/notities") if pid == 150 else None
    try:
        venster.open_locatie(_regels_m[150])
        venster.open_locatie(_regels_m[100])
    finally:
        _tv.start, bt.file_location = _echt_start, _echt_plek
    klopt(_gestart == [("bugos-files", "--kies", "/usr/bin/notities")],
          f"Open file location: Files opens the folder with the program chosen; nothing when it cannot be seen ({_gestart})")
    venster.naar_details(_regels_m[101])
    klopt(venster.huidige() == "details" and venster.gekozen_regel() is not None and venster.gekozen_regel().pid == 101,
          "Go to details: the Details page with that process chosen")
    _eig = _tv.ProcessProperties(venster, _dc.replace(_regels_m[101], cmdline="firefox -contentproc", threads=7))
    _eig_tekst = dict(_eig.regels)
    _eig.deleteLater()
    klopt("101" in _eig_tekst.values() and "firefox -contentproc" in _eig_tekst.values() and "7" in _eig_tekst.values(),
          "Properties: number, threads and command line of the process")

    # Performance details: a tile per part, one large graph; the large graphs move every second.
    venster.ga_naar("performance")
    klopt(venster.draad.tussenpoos_ms == 1000, "Performance (advanced): measured every second while it is shown")
    # B562: disks come and go (USB): each has its own number, in order, and the name of the disk that is there now.
    from bugos_tasks_perf import PerformanceView as _View562  # noqa: E402
    _oud562, os.environ["BUGOS_SYS"] = os.environ["BUGOS_SYS"], str(TMP / "sys562")
    _view562 = _View562()

    def _disks_562(**disks: tuple[str, int]) -> list[tuple[str, str]]:
        """These disks are in the computer now (name: model, size): what the page shows."""
        for naam, (model, grootte) in disks.items():
            schrijf(TMP / "sys562/block" / naam / "device/model", model + "\n")
            schrijf(TMP / "sys562/block" / naam / "size", f"{grootte // 512}\n")
        _view562.bijwerken({"disks": {naam: {} for naam in disks}})
        return [(_view562.tegels[s].naam.text(), _view562.panelen[s].apparaat.text()) for s in _view562.volgorde()
                if s.startswith("disk:")]

    _nvme562, _wd562 = ("Samsung SSD 980", 10**12), ("WD Elements", 2 * 10**12)
    _met562 = [_disks_562(nvme0n1=_nvme562, sda=("Kingston DataTraveler", 32 * 10**9), sdb=_wd562),
               _disks_562(nvme0n1=_nvme562, sdb=_wd562),
               _disks_562(nvme0n1=_nvme562, sdb=_wd562, sdc=("SanDisk Ultra", 64 * 10**9)),
               _disks_562(nvme0n1=_nvme562, sdb=_wd562),
               _disks_562(nvme0n1=_nvme562, sdb=_wd562, sda=("Seagate Backup", 4 * 10**12))]
    klopt([[n for n, _model in x] for x in _met562]
          == [["Schijf 0 (nvme0n1)", "Schijf 1 (sda)", "Schijf 2 (sdb)"], ["Schijf 0 (nvme0n1)", "Schijf 2 (sdb)"],
              ["Schijf 0 (nvme0n1)", "Schijf 1 (sdc)", "Schijf 2 (sdb)"], ["Schijf 0 (nvme0n1)", "Schijf 2 (sdb)"],
              ["Schijf 0 (nvme0n1)", "Schijf 1 (sda)", "Schijf 2 (sdb)"]]
          and [_met562[i][1][1] for i in (0, 2, 4)] == ["Kingston DataTraveler", "SanDisk Ultra", "Seagate Backup"],
          f"B562: Performance: no two disks with the same number, and a new disk has its own name ({_met562})")
    _reader562 = [_disks_562(nvme0n1=_nvme562, sdd=("Card Reader", n)) for n in (0, 0, 64 * 10**9)]
    klopt([len(x) for x in _reader562] == [1, 1, 2] and _reader562[2][1] == ("Schijf 1 (sdd)", "Card Reader"),
          f"B562: Performance: an empty card reader is no disk, until there is a card in it ({_reader562})")
    _view562.deleteLater()
    os.environ["BUGOS_SYS"] = _oud562

    venster.perf.bijwerken(_tu2.voorbeeld_meting(3), {})
    _tegels = venster.perf.volgorde()
    _zonder_gpu = dict(_tu2.voorbeeld_meting(4), gpus=[])
    venster.perf.kies("gpu:card0")
    venster.perf.bijwerken(_zonder_gpu, {})
    klopt(_tegels == ["cpu", "memory", "disk:nvme0n1", "net:wlp2s0", "gpu:card0"]
          and "gpu:card0" not in venster.perf.volgorde() and venster.perf.gekozen == "cpu",
          f"Performance: tiles for processor, memory, each disk, adapter and graphics card; a part that is gone goes ({_tegels})")
    # The GPU temperature (read-only, as Windows 11 shows it): a number on the card's panel once the driver tells it.
    _met_temp = dict(_tu2.voorbeeld_meting(5), gpus=[bt.GpuStat("card0", "amd", 40.0, 1 << 30, 4 << 30, "",
                                                              "0000:00:02.0", 61.4)])
    venster.perf.bijwerken(_met_temp, {})
    _gp = venster.perf.panelen["gpu:card0"]
    _temp_kaart = _gp._getal.get("temperatuur")
    klopt(_temp_kaart is not None and _temp_kaart.waarde.text() == "61 °C",
          f"Performance: the graphics card shows its temperature ({_temp_kaart and _temp_kaart.waarde.text()})")
    venster.ga_naar("details")
    klopt(venster.draad.tussenpoos_ms == tb.TUSSENPOOS_MS, "and back to the normal pace on the other pages")
    venster.open_perf("disk:")
    klopt(venster.huidige() == "performance" and venster.perf.gekozen.startswith("disk:"),
          "Performance: a card on the overview opens its large view")

    # App history and Users.
    venster.ga_naar("history")
    venster.nieuwe_meting(m)
    klopt(venster.geschiedenis_model.rowCount() == len(m["history"]) > 0, "App history: a row per program")
    venster.ga_naar("users")
    venster.nieuwe_meting(m)
    klopt(venster.gebruikers_model.rowCount() == len(bt.users(m["processen"])), "Users: a row per person")

    # Services: read through the fake systemctl, buttons follow the choice, a protected one cannot be touched.
    venster.ga_naar("services")
    _wacht()
    _df = venster.diensten_filter

    def _kies_dienst(naam: str) -> None:
        for i in range(_df.rowCount()):
            if _df.index(i, 0).data(_tu2.REGEL_ROL).name == naam:
                venster.diensten.setCurrentIndex(_df.index(i, 0))
                return

    _kies_dienst("NetworkManager.service")
    _knoppen_nm = [venster.dienst_knoppen[a].isEnabled() for a in ("start", "stop", "restart")]
    _kies_dienst("systemd-journald.service")
    _knoppen_j = [venster.dienst_knoppen[a].isEnabled() for a in ("start", "stop", "restart")]
    _kies_dienst("sshd.service")
    _knoppen_s = [venster.dienst_knoppen[a].isEnabled() for a in ("start", "stop", "restart")]
    klopt(venster.diensten_model.rowCount() == 9 and _knoppen_nm == [False, True, True]
          and _knoppen_j == [False, False, False] and _knoppen_s == [True, False, False],
          f"Services page: every service; Stop/Restart for a running one, Start for a stopped one, nothing for a "
          f"protected one ({_knoppen_nm}, {_knoppen_j}, {_knoppen_s})")
    venster.diensten_soort.gekozen.emit(2)
    _eigen_d = _df.rowCount()
    venster.diensten_soort.gekozen.emit(0)
    klopt(_eigen_d == 2 and _df.rowCount() == 9, "Services page: 'Yours' shows only the services of your session")
    # B563: a service that is switched off for good (masked) starts for nobody: Start is grey and says why, also in the menu.
    _kies_dienst("nfs-server.service")
    _knoppen_m = {a: (k.isEnabled(), k.toolTip()) for a, k in venster.dienst_knoppen.items()}
    _plek_m = venster.diensten.visualRect(venster.diensten.currentIndex()).center()
    venster.diensten_menu(venster.diensten.viewport().mapToGlobal(_plek_m))
    _menu_m = venster._open_menu
    _start_m = _menu_m.actions()[0]
    _menu_m.close()
    klopt(not any(aan for aan, _tip in _knoppen_m.values()) and "Deze dienst is uitgeschakeld." in _knoppen_m["start"][1]
          and not _start_m.isEnabled() and "Deze dienst is uitgeschakeld." in _start_m.toolTip() and _menu_m.toolTipsVisible(),
          f"B563: Services: Start is grey for a service that is disabled, and says so ({_knoppen_m}, {_start_m.toolTip()!r})")

    # B540: sorting. The Qt for Python of the image gives Qt a whole number as int or, above 2,147,483,647, as long
    # long, and Qt compares those two wrongly: a program of 3 GB came below one of 50 MB. So every number that a column
    # sorts on is a float. (The newer version that runs this test does it right, so look at what Qt gets.)
    def _sorteert_op(model, ouder=None) -> set:
        rijen = range(model.rowCount(*([ouder] if ouder is not None else [])))
        plek = (lambda i, k: model.index(i, k, ouder)) if ouder is not None else model.index
        return {(model.headerData(k, _QtA.Orientation.Horizontal), type(plek(i, k).data(_tu2.SORTEER_ROL)).__name__)
                for i in rijen for k in range(model.columnCount())}

    venster.proces_model.zet(m["processen"])
    _boom_540 = venster.boom_model
    _soorten_540 = set().union(
        *(_sorteert_op(x) for x in (venster.proces_model, venster.geschiedenis_model, venster.gebruikers_model,
                                    venster.diensten_model)),
        *(_sorteert_op(_boom_540, _boom_540.index(i, 0)) for i in range(_boom_540.rowCount())))
    _fout_540 = sorted(x for x in _soorten_540 if x[1] not in ("float", "str"))
    klopt(not _fout_540 and {("Geheugen", "float"), ("Schijf", "float"), ("Nummer", "float")} <= _soorten_540,
          f"B540: every column sorts on a number with decimals or on text ({_fout_540})")
    _df.sort(2, _QtA.SortOrder.AscendingOrder)
    _status_540 = [_df.index(i, 2).data() for i in range(_df.rowCount())]
    _df.sort(0, _QtA.SortOrder.AscendingOrder)
    klopt(_status_540 == sorted(_status_540, key=lambda x: ("Draait", "Mislukt", "Gestopt").index(x))
          and len(set(_status_540)) == 3,
          f"B540: Services sorted on Status: what runs first, then what failed, then what is stopped ({_status_540})")
    _log.write_text("")
    _tv.vraag_ja = lambda *a, **k: False
    _kies_dienst("NetworkManager.service")
    venster.dienst_actie("stop")
    _wacht()
    _na_nee = _log.read_text()
    _tv.vraag_ja = lambda *a, **k: True
    try:
        venster.dienst_actie("restart")
        _wacht()
        _kies_dienst("systemd-journald.service")
        venster.dienst_actie("stop")
        _wacht()
    finally:
        _tv.vraag_ja = _echt_vraag
    _eind = _tijd.monotonic() + 3
    while _tijd.monotonic() < _eind and "list-units" not in _log.read_text():
        app.processEvents()
        _tijd.sleep(0.02)
    _wacht()
    klopt(_na_nee == "" and "restart -- NetworkManager.service" in _log.read_text()
          and "systemd-journald" not in _log.read_text() and "list-units" in _log.read_text(),
          "Services page: asks first (No does nothing), then restarts and reloads; never a protected one")

    # The design kit: every page is built from the same parts as the Overview (bugos_tasks_kit).
    import bugos_tasks_kit as _kit  # noqa: E402
    import bugos_tasks_perf as _tp  # noqa: E402
    _pag = venster.paginas
    _met_kop = ("opstarten", "details", "processes", "history", "users", "services")
    _kader = [s for s in ("programmas", "prestaties") + _met_kop
              if not (isinstance(_pag[s], tb.Pagina) and _pag[s].lay.contentsMargins().left() == _kit.PAGE_MARGINS[0]
                      and _pag[s].lay.contentsMargins().top() == _kit.PAGE_MARGINS[1])]
    _koppen = [s for s in _met_kop if not isinstance(getattr(_pag[s], "kop", None), _kit.SectionHeader)]
    klopt(not _kader and not _koppen,
          f"design kit: every page has the Overview's frame (margins {_kit.PAGE_MARGINS}) and opens with a section "
          f"header, not a loose grey sentence (frame: {_kader}, header: {_koppen})")
    _tabellen = {"details": venster.tabel, "processes": venster.boom, "history": venster.geschiedenis,
                 "services": venster.diensten}
    klopt(all(isinstance(x, _kit.TmTable) and isinstance(x.itemDelegate(), _kit.TableDelegate)
              and isinstance(x.header(), _kit.TmHeader) for x in _tabellen.values())
          and venster.details_leeg is venster.tabel.leeg and venster.diensten_leeg is venster.diensten.leeg,
          "design kit: every table is a TmTable (rows like the Overview's, the sort arrow in the header's own room, "
          "the empty state inside the list)")
    klopt(venster.boom.delegate.meters == {1: "processor", 2: "geheugen", 3: "schijf"}
          and venster.geschiedenis.delegate.meters == {1: "processor", 2: "schijf"}
          and venster.diensten.isColumnHidden(1),
          "design kit: Processor, Memory and Disk get the Overview's thin bars; Services shows the description under "
          "the name")
    venster.ga_naar("processes")
    venster.nieuwe_meting(m)
    app.processEvents()
    _g0 = _bf.index(0, 0)
    _ff_naam = next(_bf.index(j, 0, _g0) for j in range(_bf.rowCount(_g0))
                    if _bf.index(j, 0, _g0).data(_tv.KEY_ROLE) == _ff_taak.sleutel)
    klopt(_g0.data(_kit.GROUP_HEADER_ROLE) == 0 and _g0.data() == "Apps" and _g0.data(_kit.SUB_ROLE) == "3 programma's"
          and venster.boom.isFirstColumnSpanned(0, _g0.parent())
          and not (_bf.flags(_g0) & _QtA.ItemFlag.ItemIsSelectable)
          and _ff_naam.data() == _ff_taak.naam and _ff_naam.data(_kit.SUB_ROLE) == "2 processen",
          f"Processes: a group is a section header with a count ('{_g0.data()}', '{_g0.data(_kit.SUB_ROLE)}'), a "
          f"program shows its number of processes under its name ('{_ff_naam.data(_kit.SUB_ROLE)}')")
    klopt(len(venster.processes_totals) == 4
          and all(isinstance(k, _kit.StatCard) for k in venster.processes_totals.values())
          and venster.processes_totals["processor"].waarde.text() != "–"
          and venster.processen_pagina.kop.aantal.text().endswith("processen"),
          "Processes: the four totals as the Overview's small cards, and the count next to the heading")
    _echt_users = tb.bt.users
    _twee = [bt.UserUsage(1000, "bugie", "Bugie", 40, 12.0, int(3e9), 1e6, True),
             bt.UserUsage(1001, "gast", "", 3, 0.5, int(2e8), 0.0, False)]
    tb.bt.users = lambda regels: list(_twee)
    try:
        venster.ga_naar("users")
        venster.nieuwe_meting(m)
        _rijen_u = dict(venster.user_rows)
        _twee.pop()
        venster.nieuwe_meting(m)
    finally:
        tb.bt.users = _echt_users
    klopt(len(_rijen_u) == 2 and list(venster.user_rows) == [1000]
          and all(isinstance(r, _kit.MetricRow) and r.meters is not None for r in _rijen_u.values())
          and _rijen_u[1000].icoon.text() == "B" and _rijen_u[1000].meters.getallen[0].text() == "12%"
          and isinstance(venster.gebruikers_kaart, _kit.TmCard) and venster.gebruikers_model.rowCount() == 1
          and abs(_rijen_u[1000].meters.balken[0].deel - 0.12) < 0.002,
          "Users: each person as the Overview's row (letter tile, name, thin bars) in a card; someone who signs out "
          "goes")
    _perf = venster.perf
    klopt(_perf.styleSheet() == "" and all(isinstance(p.held, _kit.HeroCard) for p in _perf.panelen.values())
          and all(isinstance(x, _tp.PerfTile) and x.objectName() == "tegel" for x in _perf.tegels.values())
          and _perf.tegels[_perf.gekozen].property("gekozen") == "true"
          and isinstance(_perf.stapel, _tp.Stapel),
          "Performance details: tiles on the left (the chosen one a card), each part in the Overview's big card, "
          "no style sheet of its own")
    klopt(all(isinstance(k, _kit.HeroCard) for k in (venster.kaart_processor, venster.kaart_geheugen,
                                                      venster.kaart_schijf, venster.kaart_internet))
          and isinstance(venster.over_kaart, _kit.TmCard)
          and all(isinstance(r, _kit.MetricRow) for r in venster.paginas["opstarten"].findChildren(tb.OpstartRij)),
          "Performance and Startup (simple): the Overview's big cards, 'About this computer' as a card, the startup "
          "programs as the Overview's rows")

    # Review of the restyle (2026-12): one meter means one bar length, every page fits, the details are right.
    from PySide6.QtCore import QRectF as _QRectF  # noqa: E402
    _px = tb.px
    klopt(not any(hasattr(_kit, n) for n in ("tm_pagina", "TmKaart", "TmTabel", "TmKop", "TabelDelegate", "Feiten",
                                              "teken_grafiek", "teken_balk", "PAGINA_MARGES", "DEEL_ROLE", "KOP_ROLE"))
          and all(hasattr(_kit, n) for n in ("tm_page", "TmCard", "TmTable", "TmHeader", "TableDelegate", "FactList",
                                             "draw_graph", "draw_bar", "meter_fraction", "FRACTION_ROLE")),
          "design kit: its own names are English (CLAUDE.md)")
    # 2 and 12: the same program has the same processor and memory bar, and the same number, on Overview and Processes.
    venster.ga_naar("programmas")
    venster.nieuwe_meting(m)
    venster.ga_naar("processes")
    venster.nieuwe_meting(m)
    app.processEvents()
    _ff_rij = next(r for r in venster.rijen.values() if r.taak.sleutel == _ff_taak.sleutel)
    _ff_boom = venster.boom_model.taken[_ff_taak.sleutel]
    _ff_nu = next(x for x in m["taken"] if x.sleutel == _ff_taak.sleutel)

    def _deel(item) -> float:
        waarde = item.data(_kit.FRACTION_ROLE)
        return float(waarde) if isinstance(waarde, (int, float)) else -1.0

    klopt(abs(_ff_rij.getallen.balk_processor.deel - _deel(_ff_boom[1])) < 0.002
          and abs(_ff_rij.getallen.balk_geheugen.deel - _deel(_ff_boom[2])) < 0.002
          and abs(_deel(_ff_boom[1]) - _ff_nu.processor / 100) < 0.002
          and _ff_rij.getallen.processor.text() == _ff_boom[1].data(_QtA.ItemDataRole.DisplayRole),
          f"one meter, one bar: Firefox's processor and memory bars are as long on the Overview as on Processes, "
          f"with the same number ({_ff_rij.getallen.processor.text()!r}, {_ff_boom[1].data()!r})")
    # 3: the Internet ring of Processes follows the same busiest moment as the Overview's ring.
    venster._internet_top = 1 << 20   # as in a window just opened: nothing busy seen yet
    venster.__dict__.pop("_processen_internet_top", None)
    venster.ga_naar("programmas")
    venster.nieuwe_meting(dict(m, binnen=8e6, buiten=0.0))   # a busy moment while the Overview is shown
    venster.nieuwe_meting(dict(m, binnen=1e6, buiten=0.0))   # then quieter
    venster.ga_naar("processes")                              # the first look at Processes
    app.processEvents()
    _ring_p = venster.processes_totals["internet"].ring.deel
    _ring_o = venster.ringen["internet"].ring.deel
    klopt(abs(_ring_p - _ring_o) < 0.002 and _ring_p < 0.5,
          f"Processes: the Internet ring is as full as the Overview's, not full on first sight ({_ring_p:.2f}, "
          f"{_ring_o:.2f})")
    # B668: the drive keeps a part for itself (5 % on ext4, more on a btrfs drive that is almost full). The ring counts
    # it as taken, as Files does: "0 B free" is a full ring.
    _real_usage = shutil.disk_usage
    shutil.disk_usage = lambda _p: _types.SimpleNamespace(total=1000 * 10**9, used=900 * 10**9, free=0)
    venster.nieuwe_meting(dict(m))
    _full = venster.ringen["opslag"].ring.deel
    shutil.disk_usage = _real_usage
    klopt(_full == 1, f"Overview: the Storage ring is full when nothing is free ({_full:.2f})")
    # 5: no Status column; the state is the second line under the name, like 'Part of BugOS' on the Overview.
    _plasma_sub = venster.boom_model.taken[_plasma.sleutel][0].data(_kit.SUB_ROLE) or ""
    klopt(venster.boom_model.columnCount() == 4 and ("Hoort bij BugOS" in _plasma_sub or "Niet van jou" in _plasma_sub),
          f"Processes: the state is the line under the name, no column of its own ({_plasma_sub!r})")
    # On screen from here: the widths matter.
    venster.resize(1000, 700)
    venster.show()
    app.processEvents()
    venster.ga_naar("processes")
    venster.nieuwe_meting(m)
    venster.boom.expandAll()
    app.processEvents()
    klopt(venster.boom.header().sectionSize(0) >= _px(300) and venster.boom.horizontalScrollBar().maximum() == 0,
          f"Processes at 1000x700: the names get the room (Name {venster.boom.header().sectionSize(0)} px), the meter "
          f"columns stay narrow")
    # 4: a process under a program starts right of the program's name, never left of it.
    _ouder = venster.boom_filter.mapFromSource(_ff_boom[0].index())
    _kind = venster.boom_filter.index(0, 0, _ouder)
    _naam_x = getattr(venster.boom.delegate, "name_left", None)
    _x_ouder = _naam_x(_QRectF(venster.boom.visualRect(_ouder)), _ouder) if _naam_x else 0
    _x_kind = _naam_x(_QRectF(venster.boom.visualRect(_kind)), _kind) if _naam_x else 0
    klopt(_naam_x is not None and _kind.isValid() and _x_kind >= _x_ouder + 12,
          f"Processes tree: a process sits right of its program's name ({_x_ouder:.0f} -> {_x_kind:.0f})")
    # 1: Users at 1000x700: the bars go under the name instead of sliding sideways.
    tb.bt.users = lambda regels: [bt.UserUsage(1000, "bugie", "Bugie", 40, 12.0, int(3e9), 1e6, True)]
    try:
        venster.ga_naar("users")
        venster.nieuwe_meting(m)
        app.processEvents()
        app.processEvents()
    finally:
        tb.bt.users = _echt_users
    _rij_u = next(iter(venster.user_rows.values()))
    _cijfers_u = [g for g in _rij_u.meters.getallen if g.width() < g.sizeHint().width()]
    klopt(venster.gebruikers_pagina.horizontalScrollBar().maximum() == 0 and not _cijfers_u
          and _rij_u.geometry().right() <= venster.gebruikers_kaart.width(),
          f"Users at 1000x700: no sliding sideways, no number cut off (wrapped: {getattr(_rij_u, 'wrapped', None)})")
    venster.resize(1600, 900)
    app.processEvents()
    app.processEvents()
    klopt(getattr(_rij_u, "wrapped", True) is False, "Users: wide again, the bars come back next to the name")
    # Narrow, the sidebar shows only its icons; their names stay in the rows, for the screen reader (they were empty: B669).
    _bars = {}
    for _w in (900, 1600):
        venster.resize(_w, 800)
        app.processEvents()
        _bars[_w] = (venster.zij.width(), all(venster.nav.item(r).text() for r in range(venster.nav.count())),
                     venster.nav.item(0).toolTip() == venster.nav.item(0).text())
    klopt(_bars == {900: (64, True, True), 1600: (_px(204), True, False)},
          f"B669: the sidebar at 900 and at 1600 px: width, a name in every row, that name as a tooltip ({_bars})")
    # 6: Details (advanced) at 1280x800: no scroll bar to slide sideways; the command line takes the rest.
    venster.resize(1280, 800)
    venster.ga_naar("details")
    venster.nieuwe_meting(m)
    app.processEvents()
    _kop_d = venster.tabel.header()
    _breedte_d = sum(_kop_d.sectionSize(k) for k in range(13) if not venster.tabel.isColumnHidden(k))
    klopt(venster.tabel.horizontalScrollBar().maximum() == 0 and _breedte_d <= venster.tabel.viewport().width() + 1
          and not venster.tabel.isColumnHidden(12) and _kop_d.sectionSize(12) >= _px(140)
          and "::corner" in tb.stijl(),
          f"Details (advanced) at 1280x800: every column fits ({_breedte_d} <= {venster.tabel.viewport().width()}), "
          f"the command line gets the rest, no stray corner square")
    venster.resize(1000, 700)
    app.processEvents()
    _breedte_d = sum(_kop_d.sectionSize(k) for k in range(13) if not venster.tabel.isColumnHidden(k))
    klopt(venster.tabel.horizontalScrollBar().maximum() == 0 and _breedte_d <= venster.tabel.viewport().width() + 1
          and venster.tabel.isColumnHidden(7) and not venster.tabel.isColumnHidden(4)
          and not venster.tabel.isColumnHidden(12),
          "Details (advanced) at 1000x700: the least important columns step aside (threads first), never a scroll bar")
    venster.resize(1280, 800)
    app.processEvents()
    # 7: the meaning of the grey rows is in the line under the heading, not a sentence at the bottom of the page.
    klopt(venster.details_legenda is venster.details.kop.sub and "Grijze regels" in venster.details.kop.sub.text(),
          "Details: what grey rows mean is part of the explanation under the heading")
    # 14: the table draws with fonts made once (not a new font for every cell, every second).
    venster.tabel.viewport().grab()
    _n_fonts = len(getattr(venster.tabel.delegate, "_fonts", {}) or {})
    venster.tabel.viewport().grab()
    klopt(0 < _n_fonts <= 8 and len(venster.tabel.delegate._fonts) == _n_fonts,
          f"Details: the table reuses its fonts ({_n_fonts})")
    # B569: a script in a command line (bash -c) has line breaks: the row shows how it begins, on one line.
    from PySide6.QtCore import QRect as _QRect569  # noqa: E402
    _script = "bash -c set -e\ncd /home/me/project\nfor f in *.mp4; do\n\tconvert $f\ndone\r\nsleep 60\nexit 0"
    venster.proces_model.zet([_dc.replace(_regels_m[100], pid=900 + i, cmdline=x) for i, x in
                              enumerate((_script, " ".join(_script.split())))])
    app.processEvents()
    _cellen = [venster.tabel.visualRect(venster.tabel.model().index(i, 12)) for i in range(2)]
    _begin = [venster.tabel.viewport().grab(_QRect569(c.left() + 8, c.top(), 100, c.height())).toImage() for c in _cellen]
    _leeg569 = venster.tabel.viewport().grab(_QRect569(_cellen[1].left() + 8, _cellen[1].bottom() + 40, 100,
                                                       _cellen[1].height())).toImage()
    klopt(_begin[0] == _begin[1] != _leeg569,
          f"B569: Details: the command line of a script with several lines looks like the same on one line "
          f"({_begin[0] == _begin[1]}, {_cellen[0].width()} wide)")
    venster.nieuwe_meting(m)
    # 9: the simple Performance cards: the line is always the same height; a card with many facts grows instead.
    _g = venster.kaart_processor.grafiek
    klopt(_g.minimumHeight() == _g.maximumHeight() == _px(getattr(_tu2, "MEET_GRAFIEK", 0)) == _px(90)
          and venster.kaart_geheugen.grafiek.maximumHeight() == _px(90),
          "Performance (simple): every card's line is 90 px, never squashed by its facts")
    # 10: the small lines of the Performance tiles are 38 px, with room under them.
    venster.ga_naar("performance")
    app.processEvents()
    _tg = venster.perf.tegels["cpu"].grafiek
    klopt(_tg.height() == _px(38) and _tp.TILE_GRAPH_INSET > 0,
          f"Performance tiles: a 38 px line that never lies on the card's edge ({_tg.height()})")
    # 11: Services: a search that finds nothing says so, inside the list.
    venster.ga_naar("services")
    _wacht()
    venster.diensten_zoek.setText("zzzz")
    app.processEvents()
    _leeg_s = not venster.diensten.leeg.isHidden() and venster.diensten.leeg.text().startswith("Niets gevonden")
    venster.diensten_zoek.setText("")
    app.processEvents()
    klopt(_leeg_s and venster.diensten.leeg.isHidden(),
          "Services: a search that finds nothing says so in the list; clearing it shows the services again")

    # Second review of the restyle (2026-12): large letters and a narrow window together, and the small details.
    # Each part is tried on its own, in a holder without a layout, so the width set here is the width it gets.
    from PySide6.QtGui import QColor as _QColorT  # noqa: E402
    from PySide6.QtWidgets import QWidget as _QW  # noqa: E402
    _houder = _QW()
    _houder.resize(1400, 900)
    _houder.show()

    def _breedte(w, breed: int, hoog: int | None = None) -> None:
        w.resize(breed, hoog if hoog is not None else max(w.height(), w.minimumSizeHint().height()))
        app.processEvents()

    # 1: a row with three bars that is too narrow even for one line of bars under the name stacks them, one per line.
    _rij3 = _kit.MetricRow(None, "Bugie (you)", "bugie · 40 processes", letter="B", naam_breedte=220,
                           meters=[("Processor", "processor", 52), ("Memory", "geheugen", 76), ("Disk", "schijf", 80)])
    _rij3.setParent(_houder)
    _rij3.meters.zet_meter(1, 0.5, "16.0 GB")
    _rij3.show()
    _breedte(_rij3, 1200, 60)
    _breed3 = (_rij3.wrapped, _rij3.meters.stacked)
    _breedte(_rij3, _rij3._wrapped_width() + 10, 120)
    _half3 = (_rij3.wrapped, _rij3.meters.stacked)
    _breedte(_rij3, _rij3._wrapped_width() - 20, 200)
    _smal3 = (_rij3.wrapped, _rij3.meters.stacked)
    _min3 = _rij3.minimumSizeHint().width()
    _breedte(_rij3, _min3, 200)
    _rij3.layout().activate()
    _passen3 = all(g.width() >= g.sizeHint().width() and g.geometry().right() <= _rij3.meters.width()
                   for g in _rij3.meters.getallen) and _rij3.meters.geometry().right() <= _rij3.width()
    _breedte(_rij3, 1200, 60)
    klopt(_breed3 == (False, False) and _half3 == (True, False) and _smal3 == (True, True) and _passen3
          and _min3 < _rij3._wrapped_width(stacked=False) and (_rij3.wrapped, _rij3.meters.stacked) == (False, False),
          f"MetricRow: next to the name, under it, and too narrow for a line of bars one per line, nothing cut off "
          f"({_breed3} -> {_half3} -> {_smal3}, min {_min3} px); wide again, back next to the name")
    # 2: a Performance panel puts fewer small cards in a row, and one fact per line, in a narrow window.
    _cpu2 = _tp.CpuPanel()
    _cpu2.setParent(_houder)
    for _i, (_s, _n) in enumerate((("a", "Utilization"), ("b", "Speed"), ("c", "Processes"), ("d", "Threads"),
                                    ("e", "Handles"), ("f", "Temperature"))):
        _cpu2.getal(_s, _n, f"{_i * 1234} units")
    for _s, _n, _w in (("m", "Model", "Intel Core i5-1235U"), ("k", "Cores", "10"), ("l", "Logical processors", "12"),
                       ("v", "Virtualisation", "Enabled")):
        _cpu2.feit(_s, _n, _w)
    _cpu2.show()
    _breedte(_cpu2, 1100)
    _veel = (_cpu2.kolommen, _cpu2.paren)
    _smal_p = _cpu2.minimumSizeHint().width()
    _breedte(_cpu2, _smal_p)
    _weinig = (_cpu2.kolommen, _cpu2.paren)
    _cpu2.layout().activate()
    _geknipt_p = [k.waarde.text() for k in _cpu2._getal.values() if k.waarde.width() < k.waarde.sizeHint().width()]
    klopt(_veel == (3, 2) and _weinig[0] < 3 and _weinig[1] == 1 and not _geknipt_p,
          f"Performance: three small cards and two facts side by side when there is room, fewer in a narrow panel, "
          f"nothing cut off ({_veel} -> {_weinig}, min {_smal_p} px)")
    # The scale of a big card's line goes on its own line when the card is too narrow for both.
    _leg = _tp.LegendRow(tb.label("Last 60 seconds", "klein", wrap=False))
    _leg.setParent(_houder)
    _leg.links_lay.insertWidget(0, _tp.stip_legenda([("Received", _QColorT("#2a9d55")), ("Sent", _QColorT("#999"))]))
    _leg.show()
    _breedte(_leg, _leg.together_width() + 40)
    _samen = _leg.apart
    _breedte(_leg, _leg.minimumSizeHint().width())
    klopt(_samen is False and _leg.apart is True and _leg.minimumSizeHint().width() < _leg.together_width(),
          "Performance: the scale ('Last 60 seconds') moves under the legend when there is no room next to it")
    # 3: a toolbar too narrow for one line puts its buttons on a second line instead of squeezing the search field.
    _balk = _kit.ListToolbar("Zoeken", naam="Zoek een dienst", filters=[tb.label("Alle · Computer · Van jou", "")])
    _balk.setParent(_houder)
    for _tekst, _ic in (("Starten", "afspelen"), ("Stoppen", "pauze"), ("Opnieuw starten", "verversen")):
        _balk.knop(_tekst, _ic)
    _balk.knop("Vernieuwen")
    _balk.show()
    _breedte(_balk, _balk.one_line_width() + 20)
    _een = _balk.two_lines
    _breedte(_balk, _balk.one_line_width() - 40)
    _balk.layout().activate()
    _zoek_breed = _balk.zoek.width()
    _knop_smal = [k.text() for k in _balk.knoppen if k.width() < k.sizeHint().width()]
    klopt(_een is False and _balk.two_lines is True and _zoek_breed >= _px(_kit.ListToolbar.SEARCH_MIN)
          and not _knop_smal and _balk.minimumSizeHint().width() < _balk.one_line_width(),
          f"List toolbar: too narrow for one line, the buttons go to a second line (search field {_zoek_breed} px, "
          f"cut off: {_knop_smal})")
    # B673: half a laptop screen (640 px, or 1366 / 2): every part does with the room that is left.
    # The toolbar: the filters under the search field, the buttons over more lines; wide again, all on one line.
    _parts673 = [_balk.zoek, *_balk.filters, *_balk.knoppen]
    _seen673 = []
    for _w in (_balk._width(_balk.knoppen) - 10, _balk.minimumSizeHint().width(), _balk.one_line_width() + 20):
        _breedte(_balk, _w)
        _balk.layout().activate()
        _seen673.append(([len(line) for line in _balk.lines],
                         all(w.width() >= (_px(_kit.ListToolbar.SEARCH_MIN) if w is _balk.zoek and _w > _px(200)
                                           else w.minimumSizeHint().width() if w is _balk.zoek else w.sizeHint().width())
                             and w.mapTo(_balk, w.rect().topRight()).x() < _w for w in _parts673),
                         [w for line in _balk.lines for w in line] == _parts673))
    klopt([x[0] for x in _seen673] == [[2, 2, 2], [1, 1, 1, 1, 1, 1], [6]] and all(x[1] and x[2] for x in _seen673),
          f"B673: List toolbar: narrower still, the buttons take more lines and the filters go under the search field, in "
          f"the same order, nothing cut off; wide again, one line ({_seen673})")
    # The heading of a list: no room for the heading, the count and the action together: the count goes.
    from bugos_ui import Knop  # noqa: E402
    _head673 = _kit.SectionHeader("Open programs", "12 programs", Knop("Show background (4)", "stil"))
    _head673.setParent(_houder)
    _head673.show()
    _all673 = _head673._line_width() + _head673._count_width()
    _counts673 = []
    for _w in (_all673 + 5, _all673 - 5, _head673.minimumSizeHint().width(), _all673 + 5):
        _breedte(_head673, _w)
        _head673.layout().activate()
        _counts673.append((_head673.aantal.isVisible(), _head673.titel.width() >= _head673.titel.sizeHint().width()))
    klopt(_counts673 == [(True, True), (False, True), (False, True), (True, True)],
          f"B673: the heading of a list keeps its words; the count goes when there is no room ({_counts673})")
    # Details: at its narrowest the numbers go without their bars before the last columns go, and the names stay readable.
    _table673 = _tu2.ProcesTabel(venster.proces_filter)
    _table673.zet_kolommen(_tu2.DETAILS_ADVANCED, True)
    _table673.setParent(_houder)
    _table673.show()
    _seen673 = {}
    for _w in (1100, 700, 510, 430, 1100):
        _breedte(_table673, _px(_w), 400)
        _kop = _table673.header()
        _seen673.setdefault(_w, []).append(
            ([k for k in range(13) if not _table673.isColumnHidden(k)], _kop.sectionSize(4) == _px(_tu2.KOLOM_METER),
             _kop.sectionSize(0) >= _px(140), _table673.horizontalScrollBar().maximum() == 0))
    klopt(_seen673 == {1100: [([0, 1, 2, 4, 5, 6, 7, 11, 12], True, True, True)] * 2, 700: [([0, 1, 4, 5, 12], True, True, True)],
                       510: [([0, 1, 4, 5], True, True, True)], 430: [([0, 1, 4, 5], False, True, True)]},
          f"B673: Details in a narrow window: columns step aside, at last the bars of the numbers, never the names "
          f"({_seen673})")
    # Overview: the four rings next to the big card, under it, and one on a row.
    _top673 = _tu2.OverviewTop(_tu2.HeldKaart(), [_tu2.RingKaart("geheugen", n) for n in ("Memory", "Storage", "Internet", "Disk")])
    _top673.setParent(_houder)
    _top673.show()
    _seen673 = []
    for _w in (_top673.nodig(3) + 20, _top673.nodig(3) - 5, _top673.nodig(2) - 5, _top673.nodig(3) + 20):
        _breedte(_top673, _w, 700)
        _top673.layout().activate()
        _seen673.append((_top673.kolommen, _top673.delen[1].y() > _top673.delen[0].geometry().bottom(),
                         max(d.geometry().right() for d in _top673.delen) < _top673.width()))
    klopt(_seen673 == [(3, False, True), (2, True, True), (1, True, True), (3, False, True)],
          f"B673: Overview: the four rings next to the big card, or under it in twos or one by one ({_seen673})")
    # Performance: too narrow for the tiles next to the cards: small tiles above them, in the same order.
    _view673 = _tp.PerformanceView()
    _view673.setParent(_houder)
    _view673.show()
    _view673.bijwerken(dict(_tu2.voorbeeld_meting(3), disks={"nvme0n1": {}, "sdb": {}}), {})
    _view673.bijwerken(dict(_tu2.voorbeeld_meting(4), disks={"nvme0n1": {}, "sda": {}, "sdb": {}}), {})
    _seen673 = []
    for _w in (900, 560, 500, 900):
        _breedte(_view673, _px(_w), 700)
        _wacht()
        _tiles = [_view673.tegels[s] for s in _view673.volgorde()]
        _spots = [(t.mapTo(_view673, t.rect().topLeft()).y(), t.mapTo(_view673, t.rect().topLeft()).x()) for t in _tiles]
        _seen673.append((_view673.above, _view673.tiles.kolommen, _spots == sorted(_spots),
                         _view673.stapel.width() >= _view673.panelen["cpu"].minimumSizeHint().width(),
                         all(t.waarde.width() >= t.waarde.sizeHint().width() for t in _tiles)))
    klopt([x[:2] for x in _seen673] == [(False, 1), (True, 3), (True, 2), (False, 1)] and all(all(x[2:]) for x in _seen673),
          f"B673: Performance: the tiles next to the cards, or small and above them in a narrow window, always in the same "
          f"order (also a disk that came later), nothing cut off ({_seen673})")
    # B678: a quiet network ('512 bytes/s' twice) made every tile wider than their column: all were cut off.
    _wide678 = {}
    for _n in (0.0, 1.0, 512.0, 999.0, 1500.0, 999_900.0, 123_456_789.0):
        _view673.bijwerken(dict(_tu2.voorbeeld_meting(5), nets={"wlp2s0": {"rx": _n, "tx": _n}}), {})
        _wacht()
        _tile = next(t for s, t in _view673.tegels.items() if s.startswith("net:"))
        _wide678[_tile.waarde.text()] = (_tile.width() <= _px(_tp.PerformanceView.TILES), _tile.waarde.width()
                                         >= _tile.waarde.sizeHint().width())
    klopt(all(a and b for a, b in _wide678.values()) and "↓ 0,5 kB/s  ↑ 0,5 kB/s" in _wide678 and "↓ 0 kB/s  ↑ 0 kB/s" in _wide678,
          f"B678: Performance: the network's tile fits the column of tiles at every speed ({_wide678})")
    _houder.close()
    _houder.deleteLater()
    app.processEvents()
    venster.ga_naar("programmas")
    venster.ga_naar("services")
    app.processEvents()
    # Defect 4: a service without a description has no stray separator in front of 'Part of BugOS'.
    _naam_kolom = venster.diensten_model.kolommen[0]
    _sub_d = _naam_kolom.sub(bt.Service("dbus.service", "", active="active", sub="running", protected=True))
    _sub_beide = _naam_kolom.sub(bt.Service("cups.service", "CUPS Scheduler", protected=True))
    _sub_eigen = _naam_kolom.sub(bt.Service("syncthing.service", "Syncthing", user=True))
    klopt(_sub_d == "Hoort bij BugOS" and _sub_beide == "CUPS Scheduler · Hoort bij BugOS" and _sub_eigen == "Syncthing",
          f"Services: no stray ' · ' in front when a service has no description ({_sub_d!r}, {_sub_beide!r})")
    # Defect 5: the whole computer's processor is one number on every page (whole percents), also under 10 %.
    venster.ga_naar("programmas")
    venster.nieuwe_meting(dict(m, processor=7.7))
    _held_cpu = venster.held.procent.text()
    venster.ga_naar("processes")
    venster.nieuwe_meting(dict(m, processor=7.7))
    _proc_cpu = venster.processes_totals["processor"].waarde.text()
    venster.ga_naar("performance")
    venster.nieuwe_meting(dict(m, processor=7.7))
    _perf_cpu = venster.perf.cpu.held.getal.text() + venster.perf.cpu.held.teken.text()
    klopt(_held_cpu + "%" == _proc_cpu == _perf_cpu == "8%",
          f"the whole computer's processor reads the same on Overview, Processes and Performance "
          f"({_held_cpu!r}, {_proc_cpu!r}, {_perf_cpu!r})")
    venster.ga_naar("services")   # (where the checks below expect to start from)
    venster.hide()
    app.processEvents()

    # Back to the simple view: the advanced pages go away, and that is remembered too.
    venster.geavanceerd.setChecked(False)
    app.processEvents()
    klopt(not venster.is_geavanceerd() and venster.huidige() == "programmas" and venster.zij.isHidden()
          and venster.tabel.isColumnHidden(7) and tb.read_settings().get("advanced") is False,
          "advanced off: back to the simple tabs and the simple Details columns, and remembered")
    # Review 8: the simple Details pairs processor and memory with the Overview's bars too (not bare numbers).
    venster.ga_naar("details")
    venster.nieuwe_meting(m)
    app.processEvents()
    _pf = venster.proces_filter
    klopt(_pf.rowCount() > 0 and all(isinstance(_pf.index(0, k).data(_kit.FRACTION_ROLE), float) for k in (4, 5))
          and venster.tabel.delegate.meters.get(4) == "processor",
          "Details (simple view): processor and memory have the thin bars, as on the Overview")

    # B604: Performance: after a new layout of the cards the grid must still hear that a card got taller or lower. The
    # card of the internet stands in the second row, where no taller card hides it.
    venster.show()
    venster.ga_naar("prestaties")
    venster.meet_plooi.herschik()

    def _hoogte_604(naam: str) -> tuple[int, int, int]:
        k = venster.kaart_internet
        k.zet_apparaat(naam)
        for _ in range(40):   # a new height travels up through the layouts, one after the other
            app.processEvents()
            _tijd.sleep(0.01)
        return k.height(), k.apparaat.height(), k.apparaat.heightForWidth(k.apparaat.width())

    _kort_604 = _hoogte_604("Ethernet")
    _lang_604 = _hoogte_604("A network adapter with such a long name that it takes several lines in a card this wide")
    _weer_604 = _hoogte_604("Ethernet")

    # B570: the same cards without a mouse. Tab goes from card to card, Enter and Space open the large view (keeping the
    # key down does nothing more), and Back brings you to the card you came from.
    from PySide6.QtCore import Qt as _Qt570  # noqa: E402
    from PySide6.QtGui import QKeyEvent as _QKeyEvent  # noqa: E402
    from PySide6.QtTest import QTest as _QTest570  # noqa: E402

    _kaarten_570 = [k for k in venster.findChildren(tb.MeetKaart) if k.isVisible()]
    venster.activateWindow()
    _kaarten_570[0].setFocus(_Qt570.FocusReason.TabFocusReason)
    _tab_570 = [app.focusWidget()]
    for _ in _kaarten_570[1:]:
        _QTest570.keyClick(app.focusWidget() or venster, _Qt570.Key.Key_Tab)
        _tab_570.append(app.focusWidget())
    _open_570 = []
    for _toets in (_Qt570.Key.Key_Return, _Qt570.Key.Key_Enter, _Qt570.Key.Key_Space):
        venster.kaart_geheugen.setFocus(_Qt570.FocusReason.TabFocusReason)
        _QTest570.keyClick(venster.kaart_geheugen, _toets)
        for _ in range(3):
            app.sendEvent(app.focusWidget() or venster, _QKeyEvent(_QKeyEvent.Type.KeyPress, _toets.value,
                                                                   _Qt570.KeyboardModifier.NoModifier, "", True))
        _open_570.append((venster.huidige(), venster.perf.gekozen))
        venster.perf.terug.click()
        _open_570.append((venster.huidige(), app.focusWidget() is venster.kaart_geheugen))
    klopt(len(_kaarten_570) >= 4 and _tab_570 == _kaarten_570
          and _open_570 == [("performance", "memory"), ("prestaties", True)] * 3,
          f"B570: Performance (simple): the cards work with the keyboard ({len(_kaarten_570)} cards, with Tab "
          f"{sum(k in _tab_570 for k in _kaarten_570)}, Enter and Space {_open_570})")
    venster.hide()
    klopt(_lang_604[2] > _kort_604[2] and _lang_604[1] >= _lang_604[2] and _lang_604[0] > _kort_604[0]
          and _weer_604 == _kort_604,
          f"B604: Performance (simple): a card grows with its text and shrinks again (card, name, needed: {_kort_604}, "
          f"{_lang_604}, {_weer_604})")
    venster.zet_geavanceerd(True, bewaar=False)
    venster.tweede_start(["--prestaties"])
    klopt(venster.huidige() == "performance", f"B712: --prestaties opens the page that has a row in the advanced sidebar ({venster.huidige()})")
    venster.tweede_start(["--services"])
    klopt(venster.is_geavanceerd() and venster.huidige() == "services",
          "bugos-task-manager --services opens the Services page (in the advanced view)")
    venster.zet_geavanceerd(False)
finally:
    venster.close()  # stopt ook het meten op de achtergrond

# B583: a job in the background (the list of services) that is ready when the window is gone, or closed: nobody gets the
# answer. It went to a page that was deleted already: 'Internal C++ object already deleted'.
import shiboken6 as _shiboken  # noqa: E402

_antwoord_583 = {}
for _hoe_583, _weg_583 in (("deleted", _shiboken.delete), ("closed", lambda w: w.close())):
    _w583 = tb.Taakbeheer()
    _w583.stop_meten()
    _antwoord_583[_hoe_583] = []
    _w583.op_achtergrond(lambda: _tijd.sleep(0.2) or "ready", _antwoord_583[_hoe_583].append)
    _weg_583(_w583)
    for _ in range(60):
        app.processEvents()
        _tijd.sleep(0.01)
klopt(_antwoord_583 == {"deleted": [], "closed": []},
      f"B583: an answer for a window that is gone goes nowhere ({_antwoord_583})")

# B546: close the window while a service is being started (systemctl waits for the password) and while a measurement
# takes long (a graphics card that does not answer). The window goes at once, systemctl is stopped, and the program ends
# without a crash. It is the real program, in a process of its own.
_wacht_546 = TMP / "systemctl-waits"
schrijf(_wacht_546, "#!/bin/sh\ncase \"$*\" in\n"
                    "  *list-units*json*) echo '[{\"unit\":\"demo.service\",\"load\":\"loaded\",\"active\":\"inactive\"}]';;\n"
                    "  *list-unit-files*json*) echo '[]';;\n"
                    f"  *start*) echo $$ >{TMP / 'waiting.pid'}; exec sleep 40;;\nesac\n")
_wacht_546.chmod(0o755)
_kind_546 = f'''
import importlib.machinery, importlib.util, os, sys, time
sys.path.insert(0, {str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python")!r})
loader = importlib.machinery.SourceFileLoader("tm", {str(ROOT / "system_files" / "usr" / "bin" / "bugos-task-manager")!r})
tm = importlib.util.module_from_spec(importlib.util.spec_from_loader("tm", loader))
sys.modules["tm"] = tm
loader.exec_module(tm)
from PySide6.QtCore import QTimer
import bugos_tasks_views as views
views.vraag_ja = lambda *a, **k: True
real, meet, slow = tm.uitvoeren, tm.bt.Meter.meet, []
tm.bt.Meter.meet = lambda self: (slow and time.sleep(3.5), meet(self))[1]

def someone(app, window):
    def start():
        window.diensten.setCurrentIndex(window.diensten.model().index(0, 0))
        window.dienst_actie("start")
        slow.append(True)
        QTimer.singleShot(2300, close)

    def close():
        t = time.monotonic()
        window.close()
        print("closing:", round(time.monotonic() - t, 1), window.isVisible(), flush=True)
    window.ga_naar("services")
    QTimer.singleShot(1500, start)
    return real(app, window)

tm.uitvoeren = someone
sys.argv = ["bugos-task-manager"]
sys.exit(tm.main())
'''
_t546 = _tijd.monotonic()
_p546 = subprocess.run([sys.executable, "-c", _kind_546], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "BUGOS_SYSTEMCTL": str(_wacht_546), "BUGOS_MEERDERE": "1"})
_duur_546 = _tijd.monotonic() - _t546
_dicht_546 = _p546.stdout.split("closing:")[-1].split()
_pid_546 = (TMP / "waiting.pid").read_text().strip() if (TMP / "waiting.pid").is_file() else ""
klopt(len(_dicht_546) == 2 and float(_dicht_546[0]) < 0.5 and _dicht_546[1] == "False",
      f"B546: the window closes at once, also when a service or a measurement keeps you waiting (seconds, still "
      f"visible: {_dicht_546})")
klopt(_pid_546.isdigit() and not Path(f"/proc/{_pid_546}").exists(),
      f"B546: the systemctl that waits for a password stops with the window (process {_pid_546})")
klopt(_p546.returncode == 0 and "QThread" not in _p546.stderr and _duur_546 < 20,
      f"B546: then the program ends by itself, without a crash (code {_p546.returncode}, {_duur_546:.0f} s, "
      f"{[x for x in _p546.stderr.splitlines() if 'QThread' in x or 'Error' in x]})")
if _pid_546.isdigit() and Path(f"/proc/{_pid_546}/comm").is_file() \
        and Path(f"/proc/{_pid_546}/comm").read_text().strip() == "sleep":
    os.kill(int(_pid_546), _signal.SIGKILL)   # (do not leave it behind when the check above fails)

# U311: geminimaliseerd of verborgen meet Taakbeheer niet; weer in beeld meteen wel; stoppen gaat meteen.
import bugos_tasks_ui as _tu  # noqa: E402

_d = _tu.Meetdraad()
_tel = []
_d.meter.meet = lambda: _tel.append(1) or {}
_d.zet_zichtbaar(False)
_d.start()
_tijd.sleep(0.6)
_verborgen = len(_tel)
_d.zet_zichtbaar(True)
_tijd.sleep(0.4)
_zichtbaar = len(_tel)
_t0 = _tijd.time()
_d.stop()
_d.wait(3000)
klopt(_verborgen == 0 and _zichtbaar >= 1 and _tijd.time() - _t0 < 1.0,
      f"U311: Taakbeheer meet niet als het venster weg is, wel meteen weer in beeld, en stopt meteen ({_verborgen}, {_zichtbaar})")

# D-16: lange namen in het midden ingekort (het eind zegt wat het is), en de tooltip volgt het thema (geen licht vlak
# in het donkere thema).
from PySide6.QtCore import Qt as _Qt16  # noqa: E402
from PySide6.QtGui import QFontMetrics as _FM16  # noqa: E402

import bugos_ui as _ui16  # noqa: E402

_tabel16 = _tu.ProcesTabel(_tu.ProcesFilter())
_naam16 = "polkit-kde-authentication-agent-1"
_kort16 = _FM16(_tabel16.font()).elidedText(_naam16, _tabel16.textElideMode(), 160)
klopt(_tabel16.textElideMode() == _Qt16.TextElideMode.ElideMiddle and _kort16.endswith("agent-1")
      and len(_kort16) < len(_naam16), f"D-16: een lange naam wordt in het midden ingekort ({_kort16!r})")
_tips16 = {}
for _thema in ("licht", "donker"):
    _k = _ui16.KLEUREN[_thema]
    _blad = _ui16._stijlblad(_k)
    _regel = next((r for r in _blad.splitlines() if r.startswith("QToolTip")), "")
    _tips16[_thema] = _regel
klopt(all(f"background: {_ui16.KLEUREN[th]['vlak']}" in r and f"color: {_ui16.KLEUREN[th]['tekst']}" in r
          for th, r in _tips16.items()),
      f"D-16: de tooltip heeft in licht en donker de kleuren van het thema zelf ({_tips16['donker'][:80]})")

shutil.rmtree(TMP, ignore_errors=True)  # alleen onze eigen tijdelijke testmap
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
