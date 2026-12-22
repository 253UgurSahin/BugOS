#!/usr/bin/env python3
"""Tests for gaming headsets (bugos_headset) and Settings > Devices > Headset.

- HeadsetControl 3.x JSON ('headsetcontrol -o json'): a wireless headset with battery and chat-mix, a wired one with
  only sidetone, a headset that is off (BATTERY_UNAVAILABLE), a name with a quote in it (HeadsetControl does not escape
  strings), no headset at all.
- present(): the USB ids in a fake /sys against HeadsetControl's udev rules; no headsetcontrol: hidden.
- read() and apply() against a fake headsetcontrol that logs its arguments: '-s 64 -o json', a failed action is not
  remembered, choices per headset in ~/.config/bugos/headset.json.
- The page in preview: only the rows the headset supports (the rest logged as hidden), what a change sets, "Couldn't
  save to the headset." on a failure, "No headset found" when it is gone, the Beta label.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_headset.py
"""

from __future__ import annotations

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
TMP = Path(tempfile.mkdtemp(prefix="bugos-headset-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_SYS=str(TMP / "sys"),
                  BUGOS_HEADSET_LOG=str(TMP / "headset.log"), BUGOS_SETTINGS_LOG=str(TMP / "settings.log"),
                  BUGOS_HEADSET_RULES=str(TMP / "70-headsets.rules"),
                  QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
os.environ.pop("LANGUAGE", None)
(TMP / "home").mkdir()

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


import bugos_config as bi  # noqa: E402
import bugos_headset as bh  # noqa: E402

# ====================================================================================== HeadsetControl's JSON ===
NOVA7 = """{
  "name": "HeadsetControl",
  "version": "3.0.0",
  "api_version": "1.0",
  "hidapi_version": "0.14.0",
  "device_count": 1,
  "devices": [
    {
      "status": "success",
      "device": "SteelSeries Arctis Nova 7",
      "vendor": "SteelSeries ",
      "product": "Arctis Nova 7",
      "id_vendor": "0x1038",
      "id_product": "0x2202",
      "capabilities": [
        "CAP_SIDETONE",
        "CAP_BATTERY_STATUS",
        "CAP_INACTIVE_TIME",
        "CAP_CHATMIX_STATUS",
        "CAP_EQUALIZER_PRESET",
        "CAP_EQUALIZER"
      ],
      "capabilities_str": [
        "sidetone",
        "battery",
        "inactive time",
        "chatmix",
        "equalizer preset",
        "equalizer"
      ],
      "battery": {
        "status": "BATTERY_AVAILABLE",
        "level": 85
      },
      "chatmix": 96
    }
  ]
}
"""
h = bh.parse(NOVA7)
check(len(h) == 1 and h[0].name == "SteelSeries Arctis Nova 7" and h[0].key == "1038:2202",
      f"JSON: the headset, its name and vendor:product ({h[0].name if h else None}, {h[0].key if h else None})")
check(h[0].battery == 85 and not h[0].charging and h[0].chatmix == 96 and h[0].can(bh.SIDETONE)
      and not h[0].can(bh.LIGHTS), "JSON: battery 85 %, chat-mix 96, sidetone yes, lights no")
check(bh.chatmix_split(96) == (25, 75) and bh.chatmix_split(64) == (50, 50) and bh.chatmix_split(0) == (100, 0),
      "chat-mix: 0 is all game, 64 the middle, 128 all chat")
check(bh.sidetone_level(100) == 128 and bh.sidetone_level(50) == 64 and bh.sidetone_percent(32) == 25,
      "sidetone: 0-100 % on the page is 0-128 for HeadsetControl")

charging = NOVA7.replace("BATTERY_AVAILABLE", "BATTERY_CHARGING")
off = NOVA7.replace('"status": "BATTERY_AVAILABLE",\n        "level": 85', '"status": "BATTERY_UNAVAILABLE",\n        "level": -1')
check(bh.parse(charging)[0].charging and bh.parse(charging)[0].battery == 85, "JSON: charging")
check(bh.parse(off)[0].battery is None and bh.parse(off)[0].battery_off, "JSON: switched off (BATTERY_UNAVAILABLE)")
# B315: other headsets just do not answer when they are off. HeadsetControl then leaves the battery out and says why.
silent = json.loads(NOVA7)
del silent["devices"][0]["battery"]
silent["devices"][0].update(status="partial", errors={"battery": "Battery status request timed out"})
check(bh.parse(json.dumps(silent))[0].battery_off, "B315: no answer to the battery question: switched off, too")
quote = NOVA7.replace('"device": "SteelSeries Arctis Nova 7"', '"device": "Logitech G Pro "X" 2"')
check(len(bh.parse(quote)) == 1 and bh.parse(quote)[0].key == "1038:2202",
      "JSON: an unescaped quote in a name does not lose the headset")
check(bh.parse('{"name":"HeadsetControl","device_count":0,"devices":[]}') == [] and bh.parse("") == []
      and bh.parse("No supported device found") == [], "JSON: no headset, empty or plain text output: nothing")
wired = json.loads(NOVA7)
wired["devices"][0].update(capabilities=["CAP_SIDETONE"], device="HyperX Cloud Alpha")
del wired["devices"][0]["battery"], wired["devices"][0]["chatmix"]
w = bh.parse(json.dumps(wired))[0]
check(w.battery is None and not w.battery_off and w.caps == {bh.SIDETONE}, "JSON: a wired headset with only sidetone")

# ========================================================================================= present(): ids ===
Path(os.environ["BUGOS_HEADSET_RULES"]).write_text(
    'ACTION!="add|change", GOTO="headset_end"\n'
    'KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="2202", TAG+="uaccess"\n'
    'KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="0aaa", TAG+="uaccess"\n'
    'LABEL="headset_end"\n', encoding="utf-8")
check(bh.supported_ids() == {("1038", "2202"), ("046d", "0aaa")}, "udev rules: the supported vendor:product pairs")


def usb(name: str, vendor: str, product: str) -> None:
    d = TMP / "sys" / "bus" / "usb" / "devices" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "idVendor").write_text(vendor + "\n")
    (d / "idProduct").write_text(product + "\n")


BIN = TMP / "bin"
BIN.mkdir()
FAKE = BIN / "headsetcontrol"
ARGS = TMP / "args.log"
STATE = TMP / "fake.json"
FAKE.write_text(f"""#!{sys.executable}
import json, sys
args = sys.argv[1:]
open({str(ARGS)!r}, "a").write(" ".join(args) + "\\n")
state = json.load(open({str(STATE)!r}))
out = json.loads(state["json"])
actions = []
for flag, cap in (("-s", "sidetone"), ("-l", "lights"), ("-i", "inactive time"), ("-p", "equalizer preset")):
    if flag in args:
        actions.append({{"capability": cap, "device": "x", "status": "failure" if state.get("fail") else "success"}})
if actions:
    out["actions"] = actions
print(json.dumps(out))
""", encoding="utf-8")
FAKE.chmod(0o755)
STATE.write_text(json.dumps({"json": NOVA7}))
os.environ["BUGOS_HEADSETCONTROL"] = str(FAKE)

bi.VOORBEELD = False
usb("1-4", "1b1c", "1b89")     # the owner's Corsair keyboard: not a headset
check(not bh.present(), "present: a keyboard is not a headset")
usb("1-5", "1038", "2202")     # the Nova 7's dongle
check(bh.present(), "present: the headset's dongle is plugged in")
os.environ["BUGOS_HEADSETCONTROL"] = str(TMP / "missing")
saved_path = os.environ["PATH"]
os.environ["PATH"] = str(TMP / "empty")
check(not bh.present() and not bh.present() and (TMP / "headset.log").read_text().count("no headsetcontrol") == 1,
      "present: without headsetcontrol the page is hidden (logged once: Settings asks every second, B332)")
os.environ["PATH"] = saved_path
os.environ["BUGOS_HEADSETCONTROL"] = str(FAKE)

got = bh.read()
check(got is not None and got.name == "SteelSeries Arctis Nova 7" and ARGS.read_text().splitlines()[-1] == "-o json",
      "read: 'headsetcontrol -o json' and the first headset")
check(bh.apply(bh.SIDETONE, 64, got.key) and ARGS.read_text().splitlines()[-1] == "-s 64 -o json"
      and bh.choices("1038:2202") == {"sidetone": 64}, "apply: '-s 64 -o json', and the choice is remembered")
check(bh.apply(bh.INACTIVE_TIME, 15, got.key) and bh.choices("1038:2202") == {"sidetone": 64, "inactive_time": 15},
      "apply: the auto-off time next to it, per headset")
STATE.write_text(json.dumps({"json": NOVA7, "fail": True}))
check(not bh.apply(bh.EQUALIZER_PRESET, 2, got.key) and "equalizer_preset" not in bh.choices("1038:2202"),
      "apply: a failed action (status failure) is reported and not remembered")
STATE.write_text(json.dumps({"json": '{"device_count": 0, "devices": []}'}))
check(bh.read() is None, "read: no headset (switched off, unplugged): None")
bi.VOORBEELD = True

# ================================================================================================== the page ===
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402

import bugos_settings_headset as sh  # noqa: E402
from bugos_settings_onderdelen import BETA_PAGES  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])


