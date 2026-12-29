// De taakbalk van één scherm: Start en de takenlijst (links of in het midden), en rechts het systeemvak (alleen op het
// hoofdscherm), één knop met de icoontjes van internet, geluid en batterij (het snelmenu, zoals in Windows 11) and the
// clock. The clock opens the notifications above the calendar (Windows 11) and carries the number of new ones; there
// is no separate bell. Rechtermuisknop: op Start de snelle lijst (Win+X), op een lege plek Taakbeheer en Bureaublad
// tonen. A left click on an empty part of the bar closes an open menu, as in Windows 11.
//
// Sizes (the design of December 2026, for a bar h high, 56 on Normal): Start (h-12)x(h-12) = 44 with a 30 px ladybug;
// app buttons 46 x (h-6) = 50 (Takenlijst.qml); the quick menu and the clock h-16 = 40 high; all with radius 11.
//
// Every choice of Settings > Appearance > Taskbar (root.taakbalkStijl, ~/.config/bugos/taakbalkstijl) changes the bar
// at once:
//   stijl        vast (the default): the bar across the whole width at the edge of the screen;
//                zwevend: a rounded glass bar a small margin (paneelMarge) off the edges, with a soft shadow;
//                dock: a rounded piece only as wide as Start and the apps, and the quick menu and clock as a small
//                piece of their own in the corner.
//                The layer surface is always the full width of the screen; a floating bar or a dock only takes the
//                mouse on itself (schil.invoer), so clicks next to it reach what is below. It reserves the bar plus
//                its margin (schil.ruimte), so maximised windows stop above it.
//   plek         bottom or top (the menus then open below the bar; Shell.qml paneelBoven).
//   verbergen    none; autohide ("Always"): the bar slides away and comes back when the pointer touches the edge of
//                the screen (a 2 px strip stays there to catch it), and stays while it is hovered or one of its menus,
//                previews or tooltips is open; it hides 600 ms after the pointer left. dodgewindows ("Smart"): the same,
//                but it only hides while a window covers the bar (Takenlijst.qml windowOverlaps). While it can hide
//                it reserves no room.
//   achtergrond  translucent (glass, with KWin's blur behind it when bugos-shell has it: schil.vervaag) or opaque.
//                True black (OLED) always stays opaque #000000.
//   klok         tijd-datum (two lines), tijd (time only) or seconden (with seconds).
//   zoeken       uit (the default: Start searches as you type), vak (a search box after Start) or knop (a button);
//                both open Start, ready to type.
//   namen, groeperen   go to the task list (window titles next to the icons; one button per window).
//   grootte, uitlijning   the height of the bar, and Start with the apps in the middle or on the left.
//   tray         dock only: corner (the default: the quick menu and clock as a small piece in the corner) or with-apps
//                (one piece: Start, the apps, a thin line, then the tray, quick menu and clock; centred together).
//                The quick menu, the calendar and the notification centre then open above the end of that piece
//                (Shell.qml trayEind), not in the corner.
import QtQuick
import QtQuick.Window

