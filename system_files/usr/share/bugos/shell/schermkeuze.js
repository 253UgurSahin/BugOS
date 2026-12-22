// schermkeuze.js - de rekenregels achter Win+P (SchermKeuze.qml): 'kscreen-doctor -j' lezen, zien hoe de schermen nu
// staan, en de stappen voor kscreen-doctor maken.
//
// Dezelfde regels als Instellingen > Scherm (system_files/usr/lib/bugos/python/bugos_config_scherm.py:
// lees_beeldschermen, schermnummers, schermstand, _with_all_on, _aanzet_stand, _logische_maat, stappen_uitbreiden,
// stappen_kopie, stappen_alleen) en bugos_screen_order.py. Zo doen Win+P en Instellingen precies hetzelfde, en geldt wat
// daar getest en in de VM nagekeken is (kscreen-doctor 6.8: output.<naam>.enable|disable|priority.<n>|mode.<id>|
// position.<x>,<y>|mirror.<naam|none>) hier ook. Verander je daar iets, verander het dan hier ook (tools/test_shell.py
// vergelijkt een paar gevallen).
//
// Geen Qt-dingen hierin (.pragma library): tools/test_shell.py laadt dit bestand ook los in een QJSEngine.
.pragma library

// kscreen-doctor splitst op '.', dus een punt kan niet in de naam van een scherm; en nooit iets dat op een optie lijkt.
var NAAM = /^(?!-)[A-Za-z0-9_-]+$/
// Elke stap die Win+P mag maken (een strengere versie van _STAP in bugos_config_scherm.py: alleen wat hier nodig is).
var STAP = /^output\.(?!-)[A-Za-z0-9_-]+\.(enable|disable|priority\.\d{1,3}|mode\.\d{1,5}|position\.-?\d{1,5},-?\d{1,5}|mirror\.(?!-)[A-Za-z0-9_-]+)$/
var GEKANTELD = [2, 8, 32, 128]   // op zijn kant gedraaid: breedte en hoogte wisselen

function getal(w, standaard) {
    var n = parseInt(w, 10)
    return isNaN(n) ? (standaard || 0) : n
}

// Afronden zoals Python (round half to even), anders kwam een plek hier soms één beeldpunt anders uit dan in
// Instellingen (1365 / 2 = 682.5: Python 682, Math.round 683).
function rond(x) {
    var f = Math.floor(x)
    var d = x - f
    if (d > 0.5)
        return f + 1
    if (d < 0.5)
        return f
    return f % 2 === 0 ? f : f + 1
}

// 'kscreen-doctor -j' -> de aangesloten schermen: eerst die aan staan (van links naar rechts), dan de rest (op naam).
// Elk scherm: {id, naam, soort ('ingebouwd' | 'hdmi' | 'anders'), aan, hoofd, standId, standen [{id, breed, hoog, hz}],
// voorkeurId, draai, schaal, x, y, breed, hoog, kopieVan, number}. Onleesbaar: een lege lijst.
function leesSchermen(tekst) {
    var data
    try {
        data = JSON.parse(tekst || "{}")
    } catch (e) {
        return []
    }
    if (!data || typeof data !== "object" || !Array.isArray(data.outputs))
        return []
    var lijst = []
    for (var i = 0; i < data.outputs.length; ++i) {
        var o = data.outputs[i]
        // Zoals Python: o.get("connected", True). Ontbreekt 'connected', dan telt het scherm mee.
        if (!o || typeof o !== "object" || !o.name || ("connected" in o && !o.connected))
            continue
        var standen = []
        var modes = Array.isArray(o.modes) ? o.modes : []
        for (var j = 0; j < modes.length; ++j) {
            var m = modes[j]
            if (!m || !/^\d+$/.test(String(m.id)))
                continue
            var maat = m.size || {}
            var b = getal(maat.width), h = getal(maat.height)
            var hz = parseFloat(m.refreshRate)
            if (b > 0 && h > 0)
                standen.push({ id: String(m.id), breed: b, hoog: h, hz: isNaN(hz) ? 0 : hz })
        }
        var voorkeur = (Array.isArray(o.preferredModes) ? o.preferredModes : [])
            .map(function (p) { return String(p) }).filter(function (p) { return /^\d+$/.test(p) })
        var naam = String(o.name)
        var soort = "anders"
        if (o.type === 7 || /^(eDP|LVDS|DSI)/.test(naam))
            soort = "ingebouwd"
        else if (o.type === 6 || /^HDMI/.test(naam))
            soort = "hdmi"
        var schaal = parseFloat(o.scale)
        schaal = isNaN(schaal) || schaal <= 0 ? 1.0 : Math.round(schaal * 10000) / 10000
        var standId = o.currentModeId ? String(o.currentModeId) : ""
        var pos = o.pos || {}, grootte = o.size || {}
        lijst.push({
            id: getal(o.id), naam: naam, soort: soort, aan: !!o.enabled,
            hoofd: false, standId: standId, standen: standen, number: screenNumber(o),
            voorkeurId: voorkeur.length > 0 ? voorkeur[0] : standId, draai: getal(o.rotation, 1) || 1,
            schaal: schaal, x: getal(pos.x), y: getal(pos.y), breed: getal(grootte.width), hoog: getal(grootte.height),
            kopieVan: getal(o.replicationSource)
        })
    }
    var aan = lijst.filter(function (s) { return s.aan })
        .sort(function (a, b) { return a.x - b.x || a.y - b.y })
    var uit = lijst.filter(function (s) { return !s.aan })
        .sort(function (a, b) { return a.naam < b.naam ? -1 : a.naam > b.naam ? 1 : 0 })
    if (aan.length > 0)
        withAllOn(aan)[0].hoofd = true
    return aan.concat(uit)
}

