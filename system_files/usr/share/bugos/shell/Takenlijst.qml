// De takenlijst op de taakbalk: vastgezette apps en open vensters, één knop per app (zoals Windows 11).
// Fase 1-2 (docs/STANDALONE.md): via libtaskmanager (org.kde.taskmanager), dat de vensterlijst van KWin leest.
// bugos-shell mag die lijst lezen (X-KDE-Wayland-Interfaces in bugos-shell.desktop). Paneel.qml laadt dit bestand met
// een Loader: is de module er niet (een test), dan blijft de takenlijst gewoon leeg.
//
// Rechtermuisknop op een app: Nieuw venster, Vastmaken aan / Losmaken van taakbalk, Vastmaken aan / Losmaken van Start,
// Venster sluiten. Het menu zelf tekent de schil (menuVraag); vastzetten bewaart de schil in ~/.config/bugos/taakbalk.
//
// Drag to reorder (like Windows 11): press an app and move the mouse a little (dragThreshold); the button follows the
// mouse and the others slide aside to show where it lands. On release the model moves the task (TasksModel.move, in
// SortManual mode) and the new order of the pinned apps goes to the shell (reordered), which saves it in
// ~/.config/bugos/taakbalk. A running app that is not pinned keeps its new place for the session, as in Windows.
// Only the left button drags; a click, right click or middle click without moving works as before.
import QtQuick
import QtQuick.Layouts
import org.kde.taskmanager as TaskManager
import org.kde.kirigami as Kirigami

