#!/usr/bin/env python3
"""Tests for battery usage per app (bugos_battery_usage) and Settings > Power > Battery usage.

- app_of_unit: the app units systemd and the desktop make (service, scope, Flatpak, escaped names), and what is not.
- The sampler on a fake laptop: a fake /sys battery (energy_now, or charge_now x voltage_now), a fake /proc (stat,
  boot_id, DRM fds and fdinfo) and a fake cgroup tree (user@UID.service/app.slice). A run of samples: the first is a
  baseline; on battery the drain is shared over the apps by CPU time plus weighted GPU time, the rest of the busy CPU
  to System; an app started in between counts fully; charging, a suspend, a long gap and a reboot record nothing.
- usage(): the last 24 hours and 7 days from the stored lines, largest first; old files are pruned.
- The page in preview: Beta, the period choice, an app per row with its share, "Estimated", the empty state; hidden on
  a desktop (no system battery, a mouse battery does not count).

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_battery_usage.py
"""

from __future__ import annotations

import datetime
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-battery-usage-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", TZ="UTC",
                  HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "config"), XDG_DATA_HOME=str(TMP / "data"),
                  XDG_CACHE_HOME=str(TMP / "cache"), BUGOS_SYS=str(TMP / "sys"), BUGOS_PROC=str(TMP / "proc"),
                  BUGOS_CGROUP=str(TMP / "cgroup"), BUGOS_BATTERY_USAGE_LOG=str(TMP / "usage.log"),
                  BUGOS_SETTINGS_LOG=str(TMP / "settings.log"),
                  QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
os.environ.pop("LANGUAGE", None)
time.tzset()
(TMP / "home").mkdir()

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


import bugos_battery_usage as bu  # noqa: E402
import bugos_config as bi  # noqa: E402

bi.VOORBEELD = False

# ============================================================================================== app units ===
for unit, want in [
    ("app-org.kde.dolphin@a1b2c3.service", "org.kde.dolphin"),
    ("app-flatpak-org.mozilla.firefox-4242.scope", "org.mozilla.firefox"),
    ("app-kde-org.kde.konsole-1234.scope", "org.kde.konsole"),
    ("app-gnome-com.valvesoftware.Steam-99.scope", "com.valvesoftware.Steam"),
    ("app-org.kde.kate.desktop@x.service", "org.kde.kate"),
    ("app-kde-my\\x2dapp-12.scope", "my-app"),
    ("app-plasma-baloorunner.service", "baloorunner"),
    ("app-dbus\\x3a1.2\\x2dorg.kde.kded6@0.service", ""),
    ("session-2.scope", ""),
    ("app-noscope.scope", ""),
    ("app-org.kde.dolphin.slice", ""),
]:
    got = bu.app_of_unit(unit)
    check(got == want,
          f"app_of_unit({unit!r}) = {got!r}" + (f", wanted {want!r}" if got != want else ""))

# =============================================================================================== fake world ===
SYS, PROC, CG = TMP / "sys", TMP / "proc", TMP / "cgroup"
BAT = SYS / "class" / "power_supply" / "BAT0"
UID = os.getuid()
SLICE = CG / "user.slice" / f"user-{UID}.slice" / f"user@{UID}.service" / "app.slice"


def write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def battery(energy_uwh: int, status: str = "Discharging") -> None:
    write(BAT / "type", "Battery\n")
    write(BAT / "energy_now", f"{energy_uwh}\n")
    write(BAT / "status", status + "\n")


def proc(busy_ticks: int, boot: str = "boot-1") -> None:
    # user nice system idle iowait irq softirq steal: busy = all but idle and iowait.
    write(PROC / "stat", f"cpu  {busy_ticks} 0 0 50000 700 0 0 0 0 0\ncpu0 1 0 0 1 0 0 0 0 0 0\n")
    write(PROC / "sys" / "kernel" / "random" / "boot_id", boot + "\n")


def app(unit: str, cpu_usec: int, pids: tuple[int, ...] = ()) -> None:
    write(SLICE / unit / "cpu.stat", f"usage_usec {cpu_usec}\nuser_usec {cpu_usec}\nsystem_usec 0\n")
    write(SLICE / unit / "cgroup.procs", "".join(f"{p}\n" for p in pids))


