import QtQuick
import QtQuick.Templates as T

T.Popup {
    implicitWidth: contentWidth + leftPadding + rightPadding
    implicitHeight: contentHeight + topPadding + bottomPadding
    enter: Transition { OpacityAnimator { from: 0; to: 1; duration: 100 } }
    exit: Transition { OpacityAnimator { from: 1; to: 0; duration: 100 } }
    background: Rectangle { border.width: 1 }
}
