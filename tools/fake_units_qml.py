"""A stand-in for Kirigami.Units, for the tests of the screens that follow Settings > Accessibility > Animation effects. Kirigami
gives a long animation 200 ms, and 1 ms with the effects off (AnimationDurationFactor=0 in kdeglobals); it follows a change at
once, in the lock screen, in KWin and in the shut-down screen (Kirigami 6.32).

    fake_units_qml.add_to(engine, folder)          before the screen is loaded (a test with a module of its own for
                                                   org.kde.kirigami adds QMLDIR and UNITS to that one)
    fake_units_qml.animations(engine, False)       the effects off
    fake_units_qml.on_the_way(read, start)         the values on the way when something moves or fades
"""

from __future__ import annotations

import time

from PySide6.QtGui import QGuiApplication

QMLDIR = "singleton Units 2.0 Units.qml\n"
UNITS = "pragma Singleton\nimport QtQuick\nQtObject { property int longDuration: 200 }\n"


def add_to(engine, folder) -> None:
    here = folder / "org" / "kde" / "kirigami"
    here.mkdir(parents=True, exist_ok=True)
    (here / "qmldir").write_text("module org.kde.kirigami\n" + QMLDIR)
    (here / "Units.qml").write_text(UNITS)
    engine.addImportPath(str(folder))


def animations(engine, on: bool) -> None:
    engine.singletonInstance("org.kde.kirigami", "Units").setProperty("longDuration", 200 if on else 1)


def on_the_way(read, start, ms: int = 400) -> list:
    """start() makes a value change that read() gives: the values between the first and the last one, so [] when nothing
    moves or fades."""
    first, seen = read(), []
    start()
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QGuiApplication.processEvents()
        seen.append(read())
        time.sleep(0.004)
    return sorted({v for v in seen if v != first and v != seen[-1]})
