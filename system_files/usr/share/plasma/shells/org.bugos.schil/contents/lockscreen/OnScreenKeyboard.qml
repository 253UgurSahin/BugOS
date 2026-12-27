// The on-screen keyboard of the sign-in screen. It puts the character on the key in the field itself, so what you see is what you get,
// whatever the layout of the real keyboard. Its letters are in the order of that layout (QWERTY, AZERTY or QWERTZ).
import QtQuick
import QtQuick.Shapes

Rectangle {
    id: board
    property bool dutch: false
    property bool contrast: false
    property string layout: ""       // 'nl', 'fr': the layout of the real keyboard
    property color accent: "#DE2F3E"
    property color accentInk: "white"
    property real room: 1000         // the height there is for it
    signal typed(string text)
    signal erase()
    signal enter()

    function tr(nl, en) { return dutch ? nl : en }

    property string page: "letters"  // letters, symbols or accents
    property int shift: 0            // 0 off, 1 for one letter, 2 until you press it again
    onVisibleChanged: { page = "letters"; shift = 0 }

    readonly property var letters: ["fr", "be"].indexOf(layout.toLowerCase()) >= 0 ? ["azertyuiop", "qsdfghjklm", "wxcvbn"]
        : ["de", "at", "ch", "cz", "sk", "hu", "si", "hr"].indexOf(layout.toLowerCase()) >= 0 ? ["qwertzuiop", "asdfghjkl", "yxcvbnm"]
        : ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
    // Every character of a US keyboard is on the first two pages.
    readonly property var rows: page === "symbols" ? ["1234567890", "!@#$%^&*()", "-_=+[]{}\\|", ";:'\",.<>/?", "`~€£§°"]
        : page === "accents" ? ["1234567890", "áàâäãåæçé", "èêëíìîïñó", "òôöõøœúù", "ûüýÿß"]
        : ["1234567890"].concat(letters)
    readonly property int lines: 5   // (the letters: four rows and the one with the space bar; the other pages have it in their last row)
    readonly property real gap: 5
    readonly property real keyHeight: Math.max(28, Math.min(46, (room - 16) / lines - gap))
    readonly property real keyWidth: (width - 16 - 9 * gap) / 10

    height: lines * (keyHeight + gap) - gap + 16
    radius: 14
    color: contrast ? "#000000" : "#1E2027"
    border.width: 1
    border.color: contrast ? "#A6A6A6" : Qt.rgba(1, 1, 1, 0.12)
    Accessible.role: Accessible.Grouping
    Accessible.name: tr("Schermtoetsenbord", "On-screen keyboard")
    MouseArea { anchors.fill: parent; Accessible.ignored: true }   // (a click between two keys stays here)

    function put(text) {
        typed(page !== "symbols" && shift > 0 && text !== "ß" ? text.toUpperCase() : text)
        if (shift === 1)
            shift = 0
    }

    // (Not 'Key': PySide takes that for its own Qt.Key, and the test crashes on Python 3.12.)
    component KeyCap: Rectangle {
        id: key
        property string words
        property string icon: ""     // a path in a field of 24 x 24, in place of the words
        property string name: words
        property real wide: 1
        property bool lit: false
        property bool main: false
        property bool repeats: false
        signal pressed()
        width: wide * board.keyWidth + (wide - 1) * board.gap
        height: board.keyHeight
        radius: 8
        readonly property color ink: main || lit && board.contrast ? board.accentInk : "white"
        color: main ? (area.pressed ? Qt.darker(board.accent, 1.2) : board.accent)
            : board.contrast ? (lit ? board.accent : area.pressed ? "#4A4A4A" : area.containsMouse ? "#262626" : "#000000")
            : Qt.rgba(1, 1, 1, area.pressed ? 0.34 : lit ? 0.3 : area.containsMouse ? 0.2 : 0.11)
        border.width: board.contrast ? 1 : 0
        border.color: "#A6A6A6"
        Accessible.role: Accessible.Button
        Accessible.name: name
        Accessible.onPressAction: pressed()
        Text {
            anchors.centerIn: parent
            visible: key.icon === ""
            text: key.words
            textFormat: Text.PlainText
            color: key.ink
            font.pixelSize: key.words.length > 1 ? 14 : 18
        }
        Shape {
            anchors.centerIn: parent
            visible: key.icon !== ""
            width: 24
            height: 24
            scale: 20 / 24
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: key.ink
                strokeWidth: 2
                fillColor: board.shift === 2 && key.lit ? key.ink : "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: key.icon }
            }
        }
        // On the press, as every on-screen keyboard: a finger that slides a little still types.
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onPressed: { key.pressed(); again.first = true; if (key.repeats) again.restart() }
            onReleased: again.stop()
            onCanceled: again.stop()
        }
        Timer {
            id: again
            property bool first: true
            interval: first ? 450 : 60
            repeat: true
            onTriggered: { first = false; key.pressed() }
        }
    }

    component ShiftKey: KeyCap {
        objectName: "key-shift"
        icon: "M12 4L4.5 12H8.5V19h7v-7h4z"
        lit: board.shift > 0
        name: board.shift === 2 ? board.tr("Shift, vast", "Shift, locked") : "Shift"
        Accessible.checkable: true
        Accessible.checked: lit
        onPressed: board.shift = (board.shift + 1) % 3
    }
    component EraseKey: KeyCap {
        objectName: "key-erase"
        icon: "M9 5.5h10a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H9L3 12zM11.5 9.5l5 5M16.5 9.5l-5 5"
        name: "Backspace"
        repeats: true
        onPressed: board.erase()
    }
    component EnterKey: KeyCap {
        objectName: "key-enter"
        main: true
        icon: "M19.5 6v5a2 2 0 0 1-2 2H5M9.5 8.5L5 13l4.5 4.5"
        name: "Enter"
        onPressed: board.enter()
    }

    Column {
        anchors.centerIn: parent
        spacing: board.gap
        Repeater {
            model: board.rows
            delegate: Row {
                id: line
                required property int index
                required property string modelData
                readonly property bool last: index === board.rows.length - 1
                readonly property bool onLetters: board.page === "letters"
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: board.gap
                ShiftKey { visible: line.last && board.page !== "symbols"; wide: line.onLetters ? 1.5 : 1 }
                Repeater {
                    model: line.modelData.split("")
                    delegate: KeyCap {
                        required property string modelData
                        Component.onCompleted: objectName = "key-" + modelData
                        words: board.page !== "symbols" && board.shift > 0 && modelData !== "ß" ? modelData.toUpperCase() : modelData
                        onPressed: board.put(modelData)
                    }
                }
                EraseKey { visible: line.last; wide: line.onLetters ? 1.5 : 1 }
                // The other pages have no row for the space bar: they go back to the letters from here.
                KeyCap {
                    visible: line.last && !line.onLetters
                    objectName: "key-abc"
                    words: "abc"
                    wide: 1.5
                    name: board.tr("Letters", "Letters")
                    onPressed: board.page = "letters"
                }
                EnterKey { visible: line.last && !line.onLetters; wide: 1.4 }
            }
        }
        Row {
            visible: board.page === "letters"
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: board.gap
            KeyCap {
                objectName: "key-symbols"
                words: "!#1"
                wide: 1.5
                name: board.tr("Leestekens", "Symbols")
                onPressed: { board.page = "symbols"; board.shift = 0 }
            }
            KeyCap {
                objectName: "key-accents"
                words: "éü"
                wide: 1.5
                name: board.tr("Letters met accenten", "Accented letters")
                onPressed: board.page = "accents"
            }
            KeyCap {
                objectName: "key-space"
                words: board.tr("Spatie", "Space")
                wide: 5
                onPressed: board.put(" ")
            }
            EnterKey { wide: 2 }
        }
    }
}
