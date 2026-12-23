#!/usr/bin/env python3
"""Tests for Settings > Power: power mode, battery health and charge limit (bugos_power, bugos_settings_power).

- Battery health from a fake /sys: energy_* and charge_* batteries, two batteries summed, design 0 and 130 % hidden,
  79 % "Service recommended", no cycle count -> no row; the journal line and the once-only notice (power.json).
- Charge limit over UPower: busctl output parsing, unsupported batteries, the exact EnableChargeThreshold call,
  failures to the journal.
- Power mode: one backend for Settings and the quick menu (bugos_quick_tiles and bugos-start-data use bugos_power),
  the Windows 11 names, the same names in QuickMenu.qml.
- The page offscreen: Battery health with Details, Charge limit (switch, unsupported, desktop), "plugged in, charge
  limit on", the sleep line in the right card, and the Power mode section and toast.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_power.py
"""

from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
QML = ROOT / "system_files" / "usr" / "share" / "plasma" / "plasmoids" / "org.bugos.quickmenu" / "contents" / "ui" \
    / "QuickMenu.qml"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-power-test-"))
SYS = TMP / "sys"
STATE = TMP / "state"
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_SYS=str(SYS), BUGOS_STATE_DIR=str(STATE),
                  BUGOS_SLEEP_RUN=str(TMP / "run"))
os.environ.pop("LANGUAGE", None)

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


import bugos_power as power  # noqa: E402

SUPPLY = SYS / "class" / "power_supply"


def battery(name: str, **files) -> Path:
    p = SUPPLY / name
    p.mkdir(parents=True, exist_ok=True)
    files.setdefault("type", "Battery")
    for key, value in files.items():
        (p / key).write_text(f"{value}\n")
    return p


def clear() -> None:
    shutil.rmtree(SUPPLY, ignore_errors=True)
    SUPPLY.mkdir(parents=True)


# ================================================================================================ health ===
clear()
battery("BAT0", energy_full=48_200_000, energy_full_design=55_000_000, cycle_count=312, manufacturer="SMP",
        model_name="5B10W51867", technology="Li-poly", capacity=78, status="Discharging")
battery("hidpp_battery_0", scope="Device", energy_full=1, energy_full_design=10)   # a mouse: not the laptop
battery("AC", type="Mains", online=0)
h = power.battery_health()
check(h is not None and h.percent == 88 and round(h.full, 1) == 48.2 and h.design == 55.0 and h.unit == "Wh"
      and h.cycles == 312 and h.state == "normal" and h.names == ["BAT0"],
      f"health: energy_full / energy_full_design = 88 %, Normal, 312 cycles, the mouse ignored ({h})")
check(power.health_line(h) == "battery BAT0 health 88% (full 48.2 Wh, design 55.0 Wh, 312 cycles)",
      f"health: the journal line ({power.health_line(h)!r})")

clear()
battery("BAT1", charge_full=3_950_000, charge_full_design=5_000_000, voltage_min_design=11_400_000)
h = power.battery_health()
check(h is not None and h.percent == 79 and h.state == "service" and h.unit == "Wh" and round(h.design, 1) == 57.0
      and h.cycles is None,
      f"health: charge_* with voltage_min_design in Wh, 79 % -> Service recommended, no cycle count ({h})")
clear()
battery("BAT1", charge_full=4_500_000, charge_full_design=5_000_000, cycle_count=0)
h = power.battery_health()
check(h is not None and h.percent == 90 and h.unit == "mAh" and h.design == 5000 and h.cycles is None,
      f"health: charge_* without a voltage in mAh; cycle_count 0 means unknown ({h})")

clear()
battery("BAT0", energy_full=40_000_000, energy_full_design=50_000_000, cycle_count=100)
battery("BAT1", energy_full=20_000_000, energy_full_design=20_000_000, cycle_count=40)
h = power.battery_health()
check(h is not None and h.percent == 86 and h.full == 60.0 and h.design == 70.0 and h.names == ["BAT0", "BAT1"]
      and h.cycles is None, f"health: two batteries summed (60 of 70 Wh = 86 %), no single cycle count ({h})")

clear()
battery("BAT0", energy_full=40_000_000, energy_full_design=0)
check(power.battery_health() is None, "health: design capacity 0 -> unknown (no row, never '0 %')")
clear()
battery("BAT0", energy_full=65_000_000, energy_full_design=50_000_000)
check(power.battery_health() is None, "health: 130 % (firmware nonsense) -> unknown")
clear()
battery("BAT0", energy_full=52_000_000, energy_full_design=50_000_000)
check(power.battery_health().percent == 100, "health: 104 % (a new battery) shows as 100 %")
clear()
battery("BAT0", capacity=50)
check(power.battery_health() is None, "health: no full/design values -> unknown")
clear()
check(power.battery_health() is None and power.charge_limit(runner=lambda *a, **k: (0, "", "")) is None,
      "desktop: no battery, no health and no charge limit")

