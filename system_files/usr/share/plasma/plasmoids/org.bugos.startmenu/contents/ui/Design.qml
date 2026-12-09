// Gemaakt door tools/design/make_qml.py uit bugos_ui.py (KLEUREN, MATEN).
// Niet met de hand aanpassen: verander bugos_ui.py en draai de maker opnieuw.
import QtQuick

QtObject {
    property bool donker: false

    readonly property color achter: donker ? "#111216" : "#F6F5F5"
    readonly property color zijbalk: donker ? "#111216" : "#F6F5F5"
    readonly property color vlak: donker ? "#1C1E24" : "#FFFFFF"
    readonly property color vlakHover: donker ? "#22252C" : "#FBF9F9"
    readonly property color rand: donker ? "#2B2E36" : "#E6E2E2"
    readonly property color randSterk: donker ? "#3A3E48" : "#D5D0D0"
    readonly property color tekst: donker ? "#EDEEF1" : "#16171C"
    readonly property color tekst2: donker ? "#A3A8B4" : "#5D6270"
    readonly property color tekst3: donker ? "#868C98" : "#6B7080"
    readonly property color accent: donker ? "#EA3B4B" : "#DE2F3E"
    readonly property color accentHover: donker ? "#F25262" : "#C82434"
    readonly property color accentTekst: donker ? "#FFFFFF" : "#FFFFFF"
    readonly property color accentZacht: donker ? "#3A1C22" : "#FDE9E9"
    readonly property color accentLijn: donker ? "#6A2A33" : "#F3B7BB"
    readonly property color goed: donker ? "#3FD17F" : "#0E7A48"
    readonly property color goedZacht: donker ? "#13291D" : "#E3F5EC"
    readonly property color letOp: donker ? "#F2B544" : "#8F5600"
    readonly property color letOpZacht: donker ? "#2F2612" : "#FFF3DC"
    readonly property color fout: donker ? "#FF6B70" : "#C8213A"
    readonly property color foutZacht: donker ? "#36181C" : "#FDE8EA"
    readonly property color knop: donker ? "#262930" : "#F1EEEE"
    readonly property color knopHover: donker ? "#2F333B" : "#E8E4E4"
    readonly property color schuifUit: donker ? "#70757F" : "#8E8888"
    readonly property color mapVoor: donker ? "#525763" : "#D6D2D4"
    readonly property color mapAchter: donker ? "#41454F" : "#BDB8BB"
    readonly property color mapTeken: donker ? "#D5D8DF" : "#5D6270"
    readonly property color knopHoofd: donker ? "#D02C3C" : "#DE2F3E"
    readonly property color knopHoofdHover: donker ? "#BC2434" : "#C82434"
    readonly property color accentGekozen: donker ? "#F5606E" : "#C82434"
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
