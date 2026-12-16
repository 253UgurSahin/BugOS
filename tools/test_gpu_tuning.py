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

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_gpu_tuning.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import stat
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
                             "8086  Intel Corporation\n\t56a0  DG2 [Arc A770]\n")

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
# The formats of amdgpu's pp_od_clk_voltage per generation (smu_v11_0 navi21, smu_v13_0_0 navi31, smu_v14_0_2 navi48)
# and of gpu_od/fan_ctrl (docs.kernel.org/gpu/amdgpu/thermal.html).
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

od2, od3, od4 = gpu.parse_od(OD_RDNA2), gpu.parse_od(OD_RDNA3), gpu.parse_od(OD_RDNA4)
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


# ======================================================================================= fake /sys ===

def fake_card(root: Path, i: int, vendor: str, device: str, driver: str, *, gc=None, od: str = "",
              fan_curve: str = "", zero_rpm: str = "", power=(213, 334, 304, 304), pwm: bool = False,
              vram_gb: int = 16) -> str:
    slot = f"0000:0{i + 3}:00.0"
    dev = root / "devices" / "pci0000:00" / slot
    dev.mkdir(parents=True)
    for name, value in (("class", "0x030000"), ("vendor", vendor), ("device", device),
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
    if fan_curve or zero_rpm:
        (dev / "gpu_od" / "fan_ctrl").mkdir(parents=True)
        if fan_curve:
            (dev / "gpu_od" / "fan_ctrl" / "fan_curve").write_text(fan_curve)
        if zero_rpm:
            (dev / "gpu_od" / "fan_ctrl" / "fan_zero_rpm_enable").write_text(zero_rpm)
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


def fake_sys(name: str, mask: str = "0xfff7bfff") -> Path:
    root = TMP / name
    (root / "module" / "amdgpu" / "parameters").mkdir(parents=True)
    (root / "module" / "amdgpu" / "parameters" / "ppfeaturemask").write_text(mask + "\n")
    return root


AMD, INTEL = "0x1002", "0x8086"
plain = fake_sys("rdna4-plain")
SLOT = fake_card(plain, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1))
tuned_sys = fake_sys("rdna4-od", "0xfff7ffff")
fake_card(tuned_sys, 0, AMD, "0x7550", "amdgpu", gc=(12, 0, 1), od=OD_RDNA4, fan_curve=FAN_CURVE, zero_rpm=ZERO_RPM)
rdna2 = fake_sys("rdna2")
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
c2 = cards_on(rdna2)[0]
check(c2.fan == "pwm" and "max_core_clock" in gpu.ranges(c2) and "clock_offset" not in gpu.ranges(c2)
      and "voltage_offset" not in gpu.ranges(c2), "RDNA 2: software fan curve (pwm1), max GPU clock (OD_SCLK)")
ci = cards_on(intel)[0]
check(not ci.supported and not ci.tunable and ci.power is None, "Intel: not supported, nothing read")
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
                data = {"list_devices": [{"id": f"10DE:2704-0000:0000-0000:09:00.0", "name": "other"},
                                         {"id": self.ident, "name": "Navi 48"}],
                        "get_gpu_config": {"fan_control_enabled": False, "performance_level": "auto"},
                        "set_gpu_config": 20}.get(req["command"])
                conn.sendall(json.dumps({"status": "ok", "data": data}).encode() + b"\n")
        srv.close()
        self.path.unlink(missing_ok=True)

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
                  f'[ "$*" = "enable --now lactd.service" ] && touch "{TMP}/lactd-started"\nexit 0')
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
journal = (state / "journal").read_text()
check(f"apply {SLOT} (1002:7550): power_cap 280W (range 213-334, default 304)" in journal
      and journal.rstrip().endswith("confirmed"), f"journal: the apply line and 'confirmed' ({journal!r})")
check(not any("lactd" in x for x in calls()), "lactd already answers: not started again")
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
      and lactd.commands()[-1] == "confirm_pending_config:revert" and not (state / "state.json").exists(),
      f"no 'keep' (EOF): REVERTED, LACT told to revert, nothing saved ({lactd.commands()})")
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
check(json.loads((state / "state.json").read_text())["cards"] == {} and "systemctl disable --now lactd.service" in calls()
      and (state / "etc-lact" / "config.yaml").read_text() == gpu.DEFAULT_LACT_CONFIG
      and not (state / "reset-notice").exists(), "reset: state cleared, the shipped LACT config back, lactd disabled")
check((hw / "power1_cap").read_text().strip() == "304000000"
      and (tuned_sys / "devices" / "pci0000:00" / SLOT / "pp_od_clk_voltage").read_text() == "c\n",
      "reset: the driver defaults written to sysfs too (power1_cap_default; 'r' then 'c' to the overdrive table)")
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

# ============================================================================== policy, units, config ===
policy = ROOT / "system_files" / "usr" / "share" / "polkit-1" / "actions" / "org.bugos.gpu.policy"
tree = ET.parse(policy)
actions = {a.get("id"): a for a in tree.getroot().iter("action")}
ann = {i: {x.get("key").rsplit(".", 1)[-1]: x.text for x in a.iter("annotate")} for i, a in actions.items()}
check(set(actions) == {"org.bugos.gpu.tune", "org.bugos.gpu.reset", "org.bugos.gpu.unlock", "org.bugos.gpu.lock"}
      and all(a["path"] == "/usr/libexec/bugos-gpu-root" for a in ann.values()),
      "policy: well-formed; tune, reset, unlock and lock all point at /usr/libexec/bugos-gpu-root")
check({a["argv1"] for a in ann.values()} == {"apply", "reset", "unlock", "lock"},
      "policy: each action names its first argument (exec.argv1); guard-boot/shutdown have none")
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
      == ["AppsPagina", "ProgrammasPagina", "SpelenPagina", "CapturesPage", "GraphicsCardPage"] and sg.GraphicsCardPage.icoon == "videokaart",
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
      and page.power_row.isVisibleTo(page) and page.power_row.uitleg.text() == "Default 304 W"
      and not page.fan_row.isVisibleTo(page) and not page.apply_button.isEnabled(),
      "page (preview, no overdrive): the card, 'Default 304 W', no fan row, Apply off until something changes")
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
lactd = FakeLactd(TMP / "lactd.sock", IDENT)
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
    check(lactd.commands()[-1] == "confirm_pending_config:revert" and page.melding.tekst.text() == "Reverted."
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
          and page.melding.tekst.text() == "Reverted." and lactd.commands()[-1] == "confirm_pending_config:revert"
          and json.loads((TMP / "state-page" / "state.json").read_text())["cards"][SLOT]["power_cap"] == 280,
          f"page: the helper reverts first: the question closes, 'Reverted.', no error ({slot_errors})")
    os.environ["BUGOS_GPU_CONFIRM_SECONDS"] = "10"
    sg.KeepDialog = FakeKeep
    (TMP / "state-page" / "reset-notice").unlink(missing_ok=True)
    os.environ["BUGOS_SYS"] = str(intel)
    page.card = None
    page.ververs()
    settle()
    check(page.unavailable_row.isVisibleTo(page) and page.unavailable_row.titel.text()
          == "Tuning isn't available for this graphics card." and not page.power_row.isVisibleTo(page)
          and not page.buttons.isVisibleTo(page) and not page.upscaling_card.isVisibleTo(page),
          "page: Intel: 'Tuning isn't available for this graphics card.' and nothing else")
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

print(f"{failures} failure(s).")
sys.exit(1 if failures else 0)
