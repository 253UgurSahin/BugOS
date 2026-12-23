/*
    BugOS Snap Assist: snap a window to one half (or a quarter) of the screen, and the free part of the screen shows
    your other windows. Click one (or pick it with the arrow keys and press Enter) and it fills that part. Like Snap
    Assist in Windows 11.

    A KWin effect written in QML (metadata.json: X-Plasma-API declarativescript), like bugos_overview. Why here and not
    in the shell: only KWin knows that a window was quick-tiled (the shell sees geometry, not tiles) and only KWin can
    put another window in a tile; a KWin effect also gets the keyboard and the pointer while it shows (a SceneEffect
    grabs both), so Escape, the arrow keys and a click outside work without taking focus from any window. A KWin script
    could not grab the keyboard without a window of its own.

    When it shows: KWin emits Window.quickTileModeChanged when a window goes into or out of a quick tile, whether it was
    dragged to a screen edge or corner or moved with Meta+arrow. After a short wait (the drag has ended, the window has
    its new size), the assist shows when all of these hold, else it stays away (console.debug says why):
      - the window is in a quick tile now: window.tile is one of the 8 children of that screen's quick root tile (the
        two vertical halves, the two horizontal halves and the four quarters; KWin's QuickRootTile, src/tiles), not a
        tile of KDE's custom tiling (Workspace.rootTile);
      - it is the active window, it is not being moved or resized, and it did not just open (window rules);
      - snapping by dragging is on (KWin.Options.electricBorderTiling: Settings > Multitasking > Snap windows);
      - no fullscreen window is on any screen: a SceneEffect covers every screen, so a fullscreen game or video is
        never covered or slowed down;
      - no desktop, activity or screen change in the last second (KWin moves tiled windows itself then);
      - a part of the layout is free (freeZone) and at least one other window can go there (candidates).
    While it shows, the screens look as they are: the wallpaper and every window drawn live in its place
    (KWin.WindowThumbnail at its frame geometry). The free part shows the wallpaper under a tint and a card per window.
    It goes away with Escape, a click outside the cards (a click on another window also activates that window), a
    window that becomes active or fullscreen, the snapped window leaving its tile, minimizing or closing, or a desktop
    or screen change. Choosing a window puts it in the free tile with Tile.manage() (what KWin itself does for
    Meta+arrow: it un-maximizes, remembers the old size and resizes), then activates it. That window is snapped as well,
    so a quarter layout fills one part after another, as in Windows.

    What KWin gives us (org.kde.kwin 3.0, KWin 6.8; checked against its source): SceneEffect (visible, delegate per
    screen, viewForScreen, activateView), SceneView.screen (name, geometry), WindowModel (role "window"),
    WindowThumbnail (client), DesktopBackground, the Options singleton (electricBorderTiling) and the Workspace singleton
    (activeWindow, currentDesktop, currentActivity, stackingOrder, rootTile, windowAt, windowActivated, windowAdded,
    windowRemoved, currentDesktopChanged, currentActivityChanged, screensChanged). Window: caption, icon, active,
    minimized, fullScreen, deleted, hidden, normalWindow, desktopWindow, skipSwitcher, resizeable, move, resize, output,
    desktops, onAllDesktops, activities, frameGeometry, tile, quickTileModeChanged. Tile: relativeGeometry,
    absoluteGeometry, parent, tiles, windows, manage(). Tested by tools/test_snap_assist.py with stand-ins.
*/
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.kwin as KWin
import org.kde.plasma.workspace.dbus as DBus

