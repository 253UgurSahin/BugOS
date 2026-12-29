"""BugOS Bestanden: veilige acties met je bestanden.

Jip-en-Janneke: nooit iets overschrijven ('Naam (2).jpg'), weggooien gaat naar de
prullenbak (zodat het terug kan), en kopiëren of verplaatsen gebeurt op de
achtergrond, zonder halve kopieën als het misgaat.
"""

from __future__ import annotations

import ctypes
import errno
import fcntl
import os
import re
import shutil
import signal
import stat
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from bugos_ui import t
from bugos_base import fit_name, is_damaged, real_name, split_ending, thread_run
from bugos_drives import koppelingen
from bugos_files_plekken import VERBERG_EXT, thuis, toon_naam, visible_name, zit_in
from bugos_files_silent import GONE, drive_of, is_folder, real
from PySide6.QtCore import QStorageInfo, QThread, QUrl, Signal


# ========================================================= veilige acties ===

_RENAME_NOREPLACE = 1


def hernoem_veilig(van: Path, naar: Path) -> Path:
    """Hernoem zonder ooit iets te overschrijven, ook als er intussen iets met die naam kwam (een tweede venster dat
    een bestand met dezelfde naam verplaatst, een download): dan een vrije naam (U384). Geeft de echte nieuwe plek."""
    return _although_read_only(van, lambda: _hernoem_veilig(van, naar))


def _hernoem_veilig(van: Path, naar: Path) -> Path:
    for _ in range(50):
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            fn = libc.renameat2
        except (OSError, AttributeError):
            fn = None
        if fn is not None:
            AT = -100   # AT_FDCWD
            if fn(AT, os.fsencode(str(van)), AT, os.fsencode(str(naar)), _RENAME_NOREPLACE) == 0:
                return naar
            fout = ctypes.get_errno()
            if fout == errno.EEXIST:
                naar = vrije_naam(naar)
                continue
            if fout not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):
                raise OSError(fout, os.strerror(fout), str(van))
        # Kan deze schijf het niet in één keer (sommige FAT-sticks): dan vlak ervoor nog eens kijken.
        if os.path.lexists(naar):
            naar = vrije_naam(naar)
            continue
        os.rename(van, naar)
        return naar
    raise OSError(errno.EEXIST, os.strerror(errno.EEXIST), str(naar))


def _although_read_only(folder: Path, rename) -> Path:
    """Move a folder of yours, also when it is read-only (it came from a CD, or from an archive): Linux only allows that
    when you may write in it. It keeps its rights. rename() gives the new place."""
    try:
        return rename()
    except PermissionError:
        rights = _may_write(folder)
        if rights is None:
            raise
    try:
        new = rename()
    except OSError:
        os.chmod(folder, rights)
        raise
    os.chmod(new, rights)
    return new


def _may_write(path: Path, files: bool = False) -> int | None:
    """Give yourself the right to change a folder of yours (files: or a file) that is read-only. Returns the rights it
    had, or None when nothing changed: you already may, or it is not yours."""
    try:
        st = os.lstat(path)
        need = 0o700 if stat.S_ISDIR(st.st_mode) else 0o600 if files and stat.S_ISREG(st.st_mode) else 0
        if st.st_mode & need == need or st.st_uid != os.geteuid():
            return None
        os.chmod(path, stat.S_IMODE(st.st_mode) | need)
    except OSError:
        return None
    return stat.S_IMODE(st.st_mode)


def _may_write_all(top: Path, files: bool = False) -> bool:
    """The same for everything in a folder. True: something changed."""
    changed = _may_write(top, files) is not None
    for root, dirs, names in top.walk():   # from the top down: only then can we look into the next folder
        for name in dirs + (names if files else []):
            changed = _may_write(root / name, files) is not None or changed
    return changed


def _own_drive(path: Path) -> Path:
    """What to ask about the drive that this is on. For a shortcut that is its folder: it can lead to a drive that does not answer."""
    return path.parent if path.is_symlink() else path


def _on_read_only_drive(path: Path) -> bool:
    """Is this on a CD, a DVD, an ISO file? Everything there is read-only, but not because somebody wanted that."""
    try:
        return bool(os.statvfs(_own_drive(path)).f_flag & os.ST_RDONLY)
    except OSError:
        return False


# Drives that do not remember which files are programs: Linux shows every file there as one (on FAT only .exe, .com and .bat).
NO_PROGRAM_MARK = {"exfat", "vfat", "msdos", "ntfs", "ntfs3", "fuseblk", "cifs", "smb3"}