def settle(rounds: int = 8) -> None:
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


bi._VB["headset"] = dict(bh.SAMPLE, caps=[bh.SIDETONE, bh.BATTERY, bh.CHATMIX, bh.INACTIVE_TIME], battery=40,
                         charging=True, chatmix=32)
sh.HeadsetPage.REFRESH_MS = 40   # the page looks again in the middle of everything below
win = mod.Instellingen("start")
win.resize(1000, 760)
win.show()
settle()
check("headset" in win.paginas and mod.GROEP_VAN["headset"].sleutel == "apparaten",
      "Settings: Headset is a page under Devices while a headset is plugged in")
win.ga_naar("headset")
settle()
page = win.paginas["headset"]
visible = {k for k, r in page.rows.items() if r.isVisibleTo(page)}
check(visible == {bh.SIDETONE, bh.CHATMIX, bh.INACTIVE_TIME},
      f"page: only what this headset supports ({sorted(visible)})")
check(page.name_row.titel.text() == "SteelSeries Arctis Nova 7" and page.name_row.uitleg.text() == "Charging, 40%",
      f"page: the name and battery line ({page.name_row.uitleg.text()!r})")
check(page.chatmix_value.text() == "Game 75% · chat 25%", f"page: the chat-mix dial ({page.chatmix_value.text()!r})")
log = (TMP / "settings.log").read_text()
check("Headset > Equalizer hidden" in log and "Headset > Lights hidden" in log,
      "page: the rows it does not support are logged as hidden, not shown greyed out")
