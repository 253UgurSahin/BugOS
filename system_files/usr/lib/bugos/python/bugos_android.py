"""BugOS Android-apps (Waydroid): de logica, zonder venster (tools/test_android.py kan het zo nagaan).

Waydroid draait een echt Android (LineageOS 20, zonder Google) in een container; elke app komt in een eigen venster
en in het startmenu (Waydroid maakt zelf ~/.local/share/applications/waydroid.<pakket>.desktop). BugOS zet het klaar
met één knop (bugos-android-root via pkexec: één keer je wachtwoord), installeert apps uit een vaste lijst van F-Droid
(bugos_fdroid), en een .apk met dubbelklik.
Namen en uitvoer van waydroid nagekeken in de broncode van Waydroid 1.6.3 (tools/helpers/arguments.py,
actions/status.py, actions/initializer.py, actions/app_manager.py, helpers/http.py, services/user_manager.py).

Wat hier staat, gebruiken de Winkel (pagina Android-apps) en het venster Android-apps (bugos-android) allebei:
  - de stand (is_er, is_klaar, status_snel, status) en Android starten en stoppen;
  - het slot (Slot, bezig): nooit twee keer tegelijk klaarzetten, dus nooit twee keer om je wachtwoord vragen;
  - Voortgang: hoe ver het klaarzetten is, uit wat Waydroid schrijft (voor de voortgangsbalk), en de meldingen;
  - installeren en verwijderen, met een echte controle: waydroid zegt 'gelukt' (code 0), ook als Android de app
    weigerde of niet verwijderde (app_manager.py negeert de uitkomst). We kijken zelf of de app er is of weg is;
  - welke Android-apps er zijn: de starters waydroid.<pakket>.desktop (dan hoeft Android niet te draaien).

Eerlijk over de grens: Google Play zit er niet in (dat mag BugOS niet meeleveren), dus apps die Google nodig hebben
(sommige bank-apps) werken niet; en apps die alleen voor telefoonprocessors (ARM) gemaakt zijn, werken niet op een
gewone pc.
"""

from __future__ import annotations

import errno
import fcntl
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

WAYDROID = os.environ.get("BUGOS_WAYDROID", "/usr/bin/waydroid")
DATA = Path(os.environ.get("BUGOS_WAYDROID_DATA", "/var/lib/waydroid"))
ROOT_HULP = "/usr/libexec/bugos-android-root"
# Het slot van bugos-android-root (zie daar): zolang het hulpje als beheerder klaarzet of verwijdert, is dit bestand
# op slot. Iedereen mag het lezen, dus ook de Winkel ziet dat er iets loopt, ook als het venster dat het startte
# allang dicht is. (Anders: alleen voor de test.)
ROOT_SLOT = os.environ.get("BUGOS_ANDROID_ROOT_SLOT", "/run/bugos-android-root.lock")
FDROID_PAKKET = "org.fdroid.fdroid"
# Een Android-pakketnaam (com.voorbeeld.app): alleen zo'n naam gaat naar waydroid app launch/remove.
PAKKET = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
# Hoe lang we na 'waydroid app install' of 'app remove' kijken of de app er echt is of echt weg is. Android doet een
# grote app (100 MB) in een paar seconden; een minuut is ruim. (Anders: alleen voor de test.)
WACHT_S = float(os.environ.get("BUGOS_ANDROID_WACHT_S", "60"))


