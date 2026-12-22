"""BugOS Disks: every drive in the computer, its partitions, its health, and what you can do with it.

Like Disk Management in Windows, in plain words. This module has no window (that is bugos_disks_venster.py, started by
/usr/bin/bugos-disks): it reads the drives (lsblk), works out what is on them and what may be done, reads their health
(udisks, or smartctl through pkexec), and builds the udisks commands. The test (tools/test_disks.py) runs it with fake
lsblk output and fake programs.

Safety comes first, the same way as in Files (bugos_files_schijven): every 'no' wins.
  - The drive BugOS runs from, or that the running system uses in any way (bugos_drives.stations_in_gebruik), is never
    changed: no format, no delete, no new partition, no erase. You can only look at it.
  - Nothing that /etc/fstab or /etc/crypttab names, nothing that is open anywhere but /run/media.
  - Inside the computer: never a part of Windows, never a part with a system on it (erasing a whole drive with an old
    Linux/BugOS has its own rules, bugos_files_schijven._bezwaar(oud_systeem=True)), never a part BugOS cannot look into
    (open it first).
  - Every destructive action asks first, in plain words, and checks again right before it starts (same drive, same
    partitions, everything closed).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import t
from bugos_drives import (
    ESP_TYPES, GPT_DATA_WINDOWS, LINUX_BOOT_TYPES, LINUX_FS, MAX_NAAM, NIETSZEGGEND, SLOT_FS, VERBORGEN_FS, _alle,
    _getal, _hoofddeel, _is_boot_deel, _plekken_van, fstab_noemt, fstab_sleutels, gvariant_tekst, linux_teken, losse_tabel,
    mmc_soort, mooie_maat, op_media_plek, rangnaam, station_inhoud, stations_in_gebruik, systeem_plek, udisks_opdracht,
    udisks_pad, windows_teken,
)
from bugos_files_schijven import (
    OPSTART_FS, OPSTART_TYPES, _bezwaar, _identiteit, _start_bezwaar, _te_bekijken, bezwaar_uitleg,
)

# More columns than Files needs: START (where a partition begins, in 512-byte sectors) for the bar with the free space,
# FSUSED, MODEL, SERIAL and ROTA for the drive itself, DISK-SEQ to recognise it again (see identiteit). All in
# util-linux 2.39 and newer (Fedora 44 has 2.41).
LSBLK = ["lsblk", "-J", "-b", "-o",
         "NAME,KNAME,PATH,TYPE,SIZE,START,FSTYPE,FSVER,FSAVAIL,FSSIZE,FSUSED,LABEL,MODEL,SERIAL,DISK-SEQ,ROTA,RM,HOTPLUG,"
         "TRAN,MOUNTPOINTS,PARTTYPE,PARTTYPENAME,PTTYPE,PTUUID,PARTFLAGS,UUID,PARTUUID,PARTLABEL"]
MIN_VRIJ = 16 * 1024 * 1024   # free space smaller than this is not worth a partition (alignment leftovers)
GPT_DATA_LINUX = "0fc63daf-8483-4772-8e79-3d69d8477de4"
# The old table (MBR): an extended partition is only a frame around the partitions with number 5 and up. The kernel gives
# it a size of 1 kB; deleting or formatting it takes everything inside along.
EXTENDED_TYPES = {"0x5", "0xf", "0x85"}


def lees_lsblk() -> list[dict]:
    """The drives as lsblk sees them. BUGOS_LSBLK: a fixed list (tests and screenshots), like bugos_drives."""
    nep = os.environ.get("BUGOS_LSBLK")
    try:
        if nep is not None:
            return json.loads(Path(nep).read_text(encoding="utf-8")).get("blockdevices", []) if nep else []
        uit = subprocess.run(LSBLK, capture_output=True, text=True, timeout=6).stdout
        return json.loads(uit).get("blockdevices", [])
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


# ===================================================================== the model ===

@dataclass
class Deel:
    """One partition (or a whole drive without partitions, or a CD)."""
    pad: str                  # /dev/sdb1
    kname: str
    grootte: int
    begin: int | None         # bytes from the start of the drive (None: lsblk did not say)
    fs: str = ""              # the filesystem where the files are (inside an open lock: the one inside)
    label: str = ""
    soort: str = ""           # the partition type (GPT GUID or '0x07'), lowercase
    uuid: str = ""
    wortel: str = ""          # where it is open; '' = closed
    gebruikt: int | None = None
    vrij: int | None = None
    versleuteld: bool = False
    op_slot: bool = False
    fs_pad: str = ""          # the device with the files (an open lock: /dev/mapper/luks-...)
    fs_kname: str = ""
    rol: str = "data"         # efi, boot, swap, msr, herstel, windows, systeem, lvm, slot, leeg, extended, data
    ruw: dict = field(default_factory=dict, repr=False)

    @property
    def naam(self) -> str:
        """What the partition is called: its own label, or what it is for."""
        if self.label and self.rol not in ("efi", "msr", "herstel") and not NIETSZEGGEND.match(self.label):
            return self.label   # a name you gave it; 'bugos', 'fedora', 'boot', ... were given by an installer
        return {
            "efi": t("Opstartdeel (EFI)", "Start-up part (EFI)"),
            "boot": t("Opstartdeel (/boot)", "Start-up part (/boot)"),
            "swap": t("Wisselgeheugen (swap)", "Swap space"),
            "msr": t("Gereserveerd voor Windows", "Reserved for Windows"),
            "herstel": t("Windows-herstel", "Windows recovery"),
            "windows": "Windows",
            "systeem": "BugOS",
            "oud": t("Oud systeem", "Old system"),
            "lvm": t("Deel van een groep (LVM/RAID)", "Part of a group (LVM/RAID)"),
            "slot": t("Versleuteld (op slot)", "Encrypted (locked)"),
            "leeg": t("Niet geformatteerd", "Not formatted"),
            "extended": t("Uitgebreid deel", "Extended partition"),
        }.get(self.rol) or t("Gegevens", "Data")

    @property
    def fs_naam(self) -> str:
        """The filesystem in words people know."""
        return {"vfat": "FAT32", "exfat": "exFAT", "ntfs": "NTFS", "ext4": "ext4", "ext3": "ext3", "ext2": "ext2",
                "btrfs": "btrfs", "xfs": "XFS", "swap": "swap", "crypto_LUKS": t("versleuteld", "encrypted"),
                "BitLocker": "BitLocker", "iso9660": t("cd/dvd", "CD/DVD"), "LVM2_member": "LVM",
                "f2fs": "F2FS"}.get(self.fs, self.fs or "—")


@dataclass
class Station:
    """One whole drive."""
    pad: str                  # /dev/sdb
    kname: str
    grootte: int
    model: str = ""
    serie: str = ""
    soort: str = ""           # nvme, ssd, hdd, usb, kaart, cd, emmc
    los: bool = False         # can be unplugged (USB stick, external drive, SD card, CD)
    tabel: str = ""           # gpt, dos, '' (no partition table)
    systeem: bool = False     # the running BugOS uses this drive
    inhoud: str = ""          # bugos (this system), oud_systeem, windows, data, leeg
    systeem_naam: str = ""
    volgnaam: str = ""        # 'Second drive', 'Third drive' (inside the computer, in the same order as Files)
    delen: list[Deel] = field(default_factory=list)
    ruw: dict = field(default_factory=dict, repr=False)

    @property
    def naam(self) -> str:
        if self.systeem:
            return t("Systeemschijf", "System drive")
        return self.volgnaam or soort_naam(self.soort)

    @property
    def icoon(self) -> str:
        if self.systeem:
            return "systeemschijf"
        return {"nvme": "ssd", "ssd": "ssd", "hdd": "hdd", "usb": "usb", "extern": "schijf_extern", "kaart": "kaart",
                "cd": "cd", "emmc": "ssd"}.get(self.soort, "opslag")

    @property
    def wat_erop(self) -> str:
        """'What's on it', in a few words."""
        if self.systeem:
            return t("BugOS (dit systeem)", "BugOS (this system)")
        return {
            "oud_systeem": t(f"Een oud systeem ({self.systeem_naam or 'Linux'})",
                             f"An old system ({self.systeem_naam or 'Linux'})"),
            "windows": "Windows",
            "leeg": t("Leeg", "Empty"),
            "data": t("Je bestanden", "Your files"),
        }.get(self.inhoud, "")


