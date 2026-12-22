"""BugOS: an estimate of which apps used the battery (Settings > Power > Battery usage), like Windows' Battery usage.

A small sampler runs every five minutes (bugos-battery-usage.timer, every user; it stops at once on a computer
without a system battery). Each run it reads:
  - the battery's energy (/sys/class/power_supply/<bat>/energy_now, or charge_now x voltage_now), and whether it
    is discharging;
  - each app's CPU time from its systemd unit in the user's app.slice (cgroup v2 cpu.stat usage_usec). Every app you
    start from the desktop gets its own unit (app-<desktop id>@....service or app-[flatpak-]<id>-<n>.scope), so this
    is one small file per app, no walk over every process;
  - each app's GPU time from the DRM fdinfo of its processes (drm-engine-*: ns), where the driver reports it (amdgpu,
    i915, xe, nouveau);
  - the whole computer's busy CPU time (/proc/stat): what no app used is "System" (the desktop, services, the kernel).
Between two runs on battery, the energy that went out of the battery is shared over the apps by their activity: CPU
time plus GPU time (weighted GPU_WEIGHT times a CPU second, a rough stand-in for its higher power draw). The screen
and the idle draw go with it in proportion. That is why the page says "Estimated": it is a fair share, not a meter.

Stored compactly in ~/.local/share/bugos/battery-usage:
  state.json         the last run's counters (to take differences), with the boot id and clocks
  YYYY-MM-DD.jsonl   one line per five minutes on battery: {"t": end, "s": seconds, "mwh": {app: mWh}}
Kept for KEEP_DAYS days. A suspend between two runs, a reboot or a gap longer than MAX_GAP starts afresh (that
stretch is not counted). Diagnostics: journalctl --user -t bugos-battery-usage.

Tests: BUGOS_SYS (fake /sys), BUGOS_PROC (fake /proc), BUGOS_CGROUP (fake cgroup root), XDG_DATA_HOME, and the
clock arguments of sample(). Preview: SAMPLE_USAGE.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

import bugos_config as bi

GPU_WEIGHT = 3.0         # one GPU-busy second counts as three CPU seconds
MAX_GAP = 20 * 60        # seconds: a longer gap between two runs is not counted (the timer was held up)
SUSPEND_SLACK = 30       # seconds of suspend between two runs that still count as awake (clock jitter)
KEEP_DAYS = 9            # today and what the 7-day view reaches back to: 7 days, 8 in a week in which the clock changes
SYSTEM = "system"        # the key for what no app used
USER_HZ = 100            # /proc/stat ticks per second (Linux USER_HZ)


def log(line: str) -> None:
    extra = os.environ.get("BUGOS_BATTERY_USAGE_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-battery-usage", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001
        pass


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def _proc() -> Path:
    return Path(os.environ.get("BUGOS_PROC", "/proc"))


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "bugos" / "battery-usage"


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _int(p: Path) -> int | None:
    try:
        return int(_read(p))
    except ValueError:
        return None


# ================================================================================================ battery ===

def batteries() -> list[Path]:
    """The computer's own batteries (type=Battery), not a mouse's (scope=Device)."""
    import bugos_power
    return bugos_power.system_batteries(_sys())


def has_battery() -> bool:
    if bi.VOORBEELD:
        return True
    return bool(batteries())


def energy() -> tuple[int | None, bool]:
    """(energy left in µWh over all batteries, discharging). None when a battery reports neither energy nor charge."""
    total, discharging = 0, False
    for b in batteries():
        now = _int(b / "energy_now")
        if now is None:
            charge, volt = _int(b / "charge_now"), _int(b / "voltage_now")
            if charge is None or not volt:
                return None, False
            now = charge * volt // 1_000_000          # µAh x µV -> µWh
        total += now
        discharging = discharging or _read(b / "status") == "Discharging"
    return total, discharging


# ================================================================================================== apps ===

def _unescape(text: str) -> str:
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), text)


_DESKTOP_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+-]*$")


def app_of_unit(unit: str) -> str:
    """The desktop id of an app unit ('app-org.kde.dolphin@x.service' -> 'org.kde.dolphin',
    'app-flatpak-org.mozilla.firefox-4242.scope' -> 'org.mozilla.firefox'), or '' for anything else. The same rules as
    the shell's Recently used (shell/src/appstarts.cpp)."""
    if not unit.startswith("app-"):
        return ""
    body = unit[4:]
    if body.endswith(".service"):
        body = body[:-8].split("@", 1)[0]
    elif body.endswith(".scope"):
        body = body[:-6]
        if "-" not in body:
            return ""
        body = body.rsplit("-", 1)[0]
    else:
        return ""
    dash = body.find("-")
    app = _unescape(body[dash + 1:] if dash >= 0 else body)
    app = app.removesuffix(".desktop")
    return app if app and _DESKTOP_ID.match(app) else ""


