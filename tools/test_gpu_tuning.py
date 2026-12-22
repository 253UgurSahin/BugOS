#!/usr/bin/env python3
"""Tests for graphics card tuning (Settings > Apps and gaming > Graphics card).

- bugos_gpu: the pp_od_clk_voltage, fan_curve and fan_zero_rpm_enable parsers (samples in the kernel's own format for
  RDNA 2, 3 and 4), which rows a card gets (fake /sys with and without overdrive; Intel gets none), the range check
  and LACT's config.
- /usr/libexec/bugos-gpu-root against a fake lactd (a Unix socket in this test): apply in range -> set_gpu_config and
  confirm; out of range -> exit 3 and not one request; no answer -> revert; lactd started on first use and never
  with bugos.gpu=default; reset; the boot guard; unlock/lock with a fake rpm-ostree.
- The polkit policy, the units, the shipped LACT config, build.sh (pinned RPM, loud failure, no COPR repo), no
  gamemode GPU optimisations, and the anti-cheat check that must not count overdrive's taint (G7).
- The page offscreen, with the real helper: Apply -> "Keep these settings?" -> kept or reverted; Intel; Advanced
  tuning; and Settings registers it as 'graphics-card' in Apps and gaming, found by "undervolt" and "fan curve".
- Nvidia (LACT/NVML): LACT 0.10.1's device_info / device_stats / device_clocks_info for an RTX 4070, an RTX 3080, a
  laptop RTX 4070, a 515 driver and LACT's own RTX 4080 fixture without NVML; the probe (lactd started only for the
  moment, nvml.json for Settings), apply with the kept and the live limits, reset, hybrid laptops, nouveau, Help, and
  the page (power, fan, the two clock offsets under Advanced, no unlock).

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_gpu_tuning.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
HELPER = ROOT / "system_files" / "usr" / "libexec" / "bugos-gpu-root"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-gpu-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_PCI_IDS=str(TMP / "pci.ids"))
(TMP / "pci.ids").write_text("1002  Advanced Micro Devices, Inc. [AMD/ATI]\n\t7550  Navi 48 [Radeon RX 9070 XT]\n"
                             "\t73bf  Navi 21 [Radeon RX 6800/6800 XT / 6900 XT]\n"
                             "8086  Intel Corporation\n\t56a0  DG2 [Arc A770]\n"
                             "\ta7a0  Raptor Lake-P [Iris Xe Graphics]\n"
                             "10de  NVIDIA Corporation\n\t2206  GA102 [GeForce RTX 3080]\n"
                             "\t2786  AD104 [GeForce RTX 4070]\n\t2820  AD106M [GeForce RTX 4070 Max-Q / Mobile]\n")

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


import bugos_config as bi  # noqa: E402
import bugos_gpu as gpu  # noqa: E402


class Real:
    def __enter__(self):
        bi.VOORBEELD = False

    def __exit__(self, *_a):
        bi.VOORBEELD = True


# ===================================================================================== kernel samples ===
# The formats of amdgpu's pp_od_clk_voltage per generation (smu_v11_0 navi10 and navi21, smu_v13_0_0 navi31, smu_v14_0_2
# navi48) and of gpu_od/fan_ctrl (docs.kernel.org/gpu/amdgpu/thermal.html). RDNA 1 has one line for the memory clock.
OD_RDNA1 = """OD_SCLK:
0: 800Mhz
1: 2100Mhz
OD_MCLK:
1: 875MHz
OD_VDDC_CURVE:
0: 800MHz 711mV
1: 1450MHz 801mV
2: 2100MHz 1191mV
OD_RANGE:
SCLK:     800Mhz       2150Mhz
MCLK:     625Mhz        950Mhz
VDDC_CURVE_SCLK[0]:     800Mhz       2150Mhz
VDDC_CURVE_VOLT[0]:     750mV        1200mV
VDDC_CURVE_SCLK[1]:     800Mhz       2150Mhz
VDDC_CURVE_VOLT[1]:     750mV        1200mV
VDDC_CURVE_SCLK[2]:     800Mhz       2150Mhz
VDDC_CURVE_VOLT[2]:     750mV        1200mV
"""
OD_RDNA2 = """OD_SCLK:
0: 500Mhz
1: 2615Mhz
OD_MCLK:
0: 97Mhz
1: 1000MHz
OD_VDDGFX_OFFSET:
0mV
OD_RANGE:
SCLK:     500Mhz       4000Mhz
MCLK:     674Mhz       1075Mhz
"""
OD_RDNA3 = """OD_SCLK:
0: 500Mhz
1: 2500Mhz
OD_MCLK:
0: 97Mhz
1: 1250MHz
OD_VDDGFX_OFFSET:
-10mV
OD_RANGE:
SCLK:     500Mhz       3000Mhz
MCLK:      97Mhz       1500Mhz
VDDGFX_OFFSET:    -450mv         0mv
"""
OD_RDNA4 = """OD_SCLK_OFFSET:
0Mhz
OD_MCLK:
0: 97Mhz
1: 2518MHz
OD_VDDGFX_OFFSET:
0mV
OD_RANGE:
SCLK_OFFSET:    -500Mhz      1000Mhz
MCLK:      97Mhz       2800Mhz
VDDGFX_OFFSET:    -200mv         0mv
"""
# Graphics inside the processor: amdgpu always gives these their clock table, also without overdrive
# (amdgpu_dpm_is_overdrive_supported: od_enabled || is_apu). Ryzen 7040 (smu_v13_0_4) and 4000/5000 (renoir_ppt.c: no
# colon after the names).
OD_PHOENIX = """OD_SCLK:
0:        800Mhz
1:       2700Mhz
OD_RANGE:
SCLK:     800Mhz       2700Mhz
"""
OD_RENOIR = """OD_SCLK
0:       200Mhz
1:      2000Mhz
OD_RANGE
SCLK:        200Mhz       2000Mhz
"""
FAN_CURVE = """OD_FAN_CURVE:
0: 0C 0%
1: 0C 0%
2: 0C 0%
3: 0C 0%
4: 0C 0%
OD_RANGE:
FAN_CURVE(hotspot temp): 25C 100C
FAN_CURVE(fan speed): 15% 100%
"""
ZERO_RPM = """FAN_ZERO_RPM_ENABLE:
1
OD_RANGE:
ZERO_RPM_ENABLE: 0 1
"""

od1, od2, od3, od4 = (gpu.parse_od(x) for x in (OD_RDNA1, OD_RDNA2, OD_RDNA3, OD_RDNA4))
check(od1.sclk == (800, 2100) and od1.mclk is not None and od1.mclk[1] == 875 and od1.ranges["MCLK"] == (625, 950),
      f"RDNA 1: the one line of OD_MCLK is the current maximum, 875 MHz ({od1})")
check(od2.sclk == (500, 2615) and od2.mclk == (97, 1000) and od2.voltage_offset == 0
      and od2.ranges == {"SCLK": (500, 4000), "MCLK": (674, 1075)}, f"RDNA 2: OD_SCLK, OD_MCLK and OD_RANGE ({od2})")
check(od3.sclk == (500, 2500) and od3.voltage_offset == -10 and od3.ranges["VDDGFX_OFFSET"] == (-450, 0),
      f"RDNA 3: the voltage offset and its range (mv in lower case) ({od3})")
check(od4.sclk is None and od4.sclk_offset == 0 and od4.mclk == (97, 2518)
      and od4.ranges == {"SCLK_OFFSET": (-500, 1000), "MCLK": (97, 2800), "VDDGFX_OFFSET": (-200, 0)},
      f"RDNA 4: OD_SCLK_OFFSET instead of OD_SCLK ({od4})")
check(gpu.parse_od("") is None and gpu.parse_od("garbage\n") is None, "an empty file (no overdrive): None")
fan = gpu.parse_fan_curve(FAN_CURVE)
check(fan.points == [(0, 0)] * 5 and fan.temp_range == (25, 100) and fan.speed_range == (15, 100)
      and fan.sensor == "junction", f"fan_curve: 5 points, ranges, the firmware uses the hotspot ({fan})")
check(gpu.parse_fan_curve("") is None and gpu.parse_zero_rpm(ZERO_RPM) is True
      and gpu.parse_zero_rpm(ZERO_RPM.replace("\n1\n", "\n0\n")) is False and gpu.parse_zero_rpm("") is None,
      "fan_zero_rpm_enable: on/off; missing files: None")
ZERO_RPM_STOP = """FAN_ZERO_RPM_STOP_TEMPERATURE:
50
OD_RANGE:
ZERO_RPM_STOP_TEMPERATURE: 50 110
"""
check(gpu.parse_zero_rpm_stop(ZERO_RPM_STOP) == 50 and gpu.parse_zero_rpm_stop("") is None,
      "fan_zero_rpm_stop_temperature: the stop temperature; missing file: None")


def lact_percent(ratio: float) -> int:
    """LACT 0.10's into_pmfw_curve: '(ratio * 100.0) as u8' in f32 (truncates)."""
    import struct

    def f32(x):
        return struct.unpack("f", struct.pack("f", x))[0]
    return int(f32(f32(ratio) * f32(100.0)))


wrong = [s for s in range(101) if lact_percent(gpu.lact_ratio(s)) != s]
check(wrong == [] and lact_percent(round(53 / 100, 2)) == 52,
      f"fan speeds survive LACT's f32 truncation (0.53 used to land on 52 %) ({wrong})")


# ======================================================================================= fake /sys ===

def fake_card(root: Path, i: int, vendor: str, device: str, driver: str, *, gc=None, od: str = "",
              fan_curve: str = "", zero_rpm: str = "", zero_rpm_stop: str = "", power=(213, 334, 304, 304), pwm: bool = False,
              vram_gb: int = 16, metrics: int = 0, subsystem: tuple = ("0x1da2", "0xe490")) -> str:
    """metrics: the format of gpu_metrics (1: a graphics card, 2 and 3: graphics inside a processor), 0: no such file.
    subsystem: who made this version of the card, and which one it is."""
    slot = f"0000:0{i + 3}:00.0"
    dev = root / "devices" / "pci0000:00" / slot
    dev.mkdir(parents=True)
    for name, value in (("class", "0x030000"), ("vendor", vendor), ("device", device),
                        ("subsystem_vendor", subsystem[0]), ("subsystem_device", subsystem[1]),
                        ("mem_info_vram_total", str(vram_gb * 1024 ** 3))):
        (dev / name).write_text(value + "\n")
    if driver:
        drv = root / "bus" / "pci" / "drivers" / driver
        drv.mkdir(parents=True, exist_ok=True)
        (dev / "driver").symlink_to(drv)
    if gc:
        g = dev / "ip_discovery" / "die" / "0" / "GC" / "0"
        g.mkdir(parents=True)
        for part, value in zip(("major", "minor", "revision"), gc):
            (g / part).write_text(f"{value}\n")
    if od:
        (dev / "pp_od_clk_voltage").write_text(od)
    if metrics:
        (dev / "gpu_metrics").write_bytes(struct.pack("<HBB", 120, metrics, 3) + bytes(116))
    if fan_curve or zero_rpm:
        (dev / "gpu_od" / "fan_ctrl").mkdir(parents=True)
        if fan_curve:
            (dev / "gpu_od" / "fan_ctrl" / "fan_curve").write_text(fan_curve)
        if zero_rpm:
            (dev / "gpu_od" / "fan_ctrl" / "fan_zero_rpm_enable").write_text(zero_rpm)
        if zero_rpm_stop:
            (dev / "gpu_od" / "fan_ctrl" / "fan_zero_rpm_stop_temperature").write_text(zero_rpm_stop)
    hw = dev / "hwmon" / "hwmon3"
    hw.mkdir(parents=True)
    if power:
        for name, watts in zip(("power1_cap_min", "power1_cap_max", "power1_cap_default", "power1_cap"), power):
            (hw / name).write_text(f"{watts * 1_000_000}\n")
    for n, (label, milli) in enumerate((("edge", 52000), ("junction", 61000), ("mem", 58000)), 1):
        (hw / f"temp{n}_label").write_text(label + "\n")
        (hw / f"temp{n}_input").write_text(f"{milli}\n")
    (hw / "fan1_input").write_text("1200\n")
    if pwm:
        (hw / "pwm1").write_text("90\n")
        (hw / "pwm1_enable").write_text("2\n")
    (root / "class" / "drm").mkdir(parents=True, exist_ok=True)
    (root / "class" / "drm" / f"card{i}").mkdir()
    (root / "class" / "drm" / f"card{i}" / "device").symlink_to(dev)
    return slot


def card_reports(root: Path, values: dict, slot: str = "0000:03:00.0") -> None:
    """The driver of this fake card reports these values from now on, as it does after LACT set them."""
    dev = root / "devices" / "pci0000:00" / slot
    fan_ctrl, od_file = dev / "gpu_od" / "fan_ctrl", dev / "pp_od_clk_voltage"
    sections = {"clock_offset": "OD_SCLK_OFFSET:", "max_core_clock": "OD_SCLK:", "voltage_offset": "OD_VDDGFX_OFFSET:",
                "max_memory_clock": "OD_MCLK:"}
    for key, value in values.items():
        if key == "power_cap":
            (dev / "hwmon" / "hwmon3" / "power1_cap").write_text(f"{value * 1_000_000}\n")
        elif key == "zero_rpm":
            (fan_ctrl / "fan_zero_rpm_enable").write_text(ZERO_RPM.replace("\n1\n", f"\n{int(value)}\n"))
        elif key == "fan_curve" and (fan_ctrl / "fan_curve").exists():
            lines = "".join(f"{i}: {t}C {speed}%\n" for i, (t, speed) in enumerate(value))
            (fan_ctrl / "fan_curve").write_text("OD_FAN_CURVE:\n" + lines + FAN_CURVE[FAN_CURVE.index("OD_RANGE:"):])
        elif key == "fan_curve":   # an older card: LACT steers its fans itself
            (dev / "hwmon" / "hwmon3" / "pwm1_enable").write_text("1\n")
        else:                      # the last line of the section is the maximum, or the offset
            lines = od_file.read_text().splitlines()
            last = lines.index(sections[key]) + 1
            while not lines[last + 1].endswith(":"):
                last += 1
            lines[last] = re.sub(r"-?\d+(?=m)", str(value), lines[last], flags=re.I)
            od_file.write_text("\n".join(lines) + "\n")


def fake_sys(name: str, mask: str = "0xfff7bfff") -> Path:
    root = TMP / name
    (root / "module" / "amdgpu" / "parameters").mkdir(parents=True)
    (root / "module" / "amdgpu" / "parameters" / "ppfeaturemask").write_text(mask + "\n")
    return root


AMD, INTEL = "0x1002", "0x8086"
plain = fake_sys("rdna4-plain")
SLOT = fake_card(plain, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1))
tuned_sys = fake_sys("rdna4-od", "0xfff7ffff")
fake_card(tuned_sys, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), od=OD_RDNA4, fan_curve=FAN_CURVE, zero_rpm=ZERO_RPM,
          zero_rpm_stop=ZERO_RPM_STOP)
rdna2 = fake_sys("rdna2", "0xfff7ffff")   # a graphics card only has a clock table with overdrive on
fake_card(rdna2, 0, AMD, "0x73bf", "amdgpu", gc=(10, 3, 0), od=OD_RDNA2, pwm=True)
intel = fake_sys("intel")
fake_card(intel, 0, INTEL, "0x56a0", "i915", power=None)


def cards_on(root: Path) -> list:
    os.environ["BUGOS_SYS"] = str(root)
    with Real():
        return gpu.cards()


c = cards_on(plain)[0]
check(c.supported and c.tunable and c.power == gpu.PowerRange(213, 334, 304, 304) and not c.fan and c.od is None
      and c.zero_rpm is None and c.needs_overdrive and c.generation == 12 and c.drm == "card0",
      "RDNA 4 without overdrive: only the power limit (and the Advanced tuning row)")
check(gpu.ranges(c) == {"power_cap": (213, 334)} and gpu.fan_now(c) == (52, 1200) and not gpu.overdrive_on(),
      "without overdrive: the power range only; the fan line reads edge 52 °C and 1 200 RPM; mask 0xfff7bfff is off")
c = cards_on(tuned_sys)[0]
check(c.fan == "pmfw" and c.zero_rpm is True and c.overdrive and gpu.overdrive_on()
      and gpu.ranges(c) == {"power_cap": (213, 334), "clock_offset": (-500, 1000), "voltage_offset": (-200, 0),
                            "max_memory_clock": (97, 2800)},
      "RDNA 4 with overdrive: fan curve (firmware), zero RPM, GPU clock offset, voltage offset, max memory clock")
check(gpu.fan_now(c) == (61, 1200) and gpu.default_curve(c) == list(gpu.DEFAULT_CURVE),
      "the fan line follows the curve's sensor (junction 61 °C); an unset curve starts from BugOS' default")
