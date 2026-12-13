// BugOS-vensterwisselaar: de kleuren en maten van de BugOS-ontwerptaal.
//
// Waarom een eigen kopie en geen import van Design.qml (het startmenu): KWin laadt dit pakket zelf, midden in het
// tekenen van het scherm. Lukt het laden niet (bijvoorbeeld omdat een ander pakket verhuist of ontbreekt), dan toont
// KWin bij elke Alt+Tab de KDE-melding 'Window Switcher Broken' en zie je helemaal geen wisselaar. Daarom staat alles
// wat de wisselaar nodig heeft in dit pakket zelf.
//
// De waarden komen uit KLEUREN en MATEN in system_files/usr/lib/bugos/python/bugos_ui.py (dezelfde bron als
// tools/design/make_qml.py). tools/test_kwin_bugos.py vergelijkt ze bij elke controle met die bron: verandert daar een
// kleur, dan faalt de test tot je hem hier ook aanpast.
import QtQuick

QtObject {
    // Donker of licht: main.qml zet dit uit Kirigami.Theme (dat volgt het kleurenschema BugOSLight/BugOSDark).
    property bool donker: false
    // Dark with true black (OLED, Settings > Appearance; the colour scheme BugOSBlack): the panel is pure black, the
    // cards and their borders are lifted just enough to stay visible (ZWART in bugos_ui.py).
    property bool zwart: false

    // Kleuren (licht / donker), dezelfde namen als in Design.qml van het startmenu.
    readonly property color achter: donker ? (zwart ? "#000000" : "#0B0B0D") : "#F6F5F5"  // het paneel om de kaarten heen
    readonly property color vlak: donker ? (zwart ? "#0E0E10" : "#16171A") : "#FFFFFF"  // een kaart
    readonly property color vlakHover: donker ? (zwart ? "#16171A" : "#1D1E22") : "#FBF9F9"  // een kaart onder de muis
    readonly property color rand: donker ? (zwart ? "#202125" : "#26272C") : "#E6E2E2"  // dunne rand om paneel en kaart
    readonly property color randSterk: donker ? (zwart ? "#33343B" : "#3A3B42") : "#D5D0D0"  // rand onder de muis
    readonly property color tekst: donker ? "#EDEEF1" : "#16171C"        // de titel van een venster
    readonly property color tekst2: donker ? "#A3A8B4" : "#5D6270"       // uitleg (geen open vensters)
    readonly property color accent: donker ? "#EA3B4B" : "#DE2F3E"       // de ring om het gekozen venster
    readonly property color accentTekst: donker ? "#FFFFFF" : "#FFFFFF"  // het kruisje op de rode sluitknop
    readonly property color knop: donker ? (zwart ? "#1A1B1F" : "#222327") : "#F1EEEE"  // achtergrond achter het voorbeeld, knopjes
    readonly property color knopHover: donker ? (zwart ? "#24252A" : "#2C2D32") : "#E8E4E4"  // knopje onder de muis
    readonly property color fout: donker ? "#FF6B70" : "#C8213A"         // sluitknop onder de muis (rood, zoals Windows)

    // De schaduw onder het paneel. bugos_ui.py heeft 'schaduw' als rgba-tekst (rgba(22,23,28,0.06) / rgba(0,0,0,0.35));
    // voor een zwevend paneel boven andere vensters is die lichte schaduw te zwak, dus hier wat sterker, in dezelfde tint.
    readonly property color schaduw: donker ? Qt.rgba(0, 0, 0, 0.55) : Qt.rgba(22 / 255, 23 / 255, 28 / 255, 0.22)

    // Corners (MATEN in bugos_ui.py): buttons and rows 8, cards 12, pop-ups and panels 16.
    readonly property int rKnop: 8
    readonly property int rKaart: 12
    readonly property int rGroot: 16
}