def _marks_every_file(path: Path) -> bool:
    """Is this on such a drive? From the kernel's own list, by the number of the drive."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if not st.st_mode & 0o111:
        return False   # a file without the mark: no need to look
    number = f"{os.major(st.st_dev)}:{os.minor(st.st_dev)}"
    return any(k.nummer == number and k.soort in NO_PROGRAM_MARK for k in koppelingen())


def is_program(path: Path) -> bool:
    """Is this really a program, whatever its mark says: an ELF file, or a script (#!)?"""
    try:
        with open(path, "rb") as f:
            start = f.read(4)
    except OSError:
        return False
    return start == b"\x7fELF" or start[:2] == b"#!"


def _unmark(copy: Path, name: str) -> None:
    """Only a real program in this copy stays marked as one. Never a launcher (.desktop): with the mark it starts from the
    desktop without a question. name: what 'copy' is called, as it has a hidden name now."""
    files = [(copy, name)]
    if is_real_dir(copy):
        files = [(root / n, n) for root, _dirs, names in copy.walk() for n in names]
    for path, called in files:
        try:
            mode = os.lstat(path).st_mode
            if stat.S_ISREG(mode) and mode & 0o111 and (called.lower().endswith((".desktop", ".kdelnk")) or not is_program(path)):
                os.chmod(path, stat.S_IMODE(mode) & ~0o111)
        except OSError:
            pass   # copied to another drive that cannot remember it


def vrije_naam(doel: Path) -> Path:
    """Bestaat 'doel' al? Dan 'Naam (2).jpg', 'Naam (3).jpg', ... Nooit iets overschrijven."""
    if not os.path.lexists(doel):   # (a shortcut is there; what it points to can be on a drive that does not answer)
        return doel
    stam, ext = (doel.name, "") if is_folder(doel) else split_ending(doel.name)
    longest = max(255, len(os.fsencode(doel.name)))   # a stick from Windows can have longer names than 255 bytes
    i = 2
    while True:
        kandidaat = doel.with_name(fit_name(stam, ext, f" ({i})", longest))
        if not os.path.lexists(kandidaat):
            return kandidaat
        i += 1


def prullenbak() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", thuis() / ".local" / "share")) / "Trash"


def zelfde_schijf(a: Path, b: Path) -> bool:
    """Staat 'a' zelf op dezelfde schijf als 'b'? Bij een snelkoppeling telt waar de koppeling staat,
    niet waar hij naar wijst (die gaat gewoon naar de prullenbak, ook als hij naar een stick wijst)."""
    try:
        return os.lstat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


# Een naam mag 255 bytes zijn; het info-bestand heet "<naam>.trashinfo" (10 bytes langer). Bij een heel
# lange naam korten we de naam in de prullenbak in (de extensie blijft); Path= houdt de echte naam (U076).
_MAX_NAAM = 255 - len(".trashinfo")


def _prullenbak_naam(stam: str, ext: str, achter: str) -> str:
    return fit_name(stam, ext, achter, _MAX_NAAM)


def drives_inside(folder: Path, places: list[str] | None = None) -> list[Path]:
    """Where other drives are open in this folder, or on the folder itself: a cloud or network drive (rclone, sshfs, a
    NAS), a second drive. From the kernel's own list, so no drive has to answer; a btrfs subvolume is an ordinary folder
    and does not count. places: that list (open_places), read once for many folders."""
    if os.path.islink(folder):
        return []
    real = os.path.join(os.path.realpath(folder.parent), folder.name)
    return [folder / place[len(real) + 1:] for place in (open_places() if places is None else places)
            if place == real or place.startswith(real + "/")]


def open_places() -> list[str]:
    return [k.plek for k in koppelingen()]


def drive_inside_reason() -> str:
    return t("er is een schijf open in deze map", "a drive is open in this folder")


def delete_tree(folder: Path, places: list[str] | None = None) -> None:
    """Delete a folder for good, unless a drive is open in it: then the files on that drive would be deleted with it."""
    if drives_inside(folder, places):
        raise OSError(errno.EBUSY, drive_inside_reason(), str(folder))
    try:
        shutil.rmtree(folder)
    except PermissionError:
        if not _may_write_all(folder):   # a folder of yours in it is read-only (it came from a CD, or from an archive)
            raise
        shutil.rmtree(folder)


def naar_prullenbak(pad: Path) -> tuple[Path, Path]:
    """Zet iets in de prullenbak (volgens de freedesktop-afspraak, dus ook KDE ziet het).

    Geeft (plek in de prullenbak, .trashinfo-bestand) terug, zodat het terug kan.
    """
    if drives_inside(pad):   # the drive would move into the trash with it, and Empty trash would delete what is on it
        raise OSError(errno.EBUSY, drive_inside_reason(), str(pad))
    bak = prullenbak()
    (bak / "files").mkdir(parents=True, exist_ok=True)
    (bak / "info").mkdir(parents=True, exist_ok=True)
    stam, ext = (pad.name, "") if is_real_dir(pad) else split_ending(pad.name)
    naam, i = _prullenbak_naam(stam, ext, ""), 2
    while True:
        info = bak / "info" / f"{naam}.trashinfo"
        try:  # naam vastleggen: maak het info-bestand als eerste, alleen als het nog niet bestaat
            fd = os.open(info, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            naam = _prullenbak_naam(stam, ext, f" ({i})")
            i += 1
            continue
        if os.path.lexists(bak / "files" / naam):
            os.close(fd)
            info.unlink(missing_ok=True)
            naam = _prullenbak_naam(stam, ext, f" ({i})")
            i += 1
            continue
        doel = bak / "files" / naam
        try:   # the writing too: a full drive left an empty file behind in the trash (B205)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write("[Trash Info]\n")
                f.write(f"Path={urllib.parse.quote(os.fsencode(pad.absolute()))}\n")   # (a name need not be UTF-8)
                f.write(f"DeletionDate={datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n")
            _although_read_only(pad, lambda: os.rename(pad, doel) or doel)
        except OSError:
            info.unlink(missing_ok=True)
            raise
        return doel, info


def lees_herkomst(info: Path) -> Path | None:
    try:
        for regel in info.read_bytes().splitlines():
            if regel.startswith(b"Path="):
                return Path(os.fsdecode(urllib.parse.unquote_to_bytes(regel[5:].strip())))
    except OSError:
        pass
    return None


def terugzetten(bestand: Path, info: Path) -> Path:
    """Zet iets uit de prullenbak terug waar het stond (of ernaast, als daar al iets staat)."""
    herkomst = lees_herkomst(info) or (thuis() / bestand.name)
    doel = vrije_naam(herkomst)
    doel.parent.mkdir(parents=True, exist_ok=True)
    try:
        doel = hernoem_veilig(bestand, doel)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        shutil.move(str(bestand), str(doel))
    info.unlink(missing_ok=True)
    return doel


def prullenbak_inhoud() -> list[tuple[Path, Path, Path | None]]:
    """(bestand, info, herkomst) van alles in de prullenbak, nieuwste eerst."""
    bak = prullenbak()
    uit = []
    for info in (bak / "info").glob("*.trashinfo"):
        bestand = bak / "files" / info.name[: -len(".trashinfo")]
        if os.path.lexists(bestand):
            uit.append((bestand, info, lees_herkomst(info)))
    uit.sort(key=lambda x: x[1].stat().st_mtime if x[1].exists() else 0, reverse=True)
    return uit


def voorbeeld_namen() -> dict[str, set[str]]:
    """Welke voorbeeldjes er zijn, per maat-map. Eén keer lezen voor een hele prullenbak, niet per ding (U269)."""
    cache = Path(os.environ.get("XDG_CACHE_HOME", thuis() / ".cache")) / "thumbnails"
    bestaand = {}
    for maat in ("normal", "large", "x-large", "xx-large"):
        try:
            namen = set(os.listdir(cache / maat))
        except OSError:
            continue
        if namen:
            bestaand[maat] = namen
    return bestaand


def vergeet_voorbeelden(pad: Path, echt: Path | None = None, bestaand: dict[str, set[str]] | None = None) -> None:
    """Haal de bewaarde voorbeeldjes (~/.cache/thumbnails) weg van iets wat echt weg is: daarin staan een
    verkleinde foto én de naam van het bestand (U244). pad is waar het stond; echt is waar het nu nog is (in de
    prullenbak): ook van die plek kan een voorbeeldje zijn gemaakt (de prullenbak met tegels) (U255).
    Alleen weghalen wat er echt is (U256); bestaand: de lijst van voorbeeld_namen(), één keer gelezen (U269)."""
    import hashlib
    cache = Path(os.environ.get("XDG_CACHE_HOME", thuis() / ".cache")) / "thumbnails"
    if bestaand is None:
        bestaand = voorbeeld_namen()
    if not any(bestaand.values()):
        return
    plekken = [pad] + ([echt] if echt is not None else [])
    bron = echt or pad
    if is_real_dir(bron):
        for wortel, _mappen, bestanden in bron.walk():
            deel = wortel.relative_to(bron)
            for b in bestanden:
                plekken.append(pad / deel / b)
                if echt is not None:
                    plekken.append(echt / deel / b)
    for p in plekken:
        uri = QUrl.fromLocalFile(str(p)).toString(QUrl.ComponentFormattingOption.FullyEncoded)
        naam = hashlib.md5(uri.encode()).hexdigest() + ".png"
        for maat, namen in bestaand.items():
            if naam in namen:
                try:
                    (cache / maat / naam).unlink(missing_ok=True)
                except OSError:
                    pass
                namen.discard(naam)


def prullenbak_legen() -> int:
    """Gooi alles in de prullenbak echt weg. Geeft terug hoeveel dingen niet weg konden.

    Het info-bestand gaat pas weg als het ding zelf weg is: wat niet weg kon, blijft dus gewoon
    zichtbaar in de prullenbak (en neemt niet stiekem ruimte in)."""
    bak = prullenbak()
    mislukt = 0
    places = open_places()

    def weg(p: Path) -> bool:
        try:
            if is_real_dir(p):
                delete_tree(p, places)
            else:
                p.unlink(missing_ok=True)
            return True
        except OSError:
            return False

    voorbeelden = None
    if (bak / "info").is_dir():
        for info in (bak / "info").glob("*.trashinfo"):
            ding = bak / "files" / info.name[: -len(".trashinfo")]
            herkomst = lees_herkomst(info)
            if herkomst is not None and not drives_inside(ding, places):
                if voorbeelden is None:
                    voorbeelden = voorbeeld_namen()
                vergeet_voorbeelden(herkomst, ding, voorbeelden)
            if weg(ding):
                info.unlink(missing_ok=True)
            else:
                mislukt += 1
    if (bak / "files").is_dir():  # losse dingen zonder info-bestand
        for p in (bak / "files").iterdir():
            if not (bak / "info" / f"{p.name}.trashinfo").exists() and not weg(p):
                mislukt += 1
    return mislukt


# Een USB-stick (FAT/exFAT) kent niet alles wat je computer kent. Dat zijn geen echte fouten:
# - een naam met : ? * " < > | (of te lang): dat ene bestand kan er niet op, de rest wel;
# - een bestand groter dan 4 GB op FAT32;
# - een snelkoppeling (symlink): die kan zo'n stick niet bewaren;
# - de rechten (wie mag lezen, chmod): die kan zo'n stick niet onthouden. De inhoud staat er dan gewoon.
# Nor is one thing in a folder that nobody can copy: a file you may not read, a socket or a pipe of a program. It stays
# behind with its name and the reason, and the rest is copied.
NAAM_FOUTEN = (errno.EINVAL, errno.EILSEQ, errno.ENAMETOOLONG)
RECHTEN_FOUTEN = (errno.EPERM, errno.ENOTSUP, errno.EACCES)


class KopieFout(OSError):
    """Een echte fout bij het kopiëren, met de uitleg al in gewone woorden (in strerror)."""


def _foutnummer(tekst: str) -> int | None:
    """copytree bewaart van elke fout alleen de tekst ('[Errno 22] Invalid argument: ...'): haal het nummer eruit."""
    m = re.match(r"\[Errno (\d+)\]", tekst)
    return int(m.group(1)) if m else None


def _reden(nummer: int | None, bron: str) -> str | None:
    """Waarom kon dit ene ding niet mee? None = een echte fout (schijf vol, stick eruit)."""
    try:
        mode = os.lstat(bron).st_mode
    except OSError:
        mode = 0
    if mode and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
        return t("een speciaal bestand van een programma, en dat kan niet gekopieerd worden",
                 "a special file of a program, which cannot be copied")
    if nummer == errno.ENAMETOOLONG:
        return fout_uitleg(nummer)
    if nummer in NAAM_FOUTEN and is_damaged(bron):
        return t("de naam is beschadigd", "the name is damaged")   # (Files has Repair names in that folder)
    if nummer in NAAM_FOUTEN:
        return t("de naam heeft een teken dat deze schijf niet kent (zoals : ? * of \")",
                 "the name has a character this drive does not allow (like : ? * or \")")
    if nummer == errno.EFBIG:
        return t("groter dan 4 GB, en dat past niet op deze schijf", "larger than 4 GB, which this drive cannot store")
    if nummer in RECHTEN_FOUTEN and os.path.islink(bron):
        return t("een snelkoppeling, en die kan deze schijf niet bewaren", "a shortcut, which this drive cannot store")
    if nummer in RECHTEN_FOUTEN and not os.access(bron, os.R_OK | (os.X_OK if stat.S_ISDIR(mode) else 0)):
        return t("je hebt geen toestemming om het te lezen", "you do not have permission to read it")
    return None


def fout_uitleg(nummer: int | None) -> str:
    """Why something failed, in ordinary words."""
    if nummer == errno.ENOSPC:
        return t("de schijf is vol", "the drive is full")
    if nummer in (errno.EIO, errno.ENODEV, errno.ENXIO, errno.ENOENT):
        return t("de schijf reageert niet meer (is hij eruit gehaald?)", "the drive stopped responding (was it unplugged?)")
    if nummer in GONE:
        return t("de schijf reageert niet", "the drive is not responding")
    if nummer in (errno.EACCES, errno.EPERM):
        return t("geen toestemming", "permission denied")
    if nummer == errno.EROFS:
        return t("de schijf is alleen-lezen", "the drive is read-only")
    if nummer == errno.ENAMETOOLONG:
        return t("de naam is te lang voor deze schijf", "the name is too long for this drive")
    return os.strerror(nummer) if nummer else t("er ging iets mis", "something went wrong")


def leesbare_fout(nummer: int | None, wat: str) -> str:
    """Een fout in gewone woorden, zonder Python-lijstjes."""
    uitleg = fout_uitleg(nummer)
    return t(f"'{wat}' lukte niet: {uitleg}.", f"'{wat}' did not work: {uitleg}.")


def name_error(e: OSError) -> str:
    """Waarom een naam niet kon, in gewone woorden (niet 'Invalid argument') (U508)."""
    if e.errno in NAAM_FOUTEN:
        if e.errno == errno.ENAMETOOLONG:
            return t("de naam is te lang", "the name is too long")
        return t("de naam heeft een teken dat deze schijf niet kent (zoals : ? * of \")",
                 "the name has a character this drive does not allow (like : ? * or \")")
    if e.errno in RECHTEN_FOUTEN:
        return t("je mag hier niets veranderen", "you may not change anything here")
    if e.errno in (errno.ENOSPC, errno.EROFS, errno.EIO):
        return fout_uitleg(e.errno)
    return e.strerror or t("er ging iets mis", "something went wrong")


def give_new_name(oud: Path, ask) -> tuple[Path | None, str]:
    """Rename, in Files and on the desktop: ask for another name (ask: vraag_tekst) and give it. Returns the new path, and
    what went wrong in plain words ("" when nothing did); no path and no words: cancelled, or the name it had."""
    now = visible_name(oud.name)   # (as long as the name itself; real_name turns the marks back)
    folder = is_folder(oud)
    verborgen_ext = not folder and toon_naam(oud.name, False) != now
    nieuw = ask(t("Naam wijzigen", "Rename"), t("Nieuwe naam:", "New name:"), now,
                ok=t("Naam wijzigen", "Rename"), kies_tot=None if folder else len(split_ending(oud.name)[0]))
    nieuw = real_name(nieuw or "", oud.name).strip()
    if not nieuw or nieuw == oud.name:
        return None, ""
    # De tegel laat 'Recept' zien zonder '.odt': typ je 'Taart', dan wordt het 'Taart.odt', niet een bestand
    # zonder soort (U507).
    # Eerst controleren, dan pas de extensie erbij: anders werd '..' het verborgen '...odt' (U515).
    if "/" in nieuw or nieuw.strip(".") == "":
        return None, t("Een naam mag geen / bevatten en niet alleen uit punten bestaan.",
                       "A name cannot contain / or be only dots.")
    # 'Taart v1.2' of 'Brief Dr. Jansen' hebben ook een punt, maar geen echte extensie: dan ook .odt erbij (U515).
    # Maar een echte andere extensie die je zelf typt (.html, .sh, .json) laten we staan (U527).
    nieuwe_ext = Path(nieuw).suffix
    echte_ext = bool(nieuwe_ext) and nieuwe_ext.lower() in VERBERG_EXT or \
        (1 < len(nieuwe_ext) <= 6 and nieuwe_ext[1:].isalnum() and not nieuwe_ext[1:].isdigit())
    if verborgen_ext and not echte_ext:
        nieuw += oud.suffix
        if nieuw == oud.name:
            return None, ""
    doel = oud.with_name(nieuw)
    # Op een USB-stick (FAT/exFAT) zijn Foto.JPG en Foto.jpg hetzelfde bestand: dan is het
    # alleen andere hoofdletters, en dat mag gewoon. (Two shortcuts to one file are not the same: same_item.)
    alleen_hoofdletters = nieuw.lower() == oud.name.lower() and same_item(oud, doel)
    if os.path.lexists(doel) and not alleen_hoofdletters:
        return None, t(f"Er staat al iets met de naam '{nieuw}'.", f"Something named '{nieuw}' already exists.")
    try:
        oud.rename(doel)
    except OSError as e:
        reden = name_error(e)
        return None, t(f"Naam wijzigen lukte niet: {reden}.", f"Rename failed: {reden}.")
    return doel, ""


def _bad_name(name: str) -> str:
    # '.' made a folder next to this one, '..' a hidden one (U509).
    return t("Een naam mag geen / bevatten en niet alleen uit punten bestaan.",
             "A name cannot contain / or be only dots.") if "/" in name or name.strip(".") == "" else ""


def make_folder(folder: Path, ask) -> tuple[Path | None, str]:
    """New folder, in Files and on the desktop: ask for the name (ask: vraag_tekst) and make it. Returns its path, and what
    went wrong in plain words; no path and no words: cancelled."""
    name = ask(t("Nieuwe map", "New folder"), t("Naam van de map:", "Folder name:"),
               t("Nieuwe map", "New folder"), ok=t("Maken", "Make"))
    if not name:
        return None, ""
    if wrong := _bad_name(name):
        return None, wrong
    made = vrije_naam(folder / name)
    try:
        made.mkdir()
    except OSError as e:
        reason = name_error(e)
        return None, t(f"De map maken lukte niet: {reason}.", f"Could not make the folder: {reason}.")
    return made, ""


def make_text_file(folder: Path, ask) -> tuple[Path | None, str]:
    """An empty text file, like New > Text Document in Windows (C-02). First the name, with 'New text file' selected
    (without .txt), so you type your own at once; Cancel makes nothing. A name without a kind gets .txt. Is there one
    with that name, then '(2)' comes after it: a file that exists is never emptied."""
    standard = t("Nieuw tekstbestand", "New text file")
    name = ask(standard, t("Naam van het bestand:", "File name:"), f"{standard}.txt", ok=t("Maken", "Make"),
               kies_tot=len(standard))
    if not name:
        return None, ""
    if wrong := _bad_name(name):
        return None, wrong
    if not Path(name).suffix:
        name += ".txt"
    made = vrije_naam(folder / name)
    try:
        with open(made, "x", encoding="utf-8"):   # 'x': never over something that got this name just now
            pass
    except OSError as e:
        reason = name_error(e)
        return None, t(f"Het bestand maken lukte niet: {reason}.", f"Could not make the file: {reason}.")
    return made, ""


def with_counts(fout: str, gelukt: int, n_done: int, verplaats: bool) -> str:
    """Niet alleen de laatste fout: hoeveel er wel en niet mee zijn, zodat je weet wat er mist (U103)."""
    if not fout or n_done <= 1:
        return fout
    klaar = t("verplaatst", "moved") if verplaats else t("gekopieerd", "copied")
    return t(f"{gelukt} van {n_done} {klaar}, {n_done - gelukt} niet. {fout}",
             f"{gelukt} of {n_done} {klaar}, {n_done - gelukt} not. {fout}")


class NotDeleted(str):
    """Why something stayed after a move to another drive, when it did go along: the copy is there, only the original
    could not be deleted (an SD card with its lock on, a CD)."""


# How many bytes a job has copied, for the progress in the window ("1.2 GB of 4.8 GB"). Per thread: the job (Klus)
# sets its own counter in its own thread, so the copy functions below keep their arguments (tests and other code call
# them directly) and two windows that copy at the same time never count each other's bytes.
_COUNTER = threading.local()


def _count_bytes(n: int) -> None:
    """Report n more bytes copied to the job that runs in this thread (if any)."""
    on_bytes = getattr(_COUNTER, "on_bytes", None)
    if on_bytes is not None and n > 0:
        on_bytes(n)


def _kopieer_bestand(bron: Path, doel: Path, stop=None) -> None:
    """Eén bestand kopiëren met inhoud en datum. Kan de schijf de rechten niet bewaren, dan is dat goed zo.
    stop: dan in stukken, zodat 'Stoppen' ook midden in een grote film werkt (U115)."""
    _no_special_file(bron)
    if bron.is_symlink():
        os.symlink(os.readlink(bron), doel)   # (copyfile() would ask what it points to: see _own_drive)
    elif stop is None:
        shutil.copyfile(bron, doel)
        _count_bytes(os.lstat(bron).st_size)
    else:
        with open(bron, "rb") as van, open(doel, "wb") as naar:
            _copy_contents(van.fileno(), naar.fileno(), stop, _keep_holes(bron, doel))
    try:
        shutil.copystat(bron, doel, follow_symlinks=False)
    except OSError as e:
        if e.errno not in RECHTEN_FOUTEN:
            raise


# Drives that keep the empty parts of a file empty, and of which Linux knows for sure where those are. Not NTFS: a file that
# Windows compressed can look empty there. Not a network drive: some of those only write from the start to the end.
_KEEPS_HOLES = ("btrfs", "ext4", "xfs", "f2fs", "tmpfs", "overlay")


def _keep_holes(source: Path, target: Path) -> bool:
    """Has this file empty parts that take no space (the disk of a virtual machine is mostly empty), and can they stay so on
    the other drive? (Not on a drive that can be silent, and QStorageInfo may not ask that one: see bugos_files_silent.)"""
    st = os.stat(source)
    return st.st_blocks * 512 < st.st_size and all(
        not drive_of(p) and bytes(QStorageInfo(str(p)).fileSystemType()).decode() in _KEEPS_HOLES for p in (source, target))


def _copy_contents(source: int, target: int, stop, holes: bool) -> None:
    """The contents of an open file into a new one. holes: step over the empty parts (_keep_holes).

    Snel in de kernel (copy_file_range: op dezelfde btrfs-schijf zonder extra ruimte), in stukken, zodat Stoppen
    tussendoor kan; lukt dat niet (oude kernel, andere schijf), dan gewoon lezen en schrijven (U168)."""
    fast = hasattr(os, "copy_file_range")
    at = filled = 0   # filled: from 'at' up to here there is something in the file
    while True:
        if stop():
            raise Gestopt()
        most = (64 if fast else 8) * 1024 * 1024
        if holes:
            if at >= filled:
                size = os.fstat(source).st_size
                try:
                    start = os.lseek(source, at, os.SEEK_DATA)
                    filled = os.lseek(source, start, os.SEEK_HOLE)
                except OSError as e:
                    if e.errno != errno.ENXIO:
                        raise
                    os.ftruncate(target, max(at, size))   # nothing more in it: only its length
                    _count_bytes(size - at)
                    return
                _count_bytes(start - at)
                at = start
            most = min(most, filled - at)
        if fast:
            try:
                n = os.copy_file_range(source, target, most, at, at)
            except OSError:
                fast = False
                continue
        else:
            n = os.pwrite(target, os.pread(source, most, at), at)
        if n == 0:
            return
        at += n
        _count_bytes(n)


def _no_special_file(source: str | Path) -> None:
    """Only files and shortcuts can be copied. Not a pipe, a socket or a device: reading one can wait, or go on, for
    ever (U144). _reden gives the reason for the message."""
    mode = os.lstat(source).st_mode
    if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
        raise shutil.SpecialFileError(f"'{source}' is not a regular file")


def _bekijk_fouten(fouten: list, bron: Path, tijdelijk: Path, achter: list) -> None:
    """Loop de fouten van copytree na. Wat de schijf alleen niet kan bewaren, of wat niet te kopiëren is, komt in
    'achter'; is er één echte fout bij, dan gaat de hele kopie weg (dat doet de beller)."""
    for fout in fouten:
        if not (isinstance(fout, tuple) and len(fout) == 3):
            raise KopieFout(errno.EIO, leesbare_fout(None, bron.name))
        # os.fspath: bij submappen geeft copytree een os.DirEntry in plaats van tekst
        van, naar, tekst = (os.fspath(x) if isinstance(x, (str, os.PathLike)) else str(x) for x in fout)
        nummer = _foutnummer(tekst)
        if nummer in RECHTEN_FOUTEN and os.path.lexists(naar) and not os.path.islink(van):
            try:  # alleen de rechten of de datum: de inhoud staat er wel (even groot = helemaal)
                if os.path.isdir(van) or os.path.getsize(van) == os.path.getsize(naar):
                    continue
            except OSError:
                pass
        if nummer == errno.ENOENT and not os.path.lexists(van) and bron.is_dir():
            continue   # deleted while the copy ran (a lock file, a temporary file): there is nothing left to take along
        reden = _reden(nummer, van)
        if reden is None:
            raise KopieFout(nummer or errno.EIO, leesbare_fout(nummer, bron.name))
        if os.path.lexists(naar):
            ruim_op(Path(naar))  # half bestand (te groot): weg, het staat in de lijst
        rel = os.path.relpath(van, bron)
        achter.append((Path(van), bron.name if rel == "." else f"{bron.name}/{rel}", reden))


def hoofdletter_reden() -> str:
    return t("er staat al iets met dezelfde naam in andere hoofdletters, en deze schijf ziet dat als hetzelfde",
             "something with the same name in other capitals is already there, and this drive sees them as the same")


def kent_hoofdletters(map_: Path) -> bool:
    """Ziet deze schijf 'Foto.jpg' en 'foto.jpg' als twee bestanden? (FAT/exFAT op een USB-stick: nee.)"""
    proef = map_ / f".bugos-Hoofdletters-{os.getpid()}"
    try:
        proef.touch(exist_ok=False)
    except OSError:
        return True  # kunnen we niet proberen: dan doen we zoals altijd
    try:
        return not (map_ / proef.name.lower()).exists()
    finally:
        proef.unlink(missing_ok=True)


def dubbele_namen(map_: Path) -> list[Path]:
    """Alles in 'map_' (ook dieper) dat alleen in hoofdletters verschilt van iets ernaast: de tweede en verder."""
    dubbel = []
    for wortel, mappen, bestanden in map_.walk():
        gezien: set[str] = set()
        for naam in sorted(mappen + bestanden):
            sleutel = naam.casefold()
            if sleutel in gezien:
                dubbel.append(wortel / naam)
            gezien.add(sleutel)
        mappen[:] = [m for m in mappen if (wortel / m) not in dubbel]
    return dubbel


def schrijf_weg(pad: Path) -> None:
    """Zorg dat wat we kopieerden echt op de schijf staat, niet alleen in het geheugen van de computer.

    Een USB-stick krijgt het pas later; trek je hem er dan uit, dan is het weg. Dit kan even duren,
    dus alleen op de achtergrond (in de Klus). Lukt het wegschrijven niet, dan is dat een echte fout."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        fd = os.open(_own_drive(pad), os.O_RDONLY)
    except (OSError, AttributeError):
        os.sync()  # dan maar alles in één keer
        return
    try:
        if libc.syncfs(fd) != 0:  # alleen de schijf waar 'pad' op staat
            nummer = ctypes.get_errno()
            raise KopieFout(nummer, leesbare_fout(nummer, pad.name))
    finally:
        os.close(fd)


class Gestopt(BaseException):  # noqa: N818  geen fout: de gebruiker koos 'Stoppen'
    """De gebruiker stopte het kopiëren (geen OSError: copytree mag hem niet opvangen)."""


def _met_stop(stop):
    """Voor copytree: elk bestand in stukken, zodat 'Stoppen' ook midden in een grote film in een map werkt (U144)."""
    def kopieer(bron, doel):
        if stop():
            raise Gestopt()
        if os.path.isdir(doel):
            doel = os.path.join(doel, os.path.basename(bron))
        _kopieer_bestand(Path(bron), Path(doel), stop)
        return doel
    return kopieer


def op_losse_schijf(pad: Path) -> bool:
    """Staat dit op een USB-stick of andere losse schijf (in /run/media of /media)?"""
    try:
        echt = str(real(pad))
    except OSError:
        echt = str(pad)
    return echt.startswith(("/run/media/", "/media/")) or bool(os.environ.get("BUGOS_LOSSE_SCHIJF")) and \
        echt.startswith(os.environ["BUGOS_LOSSE_SCHIJF"])


def ruim_oude_halve_op(doelmap: Path, uren: int = 24) -> None:
    """Een halve kopie die bleef staan (stroom eraf, stick eruit tijdens het kopiëren): na een dag weghalen (U104)."""
    try:
        kandidaten = list(doelmap.glob(".*.bugos-bezig"))
    except OSError:
        return
    for p in kandidaten:
        if not _copy_is_busy(p, uren):
            ruim_op(p)


def _hold(folder: Path) -> int:
    """Lock the hidden folder of a copy as long as the copy takes, also when that is more than a day: then no other
    window takes it for an old one (_copy_is_busy). Returns what to close afterwards."""
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    for _ in range(5):
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            time.sleep(0.05)   # another window is just looking at it
        except OSError:
            break   # a drive without locks (NFS): then the dates in it say that it is busy
    return fd


def _copy_is_busy(half: Path, hours: int) -> bool:
    """Is a copy still busy with this hidden file or folder? Its job holds a lock on it, or something in it was written
    lately: that is all we can see of a copy from another computer to the same network drive. The date of the top folder
    alone says little: it stands still while the job works in a subfolder. In doubt: yes."""
    def lately(path) -> bool:
        try:
            return abs(time.time() - os.lstat(path).st_mtime) < hours * 3600   # abs: the clock of a NAS can be ahead
        except OSError:
            return True   # it went away while we looked: somebody is busy with it

    try:
        fd = os.open(half, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        fd = -1
    try:
        if fd >= 0:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    finally:
        if fd >= 0:
            os.close(fd)
    return lately(half) or any(lately(os.path.join(root, name)) for root, dirs, files in half.walk()
                               for name in dirs + files)


def kopieer_een(bron: Path, doelmap: Path, verplaats: bool, achter: list | None = None,
                bij_wegschrijven=None, stop=None, name: str | None = None) -> Path | None:
    """Kopieer of verplaats één ding naar 'doelmap'. Nooit overschrijven; nooit een map in zichzelf.

    Kan de schijf een paar bestanden niet bewaren (een naam met ':' op een stick), dan komt de rest wel
    over en staan die bestanden in 'achter' als (pad, naam, reden). Bij verplaatsen blijven ze op de oude plek.
    name: the name it gets in 'doelmap' (default its own name), for Undo (back under its old name) and Replace."""
    achter = [] if achter is None else achter
    name = name or bron.name
    if is_real_dir(bron) and zit_in(doelmap, bron, exact=True):   # (a shortcut to a folder can go into that folder)
        raise ValueError(t(f"'{bron.name}' kan niet in zichzelf.", f"'{bron.name}' cannot go inside itself."))
    if verplaats and bron.parent.resolve() == doelmap.resolve() and name == bron.name:
        return bron  # staat er al
    doel = vrije_naam(doelmap / name)
    if verplaats:
        try:
            return hernoem_veilig(bron, doel)  # op dezelfde schijf: in één keer, niets half, nooit overschrijven
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
    # Eerst onder een verborgen tijdelijke naam; pas als alles er is, krijgt hij zijn echte naam.
    # Gaat het mis (schijf vol, stick eruit, venster dicht), dan blijft er geen halve kopie achter.
    # Alleen wat de schijf niet kan bewaren (zie NAAM_FOUTEN) blijft achter, en dat zeggen we erbij.
    tijdelijk = vrije_naam(doelmap / fit_name(f".{doel.name}", ".bugos-bezig"))
    hier = len(achter)
    seen = _versions(bron) if verplaats else {}   # what we are going to copy: only that is deleted afterwards
    held = None
    try:
        if is_real_dir(bron):
            # Op een stick die geen hoofdletters kent, zou 'IMG_1.JPG' 'img_1.jpg' overschrijven (en bij
            # verplaatsen ben je er dan één kwijt). Zo'n tweede blijft hier staan, en dat zeggen we.
            overslaan: set[Path] = set()
            if not kent_hoofdletters(doelmap):
                for p in dubbele_namen(bron):
                    overslaan.add(p)
                    rel = os.path.relpath(p, bron)
                    achter.append((p, f"{bron.name}/{rel}", hoofdletter_reden()))
            tijdelijk.mkdir()
            held = _hold(tijdelijk)
            try:
                shutil.copytree(bron, tijdelijk, symlinks=True, dirs_exist_ok=True,
                                ignore=(lambda map_, namen: {n for n in namen if Path(map_) / n in overslaan})
                                if overslaan else None,
                                **({"copy_function": _met_stop(stop)} if stop else {}))
            except shutil.Error as e:
                _bekijk_fouten(list(e.args[0]) if e.args and isinstance(e.args[0], list) else [None],
                               bron, tijdelijk, achter)
        else:
            _kopieer_bestand(bron, tijdelijk, stop) if stop else _kopieer_bestand(bron, tijdelijk)
        if _on_read_only_drive(bron):   # a copy from a CD is yours: you may change it, and delete it
            _may_write_all(tijdelijk, files=True)
        if _marks_every_file(bron):
            _unmark(tijdelijk, bron.name)
        if stop and stop():
            raise Gestopt()   # Stoppen tijdens het laatste bestand: dan ook niets afmaken (en bij verplaatsen niets weg) (U115)
        doel = hernoem_veilig(tijdelijk, doel)   # nooit over iets heen dat intussen die naam kreeg (U384)
    except OSError as e:
        ruim_op(tijdelijk)
        reden = _reden(e.errno, str(bron))
        if reden is None or len(achter) > hier:
            del achter[hier:]  # alles is weg, dus ook niets 'achtergebleven'
            raise
        achter.append((bron, bron.name, reden))  # het hele ding kan er niet op (bijv. de naam zelf)
        return None
    except BaseException:
        ruim_op(tijdelijk)
        raise
    finally:
        if held is not None:
            os.close(held)
    if verplaats:  # naar een andere schijf: het origineel pas weg als de kopie helemaal klaar is
        if bij_wegschrijven:
            bij_wegschrijven()
        schrijf_weg(doel)  # ... en echt op de stick staat, niet alleen in het geheugen
        for p, reason in _delete_original(bron, seen, {p for p, _n, _r in achter[hier:]}, doel):
            achter.append((p, bron.name if p == bron else f"{bron.name}/{p.relative_to(bron)}", reason))
    return doel


def _version(path: Path) -> tuple[int, int] | None:
    """Which version of a file this is: (size, date); saved again, it is another one. None: a folder, or not there. Not
    the inode: FAT and exFAT make those up, and give a file a new one when Linux has to read it from the drive again."""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return None if stat.S_ISDIR(st.st_mode) else (st.st_size, st.st_mtime_ns)


def _versions(source: Path) -> dict[Path, tuple[int, int] | None]:
    """{path: its version} of a file, or of a folder and everything in it."""
    seen = {source: _version(source)}
    if is_real_dir(source):
        for root, dirs, files in source.walk():
            for name in dirs + files:
                seen[root / name] = _version(root / name)
    return seen


def _being_written(path: Path) -> bool:
    """Does a program have this file open for writing (a recording, a download)? Linux gives out a read lease only when
    nobody does. No answer (a drive without leases, a file of another user) counts as no."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return False
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGURG)   # a program that wants in now: a signal that does nothing, not SIGIO
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_RDLCK)
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK)
        return False
    except OSError as e:
        return e.errno == errno.EAGAIN
    finally:
        os.close(fd)