check("headset" in BETA_PAGES and page.beta_label is not None, "page: Beta next to the title")

bi._VB["headset_set"] = []
page.inactive.knoppen[30].click()
settle()
page.sidetone.balk.setValue(50)
page.sidetone.wacht.timeout.emit()
settle()
check(bi._VB["headset_set"] == [(bh.INACTIVE_TIME, 30), (bh.SIDETONE, 64)],
      f"page: a choice sets it on the headset ({bi._VB['headset_set']})")
bi._VB["headset_fail"] = True
page.inactive.knoppen[60].click()
settle()
check(page.melding.isVisible() and page.melding.tekst.text() == "Couldn't save to the headset.",
      f"page: a failed change says so ({page.melding.tekst.text()!r})")
chosen = [m for m, k in page.inactive.knoppen.items() if k.isChecked()]
check(chosen == [30], f"page: and goes back to what the headset has ({chosen})")
# B316: the same on a headset for which nothing was chosen before; and a change that takes the headset a while.
bi._VB["headset"] = dict(bh.SAMPLE, product_id="0aaa")
page.ververs()
settle()
page.inactive.knoppen[60].click()
settle()
chosen = [m for m, k in page.inactive.knoppen.items() if k.isChecked()]
check(chosen == [], f"B316: a refused choice is not shown as chosen when there was none before ({chosen})")
bi._VB["headset_fail"] = False


def slowly(*args) -> bool:
    time.sleep(0.4)
    return at_once(*args)


at_once, bh.apply = bh.apply, slowly
page.sidetone.balk.setValue(75)
page.preset.knoppen[2].click()
seen, end = set(), time.monotonic() + 1.5
while time.monotonic() < end:
    app.processEvents()
    time.sleep(0.01)
    seen.add((page.sidetone.getal.text(), page.preset.knoppen[2].isChecked()))
bh.apply = at_once
check(seen == {("75%", True)} and bh.choices("1038:0aaa") == {"sidetone": 96, "equalizer_preset": 2},
      f"B316: what you choose stays while the headset is still working on it ({seen}, {bh.choices('1038:0aaa')})")
bi._VB["headset"] = None
page.ververs()
settle()
check(page.name_row.titel.text() == "No headset found" and not any(r.isVisibleTo(page) for r in page.rows.values()),
      "page: the headset gone while the page is open: 'No headset found', no rows")

# Without a supported headset the page is not there, and 'bugos-settings headset' opens Bluetooth.
bi.VOORBEELD = False
os.environ["BUGOS_SYS"] = str(TMP / "nosys")
check(not sh.HeadsetPage.shown() and mod.page_shown(sh.HeadsetPage) is False,
      "no headset: the page is hidden from the sidebar and search")
bi.VOORBEELD = True

win.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"{failures} failure(s)." if failures else "All headset checks passed.")
sys.exit(1 if failures else 0)
