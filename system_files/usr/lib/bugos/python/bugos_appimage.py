"""BugOS: Linux-programma's van een website (AppImage) installeren, openen en verwijderen. De logica, zonder venster.

Een AppImage is één bestand met een heel programma erin (zoals een 'portable' .exe op Windows). Zonder BugOS moet je
het eerst 'uitvoerbaar' maken, en het komt nooit in je startmenu. Met BugOS: dubbelklik, 'Installeren', en het staat
in het startmenu met zijn eigen naam en pictogram, en je haalt het weer weg in Instellingen > Mijn apps.

- Het programma komt in ~/.local/share/bugos/appimages/<id>.AppImage (uit je home verplaatst, van een USB-stick
  gekopieerd), het pictogram in .../icons/, de starter in ~/.local/share/applications/bugos-appimage-<id>.desktop
  met X-BugOS-AppImage=<pad>.
- Name, icon and category come from the program itself: read from its embedded squashfs with unsquashfs, without
  running it or making it executable. Een nieuwere versie van hetzelfde programma vervangt de oude.
- FUSE 2 (libfuse.so.2) ontbreekt? Dan start BugOS het met APPIMAGE_EXTRACT_AND_RUN=1 (trager, maar het werkt).
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import bugos_files_silent as silent
from bugos_base import visible_name
from bugos_desktop import forget_startup

VOORVOEGSEL = "bugos-appimage-"
SLEUTEL = "X-BugOS-AppImage"
# Waar libfuse.so.2 kan staan (Fedora: fuse-libs). BUGOS_LIBFUSE2 alleen voor de test.
LIBFUSE2 = [os.environ["BUGOS_LIBFUSE2"]] if os.environ.get("BUGOS_LIBFUSE2") else [
    "/usr/lib64/libfuse.so.2", "/lib64/libfuse.so.2", "/usr/lib/libfuse.so.2", "/usr/lib/x86_64-linux-gnu/libfuse.so.2"]


RUN_FROM = "/var/tmp"


def data_map() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def apps_map() -> Path:
    return data_map() / "bugos" / "appimages"


def starters_map() -> Path:
    return data_map() / "applications"


def soort(pad: str | Path) -> int:
    """2 of 1 voor een AppImage (type 2 of 1), 0 als het er geen is. Een AppImage is een ELF-programma met 'AI' en
    het type op plek 8 (de AppImage-specificatie)."""
    try:
        with open(pad, "rb") as f:
            kop = f.read(11)
    except OSError:
        return 0
    if kop[:4] != b"\x7fELF" or kop[8:10] != b"AI" or kop[10:11] not in (b"\x01", b"\x02"):
        return 0
    return kop[10]


def is_appimage(pad: str | Path) -> bool:
    return Path(pad).is_file() and soort(pad) > 0


def fuse2_er() -> bool:
    return any(os.path.exists(p) for p in LIBFUSE2)


def omgeving() -> dict[str, str]:
    """De omgeving om een AppImage te starten: zonder FUSE 2 uitpakken en dan starten."""
    env = dict(os.environ)
    if not fuse2_er():
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    return env


def maak_uitvoerbaar(pad: Path) -> bool:
    try:
        pad.chmod(pad.stat().st_mode | 0o755)
        return os.access(pad, os.X_OK)
    except OSError:
        return False


def slug(tekst: str) -> str:
    """Een veilige naam voor bestanden: kleine letters, cijfers en streepjes."""
    s = re.sub(r"[^a-z0-9]+", "-", tekst.lower()).strip("-")
    return s[:60] or "programma"


def _schoon(tekst: str, lengte: int = 200) -> str:
    """Tekst uit het programma zelf: geen nieuwe regels of stuurtekens (die zouden de starter kunnen veranderen), and a mark
    for what would turn the text around (B128)."""
    return visible_name(re.sub(r"[\x00-\x1f\x7f]", " ", tekst).strip()[:lengte])


def _lees_desktop(pad: Path) -> dict[str, str]:
    """De [Desktop Entry] van een .desktop-bestand, zonder configparser (die struikelt over %-tekens en dubbele
    sleutels). Een vertaalde naam in jouw taal gaat voor."""
    waarden: dict[str, str] = {}
    in_groep = False
    try:
        regels = pad.read_text(errors="replace").splitlines()
    except OSError:
        return waarden
    for regel in regels:
        regel = regel.strip()
        if regel.startswith("["):
            in_groep = regel == "[Desktop Entry]"
            continue
        if in_groep and "=" in regel and not regel.startswith("#"):
            k, _, v = regel.partition("=")
            waarden.setdefault(k.strip(), v.strip())
    return waarden


def squashfs_offset(appimage: Path) -> int | None:
    """Where the squashfs starts in an AppImage of type 2: right after the ELF runtime, at
    e_shoff + e_shentsize * e_shnum (the rule of the AppImage specification). None when it is not there."""
    try:
        with open(appimage, "rb") as f:
            kop = f.read(64)
            if len(kop) < 52 or kop[:4] != b"\x7fELF" or kop[4] not in (1, 2) or kop[5] not in (1, 2):
                return None
            orde = "<" if kop[5] == 1 else ">"
            if kop[4] == 2:   # 64-bit
                if len(kop) < 64:
                    return None
                (shoff,) = struct.unpack_from(orde + "Q", kop, 0x28)
                shentsize, shnum = struct.unpack_from(orde + "HH", kop, 0x3A)
            else:   # 32-bit
                (shoff,) = struct.unpack_from(orde + "I", kop, 0x20)
                shentsize, shnum = struct.unpack_from(orde + "HH", kop, 0x2E)
            offset = shoff + shentsize * shnum
            f.seek(offset)
            if f.read(4) != b"hsqs":
                return None
            return offset
    except (OSError, struct.error, ValueError):
        return None


def problem(appimage: Path) -> str:
    """Why this AppImage cannot run here, seen without running it: "other-processor", "incomplete" (the download
    stopped half-way), or "" when it looks fine."""
    try:
        with open(appimage, "rb") as f:
            head = f.read(20)
            if int.from_bytes(head[18:20], "big" if head[5:6] == b"\x02" else "little") not in (0x3E, 0x03):
                return "other-processor"   # e_machine: not x86-64, and not 32-bit x86 either
            offset = squashfs_offset(appimage)
            if offset is None:
                return ""   # type 1 (an ISO) or another file system: BugOS cannot tell
            f.seek(offset + 40)   # bytes_used in the squashfs superblock
            used = f.read(8)
            size = f.seek(0, os.SEEK_END)
    except OSError:
        return ""
    return "incomplete" if len(used) < 8 or offset + int.from_bytes(used, "little") > size else ""


def _uitpakken(appimage: Path, offset: int, map_: Path, patroon: str) -> None:
    """Extract one pattern from the AppImage's squashfs into map_/squashfs-root with unsquashfs. Never runs the
    AppImage itself."""
    unsquashfs = shutil.which("unsquashfs")
    if not unsquashfs:
        return
    try:
        subprocess.run([unsquashfs, "-no-xattrs", "-f", "-o", str(offset), "-d", str(map_ / "squashfs-root"),
                        str(appimage), patroon], cwd=map_, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.SubprocessError):
        pass


def _extract_file(appimage: Path, offset: int, map_: Path, name: str) -> Path | None:
    """One file from the AppImage's squashfs. A link is followed inside it: in the AppDir layout of the AppImage
    documentation the .desktop file and .DirIcon are links into usr/share. None when the file is not there or a link
    leads out of the AppImage."""
    root = map_ / "squashfs-root"
    for _ in range(8):   # a link to a link; longer than this is a loop
        _uitpakken(appimage, offset, map_, name)
        path = root / name
        if not path.parent.resolve().is_relative_to(root.resolve()):
            return None
        if not path.is_symlink():
            return path if path.is_file() else None
        name = os.path.normpath(os.path.join(os.path.dirname(name), os.readlink(path)))
    return None


def lees_info(appimage: Path) -> dict:
    """Naam, uitleg, categorie, vensterklasse en pictogram (tijdelijk bestand) uit de AppImage. Lukt het niet, dan
    de bestandsnaam: 'Krita-5.2.6-x86_64.AppImage' wordt 'Krita'."""
    naam_bestand = re.split(r"[-_ ]v?\d", appimage.stem, maxsplit=1)[0] or appimage.stem
    info = {"naam": _schoon(naam_bestand.replace("_", " ").replace("-", " ").strip(), 80) or "Programma",
            "uitleg": "", "categorie": "", "klasse": "", "icoon": None, "id": slug(naam_bestand), "tijdelijk": None}
    # Read without running it: only the squashfs inside, and only when unsquashfs is there.
    offset = squashfs_offset(appimage)
    if offset is None or not shutil.which("unsquashfs"):
        return info
    tijdelijk = Path(tempfile.mkdtemp(prefix="bugos-appimage-"))
    info["tijdelijk"] = tijdelijk
    _uitpakken(appimage, offset, tijdelijk, "*.desktop")
    wortel = tijdelijk / "squashfs-root"
    desktops = sorted(wortel.glob("*.desktop")) if wortel.is_dir() else []
    if desktops:
        d = _lees_desktop(_extract_file(appimage, offset, tijdelijk, desktops[0].name) or desktops[0])
        taal = (os.environ.get("LANG") or "en")[:2]
        naam = d.get(f"Name[{taal}]") or d.get("Name")
        if naam:
            info["naam"] = _schoon(naam, 80)
        info["uitleg"] = _schoon(d.get(f"Comment[{taal}]") or d.get("Comment") or "")
        info["categorie"] = re.sub(r"[^A-Za-z0-9;-]", "", d.get("Categories", ""))[:200]
        info["klasse"] = re.sub(r"[^A-Za-z0-9._-]", "", d.get("StartupWMClass", ""))[:100]
        info["id"] = slug(desktops[0].stem)
    # Het pictogram: .DirIcon (vaak een verwijzing naar een .png of .svg, in de wortel of in usr/share).
    icoon = _extract_file(appimage, offset, tijdelijk, ".DirIcon")
    if icoon is not None and icoon.stat().st_size < 5_000_000:
        info["icoon"] = icoon
    return info


class Stopped(Exception):
    """You did not wait for it any longer."""


def _never() -> bool:
    return False


def _copy(source: Path, to: Path, progress: Callable[[int], object] | None, stop: Callable[[], bool]) -> None:
    """shutil.copy2, that says how many bytes it has and can be stopped: from a USB stick a big program can take minutes."""
    done = 0
    with open(source, "rb") as there, open(to, "wb") as here:
        while piece := there.read(4 << 20):
            if stop():
                raise Stopped
            here.write(piece)
            done += len(piece)
            if progress is not None:
                progress(done)
    shutil.copystat(source, to)


def _clear_up(folder: Path) -> None:
    """The half copies of an installation that was cut off (the computer went off, or the drive never answered again)."""
    for left in folder.glob(".nieuw-*.AppImage"):
        if not os.path.exists(f"/proc/{left.stem.removeprefix('.nieuw-')}"):
            left.unlink(missing_ok=True)


def _exec_pad(pad: Path) -> str:
    """Een pad in Exec= van een .desktop-bestand (tussen aanhalingstekens, met \\ voor ", `, $ en \\)."""
    s = str(pad)
    for teken in ("\\", '"', "`", "$"):
        s = s.replace(teken, "\\" + teken)
    return f'"{s}"'


def _icoon_soort(pad: Path) -> str:
    with open(pad, "rb") as f:
        begin = f.read(512)
    if begin.startswith(b"\x89PNG"):
        return ".png"
    if b"<svg" in begin or begin.lstrip().startswith(b"<?xml"):
        return ".svg"
    return ""


def installeer(bron: str | Path, progress: Callable[[int], object] | None = None, stop: Callable[[], bool] = _never) -> tuple[bool, dict | str]:
    """De AppImage bij je apps zetten, met een starter in het startmenu. (True, info) of (False, reden):
    geen-appimage, geen-ruimte, mislukt, stopped, or the reason from problem(). Uit je home wordt hij verplaatst, van ergens
    anders (een USB-stick) gekopieerd. progress: see _copy."""
    bron = Path(bron).resolve()
    if not is_appimage(bron):
        return False, "geen-appimage"
    if reason := problem(bron):
        return False, reason
    doelmap = apps_map()
    tijdelijk_doel = doelmap / f".nieuw-{os.getpid()}.AppImage"
    verplaatst = renamed = False
    info: dict = {}
    written: list[tuple[Path, Path]] = []   # (temporary file, its place)
    # Everything is written under a temporary name first, the program itself last. When the disk turns out to be full,
    # nothing has changed: the download is still where it was, and so is the version you had.
    try:
        info = lees_info(bron)
        app_id = info["id"]
        doel = doelmap / f"{app_id}.AppImage"
        icoon_regel = "application-x-executable"
        oude_iconen: list[Path] = []
        if info["icoon"] is not None and (ext := _icoon_soort(info["icoon"])):
            icoon_doel = doelmap / "icons" / f"{app_id}{ext}"
            icoon_doel.parent.mkdir(parents=True, exist_ok=True)
            oude_iconen = [oud for oud in icoon_doel.parent.glob(f"{app_id}.*") if oud != icoon_doel]
            written.append((icoon_doel.with_name(f".nieuw-{app_id}{ext}"), icoon_doel))
            shutil.copyfile(info["icoon"], written[-1][0])
            icoon_regel = str(icoon_doel)
        regels = ["[Desktop Entry]", "Type=Application", f"Name={info['naam']}"]
        if info["uitleg"]:
            regels.append(f"Comment={info['uitleg']}")
        regels += [f"Exec=bugos-appimage start {_exec_pad(doel)} %U", f"Icon={icoon_regel}",
                   f"Categories={info['categorie'] or 'Utility;'}", "Terminal=false", f"{SLEUTEL}={doel}"]
        if info["klasse"]:
            regels.append(f"StartupWMClass={info['klasse']}")
        starters_map().mkdir(parents=True, exist_ok=True)
        starter = starters_map() / f"{VOORVOEGSEL}{app_id}.desktop"
        written.append((starter.with_suffix(".nieuw"), starter))
        written[-1][0].write_text("\n".join(regels) + "\n")
        doelmap.mkdir(parents=True, exist_ok=True)
        _clear_up(doelmap)
        moves = Path.home() in bron.parents and bron.parent != doelmap
        if moves:
            with contextlib.suppress(OSError):   # (it is on another drive)
                os.rename(bron, tijdelijk_doel)
                verplaatst = renamed = True
        if not renamed:
            _copy(bron, tijdelijk_doel, progress, stop)
        if not maak_uitvoerbaar(tijdelijk_doel):
            raise PermissionError("cannot make the AppImage executable")
        os.replace(tijdelijk_doel, doel)   # een oudere versie van hetzelfde programma wordt vervangen
        for nieuw, plek in written:
            os.replace(nieuw, plek)
        for oud in oude_iconen:
            oud.unlink(missing_ok=True)
        if moves and not renamed:
            with contextlib.suppress(OSError):
                bron.unlink()
                verplaatst = True
    except (OSError, Stopped) as e:
        for nieuw, _plek in written:
            nieuw.unlink(missing_ok=True)
        if not renamed:
            tijdelijk_doel.unlink(missing_ok=True)
        elif tijdelijk_doel.exists():
            shutil.move(tijdelijk_doel, bron)
        if isinstance(e, Stopped):
            return False, "stopped"
        return False, "geen-ruimte" if e.errno == errno.ENOSPC else "mislukt"
    finally:
        if info.get("tijdelijk"):
            shutil.rmtree(info["tijdelijk"], ignore_errors=True)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(starters_map())], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
    return True, {"id": app_id, "naam": info["naam"], "pad": doel, "starter": starter, "verplaatst": verplaatst}


