"""BugOS: websites als app in je startmenu (web-apps), zoals ChatGPT en Copilot op de pagina AI van de Winkel.
(Also the Google page of the Store: Gmail, Google Drive, YouTube ...)

Een web-app is alleen een starter in je eigen startmenu: ~/.local/share/applications/bugos-web-<sleutel>.desktop.
Die opent de website met bugos-webapp, in een eigen venster van je browser zonder adresbalk (net als Microsoft 365
in bugos_windows). Er wordt niets gedownload of geïnstalleerd; je logt in op de website zelf. 'Verwijderen' haalt
alleen de starter weg: je account bij de website blijft.

Welke websites er zijn, staat in /usr/share/bugos/webapps.json (in tests: BUGOS_WEBAPPS). Alleen wat daar staat én
de controle hieronder doorkomt, komt ooit in een starter. Zo kan een fout in dat bestand nooit een andere opdracht
in je startmenu zetten: het adres is altijd een gewoon https-adres, de teksten zijn altijd één gewone regel.

Dezelfde stappen als bugos_windows.office_app_*: staat / aan / uit / bijwerken. Zonder Qt, zodat de Winkel, 'Mijn
apps' (bugos_alle_apps) en de tests het allemaal kunnen gebruiken.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from bugos_desktop import forget_startup, with_window_class

WEBAPPS = Path(os.environ.get("BUGOS_WEBAPPS", "/usr/share/bugos/webapps.json"))
VOORVOEGSEL = "bugos-web-"

# Een sleutel wordt een stuk van een bestandsnaam: alleen kleine letters, cijfers en '-', en nooit met '-' vooraan
# (dan lijkt het een optie). Kort, zodat de naam van de starter leesbaar blijft.
SLEUTEL = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
# Een adres: https, een gewone hostnaam en een pad van alleen letters, cijfers en . _ / -.
# Strenger dan bugos-webapp zelf (dat weigert spaties, aanhalingstekens, $, ` en \), en met opzet:
#  - geen %: in een .desktop-bestand is %u, %f ... een 'veldcode' die de starter zelf invult;
#  - geen ? # & ; ~ ( ) * < > | en dergelijke: de Desktop Entry-standaard noemt die 'gereserveerd' in Exec= (dan
#    moet het adres tussen aanhalingstekens, en dat gaat makkelijk mis);
#  - geen nieuwe regel of ander raar teken: alles moet passen (fullmatch, niet match: '$' laat een '\n' aan het eind
#    door, en die zou een extra regel in de starter maken).
# Zo staat het adres altijd los, zonder aanhalingstekens, achter 'bugos-webapp' en betekent het nooit iets anders.
ADRES = re.compile(r"https://[A-Za-z0-9.-]+(/[A-Za-z0-9._/-]*)?")
# Een naam uit het pictogramthema, zoals tools/icons/base.py die toestaat.
ICOON = re.compile(r"[a-z0-9][a-z0-9._+-]*")
# Een extra zoekwoord voor het startmenu (Keywords=): één woord, zonder ';' (dat scheidt de woorden).
WOORD = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")


def _tekst(waarde, max_: int = 120) -> str:
    """Een tekst uit webapps.json die veilig op één regel van een .desktop-bestand past: gewone, zichtbare tekens
    (isprintable: geen nieuwe regel of tab), geen backslash (die betekent daar iets: \\n, \\s) en niet te lang.
    Anders '' (dan telt de hele regel uit het bestand niet mee)."""
    if not isinstance(waarde, str):
        return ""
    waarde = waarde.strip()
    if not waarde or len(waarde) > max_ or not waarde.isprintable() or "\\" in waarde:
        return ""
    return waarde


def _past(patroon: re.Pattern, waarde) -> str:
    """De waarde als hij helemaal aan het patroon voldoet, anders ''."""
    return waarde if isinstance(waarde, str) and patroon.fullmatch(waarde) else ""


def lees(groep: str | None = None, bestand: Path | None = None) -> list[dict]:
    """De websites uit webapps.json die de controle doorkomen, in de volgorde van het bestand:
    [{'sleutel', 'naam', 'adres', 'icoon', 'groep', 'ook', 'nl', 'en', 'woorden'}].

    groep: alleen die groep (bijvoorbeeld 'ai', de pagina in de Winkel). A website can also be on more pages than
    its own: 'ook' is an optional list of extra groups (Google Gemini: groep 'ai', ook ['google']). With a groep,
    first the websites whose own groep it is, then those that list it in 'ook' (each part in file order).

    A broken or missing file gives an empty list: the Store then shows no websites instead of failing to open. A row
    with one invalid field is dropped entirely (half is worse than nothing), and of two rows with the same key only
    the first counts (otherwise two buttons would manage the same starter)."""
    try:
        data = json.loads((bestand or WEBAPPS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    regels = data.get("apps") if isinstance(data, dict) else None
    uit: list[dict] = []
    erbij: list[dict] = []   # websites on this page through 'ook': after the page's own ones
    gezien: set[str] = set()
    for r in regels if isinstance(regels, list) else []:
        if not isinstance(r, dict):
            continue
        woorden = r.get("woorden")
        ook = r.get("ook")
        app = {
            "sleutel": _past(SLEUTEL, r.get("sleutel")),
            "naam": _tekst(r.get("naam"), 60),
            "adres": _past(ADRES, r.get("adres")),
            "icoon": _past(ICOON, r.get("icoon")),
            "groep": _tekst(r.get("groep"), 40),
            "nl": _tekst(r.get("nl")),
            "en": _tekst(r.get("en")),
            # Zoekwoorden zijn een extraatje: een raar woord valt weg, de website blijft.
            "woorden": [w for w in woorden if _past(WOORD, w)] if isinstance(woorden, list) else [],
            # Extra pages are an extra as well: an odd name drops out, the website stays (on its own page).
            "ook": [g for g in ook if _past(WOORD, g)] if isinstance(ook, list) else [],
        }
        if not all(app[k] for k in ("sleutel", "naam", "adres", "icoon", "nl", "en")) or app["sleutel"] in gezien:
            continue
        gezien.add(app["sleutel"])
        if groep is None or app["groep"] == groep:
            uit.append(app)
        elif groep in app["ook"]:
            erbij.append(app)
    return uit + erbij


def zoek(sleutel: str) -> dict | None:
    """De website met deze sleutel uit webapps.json (na de controle), of None."""
    return next((a for a in lees() if a["sleutel"] == sleutel), None)


def data_map() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def starter(sleutel: str) -> Path | None:
    """Waar de starter van deze website staat (in je eigen startmenu), of None bij een sleutel die niet mag: die
    wordt nooit een bestandsnaam (geen '../', geen '/')."""
    if not _past(SLEUTEL, sleutel):
        return None
    return data_map() / "applications" / f"{VOORVOEGSEL}{sleutel}.desktop"


def starters() -> list[Path]:
    """Alle starters van websites die nu in je startmenu staan (ook van een sleutel die niet meer in webapps.json
    staat: die moet je in 'Mijn apps' nog kunnen weghalen). Alleen bestanden met een geldige sleutel in de naam."""
    map_ = data_map() / "applications"
    if not map_.is_dir():
        return []
    uit = []
    for pad in sorted(map_.glob(f"{VOORVOEGSEL}*.desktop")):
        if _past(SLEUTEL, pad.name[len(VOORVOEGSEL):-len(".desktop")]) and pad.is_file():
            uit.append(pad)
    return uit


def starter_tekst(app: dict) -> str:
    """Wat er in de starter van één website (uit lees()) staat. Alles komt uit lees(), dus al gecontroleerd.

    Categories=Network: in het startmenu van BugOS staat hij dan bij Internet (het is een website).
    Keywords: de sleutel en de zoekwoorden uit webapps.json, zodat 'chatgpt' of 'openai' typen hem ook vindt.
    X-BugOS-Webapp: zo is te zien dat BugOS deze starter maakte (en voor welke sleutel)."""
    woorden = "".join(f"{w};" for w in dict.fromkeys([app["sleutel"], *app["woorden"]]))
    return ("[Desktop Entry]\nType=Application\n"
            f"Name={app['naam']}\n"
            f"Comment={app['en']}\nComment[nl]={app['nl']}\n"
            f"Exec=bugos-webapp {app['adres']}\nIcon={app['icoon']}\n"
            "Categories=Network;\nTerminal=false\n"
            f"Keywords={woorden}\n"
            f"X-BugOS-Webapp={app['sleutel']}\n")


def _schrijf(app: dict) -> Path:
    """De starter van één website (uit lees()) neerzetten. Eerst in een tijdelijk bestand, dan in één keer op zijn
    plek (os.replace): het startmenu leest nooit een half bestand, ook niet als de schijf net vol raakt. Een fout
    (schijf vol, geen rechten) gaat door als OSError; wie dit aanroept, zegt dan dat het niet lukte."""
    pad = starter(app["sleutel"])
    pad.parent.mkdir(parents=True, exist_ok=True)
    # De tijdelijke naam eindigt niet op .desktop, zodat het startmenu hem nooit als app ziet.
    tijdelijk = pad.with_name(pad.name + ".nieuw")
    try:
        tijdelijk.write_text(with_window_class(starter_tekst(app), pad), encoding="utf-8")
        os.replace(tijdelijk, pad)
    finally:
        tijdelijk.unlink(missing_ok=True)
    return pad


def staat(sleutel: str) -> bool:
    """Staat deze website als app in je startmenu?"""
    pad = starter(sleutel)
    return pad is not None and pad.is_file()


def aan(sleutel: str) -> Path | None:
    """Deze website als app in je startmenu (de knop 'Installeren' in de Winkel). Alleen een sleutel uit
    webapps.json, en alleen een regel die de controle doorkwam: zo komt er nooit een ander adres in een starter.
    Geeft de starter, of None bij een onbekende sleutel. Lukt schrijven niet: OSError (zie _schrijf)."""
    app = zoek(sleutel)
    return _schrijf(app) if app is not None else None


def uit(sleutel: str) -> bool:
    """Deze website uit je startmenu (de knop 'Verwijderen'). Ook voor een sleutel die niet (meer) in webapps.json
    staat: een starter van een oudere BugOS moet ook weg kunnen. True als de starter nu weg is; False bij een
    sleutel die niet mag, of als weghalen niet lukte (geen rechten)."""
    pad = starter(sleutel)
    if pad is None:
        return False
    try:
        pad.unlink(missing_ok=True)
    except OSError:
        return False
    forget_startup(pad.name)
    return not pad.exists()


def bijwerken() -> bool:
    """De starters die er al zijn opnieuw schrijven zoals ze nu in webapps.json staan (een nieuw adres, een nieuw
    pictogram of een betere uitleg in een nieuwe versie van BugOS). Geeft True als er iets veranderde.

    Alleen wat er al is: een website die je zelf weghaalde, komt nooit vanzelf terug (net als
    bugos_windows.office_bijwerken). Een starter waarvan de sleutel niet meer in webapps.json staat, blijft zoals
    hij is: hij werkt nog, en in 'Mijn apps' kun je hem weghalen. Lukt één starter niet, dan gaan de rest door."""
    veranderd = False
    for app in lees():
        pad = starter(app["sleutel"])
        try:
            if pad is None or not pad.is_file():
                continue
            if pad.read_text(encoding="utf-8") == with_window_class(starter_tekst(app), pad):
                continue
            _schrijf(app)
            veranderd = True
        except (OSError, UnicodeDecodeError):
            continue
    return veranderd
