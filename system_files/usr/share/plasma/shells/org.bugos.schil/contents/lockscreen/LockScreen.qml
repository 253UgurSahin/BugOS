// BugOS lock screen (phase 3 of the BugOS shell, docs/STANDALONE.md).
//
// What you see is BugOS; the security stays KDE's. kscreenlocker_greet loads this file (shell package
// org.bugos.schil, chosen with PLASMA_DEFAULT_SHELL in bugos-sessie) and passes in (checked against kscreenlocker
// Plasma/6.5, greeter/greeterapp.cpp and pamauthenticators.h):
//   authenticator            startAuthenticating(), respond(password), signals succeeded() and failed(kind),
//                            properties prompt, infoMessage, errorMessage, hadPrompt, busy
//   kscreenlocker_userName   your user name
//   kscreenlocker_userImage  your picture (path), or empty
// and reads/connects these on the root item: locked, viewVisible, suspendToRamSupported, suspendToDiskSupported,
// suspendToRam(), suspendToDisk(). Unlocking = Qt.quit() after a successful password (that is how KDE does it too).
//
// Same look as the BugOS login screen (/usr/share/sddm/themes/bugos/Main.qml): icons instead of text buttons, drawn
// from the line paths of the BugOS icon theme with QtQuick.Shapes; blur and round pictures with QtQuick.Effects.
// If this file fails to load, kscreenlocker falls back to its own emergency screen: you are never locked out. Only
// modules from Qt Quick itself (KDE's only in Keyboard.qml and Animations.qml, which this screen can do without), so it
// can be tested outside the greeter (tools/test_lockscreen.py).
// Try it without really locking:
//   /usr/libexec/kscreenlocker_greet --testing --shell org.bugos.schil
import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import QtQuick.Shapes
import QtQuick.Effects

