// BugOS-schil (bugos-shell): taakbalk, startmenu, snelmenu, systeemvak, klok met kalender, bureaublad en meldingen,
// zonder Plasma. Zie docs/STANDALONE.md (fase 1 en 2). Het startmenu en het snelmenu zijn dezelfde StartMenu.qml en
// QuickMenu.qml als in de Plasma-versie; alleen de lijm eromheen is nieuw. Gegevens komen van bugos-start-data.
//
// Van bugos-shell (C++) krijgt deze QML:
//   opdracht      voerUit([argv], sleutel) -> klaar(sleutel, code, uitvoer), start([argv]): zonder shell, dus veilig
//   schil         laag(venster, soort, marge), plaats(venster, x, y), heeftLagen(), bureaubladTonen(aan),
//                 bureaubladKlaar() (de taakbalk staat er: het opstartscherm mag weg),
//                 en de signalen startmenu() (Meta-toets) en bureaublad()
//   meldingen     lijst (de kaartjes), sluit(id), actie(id, sleutel): de meldingendienst org.freedesktop.Notifications
//                 (ook de meldingen van Flatpak-apps via het meldingenportaal); stil en stilDoor (even stil: een app
//                 deelt je scherm), eigenMelding(kop, tekst, icoon); doNotDisturb (it is on right now); fullscreen
//                 (written here: a fullscreen window is active, for Quiet during games and movies)
//   instellingen  lees(naam), bewaar(naam, tekst), veranderd(naam), achtergrondBeeld(donker, zwart), bureaubladMap
//   desktopFiles  a list of what is in your desktop folder (shell/src/desktopfiles.h): count, get(row, role) and changed(); read() looks
//                 again, markOf(path): "silent" when its drive does not answer
//   systeemvak    a list (sleutel, titel, icoon, status, uitleg, heeftMenu) with activeer/secundair/scroll, and the menu of
//                 an app by its key: askMenu(sleutel), then the signal menuReady(sleutel, rows), menuKlik and contextMenu
//   osd           icoon, tekst, waarde (-1: alleen tekst), maximum en het sein getoond(): volume, helderheid, ...
//   schermkeuze   de seinen tonen() en verbergen(): Win+P (SchermKeuze.qml)
//   gamepads      the controller overlay's input (shell/src/gamepads.h): enabled, holdMode, grab(on), the signals
//                 guide(), navigate(direction), accept() and back(), steamOwns(pid, appId), endProcess(pid)
//
// Per scherm een taakbalk en een bureaublad (Instantiator over root.schermen: de schermen, gespiegelde maar één keer). De menu's gaan open op het
// scherm waar je klikte (menuScherm); de Meta-toets opent het startmenu op het hoofdscherm.
import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Layouts
import "../../plasma/plasmoids/org.bugos.startmenu/contents/ui" as SM
import "../../plasma/plasmoids/org.bugos.quickmenu/contents/ui" as QM

