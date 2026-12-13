// BugOS - de vensterwisselaar (Alt+Tab, Win+Tab en Alt+` voor de vensters van één app).
//
// Jip-en-Janneke: houd Alt ingedrukt en druk op Tab. Midden op het scherm verschijnt een paneel met een kaart voor elk
// open venster: het pictogram en de titel, met een voorbeeld eronder. Elke Tab schuift de rode ring een kaart verder;
// laat je Alt los, dan komt dat venster naar voren. Je kunt ook op een kaart klikken, met de pijltjes lopen, of een
// venster sluiten met het kruisje. Zo werkt het in Windows 11 ook.
//
// Hoe het werkt: KWin (de vensterbeheerder van KDE, de motor onder BugOS) doet het wisselen zelf: de volgorde van de
// vensters, de toetsen Tab/Shift+Tab/Esc/Enter en het naar voren halen. Dit bestand tekent alleen wat je ziet. KWin
// vindt het via /etc/xdg/kwinrc ([TabBox] LayoutName=bugos) en het pakket /usr/share/kwin/tabbox/bugos
// (metadata.json + contents/ui/main.qml). Wat KWin aan dit bestand geeft (KWin 6.8, nagekeken in Fedora 44):
//   tabBox.model           de vensters, met per regel: caption (titel), icon (QIcon), windowId (QUuid),
//                          minimized en closeable, plus de functies activate(rij) en close(rij)
//   tabBox.currentIndex    het gekozen venster (KWin zet het bij elke Tab; wij zetten het bij pijltjes en klikken)
//   tabBox.visible         of de wisselaar nu open is
//   tabBox.screenGeometry  het scherm waarop hij verschijnt (in de punten van KWin, dus al met de schaal erin)
//   tabBox.noModifierGrab  open zonder ingedrukte Alt (schermrand, aanraakscherm): dan kies je door te klikken
//
// Let op: laadt dit bestand niet (een tikfout, een onbekend onderdeel), dan toont KWin bij elke Alt+Tab de KDE-melding
// 'Window Switcher Broken' en geen wisselaar. Daarom alleen QtQuick, Kirigami (pictogrammen; KWin heeft het zelf
// nodig) en de onderdelen van KWin, en geen andere BugOS-bestanden. tools/test_kwin_bugos.py laadt het bij elke
// controle met nep-onderdelen en tekent het als plaatje; tools/test_image.sh kijkt in het gebouwde beeld.
import QtQuick
import QtQuick.Window
import org.kde.kirigami as Kirigami
import org.kde.kwin as KWin

