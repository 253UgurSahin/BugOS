// Snap layouts: the halves and quarters of the screen as small pictures, under the maximize button of a window, like
// Windows 11. The KWin script bugos_snaplayouts asks for it (schil.snapLayoutsAsked) and gets the choice back
// (schil.snapChosen): the name of a part of the screen, or "" for nothing.
//
// Opened by the pointer the window keeps the keyboard, and the panel goes away when the pointer does. Opened with
// Meta+Z it has the keyboard itself: arrows, Enter, Escape or the number of a part.
import QtQuick
import QtQuick.Window

LaagVenster {
    id: panel
    objectName: "snapLayouts"
    required property var r              // the root of Shell.qml: colours, texts, letter size
    property bool byPointer: false
    property bool asked: false           // the script waits for an answer
    property int chosen: -1              // the marked part (index in 'parts')
    property string current: ""          // the part where the window is now
    property bool wasActive: false
    property point wanted: Qt.point(0, 0)

    readonly property var parts: [
        { id: "left", at: [0, 0, 0.5, 1], name: r.tr("Linkerhelft", "Left half"), layout: 0 },
        { id: "right", at: [0.5, 0, 0.5, 1], name: r.tr("Rechterhelft", "Right half"), layout: 0 },
        { id: "top", at: [0, 0, 1, 0.5], name: r.tr("Bovenste helft", "Top half"), layout: 1 },
        { id: "bottom", at: [0, 0.5, 1, 0.5], name: r.tr("Onderste helft", "Bottom half"), layout: 1 },
        { id: "top-left", at: [0, 0, 0.5, 0.5], name: r.tr("Linksboven", "Top left"), layout: 2 },
        { id: "top-right", at: [0.5, 0, 0.5, 0.5], name: r.tr("Rechtsboven", "Top right"), layout: 2 },
        { id: "bottom-left", at: [0, 0.5, 0.5, 0.5], name: r.tr("Linksonder", "Bottom left"), layout: 2 },
        { id: "bottom-right", at: [0.5, 0.5, 0.5, 0.5], name: r.tr("Rechtsonder", "Bottom right"), layout: 2 }
    ]
    readonly property int layoutWidth: 120
    readonly property int layoutHeight: 76

    soort: byPointer ? "preview" : "menu"
    openAnimation: true
    openOrigin: Item.Top
    width: 3 * layoutWidth + 2 * 12 + 2 * 14
    height: column.implicitHeight + 2 * 14

    function ask(request) {
        let q = {}
        try {
            q = JSON.parse(request)
        } catch (e) {
            console.warn("snap layouts: not understood:", request)
        }
        close("")   // an earlier one that was still open
        const there = Array.from(Qt.application.screens).find(s => s.name === q.screen)
        if (!there) {
            asked = true
            answer("")
            return
        }
        screen = there
        byPointer = q.pointer === true
        current = String(q.current || "")
        chosen = byPointer ? -1 : 0
        wasActive = false
        asked = true
        wanted = Qt.point(Number(q.x) || 0, Number(q.y) || 0)
        // Under the pointer in the middle; at the end of a title bar with its right side.
        const px = byPointer ? wanted.x - width / 2 : wanted.x - width - 8
        schil.plaats(panel, Math.round(Math.max(8, Math.min(px, there.width - width - 8))),
                     Math.round(Math.max(8, Math.min(wanted.y + 4, there.height - height - 8))))
        hover.entered = false
        visible = true
        if (byPointer) {
            away.interval = 2500   // time to come here from the button
            away.restart()
        } else {
            requestActivate()
            keys.forceActiveFocus()
            tooLong.restart()
        }
    }
    function answer(name) {
        if (!asked)
            return
        asked = false
        schil.snapChosen(name)
    }
    function close(name) {
        away.stop()
        tooLong.stop()
        visible = false
        answer(name)
    }
    function move(step) { chosen = (chosen + step + parts.length) % parts.length }

    onCloseRequested: close("")
    onActiveChanged: {
        if (active)
            wasActive = true
        else if (wasActive && visible)
            close("")
    }

    Timer { id: away; onTriggered: panel.close("") }
    // The question of the script ends after 25 seconds (D-Bus); a choice after that would do nothing.
    Timer { id: tooLong; interval: 20000; onTriggered: panel.close("") }

    Rectangle {
        anchors.fill: parent
        radius: 12
        color: panel.r.o.surface
        border.width: 1
        border.color: panel.r.o.rand

        HoverHandler {
            id: hover
            property bool entered: false
            onHoveredChanged: {
                if (!panel.byPointer || !panel.visible)
                    return
                if (hovered) {
                    entered = true
                    away.stop()
                    tooLong.restart()
                } else if (entered) {
                    panel.chosen = -1
                    away.interval = 400
                    away.restart()
                }
            }
        }

        Item {
            id: keys
            focus: true
            Accessible.role: Accessible.PopupMenu
            Accessible.name: panel.r.tr("Indelingen", "Snap layouts")
            Keys.onPressed: event => {
                const number = event.key - Qt.Key_1
                if (event.key === Qt.Key_Escape)
                    panel.close("")
                else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space)
                    panel.close(panel.chosen >= 0 ? panel.parts[panel.chosen].id : "")
                else if (event.key === Qt.Key_Right || event.key === Qt.Key_Down || event.key === Qt.Key_Tab)
                    panel.move(1)
                else if (event.key === Qt.Key_Left || event.key === Qt.Key_Up || event.key === Qt.Key_Backtab)
                    panel.move(-1)
                else if (number >= 0 && number < panel.parts.length)
                    panel.close(panel.parts[number].id)
                else
                    return
                event.accepted = true
            }
        }

        Column {
            id: column
            x: 14; y: 14
            spacing: 10
            Row {
                spacing: 12
                Repeater {
                    model: 3
                    delegate: Item {
                        id: layout
                        required property int index
                        width: panel.layoutWidth
                        height: panel.layoutHeight
                        Repeater {
                            model: panel.parts.map((p, i) => Object.assign({ number: i }, p)).filter(p => p.layout === layout.index)
                            delegate: Rectangle {
                                id: part
                                required property var modelData
                                readonly property bool marked: panel.chosen === modelData.number
                                objectName: "snap-" + modelData.id
                                x: modelData.at[0] * layout.width + (modelData.at[0] > 0 ? 2 : 0)
                                y: modelData.at[1] * layout.height + (modelData.at[1] > 0 ? 2 : 0)
                                width: modelData.at[2] * layout.width - (modelData.at[2] < 1 ? 2 : 0)
                                height: modelData.at[3] * layout.height - (modelData.at[3] < 1 ? 2 : 0)
                                radius: 6
                                color: marked ? panel.r.o.accent : panel.r.o.knopHover
                                border.width: marked || panel.current === modelData.id ? 2 : 1
                                border.color: marked || panel.current === modelData.id ? panel.r.o.accent : panel.r.o.randSterk
                                Accessible.role: Accessible.MenuItem
                                Accessible.name: modelData.name
                                Accessible.focused: marked
                                Accessible.onPressAction: panel.close(modelData.id)
                                Text {
                                    anchors.centerIn: parent
                                    visible: !panel.byPointer
                                    text: part.modelData.number + 1
                                    textFormat: Text.PlainText
                                    color: part.marked ? panel.r.o.accentTekst : panel.r.o.tekst
                                    font.pixelSize: Math.round(13 * panel.r.schaal)
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    onEntered: panel.chosen = part.modelData.number
                                    onClicked: panel.close(part.modelData.id)
                                }
                            }
                        }
                    }
                }
            }
            Text {
                objectName: "snapName"
                width: panel.width - 28
                horizontalAlignment: Text.AlignHCenter
                textFormat: Text.PlainText
                text: panel.chosen >= 0 ? panel.parts[panel.chosen].name : panel.r.tr("Kies een plek", "Choose a place")
                color: panel.r.o.tekst2
                elide: Text.ElideRight
                font.pixelSize: Math.round(13 * panel.r.schaal)
            }
        }
    }
}
