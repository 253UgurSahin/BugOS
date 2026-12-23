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
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

# Alleen de vertaalfunctie (geen Qt): de namen en de regel uitleg van de apps van Microsoft 365 in jouw taal.
from bugos_base import t
from bugos_desktop import forget_startup, schrijf_veilig, with_window_class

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
    # Copilot staat hier bewust niet: die staat in de Winkel op de pagina AI (webapps.json, bij ChatGPT en Gemini),
    # waar mensen hem zoeken. Stond hij op beide pagina's, dan kon je twee Copilots in je startmenu krijgen.
]
OFFICE_VOORVOEGSEL = "bugos-m365-"
# A program's key in 'Programs and Features': a product code ({GUID}), or a name the program chose itself, with any
# character except a backslash ('Mozilla Firefox 140.0 (x64 nl)', "Baldur's Gate_is1"). Every key counts: a program that
# BugOS leaves out cannot be removed, and goes with the Windows folder when the "last" program is removed. A key only
# goes to a command as one argument, never through a shell.
SLEUTEL = re.compile(r"[^\\\0]{1,255}\Z")
# Only a product code goes to msiexec: anything else is a file name or a switch for it.
PRODUCT_CODE = re.compile(r"\{[0-9A-Za-z-]{1,64}\}\Z")


def prefix() -> Path:
    """BugOS's own Windows folder. A WINEPREFIX from the environment only counts when it is a BugOS Windows folder:
    one inherited from Steam (Proton), Lutris or Heroic belongs to a game and is never touched."""
    env = os.environ.get("WINEPREFIX", "")
    if env.rstrip("/").endswith("/.local/share/bugos/windows"):
        return Path(env)
    return Path.home() / ".local" / "share" / "bugos" / "windows"


def data_map() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def is_er() -> bool:
    return shutil.which(WINE) is not None


def is_klaar() -> bool:
    """Is de Windows-map er (de eerste keer een .exe openen maakt hem)?"""
    return (prefix() / "system.reg").is_file()


def omgeving() -> dict[str, str]:
    return {**os.environ, "WINEPREFIX": str(prefix()), "WINEDEBUG": "-all"}


def als_tekst(data: bytes | None) -> str:
    """Wine output as text. Wine's own tools ('wine uninstaller --list') write in the Windows ANSI code page
    (CP1252 on an English or Dutch system), not in UTF-8: 'B\\xfcgt\\xf6\\xf6l' for 'Bügtööl'. text=True then raised
    UnicodeDecodeError, and one program with an ü, é or ® in its name broke the Windows program list and every
    uninstall. Per line: UTF-8 when it is valid UTF-8, else CP1252, never an error."""
    regels = []
    for regel in (data or b"").splitlines(keepends=True):
        try:
            regels.append(regel.decode("utf-8"))
        except UnicodeDecodeError:
            regels.append(regel.decode("cp1252", errors="replace"))
    return "".join(regels)


def draai(*cmd: str, timeout: int = 60) -> tuple[int, str]:
    """Run a command: (its exit code, what it printed). 127 when it did not start or took longer than the timeout.

    It prints to a file, not to a pipe. The parts of Wine that a command starts keep the other end of a pipe open for as
    long as any Windows program runs, and whoever reads the pipe waits for all of them."""
    try:
        with tempfile.TemporaryFile() as uit:
            r = subprocess.run(cmd, stdout=uit, stderr=uit, timeout=timeout, env=omgeving())
            # (pread: those parts of Wine share this file's position, and may still print something.)
            return r.returncode, als_tekst(os.pread(uit.fileno(), os.fstat(uit.fileno()).st_size, 0))
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


# ------------------------------------------------------------------------------------------- programma's

def programmas(ask_wine: bool = True) -> list[dict]:
    """The installed Windows programs: [{'sleutel', 'naam'}], by name. Wine needs a second or more to answer, longer
    when it has to start: call this in the background. ask_wine=False, or no answer from Wine: what its registry files
    say, at once."""
    if not is_klaar():
        return []
    namen = _from_wine() if ask_wine else None
    if namen is None:
        namen = programmas_snel()
    return sorted(({"sleutel": k, "naam": n} for k, n in namen.items() if not n.startswith(VAN_WINE)),
                  key=lambda p: p["naam"].lower())