// The number of a screen from 'kscreen-doctor -j'. The lowest one is the main screen: KWin counts from 0 until the screens
// are changed for the first time, and from 1 after that. Without a number: last (bugos_screen_order.py).
function screenNumber(o) {
    var n = parseInt(o.priority, 10)
    return isNaN(n) || n < 0 ? 4294967296 : n
}

// Every screen, the main one first: the order that KWin has with all of them on. After a change only the screens that are
// on are numbered again: with the same number, the one that is off was first ('Only screen 2').
function withAllOn(lijst) {
    return lijst.slice().sort(function (a, b) {
        return a.number - b.number || (a.aan ? 1 : 0) - (b.aan ? 1 : 0) || lijst.indexOf(a) - lijst.indexOf(b)
    })
}

// The steps that give the screens this order, the main one first; isOn(screen) says which ones are on after the change.
// One after the other to the end: bugos_screen_order.py says why '.primary' or 1, 2, 3 is not enough.
function orderSteps(schermen, isOn) {
    return schermen.map(function (s, i) { return "output." + s.naam + ".priority." + (isOn(s) ? 100 : i + 1) })
}

function everyScreen() {
    return true
}

// Het nummer dat je ziet ('Alleen scherm 1'): vast per scherm, het ingebouwde eerst, dan op aansluiting. Niet op plek:
// anders werd de tv na 'Alleen scherm 2' ineens scherm 1 (zoals schermnummers in Instellingen).
function opNummer(lijst) {
    return lijst.slice().sort(function (a, b) {
        var ia = a.soort === "ingebouwd" ? 0 : 1, ib = b.soort === "ingebouwd" ? 0 : 1
        return ia - ib || (a.naam < b.naam ? -1 : a.naam > b.naam ? 1 : 0)
    })
}

// 'uitbreiden', 'kopie' (hetzelfde beeld) of 'alleen:<naam>' (zoals schermstand in Instellingen).
function stand(lijst) {
    var aan = lijst.filter(function (s) { return s.aan })
    if (aan.length === 1 && lijst.length > 1)
        return "alleen:" + aan[0].naam
    if (aan.some(function (s) { return s.kopieVan }))
        return "kopie"
    return "uitbreiden"
}

// De tegel die nu geldt: 'eerste', 'kopie', 'uitbreiden', 'tweede', of '' (één scherm, of iets wat Win+P niet kent).
function huidigeTegel(lijst) {
    if (!lijst || lijst.length < 2)
        return ""
    var eerste = opNummer(lijst)[0]
    var st = stand(lijst)
    if (st === "kopie")
        return "kopie"
    var aan = lijst.filter(function (s) { return s.aan })
    if (aan.length === 1 && aan[0].naam === eerste.naam)
        return "eerste"
    if (!eerste.aan && aan.length >= 1 && aan.length === lijst.length - 1)
        return "tweede"
    if (st === "uitbreiden" && aan.length === lijst.length)
        return "uitbreiden"
    return ""
}

