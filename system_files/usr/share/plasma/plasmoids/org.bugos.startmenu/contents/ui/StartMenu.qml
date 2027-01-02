// BugOS startmenu - het menu zelf.
//
// Step 6 of the redesign: a search field on top, then your pinned apps and
// "Recommended" (recently opened files) in two columns. Below that, in the
// same scrolling page: the apps you used last (the default), "All apps" from A
// to Z under letter headers (or as a grid), or nothing (belowPinned /
// allAppsView, Settings > Display and appearance > Start menu). At the bottom:
// you, Lock, and one power button with a small menu (Sleep, Sign out, Restart, Shut down).
//
// Dit bestand gebruikt alleen gewone QtQuick, zodat het ook buiten Plasma
// getest kan worden. main.qml koppelt het aan de taakbalk.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Templates as T

Rectangle {
    id: menu
    // 'Grote letters' (KDE: 10 punten gewoon, 12 groot): de letters hier groeien mee (U067).
    // In Plasma zet main.qml dit via Kirigami.Theme (dat verandert meteen mee, Qt.application.font niet) (U084).
    property real schaal: Qt.application.font.pointSize > 0
        ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1

    // Gegevens van bugos-start-data (apps, favorieten, recent, gebruiker).
    property var gegevens: ({ apps: [], favorieten: [], recent: [], gebruiker: { naam: "" }, taakbalk_kan: false })
    property bool nederlands: true
    // What Start shows below Pinned (Settings > Display and appearance > Start menu; bugos-shell reads ~/.config/bugos/start-menu):
    // "recent" (the apps you used last, the default), "all" (every app from A to Z) or "none".
    property string belowPinned: "recent"
    // How All apps looks: "list" (one app per line under letter headers, the default) or "grid" (tiles like Pinned).
    property string allAppsView: "list"
    // The apps you used last, newest first (paths of .desktop files): opened from Start or the taskbar, or an app
    // whose window opened. bugos-shell keeps this list, and only while "recent" is chosen.
    property var recentApps: []
    // How many of them "Recently used" shows at most.
    readonly property int recentAppsShown: 2 * columns
    // What you use most and what you picked in search, kept by bugos-shell (Shell.qml, startLearned) while remembering is on:
    // { used: { path of an app: how often }, picks: { what you typed: what you opened } }.
    property var learned: ({ used: {}, picks: {} })
    // "Remember the files you opened" (Settings > Privacy, kdeglobals [RecentDocuments] UseRecent, which
    // bugos-start-data reports as onthoud_recent): off, and "Recently used" shows no apps either.
    readonly property bool rememberRecent: gegevens.onthoud_recent !== false
    // (With apps in the list but none shown, every one of them is pinned: nothing to explain then.)
    readonly property bool nothingRecent: !rememberRecent || recentApps.length === 0
    // Hoe een pictogram getekend wordt (in Plasma: Kirigami.Icon).
    property Component icoonTekenaar: Image {
        property string naam: ""
        // A line icon (search, lock, power, pin...) and an app icon (BugOS app icons are line drawings without a tile):
        // its lines in the menu's text colour, so light on dark (bugos-shell, Pictogram in main.cpp). Only pixels in
        // the ink colour change; a red accent and other apps' own colours stay. Not for file icons (lines on paper), nor for
        // an app that gives the path of its icon.
        property bool lijn: false
        source: naam === "" ? "" : "image://icon/" + encodeURIComponent(naam)
            + (lijn && naam.indexOf("/") !== 0 ? "?kleur=" + String(menu.tekst).slice(-6) : "")
        sourceSize.width: width
        sourceSize.height: height
        fillMode: Image.PreserveAspectFit
    }
    // Who reads a photo: bugos-shell itself, with limits for a file that turns out to be something else (Photo in main.cpp). Plasma does
    // not have that (main.qml).
    property string photos: "image://photo/"

    signal start(string pad)
    signal openBestand(string pad)
    signal findFiles(string text)                // look for files and folders; the answer comes back through filesFound()
    signal showInFolder(string path)             // open Files with this file chosen
    signal aanUit(string actie)
    signal sluiten()
    // Uit het menu van de rechtermuisknop op een app (appMenu, onderaan). main.qml geeft ze door aan
    // bugos-start-data (--actie, --vastzetten/--losmaken, --taakbalk, --verwijder).
    signal appActie(string pad, string actie)    // een eigen actie van de app, bv. Firefox 'new-private-window'
    signal vastzetten(string id, bool aan)       // Vastmaken aan Start (aan) of Losmaken van Start
    signal taakbalk(string id, bool aan)         // Vastmaken aan taakbalk (aan) of Losmaken van taakbalk
    signal verwijderApp(string flatpak)          // de Winkel openen op die app (daar staat 'Verwijderen')
    signal quarantaine(string pad)               // de app openen in quarantaine (bugos-quarantaine)
    signal picked(string text, string pad)       // you opened this from search, after typing this
    signal openStore(string appId)               // the Store, on an app you do not have yet
    signal searchStore(string text)
    signal searchWeb(string text)                // look it up in the browser, or go to the address you typed
    signal openBin()                             // the recycle bin, in Files
    signal openCalendar()
    signal forgetFile(string path)               // take a file off Recommended
    signal pinOrder(var ids)                     // the pinned apps in a new order
    signal saveFolders(var folders)              // the folders among them: [{ name, ids }]

    // Huisstijl
    readonly property bool donker: palette.window.hslLightness < 0.5
    property string contrast: ""   // a contrast theme (the BugOS shell sets it, see Shell.qml)
    readonly property Design o: Design { donker: menu.donker; zwart: menu.donker && palette.window.hslLightness < 0.02; contrast: menu.contrast }   // zelfde kleuren en maten als de BugOS-apps
    readonly property color rood: o.accent
    readonly property color tekst: palette.windowText
    readonly property color tekst2: o.tekst2
    readonly property color vlak: o.knop          // knoppen, net als in de apps
    readonly property color zweef: o.knopHover    // aanwijzen
    readonly property color lijnkleur: o.rand
    readonly property string display: o.kopLetter

    // "All apps ›" while Start shows something else below Pinned: then All apps is shown there until the menu closes.
    property bool allAppsOpened: false
    readonly property string shownBelow: allAppsOpened ? "all"
        : (["all", "recent", "none"].indexOf(belowPinned) >= 0 ? belowPinned : "recent")
    // All apps as a grid: each row of the list below Pinned holds up to 'columns' apps (A to Z, no letter headers).
    // Recently used is always a grid.
    readonly property bool gridRows: shownBelow === "recent" || shownBelow === "all" && allAppsView === "grid"
    // Pinned and the grid: 6 in a row, like Windows 11, and fewer when the screen is too narrow for that.
    readonly property int columns: Math.max(1, Math.min(6, Math.floor((implicitWidth - 36) / 96)))
    // The rows below Pinned (the model of the start page): { apps: [one app, or up to 'columns' in the grid], letter }.
    readonly property var belowRows: rowsBelow()
    // In the grid: the column of the marked app in the current row (the arrows move it).
    property int gridColumn: 0
    // The column of Pinned (or Recommended) you came from into the list: Up from its first row goes back there.
    property int listEntryColumn: 0
    // The marked row shows the red focus ring only when you got there with the keyboard (not after a click on
    // "All apps ›"); any key in the list turns it on.
    property bool listRing: true
    // Room for the scroll bar on the right, so it never covers the last tile or a row's highlight.
    readonly property int scrollRuimte: begin.contentHeight > begin.height + 1 ? 12 : 0
    property string zoekTekst: zoeksleutel(zoekveld.text.trim())

    function tr(nl, en) { return nederlands ? nl : en }
    // Mark an icon from icoonTekenaar as a line icon (only the Image of bugos-shell has 'lijn'; Kirigami.Icon in
    // Plasma recolours line icons itself).
    function lijnIcoon(item) { if (item && item.hasOwnProperty("lijn")) item.lijn = true }
    // Kleine letters zonder accenten: 'izleyici' vindt 'İzleyici', 'cafe' vindt 'café' (zoals bugos-start-data) (U268)
    // Precies dezelfde regel als bugos-start-data (U280): NFKD, kleine letters, accenten weg, ß wordt ss, ς wordt σ
    function zoeksleutel(t) {
        return String(t).normalize("NFKD").toLowerCase().replace(/[\u0300-\u036f]/g, "").replace(/ß/g, "ss").replace(/ς/g, "σ")
    }
    // Zoeken vindt apps én de pagina's van Instellingen (soort "instelling").
    // Best first (Enter opens the first): the name starts with it, then the words of the name do, then it is somewhere in the
    // name, then only in the search words. At an equal place the apps come first: the one with exactly this name, then those
    // of BugOS itself (U098), then the pages of Settings, and the single settings last. One word at the start of a single
    // setting counts as any word in it, or "Store the replay in" comes before BugOS Store (B235).
    function score(a, woorden) {
        const naam = zoeksleutel(a.naam).replace(/-/g, "")   // "Wi-Fi" telt als "wifi"
        const typed = zoekTekst.replace(/-/g, ""), words = woorden.map(w => w.replace(/-/g, ""))
        const parts = naam.split(/[\s()]+/)
        let place = naam.indexOf(typed) === 0 ? 0
            : words.every(w => parts.some(d => d.indexOf(w) === 0)) ? 1
            : naam.indexOf(words[0]) >= 0 ? 2 : 3
        let exact = naam === typed
        // Its other names: "word" is Writer, "paint" the paint program you have (bugos_start_search.py).
        for (const other of a.names || []) {
            if (other === typed) {
                place = 0
                exact = exact || a.soort === "actie"
            } else if (other.indexOf(typed) === 0) {
                place = Math.min(place, 1)
            }
        }
        if (place === 3) {   // only a search word: one that starts like this is a better one than one with it in the middle
            const key = " " + String(a.zoek || "").replace(/[^a-z0-9\u0080-\uffff]+/g, " ")
            place = words.every(w => key.indexOf(" " + w) >= 0) ? 3 : 4
        }
        if (a.soort === "actie")
            return place * 7 + (exact ? 0 : 3)
        if (a.soort === "winkel")
            return place * 7 + (exact ? 4 : 6)
        if (a.soort !== "instelling")   // the more you use an app, the higher it is among what fits as well
            return place * 7 + (exact ? 0 : 2 + (String(a.id || "").indexOf("bugos-") === 0 ? 0 : 1) - Math.min(1.9, 0.4 * Math.log2(1 + (learned.used[a.pad] || 0))))
        if (String(a.pad || "").indexOf("#") < 0)
            return place * 7 + 4
        return (place === 0 && words.length === 1 ? 1 : place) * 7 + (place === 0 ? 5 : 6)
    }
    // What you opened before after typing this (or after typing more than this): that is what you mean now too.
    function pickedBefore() {
        const picks = learned.picks || {}
        if (picks[zoekTekst])
            return picks[zoekTekst]
        const longer = Object.keys(picks).filter(t => t.indexOf(zoekTekst) === 0)
        return longer.length > 0 ? picks[longer[longer.length - 1]] : ""   // (the newest is last)
    }
    // The apps and pages of Settings that fit, with how well (score(); below 21: by name, not only by a search word).
    function matches() {
        if (zoekTekst === "")
            return []
        const woorden = zoekTekst.split(/\s+/)
        const key = a => a.zoek || zoeksleutel(a.naam)
        const before = pickedBefore()
        // An app you do not have only counts from three letters on, else every letter fills the list with the Store.
        const all = gegevens.apps.concat((gegevens.extra || []).filter(a => a.soort !== "winkel" || zoekTekst.length > 2))
        const pick = fits => withoutDoubles(all.filter(fits).map((a, i) => ({ a: a, s: a.pad === before ? -1 : score(a, woorden), i: i }))
            .sort((x, y) => x.s - y.s || x.i - y.i))
        const found = pick(a => woorden.every(w => key(a).indexOf(w) >= 0))
        if (found.length > 0 || !woorden.some(w => w.length > 3))
            return found
        // Nothing: a typing mistake? ("frefox", "instelingen")
        const nearly = woorden.map(oneMistake)
        return pick(a => nearly.every(w => w.test(key(a))))
    }
    function gevonden() { return matches().map(x => x.a) }
    // A single setting that is called what its page is called ("Wi-Fi" on "Wi-Fi and internet") says the same twice.
    function withoutDoubles(found) {
        const words = a => zoeksleutel(a.naam).replace(/-/g, "").split(/[^a-z0-9\u0080-\uffff]+/)
        const pages = {}
        for (const x of found)
            if (x.a.soort === "instelling" && String(x.a.pad).indexOf("#") < 0)
                pages[x.a.pad] = words(x.a)
        return found.filter(x => {
            const page = pages[String(x.a.pad).split("#")[0]]
            return x.a.soort !== "instelling" || String(x.a.pad).indexOf("#") < 0 || !page || !words(x.a).every(w => page.indexOf(w) >= 0)
        })
    }
    // A sum: "12*7", "(3 + 4) / 2", "15% van 80" is not one. The answer as text in your notation, or "" when it is no sum.
    function sum(text) {
        const t = String(text).replace(/\s+/g, "").replace(/=$/, "").replace(/[x×]/gi, "*").replace(/[÷:]/g, "/").replace(/−/g, "-")
        if (!/^[-+(]*[\d.,]+[)%]*([-+*\/^][-+(]*[\d.,]+[)%]*)+$/.test(t) && !/^\(.*\)$/.test(t))
            return ""
        // A date, a phone number or a version is not a sum: 06-12345678, 12-08-2026.
        if (/^\d+(-\d+)+$/.test(t) && !/\s/.test(text) && (t.split("-").length > 2 || t.charAt(0) === "0"))
            return ""
        let i = 0
        const number = () => {
            const m = /^\d*[.,]?\d+|^\d+[.,]?/.exec(t.slice(i))
            if (!m)
                throw "no number"
            i += m[0].length
            return Number(m[0].replace(",", "."))
        }
        const factor = () => {
            if (t[i] === "-") { i++; return -factor() }
            if (t[i] === "+") { i++; return factor() }
            let v
            if (t[i] === "(") {
                i++
                v = terms()
                if (t[i++] !== ")")
                    throw "no )"
            } else {
                v = number()
            }
            while (t[i] === "%") { i++; v /= 100 }
            if (t[i] === "^") { i++; v = Math.pow(v, factor()) }
            return v
        }
        const product = () => {
            let v = factor()
            while (t[i] === "*" || t[i] === "/")
                v = t[i++] === "*" ? v * factor() : v / factor()
            return v
        }
        const terms = () => {
            let v = product()
            while (t[i] === "+" || t[i] === "-")
                v = t[i++] === "+" ? v + product() : v - product()
            return v
        }
        try {
            const v = terms()
            if (i !== t.length || !isFinite(v))
                return ""
            const out = String(Number(v.toPrecision(12)))
            return nederlands ? out.replace(".", ",") : out
        } catch (e) {
            return ""
        }
    }
    // An address of a website, that opens as it is (the same rule as WEB_ADDRESS of bugos-start-data).
    function isAddress(text) {
        return /^(https?:\/\/\S+|(\d{1,3}\.){3}\d{1,3}(:\d+)?(\/\S*)?|([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(:\d+)?(\/\S*)?)$/i.test(text)
    }
    // A word with one letter wrong, missing, too many or swapped, at the start of a word. Short words must be right.
    // The same rule as one_mistake() in bugos_find_files.py.
    function oneMistake(word) {
        const e = t => t.replace(/[.*+?^${}()|[\]\\\/-]/g, "\\$&")
        const forms = [e(word)]
        for (let i = 1; word.length > 3 && i < word.length; i++) {
            forms.push(e(word.slice(0, i)) + ".?" + e(word.slice(i + 1)))
            forms.push(e(word.slice(0, i)) + "." + e(word.slice(i)))
            if (i + 1 < word.length)
                forms.push(e(word.slice(0, i) + word[i + 1] + word[i] + word.slice(i + 2)))
        }
        return new RegExp("(^|[^a-z0-9])(" + forms.join("|") + ")")
    }

    // ------------------------------------------------------------------- your files, in search ---
    // bugos-start-data --find looks through your folders (bugos_find_files.py). A moment after the last key, one search at a time.
    property var foundFiles: ({ text: "", files: [] })
    property string askedFor: ""          // the search that runs now
    property bool openWhenFound: false    // Enter came before the files did
    readonly property string typed: zoekveld.text.trim()
    readonly property bool filesKnown: typed.length < 2 || foundFiles.text === typed
    onTypedChanged: { openWhenFound = false; if (typed.length > 1) findSoon.restart(); else findSoon.stop() }
    Timer { id: findSoon; interval: 160; onTriggered: menu.askFiles() }
    function askFiles() {
        if (askedFor !== "" || filesKnown)
            return
        askedFor = typed
        findFiles(typed)
    }
    // The answer: { text, files }, or null when it did not work.
    function filesFound(answer) {
        const asked = askedFor, marked = zoekLijst.activeFocus ? zoekLijst.model[zoekLijst.currentIndex] : null
        askedFor = ""
        if (typed !== asked) {   // you typed on meanwhile
            if (!findSoon.running) askFiles()
            return
        }
        foundFiles = { text: asked, files: answer && answer.files || [] }
        // What you had marked with the arrows stays marked.
        if (marked)
            zoekLijst.currentIndex = Math.max(0, zoekLijst.model.findIndex(r => r.app.pad === marked.app.pad))
        if (openWhenFound) {
            openWhenFound = false
            openEerste()
        }
    }
    // Do your files go first? When you typed a type of file ("zip", "pdf": 'kinds' of bugos-start-data), or when nothing else has
    // that name. But never before an app with that name, and an app that has to do with it ("browser") only gives way to a type.
    function filesLead(found) {
        const byName = found.filter(x => x.s < 21), setting = x => x.a.soort === "instelling"
        const kinds = gegevens.kinds || []
        return byName.every(setting)
            && (zoekTekst.split(/\s+/).some(w => kinds.indexOf(w) >= 0) || byName.length === 0 && found.every(setting))
    }
    // What search shows: { app, heading }. The best match on top (Enter opens it), then the apps, your files and Settings, and
    // what only has to do with it last.
    readonly property int perHeading: 6
    function searchRows() {
        const found = matches()
        const files = foundFiles.text === typed && typed.length > 1 ? foundFiles.files : []
        const setting = x => x.a.soort === "instelling", store = x => x.a.soort === "winkel"
        const byName = found.some(x => x.s < 21)
        const filesFirst = files.length > 0 && filesLead(found)
        const answer = sum(typed)
        const address = isAddress(typed)
        const web = { soort: "web", pad: typed, naam: address ? tr("Openen in je browser", "Open in your browser")
                                                              : tr("Zoeken op internet", "Search the web"), uitleg: typed, icoon: "internet-web-browser" }
        const best = answer !== "" ? { soort: "som", pad: answer, naam: answer, icoon: "bugos-rekenmachine",
                                       uitleg: tr("Enter kopieert het antwoord", "Press Enter to copy the answer") }
            : address ? web : filesFirst ? files[0] : found.length > 0 ? found[0].a : files[0]
        // Always a way on: what is not here can be in the Store or on the web.
        const further = typed.length < 2 || answer !== "" ? [] : [
            ...(found.some(x => x.s < 21 && !setting(x)) || address ? []
                : [{ soort: "winkelzoek", pad: typed, naam: tr("Zoeken in de Winkel", "Search the Store"), uitleg: typed, icoon: "bugos-store" }]),
            web].filter(a => a !== best).map(a => ({ app: a, heading: tr("Verder zoeken", "Search further") }))
        if (!best)   // nothing here at all: the web first, that is what Enter does then
            return further.reverse()
        const shown = byName || filesFirst ? found.filter(x => x.s < 21) : found
        const apps = [tr("Apps", "Apps"), shown.filter(x => !setting(x) && !store(x)).map(x => x.a)]
        const own = [tr("Bestanden en mappen", "Files and folders"), files]
        const settings = [tr("Instellingen", "Settings"), shown.filter(setting).map(x => x.a)]
        const inStore = [tr("In de Winkel", "In the Store"), shown.filter(store).map(x => x.a)]
        const rows = [{ app: best, heading: answer !== "" ? tr("Antwoord", "Answer") : tr("Beste resultaat", "Best match") }], more = []
        for (const [heading, group] of [...(filesFirst ? [own, apps, settings] : [apps, own, settings]), inStore]) {
            const rest = group.filter(a => a !== best), most = group === inStore[1] ? 3 : perHeading
            rest.slice(0, most).forEach(a => rows.push({ app: a, heading: heading }))
            if (most === perHeading)
                more.push(...rest.slice(most))
        }
        // What only has your word somewhere in its search words: not when something is called that, or it hides the rest.
        more.push(...found.filter(x => shown.indexOf(x) < 0 && x.s < 28 && !store(x)).slice(0, perHeading).map(x => x.a))
        return rows.concat(more.map(a => ({ app: a, heading: tr("Meer resultaten", "More results") })), further)
    }
    // Recommended: an app you just installed and did not open yet, then the files you use most and last.
    readonly property var recommended: {
        const used = p => recentApps.indexOf(p) >= 0 || (learned.used || {})[p] > 0
        const added = (gegevens.added || []).map(id => gegevens.apps.find(a => a.id === id)).filter(a => a && !used(a.pad))
            .slice(0, 2).map(a => ({ naam: a.naam, map: tr("Net geïnstalleerd", "Recently added"), icoon: a.icoon, app: a }))
        const files = gegevens.recent.map(f => ({ naam: f.naam, map: f.map, icoon: f.icoon, app: {
            id: f.pad, pad: f.pad, naam: f.naam, icoon: f.icoon, soort: "bestand", gevonden: true, recent: true } }))
        return added.concat(files).slice(0, 6)
    }
    // The letter header an app goes under in All apps: 'É' and 'é' under E (the same key as search), digits and
    // signs under '#', a script without capitals (Chinese, Japanese) under its own first sign.
    function letterOf(naam) {
        const c = zoeksleutel(String(naam || "").trim()).charAt(0).toUpperCase()
        if (c === "")
            return "#"
        if (c.toLowerCase() !== c)
            return c
        return c.charCodeAt(0) > 0x2ff ? c : "#"
    }
    // "Alle apps" laat alleen echte programma's zien: A to Z, '#' first, each with its letter.
    function alleAppsLijst() {
        return gegevens.apps.filter(a => a.soort !== "instelling")
            .map(a => ({ app: a, letter: letterOf(a.naam), sleutel: zoeksleutel(a.naam) }))
            .sort((x, y) => (x.letter === "#") !== (y.letter === "#") ? (x.letter === "#" ? -1 : 1)
                  : x.letter.localeCompare(y.letter) || x.sleutel.localeCompare(y.sleutel))
    }
    // The apps of 'recentApps' that are still installed (no Settings pages, no app twice), newest first, at most
    // recentAppsShown. Nothing while remembering is off in Settings > Privacy. An app is found by its path, or else by
    // its desktop id (the file name): a Flatpak installed again for you instead of for everyone keeps its place.
    function recentAppList() {
        const out = []
        if (!rememberRecent)
            return out
        for (const pad of (recentApps || [])) {
            const id = String(pad).substring(String(pad).lastIndexOf("/") + 1)
            const a = gegevens.apps.find(x => x.pad === pad && x.soort !== "instelling")
                || gegevens.apps.find(x => x.id === id && x.soort !== "instelling")
            if (a && out.indexOf(a) < 0 && !gegevens.favorieten.some(f => f.id === a.id))
                out.push(a)
            if (out.length >= recentAppsShown)
                break
        }
        return out
    }
    // An app that is pinned is in view already, right above: Recently used is for the others.
    function rowsOf(apps) {
        const rows = []
        for (let i = 0; i < apps.length; i += columns)
            rows.push({ apps: apps.slice(i, i + columns), letter: "" })
        return rows
    }
    function rowsBelow() {
        if (shownBelow === "recent")
            return rowsOf(recentAppList())
        if (shownBelow !== "all")
            return []
        const lijst = alleAppsLijst()
        if (!gridRows)
            return lijst.map(x => ({ apps: [x.app], letter: x.letter }))
        // The grid is dense, like Windows 11: no letter headers (a letter with one app would leave a row nearly
        // empty), just A to Z in rows of 'columns'.
        return rowsOf(lijst.map(x => x.app))
    }
    function rowLength(i) {
        const r = belowRows[i]
        return r ? r.apps.length : 0
    }
    // The app that Enter opens in the list below Pinned (the marked row; in the grid the marked column).
    function currentBelowApp() {
        const r = belowRows[begin.currentIndex]
        return r ? r.apps[Math.min(gridRows ? gridColumn : 0, r.apps.length - 1)] : null
    }

    // ------------------------------------------------------ the keyboard on the start page ---
    // Arrows move between the tiles of Pinned, the files of Recommended and the list below them; Up from the top row
    // goes back to the search field, typing always searches (naarZoekveld).
    function headerSections() {
        const h = begin.headerItem
        if (!h)
            return []
        const s = []
        if (h.pinned.count > 0)
            s.push({ naam: "pinned", rep: h.pinned, columns: columns })
        if (h.files.count > 0)
            s.push({ naam: "files", rep: h.files, columns: 2 })
        return s
    }
    // A column in a section with 'van' columns, in one with 'naar' columns (6 tiles above 2 files: left half, right half).
    function mapColumn(kolom, van, naar) {
        return Math.min(naar - 1, Math.floor(kolom * naar / van))
    }
    function focusInHeader(sectie, index) {
        const s = headerSections()[sectie]
        const item = s ? s.rep.itemAt(Math.max(0, Math.min(index, s.rep.count - 1))) : null
        if (item)
            item.forceActiveFocus(Qt.TabFocusReason)
        return item !== null
    }
    // Into the list below Pinned, on its first row. kolom: the column you came from (the grid keeps it).
    function focusList(kolom) {
        if (begin.count === 0)
            return false
        listRing = true
        listEntryColumn = kolom
        begin.currentIndex = 0
        gridColumn = Math.max(0, Math.min(kolom, rowLength(0) - 1))
        if (begin.currentItem)
            begin.currentItem.forceActiveFocus()
        else
            begin.forceActiveFocus()
        begin.verschuif(() => begin.positionViewAtIndex(0, ListView.Contain))
        return true
    }
    // Down in the search field: the first pinned app (or whatever comes first on the start page).
    function focusFirst() {
        return headerSections().length > 0 ? focusInHeader(0, 0) : focusList(0)
    }
    // An arrow on a tile of Pinned or a file of Recommended. sectieNaam: "pinned" or "files"; index: its place.
    function moveInHeader(sectieNaam, index, key) {
        const secs = headerSections()
        const si = secs.findIndex(s => s.naam === sectieNaam)
        if (si < 0)
            return false
        const s = secs[si]
        const n = s.rep.count
        const rij = Math.floor(index / s.columns)
        const kolom = index % s.columns
        if (key === Qt.Key_Left) {
            if (index > 0) focusInHeader(si, index - 1)
        } else if (key === Qt.Key_Right) {
            if (index < n - 1) focusInHeader(si, index + 1)
        } else if (key === Qt.Key_Up) {
            if (rij > 0) {
                focusInHeader(si, index - s.columns)
            } else if (si > 0) {
                const p = secs[si - 1]
                const laatsteRij = Math.floor((p.rep.count - 1) / p.columns)
                focusInHeader(si - 1, Math.min(p.rep.count - 1, laatsteRij * p.columns + mapColumn(kolom, s.columns, p.columns)))
            } else {
                zoekveld.forceActiveFocus()
            }
        } else if (key === Qt.Key_Down) {
            if (rij < Math.floor((n - 1) / s.columns))
                focusInHeader(si, Math.min(n - 1, index + s.columns))
            else if (si < secs.length - 1)
                focusInHeader(si + 1, mapColumn(kolom, s.columns, secs[si + 1].columns))
            else
                focusList(mapColumn(kolom, s.columns, columns))
        } else {
            return false
        }
        return true
    }
    // Up from the first row of the list: back to the last row above it (Recommended, or Pinned).
    function leaveListUp() {
        const secs = headerSections()
        if (secs.length === 0) {
            zoekveld.forceActiveFocus()
            return
        }
        const s = secs[secs.length - 1]
        const laatsteRij = Math.floor((s.rep.count - 1) / s.columns)
        focusInHeader(secs.length - 1, Math.min(s.rep.count - 1,
            laatsteRij * s.columns + mapColumn(gridRows ? gridColumn : listEntryColumn, columns, s.columns)))
    }
    // Scroll the start page just enough to show this tile or file (a focused item never sits under the edge).
    // The top row of Pinned shows its heading too.
    function ensureVisible(item, metKop) {
        if (!item || !begin.contentItem)
            return
        begin.verschuif(function () {
            const y = item.mapToItem(begin.contentItem, 0, 0).y
            if (metKop)
                begin.contentY = begin.originY
            else if (y - 4 < begin.contentY)
                begin.contentY = Math.max(begin.originY, y - 4)
            else if (y + item.height + 4 > begin.contentY + begin.height)
                begin.contentY = y + item.height + 4 - begin.height
        })
    }
    // "All apps ›": to All apps on the start page (shown there for now if Start shows something else below Pinned),
    // its heading at the top and the first app marked, so Enter or the arrows go on from there.
    function showAllApps(viaToetsenbord) {
        allAppsOpened = belowPinned !== "all"
        Qt.callLater(function () {
            if (begin.count === 0)
                return
            listRing = !!viaToetsenbord
            listEntryColumn = 0
            begin.currentIndex = 0
            gridColumn = 0
            if (begin.currentItem)
                begin.currentItem.forceActiveFocus()
            else
                begin.forceActiveFocus()
            const kop = begin.headerItem ? begin.headerItem.belowHeading : null
            // The header may just have changed height (the line of an empty Recently used went away): lay it and
            // the page out first, else the heading's place is measured where it was.
            if (begin.headerItem && typeof begin.headerItem.ensurePolished === "function")
                begin.headerItem.ensurePolished()
            begin.forceLayout()
            if (kop) {
                const eind = begin.originY + Math.max(0, begin.contentHeight - begin.height)
                begin.verschuif(() => {
                    begin.contentY = Math.max(begin.originY, Math.min(kop.mapToItem(begin.contentItem, 0, 0).y - 4, eind))
                })
            }
        })
    }
    // Typ je verder terwijl de lijst de focus heeft, dan gaat de tekst gewoon in het zoekveld.
    function naarZoekveld(e) {
        // Sneltoetsen (Ctrl+A, Alt+…) zijn geen zoektekst (U223)
        if (e.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            return
        if (e.key === Qt.Key_Backspace) {
            zoekveld.forceActiveFocus()
            zoekveld.text = zoekveld.text.slice(0, -1)
            e.accepted = true
        } else if (e.text.length > 0 && e.text.trim() !== "" && e.key !== Qt.Key_Return && e.key !== Qt.Key_Enter) {
            zoekveld.forceActiveFocus()
            zoekveld.text += e.text
            e.accepted = true
        }
    }
    function openEerste() {
        const rows = searchRows()
        // A file can be what you mean, and those come a moment later.
        if (!filesKnown && !(rows[0] && rows[0].app.soort === "som") && !isAddress(typed) && filesLead(matches())) {
            openWhenFound = true
            askFiles()
        } else if (rows.length > 0) {
            openFound(rows[0].app)
        }
    }
    // ------------------------------------------- menu van de rechtermuisknop ---
    // Rechtermuisknop (of de Menu-toets, Shift+F10, of lang ingedrukt houden) op een app: een menu voor DIE app,
    // zoals in Windows 11. Vroeger kwam hier het menu van de Start-knop zelf (Taakbeheer, Instellingen, ...),
    // bij elke app hetzelfde: niemand vond daar 'Nieuw privévenster' van Firefox.
    // appMenuApp: de app waar het menu nu bij hoort. appMenuRegels: wat erin staat, op volgorde; elke regel is
    // { soort, tekst, icoon, id, lijn } (lijn: een scheidingslijn erboven).
    property var appMenuApp: null
    property var appMenuRegels: []
    // De plek in de lijsten, om terug te zetten als na 'Vastmaken' de nieuwe gegevens komen (anders sprong
    // 'Alle apps' na elke klik terug naar boven, want een nieuw model begint bovenaan).
    property var plekTerug: null

    // Is dit de toets voor het menu van de rechtermuisknop? De Menu-toets (naast de rechter Ctrl) of Shift+F10,
    // net als in Windows.
    function isMenuToets(e) {
        return e.key === Qt.Key_Menu || (e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier))
    }

    // A pinned folder or file (pinned in Files, bugos-start-data path_pin): soort "map" or "bestand". It opens like
    // a recent file (--open, the default app or Files), not as an app.
    function isPadPin(app) { return !!app && (app.soort === "map" || app.soort === "bestand") }
    function openApp(app) {
        if (isPadPin(app)) openBestand(app.pad)
        else if (app.soort === "groep") folderPopup.show(app)
        else if (app.soort === "actie") doAction(app.pad)
        else if (app.soort === "winkel") openStore(app.pad)
        else if (app.soort === "winkelzoek") searchStore(app.pad)
        else if (app.soort === "web") searchWeb(app.pad)
        else if (app.soort === "som") { copyBox.text = app.pad; copyBox.selectAll(); copyBox.copy() }
        else start(app.pad)
    }
    function doAction(what) {
        if (what === "bin") openBin()
        else if (what === "calendar") openCalendar()
        else if (what.indexOf("power:") === 0) aanUit(what.slice(6))
    }
    // For a tile or row of the lists: opening an app can rebuild the list it is in (it becomes a recent app), and a
    // handler of a tile that is gone can no longer call 'menu.sluiten()' itself.
    function openAndClose(app) {
        const stays = app.soort === "groep"
        openApp(app)
        if (!stays)
            sluiten()
    }
    // Opened from search: next time it comes first for what you typed.
    function openFound(app) {
        if (["web", "winkelzoek", "som"].indexOf(app.soort) < 0)
            picked(zoekTekst, app.pad)
        openApp(app)
        // (the calendar opens in the place of Start; closing after that would close it again)
        if (app.pad !== "calendar")
            sluiten()
    }
    TextEdit { id: copyBox; visible: false }   // puts the answer of a sum on the clipboard

    // Wat er in het menu staat, voor deze app. Apart van toonAppMenu, zodat de test het kan nagaan.
    function appMenuVoor(app) {
        const regels = [{ soort: "open", tekst: app.soort === "som" ? tr("Kopiëren", "Copy") : tr("Openen", "Open"),
                          icoon: app.soort === "som" ? "edit-copy" : app.icoon || "" }]
        if (app.soort === "groep") {
            regels.push({ soort: "ungroup", tekst: tr("Map opheffen", "Ungroup"), icoon: "folder", lijn: true })
            return regels
        }
        // A file or folder that search found, and a pinned one: open it or (un)pin it; it has no actions, taskbar or uninstall.
        if (app.gevonden) {
            const pinned = gegevens.favorieten.some(f => f.id === app.id)
            regels.push({ soort: "folder", tekst: tr("Tonen in map", "Show in folder"), icoon: "folder-open" })
            regels.push({ soort: "start", tekst: pinned ? tr("Losmaken van Start", "Unpin from Start") : tr("Vastmaken aan Start", "Pin to Start"),
                          icoon: pinned ? "window-unpin" : "window-pin", lijn: true })
            if (app.recent)
                regels.push({ soort: "forget", tekst: tr("Uit deze lijst halen", "Remove from list"), icoon: "edit-clear-history" })
            return regels
        }
        if (isPadPin(app)) {
            regels.push({ soort: "folder", tekst: tr("Tonen in map", "Show in folder"), icoon: "folder-open" })
            regels.push(...placeLines(app))
            regels.push({ soort: "start", tekst: tr("Losmaken van Start", "Unpin from Start"), icoon: "window-unpin", lijn: true })
            return regels
        }
        // Een pagina van Instellingen (in de zoekresultaten) kun je alleen openen: hij staat niet in 'Alle apps'
        // en kan niet op Start of de taakbalk.
        if (["instelling", "actie", "winkel", "winkelzoek", "web", "som"].indexOf(app.soort) >= 0)
            return regels
        // Eerst veilig proberen: in quarantaine kan de app niet bij je bestanden (niet voor BugOS zelf).
        if (app.quarantaine)
            regels.push({ soort: "quarantaine", tekst: tr("Openen in quarantaine", "Open in quarantine"),
                          icoon: "security-medium" })
        // De eigen acties van de app (uit zijn .desktop-bestand, in je eigen taal): 'Nieuw venster',
        // 'Nieuw privévenster', ... Zonder eigen pictogram: dat van de app.
        const acties = app.acties || []
        for (let i = 0; i < acties.length; i++)
            regels.push({ soort: "actie", tekst: acties[i].naam, icoon: acties[i].icoon || app.icoon || "", id: acties[i].id,
                          lijn: i === 0 })
        regels.push(...placeLines(app))
        regels.push(app.vastgezet
            ? { soort: "start", tekst: tr("Losmaken van Start", "Unpin from Start"), icoon: "window-unpin", lijn: true }
            : { soort: "start", tekst: tr("Vastmaken aan Start", "Pin to Start"), icoon: "window-pin", lijn: true })
        // Alleen als er een takenlijst op de taakbalk staat (bugos-start-data: taakbalk_kan).
        if (gegevens.taakbalk_kan)
            regels.push(app.op_taakbalk
                ? { soort: "taakbalk", tekst: tr("Losmaken van taakbalk", "Unpin from taskbar"), icoon: "window-unpin" }
                : { soort: "taakbalk", tekst: tr("Vastmaken aan taakbalk", "Pin to taskbar"), icoon: "window-pin" })
        // Alleen apps uit de Winkel (Flatpak) en Windows-programma's kun je verwijderen; de onderdelen van BugOS zelf niet.
        if (app.verwijder)
            regels.push({ soort: "verwijder", tekst: tr("Verwijderen", "Uninstall"), icoon: "edit-delete", lijn: true })
        return regels
    }

    // For a pinned app: to the front, and out of the folder it is in (dragging does the same).
    function placeLines(app) {
        const place = gegevens.favorieten.findIndex(f => f.id === app.id)
        const lines = []
        if (place > 0)
            lines.push({ soort: "front", tekst: tr("Vooraan zetten", "Move to front"), icoon: "go-first", lijn: true })
        if (place >= 0 && folders.some(f => f.ids.indexOf(app.id) >= 0))
            lines.push({ soort: "leaveFolder", tekst: tr("Uit de map halen", "Remove from folder"), icoon: "folder", lijn: lines.length === 0 })
        return lines
    }

    // --------------------------------------------- the order of Pinned, and folders in it ---
    // Drag a tile between two others to move it, or onto another one to put them in a folder. bugos-start-data keeps both: the
    // order in the list of pinned apps itself, the folders next to it ({ name, ids }; one with a single app left is no folder).
    readonly property var folders: gegevens.folders || []
    readonly property var pinnedTiles: {
        const out = [], seen = {}
        for (const app of gegevens.favorieten) {
            const i = folders.findIndex(f => f.ids.indexOf(app.id) >= 0)
            const apps = i < 0 ? [] : gegevens.favorieten.filter(f => folders[i].ids.indexOf(f.id) >= 0)
            if (apps.length < 2)
                out.push(app)
            else if (!seen[i])
                seen[i] = out.push({ soort: "groep", id: "folder-" + i, folder: i, naam: folders[i].name || tr("Map", "Folder"), apps: apps, icoon: "folder" })
        }
        return out
    }
    property int dragged: -1                         // the tile you drag, in pinnedTiles
    property var dropAt: ({ index: -1, into: false })   // where it goes: before this tile, or into it
    // What is under the pointer at p (in the grid of Pinned): the middle of a tile means into it, the sides beside it.
    function dropPlace(p) {
        const rep = begin.headerItem.pinned
        for (let i = 0; i < rep.count; i++) {
            const t = rep.itemAt(i)
            if (!t || p.x < t.x - 2 || p.x > t.x + t.width + 2 || p.y < t.y || p.y > t.y + t.height)
                continue
            if (i === dragged)
                return { index: -1, into: false }
            const part = (p.x - t.x) / t.width
            if (part > 0.28 && part < 0.72 && pinnedTiles[dragged] && pinnedTiles[dragged].soort !== "groep")
                return { index: i, into: true }
            return { index: part >= 0.5 ? i + 1 : i, into: false }
        }
        const last = rep.itemAt(rep.count - 1)
        return { index: last && p.y >= last.y && p.x > last.x ? rep.count : -1, into: false }
    }
    function idsOf(tile) { return tile.soort === "groep" ? tile.apps.map(a => a.id) : [tile.id] }
    function movePinned(from, to) {   // to: the tile it comes in front of; the length of the list = the end
        const tiles = pinnedTiles.slice()
        const moved = tiles.splice(from, 1)[0]
        if (!moved)
            return
        tiles.splice(to > from ? to - 1 : to, 0, moved)
        const ids = tiles.reduce((all, t) => all.concat(idsOf(t)), [])
        if (ids.join("\n") !== pinnedTiles.reduce((all, t) => all.concat(idsOf(t)), []).join("\n")) {
            bewaarPlek()
            pinOrder(ids)
        }
    }
    function putTogether(from, into) {
        const a = pinnedTiles[from], b = pinnedTiles[into]
        if (!a || !b || a === b || a.soort === "groep")
            return
        const list = folders.map(f => ({ name: f.name, ids: f.ids.slice() }))
        if (b.soort === "groep")
            list[b.folder].ids.push(a.id)
        else
            list.push({ name: "", ids: [b.id, a.id] })
        bewaarPlek()
        saveFolders(list)
    }
    function leaveFolder(id) {
        bewaarPlek()
        saveFolders(folders.map(f => ({ name: f.name, ids: f.ids.filter(i => i !== id) })).filter(f => f.ids.length > 1))
    }

    // Het menu openen bij een app. bron: het item waar je klikte (tegel of regel), x/y: de plek daarin.
    // viaToetsenbord: dan staat de markering meteen op 'Openen' (met de pijltjes verder), met de muis nog niet.
    function toonAppMenu(app, bron, x, y, viaToetsenbord) {
        if (!app)
            return
        appMenuApp = app
        appMenuRegels = appMenuVoor(app)
        // A line or tile of the list below Pinned you right-clicked: afterwards the search field (that line is not a
        // keyboard stop of its own). With the keyboard, bron is the marked row: the focus goes back to the list.
        appMenu.terugFocus = bron && bron.inBegin !== true ? bron : null
        appMenu.viaToetsenbord = !!viaToetsenbord
        // Waar: bij de muis (of bij de tegel), maar altijd helemaal binnen het startmenu. De pop-up van Plasma is
        // een eigen venster: wat erbuiten valt, zou je niet zien. Past hij er onder de muis niet meer, dan erboven.
        const p = bron ? bron.mapToItem(menu, x, y) : Qt.point(menu.width / 2, menu.height / 2)
        const breed = appMenu.width
        const hoog = appMenu.hoogteVoor(appMenuRegels)
        appMenu.x = Math.max(8, Math.min(p.x, menu.width - breed - 8))
        appMenu.y = p.y + hoog <= menu.height - 8 ? p.y : Math.max(8, p.y - hoog)
        appMenu.open()
    }

    // Een regel uit het menu kiezen (klik, Enter of spatie).
    function kiesAppMenu(index) {
        const r = appMenuRegels[index]
        const app = appMenuApp
        if (!r || !app)
            return
        appMenu.close()
        if (r.soort === "open") {
            openApp(app); sluiten()
        } else if (r.soort === "quarantaine") {
            quarantaine(app.pad); sluiten()
        } else if (r.soort === "actie") {
            appActie(app.pad, r.id); sluiten()
        } else if (r.soort === "start") {
            // Het startmenu blijft open (zoals Windows): je ziet de tegel er meteen bij komen of verdwijnen.
            bewaarPlek(); vastzetten(app.id, app.gevonden ? !gegevens.favorieten.some(f => f.id === app.id) : !app.vastgezet)
        } else if (r.soort === "front") {
            bewaarPlek(); pinOrder([app.id].concat(gegevens.favorieten.map(f => f.id).filter(i => i !== app.id)))
        } else if (r.soort === "leaveFolder") {
            leaveFolder(app.id)
        } else if (r.soort === "ungroup") {
            bewaarPlek(); saveFolders(folders.filter((f, i) => i !== app.folder))
        } else if (r.soort === "forget") {
            bewaarPlek(); forgetFile(app.pad)
        } else if (r.soort === "folder") {
            showInFolder(app.pad); sluiten()
        } else if (r.soort === "taakbalk") {
            bewaarPlek(); taakbalk(app.id, !app.op_taakbalk)
        } else if (r.soort === "verwijder") {
            verwijderApp(app.verwijder); sluiten()
        }
    }

    // The power menu (step 6): opens above the power button, right-aligned with it.
    // viaToetsenbord: the first line is marked at once (as with appMenu), so Enter picks it.
    function toonAanUitMenu(viaToetsenbord) {
        const p = aanUitKnop.mapToItem(menu, aanUitKnop.width, 0)
        aanUitMenu.viaToetsenbord = !!viaToetsenbord
        aanUitMenu.x = Math.max(8, p.x - aanUitMenu.width)
        aanUitMenu.y = Math.max(8, p.y - aanUitMenu.height - 6)
        aanUitMenu.open()
    }

    function bewaarPlek() {
        plekTerug = { begin: begin.contentY, index: begin.currentIndex, kolom: gridColumn, zoek: zoekLijst.contentY }
    }
    function herstelPlek() {
        const p = plekTerug
        plekTerug = null
        if (!p)
            return
        begin.currentIndex = Math.min(p.index, begin.count - 1)
        gridColumn = p.kolom
        begin.verschuif(() => {
            begin.contentY = Math.max(begin.originY, Math.min(p.begin, begin.originY + Math.max(0, begin.contentHeight - begin.height)))
        })
        zoekLijst.contentY = p.zoek
    }
    // Nieuwe gegevens na 'Vastmaken' of 'Losmaken': de lijsten weer op dezelfde plek (na het opbouwen).
    onGegevensChanged: if (plekTerug) Qt.callLater(herstelPlek)

    function terugNaarBegin() {
        appMenu.close()
        folderPopup.close()
        aanUitMenu.close()
        zoekveld.text = ""
        allAppsOpened = false
        // Elke keer bovenaan beginnen: anders bleef de beginpagina gescrold staan en was de bovenste rij
        // vastgezette apps half weg ('LibreOffice Writer' afgeknipt) (A-05, VM-test).
        begin.currentIndex = -1
        gridColumn = 0
        begin.verschuif(() => begin.positionViewAtBeginning())
        begin.bovenaan = true
        zoekveld.forceActiveFocus()
    }

    property int maxWidth: 660   // the shell sets it: what fits on the screen
    implicitWidth: Math.min(660, maxWidth)
    // Hoogte van de pop-up (A-05/A-06, VM-test). Vroeger zo hoog als de beginpagina nodig had, met 420 als minimum.
    // In de VM werd de pop-up dan maar ~450 px: 'Recent geopend' viel onder de rand en 'Alle apps' liet ~3 regels zien.
    // Nu, zoals het startmenu van Windows 11, een vaste ruime hoogte die bij beginpagina, 'Alle apps' en zoeken
    // gelijk blijft (geen menu dat verspringt als je van pagina wisselt): vasteHoogte. Is de inhoud hoger (grote
    // letters), dan groeit hij mee, maar nooit hoger dan maxHoogte: main.qml zet die naar het scherm, zodat het
    // menu op 1280x800 boven de taakbalk past. Past het dan nog niet, dan scrolt de beginpagina (met een zichtbare
    // schuifbalk).
    // With All apps or Recently used (up to 15 apps) below Pinned there is soon more to scroll, so the menu takes all
    // the height it may have; the page scrolls and opens at the top, so Pinned is always in view first. The setting
    // decides, not "All apps ›" or how many apps Recently used has (the menu does not grow while it is open).
    property int maxHoogte: 680
    readonly property int vasteHoogte: 640
    implicitHeight: Math.min(maxHoogte, belowPinned !== "none" ? maxHoogte : Math.max(vasteHoogte, gewensteHoogte))
    // Wat de beginpagina helemaal nodig heeft (vastgezet + recent), om te kunnen groeien bij grote letters.
    readonly property int gewensteHoogte: 20 * 2 + zoekveld.implicitHeight
        + begin.contentHeight + 1 + onderRij.implicitHeight + 14 * 3
    color: palette.window
    SystemPalette { id: palette; colorGroup: SystemPalette.Active }

    Keys.onEscapePressed: sluiten()
    // Typen zoekt altijd, waar de focus ook staat (zoals het startmenu van Windows) (U205).
    Keys.onPressed: event => menu.naarZoekveld(event)

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 14

        // ----------------------------------------------------- zoekbalk ---
        TextField {
            id: zoekveld
            objectName: "zoekveld"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(40 * menu.schaal)
            font.pixelSize: Math.round(13 * menu.schaal)
            leftPadding: 40
            color: menu.tekst
            placeholderText: menu.tr("Zoek apps, bestanden en instellingen…", "Search apps, files and settings…")
            placeholderTextColor: menu.tekst2
            focus: true
            Accessible.name: placeholderText
            onAccepted: menu.openEerste()
            // Terug in het zoekveld: de markering weer op de eerste, die Enter opent (U349)
            onActiveFocusChanged: if (activeFocus && zoekLijst.count > 0) zoekLijst.currentIndex = 0
            Keys.onDownPressed: event => {
                if (zoekLijst.visible && zoekLijst.count > 0) { zoekLijst.currentIndex = 0; zoekLijst.forceActiveFocus() }
                else if (!zoekLijst.visible && menu.focusFirst()) {}   // the first pinned app, or All apps
                else event.accepted = false
            }
            // Menu-toets of Shift+F10 in het zoekveld: het menu van de bovenste treffer (die Enter ook opent).
            Keys.onPressed: event => {
                if (menu.isMenuToets(event) && zoekLijst.visible && zoekLijst.count > 0) {
                    zoekLijst.currentIndex = 0
                    const r = zoekLijst.itemAtIndex(0)
                    menu.toonAppMenu(zoekLijst.model[0].app, r, 24, r ? r.height / 2 : 0, true)
                    event.accepted = true
                }
            }
            background: Rectangle {
                radius: menu.o.rKnop + 2
                color: menu.o.vlak
                // Quiet when the menu opens (the cursor is already in it); red once you type.
                border.width: 1
                border.color: zoekveld.activeFocus && zoekveld.text !== "" ? menu.rood : menu.o.randSterk
            }
            Loader {
                x: 14
                anchors.verticalCenter: parent.verticalCenter
                width: 16
                height: 16
                sourceComponent: menu.icoonTekenaar
                onLoaded: { item.naam = "edit-find"; menu.lijnIcoon(item) }
                opacity: 0.55
            }
        }

        // ------------------------------------------------- zoekresultaat ---
        ListView {
            id: zoekLijst
            objectName: "zoekLijst"
            visible: menu.zoekTekst !== ""
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 2
            model: menu.zoekTekst !== "" ? menu.searchRows() : []
            keyNavigationEnabled: true
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Up && currentIndex <= 0) { zoekveld.forceActiveFocus(); event.accepted = true }
                else if (menu.isMenuToets(event) && currentItem) {
                    // Menu-toets of Shift+F10 op de gemarkeerde treffer: zijn eigen menu.
                    menu.toonAppMenu(model[currentIndex].app, currentItem, 24, currentItem.height / 2, true)
                    event.accepted = true
                }
                else menu.naarZoekveld(event)
            }
            delegate: AppRegel {
                width: zoekLijst.width - (zoekLijst.contentHeight > zoekLijst.height ? 12 : 0)
                app: modelData.app
                gemarkeerd: ListView.isCurrentItem
            }
            section.property: "heading"
            section.delegate: Label {
                required property string section
                width: zoekLijst.width - 12
                text: section
                textFormat: Text.PlainText
                color: menu.tekst2
                font.pixelSize: Math.round(12 * menu.schaal)
                font.weight: Font.DemiBold
                topPadding: 8
                bottomPadding: 4
                leftPadding: 12
                Accessible.role: Accessible.Heading
                Rectangle {   // new in search: Beta until the owner says that it works
                    objectName: "filesBeta"
                    visible: [menu.tr("Bestanden en mappen", "Files and folders"), menu.tr("Antwoord", "Answer"),
                              menu.tr("In de Winkel", "In the Store"), menu.tr("Verder zoeken", "Search further")].indexOf(parent.section) >= 0
                    x: parent.contentWidth + parent.leftPadding + 8
                    y: parent.topPadding + (parent.contentHeight - height) / 2
                    width: betaText.implicitWidth + 12
                    height: betaText.implicitHeight + 2
                    radius: height / 2
                    color: menu.vlak
                    Label {
                        id: betaText
                        anchors.centerIn: parent
                        text: menu.tr("Bèta", "Beta")
                        color: menu.tekst2
                        font.pixelSize: Math.round(12 * menu.schaal)
                        font.weight: Font.DemiBold
                    }
                }
            }
            // Meer treffers dan er passen ('LibreOffice': Writer stond onderaan buiten beeld): laat het zien (A-06).
            ScrollBar.vertical: ListBar { policy: zoekLijst.contentHeight > zoekLijst.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            Label {
                anchors.centerIn: parent
                visible: zoekLijst.count === 0 && menu.filesKnown
                text: menu.tr("Niks gevonden. Probeer een ander woord.", "Nothing found. Try another word.")
                color: menu.tekst2
                font.pixelSize: Math.round(15 * menu.schaal)
            }
        }

        // ------------------------------------------------------ the start page ---
        // One scrolling page, like the Windows 11 start menu: Pinned and Recommended as its header, then below them
        // All apps (A to Z: a list under letter headers, or a grid), the apps you used last, or nothing. A ListView:
        // only the rows in view (and a little around them) exist, so a long All apps scrolls smoothly and opening
        // Start stays fast. The arrows move from the tiles into the list and back (moveInHeader, leaveListUp).
        ListView {
            id: begin
            objectName: "begin"
            visible: menu.zoekTekst === ""
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 2
            pixelAligned: true   // sharp text and icons while scrolling
            boundsBehavior: Flickable.StopAtBounds
            cacheBuffer: Math.max(320, height)   // the next screen of apps is ready before you scroll to it
            keyNavigationEnabled: true
            // The view only follows the marked row while the list has the keyboard: a new model (the data comes in
            // again each time Start opens) marks the first row, and the view then jumped past Pinned to it.
            highlightFollowsCurrentItem: false
            currentIndex: -1
            model: menu.belowRows
            Accessible.role: Accessible.List
            Accessible.name: menu.shownBelow === "recent" ? menu.tr("Onlangs gebruikt", "Recently used")
                : menu.tr("Alle apps", "All apps")
            onCurrentIndexChanged: {
                if (currentIndex < 0)
                    return
                menu.gridColumn = Math.max(0, Math.min(menu.gridColumn, menu.rowLength(currentIndex) - 1))
                if (activeFocus)
                    verschuif(() => positionViewAtIndex(currentIndex, ListView.Contain))
            }
            Keys.onPressed: event => {
                menu.listRing = true
                if (menu.isMenuToets(event) && currentItem) {
                    // Menu-toets of Shift+F10 op de gemarkeerde app: zijn eigen menu.
                    const breed = (currentItem.width - 4 * (menu.columns - 1)) / menu.columns
                    menu.toonAppMenu(menu.currentBelowApp(), currentItem,
                                     menu.gridRows ? (menu.gridColumn + 0.5) * (breed + 4) : 24, currentItem.height / 2, true)
                    event.accepted = true
                } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && menu.currentBelowApp()) {
                    menu.openAndClose(menu.currentBelowApp())
                    event.accepted = true
                } else if (event.key === Qt.Key_Up && currentIndex <= 0) {
                    menu.leaveListUp()
                    event.accepted = true
                } else if (menu.gridRows && event.key === Qt.Key_Left) {
                    // In the grid Left and Right go along the row, and on to the row before or after it.
                    if (menu.gridColumn > 0) menu.gridColumn--
                    else if (currentIndex > 0) { currentIndex--; menu.gridColumn = menu.rowLength(currentIndex) - 1 }
                    event.accepted = true
                } else if (menu.gridRows && event.key === Qt.Key_Right) {
                    if (menu.gridColumn < menu.rowLength(currentIndex) - 1) menu.gridColumn++
                    else if (currentIndex < count - 1) { currentIndex++; menu.gridColumn = 0 }
                    event.accepted = true
                } else {
                    // Up and Down: the list itself. Anything else (typing) goes on to the search field (menu, Keys).
                    event.accepted = false
                }
            }
            // Altijd zichtbaar als er meer is dan past: 'AsNeeded' toont hem pas tijdens het scrollen, en dan zag
            // je niet dat er onder 'Vastgezet' nog meer stond (A-05, VM-test).
            ScrollBar.vertical: ListBar { policy: begin.contentHeight > begin.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            // At the top, stay at the top. New data (each time Start opens, or after pinning an app) gives the list a
            // new model, and Pinned may grow a row: the ListView then put its first letter at the top and pushed
            // Pinned out of view. 'bovenaan' only changes when you scroll (drag, flick, wheel, the scroll bar) or
            // when the menu itself scrolls (verschuif); any other jump while it is true goes back to the top.
            property bool bovenaan: true
            property bool eigenSchuif: false
            readonly property bool doorJou: moving || (ScrollBar.vertical && ScrollBar.vertical.pressed)
            function verschuif(fn) {
                eigenSchuif = true
                fn()
                eigenSchuif = false
                bovenaan = contentY <= originY + 1
            }
            function blijfBoven() {
                if (bovenaan && !doorJou && contentY !== originY)
                    verschuif(() => { contentY = originY })
            }
            onContentYChanged: {
                if (doorJou || eigenSchuif)
                    bovenaan = contentY <= originY + 1
                else if (bovenaan && contentY !== originY)
                    Qt.callLater(blijfBoven)
            }
            onOriginYChanged: if (bovenaan && !doorJou) Qt.callLater(blijfBoven)

            header: ColumnLayout {
                id: beginKolom
                width: begin.width - menu.scrollRuimte
                spacing: 10
                // For the keyboard (headerSections) and "All apps ›" (showAllApps).
                property alias pinned: pinnedRepeater
                property alias files: filesRepeater
                property alias belowHeading: belowKop
                RowLayout {
                    Layout.fillWidth: true
                    Kopje { text: menu.tr("Vastgezet", "Pinned"); Layout.fillWidth: true }
                    PilKnop {
                        id: alleAppsKnop
                        objectName: "alleAppsKnop"
                        tekst: menu.tr("Alle apps", "All apps")
                        pijl: "›"
                        // Daarna de focus op de lijst (niet op deze knop, die dan uit beeld is) (U204).
                        onGeklikt: menu.showAllApps(alleAppsKnop.visualFocus)
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: menu.columns
                    rowSpacing: 2
                    columnSpacing: 4
                    Repeater {
                        id: pinnedRepeater
                        model: menu.pinnedTiles
                        delegate: AppTegel {
                            objectName: "tegel" + index   // voor tools/qml-test.py (rechtermuisknop)
                            app: modelData
                            headerSection: "pinned"
                            headerIndex: index
                            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
                            Layout.minimumHeight: implicitHeight
                        }
                    }
                }
                // Recently opened files, as "Recommended" (step 6): two columns, each with a file-type icon.
                Kopje {
                    text: menu.tr("Aanbevolen", "Recommended")
                    Layout.topMargin: 8
                    visible: menu.recommended.length > 0
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    rowSpacing: 2
                    columnSpacing: 6
                    Repeater {
                        id: filesRepeater
                        model: menu.recommended
                        delegate: BestandRegel {
                            bestand: modelData
                            headerIndex: index
                            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
                            Layout.minimumHeight: implicitHeight
                        }
                    }
                }
                // The heading of what follows: All apps or Recently used.
                Kopje {
                    id: belowKop
                    objectName: "belowKop"
                    text: menu.shownBelow === "recent" ? menu.tr("Onlangs gebruikt", "Recently used") : menu.tr("Alle apps", "All apps")
                    // (no heading above nothing: every app you used is pinned)
                    visible: menu.shownBelow === "all" || menu.shownBelow === "recent" && (menu.belowRows.length > 0 || menu.nothingRecent)
                    Layout.topMargin: 8
                }
                Label {
                    objectName: "recentLeeg"
                    visible: menu.shownBelow === "recent" && menu.belowRows.length === 0 && menu.nothingRecent
                    // A fresh install: nothing used yet. Or remembering is off in Settings > Privacy.
                    text: menu.rememberRecent ? menu.tr("De apps die je opent, verschijnen hier.", "Apps you open will appear here.")
                        : menu.tr("BugOS onthoudt niet wat je opent (Instellingen > Privacy).",
                                  "BugOS does not remember what you open (Settings > Privacy).")
                    color: menu.tekst2
                    font.pixelSize: Math.round(13 * menu.schaal)
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                    leftPadding: 8
                }
                Item { Layout.preferredHeight: 0 }
            }

            // A letter above the apps that start with it (All apps as a list).
            section.property: menu.shownBelow === "all" && !menu.gridRows ? "letter" : ""
            section.delegate: Label {
                required property string section
                width: begin.width - menu.scrollRuimte
                text: section
                textFormat: Text.PlainText
                color: menu.tekst2
                font.pixelSize: Math.round(12 * menu.schaal)
                font.weight: Font.DemiBold
                topPadding: 10
                bottomPadding: 2
                leftPadding: 12   // above the app icons
                Accessible.role: Accessible.Heading
            }

            delegate: Item {
                id: rij
                required property var modelData
                required property int index
                // The marked row (the arrows, Enter): only while the list has the keyboard.
                readonly property bool huidig: ListView.isCurrentItem && begin.activeFocus
                width: begin.width - menu.scrollRuimte
                height: menu.gridRows ? Math.round(84 * menu.schaal) : Math.round(48 * menu.schaal)
                Loader {
                    anchors.fill: parent
                    sourceComponent: menu.gridRows ? rijTegels : rijRegel
                }
                Component {
                    id: rijRegel
                    AppRegel {
                        app: rij.modelData.apps[0]
                        inBegin: true
                        focusPolicy: Qt.NoFocus   // the list is the keyboard stop, the arrows move the mark
                        gemarkeerd: rij.huidig
                        ring: rij.huidig && menu.listRing
                    }
                }
                Component {
                    id: rijTegels
                    Row {
                        spacing: 4
                        Repeater {
                            model: rij.modelData.apps
                            delegate: AppTegel {
                                required property var modelData
                                required property int index
                                width: (rij.width - 4 * (menu.columns - 1)) / menu.columns
                                height: rij.height
                                app: modelData
                                inBegin: true
                                focusPolicy: Qt.NoFocus
                                gemarkeerd: rij.huidig && index === menu.gridColumn
                                ring: gemarkeerd && menu.listRing
                            }
                        }
                    }
                }
            }
        }

        // --------------------------------------------------- onderbalk ---
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: menu.lijnkleur
        }
        RowLayout {
            id: onderRij
            Layout.fillWidth: true
            spacing: 8
            // Jij (foto/letter en naam) als één knop: opent Instellingen > Account (de pagina 'inloggen': naam,
            // foto en wachtwoord), zoals de accountknop van Windows 11. Vroeger deed een klik hierop niets (A-17).
            AbstractButton {
                id: ikKnop
                objectName: "ikKnop"
                implicitHeight: 40
                // Only as wide as avatar and name: the space next to it is not a button.
                Layout.fillWidth: false
                Layout.maximumWidth: onderRij.width - 2 * 40 - 3 * onderRij.spacing
                implicitWidth: ikRij.implicitWidth + 16
                hoverEnabled: true
                Accessible.name: menu.tr("Account-instellingen", "Account settings")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                onClicked: { menu.start("instelling:inloggen"); menu.sluiten() }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                background: Rectangle {
                    radius: menu.o.rKnop
                    color: ikKnop.hovered || ikKnop.activeFocus ? menu.zweef : "transparent"
                    border.width: ikKnop.activeFocus ? 2 : 0   // ook met het toetsenbord goed te zien (U135)
                    border.color: menu.rood
                }
                contentItem: RowLayout {
                    id: ikRij
                    spacing: 10
                    Rectangle {
                        id: avatar
                        Layout.leftMargin: 4
                        width: 28; height: 28; radius: 14
                        // Solid accent with your initial (step 6); behind a photo it would give that a pink edge.
                        color: fotoBeeld.ready ? menu.vlak : menu.rood
                        readonly property string foto: (menu.gegevens.gebruiker && menu.gegevens.gebruiker.foto) ? menu.gegevens.gebruiker.foto : ""
                        Label {
                            anchors.centerIn: parent
                            visible: !fotoBeeld.ready
                            text: ((menu.gegevens.gebruiker && menu.gegevens.gebruiker.naam) || "?").charAt(0).toUpperCase()
                            textFormat: Text.PlainText
                            color: menu.o.accentTekst
                            font.family: menu.display
                            font.weight: Font.DemiBold
                            font.pixelSize: Math.round(12 * menu.schaal)
                        }
                        // Your own photo, when there is one, in the shape of the circle. It is painted: an item with clip cuts to a
                        // rectangle (B624), and a mask effect draws nothing on a computer without a graphics card.
                        Canvas {
                            id: fotoBeeld
                            anchors.fill: parent
                            // With the time behind it a new photo with the same name is really loaded again (U112).
                            readonly property string photo: avatar.foto === "" ? "" : menu.photos + avatar.foto.split("/").map(encodeURIComponent).join("/")
                                                            + "?" + (menu.gegevens.gebruiker.foto_tijd || 0)
                            property bool ready: false   // false for a file that is no picture too: then the letter stays
                            function look() {
                                ready = photo !== "" && isImageLoaded(photo)
                                requestPaint()
                            }
                            onPhotoChanged: {
                                if (photo !== "")
                                    loadImage(photo, Qt.size(64, 64))
                                look()
                            }
                            onImageLoaded: look()
                            onPaint: {
                                const c = getContext("2d")
                                c.reset()
                                if (!ready)
                                    return
                                const all = c.createImageData(photo)
                                const side = Math.min(all.width, all.height)   // the middle of a photo that is not square
                                c.drawImage(photo, (all.width - side) / 2, (all.height - side) / 2, side, side, 0, 0, width, height)
                                // Away with what is outside the circle. Its edge is under the middle of the line around it.
                                c.globalCompositeOperation = "destination-out"
                                c.fillRule = Qt.OddEvenFill
                                c.rect(0, 0, width, height)
                                c.ellipse(0.5, 0.5, width - 1, height - 1)
                                c.fill()
                            }
                        }
                        Rectangle { anchors.fill: parent; radius: 14; color: "transparent"; border.width: 1; border.color: menu.lijnkleur; visible: fotoBeeld.ready }
                    }
                    Label {
                        objectName: "accountName"
                        text: (menu.gegevens.gebruiker && menu.gegevens.gebruiker.naam) || ""
                        textFormat: Text.PlainText
                        color: menu.tekst
                        font.pixelSize: Math.round(13 * menu.schaal)
                        font.weight: Font.Medium
                        Layout.fillWidth: true
                        Layout.rightMargin: 4
                        elide: Text.ElideRight
                    }
                }
            }
            Item { Layout.fillWidth: true }
            OnderKnop { icoon: "system-lock-screen"; tekst: menu.tr("Vergrendelen", "Lock"); onGeklikt: { menu.aanUit("slot"); menu.sluiten() } }
            // One power button (step 6): a small menu with Sign out, Restart and Shut down (aanUitMenu, below).
            OnderKnop {
                id: aanUitKnop
                objectName: "aanUitKnop"
                icoon: "system-shutdown"
                tekst: menu.tr("Aan/uit", "Power")
                vlakErachter: true
                onGeklikt: menu.toonAanUitMenu(doorToets)
            }
        }
    }

    // ---------------------------------------------------- bouwsteentjes ---

    // The scroll bar of a list, as in the BugOS apps: there when more fits than you see, else gone at once. Not the one of KDE's
    // style: that fades out with an Animator, which only goes on while its window draws. In a Start that is closed (or was never
    // open) it never ended, and as long as anything moves, every window of the shell is drawn again, at full speed (B396).
    component ListBar: T.ScrollBar {
        id: bar
        visible: policy === T.ScrollBar.AlwaysOn
        hoverEnabled: true
        horizontalPadding: 2
        verticalPadding: 4
        implicitWidth: implicitContentWidth + leftPadding + rightPadding
        minimumSize: height > 0 ? Math.min(1, 40 / height) : 0
        contentItem: Rectangle {
            implicitWidth: 6
            radius: 3
            color: bar.hovered || bar.pressed ? menu.o.tekst3 : menu.o.randSterk
        }
    }

    component Kopje: Label {
        textFormat: Text.PlainText
        color: menu.tekst
        font.pixelSize: Math.round(14 * menu.schaal)
        font.weight: Font.DemiBold
    }

    component PilKnop: AbstractButton {
        id: pil
        property string tekst
        property string pijl: "›"
        property bool pijlVoor: false
        signal geklikt()
        implicitHeight: 32
        implicitWidth: rij.implicitWidth
        hoverEnabled: true
        onClicked: geklikt()
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        Accessible.name: tekst
        background: Rectangle {
            radius: height / 2
            color: pil.hovered || pil.activeFocus ? menu.zweef : menu.vlak
            border.width: pil.activeFocus ? 2 : 0   // ook met het toetsenbord goed te zien (U135)
            border.color: menu.rood
        }
        contentItem: Row {
            id: rij
            spacing: 5
            leftPadding: 12
            rightPadding: 12
            Label { visible: pil.pijlVoor; text: pil.pijl; textFormat: Text.PlainText; color: menu.tekst2; font.pixelSize: Math.round(14 * menu.schaal); anchors.verticalCenter: parent.verticalCenter }
            Label { text: pil.tekst; textFormat: Text.PlainText; color: menu.tekst; font.pixelSize: Math.round(12 * menu.schaal); font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter }
            Label { visible: !pil.pijlVoor; text: pil.pijl; textFormat: Text.PlainText; color: menu.tekst2; font.pixelSize: Math.round(14 * menu.schaal); anchors.verticalCenter: parent.verticalCenter }
        }
    }

    component AppTegel: AbstractButton {
        id: tegel
        property var app
        // Marked by the arrows in the grid of All apps (the grid has the keyboard, not the tile); ring: with the
        // red focus ring (only when you got there with the keyboard).
        property bool gemarkeerd: false
        property bool ring: false
        property bool inBegin: false        // a tile in the grid of All apps (not a keyboard stop of its own)
        property string headerSection: ""   // "pinned" for a tile of Pinned: the arrows move between the tiles
        property int headerIndex: -1
        implicitHeight: Math.round(84 * menu.schaal)
        hoverEnabled: true
        Accessible.name: app.naam
        onClicked: menu.openAndClose(app)
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        // Het menu van deze app: Menu-toets / Shift+F10 (met het toetsenbord op de tegel), of lang ingedrukt houden
        // (een aanraakscherm heeft geen rechtermuisknop). Met een verbonden pressAndHold start de app daarna niet
        // ook nog (Qt stuurt dan geen 'clicked' meer bij het loslaten).
        Keys.onPressed: event => {
            if (menu.isMenuToets(event)) { menu.toonAppMenu(app, tegel, tegel.width / 2, tegel.height / 2, true); event.accepted = true }
            else if (tegel.headerSection !== "" && menu.moveInHeader(tegel.headerSection, tegel.headerIndex, event.key)) event.accepted = true
        }
        // A tile of Pinned with the keyboard focus: no row of the list below is marked as well, and the tile is in view.
        onActiveFocusChanged: if (activeFocus && headerSection !== "") {
            begin.currentIndex = -1
            menu.ensureVisible(tegel, headerIndex < menu.columns)
        }
        onPressAndHold: if (menu.dragged < 0) menu.toonAppMenu(app, tegel, tegel.width / 2, tegel.height / 2, false)
        // Drag a pinned tile with the mouse: between two tiles, or onto one (a folder). Not with a finger: that scrolls the page.
        DragHandler {
            id: tileDrag
            enabled: tegel.headerSection === "pinned"
            target: null
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad | PointerDevice.Stylus
            grabPermissions: PointerHandler.CanTakeOverFromAnything
            onActiveChanged: {
                if (active) {
                    menu.dragged = tegel.headerIndex
                    return
                }
                const from = menu.dragged, to = menu.dropAt
                menu.dragged = -1
                menu.dropAt = { index: -1, into: false }
                if (from >= 0 && to.index >= 0)
                    to.into ? menu.putTogether(from, to.index) : menu.movePinned(from, to.index)
            }
            onCentroidChanged: if (active) menu.dropAt = menu.dropPlace(tegel.mapToItem(tegel.parent, centroid.position.x, centroid.position.y))
        }
        opacity: menu.dragged >= 0 && menu.dragged === headerIndex && headerSection === "pinned" ? 0.45 : 1
        z: tileDrag.active ? 2 : 0
        transform: Translate { x: tileDrag.active ? tileDrag.activeTranslation.x : 0; y: tileDrag.active ? tileDrag.activeTranslation.y : 0 }
        // Where it lands: a line in front of this tile (behind it, for the last place), or a ring around it.
        Rectangle {
            readonly property int at: tegel.headerSection === "pinned" && menu.dragged >= 0 ? menu.dropAt.index : -1
            readonly property bool last: at === menu.pinnedTiles.length && tegel.headerIndex === at - 1
            visible: at >= 0 && !menu.dropAt.into && (at === tegel.headerIndex || last)
            x: last ? tegel.width : -4
            y: 8
            width: 3
            height: tegel.height - 16
            radius: 2
            color: menu.rood
        }
        // De rechtermuisknop. Een MouseArea die de klik echt aanneemt: dan gaat hij niet door naar Plasma, die er
        // anders het menu van de Start-knop zelf (Taakbeheer, Instellingen, ...) van maakte. Alleen de rechterknop:
        // links blijft van de tegel zelf (openen).
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.RightButton
            onClicked: mouse => menu.toonAppMenu(tegel.app, tegel, mouse.x, mouse.y, false)
        }
        background: Rectangle {
            radius: menu.o.rKaart
            readonly property bool dropInto: menu.dragged >= 0 && menu.dropAt.into && tegel.headerSection === "pinned" && menu.dropAt.index === tegel.headerIndex
            color: dropInto || tegel.hovered || tegel.activeFocus || tegel.gemarkeerd || (appMenu.visible && menu.appMenuApp === tegel.app) ? menu.zweef : "transparent"
            border.width: dropInto || tegel.ring || tegel.activeFocus || (menu.contrast !== "" && tegel.gemarkeerd) ? 2 : 0   // (U135, B691)
            border.color: menu.rood
        }
        contentItem: ColumnLayout {
            spacing: 7
            Loader {
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 7
                Layout.preferredWidth: Math.round(40 * menu.schaal)
                Layout.preferredHeight: Math.round(40 * menu.schaal)
                sourceComponent: tegel.app.soort === "groep" ? folderIcon : menu.icoonTekenaar
                onLoaded: if (tegel.app.soort !== "groep") { item.naam = Qt.binding(() => tegel.app.icoon); if (tegel.app.soort !== "bestand") menu.lijnIcoon(item) }
                // A folder shows the first four apps in it.
                Component {
                    id: folderIcon
                    Rectangle {
                        radius: menu.o.rKnop
                        color: menu.vlak
                        border.width: 1
                        border.color: menu.lijnkleur
                        Grid {
                            anchors.centerIn: parent
                            columns: 2
                            spacing: 3
                            Repeater {
                                model: (tegel.app.apps || []).slice(0, 4)
                                delegate: Loader {
                                    required property var modelData
                                    width: Math.round(14 * menu.schaal); height: width
                                    sourceComponent: menu.icoonTekenaar
                                    onLoaded: { item.naam = modelData.icoon; if (modelData.soort !== "bestand") menu.lijnIcoon(item) }
                                }
                            }
                        }
                    }
                }
                scale: tegel.pressed ? 0.92 : 1.0
                Behavior on scale { NumberAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
            }
            Label {
                text: tegel.app.naam
                textFormat: Text.PlainText
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                elide: Text.ElideRight
                color: menu.tekst
                font.pixelSize: Math.round(12 * menu.schaal)
            }
        }
    }

    component AppRegel: AbstractButton {
        id: regel
        property var app
        property bool gemarkeerd: false
        property bool ring: false       // the red focus ring on a marked row of the list below Pinned (keyboard)
        property bool inBegin: false    // a row of the list below Pinned (not a keyboard stop of its own)
        // 48 (was 54): iets compacter, zodat 'Alle apps' en de zoekresultaten meer regels tegelijk tonen (A-06).
        // Past nog steeds: een pictogram van 32 en twee regels tekst (14 + 12 px).
        implicitHeight: Math.round(48 * menu.schaal)
        hoverEnabled: true
        Accessible.name: app.naam
        Accessible.description: app.uitleg || ""
        onClicked: {
            if (!regel.inBegin) {
                menu.openFound(app)
            } else {
                menu.openAndClose(app)
            }
        }
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        // Het menu van deze app, net als bij AppTegel: Menu-toets / Shift+F10, lang indrukken, rechtermuisknop.
        Keys.onPressed: event => {
            if (menu.isMenuToets(event)) { menu.toonAppMenu(app, regel, 24, regel.height / 2, true); event.accepted = true }
        }
        onPressAndHold: menu.toonAppMenu(app, regel, 24, regel.height / 2, false)
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.RightButton
            onClicked: mouse => menu.toonAppMenu(regel.app, regel, mouse.x, mouse.y, false)
        }
        // Met Tab naar een regel: dan wordt die ook de gekozen regel, zodat wat oplicht ook is wat Enter opent (U149).
        onActiveFocusChanged: if (activeFocus && ListView.view) {
            const i = ListView.view.indexAt(x + 1, y + 1)
            if (i >= 0) ListView.view.currentIndex = i
        }
        background: Rectangle {
            radius: menu.o.rKnop
            color: regel.hovered || regel.gemarkeerd || regel.activeFocus || (appMenu.visible && menu.appMenuApp === regel.app)
                ? menu.zweef : "transparent"
            border.width: regel.ring || regel.activeFocus || (menu.contrast !== "" && regel.gemarkeerd) ? 2 : 0   // (B691)
            border.color: menu.rood
        }
        contentItem: RowLayout {
            spacing: 12
            Loader {
                Layout.leftMargin: 10
                Layout.preferredWidth: 32
                Layout.preferredHeight: 32
                sourceComponent: menu.icoonTekenaar
                onLoaded: { item.naam = Qt.binding(() => regel.app.icoon); if (regel.app.soort !== "bestand") menu.lijnIcoon(item) }
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Label { text: regel.app.naam; textFormat: Text.PlainText; color: menu.tekst; font.pixelSize: Math.round(14 * menu.schaal); font.weight: Font.Medium; elide: Text.ElideRight; Layout.fillWidth: true }
                Label {
                    text: regel.app.uitleg || ""
                    textFormat: Text.PlainText
                    visible: text !== ""
                    color: menu.tekst2
                    font.pixelSize: Math.round(12 * menu.schaal)
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }
        }
    }

    component BestandRegel: AbstractButton {
        id: bregel
        property var bestand
        property int headerIndex: -1   // its place in Recommended: the arrows move between the files (moveInHeader)
        implicitHeight: Math.round(48 * menu.schaal)
        hoverEnabled: true
        Accessible.name: bestand.naam
        onClicked: menu.openAndClose(bestand.app)
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        Keys.onPressed: event => {
            if (menu.isMenuToets(event)) { menu.toonAppMenu(bestand.app, bregel, 24, bregel.height / 2, true); event.accepted = true }
            else if (menu.moveInHeader("files", bregel.headerIndex, event.key)) event.accepted = true
        }
        onPressAndHold: menu.toonAppMenu(bestand.app, bregel, 24, bregel.height / 2, false)
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.RightButton
            onClicked: mouse => menu.toonAppMenu(bregel.bestand.app, bregel, mouse.x, mouse.y, false)
        }
        onActiveFocusChanged: if (activeFocus) { begin.currentIndex = -1; menu.ensureVisible(bregel, false) }
        background: Rectangle {
            radius: menu.o.rKaart
            color: bregel.hovered || bregel.activeFocus ? menu.zweef : "transparent"   // ook zichtbaar met het toetsenbord
            border.width: bregel.activeFocus ? 2 : 0   // ook met het toetsenbord goed te zien (U135)
            border.color: menu.rood
        }
        contentItem: RowLayout {
            spacing: 10
            // The file type in a rounded square (step 6); bugos-start-data gives the icon name (folder, image-jpeg, ...).
            Rectangle {
                Layout.leftMargin: 8
                width: 32; height: 32; radius: menu.o.rKnop
                color: menu.vlak
                Loader {
                    anchors.centerIn: parent
                    width: 24; height: 24
                    sourceComponent: menu.icoonTekenaar
                    onLoaded: { item.naam = Qt.binding(() => bregel.bestand.icoon || "text-x-generic"); if (bregel.bestand.app.soort === "app") menu.lijnIcoon(item) }
                }
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Label { text: bregel.bestand.naam; textFormat: Text.PlainText; color: menu.tekst; font.pixelSize: Math.round(13 * menu.schaal); font.weight: Font.Medium; elide: Text.ElideMiddle; Layout.fillWidth: true }
                Label { text: bregel.bestand.map; textFormat: Text.PlainText; color: menu.tekst2; font.pixelSize: Math.round(12 * menu.schaal); elide: Text.ElideMiddle; Layout.fillWidth: true }
            }
        }
    }

    component OnderKnop: AbstractButton {
        id: knop
        property string icoon
        property string tekst
        property bool vlakErachter: false   // a filled square behind the icon (the power button), else only on hover
        property bool doorToets: false      // true while Enter/Return clicks it: a menu it opens then marks its first line
        signal geklikt()
        implicitWidth: 40
        implicitHeight: 40
        hoverEnabled: true
        Accessible.name: tekst
        ToolTip.visible: hovered
        ToolTip.text: tekst
        onClicked: geklikt()
        Keys.onReturnPressed: { doorToets = true; clicked(); doorToets = false }
        Keys.onEnterPressed: { doorToets = true; clicked(); doorToets = false }
        background: Rectangle {
            radius: menu.o.rKnop
            color: knop.hovered || knop.activeFocus || knop.down ? menu.zweef : knop.vlakErachter ? menu.vlak : "transparent"
            border.width: knop.activeFocus ? 2 : 0   // ook met het toetsenbord goed te zien (U135)
            border.color: menu.rood
        }
        contentItem: Item {
            Loader {
                anchors.centerIn: parent
                width: 20; height: 20
                sourceComponent: menu.icoonTekenaar
                onLoaded: { item.naam = knop.icoon; menu.lijnIcoon(item) }
            }
        }
    }

    // ------------------------------------------ het menu van een app (pop-up) ---
    // Een gewone Popup uit QtQuick.Controls (geen PlasmaExtras.Menu): zo werkt hij ook buiten Plasma
    // (tools/qml-test.py) en ziet hij eruit als de rest van het startmenu (Design.qml), wat de KDE-stijl ook is.
    // Hij leeft binnen het venster van het startmenu (toonAppMenu houdt hem binnen de randen, en margins doet dat
    // nog een keer): er valt dus niets buiten de pop-up van Plasma weg, en het startmenu gaat niet dicht omdat er
    // een ander venster de focus krijgt.
    // modal: een klik ernaast sluit alleen dit menu (zoals in Windows), en start niet per ongeluk een andere app.
    // dim: false: het startmenu wordt er niet donker van.
    Popup {
        id: appMenu
        objectName: "appMenu"
        parent: menu
        modal: true
        dim: false
        focus: true
        margins: 8
        padding: 6
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        width: Math.round(250 * menu.schaal)
        // Waar de focus heen gaat als het menu dichtgaat: de tegel of regel waar je het opende.
        property Item terugFocus: null
        property bool viaToetsenbord: false
        readonly property int regelHoogte: Math.round(36 * menu.schaal)
        readonly property int lijnRuimte: 9
        // Hoe hoog het menu wordt met deze regels (toonAppMenu moet dat weten vóór het opent, om te kiezen
        // tussen onder of boven de muis).
        function hoogteVoor(regels) {
            let h = padding * 2
            for (let i = 0; i < regels.length; i++)
                h += regelHoogte + (regels[i].lijn ? lijnRuimte : 0)
            return h
        }
        height: hoogteVoor(menu.appMenuRegels)

        onOpened: {
            appMenuLijst.currentIndex = viaToetsenbord ? 0 : -1
            appMenuLijst.forceActiveFocus()
        }
        // Dicht (gekozen, Esc, ernaast geklikt): de focus terug, zodat je met het toetsenbord verder kunt waar je
        // was. Is die tegel er niet meer (net losgemaakt van Start), dan het zoekveld: typen zoekt altijd.
        onClosed: {
            const terug = terugFocus
            terugFocus = null
            if (terug && terug.visible) terug.forceActiveFocus()
            else zoekveld.forceActiveFocus()
        }

        background: Rectangle {
            radius: menu.o.rKnop
            color: menu.o.vlak
            border.width: 1
            border.color: menu.o.randSterk
        }

        contentItem: ListView {
            id: appMenuLijst
            objectName: "appMenuLijst"
            model: menu.appMenuRegels
            interactive: false   // alles past altijd; niet laten verschuiven met het muiswiel
            keyNavigationEnabled: true
            keyNavigationWraps: true   // met pijltje omlaag van de onderste regel weer naar boven, zoals een menu
            Accessible.role: Accessible.PopupMenu
            Accessible.name: menu.appMenuApp ? menu.appMenuApp.naam : ""
            Keys.onReturnPressed: if (currentIndex >= 0) menu.kiesAppMenu(currentIndex)
            Keys.onEnterPressed: if (currentIndex >= 0) menu.kiesAppMenu(currentIndex)
            Keys.onSpacePressed: if (currentIndex >= 0) menu.kiesAppMenu(currentIndex)
            // Nog een keer de Menu-toets: dicht (zoals in Windows). Andere toetsen gaan niet naar het zoekveld:
            // de pop-up vangt ze, zodat typen niet onder het menu door een zoekopdracht start.
            Keys.onPressed: event => {
                if (menu.isMenuToets(event)) { appMenu.close(); event.accepted = true }
            }

            delegate: AbstractButton {
                id: keuze
                required property var modelData
                required property int index
                width: appMenuLijst.width
                height: appMenu.regelHoogte + (modelData.lijn ? appMenu.lijnRuimte : 0)
                padding: 0   // de plek van tekst en lijn regelen we zelf (hieronder), niet de stijl
                hoverEnabled: true
                Accessible.role: Accessible.MenuItem
                Accessible.name: modelData.tekst
                // Muis erop: die regel is ook de gemarkeerde, zodat er nooit twee tegelijk oplichten.
                onHoveredChanged: if (hovered) appMenuLijst.currentIndex = index
                onClicked: menu.kiesAppMenu(index)
                // Rechtermuisknop op een regel kiest hem ook (zoals in Windows), en gaat niet door naar Plasma.
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: menu.kiesAppMenu(keuze.index)
                }
                background: Item {
                    // Scheidingslijn tussen de groepen (openen en acties | vastmaken | verwijderen).
                    Rectangle {
                        visible: keuze.modelData.lijn === true
                        x: 6; width: parent.width - 12
                        y: Math.floor(appMenu.lijnRuimte / 2)
                        height: 1
                        color: menu.lijnkleur
                    }
                    Rectangle {
                        x: 0; width: parent.width
                        y: keuze.modelData.lijn ? appMenu.lijnRuimte : 0
                        height: appMenu.regelHoogte
                        radius: menu.o.rKnop - 4
                        color: keuze.ListView.isCurrentItem || keuze.pressed ? menu.zweef : "transparent"
                        border.width: menu.contrast !== "" && keuze.ListView.isCurrentItem ? 2 : 0   // (B691)
                        border.color: menu.o.accent
                    }
                }
                contentItem: Item {
                    RowLayout {
                        x: 10; width: parent.width - 20
                        y: keuze.modelData.lijn ? appMenu.lijnRuimte : 0
                        height: appMenu.regelHoogte
                        spacing: 10
                        Loader {
                            Layout.preferredWidth: 18
                            Layout.preferredHeight: 18
                            sourceComponent: menu.icoonTekenaar
                            onLoaded: {
                                item.naam = Qt.binding(() => keuze.modelData.icoon || "")
                                // Pin, unpin, uninstall and quarantine are line icons; open and the app's own actions
                                // show the app icon.
                                if (["start", "taakbalk", "verwijder", "quarantaine", "front", "leaveFolder", "ungroup", "forget", "folder"].indexOf(keuze.modelData.soort) >= 0)
                                    menu.lijnIcoon(item)
                            }
                        }
                        Label {
                            text: keuze.modelData.tekst
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            // Verwijderen in het rood: dat is de enige regel die iets weghaalt.
                            color: keuze.modelData.soort === "verwijder" ? menu.o.fout : menu.tekst
                            font.pixelSize: Math.round(14 * menu.schaal)
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------ a folder of Pinned ---
    Popup {
        id: folderPopup
        objectName: "folderPopup"
        parent: menu
        modal: true
        dim: false
        focus: true
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        property int folder: -1
        readonly property var tile: menu.pinnedTiles.find(t => t.folder === folder) || null
        readonly property int across: Math.min(4, menu.columns)
        width: across * Math.round(100 * menu.schaal) + 2 * padding
        x: (menu.width - width) / 2
        y: Math.max(16, (menu.height - height) / 3)
        function show(app) {
            folder = app.folder
            folderName.text = menu.folders[app.folder].name
            open()
        }
        onTileChanged: if (tile === null) close()   // the last apps left it
        onOpened: folderTiles.count > 0 && folderTiles.itemAt(0).forceActiveFocus()
        onClosed: { rename(); zoekveld.forceActiveFocus() }
        function rename() {
            const now = menu.folders[folder]
            if (now && tile !== null && now.name !== folderName.text.trim())
                menu.saveFolders(menu.folders.map((f, i) => ({ name: i === folder ? folderName.text.trim() : f.name, ids: f.ids })))
        }
        background: Rectangle {
            radius: menu.o.rKaart
            color: menu.o.vlak
            border.width: 1
            border.color: menu.o.randSterk
        }
        contentItem: ColumnLayout {
            spacing: 12
            TextField {
                id: folderName
                objectName: "folderName"
                Layout.fillWidth: true
                Layout.preferredHeight: Math.round(36 * menu.schaal)
                leftPadding: 12
                placeholderText: menu.tr("Naam van de map", "Folder name")
                placeholderTextColor: menu.tekst2
                color: menu.tekst
                font.pixelSize: Math.round(14 * menu.schaal)
                maximumLength: 40
                Accessible.name: placeholderText
                onAccepted: folderPopup.close()
                background: Rectangle {
                    radius: menu.o.rKnop
                    color: menu.vlak
                    border.width: folderName.activeFocus ? 2 : 1
                    border.color: folderName.activeFocus ? menu.rood : menu.o.randSterk
                }
            }
            GridLayout {
                Layout.fillWidth: true
                columns: folderPopup.across
                rowSpacing: 2
                columnSpacing: 4
                Repeater {
                    id: folderTiles
                    model: folderPopup.tile ? folderPopup.tile.apps : []
                    delegate: AppTegel {
                        required property var modelData
                        app: modelData
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
                        Layout.maximumWidth: Math.round(100 * menu.schaal)
                        Layout.minimumHeight: implicitHeight
                    }
                }
            }
        }
    }

    // ------------------------------------------------------ the power menu ---
    // Same look and keys as appMenu: arrows, Enter or Space picks, Esc closes, the focus goes back to the button.
    Popup {
        id: aanUitMenu
        objectName: "aanUitMenu"
        parent: menu
        modal: true
        dim: false
        focus: true
        margins: 8
        padding: 6
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        width: Math.round(210 * menu.schaal)
        height: padding * 2 + aanUitRegels.length * appMenu.regelHoogte
        property bool viaToetsenbord: false
        readonly property var aanUitRegels: [
            ...(menu.gegevens.can_sleep ? [{ actie: "slaap", tekst: menu.tr("Slaapstand", "Sleep"), icoon: "system-suspend" }] : []),
            { actie: "uitloggen", tekst: menu.tr("Afmelden", "Sign out"), icoon: "system-log-out" },
            { actie: "herstarten", tekst: menu.tr("Opnieuw opstarten", "Restart"), icoon: "system-reboot" },
            { actie: "uitzetten", tekst: menu.tr("Uitzetten", "Shut down"), icoon: "system-shutdown" }
        ]
        function kies(index) {
            const r = aanUitRegels[index]
            if (!r)
                return
            close()
            menu.aanUit(r.actie)
            menu.sluiten()
        }
        onOpened: {
            aanUitLijst.currentIndex = viaToetsenbord ? 0 : -1
            aanUitLijst.forceActiveFocus()
        }
        onClosed: aanUitKnop.forceActiveFocus()
        background: Rectangle {
            radius: menu.o.rKnop + 2
            color: menu.o.vlak
            border.width: 1
            border.color: menu.o.randSterk
        }
        contentItem: ListView {
            id: aanUitLijst
            objectName: "aanUitLijst"
            model: aanUitMenu.aanUitRegels
            interactive: false
            keyNavigationEnabled: true
            keyNavigationWraps: true
            Accessible.role: Accessible.PopupMenu
            Accessible.name: menu.tr("Aan/uit", "Power")
            Keys.onReturnPressed: if (currentIndex >= 0) aanUitMenu.kies(currentIndex)
            Keys.onEnterPressed: if (currentIndex >= 0) aanUitMenu.kies(currentIndex)
            Keys.onSpacePressed: if (currentIndex >= 0) aanUitMenu.kies(currentIndex)
            delegate: AbstractButton {
                id: aanUitKeuze
                required property var modelData
                required property int index
                width: aanUitLijst.width
                height: appMenu.regelHoogte
                padding: 0
                hoverEnabled: true
                Accessible.role: Accessible.MenuItem
                Accessible.name: modelData.tekst
                onHoveredChanged: if (hovered) aanUitLijst.currentIndex = index
                onClicked: aanUitMenu.kies(index)
                background: Rectangle {
                    radius: menu.o.rKnop - 2
                    color: aanUitKeuze.ListView.isCurrentItem || aanUitKeuze.pressed ? menu.zweef : "transparent"
                    border.width: menu.contrast !== "" && aanUitKeuze.ListView.isCurrentItem ? 2 : 0   // (B691)
                    border.color: menu.o.accent
                }
                contentItem: RowLayout {
                    spacing: 10
                    Loader {
                        Layout.leftMargin: 10
                        Layout.preferredWidth: 18
                        Layout.preferredHeight: 18
                        sourceComponent: menu.icoonTekenaar
                        onLoaded: { item.naam = aanUitKeuze.modelData.icoon; menu.lijnIcoon(item) }
                    }
                    Label {
                        text: aanUitKeuze.modelData.tekst
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        color: menu.tekst
                        font.pixelSize: Math.round(14 * menu.schaal)
                    }
                }
            }
        }
    }

    Component.onCompleted: {
        // The mouse drags tiles, not the page (Qt 6.9 can tell them apart); the wheel, the scroll bar and a finger scroll it.
        if (begin.acceptedButtons !== undefined)
            begin.acceptedButtons = Qt.NoButton
        zoekveld.forceActiveFocus()
    }
}
