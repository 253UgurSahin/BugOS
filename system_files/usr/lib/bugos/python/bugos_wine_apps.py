"""BugOS: de lijsten van de pagina 'Windows-programma's' in de Winkel, en echte Windows-programma's die goed werken
met Wine, rechtstreeks van de maker gehaald en gecontroleerd.

Waarom dit bestaat: de eigenaar wilde op de pagina Windows-programma's 'een lijst met apps en een knop Installeren',
net als bij de andere apps in de Winkel. Daar staan nu twee lijsten (beide in windows-apps.json, lees()):
  - 'Gebruikte je dit op Windows?': een bekend Windows-programma en de app van Flathub die hetzelfde doet (Paint ->
    KolourPaint). Die installeert de Winkel zoals elke app (flatpak); daar is hier niets voor nodig;
  - een paar echte Windows-programma's die goed werken met Wine (Notepad++, 7-Zip, WinMerge). Die komen niet van
    Flathub, maar van de maker zelf: het project op GitHub waar de officiële website naar verwijst. Dat ophalen en
    controleren staat hier.

Hoe het ophalen werkt (Jip-en-Janneke):
  1. BugOS vraagt GitHub welke versie de nieuwste is (de 'release' van het project van de maker), nieuwste();
  2. kiest daaruit het installatieprogramma voor een 64-bits pc, op naam: een vast patroon per programma, kies();
  3. downloadt het over HTTPS naar ~/.cache/bugos/windows/, download();
  4. controleert de vingerafdruk (sha256) die GitHub bij elk bestand bewaart (het veld 'digest'). Is die er niet,
     of klopt hij niet, dan gooit BugOS het bestand weg en start er niets: nooit iets uitvoeren wat niet
     gecontroleerd is;
  5. pas dan start de Winkel bugos-exe met het installatieprogramma, net als wanneer je zelf op een .exe dubbelklikt
     (de Windows-map klaarzetten, de BugOS-kleuren, de meldingen als iets niet werkt: dat doet bugos-exe al).

Zonder venster en zonder Qt: de Winkel roept halen() aan in een werkdraad (op_achtergrond) en leest intussen de
voortgang uit een gewoon woordenboek ('stand'). tools/test_store_windows.py gaat alles na met een nep-internet: de
test vervangt urlopen hieronder door een eigen functie (daarom roept deze module altijd de naam 'urlopen' van deze
module aan, nooit urllib.request.urlopen zelf).

Privacy: GitHub ziet alleen dat 'BugOS' (de User-Agent, voor iedereen dezelfde) een openbaar bestand ophaalt. Geen
account, geen sleutel, niets over jou of je computer. Zonder account staat GitHub 60 vragen per uur per
internetaansluiting toe; één keer installeren is één vraag (plus de download zelf, die telt niet mee).
"""

from __future__ import annotations

import errno
import hashlib
import http.client
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import bugos_github_release as gh
from bugos_base import t


# ====================================================================== het bestand met de lijsten ===

def _standaard_pad() -> Path:
    """Waar windows-apps.json staat: bij de andere bestanden van BugOS (/usr/share/bugos).

    Gezocht vanuit de map van deze module (lib/bugos/python -> share/bugos). Op een echte BugOS is dat precies
    /usr/share/bugos/windows-apps.json; vanuit de repo (tests, foto's, de CI) is het het bestand in de repo, zodat
    die dezelfde lijst lezen als een echte BugOS zonder dat elke test het pad moet omzetten. Bestaat het daar niet
    (een losse kopie van deze module), dan de vaste plek."""
    try:
        eigen = Path(__file__).resolve().parents[3] / "share" / "bugos" / "windows-apps.json"
        if eigen.is_file():
            return eigen
    except (OSError, IndexError):
        pass
    return Path("/usr/share/bugos/windows-apps.json")


# Te vervangen in tests (lees() kijkt pas bij het lezen naar deze naam, niet bij het laden van de module).
WINDOWS_APPS = _standaard_pad()