def draai(*cmd: str, timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


# ================================================================================================== de stand ===

def is_er() -> bool:
    return os.access(WAYDROID, os.X_OK)


def is_klaar() -> bool:
    """Zoals Waydroid zelf (initializer.is_initialized): de configuratie en het Android-systeem staan er.
    Twee keer stat: snel genoeg om in een venster te vragen (geen waydroid nodig). De bestanden zijn voor iedereen
    leesbaar (Waydroid zet umask 022), dus dit werkt ook zonder beheerder."""
    return (DATA / "waydroid.cfg").is_file() and (DATA / "rootfs").is_dir()


def draait() -> bool:
    """waydroid status schrijft 'Session:\tRUNNING' of 'Session:\tSTOPPED'. Duurt een halve seconde (D-Bus): niet in
    een venster zelf vragen, maar op de achtergrond."""
    code, uit = draai(WAYDROID, "status", timeout=15)
    for regel in uit.splitlines():
        sleutel, _, waarde = regel.partition(":")
        if sleutel.strip() == "Session":
            return code == 0 and waarde.strip() == "RUNNING"
    return False


def status_snel() -> str:
    """geen (Waydroid ontbreekt), niet-klaar of klaar. Zonder waydroid te starten: alleen kijken naar bestanden."""
    if not is_er():
        return "geen"
    return "klaar" if is_klaar() else "niet-klaar"


def status() -> str:
    """geen (Waydroid ontbreekt), niet-klaar, uit (klaar, Android draait niet) of aan."""
    snel = status_snel()
    if snel != "klaar":
        return snel
    return "aan" if draait() else "uit"


def start(wacht_s: float = 120, stap_s: float = 1.0) -> bool:
    """Android starten (waydroid session start, los) en wachten tot het draait."""
    if draait():
        return True
    try:
        subprocess.Popen([WAYDROID, "session", "start"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        return False
    eind = time.monotonic() + wacht_s
    while time.monotonic() < eind:
        if draait():
            return True
        time.sleep(stap_s)
    return False


def stop() -> bool:
    return draai(WAYDROID, "session", "stop", timeout=30)[0] == 0


# ================================================================================================= het slot ===
# Waarom een slot: elke klik op 'Android klaarzetten' start een nieuw proces, en pkexec vraagt voor elk nieuw proces
# opnieuw om je wachtwoord (polkit onthoudt het alleen voor hetzelfde proces). Tijdens het downloaden (een kwartier)
# is Android nog niet klaar, dus een tweede venster bood de knop opnieuw aan: weer je wachtwoord, en twee keer
# 'waydroid init' tegelijk (dat eindigt met een kapotte download). Nu houdt bugos-android klaarzetten dit slot vast
# zolang het loopt, en het hulpje als beheerder zijn eigen slot (ROOT_SLOT). bezig() kijkt naar allebei.

def slot_pad() -> Path:
    """Het slot van deze gebruiker. In XDG_RUNTIME_DIR (alleen van jou, en weg na uitloggen), anders in je cache."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime and os.path.isdir(runtime):
        return Path(runtime) / "bugos-android.lock"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "bugos" / "android.lock"


class Slot:
    """Het slot van klaarzetten en verwijderen, voor deze gebruiker (fcntl.flock):

        with Slot() as gelukt:
            if not gelukt:
                ...   # er loopt al een klaarzetten (een ander venster, de terminal)

    Een flock hoort bij het open bestand: stopt het proces (ook hard), dan gaat het slot vanzelf open. Nooit een
    achtergebleven slot dat Android voor altijd blokkeert."""

    def __init__(self, pad: Path | None = None):
        self.pad = pad or slot_pad()
        self.fd: int | None = None

    def __enter__(self) -> bool:
        try:
            self.pad.parent.mkdir(parents=True, exist_ok=True)
            self.fd = os.open(self.pad, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        except OSError:
            # Geen slot mogelijk (rare rechten): dan zonder. Liever dat dan nooit meer kunnen klaarzetten.
            return True
        # Een paar keer proberen: bezig() pakt het slot heel even (om te kijken), en dat mag nooit 'al bezig' geven.
        for _ in range(5):
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                time.sleep(0.1)
            except OSError:
                return True
        os.close(self.fd)
        self.fd = None
        return False

    def __exit__(self, *_fout) -> bool:
        if self.fd is not None:
            os.close(self.fd)   # dicht = het slot gaat open
            self.fd = None
        return False


def _bezet(pad: Path | str) -> bool:
    """Heeft iemand dit slot? Even kijken met een gedeeld slot (LOCK_SH), meteen weer los. Alleen lezen: het slot van
    het hulpje is van root (0644). Bestaat het bestand niet, dan loopt er niets."""
    try:
        fd = os.open(pad, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def root_bezig() -> bool:
    """Is het hulpje (als beheerder) nu Android aan het klaarzetten of verwijderen?"""
    return _bezet(ROOT_SLOT)


def bezig() -> bool:
    """Wordt Android nu ergens klaargezet of verwijderd: een ander venster, de terminal, of het hulpje dat doorloopt
    nadat het venster dat het startte al dicht is? Kijkt alleen (een paar microseconden), wacht nergens op."""
    return _bezet(slot_pad()) or root_bezig()


# ============================================================================================== voortgang ===
# Wat de balk laat zien, van 0 tot 100 voor het hele klaarzetten. De downloads zijn het grootste stuk: Android zelf
# (deel 1, ongeveer 847 MB) en het deel voor de pc (deel 2, 'vendor', ongeveer 190 MB). De rest is kort.
_BEREIK = {
    ("voorbereiden", 0): (1, 2),
    ("downloaden", 1): (2, 74), ("controleren", 1): (74, 77), ("uitpakken", 1): (77, 81),
    ("downloaden", 2): (81, 94), ("controleren", 2): (94, 95), ("uitpakken", 2): (95, 97),
    ("instellen", 0): (97, 99),
}
_TIJD = re.compile(r"\[\d{1,2}:\d{2}:\d{2}\]\s*(.*)$")
_DOWNLOAD = re.compile(r"\[Downloading\]\s+([\d.]+)\s*MB/([\d.]+)\s*MB(?:\s+([\d.]+)\s*(MB|kB)/s)?")


class Voortgang:
    """Hoe ver het klaarzetten is, uit wat 'bugos-android klaarzetten' schrijft (het hulpje, en daarin Waydroid).
    Geef alles wat binnenkomt aan voeg(), ook halve regels: een stuk wordt pas echt gelezen als het af is (na een
    \\r of \\n). Daarna lees je:

        stap     'toestemming' (nog niets: wacht op je wachtwoord), 'voorbereiden', 'downloaden', 'controleren',
                 'uitpakken', 'instellen', 'klaar', 'mislukt' of 'elders' (er liep al een klaarzetten)
        deel     1 (Android zelf) of 2 (het deel voor de pc); 0 als het niet speelt
        mb       (nu, totaal) in MB tijdens het downloaden, anders None
        rest_s   hoe lang dit deel nog ongeveer downloadt (seconden), of None
        procent  0-100 voor de hele balk (beide downloads samen; gaat nooit terug)
        fout     de laatste foutregel van Waydroid ('Failed to get system OTA channel: ...'), of ''
        reden    wat het hulpje of bugos-android zei bij een mislukking ('NIET-KLAAR <reden>', 'hulp-ontbreekt')
        laatste  de laatste regel tekst (voor pkexec: zijn eigen foutmelding)

    De regels, nagekeken in de broncode van Waydroid 1.6.3:
        [12:00:01] Downloading https://.../lineage-20.0-...-system.zip/download      (helpers/http.py, logging)
        \\r[Downloading]  382.12 MB/847.45 MB      5.21 MB/s(approx.)                  (http.py:90, zonder \\n)
        [12:05:00] Validating system image | Extracting to /var/lib/waydroid/images  (helpers/images.py)
        [12:05:00] ERROR: ...                                                         (tools/__init__.py)
    Let op: na de laatste downloadregel komt de volgende logregel zonder \\r of \\n ervoor ('... (approx.) [12:05:00]
    Validating system image'). Daarom zoekt _lees() overal in een stuk, niet alleen aan het begin."""

    def __init__(self, tekst: str = ""):
        self.stap = "toestemming"
        self.deel = 0
        self.mb: tuple[float, float] | None = None
        self.rest_s: float | None = None
        self.procent = 0
        self.fout = ""
        self.reden = ""
        self.laatste = ""
        self._rest = ""
        if tekst:
            self.voeg(tekst)

    # -- lezen
    def voeg(self, tekst: str) -> "Voortgang":
        self._rest += tekst
        stukken = re.split(r"[\r\n]", self._rest)
        self._rest = stukken.pop()   # het laatste stuk is misschien nog niet af
        for stuk in stukken:
            self._lees(stuk)
        # Het stuk dat nog loopt, is meestal de downloadregel van nu (Waydroid begint de volgende pas na 2 s met \r):
        # alleen het getal daaruit al gebruiken, verder niets (een halve regel kan nog alles worden).
        if self.stap == "downloaden":
            self._download(self._rest)
        return self

    def _lees(self, stuk: str) -> None:
        stuk = stuk.strip()
        if not stuk:
            return
        self.laatste = stuk
        if self.stap == "downloaden":
            self._download(stuk)
        # Eerst de regels van het hulpje en van bugos-android zelf (altijd een eigen regel).
        if stuk.startswith("NIET-KLAAR"):
            self.reden = stuk[len("NIET-KLAAR"):].strip()
            self._naar("mislukt")
            return
        if stuk in ("KLAAR", "al-klaar"):
            self._naar("klaar")
            return
        if stuk == "al-bezig":
            self._naar("elders")
            return
        if stuk == "hulp-ontbreekt":
            self.reden = stuk
            self._naar("mislukt")
            return
        if stuk.startswith("STAP "):
            wat = stuk[5:].strip()
            if wat in ("voorbereiden", "instellen"):
                self._naar(wat, 0)
            return
        # Dan wat Waydroid schrijft: '[12:00:01] bericht', misschien achter een downloadregel.
        m = _TIJD.search(stuk)
        if m is None:
            return
        bericht = m.group(1).strip()
        if bericht.startswith("ERROR:"):
            self.fout = bericht[len("ERROR:"):].strip()
        elif bericht.startswith("Downloading "):
            # Het tweede deel is het 'vendor'-beeld (het stuk voor de pc); al het andere is Android zelf.
            self._naar("downloaden", 2 if "vendor" in bericht.lower() else 1)
            self.mb = None
            self.rest_s = None
        elif bericht.startswith("Validating"):
            self._naar("controleren", 2 if "vendor" in bericht.lower() else 1)
        elif bericht.startswith("Extracting"):
            self._naar("uitpakken", self.deel or 1)

    def _download(self, stuk: str) -> None:
        """'[Downloading]  382.12 MB/847.45 MB    5.21 MB/s(approx.)': hoeveel er binnen is, en hoe snel."""
        gevonden = _DOWNLOAD.findall(stuk)
        if not gevonden:
            return
        nu, totaal, snelheid, eenheid = gevonden[-1]
        try:
            nu_f, totaal_f = float(nu), float(totaal)
        except ValueError:
            return
        if totaal_f <= 0:
            return
        self.mb = (min(nu_f, totaal_f), totaal_f)
        try:
            per_s = float(snelheid) / (1000 if eenheid == "kB" else 1) if snelheid else 0.0
        except ValueError:
            per_s = 0.0
        self.rest_s = (totaal_f - self.mb[0]) / per_s if per_s > 0 else None
        self._balk()

    def _naar(self, stap: str, deel: int = 0) -> None:
        self.stap = stap
        if stap not in ("mislukt", "elders"):
            self.deel = deel
        if stap != "downloaden":
            self.mb = None
            self.rest_s = None
        self._balk()

    def _balk(self) -> None:
        """De balk: het begin van de stap, plus (bij downloaden) het deel dat al binnen is. Nooit terug."""
        if self.stap == "klaar":
            self.procent = 100
            return
        begin, eind = _BEREIK.get((self.stap, self.deel), (self.procent, self.procent))
        nieuw = begin
        if self.stap == "downloaden" and self.mb:
            nieuw = begin + (eind - begin) * self.mb[0] / self.mb[1]
        self.procent = max(self.procent, min(99, int(nieuw)))

    # -- vragen
    @property
    def bezig(self) -> bool:
        """Loopt het nog (niet klaar, niet mislukt, niet 'elders')?"""
        return self.stap not in ("klaar", "mislukt", "elders")


def voortgang(tekst: str) -> Voortgang:
    """Voortgang van een hele uitvoer in één keer (voor de test, en voor wie alles al heeft)."""
    return Voortgang(tekst)


def voortgang_tekst(v: Voortgang) -> str:
    """Wat er onder de balk staat, in gewone woorden: 'Android downloaden (deel 1 van 2): 382 van 847 MB, nog
    ongeveer 3 minuten'."""
    from bugos_base import t
    if v.stap == "toestemming":
        return t("Wachten op je wachtwoord…", "Waiting for your password…")
    if v.stap == "voorbereiden":
        return t("Voorbereiden…", "Getting ready…")
    if v.stap == "downloaden":
        if v.mb is None:
            return t("Android downloaden (deel {} van 2)…", "Downloading Android (part {} of 2)…").format(v.deel or 1)
        tekst = t("Android downloaden (deel {} van 2): {} van {} MB", "Downloading Android (part {} of 2): {} of {} MB"
                  ).format(v.deel or 1, int(v.mb[0]), int(v.mb[1]))
        if v.rest_s is not None and v.rest_s >= 1:
            minuten = round(v.rest_s / 60)
            if minuten <= 1:
                tekst += t(", nog ongeveer een minuut", ", about a minute left")
            else:
                tekst += t(", nog ongeveer {} minuten", ", about {} minutes left").format(minuten)
        return tekst
    if v.stap == "controleren":
        return t("De download controleren (deel {} van 2)…", "Checking the download (part {} of 2)…").format(v.deel or 1)
    if v.stap == "uitpakken":
        return t("Uitpakken (deel {} van 2)…", "Unpacking (part {} of 2)…").format(v.deel or 1)
    if v.stap == "instellen":
        return t("Bijna klaar: Android instellen…", "Almost done: setting up Android…")
    if v.stap == "klaar":
        return t("Android staat klaar.", "Android is ready.")
    if v.stap == "elders":
        return t("Android wordt al klaargezet in een ander venster.", "Android is already being set up in another window.")
    return ""


def disk_full(e: OSError) -> bool:
    return e.errno in (errno.ENOSPC, errno.EDQUOT)


def disk_full_text() -> str:
    from bugos_base import t
    return t("Je computer is vol. Maak eerst ruimte (bijvoorbeeld de prullenbak leegmaken in Bestanden) en probeer "
             "het dan opnieuw.",
             "Your computer is full. Make room first (for example empty the trash in Files) and try again.")


def klaarzet_melding(code: int, v: Voortgang) -> tuple[str, str]:
    """(tekst, soort) na een klaarzetten dat niet lukte: in gewone woorden, met wat je kunt doen. soort is een
    Banner-soort ('let_op' als jij iets kunt doen, 'fout' als het misging, 'info' als er al iets loopt).
    De Winkel en het venster zeggen zo precies hetzelfde."""
    from bugos_base import t
    if code == 4 or v.stap == "elders":
        return (t("Android wordt al klaargezet in een ander venster. Deze pagina ziet vanzelf wanneer het klaar is.",
                  "Android is already being set up in another window. This page notices by itself when it is done."),
                "info")
    if code == 126:
        return (t("Er was geen toestemming: het venster werd gesloten of het wachtwoord was niet goed. Probeer het nog "
                  "eens.",
                  "Permission was not given: the window was closed or the password was not right. Please try again."),
                "let_op")
    if code == 127:
        # pkexec zelf kon niet: geen toestemmingsvenster (agent), of het hulpje ontbreekt. Zeg wat hij zei.
        tekst = t("Het toestemmingsvenster kon niet openen. Log uit en weer in, en probeer het nog eens.",
                  "The permission window could not open. Sign out and in again, and try again.")
        return (tekst + (" ({})".format(v.laatste) if v.laatste else ""), "let_op")
    if code == 3 or v.reden == "hulp-ontbreekt":
        # Het hulpje of Waydroid zelf ontbreekt (of is niet uitvoerbaar): niet jouw wachtwoord, maar BugOS.
        return (t("Android-apps zijn op deze BugOS nog niet compleet. Werk BugOS bij in Instellingen en probeer het "
                  "daarna nog eens.",
                  "Android apps are not complete on this BugOS yet. Update BugOS in Settings, then try again."),
                "fout")
    fout = (v.fout or "").lower()
    if v.reden == "dienst":
        return (t("De Android-dienst starten lukte niet. Start de computer opnieuw op en probeer het nog eens.",
                  "Starting the Android service did not work. Restart the computer and try again."), "fout")
    if "no space left" in fout or "not enough space" in fout:
        return disk_full_text(), "fout"
    if "hash doesn't match" in fout:
        return (t("De download was beschadigd. Probeer het nog eens.", "The download was damaged. Please try again."),
                "fout")
    if "you must provide" in fout:
        # Zonder downloadadressen: dat kan alleen met een oud hulpje. Een nieuwere BugOS lost het op.
        return (t("Android klaarzetten lukte niet. Werk BugOS bij in Instellingen en probeer het daarna nog eens.",
                  "Setting up Android did not work. Update BugOS in Settings, then try again."), "fout")
    return (t("Klaarzetten lukte niet. Heb je internet? Probeer het nog eens.",
              "Setting up did not work. Are you online? Please try again."), "fout")


# ============================================================================================ de apps zelf ===

def data_map() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def starter(pakket: str) -> Path:
    """De starter die Waydroid voor een Android-app in je startmenu zet (services/user_manager.py)."""
    return data_map() / "applications" / f"waydroid.{pakket}.desktop"


def starters() -> dict[str, Path]:
    """{pakket: starter} van alle Android-apps met een starter (ook de verborgen systeem-apps van Android)."""
    map_ = data_map() / "applications"
    uit: dict[str, Path] = {}
    for pad in sorted(map_.glob("waydroid.*.desktop")) if map_.is_dir() else []:
        pakket = pad.name[len("waydroid."):-len(".desktop")]
        if PAKKET.match(pakket):
            uit[pakket] = pad
    return uit


def is_geinstalleerd(pakket: str) -> bool:
    """Staat deze app op Android? Waydroid zet bij elke app (met een plek in het startmenu) een starter neer en haalt
    hem weg als de app weggaat; zo hoeft Android niet te draaien om het te weten."""
    return PAKKET.match(pakket) is not None and starter(pakket).is_file()


def starter_info(pad: Path) -> tuple[str, str, bool]:
    """(naam, pictogram, zichtbaar) uit een starter. Niet zichtbaar: NoDisplay of Hidden. Zo zet Waydroid de ingebouwde
    apps van Android (Instellingen, Bestanden, Camera...) in je startmenu: die zijn er altijd, en zijn niet 'van jou'."""
    from bugos_desktop import lees_bureaublad, vertaald
    c = lees_bureaublad(pad)
    if c is None:
        return "", "", False
    s = c["Desktop Entry"]
    verborgen = s.get("NoDisplay", "").lower() == "true" or s.get("Hidden", "").lower() == "true"
    return vertaald(s, "Name"), s.get("Icon", ""), not verborgen


def apps() -> dict[str, str]:
    """{pakket: naam} van de geïnstalleerde Android-apps (waydroid app list: 'Name: ...' en 'packageName: ...').
    Leeg als Android niet draait."""
    code, uit = draai(WAYDROID, "app", "list", timeout=30)
    lijst: dict[str, str] = {}
    naam = ""
    for regel in uit.splitlines():
        sleutel, _, waarde = regel.partition(":")
        sleutel, waarde = sleutel.strip(), waarde.strip()
        if sleutel == "Name":
            naam = waarde
        elif sleutel == "packageName" and PAKKET.match(waarde):
            lijst[waarde] = naam or waarde
            naam = ""
    return lijst


def is_apk(pad: str) -> bool:
    """Een echt .apk-bestand: de naam, en van binnen een zip (PK)."""
    p = Path(pad)
    if p.suffix.lower() != ".apk" or not p.is_file():
        return False
    try:
        with open(p, "rb") as f:
            return f.read(2) == b"PK"
    except OSError:
        return False


def _tijd(pad: Path) -> float:
    try:
        return pad.stat().st_mtime_ns
    except OSError:
        return 0.0


def _starter_tijden() -> dict[str, float]:
    return {p: _tijd(s) for p, s in starters().items()}


def _echt_wakker(gestart: int | None) -> dict[str, str]:
    """The apps, once Android itself answers ({}: it never does): 'waydroid status' says RUNNING long before that.
    gestart (time in ns): it was started just now. Then Waydroid writes the starters of all apps again, a while later; wait
    until that is over, or each of them looks like an app that was just installed (B175)."""
    eind = time.monotonic() + 5 * WACHT_S
    while not (lijst := apps()) and time.monotonic() < eind:
        time.sleep(1)
    if not lijst or gestart is None:
        return lijst
    eind, vorige = time.monotonic() + WACHT_S, {}
    while time.monotonic() < eind:
        nu = _starter_tijden()
        if nu == vorige and max(nu.values(), default=0) >= gestart:
            break
        vorige = nu
        time.sleep(0.5)
    return apps() or lijst


def installeer(pad: str, pakket: str | None = None, wacht_s: float | None = None) -> tuple[bool, str]:
    """(gelukt, naam van de app of de reden). Start Android als het nog niet draait.

    'waydroid app install' zegt niets terug: ook als Android de app weigert (alleen voor telefoons, te nieuw Android)
    is de code 0. Daarom telt het pas als gelukt als we de app echt zien: met pakket (een app uit de lijst) zijn starter
    of de app in 'waydroid app list'; zonder (een .apk waarop je dubbelklikte) een nieuwe app in die lijst, of een
    starter die Waydroid net (opnieuw) schreef (een app die er al was, en bijgewerkt is). Na wacht_s seconden zonder
    zo'n teken: mislukt."""
    if not is_apk(pad):
        return False, "geen-apk"
    if not is_klaar():
        return False, "niet-klaar"
    gestart = None if draait() else time.time_ns()
    voor = _echt_wakker(gestart) if start() else {}
    if not voor:
        return False, "start-niet"
    voor_starters, vorige = _starter_tijden(), []
    code, uit = draai(WAYDROID, "app", "install", str(Path(pad).resolve()), timeout=600)
    klein = uit.lower()
    if "no space left" in klein:   # Waydroid copies the app to Android's folder first (B183)
        return False, "schijf-vol"
    if code != 0 or "error" in klein or "failed" in klein or "session is stopped" in klein:
        return False, "mislukt"
    eind = time.monotonic() + (WACHT_S if wacht_s is None else wacht_s)
    # Stond deze app er al (bijwerken)? Dan zegt 'hij staat erin' niets; alleen een starter die Waydroid net opnieuw
    # schreef telt dan (dat doet Waydroid bij elke geïnstalleerde of bijgewerkte app).
    stond_er = bool(pakket) and (pakket in voor or pakket in voor_starters)
    while True:
        nu = apps()
        if pakket and not stond_er:
            if pakket in nu or is_geinstalleerd(pakket):
                return True, nu.get(pakket) or starter_info(starter(pakket))[0] or pakket
        elif pakket:
            if voor_starters.get(pakket) != _tijd(starter(pakket)) and is_geinstalleerd(pakket):
                return True, starter_info(starter(pakket))[0] or nu.get(pakket) or pakket
        else:
            nieuw = [k for k in nu if k not in voor]
            veranderd = [p for p, tijd in _starter_tijden().items() if voor_starters.get(p) != tijd]
            if len(nieuw) == 1:
                return True, nu[nieuw[0]]
            if len(nieuw) > 1 or len(veranderd) > 1:
                # More than one at once is not your app: somebody started Android a moment ago (B175). Look from here on.
                time.sleep(1)
                voor, voor_starters, veranderd = {**voor, **nu}, _starter_tijden(), []
            elif veranderd and veranderd == vorige:   # the same one twice: not the first of them all
                return True, starter_info(starter(veranderd[0]))[0] or nu.get(veranderd[0]) or veranderd[0]
            vorige = veranderd
        if time.monotonic() >= eind:
            return False, "mislukt"
        time.sleep(0.5)


def verwijder_app(pakket: str, wacht_s: float | None = None) -> bool:
    """Een Android-app verwijderen. Alleen 'gelukt' als hij echt weg is: 'waydroid app remove' geeft ook code 0 als
    het niet lukte. Weg is: Android draait en noemt hem niet meer in 'waydroid app list' (die noemt ook de
    ingebouwde apps, dus is nooit leeg als Android werkt). Waydroid haalt dan zelf zijn starter weg; is die er toch
    nog (oud), dan wij."""
    if not PAKKET.match(pakket) or not is_klaar():
        return False
    if not start():
        return False
    draai(WAYDROID, "app", "remove", pakket, timeout=120)
    eind = time.monotonic() + (WACHT_S if wacht_s is None else wacht_s)
    while True:
        nu = apps()
        if nu and pakket not in nu:
            starter(pakket).unlink(missing_ok=True)
            return True
        if time.monotonic() >= eind:
            return False
        time.sleep(0.5)


def open_app(pakket: str) -> bool:
    if not PAKKET.match(pakket):
        return False
    try:
        subprocess.Popen([WAYDROID, "app", "launch", pakket], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


def eigen_gegevens_weg(thuis: Path | None = None) -> Path | None:
    """Na verwijderen: de Android-gegevens van jou, de starters van de Android-apps in je startmenu, en wat BugOS zelf
    over Android bewaarde (welke apps het installeerde, de lijst van F-Droid en zijn pictogrammen).
    The data of the apps belongs to Android's own user numbers: bugos-android-root removes it (B174). Gives the folder when
    something of it is still there."""
    thuis = thuis or Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME") or thuis / ".local" / "share")
    cache = Path(os.environ.get("XDG_CACHE_HOME") or thuis / ".cache")
    shutil.rmtree(data / "waydroid", ignore_errors=True)
    shutil.rmtree(data / "bugos" / "android", ignore_errors=True)
    shutil.rmtree(cache / "bugos" / "android", ignore_errors=True)
    for st in (data / "applications").glob("waydroid.*.desktop"):
        st.unlink(missing_ok=True)
    # Een eigen kopie van Waydroid's starter (oudere Waydroid schreef die) zou de verborgen starter van BugOS
    # (/usr/share/applications/Waydroid.desktop) weer zichtbaar maken.
    (data / "applications" / "Waydroid.desktop").unlink(missing_ok=True)
    return (data / "waydroid").resolve() if (data / "waydroid").exists() else None
