"""BugOS Bestanden: waar je spullen staan en hoeveel ruimte ze innemen.

Jip-en-Janneke: hier staan de vaste plekken (Thuis, Documenten, Afbeeldingen, ...),
welke soorten bestanden er zijn (en hun kleurtje), en het tellen van hoe groot
een map is. Gedeeld door de andere bugos_files_*-stukjes.
"""

from __future__ import annotations

import os
import stat as _stat
import threading
from pathlib import Path

from bugos_base import visible_name
from bugos_ui import t
from bugos_drives import Schijf, mooie_maat
from bugos_file_kinds import KIND_OF
from bugos_files_silent import ask, drive_of, is_folder, places, real
from PySide6.QtCore import QStorageInfo, Qt


PAD_ROL = int(Qt.ItemDataRole.UserRole) + 1        # = QFileSystemModel.FilePathRole

# .jxl (JPEG XL) hoort er ook bij (C-05): dan heet een JPEG XL-foto net als elke andere foto zonder extensie, en
# krijgt hij een voorbeeldje als Qt hem kan lezen (de kimg_jxl-plug-in uit kf6-kimageformats van KDE). Kan Qt het
# niet, dan valt maak_voorbeeld terug op een voorbeeldje van KDE zelf of een papiertje met 'JXL'.
AFBEELDING = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg", ".avif", ".heic", ".ico",
              ".jxl"}
ODF = {".odt", ".ods", ".odp", ".odg"}
SOORTEN = {ext: (kind.colour, kind.sign) for ext, kind in KIND_OF.items()}   # extension -> (colour, sign): bugos_file_kinds
# De regel voor extensies in Bestanden (D-15, één regel, bewust gekozen):
#   - VERBORGEN bij gewone dingen die je alleen bekijkt of bewerkt: documenten, tabellen, presentaties, tekst,
#     webpagina's (.html, .htm), foto's, muziek en video. 'Recept.odt' heet gewoon 'Recept', zoals in Windows.
#   - ZICHTBAAR bij al het andere, en altijd bij wat iets kan doen of iets kan verstoppen: programma's en pakketten
#     (.exe, .msi, .deb, .rpm, .AppImage, .sh ...), archieven (.zip, .7z) en wat BugOS niet kent. Zo valt
#     'foto.jpg.exe' op: de laatste extensie (.exe) telt, en die wordt nooit verborgen (veiliger dan Windows, dat
#     ook .exe verbergt). Het tegeltje zegt het bovendien in een gekleurd labeltje (EXE, DEB).
# Eerst zag je .txt verborgen maar .html wel: dat leek willekeurig. .html hoort bij de gewone dingen.
VERBERG_EXT = AFBEELDING | ODF | {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".rtf", ".md",
                                  ".csv", ".html", ".htm",
                                  ".mp3", ".flac", ".ogg", ".wav", ".m4a", ".mp4", ".mkv", ".avi", ".mov", ".webm"}
# Nooit verbergen, ook niet als iemand ze ooit aan VERBERG_EXT toevoegt (de test kijkt dat na).
TOON_ALTIJD_EXT = {".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".deb", ".rpm", ".appimage", ".flatpak",
                   ".flatpakref", ".sh", ".run", ".desktop", ".zip", ".7z", ".rar", ".tar", ".gz", ".iso"}


def _extensions_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "files-extensions"


def read_extensions() -> bool:
    """'File name extensions' (View in Files): is the extension there behind every name?"""
    global _extensions
    try:
        _extensions = _extensions_file().read_text(encoding="utf-8").strip() == "shown"
    except (OSError, ValueError):
        _extensions = False
    return _extensions


def extensions_shown() -> bool:
    return read_extensions() if _extensions is None else _extensions


def keep_extensions(shown: bool) -> None:
    global _extensions
    _extensions, path = shown, _extensions_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_name(path.name + ".new")
        new.write_text("shown\n" if shown else "hidden\n", encoding="utf-8")
        new.replace(path)
    except OSError:
        pass   # not kept: the next window hides them again


_extensions: bool | None = None   # not read yet


