#!/usr/bin/env python3
"""Test that every BugOS window says which app it belongs to: the app icon in the title bar, no app name in the title.

The BugOS title bar shows the window's app icon on the left (kwinrc ButtonsOnLeft=M, like Windows 11). On Wayland KWin
finds that icon, and the app's name for the taskbar, through the window's app id: the desktop file name the app gives
Qt (QGuiApplication.setDesktopFileName). So for every BugOS program with windows this checks:

  - it makes its QApplication with bugos_ui.maak_app (no QApplication of its own, nowhere setApplicationDisplayName:
    Qt would then add " — <name>" to every title);
  - the desktop id it passes has a .desktop file, with a Name and an Icon that is in the BugOS icon theme (or that the
    build puts in hicolor, like bugos-logo);
  - maak_app gives Qt that id without '.desktop', and the window icon is the Icon= of that same file (not a guess from
    the id: bugos-windows has the icon bugos-exe, bugos-cloud-backup bugos-backup);
  - a window without a title gets the app's name (Qt would show 'bugos-settings');
  - no window title repeats the app's own name after a dash ('notes.txt – Text editor', 'Terminal – Terminal'): the
    icon says which app it is. A title can still name *another* app (the file chooser: 'Save as – LibreOffice').

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_window_identity.py
"""

from __future__ import annotations

import configparser
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
PYTHON = SYSTEM / "usr" / "lib" / "bugos" / "python"
APPLICATIONS = SYSTEM / "usr" / "share" / "applications"
THEME = SYSTEM / "usr" / "share" / "icons" / "BugOS"
sys.path.insert(0, str(PYTHON))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
TMP = Path(tempfile.mkdtemp(prefix="bugos-window-identity-"))
os.environ["HOME"] = str(TMP)
os.environ["XDG_CONFIG_HOME"] = str(TMP / ".config")
os.environ["LC_ALL"] = "nl_NL.UTF-8"   # the Dutch names (Name[nl]) are checked below
os.environ.pop("LANGUAGE", None)

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


def entry(path: Path) -> dict[str, str]:
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    ini.read(path, encoding="utf-8")
    return dict(ini["Desktop Entry"]) if ini.has_section("Desktop Entry") else {}


# Every BugOS program with Python in it: the programs, the helpers in libexec, the shared modules and the live stick.
SOURCES = sorted(
    [p for d in (SYSTEM / "usr" / "bin", SYSTEM / "usr" / "libexec") for p in d.glob("bugos-*")
     if p.is_file() and p.read_text(encoding="utf-8", errors="replace").startswith("#!/usr/bin/python3")]
    + list(PYTHON.glob("*.py"))
    + [p for p in (ROOT / "iso_live" / "src").iterdir()
       if p.is_file() and (p.suffix == ".py" or p.read_text(encoding="utf-8", errors="replace").startswith("#!/usr/bin/python3"))])
TEXT = {p: p.read_text(encoding="utf-8") for p in SOURCES}
LIVE = ROOT / "iso_live" / "src"
LIVE_BUILD = (LIVE / "build.sh").read_text(encoding="utf-8")
BUILD = "".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "build_files").glob("*.sh")))
ICONS = {p.stem for p in THEME.rglob("*.svg")}