# The notice once, when the health drops below 80 %; again after a battery at 80 % or more (replaced).
state_file = STATE / "power.json"
good = power.Health(85, 47.0, 55.0, "Wh", 200, "", "", "", ["BAT0"])
worn = power.Health(79, 43.4, 55.0, "Wh", 410, "", "", "", ["BAT0"])
notices = [power.health_notice(x, state_file) for x in (good, worn, worn, good, worn)]
check(notices == [None, "battery BAT0 health 79% (full 43.4 Wh, design 55.0 Wh, 410 cycles)", None, None,
                  "battery BAT0 health 79% (full 43.4 Wh, design 55.0 Wh, 410 cycles)"]
      and oct(state_file.stat().st_mode & 0o777) == "0o644",
      f"health: the journal notice comes once when it drops below 80 % (power.json 0644) ({notices})")

# =========================================================================================== charge limit ===
check(power.parse_threshold("b true\nb false\nu 75\nu 80\n") == {"supported": True, "enabled": False, "start": 75,
                                                                  "end": 80},
      "charge limit: busctl get-property ChargeThresholdSupported/Enabled/Start/End")
check(power.parse_threshold("") is None and power.parse_threshold("b true\nb false\nu 75\n") is None
      and power.parse_threshold("b yes\nb false\nu 75\nu 80") is None
      and power.parse_threshold("u 1\nb false\nu 75\nu 80") is None,
      "charge limit: short or strange busctl output is not believed")
check(power.upower_path("BAT0") == "/org/freedesktop/UPower/devices/battery_BAT0"
      and power.upower_path("CMB0.1") == "/org/freedesktop/UPower/devices/battery_CMB0_1",
      "charge limit: the UPower object of a battery (battery_<name>, other characters as '_')")


class FakeBus:
    def __init__(self, answers: dict[str, tuple[int, str, str]], call: tuple[int, str, str] = (0, "", "")):
        self.answers, self.call, self.cmds = answers, call, []

    def __call__(self, *cmd: str, timeout: int = 10) -> tuple[int, str, str]:
        self.cmds.append(cmd)
        if cmd[0] == "logger":
            return 0, "", ""
        if cmd[:3] == ("busctl", "--system", "get-property"):
            return self.answers.get(cmd[4], (1, "", "Unknown object"))
        return self.call

    def bus(self) -> list[tuple]:
        return [c for c in self.cmds if c[0] != "logger"]

    def journal(self) -> list[str]:
        return [" ".join(c[1:]) for c in self.cmds if c[0] == "logger"]


clear()
battery("BAT0", energy_full=48_200_000, energy_full_design=55_000_000)
p0 = "/org/freedesktop/UPower/devices/battery_BAT0"
bus = FakeBus({p0: (0, "b true\nb false\nu 75\nu 80\n", "")})
limit = power.charge_limit(runner=bus)
check(limit is not None and limit.supported and not limit.enabled and (limit.start, limit.end) == (75, 80)
      and limit.paths == [p0] and bus.bus() == [("busctl", "--system", "get-property", "org.freedesktop.UPower", p0,
                                                 "org.freedesktop.UPower.Device", "ChargeThresholdSupported",
                                                 "ChargeThresholdEnabled", "ChargeStartThreshold",
                                                 "ChargeEndThreshold")],
      f"charge limit: read from UPower's battery object ({limit})")
power.RUN = bus
check(power.set_charge_limit(limit, True) and bus.bus()[-1] == (
    "busctl", "--system", "call", "org.freedesktop.UPower", p0, "org.freedesktop.UPower.Device",
    "EnableChargeThreshold", "b", "true") and any("charge limit on (75-80%) for battery_BAT0" in j
                                                   for j in bus.journal()),
      f"charge limit: on = exactly 'EnableChargeThreshold b true' on UPower, logged ({bus.bus()[-1]})")
bus = FakeBus({}, call=(1, "", "Call failed: Not authorized to perform operation"))
power.RUN = bus
check(not power.set_charge_limit(limit, False) and bus.bus()[-1][-2:] == ("b", "false")
      and any("Not authorized" in j and "-p user.warning" in j for j in bus.journal()),
      f"charge limit: a refusal fails, with the D-Bus error in the journal ({bus.journal()})")
