// BugOS startmenu - het menu zelf.
//
// Step 6 of the redesign: a search field on top, then your pinned apps and
// "Recommended" (recently opened files) in two columns. "All apps" shows
// everything by topic. At the bottom: you, Lock, and one power button with
// a small menu (Log out, Restart, Shut down).
//
// Dit bestand gebruikt alleen gewone QtQuick, zodat het ook buiten Plasma
// getest kan worden. main.qml koppelt het aan de taakbalk.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: menu
    // 'Grote letters' (KDE: 10 punten gewoon, 12 groot): de letters hier groeien mee (U067).
    // In Plasma zet main.qml dit via Kirigami.Theme (dat verandert meteen mee, Qt.application.font niet) (U084).
    property real schaal: Qt.application.font.pointSize > 0
        ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1

    // Gegevens van bugos-start-data (apps, favorieten, recent, gebruiker).
    property var gegevens: ({ apps: [], favorieten: [], recent: [], gebruiker: { naam: "" }, taakbalk_kan: false })
    property bool nederlands: true
    // Hoe een pictogram getekend wordt (in Plasma: Kirigami.Icon).
    property Component icoonTekenaar: Image {
        property string naam: ""
        // A line icon (search, lock, power, pin...) and an app icon (BugOS app icons are line drawings without a tile):
        // its lines in the menu's text colour, so light on dark (bugos-shell, Pictogram in main.cpp). Only pixels in
        // the ink colour change; a red accent and other apps' own colours stay. Not for file icons (lines on paper).
        property bool lijn: false
        source: naam === "" ? "" : (naam.indexOf("/") === 0 ? "file://" + naam
            : "image://icon/" + naam + (lijn ? "?kleur=" + String(menu.tekst).slice(-6) : ""))
        sourceSize.width: width
        sourceSize.height: height
        fillMode: Image.PreserveAspectFit
    }

    signal start(string pad)
    signal openBestand(string pad)
    signal aanUit(string actie)
    signal sluiten()
    // Uit het menu van de rechtermuisknop op een app (appMenu, onderaan). main.qml geeft ze door aan
    // bugos-start-data (--actie, --vastzetten/--losmaken, --taakbalk, --verwijder).
    signal appActie(string pad, string actie)    // een eigen actie van de app, bv. Firefox 'new-private-window'
    signal vastzetten(string id, bool aan)       // Vastmaken aan Start (aan) of Losmaken van Start
    signal taakbalk(string id, bool aan)         // Vastmaken aan taakbalk (aan) of Losmaken van taakbalk
    signal verwijderApp(string flatpak)          // de Winkel openen op die app (daar staat 'Verwijderen')
    signal quarantaine(string pad)               // de app openen in quarantaine (bugos-quarantaine)

    // Huisstijl
    readonly property bool donker: palette.window.hslLightness < 0.5
    readonly property Design o: Design { donker: menu.donker; zwart: menu.donker && palette.window.hslLightness < 0.02 }   // zelfde kleuren en maten als de BugOS-apps
    readonly property color rood: o.accent
    readonly property color tekst: palette.windowText
    readonly property color tekst2: o.tekst2
    readonly property color vlak: o.knop          // knoppen, net als in de apps
    readonly property color zweef: o.knopHover    // aanwijzen
    readonly property color lijnkleur: o.rand
    readonly property string display: o.kopLetter

    readonly property bool alleApps: stapel.currentIndex === 1
    property string zoekTekst: zoeksleutel(zoekveld.text.trim())
    property string datumTekst: datum()

    function tr(nl, en) { return nederlands ? nl : en }
    // Mark an icon from icoonTekenaar as a line icon (only the Image of bugos-shell has 'lijn'; Kirigami.Icon in
    // Plasma recolours line icons itself).
    function lijnIcoon(item) { if (item && item.hasOwnProperty("lijn")) item.lijn = true }
    // Kleine letters zonder accenten: 'izleyici' vindt 'İzleyici', 'cafe' vindt 'café' (zoals bugos-start-data) (U268)
    // Precies dezelfde regel als bugos-start-data (U280): NFKD, kleine letters, accenten weg, ß wordt ss, ς wordt σ
    function zoeksleutel(t) {
        return String(t).normalize("NFKD").toLowerCase().replace(/[\u0300-\u036f]/g, "").replace(/ß/g, "ss").replace(/ς/g, "σ")
    }
    function groet() {
        const uur = new Date().getHours()
        if (uur < 6) return tr("Goedenacht", "Good night")
        if (uur < 12) return tr("Goedemorgen", "Good morning")
        if (uur < 18) return tr("Goedemiddag", "Good afternoon")
        return tr("Goedenavond", "Good evening")
    }
    function voornaam() {
        const n = (gegevens.gebruiker && gegevens.gebruiker.naam) ? gegevens.gebruiker.naam : ""
        return n.split(" ")[0]
    }
    function datum() {
        return new Date().toLocaleDateString(Qt.locale(nederlands ? "nl_NL" : Qt.locale().name), "dddd d MMMM")
    }
    // Zoeken vindt apps én de pagina's van Instellingen (soort "instelling").
    // Beste eerst (Enter opent de eerste): de naam begint ermee, dan een woord in de naam, dan ergens in de naam,
    // dan alleen in de zoekwoorden. Bij gelijke stand eerst BugOS zelf en de pagina's van Instellingen (U098).
    function score(a, woorden) {
        const naam = zoeksleutel(a.naam).replace(/-/g, "")   // "Wi-Fi" telt als "wifi"
        const eerste = woorden[0].replace(/-/g, "")
        let s = naam.indexOf(zoekTekst.replace(/-/g, "")) === 0 ? 0
            : naam.split(/[\s\-()]+/).some(d => d.indexOf(eerste) === 0) ? 1
            : naam.indexOf(eerste) >= 0 ? 2 : 3
        const eigen = a.soort === "instelling" || String(a.id || "").indexOf("bugos-") === 0
        return s * 2 + (eigen ? 0 : 1)
    }
    function gevonden() {
        if (zoekTekst === "") return []
        const woorden = zoekTekst.split(/\s+/)
        return gegevens.apps.filter(a => woorden.every(w => (a.zoek || zoeksleutel(a.naam)).indexOf(w) >= 0))
            .map((a, i) => ({ a: a, s: score(a, woorden), i: i }))
            .sort((x, y) => x.s - y.s || x.i - y.i)
            .map(x => x.a)
    }
    // "Alle apps" laat alleen echte programma's zien.
    function alleAppsLijst() {
        return gegevens.apps.filter(a => a.soort !== "instelling").slice()
            .sort((a, b) => a.groep === b.groep ? a.naam.localeCompare(b.naam) : a.groep.localeCompare(b.groep))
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
        const lijst = gevonden()
        if (lijst.length > 0) { start(lijst[0].pad); sluiten() }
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
        else start(app.pad)
    }

    // Wat er in het menu staat, voor deze app. Apart van toonAppMenu, zodat de test het kan nagaan.
    function appMenuVoor(app) {
        const regels = [{ soort: "open", tekst: tr("Openen", "Open"), icoon: app.icoon || "" }]
        // A pinned folder or file: open it or unpin it; it has no actions, taskbar or uninstall.
        if (isPadPin(app)) {
            regels.push({ soort: "start", tekst: tr("Losmaken van Start", "Unpin from Start"), icoon: "window-unpin", lijn: true })
            return regels
        }
        // Een pagina van Instellingen (in de zoekresultaten) kun je alleen openen: hij staat niet in 'Alle apps'
        // en kan niet op Start of de taakbalk.
        if (app.soort === "instelling")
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
        regels.push(app.vastgezet
            ? { soort: "start", tekst: tr("Losmaken van Start", "Unpin from Start"), icoon: "window-unpin", lijn: true }
            : { soort: "start", tekst: tr("Vastmaken aan Start", "Pin to Start"), icoon: "window-pin", lijn: true })
        // Alleen als er een takenlijst op de taakbalk staat (bugos-start-data: taakbalk_kan).
        if (gegevens.taakbalk_kan)
            regels.push(app.op_taakbalk
                ? { soort: "taakbalk", tekst: tr("Losmaken van taakbalk", "Unpin from taskbar"), icoon: "window-unpin" }
                : { soort: "taakbalk", tekst: tr("Vastmaken aan taakbalk", "Pin to taskbar"), icoon: "window-pin" })
        // Alleen apps uit de Winkel (Flatpak) kun je verwijderen; de onderdelen van BugOS zelf niet.
        if (app.verwijder)
            regels.push({ soort: "verwijder", tekst: tr("Verwijderen", "Uninstall"), icoon: "edit-delete", lijn: true })
        return regels
    }

    // Het menu openen bij een app. bron: het item waar je klikte (tegel of regel), x/y: de plek daarin.
    // viaToetsenbord: dan staat de markering meteen op 'Openen' (met de pijltjes verder), met de muis nog niet.
    function toonAppMenu(app, bron, x, y, viaToetsenbord) {
        if (!app)
            return
        appMenuApp = app
        appMenuRegels = appMenuVoor(app)
        appMenu.terugFocus = bron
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
            bewaarPlek(); vastzetten(app.id, !app.vastgezet)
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
        plekTerug = { begin: begin.contentY, alle: alleLijst.contentY, alleIndex: alleLijst.currentIndex,
                      zoek: zoekLijst.contentY }
    }
    function herstelPlek() {
        const p = plekTerug
        plekTerug = null
        if (!p)
            return
        begin.contentY = Math.min(p.begin, Math.max(0, begin.contentHeight - begin.height))
        alleLijst.currentIndex = p.alleIndex
        alleLijst.contentY = p.alle
        zoekLijst.contentY = p.zoek
    }
    // Nieuwe gegevens na 'Vastmaken' of 'Losmaken': de lijsten weer op dezelfde plek (na het opbouwen).
    onGegevensChanged: if (plekTerug) Qt.callLater(herstelPlek)

    function terugNaarBegin() {
        appMenu.close()
        aanUitMenu.close()
        zoekveld.text = ""
        stapel.currentIndex = 0
        datumTekst = datum()
        // Elke keer bovenaan beginnen: anders bleef de beginpagina gescrold staan en was de bovenste rij
        // vastgezette apps half weg ('LibreOffice Writer' afgeknipt) (A-05, VM-test).
        begin.contentY = 0
        alleLijst.positionViewAtBeginning()
        zoekveld.forceActiveFocus()
    }

    implicitWidth: 660
    // Hoogte van de pop-up (A-05/A-06, VM-test). Vroeger zo hoog als de beginpagina nodig had, met 420 als minimum.
    // In de VM werd de pop-up dan maar ~450 px: 'Recent geopend' viel onder de rand en 'Alle apps' liet ~3 regels zien.
    // Nu, zoals het startmenu van Windows 11, een vaste ruime hoogte die bij beginpagina, 'Alle apps' en zoeken
    // gelijk blijft (geen menu dat verspringt als je van pagina wisselt): vasteHoogte. Is de inhoud hoger (grote
    // letters), dan groeit hij mee, maar nooit hoger dan maxHoogte: main.qml zet die naar het scherm, zodat het
    // menu op 1280x800 boven de taakbalk past. Past het dan nog niet, dan scrolt de beginpagina (met een zichtbare
    // schuifbalk).
    property int maxHoogte: 680
    readonly property int vasteHoogte: 640
    implicitHeight: Math.min(maxHoogte, Math.max(vasteHoogte, gewensteHoogte))
    // Wat de beginpagina helemaal nodig heeft (vastgezet + recent), om te kunnen groeien bij grote letters.
    readonly property int gewensteHoogte: 20 * 2 + zoekveld.implicitHeight
        + beginKolom.implicitHeight + 1 + onderRij.implicitHeight + 14 * 3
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
            placeholderText: menu.tr("Zoek een app of instelling…", "Search for an app or setting…")
            placeholderTextColor: menu.tekst2
            focus: true
            Accessible.name: placeholderText
            onAccepted: menu.openEerste()
            // Terug in het zoekveld: de markering weer op de eerste, die Enter opent (U349)
            onActiveFocusChanged: if (activeFocus && zoekLijst.count > 0) zoekLijst.currentIndex = 0
            Keys.onDownPressed: event => {
                if (zoekLijst.visible && zoekLijst.count > 0) { zoekLijst.currentIndex = 0; zoekLijst.forceActiveFocus() }
                else event.accepted = false
            }
            // Menu-toets of Shift+F10 in het zoekveld: het menu van de bovenste treffer (die Enter ook opent).
            Keys.onPressed: event => {
                if (menu.isMenuToets(event) && zoekLijst.visible && zoekLijst.count > 0) {
                    zoekLijst.currentIndex = 0
                    const r = zoekLijst.itemAtIndex(0)
                    menu.toonAppMenu(zoekLijst.model[0], r, 24, r ? r.height / 2 : 0, true)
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
            model: menu.zoekTekst !== "" ? menu.gevonden() : []
            keyNavigationEnabled: true
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Up && currentIndex <= 0) { zoekveld.forceActiveFocus(); event.accepted = true }
                else if (menu.isMenuToets(event) && currentItem) {
                    // Menu-toets of Shift+F10 op de gemarkeerde treffer: zijn eigen menu.
                    menu.toonAppMenu(model[currentIndex], currentItem, 24, currentItem.height / 2, true)
                    event.accepted = true
                }
                else menu.naarZoekveld(event)
            }
            delegate: AppRegel {
                width: zoekLijst.width
                app: modelData
                gemarkeerd: ListView.isCurrentItem
            }
            // Meer treffers dan er passen ('LibreOffice': Writer stond onderaan buiten beeld): laat het zien (A-06).
            ScrollBar.vertical: ScrollBar { policy: zoekLijst.contentHeight > zoekLijst.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            Label {
                anchors.centerIn: parent
                visible: zoekLijst.count === 0
                text: menu.tr("Niks gevonden. Probeer een ander woord.", "Nothing found. Try another word.")
                color: menu.tekst2
                font.pixelSize: Math.round(15 * menu.schaal)
            }
        }

        // -------------------------------------- begin / alle apps (stapel) ---
        StackLayout {
            id: stapel
            objectName: "stapel"
            visible: menu.zoekTekst === ""
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Begin: vastgezet + recent (scrolt als het niet past, drukt nooit iets plat)
            Flickable {
                id: begin
                clip: true
                contentWidth: width
                contentHeight: beginKolom.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                // Altijd zichtbaar als er meer is dan past: 'AsNeeded' toont hem pas tijdens het scrollen, en dan zag
                // je niet dat er onder 'Vastgezet' nog 'Recent geopend' stond (A-05, VM-test).
                ScrollBar.vertical: ScrollBar { policy: begin.contentHeight > begin.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                ColumnLayout {
                    id: beginKolom
                    width: begin.width
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Kopje { text: menu.tr("Vastgezet", "Pinned"); Layout.fillWidth: true }
                        PilKnop {
                            tekst: menu.tr("Alle apps", "All apps")
                            pijl: "›"
                            // Daarna de focus op de lijst (niet op deze knop, die nu niet meer te zien is) (U204).
                            onGeklikt: { stapel.currentIndex = 1; alleLijst.currentIndex = 0; alleLijst.forceActiveFocus() }
                        }
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 6   // zoals Windows 11: meer apps per rij, kleinere tegels
                        rowSpacing: 2
                        columnSpacing: 4
                        Repeater {
                            model: menu.gegevens.favorieten
                            delegate: AppTegel {
                                objectName: "tegel" + index   // voor tools/qml-test.py (rechtermuisknop)
                                app: modelData
                                Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
                                Layout.minimumHeight: implicitHeight
                            }
                        }
                    }
                    // Recently opened files, as "Recommended" (step 6): two columns, each with a file-type icon.
                    Kopje {
                        text: menu.tr("Aanbevolen", "Recommended")
                        Layout.topMargin: 8
                        visible: menu.gegevens.recent.length > 0
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: 2
                        columnSpacing: 6
                        Repeater {
                            model: menu.gegevens.recent.slice(0, 6)
                            delegate: BestandRegel {
                                bestand: modelData
                                Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
                                Layout.minimumHeight: implicitHeight
                            }
                        }
                    }
                }
            }

            // Alle apps, per onderwerp
            ColumnLayout {
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    PilKnop {
                        tekst: menu.tr("Terug", "Back")
                        pijl: "‹"
                        pijlVoor: true
                        onGeklikt: { stapel.currentIndex = 0; zoekveld.forceActiveFocus() }   // (U204)
                    }
                    Kopje { text: menu.tr("Alle apps", "All apps"); Layout.fillWidth: true; Layout.leftMargin: 6 }
                }
                ListView {
                    id: alleLijst
                    objectName: "alleLijst"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 2
                    keyNavigationEnabled: true
                    model: menu.alleAppsLijst()
                    // Menu-toets of Shift+F10 op de gemarkeerde app: zijn eigen menu (de lijst heeft de focus,
                    // niet de regel zelf). Andere toetsen gaan, zoals altijd, naar het zoekveld (menu, Keys).
                    Keys.onPressed: event => {
                        if (menu.isMenuToets(event) && currentItem) {
                            menu.toonAppMenu(model[currentIndex], currentItem, 24, currentItem.height / 2, true)
                            event.accepted = true
                        } else {
                            event.accepted = false
                        }
                    }
                    section.property: "groep"
                    section.delegate: Label {
                        required property string section
                        text: section.toUpperCase()
                        color: menu.tekst2
                        font.pixelSize: Math.round(12 * menu.schaal)
                        font.weight: Font.DemiBold
                        font.letterSpacing: 0.8
                        topPadding: 12
                        bottomPadding: 4
                        leftPadding: 8
                    }
                    delegate: AppRegel { width: alleLijst.width; app: modelData; gemarkeerd: ListView.isCurrentItem && alleLijst.activeFocus }
                    // Een lange lijst: de schuifbalk altijd laten zien, dan weet je dat er meer is (A-06, VM-test).
                    ScrollBar.vertical: ScrollBar { policy: alleLijst.contentHeight > alleLijst.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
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
                Layout.maximumWidth: onderRij.width - 2 * 36 - 3 * onderRij.spacing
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
                        color: menu.rood   // solid accent with your initial (step 6)
                        readonly property string foto: (menu.gegevens.gebruiker && menu.gegevens.gebruiker.foto) ? menu.gegevens.gebruiker.foto : ""
                        Label {
                            anchors.centerIn: parent
                            visible: fotoBeeld.status !== Image.Ready
                            text: ((menu.gegevens.gebruiker && menu.gegevens.gebruiker.naam) || "?").charAt(0).toUpperCase()
                            color: "white"
                            font.family: menu.display
                            font.weight: Font.DemiBold
                            font.pixelSize: Math.round(12 * menu.schaal)
                        }
                        // Eigen foto (als die er is): in een rond venstertje
                        Item {
                            anchors.fill: parent
                            clip: true
                            visible: fotoBeeld.status === Image.Ready
                            Image {
                                id: fotoBeeld
                                anchors.fill: parent
                                // De tijd erachter: een nieuwe foto onder dezelfde naam wordt dan echt opnieuw geladen (U112).
                                source: avatar.foto === "" ? "" : "file://" + avatar.foto + "?" + (menu.gegevens.gebruiker.foto_tijd || 0)
                                cache: false
                                fillMode: Image.PreserveAspectCrop
                                sourceSize.width: 64
                                sourceSize.height: 64
                                asynchronous: true
                            }
                        }
                        Rectangle { anchors.fill: parent; radius: 14; color: "transparent"; border.width: 1; border.color: menu.lijnkleur; visible: fotoBeeld.status === Image.Ready }
                    }
                    Label {
                        text: (menu.gegevens.gebruiker && menu.gegevens.gebruiker.naam) || ""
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
            // One power button (step 6): a small menu with Log out, Restart and Shut down (aanUitMenu, below).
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

    component Kopje: Label {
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
        implicitHeight: 26
        implicitWidth: rij.implicitWidth + 20
        hoverEnabled: true
        onClicked: geklikt()
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        Accessible.name: tekst
        background: Rectangle {
            radius: menu.o.rKnop
            color: pil.hovered || pil.activeFocus ? menu.zweef : menu.vlak
            border.width: pil.activeFocus ? 2 : 0   // ook met het toetsenbord goed te zien (U135)
            border.color: menu.rood
        }
        contentItem: Row {
            id: rij
            spacing: 5
            leftPadding: 10
            Label { visible: pil.pijlVoor; text: pil.pijl; color: menu.tekst2; font.pixelSize: Math.round(14 * menu.schaal); anchors.verticalCenter: parent.verticalCenter }
            Label { text: pil.tekst; color: menu.tekst; font.pixelSize: Math.round(12 * menu.schaal); font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter }
            Label { visible: !pil.pijlVoor; text: pil.pijl; color: menu.tekst2; font.pixelSize: Math.round(14 * menu.schaal); anchors.verticalCenter: parent.verticalCenter }
        }
    }

    component AppTegel: AbstractButton {
        id: tegel
        property var app
        implicitHeight: Math.round(84 * menu.schaal)
        hoverEnabled: true
        Accessible.name: app.naam
        onClicked: { menu.openApp(app); menu.sluiten() }
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        // Het menu van deze app: Menu-toets / Shift+F10 (met het toetsenbord op de tegel), of lang ingedrukt houden
        // (een aanraakscherm heeft geen rechtermuisknop). Met een verbonden pressAndHold start de app daarna niet
        // ook nog (Qt stuurt dan geen 'clicked' meer bij het loslaten).
        Keys.onPressed: event => {
            if (menu.isMenuToets(event)) { menu.toonAppMenu(app, tegel, tegel.width / 2, tegel.height / 2, true); event.accepted = true }
        }
        onPressAndHold: menu.toonAppMenu(app, tegel, tegel.width / 2, tegel.height / 2, false)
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
            color: tegel.hovered || tegel.activeFocus || (appMenu.visible && menu.appMenuApp === tegel.app) ? menu.zweef : "transparent"
            border.width: tegel.activeFocus ? 2 : 0   // ook met het toetsenbord goed te zien (U135)
            border.color: menu.rood
        }
        contentItem: ColumnLayout {
            spacing: 7
            Loader {
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 7
                Layout.preferredWidth: Math.round(40 * menu.schaal)
                Layout.preferredHeight: Math.round(40 * menu.schaal)
                sourceComponent: menu.icoonTekenaar
                onLoaded: { item.naam = Qt.binding(() => tegel.app.icoon); menu.lijnIcoon(item) }
                scale: tegel.pressed ? 0.92 : 1.0
                Behavior on scale { NumberAnimation { duration: 90 } }
            }
            Label {
                text: tegel.app.naam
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
        // 48 (was 54): iets compacter, zodat 'Alle apps' en de zoekresultaten meer regels tegelijk tonen (A-06).
        // Past nog steeds: een pictogram van 32 en twee regels tekst (14 + 12 px).
        implicitHeight: Math.round(48 * menu.schaal)
        hoverEnabled: true
        Accessible.name: app.naam
        onClicked: { menu.openApp(app); menu.sluiten() }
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
            border.width: regel.activeFocus ? 2 : 0
            border.color: menu.rood
        }
        contentItem: RowLayout {
            spacing: 12
            Loader {
                Layout.leftMargin: 10
                Layout.preferredWidth: 32
                Layout.preferredHeight: 32
                sourceComponent: menu.icoonTekenaar
                onLoaded: { item.naam = Qt.binding(() => regel.app.icoon); menu.lijnIcoon(item) }
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Label { text: regel.app.naam; color: menu.tekst; font.pixelSize: Math.round(14 * menu.schaal); font.weight: Font.Medium; elide: Text.ElideRight; Layout.fillWidth: true }
                Label {
                    text: regel.app.uitleg || ""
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
        implicitHeight: Math.round(48 * menu.schaal)
        hoverEnabled: true
        Accessible.name: bestand.naam
        onClicked: { menu.openBestand(bestand.pad); menu.sluiten() }
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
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
                    width: 20; height: 20
                    sourceComponent: menu.icoonTekenaar
                    onLoaded: item.naam = Qt.binding(() => bregel.bestand.icoon || "text-x-generic")
                }
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Label { text: bregel.bestand.naam; color: menu.tekst; font.pixelSize: Math.round(13 * menu.schaal); font.weight: Font.Medium; elide: Text.ElideMiddle; Layout.fillWidth: true }
                Label { text: bregel.bestand.map; color: menu.tekst2; font.pixelSize: Math.round(12 * menu.schaal); elide: Text.ElideMiddle; Layout.fillWidth: true }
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
        implicitWidth: 36
        implicitHeight: 36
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
                width: 18; height: 18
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
                                if (["start", "taakbalk", "verwijder", "quarantaine"].indexOf(keuze.modelData.soort) >= 0)
                                    menu.lijnIcoon(item)
                            }
                        }
                        Label {
                            text: keuze.modelData.tekst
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
            { actie: "uitloggen", tekst: menu.tr("Afmelden", "Log out"), icoon: "system-log-out" },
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
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        color: menu.tekst
                        font.pixelSize: Math.round(14 * menu.schaal)
                    }
                }
            }
        }
    }

    Component.onCompleted: zoekveld.forceActiveFocus()
}
