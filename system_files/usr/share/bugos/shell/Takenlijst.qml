// De takenlijst op de taakbalk: vastgezette apps en open vensters, één knop per app (zoals Windows 11).
// Fase 1-2 (docs/STANDALONE.md): via libtaskmanager (org.kde.taskmanager), dat de vensterlijst van KWin leest.
// bugos-shell mag die lijst lezen (X-KDE-Wayland-Interfaces in bugos-shell.desktop). Paneel.qml laadt dit bestand met
// een Loader: is de module er niet (een test), dan blijft de takenlijst gewoon leeg.
//
// Right click on an app (like the jump lists of Windows): the files you last opened in it, its own actions (New private
// window), New window, Pin to taskbar and Start, Close window and End task. The shell draws the menu (menuVraag) and keeps
// the pinned apps in ~/.config/bugos/taakbalk.
//
// Drag files to an app: held for a moment its window comes to the front, dropped it opens them.
//
// The app's own number (unread messages) is a badge on its icon, and how far a download is a bar under it: 'entries'
// (shell/src/launcherentries.h).
//
// Drag to reorder (like Windows 11): press an app and move the mouse a little (dragThreshold); the button follows the
// mouse and the others slide aside to show where it lands. On release the model moves the task (TasksModel.move, in
// SortManual mode) and the new order of the pinned apps goes to the shell (reordered), which saves it in
// ~/.config/bugos/taakbalk. A running app that is not pinned keeps its new place for the session, as in Windows.
// Only the left button drags; a click, right click or middle click without moving works as before.
//
// Hover (like Windows 11): an app with windows asks the shell for a window preview (previewRequest: one card per window
// with its title and a live thumbnail; WindowPreview.qml shows it). The preview follows the model while it is open
// (previewUpdate: a window that closes or opens, a new title). A pinned app without windows gets its name as a
// tooltip (tooltipRequest). The cards call back with windowAction() to activate or close one window.
//
// Settings > Taskbar (Paneel.qml passes them on): namen shows an open app's window title next to its icon (a group:
// the app's name), at most maxNameWidth wide; groeperen false gives every window its own button (GroupDisabled), with
// the pinned app's place taken by its first window. Dragging works on the buttons' real places and widths, so it is
// the same with or without names. dodgeActive/dodgeRects/windowOverlaps: for "Smart" hiding, whether a window that
// shows on this desktop covers the bar (a third model, one row per window, read only for their Geometry).
//
// Sizes (the design of December 2026, on a 56 px bar): a button is knopBreedte x knopMaat (46 x 50) with radius 11;
// in it, a column of the icon's place (tegelMaat, 34) and, 4 px under it, the state: a 16 x 3 pill in actiefKleur for
// the app in front, a 5 x 3 dot in openKleur for an app that is open, nothing for a pinned app that is not. The app
// in front also gets a soft plate (actiefVlak). App icons are their own drawing, without a tile (docs/BRAND.md,
// December 2026: the owner chose line icons in the text colour over the design's light tile).
//
// Too many apps for the room (maxWidth, from Paneel.qml: up to the buttons on the right): the buttons first get
// narrower (down to minSqueeze), then the last ones move behind a "more apps" button at the end, which lists them in
// a menu, like Windows 11. Nothing ever runs under the tray or the clock.
//
// The keyboard: Tab reaches every app; Enter or Space does what a left click does, the Menu key or Shift+F10 opens
// its right-click menu.
//
// Recently used (Start): a click that starts a pinned app, and every new window of an app, tell the shell which app
// was used (appOpened, with 'applications:<id>.desktop'). The windows that were already open when the task list
// started (the shell restarted) do not count: they were not opened just now. New windows are noticed in a model of
// every window on every desktop (allWindows), not in the buttons' model: that one only has the current desktop, so
// switching desktops (or moving a window here) would look like windows opening.
import QtQuick
import QtQuick.Layouts
import QtQml.Models
import org.kde.taskmanager as TaskManager
import org.kde.kirigami as Kirigami

