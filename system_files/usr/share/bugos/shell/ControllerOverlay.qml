// The controller overlay (beta): the Guide button (Xbox, PS or Home button) opens a small panel over a game, like the
// Xbox Game Bar's guide. On it: the time and battery, Volume, Brightness (only where the display has a brightness the
// system can set), Save clip and Screenshot (bugos-captures), Game mode and Close game.
//
// Opening: Shell.qml (controllerGuide) on gamepads.guide(), never while Steam or a game Steam started is in front
// (Steam's own overlay is in charge there; bugos_settings_dependencies 'controllers-overlay-steam'), and not at all in
// Console mode (gamescope: gamepads.available is false). Settings > Devices > Controllers turns it off, or makes it
// open on a long press (~/.config/bugos/controller-overlay).
//
// Moving: the D-pad or left stick moves up and down and changes a slider or switch left and right; A chooses, B or the
// Guide button closes. The keyboard works too (arrows, Enter, Esc). While it is open the shell takes the controllers
// (gamepads.grab), so the game does not see you move through it; closing gives them back at once.
import QtQuick
import QtQuick.Layouts

LaagVenster {
    id: overlay
    property var r                      // Shell.qml (root): colours, language, open and close, the quick status
    readonly property var o: r.o
    objectName: "controllerOverlay"
    soort: "overlay"
    marge: 24
    screen: r.hoofdScherm
    width: Math.round(340 * r.schaal)
    height: Math.round(paneel.implicitHeight)
    visible: r.open === "controller"

    function tr(nl, en) { return r.tr(nl, en) }
    readonly property bool hasPads: typeof gamepads !== "undefined" && gamepads !== null

    // The window that was in front when the overlay opened ({ appId, pid, title }), for Close game.
    property var target: null
    property int gekozen: 0
    property bool closeArmed: false     // Close game was chosen once: A again closes it
    property var now: new Date()

    readonly property var status: r.snelStatus || ({})
    readonly property bool hasBrightness: typeof status.helderheid === "number"
    readonly property var rows: {
        const list = [{ key: "volume", kind: "slider", icon: "audio-volume-high",
                        title: tr("Volume", "Volume"), value: Number(status.volume || 0) }]
        if (hasBrightness)
            list.push({ key: "brightness", kind: "slider", icon: "brightness-high",
                        title: tr("Helderheid", "Brightness"), value: Number(status.helderheid) })
        list.push({ key: "clip", kind: "button", icon: "media-record", title: tr("Clip opslaan", "Save clip") })
        list.push({ key: "screenshot", kind: "button", icon: "camera-photo",
                    title: tr("Schermafbeelding", "Screenshot") })
        list.push({ key: "gamemode", kind: "switch", icon: "input-gaming",
                    title: tr("Game-modus", "Game mode"), value: status.spel === true })
        if (target)
            list.push({ key: "close", kind: "button", icon: "window-close",
                        title: closeArmed ? tr("Nogmaals A om te sluiten", "Press A again to close")
                                          : tr("Game sluiten", "Close game"),
                        detail: closeArmed ? "" : target.title })
        return list
    }
    readonly property string currentKey: rows.length > 0 ? rows[Math.max(0, Math.min(gekozen, rows.length - 1))].key : ""

    // -------------------------------------------------------------------------------------- open and close ---
    function openen(window) {
        target = window || null
        gekozen = 0
        closeArmed = false
        now = new Date()
    }
    onVisibleChanged: {
        if (hasPads)
            gamepads.grab(visible)
        if (visible)
            focusItem.forceActiveFocus()
        else
            closeArmed = false
    }
    function close() { r.sluitAlles() }

    // ------------------------------------------------------------------------------------------- moving ---
    function move(step) {
        if (rows.length === 0)
            return
        gekozen = (gekozen + step + rows.length) % rows.length
        closeArmed = false
    }
    function change(step) {
        const row = rows[gekozen]
        if (!row)
            return
        if (row.kind === "slider") {
            const value = Math.max(row.key === "brightness" ? 5 : 0, Math.min(100, row.value + step * 5))
            setQuick(row.key === "volume" ? "volume" : "helderheid", String(value), value)
        } else if (row.kind === "switch") {
            toggle(row)
        }
    }
    function choose() {
        const row = rows[gekozen]
        if (!row)
            return
        if (row.kind === "switch") {
            toggle(row)
        } else if (row.key === "clip") {
            // bugos-captures says itself whether a clip was saved (a notification that gets through game mode).
            opdracht.voerUit(["bugos-captures", "replay"], "overlay-clip")
            close()
        } else if (row.key === "screenshot") {
            // Close first, so the overlay is not in the picture; Spectacle then takes the screen a moment later.
            close()
            shotTimer.restart()
        } else if (row.key === "close") {
            if (!closeArmed) {
                closeArmed = true
                return
            }
            closeTarget()
        }
    }
    function toggle(row) {
        if (row.key === "gamemode")
            setQuick("spel", row.value ? "uit" : "aan", !row.value)
    }
    // Change one quick setting (bugos-start-data --zet, as the quick menu does) and show it at once.
    function setQuick(what, value, shown) {
        const s = Object.assign({}, r.snelStatus || {})
        s[what] = shown
        r.snelStatus = s
        r.snelZet(what, value)
    }
    // Close game: ask the window to close (like its close button); if it is still there after a few seconds, end its
    // process (only one of this user's: gamepads.endProcess).
    function closeTarget() {
        const t = target
        close()
        if (!t)
            return
        r.closeWindow(t)
        closeCheck.window = t
        closeCheck.restart()
    }

    Timer { id: shotTimer; interval: 400; onTriggered: opdracht.voerUit(["bugos-captures", "screenshot"], "overlay-shot") }
    Timer {
        id: closeCheck
        property var window: null
        interval: 5000
        onTriggered: {
            if (window && overlay.r.windowOpen(window) && overlay.hasPads)
                gamepads.endProcess(window.pid)
            window = null
        }
    }
    Timer { interval: 15000; running: overlay.visible; repeat: true; onTriggered: overlay.now = new Date() }

    Connections {
        target: overlay.hasPads ? gamepads : null
        ignoreUnknownSignals: true
        function onNavigate(direction) {
            if (!overlay.visible)
                return
            if (direction === "up")
                overlay.move(-1)
            else if (direction === "down")
                overlay.move(1)
            else
                overlay.change(direction === "left" ? -1 : 1)
        }
        function onAccept() { if (overlay.visible) overlay.choose() }
        function onBack() { if (overlay.visible) overlay.close() }
    }
    Connections {
        target: opdracht
        function onKlaar(sleutel, code, uitvoer) {
            // bugos-captures could not reach the service at all: it said so itself (notify-send); log it here.
            if ((sleutel === "overlay-clip" || sleutel === "overlay-shot") && code !== 0)
                console.warn("BugOS-schil: controller overlay:", sleutel, "exit", code)
        }
    }

    // ---------------------------------------------------------------------------------------------- the panel ---
    Item {
        id: focusItem
        objectName: "overlayKeys"
        anchors.fill: parent
        focus: true
        Keys.onUpPressed: overlay.move(-1)
        Keys.onDownPressed: overlay.move(1)
        Keys.onLeftPressed: overlay.change(-1)
        Keys.onRightPressed: overlay.change(1)
        Keys.onReturnPressed: overlay.choose()
        Keys.onEnterPressed: overlay.choose()
        Keys.onSpacePressed: overlay.choose()
        Keys.onEscapePressed: overlay.close()
    }

    Rectangle {
        id: paneel
        width: parent.width
        implicitHeight: kolom.implicitHeight + 32
        radius: overlay.o.rGroot
        color: overlay.o.surface
        border.color: overlay.o.rand

        ColumnLayout {
            id: kolom
            x: 16
            y: 16
            width: parent.width - 32
            spacing: 6

            // The time, and the battery of this PC and of the controller.
            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 6
                Text {
                    objectName: "overlayClock"
                    text: Qt.formatTime(overlay.now, Qt.locale().timeFormat(Locale.ShortFormat))
                    textFormat: Text.PlainText
                    color: overlay.o.tekst
                    font.pixelSize: Math.round(22 * overlay.r.schaal)
                    font.weight: Font.DemiBold
                }
                Item { Layout.fillWidth: true }
                Text {
                    objectName: "overlayBattery"
                    readonly property var pc: overlay.status.batterij
                    readonly property int pad: overlay.hasPads ? gamepads.lastBattery : -1
                    text: [typeof pc === "number" ? overlay.tr("Pc ", "PC ") + pc + "%" : "",
                           pad >= 0 ? overlay.tr("Controller ", "Controller ") + pad + "%" : ""]
                          .filter(x => x !== "").join("  ·  ")
                    textFormat: Text.PlainText
                    visible: text !== ""
                    color: overlay.o.tekst2
                    font.pixelSize: Math.round(13 * overlay.r.schaal)
                }
            }

            Repeater {
                model: overlay.rows
                delegate: Rectangle {
                    id: rij
                    required property var modelData
                    required property int index
                    readonly property bool chosen: index === overlay.gekozen
                    objectName: "overlayRow-" + modelData.key
                    Layout.fillWidth: true
                    implicitHeight: Math.round((modelData.kind === "slider" ? 62 : 48) * overlay.r.schaal)
                    radius: overlay.o.rKnop
                    color: chosen ? overlay.o.accentZacht : "transparent"
                    border.color: chosen ? overlay.o.accent : "transparent"
                    border.width: chosen ? 2 : 0

                    MouseArea {
                        anchors.fill: parent
                        Accessible.role: Accessible.Button
                        Accessible.name: rij.modelData.title
                        onClicked: { overlay.gekozen = rij.index; overlay.choose() }
                    }
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        anchors.rightMargin: 12
                        anchors.topMargin: 6
                        anchors.bottomMargin: 6
                        spacing: 6
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            Image {
                                Layout.preferredWidth: 20
                                Layout.preferredHeight: 20
                                sourceSize.width: 40
                                sourceSize.height: 40
                                source: "image://icon/" + rij.modelData.icon + "?kleur="
                                        + String(rij.modelData.key === "close" ? overlay.o.fout : overlay.o.tekst).slice(-6)
                            }
                            Text {
                                Layout.fillWidth: true
                                text: rij.modelData.title
                                textFormat: Text.PlainText
                                color: rij.modelData.key === "close" ? overlay.o.fout : overlay.o.tekst
                                font.pixelSize: Math.round(15 * overlay.r.schaal)
                                elide: Text.ElideRight
                            }
                            Text {
                                visible: rij.modelData.kind === "slider"
                                text: visible ? rij.modelData.value + "%" : ""
                                textFormat: Text.PlainText
                                color: overlay.o.tekst2
                                font.pixelSize: Math.round(13 * overlay.r.schaal)
                            }
                            Text {
                                visible: !!rij.modelData.detail
                                Layout.maximumWidth: Math.round(120 * overlay.r.schaal)
                                text: rij.modelData.detail || ""
                                textFormat: Text.PlainText
                                color: overlay.o.tekst3
                                font.pixelSize: Math.round(12 * overlay.r.schaal)
                                elide: Text.ElideRight
                            }
                            // A switch (Game mode).
                            Rectangle {
                                visible: rij.modelData.kind === "switch"
                                Layout.preferredWidth: 40
                                Layout.preferredHeight: 20
                                radius: 10
                                color: rij.modelData.value ? overlay.o.accent : "transparent"
                                border.color: rij.modelData.value ? overlay.o.accent : overlay.o.schuifUit
                                Rectangle {
                                    width: 12
                                    height: 12
                                    radius: 6
                                    y: 4
                                    x: rij.modelData.value ? parent.width - 16 : 4
                                    color: rij.modelData.value ? overlay.o.accentTekst : overlay.o.schuifUit
                                }
                            }
                        }
                        // A slider (Volume, Brightness): left and right change it.
                        Rectangle {
                            visible: rij.modelData.kind === "slider"
                            Layout.fillWidth: true
                            Layout.leftMargin: 32
                            height: overlay.o.schuifSpoor
                            radius: height / 2
                            color: overlay.o.rand
                            Rectangle {
                                width: parent.width * Math.max(0, Math.min(1, (rij.modelData.value || 0) / 100))
                                height: parent.height
                                radius: parent.radius
                                color: overlay.o.accent
                            }
                        }
                    }
                }
            }

            // What the buttons do: one line, like the Game Bar's hints.
            Text {
                Layout.fillWidth: true
                Layout.topMargin: 6
                text: overlay.tr("A  Kiezen     B  Terug", "A  Select     B  Back")
                color: overlay.o.tekst3
                font.pixelSize: Math.round(12 * overlay.r.schaal)
                horizontalAlignment: Text.AlignRight
            }
        }
    }
}
