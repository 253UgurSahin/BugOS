"""BugOS Bestanden: 'Toon in map' vanuit andere apps (org.freedesktop.FileManager1).

Jip-en-Janneke: in Firefox klik je bij een download op 'Toon in map'. Firefox (en Chrome, VS Code, Steam, de
KDE-apps, en Flatpak-apps via het portaal OpenURI.OpenDirectory) vraagt dat aan 'de bestandsbeheerder', via D-Bus,
de berichtendienst van je sessie, onder de naam org.freedesktop.FileManager1. Tot nu toe was dat Dolphin, de
bestandsbeheerder van KDE: dan ging er ineens een KDE-venster open. Nu doet BugOS Bestanden het: je ziet de map,
met het bestand al gekozen.

Hoe het in elkaar zit:
  - De dienst (bugos-files --dbus) start vanzelf: D-Bus start hem bij de eerste vraag (zie
    /usr/share/dbus-1/services/org.bugos.files.FileManager1.service). Hij heeft zelf geen venster en laadt geen
    QtWidgets: hij beslist alleen welk venster het doet. Na een tijdje zonder vragen stopt hij weer (RUST_S).
  - Elk venster van Bestanden is gewoon een eigen programma (zoals altijd) en luistert op een eigen adres:
    $XDG_RUNTIME_DIR/bugos-files-vensters/<pid>. De dienst vraagt eerst aan de open vensters: 'laat jij deze map
    zien?' Zegt er een ja, dan kiest dat venster het bestand en komt het naar voren: geen tweede venster met
    dezelfde map, net als de Verkenner van Windows (en Dolphin). Zegt niemand ja, dan start de dienst een nieuw
    venster. Een venster dat ergens anders is, wordt dus nooit 'gekaapt': je raakt je plek niet kwijt.
  - Een nieuw venster start in een eigen systemd-scope (bugos_base.eigen_plek), net als vanuit het startmenu.
    Dat is nodig: D-Bus (dbus-broker) draait de dienst als tijdelijke systemd-dienst, en als die stopt, ruimt
    systemd alles op wat er nog in zit. Zonder eigen scope ging dan ook je venster dicht.
  - Het startbewijs van de app die het vroeg (startup_id: op Wayland een XDG-activeringstoken) gaat mee naar het
    venster: zonder dat mag een venster op Wayland niet naar voren komen (U218).

De drie vragen (https://www.freedesktop.org/wiki/Specifications/file-manager-interface/):
  ShowFolders(uris, startup_id)         open deze mappen
  ShowItems(uris, startup_id)           open de map waar het in staat, met het ding gekozen ('Toon in map')
  ShowItemProperties(uris, startup_id)  hetzelfde, en dan meteen Eigenschappen (het BugOS-venster, geen KDE)

Rare vragen (een website-adres, een bestand op een andere computer, een map die niet bestaat of waar je niet in
mag kijken, honderden mappen tegelijk) negeren we stil: de dienst valt er nooit van om en opent er geen vensters
voor. Dit bestand heeft twee kanten: de dienst (onderaan, alleen QtCore en QtDBus) en het stukje dat in elk venster
draait (luister_venster, kies_in_venster ...), dat bugos-files zelf aanroept.
"""

from __future__ import annotations

import json
import os
import queue
import socket
import stat
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import eigen_plek, kwin_script, naar_voren_script, t
from bugos_files_silent import allowed, ask, is_folder, is_there, silent
from PySide6.QtCore import ClassInfo, QCoreApplication, QEvent, QObject, Qt, QTimer, Slot
from PySide6.QtDBus import QDBus, QDBusAbstractAdaptor, QDBusConnection, QDBusMessage


# ============================================================== afspraken ===

DIENST = "org.freedesktop.FileManager1"    # de naam op D-Bus (afspraak van freedesktop.org)
OBJECT = "/org/freedesktop/FileManager1"   # het object met de drie vragen
VENSTERS = "bugos-files-vensters"          # map in $XDG_RUNTIME_DIR met één adres per open venster
MAX_URIS = 500         # zoveel uri's per vraag bekijken we hoogstens; de rest negeren we (stuurt een app er 100.000)
MAX_MAPPEN = 5         # zoveel mappen (dus vensters) per vraag hoogstens: een rare vraag opent geen 50 vensters
MAX_KIES = 100         # zoveel dingen per map kiezen we hoogstens
MAX_NIEUW = 8          # zoveel nieuwe vensters hoogstens ...
NIEUW_TIJD = 10.0      # ... binnen zoveel seconden: een app die blijft vragen, loopt hier vast (en niet je scherm vol)
MAX_VRAGEN = 12        # zoveel open vensters vragen we per map hoogstens of zij het doen
VRAAG_TIJD = 1.5       # zo lang (s) wachten we op het antwoord van één open venster (hangt het, dan het volgende)
ONDERWEG_TIJD = 20.0   # zo lang (s) wacht een volgende vraag voor dezelfde map op een venster dat net start
BERICHT_MAX = 65536    # een bericht tussen de dienst en een venster is nooit langer (anders breken we af)
# Na zoveel seconden zonder vragen stopt de dienst (D-Bus start hem weer bij de volgende vraag). Een starter
# (Python, QtCore, QtDBus) kost ongeveer 30 MB; 'Toon in map' gebruik je niet elke minuut. De test zet dit korter.
try:
    RUST_S = max(1.0, float(os.environ.get("BUGOS_FILES_DIENST_RUST") or 300))
