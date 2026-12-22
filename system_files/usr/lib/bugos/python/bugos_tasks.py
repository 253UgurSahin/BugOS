"""BugOS Taakbeheer: wat doet je computer? (zonder extra onderdelen; alles komt uit /proc en /sys)

Programma's worden per app gegroepeerd zoals KDE ze start: elk programma draait in zijn
eigen systemd-groep (bijvoorbeeld app-org.mozilla.firefox-1234.scope). Zo hoort alles van
Firefox bij elkaar, ook de losse tabbladen.

Voor tests en foto's kan een nep-/proc gebruikt worden: BUGOS_PROC=/pad/naar/proc.

Namen van apps en 'Opstarten' komen uit de .desktop-bestanden: dat staat in bugos_desktop.

De pagina Details (voor wie helpt) toont elk proces los: details() maakt de regels, beeindig() stopt er een. Een
proces van een ander (root, een ander account) kan niemand hier stoppen: dat weigert de kernel zelf al.

The advanced views (Processes, Performance details, App history, Users, Services) read their data here too: per-core
processor times, every disk and network adapter on its own, graphics cards (amdgpu through /sys, Nvidia through
nvidia-smi), disk use per process (/proc/<pid>/io, only readable for your own processes), process trees, priority
(the weight of a program's systemd unit) and the systemd services. Tests point BUGOS_PROC, BUGOS_SYS and
BUGOS_SYSTEMCTL at fakes.
"""

from __future__ import annotations

import json
import math
import os
import pwd
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import TAAL, t
from bugos_desktop import (  # noqa: F401  (doorgeven: Taakbeheer haalt dit uit bugos_tasks)
    _APPS, ALLEEN_UIT, Opstart, app_info, app_mappen, config_thuis, lees_bureaublad, met_hidden, mooie_naam,
    opstart_lijst, schrijf_veilig, systeem_autostart, vertaald, zet_opstart,
)
from bugos_drives import mooie_maat as maat



class Commands:
    """The commands of a window that can wait for a person (a password) or for a service. They run on its background
    threads; stop() ends them when the window closes, because nobody waits for the answer any more."""

    def __init__(self) -> None:
        self.stopped = False
        self._lock = threading.Lock()
        self._running: list[subprocess.Popen] = []

    def run(self, command: list[str], timeout: float) -> tuple[int, str]:
        """(exit code, what it said). Raises OSError or subprocess.SubprocessError, like subprocess.run."""
        with self._lock:
            if self.stopped:
                raise subprocess.SubprocessError("the window is closed")
            p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self._running.append(p)
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            raise
        finally:
            with self._lock:
                self._running.remove(p)
        return p.returncode, (err or out or "").strip()

    def stop(self) -> None:
        with self._lock:
            self.stopped = True
            for p in self._running:
                try:
                    p.terminate()
                except OSError:
                    pass   # pkexec with the password already runs as root; it is ready in a moment


PF_KTHREAD = 0x00200000  # een stukje van de kernel zelf, geen programma
PAGINA = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
CLK_TCK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100   # processor 'ticks' per second
SCHIJF_NAAM = re.compile(r"^(sd[a-z]+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|nvme\d+n\d+|mmcblk\d+)$")
APP_EENHEID = re.compile(r"^app-(?:(?:flatpak|gnome|kde|snap|dbus)-)?(?P<id>.+?)(?:@[^.]*)?(?:-[0-9a-fA-F]+)?"
                         r"\.(?:scope|service)$")
# Hulpjes die bij het inloggen vanzelf starten (…@autostart) en geen venster hebben: geen "programma dat je
# opende", dus bij de achtergrond (anders stonden Geoclue, KDE Connect en de Xwayland-brug bij je programma's).
AUTOSTART_HULPJES = {"geoclue-demo-agent", "org.kde.kdeconnect.daemon", "org.kde.xwaylandvideobridge",
                     "xembedsniproxy", "gmenudbusmenuproxy", "kaccess", "org.kde.kunifiedpush-distributor",
                     "polkit-kde-authentication-agent-1", "powerdevil", "baloo_file", "spice-vdagent",
                     "at-spi-dbus-bus", "pam_kwallet_init", "xdg-user-dirs", "orca-autostart", "vboxclient",
                     "vmware-user", "kxkb2locale1", "org.kde.plasma-fallback-session-restore",
                     "bugos-panel", "bugos-theme", "bugos-light-mode", "bugos-open-drives", "bugos-drive-notify",
                     "bugos-invoer", "bugos-browser", "bugos-m365-bijwerken", "bugos-verhuis-apps"}
# BugOS services that run in an app-*.scope without a window: background, not "an app you opened". Captures starts
# gpu-screen-recorder in app-bugos\x2dcaptures-<n>.scope so that the screen-cast portal knows its app id.
BACKGROUND_APP_SCOPES = {"bugos-captures"}
# Onderdelen van BugOS zelf: die kun je niet per ongeluk beëindigen.
BESCHERMD = {"kwin_wayland", "kwin_x11", "plasmashell", "ksmserver", "kded6", "kded5", "plasma_session",
             "Xwayland", "systemd", "dbus-broker", "dbus-daemon", "startplasma-wayland", "startplasma-x11",
             "polkit-kde-authentication-agent-1", "xdg-desktop-portal", "xdg-desktop-portal-kde", "pipewire",
             "wireplumber", "pipewire-pulse", "bugos-task-manager", "sddm", "sddm-helper", "kwin_wayland_wrapper",
             # Het BugOS-wachtwoordvenster (polkit-agent): zonder dit vraagt niets meer om je wachtwoord.
             "bugos-wachtwoord",
             # Captures (Win+Alt+G): the service and its recorder. Settings > Captures turns them off.
             "bugos-captures", "gpu-screen-recorder",
             # The notification when you plug in a drive: starts with the session, and only then.
             "bugos-drive-notify"}
# De kernel bewaart een procesnaam (comm) in maximaal 15 tekens: "xdg-desktop-portal-kde" heet daar
# "xdg-desktop-por". Vergelijk dus op die ingekorte naam, anders herkennen we lange namen nooit.
BESCHERMD_KORT = {naam[:15] for naam in BESCHERMD}
# Ook alles wat in een eenheid van het bureaublad zelf draait (plasma-*.service) of in de inlogsessie
# (session-*.scope, daar draait startplasma) hoort bij BugOS: stoppen sluit alle vensters.
# En wat de sessie onder water nodig heeft: de berichtenbus (dbus/dbus-broker, en wat die zelf start:
# dbus-:<id>-<naam>.service), het gebruikersbeheer (init.scope: systemd --user en (sd-pam)),
# toegankelijkheid voor schermlezers (at-spi), instellingen (dconf) en de Flatpak-portalen (xdg-*).
# And every service of BugOS itself, the same ones as on Services. A game that Steam starts through BugOS (see
# bugos-steam-shortcuts) runs in a unit with such a name too, and is not a part of BugOS.
BUGOS_UNIT = r"bugos-(?!steam-game-).+"
BESCHERMDE_EENHEID = re.compile(r"^(plasma-.+\.service|session-[^/]+\.scope|init\.scope|dbus(-broker)?\.service"
                                r"|dbus-:.+\.service|at-spi-dbus-bus\.service|dconf\.service|xdg-.+\.service"
                                rf"|{BUGOS_UNIT}\.service)$")
BEKENDE_NAMEN = {  # achtergrond: gewone woorden in plaats van programmanamen
    "bugos-kiezer-portal": ("Bestanden kiezen", "Choosing files"),   # de BugOS-bestandskiezer voor apps
    "plasmashell": ("Bureaublad (Plasma)", "Desktop (Plasma)"),
    "kwin_wayland": ("Vensters (KWin)", "Windows (KWin)"),
    "pipewire": ("Geluid (PipeWire)", "Sound (PipeWire)"),
    "pipewire-pulse": ("Geluid (PipeWire)", "Sound (PipeWire)"),
    "wireplumber": ("Geluid (WirePlumber)", "Sound (WirePlumber)"),
    "baloo_file": ("Zoeken in je bestanden", "Searching your files"),
    "baloo_file_extractor": ("Zoeken in je bestanden", "Searching your files"),
    "kded6": ("KDE-diensten", "KDE services"),
    "xdg-desktop-portal": ("Portalen", "Portals"),
    "NetworkManager": ("Netwerk", "Network"),
    "bluetoothd": ("Bluetooth", "Bluetooth"),
    "cupsd": ("Printers", "Printers"),
    "flatpak-system-helper": ("Apps bijwerken (Flatpak)", "Updating apps (Flatpak)"),
    "rpm-ostree": ("BugOS bijwerken", "Updating BugOS"),
    # De kernel kort procesnamen in tot 15 tekens (comm): /usr/libexec/bugos-wachtwoord heet daar 'bugos-wachtwoor'.
    "bugos-wachtwoor": ("Wachtwoordvenster", "Password window"),
    "bugos-captures": ("Opnamen", "Captures"),
    "gpu-screen-reco": ("Opnamen", "Captures"),   # gpu-screen-recorder, cut to 15 characters
}


def proc() -> Path:
    return Path(os.environ.get("BUGOS_PROC", "/proc"))


def mijn_uid() -> int:
    """Wie ben jij (het nummer van je account)? Op één plek, zodat een test als 'gewone gebruiker' kan draaien,
    ook in een testcontainer die als root draait (review 5)."""
    return os.getuid()


def sys_map() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def lees(pad: Path) -> str:
    try:
        return pad.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ================================================================ systeem ===

