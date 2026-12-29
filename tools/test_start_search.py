#!/usr/bin/env python3
"""Tests of what Start does by itself: search (actions, sums, the Store, the web, other names, what you picked before), the
files it recommends, and the order and folders of the pinned apps.

  python3 tools/test_start_search.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYS = ROOT / "system_files"
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-start-search-test-"))
HOME = TMP / "home"
BIN = TMP / "bin"
for d in (HOME / ".local/share", HOME / ".config/bugos", HOME / "Documents", BIN):
    d.mkdir(parents=True)
(TMP / "power").write_text("freeze mem disk\n")
for name in ("LANGUAGE", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
    os.environ.pop(name, None)
os.environ.update(HOME=str(HOME), LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", QT_QPA_PLATFORM="offscreen",
                  XDG_DATA_DIRS=f"{TMP / 'data'}:{SYS / 'usr/share'}", BUGOS_POWER_STATE=str(TMP / "power"),
                  PATH=f"{BIN}:{os.environ['PATH']}", PYTHONDONTWRITEBYTECODE="1")
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    failures += not condition


# What bugos-start-data starts, written down instead.
for tool in ("gdbus", "systemctl", "loginctl", "xdg-open", "bugos-store", "bugos-files"):
    (BIN / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >> "{TMP}/started"\n')
    (BIN / tool).chmod(0o755)
(BIN / "systemd-run").write_text('#!/bin/sh\nwhile [ "$1" != "--" ] && [ $# -gt 0 ]; do shift; done\nshift\nexec "$@"\n')
(BIN / "systemd-run").chmod(0o755)
apps = TMP / "data/applications"
apps.mkdir(parents=True)
(apps / "org.libreoffice.LibreOffice.writer.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=LibreOffice Writer\nIcon=writer\nExec=true\n")


def data(*args: str) -> dict:
    out = subprocess.run([sys.executable, str(SYS / "usr/bin/bugos-start-data"), *args], capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout) if out.stdout.strip() else {}


def started(*args: str) -> str:
    log = TMP / "started"
    log.unlink(missing_ok=True)
    data(*args)
    for _ in range(100):
        if log.exists():
            break
        time.sleep(0.05)
    return log.read_text().strip() if log.exists() else ""


# ------------------------------------------------------------------------------------------------ what a choice does ---
check(started("--aan-uit", "uitzetten").endswith("--dest org.kde.Shutdown --object-path /Shutdown --method org.kde.Shutdown.logoutAndShutdown"),
      "Shut down in Start shuts down at once (Plasma asks the open apps first), without a screen in between")
check("org.kde.Shutdown.logoutAndReboot" in started("--aan-uit", "herstarten"), "Restart: the same")
check(started("--aan-uit", "slaap") == "systemctl suspend", "Sleep: systemd suspends")
check("org.kde.LogoutPrompt.promptAll" in started("--aan-uit", "kiezen"), "Alt+F4 on the desktop still shows every choice")
check(started("--store", "com.spotify.Client") == "bugos-store appstream://com.spotify.Client", "an app of the Store opens there")
check(started("--store", "x; rm -rf") == "", "the Store: only an app id")
check(started("--store-search", "note taking") == "bugos-store --zoek note taking", "Search the Store")
check(started("--web", "weather in Utrecht & more") == "xdg-open https://duckduckgo.com/?q=weather%20in%20Utrecht%20%26%20more",
      "Search the web")
check(started("--web", "youtube.com") == "xdg-open https://youtube.com", "a web address opens as it is")
check(started("--web", "192.168.1.1") == "xdg-open http://192.168.1.1", "the address of a router too")
check(started("--bin") == "bugos-files shell:RecycleBinFolder", "the recycle bin opens in Files")

# ------------------------------------------------------------------------------------------------ the data ---
g = data()
extra = {x["id"]: x for x in g["extra"]}
check(g["can_sleep"] is True and "action-power:slaap" in extra, "a PC that can sleep has Sleep")
(TMP / "power").write_text("")
no_sleep = data()
check(no_sleep["can_sleep"] is False and not any(x["id"] == "action-power:slaap" for x in no_sleep["extra"]),
      "a PC that cannot sleep has no Sleep, also not in search")
(TMP / "power").write_text("mem\n")
check("store-com.spotify.Client" in extra and not any(i.startswith("store-org.bugos.builtin") for i in extra),
      "apps of the Store that you do not have are found; what is part of BugOS is not among them")
(HOME / ".local/share/flatpak/app/com.spotify.Client").mkdir(parents=True)
check("store-com.spotify.Client" not in {x["id"] for x in data()["extra"]}, "an app you have is not offered in the Store")
shutil.rmtree(HOME / ".local/share/flatpak")

# ------------------------------------------------------------------------------------------------ Recommended ---
now = datetime.now(timezone.utc)


def recent(files: dict[str, tuple[float, int]]) -> None:
    """name -> (days ago, how often)"""
    lines = ['<?xml version="1.0"?>', '<xbel version="1.0" xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks">']
    for name, (days, times) in files.items():
        path = HOME / "Documents" / name
        path.touch()
        when = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f'<bookmark href="file://{path}" modified="{when}"><info><metadata owner="x"><bookmark:applications>'
                     f'<bookmark:application name="a" exec="a" count="{times}"/></bookmark:applications></metadata></info></bookmark>')
    (HOME / ".local/share/recently-used.xbel").write_text("\n".join([*lines, "</xbel>"]))


recent({"once-today.txt": (0.5, 1), "budget.ods": (1.5, 40), "old.txt": (30, 2), "yesterday.txt": (1.2, 1)})
names = [r["naam"] for r in data()["recent"]]
check(names == ["budget.ods", "once-today.txt", "yesterday.txt", "old.txt"],
      f"Recommended: what you open often and lately comes first, not only the newest ({names})")
names = [r["naam"] for r in data("--forget", str(HOME / "Documents/once-today.txt"))["recent"]]
check(names == ["budget.ods", "yesterday.txt", "old.txt"], f"Remove from list: that file is gone, the rest stays ({names})")
check((HOME / "Documents/once-today.txt").exists(), "and the file itself stays")
recent({"once-today.txt": (-0.01, 2), "budget.ods": (1.5, 40)})
check("once-today.txt" in [r["naam"] for r in data()["recent"]], "opened again after that: it is back")
subprocess.run([sys.executable, str(SYS / "usr/bin/bugos-start-data"), "--vastzetten", str(HOME / "Documents/budget.ods")],
               capture_output=True, timeout=60)
check("budget.ods" not in [r["naam"] for r in data()["recent"]], "a pinned file is not recommended as well")

# ------------------------------------------------------------------------------------------------ the pinned apps ---
pins = ["bugos-files.desktop", "not.installed.App.desktop", "bugos-store.desktop", "bugos-settings.desktop", "bugos-help.desktop"]
(HOME / ".config/bugos/favorieten.json").write_text(json.dumps(pins))
g = data("--order", "bugos-help.desktop", "bugos-files.desktop", "bugos-store.desktop", "bugos-settings.desktop")
kept = json.loads((HOME / ".config/bugos/favorieten.json").read_text())
check([a["id"] for a in g["favorieten"]] == ["bugos-help.desktop", "bugos-files.desktop", "bugos-store.desktop", "bugos-settings.desktop"]
      and kept[1] == "not.installed.App.desktop" and sorted(kept) == sorted(pins),
      f"a new order of the pinned apps is kept; one that is not installed keeps its place ({kept})")
g = data("--folders", json.dumps([{"name": "Work", "ids": ["bugos-files.desktop", "bugos-store.desktop"]},
                                  {"name": "", "ids": ["bugos-files.desktop", "bugos-help.desktop"]}, "x", {"ids": 3}]))
check(g["folders"] == [{"name": "Work", "ids": ["bugos-files.desktop", "bugos-store.desktop"]}],
      f"a folder is kept; an app is in one folder at most, and one app is no folder ({g['folders']})")
check([a["id"] for a in g["favorieten"]][1:3] == ["bugos-files.desktop", "bugos-store.desktop"], "what is in a folder stays pinned")

# ------------------------------------------------------------------------------------------------ the menu itself ---
from PySide6.QtCore import QObject, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

# What Qt says, in a file: a message handler in Python would wait forever for the thread that loads the QML.
qt_log = open(TMP / "qt.log", "w+", encoding="utf-8")  # noqa: SIM115 (open until the end)
os.dup2(qt_log.fileno(), 2)
app = QGuiApplication(sys.argv[:1])
view = QQuickView()
view.setSource(QUrl.fromLocalFile(str(SYS / "usr/share/plasma/plasmoids/org.bugos.startmenu/contents/ui/StartMenu.qml")))
menu = view.rootObject()
menu.setProperty("nederlands", False)
view.show()
field, results = menu.findChild(QObject, "zoekveld"), menu.findChild(QObject, "zoekLijst")


def var(x):
    return x.toVariant() if hasattr(x, "toVariant") else x


def search(text: str) -> list[dict]:
    field.setProperty("text", text)
    menu.setProperty("foundFiles", {"text": text, "files": []})
    app.processEvents()
    return [r["app"] for r in var(results.property("model"))]


g = data("--folders", "[]")
menu.setProperty("gegevens", g)
said: list[tuple] = []
for signal in ("start", "aanUit", "openStore", "searchStore", "searchWeb", "openBin", "openCalendar", "picked", "pinOrder", "saveFolders",
               "sluiten"):
    getattr(menu, signal).connect(lambda *a, s=signal: said.append((s, *[var(x) for x in a])))

for typed, first, kind in (
        ("shut down", "Shut down", "actie"), ("uitzetten", "Shut down", "actie"), ("restart", "Restart", "actie"),
        ("sleep", "Sleep", "actie"), ("trash", "Recycle Bin", "actie"), ("calendar", "Calendar", "actie"),
        ("control panel", "Settings", "app"), ("word", "LibreOffice Writer", "app"), ("spotify", "Spotify", "winkel"),
        ("wifi", "Wi-Fi and internet", "instelling"), ("device manager", "About this computer", "instelling"),
        ("regedit", "Advanced", "instelling"), ("weather", "Search the web", "web"), ("youtube.com", "Open in your browser", "web")):
    found = search(typed)
    check(found[0]["naam"] == first and found[0]["soort"] == kind, f"search '{typed}': {first} comes first ({found[0]['naam']})")
found = [a["pad"] for a in search("wifi") if a["soort"] == "instelling"]
check("instelling:wifi" in found and "instelling:wifi#wi-fi" not in found, f"a setting that is called what its page is called is not shown twice ({found})")
check(all(a["soort"] != "winkel" for a in search("sp")), "two letters do not fill the list with the Store")
for typed, answer in (("12*7", "84"), ("2+2", "4"), ("(3+5)/2", "4"), ("0.1+0.2", "0.3"), ("200*15%", "30"), ("2^10", "1024"),
                      ("7 x 8", "56"), ("-3+5", "2")):
    found = search(typed)
    check(found[0]["soort"] == "som" and found[0]["naam"] == answer, f"{typed} = {answer} ({found[0]['naam']})")
for typed in ("06-12345678", "12-08-2026", "15%", "1/0", "c++", "3d", "24"):
    check(search(typed)[0]["soort"] != "som", f"'{typed}' is no sum")
search("12*7")
said.clear()
QTest.keyClick(view, Qt.Key.Key_Return)
app.processEvents()
check(QGuiApplication.clipboard().text() == "84" and said == [("sluiten",)], f"Enter on a sum copies the answer ({said})")
search("spotify")
said.clear()
QTest.keyClick(view, Qt.Key.Key_Return)
check(said == [("picked", "spotify", "com.spotify.Client"), ("openStore", "com.spotify.Client"), ("sluiten",)],
      f"Enter on an app you do not have opens it in the Store ({said})")
search("calendar")
said.clear()
QTest.keyClick(view, Qt.Key.Key_Return)
check(said[-1] == ("openCalendar",), "the calendar takes the place of Start (it does not close what it just opened)")

before = [a["naam"] for a in search("s")]
menu.setProperty("learned", {"used": {}, "picks": {"sni": next(a["pad"] for a in g["apps"] if a["id"] == "bugos-knip.desktop")}})
check(search("s")[0]["id"] == "bugos-knip.desktop" and before[0] != "Snipping Tool",
      "what you opened before after typing this comes first from the first letter on")
calc = next(a for a in g["apps"] if a["id"] == "bugos-rekenmachine.desktop")
menu.setProperty("learned", {"used": {next(a["pad"] for a in g["apps"] if a["id"] == "bugos-task-manager.desktop"): 30}, "picks": {}})
check(search("t")[0]["id"] == "bugos-task-manager.desktop", "an app you use a lot comes before the others that fit as well")
menu.setProperty("learned", {"used": {}, "picks": {}})
search("")


# Pinned: with a real mouse.
def tile(i: int) -> QObject:
    def find(item):
        if item.objectName() == f"tegel{i}":
            return item
        return next((f for f in map(find, item.childItems()) if f), None)
    return find(menu)


def drag(i: int, j: int, part: float) -> None:
    """Drags tile i to `part` (0..1) of the width of tile j."""
    a, b = tile(i), tile(j)
    start = a.mapToScene(QPointF(a.width() / 2, a.height() / 2)).toPoint()
    end = b.mapToScene(QPointF(b.width() * part, b.height() / 2)).toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    for step in range(1, 9):
        QTest.mouseMove(view, start + (end - start) * step / 8)
        QTest.qWait(5)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    QTest.qWait(20)


ids = [a["id"] for a in g["favorieten"]]
QTest.qWait(50)
said.clear()
drag(0, 2, 0.9)
check(said == [("pinOrder", [ids[1], ids[2], ids[0], ids[3]])], f"dragging a tile between two others moves it, and opens nothing ({said})")
said.clear()
drag(3, 0, 0.1)
check(said == [("pinOrder", [ids[3], *ids[:3]])], f"to the front ({said})")
said.clear()
drag(0, 1, 0.5)
check(said == [("saveFolders", [{"name": "", "ids": [ids[1], ids[0]]}])], f"onto another tile: a folder with both ({said})")
menu.setProperty("gegevens", dict(g, folders=[{"name": "Work", "ids": ids[:2]}]))
QTest.qWait(50)
tiles = var(menu.property("pinnedTiles"))
check([t["naam"] for t in tiles][0] == "Work" and len(tiles) == 3, f"a folder is one tile, in the place of its first app ({[t['naam'] for t in tiles]})")
said.clear()
first = tile(0)
QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 first.mapToScene(QPointF(first.width() / 2, first.height() / 2)).toPoint())
QTest.qWait(50)
popup = menu.findChild(QObject, "folderPopup")
check(popup.property("visible") is True and not said, "a click opens the folder, Start stays")
if len(sys.argv) > 1:
    view.grabWindow().save(sys.argv[1])
QTest.keyClick(view, Qt.Key.Key_Escape)
QTest.qWait(20)
check(popup.property("visible") is False and not said, "Escape closes only the folder")
bad = [w for w in (TMP / "qt.log").read_text(encoding="utf-8").splitlines() if "image provider" not in w and ("Error" in w or "error" in w or "Unable" in w)]
check(not bad, f"no errors in QML ({bad[:3]})")
view.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{failures} failure(s)." if failures else "\nAll good.")
sys.stdout.flush()
os._exit(1 if failures else 0)