def toon_naam(naam: str, is_map: bool) -> str:
    """'Recept.odt' wordt 'Recept'. Programma's, pakketten, archieven en onbekende bestanden houden hun extensie
    (veiliger; zie de regel bij VERBERG_EXT)."""
    p = Path(naam)
    ext = p.suffix.lower()
    if not is_map and ext in VERBERG_EXT and ext not in TOON_ALTIJD_EXT and p.stem and not extensions_shown():
        return visible_name(p.stem)
    return visible_name(naam)


# ================================================================ plekken ===

# Folders a filesystem makes for itself at the top of a drive, like Windows' 'System Volume Information': hidden in
# Files and the file picker unless 'Show hidden files' is on (Ctrl+H). lost+found is where a disk check (fsck) puts
# pieces of files it found; it belongs to the administrator, so you could not open it anyway.
SYSTEEM_MAPNAMEN = frozenset({"lost+found"})


def systeem_map(pad: str) -> bool:
    """Is this such a folder: one of SYSTEEM_MAPNAMEN, straight at the top of a drive (its parent is a mount point)?"""
    if os.path.basename(pad) not in SYSTEEM_MAPNAMEN:
        return False
    folder = os.path.dirname(pad) or "/"
    away = drive_of(folder)   # (a drive that can be silent is not asked)
    return str(real(folder)) == away if away else os.path.ismount(folder)


def thuis() -> Path:
    return Path.home()


def xdg_map(sleutel: str, standaard: str) -> Path:
    """Waar staat bijvoorbeeld 'Afbeeldingen'? Uit ~/.config/user-dirs.dirs (de taal van de gebruiker)."""
    bestand = Path(os.environ.get("XDG_CONFIG_HOME", thuis() / ".config")) / "user-dirs.dirs"
    try:
        for regel in bestand.read_text(encoding="utf-8").splitlines():
            if regel.startswith(f"XDG_{sleutel}_DIR="):
                waarde = regel.split("=", 1)[1].strip().strip('"').replace("$HOME", str(thuis()))
                pad = Path(waarde)
                if pad != thuis():
                    return pad
    except OSError:
        pass
    return thuis() / standaard


def plekken() -> list[tuple[str, str, str, Path]]:
    """(sleutel, naam, lijn-icoon, pad) voor de vaste plekken."""
    lijst = [("thuis", t("Thuis", "Home"), "huis", thuis())]
    for sleutel, xdg, std, nl, en, ic in (
        ("bureaublad", "DESKTOP", "Desktop", "Bureaublad", "Desktop", "computer"),
        ("documenten", "DOCUMENTS", "Documents", "Documenten", "Documents", "document"),
        ("afbeeldingen", "PICTURES", "Pictures", "Afbeeldingen", "Pictures", "foto"),
        ("muziek", "MUSIC", "Music", "Muziek", "Music", "muziek"),
        ("videos", "VIDEOS", "Videos", "Video's", "Videos", "film"),
        ("downloads", "DOWNLOAD", "Downloads", "Downloads", "Downloads", "download"),
    ):
        lijst.append((sleutel, t(nl, en), ic, xdg_map(xdg, std)))
    return lijst


# ================================================================ snelle toegang ===
# Folders you pin yourself (right-click > Pin to Quick access), like Quick access in Windows. Kept in GTK's bookmarks
# file, so file dialogs of other apps (Firefox, GTK apps) show them too. Lines we do not know (other URLs, labels)
# stay as they are.

def _bladwijzers() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gtk-3.0" / "bookmarks"


def _pad_van(regel: str) -> Path | None:
    from urllib.parse import unquote, urlparse
    url = regel.strip().split(" ", 1)[0]
    if not url.startswith("file://"):
        return None
    return Path(unquote(urlparse(url).path))


def vastgezet() -> list[Path]:
    """Pinned folders, in the order you pinned them. Only folders that are there now (a USB stick that is out: not
    shown), and not the places that are always in the sidebar (Home, Documents, ...)."""
    try:
        regels = _bladwijzers().read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    vast = {p for _s, _n, _i, p in plekken()}
    uit: list[Path] = []
    for regel in regels:
        pad = _pad_van(regel)
        try:
            if pad and pad not in vast and pad not in uit and is_folder(pad):
                uit.append(pad)
        except OSError:
            continue
    return uit


