import QtQuick
import QtQuick.Templates as T

T.ScrollBar {
    id: bar
    implicitWidth: 8
    implicitHeight: 8
    visible: size < 1 && policy !== T.ScrollBar.AlwaysOff
    contentItem: Rectangle {
        id: handle
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        opacity: bar.policy === T.ScrollBar.AsNeeded ? 0 : 1
        states: State {
            name: "active"
            when: bar.policy === T.ScrollBar.AlwaysOn || (bar.active && bar.size < 1)
            PropertyChanges { target: handle; opacity: bar.policy === T.ScrollBar.AsNeeded ? 0.75 : 1 }
        }
        transitions: Transition {
            from: "active"
            SequentialAnimation {
                PauseAnimation { duration: 400 }
                OpacityAnimator { duration: 200; to: 0 }
            }
        }
    }
}
