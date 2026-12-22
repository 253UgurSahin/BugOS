#!/usr/bin/env python3
"""The photo studio: screenshots of the BugOS apps for the website and the README.

Runs INSIDE the BugOS image, without a screen (Qt 'offscreen'), at 2x sharpness.
Every photo is one app in a fixed state with example data (no real drives,
networks or printers from the computer it runs on). On your own computer, use:

    bash tools/screenshots/studio.sh [image]     # every photo -> website/assets/*.webp

or a single scene, inside the image:

    QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=2 LANG=en_US.UTF-8 BUGOS_THEMA=licht \\
        python3 tools/screenshots/studio.py welcome out.png

BUGOS_BRON points to the folder with the programs (default: the image itself, "/").
"""

from __future__ import annotations

import atexit
import json
import os
import re
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

BRON = os.environ.get("BUGOS_BRON", "/")
sys.path[:0] = [str(Path(BRON) / "usr/lib/bugos/python"), "/usr/lib/bugos/python"]
WAIT = 2500  # ms: time for everything to load (lists, checks in the background)

# How big the drives in the pictures are, and how much is free: not those of the computer that the pictures are made on.
GB = 1000 ** 3
DRIVES = {"Bugie's USB stick": (64 * GB, 38 * GB), "Backup drive": (1000 * GB, 612 * GB), "": (512 * GB, 286 * GB)}
# The same system drive for Files: total, free, pictures, videos, documents, music, downloads.
SPACE = "512e9,286e9,48e9,96e9,6e9,12e9,9e9"


def disk_usage(path):
    """Stand-in for shutil.disk_usage."""
    total, free = DRIVES.get(Path(path).name, DRIVES[""])
    return shutil._ntuple_diskusage(total, total - free, free)


FOLDERS: list[Path] = []


def scratch() -> Path:
    """A folder for stand-ins, gone again when the picture is made."""
    FOLDERS.append(Path(tempfile.mkdtemp(prefix="studio-")))
    return FOLDERS[-1]


@atexit.register
def tidy() -> None:
    for folder in FOLDERS:
        shutil.rmtree(folder, ignore_errors=True)


def fake_drives() -> str:
    """Two fake USB drives, with the folder from BugOS Switch (Windows) on the first one."""
    base = scratch()
    stick, drive = base / "Bugie's USB stick", base / "Backup drive"
    for d in (stick, drive):
        d.mkdir()
    # New name first; the old Dutch name too, for older versions of the app.
    for folder, file in (("BugOS-Switch", "bugos-switch.json"), ("BugOS-Overstap", "bugos-overstap.json")):
        (stick / folder).mkdir()
        (stick / folder / file).write_text(
            json.dumps({"gebruiker": "Bugie", "computer": "LIVING-ROOM-PC"}), encoding="utf-8")
    return f"{stick}:{drive}"


def with_internet() -> str:
    """PATH with a stand-in for nmcli in front, so that the computer in the picture is online."""
    folder = scratch()
    (folder / "nmcli").write_text("#!/usr/bin/bash\necho full\n", encoding="utf-8", newline="\n")
    (folder / "nmcli").chmod(0o755)
    return f"{folder}:{os.environ.get('PATH', '')}"


def big_screen() -> str:
    """The offscreen platform with a screen of 1920 x 1200. Its own screen is 800 x 800 (400 x 400 at 2x), and every
    BugOS window makes itself small enough for the screen (bugos_ui.pas_in_scherm)."""
    scale = float(os.environ.get("QT_SCALE_FACTOR") or 1)
    config = scratch() / "screen.json"
    config.write_text(json.dumps({"screens": [{"name": "Studio", "x": 0, "y": 0, "width": round(1920 * scale),
                                               "height": round(1200 * scale), "logicalDpi": 96,
                                               "logicalBaseDpi": 96, "dpr": 1}]}), encoding="utf-8")
    return f"offscreen:configfile={config}"


def dark_icons() -> str:
    """The icons of BugOS's apps with light lines. In BugOS, KDE gives an icon the colours of the colour scheme."""
    source = Path(BRON) / "usr/share"
    scheme = (source / "color-schemes/BugOSDark.colors").read_text(encoding="utf-8")
    window = scheme.partition("[Colors:Window]")[2]
    line, ground = ("#%02x%02x%02x" % tuple(int(v) for v in re.search(rf"^{key}=([\d,]+)", window, re.M).group(1).split(","))
                    for key in ("ForegroundNormal", "BackgroundNormal"))
    folder = scratch()
    for icon in (source / "icons/BugOS/apps").rglob("*.svg"):
        text = re.sub(r"(\.ColorScheme-(?:Text|ViewText|ButtonText)\{color:)#\w+", rf"\g<1>{line}", icon.read_text(encoding="utf-8"))
        text = re.sub(r"(\.ColorScheme-(?:Background|ViewBackground)\{color:)#\w+", rf"\g<1>{ground}", text)
        there = folder / icon.relative_to(source / "icons")
        there.parent.mkdir(parents=True, exist_ok=True)
        there.write_text(text, encoding="utf-8")
    return str(folder)