def zet_vast(pad: Path, vast: bool = True) -> bool:
    """Pin (vast=True) or unpin a folder. False if the bookmarks file could not be written."""
    bestand = _bladwijzers()
    try:
        regels = bestand.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        regels = []
    except (OSError, UnicodeDecodeError):
        return False
    pad = Path(pad)
    regels = [r for r in regels if r.strip() and _pad_van(r) != pad]
    if vast:
        regels.append(pad.as_uri())
    try:
        bestand.parent.mkdir(parents=True, exist_ok=True)
        nieuw = bestand.with_name(bestand.name + ".nieuw")
        nieuw.write_text("".join(r + "\n" for r in regels), encoding="utf-8")
        os.replace(nieuw, bestand)   # in one go: a full disk never leaves half a file
    except OSError:
        return False
    return True


def is_vast(pad: Path) -> bool:
    return Path(pad) in vastgezet()


def plek_namen() -> dict[str, str]:
    """Pad -> naam uit de zijbalk ('Pictures' heet 'Afbeeldingen'), zoals Windows dat ook laat zien. Alleen
    wat je ziet: de map zelf houdt zijn echte naam (en zo heet hij ook als je hem een andere naam geeft)."""
    return {str(p): n for sleutel, n, _ic, p in plekken() if sleutel != "thuis" and p.name != n}


def bijzondere_mappen() -> dict[str, str]:
    """Pad -> lijn-icoon, zodat 'Documenten' ook in het overzicht een eigen tekentje krijgt."""
    return {str(p): ic for sleutel, _n, ic, p in plekken() if sleutel != "thuis"}


# ================================================================ ruimte tellen ===
# Eén manier van tellen voor heel Bestanden, precies zoals 'du -s -x' (de schijfruimte, niet de 'grootte' van een
# bestand): een leeg 'sparse' bestand neemt niets in, een bestand met meer namen (hardlinks, zoals in Flatpak) telt
# één keer, en we blijven op het apparaat waar we begonnen (geen andere schijf, netwerkmap, /proc of btrfs-subvolume
# die er toevallig in hangt). Een snelkoppeling volgen we nooit (die van ~/.wine/dosdevices wijst naar /).
# tools/test_native_tools.py vergelijkt de uitkomst met de echte du.

_OPEN_MAP = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


class Afgebroken(Exception):
    """Het tellen is gestopt (je verliet de pagina, of het venster ging dicht). Een halve telling mag nooit als
    uitslag gelden: dan stond er tien minuten een te klein getal."""