def _delete_original(source: Path, seen: dict, keep: set[Path], copy: Path, changed: str = "") -> list[tuple[Path, str]]:
    """The last step of a move to another drive: delete the original, and only what is still what was copied (seen, from
    _versions). A file that arrived in the meantime, was saved again or is still being written stays: deleting it would
    lose work that is not in the copy. So does a file of which the copy is not there or not complete, what could not go
    along (keep), a folder that is not empty, and what is on another drive that is open in this folder: a cloud drive
    keeps its files. Returns (file, why it stayed), without what is in 'keep'; changed: the words for a file that is not
    what was seen."""
    why: dict[Path, str] = {}
    drives = drives_inside(source)
    keep = keep.union(drives)

    def remove(p: Path) -> None:
        """A file, or a folder that is empty. Is the folder it is in read-only, though it is yours and has to go too?
        Then you may."""
        for again in (False, True):
            try:
                return p.rmdir() if is_real_dir(p) else p.unlink(missing_ok=True)
            except PermissionError:
                if again or p == source or _may_write(p.parent) is None:
                    raise

    def delete(p: Path) -> None:
        version = _version(p)
        if seen.get(p) != version:
            return
        arrived = _version(copy / p.relative_to(source))
        if version and (arrived is None or arrived[0] != version[0]):
            why[p] = t("niet helemaal gekopieerd", "not copied completely")
        elif _being_written(p):
            why[p] = t("nog open in een ander programma", "still open in another program")
        else:
            try:
                remove(p)
            except OSError as e:
                why[p] = NotDeleted(fout_uitleg(e.errno))

    def remove_empty(folder: Path) -> None:
        try:
            remove(folder)
        except OSError:
            pass   # not empty, or not allowed: it stays

    def left() -> list[Path]:
        if not is_real_dir(source):
            return [source] if os.path.lexists(source) else []
        return [p for root, dirs, files in source.walk() for p in (root / name for name in dirs + files)
                if not is_real_dir(p) and keep.isdisjoint((p, *p.parents))]

    if is_real_dir(source):
        for root, dirs, files in source.walk(top_down=False):
            for p in (root / name for name in files + dirs):
                if not keep.isdisjoint((p, *p.parents)):
                    continue
                if not is_real_dir(p):
                    delete(p)
                elif p in seen:
                    remove_empty(p)
        remove_empty(source)
    else:
        delete(source)
    return [(p, drive_inside_reason()) for p in drives] + [
        (p, why.get(p) or changed or t("veranderd tijdens het verplaatsen", "changed while it was moved")) for p in left()]


