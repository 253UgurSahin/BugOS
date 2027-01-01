#!/usr/bin/env python3
"""Files: the picture while dragging files (bugos_files_drag).

Checks that dragging many items shows one small icon with a count badge, not a picture of every selected row, in
all three views (tiles, list, columns), and that the dragged data is still every selected item.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_files_drag.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))

TMP = Path(tempfile.mkdtemp(prefix="bugos-files-drag-"))
os.environ["HOME"] = str(TMP)
os.environ["XDG_CONFIG_HOME"] = str(TMP / ".config")
os.environ["LC_ALL"] = "C.UTF-8"

from PySide6.QtCore import QDir, QItemSelectionModel, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileSystemModel, QListView, QTreeView  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)

import bugos_files_drag as drag  # noqa: E402
from bugos_files_details import Details  # noqa: E402
from bugos_files_kolommen import Kolommen  # noqa: E402

passes = failures = 0


def check(ok: bool, text: str) -> None:
    global passes, failures
    if ok:
        passes += 1
        print(f"OK    {text}")
    else:
        failures += 1
        print(f"FAIL  {text}")


folder = TMP / "many"
folder.mkdir()
for i in range(40):
    (folder / f"file{i:02}.txt").write_text("x")
(folder / "sub").mkdir()

model = QFileSystemModel()
model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot)
root = model.setRootPath(str(folder))
# QFileSystemModel reads the folder in its own thread: wait for it (up to 20 s on a busy machine).
_deadline = time.monotonic() + 20
while model.rowCount(root) < 41 and time.monotonic() < _deadline:
    app.processEvents()
    time.sleep(0.02)
check(model.rowCount(root) == 41, f"the test folder is loaded ({model.rowCount(root)} items)")
if model.rowCount(root) < 41:
    print(f"\n{passes} passed, {failures + 1} failed (the folder did not load).")
    sys.exit(1)


def select_all(view) -> None:
    view.selectAll()
    view.selectionModel().setCurrentIndex(model.index(str(folder / "file05.txt")),
                                          QItemSelectionModel.SelectionFlag.NoUpdate)


# The list: every column of a row is selected; the drag counts rows, the grabbed one first.
details = Details()
details.setModel(model)
details.setRootIndex(root)
select_all(details)
rows = drag.dragged_rows(details)
check(len(rows) == 41 and rows[0].data(Qt.ItemDataRole.DisplayRole) == "file05.txt",
      f"list: one entry per selected row, the grabbed item first ({len(rows)})")
check(type(details).startDrag is not QTreeView.startDrag, "list: Details draws its own drag picture")

tiles = drag.DragList()
tiles.setModel(model)
tiles.setRootIndex(root)
tiles.setSelectionMode(tiles.SelectionMode.ExtendedSelection)
select_all(tiles)
check(len(drag.dragged_rows(tiles)) == 41, "tiles: every selected item is dragged")

columns = Kolommen()
columns.setModel(model)
columns.setRootIndex(root)
app.processEvents()
# (Qt's own preview column is not a list of files: only the lists count.)
column_views = [k for k in columns.kolom_lijsten() if isinstance(k, QListView)]
check(bool(column_views) and all(isinstance(k, drag.DragList) for k in column_views),
      f"columns: every column drags with the Files picture ({[type(k).__name__ for k in column_views]})")

# The picture: small, whatever the number of items; a badge only with more than one.
pm_many, hot = drag.drag_pixmap(rows, 1.0)
pm_one, _ = drag.drag_pixmap(rows[:1], 1.0)
check(pm_many.width() <= 100 and pm_many.height() <= 100,
      f"forty items: one small picture ({pm_many.width()} x {pm_many.height()}), not a stack of rows")
check(0 <= hot.x() < pm_many.width() and 0 <= hot.y() < pm_many.height(), "the pointer holds the picture on the icon")
img = pm_many.toImage()
accent = QColor(drag.K["accent"])
# Count accent pixels in the top right corner (not one pixel: the number's white text can sit on any of them).
_accent_px = sum(1 for x in range(pm_many.width() - 30, pm_many.width()) for y in range(0, 24)
                 if (c := img.pixelColor(x, y)).alpha() > 200 and abs(c.red() - accent.red()) < 40
                 and abs(c.green() - accent.green()) < 40 and abs(c.blue() - accent.blue()) < 40)
check(_accent_px > 150, f"forty items: a badge in the accent colour at the top right ({_accent_px} px)")
corner_one = pm_one.toImage().pixelColor(pm_one.width() - 3, 3)
check(corner_one.alpha() < 40, "one item: no badge")
check(drag.badge_text(41) == "41" and drag.badge_text(250) == "99+", "the badge says the number, at most 99+")
pm_hidpi, _ = drag.drag_pixmap(rows, 2.0)
check(pm_hidpi.width() == pm_many.width() * 2 and pm_hidpi.devicePixelRatio() == 2,
      "sharp on a scaled screen (drawn at the screen's pixel ratio)")

# A photo is dragged as its own picture, as the view shows it; a file without a thumbnail as paper.
class OnePreview:
    def pixmap(self, path: str):
        green = QPixmap(64, 64)
        green.fill(QColor("#00ff00"))
        return green


def greens(picture) -> int:
    image = picture.toImage()
    return sum(image.pixelColor(x, y) == QColor("#00ff00") for x in range(image.width()) for y in range(image.height()))


check(greens(drag.drag_pixmap(rows[:1], 1.0, OnePreview())[0]) > 1000 and greens(pm_one) == 0,
      "a file with a thumbnail is dragged as that picture")

# The dragged data is still every selected file.
data = model.mimeData(rows)
check(len(data.urls()) == 41, f"the drag carries every selected item ({len(data.urls())})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print(f"{passes} passed, {failures} failed.")
sys.exit(1 if failures else 0)
