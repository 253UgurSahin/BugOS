// BugOS snelmenu - koppeling met de taakbalk van Plasma.
// Het eigenlijke paneel staat in QuickMenu.qml.
// Rechtermuisknop: "Wifi en internet", "Geluidsinstellingen" en "Instellingen openen" (de taakbalk staat op slot,
// dus zonder deze regels was er helemaal geen menu).

import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    property var status: ({})
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }

    preferredRepresentation: compactRepresentation
    toolTipMainText: nederlands ? "Snelmenu" : "Quick menu"
    toolTipSubText: nederlands ? "Wifi, geluid, bluetooth en meer" : "Wi-Fi, sound, Bluetooth and more"
    Plasmoid.icon: "preferences-system"

    P5Support.DataSource {
        id: opdracht
        engine: "executable"
        connectedSources: []
        onNewData: (bron, data) => {
            if (bron.indexOf("bugos-start-data --zet ") === 0) {   // a change answered (also when it failed)
                root.zetBezig = Math.max(0, root.zetBezig - 1)
                root.zetKlaar++
            } else if (bron === root.lezen) {
                const oud = root.zetBezig > 0 || root.zetKlaarBijLezen !== root.zetKlaar
                root.zetKlaarBijLezen = -1
                if (oud) {   // read before a change was done: it would show the state from before that change
                    disconnectSource(bron)
                    return
                }
            }
            if (bron.indexOf("bugos-start-data") === 0 && data["exit code"] === 0 && data["stdout"]) {
                try {
                    const fresh = JSON.parse(data["stdout"])
                    for (const key of fresh.late || [])   // not read in time (a busy computer): keep what it showed
                        if (key in root.status) fresh[key] = root.status[key]
                    root.status = fresh
                } catch (e) { console.warn("BugOS snelmenu:", e) }
            }
            disconnectSource(bron)
        }
    }
    function voerUit(cmd) { opdracht.connectSource(cmd) }
    // Read the quick settings, and change one (--zet answers with the new state). A read that started before a change
    // was answered can come back after that answer with the state from before the change (the tile flipped back for
    // up to 5 seconds, and a second click undid it): such a read is dropped. One read runs at a time (same source).
    readonly property string lezen: "bugos-start-data --snel"
    property int zetBezig: 0
    property int zetKlaar: 0
    property int zetKlaarBijLezen: -1
    function snelLezen() {
        if (zetKlaarBijLezen < 0)
            zetKlaarBijLezen = zetKlaar
        voerUit(lezen)
    }
    function snelZet(wat, waarde) {
        const cmd = "bugos-start-data --zet " + aanhalen(wat) + " " + aanhalen(waarde)
        if (opdracht.connectedSources.indexOf(cmd) < 0)   // the same change still running: no second answer comes
            zetBezig++
        voerUit(cmd)
    }
    // De opdracht gaat via een shell: zet elke waarde tussen enkele aanhalingstekens (zoals het startmenu).
    function aanhalen(tekst) { return "'" + String(tekst).replace(/'/g, "'\\''") + "'" }

    // Niet "Alle instellingen": die naam heeft KDE Instellingen al (build_files/style.sh).
    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: root.tr("Wifi en internet", "Wi-Fi and internet")
            icon.name: "network-wireless"
            onTriggered: root.voerUit("bugos-start-data --start instelling:wifi")
        },
        PlasmaCore.Action {
            text: root.tr("Geluidsinstellingen", "Sound settings")
            icon.name: "audio-volume-high"
            onTriggered: root.voerUit("bugos-start-data --start instelling:geluid")
        },
        PlasmaCore.Action {
            text: root.tr("Instellingen openen", "Open Settings")
            icon.name: "bugos-settings"
            // 'start' = de startpagina. Leeg ('instelling:') liet een open Instellingen op de pagina waar het
            // stond (bugos-settings tweede_start wisselt alleen als er een pagina meekomt) (B-23, VM-test).
            onTriggered: root.voerUit("bugos-start-data --start instelling:start")
        }
    ]

    Component.onCompleted: snelLezen()
    // Closed: the next time it opens on the buttons again (not in edit mode or in a list).
    onExpandedChanged: {
        if (expanded)
            snelLezen()
        else if (root.fullRepresentationItem && root.fullRepresentationItem.reset)
            root.fullRepresentationItem.reset()
    }
    Timer { interval: 5000; repeat: true; running: root.expanded; onTriggered: root.snelLezen() }

    compactRepresentation: MouseArea {
        id: knop
        hoverEnabled: true
        activeFocusOnTab: true
        Accessible.name: root.toolTipMainText
        Accessible.role: Accessible.Button
        // Bij het indrukken sluit Plasma een open menu al (de focus gaat weg): onthoud hoe het was, anders gaat het bij
        // het loslaten meteen weer open en kun je het met de knop nooit sluiten (U203).
        property bool wasOpen: false
        onPressed: wasOpen = root.expanded
        onClicked: root.expanded = !wasOpen
        Keys.onReturnPressed: root.expanded = !root.expanded
        Keys.onEnterPressed: root.expanded = !root.expanded
        Keys.onSpacePressed: root.expanded = !root.expanded
        Layout.minimumWidth: Kirigami.Units.iconSizes.medium
        Layout.minimumHeight: Kirigami.Units.iconSizes.medium
        // Eigen BugOS-icoon: twee schuifjes.
        // Precies even groot als de pictogrammen van het systeemvak ernaast (22 px).
        // Vroeger vulde het de ruimte min een marge; Kirigami rondde dat af naar een
        // kleinere maat, waardoor het schuifje maar 14 x 12 px werd naast een bel van 20 x 22.
        Kirigami.Icon {
            anchors.centerIn: parent
            // Zo groot als de pictogrammen in het systeemvak van Windows 11 (16), niet groter dan de rest.
            readonly property int maat: Math.min(Kirigami.Units.iconSizes.small, parent.width, parent.height)
            width: maat
            height: maat
            roundToIconSize: false
            source: Qt.resolvedUrl("../icons/bugos-quickmenu.svg")
            isMask: true
            color: Kirigami.Theme.textColor
            active: knop.containsMouse || root.expanded || knop.activeFocus
        }
    }

    fullRepresentation: QuickMenu {
        schaal: Kirigami.Theme.defaultFont.pointSize > 0
            ? Math.min(1.5, Math.max(1, Kirigami.Theme.defaultFont.pointSize / 10)) : 1
        Layout.preferredWidth: Kirigami.Units.gridUnit * 22
        Layout.preferredHeight: implicitHeight
        color: "transparent"
        status: root.status
        nederlands: root.nederlands
        icoonTekenaar: Kirigami.Icon {
            property string naam: ""
            property bool wit: false
            property bool eigen: false   // an app's own icon (media card): Kirigami keeps its colours anyway
            source: naam
            isMask: wit
            // Wit op een rode (aan) tegel, anders gewoon de tekstkleur (zoals overal).
            color: wit ? "white" : Kirigami.Theme.textColor
        }
        photos: "file://"
        onZet: (wat, waarde) => root.snelZet(wat, waarde)
        onKlaar: root.expanded = false
        onOpen: wat => {
            // "instellingen" = de startpagina van BugOS Instellingen, anders één pagina (wifi, geluid, ...).
            // Via bugos-start-data (zoals het startmenu): dat start Instellingen los van Plasma, zodat het
            // niet meegaat als het snelmenu stopt, en een tweede klik ook weer werkt.
            // Altijd een pagina meesturen, ook voor de startpagina ('start'): stond Instellingen al open (bijv. op
            // Geluid), dan wisselt bugos-settings alleen van pagina als er een meekomt. Met '' bleef het op Geluid
            // staan in plaats van de startpagina te tonen (B-23, VM-test).
            const pagina = wat === "instellingen" ? "start" : wat
            root.voerUit("bugos-start-data --start " + root.aanhalen("instelling:" + pagina))
            root.expanded = false
        }
    }
}