def _delete_copy(copy: Path, original: Path) -> list[tuple[Path, str]]:
    """Undo of a copy on a drive without our trash: it goes for good, so only what is still the same as the original (size
    and date; a stick keeps the date in steps of 2 seconds). What you changed or made there since stays, and so does the
    copy of an original that is gone: that is nowhere else. Returns (file, why it stayed)."""
    seen: dict[Path, tuple[int, int] | None] = {}
    for p, version in _versions(copy).items():
        source = original / p.relative_to(copy)
        was = _version(source)
        if version is None:
            same = is_real_dir(source)
        else:
            same = was is not None and was[0] == version[0] and abs(was[1] - version[1]) < 2_000_000_000
        if same:
            seen[p] = version
    return _delete_original(copy, seen, set(), original, t("niet hetzelfde als het origineel", "not the same as the original"))


def ruim_op(pad: Path) -> None:
    """Haal een halve kopie weg (stil: er was al een fout)."""
    try:
        if is_real_dir(pad):
            _may_write_all(pad)   # copied from a CD: its folders are read-only
            shutil.rmtree(pad, ignore_errors=True)
        else:
            pad.unlink(missing_ok=True)
    except OSError:
        pass


# ======================================================== name clashes ===
# Something with the same name is already in the target folder. The window asks what to do before the job starts
# (bugos_files_move.ClashDialog, in the GUI thread); the job only carries out the answer. Like Windows: Replace (a
# folder onto a folder is merged), Skip, or Keep both ('Name (2).jpg', what BugOS always did). Something that shows up
# while the job runs, after the question, is kept both: never anything overwritten that nobody was asked about.
REPLACE, SKIP, KEEP_BOTH = "replace", "skip", "keep_both"


