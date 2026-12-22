// Window previews above a taskbar button, like Windows 11. Hover an app with windows: after a moment a card appears
// above its button with, for each window of the app, its title with the app icon, a live picture of the window and a
// close button. Click a picture: that window comes to the front. The close button or a middle click: that window
// closes. Moving from one button to the next while a preview is open shows the next one at once.
//
//   request(preview, x, screen, source, owner)   the mouse is on a button (Takenlijst.qml previewRequest)
//   request(null, x, screen, source, owner)      the mouse left that button
//   update(owner, preview, x)                    the shown app changed: a window closed or opened, a new title
//   hide()                                       put it away now (a click on the taskbar, a menu opens)
// preview: { appName, icon, windows: [{ key, uuid, title, row, child, minimized, active, excluded }] }.
// owner: the task list that asked; it gets windowAction(action, row, child) and previewClosed().
//
// The live picture (LiveThumbnail.qml) comes from KWin over PipeWire, one stream per card, only while the card is on
// screen. It is in a file of its own, loaded by a Loader: without the PipeWire QML module (kpipewire) only that file
// fails, and the card shows the app icon large instead; without KWin's screencast protocol no stream comes, and after
// three windows the cards stop asking. The shell itself must always load. The app icon (AppIcon.qml, Kirigami) is
// loaded the same way.
import QtQuick
import QtQuick.Window

