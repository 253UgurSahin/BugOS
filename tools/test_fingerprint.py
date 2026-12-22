#!/usr/bin/env python3
"""Tests for fingerprint sign-in (bugos_fingerprint, Settings > Login and password > Sign-in options > Fingerprint).

The real backend code talks D-Bus to a fake fprintd (tools/fake_fprintd.py) on a private bus of its own
(dbus-daemon --session; BUGOS_FPRINT_BUS=session), with fprintd's own paths, methods, errors, properties and the
EnrollStatus signal:
  A. reading: the reader, its stages and scan type, the fingers (none: NoEnrolledPrints), no reader (NoSuchDevice)
     and no fprintd at all, each with the reason the row is hidden;
  B. setting up a finger: Claim, EnrollStart with the first free finger, progress per touch (a retry keeps the
     count, with its own line), completed, then EnrollStop and Release; a failed scan, a reader in use (no
     EnrollStart), and Cancel half-way (EnrollStop and Release, no 'finished');
  C. the card: hidden without a reader (and why in the journal), Set up / Add a finger, a row per finger with Remove
     (Claim, DeleteEnrolledFinger, Release), Beta; in Settings itself (sample mode) the Sign-in options card;
  D. the image: fprintd-pam in packages.txt, authselect's with-fingerprint and the lock screen's kde-fingerprint
     PAM service in build.sh, SDDM left on password-auth.

Nothing on the computer changes. Needs dbus-daemon. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_fingerprint.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-fingerprint-test-"))
for name in ("LANGUAGE", "BUGOS_INSTELLINGEN_VOORBEELD"):
    os.environ.pop(name, None)
os.environ.update(LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_CONFIG_HOME=str(TMP / "home/.config"), XDG_RUNTIME_DIR=str(TMP / "run"),
                  BUGOS_SETTINGS_LOG=str(TMP / "hidden.log"), BUGOS_FPRINT_BUS="session")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
(TMP / "home/.config").mkdir(parents=True)
(TMP / "run").mkdir(mode=0o700)

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


# ============================================================================================ D. the image ===
build = (ROOT / "build_files/build.sh").read_text(encoding="utf-8")
packages = (ROOT / "build_files/packages.txt").read_text(encoding="utf-8").split()
check("fprintd" in packages and "fprintd-pam" in packages, "image: fprintd and fprintd-pam in packages.txt")
check("authselect enable-feature with-fingerprint" in build and "kde-fingerprint" in build
      and "pam_fprintd.so" in (ROOT / "system_files/usr/share/bugos/pam/kde-fingerprint").read_text(),
      "image: authselect with-fingerprint (sudo, polkit) and the lock screen's kde-fingerprint PAM service")
check("password-auth" in build and "sddm" in build.split("# >>> fingerprint")[1].split("# <<< fingerprint")[0],
      "image: the fingerprint section says why SDDM stays on password-auth")

# ===================================================================================== a bus and a fprintd ===
if not shutil.which("dbus-daemon"):
    print("FAIL  dbus-daemon is needed for this test (apt-get install dbus)")
    sys.exit(1)
daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True)
os.environ["DBUS_SESSION_BUS_ADDRESS"] = daemon.stdout.readline().strip()
STATE = TMP / "fprintd.json"
LOG = Path(str(STATE) + ".log")


def set_state(**changes) -> None:
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    s.update(changes)
    STATE.write_text(json.dumps(s))


def calls() -> list[str]:
    return LOG.read_text().splitlines() if LOG.exists() else []


set_state(device=True, fingers=[], stages=3, scan="press", claim_error="", script=[], delay_ms=40)
fake = subprocess.Popen([sys.executable, str(ROOT / "tools/fake_fprintd.py"), str(STATE)], stdout=subprocess.PIPE,
                        text=True, env=os.environ.copy())
ready = fake.stdout.readline().strip() == "ready"


def stop_all() -> None:
    for p in (fake, daemon):
        if p.poll() is None:
            p.terminate()
            p.wait(5)


import atexit  # noqa: E402

atexit.register(stop_all)
check(ready, "a fake fprintd on a private bus")

import bugos_fingerprint as fp  # noqa: E402
from PySide6.QtCore import QElapsedTimer, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(["test"])


def wait(condition, ms: int = 5000) -> bool:
    clock = QElapsedTimer()
    clock.start()
    while not condition() and clock.elapsed() < ms:
        QThreadPool.globalInstance().waitForDone(20)
        app.processEvents()
    return bool(condition())


# ============================================================================================== A. reading ===
st = fp.read_state()
check(st == {"device": "/net/reactivated/Fprint/Device/0", "fingers": [], "stages": 3, "scan": "press"},
      f"reading: the reader, 3 touches, press; no fingers yet (NoEnrolledPrints) ({st})")
set_state(fingers=["left-thumb", "right-index-finger"])
check(fp.read_state()["fingers"] == ["left-thumb", "right-index-finger"], "reading: the fingers fprintd lists")
set_state(device=False)
check(fp.read_state() == {"device": None, "why": "fprintd found no fingerprint reader"},
      "reading: no reader (NoSuchDevice)")
set_state(device=True, fingers=[])
check(fp.next_finger([]) == "right-index-finger" and fp.next_finger(["right-index-finger"]) == "left-index-finger"
      and fp.next_finger([f for f, _n, _e in fp.FINGERS]) is None,
      "the first free finger: right index, then left index; none when all ten are set up")

# ============================================================================================ B. enrolling ===
from bugos_settings_fingerprint import FingerprintDialog, FingerprintSection  # noqa: E402

set_state(script=["enroll-stage-passed", "enroll-retry-scan", "enroll-stage-passed", "enroll-stage-passed",
                  "enroll-completed"])
LOG.write_text("")
seen: list[tuple[int, int, str]] = []
d = FingerprintDialog(None, "/net/reactivated/Fprint/Device/0", "right-index-finger", 3, "press")
d.enrollment.progress.connect(lambda a, b, c: seen.append((a, b, c)))
d.show()
check(d.message.text() == "Touch the fingerprint reader with your right index finger." and d.bar.maximum() == 3,
      f"set up: the first line names the finger; the bar has 3 steps ({d.message.text()!r})")
check(wait(lambda: d.done_button.isVisible()), "set up: the fake reader goes through all touches")
check([s[0] for s in seen] == [1, 1, 2, 3] and seen[1][2] == "That didn't work. Try again."
      and seen[0][2] == "Lift your finger and touch the reader again.",
      f"set up: progress per touch, a retry keeps the count and says so ({seen})")
check(d.result_ok and d.message.text() == "Your fingerprint is set up." and d.bar.value() == 3
      and not d.cancel_button.isVisible(),
      "set up: completed, a full bar, only Done left")
check(wait(lambda: calls()[-2:] == ["EnrollStop", "Release"])
      and calls()[:2] == ["Claim ", "EnrollStart right-index-finger"]
      and json.loads(STATE.read_text())["fingers"] == ["right-index-finger"],
      f"set up: Claim, EnrollStart, then EnrollStop and Release; fprintd has the finger ({calls()})")
d.done_button.click()
check(not d.isVisible(), "set up: Done closes")

set_state(script=["enroll-stage-passed", "enroll-failed"])
LOG.write_text("")
d = FingerprintDialog(None, "/net/reactivated/Fprint/Device/0", "left-index-finger", 3, "press")
d.show()
check(wait(lambda: d.done_button.isVisible()) and not d.result_ok
      and d.message.text() == "Couldn't read your finger. Try again." and wait(lambda: "Release" in calls()),
      "a failed scan: a short line, and the reader is released")
d.close()

set_state(claim_error="AlreadyInUse")
LOG.write_text("")
d = FingerprintDialog(None, "/net/reactivated/Fprint/Device/0", "left-index-finger", 3, "press")
d.show()
check(wait(lambda: d.done_button.isVisible()) and d.message.text() == "Another app is using the reader."
      and not any(c.startswith("EnrollStart") for c in calls()),
      f"a reader in use by another app: says so, never starts enrolling ({calls()})")
d.close()

set_state(claim_error="", script=["enroll-stage-passed", "enroll-stage-passed", "enroll-completed"], delay_ms=600)
LOG.write_text("")
finished: list = []
d = FingerprintDialog(None, "/net/reactivated/Fprint/Device/0", "left-index-finger", 3, "swipe")
d.enrollment.finished.connect(lambda ok, text: finished.append(ok))
d.show()
check(d.message.text() == "Swipe your left index finger over the fingerprint reader.", "a swipe reader: 'Swipe'")
wait(lambda: d.bar.value() == 1, 3000)
d.reject()
check(wait(lambda: calls()[-2:] == ["EnrollStop", "Release"]) and not finished
      and "left-index-finger" not in json.loads(STATE.read_text())["fingers"],
      f"Cancel half-way: EnrollStop and Release, the finger is not added ({calls()})")
wait(lambda: False, 1500)
check(not finished, "Cancel: no late status after it")

# B137: fprintd may ask for your password before it answers Claim. The dialog goes on meanwhile, and Cancel works: the
# reader is given back as soon as the password window is answered, without a scan nobody waits for.
from PySide6.QtCore import QTimer  # noqa: E402

beat = [time.monotonic(), 0.0]


def tick() -> None:
    now = time.monotonic()
    beat[:] = now, max(beat[1], now - beat[0])


heart = QTimer(interval=20)
heart.timeout.connect(tick)
set_state(claim_delay_ms=1200, script=["enroll-completed"], delay_ms=40)
LOG.write_text("")
d = FingerprintDialog(None, "/net/reactivated/Fprint/Device/0", "left-index-finger", 3, "press")
d.show()
beat[:] = time.monotonic(), 0.0
heart.start()
check(wait(lambda: d.done_button.isVisible()) and d.result_ok and beat[1] < 0.6,
      f"set up: the dialog goes on while a password window is open for 1.2 s (longest stand-still {beat[1]:.2f} s)")
heart.stop()
d.close()
wait(lambda: calls()[-1:] == ["Release"])
LOG.write_text("")
finished = []
d = FingerprintDialog(None, "/net/reactivated/Fprint/Device/0", "right-thumb", 3, "press")
d.enrollment.finished.connect(lambda ok, text: finished.append(ok))
d.show()
wait(lambda: "Claim " in calls())
d.reject()
wait(lambda: "Release" in calls(), 3000)
wait(lambda: False, 300)
check(calls() == ["Claim ", "Release"] and not finished and not d.isVisible()
      and "right-thumb" not in json.loads(STATE.read_text())["fingers"],
      f"Cancel while the password window is open: no scan starts, and the reader is given back ({calls()})")
set_state(claim_delay_ms=0, fingers=["right-index-finger"])

# B145: how long each call may take. What fprintd may ask your password for (Claim, EnrollStart, delete) waits as long as
# the other password windows in Settings; reading the reader does not ask anything.
class RecordingBus:
    def __init__(self, bus):
        self.bus, self.limits = bus, {}

    def asyncCall(self, message, ms):      # noqa: N802
        self.limits[message.member()] = ms
        return self.bus.asyncCall(message, ms)

    def __getattr__(self, name):
        return getattr(self.bus, name)


real_bus, recorder = fp._bus, RecordingBus(fp._bus())
fp._bus = lambda: recorder
set_state(claim_delay_ms=0, fingers=["right-index-finger"], script=["enroll-completed"])
try:
    fp.read_state()
    d = FingerprintDialog(None, "/net/reactivated/Fprint/Device/0", "left-thumb", 3, "press")
    d.show()
    wait(lambda: d.done_button.isVisible())
    wait(lambda: "Release" in recorder.limits)
    d.close()
    fp.delete("/net/reactivated/Fprint/Device/0", "left-thumb")
finally:
    fp._bus = real_bus
asks = {m: recorder.limits.get(m, 0) for m in ("Claim", "EnrollStart", "DeleteEnrolledFinger")}
check(all(ms >= 600_000 for ms in asks.values()) and 0 < recorder.limits["GetDefaultDevice"] <= 5000,
      f"set up and remove wait 10 minutes for the password window; reading at most 5 s ({recorder.limits})")
set_state(fingers=["right-index-finger"])

# ============================================================================================== C. the card ===
import bugos_ui  # noqa: E402
from bugos_settings_onderdelen import Blad  # noqa: E402


class Page(Blad):
    sleutel = "inloggen"
    titel_nl = titel_en = "Login and password"

    def bouw(self) -> None:
        self.fingerprint = FingerprintSection(self)


set_state(delay_ms=40, fingers=["right-index-finger"])
page = Page(None)
page.show()
sec = page.fingerprint
sec.refresh()
check(wait(lambda: sec.card.isVisible() and sec.finger_rows) and sec.heading.text() == "Sign-in options"
      and list(sec.finger_rows) == ["right-index-finger"] and sec.setup.text() == "Add a finger"
      and sec.row.badge is not None and sec.row.titel.text() == "Fingerprint",
      "the card: Sign-in options, Fingerprint (Beta) with Add a finger, a row per finger")
asked: list = []
import bugos_settings_fingerprint as sfp  # noqa: E402

sfp.vraag_ja = lambda *a, **k: asked.append(a[1]) or True
LOG.write_text("")
sec.finger_rows["right-index-finger"].rechts.click()
check(wait(lambda: not sec.finger_rows and sec.setup.text() == "Set up")
      and calls()[:3] == ["Claim ", "DeleteEnrolledFinger right-index-finger", "Release"] and asked,
      f"Remove: asks first, then Claim, DeleteEnrolledFinger, Release; the row goes ({calls()[:3]})")
set_state(device=False)
sec.refresh()
check(wait(lambda: not sec.card.isVisible()) and not sec.heading.isVisible()
      and "Login and password > Fingerprint hidden: fprintd found no fingerprint reader"
      in Path(os.environ["BUGOS_SETTINGS_LOG"]).read_text(),
      "no reader: the card and its heading are hidden, and the journal says why")
fake.terminate()
fake.wait(5)
check(fp.read_state() == {"device": None, "why": "fprintd is not installed"},
      "no fprintd on the bus: hidden as 'fprintd is not installed'")
page.close()

# In Settings itself (sample mode, its own process): the card is on Login and password, with Beta.
probe = subprocess.run([sys.executable, "-c", f"""
import sys, importlib.machinery, importlib.util
sys.path.insert(0, {str(PY)!r})
l = importlib.machinery.SourceFileLoader('m', {str(ROOT / 'system_files/usr/bin/bugos-settings')!r})
s = importlib.util.spec_from_loader('m', l); m = importlib.util.module_from_spec(s); l.exec_module(m)
from PySide6.QtCore import QThreadPool
app = m.maak_app('bugos-settings', 'bugos-settings', ['x'])
w = m.Instellingen('inloggen'); w.show()
for _ in range(6):
    QThreadPool.globalInstance().waitForDone(3000); app.processEvents()
f = w.paginas['inloggen'].fingerprint
print(f.card.isVisible(), f.heading.text(), f.row.titel.text(), f.row.badge is not None, f.setup.text())
"""], capture_output=True, text=True, timeout=120,
    env={**os.environ, "BUGOS_INSTELLINGEN_VOORBEELD": "1", "BUGOS_FPRINT_BUS": ""})
check(probe.stdout.strip().splitlines()[-1:] == ["True Sign-in options Fingerprint True Set up"],
      f"Settings (sample mode): Login and password has Sign-in options > Fingerprint, Beta ({probe.stdout[-200:]!r} "
      f"{probe.stderr[-300:]!r})")

print(f"\n{failures} failure(s)" if failures else "\nAll OK")
os._exit(1 if failures else 0)