def _from_wine() -> dict[str, str] | None:
    """{key: name} of the installed programs from Wine itself ('wine uninstaller --list' prints '{GUID}|||Name' per
    line), or None when it gives no answer."""
    code, uit = draai(WINE, "uninstaller", "--list", timeout=60)
    if code != 0:
        log(f"no list of programs from Wine (code {code}): its registry files are used")
        return None
    namen = {}
    for regel in uit.splitlines():
        sleutel, scheiding, naam = regel.partition("|||")
        if scheiding and naam.strip() and SLEUTEL.match(sleutel):
            namen[sleutel] = naam.strip()
    # Wine leaves out a program with a character above U+00FF in its name or key (™, ’, Cyrillic, Japanese): it cannot
    # print that line. Those come from the registry files, as long as the running Wine still has them.
    for sleutel, naam in programmas_snel().items():
        if sleutel not in namen and max(sleutel + naam) > "\xff" and _in_wine(sleutel):
            namen[sleutel] = naam
    return namen


# Parts of Wine itself that Wine lists as programs ("Wine Mono Windows Support", "Wine Gecko"): not something you
# installed, and removing them breaks .NET programs and web pages in Windows programs. Not in the lists.
VAN_WINE = ("Wine Mono", "Wine Gecko")


# The header of an entry in 'Programs and Features' in Wine's registry files. A double backslash separates the names of
# the keys; a single one is an escape (see _unescape).
_ENTRY = re.compile(r"\[Software\\\\(?:Wow6432Node\\\\)?Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall"
                    r"\\\\((?:[^\\\]]|\\[^\\])+)\]", re.IGNORECASE)
_ESCAPE = re.compile(r"\\(?:x([0-9a-f]{1,4})|([0-7]{1,3})|(.))", re.IGNORECASE | re.DOTALL)
_CONTROL = {"a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b"}


def _unescape(tekst: str) -> str:
    """A name or value as Wine writes it in its registry files: \\x65e5 for a character above 127, \\n or an octal
    number for a control character, and a backslash before \\, ", [ and ]."""
    def teken(m: re.Match) -> str:
        if m.group(1) or m.group(2):
            return chr(int(m.group(1), 16) if m.group(1) else int(m.group(2), 8))
        return _CONTROL.get(m.group(3), m.group(3))
    # An emoji is written as its two UTF-16 halves.
    return _ESCAPE.sub(teken, tekst).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _entries(header: re.Pattern = _ENTRY) -> Iterator[tuple[str, str]]:
    """(key, text of its entry) for all of 'Programs and Features' in the registry files of the Windows folder
    (system.reg for every user, user.reg for you alone), or for the keys of another header. Read as text: this starts
    no Wine."""
    for bestand in ("system.reg", "user.reg"):
        try:
            tekst = (prefix() / bestand).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for blok in tekst.split("\n["):
            m = header.match("[" + blok.lstrip("["))
            if m is not None:
                yield _unescape(m.group(1)), blok.partition("\n")[2]


def _registry_sectie(sleutel: str) -> str | None:
    """The text of the 'Programs and Features' entry of this program in the registry files, or None."""
    return next((tekst for k, tekst in _entries() if k.lower() == sleutel.lower()), None)


# Where Windows keeps 'Programs and Features': for every user (64-bit and 32-bit programs) and for you alone.
_UNINSTALL = ("HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall",
              "HKLM\\Software\\Wow6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall",
              "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall")


def _in_wine(sleutel: str) -> bool:
    """Does the running Wine still have this entry in 'Programs and Features'?"""
    return any(draai(WINE, "reg", "query", f"{pad}\\{sleutel}", timeout=30)[0] == 0 for pad in _UNINSTALL)


