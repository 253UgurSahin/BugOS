#!/usr/bin/env python3
"""Files: the command bar (bugos_files_bar), groups by date (bugos_files_groups), the preview pane (bugos_files_preview) and the extensions of files.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_files_bar.py
"""
from __future__ import annotations

import inspect
import os
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-bar-"))
HOME = TMP / "home"
for name in ("Documents", "Downloads", "Pictures", "Music", "Videos", "Desktop", ".config"):
    (HOME / name).mkdir(parents=True)
PYTHON = ROOT / "system_files/usr/lib/bugos/python"
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_CACHE_HOME=str(HOME / ".cache"),
                  XDG_DATA_HOME=str(HOME / ".local/share"), LC_ALL="en_US.UTF-8", LANGUAGE="en", BUGOS_PYTHON=str(PYTHON), BUGOS_LSBLK="")
sys.path.insert(0, str(PYTHON))

bad = 0


def check(ok: object, what: str) -> None:
    global bad
    print(("OK    " if ok else "FAIL  ") + what)
    bad += not ok


import bugos_files_groups as groups  # noqa: E402
import bugos_files_preview as preview  # noqa: E402
from bugos_files_plekken import PAD_ROL, keep_extensions, toon_naam  # noqa: E402
from bugos_files_venster import Bestanden  # noqa: E402
from bugos_ui import maak_app  # noqa: E402
from PySide6.QtCore import QDate, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = maak_app("bugos-files", "bugos-files", ["bugos-files"])
Key, Left, NONE, SHIFT = Qt.Key, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier


def wait(ready, ms: int = 4000) -> bool:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QTest.qWait(15)
        if ready():
            return True
    return bool(ready())


# The window is made of parts: two with a method of the same name, and one of them is never called.
owners: dict[str, list[str]] = {}
for part in Bestanden.__mro__[:Bestanden.__mro__.index(next(c for c in Bestanden.__mro__ if c.__name__ == "Venster"))]:
    for name, what in vars(part).items():
        if callable(what) and not name.startswith("__"):
            owners.setdefault(name, []).append(part.__name__)
twice = {name: where for name, where in owners.items() if len(where) > 1
         and f"super().{name}(" not in inspect.getsource(getattr(Bestanden, name))}
check(not twice, f"every method of the window is there once ({twice})")

# ---------------------------------------------------------------------------------------------------- the groups by themselves
starts = groups.group_starts(QDate(2026, 12, 16))     # a Wednesday
first = groups.QLocale().firstDayOfWeek().value       # (Sunday or Monday)
want = {QDate(2026, 12, 16): 0, QDate(2027, 1, 3): 0, QDate(2026, 12, 15): 1, QDate(2026, 12, 14): 2, QDate(2026, 12, 11): 3, QDate(2026, 12, 2): 4,
        QDate(2026, 11, 30): 5, QDate(2026, 3, 1): 6, QDate(2025, 12, 31): 7, QDate(): 7}
got = {day: groups.group_of(day, starts) for day in want}
check(got == want and len(groups.group_names()) == len(starts) + 1, f"every day is in its group ({[*got.values()]}, the week begins on day {first})")

DOWN, DOCS = HOME / "Downloads", HOME / "Documents"
now = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
for n, (name, days) in enumerate((("a.pdf", 0), ("b.txt", 0), ("c.zip", 0), ("d.txt", 0), ("e.txt", 0), ("f.txt", 0), ("g.txt", 0), ("h.txt", 1),
                                  ("i.txt", 1), *((f"old {i:02}.txt", 800) for i in range(30)))):
    if name.endswith(".zip"):
        with zipfile.ZipFile(DOWN / name, "w") as z:
            for inside in ("Sea/1.jpg", "Sea/2.jpg", "read me.txt"):
                z.writestr(inside, "x")
    else:
        (DOWN / name).write_text(f"the words of {name}\n")
    when = (now - timedelta(days=days, minutes=n)).timestamp()
    os.utime(DOWN / name, (when, when))
