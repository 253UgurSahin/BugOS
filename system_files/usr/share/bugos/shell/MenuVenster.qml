// Een los menu (rechtermuisknop op de taakbalk, Start, een app, het systeemvak of het bureaublad), in de BugOS-stijl.
//
//   menu.openOp(scherm, x, y, regels, terug)
//     x, y    waar (vanaf linksboven van het scherm); past het daar niet, dan schuift het naar binnen
//     regels  [{ tekst, icoon, aan (kan nu), scheiding, vink ("checkmark"/"radio"), gevinkt, kinderen: [...] }]
//     terug   function(regel): wat er gebeurt als je een regel kiest
// Submenu's staan ingesprongen eronder (geen tweede venster). Pijltjes, Enter en Escape werken.
// A row with 'closed: true' and rows of its own (kinderen) shows them after a click on it, Enter or the right arrow; only one
// of them is open at a time.
import QtQuick
import QtQuick.Window

LaagVenster {
    id: menu
    soort: "menu"
    openAnimation: true
    openOrigin: Item.Center
    property var o
    property real onderRand: 56          // de ruimte die de taakbalk onderaan inneemt (plus wat lucht)
    property real bovenRand: 0           // the same for a taskbar at the top of the screen
    property real schaal: 1              // the letter size (Shell.qml)
    property var platteRegels: []
    property var sourceRows: []          // the rows as they were given
    property string opened: ""          // the text of the row whose own rows show
    property point wanted: Qt.point(0, 0)
    property var terug: null
    property int gekozen: -1
    property var pointer: null           // where the mouse was last in this window, since it opened
    signal dicht()

    width: Math.round(280 * schaal)
    height: Math.min(kolom.implicitHeight + 12, (screen ? screen.height : 800) - onderRand - bovenRand - 16)

    function plat(regels, diepte, uit) {
        for (let i = 0; i < regels.length; i++) {
            const r = regels[i]
            const own = (r.kinderen || []).length > 0, folded = own && r.closed === true
            uit.push(Object.assign({}, r, { diepte: diepte, kopje: own && !folded, folded: folded }))
            if (own && (!folded || opened === r.tekst))
                plat(r.kinderen, diepte + 1, uit)
        }
        return uit
    }

    function openOp(scherm, x, y, regels, terugFunctie) {
        visible = false
        wasActief = false
        if (scherm)
            screen = scherm
        opened = ""
        sourceRows = regels || []
        platteRegels = plat(sourceRows, 0, [])
        terug = terugFunctie
        gekozen = -1
        pointer = null
        lijst.contentY = 0
        wanted = Qt.point(x, y)
        place()
        visible = true
        requestActivate()
        lijst.forceActiveFocus()
    }
    // Inside the screen, and clear of the taskbar.
    function place() {
        kolom.forceLayout()   // de hoogte van de nieuwe regels nu al weten (anders past hij niet boven de taakbalk)
        const x = wanted.x, y = wanted.y
        const sb = screen ? screen.width : 1280
        const sh = screen ? screen.height : 800
        const h = Math.min(kolom.implicitHeight + 12, sh - onderRand - bovenRand - 16)
        const px = Math.max(8, Math.min(x, sb - width - 8))
        const py = Math.max(Math.max(8, bovenRand), Math.min(y, sh - onderRand - h - 8))
        schil.plaats(menu, px, py)
    }
    // Show or hide the rows of row i.
    function fold(i, open) {
        const r = platteRegels[i]
        if (!r || !r.folded || (opened === r.tekst) === open)
            return false
        opened = open ? r.tekst : ""
        platteRegels = plat(sourceRows, 0, [])
        gekozen = platteRegels.findIndex(row => row.folded && row.tekst === r.tekst)
        place()
        return true
    }
    function sluit() {
        if (visible) {
            visible = false
            dicht()
        }
    }
    function kies(i) {
        const r = platteRegels[i]
        if (!r || r.scheiding || r.kopje || r.aan === false)
            return
        if (r.folded) {
            fold(i, opened !== r.tekst)
            return
        }
        const f = terug
        sluit()
        if (f)
            f(r)
    }
    function volgende(stap) {
        let i = gekozen
        for (let n = 0; n < platteRegels.length; n++) {
            i = (i + stap + platteRegels.length) % platteRegels.length
            const r = platteRegels[i]
            if (!r.scheiding && !r.kopje && r.aan !== false) {
                gekozen = i
                // In a menu higher than the screen the marked row stays in view, with the row before and after it.
                const row = rows.itemAt(i)
                const top = Math.min(row.y - row.height, Math.max(lijst.contentY, row.y + 2 * row.height - lijst.height))
                lijst.contentY = Math.max(0, Math.min(top, lijst.contentHeight - lijst.height))
                return
            }
        }
    }
    // The mouse marks the row it moves to, not a row that comes under it: the menu opens there, or the arrow keys scroll it.
    function follow(area, index) {
        const place = area.mapToItem(null, area.mouseX, area.mouseY)
        // (Half a pixel is no move: while the menu grows as it opens, the same place is not exactly the same number.)
        const moved = pointer !== null && Math.abs(place.x - pointer.x) + Math.abs(place.y - pointer.y) > 0.5
        pointer = place
        if (moved)
            gekozen = index
    }

    // Dicht als je ergens anders klikt (het menu verliest de focus). Maar alleen als het sinds het openen echt actief
    // was: het 'niet meer actief' van de vorige keer komt soms pas binnen als het menu al opnieuw open is.
    property bool wasActief: false
    onActiveChanged: {
        if (active)
            wasActief = true
        else if (wasActief && visible)
            sluit()
    }

    Rectangle {
        anchors.fill: parent
        radius: 10
        color: menu.o.surface
        border.color: menu.o.rand
        clip: true

        Flickable {
            id: lijst
            anchors.fill: parent
            anchors.margins: 6
            contentHeight: kolom.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            focus: true
            Keys.onUpPressed: menu.volgende(-1)
            Keys.onDownPressed: menu.volgende(1)
            Keys.onReturnPressed: menu.kies(menu.gekozen)
            Keys.onEnterPressed: menu.kies(menu.gekozen)
            Keys.onSpacePressed: menu.kies(menu.gekozen)
            Keys.onRightPressed: menu.fold(menu.gekozen, true)
            Keys.onLeftPressed: menu.fold(menu.platteRegels.findIndex(r => r.folded && r.tekst === menu.opened), false)
            Keys.onEscapePressed: menu.sluit()

            Column {
                id: kolom
                width: lijst.width
                Repeater {
                    id: rows
                    model: menu.platteRegels
                    delegate: Item {
                        id: regel
                        required property var modelData
                        required property int index
                        width: kolom.width
                        height: modelData.scheiding ? 9 : Math.round(34 * menu.schaal)
                        Accessible.role: modelData.scheiding ? Accessible.Separator : Accessible.MenuItem
                        Accessible.name: modelData.tekst || ""

                        Rectangle {
                            visible: regel.modelData.scheiding === true
                            anchors.verticalCenter: parent.verticalCenter
                            x: 8; width: parent.width - 16; height: 1
                            color: menu.o.rand
                        }
                        Rectangle {
                            visible: !regel.modelData.scheiding
                            anchors.fill: parent
                            radius: 6
                            readonly property bool here: menu.gekozen === regel.index && !regel.modelData.kopje && regel.modelData.aan !== false
                            color: here ? menu.o.knopHover : "transparent"
                            border.width: here && menu.o.contrast !== "" ? 2 : 0   // that surface hardly shows in a contrast theme (B691)
                            border.color: menu.o.accent
                        }
                        Image {
                            id: plaatje
                            visible: !regel.modelData.scheiding && (regel.modelData.icoon || "") !== ""
                            x: 10 + 14 * regel.modelData.diepte
                            anchors.verticalCenter: parent.verticalCenter
                            width: 18; height: 18
                            sourceSize.width: 36; sourceSize.height: 36
                            source: visible ? "image://icon/" + encodeURIComponent(regel.modelData.icoon) : ""
                            opacity: regel.modelData.aan === false ? 0.45 : 1
                        }
                        Text {
                            visible: !regel.modelData.scheiding
                            anchors.verticalCenter: parent.verticalCenter
                            x: 10 + 14 * regel.modelData.diepte + 26
                            width: parent.width - x - 30
                            text: regel.modelData.tekst || ""
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                            color: regel.modelData.kopje ? menu.o.tekst2 : menu.o.tekst
                            opacity: regel.modelData.aan === false ? 0.45 : 1
                            font.pixelSize: Math.round(14 * menu.schaal)
                            font.bold: regel.modelData.kopje === true
                        }
                        Image {   // the chevron of a row with rows of its own
                            objectName: "menuFold"
                            visible: regel.modelData.folded === true
                            anchors.right: parent.right
                            anchors.rightMargin: 8
                            anchors.verticalCenter: parent.verticalCenter
                            width: 16; height: 16
                            sourceSize.width: 32; sourceSize.height: 32
                            source: !visible ? "" : "image://icon/" + (menu.opened === regel.modelData.tekst ? "go-down" : "go-next")
                        }
                        Text {
                            visible: regel.modelData.gevinkt === true
                            anchors.right: parent.right
                            anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            text: regel.modelData.vink === "radio" ? "●" : "✓"
                            color: menu.o.accent
                            font.pixelSize: Math.round(14 * menu.schaal)
                        }
                        MouseArea {
                            id: muis
                            anchors.fill: parent
                            hoverEnabled: true
                            enabled: !regel.modelData.scheiding
                            onEntered: menu.follow(muis, regel.index)
                            onPositionChanged: menu.follow(muis, regel.index)
                            onClicked: menu.kies(regel.index)
                        }
                    }
                }
            }
        }

        Rectangle {
            objectName: "menuScroll"     // more rows than fit: where you are in the menu
            visible: lijst.contentHeight > lijst.height + 1
            anchors.right: parent.right
            anchors.rightMargin: 2
            y: lijst.y + lijst.visibleArea.yPosition * lijst.height
            width: 3
            height: lijst.visibleArea.heightRatio * lijst.height
            radius: 1.5
            color: menu.o.tekst2
        }
    }
}