def soort_naam(soort: str) -> str:
    return {"nvme": t("NVMe-SSD", "NVMe SSD"), "ssd": "SSD", "hdd": t("Harde schijf", "Hard disk"),
            "usb": t("USB-stick", "USB stick"), "extern": t("Externe schijf", "External drive"),
            "kaart": t("SD-kaart", "SD card"), "cd": t("Cd/dvd", "CD/DVD"), "emmc": t("Ingebouwd geheugen", "Built-in memory")
            }.get(soort, t("Schijf", "Drive"))


def _rol(a: dict, station: dict, inhoud: str, systeem: bool) -> str:
    soort, fs = str(a.get("parttype") or "").lower(), a.get("fstype") or ""
    if soort in ESP_TYPES:
        return "efi"
    if soort == "e3c9e316-0b5c-4db8-817d-f92df00215ae":
        return "msr"
    if soort in ("de94bba4-06d1-4d40-a16a-bfd50179d6ac", "0x27"):
        return "herstel"
    if soort in EXTENDED_TYPES:
        return "extended"
    if fs == "swap":
        return "swap"
    if fs in ("LVM2_member", "linux_raid_member", "zfs_member"):
        return "lvm"
    if fs in SLOT_FS and not any(k.get("type") == "crypt" for k in a.get("children") or []):
        return "slot"
    if not fs:
        return "leeg"
    if soort in LINUX_BOOT_TYPES or (inhoud in ("oud_systeem", "bugos") and _is_boot_deel(a)) or \
            any(m in ("/boot", "/boot/efi", "/efi") for m in _plekken_van(a)):
        return "boot"
    if systeem and any(systeem_plek(m) for x in _alle(a) for m in _plekken_van(x)):
        return "systeem"
    if inhoud == "windows" and fs == "ntfs":
        return "windows"
    if inhoud == "oud_systeem" and a is _hoofddeel(station):
        return "oud"
    return "data"


