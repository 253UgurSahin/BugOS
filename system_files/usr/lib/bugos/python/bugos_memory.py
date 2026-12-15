"""Where the memory in use goes, for the memory log (bugos-memory-log).

Task Manager shows how much memory is in use (MemTotal - MemAvailable) and what every program uses. Memory that
belongs to no program (a leak in the kernel, a driver or the graphics card) then only shows as a big 'in use' next to
a short list of small programs, and a restart makes it go away before anyone can see where it was. So a small timer
(bugos-memory-log.timer) writes the breakdown below to ~/.cache/bugos/memory.log every few minutes. It is not shown
in Task Manager itself.

No Qt here: the timer runs this every few minutes, and loading PySide6 for that would cost more than it measures.
BUGOS_PROC and BUGOS_SYS point at a fake /proc and /sys for the tests, like bugos_tasks.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# The parts of the memory in use, in this order. Memory that is in use but in none of the other parts lands in
# "unaccounted".
BREAKDOWN_PARTS = ("programs", "files", "zram", "hugepages", "kernel", "gpu", "unaccounted")
# The parts closing programs does not give back: "belongs to no program". Files in memory (Shmem) and compressed swap
# are left out on purpose: programs' shared memory (browsers, Wayland buffers) and swapped-out program pages live
# there, and they do go away when those programs close.
OUTSIDE_PROGRAMS = ("hugepages", "kernel", "gpu", "unaccounted")

LOG_NAME = "memory.log"
LOG_MAX_BYTES = 1 << 20   # about two weeks of lines at one every five minutes; then one older file is kept


def proc_dir() -> Path:
    return Path(os.environ.get("BUGOS_PROC", "/proc"))


def sys_dir() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def read(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


def number(text: str) -> int:
    text = text.strip()
    return int(text) if text.isdigit() else 0


def meminfo() -> dict[str, int]:
    """Every line of /proc/meminfo; amounts in kB become bytes (counters without a unit stay as they are)."""
    values: dict[str, int] = {}
    for line in read(proc_dir() / "meminfo").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            values[parts[0].rstrip(":")] = int(parts[1]) * (1024 if len(parts) > 2 else 1)
    return values


def memory_breakdown(info: dict[str, int], gpu_ram: int = 0, zram: int = 0) -> dict[str, int]:
    """Where the memory in use (MemTotal - MemAvailable) goes, in bytes:

      programs     the programs' own memory (AnonPages: what they allocated, not their code or shared files)
      files        files kept in memory (/tmp, /dev/shm and other tmpfs) and memory programs share (Shmem); on
                   Intel graphics also the graphics card's buffers (i915 keeps them in shmem)
      zram         compressed swap kept in memory: zram devices (mm_stat) and the zswap pool (Zswap)
      hugepages    the reserved huge page pool (Hugetlb, every size), in use whether a program uses it or not
      kernel       the kernel's own memory: unreclaimable slab, page tables, per-CPU memory, vmalloc and stacks
      gpu          system memory the graphics card borrowed (amdgpu GTT). Userptr buffers (ROCm) are also program
                   memory, so this can overlap with programs; the cap below keeps the total right
      unaccounted  in use, but in none of the above: the kernel's free-memory reserves (si_mem_available keeps the
                   low watermark out of 'available') and memory drivers took for themselves

    Every part is capped by what is left of the memory in use, in this order, so together they are exactly that.
    "in_use" is the total and "outside_programs" what closing programs does not give back (OUTSIDE_PROGRAMS)."""
    in_use = max(info.get("MemTotal", 0) - info.get("MemAvailable", 0), 0)
    # Kernel stacks are vmalloc'd (CONFIG_VMAP_STACK, the default on x86_64 and arm64): then they are in VmallocUsed
    # as well as KernelStack. Counting the larger of the two never counts them twice.
    vmalloc_and_stacks = max(info.get("VmallocUsed", 0), info.get("KernelStack", 0))
    raw = {
        "programs": info.get("AnonPages", 0),
        "files": info.get("Shmem", 0),
        "zram": max(zram, 0) + info.get("Zswap", 0),
        "hugepages": info.get("Hugetlb", 0),
        "kernel": vmalloc_and_stacks + sum(info.get(k, 0) for k in ("SUnreclaim", "PageTables", "SecPageTables",
                                                                      "Percpu")),
        "gpu": max(gpu_ram, 0),
    }
    parts, left = {}, in_use
    for part, value in raw.items():
        parts[part] = min(max(value, 0), left)
        left -= parts[part]
    parts["unaccounted"] = left
    parts["in_use"] = in_use
    parts["outside_programs"] = sum(parts[p] for p in OUTSIDE_PROGRAMS)
    return parts


def gpu_system_memory() -> int:
    """Bytes of system memory (not video memory) the graphics cards use now: amdgpu's mem_info_gtt_used per card.
    Nvidia and Intel do not tell this in /sys; then 0."""
    total, seen = 0, set()
    for card in sorted((sys_dir() / "class" / "drm").glob("card[0-9]*")):
        if "-" in card.name:
            continue   # card0-HDMI-A-1: a connector, not a card
        device = card / "device"
        try:
            real = os.path.realpath(device)
        except OSError:
            real = str(device)
        if real in seen:
            continue
        seen.add(real)
        total += number(read(device / "mem_info_gtt_used"))
    return total


def zram_memory() -> int:
    """Bytes of memory the zram swap devices take (mem_used_total, the third number of mm_stat)."""
    total = 0
    for device in sorted((sys_dir() / "block").glob("zram[0-9]*")):
        fields = read(device / "mm_stat").split()
        if len(fields) >= 3 and fields[2].isdigit():
            total += int(fields[2])
    return total


def top_processes(count: int = 5) -> list[tuple[str, int]]:
    """The processes with the most resident memory (VmRSS), as (name, bytes), the biggest first. Every user's
    processes: /proc/<pid>/status can be read for all of them."""
    found = []
    for entry in proc_dir().iterdir():
        if not entry.name.isdigit():
            continue
        name, rss = "", 0
        for line in read(entry / "status").splitlines():
            if line.startswith("Name:"):
                name = line[5:].strip()
            elif line.startswith("VmRSS:"):
                fields = line.split()
                rss = int(fields[1]) * 1024 if len(fields) > 1 and fields[1].isdigit() else 0
                break
        if name and rss:
            found.append((name, rss))
    found.sort(key=lambda x: -x[1])
    return found[:count]


def size(n: int) -> str:
    """Short and the same width for every line of the log: '4.6G', '215M', '0'."""
    if n <= 0:
        return "0"
    if n >= 1 << 30:
        return f"{n / (1 << 30):.1f}G"
    return f"{max(round(n / (1 << 20)), 1)}M"


def log_line(now: float | None = None) -> str:
    """One line for the log: the time, the memory in use and its parts, how much belongs to no program, and the
    five biggest processes."""
    info = meminfo()
    parts = memory_breakdown(info, gpu_system_memory(), zram_memory())
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    fields = [f"in_use={size(parts['in_use'])}/{size(info.get('MemTotal', 0))}"]
    fields += [f"{p}={size(parts[p])}" for p in BREAKDOWN_PARTS]
    fields.append(f"no_program={size(parts['outside_programs'])}")
    top = ", ".join(f"{name} {size(rss)}" for name, rss in top_processes())
    return f"{stamp} {' '.join(fields)} | top: {top}"


def log_dir() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "bugos"


def write_log(line: str, directory: Path | None = None, max_bytes: int = LOG_MAX_BYTES) -> Path:
    """Add a line to memory.log. Past max_bytes the log becomes memory.log.1 (replacing an older one) first."""
    directory = directory or log_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / LOG_NAME
    try:
        if path.stat().st_size >= max_bytes:
            path.replace(directory / (LOG_NAME + ".1"))
    except OSError:
        pass
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    return path
