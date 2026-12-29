#!/usr/bin/env python3
"""Test van de pagina's Toetsenbord, Opstart-apps en Privacy en beveiliging van BugOS Instellingen
(bugos_config_meer en bugos_settings_meer): echte bestanden in een tijdelijke map, en de pagina's in het venster.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_settings_meer.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-settings-meer-test-"))
THUIS = TMP / "thuis"
SYSTEEM = TMP / "etc-xdg"
APPS = TMP / "share"
for m in (THUIS / ".config/autostart", SYSTEEM / "autostart", APPS / "applications", THUIS / ".local/share"):
    m.mkdir(parents=True, exist_ok=True)
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), XDG_DATA_HOME=str(THUIS / ".local/share"),
                  XDG_CONFIG_DIRS=str(SYSTEEM), XDG_DATA_DIRS=str(APPS), LC_ALL="nl_NL.UTF-8")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_config as bi  # noqa: E402
import bugos_config_meer as bm  # noqa: E402

# KDE-bestanden: een nep-kreadconfig6/kwriteconfig6 in een woordenboek (de echte zijn er niet in een test).
KDE: dict[tuple[str, str, str], str] = {}
OPDRACHTEN: list[tuple] = []


def nep_lees(bestand, groep, sleutel, standaard=""):
    return KDE.get((bestand, groep, sleutel), standaard)


def nep_schrijf(bestand, groepen, sleutel, waarde):
    groep = groepen if isinstance(groepen, str) else "/".join(groepen)
    if waarde is None:
        KDE.pop((bestand, groep, sleutel), None)
    else:
        KDE[(bestand, groep, sleutel)] = waarde
    return True


def nep_draai(*cmd, **_kw):
    OPDRACHTEN.append(cmd)
    if cmd[:2] == ("firewall-cmd", "--state"):   # a standard account: firewalld's polkit wants an administrator
        return 253, ""
    if cmd[0] == "firewall-cmd":   # waits for a firewalld that is starting
        if KDE.get(("fw", "", "")) == "starting":
            KDE[("fw", "", "")] = "aan"
        return (0, "FedoraWorkstation\n") if KDE.get(("fw", "", "")) == "aan" else (252, "")
    if cmd[0] == "busctl" and cmd[-1] == "org.fedoraproject.FirewallD1":
        return 0, "b true\n" if KDE.get(("fw", "", "")) == "aan" else "b false\n"
    if cmd[:1] == ("pkexec",):
        KDE[("fw", "", "")] = "starting" if "enable" in cmd else "uit"
        return 0, ""
    return 0, ""


bi.kde_lees, bi.kde_schrijf, bi.draai = nep_lees, nep_schrijf, nep_draai

# ------------------------------------------------------------------ 1. toetsenbord
ty = bm.typen()
klopt(ty.herhalen and ty.wachten == "gewoon" and ty.snelheid == "gewoon" and not ty.numlock,
      "toetsenbord: zonder instellingen de KDE-standaard (herhalen, 600 ms, 25 per seconde, NumLock zoals hij was)")
for wat, waarde in (("herhalen", False), ("wachten", "lang"), ("snelheid", "snel"), ("numlock", True)):
    bm.zet_typen(wat, waarde)
klopt(KDE[("kcminputrc", "Keyboard", "KeyRepeat")] == "nothing" and KDE[("kcminputrc", "Keyboard", "RepeatDelay")]
      == "1000" and KDE[("kcminputrc", "Keyboard", "RepeatRate")] == "40" and KDE[("kcminputrc", "Keyboard",
                                                                                     "NumLock")] == "0",
      "toetsenbord: geschreven in kcminputrc zoals KDE het leest")
ty = bm.typen()
klopt(not ty.herhalen and ty.wachten == "lang" and ty.snelheid == "snel" and ty.numlock, "en zo teruggelezen")
KDE[("kcminputrc", "Keyboard", "RepeatDelay")] = "300"
KDE[("kcminputrc", "Keyboard", "RepeatRate")] = "kapot"
ty = bm.typen()
klopt(ty.wachten == "kort" and ty.snelheid == "gewoon", "een eigen waarde: de dichtstbijzijnde keuze; onzin: gewoon")
bm.zet_typen("numlock", False)
klopt(KDE[("kcminputrc", "Keyboard", "NumLock")] == "2" and not bm.zet_typen("wachten", "eeuwig"),
      "NumLock uit = 'laten zoals hij was'; een onbekende keuze schrijft niets")
klopt(all(len(s) == 3 and s[0] for s in bm.SNELTOETSEN), "het lijstje sneltoetsen")
_bureau = {p.name: p.read_text(encoding="utf-8")
           for p in (ROOT / "system_files/usr/share/applications").glob("*.desktop")}
for naam_, toets in (("bugos-files.desktop", "Meta+E"), ("bugos-settings.desktop", "Meta+I"),
                     ("bugos-knip.desktop", "Meta+Shift+S"), ("bugos-tekens.desktop", "Meta+."),
                     ("bugos-terminal.desktop", "Ctrl+Alt+T"), ("bugos-task-manager.desktop", "Ctrl+Shift+Esc")):
    klopt(toets in _bureau.get(naam_, ""), f"sneltoets klopt: {toets} staat echt in {naam_}")


# ------------------------------------------------------------------ 2. opstart-apps
PROGRAMS = TMP / "bin"            # the programs of the apps below (B280: an app without its program is not in the list)
PROGRAMS.mkdir()
for program in ("steam", "dropbox", "mijn", "firefox", "mail", "chat", "tray", "baloo", "polkit", "gnome", "flatpak",
                "bugos-webapp", "bugos-windows-vm"):
    (PROGRAMS / program).write_text("#!/bin/sh\nexit 0\n")
    (PROGRAMS / program).chmod(0o755)
os.environ["PATH"] = f"{PROGRAMS}:{os.environ['PATH']}"


def desktop(pad: Path, naam: str, extra: str = "") -> None:
    pad.write_text(f"[Desktop Entry]\nType=Application\nName={naam}\nName[nl]={naam} NL\nExec={naam.lower()}\n"
                   f"Icon={naam.lower()}\n{extra}", encoding="utf-8")


desktop(APPS / "applications/steam.desktop", "Steam")
desktop(APPS / "applications/dropbox.desktop", "Dropbox")
desktop(APPS / "applications/org.kde.baloo.desktop", "Baloo", "NoDisplay=true\n")
desktop(APPS / "applications/firefox.desktop", "Firefox")
desktop(SYSTEEM / "autostart/dropbox.desktop", "Dropbox")                 # een app: telt mee
desktop(SYSTEEM / "autostart/org.kde.baloo.desktop", "Baloo")             # een hulpje van KDE: niet
desktop(SYSTEEM / "autostart/polkit-agent.desktop", "Polkit")             # geen app in het startmenu: niet
desktop(SYSTEEM / "autostart/gnome-only.desktop", "Gnome", "OnlyShowIn=GNOME;\n")
desktop(THUIS / ".config/autostart/steam.desktop", "Steam")               # Steam zette zichzelf erbij
desktop(THUIS / ".config/autostart/mijnscript.desktop", "Mijn script")    # zelf gemaakt
apps = bm.opstart_apps("nl")
klopt([a.naam for a in apps] == ["Dropbox NL", "Mijn script NL", "Steam NL"] and all(a.aan for a in apps),
      f"opstart-apps: alleen echte apps, geen hulpjes van het systeem ({[a.naam for a in apps]})")
klopt(bm.zet_opstart("dropbox.desktop", False)
      and (THUIS / ".config/autostart/dropbox.desktop").read_text() == "[Desktop Entry]\nHidden=true\n"
      and (SYSTEEM / "autostart/dropbox.desktop").exists(),
      "uitzetten van een systeemapp: een briefje met Hidden=true in je eigen map, het systeembestand blijft")
klopt(not next(a for a in bm.opstart_apps("nl") if a.id == "dropbox.desktop").aan
      and next(a for a in bm.opstart_apps("nl") if a.id == "dropbox.desktop").naam == "Dropbox NL",
      "en dan staat hij uit, met zijn gewone naam")
klopt(bm.zet_opstart("dropbox.desktop", True) and not (THUIS / ".config/autostart/dropbox.desktop").exists(),
      "weer aan: het briefje is weg")
bm.zet_opstart("steam.desktop", False)
steam = (THUIS / ".config/autostart/steam.desktop").read_text()
klopt("Hidden=true" in steam and "Exec=steam" in steam and steam.index("Hidden") > steam.index("[Desktop Entry]"),
      "uitzetten van je eigen app: Hidden=true erin, de rest blijft")
bm.zet_opstart("steam.desktop", True)
steam = (THUIS / ".config/autostart/steam.desktop").read_text()
klopt("Hidden" not in steam and "Exec=steam" in steam, "en weer aan: Hidden eruit, het bestand blijft")
klopt(not bm.zet_opstart("../kwaad.desktop", False) and not bm.zet_opstart("bestaatniet.desktop", False),
      "een rare of onbekende naam: niets")
klopt(bm.voeg_opstart_toe("firefox.desktop") and "Exec=firefox" in (THUIS / ".config/autostart/firefox.desktop")
      .read_text() and any(a.id == "firefox.desktop" and a.aan for a in bm.opstart_apps("nl")),
      "App toevoegen: een kopie in je eigen opstartmap")
klopt(not bm.voeg_opstart_toe("bestaatniet.desktop") and not bm.voeg_opstart_toe("../x.desktop"),
      "toevoegen van iets wat er niet is: niets")
# B278: the switch only touches the entry in the startup folder.
startup = THUIS / ".config/autostart"
own_apps = THUIS / ".local/share/applications"
own_apps.mkdir(parents=True, exist_ok=True)
desktop(own_apps / "mail.desktop", "Mail")
(startup / "mail.desktop").symlink_to(own_apps / "mail.desktop")
before = (own_apps / "mail.desktop").read_text()
off = bm.zet_opstart("mail.desktop", False) and not next(a for a in bm.opstart_apps("nl") if a.id == "mail.desktop").aan
klopt(off and (own_apps / "mail.desktop").read_text() == before and ("mail.desktop", "Mail NL") in bm.startmenu_apps("nl"),
      "B278 startup entry that is a link to the app's own launcher: off, and the app stays in Start")
klopt(bm.zet_opstart("mail.desktop", True) and next(a for a in bm.opstart_apps("nl") if a.id == "mail.desktop").aan
      and "Exec=mail" in (startup / "mail.desktop").read_text() and (own_apps / "mail.desktop").read_text() == before,
      "B278 and on again")
own_writer, bm.Path.write_text = bm.Path.write_text, lambda self, text, **k: (self.touch(), open(self, "w").close(), None)[2] \
    or (_ for _ in ()).throw(OSError(28, "No space left on device"))
try:
    full = [bm.zet_opstart("mail.desktop", False), bm.voeg_opstart_toe("firefox.desktop")]
finally:
    bm.Path.write_text = own_writer
klopt(full == [False, False] and "Exec=mail" in (startup / "mail.desktop").read_text()
      and "Exec=firefox" in (startup / "firefox.desktop").read_text() and not list(startup.glob(".*")),
      f"B278 full disk: it says so, and every startup entry keeps its command ({full}, "
      f"{(startup / 'mail.desktop').stat().st_size} bytes)")
(startup / "mail.desktop").write_text("[Desktop Entry]\nType=Application\nName=Mail\nExec=mail\nHidden = true\n")
klopt(not next(a for a in bm.opstart_apps("nl") if a.id == "mail.desktop").aan and bm.zet_opstart("mail.desktop", True)
      and next(a for a in bm.opstart_apps("nl") if a.id == "mail.desktop").aan,
      "B278 'Hidden = true' with spaces: on means on")
(startup / "mail.desktop").unlink()
(own_apps / "mail.desktop").unlink()
# B279: on and off are what the session does. It starts these apps with systemd's own generator, and that only looks at
# Hidden. Task Manager reads the same entries.
def startup_state(app_id: str) -> tuple[bool, bool]:
    import bugos_desktop
    return (next(a.aan for a in bm.opstart_apps("nl") if a.id == app_id),
            next(a.aan for a in bugos_desktop.opstart_lijst() if a.bestand == app_id))


desktop(startup / "chat.desktop", "Chat", "X-GNOME-Autostart-enabled=false\n")   # switched off in GNOME, starts here
klopt(startup_state("chat.desktop") == (True, True),
      f"B279 an app that GNOME switched off starts here: on, like in Task Manager {startup_state('chat.desktop')}")
klopt(bm.zet_opstart("chat.desktop", False) and startup_state("chat.desktop") == (False, False)
      and "Hidden=true" in (startup / "chat.desktop").read_text(), "B279 and it can be switched off")
(startup / "chat.desktop").unlink()
desktop(APPS / "applications/tray.desktop", "Tray")
desktop(SYSTEEM / "autostart/tray.desktop", "Tray", "Hidden=true\n")              # off for the whole computer
off = startup_state("tray.desktop")
klopt(off == (False, False) and bm.zet_opstart("tray.desktop", True) and startup_state("tray.desktop") == (True, True),
      f"B279 an app that is off for the whole computer: on is on {off} {startup_state('tray.desktop')}")
klopt(bm.zet_opstart("tray.desktop", False) and startup_state("tray.desktop") == (False, False), "B279 and off again")
(startup / "tray.desktop").unlink(missing_ok=True)
(SYSTEEM / "autostart/tray.desktop").unlink()
(APPS / "applications/tray.desktop").unlink()
# B280: an app that is gone. The page and Task Manager leave out what the session cannot start, and removing an app takes
# its startup entry with it.
def startup_names() -> tuple[set[str], set[str]]:
    import bugos_desktop
    return {a.id for a in bm.opstart_apps("nl")}, {a.bestand for a in bugos_desktop.opstart_lijst()}


def entry(name: str, run: str, extra: str = "") -> None:
    (startup / f"{name}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={run}\n{extra}")


import shutil  # noqa: E402
exports = THUIS / ".local/share/flatpak/exports/share/applications"
exports.mkdir(parents=True)
run = f"{PROGRAMS}/flatpak run --branch=stable --arch=x86_64 --command=discord com.discordapp.Discord @@u %U @@"
desktop(exports / "com.discordapp.Discord.desktop", "Discord")
entry("com.discordapp.Discord", run, "X-Flatpak=com.discordapp.Discord\n")
(THUIS / ".local/share/flatpak/app/org.example.Tool").mkdir(parents=True)      # an app without a starter in Start
entry("tool", "flatpak run org.example.Tool//stable --tray")
entry("moved", "/gone/Chat.AppImage")
entry("tried", "chat", "TryExec=chat-of-long-ago\n")
entry("empty", "")
entry("env", "env LANG=C chat --tray")
here = {"com.discordapp.Discord.desktop", "tool.desktop", "env.desktop"}
gone = {"moved.desktop", "tried.desktop", "empty.desktop"}
klopt(all(here <= names and not gone & names for names in startup_names()),
      f"B280 startup apps: only what is on the computer {[sorted(n & (here | gone)) for n in startup_names()]}")
(exports / "com.discordapp.Discord.desktop").unlink()                            # flatpak uninstall, in a terminal
shutil.rmtree(THUIS / ".local/share/flatpak/app/org.example.Tool")
klopt(all(not {"com.discordapp.Discord.desktop", "tool.desktop"} & names for names in startup_names()),
      "B280 a Flatpak app that was removed is no startup app any more, in Settings and in Task Manager")
for left in ("tool", "moved", "tried", "empty", "env"):
    (startup / f"{left}.desktop").unlink()

# B739: a launcher in Start that is a shortcut to a network drive that is off. Startup apps stayed empty, and Settings did not end.
import bugos_config_meldingen as bn  # noqa: E402
import bugos_crash  # noqa: E402
import bugos_files_silent as silent  # noqa: E402
import bugos_open_with  # noqa: E402
import bugos_settings_firewall  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

nas, own = TMP / "nas", THUIS / ".local/share/applications"
nas.mkdir()
own.mkdir(parents=True, exist_ok=True)
desktop(nas / "org.example.Far.desktop", "Far", "MimeType=text/plain;\n")
(nas / "org.example.Far.desktop").write_text((nas / "org.example.Far.desktop").read_text().replace("Exec=far", "Exec=far %f"))
(own / "org.example.Far.desktop").symlink_to(nas / "org.example.Far.desktop")


def far_app() -> dict[str, bool]:
    """In which of the lists it is, and that the others are there as well."""
    exe = bugos_crash.Crash(exe="/usr/bin/far", comm="far")
    return {"startup": "steam.desktop" in {x.id for x in bm.opstart_apps("nl")} and "org.example.Far.desktop" in bm._zichtbare_apps(),
            "add": "Far NL" in dict((n, i) for i, n in bm.startmenu_apps("nl")) and "Steam NL" in dict((n, i) for i, n in bm.startmenu_apps("nl")),
            "open with": "org.example.Far.desktop" in dict(bn.alle_apps("nl")), "name": bn.app_naam("org.example.Far.desktop") == "Far NL",
            "icon": bugos_open_with.desktop_icon("org.example.Far.desktop") == "far", "stopped": bugos_crash.find_app_by_exe(exe) is not None,
            "firewall": bool(bugos_settings_firewall._desktop("org.example.Far")), "added": bm.voeg_opstart_toe("org.example.Far.desktop")}


drive = SilentDrive(nas, TMP / "proc739")
drive.start()
drive.mount()
drive.on.clear()
while_off = far_app()
klopt(not any(while_off.values()) and not drive.questions and "steam.desktop" in {x.id for x in bm.opstart_apps("nl")},
      f"B739 a launcher on a drive that does not answer: the lists come without it ({while_off}, asked {drive.questions})")
drive.on.set()
while silent.silent_for(nas):
    time.sleep(0.02)
klopt(all(far_app().values()), f"B739 and with it when the drive is back ({far_app()})")
drive.stop()
(own / "org.example.Far.desktop").unlink()
(startup / "org.example.Far.desktop").unlink(missing_ok=True)

import bugos_alle_apps  # noqa: E402
import bugos_appimage  # noqa: E402
import bugos_apps  # noqa: E402
import bugos_download_apps  # noqa: E402
import bugos_store_direct  # noqa: E402
import bugos_webapps  # noqa: E402
import bugos_windows  # noqa: E402
import bugos_windows_vm  # noqa: E402
(PROGRAMS / "flatpak").write_text("#!/bin/sh\n[ \"$1\" = uninstall ] && exit 1\nexit 0\n")
bugos_apps.verwijder_nu(bugos_apps.verwijder_opdracht("com.discordapp.Discord", False))
klopt((startup / "com.discordapp.Discord.desktop").exists(), "B280 removing failed: the startup entry stays")
(PROGRAMS / "flatpak").write_text("#!/bin/sh\nexit 0\n")
bugos_apps.verwijder_nu(bugos_apps.verwijder_opdracht("com.discordapp.Discord", False))
klopt(not (startup / "com.discordapp.Discord.desktop").exists(), "B280 an app from the Store removed: also out of startup")
office = bugos_windows.OFFICE[0].sleutel
word = bugos_windows.OFFICE[1].sleutel
website = json.loads((ROOT / "system_files/usr/share/bugos/webapps.json").read_text())["apps"][0]["sleutel"]
for what, starter, extra, remove in (
        ("an AppImage", own_apps / "bugos-appimage-chat.desktop", f"X-BugOS-AppImage={TMP}/chat.AppImage\n",
         lambda: bugos_appimage.verwijder("chat")),
        ("a downloaded program", own_apps / f"{bugos_download_apps.PREFIX}chat.desktop",
         f"{bugos_download_apps.KEY}={bugos_download_apps.apps_dir()}/chat\n", lambda: bugos_download_apps.remove("chat")),
        ("an app from its maker", bugos_store_direct.desktop_path("org.example.Chat"), "X-BugOS-Direct=org.example.Chat\n",
         lambda: bugos_store_direct.uninstall("org.example.Chat")),
        ("a website", bugos_webapps.starter(website), "", lambda: bugos_webapps.uit(website)),
        ("a Microsoft 365 app", bugos_windows._starter(office), "", lambda: bugos_windows.office_app_uit(office)),
        ("all of Microsoft 365", bugos_windows._starter(word), "", bugos_windows.office_uit),
        ("an older Microsoft 365 app", own_apps / f"{bugos_alle_apps.M365_VOORVOEGSEL}old.desktop", "",
         lambda: bugos_alle_apps.verwijder({"verwijderbaar": True, "soort": "m365",
                                            "sleutel": f"{bugos_alle_apps.M365_VOORVOEGSEL}old"})),
        ("an app in Windows", bugos_windows_vm.launcher_path("chat"), "",
         lambda: bugos_windows_vm.remove_app("chat", update_menu=False))):
    desktop(starter, "Chat", extra)
    added = bm.voeg_opstart_toe(starter.name) and (startup / starter.name).exists()
    remove()
    klopt(added and not starter.exists() and not (startup / starter.name).exists(),
          f"B280 {what} removed: also out of startup ({added}, {starter.exists()}, {(startup / starter.name).exists()})")
sm = bm.startmenu_apps("nl")
klopt(("firefox.desktop", "Firefox NL") in sm and not any(i == "org.kde.baloo.desktop" for i, _ in sm),
      "de keuzelijst: apps uit het startmenu (Nederlandse naam), geen verborgen hulpjes")

# ------------------------------------------------------------------ 3. privacy
klopt(bm.onthoud_recent() and bm.klembord_bewaren(),
      "privacy: standaard onthoudt BugOS recente bestanden en het klembord")
OPDRACHTEN.clear()
_recent_apps = THUIS / ".config/bugos/start-recent-apps"
_recent_apps.parent.mkdir(parents=True, exist_ok=True)
_recent_apps.write_text('["/usr/share/applications/firefox.desktop"]')
OWN = THUIS / ".config/bugos"


def own_lists() -> None:
    """What BugOS's own apps remember: the Text editor in its settings, the PDF reader and Videos where you were."""
    (OWN / "teksteditor.json").write_text(json.dumps({"zoom": 120, "recent": [f"{THUIS}/Letter to the doctor.txt"]}))
    (OWN / "pdf-plekken.json").write_text(json.dumps({f"{THUIS}/Invoice.pdf": {"pagina": 2, "zoom": "breedte", "tijd": 5}}))
    (OWN / "videos-plekken.json").write_text(json.dumps({f"{THUIS}/Talk.mkv": {"pos": 40000, "duur": 120000, "tijd": 5}}))


