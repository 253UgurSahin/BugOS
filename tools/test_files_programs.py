#!/usr/bin/env python3
"""Test Files' System drive > Programs (Store apps, System apps, Games, Windows programs) and the clearer System folder.

Everything happens in a temporary folder: fake Flatpak, Steam, Wine and Bottles folders, and a fake root for System.
No network, no real flatpak, nothing on disk outside the temporary folder is touched.
Use:  QT_QPA_PLATFORM=offscreen python3 tools/test_files_programs.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))

TMP = Path(tempfile.mkdtemp(prefix="bugos-files-programs-"))
HOME = TMP / "home"
os.environ["HOME"] = str(HOME)
os.environ["XDG_DATA_HOME"] = str(HOME / ".local" / "share")
os.environ["XDG_CONFIG_HOME"] = str(HOME / ".config")
os.environ["BUGOS_LSBLK"] = ""   # no real drives
os.environ["LC_ALL"] = "C.UTF-8"   # English texts
os.environ["LANGUAGE"] = ""
(HOME / ".config").mkdir(parents=True)


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def flatpak_app(base: Path, app_id: str, name: str | None, icon: bool = True) -> Path:
    """A Flatpak app the way Flatpak lays it out: <id>/current -> x86_64/stable, stable/active -> <hash>."""
    deploy = base / app_id / "x86_64" / "stable" / "0123abcd"
    (deploy / "files" / "lib").mkdir(parents=True)
    if name is not None:
        write(deploy / "export" / "share" / "applications" / f"{app_id}.desktop",
              f"[Desktop Entry]\nType=Application\nName={name}\nIcon={app_id}\n"
              f"Exec=/usr/bin/flatpak run --branch=stable --arch=x86_64 {app_id}\n")
    if icon:
        from PySide6.QtGui import QColor, QImage
        img = QImage(64, 64, QImage.Format.Format_ARGB32)
        img.fill(QColor("#2F7BF5"))
        png = deploy / "export" / "share" / "icons" / "hicolor" / "64x64" / "apps" / f"{app_id}.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(png))
    os.symlink("0123abcd", base / app_id / "x86_64" / "stable" / "active")
    os.symlink("x86_64/stable", base / app_id / "current")
    return base / app_id / "current" / "active" / "files"


# ---- fake places ---------------------------------------------------------------------------------------------
USERS = TMP / "users"
(USERS / "bugie").mkdir(parents=True)
SYS_FLATPAK = TMP / "flatpak" / "app"
SYS_FLATPAK.mkdir(parents=True)
FIREFOX = flatpak_app(SYS_FLATPAK, "org.mozilla.firefox", "Firefox")
NONAME = flatpak_app(SYS_FLATPAK, "org.example.Notities", None, icon=False)   # no .desktop: a name from its id
USER_FLATPAK = HOME / ".local" / "share" / "flatpak" / "app"
USER_FLATPAK.mkdir(parents=True)
ZOOM = flatpak_app(USER_FLATPAK, "us.zoom.Zoom", "Zoom")

APPS = TMP / "applications"
BIN = TMP / "bin"
for prog in ("calculator", "texteditor"):
    write(BIN / prog, "#!/bin/sh\n").chmod(0o755)
write(APPS / "org.kde.calc.desktop", f"[Desktop Entry]\nType=Application\nName=Calculator\nIcon=accessories-calculator\n"
      f"Exec=env QT_SCALE=1 {BIN / 'calculator'} %U\n")
write(APPS / "editor.desktop", f"[Desktop Entry]\nType=Application\nName=Text Editor\nExec={BIN / 'texteditor'}\n")
write(APPS / "nohelper.desktop", "[Desktop Entry]\nType=Application\nName=Not Installed\nExec=does-not-exist-bugos\n")
write(APPS / "hidden.desktop", f"[Desktop Entry]\nType=Application\nName=Hidden\nHidden=true\nExec={BIN / 'calculator'}\n")
write(APPS / "nodisplay.desktop", f"[Desktop Entry]\nType=Application\nName=Helper\nNoDisplay=true\n"
      f"Exec={BIN / 'calculator'}\n")
write(APPS / "gnome.desktop", f"[Desktop Entry]\nType=Application\nName=Gnome Only\nOnlyShowIn=GNOME;\n"
      f"Exec={BIN / 'calculator'}\n")
write(APPS / "tryexec.desktop", f"[Desktop Entry]\nType=Application\nName=Gone\nTryExec=gone-bugos-test\n"
      f"Exec={BIN / 'calculator'}\n")
write(APPS / "link.desktop", "[Desktop Entry]\nType=Link\nName=A Link\nURL=https://example.org\n")

STEAM = HOME / ".local" / "share" / "Steam"
for game in ("Portal 2", "Proton 9.0", "Proton - Experimental", "SteamLinuxRuntime_sniper"):
    (STEAM / "steamapps" / "common" / game).mkdir(parents=True)
EXT_LIB = TMP / "media" / "Games" / "SteamLibrary"
(EXT_LIB / "steamapps" / "common" / "Celeste").mkdir(parents=True)
write(STEAM / "steamapps" / "libraryfolders.vdf",
      '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"' + str(STEAM) + '"\n\t}\n'
      '\t"1"\n\t{\n\t\t"path"\t\t"' + str(EXT_LIB) + '"\n\t\t"label"\t\t""\n\t}\n'
      '\t"2"\n\t{\n\t\t"path"\t\t"' + str(TMP / "unplugged") + '"\n\t}\n}\n')
FLATPAK_STEAM = HOME / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam"
(FLATPAK_STEAM / "steamapps" / "common" / "Hades").mkdir(parents=True)

WINE_C = HOME / ".wine" / "drive_c"
(WINE_C / "Program Files").mkdir(parents=True)
BOTTLE_C = HOME / ".var" / "app" / "com.usebottles.bottles" / "data" / "bottles" / "bottles" / "Office" / "drive_c"
(BOTTLE_C / "Program Files").mkdir(parents=True)

FAKE_ROOT = TMP / "root"
for name in ("usr", "etc", "var", "home", "boot", "opt", "tmp", "root", "dev", "proc", "sys", "run", "mnt", "media",
             "srv", "custom"):
    (FAKE_ROOT / name).mkdir(parents=True)
(FAKE_ROOT / "usr" / "bin").mkdir()
for name in ("bin", "sbin", "lib", "lib64"):
    os.symlink("usr/bin", FAKE_ROOT / name)

# ---- Files itself ---------------------------------------------------------------------------------------------
lader = importlib.machinery.SourceFileLoader("bestanden", str(ROOT / "system_files" / "usr" / "bin" / "bugos-files"))
spec = importlib.util.spec_from_loader("bestanden", lader)
b = importlib.util.module_from_spec(spec)
sys.modules["bestanden"] = b
lader.exec_module(b)
import bugos_files_drive as drv  # noqa: E402
import bugos_files_navigeren as nav  # noqa: E402
import bugos_files_programs as prg  # noqa: E402
import bugos_files_tegels as tegels  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

drv.USERS_DIR, drv.PROGRAMS_DIR = USERS, SYS_FLATPAK
prg.SYSTEM_APPS_DIR = APPS
journal: list[str] = []
drv._journal_once = lambda line: journal.append(line)

failures = 0
passes = 0


def check(condition: bool, what: str) -> None:
    global failures, passes
    print(("OK    " if condition else "FAIL  ") + what)
    if condition:
        passes += 1
    else:
        failures += 1


# ================================================================ the lists (no window) ===
names = [f.name for f in prg.programs_folders()]
check(names == ["Games", "Store apps", "System apps", "Windows programs"] and not journal,
      f"Programs: Games, Store apps, System apps and Windows programs, by name ({names}, {journal})")

store = prg.store_apps(fresh=True)
check([a.name for a in store] == ["Firefox", "Notities", "Zoom"],
      f"Store apps: real names from each app's .desktop file, the system's and your own ({[a.name for a in store]})")
fx = next(a for a in store if a.name == "Firefox")
check(fx.path == FIREFOX and fx.flatpak == "org.mozilla.firefox" and fx.is_app and fx.desktop is not None
      and fx.desktop.name == "org.mozilla.firefox.desktop",
      f"Store apps: Firefox opens its real files folder and starts from its .desktop file ({fx.path}, {fx.desktop})")
check(next(a for a in store if a.name == "Notities").path == NONAME,
      "Store apps: an app without a .desktop file gets a name from its id (org.example.Notities: Notities)")

sysapps = prg.system_apps(fresh=True)
check([a.name for a in sysapps] == ["Calculator", "Not Installed", "Text Editor"],
      f"System apps: no hidden, NoDisplay, other-desktop, missing-TryExec or link entries ({[a.name for a in sysapps]})")
calc = next(a for a in sysapps if a.name == "Calculator")
missing = next(a for a in sysapps if a.name == "Not Installed")
check(calc.path == BIN and calc.select == BIN / "calculator" and missing.path == APPS
      and missing.select == APPS / "nohelper.desktop",
      f"System apps: the folder of the program (env and its variables skipped), else the .desktop file "
      f"({calc.path}, {calc.select}, {missing.path})")

games = prg.games()
check([g.name for g in games] == ["Celeste", "Hades", "Portal 2"],
      f"Games: every Steam library (vdf, Steam from the Store), Proton and the runtime left out ({[g.name for g in games]})")
check(not any("unplugged" in str(lib) for lib in prg.steam_libraries() if lib.exists())
      and next(g for g in games if g.name == "Celeste").path == EXT_LIB / "steamapps" / "common" / "Celeste",
      "Games: a library on another drive is found from libraryfolders.vdf; one that is not there shows nothing")

win = prg.windows_programs()
check([(w.name, w.path) for w in win] == [("Office", BOTTLE_C), ("Wine", WINE_C)],
      f"Windows programs: the C: drive of ~/.wine and of each bottle; BugOS's own is not there yet ({win})")

# Once per visit: building the path does not read the .desktop files again.
reads: list[Path] = []
_real_read = prg.lees_bureaublad
prg.lees_bureaublad = lambda p: (reads.append(p), _real_read(p))[1]
prg.forget()
for _ in range(5):
    nav.kruimel_delen(FIREFOX / "lib", None, drive=True)
check(not reads, f"Store apps: the path at the top uses what was read on the visit ({len(reads)} reads)")
prg.store_apps(fresh=True)
check(len(reads) >= 2, f"Store apps: a visit reads the apps again ({len(reads)} reads)")
prg.lees_bureaublad = _real_read

# A place that is not here is left out, with one line in the journal and nothing on screen.
prg.SYSTEM_APPS_DIR = TMP / "no-apps"
journal.clear()
names = [f.name for f in prg.programs_folders()]
check("System apps" not in names and any("system" in j and "not shown" in j for j in journal),
      f"Programs: no System apps folder here, so not shown, one line in the journal ({names}, {journal})")
prg.SYSTEM_APPS_DIR = APPS

# ================================================================ the path, without a window ===


def crumb_names(path: Path) -> list[str]:
    return [n for n, _p in nav.kruimel_delen(path, None, drive=True, kort=False)]


prg.forget()
check(crumb_names(FIREFOX) == ["System drive", "Programs", "Store apps", "Firefox"]
      and crumb_names(FIREFOX / "lib") == ["System drive", "Programs", "Store apps", "Firefox", "lib"],
      f"Path: Firefox's folder reads System drive / Programs / Store apps / Firefox ({crumb_names(FIREFOX / 'lib')})")
check(crumb_names(ZOOM) == ["System drive", "Programs", "Store apps", "Zoom"],
      f"Path: an app of your own (in Home) reads from Store apps too ({crumb_names(ZOOM)})")
check(crumb_names(SYS_FLATPAK / "org.mozilla.firefox" / "x86_64")
      == ["System drive", "Programs", "Store apps", "org.mozilla.firefox", "x86_64"],
      "Path: the rest of Flatpak's folder stays under Store apps")
check(crumb_names(STEAM / "steamapps" / "common" / "Portal 2") == ["System drive", "Programs", "Games", "Portal 2"]
      and crumb_names(EXT_LIB / "steamapps" / "common" / "Celeste") == ["System drive", "Programs", "Games", "Celeste"],
      f"Path: a Steam game reads System drive / Programs / Games, also in Home "
      f"({crumb_names(STEAM / 'steamapps' / 'common' / 'Portal 2')})")
check(crumb_names(BOTTLE_C / "Program Files") == ["System drive", "Programs", "Windows programs", "Office",
                                                  "Program Files"],
      f"Path: a bottle's C: drive reads System drive / Programs / Windows programs / Office "
      f"({crumb_names(BOTTLE_C / 'Program Files')})")
# ~/.config is App data > Settings in Home (bugos_files_appdata, tools/test_files_windows.py).
check(crumb_names(HOME / ".config") == ["Home", "App data", "Settings"]
      and crumb_names(USERS / "bugie") == ["System drive", "Users", "bugie"],
      f"Path: Home and Users keep their own path ({crumb_names(HOME / '.config')})")
_steps = nav.kruimel_delen(STEAM / "steamapps" / "common" / "Portal 2", None, drive=True)
check(str(_steps[2][1]) == str(prg.GAMES) and str(_steps[1][1]) == str(prg.PROGRAMS),
      "Path: Games and Programs in the path open their level, not a folder on disk")
check(drv.drive_parent(FIREFOX) == prg.STORE_APPS and drv.drive_parent(FIREFOX / "lib") == FIREFOX
      and drv.drive_title(FIREFOX) == "Firefox",
      "Path: Up from Firefox's folder is Store apps; its window title is Firefox")
check(prg.level_parent(prg.STORE_APPS) == prg.PROGRAMS and prg.level_parent(prg.PROGRAMS) == drv.DRIVE,
      "Path: Store apps > Programs > System drive")

# ================================================================ the System folder ===
drv.SYSTEM_DIR = FAKE_ROOT
expected = {"usr": "Programs and libraries", "etc": "Settings", "var": "App and system data", "home": "Users",
            "boot": "Startup files", "opt": "Extra programs", "tmp": "Temporary files",
            "root": "Administrator's folder", "dev": "Used by the system", "proc": "Used by the system",
            "sys": "Used by the system", "run": "Used by the system", "mnt": "Other drives", "media": "Other drives",
            "srv": "Server data", "bin": "Part of usr", "sbin": "Part of usr", "lib": "Part of usr",
            "lib64": "Part of usr", "custom": ""}
got = {n: drv.system_note(str(FAKE_ROOT / n)) for n in expected}
check(got == expected, f"System: each Linux folder says in one line what it is for ({got})")
check(drv.system_note(str(FAKE_ROOT / "usr" / "bin")) == "" and drv.system_note(str(FAKE_ROOT)) == ""
      and drv.system_note("::programs") == "",
      "System: only the folders straight in System get a line, not deeper ones")
drv._writable = lambda p: os.path.basename(p) == "tmp"   # (the test runs as anyone: say which are read-only)
check(drv.system_locked(str(FAKE_ROOT / "usr")) and drv.system_locked(str(FAKE_ROOT / "bin"))
      and not drv.system_locked(str(FAKE_ROOT / "tmp")) and not drv.system_locked(str(FAKE_ROOT / "usr" / "bin")),
      "System: folders you can not change get a lock, tmp does not")

# ================================================================ the window ===
app = QApplication.instance() or b.maak_app("bugos-files", "bugos-files", ["test"])
venster = b.Bestanden(HOME)
venster.resize(1400, 800)
venster.show()


def settle(n: int = 40) -> None:
    for _ in range(n):
        app.processEvents()


def wait(seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def rows() -> list[tuple[str, str]]:
    m = venster.lijst.model()
    return [(m.index(i, 0).data(), m.index(i, 0).data(b.PAD_ROL)) for i in range(m.rowCount())]


def crumbs() -> list[str]:
    return [w.accessibleName() for w in (venster.pad_lay.itemAt(i).widget() for i in range(venster.pad_lay.count()))
            if isinstance(w, QPushButton)]


def beta_visible() -> bool:
    ws = [venster.pad_lay.itemAt(i).widget() for i in range(venster.pad_lay.count())]
    return any(isinstance(w, QLabel) and w.objectName() == "beta" and w.isVisible() for w in ws)


def row_of(name: str):
    m = venster.lijst.model()
    return next(m.index(i, 0) for i in range(m.rowCount()) if m.index(i, 0).data() == name)


def activate(name: str) -> None:
    venster.lijst.setCurrentIndex(row_of(name))
    venster.lijst.setFocus()
    from PySide6.QtTest import QTest
    QTest.keyClick(venster.lijst, Qt.Key.Key_Return)
    settle(60)


def menu_texts(name: str) -> list[str]:
    venster.lijst.setCurrentIndex(row_of(name))
    m = venster.maak_menu(venster.lijst.visualRect(row_of(name)).center())
    return [a.text() for a in m.actions() if a.text()]


venster.open_drive()
settle()
check(("Programs", "::programs") in rows(), f"Window: System drive has Programs, as its own level ({rows()})")
activate("Programs")
check(venster.in_drive and str(venster.drive_level) == "::programs"
      and [n for n, _p in rows()] == ["Games", "Store apps", "System apps", "Windows programs"]
      and crumbs() == ["System drive", "Programs"] and venster.windowTitle() == "Programs" and beta_visible(),
      f"Window: Programs shows its four folders, the path System drive / Programs, with Beta ({rows()}, {crumbs()})")
check(venster.lijst.model().index(1, 0).data(prg.TEKEN_ROL) == "winkel"
      and not venster.lijst.model().index(1, 0).data(Qt.ItemDataRole.ToolTipRole),
      "Window: Store apps has its sign on the folder, and no path as a tip (it is not on disk)")
check(menu_texts("Games") == ["Open", "Open in new tab", "Open in new window"], f"Window: right-click on a level of Programs only opens it ({menu_texts('Games')})")
venster.lijst.viewport().grab()   # the tiles of the levels draw (a level is a folder on screen)

activate("Store apps")
check(str(venster.drive_level) == "::programs/store" and [n for n, _p in rows()] == ["Firefox", "Notities", "Zoom"]
      and crumbs() == ["System drive", "Programs", "Store apps"] and beta_visible()
      and venster.status.text().startswith("3 "),
      f"Window: Store apps lists the apps by name, the path reads System drive / Programs / Store apps "
      f"({rows()}, {crumbs()}, {venster.status.text()!r})")
icon = row_of("Firefox").data(prg.APP_ICON_ROL)
check(isinstance(icon, QIcon) and not icon.isNull() and row_of("Firefox").data(b.PAD_ROL) == str(FIREFOX)
      and row_of("Firefox").data(Qt.ItemDataRole.AccessibleTextRole) == "Firefox",
      "Window: each app tile has the app's icon (from its own Flatpak folder) and its real folder behind it")
venster.lijst.viewport().grab()   # app icons draw
texts = menu_texts("Firefox")
check(texts[:2] == ["Open app", "Open file location"] and "Delete" not in texts and "Rename" not in texts,
      f"Window: right-click on an app: Open app and Open file location, nothing that changes it ({texts})")
started: list[tuple] = []
_real_start, _real_which = prg.start, prg.shutil.which
prg.start = lambda *cmd: (started.append(cmd), True)[1]
prg.shutil.which = lambda name, *a, **k: "/usr/bin/kioclient" if name == "kioclient" else None
venster.lijst.setCurrentIndex(row_of("Firefox"))
next(a for a in venster.maak_menu(venster.lijst.visualRect(row_of("Firefox")).center()).actions()
     if a.text() == "Open app").trigger()
prg.shutil.which = lambda name, *a, **k: None
prg.launch(next(a for a in prg.store_apps() if a.name == "Notities"))
prg.start, prg.shutil.which = _real_start, _real_which
check(started == [("kioclient", "exec", str(fx.desktop)), ("flatpak", "run", "org.example.Notities")],
      f"Window: Open app starts it from its .desktop file; without one, flatpak run ({started})")

activate("Firefox")
check(venster.in_folder and venster.huidig == FIREFOX and crumbs() == ["System drive", "Programs", "Store apps", "Firefox"]
      and venster.windowTitle() == "Firefox" and not beta_visible(),
      f"Window: a double-click on an app opens its real folder: System drive / Programs / Store apps / Firefox "
      f"({venster.huidig}, {crumbs()}, {venster.windowTitle()!r})")
venster.ga_naar(FIREFOX / "lib")
settle()
check(crumbs() == ["System drive", "Programs", "Store apps", "Firefox", "lib"], f"Window: and deeper ({crumbs()})")
(FIREFOX / "lib" / "deep").mkdir()
venster.ga_naar(FIREFOX / "lib" / "deep")
settle()
check(crumbs() == ["System drive", "Store apps", "Firefox", "lib", "deep"],
      f"Window: a long path puts a level behind '…', and a screen reader hears its name ({crumbs()})")
venster.ga_naar(FIREFOX / "lib")
settle()
ups = []
for _ in range(5):
    venster.omhoog()
    settle()
    ups.append(str(venster.drive_level) if venster.in_drive else str(venster.huidig))
check(ups == [str(FIREFOX), "::programs/store", "::programs", "::systeemschijf", "::systeemschijf"],
      f"Window: Up goes lib > Firefox > Store apps > Programs > System drive, and stops there ({ups})")
backs = []
for _ in range(3):
    venster.terug()
    settle()
    backs.append(str(venster.drive_level) if venster.in_drive else str(venster.huidig))
venster.vooruit()
settle()
check(backs == ["::programs", "::programs/store", str(FIREFOX)]
      and venster.in_drive and str(venster.drive_level) == "::programs/store",
      f"Window: Back and Forward go through the levels of Programs ({backs}, {venster.drive_level})")
venster.ververs()
settle()
check(venster.in_drive and str(venster.drive_level) == "::programs/store" and len(rows()) == 3,
      "Window: Refresh (F5) stays on the level it is on")
check(not any(venster.pad_lay.itemAt(i).widget().acceptDrops() for i in range(venster.pad_lay.count())
              if isinstance(venster.pad_lay.itemAt(i).widget(), QPushButton)),
      "Window: no piece of a Programs path is a drop target (none of them is a folder on disk)")

# System apps: Open file location opens the program's folder with the program chosen, like Windows.
venster.ga_naar(prg.SYSTEM_APPS)
settle()
check([n for n, _p in rows()] == ["Calculator", "Not Installed", "Text Editor"]
      and crumbs() == ["System drive", "Programs", "System apps"] and len({p for _n, p in rows()}) == 3,
      f"Window: System apps lists the apps that come with BugOS, one tile each (two share a folder) ({rows()})")
venster.lijst.setCurrentIndex(row_of("Calculator"))
next(a for a in venster.maak_menu(venster.lijst.visualRect(row_of("Calculator")).center()).actions()
     if a.text() == "Open file location").trigger()
wait(1.6)
check(venster.huidig == BIN and venster.gekozen() == [BIN / "calculator"],
      f"Window: Open file location opens the program's folder with the program chosen ({venster.huidig}, "
      f"{venster.gekozen()})")

# Games and Windows programs: the real folders.
venster.ga_naar(prg.GAMES)
settle()
check([n for n, _p in rows()] == ["Celeste", "Hades", "Portal 2"] and venster.windowTitle() == "Games",
      f"Window: Games shows the game folders of every library ({rows()})")
activate("Portal 2")
check(venster.huidig == STEAM / "steamapps" / "common" / "Portal 2"
      and crumbs() == ["System drive", "Programs", "Games", "Portal 2"],
      f"Window: a game opens its real folder, and its path reads from Games, also in Home ({crumbs()})")
venster.omhoog()
settle()
check(venster.in_drive and str(venster.drive_level) == "::programs/games", "Window: Up from a game is Games")
venster.ga_naar(prg.WINDOWS_PROGRAMS)
settle()
check([n for n, _p in rows()] == ["Office", "Wine"],
      f"Window: Windows programs shows each C: drive ({rows()})")
activate("Office")
check(venster.huidig == BOTTLE_C and crumbs() == ["System drive", "Programs", "Windows programs", "Office"],
      f"Window: a bottle opens its C: drive ({crumbs()})")

# A level with nothing in it: empty, without New folder.
shutil.rmtree(STEAM / "steamapps" / "common" / "Portal 2")
shutil.rmtree(FLATPAK_STEAM / "steamapps" / "common" / "Hades")
shutil.rmtree(EXT_LIB)
venster.ga_naar(prg.GAMES)
settle()
check(venster.stapel.currentWidget() is venster.leeg and venster.leeg_nieuw.isHidden() and venster.leeg_sub.isHidden(),
      "Window: an empty level says so, without New folder")

# The System folder: the Type column and the tiles.
venster.ga_naar(FAKE_ROOT)
settle(80)
wait(0.5)
check(crumbs() == ["System drive", "System"], f"Window: the (test) root is System ({crumbs()})")
ri = venster.lijst.rootIndex()
types = {}
for i in range(venster.sorteer.rowCount(ri)):
    idx = venster.sorteer.index(i, 0, ri)
    types[Path(idx.data(b.PAD_ROL)).name] = venster.sorteer.index(i, 2, ri).data()
check(types.get("usr") == "Programs and libraries" and types.get("lib64") == "Part of usr"
      and types.get("custom") == "File folder",
      f"Window: in System the Type column says what each folder is for ({types})")
venster.ga_naar(FAKE_ROOT / "usr")
settle(40)
wait(0.3)
ri = venster.lijst.rootIndex()
check(all(venster.sorteer.index(i, 2, ri).data() == "File folder" for i in range(venster.sorteer.rowCount(ri))),
      "Window: deeper folders keep 'File folder'")
venster.ga_naar(FAKE_ROOT)
settle(40)
venster.lijst.viewport().grab()   # tiles with a line under the name and a lock
venster.zet_weergave("details")
settle(20)
venster.details.viewport().grab()
venster.zet_weergave("kolommen")
settle(20)
venster.kolommen.grab()
venster.zet_weergave("tegels")
check(True, "Window: tiles, list and columns draw System's folders with their lock")
# The tile painter: the line under the name in the tile, not for a folder elsewhere.
check(tegels.system_note(str(FAKE_ROOT / "etc")) == "Settings", "Tiles: the painter has the same line for etc")

# Nothing on this computer: no Programs on System drive, and a line in the journal.
drv.PROGRAMS_DIR = TMP / "none"
prg.SYSTEM_APPS_DIR = TMP / "none"
for p in (USER_FLATPAK, STEAM, FLATPAK_STEAM, HOME / ".wine", HOME / ".var" / "app" / "com.usebottles.bottles"):
    shutil.rmtree(p)
journal.clear()
venster.open_drive()
settle()
check([n for n, _p in rows()] == ["System", "Users"] and venster.melding.isHidden()
      and any("Programs is not shown" in j for j in journal),
      f"Window: without any programs folder there is no Programs, only a line in the journal ({rows()}, {journal})")

venster.close()
shutil.rmtree(TMP, ignore_errors=True)
print()
print(f"{passes} passed, {failures} failed.")
sys.exit(1 if failures else 0)