def lijst() -> list[dict]:
    """De AppImages die BugOS heeft geïnstalleerd: [{'id', 'naam', 'pad', 'starter', 'icoon'}], op naam."""
    uit = []
    for starter in sorted(starters_map().glob(f"{VOORVOEGSEL}*.desktop")):
        d = _lees_desktop(starter)
        if SLEUTEL not in d:
            continue
        uit.append({"id": starter.stem[len(VOORVOEGSEL):], "naam": d.get("Name", starter.stem),
                    "pad": Path(d[SLEUTEL]), "starter": starter, "icoon": d.get("Icon", "")})
    return sorted(uit, key=lambda a: a["naam"].lower())


def verwijder(app_id: str) -> bool:
    """Het programma, zijn pictogram en zijn starter weg. Alleen wat in de map van BugOS staat."""
    if slug(app_id) != app_id:
        return False
    gevonden = False
    for a in lijst():
        if a["id"] != app_id:
            continue
        gevonden = True
        if a["pad"].parent == apps_map():
            a["pad"].unlink(missing_ok=True)
        for icoon in (apps_map() / "icons").glob(f"{app_id}.*"):
            icoon.unlink(missing_ok=True)
        a["starter"].unlink(missing_ok=True)
        forget_startup(a["starter"].name)
    return gevonden