except ValueError:
    RUST_S = 300.0


def log(tekst: str) -> None:
    """Een regel voor het logboek (journalctl --user): D-Bus geeft de foutuitvoer van de dienst daar door.
    Geen paden of bestandsnamen: welke bestanden je bekijkt, gaat het logboek niet aan."""
    print(f"bugos-files --dbus: {tekst}", file=sys.stderr, flush=True)


# ================================================== uri's en startbewijzen ===

def lokaal_pad(uri: object) -> str | None:
    """Het pad op deze computer uit een uri, of None als het geen bestand op deze computer is.

    file:///home/jij/Downloads/foto%201.jpg wordt /home/jij/Downloads/foto 1.jpg. Ook file:/pad (zo schrijft KDE
    het soms) en file://localhost/pad mogen. Een kaal absoluut pad (/home/...) is niet volgens de afspraak, maar
    sommige apps sturen het toch; dat nemen we ook. Iets van een andere computer (file://andere-pc/...), van
    internet (http, smb, ...), een relatief pad of iets met een nul-teken erin: None. Dat kan Bestanden niet laten
    zien, en we gaan er ook niet naar raden."""
    if not isinstance(uri, str) or not uri or len(uri) > BERICHT_MAX or "\x00" in uri:
        return None
    if uri.startswith("/"):
        pad = uri
    else:
        try:
            delen = urllib.parse.urlsplit(uri)
        except ValueError:   # bijv. een kapot IPv6-adres als computernaam
            return None
        if delen.scheme.lower() != "file":
            return None
        if delen.netloc.lower() not in ("", "localhost", socket.gethostname().lower()):
            return None
        # De %-tekens terug naar bytes, en die naar een naam zoals het bestandssysteem hem kent. Ook een naam die
        # geen geldige UTF-8 is (van een oude USB-stick), via surrogateescape, net als os.listdir dat doet.
        pad = os.fsdecode(urllib.parse.unquote_to_bytes(delen.path))
    if "\x00" in pad or not pad.startswith("/"):
        return None   # '%00' in de uri, of 'file:relatief/pad'
    # Netjes maken: dubbele slashes en /./ weg, .. uitgerekend (geen beveiliging: wie /etc wil zien, kan dat ook
    # gewoon vragen). normpath laat '//' aan het begin staan (POSIX); dat maken we zelf één '/'.
    return "/" + os.path.normpath(pad).lstrip("/")


def leesbare_map(pad: str) -> bool:
    """Is dit een map waar je in mag kijken? Anders opent Bestanden hem ook niet (dan zie je alleen een melding)."""
    try:   # (silent: the window says that its drive does not answer)
        return bool(silent([pad])) or is_folder(pad) and allowed(pad, os.R_OK | os.X_OK)
    except (OSError, ValueError):   # ValueError: een naam die het systeem niet kan doorgeven
        return False


def schoon_token(token: object) -> str:
    """Het startbewijs (startup_id) zoals de app het meegaf, of '' als het er raar uitziet.

    Op Wayland is het een XDG-activeringstoken van KWin, op X11 een startup-id: allebei gewone tekst zonder spaties.
    Het gaat als omgevingsvariabele naar een ander programma: dus geen stuurtekens, geen spaties en niet eindeloos
    lang. Een raar startbewijs laten we weg; dan komt het venster gewoon zonder (KWin beslist dan zelf)."""
    if not isinstance(token, str) or not 0 < len(token) <= 256:
        return ""
    return token if all(0x21 <= ord(c) <= 0x7E for c in token) else ""


@dataclass
class Taak:
    """Eén map om te laten zien, met wat erin gekozen moet worden en of Eigenschappen meteen open moet."""
    map: str
    kies: list[str] = field(default_factory=list)
    eigenschappen: bool = False
    token: str = ""

    def bericht(self) -> dict:
        """Wat de dienst aan een open venster vraagt (zie behandel)."""
        return {"vraag": "toon", "map": self.map, "kies": self.kies, "eigenschappen": self.eigenschappen,
                "token": self.token}

    def opdracht(self) -> list[str]:
        """De argumenten voor een nieuw venster: bugos-files --kies <pad>..., --eigenschappen <pad>, of de map zelf.
        Elk pad is absoluut (begint met /), dus Qt en Python zien het nooit voor een optie aan."""
        if self.eigenschappen and self.kies:
            return ["--eigenschappen", self.kies[0]]
        if self.kies:
            return ["--kies", *self.kies]
        return [self.map]


