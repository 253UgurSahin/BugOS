"""Graphics card tuning (Settings > Apps and gaming > Graphics card): what an AMD card offers, and the LACT client.

No Qt: used by Settings (bugos_settings_gpu), the root helper (/usr/libexec/bugos-gpu-root), Help and the reset
notice (bugos-gpu-notice.service runs 'python3 bugos_gpu.py notice'). Tested in tools/test_gpu_tuning.py.

Backend: the LACT daemon (lactd, package lact-headless). It knows the per-generation formats of amdgpu's overdrive
files, re-applies after resume and reverts a change that is not confirmed in time. Its socket is root-only
(/etc/lact/config.yaml: admin_group root), so every change goes through pkexec and bugos-gpu-root, which checks the
values against the ranges the driver reports before LACT sees them. lactd only runs once something was tuned.

What is offered, per AMD card (vendor 0x1002, driver amdgpu), only where sysfs has it:
- Power limit: hwmon power1_cap with power1_cap_min/max/default (µW). Works without overdrive.
- Fan: RDNA 3 and newer use the firmware's 5-point curve (gpu_od/fan_ctrl/fan_curve, needs overdrive, temperature is
  the hotspot); older cards a software curve through hwmon pwm1 (no overdrive needed).
- Zero RPM: gpu_od/fan_ctrl/fan_zero_rpm_enable (RDNA 3+, kernel 6.13+).
- Overdrive (amdgpu.ppfeaturemask bit 14, a kernel argument): GPU clock offset (OD_SCLK_OFFSET, RDNA 4) or max GPU
  clock (OD_SCLK, RDNA 1-3), voltage offset (OD_VDDGFX_OFFSET), max memory clock (OD_MCLK), all with OD_RANGE.
Nvidia and Intel: not offered ("Tuning isn't available for this graphics card.").

Test hooks: BUGOS_SYS (a fake /sys), BUGOS_GPU_STATE (instead of /var/lib/bugos/gpu), BUGOS_LACT_SOCKET,
BUGOS_LACT_CONFIG, BUGOS_GPU_LOG (also write journal lines to this file).
"""

from __future__ import annotations

import json
import os
import re
import socket
import sys
from dataclasses import dataclass, field
from pathlib import Path

if __package__ in (None, "") and str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import bugos_drivers as _drivers  # noqa: E402
import bugos_upscaling as _upscaling  # noqa: E402

HELPER = "/usr/libexec/bugos-gpu-root"
OVERDRIVE_BIT = 0x4000                 # PP_OVERDRIVE_MASK in amdgpu.ppfeaturemask
TAINT_CPU_OUT_OF_SPEC = 1 << 2         # 'S': what amdgpu sets when overdrive is on
CONFIRM_SECONDS = 15                   # the "Keep these settings?" dialog
FIELDS = ("power_cap", "fan_curve", "zero_rpm", "clock_offset", "max_core_clock", "voltage_offset",
          "max_memory_clock")
# A starting point for a custom curve: (temperature °C, fan %), clamped into what the card allows.
DEFAULT_CURVE = ((40, 30), (55, 40), (65, 55), (75, 75), (85, 100))
# The shipped /etc/lact/config.yaml (system_files/etc/lact/config.yaml). The guard writes this back after a crash.
# version 7: LACT's config migrations are for older files; migration 4 would reset admin_group.
DEFAULT_LACT_CONFIG = """\
# BugOS: graphics card tuning is set in Settings > Apps and gaming > Graphics card, not here.
# The socket is root-only: changes go through pkexec /usr/libexec/bugos-gpu-root (polkit org.bugos.gpu.*).
version: 7
daemon:
  log_level: info
  admin_group: root
  disable_clocks_cleanup: false
# Seconds LACT waits for a confirmation before it reverts a change. The Settings dialog counts down from 15; the
# helper sends 'revert' itself when it ends, so this is only the backstop.
apply_settings_timer: 20
"""


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def state_dir() -> Path:
    return Path(os.environ.get("BUGOS_GPU_STATE", "/var/lib/bugos/gpu"))


def lact_socket() -> str:
    return os.environ.get("BUGOS_LACT_SOCKET", "/run/lactd.sock")


