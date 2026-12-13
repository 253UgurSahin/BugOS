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

print("== Disks: commands")
_wis = dk.wis_station_stappen(_oud_st, "ext4", "Data")
klopt(_wis[0][_wis[0].index("--object-path") + 1].endswith("/block_devices/sda") and "Block.Format" in _wis[0][-3]
      and _wis[0][-2] == "'gpt'" and "CreatePartitionAndFormat" in _wis[1][-8] and _wis[1][-2] == "'ext4'"
      and "'Data'" in _wis[1][-1] and "take-ownership" in _wis[1][-1],
      "erase the old drive: a new GPT on sda, one ext4 partition 'Data' that is yours")
_sw = dk.wis_station_stappen(_stick_st, "exfat", "STICK")
klopt(_sw[0][-2] == "'dos'" and "'0x07'" in _sw[1] and "take-ownership" not in _sw[1][-1],
      "erase a stick: the old table (MBR) and exFAT, so TVs and Windows see it")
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
_g4 = dk.gezondheid_udisks({}, dk.gdbus_waarden("({'SmartUpdated': <uint64 1>, 'SmartCriticalWarning': <@as []>, "
                                                "'SmartPercentageUsed': <byte 0x5f>, 'SmartTemperature': <uint16 310>},)"))
klopt(_g2.staat == "let_op" and _g3.staat == "slecht" and _g3.uitleg and dk.Gezondheid().woord == "Unknown",
      "bad sectors: warning; failing: failing, with what to do")
klopt(_g4.staat in ("goed", "let_op") and _g4.temperatuur is not None,
      f"an NVMe drive from udisks ({_g4.staat}, {_g4.regel})")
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


SPEL = ROOT / "system_files" / "usr" / "libexec" / "bugos-drive-games"
klopt(_pad(_acties["org.bugos.drive-own"]) == "/usr/libexec/bugos-drive-own"
      and _pad(_acties["org.bugos.disk-health"]) == "/usr/libexec/bugos-disk-health"
      and _pad(_acties["org.bugos.drive-games"]) == "/usr/libexec/bugos-drive-games"
      and all(a.getElementsByTagName("allow_active")[0].firstChild.data.startswith("auth_admin")
              for a in _acties.values()),
      "polkit: every helper needs the administrator password, each for its own program (also 'Use for games')")
klopt(all(os.access(p, os.X_OK) for p in (HULP, GEZ, SPEL, ROOT / "system_files" / "usr" / "bin" / "bugos-disks")),
      "the helpers and bugos-disks are executable")

# ============================================================== 5b. 'Use for games' (bugos-drive-games) ===
# The owner's case: a second internal 2 TB ext4 drive 'Games' that udisks opened at /run/media/<name>/Games. A fake
# root: its own /etc/fstab, /var/mnt, mountinfo and lsblk, and fake systemctl, mount and umount that write down what
# they were asked (mount adds the line to the fake mountinfo, umount takes it away; a 'busy' file makes umount fail).
print("== Use for games (bugos-drive-games)")
GAMES_UUID = "1d55242b-8c69-404d-ad55-2eb5ed689ed1"
G = TMP / "games"
G_ETC, G_VARMNT, G_PROC, G_MEDIA, G_BIN = G / "etc", G / "var-mnt", G / "proc", G / "media", G / "bin"
for _d in (G_ETC, G_VARMNT, G_PROC / "self", G_MEDIA / _wie.pw_name, G_BIN):
    _d.mkdir(parents=True, exist_ok=True)
G_LOG = G / "log"
G_GEBRUIKER = G_MEDIA / _wie.pw_name
for _st, _p, _n in (("sdd", "sdd1", "8:49"), ("sde", "sde1", "8:65"), ("sdf", "sdf1", "8:81"), ("sdg", "sdg1", "8:97")):
    sys_deel(_st, _p, _n)
schrijf(G / "devices", f"{GAMES_UUID} /dev/sdc1\n2222aaaa-0000-4000-8000-000000000002 /dev/sdf1\n")
schrijf(G_BIN / "systemctl", '#!/bin/sh\necho "systemctl $*" >> "$G_LOG"\nexit 0\n')
schrijf(G_BIN / "mount", '#!/bin/sh\necho "mount $*" >> "$G_LOG"\n'
        '[ -f "$G_DIR/mount-fails" ] && exit 32\n'
        'uuid=$(awk -v t="$1" \'$2==t && $1 ~ /^UUID=/ {sub(/^UUID=/,"",$1); print tolower($1); exit}\' "$BUGOS_ETC/fstab")\n'
        'dev=$(awk -v u="$uuid" \'$1==u {print $2}\' "$G_DIR/devices")\n'
        '[ -n "$dev" ] || exit 1\n'
        'echo "90 30 0:77 / $1 rw - ext4 $dev rw" >> "$BUGOS_PROC/self/mountinfo"\n'
        'mkdir -p "$1/lost+found"\nexit 0\n')