def maak_taken(methode: str, uris: object, token: str = "") -> tuple[list[Taak], int]:
    """De vraag van een app als taken, één per map, plus het aantal uri's dat we niet konden gebruiken.

    ShowFolders: elke map zelf. Staat er een bestand tussen, dan zijn map, met het bestand gekozen (zoals Dolphin).
    ShowItems: de map waar elk ding in staat, met het ding gekozen; dingen uit dezelfde map samen in één venster.
      Ook een ding dat niet (meer) bestaat, als zijn map er nog is: het venster zegt dan dat het er niet meer staat.
    ShowItemProperties: alleen het eerste ding dat we kunnen tonen (het venster Eigenschappen toont er één).
    Alle taken krijgen hetzelfde startbewijs: KWin laat het eerste venster dat het gebruikt naar voren komen, en
    weigert het daarna. Een tweede venster stuift dan niet over het eerste heen."""
    try:
        lijst = list(uris)[:MAX_URIS]   # type: ignore[call-overload]
    except TypeError:
        return [], 0
    taken: dict[str, Taak] = {}
    overgeslagen = 0
    for uri in lijst:
        pad = lokaal_pad(uri)
        if pad is None:
            overgeslagen += 1
            continue
        if pad == "/" or (methode == "ShowFolders" and is_folder(pad)):
            # De map zelf (de wortel '/' heeft geen map erboven). Een map waar je niet in mag kijken, valt hieronder
            # af; we tonen dan niet stiekem de map erboven.
            map_, ding = pad, ""
        else:
            map_, ding = os.path.dirname(pad), pad
        if not leesbare_map(map_):
            overgeslagen += 1             # bestaat niet, of je mag er niet in kijken
            continue
        taak = taken.get(map_)
        if taak is None:
            if len(taken) >= MAX_MAPPEN:
                overgeslagen += 1
                continue
            taak = taken[map_] = Taak(map_, eigenschappen=methode == "ShowItemProperties", token=token)
        if ding and ding not in taak.kies and len(taak.kies) < MAX_KIES:
            taak.kies.append(ding)
        if methode == "ShowItemProperties":
            break
    return list(taken.values()), overgeslagen


# =========================================== praten met een open venster ===
# Elk venster luistert op $XDG_RUNTIME_DIR/bugos-files-vensters/<pid> (een Unix-socket; QLocalServer in het
# venster). Die map is alleen van jou (0700, in je eigen runtime-map), dus niemand anders kan je vensters iets
# vragen. Eén regel JSON heen, één regel JSON terug:
#   {"vraag": "toon", "map": ..., "kies": [...], "eigenschappen": false, "token": ...}  ->  {"antwoord": "ja"|"nee"}
#   {"vraag": "open", "map": ..., "kies": [...], "van": the folder where you started or "", "hoe": "window"|"tab"}
#                                                                       ->  {"antwoord": "ja"|"nee"}  (bugos_files_open)
#   {"vraag": "staat"}  ->  {"pid", "map", "gekozen", "dialoog", "melding", "token"}  (voor de test en bij zoeken)

def vensters_map(maak: bool = False) -> Path | None:
    """De map met de adressen van de open vensters, of None als er geen veilige plek is (geen eigen runtime-map:
    dan hergebruiken we geen vensters, en start elke vraag een nieuw venster)."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not runtime:
        return None
    try:
        st = os.stat(runtime)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
            return None
        map_ = Path(runtime) / VENSTERS
        if maak:
            try:
                map_.mkdir(mode=0o700)
            except FileExistsError:
                pass
        st = os.lstat(map_)   # lstat: een snelkoppeling op deze plek vertrouwen we niet
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
            return None
        return map_
    except OSError:
        return None


def _leeft(pid: int) -> bool:
    """Draait dit proces nog? Een zombie (gestopt, maar nog niet opgeruimd door wie het startte; bij de dienst kan dat
    een venster zijn dat net vastliep) telt als gestopt: dat luistert niet meer."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:   # bestaat, maar van een ander: hier niet te verwachten, en dan zeker niet weggooien
        return True
    except (OSError, OverflowError):
        return False
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def open_vensters(map_: Path | None = None) -> list[str]:
    """De adressen van de open vensters van Bestanden, het laatst gebruikte eerst (de tijd van het adres: elk venster
    zet die bij gebruik, zie _Actief). Adressen van vensters die er niet meer zijn (vastgelopen of afgeschoten: dan
    ruimt Qt het adres niet op), halen we hier meteen weg."""
    map_ = map_ or vensters_map()
    if map_ is None:
        return []
    try:
        namen = os.listdir(map_)
    except OSError:
        return []
    gevonden: list[tuple[float, str]] = []
    for naam in namen:
        if not (naam.isascii() and naam.isdigit()):
            continue
        pad = map_ / naam
        try:
            st = os.lstat(pad)
        except OSError:
            continue
        if not stat.S_ISSOCK(st.st_mode):
            continue
        if not _leeft(int(naam)):
            try:
                pad.unlink()
            except OSError:
                pass
            continue
        gevonden.append((st.st_mtime, str(pad)))
    gevonden.sort(reverse=True)
    return [p for _tijd, p in gevonden]


def vraag_venster(adres: str, bericht: dict, wacht: float = VRAAG_TIJD) -> dict | None:
    """Stuur één bericht naar een open venster en lees zijn antwoord. None als het venster er niet (meer) is, niet op
    tijd antwoordt of iets raars zegt: dan vraagt de dienst het volgende venster, of start hij een nieuw.
    Gewone Python-sockets met een tijdslimiet: de dienst roept dit aan in zijn eigen werkdraad, niet in de lus die de
    D-Bus-vragen beantwoordt."""
    buffer = b""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(wacht)
            s.connect(adres)
            s.sendall(json.dumps(bericht).encode() + b"\n")
            eind = time.monotonic() + wacht
            while b"\n" not in buffer:
                over = eind - time.monotonic()
                if over <= 0:
                    return None
                s.settimeout(over)
                stuk = s.recv(BERICHT_MAX)
                if not stuk:
                    break   # het venster hing op zonder antwoord
                buffer += stuk
                if len(buffer) > BERICHT_MAX:
                    return None
    except (OSError, ValueError):   # niet (meer) bereikbaar, tijd om, of een te lang adres
        return None
    try:
        antwoord = json.loads(buffer.split(b"\n", 1)[0].decode() or "null")
    except (ValueError, UnicodeDecodeError):
        return None
    return antwoord if isinstance(antwoord, dict) else None


