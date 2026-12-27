// Remembers what you chose under Accessibility on the lock screen: yours, not of everyone on this computer. In a file of its own
// that LockScreen.qml loads with a Loader: without it the lock screen still works, only it does not remember.
import QtCore
import QtQuick

QtObject {
    // (No properties in the two Settings: those would be written by themselves, also when you chose nothing.)
    readonly property Settings chosen: Settings {
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/bugos/lock-screen.conf"
    }
    readonly property Settings desktop: Settings {   // only read
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/kdeglobals"
    }

    // Until you choose here: high contrast when your desktop has a contrast theme (Settings > Accessibility).
    // (A function: a binding would read it before the location is set.)
    function contrastTheme() { return String(desktop.value("ColorScheme", "")).startsWith("BugOSContrast") }

    function isOn(name, otherwise) { return String(chosen.value(name, otherwise)) === "true" }
    function keep(name, on) {
        chosen.setValue(name, on)
        chosen.sync()
    }
}