function standVan(s, id) {
    for (var i = 0; i < s.standen.length; ++i) {
        if (s.standen[i].id === id)
            return s.standen[i]
    }
    return null
}

// De stand voor een scherm dat aan gaat: die van nu als die bestaat, anders de aanbevolen, anders de grootste.
function aanzetStand(s) {
    var kandidaten = [s.standId, s.voorkeurId]
    for (var i = 0; i < kandidaten.length; ++i) {
        if (kandidaten[i] && standVan(s, kandidaten[i]))
            return kandidaten[i]
    }
    var beste = null
    for (var j = 0; j < s.standen.length; ++j) {
        var m = s.standen[j]
        if (!beste || m.breed * m.hoog > beste.breed * beste.hoog
                || (m.breed * m.hoog === beste.breed * beste.hoog && m.hz > beste.hz))
            beste = m
    }
    return beste ? beste.id : ""
}

// Hoe groot het scherm is in logische punten [breed, hoog]; standId leeg: zoals het nu is (of, als het uit staat,
// met de stand waarmee het aan zou gaan). null: onbekend.
function logischeMaat(s, standId) {
    if (!standId && s.aan && s.breed > 0 && s.hoog > 0)
        return [rond(s.breed / s.schaal), rond(s.hoog / s.schaal)]
    var st = standVan(s, standId || aanzetStand(s))
    if (!st)
        return null
    var gekanteld = GEKANTELD.indexOf(s.draai) >= 0
    var b = gekanteld ? st.hoog : st.breed, h = gekanteld ? st.breed : st.hoog
    return [rond(b / s.schaal), rond(h / s.schaal)]
}

function overlappen(rechthoeken) {
    for (var i = 0; i < rechthoeken.length; ++i) {
        for (var j = i + 1; j < rechthoeken.length; ++j) {
            var a = rechthoeken[i], b = rechthoeken[j]
            if (a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3])
                return true
        }
    }
    return false
}

// Elk scherm aan, niets nadoen. Lagen ze over elkaar (of stond er een uit, of deed er een na), dan naast elkaar: het
// hoofdscherm links, de rest rechts ervan (stappen_uitbreiden).
function stappenUitbreiden(lijst) {
    return sideBySide(lijst, withAllOn(lijst)[0], false).concat(orderSteps(withAllOn(lijst), everyScreen))
}

// Deze schermen aan en naast elkaar, 'links' helemaal links. herschik: altijd opnieuw naast elkaar zetten (Win+P 'tweede'
// bij drie schermen: scherm 1 gaat uit, en de rest moet dan bij 0,0 beginnen in plaats van rechts van het gat dat scherm 1
// achterlaat).
function sideBySide(lijst, links, herschik) {
    var stappen = [], maten = {}, opnieuw = herschik
    for (var i = 0; i < lijst.length; ++i) {
        var s = lijst[i]
        stappen.push("output." + s.naam + ".enable", "output." + s.naam + ".mirror.none")
        if (!s.aan) {
            opnieuw = true
            var sid = aanzetStand(s)
            if (sid)
                stappen.push("output." + s.naam + ".mode." + sid)
            maten[s.naam] = sid ? logischeMaat(s, sid) : null
        } else {
            maten[s.naam] = logischeMaat(s, "")
            opnieuw = opnieuw || !!s.kopieVan
        }
    }
    if (!opnieuw) {
        var rechthoeken = []
        for (var j = 0; j < lijst.length; ++j) {
            var m = maten[lijst[j].naam]
            if (m)
                rechthoeken.push([lijst[j].x, lijst[j].y, m[0], m[1]])
        }
        opnieuw = overlappen(rechthoeken)
    }
    if (opnieuw) {
        var volgorde = [links].concat(lijst.filter(function (x) { return x !== links }))
        var x = 0
        for (var k = 0; k < volgorde.length; ++k) {
            var maat = maten[volgorde[k].naam]
            if (!maat)
                continue   // geen stand bekend: aanzetten zonder plek
            stappen.push("output." + volgorde[k].naam + ".position." + x + ",0")
            x += maat[0]
        }
    }
    return stappen
}

