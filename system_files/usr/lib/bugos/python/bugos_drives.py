"""BugOS: schijven herkennen en beheren (USB-sticks, externe en interne schijven).

Gedeeld door Bestanden en door bugos-open-drives (dat interne schijven bij het
opstarten opent, zoals D: in Windows altijd klaarstaat). Alles gaat via lsblk (kijken)
en udisks (doen); een wachtwoord vraagt KDE zelf als dat nodig is.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from bugos_base import TAAL, t   # zonder Qt: bugos-open-drives draait bij elk inloggen (U310)


def mooie_maat(n: int | float) -> str:
    for eenheid in ("bytes", "kB", "MB", "GB", "TB"):
        if n < 1000 or eenheid == "TB":
            if eenheid == "bytes":
                return f"{int(n)} bytes"
            tekst = f"{n:.1f} {eenheid}" if n < 10 else f"{n:.0f} {eenheid}"
            return tekst.replace(".", ",") if TAAL == "nl" else tekst  # 3,2 GB in het Nederlands, 3.2 GB in het Engels
        n /= 1000
    return ""


def udisks_reden(uitvoer: str) -> str:
    """The reason udisks gave for a failed step, short enough for a message; '' when there is none.

    udisksctl says for example: 'Error mounting /dev/sda3: GDBus.Error:org.freedesktop.UDisks2.Error.Failed: Error
    mounting /dev/sda3 at /run/media/bugie/bugos: wrong fs type, bad option, bad superblock on /dev/sda3, ...'. Only
    the last part (after the D-Bus error name and the repeated 'Error mounting ... at ...:') says what went wrong."""
    regels = [r.strip() for r in (uitvoer or "").splitlines() if r.strip()]
    fout = next((r for r in reversed(regels) if "Error" in r or "error" in r or "fout" in r.lower()), "")
    if not fout:
        return ""
    fout = re.sub(r"^.*GDBus\.Error:[\w.]+:\s*", "", fout)
    fout = re.sub(r"^Error \w+ \S+( at \S+)?:\s*", "", fout)
    fout = fout.strip().rstrip(".")
    return fout[:197] + "…" if len(fout) > 200 else fout

# ================================================================ schijven ===
# Alles wat je kunt insteken of wat er extra in de computer zit: USB-sticks, externe
# schijven, een tweede schijf, de oude Windows-schijf, een SD-kaartje of een cd.
# De schijf waar BugOS zelf op staat heet gewoon "Deze computer".

@dataclass
class Schijf:
    apparaat: str            # de partitie, bv. /dev/sdb1 (of /dev/sdb bij een stick zonder indeling)
    naam: str                # wat je ziet, bv. "USB-stick van Bugie" of "USB-stick (16 GB)"
    soort: str               # "stick", "extern", "intern", "kaart" of "cd"
    station: str             # het hele apparaat (bv. /dev/sdb): dat gaat eruit bij veilig verwijderen
    fs_apparaat: str = ""    # waar de bestanden echt op staan (bij een versleutelde schijf: het slot-apparaat)
    wortel: str = ""         # waar hij open staat; leeg = nog dicht
    grootte: int = 0         # in bytes
    vrij: int | None = None  # in bytes, als hij open staat
    op_slot: bool = False    # versleuteld en nog niet geopend
    versleuteld: bool = False
    fs: str = ""             # soort bestandssysteem, bv. ntfs, vfat, exfat
    udisks_deel: str = ""    # het stuk bij udisks (om leeg te maken)
    udisks_fs: str = ""      # het bestandssysteem bij udisks (naam wijzigen, repareren)
    nieuw: bool = False      # een nieuwe, lege schijf: eerst 'In gebruik nemen'
    media: str = ""          # what the whole drive is made of: "nvme", "ssd", "hdd" or "" (unknown); for the icon
    inhoud: str = ""         # what is on the whole drive: "oud_systeem" (an old Linux/BugOS), "windows", "data", ""
    systeem_naam: str = ""   # with inhoud "oud_systeem": which system it was ("BugOS", "Fedora", "Linux")
    uuid: str = ""           # the filesystem's UUID (for 'open automatically at login')
    games: str = ""          # 'Use for games': where /etc/fstab opens it at startup (/var/mnt/Games); '' = not

    @property
    def los(self) -> bool:
        """Kun je hem eruit halen (en dus veilig verwijderen)?"""
        return self.soort in ("stick", "extern", "kaart", "cd")

    @property
    def oud_systeem(self) -> bool:
        """Is this the main part of a drive with another (older) Linux or BugOS on it?"""
        return self.inhoud == "oud_systeem"

    @property
    def icoon(self) -> str:
        """A line icon per kind of drive (bugos_ui.LIJN), so you can see at a glance what is what."""
        if self.games:
            return "spel"   # used for games: the game controller, so you find your games library at a glance
        if self.soort == "intern":
            return {"hdd": "hdd", "ssd": "ssd", "nvme": "ssd"}.get(self.media, "opslag")
        return {"stick": "usb", "kaart": "kaart", "cd": "cd", "extern": "schijf_extern", "wolk": "wolk",
                "netwerk": "netwerkschijf", "telefoon": "telefoon"}.get(self.soort, "opslag")


VERBORGEN_TYPES = {  # partities die je nooit hoeft te zien
    "c12a7328-f81f-11d2-ba4b-00a0c93ec93b",  # EFI (opstarten)
    "e3c9e316-0b5c-4db8-817d-f92df00215ae",  # Microsoft, gereserveerd
    "de94bba4-06d1-4d40-a16a-bfd50179d6ac",  # Windows-herstel
    "21686148-6449-6e6f-744e-656564454649",  # BIOS-opstart
    "0xef", "0x27",                          # EFI en Windows-herstel (oude indeling)
}
VERBORGEN_FS = {"swap", "LVM2_member", "linux_raid_member", "zfs_member", "squashfs", "erofs"}
SLOT_FS = {"crypto_LUKS", "BitLocker"}
# PTTYPE/PTUUID (de indeling van de hele schijf), PARTFLAGS (de 'actief'/opstart-vlag), UUID/PARTUUID/PARTLABEL
# (om /etc/fstab te herkennen) zijn er voor het veilig wissen van een interne schijf (bugos_files_schijven).
# Allemaal oude kolommen van lsblk (util-linux 2.2x); Fedora 44 heeft 2.41. ROTA (spinning disk or not) only picks the
# icon (hard disk or SSD).
LSBLK = ["lsblk", "-J", "-b", "-o",
         "NAME,KNAME,PATH,TYPE,SIZE,FSTYPE,FSAVAIL,FSSIZE,LABEL,MODEL,RM,HOTPLUG,TRAN,MOUNTPOINTS,PARTTYPE,"
         "PTTYPE,PTUUID,PARTFLAGS,UUID,PARTUUID,PARTLABEL,ROTA"]
UDISKS = "/org/freedesktop/UDisks2/block_devices/"
# Waar udisks een schijf voor jou openzet (udisksctl mount, en bugos-open-drives bij het inloggen). Alleen wat
# daar open staat, mag BugOS zelf dichtzetten om te wissen; alles wat ergens anders hangt (/mnt via /etc/fstab,
# /run/initramfs/live van de live-stick, ...) gebruikt het systeem zelf. Een tuple, zodat een test er een
# nepmap aan kan toevoegen.
MEDIA_WORTELS: tuple[str, ...] = ("/run/media/",)


def udisks_pad(kname: str) -> str:
    """Het adres van een schijf bij udisks: 'sdb1' blijft 'sdb1', 'dm-0' wordt 'dm_2d0'."""
    return UDISKS + "".join(c if c.isalnum() else f"_{ord(c):02x}" for c in kname)


def systeem_plek(plek: str) -> bool:
    """Staat hier BugOS zelf? (/, /boot, /var, ... maar niet /var/mnt of /run/media)

    Ook de plekken van de live-stick (dracut dmsquash-live): /run/initramfs/live (de stick zelf, waar het
    BugOS-beeld op staat), /run/initramfs/overlayfs en /run/overlayfs (wat je op de stick bewaart) en
    /run/rootfsbase (het beeld). Draait BugOS van een stick, dan is die stick 'de schijf van BugOS zelf': die
    staat niet in Bestanden, en wissen of uitwerpen kan dus niet (anders viel het systeem onder je weg)."""
    if plek in ("/", "[SWAP]"):
        return True
    if plek.startswith(("/var/mnt/", "/var/media/", "/run/media/", "/media/", "/mnt/")):
        return False
    return any(plek == p or plek.startswith(p + "/")
               for p in ("/sysroot", "/boot", "/efi", "/usr", "/etc", "/var", "/home", "/root", "/opt", "/srv",
                         "/run/initramfs", "/run/overlayfs", "/run/rootfsbase"))


def op_media_plek(plek: str) -> bool:
    """Staat deze schijf open op een plek van udisks voor jou (/run/media/<naam>/...)? Zie MEDIA_WORTELS."""
    return any(plek.startswith(w) for w in MEDIA_WORTELS)


# ===================================================== wat het systeem zelf gebruikt ===
# lsblk zegt per stuk waar het open staat. Dat is niet altijd alles: een btrfs over twee schijven (RAID) noemt maar
# één schijf, en een loop-apparaat (het beeld van de live-stick) staat op een bestand op een andere schijf. Daarom
# kijken we hier ook zelf in /proc/self/mountinfo en /sys: welke hele schijven zitten onder iets dat het systeem
# gebruikt? Die mogen nooit gewist worden, wat lsblk er ook over zegt (bugos_files_schijven.wis_bezwaar).

@dataclass
class Koppeling:
    """Eén regel uit /proc/self/mountinfo: wat waar hangt."""
    nummer: str    # major:minor van het apparaat (bij btrfs een 'anoniem' nummer 0:NN)
    plek: str      # waar het hangt (het koppelpunt)
    soort: str     # het bestandssysteem (ext4, btrfs, nfs4, fuse.sshfs, ...)
    bron: str      # waar het vandaan komt (/dev/sdb1, of iets als 'overlay' of 'server:/pad')


def _proc() -> Path:
    """/proc, of een nep-/proc in een test (BUGOS_PROC, net als in Taakbeheer)."""
    return Path(os.environ.get("BUGOS_PROC", "/proc"))


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def _ontsnap(tekst: str) -> str:
    """mountinfo schrijft een spatie als \\040 (en tab, regeleinde en \\ ook zo): maak er weer gewone tekens van."""
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), tekst)


def koppelingen() -> list[Koppeling]:
    """Alles wat er nu gekoppeld is, uit /proc/self/mountinfo. Leeg als dat niet te lezen is.
    Vorm: 'ID OUDER MAJ:MIN WORTEL PLEK OPTIES [VELDEN...] - SOORT BRON SUPEROPTIES'."""
    try:
        tekst = (_proc() / "self" / "mountinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    uit = []
    for regel in tekst.splitlines():
        d = regel.split()
        if len(d) < 5:
            continue
        # Na veld 6 komen nul of meer 'optionele velden', dan een losse '-', dan soort, bron en opties.
        rest = d[d.index("-", 6) + 1:] if "-" in d[6:] else []
        uit.append(Koppeling(d[2], _ontsnap(d[4]), rest[0] if rest else "", _ontsnap(rest[1]) if len(rest) > 1 else ""))
    return uit


def _blok_map(naam: str) -> Path | None:
    """De map van een blokapparaat in /sys/class/block (sdb1, dm-0, loop0, nvme0n1p2), echt pad; None als het er
    niet is."""
    pad = _sys() / "class" / "block" / naam
    try:
        return pad.resolve(strict=True)
    except (OSError, RuntimeError):
        return None


def _hele_schijven(naam: str, diepte: int = 0) -> set[str]:
    """Op welke hele schijven staat dit blokapparaat? sdb1 -> {sdb}; een versleuteld of LVM-stuk (dm-0) -> de
    schijven van zijn 'slaves'; een loop-apparaat (het beeld van de live-stick) -> de schijf waar zijn bestand op
    staat. Begrensd op 8 lagen diep (een kring kan niet, maar zeker is zeker)."""
    if diepte > 8:
        return set()
    map_ = _blok_map(naam)
    if map_ is None:
        return set()
    if (map_ / "partition").exists():
        return {map_.parent.name}            # .../block/sdb/sdb1: de map erboven is de hele schijf
    uit: set[str] = set()
    try:
        slaven = [s.name for s in (map_ / "slaves").iterdir()]
    except OSError:
        slaven = []
    for s in slaven:
        uit |= _hele_schijven(s, diepte + 1)
    if map_.name.startswith("loop"):
        try:
            bestand = (map_ / "loop" / "backing_file").read_text(encoding="utf-8").strip()
            dev = os.stat(bestand).st_dev
            uit |= _van_nummer(f"{os.major(dev)}:{os.minor(dev)}", diepte + 1)
        except (OSError, ValueError):
            pass
    if not slaven and not map_.name.startswith(("loop", "dm-", "md", "zram", "ram", "nbd")):
        uit.add(map_.name)                   # zelf al een hele schijf (een stick zonder indeling, sr0)
    return uit


def _van_nummer(nummer: str, diepte: int = 0) -> set[str]:
    """De hele schijven onder een major:minor (/sys/dev/block/8:17 -> .../sdb/sdb1 -> {sdb})."""
    if not re.fullmatch(r"\d+:\d+", nummer) or nummer.startswith("0:"):
        return set()                         # 0:NN is geen echt apparaat (tmpfs, overlay, het nummer van btrfs)
    try:
        echt = (_sys() / "dev" / "block" / nummer).resolve(strict=True)
    except (OSError, RuntimeError):
        return set()
    return _hele_schijven(echt.name, diepte)


def _van_bron(bron: str) -> set[str]:
    """De hele schijven onder een bron als /dev/sdb1 of /dev/mapper/luks-... (dat is een snelkoppeling naar dm-N).
    In een test zonder echte /dev: dan telt de naam zelf (sdb1)."""
    if not bron.startswith("/dev/"):
        return set()
    naam = os.path.basename(os.path.realpath(bron))
    return _hele_schijven(naam)


def stations_in_gebruik(behalve: set[str] | frozenset[str] = frozenset()) -> set[str]:
    """Namen van de hele schijven (sdb, nvme0n1) die het draaiende systeem nu gebruikt: alles wat gekoppeld is
    behalve wat udisks voor jou opende (MEDIA_WORTELS), de leden van een btrfs die zo gekoppeld is (ook de tweede
    schijf van een RAID), actieve swap, en wat daar via versleuteling, LVM, RAID of een loop-bestand onder zit.
    Zo valt ook de schijf waar BugOS van draait (ook de live-stick) er altijd onder.

    behalve: mount points that do not count (exact paths, e.g. the /var/mnt/Games of a games drive). Only for showing
    a drive and for 'Use for games' itself; the checks before erasing never pass it."""
    uit: set[str] = set()
    btrfs_bronnen: set[str] = set()
    for k in koppelingen():
        if op_media_plek(k.plek) or k.plek in behalve:
            continue                         # door jou geopend: mag dicht (en wordt dat ook, vóór het wissen)
        uit |= _van_nummer(k.nummer) | _van_bron(k.bron)
        if k.soort == "btrfs" and k.bron.startswith("/dev/"):
            btrfs_bronnen.add(os.path.basename(os.path.realpath(k.bron)))
    # btrfs over meer schijven: /sys/fs/btrfs/<id>/devices/ noemt ze allemaal. Hoort er één bij een btrfs die het
    # systeem gebruikt, dan horen ze er allemaal bij.
    try:
        btrfs_mappen = list((_sys() / "fs" / "btrfs").iterdir())
    except OSError:
        btrfs_mappen = []
    for fs in btrfs_mappen:
        try:
            leden = {d.name for d in (fs / "devices").iterdir()}
        except OSError:
            continue
        if leden & btrfs_bronnen:
            for lid in leden:
                uit |= _hele_schijven(lid)
    # Actieve swap (een swap-stuk staat niet altijd als [SWAP] in lsblk, bijvoorbeeld in een container).
    try:
        swaps = (_proc() / "swaps").read_text(encoding="utf-8", errors="replace").splitlines()[1:]
    except OSError:
        swaps = []
    for regel in swaps:
        if regel.split():
            uit |= _van_bron(regel.split()[0])
    return uit


def fstab_sleutels(skip: set[int] | frozenset[int] = frozenset()) -> set[str]:
    """Wat /etc/fstab en /etc/crypttab noemen: 'UUID=...', 'PARTUUID=...', 'LABEL=...', 'PARTLABEL=...' en
    apparaten ('/dev/sdb1'). Een schijf die daarin staat, start het systeem zelf op (of probeert dat): wissen
    zou het opstarten laten mislukken. In een test: BUGOS_ETC in plaats van /etc.

    fstab schrijft een spatie als \\040 (fstab(5); mount leest 'LABEL=Mijn\\040Data' als het label 'Mijn Data'),
    net als mountinfo. Daarom telt elke waarde twee keer: zoals hij er staat, en met die tekens weer gewoon
    (_ontsnap). Een sleutel te veel kan alleen een 'nee' te veel geven, nooit een schijf te veel gewist.

    skip: line numbers of /etc/fstab (0-based, as splitlines counts) to leave out: the games line of the drive that
    'Use for games' looks at (games_lines), so that line alone does not count as 'in fstab for something else'."""
    etc = Path(os.environ.get("BUGOS_ETC", "/etc"))
    uit: set[str] = set()
    for naam, kolom in (("fstab", 0), ("crypttab", 1)):
        try:
            regels = (etc / naam).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for nummer, regel in enumerate(regels):
            if naam == "fstab" and nummer in skip:
                continue
            d = regel.split("#", 1)[0].split()
            if len(d) <= kolom:
                continue
            for waarde in {d[kolom], _ontsnap(d[kolom])}:
                _voeg_sleutels_toe(waarde, uit)
    return uit


def _voeg_sleutels_toe(waarde: str, uit: set[str]) -> None:
    """Eén waarde uit fstab of crypttab ('UUID=...', 'LABEL="Data"', '/dev/sdb1', '/dev/disk/by-label/...') als
    sleutels in 'uit' (zie fstab_sleutels en fstab_noemt)."""
    if "=" in waarde:
        soort, _, rest = waarde.partition("=")
        # LABEL="Data" en LABEL='Data' zijn ook goed (libblkid haalt de aanhalingstekens weg).
        uit.add(f"{soort.upper()}={rest.strip(chr(34) + chr(39)).lower()}")
    elif waarde.startswith("/dev/"):
        uit.add(waarde)
        # /dev/disk/by-id/ata-..., /dev/disk/by-path/... en /dev/mapper/... zijn snelkoppelingen naar het
        # apparaat zelf (/dev/sdb1, /dev/dm-0): ook dat apparaat telt dus.
        uit.add(os.path.realpath(waarde))
        # /dev/disk/by-uuid/<uuid> en /dev/disk/by-partuuid/<id> zijn dezelfde sleutels in een andere vorm.
        m = re.fullmatch(r"/dev/disk/by-(uuid|partuuid|label|partlabel)/(.+)", waarde)
        if m:
            uit.add(f"{m.group(1).upper()}={_ontsnap_udev(m.group(2)).lower()}")


def fstab_systeem_sleutels() -> set[str]:
    """The keys (as fstab_sleutels) of the /etc/fstab lines whose mount point is BugOS itself: /, /var, /home, /boot.

    Opening a drive goes through udisks, and udisks mounts a filesystem that fstab names at fstab's mount point. A
    second disk with the same UUID as the system (a copied or cloned disk) was mounted read-only on top of / at
    login (VM test 2026-12-12; Anaconda writes 'UUID=... / btrfs subvol=root,ro'). Programs kept running, but every
    sandboxed service (rpm-ostreed, and the step that writes a prepared update at shutdown) then started in that
    disk instead of BugOS and failed: updating was impossible. Such a filesystem is never 'a drive' to open."""
    etc = Path(os.environ.get("BUGOS_ETC", "/etc"))
    uit: set[str] = set()
    try:
        regels = (etc / "fstab").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return uit
    for regel in regels:
        d = regel.split("#", 1)[0].split()
        if len(d) < 2 or not systeem_plek(_ontsnap(d[1])):
            continue
        for waarde in {d[0], _ontsnap(d[0])}:
            _voeg_sleutels_toe(waarde, uit)
    return uit


# ===================================================================== games drives ===
# 'Use for games' (Disks and Files, /usr/libexec/bugos-drive-games): a second drive inside the computer opens at
# startup at /var/mnt/<name>, from one /etc/fstab line by UUID, so Steam (Flatpak) can keep its library on it. BugOS
# writes the marker comment on its own line right above that line, so 'Stop using for games' finds its own line again.
# A line the owner wrote by hand before BugOS could do this (UUID=... /var/mnt/Games ext4 defaults,nofail,... 0 2)
# counts as a games drive too.

GAMES_MARKER = "# bugos-games"
GAMES_FS = ("ext4", "btrfs", "xfs")   # what Steam on Linux handles well (no NTFS, exFAT or FAT: see bugos-drive-games)


@dataclass
class GamesLine:
    """One /etc/fstab line that opens a filesystem at /var/mnt/<name> by its UUID."""
    index: int             # the line number in /etc/fstab (0-based, as splitlines counts)
    uuid: str              # lowercase
    mountpoint: str        # /var/mnt/Games
    fstype: str
    options: str
    marked: bool           # BugOS wrote it: the GAMES_MARKER line is right above it

    @property
    def removable(self) -> bool:
        """May 'Stop using for games' remove this line? BugOS's own line, or a hand-written one of exactly the shape
        BugOS writes (by UUID, under /var/mnt, with nofail). Anything else stays: someone made it on purpose."""
        return self.marked or "nofail" in self.options.split(",")


def varmnt_root() -> str:
    """Where games drives open: /var/mnt (BUGOS_VARMNT in a test)."""
    return os.environ.get("BUGOS_VARMNT", "/var/mnt").rstrip("/") or "/var/mnt"


def games_lines(tekst: str | None = None) -> list[GamesLine]:
    """The lines of /etc/fstab (or of 'tekst') that open a filesystem by UUID directly under /var/mnt."""
    if tekst is None:
        try:
            tekst = (Path(os.environ.get("BUGOS_ETC", "/etc")) / "fstab").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
    wortel = varmnt_root()
    regels = tekst.splitlines()
    uit: list[GamesLine] = []
    for i, regel in enumerate(regels):
        d = regel.split("#", 1)[0].split()
        if len(d) < 3:
            continue
        m = re.fullmatch(r"UUID=([\"']?)([0-9A-Fa-f-]+)\1", d[0])
        plek = _ontsnap(d[1])
        if not m or not plek.startswith(wortel + "/"):
            continue
        naam = plek[len(wortel) + 1:]
        if not naam or "/" in naam or naam in (".", ".."):
            continue
        uit.append(GamesLine(index=i, uuid=m.group(2).lower(), mountpoint=plek, fstype=d[2],
                             options=d[3] if len(d) > 3 else "defaults",
                             marked=i > 0 and regels[i - 1].strip().startswith(GAMES_MARKER)))
    return uit


def games_mounts(tekst: str | None = None) -> dict[str, GamesLine]:
    """Games drives by filesystem UUID (lowercase). Two lines for one UUID: the first counts (as for mount)."""
    uit: dict[str, GamesLine] = {}
    for regel in games_lines(tekst):
        uit.setdefault(regel.uuid, regel)
    return uit


def _ontsnap_udev(tekst: str) -> str:
    """udev schrijft een spatie in /dev/disk/by-label als \\x20: maak er weer gewone tekens van."""
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), tekst)


def fstab_noemt(a: dict, sleutels: set[str]) -> bool:
    """Noemt /etc/fstab of /etc/crypttab dit stuk (een lsblk-regel)? Vergelijkt UUID, PARTUUID, LABEL, PARTLABEL
    (zonder op hoofdletters te letten) en het apparaat zelf."""
    if not sleutels:
        return False
    kandidaten = {f"{sleutel}={str(a.get(veld) or '').lower()}"
                  for sleutel, veld in (("UUID", "uuid"), ("PARTUUID", "partuuid"), ("LABEL", "label"),
                                        ("PARTLABEL", "partlabel")) if a.get(veld)}
    if a.get("path"):
        kandidaten.add(str(a["path"]))
    if a.get("kname"):
        kandidaten.add(f"/dev/{a['kname']}")   # een versleuteld stuk: /dev/mapper/luks-... is /dev/dm-N
    return bool(kandidaten & sleutels)


def lees_lsblk() -> list[dict]:
    nep = os.environ.get("BUGOS_LSBLK")  # voor tests en foto's: een vast lijstje in plaats van de echte schijven
    try:
        if nep is not None:
            return json.loads(Path(nep).read_text(encoding="utf-8")).get("blockdevices", []) if nep else []
        uit = subprocess.run(LSBLK, capture_output=True, text=True, timeout=4).stdout
        return json.loads(uit).get("blockdevices", [])
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def _plekken_van(a: dict) -> list[str]:
    return [m for m in (a.get("mountpoints") or [a.get("mountpoint")]) if m]


def _alle(a: dict):
    yield a
    for kind in a.get("children") or []:
        yield from _alle(kind)


def _getal(waarde) -> int | None:
    try:
        return int(waarde) if waarde is not None else None
    except (TypeError, ValueError):
        return None


def mmc_soort(naam: str) -> str:
    """'SD' voor een SD-kaart, 'MMC' voor ingebouwd eMMC-geheugen ('' als het niet te zien is)."""
    try:
        return (Path(os.environ.get("BUGOS_SYS", "/sys")) / "block" / naam / "device" / "type").read_text().strip()
    except OSError:
        return ""


# ============================================================ what is on a drive ===
# The owner's PC (2026-12-13): a 1 TB NVMe with BugOS, and a 2 TB disk with an older BugOS install on it (an EFI part,
# a 2.1 GB /boot and a btrfs labelled 'bugos'). Files showed 'Drive (2.1 GB)' and 'bugos': two confusing entries for
# one drive, and nothing said that an old system was on it. Now such a drive is one entry, "Second drive (old system)",
# its /boot is hidden, and Files offers to open the old home folder or to erase the drive for extra storage.

ESP_TYPES = {"c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "0xef"}
LINUX_BOOT_TYPES = {
    "bc13c2ff-59e6-4262-a352-b275fd6f7172",   # XBOOTLDR (/boot)
    "21686148-6449-6e6f-744e-656564454649",   # BIOS boot (GRUB on GPT)
}
LINUX_SYSTEM_TYPES = {
    "4f68bce3-e8cd-4db1-96e7-fbcaf984b709",   # root (x86-64)
    "b921b045-1df0-41c3-af44-4c6f280d3fae",   # root (ARM 64)
    "8484680c-9521-48c6-9c11-b0720656f69e",   # /usr (x86-64)
    "4d21b016-b534-45c2-a9fb-5c16e091fd2d",   # /var
}
WINDOWS_TYPES = {"e3c9e316-0b5c-4db8-817d-f92df00215ae",   # Microsoft reserved
                 "de94bba4-06d1-4d40-a16a-bfd50179d6ac",   # Windows recovery
                 "0x27"}
LINUX_FS = {"btrfs", "ext4", "ext3", "ext2", "xfs", "f2fs"}
BOOT_MAX = 4_300_000_000   # a Linux /boot is 0.5 to 2 GiB; bigger than ~4 GB is not a /boot
# Labels that an installer gives by itself and that tell you nothing: on a drive inside the computer BugOS shows a clear
# name instead ('Second drive'). A label you gave yourself stays. On a USB stick every label stays (the Switch stick is
# really called BUGOS).
NIETSZEGGEND = re.compile(r"^(bugos|fedora|fedora[_-].*|boot|root|rootfs|efi|esp|system|os|no[ _]?name|untitled|"
                          r"anaconda|localhost-live|linux)$", re.IGNORECASE)
SYSTEEM_LABELS = {"bugos": "BugOS", "fedora": "Fedora", "localhost-live": "Fedora"}
# Signs of a Linux system at the top of an open filesystem (also inside the btrfs subvolume 'root' or '@').
LINUX_TEKENS = ("ostree", "etc/os-release", "usr/lib/os-release", "root/ostree", "root/etc/os-release",
                "root/usr/lib/os-release", "@/etc/os-release", "@/usr/lib/os-release", "boot/loader/entries",
                "loader/entries", "grub2/grub.cfg", "boot/grub2", "boot/grub")
WINDOWS_TEKENS = ("Windows/System32", "bootmgr", "EFI/Microsoft")
RANGTELWOORDEN = (("Tweede schijf", "Second drive"), ("Derde schijf", "Third drive"), ("Vierde schijf", "Fourth drive"),
                  ("Vijfde schijf", "Fifth drive"), ("Zesde schijf", "Sixth drive"))


def _heeft(plek: str, tekens: tuple[str, ...]) -> bool:
    return any(os.path.lexists(os.path.join(plek, teken)) for teken in tekens)


def linux_teken(plek: str) -> bool:
    """Is there a Linux system (BugOS, Fedora, ...) at the top of this open filesystem?"""
    return _heeft(plek, LINUX_TEKENS)


def windows_teken(plek: str) -> bool:
    return _heeft(plek, WINDOWS_TEKENS)


def systeem_naam_van(plek: str) -> str:
    """The name of the system in an open filesystem, from its os-release ('BugOS', 'Fedora Linux'); '' if unknown."""
    for pad in ("usr/lib/os-release", "etc/os-release", "root/usr/lib/os-release", "root/etc/os-release"):
        try:
            tekst = Path(plek, pad).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"^NAME=\"?([^\"\n]+)", tekst, re.M)
        if m:
            return m.group(1).strip()
    # Fedora Atomic / BugOS: the system lives in an ostree deployment.
    for wortel in ("ostree/deploy", "root/ostree/deploy"):
        try:
            for os_map in sorted(Path(plek, wortel).iterdir()):
                naam = os_map.name
                return "BugOS" if naam == "bugos" else ("Fedora" if naam in ("fedora", "default") else naam)
        except OSError:
            continue
    return ""


def media_van(station: dict) -> str:
    """'nvme', 'ssd' or 'hdd' for a drive inside the computer, from lsblk (TRAN and ROTA); '' if lsblk does not say."""
    naam = station.get("name") or ""
    if station.get("tran") == "nvme" or naam.startswith("nvme"):
        return "nvme"
    rota = station.get("rota")
    if rota is None:
        return ""
    return "hdd" if rota in (True, 1, "1", "true") else "ssd"


def _stukken(station: dict) -> list[dict]:
    """The partitions of a whole drive (or the drive itself, for a filesystem without a partition table)."""
    delen = [k for k in station.get("children") or [] if k.get("type") == "part"]
    return delen or ([station] if station.get("fstype") else [])


def _is_boot_deel(a: dict) -> bool:
    """A Linux /boot: the XBOOTLDR or BIOS-boot type, or a small ext4/xfs (up to ~4 GB) without a label of its own
    (installers leave it empty or call it 'boot'). A small partition you named yourself is not a /boot."""
    soort = str(a.get("parttype") or "").lower()
    if soort in LINUX_BOOT_TYPES:
        return True
    return (a.get("fstype") or "") in LINUX_FS and 0 < (_getal(a.get("size")) or 0) <= BOOT_MAX \
        and str(a.get("label") or "").strip().lower() in ("", "boot")


def station_inhoud(station: dict) -> tuple[str, str]:
    """What is on this whole drive (a raw lsblk entry): ("oud_systeem", "BugOS"), ("windows", ""), ("data", ""),
    ("leeg", "") or ("", "") for a CD. Only for showing and offering the right actions: erasing has its own, much
    stricter checks (bugos_files_schijven._bezwaar)."""
    if station.get("type") == "rom":
        return "", ""
    stukken = _stukken(station)
    if not stukken:
        return "leeg", ""
    alles = [a for st in stukken for a in _alle(st)]
    soorten = {str(a.get("parttype") or "").lower() for a in alles}
    fss = {a.get("fstype") or "" for a in alles}
    plekken_ = [m for a in alles for m in _plekken_van(a)]
    if soorten & WINDOWS_TYPES or "BitLocker" in fss or any(windows_teken(m) for m in plekken_):
        return "windows", ""
    naam = ""
    linux = False
    for a in alles:
        label = str(a.get("label") or "").strip().lower()
        if (a.get("fstype") or "") in LINUX_FS and label in SYSTEEM_LABELS:
            linux, naam = True, naam or SYSTEEM_LABELS[label]
    for m in plekken_:
        if linux_teken(m):
            linux, naam = True, naam or systeem_naam_van(m)
    groot_linux = [a for a in stukken if (a.get("fstype") or "") in LINUX_FS and not _is_boot_deel(a)]
    opstart = soorten & (ESP_TYPES | LINUX_BOOT_TYPES | LINUX_SYSTEM_TYPES) or any(
        _is_boot_deel(a) and (a.get("fstype") or "") in LINUX_FS for a in stukken)
    if groot_linux and opstart and len(stukken) > 1:
        linux = True   # an EFI part or a /boot next to a big Linux filesystem: an installed system
    if linux and groot_linux:
        return "oud_systeem", naam or "Linux"
    return "data", ""


def _hoofddeel(station: dict) -> dict | None:
    """The main part of a drive with an old system: the biggest Linux filesystem that is not a /boot."""
    groot = [a for a in _stukken(station) if (a.get("fstype") or "") in LINUX_FS and not _is_boot_deel(a)]
    return max(groot, key=lambda a: _getal(a.get("size")) or 0) if groot else None


def rangnaam(nummer: int) -> str:
    """'Second drive' for the first drive after the system drive, then 'Third drive', ... ('Drive 7' after that)."""
    if 0 <= nummer < len(RANGTELWOORDEN):
        return t(*RANGTELWOORDEN[nummer])
    return t(f"Schijf {nummer + 2}", f"Drive {nummer + 2}")


def schijven(apparaten: list[dict] | None = None) -> list[Schijf]:
    """Alle schijven die je in Bestanden ziet (dus niet de schijf van BugOS zelf).

    Names are simple and clear: a label you gave yourself stays; otherwise 'Second drive', 'Third drive' (inside the
    computer, the system drive being the first), 'USB stick', 'External drive', 'SD card', 'CD/DVD'. The size is not in
    the name: Files shows it next to it. A drive with an old system on it is one entry, 'Second drive (old system)'."""
    apparaten = lees_lsblk() if apparaten is None else apparaten
    lijst: list[Schijf] = []
    # Filesystems of BugOS itself: named in fstab with a system mount point, or with the UUID of something mounted
    # there. A copy of the system disk has the same UUID; udisks would open it on top of / (fstab_systeem_sleutels).
    fstab_systeem = fstab_systeem_sleutels()
    systeem_uuids = {str(a.get("uuid")).lower() for station in apparaten for a in _alle(station)
                     if a.get("uuid") and any(systeem_plek(m) for m in _plekken_van(a))}
    rang = 0   # how many drives inside the computer we named so far (the system drive is the first, not counted)
    games = games_mounts()
    for station in apparaten:
        if station.get("type") not in ("disk", "rom"):
            continue  # geen loop-apparaten en dergelijke
        naam = station.get("name") or ""
        if naam.startswith(("zram", "loop", "ram", "nbd")):
            continue
        if re.fullmatch(r"mmcblk\d+(boot\d+|rpmb)", naam):
            continue   # vaste stukjes van ingebouwd eMMC-geheugen, geen echte schijf (U142)
        systeem = any(systeem_plek(m) for a in _alle(station) for m in _plekken_van(a))
        grootte_station = _getal(station.get("size")) or 0
        if station.get("type") == "rom":
            soort = "cd"
        elif naam.startswith("mmcblk"):
            # SD-kaart of ingebouwd eMMC-geheugen (goedkope laptops)? Dat zegt de kernel (U142).
            soort = "intern" if mmc_soort(naam) == "MMC" else "kaart"
        elif station.get("rm") or station.get("hotplug") or station.get("tran") == "usb":
            soort = "stick" if station.get("rm") or grootte_station <= 128 * 10**9 else "extern"
        else:
            soort = "intern"
        if systeem:
            continue  # de schijf van BugOS zelf: daar staat alles al onder 'Thuis'
        media = media_van(station) if soort == "intern" else ""
        pad_station = station.get("path") or f"/dev/{naam}"
        if soort != "cd" and grootte_station > 0 and not station.get("fstype") and not station.get("children"):
            # Helemaal leeg (nieuw gekocht of gewist): eerst 'In gebruik nemen', zoals in Windows.
            lijst.append(Schijf(
                apparaat=pad_station, soort=soort, station=pad_station,
                naam={"stick": t("USB-stick", "USB stick"),
                      "extern": t("Externe schijf", "External drive"),
                      "kaart": t("SD-kaart", "SD card")}.get(soort, t("Nieuwe schijf", "New drive")),
                grootte=grootte_station, nieuw=True, media=media, inhoud="leeg",
                udisks_deel=udisks_pad(station.get("kname") or naam)))
            if soort == "intern":
                rang += 1
            continue
        inhoud, systeem_naam = station_inhoud(station) if soort in ("intern", "extern") else ("", "")
        hoofd = _hoofddeel(station) if inhoud == "oud_systeem" else None
        voor = len(lijst)
        kandidaten = [station] if station.get("fstype") and not station.get("children") else \
            [k for k in station.get("children") or [] if k.get("type") == "part"]
        for deel in kandidaten:
            fs = deel.get("fstype") or ""
            if not fs or fs in VERBORGEN_FS or (deel.get("parttype") or "").lower() in VERBORGEN_TYPES:
                continue
            if hoofd is not None and deel is not hoofd and _is_boot_deel(deel):
                continue  # the /boot of the old system: you never need it, the drive is one entry (the main part)
            grootte = _getal(deel.get("size")) or 0
            fs_deel, versleuteld, op_slot = deel, fs in SLOT_FS, False
            if versleuteld:
                open_slot = next((k for k in deel.get("children") or [] if k.get("type") == "crypt"), None)
                if open_slot is not None:
                    fs_deel = open_slot
                else:
                    op_slot = True
            plekken_ = _plekken_van(fs_deel)
            if any(systeem_plek(m) for m in plekken_):
                continue  # hier staat BugOS zelf op
            if not plekken_ and (fstab_noemt(fs_deel, fstab_systeem) or
                                 str(fs_deel.get("uuid") or "").lower() in systeem_uuids):
                continue  # a copy of the system disk, or a system filesystem from fstab: never open (see above)
            if soort == "intern" and not plekken_ and grootte < 10**9:
                continue  # kleine verborgen stukjes van de fabrikant
            label = (fs_deel.get("label") or deel.get("label") or "").strip()
            if label.upper() in ("NO NAME", "NO_NAME", "UNTITLED"):
                label = ""
            if (soort == "intern" or deel is hoofd) and NIETSZEGGEND.match(label):
                label = ""   # 'bugos', 'fedora', 'boot', ...: a label the installer gave, not you
            if deel is hoofd:
                label = (label or (rangnaam(rang) if soort == "intern" else t("Externe schijf", "External drive"))) \
                    + t(" (oud systeem)", " (old system)")
            if not label:
                if soort == "intern" and inhoud == "windows" and fs_deel.get("fstype") == "ntfs":
                    label = t("Windows-schijf", "Windows drive")
                else:
                    label = {
                        "stick": t("USB-stick", "USB stick"),
                        "extern": t("Externe schijf", "External drive"),
                        "kaart": t("SD-kaart", "SD card"),
                        "cd": t("Cd/dvd", "CD/DVD"),
                    }.get(soort) or rangnaam(rang)
            wortel = plekken_[0] if plekken_ else ""
            lijst.append(Schijf(
                apparaat=deel.get("path") or f"/dev/{deel.get('name')}", naam=label, soort=soort,
                station=pad_station,
                fs_apparaat=fs_deel.get("path") or f"/dev/{fs_deel.get('name')}", wortel=wortel,
                grootte=_getal(fs_deel.get("fssize")) or grootte, vrij=_getal(fs_deel.get("fsavail")) if wortel else None,
                op_slot=op_slot, versleuteld=versleuteld, fs=fs_deel.get("fstype") or fs,
                udisks_deel=udisks_pad(deel.get("kname") or deel.get("name") or ""),
                udisks_fs=udisks_pad(fs_deel.get("kname") or fs_deel.get("name") or ""),
                media=media, inhoud="oud_systeem" if deel is hoofd else ("data" if inhoud == "oud_systeem" else inhoud),
                systeem_naam=systeem_naam if deel is hoofd else "", uuid=str(fs_deel.get("uuid") or "").lower(),
                games=games[str(fs_deel.get("uuid") or "").lower()].mountpoint
                if soort == "intern" and str(fs_deel.get("uuid") or "").lower() in games else ""))
        if soort == "intern" and len(lijst) > voor:
            rang += 1
    gezien: dict[str, int] = {}
    for s in lijst:  # twee keer dezelfde naam? Dan "USB-stick (2)"
        gezien[s.naam] = gezien.get(s.naam, 0) + 1
        if gezien[s.naam] > 1:
            s.naam = f"{s.naam} ({gezien[s.naam]})"
    return lijst


# ================================================== cloud and network drives ===
# Not block devices: they show up as mounts in /proc/self/mountinfo. rclone (Cloud backup, or your own 'rclone mount')
# is 'fuse.rclone' with the remote as its source ('bugos-onedrive:'); a network share is cifs/smb3/nfs/sshfs/davfs.
# Only what is mounted for you (somewhere in your home folder, /run/media, /mnt, /var/mnt or /media) shows up.

NETWERK_FS = {"cifs", "smb3", "nfs", "nfs4", "fuse.sshfs", "davfs", "fuse.davfs2", "9p"}
WOLK_NAMEN = {"onedrive": "OneDrive", "gdrive": "Google Drive", "drive": "Google Drive", "dropbox": "Dropbox",
              "box": "Box", "pcloud": "pCloud", "mega": "MEGA", "icloud": "iCloud", "proton": "Proton Drive",
              "protondrive": "Proton Drive", "nextcloud": "Nextcloud", "webdav": "WebDAV"}


def _wolk_naam(bron: str) -> str:
    """'bugos-onedrive:' -> 'OneDrive'; 'mijn-dropbox:Foto's' -> 'Dropbox'; anything else: the remote's own name."""
    remote = bron.split(":", 1)[0]
    for stuk in reversed(re.split(r"[-_ ]", remote.lower())):
        if stuk in WOLK_NAMEN:
            return WOLK_NAMEN[stuk]
    return remote or "Cloud"


def andere_plekken(koppels: list[Koppeling] | None = None) -> list[Schijf]:
    """Cloud and network drives that are mounted for you: 'Cloud: OneDrive', 'Network: photos'. Always open."""
    koppels = koppelingen() if koppels is None else koppels
    thuis_ = str(Path.home())
    plekken_ = (thuis_ + "/", os.path.realpath(thuis_) + "/", "/run/media/", "/media/", "/mnt/", "/var/mnt/")
    uit: list[Schijf] = []
    for k in koppels:
        if not k.plek.startswith(plekken_):
            continue
        if k.soort == "fuse.rclone":
            naam, soort = f"Cloud: {_wolk_naam(k.bron)}", "wolk"
        elif k.soort in NETWERK_FS:
            deel = k.bron.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1] or k.bron
            naam, soort = t(f"Netwerk: {deel}", f"Network: {deel}"), "netwerk"
        else:
            continue
        uit.append(Schijf(apparaat=f"{soort}:{k.plek}", naam=naam, soort=soort, station="", wortel=k.plek, fs=k.soort))
    return uit


def oude_thuismappen(wortel: str) -> list[Path]:
    """The home folders on an old system, from the top of its open filesystem: home/<name> (the btrfs subvolume 'home'
    that the Fedora and BugOS installer makes), var/home/<name>, inside the subvolume 'root' or '@', and inside an
    ostree deployment. Without hidden folders and lost+found. Empty if there are none (or you may not look)."""
    plekken_: list[Path] = []
    for sub in ("home", "@home", "var/home", "root/home", "root/var/home", "@/home", "@/var/home"):
        plekken_.append(Path(wortel, sub))
    for deploy in ("ostree/deploy", "root/ostree/deploy"):
        try:
            plekken_ += [d / "var" / "home" for d in sorted(Path(wortel, deploy).iterdir())]
        except OSError:
            pass
    uit: list[Path] = []
    for plek in plekken_:
        try:
            if plek.is_symlink():
                continue   # /home -> var/home on an ostree system: the real folder is found by itself
            for kind in sorted(plek.iterdir()):
                if kind.is_dir() and not kind.is_symlink() and not kind.name.startswith(".") \
                        and kind.name != "lost+found" and kind not in uit:
                    uit.append(kind)
        except OSError:
            continue
    return uit


# ========================================================= open automatically at login ===
# Every drive inside the computer opens at login (bugos-open-drives), like D: in Windows. In Disks you can switch that
# off per drive; the choice is kept per filesystem (its UUID) in ~/.config/bugos/drives.json.

def _instellingen_bestand() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "drives.json"


def niet_automatisch() -> set[str]:
    """The UUIDs of the drives that should not open by themselves at login."""
    try:
        data = json.loads(_instellingen_bestand().read_text(encoding="utf-8"))
        return {str(u).lower() for u in data.get("niet_openen", []) if u}
    except (OSError, ValueError, AttributeError):
        return set()


def zet_automatisch(uuid: str, aan: bool) -> bool:
    """Open this drive at login (aan) or not. False if it could not be saved."""
    if not uuid:
        return False
    nu = niet_automatisch()
    nu = nu - {uuid.lower()} if aan else nu | {uuid.lower()}
    pad = _instellingen_bestand()
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_suffix(".nieuw")
        tijdelijk.write_text(json.dumps({"niet_openen": sorted(nu)}, indent=1), encoding="utf-8")
        os.replace(tijdelijk, pad)
        return True
    except OSError:
        return False


# =========================================================== where the computer starts from ===
# Erasing a drive with an old system on it is only allowed when BugOS can see that the computer did not start from that
# drive this time. UEFI keeps that in two variables: BootCurrent (the boot entry the firmware used; its device path has
# the PARTUUID of the EFI partition) and, with systemd-boot, LoaderDevicePartUUID.

EFI_GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
EFI_LOADER = "4a67b082-0a4c-41cf-b6c7-440b29bb8c4f"


def _efivars() -> Path:
    return _sys() / "firmware" / "efi" / "efivars"


def efi_computer() -> bool:
    """Did this computer start with UEFI (not the old BIOS way)?"""
    return (_sys() / "firmware" / "efi").is_dir()


def _hd_partuuids(data: bytes) -> set[str]:
    """The partition GUIDs in a UEFI device path: each 'hard drive' node (type 4, subtype 1, length 42) has the GUID of
    its partition at byte 24 (signature type 2 = GUID)."""
    import uuid as _uuid
    uit, i = set(), 0
    while True:
        i = data.find(b"\x04\x01\x2a\x00", i)
        if i < 0 or i + 42 > len(data):
            return uit
        if data[i + 41] == 2:
            uit.add(str(_uuid.UUID(bytes_le=bytes(data[i + 24:i + 40]))).lower())
        i += 1


def opstart_partuuids() -> set[str] | None:
    """The PARTUUIDs of the partition(s) the computer started from this time; None if BugOS cannot tell (no UEFI, or
    the variables cannot be read, or the boot entry has no partition in it)."""
    if not efi_computer():
        return None
    uit: set[str] = set()
    try:
        huidig = (_efivars() / f"BootCurrent-{EFI_GLOBAL}").read_bytes()
        if len(huidig) >= 6:
            nummer = int.from_bytes(huidig[4:6], "little")
            uit |= _hd_partuuids((_efivars() / f"Boot{nummer:04X}-{EFI_GLOBAL}").read_bytes()[4:])
    except OSError:
        pass
    try:
        lader = (_efivars() / f"LoaderDevicePartUUID-{EFI_LOADER}").read_bytes()[4:]
        tekst = lader.decode("utf-16-le", errors="ignore").strip("\x00").strip().lower()
        if tekst:
            uit.add(tekst)
    except OSError:
        pass
    return uit or None


def openen_stappen(s: Schijf) -> list[str]:
    """Hoe zetten we deze schijf open? (Een wachtwoord vraagt KDE zelf, in een eigen venster.)"""
    if s.op_slot:
        return ["solid-hardware6", "mount", s.udisks_deel or udisks_pad(Path(s.apparaat).name)]
    return ["udisksctl", "mount", "-b", s.fs_apparaat or s.apparaat]


def gvariant_tekst(tekst: str) -> str:
    return "'" + tekst.replace("\\", "\\\\").replace("'", "\\'") + "'"


def udisks_opdracht(pad: str, methode: str, *args: str) -> list[str]:
    """Iets vragen aan udisks (de schijvendienst). Een wachtwoord vraagt KDE zelf, als dat nodig is."""
    return ["gdbus", "call", "--system", "--interactive", "--timeout", "3600", "--dest", "org.freedesktop.UDisks2",
            "--object-path", pad, "--method", f"org.freedesktop.UDisks2.{methode}", *args]


def dicht_stappen(s: Schijf) -> list[list[str]]:
    """Eerst dicht (als hij open is), en een versleutelde schijf ook weer op slot."""
    stappen = [["udisksctl", "unmount", "-b", s.fs_apparaat or s.apparaat]] if s.wortel else []
    if s.versleuteld and not s.op_slot:
        stappen.append(["udisksctl", "lock", "-b", s.apparaat])
    return stappen


# exFAT: 11 tekens (exfatprogs en udisks weigeren een langere naam, en dan mislukt wissen of instellen).
MAX_NAAM = {"vfat": 11, "exfat": 11, "ntfs": 32, "ext4": 16, "ext3": 16, "ext2": 16, "btrfs": 255, "xfs": 12}


def hernoem_stappen(s: Schijf, naam: str) -> list[list[str]]:
    """Een andere naam voor de stick (het etiket). Dicht, naam erop, weer open."""
    stappen = [["udisksctl", "unmount", "-b", s.fs_apparaat or s.apparaat]] if s.wortel else []
    stappen.append(udisks_opdracht(s.udisks_fs, "Filesystem.SetLabel", gvariant_tekst(naam), "{}"))
    stappen.append(["udisksctl", "mount", "-b", s.fs_apparaat or s.apparaat])
    return stappen


def repareer_stappen(s: Schijf) -> list[list[str]]:
    """Controleren en repareren (zoals 'Scannen en herstellen' in Windows). Dicht, repareren, weer open."""
    stappen = [["udisksctl", "unmount", "-b", s.fs_apparaat or s.apparaat]] if s.wortel else []
    stappen.append(udisks_opdracht(s.udisks_fs, "Filesystem.Repair", "{}"))
    stappen.append(["udisksctl", "mount", "-b", s.fs_apparaat or s.apparaat])
    return stappen


def leegmaak_stappen(s: Schijf, naam: str) -> list[list[str]]:
    """Alles wissen en opnieuw beginnen (formatteren), als exFAT: dat werkt ook op Windows, Mac en tv's."""
    stappen = dicht_stappen(s)
    opties = "{'label': <" + gvariant_tekst(naam) + ">, 'update-partition-type': <true>}"
    stappen.append(udisks_opdracht(s.udisks_deel, "Block.Format", gvariant_tekst("exfat"), opties))
    stappen.append(["udisksctl", "mount", "-b", s.apparaat])
    return stappen