Item {
    id: root

    // kscreenlocker looks up these names on this item (do not rename).
    property bool locked: false
    property bool viewVisible: false
    property bool suspendToRamSupported: false
    property bool suspendToDiskSupported: false
    signal suspendToRam()
    signal suspendToDisk()

    implicitWidth: 800
    implicitHeight: 600

    readonly property color accent: "#DE2F3E"
    // True black (OLED, Settings > Appearance): the colour scheme BugOSBlack makes the window colour pure black. Then
    // the lock screen shows the true-black Dot (contents/images_black) on #000000, and the tooltips are black too.
    SystemPalette { id: palet }
    readonly property bool zwart: palet.window.hslLightness < 0.02
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }
    readonly property real schaal: Qt.application.font.pointSize > 0
        ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1

    // Icons: paths from the BugOS icon theme (24x24, line width 2); circles and rectangles as arcs and lines.
    readonly property var paths: ({
        "sleep": "M19.5 14.6A8 8 0 1 1 9.4 4.5a6.4 6.4 0 0 0 10.1 10.1z",
        "next": "M9.5 5.5L16 12L9.5 18.5",
        "eye": "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0",
        "eyeOff": "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0M3.5 3.5L20.5 20.5",
        "lock": "M7.5 10.5h9a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2zM8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5",
        "unlock": "M7.5 10.5h9a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2zM8.5 10.5V8a3.5 3.5 0 0 1 6.8-1.2"
    })

    // Two states, like Windows: first only the clock; a key or a click shows your name and the password field.
    property bool invoer: false
    property string melding: ""
    property bool zonderWachtwoord: false   // unlocked without a password (e.g. fingerprint): one more click
    property date nu: new Date()
    Loader { id: keyboardState; source: "Keyboard.qml" }
    // Every animation here takes ms(its usual time): with Animation effects off (Settings > Accessibility) nothing fades,
    // slides or shakes.
    Loader { id: animations; source: "Animations.qml" }
    function ms(time) { return Math.round(time * (animations.item ? animations.item.factor : 1)) }

    function toonInvoer() {
        if (zonderWachtwoord) {   // no password needed any more: the keyboard stays with the Unlock button
            zonderKnop.forceActiveFocus()
            return
        }
        if (!invoer) {
            invoer = true
            authenticator.startAuthenticating()
        }
        wegTimer.restart()
        veld.forceActiveFocus()
    }
    function verberg() {
        invoer = false
        veld.text = ""
        kijk.aan = false
        melding = ""
        // Otherwise the next key goes nowhere (the field is gone).
        if (zonderWachtwoord)
            zonderKnop.forceActiveFocus()
        else
            root.forceActiveFocus()
    }
    function probeer() {
        if (veld.text === "" || wachten.running)
            return
        kijk.aan = false
        melding = ""   // wrong again: then it comes back, to be seen and read once more
        authenticator.respond(veld.text)
    }

    Component.onCompleted: authenticator.startAuthenticating()

    Connections {
        target: authenticator
        function onFailed(soort) {
            if (soort != 0)   // another method (fingerprint, smartcard) that failed: say nothing
                return
            root.melding = root.tr("Het wachtwoord klopt niet. Probeer het nog eens.",
                                   "That password is not right. Try again.")
            veld.text = ""
            schud.start()
            wachten.restart()   // wait a moment, like KDE (and then start again)
        }
        function onSucceeded() {
            if (authenticator.hadPrompt)
                Qt.quit()
            else
                root.zonderWachtwoord = true
        }
        function onInfoMessageChanged() { if (authenticator.infoMessage) root.melding = authenticator.infoMessage }
        function onErrorMessageChanged() { if (authenticator.errorMessage) root.melding = authenticator.errorMessage }
        // KDE sends this right after the screen has loaded as well. Only take the keyboard when the field is there: otherwise the
        // key that should show it never arrives at the screen (Keys.onPressed below) (B189).
        function onPromptForSecretChanged() { if (root.invoer) veld.forceActiveFocus() }
    }

    Timer {
        id: wachten
        interval: 3000
        onTriggered: authenticator.startAuthenticating()
    }
    Timer {   // nothing done and nothing typed: back to only the clock
        id: wegTimer
        interval: 30000
        onTriggered: if (veld.text === "") root.verberg()
    }
    Timer {
        interval: 1000; repeat: true; running: true; triggeredOnStart: true
        onTriggered: root.nu = new Date()
    }

    // ------------------------------------------------------------------------------------- building blocks
    // An icon from 'paths' (drawn in a 24x24 box, scaled to the size of the item).
    component Icon: Item {
        id: icon
        property string name
        property color color: "white"
        property real lineWidth: 2
        implicitWidth: 22
        implicitHeight: 22
        Shape {
            width: 24
            height: 24
            scale: icon.width / 24
            transformOrigin: Item.TopLeft
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: icon.color
                strokeWidth: icon.lineWidth
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: root.paths[icon.name] || "" }
            }
        }
    }

    // A tooltip that appears when you hover a button (and always stays on screen).
    component Tooltip: Rectangle {
        id: tip
        property Item target
        property string text
        visible: text !== "" && target !== null && target.hovered
        width: tipText.implicitWidth + 22
        height: tipText.implicitHeight + 12
        radius: 8
        color: root.zwart ? "#000000" : "#1E2027"
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, 0.12)
        z: 10
        y: -height - 10
        x: {
            visible   // recalculate when it appears
            const p = target ? target.mapToItem(root, 0, 0) : Qt.point(0, 0)
            const wanted = ((target ? target.width : 0) - width) / 2
            return Math.max(12 - p.x, Math.min(wanted, root.width - 12 - p.x - width))
        }
        Text {
            id: tipText
            anchors.centerIn: parent
            text: tip.text
            color: "white"
            font.pixelSize: Math.round(13 * root.schaal)
            textFormat: Text.PlainText
        }
    }

    // A round glass button with only an icon; its name is in the tooltip (and for screen readers).
    component RoundButton: Rectangle {
        id: button
        property string icon
        property string label
        readonly property bool hovered: mouse.containsMouse
        signal clicked()
        width: 48
        height: 48
        radius: 24
        color: mouse.pressed ? Qt.rgba(1, 1, 1, 0.32) : (hovered || activeFocus ? Qt.rgba(1, 1, 1, 0.22) : Qt.rgba(1, 1, 1, 0.10))
        border.width: activeFocus ? 2 : 1
        border.color: activeFocus ? "white" : Qt.rgba(1, 1, 1, 0.16)
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: label
        Accessible.onPressAction: clicked()
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        Keys.onSpacePressed: clicked()
        Behavior on color { ColorAnimation { duration: root.ms(120) } }
        Icon { anchors.centerIn: parent; width: 22; height: 22; name: button.icon }
        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: button.clicked()
        }
        Tooltip { target: button; text: button.label }
    }

    // ------------------------------------------------------------------------------------- background
    Rectangle { objectName: "achtergrond"; anchors.fill: parent; color: root.zwart ? "#000000" : "#0E0F13" }
    Image {
        id: wallpaper
        objectName: "wallpaper"
        anchors.fill: parent
        source: "file:///usr/share/wallpapers/bugos/contents/" + (root.zwart ? "images_black" : "images_dark") + "/3840x2160.jpg"
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        // The pictures are read one by one, and your photo can be any amount of work (B638). So the wallpaper goes first, and it stays
        // when it is read again, for a screen with another size or scale.
        property bool wasRead: false
        onStatusChanged: if (status === Image.Ready || status === Image.Error) wasRead = true
        retainWhileLoading: true
        // In pixels of the screen, or it is blurry at 125 % and up; and never more than the picture has.
        sourceSize: Qt.size(Math.min(3840, Math.ceil(root.width * Screen.devicePixelRatio)),
                            Math.min(2160, Math.ceil(root.height * Screen.devicePixelRatio)))
    }
    // Sharp with only the clock; softly blurred (like frosted glass) once you unlock. If the computer cannot draw
    // the blur, the plain wallpaper stays.
    MultiEffect {
        anchors.fill: wallpaper
        source: wallpaper
        visible: opacity > 0 && wallpaper.status === Image.Ready
        opacity: root.invoer || root.zonderWachtwoord ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: root.ms(250) } }
        blurEnabled: true
        blur: 0.85
        blurMax: 48
        autoPaddingEnabled: false
    }
    Rectangle {
        anchors.fill: parent
        color: "black"
        opacity: root.invoer || root.zonderWachtwoord ? 0.4 : 0.2
        Behavior on opacity { NumberAnimation { duration: root.ms(250) } }
    }
    // A little darker at the bottom, so the clock and the buttons stand out.
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: Math.round(parent.height * 0.4)
        gradient: Gradient {
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.45) }
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: false
        onPressed: root.toonInvoer()
    }

    focus: true
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Escape) {
            root.verberg()
            event.accepted = true
            return
        }
        if (!root.invoer) {
            root.toonInvoer()
            // If you start typing straight away, that first letter is not lost.
            if (root.invoer && event.text.length === 1 && event.text >= " ")
                veld.text += event.text
            event.accepted = true
        }
    }

    // ------------------------------------------------------------------------------------- the clock (no input)
    Column {
        id: grooteKlok
        objectName: "grooteKlok"
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: Math.round(parent.width * 0.06)
        anchors.bottomMargin: Math.round(parent.height * 0.1)
        opacity: root.invoer || root.zonderWachtwoord ? 0 : 1
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: root.ms(200) } }
        // The long date of the region without its year and the words and commas around that, the same as on the sign-in screen
        // (dateText in the Main.qml of the SDDM theme): "Tuesday, December 22", "dinsdag 22 december".
        function dateText(day) {
            const year = /^(?:'[^']*'|[^'dMy])*y+(?:'[^']*'|[^'dMy])*|(?:'[^']*'|[^'dMy])*y+(?:'[^']*'|[^'dMy])*$|[\s,]*y+(?:\.?\s*'[^']*')?/
            return day.toLocaleDateString(Qt.locale(), Qt.locale().dateFormat(Locale.LongFormat).replace(year, ""))
        }
        Text {
            text: Qt.formatTime(root.nu, Qt.locale().timeFormat(Locale.ShortFormat))   // 14:05 or 2:05 PM (Formats)
            textFormat: Text.PlainText
            color: "white"
            font.pixelSize: Math.round(96 * root.schaal)
            font.weight: Font.Light
            style: Text.Raised; styleColor: Qt.rgba(0, 0, 0, 0.3)
        }
        Text {
            text: grooteKlok.dateText(root.nu)
            textFormat: Text.PlainText
            color: "white"
            font.pixelSize: Math.round(26 * root.schaal)
            style: Text.Raised; styleColor: Qt.rgba(0, 0, 0, 0.3)
        }
        Item { width: 1; height: 24 }
        // A lock and a short hint: press a key or click.
        Row {
            spacing: 10
            Rectangle {
                width: 36; height: 36; radius: 18
                anchors.verticalCenter: parent.verticalCenter
                color: Qt.rgba(1, 1, 1, 0.14)
                border.width: 1
                border.color: Qt.rgba(1, 1, 1, 0.18)
                Icon { anchors.centerIn: parent; width: 18; height: 18; name: "lock" }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.tr("Druk op een toets of klik", "Press a key or click")
                color: Qt.rgba(1, 1, 1, 0.8)
                font.pixelSize: Math.round(15 * root.schaal)
            }
        }
    }

    // ------------------------------------------------------------------------------------- name and password
    // As wide as the screen allows, with everything in the middle: a long name does not push the password field aside. A
    // message under the field does not move it either.
    ColumnLayout {
        id: blok
        objectName: "invoerBlok"
        readonly property real fieldWidth: Math.min(width, 380)
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -20 + (meldingTekst.visible ? (meldingTekst.height + spacing) / 2 : 0)
        width: parent.width - 48
        spacing: 16
        opacity: root.invoer || root.zonderWachtwoord ? 1 : 0
        // At once, not with the first frame of the fade: a field that is not on the screen yet takes no keys, and the letters
        // you typed before that frame were lost (B189).
        visible: root.invoer || root.zonderWachtwoord || opacity > 0
        enabled: visible
        Behavior on opacity { NumberAnimation { duration: root.ms(200) } }

        // Your picture (or the first letter of your name), with a soft glow in the BugOS colour.
        Item {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 152
            Layout.preferredHeight: 152
            Rectangle {
                anchors.centerIn: parent
                width: 152; height: 152; radius: 76
                color: "transparent"
                border.width: 10
                border.color: Qt.rgba(0.87, 0.18, 0.24, 0.22)
            }
            Rectangle {
                anchors.centerIn: parent
                width: 134; height: 134; radius: 67
                color: "transparent"
                border.width: 3
                border.color: Qt.rgba(1, 1, 1, 0.85)
            }
            Item {
                anchors.centerIn: parent
                width: 124; height: 124
                Rectangle {
                    anchors.fill: parent
                    radius: width / 2
                    color: root.accent
                    Text {
                        anchors.centerIn: parent
                        visible: foto.status !== Image.Ready
                        text: (kscreenlocker_userName || "?").charAt(0).toUpperCase()
                        textFormat: Text.PlainText
                        color: "white"
                        font.pixelSize: 52
                        font.weight: Font.DemiBold
                    }
                }
                Image {
                    id: foto
                    anchors.fill: parent
                    visible: false
                    source: kscreenlocker_userImage && wallpaper.wasRead ? "file://" + kscreenlocker_userImage : ""
                    fillMode: Image.PreserveAspectCrop
                    sourceSize.width: 248
                    asynchronous: true
                }
                Rectangle {
                    id: fotoMask
                    anchors.fill: parent
                    radius: width / 2
                    visible: false
                    layer.enabled: true
                }
                MultiEffect {
                    anchors.fill: parent
                    source: foto
                    visible: foto.status === Image.Ready
                    maskEnabled: true
                    maskSource: fotoMask
                    maskThresholdMin: 0.5
                    maskSpreadAtMin: 1.0
                }
            }
        }
        Text {
            Layout.alignment: Qt.AlignHCenter
            Layout.maximumWidth: blok.width
            elide: Text.ElideRight
            text: kscreenlocker_userName || ""
            color: "white"
            font.pixelSize: Math.round(28 * root.schaal)
            font.weight: Font.DemiBold
            textFormat: Text.PlainText
        }

        // The password field: a pill with the eye and the arrow to unlock (or, after a fingerprint, one button).
        Rectangle {
            id: veldVlak
            visible: !root.zonderWachtwoord
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: blok.fieldWidth
            Layout.preferredHeight: Math.round(52 * root.schaal)
            radius: height / 2
            color: Qt.rgba(1, 1, 1, 0.92)
            border.width: veld.activeFocus ? 2 : 0
            border.color: root.accent
            transform: Translate { id: schuif }

            TextInput {
                id: veld
                objectName: "wachtwoord"
                anchors.left: parent.left
                anchors.right: kijk.left
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: 22
                anchors.rightMargin: 6
                echoMode: kijk.aan ? TextInput.Normal : TextInput.Password
                passwordCharacter: "●"
                color: "#16171C"
                font.pixelSize: Math.round(17 * root.schaal)
                clip: true
                activeFocusOnTab: true
                enabled: !wachten.running
                Accessible.name: root.tr("Wachtwoord", "Password")
                Accessible.role: Accessible.EditableText
                Accessible.passwordEdit: true
                onTextChanged: wegTimer.restart()
                Keys.onReturnPressed: root.probeer()
                Keys.onEnterPressed: root.probeer()
                Keys.onEscapePressed: root.verberg()
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: veld.text === ""
                    text: wachten.running ? root.tr("Even wachten…", "Please wait…") : root.tr("Wachtwoord", "Password")
                    color: "#6B7080"
                    font.pixelSize: veld.font.pixelSize
                }
            }
            // Show the password for a moment (and hide it again).
            Rectangle {
                id: kijk
                objectName: "kijkKnop"
                property bool aan: false
                readonly property bool hovered: kijkMuis.containsMouse
                anchors.right: gaan.left
                anchors.verticalCenter: parent.verticalCenter
                anchors.rightMargin: 4
                width: 38; height: 38; radius: 19
                color: kijkMuis.containsMouse ? "#EAE6E6" : "transparent"
                border.width: activeFocus ? 2 : 0
                border.color: root.accent
                activeFocusOnTab: true
                Keys.onSpacePressed: aan = !aan
                Keys.onReturnPressed: root.probeer()
                Keys.onEnterPressed: root.probeer()
                Accessible.role: Accessible.CheckBox
                Accessible.name: root.tr("Wachtwoord tonen", "Show password")
                Accessible.checked: aan
                Accessible.onPressAction: aan = !aan
                Accessible.onToggleAction: aan = !aan
                Icon { anchors.centerIn: parent; width: 20; height: 20; name: kijk.aan ? "eyeOff" : "eye"; color: "#5D6270" }
                MouseArea {
                    id: kijkMuis
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { kijk.aan = !kijk.aan; veld.forceActiveFocus() }
                }
                Tooltip { target: kijk; text: kijk.aan ? root.tr("Wachtwoord verbergen", "Hide password") : root.tr("Wachtwoord tonen", "Show password") }
            }
            Rectangle {
                id: gaan
                objectName: "ontgrendelKnop"
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.rightMargin: 7
                width: 38; height: 38; radius: 19
                color: veld.text !== "" ? (gaanMuis.containsMouse ? "#C8213A" : root.accent) : "#D5D0D0"
                Behavior on color { ColorAnimation { duration: root.ms(150) } }
                Accessible.role: Accessible.Button
                Accessible.name: root.tr("Ontgrendelen", "Unlock")
                Accessible.onPressAction: root.probeer()
                Icon { anchors.centerIn: parent; width: 20; height: 20; name: "next"; lineWidth: 2.4 }
                MouseArea { id: gaanMuis; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.probeer() }
            }

            SequentialAnimation {
                id: schud
                NumberAnimation { target: schuif; property: "x"; to: -12; duration: root.ms(50) }
                NumberAnimation { target: schuif; property: "x"; to: 12; duration: root.ms(70) }
                NumberAnimation { target: schuif; property: "x"; to: -8; duration: root.ms(60) }
                NumberAnimation { target: schuif; property: "x"; to: 0; duration: root.ms(50) }
            }
        }

        // Unlocked without a password (fingerprint): one round button with an open lock.
        Rectangle {
            id: zonderKnop
            objectName: "zonderWachtwoordKnop"
            readonly property bool hovered: zonderMuis.containsMouse
            visible: root.zonderWachtwoord
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 64
            Layout.preferredHeight: 64
            radius: 32
            color: zonderMuis.containsMouse ? "#C8213A" : root.accent
            border.width: activeFocus ? 2 : 0
            border.color: "white"
            // The only way on, so it has the keyboard as soon as it is there: Enter or space unlocks (B199).
            activeFocusOnTab: true
            onVisibleChanged: if (visible) forceActiveFocus()
            Keys.onReturnPressed: Qt.quit()
            Keys.onEnterPressed: Qt.quit()
            Keys.onSpacePressed: Qt.quit()
            Accessible.role: Accessible.Button
            Accessible.name: root.tr("Ontgrendelen", "Unlock")
            Accessible.onPressAction: Qt.quit()
            Icon { anchors.centerIn: parent; width: 28; height: 28; name: "unlock" }
            MouseArea { id: zonderMuis; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Qt.quit() }
            Tooltip { target: zonderKnop; text: root.tr("Ontgrendelen", "Unlock") }
        }

        Text {
            id: meldingTekst
            objectName: "melding"
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: blok.fieldWidth
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: {
                const lines = root.melding !== "" ? [root.melding] : []
                if (keyboardState.item && keyboardState.item.capsLock && !root.zonderWachtwoord)
                    lines.push(root.tr("Hoofdletters staan aan (Caps Lock).", "Caps Lock is on."))
                return lines.join("\n")
            }
            visible: text !== ""
            color: "white"
            font.pixelSize: Math.round(15 * root.schaal)
            textFormat: Text.PlainText
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
    }

    // ------------------------------------------------------------------------------------- sleep
    RoundButton {
        objectName: "slaapKnop"
        visible: root.suspendToRamSupported && (root.invoer || root.zonderWachtwoord)
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 32
        icon: "sleep"
        label: root.tr("Slaapstand", "Sleep")
        onClicked: { root.verberg(); root.suspendToRam() }
    }
}
