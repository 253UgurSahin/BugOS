"""A stand-in for Plasma's D-Bus types in QML (org.kde.plasma.workspace.dbus), for the tests of BugOS's KWin effects. A
SignalWatcher there calls its function dbus<Name> when the signal <Name> comes from its service, path and interface.

    fake_dbus_qml.add_to(engine, folder)      before the effect is loaded
    fake_dbus_qml.about_to_lock(engine)       what KDE's screen locker sends just before the screen locks
"""

from __future__ import annotations

from PySide6.QtCore import Q_ARG, QMetaObject

MODULE = "org.kde.plasma.workspace.dbus"
FILES = {
    "qmldir": f"module {MODULE}\nsingleton Signals 1.0 Signals.qml\nBusType 1.0 BusType.qml\nSignalWatcher 1.0 SignalWatcher.qml\n",
    "BusType.qml": "import QtQml\nQtObject { enum Type { Session, System } }\n",
    "SignalWatcher.qml": """import QtQml
QtObject {
    property bool enabled: true
    property var busType
    property string service
    property string path
    property string iface
    Component.onCompleted: Signals.watchers.push(this)
}
""",
    "Signals.qml": """pragma Singleton
import QtQml
QtObject {
    property var watchers: []
    function send(service, path, iface, name) {
        watchers.filter(w => w.enabled && w.busType === BusType.Session && w.service === service && w.path === path
                        && w.iface === iface && typeof w["dbus" + name] === "function").forEach(w => w["dbus" + name]());
    }
}
""",
}


def add_to(engine, folder) -> None:
    here = folder.joinpath(*MODULE.split("."))
    here.mkdir(parents=True, exist_ok=True)
    for name, text in FILES.items():
        (here / name).write_text(text, encoding="utf-8")
    engine.addImportPath(str(folder))


def about_to_lock(engine) -> None:
    parts = ("org.kde.screensaver", "/ScreenSaver", "org.kde.screensaver", "AboutToLock")
    QMetaObject.invokeMethod(engine.singletonInstance(MODULE, "Signals"), "send", *(Q_ARG("QVariant", p) for p in parts))
