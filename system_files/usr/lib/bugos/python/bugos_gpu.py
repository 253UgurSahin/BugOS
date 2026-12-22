"""Graphics card tuning (Settings > Apps and gaming > Graphics card): what an AMD or Nvidia card offers, and the LACT
client.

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
- Zero RPM: gpu_od/fan_ctrl/fan_zero_rpm_enable (RDNA 3+, kernel 6.13+). It also holds with a custom curve: below
  fan_zero_rpm_stop_temperature the firmware keeps the fans stopped whatever the curve says (LACT applies zero RPM in
  curve mode too, and only turns it off for a static speed). The helper logs that interplay and reads every value back
  from sysfs after LACT applied it (journalctl -t bugos-gpu), so "the curve is not applied" and "zero RPM holds the
  fans" can be told apart. LACT never resets zero RPM itself: Reset writes 'r' to the sysfs file.
- Overdrive (amdgpu.ppfeaturemask bit 14, a kernel argument): GPU clock offset (OD_SCLK_OFFSET, RDNA 4) or max GPU
  clock (OD_SCLK, RDNA 1-3), voltage offset (OD_VDDGFX_OFFSET), max memory clock (OD_MCLK), all with OD_RANGE.
- Graphics inside the processor: amdgpu always gives its OD_SCLK table, so overdrive unlocks nothing there. It takes a
  clock limit only while power_dpm_force_performance_level is 'manual', and forgets it in 'auto'.
- A laptop's second card sleeps while nothing uses it. Since kernel 6.13 its files then answer EPERM
  (amdgpu_pm_get_access_if_active): cards(wake=True) wakes it for the reading, awake() for LACT.

What is offered per Nvidia card on the proprietary driver (vendor 0x10de, driver nvidia), the Nvidia App's
"Performance" set. LACT reads it through NVML (it dlopens libnvidia-ml.so.1, from the driver's libnvidia-ml or
nvidia-driver-common package), and only where NVML reports it:
- Power limit: NVML's power management limit constraints and default (laptops usually report none: the row hides).
- Fan: Automatic or Custom curve, only with driver 520 or newer (nvmlDeviceGetMinMaxFanSpeed / SetFanSpeed_v2) on a
  card with fans (laptops report none). LACT runs the curve in software on the GPU core temperature.
- GPU clock offset and memory clock offset (P-state 0, LACT's gpu_clock_offsets / mem_clock_offsets): no unlock and
  no kernel argument needed.
LACT's socket is root-only, so Settings cannot ask it: 'bugos-gpu-root probe' (polkit org.bugos.gpu.probe, no
password for the active session) reads the limits once per driver version and keeps them in nvml.json next to
state.json. On a computer with such an Nvidia card (BugOS for Nvidia, a hybrid laptop) only the Nvidia card is tuned.
Intel and nouveau: not offered ("Tuning isn't available for this graphics card.").

Test hooks: BUGOS_SYS (a fake /sys), BUGOS_DEV (a fake /dev), BUGOS_CMDLINE (instead of /proc/cmdline),
BUGOS_GPU_STATE (instead of /var/lib/bugos/gpu), BUGOS_LACT_SOCKET, BUGOS_LACT_CONFIG, BUGOS_GPU_LOG (also write journal
lines to this file).
"""

from __future__ import annotations

import contextlib
import errno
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
ESCAPE_KARG = "bugos.gpu=default"      # a start without tuning: lactd does not run (lactd.service.d/bugos.conf)
OVERDRIVE_BIT = 0x4000                 # PP_OVERDRIVE_MASK in amdgpu.ppfeaturemask
TAINT_CPU_OUT_OF_SPEC = 1 << 2         # 'S': what amdgpu sets when overdrive is on
CONFIRM_SECONDS = 15                   # the "Keep these settings?" dialog
FIELDS = ("power_cap", "fan_curve", "zero_rpm", "clock_offset", "max_core_clock", "voltage_offset",
          "max_memory_clock", "mem_clock_offset")
NVIDIA_FAN_DRIVER = 520                # first driver with nvmlDeviceGetMinMaxFanSpeed and SetFanSpeed_v2
NVIDIA_PSTATE = "0"                    # LACT applies Nvidia clock offsets per P-state; the Nvidia App's offset is P0
NVIDIA_TEMP_RANGE = (20, 100)          # the curve's temperature axis on Nvidia (GPU core temperature, °C)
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


def cmdline() -> str:
    try:
        return Path(os.environ.get("BUGOS_CMDLINE", "/proc/cmdline")).read_text(encoding="utf-8")
    except OSError:
        return ""


def started_without_tuning() -> bool:
    return ESCAPE_KARG in cmdline().split()