power.RUN = power.run
bus = FakeBus({p0: (0, "b false\nb false\nu 0\nu 100\n", "")})
limit = power.charge_limit(runner=bus)
check(limit is not None and not limit.supported and not power.set_charge_limit(limit, True)
      and len(bus.bus()) == 1, "charge limit: ChargeThresholdSupported false -> unsupported, nothing is written")
check(power.charge_limit(runner=lambda *c, **k: (127, "", "busctl: not found")) == power.ChargeLimit(False),
      "charge limit: no busctl or an older UPower -> unsupported, not an error on screen")
clear()
battery("BAT0", energy_full=1, energy_full_design=2)
battery("BAT1", energy_full=1, energy_full_design=2)
bus = FakeBus({p0: (0, "b true\nb true\nu 75\nu 80\n", ""),
               "/org/freedesktop/UPower/devices/battery_BAT1": (0, "b true\nb false\nu 75\nu 80\n", "")})
limit = power.charge_limit(runner=bus)
check(limit.supported and not limit.enabled and len(limit.paths) == 2,
      "charge limit: two batteries -> on only when both are limited; the switch sets both")

# B272: 'on' is what the battery really does. UPower's ChargeThresholdEnabled is only its own note of the switch: a limit that
# Windows or the BIOS set holds the battery too, and UPower writes its own only when it starts.
DELL = "Fast Standard {} {}"      # dell-laptop: the numbers only count while Custom is chosen
for what, note, files, expected in (
        ("a limit from Windows or the BIOS", (False, 55, 60), {"charge_control_end_threshold": 60}, (True, 60)),
        ("on, and the battery has it", (True, 75, 80), {"charge_control_end_threshold": 80}, (True, 80)),
        ("on, but the firmware forgot it during a sleep", (True, 75, 80), {"charge_control_end_threshold": 100}, (False, 80)),
        ("off", (False, 75, 80), {"charge_control_end_threshold": 100}, (False, 80)),
        ("off, and the firmware says 0 for no limit", (False, 75, 80), {"charge_control_end_threshold": 0}, (False, 80)),
        ("another program set another limit", (True, 75, 80), {"charge_control_end_threshold": 70}, (True, 70)),
        ("a Dell that does not use its numbers", (False, 50, 90),
         {"charge_control_end_threshold": 90, "charge_types": DELL.format("[Adaptive]", "Custom")}, (False, 90)),
        ("a Dell that uses them", (False, 50, 90),
         {"charge_control_end_threshold": 90, "charge_types": DELL.format("Adaptive", "[Custom]")}, (True, 90)),
        ("charge_types, on", (False, 0, 0), {"charge_types": "Standard [Long_Life]"}, (True, 0)),
        ("charge_types, off", (True, 0, 0), {"charge_types": "[Standard] Long_Life"}, (False, 0)),
        ("the kernel does not say", (True, 75, 80), {}, (True, 80))):
    clear()
    battery("BAT0", energy_full=1, energy_full_design=2, **files)
    limit = power.charge_limit(runner=FakeBus({p0: (0, "b true\nb {}\nu {}\nu {}\n".format(str(note[0]).lower(), *note[1:]), "")}))
    check(limit is not None and limit.supported and (limit.enabled, limit.end) == expected,
          f"B272: charge limit, {what}: {'on' if expected[0] else 'off'}, {expected[1]}% ({limit})")


class Battery(FakeBus):
    """UPower with a real battery: EnableChargeThreshold writes what the kernel then says, unless the firmware refuses it."""

    def __init__(self, note: bool, path: Path, refuses: bool = False):
        super().__init__({})
        self.note, self.path, self.refuses = note, path, refuses

    def __call__(self, *cmd: str, timeout: int = 10) -> tuple[int, str, str]:
        super().__call__(*cmd, timeout=timeout)
        if cmd[0] == "busctl" and cmd[2] == "get-property":
            return 0, f"b true\nb {str(self.note).lower()}\nu 75\nu 80\n", ""
        if cmd[0] == "busctl":
            self.note = cmd[-1] == "true"
            if not self.refuses:
                (self.path / "charge_control_end_threshold").write_text("80\n" if self.note else "100\n")
        return 0, "", ""


clear()
bat0 = battery("BAT0", energy_full=1, energy_full_design=2, charge_control_end_threshold=100)
power.RUN = bus = Battery(False, bat0)
check(power.set_charge_limit(power.charge_limit(), True) and power.charge_limit().enabled
      and power.set_charge_limit(power.charge_limit(), False) and not power.charge_limit().enabled,
      "B272: charge limit: the switch works, on and off")
