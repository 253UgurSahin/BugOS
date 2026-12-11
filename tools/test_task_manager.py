#!/usr/bin/env python3
"""Test van BugOS Taakbeheer met een nep-/proc: er wordt niets op je eigen computer gestopt.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_task_manager.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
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
           ppid: int = 1) -> None:
    vlaggen = 0x00200000 if kernel else 0x00400100
    velden = ["S", str(ppid), "0", "0", "0", "-1", str(vlaggen), "0", "0", "0", "0", str(tijd), "0", "0", "0",
              "20", "0", "1", "0", "100", "1000000", str(rss)] + ["0"] * 10
    schrijf(PROC / str(pid) / "stat", f"{pid} ({naam}) " + " ".join(velden) + "\n")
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

import bugos_tasks as bt  # noqa: E402

# 1. de computer meten
klopt(bt.cpu_tijden() == (1000, 10000), "processor: bezig en totaal uit /proc/stat")
klopt(bt.aantal_kernen() == 2, "processor: 2 kernen")
klopt(bt.geheugen() == (16000000 * 1024, 8000000 * 1024), "geheugen: totaal en beschikbaar")
klopt(bt.schijf_tellers() == (2000 * 512, 4000 * 512, 120), "schijf: alleen hele schijven (geen sda1, geen loop)")
klopt(bt.netwerk_tellers() == (5000, 3000), "internet: zonder lo en docker")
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
klopt(bt.leeft([100, 999999]) == [100], "nog open: kijkt in /proc")

# 7. opstarten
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

# 8. het venster (zonder scherm)
lader = importlib.machinery.SourceFileLoader("taakbeheer", str(ROOT / "system_files" / "usr" / "bin" /
                                                               "bugos-task-manager"))
spec = importlib.util.spec_from_loader("taakbeheer", lader)
tb = importlib.util.module_from_spec(spec)
sys.modules["taakbeheer"] = tb
lader.exec_module(tb)
app = tb.maak_app("bugos-task-manager", "bugos-task-manager", ["test"])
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
    _oud_stop = tb.bt.stop
    tb.bt.stop = lambda pids, hard=False: _gestopt.append((sorted(pids), hard)) or len(pids)
    begin = _tijd.monotonic()
    venster.sluiten(venster.rijen[firefox_sleutel].taak)
    klopt(_tijd.monotonic() - begin < 0.5, "sluiten: het venster loopt niet vast terwijl KWin de vensters sluit")
    while venster.draden and _tijd.monotonic() - begin < 10:
        app.processEvents()
        _tijd.sleep(0.02)
    klopt(not venster.draden and "wordt gesloten" in venster.programmas.melding.tekst.text(),
          "sluiten: daarna de melding 'wordt gesloten'")
    # 'Geforceerd sluiten' kijkt pas bij het klikken welke processen er nu bij horen.
    venster.forceren_sleutel("bestaat-niet-meer", "Weg")
    klopt("al gesloten" in venster.programmas.melding.tekst.text() and not _gestopt,
          "geforceerd sluiten: programma is intussen weg, dan wordt er niets gestopt")
    venster.forceren_sleutel(firefox_sleutel, "Firefox webbrowser")
    while venster.draden and _tijd.monotonic() - begin < 20:
        app.processEvents()
        _tijd.sleep(0.02)
    klopt(_gestopt == [([100, 101], True)], "geforceerd sluiten: precies de processen die er nu bij Firefox horen")
    tb.bt.stop = _oud_stop
finally:
    venster.close()  # stopt ook het meten op de achtergrond

# U311: geminimaliseerd of verborgen meet Taakbeheer niet; weer in beeld meteen wel; stoppen gaat meteen.
import time as _tijd  # noqa: E402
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