def stations(apparaten: list[dict] | None = None) -> list[Station]:
    """Every whole drive (not loop devices, zram or the fixed parts of eMMC), with its partitions."""
    apparaten = lees_lsblk() if apparaten is None else apparaten
    in_gebruik = stations_in_gebruik()
    uit: list[Station] = []
    for st in apparaten:
        naam = st.get("name") or ""
        if st.get("type") not in ("disk", "rom") or naam.startswith(("zram", "loop", "ram", "nbd")) or \
                re.fullmatch(r"mmcblk\d+(boot\d+|rpmb)", naam):
            continue
        kname = st.get("kname") or naam
        systeem = kname in in_gebruik or any(systeem_plek(m) for a in _alle(st) for m in _plekken_van(a))
        los = bool(st.get("rm") or st.get("hotplug") or st.get("tran") == "usb")
        grootte = _getal(st.get("size")) or 0
        if st.get("type") == "rom":
            soort = "cd"
        elif naam.startswith("mmcblk"):
            soort, los = ("emmc", False) if mmc_soort(naam) == "MMC" else ("kaart", True)
        elif los:
            soort = "usb" if st.get("rm") or grootte <= 128 * 10**9 else "extern"
        elif st.get("tran") == "nvme" or naam.startswith("nvme"):
            soort = "nvme"
        else:
            rota = st.get("rota")
            soort = "hdd" if rota in (True, 1, "1", "true") else ("ssd" if rota is not None else "")
        inhoud, systeem_naam = station_inhoud(st)
        if systeem:
            inhoud = "bugos"
        station = Station(pad=st.get("path") or f"/dev/{naam}", kname=kname, grootte=grootte,
                          model=" ".join(str(st.get("model") or "").split()), serie=str(st.get("serial") or "").strip(),
                          soort=soort, los=los, tabel=str(st.get("pttype") or "").lower(), systeem=systeem,
                          inhoud=inhoud, systeem_naam=systeem_naam, ruw=st)
        stukken = [k for k in st.get("children") or [] if k.get("type") == "part"] or (
            [st] if st.get("fstype") or st.get("type") == "rom" else [])
        for a in stukken:
            fs_a = a
            slot = next((k for k in a.get("children") or [] if k.get("type") == "crypt"), None)
            if slot is not None:
                fs_a = slot
            plekken_ = _plekken_van(fs_a)
            begin = _getal(a.get("start"))
            gebruikt = _getal(fs_a.get("fsused"))
            vrij = _getal(fs_a.get("fsavail"))
            station.delen.append(Deel(
                pad=a.get("path") or f"/dev/{a.get('name')}", kname=a.get("kname") or a.get("name") or "",
                grootte=_getal(a.get("size")) or 0, begin=begin * 512 if begin is not None and a is not st else
                (0 if a is st else None),
                fs=fs_a.get("fstype") or a.get("fstype") or "", label=str(fs_a.get("label") or a.get("label") or ""),
                soort=str(a.get("parttype") or "").lower(), uuid=str(fs_a.get("uuid") or "").lower(),
                wortel=plekken_[0] if plekken_ else "", gebruikt=gebruikt if plekken_ else None,
                vrij=vrij if plekken_ else None, versleuteld=(a.get("fstype") or "") in SLOT_FS,
                op_slot=(a.get("fstype") or "") in SLOT_FS and slot is None,
                fs_pad=fs_a.get("path") or f"/dev/{fs_a.get('name')}", fs_kname=fs_a.get("kname") or fs_a.get("name") or "",
                rol=_rol(a, st, inhoud, systeem), ruw=a))
        uit.append(station)
    # The system drive first, then the others inside the computer, then what you can unplug (like Windows).
    uit.sort(key=lambda s: (not s.systeem, s.los, s.soort == "cd"))
    rang = 0
    for s in uit:
        if not (s.systeem or s.los or s.soort == "cd"):
            s.volgnaam = rangnaam(rang)
            rang += 1
    return uit


