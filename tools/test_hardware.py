#!/usr/bin/python3
"""Test of bugos_hardware: what is in this computer (Task manager > Performance), from a fake /proc and /sys.

    python3 tools/test_hardware.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-hardware-test-"))
PROC, SYS = TMP / "proc", TMP / "sys"
os.environ.update(BUGOS_PROC=str(PROC), BUGOS_SYS=str(SYS), LC_ALL="en_US.UTF-8")
fouten = 0


def klopt(ok: bool, wat: str) -> None:
    global fouten
    print(("OK    " if ok else "FOUT  ") + wat)
    if not ok:
        fouten += 1


def schrijf(pad: Path, tekst: str) -> None:
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(tekst)


# A Ryzen with 4 cores and 8 threads (two threads per core), with virtualisation.
blokken = []
for n in range(8):
    blokken.append(f"processor\t: {n}\nvendor_id\t: AuthenticAMD\nmodel name\t: AMD Ryzen 5 5600X 6-Core Processor\n"
                   f"physical id\t: 0\ncore id\t\t: {n % 4}\ncpu MHz\t\t: {3000 + n * 100}.000\n"
                   "flags\t\t: fpu vme sse2 svm\n")
schrijf(PROC / "cpuinfo", "\n".join(blokken) + "\n")
cpu = SYS / "devices/system/cpu"
schrijf(cpu / "cpu0/cpufreq/cpuinfo_max_freq", "4650000\n")
schrijf(cpu / "cpu0/cache/index3/level", "3\n")
schrijf(cpu / "cpu0/cache/index3/size", "32768K\n")
for n in range(8):
    schrijf(cpu / f"cpu{n}/cpufreq/scaling_cur_freq", f"{3600000 + n * 50000}\n")
schrijf(PROC / "uptime", "93784.52 300000.00\n")
schrijf(PROC / "meminfo", "MemTotal:       16303596 kB\nMemFree:  1000000 kB\nMemAvailable:   9000000 kB\n"
                          "Cached:  3000000 kB\nShmem: 200000 kB\nSReclaimable:  500000 kB\n"
                          "SwapTotal: 8000000 kB\nSwapFree: 6000000 kB\n")

import bugos_base  # noqa: E402
import bugos_hardware as bh  # noqa: E402

c = bh.cpu_info()
klopt(c.name == "AMD Ryzen 5 5600X" and c.cores == 4 and c.threads == 8 and c.sockets == 1,
      f"processor: name without '6-Core Processor', 4 cores, 8 threads ({c})")
klopt(c.max_mhz == 4650 and c.cache_l3 == 32 * 1024 ** 2 and c.virtualization, "processor: max speed, L3 cache, virtualisation")
klopt(abs(bh.cpu_speed_mhz() - 3775) < 1 and bh.ghz(3775) == "3.77 GHz" or bh.ghz(3775) == "3.78 GHz",
      f"speed: the average of the cores ({bh.cpu_speed_mhz()})")
_taal, bugos_base.TAAL = bugos_base.TAAL, "nl"
klopt(bh.ghz(3900) == "3,90 GHz", f"speed in Dutch with a decimal comma ({bh.ghz(3900)})")
bugos_base.TAAL = _taal
klopt(bh.uptime_text(bh.uptime_seconds()) == "1:02:03:04", "up time like Windows: d:hh:mm:ss")
m = bh.memory_info()
klopt(m["total"] == 16303596 * 1024 and m["cached"] == 3300000 * 1024 and m["swap_total"] - m["swap_free"] == 2000000 * 1024,
      f"memory: total, cached (with reclaimable, without shared memory: B561) and swap in use ({m})")

# Intel: the base speed is in the name.
schrijf(PROC / "cpuinfo", "processor\t: 0\nmodel name\t: Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz\nflags\t: vmx\n\n")
c = bh.cpu_info()
klopt(c.name == "Intel Core i5-8250U" and c.base_mhz == 1600, f"Intel: name without (R)/(TM)/CPU, base speed from the name ({c})")

# The disk of your home folder: home on an encrypted partition of an NVMe disk.
thuis = TMP / "thuis"
thuis.mkdir()
schrijf(PROC / "self/mountinfo",
        "22 1 0:21 / / rw - ext4 /dev/vda1 rw\n"
        f"23 22 0:22 / {thuis} rw - btrfs /dev/dm-0 rw\n"
        f"24 22 0:23 / {TMP} rw - tmpfs tmpfs rw\n")
blok = SYS / "devices/pci0000:00/nvme/nvme0/nvme0n1"
schrijf(blok / "size", str(1000204886016 // 512) + "\n")
schrijf(blok / "queue/rotational", "0\n")
schrijf(blok / "removable", "0\n")
schrijf(blok / "device/model", "Samsung SSD 980 PRO 1TB     \n")
schrijf(blok / "nvme0n1p3/partition", "3\n")
dm = SYS / "devices/virtual/block/dm-0"
(dm / "slaves").mkdir(parents=True)
(dm / "slaves" / "nvme0n1p3").symlink_to(blok / "nvme0n1p3")
(SYS / "class/block").mkdir(parents=True)
(SYS / "class/block/dm-0").symlink_to(dm)
(SYS / "class/block/nvme0n1p3").symlink_to(blok / "nvme0n1p3")
d = bh.disk_info(thuis)
klopt(d.device == "nvme0n1" and d.model == "Samsung SSD 980 PRO 1TB" and d.kind == "nvme" and d.size == 1000204886016,
      f"disk: through encryption and the partition to the NVMe disk ({d})")
klopt(bh.disk_info(TMP / "elders") == bh.DiskInfo(), "disk: a tmpfs folder has no disk")

# The network adapter of the default route.
schrijf(PROC / "net/route", "Iface\tDestination\tGateway\nwlp2s0\t0000A8C0\t00000000\nwlp2s0\t00000000\t0100A8C0\n")
(SYS / "class/net/wlp2s0/wireless").mkdir(parents=True)
n = bh.network_info()
klopt(n.adapter == "wlp2s0" and n.wireless, f"network: the adapter of the default route, Wi-Fi ({n})")

# The computer model.
dmi = SYS / "class/dmi/id"
schrijf(dmi / "sys_vendor", "LENOVO\n")
schrijf(dmi / "product_name", "21AH00BGMH\n")
schrijf(dmi / "product_version", "ThinkPad T14 Gen 3\n")
klopt(bh.computer_model() == "LENOVO ThinkPad T14 Gen 3", f"model: Lenovo keeps the name in product_version ({bh.computer_model()})")
schrijf(dmi / "sys_vendor", "System manufacturer\n")
schrijf(dmi / "product_name", "System Product Name\n")
schrijf(dmi / "board_vendor", "ASUSTeK COMPUTER INC.\n")
schrijf(dmi / "board_name", "ROG STRIX B550-F GAMING\n")
klopt(bh.computer_model() == "ASUSTeK ROG STRIX B550-F GAMING",
      f"model: a self-built PC gets the motherboard ({bh.computer_model()})")
schrijf(dmi / "sys_vendor", "Dell Inc.\n")
schrijf(dmi / "product_name", "XPS 13 9310\n")
klopt(bh.computer_model() == "Dell XPS 13 9310", f"model: 'Inc.' left out ({bh.computer_model()})")

# Nothing there (a container): no crash, empty facts.
shutil.rmtree(PROC)
shutil.rmtree(SYS)
klopt(bh.cpu_info().threads >= 1 and bh.disk_info(thuis) == bh.DiskInfo() and bh.network_info() == bh.NetworkInfo()
      and bh.computer_model() == "", "no /proc and /sys: no crash")
klopt(isinstance(bh.hardware(), bh.Hardware), "hardware(): always an answer")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{fouten} fout(en)")
sys.exit(1 if fouten else 0)
