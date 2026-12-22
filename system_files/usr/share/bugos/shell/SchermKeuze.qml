// Win+P: kiezen hoe je een tweede scherm, tv of beamer gebruikt, zoals 'Projecteren' in Windows 11. Vier tegels
// rechtsonder, boven de taakbalk: alleen scherm 1, hetzelfde beeld, uitbreiden, alleen scherm 2. In KDE was dit het
// kscreen-venster ('Mirror screens', 'Extend to left of built-in screen', 'Configure displays in more detail').
//
// Open: met Win+P, of als KWin een nieuw scherm aan een laptop ziet. bugos-shell neemt daarvoor org.kde.kscreen.osdService
// over (shell/src/schermkeuze.h) en zegt het met het sein schermkeuze.tonen(). Nog een keer Win+P terwijl hij open is:
// de volgende tegel (zoals in Windows), Enter kiest. Met de toetsen 1 tot 4 kies je meteen: zo kom je ook blind terug
// naar alleen je eigen scherm als de tv uit staat en je niets ziet (Win+P en dan 1).
//
// Kiezen: kscreen-doctor met de stappen uit schermkeuze.js (dezelfde regels als Instellingen > Scherm). Lukt het niet,
// dan een BugOS-melding; kscreen-doctor zegt dat zelf niet eerlijk (het geeft altijd code 0).
import QtQuick
import QtQuick.Layouts
import "schermkeuze.js" as SK