def stukken(station: Station) -> list[tuple[str, int, int, Deel | None]]:
    """The bar of a drive from left to right: ("deel", begin, size, part) and ("vrij", begin, size, None) for free space
    of at least 16 MB. Without start positions (an old lsblk), the parts follow each other and the rest is free."""
    if station.tabel == "" and len(station.delen) == 1 and station.delen[0].pad == station.pad:
        d = station.delen[0]
        return [("deel", 0, station.grootte, d)]
    uit: list[tuple[str, int, int, Deel | None]] = []
    plek = 1024 * 1024   # a partition table uses the first MiB
    delen = sorted(station.delen, key=lambda d: d.begin if d.begin is not None else 1 << 62)
    for d in delen:
        begin = d.begin if d.begin is not None else plek
        if begin - plek >= MIN_VRIJ:
            uit.append(("vrij", plek, begin - plek, None))
        uit.append(("deel", begin, d.grootte, d))
        plek = max(plek, begin + d.grootte)
    eind = station.grootte - 1024 * 1024   # GPT keeps a copy of the table at the end
    if station.tabel and eind - plek >= MIN_VRIJ:
        uit.append(("vrij", plek, eind - plek, None))
    elif not station.tabel and not station.delen and station.grootte:
        uit.append(("vrij", 0, station.grootte, None))
    return uit


def vind(stations_: list[Station], pad: str) -> tuple[Station | None, Deel | None]:
    for s in stations_:
        if s.pad == pad:
            return s, None
        for d in s.delen:
            if pad in (d.pad, d.fs_pad):
                return s, d
    return None, None


# ===================================================================== safety ===
# Each function gives the reason (a few Dutch words, as in bugos_files_schijven) why something may not be done, or ''
# when it may. bezwaar_uitleg() turns a reason into a sentence for the person at the computer.

def station_bezwaar(st: dict) -> str:
    """Why nothing on this whole drive may be changed at all; '' if changes are possible."""
    if (st.get("kname") or st.get("name") or "") in stations_in_gebruik():
        return "in gebruik door het systeem"
    if any(systeem_plek(m) for a in _alle(st) for m in _plekken_van(a)):
        return "in gebruik door het systeem"
    if st.get("type") == "rom":
        return "een cd of dvd"
    return ""


def _los(st: dict) -> bool:
    return bool(st.get("rm") or st.get("hotplug") or st.get("tran") == "usb")


def logical_parts(st: dict) -> list[dict]:
    """The partitions inside the extended partition of a drive with the old table (MBR): number 5 and up."""
    return [k for k in st.get("children") or [] if k.get("type") == "part"
            and int((re.findall(r"\d+$", k.get("kname") or k.get("name") or "") or ["0"])[0]) >= 5]


