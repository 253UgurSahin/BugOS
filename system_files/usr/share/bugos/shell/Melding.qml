// One notification (docs/BRAND.md, December 2026, design "A").
//
// As a pop-up (bottom right): a card with a header line (app · time, and a close button), the app's icon on a soft red
// tile, the title and the text, and the app's buttons as a bar along the bottom, equally wide.
// In the notification centre (compact): a soft tile with the title, the time on the right, the text and small buttons;
// the first notification of an app also shows the app's name above it (groepKop), with a button that clears that app.
// Clicking the card itself is the app's 'default' action (when it has one), otherwise it closes.
// With the keyboard, in the notification centre (B203): the card has the focus; Enter is a click on it, Delete closes it, and
// Tab goes to its buttons. activeFocusOnTab is on for the card you are at (Shell.qml), so the others are not in the way.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: kaart
    property var melding: ({})
    property var o
    property bool toonTijd: false   // in the notification centre: when it came
    property bool compact: false    // in the notification centre
    property bool groepKop: false   // compact: the first of its app, with the app's name above it
    property var tr: (nl, en) => en
    property real schaal: 1         // the letter size (Shell.qml)
    signal dicht()
    signal actie(string sleutel)
    signal groepDicht()             // compact: the X next to the app's name

    readonly property var knoppen: melding.knoppen || []
    readonly property string icoon: melding.icoon || ""   // a name or a path from the app: encoded in the image:// URL
    // A picture rather than an icon: an image the app sent with it (melding:<n>: who wrote the message), or a picture file it named
    // in the image-path hint (the Snipping Tool's screenshot). It fills the tile and keeps its own colours.
    readonly property bool picture: icoon.startsWith("melding:") || /^\/.+\.(png|jpe?g|webp|bmp)$/i.test(icoon)
    readonly property string kleur: String(o.tekst).slice(-6)
    readonly property string kleur2: String(o.tekst2).slice(-6)
    function activate() {
        if (melding.standaard)
            actie("default")
        else
            dicht()
    }
    Keys.onReturnPressed: activate()
    Keys.onEnterPressed: activate()
    Keys.onSpacePressed: activate()
    Keys.onDeletePressed: dicht()

    implicitHeight: compact ? (groepKop ? kopRij.height + 6 : 0) + tegel.height : kaartKolom.implicitHeight
    radius: compact ? 0 : o.rGroot - 2
    color: compact ? "transparent" : o.surface
    border.width: compact ? 0 : 1
    border.color: melding.dringend ? o.accent : o.rand
    clip: !compact
    Accessible.role: Accessible.AlertMessage
    Accessible.name: spoken
    // What a screen reader says: the text without the markup it has for the eye (MeldingRegels::veiligeOpmaak).
    readonly property string spoken: (melding.kop || "") + ". " + (melding.tekst || "").replace(/<br>/g, "\n").replace(/<[^>]*>/g, "")
        .replace(/&nbsp;/g, " ").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, "\"").replace(/&amp;/g, "&")

    // A button on a card: with the mouse, with Enter or space, and with a screen reader.
    component CardButton: Rectangle {
        id: cardButton
        property string uitleg: ""
        readonly property alias hovered: buttonMouse.containsMouse
        signal geklikt()
        activeFocusOnTab: kaart.activeFocusOnTab || activeFocus
        Accessible.role: Accessible.Button
        Accessible.name: uitleg
        Accessible.onPressAction: geklikt()
        Keys.onReturnPressed: geklikt()
        Keys.onEnterPressed: geklikt()
        Keys.onSpacePressed: geklikt()
        MouseArea { id: buttonMouse; anchors.fill: parent; hoverEnabled: true; onClicked: cardButton.geklikt() }
    }

    // A close button: a small round button with a cross.
    component Kruisje: CardButton {
        id: kruis
        uitleg: kaart.tr("Sluiten", "Close")
        width: 24; height: 24; radius: 12
        color: hovered ? kaart.o.knopHover : "transparent"
        border.width: activeFocus ? 2 : 0
        border.color: kaart.o.accent
        // Two thin drawn lines, not the "✕" glyph: in Inter that looked like the letter x.
        Repeater {
            model: [45, -45]
            Rectangle {
                required property int modelData
                anchors.centerIn: parent
                width: 10; height: 1.5; radius: 0.75
                antialiasing: true
                rotation: modelData
                color: kruis.hovered ? kaart.o.tekst : kaart.o.tekst2
            }
        }
    }

    // ------------------------------------------------------------------------------------------------- pop-up
    MouseArea {
        anchors.fill: parent
        enabled: !kaart.compact
        onClicked: kaart.activate()
    }

    ColumnLayout {
        id: kaartKolom
        visible: !kaart.compact
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: 0

        // Header: the app and when, and the close button.
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 8
            Layout.topMargin: 8
            spacing: 6
            Text {
                Layout.fillWidth: true
                text: [kaart.melding.app || "", kaart.toonTijd ? (kaart.melding.tijd || "") : kaart.tr("nu", "now")]
                      .filter(x => x !== "").join(" · ")
                color: kaart.o.tekst2
                font.pixelSize: Math.round(12 * kaart.schaal)
                elide: Text.ElideRight
                textFormat: Text.PlainText
            }
            Kruisje { onGeklikt: kaart.dicht() }
        }

        // The icon on a soft red tile, the title and the text.
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.topMargin: 6
            Layout.bottomMargin: 14
            spacing: 12
            Rectangle {
                Layout.alignment: Qt.AlignTop
                visible: kaart.icoon !== ""
                implicitWidth: 40; implicitHeight: 40
                radius: 10
                color: kaart.o.accentZacht
                Image {
                    id: tileImage
                    anchors.centerIn: parent
                    // A picture (melding:<n>, an image-path) fills the tile; an icon sits in it, a line icon in red.
                    readonly property bool plaatje: kaart.picture && unreadable !== kaart.icoon
                    // A picture file can be a screenshot of a large screen: read as a photo, in the background.
                    readonly property bool file: plaatje && kaart.icoon.startsWith("/")
                    property string unreadable: ""   // the file that is gone, or no picture after all: a picture icon instead
                    width: plaatje ? 40 : 26; height: width
                    sourceSize.width: width * 2; sourceSize.height: height * 2
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: file
                    source: kaart.icoon === "" ? "" : file ? "image://photo/" + encodeURIComponent(kaart.icoon)
                            : "image://icon/" + encodeURIComponent(kaart.picture && !plaatje ? "image-x-generic" : kaart.icoon)
                              + (plaatje ? "" : "?kleur=" + String(kaart.o.accent).slice(-6))
                    onStatusChanged: if (status === Image.Error && file) unreadable = kaart.icoon
                }
                // A picture gets the round corners of the tile: a line in the colour of the card goes around it and covers its
                // corners. (No mask effect: it draws nothing without a graphics card, and is work for one on every card.)
                Rectangle {
                    visible: tileImage.plaatje
                    anchors.fill: parent
                    anchors.margins: -border.width
                    radius: parent.radius + border.width
                    color: "transparent"
                    border.width: 5   // the corner of the picture is 4.2 px outside a round corner of 10
                    border.color: kaart.color
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    text: kaart.melding.kop || ""
                    color: kaart.o.tekst
                    font.pixelSize: Math.round(14 * kaart.schaal)
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                Text {
                    Layout.fillWidth: true
                    text: kaart.melding.tekst || ""
                    visible: text !== ""
                    color: kaart.o.tekst2
                    font.pixelSize: Math.round(13 * kaart.schaal)
                    wrapMode: Text.Wrap
                    maximumLineCount: 5
                    elide: Text.ElideRight
                    // The specification allows a little markup (<b>, <i>, <a>); StyledText shows only that kind, no
                    // images from the internet or other HTML.
                    textFormat: Text.StyledText
                }
            }
        }

        // The app's buttons: a bar along the bottom, equally wide, with thin lines between them.
        Rectangle {
            Layout.fillWidth: true
            visible: kaart.knoppen.length > 0
            implicitHeight: 1
            color: kaart.o.rand
        }
        Row {
            id: knoppenBalk
            Layout.fillWidth: true
            visible: kaart.knoppen.length > 0
            height: Math.round(40 * kaart.schaal)
            Repeater {
                model: kaart.knoppen
                CardButton {
                    required property var modelData
                    required property int index
                    width: knoppenBalk.width / Math.max(1, kaart.knoppen.length)
                    height: knoppenBalk.height
                    color: hovered ? kaart.o.vlakHover : "transparent"
                    uitleg: modelData.tekst
                    onGeklikt: kaart.actie(modelData.sleutel)
                    Rectangle { visible: index > 0; width: 1; height: parent.height; color: kaart.o.rand }
                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 16
                        horizontalAlignment: Text.AlignHCenter
                        text: modelData.tekst
                        color: index === 0 ? kaart.o.tekst : kaart.o.tekst2
                        font.pixelSize: Math.round(13 * kaart.schaal)
                        font.weight: index === 0 ? Font.DemiBold : Font.Normal
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------- notification centre
    RowLayout {
        id: kopRij
        visible: kaart.compact && kaart.groepKop
        anchors.left: parent.left
        anchors.right: parent.right
        height: Math.round(24 * kaart.schaal)
        spacing: 7
        Image {
            // The icon of the app. A picture is of that one message.
            readonly property string icon: kaart.picture ? kaart.melding.appIcon || "" : kaart.icoon
            Layout.leftMargin: 2
            visible: icon !== ""
            Layout.preferredWidth: 16; Layout.preferredHeight: 16
            sourceSize.width: 16; sourceSize.height: 16
            source: visible ? "image://icon/" + encodeURIComponent(icon) + "?kleur=" + kaart.kleur2 : ""
        }
        Text {
            Layout.fillWidth: true
            text: kaart.melding.app || kaart.tr("Overig", "Other")
            color: kaart.o.tekst2
            font.pixelSize: Math.round(12 * kaart.schaal)
            font.weight: Font.DemiBold
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
        Kruisje { uitleg: kaart.tr("Meldingen van deze app wissen", "Clear this app's notifications"); onGeklikt: kaart.groepDicht() }
    }

    Rectangle {
        id: tegel
        visible: kaart.compact
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: tegelKolom.implicitHeight + 20
        radius: 10
        color: tegelMuis.containsMouse ? kaart.o.knopHover : kaart.o.knop
        border.width: kaart.activeFocus ? 2 : (kaart.melding.dringend ? 1 : 0)
        border.color: kaart.o.accent
        MouseArea {
            id: tegelMuis
            anchors.fill: parent
            hoverEnabled: true
            Accessible.role: Accessible.Button
            Accessible.name: kaart.spoken
            Accessible.onPressAction: kaart.activate()
            onClicked: kaart.activate()
        }
        ColumnLayout {
            id: tegelKolom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 10
            anchors.leftMargin: 12
            spacing: 2
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: kaart.melding.kop || ""
                    color: kaart.o.tekst
                    font.pixelSize: Math.round(13 * kaart.schaal)
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                Text {
                    text: kaart.melding.tijd || ""
                    visible: text !== ""
                    color: kaart.o.tekst2
                    font.pixelSize: Math.round(12 * kaart.schaal)
                    textFormat: Text.PlainText
                }
                Kruisje { onGeklikt: kaart.dicht() }
            }
            Text {
                Layout.fillWidth: true
                text: kaart.melding.tekst || ""
                visible: text !== ""
                color: kaart.o.tekst2
                font.pixelSize: Math.round(13 * kaart.schaal)
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                textFormat: Text.StyledText
            }
            Flow {
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 6
                visible: kaart.compact && kaart.knoppen.length > 0
                Repeater {
                    model: kaart.compact ? kaart.knoppen : []
                    CardButton {
                        required property var modelData
                        width: pilTekst.implicitWidth + 24
                        height: Math.round(28 * kaart.schaal)
                        radius: height / 2
                        color: hovered ? kaart.o.vlakHover : kaart.o.vlak
                        border.width: activeFocus ? 2 : 1
                        border.color: activeFocus ? kaart.o.accent : kaart.o.rand
                        uitleg: modelData.tekst
                        onGeklikt: kaart.actie(modelData.sleutel)
                        Text { id: pilTekst; anchors.centerIn: parent; text: modelData.tekst; color: kaart.o.tekst; font.pixelSize: Math.round(12 * kaart.schaal); font.weight: Font.DemiBold; textFormat: Text.PlainText }
                    }
                }
            }
        }
    }
}