def own_names() -> list[str]:
    return [f.name for f in OWN.glob("*.json") if str(THUIS) in f.read_text()]


own_lists()
bm.zet_onthoud_recent(False)
klopt(own_names() == [] and json.loads((OWN / "teksteditor.json").read_text()) == {"zoom": 120, "recent": []},
      f"B299 recent off: the lists of the Text editor, the PDF reader and Videos are empty too ({own_names()}); the other "
      "settings of the Text editor stay")
klopt(_recent_apps.read_text() == "[]" and (THUIS / ".config/bugos/remember-recent").read_text() == "false\n",
      "recent off: Recently used in Start is emptied at once, and bugos-shell is told the switch changed "
      "(~/.config/bugos/remember-recent)")
klopt(KDE[("kdeglobals", "RecentDocuments", "UseRecent")] == "false" and not bm.onthoud_recent()
      and KDE[("kactivitymanagerd-pluginsrc", "Plugin-org.kde.ActivityManager.Resources.Scoring",
               "what-to-remember")] == "2", "recent uit: voor KDE-apps en KDE's activiteiten")
xbel = THUIS / ".local/share/recently-used.xbel"
xbel.write_text("<xbel/>")
flat = THUIS / ".var/app/org.libreoffice.LibreOffice/data/recently-used.xbel"
flat.parent.mkdir(parents=True)
flat.write_text("<xbel/>")
(THUIS / ".local/share/RecentDocuments").mkdir()
(THUIS / ".local/share/RecentDocuments/brief.desktop").write_text("x")
_recent_apps.write_text('["/usr/share/applications/firefox.desktop"]')
own_lists()
klopt(bm.wis_geschiedenis() and not xbel.exists() and not flat.exists()
      and not list((THUIS / ".local/share/RecentDocuments").iterdir()),
      "wissen: de lijsten weg, ook die van apps uit de Winkel")