def deel_bezwaar(st: dict, a: dict, na_dicht: bool = False) -> str:
    """Why this partition may not be formatted or deleted; '' if it may. na_dicht: the last check right before, after
    BugOS closed it (nothing may be open any more, and what was seen before still holds: same drive, see _identiteit)."""
    reden = station_bezwaar(st)
    if reden:
        return reden
    if str(a.get("parttype") or "").lower() in EXTENDED_TYPES and logical_parts(st):
        return "other partitions are inside it"
    sleutels = fstab_sleutels()
    los = _los(st)
    tabel = str(st.get("pttype") or "").lower()
    inhoud, _naam = station_inhoud(st)
    for x in _alle(a):
        soort, fs = str(x.get("parttype") or "").lower(), x.get("fstype") or ""
        if fstab_noemt(x, sleutels):
            return "staat in /etc/fstab of /etc/crypttab"
        if fs in ("LVM2_member", "linux_raid_member", "zfs_member"):
            return "een systeemdeel (swap, LVM, RAID, BitLocker of een opstartmedium)"
        if not los:
            if soort in OPSTART_TYPES or fs in VERBORGEN_FS or fs in OPSTART_FS or fs == "BitLocker":
                return "een opstart- of systeemdeel"
            if soort in LINUX_BOOT_TYPES or (inhoud == "oud_systeem" and _is_boot_deel(x)):
                # A /boot: if the computer started from this drive, its menu (GRUB) may live here. Only when it surely
                # did not (the same check as erasing an old system).
                reden = _start_bezwaar(st)
                if reden:
                    return reden
            if fs == "ntfs" and (inhoud == "windows" or tabel == "dos"):
                return "er staat Windows op"
        for m in _plekken_van(x):
            if systeem_plek(m) or not op_media_plek(m):
                return "in gebruik door het systeem"
            if na_dicht:
                return "staat nog open"
            if not los and (windows_teken(m) or linux_teken(m)):
                return "er staat een besturingssysteem op"
    if not los and not na_dicht and (a.get("fstype") or "") and not _te_bekijken(a):
        return "nog dicht: BugOS kan niet zien wat erop staat"
    return ""


def wis_station_bezwaar(st: dict, na_dicht: bool = False) -> tuple[str, bool]:
    """Why this whole drive may not be erased: (reason, old_system). A USB stick or external drive: only when the
    system does not use it and does not open it by itself. Inside the computer: the rules of Files (a data drive), or the old-system rules when the
    drive has an old Linux/BugOS on it (then old_system is True and the question says so)."""
    reden = station_bezwaar(st)
    if reden:
        return reden, False
    if _los(st):
        # A backup drive that BugOS opens when it starts: without it, the computer can stop starting up.
        named = any(fstab_noemt(a, fstab_sleutels()) for a in _alle(st))
        return "staat in /etc/fstab of /etc/crypttab" if named else "", False
    if not (st.get("children") or st.get("fstype")):
        return "", False   # an empty drive: nothing to lose (this is 'Set up')
    gewoon = _bezwaar(st, na_dicht=na_dicht)
    if not gewoon:
        return "", False
    if station_inhoud(st)[0] == "oud_systeem":
        return _bezwaar(st, na_dicht=na_dicht, oud_systeem=True), True
    return gewoon, False


def nieuw_deel_bezwaar(st: dict) -> str:
    """Why no new partition may be made in the free space of this drive; '' if it may."""
    reden = station_bezwaar(st)
    if reden:
        return reden
    if not str(st.get("pttype") or ""):
        return "geen indeling"
    return ""


def beheer_bezwaar(st: dict, a: dict) -> str:
    """Why this partition may not be renamed, checked or closed (things that change nothing on the files); '' if it
    may. Only what the running system uses (or fstab names) is off limits."""
    reden = station_bezwaar(st)
    if reden:
        return reden
    if any(fstab_noemt(x, fstab_sleutels()) for x in _alle(a)):
        return "staat in /etc/fstab of /etc/crypttab"
    if any(systeem_plek(m) or not op_media_plek(m) for x in _alle(a) for m in _plekken_van(x)):
        return "in gebruik door het systeem"
    return ""


def lsblk_station(pad: str) -> dict | None:
    """What lsblk says now about this whole drive (with the Disks columns)."""
    return next((st for st in lees_lsblk() if (st.get("path") or f"/dev/{st.get('name')}") == pad), None)


def lsblk_deel(st: dict, pad: str) -> dict | None:
    return next((a for a in _alle(st) if (a.get("path") or f"/dev/{a.get('name')}") == pad), None)


def identiteit(st: dict) -> tuple:
    """How to recognise this drive again, whatever is open: serial number, size, partition table and per part its path,
    type, filesystem, UUID and size (bugos_files_schijven._identiteit)."""
    return _identiteit(st)


def zelfde_station(s: Station) -> bool:
    """Is the drive that this card shows still the one at its path? A card can be old: pull a stick out, plug in another
    one, and that one gets the same name (/dev/sdb)."""
    nu = lsblk_station(s.pad)
    return nu is not None and identiteit(nu) == identiteit(s.ruw)


# ===================================================================== formats ===