def lact_socket() -> str:
    return os.environ.get("BUGOS_LACT_SOCKET", "/run/lactd.sock")


def lact_config_path() -> Path:
    return Path(os.environ.get("BUGOS_LACT_CONFIG", "/etc/lact/config.yaml"))


def _read(path: Path, refused: list[Path] | None = None) -> str:
    """A file's text, "" when there is none. refused gets the path when the driver does not answer: EPERM while the card
    sleeps, EBUSY while it is being reset."""
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as e:
        if refused is not None and e.errno in (errno.EPERM, errno.EBUSY):
            refused.append(path)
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
    mclk: tuple[int, int] | None = None        # OD_MCLK: (min, max) MHz; RDNA 1 only gives the max ("1: 875MHz")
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
    table.sclk = (min(sclk), max(sclk)) if sclk else None
    table.mclk = (min(mclk), max(mclk)) if mclk else None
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


def parse_zero_rpm_stop(text: str) -> int | None:
    """Read gpu_od/fan_ctrl/fan_zero_rpm_stop_temperature (RDNA 3+, kernel 6.13+): the temperature (°C, on the
    curve's sensor) below which zero RPM stops the fans."""
    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.endswith(":") and " " not in line:
            section = line[:-1]
            continue
        if section == "FAN_ZERO_RPM_STOP_TEMPERATURE":
            m = re.fullmatch(r"(\d+)\s*C?", line, re.I)
            if m:
                return int(m.group(1))
    return None


# -------------------------------------------------------------------------------------------------- cards ---

@dataclass
class PowerRange:
    minimum: int        # W
    maximum: int
    default: int
    current: int


@dataclass
class NvmlInfo:
    """What LACT reports about an Nvidia card through NVML (device_info, device_stats, device_clocks_info)."""
    available: bool
    driver_version: str = ""
    reason: str = ""                                # when not available: nvml, lactd, escape or card
    power: PowerRange | None = None
    fan_speed: tuple[int, int] | None = None        # % a custom curve may use (see nvml_from_lact)
    gpu_offset: tuple[int, int] | None = None       # MHz, P0
    mem_offset: tuple[int, int] | None = None       # MHz, P0
    memory: int = 0                                 # bytes of video memory
    boot_id: str = ""                               # a failed read is tried again after the next start

    def to_dict(self) -> dict:
        out = {"available": self.available, "driver_version": self.driver_version, "memory": self.memory}
        if self.reason:
            out["reason"] = self.reason
        if self.boot_id:
            out["boot_id"] = self.boot_id
        if self.power:
            out["power"] = [self.power.minimum, self.power.maximum, self.power.default, self.power.current]
        for key in ("fan_speed", "gpu_offset", "mem_offset"):
            if getattr(self, key):
                out[key] = list(getattr(self, key))
        return out

    @classmethod
    def from_dict(cls, data) -> NvmlInfo | None:
        if not isinstance(data, dict) or not isinstance(data.get("available"), bool):
            return None

        def pair(key):
            v = data.get(key)
            ok = isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in v)
            return (v[0], v[1]) if ok and v[0] < v[1] else None
        power = data.get("power")
        power = PowerRange(*power) if isinstance(power, list) and len(power) == 4 \
            and all(isinstance(x, int) for x in power) and power[0] < power[1] else None
        return cls(data["available"], str(data.get("driver_version", "")), str(data.get("reason", "")), power,
                   pair("fan_speed"), pair("gpu_offset"), pair("mem_offset"), int(data.get("memory") or 0),
                   str(data.get("boot_id", "")))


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
    fan_manual: bool = False              # 'pwm': the driver leaves the fans to a program (LACT's software curve)
    zero_rpm: bool | None = None
    zero_rpm_stop: int | None = None      # °C below which zero RPM keeps the fans stopped (None: not reported)
    od: OdTable | None = None
    nvml: NvmlInfo | None = None          # Nvidia: the limits LACT read through NVML (None: not read yet)
    beside_nvidia: bool = False           # an AMD card next to an Nvidia card on the nvidia driver: not tuned
    integrated: bool = False              # AMD graphics inside the processor: a clock table without overdrive
    asleep: bool = False                  # the driver did not let its values be read: not known, not "cannot do it"
    subsystem: str = ""                   # the maker's own version of the card: 1da2:e490

    @property
    def full_name(self) -> str:
        return _drivers.GraphicsCard(self.vendor, self.name, self.driver, self.slot).full_name

    @property
    def is_nvidia(self) -> bool:
        """An Nvidia card on the proprietary driver (nouveau has no NVML)."""
        return self.vendor == "nvidia" and self.driver == "nvidia"

    @property
    def supported(self) -> bool:
        """AMD on amdgpu, or Nvidia on the nvidia driver once LACT has read its limits through NVML."""
        if self.is_nvidia:
            return self.nvml is not None and self.nvml.available
        return self.vendor == "amd" and self.driver == "amdgpu" and not self.beside_nvidia

    @property
    def needs_probe(self) -> bool:
        """An Nvidia card whose NVML limits are not known for this driver yet (bugos-gpu-root probe reads them)."""
        return self.is_nvidia and self.nvml is None

    @property
    def overdrive(self) -> bool:
        return self.od is not None

    @property
    def tunable(self) -> bool:
        offsets = bool(self.nvml and (self.nvml.gpu_offset or self.nvml.mem_offset))
        return self.supported and bool(self.power or self.fan or self.od or self.zero_rpm is not None or offsets)

    @property
    def needs_overdrive(self) -> bool:
        """Advanced tuning would add something here (an AMD card without overdrive tables). Never on Nvidia (its clock
        offsets need no unlock) or on graphics inside the processor (amdgpu gives its table anyway)."""
        return self.supported and not self.is_nvidia and not self.integrated and self.od is None

    def pci_id(self) -> str:
        return f"{self.vendor_id.removeprefix('0x')}:{self.device_id.removeprefix('0x')}"

    def ident(self) -> str:
        """Which card this is ('1002:7550 1da2:e490'): another one can come in the same slot. LACT tells them apart by
        the same numbers."""
        return f"{self.pci_id()} {self.subsystem}".strip()


