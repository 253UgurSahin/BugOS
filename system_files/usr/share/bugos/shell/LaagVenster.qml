// Een venster van de schil (paneel, menu, melding, achtergrond). bugos-shell zet het met layer-shell op zijn plek
// (schil.laag) vóór het getoond wordt; zonder layer-shell (tests) is het een gewoon venster zonder rand.
import QtQuick
import QtQuick.Window

Window {
    id: venster
    // paneel, links, rechts, midden, melding, achtergrond of vangnet (zie Schil::laag in shell/src/schil.h); with a
    // taskbar at the top the bar and its menus end in "-boven"
    property string soort: "paneel"
    property int marge: 0
    // "bij": the window's left edge, in pixels from the left of the screen (the quick menu above a tray that sits next to
    // the apps on a dock). Schil::laag reads it as the property vanLinks.
    property int vanLinks: 0
    // Meteen tonen (paneel, achtergrond) of pas als het nodig is (menu's, meldingen).
    property bool meteen: false
    readonly property bool lagen: schil.heeftLagen()

    color: "transparent"
    flags: Qt.FramelessWindowHint | (/^(links|rechts|bij)(-boven)?$/.test(soort) || soort === "melding"
                                     ? Qt.WindowStaysOnTopHint : 0)
    visible: false
    // At the corner of its own monitor. Layer-shell decides the real place (margins and edges), but Qt looks at this one the
    // first time a window is shown, and then takes the monitor that is there, whatever 'screen' says: with 0,0 every menu and
    // notification opened on the monitor in the top left corner (B190).
    x: screen ? screen.virtualX : 0
    y: screen ? screen.virtualY : 0

    // The start menu follows the taskbar (centred or on the left): put it in its new place for the next time it opens.
    // (Only after the first time: while the window is being made, the binding of soort can already change it.)
    property bool _geplaatst: false
    onSoortChanged: if (_geplaatst) schil.laag(venster, soort, marge)
    // The distance to the taskbar changes with its style and with hiding (Settings > Taskbar): the same.
    onMargeChanged: if (_geplaatst) schil.laag(venster, soort, marge)
    onVanLinksChanged: if (_geplaatst && soort.indexOf("bij") === 0) schil.laag(venster, soort, marge)

    // Menus and pop-ups fade in and grow a little from the edge they open on (opacity and scale, 160 ms, OutCubic),
    // like Windows 11. The window itself appears at once; only what is drawn in it moves, so it never lags behind.
    property bool openAnimation: false
    property int openOrigin: Item.Bottom
    onVisibleChanged: {
        if (visible && openAnimation) {
            contentItem.transformOrigin = openOrigin
            openAnim.restart()
        }
    }
    ParallelAnimation {
        id: openAnim
        NumberAnimation { target: venster.contentItem; property: "opacity"; from: 0; to: 1; duration: Math.round(160 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic }
        NumberAnimation { target: venster.contentItem; property: "scale"; from: 0.96; to: 1; duration: Math.round(160 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic }
    }

    // The compositor asks to close a shell window: Alt+F4 while a menu has the keyboard (KWin sends the layer surface
    // 'closed'). A shell window is never closed that way: the desktop went black and the taskbar stopped working.
    // closeRequested() lets the shell answer instead: a menu closes, the desktop and the taskbar open the shut-down choice
    // (as Alt+F4 on the Windows desktop; KWin does not send them 'closed' for those keys, see closeKey in schil.h).
    signal closeRequested()
    onClosing: (close) => {
        close.accepted = false
        venster.closeRequested()
    }

    Component.onCompleted: {
        schil.laag(venster, soort, marge)
        _geplaatst = true
        if (meteen)
            venster.visible = true
    }
}