power.RUN = bus = Battery(False, bat0, refuses=True)
check(not power.set_charge_limit(power.charge_limit(), True) and not power.charge_limit().enabled
      and any("-p user.warning" in j and "BAT0" in j for j in bus.journal()),
      f"B272: charge limit: UPower says yes and the battery does not do it: that is a failure ({bus.journal()})")
# After a sleep the limit is written again when the firmware forgot it, and nothing else is.
for what, note, end, calls in (("the firmware forgot it", True, 100, [("b", "true")]), ("the battery still has it", True, 80, []),
                               ("you have no limit", False, 100, []), ("a limit from the BIOS is still there", False, 60, [])):
    (bat0 / "charge_control_end_threshold").write_text(f"{end}\n")
    power.RUN = bus = Battery(note, bat0)
    power.charge_limit_after_sleep()
    done = [c[-2:] for c in bus.bus() if c[2] == "call"]
    check(done == calls and (note or end < 100 or not power.charge_limit().enabled) and (end == 100 or not bus.bus()),
          f"B272: charge limit after a sleep, {what}: {'written again' if calls else 'left alone'} ({bus.bus()})")
clear()
power.RUN = bus = Battery(True, bat0)
power.charge_limit_after_sleep()
check(bus.cmds == [], "B272: charge limit after a sleep, no battery: nothing is asked")
power.RUN = power.run

# ============================================================================================ power mode ===
import bugos_quick_tiles as qt  # noqa: E402

check(qt.power_mode is power.power_mode and qt.set_power_mode is power.set_power_mode
      and qt.POWER_MODES is power.POWER_MODES == ("power-saver", "balanced", "performance"),
      "power mode: the quick menu (bugos_quick_tiles) uses bugos_power, the same backend as Settings")
start_data = (ROOT / "system_files" / "usr" / "bin" / "bugos-start-data").read_text(encoding="utf-8")
scherm_cfg = (PY / "bugos_config_scherm.py").read_text(encoding="utf-8")
check("net.hadess" not in start_data and "powerprofilesctl" not in start_data and "qt.power_mode()" in start_data
      and "qt.set_power_mode(" in start_data,
      "power mode: bugos-start-data has no D-Bus code of its own any more")
check("net.hadess" not in scherm_cfg and "_power.power_mode(" in scherm_cfg and "_power.set_power_mode(" in scherm_cfg,
      "power mode: Settings (bugos_config_scherm) has no D-Bus code of its own any more")
calls = []


def ppd(*cmd: str, timeout: int = 10):
    calls.append(cmd)
    return (0, 's "power-saver"\n', "") if "get-property" in cmd else (1, "", "Access denied")


_which = shutil.which
power.shutil.which = lambda name: None if name == "powerprofilesctl" else "/usr/bin/" + name
mode = power.power_mode(ppd)
ok, detail = power.set_power_mode("performance", ppd)
bad = power.set_power_mode("turbo", ppd)
power.shutil.which = _which
check(mode == "power-saver" and not ok and detail.startswith("busctl --system set-property net.hadess.PowerProfiles")
      and "exited with 1: Access denied" in detail and bad[0] is False and len(calls) == 2,
      f"power mode: read and set over D-Bus (tuned-ppd), the refusal as one journal line, unknown modes refused "
      f"({detail!r})")

# Keep awake: one backend too. Without kde-inhibit it is systemd-inhibit, and only for idle (B268).
check(qt.set_keep_awake is power.set_keep_awake and "systemd-inhibit" not in start_data and "kde-inhibit" not in start_data
      and "_power.set_keep_awake(" in scherm_cfg, "keep awake: the quick menu and Settings use bugos_power")
_run, _runtime, _had = [], TMP / "awake", os.environ.get("XDG_RUNTIME_DIR")


def systemd(*cmd: str, timeout: int = 10):
    _run.append(" ".join(cmd))
    return (0, "active\n", "") if "is-active" in cmd else (1, "", "Unit is masked.") if "stop" in cmd else (0, "", "")


_there = []
(_runtime / "systemd" / "private").mkdir(parents=True)
for _missing, _where in (((), _runtime), ((), TMP / "nowhere"), (("systemd-run",), _runtime), (("kde-inhibit",), _runtime),
                         (("kde-inhibit", "systemd-inhibit"), _runtime)):
    os.environ["XDG_RUNTIME_DIR"] = str(_where)
    power.shutil.which = lambda name, missing=_missing: None if name in missing else "/usr/bin/" + name
    _there.append(power.can_keep_awake())