schrijf(G_BIN / "umount", '#!/bin/sh\necho "umount $*" >> "$G_LOG"\n'
        '[ -f "$G_DIR/busy" ] && { echo "umount: $1: target is busy." >&2; exit 32; }\n'
        'grep -v " $1 " "$BUGOS_PROC/self/mountinfo" > "$BUGOS_PROC/self/mountinfo.new"\n'
        'mv "$BUGOS_PROC/self/mountinfo.new" "$BUGOS_PROC/self/mountinfo"\n'
        'rmdir "$1/lost+found" 2>/dev/null\nexit 0\n')
for _p in ("systemctl", "mount", "umount"):
    (G_BIN / _p).chmod(0o755)
G_FSTAB_BASIS = ("UUID=uuid-system / btrfs subvol=root,ro 0 0\nUUID=uuid-nvme0n1p2 /boot ext4 defaults 1 2\n"
                 "UUID=uuid-nvme0n1p1 /boot/efi vfat umask=0077 0 2\n")


def g_drives(games_plek=None, stuff_plek=None) -> list:
    """The drives for the helper: BugOS on the NVMe; 'Games' (ext4), NTFS, exFAT, 'My Stuff!' (btrfs), a drive /etc/fstab
    names for something else (ext4), all inside the computer; and a USB stick with ext4."""
    return [
        schijf("nvme0n1", [deel("nvme0n1p3", "btrfs", ["/sysroot", "/var"], 997 * 10**9, uuid="uuid-system")],
               10**12, tran="nvme"),
        schijf("sdc", [deel("sdc1", "ext4", games_plek, 2 * 10**12, label="Games", uuid=GAMES_UUID)], 2 * 10**12,
               rota=True),
        schijf("sdd", [deel("sdd1", "ntfs", None, 10**12, BASIC, label="Films", uuid="5555")], 10**12, rota=True),
        schijf("sde", [deel("sde1", "exfat", None, 10**12, BASIC, label="Exfat", uuid="6666-7777")], 10**12),
        schijf("sdf", [deel("sdf1", "btrfs", stuff_plek, 10**12, label="My Stuff!",
                            uuid="2222aaaa-0000-4000-8000-000000000002")], 10**12),
        schijf("sdg", [deel("sdg1", "ext4", None, 10**12, label="Backup", uuid="3333bbbb-0000-4000-8000-000000000003")],
               10**12),
        schijf("sdb", [deel("sdb1", "ext4", None, 64 * 10**9, label="STICKY", uuid="4444cccc-0000-4000-8000-00000000000"
                            "4")], 64 * 10**9, tran="usb", los=True),
    ]


def g_zet(games_plek=None, stuff_plek=None, fstab: str | None = None) -> None:
    """Set the fake computer: what lsblk says, what is mounted (mountinfo) and /etc/fstab."""
    (G / "lsblk.json").write_text(json.dumps({"blockdevices": g_drives(games_plek, stuff_plek)}))
    regels = ["31 30 259:3 / /sysroot rw - btrfs /dev/nvme0n1p3 rw", "32 30 259:3 / /var rw - btrfs /dev/nvme0n1p3 rw"]
    if games_plek:
        regels.append(f"50 30 8:33 / {games_plek} rw - ext4 /dev/sdc1 rw")
    if stuff_plek:
        regels.append(f"51 30 8:81 / {stuff_plek} rw - btrfs /dev/sdf1 rw")
    schrijf(G_PROC / "self" / "mountinfo", "\n".join(regels) + "\n")
    schrijf(G_PROC / "swaps", "Filename\n")
    if fstab is not None:
        schrijf(G_ETC / "fstab", fstab)
    G_LOG.write_text("")


