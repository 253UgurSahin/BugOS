#!/usr/bin/env python3
"""Tests for the sleep log: the real hook /usr/lib/systemd/system-sleep/bugos-sleep-log (bugos_sleep.py) against a
fake /sys, a temporary /run/bugos and /var/lib/bugos, and a fake 'logger' on PATH that writes what would go to the
journal.

Checked: a normal sleep (notice), a failed one (fail counter +1, warning with the device), s2idle that never reached
the low-power state (total_hw_sleep, Intel SLP_S0 and AMD s0ix counters), drain above and below the s2idle and deep
limits, a charger plugged in (no drain check), hibernate, missing counters (no false warning), no 'pre' snapshot,
a broken snapshot, history capped at 20 and readable by everyone (0644), the battery health notice once, and the
summary Troubleshoot reads.

Nothing on your computer changes. Usage:  python3 tools/test_sleep_log.py
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
HOOK = ROOT / "system_files" / "usr" / "lib" / "systemd" / "system-sleep" / "bugos-sleep-log"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-sleep-test-"))
SYS, RUN, STATE, DEBUG, BIN = TMP / "sys", TMP / "run", TMP / "state", TMP / "debug", TMP / "bin"
LOG = TMP / "journal.log"

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


BIN.mkdir(parents=True)
(BIN / "logger").write_text(f'#!/bin/sh\necho "$*" >> "{LOG}"\n')
(BIN / "logger").chmod(0o755)
ENV = dict(os.environ, PATH=f"{BIN}:{os.environ.get('PATH', '/usr/bin:/bin')}", BUGOS_SYS=str(SYS),
           BUGOS_SLEEP_RUN=str(RUN), BUGOS_STATE_DIR=str(STATE), BUGOS_DEBUGFS=str(DEBUG))


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{value}\n")


def machine(state: str = "s2idle", battery: bool = True, ac: bool = False, hw: str | None = "total") -> None:
    """A fresh fake /sys: suspend state, battery at 80 % (40 of 50 Wh), a charger, suspend_stats and a counter."""
    for d in (SYS, RUN, DEBUG):
        shutil.rmtree(d, ignore_errors=True)
    write(SYS / "power" / "mem_sleep", "[s2idle] deep" if state == "s2idle" else "s2idle [deep]")
    stats = SYS / "power" / "suspend_stats"
    for key, value in (("success", 10), ("fail", 0), ("last_failed_dev", ""), ("last_failed_errno", 0)):
        write(stats / key, value)
    if battery:
        bat = SYS / "class" / "power_supply" / "BAT0"
        for key, value in (("type", "Battery"), ("capacity", 80), ("status", "Discharging"),
                           ("energy_now", 40_000_000), ("energy_full", 50_000_000),
                           ("energy_full_design", 55_000_000), ("cycle_count", 300)):
            write(bat / key, value)
    write(SYS / "class" / "power_supply" / "AC" / "type", "Mains")
    write(SYS / "class" / "power_supply" / "AC" / "online", 1 if ac else 0)
    if hw == "total":
        write(stats / "total_hw_sleep", 5_000_000)
    elif hw == "intel":
        write(SYS / "devices" / "system" / "cpu" / "cpuidle" / "low_power_idle_system_residency_us", 1_000_000)
    elif hw == "amd":
        write(DEBUG / "amd_pmc" / "s0ix_stats", "=== S0ix statistics ===\nS0ix Entry Time: 1000\n"
                                                 "S0ix Exit Time: 2000\nResidency Time: 20")


def hook(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([str(HOOK), *args], env=ENV, capture_output=True, text=True, timeout=60, check=False)


def slept(seconds: int) -> None:
    """Pretend the PC slept this long: move the 'pre' snapshot back in time."""
    pre = RUN / "sleep-pre.json"
    data = json.loads(pre.read_text())
    data["realtime"] -= seconds
    data["boottime"] -= seconds
    pre.write_text(json.dumps(data))


def journal() -> list[str]:
    try:
        return LOG.read_text().splitlines()
    except OSError:
        return []


def history() -> list[dict]:
    try:
        return json.loads((STATE / "sleep-history.json").read_text())
    except (OSError, ValueError):
        return []


def cycle(seconds: int, change=None, action: str = "suspend") -> tuple[str, dict]:
    """pre, sleep, change the fake /sys as the sleep would, post: (the journal line, the history entry)."""
    LOG.unlink(missing_ok=True)
    r1 = hook("pre", action)
    slept(seconds)
    if change:
        change()
    r2 = hook("post", action)
    lines = [x for x in journal() if "bugos-sleep" in x]
    assert r1.returncode == 0 and r2.returncode == 0, (r1.stderr, r2.stderr)
    return (lines[-1] if lines else ""), (history()[-1] if history() else {})


def battery_to(percent: float):
    return lambda: write(SYS / "class" / "power_supply" / "BAT0" / "energy_now", int(50_000_000 * percent / 100))


def counter_plus(us: int):
    def change():
        path = SYS / "power" / "suspend_stats" / "total_hw_sleep"
        write(path, int(path.read_text()) + us)
    return change


check(HOOK.exists() and HOOK.stat().st_mode & stat.S_IXUSR and HOOK.read_text().startswith("#!/usr/bin/python3"),
      "the hook is in /usr/lib/systemd/system-sleep and executable")

# 1. A normal night on s2idle: notice, battery and residency in the line.
machine()
line, e = cycle(7 * 3600 + 12 * 60, lambda: (battery_to(74.4)(), counter_plus(int(0.98 * (7 * 3600 + 12 * 60) * 1e6))()))
check(line == "-t bugos-sleep -p user.notice suspend s2idle 7h12m ok, battery 80%->74% (0.78%/h), residency 98%"
      and e["result"] == "ok" and e["state"] == "s2idle" and e["battery"] == [80, 74] and e["residency"] == 98,
      f"normal sleep: one notice line ({line!r})")
check(not (RUN / "sleep-pre.json").exists(), "the 'pre' snapshot is removed after 'post'")

# 2. Failed: the fail counter grew; the device that refused is named.
machine()


def failed():
    write(SYS / "power" / "suspend_stats" / "fail", 1)
    write(SYS / "power" / "suspend_stats" / "last_failed_dev", "0000:00:14.0")
    write(SYS / "power" / "suspend_stats" / "last_failed_errno", -16)


line, e = cycle(3, failed)
check(line == "-t bugos-sleep -p user.warning suspend failed: device 0000:00:14.0 errno -16"
      and e["result"] == "failed" and e["device"] == "0000:00:14.0",
      f"failed sleep: a warning with the device and errno ({line!r})")

# 3. s2idle that never reached the low-power state: the counter did not move.
machine()
line, e = cycle(2 * 3600, battery_to(78))
check("-p user.warning" in line and " shallow" in line and "residency 0%" in line and e["result"] == "shallow",
      f"s2idle, two hours, total_hw_sleep unchanged: shallow, warning ({line!r})")
machine()
line, e = cycle(300, battery_to(79.9))
check(e["result"] == "ok", "s2idle, five minutes, counter unchanged: too short to judge, ok")
machine(hw="intel")


def intel_plus():
    p = SYS / "devices" / "system" / "cpu" / "cpuidle" / "low_power_idle_system_residency_us"
    write(p, int(p.read_text()) + 3000 * 1_000_000)


line, e = cycle(3600, intel_plus)
check(e["result"] == "ok" and e["residency"] == 83, f"Intel SLP_S0 residency counter ({line!r})")
machine(hw="intel")
line, e = cycle(3600)
check(e["result"] == "shallow", "Intel counter unchanged: shallow")
machine(hw="amd")
line, e = cycle(3600, lambda: write(DEBUG / "amd_pmc" / "s0ix_stats", "S0ix Entry Time: 5000\nS0ix Exit Time: 9000\n"
                                                                     "Residency Time: 3240000000"))
check(e["result"] == "ok" and e["residency"] == 90, f"AMD s0ix_stats: a new entry with its residency ({line!r})")
machine(hw="amd")
line, e = cycle(3600)
check(e["result"] == "shallow", "AMD s0ix entry time unchanged: shallow")

# 4. Drain: above and below the limits (s2idle 3 %/h, deep 1.5 %/h), only on battery and after an hour.
machine()
line, e = cycle(4 * 3600, lambda: (battery_to(64)(), counter_plus(3 * 3600 * 10**6)()))
check(e["result"] == "drain" and e["rate"] == 4.0 and "-p user.warning" in line and "above 3.0%/h" in line,
      f"s2idle, 4 %/h on battery: drain, warning ({line!r})")
machine()
line, e = cycle(4 * 3600, lambda: (battery_to(72)(), counter_plus(3 * 3600 * 10**6)()))
check(e["result"] == "ok" and e["rate"] == 2.0, f"s2idle, 2 %/h: below the limit, ok ({line!r})")
machine(state="deep", hw=None)
line, e = cycle(4 * 3600, battery_to(72))
check(e["result"] == "drain" and e["state"] == "deep" and e["residency"] is None and "above 1.5%/h" in line,
      f"deep (S3), 2 %/h: drain (deep has the lower limit); no counter, no residency ({line!r})")
machine()
line, e = cycle(40 * 60, lambda: (battery_to(70)(), counter_plus(30 * 60 * 10**6)()))
check(e["result"] == "ok" and e["rate"] == 15.0, f"s2idle, 40 minutes at 15 %/h: too short for a drain verdict ({line!r})")
machine(ac=True)
line, e = cycle(4 * 3600, lambda: (battery_to(60)(), counter_plus(3 * 3600 * 10**6)()))
check(e["result"] == "ok", f"charger plugged in: no drain check ({line!r})")
machine()
line, e = cycle(6 * 3600, battery_to(70), action="hibernate")
check(e["result"] == "ok" and e["action"] == "hibernate" and e["state"] is None and e["residency"] is None
      and line == "-t bugos-sleep -p user.notice hibernate 6h00m ok, battery 80%->70% (1.67%/h)",
      f"hibernate: logged, no drain, shallow or residency check ({line!r})")

# 5. A PC without the counters (or without a battery): never a false warning.
machine(battery=False, hw=None)
shutil.rmtree(SYS / "power" / "suspend_stats")
line, e = cycle(8 * 3600)
check(e["result"] == "ok" and e["battery"] is None and e["residency"] is None and "-p user.notice" in line
      and line.endswith("suspend s2idle 8h00m ok"), f"no suspend_stats, no counter, no battery: ok ({line!r})")

# 5b. B272: some firmware forgets the charge limit during a sleep, and UPower only writes it when it starts. The hook asks
# UPower to write it again, also when there is no 'pre' to compare with.
END = SYS / "class" / "power_supply" / "BAT0" / "charge_control_end_threshold"
CALLS = TMP / "busctl.log"
(BIN / "busctl").write_text(f"""#!/bin/sh
echo "$*" >> "{CALLS}"
case "$*" in *" get-property "*) printf 'b true\\nb true\\nu 75\\nu 80\\n';; *" EnableChargeThreshold b true") echo 80 > "{END}";; esac
""")
(BIN / "busctl").chmod(0o755)
for forgets, with_pre in ((True, True), (True, False), (False, True)):
    machine()
    write(END, 80)
    CALLS.write_text("")
    if with_pre:
        hook("pre", "suspend")
    write(END, 100 if forgets else 80)
    r = hook("post", "suspend")
    calls = CALLS.read_text().splitlines()
    check(r.returncode == 0 and END.read_text() == "80\n" and any("EnableChargeThreshold b true" in c for c in calls) is forgets
          and (forgets or calls == []) and (with_pre or not r.stderr),
          f"B272: the charge limit is {'written again' if forgets else 'left alone'} after a sleep"
          f"{'' if with_pre else ', also without a snapshot'} ({END.read_text().strip()}%, {calls})")
(BIN / "busctl").unlink()

# 6. No 'pre' (the hook was installed while the PC slept), a broken one, or wrong arguments: nothing, exit 0.
before = len(history())
LOG.unlink(missing_ok=True)
r = hook("post", "suspend")
RUN.mkdir(parents=True, exist_ok=True)
(RUN / "sleep-pre.json").write_text("{broken")
r2 = hook("post", "suspend")
r3 = hook("sideways")
check(r.returncode == r2.returncode == r3.returncode == 0 and len(history()) == before and not journal(),
      "no or a broken 'pre' snapshot, or odd arguments: nothing logged, exit 0 (never blocks sleep)")

# 7. History: the last 20, readable by everyone; the battery health notice once.
for _ in range(22):
    machine()
    cycle(60)
path = STATE / "sleep-history.json"
check(len(history()) == 20 and oct(path.stat().st_mode & 0o777) == "0o644",
      f"history: the last 20 sleeps, mode 0644 ({len(history())}, {oct(path.stat().st_mode & 0o777)})")
machine()
write(SYS / "class" / "power_supply" / "BAT0" / "energy_full", 43_400_000)
cycle(60)
first = [x for x in journal() if "bugos-power" in x]
cycle(60)
second = [x for x in journal() if "bugos-power" in x]
check(first == ["-t bugos-power -p user.notice battery BAT0 health 79% (full 43.4 Wh, design 55.0 Wh, 300 cycles)"]
      and not second, f"battery health below 80 %: one notice, not on every sleep ({first}, {second})")

# 8. What Troubleshoot and the help report read.
os.environ.update(BUGOS_STATE_DIR=str(STATE))
import bugos_sleep as sleep  # noqa: E402

kind, lines = sleep.summary(path)
check(kind is None and len(lines) == 10 and lines[0].startswith("suspend s2idle"),
      f"summary: no problem in the last three, the last ten lines newest first ({kind}, {lines[:1]})")
entries = history()
entries[-2]["result"] = "failed"
path.write_text(json.dumps(entries))
check(sleep.summary(path)[0] == "failed" and sleep.problem(sleep.read_history(path))[1] is False,
      "summary: a failed sleep two sleeps ago is still a problem (not the very last one)")
check(sleep.mem_sleep(SYS) == "s2idle" and sleep.duration_text(45 * 60) == "45m" and sleep.duration_text(20) == "20s",
      "mem_sleep and the duration in the journal line")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