def uitwerp_stappen(lijst: list[Schijf], station: str) -> tuple[list[list[str]], list[str]]:
    """Wat moet er gebeuren voor 'Veilig verwijderen'? Alle delen dicht, dan de stroom eraf.

    Geeft (stappen die moeten lukken, laatste stap die mag mislukken)."""
    stappen: list[list[str]] = []
    for s in lijst:
        if s.station != station:
            continue
        if s.wortel:
            stappen.append(["udisksctl", "unmount", "-b", s.fs_apparaat or s.apparaat])
        if s.versleuteld and not s.op_slot:
            stappen.append(["udisksctl", "lock", "-b", s.apparaat])
    if station.startswith("/dev/sr"):
        return stappen, ["eject", station]
    return stappen, ["udisksctl", "power-off", "-b", station]


def eerste_deel(station: str) -> str:
    """Het eerste stuk van een schijf: /dev/sdb -> /dev/sdb1, /dev/nvme1n1 -> /dev/nvme1n1p1."""
    return f"{station}p1" if station[-1:].isdigit() else f"{station}1"


def klaarmaak_stappen(s: Schijf, naam: str) -> list[list[str]]:
    """Een nieuwe, lege schijf klaarmaken, zoals Schijfbeheer in Windows: indelen, één stuk, formatteren.

    In de computer: ext4 (snel en betrouwbaar) en van jou. Los (stick, externe schijf): exFAT, werkt overal."""
    station = udisks_pad(Path(s.station).name)
    if s.los:
        tabel, soort_deel, fs, extra = "dos", "0x07", "exfat", ""
    else:
        tabel, soort_deel, fs, extra = "gpt", "", "ext4", ", 'take-ownership': <true>"
    opties = "{'label': <" + gvariant_tekst(naam) + ">" + extra + "}"
    return [
        udisks_opdracht(station, "Block.Format", gvariant_tekst(tabel), "{}"),
        udisks_opdracht(station, "PartitionTable.CreatePartitionAndFormat", "1048576", "0", gvariant_tekst(soort_deel),
                        gvariant_tekst(""), "{}", gvariant_tekst(fs), opties),
        ["udisksctl", "mount", "-b", eerste_deel(s.station)],
    ]