# Een geldig Flathub-app-id. Precies dezelfde regel als bugos_apps.APP_ID (de test gaat na dat ze gelijk blijven).
# Hier een eigen kopie, omdat bugos_apps via bugos_ui Qt laadt en deze module zonder Qt moet kunnen (de werkdraad,
# de tests). Nooit met '-' vooraan: dan zou flatpak het als optie lezen.
APP_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")
# De korte naam van een Windows-programma in BugOS (ook het begin van de bestandsnaam in de cache): alleen kleine
# letters, cijfers en '-', zodat er nooit een '/' of '..' in een pad komt.
SLEUTEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
# 'eigenaar/project' op GitHub: alleen de tekens die GitHub zelf toestaat (dus nooit '/../' of een ander adres).
REPO = gh.REPO


def _tekst_ok(x) -> bool:
    """Een gewone, niet-lege tekst van redelijke lengte (een kapot bestand mag de pagina niet opblazen)."""
    return isinstance(x, str) and bool(x.strip()) and len(x) <= 400


def _regex_ok(x) -> bool:
    """Een reguliere expressie die Python kan lezen (een fout erin mag de Winkel niet laten vallen)."""
    if not isinstance(x, str) or not x or len(x) > 200:
        return False
    try:
        re.compile(x)
    except re.error:
        return False
    return True


def _goed_alternatief(a) -> bool:
    """Een regel van 'Gebruikte je dit op Windows?' met alles wat de Winkel nodig heeft, en een echt app-id."""
    return (isinstance(a, dict) and isinstance(a.get("id"), str) and APP_ID.match(a["id"]) is not None
            and all(_tekst_ok(a.get(k)) for k in ("windows", "naam", "nl", "en"))
            and (a.get("windows_en") is None or _tekst_ok(a.get("windows_en"))))


def _goed_programma(p) -> bool:
    """Een echt Windows-programma met een veilige sleutel, een GitHub-project en drie leesbare patronen."""
    return (isinstance(p, dict) and isinstance(p.get("sleutel"), str) and SLEUTEL.match(p["sleutel"]) is not None
            and isinstance(p.get("repo"), str) and REPO.match(p["repo"]) is not None
            and all(_tekst_ok(p.get(k)) for k in ("naam", "nl", "en"))
            and all(_regex_ok(p.get(k)) for k in ("bestand", "herken", "starter")))


