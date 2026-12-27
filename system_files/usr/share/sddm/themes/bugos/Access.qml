// Remembers what you chose under Accessibility on the sign-in screen, in the home folder of the sddm account. In a file of its own
// that Main.qml loads with a Loader: without it the sign-in screen still works, only it does not remember.
import QtCore

Settings {
    location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/bugos-sign-in.conf"

    function isOn(name, otherwise) { return String(value(name, otherwise)) === "true" }
    function keep(name, on) {
        setValue(name, on)
        sync()
    }
}
