// BugOS inlogscherm (een thema voor SDDM, fase 3 van docs/STANDALONE.md).
//
// Dezelfde stijl als het BugOS-vergrendelscherm, met pictogrammen in plaats van tekstknoppen. SDDM controleert het
// wachtwoord zelf (PAM); dit scherm toont alleen en geeft door. SDDM geeft mee (nagekeken in de broncode van SDDM,
// src/greeter/GreeterApp.cpp en GreeterProxy.h):
//   sddm          login(gebruiker, wachtwoord, sessie), powerOff(), reboot(), suspend(); canPowerOff, canReboot,
//                 canSuspend, hostName; signalen loginFailed(), loginSucceeded(), informationMessage(tekst)
//   userModel     rollen name, realName, icon, needsPassword; lastIndex, lastUser, count
//   sessionModel  rollen name, file, comment; lastIndex, count
//   keyboard      capsLock
//   config        theme.conf ([General] background)
//   primaryScreen dit scherm is het hoofdscherm (alleen daar het inlogvak; op de andere alleen de achtergrond)
// De pictogrammen zijn de lijnen van het BugOS-pictogrammenthema (/usr/share/icons/BugOS, 24x24, lijn 2), hier als
// vormen getekend (QtQuick.Shapes): scherp op elk scherm, in elke kleur, zonder extra onderdeel om SVG te lezen.
// Lukt het laden van dit bestand niet, dan valt SDDM zelf terug op zijn ingebouwde scherm (GreeterApp.cpp): inloggen
// kan dan nog steeds. Alleen modules van Qt Quick zelf, zodat het ook buiten SDDM te testen is (tools/test_sddm_thema.py).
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

    readonly property color accent: "#DE2F3E"
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }
    readonly property bool hoofd: typeof primaryScreen === "undefined" ? true : primaryScreen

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
        "vinkje": "M5 12.5L9.5 17L19 7.5"
    })

    // Wie er inlogt: de laatste gebruiker (of de eerste), en met welke sessie.
    property int gebruiker: userModel.lastIndex >= 0 && userModel.lastIndex < userModel.count ? userModel.lastIndex : 0
    property int sessie: sessionModel.lastIndex >= 0 && sessionModel.lastIndex < sessionModel.count ? sessionModel.lastIndex : 0
    property string melding: ""
    property bool bezig: false
    property date nu: new Date()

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
            Component.onCompleted: if (index === root.sessie) root.sessieNaam = name
            Connections { target: root; function onSessieChanged() { if (index === root.sessie) root.sessieNaam = name } }
        }
    }

    function fotoUrl(pad) {
        if (!pad)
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

    Connections {
        target: sddm
        function onLoginFailed() {
            root.bezig = false
            root.melding = root.tr("Het wachtwoord klopt niet. Probeer het nog eens.",
                                   "That password is not right. Please try again.")
            wachtwoord.text = ""
            schud.start()
            wachtwoord.forceActiveFocus()
        }
        function onLoginSucceeded() { root.melding = "" }
        function onInformationMessage(tekst) { root.melding = tekst }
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
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: fo.kleur
            Text {
                anchors.centerIn: parent
                visible: beeld.status !== Image.Ready
                text: fo.letter
                color: "white"
                font.pixelSize: Math.round(fo.width * 0.42)
                font.weight: Font.DemiBold
            }
        }
        Image {
            id: beeld
            anchors.fill: parent
            visible: false
            source: fo.bron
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
        color: "#1E2027"
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, 0.12)
        z: 10
        y: -height - 10
        x: {
            visible   // opnieuw uitrekenen als hij verschijnt
            const p = bij ? bij.mapToItem(root, 0, 0) : Qt.point(0, 0)
            const gewenst = ((bij ? bij.width : 0) - width) / 2
            return Math.max(12 - p.x, Math.min(gewenst, root.width - 12 - p.x - width))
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
        width: 48
        height: 48
        radius: 24
        color: muis.pressed ? Qt.rgba(1, 1, 1, 0.32) : (zweeft || activeFocus ? Qt.rgba(1, 1, 1, 0.22) : Qt.rgba(1, 1, 1, 0.10))
        border.width: activeFocus ? 2 : 1
        border.color: activeFocus ? "white" : Qt.rgba(1, 1, 1, 0.16)
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: uitleg
        Accessible.onPressAction: geklikt()
        Keys.onReturnPressed: geklikt()
        Keys.onEnterPressed: geklikt()
        Keys.onSpacePressed: geklikt()
        Behavior on color { ColorAnimation { duration: 120 } }
        Icoon { anchors.centerIn: parent; width: 22; height: 22; naam: knop.icoon }
        MouseArea {
            id: muis
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: knop.geklikt()
        }
        Uitleg { bij: knop; tekst: knop.uitleg }
    }

    // ------------------------------------------------------------------------------------- achtergrond
    Image {
        id: achtergrond
        anchors.fill: parent
        source: config.background ? "file://" + config.background : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        sourceSize.width: root.width
    }
    // Zacht vervaagd op het hoofdscherm (zoals matglas). Kan de computer dat niet tekenen, dan blijft de gewone foto.
    MultiEffect {
        anchors.fill: achtergrond
        source: achtergrond
        visible: root.hoofd && achtergrond.status === Image.Ready
        blurEnabled: true
        blur: 0.85
        blurMax: 48
        autoPaddingEnabled: false
    }
    Rectangle { anchors.fill: parent; color: "black"; opacity: root.hoofd ? 0.38 : 0.2 }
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

    // ------------------------------------------------------------------------------------- de klok
    Column {
        visible: root.hoofd
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: 48
        Text {
            text: Qt.formatTime(root.nu, "HH:mm")
            color: "white"
            font.pixelSize: 72
            font.weight: Font.Light
        }
        Text {
            text: root.nu.toLocaleDateString(Qt.locale(), "dddd d MMMM")
            color: Qt.rgba(1, 1, 1, 0.85)
            font.pixelSize: 20
        }
    }

    // ------------------------------------------------------------------------------------- het inlogvak
    ColumnLayout {
        id: blok
        objectName: "inlogBlok"
        visible: root.hoofd
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -20
        width: Math.min(parent.width - 48, 380)
        spacing: 16

        // Je foto, met een zachte gloed in de kleur van BugOS.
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
            Foto {
                anchors.centerIn: parent
                width: 124; height: 124
                bron: root.fotoUrl(root.gebruikerFoto)
                letter: root.letter(root.gebruikerEchteNaam, root.gebruikerNaam)
            }
        }
        Text {
            objectName: "naam"
            visible: userModel.count > 0
            Layout.alignment: Qt.AlignHCenter
            text: root.gebruikerEchteNaam || root.gebruikerNaam
            color: "white"
            font.pixelSize: 28
            font.weight: Font.DemiBold
            textFormat: Text.PlainText
        }

        // Geen lijst met gebruikers (verborgen of te veel): dan typ je je inlognaam.
        Rectangle {
            visible: userModel.count === 0
            Layout.fillWidth: true
            Layout.preferredHeight: 52
            radius: 26
            color: Qt.rgba(1, 1, 1, 0.92)
            border.width: naamVeld.activeFocus ? 2 : 0
            border.color: root.accent
            TextInput {
                id: naamVeld
                objectName: "naamVeld"
                anchors.fill: parent
                anchors.leftMargin: 22
                anchors.rightMargin: 22
                verticalAlignment: TextInput.AlignVCenter
                color: "#16171C"
                font.pixelSize: 17
                activeFocusOnTab: true
                Accessible.name: root.tr("Inlognaam", "User name")
                KeyNavigation.tab: wachtwoord
                Keys.onReturnPressed: wachtwoord.forceActiveFocus()
                Text { anchors.verticalCenter: parent.verticalCenter; visible: naamVeld.text === ""; text: root.tr("Inlognaam", "User name"); color: "#6B7080"; font.pixelSize: 17 }
            }
        }

        // Het wachtwoordveld: een pil met het oog, Caps Lock en de pijl om in te loggen.
        Rectangle {
            id: veldVlak
            Layout.fillWidth: true
            Layout.preferredHeight: 52
            radius: 26
            color: Qt.rgba(1, 1, 1, 0.92)
            border.width: wachtwoord.activeFocus ? 2 : 0
            border.color: root.accent
            transform: Translate { id: schuif }
            TextInput {
                id: wachtwoord
                objectName: "wachtwoord"
                anchors.left: parent.left
                anchors.right: hoofdletters.visible ? hoofdletters.left : kijk.left
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: 22
                anchors.rightMargin: 6
                echoMode: kijk.aan ? TextInput.Normal : TextInput.Password
                passwordCharacter: "●"
                color: "#16171C"
                font.pixelSize: 17
                clip: true
                focus: true
                activeFocusOnTab: true
                enabled: !root.bezig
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
                    color: "#6B7080"
                    font.pixelSize: 17
                }
            }
            // Caps Lock staat aan: een pijltje omhoog in de kleur van BugOS.
            Icoon {
                id: hoofdletters
                objectName: "hoofdlettersIcoon"
                visible: typeof keyboard !== "undefined" && keyboard && keyboard.capsLock
                anchors.right: kijk.left
                anchors.rightMargin: 2
                anchors.verticalCenter: parent.verticalCenter
                width: 20; height: 20
                naam: "hoofdletters"
                kleur: root.accent
            }
            // Het wachtwoord even laten zien (en weer verbergen), zoals op het vergrendelscherm.
            Rectangle {
                id: kijk
                objectName: "kijkKnop"
                property bool aan: false
                readonly property bool zweeft: kijkMuis.containsMouse
                anchors.right: gaan.left
                anchors.verticalCenter: parent.verticalCenter
                anchors.rightMargin: 4
                width: 38; height: 38; radius: 19
                color: kijkMuis.containsMouse ? "#EAE6E6" : "transparent"
                Accessible.role: Accessible.CheckBox
                Accessible.name: root.tr("Wachtwoord tonen", "Show password")
                Accessible.checked: aan
                Icoon { anchors.centerIn: parent; width: 20; height: 20; naam: kijk.aan ? "oogDicht" : "oog"; kleur: "#5D6270" }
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
                anchors.rightMargin: 7
                width: 38; height: 38; radius: 19
                color: klaar ? (gaanMuis.containsMouse ? "#C8213A" : root.accent) : "#D5D0D0"
                Behavior on color { ColorAnimation { duration: 150 } }
                Accessible.role: Accessible.Button
                Accessible.name: root.tr("Inloggen", "Sign in")
                Icoon { anchors.centerIn: parent; width: 20; height: 20; naam: "volgende"; dikte: 2.4 }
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
            objectName: "melding"
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            visible: text !== ""
            text: {
                const delen = []
                if (root.melding !== "")
                    delen.push(root.melding)
                if (typeof keyboard !== "undefined" && keyboard && keyboard.capsLock)
                    delen.push(root.tr("Hoofdletters staan aan (Caps Lock).", "Caps Lock is on."))
                return delen.join("\n")
            }
            color: "white"
            font.pixelSize: 15
            textFormat: Text.PlainText
            Accessible.role: Accessible.AlertMessage
        }

        // Meer mensen op deze computer: hun foto's; klik om te wisselen (of pijltje omhoog en omlaag).
        Row {
            id: gebruikersRij
            objectName: "gebruikersRij"
            visible: userModel.count > 1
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
                    opacity: gekozen || zweeft ? 1.0 : 0.7
                    Behavior on opacity { NumberAnimation { duration: 120 } }
                    Accessible.role: Accessible.Button
                    Accessible.name: realName || name
                    Accessible.selected: gekozen
                    Rectangle {
                        anchors.fill: parent
                        radius: 24
                        color: "transparent"
                        border.width: 2
                        border.color: persoon.gekozen ? "white" : (persoon.zweeft ? Qt.rgba(1, 1, 1, 0.5) : "transparent")
                    }
                    Foto {
                        anchors.centerIn: parent
                        width: 40; height: 40
                        bron: root.fotoUrl(persoon.icon)
                        letter: root.letter(persoon.realName, persoon.name)
                        kleur: persoon.gekozen ? root.accent : Qt.rgba(1, 1, 1, 0.22)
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
        anchors.margins: 32
        icoon: "bureaublad"
        uitleg: sessieLijst.visible ? "" : root.tr("Bureaublad: ", "Desktop: ") + root.sessieNaam
        onGeklikt: sessieLijst.visible = !sessieLijst.visible
    }
    // Klik ernaast: de lijst gaat dicht.
    MouseArea {
        anchors.fill: parent
        visible: sessieLijst.visible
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
        color: "#1E2027"
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, 0.12)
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
                    color: rijMuis.containsMouse ? Qt.rgba(1, 1, 1, 0.10) : "transparent"
                    Accessible.role: Accessible.ListItem
                    Accessible.name: name
                    Accessible.selected: gekozen
                    Icoon {
                        id: rijIcoon
                        anchors.left: parent.left
                        anchors.leftMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        width: 20; height: 20
                        naam: "bureaublad"
                        kleur: rij.gekozen ? root.accent : Qt.rgba(1, 1, 1, 0.8)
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

    // Rechts: slaapstand, opnieuw opstarten en uitzetten (alleen wat de computer kan), als pictogrammen.
    Row {
        visible: root.hoofd
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 32
        spacing: 12
        Repeater {
            model: [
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
                onGeklikt: {
                    if (modelData.naam === "slaap")
                        sddm.suspend()
                    else if (modelData.naam === "herstart")
                        sddm.reboot()
                    else
                        sddm.powerOff()
                }
            }
        }
    }

    Component.onCompleted: {
        if (userModel.count === 0)
            naamVeld.forceActiveFocus()
        else
            wachtwoord.forceActiveFocus()
    }
}