def _ja(antwoord: dict | None) -> bool:
    return bool(antwoord) and antwoord.get("antwoord") == "ja"


# ================================================= het stukje in het venster ===

def lees_opdracht(args: list[str]) -> tuple[Path, list[str], bool] | None:
    """bugos-files --kies <pad>... of --eigenschappen <pad> (zo start de dienst een nieuw venster): (de map, de paden
    om te kiezen, eigenschappen) of None (gewoon starten). Alle paden staan in dezelfde map, de map van het eerste
    pad (de dienst zorgt daarvoor); alleen absolute paden tellen."""
    if not args or args[0] not in ("--kies", "--eigenschappen"):
        return None
    paden = [a for a in args[1:] if a.startswith("/") and "\x00" not in a][:MAX_KIES]
    if not paden:
        return None
    map_ = Path(os.path.dirname(os.path.normpath(paden[0])) or "/")
    if not leesbare_map(str(map_)):
        return None
    return map_, paden, args[0] == "--eigenschappen"


def _in_map(venster) -> bool:
    """Does the window show a folder (not the trash, Storage or the System drive level)?"""
    return not any(getattr(venster, k, False) for k in ("in_prullenbak", "in_computer", "in_drive"))


def laat_map_zien(venster, map_: str) -> bool:
    """Laat dit venster nu precies deze map zien? (Niet de Prullenbak of Deze computer.) Met samefile: op Fedora
    Atomic is /home een snelkoppeling naar /var/home, en de ene app schrijft het zo, de andere zo."""
    if not _in_map(venster):
        return False
    huidig = str(getattr(venster, "huidig", "") or "")
    if not huidig:
        return False
    if os.path.normpath(huidig) == os.path.normpath(map_):
        return True
    here, there = ask(huidig), ask(map_)
    return isinstance(here, os.stat_result) and isinstance(there, os.stat_result) and os.path.samestat(here, there)


def kies_in_venster(venster, paden: list[str], eigenschappen: bool = False) -> None:
    """Kies deze dingen in de map die het venster laat zien, zet de eerste in beeld, en open zo nodig Eigenschappen.

    We kiezen op naam in de map van het venster (niet op het pad zoals de app het schreef: /var/home/... en
    /home/... zijn dezelfde map, maar niet hetzelfde pad voor Qt). Qt leest een map op de achtergrond; daarom
    proberen we het tot vijf seconden lang opnieuw tot alles er is. Komt er intussen een nieuwe vraag, of gaat de
    gebruiker ergens anders heen, dan stopt deze ronde. Een ding dat er niet (meer) staat (een download die je al
    verplaatste), zegt het venster in gewone woorden."""
    from PySide6.QtCore import QItemSelectionModel
    from PySide6.QtWidgets import QAbstractItemView

    namen: list[str] = []
    for p in paden[:MAX_KIES]:
        naam = os.path.basename(os.path.normpath(p)) if isinstance(p, str) else ""
        if naam and naam not in (".", "..") and naam not in namen:
            namen.append(naam)
    if not namen:
        return
    if venster.zoek.text():
        venster.zoek.clear()   # een zoekwoord in de balk verbergt misschien precies dit bestand
    # Een verborgen bestand (een naam met een punt ervoor, zoals .gitignore uit VS Code) laat het venster alleen zien
    # als verborgen bestanden aan staan (Ctrl+H). Vraagt een app er zelf naar, dan zetten we ze aan in dit venster:
    # anders zie je het niet en kan het niet gekozen worden. Het blijft bij dit venster (niets wordt bewaard).
    if any(n.startswith(".") for n in namen) and not getattr(venster, "verborgen", True):
        venster.wissel_verborgen()
    ronde = getattr(venster, "_bugos_kies_ronde", 0) + 1
    venster._bugos_kies_ronde = ronde
    begin_map = str(venster.huidig)

    def probeer(over: int) -> None:
        if getattr(venster, "_bugos_kies_ronde", 0) != ronde:
            return   # er kwam een nieuwere vraag: die gaat voor
        if not _in_map(venster) or str(venster.huidig) != begin_map:
            return   # de gebruiker ging intussen ergens anders heen: daar niets kiezen
        map_ = Path(venster.huidig)
        gevonden, weg, klaar = [], [], 0
        for naam in namen:
            pad = map_ / naam
            if not is_there(pad):
                weg.append(naam)
                klaar += 1
                continue
            try:
                # index() maakt de regel voor een bestaand bestand meestal meteen aan, maar soms pas als Qt de map
                # gelezen heeft: dan is hij nog niet geldig, en proberen we het zo meteen opnieuw.
                idx = venster.sorteer.mapFromSource(venster.model.index(str(pad)))
            except (UnicodeError, ValueError):   # een naam die Qt niet kan schrijven: niet te kiezen
                klaar += 1
                continue
            if idx.isValid():
                gevonden.append(idx)
                klaar += 1
        if klaar < len(namen) and over > 0:
            QTimer.singleShot(100, lambda: probeer(over - 1))
            return
        view = venster.weergave()   # the tiles, the list or the columns, whichever is chosen
        sel = view.selectionModel()
        if gevonden and sel is not None:
            view.setCurrentIndex(gevonden[0])   # kiest alleen deze (de vorige keuze gaat eraf)
            vlag = QItemSelectionModel.SelectionFlag.Select
            if view is getattr(venster, "details", None):
                vlag |= QItemSelectionModel.SelectionFlag.Rows   # the whole row, like a click
            for idx in gevonden[1:]:
                sel.select(idx, vlag)
            view.scrollTo(gevonden[0], QAbstractItemView.ScrollHint.PositionAtCenter)
            venster.chosen_for_you()
            view.setFocus(Qt.FocusReason.OtherFocusReason)   # de keuze in de echte kleur, niet grijs
        elif sel is not None:
            # Niets van wat de app vroeg, staat er (nog): dan ook niets gekozen laten. Anders leek het vorige
            # gekozen bestand in dit venster het bestand waar je naar vroeg.
            sel.clearSelection()
        if weg:
            n = len(weg)
            venster.melding.toon(
                (t("'{name}' staat hier niet (meer). Misschien is het verplaatst of weggegooid.",
                   "'{name}' is not here (any more). Maybe it was moved or deleted.") if n == 1 else
                 t("{n} items staan hier niet (meer). Misschien zijn ze verplaatst of weggegooid.",
                   "{n} items are not here (any more). Maybe they were moved or deleted.")).format(n=n, name=weg[0]), "let_op")
        if eigenschappen and len(gevonden) == 1 and not weg:
            # Na het antwoord aan de dienst: Eigenschappen is een vraagvenster dat wacht tot je het sluit.
            QTimer.singleShot(0, venster.eigenschappen)

    probeer(50)