_on, (_off, _why) = power.set_keep_awake(True, systemd), power.set_keep_awake(False, systemd)
power.shutil.which = _which
os.environ.pop("XDG_RUNTIME_DIR") if _had is None else os.environ.update(XDG_RUNTIME_DIR=_had)
check(_there == [True, False, False, True, False] and _on == (True, "") and not _off and _run == [
          "systemctl --user is-active bugos-keep-awake.service"] * 2 + ["systemctl --user stop bugos-keep-awake.service"]
      and _why == "systemctl --user stop bugos-keep-awake.service exited with 1: Unit is masked.",
      f"keep awake: only where it can work; on while it is on does nothing; what goes wrong is a line for the journal ({_there}, {_on}, {_why!r}, {_run})")

# The names: Windows 11 wording, the same in Settings and the quick menu (both languages).
tree = ast.parse((PY / "bugos_settings_scherm.py").read_text(encoding="utf-8"))
settings_names = {}
for node in ast.walk(tree):
    if isinstance(node, ast.Assign) and any(isinstance(x, ast.Name) and x.id == "PROFIEL_TEKST" for x in node.targets):
        for key, value in zip(node.value.keys, node.value.values):
            call = value.elts[0]
            settings_names[key.value] = tuple(a.value for a in call.args)
qml = QML.read_text(encoding="utf-8")
block = re.search(r"powerModeNames: \(\{(.*?)\}\)", qml, re.S).group(1)
qml_names = {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(r'"([a-z-]+)": tr\("([^"]+)", "([^"]+)"\)',
                                                                       block)}
osd = (ROOT / "shell/src/osd.cpp").read_text(encoding="utf-8")
osd_names = dict(zip(("power-saver", "performance", "balanced"),
                     re.findall(r't\("([^"]+)", "([^"]+)"\)', osd.split("::powerProfileChanged(", 1)[1])))
check(settings_names == qml_names == osd_names == {"power-saver": ("Beste energie-efficiëntie", "Best power efficiency"),
                                      "balanced": ("Gebalanceerd", "Balanced"),
                                      "performance": ("Beste prestaties", "Best performance")},
      f"power mode: Best power efficiency / Balanced / Best performance, the same in Settings, the quick menu and the "
      f"on-screen display ({settings_names}, {qml_names}, {osd_names})")

# ================================================================================================= page ===
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool, QTimer  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

import bugos_config as bi  # noqa: E402
import bugos_settings_power as bsp  # noqa: E402
import bugos_sleep as sleep  # noqa: E402

clear()
battery("BAT0", energy_full=48_200_000, energy_full_design=55_000_000, cycle_count=312, manufacturer="SMP",
        model_name="5B10W51867", technology="Li-poly", capacity=76, status="Discharging")
(SYS / "power").mkdir(parents=True, exist_ok=True)
(SYS / "power" / "mem_sleep").write_text("[s2idle] deep\n")
app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
window = mod.Instellingen("start")
window.resize(1100, 1000)
window.show()


def settle() -> None:
    for _ in range(5):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


window.ga_naar("energie")
settle()
page = window.paginas["energie"]
rows = page.power
texts = [w.text() for w in page.findChildren(QLabel) if w.isVisibleTo(page)]
check(rows.health.isVisibleTo(page) and rows.health.titel.text() == "Battery health"
      and rows.health.uitleg.text() == "Normal" and rows.health_details.isVisibleTo(page),
      f"page: Battery health 'Normal' with Details ({rows.health.uitleg.text()!r})")
check(rows.charge.isVisibleTo(page) and rows.charge.titel.text() == "Charge limit"
      and rows.charge.uitleg.text() == "Limit charging to 80%" and rows.charge_switch.isEnabled()
      and not rows.charge_switch.isChecked(),
      f"page: Charge limit 'Limit charging to 80%', a switch, off ({rows.charge.uitleg.text()!r})")
# A battery with only charge_types (Long_Life) has a limit that the firmware picks: UPower then says 0 for both numbers.
own_limit = bsp.charge_text(power.ChargeLimit(True, False, 0, 0))
check(own_limit == "Limits charging to protect the battery" and
      bsp.charge_text(power.ChargeLimit(True, False, 55, 60)) == "Limit charging to 60%",
      f"page: a limit without a percentage is not called 0% ({own_limit!r})")
check(rows.health.badge is not None and rows.health.badge.text() == "Beta" and rows.charge.badge is not None
      and rows.charge.badge.text() == "Beta" and rows.charge.badge.isVisibleTo(page),
      "page: Battery health and Charge limit carry the Beta badge (BETA_ROWS)")