def cpu_tijden() -> tuple[int, int]:
    """(bezig, totaal) in tikjes, voor alle kernen samen (uit /proc/stat)."""
    for regel in lees(proc() / "stat").splitlines():
        if regel.startswith("cpu "):
            getallen = [int(x) for x in regel.split()[1:9]]
            totaal = sum(getallen)
            rust = getallen[3] + (getallen[4] if len(getallen) > 4 else 0)
            return totaal - rust, totaal
    return 0, 0


def aantal_kernen() -> int:
    return sum(1 for r in lees(proc() / "stat").splitlines() if re.match(r"cpu\d+ ", r)) or (os.cpu_count() or 1)


def geheugen() -> tuple[int, int]:
    """(totaal, beschikbaar) in bytes (uit /proc/meminfo)."""
    waarden = {}
    for regel in lees(proc() / "meminfo").splitlines():
        delen = regel.split()
        if len(delen) >= 2 and delen[0] in ("MemTotal:", "MemAvailable:"):
            waarden[delen[0]] = int(delen[1]) * 1024
    return waarden.get("MemTotal:", 0), waarden.get("MemAvailable:", 0)


def temperatuur() -> float | None:
    """De temperatuur van de processor in graden, als de computer die doorgeeft."""
    # De echte processorsensor eerst; acpitz (de moederbord-sensor) alleen als er niets anders is. De volgorde van
    # hwmon0, hwmon1 ... verschilt per opstart, dus niet de eerste nemen die we tegenkomen (U400).
    voorkeur = ("k10temp", "zenpower", "coretemp", "cpu_thermal", "acpitz")
    gevonden: dict[str, float] = {}
    for map_ in sorted((sys_map() / "class" / "hwmon").glob("hwmon*")):
        naam = lees(map_ / "name").strip()
        if naam in voorkeur and naam not in gevonden:
            waarde = lees(map_ / "temp1_input").strip()
            if waarde.lstrip("-").isdigit():
                gevonden[naam] = int(waarde) / 1000
    return next((gevonden[n] for n in voorkeur if n in gevonden), None)


def videokaart() -> float | None:
    """Hoe druk de videokaart is (0-100), als we dat kunnen zien (AMD via /sys, Nvidia via nvidia-smi)."""
    # Alle kaarten bekijken en de drukste tonen: een laptop met AMD-processor en een Nvidia-kaart toonde anders altijd
    # de ingebouwde AMD, ook tijdens een game op de Nvidia (U406).
    waarden = [g.busy for g in gpu_stats() if g.busy is not None]
    return max(waarden) if waarden else None


# ============================================================ advanced: the whole computer, part by part ===

@dataclass
class GpuStat:
    """One graphics card on the Performance details page."""
    card: str                 # card0 (from /sys/class/drm) or nvidia0 (from nvidia-smi)
    vendor: str               # amd, intel, nvidia or ""
    busy: float | None        # 0-100, None when the driver does not tell
    vram_used: int = 0        # bytes of dedicated video memory in use (0 when unknown)
    vram_total: int = 0
    name: str = ""            # nvidia-smi gives a name; for /sys cards the window uses bugos_hardware
    slot: str = ""            # PCI address (0000:03:00.0), to match the card with bugos_hardware
    temp: float | None = None  # °C (amdgpu hwmon temp1 'edge', nvidia-smi temperature.gpu), None when unknown


GPU_VENDORS = {"0x1002": "amd", "0x8086": "intel", "0x10de": "nvidia"}


def _getal(tekst: str) -> int:
    tekst = tekst.strip()
    return int(tekst) if tekst.isdigit() else 0


def gpu_temperature(apparaat: Path) -> float | None:
    """The card's temperature in °C from its hwmon: the 'edge' sensor (temp1), as Windows' Task Manager shows."""
    for hwmon in sorted(apparaat.glob("hwmon/hwmon*")):
        waarde = lees(hwmon / "temp1_input").strip()
        if waarde.lstrip("-").isdigit():
            return int(waarde) / 1000
    return None


def gpu_stats() -> list[GpuStat]:
    """Every graphics card whose load we can see: amdgpu has gpu_busy_percent and mem_info_vram_* in /sys; Nvidia
    tells through nvidia-smi (only asked when the card is awake: waking it costs battery (U421)). Intel tells nothing
    useful, so it is left out rather than shown as 0 %."""
    kaarten: list[GpuStat] = []
    nvidia_wakker = None   # None: geen Nvidia-kaart in /sys gezien
    for kaart in sorted((sys_map() / "class" / "drm").glob("card[0-9]*")):
        if "-" in kaart.name:
            continue   # card0-HDMI-A-1 enz.: een aansluiting, geen kaart
        apparaat = kaart / "device"
        merk = lees(apparaat / "vendor").strip()
        waarde = lees(apparaat / "gpu_busy_percent").strip()
        if waarde.isdigit():
            try:
                slot = os.path.basename(os.path.realpath(apparaat))
            except OSError:
                slot = ""
            kaarten.append(GpuStat(kaart.name, GPU_VENDORS.get(merk, ""), float(waarde),
                                   _getal(lees(apparaat / "mem_info_vram_used")),
                                   _getal(lees(apparaat / "mem_info_vram_total")), "", slot,
                                   gpu_temperature(apparaat)))
        elif merk == "0x10de":
            # Een slapende Nvidia-kaart niet wakker maken met nvidia-smi (kost accu); slaapt hij, dan doet hij niets.
            wakker = lees(apparaat / "power" / "runtime_status").strip() != "suspended"
            nvidia_wakker = wakker or bool(nvidia_wakker)
    # Intel heeft geen gpu_busy_percent: dan ook geen nvidia-smi als de Nvidia-kaart slaapt (Optimus-laptop) (U421).
    if ((nvidia_wakker or (nvidia_wakker is None and not kaarten)) and os.environ.get("BUGOS_PROC") is None
            and Path("/usr/bin/nvidia-smi").exists()):
        kaarten += nvidia_stats()
    return kaarten


