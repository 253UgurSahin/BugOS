"""BugOS: Windows-programma's (Wine) beheren. De logica, zonder venster (tools/test_programmas.py gaat het na).

Wat bugos-exe niet doet (dat opent één .exe), doet dit, zoals 'Programma's en onderdelen' in Windows:
  - de Windows-programma's die je installeerde, en ze weer verwijderen (wine uninstaller --list / --remove);
  - onderdelen van Microsoft die veel programma's nodig hebben: Visual C++, .NET, de Microsoft-lettertypen, DirectX
    (winetricks; die haalt ze bij Microsoft zelf vandaan);
  - Microsoft 365 in je startmenu, als web-apps in je browser: de vaste apps (Word, Excel, PowerPoint, Outlook,
    OneDrive en Teams) in één keer, en elke app van Microsoft 365 los (de Winkel, pagina Microsoft 365). Microsoft 365
    en Office 2019 en nieuwer werken niet goed met Wine (installeren, activeren en inloggen lopen vast); in de browser
    is het de echte Office, gratis met een Microsoft-account;
  - de C:-schijf openen, en opnieuw beginnen met een lege Windows-map (de oude wordt bewaard).

Dezelfde Windows-map als bugos-exe: ~/.local/share/bugos/windows (WINEPREFIX).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import NamedTuple

# Alleen de vertaalfunctie (geen Qt): de namen en de regel uitleg van de apps van Microsoft 365 in jouw taal.
from bugos_base import t

WINE = os.environ.get("BUGOS_WINE", "wine")
WINETRICKS = os.environ.get("BUGOS_WINETRICKS", "winetricks")

# (winetricks-naam, naam nl, naam en, uitleg nl, uitleg en). Alleen deze namen gaan naar winetricks.
ONDERDELEN = [
    ("vcrun2022", "Microsoft Visual C++ 2015-2022", "Microsoft Visual C++ 2015-2022",
     "Veel programma's en spellen hebben dit nodig ('MSVCP140.dll ontbreekt').",
     "Many programs and games need this ('MSVCP140.dll is missing')."),
    ("dotnet48", ".NET Framework 4.8", ".NET Framework 4.8",
     "Voor programma's die met .NET gemaakt zijn. Downloaden en installeren duurt een kwartier.",
     "For programs made with .NET. Downloading and installing takes 15 minutes."),
    ("dotnetdesktop8", ".NET Desktop Runtime 8", ".NET Desktop Runtime 8",
     "Voor nieuwere .NET-programma's ('.NET 8 is vereist').",
     "For newer .NET programs ('.NET 8 is required')."),
    ("corefonts", "Microsoft-lettertypen", "Microsoft fonts",
     "Arial, Times New Roman, Verdana en meer: documenten en programma's zien er dan uit zoals op Windows.",
     "Arial, Times New Roman, Verdana and more: documents and programs then look like on Windows."),
    ("d3dx9", "DirectX 9", "DirectX 9",
     "Voor oudere spellen ('d3dx9_43.dll ontbreekt').",
     "For older games ('d3dx9_43.dll is missing')."),
    ("vb6run", "Visual Basic 6", "Visual Basic 6",
     "Voor oude programma's ('MSVBVM60.DLL ontbreekt').",
     "For old programs ('MSVBVM60.DLL is missing')."),
]
ONDERDEEL_NAMEN = {o[0] for o in ONDERDELEN}


class M365App(NamedTuple):
    """Eén app van Microsoft 365 als web-app: een starter in je startmenu die 'bugos-webapp <adres>' start (de website
    in een eigen venster, zonder adresbalk, met de browser die je in Welkom koos).

    Een NamedTuple en geen dict: code die OFFICE uitpakt als (sleutel, naam, adres, ...) blijft werken (bijv.
    'for k, *_ in OFFICE' in de tests), en toch heeft elk veld een naam (app.adres, app.kern)."""

    # De starter heet bugos-m365-<sleutel>.desktop. Een sleutel nooit veranderen: dan kwam een app die iemand al had
    # dubbel in het startmenu (de oude starter blijft gewoon staan).
    sleutel: str
    # De naam in het startmenu, in het Engels. Bijna allemaal merknamen: in elke taal hetzelfde.
    naam: str
    # Wat bugos-webapp opent: alleen een gewoon https-adres (bugos-webapp weigert al het andere, zie zijn PATROON).
    adres: str
    # Een eigen tegel in het BugOS-pictogramthema (tools/icons/apps.py, EIGEN). Nooit het logo van Microsoft zelf.
    icoon: str
    # Eén regel: wat doe je ermee. Staat in de Winkel bij de app, en als Comment in de starter: zoeken op 'brief' of
    # 'presentatie' in het startmenu vindt dan Word of PowerPoint. Werkt een app alleen met een account van werk of
    # school, dan zegt deze regel dat (tools/test_store_m365.py let daarop).
    uitleg_nl: str
    uitleg_en: str
    # Hoort bij 'Microsoft 365 in je startmenu': Welkom ('Ik gebruik Microsoft Office'), bugos-windows office aan en
    # bugos-exe (bij een installatieprogramma van Office) zetten alleen deze neer. De rest installeer je los in de
    # Winkel: veertien apps in één keer was te veel voor wie alleen Word en Outlook wil.
    kern: bool = False
    # De Nederlandse naam, alleen als die anders is dan 'naam' ('Outlook Calendar' heet 'Outlook-agenda').
    naam_nl: str = ""


# Microsoft 365 als web-apps. Alleen deze adressen komen in een starter (een onbekende sleutel weigert BugOS).
# Nagekeken op 2026-11-30 door de doorverwijzingen van elk adres te volgen, zonder in te loggen. Waar het kon het
# nieuwe adres van Microsoft zelf (*.cloud.microsoft): de oude office.com/launch/word enz. stuurden daar toch al heen
# (301). Elk adres werkt met een eigen (gratis) Microsoft-account; een account van werk of school kan bij bijna alle
# apps ook. De uitzondering is 'Teams (werk of school)', en dat zegt zijn uitleg.
# De volgorde is die in de Winkel en in Mijn apps: de bekendste apps eerst, en bij elkaar wat bij elkaar hoort
# (Outlook en zijn agenda, de twee keer Teams).
OFFICE = [
    # Eigen, duidelijke tegels (bugos-m365-*.svg in het BugOS-pictogramthema); de algemene pictogrammen van KDE
    # (een documentje, een map) waren slecht te zien en niet te herkennen (2026-11).
    M365App("word", "Word", "https://word.cloud.microsoft/", "bugos-m365-word",
            "Brieven en documenten schrijven.", "Write letters and documents.", kern=True),
    M365App("excel", "Excel", "https://excel.cloud.microsoft/", "bugos-m365-excel",
            "Rekenbladen, lijstjes en grafieken maken.", "Make spreadsheets, lists and charts.", kern=True),
    M365App("powerpoint", "PowerPoint", "https://powerpoint.cloud.microsoft/", "bugos-m365-powerpoint",
            "Presentaties maken en geven.", "Make and give presentations.", kern=True),
    # outlook.live.com en niet outlook.office.com: dat laatste is de zakelijke dienst, en met een eigen
    # Microsoft-account krijg je daar een foutmelding (Microsoft, support-artikel 72f10e1e). Andersom wel goed: wie op
    # outlook.live.com inlogt met een account van werk of school, komt vanzelf in die mailbox.
    M365App("outlook", "Outlook", "https://outlook.live.com/mail/", "bugos-m365-outlook",
            "Je e-mail van Outlook.com en Hotmail.", "Your Outlook.com and Hotmail email.", kern=True),
    M365App("agenda", "Outlook Calendar", "https://outlook.live.com/calendar/", "bugos-m365-agenda",
            "Je afspraken en verjaardagen op een rij.", "Your appointments and birthdays at a glance.",
            naam_nl="Outlook-agenda"),
    # onedrive.live.com is OneDrive met een eigen Microsoft-account (het adres dat BugOS altijd al had).
    M365App("onedrive", "OneDrive", "https://onedrive.live.com/", "bugos-m365-onedrive",
            "Je bestanden en foto's in de cloud.", "Your files and photos in the cloud.", kern=True),
    # Teams bestaat twee keer, met een ander adres: teams.live.com voor een eigen Microsoft-account (Teams gratis) en
    # teams.microsoft.com voor een account van werk of school (zo gebruiken veel mensen in Nederland Teams: via
    # school of werk). Eén adres voor allebei hebben we niet gevonden, en met een eigen account geeft een zakelijke
    # dienst een foutmelding (zie Outlook hierboven); waar je met een account van werk of school op teams.live.com
    # terechtkomt, is niet nagekeken (dat kan alleen met zo'n account).
    # Bij de vaste apps de eigen versie: Welkom en bugos-exe beloven 'gratis met een Microsoft-account'. De versie
    # voor werk of school staat er in de Winkel direct onder, met een uitleg die zegt voor wie hij is.
    M365App("teams", "Teams", "https://teams.live.com/", "bugos-m365-teams",
            "Chatten en videobellen met je eigen Microsoft-account.",
            "Chat and video call with your own Microsoft account.", kern=True),
    M365App("teams-werk", "Teams (work or school)", "https://teams.microsoft.com/", "bugos-m365-teams-werk",
            "Vergaderen en chatten. Alleen met een account van je werk of school.",
            "Meetings and chat. Only with an account from your work or school.",
            naam_nl="Teams (werk of school)"),
    M365App("onenote", "OneNote", "https://onenote.cloud.microsoft/", "bugos-m365-onenote",
            "Notitieblokken met tekst, plaatjes en lijstjes.", "Notebooks with text, pictures and lists."),
    # To Do is gratis met een eigen account; met een account van werk of school alleen als je daar ook je mail hebt
    # (Exchange Online), en dat is bijna altijd zo. Daarom geen waarschuwing in de uitleg.
    M365App("todo", "To Do", "https://to-do.office.com/", "bugos-m365-todo",
            "Takenlijstjes en herinneringen.", "To-do lists and reminders."),
    M365App("forms", "Forms", "https://forms.cloud.microsoft/", "bugos-m365-forms",
            "Enquêtes, quizzen en formulieren maken.", "Make surveys, quizzes and forms."),
    M365App("clipchamp", "Clipchamp", "https://app.clipchamp.com/", "bugos-m365-clipchamp",
            "Eenvoudig video's maken en bewerken.", "Make and edit videos easily."),
    M365App("designer", "Designer", "https://designer.microsoft.com/", "bugos-m365-designer",
            "Uitnodigingen, kaarten en posts ontwerpen met AI.", "Design invites, cards and posts with AI."),
    # copilot.microsoft.com stuurt door naar copilot.com; het adres van Microsoft zelf blijft hier staan (dat hoort
    # bij Microsoft, ook als de doorverwijzing ooit verandert).
    M365App("copilot", "Copilot", "https://copilot.microsoft.com/", "bugos-m365-copilot",
            "De AI-assistent van Microsoft.", "Microsoft's AI assistant."),
]
OFFICE_VOORVOEGSEL = "bugos-m365-"
# Een sleutel uit 'wine uninstaller --list': meestal {GUID}, soms een naam ('Notepad++'). Nooit met - beginnen.
SLEUTEL = re.compile(r"^[A-Za-z0-9{][A-Za-z0-9{}._+ -]{0,127}$")


def prefix() -> Path:
    return Path(os.environ.get("WINEPREFIX") or Path.home() / ".local" / "share" / "bugos" / "windows")


def data_map() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def is_er() -> bool:
    return shutil.which(WINE) is not None


def is_klaar() -> bool:
    """Is de Windows-map er (de eerste keer een .exe openen maakt hem)?"""
    return (prefix() / "system.reg").is_file()


def omgeving() -> dict[str, str]:
    return {**os.environ, "WINEPREFIX": str(prefix()), "WINEDEBUG": "-all"}


def draai(*cmd: str, timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=omgeving())
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


# ------------------------------------------------------------------------------------------- programma's

def programmas() -> list[dict]:
    """De geïnstalleerde Windows-programma's: [{'sleutel', 'naam'}], op naam (wine uninstaller --list schrijft
    '{GUID}|||Naam' per regel)."""
    if not is_klaar():
        return []
    code, uit = draai(WINE, "uninstaller", "--list", timeout=60)
    lijst = []
    for regel in uit.splitlines():
        sleutel, scheiding, naam = regel.partition("|||")
        sleutel, naam = sleutel.strip(), naam.strip()
        if scheiding and naam and SLEUTEL.match(sleutel):
            lijst.append({"sleutel": sleutel, "naam": naam})
    return sorted(lijst, key=lambda p: p["naam"].lower())


def verwijder_opdracht(sleutel: str) -> list[str] | None:
    """De opdracht die het verwijderprogramma van dat Windows-programma start (je ziet zijn eigen vensters)."""
    if not SLEUTEL.match(sleutel):
        return None
    return [WINE, "uninstaller", "--remove", sleutel]


def starters() -> list[Path]:
    """De starters die Wine in je startmenu zette (~/.local/share/applications/wine/...)."""
    map_ = data_map() / "applications" / "wine"
    return sorted(map_.rglob("*.desktop")) if map_.is_dir() else []


# ------------------------------------------------------------------------------------------- onderdelen

def onderdelen_erop() -> set[str]:
    """Welke onderdelen er al op staan: winetricks schrijft elk geïnstalleerd onderdeel in winetricks.log."""
    try:
        regels = (prefix() / "winetricks.log").read_text(errors="replace").split()
    except OSError:
        return set()
    return {r for r in regels if r in ONDERDEEL_NAMEN}


def onderdeel_opdracht(naam: str) -> list[str] | None:
    """winetricks -q <naam>: zonder vragen (-q), in de Windows-map van BugOS (WINEPREFIX in de omgeving)."""
    if naam not in ONDERDEEL_NAMEN or shutil.which(WINETRICKS) is None:
        return None
    return [WINETRICKS, "-q", naam]


def installeer_onderdeel(naam: str) -> tuple[bool, str]:
    """(gelukt, reden): geen-winetricks, onbekend, niet-klaar, mislukt."""
    opdracht = onderdeel_opdracht(naam)
    if naam not in ONDERDEEL_NAMEN:
        return False, "onbekend"
    if opdracht is None:
        return False, "geen-winetricks"
    if not is_klaar():
        return False, "niet-klaar"
    code, _uit = draai(*opdracht, timeout=3600)
    return (code == 0 and naam in onderdelen_erop()), ("" if code == 0 else "mislukt")


# ------------------------------------------------------------------------------------------- Microsoft 365

def office_app(sleutel: str) -> M365App | None:
    """De app met deze sleutel uit OFFICE, of None. Alles wat een starter schrijft of weggooit, gaat hierlangs: zo
    komt er nooit een ander adres in een starter, en wordt er nooit een ander bestand weggegooid."""
    return next((a for a in OFFICE if a.sleutel == sleutel), None)


def office_naam(app: M365App) -> str:
    """De naam van de app in jouw taal. Bijna altijd de merknaam ('Word'); alleen de agenda en Teams voor werk of
    school hebben een Nederlandse naam. Andere talen krijgen de Engelse naam (t() valt terug op het Engels)."""
    return t(app.naam_nl or app.naam, app.naam)


def office_uitleg(app: M365App) -> str:
    """De regel uitleg bij de app, in jouw taal (zoals in de Winkel)."""
    return t(app.uitleg_nl, app.uitleg_en)


def _starter(sleutel: str) -> Path:
    """Waar de starter van één Microsoft 365-app staat (in je eigen startmenu)."""
    return data_map() / "applications" / f"{OFFICE_VOORVOEGSEL}{sleutel}.desktop"


def _starter_tekst(app: M365App) -> str:
    """De inhoud van de starter van één Microsoft 365-app: een web-app via bugos-webapp.

    - GenericName 'Microsoft 365': dat staat in het startmenu onder de naam, zodat je ziet dat het de webversie is.
    - Comment: de regel uitleg, in het Engels en (Comment[nl]) in het Nederlands. Het startmenu zoekt daar ook in.
    - Name[nl] alleen als de Nederlandse naam anders is (Outlook-agenda).
    Geen tekens die een starter kapot maken: de teksten komen uit OFFICE, niet van buiten (de test kijkt of er geen
    regeleinde in staat)."""
    regels = ["[Desktop Entry]", "Type=Application", f"Name={app.naam}"]
    if app.naam_nl and app.naam_nl != app.naam:
        regels.append(f"Name[nl]={app.naam_nl}")
    regels += [
        "GenericName=Microsoft 365",
        f"Comment={app.uitleg_en}",
        f"Comment[nl]={app.uitleg_nl}",
        f"Exec=bugos-webapp {app.adres}",
        f"Icon={app.icoon}",
        "Categories=Office;",
        "Terminal=false",
        f"Keywords=microsoft;office;365;{app.sleutel};",
    ]
    return "\n".join(regels) + "\n"


def _schrijf_starter(app: M365App) -> Path:
    """De starter van één Microsoft 365-app (opnieuw) schrijven."""
    p = _starter(app.sleutel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(_starter_tekst(app), encoding="utf-8")
    return p


def office_staat() -> bool:
    """Staat 'Microsoft 365' in het startmenu: alle vaste apps (kern), zoals Welkom en bugos-windows office aan ze
    neerzetten? Dat is wat de schakelaars in Welkom en in Windows-programma's laten zien. Een paar losse apps uit de
    Winkel (alleen OneNote, of alleen Word) tellen niet als 'aan': de schakelaar zet dan de rest van de vaste apps
    erbij. Wie nog de vijf apps van vroeger heeft (zonder Teams), ziet de schakelaar dus uit; hem aanzetten zet
    alleen Teams erbij (de rest staat er al)."""
    return all(_starter(a.sleutel).is_file() for a in OFFICE if a.kern)


def office_app_staat(sleutel: str) -> bool:
    """Staat deze ene Microsoft 365-app (word, excel...) in het startmenu?"""
    return office_app(sleutel) is not None and _starter(sleutel).is_file()


def office_app_aan(sleutel: str) -> Path | None:
    """Eén Microsoft 365-app in het startmenu (de knop 'Installeren' in de Winkel). Alleen een sleutel uit OFFICE: zo
    komt er nooit een ander adres in een starter. None bij een onbekende sleutel."""
    app = office_app(sleutel)
    return _schrijf_starter(app) if app is not None else None


def office_app_uit(sleutel: str) -> None:
    """Eén Microsoft 365-app uit het startmenu (alleen een sleutel uit OFFICE: nooit een ander bestand weggooien)."""
    if office_app(sleutel) is not None:
        _starter(sleutel).unlink(missing_ok=True)


def office_aan(alles: bool = False) -> list[Path]:
    """De vaste apps van Microsoft 365 (Word, Excel, PowerPoint, Outlook, OneDrive en Teams: kern in OFFICE) in het
    startmenu, als web-apps via bugos-webapp. Voor Welkom, bugos-windows office aan en bugos-exe. Met alles=True
    elke app uit OFFICE ('Alles installeren' in de Winkel). Apps die je al had, blijven staan; geeft de starters."""
    return [_schrijf_starter(a) for a in OFFICE if alles or a.kern]


def office_bijwerken() -> bool:
    """Bij het inloggen (autostart bugos-m365-bijwerken): de starters van Microsoft 365 die er al zijn bijwerken naar
    wat er nu in OFFICE staat (een nieuw pictogram, een nieuw adres: zo krijgt wie Outlook al had vanzelf het adres
    voor een eigen Microsoft-account). Alleen de starters die er al zijn: sinds je in de Winkel per app kunt
    installeren, kwam een app die je zelf weghaalde anders bij het volgende inloggen terug. En alleen schrijven als
    er echt iets anders is, niet bij elke keer inloggen opnieuw. Geeft True als er iets veranderde."""
    veranderd = False
    for app in OFFICE:
        p = _starter(app.sleutel)
        if not p.is_file():
            continue
        try:
            voor = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            voor = ""   # niet te lezen (rechten): dan gewoon opnieuw schrijven
        if voor != _starter_tekst(app):
            _schrijf_starter(app)
            veranderd = True
    return veranderd


def office_uit() -> None:
    """Alle apps van Microsoft 365 uit het startmenu: ook die je los in de Winkel installeerde. 'Microsoft 365 uit'
    (Welkom, Windows-programma's) betekent: niets meer van Microsoft 365 in het startmenu."""
    for app in OFFICE:
        _starter(app.sleutel).unlink(missing_ok=True)


def is_office_installatie(naam: str) -> bool:
    """Lijkt dit bestand op het installatieprogramma van Microsoft Office of 365 (OfficeSetup.exe, Setup.X64.nl-nl_O365...)?"""
    klein = naam.lower()
    return bool(re.search(r"officesetup|o365|microsoft ?365|office ?(19|20|21|24)|setup\.x(64|86)\.", klein))


# ------------------------------------------------------------------------------------------- de Windows-map

def opnieuw_beginnen() -> Path | None:
    """De Windows-map opzij zetten (niet weggooien: er kunnen bestanden in staan); de volgende .exe maakt een nieuwe.
    Geeft de plek van de oude map, of None als er geen was."""
    p = prefix()
    if not p.exists():
        return None
    if shutil.which("wineserver"):   # eerst alles van Windows stoppen
        subprocess.run(["wineserver", "-k"], env=omgeving(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False)
    oud = p.with_name(f"{p.name}-oud-{time.strftime('%Y%m%d-%H%M%S')}")
    p.rename(oud)
    for starter in starters():   # hun programma's zijn er niet meer
        starter.unlink(missing_ok=True)
    return oud
