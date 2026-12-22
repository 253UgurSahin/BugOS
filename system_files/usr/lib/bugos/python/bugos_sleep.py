"""Sleep log: every suspend and hibernate, checked afterwards, the way Windows keeps a sleep study. No Qt; tested in
tools/test_sleep_log.py.

systemd-sleep runs /usr/lib/systemd/system-sleep/bugos-sleep-log as root with 'pre' before the PC sleeps and 'post'
after it wakes (also after a failed attempt). 'pre' saves a snapshot to /run/bugos/sleep-pre.json; 'post' compares:

  ok       nothing wrong
  failed   /sys/power/suspend_stats/fail grew (the device that refused is in last_failed_dev)
  shallow  s2idle, slept more than 10 minutes, and the hardware sleep counter did not move: the PC never reached its
           low-power state
  drain    on battery, slept more than an hour, and the charge dropped faster than DRAIN_S2IDLE / DRAIN_DEEP %/h

After waking up the hook also has the charge limit written again when the firmware forgot it
(bugos_power.charge_limit_after_sleep).

One line per sleep goes to the journal (journalctl -t bugos-sleep), notice when fine, warning otherwise, and the
result to /var/lib/bugos/sleep-history.json (the last 20, readable by everyone). Settings > Power reads that file and
shows one line only when one of the last three sleeps went wrong. A check whose counter this PC does not have is
skipped, never guessed. A sleep that logind or game mode blocked never reaches systemd-sleep, so it is not logged.

Hardware sleep counters, first one found:
  /sys/power/suspend_stats/total_hw_sleep (µs, kernel 6.4+, AMD and Intel with s2idle)
  /sys/devices/system/cpu/cpuidle/low_power_idle_system_residency_us (Intel, µs)
  /sys/kernel/debug/amd_pmc/s0ix_stats (AMD, needs debugfs; the hook runs as root)

BUGOS_SYS replaces /sys, BUGOS_SLEEP_RUN /run/bugos, BUGOS_STATE_DIR /var/lib/bugos and BUGOS_DEBUGFS
/sys/kernel/debug (tests).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import bugos_power as power

DRAIN_S2IDLE = 3.0          # %/h on s2idle (Modern Standby) above which a sleep counts as draining
DRAIN_DEEP = 1.5            # %/h on deep (S3)
DRAIN_MIN_HOURS = 1.0       # shorter sleeps are too short to judge the drain
SHALLOW_MIN_SECONDS = 600   # shorter sleeps may not reach the low-power state yet
HISTORY_MAX = 20
RECENT = 3                  # Settings warns when one of the last RECENT sleeps went wrong

PRE_FILE = "sleep-pre.json"
HISTORY_FILE = "sleep-history.json"
POWER_FILE = "power.json"


def sys_root() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def run_dir() -> Path:
    return Path(os.environ.get("BUGOS_SLEEP_RUN", "/run/bugos"))


def state_dir() -> Path:
    return Path(os.environ.get("BUGOS_STATE_DIR", "/var/lib/bugos"))


def debugfs() -> Path:
    return Path(os.environ.get("BUGOS_DEBUGFS", "/sys/kernel/debug"))


def history_file() -> Path:
    return state_dir() / HISTORY_FILE


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _int(path: Path) -> int | None:
    try:
        return int(_read(path))
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------ reading ---

def mem_sleep(root: Path | None = None) -> str | None:
    """The suspend state the kernel uses: 's2idle' or 'deep' (the entry in brackets of /sys/power/mem_sleep)."""
    text = _read((root or sys_root()) / "power" / "mem_sleep")
    for word in text.split():
        if word.startswith("[") and word.endswith("]"):
            return word[1:-1]
    return None


def battery_level(root: Path) -> dict | None:
    """Charge of the system batteries together (% with decimals when energy_now/charge_now exist), and whether the
    PC runs on a charger. None without a battery."""
    now = full = 0
    exact = True
    capacities = []
    charging = False
    for p in power.system_batteries(root):
        n, f = None, None
        for a, b in (("energy_now", "energy_full"), ("charge_now", "charge_full")):
            n, f = _int(p / a), _int(p / b)
            if n is not None and f:
                break
        if n is not None and f:
            now, full = now + n, full + f
        else:
            exact = False
        cap = _int(p / "capacity")
        if cap is not None:
            capacities.append(cap)
        charging = charging or _read(p / "status") == "Charging"
    if not capacities and not full:
        return None
    percent = 100 * now / full if exact and full else sum(capacities) / len(capacities)
    return {"percent": round(percent, 2), "ac": charging or _on_ac(root)}


def _on_ac(root: Path) -> bool:
    try:
        entries = sorted((root / "class" / "power_supply").iterdir())
    except OSError:
        return False
    return any(_read(p / "type") in ("Mains", "USB") and _read(p / "online") == "1" for p in entries)


def hw_sleep_counter(root: Path, debug: Path) -> dict | None:
    """The hardware sleep counter of this PC: {'source', 'value'} (µs, or the AMD entry time), or None."""
    total = _int(root / "power" / "suspend_stats" / "total_hw_sleep")
    if total is not None:
        return {"source": "total_hw_sleep", "value": total}
    intel = _int(root / "devices" / "system" / "cpu" / "cpuidle" / "low_power_idle_system_residency_us")
    if intel is not None:
        return {"source": "intel_slp_s0", "value": intel}
    stats = _read(debug / "amd_pmc" / "s0ix_stats")
    if stats:
        values = {}
        for line in stats.splitlines():
            key, _, value = line.partition(":")
            if value.strip().isdigit():
                values[key.strip()] = int(value.strip())
        if "S0ix Entry Time" in values:
            return {"source": "amd_pmc", "value": values["S0ix Entry Time"],
                    "residency": values.get("Residency Time", 0)}
    return None


def snapshot(action: str = "suspend") -> dict:
    """What 'pre' saves and 'post' compares with."""
    root = sys_root()
    stats = root / "power" / "suspend_stats"
    return {
        "action": action,
        "realtime": time.time(),
        "boottime": time.clock_gettime(time.CLOCK_BOOTTIME),
        "state": mem_sleep(root),
        "battery": battery_level(root),
        "success": _int(stats / "success"),
        "fail": _int(stats / "fail"),
        "last_failed_dev": _read(stats / "last_failed_dev"),
        "last_failed_errno": _read(stats / "last_failed_errno"),
        "hw": hw_sleep_counter(root, debugfs()),
    }


# ------------------------------------------------------------------------------------------------ judging ---

def compare(pre: dict, post: dict) -> dict:
    """One history entry: what kind of sleep, how long, and the result (ok, failed, shallow or drain)."""
    action = pre.get("action") or "suspend"
    seconds = max(0.0, float(post.get("boottime", 0)) - float(pre.get("boottime", 0)))
    state = pre.get("state") if action in ("suspend", "suspend-then-hibernate") else None
    entry = {"time": round(float(post.get("realtime") or time.time())), "action": action, "state": state,
             "duration": round(seconds), "result": "ok", "battery": None, "rate": None, "residency": None,
             "device": "", "errno": ""}
    bat_pre, bat_post = pre.get("battery"), post.get("battery")
    if bat_pre and bat_post:
        entry["battery"] = [round(bat_pre["percent"]), round(bat_post["percent"])]
        if seconds > 0:
            entry["rate"] = round((bat_pre["percent"] - bat_post["percent"]) / (seconds / 3600), 2)
    hw_pre, hw_post = pre.get("hw"), post.get("hw")
    slept_hw = None
    # The counters measure s2idle (S0ix); deep (S3) and hibernate switch the PC off, so they say nothing there.
    if state == "s2idle" and hw_pre and hw_post and hw_pre.get("source") == hw_post.get("source"):
        if hw_post["source"] == "amd_pmc":
            slept_hw = hw_post.get("residency", 0) if hw_post["value"] != hw_pre["value"] else 0
        else:
            slept_hw = max(0, hw_post["value"] - hw_pre["value"])
        if seconds > 0:
            entry["residency"] = min(100, round(100 * slept_hw / (seconds * 1e6)))
    if pre.get("fail") is not None and post.get("fail") is not None and post["fail"] > pre["fail"]:
        entry.update(result="failed", device=post.get("last_failed_dev") or "",
                     errno=post.get("last_failed_errno") or "")
        return entry
    if state == "s2idle" and seconds > SHALLOW_MIN_SECONDS and slept_hw == 0:
        entry["result"] = "shallow"
        return entry
    on_battery = bat_pre and bat_post and not bat_pre.get("ac") and not bat_post.get("ac")
    limit = DRAIN_S2IDLE if state == "s2idle" else DRAIN_DEEP if state == "deep" else None
    if on_battery and limit is not None and seconds > DRAIN_MIN_HOURS * 3600 and entry["rate"] is not None \
            and entry["rate"] > limit:
        entry["result"] = "drain"
    return entry


def duration_text(seconds: float) -> str:
    """7h12m, 45m, 30s (journal)."""
    s = round(seconds)
    if s < 60:
        return f"{s}s"
    h, m = divmod(s // 60, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m"


def log_line(e: dict) -> str:
    """'suspend s2idle 7h12m ok, battery 81%->74% (0.97%/h), residency 98%' or
    'suspend failed: device 0000:00:14.0 errno -16'."""
    action = e.get("action") or "suspend"
    if e.get("result") == "failed":
        return f"{action} failed: device {e.get('device') or 'unknown'} errno {e.get('errno') or 'unknown'}"
    head = " ".join(x for x in (action, e.get("state") or "", duration_text(e.get("duration") or 0)) if x)
    parts = []
    if e.get("battery"):
        a, b = e["battery"]
        rate = f" ({e['rate']:.2f}%/h)" if e.get("rate") is not None else ""
        parts.append(f"battery {a}%->{b}%{rate}")
    if e.get("residency") is not None:
        parts.append(f"residency {e['residency']}%")
    result = e.get("result") or "ok"
    if result == "drain":
        limit = DRAIN_S2IDLE if e.get("state") == "s2idle" else DRAIN_DEEP
        parts.append(f"above {limit}%/h")
    return f"{head} {result}" + (", " + ", ".join(parts) if parts else "")


# ------------------------------------------------------------------------------------------------ history ---

def read_history(path: Path | None = None) -> list[dict]:
    """The sleep history, oldest first ([] when there is none or it is broken)."""
    try:
        data = json.loads((path or history_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict) and e.get("result")] if isinstance(data, list) else []


def append_history(entry: dict, path: Path | None = None) -> bool:
    path = path or history_file()
    return power.write_json(path, (read_history(path) + [entry])[-HISTORY_MAX:])


def problem(history: list[dict]) -> tuple[str, bool, dict] | None:
    """The newest problem among the last RECENT sleeps: (kind, is it the very last sleep, entry), or None while
    they all went fine. Kind: failed, shallow or drain."""
    recent = history[-RECENT:]
    for i, e in enumerate(reversed(recent)):
        if e.get("result") in ("failed", "shallow", "drain"):
            return e["result"], i == 0, e
    return None


def summary(path: Path | None = None) -> tuple[str | None, list[str]]:
    """For Troubleshoot and the help report: the problem kind (or None) and the journal lines of the last ten
    sleeps, newest first."""
    history = read_history(path)
    found = problem(history)
    return (found[0] if found else None), [log_line(e) for e in reversed(history[-10:])]


# --------------------------------------------------------------------------------------------- the hook ---

def journal(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-sleep)."""
    if shutil.which("logger"):
        try:
            subprocess.run(["logger", "-t", "bugos-sleep", "-p", "user.warning" if warning else "user.notice", line],
                           capture_output=True, timeout=5, check=False)
            return
        except (OSError, subprocess.SubprocessError):
            pass
    print(f"bugos-sleep: {line}", file=sys.stderr)