LaagVenster {
    id: preview
    objectName: "windowPreview"
    property var r                                  // Shell.qml (root): colours, scale, which menu is open
    soort: "preview"
    // Takes the mouse (unlike the tooltip), never the focus.
    flags: Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus
    openAnimation: true
    openOrigin: r && r.paneelBoven ? Item.Top : Item.Bottom

    // Timing (Windows 11): wait a little before the first preview; leaving the button and the card for a moment
    // closes it.
    property int openDelay: 400
    property int closeDelay: 300

    property var shown: null        // what is on screen: { preview, x, screen, source, owner }
    property var pending: null      // what comes after openDelay
    readonly property bool cardHovered: cardHover.hovered
    // Live pictures: off for good once LiveThumbnail.qml could not be loaded (no kpipewire, no ScreencastingRequest),
    // or once KWin gave no stream for three windows in a row and never one before (the screencast protocol is not
    // offered to bugos-shell, or PipeWire is not running). Either way the cards keep the app icon and the journal
    // says why, once.
    property bool liveThumbnails: true
    property int streamTimeout: 3000
    property bool streamsWork: false   // KWin streamed a window at least once this session: never give up after that
    property int streamMisses: 0
    function streamStarted() {
        streamsWork = true
        streamMisses = 0
    }
    function streamMissing(minimized) {
        // A minimized window may legitimately have nothing to stream: it does not count.
        if (streamsWork || minimized || !liveThumbnails)
            return
        streamMisses++
        if (streamMisses >= 3) {
            liveThumbnails = false
            console.warn("BugOS shell: no live window thumbnails: KWin started no screencast stream for "
                         + streamMisses + " windows (zkde_screencast_unstable_v1 not offered to bugos-shell, "
                         + "or PipeWire not running); the previews show the app icon")
        }
    }
    property bool appIcons: true    // the same for AppIcon.qml (no Kirigami)
    function iconFailed(status) {
        if (status === Loader.Error && appIcons) {
            appIcons = false
            console.warn("BugOS shell: no app icons in the window previews (org.kde.kirigami missing)")
        }
    }

    function request(info, x, scherm, source, owner) {
        if (info === null) {
            // Qt reports 'the mouse is on the new button' before 'the mouse left the old one': only a leave of the
            // button that asked last counts.
            if (pending !== null && pending.source !== source)
                return
            pending = null
            openTimer.stop()
            if (shown !== null)
                closeTimer.restart()
            return
        }
        if (!r || r.open !== "")
            return
        pending = { preview: info, x: x, screen: scherm || r.hoofdScherm, source: source, owner: owner }
        closeTimer.stop()
        if (shown !== null)
            show(pending)            // already open: the next one at once
        else
            openTimer.restart()
    }
    function update(owner, info, x) {
        if (pending !== null && pending.owner === owner)
            pending = info ? Object.assign({}, pending, { preview: info, x: x }) : null
        if (shown === null || shown.owner !== owner)
            return
        if (!info || info.windows.length === 0) {
            hide()
            return
        }
        show(Object.assign({}, shown, { preview: info, x: x }))
    }
    // A menu opens (Start, the quick menu, a context menu): the card and its streams go away. Shell.qml's sluitAlles()
    // already does this; this also covers any other way 'open' is set.
    Connections {
        target: preview.r !== undefined ? preview.r : null
        ignoreUnknownSignals: true
        function onOpenChanged() {
            if (preview.r.open !== "" && (preview.shown !== null || preview.pending !== null))
                preview.hide()
        }
    }
    function hide() {
        openTimer.stop()
        closeTimer.stop()
        pending = null
        show(null)
    }
    function show(what) {
        const before = shown
        // A layer surface stays on the screen it was made on: to move to another screen, hide first.
        if (before !== null && what !== null && !(before.screen && what.screen && before.screen.name === what.screen.name))
            shown = null
        if (what !== null) {
            // Screen, cards, size and place first: the first frame is already in the right spot.
            if (what.screen)
                screen = what.screen
            windowList.sync(what.preview.windows)
            place(what)
        } else {
            windowList.clear()
            // A ListView drops its delegates at its next layout, and a hidden window lays out nothing: do it now, so
            // the cards (and their streams) go with the preview, not when the next one opens.
            cards.forceLayout()
        }
        shown = what
        if (what === null) {
            if (before !== null && before.owner && typeof before.owner.previewClosed === "function")
                before.owner.previewClosed()
        } else if (before !== null && before.source !== what.source) {
            switchAnim.restart()     // another app: its cards fade in
        }
    }
    Timer { id: openTimer; interval: preview.openDelay; onTriggered: if (preview.pending !== null) preview.show(preview.pending) }
    Timer {
        id: closeTimer
        interval: preview.closeDelay
        onTriggered: if (preview.pending === null && !preview.cardHovered) preview.hide()
    }
    onCardHoveredChanged: {
        if (cardHovered)
            closeTimer.stop()
        else if (shown !== null && pending === null)
            closeTimer.restart()
    }

    // Clicks on a card go back to the task list that asked.
    function act(action, i) {
        if (!shown || i < 0 || i >= windowList.count)
            return
        const w = windowList.get(i)
        if (shown.owner && typeof shown.owner.windowAction === "function")
            shown.owner.windowAction(action, w.row, w.child)
        if (action === "activate")
            hide()
    }

    // The windows, kept as a ListModel and updated in place (by key): a card that stays keeps its live picture when
    // another window closes or a title changes, instead of starting a new stream.
    ListModel {
        id: windowList
        function sync(windows) {
            const keys = windows.map(w => w.key)
            for (let i = count - 1; i >= 0; i--)
                if (keys.indexOf(get(i).key) < 0)
                    remove(i)
            for (let i = 0; i < windows.length; i++) {
                const w = windows[i]
                const data = { key: String(w.key), uuid: String(w.uuid || ""), title: String(w.title || ""),
                               row: w.row, child: w.child, minimized: w.minimized === true,
                               active: w.active === true, excluded: w.excluded === true }
                let at = -1
                for (let j = i; j < count; j++) {
                    if (get(j).key === data.key) {
                        at = j
                        break
                    }
                }
                if (at < 0) {
                    insert(i, data)
                } else {
                    if (at !== i)
                        move(at, i, 1)
                    set(i, data)
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------- size and place
    readonly property real s: r ? r.schaal : 1
    readonly property int pad: Math.round(6 * s)
    readonly property int gap: Math.round(4 * s)
    readonly property int headerHeight: Math.round(32 * s)
    // Up to five windows side by side at full size; more get smaller cards (never too small to read).
    readonly property int cardWidth: {
        const n = Math.max(1, windowList.count)
        const full = Math.round(216 * s)
        const room = (screen ? screen.width : 1280) - 16 - 2 * pad
        const fit = Math.floor((room - gap * (n - 1)) / n)
        return Math.max(Math.round(112 * s), Math.min(n > 5 ? Math.floor(full * 5 / n) : full, fit))
    }
    readonly property int thumbHeight: Math.round(cardWidth * 0.6)
    readonly property int cardHeight: headerHeight + thumbHeight + pad

    // Width from the number of cards (not from the list's layout, which comes a frame later); scrolls when they do not fit.
    width: Math.min(windowList.count * (cardWidth + gap) - gap, (screen ? screen.width : 1280) - 16 - 2 * pad) + 2 * pad
    height: cardHeight + 2 * pad
    visible: shown !== null && r !== undefined && r.open === ""

    // Above the taskbar (below a bar at the top), in the middle of the button, never off the screen (as the tooltip).
    function place(what) {
        const d = what || shown
        if (!d || !r)
            return
        const sw = screen ? screen.width : 1280
        const sh = screen ? screen.height : 800
        // The bar and its margin (a floating bar keeps off the edge): above it, or below a bar at the top.
        const room = typeof r.paneelRuimte === "number" ? r.paneelRuimte : r.paneelHoogte
        schil.plaats(preview, Math.round(Math.max(8, Math.min(d.x - width / 2, sw - width - 8))),
                     Math.round(r.paneelBoven === true ? room + 8 : sh - room - height - 8))
    }
    onWidthChanged: place()
    onHeightChanged: place()

    // ------------------------------------------------------------------------------------- the card
    Rectangle {
        id: card
        objectName: "previewCard"
        anchors.fill: parent
        radius: r ? r.o.rKnop : 8
        color: r ? r.o.surface : "white"
        border.color: r ? r.o.rand : "#E6E2E2"
        HoverHandler { id: cardHover }

        ListView {
            id: cards
            objectName: "previewCards"
            x: preview.pad
            y: preview.pad
            width: parent.width - 2 * preview.pad
            height: preview.cardHeight
            orientation: ListView.Horizontal
            spacing: preview.gap
            interactive: contentWidth > width
            boundsBehavior: Flickable.StopAtBounds
            clip: interactive
            model: windowList
            NumberAnimation {
                id: switchAnim
                target: cards
                property: "opacity"
                from: 0.3
                to: 1
                duration: Math.round(150 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1))
                easing.type: Easing.OutCubic
            }

            delegate: Rectangle {
                id: windowCard
                required property int index
                required property string title
                required property string uuid
                required property bool minimized
                required property bool active
                required property bool excluded
                objectName: "previewWindow"
                width: preview.cardWidth
                height: preview.cardHeight
                radius: preview.r ? preview.r.o.rKnop - 2 : 6
                color: windowHover.hovered ? (preview.r ? preview.r.o.knopHover : "#E8E4E4")
                     : active ? (preview.r ? preview.r.o.knop : "#F1EEEE") : "transparent"
                Behavior on color { ColorAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
                Accessible.role: Accessible.Button
                Accessible.name: title
                Accessible.onPressAction: preview.act("activate", index)
                readonly property bool live: thumbLoader.item !== null && thumbLoader.item.ready === true

                HoverHandler { id: windowHover }
                MouseArea {
                    objectName: "previewWindowArea"
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                    onClicked: mouse => preview.act(mouse.button === Qt.MiddleButton ? "close" : "activate", windowCard.index)
                }

                // The header: the app icon, the title, and the close button.
                Item {
                    id: header
                    width: parent.width
                    height: preview.headerHeight
                    Loader {
                        id: smallIcon
                        x: Math.round(8 * preview.s)
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.round(16 * preview.s)
                        height: width
                        active: preview.appIcons
                        source: "AppIcon.qml"
                        asynchronous: true
                        onStatusChanged: preview.iconFailed(status)
                        onLoaded: item.source = Qt.binding(() => preview.shown ? preview.shown.preview.icon : "")
                    }
                    Text {
                        objectName: "previewTitle"
                        anchors.left: smallIcon.right
                        anchors.leftMargin: Math.round(8 * preview.s)
                        anchors.right: closeButton.left
                        anchors.rightMargin: Math.round(4 * preview.s)
                        anchors.verticalCenter: parent.verticalCenter
                        text: windowCard.title !== "" ? windowCard.title : (preview.shown ? preview.shown.preview.appName : "")
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        maximumLineCount: 1
                        color: preview.r ? preview.r.o.tekst : "black"
                        font.pixelSize: Math.round(12 * preview.s)
                    }
                    // Close: shown while the card is hovered, red under the mouse (Windows 11).
                    Rectangle {
                        id: closeButton
                        objectName: "previewClose"
                        anchors.right: parent.right
                        anchors.rightMargin: Math.round(4 * preview.s)
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.round(24 * preview.s)
                        height: width
                        radius: preview.r ? preview.r.o.rKnop - 4 : 4
                        opacity: windowHover.hovered ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
                        color: closeArea.containsMouse ? (preview.r ? preview.r.o.accent : "#DE2F3E") : "transparent"
                        Accessible.role: Accessible.Button
                        Accessible.name: preview.r ? preview.r.tr("Venster sluiten", "Close window") : "Close window"
                        Accessible.onPressAction: preview.act("close", windowCard.index)
                        // Two thin drawn lines, as on a notification card (Melding.qml).
                        Repeater {
                            model: [45, -45]
                            Rectangle {
                                required property int modelData
                                anchors.centerIn: parent
                                width: Math.round(10 * preview.s)
                                height: 1.5 * preview.s
                                radius: height / 2
                                antialiasing: true
                                rotation: modelData
                                color: closeArea.containsMouse ? (preview.r ? preview.r.o.accentTekst : "white")
                                     : (preview.r ? preview.r.o.tekst2 : "#5D6270")
                            }
                        }
                        MouseArea {
                            id: closeArea
                            objectName: "previewCloseArea"
                            anchors.fill: parent
                            hoverEnabled: true
                            acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                            onClicked: preview.act("close", windowCard.index)
                        }
                    }
                }

                // The picture: live from KWin when it can, else the app icon large (a minimized window, no PipeWire).
                Rectangle {
                    id: thumbArea
                    x: preview.pad
                    y: preview.headerHeight
                    width: parent.width - 2 * preview.pad
                    height: preview.thumbHeight
                    radius: preview.r ? preview.r.o.rKnop - 4 : 4
                    color: windowCard.live ? "transparent" : (preview.r ? preview.r.o.achter : "#F6F5F5")
                    clip: true
                    Loader {
                        objectName: "previewBigIcon"
                        anchors.centerIn: parent
                        width: Math.round(Math.min(48 * preview.s, parent.height * 0.5))
                        height: width
                        visible: !windowCard.live
                        active: visible && preview.appIcons
                        source: "AppIcon.qml"
                        asynchronous: true
                        onStatusChanged: preview.iconFailed(status)
                        onLoaded: item.source = Qt.binding(() => preview.shown ? preview.shown.preview.icon : "")
                    }
                    Loader {
                        id: thumbLoader
                        objectName: "liveThumbnail"
                        anchors.fill: parent
                        // Only while the card is on screen: a hidden preview streams nothing.
                        active: preview.liveThumbnails && preview.visible && windowCard.uuid !== ""
                                && !windowCard.excluded
                        asynchronous: true
                        source: "LiveThumbnail.qml"
                        onLoaded: {
                            item.streamTimeout = preview.streamTimeout
                            item.streamStarted.connect(preview.streamStarted)
                            item.streamMissing.connect(() => preview.streamMissing(windowCard.minimized))
                            item.uuid = Qt.binding(() => windowCard.uuid)
                        }
                        onStatusChanged: {
                            if (status === Loader.Error && preview.liveThumbnails) {
                                preview.liveThumbnails = false
                                console.warn("BugOS shell: no live window thumbnails (org.kde.pipewire or "
                                             + "ScreencastingRequest missing); the previews show the app icon")
                            }
                        }
                    }
                }
            }
        }
    }
}