FORMATEN = [
    # (fs, programs that make it (one is enough), the label length)
    ("exfat", ("mkfs.exfat", "mkexfatfs"), t("exFAT: werkt ook op Windows, Mac en tv's", "exFAT: also works on Windows, Mac and TVs")),
    ("ntfs", ("mkntfs", "mkfs.ntfs"), t("NTFS: voor Windows", "NTFS: for Windows")),
    ("ext4", ("mkfs.ext4",), t("ext4: voor BugOS en Linux", "ext4: for BugOS and Linux")),
    ("btrfs", ("mkfs.btrfs",), t("btrfs: voor BugOS, met momentopnamen", "btrfs: for BugOS, with snapshots")),
]


def formaten() -> list[tuple[str, str]]:
    """The formats this computer can make: [(fs, explanation)]."""
    return [(fs, uitleg) for fs, programmas, uitleg in FORMATEN if any(shutil.which(p) for p in programmas)]


def label_goed(fs: str, naam: str) -> bool:
    return bool(naam) and len(naam) <= MAX_NAAM.get(fs, 11) and "/" not in naam


def _fs_opties(fs: str, naam: str, eigen: bool = True) -> str:
    """The udisks format options: the name, and for a Linux filesystem: yours (take-ownership)."""
    opties = "{'label': <" + gvariant_tekst(naam) + ">"
    if fs in LINUX_FS and eigen:
        opties += ", 'take-ownership': <true>"
    return opties + "}"


def _deeltype(tabel: str, fs: str) -> str:
    """The partition type for a new partition: Windows 'basic data' for exFAT/NTFS (so Windows and Macs see it), Linux
    data for ext4/btrfs."""
    if tabel == "dos":
        return "0x07" if fs in ("exfat", "ntfs", "vfat") else "0x83"
    return GPT_DATA_WINDOWS if fs in ("exfat", "ntfs", "vfat") else GPT_DATA_LINUX


def dicht_stappen(d: Deel) -> list[list[str]]:
    """Close a partition (and lock it again when it is an open lock)."""
    stappen = []
    for x in _alle(d.ruw):
        for _m in _plekken_van(x)[:1]:
            stappen.append(["udisksctl", "unmount", "-b", x.get("path") or f"/dev/{x.get('name')}"])
    if d.versleuteld and not d.op_slot:
        stappen.append(["udisksctl", "lock", "-b", d.pad])
    return stappen


def open_stap(d: Deel) -> list[str]:
    if d.op_slot:
        return ["solid-hardware6", "mount", udisks_pad(d.kname)]
    return ["udisksctl", "mount", "-b", d.fs_pad or d.pad]


def formatteer_stappen(d: Deel, fs: str, naam: str) -> list[list[str]]:
    """Format one partition (everything on it is gone): the partition object gets a new filesystem."""
    opties = _fs_opties(fs, naam)[:-1] + ", 'update-partition-type': <true>}"
    return [udisks_opdracht(udisks_pad(d.kname), "Block.Format", gvariant_tekst(fs), opties)]


def verwijder_stappen(d: Deel) -> list[list[str]]:
    return [udisks_opdracht(udisks_pad(d.kname), "Partition.Delete", "{}")]


def nieuw_deel_stappen(s: Station, begin: int, grootte: int, fs: str, naam: str) -> list[list[str]]:
    """A new partition in free space, formatted at once."""
    return [udisks_opdracht(udisks_pad(s.kname), "PartitionTable.CreatePartitionAndFormat", str(begin), str(grootte),
                            gvariant_tekst(_deeltype(s.tabel, fs)), gvariant_tekst(""), "{}", gvariant_tekst(fs),
                            _fs_opties(fs, naam))]


def wis_station_stappen(s: Station, fs: str, naam: str) -> list[list[str]]:
    """Erase the whole drive: a new partition table (GPT; MBR on a stick so old TVs see it, see losse_tabel) and one
    partition over all of it with the chosen filesystem."""
    tabel = losse_tabel(s.grootte) if s.los and fs in ("exfat", "vfat", "ntfs") else "gpt"
    station = udisks_pad(s.kname)
    return [udisks_opdracht(station, "Block.Format", gvariant_tekst(tabel), "{}"),
            udisks_opdracht(station, "PartitionTable.CreatePartitionAndFormat", "1048576", "0",
                            gvariant_tekst(_deeltype(tabel, fs)), gvariant_tekst(""), "{}", gvariant_tekst(fs),
                            _fs_opties(fs, naam))]


def hernoem_stap(d: Deel, naam: str) -> list[str]:
    return udisks_opdracht(udisks_pad(d.fs_kname or d.kname), "Filesystem.SetLabel", gvariant_tekst(naam), "{}")


def repareer_stap(d: Deel) -> list[str]:
    return udisks_opdracht(udisks_pad(d.fs_kname or d.kname), "Filesystem.Repair", "{}")


