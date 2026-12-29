// Het bureaublad van één scherm: de achtergrond (je eigen foto of de BugOS-achtergrond) en, op het hoofdscherm, de
// bestanden uit je bureaubladmap als pictogrammen in een raster, zoals Windows ('Uitlijnen op raster').
//   dubbelklik: openen (een starter start de app)
//   select (like Windows): a click selects one icon, Ctrl+click adds or removes one, Shift+click adds one; drag on an
//   empty part of the desktop draws a selection rectangle in the accent colour that selects every icon it touches
//   (with Ctrl or Shift held: added to what was selected), Esc while dragging cancels it, a click on an empty part
//   clears the selection, Ctrl+A selects everything
//   slepen: een pictogram naar een andere plek (BugOS onthoudt die), of op een map: erin verplaatsen; with more icons
//   selected, dragging one of them moves them all (they keep their places relative to each other)
//   iets uit een ander venster (Bestanden) hierheen slepen: kopiëren, met Shift verplaatsen (zoals in Bestanden)
//   right click on an icon: Open, Open with, Compress, Show in Files, Cut, Copy, Delete, Rename, Properties (Shell.qml)
//   the keyboard: arrows, Home, End and letters choose, Space selects, Enter, Delete, F2, Ctrl+C, X, V and Z, Ctrl+Shift+N,
//   Alt+Enter, F5 and the menu key (toets)
//   right click on the desktop: View, Sort by, New folder, New text file, Paste, Undo, Terminal, the desktop folder, Display
//   a shortcut that leads nowhere, or to a drive that does not answer, has the same sign as in Files (markWords)
//
// De plekken staan in ~/.config/bugos/bureaublad-plekken: {"naam": [kolom, rij]}. Een nieuw bestand (of een plek die
// na een kleiner scherm buiten beeld valt) komt op de eerste vrije plek, van linksboven naar beneden.
import QtQuick
import QtQuick.Window