def naar_voren(venster, token: str) -> None:
    """Een open venster naar voren halen zoals het was (gemaximaliseerd blijft gemaximaliseerd), met het startbewijs
    van de app die het vroeg. Hetzelfde als bugos_ui._naar_voren (U217, U218), hier zelf, omdat dat een binnenkant
    van bugos_ui is: Qt leest XDG_ACTIVATION_TOKEN bij activateWindow (Wayland) en haalt hem daarna zelf weg.
    Zonder startbewijs mag een venster zichzelf op Wayland niet naar voren halen; KWin zelf mag dat wel, met een
    klein script (op de achtergrond: niet wachten)."""
    from PySide6.QtGui import QGuiApplication

    venster._bugos_toon_token = token
    if token:
        os.environ["XDG_ACTIVATION_TOKEN"] = token
    venster.setWindowState(venster.windowState() & ~Qt.WindowState.WindowMinimized)
    venster.show()
    venster.raise_()
    venster.activateWindow()
    if not token and QGuiApplication.platformName().startswith("wayland"):
        threading.Thread(target=kwin_script, args=(naar_voren_script(os.getpid()), "bugos-naar-voren"),
                         daemon=True).start()


def staat(venster) -> dict:
    """Wat het venster nu laat zien: voor de test (tools/test_filemanager1.py) en als je zoekt waarom iets niet ging.
    Alleen voor jezelf te vragen (het adres is van jou)."""
    from PySide6.QtWidgets import QApplication

    modaal = QApplication.activeModalWidget()
    melding = getattr(venster, "melding", None)
    in_map = _in_map(venster)
    return {
        "pid": os.getpid(),
        "map": str(venster.huidig) if in_map else "",
        "gekozen": [str(p) for p in venster.gekozen()],
        "dialoog": modaal.windowTitle() if modaal is not None else "",
        "melding": melding.tekst.text() if melding is not None and melding.isVisible() else "",
        "token": getattr(venster, "_bugos_toon_token", ""),
    }


def behandel(venster, bericht: dict) -> dict:
    """Een vraag van de dienst aan dit venster. 'toon': laat ik deze map zien, dan kies ik de dingen en kom ik naar
    voren ('ja'); anders 'nee', dan vraagt de dienst een ander venster of start hij een nieuw. Ook 'nee' als er in dit
    venster een vraag openstaat (naam wijzigen, Eigenschappen ...) of het venster gaat sluiten zodra het kopiëren
    klaar is: dan zou je het bestand meteen weer kwijt zijn."""
    from PySide6.QtWidgets import QApplication

    vraag = bericht.get("vraag")
    if vraag == "staat":
        return staat(venster)
    map_, kies = bericht.get("map"), bericht.get("kies")
    if vraag not in ("toon", "open") or not isinstance(map_, str) or not map_.startswith("/") or "\x00" in map_:
        return {"antwoord": "nee"}
    busy = QApplication.activeModalWidget() is not None
    if getattr(venster, "sluit_na_klus", False) or not venster.isVisible():
        return {"antwoord": "nee"}
    kies = [k for k in kies if isinstance(k, str)][:MAX_KIES] if isinstance(kies, list) else []
    if vraag == "open":
        # Archives is done (bugos_files_open): what it made opens in the window, or the tab, where you started.
        where = venster.open_result(Path(map_), str(bericht.get("van") or ""), str(bericht.get("hoe") or ""), busy)
        if where == "here":
            kies_in_venster(venster, kies)
            if not venster.isActiveWindow():
                naar_voren(venster, "")
        return {"antwoord": "ja" if where else "nee"}
    if busy:
        return {"antwoord": "nee"}
    if not laat_map_zien(venster, map_):
        tab = venster.tab_with(map_) if hasattr(venster, "tab_with") else -1
        if tab < 0:
            return {"antwoord": "nee"}
        venster.tab_bar.setCurrentIndex(tab)
    if kies:
        kies_in_venster(venster, kies, bool(bericht.get("eigenschappen")))
    naar_voren(venster, schoon_token(bericht.get("token")))
    return {"antwoord": "ja"}