check(not any(r.isVisibleTo(page) for r in rows.sleep_rows), "page: no sleep line while there is no sleep problem")
check("Power mode" in texts and [page.profielen[p].findChildren(QLabel)[1].text() for p in bi.PROFIELEN]
      == ["Best power efficiency", "Balanced", "Best performance"]
      and [page.profielen[p].uitleg_label.text() for p in bi.PROFIELEN]
      == ["Longer battery life", "Recommended", "Uses more power"]
      and "How should your computer work?" not in texts and page.sub.text() == "Power mode, battery and sleep.",
      f"page: the section 'Power mode' with the Windows 11 names and one line each ({page.sub.text()!r})")

# Details: the numbers, one click away.
shown = []
_exec = bsp.ListDialog.exec
bsp.ListDialog.exec = lambda self: (shown.append(self), 0)[1]
rows.health_details.click()
d = shown[-1]
values = {k: (r.titel.text(), r.rechts.text()) for k, r in d.rows.items()}
check(values == {"max": ("Maximum capacity", "88%"), "full": ("Full charge capacity", "48.2 Wh"),
                 "design": ("Design capacity", "55.0 Wh"), "cycles": ("Cycle count", "312"),
                 "manufacturer": ("Manufacturer", "SMP"), "model": ("Model", "5B10W51867"),
                 "chemistry": ("Chemistry", "Lithium polymer")},
      f"Battery health > Details: capacity, full and design capacity, cycles, maker, model, chemistry ({values})")
(SUPPLY / "BAT0" / "cycle_count").unlink()
page.ververs()
settle()
rows.health_details.click()
check("cycles" not in shown[-1].rows and "max" in shown[-1].rows, "Details: no cycle count -> no row")

# The switch in preview, then for real (UPower).
rows.charge_switch.click()
settle()
check(bsp.PREVIEW["charge"].enabled and rows.charge_switch.isChecked(), "page: the switch turns the charge limit on")
page.toon((bi.Batterij(80, False, False, True), "balanced", 600, 1800, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "AC", (0, 0),
           bsp.read()))
check(page.batterij.uitleg.text() == "80% · plugged in, charge limit on",
      f"page: held at the limit -> 'plugged in, charge limit on' ({page.batterij.uitleg.text()!r})")
bsp.PREVIEW["charge"].enabled = False
page.toon((bi.Batterij(80, False, False, True), "balanced", 600, 1800, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "AC", (0, 0),
           bsp.read()))
check(page.batterij.uitleg.text() == "80% · plugged in, not charging",
      "page: without the limit it stays 'plugged in, not charging'")

# B267: KDE's own settings have more choices and other times than the buttons here. A value that is none of them: no button is
# chosen and the row says what it is (it was shown as the nearest button, or as the default).


def choices(screen_off: int, sleep_after: int, button: int, lid: int) -> dict:
    """{row: (the chosen button, the row's line)} with these values set."""
    page.toon((bi.Batterij(80, False, False, True), "balanced", screen_off, sleep_after, button, lid, "AC", (0, 0), bsp.read()))
    return {row.titel.text(): ([b.text() for b in c.knoppen.values() if b.isChecked()], row.uitleg.text())
            for row, c in ((page.scherm_rij, page.scherm_uit), (page.slaap_rij, page.slaap), (page.aanuit_rij, page.aanuit),
                           (page.deksel_rij, page.deksel))}


lines = {k: v[1] for k, v in choices(600, 1800, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN).items()}
off, idle, button, lid = lines
got = choices(900, 5400, bi.KNOP_NIETS, bi.KNOP_UIT)
check(got == {off: ([], "Now: 15 min · " + lines[off]), idle: ([], "Now: 1 h 30 min · " + lines[idle]),
              button: ([], "Now: Nothing"), lid: ([], "Now: Shut down")},
      f"page: a time or an action that is none of the buttons: none is chosen, the row says what it is ({got})")
got = choices(120, 600, 32, 64)
check(got == {off: ([], "Now: 2 min · " + lines[off]), idle: (["10 min"], lines[idle]), button: ([], "Now: Lock"),
              lid: (["Screen off"], "")}, f"page: 2 minutes is not 5; one of the buttons: that one, and no such line ({got})")
got = choices(90, 0, 2, 4)
check(got == {off: ([], "Now: 90 s · " + lines[off]), idle: (["Never"], lines[idle]), button: ([], "Now: Hibernate"), lid: ([], "")},
      f"page: Never stays Never; an action nobody knows: no button and no line ({got})")
