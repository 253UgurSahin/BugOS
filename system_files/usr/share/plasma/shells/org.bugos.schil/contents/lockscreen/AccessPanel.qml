// The switches behind the accessibility button of the sign-in screen and the lock screen: large text, high contrast and the on-screen
// keyboard, and on the sign-in screen the screen reader. This file and OnScreenKeyboard.qml are the same in both (tools/test_lockscreen.py checks that): each has its own folder,
// and must work without the other.
import QtQuick
import QtQuick.Shapes

Rectangle {
    id: panel
    property bool dutch: false
    property bool largeText: false
    property bool contrast: false
    property bool screenKeys: false
    property bool screenReader: false
    property bool offersReader: false   // (the lock screen is read by the screen reader of your own session)
    signal switched(string name, bool on)
    signal closed()

    function tr(nl, en) { return dutch ? nl : en }
    function close() {
        visible = false
        closed()
    }

    // High contrast has the colours of the contrast theme Night sky (bugos_ui.py).
    readonly property color accent: contrast ? "#D6B4FD" : "#DE2F3E"
    readonly property color accentInk: contrast ? "#000000" : "#FFFFFF"
    readonly property color ringColor: contrast ? "#FFEE32" : "#FFFFFF"
    function ink(strength) { return contrast ? "#FFFFFF" : Qt.rgba(1, 1, 1, strength) }

    readonly property var paths: ({
        "largeText": "M2.5 18.5L8 5.5L13.5 18.5M4.4 14H11.6M15.5 18.5L18.5 11.5L21.5 18.5M16.6 16.2H20.4",
        "contrast": "M3.5 12a8.5 8.5 0 1 0 17 0a8.5 8.5 0 1 0-17 0M12 3.5V20.5M12 8H19.5M12 12H20.5M12 16H19.5",
        "screenKeys": "M4.5 6.5h15a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM6.5 10.3h.01M10.2 10.3h.01M13.8 10.3h.01M17.5 10.3h.01M8.5 14h7",
        "screenReader": "M3.5 9.5H7L11.5 5.5v13L7 14.5H3.5zM15 9a4.2 4.2 0 0 1 0 6M17.6 6.4a7.9 7.9 0 0 1 0 11.2"
    })

    visible: false
    height: column.implicitHeight + 12
    radius: 14
    color: contrast ? "#000000" : "#1E2027"
    border.width: 1
    border.color: contrast ? "#A6A6A6" : Qt.rgba(1, 1, 1, 0.12)
    Accessible.role: Accessible.Grouping
    Accessible.name: tr("Toegankelijkheid", "Accessibility")
    Keys.onEscapePressed: close()
    onVisibleChanged: if (visible && rows.count) rows.itemAt(0).forceActiveFocus()
    MouseArea { anchors.fill: parent; Accessible.ignored: true }   // (a click between two switches stays here)

    Column {
        id: column
        x: 6
        y: 6
        width: parent.width - 12
        spacing: 2
        Row {
            height: 36
            leftPadding: 14
            spacing: 8
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: panel.tr("Toegankelijkheid", "Accessibility")
                textFormat: Text.PlainText
                color: "white"
                font.pixelSize: 15
                font.weight: Font.DemiBold
            }
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: beta.implicitWidth + 14
                height: 20
                radius: 10
                color: "transparent"
                border.width: 1
                border.color: panel.ink(0.5)
                Text { id: beta; anchors.centerIn: parent; text: panel.tr("Bèta", "Beta"); color: panel.ink(0.85); font.pixelSize: 12 }
            }
        }
        Repeater {
            id: rows
            model: [
                { name: "largeText", words: panel.tr("Grote tekst", "Large text") },
                { name: "contrast", words: panel.tr("Hoog contrast", "High contrast") },
                { name: "screenKeys", words: panel.tr("Schermtoetsenbord", "On-screen keyboard") }
            ].concat(panel.offersReader ? [{ name: "screenReader", words: panel.tr("Schermlezer", "Screen reader") }] : [])
            delegate: Rectangle {
                id: option
                required property int index
                required property var modelData
                readonly property bool on: panel[modelData.name]
                Component.onCompleted: objectName = "access-" + modelData.name
                // The keyboard comes up behind this panel, so the panel goes, and you can type at once.
                function toggle() {
                    panel.switched(modelData.name, !on)
                    if (modelData.name === "screenKeys" && on)
                        panel.close()
                }
                function go(step) { rows.itemAt((index + step + rows.count) % rows.count).forceActiveFocus() }
                width: column.width
                height: 44
                radius: 10
                color: !mouse.containsMouse ? "transparent" : panel.contrast ? "#262626" : Qt.rgba(1, 1, 1, 0.10)
                border.width: !activeFocus ? 0 : panel.contrast ? 3 : 2
                border.color: panel.ringColor
                activeFocusOnTab: true
                Accessible.role: Accessible.CheckBox
                Accessible.name: modelData.words
                Accessible.checkable: true
                Accessible.checked: on
                Accessible.onPressAction: toggle()
                Accessible.onToggleAction: toggle()
                Keys.onSpacePressed: toggle()
                Keys.onReturnPressed: toggle()
                Keys.onEnterPressed: toggle()
                Keys.onUpPressed: go(-1)
                Keys.onDownPressed: go(1)
                Shape {
                    id: icon
                    x: 14
                    anchors.verticalCenter: parent.verticalCenter
                    width: 24
                    height: 24
                    scale: 20 / 24
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: panel.ink(0.8)
                        strokeWidth: 2
                        fillColor: "transparent"
                        capStyle: ShapePath.RoundCap
                        joinStyle: ShapePath.RoundJoin
                        PathSvg { path: panel.paths[option.modelData.name] }
                    }
                }
                Text {
                    anchors.left: icon.right
                    anchors.leftMargin: 10
                    anchors.right: slide.left
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: option.modelData.words
                    textFormat: Text.PlainText
                    color: "white"
                    font.pixelSize: 15
                    elide: Text.ElideRight
                }
                Rectangle {
                    id: slide
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    width: 40; height: 22; radius: 11
                    color: option.on ? panel.accent : "transparent"
                    border.width: option.on ? 0 : 2
                    border.color: panel.ink(0.6)
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        x: option.on ? parent.width - width - 4 : 4
                        width: 14; height: 14; radius: 7
                        color: option.on ? panel.accentInk : panel.ink(0.8)
                    }
                }
                MouseArea { id: mouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: option.toggle() }
            }
        }
    }
}
