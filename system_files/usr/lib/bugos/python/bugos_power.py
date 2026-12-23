"""Power and battery backend: power mode, Keep awake, battery health and charge limit. No Qt; tested in tools/test_power.py.

One backend for every place that shows these: Settings > Power (bugos_settings_scherm.EnergiePagina with
bugos_settings_power), the quick menu's Power mode, Energy saver and Keep awake buttons (bugos-start-data through
bugos_quick_tiles) and the sleep hook (bugos_sleep, battery health notice).

| What          | Read                                                     | Write                                     |
|---------------|----------------------------------------------------------|-------------------------------------------|
| Power mode    | net.hadess.PowerProfiles ActiveProfile (tuned-ppd)       | the same property (busctl set-property)   |
| Keep awake    | a user service, bugos-keep-awake.service (systemctl)     | started with systemd-run, stopped         |
| Battery health| /sys/class/power_supply/<bat>/{energy,charge}_full[_design], cycle_count | -                           |
| Charge limit  | charge_control_end_threshold or charge_types in sysfs; UPower Device ChargeThreshold* properties | UPower Device EnableChargeThreshold(b) |

Fedora 44 ships tuned-ppd: the power-profiles-daemon D-Bus service without the powerprofilesctl program, so
busctl is the normal path and powerprofilesctl is only used where it exists.

The charge limit is changed through UPower only. Its polkit action (org.freedesktop.UPower.enable-charging-limit) is
allow_active=yes, so no password; UPower keeps the choice in /var/lib/upower/charging-threshold-status and applies it
again at boot. The levels come from hwdb CHARGE_LIMIT (60-upower-battery.hwdb, 75,80 by default). Writing sysfs
behind UPower's back (or through PowerDevil's helper) would make two writers fight over charge_control_*_threshold.
Whether the limit is on is read from sysfs: UPower's ChargeThresholdEnabled is only its own note of the switch. It does
not know a limit that Windows or the BIOS set, nor that the firmware forgot its own during a sleep. After a sleep the
sleep hook has it written again (charge_limit_after_sleep).

BUGOS_SYS replaces /sys (tests). Diagnostics go to the journal (journalctl -t bugos-power), never to the screen.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# ------------------------------------------------------------------------------------------------ commands ---


def run(*cmd: str, timeout: int = 10) -> tuple[int, str, str]:
    """Run one command in the C locale (English output to parse): (exit code, stdout, stderr). 127 when missing."""
    if not shutil.which(cmd[0]):
        return 127, "", f"{cmd[0]}: not found"
    env = dict(os.environ, LC_ALL="C.UTF-8")
    env.pop("LANGUAGE", None)
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, errors="replace", timeout=timeout, check=False, env=env)
        return r.returncode, r.stdout or "", r.stderr or ""
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


RUN = run   # tests put a fake here


def _runner(runner):
    return runner if runner is not None else RUN


def _fail(cmd: tuple | list, code: int, err: str) -> str:
    """'<command> exited with <code>: <error>' for the journal."""
    return f"{' '.join(cmd)} exited with {code}: {(err or '').strip().replace(chr(10), ' | ')}"


def log(line: str, warning: bool = False, tag: str = "bugos-power") -> None:
    """One line for the journal (journalctl -t bugos-power). Logging never stops anything."""
    try:
        RUN("logger", "-t", tag, "-p", "user.warning" if warning else "user.notice", line, timeout=5)
    except Exception:  # noqa: BLE001
        pass


def sys_root() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


# -------------------------------------------------------------------------------------------- power mode ---

POWER_MODES = ("power-saver", "balanced", "performance")
# power-profiles-daemon, or on Fedora 44 tuned-ppd: the same D-Bus service, without the powerprofilesctl program.
POWER_PROFILES = ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "net.hadess.PowerProfiles", "ActiveProfile")


def parse_busctl_string(out: str) -> str:
    """'s "balanced"' (busctl get-property) -> 'balanced'."""
    out = (out or "").strip()
    return out[3:-1] if out.startswith('s "') and out.endswith('"') else ""


def power_mode(runner=None) -> str | None:
    """The active power mode (power-saver, balanced, performance), or None when this PC has no power profiles."""
    r = _runner(runner)
    if shutil.which("powerprofilesctl"):
        code, out, _err = r("powerprofilesctl", "get", timeout=5)
        profile = out.strip()
    else:
        code, out, _err = r("busctl", "--system", "get-property", *POWER_PROFILES, timeout=5)
        profile = parse_busctl_string(out)
    return profile if code == 0 and profile in POWER_MODES else None


def set_power_mode(profile: str, runner=None) -> tuple[bool, str]:
    """Switch the power mode. (True, '') when it worked, else (False, a line for the journal)."""
    if profile not in POWER_MODES:
        return False, f"unknown power mode {profile!r}"
    if shutil.which("powerprofilesctl"):
        cmd = ("powerprofilesctl", "set", profile)
    else:
        cmd = ("busctl", "--system", "set-property", *POWER_PROFILES, "s", profile)
    code, _out, err = _runner(runner)(*cmd, timeout=8)
    return (True, "") if code == 0 else (False, _fail(cmd, code, err))


# -------------------------------------------------------------------------------------------- keep awake ---

# A service of the user that holds the computer awake: no sleep, no screen off and no lock by itself. It outlives the menu or
# the page that started it, and ends when you sign out.
KEEP_AWAKE_UNIT = "bugos-keep-awake"


def can_keep_awake() -> bool:
    """Is there a systemd of this user, and a program that holds the computer awake?"""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    return bool(runtime) and os.path.exists(os.path.join(runtime, "systemd", "private")) \
        and all(shutil.which(name) for name in ("systemd-run", "systemctl")) \
        and any(shutil.which(name) for name in ("kde-inhibit", "systemd-inhibit"))


def keeps_awake(runner=None) -> bool:
    _code, out, _err = _runner(runner)("systemctl", "--user", "is-active", KEEP_AWAKE_UNIT + ".service", timeout=5)
    return out.strip() == "active"


def set_keep_awake(on: bool, runner=None) -> tuple[bool, str]:
    """Turn Keep awake on or off. (True, '') when it is so now, else (False, a line for the journal)."""
    # A second click before the menu has the new state sends the same again: already on (or off) is fine.
    if keeps_awake(runner) == on:
        return True, ""
    if not on:
        cmd = ("systemctl", "--user", "stop", KEEP_AWAKE_UNIT + ".service")
    else:
        # kde-inhibit asks PowerDevil and the screen locker; without it logind, for idle only: a block on 'sleep' also
        # refuses closing the laptop (B268).
        hold = ("kde-inhibit", "--power", "--screenSaver") if shutil.which("kde-inhibit") else \
            ("systemd-inhibit", "--what=idle", "--who=BugOS", "--why=Keep awake", "--mode=block")
        cmd = ("systemd-run", "--user", "--collect", "--quiet", f"--unit={KEEP_AWAKE_UNIT}", "--description=Keep awake", "--",
               *hold, "sleep", "infinity")
    code, _out, err = _runner(runner)(*cmd, timeout=10)
    return (True, "") if code == 0 else (False, _fail(cmd, code, err))


# ------------------------------------------------------------------------------------------ battery health ---

HEALTH_SERVICE_BELOW = 80     # % of the design capacity; below it: "Service recommended" (Apple's threshold)
HEALTH_NONSENSE_ABOVE = 110   # firmware that reports more than this is not believed: no health shown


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


def system_batteries(root: Path | None = None) -> list[Path]:
    """The batteries of this computer (type=Battery), not those of a mouse or keyboard (scope=Device)."""
    base = (root or sys_root()) / "class" / "power_supply"
    try:
        entries = sorted(base.iterdir())
    except OSError:
        return []
    found = []
    for p in entries:
        kind = _read(p / "type") or ("Battery" if p.name.startswith("BAT") else "")
        if kind == "Battery" and _read(p / "scope") != "Device":
            found.append(p)
    return found


@dataclass
class Battery:
    """One battery as sysfs reports it. Energy in Wh, or (without a voltage to convert) charge in mAh."""
    name: str
    full: float | None = None
    design: float | None = None
    unit: str = "Wh"               # "Wh" or "mAh"
    cycles: int | None = None
    manufacturer: str = ""
    model: str = ""
    technology: str = ""


def read_battery(path: Path) -> Battery:
    b = Battery(path.name)
    full, design = _int(path / "energy_full"), _int(path / "energy_full_design")     # µWh
    if full is not None and design is not None:
        b.full, b.design = full / 1e6, design / 1e6
    else:
        full, design = _int(path / "charge_full"), _int(path / "charge_full_design")  # µAh
        volt = _int(path / "voltage_min_design")                                        # µV
        if full is not None and design is not None:
            if volt and volt > 0:
                b.full, b.design = full * volt / 1e12, design * volt / 1e12
            else:
                b.full, b.design, b.unit = full / 1e3, design / 1e3, "mAh"
    cycles = _int(path / "cycle_count")
    b.cycles = cycles if cycles and cycles > 0 else None    # 0 is what most firmware says when it does not know
    b.manufacturer = _read(path / "manufacturer")
    b.model = _read(path / "model_name")
    tech = _read(path / "technology")
    b.technology = "" if tech in ("", "Unknown") else tech
    return b


@dataclass
class Health:
    percent: int                     # maximum capacity, % of the design capacity
    full: float | None               # full charge capacity (Wh or mAh), None with mixed units
    design: float | None
    unit: str
    cycles: int | None
    manufacturer: str
    model: str
    technology: str
    names: list[str] = field(default_factory=list)

    @property
    def state(self) -> str:
        """'normal' or 'service' (Service recommended)."""
        return "normal" if self.percent >= HEALTH_SERVICE_BELOW else "service"


def _join(values) -> str:
    out: list[str] = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return ", ".join(out)


def battery_health(root: Path | None = None) -> Health | None:
    """The health of the battery (two batteries count as one, like the charge level). None when unknown: no design
    capacity, or a value no battery can have (firmware nonsense); then Settings shows no row rather than '0 %'."""
    bats = [read_battery(p) for p in system_batteries(root)]
    bats = [b for b in bats if b.full is not None and b.design]
    if not bats:
        return None
    units = {b.unit for b in bats}
    if len(units) == 1:
        full, design = sum(b.full for b in bats), sum(b.design for b in bats)
        ratio = 100 * full / design
        unit = units.pop()
    else:   # one battery in Wh, the other in mAh: the average of the two, and no capacities
        ratio = sum(100 * b.full / b.design for b in bats) / len(bats)
        full = design = None
        unit = ""
    if ratio <= 0 or ratio > HEALTH_NONSENSE_ABOVE:
        return None
    cycles = bats[0].cycles if len(bats) == 1 else None
    return Health(min(100, round(ratio)), full, design, unit, cycles, _join(b.manufacturer for b in bats),
                  _join(b.model for b in bats), _join(b.technology for b in bats), [b.name for b in bats])


def health_line(h: Health) -> str:
    """'battery BAT0 health 79% (full 43.4 Wh, design 55.0 Wh, 410 cycles)' for the journal."""
    parts = []
    if h.full is not None and h.design is not None:
        fmt = "{:.1f} Wh" if h.unit == "Wh" else "{:.0f} mAh"
        parts += [f"full {fmt.format(h.full)}", f"design {fmt.format(h.design)}"]
    if h.cycles is not None:
        parts.append(f"{h.cycles} cycles")
    detail = f" ({', '.join(parts)})" if parts else ""
    return f"battery {'+'.join(h.names)} health {h.percent}%{detail}"


def health_notice(h: Health | None, state_file: Path) -> str | None:
    """The journal line for the moment the health first drops below 80 %, once (state in power.json); None
    otherwise. A battery back at 80 % or more (replaced) arms it again."""
    if h is None:
        return None
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            state = {}
    except (OSError, ValueError):
        state = {}
    before = state.get("health_state")
    if before == h.state:
        return None
    state["health_state"] = h.state
    write_json(state_file, state)
    return health_line(h) if h.state == "service" else None


def write_json(path: Path, data) -> bool:
    """Write a JSON file in one step (temporary file + rename), mode 0644."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


