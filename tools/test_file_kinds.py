#!/usr/bin/env python3
"""Checks that you see what a file is and find it back: the types of files (bugos_file_kinds), the filter buttons and the sorting
of Files (bugos_files_find), and your files in the search of Start (bugos_find_files, StartMenu.qml).

Usage: QT_QPA_PLATFORM=offscreen python3 tools/test_file_kinds.py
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

ROOT = Path(__file__).resolve().parent.parent
USR = ROOT / "system_files" / "usr"
sys.path.insert(0, str(USR / "lib" / "bugos" / "python"))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_tmp = tempfile.TemporaryDirectory(prefix="bugos-kinds-", ignore_cleanup_errors=True)
HOME = Path(_tmp.name).resolve() / "home"
HOME.mkdir()
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_CACHE_HOME=str(HOME / ".cache"),
                  XDG_DATA_HOME=str(HOME / ".local/share"), XDG_STATE_HOME=str(HOME / ".local/state"), LC_ALL="C.UTF-8", LANG="en_US.UTF-8",
                  BUGOS_LSBLK="")
os.environ.pop("LANGUAGE", None)

import bugos_file_kinds as kinds  # noqa: E402
import bugos_find_files as finder  # noqa: E402

failed = 0


def check(ok: bool, what: str) -> None:
    global failed
    print(("OK    " if ok else "FAIL  ") + what, flush=True)
    failed += not ok


# ---------------------------------------------------------------- the types ---

def light(colour: str) -> float:
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


weak = {name: round(contrast(kinds.INK if kind.shape == "zip" else "#FFFFFF", kind.colour), 2) for name, kind in kinds.KINDS.items()}
check(all(c >= 4.5 for c in weak.values()), f"the sign and the extension can be read on every colour, 4.5:1 ({min(weak.values())})")
twice = [e for e in kinds.KIND_OF if sum(e in k.extensions for k in kinds.KINDS.values()) > 1]
check(not twice and all(k.group in kinds.GROUPS for k in kinds.KINDS.values()), f"every extension is of one kind, with a filter button (twice: {twice})")
shapes = {n: kinds.kind_of(n).shape for n in ("a.zip", "a.exe", "a.deb", "a.iso", "a.pdf", "a.txt", "a.zzz", "README")}
check(shapes == {"a.zip": "zip", "a.exe": "app", "a.deb": "app", "a.iso": "disc", "a.pdf": "page", "a.txt": "paper", "a.zzz": "paper",
                 "README": "paper"}, f"an archive, a program, a disc and a document differ in shape, not only in colour ({shapes})")
names = [kinds.type_name(n)[1] for n in ("Trip.ZIP", "a.tar.gz", "setup.exe", "a.deb", "a.docx", "a.jpeg", "a.zzz", ".bashrc", "Makefile", "a.b c d e f g h i j")]
check(names == ["ZIP archive", "GZ archive", "Windows program", "Linux package", "Word document", "JPG image", "ZZZ file", "File", "File", "File"],
      f"what a file is, in words ({names})")
theme = {p.stem for p in (USR / "share/icons/BugOS/mimetypes/scalable").glob("*.svg")}
gone = [e for e in [*kinds.KIND_OF, "zzz"] if kinds.icon_name(f"a.{e}") not in theme]
check(not gone, f"the icon theme has the picture of every type (not: {gone})")

# ---------------------------------------------------------------- Files ---

NOW = time.time()
DAY = 86400
downloads = HOME / "Downloads"
files = {"zeta.zip": 0, "old.zip": 40, "Invoice.pdf": 1, "setup.exe": 3, "photo.jpg": 2, "notes.txt": 5}
for folder in (downloads / "unpacked", HOME / "Documents" / "Work", HOME / "Desktop", HOME / ".secret", HOME / "Code" / "node_modules"):
    folder.mkdir(parents=True)
for name, days in files.items():
    (downloads / name).write_text("x")
    os.utime(downloads / name, (NOW - days * DAY - 1,) * 2)
os.utime(downloads / "unpacked", (NOW - 30 * DAY,) * 2)
(HOME / "Documents" / "Budget 2027.xlsx").write_text("x")
(HOME / "Documents" / "Work" / "Café menu.docx").write_text("x")
(HOME / ".secret" / "zeta hidden.zip").write_text("x")
(HOME / "Code" / "node_modules" / "zeta.js").write_text("x")

import bugos_ui  # noqa: E402
from PySide6.QtCore import QObject, Qt, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

app = bugos_ui.maak_app("Files", "bugos-files", ["x"])
loader = importlib.machinery.SourceFileLoader("bugos_files_app", str(USR / "bin" / "bugos-files"))
spec = importlib.util.spec_from_loader("bugos_files_app", loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)
import bugos_files_find as find  # noqa: E402
import bugos_files_venster as venster  # noqa: E402


def wait(what, ms: int = 5000) -> bool:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        if what():
            return True
        time.sleep(0.01)
    return bool(what())


def rows() -> list[str]:
    root = win.lijst.rootIndex()
    return [win.sorteer.index(i, 0, root).data(Qt.ItemDataRole.EditRole) or win.sorteer.index(i, 0, root).data()
            for i in range(win.sorteer.rowCount(root))]


win = venster.Bestanden(downloads)
win.resize(1100, 700)
win.show()
wait(lambda: len(rows()) == 7 and win.kinds.isVisible())
newest = ["zeta.zip", "Invoice", "photo", "setup.exe", "notes", "unpacked", "old.zip"]
got = [Path(r).stem if Path(r).suffix in (".pdf", ".jpg", ".txt") else r for r in rows()]
check(got == newest, f"Downloads: the newest on top, folders among the files ({got})")
shown = {g: b.text().split()[-1] for g, b in win.kinds.buttons.items() if g and b.isVisible()}
check(shown == {"archives": "2", "programs": "1", "documents": "2", "images": "1"}, f"a button for each type that is there, with how many ({shown})")
QTest.mouseClick(win.kinds.buttons["archives"], Qt.MouseButton.LeftButton)
wait(lambda: len(rows()) == 2)
check(rows() == ["zeta.zip", "old.zip"], f"Archives: only the archives are left ({rows()})")
root = win.lijst.rootIndex()
looks = [win.sorteer.index(0, c, root).data() for c in (2, 3)] + [win.sorteer.index(0, 0, root).data(Qt.ItemDataRole.AccessibleDescriptionRole)]
check(looks[0] == looks[2] == "ZIP archive" and looks[1].startswith("Today "), f"the type and 'Today' in the list, and for a screen reader ({looks})")
win.selecteer(downloads / "setup.exe")
check(win.kinds.group == "" and [p.name for p in win.gekozen()] == ["setup.exe"], "something that the button leaves out is chosen: all types again")
win.kinds.choose("programs")
(downloads / "setup.exe").unlink()
check(wait(lambda: win.kinds.group == "" and len(rows()) == 6), "the last program is gone: all types again")
for typed, expected in (("zip", ["zeta.zip", "old.zip"]), ("picture", ["photo.jpg"]), ("zip ze", ["zeta.zip"]), ("unpack", ["unpacked"])):
    win.sorteer.zet_zoek(typed)
    got = [r if "." in r or r == "unpacked" else r + ".jpg" for r in rows()]
    check(got == expected, f"the search field knows types and more than one word: '{typed}' ({got})")
win.sorteer.zet_zoek("")
win.sorteer_op("naam")
win.ga_naar(HOME / "Documents")
wait(lambda: len(rows()) == 2)
check(win.sorteer.sleutel == "naam" and not win.kinds.isVisible(), "a folder with a few files: by name, and no buttons")
win.ga_naar(downloads)
wait(lambda: len(rows()) == 6)
check(win.sorteer.sleutel == "naam" and rows()[0] == "unpacked", f"how you sort a folder is remembered, by name the folders come first ({rows()})")
(find._sort_file()).write_text('{"/x": ["bad", 1], "y": 3}')
check(find.sort_of(downloads) == ("datum", False) and find.sort_of(Path("/x")) == ("naam", False), "a broken list of sortings does no harm")
win.resize(720, 600)
app.processEvents()
bar = win.kinds
check(all(b.geometry().right() <= bar.width() for b in bar.buttons.values() if b.isVisible()), "a narrow window: no button is cut off")
win.close()

# ---------------------------------------------------------------- your files in Start ---

def found(text: str) -> list[str]:
    return [f["naam"] for f in finder.find(text, HOME, lambda p: p.name)]


results = {q: found(q) for q in ("zip", "budget", "budget excel", "cafe", "budgte", "bugdet", "zeta", "work", "z", "nothing here")}
check(results == {"zip": ["zeta.zip", "old.zip"], "budget": ["Budget 2027.xlsx"], "budget excel": ["Budget 2027.xlsx"], "cafe": ["Café menu.docx"],
                  "budgte": ["Budget 2027.xlsx"], "bugdet": ["Budget 2027.xlsx"], "zeta": ["zeta.zip"], "work": ["Work"], "z": [], "nothing here": []},
      f"by name, by type, without accents, with a typing mistake; not in hidden folders or parts of programs ({results})")
first = finder.find("zip", HOME, lambda p: p.name)[0]
check(first["uitleg"] == "ZIP archive · Downloads · today" and first["soort"] == "bestand" and first["icoon"] == "application-zip",
      f"a result says what it is, where and from when ({first['uitleg']})")
import bugos_files_silent as silent  # noqa: E402

real = silent.places
finder.places = silent.places = lambda: {str(downloads): "9"}
check(found("zeta") == [] and found("budget") == ["Budget 2027.xlsx"], "a drive that can be silent is not looked in")
finder.places = silent.places = real
began = time.monotonic()
finder.look("zip", HOME, seconds=0)
check(time.monotonic() - began < 0.5, "it stops when its time is over")
out = subprocess.run([sys.executable, str(USR / "bin/bugos-start-data"), "--find", "zip"], capture_output=True, text=True, timeout=30)
answer = json.loads(out.stdout)
check(answer["text"] == "zip" and [f["naam"] for f in answer["files"]] == ["zeta.zip", "old.zip"], "bugos-start-data --find gives them to Start")

from PySide6.QtQuick import QQuickView  # noqa: E402

view = QQuickView()
view.setSource(QUrl.fromLocalFile(str(USR / "share/plasma/plasmoids/org.bugos.startmenu/contents/ui/StartMenu.qml")))
menu = view.rootObject()
if menu is None:
    check(False, f"StartMenu.qml loads ({view.errors()})")
    sys.exit(1)


def entry(key: str, name: str, search: str, kind: str = "app") -> dict:
    return {"id": key, "pad": key, "naam": name, "soort": kind, "uitleg": "", "icoon": "", "zoek": f"{name} {search}".lower(), "acties": []}


def file(name: str) -> dict:
    return {"id": f"/h/{name}", "pad": f"/h/{name}", "naam": name, "soort": "bestand", "uitleg": "", "icoon": "unknown", "gevonden": True}


menu.setProperty("nederlands", False)
menu.setProperty("gegevens", {"apps": [
    entry("firefox.desktop", "Firefox", "web browser"), entry("ark.desktop", "Extract", "zip archive"),
    entry("zipset", "Zip files", "zip archive", "instelling"), entry("iommu", "Memory protection", "project", "instelling")],
    "favorieten": [], "recent": [], "gebruiker": {"naam": ""}, "kinds": finder.kind_words()})
asked, opened, started, shown_in, pinned = [], [], [], [], []
menu.findFiles.connect(asked.append)
menu.openBestand.connect(opened.append)
menu.start.connect(started.append)
menu.showInFolder.connect(shown_in.append)
menu.vastzetten.connect(lambda key, on: pinned.append((key, on)))
field, results_list = menu.findChild(QObject, "zoekveld"), menu.findChild(QObject, "zoekLijst")
view.resize(660, 680)
view.show()


def shown_rows() -> list[tuple[str, str]]:
    model = results_list.property("model")
    model = model.toVariant() if hasattr(model, "toVariant") else model
    rows = [(r["heading"], r["app"]["naam"]) for r in model or []]
    further.append([row for row in rows if row[0] == "Search further"])   # the web and the Store: under everything
    return [row for row in rows if row[0] != "Search further"]


further: list[list] = []


def search(text: str, *names: str) -> list[tuple[str, str]]:
    asked.clear()
    field.setProperty("text", text)
    wait(lambda: asked, 1500)
    menu.filesFound({"text": text, "files": [file(n) for n in names]})
    app.processEvents()
    return shown_rows()


got = search("zip", "a.zip", "b.zip")
check(got == [("Best match", "a.zip"), ("Files and folders", "b.zip"), ("Settings", "Zip files"), ("More results", "Extract")]
      and further[-1] == [("Search further", "Search the Store"), ("Search further", "Search the web")],
      f"Start: a type of file: your files first ({got})")
got = search("firefox", "firefox.txt")
check(got == [("Best match", "Firefox"), ("Files and folders", "firefox.txt")],
      f"Start: the app with that name before a file ({got})")
got = search("browser", "browser.txt")
check(got[0] == ("Best match", "Firefox") and ("Files and folders", "browser.txt") in got, f"Start: what an app is for, too ({got})")
got = search("project", "project.txt")
check(got == [("Best match", "project.txt"), ("More results", "Memory protection")], f"Start: your own file before a setting that only has to do with it ({got})")
got = search("frefox")
check(got == [("Best match", "Firefox")], f"Start: one typing mistake is no problem ({got})")
check(search("xyzzy") == [], "Start: nothing is nothing")

field.setProperty("text", "")
asked.clear()
field.setProperty("text", "zip")
menu.openEerste()
before = list(started)
menu.filesFound({"text": "zip", "files": [file("a.zip")]})
check(asked == ["zip"] and before == [] and opened == ["/h/a.zip"] and started == [], f"Start: Enter before the files are there opens the file ({asked}, {opened}, {started})")
field.setProperty("text", "firefox")
menu.openEerste()
check(started == ["firefox.desktop"], "Start: Enter opens an app by name at once")

# One search at a time, and an old answer is not shown.
field.setProperty("text", "")
asked.clear()
field.setProperty("text", "pdf")
wait(lambda: asked, 1500)
field.setProperty("text", "pdf two")
QTest.qWait(250)
running = list(asked)
menu.filesFound({"text": "pdf", "files": [file("old.pdf")]})
app.processEvents()
check(running == ["pdf"] and asked == ["pdf", "pdf two"] and shown_rows() == [], f"Start: one search at a time, the last one counts ({asked}, {shown_rows()})")
menu.filesFound(None)
field.setProperty("text", "")
asked.clear()
field.setProperty("text", "pdf")
check(wait(lambda: asked == ["pdf"], 1500), "Start: a search that failed does not stop the next one")
menu.filesFound({"text": "pdf", "files": [file("a.pdf")]})

menu.setProperty("appMenuApp", file("a.pdf"))
lines = menu.appMenuVoor(file("a.pdf"))
lines = lines.toVariant() if hasattr(lines, "toVariant") else lines
menu.setProperty("appMenuRegels", lines)
menu.kiesAppMenu(1)
menu.kiesAppMenu(2)
check([line["tekst"] for line in lines] == ["Open", "Show in folder", "Pin to Start"] and shown_in == ["/h/a.pdf"] and pinned == [("/h/a.pdf", True)],
      f"Start: the menu of a file ({[line['tekst'] for line in lines]}, {shown_in}, {pinned})")
view.close()

# Both shells answer the search, also when it fails.
shell = (USR / "share/bugos/shell/Shell.qml").read_text(encoding="utf-8")
plasma = (USR / "share/plasma/plasmoids/org.bugos.startmenu/contents/ui/main.qml").read_text(encoding="utf-8")
check('"--find", text], "find")' in shell and "startMenu.filesFound(answer)" in shell and "onShowInFolder" in shell
      and '--find " + root.aanhalen(text)' in plasma and "menu.filesFound(answer)" in plasma and '--show " + root.aanhalen(path)' in plasma,
      "bugos-shell and Plasma both pass the search on")

print(f"\n{failed} failed" if failed else "\nAll good.")
sys.stdout.flush()
os._exit(1 if failed else 0)