image = QImage(300, 200, QImage.Format.Format_RGB32)
image.fill(Qt.GlobalColor.red)
image.save(str(DOCS / "photo.png"))
(DOCS / "letter.txt").write_text("Dear reader\n")
(DOCS / "work").mkdir()

win = Bestanden(DOWN)
win.resize(1000, 680)
win.show()
win.activateWindow()
tiles, rows = win.lijst, win.details
wait(lambda: win.sorteer.rowCount(tiles.rootIndex()) == 39)
QTest.qWait(200)
COUNT = 39


def names(view=None) -> list[str]:
    view = view or tiles
    return [Path(view.model().index(r, 0, view.rootIndex()).data(PAD_ROL)).name for r in range(view.model().rowCount(view.rootIndex()))]


def index(name: str, view=None):
    view = view or tiles
    return view.model().index(names(view).index(name), 0, view.rootIndex())


def chosen() -> list[str]:
    return sorted(p.name for p in win.gekozen())


# ------------------------------------------------------------------------------------------------------------------ the tiles
check(tiles.heads() == {0: "Today", 7: "Yesterday", 9: "A long time ago"}, f"Downloads is in groups ({tiles.heads()})")
places = {name: tiles.visualRect(index(name)) for name in names()}
check(len({(r.x(), r.y()) for r in places.values()}) == COUNT and not any(
    a.intersects(b) for i, a in enumerate(places.values()) for b in list(places.values())[i + 1:]), "every tile has a place of its own")
check(places["h.txt"].x() == places["a.pdf"].x() == places["old 00.txt"].x() == 0 and places["a.pdf"].top() == groups.px(groups.HEIGHT)
      and places["h.txt"].top() >= places["g.txt"].bottom() + groups.px(groups.HEIGHT),
      "a group begins on a new line, with room for its heading")
check(all(tiles.indexAt(tiles.visualRect(index(n)).center()) == index(n) for n in names()), "the tile under the mouse is the one that you see there")
heading = QPoint(30, places["h.txt"].top() - 10)
check(not tiles.indexAt(heading).isValid(), "on a heading there is no file")
bar = tiles.verticalScrollBar()
check(bar.maximum() == places["old 29.txt"].bottom() + 1 - tiles.viewport().height(), "you can scroll to the last one, and no further")
tiles.scrollTo(index("old 29.txt"))
check(tiles.viewport().rect().contains(tiles.visualRect(index("old 29.txt"))), "a file far down comes into sight")
tiles.scrollTo(index("a.pdf"))
bar.setRange(0, 0)     # (files that just came in: the view did not look at them yet)
tiles.scheduleDelayedItemsLayout()
tiles.scrollTo(index("old 29.txt"))
check(tiles.viewport().rect().contains(tiles.visualRect(index("old 29.txt"))), "also right after the files came")
tiles.scrollTo(index("a.pdf"))
check(bar.value() == 0, "and the first one with its heading")

QTest.mouseClick(tiles.viewport(), Left, NONE, places["b.txt"].center())
check(chosen() == ["b.txt"], f"a click chooses ({chosen()})")
QTest.mouseClick(tiles.viewport(), Left, SHIFT, places["e.txt"].center())
check(chosen() == ["b.txt", "c.zip", "d.txt", "e.txt"], f"with Shift all of them in between ({chosen()})")
across = tiles.places()[2]
QTest.mouseClick(tiles.viewport(), Left, NONE, places["b.txt"].center())
walk = []
for key in (Key.Key_Down, Key.Key_Down, Key.Key_Down, Key.Key_Up, Key.Key_Right, Key.Key_Right, Key.Key_End, Key.Key_Home):
    QTest.keyClick(tiles, key)
    walk.append(chosen()[0])