def spel(*args: str, uid: str | None = str(_wie.pw_uid)) -> tuple[int, str]:
    env = {**os.environ, "BUGOS_PYTHON": str(LIB), "BUGOS_MEDIA": str(G_MEDIA), "BUGOS_PROC": str(G_PROC),
           "BUGOS_ETC": str(G_ETC), "BUGOS_LSBLK": str(G / "lsblk.json"), "BUGOS_VARMNT": str(G_VARMNT),
           "BUGOS_SYSTEMCTL": str(G_BIN / "systemctl"), "BUGOS_MOUNT": str(G_BIN / "mount"),
           "BUGOS_UMOUNT": str(G_BIN / "umount"), "G_LOG": str(G_LOG), "G_DIR": str(G)}
    env.pop("PKEXEC_UID", None)
    if uid is not None:
        env["PKEXEC_UID"] = uid
    p = subprocess.run([sys.executable, "-I", str(SPEL), *args], capture_output=True, text=True, env=env, timeout=30)
    return p.returncode, p.stdout + p.stderr


def g_log() -> list[str]:
    return G_LOG.read_text().splitlines()


G_DOEL = f"{G_VARMNT}/Games"
G_REGEL = f"UUID={GAMES_UUID} {G_DOEL} ext4 defaults,nofail,x-systemd.device-timeout=10s 0 2"
# 1. on: the owner's drive, open in Files at /run/media/<name>/Games.
g_zet(games_plek=str(G_GEBRUIKER / "Games"), fstab=G_FSTAB_BASIS)
(G_GEBRUIKER / "Games").mkdir(exist_ok=True)
_aan = spel("on", "/dev/sdc1", _wie.pw_name)
_fstab = (G_ETC / "fstab").read_text()
_regels = _fstab.splitlines()
klopt(_aan[0] == 0 and f"OK {G_DOEL}" in _aan[1], f"'Use for games' on the ext4 drive works and says where ({_aan})")
klopt(_fstab.startswith(G_FSTAB_BASIS) and _regels[3].startswith("# bugos-games") and _regels[4] == G_REGEL
      and len(_regels) == 5 and sum(GAMES_UUID in r for r in _regels) == 1,
      f"fstab: the old lines untouched, then the marker on its own line, then exactly one line by UUID with nofail, "
      f"the device timeout, ext4 and pass 2 ({_regels[3:]})")
klopt((G_ETC / "fstab.bugos-backup").read_text() == G_FSTAB_BASIS
      and not any(p.name.startswith(".fstab") for p in G_ETC.iterdir()),
      "fstab: the previous version is kept in fstab.bugos-backup, no temporary file left")
klopt(g_log() == [f"umount {G_GEBRUIKER / 'Games'}", "systemctl daemon-reload", f"mount {G_DOEL}"],
      f"closed where udisks opened it, daemon-reload, then opened at /var/mnt/Games ({g_log()})")
_g_st = os.stat(G_DOEL)
klopt(_g_st.st_uid == _wie.pw_uid and _g_st.st_gid == _wie.pw_gid and _g_st.st_mode & 0o700 == 0o700
      and (os.getuid() != 0 or os.stat(f"{G_DOEL}/lost+found").st_uid == 0),
      "only the top folder is given to the user; lost+found stays the administrator's")
# 2. Again: nothing changes (now lsblk sees it at /var/mnt/Games, as after a restart).
g_zet(games_plek=G_DOEL)
_nog = spel("on", "/dev/sdc1", _wie.pw_name)
klopt(_nog[0] == 0 and (G_ETC / "fstab").read_text() == _fstab and "mount" not in " ".join(g_log())
      and "umount" not in " ".join(g_log()),
      f"running it again changes nothing: no second line, nothing closed or opened ({_nog}, {g_log()})")
# 3. The owner did it by hand first: that line (without the marker) is used, never a second one.
shutil.rmtree(G_DOEL)
_hand = G_FSTAB_BASIS + G_REGEL + "\n"
g_zet(fstab=_hand)
_h = spel("on", "/dev/sdc1", _wie.pw_name)
klopt(_h[0] == 0 and (G_ETC / "fstab").read_text() == _hand and f"mount {G_DOEL}" in g_log(),
      f"a line written by hand for this drive under /var/mnt is reused as it is, and the drive opened ({_h}, {g_log()})")
# 4. By its folder in /run/media, btrfs, and the name from the label ('My Stuff!' -> My-Stuff), taken -> My-Stuff-2.
(G_VARMNT / "My-Stuff").mkdir(exist_ok=True)
schrijf(G_VARMNT / "My-Stuff" / "something", "x")
(G_GEBRUIKER / "MyStuff").mkdir(exist_ok=True)
g_zet(stuff_plek=str(G_GEBRUIKER / "MyStuff"), fstab=G_FSTAB_BASIS)
_b = spel("on", str(G_GEBRUIKER / "MyStuff"), _wie.pw_name)
_b_regels = (G_ETC / "fstab").read_text().splitlines()
klopt(_b[0] == 0 and _b_regels[-1] == f"UUID=2222aaaa-0000-4000-8000-000000000002 {G_VARMNT}/My-Stuff-2 btrfs "
      "defaults,nofail,x-systemd.device-timeout=10s 0 0" and f"umount {G_GEBRUIKER / 'MyStuff'}" in g_log(),
      f"btrfs, by its folder: a safe name from the label, a free one when it is taken, pass 0 ({_b}, {_b_regels[-1:]})")
