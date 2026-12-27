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
// modules from Qt itself (KDE's only in Keyboard.qml and Animations.qml, which this screen can do without), so it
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

    // Accessibility (the button at the bottom right). Access.qml remembers it, for you alone.
    property bool largeText: false
    property bool contrast: false
    property bool screenKeys: false
    Loader { id: access; source: "Access.qml"; onLoaded: root.readAccess() }
    function readAccess() {
        for (const name of access.item ? ["largeText", "contrast", "screenKeys"] : [])
            root[name] = access.item.isOn(name, name === "contrast" && access.item.contrastTheme())
    }
    function setAccess(name, on) {
        root[name] = on
        wegTimer.restart()
        if (access.item)
            access.item.keep(name, on)
    }
    // Large text makes everything larger, as far as it fits: what is on the screen is laid out for a smaller one.
    readonly property real zoom: largeText ? Math.max(1, Math.min(1.5, height / 480 / schaal, width / 360 / schaal)) : 1

    // The colours. High contrast has those of the contrast theme Night sky (bugos_ui.py).
    readonly property color accent: contrast ? "#D6B4FD" : "#DE2F3E"
    readonly property color accentHover: contrast ? "#E4CCFE" : "#C8213A"
    readonly property color accentInk: contrast ? "#000000" : "#FFFFFF"
    readonly property color outline: "#A6A6A6"
    readonly property color ringColor: contrast ? "#FFEE32" : "#FFFFFF"
    readonly property int ring: contrast ? 3 : 2
    function ink(strength) { return contrast ? "#FFFFFF" : Qt.rgba(1, 1, 1, strength) }       // words and lines
    function surface(strength) { return contrast ? "#262626" : Qt.rgba(1, 1, 1, strength) }   // under the pointer, or not to be used yet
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
        "accessibility": "M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M11.4 7.4a.6.6 0 1 0 1.2 0a.6.6 0 1 0-1.2 0M7.8 10.2L12 11.2L16.2 10.2M12 11.2V13.6M9.6 17.4L12 13.6L14.4 17.4",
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
            readAccess()   // (it can have changed on the other monitor)
            invoer = true
            authenticator.startAuthenticating()
        }
        wegTimer.restart()
        veld.forceActiveFocus()
    }
    function verberg() {
        accessPanel.visible = false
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
        color: root.zwart || root.contrast ? "#000000" : "#1E2027"
        border.width: 1
        border.color: root.contrast ? root.outline : Qt.rgba(1, 1, 1, 0.12)
        z: 10
        y: -height - 10
        x: {
            visible   // recalculate when it appears
            const p = target ? target.mapToItem(stage, 0, 0) : Qt.point(0, 0)
            const wanted = ((target ? target.width : 0) - width) / 2
            return Math.max(12 - p.x, Math.min(wanted, stage.width - 12 - p.x - width))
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
        property bool chosen: false   // what it opens is open
        readonly property bool hovered: mouse.containsMouse
        signal clicked()
        width: 48
        height: 48
        radius: 24
        color: mouse.pressed ? root.surface(0.32) : hovered || activeFocus || chosen ? root.surface(0.22) : root.contrast ? "#000000" : Qt.rgba(1, 1, 1, 0.10)
        border.width: activeFocus ? root.ring : 1
        border.color: activeFocus ? root.ringColor : root.contrast ? root.outline : Qt.rgba(1, 1, 1, 0.16)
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
        Tooltip { target: button; text: button.chosen ? "" : button.label }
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
        visible: opacity > 0 && !root.contrast && wallpaper.status === Image.Ready
        opacity: root.invoer || root.zonderWachtwoord ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: root.ms(250) } }
        blurEnabled: true
        blur: 0.85
        blurMax: 48
        autoPaddingEnabled: false
    }
    Rectangle {
        anchors.fill: parent
        objectName: "shade"
        color: "black"
        opacity: root.contrast ? 1 : root.invoer || root.zonderWachtwoord ? 0.4 : 0.2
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

    // Everything on the wallpaper. With large text it is laid out for a smaller screen and then drawn larger.
    Item {
        id: stage
        objectName: "stage"
        width: root.width / root.zoom
        height: root.height / root.zoom
        scale: root.zoom
        transformOrigin: Item.TopLeft

        // ------------------------------------------------------------------------------------- the clock (no input)
        Column {
            id: grooteKlok
            objectName: "grooteKlok"
            readonly property real room: parent.width - 2 * anchors.leftMargin   // (smaller letters when the date is wider)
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
                width: grooteKlok.room
                fontSizeMode: Text.HorizontalFit
                text: Qt.formatTime(root.nu, Qt.locale().timeFormat(Locale.ShortFormat))   // 14:05 or 2:05 PM (Formats)
                textFormat: Text.PlainText
                color: "white"
                font.pixelSize: Math.round(96 * root.schaal)
                font.weight: Font.Light
                style: Text.Raised; styleColor: Qt.rgba(0, 0, 0, 0.3)
            }
            Text {
                width: grooteKlok.room
                fontSizeMode: Text.HorizontalFit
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
                    color: root.contrast ? "#000000" : Qt.rgba(1, 1, 1, 0.14)
                    border.width: 1
                    border.color: root.contrast ? root.outline : Qt.rgba(1, 1, 1, 0.18)
                    Icon { anchors.centerIn: parent; width: 18; height: 18; name: "lock" }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.tr("Druk op een toets of klik", "Press a key or click")
                    color: root.ink(0.8)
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
            // With the on-screen keyboard it stands above that, with room for a message. When not everything fits, your picture goes
            // first, and then your name.
            readonly property real fieldNeeds: (52 + (fieldWidth < 350 * root.schaal ? 60 : 40)) * root.schaal + spacing
            readonly property real nameNeeds: 38 * root.schaal + spacing + fieldNeeds
            readonly property real needs: 152 + spacing + nameNeeds
            readonly property real space: board.visible ? board.y - 20 : Infinity
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: -20 + (meldingTekst.visible ? (meldingTekst.height + spacing) / 2 : 0)
            states: State {
                when: board.visible
                AnchorChanges { target: blok; anchors.verticalCenter: undefined; anchors.top: stage.top }
                PropertyChanges {
                    blok.anchors.topMargin: Math.max(20, board.y - (blok.space >= blok.needs ? blok.needs
                                                                    : blok.space >= blok.nameNeeds ? blok.nameNeeds : blok.fieldNeeds))
                }
            }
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
                objectName: "picture"
                visible: blok.space >= blok.needs
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 152
                Layout.preferredHeight: 152
                Rectangle {
                    anchors.centerIn: parent
                    width: 152; height: 152; radius: 76
                    color: "transparent"
                    border.width: 10
                    visible: !root.contrast
                    border.color: Qt.rgba(0.87, 0.18, 0.24, 0.22)
                }
                Rectangle {
                    anchors.centerIn: parent
                    width: 134; height: 134; radius: 67
                    color: "transparent"
                    border.width: 3
                    border.color: root.ink(0.85)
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
                            color: root.accentInk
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
                objectName: "name"
                visible: blok.space >= blok.nameNeeds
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
                color: root.contrast ? "#000000" : Qt.rgba(1, 1, 1, 0.92)
                border.width: veld.activeFocus ? root.ring : root.contrast ? 1 : 0
                border.color: !root.contrast ? root.accent : veld.activeFocus ? root.ringColor : root.outline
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
                    color: root.contrast ? "#FFFFFF" : "#16171C"
                    selectionColor: root.accent
                    selectedTextColor: root.accentInk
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
                        color: root.contrast ? "#FFFFFF" : "#565B69"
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
                    color: !kijkMuis.containsMouse ? "transparent" : root.contrast ? "#262626" : "#EAE6E6"
                    border.width: activeFocus ? root.ring : 0
                    border.color: root.contrast ? root.ringColor : root.accent
                    activeFocusOnTab: true
                    Keys.onSpacePressed: aan = !aan
                    Keys.onReturnPressed: root.probeer()
                    Keys.onEnterPressed: root.probeer()
                    Accessible.role: Accessible.CheckBox
                    Accessible.name: root.tr("Wachtwoord tonen", "Show password")
                    Accessible.checked: aan
                    Accessible.onPressAction: aan = !aan
                    Accessible.onToggleAction: aan = !aan
                    Icon { anchors.centerIn: parent; width: 20; height: 20; name: kijk.aan ? "eyeOff" : "eye"; color: root.contrast ? "#FFFFFF" : "#454A56" }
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
                    color: veld.text !== "" ? (gaanMuis.containsMouse ? root.accentHover : root.accent) : root.contrast ? "#262626" : "#8F8888"
                    Behavior on color { ColorAnimation { duration: root.ms(150) } }
                    Accessible.role: Accessible.Button
                    Accessible.name: root.tr("Ontgrendelen", "Unlock")
                    Accessible.onPressAction: root.probeer()
                    Icon { anchors.centerIn: parent; width: 20; height: 20; name: "next"; lineWidth: 2.4; color: veld.text !== "" ? root.accentInk : "white" }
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
                color: zonderMuis.containsMouse ? root.accentHover : root.accent
                border.width: activeFocus ? root.ring : 0
                border.color: root.ringColor
                // The only way on, so it has the keyboard as soon as it is there: Enter or space unlocks (B199).
                activeFocusOnTab: true
                onVisibleChanged: if (visible) forceActiveFocus()
                Keys.onReturnPressed: Qt.quit()
                Keys.onEnterPressed: Qt.quit()
                Keys.onSpacePressed: Qt.quit()
                Accessible.role: Accessible.Button
                Accessible.name: root.tr("Ontgrendelen", "Unlock")
                Accessible.onPressAction: Qt.quit()
                Icon { anchors.centerIn: parent; width: 28; height: 28; name: "unlock"; color: root.accentInk }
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
            id: sleepButton
            objectName: "slaapKnop"
            visible: root.suspendToRamSupported && (root.invoer || root.zonderWachtwoord)
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 32
            icon: "sleep"
            label: root.tr("Slaapstand", "Sleep")
            onClicked: { root.verberg(); root.suspendToRam() }
        }

        RoundButton {
            id: accessButton
            objectName: "accessButton"
            visible: root.invoer || root.zonderWachtwoord
            anchors.right: sleepButton.visible ? sleepButton.left : parent.right
            anchors.rightMargin: sleepButton.visible ? 12 : 32
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 32
            icon: "accessibility"
            label: root.tr("Toegankelijkheid", "Accessibility")
            chosen: accessPanel.visible
            onClicked: { wegTimer.restart(); accessPanel.visible = !accessPanel.visible }
        }

        // The on-screen keyboard types in the password field.
        OnScreenKeyboard {
            id: board
            objectName: "screenKeyboard"
            visible: root.screenKeys && root.invoer && !root.zonderWachtwoord
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 92
            width: Math.min(parent.width - 24, 720)
            room: (parent.height - 92) * 0.52
            dutch: root.nederlands
            contrast: root.contrast
            layout: keyboardState.item ? keyboardState.item.layout : ""
            accent: root.accent
            accentInk: root.accentInk
            onTyped: text => {
                if (!veld.enabled)
                    return
                veld.forceActiveFocus()
                veld.remove(veld.selectionStart, veld.selectionEnd)
                veld.insert(veld.cursorPosition, text)
            }
            onErase: {
                if (!veld.enabled)
                    return
                veld.forceActiveFocus()
                if (veld.selectionStart !== veld.selectionEnd)
                    veld.remove(veld.selectionStart, veld.selectionEnd)
                else
                    veld.remove(veld.cursorPosition - 1, veld.cursorPosition)
            }
            onEnter: root.probeer()
        }

        // Accessibility: three switches. A click next to it closes it.
        MouseArea {
            anchors.fill: parent
            visible: accessPanel.visible
            Accessible.ignored: true
            onClicked: accessPanel.close()
        }
        AccessPanel {
            id: accessPanel
            objectName: "accessPanel"
            anchors.right: parent.right
            anchors.rightMargin: 32
            anchors.bottom: accessButton.top
            anchors.bottomMargin: 10
            width: Math.min(parent.width - 64, 300)
            dutch: root.nederlands
            largeText: root.largeText
            contrast: root.contrast
            screenKeys: root.screenKeys
            onSwitched: (name, on) => root.setAccess(name, on)
            onClosed: root.toonInvoer()
        }
    }
}