def code(text: str) -> str:
    """The text without comment lines (a comment may well mention QApplication)."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


# ------------------------------------------------------------------------- 1. every program goes through maak_app
# (bugos_picture_reader has no window, and nothing of QtWidgets: it needs the fonts, for the letters in an SVG.)
own_app = [f"{p.relative_to(ROOT)}" for p, t in TEXT.items()
           if p.name != "bugos_ui.py" and re.search(r"\bQ(Gui)?Application\(", code(t))
           and not (p.name == "bugos_picture_reader.py" and "QtWidgets" not in t)]
check(not own_app, f"every program with windows makes its app with bugos_ui.maak_app (own QApplication: {own_app})")
display = [f"{p.relative_to(ROOT)}" for p, t in TEXT.items() if "setApplicationDisplayName(" in code(t)]
check(not display, f"nobody sets an application display name (Qt would add ' — <name>' to every title) {display}")

CALL = re.compile(r'maak_app\(\s*"([^"]+)",\s*"([^"]+)"')
calls = sorted({(p, m.group(1), m.group(2)) for p, t in TEXT.items() for m in CALL.finditer(t)})
check(len(calls) >= 30, f"all calls of maak_app found ({len(calls)})")
gui_programs = [p for p in SOURCES if p.parent.name in ("bin", "libexec")
                and re.search(r"\bfrom PySide6\.QtWidgets\b|\bimport bugos_ui\b|\bfrom bugos_ui\b", TEXT[p])]
no_call = [p.name for p in gui_programs if "maak_app(" not in TEXT[p] and "QApplication" in TEXT[p]]
check(not no_call, f"every program that shows windows calls maak_app itself ({no_call})")

# ------------------------------------------------------------- 2. the desktop file of every app, its name and icon
for source, name, desktop_file in calls:
    desktop_id = desktop_file.removesuffix(".desktop")
    path = APPLICATIONS / f"{desktop_id}.desktop"
    where = "system_files/usr/share/applications"
    if source.parent == LIVE:
        path, where = LIVE / f"{desktop_id}.desktop", "iso_live/src"
        check(f'"$SRC/{desktop_id}.desktop" /usr/share/applications/{desktop_id}.desktop' in LIVE_BUILD,
              f"{desktop_id}: the live stick puts its .desktop file in /usr/share/applications (where KWin looks)")
    e = entry(path) if path.is_file() else {}
    label = f"{source.name} -> {desktop_id}"
    check(bool(e), f"{label}: has a .desktop file ({where}/{desktop_id}.desktop): KWin finds the icon by the app id")
    if not e:
        continue
    icon = e.get("Icon", "")
    in_theme = icon in ICONS or f"/usr/share/icons/hicolor/scalable/apps/{icon}.svg" in BUILD
    check(bool(e.get("Name")) and bool(icon) and in_theme,
          f"{label}: a name ({e.get('Name')!r}) and an icon from the BugOS theme ({icon!r})")
    wm_class = e.get("StartupWMClass")
    check(wm_class in (None, desktop_id, "liveinst"), f"{label}: StartupWMClass is the app id if set ({wm_class})")

# -------------------------------------------------------- 3. maak_app gives Qt that id and that icon, at runtime
import bugos_ui  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

check(bugos_ui.APPLICATIONS == APPLICATIONS, f"bugos_ui reads the .desktop files next to it ({bugos_ui.APPLICATIONS})")
wrong = []
for source, _name, desktop_file in calls:
    if source.parent == LIVE:
        continue
    desktop_id, icon, app_name = bugos_ui.app_identity(desktop_file)
    e = entry(APPLICATIONS / f"{desktop_file.removesuffix('.desktop')}.desktop")
    expected = (desktop_file.removesuffix(".desktop"), e.get("Icon"), e.get("Name[nl]", e.get("Name")))
    if (desktop_id, icon, app_name) != expected:
        wrong.append(f"{desktop_file}: {(desktop_id, icon, app_name)} != {expected}")
check(not wrong, f"every app: the id without '.desktop', the Icon= and the name of its own .desktop file {wrong}")
check(bugos_ui.app_identity("bugos-windows")[1] == "bugos-exe"
      and bugos_ui.app_identity("bugos-cloud-backup")[1] == "bugos-backup"
      and bugos_ui.app_identity("bugos-print")[1] == "document-print",
      "the icon is the one in the .desktop file, also when it is not named after the app")
check(bugos_ui.app_identity("bugos-does-not-exist") == ("bugos-does-not-exist", "bugos-does-not-exist", ""),
      "no .desktop file: the id is the icon name (maak_app then falls back to the BugOS logo), no name")

# The BugOS icon theme from the repo (CI has no BugOS installed, so no icon theme and no /usr/share/bugos/logo.svg).
from PySide6.QtGui import QIcon  # noqa: E402
QIcon.setThemeSearchPaths([str(THEME.parent)] + QIcon.themeSearchPaths())
QIcon.setThemeName("BugOS")
app = bugos_ui.maak_app("bugos-fotos", "bugos-fotos.desktop", ["bugos-fotos"])
check(app.desktopFileName() == "bugos-fotos",
      f"maak_app: Qt gets the desktop id without '.desktop' (the Wayland app id) ({app.desktopFileName()!r})")
check(app.property("bugos_app_name") == "Foto's", f"maak_app: the app's name from its .desktop file "
                                                  f"({app.property('bugos_app_name')!r})")
check(not app.windowIcon().isNull() and app.windowIcon().name() == "bugos-fotos",
      f"maak_app: the app has its own window icon ({app.windowIcon().name()!r})")
seen: list[str] = []
window = QWidget()


def look() -> None:
    seen.append(window.windowTitle())
    app.quit()


QTimer.singleShot(50, look)
bugos_ui.uitvoeren(app, window)
check(seen == ["Foto's"], f"a window without a title gets the app's name, not 'bugos-fotos' ({seen})")

# ----------------------------------------------------- 4. no title repeats the app's own name after a dash
names = set()
for d in APPLICATIONS.glob("bugos-*.desktop"):
    e = entry(d)
    names |= {v for k, v in e.items() if k in ("Name", "Name[nl]") and len(v) >= 4 and v != "BugOS"}
names |= {"Teksteditor", "Bestanden", "Muziek", "Foto's", "Video's", "PDF-lezer", "Uitpakken", "Terminal"}
suffix = re.compile(r"\s[-–—]\s(?:\{(?:appnaam\(\)|app|app_name|appname)\}|" + "|".join(
    re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")[\"']")
hits = []
for p, t in TEXT.items():
    for nr, line in enumerate(t.splitlines(), 1):
        if not line.lstrip().startswith("#") and suffix.search(line):
            hits.append(f"{p.name}:{nr}: {line.strip()[:90]}")
check(not hits, "no window title ends with ' – <the app's own name>' (the icon in the title bar says it): "
                + (f"{len(hits)} found: {hits[:5]}" if hits else f"checked {len(TEXT)} files, {len(names)} names"))

# Self-test of the pattern: it must catch the old titles and leave the file chooser's 'Save as – <other app>' alone.
check(all(suffix.search(s) for s in ('f"{pad.name} - {appnaam()}"', 'f"{naam} – Terminal"',
                                      'f"{naam or self.huidig.name} - {app}"', '"Back-up – Back-up"'))
      and not suffix.search('f"{titel} – {o.app_naam}"'),
      "the check finds the old kinds of titles and leaves a title that names another app")

# A game inside the Steam Flatpak that calls itself Steam gets its own taskbar button (etc/xdg/kwinrulesrc).
rules = configparser.ConfigParser(interpolation=None)
rules.optionxform = str
rules.read(SYSTEM / "etc" / "xdg" / "kwinrulesrc", encoding="utf-8")
listed = rules["General"]["rules"].split(",")
check(listed == ["bugos-wachtwoord", "bugos-steam-game"] and rules["General"]["count"] == str(len(listed))
      and all(rules.has_section(name) for name in listed), "window rules: both are listed, counted and defined")
game = rules["bugos-steam-game"]
pattern = re.compile(game["wmclass"])          # KWin matches it with "<resource name> <resource class>"
check(game["wmclasscomplete"] == "true" and game["wmclassmatch"] == "3" and game["desktopfilerule"] == "2"
      and game["desktopfile"] != "com.valvesoftware.Steam" and "\\" not in game["wmclass"],
      "window rules: a forced desktop id that is not Steam's, matched on the whole window class")
check(bool(pattern.search("aces com.valvesoftware.Steam"))
      and not any(pattern.search(w) for w in ("steamwebhelper steam", "steam com.valvesoftware.Steam",
                                              "steamwebhelper com.valvesoftware.Steam", "aces comXvalvesoftwareXSteam",
                                              "dolphin org.kde.dolphin")),
      "window rules: it takes a game that calls itself Steam, not Steam's own windows or other apps")

shutil.rmtree(TMP, ignore_errors=True)
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