klopt(_recent_apps.read_text() == "[]", "clearing also empties Recently used in Start (start-recent-apps)")
klopt(own_names() == [], f"B299 clearing also empties the lists of the Text editor, the PDF reader and Videos ({own_names()})")
klopt(any("DeleteRecentStats" in " ".join(c) for c in OPDRACHTEN), "en KDE vergeet zijn eigen lijst")
kde_list = THUIS / ".local/share/kactivitymanagerd/resources/database"
bi.draai = lambda *cmd, **kw: (1, "ServiceUnknown") if "org.kde.ActivityManager" in cmd else nep_draai(*cmd, **kw)
_none = bm.wis_geschiedenis()
kde_list.parent.mkdir(parents=True)
kde_list.write_text("x")
klopt((_none, bm.wis_geschiedenis()) == (True, False),
      "B299 clearing: KDE's service does not answer: not cleared when it has a list, no matter when it has none")
bi.draai = nep_draai
# Het startmenu volgt de keuze.
_ld = importlib.machinery.SourceFileLoader("start_data", str(ROOT / "system_files/usr/bin/bugos-start-data"))
_sp = importlib.util.spec_from_loader("start_data", _ld)
sd = importlib.util.module_from_spec(_sp)
_ld.exec_module(sd)
(THUIS / "brief.txt").write_text("hoi")
xbel.write_text(f'<xbel><bookmark href="file://{THUIS}/brief.txt" modified="2026-01-01T00:00:00Z"/></xbel>')
(THUIS / ".config/kdeglobals").write_text("[General]\nx=1\n\n[RecentDocuments]\nUseRecent=false\n")
klopt(sd.recente_bestanden() == [], "startmenu: recent uit, dan geen recente bestanden")
(THUIS / ".config/kdeglobals").write_text("[RecentDocuments]\nUseRecent=true\n")
klopt([r["naam"] for r in sd.recente_bestanden()] == ["brief.txt"], "recent aan: wel")
# The same switch for the apps you used last (Start, "Recently used" in bugos-shell): the start menu data says it.
_sd_bron = (ROOT / "system_files/usr/bin/bugos-start-data").read_text(encoding="utf-8")
(THUIS / ".config/kdeglobals").write_text("[RecentDocuments]\nUseRecent=false\n")
_uit = sd.recent_onthouden()
(THUIS / ".config/kdeglobals").write_text("[RecentDocuments]\nUseRecent=true\n")
klopt('"onthoud_recent": recent_onthouden()' in _sd_bron and _uit is False and sd.recent_onthouden() is True,
      "start menu data: onthoud_recent tells bugos-shell whether to keep the apps you used last (Recently used)")
