// BugOS snelmenu - de belangrijkste knoppen in één paneel (rechtsonder op de taakbalk).
//
// Step 6 of the redesign, like the control centre of a phone: on top two large tiles (Wi-Fi and Bluetooth, with the
// network name or on/off under the name and an arrow to their settings page), then round buttons (Do not disturb,
// Dark, Night light, Game mode, and whatever you added) with the name below, then a card with the volume and (on a
// laptop) brightness sliders, and at the bottom the battery, the pencil (edit) and the gear (Settings).
// Right-click (or press and hold) a button to open its settings page; clicking the speaker mutes or unmutes.
// When something plays (any MPRIS player: Music, Firefox, Spotify, ...) a media card sits above the sliders: the cover,
// the title and artist, and previous / play-pause / next. Clicking the cover or the title brings the player forward.
//
// Like Windows 11's quick settings:
//  - the arrow next to the volume slider opens the list of sound outputs (speakers, headphones, a screen over HDMI,
//    a Bluetooth headset); a click makes one the default and everything that plays follows it;
//  - edit mode (the pencil): every button has an unpin badge, 'Add' lists the buttons you can add (only those this
//    computer supports), drag a button to move it, 'Done' keeps it. The choice is saved through bugos-start-data
//    (--zet tiles) in ~/.config/bugos/snelmenu.json;
//  - some buttons open a short list in the menu itself (Power mode, Project, Accessibility, Keyboard layout, VPN).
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
    signal klaar()            // close the menu (after bringing a player forward, or Snip)

    // Nog geen status binnen? Dan zeggen we dat, in plaats van grijze knoppen.
    readonly property bool leeg: Object.keys(status).length === 0

    // Edit mode (the pencil): unpin badges, Add, drag to move.
    property bool bewerken: false
    // A list inside the menu instead of the buttons: "geluid" (sound outputs), "toevoegen" (Add, in edit mode), or
    // the list of a button (power_mode, project, accessibility, keyboard, vpn). "" = the buttons.
    property string pagina: ""
    onBewerkenChanged: pagina = ""

    // ------------------------------------------------------------------ which buttons, in what order
    readonly property var standaardTegels: ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "spel"]
    readonly property var extraTegels: ["airplane", "mic_mute", "power_mode", "energy_saver", "keep_awake", "snip",
                                        "hotspot", "keyboard", "project", "accessibility", "vpn"]
    readonly property var groteTegels: ["wifi", "bluetooth"]
    // What you just chose, until bugos-start-data reports it back (otherwise a button jumped back for a moment).
    property var tegelsNu: null
    // The pinned buttons in your order: the status ('tiles'), or from an older bugos-start-data the standard buttons
    // minus the ones it says are hidden ('verborgen').
    readonly property var vastgezet: tegelsNu !== null ? tegelsNu
        : status.tiles !== undefined && status.tiles !== null ? alsLijst(status.tiles)
        : standaardTegels.filter(w => alsLijst(status.verborgen).indexOf(w) < 0)
    // The arrow next to the volume slider: only with more than one sound output.
    readonly property bool uitgangenKiesbaar: alsLijst(status.outputs).length > 1
    onStatusChanged: {
        if (tegelsNu !== null && alsLijst(status.tiles).join(",") === tegelsNu.join(","))
            tegelsNu = null
        if (keuzeNu !== null && keuzeKlopt())
            keuzeNu = null
        if (typeof status.fout === "string" && status.fout !== "") {
            fout = status.fout
            foutWeg.restart()
        }
    }
    // A list from the status (JSON: a real list; from C++/Python: a QVariantList); anything else is empty.
    function alsLijst(x) { return x && typeof x !== "string" && typeof x.length === "number" ? Array.from(x) : [] }
    function isVerborgen(wat) { return vastgezet.indexOf(wat) < 0 }
    // A standard button is always there (grey with the reason when this computer lacks it); an added button only
    // when the computer supports it.
    function kanTonen(wat) { return standaardTegels.indexOf(wat) >= 0 || beschikbaar(wat) }
    readonly property var groteZichtbaar: vastgezet.filter(w => groteTegels.indexOf(w) >= 0)
    readonly property var rondeZichtbaar: vastgezet.filter(w => groteTegels.indexOf(w) < 0 && kanTonen(w))
    readonly property var toeTeVoegen: standaardTegels.concat(extraTegels).filter(w => isVerborgen(w) && kanTonen(w))

    function zetVast(lijst) {
        tegelsNu = lijst
        zet("tiles", lijst.join(","))
    }
    function maakLos(wat) { zetVast(vastgezet.filter(x => x !== wat)) }
    function voegToe(wat) { if (isVerborgen(wat)) zetVast(vastgezet.concat([wat])) }
    // Edit mode: put 'wat' where 'naar' is (drag), the others shift up or down.
    function verplaats(wat, naar) {
        const van = vastgezet.indexOf(wat), doel = vastgezet.indexOf(naar)
        if (van < 0 || doel < 0 || van === doel)
            return
        const lijst = vastgezet.filter(x => x !== wat)
        lijst.splice(lijst.indexOf(naar) + (van < doel ? 1 : 0), 0, wat)
        zetVast(lijst)
    }
    // One step back or forward within its own group (Ctrl+arrow keys in edit mode).
    function schuif(wat, stap) {
        const groep = groteTegels.indexOf(wat) >= 0 ? groteZichtbaar : rondeZichtbaar
        const i = groep.indexOf(wat)
        if (i >= 0 && i + stap >= 0 && i + stap < groep.length)
            verplaats(wat, groep[i + stap])
    }
    // A button was dropped at point p (in the coordinates of its grid): move it to the button that lies there.
    function laatLos(wat, grid, p) {
        const groep = groteTegels.indexOf(wat) >= 0 ? groteZichtbaar : rondeZichtbaar
        for (const kind of grid.children) {
            if (kind.visible && kind.wat !== wat && groep.indexOf(kind.wat) >= 0
                    && p.x >= kind.x && p.x < kind.x + kind.width && p.y >= kind.y && p.y < kind.y + kind.height) {
                verplaats(wat, kind.wat)
                return
            }
        }
    }

    // ------------------------------------------------------------------ the buttons themselves
    // The state of a button from the status: true/false (on/off), null (this computer cannot), or for a button
    // with a list the value behind it.
    function stand(wat) {
        const s = status[wat]
        if (wat === "keyboard")
            return s && alsLijst(s.layouts).length > 1 ? s : null
        if (wat === "vpn")
            return s && alsLijst(s.connections).length > 0 ? s : null
        return s
    }
    function beschikbaar(wat) { const s = stand(wat); return s !== null && s !== undefined }
    function isAan(wat) {
        const s = stand(wat)
        if (wat === "power_mode")
            return typeof s === "string" && s !== "balanced"
        if (wat === "accessibility")
            return !!s && Object.keys(s).some(k => s[k] === true)
        if (wat === "vpn")
            return !!s && alsLijst(s.connections).some(c => c.active)
        return s === true
    }
    readonly property var energieNamen: ({
        "power-saver": tr("Energiebesparing", "Power saver"), "balanced": tr("Gebalanceerd", "Balanced"),
        "performance": tr("Prestaties", "Performance") })
    // Icon, name, settings page (right-click, press and hold) and kind of a button:
    //   schakel = on/off, lijst = opens its list in the menu, actie = does something once and closes the menu.
    function tegel(wat) {
        const s = stand(wat)
        switch (wat) {
        case "niet_storen": return { icoon: "notifications-disabled", tekst: tr("Niet storen", "Do not disturb"), extra: "meldingen", soort: "schakel" }
        case "donker": return { icoon: "contrast", tekst: tr("Donker", "Dark"), extra: "uiterlijk", soort: "schakel" }
        case "nachtlicht": return { icoon: "night-light", tekst: tr("Nachtlampje", "Night light"), extra: "scherm", soort: "schakel" }
        case "spel": return { icoon: "input-gamepad", tekst: tr("Game-modus", "Game mode"), extra: "spelen", soort: "schakel" }
        case "airplane": return { icoon: "airplane-mode", tekst: tr("Vliegtuigstand", "Airplane mode"), extra: "wifi", soort: "schakel" }
        case "mic_mute": return { icoon: s === true ? "audio-input-microphone-muted" : "audio-input-microphone",
                                  tekst: tr("Microfoon uit", "Mute mic"), extra: "geluid", soort: "schakel" }
        case "power_mode": return { icoon: "power-profile-" + (typeof s === "string" ? s : "balanced"),
                                    tekst: energieNamen[s] || tr("Energiestand", "Power mode"), extra: "energie", soort: "lijst",
                                    naam: tr("Energiestand", "Power mode") }
        case "energy_saver": return { icoon: "battery-profile-powersave", tekst: tr("Energiebesparing", "Energy saver"), extra: "energie", soort: "schakel" }
        case "keep_awake": return { icoon: "system-suspend-inhibited", tekst: tr("Wakker houden", "Keep awake"), extra: "energie", soort: "schakel" }
        case "snip": return { icoon: "edit-cut", tekst: tr("Knippen", "Snip"), extra: "", soort: "actie" }
        case "hotspot": return { icoon: "network-wireless-hotspot", tekst: tr("Hotspot", "Hotspot"), extra: "wifi", soort: "schakel" }
        case "keyboard": {
            const l = s ? alsLijst(s.layouts)[s.current || 0] : null
            return { icoon: "input-keyboard", tekst: l ? l.name : tr("Toetsenbord", "Keyboard"), extra: "tijd", soort: "lijst",
                     naam: tr("Toetsenbordindeling", "Keyboard layout") }
        }
        case "project": return { icoon: "video-display", tekst: tr("Projecteren", "Project"), extra: "scherm", soort: "lijst" }
        case "accessibility": return { icoon: "preferences-desktop-accessibility", tekst: tr("Toegankelijkheid", "Accessibility"), extra: "zien", soort: "lijst" }
        case "vpn": {
            const actief = s ? alsLijst(s.connections).find(c => c.active) : null
            return { icoon: "network-vpn", tekst: actief ? actief.name : "VPN", extra: "wifi", soort: "lijst", naam: "VPN" }
        }
        }
        return { icoon: "", tekst: wat, extra: "", soort: "schakel" }
    }

    // ------------------------------------------------------------------ the lists inside the menu
    // What you just picked in a list, until the status says the same ({pagina: id} or for Accessibility {naam: bool}).
    property var keuzeNu: null
    function keuzeKlopt() {
        for (const r of rijen(pagina, true))
            if (keuzeNu[r.id] !== undefined && keuzeNu[r.id] !== r.gekozen)
                return false
        return true
    }
    function titel(p) {
        switch (p) {
        case "geluid": return tr("Geluidsuitvoer", "Sound output")
        case "toevoegen": return tr("Toevoegen", "Add")
        case "power_mode": return tr("Energiestand", "Power mode")
        case "project": return tr("Projecteren", "Project")
        case "accessibility": return tr("Toegankelijkheid", "Accessibility")
        case "keyboard": return tr("Toetsenbordindeling", "Keyboard layout")
        case "vpn": return "VPN"
        }
        return ""
    }
    // The link at the bottom of a list: [text, settings page].
    function meer(p) {
        switch (p) {
        case "geluid": return [tr("Meer volume-instellingen", "More volume settings"), "geluid"]
        case "power_mode": return [tr("Meer energie-instellingen", "More power settings"), "energie"]
        case "project": return [tr("Scherminstellingen", "Display settings"), "scherm"]
        case "accessibility": return [tr("Meer toegankelijkheidsinstellingen", "More accessibility settings"), "zien"]
        case "keyboard": return [tr("Toetsenbordinstellingen", "Keyboard settings"), "tijd"]
        case "vpn": return [tr("Netwerkinstellingen", "Network settings"), "wifi"]
        }
        return ["", ""]
    }
    // The rows of a list: {id, naam, detail, icoon, gekozen}. echt = without what you just picked (keuzeNu).
    function rijen(p, echt) {
        const s = status
        let uit = []
        if (p === "geluid")
            uit = alsLijst(s.outputs).map(o => ({ id: String(o.id), naam: o.name, detail: o.detail || "",
                                                  icoon: o.icon || "audio-speakers", gekozen: o["default"] === true }))
        else if (p === "power_mode")
            uit = ["power-saver", "balanced", "performance"].map(m => ({ id: m, naam: energieNamen[m], detail: "",
                                                                     icoon: "power-profile-" + m, gekozen: s.power_mode === m }))
        else if (p === "project" && s.project)
            uit = [{ id: "pc", naam: tr("Alleen pc-scherm", "PC screen only"), icoon: "video-display" },
                   { id: "duplicate", naam: tr("Dupliceren", "Duplicate"), icoon: "edit-copy" },
                   { id: "extend", naam: tr("Uitbreiden", "Extend"), icoon: "view-split-left-right" },
                   { id: "second", naam: tr("Alleen tweede scherm", "Second screen only"), icoon: "video-display" }]
                .map(r => Object.assign(r, { detail: "", gekozen: s.project.mode === r.id }))
        else if (p === "accessibility" && s.accessibility) {
            const a = s.accessibility
            uit = [{ id: "magnifier", naam: tr("Vergrootglas", "Magnifier"), icoon: "zoom-in" },
                   { id: "large_text", naam: tr("Grote tekst", "Large text"), icoon: "format-font-size-more" },
                   { id: "large_pointer", naam: tr("Grote aanwijzer", "Large pointer"), icoon: "input-mouse" },
                   { id: "sticky_keys", naam: tr("Plaktoetsen", "Sticky keys"), icoon: "input-keyboard" },
                   { id: "screen_reader", naam: tr("Schermlezer", "Screen reader"), icoon: "text-speak" }]
                .filter(r => typeof a[r.id] === "boolean")
                .map(r => Object.assign(r, { detail: "", gekozen: a[r.id] === true }))
        } else if (p === "keyboard" && s.keyboard)
            uit = alsLijst(s.keyboard.layouts).map((l, i) => ({ id: String(i), naam: l.name,
                                                                detail: (l.short || "").toUpperCase(), icoon: "input-keyboard",
                                                                gekozen: i === (s.keyboard.current || 0) }))
        else if (p === "vpn" && s.vpn)
            uit = alsLijst(s.vpn.connections).map(c => ({ id: c.id, naam: c.name, icoon: "network-vpn", gekozen: c.active === true,
                                                          detail: c.active ? tr("Verbonden", "Connected") : "" }))
        else if (p === "toevoegen")
            uit = toeTeVoegen.map(w => { const d = tegel(w)
                                         return { id: w, naam: groteTegels.indexOf(w) >= 0 ? (w === "wifi" ? tr("Wifi", "Wi-Fi") : "Bluetooth") : d.naam || d.tekst,
                                                  detail: "", icoon: w === "wifi" ? "network-wireless" : w === "bluetooth" ? "network-bluetooth" : d.icoon,
                                                  gekozen: false } })
        if (echt || keuzeNu === null)
            return uit
        const meerdere = p === "accessibility" || p === "vpn"
        return uit.map(r => Object.assign({}, r, { gekozen: keuzeNu[r.id] !== undefined ? keuzeNu[r.id]
                                                             : (meerdere ? r.gekozen : false) }))
    }
    // A row was clicked.
    function kies(id, gekozen) {
        if (pagina === "toevoegen") {
            voegToe(id)
            pagina = ""
            return
        }
        if (pagina === "accessibility") {
            keuzeNu = Object.assign({}, keuzeNu || {}, { [id]: !gekozen })
            zet("accessibility", id + ":" + (gekozen ? "uit" : "aan"))
            return
        }
        if (pagina === "vpn") {
            const k = {}
            k[id] = !gekozen
            keuzeNu = k
            zet("vpn", id)
            return
        }
        if (gekozen)
            return
        const k = {}
        k[id] = true
        keuzeNu = k
        zet(pagina === "geluid" ? "output" : pagina, id)
    }
    onPaginaChanged: keuzeNu = null

    // Back from a list; true when there was something to go back from (Escape in the shell).
    function terug() {
        if (pagina !== "") {
            pagina = ""
            return true
        }
        if (bewerken) {
            bewerken = false
            return true
        }
        return false
    }
    // The menu closed: next time it opens on the buttons, not in edit mode.
    function sluit() {
        bewerken = false
        pagina = ""
        tegelsNu = null   // the next status says what was saved
    }

    // A short line when something did not work ('fout' in the answer of bugos-start-data --zet).
    property string fout: ""
    Timer { id: foutWeg; interval: 6000; onTriggered: snel.fout = "" }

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
    onVisibleChanged: if (!visible) sluit()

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
            visible: snel.pagina === ""

            // Wi-Fi and Bluetooth: large tiles with what they are connected to (step 6), in your order.
            GridLayout {
                id: tegels
                objectName: "groteTegels"
                Layout.fillWidth: true
                visible: snel.groteZichtbaar.length > 0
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
            // The round buttons, in your order (each one finds its own place in the grid). Right-click or press and
            // hold opens their settings page (extra).
            GridLayout {
                id: rondjes
                objectName: "rondeTegels"
                Layout.fillWidth: true
                visible: snel.rondeZichtbaar.length > 0
                columns: 4
                columnSpacing: 4
                rowSpacing: 10
                SnelKnop { wat: "niet_storen" }
                SnelKnop { wat: "donker" }
                SnelKnop { wat: "nachtlicht" }
                SnelKnop { wat: "spel" }
                SnelKnop { wat: "airplane" }
                SnelKnop { wat: "mic_mute" }
                SnelKnop { wat: "power_mode" }
                SnelKnop { wat: "energy_saver" }
                SnelKnop { wat: "keep_awake" }
                SnelKnop { wat: "snip" }
                SnelKnop { wat: "hotspot" }
                SnelKnop { wat: "keyboard" }
                SnelKnop { wat: "project" }
                SnelKnop { wat: "accessibility" }
                SnelKnop { wat: "vpn" }
            }

            // Alles verborgen: zeg hoe je ze terugkrijgt.
            Label {
                objectName: "allesVerborgen"
                visible: !snel.bewerken && !snel.leeg && snel.groteZichtbaar.length + snel.rondeZichtbaar.length === 0
                Layout.fillWidth: true
                text: snel.tr("Je hebt alle knoppen verborgen. Met het potlood hieronder zet je ze terug.",
                              "You hid all buttons. Use the pencil below to bring them back.")
                wrapMode: Text.WordWrap
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }

            // Mobile hotspot on: the network and its password, so another device can join (like Windows).
            Label {
                objectName: "hotspotInfo"
                visible: !snel.bewerken && snel.status.hotspot === true && !!snel.status.hotspot_info
                         && !snel.isVerborgen("hotspot")
                Layout.fillWidth: true
                text: snel.status.hotspot_info
                      ? snel.tr("Hotspot: {ssid} · Wachtwoord: {ww}", "Hotspot: {ssid} · Password: {ww}")
                          .replace("{ssid}", snel.status.hotspot_info.ssid).replace("{ww}", snel.status.hotspot_info.password)
                      : ""
                elide: Text.ElideRight
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }

            // Something did not work (bugos-start-data --zet said why).
            Label {
                objectName: "foutMelding"
                visible: snel.fout !== ""
                Layout.fillWidth: true
                text: snel.fout
                wrapMode: Text.WordWrap
                color: snel.o.fout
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
                    anchors.rightMargin: snel.uitgangenKiesbaar ? 6 : 14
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
                    // The arrow of Windows 11: choose the sound output (only with more than one).
                    lijst: snel.uitgangenKiesbaar
                    lijstNaam: snel.tr("Geluidsuitvoer kiezen", "Select a sound output")
                    onLijstGeklikt: snel.pagina = "geluid"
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

        // A list inside the menu (Windows 11: the arrow at the volume slider): a back arrow and the title, the rows,
        // and a link to the settings page under it.
        ColumnLayout {
            id: lijstPagina
            objectName: "lijstPagina"
            Layout.fillWidth: true
            Layout.margins: snel.binnen
            Layout.topMargin: 10
            Layout.bottomMargin: 4
            spacing: 4
            visible: snel.pagina !== ""
            readonly property var rijen: snel.pagina === "" ? [] : snel.rijen(snel.pagina, false)

            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 4
                spacing: 4
                AbstractButton {
                    id: terugKnop
                    objectName: "terug"
                    implicitWidth: 32; implicitHeight: 32
                    hoverEnabled: true
                    Accessible.name: snel.tr("Terug", "Back")
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.name
                    ToolTip.delay: 500
                    onClicked: snel.pagina = ""
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                    background: Rectangle {
                        radius: 8
                        color: terugKnop.hovered || terugKnop.activeFocus ? snel.o.knopHover : "transparent"
                        border.width: terugKnop.activeFocus ? 2 : 0
                        border.color: snel.rood
                    }
                    contentItem: Label {
                        text: "‹"
                        color: snel.tekst
                        font.pixelSize: Math.round(22 * snel.schaal)
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
                Label {
                    objectName: "paginaTitel"
                    Layout.fillWidth: true
                    text: snel.titel(snel.pagina)
                    elide: Text.ElideRight
                    color: snel.tekst
                    font.pixelSize: Math.round(snel.o.letterRij * snel.schaal)
                    font.weight: Font.DemiBold
                }
            }

            Repeater {
                model: lijstPagina.rijen
                delegate: AbstractButton {
                    id: rij
                    required property var modelData
                    objectName: "rij-" + modelData.id
                    Layout.fillWidth: true
                    implicitHeight: Math.round((modelData.detail ? 48 : 40) * snel.schaal)
                    hoverEnabled: true
                    readonly property bool gekozen: modelData.gekozen === true
                    Accessible.role: snel.pagina === "toevoegen" ? Accessible.Button : Accessible.CheckBox
                    Accessible.name: modelData.naam
                    Accessible.description: modelData.detail
                    Accessible.checkable: snel.pagina !== "toevoegen"
                    Accessible.checked: gekozen
                    onClicked: snel.kies(modelData.id, gekozen)
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                    background: Rectangle {
                        radius: snel.o.rKnop
                        color: rij.gekozen ? snel.o.knop : rij.hovered || rij.activeFocus ? snel.o.knopHover : "transparent"
                        border.width: rij.activeFocus ? 2 : 0
                        border.color: snel.rood
                        // The chosen one: a short red bar on the left, like a selected item in Windows 11.
                        Rectangle {
                            visible: rij.gekozen
                            x: 0; width: 3; radius: 1.5
                            height: parent.height * 0.45
                            anchors.verticalCenter: parent.verticalCenter
                            color: snel.rood
                        }
                    }
                    contentItem: RowLayout {
                        spacing: 12
                        Loader {
                            Layout.leftMargin: 10
                            Layout.preferredWidth: 20
                            Layout.preferredHeight: 20
                            sourceComponent: snel.icoonTekenaar
                            onLoaded: item.naam = Qt.binding(() => rij.modelData.icoon)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            Label {
                                Layout.fillWidth: true
                                text: rij.modelData.naam
                                elide: Text.ElideRight
                                color: snel.tekst
                                font.pixelSize: Math.round(13 * snel.schaal)
                                font.weight: rij.gekozen ? Font.DemiBold : Font.Normal
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: rij.modelData.detail
                                elide: Text.ElideRight
                                color: snel.tekst2
                                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                            }
                        }
                        // Add: a plus; a switch-like list (Accessibility, VPN): a check when it is on.
                        Label {
                            Layout.rightMargin: 10
                            visible: snel.pagina === "toevoegen" || rij.gekozen
                            text: snel.pagina === "toevoegen" ? "+" : "✓"
                            color: snel.pagina === "toevoegen" ? snel.tekst2 : snel.rood
                            font.pixelSize: Math.round(16 * snel.schaal)
                            font.weight: Font.DemiBold
                        }
                    }
                }
            }
            Label {
                objectName: "lijstLeeg"
                visible: lijstPagina.rijen.length === 0
                Layout.fillWidth: true
                Layout.topMargin: 6
                Layout.bottomMargin: 6
                Layout.leftMargin: 10
                text: snel.pagina === "toevoegen" ? snel.tr("Alle knoppen staan al in het menu.", "All buttons are already in the menu.")
                                                 : snel.tr("Niets gevonden.", "Nothing found.")
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }
        }

        // De balk onderaan: batterij links, potlood en tandwiel rechts. In edit mode: Add and Done. Under a list: the
        // link to its settings page.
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

            // Under a list: 'More volume settings' and the like (Windows 11's link under the output list).
            AbstractButton {
                id: meerLink
                objectName: "meerInstellingen"
                readonly property var doel: snel.meer(snel.pagina)
                visible: snel.pagina !== "" && doel[1] !== ""
                hoverEnabled: true
                implicitHeight: 32
                implicitWidth: meerTekst.implicitWidth + 16
                Accessible.name: doel[0]
                onClicked: snel.open(doel[1])
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: 8
                    color: meerLink.hovered || meerLink.activeFocus ? snel.o.knopHover : "transparent"
                    border.width: meerLink.activeFocus ? 2 : 0
                    border.color: snel.rood
                }
                contentItem: Label {
                    id: meerTekst
                    text: meerLink.doel[0]
                    color: snel.o.accentGekozen
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                    font.weight: Font.DemiBold
                }
            }

            // Edit mode: Add (the buttons you can add, like Windows 11).
            AbstractButton {
                id: toevoegKnop
                objectName: "toevoegen"
                visible: snel.bewerken && snel.pagina === ""
                enabled: snel.toeTeVoegen.length > 0
                hoverEnabled: true
                implicitHeight: 32
                implicitWidth: toevoegRij.implicitWidth + 20
                Accessible.name: snel.tr("Knoppen toevoegen", "Add buttons")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                ToolTip.delay: 500
                onClicked: snel.pagina = "toevoegen"
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: 8
                    color: toevoegKnop.hovered || toevoegKnop.activeFocus ? snel.o.knopHover : snel.o.knop
                    border.width: toevoegKnop.activeFocus ? 2 : 0
                    border.color: snel.rood
                }
                contentItem: Item {
                    opacity: toevoegKnop.enabled ? 1 : 0.45
                    RowLayout {
                        id: toevoegRij
                        anchors.centerIn: parent
                        spacing: 6
                        Label {
                            text: "+"
                            color: snel.tekst
                            font.pixelSize: Math.round(16 * snel.schaal)
                        }
                        Label {
                            text: snel.tr("Toevoegen", "Add")
                            color: snel.tekst
                            font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                            font.weight: Font.DemiBold
                        }
                    }
                }
            }

            // Batterij (alleen op een laptop): klikken opent Instellingen > Energie.
            AbstractButton {
                id: batterij
                objectName: "batterij"
                visible: typeof snel.status.batterij === "number" && !snel.bewerken && snel.pagina === ""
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

            // Het potlood: edit mode. Tijdens het aanpassen staat er 'Klaar'.
            AbstractButton {
                id: potlood
                objectName: "aanpassen"
                visible: !snel.leeg && snel.pagina === ""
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
                visible: !snel.bewerken && snel.pagina === ""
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
        property bool lijst: false       // an arrow at the end that opens a list (the sound outputs)
        property string lijstNaam: ""
        signal icoonGeklikt()
        signal lijstGeklikt()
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
        // The arrow (›) after the volume slider; the other rows keep the same room, so the sliders line up.
        Pijltje {
            objectName: rij.wat === "volume" ? "uitgangKiezen" : ""
            visible: rij.lijst
            Accessible.name: rij.lijstNaam
            ToolTip.text: rij.lijstNaam
            onClicked: rij.lijstGeklikt()
        }
        Item {
            visible: !rij.lijst && snel.uitgangenKiesbaar
            implicitWidth: 30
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
        onClicked: if (naar !== "") snel.open(naar)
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

    // Een knop van het snelmenu. Two shapes (step 6):
    //  - groot (Wi-Fi, Bluetooth): a wide tile with the icon, the name and a second line (network name, on/off or why
    //    it is grey), and an arrow (›) to its settings page;
    //  - round (the rest): a circle with the name below; right-click or press and hold opens its settings page.
    // What a click does depends on its kind (soort): schakel = on/off, lijst = opens its list in the menu, actie =
    // does it once (Snip) and closes the menu.
    // In edit mode a click does nothing: the badge unpins it, and you drag it to another place (or Ctrl+arrow keys).
    //
    // A-02 (VM-test): het pijltje (›) zat vroeger in de 'background' van de knop. Dat ligt ONDER de knop, dus de klik
    // ging naar de knop zelf. Daarom zijn de knop (links) en het pijltje (rechts) twee broertjes naast elkaar. Het
    // pijltje werkt ook als de knop grijs is: Instellingen > Wifi legt dan uit wat er is.
    // Een grijze knop zegt ook waarom ('Geen wifi'), en een uitleg bij het aanwijzen.
    component SnelKnop: Item {
        id: vak
        property string wat
        // A round button takes its icon, name, settings page and kind from snel.tegel(); a large one sets its own.
        readonly property var d: snel.tegel(wat)
        property string icoon: d.icoon
        property string tekst: d.tekst
        property string extra: d.extra
        property string soort: d.soort
        property bool groot: false
        property string onderTekst: ""   // the second line of a large tile
        readonly property string aanUit: aan ? snel.tr("Aan", "On") : snel.tr("Uit", "Off")
        // Waarom de knop grijs is: kort eronder en een hele zin bij het aanwijzen.
        property string kortWaarom: snel.tr("Niet beschikbaar", "Not available")
        property string waarom: snel.tr("Dit kan op deze computer niet.", "This is not available on this computer.")
        property var stand: groot ? snel.status[wat] : snel.stand(wat)
        property bool isAan: groot ? stand === true : snel.isAan(wat)
        // Where it stands among the visible buttons of its group (-1: not pinned, or this computer cannot).
        readonly property int positie: (groot ? snel.groteZichtbaar : snel.rondeZichtbaar).indexOf(wat)
        visible: positie >= 0
        Layout.row: groot ? 0 : Math.floor(Math.max(positie, 0) / 4)
        Layout.column: groot ? Math.max(positie, 0) : Math.max(positie, 0) % 4
        // Only opens its settings page (the cable tile: there is nothing to switch on or off).
        property bool alleenOpenen: false
        readonly property bool aan: isAan && !snel.bewerken
        // null of ontbrekend = deze computer heeft het niet (bijv. geen wifi-kaart)
        readonly property bool beschikbaar: stand !== null && stand !== undefined
        // Alleen 'niet beschikbaar' zeggen als de status er al is; daarvoor staat er 'Even kijken…' onderaan.
        readonly property bool zonder: !snel.leeg && !beschikbaar
        readonly property bool verborgen: snel.isVerborgen(wat)
        readonly property bool sleept: slepen.active
        objectName: "tegel-" + wat
        // Large tiles share the row; round buttons are a quarter wide each, also when a row is not full.
        Layout.fillWidth: groot
        Layout.preferredWidth: groot ? 1 : Math.floor((snel.width - 2 * snel.binnen - 3 * 4) / 4)
        Layout.alignment: Qt.AlignTop   // a two-line name makes its row taller; the circles stay in line
        implicitHeight: groot ? snel.knopHoogte : snel.rondMaat + 6 + naamTekst.implicitHeight
        // While you drag it, the button follows the pointer above the others; it lands when you let go.
        z: sleept ? 10 : 0
        transform: Translate {
            x: vak.sleept ? slepen.activeTranslation.x : 0
            y: vak.sleept ? slepen.activeTranslation.y : 0
        }

        function klik() {
            if (snel.bewerken)
                return
            if (alleenOpenen)
                snel.open(extra)
            else if (soort === "lijst")
                snel.pagina = wat
            else if (soort === "actie") {
                snel.zet(wat, "aan")
                snel.klaar()
            } else
                snel.zet(wat, aan ? "uit" : "aan")
        }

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
            opacity: snel.bewerken ? 1 : (vak.beschikbaar || snel.leeg ? 1 : 0.5)
            color: vak.aan ? (knop.hovered || pijl.hovered ? snel.o.accentHover : snel.rood)
                 : (knop.hovered || pijl.hovered || vak.sleept ? snel.o.knopHover : snel.o.knop)
            border.width: vak.sleept ? 1 : 0
            border.color: snel.o.randSterk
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
            Accessible.name: vak.tekst
            Accessible.description: snel.bewerken ? snel.tr("Ctrl+pijltjestoets om te verplaatsen", "Ctrl+arrow keys to move")
                                  : vak.zonder ? vak.waarom : (vak.groot ? vak.onderTekst : "")
            Accessible.checkable: !snel.bewerken && vak.soort === "schakel"
            Accessible.checked: vak.aan
            onClicked: vak.klik()
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
            Keys.onPressed: event => {
                if (snel.bewerken && (event.modifiers & Qt.ControlModifier)
                        && (event.key === Qt.Key_Left || event.key === Qt.Key_Right)) {
                    snel.schuif(vak.wat, event.key === Qt.Key_Left ? -1 : 1)
                    event.accepted = true
                }
            }
            // A round button has no arrow: press and hold (touch) opens its settings page instead.
            onPressAndHold: if (!vak.groot && vak.extra !== "" && !snel.bewerken) snel.open(vak.extra)
            scale: pressed && !snel.bewerken ? 0.96 : 1.0
            Behavior on scale { NumberAnimation { duration: 90 } }
            // Edit mode: drag the button to another place. On the button itself, so it can take the press over from
            // the button once the pointer really moves.
            DragHandler {
                id: slepen
                target: null
                enabled: snel.bewerken
                property point laatst
                onCentroidChanged: if (active) laatst = centroid.scenePosition
                onActiveChanged: if (!active) snel.laatLos(vak.wat, vak.parent, vak.parent.mapFromItem(null, laatst.x, laatst.y))
            }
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

        // Edit mode: the unpin badge (like Windows 11). Unpinned buttons wait under Add.
        AbstractButton {
            id: losmaken
            objectName: "losmaken-" + vak.wat
            visible: snel.bewerken && !vak.sleept
            width: 22; height: 22
            x: vlak.x + vlak.width - width / 2 - (vak.groot ? 4 : 2)
            y: -7
            hoverEnabled: true
            Accessible.name: snel.tr("Losmaken: ", "Unpin: ") + vak.tekst
            ToolTip.visible: hovered
            ToolTip.text: snel.tr("Losmaken", "Unpin")
            ToolTip.delay: 500
            onClicked: snel.maakLos(vak.wat)
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
            background: Rectangle {
                radius: width / 2
                color: losmaken.hovered ? snel.o.knopHover : snel.o.vlak
                border.width: losmaken.activeFocus ? 2 : 1
                border.color: losmaken.activeFocus ? snel.rood : snel.o.randSterk
            }
            contentItem: Item {
                // An unpin mark drawn as a line (no icon needed): the same in the shell, Plasma and the tests.
                Rectangle {
                    anchors.centerIn: parent
                    width: 10; height: 2; radius: 1
                    color: snel.tekst
                }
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
            // Two lines at most ('Do not / disturb'), like Windows 11, instead of cutting the name off.
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: Math.round(12 * snel.schaal)
            color: snel.tekst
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