def pre(action: str) -> None:
    power.write_json(run_dir() / PRE_FILE, snapshot(action))


def post(action: str) -> dict | None:
    pre_file = run_dir() / PRE_FILE
    try:
        before = json.loads(pre_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None   # no 'pre' (a hook that was installed while the PC slept): nothing to compare
    try:
        pre_file.unlink()
    except OSError:
        pass
    entry = compare(before, snapshot(before.get("action") or action))
    journal(log_line(entry), warning=entry["result"] != "ok")
    append_history(entry)
    # The battery health crossing below 80 %, once (also checked here: the hook already runs as root).
    notice = power.health_notice(power.battery_health(sys_root()), state_dir() / POWER_FILE)
    if notice:
        power.log(notice)
    return entry


def main(argv: list[str]) -> int:
    """bugos-sleep-log pre|post suspend|hibernate|hybrid-sleep|suspend-then-hibernate. Always exits 0: a log must
    never stop the PC from sleeping or waking."""
    if len(argv) < 2 or argv[0] not in ("pre", "post"):
        return 0
    action = argv[1] if argv[1] in ("suspend", "hibernate", "hybrid-sleep", "suspend-then-hibernate") else "suspend"
    try:
        if argv[0] == "pre":
            pre(action)
        else:
            try:
                post(action)
            finally:
                power.charge_limit_after_sleep(sys_root())
    except Exception as e:  # noqa: BLE001
        journal(f"{argv[0]} {action}: {type(e).__name__}: {e}", warning=True)
    return 0