# 5. What it refuses (and then fstab stays as it was, nothing is closed or opened).
g_zet(fstab=G_FSTAB_BASIS + "UUID=3333bbbb-0000-4000-8000-000000000003 /data ext4 defaults 0 2\n")
_voor_fstab = (G_ETC / "fstab").read_text()
_nee = {"system drive": spel("on", "/dev/nvme0n1p3", _wie.pw_name), "/": spel("on", "/", _wie.pw_name),
        "USB stick": spel("on", "/dev/sdb1", _wie.pw_name), "NTFS": spel("on", "/dev/sdd1", _wie.pw_name),
        "exFAT": spel("on", "/dev/sde1", _wie.pw_name), "in fstab": spel("on", "/dev/sdg1", _wie.pw_name),
        "not through pkexec": spel("on", "/dev/sdc1", _wie.pw_name, uid=None),
        "as root": spel("on", "/dev/sdc1", "root", uid="0"), "another user": spel("on", "/dev/sdc1", "root"),
        "no such drive": spel("on", "/dev/sdz9", _wie.pw_name), "wrong use": spel("on", "/dev/sdc1"),
        "relative": spel("off", "sdc1")}
klopt(all(code != 0 for code, _ in _nee.values()) and (G_ETC / "fstab").read_text() == _voor_fstab
      and not any(r.startswith(("mount", "umount")) for r in g_log()),
      f"refused, and nothing changed: {({k: v[0] for k, v in _nee.items()})}")
klopt(_nee["system drive"][0] == 1 and "[system]" in _nee["system drive"][1] and _nee["/"][0] == 1
      and "[removable]" in _nee["USB stick"][1] and "bad idea" in _nee["USB stick"][1]
      and "[fstab]" in _nee["in fstab"][1] and _nee["wrong use"][0] == 2 and _nee["relative"][0] == 2,
      f"each refusal says why: the system drive, a USB stick (not always there), fstab for something else "
      f"({_nee['system drive'][1].strip()!r}, {_nee['USB stick'][1].strip()!r})")
klopt(_nee["NTFS"][0] == 3 and _nee["exFAT"][0] == 3 and "[not-linux]" in _nee["NTFS"][1]
      and "Linux drive format" in _nee["exFAT"][1],
      f"NTFS and exFAT: their own exit code (3), so the window offers to erase it as a Linux drive ({_nee['NTFS']})")
# 6. off: only our own line (and its marker) goes; busy: nothing changes.
_ander = "UUID=3333bbbb-0000-4000-8000-000000000003 /data ext4 defaults 0 2\n"
_met = G_FSTAB_BASIS + _fstab[len(G_FSTAB_BASIS):] + _ander
g_zet(games_plek=G_DOEL, fstab=_met)
schrijf(G / "busy", "")
_bezet = spel("off", "/dev/sdc1")
(G / "busy").unlink()
klopt(_bezet[0] == 4 and "close Steam first" in _bezet[1] and (G_ETC / "fstab").read_text() == _met,
      f"off while Steam still uses it: 'close Steam first' (exit 4) and fstab unchanged ({_bezet})")
Path(G_DOEL).mkdir(exist_ok=True)
G_LOG.write_text("")
_uit = spel("off", "/dev/sdc1")
klopt(_uit[0] == 0 and (G_ETC / "fstab").read_text() == G_FSTAB_BASIS + _ander
      and g_log() == [f"umount {G_DOEL}", "systemctl daemon-reload"] and not os.path.exists(G_DOEL),
      f"off: closed, only our line and its marker removed (every other line stays), daemon-reload, the empty folder "
      f"gone ({_uit}, {g_log()})")
_weer = spel("off", "/dev/sdc1")
klopt(_weer[0] == 0 and (G_ETC / "fstab").read_text() == G_FSTAB_BASIS + _ander,
      "off again: nothing to undo, nothing changes")
g_zet(fstab=_hand + _ander)
_h_uit = spel("off", G_DOEL)
klopt(_h_uit[0] == 0 and (G_ETC / "fstab").read_text() == G_FSTAB_BASIS + _ander,
      f"off also removes the owner's hand-written line of exactly BugOS's shape (UUID, /var/mnt, nofail) ({_h_uit})")