def gpu(pid: int, client: int, busy_ns: int) -> None:
    fd = PROC / str(pid) / "fd"
    fd.mkdir(parents=True, exist_ok=True)
    for n, target in (("3", "/dev/dri/renderD128"), ("4", "/dev/dri/renderD128"), ("5", "/dev/null")):
        try:
            (fd / n).unlink()
        except FileNotFoundError:
            pass
        os.symlink(target, fd / n)
    info = (f"pos:\t0\nflags:\t02100002\ndrm-driver:\tamdgpu\ndrm-pdev:\t0000:03:00.0\ndrm-client-id:\t{client}\n"
            f"drm-engine-gfx:\t{busy_ns} ns\ndrm-engine-compute:\t0 ns\ndrm-memory-vram:\t1024 KiB\n")
    write(PROC / str(pid) / "fdinfo" / "3", info)
    write(PROC / str(pid) / "fdinfo" / "4", info)      # the same client twice: counted once
    write(PROC / str(pid) / "fdinfo" / "5", "pos:\t0\n")


T0 = 1_765_000_000.0   # 2025-12-06 05:46:40 UTC
DAY = time.strftime("%Y-%m-%d", time.gmtime(T0))


def lines(day: str = DAY) -> list[dict]:
    try:
        return [json.loads(x) for x in (bu.data_dir() / f"{day}.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []


# A desktop first: no battery, or only a mouse's.
write(SYS / "class" / "power_supply" / "hidpp_battery_0" / "type", "Battery\n")
write(SYS / "class" / "power_supply" / "hidpp_battery_0" / "scope", "Device\n")
write(SYS / "class" / "power_supply" / "AC" / "type", "Mains\n")
check(not bu.has_battery() and bu.sample(T0, 100, 100) == "no-battery" and not bu.data_dir().exists(),
      "desktop (only a mouse battery): no system battery, the sampler stops and writes nothing")

battery(50_000_000)
proc(10_000)
app("app-firefox@1.service", 1_000_000, (101,))
app("app-flatpak-org.kde.kdenlive-77.scope", 0, (102,))
gpu(101, 7, 1_000_000_000)
check(bu.has_battery() and bu.energy() == (50_000_000, True), "laptop: BAT0 is a system battery, energy in µWh")
check(bu.apps_now() == {"firefox": {"cpu": 1_000_000, "gpu": {"0000:03:00.0/7": 1_000_000_000}},
                        "org.kde.kdenlive": {"cpu": 0, "gpu": {}}},
      f"apps_now: CPU from cpu.stat, GPU from the DRM fdinfo, a client behind two fds once ({bu.apps_now()})")
check(bu.busy_cpu_usec() == 100_000_000, f"/proc/stat: busy time in µs ({bu.busy_cpu_usec()})")
check(bu.sample(T0, 1000, 1000) == "baseline" and (bu.data_dir() / "state.json").exists() and not lines(),
      "first run: a baseline, nothing recorded yet")

# Five minutes on battery: 1 Wh used. Firefox 10 s CPU + 1 s GPU (x3 = 3 s), kdenlive 4 s CPU, 30 s busy in all, so
# System 30 - 14 = 16 s. Activity 13 + 4 + 16 = 33 s.
battery(49_000_000)
proc(13_000)
app("app-firefox@1.service", 11_000_000, (101,))
app("app-flatpak-org.kde.kdenlive-77.scope", 4_000_000, (102,))
gpu(101, 7, 2_000_000_000)
check(bu.sample(T0 + 300, 1300, 1300) == "recorded", "on battery: recorded")
got = lines()
want = {"firefox": round(1000 * 13 / 33, 3), "org.kde.kdenlive": round(1000 * 4 / 33, 3), "system": round(1000 * 16 / 33, 3)}
check(len(got) == 1 and got[0]["t"] == int(T0 + 300) and got[0]["s"] == 300 and got[0]["mwh"] == want,
      f"the drain shared by CPU + 3x GPU time, the rest to System ({got})")

# An app started in between (all its time counts), and Firefox's GPU client gone (no negative time).
battery(48_500_000)
proc(14_000)
app("app-org.kde.dolphin@2.service", 2_000_000)
gpu(101, 8, 500_000_000)
check(bu.sample(T0 + 600, 1600, 1600) == "recorded", "a second stretch: recorded")
mwh = lines()[-1]["mwh"]
check(set(mwh) == {"org.kde.dolphin", "firefox", "system"} and abs(sum(mwh.values()) - 500) < 0.01
      and mwh["org.kde.dolphin"] == round(500 * 2 / 11.5, 3),
      # Dolphin 2 s CPU, Firefox's new GPU client 0.5 s (x3), 10 s busy: System 8 s; 2 + 1.5 + 8 = 11.5.
      f"a new app counts fully, a new GPU client too, the share adds up to the drain ({mwh})")

# Charging, then plugged out again: the stretch while charging is not counted.
battery(49_000_000, "Charging")
proc(15_000)
check(bu.sample(T0 + 900, 1900, 1900) == "charging" and len(lines()) == 2, "charging: nothing recorded")
battery(48_900_000)
check(bu.sample(T0 + 1200, 2200, 2200) == "charging", "the first run after the charger: no drain to share yet")
battery(48_800_000, "Full")
check(bu.sample(T0 + 1500, 2500, 2500) == "charging", "full on the charger: nothing recorded")

# Suspend in between: the boot clock ran on, the monotonic clock did not.
battery(48_700_000)
bu.sample(T0 + 1800, 2800, 2800)
battery(48_000_000)
check(bu.sample(T0 + 9000, 3100, 10_100) == "suspend" and len(lines()) == 2, "a suspend in between: not counted")
battery(47_900_000)
check(bu.sample(T0 + 9300, 3400, 10_400) == "recorded", "the next stretch counts again")
battery(47_000_000)
check(bu.sample(T0 + 12000, 3400 + bu.MAX_GAP + 60, 10_400 + bu.MAX_GAP + 60) == "gap", "a long gap: not counted")
proc(100, boot="boot-2")
battery(46_000_000)
check(bu.sample(T0 + 12300, 50, 50) == "baseline", "a reboot: a fresh baseline")

# charge_now x voltage_now when a battery has no energy_now.
(BAT / "energy_now").unlink()
write(BAT / "charge_now", "4000000\n")
write(BAT / "voltage_now", "11500000\n")
check(bu.energy() == (46_000_000, True), f"charge x voltage: µAh x µV -> µWh ({bu.energy()})")

# ============================================================================================ reading back ===
folder = bu.data_dir()
for f in folder.glob("*.jsonl"):
    f.unlink()
NOW = T0 + 5 * 86400
for days_ago, t_off, rec in [(0, -3600, {"firefox": 300.0, "system": 100.0}),
                             (0, -7200, {"org.kde.dolphin": 50.0, "firefox": 0}),
                             (2, 0, {"firefox": 600.0, "com.valvesoftware.Steam": 800.0}),
                             (6, 0, {"system": 50.0}),
                             (9, 0, {"firefox": 99999.0})]:
    t = NOW - days_ago * 86400 + t_off
    with open(folder / f"{time.strftime('%Y-%m-%d', time.gmtime(t))}.jsonl", "a") as f:
        f.write(json.dumps({"t": int(t), "s": 300, "mwh": rec}) + "\n")
with open(folder / f"{time.strftime('%Y-%m-%d', time.gmtime(NOW))}.jsonl", "a") as f:
    f.write("not json\n[1]\n")
rows, total = bu.usage(24, NOW)
check([(u.app, round(u.percent)) for u in rows] == [("firefox", 67), ("system", 22), ("org.kde.dolphin", 11)]
      and total == 450, f"last 24 hours: today's lines, largest first, a broken line skipped ({rows}, {total})")
rows, total = bu.usage(168, NOW)
check([u.app for u in rows] == ["firefox", "com.valvesoftware.Steam", "system", "org.kde.dolphin"] and total == 1900,
      f"last 7 days: six days back, not nine ({[u.app for u in rows]}, {total})")
check(bu.usage(24, NOW + 30 * 86400) == ([], 0.0), "a period without battery use: nothing")
old = time.strftime("%Y-%m-%d", time.gmtime(NOW - 9 * 86400))
bu.prune(folder, NOW)
check(not (folder / f"{old}.jsonl").exists() and len(list(folder.glob("*.jsonl"))) == 3,
      f"prune: files older than {bu.KEEP_DAYS} days go")

# B276: a day on which the clock changes has 23 or 25 hours. Every half hour of the two weeks around it: the last days are all kept,
# and what was used just within the last 24 hours and the last 7 days counts. (Written out: no time zone files needed.)
wrong = []
for zone, change in (("CET-1CEST,M3.5.0,M10.5.0/3", datetime.datetime(2027, 3, 28)), ("CET-1CEST,M3.5.0,M10.5.0/3", datetime.datetime(2027, 10, 31)),
                     ("EST5EDT,M3.2.0,M11.1.0", datetime.datetime(2027, 3, 14)), ("EST5EDT,M3.2.0,M11.1.0", datetime.datetime(2027, 11, 7))):
    os.environ["TZ"] = zone
    time.tzset()
    for half_hours in range(0, 14 * 48):
        now = (change - datetime.timedelta(days=3)).timestamp() + half_hours * 1800
        today = datetime.date.fromtimestamp(now)
        for f in folder.glob("*"):
            f.unlink()
        for d in range(12):
            write(folder / f"{today - datetime.timedelta(days=d)}.jsonl", "")
        for hours, app_ in ((23.9, "day"), (167.9, "week"), (168.1, "too-old")):
            t = now - hours * 3600
            with open(folder / f"{datetime.date.fromtimestamp(t)}.jsonl", "a", encoding="utf-8") as out:
                out.write(json.dumps({"t": int(t), "s": 300, "mwh": {app_: 10.0}}) + "\n")
        bu.prune(folder, now)
        kept = sorted(f.stem for f in folder.glob("*"))
        found = [sorted(u.app for u in bu.usage(h, now)[0]) for h in (24, 168)]
        if kept != sorted(str(today - datetime.timedelta(days=d)) for d in range(bu.KEEP_DAYS)) or found != [["day"], ["day", "week"]]:
            wrong.append((time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(now)), kept[0], found))
os.environ["TZ"] = "UTC"
time.tzset()
for f in folder.glob("*"):
    f.unlink()
check(not wrong, f"B276: when the clock changes no day of battery use is lost ({len(wrong)} moments wrong, first {wrong[:2]})")

check(bu.main(["sample"]) == 0 and bu.main([]) == 2, "bugos-battery-usage sample")

# ================================================================================================== the page ===
bi.VOORBEELD = True
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402

import bugos_settings_battery_usage as page_mod  # noqa: E402
from bugos_settings_onderdelen import BETA_PAGES, BETA_ROWS  # noqa: E402
from bugos_ui import Rij  # noqa: E402

app_ = mod.maak_app("bugos-settings", "bugos-settings", ["test"])


def settle(rounds: int = 8) -> None:
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone(5000)
        app_.processEvents()


check(page_mod.percent_text(0.4) == "<1%" and page_mod.percent_text(41.6) == "42%", "percent: <1% and whole numbers")
check(page_mod.total_text(2345) == "Estimated, 2.3 Wh on battery", page_mod.total_text(2345))
win = mod.Instellingen("start")
win.resize(1000, 760)
win.show()
settle()
check(mod.GROEP_VAN["battery-usage"].sleutel == mod.GROEP_VAN["energie"].sleutel and "battery-usage" in BETA_PAGES
      and "energie/battery-usage" in BETA_ROWS, "Settings: Battery usage is a Beta page under Power")
win.ga_naar("energie")
settle()
power = win.paginas["energie"]
check(hasattr(power, "usage_row"), "Power: a Battery usage row")
win.ga_naar("battery-usage")
settle()
page = win.paginas["battery-usage"]


def app_rows() -> list[Rij]:
    return [r for r in page.apps.findChildren(Rij) if r.objectName() == "battery_usage_app"]


rows = app_rows()
check([r.property("app") for r in rows][:2] == ["org.mozilla.firefox", "system"]
      and rows[1].titel.text() == "System" and page.total.text().startswith("Estimated, "),
      f"page: the apps largest first, System by name, and 'Estimated' ({[r.property('app') for r in rows]})")
day_total = page.total.text()
page.period.knoppen[168].click()
settle()
check(page.total.text() != day_total and len(app_rows()) == len(bu.SAMPLE_USAGE), "page: Last 7 days")
bi._VB["battery_usage"] = {}
page.ververs()
settle()
texts = [r.titel.text() for r in page.apps.findChildren(Rij) if r.isVisibleTo(page)]
check(not app_rows() and "No battery use in this period" in texts and not page.total.isVisibleTo(page),
      f"page: nothing on battery yet: one line, no total ({texts})")
bi.VOORBEELD = False
shutil.rmtree(SYS / "class" / "power_supply" / "BAT0")
check(not page_mod.BatteryUsagePage.shown(), "desktop: the page is hidden (Battery usage opens Power instead)")

win.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"{failures} failure(s)." if failures else "All battery usage checks passed.")
sys.exit(1 if failures else 0)