Row {
    id: lijst
    property var launchers: []
    property var startIds: []                // the apps pinned to Start (desktop ids), for the right-click menu
    property real knopMaat: 50                                    // the height of a button (the bar minus 6)
    readonly property real knopBreedte: Math.round(knopMaat * 0.92)   // 46: the width of a button without a name
    readonly property real tegelMaat: Math.round(knopMaat * 0.68)     // 34: the icon's place
    readonly property real icoonMaat: Math.round(knopMaat * 0.52)     // 26: the icon itself
    readonly property real straal: Math.round(knopMaat * 0.22)        // 11
    property real textScale: 1                                    // the letter size (Shell.qml)
    property color zweefKleur: "#0D000000"
    property color actiefVlak: "#14000000"   // de knop van het venster dat nu voor is
    property color actiefKleur: "#DE2F3E"    // the pill under the app in front (#FF6B78 on dark)
    property color openKleur: "#8A8F9A"      // the dot under an app that is open (#A3A8B4 on dark)
    readonly property color attentionPlate: Qt.rgba(actiefKleur.r, actiefKleur.g, actiefKleur.b, 0.3)   // see 'attention'
    property color focusKleur: "#DE2F3E"     // the keyboard focus ring
    property color tekstKleur: "#16171C"
    property bool namen: false               // the window title next to the icon of an open app
    property bool groeperen: true            // false: a button per window
    readonly property real maxNameWidth: Math.round(knopBreedte * 3.5)   // 161 px on a normal bar
    property real maxWidth: 100000           // the room on the bar (Paneel.qml)
    property bool dodgeActive: false         // "Smart" hiding is on: keep windowOverlaps up to date
    property var dodgeRects: []              // the bar's pieces in screen coordinates
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }
    property var entries: ({})               // desktop id -> { count, progress, urgent }
    property color badgeText: "white"
    property var jump: null                  // function(desktop id): { recent: [{ naam, pad, icoon }], acties: [{ id, naam, icoon }] }
    signal jumpWanted()                      // the mouse is on an app: its menu can come
    signal appAction(string desktopId, string action)
    signal endTask(var pids)
    signal menuVraag(var regels, real x, var terug)
    signal vastzetten(string url, bool aan)
    signal pinToStart(string desktopId, bool pin)
    signal reordered(var launchers)          // the pinned apps in their new order, after a drag
    signal appUsed()                         // a left or middle click opened, raised or minimized an app
    signal appOpened(string launcher)        // an app was started or a window of it opened: 'applications:<id>.desktop'
    // Hover. x: the middle of the button, in this list's coordinates; source: the button.
    signal previewRequest(var preview, real x, var source)   // preview: { appName, icon, windows }; null: mouse left
    signal previewUpdate(var preview, real x)                // the shown preview changed (null: its app is gone)
    signal previewHide()                                     // now, without waiting (a press, a drag)
    signal tooltipRequest(string text, real x, var source)   // "" : mouse left
    spacing: 4

    // Shared timing for the small taskbar animations: fast and soft, like Windows 11.
    readonly property int animDuration: Math.round(150 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1))

    // The app's name (AppName: Name= of its .desktop file, found by the window's app id), not the window title. A
    // single window is a row of its own whose display is its title ('notes.txt'); BugOS's own apps no longer put
    // their name in the title (the title bar shows the app icon instead), so the button, its menu and the preview
    // header say which app it is. Without an AppName (a window KWin cannot match to a .desktop file): the title.
    function appName(m) {
        return (m && (m.AppName || m.display)) || ""
    }

    // 'file:///usr/share/applications/x.desktop' of 'applications:x.desktop' -> 'applications:x.desktop'
    function launcherNaam(url) {
        const s = String(url || "")
        if (s.indexOf("applications:") === 0)
            return s.replace(/%(25|23|3F)/gi, decodeURIComponent)
        const i = s.lastIndexOf("/")
        return s.endsWith(".desktop") && i >= 0 ? "applications:" + s.substring(i + 1) : s
    }

    // ------------------------------------------------------------------------------------- apps you used (Start)
    // The windows (WinIdList ids) seen so far, on any desktop. A window id comes once: a row that is made again (the
    // model is reset) does not count a window twice.
    property var seenWindows: ({})
    // Windows already open when the task list starts are only noted, not reported (see the top of this file).
    property bool reportWindows: false
    Timer {
        interval: 1500
        running: true
        onTriggered: lijst.reportWindows = true
    }
    // A window row of allWindows changed (it was made, its app became known): report the app once per new window.
    // A window whose app is not known yet (KWin matches its .desktop file a little later) is not marked as seen, so
    // it still counts once its app is known (the row's launcherUrl changes).
    function noteWindows(launcherUrl, winIds) {
        const launcher = launcherNaam(launcherUrl)
        if (launcher.indexOf("applications:") !== 0)
            return
        let isNew = false
        for (const id of (winIds || [])) {
            const key = String(id)
            if (key !== "" && !seenWindows[key]) {
                seenWindows[key] = true
                isNew = true
            }
        }
        if (isNew && reportWindows)
            appOpened(launcher)
    }
    // Forget the windows that closed, so seenWindows holds only open windows and does not grow for as long as the
    // shell runs. Called later (Qt.callLater) after a row goes: a model reset removes every row and makes it again in
    // one go, and those windows stay seen.
    function forgetClosedWindows() {
        const open = {}
        for (let i = 0; i < everyWindow.count; i++) {
            const row = everyWindow.objectAt(i)
            for (const id of (row ? row.winIds : []))
                open[String(id)] = true
        }
        for (const key of Object.keys(seenWindows)) {
            if (!open[key])
                delete seenWindows[key]
        }
    }

    TaskManager.TasksModel {
        id: taken
        objectName: "takenModel"
        groupMode: lijst.groeperen ? TaskManager.TasksModel.GroupApplications : TaskManager.TasksModel.GroupDisabled
        sortMode: TaskManager.TasksModel.SortManual
        separateLaunchers: false
        launchInPlace: true
        // As web addresses, so % # and ? in a name have a code ("C# Tool" was an empty button); launcherNaam takes it out again.
        launcherList: lijst.launchers.map(l => l.replace(/[%#?]/g, encodeURIComponent))
        // Only the windows of the current virtual desktop and activity. libtaskmanager filters only when the desktop
        // and activity are set (filterBy... alone does nothing), as Plasma's own task manager does.
        filterByVirtualDesktop: true
        filterByActivity: true
        virtualDesktop: desktopInfo.currentDesktop
        activity: activityInfo.currentActivity
    }
    // The current virtual desktop and activity, for the filters of taken and dodgeWindows.
    TaskManager.VirtualDesktopInfo { id: desktopInfo }
    TaskManager.ActivityInfo { id: activityInfo }

    // Every window, on every desktop, activity and screen, one row per window (no launchers, no groups): only to
    // notice windows that really open (noteWindows). Windows that skip the taskbar (the shell's own, most dialogs)
    // are left out, as in the buttons' model.
    TaskManager.TasksModel {
        id: allWindows
        objectName: "allWindows"
        groupMode: TaskManager.TasksModel.GroupDisabled
        filterByVirtualDesktop: false
        filterByScreen: false
        filterByActivity: false
    }
    Instantiator {
        id: everyWindow
        model: allWindows
        delegate: QtObject {
            required property var model
            readonly property var winIds: model.IsLauncher ? [] : (model.WinIdList || [])
            readonly property string launcherUrl: String(model.LauncherUrlWithoutIcon || "")
            onWinIdsChanged: lijst.noteWindows(launcherUrl, winIds)
            onLauncherUrlChanged: lijst.noteWindows(launcherUrl, winIds)
            Component.onCompleted: lijst.noteWindows(launcherUrl, winIds)
        }
        onObjectRemoved: Qt.callLater(lijst.forgetClosedWindows)
    }

    // ------------------------------------------------------------------------------------- smart hiding
    // The windows on this desktop and in this activity, one row per window (minimized ones count as away).
    // windowOverlaps: one of them covers a piece of the bar. Only read while "Smart" hiding is on. A window on another
    // desktop must not keep the bar hidden, so the desktop and activity are set (without them libtaskmanager does not
    // filter at all). No screen filter: dodgeRects are in screen coordinates, so a window on another screen never
    // overlaps them.
    TaskManager.TasksModel {
        id: dodgeWindows
        objectName: "dodgeWindows"
        groupMode: TaskManager.TasksModel.GroupDisabled
        filterByVirtualDesktop: true
        filterByScreen: false
        filterByActivity: true
        virtualDesktop: desktopInfo.currentDesktop
        activity: activityInfo.currentActivity
    }
    property int dodgeTick: 0
    // Always on: besides Smart hiding, fullscreenActive below needs the windows too.
    Instantiator {
        id: dodgeList
        model: dodgeWindows
        delegate: QtObject {
            id: windowRow
            required property var model
            required property int index
            readonly property var geometry: model.Geometry
            // Who the window is (the controller overlay: is Steam in front, and Close game).
            readonly property string appId: String(model.AppId || "")
            readonly property int pid: Number(model.AppPid || 0)
            readonly property string title: String(model.display || "")
            readonly property bool away: model.IsLauncher === true || model.IsMinimized === true || model.IsHidden === true
            readonly property bool active: model.IsActive === true
            readonly property bool fullScreen: model.IsFullScreen === true
            readonly property bool maximized: model.IsMaximized === true
            // A window you can see and that has a button on the taskbar: not a launcher or a starting app, not a
            // window that skips the taskbar (a tool window, a splash, an overlay), and one with a name (an app or a
            // title). Only such a window can make the bar step aside for a fullscreen game; a nameless or hidden
            // leftover (a Windows program's helper window after it was uninstalled) cannot.
            readonly property bool real: model.IsWindow !== false && model.IsStartup !== true
                                         && model.SkipTaskbar !== true && String(model.AppName || model.display || "") !== ""
            onGeometryChanged: lijst.dodgeTick++
            onAwayChanged: lijst.dodgeTick++
            onActiveChanged: {
                if (active)
                    lijst.lastWindow = windowRow
                lijst.dodgeTick++
            }
            Component.onCompleted: if (active) lijst.lastWindow = windowRow
            onFullScreenChanged: lijst.dodgeTick++
            onMaximizedChanged: lijst.dodgeTick++
            onRealChanged: lijst.dodgeTick++
        }
        onObjectAdded: lijst.dodgeTick++
        onObjectRemoved: lijst.dodgeTick++
    }
    // Another virtual desktop or activity: work it out again at once (the model refilters, but not always as one reset).
    Connections {
        target: desktopInfo
        ignoreUnknownSignals: true
        function onCurrentDesktopChanged() { lijst.dodgeTick++ }
    }
    Connections {
        target: activityInfo
        ignoreUnknownSignals: true
        function onCurrentActivityChanged() { lijst.dodgeTick++ }
    }
    readonly property bool windowOverlaps: {
        if (!dodgeActive || dodgeTick < 0)
            return false
        for (let i = 0; i < dodgeList.count; i++) {
            const w = dodgeList.objectAt(i)
            const g = w ? w.geometry : null
            if (!w || w.away || !w.real || !g || !(g.width > 0) || !(g.height > 0))
                continue
            for (const b of dodgeRects)
                if (g.x < b.x + b.width && b.x < g.x + g.width && g.y < b.y + b.height && b.y < g.y + g.height)
                    return true
        }
        return false
    }

    // ------------------------------------------------------------------------------------- fullscreen
    // fullscreenActive: the active window is fullscreen on this bar's screen (screenRect, in screen coordinates), or
    // covers that whole screen without being maximised (a game in "borderless fullscreen", which KWin sees as a normal
    // window). The bar then gets out of the way, as in Windows 11 (Paneel.qml). A maximised window is left out: with a
    // bar that hides (no reserved room) it covers the screen too, and the bar must still come back there. Only a real
    // window counts (see 'real' above): visible, with a size, with a taskbar button and a name.
    // fullscreenState: that window is fullscreen to KWin itself (IsFullScreen). KWin then keeps it above the bar while
    // it is active, so the bar only slides away and keeps its strip at the edge; a borderless game is a normal window
    // to KWin, so for that one the bar's window goes away completely (Paneel.qml).
    property var screenRect: null
    readonly property var fullscreenWindow: {
        const s = screenRect
        if (dodgeTick < 0 || !s || !(s.width > 0) || !(s.height > 0))
            return null
        for (let i = 0; i < dodgeList.count; i++) {
            const w = dodgeList.objectAt(i)
            const g = w ? w.geometry : null
            if (!w || !w.active || w.away || !w.real || !g || !(g.width > 0) || !(g.height > 0))
                continue
            const covers = g.x <= s.x + 1 && g.y <= s.y + 1 && g.x + g.width >= s.x + s.width - 1
                && g.y + g.height >= s.y + s.height - 1
            if (covers && (w.fullScreen || !w.maximized))
                return w
        }
        return null
    }
    readonly property bool fullscreenActive: fullscreenWindow !== null

    // ------------------------------------------------------------------------------------- the active window
    // For the controller overlay (ControllerOverlay.qml): the window in front when the Guide button was pressed (is it
    // Steam or a game Steam started, then Steam's own overlay is in charge), and Close game on that window later. The
    // window is found again by its app and process, since the overlay takes the focus while it is open.
    readonly property var activeWindow: {
        if (dodgeTick < 0)
            return null
        for (let i = 0; i < dodgeList.count; i++) {
            const w = dodgeList.objectAt(i)
            if (w && w.active && !w.away && w.real)
                return { appId: w.appId, pid: w.pid, title: w.title }
        }
        return null
    }
    function findWindow(info) {
        if (!info)
            return null
        for (let i = 0; i < dodgeList.count; i++) {
            const w = dodgeList.objectAt(i)
            if (w && w.pid === info.pid && w.appId === info.appId && w.real)
                return w
        }
        return null
    }
    function hasWindow(info) { return findWindow(info) !== null }
    // The window that was active last. The bar gives it the keyboard back after it had it itself (Paneel.qml).
    property QtObject lastWindow: null
    function activateLast() {
        const w = lastWindow
        if (!w || w.away || !w.real)
            return false
        dodgeWindows.requestActivate(dodgeWindows.makeModelIndex(w.index))
        return true
    }
    function closeWindow(info) {
        const w = findWindow(info)
        if (!w)
            return false
        dodgeWindows.requestClose(dodgeWindows.makeModelIndex(w.index))
        return true
    }
    readonly property bool fullscreenState: fullscreenWindow !== null && fullscreenWindow.fullScreen

    // ------------------------------------------------------------------------------------- drag to reorder
    readonly property int dragThreshold: Math.max(6, Qt.styleHints.startDragDistance)
    readonly property real step: knopBreedte + spacing   // the step of a button without a name (for the test)
    property int dragCandidate: -1   // the button the left button went down on
    property int dragIndex: -1       // the button being dragged (-1: none)
    property int dropIndex: -1       // where it would land now
    property real dragOffset: 0      // how far the mouse moved since the press
    property bool wasDragged: false  // the press became a drag: the release is not a click
    // The button whose window was active last. When the taskbar has the keyboard (a click on an empty part, Paneel.qml
    // 'keyboard') no window is active, so IsActive alone is then always false, and a click on the active app activated
    // it again instead of minimizing it, as Windows does (2026-12-13). This stays on the last
    // window that really was active; a closed window's button is gone, so this becomes null by itself. inFront() only
    // trusts it (and IsActive) while that app's window is also on top of the others.
    property Item lastActive: null
    property bool animateGaps: true
    signal landed(int index, real from)

    // How far a button slides aside while another one is dragged over it: the width of the dragged one (buttons can
    // differ in width when the names show).
    function gapFor(i) {
        if (dragIndex < 0 || i === dragIndex)
            return 0
        const dragged = knoppen.itemAt(dragIndex)
        const step = (dragged ? dragged.width : knopBreedte) + spacing
        if (dragIndex < dropIndex && i > dragIndex && i <= dropIndex)
            return -step
        if (dropIndex < dragIndex && i >= dropIndex && i < dragIndex)
            return step
        return 0
    }
    function startDrag(i) {
        previewHide()
        dragIndex = i
        dropIndex = i
        wasDragged = true
    }
    function moveDrag(dx) {
        const last = shownCount - 1   // not into the buttons behind "more apps"
        const d = knoppen.itemAt(dragIndex), first = knoppen.itemAt(0), end = knoppen.itemAt(last)
        if (!d || !first || !end)
            return
        // Not past the first or the last button.
        dragOffset = Math.max(first.x - d.x, Math.min(end.x + end.width - d.x - d.width, dx))
        // It passes a button once its edge is past the middle of that button (half a step, like rounding with
        // buttons of one width).
        const left = d.x + dragOffset, right = left + d.width
        let to = dragIndex
        for (let i = 0; i <= last; i++) {
            const b = knoppen.itemAt(i)
            if (!b || i === dragIndex)
                continue
            const middle = b.x + b.width / 2
            if (i > dragIndex && right >= middle - spacing / 2)
                to++
            else if (i < dragIndex && left < middle + spacing / 2)
                to--
        }
        dropIndex = Math.max(0, Math.min(last, to))
    }
    // Where the dragged button's slot starts once it moved from 'from' to 'to'.
    function slotX(from, to) {
        const d = knoppen.itemAt(from)
        if (to <= from)
            return knoppen.itemAt(to).x
        let x = d.x
        for (let i = from + 1; i <= to; i++)
            x += knoppen.itemAt(i).width + spacing
        return x
    }
    function endDrag() {
        const from = dragIndex, to = dropIndex
        if (from < 0)
            return
        const remainder = knoppen.itemAt(from).x + dragOffset - slotX(from, to)
        // Put everything in its new place at once (no slide back), then let the dropped button glide into its slot.
        animateGaps = false
        layoutAnimations = false
        dragIndex = -1
        dropIndex = -1
        dragOffset = 0
        if (to !== from) {
            const before = pinnedOrder()
            taken.move(from, to)
            if (typeof taken.syncLaunchers === "function")
                taken.syncLaunchers()
            // Only when the pinned apps changed order (not when an app that is not pinned moved between them).
            const order = pinnedOrder()
            if (JSON.stringify(order) !== JSON.stringify(before))
                reordered(order)
        }
        animateGaps = true
        landed(to, remainder)
        layoutPause.restart()
    }
    // The pinned apps in the order of the taskbar now.
    function pinnedOrder() {
        const out = []
        for (let i = 0; i < knoppen.count; i++) {
            const button = knoppen.itemAt(i)
            const url = button ? launcherNaam(button.model.LauncherUrlWithoutIcon) : ""
            if (url !== "" && launchers.indexOf(url) >= 0 && out.indexOf(url) < 0)
                out.push(url)
        }
        return out
    }

    // Buttons that come or go (an app opens or closes): the others slide over, the new one fades in.
    // Off for a moment after a drop: the model just moved the buttons themselves.
    property bool layoutAnimations: true
    Timer { id: layoutPause; interval: 250; onTriggered: lijst.layoutAnimations = true }
    move: Transition {
        enabled: lijst.layoutAnimations
        NumberAnimation { properties: "x"; duration: lijst.animDuration; easing.type: Easing.OutCubic }
        // A button that is still fading in: this takes the place of that animation, so it has to finish it.
        NumberAnimation { properties: "opacity,scale"; to: 1; duration: lijst.animDuration; easing.type: Easing.OutCubic }
    }
    add: Transition {
        enabled: lijst.layoutAnimations
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: lijst.animDuration; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: 0.7; to: 1; duration: lijst.animDuration; easing.type: Easing.OutCubic }
    }

    // ------------------------------------------------------------------------------------- too many apps
    readonly property real minSqueeze: 0.75             // buttons get at most this much narrower (46 -> 35 px)
    readonly property real overflowSize: Math.round(knopBreedte * 0.75)
    property int layoutTick: 0                          // a button came or went (Repeater.itemAt is not a binding)
    readonly property int taskCount: layoutTick >= 0 ? knoppen.count : 0
    // The width every button would like (with names: as wide as its name, up to maxNameWidth).
    readonly property real naturalWidth: {
        let w = 0
        for (let i = 0; i < taskCount; i++) {
            const b = knoppen.itemAt(i)
            if (b)
                w += b.naturalWidth
        }
        return w
    }
    readonly property real squeeze: {
        const room = maxWidth - Math.max(0, taskCount - 1) * spacing
        if (naturalWidth <= 0 || naturalWidth <= room)
            return 1
        return Math.max(minSqueeze, room / naturalWidth)
    }
    // How many buttons show; the others are behind the "more apps" button (overflowButton).
    readonly property int shownCount: {
        if (naturalWidth * squeeze + Math.max(0, taskCount - 1) * spacing <= maxWidth + 0.5)
            return taskCount
        const room = maxWidth - overflowSize - spacing
        let w = 0, n = 0
        for (let i = 0; i < taskCount; i++) {
            const b = knoppen.itemAt(i)
            const bw = b ? Math.floor(b.naturalWidth * squeeze) : 0
            if (w + bw > room)
                break
            w += bw + spacing
            n++
        }
        return n
    }
    readonly property bool overflowing: shownCount < taskCount
    // Nothing runs past the room, even when not one button fits.
    width: Math.min(implicitWidth, maxWidth)
    clip: implicitWidth > maxWidth + 0.5

    Repeater {
        id: knoppen
        model: taken
        onItemAdded: lijst.layoutTick++
        onItemRemoved: lijst.layoutTick++
        delegate: MouseArea {
            id: knop
            required property var model
            required property int index
            readonly property bool dragging: lijst.dragIndex === index
            readonly property real gap: lijst.gapFor(index)
            property real landing: 0
            property real pressX: 0
            // Was this app the one in front when the mouse went down? (see inFront)
            property bool activeOnPress: false
            // The windows (ids) that the last click minimized, so the next click brings exactly those back.
            property var minimizedByClick: []
            readonly property bool isActive: !!model.IsActive
            // A window of this app wants to come forward (a chat message, a link that opened in the browser behind): KWin
            // says so until it is in front. Like Windows: a red plate and the pill in the accent.
            readonly property bool attention: (model.IsDemandingAttention === true || entry.urgent === true) && !isActive
            // What the app says about itself: a number and how far it is.
            readonly property var entry: {
                const url = lijst.launcherNaam(model.LauncherUrlWithoutIcon)
                return url.indexOf("applications:") === 0 ? lijst.entries[url.substring(13)] || {} : {}
            }
            readonly property int count: entry.count || 0
            readonly property real progress: typeof entry.progress === "number" ? entry.progress : -1
            onIsActiveChanged: if (isActive) lijst.lastActive = knop
            Component.onCompleted: if (isActive) lijst.lastActive = knop
            // With names: an open app gets its title next to the icon (a pinned app that is not open stays an icon).
            readonly property bool showsName: lijst.namen && !model.IsLauncher
            readonly property string label: (model.ChildCount || 0) > 1 ? lijst.appName(model) : (model.display || lijst.appName(model))
            // For a screen reader. One icon for an app: the app. A button per window, or a title that you see: which window,
            // and of which app when the title does not say so.
            readonly property string spokenName: {
                const app = lijst.appName(model)
                if (lijst.groeperen && !showsName)
                    return app
                return label.toLowerCase().includes(app.toLowerCase()) ? label : label + " - " + app
            }
            readonly property real naturalWidth: showsName
                ? Math.round(Math.min(lijst.maxNameWidth, lijst.knopBreedte + nameWidth.advanceWidth + 10))
                : lijst.knopBreedte
            width: Math.floor(naturalWidth * lijst.squeeze)
            // The part with the icon (the whole button without a name).
            readonly property real iconArea: Math.min(width, Math.floor(lijst.knopBreedte * lijst.squeeze))
            // The name's natural width (not the Text's own: that one depends on the button's width).
            TextMetrics { id: nameWidth; font: nameText.font; text: nameText.text }
            height: lijst.knopMaat
            visible: index < lijst.shownCount
            z: dragging || landAnim.running ? 2 : 0
            hoverEnabled: true
            preventStealing: true
            acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
            Accessible.name: spokenName
            Accessible.role: Accessible.Button
            Accessible.description: [attention ? lijst.tr("Vraagt aandacht", "Needs attention") : "", count > 0 ? count : "",
                                     progress >= 0 ? Math.round(100 * progress) + " %" : ""].filter(x => x !== "").join(", ")
            Accessible.onPressAction: lijst.useButton(knop, false, true)
            // The keyboard, like PaneelKnop: Tab, Enter or Space (a left click), the Menu key or Shift+F10 (the menu).
            activeFocusOnTab: visible
            Keys.onReturnPressed: lijst.useButton(knop, false, true)
            Keys.onEnterPressed: lijst.useButton(knop, false, true)
            Keys.onSpacePressed: lijst.useButton(knop, false, true)
            Keys.onMenuPressed: lijst.openMenu(knop)
            Keys.onPressed: event => {
                if (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier)) {
                    lijst.openMenu(knop)
                    event.accepted = true
                }
            }
            onContainsMouseChanged: lijst.hoverChanged(knop, containsMouse)
            // Pressing a button puts its preview or tooltip away (as in Windows); it comes back after leaving and
            // coming back.
            onPressedChanged: {
                if (pressed) {
                    lijst.previewHide()
                    lijst.tooltipRequest("", 0, knop)
                }
            }
            transform: Translate {
                x: knop.dragging ? lijst.dragOffset : knop.gap + knop.landing
                Behavior on x {
                    enabled: lijst.animateGaps && !knop.dragging && !landAnim.running
                    NumberAnimation { duration: lijst.animDuration; easing.type: Easing.OutCubic }
                }
            }
            NumberAnimation {
                id: landAnim
                target: knop
                property: "landing"
                to: 0
                duration: lijst.animDuration
                easing.type: Easing.OutCubic
            }
            Connections {
                target: lijst
                function onLanded(i, from) {
                    if (i !== knop.index || from === 0)
                        return
                    knop.landing = from
                    landAnim.from = from
                    landAnim.restart()
                }
            }

            onPressed: mouse => {
                knop.activeOnPress = !knop.model.IsLauncher && lijst.inFront(knop)
                lijst.wasDragged = false
                lijst.dragCandidate = mouse.button === Qt.LeftButton ? knop.index : -1
                knop.pressX = knop.mapToItem(lijst, mouse.x, 0).x
            }
            onPositionChanged: mouse => {
                if (!(mouse.buttons & Qt.LeftButton) || lijst.dragCandidate !== knop.index)
                    return
                const dx = knop.mapToItem(lijst, mouse.x, 0).x - knop.pressX
                if (lijst.dragIndex < 0) {
                    if (Math.abs(dx) < lijst.dragThreshold)
                        return
                    lijst.startDrag(knop.index)
                }
                lijst.moveDrag(dx)
            }
            onReleased: {
                lijst.dragCandidate = -1
                if (lijst.dragIndex >= 0)
                    lijst.endDrag()
            }
            onCanceled: {
                lijst.dragCandidate = -1
                if (lijst.dragIndex >= 0)
                    lijst.endDrag()
            }
            onClicked: mouse => {
                if (lijst.wasDragged)
                    return   // the end of a drag, not a click
                if (mouse.button === Qt.RightButton) {
                    lijst.openMenu(knop)
                    return
                }
                lijst.useButton(knop, mouse.button === Qt.MiddleButton, false)
            }

            DropArea {
                id: drop
                objectName: "taskDrop"
                anchors.fill: parent
                onEntered: drag => {
                    drag.accept(drag.hasUrls ? Qt.CopyAction : Qt.IgnoreAction)
                    raiseSoon.restart()
                }
                onExited: raiseSoon.stop()
                onDropped: event => {
                    raiseSoon.stop()
                    if (!event.hasUrls)
                        return
                    event.accept(Qt.CopyAction)   // (the other program has nothing to delete)
                    taken.requestOpenUrls(taken.makeModelIndex(knop.index), event.urls)
                }
                Timer { id: raiseSoon; interval: 600; onTriggered: lijst.raiseApp(knop) }
            }

            Rectangle {
                objectName: "taskPlate"
                anchors.fill: parent
                radius: lijst.straal
                color: knop.dragging ? lijst.zweefKleur
                     : knop.attention && !knop.pressed ? lijst.attentionPlate
                     : knop.pressed || (knop.model.IsActive && !knop.model.IsLauncher) ? lijst.actiefVlak
                     : knop.containsMouse || drop.containsDrag ? lijst.zweefKleur : "transparent"
                // Keyboard focus: the 2 px ring of PaneelKnop.
                border.width: knop.activeFocus ? 2 : 0
                border.color: lijst.focusKleur
                Behavior on color { ColorAnimation { duration: Math.round(90 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
            }
            // The icon's place, and 4 px under it the state, as one column in the middle of the button.
            Item {
                id: iconSlot
                objectName: "taskIconSlot"
                readonly property real size: Math.max(16, Math.min(lijst.tegelMaat, knop.iconArea - 4))
                width: size
                height: size
                x: Math.round((knop.iconArea - size) / 2)
                y: Math.round((knop.height - (size + 4 + 3)) / 2)
                Kirigami.Icon {
                    id: appIcon
                    anchors.centerIn: parent
                    width: Math.min(lijst.icoonMaat, iconSlot.size)
                    height: width
                    source: lijst.iconOf(knop.model)
                    roundToIconSize: false
                    // Pressing shrinks the icon a little, as in Windows 11; it springs back on release.
                    scale: knop.pressed && !knop.dragging && lijst.dragIndex < 0 ? 0.86 : 1
                    Behavior on scale { NumberAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic } }
                }
                Rectangle {
                    objectName: "taskBadge"
                    visible: knop.count > 0
                    x: Math.min(appIcon.x + appIcon.width - 9, knop.iconArea - iconSlot.x - width - 1)
                    y: appIcon.y - 5
                    height: 17
                    width: Math.max(height, badgeNumber.implicitWidth + 8)
                    radius: height / 2
                    color: lijst.actiefKleur
                    Text {
                        id: badgeNumber
                        anchors.centerIn: parent
                        text: knop.count > 99 ? "99+" : knop.count
                        textFormat: Text.PlainText
                        color: lijst.badgeText
                        font { pixelSize: 12; bold: true }
                    }
                }
            }
            Rectangle {   // how far a download or a copy is
                objectName: "taskProgress"
                visible: knop.progress >= 0
                x: iconSlot.x; y: iconSlot.y + iconSlot.height + 4
                width: iconSlot.width; height: 4
                radius: 2
                color: Qt.rgba(lijst.openKleur.r, lijst.openKleur.g, lijst.openKleur.b, 0.4)
                Rectangle {
                    width: Math.max(4, parent.width * Math.max(0, knop.progress)); height: parent.height
                    radius: 2
                    color: lijst.actiefKleur
                }
            }
            Text {
                id: nameText
                objectName: "taskName"
                visible: knop.showsName
                anchors.verticalCenter: parent.verticalCenter
                x: knop.iconArea - 6
                width: Math.max(0, knop.width - x - 8)
                text: knop.showsName ? knop.label : ""
                textFormat: Text.PlainText
                elide: Text.ElideRight
                maximumLineCount: 1
                color: lijst.tekstKleur
                font.pixelSize: Math.round(12 * lijst.textScale)
            }
            // The state under the icon: a pill for the app in front (or one that asks for attention), a dot for an open app,
            // nothing for a pinned app that is not open.
            Rectangle {
                readonly property bool pill: knop.isActive || knop.attention
                objectName: "taskIndicator"
                visible: !knop.model.IsLauncher && knop.progress < 0
                x: iconSlot.x + Math.round((iconSlot.width - width) / 2)
                y: iconSlot.y + iconSlot.height + 4
                width: pill ? 16 : 5
                height: 3
                radius: pill ? 2 : 1.5
                color: pill ? lijst.actiefKleur : lijst.openKleur
                Behavior on width { NumberAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)); easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: Math.round(120 * (typeof kdeGlobaal !== "undefined" ? kdeGlobaal.animatieFactor : 1)) } }
            }
        }
    }

    // "More apps": the buttons that do not fit, in a menu (like Windows 11's overflow).
    MouseArea {
        id: overflowButton
        objectName: "taskOverflow"
        visible: lijst.overflowing
        width: lijst.overflowSize
        height: lijst.knopMaat
        hoverEnabled: true
        activeFocusOnTab: visible
        readonly property int hidden: lijst.taskCount - lijst.shownCount
        readonly property bool attention: {
            for (let i = lijst.layoutTick < 0 ? 0 : lijst.shownCount; i < lijst.taskCount; i++) {
                const b = knoppen.itemAt(i)
                if (b && b.attention)
                    return true
            }
            return false
        }
        Accessible.role: Accessible.Button
        Accessible.name: lijst.tr("Meer apps", "More apps") + " (" + hidden + ")"
        Accessible.description: attention ? lijst.tr("Vraagt aandacht", "Needs attention") : ""
        Accessible.onPressAction: lijst.openOverflow()
        Keys.onReturnPressed: lijst.openOverflow()
        Keys.onEnterPressed: lijst.openOverflow()
        Keys.onSpacePressed: lijst.openOverflow()
        onClicked: lijst.openOverflow()
        Rectangle {
            objectName: "overflowPlate"
            anchors.fill: parent
            radius: lijst.straal
            color: overflowButton.pressed ? lijst.actiefVlak : overflowButton.attention ? lijst.attentionPlate
                 : overflowButton.containsMouse ? lijst.zweefKleur : "transparent"
            border.width: overflowButton.activeFocus ? 2 : 0
            border.color: lijst.focusKleur
        }
        Row {
            anchors.centerIn: parent
            spacing: 3
            Repeater {
                model: 3
                Rectangle { width: 4; height: 4; radius: 2; color: lijst.tekstKleur }
            }
        }
    }

    // ------------------------------------------------------------------------------------- a click (or the keyboard)
    // Left click, Enter or Space: start a pinned app, bring an app to the front or minimize the one in front. Middle
    // click: a new window. fromKeyboard: no mouse press came first, so look now which app is in front.
    function useButton(knop, middle, fromKeyboard) {
        if (fromKeyboard)
            knop.activeOnPress = !knop.model.IsLauncher && inFront(knop)
        appUsed()   // an open Start or other menu closes, like Windows
        if (middle || knop.model.IsLauncher) {
            taken.requestNewInstance(taken.makeModelIndex(knop.index))
            const launcher = launcherNaam(knop.model.LauncherUrlWithoutIcon)
            if (launcher.indexOf("applications:") === 0)
                appOpened(launcher)   // Recently used in Start, even before its window shows
        } else if (knop.activeOnPress) {
            // The app you were working in: minimize it, like Windows (a second click brings it back).
            lastActive = null
            minimizeApp(knop)
        } else {
            raiseApp(knop)
        }
    }

    // ------------------------------------------------------------------------------------- click: front or minimized
    // A button with more than one window is a group (GroupApplications). libtaskmanager ignores requestActivate on a
    // group (TaskGroupingProxyModel only forwards a window), and its requestToggleMinimized on a group takes the goal
    // from the first window only. So a click works on the windows themselves, like Plasma's own task manager
    // (tools.js activateTask): the bug was "Chrome is active, I click Steam and it does not come to the front" (Steam
    // has a main window and a Friends List, 2026-12-14).

    // Does this button stand for windows? Not a pinned app without any, and not a button whose row is gone (index -1, for
    // a moment, when its last window closed): the model's index of row -1 is the root, with every app on the taskbar as
    // its children.
    function hasTask(button) { return !!button && button.index >= 0 && !button.model.IsLauncher }

    // The windows of a button: [{ child, id, active, minimized, keepAbove, stacking }]. child -1: the button is one
    // window. stacking is KWin's StackingOrder (higher is further to the front); -1 where the model has none.
    function windowsOf(button) {
        if (!hasTask(button))
            return []
        const parent = taken.makeModelIndex(button.index)
        if (taken.rowCount(parent) === 0)
            return [windowState(button.model, -1)]
        const out = []
        groupWindows.rootIndex = parent
        for (let i = 0; i < groupWindows.items.count; i++)
            out.push(windowState(groupWindows.items.get(i).model, i))
        return out
    }
    function windowState(m, child) {
        const ids = m.WinIdList || []
        return { child: child, id: ids.length > 0 ? String(ids[0]) : "", active: m.IsActive === true,
                 minimized: m.IsMinimized === true, keepAbove: m.IsKeepAbove === true,
                 stacking: typeof m.StackingOrder === "number" ? m.StackingOrder : -1 }
    }
    function windowIndex(button, w) {
        return w.child < 0 ? taken.makeModelIndex(button.index) : taken.makeModelIndex(button.index, w.child)
    }
    // The app's own windows that stay on top (keep above: Chrome's picture-in-picture video, a child of the browser's
    // group) are in KWin's higher layer, so they always have the highest StackingOrder. They say nothing about where
    // the app's real windows are, and must not take over a click: leave them out, unless the app has nothing else.
    function normalWindows(ws) {
        const normal = ws.filter(w => !w.keepAbove)
        return normal.length > 0 ? normal : ws
    }

    // Is this app the one in front? Its topmost window that shows is above the windows of every other app, and it has
    // the focus (or had it last, before the click on the taskbar took it). IsActive alone is not enough: an XWayland
    // window (Steam) can take the focus without being raised, and the last active app can be covered by another
    // without a new app getting the focus. Windows of other apps that stay on top (keep above: a sticky note, a
    // video) are always above it and do not count. Nor do the app's own keep-above windows when it has others that
    // show (normalWindows): its video on top while Steam covers its main window does not make Chrome the one in front.
    // Without StackingOrder (-1 everywhere) only the focus counts.
    function inFront(button) {
        const mine = windowsOf(button).filter(w => !w.minimized)
        // Drop the app's own keep-above windows before the minimized ones: with the main window minimized and only its
        // picture-in-picture showing, the app is not in front, so the click brings the main window back.
        const shown = normalWindows(windowsOf(button)).filter(w => !w.minimized)
        if (shown.length === 0)
            return false
        const top = Math.max(...shown.map(w => w.stacking))
        for (let i = 0; i < knoppen.count; i++) {
            const other = knoppen.itemAt(i)
            if (other && other !== button
                    && windowsOf(other).some(w => !w.minimized && !w.keepAbove && w.stacking > top))
                return false
        }
        return mine.some(w => w.active) || lastActive === button
    }

    // Minimize every window of the app that shows, one by one, and remember them for the next click.
    function minimizeApp(button) {
        const shown = windowsOf(button).filter(w => !w.minimized)
        button.minimizedByClick = shown.map(w => w.id).filter(id => id !== "")
        for (const w of shown)
            taken.requestToggleMinimized(windowIndex(button, w))
    }

    // Bring the app to the front. Right after a click minimized it (and nothing of it showed since): the windows that
    // click minimized come back, in their old stacking order, the keep-above ones first, so that the focus ends on
    // the app's real window. Otherwise: its most recently used window (the highest in the stacking order; without
    // one, the active window, else the last that shows), leaving out its own keep-above windows (normalWindows) and,
    // when one of the rest shows, the minimized ones: a window the user minimized by hand stays down (KWin keeps
    // minimized windows in the stacking order). KWin brings a minimized window back when it is activated.
    function raiseApp(button) {
        const ws = windowsOf(button)
        const remembered = button.minimizedByClick
        button.minimizedByClick = []
        if (ws.length === 0)
            return
        const back = ws.filter(w => w.minimized && remembered.indexOf(w.id) >= 0)
        if (back.length > 0 && ws.every(w => w.minimized)) {
            back.sort((a, b) => (b.keepAbove - a.keepAbove) || (a.stacking - b.stacking))
            for (const w of back)
                taken.requestActivate(windowIndex(button, w))
            return
        }
        let candidates = normalWindows(ws)
        if (candidates.some(w => !w.minimized))
            candidates = candidates.filter(w => !w.minimized)
        const rank = w => (w.active ? 2 : !w.minimized ? 1 : 0)
        let target = candidates[0]
        for (const w of candidates)
            if (w.stacking > target.stacking || (w.stacking === target.stacking && rank(w) >= rank(target)))
                target = w
        taken.requestActivate(windowIndex(button, target))
    }

    // ------------------------------------------------------------------------------------- hover: preview or tooltip
    property Item previewButton: null   // the button whose windows the preview shows (null: none, or it is gone)
    property bool previewActive: false  // a preview of this list may be on screen: keep it up to date

    function hoverChanged(button, inside) {
        const x = button.x + button.width / 2
        if (!inside) {
            tooltipRequest("", x, button)
            previewRequest(null, x, button)
            return
        }
        jumpWanted()
        if (dragIndex >= 0 || button.pressed)
            return
        const preview = previewFor(button)
        if (preview === null) {
            tooltipRequest(appName(button.model), x, button)
            return
        }
        previewButton = button
        previewActive = true
        previewRequest(preview, x, button)
    }
    // The shell put the preview away (WindowPreview.qml): no need to follow the model any more.
    function previewClosed() {
        previewActive = false
        previewButton = null
    }

    // The icon of an app, for Kirigami.Icon. That reads the file of the app itself, here on the thread of the whole desktop, and a hostile one
    // stops it for good: so the shell reads that one, with a limit (shell/src/themeicons.h, B694).
    function iconOf(model) {
        return typeof themeIcons !== "undefined" ? themeIcons.safe(model.decoration, String(model.LauncherUrlWithoutIcon || "")) : model.decoration
    }

    // What the preview shows for a button: the app and one entry per window, or null for a pinned app without windows.
    // A grouped task (an app with more windows) has the windows as its children (TasksModel.makeModelIndex(row, i)).
    function previewFor(button) {
        if (!hasTask(button))
            return null
        const row = button.index
        const parent = taken.makeModelIndex(row)
        const windows = []
        if (taken.rowCount(parent) > 0) {
            groupWindows.rootIndex = parent
            for (let i = 0; i < groupWindows.items.count; i++)
                windows.push(windowEntry(groupWindows.items.get(i).model, row, i))
        } else {
            windows.push(windowEntry(button.model, row, -1))
        }
        return windows.length > 0 ? { appName: appName(button.model), icon: iconOf(button.model), windows: windows }
                                  : null
    }
    function windowEntry(m, row, child) {
        const ids = m.WinIdList || []
        // On Wayland the window id is KWin's uuid of the window: what ScreencastingRequest asks for (LiveThumbnail.qml).
        const uuid = ids.length > 0 ? String(ids[0]) : ""
        return { key: uuid !== "" ? uuid : row + ":" + child, uuid: uuid, title: m.display || "", row: row, child: child,
                 minimized: m.IsMinimized === true, active: m.IsActive === true,
                 // Windows that ask not to be captured (a password manager): never a live picture of them.
                 excluded: m.IsExcludedFromCapture === true }
    }
    // The children of one grouped task (rootIndex is set by previewFor); only read, never shown itself.
    DelegateModel {
        id: groupWindows
        model: taken
        delegate: Item {}
    }

    // Activate or close one window from the preview (WindowPreview.qml).
    function windowAction(action, row, child) {
        if (row < 0 || row >= knoppen.count)
            return
        const index = child >= 0 ? taken.makeModelIndex(row, child) : taken.makeModelIndex(row)
        if (action === "activate")
            taken.requestActivate(index)
        else if (action === "close")
            taken.requestClose(index)
    }

    // Keep an open preview up to date: windows open and close, titles change. Once per event loop turn, after the
    // model has settled.
    property bool refreshQueued: false
    function refreshPreviewLater() {
        if (!previewActive || refreshQueued)
            return
        refreshQueued = true
        Qt.callLater(refreshPreview)
    }
    function refreshPreview() {
        refreshQueued = false
        if (!previewActive)
            return
        const button = previewButton
        const preview = previewFor(button)
        previewUpdate(preview, button ? button.x + button.width / 2 : 0)
    }
    Connections {
        target: taken
        function onDataChanged() { lijst.refreshPreviewLater() }
        function onRowsInserted() { lijst.refreshPreviewLater() }
        function onRowsRemoved() { lijst.refreshPreviewLater() }
        function onRowsMoved() { lijst.refreshPreviewLater() }
        function onModelReset() { lijst.refreshPreviewLater() }
        function onLayoutChanged() { lijst.refreshPreviewLater() }
    }

    // ------------------------------------------------------------------------------------- finding a task again
    // A menu can stay open for a long time, and the rows move meanwhile (an app to the left closes, an app is unpinned,
    // a drag): a row number or a plain model index taken when the menu opened can then point at another app. So a menu
    // remembers the task by what does not move, its launcher and its windows (taskKey), and looks it up again when an
    // entry is chosen (buttonFor, indexOfWindow). Gone in the meantime: nothing happens.
    function taskKey(knop) {
        return { url: launcherNaam(knop.model.LauncherUrlWithoutIcon),
                 ids: knop.model.IsLauncher ? [] : (knop.model.WinIdList || []).map(id => String(id)) }
    }
    function buttonFor(key) {
        if (!key)
            return null
        for (let i = 0; i < knoppen.count; i++) {
            const b = knoppen.itemAt(i)
            if (b && key.ids.length > 0 && !b.model.IsLauncher
                    && (b.model.WinIdList || []).some(id => key.ids.indexOf(String(id)) >= 0))
                return b
        }
        if (key.ids.length > 0)
            return null   // its windows are gone
        for (let i = 0; i < knoppen.count; i++) {
            const b = knoppen.itemAt(i)
            if (b && key.url !== "" && launcherNaam(b.model.LauncherUrlWithoutIcon) === key.url)
                return b
        }
        return null
    }
    // The model index of one window, by its id: a row of its own, or a child of a group.
    function indexOfWindow(id) {
        for (let i = 0; i < knoppen.count; i++) {
            const b = knoppen.itemAt(i)
            if (!b || b.model.IsLauncher)
                continue
            for (const w of windowsOf(b))
                if (w.id === id)
                    return windowIndex(b, w)
        }
        return null
    }

    // The buttons behind "more apps", as a menu; choosing one is a left click on it.
    function openOverflow() {
        const regels = []
        for (let i = shownCount; i < knoppen.count; i++) {
            const b = knoppen.itemAt(i)
            if (b)
                regels.push({ tekst: appName(b.model) + ((b.model.ChildCount || 0) > 1 ? " (" + b.model.ChildCount + ")" : ""),
                              gevinkt: b.model.IsActive === true && !b.model.IsLauncher, vink: "radio",
                              doe: "taak", key: taskKey(b) })
        }
        if (regels.length === 0)
            return
        menuVraag(regels, overflowButton.x, regel => {
            const b = buttonFor(regel.key)
            if (!b)
                return
            b.activeOnPress = false   // from this menu it always comes to the front (or starts)
            useButton(b, false, false)
        })
    }

    // The processes of an app's windows.
    function pidsOf(knop) {
        const pids = []
        const add = pid => { if (pid > 1 && pids.indexOf(pid) < 0) pids.push(pid) }
        if (!hasTask(knop))
            return pids
        if (windowsOf(knop).every(w => w.child < 0))
            add(Number(knop.model.AppPid || 0))
        else   // (windowsOf has just put the windows of this button in groupWindows)
            for (let i = 0; i < groupWindows.items.count; i++)
                add(Number(groupWindows.items.get(i).model.AppPid || 0))
        return pids
    }

    // Win+1 to Win+9: the app in this place, as a click on it.
    function useTask(i) {
        const b = i >= 0 && i < taskCount ? knoppen.itemAt(i) : null
        if (b)
            useButton(b, false, true)
    }

    function openMenu(knop) {
        const key = taskKey(knop)
        const url = key.url
        const vast = lijst.launchers.indexOf(url) >= 0
        const desktopId = url.indexOf("applications:") === 0 ? url.substring(13) : ""
        const onStart = desktopId !== "" && lijst.startIds.indexOf(desktopId) >= 0
        const known = lijst.jump && desktopId !== "" ? lijst.jump(desktopId) || {} : {}
        const regels = [{ tekst: appName(knop.model), aan: false }]
        if ((known.recent || []).length > 0)
            regels[0] = { tekst: appName(knop.model), kinderen: known.recent.map(f => ({ tekst: f.naam, icoon: f.icoon, pad: f.pad, doe: "file" })) }
        const acties = []
        for (const a of known.acties || [])
            acties.push({ tekst: a.naam, icoon: a.icoon || "go-next", actie: a.id, doe: "actie" })
        acties.push(knop.model.IsLauncher ? { tekst: lijst.tr("Openen", "Open"), icoon: "window-new", doe: "nieuw" }
                                          : { tekst: lijst.tr("Nieuw venster", "New window"), icoon: "window-new", doe: "nieuw" })
        acties.push({ scheiding: true })
        if (url !== "")
            acties.push(vast ? { tekst: lijst.tr("Losmaken van taakbalk", "Unpin from taskbar"), icoon: "window-unpin", doe: "los" }
                             : { tekst: lijst.tr("Vastmaken aan taakbalk", "Pin to taskbar"), icoon: "window-pin", doe: "vast" })
        if (desktopId !== "")
            acties.push(onStart ? { tekst: lijst.tr("Losmaken van Start", "Unpin from Start"), icoon: "window-unpin", doe: "startLos" }
                                : { tekst: lijst.tr("Vastmaken aan Start", "Pin to Start"), icoon: "window-pin", doe: "startVast" })
        if (!knop.model.IsLauncher) {
            acties.push({ scheiding: true })
            acties.push({ tekst: (knop.model.ChildCount || 0) > 1 ? lijst.tr("Alle vensters sluiten", "Close all windows")
                                                                : lijst.tr("Venster sluiten", "Close window"),
                          icoon: "window-close", doe: "sluit" })
            if (pidsOf(knop).length > 0)
                acties.push({ tekst: lijst.tr("Taak beëindigen", "End task"), icoon: "process-stop", doe: "end" })
        }
        lijst.menuVraag(regels.concat([{ scheiding: true }]).concat(acties), knop.x, regel => {
            if (regel.doe === "nieuw") {
                const b = lijst.buttonFor(key)
                if (b)
                    taken.requestNewInstance(taken.makeModelIndex(b.index))
            } else if (regel.doe === "file") {
                const b = lijst.buttonFor(key)
                if (b)   // in this app, also when it is not the one that opens this kind of file
                    taken.requestOpenUrls(taken.makeModelIndex(b.index), ["file://" + regel.pad.split("/").map(encodeURIComponent).join("/")])
            } else if (regel.doe === "actie") {
                lijst.appAction(desktopId, regel.actie)
            } else if (regel.doe === "end") {
                const b = lijst.buttonFor(key)
                if (b)
                    lijst.endTask(lijst.pidsOf(b))
            } else if (regel.doe === "vast" || regel.doe === "los") {
                lijst.vastzetten(url, regel.doe === "vast")
            } else if (regel.doe === "startVast" || regel.doe === "startLos") {
                lijst.pinToStart(desktopId, regel.doe === "startVast")
            } else if (regel.doe === "sluit") {
                // Exactly the windows the menu was opened for (a window that opened since stays).
                for (const id of key.ids) {
                    const index = lijst.indexOfWindow(id)
                    if (index)
                        taken.requestClose(index)
                }
            }
        })
    }
}