def uitwerp_stappen(s: Station) -> list[list[str]]:
    stappen = [stap for d in s.delen for stap in dicht_stappen(d)]
    stappen.append(["eject", s.pad] if s.soort == "cd" else ["udisksctl", "power-off", "-b", s.pad])
    return stappen


# ===================================================================== health ===

@dataclass
class Gezondheid:
    staat: str = "onbekend"           # goed, let_op, slecht, onbekend
    temperatuur: float | None = None  # degrees Celsius
    uren: int | None = None           # power-on hours
    versleten: int | None = None      # NVMe: percentage of its life used
    uitleg: str = ""

    @property
    def woord(self) -> str:
        return {"goed": t("Gezond", "Healthy"), "let_op": t("Let op", "Warning"), "slecht": t("Slecht", "Failing"),
                }.get(self.staat, t("Onbekend", "Unknown"))

    @property
    def regel(self) -> str:
        delen = [self.woord]
        if self.temperatuur is not None:
            delen.append(f"{self.temperatuur:.0f} °C")
        if self.uren is not None:
            delen.append(t("1 uur aan geweest", "powered on for 1 hour") if self.uren == 1 else
                         t("{n} uur aan geweest", "powered on for {n} hours").format(n=self.uren))
        if self.versleten is not None:
            delen.append(t(f"{self.versleten}% versleten", f"{self.versleten}% worn"))
        return " · ".join(delen)


def gdbus_waarden(tekst: str) -> dict:
    """The properties from 'gdbus call ... GetAll' output: "({'SmartTemperature': <312.5>, 'SmartFailing': <false>,
    'SmartPowerOnSeconds': <uint64 3600>, 'SmartCriticalWarning': <@as []>},)" -> {name: value}. A byte is <byte 0x61>."""
    uit: dict = {}
    for naam, waarde in re.findall(r"'(\w+)': <(?:@\w+ )?(?:u?int\d+ |double |byte )?([^<>]*?)>", tekst):
        w = waarde.strip()
        if w in ("true", "false"):
            uit[naam] = w == "true"
        elif re.fullmatch(r"-?\d+", w):
            uit[naam] = int(w)
        elif re.fullmatch(r"0x[0-9a-fA-F]+", w):
            uit[naam] = int(w, 16)
        elif re.fullmatch(r"-?\d+\.\d*(e[-+]?\d+)?", w):
            uit[naam] = float(w)
        elif w.startswith("["):
            uit[naam] = re.findall(r"'([^']*)'", w)
        else:
            uit[naam] = w.strip("'")
    return uit


def gezondheid_udisks(ata: dict, nvme: dict) -> Gezondheid:
    """The health from udisks: Drive.Ata (SATA) or NVMe.Controller (NVMe) properties, for NVMe with the answer of
    SmartGetAttributes: how much of its life is used is only in there (percent_used; it can go over 100)."""
    g = Gezondheid()
    if nvme.get("SmartUpdated") or "SmartCriticalWarning" in nvme:
        waarschuwing = nvme.get("SmartCriticalWarning") or []
        kelvin = nvme.get("SmartTemperature")
        g.temperatuur = kelvin - 273.15 if isinstance(kelvin, (int, float)) and kelvin > 0 else None
        g.uren = nvme.get("SmartPowerOnHours") if isinstance(nvme.get("SmartPowerOnHours"), int) else None
        versleten = nvme.get("percent_used")
        g.versleten = versleten if isinstance(versleten, int) else None
        if waarschuwing:
            g.staat = "slecht"
            g.uitleg = t("De schijf meldt een probleem. Zet je bestanden veilig.",
                         "The drive reports a problem. Save your files elsewhere.")
        elif g.versleten is not None and g.versleten >= 90:
            g.staat = "let_op"
            g.uitleg = t("De schijf is bijna versleten. Denk aan een nieuwe.", "The drive is nearly worn out. "
                         "Think about a new one.")
        else:
            g.staat = "goed"
        return g
    if ata.get("SmartSupported") and ata.get("SmartEnabled", True):
        kelvin = ata.get("SmartTemperature")
        g.temperatuur = kelvin - 273.15 if isinstance(kelvin, (int, float)) and kelvin > 0 else None
        seconden = ata.get("SmartPowerOnSeconds")
        g.uren = seconden // 3600 if isinstance(seconden, int) and seconden > 0 else None
        if ata.get("SmartFailing"):
            g.staat = "slecht"
            g.uitleg = t("De schijf zegt zelf dat hij het gaat begeven. Zet je bestanden nu veilig.",
                         "The drive itself says it is going to fail. Save your files elsewhere now.")
        elif (ata.get("SmartNumAttributesFailing") or 0) > 0 or (ata.get("SmartNumBadSectors") or 0) > 0:
            g.staat = "let_op"
            g.uitleg = t("De schijf heeft slechte plekken. Zet belangrijke bestanden ook ergens anders.",
                         "The drive has bad spots. Keep important files somewhere else too.")
        else:
            g.staat = "goed"
    return g