_al_geprobeerd: set = set()


def losse_openen(lijst: list[Schijf] | None = None) -> int:
    """Zet USB-sticks, externe schijven en SD-kaarten die er net in zitten open (zonder te vragen), zodat Back-up
    en Overstap ze zien. KDE doet dat standaard niet (automount staat uit) (U139). Geeft hoeveel er opengingen."""
    if lijst is None:
        ruw = lees_lsblk()
        if not ruw:
            # lsblk gaf even niets (de systeemschijf staat er altijd in): dan niets weten en niets vergeten (U200).
            return 0
        lijst = schijven(ruw)
    # Een stick die eruit is gehaald en weer terugkomt, mag opnieuw (alleen wat er nog in zit, blijft 'geprobeerd') (U183).
    # Alleen op het apparaat (niet de grootte: die is open de grootte van het bestandssysteem, dicht die van de
    # partitie). Ook als er nu geen enkele losse schijf meer is: dan is de lijst leeg (U214).
    nog = {s.fs_apparaat or s.apparaat for s in lijst}
    _al_geprobeerd.intersection_update(nog)
    gedaan = 0
    for s in lijst:
        if s.soort in ("stick", "extern", "kaart") and not s.wortel and not s.op_slot and not s.nieuw and s.fs:
            # Elke schijf maar één keer proberen: zette je hem zelf dicht ('Veilig verwijderen'), of lukt openen
            # niet (een kapotte stick), dan niet elke 3 seconden opnieuw (U164).
            sleutel = s.fs_apparaat or s.apparaat
            if sleutel in _al_geprobeerd:
                continue
            _al_geprobeerd.add(sleutel)
            try:
                if subprocess.run(["udisksctl", "mount", "-b", s.fs_apparaat or s.apparaat, "--no-user-interaction"],
                                  capture_output=True, timeout=20).returncode == 0:
                    gedaan += 1
            except (OSError, subprocess.SubprocessError):
                pass
    return gedaan