bm.zet_klembord_bewaren(False)
klopt(KDE[("klipperrc", "General", "KeepClipboardContents")] == "false" and not bm.klembord_bewaren(),
      "klembord niet bewaren: klipperrc")
OPDRACHTEN.clear()
bm.wis_klembord()
klopt(any("clearClipboardHistory" in " ".join(c) for c in OPDRACHTEN), "klembord wissen via Klipper")
# Klipper only runs in plasmashell: the BugOS shell has no clipboard history, so no Win + V and no Clipboard card.
klopt(bm.klembordgeschiedenis_hier() and any(s[2] == "Win + V" for s in bm.sneltoetsen()),
      "clipboard history: there on the Plasma desktop, Win + V listed")
os.environ["BUGOS_SCHIL"] = "1"
_privacy_log = THUIS / "privacy-clipboard.log"
os.environ["BUGOS_PRIVACY_LOG"] = str(_privacy_log)
klopt(not bm.klembordgeschiedenis_hier() and not any(s[2] == "Win + V" for s in bm.sneltoetsen())
      and len(bm.sneltoetsen()) == len(bm.SNELTOETSEN) - 1
      and "clipboard history hidden" in _privacy_log.read_text(encoding="utf-8"),
      "clipboard history: not in the BugOS shell (no Win + V in the list), and the journal says why")