_eigen = G_FSTAB_BASIS + f"UUID={GAMES_UUID} {G_DOEL} ext4 defaults 0 2\n"
g_zet(fstab=_eigen)
_niet = spel("off", "/dev/sdc1")
klopt(_niet[0] == 5 and "[not-ours]" in _niet[1] and (G_ETC / "fstab").read_text() == _eigen,
      f"a hand-written line of another shape (no nofail) is left as it is, with the reason (exit 5) ({_niet})")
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

import bugos_disks_venster as dv  # noqa: E402

venster = dv.maak_venster()
venster.resize(900, 760)
venster.show()
app.processEvents()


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
_log = LOG.read_text().splitlines()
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
klopt(LOG.read_text() == "", f"Disks: erase, format, delete or a new partition on the system drive run nothing "
                             f"({LOG.read_text()!r})")
# The last check stops it when the old system does not close (udisksctl says OK, lsblk still sees it open).
NA_DICHT.write_text(json.dumps({"blockdevices": eigenaar()}))
LOG.write_text("")
venster.wis_station(dk.stations()[1])
wacht_tot(lambda: not venster.bezig, 15)
_log = LOG.read_text().splitlines()
klopt(_log == ["udisksctl unmount -b /dev/sda3"],
      f"Disks: if the old system is still open after closing, the last check stops everything ({_log})")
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

# ============================================================ 7. 'Use for games' in Disks and Files ===
# The owner's drive after he did it by hand: 'Games' (sdc1) open at /var/mnt/Games from his own fstab line. Next to it
# 'Spare' (ext4, open for you in /run/media) and 'Films' (NTFS, closed), both inside the computer. Fake pkexec and
# flatpak write down what they were asked; flatpak says Steam and Lutris are installed (Heroic is not).
print("== Use for games: Disks and Files")
import bugos_games_drive as gd  # noqa: E402

gd.HELPER = str(SPEL)   # 'that is not possible here' checks that the helper is installed
FP_LOG, PK_LOG, STEAM_LOOPT = TMP / "flatpak.log", TMP / "pkexec.log", TMP / "steam-runs"
schrijf(BIN / "flatpak", '#!/bin/sh\necho "flatpak $*" >> "$NEP_FLATPAK_LOG"\ncase "$1" in\n'
        '  list) printf "org.mozilla.firefox\\ncom.valvesoftware.Steam\\nnet.lutris.Lutris\\n" ;;\n'
        '  ps) [ -f "$NEP_STEAM" ] && echo com.valvesoftware.Steam ;;\nesac\nexit 0\n')
schrijf(BIN / "pkexec", '#!/bin/sh\necho "pkexec $*" >> "$NEP_PKEXEC_LOG"\n'
        'if [ -f "$NEP_PKEXEC_BUSY" ]; then echo "bugos-drive-games: [busy] close Steam first" >&2; exit 4; fi\n'
        'if [ "$2" = on ]; then echo "OK /var/mnt/Spare"; else echo "OK $3"; fi\nexit 0\n')
for _p in ("flatpak", "pkexec"):
    (BIN / _p).chmod(0o755)
os.environ.update(NEP_FLATPAK_LOG=str(FP_LOG), NEP_PKEXEC_LOG=str(PK_LOG), NEP_STEAM=str(STEAM_LOOPT),
                  NEP_PKEXEC_BUSY=str(TMP / "pkexec-busy"))
(MEDIA / "Spare").mkdir(exist_ok=True)
_games_lijst = eigenaar(extra=[
    schijf("sdc", [deel("sdc1", "ext4", "/var/mnt/Games", 2 * 10**12, label="Games", uuid=GAMES_UUID)], 2 * 10**12,
           rota=True),
    schijf("sdd", [deel("sdd1", "ntfs", None, 10**12, BASIC, label="Films", uuid="5555")], 10**12, rota=True),
    schijf("sde", [deel("sde1", "ext4", MEDIA / "Spare", 10**12, label="Spare", uuid="6666aaaa-0000-4000-8000-"
                        "000000000006")], 10**12, rota=False),
])
zet_lsblk(_games_lijst)
_mi_oud = (PROC / "self" / "mountinfo").read_text()
schrijf(PROC / "self" / "mountinfo", _mi_oud + "60 30 8:33 / /var/mnt/Games rw - ext4 /dev/sdc1 rw\n"
        f"61 30 8:65 / {MEDIA}/Spare rw - ext4 /dev/sde1 rw\n")
