// Settings > Accessibility > Animation effects: KDE's Kirigami knows it (AnimationDurationFactor) and follows a change. In a
// file of its own that LockScreen.qml loads with a Loader: without it the lock screen still works, with the usual times.
import QtQuick
import org.kde.kirigami as Kirigami

QtObject {
    readonly property real factor: Kirigami.Units.longDuration / 200   // 200 ms as usual, 1 ms with the effects off
}