choices(120, 1800, bi.KNOP_NIETS, bi.KNOP_SLAPEN)
page.scherm_uit.knoppen[600].click()
page.aanuit.knoppen[bi.KNOP_SLAPEN].click()
got = [page.scherm_rij.uitleg.text(), page.aanuit_rij.uitleg.text()]
check(got == [lines[off], ""], f"page: once you pick a button, the row does not say 'Now' any more ({got})")
settle()
page.ververs()
settle()

# B482: a PC that cannot sleep has no Sleep on this page: no row, and no such choice for the power button and the lid.


def sleep_shown() -> dict:
    return {"row": page.slaap_rij.isVisibleTo(page), "power button": [b.text() for b in page.aanuit.knoppen.values() if b.isVisibleTo(page)],
            "lid": [b.text() for b in page.deksel.knoppen.values() if b.isVisibleTo(page)], "says": page.aanuit_rij.uitleg.text(),
            "screen off": page.deps.lines["power-screen-off-sleep"].plain if page.deps.lines["power-screen-off-sleep"].isVisibleTo(page) else ""}


sleep_log = TMP / "settings-sleep.log"
os.environ["BUGOS_SETTINGS_LOG"] = str(sleep_log)
before = {k: bi._VB[k] for k in ("scherm_uit", "slaap", "aanuit")}
bi._VB.update(scherm_uit=1800, slaap=600, aanuit=bi.KNOP_SLAPEN)
page.ververs()
settle()
normal = sleep_shown()
bi._VB["can_sleep"] = False
page.ververs()
settle()
without = sleep_shown()
bi._VB.update(before, can_sleep=True)
page.ververs()
settle()
check(normal == {"row": True, "power button": ["Ask", "Sleep", "Shut down"], "lid": ["Sleep", "Screen off", "Nothing"], "says": "",
                 "screen off": "Sleep comes first, after 10 min."} and page.slaap_rij.isVisibleTo(page),
      f"page: a PC that can sleep: Sleep as before ({normal})")
check(without == {"row": False, "power button": ["Ask", "Shut down"], "lid": ["Screen off", "Nothing"], "says": "Now: Sleep",
                  "screen off": ""} and "Power > Sleep hidden: " in (sleep_log.read_text() if sleep_log.exists() else ""),
      f"page: a PC that cannot sleep: no Sleep row and no such choice, why goes to the journal ({without})")

bsp.VOORBEELD = False
bus = FakeBus({p0: (0, "b true\nb false\nu 75\nu 80\n", "")})
power.RUN = bus
page.ververs()
settle()
rows.charge_switch.click()
settle()
check(("busctl", "--system", "call", "org.freedesktop.UPower", p0, "org.freedesktop.UPower.Device",
       "EnableChargeThreshold", "b", "true") in bus.bus() and not page.melding.isVisible(),
      "page: the switch sends EnableChargeThreshold b true to UPower (no password, no BugOS helper)")
bus.answers[p0] = (0, "b true\nb false\nu 75\nu 80\n", "")
bus.call = (1, "", "Call failed: Access denied")
rows.charge_switch.click()
settle()
check(page.melding.isVisible() and page.melding.tekst.text() == "Couldn't change the charge limit."
      and not rows.charge_switch.isChecked(),
      f"page: a refusal -> 'Couldn't change the charge limit.' and the switch shows what is really set "
      f"({page.melding.tekst.text()!r})")
bus.answers[p0] = (0, "b false\nb false\nu 0\nu 0\n", "")
hidden_log = TMP / "settings-hidden.log"
os.environ["BUGOS_SETTINGS_LOG"] = str(hidden_log)
page.ververs()
settle()
logged = hidden_log.read_text() if hidden_log.exists() else ""
check(not rows.charge.isVisibleTo(page) and rows.health.isVisibleTo(page)
      and "Power > Charge limit hidden: " in logged and "Not supported" not in logged,
      f"page: unsupported -> no Charge limit row at all (no 'Not supported' line), why goes to the journal "
      f"({logged.strip()!r})")
page.ververs()
settle()
logged = hidden_log.read_text() if hidden_log.exists() else ""
check(logged.count("Power > Charge limit hidden: ") == 1, "page: the reason is logged once, not on every refresh")
os.environ.pop("BUGOS_SETTINGS_LOG", None)
power.RUN = power.run
bsp.VOORBEELD = True

