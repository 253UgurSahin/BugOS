// What KWin knows about the keyboard: Caps Lock and the layout. These are KDE's own parts for it, in a file of their own that
// LockScreen.qml loads with a Loader: without them the lock screen still works, only without the Caps Lock line and with the
// on-screen keyboard in the order QWERTY.
import QtQuick
import org.kde.plasma.private.keyboardindicator as KeyboardIndicator
import org.kde.plasma.workspace.keyboardlayout as Keyboards

QtObject {
    readonly property bool capsLock: caps.locked
    // The short name of the layout you type with: 'us', 'nl'.
    readonly property string layout: {
        const now = layouts.layoutsList[layouts.layout]
        return now ? now.shortName : ""
    }

    readonly property KeyboardIndicator.KeyState caps: KeyboardIndicator.KeyState { key: Qt.Key_CapsLock }
    readonly property Keyboards.KeyboardLayout layouts: Keyboards.KeyboardLayout {}
}