# -------------------------------------------------------------------------------------------- charge limit ---

UPOWER = "org.freedesktop.UPower"
UPOWER_DEVICE = "org.freedesktop.UPower.Device"
THRESHOLD_PROPS = ("ChargeThresholdSupported", "ChargeThresholdEnabled", "ChargeStartThreshold",
                   "ChargeEndThreshold")


def upower_path(name: str) -> str:
    """UPower's object for a battery: battery_ plus its sysfs name, other characters as '_' (g_strcanon)."""
    return "/org/freedesktop/UPower/devices/battery_" + re.sub(r"[^A-Za-z0-9_]", "_", name)


def parse_threshold(out: str) -> dict | None:
    """busctl get-property output for THRESHOLD_PROPS ('b true', 'b false', 'u 75', 'u 80') -> dict, or None."""
    values = []
    for line in (out or "").splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        kind, value = parts
        if kind == "b" and value in ("true", "false"):
            values.append(value == "true")
        elif kind == "u" and value.isdigit():
            values.append(int(value))
        else:
            return None
    if len(values) != 4 or not all(isinstance(v, bool) for v in values[:2]) \
            or not all(isinstance(v, int) and not isinstance(v, bool) for v in values[2:]):
        return None
    return dict(zip(("supported", "enabled", "start", "end"), values))


