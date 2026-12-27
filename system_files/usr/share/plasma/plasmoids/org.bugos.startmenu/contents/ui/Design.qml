// Gemaakt door tools/design/make_qml.py uit bugos_ui.py (KLEUREN, MATEN).
// Niet met de hand aanpassen: verander bugos_ui.py en draai de maker opnieuw.
import QtQuick

QtObject {
    property bool donker: false
    // Dark with true black (OLED, Settings > Appearance): the window colour of the scheme is pure black.
    property bool zwart: false
    // A contrast theme (Settings > Easier to see > Contrast themes): 'aquatic', 'desert', 'dusk', 'night-sky'
    // or '' for none. It replaces every colour below (CONTRAST_THEMES in bugos_ui.py).
    property string contrast: ""
    readonly property var contrastKleuren: ({
        "aquatic": { achter: "#202020", zijbalk: "#202020", vlak: "#202020", vlakHover: "#2C2C2C", rand: "#A6A6A6", randSterk: "#FFFFFF", tekst: "#FFFFFF", tekst2: "#FFFFFF", tekst3: "#CFCFCF", accent: "#75E9FC", accentHover: "#A3F1FD", accentTekst: "#202020", textOff: "#A6A6A6", accentZacht: "#163A42", accentLijn: "#75E9FC", goed: "#7DF0A0", goedZacht: "#173322", letOp: "#FFE070", letOpZacht: "#3A3315", fout: "#FFA8AC", foutZacht: "#40201F", knop: "#202020", knopHover: "#2C2C2C", schuifUit: "#CFCFCF", mapVoor: "#CFCFCF", mapAchter: "#A6A6A6", mapTeken: "#202020", knopHoofd: "#75E9FC", knopHoofdHover: "#A3F1FD", accentGekozen: "#75E9FC", knopDruk: "#363636", knopHoofdDruk: "#5AD3E8" },
        "desert": { achter: "#FFFAEF", zijbalk: "#FFFAEF", vlak: "#FFFAEF", vlakHover: "#F7F0E2", rand: "#676767", randSterk: "#3D3D3D", tekst: "#3D3D3D", tekst2: "#3D3D3D", tekst3: "#474747", accent: "#164B5E", accentHover: "#0F3644", accentTekst: "#FFFAEF", textOff: "#676767", accentZacht: "#EAF2F3", accentLijn: "#1C5E75", goed: "#174A24", goedZacht: "#E6F2E6", letOp: "#6B4200", letOpZacht: "#FBEFD2", fout: "#8E1B1B", foutZacht: "#F9E3DE", knop: "#FFFAEF", knopHover: "#F7F0E2", schuifUit: "#555555", mapVoor: "#676767", mapAchter: "#3D3D3D", mapTeken: "#FFFAEF", knopHoofd: "#903909", knopHoofdHover: "#7A3008", accentGekozen: "#7E3108", knopDruk: "#F0E7D5", knopHoofdDruk: "#652806" },
        "dusk": { achter: "#2D3236", zijbalk: "#2D3236", vlak: "#2D3236", vlakHover: "#373D42", rand: "#A6A6A6", randSterk: "#B6F6F0", tekst: "#FFFFFF", tekst2: "#FFFFFF", tekst3: "#DCDCDC", accent: "#70EBDE", accentHover: "#9CF2E9", accentTekst: "#212D3B", textOff: "#A6A6A6", accentZacht: "#1E3E41", accentLijn: "#70EBDE", goed: "#8EF0A8", goedZacht: "#24402F", letOp: "#FFE27A", letOpZacht: "#46402A", fout: "#FFB0B3", foutZacht: "#4A2E31", knop: "#2D3236", knopHover: "#373D42", schuifUit: "#D2D2D2", mapVoor: "#D2D2D2", mapAchter: "#A6A6A6", mapTeken: "#2D3236", knopHoofd: "#A1BFDE", knopHoofdHover: "#B3CCE6", accentGekozen: "#70EBDE", knopDruk: "#3B4146", knopHoofdDruk: "#C6DAEE" },
        "night-sky": { achter: "#000000", zijbalk: "#000000", vlak: "#000000", vlakHover: "#161616", rand: "#A6A6A6", randSterk: "#FFEE32", tekst: "#FFFFFF", tekst2: "#FFFFFF", tekst3: "#C4C4C4", accent: "#A6A6FF", accentHover: "#C2C2FF", accentTekst: "#000000", textOff: "#A6A6A6", accentZacht: "#1F1A33", accentLijn: "#D6B4FD", goed: "#6FF08F", goedZacht: "#0E2A16", letOp: "#FFEE32", letOpZacht: "#2E2A08", fout: "#FF9EA3", foutZacht: "#331214", knop: "#000000", knopHover: "#161616", schuifUit: "#C4C4C4", mapVoor: "#C4C4C4", mapAchter: "#8C8C8C", mapTeken: "#000000", knopHoofd: "#D6B4FD", knopHoofdHover: "#E4CCFE", accentGekozen: "#D6B4FD", knopDruk: "#262626", knopHoofdDruk: "#EEDDFE" },
    })
    readonly property var ck: contrastKleuren[contrast] || null

    readonly property color achter: ck ? ck.achter : donker ? (zwart ? "#000000" : "#0B0B0D") : "#F2F0F0"
    readonly property color zijbalk: ck ? ck.zijbalk : donker ? (zwart ? "#000000" : "#0B0B0D") : "#F2F0F0"
    readonly property color vlak: ck ? ck.vlak : donker ? (zwart ? "#121316" : "#1A1B1F") : "#FFFFFF"
    readonly property color vlakHover: ck ? ck.vlakHover : donker ? (zwart ? "#1D1E22" : "#24252A") : "#F4F2F2"
    readonly property color rand: ck ? ck.rand : donker ? (zwart ? "#34363C" : "#3A3B41") : "#CFC9C9"
    readonly property color randSterk: ck ? ck.randSterk : donker ? (zwart ? "#5F6167" : "#65676D") : "#8F8888"
    readonly property color tekst: ck ? ck.tekst : donker ? "#EDEEF1" : "#16171C"
    readonly property color tekst2: ck ? ck.tekst2 : donker ? "#C0C4CD" : "#454A56"
    readonly property color tekst3: ck ? ck.tekst3 : donker ? "#A2A7B2" : "#565B69"
    readonly property color accent: ck ? ck.accent : donker ? "#EA3B4B" : "#DE2F3E"
    readonly property color accentHover: ck ? ck.accentHover : donker ? "#F25262" : "#C82434"
    readonly property color accentTekst: ck ? ck.accentTekst : donker ? "#FFFFFF" : "#FFFFFF"
    readonly property color textOff: ck ? ck.textOff : donker ? (zwart ? "#747983" : "#7C818B") : "#7E828F"
    readonly property color accentZacht: ck ? ck.accentZacht : donker ? (zwart ? "#3D121A" : "#4A1720") : "#FBDFE0"
    readonly property color accentLijn: ck ? ck.accentLijn : donker ? (zwart ? "#8A2C3C" : "#9A3344") : "#E58A92"
    readonly property color goed: ck ? ck.goed : donker ? "#3FD17F" : "#0B6B3E"
    readonly property color goedZacht: ck ? ck.goedZacht : donker ? (zwart ? "#0A2215" : "#0F2A1C") : "#E3F5EC"
    readonly property color letOp: ck ? ck.letOp : donker ? "#F2B544" : "#7E4B00"
    readonly property color letOpZacht: ck ? ck.letOpZacht : donker ? "#2F2612" : "#FFF3DC"
    readonly property color fout: ck ? ck.fout : donker ? "#FF6B70" : "#B81B32"
    readonly property color foutZacht: ck ? ck.foutZacht : donker ? (zwart ? "#300F13" : "#3A1418") : "#FDE8EA"
    readonly property color knop: ck ? ck.knop : donker ? (zwart ? "#2A2B30" : "#2F3035") : "#DFDADA"
    readonly property color knopHover: ck ? ck.knopHover : donker ? (zwart ? "#35363C" : "#3C3D44") : "#D3CDCD"
    readonly property color schuifUit: ck ? ck.schuifUit : donker ? "#8A8D97" : "#7C7676"
    readonly property color mapVoor: ck ? ck.mapVoor : donker ? (zwart ? "#848B9A" : "#8B92A1") : "#8D93A1"
    readonly property color mapAchter: ck ? ck.mapAchter : donker ? (zwart ? "#5E6472" : "#656B79") : "#6B7180"
    readonly property color mapTeken: ck ? ck.mapTeken : donker ? "#0B0B0D" : "#FFFFFF"
    readonly property color knopHoofd: ck ? ck.knopHoofd : donker ? "#D02C3C" : "#DE2F3E"
    readonly property color knopHoofdHover: ck ? ck.knopHoofdHover : donker ? "#BC2434" : "#C82434"
    readonly property color accentGekozen: ck ? ck.accentGekozen : donker ? "#FF7D89" : "#B81B2C"
    readonly property color knopDruk: ck ? ck.knopDruk : donker ? (zwart ? "#42444B" : "#494B53") : "#C4BDBD"
    readonly property color knopHoofdDruk: ck ? ck.knopHoofdDruk : donker ? "#A81F2E" : "#B21F2E"
    readonly property color surface: ck ? ck.vlak : donker ? (zwart ? "#000000" : "#1A1B1F") : "#FFFFFF"
    readonly property color verloopBegin: ck ? ck.accent : donker ? "#FF5C50" : "#FF5C50"
    readonly property color verloopEind: ck ? ck.accent : donker ? "#EA3B4B" : "#DE2F3E"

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