def _hwmon(device: Path) -> Path | None:
    try:
        found = sorted((device / "hwmon").glob("hwmon*"))
    except OSError:
        return None
    return found[0] if found else None


def _power(hwmon: Path | None, refused: list[Path]) -> PowerRange | None:
    if hwmon is None:
        return None
    vals = [_int(_read(hwmon / n, refused))
            for n in ("power1_cap_min", "power1_cap_max", "power1_cap_default", "power1_cap")]
    if any(v is None for v in vals) or vals[1] <= vals[0]:
        return None
    lo, hi, default, now = (round(v / 1_000_000) for v in vals)
    return PowerRange(lo, hi, default, now)


def _integrated(device: Path, od_text: str) -> bool:
    """AMD graphics inside the processor? The header of gpu_metrics says it: format 1 is a graphics card, 2 and 3 are
    processors (the kernel's kgd_pp_interface.h). A card without that file: a clock table while overdrive is off."""
    try:
        with (device / "gpu_metrics").open("rb") as f:
            header = f.read(4)      # the size (2 bytes), the format, its revision
    except OSError:
        header = b""
    if len(header) == 4 and header[2]:
        return header[2] >= 2
    return bool(od_text) and not overdrive_on()


def read_card(gc: _drivers.GraphicsCard, device: Path | None) -> Card:
    card = Card(gc.slot, gc.name, gc.vendor, gc.driver, gc.vendor_id, gc.device_id, gc.memory)
    if device is None:
        return card
    card.subsystem = ":".join(_read(device / n).lower().removeprefix("0x")
                              for n in ("subsystem_vendor", "subsystem_device")).strip(":")
    card.path = device
    card.drm = device.parent.name
    if card.is_nvidia:
        attach_nvml(card, nvml_cache().get(card.slot))
        return card
    if not card.supported:
        return card
    refused: list[Path] = []
    card.hwmon = _hwmon(device)
    card.generation = _upscaling.amd_generation(device, gc.slot, gc.device_id)
    card.power = _power(card.hwmon, refused)
    fan_ctrl = device / "gpu_od" / "fan_ctrl"
    card.fan_curve = parse_fan_curve(_read(fan_ctrl / "fan_curve", refused))
    if card.fan_curve is not None:
        card.fan = "pmfw"
    elif (card.generation is None or card.generation < 11) and card.hwmon is not None \
            and (card.hwmon / "pwm1_enable").exists() and (card.hwmon / "pwm1").exists():
        card.fan = "pwm"
        card.fan_manual = _read(card.hwmon / "pwm1_enable", refused) == "1"
    card.zero_rpm = parse_zero_rpm(_read(fan_ctrl / "fan_zero_rpm_enable", refused))
    card.zero_rpm_stop = parse_zero_rpm_stop(_read(fan_ctrl / "fan_zero_rpm_stop_temperature", refused))
    od_text = _read(device / "pp_od_clk_voltage", refused)
    card.od = parse_od(od_text)
    card.integrated = _integrated(device, od_text)
    card.asleep = bool(refused)
    return card


