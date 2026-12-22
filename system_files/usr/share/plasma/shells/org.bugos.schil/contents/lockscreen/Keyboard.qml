// Is Caps Lock on? KWin knows; this is KDE's own part for it, in a file of its own that LockScreen.qml loads with a Loader:
// without it the lock screen still works, only without that line.
import QtQuick
import org.kde.plasma.private.keyboardindicator as KeyboardIndicator

QtObject {
    readonly property bool capsLock: caps.locked

    readonly property KeyboardIndicator.KeyState caps: KeyboardIndicator.KeyState { key: Qt.Key_CapsLock }
}
