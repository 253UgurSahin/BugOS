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
//   rechtermuisknop op een pictogram: Openen, Openen in quarantaine (een programma), Tonen in Bestanden, Weggooien
//   rechtermuisknop op het bureaublad: Achtergrond wijzigen, Beeldscherm, Pictogrammen op volgorde, Bureaubladmap
//
// De plekken staan in ~/.config/bugos/bureaublad-plekken: {"naam": [kolom, rij]}. Een nieuw bestand (of een plek die
// na een kleiner scherm buiten beeld valt) komt op de eerste vrije plek, van linksboven naar beneden.
import QtQuick
import QtQuick.Window
import Qt.labs.folderlistmodel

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
    color: r.o ? r.o.achter : (r.donker ? "#0B0B0D" : "#F6F5F5")

    // ------------------------------------------------------------------------------------- het raster
    readonly property int rand: 12
    readonly property int celB: 100
    readonly property int celH: 104
    readonly property int kolommen: Math.max(1, Math.floor((width - 2 * rand) / celB))
    readonly property int rijen: Math.max(1, Math.floor((height - r.paneelRuimte - 2 * rand) / celH))
    // Where the first row starts: below the taskbar when it is at the top of the screen.
    readonly property int bovenRand: rand + (r.paneelBoven ? r.paneelRuimte : 0)

    property var plekken: ({})      // bewaard: naam -> [kolom, rij]
    property var indeling: ({})     // waar elk pictogram nu staat: naam -> [kolom, rij]
    property var bezetting: ({})    // "kolom,rij" -> naam
    property var info: ({})         // naam -> { pad, map }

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

    // Wie staat waar: eerst de bewaarde plekken (die nog in beeld vallen en vrij zijn), dan de rest op de eerste vrije
    // plek, van boven naar beneden en dan de volgende kolom (zoals Windows).
    function herindelen() {
        const namen = [], nieuwInfo = {}
        for (let i = 0; i < bestanden.count; i++) {
            const naam = bestanden.get(i, "fileName")
            namen.push(naam)
            nieuwInfo[naam] = { pad: bestanden.get(i, "filePath"), map: bestanden.get(i, "fileIsDir") === true }
        }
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
    property bool herindelenGevraagd: false
    function vraagHerindelen() {
        if (!herindelenGevraagd) {
            herindelenGevraagd = true
            Qt.callLater(() => { herindelenGevraagd = false; herindelen() })
        }
    }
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
    // The icons that the rectangle (in the window) touches.
    function pictogrammenIn(rx, ry, rw, rh) {
        const uit = []
        for (const n in indeling) {
            const x = rand + indeling[n][0] * celB, y = bovenRand + indeling[n][1] * celH
            if (x < rx + rw && rx < x + 96 && y < ry + rh && ry < y + 100)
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
            if (!bureaublad.hoofd || (sleutel !== "bureaublad-neerzetten" && sleutel !== "bureaublad-slepen"))
                return
            let uit = { kop: r.tr("Kopiëren of verplaatsen lukte niet", "Could not copy or move"),
                        tekst: r.tr("Er ging iets mis.", "Something went wrong.") }
            try {
                uit = JSON.parse(uitvoer)
            } catch (e) {
                console.warn("BugOS-schil: slepen op het bureaublad:", e)
            }
            if (sleutel === "bureaublad-neerzetten")
                bureaublad.plaatsNieuwe(uit.nieuw || [])
            for (const f of uit.fouten || [])
                console.warn("BugOS-schil: niet gelukt:", f.pad, f.reden)
            if (uit.kop)
                meldingen.eigenMelding(uit.kop, uit.tekst || "", "bugos-files")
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
        source: bureaublad.r.achtergrondBeeld !== "" ? "file://" + bureaublad.r.achtergrondBeeld : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        sourceSize.width: bureaublad.width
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
            pictogrammen.forceActiveFocus()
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

    FolderListModel {
        id: bestanden
        folder: bureaublad.hoofd && instellingen.bureaubladMap !== "" ? "file://" + instellingen.bureaubladMap : ""
        showDirsFirst: true
        showHidden: false
        sortField: FolderListModel.Name
        onCountChanged: bureaublad.vraagHerindelen()
        onStatusChanged: bureaublad.vraagHerindelen()
        onRowsInserted: bureaublad.vraagHerindelen()
        onRowsRemoved: bureaublad.vraagHerindelen()
        onModelReset: bureaublad.vraagHerindelen()
        onDataChanged: bureaublad.vraagHerindelen()   // een andere naam op dezelfde plek in de lijst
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

    Item {
        id: pictogrammen
        objectName: "bureaubladPictogrammen"
        visible: bureaublad.hoofd
        anchors.fill: parent
        readonly property int count: lijst.count
        property string gekozen: ""      // de naam van het gekozen pictogram (the last one clicked)
        property var selectie: []        // the selected icons (file names)
        property string sleept: ""       // de naam van het pictogram dat je nu sleept
        property var doelCel: null       // de cel onder het pictogram dat je sleept
        // The keyboard (the desktop takes it when you click it, like Windows): Esc cancels a selection rectangle,
        // Ctrl+A selects every icon.
        focus: true
        Keys.onEscapePressed: event => { event.accepted = bureaublad.stopSelectie() }
        Keys.onPressed: event => {
            if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) {
                bureaublad.kiesAlles()
                event.accepted = true
            }
        }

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
            width: 96; height: 100
            radius: 8
            color: inMap ? Qt.rgba(0.87, 0.18, 0.24, 0.35) : Qt.rgba(1, 1, 1, 0.14)
            border.width: 1
            border.color: inMap ? Qt.rgba(0.87, 0.18, 0.24, 0.9) : Qt.rgba(1, 1, 1, 0.45)
        }

        Repeater {
            id: lijst
            model: bestanden
            delegate: Item {
                id: pictogram
                required property int index
                required property string fileName
                required property string filePath
                required property bool fileIsDir
                objectName: "pictogram:" + fileName
                readonly property var plek: bureaublad.indeling[fileName] || [0, 0]
                x: bureaublad.rand + plek[0] * bureaublad.celB
                y: bureaublad.bovenRand + plek[1] * bureaublad.celH
                width: 96
                height: 100
                opacity: pictogrammen.sleept !== "" && pictogram.gekozen ? 0.4 : 1
                readonly property bool gekozen: pictogrammen.selectie.indexOf(fileName) >= 0
                // A launcher (.desktop) shows its own name, like KDE's desktop does; without one, the file name. A character
                // that turns the rest of a name around is shown as a mark (visible_name in bugos_base.py).
                readonly property string naam: (fileName.endsWith(".desktop")
                                                ? (instellingen.desktopNaam(filePath) || fileName.slice(0, -8)) : fileName)
                                               .replace(/[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]/g, "\ufffd")
                Accessible.role: Accessible.ListItem
                Accessible.name: naam

                Rectangle {
                    anchors.fill: parent
                    radius: 8
                    color: pictogram.gekozen ? Qt.rgba(0.87, 0.18, 0.24, 0.35)
                                             : (muis.containsMouse && pictogrammen.sleept === "" ? Qt.rgba(1, 1, 1, 0.18) : "transparent")
                }
                Image {
                    id: plaatje
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 6
                    width: 48; height: 48
                    sourceSize.width: 96; sourceSize.height: 96
                    source: "image://icon/bestand:" + pictogram.filePath
                }
                Text {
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
                    color: "white"
                    style: Text.Outline
                    styleColor: Qt.rgba(0, 0, 0, 0.55)
                    font.pixelSize: 12
                }
                MouseArea {
                    id: muis
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    property point begin: Qt.point(0, 0)
                    property bool bezig: false     // je sleept (verder dan een klein stukje bewogen)
                    onPressed: mouse => {
                        pictogrammen.forceActiveFocus()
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
                        pictogrammen.doelCel = bureaublad.celOp(sleepBeeld.x + 48, sleepBeeld.y + 50)
                    }
                    onReleased: mouse => {
                        if (!bezig)
                            return
                        const p = mapToItem(pictogrammen, mouse.x, mouse.y)
                        pictogrammen.sleept = ""
                        pictogrammen.doelCel = null
                        if (pictogrammen.selectie.length > 1)
                            bureaublad.laatLosMeer(pictogrammen.selectie, pictogram.fileName,
                                                   p.x - begin.x + 48, p.y - begin.y + 50)
                        else
                            bureaublad.laatLos(pictogram.fileName, p.x - begin.x + 48, p.y - begin.y + 50)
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
                            const paden = pictogrammen.selectie.map(n => bureaublad.info[n] ? bureaublad.info[n].pad : "")
                                                               .filter(p => p !== "")
                            if (paden.length > 1)
                                bureaublad.r.bureaubladMenuMeer(bureaublad.screen, pictogram.x + mouse.x,
                                                                pictogram.y + mouse.y, paden)
                            else
                                bureaublad.r.bureaubladMenu(bureaublad.screen, pictogram.x + mouse.x,
                                                            pictogram.y + mouse.y, pictogram.filePath)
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
            width: 96; height: 100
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
                font.pixelSize: 12
            }
            Rectangle {
                objectName: "bureaubladSleepAantal"
                visible: sleepBeeld.aantal > 1
                x: sleepPlaatje.x + sleepPlaatje.width - width / 2
                y: sleepPlaatje.y - height / 3
                width: Math.max(20, aantalTekst.implicitWidth + 10)
                height: 20
                radius: 10
                color: bureaublad.r.o ? bureaublad.r.o.accent : "#DE2F3E"
                Text {
                    id: aantalTekst
                    anchors.centerIn: parent
                    text: sleepBeeld.aantal
                    color: "white"
                    font.pixelSize: 11
                    font.bold: true
                }
            }
        }
    }
}