@contextlib.contextmanager
def awake(card: Card | None):
    """Wake an AMD card that sleeps, and keep it awake while something reads or sets its values: opening its render node
    does that. It goes back to sleep by itself, a few seconds after nothing uses it any more."""
    fd = None
    if card is not None and card.vendor == "amd" and card.path is not None:
        try:
            for node in sorted((card.path / "drm").glob("renderD*"))[:1]:
                fd = os.open(os.path.join(os.environ.get("BUGOS_DEV", "/dev"), "dri", node.name),
                             os.O_RDWR | os.O_CLOEXEC)
        except OSError as e:
            log(f"{card.slot}: could not wake the card: {e}")
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)


def cards(wake: bool = False) -> list[Card]:
    """Every graphics card, with what can be tuned on it. Next to an Nvidia card on the nvidia driver (a hybrid
    laptop's integrated graphics, BugOS for Nvidia) an AMD card is not tuned: only the Nvidia card is. wake: a card that
    sleeps is woken for the reading; without it that card only says that it is asleep."""
    if _c_voorbeeld():
        return sample_cards()
    gcs = _drivers.graphics_cards()
    dirs = _upscaling.card_dirs()
    nvidia = any(gc.vendor == "nvidia" and gc.driver == "nvidia" for gc in gcs)
    found = []
    for gc in gcs:
        card = read_card(gc, dirs.get(gc.slot))
        if nvidia and card.vendor == "amd":
            card.beside_nvidia = True
        elif card.asleep and wake:
            with awake(card):
                card = read_card(gc, dirs.get(gc.slot))
            if card.asleep:
                log(f"{card.slot}: the card did not wake up, its values are not known", warning=True)
        found.append(card)
    return found


def default_slot(found: list[Card]) -> str:
    """The card the page opens on: an Nvidia card on the nvidia driver (the discrete one on a hybrid laptop), else
    the AMD card with the most video memory (the dedicated one next to an APU)."""
    nvidia = [c for c in found if c.is_nvidia]
    amd = [c for c in found if c.supported]
    pool = nvidia or amd
    pick = max(pool, key=lambda c: c.memory) if pool else (found[0] if found else None)
    return pick.slot if pick else ""


def overdrive_mask() -> int | None:
    return _int(_read(_sys() / "module" / "amdgpu" / "parameters" / "ppfeaturemask"))


def overdrive_on() -> bool:
    mask = overdrive_mask()
    return mask is not None and bool(mask & OVERDRIVE_BIT)


def overdrive_asked(state: dict) -> bool | None:
    """What Advanced tuning becomes at the next start: True or False when that was asked since this start, else None.
    After a restart only the kernel says how it is (overdrive_on): what was asked may not have come to pass."""
    asked = state.get("overdrive_requested")
    if not isinstance(asked, bool) or asked == overdrive_on() or state.get("overdrive_boot") != boot_id():
        return None
    return asked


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


def nvidia_now(card: Card) -> tuple[int | None, int | None]:
    """(GPU temperature °C, fan %) of an Nvidia card through nvidia-smi (NVML, readable without root)."""
    import shutil
    import subprocess
    if not shutil.which("nvidia-smi"):
        return None, None
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,fan.speed", "--format=csv,noheader,nounits",
                              f"--id={card.slot}"], capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return None, None
    parts = [p.strip() for p in (out.strip().splitlines() or [""])[0].split(",")]
    values = [_int(p) for p in parts] + [None, None]
    return values[0], values[1]


# ------------------------------------------------------------------------------------- validation, LACT ---

def ranges(card: Card) -> dict[str, tuple[int, int]]:
    """Field -> (min, max) for the numbers this card accepts."""
    out: dict[str, tuple[int, int]] = {}
    if card.power:
        out["power_cap"] = (card.power.minimum, card.power.maximum)
    if card.is_nvidia and card.nvml:
        if card.nvml.gpu_offset:
            out["clock_offset"] = card.nvml.gpu_offset
        if card.nvml.mem_offset:
            out["mem_clock_offset"] = card.nvml.mem_offset
        return out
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
    elif card.fan == "nvml":
        (t_lo, t_hi), (s_lo, s_hi) = card.fan_curve.temp_range, card.fan_curve.speed_range
        if not 2 <= len(points) <= 10:
            return ["fan_curve needs 2 to 10 points"]
    else:
        (t_lo, t_hi), (s_lo, s_hi) = (0, 110), (0, 100)
        if not 2 <= len(points) <= 10:
            return ["fan_curve needs 2 to 10 points"]
    problems = [f"fan_curve point {t}C {s}% outside {t_lo}..{t_hi}C {s_lo}..{s_hi}%" for t, s in points
                if not (t_lo <= t <= t_hi and s_lo <= s <= s_hi)]
    if any(b[0] <= a[0] or b[1] < a[1] for a, b in zip(points, points[1:])):
        problems.append("fan_curve not rising")
    return problems


