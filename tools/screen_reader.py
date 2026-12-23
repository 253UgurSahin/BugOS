"""Hear in a test what a program tells the screen reader.

Qt sends most of it itself (the row of a list that gets the focus, for one), and that never passes through Python: a test
that puts its own function in place of QAccessible.updateAccessibility misses it. Here a test listens where the
accessibility bus listens, so every event comes by. Used by the tests; it is no test itself.
"""

from __future__ import annotations

import ctypes
from contextlib import contextmanager

import shiboken6
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QAccessibleEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QListWidget


@contextmanager
def heard():
    """A list that fills while the block runs, with the kind and the name of each event: ("Focus", "Sound"), and the text of
    an announcement: ("Announcement", "Saved.")."""
    events: list[tuple[str, str]] = []

    def on_event(address: int) -> None:
        event = shiboken6.wrapInstance(address, QAccessibleEvent)
        if event.type() == QAccessible.Event.Announcement:
            events.append(("Announcement", shiboken6.wrapInstance(address, QAccessibleAnnouncementEvent).message()))
            return
        about = event.accessibleInterface()
        events.append((event.type().name, about.text(QAccessible.Text.Name) if about else ""))

    handler = ctypes.CFUNCTYPE(None, ctypes.c_void_p)(on_event)
    # QAccessible::installUpdateHandler(void (*)(QAccessibleEvent *)): PySide has no name for it.
    install = ctypes.CDLL("libQt6Gui.so.6")._ZN11QAccessible20installUpdateHandlerEPFvP16QAccessibleEventE
    install.argtypes, install.restype = [ctypes.c_void_p], ctypes.c_void_p
    before, active = install(ctypes.cast(handler, ctypes.c_void_p)), QAccessible.isActive()
    QAccessible.setActive(True)
    try:
        yield events
    finally:
        QAccessible.setActive(active)
        install(before)


def wrong_rows(rows: QListWidget, *keys) -> list[str]:
    """Walk through a list with these keys. Says after which steps the screen reader did not hear the row you are on, or
    heard another one as well; an empty list when all is right."""
    rows.window().activateWindow()
    rows.setFocus()
    QApplication.processEvents()
    wrong = [] if rows.hasFocus() else ["the list has no focus"]
    with heard() as events:
        for key in keys:
            events.clear()
            was = rows.currentRow()
            QTest.keyClick(rows, key)
            QApplication.processEvents()
            on = rows.currentItem().text()
            names = [name for kind, name in events if kind in ("Focus", "SelectionAdd")]
            if rows.currentRow() == was or set(names) != {on}:
                wrong.append(f"{was} > {on}: {names}")
    return wrong


def list_labels(box: QComboBox) -> list[str]:
    """What the screen reader hears that a drop-down list is for: the names of the labels that belong to it. On Linux Qt gives the
    value of a list as its name ("A4"), whatever setAccessibleName said, and leaves the rest to those labels (B689)."""
    about = QAccessible.queryAccessibleInterface(box)
    return [label.text(QAccessible.Text.Name) for label, _kind in about.relations(QAccessible.RelationFlag.Label)]
