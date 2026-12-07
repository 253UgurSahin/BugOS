/*
    BugOS window switcher (Alt+Tab).

    KWin loads this package when kwinrc says [TabBox] LayoutName=bugos (build_files/style.sh). It shows one card per
    window: a live preview, the app icon and the window title. The card that Alt+Tab is on has a red frame; let go of
    Alt and that window comes to the front. A click on a card does the same; the round button on a card closes that
    window.

    What KWin gives us (org.kde.kwin 3.0):
      TabBoxSwitcher: model, visible, screenGeometry, currentIndex (we read and write it), noModifierGrab.
      model roles: caption, icon, windowId, minimized, closeable; model.activate(index), model.close(index).
      WindowThumbnail: a live picture of the window with id wId.
    If this file fails to load, KWin has no switcher at all, so it only uses modules every KWin has
    (QtQuick, org.kde.kwin, org.kde.plasma.core, org.kde.kirigami). Tested by tools/test_tabbox.py with stand-ins.
*/
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.kwin as KWin
import org.kde.plasma.core as PlasmaCore

KWin.TabBoxSwitcher {
    id: tabBox

    readonly property bool dutch: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return dutch ? nl : en }

    // Colours: the text colour of the colour scheme, and the BugOS red (a lighter red on dark). A property, not a
    // child: TabBoxSwitcher takes exactly one child (its default property 'item' holds one object).
    readonly property SystemPalette colours: SystemPalette { colorGroup: SystemPalette.Active }
    readonly property color ink: colours.windowText
    readonly property bool dark: (colours.window.r * 0.299 + colours.window.g * 0.587 + colours.window.b * 0.114) < 0.5
    readonly property color accent: dark ? "#EA3B4B" : "#DE2F3E"
    function soft(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }

    Instantiator {
        active: tabBox.visible
        delegate: PlasmaCore.Dialog {
            id: dialog
            location: PlasmaCore.Types.Floating
            visible: true
            flags: Qt.Popup | Qt.X11BypassWindowManagerHint
            // Centred: the dialog's own size includes the frame around the cards.
            x: tabBox.screenGeometry.x + Math.round((tabBox.screenGeometry.width - dialog.width) / 2)
            y: tabBox.screenGeometry.y + Math.round((tabBox.screenGeometry.height - dialog.height) / 2)

            mainItem: FocusScope {
                id: content
                objectName: "switcherContent"
                focus: true

                readonly property int cardWidth: 224
                readonly property int cardHeight: 188
                readonly property int maxColumns: Math.max(1, Math.floor(tabBox.screenGeometry.width * 0.9 / cardWidth))
                readonly property int columns: Math.max(1, Math.min(grid.count, maxColumns))
                readonly property int rows: Math.max(1, Math.ceil(grid.count / columns))

                width: grid.count > 0 ? columns * cardWidth : 320
                height: grid.count > 0 ? Math.min(rows * cardHeight, Math.floor(tabBox.screenGeometry.height * 0.7))
                                       : 96

                GridView {
                    id: grid
                    objectName: "switcherGrid"
                    anchors.fill: parent
                    focus: true
                    clip: true
                    model: tabBox.model
                    cellWidth: content.cardWidth
                    cellHeight: content.cardHeight
                    keyNavigationWraps: true
                    boundsBehavior: Flickable.StopAtBounds
                    highlightMoveDuration: 0
                    currentIndex: tabBox.currentIndex
                    onCurrentIndexChanged: tabBox.currentIndex = currentIndex

                    delegate: Item {
                        id: cell
                        objectName: "window-" + index
                        width: grid.cellWidth
                        height: grid.cellHeight

                        readonly property bool current: GridView.isCurrentItem
                        readonly property bool hovered: mouse.containsMouse || closeMouse.containsMouse
                        Accessible.name: model.caption
                        Accessible.role: Accessible.ListItem

                        Rectangle {
                            id: card
                            anchors.fill: parent
                            anchors.margins: 6
                            radius: 14
                            color: cell.current ? tabBox.soft(tabBox.accent, 0.12)
                                                : (cell.hovered ? tabBox.soft(tabBox.ink, 0.06) : "transparent")
                            border.width: 2
                            border.color: cell.current ? tabBox.accent : "transparent"
                        }

                        MouseArea {
                            id: mouse
                            anchors.fill: card
                            hoverEnabled: true
                            onClicked: tabBox.model.activate(index)
                        }

                        // The live preview, as big as fits (KWin keeps the window's shape).
                        Item {
                            id: preview
                            anchors {
                                top: card.top
                                left: card.left
                                right: card.right
                                margins: 10
                            }
                            height: card.height - 52
                            opacity: model.minimized ? 0.55 : 1

                            KWin.WindowThumbnail {
                                anchors.fill: parent
                                wId: windowId
                            }
                        }

                        Row {
                            id: label
                            anchors {
                                left: card.left
                                right: card.right
                                bottom: card.bottom
                                leftMargin: 12
                                rightMargin: 12
                                bottomMargin: 11
                            }
                            spacing: 8
                            height: 22

                            Kirigami.Icon {
                                width: 22
                                height: 22
                                source: model.icon
                            }
                            Text {
                                width: label.width - 30
                                height: 22
                                verticalAlignment: Text.AlignVCenter
                                text: model.caption
                                elide: Text.ElideRight
                                color: tabBox.ink
                                font.pixelSize: 13
                                font.weight: cell.current ? Font.DemiBold : Font.Normal
                                textFormat: Text.PlainText
                            }
                        }

                        // Close this window (only for windows that can be closed).
                        Rectangle {
                            id: closeButton
                            objectName: "close-" + index
                            visible: model.closeable && (cell.hovered || cell.current)
                            width: 28
                            height: 28
                            radius: 14
                            anchors {
                                top: card.top
                                right: card.right
                                margins: 4
                            }
                            color: closeMouse.containsMouse ? tabBox.accent : (tabBox.dark ? "#2F333B" : "#FFFFFF")
                            border.width: closeMouse.containsMouse ? 0 : 1
                            border.color: tabBox.soft(tabBox.ink, 0.15)

                            Kirigami.Icon {
                                anchors.centerIn: parent
                                width: 16
                                height: 16
                                source: "window-close"
                                color: closeMouse.containsMouse ? "#FFFFFF" : tabBox.ink
                                isMask: true
                            }
                            MouseArea {
                                id: closeMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                onClicked: tabBox.model.close(index)
                            }
                            Accessible.name: tabBox.tr("Venster sluiten", "Close window")
                            Accessible.role: Accessible.Button
                        }
                    }
                }

                Text {
                    anchors.centerIn: parent
                    visible: grid.count === 0
                    text: tabBox.tr("Geen open vensters", "No open windows")
                    color: tabBox.ink
                    font.pixelSize: 14
                }

                // Arrow keys move the red frame too (KWin passes them on while the switcher is open).
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Left) {
                        grid.moveCurrentIndexLeft();
                    } else if (event.key === Qt.Key_Right) {
                        grid.moveCurrentIndexRight();
                    } else if (event.key === Qt.Key_Up) {
                        grid.moveCurrentIndexUp();
                    } else if (event.key === Qt.Key_Down) {
                        grid.moveCurrentIndexDown();
                    } else {
                        return;
                    }
                    event.accepted = true;
                }
            }

            onSceneGraphError: () => {
                // Without this KWin would show a dialog about a graphics error; the switcher simply closes.
            }
        }
    }
}