def lact_ratio(percent: int) -> float:
    """A fan speed (%) as LACT's curve ratio. LACT turns the ratio (an f32) back into a percentage with
    '(ratio * 100.0) as u8', which truncates: 0.53 and 0.59 land on 52 % and 58 %. Nudge those up so the firmware gets
    the speed that was asked for (the 0.0001 never adds a whole percent)."""
    import struct

    def f32(x: float) -> float:
        return struct.unpack("f", struct.pack("f", x))[0]
    ratio = round(percent / 100, 4)
    if int(f32(f32(ratio) * f32(100.0))) < percent:
        ratio = round(ratio + 0.0001, 4)
    return ratio


MANAGED = ("power_cap", "fan_control_enabled", "fan_control_settings", "gpu_clock_offsets", "max_core_clock",
           "voltage_offset", "max_memory_clock", "mem_clock_offsets")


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
            "curve": {str(t): lact_ratio(s) for t, s in tuning["fan_curve"]},
        }
    if tuning.get("zero_rpm") is not None:
        pmfw["zero_rpm"] = bool(tuning["zero_rpm"])
    if pmfw:
        cfg["pmfw_options"] = pmfw
    if card.integrated:   # LACT ends in 'auto' without this, where amdgpu refuses a clock limit
        if tuning.get("max_core_clock") is not None:
            cfg["performance_level"] = "manual"
        elif cfg.get("performance_level") == "manual":
            cfg.pop("performance_level")
    if tuning.get("clock_offset") is not None:
        cfg["gpu_clock_offsets"] = {NVIDIA_PSTATE: int(tuning["clock_offset"])}   # P0; RDNA 4 has one offset
    if tuning.get("mem_clock_offset") is not None:
        cfg["mem_clock_offsets"] = {NVIDIA_PSTATE: int(tuning["mem_clock_offset"])}
    for key in ("max_core_clock", "voltage_offset", "max_memory_clock"):
        if tuning.get(key) is not None:
            cfg[key] = int(tuning[key])
    return cfg


def clean(tuning: dict) -> dict:
    """Only the values that differ from the driver default (None and empty left out)."""
    return {k: v for k, v in tuning.items() if k in FIELDS and v is not None and v != []}


def kept(state: dict, card: Card) -> dict:
    """The values that were kept for this card. Another card in the same slot starts without them."""
    ident = state.get("ids", {}).get(card.slot)      # none: an earlier version of BugOS kept them
    return dict(state["cards"].get(card.slot, {})) if ident in (None, card.ident()) else {}


def in_use(card: Card, values: dict, without_tuning: bool = False) -> dict:
    """The kept values that the card has now, going by what its driver reports. Nvidia's reports nothing here, and a
    card that sleeps neither: then all of them, except in a start without tuning."""
    if card.is_nvidia or card.asleep:
        return {} if without_tuning else dict(values)
    od = card.od or OdTable()
    now = {"power_cap": card.power.current if card.power else None, "zero_rpm": card.zero_rpm,
           "clock_offset": od.sclk_offset, "voltage_offset": od.voltage_offset,
           "max_core_clock": od.sclk[1] if od.sclk else None, "max_memory_clock": od.mclk[1] if od.mclk else None}
    if card.fan == "pmfw":
        now["fan_curve"] = [list(p) for p in card.fan_curve.points]
    elif card.fan_manual:      # LACT steers the fans; the driver does not know with which curve
        now["fan_curve"] = values.get("fan_curve")
    return {k: v for k, v in values.items() if now.get(k) == v}


def own_clock(state: dict, card: Card) -> int | None:
    """The highest GPU clock that the card has by itself (RDNA 1-3). The driver only reports the one that is set now, so
    bugos-gpu-root keeps it from the moment it changes it. None: not known (an earlier version of BugOS changed it)."""
    if "max_core_clock" in in_use(card, kept(state, card)):
        return state.get("own_clock", {}).get(card.slot)
    return card.od.sclk[1] if card.od and card.od.sclk else None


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
    note = zero_rpm_note(card, tuning)
    if note:
        parts.append(note)
    units = {"clock_offset": ("sclk_offset", "MHz"), "max_core_clock": ("max_sclk", "MHz"),
             "voltage_offset": ("voltage_offset", "mV"), "max_memory_clock": ("max_mclk", "MHz"),
             "mem_clock_offset": ("mclk_offset", "MHz")}
    for key, (name, unit) in units.items():
        if tuning.get(key) is not None:
            parts.append(f"{name} {tuning[key]}{unit}")
    return ", ".join(parts) or "driver defaults"


