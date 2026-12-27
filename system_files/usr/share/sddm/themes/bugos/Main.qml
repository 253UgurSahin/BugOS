// BugOS inlogscherm (een thema voor SDDM, fase 3 van docs/STANDALONE.md).
//
// Step 11 design (2026-12): a big thin clock in the middle, you and one input field; no buttons in boxes: the
// keyboard layout and sleep, restart and shut down are small icons at the bottom; a warning is a line of grey text.
// Dezelfde stijl als het BugOS-vergrendelscherm, met pictogrammen in plaats van tekstknoppen. SDDM controleert het
// wachtwoord zelf (PAM); dit scherm toont alleen en geeft door. SDDM geeft mee (nagekeken in de broncode van SDDM,
// src/greeter/GreeterApp.cpp en GreeterProxy.h):
//   sddm          login(gebruiker, wachtwoord, sessie), powerOff(), reboot(), suspend(); canPowerOff, canReboot,
//                 canSuspend, hostName; signalen loginFailed(), loginSucceeded(), informationMessage(tekst)
//   userModel     rollen name, realName, icon, needsPassword; lastIndex, lastUser, count
//   sessionModel  rollen name, file, comment; lastIndex, count
//   keyboard      capsLock, layouts ...: always empty on Wayland, so Keyboard.qml asks KWin instead
//   config        theme.conf ([General] background)
//   primaryScreen SDDM's main monitor; only said once per window, so not used here (see 'hoofd' below)
// De pictogrammen zijn de lijnen van het BugOS-pictogrammenthema (/usr/share/icons/BugOS, 24x24, lijn 2), hier als
// vormen getekend (QtQuick.Shapes): scherp op elk scherm, in elke kleur, zonder extra onderdeel om SVG te lezen.
// Lukt het laden van dit bestand niet, dan valt SDDM zelf terug op zijn ingebouwde scherm (GreeterApp.cpp): inloggen
// kan dan nog steeds. Alleen modules van Qt Quick zelf (and KDE's in Keyboard.qml, which this screen can do without),
// zodat het ook buiten SDDM te testen is (tools/test_sddm_thema.py).
// Veilig proberen:  sddm-greeter-qt6 --test-mode --theme /usr/share/sddm/themes/bugos
import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import QtQuick.Effects