del os.environ["BUGOS_SCHIL"], os.environ["BUGOS_PRIVACY_LOG"]
import shutil  # noqa: E402
_which = shutil.which
shutil.which = lambda p: None if p == "firewall-cmd" else _which(p)
klopt(bm.firewall() is None, "geen firewalld: dan ook geen schakelaar")
shutil.which = lambda p: "/usr/bin/" + p
KDE[("fw", "", "")] = "aan"
klopt(bm.firewall() is True and ("firewall-cmd", "--state") not in OPDRACHTEN,
      "B305: the firewall is on, asked without the question for which a standard account needs an administrator")
OPDRACHTEN.clear()
klopt(bm.zet_firewall(False) and OPDRACHTEN[0][:4] == ("pkexec", "systemctl", "disable", "--now")
      and bm.firewall() is False, "firewall uit: als beheerder via pkexec, en daarna echt uit")
klopt(bm.zet_firewall(True) and bm.firewall() is True, "en weer aan")
shutil.which = _which

# ------------------------------------------------------------------ 3b. privacy and security (2026-12)
PRIVACY_LOG = TMP / "privacy.log"
os.environ["BUGOS_PRIVACY_LOG"] = str(PRIVACY_LOG)
# NetworkManager over D-Bus: a fake busctl in nep_draai's place, with the properties in a dict.
NM_PROPS = {"ConnectivityCheckAvailable": "true", "ConnectivityCheckEnabled": "true"}