def _windows_installer_live(sleutel: str) -> bool:
    """'WindowsInstaller'=1 in the program's entry, asked from the running Wine ('wine reg query'). Wine writes its
    registry to system.reg and user.reg only now and then and when it stops: right after an install, while the
    installed program is open, the entry can be only in Wine's memory (test 2026-12: a .msi program removed then went
    through Wine's uninstaller, and that reopens the setup wizard)."""
    for pad in _UNINSTALL:
        code, uit = draai(WINE, "reg", "query", f"{pad}\\{sleutel}", "/v", "WindowsInstaller", timeout=30)
        if code == 0 and re.search(r"^\s*WindowsInstaller\s+REG_DWORD\s+0x0*1\s*$", uit, re.MULTILINE):
            return True
    return False


def is_msi(sleutel: str) -> bool:
    """Was this program installed with a Windows Installer package (.msi)? Then 'WindowsInstaller'=1 is in its entry.
    From the registry files; an entry that is not in them yet is asked from the running Wine."""
    if PRODUCT_CODE.match(sleutel) is None:
        return False
    sectie = _registry_sectie(sleutel)
    if sectie is None:
        return _windows_installer_live(sleutel)
    return re.search(r'^"WindowsInstaller"=dword:0*1$', sectie, re.MULTILINE) is not None


def verwijder_opdracht(sleutel: str) -> list[str] | None:
    """The command that starts the uninstaller of that Windows program, or None for something that is no key.

    An .msi program: 'msiexec /x' with only a progress bar (/qb), and it waits until it is done. Wine's own
    'uninstaller --remove' runs the program's UninstallString, and for an .msi that is 'MsiExec.exe /I{...}': the
    installer again, with a wizard that says 'Resuming the Setup Wizard ... Click Install' (MobaXterm, 2026-12), and
    it does not wait. BugOS asks 'Remove ...?' itself first, like Windows does."""
    if not SLEUTEL.match(sleutel):
        return None
    if is_msi(sleutel):
        return [WINE, "msiexec", "/x", sleutel, "/qb"]
    return [WINE, "uninstaller", "--remove", sleutel]


def starters() -> list[Path]:
    """De starters die Wine in je startmenu zette (~/.local/share/applications/wine/...)."""
    map_ = data_map() / "applications" / "wine"
    return sorted(map_.rglob("*.desktop")) if map_.is_dir() else []


# Starters that are not the program itself: its uninstaller, its website, its manual.
GEEN_PROGRAMMA = re.compile(r"uninstall|deinstall|verwijder|website|web site|homepage|visit|help|readme|read me|"
                            r"manual|handleiding|licen[cs]e|documentation|changelog|release notes|support", re.I)


