// BugOS - het voorbeeld bij vastklikken (in Windows: 'Snap').
//
// Jip-en-Janneke: sleep je een venster naar de linker- of rechterrand, een hoek of de bovenkant (of druk je
// Win+pijltje), dan laat BugOS eerst zien waar het venster komt: een zacht rood vlak met afgeronde hoeken. Laat je los,
// dan springt het venster erin. Het vlak groeit even vanaf het venster zelf naar zijn plek, zodat je ziet wat er
// gebeurt.
//
// Hoe het werkt: KWin (de vensterbeheerder) beslist zelf wanneer en waar; dit bestand tekent alleen het vlak. KWin
// vindt het via /etc/xdg/kwinrc ([Outline] QmlPath=kwin/outline/bugos/outline.qml) en geeft het één ding mee, het
// object 'outline' (KWin 6.8, nagekeken in Fedora 44):
//   outline.active                het voorbeeld moet nu te zien zijn
//   outline.geometry              waar het venster komt (in de punten van KWin, over alle schermen)
//   outline.visualParentGeometry  waar het venster nu staat (leeg als KWin dat niet weet)
//   outline.unifiedGeometry       een rechthoek om die twee heen: zo groot is dit venster
//
// Laadt dit bestand niet, dan toont KWin helemaal geen voorbeeld (vastklikken werkt dan nog wel). Daarom alleen
// QtQuick en Kirigami (dat heeft KWin zelf ook nodig), en tools/test_kwin_bugos.py laadt het bij elke controle.
import QtQuick
import QtQuick.Window
import org.kde.kirigami as Kirigami

Window {
    id: venster

    // ------------------------------------------------------------------- kleuren (uit bugos_ui.py, KLEUREN)
    // Licht of donker: de achtergrondkleur van Kirigami, die het kleurenschema BugOSLight/BugOSDark van bugos-theme
    // rechtstreeks leest. Niet SystemPalette: binnen KWin blijft dat licht, ook als je donker kiest (nagekeken in een
    // geneste KWin 6.8). Kirigami geeft de kleuren van een gewoon venster ('Window', de standaard).
    readonly property bool donker: vlak.Kirigami.Theme.backgroundColor.hslLightness < 0.5
    readonly property color accent: donker ? "#EA3B4B" : "#DE2F3E"        // accent
    readonly property color zacht: donker ? "#3A1C22" : "#FDE9E9"         // accent_zacht
    // 'Grote letters' maakt ook de randen iets dikker (dezelfde regel als de schil: 1 tot 1,5).
    readonly property real schaal: Qt.application.font.pointSize > 0
        ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1

    // ------------------------------------------------------------------- het venster
    // Een doorzichtig venster zonder rand, zo groot als unifiedGeometry; het vlak erin tekenen we zelf.
    flags: Qt.BypassWindowManagerHint | Qt.FramelessWindowHint
    color: "transparent"
    x: outline.unifiedGeometry.x
    y: outline.unifiedGeometry.y
    width: outline.unifiedGeometry.width
    height: outline.unifiedGeometry.height
    visible: outline.active

    // Gaat de grafische kaart even onderuit (een 'graphics reset'), dan zou QtQuick KWin anders kunnen laten stoppen.
    // Niets doen is genoeg: KWin herstelt het scherm zelf.
    onSceneGraphError: (fout, bericht) => {}

    // ------------------------------------------------------------------- waar het vlak staat
    // Alleen bij het verschijnen groeit het vlak (kort, en met de algemene animatiesnelheid van KDE: de lichte stand
    // zet die op 0, dan staat het er meteen). Verandert de plek terwijl het al zichtbaar is (je sleept naar een andere
    // rand), dan verschuift dit hele venster; een animatie zou dan scheef lopen, dus dan springt het vlak meteen.
    property bool animeren: false

    function zetOp(rechthoek, metAnimatie) {
        animeren = metAnimatie
        vlak.x = rechthoek.x - outline.unifiedGeometry.x
        vlak.y = rechthoek.y - outline.unifiedGeometry.y
        vlak.width = rechthoek.width
        vlak.height = rechthoek.height
    }

    onVisibleChanged: {
        if (!visible)
            return
        const nu = outline.visualParentGeometry
        if (nu && nu.width > 0 && nu.height > 0) {
            zetOp(nu, false)                  // eerst precies over het venster
            zetOp(outline.geometry, true)     // dan groeien naar de plek waar het komt
        } else {
            zetOp(outline.geometry, false)
        }
    }

    Connections {
        target: outline
        function onUnifiedGeometryChanged() {
            if (venster.visible)
                venster.zetOp(outline.geometry, false)
        }
        function onGeometryChanged() {
            if (venster.visible)
                venster.zetOp(outline.geometry, false)
        }
    }

    // ------------------------------------------------------------------- het vlak
    Item {
        id: vlak
        objectName: "vlak"   // de namen gebruikt tools/test_kwin_bugos.py

        Behavior on x { enabled: venster.animeren; NumberAnimation { duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: venster.animeren; NumberAnimation { duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: venster.animeren; NumberAnimation { duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic } }
        Behavior on height { enabled: venster.animeren; NumberAnimation { duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic } }

        // Iets binnen de plek zelf, zodat het voorbeeld 'zweeft' (zoals in Windows 11) en de rand niet half buiten het
        // scherm valt.
        Rectangle {
            id: voorbeeld
            objectName: "voorbeeld"
            anchors.fill: parent
            anchors.margins: Math.round(8 * venster.schaal)
            radius: 16                       // MATEN 'kaart' in bugos_ui.py
            // Doorzichtig, zodat je ziet wat eronder ligt: de zachte accentkleur, met een rode rand.
            color: Qt.rgba(venster.zacht.r, venster.zacht.g, venster.zacht.b, venster.donker ? 0.55 : 0.6)
            border.width: Math.max(2, Math.round(2 * venster.schaal))
            border.color: Qt.rgba(venster.accent.r, venster.accent.g, venster.accent.b, 0.9)
            antialiasing: true

            // Een tweede, dunne lichte rand net binnen de rode: zo blijft het vlak ook op een rode of drukke achtergrond
            // goed te zien.
            Rectangle {
                anchors.fill: parent
                anchors.margins: parent.border.width
                radius: parent.radius - parent.border.width
                color: "transparent"
                border.width: 1
                border.color: venster.donker ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(1, 1, 1, 0.7)
                antialiasing: true
            }
        }
    }
}