def nvidia_stats(uitvoer: str | None = None) -> list[GpuStat]:
    """Load, video memory, name and temperature of every Nvidia card, from nvidia-smi (uitvoer: its output, for the
    tests)."""
    if uitvoer is None:
        try:
            uitvoer = subprocess.run(["nvidia-smi", ("--query-gpu=index,utilization.gpu,memory.used,memory.total,"
                                                     "name,pci.bus_id,temperature.gpu"),
                                      "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    kaarten = []
    mib = 1024 * 1024
    for regel in (uitvoer or "").splitlines():
        delen = [d.strip() for d in regel.split(",")]
        if len(delen) < 2 or not delen[1].replace(".", "", 1).isdigit():
            continue
        gebruikt = float(delen[2]) if len(delen) > 2 and delen[2].replace(".", "", 1).isdigit() else 0.0
        totaal = float(delen[3]) if len(delen) > 3 and delen[3].replace(".", "", 1).isdigit() else 0.0
        slot = delen[5].lower() if len(delen) > 5 else ""
        if slot.count(":") == 2 and len(slot.split(":")[0]) == 8:
            slot = slot[4:]   # nvidia-smi writes 00000000:01:00.0, /sys writes 0000:01:00.0
        temp = float(delen[6]) if len(delen) > 6 and delen[6].replace(".", "", 1).isdigit() else None
        kaarten.append(GpuStat(f"nvidia{delen[0]}", "nvidia", float(delen[1]), int(gebruikt * mib), int(totaal * mib),
                               delen[4] if len(delen) > 4 else "", slot, temp))
    return kaarten


def core_times() -> list[tuple[int, int]]:
    """(busy, total) ticks per logical processor (the cpuN lines of /proc/stat), in order."""
    kernen = []
    for regel in lees(proc() / "stat").splitlines():
        if re.match(r"cpu\d+ ", regel):
            getallen = [int(x) for x in regel.split()[1:9]]
            totaal = sum(getallen)
            rust = getallen[3] + (getallen[4] if len(getallen) > 4 else 0)
            kernen.append((totaal - rust, totaal))
    return kernen


def meminfo() -> dict[str, int]:
    """Every line of /proc/meminfo; amounts in kB become bytes (counters without a unit stay as they are)."""
    waarden: dict[str, int] = {}
    for regel in lees(proc() / "meminfo").splitlines():
        delen = regel.split()
        if len(delen) >= 2 and delen[1].isdigit():
            waarden[delen[0].rstrip(":")] = int(delen[1]) * (1024 if len(delen) > 2 else 1)
    return waarden


def memory_composition(info: dict[str, int]) -> dict[str, int]:
    """How the memory is used, like the bar in Windows: in use, modified (waiting to be written to disk), standby
    (cache that is given back when a program needs it) and free. Together they make the total. In use is everything that
    the kernel does not call available, as in the rest of Task Manager; that includes shared memory (games, browsers,
    files in /tmp), although the kernel counts it in Cached too."""
    totaal, beschikbaar = info.get("MemTotal", 0), info.get("MemAvailable", 0)
    vrij = min(info.get("MemFree", 0), beschikbaar)
    gewijzigd = min(info.get("Dirty", 0) + info.get("Writeback", 0), beschikbaar - vrij)
    cache = info.get("Buffers", 0) + info.get("Cached", 0) + info.get("SReclaimable", 0) - info.get("Shmem", 0)
    return {"total": totaal, "in_use": max(totaal - beschikbaar, 0), "modified": gewijzigd,
            "standby": beschikbaar - vrij - gewijzigd, "free": vrij, "available": beschikbaar, "cached": max(cache, 0),
            "committed": info.get("Committed_AS", 0), "commit_limit": info.get("CommitLimit", 0),
            "swap_total": info.get("SwapTotal", 0), "swap_used": max(info.get("SwapTotal", 0) - info.get("SwapFree", 0), 0),
            "shared": info.get("Shmem", 0)}


def disk_counters() -> dict[str, tuple[int, int, int]]:
    """Per whole disk: (bytes read, bytes written, ms busy), from /proc/diskstats (partitions and loop devices not)."""
    schijven = {}
    for regel in lees(proc() / "diskstats").splitlines():
        d = regel.split()
        if len(d) >= 13 and SCHIJF_NAAM.match(d[2]):
            schijven[d[2]] = (int(d[5]) * 512, int(d[9]) * 512, int(d[12]))
    return schijven


@dataclass
class DiskDevice:
    """What a disk is."""
    name: str          # nvme0n1, sda
    model: str = ""
    kind: str = ""     # nvme, ssd, hdd, usb, mmc or ""
    size: int = 0      # bytes


def disk_device(naam: str) -> DiskDevice:
    """Model, type (NVMe, SSD, hard disk, USB, eMMC) and size of one disk, from /sys/block/<naam>. Never remembered: a
    USB disk gets the name of the one that was pulled out."""
    blok = sys_map() / "block" / naam
    if not blok.exists():
        blok = sys_map() / "class" / "block" / naam
    model = " ".join(lees(blok / "device" / "model").split())
    if naam.startswith("nvme"):
        soort = "nvme"
    elif naam.startswith("mmcblk"):
        soort = "mmc"
    elif lees(blok / "removable").strip() == "1":
        soort = "usb"
    elif lees(blok / "queue" / "rotational").strip() == "1":
        soort = "hdd"
    elif lees(blok / "queue" / "rotational").strip() == "0":
        soort = "ssd"
    else:
        soort = ""
    return DiskDevice(naam, model, soort, _getal(lees(blok / "size")) * 512)


def net_counters() -> dict[str, tuple[int, int]]:
    """Per real network adapter (a card, a stick, a phone, a modem, the card of a virtual machine): (bytes received,
    bytes sent), without adapters that are switched off or unplugged (operstate down). A VPN, a bridge or a container
    has no device behind it: what goes through that goes over a real adapter too, and would count twice."""
    adapters = {}
    for regel in lees(proc() / "net" / "dev").splitlines()[2:]:
        if ":" not in regel:
            continue
        naam, rest = regel.split(":", 1)
        naam = naam.strip()
        adapter = sys_map() / "class" / "net" / naam
        if not (adapter / "device").exists() or lees(adapter / "operstate").strip() == "down":
            continue
        d = rest.split()
        if len(d) >= 9:
            adapters[naam] = (int(d[0]), int(d[8]))
    return adapters


def net_wireless(naam: str) -> bool:
    """Is this adapter Wi-Fi (not a cable)?"""
    basis = sys_map() / "class" / "net" / naam
    return (basis / "wireless").exists() or (basis / "phy80211").exists()


# ============================================================= processen ===

@dataclass
class Proces:
    pid: int
    naam: str           # korte naam (comm)
    ppid: int
    tijd: int           # gebruikte processortijd in tikjes (utime + stime)
    geheugen: int       # bytes (Pss als dat kan, anders RSS)
    eigen: bool         # van jou (dan mag je hem stoppen)
    groep: str          # het cgroup-pad
    uid: int = -1       # van welk account (de echte gebruiker uit 'Uid:'), -1 als onbekend
    start: int = 0      # wanneer hij begon (tikjes na het opstarten): zo herken je een hergebruikt nummer
    staat: str = ""     # R (bezig), S (wacht), Z (zombie: al gestopt) ...
    threads: int = 0    # number of threads (field 20 of stat)
    rss: int = 0        # resident memory in bytes (shared pages counted in full)
    private: int = -1   # memory only this process uses (Private_* in smaps_rollup), -1 when not readable
    io_read: int = -1   # bytes read from disk so far (/proc/<pid>/io), -1 when not readable (not yours)
    io_write: int = -1


def _io(map_: Path) -> tuple[int, int]:
    """(read_bytes, write_bytes) from /proc/<pid>/io; (-1, -1) when it cannot be read (only your own processes)."""
    gelezen = geschreven = -1
    for regel in lees(map_ / "io").splitlines():
        if regel.startswith("read_bytes:"):
            gelezen = _getal(regel.split(":", 1)[1])
        elif regel.startswith("write_bytes:"):
            geschreven = _getal(regel.split(":", 1)[1])
    return (gelezen, geschreven) if gelezen >= 0 and geschreven >= 0 else (-1, -1)


def _groep(map_: Path) -> str:
    """The cgroup of a process, from its folder in /proc ("" when it is gone)."""
    return next((r[3:].strip() for r in lees(map_ / "cgroup").splitlines() if r.startswith("0::")), "")


def processen(pid: int | None = None) -> list[Proces]:
    """Every process, or only this one."""
    lijst = []
    mijn = mijn_uid()
    for map_ in proc().iterdir() if pid is None else [proc() / str(pid)]:
        if not map_.name.isdigit():
            continue
        stat = lees(map_ / "stat")
        if not stat or ")" not in stat:
            continue
        naam = stat[stat.find("(") + 1:stat.rfind(")")]
        rest = stat[stat.rfind(")") + 2:].split()
        if len(rest) < 22 or int(rest[6]) & PF_KTHREAD:
            continue
        # Van wie is hij? De echte gebruiker (Uid: in status), niet de eigenaar van /proc/<pid>: die is root voor
        # programma's met extra rechten (gamescope) en voor ssh-agent, ook al zijn ze van jou (U451).
        uid = next((r.split()[1] for r in lees(map_ / "status").splitlines() if r.startswith("Uid:")), "")
        try:
            uid_ = int(uid) if uid.isdigit() else map_.stat().st_uid
        except OSError:
            continue
        eigen = uid_ == mijn
        geheugen_ = 0
        prive = -1
        if eigen:
            for regel in lees(map_ / "smaps_rollup").splitlines():
                if regel.startswith("Pss:"):
                    geheugen_ = int(regel.split()[1]) * 1024
                elif regel.startswith(("Private_Clean:", "Private_Dirty:", "Private_Hugetlb:")):
                    prive = max(prive, 0) + _getal(regel.split()[1]) * 1024
        rss = int(rest[21]) * PAGINA
        if not geheugen_:
            geheugen_ = rss
        groep = _groep(map_)
        gelezen, geschreven = _io(map_)
        lijst.append(Proces(int(map_.name), naam, int(rest[1]), int(rest[11]) + int(rest[12]), geheugen_, eigen,
                            groep, uid_, int(rest[19]) if rest[19].isdigit() else 0, rest[0],
                            _getal(rest[17]), rss, prive, gelezen, geschreven))
    return lijst


def ontsnap_terug(tekst: str) -> str:
    """systemd schrijft een '-' in een naam als \\x2d: maak daar weer gewone tekens van."""
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), tekst)


def soort_van(groep: str) -> tuple[str, str, str]:
    """(soort, sleutel, eenheid) bij een cgroup-pad.

    soort: "app" (een programma dat je zelf opende), "achtergrond" (van jou, maar geen venster)
    of "systeem" (van de computer zelf)."""
    delen = [d for d in groep.split("/") if d]
    if not delen or delen[0] in ("system.slice", "init.scope", "machine.slice") or not delen[0].startswith("user"):
        eenheid = delen[1] if len(delen) > 1 else (delen[0] if delen else "kernel")
        return "systeem", eenheid, eenheid
    for deel in delen:
        if deel.startswith("app-"):
            m = APP_EENHEID.match(deel)
            if m:
                app_id = ontsnap_terug(m.group("id"))
                if ("@autostart" in deel and app_id in AUTOSTART_HULPJES) or app_id in BACKGROUND_APP_SCOPES:
                    return "achtergrond", app_id, deel
                return "app", app_id, deel
    eenheid = next((d for d in reversed(delen) if d.endswith((".service", ".scope"))), delen[-1])
    return "achtergrond", eenheid, eenheid


# ============================================================= groeperen ===

@dataclass
class Taak:
    sleutel: str
    naam: str
    icoon: str
    soort: str                     # app, achtergrond of systeem
    eenheid: str                   # de systemd-eenheid (om alles in één keer te stoppen)
    pids: list[int] = field(default_factory=list)
    processor: float = 0.0         # procent van de hele computer
    geheugen: int = 0              # bytes
    eigen: bool = False
    beschermd: bool = False        # hoort bij BugOS zelf: niet stoppen
    disk: float = 0.0              # bytes per second read + written (of the processes we may look at)
    threads: int = 0
    cpu_time: float = 0.0          # seconds of processor time of the processes running now
    disk_total: int = 0            # bytes read + written by them so far
    staat: str = ""                # "T" when every process is paused (stopped), otherwise ""


