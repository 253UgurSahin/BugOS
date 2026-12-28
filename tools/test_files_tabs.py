#!/usr/bin/env python3
"""Tabs in Files (bugos_files_tabs), and what Archives made in the window that you started from (bugos_files_open).

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_files_tabs.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-tabs-"))
HOME = TMP / "home"
RUN = TMP / "run"
RUN.mkdir(mode=0o700)
for name in ("Documents", "Downloads", "Pictures", "Music", "Videos", "Desktop", ".config"):
    (HOME / name).mkdir(parents=True)
PYTHON = ROOT / "system_files/usr/lib/bugos/python"
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_CACHE_HOME=str(HOME / ".cache"),
                  XDG_DATA_HOME=str(HOME / ".local/share"), XDG_RUNTIME_DIR=str(RUN), LC_ALL="en_US.UTF-8", LANGUAGE="en",
                  BUGOS_PYTHON=str(PYTHON), BUGOS_MEERDERE="1")
sys.path.insert(0, str(PYTHON))

bad = 0


def check(ok: object, what: str) -> None:
    global bad
    print(("OK    " if ok else "FAIL  ") + what)
    bad += not ok


import bugos_files_open  # noqa: E402
import bugos_ui  # noqa: E402
from bugos_files_dbus import luister_venster, vensters_map, vraag_venster  # noqa: E402
from bugos_files_venster import Bestanden  # noqa: E402
from bugos_ui import maak_app  # noqa: E402
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QRadioButton  # noqa: E402

app = maak_app("bugos-files", "bugos-files", ["bugos-files"])


def wait(ready, ms: int = 4000) -> bool:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QTest.qWait(15)
        if ready():
            return True
    return bool(ready())


DOWN, DOCS, PICS = HOME / "Downloads", HOME / "Documents", HOME / "Pictures"
for i in range(80):
    (DOWN / f"file {i:02}.txt").write_text("x")
    os.utime(DOWN / f"file {i:02}.txt", (time.time() - i, time.time() - i))     # (Downloads has the newest on top: 60 is far down)
(DOWN / "deep").mkdir()
(DOCS / "letter.odt").write_text("x")
(DOCS / "work").mkdir()

win = Bestanden(DOWN)
win.resize(1000, 640)
win.show()
QTest.qWait(200)
bar = win.tab_bar


def names() -> list[str]:
    return [bar.tabText(i) for i in range(bar.count())]


def keys(key, mods=Qt.KeyboardModifier.ControlModifier) -> None:
    QTest.keyClick(win, key, mods)
    QTest.qWait(30)


CTRL, SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier

# ------------------------------------------------------------------------------------------------- one and two tabs
def closers() -> list[bool]:
    return [bar.tabButton(i, bar.ButtonPosition.RightSide).isVisible() for i in range(bar.count())]


def spot(widget) -> QPoint:
    return widget.mapTo(win, QPoint(0, 0))


check(names() == ["Downloads"] and win.tab_row.isVisible() and closers() == [False], f"one folder: one tab, without an x ({names()}, {closers()})")
_plus = win.new_tab_button
check(_plus.isVisible() and "New tab" in _plus.toolTip() and 0 <= spot(_plus).x() - (spot(bar).x() + bar.width()) <= 12,
      "the + is there, right after the last tab")
check(bar.icons == ["download"], f"the tab has the icon of the folder in the sidebar ({bar.icons})")
rows = [win.sorteer.mapFromSource(win.model.index(str(DOWN / f"file {n}.txt"))) for n in ("40", "41")]
check(wait(lambda: all(r.isValid() for r in rows)), "the folder is read")
win.selecteer(DOWN / "file 60.txt")
wait(lambda: win.weergave().verticalScrollBar().value() > 0)
QTest.qWait(50)
place = win.weergave().verticalScrollBar().value()
keys(Qt.Key.Key_T)
check(names() == ["Downloads", "Home"] and win.huidig == HOME and win.tab_row.isVisible() and bar.currentIndex() == 1,
      f"Ctrl+T: a second tab, with Home ({names()}, {win.huidig})")
check(closers() == [True, True] and bar.icons == ["download", "huis"], f"two tabs: each has its own x and icon ({closers()}, {bar.icons})")
_picture = win.grab().toImage()
_scale = _picture.devicePixelRatio()


def colour(x: float, y: float):
    return _picture.pixelColor(round(x * _scale), round(y * _scale)).name().upper()


_open, _other, _end = (bar.tabRect(i).translated(spot(bar)) for i in (1, 0, 1))
_page, _bottom = bugos_ui.K["achter"], _open.bottom()
check(colour(_open.center().x(), _bottom - 2) == colour(_open.center().x(), _bottom) == colour(_open.center().x(), _bottom + 4) == _page,
      f"the open tab goes on into the folder under it ({colour(_open.center().x(), _bottom)})")
check(colour(_open.center().x(), _open.top() + 1) == bugos_ui.K["accent"], f"the open tab has an accent line on top ({colour(_open.center().x(), _open.top() + 1)})")
check(colour(_other.center().x(), _other.top() + 3) != _page and colour(_other.center().x(), _bottom) == bugos_ui.K["rand_sterk"],
      "the other tab lies on the strip, with a line under it")
check(win.windowTitle() == "Home" and not win.terug_knop.isEnabled(), "the window has its name, and it has no Back yet")
win.ga_naar(DOCS)
win.ga_naar(DOCS / "work")
check(names() == ["Downloads", "work"], f"the tab has the name of the folder ({names()})")
keys(Qt.Key.Key_Tab)
check(bar.currentIndex() == 0 and win.huidig == DOWN, "Ctrl+Tab: the other one")
check(wait(lambda: win.gekozen() == [DOWN / "file 60.txt"]) and abs(win.weergave().verticalScrollBar().value() - place) <= 45 and place > 0,
      f"what was chosen is still chosen, at the same place ({win.gekozen()}, {win.weergave().verticalScrollBar().value()}, {place})")
check(not win.terug_lijst, "its own Back")
win.zoek.setText("file 1")
keys(Qt.Key.Key_Tab, CTRL | SHIFT)
check(win.huidig == DOCS / "work" and win.terug_lijst == [HOME, DOCS] and win.zoek.text() == "", f"Ctrl+Shift+Tab: back to the other, with its own Back ({win.terug_lijst})")
win.terug()
check(names() == ["Downloads", "Documents"] and win.huidig == DOCS, "Back is about this tab")
keys(Qt.Key.Key_1)
check(win.zoek.text() == "file 1" and win.sorteer.zoek, f"Ctrl+1: the search is still there ({win.zoek.text()!r})")
win.zoek.clear()

# --------------------------------------------------------------------------------- open in new tab, middle click, menus
win.kinds.choose("")
view = win.weergave()


def middle(widget, spot: QPoint) -> None:
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        e = QMouseEvent(kind, QPointF(spot), QPointF(widget.mapToGlobal(spot)), Qt.MouseButton.MiddleButton,
                        Qt.MouseButton.MiddleButton if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(widget, e)
    QTest.qWait(20)


deep = win.sorteer.mapFromSource(win.model.index(str(DOWN / "deep")))
view.scrollTo(deep)
middle(view.viewport(), view.visualRect(deep).center())
check(names() == ["Downloads", "deep", "Documents"] and win.huidig == DOWN, f"a middle click on a folder: a tab, and you stay here ({names()})")
file = win.sorteer.mapFromSource(win.model.index(str(DOWN / "file 00.txt")))
view.scrollTo(file)
middle(view.viewport(), view.visualRect(file).center())
check(bar.count() == 3, "a middle click on a file: nothing")
row = next(win.zijbalk.item(i) for i in range(win.zijbalk.count()) if win.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == "plek:afbeeldingen"
           or win.sidebar_folder(win.zijbalk.item(i)) == PICS)
middle(win.zijbalk.viewport(), win.zijbalk.visualItemRect(row).center())
check(names() == ["Downloads", "deep", "Pictures", "Documents"], f"a place in the sidebar too, after the one before ({names()})")
view.clearSelection()     # (a test key leaves Ctrl down for Qt)
win.selecteer(DOWN / "deep")
deep = view.currentIndex()
menu = win.maak_menu(view.visualRect(deep).center(), toetsenbord=True)
words = [a.text() for a in menu.actions()]
check("Open in new tab" in words and "Open in new window" in words, f"the menu of a folder ({words[:5]})")
win.selecteer(DOWN / "file 00.txt")
menu = win.maak_menu(view.visualRect(file).center(), toetsenbord=True)
check("Open in new tab" not in [a.text() for a in menu.actions()], "not in that of a file")
menu = win.maak_menu(None)
check("New tab" in [a.text() for a in menu.actions()], "an empty spot: New tab")
check([a.text() for a in win.tab_menu(1).actions() if a.text()] == ["New tab", "Duplicate tab", "Close tab", "Close other tabs"],
      f"the menu of a tab ({[a.text() for a in win.tab_menu(1).actions()]})")

# --------------------------------------------------------------------------------------------------------- closing
middle(bar, bar.tabRect(2).center())
check(names() == ["Downloads", "deep", "Documents"] and win.huidig == DOWN, "a middle click on a tab closes it")
keys(Qt.Key.Key_W)
check(names() == ["deep", "Documents"] and win.huidig == DOWN / "deep" and win.windowTitle() == "deep", f"Ctrl+W: the open one goes ({names()}, {win.huidig})")
keys(Qt.Key.Key_T, CTRL | SHIFT)
check(names() == ["Downloads", "deep", "Documents"] and win.huidig == DOWN, f"Ctrl+Shift+T: it is back ({names()})")
bar.moveTab(0, 2)
check(names() == ["deep", "Documents", "Downloads"] and [t.place for t in win.open_tabs] == [DOWN / "deep", DOCS, DOWN] and win.huidig == DOWN,
      f"drag a tab to another place ({names()})")
win.duplicate_tab(2)
check(names()[-1] == "Downloads" and bar.count() == 4 and win.huidig == DOWN, "Duplicate tab")
win.close_other_tabs(1)
check(names() == ["Documents"] and win.huidig == DOCS and closers() == [False], f"Close other tabs ({names()})")
win.new_tab(Path("::prullenbak"))
check(names() == ["Documents", "Trash"] and win.in_prullenbak, "the trash in a tab")
win.new_tab(Path("::computer"))
keys(Qt.Key.Key_1)
check(names() == ["Documents", "Trash", "Storage"] and win.in_folder and win.huidig == DOCS and win.stapel.currentWidget() is not win.computer,
      f"and Storage ({names()})")
keys(Qt.Key.Key_9)
check(win.in_computer, "Ctrl+9: the last one")
win.close_other_tabs(0)

# ----------------------------------------------------------------------------------- a folder that is gone meanwhile
(HOME / "temp" / "sub").mkdir(parents=True)
win.new_tab(HOME / "temp" / "sub")
keys(Qt.Key.Key_1)
(HOME / "temp" / "sub").rmdir()
keys(Qt.Key.Key_2)
check(win.huidig == HOME / "temp" and names() == ["Documents", "temp"] and "does not exist" in win.melding.tekst.text(),
      f"a tab whose folder is gone: the one above it, and it says so ({win.huidig}, {win.melding.tekst.text()!r})")
win.close_tab()

# ---------------------------------------------------------------------------------------- dragging files over the tabs
win.new_tab(DOWN)
data = QMimeData()
data.setUrls([QUrl.fromLocalFile(str(DOWN / "file 07.txt"))])
spot, both = bar.tabRect(0).center(), Qt.DropAction.MoveAction | Qt.DropAction.CopyAction
LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
QApplication.sendEvent(bar, QDragEnterEvent(spot, both, data, LEFT, NONE))
over = QDragMoveEvent(spot, both, data, LEFT, NONE)
QApplication.sendEvent(bar, over)
check(over.isAccepted() and win.huidig == DOWN, "files over another tab: they can go there")
check(wait(lambda: win.huidig == DOCS, 2000), "hold them there and that tab opens")
bar.setCurrentIndex(1)
QApplication.sendEvent(bar, QDropEvent(QPointF(spot), both, data, LEFT, NONE))
check(wait(lambda: (DOCS / "file 07.txt").exists() and not (win.klus and win.klus.isRunning())) and win.huidig == DOWN, "dropped on a tab: into its folder")

# ------------------------------------------------------------------------------- Archives, and "show in folder" of an app
luister_venster(win)
address = str(vensters_map() / str(os.getpid()))
started: list[tuple] = []


def elsewhere(do):
    """do() in a thread, as another program would, while the window goes on."""
    out: list = []
    th = threading.Thread(target=lambda: out.append(do()))
    th.start()
    wait(lambda: not th.is_alive(), 8000)
    QTest.qWait(60)
    return out[0] if out else None


def show(path: Path, way: str = "") -> bool:
    started.clear()
    return elsewhere(lambda: bugos_files_open.show(path, DOWN, lambda *c: started.append(c) or True, way))


answer = elsewhere(lambda: vraag_venster(address, {"vraag": "toon", "map": str(DOCS), "kies": []}))
check(answer == {"antwoord": "ja"} and win.huidig == DOCS and bar.count() == 2, f"an app asks for a folder that is in another tab: that tab ({answer})")
bar.setCurrentIndex(1)
(DOWN / "game").mkdir()
(DOWN / "game" / "readme.txt").write_text("x")
show(DOWN / "game")
check(win.huidig == DOWN / "game" and bar.count() == 2 and win.terug_lijst[-1] == DOWN and not started,
      f"extracted: in the same window, and Back goes to the archive ({win.huidig}, {started})")
win.terug()
show(DOWN / "game", "tab")
check(win.huidig == DOWN / "game" and names() == ["Documents", "Downloads", "game"] and not started, f"or in a new tab ({names()})")
win.close_tab()
show(DOWN / "game", "new")
check(win.huidig == DOWN and started == [("bugos-files", str(DOWN / "game"))], f"or in a new window ({started})")
(DOWN / "new.zip").write_bytes(b"PK\x05\x06" + bytes(18))
show(DOWN / "new.zip", "window")
check(wait(lambda: win.gekozen() == [DOWN / "new.zip"]) and bar.count() == 2 and not started, f"a new zip: chosen between your files ({win.gekozen()})")
bar.setCurrentIndex(0)
show(DOWN / "game")
check(win.huidig == DOCS and names() == ["Documents", "game", "Downloads"] or names() == ["Documents", "Downloads", "game"], f"you went to another tab: it waits in a tab ({names()})")
check("game" in win.melding.tekst.text() and win.huidig == DOCS, f"and the window says so ({win.melding.tekst.text()!r})")
win.melding._klik()
check(win.huidig == DOWN / "game", "with a button to go there")
win.close_other_tabs(names().index("Documents"))
show(DOWN / "game")
check(win.huidig == DOWN / "game" and bar.count() == 2 and not started, f"no window shows that folder: a tab in the one that you have ({names()})")
win.close_tab()


# The question of the first time.
def answer_with(way: str, accept: bool = True):
    def click() -> None:
        d = QApplication.activeModalWidget()
        seen.append(d.windowTitle())
        next(b for b in d.findChildren(QRadioButton) if b.objectName() == way).setChecked(True)
        d.done(QDialog.DialogCode.Accepted if accept else QDialog.DialogCode.Rejected)
    QTimer.singleShot(60, click)


import bugos_files_bewerken  # noqa: E402

seen: list = []
calls: list[tuple] = []
bugos_files_bewerken.start = lambda *c: calls.append(c) or True
answer_with("tab", accept=False)
win.extract([DOWN / "new.zip"])
check(not calls and bugos_files_open.chosen_way() == "", "Extract all for the first time: it asks. Cancel: nothing happens")
answer_with("tab")
win.extract([DOWN / "new.zip"])
check(calls == [("bugos-uitpakken", "--uitpakken", str(DOWN / "new.zip"))] and bugos_files_open.chosen_way() == "tab", f"your answer is kept ({calls})")
win.extract([DOWN / "new.zip"])
check(len(calls) == 2 and len(seen) == 2, "and it does not ask again")

# The real program: a small archive never shows a window of its own.
bugos_files_open.keep_way("window")
win.ga_naar(DOWN)
with zipfile.ZipFile(DOWN / "pack.zip", "w") as z:
    z.writestr("one.txt", "1")
    z.writestr("two.txt", "2")
loader = importlib.machinery.SourceFileLoader("archives", str(ROOT / "system_files/usr/bin/bugos-uitpakken"))
archives = importlib.util.module_from_spec(importlib.util.spec_from_loader("archives", loader))
loader.exec_module(archives)
run = subprocess.Popen([sys.executable, str(ROOT / "system_files/usr/bin/bugos-uitpakken"), "--uitpakken", str(DOWN / "pack.zip")])
check(wait(lambda: win.huidig == DOWN / "pack", 15000), f"the real program: Files goes to what came out ({win.huidig})")
check(wait(lambda: run.poll() is not None, 8000) and run.returncode == 0, f"and it stops by itself ({run.poll()})")
if run.poll() is None:
    run.kill()
late = archives.Uitpakken(["--uitpakken", str(DOWN / "broken.zip")])
(DOWN / "broken.zip").write_text("no zip")
late.come_late()
late.show()
check(not late.isVisible(), "its window does not show at once")
check(wait(late.isVisible, 3000) and late.banner.tekst.text(), f"it does when there is something to say ({late.banner.tekst.text()!r})")
late.close()

# ------------------------------------------------------------------------------------------------- the last one
while bar.count() > 1:
    win.close_tab()
win.activateWindow()
wait(win.isActiveWindow)
keys(Qt.Key.Key_W)
check(not win.isVisible(), "Ctrl+W on the last tab closes the window")

print("\nAll good." if not bad else f"\n{bad} wrong.")
sys.stdout.flush()
os._exit(1 if bad else 0)