_fstab_oud = (ETC / "fstab").read_text()
OWNER_LINE = f"UUID={GAMES_UUID} /var/mnt/Games ext4 defaults,nofail,x-systemd.device-timeout=10s 0 2\n"
schrijf(ETC / "fstab", _fstab_oud + OWNER_LINE)

# The launchers, as you.
FP_LOG.write_text("")
_gegeven = gd.grant("/var/mnt/Games")
_fp = FP_LOG.read_text().splitlines()
klopt(_gegeven == ["Steam", "Lutris"]
      and "flatpak override --user --filesystem=/var/mnt/Games com.valvesoftware.Steam" in _fp
      and "flatpak override --user --filesystem=/var/mnt/Games net.lutris.Lutris" in _fp
      and not any("heroic" in r for r in _fp),
      f"the folder is given to the installed launchers only (Steam, Lutris; Heroic is not installed) ({_fp})")
FP_LOG.write_text("")
gd.grant("/var/mnt/Games", aan=False)
_fp = FP_LOG.read_text().splitlines()
klopt([r for r in _fp if "override" in r] == [
    "flatpak override --user --nofilesystem=/var/mnt/Games com.valvesoftware.Steam",
    "flatpak override --user --nofilesystem=/var/mnt/Games net.lutris.Lutris"],
      f"'Stop using for games' takes it back from the same launchers ({_fp})")
klopt(not gd.steam_running() and (schrijf(STEAM_LOOPT, ""), gd.steam_running())[1]
      and "Steam > Exit" in gd.done_text("/var/mnt/Games", ["Steam"], True)
      and "Settings > Storage > Add drive > choose Games" in gd.done_text("/var/mnt/Games", ["Steam"], False),
      "a running Steam is seen (flatpak ps): then 'quit Steam fully (Steam > Exit)'; and always the next step")
STEAM_LOOPT.unlink()

# The model: the games drive is shown as what it is, with its state, and stays protected.
_gs = {st.pad: st for st in dk.stations()}
_games_st = _gs.get("/dev/sdc")
_games_d = _games_st.delen[0] if _games_st else None
klopt(_games_st is not None and not _games_st.systeem and _games_st.naam not in ("System drive",)
      and _games_d.naam == "Games" and _games_d.games is not None
      and _games_d.games.mountpoint == "/var/mnt/Games" and not _games_d.games.marked and _games_d.games.removable,
      f"Disks: the games drive is not 'the system drive'; its part is 'Games' with its fstab line (the owner's own, "
      f"unmarked, of BugOS's shape) ({_games_st and _games_st.naam}, {_games_d})")
_gr = {"format": dk.deel_bezwaar(_games_st.ruw, _games_d.ruw), "erase": dk.wis_station_bezwaar(_games_st.ruw)[0],
       "rename/close": dk.beheer_bezwaar(_games_st.ruw, _games_d.ruw),
       "Files erase": bfs.wis_bezwaar(bd.Schijf("/dev/sdc1", "Games", "intern", "/dev/sdc", "/dev/sdc1"))}
klopt(all(_gr.values()) and all("games" in _gr[k] for k in ("format", "erase", "rename/close"))
      and "Stop using for games" in bfs.bezwaar_uitleg(_gr["format"]),
      f"the games drive is never formatted, erased, renamed or closed; Disks says 'Stop using for games' first ({_gr})")
klopt(dk.games_bezwaar(_gs["/dev/sde"].ruw, _gs["/dev/sde"].delen[0].ruw) == ""
      and dk.games_bezwaar(_gs["/dev/sdd"].ruw, _gs["/dev/sdd"].delen[0].ruw) == "not-linux"
      and dk.games_bezwaar(_gs["/dev/sdb"].ruw, _gs["/dev/sdb"].delen[0].ruw) == "removable"
      and dk.games_bezwaar(_gs["/dev/nvme0n1"].ruw, _gs["/dev/nvme0n1"].delen[2].ruw) == "system",
      "may it become a games drive: 'Spare' yes, NTFS not-linux, the stick removable, BugOS's own part system")

# The Disks window.
venster = dv.maak_venster()
venster.show()
app.processEvents()
_gm = teksten(venster.deel_menu(_games_st, _games_d))
klopt(_gm.get("Stop using for games") is True and _gm.get("Ready for games (opens at startup)") is False
      and _gm.get("Format…") is False and _gm.get("Rename…") is False and _gm.get("Close") is False
      and "Use for games…" not in _gm and "Open at sign-in" not in _gm,
      f"Disks: the games drive's menu: its state, 'Stop using for games'; format, rename and close are off ({_gm})")