LaagVenster {
    id: paneel
    property var r                // Shell.qml (root): menu's, gegevens, kleuren
    property bool hoofd: false    // het hoofdscherm: daar staan het systeemvak en de bel
    soort: "paneel" + r.randSoort
    meteen: true
    width: screen ? screen.width : 1280
    // The window: the bar, its margin from the edge (floating, dock) and on the other side some room for the soft
    // shadow. Only the bar and its margin are reserved (ruimte below).
    height: r.paneelRuimte + schaduwRuimte
    color: "transparent"

    readonly property var stijl: r.taakbalkStijl
    readonly property bool vast: stijl.stijl === "vast"
    readonly property bool dock: stijl.stijl === "dock"
    // A dock with the tray next to the apps (Settings > Taskbar > Clock and quick menu): one piece, centred as a whole.
    readonly property bool trayBijApps: dock && stijl.tray === "with-apps"
    readonly property int trayAfstand: 13          // between the apps and the tray: room with a thin line in the middle
    readonly property bool boven: r.paneelBoven
    readonly property int marge: r.paneelMarge
    readonly property int balkHoogte: r.paneelHoogte
    readonly property int schaduwRuimte: vast ? 0 : Math.round((boven ? 16 : 8) * r.schaal)
    // Where the bar is in the window (before it slides away).
    readonly property int balkY: boven ? marge : schaduwRuimte
    readonly property int straal: vast ? 0 : Math.round(balkHoogte * 2 / 7)     // 16 on a normal bar (the design)
    readonly property int dockRand: 6                                          // room inside a dock around the buttons

    // Maten die met de grootte van de taakbalk meegaan (on a normal bar of 56 px).
    readonly property int knopMaat: balkHoogte - 16                     // 40: quick menu, clock, tray, search button
    readonly property int startMaat: balkHoogte - 12                    // 44: Start
    readonly property int logo: Math.round(startMaat * 30 / 44)        // 30: the ladybug on Start
    readonly property int taakHoogte: balkHoogte - 6                    // 50: an app button (46 wide)
    readonly property bool midden: stijl.uitlijning === "midden"
    readonly property var status: r.trayStatus
    // Aanwijzen en 'open': een zacht grijs vlakje over de taakbalk heen (zoals Windows 11), geen harde kleur.
    readonly property color zweefKleur: r.donker ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.05)
    readonly property color actiefVlak: r.donker ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(0, 0, 0, 0.08)

    // ------------------------------------------------------------------------- the bar's colour
    // Glass: translucent, with blur behind it where KWin can. A fixed bar is a little more solid than a floating one
    // (the design: 0.85 and 0.72). Solid: no transparency at all. True black (OLED) and a contrast theme: the colour of
    // that theme, nothing of the wallpaper shining through, whatever the setting; the line around it (o.rand) keeps its
    // edge visible (Settings says it at 'Background of the bar': bugos_settings_dependencies).
    readonly property bool ownColour: r.zwart || r.contrast !== ""
    readonly property bool glas: stijl.achtergrond === "translucent" && !ownColour
    readonly property color balkKleur: ownColour ? r.o.surface
        : vast ? (r.donker ? Qt.rgba(20 / 255, 21 / 255, 26 / 255, glas ? 0.85 : 1)
                           : Qt.rgba(246 / 255, 245 / 255, 245 / 255, glas ? 0.85 : 1))
               : (r.donker ? Qt.rgba(20 / 255, 21 / 255, 26 / 255, glas ? 0.72 : 1)
                           : Qt.rgba(1, 1, 1, glas ? 0.72 : 1))
    // The line along the bar: on dark a faint white line (the design: 0.15 for a fixed bar, 0.10 around a floating
    // one), on light, with true black and with a contrast theme the theme's line.
    readonly property color randKleur: r.donker && !ownColour ? Qt.rgba(1, 1, 1, vast ? 0.15 : 0.10) : r.o.rand
    // The state under an app (Takenlijst.qml): the pill of the app in front is a lighter red on dark (the design's
    // #FF6B78; o.accent there is #EA3B4B), the dot of an open app the second text colour (#A3A8B4). A contrast theme: its own.
    readonly property color actiefKleur: r.donker && r.contrast === "" ? "#FF6B78" : r.o.accent
    readonly property color openKleur: r.donker || r.contrast !== "" ? r.o.tekst2 : "#8A8F9A"

    // The bar's pieces (window coordinates, before sliding away): one for a fixed or floating bar, two for a dock
    // (the apps, and the quick menu and clock in the corner).
    readonly property var vlakken: {
        if (vast)
            return [Qt.rect(0, balkY, width, balkHoogte)]
        if (!dock)
            return [Qt.rect(marge, balkY, width - 2 * marge, balkHoogte)]
        if (trayBijApps)
            return [Qt.rect(links.x - dockRand, balkY, rechts.x + rechts.width - links.x + 2 * dockRand, balkHoogte)]
        const eind = width - marge
        return [Qt.rect(links.x - dockRand, balkY, links.width + 2 * dockRand, balkHoogte),
                Qt.rect(rechts.x - dockRand, balkY, eind - rechts.x + dockRand, balkHoogte)]
    }

    // ------------------------------------------------------------------------- hide automatically
    readonly property bool kanVerbergen: r.paneelVerbergt
    readonly property bool slim: stijl.verbergen === "dodgewindows"
    readonly property bool vensterOnderBalk: takenlijst.item ? takenlijst.item.windowOverlaps === true : false
    // In use: the pointer is on the bar (or on the strip at the edge), or something of this bar is open on its screen
    // (a menu, the window preview, a tooltip, a drag on the task list).
    // Asked for: Start (also with the Windows key) or another menu of this bar is open on its screen. The bar then
    // always shows, like Windows, whatever the hiding setting or the window in front says.
    readonly property bool gevraagd: r.open !== "" && r.zelfdeScherm(r.menuScherm, screen)
    readonly property bool inGebruik: muisErop.hovered
        || gevraagd
        || (r.uitleg !== null && r.zelfdeScherm(r.uitleg.scherm, screen))
        || (!!r.windowPreview && r.windowPreview.shown !== null && r.zelfdeScherm(r.windowPreview.shown.screen, screen))
        || (!!takenlijst.item && takenlijst.item.dragIndex >= 0)
    // While a fullscreen window is in front the bar is away too, whatever the setting, until you ask for it (the
    // Windows key, or the pointer on the strip at the edge).
    readonly property bool tonen: inGebruik || (!volScherm && (!kanVerbergen || (slim && !vensterOnderBalk)))
    property bool weg: false          // slid away
    property int verbergWacht: 600    // how long after the pointer left before it goes
    onTonenChanged: {
        if (tonen) {
            wegKlok.stop()
            weg = false
        } else if (volScherm) {
            wegKlok.stop()
            weg = true     // a game in front: at once, not after the pause for a pointer that left
        } else {
            wegKlok.restart()
        }
    }
    Timer { id: wegKlok; interval: paneel.verbergWacht; onTriggered: if (!paneel.tonen) paneel.weg = true }
    // 0: on screen, 1: away. The whole bar moves out over the edge; the strip at the edge stays.
    property real schuif: weg ? 1 : 0
    Behavior on schuif { NumberAnimation { duration: Math.round(220 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic } }
    readonly property int strook: 2   // the strip at the edge that brings a hidden bar back

    // ------------------------------------------------------------------------- a fullscreen window
    // The active window on this screen is fullscreen (a game, a video), or a game in "borderless fullscreen" that
    // covers the screen (Takenlijst.qml fullscreenActive; the other screens keep their bar): the bar's window goes away
    // completely (no strip, no reserved room), so the game gets the whole screen and every pixel of the mouse. Keeping
    // the bar's window (and its reserved room) under a fullscreen game broke Proton games at a fractional scale: Hearts
    // of Iron IV stayed a white screen that took no clicks until the Windows key was pressed (2026-12-17).
    // The bar comes back as soon as another window is active (Alt+Tab, a click elsewhere), and whenever you ask for
    // it: the Windows key or Start opens on this screen (gevraagd) and the bar shows, Windows-style. So a leftover
    // window that looks fullscreen (an uninstalled Windows program, 2026-12) can never keep the bar away.
    property bool volScherm: takenlijst.item ? takenlijst.item.fullscreenActive === true : false
    property bool volSchermStaat: takenlijst.item ? takenlijst.item.fullscreenState === true : false
    // The window in front, and closing it (the controller overlay; Takenlijst.qml activeWindow). Without a task list
    // (a test) there is none.
    readonly property var activeWindow: takenlijst.item ? takenlijst.item.activeWindow : null
    function hasWindow(info) { return takenlijst.item ? takenlijst.item.hasWindow(info) : false }
    function useTask(i) { if (takenlijst.item) takenlijst.item.useTask(i) }
    function closeWindow(info) { return takenlijst.item ? takenlijst.item.closeWindow(info) : false }

    // The keyboard stays with the window you are typing in, whatever you click on the bar (Schil::laag). Only a click on
    // an empty part, with nothing open, gives it to the bar, like Windows: Tab and Enter then work the buttons, and Esc
    // goes back to the window in front.
    property bool keyboard: false
    onKeyboardChanged: if (typeof schil.takeKeyboard === "function") schil.takeKeyboard(paneel, keyboard)
    onActiveWindowChanged: if (activeWindow) keyboard = false
    function giveKeyboardBack() {
        if (takenlijst.item)
            takenlijst.item.activateLast()
        keyboard = false
    }
    readonly property bool stapOpzij: volScherm && !gevraagd
    property bool _getoond: false     // set once Component.onCompleted showed the bar (LaagVenster: meteen)
    onStapOpzijChanged: {
        if (!_getoond)
            return
        visible = !stapOpzij
        if (!stapOpzij)
            geefDoor()     // a new surface: send the room, the input region and the blur again
    }

    // ------------------------------------------------------------------------- what bugos-shell is told
    // The room windows leave free: none while the bar can hide, else the bar and its margin.
    readonly property int ruimte: kanVerbergen ? 0 : r.paneelRuimte
    // Where the window takes the mouse: the bar's pieces (and the strip at the edge when it hides); only the strip
    // while it is away. A fixed bar that never hides: the whole window (an empty list).
    readonly property var invoerVlakken: {
        const rand = Qt.rect(0, boven ? 0 : height - strook, width, strook)
        if (weg)
            return [rand]
        if (vast && !kanVerbergen)
            return []
        return kanVerbergen ? vlakken.concat([rand]) : vlakken
    }
    // Calls to bugos-shell, once per event loop turn (a dock changes width while its apps come and go).
    property bool _doorgeven: false
    function geefDoor() {
        if (_doorgeven)
            return
        _doorgeven = true
        Qt.callLater(() => {
            if (typeof schil === "undefined")   // this bar went away with its screen meanwhile
                return
            _doorgeven = false
            if (typeof schil.ruimte === "function")
                schil.ruimte(paneel, ruimte)
            if (typeof schil.invoer === "function")
                schil.invoer(paneel, invoerVlakken)
            if (typeof schil.vervaag === "function")
                schil.vervaag(paneel, glas && !weg, vlakken, straal)
        })
    }
    onRuimteChanged: geefDoor()
    onInvoerVlakkenChanged: geefDoor()
    onGlasChanged: geefDoor()
    onWegChanged: geefDoor()
    // Moving the bar to the other edge re-anchors the window (LaagVenster: schil.laag), and laag() sets the exclusive
    // zone to the window's height, shadow room included. Send the real room again after it (geefDoor is deferred, so
    // it runs after laag); a new height (size, style) the same.
    onSoortChanged: geefDoor()
    onHeightChanged: geefDoor()
    Component.onCompleted: {
        geefDoor()
        r.zetTrayEind(screen, trayEind)
        if (!tonen)
            wegKlok.restart()
        // After LaagVenster showed the bar (the order of the two onCompleted handlers is not fixed).
        Qt.callLater(() => {
            _getoond = true
            if (stapOpzij)
                visible = false
        })
    }

    // The bar's pieces on its own screen (0,0 is the screen's top left corner): for the catch layer under an open
    // menu (Shell.qml vangnet), which leaves only these free.
    readonly property var vlakkenOpEigenScherm: {
        const sy = boven ? 0 : (screen ? screen.height : 800) - height
        return vlakken.map(v => Qt.rect(v.x, sy + v.y, v.width, v.height))
    }
    // The bar's place on the screen, for "Smart" hiding: the pieces in screen coordinates (as KWin gives windows).
    readonly property var vlakkenOpScherm: {
        const sx = screen ? screen.virtualX : 0
        const sy = screen ? screen.virtualY : 0
        return vlakkenOpEigenScherm.map(v => Qt.rect(sx + v.x, sy + v.y, v.width, v.height))
    }

    // x (vanaf links van het scherm) van een plek op de taakbalk: voor menu's.
    function plekVan(item, x) { return item.mapToItem(null, x, 0).x }
    // Where the Start button sits on this bar (for Win+X, which opens its menu there).
    function startKnopPlek() { return plekVan(startKnop, 0) }
    // Where the tray ends on this screen when it sits next to the apps: the quick menu, the calendar and the notification
    // centre open with their right edge there (Shell.qml trayEind). -1: in the corner, as usual.
    readonly property int trayEind: trayBijApps ? rechts.x + rechts.width : -1
    onTrayEindChanged: r.zetTrayEind(screen, trayEind)
    onScreenChanged: r.zetTrayEind(screen, trayEind)
    // y for an app's own tray menu: just above the bar, or just below a bar at the top.
    function vakY() { return boven ? r.paneelRuimte : (screen ? screen.height : 800) - r.paneelRuimte }
    // How many notches of the wheel this is, on this button (120 is one). A touchpad sends a small piece about every 8 ms:
    // those are added up. Each of them counted as a notch, and one small swipe took the volume to about 95 % (B197).
    property var _wheelButton: null
    property real _wheelRest: 0
    function wheelNotches(button, delta) {
        if (_wheelButton !== button || delta * _wheelRest < 0)
            _wheelRest = 0   // another button, or back the other way
        _wheelButton = button
        _wheelRest += delta
        const notches = Math.trunc(_wheelRest / 120)
        _wheelRest -= notches * 120
        return notches
    }
    // De uitleg bij een knop die je aanwijst (boven de taakbalk, in het midden van de knop).
    function wijsAan(knop, aan) {
        paneel.r.uitlegBij(aan ? knop.uitleg : "", plekVan(knop, knop.width / 2), paneel.screen, knop)
    }

    // Het eerste beeld van de taakbalk op het hoofdscherm staat op het scherm: dan mag het opstartscherm (KSplash) weg
    // (Shell.qml bureaubladKlaar, één keer). Daarna kost dit per beeld alleen een vergelijking.
    onFrameSwapped: if (hoofd && !r.klaarGemeld) r.bureaubladKlaar()

    Item {
        id: alles
        anchors.fill: parent
        focus: true
        Keys.onEscapePressed: paneel.giveKeyboardBack()
        // KWin only acts on takeKeyboard when the bar draws a picture, and Qt only draws one when something changed: this
        // pixel, which nobody can see. Without it the bar took the keyboard much later, in the middle of your typing.
        Rectangle {
            objectName: "keyboardPixel"
            visible: paneel.keyboard
            width: 1
            height: 1
            color: Qt.rgba(0, 0, 0, 1 / 255)
        }
        // The pointer on the bar or on the strip at the edge (the input region keeps it from the rest of the window).
        HoverHandler { id: muisErop }

        // The strip at the edge: while the bar is away, the pointer touching the edge brings it back.
        Item {
            id: randStrook
            objectName: "randStrook"
            visible: paneel.kanVerbergen
            width: parent.width
            height: paneel.strook
            y: paneel.boven ? 0 : parent.height - height
        }

        Item {
            id: inhoud
            objectName: "inhoud"
            width: parent.width
            height: parent.height
            y: paneel.schuif * (paneel.boven ? -paneel.height : paneel.height)
            opacity: 1 - paneel.schuif * 0.3

            // The bar itself: its pieces with a soft shadow (floating, dock) and the line along its edge.
            Repeater {
                model: paneel.vlakken
                delegate: Item {
                    id: stuk
                    required property var modelData
                    x: modelData.x
                    y: modelData.y
                    width: modelData.width
                    height: modelData.height
                    // A soft shadow (0 10px 30px in the design): thin rings around the bar that fade out, a little
                    // lower than the bar; nothing under the glass itself, so the glass keeps its colour.
                    Repeater {
                        model: paneel.vast ? 0 : 10
                        Rectangle {
                            required property int index
                            readonly property int i: index + 1
                            x: -i
                            y: -i + Math.round(i * 0.6)
                            width: stuk.width + 2 * i
                            height: stuk.height + 2 * i
                            radius: paneel.straal + i
                            color: "transparent"
                            border.width: 1
                            border.color: Qt.rgba(0, 0, 0, (paneel.r.donker ? 0.14 : 0.035) * Math.pow(1 - index / 10, 2))
                        }
                    }
                    Rectangle {
                        objectName: "balkVlak"
                        anchors.fill: parent
                        radius: paneel.straal
                        color: paneel.balkKleur
                        border.width: paneel.vast ? 0 : 1
                        border.color: paneel.randKleur
                    }
                    // A fixed bar: one line on the side of the screen, like Windows 11.
                    Rectangle {
                        objectName: "balkLijn"
                        visible: paneel.vast
                        width: parent.width
                        height: 1
                        y: paneel.boven ? parent.height - 1 : 0
                        color: paneel.randKleur
                    }
                }
            }

            // Rechtermuisknop op een lege plek van de taakbalk. Left: close what is open (Start, a menu), like Windows 11:
            // the click goes to the bar, not to the catch layer (vangnet) that closes menus elsewhere.
            MouseArea {
                objectName: "leegVlak"
                anchors.fill: parent
                Accessible.ignored: true   // an empty part of the bar, not a control
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onClicked: mouse => {
                    if (mouse.button === Qt.RightButton)
                        paneel.r.paneelMenu(paneel.screen, mouse.x)
                    else if (paneel.r.open !== "")
                        paneel.r.sluitAlles()
                    else {
                        alles.forceActiveFocus()   // Tab begins at the first button
                        paneel.keyboard = true
                    }
                }
            }

            // ------------------------------------------------------------------------- Start en de takenlijst
            Row {
                id: links
                objectName: "links"
                // In het midden van het scherm (Windows 11), maar nooit over de knoppen rechts heen. On the left: just inside
                // the bar (a floating bar or a dock starts a margin from the edge).
                readonly property int begin: paneel.vast ? 8 : paneel.marge + (paneel.dock ? paneel.dockRand : 8)
                // Where it must end: before the buttons on the right.
                readonly property int eind: paneel.trayBijApps
                    ? paneel.width - paneel.marge - paneel.dockRand - paneel.trayAfstand - rechts.width
                    : rechts.x - (paneel.dock ? 2 * paneel.dockRand + 8 : 8)
                // With the tray next to the apps, Start, the apps and the tray are centred together.
                readonly property int samenBreed: width + (paneel.trayBijApps ? paneel.trayAfstand + rechts.width : 0)
                // Start and the search in front of the apps; the apps get the rest of the room (Takenlijst maxWidth:
                // narrower buttons first, then "more apps").
                readonly property int voorTaken: startKnop.width + spacing
                    + (zoekVak.visible ? zoekVak.width + spacing : 0) + (zoekKnop.visible ? zoekKnop.width + spacing : 0)
                readonly property int takenRuimte: Math.max(0, eind - begin - voorTaken)
                // Centred on the screen (exactly, like the design's equal side columns); only pushed left when it would
                // run into the buttons on the right.
                x: paneel.midden ? Math.max(begin, Math.min(Math.round((paneel.width - samenBreed) / 2), eind - width))
                                 : begin
                y: paneel.balkY + Math.round((paneel.balkHoogte - height) / 2)
                spacing: 4
                Behavior on x { enabled: paneel.visible; NumberAnimation { duration: Math.round(150 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic } }

                PaneelKnop {
                    id: startKnop
                    objectName: "startKnop"
                    naam: "Start"
                    actief: paneel.r.open === "start" && paneel.r.zelfdeScherm(paneel.r.menuScherm, paneel.screen)
                    o: paneel.r.o
                    zweef: paneel.zweefKleur
                    vol: paneel.actiefVlak
                    maat: paneel.startMaat
                    uitleg: "Start"
                    onAanwijzen: aan => paneel.wijsAan(startKnop, aan)
                    onGeklikt: paneel.r.toon("start", paneel.screen)
                    onMenuRequested: paneel.r.startKnopMenu(paneel.screen, paneel.plekVan(startKnop, 0))
                    Image {
                        anchors.centerIn: parent
                        width: paneel.logo
                        height: width
                        sourceSize.width: width * 2
                        sourceSize.height: height * 2
                        source: "image://icon/bugos-logo"
                    }
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.RightButton
                        onClicked: startKnop.menuRequested()
                    }
                }

                // Search (Settings > Taskbar > Search; off by default: Start searches as soon as you type). A search box or
                // a button; both open Start with the cursor in its search field.
                Rectangle {
                    id: zoekVak
                    objectName: "zoekVak"
                    visible: paneel.stijl.zoeken === "vak"
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.round(150 * paneel.r.schaal)
                    height: Math.min(paneel.knopMaat, Math.round(36 * paneel.r.schaal))   // 36 (the design)
                    radius: height / 2
                    readonly property color tint: paneel.r.donker ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.05)
                    color: zoekMuis.containsMouse ? paneel.zweefKleur : tint
                    border.width: 1
                    border.color: tint
                    activeFocusOnTab: visible
                    Accessible.role: Accessible.Button
                    Accessible.name: paneel.r.tr("Zoeken", "Search")
                    Accessible.onPressAction: paneel.r.toon("start", paneel.screen)
                    Keys.onReturnPressed: paneel.r.toon("start", paneel.screen)
                    Keys.onSpacePressed: paneel.r.toon("start", paneel.screen)
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 12
                        spacing: 8
                        Image {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 15; height: 15
                            sourceSize.width: 15; sourceSize.height: 15
                            source: "image://icon/edit-find?kleur=" + String(paneel.r.o.tekst2).slice(-6)
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: paneel.r.tr("Zoeken", "Search")
                            color: paneel.r.o.tekst2
                            font.pixelSize: Math.round(12.5 * paneel.r.schaal)
                        }
                    }
                    MouseArea {
                        id: zoekMuis
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: paneel.r.toon("start", paneel.screen)
                    }
                }
                PaneelKnop {
                    id: zoekKnop
                    objectName: "zoekKnop"
                    visible: paneel.stijl.zoeken === "knop"
                    naam: paneel.r.tr("Zoeken", "Search")
                    uitleg: naam
                    o: paneel.r.o
                    zweef: paneel.zweefKleur
                    vol: paneel.actiefVlak
                    maat: paneel.knopMaat
                    onAanwijzen: aan => paneel.wijsAan(zoekKnop, aan)
                    onGeklikt: paneel.r.toon("start", paneel.screen)
                    Image {
                        anchors.centerIn: parent
                        width: 16; height: 16
                        sourceSize.width: 16; sourceSize.height: 16
                        source: "image://icon/edit-find?kleur=" + String(paneel.r.o.tekst).slice(-6)
                    }
                }

                Loader {
                    id: takenlijst
                    objectName: "takenlijst"
                    height: paneel.taakHoogte
                    source: "Takenlijst.qml"
                    onLoaded: {
                        item.knopMaat = Qt.binding(() => paneel.taakHoogte)
                        item.textScale = Qt.binding(() => paneel.r.schaal)
                        item.maxWidth = Qt.binding(() => links.takenRuimte)
                        item.launchers = Qt.binding(() => paneel.r.zichtbareLaunchers)
                        item.zweefKleur = Qt.binding(() => paneel.zweefKleur)
                        item.actiefVlak = Qt.binding(() => paneel.actiefVlak)
                        item.actiefKleur = Qt.binding(() => paneel.actiefKleur)
                        item.openKleur = Qt.binding(() => paneel.openKleur)
                        item.focusKleur = Qt.binding(() => paneel.r.o.accent)
                        item.tekstKleur = Qt.binding(() => paneel.r.o.tekst)
                        // Names next to the icons, and one button per window (Settings > Taskbar).
                        item.namen = Qt.binding(() => paneel.stijl.namen === "met")
                        item.groeperen = Qt.binding(() => paneel.stijl.groeperen !== "los")
                        // Smart hiding: does a window cover the bar?
                        item.dodgeActive = Qt.binding(() => paneel.slim)
                        item.dodgeRects = Qt.binding(() => paneel.vlakkenOpScherm)
                        // A fullscreen game on this screen: the bar steps aside (volScherm below).
                        item.screenRect = Qt.binding(() => paneel.screen
                            ? Qt.rect(paneel.screen.virtualX, paneel.screen.virtualY, paneel.screen.width,
                                      paneel.screen.height)
                            : null)
                        item.menuVraag.connect((regels, x, terug) => paneel.r.toonMenu(paneel.screen, paneel.plekVan(item, x),
                                                                                         -1, regels, terug))
                        item.vastzetten.connect((url, aan) => paneel.r.zetVast(url, aan))
                        item.startIds = Qt.binding(() => paneel.r.startIds)
                        item.jump = id => paneel.r.jumpList(id)
                        item.jumpWanted.connect(() => paneel.r.freshenJump())
                        item.appAction.connect((id, action) => paneel.r.appAction(id, action))
                        item.endTask.connect(pids => paneel.r.startData(["--end-task"].concat(pids.map(String)), "end-task"))
                        item.entries = Qt.binding(() => paneel.r.taskEntries)
                        item.badgeText = Qt.binding(() => paneel.r.o.accentTekst)
                        item.pinToStart.connect((id, pin) => paneel.r.pinToStart(id, pin))
                        item.reordered.connect(order => paneel.r.saveTaskbarOrder(order))
                        item.appUsed.connect(() => paneel.r.sluitAlles())
                        item.appOpened.connect(launcher => paneel.r.rememberLauncher(launcher))
                        // Hover: a window preview for an app with windows, the app's name for a pinned app without.
                        item.previewRequest.connect((preview, x, source) =>
                            paneel.r.windowPreview.request(preview, paneel.plekVan(item, x), paneel.screen, source, item))
                        item.previewUpdate.connect((preview, x) =>
                            paneel.r.windowPreview.update(item, preview, paneel.plekVan(item, x)))
                        item.previewHide.connect(() => paneel.r.windowPreview.hide())
                        item.tooltipRequest.connect((text, x, source) =>
                            paneel.r.uitlegBij(text, paneel.plekVan(item, x), paneel.screen, source))
                    }
                    onStatusChanged: if (status === Loader.Error)
                        console.warn("BugOS-schil: geen takenlijst (org.kde.taskmanager ontbreekt)")
                }
            }

            // The thin line between the apps and the tray when they share one piece of the dock.
            Rectangle {
                objectName: "trayLijn"
                visible: paneel.trayBijApps
                width: 1
                height: Math.round(paneel.balkHoogte * 0.5)
                x: links.x + links.width + Math.floor(paneel.trayAfstand / 2)
                y: paneel.balkY + Math.round((paneel.balkHoogte - height) / 2)
                color: paneel.randKleur
            }

            // ------------------------------------------------------------------------- rechts
            Row {
                id: rechts
                objectName: "rechts"
                // At the right end of the bar (a dock: its own small piece in the corner, or right after the apps).
                x: paneel.trayBijApps ? links.x + links.width + paneel.trayAfstand
                   : paneel.width - width - (paneel.vast ? 0 : paneel.marge + (paneel.dock ? paneel.dockRand : 4))
                y: paneel.balkY
                height: paneel.balkHoogte
                spacing: 4

                // Het systeemvak: de pictogrammen van apps (Steam, Discord, ...). Alleen op het hoofdscherm.
                Row {
                    id: vak
                    objectName: "systeemvak"
                    visible: paneel.hoofd
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 0
                    Repeater {
                        model: paneel.hoofd ? systeemvak : null
                        delegate: PaneelKnop {
                            id: vakKnop
                            required property int index
                            required property string sleutel
                            required property string titel
                            required property string icoon
                            required property string status
                            required property string uitleg
                            required property bool heeftMenu
                            // Passief (de app heeft niets te melden): niet tonen, zoals Windows dat in het pijltje stopt.
                            // No icon: the app has not answered yet.
                            visible: status !== "Passive" && icoon !== ""
                            naam: uitleg !== "" ? uitleg : titel
                            o: paneel.r.o
                            zweef: paneel.zweefKleur
                            vol: paneel.actiefVlak
                            maat: paneel.knopMaat
                            breedte: Math.round(paneel.knopMaat * 0.75)
                            straal: 8
                            // Aanwijzen: de naam van de app en wat hij te zeggen heeft (de tooltip van de app).
                            onAanwijzen: aan => paneel.wijsAan(vakKnop, aan)
                            // Links klikken (of Enter): de app openen; wil hij alleen een menu, dan dat menu. De MouseArea
                            // van PaneelKnop ligt bovenop en vangt de linkerknop: daarom hier, niet in de MouseArea eronder
                            // (anders deed links klikken niets, gevonden 2026-12-07).
                            // An open Start or menu closes first, as for the apps on the taskbar (the click goes to the
                            // bar, not to the catch layer).
                            onGeklikt: {
                                paneel.r.sluitAlles()
                                const x = paneel.plekVan(vakKnop, 0)
                                const y = paneel.vakY()
                                if (!systeemvak.activeer(vakKnop.index, x, y))
                                    paneel.r.vakMenu(paneel.screen, x, vakKnop.sleutel)
                            }
                            onMenuRequested: {
                                vakKnop.aanwijzen(false)
                                paneel.r.sluitAlles()
                                paneel.r.vakMenu(paneel.screen, paneel.plekVan(vakKnop, 0), vakKnop.sleutel)
                            }
                            Image {
                                anchors.centerIn: parent
                                width: 16; height: 16
                                sourceSize.width: 32; sourceSize.height: 32
                                source: vakKnop.icoon
                            }
                            Rectangle {   // de app vraagt aandacht
                                visible: vakKnop.status === "NeedsAttention"
                                width: 6; height: 6; radius: 3
                                anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 6
                                color: paneel.r.o.accent
                            }
                            MouseArea {   // rechts: het menu van de app; middelste knop: zijn tweede actie; scrollen
                                anchors.fill: parent
                                acceptedButtons: Qt.RightButton | Qt.MiddleButton
                                onClicked: mouse => {
                                    if (mouse.button === Qt.RightButton) {
                                        vakKnop.menuRequested()
                                        return
                                    }
                                    vakKnop.aanwijzen(false)
                                    paneel.r.sluitAlles()
                                    systeemvak.secundair(vakKnop.index, paneel.plekVan(vakKnop, 0), paneel.vakY())
                                }
                                onWheel: wheel => {
                                    const notches = paneel.wheelNotches(vakKnop, wheel.angleDelta.y)
                                    if (notches !== 0)
                                        systeemvak.scroll(vakKnop.index, notches)
                                }
                            }
                        }
                    }
                }

                // Het snelmenu: één knop met de icoontjes van internet, geluid en (op een laptop) de batterij.
                PaneelKnop {
                    id: snelKnop
                    objectName: "snelKnop"
                    anchors.verticalCenter: parent.verticalCenter
                    naam: paneel.r.tr("Snelmenu", "Quick menu") + (statusTekst !== "" ? ": " + statusTekst : "")
                    actief: paneel.r.open === "snel" && paneel.r.zelfdeScherm(paneel.r.menuScherm, paneel.screen)
                    o: paneel.r.o
                    zweef: paneel.zweefKleur
                    vol: paneel.actiefVlak
                    maat: paneel.knopMaat
                    breedte: icoontjes.implicitWidth + 24   // 12 px on each side (the design)
                    // Aanwijzen: hoe het ervoor staat, in woorden, elk op een eigen regel (Internet via wifi, Volume 60%).
                    uitleg: statusTekst !== "" ? statusTekst.split(", ").map(d => d.charAt(0).toUpperCase() + d.slice(1)).join("\n")
                                               : paneel.r.tr("Snelmenu", "Quick menu")
                    onAanwijzen: aan => paneel.wijsAan(snelKnop, aan)
                    onGeklikt: paneel.r.toon("snel", paneel.screen)
                    // Scrollen op de knop: het volume harder of zachter (zoals Windows).
                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: event => {
                            const v = paneel.status.volume
                            const notches = paneel.wheelNotches(snelKnop, event.angleDelta.y)
                            if (typeof v !== "number")
                                return
                            const nieuw = Math.max(0, Math.min(100, v + 5 * notches))
                            if (nieuw === v)
                                return
                            paneel.r.trayStatus = Object.assign({}, paneel.status, { volume: nieuw })
                            paneel.r.snelZet("volume", nieuw)
                        }
                    }
                    readonly property string internetIcoon: {
                        const s = paneel.status
                        // A cable connection: a screen with a cable, like Windows 11 (bugos-internet), not KDE's RJ45 socket, which is an unclear box this small.
                        if (s.internet === "kabel") return "bugos-internet"
                        if (s.internet === "wifi") return "network-wireless"
                        if (s.internet === "mobiel") return "network-mobile-100"   // a SIM card, or a phone over Bluetooth
                        if (s.internet === "geen") return s.wifi === true ? "network-wireless-disconnected" : "network-offline"
                        return s.wifi === true ? "network-wireless" : "bugos-internet"
                    }
                    readonly property string geluidIcoon: {
                        const v = paneel.status.volume
                        if (typeof v !== "number") return ""
                        if (paneel.status.stil === true || v === 0) return "audio-volume-muted"
                        return v < 34 ? "audio-volume-low" : v < 67 ? "audio-volume-medium" : "audio-volume-high"
                    }
                    readonly property string batterijIcoon: {
                        const b = paneel.status.batterij
                        if (typeof b !== "number") return ""
                        const stap = Math.max(0, Math.min(100, Math.round(b / 20) * 20))
                        return "battery-" + ("00" + stap).slice(-3) + (paneel.status.laadt === true ? "-charging" : "")
                    }
                    readonly property string statusTekst: {
                        const s = paneel.status, delen = []
                        if (s.internet === "kabel") delen.push(paneel.r.tr("internet via de kabel", "internet over cable"))
                        else if (s.internet === "wifi") delen.push(paneel.r.tr("internet via wifi", "internet over Wi-Fi"))
                        else if (s.internet === "mobiel") delen.push(paneel.r.tr("mobiel internet", "mobile internet"))
                        else if (s.internet === "geen") delen.push(paneel.r.tr("geen internet", "no internet"))
                        if (typeof s.volume === "number")
                            delen.push(s.stil === true ? paneel.r.tr("geluid uit", "muted") : paneel.r.tr("volume ", "volume ") + s.volume + "%")
                        if (typeof s.batterij === "number")
                            delen.push(paneel.r.tr("batterij ", "battery ") + s.batterij + "%")
                        return delen.join(", ")
                    }
                    Row {
                        id: icoontjes
                        anchors.centerIn: parent
                        spacing: 10
                        Repeater {
                            model: [snelKnop.internetIcoon, snelKnop.geluidIcoon, snelKnop.batterijIcoon].filter(n => n !== "")
                            Image {
                                required property string modelData
                                // 16 px, asked at exactly that size: the icon theme's 16 px drawings, with crisp 1 px lines
                                // (Qt Quick multiplies sourceSize by the screen's scale, so at 200 % it asks 32). The
                                // battery is 18 (the design).
                                readonly property int maat: modelData.indexOf("battery") === 0 ? 18 : 16
                                anchors.verticalCenter: parent.verticalCenter
                                width: maat; height: maat
                                sourceSize.width: maat; sourceSize.height: maat
                                // Line icons in the taskbar's text colour (light on dark; Pictogram in main.cpp).
                                source: "image://icon/" + modelData + "?kleur=" + String(paneel.r.o.tekst).slice(-6)
                            }
                        }
                    }
                }

                // The clock: the time (medium weight) over a short date in grey ("wo 9 dec.", "Wed 9 Dec"), like the
                // design. A click opens the notifications above the calendar (Windows 11); the number of new ones is a
                // red badge next to the time, Do not disturb a struck-through bell.
                PaneelKnop {
                    id: klok
                    objectName: "klok"
                    anchors.verticalCenter: parent.verticalCenter
                    readonly property int nieuw: meldingen.ongelezen
                    readonly property bool stil: paneel.r.doNotDisturb
                    naam: tijd.text + (datum.visible ? " " + datum.text : "")
                          + (nieuw === 1 ? ", " + paneel.r.tr("1 nieuwe melding", "1 new notification")
                             : nieuw > 1 ? ", " + paneel.r.tr("%1 nieuwe meldingen", "%1 new notifications").arg(nieuw) : "")
                    actief: paneel.r.open === "kalender" && paneel.r.zelfdeScherm(paneel.r.menuScherm, paneel.screen)
                    o: paneel.r.o
                    zweef: paneel.zweefKleur
                    vol: paneel.actiefVlak
                    maat: paneel.knopMaat
                    breedte: klokInhoud.implicitWidth + 20
                    // Pointing at it: the whole date in words, as the region writes it ("maandag 7 december 2026", "Monday,
                    // December 7, 2026"), like Windows.
                    uitleg: longDate(nu)
                    function longDate(d) { return d.toLocaleDateString(Qt.locale(), Locale.LongFormat) }
                    onAanwijzen: aan => paneel.wijsAan(klok, aan)
                    onGeklikt: paneel.r.toon("kalender", paneel.screen)
                    property date nu: new Date()
                    Timer { interval: 1000; repeat: true; running: true; triggeredOnStart: true; onTriggered: klok.nu = new Date() }
                    // Settings > Taskbar > Clock: time and date (two lines), time only, or with seconds. The tooltip with the
                    // whole date stays in every mode.
                    readonly property string stand: paneel.stijl.klok
                    // The short date (korteDatum): "wo 9 dec." in Dutch (CLDR's abbreviated month has a full stop, Qt leaves it
                    // off), "Wed 9 Dec" in English, and "Wed Dec 9" in a region that writes the month before the day.
                    // 14:05 or 2:05 PM: the short time format of the system (Settings > Formats sets LC_TIME); with
                    // seconds, ":ss" after the minutes in that same format.
                    function tijdTekst(d, seconden) {
                        const vorm = Qt.locale().timeFormat(Locale.ShortFormat)
                        return Qt.formatTime(d, seconden ? vorm.replace("mm", "mm:ss") : vorm)
                    }
                    function korteDatum(d) {
                        const l = Qt.locale()
                        let maand = l.monthName(d.getMonth(), Locale.ShortFormat)
                        if (l.name.indexOf("nl") === 0 && maand !== l.monthName(d.getMonth(), Locale.LongFormat)
                                && !maand.endsWith("."))
                            maand += "."
                        const dayFirst = /(^|[^d])d{1,2}[^d].*M/.test(l.dateFormat(Locale.LongFormat))
                        return l.dayName(d.getDay(), Locale.ShortFormat) + " "
                               + (dayFirst ? d.getDate() + " " + maand : maand + " " + d.getDate())
                    }
                    Row {
                        id: klokInhoud
                        anchors.centerIn: parent
                        spacing: 8
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2   // line height about 1.3 at 12 px
                            Text { id: tijd; objectName: "klokTijd"; anchors.right: parent.right; text: klok.tijdTekst(klok.nu, klok.stand === "seconden"); textFormat: Text.PlainText; color: paneel.r.o.tekst; font.pixelSize: Math.round(12 * paneel.r.schaal); font.weight: Font.Medium }
                            Text { id: datum; objectName: "klokDatum"; visible: klok.stand !== "tijd"; anchors.right: parent.right; text: klok.korteDatum(klok.nu); textFormat: Text.PlainText; color: paneel.r.o.tekst2; font.pixelSize: Math.round(12 * paneel.r.schaal) }
                        }
                        // New notifications: their number on a small red badge.
                        Rectangle {
                            objectName: "klokTeller"
                            visible: klok.nieuw > 0
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.max(height, teller.implicitWidth + 10); height: Math.round(18 * paneel.r.schaal); radius: height / 2
                            color: paneel.r.o.accent
                            Text { id: teller; anchors.centerIn: parent; text: klok.nieuw > 9 ? "9+" : klok.nieuw; textFormat: Text.PlainText; color: paneel.r.o.accentTekst; font.pixelSize: Math.round(12 * paneel.r.schaal); font.bold: true }
                        }
                        // Do not disturb: the struck-through bell, in grey.
                        Image {
                            objectName: "klokStil"
                            visible: klok.stil && klok.nieuw === 0
                            anchors.verticalCenter: parent.verticalCenter
                            width: 16; height: 16
                            sourceSize.width: 16; sourceSize.height: 16
                            source: visible ? "image://icon/notifications-disabled?kleur=" + String(paneel.r.o.tekst2).slice(-6) : ""
                        }
                    }
                }

                // No 'Show desktop' strip at the far right any more (2026-12): it looked like a button that did nothing, and
                // with true black the desktop it showed was just black. Win+D and right-click > Show desktop still do it.
                // A little room after the clock, so it does not touch the edge of the screen (a floating bar or a dock
                // already keeps its own margin).
                Item { width: paneel.vast ? 6 : 0; height: parent.height }
            }
        }
    }
}
