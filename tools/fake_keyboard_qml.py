"""KDE's two QML parts that know the keyboard on Wayland, for the tests of the sign-in screen and the lock screen: KeyState
(org.kde.plasma.private.keyboardindicator) and KeyboardLayout (org.kde.plasma.workspace.keyboardlayout). The names are those
of Plasma 6.8; what they say comes from the test.

    keyboard = Keyboard(folder)
    keyboard.add_to(view.engine())      before the screen is loaded
    keyboard.press_caps_lock()
    keyboard.set_layouts(["us", "nl"], 1)
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal

KEY_STATE = """import QtQuick
QtObject {
    property int key: 0
    readonly property bool locked: key === Qt.Key_CapsLock && fakeKeyboard.capsLock
}
"""
KEYBOARD_LAYOUT = """import QtQuick
QtObject {
    readonly property int layout: fakeKeyboard.layout
    readonly property var layoutsList: fakeKeyboard.layouts
}
"""
MODULES = {"org.kde.plasma.private.keyboardindicator": ("KeyState", KEY_STATE),
           "org.kde.plasma.workspace.keyboardlayout": ("KeyboardLayout", KEYBOARD_LAYOUT)}


class Keyboard(QObject):
    changed = Signal()

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self._caps, self._layouts, self._layout = False, [], 0
        self.folder = folder
        for module, (name, text) in MODULES.items():
            here = folder.joinpath(*module.split("."))
            here.mkdir(parents=True, exist_ok=True)
            (here / "qmldir").write_text(f"module {module}\n{name} 1.0 {name}.qml\n")
            (here / f"{name}.qml").write_text(text)

    def add_to(self, engine) -> None:
        engine.addImportPath(str(self.folder))
        engine.rootContext().setContextProperty("fakeKeyboard", self)

    capsLock = Property(bool, lambda self: self._caps, notify=changed)
    layout = Property(int, lambda self: self._layout, notify=changed)
    layouts = Property("QVariantList", lambda self: self._layouts, notify=changed)

    def press_caps_lock(self) -> None:
        self._caps = not self._caps
        self.changed.emit()

    def set_layouts(self, names: list[str], current: int = 0) -> None:
        self._layouts = [{"shortName": n, "displayName": "", "longName": n.upper()} for n in names]
        self._layout = current
        self.changed.emit()