class Meter:
    """Houdt de vorige meting bij, zodat we 'hoeveel per seconde' kunnen uitrekenen."""

    def __init__(self):
        self.vorige: dict | None = None
        # De getallen van de laatste echte meting (voor een meting die te kort na de vorige komt).
        self.procent: dict[int, float] = {}
        self.snelheid = {"processor": 0.0, "schijf": 0.0, "schijf_bezig": 0.0, "binnen": 0.0, "buiten": 0.0}
        # The same for the advanced views: per core, per disk, per adapter and disk use per process.
        self.extra: dict = {"cores": [], "disks": {}, "nets": {}, "disk_pid": {}}
        self.history = AppHistory()

    def meet(self) -> dict:
        nu = time.monotonic()
        bezig, totaal = cpu_tijden()
        lijst = processen()
        kernen, schijven, adapters = core_times(), disk_counters(), net_counters()
        io = {(p.pid, p.start): p.io_read + p.io_write for p in lijst if p.io_read >= 0}
        gezien = {"tijd": nu, "bezig": bezig, "totaal": totaal,
                  "proc": {p.pid: p.tijd for p in lijst}, "cores": kernen, "disks": schijven, "nets": adapters,
                  "io": io}
        v = self.vorige or gezien
        dt = max(nu - v["tijd"], 1e-6)
        d_totaal = max(totaal - v["totaal"], 1)
        # Twee metingen vlak na elkaar (het venster komt net in beeld, en meet dan meteen opnieuw): dan zijn er te
        # weinig tikjes om eerlijk te delen, en kwam er bijvoorbeeld '300%' uit voor Taakbeheer zelf. Dan houden we
        # de getallen van de vorige meting, en meten we de volgende keer verder vanaf de oude (langere) basis.
        te_kort = self.vorige is not None and d_totaal < 10 * aantal_kernen()
        if te_kort:
            proc_procent = {p.pid: self.procent.get(p.pid, 0.0) for p in lijst}
            snel = dict(self.snelheid)
            extra = dict(self.extra)
        else:
            # Nooit meer dan de hele computer (100%), en nooit minder dan niets.
            proc_procent = {p.pid: min(max(p.tijd - v["proc"].get(p.pid, p.tijd), 0) / d_totaal * 100, 100.0)
                            for p in lijst}
            extra = self._extra(v, gezien, dt, lijst)
            disks, nets = extra["disks"].values(), extra["nets"].values()
            snel = {
                "processor": min(max((bezig - v["bezig"]) / d_totaal * 100, 0.0), 100.0) if self.vorige else 0.0,
                # All disks together, and how busy the busiest one is now.
                "schijf": sum(d["read"] + d["write"] for d in disks),
                "schijf_bezig": max((d["active"] for d in disks), default=0.0),
                "binnen": sum(n["rx"] for n in nets), "buiten": sum(n["tx"] for n in nets),
            }
        info = meminfo()
        mem_totaal, mem_vrij = info.get("MemTotal", 0), info.get("MemAvailable", 0)
        taken = groepeer(lijst, proc_procent, extra["disk_pid"])
        kaarten = gpu_stats()
        drukte = [g.busy for g in kaarten if g.busy is not None]
        regels = details(lijst, proc_procent, taken, extra["disk_pid"])
        uitslag = {
            **snel,
            "geheugen_totaal": mem_totaal, "geheugen_gebruikt": max(mem_totaal - mem_vrij, 0),
            "temperatuur": temperatuur(), "videokaart": max(drukte) if drukte else None,
            "taken": taken,
            "processen": regels,
            # Advanced views: per core, every disk and adapter, the graphics cards, the memory in parts.
            "cores": extra["cores"], "disks": extra["disks"], "nets": extra["nets"], "gpus": kaarten,
            "memory": memory_composition(info), "threads": sum(p.threads for p in lijst),
            "history": self.history.update(taken, lijst),
        }
        if not te_kort:
            self.vorige = gezien
            self.procent, self.snelheid, self.extra = proc_procent, snel, extra
        return uitslag

    def _extra(self, v: dict, nu: dict, dt: float, lijst: list[Proces]) -> dict:
        """Per core (percent), per disk (read and write per second, percent of the time busy), per adapter (received
        and sent per second) and per process the disk use per second (-1: not readable, not yours)."""
        eerste = self.vorige is None
        kernen = []
        for i, (bezig, totaal) in enumerate(nu["cores"]):
            oud = v["cores"][i] if i < len(v["cores"]) and not eerste else (bezig, totaal)
            kernen.append(min(max((bezig - oud[0]) / max(totaal - oud[1], 1) * 100, 0.0), 100.0))
        schijven = {}
        for naam, (lezen, schrijven, ms) in nu["disks"].items():
            oud = v["disks"].get(naam, (lezen, schrijven, ms))
            schijven[naam] = {"read": max((lezen - oud[0]) / dt, 0.0), "write": max((schrijven - oud[1]) / dt, 0.0),
                              "active": 0.0 if eerste else min(max((ms - oud[2]) / (dt * 1000) * 100, 0.0), 100.0)}
        adapters = {}
        for naam, (binnen, buiten) in nu["nets"].items():
            oud = v["nets"].get(naam, (binnen, buiten))
            adapters[naam] = {"rx": max((binnen - oud[0]) / dt, 0.0), "tx": max((buiten - oud[1]) / dt, 0.0)}
        per_proces = {}
        for p in lijst:
            sleutel = (p.pid, p.start)
            if sleutel not in nu["io"]:
                per_proces[p.pid] = -1.0
            else:
                oud = v["io"].get(sleutel, nu["io"][sleutel])
                per_proces[p.pid] = max((nu["io"][sleutel] - oud) / dt, 0.0)
        return {"cores": kernen, "disks": schijven, "nets": adapters, "disk_pid": per_proces}


@dataclass
class HistoryRow:
    """One program on the App history page."""
    sleutel: str
    naam: str
    icoon: str
    cpu_time: float     # seconds of processor time
    disk_total: int     # bytes read + written
    running: bool


class AppHistory:
    """Processor time and disk use per program, like 'App history' in Windows. Counted per process (number and start
    time), so a Firefox tab that closed still counts, and a program you closed stays in the list while Task Manager
    is open. Kept in memory only."""

    def __init__(self):
        self.per_app: dict[str, dict[tuple[int, int], tuple[int, int]]] = {}   # running processes, one by one
        self.ended: dict[str, tuple[int, int]] = {}    # processes that ended: their ticks and disk bytes, added up
        self.namen: dict[str, tuple[str, str]] = {}

    def update(self, taken: list[Taak], lijst: list[Proces]) -> list[HistoryRow]:
        per_pid = {p.pid: p for p in lijst}
        # A process that is gone moves into its program's total, so a program that starts a helper every second
        # does not make this grow for as long as Task Manager is open.
        alive = {(p.pid, p.start) for p in lijst}
        for sleutel, boek in self.per_app.items():
            gone = [k for k in boek if k not in alive]
            if gone:
                ticks, disk = self.ended.get(sleutel, (0, 0))
                for k in gone:
                    used = boek.pop(k)
                    ticks, disk = ticks + used[0], disk + used[1]
                self.ended[sleutel] = (ticks, disk)
        actief = set()
        for taak in taken:
            if taak.soort != "app":
                continue
            actief.add(taak.sleutel)
            self.namen[taak.sleutel] = (taak.naam, taak.icoon)
            boek = self.per_app.setdefault(taak.sleutel, {})
            for pid in taak.pids:
                p = per_pid.get(pid)
                if p is not None:
                    boek[(p.pid, p.start)] = (p.tijd, max(p.io_read, 0) + max(p.io_write, 0))
        rijen = []
        for sleutel, boek in self.per_app.items():
            naam, icoon = self.namen[sleutel]
            ended_ticks, ended_io = self.ended.get(sleutel, (0, 0))
            rijen.append(HistoryRow(sleutel, naam, icoon, (ended_ticks + sum(t for t, _ in boek.values())) / CLK_TCK,
                                    ended_io + sum(io for _, io in boek.values()), sleutel in actief))
        return rijen


def _ander_account(groep: str) -> bool:
    """Hoort dit proces bij de sessie van een ander account (user-<nummer>.slice)? Niet: 'niet van jou volgens /proc':
    programma's met extra rechten (kwin_wayland) of ssh-agent zijn daar van root, maar wel van jou (U441)."""
    m = re.search(r"/user-(\d+)\.slice(?:/|$)", groep)
    return bool(m) and int(m.group(1)) != mijn_uid()


def part_of_bugos(p: Proces, soort: str, eenheid: str) -> bool:
    """Does this process belong to BugOS or to the computer (soort and eenheid: see soort_van)? Then it is not ended
    here. In a program of yours the name says nothing: gamescope starts an Xwayland of its own next to a game, and
    that made Steam a part of BugOS that nobody could close."""
    return (soort == "systeem" or p.pid == os.getpid() or bool(BESCHERMDE_EENHEID.match(eenheid))
            or (soort != "app" and p.naam[:15] in BESCHERMD_KORT))