def nm_draai(*cmd, **_kw):
    OPDRACHTEN.append(cmd)
    if cmd[:2] == ("busctl", "get-property") and cmd[2:5] == bm._NM:
        waarde = NM_PROPS.get(cmd[5])
        return (0, f"b {waarde}\n") if waarde else (1, "")
    if cmd[:2] == ("busctl", "set-property") and cmd[2:5] == bm._NM and cmd[5:7] == ("ConnectivityCheckEnabled", "b"):
        if NM_PROPS.get("weigeren") != "ja":
            NM_PROPS["ConnectivityCheckEnabled"] = cmd[7]
        return 0, ""
    if cmd[:1] == ("lsblk",):
        return 0, LSBLK
    return nep_draai(*cmd)


bi.draai = nm_draai
shutil.which = lambda p: "/usr/bin/" + p
klopt(bm.connectivity_check() is True, "connectivity checks: on, read from NetworkManager's D-Bus property")
OPDRACHTEN.clear()
klopt(bm.set_connectivity_check(False) and NM_PROPS["ConnectivityCheckEnabled"] == "false"
      and ("busctl", "set-property", *bm._NM, "ConnectivityCheckEnabled", "b", "false") in OPDRACHTEN
      and bm.connectivity_check() is False,
      "connectivity checks off: busctl set-property ConnectivityCheckEnabled b false (polkit network-control)")
klopt("connectivity check off: busctl exit 0, now False" in PRIVACY_LOG.read_text(),
      "connectivity checks: the change goes to the journal (bugos-privacy)")
NM_PROPS["weigeren"] = "ja"
klopt(not bm.set_connectivity_check(True), "connectivity checks: refused (not allowed) -> False, not a silent success")
NM_PROPS.pop("weigeren")
NM_PROPS["ConnectivityCheckAvailable"] = "false"
klopt(bm.connectivity_check() is None, "no connectivity check configured: None (the row hides)")
NM_PROPS["ConnectivityCheckAvailable"] = "true"
shutil.which = lambda p: None if p == "busctl" else _which(p)
klopt(bm.connectivity_check() is None, "no busctl: None")
shutil.which = _which

# Online with the check off: NetworkManager says 'unknown'; a default route means 'try anyway'.
NET = TMP / "proc-net"
NET.mkdir()
_route_kop = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
(NET / "route").write_text(_route_kop + "wlp4s0\t0002A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0\n")
(NET / "ipv6_route").write_text("00000000000000000000000000000000 00 00000000000000000000000000000000 00 "
                                "00000000000000000000000000000000 ffffffff 00000001 00000000 00200200       lo\n")
os.environ["BUGOS_PROC_NET"] = str(NET)
klopt(not bm.has_default_route() and bm.online_from("unknown") is False,
      "online: 'unknown' without a default route (only the loopback's reject route) -> offline")
(NET / "route").write_text(_route_kop + "wlp4s0\t00000000\t0102A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0\n")
klopt(bm.has_default_route() and bm.online_from("unknown") is None and bm.online_from("unknown\n") is None,
      "online: 'unknown' with a default route -> try anyway (None), so the check off never stops update checks")
(NET / "route").write_text(_route_kop)
(NET / "ipv6_route").write_text("00000000000000000000000000000000 00 00000000000000000000000000000000 00 "
                                "fe800000000000000000000000000001 00000400 00000001 00000000 00000003 wlp4s0\n")
klopt(bm.has_default_route(), "online: an IPv6 default route counts too")
klopt(bm.online_from("full") is True and bm.online_from("none") is False and bm.online_from("portal") is False
      and bm.online_from("limited") is False, "online: full yes; none, portal and limited no")
os.environ.pop("BUGOS_PROC_NET")

# Secure Boot: bugos_anticheat's EFI reader (one parser), in a fake /sys.
FSYS = TMP / "sys"
os.environ["BUGOS_SYS"] = str(FSYS)
klopt(bm.secure_boot() == "unsupported", "secure boot: no /sys/firmware/efi (legacy BIOS) -> Not supported")
_efivars = FSYS / "firmware/efi/efivars"
_efivars.mkdir(parents=True)
_sb = _efivars / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
_sb.write_bytes(b"\x06\x00\x00\x00\x01")
klopt(bm.secure_boot() == "on", "secure boot: the EFI variable says 1 -> On")
_sb.write_bytes(b"\x06\x00\x00\x00\x00")
klopt(bm.secure_boot() == "off", "secure boot: the EFI variable says 0 -> Off")
_src = (ROOT / "system_files/usr/lib/bugos/python/bugos_config_meer.py").read_text(encoding="utf-8")
klopt("ac.check_secure_boot(" in _src and "SecureBoot-" not in _src,
      "secure boot: reuses bugos_anticheat.check_secure_boot (no second EFI parser)")
klopt("secure boot: bad off" in PRIVACY_LOG.read_text(), "secure boot: the raw state goes to the journal")
os.environ.pop("BUGOS_SYS")

# Device encryption: lsblk -J -s (each mounted device with the devices under it).
LSBLK = ('{"blockdevices": [{"name": "luks-0c1e", "type": "crypt", "fstype": "btrfs", '
         '"mountpoints": ["/var/home", "/var", "/sysroot"], "children": [{"name": "nvme0n1p3", "type": "part", '
         '"fstype": "crypto_LUKS", "mountpoints": [null], "children": [{"name": "nvme0n1", "type": "disk", '
         '"fstype": null, "mountpoints": [null]}]}]}, {"name": "nvme0n1p2", "type": "part", "fstype": "ext4", '
         '"mountpoints": ["/boot"], "children": [{"name": "nvme0n1", "type": "disk"}]}]}')
klopt(bm.device_encryption() == "on" and ("lsblk", "-J", "-s", "-o", "NAME,TYPE,FSTYPE,MOUNTPOINTS") in OPDRACHTEN,
      "device encryption: /sysroot on a LUKS device -> On")
