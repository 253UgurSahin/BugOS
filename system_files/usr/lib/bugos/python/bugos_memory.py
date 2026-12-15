"""Where the memory in use goes, for the memory log (bugos-memory-log).

Task Manager shows how much memory is in use (MemTotal - MemAvailable) and what every program uses. Memory that
belongs to no program (a leak in the kernel, a driver or the graphics card) then only shows as a big 'in use' next to
a short list of small programs, and a restart makes it go away before anyone can see where it was. So a small timer (bugos-memory-log.timer) looks
every few minutes and, only when something is wrong, writes the breakdown below to the journal (journalctl --user -u
bugos-memory-log), like the resource exhaustion detector of Windows: silent while all is well, a warning with the
numbers when it is not. It is not shown in Task Manager itself.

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

# When the memory is "unusual" (worth a warning in the journal):
# - more than this part of all memory belongs to no program (a normal desktop: about 1-2 GB of kernel and driver), or
UNUSUAL_NO_PROGRAM_SHARE = 0.10
UNUSUAL_NO_PROGRAM_MIN = 4 << 30
# - less than this part of all memory is still available (whatever the cause: then the biggest programs matter).
LOW_AVAILABLE_SHARE = 0.10
# While it stays unusual, the warning repeats at most this often, so the journal shows how it grows without filling up.
REPEAT_SECONDS = 30 * 60
STATE_NAME = "bugos-memory-state"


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


def unusual(parts: dict[str, int], total: int) -> str:
    """Why this breakdown is worth a warning: "no_program" (memory that closing programs does not give back),
    "low" (almost nothing available), or "" when all is well."""
    if total <= 0:
        return ""
    if parts.get("outside_programs", 0) >= max(UNUSUAL_NO_PROGRAM_MIN, total * UNUSUAL_NO_PROGRAM_SHARE):
        return "no_program"
    if total - parts.get("in_use", 0) < total * LOW_AVAILABLE_SHARE:
        return "low"
    return ""


def state_path() -> Path:
    """Where the last warning is remembered: in the runtime directory, so a restart starts clean."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(runtime) / STATE_NAME


def check(now: float | None = None, state: Path | None = None) -> tuple[str, str]:
    """Look once. Returns (level, line): ("warning", line) when the memory is unusual (again at most every
    REPEAT_SECONDS while it stays so), ("notice", line) once when it is back to normal, ("", "") otherwise."""
    now = time.time() if now is None else now
    state = state or state_path()
    info = meminfo()
    parts = memory_breakdown(info, gpu_system_memory(), zram_memory())
    reason = unusual(parts, info.get("MemTotal", 0))
    try:
        last_reason, last_time = state.read_text().split()
        last = float(last_time)
    except (OSError, ValueError):
        last_reason, last = "", 0.0
    if not reason:
        if not last_reason:
            return "", ""
        _forget(state)
        return "notice", "memory back to normal: " + log_line(now)
    if reason == last_reason and 0 <= now - last < REPEAT_SECONDS:
        return "", ""
    try:
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(f"{reason} {now}\n")
    except OSError:
        pass
    what = "belongs to no program" if reason == "no_program" else "almost none available"
    return "warning", f"memory unusual ({what}): " + log_line(now)


def _forget(state: Path) -> None:
    try:
        state.unlink()
    except OSError:
        pass