def cgroup_root() -> Path:
    return Path(os.environ.get("BUGOS_CGROUP", "/sys/fs/cgroup"))


def app_slice() -> Path:
    uid = os.getuid()
    return cgroup_root() / "user.slice" / f"user-{uid}.slice" / f"user@{uid}.service" / "app.slice"


def _cpu_usec(cg: Path) -> int:
    for line in _read(cg / "cpu.stat").splitlines():
        k, _, v = line.partition(" ")
        if k == "usage_usec":
            try:
                return int(v)
            except ValueError:
                return 0
    return 0


def _pids(cg: Path) -> list[int]:
    """Every process in this cgroup and the ones under it."""
    out = []
    try:
        for root, _dirs, files in os.walk(cg):
            if "cgroup.procs" in files:
                out += [int(x) for x in _read(Path(root) / "cgroup.procs").split() if x.isdigit()]
    except OSError:
        pass
    return out


def _gpu_clients(pids: list[int]) -> dict[str, int]:
    """{drm client id: GPU busy ns over all its engines} for these processes (DRM fdinfo)."""
    clients: dict[str, int] = {}
    proc = _proc()
    for pid in pids:
        fds = proc / str(pid) / "fd"
        try:
            names = os.listdir(fds)
        except OSError:
            continue
        for fd in names:
            try:
                if not os.readlink(fds / fd).startswith("/dev/dri/"):
                    continue
            except OSError:
                continue
            info = _read(proc / str(pid) / "fdinfo" / fd)
            client, card, busy = "", "", 0
            for line in info.splitlines():
                k, _, v = line.partition(":")
                if k == "drm-client-id":
                    client = v.strip()
                elif k == "drm-pdev":
                    card = v.strip()
                elif k.startswith("drm-engine-") and v.strip().endswith("ns"):
                    try:
                        busy += int(v.strip().split()[0])
                    except ValueError:
                        pass
            if client:   # a client id is unique per graphics card; one client can sit behind several fds
                key = f"{card}/{client}"
                clients[key] = max(clients.get(key, 0), busy)
    return clients


def apps_now() -> dict[str, dict]:
    """{desktop id: {"cpu": µs, "gpu": {client: ns}}} for every app running now (several units of one app add up)."""
    out: dict[str, dict] = {}
    try:
        units = sorted(app_slice().iterdir())
    except OSError:
        return out
    for cg in units:
        app = app_of_unit(cg.name)
        if not app or not cg.is_dir():
            continue
        entry = out.setdefault(app, {"cpu": 0, "gpu": {}})
        entry["cpu"] += _cpu_usec(cg)
        entry["gpu"].update(_gpu_clients(_pids(cg)))
    return out


def busy_cpu_usec() -> int:
    """All CPUs' busy time since boot (/proc/stat 'cpu': everything but idle and iowait), in µs."""
    for line in _read(_proc() / "stat").splitlines():
        parts = line.split()
        if parts and parts[0] == "cpu":
            vals = [int(x) for x in parts[1:] if x.isdigit()]
            busy = sum(vals[:8]) - sum(vals[3:5])          # user nice system idle iowait irq softirq steal
            return busy * 1_000_000 // USER_HZ
    return 0


def boot_id() -> str:
    return _read(_proc() / "sys" / "kernel" / "random" / "boot_id")


# ================================================================================================ sampler ===

def share(mwh: float, apps_prev: dict, apps_cur: dict, busy_delta: int) -> dict[str, float]:
    """Share mwh over the apps by their activity since the last run, the rest of the busy CPU time to System."""
    act: dict[str, float] = {}
    app_cpu = 0
    for app, cur in apps_cur.items():
        # An app (or a GPU client) that was not there last time started since then: all its time is in this stretch.
        prev = apps_prev.get(app) or {"cpu": 0, "gpu": {}}
        cpu = max(0, cur["cpu"] - prev.get("cpu", 0))
        gpu = sum(max(0, ns - prev.get("gpu", {}).get(client, 0)) for client, ns in cur["gpu"].items())
        app_cpu += cpu
        a = cpu + GPU_WEIGHT * gpu / 1000
        if a > 0:
            act[app] = a
    system = max(0, busy_delta - app_cpu)
    if system > 0:
        act[SYSTEM] = act.get(SYSTEM, 0) + system
    total = sum(act.values())
    if total <= 0:
        return {SYSTEM: round(mwh, 3)}
    return {app: round(mwh * a / total, 3) for app, a in act.items() if mwh * a / total >= 0.0005}


