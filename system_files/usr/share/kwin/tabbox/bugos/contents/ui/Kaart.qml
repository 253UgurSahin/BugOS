// BugOS-vensterwisselaar: één kaart voor één open venster.
//
// Zoals in Windows 11: bovenaan het pictogram van de app en de titel van het venster, daaronder een voorbeeld van wat
// er in het venster staat. Het gekozen venster krijgt een rode ring (de BugOS-accentkleur, net als de focusring in het
// startmenu). Onder de muis verschijnt rechtsboven een sluitknopje, ook net als in Windows.
//
// De kaart weet niets van KWin zelf: main.qml geeft de titel, het pictogram en het venster-id door, en vangt de
// signalen 'kies' en 'sluit' op. Zo blijft deze kaart ook buiten KWin te testen (tools/test_kwin_bugos.py).
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.kwin as KWin

Item {
    id: kaart

    // ------------------------------------------------------------------- wat main.qml doorgeeft
    property QtObject o                  // de kleuren en maten (Ontwerp.qml)
    property real schaal: 1              // 'grote letters' in BugOS: 1 tot 1,5 (zie main.qml)
    property string titel: ""            // de titel van het venster (KWin: caption)
    property var icoon                   // het pictogram (KWin geeft een QIcon; Kirigami.Icon kan dat tekenen)
    property var vensterId               // welk venster het voorbeeld laat zien (KWin: windowId, een QUuid)
    property bool gekozen: false         // dit venster komt naar voren als je Alt loslaat
    property bool kanSluiten: false      // KWin mag dit venster sluiten (closeable) en kan dat vanuit de wisselaar
    property real verhouding: 16 / 9     // breedte gedeeld door hoogte van het voorbeeld (die van het scherm)

    signal kies()                        // klik op de kaart: dit venster naar voren
    signal sluit()                       // klik op het kruisje: dit venster sluiten

    // ------------------------------------------------------------------- maten (in punten van KWin, al geschaald)
    // Dezelfde formule als kaartHoogte() in main.qml, die er de rijen mee uitrekent: verander ze samen.
    readonly property int kop: Math.round(40 * schaal)          // de regel met pictogram en titel
    readonly property int binnen: Math.round(8 * schaal)        // ruimte rond het voorbeeld
    readonly property bool onderMuis: muis.containsMouse || sluitMuis.containsMouse

    // Voor schermlezers (Orca): de kaart is een regel in een lijst, met de titel als naam.
    Accessible.role: Accessible.ListItem
    Accessible.name: titel
    Accessible.selected: gekozen

    // De rode ring om het gekozen venster: buiten de kaart (4 punten ruimte), zodat hij het voorbeeld niet bedekt.
    // De ruimte tussen de kaarten (main.qml: tussen) is daar groot genoeg voor.
    Rectangle {
        id: ring
        objectName: "ring"
        anchors.fill: parent
        anchors.margins: -Math.round(4 * kaart.schaal)
        radius: kaart.o.rKaart + Math.round(4 * kaart.schaal)
        color: "transparent"
        border.width: Math.max(2, Math.round(3 * kaart.schaal))
        border.color: kaart.o.accent
        visible: kaart.gekozen
    }

    // De kaart zelf.
    Rectangle {
        id: vlak
        objectName: "kaartVlak"
        anchors.fill: parent
        radius: kaart.o.rKaart
        color: kaart.onderMuis ? kaart.o.vlakHover : kaart.o.vlak
        border.width: 1
        border.color: kaart.onderMuis ? kaart.o.randSterk : kaart.o.rand
    }

    // Klikken op de kaart kiest dit venster (ook als de wisselaar zonder ingedrukte Alt openstaat, bijvoorbeeld via
    // een schermrand of een aanraakscherm). Staat onder het kruisje, zodat een klik op het kruisje niet ook kiest.
    MouseArea {
        id: muis
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        onClicked: kaart.kies()
    }

    // ------------------------------------------------------------------- kop: pictogram en titel
    Kirigami.Icon {
        id: kleinIcoon
        x: Math.round(12 * kaart.schaal)
        width: Math.round(22 * kaart.schaal)
        height: width
        y: Math.round((kaart.kop - height) / 2)
        source: kaart.icoon
        fallback: "application-x-executable"
    }

    Text {
        id: titelTekst
        anchors.left: kleinIcoon.right
        anchors.leftMargin: Math.round(10 * kaart.schaal)
        // De titel mag de hele breedte gebruiken. Het kruisje (alleen onder de muis) komt er rechts overheen, op een
        // vlakje in de kleur van de kaart; zo springt de tekst niet heen en weer en zie je zonder muis meer titel.
        anchors.right: parent.right
        anchors.rightMargin: Math.round(12 * kaart.schaal)
        height: kaart.kop
        verticalAlignment: Text.AlignVCenter
        text: kaart.titel
        textFormat: Text.PlainText   // een venstertitel is gewone tekst, nooit opmaak (ook niet als er < in staat)
        elide: Text.ElideRight       // te lang: puntjes aan het eind, zoals Windows
        maximumLineCount: 1
        color: kaart.o.tekst
        font.pixelSize: Math.round(13 * kaart.schaal)   // letterKlein van BugOS; Windows gebruikt hier ook kleine letters
    }

    // ------------------------------------------------------------------- het voorbeeld van het venster
    Rectangle {
        id: voorbeeldVlak
        x: kaart.binnen
        y: kaart.kop
        width: kaart.width - 2 * kaart.binnen
        height: kaart.height - kaart.kop - kaart.binnen
        radius: Math.round(10 * kaart.schaal)
        color: kaart.o.knop

        // Een groot pictogram ACHTER het voorbeeld. Tekent KWin het voorbeeld (bijna altijd), dan ligt dat eroverheen
        // en zie je dit niet. Lukt een voorbeeld niet (een geminimaliseerd venster dat nog nooit getekend is, of het
        // vak 'Bureaublad tonen'), dan staat hier tenminste het pictogram van de app in plaats van een leeg vlak.
        Kirigami.Icon {
            anchors.centerIn: parent
            width: Math.round(48 * kaart.schaal)
            height: width
            source: kaart.icoon
            fallback: "application-x-executable"
        }

        // Het echte voorbeeld van KWin. KWin houdt zelf de verhouding van het venster vast en zet het in het midden.
        KWin.WindowThumbnail {
            anchors.fill: parent
            anchors.margins: Math.round(4 * kaart.schaal)
            wId: kaart.vensterId
        }
    }

    // ------------------------------------------------------------------- het kruisje (venster sluiten)
    // Alleen onder de muis, zoals in Windows 11 (met het toetsenbord: Delete, zie main.qml), en alleen als KWin het
    // venster mag sluiten.
    // Eerst een vlakje in de kleur van de kaart, zodat het eind van de titel niet half onder het rondje uitsteekt.
    Rectangle {
        visible: sluitKnop.visible
        anchors.right: parent.right
        anchors.rightMargin: 1   // de rand van de kaart blijft heel
        y: 1
        width: sluitKnop.width + Math.round(18 * kaart.schaal)
        height: kaart.kop - 2
        radius: kaart.o.rKaart
        color: vlak.color
    }

    Rectangle {
        id: sluitKnop
        objectName: "sluitKnop"
        width: Math.round(28 * kaart.schaal)
        height: width
        radius: width / 2
        anchors.right: parent.right
        anchors.rightMargin: Math.round(6 * kaart.schaal)
        y: Math.round((kaart.kop - height) / 2)
        visible: kaart.kanSluiten && kaart.onderMuis
        color: sluitMuis.containsMouse ? kaart.o.fout : kaart.o.knop

        Accessible.role: Accessible.Button
        Accessible.name: Qt.locale().name.indexOf("nl") === 0 ? "Venster sluiten" : "Close window"

        // Het kruisje als twee streepjes in plaats van het teken ✕: dat hangt niet af van het lettertype.
        Repeater {
            model: [45, -45]
            Rectangle {
                required property var modelData
                anchors.centerIn: parent
                width: Math.round(12 * kaart.schaal)
                height: Math.max(1.5, 1.5 * kaart.schaal)
                radius: height / 2
                rotation: modelData
                antialiasing: true
                color: sluitMuis.containsMouse ? kaart.o.accentTekst : kaart.o.tekst
            }
        }

        MouseArea {
            id: sluitMuis
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton
            onClicked: kaart.sluit()
        }
    }
}