full = [[40, 100], [55, 100], [65, 100], [75, 100], [85, 100]]
note = gpu.zero_rpm_note(c, {"fan_curve": full})
check(c.zero_rpm_stop == 50 and "below 50 °C" in note and "below 50 °C" in gpu.describe(c, {"fan_curve": full})
      and gpu.zero_rpm_note(c, {"fan_curve": full, "zero_rpm": False}) == ""
      and gpu.zero_rpm_note(c, {"zero_rpm": True}) == "",
      f"curve + zero RPM (firmware default on): the journal says the fans stay stopped below 50 °C ({note})")
c2 = cards_on(rdna2)[0]
check(c2.fan == "pwm" and "max_core_clock" in gpu.ranges(c2) and "clock_offset" not in gpu.ranges(c2)
      and "voltage_offset" not in gpu.ranges(c2), "RDNA 2: software fan curve (pwm1), max GPU clock (OD_SCLK)")
ci = cards_on(intel)[0]
check(not ci.supported and not ci.tunable and ci.power is None, "Intel: not supported, nothing read")
inside = {}   # graphics inside the processor, with overdrive off and on in the kernel
for name, device, gc, od, metrics in (("phoenix", "0x15bf", (11, 0, 1), OD_PHOENIX, 3),
                                      ("renoir", "0x1638", (9, 3, 0), OD_RENOIR, 2),
                                      ("phoenix-no-metrics", "0x15bf", (11, 0, 1), OD_PHOENIX, 0)):
    for mask, state_ in (("0xfff7bfff", "off"), ("0xfff7ffff", "on")):
        inside[name, state_] = fake_sys(f"{name}-{state_}", mask)
        fake_card(inside[name, state_], 0, AMD, device, "amdgpu", gc=gc, od=od, power=None, vram_gb=1, metrics=metrics)
dedicated = fake_sys("dedicated-metrics", "0xfff7ffff")
fake_card(dedicated, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), od=OD_RDNA4, metrics=1)
found = {key: cards_on(root)[0].integrated for key, root in inside.items()}
check([v for k, v in found.items() if k != ("phoenix-no-metrics", "on")] == [True] * 5
      and not any(cards_on(root)[0].integrated for root in (dedicated, plain, tuned_sys, rdna2)),
      f"graphics inside the processor: known from its metrics, or from a clock table while overdrive is off ({found})")
check(not cards_on(inside["phoenix", "off"])[0].needs_overdrive and cards_on(plain)[0].needs_overdrive,
      "...and Advanced tuning would add nothing there")
check(gpu.default_slot([ci, c]) == c.slot, "the page opens on the AMD card")

# ============================================================================================ validation ===
c = cards_on(tuned_sys)[0]
good = {"power_cap": 280, "fan_curve": [[40, 30], [55, 40], [65, 55], [75, 75], [85, 100]], "zero_rpm": False,
        "clock_offset": -100, "voltage_offset": -50, "max_memory_clock": 2600}
check(gpu.validate(c, good) == [], "values inside every range pass")
for bad, why in (({"power_cap": 400}, "power above power1_cap_max"), ({"power_cap": 100}, "power below the minimum"),
                 ({"voltage_offset": -250}, "undervolt past OD_RANGE"), ({"clock_offset": 1500}, "clock offset"),
                 ({"power_cap": True}, "a bool is not a number"), ({"power_cap": "280"}, "a string"),
                 ({"fan_curve": [[40, 30], [55, 40]]}, "the firmware curve needs 5 points"),
                 ({"fan_curve": [[20, 30], [55, 40], [65, 55], [75, 75], [85, 100]]}, "a point below 25 °C"),
                 ({"fan_curve": [[40, 10], [55, 40], [65, 55], [75, 75], [85, 100]]}, "a speed below 15 %"),
                 ({"fan_curve": [[40, 50], [55, 40], [65, 55], [75, 75], [85, 100]]}, "a falling curve"),
                 ({"max_core_clock": 3000}, "a field this card does not have"), ({"fan_speed": 3}, "an unknown key")):
    check(gpu.validate(c, bad) != [], f"refused: {why}")
check(gpu.validate(cards_on(plain)[0], {"clock_offset": -100}) != [], "no overdrive: a clock offset is refused")
check(gpu.validate(ci, {"power_cap": 100}) == ["card"], "Intel: everything refused")
lact = gpu.to_lact(c, good, {"fan_control_enabled": True, "power_cap": 300.0, "performance_level": "auto",
                             "pmfw_options": {"acoustic_limit": 3200, "zero_rpm": True}})
check(lact == {"performance_level": "auto", "fan_control_enabled": True, "power_cap": 280.0,
               "fan_control_settings": {"mode": "curve", "static_speed": 0.5, "temperature_key": "junction",
                                        "interval_ms": 500, "spindown_delay_ms": 5000, "change_threshold": 2,
                                        "curve": {"40": 0.3, "55": 0.4, "65": 0.55, "75": 0.75, "85": 1.0}},
               "pmfw_options": {"acoustic_limit": 3200, "zero_rpm": False}, "gpu_clock_offsets": {"0": -100},
               "voltage_offset": -50, "max_memory_clock": 2600},
      f"LACT config: curve as ratios on the junction sensor, offsets, fields BugOS does not manage kept ({lact})")
check(gpu.to_lact(c, {}, {"power_cap": 300.0, "gpu_clock_offsets": {"0": -50}}) == {"fan_control_enabled": False},
      "LACT config for the defaults: nothing set (LACT puts the driver defaults back)")
apu = cards_on(inside["phoenix", "off"])[0]
check(gpu.to_lact(apu, {"max_core_clock": 2000}, {"performance_level": "auto"})
      == {"performance_level": "manual", "fan_control_enabled": False, "max_core_clock": 2000}
      and gpu.to_lact(apu, {}, {"performance_level": "manual", "max_core_clock": 2000}) == {"fan_control_enabled": False}
      and gpu.to_lact(c, {}, {"performance_level": "manual"})["performance_level"] == "manual",
      "LACT config, graphics inside the processor: a clock limit goes with 'manual' (amdgpu refuses it in 'auto'), and "
      "'manual' goes with it again")
line = gpu.describe(c, gpu.clean(good))
check(line.startswith("power_cap 280W (range 213-334, default 304), fan curve [(40,30),(55,40),(65,55),(75,75),"
                      "(85,100)] on junction") and "sclk_offset -100MHz" in line and "voltage_offset -50mV" in line,
      f"journal line: the numbers and ranges ({line})")


# ============================================================================================ fake lactd ===

class FakeLactd:
    """A tiny lactd: newline-delimited JSON on a Unix socket, answering like LACT 0.10 (docs/API.md)."""

    def __init__(self, path: Path, ident: str, wait_for: Path | None = None):
        self.path, self.ident, self.wait_for = path, ident, wait_for
        self.requests: list[dict] = []
        self.stop = False
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 5
        while wait_for is None and not path.exists() and time.monotonic() < deadline:
            time.sleep(0.01)

    def serve(self) -> None:
        while self.wait_for is not None and not self.wait_for.exists():
            if self.stop:
                return
            time.sleep(0.02)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(self.path))
        srv.listen(8)
        srv.settimeout(0.1)
        while not self.stop:
            try:
                conn, _ = srv.accept()
            except OSError:
                continue
            with conn:
                buf = b""
                while not buf.endswith(b"\n"):
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                if not buf:
                    continue
                req = json.loads(buf)
                if req["command"] != "ping":
                    self.requests.append(req)
                data = self.answer(req)
                status = "error" if isinstance(data, Exception) else "ok"
                conn.sendall(json.dumps({"status": status, "data": str(data) if status == "error" else data})
                             .encode() + b"\n")
        srv.close()
        self.path.unlink(missing_ok=True)

    def answer(self, req: dict):
        return {"list_devices": [{"id": f"10DE:2704-0000:0000-0000:09:00.0", "name": "other"},
                                 {"id": self.ident, "name": "Navi 48"}],
                "get_gpu_config": {"fan_control_enabled": False, "performance_level": "auto"},
                "set_gpu_config": 20}.get(req["command"])

    def close(self) -> None:
        self.stop = True
        self.thread.join(3)

    def commands(self) -> list[str]:
        return [r["command"] + ("" if r["command"] != "confirm_pending_config" else ":" + r["args"]["command"])
                for r in self.requests]


BIN = TMP / "bin"
BIN.mkdir()


def fake(name: str, body: str) -> None:
    (BIN / name).write_text("#!/usr/bin/bash\n" + body + "\n")
    (BIN / name).chmod(0o755)


CALLS = TMP / "calls"
fake("systemctl", f'echo "systemctl $*" >>"{CALLS}"\n'
                  f'case "$*" in "enable --now lactd.service"|"start lactd.service") touch "{TMP}/lactd-started";; '
                  f'esac\nexit 0')
fake("rpm-ostree", f'if [ "$#" -eq 1 ] && [ "$1" = kargs ]; then cat "{TMP}/kargs"; exit 0; fi\n'
                   f'echo "rpm-ostree $*" >>"{CALLS}"')
IDENT = "1002:7550-1DA2:E490-" + SLOT