@dataclass
class ChargeLimit:
    supported: bool
    enabled: bool = False
    start: int = 0
    end: int = 0
    paths: list[str] = field(default_factory=list)   # the UPower batteries that support it


NO_LIMIT, OWN_LIMIT = 100, 0      # stops_at: charges to the end; a level that the firmware picks


def stops_at(battery: Path) -> int | None:
    """The percentage where this battery stops charging now, by the kernel. NO_LIMIT, OWN_LIMIT, or None when it does not
    say."""
    kinds = _read(battery / "charge_types").split()      # 'Fast Standard [Adaptive] Custom'
    active = next((k[1:-1] for k in kinds if k.startswith("[") and k.endswith("]")), "")
    end = _int(battery / "charge_control_end_threshold")
    if end is not None:
        # Dell: the numbers are always there, and only count while Custom is chosen.
        used = 1 <= end < NO_LIMIT and (active == "Custom" or "Custom" not in kinds)
        return end if used else NO_LIMIT
    if active and {"Long_Life", "[Long_Life]"} & set(kinds):
        return OWN_LIMIT if active == "Long_Life" else NO_LIMIT
    return None


def _thresholds(battery: Path, r, timeout: int = 5) -> dict | None:
    """UPower's own numbers for one battery, or None when it has none."""
    path = upower_path(battery.name)
    code, out, err = r("busctl", "--system", "get-property", UPOWER, path, UPOWER_DEVICE, *THRESHOLD_PROPS, timeout=timeout)
    values = parse_threshold(out) if code == 0 else None
    if values is None and code not in (0, 127):
        log(f"charge limit: reading {path}: {_fail(('busctl', 'get-property'), code, err)}")
    return values if values and values["supported"] else None