def program(*names: str) -> str:
    """The first program that exists (new English name first, then the old Dutch one in older images)."""
    for n in names:
        for base in (BRON, "/"):
            p = Path(base) / n.lstrip("/")
            if p.is_file():
                return str(p)
    raise SystemExit(f"ERROR: none of these programs exist: {', '.join(names)}")


WELCOME = ("usr/bin/bugos-welcome", "usr/bin/bugos-welkom")
SETTINGS = ("usr/bin/bugos-settings", "usr/bin/bugos-instellingen")
STORE = ("usr/bin/bugos-store", "usr/bin/bugos-winkel")
BACKUP = ("usr/bin/bugos-backup",)
SWITCH = ("usr/bin/bugos-switch", "usr/bin/bugos-overstap")
LIVE = ("../iso_live/src/bugos-live", "usr/bin/bugos-live")
FILES = ("usr/bin/bugos-files", "usr/bin/bugos-bestanden")
# BugOS's own apps (since 0.4). They open files from the example home of sample_home.py ($HOME).
TEXT = ("usr/bin/bugos-teksteditor",)
PHOTOS = ("usr/bin/bugos-fotos",)
PDF = ("usr/bin/bugos-pdf",)
MUSIC = ("usr/bin/bugos-muziek",)
VIDEOS = ("usr/bin/bugos-videos",)
ARCHIVES = ("usr/bin/bugos-uitpakken",)
CALC = ("usr/bin/bugos-rekenmachine",)
TASKS = ("usr/bin/bugos-task-manager",)
CHARS = ("usr/bin/bugos-tekens",)
PRINT = ("usr/bin/bugos-print",)
STOPPED = ("usr/bin/bugos-app-stopped",)
SAMPLE = {"BUGOS_INSTELLINGEN_VOORBEELD": "1"}


def app_icons(_programs) -> None:
    """The Task Manager's sample programs are not in the image: their icons are those that studio.sh fetched."""
    from PySide6.QtGui import QIcon
    fetched = Path(os.environ.get("BUGOS_APPICONEN", "/usr/share/bugos/store-icons"))
    folder = scratch()
    for name, app in (("firefox", "org.mozilla.firefox"), ("libreoffice-writer", "org.libreoffice.LibreOffice"),
                      ("com.spotify.Client", "com.spotify.Client"), ("steam", "com.valvesoftware.Steam")):
        if (fetched / f"{app}.png").is_file():
            shutil.copy(fetched / f"{app}.png", folder / f"{name}.png")
    QIcon.setFallbackSearchPaths([str(folder)])


def two_minutes(window) -> None:
    """The lines of the Task Manager as if it was open for a while."""
    from bugos_tasks_kit import GESCHIEDENIS
    from bugos_tasks_ui import voorbeeld_meting
    for step in range(-GESCHIEDENIS, 0):
        window.nieuwe_meting(voorbeeld_meting(step))


# name: (programs, arguments, extra environment, prepare(globals), state(window), crop (x, y, w, h) in real pixels)
SCENES = {
    "welcome": (WELCOME, [], {}, None, lambda w: (w.stapels.setCurrentIndex(3), w.ververs()), None),
    # Troubleshoot is a page of Settings (bugos-help only opens it); the sample results come from
    # bugos_settings_troubleshoot.voorbeeld_uitslagen.
    "help": (SETTINGS, ["troubleshoot"], SAMPLE, None, None, None),
    "help-crop": (SETTINGS, ["troubleshoot"], SAMPLE, None, None, (480, 0, 1760, 1120)),
    "settings": (SETTINGS, [], SAMPLE, None, None, None),
    "power-crop": (SETTINGS, ["updates"], SAMPLE, None, None, (480, 0, 1760, 1100)),
    "store": (STORE, [], {"BUGOS_GEINSTALLEERD": "org.mozilla.firefox,org.libreoffice.LibreOffice,org.videolan.VLC,com.valvesoftware.Steam"}, None, None, None),
    "backup": (BACKUP, [], {"BUGOS_SCHIJVEN": fake_drives}, None, None, None),
    "switch": (SWITCH, [], {"BUGOS_SCHIJVEN": fake_drives}, None, None, None),
    # The stick that people download: it takes BugOS from the internet (tools/test_native_installer.py, B651).
    "live": (LIVE, [], {"BUGOS_STICK_MODUS": "online", "PATH": with_internet}, None, None, None),
    # Files needs a home folder with example files: studio.sh starts it through explorer.sh.
    "files": (FILES, [], {"BUGOS_RUIMTE": SPACE}, None, None, None),
    "files-home": (FILES, ["~/Pictures/Holiday by the sea"],
                   {"BUGOS_LSBLK": str(Path(__file__).with_name("no-drives.json")), "BUGOS_RUIMTE": SPACE}, None, None, None),
    "text": (TEXT, ["~/Documents/Weekend plan.txt", "~/Documents/garden_planner.py"], {}, None, None, None),
    "photos": (PHOTOS, ["~/Pictures/Holiday by the sea"], {}, None, None, None),
    "pdf": (PDF, ["~/Documents/Energy bill November.pdf"], {}, None, None, None),
    "music": (MUSIC, [], {}, None, lambda w: w.toon("albums"), None),
    "videos": (VIDEOS, [], {}, None, None, None),
    "archives": (ARCHIVES, ["~/Downloads/Holiday photos.zip"], {}, None, None, None),
    "calculator": (CALC, [], {}, None, None, None),
    "tasks": (TASKS, [], {"BUGOS_TAKEN_VOORBEELD": "1"}, app_icons, two_minutes, None),
    "chars": (CHARS, [], {}, None, None, None),
    "print": (PRINT, ["--preview"], SAMPLE, None, None, None),
    "stopped": (STOPPED, ["--request", json.dumps({"name": "Photo Editor", "icon": "",
                                                    "desktop": os.path.expanduser(
                                                        "~/.local/share/applications/photo-editor.desktop"),
                                                    "exe": "/usr/bin/photo-editor", "signal": "SIGSEGV",
                                                    "pid": 4242})], {}, None, None, None),
}