def _bedien(venster, sok) -> None:
    """Eén verbinding van de dienst: één regel lezen, één regel terug. Daarna hangt de dienst op."""
    buffer = bytearray()
    gedaan = [False]

    def lees() -> None:
        if gedaan[0]:
            return
        buffer.extend(bytes(sok.readAll()))
        if len(buffer) > BERICHT_MAX:
            gedaan[0] = True
            sok.abort()
            return
        if b"\n" not in buffer:
            return   # nog niet alles binnen
        gedaan[0] = True
        try:
            bericht = json.loads(bytes(buffer).split(b"\n", 1)[0].decode() or "{}")
        except (ValueError, UnicodeDecodeError):
            bericht = {}
        try:
            antwoord = behandel(venster, bericht if isinstance(bericht, dict) else {})
        except Exception:  # noqa: BLE001  een rare vraag mag het venster nooit laten vallen
            traceback.print_exc()
            antwoord = {"antwoord": "nee"}
        sok.write(json.dumps(antwoord).encode() + b"\n")
        sok.flush()

    sok.readyRead.connect(lees)
    sok.disconnected.connect(sok.deleteLater)
    if sok.bytesAvailable():   # al binnen voor we luisterden
        lees()


class _Actief(QObject):
    """Houdt bij welk venster je het laatst gebruikte: wordt het venster actief, dan krijgt zijn adres een nieuwe
    tijd. De dienst vraagt het laatst gebruikte venster eerst, zodat bij twee vensters met dezelfde map het venster
    waar je net was naar voren komt."""

    def __init__(self, adres: str, venster):
        super().__init__(venster)
        self.adres = adres

    def eventFilter(self, ding, e) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.WindowActivate:
            try:
                os.utime(self.adres)
            except OSError:
                pass
        return False


def luister_venster(venster, token: str = "") -> None:
    """Laat dit venster luisteren naar de dienst (zie boven), zodat 'Toon in map' een open venster kan hergebruiken.
    bugos-files roept dit aan voor elk venster. token: het startbewijs waarmee dit venster startte (voor staat()).

    Gaat het niet (geen eigen runtime-map, adres bezet), dan werkt het venster gewoon; alleen hergebruikt 'Toon in
    map' het dan niet. Bij het afsluiten haalt Qt het adres weg (close); wordt het venster afgeschoten, dan ruimt de
    dienst het oude adres later op (open_vensters)."""
    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtWidgets import QApplication

    venster._bugos_toon_token = schoon_token(token)
    map_ = vensters_map(maak=True)
    if map_ is None:
        return
    adres = str(map_ / str(os.getpid()))
    server = QLocalServer(venster)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(adres)   # een oud adres met ons pid (van een proces dat er niet meer is)
    if not server.listen(adres):
        return

    def nieuw() -> None:
        while server.hasPendingConnections():
            sok = server.nextPendingConnection()
            if sok is not None:
                _bedien(venster, sok)

    server.newConnection.connect(nieuw)
    venster._bugos_toon_server = server   # bewaren: anders ruimt Python hem op
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(server.close)
    venster._bugos_toon_actief = _Actief(adres, venster)
    venster.installEventFilter(venster._bugos_toon_actief)


# ================================================================ de dienst ===

def _programma() -> list[str]:
    """Hoe de dienst een nieuw venster start: met hetzelfde bugos-files als waarmee hij zelf startte (op BugOS
    /usr/bin/bugos-files; in de test het bestand uit de repo). Op naam, niet via python3: eigen_plek herkent het
    programma aan zijn naam en zet het dan in een eigen systemd-scope."""
    eigen = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    if os.path.basename(eigen) == "bugos-files" and os.access(eigen, os.X_OK):
        return [eigen]
    return ["bugos-files"]