def helper_env(state: Path, sysroot: Path = tuned_sys, **extra) -> dict:
    env = {"PATH": f"{BIN}:/usr/bin:/bin", "BUGOS_PYTHON": str(PY), "BUGOS_SYS": str(sysroot),
           "BUGOS_GPU_STATE": str(state), "BUGOS_LACT_SOCKET": str(TMP / "lactd.sock"),
           "BUGOS_LACT_CONFIG": str(state / "etc-lact" / "config.yaml"), "BUGOS_GPU_LOG": str(state / "journal"),
           "BUGOS_GPU_CONFIRM_SECONDS": "1.5", "BUGOS_CMDLINE": str(TMP / "cmdline"), "BUGOS_PCI_IDS": str(TMP / "pci.ids"),
           "HOME": str(TMP / "home"), "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    env.update(extra)
    return env


def run_helper(state: Path, *args: str, stdin: str = "", sysroot: Path = tuned_sys, **extra):
    return subprocess.run([sys.executable, str(HELPER), *args], input=stdin, capture_output=True, text=True,
                          env=helper_env(state, sysroot, **extra), timeout=60)


def calls() -> list[str]:
    return CALLS.read_text().splitlines() if CALLS.exists() else []


def lactd_enabled() -> bool:
    """Does lactd start with the computer, going by the last 'systemctl enable' or 'disable' of it?"""
    last = [x.split()[1] for x in calls() if x.endswith("lactd.service") and x.split()[1] in ("enable", "disable")]
    return last[-1:] == ["enable"]


(TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x rhgb quiet\n")
(TMP / "kargs").write_text("root=UUID=x rhgb quiet\n")

# Apply in range, kept.
state = TMP / "state-keep"
lactd = FakeLactd(TMP / "lactd.sock", IDENT)
values = {"power_cap": 280, "fan_curve": [[40, 30], [55, 40], [65, 55], [75, 75], [85, 100]], "clock_offset": -100,
          "voltage_offset": -50}
r = run_helper(state, "apply", SLOT, stdin=json.dumps(values) + "\nkeep\n")
check(r.returncode == 0 and r.stdout.split() == ["PENDING", "KEPT"], f"apply in range: PENDING, then KEPT ({r.stdout!r} {r.stderr[-300:]})")
check(lactd.commands() == ["list_devices", "get_gpu_config", "set_gpu_config", "confirm_pending_config:confirm"],
      f"apply: set_gpu_config (not the deprecated set_* commands), then confirm ({lactd.commands()})")
sent = lactd.requests[2]["args"]
check(sent["id"] == IDENT and sent["config"]["power_cap"] == 280.0 and sent["config"]["gpu_clock_offsets"] == {"0": -100}
      and sent["config"]["performance_level"] == "auto", "apply: the card's LACT id, the values, LACT's own fields kept")
st = json.loads((state / "state.json").read_text())
check(st["cards"] == {SLOT: values} and stat.S_IMODE((state / "state.json").stat().st_mode) == 0o644,
      "apply: state.json (0644) has the kept values, so Settings and Help read them without a password")
check(st.get("ids") == {SLOT: "1002:7550 1da2:e490"},
      f"apply: state.json says which card the values are for: its PCI ids, with the maker's own ({st.get('ids')})")
journal = (state / "journal").read_text()
check(f"apply {SLOT} (1002:7550): power_cap 280W (range 213-334, default 304)" in journal
      and journal.rstrip().endswith("confirmed"), f"journal: the apply line and 'confirmed' ({journal!r})")
check(lactd_enabled() and not any("--now" in x or " start " in x for x in calls()),
      f"lactd already answers: not started again, but on for the next start, now that values are kept ({calls()})")
check("sysfs readback" in journal and "MISMATCH: " in journal and "firmware fan curve is [[0, 0]" in journal,
      "apply: the fan curve is read back from sysfs; one LACT did not write shows as a MISMATCH warning")
lactd.close()


class FakeLactdWrites(FakeLactd):
    """A lactd that really sets the values, as LACT does: the driver of the fake card then reports them, and the old
    ones again after a revert."""

    def __init__(self, path: Path, ident: str, root: Path = tuned_sys):
        dev = root / "devices" / "pci0000:00" / SLOT
        files = [dev / "pp_od_clk_voltage", *(dev / "gpu_od" / "fan_ctrl").glob("*"), *(dev / "hwmon" / "hwmon3").glob("p*")]
        self.root, self.own = root, {f: f.read_text() for f in files if f.exists()}
        self.values: dict = {}
        self.before: dict = {}
        super().__init__(path, ident)

    def set(self, values: dict) -> None:
        for f, text in self.own.items():
            f.write_text(text)
        card_reports(self.root, values)
        self.before, self.values = self.values, values

    def answer(self, req: dict):
        if req["command"] == "set_gpu_config":
            cfg = req["args"]["config"]
            values = {k: cfg[k] for k in ("max_core_clock", "voltage_offset", "max_memory_clock") if k in cfg}
            if "power_cap" in cfg:
                values["power_cap"] = int(cfg["power_cap"])
            if cfg.get("gpu_clock_offsets"):
                values["clock_offset"] = cfg["gpu_clock_offsets"]["0"]
            if cfg.get("fan_control_enabled"):
                values["fan_curve"] = [(int(t), lact_percent(r)) for t, r in cfg["fan_control_settings"]["curve"].items()]
            if (cfg.get("pmfw_options") or {}).get("zero_rpm") is not None:
                values["zero_rpm"] = cfg["pmfw_options"]["zero_rpm"]
            self.set(values)
        elif req["command"] == "confirm_pending_config" and req["args"]["command"] == "revert":
            self.set(self.before)
        return super().answer(req)


lactd = FakeLactdWrites(TMP / "lactd.sock", IDENT)
state = TMP / "state-readback"
values = {"fan_curve": [[40, 53], [55, 59], [65, 70], [75, 80], [85, 100]], "zero_rpm": False}
r = run_helper(state, "apply", SLOT, stdin=json.dumps(values) + "\nkeep\n")
journal = (state / "journal").read_text()
check(r.stdout.split() == ["PENDING", "KEPT"] and "sysfs readback" in journal and "MISMATCH" not in journal
      and '"zero_rpm": false' in journal,
      f"apply: curve (53 % and 59 % too) and zero RPM off read back as asked, no mismatch ({journal!r})")
lactd.close()
lactd.set({})

# A laptop's second card, asleep because nothing uses it: since kernel 6.13 its files then answer EPERM
# (amdgpu_pm_get_access_if_active). Opening its render node wakes it (amdgpu_driver_open_kms).
(TMP / "fakes").mkdir()
(TMP / "fakes" / "asleep.py").write_text('''"""The files of a sleeping card answer EPERM until its render node is open."""
import errno
import os
import pathlib

GUARDED = ("power1_", "pp_od_clk_voltage", "fan_curve", "fan_zero_rpm", "gpu_metrics", "temp1_", "temp2_", "fan1_input")
NODE = pathlib.Path(os.environ["BUGOS_DEV"]) / "dri" / "renderD128"
AWAKE, OPENED = NODE.with_name("awake"), NODE.with_name("opened")    # it is awake now; one line for every time
real = os.open, os.close, pathlib.Path.open, pathlib.Path.read_text
fds = set()


def os_open(path, *args, **kwargs):
    fd = real[0](path, *args, **kwargs)
    if os.fspath(path) == str(NODE):
        fds.add(fd)
        AWAKE.touch()
        with open(OPENED, "a") as f:
            f.write("opened\\n")
    return fd


def os_close(fd):
    if fd in fds:
        fds.remove(fd)
        AWAKE.unlink()
    real[1](fd)


def refuse(path):
    if path.name.startswith(GUARDED) and not AWAKE.exists():
        raise PermissionError(errno.EPERM, "Operation not permitted", str(path))


def path_open(self, mode="r", *args, **kwargs):
    if "r" in mode:
        refuse(self)
    return real[2](self, mode, *args, **kwargs)


def read_text(self, *args, **kwargs):
    refuse(self)
    return real[3](self, *args, **kwargs)


def install():
    os.open, os.close, pathlib.Path.open, pathlib.Path.read_text = os_open, os_close, path_open, read_text


def remove():
    os.open, os.close, pathlib.Path.open, pathlib.Path.read_text = real
''')
os.environ["BUGOS_DEV"] = str(TMP / "dev")
(TMP / "dev" / "dri").mkdir(parents=True)
(TMP / "dev" / "dri" / "renderD128").write_text("")
sys.path.insert(0, str(TMP / "fakes"))
import asleep  # noqa: E402

ASLEEP_HELPER = [sys.executable, "-c", "import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); import asleep; "
                 "asleep.install(); sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')",
                 str(TMP / "fakes"), str(HELPER)]
laptop = fake_sys("laptop", "0xfff7ffff")
fake_card(laptop, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), od=OD_RDNA4, fan_curve=FAN_CURVE, zero_rpm=ZERO_RPM,
          power=(213, 334, 304, 280), metrics=1)
(laptop / "devices" / "pci0000:00" / SLOT / "drm" / "renderD128").mkdir(parents=True)
awake_card = cards_on(laptop)[0]


def times_woken() -> int:
    """How many times the render node was opened, to wake the card."""
    return len(asleep.OPENED.read_text().splitlines()) if asleep.OPENED.exists() else 0


asleep.install()
try:
    c = cards_on(laptop)[0]
    check(c.asleep and c.power is None and c.od is None and times_woken() == 0,
          "a sleeping card: known as asleep, not as a card that can do nothing; only looking does not wake it")
    with Real():
        c = gpu.cards(wake=True)[0]
    check(not c.asleep and c == awake_card and times_woken() == 1 and not asleep.AWAKE.exists(),
          f"...woken once for the reading: everything it can do ({c})")
finally:
    asleep.remove()


class FakeLactdAsleep(FakeLactd):
    """lactd with the sleeping card: LACT reads the card's limits before it sets something, and gets EPERM too."""

    def answer(self, req: dict):
        if req["command"] == "set_gpu_config" and not asleep.AWAKE.exists():
            return ValueError("Could not read allowed power cap range: Operation not permitted")
        if req["command"] == "confirm_pending_config" and req["args"]["command"] == "revert":
            self.reverted_awake = asleep.AWAKE.exists()
        return super().answer(req)


def run_asleep(state: Path, *args: str, stdin: str = "", **extra):
    return subprocess.run([*ASLEEP_HELPER, *args], input=stdin, capture_output=True, text=True, timeout=60,
                          env=helper_env(state, laptop, BUGOS_DEV=os.environ["BUGOS_DEV"], **extra))


lactd = FakeLactdAsleep(TMP / "lactd.sock", IDENT)
state = TMP / "state-asleep"
r = run_asleep(state, "apply", SLOT, stdin=json.dumps({"power_cap": 250}) + "\nkeep\n")
r2 = run_asleep(state, "apply", SLOT, stdin=json.dumps({"power_cap": 260}) + "\nrevert\n")
journal = (state / "journal").read_text() if (state / "journal").exists() else ""
check(r.stdout.split() == ["PENDING", "KEPT"] and r2.stdout.split() == ["PENDING", "REVERTED"]
      and getattr(lactd, "reverted_awake", False) and '"power_cap": 280' in journal,
      f"apply on a sleeping card: awake while LACT sets, reverts and is read back ({r.stdout!r} {r2.stdout!r} {journal!r})")
no_node = {"BUGOS_DEV": str(TMP / "dev-without-a-node")}   # it does not wake up
r = subprocess.run([*ASLEEP_HELPER, "apply", SLOT], input="{}\nkeep\n", capture_output=True, text=True, timeout=60,
                   env=helper_env(state, laptop, **no_node))
kept = json.loads((state / "state.json").read_text())["cards"] if (state / "state.json").exists() else None
check(r.returncode == 4 and "PENDING" not in r.stdout and kept == {SLOT: {"power_cap": 250}},
      f"a card that does not wake up: nothing is changed, and an empty set never replaces the kept values "
      f"({r.returncode} {r.stdout!r} {kept})")
gone = TMP / "state-asleep-reset"
shutil.copytree(state, gone)
r = subprocess.run([*ASLEEP_HELPER, "reset", SLOT], capture_output=True, text=True, timeout=60,
                   env=helper_env(gone, laptop, **no_node))
check(r.returncode == 4 and r.stdout.strip() == "RESTART"
      and json.loads((gone / "state.json").read_text())["cards"] == {},
      f"reset on a card that does not wake up: it has its defaults after a restart, and says so ({r.returncode})")
r = run_asleep(state, "reset", SLOT)
cap = laptop / "devices" / "pci0000:00" / SLOT / "hwmon" / "hwmon3" / "power1_cap"
check(r.returncode == 0 and "set_gpu_config" in lactd.commands()[-2:] and cap.read_text().strip() == "304000000",
      f"reset on a sleeping card: awake for LACT and for the driver's own defaults ({r.returncode} {cap.read_text()!r})")
cap.write_text("280000000\n")
(laptop / "devices" / "pci0000:00" / SLOT / "pp_od_clk_voltage").write_text(OD_RDNA4)
(laptop / "devices" / "pci0000:00" / SLOT / "gpu_od" / "fan_ctrl" / "fan_curve").write_text(FAN_CURVE)
(laptop / "devices" / "pci0000:00" / SLOT / "gpu_od" / "fan_ctrl" / "fan_zero_rpm_enable").write_text(ZERO_RPM)
lactd.close()

# Out of range: exit 3, no request at all.
lactd = FakeLactd(TMP / "lactd.sock", IDENT)
state = TMP / "state-range"
r = run_helper(state, "apply", SLOT, stdin=json.dumps({"power_cap": 999}) + "\nkeep\n")
check(r.returncode == 3 and "PENDING" not in r.stdout and lactd.requests == [] and not (state / "state.json").exists(),
      f"out of range: exit 3, LACT never asked, nothing saved ({r.returncode} {lactd.requests})")
check("refused" in (state / "journal").read_text(), "out of range: the refusal is in the journal")
r = run_helper(state, "apply", "0000:09:00.0", stdin="{}\n")
r2 = run_helper(state, "apply", "../../etc", stdin="{}\n")
check(r.returncode == 2 and r2.returncode == 2 and lactd.requests == [], "a slot without an AMD card, or junk: exit 2")

# No answer within the time: revert, no confirm; lactd disabled again (nothing is tuned).
CALLS.unlink(missing_ok=True)
state = TMP / "state-timeout"
start = time.monotonic()
r = run_helper(state, "apply", SLOT, stdin=json.dumps({"power_cap": 250}) + "\n")
took = time.monotonic() - start
check(r.stdout.split() == ["PENDING", "REVERTED"] and "confirm_pending_config:confirm" not in lactd.commands()
      and lactd.commands()[-2:] == ["confirm_pending_config:revert", "get_gpu_config"]
      and not (state / "state.json").exists(),
      f"no 'keep' (EOF): LACT told to revert and waited for, REVERTED, nothing saved ({lactd.commands()})")
check("systemctl disable --now lactd.service" in calls() and "no confirmation" in (state / "journal").read_text(),
      "revert with nothing tuned: lactd disabled again; the journal says why")
lactd.requests.clear()
proc = subprocess.Popen([sys.executable, str(HELPER), "apply", SLOT], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        text=True, env=helper_env(state))
proc.stdin.write(json.dumps({"power_cap": 250}) + "\n")
proc.stdin.flush()
first = proc.stdout.readline().strip()
time.sleep(2.0)   # longer than BUGOS_GPU_CONFIRM_SECONDS: nobody clicked
try:
    proc.stdin.write("keep\n")
    proc.stdin.close()
except BrokenPipeError:
    pass   # the helper already gave up and exited
rest = proc.stdout.read().split()
proc.wait(10)
check(first == "PENDING" and rest == ["REVERTED"] and "confirm_pending_config:confirm" not in lactd.commands(),
      f"'keep' after the timeout (a hung screen): still reverted ({first} {rest})")
lactd.close()

# lactd not running: enabled and started the first time; never with bugos.gpu=default.
CALLS.unlink(missing_ok=True)
(TMP / "lactd-started").unlink(missing_ok=True)
lactd = FakeLactd(TMP / "lactd.sock", IDENT, wait_for=TMP / "lactd-started")
state = TMP / "state-start"
r = run_helper(state, "apply", SLOT, stdin=json.dumps({"power_cap": 300}) + "\nkeep\n")
check(r.stdout.split() == ["PENDING", "KEPT"] and "systemctl enable --now lactd.service" in calls(),
      f"first apply: 'systemctl enable --now lactd.service', then the change ({calls()} {r.stderr[-200:]})")
lactd.close()
CALLS.unlink(missing_ok=True)
(TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x bugos.gpu=default quiet\n")
r = run_helper(TMP / "state-escape", "apply", SLOT, stdin=json.dumps({"power_cap": 300}) + "\nkeep\n")
check(r.returncode == 4 and not calls() and "bugos.gpu=default" in (TMP / "state-escape" / "journal").read_text(),
      "kernel argument bugos.gpu=default: lactd is not started, exit 4")
(TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x rhgb quiet\n")

# Reset: LACT back to defaults, state cleared, default config, lactd off, sysfs defaults, notice gone.
CALLS.unlink(missing_ok=True)
lactd = FakeLactd(TMP / "lactd.sock", IDENT)
state = TMP / "state-keep"
(state / "reset-notice").write_text("x\n")
hw = tuned_sys / "devices" / "pci0000:00" / SLOT / "hwmon" / "hwmon3"
(hw / "power1_cap").write_text("280000000\n")
r = run_helper(state, "reset", SLOT)
check(r.returncode == 0 and r.stdout.strip() == "DONE" and lactd.commands()[-2:] == ["set_gpu_config",
                                                                                    "confirm_pending_config:confirm"]
      and lactd.requests[-2]["args"]["config"] == {"fan_control_enabled": False},
      f"reset: LACT gets an empty config, confirmed ({lactd.commands()})")
st = json.loads((state / "state.json").read_text())
check(st["cards"] == {} and st.get("ids") == {} and "systemctl disable --now lactd.service" in calls()
      and (state / "etc-lact" / "config.yaml").read_text() == gpu.DEFAULT_LACT_CONFIG
      and not (state / "reset-notice").exists(), "reset: state cleared, the shipped LACT config back, lactd disabled")
check((hw / "power1_cap").read_text().strip() == "304000000"
      and (tuned_sys / "devices" / "pci0000:00" / SLOT / "pp_od_clk_voltage").read_text() == "c\n",
      "reset: the driver defaults written to sysfs too (power1_cap_default; 'r' then 'c' to the overdrive table)")
fan_ctrl = tuned_sys / "devices" / "pci0000:00" / SLOT / "gpu_od" / "fan_ctrl"
check((fan_ctrl / "fan_zero_rpm_enable").read_text() == "c\n"
      and (fan_ctrl / "fan_zero_rpm_stop_temperature").read_text() == "c\n",
      "reset: zero RPM and its stop temperature back to the firmware default ('r', 'c'; LACT never resets them)")
(fan_ctrl / "fan_zero_rpm_enable").write_text(ZERO_RPM)
(fan_ctrl / "fan_zero_rpm_stop_temperature").write_text(ZERO_RPM_STOP)
(tuned_sys / "devices" / "pci0000:00" / SLOT / "pp_od_clk_voltage").write_text(OD_RDNA4)
(tuned_sys / "devices" / "pci0000:00" / SLOT / "gpu_od" / "fan_ctrl" / "fan_curve").write_text(FAN_CURVE)
lactd.close()

# ================================================================================================ guard ===
def gpu_notice_gone(state: Path) -> bool:
    """bugos_gpu.reset_notice() as Settings, Help and the notification see it, for this state folder."""
    before = os.environ.get("BUGOS_GPU_STATE")
    os.environ["BUGOS_GPU_STATE"] = str(state)
    try:
        return not gpu.reset_notice()
    finally:
        if before is None:
            os.environ.pop("BUGOS_GPU_STATE")
        else:
            os.environ["BUGOS_GPU_STATE"] = before


state = TMP / "guard"
config = state / "etc-lact" / "config.yaml"
config.parent.mkdir(parents=True)
config.write_text("gpus:\n  x: {power_cap: 280}\n")
(state / "state.json").write_text(json.dumps({"cards": {SLOT: {"power_cap": 280}}}))
CALLS.unlink(missing_ok=True)
r = run_helper(state, "guard-boot")
check(r.returncode == 0 and (state / "running").exists() and config.read_text() == "gpus:\n  x: {power_cap: 280}\n",
      "guard: first boot (no 'running' marker): nothing reset, marker made")
run_helper(state, "guard-shutdown")
check(not (state / "running").exists(), "guard: clean shutdown removes the marker")
run_helper(state, "guard-boot")
r = run_helper(state, "guard-boot")   # booted again without guard-shutdown in between: unclean
failed = list(state.glob("config-*.yaml.failed"))
check(len(failed) == 1 and failed[0].read_text() == "gpus:\n  x: {power_cap: 280}\n"
      and config.read_text() == gpu.DEFAULT_LACT_CONFIG and json.loads((state / "state.json").read_text())["cards"] == {},
      f"guard: unclean + tuned: old config kept as config-<date>.yaml.failed, default written ({failed})")
check((state / "reset-notice").exists() and stat.S_IMODE((state / "reset-notice").stat().st_mode) == 0o644
      and "systemctl disable lactd.service" in calls() and "ended uncleanly" in (state / "journal").read_text(),
      "guard: a notice for the session (0644), lactd disabled, a warning in the journal")
notice_text = (state / "reset-notice").read_text()
# The page tells you that the values were reset; you tune again, milder. The unit is off now, but lactd still runs.
again = TMP / "guard-again"
shutil.copytree(state, again)
lactd = FakeLactd(TMP / "lactd.sock", IDENT)
r = run_helper(again, "apply", SLOT, stdin=json.dumps({"power_cap": 290}) + "\nrevert\n")
check(r.stdout.split() == ["PENDING", "REVERTED"] and not lactd_enabled(),
      f"after a crash reset, tuned again but not kept: lactd stays off for the next start ({calls()})")
r = run_helper(again, "apply", SLOT, stdin=json.dumps({"power_cap": 290}) + "\nkeep\n")
check(r.stdout.split() == ["PENDING", "KEPT"] and lactd_enabled(),
      f"after a crash reset, tuned again and kept: lactd is on again, so it also holds after a restart ({calls()})")
lactd.close()
run_helper(state, "guard-shutdown")
run_helper(state, "guard-boot")   # the next boot, after a clean shutdown
check(not (state / "reset-notice").exists() and gpu_notice_gone(state) and (state / "running").exists()
      and "reset notice of the previous boot cleared" in (state / "journal").read_text(),
      f"guard: the notice lasts one boot: a clean shutdown and the next boot remove it ({notice_text.strip()})")
run_helper(state, "guard-shutdown")
run_helper(state, "guard-boot")
check(not (state / "reset-notice").exists() and len(list(state.glob("config-*.yaml.failed"))) == 1,
      "guard: later clean boots: still no notice, nothing reset")
r = run_helper(state, "guard-boot")   # unclean again, but nothing tuned now
check(len(list(state.glob("config-*.yaml.failed"))) == 1 and not (state / "reset-notice").exists(),
      "guard: unclean but untuned: nothing to do")
(state / "reset-notice").write_text(notice_text)   # a notice from the boot before, then another crash, untuned
r = run_helper(state, "guard-boot")
check(not (state / "reset-notice").exists(), "guard: an old notice never outlives the boot after it, crash or not")

# B365: LACT sets what is in its own file at every start, so the guard goes by that file as well.
LACT_WROTE = """version: 7
daemon:
  log_level: info
  admin_group: root
  disable_clocks_cleanup: false
apply_settings_timer: 20
gpus:
  1002:7550-1DA2:E490-0000:03:00.0:
    fan_control_enabled: false
{values}current_profile: null
auto_switch_profiles: false
"""                                       # as LACT 0.10.1 writes it, here for a card with nothing tuned
TUNED = LACT_WROTE.format(values="    power_cap: 280.0\n    gpu_clock_offsets:\n      0: 200\n")
UNTUNED = LACT_WROTE.format(values="")


def after_a_crash(name: str, state_text: str | None, lact_text: str) -> tuple[bool, bool]:
    """(LACT's file is back to the defaults, there is a notice) after an unclean shutdown."""
    state = TMP / ("crash-" + name)
    config = state / "etc-lact" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text(lact_text)
    if state_text is not None:
        (state / "state.json").write_text(state_text)
    (state / "running").write_text("")
    run_helper(state, "guard-boot")
    return config.read_text() == gpu.DEFAULT_LACT_CONFIG, (state / "reset-notice").exists()


NOTHING = json.dumps({"cards": {}, "ids": {}})
seen = {name: after_a_crash(name, *texts) for name, texts in {
    "missing": (None, TUNED), "empty": ("", TUNED), "cut-off": ('{"cards": {"0000:03', TUNED),
    "older": (NOTHING, TUNED), "untuned": (NOTHING, UNTUNED), "never-tuned": (None, gpu.DEFAULT_LACT_CONFIG)}.items()}
check(seen == {"missing": (True, True), "empty": (True, True), "cut-off": (True, True), "older": (True, True),
               "untuned": (False, False), "never-tuned": (True, False)},
      f"guard: resets what LACT would set again, also when BugOS's own list is missing, damaged or older ({seen})")


class FakeLactdLooks(FakeLactd):
    """What state.json says at the moment that LACT is told to keep the values, or to drop them."""
    looked: list = []

    def answer(self, req: dict):
        if req["command"] == "confirm_pending_config":
            FakeLactdLooks.looked.append((req["args"]["command"], json.loads(
                (state / "state.json").read_text())["cards"] if (state / "state.json").is_file() else None))
        return super().answer(req)


lactd = FakeLactdLooks(TMP / "lactd.sock", IDENT)
state = TMP / "crash-order"
r = run_helper(state, "apply", SLOT, stdin=json.dumps({"power_cap": 290}) + "\nkeep\n")
check(r.stdout.split() == ["PENDING", "KEPT"] and lactd.looked == [("confirm", {SLOT: {"power_cap": 290}})],
      f"apply: BugOS's list is written before LACT keeps the values, so a crash right after it is undone ({lactd.looked})")
lactd.looked.clear()
state = TMP / "crash-unwritable"
(state / "state.json.new").mkdir(parents=True)     # writing it gives an OSError, as on a full disk
r = run_helper(state, "apply", SLOT, stdin=json.dumps({"power_cap": 290}) + "\nkeep\n")
check(r.returncode == 1 and r.stdout.split() == ["PENDING"] and lactd.looked == [("revert", None)],
      f"apply: when BugOS's list cannot be written nothing is kept, and Settings hears that it failed "
      f"({r.returncode} {r.stdout.split()} {lactd.looked} {r.stderr[-200:]!r})")
lactd.close()
lactd = FakeLactdLooks(TMP / "lactd.sock", IDENT)
lactd.answer = lambda req: gpu.LactError("no") if req.get("args") == {"command": "confirm"} else FakeLactd.answer(lactd, req)
state = TMP / "crash-refused"
state.mkdir()
(state / "state.json").write_text(json.dumps({"cards": {SLOT: {"power_cap": 270}}}))
r = run_helper(state, "apply", SLOT, stdin=json.dumps({"power_cap": 290}) + "\nkeep\n")
check(r.stdout.split() == ["PENDING", "REVERTED"]
      and json.loads((state / "state.json").read_text())["cards"] == {SLOT: {"power_cap": 270}},
      f"apply: when LACT does not keep the values, BugOS's list has the old ones again "
      f"({r.stdout.split()} {(state / 'state.json').read_text()})")
lactd.close()

synced: list[str] = []
real_fsync = os.fsync
os.fsync = lambda fd: (synced.append(Path(os.readlink(f"/proc/self/fd/{fd}")).name), real_fsync(fd))[1]
real_dir, gpu.state_dir = gpu.state_dir, lambda: TMP / "crash-sync"
gpu.write_state({"cards": {SLOT: {"power_cap": 280}}})
gpu.state_dir, os.fsync = real_dir, real_fsync
check(synced == ["state.json.new", "crash-sync"],
      f"state.json is on the disk before anything else goes on: the file and its folder ({synced})")

# ========================================================================================== unlock/lock ===
state = TMP / "od"
CALLS.unlink(missing_ok=True)
r = run_helper(state, "unlock", sysroot=plain)
check(r.stdout.strip() == "RESTART" and calls() == ["rpm-ostree kargs --append-if-missing=amdgpu.ppfeaturemask=0xfff7ffff"]
      and json.loads((state / "state.json").read_text())["overdrive_requested"] is True,
      f"unlock: 0xfff7bfff | 0x4000 as a kernel argument; state says requested ({calls()})")
check("0xfff7bfff -> 0xfff7ffff (restart required; kernel will be tainted)" in (state / "journal").read_text(),
      "unlock: the journal line with both masks")
(TMP / "kargs").write_text("root=UUID=x amdgpu.ppfeaturemask=0xffffbfff quiet\n")
CALLS.unlink(missing_ok=True)
run_helper(state, "unlock", sysroot=plain)
check(calls() == ["rpm-ostree kargs --delete-if-present=amdgpu.ppfeaturemask=0xffffbfff "
                  "--append-if-missing=amdgpu.ppfeaturemask=0xffffffff"],
      f"unlock: an existing mask argument is replaced, never doubled ({calls()})")
(TMP / "kargs").write_text("root=UUID=x amdgpu.ppfeaturemask=0xfff7ffff quiet\n")
CALLS.unlink(missing_ok=True)
r = run_helper(state, "lock", sysroot=tuned_sys)
check(calls() == ["rpm-ostree kargs --delete-if-present=amdgpu.ppfeaturemask=0xfff7ffff"]
      and json.loads((state / "state.json").read_text())["overdrive_requested"] is False,
      f"lock: the argument removed; state says not requested ({calls()})")
CALLS.unlink(missing_ok=True)
(TMP / "kargs").write_text("root=UUID=x quiet\n")
r = run_helper(state, "unlock", sysroot=tuned_sys)
check(r.stdout.strip() == "ON" and not calls(), "unlock while the live mask has the bit already: nothing to add")
r = run_helper(state, "guard", sysroot=tuned_sys)
check(r.returncode == 64, "an unknown command: usage, exit 64")

# B364: Turn off gives back the mask that was there before Turn on. People set one to work around a fault of their card.
real_rpm_ostree = (BIN / "rpm-ostree").read_text()
fake("rpm-ostree", f'''[ "$1" = kargs ] || exit 1
if [ $# -eq 1 ]; then cat "{TMP}/kargs"; exit 0; fi
read -r -a have <"{TMP}/kargs"; shift
for a in "$@"; do case "$a" in
  --delete-if-present=*) n=(); for h in "${{have[@]}}"; do [ "$h" = "${{a#*=}}" ] || n+=("$h"); done; have=("${{n[@]}}");;
  --append-if-missing=*) case " ${{have[*]}} " in *" ${{a#*=}} "*) ;; *) have+=("${{a#*=}}");; esac;;
esac; done
echo "${{have[*]}}" >"{TMP}/kargs"''')


def masks_after(name: str, live: str, before: str, *steps: str) -> list[str]:
    """The mask argument of the next start after each step: a command of the helper, or 'by hand:' and another one."""
    state, root, seen = TMP / ("mask-" + name), fake_sys("mask-" + name, live), []
    (TMP / "kargs").write_text(f"root=UUID=x {before} quiet\n")
    for step in steps:
        if step.startswith("by hand:"):
            (TMP / "kargs").write_text(f"root=UUID=x {step.partition(':')[2]} quiet\n")
        else:
            run_helper(state, step, sysroot=root)
        words = (TMP / "kargs").read_text().split()
        seen.append(" ".join(w for w in words if w.startswith("amdgpu.")))
        if not {"root=UUID=x", "quiet"} <= set(words):
            seen.append("lost another argument")
    return seen


MASK = "amdgpu.ppfeaturemask="
seen = {
    "none": masks_after("none", "0xfff7bfff", "", "unlock", "lock"),
    "their own": masks_after("own", "0xfff73fff", MASK + "0xFFF73FFF", "unlock", "lock"),
    "their own, twice": masks_after("twice", "0xfff73fff", MASK + "0xFFF73FFF", "unlock", "lock", "unlock", "lock"),
    "their own, with overdrive": masks_after("bit", "0xfff77fff", MASK + "0xfff77fff", "lock"),
    "another one since": masks_after("since", "0xfff7bfff", "", "unlock", "by hand:" + MASK + "0xfff5ffff", "lock"),
}
check(seen == {"none": [MASK + "0xfff7ffff", ""], "their own": [MASK + "0xfff77fff", MASK + "0xFFF73FFF"],
               "their own, twice": [MASK + "0xfff77fff", MASK + "0xFFF73FFF"] * 2,
               "their own, with overdrive": [MASK + "0xfff73fff"],
               "another one since": [MASK + "0xfff7ffff", MASK + "0xfff5ffff", MASK + "0xfff5bfff"]},
      f"lock: the mask argument that was there comes back; of one that somebody else set only overdrive goes ({seen})")
(BIN / "rpm-ostree").write_text(real_rpm_ostree)

# ============================================================================== policy, units, config ===
policy = ROOT / "system_files" / "usr" / "share" / "polkit-1" / "actions" / "org.bugos.gpu.policy"
tree = ET.parse(policy)
actions = {a.get("id"): a for a in tree.getroot().iter("action")}
ann = {i: {x.get("key").rsplit(".", 1)[-1]: x.text for x in a.iter("annotate")} for i, a in actions.items()}
check(set(actions) == {"org.bugos.gpu.tune", "org.bugos.gpu.reset", "org.bugos.gpu.unlock", "org.bugos.gpu.lock",
                       "org.bugos.gpu.probe"}
      and all(a["path"] == "/usr/libexec/bugos-gpu-root" for a in ann.values()),
      "policy: well-formed; tune, reset, unlock, lock and probe all point at /usr/libexec/bugos-gpu-root")
check({a["argv1"] for a in ann.values()} == {"apply", "reset", "unlock", "lock", "probe"},
      "policy: each action names its first argument (exec.argv1); guard-boot/shutdown have none")
probe_defaults = {x.tag: x.text for x in actions["org.bugos.gpu.probe"].find("defaults")}
check(probe_defaults == {"allow_any": "no", "allow_inactive": "no", "allow_active": "yes"},
      f"policy: probe (read only) runs without a password for the active session, never for others ({probe_defaults})")
check(actions["org.bugos.gpu.tune"].find("defaults/allow_active").text == "auth_admin_keep"
      and actions["org.bugos.gpu.unlock"].find("defaults/allow_active").text == "auth_admin"
      and actions["org.bugos.gpu.tune"].find("message").text == "Enter your password to change graphics card settings"
      and actions["org.bugos.gpu.unlock"].find("message").text
      == "Enter your password to unlock advanced graphics card tuning"
      and all(a.find("message[@{http://www.w3.org/XML/1998/namespace}lang='nl']") is not None
              for a in actions.values()),
      "policy: keep for tuning, a fresh password for the kernel argument; English messages with Dutch")
check(os.access(HELPER, os.X_OK) and HELPER.read_text().startswith("#!/usr/bin/python3"),
      "the helper is executable (build.sh chmods /usr/libexec/bugos-* too)")
SD = ROOT / "system_files" / "usr" / "lib" / "systemd"
guard = (SD / "system" / "bugos-gpu-guard.service").read_text()
dropin = (SD / "system" / "lactd.service.d" / "bugos.conf").read_text()
notice = (SD / "user" / "bugos-gpu-notice.service").read_text()
check("ExecStart=/usr/libexec/bugos-gpu-root guard-boot" in guard and "ExecStop=/usr/libexec/bugos-gpu-root guard-shutdown"
      in guard and "Before=lactd.service" in guard and "DefaultDependencies=no" in guard
      and "RemainAfterExit=yes" in guard and "WantedBy=multi-user.target" in guard,
      "guard unit: oneshot before lactd, ExecStop marks a clean shutdown")
check("ConditionKernelCommandLine=!bugos.gpu=default" in dropin and "Requires=bugos-gpu-guard.service" in dropin
      and "After=bugos-gpu-guard.service" in dropin, "lactd drop-in: after the guard, never with bugos.gpu=default")
check("ConditionPathExists=/var/lib/bugos/gpu/reset-notice" in notice and "bugos_gpu.py notice" in notice
      and "WantedBy=graphical-session.target" in notice, "notice unit: only when the guard left a notice")
if shutil.which("systemd-analyze"):
    v = subprocess.run(["systemd-analyze", "verify", "--man=no", str(SD / "system" / "bugos-gpu-guard.service")],
                       capture_output=True, text=True)
    bad = [x for x in (v.stdout + v.stderr).splitlines()
           if x.strip() and not any(s in x for s in ("is not executable", "IPv6", "Failed to", "not running",
                                                       "lactd.service", "No such file"))]
    check(not bad, f"systemd-analyze verify: the guard unit reads cleanly ({bad})")
tmpfiles = (ROOT / "system_files" / "usr" / "lib" / "tmpfiles.d" / "bugos-gpu.conf").read_text()
check("d /var/lib/bugos/gpu 0755 root root -" in tmpfiles, "tmpfiles: /var/lib/bugos/gpu (0755, root)")
shipped = (ROOT / "system_files" / "etc" / "lact" / "config.yaml").read_text()
check(shipped == gpu.DEFAULT_LACT_CONFIG and "admin_group: root" in shipped and "version: 7" in shipped
      and "tcp_listen_address" not in shipped, "LACT config: the guard's default, root-only socket, no TCP, version 7")
build = (ROOT / "build_files" / "build.sh").read_text()
lact_block = build[build.index("LACT_VERSION="):build.index("rpm -q lact-headless")]
check("LACT_SHA256=d09352ba4932c77e74ea9da6204258a38c3fe334f2cd02c598442bc932347908" in build
      and "sha256sum -c -" in lact_block and "|| true" not in lact_block and "curl -fsSL" in lact_block
      and "dnf5 install -y \"$LACT_TMP/" in lact_block, "build.sh: pinned lact-headless RPM, sha256-checked, fails loudly")
check("copr" not in build.lower().replace("download.copr.fedorainfracloud.org", "").replace("lact's own copr", "")
      .replace("no copr .repo", ""), "build.sh: no COPR repository is added to the image")
check("systemctl enable bugos-gpu-guard.service" in build and "systemctl disable lactd.service" in build
      and "systemctl --global enable bugos-gpu-notice.service" in build
      and "io.github.ilya_zlobintsev.LACT.desktop" in build, "build.sh: guard on, lactd off, no LACT menu entry")
gm = [p for p in (ROOT / "system_files").rglob("*") if p.is_file() and "gamemode" in p.name and p.suffix == ".ini"]
check(not any("apply_gpu_optimisations" in p.read_text() for p in gm),
      "gamemode: no apply_gpu_optimisations (it would fight LACT over the GPU)")

# G7: overdrive taints the kernel (bit 2, 'S'); 'Ready for anti-cheat?' only counts unsigned modules (bit 13).
import bugos_anticheat as ac  # noqa: E402

proc_root = TMP / "proc"
(proc_root / "sys" / "kernel").mkdir(parents=True)
results = []
for value in (gpu.TAINT_CPU_OUT_OF_SPEC, 1 << 13, gpu.TAINT_CPU_OUT_OF_SPEC | (1 << 13)):
    (proc_root / "sys" / "kernel" / "tainted").write_text(f"{value}\n")
    results.append(ac.check_drivers(proc_root).state)
check(results == [ac.OK, ac.BAD, ac.BAD], f"anti-cheat: overdrive's taint alone is fine, an unsigned module is not ({results})")

# The help report and the notice.
os.environ["BUGOS_GPU_STATE"] = str(TMP / "state-start")
os.environ["BUGOS_PROC"] = str(proc_root)
os.environ["BUGOS_SYS"] = str(tuned_sys)
report = "\n".join(gpu.report_lines())
check("Graphics card tuning: custom" in report and SLOT in report and "overdrive: on (ppfeaturemask 0xfff7ffff)" in report
      and "kernel taint: 8196" in report and "bugos.gpu=default" in report,
      f"help report: tuned values, overdrive, the taint number, the escape hatch ({report})")
os.environ.pop("BUGOS_PROC")
fake("notify-send", f'echo "$*" >>"{TMP}/notified"; echo settings')
fake("bugos-settings", f'echo "$*" >>"{TMP}/opened"')
os.environ["PATH"] = f"{BIN}:{os.environ['PATH']}"
os.environ["XDG_STATE_HOME"] = str(TMP / "xdg-state")
check(gpu.notify_reset() == 0 and not (TMP / "notified").exists(), "notice: none without a reset-notice file")
boot = TMP / "proc-boot"
(boot / "sys" / "kernel" / "random").mkdir(parents=True)
(boot / "sys" / "kernel" / "random" / "boot_id").write_text("boot-a\n")
os.environ["BUGOS_PROC"] = str(boot)
(TMP / "state-start" / "reset-notice").write_text("2026-12-15T22:10:00 0000:03:00.0\n")
gpu.notify_reset()
time.sleep(0.3)
gpu.notify_reset()
sent_lines = (TMP / "notified").read_text().splitlines()
check(len(sent_lines) == 1 and "Graphics card settings reset" in sent_lines[0] and "--action=settings=Settings"
      in sent_lines[0] and (TMP / "opened").read_text().strip() == "graphics-card",
      f"notice: once, 'Graphics card settings reset' with Settings, which opens the page ({sent_lines})")
(boot / "sys" / "kernel" / "random" / "boot_id").write_text("boot-b\n")
gpu.notify_reset()   # a later boot with the same notice (the guard did not run): not again
check(len((TMP / "notified").read_text().splitlines()) == 1, "notice: the same reset is never told twice, not in a later boot")
(TMP / "state-start" / "reset-notice").write_text("2026-12-16T20:00:00 0000:03:00.0\n")
gpu.notify_reset()   # a new crash reset: told again
time.sleep(0.3)
check(len((TMP / "notified").read_text().splitlines()) == 2, "notice: a new crash reset is told again")
os.environ.pop("BUGOS_PROC")
(TMP / "state-start" / "reset-notice").unlink()


# ================================================================================================ Nvidia ===
# LACT 0.10.1's answers for Nvidia cards, in lact-schema's JSON (DeviceInfo, DeviceStats, ClocksInfo with the
# "nvidia" ClocksTable; None fields left out as LACT's skip_serializing_none does). Power and fan numbers are what
# NVML reports for these Founders Edition cards (nvidia-smi -q: 4070 100-220 W, default 200; 3080 100-370 W, default
# 320; fans 30-100 %, which LACT turns into pwm 77-255). Offset ranges differ per card and driver.
RTX4070 = {
    "info": {"pci_info": {"device_pci_info": {"vendor_id": "10DE", "vendor": "NVIDIA Corporation", "model_id": "2786",
                                              "model": "AD104 [GeForce RTX 4070]"},
                          "subsystem_pci_info": {"vendor_id": "10DE", "vendor": "NVIDIA Corporation",
                                                 "model_id": "188E"}},
             "driver": "nvidia 580.95.05", "vbios_version": "95.04.31.00.36",
             "link_info": {"current_width": "16", "current_speed": "16 GT/s Gen 4", "max_width": "16",
                           "max_speed": "16 GT/s Gen 4"},
             "drm_info": {"device_name": "NVIDIA GeForce RTX 4070", "family_name": "Ada", "chip_class": "Ada",
                          "streaming_multiprocessors": 46, "cuda_cores": 5888, "vram_type": "GDDR6X",
                          "vram_bit_width": 192, "vram_clock_ratio": 1.0, "amd_ip_info": [], "intel": {}},
             "flags": ["ConfigurableFanControl", "AutoFanThreshold"]},
    "stats": {"fan": {"control_enabled": False, "pwm_current": 76, "speed_current": 1080, "pwm_max": 255,
                      "pwm_min": 77, "pmfw_info": {}},
              "nvidia_thermal_info": {"target_temp": {"current": 83, "allowed_range": [65, 90]},
                                      "target_temp_default": 83},
              "clockspeed": {"gpu_clockspeed": 2475, "vram_clockspeed": 10501, "sensors": {"SM": 2475, "Video": 1965}},
              "voltage": {"gpu": 1005, "sensors": {}}, "vram": {"total": 12878610432, "used": 1180696576},
              "power": {"current": 186.42, "cap_current": 200.0, "cap_max": 220.0, "cap_min": 100.0,
                        "cap_default": 200.0},
              "temps": {"GPU": {"current": 54.0, "crit": 95.0, "primary": True, "display_only": False}},
              "busy_percent": 97, "active_power_mizer_mode": "Adaptive",
              "supported_power_mizer_modes": ["Adaptive", "PreferMaximumPerformance", "Auto"],
              "active_power_states": {"core": 0, "memory": 0}, "throttle_info": {}},
    "clocks": {"table": {"type": "nvidia", "value": {
        "gpu_offsets": {"0": {"current": 0, "min": -1000, "max": 1000}},
        "mem_offsets": {"0": {"current": 0, "min": -2000, "max": 6000}},
        "gpu_clock_range": [210, 3105], "vram_clock_range": [405, 10501],
        "voltage_boost": {"current": 0, "min": 0, "max": 100}}}},
}
RTX3080 = json.loads(json.dumps(RTX4070))
RTX3080["info"]["pci_info"]["device_pci_info"].update(model_id="2206", model="GA102 [GeForce RTX 3080]")
RTX3080["info"]["drm_info"].update(device_name="NVIDIA GeForce RTX 3080", family_name="Ampere", chip_class="Ampere")
RTX3080["stats"]["power"] = {"current": 301.7, "cap_current": 320.0, "cap_max": 370.0, "cap_min": 100.0,
                             "cap_default": 320.0}
RTX3080["stats"]["vram"] = {"total": 10737418240, "used": 2147483648}
RTX3080["clocks"]["table"]["value"]["gpu_offsets"] = {"0": {"current": 0, "min": -1000, "max": 1000},
                                                      "2": {"current": 0, "min": -1000, "max": 1000}}
LAPTOP = json.loads(json.dumps(RTX4070))   # GeForce RTX 4070 Laptop GPU: no power limit, no fans in NVML
LAPTOP["info"]["pci_info"]["device_pci_info"].update(model_id="2820", model="AD106M [GeForce RTX 4070 Max-Q / Mobile]")
LAPTOP["stats"]["power"] = {"current": 35.1}
LAPTOP["stats"]["fan"] = {"control_enabled": False, "pmfw_info": {}}
OLD_DRIVER = json.loads(json.dumps(RTX3080))   # 515: no nvmlDeviceGetMinMaxFanSpeed / SetFanSpeed_v2 yet
OLD_DRIVER["info"]["driver"] = "nvidia 515.86.01"
# LACT's own test fixture for an Nvidia card without NVML (lact-daemon/src/tests/snapshots/
# lact_daemon__tests__nvidia__rtx4080.snap): the sysfs-only fallback controller.
NO_NVML = {"info": {"driver": "nvidia", "drm_info": {"vram_clock_ratio": 1.0}, "flags": ["DumpableVBios"],
                    "link_info": {"current_speed": "5.0 GT/s PCIe", "current_width": "16"},
                    "pci_info": {"device_pci_info": {"model": "AD103 [GeForce RTX 4080]", "model_id": "2704",
                                                     "vendor": "NVIDIA Corporation", "vendor_id": "10DE"},
                                 "subsystem_pci_info": {"model": "MSI RTX 4080 Suprim X", "model_id": "5110",
                                                        "vendor": "Micro-Star International Co., Ltd. [MSI]",
                                                        "vendor_id": "1462"}},
                    "vulkan_instances": []},
           "stats": {"clockspeed": {"sensors": {}}, "fan": {"control_enabled": False, "pmfw_info": {}}, "power": {},
                     "temps": {}, "voltage": {"sensors": {}}, "vram": {}},
           "clocks": None}

n70 = gpu.nvml_from_lact(**RTX4070)
check(n70.available and n70.driver_version == "580.95.05" and n70.power == gpu.PowerRange(100, 220, 200, 200)
      and n70.gpu_offset == (-1000, 1000) and n70.mem_offset == (-2000, 6000) and n70.memory == 12878610432,
      f"NVML via LACT, RTX 4070: power 100-220 W (default 200), GPU and memory offsets at P0, 12 GB ({n70})")
check(n70.fan_speed == (31, 100), f"RTX 4070: fan 30-100 % (pwm 77-255); a curve starts at 31 % ({n70.fan_speed})")
n80 = gpu.nvml_from_lact(**RTX3080)
check(n80.available and n80.power == gpu.PowerRange(100, 370, 320, 320) and n80.gpu_offset == (-1000, 1000)
      and n80.fan_speed == (31, 100), f"RTX 3080: 100-370 W (default 320); only P0's offset is used ({n80})")
nlap = gpu.nvml_from_lact(**LAPTOP)
check(nlap.available and nlap.power is None and nlap.fan_speed is None and nlap.gpu_offset == (-1000, 1000),
      f"laptop RTX 4070: no power limit and no fans in NVML, so no rows for them; offsets stay ({nlap})")
nold = gpu.nvml_from_lact(**OLD_DRIVER)
check(nold.available and nold.fan_speed is None and nold.power is not None,
      "driver 515 (before 520): no fan control, also when LACT reports a fan range")
nnone = gpu.nvml_from_lact(**NO_NVML)
check(not nnone.available and nnone.reason == "nvml",
      "LACT's own RTX 4080 fixture without NVML: not available ('nvml')")
check(gpu.NvmlInfo.from_dict(n70.to_dict()) == n70 and gpu.NvmlInfo.from_dict({"available": "yes"}) is None
      and gpu.NvmlInfo.from_dict({"available": True, "power": [300, 200, 250, 250]}).power is None,
      "nvml.json: a round trip keeps everything; junk and an upside-down power range are dropped")


def fake_nvidia(root: Path, i: int, slot: str, device: str, driver: str = "nvidia") -> str:
    """An Nvidia card as the nvidia driver shows it in sysfs: no hwmon, no mem_info_vram_total."""
    dev = root / "devices" / "pci0000:00" / slot
    dev.mkdir(parents=True)
    for name, value in (("class", "0x030000"), ("vendor", "0x10de"), ("device", device)):
        (dev / name).write_text(value + "\n")
    drv = root / "bus" / "pci" / "drivers" / driver
    drv.mkdir(parents=True, exist_ok=True)
    (dev / "driver").symlink_to(drv)
    (root / "class" / "drm").mkdir(parents=True, exist_ok=True)
    (root / "class" / "drm" / f"card{i}").mkdir()
    (root / "class" / "drm" / f"card{i}" / "device").symlink_to(dev)
    if driver == "nvidia":
        (root / "module" / "nvidia").mkdir(parents=True, exist_ok=True)
        (root / "module" / "nvidia" / "version").write_text("580.95.05\n")
    return slot


def fake_intel(root: Path, i: int, slot: str) -> None:
    dev = root / "devices" / "pci0000:00" / slot
    dev.mkdir(parents=True)
    for name, value in (("class", "0x030000"), ("vendor", INTEL), ("device", "0xa7a0")):
        (dev / name).write_text(value + "\n")
    drv = root / "bus" / "pci" / "drivers" / "i915"
    drv.mkdir(parents=True, exist_ok=True)
    (dev / "driver").symlink_to(drv)
    (root / "class" / "drm").mkdir(parents=True, exist_ok=True)
    (root / "class" / "drm" / f"card{i}").mkdir()
    (root / "class" / "drm" / f"card{i}" / "device").symlink_to(dev)


NV_SLOT = "0000:01:00.0"
NV_IDENT = "10DE:2786-10DE:188E-" + NV_SLOT
nv_sys = TMP / "nvidia"
fake_nvidia(nv_sys, 0, NV_SLOT, "0x2786")
nouveau_sys = TMP / "nouveau"
fake_nvidia(nouveau_sys, 0, NV_SLOT, "0x2786", driver="nouveau")
hybrid_sys = TMP / "hybrid"   # Intel graphics + RTX 4070 Laptop GPU
fake_intel(hybrid_sys, 0, "0000:00:02.0")
fake_nvidia(hybrid_sys, 1, NV_SLOT, "0x2820")
amd_hybrid = fake_sys("amd-hybrid")   # an AMD APU-style card next to an Nvidia card on the nvidia driver
fake_card(amd_hybrid, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), vram_gb=2)
fake_nvidia(amd_hybrid, 1, NV_SLOT, "0x2786")
NV_BOOT = TMP / "nv-proc"
(NV_BOOT / "sys" / "kernel" / "random").mkdir(parents=True)
(NV_BOOT / "sys" / "kernel" / "random" / "boot_id").write_text("boot-1\n")


class FakeLactdNvidia(FakeLactd):
    """lactd with Nvidia cards: list_devices, device_info, device_stats and device_clocks_info per id."""

    def __init__(self, path: Path, cards: dict, wait_for: Path | None = None):
        self.cards = cards
        super().__init__(path, "", wait_for)

    def answer(self, req: dict):
        cmd, args = req["command"], req.get("args") or {}
        if cmd == "list_devices":
            return [{"id": ident, "name": "x", "device_type": "Dedicated"} for ident in self.cards]
        card = self.cards.get(args.get("id"))
        if cmd in ("device_info", "device_stats", "device_clocks_info") and card is not None:
            data = card[{"device_info": "info", "device_stats": "stats", "device_clocks_info": "clocks"}[cmd]]
            return ValueError("Not supported") if data is None else data
        return {"get_gpu_config": {"fan_control_enabled": False, "power_mizer_mode": "Adaptive",
                                   "nvidia_thermal_options": {"target_temperature": 83}},
                "set_gpu_config": 20}.get(cmd)


def run_nv(state: Path, *args: str, stdin: str = "", sysroot: Path = nv_sys):
    return run_helper(state, *args, stdin=stdin, sysroot=sysroot, BUGOS_PROC=str(NV_BOOT))


def nv_cards(state: Path, root: Path = nv_sys) -> list:
    os.environ["BUGOS_GPU_STATE"] = str(state)
    os.environ["BUGOS_PROC"] = str(NV_BOOT)
    try:
        return cards_on(root)
    finally:
        os.environ.pop("BUGOS_GPU_STATE")
        os.environ.pop("BUGOS_PROC")


# Before the probe: the card is there, its limits are not known yet.
state = TMP / "nv-state"
c = nv_cards(state)[0]
check(c.is_nvidia and c.needs_probe and not c.supported and not c.tunable and c.full_name == "NVIDIA GeForce RTX 4070",
      "Nvidia on the nvidia driver, limits not read yet: needs a probe, nothing offered yet")

# The probe: lactd not running -> started for the moment (not enabled), asked, stopped again (nothing is tuned).
CALLS.unlink(missing_ok=True)
(TMP / "lactd-started").unlink(missing_ok=True)
lactd = FakeLactdNvidia(TMP / "lactd.sock", {NV_IDENT: RTX4070}, wait_for=TMP / "lactd-started")
r = run_nv(state, "probe", NV_SLOT)
check(r.returncode == 0 and r.stdout.strip() == "DONE" and calls() == ["systemctl start lactd.service",
                                                                     "systemctl stop lactd.service"],
      f"probe: lactd started for the moment and stopped again, never enabled ({calls()} {r.stderr[-300:]})")
check(lactd.commands() == ["list_devices", "device_info", "device_stats", "device_clocks_info"],
      f"probe: only reads (device_info, device_stats, device_clocks_info) ({lactd.commands()})")
nv_file = state / "nvml.json"
check(nv_file.exists() and stat.S_IMODE(nv_file.stat().st_mode) == 0o644
      and json.loads(nv_file.read_text())[NV_SLOT]["power"] == [100, 220, 200, 200],
      "probe: nvml.json (0644) keeps the limits, so Settings and Help read them without a password")
journal = (state / "journal").read_text()
check("probe 10de:2786 0000:01:00.0: driver 580.95.05, power 100-220 W (default 200), fan curve 31-100 %, "
      "gpu offset -1000..1000 MHz, mem offset -2000..6000 MHz" in journal, f"probe: one journal line with the raw "
      f"limits ({journal!r})")
lactd.close()
c = nv_cards(state)[0]
check(c.supported and c.tunable and not c.needs_probe and not c.needs_overdrive and c.fan == "nvml"
      and c.zero_rpm is None and c.od is None and c.memory == 12878610432
      and gpu.ranges(c) == {"power_cap": (100, 220), "clock_offset": (-1000, 1000), "mem_clock_offset": (-2000, 6000)},
      f"after the probe: power limit, fan curve, GPU and memory clock offsets; no overdrive, no zero RPM "
      f"({gpu.ranges(c)})")
check(gpu.default_curve(c) == [(40, 31), (55, 40), (65, 55), (75, 75), (85, 100)],
      "Nvidia: the starting curve is BugOS' default, kept above NVML's minimum")
(nv_sys / "module" / "nvidia" / "version").write_text("590.12.01\n")
check(nv_cards(state)[0].needs_probe, "a driver update makes the kept limits stale: read again")
(nv_sys / "module" / "nvidia" / "version").write_text("580.95.05\n")

# Validation and LACT's config.
good_nv = {"power_cap": 180, "fan_curve": [[40, 31], [55, 40], [65, 55], [75, 75], [85, 100]], "clock_offset": 150,
           "mem_clock_offset": 1000}
check(gpu.validate(c, good_nv) == [], "Nvidia: values inside NVML's limits pass")
for bad, why in (({"power_cap": 230}, "power above NVML's maximum"), ({"power_cap": 90}, "power below the minimum"),
                 ({"clock_offset": 1500}, "GPU offset above the range"), ({"mem_clock_offset": -2500}, "memory offset"),
                 ({"fan_curve": [[40, 30], [85, 100]]}, "a curve point at NVML's minimum (LACT would set 29 %)"),
                 ({"fan_curve": [[10, 40], [85, 100]]}, "a point below 20 °C"),
                 ({"voltage_offset": -50}, "voltage offset (AMD only)"), ({"zero_rpm": True}, "zero RPM (AMD only)"),
                 ({"max_memory_clock": 10000}, "max memory clock (AMD only)")):
    check(gpu.validate(c, bad) != [], f"Nvidia refused: {why}")
lact_nv = gpu.to_lact(c, good_nv, {"power_mizer_mode": "Adaptive", "nvidia_thermal_options": {"target_temperature": 83},
                                   "gpu_clock_offsets": {"0": 50}, "fan_control_enabled": False})
check(lact_nv == {"power_mizer_mode": "Adaptive", "nvidia_thermal_options": {"target_temperature": 83},
                  "fan_control_enabled": True, "power_cap": 180.0,
                  "fan_control_settings": {"mode": "curve", "static_speed": 0.5, "temperature_key": "edge",
                                           "interval_ms": 500, "spindown_delay_ms": 5000, "change_threshold": 2,
                                           "curve": {"40": 0.31, "55": 0.4, "65": 0.55, "75": 0.75, "85": 1.0}},
                  "gpu_clock_offsets": {"0": 150}, "mem_clock_offsets": {"0": 1000}},
      f"LACT config for Nvidia: power_cap, the curve, gpu_clock_offsets and mem_clock_offsets at P0 ({lact_nv})")
line = gpu.describe(c, gpu.clean(good_nv))
check(line == "power_cap 180W (range 100-220, default 200), fan curve [(40,31),(55,40),(65,55),(75,75),(85,100)] "
              "on gpu, sclk_offset 150MHz, mclk_offset 1000MHz", f"Nvidia journal line ({line})")

# Apply: the kept limits first (out of range: nothing reaches lactd), then the live ones, then set and confirm.
CALLS.unlink(missing_ok=True)
lactd = FakeLactdNvidia(TMP / "lactd.sock", {NV_IDENT: RTX4070})
r = run_nv(state, "apply", NV_SLOT, stdin=json.dumps({"power_cap": 300}) + "\nkeep\n")
check(r.returncode == 3 and lactd.requests == [] and "PENDING" not in r.stdout,
      f"Nvidia apply out of the kept range: exit 3, lactd never asked ({r.returncode} {lactd.commands()})")
r = run_nv(state, "apply", NV_SLOT, stdin=json.dumps(good_nv) + "\nkeep\n")
check(r.returncode == 0 and r.stdout.split() == ["PENDING", "KEPT"]
      and lactd.commands() == ["list_devices", "device_info", "device_stats", "device_clocks_info", "get_gpu_config",
                               "set_gpu_config", "confirm_pending_config:confirm"],
      f"Nvidia apply: live limits read, then set_gpu_config and confirm ({lactd.commands()} {r.stderr[-300:]})")
sent = lactd.requests[5]["args"]
check(sent["id"] == NV_IDENT and sent["config"]["mem_clock_offsets"] == {"0": 1000}
      and sent["config"]["gpu_clock_offsets"] == {"0": 150} and sent["config"]["power_cap"] == 180.0
      and sent["config"]["power_mizer_mode"] == "Adaptive",
      "Nvidia apply: the card's LACT id, offsets at P0, LACT's own Nvidia fields kept")
journal = (state / "journal").read_text()
check(f"apply {NV_SLOT} (10de:2786): power_cap 180W (range 100-220, default 200), fan curve [(40,31)," in journal
      and "sclk_offset 150MHz, mclk_offset 1000MHz -> pending" in journal and journal.rstrip().endswith("confirmed")
      and json.loads((state / "state.json").read_text())["cards"][NV_SLOT] == good_nv,
      "Nvidia apply: the same journal lines and state.json as on AMD")
lactd.close()
lower = json.loads(json.dumps(RTX4070))   # what NVML says now is lower than what was kept (another driver, a BIOS)
lower["stats"]["power"]["cap_max"] = 200.0
lactd = FakeLactdNvidia(TMP / "lactd.sock", {NV_IDENT: lower})
r = run_nv(state, "apply", NV_SLOT, stdin=json.dumps({"power_cap": 210}) + "\nkeep\n")
check(r.returncode == 3 and "set_gpu_config" not in lactd.commands()
      and "refused by the live NVML limits" in (state / "journal").read_text()
      and json.loads(nv_file.read_text())[NV_SLOT]["power"][1] == 200,
      f"Nvidia apply over the live limit: exit 3 before set_gpu_config; the kept limits updated ({lactd.commands()})")
lactd.close()

# Reset: LACT back to the driver defaults (power, offsets, automatic fan); nothing written to sysfs.
CALLS.unlink(missing_ok=True)
lactd = FakeLactdNvidia(TMP / "lactd.sock", {NV_IDENT: RTX4070})
r = run_nv(state, "reset", NV_SLOT)
check(r.returncode == 0 and lactd.commands()[-2:] == ["set_gpu_config", "confirm_pending_config:confirm"]
      and lactd.requests[-2]["args"] == {"id": NV_IDENT, "config": {"fan_control_enabled": False}}
      and json.loads((state / "state.json").read_text())["cards"] == {}
      and "systemctl disable --now lactd.service" in calls(),
      f"Nvidia reset: LACT's defaults, state cleared, lactd disabled ({lactd.commands()} {calls()})")
lactd.close()


# B158: LACT refuses, or does not run. Nvidia has no driver files to write, so the card keeps its values until a restart.
class RefusingLactd(FakeLactdNvidia):
    def answer(self, req: dict):
        if req["command"] == "set_gpu_config":
            return RuntimeError("NVML: Insufficient Permissions")
        return super().answer(req)


def reset_refused(target: str, kept: dict, lact: bool = True, karg: str = "rhgb quiet") -> tuple:
    """(exit code, the word it said, the cards that stay tuned, lactd disabled) of a reset that LACT does not do."""
    (state / "state.json").write_text(json.dumps({"cards": kept}))
    (TMP / "cmdline").write_text(f"BOOT_IMAGE=/vmlinuz root=UUID=x {karg}\n")
    CALLS.unlink(missing_ok=True)
    lactd = RefusingLactd(TMP / "lactd.sock", {NV_IDENT: RTX4070}) if lact else None
    r = run_nv(state, "reset", target)
    if lactd is not None:
        lactd.close()
    (TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x rhgb quiet\n")
    return (r.returncode, r.stdout.strip(), sorted(json.loads((state / "state.json").read_text())["cards"]),
            "systemctl disable --now lactd.service" in calls())


refused = [reset_refused(NV_SLOT, {NV_SLOT: good_nv}), reset_refused("all", {NV_SLOT: good_nv}),
           reset_refused(NV_SLOT, {NV_SLOT: good_nv}, lact=False)]
check(refused == [(4, "RESTART", [], True)] * 3,
      f"Nvidia reset that LACT refuses, or without LACT: only after a restart, and not tuned again then ({refused})")
refused = [reset_refused(NV_SLOT, {NV_SLOT: good_nv}, lact=False, karg="bugos.gpu=default"), reset_refused("all", {})]
check(refused == [(0, "DONE", [], True)] * 2,
      f"Nvidia reset of a card that has no values now (bugos.gpu=default, or nothing tuned): just done ({refused})")
refused = reset_refused(NV_SLOT, {NV_SLOT: good_nv, SLOT: {"power_cap": 280}})
(state / "state.json").write_text(json.dumps({"cards": {}}))
check(refused == (1, "", sorted([SLOT, NV_SLOT]), False),
      f"Nvidia reset that LACT refuses while it goes on for another card: not done, and Settings shows that ({refused})")

# The probe in the other cases.
state2 = TMP / "nv-state-escape"
CALLS.unlink(missing_ok=True)
(TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x bugos.gpu=default quiet\n")
r = run_nv(state2, "probe", NV_SLOT)
(TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x rhgb quiet\n")
c = nv_cards(state2)[0]
check(r.stdout.strip() == "UNAVAILABLE" and not calls() and not c.supported and not c.needs_probe
      and c.nvml.reason == "escape", "probe with bugos.gpu=default: lactd not started; not available for this boot")
(NV_BOOT / "sys" / "kernel" / "random" / "boot_id").write_text("boot-2\n")
check(nv_cards(state2)[0].needs_probe, "a failed read is tried again after the next start")
(NV_BOOT / "sys" / "kernel" / "random" / "boot_id").write_text("boot-1\n")
state3 = TMP / "nv-state-nonvml"
lactd = FakeLactdNvidia(TMP / "lactd.sock", {NV_IDENT: NO_NVML})
r = run_nv(state3, "probe", NV_SLOT)
c = nv_cards(state3)[0]
check(r.stdout.strip() == "UNAVAILABLE" and not c.supported and c.nvml.reason == "nvml"
      and "not available (nvml)" in (state3 / "journal").read_text(),
      "probe without NVML (libnvidia-ml.so.1 did not load): not available, said in the journal")
lactd.close()
r = run_nv(TMP / "nv-state-x", "probe", NV_SLOT, sysroot=nouveau_sys)
r2 = run_nv(TMP / "nv-state-x", "probe", "../../etc")
r3 = run_nv(TMP / "nv-state-x", "probe", SLOT, sysroot=tuned_sys)
check(r.returncode == 2 and r2.returncode == 64 and r3.returncode == 2,
      "probe: nouveau or an AMD card: exit 2; junk: usage")
c = nv_cards(TMP / "nv-state-x", nouveau_sys)[0]
check(not c.supported and not c.needs_probe and not c.tunable, "nouveau: not tuned and never probed")

# Hybrid laptops: only the discrete Nvidia card.
found = nv_cards(state, hybrid_sys)
check([x.vendor for x in found] == ["intel", "nvidia"] and gpu.default_slot(found) == NV_SLOT
      and not found[0].supported, "hybrid laptop (Intel + Nvidia): the page opens on the Nvidia card")
found = nv_cards(state, amd_hybrid)
check(found[0].vendor == "amd" and found[0].beside_nvidia and not found[0].supported and not found[0].tunable
      and not found[0].needs_overdrive and gpu.default_slot(found) == NV_SLOT,
      "AMD graphics next to an Nvidia card on the nvidia driver: only the Nvidia card is tuned, no unlock row")
check(gpu.validate(found[0], {"power_cap": 250}) == ["card"], "...and the helper refuses the AMD card there")

# Help: the report has the raw limits; a missing NVML is a short notice.
os.environ.update(BUGOS_GPU_STATE=str(state), BUGOS_PROC=str(NV_BOOT), BUGOS_SYS=str(nv_sys))
report = "\n".join(gpu.report_lines())
check("nvml 0000:01:00.0: driver 580.95.05, power 100-200 W (default 200)" in report,
      f"help report: the Nvidia card's NVML limits ({report})")
# Troubleshoot's checks live in bugos_troubleshoot (bugos-help opens Settings > Troubleshoot).
import bugos_troubleshoot as bh  # noqa: E402

_t = bh.t
bh.t = lambda nl, en: en
u1 = bh.controle_videokaart()
os.environ["BUGOS_GPU_STATE"] = str(state3)
u2 = bh.controle_videokaart()
bh.t = _t
check(u1.stand == bh.OK and u1.tekst == "Default settings" and u2.stand == bh.LET_OP
      and u2.tekst == "Tuning isn't available: the Nvidia management library didn't load" and u2.repareer is None,
      f"Troubleshoot: an Nvidia card with NVML is fine; without NVML a short notice ({u1.tekst} | {u2.tekst})")
for key in ("BUGOS_GPU_STATE", "BUGOS_PROC"):
    os.environ.pop(key)

# build.sh: the Nvidia image must have NVML for LACT.
nv_block = build[build.index("rpm -q lact-headless"):build.index("io.github.ilya_zlobintsev.LACT.desktop")]
check('if [ "$BUGOS_VARIANT" = nvidia ]; then' in nv_block
      and "rpm -q --whatprovides 'libnvidia-ml.so.1()(64bit)'" in nv_block and "exit 1" in nv_block,
      "build.sh: the Nvidia image stops the build when libnvidia-ml.so.1 (NVML) is missing")

# ============================================================================================ the page ===
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QObject, QThreadPool, QTimer, Signal  # noqa: E402
import shiboken6  # noqa: E402
from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

import bugos_settings_gpu as sg  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
check("graphics-card" in {k.sleutel for k in mod.PAGINAS} and [k.__name__ for k in mod.GROEP_VAN["graphics-card"].paginas]
      == ["AppsPagina", "ProgrammasPagina", "WindowsAppsPage", "SpelenPagina", "ConsoleModePage", "CapturesPage",
         "GraphicsCardPage"] and sg.GraphicsCardPage.icoon == "videokaart",
      "Settings: 'graphics-card' is a page, last in Apps and gaming")
window = mod.Instellingen("start")
window.resize(1100, 1000)
window.show()


def settle() -> None:
    for _ in range(5):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


home = window.paginas["start"]
for words in ("undervolt", "fan curve", "fsr", "power limit"):
    home.zoek(words)
    found = [w.titel.text() for w in home.zoek_kaart.findChildren(mod.Rij)]
    check("Graphics card" in found, f"Settings search: '{words}' finds Graphics card ({found})")
home.zoek("")
window.ga_naar("graphics-card")
settle()
page = window.paginas["graphics-card"]
check(page.card_row.titel.text() == "AMD Radeon RX 9070 XT" and page.card_row.uitleg.text() == "amdgpu · 16 GB"
      and page.power_row.isVisibleTo(page) and page.power_row.uitleg.text() == "304 W, default 304 W"
      and page.power.getal.text() == "100%"
      and not page.fan_row.isVisibleTo(page) and not page.apply_button.isEnabled(),
      "page (preview, no overdrive): the card, '100%' with '304 W, default 304 W', no fan row, "
      "Apply off until something changes")
page.power.balk.setValue(274)
check(page.power.getal.text() == "90%" and page.power_row.uitleg.text() == "274 W, default 304 W"
      and page.apply_button.isEnabled(),
      f"page: moving the power limit shows the percentage and the watts ({page.power.getal.text()}, "
      f"{page.power_row.uitleg.text()})")
page.power.balk.setValue(304)
texts = " ".join(w.text() for w in page.findChildren(sg.QWidget) if hasattr(w, "text") and callable(w.text)
                 and isinstance(w.text(), str))
check(not any(x in texts for x in ("°C ·", " W ·", "pp_od", "0x", "1002:")),
      "page: no live numbers or driver jargon in the header (G4)")
closed_icon = page.advanced_row.pijl.pixmap().toImage()
check(page.advanced_row.property("uitgeklapt") is False and not QAccessible.queryAccessibleInterface(
      page.advanced_row).state().expanded, "page: Advanced is a collapsed expander at first")
page.toggle_advanced()
access = QAccessible.queryAccessibleInterface(page.advanced_row).state()
check(page.advanced_row.property("uitgeklapt") is True and access.expandable and access.expanded
      and page.advanced_row.pijl.pixmap().toImage() != closed_icon,
      "page: Advanced expands in place: the chevron turns down and a screen reader hears 'expanded'")
check(page.unlock_row.isVisibleTo(page) and page.unlock_row.uitleg.text()
      == "Unlocks the fan curve, clock and voltage. Restart required." and not page.clock_row.isVisibleTo(page),
      "page: Advanced without overdrive: only 'Advanced tuning' with 'Turn on…'")
asked: list = []
real_vraag = sg.vraag_ja
sg.vraag_ja = lambda _p, title, text, yes, **kw: (asked.append((title, text, yes)), True)[1]
page.ask_unlock()
settle()
check(asked and asked[-1] == ("Turn on advanced tuning?", "Changing clocks and voltage can make the computer unstable. "
                              "BugOS resets them if the computer does not shut down properly.",
                              "Turn on and restart later")
      and page.melding.tekst.text() == "Advanced tuning turns on after a restart."
      and page.melding.knop.text() == "Restart now" and page.lock_row.uitleg.text() == "Turns on after a restart.",
      f"page: Turn on… asks first, then 'turns on after a restart' with Restart now ({page.melding.tekst.text()})")
bi._VB.pop("gpu_overdrive_requested", None)

# The real helper behind the page: fake lactd, real sysfs fake, the dialog answered by the test.
lactd = FakeLactdWrites(TMP / "lactd.sock", IDENT)
for key, value in helper_env(TMP / "state-page").items():
    if key != "PATH":
        os.environ[key] = value
os.environ["BUGOS_GPU_CONFIRM_SECONDS"] = "10"
sg.GraphicsCardPage.HELPER = [sys.executable, str(HELPER)]
answers: list[bool] = []


class FakeKeep(QObject):
    """Answers "Keep these settings?" from the list, right after it opens (as the page uses it: open(), finished)."""
    finished = Signal(int)

    def __init__(self, _parent, seconds: int = 15):
        super().__init__()
        self.timer = QTimer()

    def open(self):
        answer = QDialog.DialogCode.Accepted if answers.pop(0) else QDialog.DialogCode.Rejected
        QTimer.singleShot(50, lambda: self.finished.emit(answer))

    def reject(self):
        self.finished.emit(QDialog.DialogCode.Rejected)


real_keep = sg.KeepDialog
sg.KeepDialog = FakeKeep
with Real():
    page.ververs()
    settle()
    check(page.fan_row.isVisibleTo(page) and page.zero_rpm_row.isVisibleTo(page) and page.clock_row.isVisibleTo(page)
          and page.clock_row.titel.text() == "GPU clock offset" and page.voltage_row.isVisibleTo(page)
          and page.lock_row.uitleg.text() == "On.", "page (real, overdrive on): fan, zero RPM, clock and voltage rows")
    page.power.balk.setValue(280)
    page.fan_mode.gekozen.emit("custom")
    page.fan_mode.zet("custom")
    settle()
    check(page.apply_button.isEnabled() and page.curve_box.isVisibleTo(page) and page.live.isActive()
          and page.fan_now.text() == "Now: 61 °C · 1 200 RPM",
          f"page: a change enables Apply; Custom curve shows the curve and one 'Now' line ({page.fan_now.text()})")
    answers.append(True)
    page.apply()
    deadline = time.monotonic() + 30
    while page.proc is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    settle()
    saved = json.loads((TMP / "state-page" / "state.json").read_text())["cards"].get(SLOT, {})
    check(saved.get("power_cap") == 280 and saved.get("fan_curve") == [list(p) for p in gpu.DEFAULT_CURVE]
          and lactd.commands()[-1] == "confirm_pending_config:confirm" and not page.apply_button.isEnabled()
          and page.reset_button.isEnabled(), f"page: Apply -> Keep changes -> kept and saved ({saved} {lactd.commands()})")
    page.power.balk.setValue(250)
    settle()
    answers.append(False)
    page.apply()
    deadline = time.monotonic() + 30
    while page.proc is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    settle()
    check("confirm_pending_config:revert" in lactd.commands()[-2:] and page.melding.tekst.text() == "Reverted."
          and json.loads((TMP / "state-page" / "state.json").read_text())["cards"][SLOT]["power_cap"] == 280
          and page.power.value() == 280, "page: Revert -> LACT reverts, 'Reverted.', the page shows the kept values")
    (TMP / "state-page" / "reset-notice").write_text("x\n")
    page.ververs()
    settle()
    check(page.melding.tekst.text() == "Graphics card settings reset. The computer did not shut down properly.",
          "page: after a guard reset the page says so")
    tuned_before = (TMP / "state-page" / "state.json").read_text()
    (TMP / "state-page" / "state.json").write_text(json.dumps({"cards": {}}))   # as the guard leaves it
    page.ververs()
    settle()
    check(page.saved == {} and page.reset_button.isEnabled() and not page.apply_button.isEnabled()
          and page.melding.isVisibleTo(page), "page: after a guard reset Reset is on, also with nothing tuned")
    page.ask_reset()
    deadline = time.monotonic() + 30
    while (TMP / "state-page" / "reset-notice").exists() and time.monotonic() < deadline:
        settle()
        time.sleep(0.05)
    settle()
    check(not (TMP / "state-page" / "reset-notice").exists() and not page.melding.isVisibleTo(page)
          and not page.reset_button.isEnabled(), "page: Reset clears the notice; the banner goes and Reset turns off")
    (TMP / "state-page" / "state.json").write_text(tuned_before)
    page.ververs()
    settle()
    page.after_reset(4)
    settle()
    check(page.melding.isVisibleTo(page) and page.melding.tekst.text() == "The graphics card resets after a restart."
          and page.melding.knop.text() == "Restart now",
          f"page: a reset that LACT did not do is only there after a restart ({page.melding.tekst.text()!r})")
    page.melding.hide()

    # The helper reverts by itself while "Keep these settings?" is still open (its 15 s start first): the question
    # closes with it, nothing touches the finished process, and the page says Reverted.
    sg.KeepDialog = real_keep
    os.environ["BUGOS_GPU_CONFIRM_SECONDS"] = "1"
    slot_errors: list = []
    real_hook = sys.excepthook
    sys.excepthook = lambda *a: slot_errors.append(a[1])
    page.power.balk.setValue(260)
    settle()
    page.apply()
    deadline = time.monotonic() + 30
    while page.keep_dialog is None and page.proc is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    dialog = page.keep_dialog
    opened = dialog is not None and dialog.isVisible()
    while page.proc is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    settle()
    sys.excepthook = real_hook
    check(opened and not (shiboken6.isValid(dialog) and dialog.isVisible()) and page.keep_dialog is None and not slot_errors
          and page.melding.tekst.text() == "Reverted." and "confirm_pending_config:revert" in lactd.commands()[-2:]
          and json.loads((TMP / "state-page" / "state.json").read_text())["cards"][SLOT]["power_cap"] == 280,
          f"page: the helper reverts first: the question closes, 'Reverted.', no error ({slot_errors})")
    os.environ["BUGOS_GPU_CONFIRM_SECONDS"] = "10"
    sg.KeepDialog = FakeKeep
    (TMP / "state-page" / "reset-notice").unlink(missing_ok=True)
    os.environ["BUGOS_SYS"] = str(intel)
    page.card = None
    page.ververs()
    settle()
    texts = " ".join(w.text() for w in page.findChildren(sg.QWidget) if hasattr(w, "text") and callable(w.text)
                     and isinstance(w.text(), str) and w.isVisibleTo(page))
    check(not page.tuning_card.isVisibleTo(page) and not page.tuning_title.isVisibleTo(page)
          and not page.power_row.isVisibleTo(page) and not page.buttons.isVisibleTo(page)
          and not page.upscaling_card.isVisibleTo(page) and "available" not in texts,
          "page: Intel: no Performance tuning section at all (no 'not available' line), only the card")
    check(page.beta_label is not None and page.beta_label.text() == "Beta" and page.beta_label.isVisibleTo(page),
          "page: 'Beta' next to the Graphics card title (BETA_PAGES)")

    # Nvidia: the page asks the helper for the limits once (no password: polkit org.bugos.gpu.probe), then shows the
    # Nvidia App's Performance set.
    lactd.close()
    lactd = FakeLactdNvidia(TMP / "lactd.sock", {NV_IDENT: RTX4070})
    fake("nvidia-smi", 'echo "54, 35"')
    os.environ.update(BUGOS_GPU_STATE=str(TMP / "nv-page"), BUGOS_PROC=str(NV_BOOT), BUGOS_SYS=str(nv_sys))
    page.card, page.advanced_open = None, False
    page.ververs()
    settle()
    check(page.probed == {NV_SLOT} and "device_clocks_info" in lactd.commands()
          and (TMP / "nv-page" / "nvml.json").exists(), "page (Nvidia): opening it reads the card's limits once")
    check(page.card_row.titel.text() == "NVIDIA GeForce RTX 4070" and page.card_row.uitleg.text() == "nvidia · 12 GB"
          and page.power_row.isVisibleTo(page) and page.power_row.uitleg.text() == "200 W, default 200 W"
          and page.power.value() == 200 and page.power.getal.text() == "100%" and page.fan_row.isVisibleTo(page) and not page.zero_rpm_row.isVisibleTo(page)
          and page.tuning_card.isVisibleTo(page) and page.buttons.isVisibleTo(page),
          f"page (Nvidia): the card, '100%' with '200 W, default 200 W', the fan row, no zero RPM "
          f"({page.card_row.uitleg.text()})")
    check(page.advanced_row.isVisibleTo(page) and page.advanced_row.uitleg.text() == "GPU and memory clock"
          and not page.clock_row.isVisibleTo(page), "page (Nvidia): Advanced, collapsed: 'GPU and memory clock'")
    page.toggle_advanced()
    check(page.clock_row.isVisibleTo(page) and page.clock_row.titel.text() == "GPU clock offset"
          and page.mclk_row.isVisibleTo(page) and page.mclk_row.titel.text() == "Memory clock offset"
          and (page.clock.balk.minimum(), page.clock.balk.maximum()) == (-1000, 1000)
          and (page.mclk.balk.minimum(), page.mclk.balk.maximum()) == (-2000, 6000)
          and not page.voltage_row.isVisibleTo(page) and not page.unlock_row.isVisibleTo(page)
          and not page.lock_row.isVisibleTo(page),
          "page (Nvidia): Advanced holds the GPU and memory clock offsets; no voltage, no 'Advanced tuning' unlock")
    page.fan_mode.gekozen.emit("custom")
    page.fan_mode.zet("custom")
    settle()
    check(page.curve_box.isVisibleTo(page) and page.fan_now.text() == "Now: 54 °C · 35 %"
          and page.curve.points == [(40, 31), (55, 40), (65, 55), (75, 75), (85, 100)]
          and page.curve.speed_range == (31, 100),
          f"page (Nvidia): Custom curve, kept above NVML's minimum; 'Now' from nvidia-smi ({page.fan_now.text()})")
    # nvidia-smi can take a second (no persistence mode): the 2 s 'Now' tick never waits for it on the GUI thread.
    fake("nvidia-smi", f'echo smi >>"{TMP / "smi-calls"}"; sleep 1; echo "60, 40"')
    began = time.monotonic()
    page.show_fan_now()
    page.show_fan_now()          # the next tick while the first is still reading: no second nvidia-smi
    took = time.monotonic() - began
    check(took < 0.3 and page.fan_now.text() == "Now: 54 °C · 35 %",
          f"page (Nvidia): the 'Now' tick returns at once while nvidia-smi runs ({took:.2f} s)")
    settle()
    check(page.fan_now.text() == "Now: 60 °C · 40 %" and (TMP / "smi-calls").read_text().count("smi") == 1,
          f"page (Nvidia): the reading arrives later, one nvidia-smi at a time ({page.fan_now.text()})")
    fake("nvidia-smi", 'echo "54, 35"')
    page.power.balk.setValue(180)
    page.clock.balk.setValue(150)
    page.mclk.balk.setValue(1000)
    settle()
    answers.append(True)
    page.apply()
    deadline = time.monotonic() + 30
    while page.proc is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    settle()
    saved = json.loads((TMP / "nv-page" / "state.json").read_text())["cards"].get(NV_SLOT, {})
    check(saved == {"power_cap": 180, "fan_curve": [[40, 31], [55, 40], [65, 55], [75, 75], [85, 100]],
                    "clock_offset": 150, "mem_clock_offset": 1000}
          and lactd.commands()[-1] == "confirm_pending_config:confirm" and not page.apply_button.isEnabled(),
          f"page (Nvidia): Apply -> Keep changes -> power, curve and both offsets kept ({saved})")
    asked_before = lactd.commands().count("device_clocks_info")
    page.ververs()
    settle()
    check(lactd.commands().count("device_clocks_info") == asked_before and page.mclk.value() == 1000
          and page.clock.value() == 150, "page (Nvidia): the kept limits are used again; the saved offsets show")

    # A cancelled or failed read: asked once per visit, then "not available".
    counter = TMP / "probe-count"
    fake("probe-cancelled", f'echo x >>"{counter}"\nexit 126')
    sg.GraphicsCardPage.HELPER = [str(BIN / "probe-cancelled")]
    os.environ["BUGOS_GPU_STATE"] = str(TMP / "nv-page-empty")
    page.probed = set()
    page.card = None
    page.ververs()
    settle()
    page.ververs()
    settle()
    check(len(counter.read_text().splitlines()) == 1 and not page.tuning_card.isVisibleTo(page)
          and not page.power_row.isVisibleTo(page) and not page.buttons.isVisibleTo(page),
          "page (Nvidia): a cancelled read is asked once per visit; then no tuning section")
    os.environ["BUGOS_SYS"] = str(nouveau_sys)
    page.card = None
    page.ververs()
    settle()
    check(len(counter.read_text().splitlines()) == 1 and not page.tuning_card.isVisibleTo(page)
          and page.card_row.uitleg.text() == "nouveau",
          "page (nouveau): no tuning section, nothing asked")

    # A hybrid laptop: Intel graphics and an RTX 4070 Laptop GPU; the page opens on the Nvidia card.
    sg.GraphicsCardPage.HELPER = [sys.executable, str(HELPER)]
    lactd.close()
    lactd = FakeLactdNvidia(TMP / "lactd.sock", {"10DE:2820-1043:1A83-" + NV_SLOT: LAPTOP})
    os.environ.update(BUGOS_GPU_STATE=str(TMP / "nv-page-laptop"), BUGOS_SYS=str(hybrid_sys))
    page.probed = set()
    page.card, page.advanced_open = None, False
    page.ververs()
    settle()
    check(page.chooser is not None and page.chooser_box.isVisibleTo(page) and page.card is not None
          and page.card.slot == NV_SLOT and not page.power_row.isVisibleTo(page) and not page.fan_row.isVisibleTo(page)
          and page.advanced_row.isVisibleTo(page) and page.tuning_card.isVisibleTo(page),
          "page (hybrid laptop): opens on the Nvidia card; no power or fan rows (NVML has none), offsets stay")
    page.show_card("0000:00:02.0")
    check(not page.tuning_card.isVisibleTo(page) and not page.advanced_row.isVisibleTo(page),
          "page (hybrid laptop): the Intel graphics: no tuning section")

    # B358: only what somebody changed is sent, whatever the other sliders show. For every card and every value.
    odd = fake_sys("odd-limits", "0xfff7ffff")   # a card whose own values are above what it allows
    fake_card(odd, 0, AMD, "0x73bf", "amdgpu", gc=(10, 3, 0), power=(213, 290, 304, 304), pwm=True,
              od=OD_RDNA2.replace("4000Mhz", "2600Mhz").replace("1075Mhz", "990Mhz"))
    rdna1 = fake_sys("rdna1", "0xfff7ffff")
    fake_card(rdna1, 0, AMD, "0x731f", "amdgpu", gc=(10, 1, 10), od=OD_RDNA1, pwm=True, power=(90, 240, 200, 200),
              vram_gb=8)
    rdna3 = fake_sys("rdna3", "0xfff7ffff")
    fake_card(rdna3, 0, AMD, "0x73bf", "amdgpu", gc=(11, 0, 0), od=OD_RDNA3, fan_curve=FAN_CURVE, zero_rpm=ZERO_RPM)
    rdna4 = fake_sys("rdna4", "0xfff7ffff")
    fake_card(rdna4, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), od=OD_RDNA4, fan_curve=FAN_CURVE, zero_rpm=ZERO_RPM)
    controls = {"power_cap": lambda n: page.power.balk.setValue(page.power.value() + n),
                "fan_curve": lambda n: page.fan_mode.knoppen["custom" if n < 0 else "auto"].click(),
                "zero_rpm": lambda _n: page.zero_rpm.click(),
                "clock_offset": lambda n: page.clock.balk.setValue(page.clock.value() + n),
                "max_core_clock": lambda n: page.clock.balk.setValue(page.clock.value() + n),
                "voltage_offset": lambda n: page.voltage.balk.setValue(page.voltage.value() + n),
                "mem_clock_offset": lambda n: page.mclk.balk.setValue(page.mclk.value() + n),
                "max_memory_clock": lambda n: page.mclk.balk.setValue(page.mclk.value() + n)}

    def open_card(root: Path, state: Path) -> None:
        os.environ.update(BUGOS_GPU_STATE=str(state), BUGOS_SYS=str(root))
        page.card, page.cards, page.probed = None, [], set()
        page.ververs()
        settle()

    lactd.close()
    lactd = FakeLactdNvidia(TMP / "lactd.sock", {NV_IDENT: RTX4070})
    for what, root in (("RDNA 1", rdna1), ("RDNA 2", rdna2), ("RDNA 3", rdna3), ("RDNA 4", rdna4),
                       ("Nvidia", nv_sys), ("a card with odd limits", odd)):
        open_card(root, TMP / ("only-changed-" + root.name))
        allowed = [*gpu.ranges(page.card), *(["fan_curve"] if page.card.fan else []),
                   *(["zero_rpm"] if page.card.zero_rpm is not None else [])]
        first, wrong = (page.current_values(), page.apply_button.isEnabled()), {}
        for key in allowed:
            controls[key](-10)
            settle()
            if list(page.current_values()) != [key] or not page.apply_button.isEnabled():
                wrong[key] = page.current_values()
            controls[key](10)
            settle()
            if page.current_values() != {} or page.apply_button.isEnabled():
                wrong[key + ", changed back"] = page.current_values()
        check(first == ({}, False) and wrong == {} and len(allowed) >= 3,
              f"page ({what}): nothing to apply at first, then only the value that was changed: {', '.join(allowed)} "
              f"({first} {wrong})")
    open_card(rdna1, TMP / "only-changed-rdna1")
    check(page.mclk.value() == 875, f"page (RDNA 1): Max memory clock is the card's 875 MHz ({page.mclk.value()})")
    kept = {"power_cap": 250, "voltage_offset": -51, "max_memory_clock": 2600}
    card_reports(rdna4, kept)
    (TMP / "only-changed-kept").mkdir()
    (TMP / "only-changed-kept" / "state.json").write_text(json.dumps({"cards": {SLOT: kept}}))
    open_card(rdna4, TMP / "only-changed-kept")
    first = (page.current_values(), page.apply_button.isEnabled())
    controls["clock_offset"](-100)
    check(first == (kept, False) and page.current_values() == {**kept, "clock_offset": -100},
          f"page: with values that are kept, a change comes on top of those ({first} {page.current_values()})")
    controls["voltage_offset"](51)
    check(page.current_values() == {"power_cap": 250, "max_memory_clock": 2600, "clock_offset": -100},
          f"page: a value back at the driver's own is no longer sent ({page.current_values()})")

    # B360: Advanced tuning says what the kernel's own switch says, waits for a restart only until that restart, and is
    # not there where it unlocks nothing.
    od_proc = TMP / "od-proc"
    (od_proc / "sys" / "kernel" / "random").mkdir(parents=True)
    os.environ["BUGOS_PROC"] = str(od_proc)
    os.environ["BUGOS_SETTINGS_LOG"] = str(TMP / "settings-log")
    (TMP / "kargs").write_text("root=UUID=x quiet\n")
    TURN_ON = "Unlocks the fan curve, clock and voltage. Restart required. [Turn on…]"

    def restart(n: int) -> None:
        (od_proc / "sys" / "kernel" / "random" / "boot_id").write_text(f"start-{n}\n")

    def advanced_tuning() -> str:
        """The Advanced tuning row: its text and its button, '' when it is not there."""
        for row, button in ((page.unlock_row, page.unlock_button), (page.lock_row, page.lock_button)):
            if row.isVisibleTo(page):
                return row.uitleg.text() + (f" [{button.text()}]" if button.isVisibleTo(page) else "")
        return ""

    def seen_rows() -> list[str]:
        names = ("power_row", "fan_row", "zero_rpm_row", "advanced_row", "clock_row", "voltage_row", "mclk_row",
                 "unlock_row", "lock_row")
        return [n.removesuffix("_row") for n in names if getattr(page, n).isVisibleTo(page)]

    restart(1)
    page.advanced_open = True
    open_card(inside["phoenix", "off"], TMP / "od-phoenix")
    log_text = (TMP / "settings-log").read_text() if (TMP / "settings-log").exists() else ""
    check(seen_rows() == ["advanced", "clock"] and page.clock_row.titel.text() == "Max GPU clock"
          and "Graphics card > Advanced tuning (0000:03:00.0) hidden: graphics inside the processor" in log_text,
          f"page (Ryzen 7040): its clock, and no Advanced tuning, which unlocks nothing there; why is in the journal "
          f"({seen_rows()} {advanced_tuning()!r} {log_text!r})")
    page.toggle_advanced()
    check(page.advanced_row.uitleg.text() == "Max GPU clock",
          f"page (Ryzen 7040): Advanced names the one thing behind it ({page.advanced_row.uitleg.text()!r})")
    page.toggle_advanced()
    open_card(inside["renoir", "off"], TMP / "od-renoir")
    check(not page.tuning_title.isVisibleTo(page) and not page.tuning_card.isVisibleTo(page)
          and not page.buttons.isVisibleTo(page) and seen_rows() == [],
          f"page (Ryzen 5000): nothing to tune, so no Performance tuning at all ({seen_rows()} {advanced_tuning()!r})")

    # A graphics card: off, asked for, on, asked off. After a restart the kernel says how it is, not what was asked.
    said, od_state = [], TMP / "od-card"
    open_card(plain, od_state)
    said.append(advanced_tuning())
    run_helper(od_state, "unlock", sysroot=plain, BUGOS_PROC=str(od_proc))
    open_card(plain, od_state)
    said.append(advanced_tuning())
    restart(2)
    open_card(plain, od_state)        # it did not come on: another version of the system was started
    said.append(advanced_tuning())
    open_card(rdna4, od_state)        # it did
    said.append(advanced_tuning())
    check(said == [TURN_ON, "Turns on after a restart. [Turn off…]", TURN_ON, "On. [Turn off…]"],
          f"page: Turn on… waits for one restart, and then the kernel says whether it is on ({said})")
    said = []
    run_helper(od_state, "lock", sysroot=rdna4, BUGOS_PROC=str(od_proc))
    open_card(rdna4, od_state)
    said.append(advanced_tuning())
    restart(3)
    open_card(rdna4, od_state)        # still on
    said.append(advanced_tuning())
    open_card(plain, od_state)        # off
    said.append(advanced_tuning())
    check(said == ["Turns off after a restart.", "On. [Turn off…]", TURN_ON],
          f"page: Turn off… waits for one restart too ({said})")

    # An earlier version could turn it on for graphics inside the processor: there has to be a way back, unless another
    # card uses it.
    said, od_state = [], TMP / "od-earlier"
    od_state.mkdir()
    (od_state / "state.json").write_text(json.dumps({"cards": {}, "overdrive_requested": True}))
    open_card(inside["renoir", "on"], od_state)
    said.append(advanced_tuning())
    run_helper(od_state, "lock", sysroot=inside["renoir", "on"], BUGOS_PROC=str(od_proc))
    open_card(inside["renoir", "on"], od_state)
    said.append(advanced_tuning())
    restart(4)
    open_card(inside["renoir", "off"], od_state)
    said.append(advanced_tuning())
    check(said == ["On. [Turn off…]", "Turns off after a restart.", ""] and not page.tuning_card.isVisibleTo(page),
          f"page (Ryzen 5000, turned on by an earlier version): Turn off… is there until it is off ({said})")
    both = fake_sys("processor-and-card", "0xfff7ffff")
    fake_card(both, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), od=OD_RDNA4, metrics=1)
    fake_card(both, 1, AMD, "0x15bf", "amdgpu", gc=(11, 0, 1), od=OD_PHOENIX, power=None, vram_gb=1, metrics=3)
    (od_state / "state.json").write_text(json.dumps({"cards": {}, "overdrive_requested": True}))
    open_card(both, od_state)
    said = [advanced_tuning()]
    page.show_card("0000:04:00.0")
    said.append(advanced_tuning())
    check(said == ["On. [Turn off…]", ""] and seen_rows() == ["advanced", "clock"],
          f"page (a Radeon card and a Ryzen with graphics): Advanced tuning is with the card that needs it ({said})")
    for key in ("BUGOS_PROC", "BUGOS_SETTINGS_LOG"):
        os.environ.pop(key, None)

    # B361: a card that sleeps when the page opens is woken once, and never by the page's own clock.
    page.advanced_open = True
    everything = ["power", "fan", "zero_rpm", "advanced", "clock", "voltage", "mclk", "lock"]
    kept = {"power_cap": 280, "fan_curve": [[40, 30], [55, 40], [65, 55], [75, 75], [85, 100]]}
    card_reports(laptop, kept)
    laptop_state = TMP / "page-asleep"
    laptop_state.mkdir()
    (laptop_state / "state.json").write_text(json.dumps({"cards": {SLOT: kept}}))
    before = times_woken()
    asleep.install()
    try:
        open_card(laptop, laptop_state)
        first = (seen_rows(), page.power.value(), page.apply_button.isEnabled(), page.current_values(), times_woken() - before)
        page.show_fan_now()
        page.live.timeout.emit()
        check(first == (everything, 280, False, kept, 1) and page.live.isActive() and times_woken() - before == 1,
              f"page (a sleeping card): woken once, all its rows are there and Apply is off ({first} {times_woken() - before})")
        os.environ["BUGOS_DEV"] = str(TMP / "dev-without-a-node")
        page.ververs()
        settle()
        again = (seen_rows(), page.power.value(), page.apply_button.isEnabled(), page.current_values())
        check(again == (everything, 280, False, kept),
              f"page (it does not wake up any more): the last values stay, and Apply is off ({again})")
        open_card(laptop, laptop_state)
        page.power.balk.setValue(page.power.value() - 10)
        never = (seen_rows(), page.apply_button.isEnabled(), page.current_values(), page.reset_button.isEnabled())
        check(never == (["advanced", "lock"], False, kept, True),
              f"page (it never woke up): no made-up values, Apply is off and nothing kept is dropped ({never})")
    finally:
        asleep.remove()
        os.environ["BUGOS_DEV"] = str(TMP / "dev")

    # B362: the page shows what the card has. When that is not what was kept, it says so in one line.
    curve = [[40, 60], [55, 70], [65, 80], [75, 90], [85, 100]]
    kept = {"power_cap": 250, "fan_curve": curve, "clock_offset": -100}
    nine = fake_sys("nine", "0xfff7ffff")
    fake_card(nine, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), od=OD_RDNA4, fan_curve=FAN_CURVE, zero_rpm=ZERO_RPM)
    nine_state = TMP / "page-in-use"
    lactd.close()
    lactd = FakeLactdWrites(TMP / "lactd.sock", IDENT, nine)
    run_helper(nine_state, "apply", SLOT, stdin=json.dumps(kept) + "\nkeep\n", sysroot=nine)

    def shown() -> dict:
        """What the page says about the tuning."""
        lines = [w.text() for w in [page.unused_line] if w.isVisibleTo(page)]
        lines += [x.plain for k, x in page.deps.lines.items() if k == "gpu-tuning-advanced" and x.isVisibleTo(page)]
        return {"power": page.power.value(), "fan": page.fan_mode_value(), "clock": page.clock.value(), "says": lines,
                "sends": page.current_values(), "apply": page.apply_button.isEnabled(),
                "reset": page.reset_button.isEnabled()}

    own = {"power": 304, "fan": "auto", "clock": 0, "says": [], "sends": {}, "apply": False, "reset": False}
    open_card(nine, nine_state)
    said = shown()
    check(said == {**own, "power": 250, "fan": "custom", "clock": -100, "sends": kept, "reset": True},
          f"page: the kept tuning, which the card has: no line about it ({said})")

    # Another card in the same slot, or the same kind of card from another maker, starts clean. LACT looks at it the same
    # way. Values that an earlier version of BugOS kept have no card with them.
    for what, device, gc, od, maker in (("another card", "0x73bf", (10, 3, 0), OD_RDNA2, ("0x1da2", "0xe439")),
                                        ("the same card from another maker", "0x7550", (12, 0, 1), OD_RDNA4,
                                         ("0x1849", "0x5333"))):
        other = fake_sys("other-" + device, "0xfff7ffff")
        fake_card(other, 0, AMD, device, "amdgpu", gc=gc, od=od, pwm=True, subsystem=maker)
        open_card(other, nine_state)
        said = shown()
        controls["power_cap"](-4)
        check(said == {**own, "clock": page.clock.value()} and page.current_values() == {"power_cap": 300},
              f"page: {what} in the same slot starts clean, and gets nothing of the old one's tuning ({said} "
              f"{page.current_values()})")
    earlier = TMP / "page-in-use-earlier"
    earlier.mkdir()
    (earlier / "state.json").write_text(json.dumps({"cards": {SLOT: kept}}))
    open_card(nine, earlier)
    check(shown()["sends"] == kept, f"page: values of an earlier version, without a card: still kept ({shown()})")

    # The card has something else: a start without tuning, or LACT did not set it.
    (TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x bugos.gpu=default quiet\n")
    lactd.set({})
    open_card(nine, nine_state)
    said = shown()
    controls["power_cap"](-4)
    check(said == {**own, "says": ["Your tuning is not in use: started with bugos.gpu=default."], "reset": True}
          and page.current_values() == {"power_cap": 300},
          f"page (started without tuning): the card's own values, one line that says why, and Apply only sends what you "
          f"change ({said} {page.current_values()})")
    (nine_state / "nvml.json").write_text((TMP / "nv-page" / "nvml.json").read_text())
    (TMP / "page-in-use-nvidia").mkdir()
    shutil.copy(nine_state / "nvml.json", TMP / "page-in-use-nvidia")
    (TMP / "page-in-use-nvidia" / "state.json").write_text(json.dumps({"cards": {NV_SLOT: {"power_cap": 180}}}))
    open_card(nv_sys, TMP / "page-in-use-nvidia")
    said = [shown()]
    (TMP / "cmdline").write_text("BOOT_IMAGE=/vmlinuz root=UUID=x rhgb quiet\n")
    page.ververs()
    settle()
    said.append(shown())
    check(said == [{**own, "power": 200, "says": ["Your tuning is not in use: started with bugos.gpu=default."],
                    "reset": True}, {**own, "power": 180, "sends": {"power_cap": 180}, "reset": True}],
          f"page (Nvidia): its driver does not say what it has, but a start without tuning is known ({said})")
    open_card(nine, nine_state)
    said = [shown()]
    card_reports(nine, {"power_cap": 250})
    page.ververs()
    settle()
    said.append(shown())
    check(said == [{**own, "says": ["Your tuning is not in use."], "reset": True},
                   {**own, "power": 250, "says": ["Part of your tuning is not in use."], "sends": {"power_cap": 250},
                    "reset": True}],
          f"page: the card has other values, or only some of yours: it says so ({said})")
    card_reports(rdna2, {"fan_curve": curve})     # an older card: LACT steers the fans, and the driver only says that it does
    old_state = TMP / "page-in-use-pwm"
    old_state.mkdir()
    (old_state / "state.json").write_text(json.dumps({"cards": {SLOT: {"fan_curve": curve}}}))
    open_card(rdna2, old_state)
    said = [(page.fan_mode_value(), shown()["says"])]
    (rdna2 / "devices" / "pci0000:00" / SLOT / "hwmon" / "hwmon3" / "pwm1_enable").write_text("2\n")
    page.ververs()
    settle()
    said.append((page.fan_mode_value(), shown()["says"]))
    old_off = fake_sys("old-off")           # Advanced tuning is off, but this card's fan curve does not need it
    fake_card(old_off, 0, AMD, "0x73bf", "amdgpu", gc=(10, 3, 0), pwm=True)
    open_card(old_off, old_state)
    said.append((page.fan_mode_value(), shown()["says"]))
    check(said == [("custom", []), ("auto", ["Your tuning is not in use."]), ("auto", ["Your tuning is not in use."])],
          f"page (RDNA 2): a fan curve is in use while the driver leaves the fans to LACT ({said})")

    # Advanced tuning was turned off: the fan curve and the clock need it, the power limit does not.
    off = fake_sys("nine-off")
    fake_card(off, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), power=(213, 334, 304, 250))
    open_card(off, nine_state)
    said = [shown()["says"], page.power.value(), page.reset_button.isEnabled()]
    card_reports(off, {"power_cap": 304})
    page.ververs()
    settle()
    said += [shown()["says"], page.power.value()]
    check(said == [["Part of your tuning is not in use: Advanced tuning is off."], 250, True,
                   ["Your tuning is not in use: Advanced tuning is off."], 304],
          f"page (Advanced tuning off again): it says what holds the rest of your tuning back ({said})")

    # B363: a lowered power limit holds a raised clock back, before Apply and after it. The driver only reports the clock
    # that is set now, so the card's own clock is remembered.
    def limited(power: int, clock: int, apply: bool) -> str:
        """The line on the clock row with these values."""
        page.power.balk.setValue(power)
        page.clock.balk.setValue(clock)
        if apply:
            answers.append(True)
            page.apply()
            deadline = time.monotonic() + 30
            while page.proc is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.02)
        settle()
        line = page.deps.lines["gpu-clock-power-limit"]
        return line.plain if line.isVisibleTo(page) else ""

    lactd.close()
    lactd = FakeLactdWrites(TMP / "lactd.sock", "1002:73BF-1DA2:E490-" + SLOT, rdna3)
    page.advanced_open = True
    open_card(rdna3, TMP / "page-own-clock")
    own = page.clock.value()
    said = [limited(250, own + 300, False), limited(250, own + 300, True), limited(240, own + 300, True)]
    open_card(rdna3, TMP / "page-own-clock")
    said.append(limited(240, own + 300, False))
    check(said == ["Power limit is at 82%: the card may not reach this clock."] * 2
          + ["Power limit is at 79%: the card may not reach this clock."] * 2 and page.saved.get("max_core_clock") == own + 300,
          f"page (RDNA 3): the clock row names the power limit before Apply, after it, and the next time ({said})")
    said = [limited(240, own - 100, False), limited(240, own - 100, True), limited(240, own, False)]
    check(said == ["", "", ""] and page.saved.get("max_core_clock") == own - 100,
          f"page (RDNA 3): a clock that is not above the card's own is not held back ({said})")
    earlier = json.loads((TMP / "page-own-clock" / "state.json").read_text())
    own_kept = earlier.pop("own_clock", None)
    (TMP / "page-own-clock" / "state.json").write_text(json.dumps(earlier))      # as an earlier version left it
    open_card(rdna3, TMP / "page-own-clock")
    limited(240, own - 100, True)
    after = json.loads((TMP / "page-own-clock" / "state.json").read_text())
    check(own_kept == {SLOT: own} and after["cards"][SLOT]["max_core_clock"] == own - 100 and after["own_clock"] == {},
          f"state.json has the card's own clock, never a clock that somebody set ({own_kept} {after})")
sg.KeepDialog = real_keep
sg.vraag_ja = real_vraag
lactd.close()

# The real "Keep these settings?" dialog: counts down and reverts by itself.
d = sg.KeepDialog(None, seconds=2)
check(d.windowTitle() == "Keep these settings?" and d.count.text() == "Reverting in 2 seconds."
      and d.keep.text() == "Keep changes" and d.revert.text() == "Revert" and d.revert.isDefault(),
      "dialog: 'Keep these settings?', 'Reverting in 2 seconds.', Revert is the default for Enter")
d.open()
deadline = time.monotonic() + 5
while d.isVisible() and time.monotonic() < deadline:
    app.processEvents()
    time.sleep(0.05)
check(not d.isVisible() and d.result() == QDialog.DialogCode.Rejected, "dialog: no answer -> it closes as Revert")
d1 = sg.KeepDialog(None, seconds=1)
check(d1.count.text() == "Reverting in 1 second.", f"dialog: 'Reverting in 1 second.' ({d1.count.text()})")

shutil.rmtree(TMP, ignore_errors=True)
print(f"{failures} failure(s).")
sys.exit(1 if failures else 0)