// Houder (een QtObject) en geen Item: vensters in een Item worden niet zelf getoond.
Houder {
    id: root

    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }
    // Clear the notifications of an app from the centre (the X next to its name). Here and not in the list item: that one
    // goes with the first, which would end a loop that runs in the item.
    function wisMeldingen(app) {
        for (const id of meldingen.geschiedenis.filter(m => (m.app || "") === app).map(m => m.id))
            meldingen.uitGeschiedenis(id)
    }
    // Licht of donker volgt het palet van het systeem (bugos-theme zet dat; Qt werkt het meteen bij).
    readonly property SystemPalette systeemPalet: SystemPalette {}
    readonly property bool donker: systeemPalet.window.hslLightness < 0.5
    // True black (OLED, Settings > Appearance): bugos-theme then applies the colour scheme BugOSBlack, whose window
    // colour is pure black. That colour is the one source of truth for the whole shell: o.zwart gives every surface
    // (taskbar, menus, notifications, previews, OSD) a #000000 background, and the desktop gets the black Dot.
    readonly property bool zwart: donker && systeemPalet.window.hslLightness < 0.02
    // A contrast theme (Settings > Easier to see > Contrast themes, or Left Alt+Left Shift+Print Screen): bugos-theme
    // writes its name to ~/.config/bugos/contrast, and every surface of the shell takes that theme's colours.
    property string contrast: leesContrast()
    function leesContrast() {
        const naam = (instellingen.lees("contrast") || "").trim()
        return ["aquatic", "desert", "dusk", "night-sky"].indexOf(naam) >= 0 ? naam : ""
    }
    readonly property SM.Design o: SM.Design { donker: root.donker; zwart: root.zwart; contrast: root.contrast }
    // The letter size: every text of the shell is this many times its size in the design (Settings > Accessibility > Big
    // letters). From kdeglobals, because Qt.application.font stays as it was when the shell started.
    readonly property real letterPoints: (typeof kdeGlobaal !== "undefined" && kdeGlobaal.fontPoints)
                                         || Qt.application.font.pointSize
    readonly property real schaal: letterPoints > 0 ? Math.min(1.5, Math.max(1, letterPoints / 10)) : 1
    // The taskbar: small (48), normal (56, the design of December 2026) or large (64); the buttons on the left or in the
    // middle.
    // Instellingen > Uiterlijk > Taakbalk bewaart dat in ~/.config/bugos/taakbalkstijl (JSON), with every other choice
    // of the bar (taakbalkKeuzes below; the first value of each is the default).
    property var taakbalkStijl: leesKeuzes({})
    readonly property int paneelHoogte: Math.round(({ klein: 48, normaal: 56, groot: 64 }[taakbalkStijl.grootte] || 56) * schaal)
    // Where the bar is and how much room it takes from the edge of the screen:
    //   paneelBoven    the bar is at the top (Place: Top); menus then open below it
    //   paneelMarge    a floating bar or a dock keeps this far from the edges (8 px on a normal bar, as in the
    //                  design); a fixed bar 0
    //   paneelRuimte   the bar plus its margin: where menus, previews and tooltips start
    //   paneelVerbergt the bar slides away by itself (Hide automatically: Smart or Always); it reserves no room then,
    //                  so the menus that hang from the edge keep the bar's room themselves (menuMarge)
    readonly property bool paneelBoven: taakbalkStijl.plek === "top"
    readonly property int paneelMarge: taakbalkStijl.stijl === "vast" ? 0 : Math.max(6, Math.round(paneelHoogte / 7))
    readonly property int paneelRuimte: paneelHoogte + paneelMarge
    readonly property bool paneelVerbergt: taakbalkStijl.verbergen !== "none"
    readonly property string randSoort: paneelBoven ? "-boven" : ""
    readonly property int menuMarge: 8 + (paneelVerbergt ? paneelRuimte : 0)
    // y (from the top of a screen sh high) of a pop-up of height h next to the bar: above it, or below a top bar.
    function naastPaneel(h, sh) { return paneelBoven ? paneelRuimte + 8 : sh - paneelRuimte - h - 8 }
    // Het hoofdscherm van KDE (schil.hoofdSchermNaam, from KWin: shell/src/outputorder.h): daar opent de Windows-toets
    // het startmenu, en daar staan het systeemvak en de bel. Het eerste scherm in de lijst was soms een ander scherm,
    // en dan ging het startmenu open waar je niet keek (2026-11).
    readonly property var hoofdScherm: {
        const naam = schil.hoofdSchermNaam || ""
        const lijst = schermen || []   // (bij het opstarten kan de lijst er nog niet zijn)
        for (const s of lijst)
            if (s.name === naam)
                return s
        return lijst.length > 0 ? lijst[0] : null
    }
    // De schermen voor een taakbalk en een bureaublad: twee schermen op precies dezelfde plek (spiegelen: de laptop en
    // de beamer tonen hetzelfde) krijgen er samen één, anders stonden er taakbalken op elkaar (2026-11).
    //
    // schermenNu is worked out again on every change of a screen (its place, size, scale) and of the list. The
    // Instantiators below remake every bar and desktop when their model gets a new array, so they get schermen, which
    // only changes when the set of screens (by name) really changes: a game that changes the resolution keeps the bars,
    // their exclusive zone, the desktop icons and the task list's state (its order, what a click minimized). A bar and
    // a desktop follow the new size of their screen through their own screen binding.
    readonly property var schermenNu: {
        const uit = []
        for (const s of Qt.application.screens) {
            if (!uit.some(u => u.virtualX === s.virtualX && u.virtualY === s.virtualY
                              && u.width === s.width && u.height === s.height))
                uit.push(s)
        }
        return uit
    }
    property var schermen: []
    // The names of a list of screens, as one key ("DP-1|HDMI-A-1").
    function schermSleutel(lijst) { return (lijst || []).map(s => s ? s.name : "").join("|") }
    // Take a new list of screens only when other screens are in it (or they are in another order).
    function volgSchermen(nieuw) {
        if (schermSleutel(nieuw) !== schermSleutel(schermen) || nieuw.length !== schermen.length)
            schermen = nieuw
    }
    onSchermenNuChanged: volgSchermen(schermenNu)
    // The screens that get a bar: every screen, or only the main screen (Settings > Taskbar > Several screens). Kept
    // the same way, so changing another taskbar setting (the clock, the style) does not remake the bars.
    readonly property var paneelSchermenNu: taakbalkStijl.schermen === "hoofd"
                                           ? schermen.filter(s => zelfdeScherm(s, hoofdScherm)) : schermen
    property var paneelSchermen: []
    onPaneelSchermenNuChanged: {
        const nieuw = paneelSchermenNu
        if (schermSleutel(nieuw) !== schermSleutel(paneelSchermen) || nieuw.length !== paneelSchermen.length)
            paneelSchermen = nieuw
    }
    // Is there a bar on this screen?
    function heeftPaneel(scherm) { return paneelSchermen.some(s => zelfdeScherm(s, scherm)) }
    // The bar (Paneel) on this screen, or null.
    function paneelOp(scherm) {
        for (let i = 0; i < panelen.count; i++) {
            const p = panelen.objectAt(i)
            if (p && zelfdeScherm(p.screen, scherm))
                return p
        }
        return null
    }
    // A w x h area minus the given pieces, as rectangles around them (for an input region). The pieces lie in one row
    // (the bar's pieces share their top and height): the room above and below that row, and the gaps beside and
    // between the pieces. A piece is widened to whole pixels, so no free rectangle covers any of it.
    function rondom(w, h, stukken) {
        const vlakken = (stukken || []).filter(v => v.width > 0 && v.height > 0)
                                       .map(v => ({ x: Math.max(0, Math.floor(v.x)), y: Math.max(0, Math.floor(v.y)),
                                                    r: Math.min(w, Math.ceil(v.x + v.width)),
                                                    b: Math.min(h, Math.ceil(v.y + v.height)) }))
                                       .sort((a, b) => a.x - b.x)
        if (vlakken.length === 0)
            return [Qt.rect(0, 0, w, h)]
        const boven = Math.min(...vlakken.map(v => v.y))
        const onder = Math.max(...vlakken.map(v => v.b))
        const uit = []
        if (boven > 0)
            uit.push(Qt.rect(0, 0, w, boven))
        let x = 0
        for (const v of vlakken) {
            if (v.x > x)
                uit.push(Qt.rect(x, boven, v.x - x, onder - boven))
            x = Math.max(x, v.r)
        }
        if (x < w)
            uit.push(Qt.rect(x, boven, w - x, onder - boven))
        if (onder < h)
            uit.push(Qt.rect(0, onder, w, h - onder))
        return uit
    }
    property var hoofdPaneel: null       // de taakbalk van het hoofdscherm (voor de test)
    readonly property int aantalPanelen: panelen.count
    readonly property int aantalBureaubladen: bureaubladen.count

    // ------------------------------------------------------------------------------------- instellingen
    property string browser: ""
    property var vastgezet: null         // de vastgezette apps (~/.config/bugos/taakbalk), null: de standaard
    property string achtergrondBeeld: instellingen.achtergrondBeeld(donker, zwart)
    // Light, dark or true black changed: the wallpaper that goes with it. Once, after both have changed (from light
    // straight to true black, donker and zwart change together: the dark picture is not decoded in between).
    function kiesAchtergrond() {
        const chosen = instellingen.achtergrondBeeld(donker, zwart)
        achtergrondBeeld = chosen !== noWallpaper ? chosen : instellingen.achtergrondBeeld(donker, zwart, true)
    }
    // The file that you chose is no picture, or no more: BugOS's own wallpaper, as when the file is gone.
    property string noWallpaper: ""
    function wallpaperFailed(file) {
        if (file === noWallpaper || file === instellingen.achtergrondBeeld(donker, zwart, true))
            return
        noWallpaper = file
        kiesAchtergrond()
    }
    onDonkerChanged: Qt.callLater(kiesAchtergrond)
    onZwartChanged: Qt.callLater(kiesAchtergrond)

    readonly property var launchers: {
        if (vastgezet !== null)
            return vastgezet
        const lijst = ["applications:bugos-files.desktop"]
        if (browser !== "")
            lijst.push("applications:" + browser + ".desktop")
        lijst.push("applications:bugos-store.desktop", "applications:bugos-settings.desktop")
        return lijst
    }
    // What the taskbar shows: the pinned apps that are installed. A pinned app that is not (the browser you picked,
    // while it is still being installed, or if it never is) would be a blank grey icon. Checked again when the start
    // menu data comes in and, while one is missing, every 20 seconds (a Flatpak install adds no file we watch).
    property int appsTel: 0
    readonly property var zichtbareLaunchers: launchers.filter(l => appsTel >= 0 && instellingen.appBestaat(l))
    Timer {
        interval: 20000
        repeat: true
        running: root.zichtbareLaunchers.length < root.launchers.length
        onTriggered: root.appsTel++
    }
    readonly property var appIdVorm: /^[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)+$/
    // An id as bugos-start-data gives it. Wine names a program after its menu entry, so with spaces and other signs (B202).
    readonly property var desktopIdPattern: /^[^\/\x00-\x1f]+\.desktop$/

    function leesInstellingen() {
        const id = instellingen.lees("browser").split("\n")[0].trim()
        browser = appIdVorm.test(id) ? id : "org.mozilla.firefox"
        const tekst = instellingen.lees("taakbalk")
        let lijst = null
        try {
            const l = tekst !== "" ? JSON.parse(tekst) : null
            if (Array.isArray(l))
                lijst = l.filter(x => typeof x === "string" && x.startsWith("applications:") && desktopIdPattern.test(x.substring(13)))
        } catch (e) {
            console.warn("BugOS-schil: taakbalk-instelling onleesbaar", e)
        }
        vastgezet = lijst
        kiesAchtergrond()
        leesTaakbalkStijl()
        readRecentApps()
        readLearned()
        readStartMenu()   // after the list: a list left from before "Recently used" was switched off is cleared
    }
    // Every choice of the taskbar with its values; the first is the default (the same as TAAKBALK_KEUZES in
    // bugos_config_scherm.py). Style: fixed across the width by default (the owner's choice, December 2026); floating
    // and the dock are options. Centred unless you chose left (docs/BRAND.md). No search on the bar by default: Start
    // searches as you type. A left-hand bar is not offered here (it falls back to the bottom).
    readonly property var taakbalkKeuzes: keuzeLijst()
    // (A function, not a binding: taakbalkStijl needs it while the object is still being made.)
    function keuzeLijst() { return {
        stijl: ["vast", "zwevend", "dock"],
        plek: ["bottom", "top"],
        grootte: ["normaal", "klein", "groot"],
        uitlijning: ["midden", "links"],
        verbergen: ["none", "dodgewindows", "autohide"],
        namen: ["icoon", "met"],
        zoeken: ["uit", "vak", "knop"],
        achtergrond: ["translucent", "opaque"],
        klok: ["tijd-datum", "tijd", "seconden"],
        groeperen: ["samen", "los"],
        schermen: ["elk", "hoofd"],
        tray: ["corner", "with-apps"]
    } }
    function leesKeuzes(stijl) {
        const uit = {}
        const keuzes = keuzeLijst()
        for (const sleutel in keuzes) {
            const waarde = stijl ? stijl[sleutel] : undefined
            uit[sleutel] = keuzes[sleutel].indexOf(waarde) >= 0 ? waarde : keuzes[sleutel][0]
        }
        return uit
    }
    function leesTaakbalkStijl() {
        let stijl = {}
        try {
            const tekst = instellingen.lees("taakbalkstijl")
            stijl = tekst !== "" ? JSON.parse(tekst) : {}
        } catch (e) {
            console.warn("BugOS-schil: taakbalkstijl onleesbaar", e)
        }
        taakbalkStijl = leesKeuzes(stijl && typeof stijl === "object" ? stijl : {})
    }
    // What Start shows below Pinned and how All apps looks. Settings > Display and appearance > Start menu keeps it in
    // ~/.config/bugos/start-menu (JSON); the shell sees a change at once (instellingen.veranderd), like the taskbar.
    // Without a choice (a fresh install, or no file) Start shows "Recently used"; a saved "all" or "none" stays.
    property var startMenuStyle: ({ below_pinned: "recent", all_apps_view: "list" })
    // The apps you used last (paths of .desktop files, newest first), for "Recently used": opened from Start, from a
    // pinned app on the taskbar, any app whose window opened (Takenlijst.qml, appOpened), and every app that starts
    // by any other route (Files, a .desktop file, a Flatpak app such as Chrome or Steam, a terminal): bugos-shell sees
    // its systemd unit appear (appStarts, shell/src/appstarts.cpp). Kept in ~/.config/bugos/start-recent-apps, so it
    // survives signing out and restarting, and read again from there each time Start opens. Only while Start shows
    // "Recently used": choosing something else clears it.
    // Also not while "Remember the files you opened" is off (Settings > Privacy; bugos-start-data reports it in the
    // start menu data as onthoud_recent): then nothing is recorded and the list is cleared. Settings writes
    // ~/.config/bugos/remember-recent when that switch changes (and empties start-recent-apps when it goes off or the
    // list is cleared), so the shell reads the start menu data again at once instead of when Start next opens.
    property var recentApps: []
    readonly property int recentAppsMax: 15
    readonly property bool rememberRecent: gegevens.onthoud_recent !== false
    function readStartMenu() {
        let style = {}
        try {
            const text = instellingen.lees("start-menu")
            style = text !== "" ? JSON.parse(text) : {}
        } catch (e) {
            console.warn("BugOS shell: start-menu setting unreadable", e)
        }
        startMenuStyle = {
            below_pinned: ["all", "recent", "none"].indexOf(style && style.below_pinned) >= 0 ? style.below_pinned : "recent",
            all_apps_view: style && style.all_apps_view === "grid" ? "grid" : "list"
        }
        forgetRecentAppsIfOff()
    }
    // "Recently used" not chosen, or remembering switched off in Settings > Privacy: forget the apps at once.
    function forgetRecentAppsIfOff() {
        if ((startMenuStyle.below_pinned !== "recent" || !rememberRecent) && recentApps.length > 0) {
            recentApps = []
            instellingen.bewaar("start-recent-apps", "[]")
        }
    }
    onRememberRecentChanged: { forgetRecentAppsIfOff(); if (!rememberRecent) forgetLearned() }
    function readRecentApps() {
        let list = []
        try {
            const text = instellingen.lees("start-recent-apps")
            const l = text !== "" ? JSON.parse(text) : []
            if (Array.isArray(l))
                list = l.filter(x => typeof x === "string" && x.endsWith(".desktop")).slice(0, recentAppsMax)
        } catch (e) {
            console.warn("BugOS shell: start-recent-apps unreadable", e)
        }
        recentApps = list
    }
    // An app was used (opened from Start, or rememberLauncher below): first in "Recently used", once. Only apps
    // (.desktop files), never a page of Settings or a file, and nothing at all unless Start shows "Recently used" and
    // remembering is on.
    function rememberStarted(pad) {
        if (typeof pad === "string" && pad.endsWith(".desktop") && pad.indexOf("/") === 0)
            learn(pad)
        if (startMenuStyle.below_pinned !== "recent" || !rememberRecent || typeof pad !== "string"
                || !pad.endsWith(".desktop") || pad.indexOf("/") !== 0)
            return
        // Apps that are no longer installed make room (once the start menu data is in), so the list keeps up to
        // recentAppsMax apps that Start can show. An app counts by its desktop id (the file name), not its folder: an
        // app that moved (a Flatpak installed again for you instead of for everyone) keeps its place.
        const apps = gegevens.apps || []
        const installed = p => apps.length === 0 || apps.some(a => a.pad === p || a.id === desktopIdOf(p))
        const id = desktopIdOf(pad)
        const list = [pad].concat(recentApps.filter(p => desktopIdOf(p) !== id && installed(p))).slice(0, recentAppsMax)
        if (JSON.stringify(list) === JSON.stringify(recentApps))
            return
        recentApps = list
        instellingen.bewaar("start-recent-apps", JSON.stringify(list))
    }
    // What search in Start learns (startLearned, ~/.config/bugos/start-learned): how often you start an app, and what you opened
    // after typing something. Only on this computer, only while remembering is on, and emptied with Recently used.
    // { used: { path: times }, picks: { typed: path } }.
    property var startLearned: ({ used: {}, picks: {} })
    readonly property int learnedMax: 200
    function readLearned() {
        let l = null
        try {
            const text = instellingen.lees("start-learned")
            l = text !== "" ? JSON.parse(text) : null
        } catch (e) {
            console.warn("BugOS shell: start-learned unreadable", e)
        }
        const map = m => m && typeof m === "object" && !Array.isArray(m) ? m : {}
        startLearned = { used: map(l && l.used), picks: map(l && l.picks) }
    }
    function learn(pad, typed) {
        if (!rememberRecent || typeof pad !== "string" || pad === "")
            return
        const used = Object.assign({}, startLearned.used), picks = Object.assign({}, startLearned.picks)
        if (typed) {
            delete picks[typed]   // (the newest is last)
            picks[typed] = pad
        } else {
            used[pad] = (Number(used[pad]) || 0) + 1
        }
        // The least used apps and the oldest searches make room. Halving everything now and then lets an old favourite go.
        const top = Object.keys(used).sort((a, b) => used[b] - used[a]).slice(0, learnedMax)
        const halve = top.length > 0 && used[top[0]] > 500
        const last = Object.keys(picks).slice(-learnedMax)
        const kept = { used: {}, picks: {} }
        top.forEach(k => { kept.used[k] = halve ? Math.ceil(used[k] / 2) : used[k] })
        last.forEach(k => { kept.picks[k] = picks[k] })
        startLearned = kept
        instellingen.bewaar("start-learned", JSON.stringify(startLearned))
    }
    function forgetLearned() {
        if (Object.keys(startLearned.used).length + Object.keys(startLearned.picks).length === 0)
            return
        startLearned = { used: {}, picks: {} }
        instellingen.bewaar("start-learned", "{}")
    }

    // An app was used from the taskbar: a pinned app clicked, or a window of an app opened (Takenlijst.qml,
    // appOpened). launcher: 'applications:<id>.desktop'. Only a real app counts, one that Start lists itself
    // (appWithId: installed, not NoDisplay or Hidden, no Settings page); a window KWin cannot match to such a .desktop
    // file (a dialog, a helper window) is skipped.
    function rememberLauncher(launcher) {
        const s = String(launcher || "")
        if (s.indexOf("applications:") !== 0)
            return
        // Before the start menu data is in (right after signing in), keep it until it is: else the first apps you
        // open would not count.
        if ((gegevens.apps || []).length === 0) {
            if (pendingLaunchers.indexOf(s) < 0)
                pendingLaunchers = pendingLaunchers.concat([s])
            return
        }
        const app = appWithId(s.substring(13))
        if (app)
            rememberStarted(app.pad)
    }
    property var pendingLaunchers: []
    function rememberPendingLaunchers() {
        const list = pendingLaunchers
        pendingLaunchers = []
        for (const l of list)
            rememberLauncher(l)
    }
    // "/var/lib/flatpak/exports/share/applications/com.google.Chrome.desktop" -> "com.google.Chrome.desktop"
    function desktopIdOf(pad) {
        const s = String(pad || "")
        return s.substring(s.lastIndexOf("/") + 1)
    }
    // Every app that starts, whatever started it (bugos-shell's AppStarts: a new systemd unit of an app). Not there
    // in the tests that run this QML without bugos-shell.
    Connections {
        target: typeof appStarts !== "undefined" ? appStarts : null
        ignoreUnknownSignals: true
        function onStarted(desktopId) { root.rememberLauncher("applications:" + desktopId) }
    }
    Connections {
        target: instellingen
        function onVeranderd(naam) {
            if (naam === "browser" || naam === "taakbalk" || naam === "achtergrond")
                root.leesInstellingen()
            else if (naam === "taakbalkstijl")
                root.leesTaakbalkStijl()
            else if (naam === "desktop-icons")
                root.readDesktopIcons()
            else if (naam === "start-menu")
                root.readStartMenu()
            else if (naam === "start-recent-apps")
                root.readRecentApps()
            else if (naam === "start-learned")
                root.readLearned()
            else if (naam === "contrast")
                root.contrast = root.leesContrast()
            else if (naam === "remember-recent")
                root.startData([], "gegevens")   // the Privacy switch changed: read onthoud_recent again
            else if (naam === "controller-overlay")
                root.controllerSettings = root.readControllerSettings()
        }
        function onDriveAnswers() {
            root.noWallpaper = ""
            root.kiesAchtergrond()
            root.appsTel++
        }
    }

    // Vastmaken aan / losmaken van de taakbalk (startmenu en rechtermuisknop op een app).
    function zetVast(url, aan) {
        const lijst = launchers.slice()
        const i = lijst.indexOf(url)
        if (aan && i < 0)
            lijst.push(url)
        else if (!aan && i >= 0)
            lijst.splice(i, 1)
        else
            return
        vastgezet = lijst
        instellingen.bewaar("taakbalk", JSON.stringify(lijst))
        gegevens = metTaakbalk(gegevens)
    }
    // A pinned app was dragged to a new place on the taskbar (Takenlijst.qml). 'order' holds the pinned apps the
    // taskbar shows, in their new order; pinned apps it does not show (not installed yet) keep their place in the
    // list, so they come back where they were.
    function saveTaskbarOrder(order) {
        const previous = launchers.slice()
        const slots = []
        previous.forEach((l, i) => { if (order.indexOf(l) >= 0) slots.push(i) })
        if (slots.length !== order.length)
            return   // the list changed in the meantime (pinned or unpinned elsewhere): keep what is saved
        const updated = previous.slice()
        slots.forEach((slot, k) => { updated[slot] = order[k] })
        if (JSON.stringify(updated) === JSON.stringify(previous))
            return
        vastgezet = updated
        instellingen.bewaar("taakbalk", JSON.stringify(updated))
    }

    // Pin to Start / Unpin from Start (the taskbar's and the desktop's right-click menus): the same favourites as the
    // start menu itself, through bugos-start-data, which answers with the new start menu data.
    readonly property var startIds: (gegevens.favorieten || []).map(a => a.id)
    function pinToStart(desktopId, pin) {
        if (!desktopIdPattern.test(desktopId))
            return
        startData([pin ? "--vastzetten" : "--losmaken", desktopId], "gegevens")
    }
    // An installed app (from the start menu data) with this desktop id, or null.
    function appWithId(desktopId) {
        return (gegevens.apps || []).find(a => a.id === desktopId && a.soort !== "instelling") || null
    }
    // For the menu of an app on the taskbar (Takenlijst.qml): the files you last opened in it, and its own actions.
    function jumpList(desktopId) {
        const app = appWithId(desktopId)
        return { recent: (gegevens.jump || {})[desktopId] || [], acties: app ? app.acties || [] : [] }
    }
    // Those files are read again when you point at the taskbar, not more often than once a minute.
    property double jumpRead: 0
    function freshenJump() {
        if (Date.now() - jumpRead < 60000 || open !== "")
            return
        jumpRead = Date.now()
        startData([], "gegevens")
    }
    function appAction(desktopId, action) {
        const app = appWithId(desktopId)
        if (app)
            openData(["--actie", app.pad, action])
    }
    readonly property var taskEntries: typeof launcherEntries !== "undefined" ? launcherEntries.entries : ({})
    // In de gegevens van het startmenu: welke apps op de taakbalk staan (dan zegt het menu 'Losmaken van taakbalk').
    function metTaakbalk(g) {
        const kopie = Object.assign({}, g)
        kopie.taakbalk_kan = true
        const op = a => Object.assign({}, a, { op_taakbalk: launchers.indexOf("applications:" + a.id) >= 0 })
        kopie.apps = (g.apps || []).map(op)
        kopie.favorieten = (g.favorieten || []).map(op)
        return kopie
    }

    // ------------------------------------------------------------------------------------- gegevens
    property var gegevens: ({ apps: [], favorieten: [], recent: [], gebruiker: { naam: "" }, taakbalk_kan: false })
    property var snelStatus: ({})
    // Do not disturb, from the notification service itself: right from the start, and also when Settings, Game mode or its end
    // time changes it. snelStatus only knows what it was when a menu was last open (B208).
    readonly property bool doNotDisturb: meldingen.doNotDisturb === true
    // Voor de icoontjes rechts op de taakbalk (internet, volume, batterij): bugos-start-data --tray, af en toe.
    property var trayStatus: ({})

    Connections {
        target: opdracht
        function onKlaar(sleutel, code, uitvoer) {
            root.readDone(sleutel)
            const changed = sleutel === "snelzet" || sleutel.startsWith("snelzet:")
            if (changed) {   // a change answered (also when it failed): see snelLezen
                root.snelZetBezig = Math.max(0, root.snelZetBezig - 1)
                root.snelZetKlaar++
                if (root.setWaitingValue(sleutel.slice(8)))
                    return   // this answer still has the value before the last one
            } else if (sleutel.startsWith("snel:")
                       && (root.snelZetBezig > 0 || Number(sleutel.slice(5)) !== root.snelZetKlaar))
                return   // read before a change was done: it would show the state from before that change
            if (sleutel.startsWith("desktop-delete:")) {
                const paths = JSON.parse(sleutel.slice(15))
                if (code !== 0)
                    root.startData(["--naar-prullenbak"].concat(paths), "desktop-deleted")
                root.desktopLast = { deleted: paths }
            }
            if (sleutel === "desktop-deleted" && code !== 0)
                root.desktopLast = null
            if ((sleutel === "desktop-deleted" || sleutel === "desktop-undone") && code !== 0) {
                let answer = { kop: sleutel === "desktop-undone" ? root.tr("Ongedaan maken lukte niet", "Could not undo")
                                                                 : root.tr("Weggooien lukte niet", "Could not delete") }
                try {
                    answer = JSON.parse(uitvoer)
                } catch (e) {
                    console.warn("BugOS shell: delete from the desktop:", code, e)
                }
                meldingen.eigenMelding(answer.kop, answer.tekst || "", "bugos-files")
            }
            if (sleutel === "find") {   // the search in Start: also when it failed, or it waits for ever
                let answer = null
                try {
                    answer = JSON.parse(uitvoer)
                } catch (e) {
                    console.warn("BugOS shell: search in Start:", code, e)
                }
                startMenu.filesFound(answer)
                return
            }
            if (code !== 0 || uitvoer === "")
                return
            try {
                if (sleutel === "gegevens") {
                    const data = JSON.parse(uitvoer)
                    if (data.kop)   // a pin that could not be saved
                        meldingen.eigenMelding(data.kop, "", "")
                    root.gegevens = root.metTaakbalk(data)
                    root.appsTel++
                    root.rememberPendingLaunchers()
                }
                else if (changed || sleutel.startsWith("snel:")) {
                    root.snelStatus = root.keepLate(JSON.parse(uitvoer),
                                                    Object.assign({}, root.snelStatus, root.trayStatus))
                    // Wat het snelmenu weet, weten de icoontjes op de taakbalk dan ook meteen.
                    const t = Object.assign({}, root.trayStatus)
                    for (const k of ["internet", "wifi", "volume", "stil", "batterij", "laadt"])
                        if (k in root.snelStatus) t[k] = root.snelStatus[k]
                    root.trayStatus = t
                } else if (sleutel === "tray")
                    root.trayStatus = root.keepLate(JSON.parse(uitvoer), root.trayStatus)
            } catch (e) {
                console.warn("BugOS-schil:", sleutel, e)
            }
        }
    }
    function startData(args, sleutel) { opdracht.voerUit(["bugos-start-data"].concat(args), sleutel || "") }
    // The status that is read again and again (the taskbar's icons, the quick menu): one read of a kind at a time. On a
    // slow or busy computer an answer takes longer than the time between two reads, and a new read on top every time made
    // it slower still (B277, B615). again: something changed just now (a volume key), so one more read follows the one
    // that runs. A read that hangs is stopped after two minutes: there is always an answer, and then the next one starts.
    property var runningReads: ({})   // key -> { args, again }
    function readStatus(args, key, again) {
        const running = runningReads[key]
        if (running) {
            running.again = running.again || again
            return
        }
        runningReads[key] = { args: args, again: false }
        opdracht.voerUit(["timeout", "120", "bugos-start-data"].concat(args), key)
    }
    function readDone(key) {
        const running = runningReads[key]
        delete runningReads[key]
        if (running && running.again)
            readStatus(running.args, key, false)
    }
    // Delete on the desktop. gio is quick; what it cannot delete goes to the code of Files, which knows why (B205).
    function deleteFiles(paths) { opdracht.voerUit(["gio", "trash"].concat(paths), "desktop-delete:" + JSON.stringify(paths)) }
    // The same for what opens a window: with a start token (Opdracht::open), so a program that is already open comes to the
    // front. For a program or a page of Settings KWin also gets the name of its .desktop file.
    function openData(args) {
        const what = args[0] === "--start" || args[0] === "--actie" ? String(args[1]) : ""
        opdracht.open(["bugos-start-data"].concat(args), what.startsWith("instelling:") ? "bugos-settings"
                      : what.endsWith(".desktop") ? what.substring(what.lastIndexOf("/") + 1, what.length - 8) : "")
    }
    // What bugos-start-data could not read in time ('late': a program that did not answer) keeps the state it had. On a
    // busy computer the taskbar said "no internet" and the sound icon disappeared. Without a state from before it is left
    // out: null would mean that there is none.
    function keepLate(fresh, old) {
        for (const key of fresh.late || []) {
            if (key in old) fresh[key] = old[key]
            else delete fresh[key]
        }
        return fresh
    }
    // The quick settings: read them (--snel) and change one (--zet, which answers with the new state). A read that
    // started before a change was answered can come back after that answer with the state from before the change:
    // the tile flipped back for up to 5 seconds, and a second click undid the change. So a read carries how many
    // changes were answered when it started, and is dropped while a change runs or when one was answered since.
    property int snelZetBezig: 0
    property int snelZetKlaar: 0
    function snelLezen() { readStatus(["--snel"], "snel:" + snelZetKlaar, false) }
    // A number (the volume, the brightness) can come as a whole row, from the wheel on the taskbar or the controller: one
    // program at a time, and when that is done the last value. All at once they finished in any order, and the volume
    // stayed at one in the middle (B197).
    property var waitingValues: ({})   // setting -> the value that waits for the one that is being set ("": none)
    function snelZet(wat, waarde) {
        const value = String(waarde), isNumber = /^[0-9]+$/.test(value)
        if (isNumber && wat in waitingValues) {
            waitingValues[wat] = value
            return
        }
        if (isNumber)
            waitingValues[wat] = ""
        snelZetBezig++
        startData(["--zet", wat, value], isNumber ? "snelzet:" + wat : "snelzet")
    }
    // The setting is done: set the value that came in meanwhile. False: there was none.
    function setWaitingValue(wat) {
        const value = waitingValues[wat] || ""
        delete waitingValues[wat]
        if (value !== "")
            snelZet(wat, value)
        return value !== ""
    }

    Component.onCompleted: {
        volgSchermen(schermenNu)
        leesInstellingen()
        readDesktopIcons()
        startData([], "gegevens")
    }

    // ------------------------------------------------------------------------------------- menu's open en dicht
    // Is a the same screen as b? By name: a window's screen (Window.screen) is a wrapper of its own, never === the
    // screen from Qt.application.screens. With ===, the Windows key opened Start on 'another' screen than the Start
    // button's, so a click on Start reopened it instead of closing it, and the button never showed it was open.
    function zelfdeScherm(a, b) { return !!a && !!b && a.name === b.name }
    // A dock with the tray next to the apps (Settings > Taskbar > Clock and quick menu): every bar (Paneel.qml) says
    // where its tray ends, per screen. The quick menu, the calendar and the notification centre then open with their
    // right edge there, above the tray, instead of in the corner. -1 (or no bar on that screen): the corner.
    property var trayEinden: ({})
    function zetTrayEind(scherm, eind) {
        if (!scherm)
            return
        const nieuw = Object.assign({}, trayEinden)
        nieuw[scherm.name] = eind
        trayEinden = nieuw
    }
    readonly property int trayEind: menuScherm && typeof trayEinden[menuScherm.name] === "number"
                                    ? trayEinden[menuScherm.name] : -1
    readonly property string trayMenuSoort: (trayEind >= 0 ? "bij" : "rechts") + randSoort
    // The left edge of a menu of this width above the tray: its right edge at the tray's end, never off the screen.
    // 'before': the room that another menu takes on its left.
    function trayMenuLinks(breed, before = 0) {
        const scherm = menuScherm ? menuScherm.width : 1280
        return Math.max(8 + before, Math.min(scherm - breed - 8, (trayEind >= 0 ? trayEind : scherm) - breed))
    }
    // The height a menu can have on the screen where it opens, with 8 px free above and below it.
    readonly property int menuRoom: (menuScherm ? menuScherm.height : 800) - paneelRuimte - 16
    // The clock opens the notifications above the calendar. On a screen that is too low for both they are next to it.
    readonly property bool clockBeside: menuRoom - kalenderVenster.height - 12 < 200
    readonly property int clockWidth: {
        const wide = (menuScherm ? menuScherm.width : 1280) - 16
        return Math.min(Math.round(380 * schaal), clockBeside ? Math.floor((wide - 12) / 2) : wide)
    }
    property string open: ""        // "start", "snel", "kalender", "meldingen", "schermkeuze", "controller", "menu" of ""
    property var menuScherm: hoofdScherm
    function toon(wat, scherm) {
        const zelfde = open === wat && (!scherm || zelfdeScherm(scherm, menuScherm))
        sluitAlles()
        if (zelfde)
            return
        menuScherm = scherm || hoofdScherm
        open = wat
        if (wat === "start") {
            startData([], "gegevens")
            readRecentApps()   // what is on disk now: the list is never older than the file
            startMenu.terugNaarBegin()
        } else if (wat === "snel" || wat === "meldingen" || wat === "kalender") {
            snelLezen()   // ook voor 'niet storen' in het meldingencentrum
        } else if (wat === "schermkeuze") {
            schermKeuzeVenster.openen()      // de schermen opnieuw lezen, de focus op wat nu geldt
        } else if (wat === "controller") {
            snelLezen()    // volume, brightness, game mode and battery as they are now
        }
        // The clock opens the notifications above the calendar (like Windows 11): they count as seen.
        if (wat === "meldingen" || wat === "kalender")
            meldingen.allesGelezen()
    }
    // Alt+F4 on the desktop or the taskbar: the shut-down choice (Plasma's own screen with Sleep, Restart, Shut down
    // and Sign out), like the "Shut down Windows" box.
    function aanUitKeuze() {
        sluitAlles()
        startData(["--aan-uit", "kiezen"])
    }
    function sluitAlles() {
        trayMenuAsked = null
        uitlegBij("", 0, null, null)
        windowPreview.hide()
        open = ""
        losMenu.sluit()
    }

    // ------------------------------------------------------------------------------------- uitleg (tooltip)
    // Wijs je een knop op de taakbalk even aan (een app in het systeemvak, de klok, het snelmenu), dan verschijnt
    // erboven wat het is. Van de ene knop naar de volgende: meteen de nieuwe uitleg (zoals Windows).
    // y: just below something on the desktop instead, y pixels from the top of the screen.
    // bron: de knop die het vraagt. Qt meldt 'de muis is op de nieuwe knop' vóór 'de muis is van de oude af': dat
    // laatste haalt de uitleg alleen weg als hij nog van die oude knop is (anders verdween de nieuwe meteen weer).
    property var uitleg: null          // wat in beeld is: { tekst, x, scherm, bron, y }
    property var uitlegWacht: null     // wat na even wachten in beeld komt
    function uitlegBij(tekst, x, scherm, bron, y) {
        if (tekst === "" || open !== "") {
            if (bron && uitlegWacht !== null && uitlegWacht.bron !== bron)
                return
            uitlegWacht = null
            uitlegKlok.stop()
            uitlegWeg.restart()
            return
        }
        uitlegWacht = { tekst: tekst, x: x, scherm: scherm || hoofdScherm, bron: bron || null, y: y }
        uitlegWeg.stop()
        if (uitleg !== null)
            uitleg = uitlegWacht
        else
            uitlegKlok.restart()
    }
    Timer { id: uitlegKlok; interval: 600; onTriggered: root.uitleg = root.uitlegWacht }
    // Even wachten met weghalen: ga je naar de knop ernaast, dan blijft de uitleg staan (en springt hij mee).
    Timer { id: uitlegWeg; interval: 120; onTriggered: if (root.uitlegWacht === null) root.uitleg = null }

    // Een los menu: x vanaf links van het scherm; y = -1: net boven de taakbalk (or just below a bar at the top).
    function toonMenu(scherm, x, y, regels, terug) {
        sluitAlles()
        menuScherm = scherm || hoofdScherm
        open = "menu"
        losMenu.openOp(menuScherm, x, y < 0 ? (paneelBoven ? 0 : 100000) : y, regels, terug)
    }

    function startApp(desktop) { openData(["--start", "/usr/share/applications/" + desktop]) }
    function instelling(pagina) { openData(["--start", "instelling:" + pagina]) }

    // Rechtermuisknop op Start: de snelle lijst van Windows (Win+X).
    function startKnopMenu(scherm, x) {
        toonMenu(scherm, x, -1, [
            { tekst: tr("Taakbeheer", "Task Manager"), icoon: "bugos-task-manager", doe: () => startApp("bugos-task-manager.desktop") },
            { tekst: tr("Instellingen", "Settings"), icoon: "bugos-settings", doe: () => startApp("bugos-settings.desktop") },
            { tekst: tr("Bestanden", "Files"), icoon: "bugos-files", doe: () => startApp("bugos-files.desktop") },
            { tekst: tr("Terminal", "Terminal"), icoon: "bugos-terminal", doe: () => startApp("bugos-terminal.desktop") },
            { tekst: tr("Probleemoplossing", "Troubleshoot"), icoon: "bugos-help", doe: () => startApp("bugos-help.desktop") },
            { scheiding: true },
            { tekst: tr("Vergrendelen", "Lock"), icoon: "system-lock-screen", doe: () => startData(["--aan-uit", "slot"]) },
            ...(gegevens.can_sleep ? [{ tekst: tr("Slaapstand", "Sleep"), icoon: "system-suspend", doe: () => startData(["--aan-uit", "slaap"]) }] : []),
            { tekst: tr("Afmelden", "Sign out"), icoon: "system-log-out", doe: () => startData(["--aan-uit", "uitloggen"]) },
            { tekst: tr("Opnieuw opstarten", "Restart"), icoon: "system-reboot", doe: () => startData(["--aan-uit", "herstarten"]) },
            { tekst: tr("Uitzetten", "Shut down"), icoon: "system-shutdown", doe: () => startData(["--aan-uit", "uitzetten"]) }
        ], r => r.doe())
    }
    // Rechtermuisknop op een lege plek van de taakbalk.
    function paneelMenu(scherm, x) {
        toonMenu(scherm, x, -1, [
            { tekst: tr("Taakbeheer", "Task Manager"), icoon: "bugos-task-manager", doe: () => startApp("bugos-task-manager.desktop") },
            bureaubladGetoond ? { tekst: tr("Open vensters tonen", "Show open windows"), icoon: "user-desktop", doe: () => bureaubladWissel() }
                              : { tekst: tr("Bureaublad tonen", "Show desktop"), icoon: "user-desktop", doe: () => bureaubladWissel() },
            { scheiding: true },
            { tekst: tr("Instellingen voor de taakbalk", "Taskbar settings"), icoon: "configure", doe: () => instelling("taakbalk") }
        ], r => r.doe())
    }
    // Rechtermuisknop op een pictogram in het systeemvak (of links, als de app alleen een menu heeft).
    property var trayMenuAsked: null   // { sleutel, scherm, x }: whose menu is on its way; anything else that opens or closes ends it
    function vakMenu(scherm, x, sleutel) {
        trayMenuAsked = { sleutel: sleutel, scherm: scherm, x: x }
        systeemvak.askMenu(sleutel)
    }
    Connections {
        target: systeemvak
        function onMenuReady(sleutel, regels) {
            const asked = root.trayMenuAsked
            if (asked === null || asked.sleutel !== sleutel)
                return
            root.trayMenuAsked = null
            if (regels.length > 0)
                root.toonMenu(asked.scherm, asked.x, -1, regels, r => systeemvak.menuKlik(sleutel, r.id))
            else   // Geen menu via D-Bus: de app tekent zijn eigen menu.
                systeemvak.contextMenu(sleutel, asked.x, root.paneelBoven ? root.paneelRuimte
                                                                          : (asked.scherm ? asked.scherm.height : 800) - root.paneelRuimte)
        }
    }
    // Right click on the desktop (pad empty) or on a file on it. What needs the icons (their places, a new name) is done by
    // Bureaublad.qml: it hears it from desktopDo.
    signal hernoemPictogram(string pad)   // Rename in that menu
    signal desktopDo(string what, real x, real y)   // "paste", "new-folder", "new-text", "undo", "sort:name" ... at x, y
    readonly property var pasteFiles: typeof fileClipboard !== "undefined" ? fileClipboard.files : []
    // The last thing that was done on the desktop, for Undo (bugos-start-data --desktop-undo): { move, pairs }, { made } or
    // { deleted }; null: nothing.
    property var desktopLast: null
    readonly property string undoWords: desktopLast === null ? ""
        : desktopLast.deleted ? tr("Weggooien ongedaan maken", "Undo delete")
        : desktopLast.made ? tr("Nieuw ongedaan maken", "Undo new")
        : desktopLast.renamed ? tr("Naam wijzigen ongedaan maken", "Undo rename")
        : desktopLast.move ? tr("Verplaatsen ongedaan maken", "Undo move") : tr("Kopiëren ongedaan maken", "Undo copy")
    function desktopUndo() {
        const last = desktopLast
        desktopLast = null
        if (last !== null)
            startData(["--desktop-undo", JSON.stringify(last)], "desktop-undone")
    }
    // How the desktop shows its icons (~/.config/bugos/desktop-icons, JSON): size "small", "medium" or "large", and hidden.
    property var desktopIcons: ({})
    function readDesktopIcons() {
        try {
            desktopIcons = JSON.parse(instellingen.lees("desktop-icons") || "{}") || {}
        } catch (e) {
            console.warn("BugOS shell: desktop-icons:", e)
        }
    }
    function setDesktopIcons(change) {
        desktopIcons = Object.assign({}, desktopIcons, change)
        instellingen.bewaar("desktop-icons", JSON.stringify(desktopIcons))
    }
    function bureaubladMenu(scherm, x, y, pad) {
        const onDesktop = instellingen.bureaubladMap
        if (pad === "") {
            const size = desktopIcons.size || "medium"
            const sizeRow = (key, nl, en) => ({ tekst: tr(nl, en), vink: "radio", gevinkt: size === key, doe: () => setDesktopIcons({ size: key }) })
            const sortRow = (key, nl, en) => ({ tekst: tr(nl, en), doe: () => desktopDo("sort:" + key, x, y) })
            const rows = [
                { tekst: tr("Beeld", "View"), icoon: "view-list-icons", closed: true, kinderen: [
                    sizeRow("large", "Grote pictogrammen", "Large icons"),
                    sizeRow("medium", "Normale pictogrammen", "Medium icons"),
                    sizeRow("small", "Kleine pictogrammen", "Small icons"),
                    { tekst: tr("Pictogrammen tonen", "Show desktop icons"), vink: "checkmark", gevinkt: desktopIcons.hidden !== true,
                      doe: () => setDesktopIcons({ hidden: desktopIcons.hidden !== true }) }] },
                { tekst: tr("Sorteren op", "Sort by"), icoon: "view-sort-ascending", closed: true, kinderen: [
                    sortRow("name", "Naam", "Name"), sortRow("modified", "Gewijzigd op", "Date modified"),
                    sortRow("type", "Soort", "Type"), sortRow("size", "Grootte", "Size")] },
                { scheiding: true }]
            if (onDesktop !== "")
                rows.push({ tekst: tr("Nieuwe map", "New folder"), icoon: "folder-new", doe: () => desktopDo("new-folder", x, y) },
                          { tekst: tr("Nieuw tekstbestand", "New text file"), icoon: "document-new", doe: () => desktopDo("new-text", x, y) })
            if (onDesktop !== "" && pasteFiles.length > 0)
                rows.push({ tekst: tr("Plakken", "Paste"), icoon: "edit-paste", doe: () => desktopDo("paste", x, y) })
            if (undoWords !== "")
                rows.push({ tekst: undoWords, icoon: "edit-undo", doe: () => desktopUndo() })
            rows.push({ scheiding: true },
                { tekst: tr("Openen in Terminal", "Open in Terminal"), icoon: "bugos-terminal",
                  doe: () => opdracht.open(["bugos-terminal", "--map", onDesktop], "bugos-terminal") },
                { tekst: tr("Bureaubladmap openen", "Open desktop folder"), icoon: "folder", doe: () => opdracht.open(["bugos-files", onDesktop], "bugos-files") },
                { scheiding: true },
                { tekst: tr("Beeldscherm", "Display"), icoon: "video-display", doe: () => instelling("scherm") },
                { tekst: tr("Achtergrond wijzigen", "Change background"), icoon: "preferences-desktop-wallpaper", doe: () => instelling("uiterlijk") })
            toonMenu(scherm, x, y, rows, r => r.doe())
            return
        }
        const klein = pad.toLowerCase()
        const desktopId = pad.endsWith(".desktop") ? pad.substring(pad.lastIndexOf("/") + 1) : ""
        const app = desktopId !== "" ? appWithId(desktopId) : null
        const folder = desktopIsFolder(pad)
        const regels = [{ tekst: tr("Openen", "Open"), icoon: "document-open", doe: () => openBestand(pad) }]
        if (folder)
            regels.push({ tekst: tr("Openen in Terminal", "Open in Terminal"), icoon: "bugos-terminal",
                          doe: () => opdracht.open(["bugos-terminal", "--map", pad], "bugos-terminal") })
        else if (desktopId === "")
            regels.push({ tekst: tr("Openen met…", "Open with…"), icoon: "view-grid",
                          doe: () => opdracht.open(["bugos-files", "--open-with", pad], "bugos-files") })
        // Of a shortcut only Start knows if its app can (B255): a game of Steam or a Windows program cannot.
        if ([".exe", ".msi", ".appimage"].some(e => klein.endsWith(e)) || (app !== null && app.quarantaine === true))
            regels.push({ tekst: tr("Openen in quarantaine", "Open in quarantine"), icoon: "security-medium",
                          doe: () => opdracht.open(["bugos-quarantaine", "--venster", pad], "bugos-quarantaine") })
        // A shortcut to an installed app: pin it to Start or to the taskbar, like Windows.
        if (app !== null) {
            const onStart = startIds.indexOf(desktopId) >= 0
            regels.push(onStart
                ? { tekst: tr("Losmaken van Start", "Unpin from Start"), icoon: "window-unpin", doe: () => pinToStart(desktopId, false) }
                : { tekst: tr("Vastmaken aan Start", "Pin to Start"), icoon: "window-pin", doe: () => pinToStart(desktopId, true) })
            const launcher = "applications:" + desktopId
            const onTaskbar = launchers.indexOf(launcher) >= 0
            regels.push(onTaskbar
                ? { tekst: tr("Losmaken van taakbalk", "Unpin from taskbar"), icoon: "window-unpin", doe: () => zetVast(launcher, false) }
                : { tekst: tr("Vastmaken aan taakbalk", "Pin to taskbar"), icoon: "window-pin", doe: () => zetVast(launcher, true) })
        }
        if (desktopId === "")
            regels.push(...packRows([pad]))
        regels.push({ tekst: tr("Tonen in Bestanden", "Show in Files"), icoon: "folder-open", doe: () => showInFiles("--kies", [pad]) })
        regels.push(...editRows([pad]))
        if (!pad.endsWith(".desktop"))   // (the name you see of a launcher is inside the file)
            regels.splice(regels.length - 1, 0,
                          { tekst: tr("Naam wijzigen", "Rename"), icoon: "edit-rename", doe: () => hernoemPictogram(pad) })
        regels.push({ scheiding: true }, { tekst: tr("Eigenschappen", "Properties"), icoon: "document-properties",
                                           doe: () => showInFiles("--eigenschappen", [pad]) })
        toonMenu(scherm, x, y, regels, r => r.doe())
    }
    // Rows that the menus of one icon and of more icons share.
    function editRows(paths) {
        return [{ scheiding: true },
                ...(typeof fileClipboard === "undefined" ? [] : [
                    { tekst: tr("Knippen", "Cut"), icoon: "edit-cut", doe: () => fileClipboard.put(paths, true) },
                    { tekst: tr("Kopiëren", "Copy"), icoon: "edit-copy", doe: () => fileClipboard.put(paths, false) }]),
                { tekst: tr("Weggooien", "Delete"), icoon: "edit-delete", doe: () => deleteFiles(paths) }]
    }
    function packRows(paths) {
        const packed = /\.(zip|7z|rar|tar|tgz|tbz2|txz|tar\.[a-z0-9]+|gz|xz|bz2|zst)$/i
        return paths.every(p => packed.test(p))
            ? [{ tekst: tr("Alles uitpakken", "Extract all"), icoon: "bugos-uitpakken", doe: () => opdracht.open(["bugos-uitpakken", "--uitpakken"].concat(paths), "bugos-uitpakken") }]
            : [{ tekst: tr("Inpakken als zip", "Compress to zip"), icoon: "bugos-uitpakken", doe: () => opdracht.open(["bugos-uitpakken", "--inpakken"].concat(paths), "bugos-uitpakken") }]
    }
    function showInFiles(how, paths) { opdracht.open(["bugos-files", how].concat(paths), "bugos-files") }
    function desktopIsFolder(pad) {
        for (let i = 0; typeof desktopFiles !== "undefined" && i < desktopFiles.count; i++)
            if (desktopFiles.get(i, "filePath") === pad)
                return desktopFiles.get(i, "likeFolder") === true
        return false
    }
    // Right click on one of several selected icons on the desktop (Bureaublad.qml): what can be done with all of them.
    function bureaubladMenuMeer(scherm, x, y, paden) {
        const lijst = (paden || []).filter(p => typeof p === "string" && p.indexOf("/") === 0)
        if (lijst.length === 0)
            return
        toonMenu(scherm, x, y, [
            { tekst: tr("Openen", "Open"), icoon: "document-open", doe: () => lijst.forEach(p => openBestand(p)) },
            ...packRows(lijst),
            { tekst: tr("Tonen in Bestanden", "Show in Files"), icoon: "folder-open", doe: () => showInFiles("--kies", lijst) },
            ...editRows(lijst)
        ], r => r.doe())
    }
    // A character that turns the rest of a name around is shown as a mark (visible_name in bugos_base.py).
    function visibleText(text) { return text.replace(/[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]/g, "\ufffd") }
    // Dubbelklik op het bureaublad: een starter start de app, de rest opent met de standaard-app.
    function openBestand(pad) {
        if (typeof desktopFiles !== "undefined" && desktopFiles.markOf(pad) === "silent") {   // (in the words of Files)
            desktopFiles.read()   // that drive can be back by now: then the sign goes
            meldingen.eigenMelding(tr("Openen lukte niet", "Could not open"),
                                   visibleText(tr("'{name}' staat op een schijf die niet reageert.", "'{name}' is on a drive that is not responding.")
                                               .replace("{name}", () => pad.substring(pad.lastIndexOf("/") + 1))), "bugos-files")
            return
        }
        openData([pad.endsWith(".desktop") ? "--start" : "--open", pad])
    }

    // Whether KWin shows the desktop: bugos-shell follows KWin's showingDesktopChanged (schil.bureaublad), because KWin
    // leaves that mode by itself (a window is activated, an app opens, Win+D). Only for the menu's wording: the toggle
    // itself asks KWin for the real state (schil.bureaubladWissel), so it never sends the same state twice.
    property bool bureaubladGetoond: false
    function bureaubladWissel() {
        if (typeof schil.bureaubladWissel === "function") {
            schil.bureaubladWissel()
            return
        }
        bureaubladGetoond = !bureaubladGetoond
        schil.bureaubladTonen(bureaubladGetoond)
    }

    Connections {
        target: schil
        function onStartmenu() { root.toon("start", root.hoofdScherm) }
        function onCloseKey() { root.aanUitKeuze() }
        function onQuickMenuKey() { root.toon("snel", root.hoofdScherm) }          // Win+A
        function onSnapLayoutsAsked(request) { root.sluitAlles(); root.snapLayouts.ask(request) }
        function onNotificationsKey() { root.toon("meldingen", root.hoofdScherm) }   // Win+N
        function onTaskKey(number) {   // Win+1 to Win+9: that app on the taskbar, as a click on it
            const bar = root.paneelOp(root.hoofdScherm)
            if (bar)
                bar.useTask(number - 1)
        }
        // Win+X: the Start button's right-click menu on the main screen; pressed again, it closes.
        function onSnelleLijst() {
            if (root.open === "menu") {
                root.sluitAlles()
                return
            }
            const p = root.paneelOp(root.hoofdScherm)
            root.startKnopMenu(root.hoofdScherm, p ? p.startKnopPlek() : 0)
        }
        function onBureaublad(tonen) { root.bureaubladGetoond = tonen }
    }
    // De taakbalk van het hoofdscherm tekende zijn eerste beeld (Paneel.qml): dan mag het opstartscherm (KSplash) weg.
    // Eén keer; de schil (C++) let erop dat het maar één keer gaat, en alleen als hij het bureaublad van de sessie is.
    property bool klaarGemeld: false
    function bureaubladKlaar() {
        if (klaarGemeld)
            return
        klaarGemeld = true
        schil.bureaubladKlaar()
    }

    // Win+P (of een nieuw scherm aan een laptop): de schermkeuze. Nog een keer terwijl hij open is: de volgende tegel.
    Connections {
        target: schermkeuze
        function onTonen() {
            if (root.open === "schermkeuze")
                root.schermKeuzeVenster.volgende()
            else
                root.toon("schermkeuze", root.hoofdScherm)
        }
        function onVerbergen() { if (root.open === "schermkeuze") root.sluitAlles() }
    }
    Timer {   // het snelmenu bijwerken zolang het open is (zoals in Plasma)
        interval: 5000; repeat: true; running: root.open === "snel"
        onTriggered: root.snelLezen()
    }
    Timer {   // de icoontjes op de taakbalk (internet, volume, batterij): af en toe, en meteen bij het begin
        id: trayKlok
        interval: 20000; repeat: true; running: root.open !== "snel"; triggeredOnStart: true
        onTriggered: root.readStatus(["--tray"], "tray", false)
    }
    // Volume of helderheid met een toets veranderd (het venstertje in beeld): het luidsprekertje meteen bijwerken.
    Connections {
        target: osd
        function onGetoond() { trayNa.restart() }
    }
    Timer { id: trayNa; interval: 400; onTriggered: root.readStatus(["--tray"], "tray", true) }

    // ------------------------------------------------------------------------------------- per scherm
    property Instantiator bureaubladen: Instantiator {
        model: root.schermen
        delegate: Bureaublad {
            required property var modelData
            r: root
            screen: modelData
            hoofd: modelData === root.hoofdScherm
            onCloseRequested: root.aanUitKeuze()
        }
    }

    // Een klik naast een open menu sluit het (een doorzichtige laag eronder, over het hele scherm van dat menu).
    property LaagVenster vangnet: LaagVenster {
        id: vangnet
        objectName: "vangnet"
        soort: "vangnet"
        screen: root.menuScherm
        width: screen ? screen.width : 1280
        height: screen ? screen.height : 800
        color: "#01000000"
        visible: root.open !== ""
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: root.sluitAlles() }
        // Not over the taskbar of its screen: a click on an app, the quick menu or the clock goes to the bar itself,
        // which closes the open menu and does what was clicked, in one click (like Windows). Only the bar's own pieces
        // are left free (Paneel.vlakkenOpEigenScherm): a floating bar or a dock only takes the mouse on those, so a
        // click in its margin or next to the dock must still land here and close the menu.
        readonly property var vrij: {
            if (!root.heeftPaneel(screen))
                return []
            const balk = root.paneelOp(screen)
            if (!balk) {
                const band = Math.min(height, root.paneelRuimte)
                return [root.paneelBoven ? Qt.rect(0, band, width, height - band) : Qt.rect(0, 0, width, height - band)]
            }
            return root.rondom(width, height, balk.vlakkenOpEigenScherm)
        }
        function geefVrij() {
            if (typeof schil.invoer === "function")
                schil.invoer(vangnet, vrij)
        }
        // Once per event loop turn (a dock's pieces move while its apps come and go).
        onVrijChanged: Qt.callLater(geefVrij)
        onVisibleChanged: if (visible) geefVrij()
    }

    // A bar on every screen (the default), or only on the main screen (Settings > Taskbar > Several screens).
    property Instantiator panelen: Instantiator {
        model: root.paneelSchermen
        delegate: Paneel {
            required property var modelData
            r: root
            screen: modelData
            hoofd: modelData === root.hoofdScherm
            objectName: hoofd ? "paneel" : "paneel-extra"
            onCloseRequested: root.aanUitKeuze()
            Component.onCompleted: if (hoofd) root.hoofdPaneel = this
        }
    }
    // A fullscreen window is active on one of the screens (a bar's volScherm, from Takenlijst.qml fullscreenActive:
    // only a real, visible window with a size counts, never a nameless or zero-size leftover). The notification service
    // then holds popups back while "Quiet during games and movies" is on (meldingen.fullscreen, shell/src/meldingen.h).
    readonly property bool fullscreenActive: {
        const n = panelen ? panelen.count : 0
        for (let i = 0; i < n; i++) {
            const p = panelen.objectAt(i)
            if (p && p.volScherm === true)
                return true
        }
        return false
    }
    Binding {
        target: meldingen
        property: "fullscreen"
        value: root.fullscreenActive
    }

    // ------------------------------------------------------------------------------------- los menu
    property MenuVenster losMenu: MenuVenster {
        objectName: "losMenu"
        o: root.o
        schaal: root.schaal
        onderRand: root.paneelBoven ? 0 : root.paneelRuimte + 8
        bovenRand: root.paneelBoven ? root.paneelRuimte + 8 : 0
        onDicht: if (root.open === "menu") root.open = ""
        onCloseRequested: root.sluitAlles()
    }

    // ------------------------------------------------------------------------------------- startmenu
    property LaagVenster startVenster: LaagVenster {
        objectName: "startVenster"
        onCloseRequested: root.sluitAlles()
        openAnimation: true
        openOrigin: root.taakbalkStijl.uitlijning === "links" ? (root.paneelBoven ? Item.TopLeft : Item.BottomLeft)
                                                              : (root.paneelBoven ? Item.Top : Item.Bottom)
        // Above the Start button: in the middle with a centred taskbar (the default), on the left otherwise. Below it
        // with a bar at the top.
        soort: (root.taakbalkStijl.uitlijning === "links" ? "links" : "midden") + root.randSoort
        marge: root.menuMarge
        screen: root.menuScherm
        width: startMenu.implicitWidth
        height: startMenu.implicitHeight
        visible: root.open === "start"
        onVisibleChanged: if (visible) requestActivate()

        SM.StartMenu {
            id: startMenu
            anchors.fill: parent
            schaal: root.schaal
            contrast: root.contrast
            maxHoogte: Math.min(root.menuRoom, Math.max(420, Math.min(720, root.menuRoom - 56)))
            maxWidth: (root.menuScherm ? root.menuScherm.width : 1280) - 16
            gegevens: root.gegevens
            nederlands: root.nederlands
            belowPinned: root.startMenuStyle.below_pinned
            allAppsView: root.startMenuStyle.all_apps_view
            recentApps: root.recentApps
            learned: root.startLearned
            radius: 12
            border.color: root.o.rand
            onStart: pad => { root.rememberStarted(pad); root.openData(["--start", pad]); root.sluitAlles() }
            onOpenBestand: pad => { root.openData(["--open", pad]); root.sluitAlles() }
            onFindFiles: text => opdracht.voerUit(["timeout", "10", "bugos-start-data", "--find", text], "find")
            onShowInFolder: path => root.openData(["--show", path])
            onAanUit: actie => { root.startData(["--aan-uit", actie]); root.sluitAlles() }
            onAppActie: (pad, actie) => root.openData(["--actie", pad, actie])
            onVastzetten: (id, aan) => root.startData([aan ? "--vastzetten" : "--losmaken", id], "gegevens")
            onTaakbalk: (id, aan) => root.zetVast("applications:" + id, aan)
            onVerwijderApp: flatpak => root.openData(["--verwijder", flatpak])
            onQuarantaine: pad => root.openData(["--quarantaine", pad])
            onPicked: (text, pad) => root.learn(pad, text)
            onOpenStore: appId => root.openData(["--store", appId])
            onSearchStore: text => root.openData(["--store-search", text])
            onSearchWeb: text => root.openData(["--web", text])
            onOpenBin: root.openData(["--bin"])
            onOpenCalendar: root.toon("kalender", root.menuScherm)
            onForgetFile: path => root.startData(["--forget", path], "gegevens")
            onPinOrder: ids => root.startData(["--order"].concat(ids), "gegevens")
            onSaveFolders: folders => root.startData(["--folders", JSON.stringify(folders)], "gegevens")
            onSluiten: root.sluitAlles()
        }
        Shortcut { sequence: "Escape"; onActivated: root.sluitAlles() }
    }

    // ------------------------------------------------------------------------------------- snelmenu
    property LaagVenster snelVenster: LaagVenster {
        objectName: "snelVenster"
        onCloseRequested: root.sluitAlles()
        openAnimation: true
        openOrigin: root.paneelBoven ? Item.TopRight : Item.BottomRight
        soort: root.trayMenuSoort
        vanLinks: root.trayMenuLinks(width)
        marge: root.menuMarge
        screen: root.menuScherm
        width: Math.round(snelMenu.implicitWidth)
        height: Math.round(snelMenu.implicitHeight)
        visible: root.open === "snel"
        // Closed: the next time it opens on the buttons again (not in edit mode or in a list).
        onVisibleChanged: visible ? requestActivate() : snelMenu.reset()

        QM.QuickMenu {
            id: snelMenu
            anchors.fill: parent
            schaal: root.schaal
            contrast: root.contrast
            status: root.snelStatus
            nederlands: root.nederlands
            radius: 12
            border.color: root.o.rand
            onZet: (wat, waarde) => root.snelZet(wat, waarde)
            onKlaar: root.sluitAlles()
            onOpen: wat => {
                root.instelling(wat === "instellingen" ? "start" : wat)
                root.sluitAlles()
            }
        }
        // Escape in a list (sound output, Add) or in edit mode goes back one step first, like Windows 11.
        Shortcut { sequence: "Escape"; onActivated: if (!snelMenu.back()) root.sluitAlles() }
    }

    // ------------------------------------------------------------------------------------- kalender
    // The calendar and the notifications above it are two windows, but one panel: Tab goes from one to the other (B203).
    function tabTo(item, event) {
        event.accepted = open === "kalender"
        if (!event.accepted)
            return   // the notifications on their own: round in that window
        item.Window.window.requestActivate()
        item.forceActiveFocus(Qt.TabFocusReason)
    }
    property LaagVenster kalenderVenster: LaagVenster {
        objectName: "kalenderVenster"
        onCloseRequested: root.sluitAlles()
        openAnimation: true
        openOrigin: root.paneelBoven ? Item.TopRight : Item.BottomRight
        soort: root.trayMenuSoort
        vanLinks: root.trayMenuLinks(width, root.clockBeside ? width + 12 : 0)
        marge: root.menuMarge
        screen: root.menuScherm
        width: root.clockWidth
        height: kalender.implicitHeight + 32
        visible: root.open === "kalender"
        onVisibleChanged: {
            if (!visible)
                return
            kalender.today = new Date()
            kalender.maand = kalender.today.getMonth()
            kalender.jaar = kalender.today.getFullYear()
            kalender.forceActiveFocus()
        }

        Rectangle {
            anchors.fill: parent
            radius: 12
            color: root.o.surface
            border.color: root.o.rand
            ColumnLayout {
                id: kalender
                objectName: "calendarMonth"
                // For the red circle. MonthGrid has a 'today' as well, but only works it out for another month: the circle
                // stayed on the day you signed in (B198).
                property date today: new Date()
                property int maand: today.getMonth()
                property int jaar: today.getFullYear()
                Timer {   // midnight, with the calendar open
                    interval: 10000
                    repeat: true
                    running: root.kalenderVenster.visible
                    onTriggered: if (new Date().toDateString() !== kalender.today.toDateString()) kalender.today = new Date()
                }
                anchors.fill: parent
                anchors.margins: 16
                spacing: 8
                RowLayout {
                    Text {
                        Layout.fillWidth: true
                        text: Qt.locale().standaloneMonthName(kalender.maand) + " " + kalender.jaar
                        textFormat: Text.PlainText
                        color: root.o.tekst
                        font.pixelSize: Math.round(16 * root.schaal)
                        font.bold: true
                    }
                    PaneelKnop {
                        id: previousMonth
                        Keys.onBacktabPressed: event => root.tabTo(allesWissen.visible ? allesWissen : nietStoren, event)
                        naam: root.tr("Vorige maand", "Previous month"); o: root.o; maat: Math.round(30 * root.schaal)
                        onGeklikt: { if (kalender.maand === 0) { kalender.maand = 11; kalender.jaar-- } else kalender.maand-- }
                        Text { anchors.centerIn: parent; text: "‹"; color: root.o.tekst; font.pixelSize: Math.round(18 * root.schaal) }
                    }
                    PaneelKnop {
                        id: nextMonth
                        Keys.onTabPressed: event => root.tabTo(nietStoren, event)
                        naam: root.tr("Volgende maand", "Next month"); o: root.o; maat: Math.round(30 * root.schaal)
                        onGeklikt: { if (kalender.maand === 11) { kalender.maand = 0; kalender.jaar++ } else kalender.maand++ }
                        Text { anchors.centerIn: parent; text: "›"; color: root.o.tekst; font.pixelSize: Math.round(18 * root.schaal) }
                    }
                }
                DayOfWeekRow {
                    Layout.fillWidth: true
                    locale: Qt.locale()
                    delegate: Text { required property string shortName; text: shortName; textFormat: Text.PlainText; color: root.o.tekst2; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Math.round(12 * root.schaal) }
                }
                MonthGrid {
                    Layout.fillWidth: true
                    month: kalender.maand
                    year: kalender.jaar
                    locale: Qt.locale()
                    delegate: Rectangle {
                        objectName: "calendarDay"
                        required property var model
                        readonly property bool isToday: model.day === kalender.today.getDate()
                            && model.month === kalender.today.getMonth() && model.year === kalender.today.getFullYear()
                        implicitWidth: 38
                        implicitHeight: 34
                        radius: 17
                        color: isToday ? root.o.accent : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: parent.model.day
                            textFormat: Text.PlainText
                            color: parent.isToday ? root.o.accentTekst : (parent.model.month === kalender.maand ? root.o.tekst : root.o.tekst3)
                            font.pixelSize: Math.round(13 * root.schaal)
                        }
                    }
                }
            }
        }
        Shortcut { sequence: "Escape"; onActivated: root.sluitAlles() }
    }

    // ------------------------------------------------------------------------------------- meldingencentrum
    property LaagVenster meldingenCentrum: LaagVenster {
        objectName: "meldingenCentrum"
        onCloseRequested: root.sluitAlles()
        openAnimation: true
        openOrigin: root.paneelBoven ? Item.TopRight : Item.BottomRight
        // Opened from the clock: above the calendar, as in Windows 11 (the bar has no separate bell), or on its left.
        readonly property bool opKalender: root.open === "kalender"
        readonly property bool beside: opKalender && root.clockBeside
        soort: beside ? "bij" + root.randSoort : root.trayMenuSoort
        vanLinks: beside ? root.trayMenuLinks(width, width + 12) - width - 12 : root.trayMenuLinks(width)
        readonly property int kalenderRuimte: opKalender && !beside ? root.kalenderVenster.height + 12 : 0
        marge: root.menuMarge + kalenderRuimte
        screen: root.menuScherm
        width: root.clockWidth
        // At most to 72 px from the top of the screen; on a low one to 8 px.
        height: Math.min(centrumKolom.implicitHeight + 32,
                         Math.max(root.menuRoom - kalenderRuimte - 64, Math.min(240, root.menuRoom - kalenderRuimte)))
        visible: root.open === "meldingen" || opKalender
        onVisibleChanged: {
            if (!visible)
                return
            requestActivate()
            centrumLijst.currentIndex = 0
            centrumLijst.positionViewAtBeginning()
            centrumKolom.forceActiveFocus()   // the first Tab goes to the first control, not on from where you were last time
        }

        // The notification centre (docs/BRAND.md, December 2026, design "A"): the notifications grouped per app, newest
        // app first, each on a soft tile; Do not disturb as a switch; Clear all at the bottom.
        // Updated in place, by id: with a new array for every change the list jumped to the top (B213).
        ListModel {
            id: centreModel
            function sync() {
                const groups = new Map()   // the name of an app: its notifications
                for (const m of meldingen.geschiedenis)
                    groups.set(m.app || "", (groups.get(m.app || "") || []).concat([m]))
                const rows = []
                groups.forEach(group => group.forEach((m, i) => rows.push({ nid: m.id, first: i === 0, json: JSON.stringify(m) })))
                const ids = rows.map(r => r.nid)
                for (let i = count - 1; i >= 0; i--)
                    if (ids.indexOf(get(i).nid) < 0)
                        remove(i)
                rows.forEach((row, i) => {
                    let at = i
                    while (at < count && get(at).nid !== row.nid)
                        at++
                    if (at === count) {
                        insert(i, row)
                        return
                    }
                    if (at !== i)
                        move(at, i, 1)
                    set(i, row)
                })
            }
            Component.onCompleted: sync()
        }
        Connections {
            target: meldingen
            function onGeschiedenisVeranderd() { centreModel.sync() }
        }

        Rectangle {
            anchors.fill: parent
            radius: root.o.rGroot
            color: root.o.surface
            border.color: root.o.rand
            ColumnLayout {
                id: centrumKolom
                anchors.fill: parent
                anchors.margins: 16
                anchors.bottomMargin: 8
                spacing: 12
                RowLayout {
                    spacing: 8
                    Text {
                        Layout.fillWidth: true
                        text: root.tr("Meldingen", "Notifications")
                        color: root.o.tekst
                        font.pixelSize: Math.round(17 * root.schaal)
                        font.bold: true
                        elide: Text.ElideRight
                    }
                    Text {
                        text: root.tr("Niet storen", "Do not disturb")
                        color: root.o.tekst2
                        font.pixelSize: Math.round(12 * root.schaal)
                    }
                    // A switch, like in Settings: red and to the right when on.
                    Rectangle {
                        id: nietStoren
                        objectName: "nietStorenKnop"
                        readonly property bool aan: root.doNotDisturb
                        signal geklikt()
                        implicitWidth: 34; implicitHeight: 20; radius: 10
                        color: aan ? root.o.accent : root.o.schuifUit
                        Accessible.role: Accessible.CheckBox
                        Accessible.name: root.tr("Niet storen", "Do not disturb")
                        Accessible.checkable: true
                        Accessible.checked: aan
                        Accessible.onPressAction: geklikt()
                        Accessible.onToggleAction: geklikt()
                        activeFocusOnTab: true
                        Keys.onReturnPressed: geklikt()
                        Keys.onEnterPressed: geklikt()
                        Keys.onSpacePressed: geklikt()
                        Keys.onTabPressed: event => allesWissen.visible ? event.accepted = false : root.tabTo(previousMonth, event)
                        Keys.onBacktabPressed: event => root.tabTo(nextMonth, event)
                        Rectangle {   // with the keyboard on it
                            anchors.fill: parent
                            anchors.margins: -4
                            radius: 14
                            color: "transparent"
                            visible: nietStoren.activeFocus
                            border.width: 2
                            border.color: root.o.accent
                        }
                        Rectangle {
                            x: nietStoren.aan ? parent.width - width - 3 : 3
                            anchors.verticalCenter: parent.verticalCenter
                            width: 14; height: 14; radius: 7
                            color: root.o.accentTekst
                            Behavior on x { NumberAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
                        }
                        MouseArea { anchors.fill: parent; anchors.margins: -6; onClicked: nietStoren.geklikt() }
                        onGeklikt: root.snelZet("niet_storen", aan ? "uit" : "aan")
                    }
                }
                // Even stil (een app deelt je scherm, xdg-desktop-portal-kde vroeg Inhibit): zeg dat, anders lijkt het
                // alsof meldingen kapot zijn. Ze komen wel hieronder in de lijst.
                Rectangle {
                    objectName: "stilRegel"
                    visible: meldingen.stil === true
                    Layout.fillWidth: true
                    implicitHeight: stilTekst.implicitHeight + 16
                    radius: 8
                    color: root.o.letOpZacht
                    Text {
                        id: stilTekst
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: 12
                        anchors.rightMargin: 12
                        wrapMode: Text.WordWrap
                        textFormat: Text.PlainText
                        color: root.o.tekst
                        font.pixelSize: Math.round(13 * root.schaal)
                        text: (meldingen.stilDoor || "") !== ""
                              ? root.tr("Meldingen staan even stil, op vraag van %1. Ze komen hieronder wel binnen.",
                                        "Notifications are paused, as asked by %1. They still arrive below.").arg(meldingen.stilDoor)
                              : root.tr("Meldingen staan even stil, op vraag van een app. Ze komen hieronder wel binnen.",
                                        "Notifications are paused, as asked by an app. They still arrive below.")
                    }
                }
                // Nothing: the bell and a calm sentence.
                ColumnLayout {
                    visible: meldingen.geschiedenis.length === 0
                    Layout.fillWidth: true
                    Layout.topMargin: 20
                    Layout.bottomMargin: 28
                    spacing: 10
                    Image {
                        Layout.alignment: Qt.AlignHCenter
                        width: 32; height: 32
                        sourceSize.width: 32; sourceSize.height: 32
                        source: "image://icon/notifications?kleur=" + String(root.o.tekst3).slice(-6)
                    }
                    Text {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        text: root.tr("Geen meldingen. Alles is rustig.", "No notifications. All quiet.")
                        color: root.o.tekst2
                        font.pixelSize: Math.round(14 * root.schaal)
                    }
                }
                ListView {
                    id: centrumLijst
                    objectName: "centrumLijst"
                    visible: meldingen.geschiedenis.length > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredHeight: contentHeight
                    clip: true
                    spacing: 6
                    model: centreModel
                    highlightFollowsCurrentItem: false
                    delegate: Melding {
                        required property int index
                        required property int nid
                        required property bool first
                        required property string json
                        activeFocusOnTab: ListView.isCurrentItem || activeFocus
                        onActiveFocusChanged: if (activeFocus) centrumLijst.positionViewAtIndex(index, ListView.Contain)
                        width: centrumLijst.width
                        melding: JSON.parse(json)
                        compact: true
                        groepKop: first
                        toonTijd: true
                        o: root.o
                        tr: root.tr
                        schaal: root.schaal
                        onDicht: meldingen.uitGeschiedenis(nid)
                        onActie: sleutel => meldingen.actieUitGeschiedenis(nid, sleutel)
                        onGroepDicht: root.wisMeldingen(melding.app || "")
                    }
                }
                // Clear all: a line, then the words in red on the right.
                Rectangle {
                    visible: meldingen.geschiedenis.length > 0
                    Layout.fillWidth: true
                    implicitHeight: 1
                    color: root.o.rand
                }
                Text {
                    id: allesWissen
                    objectName: "allesWissen"
                    signal geklikt()
                    visible: meldingen.geschiedenis.length > 0
                    Layout.alignment: Qt.AlignRight
                    Layout.bottomMargin: 4
                    text: root.tr("Alles wissen", "Clear all")
                    color: wisMuis.containsMouse ? root.o.accentHover : root.o.accent
                    font.pixelSize: Math.round(13 * root.schaal)
                    font.weight: Font.DemiBold
                    Accessible.role: Accessible.Button
                    Accessible.name: text
                    Accessible.onPressAction: geklikt()
                    activeFocusOnTab: true
                    Keys.onReturnPressed: geklikt()
                    Keys.onEnterPressed: geklikt()
                    Keys.onSpacePressed: geklikt()
                    Keys.onTabPressed: event => root.tabTo(previousMonth, event)
                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: -5
                        radius: 8
                        color: "transparent"
                        visible: allesWissen.activeFocus
                        border.width: 2
                        border.color: root.o.accent
                    }
                    MouseArea { id: wisMuis; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; onClicked: allesWissen.geklikt() }
                    onGeklikt: meldingen.wisGeschiedenis()
                }
            }
        }
        Shortcut { sequence: "Escape"; onActivated: root.sluitAlles() }
    }

    // ------------------------------------------------------------------------------------- uitleg (tooltip)
    property LaagVenster uitlegVenster: LaagVenster {
        id: uitlegVenster
        objectName: "uitlegVenster"
        soort: "uitleg"
        // Hij pakt de muis niet: de knop eronder blijft 'aangewezen', en klikken gaat gewoon naar de taakbalk.
        flags: Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        screen: root.uitleg ? root.uitleg.scherm : root.hoofdScherm
        width: Math.ceil(uitlegTekst.width) + 24
        height: Math.ceil(uitlegTekst.height) + 16
        visible: root.uitleg !== null && root.open === ""
        // Boven de taakbalk (below a bar at the top), in het midden van de knop, maar nooit buiten het scherm.
        function zetNeer() {
            if (!root.uitleg)
                return
            const sb = screen ? screen.width : 1280
            const sh = screen ? screen.height : 800
            schil.plaats(uitlegVenster, Math.round(Math.max(8, Math.min(root.uitleg.x - width / 2, sb - width - 8))),
                         root.uitleg.y > 0 ? Math.round(Math.min(root.uitleg.y, sh - height - 8)) : root.naastPaneel(height, sh))
        }
        onWidthChanged: zetNeer()
        onHeightChanged: zetNeer()
        Connections {
            target: root
            function onUitlegChanged() { uitlegVenster.zetNeer() }
        }
        Rectangle {
            anchors.fill: parent
            radius: 8
            color: root.o.surface
            border.color: root.o.rand
            Text {
                id: uitlegTekst
                objectName: "uitlegTekst"
                x: 12
                y: 8
                width: Math.min(implicitWidth, Math.round(336 * root.schaal))
                text: root.uitleg ? root.uitleg.tekst : ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                maximumLineCount: 6
                elide: Text.ElideRight
                color: root.o.tekst
                font.pixelSize: Math.round(13 * root.schaal)
            }
        }
    }

    // ------------------------------------------------------------------------------------- window previews
    // Hover an app with windows on the taskbar: a card with a live picture of each window (WindowPreview.qml; the
    // task list asks for it, Paneel.qml passes it on).
    property WindowPreview windowPreview: WindowPreview { r: root }
    // Snap layouts under the maximize button of a window, or with Win+Z (the KWin script bugos_snaplayouts asks for them).
    property SnapLayouts snapLayouts: SnapLayouts { r: root }

    // ------------------------------------------------------------------------------------- Win+P: de schermkeuze
    property SchermKeuze schermKeuzeVenster: SchermKeuze { r: root; onCloseRequested: root.sluitAlles() }

    // ------------------------------------------------------------------------------------- the controller overlay
    // The Guide button of a controller opens it over a game (ControllerOverlay.qml). Settings > Devices > Controllers
    // writes ~/.config/bugos/controller-overlay: {"on": true, "hold": false}; off closes every controller.
    readonly property bool hasGamepads: typeof gamepads !== "undefined" && gamepads !== null
    property var controllerSettings: readControllerSettings()
    function readControllerSettings() {
        try {
            const d = JSON.parse(instellingen.lees("controller-overlay") || "{}")
            return { on: d.on !== false, hold: d.hold === true }
        } catch (e) {
            return { on: true, hold: false }
        }
    }
    Binding {
        target: root.hasGamepads ? gamepads : null
        property: "enabled"
        value: root.controllerSettings.on
    }
    Binding {
        target: root.hasGamepads ? gamepads : null
        property: "holdMode"
        value: root.controllerSettings.hold
    }
    Connections {
        target: root.hasGamepads ? gamepads : null
        ignoreUnknownSignals: true
        function onGuide() { root.controllerGuide() }
    }
    // The Guide button: open the overlay, or close it again. Not while Steam or a game Steam started is in front:
    // there the Guide button is Steam's (its own overlay; Settings shows this as 'controllers-overlay-steam').
    function controllerGuide() {
        if (open === "controller") {
            sluitAlles()
            return
        }
        if (!controllerSettings.on)
            return
        const w = frontWindow
        if (w && hasGamepads && gamepads.steamOwns(w.pid, w.appId)) {
            console.info("BugOS-schil: Guide button left to Steam:", w.appId)
            return
        }
        controllerOverlay.openen(w)
        toon("controller", hoofdScherm)
    }
    // The window in front ({ appId, pid, title }; Takenlijst.qml activeWindow), null without one.
    property var frontWindow: hoofdPaneel ? hoofdPaneel.activeWindow : null
    function closeWindow(info) { return hoofdPaneel ? hoofdPaneel.closeWindow(info) : false }
    function windowOpen(info) { return hoofdPaneel ? hoofdPaneel.hasWindow(info) : false }
    property ControllerOverlay controllerOverlay: ControllerOverlay { r: root; onCloseRequested: root.sluitAlles() }

    // ------------------------------------------------------------------------------------- volume, helderheid (OSD)
    property LaagVenster osdVenster: LaagVenster {
        objectName: "osdVenster"
        soort: "osd"
        marge: root.paneelBoven ? 48 : root.paneelRuimte + 48
        screen: root.hoofdScherm
        width: Math.round(300 * root.schaal)
        height: 56
        visible: osdKlok.running
        Timer { id: osdKlok; interval: 1800 }
        Connections {
            target: osd
            function onGetoond() { osdKlok.restart() }
        }
        Rectangle {
            anchors.fill: parent
            radius: 28
            color: root.o.surface
            border.color: root.o.rand
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 18
                anchors.rightMargin: 20
                spacing: 12
                Image {
                    Layout.preferredWidth: 22; Layout.preferredHeight: 22
                    sourceSize.width: 44; sourceSize.height: 44
                    visible: osd.icoon !== ""
                    // A line icon (volume, brightness) in the text colour (Pictogram in main.cpp).
                    source: visible ? "image://icon/" + encodeURIComponent(osd.icoon) + "?kleur=" + String(root.o.tekst).slice(-6) : ""
                }
                Text {
                    objectName: "osdTekst"
                    visible: osd.waarde < 0
                    Layout.fillWidth: true
                    text: osd.tekst
                    color: root.o.tekst
                    font.pixelSize: Math.round(15 * root.schaal)
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                }
                Rectangle {
                    objectName: "osdBalk"
                    visible: osd.waarde >= 0
                    Layout.fillWidth: true
                    height: 6
                    radius: 3
                    color: root.o.rand
                    Rectangle {
                        width: parent.width * Math.min(1, Math.max(0, osd.waarde / Math.max(1, osd.maximum)))
                        height: parent.height
                        radius: 3
                        color: root.o.accent
                    }
                }
                Text {
                    visible: osd.waarde >= 0
                    text: osd.waarde
                    textFormat: Text.PlainText
                    color: root.o.tekst
                    font.pixelSize: Math.round(14 * root.schaal)
                    Layout.preferredWidth: Math.round(30 * root.schaal)
                    horizontalAlignment: Text.AlignRight
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------- meldingen
    property var cardsShown: []   // ids of the notification cards already on screen (they slide in only once)
    Connections {
        target: meldingen
        // A card that comes back slides in again.
        function onLijstVeranderd() {
            const now = meldingen.lijst.map(card => card.id)
            root.cardsShown = root.cardsShown.filter(id => now.indexOf(id) >= 0)
        }
    }
    property LaagVenster meldingVenster: LaagVenster {
        id: cardWindow
        objectName: "meldingVenster"
        soort: "melding"
        marge: 12
        screen: root.hoofdScherm
        width: Math.round(380 * root.schaal)
        height: Math.max(1, kaartjes.implicitHeight)
        readonly property real room: (screen ? screen.height : 800) - root.paneelRuimte - 2 * marge
        // KWin closes this window when its monitor goes away. Make a new one a moment later, on a monitor that is left; the
        // cards stayed invisible, and an urgent one, which waits for you, kept every later card away as well (B195).
        property bool closed: false
        visible: meldingen.lijst.length > 0 && !closed
        onCloseRequested: {
            closed = true
            reopen.restart()
        }
        Timer {
            id: reopen
            interval: 300
            onTriggered: cardWindow.closed = false
        }

        Column {
            id: kaartjes
            width: parent.width
            spacing: 8
            Repeater {
                id: cards
                model: meldingen.lijst
                delegate: Melding {
                    id: card
                    required property var modelData
                    required property int index
                    width: kaartjes.width
                    // As many cards as fit on the screen: the urgent ones first, then the newest. The others are in the
                    // notification centre, and come back here when there is room again.
                    visible: {
                        let taken = 0
                        for (let i = 0; i < cards.count; i++) {
                            const other = cards.itemAt(i)
                            if (other && (other.modelData.dringend === modelData.dringend ? i > index : other.modelData.dringend))
                                taken += other.height + kaartjes.spacing
                        }
                        return taken === 0 || taken + height <= cardWindow.room
                    }
                    melding: modelData
                    o: root.o
                    tr: root.tr
                    schaal: root.schaal
                    onDicht: meldingen.sluit(modelData.id)
                    onActie: sleutel => meldingen.actie(modelData.id, sleutel)
                    // A new card slides in from the right and fades in (200 ms, OutCubic). The list is rebuilt
                    // whenever a card comes or goes, so only a card that was not on screen before moves.
                    transform: Translate { id: slide }
                    Component.onCompleted: {
                        if (root.cardsShown.indexOf(modelData.id) >= 0)
                            return
                        root.cardsShown = root.cardsShown.concat([modelData.id])
                        slideIn.start()
                    }
                    ParallelAnimation {
                        id: slideIn
                        NumberAnimation { target: slide; property: "x"; from: 48; to: 0; duration: Math.round(200 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic }
                        NumberAnimation { target: card; property: "opacity"; from: 0; to: 1; duration: Math.round(200 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic }
                    }
                }
            }
        }
    }
}