def set_environment(name: str) -> None:
    """The extra environment of a scene; a function makes its value now (example drives, a stand-in program)."""
    for k, v in SCENES[name][2].items():
        os.environ[k] = v() if callable(v) else v


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] not in SCENES:
        print(f"usage: studio.py <{'|'.join(SCENES)}> <out.png> [arguments for the app]", file=sys.stderr)
        return 2
    name, out, extra = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
    if os.environ.get("QT_QPA_PLATFORM", "offscreen") == "offscreen":
        os.environ["QT_QPA_PLATFORM"] = big_screen()
    os.environ["BUGOS_MEERDERE"] = "1"   # foto's van licht en donker tegelijk: elk een eigen venster (U208)
    programs, args, _env, prepare, state, crop = SCENES[name]
    path = program(*programs)
    set_environment(name)

    import socket
    socket.gethostname = lambda: "living-room-pc"   # the example computer, not the one the photos are made on
    shutil.disk_usage = disk_usage

    import bugos_ui
    import bugos_apps
    from PySide6.QtCore import QRect, QTimer
    from PySide6.QtGui import QCursor, QIcon
    bugos_apps.CATALOGUS = Path(BRON) / "usr/share/bugos/store.json"
    # KDE does this in BugOS: the icons of BugOS.
    dark = [dark_icons()] if os.environ.get("BUGOS_THEMA") == "donker" else []
    QIcon.setThemeSearchPaths([*dark, str(Path(BRON) / "usr/share/icons"), "/usr/share/icons"])
    QIcon.setThemeName("BugOS")

    shown_here = []

    def run(app, window) -> int:
        shown_here.append(window)
        window.show()
        if state:
            state(window)

        def snap():
            img = window.grab()
            if crop:
                img = img.copy(QRect(*crop))  # real pixels (so already 2x)
            out.parent.mkdir(parents=True, exist_ok=True)
            ok = img.save(str(out))
            print(f"{name}: {img.width()}x{img.height()} -> {out}" if ok else f"ERROR: {name} not saved", flush=True)
            app.exit(0 if ok else 1)
            window.close()   # so that it stops its threads

        QTimer.singleShot(WAIT, snap)
        return app.exec()

    # Windows that run their own loop (the Print window's dialog, 'X stopped working'): photograph the biggest
    # window on screen once the app has had time to load.
    make_app = bugos_ui.maak_app

    def own_loop(*a, **k):
        app = make_app(*a, **k)
        QCursor.setPos(app.primaryScreen().geometry().bottomRight())   # not on the window: a row would light up

        def snap_top():
            shown = [w for w in app.topLevelWidgets() if w.isVisible()]
            if not shown or shown_here:   # run() makes the picture
                return
            window = max(shown, key=lambda w: w.width() * w.height())
            img = window.grab()
            ok = img.save(str(out))
            print(f"{name}: {img.width()}x{img.height()} -> {out}" if ok else f"ERROR: {name} not saved", flush=True)
            tidy()
            os._exit(0 if ok else 1)    # a modal dialog would otherwise wait for a click

        QTimer.singleShot(WAIT + 500, snap_top)
        return app

    bugos_ui.maak_app = own_loop
    bugos_ui.uitvoeren = run  # the apps import these names, so replace them before they load
    sys.argv = [path, *(os.path.expanduser(a) for a in args), *extra]
    g = runpy.run_path(path, run_name="studio")
    if prepare:
        prepare(g)
    return (g.get("main") or g["venster"])()  # some apps call it main(), others venster()


if __name__ == "__main__":
    sys.exit(main())