KWin.TabBoxSwitcher {
    id: tabBox

    // Nederlands of Engels, net als de rest van BugOS (de taal van de sessie; KWin start met die van jou).
    readonly property bool nederlands: Qt.locale().name.indexOf("nl") === 0
    function tr(nl, en) { return nederlands ? nl : en }

    // Het venster maken we pas als de wisselaar opengaat en ruimen we op als hij dichtgaat (Instantiator). Zo begint
    // elke Alt+Tab met de goede maten en kleuren (een ander scherm, intussen donker gezet), en kost hij niets als hij
    // dicht is.
    Instantiator {
        active: tabBox.visible

        delegate: Window {
            id: venster
            objectName: "bugosWisselaar"   // de namen hieronder gebruikt tools/test_kwin_bugos.py

            // ---------------------------------------------------------------- licht of donker, grote letters
            // Licht of donker: de achtergrondkleur van Kirigami (die leest het kleurenschema BugOSLight/BugOSDark van
            // bugos-theme rechtstreeks). NIET SystemPalette zoals in de schil: binnen KWin blijft dat palet licht,
            // ook als je donker kiest (nagekeken in een geneste KWin 6.8: palet #f6f5f5, Kirigami #111216). Kirigami
            // geeft hier de kleuren van een gewoon venster ('Window', de standaard als niemand iets anders zet).
            // True black (BugOSBlack): that same colour is pure black.
            readonly property Ontwerp o: Ontwerp {
                donker: toetsen.Kirigami.Theme.backgroundColor.hslLightness < 0.5
                zwart: toetsen.Kirigami.Theme.backgroundColor.hslLightness < 0.02
            }
            // 'Grote letters' in BugOS zet het lettertype van KDE op 12 punten in plaats van 10: alles groeit mee,
            // tot hooguit anderhalf keer (dezelfde regel als de schil en het startmenu).
            readonly property real schaal: Qt.application.font.pointSize > 0
                ? Math.min(1.5, Math.max(1, Qt.application.font.pointSize / 10)) : 1

            // ---------------------------------------------------------------- maten
            // 'var' en geen 'rect': KWin 6 gebruikt steeds vaker eigen soorten rechthoeken; met var werkt .x/.width
            // bij allemaal, en een andere soort geeft geen laadfout ('Window Switcher Broken').
            readonly property var scherm: tabBox.screenGeometry
            readonly property int marge: Math.round(28 * schaal)      // ruimte rond het paneel voor de schaduw
            readonly property int rand: Math.round(16 * schaal)       // binnenrand van het paneel (de ring past erin)
            readonly property int tussen: Math.round(14 * schaal)     // ruimte tussen de kaarten
            readonly property int kop: Math.round(40 * schaal)        // Kaart.qml: de regel met pictogram en titel
            readonly property int binnen: Math.round(8 * schaal)      // Kaart.qml: ruimte rond het voorbeeld
            // Het voorbeeld heeft de vorm van het scherm (meestal 16:9). Begrensd: een heel smal of heel breed scherm
            // (een staand scherm, twee schermen als één) maakt anders onleesbaar dunne of hoge kaarten.
            readonly property real verhouding: Math.max(0.75, Math.min(2.4, scherm.width / Math.max(1, scherm.height)))
            // Het paneel mag hooguit 90% van de breedte en 80% van de hoogte van het scherm innemen.
            readonly property int maxBreedte: Math.floor(scherm.width * 0.9) - 2 * marge
            readonly property int maxHoogte: Math.floor(scherm.height * 0.8) - 2 * marge

            readonly property int aantal: lijst.count
            // De indeling: hoe breed een kaart wordt en hoeveel kolommen en rijen er zijn (zie kiesIndeling).
            readonly property var indeling: kiesIndeling(aantal, maxBreedte, maxHoogte)

            // Hoe hoog een kaart is bij een bepaalde breedte (dezelfde opbouw als Kaart.qml).
            function kaartHoogte(breedte) {
                return kop + Math.round((breedte - 2 * binnen) / verhouding) + binnen
            }

            // De grootste kaarten waarbij alles past. Begin bij de gewone maat (260 punten breed, ongeveer zoals
            // Windows 11) en maak de kaarten stap voor stap kleiner tot alle rijen op het scherm passen; kleiner dan
            // 150 punten wordt een kaart niet (dan is het voorbeeld te klein om iets te zien). Past het dan nog niet
            // (heel veel vensters), dan kun je in het paneel schuiven; de gekozen kaart blijft altijd in beeld.
            // Daarna de kolommen gelijk verdelen: 12 vensters worden 2 rijen van 6, niet 7 en 5.
            function kiesIndeling(n, ruimteBreed, ruimteHoog) {
                const gewoon = Math.round(260 * schaal)
                const kleinst = Math.round(150 * schaal)
                const stap = Math.max(1, Math.round(8 * schaal))
                const binnenBreed = ruimteBreed - 2 * rand
                const binnenHoog = ruimteHoog - 2 * rand
                let breed = gewoon
                let kolommen = 1
                let rijen = 1
                while (true) {
                    // Zoveel kaarten naast elkaar als er passen (minstens één), niet meer dan er vensters zijn.
                    kolommen = Math.max(1, Math.min(Math.max(n, 1), Math.floor((binnenBreed + tussen) / (breed + tussen))))
                    rijen = Math.max(1, Math.ceil(n / kolommen))
                    const hoog = rijen * kaartHoogte(breed) + (rijen - 1) * tussen
                    if (hoog <= binnenHoog || breed - stap < kleinst)
                        break
                    breed -= stap
                }
                // Gelijk verdelen over de rijen die er toch al zijn.
                kolommen = Math.max(1, Math.ceil(Math.max(n, 1) / rijen))
                // Hoeveel rijen er tegelijk in beeld passen (de rest: schuiven).
                const zichtbaar = Math.max(1, Math.min(rijen,
                    Math.floor((binnenHoog + tussen) / (kaartHoogte(breed) + tussen))))
                return { breed: breed, hoog: kaartHoogte(breed), kolommen: kolommen, rijen: rijen, zichtbaar: zichtbaar }
            }

            // ---------------------------------------------------------------- het venster zelf
            // Doorzichtig en zonder rand: KWin tekent het boven alles (ook boven een programma op volledig scherm), en
            // het paneel met de afgeronde hoeken en de schaduw tekenen we zelf.
            flags: Qt.ToolTip | Qt.BypassWindowManagerHint | Qt.FramelessWindowHint
            color: "transparent"
            visible: true
            width: paneel.width + 2 * marge
            height: paneel.height + 2 * marge
            // Midden op het scherm waar je bezig bent.
            x: scherm.x + Math.round((scherm.width - width) / 2)
            y: scherm.y + Math.round((scherm.height - height) / 2)

            // Gaat de grafische kaart even onderuit (een 'graphics reset'), dan zou QtQuick anders KWin kunnen laten
            // stoppen (qFatal). Hier niets doen is genoeg: KWin herstelt het scherm zelf. KDE doet in zijn eigen
            // wisselaars precies hetzelfde.
            onSceneGraphError: (fout, bericht) => {}

            // Het gekozen venster: de ring tekenen de kaarten zelf (Kaart.gekozen); hier alleen zorgen dat de gekozen
            // kaart in beeld is als er geschoven moet worden. KWin verandert tabBox.currentIndex bij elke Tab.
            function naarGekozen() {
                if (tabBox.currentIndex >= 0 && tabBox.currentIndex < lijst.count)
                    lijst.positionViewAtIndex(tabBox.currentIndex, GridView.Contain)
            }
            Connections {
                target: tabBox
                function onCurrentIndexChanged() { venster.naarGekozen() }
            }
            Component.onCompleted: {
                naarGekozen()
                // De toetsen (pijltjes) moeten bij de FocusScope hieronder uitkomen. KWin stuurt ze rechtstreeks naar
                // dit venster, maar maakt het niet 'actief' zoals een gewoon venster; forceActiveFocus zet de focus
                // dan toch op de goede plek.
                toetsen.forceActiveFocus()
            }

            // Een ander venster kiezen (pijltjes, klik): via tabBox.currentIndex, dan weet KWin het ook.
            function kies(rij) {
                if (aantal > 0)
                    tabBox.currentIndex = (rij % aantal + aantal) % aantal
            }

            // ---------------------------------------------------------------- toetsen
            // KWin handelt Tab, Shift+Tab, Enter en Esc zelf af en geeft de andere toetsen aan dit venster. De
            // pijltjes lopen door de kaarten, zoals in Windows: links/rechts één kaart (aan het eind weer rond),
            // omhoog/omlaag een rij. Delete sluit het gekozen venster, ook zoals in Windows 11; de wisselaar blijft
            // open (KWin haalt het venster zelf uit de lijst, en sluit alleen wat gesloten mag worden).
            FocusScope {
                id: toetsen
                anchors.fill: parent
                focus: true

                Keys.onPressed: (toets) => {
                    const nu = Math.max(0, tabBox.currentIndex)
                    const k = venster.indeling.kolommen
                    if (toets.key === Qt.Key_Delete) {
                        if (venster.aantal > 0 && tabBox.currentIndex >= 0 && typeof tabBox.model.close === "function")
                            tabBox.model.close(tabBox.currentIndex)
                    } else if (toets.key === Qt.Key_Left)
                        venster.kies(nu - 1)
                    else if (toets.key === Qt.Key_Right)
                        venster.kies(nu + 1)
                    else if (toets.key === Qt.Key_Up && nu - k >= 0)
                        venster.kies(nu - k)
                    else if (toets.key === Qt.Key_Down && nu + k < venster.aantal)
                        venster.kies(nu + k)
                    else if (toets.key === Qt.Key_Down && Math.floor(nu / k) < venster.indeling.rijen - 1)
                        venster.kies(venster.aantal - 1)   // laatste rij is korter: naar de laatste kaart
                    else
                        return
                    toets.accepted = true
                }

                // ------------------------------------------------------------ het paneel
                Item {
                    id: paneel
                    objectName: "paneel"
                    x: venster.marge
                    y: venster.marge
                    width: venster.aantal > 0
                        ? venster.indeling.kolommen * venster.indeling.breed
                          + (venster.indeling.kolommen - 1) * venster.tussen + 2 * venster.rand
                        : Math.round(300 * venster.schaal)
                    height: venster.aantal > 0
                        ? venster.indeling.zichtbaar * venster.indeling.hoog
                          + (venster.indeling.zichtbaar - 1) * venster.tussen + 2 * venster.rand
                        : Math.round(80 * venster.schaal)

                    // De schaduw: een paar zachte, steeds grotere afgeronde vlakken onder het paneel (alleen QtQuick,
                    // geen grafische effecten: die kosten bij elke Alt+Tab rekenwerk, ook op een oude laptop).
                    Repeater {
                        model: 6
                        Rectangle {
                            required property int index
                            readonly property int uit: Math.round((index + 1) * 3.5 * venster.schaal)
                            x: -uit
                            y: -uit + Math.round(6 * venster.schaal)
                            width: paneel.width + 2 * uit
                            height: paneel.height + 2 * uit
                            radius: venster.o.rGroot + uit
                            color: venster.o.schaduw
                            opacity: 0.16 - index * 0.022
                        }
                    }

                    Rectangle {
                        id: achtergrond
                        objectName: "achtergrond"
                        anchors.fill: parent
                        radius: venster.o.rGroot
                        color: venster.o.achter
                        border.width: 1
                        border.color: venster.o.rand
                    }

                    // De kaarten. Een GridView: die kan schuiven als het er te veel zijn, en maakt alleen kaarten
                    // voor wat in beeld is.
                    GridView {
                        id: lijst
                        objectName: "lijst"
                        anchors.fill: parent
                        anchors.margins: venster.rand - Math.round(venster.tussen / 2)
                        clip: true
                        interactive: venster.indeling.rijen > venster.indeling.zichtbaar
                        boundsBehavior: Flickable.StopAtBounds
                        // Elke cel is een kaart plus de halve ruimte ernaast: zo staan de kaarten mooi in het midden
                        // van het paneel en is er plek voor de ring van de gekozen kaart.
                        cellWidth: venster.indeling.breed + venster.tussen
                        cellHeight: venster.indeling.hoog + venster.tussen
                        model: tabBox.model
                        currentIndex: tabBox.currentIndex
                        highlightFollowsCurrentItem: false
                        keyNavigationEnabled: false   // de pijltjes doet de FocusScope hierboven, via KWin

                        delegate: Item {
                            id: cel
                            required property int index
                            required property var model
                            width: lijst.cellWidth
                            height: lijst.cellHeight

                            Kaart {
                                objectName: "kaart" + cel.index
                                anchors.centerIn: parent
                                width: venster.indeling.breed
                                height: venster.indeling.hoog
                                o: venster.o
                                schaal: venster.schaal
                                verhouding: venster.verhouding
                                titel: cel.model.caption || ""
                                icoon: cel.model.icon
                                vensterId: cel.model.windowId
                                gekozen: cel.index === tabBox.currentIndex
                                // close() bestaat pas sinds KWin 6.1; in een oudere versie (of de voorvertoning van KDE)
                                // dan geen kruisje in plaats van een fout.
                                kanSluiten: cel.model.closeable === true && typeof tabBox.model.close === "function"
                                onKies: {
                                    tabBox.currentIndex = cel.index
                                    tabBox.model.activate(cel.index)
                                }
                                onSluit: tabBox.model.close(cel.index)
                            }
                        }
                    }

                    // Geen open vensters (alleen het bureaublad): dat zeggen we gewoon.
                    Text {
                        objectName: "leeg"
                        anchors.centerIn: parent
                        width: parent.width - 2 * venster.rand
                        horizontalAlignment: Text.AlignHCenter
                        visible: venster.aantal === 0
                        text: tabBox.tr("Geen open vensters", "No open windows")
                        color: venster.o.tekst2
                        font.pixelSize: Math.round(15 * venster.schaal)
                        wrapMode: Text.Wrap
                    }
                }
            }
        }
    }
}
