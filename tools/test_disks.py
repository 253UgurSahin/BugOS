"""Test drives: clear names, the old system on a second drive, the Disks app, and that nothing ever touches the drive
BugOS runs from.

Modelled on the owner's computer (2026-12-13): a 1 TB NVMe with BugOS (EFI, /boot, btrfs 'bugos') and a 2 TB hard disk
with an older BugOS on it (EFI, a 2.1 GB /boot, btrfs 'bugos'). Files must show that disk as one entry,
'Second drive (old system)', with 'Open your old files' and 'Erase and use as extra storage…'; Disks shows both drives,
lets you look at the system drive only, and erases the second drive only when the computer surely did not start from it.

Everything runs against a fake lsblk, a fake /proc/self/mountinfo, a fake /sys (with UEFI variables) and a fake /etc,
with fake udisksctl and gdbus that only write down what they were asked: nothing is mounted, formatted or erased.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_disks.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid as uuidlib
import xml.dom.minidom
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(LIB))

TMP = Path(tempfile.mkdtemp(prefix="bugos-disks-test-"))
HOME, BIN, PROC, SYS, ETC = TMP / "home", TMP / "bin", TMP / "proc", TMP / "sys", TMP / "etc"
MEDIA = TMP / "media"      # plays /run/media/<name> (where udisks opens a drive for you)
for _d in (HOME, BIN, PROC / "self", SYS, ETC, MEDIA, TMP / "run", TMP / "share" / "applications"):
    _d.mkdir(parents=True, exist_ok=True)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_DATA_HOME=str(HOME / ".local" / "share"),
                  XDG_CONFIG_DIRS=str(TMP / "xdg"), XDG_DATA_DIRS=str(TMP / "share"), XDG_RUNTIME_DIR=str(TMP / "run"),
                  BUGOS_PROC=str(PROC), BUGOS_SYS=str(SYS), BUGOS_ETC=str(ETC), BUGOS_LSBLK=str(TMP / "lsblk.json"),
                  LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", LANGUAGE="", BUGOS_MEERDERE="1",
                  PATH=str(BIN) + os.pathsep + os.environ.get("PATH", ""))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
(TMP / "run").chmod(0o700)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat)
    if not voorwaarde:
        fouten += 1


def schrijf(pad: Path, tekst: str | bytes) -> None:
    pad.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(tekst, bytes):
        pad.write_bytes(tekst)
    else:
        pad.write_text(tekst, encoding="utf-8")


# ======================================================================== the owner's computer ===
EFI = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
LINUX = "0fc63daf-8483-4772-8e79-3d69d8477de4"
XBOOTLDR = "bc13c2ff-59e6-4262-a352-b275fd6f7172"
BASIC = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
PU = {n: f"0000000{i}-1111-2222-3333-44445555666{i}" for i, n in enumerate(
    ("nvme0n1p1", "nvme0n1p2", "nvme0n1p3", "sda1", "sda2", "sda3", "sdb1"), start=1)}
OUD = MEDIA / "bugos"      # where the old system is open (udisks names the folder after the label)
LEEG_OUD = MEDIA / "leeg"  # an open btrfs without any sign of a system
WIN_OUD = MEDIA / "win"    # an open btrfs with Windows files on it (should never be called 'an old system')
STICK = MEDIA / "STICK"
for _m in (OUD, LEEG_OUD, WIN_OUD, STICK):
    _m.mkdir(parents=True, exist_ok=True)
# The old BugOS: btrfs with the subvolumes 'root' (with the ostree deployment) and 'home'; the old home folder of
# Fedora Atomic lives in the deployment's var/home.
for _p in ("root/ostree/repo", "root/ostree/deploy/bugos/var/home/bugie/Documents", "root/boot"):
    (OUD / _p).mkdir(parents=True, exist_ok=True)
schrijf(OUD / "root" / "ostree" / "deploy" / "bugos" / "var" / "home" / "bugie" / "Documents" / "thesis.odt", "old")
(OUD / "root" / "ostree" / "deploy" / "bugos" / "var" / "home" / "lost+found").mkdir()
(WIN_OUD / "Windows" / "System32").mkdir(parents=True)
(WIN_OUD / "ostree").mkdir()


def deel(naam: str, fs: str | None, plek=None, grootte: int = 10**9, soort: str = LINUX, label: str | None = None,
         start: int = 2048, uuid: str = "") -> dict:
    return {"name": naam, "kname": naam, "path": f"/dev/{naam}", "type": "part", "size": grootte, "start": start,
            "fstype": fs, "label": label, "parttype": soort, "uuid": uuid or f"uuid-{naam}",
            "partuuid": PU.get(naam, f"pu-{naam}"), "fsavail": 10**11 if plek else None,
            "fssize": grootte if plek else None, "fsused": 4 * 10**11 if plek else None,
            "mountpoints": plek if isinstance(plek, list) else [str(plek) if plek else None]}


def schijf(naam: str, kinderen: list, grootte: int, tran: str = "sata", los: bool = False, rota=False,
           model: str = "", tabel: str = "gpt", rm: bool | None = None) -> dict:
    """A whole drive. los: plugged in (hotplug); rm: removable media (a stick says so, an external drive does not)."""
    return {"name": naam, "kname": naam, "path": f"/dev/{naam}", "type": "disk", "size": grootte,
            "rm": los if rm is None else rm,
            "hotplug": los, "tran": tran, "rota": rota, "model": model, "serial": f"SN-{naam}", "pttype": tabel,
            "ptuuid": f"pt-{naam}", "fstype": None, "children": kinderen}


MiB = 1024 * 1024
S = 512


def eigenaar(oud_open=OUD, sda2_plek=None, sda3_uuid: str = "uuid-old", nvme_esp: bool = True, stick: bool = True,
             extra: list | None = None) -> list:
    """The owner's drives as lsblk -J sees them (with START in sectors, like lsblk -b gives it)."""
    nvme_delen = [deel("nvme0n1p2", "ext4", "/boot", 2 * 1024**3, start=(MiB + 600 * MiB) // S),
                  deel("nvme0n1p3", "btrfs", ["/sysroot", "/var", "/var/home"], 997 * 10**9, label="bugos",
                       start=(MiB + 600 * MiB + 2 * 1024**3) // S, uuid="uuid-system")]
    if nvme_esp:
        nvme_delen.insert(0, deel("nvme0n1p1", "vfat", "/boot/efi", 600 * MiB, EFI, start=MiB // S))
    lijst = [
        schijf("nvme0n1", nvme_delen, 1_000_204_886_016, tran="nvme", model="Samsung SSD 980 1TB"),
        schijf("sda", [deel("sda1", "vfat", None, 600 * MiB, EFI, start=MiB // S),
                       deel("sda2", "ext4", sda2_plek, 2_147_483_648, start=(MiB + 600 * MiB) // S),
                       deel("sda3", "btrfs", oud_open, 1_997_000_000_000, label="bugos",
                            start=(MiB + 600 * MiB + 2_147_483_648) // S, uuid=sda3_uuid)],
               2_000_398_934_016, rota=True, model="ST2000DM008-2FR102"),
    ]
    if stick:
        lijst.append(schijf("sdb", [deel("sdb1", "exfat", STICK, 31 * 10**9, "0x7", label="STICK", start=MiB // S)],
                            32 * 10**9, tran="usb", los=True, tabel="dos", model="SanDisk Ultra"))
    return lijst + (extra or [])


LSBLK = TMP / "lsblk.json"


def zet_lsblk(lijst: list) -> None:
    LSBLK.write_text(json.dumps({"blockdevices": lijst}))


zet_lsblk(eigenaar())
# What the running system uses: /, /sysroot, /boot and /boot/efi from the NVMe; the old system is open for you.
schrijf(PROC / "self" / "mountinfo", "\n".join([
    "30 1 0:31 / / ro,relatime shared:1 - overlay composefs ro",
    "31 30 259:3 / /sysroot rw,relatime shared:2 - btrfs /dev/nvme0n1p3 rw",
    "32 30 259:2 / /boot rw,relatime shared:3 - ext4 /dev/nvme0n1p2 rw",
    "33 32 259:1 / /boot/efi rw,relatime shared:4 - vfat /dev/nvme0n1p1 rw",
    f"34 30 8:3 / {OUD} rw,nosuid,nodev shared:5 - btrfs /dev/sda3 rw",
    f"35 30 8:17 / {STICK} rw,nosuid,nodev shared:6 - exfat /dev/sdb1 rw",
    f"36 30 0:50 / {HOME}/OneDrive rw,nosuid,nodev shared:7 - fuse.rclone bugos-onedrive: rw",
    "37 30 0:51 / /mnt/photos rw shared:8 - cifs //nas.local/photos rw",
    "38 30 0:52 / /srv/elsewhere rw shared:9 - cifs //nas.local/hidden rw",
]) + "\n")
schrijf(PROC / "swaps", "Filename\tType\tSize\tUsed\tPriority\n")


def sys_deel(station: str, naam: str, nummer: str) -> None:
    m = SYS / "devices" / "pci0" / "block" / station / naam
    m.mkdir(parents=True, exist_ok=True)
    (m / "partition").write_text("1\n")
    (SYS / "class" / "block").mkdir(parents=True, exist_ok=True)
    for n, doel in ((naam, m), (station, m.parent)):
        if not (SYS / "class" / "block" / n).exists():
            (SYS / "class" / "block" / n).symlink_to(doel)
    (SYS / "dev" / "block").mkdir(parents=True, exist_ok=True)
    if not (SYS / "dev" / "block" / nummer).exists():
        (SYS / "dev" / "block" / nummer).symlink_to(m)


for _st, _p, _n in (("nvme0n1", "nvme0n1p1", "259:1"), ("nvme0n1", "nvme0n1p2", "259:2"),
                    ("nvme0n1", "nvme0n1p3", "259:3"), ("sda", "sda1", "8:1"), ("sda", "sda2", "8:2"),
                    ("sda", "sda3", "8:3"), ("sdb", "sdb1", "8:17"), ("sdc", "sdc1", "8:33")):
    sys_deel(_st, _p, _n)
schrijf(ETC / "fstab", "UUID=uuid-system / btrfs subvol=root,ro 0 0\nUUID=uuid-nvme0n1p2 /boot ext4 defaults 1 2\n"
                       "UUID=uuid-nvme0n1p1 /boot/efi vfat umask=0077 0 2\n")

# UEFI: BootCurrent = 0001, and Boot0001 starts from the EFI part of the NVMe (a 'hard drive' device path node).
EFIVARS = SYS / "firmware" / "efi" / "efivars"
GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"


def hd_node(partuuid: str, nummer: int = 1) -> bytes:
    return (b"\x04\x01\x2a\x00" + nummer.to_bytes(4, "little") + (2048).to_bytes(8, "little")
            + (1228800).to_bytes(8, "little") + uuidlib.UUID(partuuid).bytes_le + b"\x02\x02")


def zet_opstart(partuuid: str | None) -> None:
    """Which EFI part the computer started from this time (None: the firmware does not say)."""
    shutil.rmtree(EFIVARS, ignore_errors=True)
    EFIVARS.mkdir(parents=True)
    if partuuid is None:
        return
    pad = (b"\x02\x01\x0c\x00" + b"\xd0\x41\x03\x0a" + b"\x00" * 4 + hd_node(partuuid)
           + b"\x04\x04\x34\x00" + "\\EFI\\bugos\\shimx64.efi\0".encode("utf-16-le") + b"\x7f\xff\x04\x00")
    laadoptie = (1).to_bytes(4, "little") + len(pad).to_bytes(2, "little") + "BugOS\0".encode("utf-16-le") + pad
    schrijf(EFIVARS / f"BootCurrent-{GLOBAL}", b"\x06\x00\x00\x00" + (1).to_bytes(2, "little"))
    schrijf(EFIVARS / f"Boot0001-{GLOBAL}", b"\x07\x00\x00\x00" + laadoptie)


zet_opstart(PU["nvme0n1p1"])

import bugos_drives as bd  # noqa: E402

bd.MEDIA_WORTELS = ("/run/media/", str(MEDIA) + "/")
import bugos_files_schijven as bfs  # noqa: E402
import bugos_disks as dk  # noqa: E402

# ================================================================= 1. names, icons, what you see ===
print("== Names and icons (bugos_drives)")
klopt(bd.stations_in_gebruik() == {"nvme0n1"},
      f"the running system uses the NVMe only; the old system is open for you, not for the system "
      f"({sorted(bd.stations_in_gebruik())})")
lijst = bd.schijven(bd.lees_lsblk())
per = {x.apparaat: x for x in lijst}
oud = per.get("/dev/sda3")
klopt(sorted(per) == ["/dev/sda3", "/dev/sdb1"],
      f"Files shows the old drive as ONE entry: its EFI part and its /boot are hidden, the system drive is not listed "
      f"({sorted(per)})")
klopt(oud is not None and oud.naam == "Second drive (old system)" and oud.oud_systeem and oud.systeem_naam == "BugOS",
      f"the old drive is called 'Second drive (old system)', not 'bugos' or '2.0 TB' ({oud and oud.naam!r}, "
      f"{oud and oud.systeem_naam!r})")
klopt(oud is not None and oud.icoon == "hdd" and per["/dev/sdb1"].icoon == "usb" and per["/dev/sdb1"].naam == "STICK",
      "icons: a spinning disk gets the hard disk icon, a stick the USB icon; a name you gave yourself stays")
_nl = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import bugos_drives as b; "
                      "print([x.naam for x in b.schijven(b.lees_lsblk())])", str(LIB)],
                     capture_output=True, text=True, env={**os.environ, "LC_ALL": "nl_NL.UTF-8"}, timeout=30)
klopt("Tweede schijf (oud systeem)" in _nl.stdout, f"in Dutch: 'Tweede schijf (oud systeem)' ({_nl.stdout.strip()})")

_naamlijst = [
    schijf("nvme0n1", [deel("nvme0n1p3", "btrfs", "/sysroot", 500 * 10**9)], 500 * 10**9, tran="nvme"),
    # A data drive whose only part is called 'fedora' by an installer: that label means nothing to you.
    schijf("sdc", [deel("sdc1", "ext4", None, 500 * 10**9, label="NO NAME")], 500 * 10**9, rota=False),
    schijf("sdd", [deel("sdd1", "ntfs", None, 1000 * 10**9, BASIC, label="Photos")], 10**12, rota=True),
    schijf("sde", [deel("sde1", "exfat", None, 500 * 10**9, "0x7")], 500 * 10**9, tran="usb", los=True,
           tabel="dos", rm=False),
    schijf("sdf", [deel("sdf1", "exfat", None, 64 * 10**9, "0x7")], 64 * 10**9, tran="usb", los=True, tabel="dos"),
    schijf("sdg", [], 256 * 10**9, rota=False),
    {"name": "sr0", "path": "/dev/sr0", "type": "rom", "size": 700 * 10**6, "rm": True, "fstype": "iso9660",
     "mountpoints": [None]},
]
_namen = {x.apparaat: (x.naam, x.icoon) for x in bd.schijven(_naamlijst)}
klopt(_namen.get("/dev/sdc1") == ("Second drive", "ssd") and _namen.get("/dev/sdd1") == ("Photos", "hdd")
      and _namen.get("/dev/sdg") == ("New drive", "ssd"),
      f"inside the computer: 'Second drive' (an installer label like 'NO NAME' is dropped), your own label stays, "
      f"SSD and hard disk icons ({_namen})")
klopt(_namen.get("/dev/sde1", ("",))[0] == "External drive" and _namen.get("/dev/sdf1", ("",))[0] == "USB stick"
      and _namen.get("/dev/sr0", ("",))[0] == "CD/DVD" and _namen["/dev/sde1"][1] == "schijf_extern"
      and _namen["/dev/sdf1"][1] == "usb" and _namen["/dev/sr0"][1] == "cd",
      f"plugged in: 'External drive', 'USB stick', 'CD/DVD', each with its own icon, no size in the name ({_namen})")
klopt(all(not any(c.isdigit() for c in naam) for naam, _ in _namen.values()),
      "no sizes in any name (Files shows the size next to it)")
klopt(bd.rangnaam(0) == "Second drive" and bd.rangnaam(1) == "Third drive" and bd.rangnaam(9) == "Drive 11",
      "drive order names: Second drive, Third drive, ... then 'Drive 11'")
klopt(all(bd.NIETSZEGGEND.match(x) for x in ("bugos", "Fedora", "fedora_fedora", "BOOT", "EFI", "NO NAME", "root"))
      and not any(bd.NIETSZEGGEND.match(x) for x in ("Photos", "Data", "Backup", "bugie")),
      "installer labels (bugos, fedora, boot, EFI, NO NAME, root) mean nothing; Photos, Data, Backup do")

# Cloud and network drives.
_andere = {x.naam: x for x in bd.andere_plekken()}
klopt("Cloud: OneDrive" in _andere and _andere["Cloud: OneDrive"].soort == "wolk"
      and _andere["Cloud: OneDrive"].icoon == "wolk" and _andere["Cloud: OneDrive"].wortel == str(HOME / "OneDrive"),
      f"an rclone drive in your home folder is 'Cloud: OneDrive' with the cloud icon ({sorted(_andere)})")
klopt("Network: photos" in _andere and _andere["Network: photos"].icoon == "netwerkschijf"
      and not any("hidden" in n for n in _andere),
      f"a network share under /mnt is 'Network: photos'; one mounted elsewhere (/srv) is not shown ({sorted(_andere)})")

# The old home folder.
_thuis = bd.oude_thuismappen(str(OUD))
klopt([p.name for p in _thuis] == ["bugie"], f"the old home folder is found inside the ostree deployment, without "
                                             f"lost+found ({_thuis})")
klopt(bd.systeem_naam_van(str(OUD)) == "BugOS" and bd.linux_teken(str(OUD)) and not bd.linux_teken(str(LEEG_OUD))
      and bd.windows_teken(str(WIN_OUD)), "signs: the old BugOS is recognised; an empty drive is not a system; "
                                          "Windows is recognised")

# Open at sign-in: per drive, kept by UUID.
_proef = [bd.Schijf("/dev/sdx1", "Data", "intern", "/dev/sdx", "/dev/sdx1", fs="ext4", uuid="aaaa"),
          bd.Schijf("/dev/sdy1", "Other", "intern", "/dev/sdy", "/dev/sdy1", fs="ext4", uuid="bbbb")]
_voor = bd.auto_open_stappen(_proef)
bd.zet_automatisch("AAAA", False)
_na = bd.auto_open_stappen(_proef)
bd.zet_automatisch("aaaa", True)
klopt(len(_voor) == 2 and _na == [["udisksctl", "mount", "-b", "/dev/sdy1", "--no-user-interaction"]]
      and bd.auto_open_stappen(_proef) == _voor and not bd.niet_automatisch(),
      f"'Open at sign-in' can be switched off per drive and back on ({_na})")

# ============================================================= 2. where did the computer start from ===
print("== Where the computer started from (UEFI)")
klopt(bd.efi_computer() and bd.opstart_partuuids() == {PU["nvme0n1p1"]},
      f"BootCurrent -> Boot0001 -> the EFI part of the NVMe ({bd.opstart_partuuids()})")
klopt(bd._hd_partuuids(b"junk" + hd_node(PU["sda1"]) + hd_node(PU["sda3"], 3)[:30]) == {PU["sda1"]},
      "a device path: every complete 'hard drive' node, a cut-off one is ignored")

# ============================================================== 3. the safety rules for the old system ===
print("== Safety: erasing the old system")
sda = lambda: bd.lees_lsblk()[1]  # noqa: E731
nvme = lambda: bd.lees_lsblk()[0]  # noqa: E731
klopt(bfs._bezwaar(sda(), oud_systeem=True) == "" and bfs.oud_systeem_bezwaar(oud) == "",
      "the old drive may be erased for extra storage: UEFI says the computer started from the NVMe")
klopt(bfs._bezwaar(sda()) != "" and not bfs.wisbare_interne_schijf(oud),
      f"the ordinary 'Erase' (for data drives) still says no: start-up parts and a system are on it "
      f"({bfs._bezwaar(sda())!r})")
_redenen = {}
zet_opstart(PU["sda1"])
_redenen["started from it"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_opstart(None)
_redenen["firmware silent, system has its own EFI"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_lsblk(eigenaar(nvme_esp=False))
_redenen["firmware silent, system without EFI part"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_lsblk(eigenaar())
shutil.rmtree(SYS / "firmware")
_redenen["BIOS"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_opstart(PU["nvme0n1p1"])
klopt("start van deze schijf" in _redenen["started from it"] and _redenen["firmware silent, system has its own EFI"] == ""
      and "niet te zien" in _redenen["firmware silent, system without EFI part"] and "BIOS" in _redenen["BIOS"],
      f"never when the computer started from this drive, or when BugOS cannot tell ({_redenen})")
_r = {}
zet_lsblk(eigenaar(oud_open=None))
_r["closed"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_lsblk(eigenaar(oud_open=LEEG_OUD))
_r["no system seen"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_lsblk(eigenaar(oud_open=WIN_OUD))
_r["Windows"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_lsblk(eigenaar(sda3_uuid="uuid-system"))
_r["copy of the system"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_lsblk(eigenaar(sda2_plek="/mnt/oldboot"))
_r["part open for the system"] = bfs._bezwaar(sda(), oud_systeem=True)
zet_lsblk(eigenaar())
schrijf(ETC / "fstab", (ETC / "fstab").read_text() + "UUID=uuid-old /data btrfs nofail 0 0\n")
_r["fstab"] = bfs._bezwaar(sda(), oud_systeem=True)
schrijf(ETC / "fstab", (ETC / "fstab").read_text().replace("UUID=uuid-old /data btrfs nofail 0 0\n", ""))
_r["system drive"] = bfs._bezwaar(nvme(), oud_systeem=True)
_r["system drive (by name)"] = bfs.oud_systeem_bezwaar(bd.Schijf("/dev/nvme0n1p3", "x", "intern", "/dev/nvme0n1",
                                                                 "/dev/nvme0n1p3"))
klopt("nog dicht" in _r["closed"] and "geen oud systeem" in _r["no system seen"] and "Windows" in _r["Windows"]
      and "kopie" in _r["copy of the system"] and "gebruik door het systeem" in _r["part open for the system"]
      and "fstab" in _r["fstab"] and "gebruik door het systeem" in _r["system drive"]
      and "gebruik door het systeem" in _r["system drive (by name)"],
      f"each 'no' for the right reason: closed, no system seen, Windows, a copy of the system, a part the system has "
      f"open, fstab, the system drive itself ({_r})")
klopt(all(bfs.bezwaar_uitleg(x) for x in list(_r.values()) + list(_redenen.values()) if x),
      "every reason has a sentence in plain words")
_voor_id = bfs._identiteit(sda())
klopt(not bfs.wis_controle("/dev/sda", _voor_id, oud_systeem=True),
      "the last check right before erasing: no while the old system is still open")
zet_lsblk(eigenaar(oud_open=None))
_dicht_ok = bfs.wis_controle("/dev/sda", _voor_id, oud_systeem=True)
zet_opstart(PU["sda1"])
_dicht_maar_gestart = bfs.wis_controle("/dev/sda", _voor_id, oud_systeem=True)
zet_opstart(PU["nvme0n1p1"])
zet_lsblk(eigenaar())
klopt(_dicht_ok and not _dicht_maar_gestart,
      "the last check: yes once everything is closed and it is the same drive; still no if the computer started from it")

# ===================================================================== 4. Disks: the model ===
print("== Disks: the model")
stations = dk.stations()
klopt([s.naam for s in stations] == ["System drive", "Second drive", "USB stick"]
      and stations[0].systeem and stations[0].icoon == "systeemschijf" and stations[1].icoon == "hdd"
      and stations[2].icoon == "usb",
      f"Disks lists the system drive first, then 'Second drive', then the stick ({[s.naam for s in stations]})")
_sys_st, _oud_st, _stick_st = stations
klopt(_oud_st.inhoud == "oud_systeem" and "old system (BugOS)" in _oud_st.wat_erop
      and [d.rol for d in _oud_st.delen] == ["efi", "boot", "oud"] and _oud_st.delen[2].naam == "Old system",
      f"the old drive: what is on it, and its parts by what they are for, not 'bugos' "
      f"({_oud_st.wat_erop!r}, {[(d.rol, d.naam) for d in _oud_st.delen]})")
klopt([d.naam for d in _sys_st.delen] == ["Start-up part (EFI)", "Start-up part (/boot)", "BugOS"],
      f"the system drive's parts ({[d.naam for d in _sys_st.delen]})")
_bar = dk.stukken(_sys_st)
klopt([x[0] for x in _bar] == ["deel", "deel", "deel", "vrij"] and _bar[0][1] == MiB
      and _bar[3][2] > 100 * 10**6,
      f"the bar: three parts from the first MiB on, then the free space at the end ({[(x[0], x[1], x[2]) for x in _bar]})")
_gat = schijf("sdz", [deel("sdz1", "ext4", None, 10 * 10**9, start=MiB // S),
                      deel("sdz2", "ext4", None, 10 * 10**9, start=(MiB + 20 * 10**9) // S)], 40 * 10**9)
_gat_bar = dk.stukken(dk.stations([_gat])[0])
klopt([x[0] for x in _gat_bar] == ["deel", "vrij", "deel", "vrij"] and abs(_gat_bar[1][2] - 10 * 10**9) < MiB,
      f"free space between parts is shown too ({[(x[0], x[2]) for x in _gat_bar]})")

print("== Disks: never the system drive")
_nooit = {"erase drive": dk.wis_station_bezwaar(_sys_st.ruw)[0], "new partition": dk.nieuw_deel_bezwaar(_sys_st.ruw)}
for d in _sys_st.delen:
    _nooit[f"format {d.kname}"] = dk.deel_bezwaar(_sys_st.ruw, d.ruw)
    _nooit[f"close/rename {d.kname}"] = dk.beheer_bezwaar(_sys_st.ruw, d.ruw)
klopt(all(_nooit.values()), f"every change on the system drive is refused ({_nooit})")
# Even when the system drive has no mount lsblk shows (a container, an older lsblk): /proc says it is in use.
_zonder = json.loads(json.dumps(_sys_st.ruw))
for _k in _zonder["children"]:
    _k["mountpoints"] = [None]
klopt(all(dk.deel_bezwaar(_zonder, k) for k in _zonder["children"]) and dk.wis_station_bezwaar(_zonder)[0],
      "also when lsblk shows nothing open on it: what /proc says counts")
klopt(dk.wis_station_bezwaar(_oud_st.ruw) == ("", True),
      f"the old drive may be erased, with the old-system question ({dk.wis_station_bezwaar(_oud_st.ruw)})")
zet_opstart(PU["sda1"])
_gestart = {"erase": dk.wis_station_bezwaar(_oud_st.ruw)[0],
            "/boot": dk.deel_bezwaar(_oud_st.ruw, _oud_st.delen[1].ruw)}
zet_opstart(PU["nvme0n1p1"])
klopt(all("start" in x for x in _gestart.values()),
      f"if the computer started from the old drive: not erased, and its /boot is not formatted either ({_gestart})")
klopt("opstart" in dk.deel_bezwaar(_oud_st.ruw, _oud_st.delen[0].ruw),
      "an EFI part inside the computer is never formatted or deleted")
klopt("besturingssysteem" in dk.deel_bezwaar(_oud_st.ruw, _oud_st.delen[2].ruw),
      "the old system's own partition alone: no (erase the whole drive instead, with its own checks)")
klopt(dk.deel_bezwaar(_stick_st.ruw, _stick_st.delen[0].ruw) == "" and dk.wis_station_bezwaar(_stick_st.ruw)[0] == "",
      "a USB stick may be formatted and erased")
klopt(dk.deel_bezwaar(_stick_st.ruw, _stick_st.delen[0].ruw, na_dicht=True) == "staat nog open",
      "the last check: a part that is still open is never formatted")

# B074: an extended partition (the old table, MBR) is only a frame around other partitions: sdf5 and sdf6 are inside
# sdf2, and go with it. lsblk shows it as an unformatted part of 1 kB.


def met_uitgebreid(soort: str = "0x5", erin: tuple = ("sdf5", "sdf6")) -> dict:
    return schijf("sdf", [deel("sdf1", "ntfs", None, 100 * 10**9, "0x7", label="Data", start=MiB // S),
                          deel("sdf2", None, None, 1024, soort, start=204802048),
                          *(deel(n, "ntfs", None, 100 * 10**9, "0x7", label=f"Photos {n}", start=204804096 + i * 2 * 10**8)
                            for i, n in enumerate(erin))], 500 * 10**9, tran="usb", los=True, tabel="dos", rm=False)


for _soort in ("0x5", "0xf", "0x85"):
    _vol = dk.stations([met_uitgebreid(_soort)])[0]
    _u = {d.kname: (dk.deel_bezwaar(_vol.ruw, d.ruw), dk.deel_bezwaar(_vol.ruw, d.ruw, na_dicht=True)) for d in _vol.delen}
    klopt(all(_u["sdf2"]) and not any(any(_u[k]) for k in ("sdf1", "sdf5", "sdf6")),
          f"B074: an extended partition ({_soort}) with partitions inside is not formatted or deleted; the ones inside may "
          f"be ({_u})")
_leeg_uit = dk.stations([met_uitgebreid(erin=())])[0]
klopt(dk.deel_bezwaar(_leeg_uit.ruw, _leeg_uit.delen[1].ruw) == "" and _leeg_uit.delen[1].naam == "Extended partition",
      f"B074: an empty one may be deleted, and it is called what it is ({_leeg_uit.delen[1].naam!r})")

print("== Disks: commands")
_wis = dk.wis_station_stappen(_oud_st, "ext4", "Data")
klopt(_wis[0][_wis[0].index("--object-path") + 1].endswith("/block_devices/sda") and "Block.Format" in _wis[0][-3]
      and _wis[0][-2] == "'gpt'" and "CreatePartitionAndFormat" in _wis[1][-8] and _wis[1][-2] == "'ext4'"
      and "'Data'" in _wis[1][-1] and "take-ownership" in _wis[1][-1],
      "erase the old drive: a new GPT on sda, one ext4 partition 'Data' that is yours")
_sw = dk.wis_station_stappen(_stick_st, "exfat", "STICK")
klopt(_sw[0][-2] == "'dos'" and "'0x07'" in _sw[1] and "take-ownership" not in _sw[1][-1],
      "erase a stick: the old table (MBR) and exFAT, so TVs and Windows see it")
# B085: the old table cannot count past 2 TiB: a 4 TB external drive got one partition of 2.2 TB, the rest was gone.
_tabel = {}
for _maat in (2 * 10**12, 4_000_787_030_016):
    _groot = dk.stations([schijf("sdg", [deel("sdg1", "exfat", None, _maat - 2 * MiB, "0x7")], _maat, tran="usb", los=True,
                                 tabel="dos", rm=False)])[0]
    _st4 = dk.wis_station_stappen(_groot, "exfat", "Backup")
    _tabel[_maat // 10**12] = (_st4[0][-2], _st4[1][-5])
klopt(_tabel == {2: ("'dos'", "'0x07'"), 4: ("'gpt'", f"'{dk.GPT_DATA_WINDOWS}'")},
      f"B085: erase an external drive: GPT when it is bigger than the old table can count, so all of it is used ({_tabel})")
_fmt = dk.formatteer_stappen(_stick_st.delen[0], "ntfs", "Films")
klopt(_fmt[0][_fmt[0].index("--object-path") + 1].endswith("/sdb1") and _fmt[0][-2] == "'ntfs'"
      and "update-partition-type" in _fmt[0][-1],
      "format one partition: Block.Format on that partition only")
_nieuw = dk.nieuw_deel_stappen(_sys_st, 10 * MiB, 500 * MiB, "btrfs", "Extra")
klopt(_nieuw[0][-7:-5] == [str(10 * MiB), str(500 * MiB)] and _nieuw[0][-2] == "'btrfs'"
      and _nieuw[0][_nieuw[0].index("--object-path") + 1].endswith("/nvme0n1"),
      "a new partition: at the start and size of the free space")
klopt(dk.verwijder_stappen(_stick_st.delen[0])[0][-2:] == ["org.freedesktop.UDisks2.Partition.Delete", "{}"],
      "delete a partition: Partition.Delete")
klopt(dk.label_goed("exfat", "USB stick") and not dk.label_goed("exfat", "A very long name")
      and not dk.label_goed("ext4", "a/b") and dk.label_goed("btrfs", "A very long name"),
      "names: exFAT 11 characters, no '/', btrfs longer")
klopt(dk.uitwerp_stappen(_stick_st) == [["udisksctl", "unmount", "-b", "/dev/sdb1"],
                                        ["udisksctl", "power-off", "-b", "/dev/sdb"]],
      "safely remove: close, then power off")

print("== Disks: health")
_ata = dk.gdbus_waarden("({'SmartSupported': <true>, 'SmartEnabled': <true>, 'SmartTemperature': <313.15>, "
                        "'SmartPowerOnSeconds': <uint64 36000000>, 'SmartFailing': <false>, "
                        "'SmartNumAttributesFailing': <0>, 'SmartNumBadSectors': <int64 0>},)")
_g = dk.gezondheid_udisks(_ata, {})
klopt(_g.staat == "goed" and round(_g.temperatuur) == 40 and _g.uren == 10000 and "Healthy" in _g.regel,
      f"a SATA drive in good health from udisks: healthy, 40 °C, 10000 hours ({_g.regel})")
_g2 = dk.gezondheid_udisks({**_ata, "SmartNumBadSectors": 8}, {})
_g3 = dk.gezondheid_udisks({**_ata, "SmartFailing": True}, {})
klopt(_g2.staat == "let_op" and _g3.staat == "slecht" and _g3.uitleg and dk.Gezondheid().woord == "Unknown",
      "bad sectors: warning; failing: failing, with what to do")


# B098: how much of its life an NVMe drive has used is not a property in udisks 2.11 (what the test asked for before does
# not exist). It is in the answer of SmartGetAttributes, as a byte that gdbus prints as <byte 0x5f>.
def _nvme_worn(percent: int) -> dk.Gezondheid:
    """The health of the system drive, from what udisks 2.11 answers for a drive that has used this much of its life."""
    answers = {"Properties.Get": "(<objectpath '/org/freedesktop/UDisks2/drives/Samsung'>,)",
               "UDisks2.NVMe.Controller": "({'State': <'live'>, 'ControllerID': <uint16 1>, 'SmartUpdated': <uint64 1798000000>, "
                                          "'SmartCriticalWarning': <@as []>, 'SmartPowerOnHours': <uint64 21000>, "
                                          "'SmartTemperature': <uint16 310>},)",
               "SmartGetAttributes": f"({{'avail_spare': <byte 0x64>, 'spare_thresh': <byte 0x0a>, 'percent_used': "
                                     f"<byte 0x{percent:02x}>, 'temp_sensors': <[uint16 315, 320]>}},)"}
    was, dk._gdbus = dk._gdbus, lambda *a: next((v for k, v in answers.items() for x in a if x.endswith(k)), "")
    try:
        return dk.lees_gezondheid(next(s for s in dk.stations() if s.soort == "nvme"))
    finally:
        dk._gdbus = was


schrijf(BIN / "gdbus", "#!/bin/sh\n")   # it only has to be there: the answers are above
(BIN / "gdbus").chmod(0o755)
_g4 = {p: _nvme_worn(p) for p in (3, 95, 130)}
klopt([(g.staat, g.versleten) for g in _g4.values()] == [("goed", 3), ("let_op", 95), ("let_op", 130)]
      and round(_g4[95].temperatuur) == 37 and _g4[95].uren == 21000 and "95% worn" in _g4[95].regel and _g4[95].uitleg,
      f"B098: a worn NVMe drive gets a warning ({[g.regel for g in _g4.values()]})")
_s = dk.gezondheid_smartctl({"smart_status": {"passed": True}, "temperature": {"current": 35},
                             "power_on_time": {"hours": 1200},
                             "nvme_smart_health_information_log": {"percentage_used": 3, "critical_warning": 0}})
klopt(_s.staat == "goed" and _s.versleten == 3 and _s.uren == 1200 and
      dk.gezondheid_smartctl({"smart_status": {"passed": False}}).staat == "slecht",
      "the full report (smartctl): passed is healthy, failed is failing")

# ============================================================= 5. the helpers that run as administrator ===
print("== Helpers (pkexec)")
HULP = ROOT / "system_files" / "usr" / "libexec" / "bugos-drive-own"
if os.getuid() == 0:
    _wie = pwd.getpwnam("nobody")
else:
    _wie = pwd.getpwuid(os.getuid())
_hulp_media = TMP / "hulp-media"
_data = _hulp_media / _wie.pw_name / "Data"
_data.mkdir(parents=True)
schrijf(_data / "old-file.txt", "x")
(_hulp_media / _wie.pw_name / "Link").symlink_to(_data)
_hulp_mi = TMP / "hulp-proc"
schrijf(_hulp_mi / "self" / "mountinfo", "\n".join([
    "31 30 259:3 / /sysroot rw - btrfs /dev/nvme0n1p3 rw",
    f"40 30 8:33 / {_data} rw - ext4 /dev/sdc1 rw",
    f"41 30 8:17 / {_hulp_media}/{_wie.pw_name}/STICK rw - exfat /dev/sdb1 rw",
    f"42 30 259:3 / {_hulp_media}/{_wie.pw_name}/Sys rw - btrfs /dev/nvme0n1p3 rw",
]) + "\n")
schrijf(_hulp_mi / "swaps", "Filename\n")
for _m in ("STICK", "Sys"):
    (_hulp_media / _wie.pw_name / _m).mkdir()


def hulp(pad: str, uid: str | None = str(_wie.pw_uid)) -> tuple[int, str]:
    env = {**os.environ, "BUGOS_PYTHON": str(LIB), "BUGOS_MEDIA": str(_hulp_media), "BUGOS_PROC": str(_hulp_mi)}
    env.pop("PKEXEC_UID", None)
    if uid is not None:
        env["PKEXEC_UID"] = uid
    p = subprocess.run([sys.executable, "-I", str(HULP), pad], capture_output=True, text=True, env=env, timeout=30)
    return p.returncode, p.stdout + p.stderr


_h = {"not through pkexec": hulp(str(_data), None), "as root": hulp(str(_data), "0"),
      "outside media": hulp(str(TMP)), "a link": hulp(f"{_hulp_media}/{_wie.pw_name}/Link"),
      "deeper": hulp(str(_data / "sub")), "exFAT": hulp(f"{_hulp_media}/{_wie.pw_name}/STICK"),
      "system drive": hulp(f"{_hulp_media}/{_wie.pw_name}/Sys"), "two args": (subprocess.run(
          [sys.executable, "-I", str(HULP), "a", "b"], capture_output=True, timeout=30).returncode, "")}
klopt(all(code != 0 for code, _ in _h.values()) and "uses this drive" in _h["system drive"][1],
      f"'Make it mine' refuses: without pkexec, root, outside /run/media/<you>, a link, deeper folders, exFAT, the "
      f"system drive ({ {k: v[0] for k, v in _h.items()} })")
if os.getuid() == 0:
    os.chown(_data, 0, 0)
os.chmod(_data, 0o755)
_ok = hulp(str(_data))
klopt(_ok[0] == 0 and _data.stat().st_uid == _wie.pw_uid and _data.stat().st_mode & 0o700 == 0o700
      and (os.getuid() != 0 or (_data / "old-file.txt").stat().st_uid == 0),
      f"'Make it mine' gives only the top folder to you, not the files in it ({_ok})")
GEZ = ROOT / "system_files" / "usr" / "libexec" / "bugos-disk-health"
_gez = {a: subprocess.run(["bash", str(GEZ), a], capture_output=True, text=True, timeout=10)
        for a in ("/dev/sda1", "/etc/shadow", "/dev/sda\n-x", "--scan", "/dev/nvme0n1p1")}
klopt(all(p.returncode == 2 and "Usage" in p.stderr for p in _gez.values()),
      "the health helper only takes a whole drive by its plain name (no partitions, files, options or new lines)")
_pol = xml.dom.minidom.parse(str(ROOT / "system_files" / "usr" / "share" / "polkit-1" / "actions" /
                                 "org.bugos.drives.policy"))
_acties = {a.getAttribute("id"): a for a in _pol.getElementsByTagName("action")}


def _pad(a) -> str:
    return next((x.firstChild.data for x in a.getElementsByTagName("annotate")
                 if x.getAttribute("key") == "org.freedesktop.policykit.exec.path"), "")


klopt(_pad(_acties["org.bugos.drive-own"]) == "/usr/libexec/bugos-drive-own"
      and _pad(_acties["org.bugos.disk-health"]) == "/usr/libexec/bugos-disk-health"
      and all(a.getElementsByTagName("allow_active")[0].firstChild.data.startswith("auth_admin")
              for a in _acties.values()),
      "polkit: both helpers need the administrator password, each for its own program")
klopt(all(os.access(p, os.X_OK) for p in (HULP, GEZ, ROOT / "system_files" / "usr" / "bin" / "bugos-disks")),
      "the helpers and bugos-disks are executable")
_desk = (ROOT / "system_files" / "usr" / "share" / "applications" / "bugos-disks.desktop").read_text()
klopt("Exec=bugos-disks" in _desk and "Name=Disks" in _desk and "Icon=bugos-disks" in _desk
      and (ROOT / "system_files" / "usr" / "share" / "icons" / "BugOS" / "apps" / "scalable" / "bugos-disks.svg").exists(),
      "Disks is in the menu, with its own icon")
_lijn = __import__("bugos_ui").LIJN
klopt(all(k in _lijn for k in ("systeemschijf", "ssd", "hdd", "schijf_extern", "netwerkschijf", "wolk", "schijven",
                               "usb", "kaart", "cd", "telefoon")),
      "every kind of drive has its own line icon")

# =============================================================== 6. the windows (Files and Disks) ===
print("== Windows")
import bugos_ui  # noqa: E402

app = bugos_ui.maak_app("bugos-test", "bugos-test", [sys.argv[0]])
from PySide6.QtWidgets import QMenu  # noqa: E402


def wacht_tot(voorwaarde, seconden: float = 10.0) -> bool:
    eind = time.monotonic() + seconden
    while time.monotonic() < eind:
        app.processEvents()
        if voorwaarde():
            return True
        time.sleep(0.02)
    return voorwaarde()


# Fake udisksctl and gdbus: they write down what they were asked, and udisksctl 'unmount' closes the old system.
LOG = TMP / "udisks.log"
NA_DICHT = TMP / "lsblk-closed.json"
NA_DICHT.write_text(json.dumps({"blockdevices": eigenaar(oud_open=None)}))
schrijf(BIN / "udisksctl", '#!/bin/sh\necho "udisksctl $*" >> "$NEP_LOG"\n'
                           'if [ "$1" = unmount ]; then cp "$NEP_NA_DICHT" "$BUGOS_LSBLK"; fi\nexit 0\n')
schrijf(BIN / "gdbus", '#!/bin/sh\necho "gdbus $*" >> "$NEP_LOG"\nexit 0\n')
for _p in ("udisksctl", "gdbus"):
    (BIN / _p).chmod(0o755)
os.environ.update(NEP_LOG=str(LOG), NEP_NA_DICHT=str(NA_DICHT))


def gedaan() -> list[str]:
    """The commands in the log, without what only reads: the window reads the health of a drive in the background."""
    return [r for r in LOG.read_text().splitlines() if "Properties.Get" not in r and "Drive.Ata" not in r
            and "NVMe" not in r]


import bugos_disks_venster as dv  # noqa: E402

venster = dv.maak_venster()
venster.resize(900, 760)
venster.show()
app.processEvents()

# The window's own title bar (design step 11): ≡ at x=8, 'Disks' 6 px after it, the refresh action 12 px before
# minimize, maximize and close, flush right, no hairline.
from PySide6.QtCore import QPoint  # noqa: E402

_bar = venster.titlebar
_tx = _bar.title.mapTo(venster, QPoint(0, 0)).x()
_wb = _bar.window_buttons.mapTo(venster, QPoint(0, 0))
_vv = venster.ververs.mapTo(venster, QPoint(0, 0))
_last = _bar.window_buttons.buttons()[-1].mapTo(venster, QPoint(0, 0))
klopt(_bar.mapTo(venster, QPoint(0, 0)) == QPoint(0, 0) and _bar.width() == venster.width() and _bar.height() == 38
      and not _bar.line, f"Disks: title bar on top, full width, 38 px, no hairline ({_bar.height()})")
klopt(venster.k_menu.mapTo(venster, QPoint(0, 0)).toTuple() == (8, 6) and _tx == 42,
      f"Disks: ≡ at x=8 and the name 6 px after it ({_tx})")
klopt(venster.ververs.objectName() == "titlebar_action" and venster.ververs.size().toTuple() == (32, 26)
      and _vv.y() == 6 and _vv.x() + 32 + 12 == _wb.x(),
      f"Disks: refresh is a 32x26 title bar action, 12 px before the window buttons ({_vv.toTuple()}, {_wb.toTuple()})")
klopt([k.objectName() for k in _bar.window_buttons.buttons()] == ["titlebar_min", "titlebar_max", "titlebar_close"]
      and (_last.x() + 32, _last.y()) == (venster.width() - 6, 6),
      f"Disks: minimize, maximize and close flush right ({_last.toTuple()})")


def teksten(m: QMenu) -> dict:
    return {a.text(): a.isEnabled() for a in m.actions() if a.text()}


_sm = teksten(venster.station_menu(_sys_st))
_dm = {d.kname: teksten(venster.deel_menu(_sys_st, d)) for d in _sys_st.delen}
klopt(not any("Erase" in k or "Format" in k or "Delete" in k or "Rename" in k for k in _sm)
      and not any("Erase" in k or "Format" in k or "Delete" in k or "Rename" in k or "repair" in k
                  for m in _dm.values() for k in m)
      and all(not m.get("Close", False) for m in _dm.values()),
      f"Disks: the system drive's menus have nothing that changes it ({_sm}, {_dm})")
_om = teksten(venster.station_menu(_oud_st))
klopt(_om.get("Erase and use as extra storage…") is True,
      f"Disks: the old drive's menu says 'Erase and use as extra storage…' ({_om})")
klopt(len(venster.findChildren(dv.Balk)) == 3, "Disks: every drive has its partition bar")
# Erase the old drive in Disks: the format question is answered with ext4 'Data'.
dv.vraag_formaat = lambda *_a, **_k: ("ext4", "Data")
LOG.write_text("")
venster.wis_station(_oud_st)
klopt(wacht_tot(lambda: not venster.bezig, 15), "Disks: erasing the old drive finishes")
_log = gedaan()
klopt(len(_log) == 3 and _log[0] == f"udisksctl unmount -b /dev/sda3" and "block_devices/sda --method "
      "org.freedesktop.UDisks2.Block.Format 'gpt'" in _log[1] and "'Data'" in _log[2]
      and not any("nvme" in x for x in _log),
      f"Disks: close the old system, check once more, new table and 'Data' on sda; nothing on the NVMe ({_log})")
# The system drive: the same actions do nothing at all.
zet_lsblk(eigenaar())
LOG.write_text("")
venster.vul()
dv.vraag_ja = lambda *_a, **_k: True
venster.wis_station(_sys_st)
for d in _sys_st.delen:
    venster.formatteer(_sys_st, d)
    venster.verwijder(_sys_st, d)
venster.nieuw_deel(_sys_st, 10 * MiB, 500 * MiB)
wacht_tot(lambda: not venster.bezig, 5)
klopt(gedaan() == [], f"Disks: erase, format, delete or a new partition on the system drive run nothing ({gedaan()})")
# The last check stops it when the old system does not close (udisksctl says OK, lsblk still sees it open).
NA_DICHT.write_text(json.dumps({"blockdevices": eigenaar()}))
LOG.write_text("")
venster.wis_station(dk.stations()[1])
wacht_tot(lambda: not venster.bezig, 15)
_log = gedaan()
klopt(_log == ["udisksctl unmount -b /dev/sda3"],
      f"Disks: if the old system is still open after closing, the last check stops everything ({_log})")
NA_DICHT.write_text(json.dumps({"blockdevices": eigenaar(oud_open=None)}))

# B073: the card shows stick A. You pull A out and plug in B: B gets the same name (/dev/sdb), and the window does not
# read the drives by itself. Nothing on the card of A may touch B. The twin has the same serial number, size and UUIDs as
# A (a copy of A, in the same card reader): only the number that the kernel gives every drive you plug in is different.


def met_stick(label: str, uuid: str, seq: int) -> list:
    stick = schijf("sdb", [deel("sdb1", "exfat", STICK, 31 * 10**9, "0x7", label=label, start=MiB // S, uuid=uuid)],
                   32 * 10**9, tran="usb", los=True, tabel="dos", model="Ultra")
    return eigenaar(stick=False, extra=[{**stick, "disk-seq": seq}])


def stick_dicht(lijst: list) -> None:
    """From now on 'udisksctl unmount' closes the stick, and these are the drives that are there then."""
    NA_DICHT.write_text(json.dumps({"blockdevices": lijst}).replace(json.dumps([str(STICK)]), "[null]"))


STICK_A, STICK_B, TWEELING = met_stick("OLD", "AAAA-1111", 21), met_stick("PHOTOS", "BBBB-2222", 22), \
    met_stick("OLD", "AAAA-1111", 23)
_gevraagd: list[str] = []


def _vraag(antwoord, wissel=None):
    """A question that is answered at once; wissel: these drives are there by the time you answer."""
    def vraag(*_a, **_k):
        _gevraagd.append("asked")
        if wissel is not None:
            zet_lsblk(wissel)
        return antwoord
    return vraag


ACTIES_B073 = {
    "erase": lambda s, d: venster.wis_station(s), "format": lambda s, d: venster.formatteer(s, d),
    "delete": lambda s, d: venster.verwijder(s, d), "new partition": lambda s, d: venster.nieuw_deel(s, MiB, 50 * MiB),
    "rename": lambda s, d: venster.hernoem(s, d), "repair": lambda s, d: venster.repareer(s, d),
    "make it mine": lambda s, d: venster.maak_eigen(s, d), "close": lambda s, d: venster.sluit_deel(s, d),
    "safely remove": lambda s, d: venster.uitwerpen(s)}


def na_wissel(wat: str, nu: list, tijdens_vraag: bool = False) -> tuple[int, list[str], str]:
    """Do one action on the card of stick A while 'nu' is in the computer: (questions, commands, message)."""
    zet_lsblk(STICK_A)
    venster.vul()
    kaart_a = next(s for s in venster.lijst if s.pad == "/dev/sdb")
    if not tijdens_vraag:
        zet_lsblk(nu)
    dv.vraag_formaat = _vraag(("exfat", "EMPTY"), nu if tijdens_vraag else None)
    dv.vraag_ja, dv.vraag_tekst = (_vraag(x, nu if tijdens_vraag else None) for x in (True, "NEW"))
    LOG.write_text("")
    _gevraagd.clear()
    venster.melding.toon("", "info")
    ACTIES_B073[wat](kaart_a, kaart_a.delen[0])
    wacht_tot(lambda: not venster.bezig, 10)
    return len(_gevraagd), gedaan(), venster.melding.tekst.text()


_echt_hulp, _echt_ja, _echt_tekst = dv.EIGEN_HULP, dv.vraag_ja, dv.vraag_tekst
dv.EIGEN_HULP = str(HULP)
schrijf(BIN / "pkexec", '#!/bin/sh\necho "pkexec $*" >> "$NEP_LOG"\nexit 0\n')
(BIN / "pkexec").chmod(0o755)
for _wie_b, _nu_b, _zegt in (("another stick", STICK_B, "has changed"), ("nothing", eigenaar(stick=False), "no longer there"),
                             ("a copy of it in the same card reader", TWEELING, "has changed")):
    stick_dicht(_nu_b)
    _u = {wat: na_wissel(wat, _nu_b) for wat in ACTIES_B073}
    klopt(all(not vragen and not log and _zegt in tekst for vragen, log, tekst in _u.values()),
          f"B073: the card of a stick you pulled out, with {_wie_b} in its place: no question, no command, and it says "
          f"so ({_u})")
stick_dicht(STICK_B)
_u = {wat: na_wissel(wat, STICK_B, tijdens_vraag=True) for wat in ACTIES_B073
      if wat not in ("repair", "close", "safely remove")}
klopt(all(vragen == 1 and not log and "has changed" in tekst for vragen, log, tekst in _u.values()),
      f"B073: swapped while the question was open: no command, and it says so ({_u})")
klopt(next(s for s in venster.lijst if s.pad == "/dev/sdb").delen[0].label == "PHOTOS",
      "B073: afterwards the window shows the stick that is there now")
# Swapped while the old one was closing: the check right before the work stops it.
_u = {wat: na_wissel(wat, STICK_A) for wat in ("erase", "format", "delete", "rename", "repair")}
klopt(all(log == ["udisksctl unmount -b /dev/sdb1"] for _v, log, _t in _u.values()),
      f"B073: swapped while the old one was closing: nothing after that ({_u})")
# And with the same stick still in it, everything works as before.
stick_dicht(STICK_A)
_u = {wat: na_wissel(wat, STICK_A) for wat in ACTIES_B073}
_doet = {"erase": "Block.Format 'dos'", "format": "Block.Format 'exfat'", "delete": "Partition.Delete",
         "new partition": "CreatePartitionAndFormat", "rename": "Filesystem.SetLabel", "repair": "Filesystem.Repair",
         "make it mine": f"pkexec {HULP} {STICK}", "close": "udisksctl unmount -b /dev/sdb1",
         "safely remove": "udisksctl power-off -b /dev/sdb"}
klopt(all(any(_doet[wat] in r for r in log) for wat, (_v, log, _t) in _u.items()),
      f"B073: the same stick is still there: every action does its work ({ {k: v[1] for k, v in _u.items()} })")
# B074: the extended partition in the window: no Format (it is only a frame), Delete only when it is empty.
_u = {}
for _naam, _erin in (("full", ("sdf5", "sdf6")), ("empty", ())):
    zet_lsblk(eigenaar(extra=[met_uitgebreid(erin=_erin)]))
    venster.vul()
    _st = next(s for s in venster.lijst if s.pad == "/dev/sdf")
    _uit = _st.delen[1]
    _acties = {a.text(): (a.isEnabled(), a.toolTip()) for a in venster.deel_menu(_st, _uit).actions() if a.text()}
    for _wat in ("delete", "format"):
        LOG.write_text("")
        _gevraagd.clear()
        venster.melding.toon("", "info")
        ACTIES_B073[_wat](_st, _uit)
        wacht_tot(lambda: not venster.bezig, 10)
        _u[f"{_naam}, {_wat}"] = (len(_gevraagd), gedaan(), venster.melding.tekst.text())
    _u[_naam] = _acties
klopt("Format…" not in _u["full"] and "Format…" not in _u["empty"] and _u["full"]["Delete partition…"][0] is False
      and "Delete those first" in _u["full"]["Delete partition…"][1] and _u["empty"]["Delete partition…"][0] is True,
      f"B074: the menu of an extended partition ({_u['full']}, {_u['empty']})")
klopt(all(_u[k][:2] == (0, []) for k in ("full, delete", "full, format", "empty, format"))
      and "Delete those first" in _u["full, delete"][2] and _u["empty, delete"][0] == 1
      and any("sdf2" in r and "Partition.Delete" in r for r in _u["empty, delete"][1]),
      f"B074: asked anyway: nothing is deleted or formatted, only an empty one is deleted ({_u})")
# B095: a card in a built-in reader has no USB device that can be switched off. Once nothing on it is open, it can go out;
# while something on it is still open it cannot, also when that is a part that Files does not show.


def met_kaart(plek=None, start_plek=None) -> list:
    """The owner's drives and a camera card, with its photos and its (hidden) start-up part open here."""
    return eigenaar(extra=[schijf("mmcblk1", [
        deel("mmcblk1p1", "exfat", plek, 63 * 10**9, BASIC, label="CAMERA", start=MiB // S),
        deel("mmcblk1p2", "vfat", start_plek, 10**8, EFI)], 64 * 10**9, tran=None, los=True)])


def haal_eruit(venster_, doe, start_plek=None) -> tuple[bool, bool, str]:
    """Safely remove the card; its start-up part stays open here. Returns (can go out, still busy, the whole message)."""
    zet_lsblk(met_kaart(MEDIA / "CAMERA", start_plek))
    NA_DICHT.write_text(json.dumps({"blockdevices": met_kaart(None, start_plek)}))
    (venster_.vul if venster_ is venster else venster_.vul_zijbalk)()
    doe()
    wacht_tot(lambda: not venster_.bezig, 10)
    tekst = venster_.melding.tekst.text()
    return "You can now safely remove" in tekst, "still busy" in tekst, tekst


(MEDIA / "CAMERA").mkdir()
_echt_udisksctl = (BIN / "udisksctl").read_text()
schrijf(BIN / "udisksctl", _echt_udisksctl.replace("exit 0\n", '[ "$1" = power-off ] && echo "Error powering off drive: '
        'GDBus.Error:org.freedesktop.UDisks2.Error.Failed: No usb device" >&2 && exit 1\nexit 0\n'))


def _uit_disks() -> None:
    venster.uitwerpen(next(s for s in venster.lijst if s.pad == "/dev/mmcblk1"))


_u = {plek: haal_eruit(venster, _uit_disks, plek) for plek in (None, "/mnt/start")}
klopt(_u[None][:2] == (True, False) and _u["/mnt/start"][:2] == (False, True),
      f"B095: Disks: a card that cannot be switched off can go out once it is closed, not before ({_u})")
# B096: an external drive that BugOS opens when it starts (/etc/fstab, or its lock in /etc/crypttab). Erased, the computer
# would wait for it and then stop starting up. Format and Delete said no, 'Erase the whole drive' just did it.
_echt_fstab = (ETC / "fstab").read_text()


def met_backup(locked: bool = False) -> list:
    return eigenaar(extra=[schijf("sdg", [
        deel("sdg1", "crypto_LUKS" if locked else "ext4", None, 10**12, label="Backup", start=MiB // S, uuid="uuid-backup")],
        10**12, tran="usb", los=True, rm=False, model="Elements")])


def zet_backup_in(waar: str) -> None:
    """Put the backup drive in /etc/fstab or /etc/crypttab; "" takes it out of both."""
    schrijf(ETC / "fstab", _echt_fstab + ("UUID=uuid-backup /var/mnt/backup ext4 defaults 0 2\n" if waar == "fstab" else ""))
    schrijf(ETC / "crypttab", "backup UUID=uuid-backup none\n" if waar == "crypttab" else "")


def wis_backup(venster_, doe) -> dict:
    """Erase the backup drive, while it is in fstab, in crypttab or in neither: {where: (questions, formats, message)}."""
    uit = {}
    for waar in ("fstab", "crypttab", ""):
        zet_backup_in(waar)
        zet_lsblk(met_backup(waar == "crypttab"))
        (venster_.vul if venster_ is venster else venster_.vul_zijbalk)()
        LOG.write_text("")
        _gevraagd.clear()
        doe()
        wacht_tot(lambda: not venster_.bezig, 10)
        uit[waar] = (len(_gevraagd), sum("Block.Format" in r for r in LOG.read_text().splitlines()),
                     venster_.melding.tekst.text())
    zet_backup_in("")
    return uit


_u = wis_backup(venster, lambda: venster.wis_station(next(s for s in venster.lijst if s.pad == "/dev/sdg")))
klopt(all(_u[w][:2] == (0, 0) and "(/etc/fstab)" in _u[w][2] for w in ("fstab", "crypttab")) and _u[""][0] == 1
      and _u[""][1] > 0, f"B096: Disks does not erase an external drive that BugOS opens when it starts ({_u})")


# B116: the health was remembered per path. Put another external drive in the same port (it is /dev/sdh again) and press
# Refresh: its card showed the health of the one that was there before. Refresh also never read the health again.
def with_drive116(model: str) -> list:
    return eigenaar(extra=[schijf("sdh", [deel("sdh1", "ext4", None, 10**12, label=model, start=MiB // S, uuid=model)],
                                  10**12, tran="usb", los=True, rm=False, model=model)])


def card116() -> tuple[str, list[str]]:
    """The health on the card that the window shows for /dev/sdh now: (the line, the coloured word at its right)."""
    app.processEvents()
    cards = [venster.lay.itemAt(i).widget() for i in range(venster.lay.count())]
    card = next(c for c in cards if c is not None and c.objectName() == "schijf:/dev/sdh")
    return (card.findChild(dv.QLabel, "gezondheid").text(),
            [c.text() for c in card.findChildren(dv.Chip) if c.isVisibleTo(card)])


def when116(ready) -> tuple[str, list[str]]:
    """What the card says as soon as ready(the line) holds. The coloured word comes in the next round of events (Qt shows a
    new part of a window a moment later), and an earlier action can still refresh the window in between."""
    seen: list = ["", []]

    def shown() -> bool:
        seen[:] = card116()
        return ready(seen[0]) and ("checking" in seen[0] or bool(seen[1]))

    wacht_tot(shown, 5)
    return seen[0], seen[1]


def refresh116(drives: list, ready: str) -> tuple[str, list[str]]:
    zet_lsblk(drives)
    venster.vul()
    return when116(lambda line: ready in line)


_said116 = {"Dying Disk": dk.Gezondheid("slecht", 50.0, 60000), "New Disk": dk.Gezondheid("goed", 25.0, 1)}
_wait116 = threading.Event()
_wait116.set()


def _read116(s):
    if s.model == "Dying Disk":
        _wait116.wait(10)   # (a drive that is dying takes its time)
    return _said116.get(s.model, dk.Gezondheid())


_real116, dk.lees_gezondheid = dk.lees_gezondheid, _read116
_u = [refresh116(with_drive116("Dying Disk"), "50 °C"), refresh116(with_drive116("New Disk"), "25 °C")]
klopt("Failing · 50 °C" in _u[0][0] and _u[0][1] == ["Failing"] and "Healthy · 25 °C" in _u[1][0] and _u[1][1] == ["Healthy"],
      f"B116: another drive in the same port: after Refresh its own health is on its card ({_u})")
_said116["New Disk"] = dk.Gezondheid("let_op", 61.0, 2)
_u = refresh116(with_drive116("New Disk"), "61 °C")
klopt("Warning · 61 °C" in _u[0] and _u[1] == ["Warning"], f"B116: Refresh reads the health again ({_u})")
_wait116.clear()
_u = [refresh116(with_drive116("Dying Disk"), "checking"), refresh116(with_drive116("New Disk"), "61 °C")]
_wait116.set()
wacht_tot(lambda: "61" not in card116()[0], 1)
_u.append(card116())
klopt("checking" in _u[0][0] and _u[1] == _u[2] and "Warning · 61 °C" in _u[2][0],
      f"B116: an answer about the drive that was there before comes too late: it is not shown for the new one ({_u})")
# The full report: what it says is on the card, not the word from before; and not when the drive is another one by then.
_hulp116, dk.GEZONDHEID_HULP = dk.GEZONDHEID_HULP, str(HULP)
OTHER = TMP / "lsblk-other.json"
_u = {}
for _naam, _then in (("still there", "New Disk"), ("swapped", "Dying Disk")):
    refresh116(with_drive116("New Disk"), "61 °C")
    OTHER.write_text(json.dumps({"blockdevices": with_drive116(_then)}))
    schrijf(BIN / "pkexec", f"#!/bin/sh\ncp '{OTHER}' \"$BUGOS_LSBLK\"\n"
                            "echo '{\"smart_status\": {\"passed\": false}, \"temperature\": {\"current\": 70}}'\n")
    venster.melding.toon("", "info")
    venster.volledig_rapport(next(s for s in venster.lijst if s.pad == "/dev/sdh"))
    wacht_tot(lambda: "Reading" not in venster.melding.tekst.text(), 10)
    _u[_naam] = (when116(lambda line: "checking" not in line), venster.melding.tekst.text())
klopt("Failing · 70 °C" in _u["still there"][0][0] and _u["still there"][0][1] == ["Failing"]
      and "Failing · 70 °C" in _u["still there"][1],
      f"B116: the full report: its result is on the card, and the word at its right says the same ({_u['still there']})")
klopt("50 °C" in _u["swapped"][0][0] and "has changed" in _u["swapped"][1],
      f"B116: ... another drive by the time it is ready: it is not shown for this one ({_u['swapped']})")
dk.lees_gezondheid, dk.GEZONDHEID_HULP = _real116, _hulp116
dv.EIGEN_HULP, dv.vraag_ja, dv.vraag_tekst = _echt_hulp, _echt_ja, _echt_tekst
(BIN / "pkexec").unlink()
zet_lsblk(eigenaar())
NA_DICHT.write_text(json.dumps({"blockdevices": eigenaar(oud_open=None)}))
venster.close()

# Files: the old drive's menu, and the erase flow.
for _m in ("Documents", "Downloads"):
    (HOME / _m).mkdir(exist_ok=True)
lader = importlib.machinery.SourceFileLoader("bestanden", str(ROOT / "system_files" / "usr" / "bin" / "bugos-files"))
bf = importlib.util.module_from_spec(importlib.util.spec_from_loader("bestanden", lader))
sys.modules["bestanden"] = bf
lader.exec_module(bf)
zet_lsblk(eigenaar())
files = bf.Bestanden()
files.show()
_u = {plek: haal_eruit(files, lambda: files.uitwerpen("/dev/mmcblk1"), plek) for plek in (None, "/mnt/start")}
klopt(_u[None][:2] == (True, False) and _u["/mnt/start"][:2] == (False, True),
      f"B095: Files: the same card, the same answer ({_u})")
schrijf(BIN / "udisksctl", _echt_udisksctl)
_menus: list[bool] = []


def _wis_in_files() -> None:
    x = next(x for x in files.lijst_schijven if x.station == "/dev/sdg")
    _menus.append("Erase (delete everything)…" in teksten(files.schijf_menu(x)))
    files.leegmaak_schijf(x)


files.vraag_ja = _vraag(True)
_u = wis_backup(files, _wis_in_files)
klopt(all(_u[w][:2] == (0, 0) and "BugOS uses this drive itself" in _u[w][2] for w in ("fstab", "crypttab"))
      and _u[""][0] == 1 and _u[""][1] > 0 and _menus == [False, False, True],
      f"B096: Files does not either, and does not offer it ({_u}, {_menus})")
NA_DICHT.write_text(json.dumps({"blockdevices": eigenaar(oud_open=None)}))
zet_lsblk(eigenaar())
files.vul_zijbalk()
_x = next((x for x in files.lijst_schijven if x.apparaat == "/dev/sda3"), None)
klopt(_x is not None and _x.naam == "Second drive (old system)", "Files: 'Second drive (old system)' in the sidebar")
_fm = teksten(files.schijf_menu(_x)) if _x else {}
klopt(_fm.get("Open your old files") is True and _fm.get("Open the whole drive") is True
      and _fm.get("Erase and use as extra storage…") is True and "Erase (delete everything)…" not in _fm,
      f"Files: the old drive's menu ({_fm})")
_namen_zijbalk = [x.naam for x in files.lijst_schijven]
klopt("Cloud: OneDrive" in _namen_zijbalk and "Network: photos" in _namen_zijbalk,
      f"Files: cloud and network drives are listed with the drives ({_namen_zijbalk})")
files.open_schijf(_x)
klopt(wacht_tot(lambda: str(files.huidig).endswith("var/home/bugie"), 5),
      f"Files: 'Open your old files' goes straight to the old home folder ({files.huidig})")
_beheerd: list = []
_vragen: list = []
files.beheer = lambda x, stappen, *a, **k: _beheerd.append((x.station, list(stappen), k))
files.vraag_ja = lambda titel, uitleg, ja, *a, **k: (_vragen.append((titel, uitleg, ja)), True)[1]
files.wis_oud_systeem(_x)
_st = [("(check)" if callable(s) else " ".join(s)) for s in (_beheerd[0][1] if _beheerd else [])]
klopt(_vragen and _vragen[0][0] == "Erase the old system?" and "'Data'" in _vragen[0][1]
      and "opens by itself" in _vragen[0][1], f"Files: the question says what happens, in plain words ({_vragen[:1]})")
klopt(len(_beheerd) == 1 and _beheerd[0][0] == "/dev/sda" and _st[0] == "udisksctl unmount -b /dev/sda3"
      and "(check)" in _st and any("'gpt'" in s for s in _st) and any("'Data'" in s for s in _st)
      and not any("nvme" in s for s in _st),
      f"Files: erase the old drive: close it, check, then a new table and one partition 'Data' ({_st})")
# The old drive's hidden /boot is open (for instance from Disks): it is closed as well, or the last check says no.
zet_lsblk(eigenaar(sda2_plek=MEDIA / "oldboot"))
(MEDIA / "oldboot").mkdir(exist_ok=True)
files._zijbalk_sleutels = None
files.vul_zijbalk()
_beheerd.clear()
files.wis_oud_systeem(files.schijf("/dev/sda3"))
_st2 = [("(check)" if callable(s) else " ".join(s)) for s in (_beheerd[0][1] if _beheerd else [])]
klopt("udisksctl unmount -b /dev/sda2" in _st2, f"Files: an open hidden /boot is closed too ({_st2})")
zet_lsblk(eigenaar())
zet_opstart(PU["sda1"])
_beheerd.clear()
_vragen.clear()
files.wis_oud_systeem(files.schijf("/dev/sda3") or _x)
zet_opstart(PU["nvme0n1p1"])
klopt(not _beheerd and not _vragen and "starts from this drive" in files.melding.tekst.text(),
      f"Files: if the computer started from the old drive, no question and nothing erased "
      f"({files.melding.tekst.text()!r})")
# Asked anyway for the system drive: nothing.
_beheerd.clear()
files.wis_oud_systeem(bd.Schijf("/dev/nvme0n1p3", "BugOS", "intern", "/dev/nvme0n1", "/dev/nvme0n1p3",
                                inhoud="oud_systeem"))
files.wis_interne_schijf(bd.Schijf("/dev/nvme0n1p3", "BugOS", "intern", "/dev/nvme0n1", "/dev/nvme0n1p3"),
                         oud_systeem=True)
klopt(not _beheerd, "Files: the system drive is never erased, also when asked directly")
files.close()


# A failed open shows udisks' own reason, not only 'did not work' (the owner's disk 2, 2026-12-13).
_r = bd.udisks_reden("Error mounting /dev/sda3: GDBus.Error:org.freedesktop.UDisks2.Error.Failed: Error mounting "
                     "/dev/sda3 at /run/media/ugur/bugos: wrong fs type, bad option, bad superblock on /dev/sda3")
klopt(_r == "wrong fs type, bad option, bad superblock on /dev/sda3" and bd.udisks_reden("Mounted /dev/sdb1 at /x") == ""
      and bd.udisks_reden("") == "" and len(bd.udisks_reden("Error: " + "x" * 500)) <= 200,
      f"udisks_reden: only the reason itself, nothing when it worked, never endless ({_r!r})")

# ------------------------------------------------------------------------- which drives open without a password (polkit) ---
print("== Opening a drive in the computer (the real polkit rule)")
from PySide6.QtQml import QJSEngine  # noqa: E402

_js = QJSEngine()
_js.evaluate("""var rules = [], polkit = {Result: {YES: "yes"}, addRule: function (f) { rules.push(f); }};
function ask(id, type, wheel, active) {
    var action = {id: id, lookup: function (key) { return key === "partition.type" ? type : undefined; }};
    var subject = {local: true, active: active, isInGroup: function (g) { return g === "wheel" && wheel; }};
    for (var i = 0; i < rules.length; i++) { var r = rules[i](action, subject); if (r) return r; }
    return "the password";
}""")
_error = _js.evaluate((ROOT / "system_files/usr/share/polkit-1/rules.d/50-bugos-drives.rules").read_text(encoding="utf-8"))
klopt(not _error.isError(), f"polkit: the rule for drives can be read ({_error.toString()})")
_mount, _data = "org.freedesktop.udisks2.filesystem-mount-system", "0fc63daf-8483-4772-8e79-3d69d8477de4"
_asked = {name: _js.evaluate(f"ask({args})").toString() for name, args in {
    "a drive with files": f"'{_mount}', '{_data}', true, true",
    "a drive without partitions": f"'{_mount}', undefined, true, true",
    "an account that is no administrator": f"'{_mount}', '{_data}', false, true",
    "somebody who is not at the computer": f"'{_mount}', '{_data}', true, false",
    "formatting": f"'org.freedesktop.udisks2.modify-device-system', '{_data}', true, true",
}.items()}
klopt(list(_asked.values()) == ["yes", "yes"] + ["the password"] * 3,
      f"polkit: an administrator opens a drive in the computer without a password, and nothing more ({_asked})")
# X018: what is on these starts the computer (or Windows, on another drive): with write access a program is the boss there.
_asked = {t: _js.evaluate(f"ask('{_mount}', '{t}', true, true)").toString() for t in (
    "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", "0xef",
    "bc13c2ff-59e6-4262-a352-b275fd6f7172")}
klopt(set(_asked.values()) == {"the password"}, f"X018: polkit: a partition that starts a computer takes the password ({_asked})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print(f"{fouten} failure(s).")
sys.exit(1 if fouten else 0)