klopt(teksten(venster.station_menu(_games_st)).get("Erase the whole drive…") is False,
      "Disks: erasing the whole games drive is off")
_rij = venster.findChild(dv.QFrame, "deel:/dev/sdc1")
klopt(_rij is not None and "Ready for games (opens at startup)" in _rij.accessibleName(),
      f"Disks: the row says 'Ready for games (opens at startup)' ({_rij and _rij.accessibleName()!r})")
_spare_st, _films_st = _gs["/dev/sde"], _gs["/dev/sdd"]
klopt(teksten(venster.deel_menu(_spare_st, _spare_st.delen[0])).get("Use for games…") is True
      and teksten(venster.deel_menu(_films_st, _films_st.delen[0])).get("Use for games…") is True
      and teksten(venster.deel_menu(_stick_st, _stick_st.delen[0])).get("Use for games…") is not True,
      "Disks: 'Use for games…' for an ext4 drive and an NTFS drive inside the computer, not for a USB stick")
# NTFS: explain, and offer the format question (never the helper).
_geformatteerd: list = []
_vragen_d: list = []
dv.vraag_ja = lambda _o, titel, tekst, ja, *a, **k: (_vragen_d.append((titel, tekst, ja)), True)[1]
venster.formatteer = lambda st, dl, *a: _geformatteerd.append(dl.pad)
PK_LOG.write_text("")
venster.gebruik_voor_games(_films_st, _films_st.delen[0])
klopt(_geformatteerd == ["/dev/sdd1"] and "Linux drive format" in _vragen_d[0][1] and "deletes everything"
      in _vragen_d[0][1] and PK_LOG.read_text() == "",
      f"Disks: NTFS: 'Steam games need a Linux drive format…', then the format question; the helper is not asked "
      f"({_vragen_d[:1]})")
# Use for games on 'Spare': the helper through pkexec, then the launchers, then the next step.
FP_LOG.write_text("")
schrijf(STEAM_LOOPT, "")
venster.gebruik_voor_games(_spare_st, _spare_st.delen[0])
klopt(wacht_tot(lambda: not venster.bezig, 15), "Disks: 'Use for games' finishes")
STEAM_LOOPT.unlink()
_pk = PK_LOG.read_text().splitlines()
_fp = FP_LOG.read_text()
_md = venster.melding.tekst.text()
klopt(_pk == [f"pkexec {SPEL} on /dev/sde1 {pwd.getpwuid(os.getuid()).pw_name}"]
      and "--filesystem=/var/mnt/Spare com.valvesoftware.Steam" in _fp
      and "--filesystem=/var/mnt/Spare net.lutris.Lutris" in _fp,
      f"Disks: the helper with the drive and you, then Steam and Lutris get /var/mnt/Spare ({_pk}, {_fp!r})")
klopt("Steam > Exit" in _md and "In Steam: Settings > Storage > Add drive > choose Spare." in _md,
      f"Disks: then the next step in plain words, and to restart Steam because it is running ({_md!r})")
# Stop using for games: busy first (Steam still open), then for real.
PK_LOG.write_text("")
FP_LOG.write_text("")
LOG.write_text("")
schrijf(TMP / "pkexec-busy", "")
venster.stop_games(_games_st, _games_d)
wacht_tot(lambda: not venster.bezig, 15)
(TMP / "pkexec-busy").unlink()
klopt("Close Steam first" in venster.melding.tekst.text() and "override" not in FP_LOG.read_text(),
      f"Disks: stop while Steam uses it: 'Close Steam first', and the launchers keep the folder "
      f"({venster.melding.tekst.text()!r})")
PK_LOG.write_text("")
venster.stop_games(_games_st, _games_d)
wacht_tot(lambda: not venster.bezig, 15)
klopt(PK_LOG.read_text().splitlines() == [f"pkexec {SPEL} off /var/mnt/Games"]
      and "--nofilesystem=/var/mnt/Games com.valvesoftware.Steam" in FP_LOG.read_text()
      and "udisksctl mount -b /dev/sdc1 --no-user-interaction" in LOG.read_text()
      and "no longer a games drive" in venster.melding.tekst.text(),
      f"Disks: stop: the helper with the folder, the launchers lose it, the drive opens for you again "
      f"({PK_LOG.read_text()!r}, {venster.melding.tekst.text()!r})")