def sample(now: float | None = None, mono: float | None = None, boottime: float | None = None) -> str:
    """One run of the sampler. Returns what it did ('no-battery', 'baseline', 'charging', 'gap', 'suspend',
    'recorded'), for the tests and the journal."""
    if not batteries():
        return "no-battery"
    now = time.time() if now is None else now
    mono = time.monotonic() if mono is None else mono
    boottime = time.clock_gettime(time.CLOCK_BOOTTIME) if boottime is None else boottime
    e, discharging = energy()
    cur = {"boot": boot_id(), "t": now, "mono": mono, "boottime": boottime, "energy": e, "discharging": discharging,
           "busy": busy_cpu_usec(), "apps": apps_now()}
    folder = data_dir()
    try:
        prev = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = None
    result = _compare(prev, cur, folder)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / "state.json.tmp"
        tmp.write_text(json.dumps(cur, separators=(",", ":")), encoding="utf-8")
        tmp.replace(folder / "state.json")
    except OSError as e_:
        log(f"could not save the state: {e_}")
    return result


def _compare(prev: dict | None, cur: dict, folder: Path) -> str:
    if not prev or prev.get("boot") != cur["boot"]:
        return "baseline"
    dt = cur["mono"] - prev.get("mono", 0)
    if dt <= 0 or dt > MAX_GAP:
        return "gap"
    if (cur["boottime"] - prev.get("boottime", 0)) - dt > SUSPEND_SLACK:
        return "suspend"
    if not (prev.get("discharging") and cur["discharging"]) or prev.get("energy") is None or cur["energy"] is None:
        return "charging"
    used_uwh = prev["energy"] - cur["energy"]
    if used_uwh <= 0:
        return "charging"
    mwh = used_uwh / 1000
    line = {"t": int(cur["t"]), "s": int(dt), "mwh": share(mwh, prev.get("apps", {}), cur["apps"],
                                                           max(0, cur["busy"] - prev.get("busy", 0)))}
    day = time.strftime("%Y-%m-%d", time.localtime(cur["t"]))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{day}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, separators=(",", ":"), sort_keys=True) + "\n")
        prune(folder, cur["t"])
    except OSError as e:
        log(f"could not write {day}.jsonl: {e}")
    return "recorded"


def last_days(now: float, count: int) -> list[str]:
    """Today and the days before it, as the files are called. Counted in dates: the day on which the clock changes does not
    have 24 hours."""
    today = datetime.date.fromtimestamp(now)
    return [(today - datetime.timedelta(days=d)).isoformat() for d in range(count)]


def prune(folder: Path, now: float) -> None:
    keep = last_days(now, KEEP_DAYS)
    for f in folder.glob("????-??-??.jsonl"):
        if f.stem not in keep:
            try:
                f.unlink()
            except OSError:
                pass


# ================================================================================================ reading ===

@dataclass
class Usage:
    app: str          # desktop id, or SYSTEM
    percent: float    # of the battery energy used in the period
    mwh: float


SAMPLE_USAGE = {"org.mozilla.firefox": 4200.0, "system": 2600.0, "org.kde.dolphin": 380.0,
                "com.valvesoftware.Steam": 1900.0, "org.kde.konsole": 120.0}


def usage(hours: int, now: float | None = None) -> tuple[list[Usage], float]:
    """Per app, largest first, over the last 'hours' on battery: ([Usage], total mWh). Nothing on battery: ([], 0)."""
    now = time.time() if now is None else now
    if bi.VOORBEELD:
        totals = dict(bi._VB.get("battery_usage", SAMPLE_USAGE))
        if hours <= 24:
            totals = {k: v / 4 for k, v in totals.items()}
    else:
        totals = {}
        since = now - hours * 3600
        for day in sorted(last_days(now, hours // 24 + 2)):
            try:
                lines = (data_dir() / f"{day}.jsonl").read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for raw in lines:
                try:
                    rec = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or not since < rec.get("t", 0) <= now:
                    continue
                for app, mwh in (rec.get("mwh") or {}).items():
                    if isinstance(mwh, (int, float)) and mwh > 0:
                        totals[app] = totals.get(app, 0.0) + float(mwh)
    total = sum(totals.values())
    if total <= 0:
        return [], 0.0
    rows = [Usage(app, 100 * mwh / total, mwh) for app, mwh in totals.items()]
    rows.sort(key=lambda u: (-u.mwh, u.app))
    return rows, total


def main(argv: list[str]) -> int:
    if argv[:1] == ["sample"]:
        what = sample()
        if what not in ("no-battery", "recorded", "charging"):
            log(f"sample: {what}")
        return 0
    import sys
    print("usage: bugos-battery-usage sample", file=sys.stderr)
    return 2