_plain = ('{"blockdevices": [{"name": "sda3", "type": "part", "fstype": "btrfs", "mountpoints": ["/sysroot", "/var"],'
          ' "children": [{"name": "sda", "type": "disk", "fstype": null, "mountpoints": [null]}]}]}')
klopt(bm.read_encryption(_plain) == "off", "device encryption: /sysroot on a plain partition -> Off")
_raid = ('{"blockdevices": [{"name": "sda1", "type": "part", "mountpoints": ["/"], "children": '
         '[{"name": "md0", "type": "raid1", "children": [{"name": "sdb2", "fstype": "crypto_LUKS"}]}]}]}')
klopt(bm.read_encryption(_raid) == "on", "device encryption: LUKS under RAID under / (not BugOS's /sysroot) -> On")
klopt(bm.read_encryption('{"blockdevices": []}') == "unknown" and bm.read_encryption("not json") == "unknown",
      "device encryption: root not found or no answer -> unknown (the row hides)")

# Signed updates: rpm-ostree's image reference.
klopt(bm.updates_signed("ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest") == "signed"
      and bm.updates_signed("ostree-unverified-registry:ghcr.io/253ugursahin/bugos:latest") == "unverified"
      and bm.updates_signed("") == "unknown", "updates: signed / not verified / not installed from an image")

# The list of connections (Privacy details).
os.environ["BUGOS_PRIVACY_CONNECTIONS"] = str(ROOT / "system_files/usr/share/bugos/privacy/connections.json")
_cs = bm.connections()
klopt(_cs and _cs[0].id == "updates" and _cs[0].hosts == ["ghcr.io"] and _cs[0].to == "ghcr.io"
      and _cs[0].page == "updates" and any(c.id == "firefox" and c.group == "apps" for c in _cs),
      "connections.json: read in its order, with hosts, receiver, page and group")
klopt(bm.connections(TMP / "bestaat-niet.json") == [], "connections.json missing: an empty list, no crash")
bi.draai = nep_draai

# ------------------------------------------------------------------ 4. de pagina's (voorbeeldstand)
bi.VOORBEELD = True
os.environ["BUGOS_INSTELLINGEN_VOORBEELD"] = "1"
lader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402

import bugos_settings_meer as sm_  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
venster = mod.Instellingen("toetsenbord")
venster.show()


def wacht() -> None:
    for _ in range(4):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


wacht()
klopt(venster.huidige() == "toetsenbord" and venster.huidige_groep() == "apparaten",
      "'bugos-settings toetsenbord': Devices > Keyboard, with Keyboard shortcuts right under it")
tp = venster.paginas["toetsenbord"]
tp.wachten.knoppen["lang"].click()
wacht()
klopt(bi._VB["typen"].get("wachten") == "lang", "toetsenbord: 'Lang' kiezen zet het")
tp.herhalen.click()
wacht()
klopt(bi._VB["typen"].get("herhalen") is False and not tp.wachten.isEnabled() and not tp.snelheid_rij.isEnabled()
      and tp.deps.lines["keyboard-repeat"].isVisibleTo(tp),
      "key repeat off: delay and speed disabled, with a line that says why")
klopt("Keyboard shortcuts" in [r.titel.text() for r in tp.findChildren(mod.Rij)] or "Sneltoetsen" in [r.titel.text() for r in tp.findChildren(mod.Rij)],
      "Keyboard: one row leads to all shortcuts")
venster.ga_naar("opstarten")
wacht()
op = venster.paginas["opstarten"]
klopt(venster.huidige_groep() == "systeem"
      and [r.titel.text() for r in op.lijst.findChildren(mod.Rij)] == ["Steam", "Discord", "Nextcloud"],
      "opstart-apps: Updates en systeem > Opstart-apps, met de apps")
discord = next(a for a in bi.opstart_apps() if a.naam == "Discord")
op.zet(discord, True)
wacht()
klopt(next(a for a in bi.opstart_apps() if a.naam == "Discord").aan and "Discord" in op.melding.tekst.text(),
      "een app aanzetten, en dat zegt hij")
_kies = sm_.KiesDialoog.exec
sm_.KiesDialoog.exec = lambda self: (setattr(self, "gekozen", "org.mozilla.firefox.desktop"),
                                     sm_.KiesDialoog.DialogCode.Accepted)[1]
op.toevoegen()
wacht()
klopt(any(a.id == "org.mozilla.firefox.desktop" for a in bi.opstart_apps()) and "Firefox" in op.melding.tekst.text(),
      "App toevoegen: Firefox erbij")
sm_.KiesDialoog.exec = _kies
venster.ga_naar("privacy")
wacht()
pp = venster.paginas["privacy"]
klopt(venster.huidige_groep() == "account" and pp.fw_kaart.isVisible() and pp.fw.isEnabled()
      and pp.naam() == "Privacy en beveiliging",
      "privacy: Account en privacy > Privacy en beveiliging, met de firewall")
_titels = [r.titel.text() for r in pp.findChildren(mod.Rij) if r.isVisibleTo(pp)]
klopt(_titels == ["Diagnosegegevens", "Verbindingen", "App-machtigingen", "Onthoud welke bestanden je opende",
                  "Recente bestanden wissen", "Bewaren na opnieuw opstarten", "Klembordgeschiedenis wissen",
                  "Connectiviteitscontrole", "Firewall", "Updates", "Beveiligd opstarten", "Apparaatversleuteling"],
      f"privacy and security: Diagnostics, App permissions, Activity, Clipboard, Network, Security ({_titels})")


def _chip(rij) -> str:
    return rij.findChild(sm_.Chip).text()


klopt(_chip(pp.updates_rij) == "Ondertekend door BugOS" and _chip(pp.secure_rij) == "Aan"
      and _chip(pp.versleuteld_rij) == "Uit" and pp.versleuteld_rij.uitleg.text() == "Gekozen tijdens de installatie",
      "security: states read from the system as chips (signed, Secure Boot on, encryption off)")
pp.check.click()
wacht()
klopt(bi._VB["connectivity_check"] is False and not pp.check.isChecked() and pp.check.isEnabled(),
      "connectivity checks: the switch turns NetworkManager's check off (bi.set_connectivity_check)")