def charge_limit(root: Path | None = None, runner=None) -> ChargeLimit | None:
    """The charge limit of the system batteries, or None without a battery. Unsupported (no UPower, an older UPower,
    or a battery without charge_control_*_threshold): supported=False."""
    batteries = system_batteries(root)
    if not batteries:
        return None
    r = _runner(runner)
    found = [(b, v) for b in batteries if (v := _thresholds(b, r))]
    if not found:
        return ChargeLimit(False)
    stops = [stops_at(b) for b, _v in found]
    on = all(v["enabled"] if stop is None else stop != NO_LIMIT for stop, (_b, v) in zip(stops, found))
    first = found[0][1]
    return ChargeLimit(True, on, first["start"], stops[0] if on and stops[0] else first["end"],
                       [upower_path(b.name) for b, _v in found])


def _switch(path: str, on: bool, battery: Path | None, r, timeout: int = 10) -> str:
    """Have UPower switch the limit of one battery. "" when the battery really does it, otherwise why not, for the journal:
    UPower also says yes when it could not write everything."""
    cmd = ("busctl", "--system", "call", UPOWER, path, UPOWER_DEVICE, "EnableChargeThreshold", "b",
           "true" if on else "false")
    code, _out, err = r(*cmd, timeout=timeout)
    if code != 0:
        return _fail(cmd, code, err)
    stop = stops_at(battery) if battery is not None else None
    if stop is not None and (stop != NO_LIMIT) is not on:
        return f"UPower switched it {'on' if on else 'off'}, but the battery stops at {stop}%"
    return ""


def set_charge_limit(limit: ChargeLimit, on: bool, runner=None) -> bool:
    """Turn the charge limit on or off on every battery that supports it (UPower, no password). The result and any
    D-Bus error go to the journal."""
    if not limit.supported or not limit.paths:
        return False
    r = _runner(runner)
    batteries = {upower_path(b.name): b for b in system_batteries()}
    ok = True
    for path in limit.paths:
        error = _switch(path, on, batteries.get(path), r)
        name = path.rsplit("/", 1)[-1]
        if not error:
            log(f"charge limit {'on' if on else 'off'} ({limit.start}-{limit.end}%) for {name}")
        else:
            ok = False
            log(f"charge limit: {name}: {error}", warning=True)
    return ok


def charge_limit_after_sleep(root: Path | None = None, runner=None) -> None:
    """The sleep hook, after waking up: some firmware forgets the limit during a sleep, and UPower only writes it when it
    starts. So have it written again where UPower says that it is on and the battery has none."""
    r = _runner(runner)
    for battery in system_batteries(root):
        if stops_at(battery) != NO_LIMIT:
            continue
        values = _thresholds(battery, r, timeout=2)
        if values and values["enabled"]:
            error = _switch(upower_path(battery.name), True, battery, r, timeout=3)
            log(f"charge limit of {battery.name} was gone after a sleep: {error or 'on again'}", warning=bool(error))