def gezondheid_smartctl(data: dict) -> Gezondheid:
    """The health from 'smartctl -j -a' (the full report)."""
    g = Gezondheid()
    passed = (data.get("smart_status") or {}).get("passed")
    temp = (data.get("temperature") or {}).get("current")
    g.temperatuur = float(temp) if isinstance(temp, (int, float)) else None
    uren = (data.get("power_on_time") or {}).get("hours")
    g.uren = uren if isinstance(uren, int) else None
    nvme = data.get("nvme_smart_health_information_log") or {}
    if isinstance(nvme.get("percentage_used"), int):
        g.versleten = nvme["percentage_used"]
    slecht_ata = [a for a in (data.get("ata_smart_attributes") or {}).get("table", [])
                  if (a.get("when_failed") or "") not in ("", "-")]
    if passed is False or nvme.get("critical_warning"):
        g.staat, g.uitleg = "slecht", t("De schijf meldt een probleem. Zet je bestanden veilig.",
                                        "The drive reports a problem. Save your files elsewhere.")
    elif slecht_ata or (g.versleten or 0) >= 90:
        g.staat, g.uitleg = "let_op", t("De schijf slijt. Zet belangrijke bestanden ook ergens anders.",
                                        "The drive is wearing out. Keep important files somewhere else too.")
    elif passed is True:
        g.staat = "goed"
    return g


def _gdbus(*args: str) -> str:
    try:
        return subprocess.run(["gdbus", "call", "--system", "--dest", "org.freedesktop.UDisks2", *args],
                              capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def lees_gezondheid(s: Station) -> Gezondheid:
    """Ask udisks (no password needed). Blocking: run it in a thread. CDs, sticks and SD cards have no health data."""
    if s.soort in ("cd", "usb", "kaart") or not shutil.which("gdbus"):
        return Gezondheid()
    antwoord = _gdbus("--object-path", udisks_pad(s.kname), "--method", "org.freedesktop.DBus.Properties.Get",
                      "org.freedesktop.UDisks2.Block", "Drive")
    m = re.search(r"objectpath '([^']+)'", antwoord)
    if not m or m.group(1) == "/":
        return Gezondheid()
    ata = gdbus_waarden(_gdbus("--object-path", m.group(1), "--method", "org.freedesktop.DBus.Properties.GetAll",
                               "org.freedesktop.UDisks2.Drive.Ata"))
    nvme: dict = {}
    if s.soort == "nvme":
        controller = "org.freedesktop.UDisks2.NVMe.Controller"
        nvme = {**gdbus_waarden(_gdbus("--object-path", m.group(1), "--method", f"{controller}.SmartGetAttributes", "{}")),
                **gdbus_waarden(_gdbus("--object-path", m.group(1), "--method", "org.freedesktop.DBus.Properties.GetAll",
                                       controller))}
    return gezondheid_udisks(ata, nvme)


GEZONDHEID_HULP = "/usr/libexec/bugos-disk-health"


def rapport_opdracht(s: Station) -> list[str]:
    """The full report through pkexec (polkit org.bugos.disk-health)."""
    return ["pkexec", GEZONDHEID_HULP, s.pad]


__all__ = [
    "Deel", "Station", "Gezondheid", "stations", "stukken", "vind", "station_bezwaar", "deel_bezwaar",
    "wis_station_bezwaar", "nieuw_deel_bezwaar", "beheer_bezwaar", "bezwaar_uitleg", "formaten", "label_goed",
    "formatteer_stappen", "verwijder_stappen", "nieuw_deel_stappen", "wis_station_stappen", "hernoem_stap",
    "repareer_stap", "uitwerp_stappen", "dicht_stappen", "open_stap", "gezondheid_udisks", "gezondheid_smartctl",
    "gdbus_waarden", "lees_gezondheid", "rapport_opdracht", "mooie_maat", "identiteit", "lsblk_station", "lsblk_deel",
    "zelfde_station",
]