_openen_bezig = []


def losse_openen_op_achtergrond() -> None:
    """losse_openen() in een eigen draad (udisks kan even duren): het venster loopt niet vast. De volgende keer
    kijken ziet de stick dan open."""
    if _openen_bezig:
        return
    import threading

    def werk() -> None:
        try:
            losse_openen()
        except Exception:  # noqa: BLE001  zonder lsblk/udisks: dan niet
            pass
        finally:
            _openen_bezig.clear()

    _openen_bezig.append(1)
    threading.Thread(target=werk, daemon=True).start()


def auto_open_stappen(lijst: list[Schijf]) -> list[list[str]]:
    """Welke schijven gaan vanzelf open na het inloggen? Alle schijven die in de computer zitten
    (zoals D: in Windows), behalve schijven op slot of nieuwe, lege schijven, and drives you switched off in Disks.
    Not a games drive either: the system itself opens that one at startup (/etc/fstab), at /var/mnt."""
    uit = niet_automatisch()   # switched off in Disks ('Open at login')
    return [["udisksctl", "mount", "-b", s.fs_apparaat or s.apparaat, "--no-user-interaction"]
            for s in lijst if s.soort == "intern" and not s.wortel and not s.op_slot and not s.nieuw and s.fs
            and not (s.uuid and s.uuid in uit) and not s.games]
