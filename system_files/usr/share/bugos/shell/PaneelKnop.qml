// Een knop op de taakbalk (Start, snelmenu, klok, ...): een afgerond vlakje dat zacht oplicht bij aanwijzen, iets
// sterker als je erop drukt of als zijn menu open is (zoals Windows 11). Met Enter, spatie of een klik.
// uitleg: de tekst die verschijnt als je de knop even aanwijst (de taakbalk laat hem zien, zie aanwijzen).
import QtQuick

Item {
    id: knop
    property string naam: ""
    property bool actief: false
    property var o
    property color zweef: Qt.rgba(0, 0, 0, 0.05)    // aanwijzen
    property color vol: Qt.rgba(0, 0, 0, 0.08)      // ingedrukt of open
    property real maat: 40
    property real breedte: maat
    property real straal: 11                        // the design's 11 px; the narrow tray buttons ask 8
    property string uitleg: ""
    signal geklikt()
    signal menuRequested()          // the Menu key or Shift+F10; a button with a menu sends its right mouse button here too
    signal aanwijzen(bool aan)      // de muis komt op de knop (true) of gaat eraf / drukt (false)
    default property alias inhoud: contentArea.data

    implicitWidth: breedte
    implicitHeight: maat
    width: implicitWidth
    height: implicitHeight
    activeFocusOnTab: true
    Accessible.name: naam
    Accessible.role: Accessible.Button
    Accessible.onPressAction: geklikt()
    Keys.onReturnPressed: geklikt()
    Keys.onEnterPressed: geklikt()
    Keys.onSpacePressed: geklikt()
    Keys.onMenuPressed: menuRequested()
    Keys.onPressed: event => {
        if (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier)) {
            menuRequested()
            event.accepted = true
        }
    }

    Rectangle {
        id: vlak
        anchors.fill: parent
        radius: knop.straal
        color: knop.actief || muis.pressed ? knop.vol : (muis.containsMouse ? knop.zweef : "transparent")
        border.width: knop.activeFocus ? 2 : 0
        border.color: knop.o ? knop.o.accent : "red"
        Behavior on color { ColorAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
        // What the button shows (an icon, the clock): pressing shrinks it a little, as in Windows 11.
        Item {
            id: contentArea
            anchors.fill: parent
            scale: muis.pressed ? 0.92 : 1
            Behavior on scale { NumberAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic } }
        }
    }
    MouseArea {
        id: muis
        anchors.fill: parent
        hoverEnabled: true
        onContainsMouseChanged: knop.aanwijzen(containsMouse)
        onPressed: knop.aanwijzen(false)
        onClicked: knop.geklikt()
    }
}