below = names()[min(1 + across, 6)] if across < 7 else "i.txt"
check(walk[0] == below and "i.txt" in walk[:3] and walk[-2:] == ["old 29.txt", "a.pdf"], f"the arrows go from group to group ({across} side by side: {walk})")
QTest.mousePress(tiles.viewport(), Left, NONE, heading)
QTest.mouseMove(tiles.viewport(), places["i.txt"].center())
QTest.mouseMove(tiles.viewport(), places["i.txt"].center() + QPoint(3, 3))
QTest.mouseRelease(tiles.viewport(), Left, NONE, places["i.txt"].center())
check(chosen() == ["h.txt", "i.txt"], f"with the mouse you draw around the ones that you want ({chosen()})")
QTest.mouseClick(tiles.viewport(), Left, NONE, QPoint(30, tiles.visualRect(index("h.txt")).top() - 10))
check(chosen() == [], f"a click on a heading: nothing is chosen ({chosen()})")

# ------------------------------------------------------------------------------------------------------------------- the list
win.zet_weergave("details")
QTest.qWait(80)
plain, head = rows.visualRect(index("b.txt", rows)).height(), rows.visualRect(index("a.pdf", rows)).height()
check(rows.heads() == tiles.heads() and head == plain + groups.px(groups.HEIGHT), "the list has the same groups")
top = rows.visualRect(index("h.txt", rows))
QTest.mouseClick(rows.viewport(), Left, NONE, QPoint(60, top.top() + 8))
nothing = chosen()
QTest.mouseClick(rows.viewport(), Left, NONE, QPoint(60, top.bottom() - 8))
check((nothing, chosen()) == ([], ["h.txt"]), f"there too the heading is no file, and the row under it is ({nothing}, {chosen()})")

# ------------------------------------------------------------------------------------------------------------------- sorting


def entry(menu, words: str):
    return next((a for a in menu.actions() if a.text().split(" (")[0] == words), None)


def states(menu) -> list[str]:
    return [a.text() for a in menu.actions() if a.isChecked()]


check(states(win.sort_menu()) == ["Date modified", "Descending", "Group by date"], f"Sort says how it is now ({states(win.sort_menu())})")
entry(win.sort_menu(), "Ascending").trigger()
QTest.qWait(50)
check(names(rows)[0].startswith("old") and list(rows.heads().values()) == ["A long time ago", "Yesterday", "Today"], "Ascending: the oldest group on top")
entry(win.sort_menu(), "Name").trigger()
QTest.qWait(50)
check(names(rows)[0] == "a.pdf" and rows.heads() == {} and states(win.sort_menu()) == ["Name", "Ascending"]
      and rows.visualRect(index("a.pdf", rows)).height() == plain, "sorted on name there are no groups")
entry(win.sort_menu(), "Group by date").trigger()
QTest.qWait(50)
check(len(rows.heads()) == 3 and win.sorteer.sleutel == "datum", "Group by date sorts on date")
entry(win.sort_menu(), "Group by date").trigger()
QTest.qWait(50)
other = Bestanden(DOWN)
check(rows.heads() == {} and win.sorteer.sleutel == "datum" and not other.grouped(), "off: still sorted on date, and the next window has no groups either")
other.close()
entry(win.sort_menu(), "Group by date").trigger()
win.ga_naar(DOCS)
wait(lambda: "letter.txt" in names(rows))
check(not win.grouped() and win.sorteer.sleutel == "naam", "another folder is as it was")
win.zet_weergave("tegels")

# ----------------------------------------------------------------------------------------------------------- the command bar
cmd = win.commands.buttons


def can() -> set[str]:
    return {key for key, b in cmd.items() if not b.isHidden() and b.isEnabled()}


idle, chosen = {"new", "sort", "more"}, {"cut", "copy", "delete", "more"}
QApplication.clipboard().clear()
win.lijst.clearSelection()
QTest.qWait(30)
check(can() == idle, f"nothing chosen: New, Sort and More ({can()})")
win.selecteer(DOCS / "letter.txt")
check(can() == chosen | {"rename"}, f"a file: Cut, Copy, Rename, Delete and More, and nothing grey ({can()})")
win.lijst.selectAll()
check(can() == chosen, f"more than one: no Rename ({can()})")
check([a.text() for a in win.more_menu().actions()][:3] == ["New", "Sort", "View"], "New, Sort and View are under More then")
def places() -> dict:
    return {key: cmd[key].mapTo(win, QPoint(0, 0)).x() for key in ("rename", "cut", "copy", "delete", "more")}