Rectangle {
    id: root
    width: 1280
    height: 800
    color: "#0E0F13"

    // Accessibility (the button at the bottom right). Access.qml remembers it, for everyone on this computer.
    property bool largeText: false
    property bool contrast: false
    property bool screenKeys: false
    Loader { id: access; source: "Access.qml"; onLoaded: root.readAccess() }
    function readAccess() {
        for (const name of access.item ? ["largeText", "contrast", "screenKeys"] : [])
            root[name] = access.item.isOn(name)
    }
    function setAccess(name, on) {
        root[name] = on
        if (access.item)
            access.item.keep(name, on)
    }
    onHoofdChanged: if (hoofd) readAccess()   // (it can have changed in the window of the other monitor)
    // Large text makes everything larger, as far as it fits: what is on the screen is laid out for a smaller one.
    readonly property real zoom: largeText ? Math.max(1, Math.min(1.5, height / 480, width / 360)) : 1

    // The colours. High contrast has those of the contrast theme Night sky (bugos_ui.py).
    readonly property color accent: contrast ? "#D6B4FD" : "#DE2F3E"
    readonly property color accentHover: contrast ? "#E4CCFE" : "#C8213A"
    readonly property color accentInk: contrast ? "#000000" : "#FFFFFF"
    readonly property color panel: contrast ? "#000000" : "#1E2027"
    readonly property color outline: "#A6A6A6"
    readonly property color ringColor: contrast ? "#FFEE32" : "#FFFFFF"
    readonly property int ring: contrast ? 3 : 2
    function ink(strength) { return contrast ? "#FFFFFF" : Qt.rgba(1, 1, 1, strength) }       // words and lines
    function surface(strength) { return contrast ? "#262626" : Qt.rgba(1, 1, 1, strength) }   // under the pointer, or not to be used yet
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }
    // The clock and the sign-in box are on one monitor, the others only show the wallpaper. SDDM makes a window for each
    // monitor and says 'primaryScreen' once, at that moment. That was wrong for a monitor that went off and on again or was
    // switched on after the computer, and for the ones that were left when the primary one went away: there was no password
    // field anywhere (B188). So look at what is there now: the box is on the monitor that has the keyboard. KWin gives it to
    // the window that opened last and to the one you click in; with the box on the other monitor, what you typed after
    // every start went nowhere (B194). Until a window has the keyboard: the first monitor.
    readonly property bool hoofd: Qt.application.screens.length < 2
                                  || (Qt.application.state === Qt.ApplicationActive
                                      ? Window.active : Screen.name === Qt.application.screens[0].name)

    // De pictogrammen (paden uit het BugOS-thema; cirkels en rechthoeken als boog- en lijnstukken).
    readonly property var paden: ({
        "uit": "M12 3.5v8M6.6 6.8a7.5 7.5 0 1 0 10.8 0",
        "herstart": "M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4v4.5H15",
        "slaap": "M19.5 14.6A8 8 0 1 1 9.4 4.5a6.4 6.4 0 0 0 10.1 10.1z",
        "volgende": "M9.5 5.5L16 12L9.5 18.5",
        "oog": "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0",
        "oogDicht": "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0M3.5 3.5L20.5 20.5",
        "bureaublad": "M5 4.5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2zM8.5 20h7M12 16.5V20",
        "hoofdletters": "M12 4L4.5 11.5H8.5V15h7v-3.5h4zM8.5 19h7",
        "vinkje": "M5 12.5L9.5 17L19 7.5",
        "toegankelijk": "M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M11.4 7.4a.6.6 0 1 0 1.2 0a.6.6 0 1 0-1.2 0M7.8 10.2L12 11.2L16.2 10.2M12 11.2V13.8L9.8 17.4M12 13.8L14.2 17.4",
        "letters": "M2.5 18.5L8 5.5L13.5 18.5M4.4 14H11.6M15.5 18.5L18.5 11.5L21.5 18.5M16.6 16.2H20.4",
        "contrast": "M3.5 12a8.5 8.5 0 1 0 17 0a8.5 8.5 0 1 0-17 0M12 3.5V20.5M12 8H19.5M12 12H20.5M12 16H19.5",
        "toetsen": "M4.5 6.5h15a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM6.5 10.3h.01M10.2 10.3h.01M13.8 10.3h.01M17.5 10.3h.01M8.5 14h7"
    })

    // Wie er inlogt: de laatste gebruiker (of de eerste), en met welke sessie.
    property int gebruiker: userModel.lastIndex >= 0 && userModel.lastIndex < userModel.count ? userModel.lastIndex : 0
    // The session: the one you used last time. Nobody signed in here before (no last user, e.g. a new install or the
    // live stick)? Then SDDM gives index 0, the first file by name: z-bugos-klassiek.desktop, the classic desktop. Then
    // pick 'BugOS' (plasma.desktop, the new desktop) ourselves; the Repeater below finds its index.
    readonly property bool eersteKeer: !userModel.lastUser
    property int sessie: sessionModel.lastIndex >= 0 && sessionModel.lastIndex < sessionModel.count ? sessionModel.lastIndex : 0
    property string melding: ""
    property bool inPassword: false   // which field had the keyboard last (when you type your name yourself)
    property var said: []      // what PAM said since Enter (onLoginFailed)
    property bool bezig: false
    property date nu: new Date()
    Loader { id: keyboardState; source: "Keyboard.qml" }
    readonly property bool capsLock: keyboardState.item !== null && keyboardState.item.capsLock
    // The keyboard layout as two letters ('NL', 'US') bottom left; empty when KWin does not say.
    readonly property string toetsenbord: keyboardState.item ? keyboardState.item.layout.toUpperCase() : ""

    // Gegevens van de gekozen gebruiker en sessie (uit de modellen, via een onzichtbare Repeater).
    property string gebruikerNaam: ""
    property string gebruikerEchteNaam: ""
    property string gebruikerFoto: ""
    property bool wachtwoordNodig: true
    property string sessieNaam: ""
    Repeater {
        model: userModel
        delegate: Item {
            required property int index
            required property string name
            required property string realName
            required property string icon
            required property bool needsPassword
            Component.onCompleted: bijwerken()
            function bijwerken() {
                if (index !== root.gebruiker)
                    return
                root.gebruikerNaam = name
                root.gebruikerEchteNaam = realName
                root.gebruikerFoto = icon
                root.wachtwoordNodig = needsPassword
            }
            Connections { target: root; function onGebruikerChanged() { bijwerken() } }
        }
    }
    Repeater {
        model: sessionModel
        delegate: Item {
            required property int index
            required property string name
            required property string file
            Component.onCompleted: {
                if (root.eersteKeer && String(file).replace(/^.*\//, "") === "plasma.desktop")
                    root.sessie = index
                if (index === root.sessie)
                    root.sessieNaam = name
            }
            Connections { target: root; function onSessieChanged() { if (index === root.sessie) root.sessieNaam = name } }
        }
    }

    function fotoUrl(pad) {
        // No photo: SDDM then gives its own default face (UserModel.cpp: FacesDir/.face.icon). Show the initial instead.
        if (!pad || pad.endsWith("/.face.icon") && pad.indexOf("/faces/") >= 0)
            return ""
        return pad.indexOf("/") === 0 ? "file://" + pad : pad
    }
    function letter(echteNaam, naam) {
        return (echteNaam || naam || "?").charAt(0).toUpperCase()
    }
    function inloggen() {
        const naam = userModel.count > 0 ? gebruikerNaam : naamVeld.text.trim()
        if (naam === "" || bezig)
            return
        bezig = true
        kijk.aan = false
        melding = ""
        said = []
        sddm.login(naam, wachtwoord.text, sessie)
    }
    function kiesGebruiker(i) {
        if (i < 0 || i >= userModel.count)
            return
        gebruiker = i
        wachtwoord.text = ""
        kijk.aan = false
        melding = ""
        wachtwoord.forceActiveFocus()
    }
    function volgendeGebruiker(stap) {
        if (userModel.count > 1)
            kiesGebruiker((gebruiker + stap + userModel.count) % userModel.count)
    }
    function kiesSessie(i) {
        sessie = i
        sessieLijst.visible = false
        if (userModel.count === 0 && naamVeld.text === "")
            naamVeld.forceActiveFocus()
        else
            wachtwoord.forceActiveFocus()
    }

    // SDDM passes on every line that PAM says and ends a refusal with PAM's own word for it ("Authentication failure",
    // "Permission denied", in the language of the computer) and loginFailed, twice (SDDM 0.21, Display.cpp: slotAuthError
    // and slotAuthenticationFinished). A line before that word is the reason: screen time (bugos_family.py), an account
    // that expired. The password can be right then. Without a reason it is the password.
    Connections {
        target: sddm
        function onLoginFailed() {
            root.bezig = false
            root.melding = root.said.slice(0, -1).join("\n")
                || root.tr("Het wachtwoord klopt niet. Probeer het nog eens.",
                           "That password is not right. Try again.")
            wachtwoord.text = ""
            schud.start()
            wachtwoord.forceActiveFocus()
        }
        function onLoginSucceeded() { root.melding = "" }
        function onInformationMessage(tekst) {
            root.said = root.said.concat([tekst])
            root.melding = tekst
        }
    }

    Timer { interval: 1000; repeat: true; running: true; triggeredOnStart: true; onTriggered: root.nu = new Date() }

    // ------------------------------------------------------------------------------------- bouwstenen
    // Een pictogram uit 'paden' (in een vlak van 24x24, geschaald naar de maat van het Item).
    component Icoon: Item {
        id: ico
        property string naam
        property color kleur: "white"
        property real dikte: 2
        implicitWidth: 22
        implicitHeight: 22
        Shape {
            width: 24
            height: 24
            scale: ico.width / 24
            transformOrigin: Item.TopLeft
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: ico.kleur
                strokeWidth: ico.dikte
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: root.paden[ico.naam] || "" }
            }
        }
    }

    // Een ronde foto (of de eerste letter van de naam in een gekleurde cirkel).
    component Foto: Item {
        id: fo
        property string bron: ""
        property string letter: "?"
        property color kleur: root.accent
        property color inkt: root.accentInk
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: fo.kleur
            Text {
                anchors.centerIn: parent
                visible: beeld.status !== Image.Ready
                text: fo.letter
                textFormat: Text.PlainText
                color: fo.inkt
                font.pixelSize: Math.round(fo.width * 0.42)
                font.weight: Font.DemiBold
            }
        }
        Image {
            id: beeld
            anchors.fill: parent
            visible: false
            source: achtergrond.wasRead ? fo.bron : ""
            fillMode: Image.PreserveAspectCrop
            sourceSize.width: fo.width * 2
            asynchronous: true
        }
        Rectangle {
            id: masker
            anchors.fill: parent
            radius: width / 2
            visible: false
            layer.enabled: true
        }
        MultiEffect {
            anchors.fill: parent
            source: beeld
            visible: beeld.status === Image.Ready
            maskEnabled: true
            maskSource: masker
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }
    }

    // Een uitleg die verschijnt als je de muis op een knop houdt (en altijd binnen het scherm blijft).
    component Uitleg: Rectangle {
        id: tip
        property Item bij
        property string tekst
        visible: tekst !== "" && bij !== null && bij.zweeft
        width: tipTekst.implicitWidth + 22
        height: tipTekst.implicitHeight + 12
        radius: 8
        color: root.panel
        border.width: 1
        border.color: root.contrast ? root.outline : Qt.rgba(1, 1, 1, 0.12)
        z: 10
        y: -height - 10
        x: {
            visible   // opnieuw uitrekenen als hij verschijnt
            const p = bij ? bij.mapToItem(stage, 0, 0) : Qt.point(0, 0)
            const gewenst = ((bij ? bij.width : 0) - width) / 2
            return Math.max(12 - p.x, Math.min(gewenst, stage.width - 12 - p.x - width))
        }
        Text {
            id: tipTekst
            anchors.centerIn: parent
            text: tip.tekst
            color: "white"
            font.pixelSize: 13
            textFormat: Text.PlainText
        }
    }

    // Een ronde glazen knop met alleen een pictogram; de naam staat in de uitleg (en voor schermlezers).
    component RondeKnop: Rectangle {
        id: knop
        property string icoon
        property string uitleg
        readonly property bool zweeft: muis.containsMouse
        signal geklikt()
        width: 40
        height: 40
        radius: 20
        property bool chosen: false   // (what it opens is open)
        color: muis.pressed ? root.surface(0.24) : (zweeft || activeFocus || chosen ? root.surface(0.14) : root.contrast ? "#000000" : "transparent")
        border.width: activeFocus ? root.ring : root.contrast ? 1 : 0
        border.color: activeFocus ? root.ringColor : root.outline
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: uitleg
        Accessible.onPressAction: geklikt()
        Keys.onReturnPressed: geklikt()
        Keys.onEnterPressed: geklikt()
        Keys.onSpacePressed: geklikt()
        Behavior on color { ColorAnimation { duration: 120 } }
        Icoon { anchors.centerIn: parent; width: 20; height: 20; naam: knop.icoon; kleur: knop.zweeft || knop.activeFocus ? "white" : root.ink(0.75) }
        MouseArea {
            id: muis
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: knop.geklikt()
        }
        Uitleg { bij: knop; tekst: knop.chosen ? "" : knop.uitleg }
    }

    // ------------------------------------------------------------------------------------- achtergrond
    Image {
        id: achtergrond
        objectName: "wallpaper"
        anchors.fill: parent
        source: config.background ? "file://" + config.background : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        // The pictures are read one by one, and the photo of a user can be any amount of work (B638). So the wallpaper goes first, and it
        // stays when it is read again, for a screen with another size or scale.
        property bool wasRead: !config.background
        onStatusChanged: if (status === Image.Ready || status === Image.Error) wasRead = true
        retainWhileLoading: true
        // In pixels of the screen, or it is blurry at 125 % and up; and never more than the picture has.
        sourceSize: Qt.size(Math.min(3840, Math.ceil(root.width * Screen.devicePixelRatio)),
                            Math.min(2160, Math.ceil(root.height * Screen.devicePixelRatio)))
    }
    // Zacht vervaagd op het hoofdscherm (zoals matglas). Kan de computer dat niet tekenen, dan blijft de gewone foto.
    MultiEffect {
        anchors.fill: achtergrond
        source: achtergrond
        visible: root.hoofd && !root.contrast && achtergrond.status === Image.Ready
        blurEnabled: true
        blur: 0.85
        blurMax: 48
        autoPaddingEnabled: false
    }
    Rectangle { objectName: "shade"; anchors.fill: parent; color: "black"; opacity: !root.hoofd ? 0.2 : root.contrast ? 1 : 0.38 }
    // Onder iets donkerder, zodat de knoppen goed te zien zijn.
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 180
        visible: root.hoofd
        gradient: Gradient {
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.45) }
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

        // ------------------------------------------------------------------------------------- de klok
        Column {
            id: clock
            objectName: "klok"
            visible: root.hoofd && (!board.visible || y + height + 16 <= blok.y)   // (it makes room for the on-screen keyboard)
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.topMargin: Math.round(stage.height * 0.11)
            spacing: -4
            // The long date of the region without its year and the words and commas around that: "Tuesday, December 22",
            // "dinsdag 22 december", "martes, 22 de diciembre" (de 2026). The year is first, last or in between.
            function dateText(day) {
                const year = /^(?:'[^']*'|[^'dMy])*y+(?:'[^']*'|[^'dMy])*|(?:'[^']*'|[^'dMy])*y+(?:'[^']*'|[^'dMy])*$|[\s,]*y+(?:\.?\s*'[^']*')?/
                return day.toLocaleDateString(Qt.locale(), Qt.locale().dateFormat(Locale.LongFormat).replace(year, ""))
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: Qt.formatTime(root.nu, Qt.locale().timeFormat(Locale.ShortFormat))   // 14:05 or 2:05 PM (LC_TIME)
                textFormat: Text.PlainText
                color: "white"
                font.pixelSize: Math.min(128, Math.round(stage.height * 0.15))
                font.weight: Font.ExtraLight
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: parent.dateText(root.nu)
                textFormat: Text.PlainText
                color: root.ink(0.85)
                font.pixelSize: 19
            }
        }

        // ------------------------------------------------------------------------------------- het inlogvak
        // As wide as the screen allows, with everything in the middle: a long name or a row of many people does not push the
        // password field aside. A message under the field does not move it either.
        ColumnLayout {
            id: blok
            objectName: "inlogBlok"
            readonly property real fieldWidth: Math.min(width, 300)
            visible: root.hoofd
            onVisibleChanged: if (visible) root.focusField()   // the box came to this monitor
            anchors.horizontalCenter: parent.horizontalCenter
            // With the on-screen keyboard it stands above that, with room for a message. When not everything fits, the photos go.
            readonly property int perLine: Math.max(1, Math.min(userModel.count, Math.floor((Math.min(stage.width - 48, 620) + 14) / 62)))   // 48 wide, 14 apart
            readonly property int lines: userModel.count > 1 ? Math.ceil(userModel.count / perLine) : 0
            readonly property real needs: 226 + (userModel.count === 0 ? 56 : 0) + (lines ? 20 + lines * 62 : 0)
            readonly property bool tight: board.visible && board.y - 20 < needs
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: Math.round(stage.height * 0.13) + (meldingTekst.visible ? (meldingTekst.height + spacing) / 2 : 0)
            states: State {
                when: board.visible
                AnchorChanges { target: blok; anchors.verticalCenter: undefined; anchors.top: stage.top }
                PropertyChanges { blok.anchors.topMargin: Math.max(20, board.y - (blok.tight ? 152 : blok.needs)) }
            }
            width: parent.width - 48
            spacing: 12

            // Je foto, of de eerste letter van je naam in een rode cirkel. Geen gloed of ringen eromheen.
            Foto {
                objectName: "foto"
                visible: !blok.tight
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 80
                Layout.preferredHeight: 80
                bron: root.fotoUrl(root.gebruikerFoto)
                letter: root.letter(root.gebruikerEchteNaam, root.gebruikerNaam)
            }
            Text {
                objectName: "naam"
                visible: userModel.count > 0
                Layout.alignment: Qt.AlignHCenter
                Layout.maximumWidth: blok.width
                Layout.bottomMargin: 6
                elide: Text.ElideRight
                text: root.gebruikerEchteNaam || root.gebruikerNaam
                color: "white"
                font.pixelSize: 20
                font.weight: Font.DemiBold
                textFormat: Text.PlainText
            }

            // Geen lijst met gebruikers (verborgen of te veel): dan typ je je inlognaam.
            Rectangle {
                visible: userModel.count === 0
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: blok.fieldWidth
                Layout.preferredHeight: 44
                radius: 22
                color: root.contrast ? "#000000" : Qt.rgba(1, 1, 1, naamVeld.activeFocus ? 0.26 : 0.2)
                border.width: root.contrast && naamVeld.activeFocus ? root.ring : 1
                border.color: root.contrast ? (naamVeld.activeFocus ? root.ringColor : root.outline) : Qt.rgba(1, 1, 1, naamVeld.activeFocus ? 0.45 : 0.18)
                TextInput {
                    id: naamVeld
                    objectName: "naamVeld"
                    anchors.fill: parent
                    anchors.leftMargin: 18
                    anchors.rightMargin: 18
                    verticalAlignment: TextInput.AlignVCenter
                    color: "white"
                    selectionColor: root.accent
                    selectedTextColor: root.accentInk
                    font.pixelSize: 15
                    activeFocusOnTab: true
                    onActiveFocusChanged: if (activeFocus) root.inPassword = false
                    Accessible.name: root.tr("Inlognaam", "User name")
                    KeyNavigation.tab: wachtwoord
                    Keys.onReturnPressed: wachtwoord.forceActiveFocus()
                    Text { anchors.verticalCenter: parent.verticalCenter; visible: naamVeld.text === ""; text: root.tr("Inlognaam", "User name"); color: root.ink(0.6); font.pixelSize: 15 }
                }
            }

            // Het wachtwoordveld: een pil met het oog, Caps Lock en de pijl om in te loggen.
            Rectangle {
                id: veldVlak
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: blok.fieldWidth
                Layout.preferredHeight: 44
                radius: 22
                color: root.contrast ? "#000000" : Qt.rgba(1, 1, 1, wachtwoord.activeFocus ? 0.26 : 0.2)
                border.width: root.contrast && wachtwoord.activeFocus ? root.ring : 1
                border.color: root.contrast ? (wachtwoord.activeFocus ? root.ringColor : root.outline) : Qt.rgba(1, 1, 1, wachtwoord.activeFocus ? 0.45 : 0.18)
                transform: Translate { id: schuif }
                TextInput {
                    id: wachtwoord
                    objectName: "wachtwoord"
                    anchors.left: parent.left
                    anchors.right: kijk.left
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 18
                    anchors.rightMargin: 6
                    echoMode: kijk.aan ? TextInput.Normal : TextInput.Password
                    passwordCharacter: "●"
                    color: "white"
                    selectionColor: root.accent
                    selectedTextColor: root.accentInk
                    font.pixelSize: 15
                    clip: true
                    focus: true
                    activeFocusOnTab: true
                    enabled: !root.bezig
                    onActiveFocusChanged: if (activeFocus) root.inPassword = true
                    Accessible.name: root.tr("Wachtwoord", "Password")
                    Accessible.role: Accessible.EditableText
                    Accessible.passwordEdit: true
                    Keys.onReturnPressed: root.inloggen()
                    Keys.onEnterPressed: root.inloggen()
                    Keys.onUpPressed: root.volgendeGebruiker(-1)
                    Keys.onDownPressed: root.volgendeGebruiker(1)
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: wachtwoord.text === ""
                        text: root.bezig ? root.tr("Even wachten…", "Please wait…")
                                         : (root.wachtwoordNodig ? root.tr("Wachtwoord", "Password")
                                                                 : root.tr("Druk op Enter", "Press Enter"))
                        color: root.ink(0.6)
                        font.pixelSize: 15
                    }
                }
                // (Caps Lock is no longer an icon in the field: the grey line under the field says it, step 11.)
                // Het wachtwoord even laten zien (en weer verbergen), zoals op het vergrendelscherm.
                Rectangle {
                    id: kijk
                    objectName: "kijkKnop"
                    property bool aan: false
                    readonly property bool zweeft: kijkMuis.containsMouse
                    anchors.right: gaan.left
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.rightMargin: 2
                    width: 32; height: 32; radius: 16
                    color: kijkMuis.containsMouse ? root.surface(0.16) : "transparent"
                    border.width: activeFocus ? root.ring : 0
                    border.color: root.ringColor
                    activeFocusOnTab: true
                    Keys.onSpacePressed: aan = !aan
                    Keys.onReturnPressed: root.inloggen()
                    Keys.onEnterPressed: root.inloggen()
                    Accessible.role: Accessible.CheckBox
                    Accessible.name: root.tr("Wachtwoord tonen", "Show password")
                    Accessible.checked: aan
                    Accessible.onPressAction: aan = !aan
                    Accessible.onToggleAction: aan = !aan
                    Icoon { anchors.centerIn: parent; width: 18; height: 18; naam: kijk.aan ? "oogDicht" : "oog"; kleur: root.ink(0.7) }
                    MouseArea {
                        id: kijkMuis
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { kijk.aan = !kijk.aan; wachtwoord.forceActiveFocus() }
                    }
                    Uitleg { bij: kijk; tekst: kijk.aan ? root.tr("Wachtwoord verbergen", "Hide password") : root.tr("Wachtwoord tonen", "Show password") }
                }
                Rectangle {
                    id: gaan
                    objectName: "inlogKnop"
                    readonly property bool klaar: wachtwoord.text !== "" || !root.wachtwoordNodig
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.rightMargin: 6
                    width: 32; height: 32; radius: 16
                    color: klaar ? (gaanMuis.containsMouse ? root.accentHover : root.accent) : root.surface(0.24)
                    Behavior on color { ColorAnimation { duration: 150 } }
                    Accessible.role: Accessible.Button
                    Accessible.name: root.tr("Inloggen", "Sign in")
                    Accessible.onPressAction: root.inloggen()
                    Icoon { anchors.centerIn: parent; width: 16; height: 16; naam: "volgende"; dikte: 2.4; kleur: gaan.klaar ? root.accentInk : "white" }
                    MouseArea { id: gaanMuis; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.inloggen() }
                }
                SequentialAnimation {
                    id: schud
                    NumberAnimation { target: schuif; property: "x"; to: -12; duration: 50 }
                    NumberAnimation { target: schuif; property: "x"; to: 12; duration: 70 }
                    NumberAnimation { target: schuif; property: "x"; to: -8; duration: 60 }
                    NumberAnimation { target: schuif; property: "x"; to: 0; duration: 50 }
                }
            }

            Text {
                id: meldingTekst
                objectName: "melding"
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: blok.fieldWidth
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                visible: text !== ""
                text: {
                    const delen = []
                    if (root.melding !== "")
                        delen.push(root.melding)
                    if (root.capsLock)
                        delen.push(root.tr("Hoofdletters staan aan (Caps Lock).", "Caps Lock is on."))
                    return delen.join("\n")
                }
                color: root.ink(0.7)
                font.pixelSize: 13
                textFormat: Text.PlainText
                Accessible.role: Accessible.AlertMessage
                Accessible.name: text
            }

            // Meer mensen op deze computer: hun foto's; klik om te wisselen (of pijltje omhoog en omlaag).
            Grid {
                id: gebruikersRij
                objectName: "gebruikersRij"
                visible: userModel.count > 1 && !blok.tight
                columns: blok.perLine
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 8
                spacing: 14
                Repeater {
                    model: userModel
                    delegate: Item {
                        id: persoon
                        required property int index
                        required property string name
                        required property string realName
                        required property string icon
                        readonly property bool gekozen: index === root.gebruiker
                        readonly property bool zweeft: persoonMuis.containsMouse
                        Component.onCompleted: objectName = "gebruiker-" + index
                        width: 48; height: 48
                        opacity: gekozen || zweeft || root.contrast ? 1.0 : 0.7
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                        Accessible.role: Accessible.Button
                        Accessible.name: realName || name
                        Accessible.selected: gekozen
                        Accessible.onPressAction: root.kiesGebruiker(index)
                        Rectangle {
                            anchors.fill: parent
                            radius: 24
                            color: "transparent"
                            border.width: 2
                            border.color: persoon.gekozen ? root.ringColor : (persoon.zweeft ? Qt.rgba(1, 1, 1, 0.5) : "transparent")
                        }
                        Foto {
                            objectName: "foto-" + persoon.index
                            anchors.centerIn: parent
                            width: 40; height: 40
                            bron: root.fotoUrl(persoon.icon)
                            letter: root.letter(persoon.realName, persoon.name)
                            kleur: persoon.gekozen ? root.accent : root.contrast ? "#4A4A4A" : Qt.rgba(1, 1, 1, 0.22)
                            inkt: persoon.gekozen ? root.accentInk : "white"
                        }
                        MouseArea {
                            id: persoonMuis
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.kiesGebruiker(persoon.index)
                        }
                        Uitleg { bij: persoon; tekst: persoon.realName || persoon.name }
                    }
                }
            }
        }

        // ------------------------------------------------------------------------------------- onderaan
        // Links: de sessie (alleen als er een keus is: 'BugOS' of 'BugOS klassiek (Plasma)'). Een klik toont de lijst.
        RondeKnop {
            id: sessieKnop
            objectName: "sessieKnop"
            visible: root.hoofd && sessionModel.count > 1
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            anchors.margins: 28
            icoon: "bureaublad"
            chosen: sessieLijst.visible
            uitleg: root.tr("Bureaublad: ", "Desktop: ") + root.sessieNaam
            onGeklikt: sessieLijst.visible = !sessieLijst.visible
        }
        Text {
            objectName: "toetsenbord"
            visible: root.hoofd && root.toetsenbord !== ""
            anchors.left: sessieKnop.visible ? sessieKnop.right : parent.left
            anchors.leftMargin: sessieKnop.visible ? 12 : 40
            anchors.verticalCenter: sessieKnop.verticalCenter
            text: root.toetsenbord
            textFormat: Text.PlainText
            color: root.ink(0.75)
            font.pixelSize: 13
            font.weight: Font.DemiBold
            Accessible.name: root.tr("Toetsenbord: ", "Keyboard: ") + root.toetsenbord
        }
        // Klik ernaast: de lijst gaat dicht.
        MouseArea {
            anchors.fill: parent
            visible: sessieLijst.visible
            Accessible.ignored: true
            onClicked: sessieLijst.visible = false
        }
        Rectangle {
            id: sessieLijst
            objectName: "sessieLijst"
            visible: false
            anchors.left: sessieKnop.left
            anchors.bottom: sessieKnop.top
            anchors.bottomMargin: 10
            width: Math.max(220, sessieKolom.implicitWidth + 12)
            height: sessieKolom.implicitHeight + 12
            radius: 14
            color: root.panel
            border.width: 1
            border.color: root.contrast ? root.outline : Qt.rgba(1, 1, 1, 0.12)
            Accessible.role: Accessible.List
            Accessible.name: root.tr("Bureaubladen", "Desktops")
            Keys.onEscapePressed: { visible = false; wachtwoord.forceActiveFocus() }
            Keys.onUpPressed: root.sessie = (root.sessie - 1 + sessionModel.count) % sessionModel.count
            Keys.onDownPressed: root.sessie = (root.sessie + 1) % sessionModel.count
            Keys.onReturnPressed: root.kiesSessie(root.sessie)
            onVisibleChanged: if (visible) forceActiveFocus()
            Column {
                id: sessieKolom
                anchors.centerIn: parent
                spacing: 2
                Repeater {
                    model: sessionModel
                    delegate: Rectangle {
                        id: rij
                        required property int index
                        required property string name
                        readonly property bool gekozen: index === root.sessie
                        Component.onCompleted: objectName = "sessie-" + index
                        width: Math.max(sessieLijst.width - 12, rijTekst.implicitWidth + 96)
                        height: 44
                        radius: 10
                        color: rijMuis.containsMouse || root.contrast && rij.gekozen ? root.surface(0.10) : "transparent"
                        Accessible.role: Accessible.ListItem
                        Accessible.name: name
                        Accessible.selected: gekozen
                        Accessible.onPressAction: root.kiesSessie(index)
                        Icoon {
                            id: rijIcoon
                            anchors.left: parent.left
                            anchors.leftMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            width: 20; height: 20
                            naam: "bureaublad"
                            kleur: rij.gekozen ? root.accent : root.ink(0.8)
                        }
                        // Alleen de naam: de beschrijving in de sessie is Engels, ook op een Nederlands scherm.
                        Text {
                            id: rijTekst
                            anchors.left: rijIcoon.right
                            anchors.leftMargin: 12
                            anchors.verticalCenter: parent.verticalCenter
                            text: rij.name
                            color: "white"
                            font.pixelSize: 15
                            font.weight: rij.gekozen ? Font.DemiBold : Font.Normal
                            textFormat: Text.PlainText
                        }
                        Icoon {
                            visible: rij.gekozen
                            anchors.right: parent.right
                            anchors.rightMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            width: 18; height: 18
                            naam: "vinkje"
                            kleur: root.accent
                            dikte: 2.4
                        }
                        MouseArea { id: rijMuis; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.kiesSessie(rij.index) }
                    }
                }
            }
        }

        // Right: Accessibility, then slaapstand, opnieuw opstarten en uitzetten (alleen wat de computer kan), als pictogrammen.
        Row {
            id: endButtons
            visible: root.hoofd
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 28
            spacing: 4
            Repeater {
                model: [
                    { naam: "toegankelijk", icoon: "toegankelijk", tekst: root.tr("Toegankelijkheid", "Accessibility"), kan: true },
                    { naam: "slaap", icoon: "slaap", tekst: root.tr("Slaapstand", "Sleep"), kan: sddm.canSuspend },
                    { naam: "herstart", icoon: "herstart", tekst: root.tr("Opnieuw opstarten", "Restart"), kan: sddm.canReboot },
                    { naam: "uit", icoon: "uit", tekst: root.tr("Uitzetten", "Shut down"), kan: sddm.canPowerOff }
                ]
                delegate: RondeKnop {
                    required property var modelData
                    // Een naam voor de test (objectName met een binding aan modelData blijft leeg bij een Repeater).
                    Component.onCompleted: objectName = "knop-" + modelData.naam
                    visible: modelData.kan
                    icoon: modelData.icoon
                    uitleg: modelData.tekst
                    chosen: modelData.naam === "toegankelijk" && accessPanel.visible
                    onGeklikt: {
                        if (modelData.naam === "toegankelijk")
                            accessPanel.visible = !accessPanel.visible
                        else if (modelData.naam === "slaap")
                            sddm.suspend()
                        else if (modelData.naam === "herstart")
                            sddm.reboot()
                        else
                            sddm.powerOff()
                    }
                }
            }
        }

        // The on-screen keyboard types in the field you were in last.
        OnScreenKeyboard {
            id: board
            objectName: "screenKeyboard"
            z: -1    // (under the lists that open from the bottom)
            visible: root.hoofd && root.screenKeys
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 80
            width: Math.min(parent.width - 24, 720)
            room: (parent.height - 80) * 0.52
            dutch: root.nederlands
            contrast: root.contrast
            layout: root.toetsenbord
            accent: root.accent
            accentInk: root.accentInk
            readonly property Item field: userModel.count === 0 && !root.inPassword ? naamVeld : wachtwoord
            onTyped: text => {
                if (!field.enabled)
                    return
                field.forceActiveFocus()
                field.remove(field.selectionStart, field.selectionEnd)
                field.insert(field.cursorPosition, text)
            }
            onErase: {
                if (!field.enabled)
                    return
                field.forceActiveFocus()
                if (field.selectionStart !== field.selectionEnd)
                    field.remove(field.selectionStart, field.selectionEnd)
                else
                    field.remove(field.cursorPosition - 1, field.cursorPosition)
            }
            onEnter: field === naamVeld ? wachtwoord.forceActiveFocus() : root.inloggen()
        }

        // Accessibility: three switches. A click next to it closes it.
        MouseArea {
            anchors.fill: parent
            visible: accessPanel.visible
            Accessible.ignored: true
            onClicked: accessPanel.close()
        }
        Rectangle {
            id: accessPanel
            objectName: "accessPanel"
            visible: false
            anchors.right: endButtons.right
            anchors.bottom: endButtons.top
            anchors.bottomMargin: 10
            width: Math.min(parent.width - 56, 300)
            height: accessColumn.implicitHeight + 12
            radius: 14
            color: root.panel
            border.width: 1
            border.color: root.contrast ? root.outline : Qt.rgba(1, 1, 1, 0.12)
            Accessible.role: Accessible.Grouping
            Accessible.name: root.tr("Toegankelijkheid", "Accessibility")
            function close() {
                visible = false
                root.focusField()
            }
            Keys.onEscapePressed: close()
            onVisibleChanged: if (visible && accessRows.count) accessRows.itemAt(0).forceActiveFocus()
            Column {
                id: accessColumn
                x: 6
                y: 6
                width: parent.width - 12
                spacing: 2
                Row {
                    height: 36
                    leftPadding: 14
                    spacing: 8
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: accessPanel.Accessible.name
                        textFormat: Text.PlainText
                        color: "white"
                        font.pixelSize: 15
                        font.weight: Font.DemiBold
                    }
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: beta.implicitWidth + 14
                        height: 20
                        radius: 10
                        color: "transparent"
                        border.width: 1
                        border.color: root.ink(0.5)
                        Text { id: beta; anchors.centerIn: parent; text: root.tr("Bèta", "Beta"); color: root.ink(0.85); font.pixelSize: 12 }
                    }
                }
                Repeater {
                    id: accessRows
                    model: [
                        { name: "largeText", icon: "letters", words: root.tr("Grote tekst", "Large text") },
                        { name: "contrast", icon: "contrast", words: root.tr("Hoog contrast", "High contrast") },
                        { name: "screenKeys", icon: "toetsen", words: root.tr("Schermtoetsenbord", "On-screen keyboard") }
                    ]
                    delegate: Rectangle {
                        id: option
                        required property int index
                        required property var modelData
                        readonly property bool on: root[modelData.name]
                        Component.onCompleted: objectName = "access-" + modelData.name
                        // The keyboard comes up behind this panel, so the panel goes, and you can type at once.
                        function toggle() {
                            root.setAccess(modelData.name, !on)
                            if (modelData.name === "screenKeys" && on)
                                accessPanel.close()
                        }
                        function go(step) { accessRows.itemAt((index + step + accessRows.count) % accessRows.count).forceActiveFocus() }
                        width: accessColumn.width
                        height: 44
                        radius: 10
                        color: optionMouse.containsMouse ? root.surface(0.10) : "transparent"
                        border.width: activeFocus ? root.ring : 0
                        border.color: root.ringColor
                        activeFocusOnTab: true
                        Accessible.role: Accessible.CheckBox
                        Accessible.name: modelData.words
                        Accessible.checkable: true
                        Accessible.checked: on
                        Accessible.onPressAction: toggle()
                        Accessible.onToggleAction: toggle()
                        Keys.onSpacePressed: toggle()
                        Keys.onReturnPressed: toggle()
                        Keys.onEnterPressed: toggle()
                        Keys.onUpPressed: go(-1)
                        Keys.onDownPressed: go(1)
                        Icoon {
                            id: optionIcon
                            anchors.left: parent.left
                            anchors.leftMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            width: 20; height: 20
                            naam: option.modelData.icon
                            kleur: root.ink(0.8)
                        }
                        Text {
                            anchors.left: optionIcon.right
                            anchors.leftMargin: 12
                            anchors.right: optionSwitch.left
                            anchors.rightMargin: 8
                            anchors.verticalCenter: parent.verticalCenter
                            text: option.modelData.words
                            textFormat: Text.PlainText
                            color: "white"
                            font.pixelSize: 15
                            elide: Text.ElideRight
                        }
                        Rectangle {
                            id: optionSwitch
                            anchors.right: parent.right
                            anchors.rightMargin: 12
                            anchors.verticalCenter: parent.verticalCenter
                            width: 40; height: 22; radius: 11
                            color: option.on ? root.accent : "transparent"
                            border.width: option.on ? 0 : 2
                            border.color: root.ink(0.6)
                            Rectangle {
                                anchors.verticalCenter: parent.verticalCenter
                                x: option.on ? parent.width - width - 4 : 4
                                width: 14; height: 14; radius: 7
                                color: option.on ? root.accentInk : root.ink(0.8)
                            }
                        }
                        MouseArea { id: optionMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: option.toggle() }
                    }
                }
            }
        }
    }

    // Start typing at once: your name when there is no list of accounts, otherwise your password.
    function focusField() {
        if (userModel.count === 0)
            naamVeld.forceActiveFocus()
        else
            wachtwoord.forceActiveFocus()
    }
    Component.onCompleted: focusField()
}