# The sleep line: only when one of the last three sleeps went wrong; in the Battery card or, on a desktop, in
# "Screen off and sleep".
now = int(time.time())
ok_entry = {"time": now - 86400, "action": "suspend", "state": "s2idle", "duration": 25000, "result": "ok",
            "battery": [80, 78], "rate": 0.3, "residency": 97, "device": "", "errno": ""}
fail = dict(ok_entry, time=now - 3600, duration=2, result="failed", device="0000:00:14.0", errno="-16")
sleep.append_history(ok_entry)
sleep.append_history(fail)
page.ververs()
settle()
laptop_line, desktop_line = rows.sleep_rows
check(laptop_line.isVisibleTo(page) and laptop_line.titel.text() == "Sleep didn't work last time."
      and laptop_line.parentWidget() is page.batterij_kaart and not desktop_line.isVisibleTo(page),
      f"page: a failed sleep -> 'Sleep didn't work last time.' in the Battery card ({laptop_line.titel.text()!r})")
laptop_line.details.click()
d = shown[-1]
check([r.titel.text() for r in d.rows] == [bsp.when(fail["time"]), bsp.when(ok_entry["time"])]
      and [r.rechts.text() for r in d.rows] == ["Failed", "Normal"] and d.rows[1].uitleg.text() == "6 h 55 min"
      and any(isinstance(w, QLabel) and w.text() == "Modern Standby (s2idle)" for w in d.findChildren(QLabel)),
      "Sleep > Details: the sleep state and the last sleeps, newest first, with duration and result")
page.toon((None, "balanced", 600, 1800, bi.KNOP_VRAGEN, bi.KNOP_SLAPEN, "AC", (0, 0), bsp.read()))
check(desktop_line.isVisibleTo(page) and not laptop_line.isVisibleTo(page) and not rows.health.isVisibleTo(page)
      and not rows.charge.isVisibleTo(page) and not page.batterij_kaart.isVisibleTo(page)
      and page.sub.text() == "Power mode, screen and sleep."
      and page.profielen["power-saver"].uitleg_label.text() == "Uses less power",
      "desktop: no battery rows, the sleep line in 'Screen off and sleep', nothing about a battery")
for _ in range(3):
    sleep.append_history(dict(ok_entry, time=now))
page.ververs()
settle()
check(not any(r.isVisibleTo(page) for r in rows.sleep_rows), "page: three good sleeps since -> the line is gone")
sleep.append_history(dict(ok_entry, time=now, result="drain", rate=4.2, duration=30000))
sleep.append_history(dict(ok_entry, time=now))
page.ververs()
settle()
check(laptop_line.isVisibleTo(page) and laptop_line.titel.text() == "Battery drained during sleep.",
      f"page: a draining sleep among the last three -> 'Battery drained during sleep.' ({laptop_line.titel.text()!r})")
# B266: a laptop that slept on the charger without reaching low power did not drain its battery. The line says what Details says.
sleep.append_history(dict(ok_entry, time=now, result="shallow", battery=[100, 100], rate=0.0, residency=0))
page.ververs()
settle()
laptop_line.details.click()
check(laptop_line.isVisibleTo(page) and laptop_line.titel.text() == "Sleep didn't reach low power."
      and shown[-1].rows[0].rechts.text() == "No low power",
      f"page: a sleep that did not reach low power, battery 100% -> 100%: 'Sleep didn't reach low power.' ({laptop_line.titel.text()!r}, "
      f"Details {shown[-1].rows[0].rechts.text()!r})")

# The toast after choosing a power mode.
page.zet_profiel("balanced")
settle()
check(page.melding.tekst.text() == "Power mode: Balanced", f"page: toast 'Power mode: Balanced' "
                                                          f"({page.melding.tekst.text()!r})")
bsp.ListDialog.exec = _exec

# Short, plain OS wording on the page and in the new modules (no first person, no tutorial text, no f-string in t()).
words = " ".join(w.text() for w in page.findChildren(QLabel))
check(not re.search(r"\bI \b|Let me|for you|your computer", words), "page: no first-person or chatty copy")
for name in ("bugos_power.py", "bugos_settings_power.py", "bugos_sleep.py"):
    src = (PY / name).read_text(encoding="utf-8")
    fstrings = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                and n.func.id == "t" and any(isinstance(a, ast.JoinedStr) for a in n.args)]
    check(not fstrings, f"{name}: no f-string inside t() (translatable)")
check("Qt" not in "".join(l for l in (PY / "bugos_power.py").read_text().splitlines() if l.startswith(("import", "from"))),
      "bugos_power is Qt-free (the quick menu and the sleep hook import it)")

window.close()
QTimer.singleShot(0, app.quit)
shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