def zero_rpm_note(card: Card, tuning: dict) -> str:
    """With a custom curve and zero RPM on (asked, or the firmware default), the firmware keeps the fans stopped below
    the stop temperature whatever the curve says. One journal phrase for that interplay, else ''."""
    if not tuning.get("fan_curve") or card.fan != "pmfw":
        return ""
    on = tuning.get("zero_rpm")
    on = card.zero_rpm if on is None else on
    if not on:
        return ""
    below = f"{card.zero_rpm_stop} °C" if card.zero_rpm_stop is not None else "the firmware's stop temperature"
    return f"zero RPM on: fans stay at 0 RPM below {below} whatever the curve says"


def readback(card: Card) -> dict:
    """What the driver reports now (sysfs), after LACT applied a change: power_cap (W), fan_curve (the firmware's
    points), zero_rpm, zero_rpm_stop. Only what the card has."""
    out: dict = {}
    if card.path is None:
        return out
    if card.hwmon is not None and card.power is not None:
        cap = _int(_read(card.hwmon / "power1_cap"))
        if cap is not None:
            out["power_cap"] = round(cap / 1_000_000)
    fan_ctrl = card.path / "gpu_od" / "fan_ctrl"
    if card.fan == "pmfw":
        info = parse_fan_curve(_read(fan_ctrl / "fan_curve"))
        if info is not None:
            out["fan_curve"] = [list(p) for p in info.points]
    if card.zero_rpm is not None:
        out["zero_rpm"] = parse_zero_rpm(_read(fan_ctrl / "fan_zero_rpm_enable"))
        stop = parse_zero_rpm_stop(_read(fan_ctrl / "fan_zero_rpm_stop_temperature"))
        if stop is not None:
            out["zero_rpm_stop"] = stop
    return out


def readback_problems(card: Card, tuning: dict, now: dict) -> list[str]:
    """Where the driver does not report what was applied ([] = it does). The firmware's fan curve and zero RPM, and
    the power limit, are compared; values left at the driver default are not."""
    problems = []
    if tuning.get("power_cap") is not None and "power_cap" in now and now["power_cap"] != tuning["power_cap"]:
        problems.append(f"power_cap is {now['power_cap']}W, not {tuning['power_cap']}W")
    if tuning.get("fan_curve") and card.fan == "pmfw":
        want = [list(p) for p in tuning["fan_curve"]]
        if now.get("fan_curve") != want:
            problems.append(f"firmware fan curve is {now.get('fan_curve')}, not {want}")
    if tuning.get("zero_rpm") is not None and "zero_rpm" in now and now["zero_rpm"] != tuning["zero_rpm"]:
        problems.append(f"zero_rpm is {now['zero_rpm']}, not {tuning['zero_rpm']}")
    return problems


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


def lact_nvml(ident: str, path: str | None = None) -> NvmlInfo:
    """An Nvidia card's limits, asked from lactd (root: the socket is root-only)."""
    info = lact_request("device_info", {"id": ident}, path=path)
    stats = lact_request("device_stats", {"id": ident}, path=path)
    try:
        clocks = lact_request("device_clocks_info", {"id": ident}, path=path)
    except LactError:
        clocks = None   # LACT answers an error when NVML has no clock offsets for the card: the rows just hide
    return nvml_from_lact(info, stats, clocks)


def _driver_major(version: str) -> int:
    m = re.match(r"(\d+)", version or "")
    return int(m.group(1)) if m else 0


def nvml_from_lact(info: dict | None, stats: dict | None, clocks: dict | None) -> NvmlInfo:
    """Read LACT 0.10's DeviceInfo, DeviceStats and ClocksInfo (lact-schema) for an Nvidia card.

    LACT uses its NVML controller only when libnvidia-ml.so.1 loads; then 'driver' is "nvidia <version>". Without
    NVML it falls back to a sysfs-only controller ('driver' is just "nvidia"), which can tune nothing."""
    info, stats, clocks = info or {}, stats or {}, clocks or {}
    words = str(info.get("driver", "")).split()
    table = clocks.get("table") if isinstance(clocks.get("table"), dict) else {}
    if len(words) != 2 or words[0] != "nvidia" or (table and table.get("type") != "nvidia"):
        return NvmlInfo(False, reason="nvml")
    out = NvmlInfo(True, driver_version=words[1])
    power = stats.get("power") or {}
    vals = [power.get(k) for k in ("cap_min", "cap_max", "cap_default", "cap_current")]
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals[:3]) and vals[1] > vals[0]:
        lo, hi = round(vals[0]), round(vals[1])
        default = min(max(round(vals[2]), lo), hi)
        now = round(vals[3]) if isinstance(vals[3], (int, float)) else default
        out.power = PowerRange(lo, hi, default, now)
    fan = stats.get("fan") or {}
    has_fans = fan.get("pwm_current") is not None or fan.get("speed_current") is not None
    if (isinstance(fan.get("pwm_min"), int) and isinstance(fan.get("pwm_max"), int) and has_fans
            and _driver_major(out.driver_version) >= NVIDIA_FAN_DRIVER
            and "ConfigurableFanControl" in (info.get("flags") or [])):
        # LACT reports NVML's whole-percent range as pwm (x 2.55, rounded). Its curve task turns a point into a pwm
        # byte and back, truncating twice, so a point exactly at NVML's minimum lands 1 % below it and NVML refuses
        # it. The curve starts 1 % above the minimum.
        lo, hi = round(fan["pwm_min"] / 2.55) + 1, round(fan["pwm_max"] / 2.55)
        if lo < hi:
            out.fan_speed = (lo, min(hi, 100))
    value = table.get("value") if isinstance(table.get("value"), dict) else {}
    for key, attr in (("gpu_offsets", "gpu_offset"), ("mem_offsets", "mem_offset")):
        p0 = (value.get(key) or {}).get(NVIDIA_PSTATE) or {}
        if isinstance(p0.get("min"), int) and isinstance(p0.get("max"), int) and p0["min"] < 0 < p0["max"]:
            setattr(out, attr, (p0["min"], p0["max"]))
    total = (stats.get("vram") or {}).get("total")
    out.memory = total if isinstance(total, int) and total > 0 else 0
    return out


