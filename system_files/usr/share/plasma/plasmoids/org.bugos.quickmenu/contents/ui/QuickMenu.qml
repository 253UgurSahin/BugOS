// BugOS snelmenu - de belangrijkste knoppen in één paneel (rechtsonder op de taakbalk).
//
// Step 6 of the redesign, like the control centre of a phone: on top two large tiles (Wi-Fi and Bluetooth, with the
// network name or on/off under the name and an arrow to their settings page), then round buttons (Do not disturb,
// Dark, Night light, Game mode) with the name below, then a card with the volume and (on a laptop) brightness
// sliders, and at the bottom the battery, the pencil (choose which buttons you see) and the gear (Settings).
// Right-click (or press and hold) a round button to open its settings page; clicking the speaker mutes or unmutes.
// When something plays (any MPRIS player: Music, Firefox, Spotify, ...) a media card sits above the sliders: the cover,
// the title and artist, and previous / play-pause / next. Clicking the cover or the title brings the player forward.
// Only plain QtQuick, so it can be tested outside Plasma. The shell (Shell.qml) and Plasma (main.qml) both use
// this file.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: snel
    // 'Grote letters' (KDE: 10 punten gewoon, 12 groot): de letters hier groeien mee (U067).
    // In Plasma zet main.qml dit via Kirigami.Theme (dat verandert meteen mee, Qt.application.font niet) (U084).
    property real schaal: Qt.application.font.pointSize > 0
        ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1

    // Status van "bugos-start-data --snel".
    property var status: ({})
    property bool nederlands: true
    // Een pictogram: in de schil een Image (image://icon), in Plasma een Kirigami.Icon. 'wit' = wit maken (op een
    // rode knop die aan staat).
    property Component icoonTekenaar: Image {
        property string naam: ""
        property bool wit: false
        property bool eigen: false   // an app's own (coloured) icon: keep its colours
        // '?wit': de schil (bugos-shell, Pictogram in main.cpp) kleurt het pictogram dan wit, zonder shader.
        // '?kleur=': the lines in the menu's text colour (light on dark). The colour in the URL also makes a switch
        // between light and dark load the icon again (a QML Image keeps a picture under its URL).
        source: naam === "" ? "" : "image://icon/" + naam
            + (wit ? "?wit" : eigen ? "" : "?kleur=" + String(snel.tekst).slice(-6))
        sourceSize.width: width * 2
        sourceSize.height: height * 2
    }

    signal zet(string wat, string waarde)
    signal open(string wat)   // "instellingen" of een pagina: wifi, bluetooth, geluid, meldingen, scherm, energie
    signal klaar()            // close the menu (after bringing a player forward)

    // Nog geen status binnen? Dan zeggen we dat, in plaats van grijze knoppen.
    readonly property bool leeg: Object.keys(status).length === 0

    // Aanpassen (het potlood): alle knoppen staan er, een klik verbergt of toont er een.
    property bool bewerken: false
    // Wat je net koos, tot bugos-start-data het terugmeldt (anders sprong een knop even terug).
    property var verborgenNu: null
    readonly property var verborgen: verborgenNu !== null ? verborgenNu : alsLijst(status.verborgen)
    onStatusChanged: if (verborgenNu !== null && alsLijst(status.verborgen).join(",") === verborgenNu.join(","))
                         verborgenNu = null
    // Een lijst uit de status (JSON: een echte lijst; uit C++/Python: een QVariantList); iets anders telt als leeg.
    function alsLijst(x) { return x && typeof x !== "string" && typeof x.length === "number" ? Array.from(x) : [] }
    function isVerborgen(wat) { return verborgen.indexOf(wat) >= 0 }
    function wisselVerborgen(wat) {
        const lijst = verborgen.filter(x => x !== wat)
        if (!isVerborgen(wat))
            lijst.push(wat)
        verborgenNu = lijst
        zet("verborgen", lijst.join(","))
    }
    // The player of the media card (bugos-start-data: media), or null. Play/pause shows at once (speeltNu) until the
    // status says the same.
    readonly property var media: status.media && typeof status.media === "object" && status.media.titel
                                 ? status.media : null
    property var speeltNu: null
    readonly property bool speelt: speeltNu !== null ? speeltNu : (media !== null && media.speelt === true)
    onMediaChanged: if (media === null || media.speelt === speeltNu) speeltNu = null
    function mediaDoe(actie) {
        if (media === null)
            return
        if (actie === "PlayPause")
            speeltNu = !speelt
        zet("media", actie + ":" + media.naam)
    }

    // Dicht en weer open: niet meer in de aanpasstand.
    onVisibleChanged: if (!visible) bewerken = false

    // Huisstijl: dezelfde kleuren en maten als de BugOS-apps (Design.qml wordt gemaakt uit bugos_ui.py)
    readonly property bool donker: palette.window.hslLightness < 0.5
    readonly property Design o: Design { donker: snel.donker; zwart: snel.donker && palette.window.hslLightness < 0.02 }
    readonly property color rood: o.accent
    readonly property color tekst: o.tekst
    readonly property color tekst2: o.tekst2

    function tr(nl, en) { return nederlands ? nl : en }

    readonly property int binnen: 16          // de rand binnenin
    readonly property int knopHoogte: 52      // the large Wi-Fi and Bluetooth tiles
    readonly property int rondMaat: 46        // the round buttons
    implicitWidth: Math.round(360 + 60 * (schaal - 1))
    implicitHeight: kolom.implicitHeight
    color: palette.window
    SystemPalette { id: palette; colorGroup: SystemPalette.Active }

    ColumnLayout {
        id: kolom
        anchors.fill: parent
        spacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.margins: snel.binnen
            Layout.bottomMargin: 8
            spacing: 14

            // Alleen tijdens het aanpassen: wat je nu kunt doen.
            Label {
                objectName: "aanpasUitleg"
                visible: snel.bewerken
                Layout.fillWidth: true
                text: snel.tr("Klik op een knop om hem te verbergen of terug te zetten.",
                              "Click a button to hide it or bring it back.")
                wrapMode: Text.WordWrap
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }

            // Wi-Fi and Bluetooth: large tiles with what they are connected to (step 6).
            GridLayout {
                id: tegels
                Layout.fillWidth: true
                visible: groteTegel1.visible || groteTegel2.visible
                columns: 2
                columnSpacing: 8
                // kortWaarom/waarom: wat een grijze knop zegt (A-02). bugos-start-data --snel geeft null als de computer
                // het niet heeft: geen wifi-kaart, geen bluetooth.
                SnelKnop {
                    id: groteTegel1
                    // No Wi-Fi in this computer but internet over a cable: the tile says that (it said "No Wi-Fi" in
                    // grey while the internet worked, VM test 2026-12-11). A click opens the network settings.
                    readonly property bool viaKabel: (snel.status.wifi === null || snel.status.wifi === undefined)
                                                     && snel.status.internet === "kabel"
                    groot: true
                    wat: "wifi"
                    stand: viaKabel ? true : snel.status.wifi
                    alleenOpenen: viaKabel
                    icoon: viaKabel ? "bugos-internet" : "network-wireless"
                    tekst: viaKabel ? "Ethernet" : snel.tr("Wifi", "Wi-Fi")
                    extra: "wifi"
                    // The network you are on (bugos-start-data: wifi_naam), else on or off.
                    onderTekst: viaKabel ? snel.tr("Verbonden met internet", "Connected to the internet")
                              : aan && snel.status.wifi_naam ? snel.status.wifi_naam : aanUit
                    kortWaarom: snel.tr("Geen wifi", "No Wi-Fi")
                    waarom: snel.tr("Deze computer heeft geen wifi. Met een kabel werkt internet gewoon.",
                                    "This computer has no Wi-Fi. Internet over a cable still works.")
                }
                SnelKnop {
                    id: groteTegel2
                    groot: true
                    wat: "bluetooth"; icoon: "network-bluetooth"; tekst: "Bluetooth"; extra: "bluetooth"
                    onderTekst: aanUit
                    kortWaarom: snel.tr("Geen bluetooth", "No Bluetooth")
                    waarom: snel.tr("Deze computer heeft geen bluetooth.", "This computer has no Bluetooth.")
                }
            }
            // The round buttons. Right-click or press and hold opens their settings page (extra).
            GridLayout {
                id: rondjes
                Layout.fillWidth: true
                columns: 4
                columnSpacing: 4
                SnelKnop { wat: "niet_storen"; icoon: "notifications-disabled"; tekst: snel.tr("Niet storen", "Do not disturb"); extra: "meldingen" }
                SnelKnop { wat: "donker"; icoon: "contrast"; tekst: snel.tr("Donker", "Dark") }
                SnelKnop { wat: "nachtlicht"; icoon: "night-light"; tekst: snel.tr("Nachtlampje", "Night light"); extra: "scherm" }
                SnelKnop { wat: "spel"; icoon: "input-gamepad"; tekst: snel.tr("Game-modus", "Game mode") }
            }

            // Alles verborgen: zeg hoe je ze terugkrijgt.
            Label {
                objectName: "allesVerborgen"
                visible: !snel.bewerken && !snel.leeg && snel.verborgen.length >= 6
                Layout.fillWidth: true
                text: snel.tr("Je hebt alle knoppen verborgen. Met het potlood hieronder zet je ze terug.",
                              "You hid all buttons. Use the pencil below to bring them back.")
                wrapMode: Text.WordWrap
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }

            // What plays now (step 6): the cover, the title and artist, and the three buttons.
            Rectangle {
                id: mediaKaart
                objectName: "mediaKaart"
                Layout.fillWidth: true
                visible: snel.media !== null && !snel.bewerken
                implicitHeight: 64
                radius: snel.o.rKaart
                color: snel.o.knop

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 10
                    spacing: 6

                    // The cover and the names: a click brings the player forward (when it can).
                    AbstractButton {
                        id: naarSpeler
                        objectName: "mediaNaarVoren"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.topMargin: 8
                        Layout.bottomMargin: 8
                        enabled: snel.media !== null && snel.media.naar_voren === true
                        hoverEnabled: true
                        readonly property string speler: snel.media ? (snel.media.app || snel.media.titel) : ""
                        Accessible.name: snel.tr(speler + " openen", "Open " + speler)
                        Accessible.description: snel.media ? snel.media.titel + (snel.media.artiest ? ", " + snel.media.artiest : "") : ""
                        onClicked: { snel.mediaDoe("Raise"); snel.klaar() }
                        Keys.onReturnPressed: clicked()
                        Keys.onEnterPressed: clicked()
                        background: Rectangle {
                            radius: 8
                            color: naarSpeler.enabled && (naarSpeler.hovered || naarSpeler.visualFocus) ? snel.o.knopHover : "transparent"
                            border.width: naarSpeler.visualFocus ? 2 : 0   // only from the keyboard, not after a click
                            border.color: snel.rood
                        }
                        contentItem: RowLayout {
                            spacing: 10
                            // The cover; without one (or until it loads) the player's own icon on a tile.
                            Rectangle {
                                Layout.preferredWidth: 48
                                Layout.preferredHeight: 48
                                Layout.leftMargin: 0
                                radius: snel.o.rKnop
                                color: snel.o.vlak
                                Image {
                                    id: hoes
                                    objectName: "mediaHoes"
                                    anchors.fill: parent
                                    source: snel.media ? snel.media.kunst : ""
                                    sourceSize.width: 96
                                    sourceSize.height: 96
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                    visible: status === Image.Ready
                                }
                                // Round corners for the cover: the four corners painted over in the colour behind it.
                                // (A Canvas works with every renderer, also without a graphics card; a mask effect
                                // does not.)
                                Canvas {
                                    id: hoeken
                                    anchors.fill: parent
                                    visible: hoes.visible
                                    readonly property color achter: naarSpeler.enabled && (naarSpeler.hovered || naarSpeler.visualFocus)
                                                                    ? snel.o.knopHover : snel.o.knop
                                    readonly property real r: parent.radius
                                    onAchterChanged: requestPaint()
                                    onRChanged: requestPaint()
                                    onPaint: {
                                        const c = getContext("2d")
                                        c.reset()
                                        c.fillStyle = achter
                                        c.fillRule = Qt.OddEvenFill   // the rectangle minus the rounded one
                                        c.beginPath()
                                        c.rect(0, 0, width, height)
                                        c.roundedRect(0, 0, width, height, r, r)
                                        c.fill()
                                    }
                                }
                                Loader {
                                    anchors.centerIn: parent
                                    width: 26; height: 26
                                    visible: hoes.status !== Image.Ready
                                    sourceComponent: snel.icoonTekenaar
                                    onLoaded: {
                                        if (item.hasOwnProperty("eigen")) item.eigen = Qt.binding(() => !!(snel.media && snel.media.icoon))
                                        item.naam = Qt.binding(() => snel.media && snel.media.icoon ? snel.media.icoon : "audio-x-generic")
                                    }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Label {
                                    objectName: "mediaTitel"
                                    Layout.fillWidth: true
                                    text: snel.media ? snel.media.titel : ""
                                    elide: Text.ElideRight
                                    font.pixelSize: Math.round(13 * snel.schaal)
                                    font.weight: Font.DemiBold
                                    color: snel.tekst
                                }
                                Label {
                                    objectName: "mediaArtiest"
                                    Layout.fillWidth: true
                                    // The artist, and the player when it is not obvious (Firefox, Spotify).
                                    text: !snel.media ? "" : [snel.media.artiest, snel.media.app].filter(x => !!x).join(" · ")
                                    visible: text !== ""
                                    elide: Text.ElideRight
                                    font.pixelSize: Math.round(12 * snel.schaal)
                                    color: snel.tekst2
                                }
                            }
                        }
                    }

                    MediaKnop {
                        objectName: "mediaVorige"
                        actie: "Previous"; icoon: "media-skip-backward"
                        naam: snel.tr("Vorige", "Previous")
                        visible: snel.media !== null && snel.media.kan !== false
                        enabled: snel.media !== null && snel.media.vorige === true
                    }
                    MediaKnop {
                        objectName: "mediaSpeel"
                        actie: "PlayPause"; groot: true
                        icoon: snel.speelt ? "media-playback-pause" : "media-playback-start"
                        naam: snel.speelt ? snel.tr("Pauze", "Pause") : snel.tr("Afspelen", "Play")
                        visible: snel.media !== null && snel.media.kan !== false
                    }
                    MediaKnop {
                        objectName: "mediaVolgende"
                        actie: "Next"; icoon: "media-skip-forward"
                        naam: snel.tr("Volgende", "Next")
                        visible: snel.media !== null && snel.media.kan !== false
                        enabled: snel.media !== null && snel.media.volgende === true
                    }
                }
            }

            // Volume en (op een laptop) de helderheid van het scherm, samen op een kaart (step 6)
            Rectangle {
                Layout.fillWidth: true
                visible: !snel.bewerken
                implicitHeight: schuiven.implicitHeight + 12
                radius: snel.o.rKaart
                color: snel.o.knop
                ColumnLayout {
                    id: schuiven
                    anchors.fill: parent
                    anchors.margins: 6
                    anchors.rightMargin: 14
                    spacing: 0
                SchuifRij {
                    wat: "volume"
                    icoon: snel.status.stil ? "audio-volume-muted"
                         : (snel.status.volume || 0) < 34 ? "audio-volume-low"
                         : (snel.status.volume || 0) < 67 ? "audio-volume-medium" : "audio-volume-high"
                    naam: snel.tr("Volume", "Volume")
                    naar: "geluid"
                    meerNaam: snel.tr("Meer over geluid", "More about sound")
                    // Op het luidsprekertje klikken: geluid uit of weer aan (zoals Windows).
                    knopNaam: snel.status.stil ? snel.tr("Geluid aan", "Unmute") : snel.tr("Geluid uit", "Mute")
                    onIcoonGeklikt: snel.zet("stil", snel.status.stil ? "uit" : "aan")
                }
                SchuifRij {
                    wat: "helderheid"
                    icoon: "brightness-high"
                    naam: snel.tr("Helderheid", "Brightness")
                    naar: "scherm"
                    meerNaam: snel.tr("Meer over het scherm", "More about the display")
                    minimum: 5
                }
                }
            }
        }

        // De balk onderaan: batterij links, potlood en tandwiel rechts.
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: snel.binnen - 8
            Layout.rightMargin: snel.binnen
            Layout.bottomMargin: 12
            spacing: 6

            Label {
                objectName: "evenKijken"
                visible: snel.leeg
                Layout.leftMargin: 8
                text: snel.tr("Even kijken…", "One moment…")
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }

            // Batterij (alleen op een laptop): klikken opent Instellingen > Energie.
            AbstractButton {
                id: batterij
                objectName: "batterij"
                visible: typeof snel.status.batterij === "number"
                hoverEnabled: true
                implicitHeight: 32
                implicitWidth: batterijRij.implicitWidth + 16
                readonly property int procent: snel.status.batterij || 0
                Accessible.name: snel.status.laadt
                      ? snel.tr("Batterij " + procent + "%, wordt opgeladen", "Battery " + procent + "%, charging")
                      : snel.tr("Batterij " + procent + "%", "Battery " + procent + "%")
                ToolTip.visible: hovered
                ToolTip.text: snel.tr("Energie-instellingen", "Power settings")
                ToolTip.delay: 500
                onClicked: snel.open("energie")
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: 8
                    color: batterij.hovered || batterij.activeFocus ? snel.o.knopHover : "transparent"
                    border.width: batterij.activeFocus ? 2 : 0
                    border.color: snel.rood
                }
                contentItem: Item {
                    RowLayout {
                        id: batterijRij
                        anchors.centerIn: parent
                        spacing: 8
                        Loader {
                            Layout.preferredWidth: 18
                            Layout.preferredHeight: 18
                            sourceComponent: snel.icoonTekenaar
                            onLoaded: item.naam = Qt.binding(() => snel.batterijIcoon(batterij.procent, snel.status.laadt === true))
                        }
                        Label {
                            text: snel.status.laadt ? snel.tr(batterij.procent + "% · wordt opgeladen", batterij.procent + "% · charging")
                                                    : batterij.procent + "%"
                            color: snel.tekst2
                            font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                        }
                    }
                }
            }

            Item { Layout.fillWidth: true }

            // Het potlood: kies welke knoppen je ziet. Tijdens het aanpassen staat er 'Klaar'.
            AbstractButton {
                id: potlood
                objectName: "aanpassen"
                visible: !snel.leeg
                hoverEnabled: true
                implicitHeight: 32
                implicitWidth: snel.bewerken ? klaarTekst.implicitWidth + 28 : 32
                Accessible.name: snel.bewerken ? snel.tr("Klaar met aanpassen", "Done editing")
                                               : snel.tr("Snelmenu aanpassen", "Edit quick menu")
                ToolTip.visible: hovered && !snel.bewerken
                ToolTip.text: Accessible.name
                ToolTip.delay: 500
                onClicked: snel.bewerken = !snel.bewerken
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: 8
                    color: snel.bewerken ? snel.rood
                         : (potlood.hovered || potlood.activeFocus ? snel.o.knopHover : "transparent")
                    border.width: potlood.activeFocus ? 2 : 0
                    border.color: snel.bewerken ? "white" : snel.rood   // white on the red 'Done', like a red tile
                }
                contentItem: Item {
                    Loader {
                        visible: !snel.bewerken
                        anchors.centerIn: parent
                        width: 18; height: 18
                        sourceComponent: snel.icoonTekenaar
                        onLoaded: item.naam = "document-edit"
                    }
                    Label {
                        id: klaarTekst
                        visible: snel.bewerken
                        anchors.centerIn: parent
                        text: snel.tr("Klaar", "Done")
                        color: "white"
                        font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                        font.weight: Font.DemiBold
                    }
                }
            }

            AbstractButton {
                id: tandwiel
                objectName: "tandwiel"
                implicitWidth: 32; implicitHeight: 32
                hoverEnabled: true
                // 'Alle instellingen' heet in het startmenu de KDE-app; dit is BugOS Instellingen (U324)
                Accessible.name: snel.tr("Instellingen", "Settings")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                ToolTip.delay: 500
                onClicked: snel.open("instellingen")
                Keys.onReturnPressed: clicked()   // ook met Enter, zoals de andere knoppen (U135)
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: snel.o.rKnop
                    color: tandwiel.hovered || tandwiel.activeFocus ? snel.o.knopHover : snel.o.knop
                    border.width: tandwiel.activeFocus ? 2 : 0
                    border.color: snel.rood
                }
                contentItem: Item {
                    Loader { anchors.centerIn: parent; width: 18; height: 18; sourceComponent: snel.icoonTekenaar; onLoaded: item.naam = "configure" }
                }
            }
        }
    }

    // Het pictogram van de batterij bij een percentage (de namen van het pictogramthema: battery-040, -charging).
    function batterijIcoon(procent, laadt) {
        const stap = Math.max(0, Math.min(100, Math.round(procent / 20) * 20))
        const naam = "battery-" + ("00" + stap).slice(-3)
        return laadt ? naam + "-charging" : naam
    }

    // Een rij met een schuif (volume, helderheid). Verborgen als de computer het niet heeft.
    component SchuifRij: RowLayout {
        id: rij
        property string wat
        property string icoon
        property string naam
        property string naar
        property string meerNaam
        property string knopNaam: ""     // leeg: het pictogram is geen knop
        property int minimum: 0
        signal icoonGeklikt()
        Layout.fillWidth: true
        objectName: wat
        visible: typeof snel.status[wat] === "number"
        spacing: 6

        AbstractButton {
            id: icoonKnop
            implicitWidth: 32; implicitHeight: 32
            enabled: rij.knopNaam !== ""
            hoverEnabled: true
            Accessible.name: rij.knopNaam !== "" ? rij.knopNaam : rij.naam
            ToolTip.visible: hovered && rij.knopNaam !== ""
            ToolTip.text: rij.knopNaam
            ToolTip.delay: 500
            onClicked: rij.icoonGeklikt()
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
            // Right-click: the settings page (sound, display), like the round buttons.
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.RightButton
                onClicked: snel.open(rij.naar)
            }
            background: Rectangle {
                radius: 8
                color: icoonKnop.enabled && (icoonKnop.hovered || icoonKnop.activeFocus) ? snel.o.knopHover : "transparent"
                border.width: icoonKnop.activeFocus ? 2 : 0
                border.color: snel.rood
            }
            contentItem: Item {
                Loader {
                    anchors.centerIn: parent
                    width: 18; height: 18
                    sourceComponent: snel.icoonTekenaar
                    onLoaded: item.naam = Qt.binding(() => rij.icoon)
                }
            }
        }
        Slider {
            id: schuif
            Layout.fillWidth: true
            from: rij.minimum
            to: 100
            stepSize: 5
            wheelEnabled: true   // ook met het scrollwieltje, zoals het volume van KDE (U348)
            implicitHeight: 32   // anders 0 hoog in sommige stijlen, en dan kun je er niet op klikken
            Accessible.name: rij.naam
            // The value while you drag or point at it (the card has no room for a fixed percentage).
            ToolTip.visible: pressed || hovered
            ToolTip.text: Math.round(value) + "%"
            ToolTip.delay: pressed ? 0 : 600
            // Wat je koos, onthouden: bij loslaten zet de status-koppeling de oude waarde even terug,
            // dus daar mogen we niet uit lezen. En de status pas weer overnemen als hij is bijgewerkt.
            property real teSturen: 0
            property bool vasthouden: false
            onMoved: { teSturen = value; vasthouden = true; verzend.restart(); loslaten.restart() }
            Binding { target: schuif; property: "value"; value: snel.status[rij.wat] || 0
                      when: !schuif.pressed && !schuif.vasthouden }
            Timer { id: verzend; interval: 150; onTriggered: snel.zet(rij.wat, String(Math.round(schuif.teSturen))) }
            Timer { id: loslaten; interval: 2500; onTriggered: schuif.vasthouden = false }
            background: Rectangle {
                x: schuif.leftPadding
                y: schuif.topPadding + schuif.availableHeight / 2 - height / 2
                width: schuif.availableWidth
                // A thicker track, filled in the text colour (step 6).
                height: 6
                radius: 3
                color: snel.donker ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(0, 0, 0, 0.12)
                Rectangle {
                    width: schuif.handle.x - schuif.leftPadding + schuif.handle.width / 2
                    height: parent.height
                    radius: 3
                    color: snel.tekst
                }
            }
            // The handle is a round end of the filled part; it grows when you point at it, grab it or focus it.
            handle: Rectangle {
                readonly property int maat: schuif.pressed || schuif.hovered || schuif.activeFocus ? 16 : 12
                x: schuif.leftPadding + schuif.visualPosition * (schuif.availableWidth - width)
                y: schuif.topPadding + schuif.availableHeight / 2 - height / 2
                width: maat; height: maat; radius: maat / 2
                color: snel.tekst
                border.width: schuif.activeFocus ? 2 : 0
                border.color: snel.rood
                Behavior on width { NumberAnimation { duration: 90 } }
            }
        }
    }

    // A button of the media card: previous and next are quiet, play/pause is a red circle with a white icon.
    component MediaKnop: AbstractButton {
        id: mk
        property string actie
        property string icoon
        property string naam
        property bool groot: false
        implicitWidth: groot ? 38 : 32
        implicitHeight: implicitWidth
        Layout.alignment: Qt.AlignVCenter
        hoverEnabled: true
        Accessible.name: naam
        ToolTip.visible: hovered
        ToolTip.text: naam
        ToolTip.delay: 500
        onClicked: snel.mediaDoe(actie)
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        scale: pressed ? 0.94 : 1.0
        Behavior on scale { NumberAnimation { duration: 90 } }
        background: Rectangle {
            radius: width / 2
            color: mk.groot ? (mk.hovered ? snel.o.accentHover : snel.rood)
                 : (mk.hovered || mk.visualFocus ? snel.o.knopHover : "transparent")
            // A red ring around the button that has the keyboard focus (not after a click); around the red one with a
            // gap, so that it stays visible (the same as the main buttons in the apps).
            Rectangle {
                anchors.fill: parent
                anchors.margins: mk.groot ? -3 : 0
                radius: width / 2
                color: "transparent"
                visible: mk.visualFocus
                border.width: 2
                border.color: snel.rood
            }
        }
        contentItem: Item {
            opacity: mk.enabled ? 1 : 0.4
            Loader {
                anchors.centerIn: parent
                width: mk.groot ? 18 : 16; height: width
                sourceComponent: snel.icoonTekenaar
                onLoaded: {
                    if (item.hasOwnProperty("wit")) item.wit = mk.groot   // first: then the icon loads only once
                    item.naam = Qt.binding(() => mk.icoon)
                }
            }
        }
    }

    // Klein pijltje (›): opent de bijbehorende pagina van Instellingen.
    component Pijltje: AbstractButton {
        id: pijl
        property string naar
        property color kleur: snel.tekst2
        property color zweef: snel.o.knopHover
        implicitWidth: 30; implicitHeight: 30
        hoverEnabled: true
        Accessible.name: snel.tr("Meer", "More")
        ToolTip.visible: hovered
        ToolTip.text: Accessible.name
        ToolTip.delay: 500
        onClicked: snel.open(naar)
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        background: Rectangle {
            radius: 8
            color: pijl.hovered || pijl.activeFocus ? pijl.zweef : "transparent"
            border.width: pijl.activeFocus ? 2 : 0   // (U135)
            border.color: snel.rood
        }
        contentItem: Label {
            text: "›"
            color: pijl.kleur
            font.pixelSize: Math.round(18 * snel.schaal)
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }

    // Een knop van het snelmenu: klik = aan/uit. Two shapes (step 6):
    //  - groot (Wi-Fi, Bluetooth): a wide tile with the icon, the name and a second line (network name, on/off or why
    //    it is grey), and an arrow (›) to its settings page;
    //  - round (the rest): a circle with the name below; right-click or press and hold opens its settings page.
    //
    // A-02 (VM-test): het pijltje (›) zat vroeger in de 'background' van de knop. Dat ligt ONDER de knop, dus de klik
    // ging naar de knop zelf. Daarom zijn de knop (links) en het pijltje (rechts) twee broertjes naast elkaar. Het
    // pijltje werkt ook als de knop grijs is: Instellingen > Wifi legt dan uit wat er is.
    // Een grijze knop zegt ook waarom ('Geen wifi'), en een uitleg bij het aanwijzen.
    component SnelKnop: Item {
        id: vak
        property string wat
        property string icoon
        property string tekst
        property string extra: ""
        property bool groot: false
        property string onderTekst: ""   // the second line of a large tile
        readonly property string aanUit: aan ? snel.tr("Aan", "On") : snel.tr("Uit", "Off")
        // Waarom de knop grijs is: kort eronder en een hele zin bij het aanwijzen.
        property string kortWaarom: snel.tr("Niet beschikbaar", "Not available")
        property string waarom: snel.tr("Dit kan op deze computer niet.", "This is not available on this computer.")
        property var stand: snel.status[wat]
        // Only opens its settings page (the cable tile: there is nothing to switch on or off).
        property bool alleenOpenen: false
        readonly property bool aan: stand === true && !snel.bewerken
        // null of ontbrekend = deze computer heeft het niet (bijv. geen wifi-kaart)
        readonly property bool beschikbaar: stand !== null && stand !== undefined
        // Alleen 'niet beschikbaar' zeggen als de status er al is; daarvoor staat er 'Even kijken…' onderaan.
        readonly property bool zonder: !snel.leeg && !beschikbaar
        readonly property bool verborgen: snel.isVerborgen(wat)
        objectName: "tegel-" + wat
        visible: snel.bewerken || !verborgen
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        implicitHeight: groot ? snel.knopHoogte : snel.rondMaat + 6 + naamTekst.implicitHeight

        // Aanwijzen werkt ook op een uitgeschakelde knop niet; een HoverHandler op het Item zelf wel.
        HoverHandler { id: zweven }
        ToolTip.visible: vak.zonder && !snel.bewerken && zweven.hovered && !pijl.hovered
        ToolTip.text: vak.waarom
        ToolTip.delay: 300

        // The button itself: a rounded tile or a circle; red when it is on.
        Rectangle {
            id: vlak
            width: vak.groot ? parent.width : snel.rondMaat
            height: vak.groot ? snel.knopHoogte : snel.rondMaat
            x: vak.groot ? 0 : (parent.width - width) / 2
            radius: vak.groot ? snel.o.rKaart : width / 2
            opacity: snel.bewerken ? (vak.verborgen ? 0.45 : 1) : (vak.beschikbaar || snel.leeg ? 1 : 0.5)
            color: vak.aan ? (knop.hovered || pijl.hovered ? snel.o.accentHover : snel.rood)
                 : (knop.hovered || pijl.hovered ? snel.o.knopHover : snel.o.knop)
            Behavior on color { ColorAnimation { duration: 120 } }
        }

        AbstractButton {
            id: knop
            objectName: "knop-" + vak.wat
            x: vlak.x
            width: pijl.visible ? vlak.width - pijl.width : vlak.width
            height: vlak.height
            enabled: vak.beschikbaar || snel.bewerken
            hoverEnabled: true
            Accessible.name: snel.bewerken ? (vak.verborgen ? snel.tr("Tonen: ", "Show: ") : snel.tr("Verbergen: ", "Hide: ")) + vak.tekst
                                           : vak.tekst
            Accessible.description: vak.zonder ? vak.waarom : (vak.groot ? vak.onderTekst : "")
            Accessible.checkable: !snel.bewerken
            Accessible.checked: vak.aan
            onClicked: snel.bewerken ? snel.wisselVerborgen(vak.wat)
                     : vak.alleenOpenen ? snel.open(vak.extra) : snel.zet(vak.wat, vak.aan ? "uit" : "aan")
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
            // A round button has no arrow: press and hold (touch) opens its settings page instead.
            onPressAndHold: if (!vak.groot && vak.extra !== "" && !snel.bewerken) snel.open(vak.extra)
            scale: pressed ? 0.96 : 1.0
            Behavior on scale { NumberAnimation { duration: 90 } }
            background: Rectangle {
                radius: vlak.radius
                color: "transparent"
                border.width: knop.activeFocus ? 2 : 0
                border.color: vak.aan ? "white" : snel.rood
            }
            contentItem: Item {
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: vak.groot ? 14 : 0
                    spacing: 10
                    opacity: vlak.opacity
                    Loader {
                        Layout.alignment: vak.groot ? Qt.AlignVCenter : Qt.AlignCenter
                        Layout.preferredWidth: 20
                        Layout.preferredHeight: 20
                        sourceComponent: snel.icoonTekenaar
                        onLoaded: {
                            // A binding: the tile can change its icon later (Wi-Fi -> Ethernet once the status is in).
                            item.naam = Qt.binding(() => vak.icoon)
                            // Wit op een rode (aan) knop
                            if (item.hasOwnProperty("wit")) item.wit = Qt.binding(() => vak.aan)
                        }
                    }
                    ColumnLayout {
                        visible: vak.groot
                        Layout.fillWidth: true
                        spacing: 0
                        Label {
                            text: vak.tekst
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            font.pixelSize: Math.round(13 * snel.schaal)
                            font.weight: Font.DemiBold
                            color: vak.aan ? "white" : snel.tekst
                        }
                        Label {
                            objectName: vak.groot ? "waarom-" + vak.wat : ""
                            text: vak.zonder && !snel.bewerken ? vak.kortWaarom : vak.onderTekst
                            visible: text !== ""
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            font.pixelSize: Math.round(12 * snel.schaal)
                            color: vak.aan ? Qt.rgba(1, 1, 1, 0.85) : snel.tekst2
                        }
                    }
                }
            }
            // Right-click: the settings page (also on a round button, which has no arrow).
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.RightButton
                enabled: vak.extra !== "" && !snel.bewerken
                onClicked: snel.open(vak.extra)
            }
        }

        // Pijltje naar de bijbehorende pagina van Instellingen (bijv. een netwerk kiezen): only on a large tile.
        // Naast de knop, dus de klik komt hier en niet bij de knop. Niet grijs met de knop mee (A-02).
        Pijltje {
            id: pijl
            objectName: "pijl-" + vak.wat
            visible: vak.groot && vak.extra !== "" && !snel.bewerken
            enabled: !snel.leeg
            naar: vak.extra
            x: vlak.width - width - 4
            y: (vlak.height - height) / 2
            height: vlak.height - 8
            width: 30
            kleur: vak.aan ? "white" : snel.tekst2
            zweef: vak.aan ? Qt.rgba(1, 1, 1, 0.18) : snel.o.knopHover
            Accessible.name: snel.tr("Meer over ", "More about ") + vak.tekst.toLowerCase()
        }

        // Tijdens het aanpassen: een rondje met − (verbergen) of + (terugzetten).
        Rectangle {
            visible: snel.bewerken
            width: 20; height: 20; radius: 10
            x: vlak.x + vlak.width - width / 2 - (vak.groot ? 4 : 2)
            y: -6
            color: vak.verborgen ? snel.rood : snel.o.vlak
            border.width: 1
            border.color: vak.verborgen ? snel.rood : snel.o.randSterk
            Label {
                anchors.centerIn: parent
                anchors.verticalCenterOffset: -1
                text: vak.verborgen ? "+" : "−"
                color: vak.verborgen ? "white" : snel.tekst
                font.pixelSize: Math.round(14 * snel.schaal)
                font.weight: Font.DemiBold
            }
        }

        // The name under a round button; for a grey one the reason ('Geen wifi').
        Label {
            id: naamTekst
            visible: !vak.groot && (!vak.zonder || snel.bewerken)
            y: snel.rondMaat + 6
            width: parent.width
            text: vak.tekst
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            font.pixelSize: Math.round(12 * snel.schaal)
            color: snel.bewerken && vak.verborgen ? snel.tekst2 : snel.tekst
        }
        Label {
            objectName: vak.groot ? "" : "waarom-" + vak.wat
            visible: !vak.groot && vak.zonder && !snel.bewerken
            y: snel.rondMaat + 6
            width: parent.width
            text: vak.kortWaarom
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            font.pixelSize: Math.round(12 * snel.schaal)
            color: snel.tekst2
        }
    }
}
