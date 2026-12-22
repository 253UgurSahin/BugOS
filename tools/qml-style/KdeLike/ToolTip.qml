import QtQuick
import QtQuick.Templates as T

T.ToolTip {
    id: tip
    x: parent ? (parent.width - implicitWidth) / 2 : 0
    y: -implicitHeight - 4
    implicitWidth: contentWidth + leftPadding + rightPadding
    implicitHeight: contentHeight + topPadding + bottomPadding
    padding: 6
    enter: Transition { OpacityAnimator { from: 0; to: 1; duration: 100 } }
    exit: Transition { OpacityAnimator { from: 1; to: 0; duration: 100 } }
    contentItem: Text { text: tip.text }
    background: Rectangle { border.width: 1 }
}