win.ga_naar(DOWN)
wait(lambda: "c.zip" in names())
win.selecteer(DOWN / "h.txt")
QTest.qWait(30)
before = places()
win.selecteer(DOWN / "c.zip")
QTest.qWait(30)
moved = {key: (x, places()[key]) for key, x in before.items() if abs(places()[key] - x) > 2}
check("extract" in can() and not moved, f"a zip: also Extract all, and no other button moves ({moved})")
extracted = []
win.extract = lambda files: extracted.append([p.name for p in files])
cmd["extract"].click()
check(extracted == [["c.zip"]], "Extract all is about what you chose")
cmd["copy"].click()
QTest.qWait(30)
check("paste" in can(), "after Copy you can Paste")
win.ga_naar(DOCS)
wait(lambda: "letter.txt" in names())
cmd["paste"].click()
check(wait(lambda: (DOCS / "c.zip").exists()), "and Paste does it")
wait(lambda: not (win.klus and win.klus.isRunning()))

QApplication.clipboard().clear()
win.selecteer(DOCS / "letter.txt")
QTest.qWait(30)
stops = [key for key, b in cmd.items() if b.focusPolicy() & Qt.FocusPolicy.TabFocus]
cmd["rename"].setFocus(Qt.FocusReason.TabFocusReason)
walk = []
for key in (Key.Key_Right, Key.Key_Right, Key.Key_End, Key.Key_Right, Key.Key_Left, Key.Key_Home):
    QTest.keyClick(QApplication.focusWidget(), key)
    walk.append(next((k for k, b in cmd.items() if b is QApplication.focusWidget()), "?"))
check(len(stops) == 1 and walk == ["cut", "copy", "more", "rename", "more", "rename"], f"Tab stops once at the bar, the arrows go through it ({stops}, {walk})")
cmd["cut"].setFocus(Qt.FocusReason.TabFocusReason)
win.lijst.clearSelection()
QTest.qWait(30)
check(QApplication.focusWidget() is win.lijst, "a button that goes away gives the keyboard back to the files")
new = win.new_file_menu()
check([a.text() for a in new.actions()] == ["Folder", "Text file"], f"New: a folder or a text file ({[a.text() for a in new.actions()]})")

for width in (1500, 1100, 900, 700, 560):
    win.setMinimumWidth(0)
    win.resize(width, 640)
    QTest.qWait(40)
    here = [b for b in cmd.values() if not b.isHidden()]
    fits = all(b.geometry().right() <= win.commands.width() for b in here) and not any(
        a.geometry().intersects(b.geometry()) for i, a in enumerate(here) for b in here[i + 1:])
    left = win.commands.left_out()
    listed = [a.text() for a in win.more_menu().actions()]
    named = all(b.accessibleName() and b.toolTip() for b in here)
    check(fits and named and all(cmd[key].words in listed for key in left),
          f"{width} wide: every button fits and has a name, the others are in More (not in the bar: {left})")
win.resize(1000, 640)

win.open_prullenbak()
QTest.qWait(50)
check({key for key, b in cmd.items() if not b.isHidden()} == {"restore", "empty"}, "the trash: Restore and Empty trash")
win.open_computer()
check(win.commands.isHidden(), "Storage has no files, so no bar")

