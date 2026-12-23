#!/usr/bin/env python3
"""Test of the update's progress, its notes and Update details, without Qt and without changing the computer:

  - bugos_update_progress: reading what 'rpm-ostree upgrade' and 'flatpak update' print (samples as they look on
    Fedora 44: without a terminal, with a terminal bar, up to date, failing), the state file, passing output on;
  - /usr/libexec/bugos-update-progress: passes everything on, even when its module cannot be loaded;
  - bugos_update_details: changes.json, the org.bugos.changes label, versions on this computer, history, packages;
  - build_files/changes.py: the list of changes made at build time, in a temporary git repository.

Usage:  python3 tools/test_update_progress.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-update-progress-test-"))
os.environ.update(LC_ALL="C.UTF-8", LANGUAGE="en", HOME=str(TMP / "home"), XDG_STATE_HOME=str(TMP / "state"))

import bugos_update_details as ud  # noqa: E402
import bugos_update_progress as up  # noqa: E402

failures = 0


def ok(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ===================================================== captured samples ===
# What 'rpm-ostree upgrade' prints for a BugOS container image when its output goes to a pipe (Settings, the
# notification): the client's progress tasks end with '... done'. 14 ostree chunks (708.8 MB) and 3 custom layers
# (1.1 GB), like a weekly BugOS update with a new kernel and Mesa.
CHUNKS = [("9b2d7c37d65", "114.9 MB"), ("2f6f0e1a3b4", "88.7 MB"), ("51c0de9a8f1", "73.4 MB"), ("a0fc0ec6c8e", "61.2 MB"),
          ("7e3b9d2c410", "58.0 MB"), ("c4d5e6f7a8b", "52.6 MB"), ("0a1b2c3d4e5", "47.9 MB"), ("f1e2d3c4b5a", "44.1 MB"),
          ("3c2b1a09f8e", "40.3 MB"), ("6d5c4b3a291", "38.8 MB"), ("8a7b6c5d4e3", "30.2 MB"), ("b9c8d7e6f5a", "27.5 MB"),
          ("e5f4a3b2c1d", "20.6 MB"), ("1d2c3b4a5f6", "10.6 MB")]
LAYERS = [("1c3fa7d2e9b", "1.0 GB"), ("4be0c7f1a22", "84.1 MB"), ("d93a1e5f6c0", "15.9 MB")]
SAMPLE_PIPE = (
    "Pulling manifest: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest\n"
    "Importing: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest "
    "(digest: sha256:4f1c0a8e5d2b7c9a1e3f5b6d8c0a2e4f6b8d0c2a4e6f8b0d2c4a6e8f0b2d4c6a)\n"
    "ostree chunk layers already present: 51\n"
    "ostree chunk layers needed: 14 (708.8 MB)\n"
    "custom layers already present: 2\n"
    "custom layers needed: 3 (1.1 GB)\n"
    + "".join(f"[{i}/17] Fetching ostree chunk sha256:{h} ({s})... done\n" for i, (h, s) in enumerate(CHUNKS))
    + "".join(f"[{i + 14}/17] Fetching layer sha256:{h} ({s})... done\n" for i, (h, s) in enumerate(LAYERS))
    + "Staging deployment... done\n"
    "Freed: 1.2 GB (pkgcache branches: 0)\n"
    "Changes queued for next boot. Run \"systemctl reboot\" to start a reboot\n")
TOTAL = sum(up.size_bytes(*s.split()) for _h, s in CHUNKS + LAYERS)

# An older rpm-ostree: no [n/m] counter, and '...done' right after the dots.
SAMPLE_OLD = (
    "Pulling manifest: ostree-unverified-registry:ghcr.io/253ugursahin/bugos:latest\n"
    "Importing: ostree-unverified-registry:ghcr.io/253ugursahin/bugos:latest (digest: sha256:aa11bb22cc33)\n"
    "layers already present: 60\n"
    "layers needed: 2 (300.0 MB)\n"
    "Fetching layer sha256:aaaaaaaaaaaa (200.0 MB)...done\n"
    "Fetching layer sha256:bbbbbbbbbbbb (100.0 MB)...done\n"
    "Staging deployment...done\n"
    "Run \"systemctl reboot\" to start a reboot\n")

# On a terminal (Konsole, or a pty): the bar is redrawn with carriage returns and colour codes, with a percentage
# and the bytes inside the layer; the layer ends with '... done' on its own line.
ESC = "\x1b"
SAMPLE_TTY_START = (
    "Pulling manifest: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest\n"
    "Importing: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest (digest: sha256:4f1c0a8e)\n"
    "ostree chunk layers needed: 2 (400 MB)\n")
SAMPLE_TTY_BAR = "".join(
    f"\r{ESC}[2K{ESC}[32m⠁{ESC}[0m [0/2] Fetching ostree chunk sha256:9b2d7c37d65 (300 MB) {p}% "
    f"[{'#' * (p // 10)}{' ' * (10 - p // 10)}] {p * 3} MB/300 MB" for p in (5, 20, 45, 70))

SAMPLE_UPTODATE = ("Pulling manifest: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest\n"
                   "No upgrade available.\n")
SAMPLE_FAIL = ("Pulling manifest: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest\n"
               "error: Creating importer: failed to invoke method OpenImage: failed to invoke method OpenImage: "
               "reading manifest latest in ghcr.io/253ugursahin/bugos: unauthorized: authentication required\n")
# 'flatpak update --system --noninteractive --assumeyes' (FlatpakQuietTransaction): one line per ref.
SAMPLE_FLATPAK = ("Looking for updates…\n"
                  "Updating app/org.mozilla.firefox/x86_64/stable\n"
                  "Updating runtime/org.freedesktop.Platform.GL.default/x86_64/24.08\n"
                  "Updates complete.\n")


class Clock:
    def __init__(self, t0: float = 1_800_000_000.0):
        self.t = t0

    def __call__(self) -> float:
        return self.t


# ============================================================ parsing ===
clock = Clock()
tr = up.Tracker(now=clock)
pct: list[float] = []
for i, line in enumerate(SAMPLE_PIPE.splitlines(keepends=True)):
    tr.feed(line)
    clock.t += 3
    s = tr.snapshot()
    if s["percent"] is not None:
        pct.append(s["percent"])
    if line.startswith("[4/17]"):
        after_five = s
s = tr.snapshot()
ok(s["bytes_total"] == TOTAL and s["layers_total"] == 17 and s["layers_cached"] == 53,
      f"pipe output: the total size and number of parts from 'layers needed' ({s['bytes_total']} / {TOTAL}, {s['layers_total']})")
ok(s["layers_done"] == 17 and s["bytes_done"] == TOTAL and s["result"] == "staged" and s["step"] == "install",
      f"pipe output: every part fetched, then set up for the next start ({s['layers_done']}, {s['result']}, {s['step']})")
ok(pct == sorted(pct) and pct[-1] == 100.0, "pipe output: the percentage only goes up and ends at 100")
five_bytes = sum(up.size_bytes(*sz.split()) for _h, sz in CHUNKS[:5])
ok(abs(after_five["percent"] - 100 * five_bytes / TOTAL) < 0.01 and after_five["layers_done"] == 5,
      f"pipe output: after 5 parts the percentage is weighted by their size ({after_five['percent']:.1f}%), not 5/17")
ok(after_five["eta"] is not None and after_five["eta"] > 0, f"pipe output: a time left once something is downloaded ({after_five['eta']})")
ok(s["tail"][-1].startswith("Changes queued") and len(s["tail"]) <= up.TAIL_LINES,
      "pipe output: the last lines are kept for 'Details'")

# The same output in odd pieces (a pipe delivers whatever it has): the same outcome.
tr2 = up.Tracker(now=Clock())
for i in range(0, len(SAMPLE_PIPE), 7):
    tr2.feed(SAMPLE_PIPE[i:i + 7])
s2 = tr2.snapshot()
ok(all(s2[k] == s[k] for k in ("bytes_total", "bytes_done", "layers_total", "layers_done", "result", "step")),
      "pipe output in 7-byte pieces: the same as line by line")

tr3 = up.Tracker(now=Clock())
tr3.feed(SAMPLE_OLD)
s3 = tr3.snapshot()
ok(s3["bytes_total"] == 300_000_000 and s3["layers_done"] == 2 and s3["percent"] == 100.0 and s3["result"] == "staged",
      f"older rpm-ostree (no counter, '...done'): sizes and parts read ({s3['bytes_done']}, {s3['layers_done']})")

clock4 = Clock()
tr4 = up.Tracker(now=clock4)
tr4.feed(SAMPLE_TTY_START)
seen = []
for piece in SAMPLE_TTY_BAR.split("\r")[1:]:
    clock4.t += 2
    tr4.feed("\r" + piece)
    seen.append(round(tr4.snapshot()["percent"], 1))
s4 = tr4.snapshot()
ok(seen == sorted(seen) and seen[0] > 0 and 52 <= seen[-1] <= 53,
      f"terminal bar: the percentage inside a part moves the bar (by bytes: 210 of 300 MB of 400 MB) ({seen})")
ok(s4["layers_done"] == 0 and not any(ESC in x for x in s4["tail"]), "terminal bar: colour codes are not kept, the part is not done yet")
tr4.feed("\n[0/2] Fetching ostree chunk sha256:9b2d7c37d65 (300 MB)... done\n")
ok(tr4.snapshot()["layers_done"] == 1 and tr4.snapshot()["percent"] == 75.0, "terminal bar: '... done' finishes the part (75%)")

tr5 = up.Tracker(now=Clock())
tr5.feed(SAMPLE_UPTODATE)
ok(tr5.snapshot()["result"] == "uptodate" and tr5.snapshot()["step"] == "check", "up to date: 'No upgrade available' is read")
tr6 = up.Tracker(now=Clock())
tr6.feed(SAMPLE_FAIL)
ok(tr6.snapshot()["result"] == "" and "unauthorized" in tr6.snapshot()["tail"][-1], "failing: the error is in the last lines")
tr.set_step("apps")
tr.feed(SAMPLE_FLATPAK)
ok(tr.snapshot()["step"] == "apps" and tr.snapshot()["item"] == "org.freedesktop.Platform.GL.default",
      f"flatpak: the app or runtime being updated now ({tr.snapshot()['item']})")
tr.feed("Pulling manifest: something\n")
ok(tr.snapshot()["step"] == "apps", "steps never go back (a stray 'Pulling' line during the apps)")
ok(up.size_bytes("1.5", "GiB") == int(1.5 * 1024 ** 3) and up.size_bytes("52,4", "MB") == 52_400_000
      and up.size_bytes("12", "bytes") == 12, "sizes: GiB, a decimal comma, bytes")

# ======================================== inside a big layer (no output for minutes) ===
# The piped output says nothing between '[15/17] Fetching layer ... (1.0 GB)' and its '... done'. The bar must still
# move: by rpm-ostree's transaction signals when they come, else by the network bytes that came in.
class Rx:
    def __init__(self, n: int = 5_000_000_000):
        self.n = n

    def __call__(self) -> int:
        return self.n


rx = Rx()
os.environ["BUGOS_UPDATE_PROGRESS_LOG"] = str(TMP / "journal.log")
big = up.Tracker(now=Clock(), rx=rx)
big.feed(SAMPLE_PIPE.split("[15/17]")[0] + "[15/17] Fetching layer sha256:4be0c7f1a22 (84.1 MB)...")
big.feed("")
before = big.snapshot()["percent"]
ok(not big.tick(), "big layer: no network bytes yet -> the bar does not move")
moved = []
for got in (10_000_000, 42_050_000, 80_000_000, 200_000_000):
    rx.n = 5_000_000_000 + got
    big.tick()
    moved.append(round(big.snapshot()["percent"], 2))
ok(moved == sorted(moved) and moved[0] > before and big.snapshot()["fraction"] == up.NET_CAP,
   f"big layer: the network bytes move the bar while rpm-ostree prints nothing, never past 99% of the layer ({before} -> {moved})")
rx.n -= 1_000_000_000
ok(not big.tick() and big.snapshot()["fraction"] == up.NET_CAP, "big layer: a counter that goes back (interface reset) never moves the bar back")
big.feed(" done\n")
s_done = big.snapshot()
ok(s_done["layers_done"] == 16 and s_done["fraction"] == 0.0, "big layer: '... done' finishes it as before")

sig = up.Tracker(now=Clock(), rx=Rx())
sig.feed("ostree chunk layers needed: 1 (1.0 GB)\n[0/1] Fetching layer sha256:1c3fa7d2e9b (1.0 GB)...")
sig.feed("")
sig.signal("PercentProgress", ["Fetching layer sha256:1c3fa7d2e9b", 40])
ok(abs(sig.snapshot()["percent"] - 40.0) < 0.01, f"transaction signal: PercentProgress moves the bar inside the layer ({sig.snapshot()['percent']})")
sig.rx.n += 900_000_000
ok(not sig.tick() and abs(sig.snapshot()["percent"] - 40.0) < 0.01,
   "transaction signal: once rpm-ostree says how far, the network estimate stays out")
sig.signal("PercentProgress", ["Fetching layer", 30])
ok(abs(sig.snapshot()["percent"] - 40.0) < 0.01, "transaction signal: a lower percentage never moves the bar back")
sig.signal("PercentProgress", ["nonsense"])
sig.signal("DownloadProgress", [1, 2, 3])
ok(abs(sig.snapshot()["percent"] - 40.0) < 0.01, "transaction signal: odd arguments are ignored")
ostree = up.Tracker(now=Clock())
ostree.signal("DownloadProgress", [[0, 12], [2, 0], [0, 0, 0], [0, 0], [0, 0], [300, 1200], [48_000_000, 4_000_000]])
d_ostree = up.describe(ostree.snapshot())
ok(ostree.snapshot()["step"] == "download" and ostree.snapshot()["percent"] == 25.0 and d_ostree["detail"] == "48 MB downloaded",
   f"transaction signal: a plain ostree pull counts its objects and bytes ({d_ostree})")
ostree.signal("Message", ["Checking out tree a1b2c3"])
journal = (TMP / "journal.log").read_text()
ok("progress inside a layer comes from: net" in journal and "comes from: dbus" in journal
   and "rpm-ostree Message: Checking out tree a1b2c3" in journal and "stage check -> download" in journal,
   "journal: the stages, where the progress comes from and rpm-ostree's messages are logged, not shown")

# track() on a real pipe: rpm-ostree is silent for a while inside a layer; the file is still written and moves.
import threading as _threading  # noqa: E402

pipe_state = TMP / "run" / "pipe-progress.json"
read_end, write_end = os.pipe()
pipe_rx = Rx(1_000)
results: list = []


def feeder() -> None:
    os.write(write_end, b"ostree chunk layers needed: 1 (100 MB)\n[0/1] Fetching layer sha256:abcdef123456 (100 MB)...")
    for got in (20_000_000, 50_000_000):
        time.sleep(1.2)
        pipe_rx.n = 1_000 + got
        time.sleep(0.8)
        st_now = up.read_state(pipe_state)
        results.append(st_now["percent"] if st_now else None)
    os.write(write_end, b" done\nStaging deployment... done\n")
    os.close(write_end)


up.start(pipe_state, os.getpid())
feeding = _threading.Thread(target=feeder)
feeding.start()
with os.fdopen(read_end, "rb", buffering=0) as rd:
    up.track(pipe_state, "system", src=rd, dst=io.BytesIO(), rx=pipe_rx, signals=False)
feeding.join()
ok(len(results) == 2 and results[0] is not None and results[1] is not None and 15 <= results[0] < results[1] <= 51
   and up.read_state(pipe_state)["layers_done"] == 1,
   f"track: while rpm-ostree prints nothing, the file is still written and the bar moves ({results})")

# ========================================================= plain words ===
d = up.describe({"step": "download", "bytes_total": 1_200_000_000, "bytes_done": 412_000_000, "layers_total": 17,
                 "layers_done": 5, "percent": 34.3, "started": 1000.0, "eta": 260}, now=1130.0)
ok(d["title"] == "Downloading…" and d["detail"] == "412 MB of 1.2 GB"
      and d["time"] == "Running for 2 min · about 4 min left" and d["percent"] == 34.3 and d["step"] == "Step 1 of 4",
      f"in plain words: what it does, how much, how long ({d})")
d = up.describe({"step": "install", "started": 1000.0, "eta": None, "percent": 100}, now=1030.0)
ok(d["percent"] is None and d["time"] == "Running for less than a minute" and d["title"] == "Installing…",
      f"setting up: a busy bar (we cannot tell how far), no time left ({d})")
ok("almost done" in up.describe({"step": "download", "started": 10, "eta": 20, "percent": 99}, now=100)["time"],
      "almost done: no 'about less than a minute left'")
ok(up.nice_duration(3900) == "1 h 5 min", "durations read like people say them")

# ========================================================= state file ===
state_path = TMP / "run" / "progress.json"
ok(up.write_state({"version": 1, "state": "running", "pid": os.getpid(), "updated": time.time()}, state_path)
      and oct(state_path.stat().st_mode & 0o777) == "0o644" and up.read_state(state_path)["state"] == "running",
      "state file: written for everyone to read, running while its process lives")
dead = subprocess.Popen(["true"])
dead.wait()
up.write_state({"version": 1, "state": "running", "pid": dead.pid, "updated": time.time()}, state_path)
ok(up.read_state(state_path)["state"] == "interrupted", "state file: the process is gone -> 'interrupted', not running forever")
up.write_state({"version": 1, "state": "running", "pid": os.getpid(), "updated": time.time() - 7 * 3600}, state_path)
ok(up.read_state(state_path)["state"] == "interrupted", "state file: no news for hours -> 'interrupted'")
state_path.write_text("{half")
ok(up.read_state(state_path) is None and up.read_state(TMP / "nothing.json") is None, "state file: broken or missing -> nothing")
up.write_state({"version": 99, "state": "running"}, state_path)
ok(up.read_state(state_path) is None, "state file: another format -> nothing")
os.environ["BUGOS_UPDATE_PROGRESS"] = str(state_path)
ok(up.state_file() == state_path, "state file: the place can be set for the tests (read every time)")
up.start(state_path, os.getpid())
out_buf = io.BytesIO()
up.track(state_path, "system", src=io.BytesIO(SAMPLE_PIPE.encode()), dst=out_buf, now=Clock())
ok(out_buf.getvalue() == SAMPLE_PIPE.encode(), "track: the output is passed on byte for byte (Settings still reads it)")
st = up.read_state(state_path)
ok(st["layers_done"] == 17 and st["result"] == "staged" and st["state"] == "running" and st["pid"] == os.getpid(),
      "track: the state file follows the update, with the pid of bugos-updates")
up.track(state_path, "apps", src=io.BytesIO(SAMPLE_FLATPAK.encode()), dst=io.BytesIO(), now=Clock())
st = up.read_state(state_path)
ok(st["step"] == "apps" and st["layers_done"] == 17, "track: the apps go on from the same state")
up.finish(state_path, 0)
ok(up.read_state(state_path)["state"] == "done" and up.read_state(state_path)["result"] == "staged", "finish 0: done, the result stays")
up.finish(state_path, 1)
ok(up.read_state(state_path)["state"] == "failed" and up.read_state(state_path)["code"] == 1, "finish 1: failed")


class Gone(io.RawIOBase):
    """Settings went away: every write fails like a broken pipe."""

    def writable(self) -> bool:
        return True

    def write(self, b) -> int:
        raise BrokenPipeError(32, "Broken pipe")


class Source(io.RawIOBase):
    def __init__(self, data: bytes):
        self.data, self.read_bytes = data, 0

    def readable(self) -> bool:
        return True

    def read1(self, n: int = -1) -> bytes:
        piece = self.data[self.read_bytes:self.read_bytes + 100]
        self.read_bytes += len(piece)
        return piece


up.start(state_path, os.getpid())
source = Source(SAMPLE_PIPE.encode())
up.track(state_path, "system", src=source, dst=Gone(), now=Clock())
ok(source.read_bytes == len(SAMPLE_PIPE.encode()) and up.read_state(state_path)["layers_done"] == 17,
      "track: Settings closed (broken pipe): everything is still read, so rpm-ostree never gets a broken pipe")

# The tool itself: passes everything on, and also when its module cannot be loaded at all.
TOOL = ROOT / "system_files" / "usr" / "libexec" / "bugos-update-progress"
env = dict(os.environ, PYTHONPATH=str(PY))
r = subprocess.run([sys.executable, str(TOOL), "track", str(state_path), "system"], input=SAMPLE_OLD.encode(),
                   capture_output=True, env=env, timeout=60)
ok(r.returncode == 0 and r.stdout == SAMPLE_OLD.encode() and up.read_state(state_path)["layers_done"] >= 2,
      "bugos-update-progress track: output on, state written")
broken_dir = TMP / "broken_dir"
broken_dir.mkdir()
(broken_dir / "bugos_update_progress.py").write_text("raise ImportError('broken on purpose')\n")
r = subprocess.run([sys.executable, str(TOOL), "track", str(state_path)], input=b"abc\r\ndef", capture_output=True,
                   env=dict(os.environ, PYTHONPATH=str(broken_dir)), timeout=60)
ok(r.returncode == 0 and r.stdout == b"abc\r\ndef", "bugos-update-progress: module broken -> still passes everything on")
r = subprocess.run([sys.executable, str(TOOL), "nonsense"], capture_output=True, env=env, timeout=60)
ok(r.returncode == 2, "bugos-update-progress: wrong use -> code 2")

# ======================================================= what is new ===
cj = TMP / "changes.json"
cj.write_text(json.dumps({"format": 1, "version": "2026.12.13", "built": "2026-12-13T03:20:00Z", "changes": [
    {"commit": "e6a9b72", "date": "2026-12-13", "subject": "Store: only well-known apps"},
    {"commit": "3a18ef7", "date": "2026-12-12", "subject": "Bluetooth: a headset that refuses pairing gets an explanation"},
    {"commit": "1111111", "date": "2026-12-12", "subject": "Tests: wait for bugos-theme with a lock"},
    {"commit": "2222222", "date": "2026-12-12", "subject": "Docs: Files zoom"},
    {"commit": "3333333", "date": "2026-12-12", "subject": "Merge branch 'x' into main"},
    {"commit": "4444444", "date": "2026-12-12", "subject": "test_exe: use a fake umu-run"},
    {"commit": "5555555", "date": "2026-12-12", "subject": "CLAUDE.md: Beta labels"}]}))
notes = ud.read_changes(cj)
main, minor = ud.split_changes(notes["subjects"])
ok(notes["version"] == "2026.12.13" and main == ["Store: only well-known apps",
                                                     "Bluetooth: a headset that refuses pairing gets an explanation"]
      and minor == 4, f"changes.json: the real changes listed, tests/docs/merges only counted ({main}, {minor})")
ok(ud.read_changes(TMP / "missing.json") is None and ud.read_changes(state_path) is None,
      "changes.json: missing or something else -> no section (fail soft)")
label = json.dumps({"format": 1, "version": "2026.12.14", "changes": ["Files: zoom", "Tests: x"], "more": 3})
ok(ud.parse_label(label) == {"version": "2026.12.14", "built": "", "subjects": ["Files: zoom", "Tests: x"], "more": 3}
      and ud.parse_label("") is None and ud.parse_label("{}") is None and ud.parse_label("not json") is None
      and ud.parse_label('{"format": 1, "changes": "x", "more": "y"}')["subjects"] == [],
      "label: read when valid; an old image without it, or nonsense -> nothing")
check = ud.check_file()
ok(check == TMP / "state" / "bugos" / "update-check.json", f"the last check lives in the user's state folder ({check})")
check.parent.mkdir(parents=True)
check.write_text(json.dumps({"checked": 1_800_000_000, "result": "nieuw", "version": "2026.12.14", "digest": "sha256:n",
                             "changes": label}))
ok(ud.available_notes("2026.12.14")["subjects"][0] == "Files: zoom" and ud.available_notes(None) is not None,
      "available update: its notes from the last check")
ok(ud.available_notes("2026.12.20") is None, "available update: notes of another version are not shown")
check.write_text(json.dumps({"checked": 1_800_000_000, "result": "bij", "version": "2026.12.14", "changes": ""}))
ok(ud.available_notes() is None, "up to date: no 'What's in the update'")

# ========================================================== versions ===
STATUS = {"deployments": [
    {"booted": False, "staged": True, "timestamp": 3000, "version": "2026.12.13", "osname": "default", "serial": 0,
     "checksum": "c" * 64, "container-image-reference": "ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest",
     "container-image-reference-digest": "sha256:4f1c0a8e5d2b7c9a1e3f5b6d8c0a2e4f6b8d0c2a"},
    {"booted": True, "timestamp": 2000, "version": "2026.12.12", "osname": "default", "serial": 0, "checksum": "b" * 64,
     "container-image-reference": "ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest",
     "container-image-reference-digest": "sha256:a1b2c3d4e5f6a7b8", "pinned": True,
     "requested-packages": ["htop"], "packages": ["htop"], "requested-base-removals": ["firefox-langpacks"],
     "base-removals": [["firefox-langpacks-140.0-1.fc44.x86_64", "firefox-langpacks"]],
     "base-local-replacements": [{"nevra": "mesa-dri-drivers-25.2.4-1.fc44.x86_64"}]},
    {"booted": False, "timestamp": 1000, "version": "44.20261124", "osname": "default", "serial": 1, "checksum": "a" * 64,
     "origin": "ostree-unverified-registry:ghcr.io/253ugursahin/bugos:latest"}]}
deps = ud.deployments(STATUS)
ok([d["role"] for d in deps] == ["pending", "current", "previous"] and deps[0]["short"] == "4f1c0a8e5d2b"
      and deps[0]["image"] == "ghcr.io/253ugursahin/bugos:latest" and deps[1]["pinned"] and deps[2]["short"] == "a" * 12,
      f"versions: waiting for a restart, in use, previous; short image id, image name ({[d['role'] for d in deps]})")
back_status = {"deployments": [{"booted": False, "timestamp": 1000}, {"booted": True, "timestamp": 2000},
                         {"booted": False, "timestamp": 3000}]}
ok([d["role"] for d in ud.deployments(back_status)] == ["back", "current", "newer"],
      "versions: after 'go back' the older one is next, the newer one is not in use")
ok(ud.deployments(None) == [] and ud.deployments({"deployments": ["x"]}) == [], "versions: no answer -> empty")
ok(ud.nice_version("44.20261209") == "2026.12.9" and ud.nice_version("2026.12.13") == "2026.12.13",
      "versions: named the way Settings names them")
ch = ud.changed_packages(STATUS)
ok(ch == {"added": ["htop"], "removed": ["firefox-langpacks", "firefox-langpacks-140.0-1.fc44.x86_64"],
             "replaced": ["mesa-dri-drivers-25.2.4-1.fc44.x86_64"]} and ud.changed_packages({"deployments": [{"booted": True}]}) == {},
      f"changed packages: added, removed, replaced (any form rpm-ostree gives); none -> empty ({ch})")

# The downloaded version's own notes, inside its deployment.
ud.OSTREE_DEPLOY = TMP / "ostree" / "deploy"
inside = ud.OSTREE_DEPLOY / "default" / "deploy" / f"{'c' * 64}.0" / "usr" / "share" / "bugos"
inside.mkdir(parents=True)
(inside / "changes.json").write_text(cj.read_text())
ok(ud.deployment_notes(deps[0])["version"] == "2026.12.13" and ud.deployment_notes(deps[2]) is None,
      "downloaded version: its own changes.json is read before the restart")

# History: the user's last check, root's record, the automatic update's own mark, and the newest version's .origin.
ud.HISTORY_FILE = TMP / "update-history.json"
ud.HISTORY_FILE.write_text(json.dumps({"last_check": 1_800_000_100, "last_install": 1_799_000_000,
                                       "last_install_version": "2026.12.12"}))
check.write_text(json.dumps({"checked": 1_800_000_000, "result": "bij"}))
origin = ud.OSTREE_DEPLOY / "default" / "deploy" / f"{'c' * 64}.0.origin"
origin.write_text("[origin]\n")
os.utime(origin, (1_799_500_000, 1_799_500_000))


def fake_run(cmd, timeout=60):
    if cmd[0] == "rpm":
        return 0, ("bash\t5.3.0-2.fc44\tx86_64\nkernel\t6.17.7-300.fc44\tx86_64\ngpg-pubkey\tabc-123\t(none)\n"
                   "Bash-completion\t2.16-1.fc44\tnoarch\nbroken line\n")
    if cmd[0] == "flatpak":
        return 0, ("Firefox\torg.mozilla.firefox\t146.0\tstable\tsystem\n"
                   "Visual Studio Code\tcom.visualstudio.code\t1.106\tstable\tuser\n\torg.only.Id\n")
    if cmd[:2] == ["rpm-ostree", "status"]:
        return 0, json.dumps(STATUS)
    return 127, ""


# The timer of the automatic update fired later than any check. That says nothing: without a connection, or on a metered
# one, the update itself was skipped.
(TMP / "fake-bin").mkdir()
(TMP / "fake-bin" / "systemctl").write_text("#!/bin/sh\necho LastTriggerUSec=@1800009999\n")
(TMP / "fake-bin" / "systemctl").chmod(0o755)
os.environ["PATH"] = f"{TMP / 'fake-bin'}:{os.environ['PATH']}"
ud.AUTO_CHECKED = TMP / "auto-update-system"
h = ud.history(STATUS)
ok(h["last_check"] == 1_800_000_100, "B177: the timer fired but the automatic update was skipped (no connection, metered): "
      f"that is not 'Last checked' ({h['last_check']})")
ud.AUTO_CHECKED.touch()
os.utime(ud.AUTO_CHECKED, (1_800_000_200, 1_800_000_200))
h = ud.history(STATUS)
ok(h["last_check"] == 1_800_000_200 and h["last_install"] == 1_799_500_000 and h["last_install_version"] == "2026.12.13",
      f"history: the newest of every check, and when the newest version was installed ({h})")
ok(ud.history({"deployments": [STATUS["deployments"][1]]})["last_install"] == 1_799_000_000,
      "history: with only one version, no install date from its folder (that is the day BugOS was installed)")
pk = ud.rpm_packages(fake_run)
ok(pk == [("bash", "5.3.0-2.fc44", "x86_64"), ("Bash-completion", "2.16-1.fc44", "noarch"),
             ("kernel", "6.17.7-300.fc44", "x86_64")], f"packages: name, version, arch; sorted, no gpg keys ({pk})")
apps = ud.flatpak_apps(fake_run)
ok([a["name"] for a in apps] == ["Firefox", "org.only.Id", "Visual Studio Code"] and apps[2]["where"] == "user"
      and apps[0]["version"] == "146.0", f"apps: name, version, system or user ({[a['name'] for a in apps]})")
ok(ud.rpm_packages(lambda c, timeout=0: (127, "")) == [] and ud.flatpak_apps(lambda c, timeout=0: (1, "x")) == [],
      "packages and apps: no rpm or flatpak -> empty lists")
info = ud.gather(fake_run)
text = ud.support_text(info, "2026.12.12", "automatic")
ok(text.startswith("BugOS 2026.12.12\nUpdates: automatic") and "Waiting for a restart: BugOS 2026.12.13" in text
      and "sha256:4f1c0a8e5d2b7c9a1e3f5b6d8c0a2e4f6b8d0c2a" in text and "Added packages: htop" in text
      and "System packages: 3" in text and "com.visualstudio.code 1.106 (user)" in text
      and "Last checked for updates: " in text and "pinned" in text,
      "Copy details: versions with image and digest, history, changed packages, apps")
_unknown = ud.support_text(ud.gather(lambda c, timeout=0: (1, "")))
ok("Changed packages: none" not in _unknown and "Changed packages: none" in ud.support_text(
    ud.gather(lambda c, timeout=0: (0, json.dumps({"deployments": [{"booted": True, "version": "1"}]}))
              if c[:2] == ["rpm-ostree", "status"] else (1, ""))),
   "Copy details: without an answer from rpm-ostree it does not claim that no packages changed")
ok(ud.nice_when(None) == "" and ud.nice_when(time.time() - 60).startswith(("today at", "yesterday at"))
      and ud.nice_date(1_800_000_000) == "15 Jan 2027", f"dates: today/yesterday, or the day ({ud.nice_date(1_800_000_000)})")

# ============================================ build_files/changes.py ===
loader = importlib.machinery.SourceFileLoader("bugos_changes", str(ROOT / "build_files" / "changes.py"))
ch_mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("bugos_changes", loader))
loader.exec_module(ch_mod)
repo = TMP / "repo"
repo.mkdir()


def git(*args, date: str = "2026-12-01T10:00:00+00:00") -> str:
    e = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t",
             GIT_COMMITTER_EMAIL="t@example.org", GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=e, check=True).stdout.strip()


git("init", "-q", "-b", "main")
shas = []
(repo / "docs").mkdir()
for i, (subject, date, name) in enumerate((
        ("Start", "2026-12-01T10:00:00+00:00", "f.txt"), ("Files: zoom", "2026-12-02T10:00:00+00:00", "f.txt"),
        ("Store: Minecraft Launcher", "2026-12-08T10:00:00+00:00", "f.txt"),
        ("CLAUDE.md: working rules", "2026-12-08T12:00:00+00:00", "CLAUDE.md"),    # not the product: left out
        ("Sound: a lock", "2026-12-09T10:00:00+00:00", "f.txt"),
        ("Explain the lock", "2026-12-09T12:00:00+00:00", "docs/lock.md"),        # only docs: left out
        ("Settings: what is new", "2026-12-10T10:00:00+00:00", "f.txt"))):
    (repo / name).write_text(str(i))
    git("add", name)
    git("commit", "-q", "-m", subject, date=date)
    shas.append(git("rev-parse", "HEAD"))
commits, prev, how = ch_mod.collect(str(repo), shas[-1], {"Labels": {"org.opencontainers.image.revision": shas[1]}})
ok([c["subject"] for c in commits] == ["Settings: what is new", "Sound: a lock", "Store: Minecraft Launcher"]
      and prev == shas[1] and how == "revision",
      "changes.py: the commits since the previous BugOS (its revision label), newest first, only product changes")
ok(not ch_mod.is_product_change("Add a rule to CLAUDE.md", ["system_files/x"])
      and not ch_mod.is_product_change("Test the pages in CI", ["tools/t.py", "system_files/usr/share/bugos/settings-index.json"])
      and ch_mod.is_product_change("Store: fix Claude Desktop's apt source", ["system_files/usr/share/bugos/store.json"]),
      "changes.py: rules, docs, tests and CI are no product changes; an app named Claude in the Store is")
# What a person reads in Settings: what changed, without the kind and the number that commits of BugOS carry (B753).
says = {
    "fix(B746): Win+D shows the desktop, not a black screen": "Win+D shows the desktop, not a black screen",
    "fix(B672, B688): one way to write numbers": "One way to write numbers",
    "fix(X021): Nvidia: the newest kernel": "Nvidia: the newest kernel",
    "feat: a page for captures": "A page for captures",
    "perf(files): a folder with thousands of files opens sooner": "Files: a folder with thousands of files opens sooner",
    "fix(B700)!: the Store's cards": "The Store's cards",
    "fix(B1): bugos-open-link gives an answer": "bugos-open-link gives an answer",
    "Store: Minecraft Launcher": "Store: Minecraft Launcher",
    "Bluetooth: a headset (new) connects: again": "Bluetooth: a headset (new) connects: again",
}
got = {k: ch_mod.for_people(k) for k in says}
ok(got == says, "changes.py: the list says what changed, without 'fix(B746):' in front "
      f"({[(k, v) for k, v in got.items() if v != says[k]]})")
ok(not any(ch_mod.is_product_change(x, ["system_files/x"]) for x in (
      "docs(checks): the reports", "test(image): one name", "chore: tidy", "refactor: no code for it", "ci: a pin",
      "build(deps): a pin", "style: spaces", "fix(B9): test_x waits longer", "fix(B9): tests wait longer"))
      and not ch_mod.is_product_change("fix(B655): the title of the site", ["website/index.html", "e2e/site.spec.ts"])
      and not ch_mod.is_product_change("The reports of this round", ["forge-work/bugs.md"])
      and ch_mod.is_product_change("fix(B9): Test page for a printer", ["system_files/x", "tools/test_print.py"]),
      "changes.py: tests, reports, the website and tidying up are not in the list, whatever is written in front")
commits, prev, how = ch_mod.collect(str(repo), shas[-1], {"Labels": {"org.opencontainers.image.revision": "f" * 40},
                                                         "Created": "2026-12-07T00:00:00Z"})
ok(how == "date" and prev is None and len(commits) == 3,
      f"changes.py: an older image without our label -> the commits since it was built ({how}, {len(commits)})")
commits, prev, how = ch_mod.collect(str(repo), shas[-1], {})
ok(how == "recent" and len(commits) == 5, "changes.py: nothing known about the previous BugOS -> the last commits")
doc = ch_mod.changes_document("2026.12.13", shas[-1], commits, None, how, built="2026-12-13T03:20:00Z")
(TMP / "doc.json").write_text(json.dumps(doc))
ok(ud.read_changes(TMP / "doc.json")["subjects"][0] == "Settings: what is new",
      "changes.py: the file it makes is what Settings reads")
many = {"version": "2026.12.13", "changes": [{"subject": f"Area {i}: " + "x" * 300} for i in range(100)]}
lab = ch_mod.label_text(many, max_bytes=4000)
parsed = ud.parse_label(lab)
ok(len(lab.encode()) <= 4000 and parsed is not None and parsed["more"] == 100 - len(parsed["subjects"])
      and all(len(x) <= ch_mod.SUBJECT_MAX for x in parsed["subjects"]) and parsed["subjects"][0].startswith("Area 0:"),
      f"changes.py: the label stays under 4000 bytes, newest first, and says how many more ({len(lab.encode())} bytes)")
# A big update: everything that changed is counted, also what does not fit in the file or in the label (B753).
big = [{"commit": "c", "date": "d", "subject": f"Area {i}: better"} for i in range(753)]
doc = ch_mod.changes_document("2026.12.24", "c", big, "p", "revision")
(TMP / "big.json").write_text(json.dumps(doc))
inside_notes, label_notes = ud.read_changes(TMP / "big.json"), ud.parse_label(ch_mod.label_text(doc))
ok(len(inside_notes["subjects"]) == ch_mod.MAX_COMMITS and inside_notes["more"] == 753 - ch_mod.MAX_COMMITS
      and len(label_notes["subjects"]) == ch_mod.LABEL_MAX_ITEMS and label_notes["more"] == 753 - ch_mod.LABEL_MAX_ITEMS,
      f"changes.py: 753 changes are 753, in the file ({inside_notes['more']} more) and in the label ({label_notes['more']} more)")
ok(ud.read_changes(cj)["more"] == 0, "changes.json of an older BugOS, without a count: nothing more")
for i in range(ch_mod.MAX_COMMITS + 5):
    git("commit", "-q", "--allow-empty", "-m", f"fix(B{i}): area {i} is better", date="2026-12-11T10:00:00+00:00")
commits, prev, how = ch_mod.collect(str(repo), git("rev-parse", "HEAD"), {"Labels": {"org.opencontainers.image.revision": shas[-1]}})
ok(how == "revision" and len(commits) == ch_mod.MAX_COMMITS + 5 and commits[0]["subject"] == f"Area {ch_mod.MAX_COMMITS + 4} is better",
      f"changes.py: all commits since the previous BugOS are read ({len(commits)}, {commits[0]['subject']})")
out, lab_out = TMP / "out.json", TMP / "label.txt"
r = subprocess.run([sys.executable, str(ROOT / "build_files" / "changes.py"), "--version", "2026.12.13",
                    "--repo", str(TMP / "not-a-repo"), "--previous", "", "--out", str(out), "--label-out", str(lab_out)],
                   capture_output=True, text=True, timeout=60)
ok(r.returncode == 0 and json.loads(out.read_text())["changes"] == [] and ud.parse_label(lab_out.read_text()) is not None,
      "changes.py: no git history at all -> still both files, with an empty list (the build goes on)")
r = subprocess.run([sys.executable, str(ROOT / "build_files" / "changes.py"), "--version", "2026.12.13", "--revision",
                    shas[-1], "--repo", str(repo), "--out", str(out), "--label-out", str(lab_out)],
                   capture_output=True, text=True, timeout=60)
ok(r.returncode == 0 and len(json.loads(out.read_text())["changes"]) == 5
      and ud.parse_label(lab_out.read_text())["version"] == "2026.12.13", "changes.py: the command writes both files")

# ======================================= the workflow and the image ===
wf = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
ok("build_files/changes.py" in wf and 'org.bugos.changes="$(cat /tmp/changes-label)"' in wf
      and 'org.opencontainers.image.revision="${GITHUB_SHA}"' in wf and "fetch-depth: 0" in wf,
      "build.yml: makes the list of changes, labels the image with it and with its commit")
system_sh = (ROOT / "build_files" / "system.sh").read_text(encoding="utf-8")
ok("/usr/share/bugos/changes.json" in system_sh and "/ctx/changes.json" in system_sh,
      "system.sh: puts changes.json in the image (an empty list for a local build)")
ok("build_files/changes.json" in (ROOT / ".gitignore").read_text(encoding="utf-8"),
      ".gitignore: the generated changes.json is not committed")

print(f"{failures} failure(s).")
sys.exit(1 if failures else 0)