def lact_config_path() -> Path:
    return Path(os.environ.get("BUGOS_LACT_CONFIG", "/etc/lact/config.yaml"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _int(text: str) -> int | None:
    try:
        return int(text.strip(), 0)
    except (ValueError, AttributeError):
        return None


# ------------------------------------------------------------------------------------------------ parsers ---

_NUM = r"(-?\d+)\s*(?:mhz|mv|c|%|w)?"


@dataclass
class OdTable:
    """amdgpu's pp_od_clk_voltage: the current values and OD_RANGE (name -> (min, max))."""
    sclk: tuple[int, int] | None = None        # OD_SCLK: (min, max) MHz, RDNA 1-3
    sclk_offset: int | None = None             # OD_SCLK_OFFSET MHz, RDNA 4
    mclk: tuple[int, int] | None = None        # OD_MCLK: (min, max) MHz
    voltage_offset: int | None = None          # OD_VDDGFX_OFFSET mV
    ranges: dict[str, tuple[int, int]] = field(default_factory=dict)


def parse_od(text: str) -> OdTable | None:
    """Read pp_od_clk_voltage. None when it is empty (no overdrive)."""
    table = OdTable()
    section = ""
    values: dict[str, list[int]] = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.fullmatch(r"OD_[A-Z0-9_]+:", line):
            section = line[:-1]
            continue
        if section == "OD_RANGE":
            m = re.fullmatch(r"([A-Z0-9_\[\]()]+):\s*" + _NUM + r"\s+" + _NUM, line, re.I)
            if m:
                table.ranges[m.group(1)] = (int(m.group(2)), int(m.group(3)))
            continue
        m = re.fullmatch(r"(?:\d+:\s*)?" + _NUM + r"(?:\s+" + _NUM + r")?", line, re.I)
        if m and section:
            values.setdefault(section, []).append(int(m.group(1)))
    if not values and not table.ranges:
        return None
    sclk, mclk = values.get("OD_SCLK", []), values.get("OD_MCLK", [])
    table.sclk = (min(sclk), max(sclk)) if len(sclk) >= 2 else None
    table.mclk = (min(mclk), max(mclk)) if len(mclk) >= 2 else None
    table.sclk_offset = values["OD_SCLK_OFFSET"][0] if values.get("OD_SCLK_OFFSET") else None
    table.voltage_offset = values["OD_VDDGFX_OFFSET"][0] if values.get("OD_VDDGFX_OFFSET") else None
    return table


@dataclass
class FanCurveInfo:
    points: list[tuple[int, int]]              # (temperature °C, fan %)
    temp_range: tuple[int, int]
    speed_range: tuple[int, int]
    sensor: str = "edge"                       # LACT's temperature_key: 'junction' (hotspot) or 'edge'


def parse_fan_curve(text: str) -> FanCurveInfo | None:
    """Read gpu_od/fan_ctrl/fan_curve (RDNA 3+): 5 points and the allowed ranges."""
    points: list[tuple[int, int]] = []
    temp = speed = None
    sensor = "edge"
    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if re.fullmatch(r"OD_[A-Z_]+:", line):
            section = line[:-1]
            continue
        if section == "OD_FAN_CURVE":
            m = re.fullmatch(r"\d+:\s*(-?\d+)\s*C\s+(\d+)\s*%", line, re.I)
            if m:
                points.append((int(m.group(1)), int(m.group(2))))
        elif section == "OD_RANGE":
            m = re.fullmatch(r"FAN_CURVE\(([^)]*)\):\s*(-?\d+)\s*(C|%)\s+(-?\d+)\s*(?:C|%)", line, re.I)
            if m and m.group(3).upper() == "C":
                temp = (int(m.group(2)), int(m.group(4)))
                if "hotspot" in m.group(1).lower() or "junction" in m.group(1).lower():
                    sensor = "junction"
            elif m:
                speed = (int(m.group(2)), int(m.group(4)))
    if not points or temp is None or speed is None:
        return None
    return FanCurveInfo(points, temp, speed, sensor)


def parse_zero_rpm(text: str) -> bool | None:
    """Read gpu_od/fan_ctrl/fan_zero_rpm_enable: the current value (0/1)."""
    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.endswith(":") and " " not in line:
            section = line[:-1]
            continue
        if section == "FAN_ZERO_RPM_ENABLE" and line in ("0", "1"):
            return line == "1"
    return None


# -------------------------------------------------------------------------------------------------- cards ---

@dataclass
class PowerRange:
    minimum: int        # W
    maximum: int
    default: int
    current: int


@dataclass
class Card:
    slot: str
    name: str
    vendor: str
    driver: str
    vendor_id: str = ""
    device_id: str = ""
    memory: int = 0
    drm: str = ""                         # card0
    path: Path | None = None              # its sysfs device directory
    hwmon: Path | None = None
    generation: int | None = None         # GC major: 12 RDNA 4, 11 RDNA 3, 10 RDNA 1/2
    power: PowerRange | None = None
    fan: str = ""                         # 'pmfw' (firmware curve, RDNA 3+), 'pwm' (software curve) or ''
    fan_curve: FanCurveInfo | None = None
    zero_rpm: bool | None = None
    od: OdTable | None = None

    @property
    def full_name(self) -> str:
        return _drivers.GraphicsCard(self.vendor, self.name, self.driver, self.slot).full_name

    @property
    def supported(self) -> bool:
        """AMD on amdgpu: the only cards BugOS tunes for now."""
        return self.vendor == "amd" and self.driver == "amdgpu"

    @property
    def overdrive(self) -> bool:
        return self.od is not None

    @property
    def tunable(self) -> bool:
        return self.supported and bool(self.power or self.fan or self.od or self.zero_rpm is not None)

    @property
    def needs_overdrive(self) -> bool:
        """Advanced tuning would add something here (an AMD card without overdrive tables)."""
        return self.supported and self.od is None

    def pci_id(self) -> str:
        return f"{self.vendor_id.removeprefix('0x')}:{self.device_id.removeprefix('0x')}"


def _hwmon(device: Path) -> Path | None:
    try:
        found = sorted((device / "hwmon").glob("hwmon*"))
    except OSError:
        return None
    return found[0] if found else None


def _power(hwmon: Path | None) -> PowerRange | None:
    if hwmon is None:
        return None
    vals = [_int(_read(hwmon / n)) for n in ("power1_cap_min", "power1_cap_max", "power1_cap_default", "power1_cap")]
    if any(v is None for v in vals) or vals[1] <= vals[0]:
        return None
    lo, hi, default, now = (round(v / 1_000_000) for v in vals)
    return PowerRange(lo, hi, default, now)


def read_card(gc: _drivers.GraphicsCard, device: Path | None) -> Card:
    card = Card(gc.slot, gc.name, gc.vendor, gc.driver, gc.vendor_id, gc.device_id, gc.memory)
    if device is None:
        return card
    card.path = device
    card.drm = device.parent.name
    if not card.supported:
        return card
    card.hwmon = _hwmon(device)
    card.generation = _upscaling.amd_generation(device, gc.slot, gc.device_id)
    card.power = _power(card.hwmon)
    fan_ctrl = device / "gpu_od" / "fan_ctrl"
    card.fan_curve = parse_fan_curve(_read(fan_ctrl / "fan_curve"))
    if card.fan_curve is not None:
        card.fan = "pmfw"
    elif (card.generation is None or card.generation < 11) and card.hwmon is not None \
            and (card.hwmon / "pwm1_enable").exists() and (card.hwmon / "pwm1").exists():
        card.fan = "pwm"
    card.zero_rpm = parse_zero_rpm(_read(fan_ctrl / "fan_zero_rpm_enable"))
    card.od = parse_od(_read(device / "pp_od_clk_voltage"))
    return card


def cards() -> list[Card]:
    """Every graphics card, with what can be tuned on it."""
    if _c_voorbeeld():
        return sample_cards()
    dirs = _upscaling.card_dirs()
    return [read_card(gc, dirs.get(gc.slot)) for gc in _drivers.graphics_cards()]


def default_slot(found: list[Card]) -> str:
    """The card the page opens on: the AMD card with the most video memory (the dedicated one next to an APU)."""
    amd = [c for c in found if c.supported]
    pick = max(amd, key=lambda c: c.memory) if amd else (found[0] if found else None)
    return pick.slot if pick else ""


def overdrive_mask() -> int | None:
    return _int(_read(_sys() / "module" / "amdgpu" / "parameters" / "ppfeaturemask"))


def overdrive_on() -> bool:
    mask = overdrive_mask()
    return mask is not None and bool(mask & OVERDRIVE_BIT)


def default_curve(card: Card) -> list[tuple[int, int]]:
    """The card's own curve when it has one set, else DEFAULT_CURVE, inside the allowed ranges."""
    info = card.fan_curve
    if info and any(t or s for t, s in info.points):
        return list(info.points)
    t_lo, t_hi = info.temp_range if info else (20, 100)
    s_lo, s_hi = info.speed_range if info else (0, 100)
    return [(min(max(t, t_lo), t_hi), min(max(s, s_lo), s_hi)) for t, s in DEFAULT_CURVE]


def fan_now(card: Card) -> tuple[int | None, int | None]:
    """(temperature °C on the curve's sensor, fan RPM), for the line under the curve editor."""
    if card.hwmon is None:
        return None, None
    want = card.fan_curve.sensor if card.fan_curve else "edge"
    temp = None
    for i in range(1, 4):
        if _read(card.hwmon / f"temp{i}_label") == want or (i == 1 and temp is None):
            value = _int(_read(card.hwmon / f"temp{i}_input"))
            if value is not None:
                temp = round(value / 1000)
                if _read(card.hwmon / f"temp{i}_label") == want:
                    break
    rpm = _int(_read(card.hwmon / "fan1_input"))
    return temp, rpm


# ------------------------------------------------------------------------------------- validation, LACT ---

def ranges(card: Card) -> dict[str, tuple[int, int]]:
    """Field -> (min, max) for the numbers this card accepts."""
    out: dict[str, tuple[int, int]] = {}
    if card.power:
        out["power_cap"] = (card.power.minimum, card.power.maximum)
    if card.od:
        r = card.od.ranges
        if "SCLK_OFFSET" in r:
            out["clock_offset"] = r["SCLK_OFFSET"]
        elif "SCLK" in r:
            out["max_core_clock"] = r["SCLK"]
        if "VDDGFX_OFFSET" in r:
            out["voltage_offset"] = r["VDDGFX_OFFSET"]
        if "MCLK" in r:
            out["max_memory_clock"] = r["MCLK"]
    return out


def validate(card: Card, tuning: dict) -> list[str]:
    """What is wrong with these values for this card ([] = fine). Only values inside the driver's ranges pass."""
    problems: list[str] = []
    if not card.supported:
        return ["card"]
    allowed = ranges(card)
    for key, value in tuning.items():
        if key not in FIELDS:
            problems.append(f"unknown {key}")
        elif value is None:
            continue
        elif key in allowed:
            lo, hi = allowed[key]
            if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
                problems.append(f"{key} {value!r} outside {lo}..{hi}")
        elif key == "zero_rpm":
            if card.zero_rpm is None or not isinstance(value, bool):
                problems.append(f"zero_rpm {value!r}")
        elif key == "fan_curve":
            problems += _check_curve(card, value)
        else:
            problems.append(f"{key} not available")
    return problems


def _check_curve(card: Card, curve) -> list[str]:
    if not card.fan or not isinstance(curve, list):
        return ["fan_curve not available"]
    try:
        points = [(int(t), int(s)) for t, s in curve]
    except (TypeError, ValueError):
        return ["fan_curve format"]
    if any(isinstance(x, bool) or not isinstance(x, int) for p in curve for x in p):
        return ["fan_curve format"]
    if card.fan == "pmfw":
        (t_lo, t_hi), (s_lo, s_hi) = card.fan_curve.temp_range, card.fan_curve.speed_range
        if len(points) != len(card.fan_curve.points):
            return [f"fan_curve needs {len(card.fan_curve.points)} points"]
    else:
        (t_lo, t_hi), (s_lo, s_hi) = (0, 110), (0, 100)
        if not 2 <= len(points) <= 10:
            return ["fan_curve needs 2 to 10 points"]
    problems = [f"fan_curve point {t}C {s}% outside {t_lo}..{t_hi}C {s_lo}..{s_hi}%" for t, s in points
                if not (t_lo <= t <= t_hi and s_lo <= s <= s_hi)]
    if any(b[0] <= a[0] or b[1] < a[1] for a, b in zip(points, points[1:])):
        problems.append("fan_curve not rising")
    return problems


MANAGED = ("power_cap", "fan_control_enabled", "fan_control_settings", "gpu_clock_offsets", "max_core_clock",
           "voltage_offset", "max_memory_clock")


def to_lact(card: Card, tuning: dict, current: dict | None = None) -> dict:
    """LACT's GpuConfig (docs/CONFIG.md, as JSON) for these values, keeping fields BugOS does not manage."""
    cfg = {k: v for k, v in (current or {}).items() if k not in MANAGED}
    pmfw = dict(cfg.pop("pmfw_options", {}) or {})
    pmfw.pop("zero_rpm", None)
    cfg["fan_control_enabled"] = False
    if tuning.get("power_cap") is not None:
        cfg["power_cap"] = float(tuning["power_cap"])
    if tuning.get("fan_curve"):
        cfg["fan_control_enabled"] = True
        cfg["fan_control_settings"] = {
            "mode": "curve", "static_speed": 0.5,
            "temperature_key": card.fan_curve.sensor if card.fan == "pmfw" and card.fan_curve else "edge",
            "interval_ms": 500, "spindown_delay_ms": 5000, "change_threshold": 2,
            "curve": {str(t): round(s / 100, 2) for t, s in tuning["fan_curve"]},
        }
    if tuning.get("zero_rpm") is not None:
        pmfw["zero_rpm"] = bool(tuning["zero_rpm"])
    if pmfw:
        cfg["pmfw_options"] = pmfw
    if tuning.get("clock_offset") is not None:
        cfg["gpu_clock_offsets"] = {"0": int(tuning["clock_offset"])}
    for key in ("max_core_clock", "voltage_offset", "max_memory_clock"):
        if tuning.get(key) is not None:
            cfg[key] = int(tuning[key])
    return cfg


def clean(tuning: dict) -> dict:
    """Only the values that differ from the driver default (None and empty left out)."""
    return {k: v for k, v in tuning.items() if k in FIELDS and v is not None and v != []}


def describe(card: Card, tuning: dict) -> str:
    """One journal line: 'power_cap 280W (range 220-340), fan curve [(40,30),...], sclk_offset -100MHz, ...'."""
    parts = []
    if tuning.get("power_cap") is not None and card.power:
        parts.append(f"power_cap {tuning['power_cap']}W (range {card.power.minimum}-{card.power.maximum}, "
                     f"default {card.power.default})")
    if tuning.get("fan_curve"):
        sensor = card.fan_curve.sensor if card.fan_curve else "edge"
        parts.append("fan curve [" + ",".join(f"({t},{s})" for t, s in tuning["fan_curve"]) + f"] on {sensor}")
    if tuning.get("zero_rpm") is not None:
        parts.append(f"zero_rpm {int(bool(tuning['zero_rpm']))}")
    units = {"clock_offset": ("sclk_offset", "MHz"), "max_core_clock": ("max_sclk", "MHz"),
             "voltage_offset": ("voltage_offset", "mV"), "max_memory_clock": ("max_mclk", "MHz")}
    for key, (name, unit) in units.items():
        if tuning.get(key) is not None:
            parts.append(f"{name} {tuning[key]}{unit}")
    return ", ".join(parts) or "driver defaults"


class LactError(Exception):
    pass


def lact_request(command: str, args: dict | None = None, path: str | None = None, timeout: float = 10.0):
    """One request to lactd (newline-delimited JSON, docs/API.md). Returns 'data'; raises LactError."""
    request = {"command": command} if args is None else {"command": command, "args": args}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(path or lact_socket())
            s.sendall(json.dumps(request).encode() + b"\n")
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
    except OSError as e:
        raise LactError(f"{command}: {e}") from e
    try:
        answer = json.loads(buf.decode() or "{}")
    except ValueError as e:
        raise LactError(f"{command}: bad answer") from e
    if answer.get("status") != "ok":
        raise LactError(f"{command}: {answer.get('data')}")
    return answer.get("data")


def lact_alive(path: str | None = None) -> bool:
    try:
        lact_request("ping", path=path, timeout=2)
        return True
    except LactError:
        return False


def lact_id(slot: str, path: str | None = None) -> str | None:
    """LACT's id of the card in this PCI slot ('1002:7550-1DA2:E490-0000:03:00.0')."""
    for dev in lact_request("list_devices", path=path) or []:
        ident = str(dev.get("id", ""))
        if ident.lower().endswith("-" + slot.lower()):
            return ident
    return None


# -------------------------------------------------------------------------------------------------- state ---

def state_file() -> Path:
    return state_dir() / "state.json"


def notice_file() -> Path:
    return state_dir() / "reset-notice"


def read_state() -> dict:
    """{'cards': {slot: values}, 'overdrive_requested': bool}: written by bugos-gpu-root (0644), read by Settings
    and Help without a password."""
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    cards_ = data.get("cards")
    data["cards"] = {k: v for k, v in cards_.items() if isinstance(v, dict) and v} if isinstance(cards_, dict) else {}
    return data


def write_state(data: dict) -> None:
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o644)
    tmp.replace(path)


def tuned() -> dict[str, dict]:
    return read_state()["cards"]


def reset_notice() -> bool:
    return notice_file().exists()


def taint() -> int | None:
    return _int(_read(Path(os.environ.get("BUGOS_PROC", "/proc")) / "sys" / "kernel" / "tainted"))


def report_lines() -> list[str]:
    """For Help's text report: tuned values, overdrive and the taint flag (the raw numbers live here, not on a page)."""
    state = read_state()
    mask = overdrive_mask()
    lines = [f"Graphics card tuning: {'custom' if state['cards'] else 'default'}"]
    for slot, values in sorted(state["cards"].items()):
        lines.append(f"  {slot}: {json.dumps(values, sort_keys=True)}")
    lines.append("  overdrive: " + ("unknown" if mask is None else f"{'on' if mask & OVERDRIVE_BIT else 'off'} "
                                    f"(ppfeaturemask {mask:#x})")
                 + (", requested at next start" if state.get("overdrive_requested") and not overdrive_on() else ""))
    value = taint()
    lines.append("  kernel taint: " + ("unknown" if value is None else str(value)))
    lines.append(f"  reset after an unclean shutdown: {'yes' if reset_notice() else 'no'}")
    lines.append("  start without tuning: add the kernel argument bugos.gpu=default")
    return lines


def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-gpu)."""
    extra = os.environ.get("BUGOS_GPU_LOG")
    if extra:
        try:
            Path(extra).parent.mkdir(parents=True, exist_ok=True)
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-gpu", 0, syslog.LOG_DAEMON)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging must never stop the helper
        pass


# ------------------------------------------------------------------------------------------ preview data ---

def _c_voorbeeld() -> bool:
    try:
        import bugos_config as _c
    except Exception:  # noqa: BLE001  (the root helper runs without the Settings modules being usable)
        return False
    return bool(_c.VOORBEELD)


def sample_cards(overdrive: bool | None = None) -> list[Card]:
    """The owner's PC (Radeon RX 9070 XT, RDNA 4) for Settings' preview mode and screenshots."""
    if overdrive is None:
        import bugos_config as _c
        overdrive = bool(_c._VB.get("gpu_overdrive", False))
    card = Card("0000:03:00.0", "Radeon RX 9070 XT", "amd", "amdgpu", "0x1002", "0x7550", 16 * 1024 ** 3, "card1",
                generation=12, power=PowerRange(213, 334, 304, 304))
    if overdrive:
        card.fan = "pmfw"
        card.fan_curve = FanCurveInfo([(0, 0)] * 5, (25, 100), (15, 100), "junction")
        card.zero_rpm = True
        card.od = OdTable(sclk_offset=0, mclk=(97, 2518), voltage_offset=0,
                          ranges={"SCLK_OFFSET": (-500, 1000), "MCLK": (97, 2800), "VDDGFX_OFFSET": (-200, 0)})
    return [card]


# ------------------------------------------------------------------------------------- the reset notice ---

def notify_reset() -> int:
    """bugos-gpu-notice.service: tell once that the guard reset the tuning (with a Settings button).

    The guard removes the notice at the next boot; on top of that every user sees each notice (its time stamp and
    slots) only once, so a notice that outlives its boot never comes back."""
    import subprocess

    from bugos_base import t
    if not reset_notice():
        return 0
    key = _read(notice_file()) or _read(Path(os.environ.get("BUGOS_PROC", "/proc")) / "sys/kernel/random/boot_id")
    seen = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "bugos" / "gpu-reset-notice"
    if key and _read(seen) == key:
        return 0
    try:
        seen.parent.mkdir(parents=True, exist_ok=True)
        seen.write_text(key + "\n", encoding="utf-8")
    except OSError:
        pass
    try:
        answer = subprocess.run(
            ["notify-send", "--app-name=BugOS", "--icon=preferences-system",
             "--hint=string:desktop-entry:bugos-settings", "--wait",
             "--action=settings=" + t("Instellingen", "Settings"),
             t("Instellingen van de videokaart teruggezet", "Graphics card settings reset"),
             t("De computer is niet goed afgesloten.", "The computer did not shut down properly.")],
            capture_output=True, text=True, timeout=24 * 3600, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 0
    if answer == "settings":
        subprocess.Popen(["bugos-settings", "graphics-card"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["notice"]:
        sys.exit(notify_reset())
    print("Usage: bugos_gpu.py notice", file=sys.stderr)
    sys.exit(2)