_oud_set = bi.set_connectivity_check
bi.set_connectivity_check = lambda aan: False
pp.check.click()
wacht()
bi.set_connectivity_check = _oud_set
klopt(not pp.check.isChecked() and "kon niet" in pp.melding.tekst.text(),
      "connectivity checks: refused -> the switch flips back, with a short 'Couldn't change' message")
bi._VB.update(connectivity_check=None, secure_boot="unsupported", device_encryption="unknown", updates_signed="unknown")
pp.ververs()
wacht()
klopt(pp.net_kaart.isHidden() and pp.net_kop.isHidden() and pp.secure_rij.isHidden()
      and pp.versleuteld_rij.isHidden() and pp.updates_rij.isHidden(),
      "no connectivity check, legacy BIOS, unknown disk, not an image: card and rows hidden (no 'Not supported' "
      "line for Secure Boot)")
bi._VB.update(connectivity_check=True, secure_boot="on", device_encryption="off", updates_signed="signed")
pp.verbindingen_rij.geklikt.emit()
wacht()
pd = venster.paginas["privacydetails"]
_namen = {c: r.titel.text() for c, r in pd.rijen.items()}
klopt(venster.huidige() == "privacydetails" and venster.huidige_groep() == "account"
      and _namen.get("updates") == "Systeemupdates" and "ghcr.io" in pd.rijen["updates"].uitleg.text()
      and set(_namen) >= {"fsr4", "dlss", "mods", "firefox", "direct-apps", "connectivity"},
      f"Connections opens Privacy details: one row per entry of connections.json ({sorted(_namen)})")
klopt(pd.rijen["firefox"].uitleg.text() == "Mozilla · Standaard uit · aan te zetten in Firefox"
      and pd.rijen["fsr4"].parent() is not None and pd.apps_kaart.isAncestorOf(pd.rijen["firefox"])
      and pd.bugos_kaart.isAncestorOf(pd.rijen["updates"]),
      "Privacy details: BugOS's own connections, then what apps do (Firefox diagnostic data off by default)")
pd.rijen["time"].geklikt.emit()
wacht()
klopt(venster.huidige() == "tijd", "Privacy details: a row opens the page that sets it (Time -> Time and language)")
venster.ga_naar("privacy")
wacht()
pp.recent.click()
wacht()
klopt(bi._VB["onthoud_recent"] is False and "niet meer" in pp.melding.tekst.text(), "recent uit, en dat zegt hij")
_vraag = sm_.vraag_ja
sm_.vraag_ja = lambda *a, **k: False
pp.fw.click()
wacht()
klopt(pp.fw.isChecked() and bi._VB["firewall"] is True, "firewall uitzetten en dan 'Annuleren': hij blijft aan")
sm_.vraag_ja = lambda *a, **k: True
pp.fw.click()
wacht()
klopt(not pp.fw.isChecked() and bi._VB["firewall"] is False
      and pp.fw_rij.uitleg.text() == "Uit · andere apparaten op het netwerk kunnen deze computer bereiken",
      "firewall off after 'Turn off': the row says what that means, in one line")
sm_.vraag_ja = _vraag
venster.zoekveld.setText("opstarten")
app.processEvents()
gevonden = [r.titel.text() for r in venster.paginas["start"].zoek_kaart.findChildren(mod.Rij)]
klopt("Opstart-apps" in gevonden, f"zoeken: 'opstarten' vindt Opstart-apps ({gevonden[:4]})")
venster.zoekveld.setText("numlock")
app.processEvents()
gevonden = [r.titel.text() for r in venster.paginas["start"].zoek_kaart.findChildren(mod.Rij)]
klopt("Toetsenbord" in gevonden, "zoeken: 'numlock' vindt Toetsenbord")
venster.zoekveld.setText("firewall")
app.processEvents()
gevonden = [r.titel.text() for r in venster.paginas["start"].zoek_kaart.findChildren(mod.Rij)]
klopt("Privacy en beveiliging" in gevonden, "zoeken: 'firewall' vindt Privacy en beveiliging")
for _woord in ("secure boot", "versleuteling", "telemetry", "connectivity"):
    venster.zoekveld.setText(_woord)
    app.processEvents()
    gevonden = [r.titel.text() for r in venster.paginas["start"].zoek_kaart.findChildren(mod.Rij)]
    klopt("Privacy en beveiliging" in gevonden, f"zoeken: '{_woord}' vindt Privacy en beveiliging ({gevonden[:3]})")
klopt(mod.GROEP_VAN["privacy"].uen == "Your name and password, family, privacy and security."
      and mod.GROEP_VAN["privacydetails"].sleutel == "account"
      and mod.begin_pagina(["privacydetails"]) == "privacydetails",
      "Account and privacy: its description names privacy and security; 'bugos-settings privacydetails' works")
# The names of the sub-pages fit in the sidebar (they would otherwise end in '...').
_nav = venster.nav
_fm = _nav.fontMetrics()
_ruimte = _nav.viewport().width() - 2 * 10 - _nav.iconSize().width() - 8
_te_lang = [_nav.item(r).text() for r in range(_nav.count())
            if _nav.ouder(_nav.sleutel(r)) and _fm.horizontalAdvance(_nav.item(r).text()) * 1.08 > _ruimte]
klopt(not _te_lang, f"the names of the sub-pages fit in the sidebar ({_te_lang})")
klopt(len([r for r in range(_nav.count()) if not _nav.ouder(_nav.sleutel(r))]) <= 11,
      "the sidebar has at most 11 sections, like Windows 11")
venster.close()

# ------------------------------------------------------------------ 5. Kate en de geavanceerde weg
r = subprocess.run(["grep", "-c", "kde_instelling",
                    str(ROOT / "system_files/usr/lib/bugos/python/bugos_settings_meer.py")],
                   capture_output=True, text=True)
klopt(r.stdout.strip() == "0", "no way to KDE on these pages any more: Keyboard shortcuts is a BugOS page")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
