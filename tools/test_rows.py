#!/usr/bin/env python3
"""Tests of a row in a card (bugos_shell.Rij, bugos_widgets.SchakelRij): a click anywhere on it is for the switch, the list
or the menu on its right, and never for a button that does something at once.

QT_QPA_PLATFORM=offscreen python3 tools/test_rows.py   (needs PySide6)"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PYTHON = Path(__file__).resolve().parent.parent / "system_files/usr/lib/bugos/python"
sys.path.insert(0, str(PYTHON))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget  # noqa: E402

import bugos_settings_onderdelen as parts  # noqa: E402
from bugos_ui import Knop, Rij, Schuif, maak_app  # noqa: E402
from bugos_widgets import SCHUIF_MAAT, DropDown, SchakelRij  # noqa: E402

failures = 0


def check(ok: bool, what: str) -> None:
    global failures
    print(("OK    " if ok else "FAIL  ") + what, flush=True)
    failures += not ok


app = maak_app("Test", "bugos-settings", ["test"])
window = QWidget()
window.resize(700, 700)
page = QVBoxLayout(window)
calls: list[str] = []

switch = parts.schuifje(False, lambda on: calls.append(f"switch {on}"))
off = Schuif(False)
off.setEnabled(False)
choice = DropDown()
choice.addItems(["One", "Two"])
more = parts.meer_knop(lambda: calls.append("menu") or [])
remove = Knop("Remove", "stil")
remove.clicked.connect(lambda: calls.append("remove"))
both = QWidget()
beside = QHBoxLayout(both)
beside.addWidget(Knop("Options", "stil"))
second = parts.schuifje(False, lambda on: calls.append("second"))
beside.addWidget(second)
rows = {name: Rij("bel", name, "Something about it", right) for name, right in (
    ("switch", switch), ("off", off), ("choice", choice), ("more", more), ("remove", remove), ("both", both))}
opens = Rij("bel", "opens", "Something about it", klikbaar=True)
opens.geklikt.connect(lambda: calls.append("opens"))
rows["opens"] = opens
for row in rows.values():
    page.addWidget(row)
card = SchakelRij("Card", "A switch with a line under it", False)
card.omgezet.connect(lambda on: calls.append(f"card {on}"))
page.addWidget(card)
window.show()
QTest.qWait(50)


def click(row: QWidget, double: bool = False) -> list[str]:
    calls.clear()
    spot = QPoint(80, row.height() // 2)
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
    if double:
        QTest.mouseDClick(row, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
    QTest.qWait(40)
    return list(calls)


check(click(rows["switch"]) == ["switch True"] and switch.isChecked(), "a click on the text of a row flips its switch")
check(click(rows["switch"], double=True) == ["switch False"], f"a double click is one click ({calls})")
check(click(rows["off"]) == [] and not off.isChecked(), "a switch that is off limits stays as it is")
click(rows["choice"])
check(choice.view().isVisible(), "a click on the text of a row opens its list")
choice.hidePopup()
QTest.qWait(20)
parts.menu_bij = lambda knop, items: calls.append("shown")
check(click(rows["more"]) == ["menu", "shown"], f"a click on the text of a row opens its menu ({calls})")
check(click(rows["remove"]) == [], "a click on the text never presses a button that does something at once")
check(click(rows["both"]) == [], "two things on the right: a click on the text does nothing")
check(click(opens) == ["opens"], "a row that is a button itself still is one")
check(click(card) == ["card True"] and click(card.schuif) == [], f"a card with a switch: the same ({calls})")

QTest.mouseMove(rows["switch"], QPoint(80, 10))
QTest.qWait(30)
check(rows["switch"].property("rowtarget") == "true", "a row that you can click lights up under the mouse")
check(rows["remove"].row_target() is None and rows["off"].row_target() is None, "the others do not")
check(rows["switch"].accessibleName() == "" and switch.accessibleName() == "switch",
      "a screen reader and the keyboard still have the switch itself, with the name of the row")
check(SCHUIF_MAAT[1] >= 24 and more.sizeHint().height() >= 24, f"what is on the right is at least 24 px high ({SCHUIF_MAAT})")
print("\nAll good." if not failures else f"\n{failures} failure(s).")
os._exit(1 if failures else 0)