def tel_map(pad: Path | str, apparaat: int, gezien: set[tuple[int, int]], koppel: frozenset[str] | set[str] = frozenset(),
            stop: threading.Event | None = None) -> int:
    """Hoeveel ruimte alles ín deze map inneemt (de map zelf niet: die telt wie hem tegenkwam).

    apparaat: alleen wat op dit apparaat (st_dev) staat telt; een map op een ander apparaat wordt niet geopend.
    gezien: (apparaat, inode) van bestanden met meer namen die al geteld zijn; deel hem tussen tellingen die samen
    één totaal geven (dan telt een hardlink tussen twee mappen ook één keer, net als 'du map1 map2').
    koppel: plekken waar iets anders aan hangt (een netwerkmap, een tweede schijf). Die worden niet eens bekeken: een
    netwerkmap die niet meer antwoordt, laat elke 'stat' anders voor altijd wachten.
    stop: gaat die aan, dan stopt het tellen meteen (de uitkomst is dan te klein: kijk zelf naar stop).

    Elke map wordt via een eigen 'fd' gelezen (O_NOFOLLOW): dan kijkt stat alleen naar de naam in die map (geen heel
    pad opzoeken, een derde sneller) en kan een map die intussen een snelkoppeling werd, ons nergens anders heen
    sturen."""
    totaal, rij = 0, [os.fspath(pad)]
    # Alleen in de mappen waar een koppelpunt in zit, hoeven we elke naam na te kijken (dat scheelt veel werk).
    ouders = {os.path.dirname(k) for k in koppel}
    while rij:
        if stop is not None and stop.is_set():
            break
        map_ = rij.pop()
        try:
            fd = os.open(map_, _OPEN_MAP)
        except OSError:
            continue   # geen toestemming, of net weg: tellen wat we wel kunnen (net als du)
        try:
            nakijken = map_ in ouders
            with os.scandir(fd) as inhoud:
                for e in inhoud:
                    if nakijken and os.path.join(map_, e.name) in koppel:
                        continue
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if st.st_dev != apparaat:
                        continue   # een andere schijf of subvolume die hier hangt: niet meetellen, niet in
                    if _stat.S_ISDIR(st.st_mode):
                        rij.append(os.path.join(map_, e.name))
                    elif st.st_nlink > 1:
                        sleutel = (st.st_dev, st.st_ino)
                        if sleutel in gezien:
                            continue   # dit bestand (met een andere naam) is al geteld
                        gezien.add(sleutel)
                    totaal += st.st_blocks * 512   # ook mappen en snelkoppelingen nemen een blokje in, zoals bij du
        except OSError:
            pass
        finally:
            os.close(fd)
    return totaal


def mapgrootte(pad: Path) -> int:
    """Hoeveel ruimte gebruikt deze map, met alles erin (zoals 'du -s -x')? 0 als hij er niet is."""
    try:
        st = os.stat(pad, follow_symlinks=False)
    except OSError:
        return 0
    if not _stat.S_ISDIR(st.st_mode):
        return st.st_blocks * 512
    return st.st_blocks * 512 + tel_map(pad, st.st_dev, set())


def voorbeeld_ruimte() -> list[int] | None:
    """Voor foto's: BUGOS_RUIMTE=totaal,vrij,afbeeldingen,videos,documenten,muziek,downloads (in bytes)."""
    try:
        getallen = [int(float(x)) for x in os.environ.get("BUGOS_RUIMTE", "").split(",") if x.strip()]
    except ValueError:
        return None
    return getallen if len(getallen) == 7 else None


def eigen_ruimte() -> tuple[int, int]:
    """(totaal, vrij) van de schijf waar je eigen bestanden op staan."""
    nep = voorbeeld_ruimte()
    if nep:
        return nep[0], nep[1]
    info = QStorageInfo(str(thuis()))
    return max(info.bytesTotal(), 0), max(info.bytesAvailable(), 0)


RUIMTE_SOORTEN = (  # (sleutel uit plekken(), kleur)
    ("afbeeldingen", "accent"), ("videos", "#0EA5A4"), ("documenten", "#2F7BF5"),
    ("muziek", "#E2457A"), ("downloads", "#8B5CF6"),
)


def schijf_van(pad: Path, lijst: list[Schijf]) -> Schijf | None:
    """Op welke (open) schijf staat deze map? De diepste wint."""
    beste = None
    for s in lijst:
        if s.wortel and zit_in(pad, Path(s.wortel)) and (beste is None or len(s.wortel) > len(beste.wortel)):
            beste = s
    return beste


_free: dict[Path, str] = {}   # per folder what vrije_ruimte said the last time


def vrije_ruimte(pad: Path) -> str:
    sample = voorbeeld_ruimte()
    if sample:
        return mooie_maat(sample[1])
    info = ask(pad, os.statvfs)
    if info is not None:   # (else the drive is slow, or does not answer)
        _free[pad] = mooie_maat(info.f_bavail * info.f_frsize) if isinstance(info, os.statvfs_result) else ""
    return _free.get(pad, "")


def zit_in(kind: Path, ouder: Path, exact: bool = False) -> bool:
    """exact: also ask a drive that can be silent about the shortcuts on it. Never in the window: that would wait for it."""
    where = os.path.realpath if exact else real
    return Path(where(kind)).is_relative_to(where(ouder))