def _in_use(folder: Path) -> bool:
    """Does a program from this folder run?"""
    for link in Path("/proc").glob("[0-9]*/exe"):
        with contextlib.suppress(OSError):
            if os.readlink(link).startswith(f"{folder}/"):
                return True
    return False


def _copy_that_runs(pad: Path, progress: Callable[[int], object] | None, stop: Callable[[], bool]) -> Path:
    """A copy of it that can be made executable. On the disk and not in /tmp, which is memory; those of the days before go away."""
    for old in Path(RUN_FROM).glob("bugos-appimage-run-*"):
        with contextlib.suppress(OSError):
            facts = old.lstat()
            if facts.st_uid == os.getuid() and time.time() - facts.st_mtime > 24 * 3600 and not _in_use(old):
                shutil.rmtree(old, ignore_errors=True)
    folder = Path(tempfile.mkdtemp(prefix="bugos-appimage-run-", dir=RUN_FROM))
    try:
        _copy(pad, folder / pad.name, progress, stop)
    except (OSError, Stopped):
        shutil.rmtree(folder, ignore_errors=True)
        raise
    maak_uitvoerbaar(folder / pad.name)
    return folder / pad.name


def start(pad: str | Path, args: list[str] | None = None, progress: Callable[[int], object] | None = None, stop: Callable[[], bool] = _never) -> bool:
    """Een AppImage starten (los van dit programma). Zonder FUSE 2: uitpakken en dan starten. One that cannot be made executable (on a USB
    stick with FAT) runs from a copy: that can raise OSError (no room) and Stopped; progress: see _copy."""
    pad = Path(pad)
    if not is_appimage(pad):
        return False
    if not os.access(pad, os.X_OK) and not maak_uitvoerbaar(pad):
        pad = _copy_that_runs(pad, progress, stop)
    try:
        subprocess.Popen([str(pad), *(args or [])], env=omgeving(), start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# ------------------------------------------------------------------------- installatiescripts (.run, makeself)

def is_installatiescript(pad: str | Path) -> bool:
    """Een Linux-installatiescript van een website (.run of .sh, vaak van makeself): begint met #!."""
    p = Path(pad)
    if p.suffix.lower() not in (".run", ".sh") or not p.is_file():
        return False
    try:
        with open(p, "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def script_opdracht(pad: str | Path) -> list[str]:
    """Het installatiescript in een terminal (je ziet wat het doet en kunt antwoorden), en de terminal blijft open
    tot je hem sluit. Met bash, zodat het niet eerst uitvoerbaar hoeft te zijn."""
    p = str(silent.real(pad))
    if shutil.which("bugos-terminal"):
        return ["bugos-terminal", "--hold", "-e", "bash", p]
    if shutil.which("konsole"):
        return ["konsole", "--hold", "-e", "bash", p]
    return ["xterm", "-hold", "-e", "bash", p]