def lees(pad: Path | None = None) -> dict:
    """De twee lijsten uit windows-apps.json: {'alternatieven': [...], 'wine': [...]}.

    Een kapot of ontbrekend bestand geeft twee lege lijsten, en een kapotte regel valt weg: de pagina toont dan
    minder, maar de Winkel opent altijd. Een id of sleutel die twee keer voorkomt, telt één keer (de eerste)."""
    leeg: dict = {"alternatieven": [], "wine": []}
    try:
        data = json.loads(Path(pad or WINDOWS_APPS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return leeg
    if not isinstance(data, dict):
        return leeg
    uit: dict = {"alternatieven": [], "wine": []}
    gezien: set[str] = set()
    for a in data.get("alternatieven") if isinstance(data.get("alternatieven"), list) else []:
        if _goed_alternatief(a) and a["id"].lower() not in gezien:
            gezien.add(a["id"].lower())
            uit["alternatieven"].append(a)
    gezien = set()
    for p in data.get("wine") if isinstance(data.get("wine"), list) else []:
        if _goed_programma(p) and p["sleutel"] not in gezien:
            gezien.add(p["sleutel"])
            uit["wine"].append(p)
    return uit


# ============================================================================ ophalen bij GitHub ===

# The GitHub API part (latest release, picking one asset, the sha256 digest) is shared with the Store's direct apps:
# bugos_github_release. What stays here is the Wine-specific part (the file name in the cache, the download).
API = gh.API
# Altijd dezelfde, algemene naam: GitHub wil een User-Agent, en zo zegt hij niets over jou of je computer.
KOPPEN = {"User-Agent": gh.HEADERS["User-Agent"]}
TIJD = 30                         # seconden zonder antwoord voordat BugOS het opgeeft (per stap, niet in totaal)
BLOK = 64 * 1024                  # zo veel per keer lezen en controleren
MAX_ANTWOORD = gh.MAX_ANSWER     # de beschrijving van een versie (JSON) is nooit groter (Notepad++: 45 kB)
MAX_GROOTTE = 300 * 1024 * 1024   # een installatieprogramma groter dan dit: geweigerd (WinMerge: 18 MB)

# Voor de Winkel, na het starten van het installatieprogramma (zie Winkel.wine_wacht_op): zo vaak kijken of er een
# starter in het startmenu bijkwam (alleen bestanden bekijken, geen Wine starten), en zo lang. Na de eerste nieuwe
# starter de lijst van Wine nog één keer opnieuw, zo veel seconden later (het installatieprogramma schrijft zijn naam
# voor 'Programma's en onderdelen' soms pas na de snelkoppeling). En hoe dan ook elke HERLAAD_S seconden de lijst
# van Wine: een installatieprogramma waarbij je 'snelkoppeling maken' uitzette, maakt geen starter. Te vervangen in
# tests.
KIJK_MS = 4000
WACHT_S = 30 * 60
OPNIEUW_S = 20
HERLAAD_S = 120


class WineFout(Exception):
    """Ophalen lukte niet. code zegt wat er misging (zie melding() voor de woorden), minuten hoe lang je moet
    wachten als GitHub even niets meer toestaat (alleen bij 'te_vaak')."""

    def __init__(self, code: str, minuten: int = 0):
        super().__init__(code)
        self.code = code
        self.minuten = minuten

    def tekst(self, naam: str) -> str:
        return melding(self.code, naam, self.minuten)


def melding(code: str, naam: str, minuten: int = 0) -> str:
    """Wat de Winkel zegt als het ophalen niet lukt: in gewone woorden, met wat je nu kunt doen. naam is de naam van
    het programma (Notepad++); een merknaam, die blijft in elke taal hetzelfde."""
    if code == "geen_internet":
        return t("{} downloaden lukte niet: er is geen verbinding met internet. Kijk of je verbonden bent en "
                 "probeer het nog eens.",
                 "Downloading {} did not work: there is no internet connection. Check that you are connected and "
                 "try again.").format(naam)
    if code == "verbinding":
        return t("De verbinding viel weg tijdens het downloaden van {}. Probeer het nog eens.",
                 "The connection dropped while downloading {}. Please try again.").format(naam)
    if code == "te_vaak":
        # GitHub telt per uur per internetaansluiting (zonder account 60 vragen). Een minuut is enkelvoud.
        if minuten <= 1:
            return t("GitHub, waar {} vandaan komt, laat even niets meer downloaden: er is vanaf deze verbinding te "
                     "vaak gevraagd. Probeer het over een minuut nog eens.",
                     "GitHub, where {} comes from, does not allow downloads for a while: this connection asked too "
                     "often. Try again in a minute.").format(naam)
        return t("GitHub, waar {} vandaan komt, laat even niets meer downloaden: er is vanaf deze verbinding te vaak "
                 "gevraagd. Probeer het over {} minuten nog eens.",
                 "GitHub, where {} comes from, does not allow downloads for a while: this connection asked too "
                 "often. Try again in {} minutes.").format(naam, minuten)
    if code in ("github", "niet_gevonden"):
        return t("GitHub, waar {} vandaan komt, gaf geen goed antwoord. Probeer het later nog eens.",
                 "GitHub, where {} comes from, did not give a proper answer. Please try again later.").format(naam)
    if code == "geen_bestand":
        return t("Bij de nieuwste versie van {} staat geen installatieprogramma dat BugOS kent. Probeer het later "
                 "nog eens.",
                 "The newest version of {} has no installer that BugOS knows. Please try again later.").format(naam)
    if code == "geen_controle":
        return t("BugOS kan niet controleren of het installatieprogramma van {} echt is: er staat geen vingerafdruk "
                 "(sha256) bij. Daarom installeert BugOS het niet.",
                 "BugOS cannot check whether the installer of {} is genuine: it has no fingerprint (sha256). So "
                 "BugOS does not install it.").format(naam)
    if code == "klopt_niet":
        return t("Het gedownloade installatieprogramma van {} klopt niet: het is onderweg veranderd of beschadigd. "
                 "BugOS heeft het weggegooid en niets gestart. Probeer het later nog eens.",
                 "The downloaded installer of {} is not right: it was changed or damaged on the way. BugOS deleted "
                 "it and started nothing. Please try again later.").format(naam)
    if code == "onveilig":
        return t("BugOS downloadt {} alleen over een beveiligde verbinding (HTTPS), en die was er niet. Er is niets "
                 "gestart.",
                 "BugOS only downloads {} over a secure connection (HTTPS), and there was none. Nothing was "
                 "started.").format(naam)
    if code == "vol":
        return t("{} downloaden lukte niet: je computer is vol. Maak eerst ruimte (bijv. de prullenbak leegmaken in "
                 "Bestanden) en probeer het dan opnieuw.",
                 "Downloading {} did not work: your computer is full. Make room first (for example empty the trash "
                 "in Files) and try again.").format(naam)
    if code == "opslaan":
        return t("Het installatieprogramma van {} opslaan lukte niet. Probeer het nog eens.",
                 "Saving the installer of {} did not work. Please try again.").format(naam)
    if code == "geen_wine":
        # Precies de zin van bugos-exe: zelfde situatie, zelfde woorden.
        return t("Windows-programma's openen is nog niet klaar op deze computer.",
                 "Opening Windows programs is not set up on this computer yet.")
    return t("{} downloaden lukte niet. Probeer het nog eens.",
             "Downloading {} did not work. Please try again.").format(naam)


def _minuten(koppen) -> int:
    """Hoe lang wachten na 'te vaak gevraagd', in minuten (1 tot 60): see bugos_github_release.retry_minutes."""
    return gh.retry_minutes(koppen)


# ReleaseError code (bugos_github_release) -> WineFout code (melding() has the words).
_CODES = {"offline": "geen_internet", "rate_limited": "te_vaak", "not_found": "niet_gevonden",
          "bad_answer": "github", "no_asset": "geen_bestand", "no_digest": "geen_controle"}


def _van_release(e: gh.ReleaseError) -> WineFout:
    return WineFout(_CODES.get(e.code, "github"), e.minutes)


def _http_fout(e: HTTPError) -> WineFout:
    """Een antwoord van GitHub met een foutcode als WineFout. 403 is alleen 'te vaak' als GitHub dat ook zegt
    (X-RateLimit-Remaining 0, of Retry-After); een andere 403 is gewoon een fout antwoord."""
    return _van_release(gh.error_of(e))


def sha256_van(digest) -> str:
    """De vingerafdruk uit GitHub's veld 'digest' ('sha256:<64 tekens>') als 64 kleine letters en cijfers.

    Geen digest (oudere bestanden, van voor medio 2025, hebben er geen), een andere soort (sha512) of iets
    onleesbaars: WineFout('geen_controle'). Dan start er niets: wat BugOS niet kan controleren, voert het niet uit."""
    sha = gh.sha256_of(digest)
    if sha is None:
        raise WineFout("geen_controle")
    return sha


def schone_versie(tag) -> str:
    """Het versienummer uit tag_name ('v8.9.9.1' -> '8.9.9.1') zoals het in een bestandsnaam mag: alleen letters,
    cijfers, '.' en '_' (geen '-': dat scheidt de delen van de naam, zie opruimen), hoogstens 40 tekens."""
    v = tag.strip() if isinstance(tag, str) else ""
    if len(v) > 1 and v[0] in "vV" and v[1] in "0123456789":
        v = v[1:]
    v = re.sub(r"[^0-9A-Za-z._]+", "_", v).strip("._")[:40]
    return v or "nieuw"


def bestandsnaam(programma: dict, versie: str, ext: str = ".exe") -> str:
    """De naam van het installatieprogramma in de cache: '<sleutel>-<versie>-setup.exe' (notepad-plus-plus-8.9.9.1-
    setup.exe).

    Waarom niet de naam van de maker (npp.8.9.9.1.Installer.x64.exe, 7z2606-x64.exe)? bugos-exe kijkt eerst naar de
    bestandsnaam: lijkt die op een programma waarvoor BugOS een eigen app heeft (alternatives.txt: 'npp.' en
    'notepad++' -> KWrite, '7z' -> Ark), dan vraagt hij 'BugOS heeft al KWrite. Wil je dat openen?'. Hier koos je
    net zelf voor de echte Windows-versie; die vraag zou dan alleen in de weg zitten. Deze namen lijken nergens op
    (tools/test_store_windows.py gaat dat na tegen alternatives.txt). En met 'setup' in de naam herkent bugos-exe
    het als installatieprogramma: stop je het meteen (Annuleren), dan zegt hij niet 'werkt niet op BugOS'."""
    return f"{programma['sleutel']}-{versie}-setup{ext}"


def kies(release: dict, programma: dict) -> dict:
    """Uit de beschrijving van de nieuwste versie: het installatieprogramma voor een 64-bits pc.

    Precies één bestand moet bij het patroon passen ('bestand' in windows-apps.json). Geen of meer dan één: dan
    weet BugOS niet zeker welke de goede is, en liever niets dan het verkeerde (een versie voor ARM, een .sig).
    Het adres moet bij het project van de maker op GitHub horen (nooit een ander adres uit het antwoord), en er
    moet een sha256-vingerafdruk bij staan. Geeft {'versie', 'origineel', 'bestand', 'adres', 'grootte', 'sha256'}."""
    patroon = programma.get("bestand")
    if not isinstance(patroon, str) or not isinstance(programma.get("repo"), str):
        raise WineFout("geen_bestand")
    try:
        # Only what bugos-exe can open (.exe, .msi).
        bestand = gh.pick(release, programma["repo"], patroon, MAX_GROOTTE, extensions=(".exe", ".msi"))
    except gh.ReleaseError as e:
        raise _van_release(e) from None
    ext = os.path.splitext(bestand["name"])[1].lower()
    versie = schone_versie(release.get("tag_name"))
    return {"versie": versie, "origineel": bestand["name"], "bestand": bestandsnaam(programma, versie, ext),
            "adres": bestand["url"], "grootte": bestand["size"], "sha256": bestand["sha256"]}


def nieuwste(programma: dict) -> dict:
    """Vraag GitHub naar de nieuwste versie van dit programma en kies het installatieprogramma (zie kies()).

    Eén vraag aan api.github.com, zonder account. Geen internet: WineFout('geen_internet'); te vaak gevraagd:
    'te_vaak' (met hoe lang wachten); een ander fout antwoord: 'github' of 'niet_gevonden'."""
    repo = programma.get("repo", "")
    if not isinstance(repo, str) or not REPO.match(repo):
        raise WineFout("geen_bestand")
    try:
        # urlopen as this module's name: tools/test_store_windows.py replaces it with a fake internet.
        release = gh.latest(repo, opener=urlopen, timeout=TIJD)
    except gh.ReleaseError as e:
        raise _van_release(e) from None
    return kies(release, programma)


# =========================================================================== downloaden en controleren ===

def cache_map() -> Path:
    """Waar de installatieprogramma's komen: ~/.cache/bugos/windows (je eigen cache; mag altijd weg)."""
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "bugos" / "windows"


def sha256_bestand(pad: Path) -> str:
    """De sha256-vingerafdruk van een bestand op de computer (in stukjes, dus ook een groot bestand kost weinig
    geheugen)."""
    h = hashlib.sha256()
    with open(pad, "rb") as f:
        for blok in iter(lambda: f.read(BLOK), b""):
            h.update(blok)
    return h.hexdigest()


def _weg(pad: Path) -> None:
    """Een (half) bestand weggooien; lukt dat niet, dan is er niets aan te doen (het staat in je cache)."""
    try:
        pad.unlink(missing_ok=True)
    except OSError:
        pass


def _schijf_fout(e: OSError) -> WineFout:
    """Een fout van de schijf: vol (ook een volle quota) of iets anders bij het opslaan."""
    return WineFout("vol" if e.errno in (errno.ENOSPC, errno.EDQUOT) else "opslaan")


def download(info: dict, map_: Path, voortgang=None, stop=None) -> Path:
    """Download het installatieprogramma (info uit kies()) naar map_ en controleer de vingerafdruk.

    Eerst naar '<naam>.part'; pas als alle bytes binnen zijn en de sha256 precies klopt, krijgt het bestand zijn
    echte naam. Gaat er iets mis (de verbinding valt weg, meer of minder bytes dan GitHub zei, een andere
    vingerafdruk, je stopt de Winkel), dan gaat het halve bestand weg en volgt een WineFout. Zo staat er in de cache
    nooit een bestand met een 'echte' naam dat niet gecontroleerd is.
    Stond hetzelfde bestand er al (je probeert het opnieuw, bijv. na Annuleren in het installatieprogramma) en klopt
    het nog precies, dan wordt het niet opnieuw gedownload.
    voortgang(gedaan, totaal): na elk stukje (in de werkdraad: alleen getallen opslaan, geen venster aanraken).
    stop: iets met is_set() (een threading.Event); is het gezet, dan stopt het downloaden (de Winkel sluit)."""
    try:
        map_.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise _schijf_fout(e) from None
    doel = map_ / info["bestand"]
    deel = map_ / (info["bestand"] + ".part")
    if doel.is_file():
        try:
            if sha256_bestand(doel) == info["sha256"]:
                if voortgang is not None:
                    voortgang(info["grootte"], info["grootte"])
                return doel
        except OSError:
            pass
        _weg(doel)   # veranderd of kapot: weg, en opnieuw downloaden
    verzoek = Request(info["adres"], headers={**KOPPEN, "Accept": "application/octet-stream"})
    try:
        antwoord = urlopen(verzoek, timeout=TIJD)
    except HTTPError as e:
        raise _http_fout(e) from None
    except (OSError, http.client.HTTPException):
        raise WineFout("geen_internet") from None
    h = hashlib.sha256()
    gedaan = 0
    try:
        with antwoord:
            # GitHub stuurt de download door naar zijn eigen opslag. Ook daarna alleen HTTPS: urllib volgt ook een
            # doorverwijzing naar http://, en dat weigeren we hier (de vingerafdruk zou het wel vangen, maar wat niet
            # beveiligd binnenkomt, schrijven we niet eens weg).
            if not str(antwoord.geturl() or "").startswith("https://"):
                raise WineFout("onveilig")
            with open(deel, "wb") as f:
                while True:
                    if stop is not None and stop.is_set():
                        raise WineFout("gestopt")
                    try:
                        blok = antwoord.read(BLOK)
                    except (OSError, http.client.HTTPException):
                        raise WineFout("verbinding") from None
                    if not blok:
                        break
                    gedaan += len(blok)
                    if gedaan > info["grootte"]:
                        # Meer dan GitHub zei: dit is niet het bestand dat we verwachtten (en het zou eindeloos kunnen
                        # doorgaan). Niet verder lezen.
                        raise WineFout("klopt_niet")
                    h.update(blok)
                    try:
                        f.write(blok)
                    except OSError as e:
                        raise _schijf_fout(e) from None
                    if voortgang is not None:
                        voortgang(gedaan, info["grootte"])
    except WineFout:
        _weg(deel)
        raise
    except OSError as e:   # het .part-bestand maken lukte niet
        _weg(deel)
        raise _schijf_fout(e) from None
    if gedaan < info["grootte"]:
        _weg(deel)   # de verbinding hield eerder op dan GitHub zei
        raise WineFout("verbinding")
    if h.hexdigest() != info["sha256"]:
        _weg(deel)   # nooit iets uitvoeren wat niet klopt: weg ermee
        raise WineFout("klopt_niet")
    try:
        os.replace(deel, doel)
    except OSError as e:
        _weg(deel)
        raise _schijf_fout(e) from None
    return doel


def opruimen(programma: dict, houden: Path, map_: Path) -> None:
    """Oude versies van dit programma (en halve downloads) uit de cache, behalve 'houden' (de nieuwe). Zo groeit
    ~/.cache/bugos/windows niet met elke versie. Alleen namen die precies zo gemaakt zijn als bestandsnaam() ze
    maakt: van een ander programma of een ander bestand blijft alles staan (de versie bevat nooit een '-', dus
    'notepad-' past nooit op 'notepad-plus-plus-...')."""
    patroon = re.compile(re.escape(programma["sleutel"]) + r"-[0-9A-Za-z._]+-setup\.(exe|msi)(\.part)?")
    try:
        lijst = list(map_.iterdir())
    except OSError:
        return
    for p in lijst:
        if p != houden and patroon.fullmatch(p.name) and p.is_file():
            _weg(p)


def halen(programma: dict, stand: dict | None = None, stop=None, map_: Path | None = None) -> Path:
    """Alles in één keer, voor de werkdraad van de Winkel: de nieuwste versie opzoeken, downloaden, controleren en
    oude versies opruimen. Geeft het pad van het gecontroleerde installatieprogramma; anders een WineFout.

    stand: een gewoon woordenboek dat de Winkel intussen leest om te laten zien hoe ver het is: 'fase' (zoeken,
    downloaden, controleren, klaar), 'gedaan' en 'totaal' (bytes). Alleen getallen en woorden erin schrijven: de
    werkdraad mag het venster niet aanraken."""
    stand = {} if stand is None else stand
    stand.update(fase="zoeken", gedaan=0, totaal=0)
    info = nieuwste(programma)
    stand.update(fase="downloaden", totaal=info["grootte"], versie=info["versie"])

    def voortgang(gedaan: int, totaal: int) -> None:
        stand["gedaan"] = gedaan
        if gedaan >= totaal:
            stand["fase"] = "controleren"   # de laatste stap: de vingerafdruk vergelijken

    map_ = map_ or cache_map()
    pad = download(info, map_, voortgang, stop)
    opruimen(programma, pad, map_)
    stand["fase"] = "klaar"
    return pad


# ============================================================= staat het erop, en hoe open je het ===

def wine_er() -> bool:
    """Kan deze computer Windows-programma's openen (is Wine er)? Zonder Wine eerst niets downloaden."""
    import bugos_windows
    return bugos_windows.is_er()


def herken(programma: dict, namen) -> str | None:
    """De naam uit 'Programma's en onderdelen' (wine uninstaller --list, via bugos_windows.programmas()) die bij dit
    programma hoort, of None. Op naam ('herken': '^Notepad\\+\\+' past op 'Notepad++ (64-bit x64)'), hoofdletters
    tellen niet. Zo ziet de Winkel ook een programma dat je zelf met een .exe installeerde."""
    try:
        patroon = re.compile(programma["herken"], re.IGNORECASE)
    except (KeyError, TypeError, re.error):
        return None
    return next((n for n in namen if isinstance(n, str) and patroon.search(n)), None)


def _naam_van_starter(pad: Path) -> str:
    """De naam die Wine in een starter schreef (Name=), of anders de bestandsnaam zonder .desktop."""
    from bugos_desktop import lees_bureaublad
    c = lees_bureaublad(pad)
    if c is not None:
        naam = c["Desktop Entry"].get("Name", "").strip()
        if naam:
            return naam
    return pad.stem


def alle_starters() -> dict:
    """Elke starter die Wine in je startmenu zette (~/.local/share/applications/wine/...), met wanneer hij
    geschreven is: {pad: tijd}. Alleen bestanden bekijken: dit start geen Wine, dus het mag vaak (de Winkel kijkt zo
    of het installatieprogramma klaar is) en in het venster zelf."""
    import bugos_windows
    try:
        lijst = bugos_windows.starters()
    except OSError:
        return {}
    uit: dict = {}
    for pad in lijst:
        try:
            uit[pad] = pad.stat().st_mtime
        except OSError:
            continue
    return uit


def starters(programma: dict) -> dict:
    """De starters van dit ene programma (de naam past bij 'starter' in windows-apps.json), zoals alle_starters()."""
    try:
        patroon = re.compile(programma["starter"], re.IGNORECASE)
    except (KeyError, TypeError, re.error):
        return {}
    return {pad: tijd for pad, tijd in alle_starters().items() if patroon.search(_naam_van_starter(pad))}


def starter(programma: dict) -> Path | None:
    """De starter om dit programma te openen (zoals vanuit het startmenu), of None als er geen is."""
    gevonden = starters(programma)
    return min(gevonden) if gevonden else None


def nieuwe_starter(voor: dict) -> bool:
    """Is er sinds 'voor' (een uitkomst van alle_starters()) een starter bijgekomen of opnieuw geschreven?

    Bewust elke starter, niet alleen een met de naam van het programma: zo hangt het zien dat het installeren klaar
    is niet af van hoe de maker zijn snelkoppeling precies noemt (alleen 'Openen' kijkt naar die naam, en valt
    anders terug op het venster met je Windows-programma's). Opnieuw geschreven telt ook: na verwijderen kan er een
    oude starter blijven staan, en die schrijft Wine bij het opnieuw installeren gewoon over."""
    return any(pad not in voor or voor[pad] != tijd for pad, tijd in alle_starters().items())