# A hand-written line of another shape: explained, never sent to the helper.
schrijf(ETC / "fstab", _fstab_oud + f"UUID={GAMES_UUID} /var/mnt/Games ext4 defaults 0 2\n")
_vreemd = dk.vind(dk.stations(), "/dev/sdc1")
PK_LOG.write_text("")
venster.stop_games(*_vreemd)
klopt(_vreemd[1].games is not None and not _vreemd[1].games.removable and PK_LOG.read_text() == ""
      and "by hand" in venster.melding.tekst.text(),
      f"Disks: a games line BugOS did not write and of another shape: left as it is, and said why "
      f"({venster.melding.tekst.text()!r})")
schrijf(ETC / "fstab", _fstab_oud + OWNER_LINE)
venster.close()

# Files: the games drive in the sidebar, its menu, and the same flow.
zet_lsblk(_games_lijst)
files = bf.Bestanden()
files.show()
files.vul_zijbalk()
_fg = files.schijf("/dev/sdc1")
_fs = files.schijf("/dev/sde1")
klopt(_fg is not None and _fg.naam == "Games" and _fg.icoon == "spel" and _fg.games == "/var/mnt/Games"
      and _fg.wortel == "/var/mnt/Games" and "Ready for games (opens at startup)" in files.schijf_uitleg(_fg),
      f"Files: the games drive is 'Games' with the game controller icon and 'Ready for games' "
      f"({_fg and (_fg.naam, _fg.icoon, files.schijf_uitleg(_fg))})")
_fgm = teksten(files.schijf_menu(_fg)) if _fg else {}
klopt(_fgm.get("Stop using for games") is True and "Erase (delete everything)…" not in _fgm
      and _fgm.get("Rename…") is False and _fgm.get("Check and repair") is False
      and "Make it mine" not in _fgm and "Use for games…" not in _fgm and not bfs.kan_eigen_maken(_fg),
      f"Files: the games drive's menu has 'Stop using for games'; no erase, no 'Make it mine', rename and repair off "
      f"({_fgm})")
klopt(_fs is not None and teksten(files.schijf_menu(_fs)).get("Use for games…") is True
      and "Use for games…" not in teksten(files.schijf_menu(files.schijf("/dev/sdb1"))),
      "Files: 'Use for games…' on an internal ext4 drive, not on a USB stick")
klopt(bd.auto_open_stappen([_fg, _fs]) == [] and bd.auto_open_stappen(
    [bd.Schijf("/dev/sdc1", "Games", "intern", "/dev/sdc", "/dev/sdc1", fs="ext4", games="/var/mnt/Games")]) == [],
      "Files: a games drive is never opened at sign-in by udisks (the system opens it at startup)")
files.vraag_ja = lambda titel, uitleg, ja, *a, **k: True
PK_LOG.write_text("")
FP_LOG.write_text("")
files.gebruik_voor_games(_fs)
klopt(wacht_tot(lambda: not files.bezig, 15), "Files: 'Use for games' finishes")
_mf = files.melding.tekst.text()
klopt(PK_LOG.read_text().splitlines() == [f"pkexec {SPEL} on /dev/sde1 {pwd.getpwuid(os.getuid()).pw_name}"]
      and "--filesystem=/var/mnt/Spare com.valvesoftware.Steam" in FP_LOG.read_text()
      and "choose Spare" in _mf and "Steam > Exit" not in _mf,
      f"Files: the helper, the launchers, and the next step (Steam is not running: no restart needed) ({_mf!r})")
PK_LOG.write_text("")
FP_LOG.write_text("")
LOG.write_text("")
files.stop_games(files.schijf("/dev/sdc1"))
wacht_tot(lambda: not files.bezig, 15)
klopt(PK_LOG.read_text().splitlines() == [f"pkexec {SPEL} off /var/mnt/Games"]
      and "--nofilesystem=/var/mnt/Games" in FP_LOG.read_text()
      and "udisksctl mount -b /dev/sdc1 --no-user-interaction" in LOG.read_text()
      and "no longer a games drive" in files.melding.tekst.text(),
      f"Files: 'Stop using for games' ({PK_LOG.read_text()!r}, {files.melding.tekst.text()!r})")
_files_ntfs = files.schijf("/dev/sdd1")
_gestart: list = []
bfs.start = lambda *a: _gestart.append(a)
PK_LOG.write_text("")
files.gebruik_voor_games(_files_ntfs)
klopt(_gestart == [("bugos-disks",)] and PK_LOG.read_text() == "",
      f"Files: NTFS: explains and opens Disks to format it; the helper is not asked ({_gestart})")
files.close()

shutil.rmtree(TMP, ignore_errors=True)
print()
print(f"{fouten} failure(s).")
sys.exit(1 if fouten else 0)