def is_real_dir(p: Path) -> bool:
    """A folder itself, not a shortcut (symlink) to one: that can lead to a drive that does not answer."""
    try:
        return stat.S_ISDIR(os.lstat(p).st_mode)
    except OSError:
        return False


def same_kind(a: Path, b: Path) -> bool:
    """Both folders, or both not folders: only then can one replace the other (a folder onto a folder is merged)."""
    return is_real_dir(a) == is_real_dir(b)


def same_item(a: Path, b: Path) -> bool:
    """Are a and b the very same file or folder (the same inode on the same drive)? Copying something into its own
    folder is no clash: then it just gets '(2)', like always."""
    try:
        x, y = os.lstat(a), os.lstat(b)
    except OSError:
        return False
    return (x.st_dev, x.st_ino) == (y.st_dev, y.st_ino)


def find_clashes(sources: list[Path], folder: Path, move: bool) -> list[tuple[Path, Path]]:
    """(source, what is already there) for every source whose name is taken in 'folder'. Not: moving something to
    the folder it is already in (nothing happens), and not something onto itself."""
    clashes = []
    for source in sources:
        there = folder / source.name
        try:
            if move and source.parent.resolve() == folder.resolve():
                continue
        except OSError:
            pass
        if os.path.lexists(there) and not same_item(source, there):
            clashes.append((source, there))
    return clashes


