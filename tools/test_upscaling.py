#!/usr/bin/env python3
"""Tests for Upscaling (Settings > Apps and gaming > Graphics card): bugos_upscaling and bugos_steam_env.

- Which cards get FSR 4 (amdgpu IP discovery GC 11/12, else the KFD topology, else the Navi 48/44 PCI ids) and which
  get the DLSS upgrade (Nvidia on the nvidia driver), on a fake /sys (BUGOS_SYS).
- The environment.d file (~/.config/environment.d/80-bugos-upscaling.conf): exactly PROTON_FSR4_UPGRADE=1 /
  PROTON_DLSS_UPGRADE=1, removed when off, the systemd user manager told, one journal line.
- bugos_steam_env: the Steam helpers moved out of bugos_hdr_games; restarting Steam for one setting keeps the other.
- The page offscreen: the row hides on RDNA 2 and shows on RDNA 4; the switch writes the file and offers Restart Steam.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_upscaling.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-upscaling-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_GPU_STATE=str(TMP / "gpu-state"),
                  BUGOS_PCI_IDS=str(TMP / "pci.ids"))
(TMP / "pci.ids").write_text("1002  Advanced Micro Devices, Inc. [AMD/ATI]\n\t7550  Navi 48 [Radeon RX 9070 XT]\n")

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


def fake_sys(name: str, cards: list[dict], kfd: list[dict] | None = None) -> Path:
    """A fake /sys: per card vendor, device, driver and optionally gc=(major, minor, revision)."""
    root = TMP / name
    (root / "class" / "drm").mkdir(parents=True)
    for i, card in enumerate(cards):
        slot = card.get("slot", f"0000:0{i + 3}:00.0")
        dev = root / "devices" / "pci0000:00" / slot
        dev.mkdir(parents=True)
        (dev / "class").write_text("0x030000\n")
        (dev / "vendor").write_text(card["vendor"] + "\n")
        (dev / "device").write_text(card["device"] + "\n")
        if card.get("driver"):
            drv = root / "bus" / "pci" / "drivers" / card["driver"]
            drv.mkdir(parents=True, exist_ok=True)
            (dev / "driver").symlink_to(drv)
        if card.get("gc"):
            gc = dev / "ip_discovery" / "die" / "0" / "GC" / "0"
            gc.mkdir(parents=True)
            for part, value in zip(("major", "minor", "revision"), card["gc"]):
                (gc / part).write_text(f"{value}\n")
        drm = root / "class" / "drm" / f"card{i}"
        drm.mkdir()
        (drm / "device").symlink_to(dev)
    for i, node in enumerate(kfd or []):
        n = root / "class" / "kfd" / "kfd" / "topology" / "nodes" / str(i)
        n.mkdir(parents=True)
        (n / "properties").write_text("".join(f"{k} {v}\n" for k, v in node.items()))
    return root


import bugos_config as bi  # noqa: E402
import bugos_hdr_games as hg  # noqa: E402
import bugos_steam_env as se  # noqa: E402
import bugos_upscaling as up  # noqa: E402


class Real:
    """Run a block as on a real computer (not Settings' preview)."""

    def __enter__(self):
        bi.VOORBEELD = False

    def __exit__(self, *_a):
        bi.VOORBEELD = True


def offers_on(root: Path) -> list[str]:
    os.environ["BUGOS_SYS"] = str(root)
    with Real():
        return up.offers()


AMD, NV, INTEL = "0x1002", "0x10de", "0x8086"
# ============================================================================================== gating ===
rdna4 = fake_sys("rdna4", [{"vendor": AMD, "device": "0x7550", "driver": "amdgpu", "gc": (12, 0, 1)}])
check(offers_on(rdna4) == ["fsr4"] and up.offer() is not None, "GC 12.0.1 (RDNA 4, the owner's RX 9070 XT): FSR 4")
check(up.gc_version(rdna4 / "devices" / "pci0000:00" / "0000:03:00.0") == (12, 0, 1),
      "IP discovery: GC version read from ip_discovery/die/0/GC/0")
check(offers_on(fake_sys("rdna3", [{"vendor": AMD, "device": "0x744c", "driver": "amdgpu", "gc": (11, 0, 0)}]))
      == ["fsr4"], "GC 11.0.0 (RDNA 3): FSR 4 (PROTON_FSR4_UPGRADE covers RDNA 3 now)")
check(offers_on(fake_sys("rdna2", [{"vendor": AMD, "device": "0x73bf", "driver": "amdgpu", "gc": (10, 3, 0)}])) == [],
      "GC 10.3.0 (RDNA 2): nothing offered")
check(offers_on(fake_sys("kfd", [{"vendor": AMD, "device": "0x7480", "driver": "amdgpu"}],
                         kfd=[{"gfx_target_version": 0, "location_id": 0},   # the CPU node
                              {"gfx_target_version": 120001, "location_id": 0x300, "domain": 0}])) == ["fsr4"],
      "no IP discovery: the KFD node of this slot (location_id 0x300 = 03:00.0) says gfx 12: FSR 4")
check(offers_on(fake_sys("kfd-other", [{"vendor": AMD, "device": "0x73bf", "driver": "amdgpu"}],
                         kfd=[{"gfx_target_version": 120001, "location_id": 0x900}])) == [],
      "a KFD node of another slot does not count")
check(offers_on(fake_sys("pciid", [{"vendor": AMD, "device": "0x7550", "driver": "amdgpu"}])) == ["fsr4"],
      "only the PCI id 0x7550 (Navi 48): FSR 4")
check(offers_on(fake_sys("radeon", [{"vendor": AMD, "device": "0x7550", "driver": ""}])) == [],
      "an AMD card without the amdgpu driver: nothing")
check(offers_on(fake_sys("intel", [{"vendor": INTEL, "device": "0x56a0", "driver": "i915"}])) == [],
      "Intel only: nothing")
check(offers_on(fake_sys("nvidia", [{"vendor": NV, "device": "0x2484", "driver": "nvidia"}])) == ["dlss"],
      "Nvidia on the nvidia driver: DLSS upgrade")
check(offers_on(fake_sys("nouveau", [{"vendor": NV, "device": "0x2484", "driver": "nouveau"}])) == [],
      "Nvidia on nouveau: nothing")
check(offers_on(fake_sys("hybrid", [{"vendor": AMD, "device": "0x15bf", "driver": "amdgpu", "gc": (11, 0, 3)},
                                    {"vendor": NV, "device": "0x2860", "driver": "nvidia"}])) == ["fsr4", "dlss"],
      "hybrid laptop (RDNA 3 APU + Nvidia): both rows")
check(offers_on(TMP / "nothing") == [], "no /sys/class/drm at all: nothing, no crash")

# ================================================================================================ file ===
os.environ["BUGOS_SYS"] = str(rdna4)
calls: list[tuple] = []
up.RUN = lambda *c, timeout=0: (calls.append(c), (0, ""))[1]
envfile = TMP / "config" / "environment.d" / "80-bugos-upscaling.conf"
with Real():
    check(up.env_file() == envfile and not up.is_on("fsr4"), "the file is ~/.config/environment.d/80-bugos-upscaling.conf")
    check(up.set_on("fsr4", True) and up.is_on("fsr4") and up.status("fsr4"), "FSR 4 on writes the file")
    lines = [x for x in envfile.read_text().splitlines() if x and not x.startswith("#")]
    check(lines == ["PROTON_FSR4_UPGRADE=1"], f"exactly PROTON_FSR4_UPGRADE=1, no indicator or RDNA3 variable ({lines})")
    check(("systemctl", "--user", "set-environment", "PROTON_FSR4_UPGRADE=1") in calls,
          "the systemd user manager is told (programs started from now on)")
    logged = [c for c in calls if c[:3] == ("logger", "-t", "bugos-settings")]
    check(len(logged) == 1 and logged[0][-1].startswith("upscaling: fsr4 on (card0 1002:7550 GC 12.0.1, file ")
          and str(envfile) in logged[0][-1], f"one journal line with the card and the file ({logged})")
    check(up.set_on("dlss", True) and up.is_on("fsr4") and up.is_on("dlss"), "a second variable keeps the first")
    check(up.set_on("fsr4", False) and not up.is_on("fsr4") and up.is_on("dlss") and envfile.exists()
          and ("systemctl", "--user", "unset-environment", "PROTON_FSR4_UPGRADE") in calls,
          "FSR 4 off: only its line goes, and the variable is unset")
    check(up.set_on("dlss", False) and not envfile.exists(), "both off: the file is removed")
    envfile.parent.rmdir()
    envfile.parent.write_text("not a directory")
    check(not up.set_on("fsr4", True) and not up.is_on("fsr4"), "the file cannot be written: False (the switch goes back)")
    envfile.parent.unlink()

# ========================================================================================= Steam (shared) ===
hdr_source = (PY / "bugos_hdr_games.py").read_text()
check("import bugos_steam_env" in hdr_source and "subprocess" not in hdr_source and "def _run(" not in hdr_source,
      "bugos_hdr_games uses bugos_steam_env (no second copy of the Steam helpers)")
with Real():
    hdr_file = TMP / "config" / "environment.d" / "80-bugos-hdr-games.conf"
    hg.RUN = up.RUN
    hg.set_on(True)
    up.set_on("fsr4", True)
    check(se.start_command({"PROTON_FSR4_UPGRADE": "0"}) == [
        "flatpak", "run", "--env=PROTON_ENABLE_WAYLAND=1", "--env=PROTON_FSR4_UPGRADE=0", "com.valvesoftware.Steam"],
        "Steam restart for FSR 4 off keeps HDR in games on (both BugOS files are read, the caller's value wins)")
    check("--env=PROTON_FSR4_UPGRADE=1" in hg.start_command(False) and "--env=PROTON_ENABLE_WAYLAND=0"
          in hg.start_command(False), "Steam restart for HDR keeps FSR 4 on")
    started: list[tuple] = []
    se.START = lambda *c: (started.append(c), True)[1]
    se.RUN = lambda *c, timeout=0: (0, "")       # Steam is not running
    import bugos_steam_setup as steam_setup
    real_user = steam_setup._systemd_user
    steam_setup._systemd_user = lambda: False
    check(up.restart_steam("fsr4", True) == "started" and started
          and "--env=PROTON_FSR4_UPGRADE=1" in started[-1], "Upscaling: Restart Steam starts it with the setting")
    steam_setup._systemd_user = real_user
    hg.set_on(False)
    up.set_on("fsr4", False)
    check(not hdr_file.exists() and se.bugos_steam_env() == {}, "nothing on: no BugOS variables for Steam")
check(se.read_env_file(TMP / "missing") == {} and se.STEAM_ENV_FILES == ("80-bugos-hdr-games.conf",
                                                                           "80-bugos-upscaling.conf"),
      "bugos_steam_env reads exactly the HDR and Upscaling files")

# ============================================================================================ the page ===
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
window = mod.Instellingen("start")
window.resize(1100, 900)


def settle() -> None:
    for _ in range(5):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


window.ga_naar("graphics-card")
settle()
page = window.paginas["graphics-card"]
with Real():
    os.environ["BUGOS_SYS"] = str(fake_sys("page-rdna2", [{"vendor": AMD, "device": "0x73bf", "driver": "amdgpu",
                                                            "gc": (10, 3, 0)}]))
    page.show_cards(page.load())
    check(not page.upscaling_card.isVisibleTo(page) and not page.upscaling_title.isVisibleTo(page),
          "page: RDNA 2: no Upscaling section (an OS does not advertise what the card cannot use)")
    os.environ["BUGOS_SYS"] = str(rdna4)
    page.show_cards(page.load())
    check(page.upscaling_card.isVisibleTo(page) and page.upscaling_rows["fsr4"].isVisibleTo(page)
          and not page.upscaling_rows["dlss"].isVisibleTo(page) and not page.upscaling_switches["fsr4"].isChecked(),
          "page: RDNA 4: 'FSR 4 upgrade' (off by default), no DLSS row")
    check(page.upscaling_rows["fsr4"].uitleg.text() == "Use FSR 4 in games with FSR 3.1. Downloads AMD's FSR 4 file "
          "the first time.", "page: the row says that it downloads AMD's file")
    calls.clear()
    se.RUN = lambda *c, timeout=0: (0, "com.valvesoftware.Steam\n") if c[:2] == ("flatpak", "ps") else (0, "")
    page.upscaling_switches["fsr4"].click()
    settle()
    check(up.is_on("fsr4") and ("systemctl", "--user", "set-environment", "PROTON_FSR4_UPGRADE=1") in calls,
          "page: the switch writes the file and calls systemctl --user set-environment")
    check(page.melding.tekst.text() == "FSR 4 upgrade is on. Restart Steam and it applies at once."
          and page.melding.knop.text() == "Restart Steam", f"page: Steam runs: 'Restart Steam' ({page.melding.tekst.text()})")
    real_set = up.set_on
    up.set_on = lambda kind, on, path=None: False
    page.upscaling_switches["fsr4"].click()
    settle()
    check(page.upscaling_switches["fsr4"].isChecked() and page.melding.tekst.text() == "Couldn't save the setting.",
          "page: saving fails: the switch goes back, 'Couldn't save the setting.'")
    up.set_on = real_set
    up.set_on("fsr4", False)
from bugos_ui import zoeksleutel  # noqa: E402

words = zoeksleutel(f"{page.titel_en} {page.zoekwoorden}")
check(all(w in words for w in ("fsr", "upscaling", "dlss", "fidelityfx")),
      "Settings search finds the page by fsr, upscaling, dlss and fidelityfx")

print(f"{failures} failure(s).")
sys.exit(1 if failures else 0)