def groepeer(lijst: list[Proces], procent: dict[int, float], disk: dict[int, float] | None = None) -> list[Taak]:
    """Processes per program (see soort_van). disk: bytes per second per process (-1 when not readable)."""
    disk = disk or {}
    taken: dict[tuple[str, str], Taak] = {}
    for p in lijst:
        soort, sleutel, eenheid = soort_van(p.groep)
        if soort != "systeem" and _ander_account(p.groep):
            # Van een ander account (snel wisselen): niet bij jouw Firefox optellen (dan kon je die niet sluiten),
            # maar samen onder 'Andere accounts', bij wat van de computer is (U433).
            soort, sleutel, eenheid = "systeem", "systeem:andere-accounts", "andere-accounts"
            naam, icoon = t("Andere accounts", "Other accounts"), ""
        elif soort == "app":
            info = app_info(sleutel)
            naam, icoon = info if info else (mooie_naam(sleutel), "")
        else:
            sleutel = f"{soort}:{eenheid}:{p.naam}" if soort == "achtergrond" else f"{soort}:{eenheid}"
            bekend = BEKENDE_NAMEN.get(p.naam)
            naam, icoon = (t(*bekend) if bekend else p.naam), ""
        taak = taken.get((soort, sleutel))
        if taak is None:
            taak = taken[(soort, sleutel)] = Taak(sleutel, naam, icoon, soort, eenheid, eigen=p.eigen)
        taak.pids.append(p.pid)
        taak.processor += procent.get(p.pid, 0.0)
        taak.geheugen += p.geheugen
        taak.disk += max(disk.get(p.pid, -1.0), 0.0)
        taak.threads += p.threads
        taak.cpu_time += p.tijd / CLK_TCK
        taak.disk_total += max(p.io_read, 0) + max(p.io_write, 0)
        gepauzeerd = p.staat in ("T", "t")   # stopped (paused), e.g. with Ctrl+Z or a debugger
        if len(taak.pids) == 1 or not gepauzeerd:
            taak.staat = "T" if gepauzeerd and len(taak.pids) == 1 else "-"
        # Een 'sudo' of 'pkexec' in je eigen Konsole of Instellingen (van root) maakt die niet onsluitbaar (U451).
        # Ook als de sudo eerder in de lijst staat dan Konsole: één proces van jou is genoeg (U463).
        if soort == "systeem":
            taak.eigen = taak.eigen and p.eigen
        elif taak.pids == [p.pid]:
            taak.eigen = p.eigen
        else:
            taak.eigen = taak.eigen or p.eigen
        if part_of_bugos(p, soort, eenheid):
            taak.beschermd = True
    for taak in taken.values():
        taak.staat = "T" if taak.staat == "T" else ""
    return sorted(taken.values(), key=lambda x: (x.soort != "app", x.naam.lower()))


# Wanneer de zin bovenaan zegt dat de processor het druk heeft (C-15). Met 'hysterese': erin bij een hogere waarde
# dan eruit, zodat de zin niet elke twee seconden heen en weer springt bij een processor die rond de grens zit.
#   zwaar ('let_op'): erin als het gemiddelde van de laatste twee metingen >= 80 %, eruit onder 65 % (drie metingen)
#   druk  ('druk'):   erin als de laatste meting >= 50 %, eruit als drie metingen gemiddeld onder 35 %
# Vroeger zei Taakbeheer pas iets na drie metingen boven 85 %: bij 86 % stond er nog 'Alles loopt soepel.'.
ZWAAR_ERIN, ZWAAR_ERUIT = 80.0, 65.0
DRUK_ERIN, DRUK_ERUIT = 50.0, 35.0


def _gemiddeld(waarden: list[float]) -> float:
    return sum(waarden) / len(waarden) if waarden else 0.0


def advies(processor: list[float], gebruikt: int, totaal: int, taken: list[Taak],
           vorige: str = "goed") -> tuple[str, str]:
    """('goed', 'druk' of 'let_op', een zin in gewone woorden over hoe het gaat). vorige: wat de vorige keer de
    uitslag was (voor de hysterese hierboven). De zin zegt ook wat er zo druk is (C-15)."""
    apps = [x for x in taken if x.soort == "app"] or taken
    if totaal and gebruikt / totaal > 0.9:
        zwaarste = max(apps, key=lambda x: x.geheugen, default=None)
        wie = t(f" {zwaarste.naam} gebruikt het meeste.", f" {zwaarste.naam} uses the most.") if zwaarste else ""
        return "let_op", t("Het geheugen is bijna vol. Sluit een paar programma's die je niet gebruikt." + wie,
                           "Memory is almost full. Close a few programs you are not using." + wie)
    nu = processor[-1] if processor else 0.0   # wat de processor nu doet (dat getal staat ook in beeld)
    zwaar = _gemiddeld(processor[-2:])         # 'heel druk' pas na twee hoge metingen: één piek is nog geen drukte
    rustiger = _gemiddeld(processor[-3:])      # om eruit te gaan: pas als het echt rustiger is
    if zwaar >= ZWAAR_ERIN or (vorige == "let_op" and rustiger >= ZWAAR_ERUIT):
        niveau = "let_op"
    elif nu >= DRUK_ERIN or (vorige in ("druk", "let_op") and rustiger >= DRUK_ERUIT):
        niveau = "druk"
    else:
        return "goed", t("Alles loopt soepel.", "Everything is running smoothly.")
    # Wat er zo druk is: van alles wat draait (ook de achtergrond) het zwaarste, als dat echt iets doet.
    zwaarste = max(taken, key=lambda x: x.processor, default=None)
    if zwaarste is not None and zwaarste.processor >= 5:
        wie = t(f" {zwaarste.naam} gebruikt de meeste kracht ({zwaarste.processor:.0f}%).",
                f" {zwaarste.naam} uses the most power ({zwaarste.processor:.0f}%).")
    else:
        wie = ""
    if niveau == "let_op":
        return "let_op", t(f"Je computer heeft het druk: de processor werkt voor {nu:.0f}%." + wie,
                           f"Your computer is busy: the processor is at {nu:.0f}%." + wie)
    return "druk", t(f"Je computer is flink bezig: de processor werkt voor {nu:.0f}%." + wie,
                     f"Your computer is working hard: the processor is at {nu:.0f}%." + wie)


# ================================================================ details ===
# De pagina Details: elk proces los, zoals 'Details' in Taakbeheer van Windows. Voor wie helpt ("draait er iets dat
# Isolated Web Co heet?"). Dezelfde regels als hierboven: wat bij BugOS hoort of niet van jou is, kun je niet stoppen.

_NAMEN: dict[int, str] = {}   # uid -> loginnaam (verandert niet terwijl Taakbeheer open is)


def volle_naam(pid: int, comm: str) -> str:
    """De kernel kort een procesnaam in tot 15 tekens ('xdg-desktop-por'). Dan de naam van het programma zelf
    (/usr/libexec/xdg-desktop-portal-kde), als die met de korte naam begint. Een programma dat zijn titel
    herschrijft ('systemd-userwork: waiting...') houdt alleen het eerste woord (review 13). Anders de korte naam:
    firewalld draait als /usr/bin/python3, en Firefox noemt zijn tabbladen zelf 'Isolated Web Co'."""
    if len(comm) != 15:
        return comm
    # Kandidaten, de beste eerst (C-17): het programma zelf (eerste woord van cmdline), dan een script dat door een
    # tolk draait ('/usr/bin/python3 /usr/bin/bugos-task-manager': comm is dan 'bugos-task-mana', het eerste woord
    # 'python3'), en als laatste het bestand achter /proc/<pid>/exe. Telt alleen als het met de korte naam begint:
    # zo wordt een zelfgekozen titel als 'Isolated Web Co' (Firefox) nooit 'firefox'.
    delen = [d for d in lees(proc() / str(pid) / "cmdline").split("\0") if d]
    kandidaten = []
    if delen:
        kandidaten.append(re.split(r"[\s:]", os.path.basename(delen[0]), maxsplit=1)[0])
        kandidaten += [os.path.basename(d) for d in delen[1:4] if not d.startswith("-")]
    try:
        kandidaten.append(os.path.basename(os.readlink(proc() / str(pid) / "exe")).removesuffix(" (deleted)"))
    except OSError:
        pass
    return next((k for k in kandidaten if k.startswith(comm) and len(k) > len(comm)), comm)


def eigenaar_naam(uid: int) -> str:
    """Van wie: 'jij', 'systeem' (root) of de naam van het account (polkitd, een ander gezinslid)."""
    if uid < 0:
        return "?"
    if uid == mijn_uid():
        return t("jij", "you")
    if uid == 0:
        return t("systeem", "system")
    if uid not in _NAMEN:
        try:
            _NAMEN[uid] = pwd.getpwuid(uid).pw_name
        except (KeyError, OverflowError):
            _NAMEN[uid] = str(uid)
    return _NAMEN[uid]


def proces_beschermd(p: Proces) -> bool:
    """Mag dit ene proces niet gestopt worden? Dezelfde regels als groepeer() per taak."""
    soort, _sleutel, eenheid = soort_van(p.groep)
    return not p.eigen or _ander_account(p.groep) or part_of_bugos(p, soort, eenheid)


@dataclass
class ProcesRegel:
    """Eén regel op de pagina Details."""
    pid: int
    naam: str
    uid: int
    eigenaar: str        # 'jij', 'systeem' of een loginnaam
    hoort_bij: str       # de naam van de taak (Firefox, Netwerk ...), leeg als die gelijk is aan de naam
    processor: float     # procent van de hele computer
    geheugen: int        # bytes
    eigen: bool          # van jou
    beschermd: bool      # kan hier niet gestopt worden
    start: int           # om een hergebruikt procesnummer te herkennen
    app: bool = False    # het hoofdproces van een programma met vensters (dan eerst netjes sluiten)
    staat: str = ""      # R, S, D, T, Z ... (see STATES)
    ppid: int = 0        # the parent process
    threads: int = 0
    weight: int = 100    # its priority: the weight of the unit it runs in (100 = normal, see PRIORITIES)
    rss: int = 0         # resident memory, bytes
    private: int = -1    # private memory, bytes (-1: not readable)
    disk: float = -1.0   # bytes per second read + written (-1: not readable, not yours)
    cmdline: str = ""    # the command line, arguments separated by spaces
    groep: str = ""      # the cgroup (which systemd unit it runs in)
    taak: str = ""       # the key of the program it belongs to (Taak.sleutel)


# The letters the kernel uses for the state of a process, in plain words.
STATES = {"R": ("Bezig", "Running"), "S": ("Wacht", "Sleeping"), "D": ("Wacht op schijf", "Waiting for disk"),
          "I": ("Rust", "Idle"), "T": ("Gepauzeerd", "Paused"), "t": ("Gepauzeerd", "Paused"),
          "Z": ("Gestopt (zombie)", "Ended (zombie)"), "X": ("Gestopt", "Ended")}