def tree_size(path: Path, stop=None) -> int:
    """How many bytes the files in 'path' (a file or a whole folder) take: the total for the progress. Shortcuts count
    as nothing (they are not followed)."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    if not stat.S_ISDIR(st.st_mode):
        return st.st_size if stat.S_ISREG(st.st_mode) else 0
    total = 0
    for root, _dirs, files in path.walk():
        if stop and stop():
            break
        for name in files:
            try:
                st = os.lstat(os.path.join(root, name))
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                total += st.st_size
    return total


def _delete_for_good(path: Path) -> None:
    if is_real_dir(path):
        delete_tree(path)
    else:
        path.unlink()


def merge_folder(source: Path, target: Path, move: bool, left_behind: list, on_flush=None, stop=None,
                 placed: list | None = None) -> None:
    """Put everything in folder 'source' into the folder 'target' that is already there (Merge, like Windows). A
    subfolder that is there too is merged as well; a file with the same name is kept both ('Name (2).txt'): merging
    never overwrites anything. Every item that went is added to 'placed' as (where it was, where it is now), for
    Undo. When moving, an emptied 'source' goes away; what could not go along stays there, with its folder."""
    placed = [] if placed is None else placed
    if zit_in(target, source, exact=True):
        raise ValueError(t(f"'{source.name}' kan niet in zichzelf.", f"'{source.name}' cannot go inside itself."))
    for name in sorted(os.listdir(source)):
        if stop and stop():
            raise Gestopt()
        item, there = source / name, target / name
        if is_real_dir(item) and is_real_dir(there):
            merge_folder(item, there, move, left_behind, on_flush, stop, placed)
            continue
        new = kopieer_een(item, target, move, left_behind, on_flush, stop)
        if new is not None:
            placed.append((item, new))
    if move:
        try:
            source.rmdir()   # only when it is empty now
        except OSError:
            pass


def replace_one(source: Path, folder: Path, move: bool, left_behind: list, on_flush=None, stop=None,
                placed: list | None = None, trashed: list | None = None) -> Path | None:
    """The user chose Replace for 'source'. A folder onto a folder: merge (merge_folder). A file: first the new one
    completely into the folder under a hidden name; only then the old one goes to the trash (or, on a drive without
    our trash, a USB stick: away for good, which the question said), and the new one gets its name. If the old one
    cannot go away, the new one is kept beside it ('Name (2)'): nothing is lost.

    placed: (where it was, where it is now) for Undo; trashed: (file in the trash, .trashinfo) of what was replaced,
    so Undo can put it back."""
    placed = [] if placed is None else placed
    trashed = [] if trashed is None else trashed
    old = folder / source.name
    if not os.path.lexists(old) or not same_kind(source, old) or same_item(source, old):
        # Nothing (left) to replace, or a file against a folder (one cannot replace the other): keep both.
        new = kopieer_een(source, folder, move, left_behind, on_flush, stop)
        if new is not None and new != source:
            placed.append((source, new))
        return new
    if is_real_dir(source):
        merge_folder(source, old, move, left_behind, on_flush, stop, placed)
        return old
    new = kopieer_een(source, folder, move, left_behind, on_flush, stop,
                      name=fit_name(f".{source.name}", ".bugos-nieuw"))
    if new is None:
        return None   # could not go along (the reason is in 'left_behind'); the old one stays
    try:
        try:
            trashed.append(naar_prullenbak(old))
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            # Another drive (a USB stick): our trash is not there. Aside first, the new one in its place, then away.
            aside = vrije_naam(folder / fit_name(f".{source.name}", ".bugos-oud"))
            os.rename(old, aside)
            try:
                final = hernoem_veilig(new, old)
            except OSError:
                os.rename(aside, old)   # back as it was; the new one becomes 'Name (2)' below
                raise
            try:
                _delete_for_good(aside)
            except OSError:
                pass
            placed.append((source, final))
            return final
    except OSError:
        final = hernoem_veilig(new, vrije_naam(old))   # the old one could not go: keep both
        placed.append((source, final))
        return final
    final = hernoem_veilig(new, old)
    placed.append((source, final))
    return final


@dataclass
class JobRecord:
    """What a finished move or copy did, so Undo (Ctrl+Z, or the button in the message) can take it back. Rename is a move
    within its folder."""
    move: bool
    placed: list[tuple[Path, Path]] = field(default_factory=list)    # (where it was, where it is now)
    trashed: list[tuple[Path, Path]] = field(default_factory=list)   # what Replace put in the trash: (file, info)
    made: Path | None = None   # what New folder or New text file made


def houd_vast(paden: list[Path]) -> list[int]:
    """Houd de schijven van deze paden 'bezig' zolang een klus loopt: per schijf (st_dev) één O_PATH-ingang op het
    eerste pad dat erop staat. Zo'n ingang leest en schrijft niets (hij wijst alleen naar die plek), maar zolang hij
    er is, weigert het systeem die schijf dicht te zetten ('target is busy'). Ook
    tussen twee bestanden, ook vanuit een ander venster of programma (Veilig verwijderen, Leegmaken, wissen): vroeger
    was een schijf tussen twee bestanden even 'vrij', en lukte dichtzetten terwijl het kopiëren nog liep (U386).
    Eén per schijf, niet één per pad: duizend gekozen bestanden geven geen duizend ingangen. Geeft de ingangen
    (voor laat_los); een pad dat er niet (meer) is of niet te openen is, slaat hij over."""
    vlag = getattr(os, "O_PATH", None)
    if vlag is None:   # alleen Linux kent O_PATH; BugOS draait op Linux, dit is voor de zekerheid
        return []
    gezien: set[int] = set()
    ingangen: list[int] = []
    for pad in paden:
        try:
            schijf = os.lstat(pad).st_dev
            if schijf in gezien:
                continue
            # O_NOFOLLOW: een snelkoppeling zelf vasthouden (die staat op de schijf van de klus), niet waar hij heen
            # wijst. Python maakt de ingang zelf al 'niet doorgeven' aan andere programma's (O_CLOEXEC).
            ingangen.append(os.open(pad, vlag | os.O_NOFOLLOW))
            gezien.add(schijf)
        except OSError:
            continue
    return ingangen


def laat_los(ingangen: list[int]) -> None:
    """Sluit de ingangen van houd_vast weer: daarna mag de schijf weer dicht."""
    for fd in ingangen:
        try:
            os.close(fd)
        except OSError:
            pass


class Klus(QThread):
    """Kopiëren of verplaatsen op de achtergrond, zodat het venster niet vastloopt."""

    voortgang = Signal(int, int)
    bytes_progress = Signal(object, object)   # (bytes done, bytes in all): object, as a big job is over 2 GB
    wegschrijven = Signal()  # bezig met echt wegschrijven naar de stick: nog niet eruit halen
    klaar = Signal(int, str)

    def __init__(self, bronnen: list[Path], doelmap: Path, verplaats: bool, choices: dict | None = None):
        super().__init__()
        self.bronnen, self.doelmap, self.verplaats = bronnen, doelmap, verplaats
        self.choices = dict(choices or {})   # per source with a name clash: REPLACE, SKIP or KEEP_BOTH (the default)
        self.achter: list[tuple[Path, str, str]] = []  # wat de schijf niet kon bewaren: (pad, naam, reden)
        self.gestopt = False   # de gebruiker koos 'Stoppen' (U104)
        self.hernoemd = 0      # zoveel kregen een andere naam, omdat die naam er al was ("Foto (2).jpg") (U106)
        self.skipped = 0       # skipped after a name clash (the user chose Skip)
        self.placed: list[tuple[Path, Path]] = []    # for Undo: (where it was, where it is now)
        self.trashed: list[tuple[Path, Path]] = []   # for Undo: what Replace put in the trash (file, info)
        self._ours: dict[str, list[Path]] = {}       # what this job put in the folder, per name (see _is_ours)
        # Progress in bytes: only what is really copied (a move on the same drive is a rename, it takes no time).
        self.step = (0, max(1, len(bronnen)))   # (index, count) of the item being done now
        self.bytes_done = 0
        self.bytes_total = 0
        self.started: float | None = None   # when the copying itself started (time.monotonic), for 'time left'
        self._last_report = 0.0

    def stop(self) -> None:
        if self.isRunning():   # al klaar? dan is er niets meer te stoppen (U122)
            self.gestopt = True

    def seconds_busy(self) -> float:
        return time.monotonic() - self.started if self.started is not None else 0.0

    def _on_bytes(self, n: int) -> None:
        """Called by the copy functions in this thread: count, and tell the window a few times a second."""
        self.bytes_done += n
        now = time.monotonic()
        if now - self._last_report >= 0.25:
            self._last_report = now
            self.bytes_progress.emit(self.bytes_done, self.bytes_total)

    def _count_total(self) -> None:
        """How many bytes will really be copied: not what is skipped, and not a move on the same drive (a rename)."""
        total = 0
        for source in self.bronnen:
            if self.gestopt:
                break
            if self.choices.get(source) == SKIP or (self.verplaats and zelfde_schijf(source, self.doelmap)):
                continue
            total += tree_size(source, stop=lambda: self.gestopt)
        self.bytes_total = total
        self.started = time.monotonic()

    @thread_run(failed=lambda self: self.klaar.emit(0, fout_uitleg(None)))
    def run(self) -> None:
        # Zolang het kopiëren duurt, kan geen enkel venster of programma de bron- of doelschijf dichtzetten (zie
        # houd_vast): anders kon dat tussen twee bestanden, en dan was wat nog niet over was weg (wissen) of half.
        vast = houd_vast([*self.bronnen, self.doelmap])
        _COUNTER.on_bytes = self._on_bytes
        try:
            self._kopieer_alles()
        finally:
            _COUNTER.on_bytes = None
            laat_los(vast)

    def _is_ours(self, there: Path) -> bool:
        """Did this same job put 'there' in place? Then a second file with that name, from another folder, may not
        replace it: Replace was about the old one, and what was moved a moment ago would be lost. A USB stick sees
        Tax.pdf and tax.pdf as one file, so the file itself counts, not how its name is written."""
        return any(same_item(ours, there) for ours in self._ours.get(there.name.casefold(), ()))

    def _do_one(self, source: Path, stop) -> Path | None:
        """One source, the way the user chose for a name clash."""
        # A folder onto a folder is merged, and merging keeps both of every name: that may go on.
        if self.choices.get(source) == REPLACE and (is_real_dir(source) or not self._is_ours(self.doelmap / source.name)):
            target = replace_one(source, self.doelmap, self.verplaats, self.achter, self.wegschrijven.emit, stop,
                                 self.placed, self.trashed)
        else:
            target = kopieer_een(source, self.doelmap, self.verplaats, self.achter, self.wegschrijven.emit, stop=stop)
            if target is not None and target != source:
                self.placed.append((source, target))
        if target is not None:
            self._ours.setdefault(target.name.casefold(), []).append(target)
        return target

    def _kopieer_alles(self) -> None:
        gelukt, fout, mislukt = 0, "", 0
        n = len(self.bronnen)
        ruim_oude_halve_op(self.doelmap)
        self._count_total()
        for i, bron in enumerate(self.bronnen):
            if self.gestopt:
                break
            self.step = (i, n)
            self.voortgang.emit(i, n)
            if self.choices.get(bron) == SKIP:
                self.skipped += 1
                continue
            try:
                if self._do_one(bron, lambda: self.gestopt) is not None:
                    gelukt += 1
            except Gestopt:
                break
            except ValueError as e:
                fout, mislukt = str(e), mislukt + 1
            except (OSError, shutil.Error) as e:
                mislukt += 1
                fout = e.strerror if isinstance(e, KopieFout) else \
                    leesbare_fout(e.errno if isinstance(e, OSError) else None, bron.name)
                if isinstance(e, OSError) and e.errno == errno.ENOSPC:
                    break   # vol: de rest past ook niet, niet alles nog proberen (U103)
        # Got another name because that name was taken ("Foto (2).jpg"), also inside a merged folder (U106).
        self.hernoemd = sum(1 for was, now in self.placed if was.name != now.name)
        n_done = n - self.skipped   # what the user wanted done (not what was skipped)
        fout = with_counts(fout, gelukt, n_done, self.verplaats)
        # Alleen naar een stick of andere losse schijf: pas 'Klaar' als het er echt op staat (U105).
        if gelukt and not self.verplaats and op_losse_schijf(self.doelmap) and \
                not all(zelfde_schijf(x, self.doelmap) for x in self.bronnen):
            # Gekopieerd naar een andere schijf (een stick): pas 'Klaar' als het er echt op staat.
            self.wegschrijven.emit()
            try:
                schrijf_weg(self.doelmap)
            except OSError as e:
                fout = e.strerror or leesbare_fout(e.errno, self.doelmap.name)
        self.klaar.emit(gelukt, fout)


def existing_parent(path: Path) -> Path:
    """The nearest folder above 'path' that is there (a merged folder that was moved can be gone)."""
    p = path.parent
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


class UndoJob(Klus):
    """Undo a move or a copy, on the background like the job itself (moving back from a USB stick takes as long as
    moving there). A move: everything goes back to where it was, under its old name. A copy: the copies go to the
    trash (so you can still get them back); copies on a drive without our trash only go away for good when the
    window asked first (delete_for_good). What Replace put in the trash comes back last, in its old place."""

    def __init__(self, record: JobRecord, delete_for_good: bool = False):
        now = [p for _was, p in record.placed]
        super().__init__(now, existing_parent(now[0]) if now else thuis(), record.move)
        self.record = record
        self.delete_for_good = delete_for_good
        self.failed = 0
        self.back: list[Path] = []   # where it is again

    @thread_run(failed=lambda self: self.klaar.emit(0, fout_uitleg(None)))
    def run(self) -> None:
        # Hold the drives of both sides, like the job itself (houd_vast).
        vast = houd_vast([*self.bronnen, *(existing_parent(was) for was, _now in self.record.placed)])
        _COUNTER.on_bytes = self._on_bytes
        try:
            self._kopieer_alles()
        finally:
            _COUNTER.on_bytes = None
            laat_los(vast)

    def _undo_one(self, was: Path, now: Path) -> None:
        if not os.path.lexists(now):
            if now.parent.is_dir():   # else the drive itself is gone
                raise KopieFout(errno.ENOENT, t("'{name}' is er niet meer.", "'{name}' is no longer there.").format(
                    name=now.name))
            raise OSError(errno.ENOENT, os.strerror(errno.ENOENT), str(now))
        if self.verplaats and same_item(was, now):   # only other capitals, on a stick that sees them as the same name
            os.rename(now, was)
            self.back.append(was)
        elif self.verplaats:
            was.parent.mkdir(parents=True, exist_ok=True)
            back = kopieer_een(now, was.parent, True, self.achter, self.wegschrijven.emit, stop=lambda: self.gestopt,
                               name=was.name)
            if back is not None:
                self.back.append(back)
        elif zelfde_schijf(now, thuis()):
            naar_prullenbak(now)
        elif self.delete_for_good:
            for p, reason in _delete_copy(now, was):
                self.achter.append((p, now.name if p == now else f"{now.name}/{p.relative_to(now)}", reason))
        else:
            raise OSError(errno.EXDEV, os.strerror(errno.EXDEV), str(now))

    def _kopieer_alles(self) -> None:
        steps = list(reversed(self.record.placed))   # the last one first, like the job in reverse
        n = len(steps)
        if self.verplaats:
            self.bytes_total = sum(tree_size(now) for was, now in steps if not zelfde_schijf(now, existing_parent(was)))
        self.started = time.monotonic()
        done, error = 0, ""
        for i, (was, now) in enumerate(steps):
            if self.gestopt:
                break
            self.step = (i, n)
            self.voortgang.emit(i, n)
            try:
                self._undo_one(was, now)
                done += 1
            except Gestopt:
                break
            except (OSError, ValueError, shutil.Error) as e:
                self.failed += 1
                error = str(e) if isinstance(e, ValueError) else e.strerror if isinstance(e, KopieFout) else \
                    leesbare_fout(e.errno if isinstance(e, OSError) else None, now.name)
        if not self.gestopt:
            for item, info in self.record.trashed:   # what was replaced: back in its old place
                try:
                    terugzetten(item, info)
                except OSError as e:
                    self.failed += 1
                    error = leesbare_fout(e.errno, item.name)
        self.klaar.emit(done, error)


class Weggooien(QThread):
    """Echt weggooien op een stick of andere schijf (geen prullenbak) op de achtergrond: een map met duizenden
    foto's op een trage stick kan even duren, en dan mag het venster niet vastlopen (U108)."""

    klaar = Signal(int, str)

    def __init__(self, paden: list[Path]):
        super().__init__()
        self.paden = paden

    @thread_run(failed=lambda self: self.klaar.emit(0, fout_uitleg(None)))
    def run(self) -> None:
        # Net als bij Klus: zolang het weggooien duurt, gaat de stick niet dicht (ook niet vanuit een ander venster).
        vast = houd_vast(list(self.paden))
        try:
            self._gooi_weg()
        finally:
            laat_los(vast)

    def _gooi_weg(self) -> None:
        weg, fout = 0, ""
        voorbeelden = voorbeeld_namen()   # één keer lezen (U269)
        for p in self.paden:
            if drives_inside(p):
                fout = drive_inside_reason()
                continue
            vergeet_voorbeelden(p, bestaand=voorbeelden)   # (U244)
            try:
                if is_real_dir(p):
                    delete_tree(p)
                else:
                    p.unlink()
                weg += 1
            except OSError as e:
                fout = e.strerror or str(e)
        self.klaar.emit(weg, fout)