LaagVenster {
    id: keuze
    property var r                      // Shell.qml (root): kleuren, taal, open en dicht
    readonly property var o: r.o
    objectName: "schermKeuze"
    soort: "rechts"
    marge: 8
    screen: r.menuScherm
    width: Math.round(372 * r.schaal)
    height: Math.round(kolom.implicitHeight + 32)
    visible: r.open === "schermkeuze"

    // De schermen zoals kscreen-doctor ze gaf (SK.leesSchermen). Ook de vorige keer: dan staat er bij het openen meteen
    // iets, en komt de nieuwe stand een tel later (kscreen-doctor duurde in de test-VM soms 12 seconden).
    property var schermen: []
    property bool gelezen: false        // kscreen-doctor heeft (ooit) geantwoord
    property bool vers: false           // ... en ook sinds deze keer openen
    property bool bezig: false
    property bool leesFout: false
    property int gekozen: 0             // de tegel met de toetsenbordfocus (0 tot 3)
    property bool verschoven: false     // je koos al met de toetsen voordat de schermen gelezen waren
    property int wacht: -1              // gekozen voordat de schermen (opnieuw) gelezen waren: dan daarna
    readonly property string huidig: SK.huidigeTegel(schermen)
    readonly property bool kan: gelezen && schermen.length >= 2
    readonly property var volgorde: SK.opNummer(schermen)

    function tr(nl, en) { return r.tr(nl, en) }
    // De naam die je ziet, zoals Instellingen > Scherm (scherm_naam): geen 'eDP-1' of 'HDMI-A-1'.
    function naamVan(s) {
        if (!s)
            return ""
        if (s.soort === "ingebouwd")
            return tr("Ingebouwd scherm", "Built-in screen")
        if (s.soort === "hdmi")
            return tr("Scherm of tv (HDMI)", "Screen or TV (HDMI)")
        return tr("Extra scherm", "Extra screen")
    }
    readonly property var tegels: [
        { sleutel: "eerste", kop: tr("Alleen scherm 1", "Only screen 1"),
          uitleg: naamVan(volgorde[0]) || tr("Je eigen scherm", "Your own screen") },
        { sleutel: "kopie", kop: tr("Hetzelfde beeld", "Duplicate"),
          uitleg: tr("Op allebei hetzelfde", "The same on both") },
        { sleutel: "uitbreiden", kop: tr("Uitbreiden", "Extend"),
          uitleg: tr("Eén groot bureaublad", "One big desktop") },
        { sleutel: "tweede",
          kop: schermen.length > 2 ? tr("Alleen de andere", "Only the others") : tr("Alleen scherm 2", "Only screen 2"),
          uitleg: schermen.length > 2 ? tr("Scherm 1 gaat uit", "Screen 1 turns off")
                                      : (naamVan(volgorde[1]) || tr("Tv of beamer", "TV or projector")) }
    ]
    // De regel onder de kop: wat er nu is, of waarom je (nog) niets kunt kiezen.
    readonly property string uitleg: {
        if (!gelezen)
            return tr("Even kijken welke schermen er zijn…", "Checking your screens…")
        if (leesFout)
            return tr("Je schermen lezen lukte niet. Kijk in Instellingen > Scherm.",
                      "Could not read your screens. Have a look in Settings > Display.")
        if (schermen.length < 2)
            return tr("Er is nu één scherm. Sluit een tweede scherm, tv of beamer aan.",
                      "There is one screen now. Connect a second screen, TV or projector.")
        return tr("Kies hoe je je schermen gebruikt.", "Choose how to use your screens.")
    }

    function tegelIndex(sleutel) {
        for (let i = 0; i < tegels.length; ++i)
            if (tegels[i].sleutel === sleutel)
                return i
        return -1
    }

    // Openen (Shell.qml toon("schermkeuze")): de focus op wat nu geldt, en de schermen opnieuw lezen.
    function openen() {
        vers = false
        verschoven = false
        wacht = -1
        gekozen = Math.max(0, tegelIndex(huidig))
        lees()
    }
    // Win+P terwijl de keuze al open is: de volgende tegel, zoals in Windows.
    function volgende() { goTo((gekozen + 1) % tegels.length) }
    // With the keyboard: to this tile, or to "More display settings" below them.
    function goTo(i) {
        verschoven = true
        if (i < 0 || i >= tegels.length) {
            meer.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        gekozen = i
        meer.focus = false
        placeFocus()
    }
    // The marked tile has the keyboard, so a screen reader says which one it is. Nothing to choose (one screen, or they are
    // not read yet): the panel itself, with the reason.
    function placeFocus() {
        if (!meer.focus)
            (kan ? tegelRij.itemAt(gekozen) : toetsen).forceActiveFocus(Qt.TabFocusReason)
    }
    onGekozenChanged: placeFocus()
    onKanChanged: placeFocus()
    function lees() {
        if (bezig)
            return
        bezig = true
        opdracht.voerUit(["kscreen-doctor", "-j"], "schermkeuze-lees")
    }
    // Een tegel kiezen: dicht, en (als het iets verandert) kscreen-doctor met de stappen.
    function kies(i) {
        if (i < 0 || i >= tegels.length)
            return
        if (!vers) {
            // Nog niet gelezen sinds het openen (je drukte blind Win+P en 1): onthouden, en doen zodra het er is.
            wacht = i
            r.sluitAlles()
            return
        }
        r.sluitAlles()
        pasToe(tegels[i].sleutel)
    }
    function pasToe(tegel) {
        if (!kan || tegel === huidig)
            return
        const stappen = SK.stappenVoor(tegel, schermen)
        if (!SK.geldigeStappen(stappen)) {
            meldMislukt()
            return
        }
        opdracht.voerUit(["kscreen-doctor"].concat(stappen), "schermkeuze-zet")
    }
    function meldMislukt() {
        meldingen.eigenMelding(tr("Het scherm veranderen lukte niet", "Changing the display did not work"),
                               tr("Probeer het in Instellingen > Scherm.", "Try it in Settings > Display."),
                               "video-display")
    }

    Connections {
        target: opdracht
        function onKlaar(sleutel, code, uitvoer) {
            if (sleutel === "schermkeuze-lees") {
                keuze.bezig = false
                const lijst = code === 0 ? SK.leesSchermen(uitvoer) : []
                keuze.leesFout = lijst.length === 0
                // Lukte het lezen niet, dan de vorige lijst niet weggooien (die staat er nog), maar ook niet kiezen.
                if (lijst.length > 0)
                    keuze.schermen = lijst
                keuze.gelezen = true
                keuze.vers = lijst.length > 0
                if (keuze.visible && !keuze.verschoven)
                    keuze.gekozen = Math.max(0, keuze.tegelIndex(keuze.huidig))
                if (keuze.wacht >= 0) {
                    const tegel = keuze.tegels[keuze.wacht].sleutel
                    keuze.wacht = -1
                    if (keuze.vers)
                        keuze.pasToe(tegel)
                    else
                        keuze.meldMislukt()
                }
            } else if (sleutel === "schermkeuze-zet") {
                if (SK.misgegaan(code, uitvoer))
                    keuze.meldMislukt()
            }
        }
    }

    onVisibleChanged: {
        if (visible) {
            requestActivate()
            meer.focus = false
            placeFocus()
        }
    }

    Rectangle {
        id: toetsen
        objectName: "schermKeuzeToetsen"
        anchors.fill: parent
        radius: 12
        color: keuze.o.surface
        border.color: keuze.o.rand
        focus: true
        Accessible.role: Accessible.Grouping
        Accessible.name: keuze.tr("Projecteren", "Project") + ". " + keuze.uitleg

        // The keys, also those of the tile that has the keyboard: the arrows and Tab go along the tiles and "More display
        // settings", Enter or space chooses, 1 to 4 chooses at once, Escape closes.
        Keys.onPressed: event => {
            const k = event.key
            const at = keuze.gekozen
            const last = keuze.tegels.length - 1
            const nothing = keuze.gelezen && !keuze.kan
            if (k === Qt.Key_Right || k === Qt.Key_P)
                keuze.volgende()
            else if (k === Qt.Key_Left)
                keuze.goTo((at + last) % keuze.tegels.length)
            else if (nothing && (k === Qt.Key_Tab || k === Qt.Key_Backtab || k === Qt.Key_Down))
                keuze.goTo(-1)
            else if (k === Qt.Key_Tab)
                keuze.goTo(meer.focus ? 0 : at + 1)
            else if (k === Qt.Key_Backtab)
                keuze.goTo(meer.focus ? last : at - 1)
            else if (k === Qt.Key_Down)
                keuze.goTo(meer.focus ? at % 2 : at + 2)           // two rows of two
            else if (k === Qt.Key_Up)
                keuze.goTo(meer.focus ? at % 2 + 2 : at - 2)
            else if (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Space)
                keuze.kies(at)
            else if (k >= Qt.Key_1 && k <= Qt.Key_4)
                keuze.kies(k - Qt.Key_1)
            else if (k === Qt.Key_Escape)
                keuze.r.sluitAlles()
            else
                return
            event.accepted = true
        }

        ColumnLayout {
            id: kolom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 16
            spacing: 12

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    text: keuze.tr("Projecteren", "Project")
                    color: keuze.o.tekst
                    font.pixelSize: Math.round(18 * keuze.r.schaal)
                    font.bold: true
                    Accessible.role: Accessible.Heading
                }
                Text {
                    objectName: "schermKeuzeUitleg"
                    Layout.fillWidth: true
                    text: keuze.uitleg
                    textFormat: Text.PlainText
                    color: keuze.o.tekst2
                    font.pixelSize: Math.round(13 * keuze.r.schaal)
                    wrapMode: Text.WordWrap
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                rowSpacing: 8
                columnSpacing: 8
                Repeater {
                    id: tegelRij
                    model: keuze.tegels.length
                    delegate: Tegel {
                        required property int index
                        nummer: index
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: keuze.o.rand }

            // In KDE: 'Configure displays in more detail' (KDE Systeeminstellingen). Hier: Instellingen > Scherm.
            PaneelKnop {
                id: meer
                objectName: "schermKeuzeMeer"
                Layout.fillWidth: true
                naam: keuze.tr("Meer instellingen voor je schermen", "More display settings")
                o: keuze.o
                maat: Math.round(36 * keuze.r.schaal)
                breedte: parent ? parent.width : 300
                onGeklikt: {
                    keuze.r.instelling("scherm")
                    keuze.r.sluitAlles()
                }
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: keuze.tr("Meer instellingen voor je schermen", "More display settings")
                    color: keuze.o.tekst
                    font.pixelSize: Math.round(13 * keuze.r.schaal)
                }
                Text {
                    anchors.right: parent.right
                    anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    text: "›"
                    color: keuze.o.tekst2
                    font.pixelSize: Math.round(18 * keuze.r.schaal)
                }
            }
        }
    }

    // Eén tegel: een tekeningetje van de twee schermen, de naam, en wat het doet.
    component Tegel: Rectangle {
        id: tegel
        property int nummer: 0
        readonly property var t: keuze.tegels[nummer]
        readonly property bool nu: keuze.huidig === t.sleutel             // zo staat het nu
        // Geen focusrand als er niets te kiezen is (één scherm): een rand op een grijze tegel leek een knop die het deed.
        readonly property bool heeftFocus: keuze.kan && keuze.gekozen === nummer && keuze.visible && !meer.focus
        objectName: "schermTegel-" + t.sleutel
        implicitHeight: Math.round(112 * keuze.r.schaal)
        radius: 10
        opacity: keuze.kan ? 1 : 0.45
        color: nu ? keuze.o.accentZacht : (muis.containsMouse && keuze.kan ? keuze.o.knopHover : keuze.o.knop)
        border.width: tegel.heeftFocus ? 2 : 1
        border.color: tegel.heeftFocus ? keuze.o.accent
                    : (nu ? keuze.o.accentLijn : (keuze.r.donker ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.06)))
        Behavior on color { ColorAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
        Accessible.role: Accessible.Button
        Accessible.focusable: keuze.kan
        Accessible.name: t.kop + ". " + t.uitleg
        Accessible.checkable: true
        Accessible.checked: nu
        Accessible.onPressAction: keuze.kies(nummer)

        // Het tekeningetje: twee schermen. Gevuld = aan, alleen een rand = uit; bij uitbreiden één breed beeld over
        // allebei, bij hetzelfde beeld op elk scherm hetzelfde stipje.
        Item {
            id: tekening
            anchors.horizontalCenter: parent.horizontalCenter
            y: Math.round(14 * keuze.r.schaal)
            width: Math.round(76 * keuze.r.schaal)
            height: Math.round(34 * keuze.r.schaal)
            readonly property color vol: tegel.nu ? keuze.o.accent : keuze.o.tekst2
            readonly property color leeg: keuze.o.tekst3
            readonly property real breed: (width - gat) / 2
            readonly property real gat: Math.round(8 * keuze.r.schaal)
            readonly property bool links: tegel.t.sleutel !== "tweede"
            readonly property bool rechts: tegel.t.sleutel !== "eerste"

            Repeater {
                model: tegel.t.sleutel === "uitbreiden" ? 0 : 2
                Rectangle {
                    required property int index
                    readonly property bool aan: index === 0 ? tekening.links : tekening.rechts
                    x: index === 0 ? 0 : tekening.breed + tekening.gat
                    width: tekening.breed
                    height: tekening.height - Math.round(6 * keuze.r.schaal)
                    radius: 3
                    color: aan ? tekening.vol : "transparent"
                    border.width: aan ? 0 : 2
                    border.color: tekening.leeg
                    // Hetzelfde beeld: op allebei hetzelfde stipje.
                    Rectangle {
                        visible: tegel.t.sleutel === "kopie"
                        anchors.centerIn: parent
                        width: Math.round(8 * keuze.r.schaal)
                        height: width
                        radius: width / 2
                        color: keuze.o.surface
                    }
                    // Een voetje onder elk scherm.
                    Rectangle {
                        anchors.top: parent.bottom
                        anchors.topMargin: 2
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: parent.width / 3
                        height: Math.max(2, Math.round(2 * keuze.r.schaal))
                        radius: 1
                        color: parent.aan ? tekening.vol : tekening.leeg
                    }
                }
            }
            // Uitbreiden: één beeld dat over beide schermen doorloopt, met een dun naadje in het midden.
            Rectangle {
                visible: tegel.t.sleutel === "uitbreiden"
                width: parent.width
                height: tekening.height - Math.round(6 * keuze.r.schaal)
                radius: 3
                color: tekening.vol
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.max(2, Math.round(2 * keuze.r.schaal))
                    height: parent.height
                    color: keuze.o.surface
                }
                Repeater {
                    model: 2
                    Rectangle {
                        required property int index
                        anchors.top: parent.bottom
                        anchors.topMargin: 2
                        x: index === 0 ? (tekening.breed - width) / 2 : tekening.breed + tekening.gat + (tekening.breed - width) / 2
                        width: tekening.breed / 3
                        height: Math.max(2, Math.round(2 * keuze.r.schaal))
                        radius: 1
                        color: tekening.vol
                    }
                }
            }
        }

        Column {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: tekening.bottom
            anchors.topMargin: Math.round(10 * keuze.r.schaal)
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            spacing: 2
            Text {
                width: parent.width
                text: tegel.t.kop
                textFormat: Text.PlainText
                horizontalAlignment: Text.AlignHCenter
                color: keuze.o.tekst
                font.pixelSize: Math.round(13 * keuze.r.schaal)
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                text: tegel.t.uitleg
                textFormat: Text.PlainText
                horizontalAlignment: Text.AlignHCenter
                color: keuze.o.tekst2
                font.pixelSize: Math.round(11 * keuze.r.schaal)
                elide: Text.ElideRight
            }
        }

        // Zo staat het nu: een vinkje rechtsboven.
        Rectangle {
            visible: tegel.nu
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: 6
            width: Math.round(18 * keuze.r.schaal)
            height: width
            radius: width / 2
            color: keuze.o.accent
            Text {
                anchors.centerIn: parent
                text: "✓"
                color: keuze.o.accentTekst
                font.pixelSize: Math.round(11 * keuze.r.schaal)
                font.bold: true
            }
        }

        MouseArea {
            id: muis
            anchors.fill: parent
            hoverEnabled: true
            enabled: keuze.kan
            onClicked: keuze.kies(tegel.nummer)
        }
    }
}