def state_text(staat: str) -> str:
    """'Running', 'Sleeping' ... for a state letter ('' when unknown)."""
    woorden = STATES.get(staat)
    return t(*woorden) if woorden else staat


_CMDLINE: dict[tuple[int, int], str] = {}   # (pid, start) -> command line (it does not change, read it once)


def cmdline(pid: int, start: int = 0) -> str:
    """The command line of a process, arguments separated by spaces ('' for a process that has none)."""
    sleutel = (pid, start)
    if sleutel not in _CMDLINE:
        if len(_CMDLINE) > 20000:
            _CMDLINE.clear()   # never grow without end on a computer that runs for months
        _CMDLINE[sleutel] = " ".join(d for d in lees(proc() / str(pid) / "cmdline").split("\0") if d)
    return _CMDLINE[sleutel]


def details(lijst: list[Proces], procent: dict[int, float], taken: list[Taak],
            disk: dict[int, float] | None = None) -> list[ProcesRegel]:
    """Een regel per proces, met de taak waar hij bij hoort (zoals op de pagina Programma's)."""
    disk = disk or {}
    taak_van = {pid: taak for taak in taken for pid in taak.pids}
    pids_van = {id(taak): set(taak.pids) for taak in taken}
    comm = {p.pid: p.naam for p in lijst}
    units = {p.groep: unit_path(p.groep) for p in lijst}
    weights = {unit: unit_weight(unit) for unit in set(units.values())}
    regels = []
    for p in lijst:
        naam = volle_naam(p.pid, p.naam)
        taak = taak_van.get(p.pid)
        hoort_bij = ""
        if taak is not None:
            hoort_bij = taak.naam
            eerste = taak.pids[0] if taak.pids else p.pid
            if hoort_bij == comm.get(eerste):   # een systeemtaak zonder eigen woord: de volle naam (review 12)
                hoort_bij = volle_naam(eerste, hoort_bij)
            if hoort_bij == naam:
                hoort_bij = ""                 # alleen de naam nog eens: dan liever niets
        regels.append(ProcesRegel(p.pid, naam, p.uid, eigenaar_naam(p.uid), hoort_bij, procent.get(p.pid, 0.0),
                                  p.geheugen, p.eigen, proces_beschermd(p), p.start,
                                  # Het hoofdproces van een programma (zijn ouder hoort er niet bij) heeft de vensters;
                                  # een tabblad van Firefox ('Isolated Web Co') niet.
                                  bool(taak and taak.soort == "app" and p.ppid not in pids_van[id(taak)]),
                                  p.staat, p.ppid, p.threads, weights[units[p.groep]], p.rss, p.private,
                                  disk.get(p.pid, -1.0),
                                  cmdline(p.pid, p.start), p.groep, taak.sleutel if taak else ""))
    return regels


def zelfde_proces(pid: int, start: int) -> bool:
    """Draait dit nummer nog, en is het nog hetzelfde proces (zelfde starttijd)? Een zombie (Z) is al gestopt."""
    stat = lees(proc() / str(pid) / "stat")
    if ")" not in stat:
        return False
    rest = stat[stat.rfind(")") + 2:].split()
    if len(rest) < 20 or rest[0] == "Z" or not rest[19].isdigit():
        return False
    return int(rest[19]) == start


def _signaal(pid: int, start: int, sig: int) -> None:
    """Stuur het signaal. Op de echte computer via een pidfd: dan kan het nummer tussen kijken en stoppen niet
    ineens van een ander proces zijn (review 15)."""
    if str(proc()) == "/proc" and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
        fd = os.pidfd_open(pid)
        try:
            if not zelfde_proces(pid, start):
                raise ProcessLookupError(pid)
            signal.pidfd_send_signal(fd, sig)
        finally:
            os.close(fd)
        return
    os.kill(pid, sig)


def beeindig(regel: ProcesRegel, hard: bool = False) -> str:
    """Eén proces stoppen: netjes (TERM) of hard (KILL). Geeft 'klaar', 'weg' (draait niet meer, of het nummer is
    nu van een ander proces), 'beschermd', 'mag_niet' (niet van jou) of 'fout'."""
    if regel.beschermd:
        return "beschermd"
    if not zelfde_proces(regel.pid, regel.start):
        return "weg"
    try:
        _signaal(regel.pid, regel.start, signal.SIGKILL if hard else signal.SIGTERM)
    except ProcessLookupError:
        return "weg"
    except PermissionError:
        return "mag_niet"
    except OSError:
        return "fout"
    return "klaar"


def stop(pids: list[int], hard: bool = False) -> int:
    """Stuur een stopsignaal (netjes: TERM, of hard: KILL). Geeft terug hoeveel dat lukte."""
    gelukt = 0
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL if hard else signal.SIGTERM)
            gelukt += 1
        except OSError:
            pass
    return gelukt