def _kaal(naam: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", naam.lower())


def starter_voor(naam: str) -> Path | None:
    """The start menu starter of an installed program (its name from 'Programs and Features'), or None: the one with
    the same name ('MobaXterm'), or else the longest name the program's name starts with ('Notepad++' for
    'Notepad++ (64-bit x64)'). Never its uninstaller or website. My apps uses it for the icon and to open it."""
    from bugos_desktop import lees_bureaublad
    doel = _kaal(naam)
    beste, lengte = None, 0
    for pad in starters():
        c = lees_bureaublad(pad)
        if c is None:
            continue
        sn = c["Desktop Entry"].get("Name", "").strip()
        kaal = _kaal(sn)
        if len(kaal) < 3 or GEEN_PROGRAMMA.search(sn):
            continue
        if kaal == doel:
            return pad
        if doel.startswith(kaal) and len(kaal) > lengte:
            beste, lengte = pad, len(kaal)
    return beste


def bureaublad_map() -> Path:
    """Your Desktop folder (xdg-user-dirs), where Wine puts an installer's desktop shortcut."""
    try:
        for regel in (Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs") \
                .read_text(encoding="utf-8", errors="replace").splitlines():
            if regel.startswith("XDG_DESKTOP_DIR="):
                waarde = regel.split("=", 1)[1].strip().strip('"')
                return Path(waarde.replace("$HOME", str(Path.home())))
    except OSError:
        pass
    return Path.home() / "Desktop"


def _lnk_van(starter: Path) -> Path | None:
    """The Windows shortcut (.lnk) a starter of Wine opens, as a path on this computer, when the starter belongs to
    BugOS's Windows folder and the shortcut is on the C: drive. Otherwise None (then we leave the starter alone).

    Wine writes: Exec=env "WINEPREFIX=/var/home/jij/.local/share/bugos/windows" wine "C:\\\\users\\\\...\\\\X.lnk"."""
    import shlex
    from bugos_desktop import lees_bureaublad
    c = lees_bureaublad(starter)
    if c is None:
        return None
    regel = c["Desktop Entry"].get("Exec", "").replace("\\\\", "\\")
    try:
        delen = shlex.split(regel)
    except ValueError:
        return None
    eigen = os.path.realpath(prefix())
    if not any(d.startswith("WINEPREFIX=") and os.path.realpath(d[len("WINEPREFIX="):]) == eigen for d in delen):
        return None
    lnk = next((d for d in delen if d.lower().endswith(".lnk")), "")
    if not re.match(r"^[Cc]:\\", lnk) or ".." in lnk.split("\\"):
        return None
    return prefix() / "drive_c" / Path(*lnk[3:].split("\\"))


def _bestaat(pad: Path) -> bool:
    """Does this file exist, also with other capitals (Windows does not care about them; a starter of Wine may say
    'Start Menu' where the folder is 'start menu')? Better a dead starter too many than a good one removed."""
    if pad.exists():
        return True
    basis = prefix() / "drive_c"
    try:
        delen = pad.relative_to(basis).parts
    except ValueError:
        return False
    huidig = basis
    for deel in delen:
        try:
            huidig = next(k for k in huidig.iterdir() if k.name.lower() == deel.lower())
        except (OSError, StopIteration):
            return False
    return True


def starters_opruimen() -> list[Path]:
    """After removing a program: the starters of Wine (start menu and desktop) whose shortcut is gone. Wine itself
    removes them only the next time Wine starts (winemenubuilder -r); until then the start menu shows a program
    that is no longer there. Only starters of BugOS's own Windows folder; empty folders in the start menu go too.
    Returns what was removed."""
    weg = []
    kandidaten = starters()
    try:
        kandidaten += sorted(bureaublad_map().glob("*.desktop"))
    except OSError:
        pass
    for starter in kandidaten:
        lnk = _lnk_van(starter)
        if lnk is not None and not _bestaat(lnk):
            try:
                starter.unlink()
                weg.append(starter)
            except OSError:
                pass
    wine_map = data_map() / "applications" / "wine"
    for map_ in sorted((m for m in wine_map.rglob("*") if m.is_dir()), key=lambda m: len(m.parts), reverse=True) \
            if wine_map.is_dir() else []:
        try:
            map_.rmdir()   # only when empty
        except OSError:
            pass
    return weg


def _wine_processen() -> set[int]:
    """The Windows programs running now (not the parts of Wine itself): Wine names its processes after the Windows
    path of the program ('C:\\Program Files\\X\\unins000.exe')."""
    systeem = {"services.exe", "winedevice.exe", "plugplay.exe", "svchost.exe", "explorer.exe", "rpcss.exe",
               "conhost.exe", "winemenubuilder.exe", "wineboot.exe", "start.exe", "lsass.exe", "rundll32.exe",
               "tabtip.exe", "uninstaller.exe"}
    uit = set()
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            if p.stat().st_uid != os.getuid():
                continue
            argv0 = (p / "cmdline").read_bytes().split(b"\0", 1)[0].decode(errors="replace")
        except OSError:
            continue
        naam = argv0.replace("\\", "/").rsplit("/", 1)[-1].lower()
        # Inno Setup runs its installer and uninstaller as a copy named '_iu14D2N.tmp' / 'is-XXXX.tmp'.
        if "\\" in argv0 and naam.endswith((".exe", ".tmp")) and naam not in systeem:
            uit.add(int(p.name))
    return uit


def verwijder(sleutel: str, wacht_s: float = 3600) -> bool:
    """Remove a Windows program and wait until it is really gone (blocks: call it in the background).

    An .msi: msiexec /x waits by itself. Another uninstaller (Inno, NSIS): 'wine uninstaller --remove' starts it and
    returns at once, and the uninstaller often starts a copy of itself. So wait while the program is still in the
    list and something of that uninstaller still runs (its questions are open), at most wacht_s seconds. Then the
    starters whose shortcut is gone leave the start menu. True when it is gone."""
    opdracht = verwijder_opdracht(sleutel)
    if opdracht is None:
        return False
    gelukt = _draai_en_wacht(sleutel, opdracht, wacht_s)
    starters_opruimen()
    return gelukt


def _has_mark(pid: int, mark: str) -> bool:
    try:
        return os.fsencode(mark) in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except OSError:
        return False


def _draai_en_wacht(sleutel: str, opdracht: list[str], wacht_s: float) -> bool:
    """Run an uninstall command and wait until the program is gone (see verwijder). True when it is gone."""
    # Another Windows program that you open meanwhile does not count. Wine gives a program the environment of the one
    # that started it, so this name is on everything the uninstaller starts. The list first: that starts Wine itself,
    # so the Windows services (an updater, for example) do not get the name.
    mark = f"BUGOS_UNINSTALL={sleutel}"
    programmas()
    try:
        # No pipe for its output: Wine's own parts keep that open for as long as any Windows program runs (see draai).
        subprocess.run(opdracht, env=omgeving() | {"BUGOS_UNINSTALL": sleutel}, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=wacht_s)
    except (OSError, subprocess.SubprocessError):
        pass
    if opdracht[1] != "msiexec":
        eind = time.monotonic() + wacht_s
        begin = time.monotonic()
        while time.monotonic() < eind and any(p["sleutel"] == sleutel for p in programmas()):
            # The first seconds the uninstaller may still be starting; after that, stop when nothing of it runs.
            if time.monotonic() - begin > 10 and not any(_has_mark(pid, mark) for pid in _wine_processen()):
                break
            time.sleep(2)
    return not any(p["sleutel"] == sleutel for p in programmas())


# ------------------------------------------------------------------------------- uninstall like Windows ---

def _reg_waarde(sectie: str, naam: str) -> str | None:
    """A string value from a registry section as Wine writes it ('"UninstallString"="\\"C:\\\\X\\\\unins000.exe\\""';
    str(2): for one with a %variable% in it), unescaped, or None. Without a name: the key's own value ('@=')."""
    m = re.search("^" + (f'"{re.escape(naam)}"' if naam else "@") + r'=(?:str\(2\):)?"((?:[^"\\]|\\.)*)"\s*$', sectie,
                  re.MULTILINE | re.IGNORECASE)
    return _unescape(m.group(1)) if m else None


def windows_opdracht(regel: str) -> list[str] | None:
    """A Windows command line ('"C:\\X\\unins000.exe" /x') as the program and its arguments, or None. Only double
    quotes group (that is all Windows uninstall strings use)."""
    regel = regel.strip()
    if regel.startswith('"'):
        eind = regel.find('"', 1)
        if eind < 0:
            return None
        exe, rest = regel[1:eind], regel[eind + 1:]
    else:
        m = re.match(r"(.+?\.exe)(\s.*)?$", regel, re.IGNORECASE)
        if m is None:
            return None
        exe, rest = m.group(1), m.group(2) or ""
    if not re.match(r"^[A-Za-z]:\\", exe):
        return None
    return [exe] + [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', rest)]


def unix_pad(windows_pad: str) -> Path | None:
    """A C:\\ path of the Windows folder as a path on this computer (any capitals), or None."""
    if not re.match(r"^[Cc]:\\", windows_pad) or ".." in windows_pad.split("\\"):
        return None
    huidig = prefix() / "drive_c"
    for deel in [d for d in windows_pad[3:].split("\\") if d]:
        try:
            huidig = next(k for k in huidig.iterdir() if k.name.lower() == deel.lower())
        except (OSError, StopIteration):
            return None
    return huidig


INNO_STIL = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def stil_verwijder_opdracht(sleutel: str) -> list[str] | None:
    """The command that removes this program without questions, or None (then its own uninstaller window):
      - QuietUninstallString, when the program has one;
      - a Windows Installer program: msiexec /x <key> /qn;
      - Inno Setup (key '..._is1', or an Inno uninstaller): its UninstallString with /VERYSILENT;
      - NSIS: its UninstallString with /S."""
    if not SLEUTEL.match(sleutel):
        return None
    if is_msi(sleutel):
        return [WINE, "msiexec", "/x", sleutel, "/qn", "/norestart"]
    sectie = _registry_sectie(sleutel)
    if sectie is None:
        return None
    stil = _reg_waarde(sectie, "QuietUninstallString")
    delen = windows_opdracht(stil) if stil else None
    if delen:
        return [WINE] + delen
    gewoon = _reg_waarde(sectie, "UninstallString")
    delen = windows_opdracht(gewoon) if gewoon else None
    if not delen or delen[0].lower().endswith("msiexec.exe"):
        return None
    if sleutel.lower().endswith("_is1"):
        return [WINE] + delen + INNO_STIL
    import bugos_wine_install
    exe = unix_pad(delen[0])
    soort = bugos_wine_install.installer_kind(exe) if exe is not None else "other"
    if soort == "inno":
        return [WINE] + delen + INNO_STIL
    if soort == "nsis":
        return [WINE] + delen + ["/S"]
    return None


def verwijder_stil(sleutel: str, wacht_s: float = 3600, eigen_venster=None) -> bool:
    """Remove a program like Windows does after one question: its own uninstaller without questions when the
    uninstaller type allows it; when that leaves the program in place, its uninstaller window after all (then
    eigen_venster() is called first, for a note in the window). Tidies the start menu. True when it is gone."""
    opdracht = stil_verwijder_opdracht(sleutel)
    if opdracht is not None:
        if _draai_en_wacht(sleutel, opdracht, min(wacht_s, 900)):
            starters_opruimen()
            return True
        log(f"unattended uninstall of {sleutel} left it in place: its own uninstaller")
    if eigen_venster is not None:
        eigen_venster()
    return verwijder(sleutel, wacht_s)


def log(tekst: str) -> None:
    """For the journal ('journalctl -t bugos-windows'): what went wrong stays out of the window."""
    try:
        subprocess.run(["logger", "-t", "bugos-windows", "--", tekst], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def wine_runs() -> bool:
    """Does Wine run in BugOS's Windows folder, if only its own parts? Then its registry files can be behind."""
    try:
        return subprocess.run(["wineserver", "-k0"], env=omgeving(), stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=5).returncode == 0   # (signal 0 only looks)
    except (OSError, subprocess.SubprocessError):
        return False


def programmas_snel() -> dict[str, str]:
    """{key: name} of 'Programs and Features' from the registry files, without starting Wine (a second at most). Wine
    writes those files now and then, so right after an install a program can be missing: for a first look only."""
    uit: dict[str, str] = {}
    for sleutel, tekst in _entries():
        naam = _reg_waarde(tekst, "DisplayName")
        if naam and not naam.startswith(VAN_WINE) \
                and not re.search(r'^"SystemComponent"=dword:0*1$', tekst, re.MULTILINE):
            uit[sleutel] = naam
    return uit


def sleutel_voor_starter(starter: Path) -> str | None:
    """The 'Programs and Features' key of the program a start menu starter belongs to: from what BugOS noted at the
    install (bugos_wine_install), else by its name ('Notepad++' for 'Notepad++ (64-bit x64)', 'Uninstall X' for
    X). None when unknown."""
    import bugos_wine_install
    sleutel = bugos_wine_install.key_for_starter(starter)
    if sleutel:
        return sleutel
    from bugos_desktop import lees_bureaublad
    c = lees_bureaublad(starter)
    if c is None:
        return None
    naam = _kaal(re.sub(r"^(uninstall|deinstall|verwijder(en)?)\s+", "", c["Desktop Entry"].get("Name", "").strip(),
                        flags=re.IGNORECASE))
    if len(naam) < 3:
        return None
    lijst = programmas_snel() or {p["sleutel"]: p["naam"] for p in programmas()}
    beste, lengte = None, 0
    for sleutel, programma in lijst.items():
        kaal = _kaal(programma)
        if kaal == naam:
            return sleutel
        if kaal.startswith(naam) and len(naam) > lengte:
            beste, lengte = sleutel, len(naam)
    return beste


# A file type (ProgID) in Wine's registry files: the key itself, or only one below it. And in the starter that Wine
# makes for it: between quotes, with a backslash before some characters (an older Wine only did the latter).
_FILE_TYPE = re.compile(r"^\[Software\\\\Classes\\\\((?:[^\\\]]|\\[^\\])+)", re.IGNORECASE | re.MULTILINE)
_OPENS = re.compile(r'/ProgIDOpen\s+(?:"((?:[^"\\]|\\.)*)"|((?:[^\s\\]|\\.)+))')


def associaties_opruimen(alles: bool = False) -> list[Path]:
    """Wine's file associations (applications/wine-extension-*.desktop and mime/packages/x-wine-extension-*.xml) of
    BugOS's Windows folder whose program is gone: Wine leaves them behind, and 'Open with' keeps offering a removed
    program. A file type's ProgID ('/ProgIDOpen Notepad++_file') that is no longer in the registry files means it is
    gone. The same for the links that a program opens (wine-protocol-discord.desktop: 'discord' is a file type there).
    alles=True: all of them (the Windows folder itself is gone). Returns what was removed."""
    from bugos_desktop import lees_bureaublad
    known: set[str] = set()
    for bestand in ("system.reg", "user.reg"):
        try:
            registry = (prefix() / bestand).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        known |= {_unescape(name).lower() for name in set(_FILE_TYPE.findall(registry))}
    if not alles and not known:
        return []   # no registry to check against: keep everything
    eigen = os.path.realpath(prefix())
    weg = []
    for starter in sorted((data_map() / "applications").glob("wine-*.desktop")):
        kind, _, soort = starter.stem.removeprefix("wine-").partition("-")
        if kind not in ("extension", "protocol"):
            continue
        c = lees_bureaublad(starter)
        regel = c["Desktop Entry"].get("Exec", "") if c is not None else ""
        if f"WINEPREFIX={eigen}" not in regel.replace('"', "") and f"WINEPREFIX={prefix()}" not in regel.replace('"', ""):
            continue
        m = _OPENS.search(regel.replace("\\\\", "\\"))
        opens = soort if kind == "protocol" else re.sub(r"\\(.)", r"\1", m.group(1) or m.group(2)) if m else None
        if not alles and (opens is None or opens.lower() in known):
            continue
        for pad in (starter, data_map() / "mime" / "packages" / f"x-wine-extension-{soort}.xml"):
            try:
                pad.unlink()
                weg.append(pad)
            except OSError:
                pass
    return weg


# What Wine notes of a file type that it made a starter for, and the command that opens a file type (ProgID).
_NOTE = re.compile(r"\[Software\\\\Wine\\\\FileOpenAssociations\\\\\.((?:[^\\\]]|\\[^\\])+)\]", re.IGNORECASE)
_COMMAND = re.compile(r"\[Software\\\\Classes\\\\((?:[^\\\]]|\\[^\\])+)\\\\shell\\\\open\\\\command\]", re.IGNORECASE)


def restore_file_types() -> list[str]:
    """Once per Windows folder: bring back the file types whose starter is gone, unless the program that opens them is
    gone too. Until 2026-12 an uninstall took those of all other programs with it (B254). Wine makes no starter again
    that it has a note of, so that note goes first. Call it while Wine runs. Returns their extensions."""
    done = prefix() / ".bugos-file-types"
    if done.exists():
        return []
    back = {ext: (_reg_waarde(note, "ProgID") or "").lower() for ext, note in _entries(_NOTE)
            if not (data_map() / "applications" / f"wine-extension-{ext}.desktop").exists()}
    if back:
        opens = {name.lower(): windows_opdracht(_reg_waarde(text, "") or "") for name, text in _entries(_COMMAND)}
        removed = {name for name, cmd in opens.items()
                   if cmd and cmd[0][:2].lower() == "c:" and unix_pad(cmd[0]) is None}
        back = sorted(ext for ext, name in back.items() if name not in removed)
    try:
        if back:
            reg = prefix() / "drive_c" / "bugos-file-types.reg"
            keys = [rf"[-HKEY_CURRENT_USER\Software\Wine\FileOpenAssociations\.{ext}]" for ext in back]
            reg.write_text("\r\n\r\n".join(["Windows Registry Editor Version 5.00", *keys]) + "\r\n", encoding="utf-16")
            draai(WINE, "regedit", "/S", rf"C:\{reg.name}")
            draai(WINE, "winemenubuilder.exe", "-a")
            reg.unlink()
            log(f"file types that were gone, made again: {', '.join(back)}")
        done.touch()
    except OSError as e:
        log(f"file types that are gone: {e}")
    return list(back)


def menus_bijwerken() -> None:
    """Let the desktop see removed starters and file types at once (as after an install by a package manager)."""
    for opdracht in (["update-desktop-database", "-q", str(data_map() / "applications")],
                     ["update-mime-database", str(data_map() / "mime")]):
        if shutil.which(opdracht[0]) and Path(opdracht[-1]).is_dir():
            try:
                subprocess.run(opdracht, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False)
            except (OSError, subprocess.SubprocessError):
                pass


def windows_map_weg() -> bool:
    """Delete the Windows folder (the C: drive) when no program is left in it, after an uninstall where you asked for
    that. Only BugOS's own folder, never a link. Its starters and file types go with it. True when it is gone."""
    from bugos_wine_install import user_programs
    p = prefix()
    standaard = (Path.home() / ".local" / "share" / "bugos").resolve()   # (/home is a link to /var/home here)
    if p.is_symlink() or not p.is_dir() or standaard not in p.resolve().parents or user_programs(str(p)):
        return False
    if shutil.which("wineserver"):   # Wine writes its registry files when it stops: then they are complete
        subprocess.run(["wineserver", "-k"], env=omgeving(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False)
    if programmas_snel():
        return False
    shutil.rmtree(p, ignore_errors=True)
    starters_opruimen()
    associaties_opruimen(alles=True)
    return not p.exists()


def verwijder_in_venster(sleutel: str) -> int:
    """'bugos-windows uninstall <key>': the one uninstall window, its question included (blocks until it is closed:
    call it in the background). 0 removed, 1 still there, 2 cancelled."""
    if not SLEUTEL.match(sleutel):
        return 1
    opdracht = os.environ.get("BUGOS_WINDOWS_CMD") or shutil.which("bugos-windows") or "/usr/bin/bugos-windows"
    try:
        return subprocess.run([opdracht, "uninstall", sleutel], stdin=subprocess.DEVNULL, check=False).returncode
    except OSError:
        return 1


def na_verwijderen(sleutel: str, associaties: bool = True) -> None:
    """After a program is gone: what came with its install (bugos_wine_install noted it) and Wine left behind: its
    start menu and desktop starters, and (associaties: only when Wine has stopped, so its registry files are
    complete) its file types. Then the menus see it at once."""
    import bugos_wine_install
    entry = bugos_wine_install.forget(sleutel) or {}
    # Its own starters go, also when its uninstaller left the shortcut behind; not one that another program's install
    # also made (a bundle that installed two programs).
    andere = {s for e in bugos_wine_install.records().values() if isinstance(e, dict) for s in e.get("starters", [])}
    for pad in entry.get("starters", []):
        if pad not in andere and _lnk_van(Path(pad)) is not None:
            Path(pad).unlink(missing_ok=True)
    starters_opruimen()
    if associaties:
        associaties_opruimen()
    menus_bijwerken()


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
    """De starter van één Microsoft 365-app (opnieuw) schrijven. OSError when that fails (a full disk): then the old
    one, or none, is still there."""
    p = _starter(app.sleutel)
    p.parent.mkdir(parents=True, exist_ok=True)
    schrijf_veilig(p, with_window_class(_starter_tekst(app), p))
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
        forget_startup(_starter(sleutel).name)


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
        if voor != with_window_class(_starter_tekst(app), p):
            _schrijf_starter(app)
            veranderd = True
    return veranderd


def office_uit() -> None:
    """Alle apps van Microsoft 365 uit het startmenu: ook die je los in de Winkel installeerde. 'Microsoft 365 uit'
    (Welkom, Windows-programma's) betekent: niets meer van Microsoft 365 in het startmenu."""
    for app in OFFICE:
        office_app_uit(app.sleutel)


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
