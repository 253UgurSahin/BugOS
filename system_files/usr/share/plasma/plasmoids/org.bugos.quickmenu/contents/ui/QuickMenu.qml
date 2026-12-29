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
//  - some buttons open a short list in the menu itself (Power mode, Project, Accessibility, Keyboard layout, VPN);
//  - the arrow on the Wi-Fi and Bluetooth tiles opens the networks nearby and your devices: a click connects or disconnects.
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
        // '?fill=': the shell (Pictogram in main.cpp) draws the whole icon in the colour for a text on the accent, without a
        // shader: white, or dark in the contrast themes with a light accent.
        // '?kleur=': the lines in the menu's text colour (light on dark). The colour in the URL also makes a switch
        // between light and dark load the icon again (a QML Image keeps a picture under its URL).
        source: naam === "" ? "" : "image://icon/" + naam
            + (wit ? "?fill=" + String(snel.o.accentTekst).slice(-6) : eigen ? "" : "?kleur=" + String(snel.tekst).slice(-6))
        sourceSize.width: width * 2
        sourceSize.height: height * 2
    }

    // Who reads the cover of a song from the disk: bugos-shell itself, with limits for a file that turns out to be something else (Photo
    // in main.cpp, where a cover from the internet is looked at as well: Covers). Plasma does not have that (main.qml).
    property string photos: "image://photo/"

    signal zet(string wat, string waarde)
    signal open(string wat)   // "instellingen" of een pagina: wifi, bluetooth, geluid, meldingen, scherm, energie
    signal klaar()            // close the menu (after bringing a player forward, or Snip)

    // Nog geen status binnen? Dan zeggen we dat, in plaats van grijze knoppen.
    readonly property bool leeg: Object.keys(status).length === 0

    // Edit mode (the pencil): unpin badges, Add, drag to move.
    property bool bewerken: false
    // A list inside the menu instead of the buttons: "outputs" (sound outputs), "add" (Add, in edit mode), or the
    // list of a button (power_mode, project, accessibility, keyboard, vpn, wifi, bluetooth). "" = the buttons.
    property string page: ""
    onBewerkenChanged: page = ""

    // ------------------------------------------------------------------ which buttons, in what order
    readonly property var defaultTiles: ["wifi", "bluetooth", "niet_storen", "donker", "nachtlicht", "spel"]
    readonly property var extraTiles: ["airplane", "mic_mute", "power_mode", "energy_saver", "keep_awake", "snip",
                                       "hotspot", "keyboard", "project", "accessibility", "vpn"]
    readonly property var largeTiles: ["wifi", "bluetooth"]
    // What you just chose, until bugos-start-data reports it back (otherwise a button jumped back for a moment).
    property var pendingTiles: null
    // The pinned buttons in your order: the status ('tiles'), or from an older bugos-start-data the standard buttons
    // minus the ones it says are hidden ('verborgen').
    readonly property var pinned: pendingTiles !== null ? pendingTiles
        : status.tiles !== undefined && status.tiles !== null ? alsLijst(status.tiles)
        : defaultTiles.filter(w => alsLijst(status.verborgen).indexOf(w) < 0)
    // The arrow next to the volume slider: only with more than one sound output.
    readonly property bool outputPickable: typeof status.volume === "number"
    // The networks nearby and the paired devices (bugos-start-data --zet wifi_list | bluetooth_list): only an answer that was
    // asked for has them, so they are kept here. null: not read yet.
    property var networks: null
    property var devices: null
    property var soundApps: []   // the apps that play sound now (--zet app_volumes)
    // Read when the list opens (what is known at once, then a search for networks), and now and then while it is open.
    function readList(first) {
        if (page === "wifi" && status.wifi === true) {
            if (first)
                zet("wifi_list", "")
            zet("wifi_list", "scan")
        } else if (page === "bluetooth" && status.bluetooth === true)
            zet("bluetooth_list", "")
        else if (page === "outputs")
            zet("app_volumes", "")
    }
    Timer {
        interval: 15000; repeat: true
        running: snel.visible && (snel.page === "wifi" || snel.page === "bluetooth" || snel.page === "outputs") && snel.pendingChoice === null
        onTriggered: snel.readList(false)
    }
    readonly property bool radioOn: page === "wifi" ? status.wifi === true : status.bluetooth === true
    property bool radioWasOn: false   // (for the open list: turned on while it is open, then look again)
    onStatusChanged: {
        if (status.wifi_list !== undefined)
            networks = alsLijst(status.wifi_list)
        if (status.app_volumes !== undefined)
            soundApps = alsLijst(status.app_volumes)
        if (status.bluetooth_list !== undefined)
            devices = alsLijst(status.bluetooth_list)
        if (radioOn && !radioWasOn)
            readList(true)
        radioWasOn = radioOn
        if (page === "wifi" && status.wifi_list !== undefined || page === "bluetooth" && status.bluetooth_list !== undefined)
            pendingChoice = null   // connected or not: the list says it
        if (pendingTiles !== null && alsLijst(status.tiles).join(",") === pendingTiles.join(","))
            pendingTiles = null
        if (typeof status.error === "string" && status.error !== "") {
            // The action failed: the status is the truth again, so the list marks what is really in use.
            pendingChoice = null
            errorText = status.error
            errorTimer.restart()
        } else if (pendingChoice !== null && choiceConfirmed())
            pendingChoice = null
    }
    // A list from the status (JSON: a real list; from C++/Python: a QVariantList); anything else is empty.
    function alsLijst(x) { return x && typeof x !== "string" && typeof x.length === "number" ? Array.from(x) : [] }
    function isVerborgen(wat) { return pinned.indexOf(wat) < 0 }
    // A button this computer cannot use is not shown at all (no grey tile with a reason: the product standard in
    // CLAUDE.md). Wi-Fi without a Wi-Fi card shows as Ethernet while the internet comes over a cable. Until the status
    // is there, the standard buttons keep their place.
    function canShow(wat) {
        if (leeg)
            return defaultTiles.indexOf(wat) >= 0
        return available(wat) || (wat === "wifi" && status.internet === "kabel")
    }
    readonly property var largeShown: pinned.filter(w => largeTiles.indexOf(w) >= 0 && canShow(w))
    readonly property var roundShown: pinned.filter(w => largeTiles.indexOf(w) < 0 && canShow(w))
    readonly property var addable: defaultTiles.concat(extraTiles).filter(w => isVerborgen(w) && canShow(w))

    function setPinned(list) {
        pendingTiles = list
        zet("tiles", list.join(","))
    }
    function unpin(wat) { setPinned(pinned.filter(x => x !== wat)) }
    function addTile(wat) { if (isVerborgen(wat)) setPinned(pinned.concat([wat])) }
    // Edit mode: put 'wat' where 'other' is (drag), the others shift up or down.
    function moveTile(wat, other) {
        const from = pinned.indexOf(wat), to = pinned.indexOf(other)
        if (from < 0 || to < 0 || from === to)
            return
        const list = pinned.filter(x => x !== wat)
        list.splice(list.indexOf(other) + (from < to ? 1 : 0), 0, wat)
        setPinned(list)
    }
    // One step back or forward within its own group (Ctrl+arrow keys in edit mode).
    function shiftTile(wat, step) {
        const group = largeTiles.indexOf(wat) >= 0 ? largeShown : roundShown
        const i = group.indexOf(wat)
        if (i >= 0 && i + step >= 0 && i + step < group.length)
            moveTile(wat, group[i + step])
    }
    // A button was dropped at point p (in the coordinates of its grid): move it to the button that lies there.
    function dropTile(wat, grid, p) {
        const group = largeTiles.indexOf(wat) >= 0 ? largeShown : roundShown
        for (const child of grid.children) {
            if (child.visible && child.wat !== wat && group.indexOf(child.wat) >= 0
                    && p.x >= child.x && p.x < child.x + child.width && p.y >= child.y && p.y < child.y + child.height) {
                moveTile(wat, child.wat)
                return
            }
        }
    }

    // ------------------------------------------------------------------ the buttons themselves
    // The state of a button from the status: true/false (on/off), null (this computer cannot), or for a button
    // with a list the value behind it.
    function tileState(wat) {
        const s = status[wat]
        if (wat === "keyboard")
            return s && alsLijst(s.layouts).length > 1 ? s : null
        if (wat === "vpn")
            return s && alsLijst(s.connections).length > 0 ? s : null
        return s
    }
    function available(wat) { const s = tileState(wat); return s !== null && s !== undefined }
    function isOn(wat) {
        const s = tileState(wat)
        if (wat === "power_mode")
            return typeof s === "string" && s !== "balanced"
        if (wat === "accessibility")
            return !!s && Object.keys(s).some(k => s[k] === true)
        if (wat === "vpn")
            return !!s && alsLijst(s.connections).some(c => c.active)
        return s === true
    }
    // The power modes (power-profiles-daemon), named as in Settings > Power (bugos_settings_scherm PROFIEL_TEKST,
    // Windows 11 wording; tools/test_power.py keeps them equal). In Dutch the power-saver mode is not
    // 'Energiebesparing', which is the name of the Energy saver button.
    readonly property var powerModeNames: ({
        "power-saver": tr("Beste energie-efficiëntie", "Best power efficiency"), "balanced": tr("Gebalanceerd", "Balanced"),
        "performance": tr("Beste prestaties", "Best performance") })
    // Under the round button only the key word of that name fits (two lines at most, also with Large text).
    readonly property var powerModeShort: ({
        "power-saver": tr("Efficiëntie", "Efficiency"), "balanced": tr("Gebalanceerd", "Balanced"),
        "performance": tr("Prestaties", "Performance") })
    // The keyboard layout now (KWin): the short code on the button (US, NL), like the taskbar next to the clock.
    function currentLayout() {
        const s = tileState("keyboard")
        return s ? alsLijst(s.layouts)[s.current || 0] || null : null
    }
    // Icon, label, settings page (right-click, press and hold), kind and (for a list) the title of a button:
    //   toggle = on/off, list = opens its list in the menu, action = does something once and closes the menu.
    function tileInfo(wat) {
        const s = tileState(wat)
        switch (wat) {
        case "niet_storen": return { icon: "notifications-disabled", label: tr("Niet storen", "Do not disturb"), page: "meldingen", kind: "toggle" }
        case "donker": return { icon: "contrast", label: tr("Donker", "Dark"), page: "uiterlijk", kind: "toggle" }
        case "nachtlicht": return { icon: "night-light", label: tr("Nachtlampje", "Night light"), page: "scherm", kind: "toggle" }
        case "spel": return { icon: "input-gamepad", label: tr("Game-modus", "Game mode"), page: "spelen", kind: "toggle" }
        case "airplane": return { icon: "airplane-mode", label: tr("Vliegtuigstand", "Airplane mode"), page: "wifi", kind: "toggle" }
        case "mic_mute": return { icon: s === true ? "audio-input-microphone-muted" : "audio-input-microphone",
                                  label: tr("Microfoon uit", "Mute mic"), page: "geluid", kind: "toggle" }
        case "power_mode": return { icon: "power-profile-" + (typeof s === "string" ? s : "balanced"),
                                    label: powerModeShort[s] || tr("Energiestand", "Power mode"), page: "energie", kind: "list",
                                    title: tr("Energiestand", "Power mode") }
        case "energy_saver": return { icon: "battery-profile-powersave", label: tr("Energiebesparing", "Energy saver"), page: "energie", kind: "toggle" }
        case "keep_awake": return { icon: "system-suspend-inhibited", label: tr("Wakker houden", "Keep awake"), page: "energie", kind: "toggle" }
        case "snip": return { icon: "edit-cut", label: tr("Knippen", "Snip"), page: "", kind: "action" }
        case "hotspot": return { icon: "network-wireless-hotspot", label: tr("Hotspot", "Hotspot"), page: "wifi", kind: "toggle" }
        case "keyboard": {
            const l = currentLayout()
            return { icon: "input-keyboard", label: l ? l.label || (l.short || "").toUpperCase() || l.name : tr("Toetsenbord", "Keyboard"),
                     description: l ? l.name : "", page: "tijd", kind: "list", title: tr("Toetsenbordindeling", "Keyboard layout") }
        }
        case "project": return { icon: "video-display", label: tr("Projecteren", "Project"), page: "scherm", kind: "list" }
        case "accessibility": return { icon: "preferences-desktop-accessibility", label: tr("Toegankelijkheid", "Accessibility"), page: "zien", kind: "list" }
        case "vpn": {
            const active = s ? alsLijst(s.connections).find(c => c.active) : null
            return { icon: "network-vpn", label: active ? active.name : "VPN", page: "vpn", kind: "list", title: "VPN" }
        }
        }
        return { icon: "", label: wat, page: "", kind: "toggle" }
    }
    // Where a long one-word name under a round button may break (a soft hyphen), so it takes two lines instead of
    // being cut off: the Dutch names and the English ones with Large text. Dutch compounds break between their parts
    // (Energie-besparing). Display only; the name itself stays whole.
    readonly property var breakPoints: ({
        "Vliegtuigstand": "Vliegtuig\u00ADstand", "Energiebesparing": "Energie\u00ADbesparing",
        "Toegankelijkheid": "Toegankelijk\u00ADheid", "Nachtlampje": "Nacht\u00ADlamp\u00ADje",
        "Projecteren": "Pro\u00ADjec\u00ADte\u00ADren", "Gebalanceerd": "Ge\u00ADba\u00ADlan\u00ADceerd",
        "Prestaties": "Pres\u00ADta\u00ADties", "Efficiëntie": "Ef\u00ADfi\u00ADci\u00ADën\u00ADtie",
        "Efficiency": "Ef\u00ADfi\u00ADcien\u00ADcy",
        "Toetsenbord": "Toet\u00ADsen\u00ADbord", "Accessibility": "Ac\u00ADces\u00ADsi\u00ADbil\u00ADi\u00ADty",
        "Performance": "Per\u00ADfor\u00ADmance", "Airplane": "Air\u00ADplane", "Keyboard": "Key\u00ADboard",
        "Balanced": "Bal\u00ADanced", "Microfoon": "Mi\u00ADcro\u00ADfoon" })
    function breakable(text) { return String(text).split(" ").map(w => breakPoints[w] || w).join(" ") }
    // The widest piece a name can not break inside (between spaces and soft hyphens, with its hyphen): a font
    // that is wider than BugOS's own (Large text, another fallback font) makes the name a little smaller to fit.
    function widestPiece(text) {
        let best = ""
        for (const word of String(text).split(" ")) {
            const parts = word.split("\u00AD")
            parts.forEach((p, i) => { const piece = i < parts.length - 1 ? p + "-" : p
                                      if (piece.length > best.length) best = piece })
        }
        return best
    }

    // ------------------------------------------------------------------ the lists inside the menu
    // What you just picked in a list, until the status says the same ({row id: chosen}; for Accessibility and VPN
    // one entry per row you switched).
    property var pendingChoice: null
    function choiceConfirmed() {
        for (const r of rows(page, true))
            if (pendingChoice[r.id] !== undefined && pendingChoice[r.id] !== r.selected)
                return false
        return true
    }
    function pageTitle(p) {
        switch (p) {
        case "outputs": return tr("Geluidsuitvoer", "Sound output")
        case "add": return tr("Toevoegen", "Add")
        case "power_mode": return tr("Energiestand", "Power mode")
        case "project": return tr("Projecteren", "Project")
        case "accessibility": return tr("Toegankelijkheid", "Accessibility")
        case "keyboard": return tr("Toetsenbordindeling", "Keyboard layout")
        case "vpn": return "VPN"
        case "wifi": return tr("Wifi", "Wi-Fi")
        case "bluetooth": return "Bluetooth"
        }
        return ""
    }
    // The link at the bottom of a list: [text, settings page].
    function moreLink(p) {
        switch (p) {
        case "outputs": return [tr("Meer volume-instellingen", "More volume settings"), "geluid"]
        case "power_mode": return [tr("Meer energie-instellingen", "More power settings"), "energie"]
        case "project": return [tr("Scherminstellingen", "Display settings"), "scherm"]
        case "accessibility": return [tr("Meer toegankelijkheidsinstellingen", "More accessibility settings"), "zien"]
        case "keyboard": return [tr("Toetsenbordinstellingen", "Keyboard settings"), "tijd"]
        case "vpn": return [tr("VPN-instellingen", "VPN settings"), "vpn"]
        case "wifi": return [tr("Meer wifi-instellingen", "More Wi-Fi settings"), "wifi"]
        case "bluetooth": return [tr("Apparaat toevoegen en meer", "Add a device and more"), "bluetooth"]
        }
        return ["", ""]
    }
    // The rows of a list: {id, name, detail, icon, selected}. confirmed = as the status says, without what you just
    // picked (pendingChoice).
    function rows(p, confirmed) {
        const s = status
        let out = []
        if (p === "outputs")
            out = alsLijst(s.outputs).map(o => ({ id: String(o.id), name: o.name, detail: o.detail || "",
                                                  icon: o.icon || "audio-speakers", selected: o["default"] === true }))
        else if (p === "power_mode")
            out = ["power-saver", "balanced", "performance"].map(m => ({ id: m, name: powerModeNames[m], detail: "",
                                                                     icon: "power-profile-" + m, selected: s.power_mode === m }))
        else if (p === "project" && s.project)
            out = [{ id: "pc", name: tr("Alleen pc-scherm", "PC screen only"), icon: "video-display" },
                   { id: "duplicate", name: tr("Dupliceren", "Duplicate"), icon: "edit-copy" },
                   { id: "extend", name: tr("Uitbreiden", "Extend"), icon: "view-split-left-right" },
                   { id: "second", name: tr("Alleen tweede scherm", "Second screen only"), icon: "video-display" }]
                .map(r => Object.assign(r, { detail: "", selected: s.project.mode === r.id }))
        else if (p === "accessibility" && s.accessibility) {
            const a = s.accessibility
            out = [{ id: "magnifier", name: tr("Vergrootglas", "Magnifier"), icon: "zoom-in" },
                   { id: "large_text", name: tr("Grote tekst", "Large text"), icon: "format-font-size-more" },
                   { id: "large_pointer", name: tr("Grote aanwijzer", "Large pointer"), icon: "input-mouse" },
                   { id: "sticky_keys", name: tr("Plaktoetsen", "Sticky keys"), icon: "input-keyboard" },
                   { id: "screen_reader", name: tr("Schermlezer", "Screen reader"), icon: "text-speak" }]
                .filter(r => typeof a[r.id] === "boolean")
                .map(r => Object.assign(r, { detail: "", selected: a[r.id] === true }))
        } else if (p === "keyboard" && s.keyboard)
            // The id is KWin's own number of the layout (what setLayout takes).
            out = alsLijst(s.keyboard.layouts).map((l, i) => {
                const index = typeof l.index === "number" ? l.index : i
                return { id: String(index), name: l.name, detail: l.label || (l.short || "").toUpperCase(),
                         icon: "input-keyboard", selected: index === (s.keyboard.current || 0) } })
        else if (p === "vpn" && s.vpn)
            out = alsLijst(s.vpn.connections).map(c => ({ id: c.id, name: c.name, icon: "network-vpn", selected: c.active === true,
                                                          detail: c.active ? tr("Verbonden", "Connected") : "" }))
        else if (p === "wifi" && s.wifi === true)
            out = (networks || []).slice(0, 8).map(n => ({
                id: n.id, name: n.name, selected: n.connected === true, known: n.known === true || n.secure !== true,
                icon: "network-wireless-signal-" + (n.strength >= 70 ? "excellent" : n.strength >= 45 ? "good" : "weak"),
                detail: working(n.id) ? tr("Verbinden…", "Connecting…") : n.connected ? tr("Verbonden", "Connected")
                      : n.known ? tr("Opgeslagen", "Saved") : n.secure ? tr("Beveiligd", "Secured") : tr("Open netwerk", "Open network") }))
        else if (p === "bluetooth" && s.bluetooth === true)
            out = (devices || []).map(d => ({
                id: d.id, name: d.name, icon: d.icon || "network-bluetooth", selected: d.connected === true,
                detail: working(d.id) ? tr("Verbinden…", "Connecting…")
                      : (d.connected ? tr("Verbonden", "Connected") : tr("Niet verbonden", "Not connected"))
                        + (typeof d.battery === "number" ? " · " + d.battery + "%" : "") }))
        else if (p === "add")
            out = addable.map(w => { const d = tileInfo(w)
                                     return { id: w, name: largeTiles.indexOf(w) >= 0 ? (w === "wifi" ? tr("Wifi", "Wi-Fi") : "Bluetooth") : d.title || d.label,
                                              detail: "", icon: w === "wifi" ? "network-wireless" : w === "bluetooth" ? "network-bluetooth" : d.icon,
                                              selected: false } })
        if (confirmed || pendingChoice === null)
            return out
        const several = p === "accessibility" || p === "vpn" || p === "bluetooth"
        return out.map(r => Object.assign({}, r, { selected: pendingChoice[r.id] !== undefined ? pendingChoice[r.id]
                                                             : (several ? r.selected : false) }))
    }
    // Is this network or device being connected now?
    function working(id) { return pendingChoice !== null && pendingChoice[id] === true }
    // A row was clicked.
    function choose(id, selected) {
        if (page === "wifi" || page === "bluetooth") {
            const r = rows(page, true).find(x => x.id === id)
            if (pendingChoice !== null || !r)
                return   // one at a time
            if (page === "wifi" && !r.selected && !r.known) {
                open("wifi#network=" + id)   // it needs a password: Settings asks for it at once
                return
            }
            pendingChoice = { [id]: !r.selected }
            zet(page + (r.selected ? "_disconnect" : "_connect"), id)
            return
        }
        if (page === "add") {
            const reason = focusReason()   // the row goes away with addTile
            addTile(id)
            closeList(reason)
            return
        }
        if (page === "accessibility") {
            pendingChoice = Object.assign({}, pendingChoice || {}, { [id]: !selected })
            zet("accessibility", id + ":" + (selected ? "uit" : "aan"))
            return
        }
        if (page === "vpn") {
            pendingChoice = { [id]: !selected }
            zet("vpn", id)
            return
        }
        if (selected)
            return
        pendingChoice = { [id]: true }
        zet(page === "outputs" ? "output" : page, id)
    }
    onPageChanged: {
        pendingChoice = null
        radioWasOn = radioOn
        readList(true)
    }

    // ------------------------------------------------------------------ the keyboard
    // What hides under the keyboard (the button that opens a list, a row, an unpin badge) hands it on. It stayed on the hidden
    // button: nothing showed where you were, and a screen reader said nothing (B211). The reason goes along: a list shows a
    // ring when you use the keyboard, not after a click.
    property Item listOpener: null
    function focusReason() {
        const now = snel.Window.activeFocusItem
        return now && now.visualFocus ? Qt.TabFocusReason : Qt.MouseFocusReason
    }
    function giveKeyboard(item, reason) {
        (item && item.visible && item.enabled ? item : potlood).forceActiveFocus(reason)
    }
    // Open a list; opener: the button that does it.
    function openList(which, opener) {
        listOpener = opener
        page = which
        listPage.takeKeyboard(opener.visualFocus ? Qt.TabFocusReason : Qt.MouseFocusReason)
    }
    function closeList(reason) {
        reason = reason ?? focusReason()
        page = ""
        giveKeyboard(listOpener, reason)
    }

    // Back from a list; true when there was something to go back from (Escape in the shell).
    function back() {
        if (page !== "") {
            closeList()
            return true
        }
        if (bewerken) {
            const reason = focusReason()
            bewerken = false
            giveKeyboard(potlood, reason)
            return true
        }
        return false
    }
    // The menu closed: next time it opens on the buttons, not in edit mode, with the hotspot password hidden.
    function reset() {
        while (back()) {}
        pendingTiles = null   // the next status says what was saved
        showPassword = false
    }

    // A short line when something did not work ('error' in the answer of bugos-start-data --zet).
    property string errorText: ""
    Timer { id: errorTimer; interval: 6000; onTriggered: snel.errorText = "" }
    // The hotspot password shows only after a click on 'Show password'.
    property bool showPassword: false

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

    // Closed and opened again: back on the buttons, out of edit mode.
    onVisibleChanged: if (!visible) reset()

    // Huisstijl: dezelfde kleuren en maten als de BugOS-apps (Design.qml wordt gemaakt uit bugos_ui.py)
    readonly property bool donker: palette.window.hslLightness < 0.5
    property string contrast: ""   // a contrast theme (the BugOS shell sets it, see Shell.qml)
    readonly property Design o: Design { donker: snel.donker; zwart: snel.donker && palette.window.hslLightness < 0.02; contrast: snel.contrast }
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
            visible: snel.page === ""

            // Wi-Fi and Bluetooth: large tiles with what they are connected to (step 6), in your order.
            GridLayout {
                id: tegels
                objectName: "largeTiles"
                Layout.fillWidth: true
                visible: snel.largeShown.length > 0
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
                objectName: "roundTiles"
                Layout.fillWidth: true
                visible: snel.roundShown.length > 0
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
                visible: !snel.bewerken && !snel.leeg && snel.largeShown.length + snel.roundShown.length === 0
                Layout.fillWidth: true
                text: snel.tr("Je hebt alle knoppen verborgen. Met het potlood hieronder zet je ze terug.",
                              "You hid all buttons. Use the pencil below to bring them back.")
                wrapMode: Text.WordWrap
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }

            // Mobile hotspot on: its network name, so another device can find it. The password is one click away
            // ('Show password'), not on screen by default: a popup ends up in screen shares and screenshots.
            RowLayout {
                objectName: "hotspotInfo"
                readonly property var info: snel.status.hotspot_info || null
                visible: !snel.bewerken && snel.status.hotspot === true && info !== null && !snel.isVerborgen("hotspot")
                Layout.fillWidth: true
                spacing: 8
                Label {
                    objectName: "hotspotText"
                    Layout.fillWidth: true
                    text: !parent.info ? ""   // (with a function, for replace() gives a '$' in a text a meaning)
                          : snel.showPassword ? snel.tr("Wachtwoord: {ww}", "Password: {ww}").replace("{ww}", () => parent.info.password)
                          : snel.tr("Hotspot: {ssid}", "Hotspot: {ssid}").replace("{ssid}", () => parent.info.ssid)
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                    color: snel.tekst2
                    font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                }
                AbstractButton {
                    id: passwordButton
                    objectName: "showPassword"
                    visible: !!parent.info && parent.info.password !== ""
                    hoverEnabled: true
                    implicitHeight: passwordText.implicitHeight + 8
                    implicitWidth: passwordText.implicitWidth + 12
                    Accessible.name: passwordText.text
                    onClicked: snel.showPassword = !snel.showPassword
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                    background: Rectangle {
                        radius: 6
                        color: passwordButton.hovered || passwordButton.activeFocus ? snel.o.knopHover : "transparent"
                        border.width: passwordButton.activeFocus ? 2 : 0
                        border.color: snel.rood
                    }
                    contentItem: Label {
                        id: passwordText
                        text: snel.showPassword ? snel.tr("Verbergen", "Hide") : snel.tr("Wachtwoord tonen", "Show password")
                        color: snel.o.accentGekozen
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                        font.weight: Font.DemiBold
                    }
                }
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
                                    source: snel.media ? snel.media.kunst.replace(/^file:\/\//, snel.photos) : ""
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
                                    textFormat: Text.PlainText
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
                                    textFormat: Text.PlainText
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
                        label: snel.tr("Vorige", "Previous")
                        visible: snel.media !== null && snel.media.kan !== false
                        enabled: snel.media !== null && snel.media.vorige === true
                    }
                    MediaKnop {
                        objectName: "mediaSpeel"
                        actie: "PlayPause"; groot: true
                        icoon: snel.speelt ? "media-playback-pause" : "media-playback-start"
                        label: snel.speelt ? snel.tr("Pauze", "Pause") : snel.tr("Afspelen", "Play")
                        visible: snel.media !== null && snel.media.kan !== false
                    }
                    MediaKnop {
                        objectName: "mediaVolgende"
                        actie: "Next"; icoon: "media-skip-forward"
                        label: snel.tr("Volgende", "Next")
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
                    anchors.rightMargin: snel.outputPickable ? 6 : 14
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
                    // The arrow of Windows 11: choose the sound output, and the volume of each app.
                    hasList: snel.outputPickable
                    listName: snel.tr("Geluidsuitvoer en volume per app", "Sound output and app volume")
                    onListClicked: arrow => snel.openList("outputs", arrow)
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
            id: listPage
            objectName: "listPage"
            Layout.fillWidth: true
            Layout.margins: snel.binnen
            Layout.topMargin: 10
            Layout.bottomMargin: 4
            spacing: 4
            visible: snel.page !== ""
            readonly property var rows: snel.page === "" ? [] : snel.rows(snel.page, false)
            // The keyboard starts at what is chosen now; in a list of switches, or when nothing is chosen, at the first row.
            function takeKeyboard(reason) {
                const several = ["accessibility", "vpn", "bluetooth"].indexOf(snel.page) >= 0
                const chosen = several ? 0 : Math.max(0, rows.findIndex(r => r.selected))
                snel.giveKeyboard(listRows.itemAt(chosen) || backButton, reason)
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 4
                spacing: 4
                AbstractButton {
                    id: backButton
                    objectName: "back"
                    implicitWidth: 32; implicitHeight: 32
                    hoverEnabled: true
                    Accessible.name: snel.tr("Terug", "Back")
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.name
                    ToolTip.delay: 500
                    onClicked: snel.closeList()
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                    background: Rectangle {
                        radius: 8
                        color: backButton.hovered || backButton.visualFocus ? snel.o.knopHover : "transparent"
                        border.width: backButton.visualFocus ? 2 : 0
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
                    objectName: "pageTitle"
                    Layout.fillWidth: true
                    text: snel.pageTitle(snel.page)
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: snel.tekst
                    font.pixelSize: Math.round(snel.o.letterRij * snel.schaal)
                    font.weight: Font.DemiBold
                }
                // Wi-Fi and Bluetooth: on or off, next to the title.
                AbstractButton {
                    id: radioSwitch
                    objectName: "radioSwitch"
                    visible: snel.page === "wifi" || snel.page === "bluetooth"
                    implicitWidth: 52; implicitHeight: 32
                    hoverEnabled: true
                    Accessible.role: Accessible.CheckBox
                    Accessible.name: snel.pageTitle(snel.page)
                    Accessible.checkable: true
                    Accessible.checked: snel.radioOn
                    onClicked: snel.zet(snel.page, snel.radioOn ? "uit" : "aan")
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                    background: Rectangle {
                        radius: 8
                        color: "transparent"
                        border.width: radioSwitch.visualFocus ? 2 : 0
                        border.color: snel.rood
                    }
                    contentItem: Item {
                        Rectangle {
                            anchors.centerIn: parent
                            width: 44; height: 24; radius: 12
                            color: snel.radioOn ? snel.rood : snel.o.randSterk
                            Rectangle {
                                x: snel.radioOn ? parent.width - width - 3 : 3
                                anchors.verticalCenter: parent.verticalCenter
                                width: 18; height: 18; radius: 9
                                color: snel.radioOn ? snel.o.accentTekst : "white"
                            }
                        }
                    }
                }
            }

            Repeater {
                id: listRows
                // The number of rows, not the rows: those are new after every choice, and the row with the keyboard was gone.
                model: listPage.rows.length
                // A row that goes away while the list is open (a headset that is switched off): to another row.
                onItemRemoved: (index, item) => {
                    if (!item.activeFocus)
                        return
                    const reason = snel.focusReason()
                    Qt.callLater(() => { if (snel.page !== "") listPage.takeKeyboard(reason) })
                }
                delegate: AbstractButton {
                    id: row
                    required property int index
                    readonly property var modelData: listPage.rows[index] || ({ id: "", name: "", detail: "", icon: "" })
                    objectName: "row-" + modelData.id
                    Layout.fillWidth: true
                    implicitHeight: Math.round((modelData.detail ? 48 : 40) * snel.schaal)
                    hoverEnabled: true
                    readonly property bool selected: modelData.selected === true
                    Accessible.role: snel.page === "add" ? Accessible.Button : Accessible.CheckBox
                    Accessible.name: modelData.name
                    Accessible.description: modelData.detail
                    Accessible.checkable: snel.page !== "add"
                    Accessible.checked: selected
                    onClicked: snel.choose(modelData.id, selected)
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                    background: Rectangle {
                        radius: snel.o.rKnop
                        color: row.selected ? snel.o.knop : row.hovered || row.visualFocus ? snel.o.knopHover : "transparent"
                        border.width: row.visualFocus ? 2 : 0
                        border.color: snel.rood
                        // The chosen one: a short red bar on the left, like a selected item in Windows 11.
                        Rectangle {
                            visible: row.selected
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
                            onLoaded: item.naam = Qt.binding(() => row.modelData.icon)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            Label {
                                Layout.fillWidth: true
                                text: row.modelData.name
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: snel.tekst
                                font.pixelSize: Math.round(13 * snel.schaal)
                                font.weight: row.selected ? Font.DemiBold : Font.Normal
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: row.modelData.detail
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: snel.tekst2
                                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                            }
                        }
                        // Add: a plus; a switch-like list (Accessibility, VPN): a check when it is on.
                        Label {
                            Layout.rightMargin: 10
                            visible: snel.page === "add" || row.selected
                            text: snel.page === "add" ? "+" : "✓"
                            color: snel.page === "add" ? snel.tekst2 : snel.rood
                            font.pixelSize: Math.round(16 * snel.schaal)
                            font.weight: Font.DemiBold
                        }
                    }
                }
            }
            // The list of sound outputs: the volume of each app that plays sound now, under it.
            Label {
                objectName: "appVolumeTitle"
                visible: snel.page === "outputs"
                Layout.fillWidth: true
                Layout.topMargin: 10
                Layout.leftMargin: 10
                text: snel.tr("Volume per app", "App volume")
                Accessible.role: Accessible.Heading
                color: snel.tekst
                font.pixelSize: Math.round(13 * snel.schaal)
                font.weight: Font.DemiBold
            }
            Repeater {
                model: snel.page === "outputs" ? snel.soundApps.length : 0   // (the number: a new list keeps the sliders)
                delegate: ColumnLayout {
                    id: appVolume
                    required property int index
                    readonly property var app: snel.soundApps[index] || ({ id: 0, name: "", icon: "", volume: 0 })
                    objectName: "app-" + index
                    Layout.fillWidth: true
                    Layout.leftMargin: 4
                    Layout.rightMargin: 4
                    spacing: 0
                    Label {
                        Layout.fillWidth: true
                        Layout.leftMargin: 6
                        text: appVolume.app.name
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        color: snel.tekst2
                        font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                    }
                    SchuifRij {
                        visible: true
                        wat: "app_volume"
                        naam: appVolume.app.name
                        icoon: appVolume.app.icon || "audio-volume-high"
                        ownIcon: (appVolume.app.icon || "") !== ""
                        now: appVolume.app.volume
                        sendBefore: appVolume.app.id + ":"
                        alignEnd: false
                        naar: "geluid"
                    }
                }
            }
            Label {
                objectName: "appVolumeEmpty"
                visible: snel.page === "outputs" && snel.soundApps.length === 0
                Layout.fillWidth: true
                Layout.leftMargin: 10
                Layout.bottomMargin: 6
                text: snel.tr("Er speelt nu niets.", "Nothing is playing now.")
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }
            Label {
                objectName: "listEmpty"
                visible: listPage.rows.length === 0 && snel.page !== "outputs"
                Layout.fillWidth: true
                Layout.topMargin: 6
                Layout.bottomMargin: 6
                Layout.leftMargin: 10
                text: snel.page === "add" ? snel.tr("Alle knoppen staan al in het menu.", "All buttons are already in the menu.")
                    : snel.page === "wifi" && !snel.radioOn ? snel.tr("Wifi staat uit.", "Wi-Fi is off.")
                    : snel.page === "bluetooth" && !snel.radioOn ? snel.tr("Bluetooth staat uit.", "Bluetooth is off.")
                    : snel.page === "wifi" && snel.networks === null || snel.page === "bluetooth" && snel.devices === null
                      ? snel.tr("Even zoeken…", "Searching…")
                    : snel.page === "bluetooth" ? snel.tr("Nog geen apparaten gekoppeld.", "No devices paired yet.")
                                                 : snel.tr("Niets gevonden.", "Nothing found.")
                color: snel.tekst2
                font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
            }
        }

        // Something did not work (bugos-start-data --zet said why): under the buttons, and under a list too (a sound
        // output, power mode, Project or VPN that could not be switched).
        Label {
            objectName: "errorMessage"
            visible: snel.errorText !== ""
            Layout.fillWidth: true
            Layout.leftMargin: snel.binnen
            Layout.rightMargin: snel.binnen
            Layout.bottomMargin: 8
            text: snel.errorText
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            color: snel.o.fout
            font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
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
                id: moreButton
                objectName: "moreSettings"
                readonly property var link: snel.moreLink(snel.page)
                visible: snel.page !== "" && link[1] !== ""
                hoverEnabled: true
                implicitHeight: 32
                implicitWidth: moreText.implicitWidth + 16
                Accessible.name: link[0]
                onClicked: snel.open(link[1])
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: 8
                    color: moreButton.hovered || moreButton.activeFocus ? snel.o.knopHover : "transparent"
                    border.width: moreButton.activeFocus ? 2 : 0
                    border.color: snel.rood
                }
                contentItem: Label {
                    id: moreText
                    text: moreButton.link[0]
                    textFormat: Text.PlainText
                    color: snel.o.accentGekozen
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                    font.weight: Font.DemiBold
                }
            }

            // Edit mode: Add (the buttons you can add, like Windows 11).
            AbstractButton {
                id: addButton
                objectName: "addButton"
                visible: snel.bewerken && snel.page === ""
                enabled: snel.addable.length > 0
                hoverEnabled: true
                implicitHeight: 32
                implicitWidth: addRow.implicitWidth + 20
                Accessible.name: snel.tr("Knoppen toevoegen", "Add buttons")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                ToolTip.delay: 500
                onClicked: snel.openList("add", addButton)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: 8
                    color: addButton.hovered || addButton.activeFocus ? snel.o.knopHover : snel.o.knop
                    border.width: addButton.activeFocus ? 2 : 0
                    border.color: snel.rood
                }
                contentItem: Item {
                    opacity: addButton.enabled ? 1 : 0.45
                    RowLayout {
                        id: addRow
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
                visible: typeof snel.status.batterij === "number" && !snel.bewerken && snel.page === ""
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
                            textFormat: Text.PlainText
                            color: snel.tekst2
                            font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                        }
                    }
                }
            }

            Item { Layout.fillWidth: true }

            // The pencil: edit mode. While editing it reads 'Done'.
            AbstractButton {
                id: potlood
                objectName: "aanpassen"
                visible: !snel.leeg && snel.page === ""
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
                    border.color: snel.bewerken ? snel.o.accentTekst : snel.rood   // white on the red 'Done', like a red tile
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
                        color: snel.o.accentTekst
                        font.pixelSize: Math.round(snel.o.letterKlein * snel.schaal)
                        font.weight: Font.DemiBold
                    }
                }
            }

            AbstractButton {
                id: tandwiel
                objectName: "tandwiel"
                visible: !snel.bewerken && snel.page === ""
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
        property real now: snel.status[wat] || 0
        property string sendAs: wat        // the setting that a new value goes to, and what stands before the value
        property string sendBefore: ""
        property bool ownIcon: false       // an app's own (coloured) icon
        property bool alignEnd: true       // keep the room of the arrow, so the sliders line up
        property bool hasList: false       // an arrow at the end that opens a list (the sound outputs)
        property string listName: ""
        signal icoonGeklikt()
        signal listClicked(Item arrow)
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
                    onLoaded: {
                        item.naam = Qt.binding(() => rij.icoon)
                        if (item.hasOwnProperty("eigen")) item.eigen = rij.ownIcon
                    }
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
            Binding { target: schuif; property: "value"; value: rij.now
                      when: !schuif.pressed && !schuif.vasthouden
                      // Keep the value when it lets go: an arrow key first presses the slider, and it jumped to 0.
                      restoreMode: Binding.RestoreNone }
            Timer { id: verzend; interval: 150; onTriggered: snel.zet(rij.sendAs, rij.sendBefore + Math.round(schuif.teSturen)) }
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
                Behavior on width { NumberAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
            }
        }
        // The arrow (›) after the volume slider; the other rows keep the same room, so the sliders line up.
        Pijltje {
            id: listArrow
            objectName: rij.wat === "volume" ? "outputPicker" : ""
            visible: rij.hasList
            Accessible.name: rij.listName
            ToolTip.text: rij.listName
            onClicked: rij.listClicked(listArrow)
        }
        Item {
            visible: rij.alignEnd && !rij.hasList && snel.outputPickable
            implicitWidth: 30
        }
    }

    // A button of the media card: previous and next are quiet, play/pause is a red circle with a white icon.
    component MediaKnop: AbstractButton {
        id: mk
        property string actie
        property string icoon
        property string label
        property bool groot: false
        implicitWidth: groot ? 38 : 32
        implicitHeight: implicitWidth
        Layout.alignment: Qt.AlignVCenter
        hoverEnabled: true
        Accessible.name: label
        ToolTip.visible: hovered
        ToolTip.text: label
        ToolTip.delay: 500
        onClicked: snel.mediaDoe(actie)
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        scale: pressed ? 0.94 : 1.0
        Behavior on scale { NumberAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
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
        property string list: ""   // opens this list in the menu instead of a page of Settings
        property color kleur: snel.tekst2
        property color zweef: snel.o.knopHover
        implicitWidth: 30; implicitHeight: 30
        hoverEnabled: true
        Accessible.name: snel.tr("Meer", "More")
        ToolTip.visible: hovered
        ToolTip.text: Accessible.name
        ToolTip.delay: 500
        onClicked: {
            if (list !== "")
                snel.openList(list, pijl)
            else if (naar !== "")
                snel.open(naar)
        }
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

    // A button of the quick menu. Two shapes (step 6):
    //  - groot (Wi-Fi, Bluetooth): a wide tile with the icon, the name and a second line (network name, on/off or why
    //    it is grey), and an arrow (›) that opens its list (or, for a cable or a grey tile, its settings page);
    //  - round (the rest): a circle with the name below; right-click or press and hold opens its settings page.
    // What a click does depends on its kind: toggle = on/off, list = opens its list in the menu, action = does it once
    // (Snip) and closes the menu.
    // In edit mode a click does nothing: the badge unpins it, and you drag it to another place (or Ctrl+arrow keys).
    //
    // A-02 (VM-test): het pijltje (›) zat vroeger in de 'background' van de knop. Dat ligt ONDER de knop, dus de klik
    // ging naar de knop zelf. Daarom zijn de knop (links) en het pijltje (rechts) twee broertjes naast elkaar. Het
    // pijltje werkt ook als de knop grijs is: Instellingen > Wifi legt dan uit wat er is.
    // Een grijze knop zegt ook waarom ('Geen wifi'), en een uitleg bij het aanwijzen.
    component SnelKnop: Item {
        id: vak
        property string wat
        // A round button takes its icon, name, settings page and kind from snel.tileInfo(); a large one sets its own.
        readonly property var info: snel.tileInfo(wat)
        property string icoon: info.icon
        property string tekst: info.label
        property string extra: info.page
        property string kind: info.kind
        readonly property string description: info.description || ""   // the full name (keyboard layout)
        property bool groot: false
        property string onderTekst: ""   // the second line of a large tile
        readonly property string aanUit: aan ? snel.tr("Aan", "On") : snel.tr("Uit", "Off")
        // Waarom de knop grijs is: kort eronder en een hele zin bij het aanwijzen.
        property string kortWaarom: snel.tr("Niet beschikbaar", "Not available")
        property string waarom: snel.tr("Dit kan op deze computer niet.", "This is not available on this computer.")
        property var stand: groot ? snel.status[wat] : snel.tileState(wat)
        property bool switchedOn: groot ? stand === true : snel.isOn(wat)
        // Where it stands among the visible buttons of its group (-1: not pinned, or this computer cannot).
        readonly property int place: (groot ? snel.largeShown : snel.roundShown).indexOf(wat)
        visible: place >= 0
        Layout.row: groot ? 0 : Math.floor(Math.max(place, 0) / 4)
        Layout.column: groot ? Math.max(place, 0) : Math.max(place, 0) % 4
        // Only opens its settings page (the cable tile: there is nothing to switch on or off).
        property bool alleenOpenen: false
        readonly property bool aan: switchedOn && !snel.bewerken
        // null of ontbrekend = deze computer heeft het niet (bijv. geen wifi-kaart)
        readonly property bool beschikbaar: stand !== null && stand !== undefined
        // Alleen 'niet beschikbaar' zeggen als de status er al is; daarvoor staat er 'Even kijken…' onderaan.
        readonly property bool zonder: !snel.leeg && !beschikbaar
        readonly property bool verborgen: snel.isVerborgen(wat)
        readonly property bool dragging: dragHandler.active
        readonly property alias badge: unpinBadge
        objectName: "tegel-" + wat
        // Large tiles share the row; round buttons are a quarter wide each, also when a row is not full.
        Layout.fillWidth: groot
        Layout.preferredWidth: groot ? 1 : Math.floor((snel.width - 2 * snel.binnen - 3 * 4) / 4)
        Layout.alignment: Qt.AlignTop   // a two-line name makes its row taller; the circles stay in line
        implicitHeight: groot ? snel.knopHoogte : snel.rondMaat + 6 + naamTekst.implicitHeight
        // While you drag it, the button follows the pointer above the others; it lands when you let go.
        z: dragging ? 10 : 0
        transform: Translate {
            x: vak.dragging ? dragHandler.activeTranslation.x : 0
            y: vak.dragging ? dragHandler.activeTranslation.y : 0
        }

        function activate() {
            if (snel.bewerken)
                return
            if (alleenOpenen)
                snel.open(extra)
            else if (kind === "list")
                snel.openList(wat, knop)
            else if (kind === "action") {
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
                 : (knop.hovered || pijl.hovered || vak.dragging ? snel.o.knopHover : snel.o.knop)
            border.width: vak.dragging ? 1 : 0
            border.color: snel.o.randSterk
            Behavior on color { ColorAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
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
                                  : vak.zonder ? vak.waarom : (vak.groot ? vak.onderTekst : vak.description)
            Accessible.checkable: !snel.bewerken && vak.kind === "toggle"
            Accessible.checked: vak.aan
            onClicked: vak.activate()
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
            Keys.onPressed: event => {
                if (snel.bewerken && (event.modifiers & Qt.ControlModifier)
                        && (event.key === Qt.Key_Left || event.key === Qt.Key_Right)) {
                    snel.shiftTile(vak.wat, event.key === Qt.Key_Left ? -1 : 1)
                    event.accepted = true
                }
            }
            // A round button has no arrow: press and hold (touch) opens its settings page instead.
            onPressAndHold: if (!vak.groot && vak.extra !== "" && !snel.bewerken) snel.open(vak.extra)
            scale: pressed && !snel.bewerken ? 0.96 : 1.0
            Behavior on scale { NumberAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
            // Edit mode: drag the button to another place. On the button itself, so it can take the press over from
            // the button once the pointer really moves.
            DragHandler {
                id: dragHandler
                target: null
                enabled: snel.bewerken
                property point lastPoint
                onCentroidChanged: if (active) lastPoint = centroid.scenePosition
                onActiveChanged: if (!active) snel.dropTile(vak.wat, vak.parent, vak.parent.mapFromItem(null, lastPoint.x, lastPoint.y))
            }
            background: Rectangle {
                radius: vlak.radius
                color: "transparent"
                border.width: knop.activeFocus ? 2 : 0
                border.color: vak.aan ? snel.o.accentTekst : snel.rood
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
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            font.pixelSize: Math.round(13 * snel.schaal)
                            font.weight: Font.DemiBold
                            color: vak.aan ? snel.o.accentTekst : snel.tekst
                        }
                        Label {
                            objectName: vak.groot ? "waarom-" + vak.wat : ""
                            text: vak.zonder && !snel.bewerken ? vak.kortWaarom : vak.onderTekst
                            textFormat: Text.PlainText
                            visible: text !== ""
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            font.pixelSize: Math.round(12 * snel.schaal)
                            color: vak.aan ? snel.o.accentTekst : snel.tekst2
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

        // The arrow to the list of networks or devices (or to the settings page, see SnelKnop): only on a large tile.
        // Naast de knop, dus de klik komt hier en niet bij de knop. Niet grijs met de knop mee (A-02).
        Pijltje {
            id: pijl
            objectName: "pijl-" + vak.wat
            visible: vak.groot && vak.extra !== "" && !snel.bewerken
            enabled: !snel.leeg
            naar: vak.extra
            list: vak.beschikbaar && !vak.alleenOpenen ? vak.wat : ""
            x: vlak.width - width - 4
            y: (vlak.height - height) / 2
            height: vlak.height - 8
            width: 30
            kleur: vak.aan ? snel.o.accentTekst : snel.tekst2
            zweef: vak.aan ? Qt.alpha(snel.o.accentTekst, 0.18) : snel.o.knopHover
            Accessible.name: snel.tr("Meer over ", "More about ") + vak.tekst.toLowerCase()
        }

        // Edit mode: the unpin badge (like Windows 11). Unpinned buttons wait under Add.
        AbstractButton {
            id: unpinBadge
            objectName: "unpin-" + vak.wat
            visible: snel.bewerken && !vak.dragging
            width: 22; height: 22
            x: vlak.x + vlak.width - width / 2 - (vak.groot ? 4 : 2)
            y: -7
            hoverEnabled: true
            Accessible.name: snel.tr("Losmaken: ", "Unpin: ") + vak.tekst
            ToolTip.visible: hovered
            ToolTip.text: snel.tr("Losmaken", "Unpin")
            ToolTip.delay: 500
            onClicked: {
                const place = vak.place, reason = snel.focusReason()
                snel.unpin(vak.wat)
                // The keyboard goes to the button that has this place now, or to the last one.
                const group = vak.groot ? snel.largeShown : snel.roundShown
                const next = group[Math.min(place, group.length - 1)]
                snel.giveKeyboard(Array.from(vak.parent.children).find(b => b.badge && b.wat === next)?.badge ?? null, reason)
            }
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
            background: Rectangle {
                radius: width / 2
                color: unpinBadge.hovered ? snel.o.knopHover : snel.o.vlak
                border.width: unpinBadge.visualFocus ? 2 : 1
                border.color: unpinBadge.visualFocus ? snel.rood : snel.o.randSterk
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
            objectName: vak.groot ? "" : "name-" + vak.wat
            visible: !vak.groot && (!vak.zonder || snel.bewerken)
            y: snel.rondMaat + 6
            width: parent.width
            text: snel.breakable(vak.tekst)
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignHCenter
            // Two lines at most ('Do not / disturb', 'Vliegtuig- / stand'), like Windows 11, instead of cutting the
            // name off: at a space, at a soft hyphen (breakable()), and inside a word only when nothing else fits.
            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: Math.max(Math.round(10 * snel.schaal), Math.min(Math.round(12 * snel.schaal),
                Math.floor(Math.round(12 * snel.schaal) * width / Math.max(1, piece.advanceWidth + 2))))
            color: snel.tekst
            TextMetrics { id: piece; font.family: naamTekst.font.family; font.pixelSize: Math.round(12 * snel.schaal)
                          text: snel.widestPiece(naamTekst.text) }
        }
        Label {
            objectName: vak.groot ? "" : "waarom-" + vak.wat
            visible: !vak.groot && vak.zonder && !snel.bewerken
            y: snel.rondMaat + 6
            width: parent.width
            text: vak.kortWaarom
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            font.pixelSize: Math.round(12 * snel.schaal)
            color: snel.tekst2
        }
    }
}