LaagVenster {
    id: bureaublad
    property var r
    property bool hoofd: false
    // Settings > Accessibility > Mouse: "Double-click to open" off (kdeglobals SingleClick, read live by the shell).
    readonly property bool enkeleKlik: typeof kdeGlobaal !== "undefined" && kdeGlobaal.enkeleKlik
    objectName: hoofd ? "bureaublad" : "bureaublad-extra"
    soort: "achtergrond"
    meteen: true
    width: screen ? screen.width : 1280
    height: screen ? screen.height : 800
    color: r.o ? r.o.achter : (r.donker ? "#0B0B0D" : "#F2F0F0")

    // ------------------------------------------------------------------------------------- het raster
    readonly property int rand: 12
    // An icon with two lines of name (tileW x tileH, 96 x 100 with normal letters) and the room around it.
    // The size of the icons: View in the menu of the desktop.
    readonly property int iconSize: ({ small: 32, large: 72 })[r.desktopIcons.size] || 48
    readonly property int celB: Math.round((iconSize > 48 ? 124 : iconSize < 48 ? 88 : 100) * r.schaal)
    readonly property int celH: iconSize + 26 + Math.round(30 * r.schaal)
    readonly property int tileW: celB - 4
    readonly property int tileH: celH - 4
    readonly property int kolommen: Math.max(1, Math.floor((width - 2 * rand) / celB))
    readonly property int rijen: Math.max(1, Math.floor((height - r.paneelRuimte - 2 * rand) / celH))
    // Where the first row starts: below the taskbar when it is at the top of the screen.
    readonly property int bovenRand: rand + (r.paneelBoven ? r.paneelRuimte : 0)

    property var plekken: ({})      // bewaard: naam -> [kolom, rij]
    property var indeling: ({})     // waar elk pictogram nu staat: naam -> [kolom, rij]
    property var bezetting: ({})    // "kolom,rij" -> naam
    property var info: ({})         // naam -> { pad, map (you can drop something in it), likeFolder (it is sorted as one) }

    function leesPlekken() {
        let p = {}
        try {
            const tekst = instellingen.lees("bureaublad-plekken")
            p = tekst !== "" ? JSON.parse(tekst) : {}
        } catch (e) {
            console.warn("BugOS-schil: bureaublad-plekken onleesbaar", e)
        }
        plekken = p && typeof p === "object" && !Array.isArray(p) ? p : {}
        herindelen()
    }
    function bewaarPlekken() {
        instellingen.bewaar("bureaublad-plekken", JSON.stringify(plekken))
    }
    function geldigePlek(p) {
        return Array.isArray(p) && p.length === 2 && Number.isInteger(p[0]) && Number.isInteger(p[1])
               && p[0] >= 0 && p[1] >= 0 && p[0] < kolommen && p[1] < rijen
    }

    // The files in your desktop folder, on the main screen only. The shell reads them (shell/src/desktopfiles.h) in a thread: nothing here
    // waits for a drive.
    readonly property var bestanden: hoofd && typeof desktopFiles !== "undefined" ? desktopFiles : null
    onBestandenChanged: herindelen()
    Connections {
        target: bureaublad.bestanden
        function onChanged() { bureaublad.herindelen() }
    }

    // A launcher (.desktop) shows its own name (title), like KDE's desktop does; without one, the file name.
    function shownName(fileName, title) {
        return r.visibleText(title || (fileName.endsWith(".desktop") ? fileName.slice(0, -8) : fileName))
    }
    // What the sign on an icon means, in the words of Files (bugos_files_links.py); "": it has none.
    function markWords(mark, target) {
        return mark === "silent" ? r.tr("Schijf reageert niet", "Drive not responding")
             : mark === "nowhere" ? r.visibleText(r.tr("Kapotte snelkoppeling naar {target}", "Broken shortcut to {target}").replace("{target}", () => target))
             : ""
    }
    // Names in the order of Files: capitals and accents do not matter, and a number is a number (photo 2 before photo 10).
    function sortKey(name) { return name.normalize("NFKD").toLowerCase().replace(/[\u0300-\u036f]/g, "").split(/(\d+)/) }
    function compareKeys(a, b) {
        for (let i = 0; i < a.length && i < b.length; i++) {
            const d = i % 2 === 1 ? Number(a[i]) - Number(b[i]) : a[i].localeCompare(b[i])
            if (d !== 0)
                return d
        }
        return a.length - b.length
    }

    // Folders first, then by name, or by what you chose in Sort by: the newest first, by kind of file, the biggest first.
    function order(info, by) {
        const kind = n => n.lastIndexOf(".") > 0 ? n.substring(n.lastIndexOf(".") + 1).toLowerCase() : ""
        return (a, b) => info[b].likeFolder - info[a].likeFolder
            || (by === "modified" ? info[b].modified - info[a].modified : by === "size" ? info[b].size - info[a].size
                : by === "type" ? kind(a).localeCompare(kind(b)) : 0)
            || compareKeys(info[a].key, info[b].key) || (a < b ? -1 : 1)
    }
    function sortBy(by) {
        if (by === "name") {   // no places of their own: a new file goes in its place by name as well
            instellingen.bewaar("bureaublad-plekken", "{}")
            return
        }
        const nieuw = {}
        Object.keys(info).sort(order(info, by)).forEach((n, i) => {
            if (i < kolommen * rijen)
                nieuw[n] = [Math.floor(i / rijen), i % rijen]
        })
        plekken = nieuw
        bewaarPlekken()
        herindelen()
    }

    // Wie staat waar: eerst de bewaarde plekken (die nog in beeld vallen en vrij zijn), dan de rest op de eerste vrije
    // plek, van boven naar beneden en dan de volgende kolom (zoals Windows): folders first, then by name.
    function herindelen() {
        if (typeof schil === "undefined")   // called later (vraagHerindelen), and this desktop went away with its screen meanwhile
            return
        const namen = [], nieuwInfo = {}
        for (let i = 0; bestanden !== null && i < bestanden.count; i++) {
            const naam = bestanden.get(i, "fileName")
            namen.push(naam)
            nieuwInfo[naam] = { pad: bestanden.get(i, "filePath"), map: bestanden.get(i, "fileIsDir"), likeFolder: bestanden.get(i, "likeFolder"),
                                key: sortKey(shownName(naam, bestanden.get(i, "title"))),
                                modified: Number(bestanden.get(i, "modified")) || 0, size: Number(bestanden.get(i, "size")) || 0 }
        }
        namen.sort(order(nieuwInfo, "name"))
        const bezet = {}, uit = {}
        for (const naam of namen) {
            const p = plekken[naam]
            if (geldigePlek(p) && bezet[p[0] + "," + p[1]] === undefined) {
                bezet[p[0] + "," + p[1]] = naam
                uit[naam] = [p[0], p[1]]
            }
        }
        let c = 0
        const alle = kolommen * rijen
        for (const naam of namen) {
            if (uit[naam] !== undefined)
                continue
            while (c < alle && bezet[Math.floor(c / rijen) + "," + (c % rijen)] !== undefined)
                c++
            const k = c < alle ? Math.floor(c / rijen) : kolommen - 1
            const rij = c < alle ? c % rijen : rijen - 1
            if (c < alle)
                bezet[k + "," + rij] = naam
            uit[naam] = [k, rij]
        }
        info = nieuwInfo
        bezetting = bezet
        indeling = uit
    }
    // Once for everything that changes in one go.
    function vraagHerindelen() { Qt.callLater(herindelen) }
    onKolommenChanged: vraagHerindelen()
    onRijenChanged: vraagHerindelen()

    // Welke cel ligt onder een punt (in het venster)? Altijd een cel binnen het raster.
    function celOp(x, y) {
        return [Math.max(0, Math.min(kolommen - 1, Math.floor((x - rand) / celB))),
                Math.max(0, Math.min(rijen - 1, Math.floor((y - bovenRand) / celH)))]
    }
    // De vrije cel die het dichtst bij [k, rij] ligt (de cel zelf als die vrij is). 'ook' telt als vrij (het
    // pictogram dat je sleept, laat zijn eigen plek leeg). Geen vrije cel: null.
    function vrijeCelBij(k, rij, ook, extraBezet) {
        let beste = null, afstand = Infinity
        for (let kk = 0; kk < kolommen; kk++) {
            for (let rr = 0; rr < rijen; rr++) {
                const sleutel = kk + "," + rr
                const wie = bezetting[sleutel]
                if ((wie !== undefined && wie !== ook) || (extraBezet && extraBezet[sleutel]))
                    continue
                const d = (kk - k) * (kk - k) + (rr - rij) * (rr - rij)
                if (d < afstand) {
                    afstand = d
                    beste = [kk, rr]
                }
            }
        }
        return beste
    }

    // Een pictogram losgelaten op x, y (het midden van wat je sleept, in het venster). Geeft wat er gebeurde:
    //   "zelfde"  terug op zijn eigen plek: niets
    //   "map"     op een map: het bestand gaat erin (zoals Windows op dezelfde schijf: verplaatsen)
    //   "plek"    naar een (vrije) plek; staat daar al iets, dan de dichtstbijzijnde vrije plek
    //   ""        niets (onbekend pictogram, of geen vrije plek)
    function laatLos(naam, x, y) {
        if (indeling[naam] === undefined)
            return ""
        let cel = celOp(x, y)
        const daar = bezetting[cel[0] + "," + cel[1]]
        if (daar === naam)
            return "zelfde"
        if (daar !== undefined) {
            const doel = info[daar]
            if (doel && doel.map) {
                r.startData(["--naar-map", "verplaats", doel.pad, info[naam].pad], "bureaublad-slepen")
                return "map"
            }
            cel = vrijeCelBij(cel[0], cel[1], naam, null)
            if (cel === null)
                return ""
        }
        // Alle pictogrammen houden hun plek (Windows schuift de andere ook niet op); alleen dit pictogram verhuist.
        const nieuw = {}
        for (const n in indeling)
            nieuw[n] = indeling[n].slice()
        nieuw[naam] = cel
        plekken = nieuw
        bewaarPlekken()
        herindelen()
        return "plek"
    }

    // The free cell nearest to [k, rij] in 'bezet' ("kolom,rij" -> true), or null.
    function vrijeCelIn(k, rij, bezet) {
        let beste = null, afstand = Infinity
        for (let kk = 0; kk < kolommen; kk++) {
            for (let rr = 0; rr < rijen; rr++) {
                if (bezet[kk + "," + rr])
                    continue
                const d = (kk - k) * (kk - k) + (rr - rij) * (rr - rij)
                if (d < afstand) {
                    afstand = d
                    beste = [kk, rr]
                }
            }
        }
        return beste
    }
    // Several selected icons dragged by one of them (naam) and let go at x, y (the middle of that one). On a folder
    // that is not selected: they all go in it. Else every icon moves as far as the one you held, keeping their places
    // relative to each other; one that would land on another icon or off the grid takes the nearest free cell.
    // Returns "zelfde", "map", "plek" or "" like laatLos.
    function laatLosMeer(namen, naam, x, y) {
        const groep = namen.filter(n => indeling[n] !== undefined)
        if (indeling[naam] === undefined || groep.indexOf(naam) < 0)
            return ""
        const cel = celOp(x, y)
        const daar = bezetting[cel[0] + "," + cel[1]]
        if (daar !== undefined && groep.indexOf(daar) < 0 && info[daar] && info[daar].map) {
            r.startData(["--naar-map", "verplaats", info[daar].pad].concat(groep.map(n => info[n].pad)),
                        "bureaublad-slepen")
            return "map"
        }
        const dk = cel[0] - indeling[naam][0], dr = cel[1] - indeling[naam][1]
        if (dk === 0 && dr === 0)
            return "zelfde"
        const nieuw = {}, bezet = {}
        for (const n in indeling) {
            nieuw[n] = indeling[n].slice()
            if (groep.indexOf(n) < 0)
                bezet[indeling[n][0] + "," + indeling[n][1]] = true
        }
        // The icon you held first, so it lands exactly where you let go.
        for (const n of [naam].concat(groep.filter(g => g !== naam))) {
            const k = Math.max(0, Math.min(kolommen - 1, indeling[n][0] + dk))
            const rij = Math.max(0, Math.min(rijen - 1, indeling[n][1] + dr))
            const doel = bezet[k + "," + rij] ? vrijeCelIn(k, rij, bezet) : [k, rij]
            if (doel === null)
                continue   // no room at all: this one stays where it was
            bezet[doel[0] + "," + doel[1]] = true
            nieuw[n] = doel
        }
        plekken = nieuw
        bewaarPlekken()
        herindelen()
        return "plek"
    }

    // ------------------------------------------------------------------------------------- selecting
    // Which icons are selected (pictogrammen.selectie, file names) and the selection rectangle.
    function kies(naam, modifiers) {
        const lijst = pictogrammen.selectie
        if (modifiers & Qt.ControlModifier)
            pictogrammen.selectie = lijst.indexOf(naam) >= 0 ? lijst.filter(n => n !== naam) : lijst.concat([naam])
        else if (modifiers & Qt.ShiftModifier)
            pictogrammen.selectie = lijst.indexOf(naam) >= 0 ? lijst : lijst.concat([naam])
        else
            pictogrammen.selectie = [naam]
        pictogrammen.gekozen = naam
    }
    function kiesNiets() {
        pictogrammen.selectie = []
        pictogrammen.gekozen = ""
    }
    function kiesAlles() {
        pictogrammen.selectie = Object.keys(indeling)
    }
    function gekozenPaden() {
        return pictogrammen.selectie.map(n => info[n] ? info[n].pad : "").filter(p => p !== "")
    }
    // The menu of the selected icon, of all selected icons, or of the desktop itself.
    function toonMenu(x, y) {
        const paden = gekozenPaden()
        if (paden.length > 1)
            r.bureaubladMenuMeer(screen, x, y, paden)
        else
            r.bureaubladMenu(screen, x, y, paden.length > 0 ? paden[0] : "")
    }
    // Another name: Files asks for it (one question at a time). A launcher has its name inside the file: not for that.
    property var hernoemt: null      // while the question is open: { naam: the file, plekken: where every icon stands }
    function hernoem(pad) {
        if (hernoemt !== null || pad.endsWith(".desktop"))
            return
        hernoemt = { naam: pad.substring(pad.lastIndexOf("/") + 1), plekken: indeling }
        opdracht.voerUit(["bugos-files", "--rename", pad], "bureaublad-naam")
    }
    // The answer: the file has this name now. The icon stays where it was, and so do the others.
    function nieuweNaam(was, pad) {
        const naam = pad.substring(pad.lastIndexOf("/") + 1)
        const nieuw = Object.assign({}, was.plekken, plekken), cel = nieuw[was.naam]
        delete nieuw[was.naam]
        nieuw[naam] = cel
        plekken = nieuw
        bewaarPlekken()
        herindelen()
        kies(naam, Qt.NoModifier)
    }

    // The keyboard, as in Windows: the arrows go to the nearest icon that way (the nearest column first, so they reach every
    // icon), Home and End to the first and the last one, letters to the next name that begins with them. Shift adds it to
    // the selection; with Ctrl only the focus ring goes there, and Space selects it. Enter opens, Delete puts in the trash,
    // F2 renames, the menu key (or Shift+F10) opens the menu.
    function toets(e) {
        const ctrl = (e.modifiers & Qt.ControlModifier) !== 0, shift = (e.modifiers & Qt.ShiftModifier) !== 0
        const alle = Array.from({ length: lijst.count }, (_, i) => lijst.itemAt(i))
                          .sort((a, b) => a.plek[0] - b.plek[0] || a.plek[1] - b.plek[1])
        const hier = alle.findIndex(p => p.huidig), nu = alle[hier]
        const kant = { [Qt.Key_Left]: [-1, 0], [Qt.Key_Right]: [1, 0], [Qt.Key_Up]: [0, -1], [Qt.Key_Down]: [0, 1] }[e.key]
        const paden = gekozenPaden()
        let naar = null
        if (kant && nu) {
            const dk = p => p.plek[0] - nu.plek[0], dr = p => p.plek[1] - nu.plek[1]
            naar = alle.filter(p => dk(p) * kant[0] + dr(p) * kant[1] > 0)
                       .sort((a, b) => Math.abs(dk(a)) - Math.abs(dk(b)) || Math.abs(dr(a)) - Math.abs(dr(b)))[0]
        } else if (kant || e.key === Qt.Key_Home) {
            naar = alle[0]
        } else if (e.key === Qt.Key_End) {
            naar = alle[alle.length - 1]
        } else if (ctrl && e.key === Qt.Key_A) {
            kiesAlles()
        } else if (ctrl && !shift && (e.key === Qt.Key_C || e.key === Qt.Key_X)) {
            if (typeof fileClipboard !== "undefined")
                fileClipboard.put(paden, e.key === Qt.Key_X)
        } else if (ctrl && !shift && e.key === Qt.Key_V) {
            if (!e.isAutoRepeat)
                paste(nu ? nu.x : rand, nu ? nu.y : bovenRand)
        } else if (ctrl && !shift && e.key === Qt.Key_Z) {
            if (!e.isAutoRepeat)
                r.desktopUndo()
        } else if (ctrl && shift && e.key === Qt.Key_N) {
            if (!e.isAutoRepeat)
                make("new-folder", rand, bovenRand)
        } else if (e.key === Qt.Key_F5) {
            if (bestanden !== null)
                bestanden.read()
        } else if ((e.modifiers & Qt.AltModifier) && (e.key === Qt.Key_Return || e.key === Qt.Key_Enter)) {
            if (!e.isAutoRepeat && paden.length === 1)
                r.showInFiles("--eigenschappen", paden)
        } else if (e.key === Qt.Key_Space && nu && (ctrl || pictogrammen.getypt === "")) {
            kies(nu.fileName, ctrl ? Qt.ControlModifier : Qt.ShiftModifier)
        } else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) {
            if (!e.isAutoRepeat)
                paden.forEach(p => r.openBestand(p))
        } else if (e.key === Qt.Key_Delete && !shift) {
            if (!e.isAutoRepeat && paden.length > 0)
                r.deleteFiles(paden)
        } else if (e.key === Qt.Key_F2) {
            if (!e.isAutoRepeat && paden.length === 1)
                hernoem(paden[0])
        } else if (e.key === Qt.Key_Menu || (shift && e.key === Qt.Key_F10)) {
            toonMenu(nu ? nu.x + tileW / 2 : rand, nu ? nu.y + tileH / 2 : bovenRand)
        } else if (e.text.length === 1 && e.text >= " " && e.text !== "\x7f"
                   && !(e.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))) {
            const vind = (tekst, vanaf) => alle.slice(vanaf).concat(alle.slice(0, vanaf))
                                               .find(p => p.naam.toLowerCase().startsWith(tekst))
            const letter = e.text.toLowerCase()
            pictogrammen.getypt += letter
            if (pictogrammen.getypt.length > 1)
                naar = vind(pictogrammen.getypt, Math.max(0, hier))
            if (!naar) {   // the first letter, or another word: from the next icon on
                pictogrammen.getypt = letter
                naar = vind(letter, hier + 1)
            }
            typKlok.restart()
        } else {
            return false
        }
        pictogrammen.toetsen = true
        if (naar && ctrl)
            pictogrammen.gekozen = naar.fileName
        else if (naar)
            kies(naar.fileName, shift && e.text === "" ? Qt.ShiftModifier : Qt.NoModifier)
        return true
    }
    // The icons that the rectangle (in the window) touches.
    function pictogrammenIn(rx, ry, rw, rh) {
        const uit = []
        for (const n in indeling) {
            const x = rand + indeling[n][0] * celB, y = bovenRand + indeling[n][1] * celH
            if (x < rx + rw && rx < x + tileW && y < ry + rh && ry < y + tileH)
                uit.push(n)
        }
        return uit
    }
    // Draw the rectangle from where the button went down to (x, y), and select what it touches (plus what was
    // selected before, when Ctrl or Shift was held).
    function sleepSelectie(x, y) {
        const b = selectieVlak.begin
        selectieVlak.x = Math.min(b.x, x)
        selectieVlak.y = Math.min(b.y, y)
        selectieVlak.width = Math.abs(x - b.x)
        selectieVlak.height = Math.abs(y - b.y)
        const binnen = pictogrammenIn(selectieVlak.x, selectieVlak.y, selectieVlak.width, selectieVlak.height)
        pictogrammen.selectie = selectieVlak.eerder.concat(binnen.filter(n => selectieVlak.eerder.indexOf(n) < 0))
    }
    // Esc while dragging: the rectangle goes and the selection is what it was before.
    function stopSelectie() {
        if (!selectieVlak.bezig)
            return false
        pictogrammen.selectie = selectieVlak.eerder
        selectieVlak.bezig = false
        selectieVlak.afgebroken = true
        return true
    }

    // Iets uit een ander venster losgelaten op x, y: naar het bureaublad (of de map waar je het op losliet).
    // Kopiëren, met Shift verplaatsen, net als in Bestanden. De nieuwe bestanden komen op de plek waar je losliet.
    property var wachtOpPlek: []    // [x, y] waar de bestanden uit het laatste loslaten heen moeten
    function zetNeer(paden, x, y, verplaatsen) {
        const bronnen = paden.filter(p => p.startsWith("/"))
        if (bronnen.length === 0 || instellingen.bureaubladMap === "")
            return ""
        const cel = celOp(x, y)
        const daar = bezetting[cel[0] + "," + cel[1]]
        const doel = daar !== undefined && info[daar] && info[daar].map && bronnen.indexOf(info[daar].pad) < 0
                     ? info[daar].pad : instellingen.bureaubladMap
        if (doel === instellingen.bureaubladMap
                && bronnen.every(p => p.substring(0, p.lastIndexOf("/")) === instellingen.bureaubladMap))
            return ""   // staat al op het bureaublad
        wachtOpPlek = doel === instellingen.bureaubladMap ? [x, y] : []
        r.startData(["--naar-map", verplaatsen ? "verplaats" : "kopieer", doel].concat(bronnen), "bureaublad-neerzetten")
        return doel === instellingen.bureaubladMap ? "bureaublad" : "map"
    }
    // Paste: what was copied or cut comes at x, y. On the desktop itself a copy gets a name of its own (as in Files).
    function paste(x, y) {
        const files = r.pasteFiles, cut = files.length > 0 && fileClipboard.cut
        const here = p => p.substring(0, p.lastIndexOf("/")) === instellingen.bureaubladMap
        if (files.length === 0 || instellingen.bureaubladMap === "" || (cut && files.every(here)))
            return
        wachtOpPlek = [x, y]
        r.startData(["--naar-map", cut ? "verplaats" : "kopieer", instellingen.bureaubladMap].concat(files), "bureaublad-neerzetten")
        if (cut)
            fileClipboard.pasted()
    }
    // New folder and New text file: Files asks for the name (one question at a time) and makes it.
    property bool making: false
    function make(what, x, y) {
        if (making || instellingen.bureaubladMap === "")
            return
        making = true
        wachtOpPlek = [x, y]
        opdracht.voerUit(["bugos-files", "--" + what, instellingen.bureaubladMap], "bureaublad-nieuw")
    }

    // De nieuwe bestanden van zetNeer krijgen een plek bij waar je losliet, ook als ze nog niet in de lijst staan.
    function plaatsNieuwe(paden) {
        if (wachtOpPlek.length !== 2)
            return
        const start = celOp(wachtOpPlek[0], wachtOpPlek[1])
        wachtOpPlek = []
        const nieuw = {}
        for (const n in indeling)
            nieuw[n] = indeling[n].slice()
        const extra = {}
        for (const pad of paden) {
            const naam = pad.substring(pad.lastIndexOf("/") + 1)
            const cel = vrijeCelBij(start[0], start[1], "", extra)
            if (cel === null)
                break
            extra[cel[0] + "," + cel[1]] = true
            nieuw[naam] = cel
        }
        plekken = nieuw
        bewaarPlekken()
        herindelen()
    }
    Connections {
        target: opdracht
        function onKlaar(sleutel, code, uitvoer) {
            const naam = sleutel === "bureaublad-naam", was = bureaublad.hernoemt, made = sleutel === "bureaublad-nieuw"
            if (made)
                bureaublad.making = false
            if (naam)
                bureaublad.hernoemt = null
            if (!bureaublad.hoofd || (!naam && !made && sleutel !== "bureaublad-neerzetten" && sleutel !== "bureaublad-slepen"))
                return
            let uit = { kop: naam ? r.tr("Naam wijzigen lukte niet", "Could not rename")
                                  : r.tr("Kopiëren of verplaatsen lukte niet", "Could not copy or move"),
                        tekst: r.tr("Er ging iets mis.", "Something went wrong.") }
            try {
                uit = JSON.parse(uitvoer)
            } catch (e) {
                console.warn("BugOS-schil: slepen op het bureaublad:", e)
            }
            if (sleutel === "bureaublad-neerzetten")
                bureaublad.plaatsNieuwe(uit.nieuw || [])
            else if (made && (uit.nieuw || []).length > 0) {
                bureaublad.plaatsNieuwe(uit.nieuw)
                r.desktopLast = { made: uit.nieuw[0] }
            } else if (naam && was && uit.nieuw && uit.nieuw.length > 0)
                bureaublad.nieuweNaam(was, uit.nieuw[0])
            if (naam && was && uit.nieuw && uit.nieuw.length > 0)
                r.desktopLast = { move: true, renamed: true, pairs: [[instellingen.bureaubladMap + "/" + was.naam, uit.nieuw[0]]] }
            else if ((uit.pairs || []).length > 0)
                r.desktopLast = { move: uit.move === true, pairs: uit.pairs }
            for (const f of uit.fouten || [])
                console.warn("BugOS-schil: niet gelukt:", f.pad, f.reden)
            if (uit.kop)
                meldingen.eigenMelding(uit.kop, uit.tekst || "", "bugos-files")
        }
    }

    Connections {
        target: bureaublad.r
        function onHernoemPictogram(pad) { if (bureaublad.hoofd) bureaublad.hernoem(pad) }
        function onDesktopDo(what, x, y) {
            if (!bureaublad.hoofd)
                return
            if (what === "paste")
                bureaublad.paste(x, y)
            else if (what.startsWith("sort:"))
                bureaublad.sortBy(what.substring(5))
            else
                bureaublad.make(what, x, y)
        }
    }

    // 'Pictogrammen op volgorde zetten' (rechtermuisknop) wist de plekken; Instellingen of een ander venster ook.
    Connections {
        target: instellingen
        function onVeranderd(naam) {
            if (naam === "bureaublad-plekken")
                bureaublad.leesPlekken()
        }
    }
    Component.onCompleted: leesPlekken()

    // ------------------------------------------------------------------------------------- wat je ziet
    Image {
        anchors.fill: parent
        source: bureaublad.r.achtergrondBeeld === "" ? "" : "image://photo/" + encodeURIComponent(bureaublad.r.achtergrondBeeld)
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        sourceSize: Qt.size(bureaublad.width, bureaublad.height)   // times the scale of the screen: see Photo in main.cpp
        onStatusChanged: if (status === Image.Error) bureaublad.r.wallpaperFailed(bureaublad.r.achtergrondBeeld)
    }

    // An empty part of the desktop: a click clears the selection (not with Ctrl or Shift), the right button opens the
    // desktop's menu, and dragging with the left button draws the selection rectangle (selectieVlak).
    MouseArea {
        id: leegVlak
        objectName: "bureaubladLeeg"
        Accessible.ignored: true   // the empty desktop is not a control; the icons on it are
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onPressed: mouse => {
            pictogrammen.klik()
            if (mouse.button !== Qt.LeftButton)
                return
            selectieVlak.begin = Qt.point(mouse.x, mouse.y)
            selectieVlak.eerder = mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)
                                  ? pictogrammen.selectie.slice() : []
            selectieVlak.afgebroken = false
            selectieVlak.gesleept = false
        }
        onPositionChanged: mouse => {
            if (!(pressedButtons & Qt.LeftButton) || selectieVlak.afgebroken || !bureaublad.hoofd)
                return
            if (!selectieVlak.bezig) {
                if (Math.abs(mouse.x - selectieVlak.begin.x) + Math.abs(mouse.y - selectieVlak.begin.y)
                        < Qt.styleHints.startDragDistance)
                    return
                selectieVlak.bezig = true
                selectieVlak.gesleept = true
            }
            bureaublad.sleepSelectie(mouse.x, mouse.y)
        }
        onReleased: selectieVlak.bezig = false
        onCanceled: bureaublad.stopSelectie()
        onClicked: mouse => {
            if (selectieVlak.gesleept || selectieVlak.afgebroken)
                return   // the end of a rectangle (or one cancelled with Esc), not a click
            if (!(mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)))
                bureaublad.kiesNiets()
            if (mouse.button === Qt.RightButton)
                bureaublad.r.bureaubladMenu(bureaublad.screen, mouse.x, mouse.y, "")
        }
    }

    // Iets uit een ander venster (Bestanden, een stick) hierheen gesleept.
    DropArea {
        id: neerzetten
        objectName: "bureaubladNeerzetten"
        anchors.fill: parent
        enabled: bureaublad.hoofd
        keys: ["text/uri-list"]
        property var celHier: null
        onEntered: drag => {
            if (!drag.hasUrls) {
                drag.accepted = false
                return
            }
            drag.accept(Qt.CopyAction)
        }
        onPositionChanged: drag => celHier = bureaublad.celOp(drag.x, drag.y)
        onExited: celHier = null
        onDropped: drop => {
            celHier = null
            const paden = []
            for (const u of drop.urls) {
                const s = u.toString()
                if (s.startsWith("file://"))
                    paden.push(decodeURIComponent(s.substring(7)))
            }
            if (paden.length === 0)
                return
            // Verplaatsen als het andere programma dat voorstelt (Shift tijdens het slepen), anders kopiëren.
            bureaublad.zetNeer(paden, drop.x, drop.y, drop.proposedAction === Qt.MoveAction)
            // Altijd 'kopiëren' terugzeggen: verplaatsen doen we zelf, het andere programma hoeft niets weg te gooien.
            drop.accept(Qt.CopyAction)
        }
    }

    FocusScope {
        id: pictogrammen
        objectName: "bureaubladPictogrammen"
        visible: bureaublad.hoofd && bureaublad.r.desktopIcons.hidden !== true
        anchors.fill: parent
        readonly property int count: lijst.count
        property string gekozen: ""      // de naam van het gekozen pictogram (the last one clicked)
        property var selectie: []        // the selected icons (file names)
        property string sleept: ""       // de naam van het pictogram dat je nu sleept
        property var doelCel: null       // de cel onder het pictogram dat je sleept
        // The keyboard (the desktop takes it when you click it, like Windows): Esc cancels a selection rectangle, the rest
        // is in toets().
        property bool toetsen: false     // the last thing you used was the keyboard: the icon it is at has a focus ring
        property string getypt: ""       // the letters typed just now
        Timer { id: typKlok; interval: 1000; onTriggered: pictogrammen.getypt = "" }
        function klik() {
            toetsen = false
            forceActiveFocus()
        }
        focus: true
        Keys.onEscapePressed: event => { event.accepted = bureaublad.stopSelectie() }
        Keys.onPressed: event => { event.accepted = bureaublad.toets(event) }

        // The selection rectangle: translucent accent colour with an accent line, like Windows.
        Rectangle {
            id: selectieVlak
            objectName: "bureaubladSelectie"
            property point begin: Qt.point(0, 0)
            property var eerder: []          // what was selected before (kept with Ctrl or Shift, back on Esc)
            property bool bezig: false       // the rectangle is being drawn
            property bool gesleept: false    // this press became a rectangle (its release is no click)
            property bool afgebroken: false  // cancelled with Esc: the rest of this drag does nothing
            visible: bezig && width > 0 && height > 0
            z: 5
            readonly property color accent: bureaublad.r.o ? bureaublad.r.o.accent : "#DE2F3E"
            color: Qt.rgba(accent.r, accent.g, accent.b, 0.22)
            border.width: 1
            border.color: accent
        }

        // De cel waar het naartoe gaat: een zacht vlak, of de map waar het in gaat (in de accentkleur).
        Rectangle {
            id: doelVlak
            objectName: "bureaubladDoel"
            readonly property string wie: pictogrammen.doelCel ? (bureaublad.bezetting[pictogrammen.doelCel[0] + "," + pictogrammen.doelCel[1]] || "") : ""
            readonly property bool inMap: wie !== "" && wie !== pictogrammen.sleept && bureaublad.info[wie] !== undefined
                                          && bureaublad.info[wie].map
            readonly property var cel: pictogrammen.doelCel ?? neerzetten.celHier
            visible: (pictogrammen.sleept !== "" || neerzetten.containsDrag) && cel !== null
                     && (wie === "" || inMap || neerzetten.containsDrag)
            x: cel ? bureaublad.rand + cel[0] * bureaublad.celB : 0
            y: cel ? bureaublad.bovenRand + cel[1] * bureaublad.celH : 0
            width: bureaublad.tileW; height: bureaublad.tileH
            radius: 8
            color: inMap ? Qt.rgba(0.87, 0.18, 0.24, 0.35) : Qt.rgba(1, 1, 1, 0.14)
            border.width: 1
            border.color: inMap ? Qt.rgba(0.87, 0.18, 0.24, 0.9) : Qt.rgba(1, 1, 1, 0.45)
        }

        Repeater {
            id: lijst
            model: bureaublad.bestanden
            delegate: Item {
                id: pictogram
                required property int index
                required property string fileName
                required property string filePath
                required property string title
                required property string icon
                required property string mark
                required property string target
                objectName: "pictogram:" + fileName
                readonly property var plek: bureaublad.indeling[fileName] || [0, 0]
                x: bureaublad.rand + plek[0] * bureaublad.celB
                y: bureaublad.bovenRand + plek[1] * bureaublad.celH
                width: bureaublad.tileW
                height: bureaublad.tileH
                readonly property bool cut: bureaublad.r.pasteFiles.indexOf(filePath) >= 0 && fileClipboard.cut
                opacity: pictogrammen.sleept !== "" && pictogram.gekozen ? 0.4 : cut ? 0.5 : 1
                readonly property bool gekozen: pictogrammen.selectie.indexOf(fileName) >= 0
                // In a contrast theme a name lies on the colour of the theme and not on the wallpaper, and a chosen icon is as solid
                // as a chosen row.
                readonly property var theme: bureaublad.r.o ? bureaublad.r.o.ck : null
                // The one the keyboard is at. It has the focus, so a screen reader says its name.
                readonly property bool huidig: pictogrammen.gekozen === fileName
                onHuidigChanged: if (huidig) focus = true
                Component.onCompleted: if (huidig) focus = true
                readonly property string naam: bureaublad.shownName(fileName, title)
                readonly property string markWords: bureaublad.markWords(mark, target)
                // Those words below it, when you point at it.
                readonly property string tooltip: muis.containsMouse && !muis.pressed ? markWords : ""
                onTooltipChanged: bureaublad.r.uitlegBij(tooltip, x + width / 2, bureaublad.screen, pictogram, y + height)
                Component.onDestruction: if (tooltip !== "") bureaublad.r.uitlegBij("", 0, null, pictogram)
                Accessible.role: Accessible.ListItem
                Accessible.name: naam
                Accessible.description: markWords
                Accessible.focusable: true
                Accessible.selectable: true
                Accessible.selected: gekozen

                Rectangle {
                    anchors.fill: parent
                    radius: 8
                    color: pictogram.gekozen ? (pictogram.theme?.knopHoofd ?? Qt.rgba(0.87, 0.18, 0.24, 0.35))
                           : (muis.containsMouse && pictogrammen.sleept === "" ? Qt.rgba(1, 1, 1, 0.18) : "transparent")
                }
                Rectangle {   // the focus ring: white with a dark edge, for a light and a dark background
                    objectName: "bureaubladRing"
                    visible: pictogram.huidig && pictogrammen.toetsen && pictogrammen.activeFocus
                    anchors { fill: parent; margins: -2 }
                    radius: 10
                    color: "transparent"
                    border { width: 2; color: Qt.rgba(0, 0, 0, 0.7) }
                    Rectangle {
                        anchors { fill: parent; margins: 2 }
                        radius: 8
                        color: "transparent"
                        border { width: 2; color: "white" }
                    }
                }
                Image {
                    id: plaatje
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 6
                    width: bureaublad.iconSize; height: bureaublad.iconSize
                    sourceSize.width: 2 * width; sourceSize.height: 2 * width
                    source: "image://icon/" + encodeURIComponent(pictogram.icon)
                }
                Rectangle {   // the sign: a round badge on the bottom right, as in Files
                    objectName: "bureaubladTeken"
                    readonly property color signColour: pictogram.mark === "silent" ? (bureaublad.r.o ? bureaublad.r.o.fout : "#C8213A")
                                                                                    : (bureaublad.r.o ? bureaublad.r.o.letOp : "#8F5600")
                    visible: pictogram.mark !== ""
                    anchors { right: plaatje.right; bottom: plaatje.bottom; margins: -4 }
                    width: 22; height: 22
                    radius: 11
                    color: bureaublad.r.o ? bureaublad.r.o.vlak : "white"
                    border { width: 1; color: bureaublad.r.o ? bureaublad.r.o.randSterk : "#8F8888" }
                    Image {
                        anchors.centerIn: parent
                        width: 15; height: 15
                        sourceSize.width: 30; sourceSize.height: 30
                        source: ({ silent: "image://icon/dialog-close?fill=", nowhere: "image://icon/remove-link?fill=" })[pictogram.mark]
                                    ?.concat(String(parent.signColour).substring(1)) ?? ""
                    }
                }
                Rectangle {
                    visible: pictogram.theme !== null && !pictogram.gekozen
                    anchors.centerIn: naamTekst
                    width: Math.min(naamTekst.width, naamTekst.contentWidth + 8); height: naamTekst.height + 2
                    radius: 4
                    color: pictogram.theme?.achter ?? "transparent"
                }
                Text {
                    id: naamTekst
                    anchors.top: plaatje.bottom
                    anchors.topMargin: 4
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width - 8
                    horizontalAlignment: Text.AlignHCenter
                    text: pictogram.naam
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: (pictogram.gekozen ? pictogram.theme?.accentTekst : pictogram.theme?.tekst) ?? "white"
                    style: pictogram.theme ? Text.Normal : Text.Outline
                    styleColor: Qt.rgba(0, 0, 0, 0.55)
                    font.pixelSize: Math.round(12 * bureaublad.r.schaal)
                }
                MouseArea {
                    id: muis
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    property point begin: Qt.point(0, 0)
                    property bool bezig: false     // je sleept (verder dan een klein stukje bewogen)
                    onPressed: mouse => {
                        pictogrammen.klik()
                        begin = Qt.point(mouse.x, mouse.y)
                        bezig = false
                        // Like Windows: pressing an icon that is not selected selects it (Shift adds it); Ctrl
                        // toggles on the click instead, and a selected icon keeps the selection, so you can drag
                        // them all.
                        if (!pictogram.gekozen && !(mouse.modifiers & Qt.ControlModifier))
                            bureaublad.kies(pictogram.fileName, mouse.modifiers)
                    }
                    onPositionChanged: mouse => {
                        if (!pressed || !(pressedButtons & Qt.LeftButton))
                            return
                        if (!bezig && Math.abs(mouse.x - begin.x) + Math.abs(mouse.y - begin.y) < Qt.styleHints.startDragDistance)
                            return
                        if (!bezig) {
                            bezig = true
                            if (!pictogram.gekozen)
                                bureaublad.kies(pictogram.fileName, Qt.ShiftModifier)
                            pictogrammen.gekozen = pictogram.fileName
                            pictogrammen.sleept = pictogram.fileName
                            sleepBeeld.icoon = plaatje.source
                            sleepBeeld.naam = pictogram.naam
                            sleepBeeld.aantal = pictogrammen.selectie.length
                        }
                        const p = mapToItem(pictogrammen, mouse.x, mouse.y)
                        sleepBeeld.x = p.x - begin.x
                        sleepBeeld.y = p.y - begin.y
                        pictogrammen.doelCel = bureaublad.celOp(sleepBeeld.x + pictogram.width / 2, sleepBeeld.y + pictogram.height / 2)
                    }
                    onReleased: mouse => {
                        if (!bezig)
                            return
                        const p = mapToItem(pictogrammen, mouse.x, mouse.y)
                        pictogrammen.sleept = ""
                        pictogrammen.doelCel = null
                        if (pictogrammen.selectie.length > 1)
                            bureaublad.laatLosMeer(pictogrammen.selectie, pictogram.fileName,
                                                   p.x - begin.x + pictogram.width / 2, p.y - begin.y + pictogram.height / 2)
                        else
                            bureaublad.laatLos(pictogram.fileName, p.x - begin.x + pictogram.width / 2,
                                               p.y - begin.y + pictogram.height / 2)
                    }
                    onCanceled: {
                        bezig = false
                        pictogrammen.sleept = ""
                        pictogrammen.doelCel = null
                    }
                    onClicked: mouse => {
                        if (bezig) {
                            bezig = false
                            return
                        }
                        if (mouse.button === Qt.RightButton) {
                            // A right click on one of several selected icons: the menu for all of them.
                            if (!pictogram.gekozen)
                                bureaublad.kies(pictogram.fileName, Qt.NoModifier)
                            bureaublad.toonMenu(pictogram.x + mouse.x, pictogram.y + mouse.y)
                            return
                        }
                        // Ctrl toggles this one; a plain click on one of several selected selects only it.
                        if (mouse.modifiers & Qt.ControlModifier)
                            bureaublad.kies(pictogram.fileName, Qt.ControlModifier)
                        else if (!(mouse.modifiers & Qt.ShiftModifier)) {
                            bureaublad.kies(pictogram.fileName, Qt.NoModifier)
                            // Settings > Accessibility > Mouse, "Double-click to open" off: one click opens, as in Files.
                            if (bureaublad.enkeleKlik)
                                bureaublad.r.openBestand(pictogram.filePath)
                        }
                    }
                    onDoubleClicked: {
                        if (!bureaublad.enkeleKlik)
                            bureaublad.r.openBestand(pictogram.filePath)
                    }
                }
            }
        }

        // Wat je sleept: een doorschijnend pictogram dat met de muis meegaat.
        Item {
            id: sleepBeeld
            objectName: "bureaubladSleepbeeld"
            visible: pictogrammen.sleept !== ""
            width: bureaublad.tileW; height: bureaublad.tileH
            z: 10
            opacity: 0.85
            property url icoon
            property string naam: ""
            property int aantal: 1           // how many icons are dragged along (a badge with the number when more)
            Image {
                id: sleepPlaatje
                anchors.horizontalCenter: parent.horizontalCenter
                y: 6
                width: 48; height: 48
                sourceSize.width: 96; sourceSize.height: 96
                source: sleepBeeld.visible ? sleepBeeld.icoon : ""
            }
            Text {
                anchors.top: sleepPlaatje.bottom
                anchors.topMargin: 4
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width - 8
                horizontalAlignment: Text.AlignHCenter
                text: sleepBeeld.naam
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                color: "white"
                style: Text.Outline
                styleColor: Qt.rgba(0, 0, 0, 0.55)
                font.pixelSize: Math.round(12 * bureaublad.r.schaal)
            }
            Rectangle {
                objectName: "bureaubladSleepAantal"
                visible: sleepBeeld.aantal > 1
                x: sleepPlaatje.x + sleepPlaatje.width - width / 2
                y: sleepPlaatje.y - height / 3
                width: Math.max(height, aantalTekst.implicitWidth + 10)
                height: Math.round(20 * bureaublad.r.schaal)
                radius: height / 2
                color: bureaublad.r.o ? bureaublad.r.o.accent : "#DE2F3E"
                Text {
                    id: aantalTekst
                    anchors.centerIn: parent
                    text: sleepBeeld.aantal
                    textFormat: Text.PlainText
                    color: bureaublad.r.o ? bureaublad.r.o.accentTekst : "white"
                    font.pixelSize: Math.round(12 * bureaublad.r.schaal)
                    font.bold: true
                }
            }
        }
    }
}