# ------------------------------------------------------------------------------------------------------------ the extensions
win.ga_naar(DOCS)
wait(lambda: "letter.txt" in names())
hidden = toon_naam("letter.txt", False), toon_naam("game.exe", False)
entry(win.view_menu(), "File name extensions").trigger()
shown = toon_naam("letter.txt", False), states(win.view_menu())
check(hidden == ("letter", "game.exe") and shown == ("letter.txt", ["Tiles", "File name extensions"]), f"View > File name extensions ({hidden}, {shown})")
(HOME / ".config/bugos/files-extensions").write_text("hidden\n")     # another window
win.look_extensions()
check(toon_naam("letter.txt", False) == "letter", "another window follows")
keep_extensions(False)

# -------------------------------------------------------------------------------------------------------------- the preview
pane = win.preview


def pane_entry():
    return entry(win.view_menu(), "Preview pane") or next(a for a in win.view_menu().actions() if a.text().startswith("Preview pane"))


check(pane.isHidden() and not pane_entry().isChecked(), "no preview pane until you ask for it")
pane_entry().trigger()
QTest.qWait(80)
check(pane.isVisible() and pane_entry().isChecked() and "Select a file" in pane.info.text() and preview.read_pane(), "Preview: there it is, and it is kept")
win.selecteer(DOCS / "letter.txt")
check(wait(lambda: pane.contents.isVisible() and pane.contents.text() == "Dear reader") and pane.naam.text() == "letter.txt"
      and pane.info.text().startswith("Text file"), f"a text file: its words, type, size and date ({pane.info.text()!r})")
win.selecteer(DOCS / "c.zip")
check(wait(lambda: pane.contents.text() == "Sea/\nread me.txt"), f"a zip: what is in it ({pane.contents.text()!r})")
win.selecteer(DOCS / "photo.png")


def red() -> bool:
    picture = pane.beeld.pixmap().toImage()
    return not picture.isNull() and picture.pixelColor(picture.width() // 2, picture.height() // 2).red() > 240


check(wait(lambda: pane.naam.text() == "photo.png" and red()) and pane.contents.isHidden(), "a photo: the photo itself")
win.selecteer(DOCS / "work")
check(wait(lambda: pane.naam.text() == "work") and pane.info.text() == "File folder", "a folder")
win.lijst.selectAll()
check(wait(lambda: pane.info.text() == "4 items selected") and pane.beeld.isHidden(), f"more than one: how many ({pane.info.text()!r})")
win.zet_weergave("kolommen")
QTest.qWait(80)
why = pane_entry()
check(pane.isHidden() and not why.isEnabled() and "Columns" in why.text(), f"Columns has its own preview: the menu entry is grey and says why ({why.text()!r})")
win.zet_weergave("tegels")
win.resize(700, 640)
QTest.qWait(80)
narrow = pane.isHidden() and "narrow" in pane_entry().text()
win.resize(1000, 640)
QTest.qWait(80)
check(narrow and pane.isVisible(), "a narrow window: the files keep the room, and the pane comes back")

(DOCS / "latin.txt").write_bytes("caf\xe9".encode("cp1252"))
(DOCS / "wide.txt").write_bytes("hello".encode("utf-16"))
(DOCS / "raw.txt").write_bytes(b"\0\1\2")
(DOCS / "broken.zip").write_bytes(b"PK\3\4nothing")
(DOCS / "long.txt").write_text("line\n" * 5000)
check([preview.words_of(str(DOCS / n)) for n in ("latin.txt", "wide.txt", "raw.txt", "broken.zip", "gone.txt")] == ["caf\xe9", "hello", "", "", ""]
      and preview.words_of(str(DOCS / "long.txt")).count("\n") == preview.LINES, "other letters, no text at all, a broken zip and a long file")
with zipfile.ZipFile(DOCS / "many.zip", "w") as z:
    for i in range(100):
        z.writestr(f"{i:03}\u202e.txt", "x")
many = preview.words_of(str(DOCS / "many.zip"))
check(many.endswith("And 60 more") and "\u202e" not in many, "a big zip: the first ones, without letters that turn a name around")
win.close()

print(f"\n{bad} failure(s)." if bad else "\nAll good.")
sys.stdout.flush()
os._exit(1 if bad else 0)