class Dienst(QObject):
    """De dienst achter org.freedesktop.FileManager1 (bugos-files --dbus).

    Een D-Bus-vraag krijgt meteen antwoord (de app hoeft niet te wachten, ook het portaal niet); het werk (de paden
    bekijken, open vensters vragen, een nieuw venster starten) doet één werkdraad, vraag voor vraag. Zo kunnen twee
    vragen voor dezelfde map nooit allebei een nieuw venster starten, en houdt een map die niet reageert (een
    netwerkschijf die hangt) het antwoord aan de app niet op. De werkdraad raakt geen Qt aan: alleen het
    bestandssysteem, sockets en subprocess. De lus van Qt (de hoofddraad) beantwoordt D-Bus en kijkt of de dienst mag
    stoppen."""

    def __init__(self, bus: QDBusConnection, rust_s: float = RUST_S):
        super().__init__()
        self.bus = bus
        self.vragen: queue.Queue[tuple[str, list, str]] = queue.Queue()   # (methode, uri's, startbewijs)
        self.slot = threading.Lock()                          # voor kinderen, onderweg en gestart
        self.kinderen: list[tuple[subprocess.Popen, bool]] = []  # (venster, in een eigen scope)
        self.onderweg: dict[str, tuple[int, float]] = {}      # map -> (pid, tot wanneer) van een net gestart venster
        self.gestart: list[float] = []                        # wanneer de laatste nieuwe vensters startten (de rem)
        self.rust = QTimer(self)
        self.rust.setSingleShot(True)
        self.rust.setInterval(int(rust_s * 1000))
        self.rust.timeout.connect(self._rust_om)
        self.rust.start()
        # Is de sessie weg (D-Bus gestopt: uitloggen, of het eind van een test), dan stoppen we ook. Qt zelf stopt
        # het programma dan niet, en zonder D-Bus valt er niets meer te doen.
        self.bus_klok = QTimer(self)
        self.bus_klok.setInterval(2000)
        self.bus_klok.timeout.connect(self._kijk_bus)
        self.bus_klok.start()
        threading.Thread(target=self._werk, daemon=True, name="bugos-files-dienst").start()

    # ----------------------------------------------------------- vragen
    def vraag(self, methode: str, uris: object, startup_id: object) -> None:
        """Een vraag van een app (via FileManager1): in de rij, en meteen terug. Hier geen bestandssysteem (zie boven):
        alleen een kopie van hoogstens MAX_URIS uri's."""
        try:
            lijst = list(uris)[:MAX_URIS]   # type: ignore[call-overload]
        except TypeError:
            lijst = []
        self.vragen.put((methode, lijst, schoon_token(startup_id)))
        self.rust.start()   # opnieuw tellen: na de laatste vraag pas stoppen

    def _werk(self) -> None:
        while True:
            methode, uris, token = self.vragen.get()
            try:
                taken, overgeslagen = maak_taken(methode, uris, token)
                log(f"{methode}: {len(taken)} map(pen)"
                    + (f", {overgeslagen} uri('s) niet te tonen" if overgeslagen else ""))
                for taak in taken:
                    self._doe(taak)
            except Exception:  # noqa: BLE001  één rare vraag mag de dienst niet laten vallen
                traceback.print_exc()
            finally:
                self.vragen.task_done()

    def _doe(self, taak: Taak) -> None:
        """Eerst de open vensters (het laatst gebruikte eerst): laat een ervan deze map zien, dan doet dat venster
        het. Dan een venster dat we net voor deze map startten en dat nog opstart: daar even op wachten. Anders een
        nieuw venster."""
        map_ = vensters_map()
        bericht = taak.bericht()
        gevraagd: set[str] = set()
        with self.slot:
            # Eerst onze eigen gestopte vensters opruimen (poll), zodat hun oude adres hieronder als 'weg' telt.
            self.kinderen = [(p, scope) for p, scope in self.kinderen if p.poll() is None]
        for adres in open_vensters(map_)[:MAX_VRAGEN]:
            gevraagd.add(adres)
            if _ja(vraag_venster(adres, bericht)):
                log("een open venster laat het zien")
                return
        with self.slot:
            pid, tot = self.onderweg.get(taak.map, (0, 0.0))
        while map_ is not None and pid and time.monotonic() < tot and self._leeft_kind(pid):
            adres = str(map_ / str(pid))
            if adres in gevraagd:
                break   # dat venster zei al nee (je ging er al ergens anders mee heen)
            if os.path.exists(adres):
                gevraagd.add(adres)
                if _ja(vraag_venster(adres, bericht)):
                    log("het venster dat net startte, laat het zien")
                    return
                break
            time.sleep(0.2)   # het venster start nog; zo meteen luistert het
        self._nieuw_venster(taak)

    def _leeft_kind(self, pid: int) -> bool:
        """Leeft dit venster nog? Een eigen kind vragen we aan subprocess (dat ruimt een gestopt kind ook meteen op;
        os.kill ziet een niet-opgeruimd kind nog als levend)."""
        with self.slot:
            for p, _scope in self.kinderen:
                if p.pid == pid:
                    return p.poll() is None
        return _leeft(pid)

    def _nieuw_venster(self, taak: Taak) -> None:
        nu = time.monotonic()
        with self.slot:
            # Opruimen wat oud is (een dienst die lang draait, houdt anders elke map ooit bij).
            self.onderweg = {m: (pid, tot) for m, (pid, tot) in self.onderweg.items() if tot > nu}
            self.kinderen = [(p, scope) for p, scope in self.kinderen if p.poll() is None]
            self.gestart = [x for x in self.gestart if nu - x < NIEUW_TIJD]
            if len(self.gestart) >= MAX_NIEUW:
                log(f"al {MAX_NIEUW} nieuwe vensters in {NIEUW_TIJD:.0f} seconden: deze vraag slaan we over")
                return
            self.gestart.append(nu)
        opdracht = eigen_plek([*_programma(), *taak.opdracht()])
        # Het startbewijs als omgevingsvariabele, zoals KDE een app start: op Wayland XDG_ACTIVATION_TOKEN (Qt
        # gebruikt hem als het venster voor het eerst verschijnt), op X11 DESKTOP_STARTUP_ID. Een oud bewijs van de
        # dienst zelf (van D-Bus meegekregen) gaat er eerst af.
        omgeving = {k: v for k, v in os.environ.items() if k not in ("XDG_ACTIVATION_TOKEN", "DESKTOP_STARTUP_ID")}
        if taak.token:
            wayland = bool(omgeving.get("WAYLAND_DISPLAY")) or omgeving.get("XDG_SESSION_TYPE") == "wayland"
            omgeving["XDG_ACTIVATION_TOKEN" if wayland else "DESKTOP_STARTUP_ID"] = taak.token
        try:
            # Foutmeldingen van het venster mogen mee naar het logboek; de rest niet.
            p = subprocess.Popen(opdracht, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, env=omgeving,
                                 start_new_session=True)
        except OSError as e:
            log(f"een nieuw venster starten lukte niet: {e.strerror or e}")
            return
        with self.slot:
            self.kinderen.append((p, opdracht[0] == "systemd-run"))
            self.onderweg[taak.map] = (p.pid, nu + ONDERWEG_TIJD)
        log("nieuw venster gestart")

    # -------------------------------------------------------- stoppen
    def _anderen_wachten(self) -> bool:
        """Wacht er nog iemand op onze naam? Dolphin (de bestandsbeheerder van KDE) vraagt hem bij elke start, en
        wacht dan in de rij zolang wij hem hebben. Lieten we hem los, dan werd Dolphin de bestandsbeheerder voor
        'Toon in map'; dus houden we hem vast zolang er iemand wacht."""
        bericht = QDBusMessage.createMethodCall("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                "org.freedesktop.DBus", "ListQueuedOwners")
        bericht.setArguments([DIENST])
        antwoord = self.bus.call(bericht, QDBus.CallMode.Block, 2000)
        if antwoord.type() != QDBusMessage.MessageType.ReplyMessage or not antwoord.arguments():
            return False
        namen = antwoord.arguments()[0] or []
        return any(n != self.bus.baseService() for n in namen)

    def _rust_om(self) -> None:
        """Een tijd geen vragen: stoppen, als dat kan. Niet als er nog werk is, als er een venster draait dat we niet
        in een eigen scope konden zetten (systemd zou het meenemen als wij stoppen), of als er iemand op de naam
        wacht. Eerst de naam loslaten, dan nog even luisteren: een vraag die net onderweg was, doen we nog."""
        if self.vragen.unfinished_tasks:
            self.rust.start()
            return
        with self.slot:
            self.kinderen = [(p, scope) for p, scope in self.kinderen if p.poll() is None]
            los = [p for p, scope in self.kinderen if not scope]
        if los or self._anderen_wachten():
            self.rust.start()
            return
        log("een tijd geen vragen: de dienst stopt (D-Bus start hem weer bij de volgende)")
        self.bus.unregisterService(DIENST)
        QTimer.singleShot(1000, self._stop)

    def _stop(self) -> None:
        if self.vragen.unfinished_tasks:
            QTimer.singleShot(500, self._stop)
            return
        QCoreApplication.quit()

    def _kijk_bus(self) -> None:
        if not self.bus.isConnected():
            log("de sessie (D-Bus) is weg: de dienst stopt")
            QCoreApplication.quit()


@ClassInfo({"D-Bus Interface": DIENST})
class FileManager1(QDBusAbstractAdaptor):
    """De drie vragen op D-Bus. Qt maakt hieruit ook de beschrijving (introspectie: busctl introspect). Een vraag met
    de verkeerde soort argumenten beantwoordt Qt zelf met een fout (UnknownMethod); die komt hier niet."""

    def __init__(self, dienst: Dienst):
        super().__init__(dienst)
        self.dienst = dienst

    def _vraag(self, methode: str, uris, startup_id) -> None:
        try:
            self.dienst.vraag(methode, uris, startup_id)
        except Exception:  # noqa: BLE001  de app krijgt altijd antwoord, en de dienst blijft
            traceback.print_exc()

    @Slot("QStringList", str)
    def ShowFolders(self, uris, startup_id) -> None:  # noqa: N802  (de naam staat in de afspraak)
        self._vraag("ShowFolders", uris, startup_id)

    @Slot("QStringList", str)
    def ShowItems(self, uris, startup_id) -> None:  # noqa: N802
        self._vraag("ShowItems", uris, startup_id)

    @Slot("QStringList", str)
    def ShowItemProperties(self, uris, startup_id) -> None:  # noqa: N802
        self._vraag("ShowItemProperties", uris, startup_id)


def dienst(argv: list[str]) -> int:
    """bugos-files --dbus: neem de naam org.freedesktop.FileManager1 en beantwoord vragen tot het stil is.
    Zonder vensters en zonder QtWidgets: snel gestart, weinig geheugen. Heeft een ander de naam al (D-Bus startte
    ons dubbel, of je startte het met de hand), dan stoppen we meteen: er is al een bestandsbeheerder."""
    app = QCoreApplication(list(argv))
    app.setApplicationName("bugos-files")
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        log("geen sessie (D-Bus) gevonden")
        return 1
    d = Dienst(bus)
    d.adapter = FileManager1(d)   # bewaren: de vragen zelf staan in Python
    # Eerst het object, dan pas de naam: een vraag die meteen na de naam binnenkomt, vindt het object dan al.
    if not bus.registerObject(OBJECT, d):
        log(f"het object {OBJECT} is al bezet")
        return 1
    if not bus.registerService(DIENST):
        log("een ander programma is al de bestandsbeheerder; deze dienst stopt")
        return 0
    log("klaar voor 'Toon in map'")
    return app.exec()