// Overal hetzelfde beeld: elk scherm doet het hoofdscherm na (stappen_kopie).
function stappenKopie(lijst) {
    var h = withAllOn(lijst)[0]
    var stappen = []
    for (var i = 0; i < lijst.length; ++i) {
        var s = lijst[i]
        stappen.push("output." + s.naam + ".enable")
        if (!s.aan && aanzetStand(s))
            stappen.push("output." + s.naam + ".mode." + aanzetStand(s))
        stappen.push("output." + s.naam + ".mirror." + (s === h ? "none" : h.naam))
    }
    return stappen.concat(orderSteps(withAllOn(lijst), everyScreen))
}

// Alleen dit scherm aan (de rest uit). Het hoofdscherm van daarvoor is dat weer zodra het aan gaat (stappen_alleen).
function stappenAlleen(lijst, naam) {
    var s = null
    for (var i = 0; i < lijst.length; ++i) {
        if (lijst[i].naam === naam)
            s = lijst[i]
    }
    if (!s)
        return []
    var stappen = ["output." + naam + ".enable"]
    if (!s.aan && aanzetStand(s))
        stappen.push("output." + naam + ".mode." + aanzetStand(s))
    stappen.push("output." + naam + ".mirror.none", "output." + naam + ".position.0,0")
    for (var j = 0; j < lijst.length; ++j) {
        if (lijst[j].naam !== naam)
            stappen.push("output." + lijst[j].naam + ".disable")
    }
    return stappen.concat(orderSteps(withAllOn(lijst), function (x) { return x === s }))
}

// De stappen voor een tegel. Bij drie of meer schermen is 'tweede': alle andere schermen aan (naast elkaar), scherm 1
// uit, zoals 'Alleen tweede scherm' in Windows.
function stappenVoor(tegel, lijst) {
    if (!lijst || lijst.length < 2)
        return []
    var volgorde = opNummer(lijst)
    var eerste = volgorde[0]
    if (tegel === "eerste")
        return stappenAlleen(lijst, eerste.naam)
    if (tegel === "kopie")
        return stappenKopie(lijst)
    if (tegel === "uitbreiden")
        return stappenUitbreiden(lijst)
    if (tegel === "tweede") {
        if (lijst.length === 2)
            return stappenAlleen(lijst, volgorde[1].naam)
        // The main screen stays the main one if it stays on; if it is screen 1, screen 2 takes over until it is on again.
        // The main one comes on the left.
        var order = withAllOn(lijst)
        var links = order[0] === eerste ? volgorde[1] : order[0]
        var anderen = [links].concat(lijst.filter(function (s) { return s !== eerste && s !== links }))
        if (order[0] === eerste)
            order = [eerste].concat(anderen)
        return sideBySide(anderen, links, true).concat(["output." + eerste.naam + ".disable"],
                                                       orderSteps(order, function (s) { return s !== eerste }))
    }
    return []
}

// Mag kscreen-doctor deze stappen krijgen? Alleen stappen uit de lijst hierboven, en minstens één. (Niet met
// Array.isArray: een lijst die van C++ of Python komt, is in JS soms een 'lijstachtig' ding en geen echte Array.)
function geldigeStappen(stappen) {
    if (!stappen || typeof stappen.length !== "number" || stappen.length === 0)
        return false
    for (var i = 0; i < stappen.length; ++i) {
        if (typeof stappen[i] !== "string" || !STAP.test(stappen[i]))
            return false
    }
    return true
}

// Zegt kscreen-doctor dat het misging? Het geeft ALTIJD code 0, ook als het niet lukte ('applying config failed!',
// 'Output with name ... not found.'): daarom lezen we wat het zegt.
function misgegaan(code, uitvoer) {
    var t = String(uitvoer || "").toLowerCase()
    return code !== 0 || t.indexOf("failed") >= 0 || t.indexOf("not found") >= 0 || t.indexOf("unable to") >= 0
}
