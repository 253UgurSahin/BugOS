/*
    BugOS overview: all open windows side by side, like Task View in Windows.

    A KWin effect written in QML (metadata.json: X-Plasma-API declarativescript). It replaces KDE's Overview, which
    build_files/style.sh switches off. Opens with:
      - the shortcut of KDE's Overview (the action is called "Overview" here too, so the key someone set stays:
        Meta+W by default),
      - Meta+Tab, like Task View in Windows,
      - four fingers up on the touchpad (four fingers down closes it).
    On every screen: the wallpaper, dimmed; a search field; the windows of that screen and desktop as big previews in
    rows, each with its icon and title. Click a window (or pick one with the arrow keys and press Enter) to go to it;
    the round button on a window closes it, and so does a middle click. Typing searches the window titles. Escape, or a
    click next to the windows, closes the overview.

    What KWin gives us (org.kde.kwin 3.0, Plasma 6.5): SceneEffect (visible, delegate: one per screen),
    SceneView.screen (attached: the screen of this view), ShortcutHandler, SwipeGestureHandler, WindowModel and
    WindowFilterModel (role "window"), WindowThumbnail (client), DesktopBackground and the Workspace singleton
    (activeWindow, currentDesktop, currentActivity). Window: caption, icon, minimized, closeable, width, height,
    skipSwitcher, closeWindow(). Tested by tools/test_overview.py with stand-ins.
*/
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.kwin as KWin
import org.kde.plasma.workspace.dbus as DBus