def leeft(processen: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Which of these processes (number, start time) still run."""
    return [(pid, start) for pid, start in processen if zelfde_proces(pid, start)]


def sluit_script(pids: list[int], close: bool = True, service: str = "", path: str = "") -> str:
    """Een KWin-scriptje dat de vensters van deze programma's sluit, net als op het kruisje klikken (close=False: only
    look). It tells the object at service and path (Windows) how many windows there were. The helper window that an X11
    program in the tray keeps (KWin does not manage it) and an open menu are not windows."""
    return ("const pids = new Set(%s);\n"
            "let windows = 0;\n"
            "for (const w of workspace.windowList()) {\n"
            "    if (!pids.has(w.pid)) { continue; }\n"
            "    if (w.managed && !w.popupWindow) { windows += 1; }\n"
            "    %s\n"
            "}\n"
            "callDBus(%s, %s, 'org.bugos.KWinAnswer', 'Windows', String(windows));\n") % (
                json.dumps(sorted(pids)), "w.closeWindow();" if close else "", json.dumps(service), json.dumps(path))


# ============================================================ advanced: process tree and priority ===

def descendants(pid: int, regels: list[ProcesRegel]) -> list[ProcesRegel]:
    """Every process under this one (children, their children ...), nearest first."""
    kinderen: dict[int, list[ProcesRegel]] = {}
    for r in regels:
        if r.pid != r.ppid:
            kinderen.setdefault(r.ppid, []).append(r)
    gevonden, rij, gezien = [], [pid], {pid}
    while rij:
        # Brothers and sisters by process number: the order of /proc differs per file system, the result may not.
        for kind in sorted(kinderen.get(rij.pop(0), []), key=lambda r: r.pid):
            if kind.pid not in gezien:
                gezien.add(kind.pid)
                gevonden.append(kind)
                rij.append(kind.pid)
    return gevonden


def end_tree(wortel: ProcesRegel, regels: list[ProcesRegel], hard: bool = False) -> dict[str, int]:
    """End a process and everything under it ('End process tree' in Windows). The deepest ones first, the process
    itself last. What is part of BugOS or not yours is skipped (beeindig refuses it), and when the process itself is
    protected nothing is sent at all. Returns how often each outcome of beeindig() happened."""
    if wortel.beschermd:
        return {"beschermd": 1}
    uitslag: dict[str, int] = {}
    for r in list(reversed(descendants(wortel.pid, regels))) + [wortel]:
        uitkomst = beeindig(r, hard)
        uitslag[uitkomst] = uitslag.get(uitkomst, 0) + 1
    return uitslag


# ============================================================ advanced: priority ===

# Priority levels like Windows, as the weight of the systemd unit that a program runs in (cpu.weight). The kernel first
# divides the processor between the units and only then between the processes in one, so a nice value makes no difference
# between two programs. These are the kernel's own weights for nice -10, -5, 0, 5 and 19. 'Realtime' is left out on
# purpose: one busy realtime process can freeze the whole computer.
PRIORITIES = (("high", 932), ("above_normal", 305), ("normal", 100), ("below_normal", 33), ("low", 2))
NORMAL_WEIGHT = 100
PRIORITY_SECONDS = 3.0   # so long systemd may take before "That did not work."
PRIORITY_ROUNDS = 5      # how often set_priority looks for processes that started while it was busy
USER_MANAGER = ("org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager")


def priority_level(weight: int) -> str:
    """The priority level (see PRIORITIES) closest to a weight, in proportion: 200 is as far from 100 as from 400."""
    return min(PRIORITIES, key=lambda x: abs(math.log(x[1] / max(weight, 1))))[0]


def priority_text(niveau: str) -> str:
    return {"high": t("Hoog", "High"), "above_normal": t("Hoger dan normaal", "Above normal"),
            "normal": t("Normaal", "Normal"), "below_normal": t("Lager dan normaal", "Below normal"),
            "low": t("Laag", "Low")}.get(niveau, niveau)


def unit_path(groep: str) -> str:
    """The cgroup of the systemd unit in which a process runs, without what the program itself made below it."""
    m = re.match(r"(?:/user\.slice/.*?/user@\d+\.service)?(?:/[^/]+\.slice)*/[^/]+\.(?:service|scope)", groep)
    return m[0] if m else ""


def _weight_file(unit: str) -> Path:
    return sys_map() / "fs" / "cgroup" / unit.lstrip("/") / "cpu.weight"


def unit_weight(unit: str) -> int:
    """How much of the processor a unit (see unit_path) gets next to the others. 0: only what nobody else wants."""
    tekst = lees(_weight_file(unit)).strip() if unit else ""
    return int(tekst) if tekst.isdigit() else NORMAL_WEIGHT


def current_weight(regel: ProcesRegel) -> int:
    """The weight that a process has at this moment (regel.weight: at the last measurement)."""
    return unit_weight(unit_path(_groep(proc() / str(regel.pid)) or regel.groep))


@dataclass
class Place:
    """Where a process runs."""
    pid: int
    ppid: int
    start: int
    job: int             # its process group: a shell gives every command one of its own
    terminal: int        # the terminal it belongs to, 0 without one
    unit: str            # see unit_path


def places() -> dict[int, Place]:
    """Where every process runs: much faster than processen(), that also reads memory and disk."""
    found = {}
    for map_ in proc().iterdir():
        if not map_.name.isdigit():
            continue
        stat = lees(map_ / "stat")
        rest = stat[stat.rfind(")") + 2:].split()
        if len(rest) > 19 and rest[0] != "Z":
            pid = int(map_.name)
            found[pid] = Place(pid, int(rest[1]), int(rest[19]), int(rest[2]), int(rest[4]), unit_path(_groep(map_)))
    return found


def shares_unit(pid: int, everything: dict[int, Place]) -> bool:
    """Does this program run in the unit of another one? What you start in a terminal runs in the unit of that terminal
    (also when it goes on without it), and an app from a .deb in the unit of its box."""
    unit = {p.pid: p for p in everything.values() if p.unit == everything[pid].unit}
    owner = min(unit.values(), key=lambda p: (p.start, p.ppid in unit, p.pid))
    if pid == owner.pid:
        return False
    if owner.unit.rsplit("/", 1)[-1].startswith("libpod-"):
        return True
    jobs = {p.pid for p in unit.values() if p.terminal and p.job != owner.job}
    top = pid
    for _ in unit:
        if unit[top].ppid not in unit:
            break
        top = unit[top].ppid
    return pid in jobs or (bool(jobs) and top != owner.pid)


def _ask_systemd(commands: Commands, *command: str) -> str:
    """Ask your own systemd something. "" when it did it, otherwise what it said."""
    try:
        code, said = commands.run(list(command), 15)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e) or type(e).__name__
    return "" if code == 0 else " ".join(said.split()) or f"exit code {code}"


def _wait(ready) -> bool:
    """Wait until systemd has done what it said yes to."""
    for _ in range(max(1, round(PRIORITY_SECONDS / 0.05))):
        if ready():
            return True
        time.sleep(0.05)
    return False


def _keep(unit: str, keep: bool) -> None:
    """Keep the weight that you chose. uresourced (Fedora) gives a program that plays sound more of the processor, 300,
    and 100 again when the sound stops, whatever it had. It asks your own systemd, that cannot write a file that is
    read-only."""
    try:
        _weight_file(unit).chmod(0o444 if keep else 0o644)
    except OSError:
        pass   # there is no weight yet, or the unit is gone


def _has_weight(unit: str, weight: int) -> str:
    """"" when this unit really has this weight now (and it keeps it), otherwise what went wrong."""
    if not _wait(lambda: unit_weight(unit) == weight):
        return f"cpu.weight of {unit} is {unit_weight(unit)}, not {weight}"
    _keep(unit, True)
    return ""


def _weigh(unit: str, weight: int, commands: Commands) -> str:
    """Give a unit another weight. "" when that worked, otherwise what went wrong."""
    _keep(unit, False)
    return _ask_systemd(commands, systemctl(), "--user", "set-property", "--runtime", unit.rsplit("/", 1)[-1],
                        f"CPUWeight={'' if weight == NORMAL_WEIGHT else weight}") or _has_weight(unit, weight)


def _own_unit(p: Place, naam: str, weight: int, commands: Commands) -> str:
    """Take a program out of a unit that it shares, into one of its own with this weight. "" when that worked, otherwise
    what went wrong. The name starts as the old one, so it stays the same program in the list, for the password window
    and in Settings > Battery."""
    m = APP_EENHEID.match(p.unit.rsplit("/", 1)[-1])
    begin = m.string[:m.end("id")] if m else "app-" + re.sub(
        r"[^A-Za-z0-9_.]", lambda c: "".join(f"\\x{b:02x}" for b in c[0].encode()), naam)
    unit = f"{begin}-{os.getpid():x}{os.urandom(3).hex()}.scope"
    call = ("busctl", "--user", "call", *USER_MANAGER)
    # Delegate: only then systemd takes processes that come later. Only the program itself goes with the first call:
    # systemd refuses a whole list when one process in it is gone, and a busy program starts and ends them all the time.
    wrong = _ask_systemd(commands, *call, "StartTransientUnit", "ssa(sv)a(sa(sv))", unit, "fail", "5",
                         "PIDs", "au", "1", str(p.pid), "CPUWeight", "t", str(weight), "Slice", "s", "app.slice",
                         "DelegateControllers", "as", "1", "cpu", "CollectMode", "s", "inactive-or-failed", "0")
    if wrong:
        return wrong
    if not _wait(lambda: unit_path(_groep(proc() / str(p.pid))).endswith(f"/{unit}")):
        return f"systemd made {unit}, but the program is not in it"
    for _ in range(PRIORITY_ROUNDS):
        now = places()
        behind = [d.pid for d in descendants(p.pid, list(now.values())) if d.unit == p.unit]
        if not behind:
            break
        for pid in behind:   # one that ended meanwhile is no error
            _ask_systemd(commands, *call, "AttachProcessesToUnit", "ssau", unit, "", "1", str(pid))
    return _has_weight(unit_path(_groep(proc() / str(p.pid))), weight)


def set_priority(regels: list[ProcesRegel], niveau: str, commands: Commands) -> str:
    """Give a program another priority; regels: its rows, or the one process that was chosen. The whole program gets it,
    so all its rows show the same level. Only what shares the unit of another program (see shares_unit) first gets one of
    its own, together with everything that it started. What went wrong goes to the journal. Runs on a background thread
    in the window.

    Returns 'klaar' (the whole program has it), 'apart' (this process and what it started have it), 'weg' (no longer
    running), 'beschermd' (part of BugOS or not yours: never changed here) or 'fout'."""
    regels = [r for r in regels if r.eigen and not r.beschermd]
    if not regels:
        return "beschermd"
    weight, everything = dict(PRIORITIES)[niveau], places()
    chosen = {r.pid: r for r in regels if r.pid in everything and everything[r.pid].start == r.start}
    if not chosen:
        return "weg"
    outcome, wrong = "klaar", []
    for unit in dict.fromkeys(everything[pid].unit for pid in chosen):
        here = sorted((p for pid, p in everything.items() if pid in chosen and p.unit == unit),
                      key=lambda p: (p.start, p.pid))
        if "/user@" in unit and not shares_unit(here[0].pid, everything):
            wrong.append(_weigh(unit, weight, commands))
            continue
        outcome = "apart"
        if unit_weight(unit) != weight:
            wrong += [_own_unit(p, chosen[p.pid].naam, weight, commands) for p in here if p.ppid not in chosen]
    if not any(wrong):
        return outcome
    if not leeft([(r.pid, r.start) for r in chosen.values()]):
        return "weg"
    if not commands.stopped:
        journal(f"priority {niveau} for {regels[0].naam} ({regels[0].pid}) failed: {'; '.join(w for w in wrong if w)}")
    return "fout"


def file_location(pid: int) -> Path | None:
    """The program file of a process (/proc/<pid>/exe), for 'Open file location'. None when it cannot be seen (not
    yours) or is not on this computer's own disk (a Flatpak app runs from its own box: /app/...)."""
    try:
        doel = os.readlink(proc() / str(pid) / "exe").removesuffix(" (deleted)")
    except OSError:
        return None
    pad = Path(doel)
    return pad if pad.is_absolute() and pad.is_file() else None


# ============================================================ advanced: users ===

@dataclass
class UserUsage:
    """One account on the Users page."""
    uid: int
    naam: str           # login name
    volle_naam: str     # the full name (GECOS), '' when there is none
    processen: int
    processor: float
    geheugen: int
    disk: float          # bytes per second (only what we can see)
    jij: bool


def users(regels: list[ProcesRegel]) -> list[UserUsage]:
    """Per person with processes running (accounts from 1000 up, like the people on the sign-in screen): how many
    processes and how much processor, memory and disk. Your own account first."""
    per: dict[int, UserUsage] = {}
    for r in regels:
        if r.uid < 1000 or r.uid >= 65534:
            continue
        u = per.get(r.uid)
        if u is None:
            try:
                info = pwd.getpwuid(r.uid)
                naam, volle = info.pw_name, info.pw_gecos.split(",")[0].strip()
            except (KeyError, OverflowError):
                naam, volle = str(r.uid), ""
            u = per[r.uid] = UserUsage(r.uid, naam, volle, 0, 0.0, 0, 0.0, r.uid == mijn_uid())
        u.processen += 1
        u.processor += r.processor
        u.geheugen += r.geheugen
        u.disk += max(r.disk, 0.0)
    return sorted(per.values(), key=lambda u: (not u.jij, u.naam.lower()))


# ============================================================ advanced: services ===

def systemctl() -> str:
    """The systemctl program (tests point BUGOS_SYSTEMCTL at a fake one)."""
    return os.environ.get("BUGOS_SYSTEMCTL", "systemctl")


@dataclass
class Service:
    """One systemd service on the Services page."""
    name: str               # NetworkManager.service
    description: str
    load: str = ""          # loaded, not-found, masked ...
    active: str = ""        # active, inactive, failed, activating ...
    sub: str = ""           # running, exited, dead, failed ...
    user: bool = False      # a service of your own session (systemctl --user), not of the whole computer
    enabled: str = ""       # enabled, disabled, static, masked ... ('' when unknown)
    protected: bool = False  # part of BugOS or the system itself: never started, stopped or restarted here


