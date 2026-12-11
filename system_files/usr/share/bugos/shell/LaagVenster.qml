// Een venster van de schil (paneel, menu, melding, achtergrond). bugos-shell zet het met layer-shell op zijn plek
// (schil.laag) vóór het getoond wordt; zonder layer-shell (tests) is het een gewoon venster zonder rand.
import QtQuick
import QtQuick.Window

Window {
    id: venster
    // paneel, links, rechts, midden, melding, achtergrond of vangnet (zie Schil::laag in shell/src/schil.h)
    property string soort: "paneel"
    property int marge: 0
    // Meteen tonen (paneel, achtergrond) of pas als het nodig is (menu's, meldingen).
    property bool meteen: false
    readonly property bool lagen: schil.heeftLagen()

    color: "transparent"
    flags: Qt.FramelessWindowHint | (soort === "links" || soort === "rechts" || soort === "melding"
                                     ? Qt.WindowStaysOnTopHint : 0)
    visible: false

    // The start menu follows the taskbar (centred or on the left): put it in its new place for the next time it opens.
    // (Only after the first time: while the window is being made, the binding of soort can already change it.)
    property bool _geplaatst: false
    onSoortChanged: if (_geplaatst) schil.laag(venster, soort, marge)

    Component.onCompleted: {
        schil.laag(venster, soort, marge)
        _geplaatst = true
        if (meteen)
            venster.visible = true
    }
}