def nvml_file() -> Path:
    return state_dir() / "nvml.json"


def boot_id() -> str:
    return _read(Path(os.environ.get("BUGOS_PROC", "/proc")) / "sys" / "kernel" / "random" / "boot_id")


def nvml_cache() -> dict[str, NvmlInfo]:
    """The limits bugos-gpu-root probe kept per slot, only while they still hold: the same driver version (and, for a
    failed read, the same boot)."""
    try:
        data = json.loads(nvml_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    version = _drivers.nvidia_version()
    out = {}
    for slot, entry in (data.items() if isinstance(data, dict) else []):
        info = NvmlInfo.from_dict(entry)
        if info is None or info.driver_version != version:
            continue
        if not info.available and info.boot_id != boot_id():
            continue
        out[slot] = info
    return out


def write_nvml(slot: str, info: NvmlInfo | None) -> None:
    """Keep (or with None drop) a card's limits for Settings and Help (0644, written by the root helper)."""
    try:
        data = json.loads(nvml_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if info is None:
        data.pop(slot, None)
    else:
        data[slot] = info.to_dict()
    path = nvml_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o644)
    tmp.replace(path)


def attach_nvml(card: Card, info: NvmlInfo | None) -> None:
    """Fill an Nvidia card's rows from NVML's limits: power, the fan curve (driver 520+, a card with fans) and the
    clock offsets. Overdrive, voltage and zero RPM are AMD only."""
    card.nvml = info
    card.power, card.fan, card.fan_curve, card.zero_rpm, card.od = None, "", None, None, None
    card.zero_rpm_stop = None
    if info is None or not info.available:
        return
    card.power = info.power
    if info.memory:
        card.memory = info.memory
    if info.fan_speed:
        card.fan = "nvml"
        card.fan_curve = FanCurveInfo([], NVIDIA_TEMP_RANGE, info.fan_speed, "gpu")


def describe_nvml(slot: str, info: NvmlInfo) -> str:
    """One journal line with the raw limits."""
    if not info.available:
        return f"{slot}: not available ({info.reason})"
    parts = [f"driver {info.driver_version}"]
    if info.power:
        parts.append(f"power {info.power.minimum}-{info.power.maximum} W (default {info.power.default})")
    parts.append(f"fan curve {info.fan_speed[0]}-{info.fan_speed[1]} %" if info.fan_speed else "fan curve no")
    for name, rng in (("gpu offset", info.gpu_offset), ("mem offset", info.mem_offset)):
        parts.append(f"{name} {rng[0]}..{rng[1]} MHz" if rng else f"{name} no")
    return f"{slot}: " + ", ".join(parts)


# -------------------------------------------------------------------------------------------------- state ---

def state_file() -> Path:
    return state_dir() / "state.json"


def notice_file() -> Path:
    return state_dir() / "reset-notice"


def read_state() -> dict:
    """{'cards': {slot: values}, 'ids': {slot: which card they are for (Card.ident)}, 'own_clock': {slot: the highest GPU
    clock it has by itself}, 'overdrive_requested': bool, 'overdrive_boot': the start (boot_id) that was asked in}: written
    by bugos-gpu-root (0644), read by Settings and Help without a password."""
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    cards_ = data.get("cards")
    data["cards"] = {k: v for k, v in cards_.items() if isinstance(v, dict) and v} if isinstance(cards_, dict) else {}
    data["ids"] = data["ids"] if isinstance(data.get("ids"), dict) else {}
    clocks = data.get("own_clock")
    data["own_clock"] = {k: v for k, v in clocks.items() if isinstance(v, int)} if isinstance(clocks, dict) else {}
    return data


def write_state(data: dict) -> None:
    """On the disk before this returns: the guard needs it when the computer hangs on these values right after it."""
    for key in ("ids", "own_clock"):
        data[key] = {slot: v for slot, v in data.get(key, {}).items() if slot in data["cards"] and v is not None}
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=1, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    tmp.replace(path)
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def tuned() -> dict[str, dict]:
    return read_state()["cards"]


def lact_tunes() -> bool:
    """Does LACT's own file have values for a card? It sets those at every start, whatever state.json says. (Under
    'gpus:' LACT writes every card that was ever set; one without values only has 'fan_control_enabled: false'.)"""
    in_gpus = False
    for line in (_read(lact_config_path()) or "").splitlines():
        if line[:1] not in (" ", "#", ""):
            in_gpus = line.startswith("gpus:")
        elif in_gpus and line.startswith("    ") and line.strip() != "fan_control_enabled: false":
            return True
    return False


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
    lines.append("  overdrive: " + ("not applicable (amdgpu not loaded)" if mask is None else
                                    f"{'on' if mask & OVERDRIVE_BIT else 'off'} (ppfeaturemask {mask:#x})")
                 + {True: ", on at the next start", False: ", off at the next start"}.get(overdrive_asked(state), ""))
    for slot, info in sorted(nvml_cache().items()):
        lines.append("  nvml " + describe_nvml(slot, info))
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


def sample_cards(overdrive: bool | None = None, vendor: str | None = None) -> list[Card]:
    """The owner's PC (Radeon RX 9070 XT, RDNA 4) for Settings' preview mode and screenshots; with vendor 'nvidia' a
    GeForce RTX 4070 (driver 580), with 'hybrid' a laptop with Intel graphics and a GeForce RTX 4070 Laptop GPU."""
    import bugos_config as _c
    overdrive = bool(_c._VB.get("gpu_overdrive", False)) if overdrive is None else overdrive
    vendor = str(_c._VB.get("gpu_vendor", "amd")) if vendor is None else vendor
    if vendor == "nvidia":
        card = Card("0000:01:00.0", "GeForce RTX 4070", "nvidia", "nvidia", "0x10de", "0x2786", 0, "card1")
        attach_nvml(card, NvmlInfo(True, "580.95.05", power=PowerRange(100, 220, 200, 200), fan_speed=(31, 100),
                                   gpu_offset=(-1000, 1000), mem_offset=(-2000, 6000), memory=12 * 1024 ** 3))
        return [card]
    if vendor == "hybrid":
        igpu = Card("0000:00:02.0", "Iris Xe Graphics", "intel", "i915", "0x8086", "0xa7a0", 0,
                    "card0")
        card = Card("0000:01:00.0", "GeForce RTX 4070 Laptop GPU", "nvidia", "nvidia", "0x10de", "0x2820", 0, "card1")
        attach_nvml(card, NvmlInfo(True, "580.95.05", gpu_offset=(-1000, 1000), mem_offset=(-2000, 6000),
                                   memory=8 * 1024 ** 3))
        return [igpu, card]
    has = dict(_c._VB.get("gpu_tuned", {}).get("0000:03:00.0", {}))   # what was applied in the preview
    card = Card("0000:03:00.0", "Radeon RX 9070 XT", "amd", "amdgpu", "0x1002", "0x7550", 16 * 1024 ** 3, "card1",
                generation=12, power=PowerRange(213, 334, 304, has.get("power_cap", 304)))
    if overdrive:
        card.fan = "pmfw"
        card.fan_curve = FanCurveInfo([tuple(p) for p in has.get("fan_curve", [(0, 0)] * 5)], (25, 100), (15, 100),
                                      "junction")
        card.zero_rpm = has.get("zero_rpm", True)
        card.zero_rpm_stop = 50
        card.od = OdTable(sclk_offset=has.get("clock_offset", 0), mclk=(97, has.get("max_memory_clock", 2518)),
                          voltage_offset=has.get("voltage_offset", 0),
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
        # It waits as long as the notification is under the bell. After a day the signal makes notify-send take it back:
        # nobody would hear a click any more.
        answer = subprocess.run(
            ["timeout", "--signal=INT", "24h", "notify-send", "--app-name=BugOS", "--icon=preferences-system",
             "--hint=string:desktop-entry:bugos-settings", "--wait",
             "--action=settings=" + t("Instellingen", "Settings"),
             t("Instellingen van de videokaart teruggezet", "Graphics card settings reset"),
             t("De computer is niet goed afgesloten.", "The computer did not shut down properly.")],
            capture_output=True, text=True, check=False).stdout.strip()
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