KWin.SceneEffect {
    id: effect

    readonly property bool dutch: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return dutch ? nl : en }

    readonly property color accent: "#DE2F3E"

    // KWin sends a shortcut again and again while its key is down: open or close only once, until the key goes up (B752). The open
    // overview sees that. A closed one does not: then it has gone up when no shortcut came for longer than the longest repeat
    // delay in Settings > Keyboard (1 second).
    property bool keyDown: false
    readonly property Timer quiet: Timer { interval: 1200; onTriggered: effect.keyDown = false }
    property int views: 0        // on the screen now: none when KWin did not start the effect, because another one was open
    function toggle() {
        if (!keyDown) {
            const open = effect.visible && views > 0;
            effect.visible = false;
            effect.visible = !open;
        }
        keyDown = true;
        quiet.restart();
    }

    // Lay out windows (sizes: [{w, h}], or null for a window that is not shown) in rows inside a box of width x
    // height. Tries every number of rows, fills each row up to its share of the total width-to-height ratio, never
    // makes a window bigger than it is, and keeps the layout that shows the most window. Returns [{x, y, w, h, row}]
    // for the previews (labels go below them); a window that is not shown gets an empty place.
    function arrange(all, width, height, gap, label) {
        const shown = [];
        all.forEach((s, i) => { if (s) shown.push(i); });
        const placed = layoutRows(shown.map(i => all[i]), width, height, gap, label);
        const result = all.map(() => ({ x: 0, y: 0, w: 0, h: 0, row: -1 }));
        shown.forEach((i, k) => { result[i] = placed[k]; });
        return result;
    }
    function layoutRows(sizes, width, height, gap, label) {
        const n = sizes.length;
        if (n === 0 || width <= 0 || height <= 0) {
            return [];
        }
        const ratios = sizes.map(s => Math.min(4, Math.max(0.3, s.w / Math.max(1, s.h))));
        const total = ratios.reduce((a, b) => a + b, 0);
        let best = null;
        for (let rows = 1; rows <= n; rows++) {
            const lines = [];
            let current = [];
            let sum = 0;
            for (let i = 0; i < n; i++) {
                current.push(i);
                sum += ratios[i];
                const remaining = n - i - 1;
                if (sum >= total / rows && remaining > 0 && lines.length < rows - 1) {
                    lines.push(current);
                    current = [];
                    sum = 0;
                }
            }
            if (current.length) {
                lines.push(current);
            }
            const rowSpace = (height - gap * (lines.length - 1)) / lines.length - label;
            if (rowSpace <= 20) {
                continue;
            }
            let area = 0;
            const placed = lines.map(line => {
                const lineRatio = line.reduce((a, i) => a + ratios[i], 0);
                const fit = Math.min(rowSpace, (width - gap * (line.length - 1)) / lineRatio);
                const items = line.map(i => {
                    const h = Math.min(fit, sizes[i].h);
                    const w = h * ratios[i];
                    area += w * h;
                    return { index: i, w: w, h: h };
                });
                return { items: items, h: Math.max(...items.map(it => it.h)) };
            });
            if (!best || area > best.area) {
                best = { area: area, lines: placed };
            }
        }
        if (!best) {
            return sizes.map(() => ({ x: 0, y: 0, w: 0, h: 0, row: 0 }));
        }
        const result = new Array(n);
        const usedHeight = best.lines.reduce((a, l) => a + l.h + label, 0) + gap * (best.lines.length - 1);
        let y = (height - usedHeight) / 2;
        best.lines.forEach((line, row) => {
            const lineWidth = line.items.reduce((a, it) => a + it.w, 0) + gap * (line.items.length - 1);
            let x = (width - lineWidth) / 2;
            for (const it of line.items) {
                result[it.index] = { x: x, y: y + (line.h - it.h) / 2, w: it.w, h: it.h, row: row };
                x += it.w + gap;
            }
            y += line.h + label + gap;
        });
        return result;
    }

    KWin.ShortcutHandler {
        name: "Overview"
        text: effect.tr("Overzicht aan/uit", "Toggle Overview")
        sequence: "Meta+W"
        onActivated: effect.toggle()
    }
    KWin.ShortcutHandler {
        name: "BugOS Task View"
        text: effect.tr("Overzicht aan/uit (zoals Taakweergave)", "Toggle Overview (like Task View)")
        sequence: "Meta+Tab"
        onActivated: effect.toggle()
    }
    // Close just before the screen locks, as KDE's own overview does. Else its last picture, with your windows in it, stays on the
    // screen in place of the lock screen (B750).
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.kde.screensaver"
        path: "/ScreenSaver"
        iface: "org.kde.screensaver"
        function dbusAboutToLock() { effect.visible = false }
    }
    KWin.SwipeGestureHandler {
        direction: KWin.SwipeGestureHandler.Up
        fingerCount: 4
        onActivated: effect.visible = true
    }
    KWin.SwipeGestureHandler {
        direction: KWin.SwipeGestureHandler.Down
        fingerCount: 4
        onActivated: effect.visible = false
    }

    delegate: FocusScope {
        id: view
        objectName: "overviewView"
        focus: true

        readonly property var screen: KWin.SceneView.screen
        // The letter size (Settings > Accessibility > Large text); a new view reads it again.
        readonly property real textScale: Qt.application.font.pointSize > 0
            ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1
        readonly property int gap: 28
        readonly property int pillHeight: Math.round(28 * textScale)     // the title under a preview
        readonly property int labelHeight: pillHeight + 10
        property int selected: -1
        property var marked: null        // the window at 'selected': its number changes when others come or go before it
        property var places: []
        property var pointer: null       // where the mouse was last
        opacity: 0
        Component.onCompleted: { opacity = 1; effect.views++; }
        Component.onDestruction: effect.views--
        Keys.onReleased: effect.keyDown = false
        // 160 ms, and nothing with Animation effects off (Settings > Accessibility): longDuration follows that setting.
        Behavior on opacity { NumberAnimation { duration: Math.round(Kirigami.Units.longDuration * 0.8); easing.type: Easing.OutCubic } }

        function close() { effect.visible = false }
        function activate(window) {
            if (!window) {
                return;
            }
            if (window.minimized) {
                window.minimized = false;
            }
            KWin.Workspace.activeWindow = window;
            close();
        }
        function windowAt(i) {
            const card = cards.itemAt(i);
            return card ? card.window : null;
        }
        onSelectedChanged: marked = windowAt(selected)
        // Is there a preview at this number? The taskbar and the wallpaper are in KWin's list too, but keep out of sight.
        function shown(i) {
            return places[i] !== undefined && places[i].row >= 0;
        }
        function relayout() {
            const sizes = [];
            for (let i = 0; i < cards.count; i++) {
                const window = windowAt(i);
                sizes.push(window && !window.skipSwitcher ? { w: window.width, h: window.height } : null);
            }
            places = effect.arrange(sizes, area.width, area.height, gap, labelHeight);
            const windows = sizes.map((size, i) => windowAt(i));
            if (selected < 0 || windows.indexOf(null) >= 0) {
                return;                  // nothing marked, or not every preview is there yet
            }
            let now = windows.indexOf(marked);
            if (now < 0) {               // it is gone: the next one, or the last
                const seen = windows.map((window, i) => shown(i));
                now = seen.indexOf(true, selected) >= 0 ? seen.indexOf(true, selected) : seen.lastIndexOf(true);
            }
            selected = now;
            marked = windowAt(now);
        }
        // The next shown window (step 1) or the previous one (step -1), going round.
        function step(direction) {
            const n = cards.count;
            for (let k = 1; k <= n; k++) {
                const i = ((selected < 0 ? (direction > 0 ? -1 : 0) : selected) + direction * k + n * k) % n;
                if (shown(i)) {
                    selected = i;
                    return;
                }
            }
        }
        // Up or down a row: the window in that row whose middle is closest.
        function moveRow(direction) {
            if (cards.count === 0) {
                return;
            }
            if (selected < 0) {
                step(1);
                return;
            }
            const here = places[selected];
            const row = here.row + direction;
            let best = -1;
            let distance = 1e9;
            places.forEach((p, i) => {
                const d = Math.abs((p.x + p.w / 2) - (here.x + here.w / 2));
                if (p.row === row && d < distance) {
                    best = i;
                    distance = d;
                }
            });
            if (best >= 0) {
                selected = best;
            }
        }

        // The mouse marks the window it moves to, not one that comes under it when the previews move (a search).
        function follow(area, index) {
            const place = area.mapToItem(null, area.mouseX, area.mouseY);
            const moved = pointer !== null && Math.abs(place.x - pointer.x) + Math.abs(place.y - pointer.y) > 0.5;
            pointer = place;
            if (moved) {
                selected = index;
            }
        }

        // The wallpaper, dimmed, so the windows stand out.
        KWin.DesktopBackground {
            anchors.fill: parent
            outputName: view.screen ? view.screen.name : ""
            activity: KWin.Workspace.currentActivity
            desktop: KWin.Workspace.currentDesktop
        }
        Rectangle {
            anchors.fill: parent
            objectName: "overviewDim"
            // True black (OLED, Settings > Appearance): the colour scheme BugOSBlack makes Kirigami's window colour
            // pure black. Then dim with pure black too, so the black wallpaper stays #000000 (this tint would lift it).
            color: Kirigami.Theme.backgroundColor.hslLightness < 0.02 ? "#000000" : "#0B0C10"
            opacity: 0.55
        }
        // A click next to the windows closes the overview (Escape does the same).
        MouseArea {
            anchors.fill: parent
            Accessible.ignored: true
            onClicked: view.close()
        }

        // Search: typing anywhere goes here (it has the keyboard).
        Rectangle {
            id: searchBox
            objectName: "overviewSearch"
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.topMargin: 40
            width: Math.min(480, parent.width - 80)
            height: 44
            radius: 22
            color: Qt.rgba(1, 1, 1, search.activeFocus ? 0.20 : 0.14)
            border.width: 1
            border.color: Qt.rgba(1, 1, 1, 0.22)

            // A click on the field stays in the field (the click area behind it would close the overview).
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.IBeamCursor
                Accessible.ignored: true   // the search field itself is what a screen reader reads
                onClicked: search.forceActiveFocus()
            }
            Kirigami.Icon {
                id: searchIcon
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                width: 18
                height: 18
                source: "edit-find"
                color: "#FFFFFF"
                isMask: true
            }
            TextInput {
                id: search
                objectName: "overviewSearchInput"
                anchors.left: searchIcon.right
                anchors.leftMargin: 10
                anchors.right: parent.right
                anchors.rightMargin: 18
                anchors.verticalCenter: parent.verticalCenter
                focus: true
                color: "#FFFFFF"
                selectionColor: effect.accent
                font.pixelSize: Math.round(15 * view.textScale)
                clip: true
                onTextChanged: {
                    if (text.length > 0) {
                        view.selected = -1;
                        view.step(1);
                    }
                }

                Text {
                    anchors.fill: parent
                    visible: search.text.length === 0
                    text: effect.tr("Zoek een venster", "Search for a window")
                    color: Qt.rgba(1, 1, 1, 0.65)
                    font: search.font
                    verticalAlignment: Text.AlignVCenter
                }

                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Escape) {
                        if (search.text.length > 0) {
                            search.text = "";
                        } else {
                            view.close();
                        }
                    } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                        if (view.selected < 0) {
                            view.step(1);
                        }
                        const card = cards.itemAt(view.selected);
                        view.activate(card ? card.window : null);
                    } else if (event.key === Qt.Key_Right || (event.key === Qt.Key_Tab && !(event.modifiers & Qt.ShiftModifier))) {
                        view.step(1);
                    } else if (event.key === Qt.Key_Left || event.key === Qt.Key_Backtab) {
                        view.step(-1);
                    } else if (event.key === Qt.Key_Down) {
                        view.moveRow(1);
                    } else if (event.key === Qt.Key_Up) {
                        view.moveRow(-1);
                    } else {
                        return;
                    }
                    event.accepted = true;
                }
            }
        }

        // The windows of this screen, on this desktop.
        Item {
            id: area
            anchors {
                left: parent.left
                right: parent.right
                top: searchBox.bottom
                bottom: parent.bottom
                leftMargin: 48
                rightMargin: 48
                topMargin: 28
                bottomMargin: 48
            }
            onWidthChanged: view.relayout()
            onHeightChanged: view.relayout()

            Repeater {
                id: cards
                model: KWin.WindowFilterModel {
                    windowModel: KWin.WindowModel {}
                    activity: KWin.Workspace.currentActivity
                    desktop: KWin.Workspace.currentDesktop
                    screenName: view.screen ? view.screen.name : ""
                    windowType: KWin.WindowFilterModel.Normal | KWin.WindowFilterModel.Dialog
                    minimizedWindows: true
                    filter: search.text
                }
                onCountChanged: view.relayout()

                delegate: Item {
                    id: card
                    objectName: "overviewWindow-" + index
                    required property var window
                    required property int index
                    readonly property var place: view.places[index] || ({ x: 0, y: 0, w: 0, h: 0 })
                    readonly property bool current: view.selected === index
                    readonly property bool hovered: mouse.containsMouse || closeMouse.containsMouse
                    visible: !window.skipSwitcher
                    x: place.x
                    y: place.y
                    width: place.w
                    height: place.h + view.labelHeight
                    Component.onCompleted: {
                        view.relayout();
                        if (window.active && !window.skipSwitcher && view.selected < 0) {
                            view.selected = index;
                        }
                    }

                    Rectangle {
                        id: ring
                        x: -5
                        y: -5
                        width: card.width + 10
                        height: card.place.h + 10
                        radius: 14
                        color: "transparent"
                        border.width: 3
                        border.color: card.current ? effect.accent : Qt.rgba(1, 1, 1, 0.55)
                        visible: card.current || card.hovered
                    }
                    KWin.WindowThumbnail {
                        id: thumbnail
                        width: card.width
                        height: card.place.h
                        client: card.window
                        opacity: card.window.minimized ? 0.6 : 1
                    }
                    MouseArea {
                        id: mouse
                        anchors.fill: thumbnail
                        hoverEnabled: true
                        Accessible.role: Accessible.Button
                        Accessible.name: card.window.caption
                        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                        onEntered: view.follow(mouse, card.index)
                        onPositionChanged: () => view.follow(mouse, card.index)
                        onClicked: event => {
                            if (event.button === Qt.MiddleButton) {
                                if (card.window.closeable) {
                                    card.window.closeWindow();
                                }
                            } else {
                                view.activate(card.window);
                            }
                        }
                    }

                    // Icon and title, in a dark pill under the preview.
                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: card.place.h + 10
                        height: view.pillHeight
                        width: Math.min(card.width, titleRow.implicitWidth + 20)
                        radius: height / 2
                        color: card.current ? effect.accent : Qt.rgba(0, 0, 0, 0.45)

                        Row {
                            id: titleRow
                            anchors.centerIn: parent
                            spacing: 6
                            Kirigami.Icon {
                                width: 18
                                height: 18
                                anchors.verticalCenter: parent.verticalCenter
                                source: card.window.icon
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.min(implicitWidth, card.width - 44)
                                text: card.window.caption
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: "#FFFFFF"
                                font.pixelSize: Math.round(13 * view.textScale)
                                font.weight: Font.DemiBold
                            }
                        }
                    }

                    Rectangle {
                        id: closeButton
                        objectName: "overviewClose-" + card.index
                        visible: card.window.closeable && (card.hovered || card.current)
                        width: 30
                        height: 30
                        radius: 15
                        x: card.width - width / 2 - 6
                        y: -width / 2 + 6
                        color: closeMouse.containsMouse ? effect.accent : "#16171C"
                        border.width: 2
                        border.color: "#FFFFFF"

                        Kirigami.Icon {
                            anchors.centerIn: parent
                            width: 14
                            height: 14
                            source: "window-close"
                            color: "#FFFFFF"
                            isMask: true
                        }
                        MouseArea {
                            id: closeMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            Accessible.role: Accessible.Button
                            Accessible.name: effect.tr("Sluiten", "Close") + ": " + card.window.caption
                            onClicked: card.window.closeWindow()
                        }
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: !view.places.some((place, i) => view.shown(i))
                text: search.text.length > 0 ? effect.tr("Geen venster gevonden", "No window found")
                                             : effect.tr("Geen open vensters", "No open windows")
                color: "#FFFFFF"
                font.pixelSize: Math.round(18 * view.textScale)
            }
        }
    }
}