Row {
    id: lijst
    property var launchers: []
    property var startIds: []                // the apps pinned to Start (desktop ids), for the right-click menu
    property real knopMaat: 40
    property color zweefKleur: "#0D000000"
    property color actiefVlak: "#14000000"   // de knop van het venster dat nu voor is
    property color actiefKleur: "#DE2F3E"
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }
    signal menuVraag(var regels, real x, var terug)
    signal vastzetten(string url, bool aan)
    signal pinToStart(string desktopId, bool pin)
    signal reordered(var launchers)          // the pinned apps in their new order, after a drag
    spacing: 4

    // Shared timing for the small taskbar animations: fast and soft, like Windows 11.
    readonly property int animDuration: 150

    // 'file:///usr/share/applications/x.desktop' of 'applications:x.desktop' -> 'applications:x.desktop'
    function launcherNaam(url) {
        const s = String(url || "")
        if (s.indexOf("applications:") === 0)
            return s
        const i = s.lastIndexOf("/")
        return s.endsWith(".desktop") && i >= 0 ? "applications:" + s.substring(i + 1) : s
    }

    TaskManager.TasksModel {
        id: taken
        objectName: "takenModel"
        groupMode: TaskManager.TasksModel.GroupApplications
        sortMode: TaskManager.TasksModel.SortManual
        separateLaunchers: false
        launchInPlace: true
        launcherList: lijst.launchers
        filterByVirtualDesktop: true
    }

    // ------------------------------------------------------------------------------------- drag to reorder
    readonly property int dragThreshold: Math.max(6, Qt.styleHints.startDragDistance)
    readonly property real step: knopMaat + spacing
    property int dragCandidate: -1   // the button the left button went down on
    property int dragIndex: -1       // the button being dragged (-1: none)
    property int dropIndex: -1       // where it would land now
    property real dragOffset: 0      // how far the mouse moved since the press
    property bool wasDragged: false  // the press became a drag: the release is not a click
    // The button whose window was active last. Clicking the taskbar gives it keyboard focus (layer-shell 'on demand'),
    // so KWin makes the window inactive before the click arrives: IsActive alone is then always false, and a click on
    // the active app activated it again instead of minimizing it, as Windows does (2026-12-13). This stays on the last
    // window that really was active; a closed window's button is gone, so this becomes null by itself.
    property Item lastActive: null
    property bool animateGaps: true
    signal landed(int index, real from)

    // How far a button slides aside while another one is dragged over it.
    function gapFor(i) {
        if (dragIndex < 0 || i === dragIndex)
            return 0
        if (dragIndex < dropIndex && i > dragIndex && i <= dropIndex)
            return -step
        if (dropIndex < dragIndex && i >= dropIndex && i < dragIndex)
            return step
        return 0
    }
    function startDrag(i) {
        dragIndex = i
        dropIndex = i
        wasDragged = true
    }
    function moveDrag(dx) {
        const last = knoppen.count - 1
        // Not past the first or the last button.
        dragOffset = Math.max(-dragIndex * step, Math.min((last - dragIndex) * step, dx))
        dropIndex = Math.max(0, Math.min(last, Math.round(dragIndex + dragOffset / step)))
    }
    function endDrag() {
        const from = dragIndex, to = dropIndex
        if (from < 0)
            return
        const remainder = dragOffset - (to - from) * step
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
    }
    add: Transition {
        enabled: lijst.layoutAnimations
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: lijst.animDuration; easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: 0.7; to: 1; duration: lijst.animDuration; easing.type: Easing.OutCubic }
    }

    Repeater {
        id: knoppen
        model: taken
        delegate: MouseArea {
            id: knop
            required property var model
            required property int index
            readonly property bool dragging: lijst.dragIndex === index
            readonly property real gap: lijst.gapFor(index)
            property real landing: 0
            property real pressX: 0
            // Was this window the active one when the mouse went down? (see lastActive)
            property bool activeOnPress: false
            readonly property bool isActive: !!model.IsActive
            onIsActiveChanged: if (isActive) lijst.lastActive = knop
            Component.onCompleted: if (isActive) lijst.lastActive = knop
            width: lijst.knopMaat
            height: lijst.knopMaat
            z: dragging || landAnim.running ? 2 : 0
            hoverEnabled: true
            preventStealing: true
            acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
            Accessible.name: model.display || ""
            Accessible.role: Accessible.Button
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
                knop.activeOnPress = !!knop.model.IsActive
                    || (lijst.lastActive === knop && !knop.model.IsMinimized && !knop.model.IsLauncher)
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
                const index = taken.makeModelIndex(knop.index)
                if (mouse.button === Qt.RightButton) {
                    lijst.openMenu(knop, index)
                } else if (mouse.button === Qt.MiddleButton || knop.model.IsLauncher) {
                    taken.requestNewInstance(index)
                } else if (knop.activeOnPress) {
                    // The app you were working in: minimize it, like Windows (a second click brings it back).
                    lijst.lastActive = null
                    taken.requestToggleMinimized(index)
                } else {
                    taken.requestActivate(index)
                }
            }

            Rectangle {
                anchors.fill: parent
                radius: 6
                color: knop.dragging ? lijst.zweefKleur
                     : knop.pressed || (knop.model.IsActive && !knop.model.IsLauncher) ? lijst.actiefVlak
                     : knop.containsMouse ? lijst.zweefKleur : "transparent"
                Behavior on color { ColorAnimation { duration: 90 } }
            }
            Kirigami.Icon {
                anchors.centerIn: parent
                width: Math.round(lijst.knopMaat * 0.6)   // 24 px op een gewone taakbalk, zoals Windows 11
                height: width
                source: knop.model.decoration
                roundToIconSize: false
                // Pressing shrinks the icon a little, as in Windows 11; it springs back on release.
                scale: knop.pressed && !knop.dragging && lijst.dragIndex < 0 ? 0.86 : 1
                Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
            }
            // Het streepje onder een open app: breder en rood voor het venster dat nu voor is.
            Rectangle {
                visible: !knop.model.IsLauncher
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 1
                width: knop.model.IsActive ? 16 : 6
                height: 3
                radius: 1.5
                color: knop.model.IsActive ? lijst.actiefKleur : "#8A8F9A"
                Behavior on width { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: 120 } }
            }
        }
    }

    function openMenu(knop, index) {
        const url = launcherNaam(knop.model.LauncherUrlWithoutIcon)
        const vast = lijst.launchers.indexOf(url) >= 0
        const desktopId = url.indexOf("applications:") === 0 ? url.substring(13) : ""
        const onStart = desktopId !== "" && lijst.startIds.indexOf(desktopId) >= 0
        const regels = [{ tekst: knop.model.display || "", kinderen: [] }]
        regels[0].aan = false
        const acties = []
        acties.push({ tekst: lijst.tr("Nieuw venster", "New window"), icoon: "window-new", doe: "nieuw" })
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
        }
        lijst.menuVraag(regels.concat([{ scheiding: true }]).concat(acties), knop.x, regel => {
            if (regel.doe === "nieuw")
                taken.requestNewInstance(index)
            else if (regel.doe === "vast" || regel.doe === "los")
                lijst.vastzetten(url, regel.doe === "vast")
            else if (regel.doe === "startVast" || regel.doe === "startLos")
                lijst.pinToStart(desktopId, regel.doe === "startVast")
            else if (regel.doe === "sluit")
                taken.requestClose(index)
        })
    }
}
