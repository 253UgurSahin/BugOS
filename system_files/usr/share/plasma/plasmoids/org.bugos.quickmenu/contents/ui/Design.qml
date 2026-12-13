// Gemaakt door tools/design/make_qml.py uit bugos_ui.py (KLEUREN, MATEN).
// Niet met de hand aanpassen: verander bugos_ui.py en draai de maker opnieuw.
import QtQuick

QtObject {
    property bool donker: false
    // Dark with true black (OLED, Settings > Appearance): the window colour of the scheme is pure black.
    property bool zwart: false

    readonly property color achter: donker ? (zwart ? "#000000" : "#0B0B0D") : "#F6F5F5"
    readonly property color zijbalk: donker ? (zwart ? "#000000" : "#0B0B0D") : "#F6F5F5"
    readonly property color vlak: donker ? (zwart ? "#0E0E10" : "#16171A") : "#FFFFFF"
    readonly property color vlakHover: donker ? (zwart ? "#16171A" : "#1D1E22") : "#FBF9F9"
    readonly property color rand: donker ? (zwart ? "#202125" : "#26272C") : "#E6E2E2"
    readonly property color randSterk: donker ? (zwart ? "#33343B" : "#3A3B42") : "#D5D0D0"
    readonly property color tekst: donker ? "#EDEEF1" : "#16171C"
    readonly property color tekst2: donker ? "#A3A8B4" : "#5D6270"
    readonly property color tekst3: donker ? "#868C98" : "#6B7080"
    readonly property color accent: donker ? "#EA3B4B" : "#DE2F3E"
    readonly property color accentHover: donker ? "#F25262" : "#C82434"
    readonly property color accentTekst: donker ? "#FFFFFF" : "#FFFFFF"
    readonly property color accentZacht: donker ? (zwart ? "#300E14" : "#3B141B") : "#FDE9E9"
    readonly property color accentLijn: donker ? (zwart ? "#5E1C28" : "#6E2230") : "#F3B7BB"
    readonly property color goed: donker ? "#3FD17F" : "#0E7A48"
    readonly property color goedZacht: donker ? (zwart ? "#0A2215" : "#0F2A1C") : "#E3F5EC"
    readonly property color letOp: donker ? "#F2B544" : "#8F5600"
    readonly property color letOpZacht: donker ? "#2F2612" : "#FFF3DC"
    readonly property color fout: donker ? "#FF6B70" : "#C8213A"
    readonly property color foutZacht: donker ? (zwart ? "#300F13" : "#3A1418") : "#FDE8EA"
    readonly property color knop: donker ? (zwart ? "#1A1B1F" : "#222327") : "#F1EEEE"
    readonly property color knopHover: donker ? (zwart ? "#24252A" : "#2C2D32") : "#E8E4E4"
    readonly property color schuifUit: donker ? "#6E7079" : "#8E8888"
    readonly property color mapVoor: donker ? (zwart ? "#45474F" : "#4E5059") : "#D6D2D4"
    readonly property color mapAchter: donker ? (zwart ? "#34363D" : "#3C3E46") : "#BDB8BB"
    readonly property color mapTeken: donker ? "#D5D8DF" : "#5D6270"
    readonly property color knopHoofd: donker ? "#D02C3C" : "#DE2F3E"
    readonly property color knopHoofdHover: donker ? "#BC2434" : "#C82434"
    readonly property color accentGekozen: donker ? "#F5606E" : "#C82434"
    readonly property color knopDruk: donker ? (zwart ? "#2F3036" : "#36373D") : "#DDD8D8"
    readonly property color knopHoofdDruk: donker ? "#A81F2E" : "#B21F2E"
    readonly property color surface: donker ? (zwart ? "#000000" : "#16171A") : "#FFFFFF"
    readonly property color verloopBegin: donker ? "#FF5C50" : "#FF5C50"
    readonly property color verloopEind: donker ? "#EA3B4B" : "#DE2F3E"

    readonly property int rKnop: 8     // knoppen, velden, regels
    readonly property int rPil: 16      // buttons (pills)
    readonly property int rKaart: 12    // kaarten en tegels
    readonly property int rGroot: 16    // pop-ups en panelen
    readonly property int schuifSpoor: 6
    readonly property int schuifKnop: 18
    readonly property int knopHoogte: 32
    readonly property int veldHoogte: 36
    readonly property int regelHoogte: 44
    readonly property int rondeKnop: 32

    readonly property int letterKlein: 12
    readonly property int letterTekst: 13
    readonly property int letterRij: 14
    readonly property int letterKop: 16
    readonly property int letterHeld: 22
    readonly property string letter: "Inter"
    readonly property string kopLetter: "Inter"
}
