// BugOS startmenu - koppeling met de taakbalk van Plasma.
// Het eigenlijke menu staat in StartMenu.qml.

import QtQuick
import QtQuick.Layouts
import QtQuick.Window   // Screen: de hoogte van het scherm, voor de hoogte van het menu (A-05)
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    property var gegevens: ({ apps: [], favorieten: [], recent: [], gebruiker: { naam: "" }, taakbalk_kan: false })
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0

    preferredRepresentation: compactRepresentation
    toolTipMainText: "Start"
    toolTipSubText: nederlands ? "Apps, bestanden en aan/uit" : "Apps, files and power"
    Plasmoid.icon: "bugos-logo"

    // Een opdracht uitvoeren en (optioneel) het antwoord lezen.
    P5Support.DataSource {
        id: opdracht
        engine: "executable"
        connectedSources: []
        onNewData: (bron, data) => {
            // Gewoon 'bugos-start-data', en de opdrachten uit het menu van de rechtermuisknop die daarna de nieuwe
            // gegevens geven (vastmaken/losmaken aan Start of de taakbalk): dan staat de tegel er meteen bij.
            if (root.geeftGegevens(bron)) {
                if (data["exit code"] === 0 && data["stdout"]) {
                    try { root.gegevens = JSON.parse(data["stdout"]) } catch (e) { console.warn("BugOS startmenu:", e) }
                } else {
                    console.warn("BugOS startmenu: bugos-start-data gaf niets terug", data["stderr"] || "")
                }
            }
            if (bron.startsWith("timeout 10 bugos-start-data --find ")) {
                let answer = null
                try { answer = JSON.parse(data["stdout"]) } catch (e) { console.warn("BugOS start menu: search:", e) }
                root.filesFound(answer)
            }
            disconnectSource(bron)
        }
    }
    signal filesFound(var answer)   // of the search in Start (StartMenu.findFiles)
    function voerUit(cmd) { opdracht.connectSource(cmd) }
    function geeftGegevens(bron) {
        return bron === "bugos-start-data" || /^bugos-start-data --(vastzetten|losmaken|taakbalk|forget|order|folders) /.test(bron)
    }
    function aanhalen(tekst) { return "'" + String(tekst).replace(/'/g, "'\\''") + "'" }

    onExpandedChanged: if (root.expanded) voerUit("bugos-start-data")
    Component.onCompleted: voerUit("bugos-start-data")

    // Rechtermuisknop op Start: de snelle lijst van Windows (Win+X), met Taakbeheer.
    // Alleen op de Start-knop zelf: een app in het geopende menu heeft zijn eigen menu (StartMenu.qml, appMenu),
    // dat de rechtermuisknop aanneemt, zodat Plasma deze lijst daar niet meer laat zien.
    // De eigen regels van Plasma (aanpassen, verwijderen) staan er niet onder: taakbalk en bureaublad staan op
    // slot (bugos-panel, functie slot). Voor gevorderden: 'bugos-panel bewerken aan'.
    function tr(nl, en) { return nederlands ? nl : en }
    function startApp(desktop) { voerUit("bugos-start-data --start " + aanhalen("/usr/share/applications/" + desktop)) }
    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: root.tr("Taakbeheer", "Task Manager")
            icon.name: "bugos-task-manager"
            onTriggered: root.startApp("bugos-task-manager.desktop")
        },
        PlasmaCore.Action {
            text: root.tr("Instellingen", "Settings")
            icon.name: "bugos-settings"
            onTriggered: root.startApp("bugos-settings.desktop")
        },
        PlasmaCore.Action {
            text: root.tr("Bestanden", "Files")
            icon.name: "bugos-files"
            onTriggered: root.startApp("bugos-files.desktop")
        },
        PlasmaCore.Action {
            text: root.tr("Terminal", "Terminal")
            icon.name: "bugos-terminal"
            onTriggered: root.startApp("bugos-terminal.desktop")
        },
        PlasmaCore.Action {
            text: root.tr("Probleemoplossing", "Troubleshoot")
            icon.name: "bugos-help"
            onTriggered: root.startApp("bugos-help.desktop")
        }
    ]

    // Search next to Start (step 6): "vak" a search field, "knop" a round search button, "uit" none (the default)
    // (Settings > Appearance > Taskbar, through bugos-panel; contents/config/main.xml). On a vertical taskbar there is
    // no room: only Start. Both open the menu, whose search field has the cursor (StartMenu.terugNaarBegin), so
    // typing searches at once.
    readonly property bool liggend: Plasmoid.formFactor !== PlasmaCore.Types.Vertical
    readonly property string zoeken: liggend ? (Plasmoid.configuration.zoeken || "uit") : "uit"

    compactRepresentation: RowLayout {
        id: compact
        spacing: Kirigami.Units.smallSpacing
        Layout.minimumWidth: implicitWidth
        Layout.minimumHeight: Kirigami.Units.iconSizes.medium

        MouseArea {
            id: knop
            Layout.fillHeight: true
            Layout.preferredWidth: root.liggend ? height : Kirigami.Units.iconSizes.medium
            Layout.fillWidth: !root.liggend
            Layout.minimumWidth: Kirigami.Units.iconSizes.medium
            hoverEnabled: true
            activeFocusOnTab: true
            Accessible.name: "Start"
            Accessible.role: Accessible.Button
            // Bij het indrukken sluit Plasma een open menu al (de focus gaat weg): onthoud hoe het was, anders gaat het bij
            // het loslaten meteen weer open en kun je het met de knop nooit sluiten (U203).
            property bool wasOpen: false
            onPressed: wasOpen = root.expanded
            onClicked: root.expanded = !wasOpen
            Keys.onReturnPressed: root.expanded = !root.expanded
            Keys.onEnterPressed: root.expanded = !root.expanded
            Keys.onSpacePressed: root.expanded = !root.expanded
            // Zonder roundToIconSize: false rondt Kirigami de ~28 px ruimte af naar 22,
            // en dan wordt het lieveheersbeestje maar 16 x 20 px: veel kleiner dan de tegels.
            Kirigami.Icon {
                anchors.centerIn: parent
                readonly property int maat: Math.min(Kirigami.Units.iconSizes.medium, parent.width, parent.height)
                width: maat
                height: maat
                roundToIconSize: false
                source: "bugos-logo"
                active: knop.containsMouse || root.expanded || knop.activeFocus
            }
        }

        // The search field or round search button. A MouseArea like Start itself (same open/close rule, U203).
        MouseArea {
            id: zoekKnop
            objectName: "zoekKnop"
            visible: root.zoeken === "vak" || root.zoeken === "knop"
            readonly property bool vak: root.zoeken === "vak"
            Layout.alignment: Qt.AlignVCenter
            Layout.preferredHeight: Math.round(compact.height * 0.72)
            Layout.preferredWidth: vak ? Kirigami.Units.gridUnit * 10 : Layout.preferredHeight
            hoverEnabled: true
            activeFocusOnTab: true
            Accessible.name: root.tr("Zoeken", "Search")
            Accessible.role: Accessible.Button
            property bool wasOpen: false
            onPressed: wasOpen = root.expanded
            onClicked: root.expanded = !wasOpen
            Keys.onReturnPressed: root.expanded = !root.expanded
            Keys.onEnterPressed: root.expanded = !root.expanded
            Keys.onSpacePressed: root.expanded = !root.expanded
            Rectangle {
                anchors.fill: parent
                radius: height / 2
                color: Kirigami.Theme.textColor
                opacity: zoekKnop.containsMouse || root.expanded ? 0.14 : 0.08
                Behavior on opacity { NumberAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
            }
            Rectangle {
                anchors.fill: parent
                radius: height / 2
                color: "transparent"
                border.width: zoekKnop.activeFocus ? 2 : 0
                border.color: Kirigami.Theme.highlightColor
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: zoekKnop.vak ? Math.round(parent.height * 0.4) : 0
                spacing: Kirigami.Units.smallSpacing * 2
                Kirigami.Icon {
                    Layout.alignment: zoekKnop.vak ? Qt.AlignVCenter : Qt.AlignCenter
                    Layout.preferredWidth: Kirigami.Units.iconSizes.small
                    Layout.preferredHeight: Kirigami.Units.iconSizes.small
                    source: "edit-find"
                    opacity: 0.75
                }
                Text {
                    visible: zoekKnop.vak
                    color: Kirigami.Theme.textColor
                    font: Kirigami.Theme.defaultFont
                    Layout.fillWidth: true
                    text: root.tr("Zoeken", "Search")
                    opacity: 0.75
                    elide: Text.ElideRight
                }
            }
        }
    }

    fullRepresentation: StartMenu {
        id: menu
        schaal: Kirigami.Theme.defaultFont.pointSize > 0
            ? Math.min(1.5, Math.max(1, Kirigami.Theme.defaultFont.pointSize / 10)) : 1
        // Verhouding zoals het startmenu van Windows 11: breed en een vaste ruime hoogte (StartMenu.qml, vasteHoogte).
        Layout.preferredWidth: Kirigami.Units.gridUnit * 36
        Layout.preferredHeight: implicitHeight
        Layout.minimumWidth: Kirigami.Units.gridUnit * 24
        // Ook het minimum op de echte hoogte (A-05/A-06, VM-test): met 'minimumHeight: 420' maakte Plasma de pop-up
        // in de VM maar ~450 px hoog (de voorkeurshoogte telde niet mee), en dan viel 'Recent geopend' eronder weg.
        Layout.minimumHeight: implicitHeight
        Layout.maximumHeight: implicitHeight
        // Nooit hoger dan het scherm min de taakbalk en wat ruimte: 680 op 1280x800, op een groter scherm hooguit 720.
        // Screen is het scherm waar het menu op staat (0 zolang Plasma dat nog niet weet: dan 680).
        maxHoogte: Screen.height > 0 ? Math.max(420, Math.min(720, Screen.height - 120)) : 680
        gegevens: root.gegevens
        nederlands: root.nederlands
        // In Plasma nobody keeps the list of apps you used last (bugos-shell does that, Shell.qml recentApps), so
        // "Recently used", the default of bugos-shell, would stay empty here: Plasma shows All apps below Pinned.
        belowPinned: "all"
        color: "transparent"
        icoonTekenaar: Kirigami.Icon {
            property string naam: ""
            source: naam
            roundToIconSize: false   // de gevraagde maat (46) en niet afronden naar 32
        }
        photos: "file://"
        onStart: pad => root.voerUit("bugos-start-data --start " + root.aanhalen(pad))
        onOpenBestand: pad => root.voerUit("bugos-start-data --open " + root.aanhalen(pad))
        onFindFiles: text => root.voerUit("timeout 10 bugos-start-data --find " + root.aanhalen(text))
        onShowInFolder: path => root.voerUit("bugos-start-data --show " + root.aanhalen(path))
        onAanUit: actie => root.voerUit("bugos-start-data --aan-uit " + root.aanhalen(actie))
        // Het menu van de rechtermuisknop op een app (StartMenu.qml, appMenu). Elke waarde tussen
        // aanhalingstekens (aanhalen): een naam met een ' of ; erin wordt nooit een eigen opdracht.
        onAppActie: (pad, actie) => root.voerUit("bugos-start-data --actie " + root.aanhalen(pad) + " " + root.aanhalen(actie))
        onVastzetten: (id, aan) => root.voerUit("bugos-start-data " + (aan ? "--vastzetten " : "--losmaken ") + root.aanhalen(id))
        onTaakbalk: (id, aan) => root.voerUit("bugos-start-data --taakbalk " + (aan ? "vastmaken " : "losmaken ") + root.aanhalen(id))
        onVerwijderApp: flatpak => root.voerUit("bugos-start-data --verwijder " + root.aanhalen(flatpak))
        onQuarantaine: pad => root.voerUit("bugos-start-data --quarantaine " + root.aanhalen(pad))
        onOpenStore: appId => root.voerUit("bugos-start-data --store " + root.aanhalen(appId))
        onSearchStore: text => root.voerUit("bugos-start-data --store-search " + root.aanhalen(text))
        onSearchWeb: text => root.voerUit("bugos-start-data --web " + root.aanhalen(text))
        onOpenBin: root.voerUit("bugos-start-data --bin")
        onOpenCalendar: root.voerUit("bugos-start-data --start instelling:tijd")   // (Plasma's own calendar is not ours to open)
        onForgetFile: path => root.voerUit("bugos-start-data --forget " + root.aanhalen(path))
        onPinOrder: ids => root.voerUit("bugos-start-data --order " + ids.map(root.aanhalen).join(" "))
        onSaveFolders: folders => root.voerUit("bugos-start-data --folders " + root.aanhalen(JSON.stringify(folders)))
        onSluiten: root.expanded = false
        Connections {
            target: root
            function onExpandedChanged() { if (root.expanded) menu.terugNaarBegin() }
            function onFilesFound(answer) { menu.filesFound(answer) }
        }
    }
}
