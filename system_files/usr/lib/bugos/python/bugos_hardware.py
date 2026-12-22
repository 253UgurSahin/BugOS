"""BugOS: what is in this computer, in plain words (Task manager > Performance, like Windows).

Processor (name, cores, threads, speed, cache, virtualisation), memory, the disk your files are on, the network
adapter and the computer model. Everything is read from /proc and /sys, without extra programs or rights, so it is
quick; the slow-changing facts are read once (cpu_info, disk_info, computer_model), the rest on every measurement.
In tests, BUGOS_PROC and BUGOS_SYS point at fake folders (like bugos_tasks). With BUGOS_TAKEN_VOORBEELD (the sample
mode of Task manager, for screenshots and the layout tests) every answer is a fixed sample computer.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import socket
import struct
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import TAAL


def _sample() -> bool:
    return bool(os.environ.get("BUGOS_TAKEN_VOORBEELD"))


def _proc() -> Path:
    return Path(os.environ.get("BUGOS_PROC", "/proc"))


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _int(text: str, default: int = 0) -> int:
    try:
        return int(text.strip())
    except (ValueError, AttributeError):
        return default


# ================================================================ processor ===

@dataclass
class CpuInfo:
    name: str = ""
    sockets: int = 1
    cores: int = 0             # physical cores
    threads: int = 0           # logical processors
    max_mhz: float = 0.0       # the highest speed (turbo/boost), 0 when unknown
    base_mhz: float = 0.0      # the base speed, 0 when unknown
    cache_l3: int = 0          # bytes
    virtualization: bool = False


def cpu_info() -> CpuInfo:
    info = CpuInfo()
    packages: set[str] = set()
    cores: set[tuple[str, str]] = set()
    flags = ""
    blocks = _read(_proc() / "cpuinfo").split("\n\n")
    for block in blocks:
        fields: dict[str, str] = {}
        for line in block.splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                fields[key.strip()] = value.strip()
        if "processor" not in fields:
            continue
        info.threads += 1
        info.name = info.name or fields.get("model name", "") or fields.get("Model", "") or fields.get("Hardware", "")
        package = fields.get("physical id", "0")
        packages.add(package)
        cores.add((package, fields.get("core id", str(info.threads))))
        flags = flags or fields.get("flags", "")
    info.name = re.sub(r"\s+", " ", re.sub(r"\((R|TM|tm|r)\)", "", info.name)).strip()
    snelheid = re.search(r"\s*@\s*([\d.]+)\s*GHz$", info.name)   # "Intel Core i5-8250U CPU @ 1.60GHz"
    if snelheid:
        info.base_mhz = float(snelheid.group(1)) * 1000
        info.name = info.name[:snelheid.start()].removesuffix(" CPU")
    info.name = re.sub(r"\s+(\d+-Core|\d+ Core) Processor$", "", info.name)   # "AMD Ryzen 7 5800X 8-Core Processor"
    info.sockets = max(len(packages), 1)
    info.threads = info.threads or (os.cpu_count() or 1)
    info.cores = len(cores) or info.threads
    info.virtualization = bool(re.search(r"\b(vmx|svm)\b", flags))
    cpu0 = _sys() / "devices" / "system" / "cpu" / "cpu0" / "cpufreq"
    info.max_mhz = _int(_read(cpu0 / "cpuinfo_max_freq")) / 1000
    info.base_mhz = _int(_read(cpu0 / "base_frequency")) / 1000 or info.base_mhz
    for index in sorted((_sys() / "devices" / "system" / "cpu" / "cpu0" / "cache").glob("index*")):
        if _read(index / "level") == "3":
            size = _read(index / "size")   # e.g. "32768K"
            m = re.fullmatch(r"(\d+)([KMG]?)", size)
            if m:
                info.cache_l3 = int(m.group(1)) * {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}[m.group(2)]
    return info


def cpu_speed_mhz() -> float:
    """The current speed: the average of all cores (cpufreq), or 'cpu MHz' in /proc/cpuinfo. 0 when unknown."""
    if _sample():
        return 3900.0
    speeds = [_int(_read(p)) / 1000 for p in (_sys() / "devices" / "system" / "cpu").glob("cpu[0-9]*/cpufreq/scaling_cur_freq")]
    speeds = [s for s in speeds if s > 0]
    if not speeds:
        for line in _read(_proc() / "cpuinfo").splitlines():
            if line.startswith("cpu MHz"):
                try:
                    speeds.append(float(line.split(":", 1)[1]))
                except ValueError:
                    pass
    return sum(speeds) / len(speeds) if speeds else 0.0


def uptime_seconds() -> int:
    if _sample():
        return 2 * 3600 + 14 * 60 + 5
    try:
        return int(float(_read(_proc() / "uptime").split()[0]))
    except (IndexError, ValueError):
        return 0


def uptime_text(seconds: int) -> str:
    """Like Windows: d:hh:mm:ss ('0:03:12:45')."""
    days, rest = divmod(max(seconds, 0), 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{days}:{hours:02d}:{minutes:02d}:{secs:02d}"


def ghz(mhz: float) -> str:
    if not mhz:
        return "–"
    tekst = f"{mhz / 1000:.2f} GHz"
    return tekst.replace(".", ",") if TAAL == "nl" else tekst   # 3,90 GHz in Dutch, 3.90 GHz in English


# ================================================================ memory ===

def memory_info() -> dict[str, int]:
    """total, available, cached, swap_total, swap_free (bytes), from /proc/meminfo."""
    if _sample():
        return {"total": 16 * 1024 ** 3, "available": 9 * 1024 ** 3, "cached": 3 * 1024 ** 3,
                "swap_total": 8 * 1024 ** 3, "swap_free": 8 * 1024 ** 3}
    values: dict[str, int] = {}
    for line in _read(_proc() / "meminfo").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            values[parts[0].rstrip(":")] = _int(parts[1]) * 1024
    return {"total": values.get("MemTotal", 0), "available": values.get("MemAvailable", 0),
            # without shared memory: the kernel counts it as cached, but it is in use
            "cached": max(values.get("Cached", 0) + values.get("SReclaimable", 0) - values.get("Shmem", 0), 0),
            "swap_total": values.get("SwapTotal", 0), "swap_free": values.get("SwapFree", 0)}


# What a computer is sold with. Linux has less than that: a part is for the hardware, often for the graphics.
MEMORY_SIZES = (1, 2, 3, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 192, 256, 384, 512, 768, 1024)


def installed_memory() -> int:
    """The GB of memory in the computer: of its modules (udev reads them from the firmware), else what Linux has, rounded
    up to a size that exists, or 32 GB looks like 31 (B290). 0 when it is not known."""
    if _sample():
        return 16
    usable = memory_info()["total"] / 1024 ** 3
    if not usable:
        return 0
    dmi = _read(Path(os.environ.get("BUGOS_UDEV_DATA", "/run/udev/data")) / "+dmi:id")
    modules = sum(int(n) for n in re.findall(r"^E:MEMORY_DEVICE_\d+_SIZE=(\d+)$", dmi, re.M)) / 1024 ** 3
    return round(modules) if modules >= usable else next((n for n in MEMORY_SIZES if n >= usable), round(usable))


# ================================================================ disk ===

@dataclass
class DiskInfo:
    device: str = ""       # e.g. nvme0n1
    model: str = ""        # e.g. "Samsung SSD 980 PRO 1TB"
    kind: str = ""         # "nvme", "ssd", "hdd", "usb", "mmc" or ""
    size: int = 0          # bytes


def _mount_source(path: Path) -> str:
    """The device behind the mount that holds path (the longest mount point), from /proc/self/mountinfo."""
    best, source = "", ""
    target = str(path.resolve()) if path.exists() else str(path)
    for line in _read(_proc() / "self" / "mountinfo").splitlines():
        left, _, right = line.partition(" - ")
        parts, rest = left.split(), right.split()
        if len(parts) < 5 or len(rest) < 2:
            continue
        point = parts[4].replace("\\040", " ")
        if (target == point or target.startswith(point.rstrip("/") + "/")) and len(point) >= len(best):
            best, source = point, rest[1]
    return source


def _whole_disk(block: Path, depth: int = 0) -> Path | None:
    """From a partition or an encrypted/LVM device in /sys/class/block to the whole disk under it."""
    if depth > 5 or not block.exists():
        return None
    block = block.resolve()
    slaves = sorted((block / "slaves").glob("*")) if (block / "slaves").is_dir() else []
    if slaves:
        return _whole_disk(_sys() / "class" / "block" / slaves[0].name, depth + 1)
    if (block / "partition").exists():
        return block.parent
    return block


def disk_info(path: Path | None = None) -> DiskInfo:
    """The disk your own files are on (your home folder)."""
    source = _mount_source(path or Path.home())
    if not source.startswith("/dev/"):
        return DiskInfo()
    name = Path(os.path.realpath(source)).name   # /dev/mapper/luks-… is a link to /dev/dm-0
    disk = _whole_disk(_sys() / "class" / "block" / name)
    if disk is None:
        return DiskInfo()
    model = " ".join(_read(disk / "device" / "model").split())
    rotational = _read(disk / "queue" / "rotational") == "1"
    removable = _read(disk / "removable") == "1"
    if disk.name.startswith("nvme"):
        kind = "nvme"
    elif disk.name.startswith("mmcblk"):
        kind = "mmc"
    elif removable:
        kind = "usb"
    else:
        kind = "hdd" if rotational else "ssd"
    return DiskInfo(disk.name, model, kind, _int(_read(disk / "size")) * 512)


# ================================================================ network ===

@dataclass
class NetworkInfo:
    adapter: str = ""      # e.g. enp3s0, wlp2s0
    wireless: bool = False
    ipv4: str = ""


def _ipv4(adapter: str) -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            data = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", adapter[:15].encode()))   # SIOCGIFADDR
        return socket.inet_ntoa(data[20:24])
    except OSError:
        return ""


def network_info() -> NetworkInfo:
    """The adapter of the default route (the one you reach the internet with)."""
    if _sample():
        return NetworkInfo("wlp2s0", True, "192.168.1.23")
    for line in _read(_proc() / "net" / "route").splitlines()[1:]:
        parts = line.split()
        if len(parts) > 2 and parts[1] == "00000000":
            adapter = parts[0]
            wireless = (_sys() / "class" / "net" / adapter / "wireless").exists() \
                or (_sys() / "class" / "net" / adapter / "phy80211").exists()
            return NetworkInfo(adapter, wireless, _ipv4(adapter) if os.environ.get("BUGOS_PROC") is None else "")
    return NetworkInfo()


# ================================================================ the computer ===

NO_NAME = re.compile(r"^(to be filled by o\.?e\.?m\.?|system product name|system manufacturer|default string|"
                     r"not applicable|none|o\.?e\.?m\.?|unknown|x\.x|\s*)$", re.IGNORECASE)


def computer_model() -> str:
    """'LENOVO ThinkPad T14 Gen 3' or 'ASUS ROG STRIX B550-F GAMING' (the motherboard of a self-built PC), or ""."""
    dmi = _sys() / "class" / "dmi" / "id"
    vendor, product = _read(dmi / "sys_vendor"), _read(dmi / "product_name")
    version = _read(dmi / "product_version")
    if NO_NAME.match(product):
        vendor, product = _read(dmi / "board_vendor"), _read(dmi / "board_name")
        version = ""
    if NO_NAME.match(product):
        return ""
    if vendor.upper() == "LENOVO" and version and not NO_NAME.match(version) and not version[0].isdigit():
        product = version   # Lenovo keeps the real name ("ThinkPad T14 Gen 3") in product_version
    vendor = "" if NO_NAME.match(vendor) else re.sub(r",?\s+(Inc\.?|Ltd\.?|Corp\.?|Co\.?|Computer.*|COMPUTER.*)$", "",
                                                   vendor.strip())
    if vendor and not product.lower().startswith(vendor.lower()):
        return f"{vendor} {product}"
    return product


def bugos_version() -> str:
    try:
        info = json.loads(Path(os.environ.get("BUGOS_IMAGE_INFO", "/usr/share/bugos/image-info.json"))
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    versie = str(info.get("versie") or "")
    return f"BugOS {versie}".strip() + (" (Nvidia)" if info.get("variant") == "nvidia" else "")


@dataclass
class Hardware:
    """Everything that does not change while the computer runs: read once."""
    model: str = ""
    cpu: CpuInfo = field(default_factory=CpuInfo)
    memory: int = 0        # GB, see installed_memory
    disk: DiskInfo = field(default_factory=DiskInfo)
    gpus: list = field(default_factory=list)   # bugos_drivers.GraphicsCard
    version: str = ""


def hardware() -> Hardware:
    if _sample():
        import bugos_drivers
        return Hardware("Lenovo ThinkPad T14", CpuInfo("Intel Core i5-1235U", 1, 10, 12, 4400.0, 1300.0, 12 * 1024 ** 2, True),
                        installed_memory(), DiskInfo("nvme0n1", "Samsung SSD 980", "nvme", 512 * 10 ** 9),
                        [bugos_drivers.GraphicsCard("intel", "Iris Xe Graphics", "i915", "0000:00:02.0")], "BugOS 44")
    try:
        import bugos_drivers
        gpus = bugos_drivers.graphics_cards()
    except Exception:   # noqa: BLE001 - a broken /sys entry must never stop Task manager
        gpus = []
    return Hardware(computer_model(), cpu_info(), installed_memory(), disk_info(), gpus, bugos_version())