SERVICE_NAME = re.compile(r"^[A-Za-z0-9:_.\\@-]+\.service$")
# Services Task Manager never touches: stopping them takes the desktop, the sign-in, the sound, updates or the
# computer itself down, and starting some of them (poweroff, reboot, emergency) does exactly what their name says.
# Updates at the next start and a new check of all file labels (selinux-autorelabel) end in a restart too.
PROTECTED_SERVICE = re.compile(
    r"^(systemd-.*|dbus.*|display-manager|sddm|gdm|polkit|accounts-daemon|user@.*|user-runtime-dir@.*|getty@.*"
    r"|serial-getty@.*|autovt@.*|emergency|rescue|debug-shell|.*kexec.*|.*poweroff.*|.*reboot.*|.*halt.*|.*shutdown.*"
    r"|selinux-autorelabel.*|system-update-.*|.*offline-(?:transaction|update).*"
    r"|plasma-.*|pipewire.*|wireplumber|xdg-.*|at-spi.*|dconf|rpm-ostreed.*|ostree-.*|bootc-.*|flatpak-system-helper"
    rf"|{BUGOS_UNIT}|dracut-.*|initrd-.*|kmod-static-nodes|ldconfig|auditd|udisks2|upower|rtkit-daemon"
    r"|app-.*|dbus-:.*)\.service$")


def _systemctl_run(argumenten: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        r = subprocess.run([systemctl(), *argumenten], capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def _plain_rows(tekst: str) -> list[list[str]]:
    """The lines of a plain systemctl table (--plain --no-legend), without the '●' it puts before failed units."""
    rijen = []
    for regel in tekst.splitlines():
        delen = regel.strip().lstrip("●*").split(None, 4)
        if delen and delen[0].endswith(".service"):
            rijen.append(delen)
    return rijen


def services(user: bool = False) -> list[Service]:
    """The systemd services of the computer (user=False) or of your own session (user=True), loaded or not, with
    whether they start by themselves. From `systemctl list-units --output=json` when that works, otherwise from
    the plain table. Template units (name@.service) cannot run on their own and are left out, and so is a name that only
    another service mentions (systemd calls that not-found: it is not installed)."""
    basis = ["--user"] if user else []
    gevonden: dict[str, Service] = {}
    code, uit = _systemctl_run(basis + ["list-units", "--type=service", "--all", "--no-pager", "--output=json"])
    rijen: list[dict] | None = None
    if code == 0:
        try:
            rijen = [r for r in json.loads(uit) if isinstance(r, dict)]
        except ValueError:
            rijen = None
    if rijen is None:
        _code, uit = _systemctl_run(basis + ["list-units", "--type=service", "--all", "--no-pager", "--plain",
                                             "--no-legend"])
        rijen = [{"unit": d[0], "load": d[1] if len(d) > 1 else "", "active": d[2] if len(d) > 2 else "",
                  "sub": d[3] if len(d) > 3 else "", "description": d[4] if len(d) > 4 else ""}
                 for d in _plain_rows(uit)]
    for r in rijen:
        naam = str(r.get("unit", ""))
        dienst = Service(naam, str(r.get("description", "")), str(r.get("load", "")), str(r.get("active", "")),
                         str(r.get("sub", "")), user)
        if SERVICE_NAME.match(naam) and "@." not in naam and (dienst.load != "not-found" or service_running(dienst)):
            gevonden[naam] = dienst
    # Whether they start by themselves, and the services that are installed but not loaded (never started).
    code, uit = _systemctl_run(basis + ["list-unit-files", "--type=service", "--no-pager", "--output=json"])
    bestanden: list[dict] | None = None
    if code == 0:
        try:
            bestanden = [r for r in json.loads(uit) if isinstance(r, dict)]
        except ValueError:
            bestanden = None
    if bestanden is None:
        _code, uit = _systemctl_run(basis + ["list-unit-files", "--type=service", "--no-pager", "--plain",
                                             "--no-legend"])
        bestanden = [{"unit_file": d[0], "state": d[1] if len(d) > 1 else ""} for d in _plain_rows(uit)]
    for r in bestanden:
        naam, staat = str(r.get("unit_file", "")), str(r.get("state", ""))
        if not SERVICE_NAME.match(naam) or "@." in naam or naam.endswith("@.service"):
            continue
        dienst = gevonden.get(naam)
        if dienst is None:
            if staat in ("masked", "alias"):
                continue
            dienst = gevonden[naam] = Service(naam, "", "", "inactive", "dead", user)
        dienst.enabled = staat
    for dienst in gevonden.values():
        dienst.protected = bool(PROTECTED_SERVICE.match(dienst.name))
    return sorted(gevonden.values(), key=lambda d: d.name.lower())


def service_running(dienst: Service) -> bool:
    return dienst.active in ("active", "activating", "reloading", "refreshing", "deactivating")


def service_state_text(dienst: Service) -> str:
    """'Running', 'Stopped', 'Failed' ... in plain words."""
    if dienst.active == "failed" or dienst.sub == "failed":
        return t("Mislukt", "Failed")
    if dienst.active == "activating":
        return t("Start…", "Starting…")
    if dienst.active == "deactivating":
        return t("Stopt…", "Stopping…")
    if dienst.active == "active":
        return t("Klaar", "Done") if dienst.sub == "exited" else t("Draait", "Running")
    if dienst.active in ("reloading", "refreshing"):   # still running while it reloads its configuration
        return t("Draait", "Running")
    return t("Gestopt", "Stopped")


def service_startup_text(dienst: Service) -> str:
    """Whether it starts by itself: 'Automatic', 'Manual', 'Disabled' (like the Startup type in Windows)."""
    return {"enabled": t("Automatisch", "Automatic"), "enabled-runtime": t("Automatisch", "Automatic"),
            "static": t("Als nodig", "When needed"), "indirect": t("Als nodig", "When needed"),
            "generated": t("Automatisch", "Automatic"), "disabled": t("Handmatig", "Manual"),
            "masked": t("Uitgeschakeld", "Disabled")}.get(dienst.enabled, dienst.enabled)


def service_command(dienst: Service, actie: str) -> list[str]:
    """The command for Start, Stop or Restart. A service of your own session through systemctl --user; one of the
    whole computer through systemctl itself, which asks for the administrator password with the BugOS password
    window (polkit). Raises ValueError for anything else, and PermissionError for a protected service."""
    if actie not in ("start", "stop", "restart"):
        raise ValueError(actie)
    if not SERVICE_NAME.match(dienst.name):
        raise ValueError(dienst.name)
    if dienst.protected or PROTECTED_SERVICE.match(dienst.name):
        raise PermissionError(dienst.name)
    return [systemctl(), *(["--user"] if dienst.user else []), actie, "--", dienst.name]


# What systemctl says when the administrator password was not given (Cancel in the password window, or polkit
# refused): the person chose that, so Task Manager says nothing about it.
AUTH_REFUSED = re.compile(r"access denied|interactive authentication required|authentication (is )?required|"
                          r"not authorized|authorization .*(failed|denied)|dismissed", re.IGNORECASE)


def journal(line: str) -> None:
    """One line for the journal (journalctl -t bugos-task-manager). Tests replace this function."""
    try:
        import syslog
        syslog.openlog("bugos-task-manager", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_NOTICE, line)
    except OSError:
        pass


def service_action(dienst: Service, actie: str, commands: Commands | None = None) -> tuple[bool, str]:
    """Run Start, Stop or Restart and wait for it (up to a minute: systemctl waits for the service). (ok, a short
    message for the window): '' when the password was not given (the person cancelled). What systemctl said goes to
    the journal, not on screen. Runs on a background thread in the window (commands: those of that window)."""
    try:
        opdracht = service_command(dienst, actie)
    except (ValueError, PermissionError):
        return False, t("Dit onderdeel kun je hier niet starten of stoppen.", "This part cannot be started or stopped here.")
    try:
        code, uit = (commands or Commands()).run(opdracht, 90)
    except (OSError, subprocess.SubprocessError) as e:
        journal(f"{actie} {dienst.name}: {e}")
        code, uit = 1, ""
    if code == 0:
        return True, ""
    if uit:
        journal(f"{actie} {dienst.name} failed ({code}): {' '.join(uit.split())}")
    if AUTH_REFUSED.search(uit):
        return False, ""
    return False, {"start": t("Starten lukte niet.", "Couldn't start the service."),
                   "stop": t("Stoppen lukte niet.", "Couldn't stop the service."),
                   "restart": t("Opnieuw starten lukte niet.", "Couldn't restart the service.")}[actie]


# ================================================================ maten ===

def memory_size(n: int | float) -> str:
    """An amount of memory: '350 MB', '15.5 GB'. Memory counts in units of 1024, as on the box, in Settings > About and in
    Windows; disks and speeds count in units of 1000 (maat)."""
    if n < 1024:
        return maat(n)
    for eenheid in ("kB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1000 or eenheid == "TB":
            break
    tekst = f"{n:.1f} {eenheid}" if n < 10 or eenheid in ("GB", "TB") else f"{n:.0f} {eenheid}"
    return tekst.replace(".", ",") if TAAL == "nl" else tekst


def snelheid(n: float) -> str:
    """Hoeveel per seconde, in gewone woorden ('rustig' als er bijna niets gebeurt)."""
    return maat(n) + "/s" if n >= 1000 else t("rustig", "idle")