KWin.SceneEffect {
    id: effect

    // Light, dark or true black, from the colour scheme (the values of KLEUREN in bugos_ui.py, as in the switcher).
    property bool dark: true
    property bool black: false
    function followTheme(background) {
        dark = background.hslLightness < 0.5;
        black = background.hslLightness < 0.02;
    }
    readonly property color accent: dark ? "#EA3B4B" : "#DE2F3E"
    readonly property color tint: dark ? (black ? Qt.rgba(0, 0, 0, 0.82) : Qt.rgba(11 / 255, 11 / 255, 13 / 255, 0.70))
                                       : Qt.rgba(246 / 255, 245 / 255, 245 / 255, 0.72)
    readonly property color cardColor: dark ? (black ? "#0E0E10" : "#16171A") : "#FFFFFF"
    readonly property color cardHover: dark ? (black ? "#16171A" : "#1D1E22") : "#FBF9F9"
    readonly property color border: dark ? (black ? "#202125" : "#26272C") : "#E6E2E2"
    readonly property color textColor: dark ? "#EDEEF1" : "#16171C"

    // The assist now: the window that was snapped, the free tile, its rectangle (global, logical pixels), the screen
    // it is on, the windows to choose from (most recently used first) and the windows drawn behind it (bottom first).
    property var snapped: null
    property var zone: null
    property var zoneRect: ({ x: 0, y: 0, width: 0, height: 0 })
    property string screenName: ""
    property var suggestions: []
    property var scene: []

    // A window whose tile changed, waiting for the drag to end and the size to settle.
    property var pending: null
    property int pendingTries: 0
    property double quietUntil: 0
    readonly property int quietMs: 1000
    readonly property int settleMs: 150
    // Views on screen now. KWin does not start a SceneEffect while another full-screen effect runs; the watchdog
    // then sets visible back, so the assist never thinks it is showing when it is not.
    property int views: 0

    // ------------------------------------------------------------------------------------------------- helpers ---
    function list(l) {
        const out = [];
        if (l) {
            for (let i = 0; i < l.length; i++) {
                out.push(l[i]);
            }
        }
        return out;
    }
    function near(a, b) { return Math.abs(a - b) < 0.01 }
    function rel(tile) {
        const g = tile.relativeGeometry;
        return { x: g.x, y: g.y, w: g.width, h: g.height };
    }
    function rect(g) { return { x: g.x, y: g.y, width: g.width, height: g.height } }
    function overlaps(a, b) {
        return Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > 0.01
            && Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > 0.01;
    }
    function inside(p, r) { return p.x >= r.x && p.y >= r.y && p.x < r.x + r.width && p.y < r.y + r.height }
    function onCurrentDesktop(w) {
        return w.onAllDesktops || list(w.desktops).indexOf(KWin.Workspace.currentDesktop) >= 0;
    }
    function onCurrentActivity(w) {
        const a = list(w.activities);
        return a.length === 0 || a.indexOf(KWin.Workspace.currentActivity) >= 0;
    }
    // On screen now (not minimized, on this desktop and activity).
    function visibleNow(w) {
        return !!w && !w.deleted && !w.minimized && !w.hidden && onCurrentDesktop(w) && onCurrentActivity(w);
    }
    function anyFullscreen() {
        return list(KWin.Workspace.stackingOrder).some(w => w.fullScreen && visibleNow(w));
    }

    // The quick root tile of a screen: no parent, the 8 quick tiles as children, and not the custom tiling root.
    function isQuickRoot(root, window) {
        if (!root || root.parent || list(root.tiles).length !== 8) {
            return false;
        }
        const custom = typeof KWin.Workspace.rootTile === "function"
                     ? KWin.Workspace.rootTile(window.output, KWin.Workspace.currentDesktop) : null;
        return root !== custom;
    }
    function holdsWindow(tile) {
        return list(tile.windows).some(w => visibleNow(w));
    }

    // The free part of the layout next to a window that was just snapped (a Tile), or null. The layout is the screen's
    // quick tiles; a part is taken when a tile that overlaps it holds a window that is on screen. In order:
    //   a quarter: the other quarter in its column, then the half on the other side, then a quarter there;
    //   a left or right half: the other half, then a quarter in it;
    //   a top or bottom half: the other half, then a quarter in it.
    // Tiles are matched by their geometry relative to the screen, so a moved split (a resized tile) still works.
    function freeZone(window) {
        const mine = window ? window.tile : null;
        const root = mine ? mine.parent : null;
        if (!isQuickRoot(root, window)) {
            return null;
        }
        const zones = list(root.tiles).map(t => ({ tile: t, r: rel(t) }));
        const busy = zones.filter(z => z.tile === mine || holdsWindow(z.tile)).map(z => z.r);
        const r = rel(mine);
        const isQuarter = z => z.r.w < 0.99 && z.r.h < 0.99;
        const quarter = r.w < 0.99 && r.h < 0.99;
        const order = [];
        if (quarter) {
            order.push(...zones.filter(z => isQuarter(z) && near(z.r.x, r.x) && !near(z.r.y, r.y)));
        }
        if (quarter || r.h > 0.99) {
            order.push(...zones.filter(z => z.r.h > 0.99 && !near(z.r.x, r.x)));
            order.push(...zones.filter(z => isQuarter(z) && !near(z.r.x, r.x)).sort((a, b) => a.r.y - b.r.y));
        } else {
            order.push(...zones.filter(z => z.r.w > 0.99 && !near(z.r.y, r.y)));
            order.push(...zones.filter(z => isQuarter(z) && !near(z.r.y, r.y)).sort((a, b) => a.r.x - b.r.x));
        }
        const free = order.find(z => !busy.some(b => overlaps(b, z.r)));
        return free ? free.tile : null;
    }

    // The windows that can go in the free part: normal windows of this desktop and activity that Alt+Tab shows, also
    // minimized ones and ones on another screen, that KWin can resize and that are not fullscreen or already in this
    // layout. Most recently used (highest in the stacking order) first, as in Windows.
    function candidates(window) {
        const root = window.tile ? window.tile.parent : null;
        return list(KWin.Workspace.stackingOrder).reverse().filter(w =>
            w !== window && !w.deleted && w.normalWindow && !w.skipSwitcher && w.resizeable && !w.fullScreen
            && onCurrentDesktop(w) && onCurrentActivity(w)
            && !(w.tile && w.tile.parent === root && !w.minimized));
    }

    // What is drawn behind the assist: every window on screen now, bottom first (the wallpaper is drawn per screen).
    function sceneWindows() {
        return list(KWin.Workspace.stackingOrder).filter(w => visibleNow(w) && !w.desktopWindow);
    }

    // Why the assist does not show for this window now ("" when it does). Computes zone and suggestions on the way.
    function whyNot(window) {
        if (effect.visible) {
            return "it is already showing";
        }
        if (!KWin.Options.electricBorderTiling) {
            return "snapping windows is off";
        }
        if (Date.now() < quietUntil) {
            return "the desktop, activity or screens just changed";
        }
        if (!window.active) {
            return "the snapped window is not the active window";
        }
        if (anyFullscreen()) {
            return "a fullscreen window is on screen";
        }
        const z = freeZone(window);
        if (!z) {
            return "no free part of the screen next to it";
        }
        const c = candidates(window);
        if (c.length === 0) {
            return "no other window to suggest";
        }
        effect.zone = z;
        effect.suggestions = c;
        return "";
    }

    // ------------------------------------------------------------------------------------------------- actions ---
    function tileChanged(window, born) {
        if (!window || window.deleted) {
            return;
        }
        if (effect.visible) {
            if (window === effect.snapped) {
                dismiss();
            }
            return;
        }
        if (!window.tile || Date.now() - born < quietMs) {
            return;
        }
        pending = window;
        pendingTries = 0;
        settle.restart();
    }
    function tryShow(window) {
        if (!window || window.deleted || !window.tile) {
            return;
        }
        if (window.move || window.resize) {
            // Still being dragged: look again when it is let go.
            if (pendingTries++ < 40) {
                pending = window;
                settle.restart();
            }
            return;
        }
        const why = whyNot(window);
        if (why) {
            console.debug("bugos_snapassist: not shown for", window.caption + ":", why);
            return;
        }
        snapped = window;
        zoneRect = rect(zone.absoluteGeometry);
        screenName = window.output ? window.output.name : "";
        scene = sceneWindows();
        effect.visible = true;
        watchdog.restart();
    }
    function dismiss() {
        pending = null;
        snapped = null;
        effect.visible = false;
    }
    function choose(window) {
        const tile = zone;
        dismiss();
        if (!window || window.deleted || !tile) {
            return;
        }
        if (window.minimized) {
            window.minimized = false;
        }
        if (!tile.manage(window)) {
            console.warn("bugos_snapassist: KWin did not put", window.caption, "in the free part of the screen");
        }
        KWin.Workspace.activeWindow = window;
    }
    // A click outside the cards: away with the assist; a click on another window (outside the free part) also
    // activates that window, as using another window would.
    function clickedAt(point) {
        const snappedWindow = snapped;
        const inZone = inside(point, zoneRect);
        dismiss();
        if (inZone || typeof KWin.Workspace.windowAt !== "function") {
            return;
        }
        const hit = list(KWin.Workspace.windowAt(point, 1))[0];
        if (hit && hit !== snappedWindow && hit.normalWindow && !hit.deleted) {
            KWin.Workspace.activeWindow = hit;
        }
    }
    function forget(window) {
        if (!effect.visible) {
            return;
        }
        if (window === snapped) {
            dismiss();
            return;
        }
        suggestions = suggestions.filter(w => w !== window);
        scene = scene.filter(w => w !== window);
        if (suggestions.length === 0) {
            dismiss();
        }
    }
    function quiet() {
        quietUntil = Date.now() + quietMs;
        if (effect.visible) {
            dismiss();
        }
    }

    Timer {
        id: watchdog
        interval: 1000
        onTriggered: {
            if (effect.visible && effect.views === 0) {
                console.debug("bugos_snapassist: KWin did not show it (another full-screen effect runs)");
                effect.dismiss();
            }
        }
    }
    Timer {
        id: settle
        interval: effect.settleMs
        onTriggered: effect.tryShow(effect.pending)
    }

    // Every window: its quick tile, fullscreen and minimized state.
    Instantiator {
        model: KWin.WindowModel {}
        delegate: Connections {
            required property var window
            readonly property double born: Date.now()
            target: window
            function onQuickTileModeChanged() { effect.tileChanged(window, born) }
            function onFullScreenChanged() {
                if (effect.visible && window.fullScreen) {
                    effect.dismiss();
                }
            }
            function onMinimizedChanged() {
                if (effect.visible && window === effect.snapped && window.minimized) {
                    effect.dismiss();
                }
            }
        }
    }
    // Close just before the screen locks: the last picture of an effect stays on the screen (B750).
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.kde.screensaver"
        path: "/ScreenSaver"
        iface: "org.kde.screensaver"
        function dbusAboutToLock() { effect.dismiss() }
    }
    Connections {
        target: KWin.Workspace
        function onCurrentDesktopChanged() { effect.quiet() }
        function onCurrentActivityChanged() { effect.quiet() }
        function onScreensChanged() { effect.quiet() }
        function onWindowActivated(window) {
            if (effect.visible && window && window !== effect.snapped) {
                effect.dismiss();
            }
        }
        function onWindowAdded(window) {
            if (effect.visible) {
                effect.scene = effect.sceneWindows();
            }
        }
        function onWindowRemoved(window) { effect.forget(window) }
    }

    // ---------------------------------------------------------------------------------------------- per screen ---
    delegate: FocusScope {
        id: view
        objectName: "snapAssistView"
        focus: true

        readonly property var screen: KWin.SceneView.screen
        readonly property var area: screen && screen.geometry ? screen.geometry : ({ x: 0, y: 0, width: width, height: height })
        readonly property bool assistHere: !!screen && screen.name === effect.screenName
        // The colour scheme can only be read from an item; the colours themselves live on the effect.
        readonly property color themeBackground: Kirigami.Theme.backgroundColor
        onThemeBackgroundChanged: effect.followTheme(themeBackground)
        // The letter size (Settings > Accessibility > Large text); a new view reads it again.
        readonly property real textScale: Qt.application.font.pointSize > 0
            ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1
        readonly property int gap: 16
        readonly property int titleHeight: 34
        property int selected: 0
        readonly property var cells: grid(effect.suggestions.length, freePart.width - 2 * 24, freePart.height - 2 * 24)

        // Uniform cells for n windows in a box: the column count that gives the largest thumbnail (about 16:10 under
        // a title row), never wider than 340 px.
        function grid(n, w, h) {
            let best = { cols: 1, rows: 1, w: 0, h: 0 };
            for (let cols = 1; cols <= Math.max(1, n); cols++) {
                const rows = Math.ceil(Math.max(1, n) / cols);
                const cw = (w - gap * (cols - 1)) / cols;
                const ch = (h - gap * (rows - 1)) / rows;
                const tw = Math.min(cw, (ch - titleHeight) * 1.6, 340);
                if (tw > best.w + 0.5) {
                    best = { cols: cols, rows: rows, w: tw, h: tw / 1.6 + titleHeight };
                }
            }
            return best;
        }
        function move(step) {
            const n = effect.suggestions.length;
            if (n > 0) {
                selected = Math.max(0, Math.min(n - 1, selected + step));
            }
        }

        Component.onDestruction: effect.views--
        Component.onCompleted: {
            effect.views++;
            effect.followTheme(themeBackground);
            // The keyboard goes to the screen with the assist (KWin adds the view once this item is complete).
            Qt.callLater(() => {
                if (view.assistHere && typeof effect.viewForScreen === "function") {
                    const own = effect.viewForScreen(view.screen);
                    if (own) {
                        effect.activateView(own);
                    }
                }
            });
        }

        Keys.onPressed: event => {
            if (event.key === Qt.Key_Escape) {
                effect.dismiss();
            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                effect.choose(effect.suggestions[Math.min(selected, effect.suggestions.length - 1)]);
            } else if (event.key === Qt.Key_Right || (event.key === Qt.Key_Tab && !(event.modifiers & Qt.ShiftModifier))) {
                move(1);
            } else if (event.key === Qt.Key_Left || event.key === Qt.Key_Backtab) {
                move(-1);
            } else if (event.key === Qt.Key_Down) {
                move(cells.cols);
            } else if (event.key === Qt.Key_Up) {
                move(-cells.cols);
            } else {
                return;
            }
            event.accepted = true;
        }

        // This screen as it is: the wallpaper and every window in its place, live.
        KWin.DesktopBackground {
            anchors.fill: parent
            outputName: view.screen ? view.screen.name : ""
            activity: KWin.Workspace.currentActivity
            desktop: KWin.Workspace.currentDesktop
        }
        Repeater {
            model: effect.scene
            delegate: KWin.WindowThumbnail {
                required property var modelData
                client: modelData
                x: modelData.frameGeometry.x - view.area.x
                y: modelData.frameGeometry.y - view.area.y
                width: modelData.frameGeometry.width
                height: modelData.frameGeometry.height
            }
        }
        MouseArea {
            anchors.fill: parent
            Accessible.ignored: true   // a click next to the cards closes the assist; Escape does the same
            onClicked: mouse => effect.clickedAt(Qt.point(view.area.x + mouse.x, view.area.y + mouse.y))
        }

        // The free part: the wallpaper under a tint, and a card per window.
        Item {
            id: freePart
            objectName: "snapAssistZone"
            visible: view.assistHere
            x: effect.zoneRect.x - view.area.x
            y: effect.zoneRect.y - view.area.y
            width: effect.zoneRect.width
            height: effect.zoneRect.height
            clip: true
            opacity: 0
            Component.onCompleted: opacity = 1
            // 150 ms, and nothing with Animation effects off (Settings > Accessibility): longDuration follows that setting.
            Behavior on opacity { NumberAnimation { duration: Math.round(Kirigami.Units.longDuration * 0.75); easing.type: Easing.OutCubic } }

            KWin.DesktopBackground {
                x: -freePart.x
                y: -freePart.y
                width: view.width
                height: view.height
                outputName: view.screen ? view.screen.name : ""
                activity: KWin.Workspace.currentActivity
                desktop: KWin.Workspace.currentDesktop
            }
            Rectangle {
                anchors.fill: parent
                anchors.margins: 6
                radius: 12
                color: effect.tint
                border.width: 1
                border.color: effect.border
            }

            Grid {
                id: cardGrid
                anchors.centerIn: parent
                columns: view.cells.cols
                spacing: view.gap

                Repeater {
                    id: cards
                    model: effect.suggestions
                    delegate: Item {
                        id: cardItem
                        objectName: "snapAssistCard-" + index
                        required property var modelData
                        required property int index
                        readonly property bool current: view.selected === index
                        width: view.cells.w
                        height: view.cells.h

                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: -4
                            radius: 12
                            color: "transparent"
                            border.width: 2
                            border.color: effect.accent
                            visible: cardItem.current
                        }
                        Rectangle {
                            anchors.fill: parent
                            radius: 8
                            color: mouse.containsMouse ? effect.cardHover : effect.cardColor
                            border.width: 1
                            border.color: effect.border
                        }
                        Row {
                            x: 10
                            height: view.titleHeight
                            spacing: 8
                            Kirigami.Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                width: 16
                                height: 16
                                source: cardItem.modelData.icon
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                width: cardItem.width - 44
                                text: cardItem.modelData.caption
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: effect.textColor
                                font.pixelSize: Math.round(12 * view.textScale)
                            }
                        }
                        KWin.WindowThumbnail {
                            x: 8
                            y: view.titleHeight
                            width: cardItem.width - 16
                            height: cardItem.height - view.titleHeight - 8
                            client: cardItem.modelData
                            opacity: cardItem.modelData.minimized ? 0.6 : 1
                        }
                        MouseArea {
                            id: mouse
                            anchors.fill: parent
                            hoverEnabled: true
                            Accessible.role: Accessible.Button
                            Accessible.name: cardItem.modelData.caption
                            onEntered: view.selected = cardItem.index
                            onClicked: effect.choose(cardItem.modelData)
                        }
                    }
                }
            }
        }
    }
}