def names_with_reasons(achter: list[tuple[Path, str, str]]) -> str:
    """The first few of these, each with why: "'a.txt': the reason; 'b.txt': the reason; and 3 more"."""
    n = len(achter)
    regels = [f"'{naam}': {reden}" for _p, naam, reden in achter[:3]]
    if n > 3:
        regels.append(t(f"en nog {n - 3}", f"and {n - 3} more"))
    return "; ".join(regels)


def moved_text(n: int, moved: bool) -> str:
    """'3 items moved' or '1 item copied': a piece of the message about a job."""
    if moved:
        return (t("1 item verplaatst", "1 item moved") if n == 1 else t("{n} items verplaatst", "{n} items moved")).format(n=n)
    return (t("1 item gekopieerd", "1 item copied") if n == 1 else t("{n} items gekopieerd", "{n} items copied")).format(n=n)


def achter_uitleg(achter: list[tuple[Path, str, str]], verplaats: bool) -> str:
    """'2 bestanden konden niet mee: ...' in gewone woorden (de eerste paar met de reden)."""
    copied = [reason for _p, _n, reason in achter if isinstance(reason, NotDeleted)]
    if copied:
        n = len(copied)
        said = (t("1 bestand is gekopieerd, maar het origineel kon niet weg: {reason}.",
                  "1 file was copied, but the original could not be deleted: {reason}.") if n == 1 else
                t("{n} bestanden zijn gekopieerd, maar de originelen konden niet weg: {reason}.",
                  "{n} files were copied, but the originals could not be deleted: {reason}.")).format(
                      n=n, reason=copied[0])
        rest = [x for x in achter if not isinstance(x[2], NotDeleted)]
        return f"{said} {achter_uitleg(rest, verplaats)}" if rest else said
    n, lijst = len(achter), names_with_reasons(achter)
    plek = "" if not verplaats else (t(" Het staat nog op de oude plek.", " It is still in its old place.") if n == 1 else
                                     t(" Ze staan nog op de oude plek.", " They are still in their old place."))
    return t(f"{n} {'bestand kon' if n == 1 else 'bestanden konden'} niet mee: {lijst}. De rest staat er wel.{plek}",
             f"{n} {'file' if n == 1 else 'files'} could not go along: {lijst}. Everything else is there.{plek}")
