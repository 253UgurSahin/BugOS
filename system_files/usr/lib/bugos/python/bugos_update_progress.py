"""Progress of a running BugOS update, without Qt.

'bugos-updates nu' (root, through pkexec) sends what 'rpm-ostree upgrade' and 'flatpak update' print through
/usr/libexec/bugos-update-progress. That passes every byte on unchanged (Settings still reads the output to say how it
went) and keeps a small state file up to date:

    /run/bugos-update/progress.json   (root writes it, everyone can read it; /run is gone after a restart)

Settings reads that file twice a second while the update runs. Because the state is in a file and not only in the
pipe to Settings, Settings can be closed and opened again, or the update can be started from the notification, and
the Updates page still picks up the running update and shows how far it is.

Why parse rpm-ostree's output and not use its D-Bus API or 'bootc upgrade --progress-fd': BugOS keeps 'rpm-ostree
upgrade' as the one proven way to update (the go-back logic, signed images and the error messages in Settings all
build on it). Its transaction signals (PercentProgress, DownloadProgress) only reach the client that started the
transaction over a private connection, and bootc's --progress-fd is a hidden, unstable option that refuses systems
with rpm-ostree changes. What rpm-ostree prints for a container image is stable and readable:

    Pulling manifest: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest
    Importing: ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest (digest: sha256:4f1c...)
    ostree chunk layers already present: 51
    ostree chunk layers needed: 14 (708.8 MB)
    custom layers needed: 3 (1.1 GB)
    [0/17] Fetching ostree chunk sha256:9b2d7c37d65 (114.9 MB)... done
    ...
    Staging deployment... done
    Changes queued for next boot. Run "systemctl reboot" to start a reboot

That gives the real total size and a done/not done per layer, so the percentage is weighted by bytes. On a terminal
rpm-ostree also draws a bar with a percentage inside a layer (with carriage returns); the parser understands that too,
so whatever form the output takes, the bar only moves forward. Anything it does not recognise is simply passed on.

The parsing is tested with captured sample outputs in tools/test_update_progress.py.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from bugos_base import t

STATE_FILE = Path("/run/bugos-update/progress.json")


def state_file() -> Path:
    """Where the progress is (BUGOS_UPDATE_PROGRESS: for the tests; read every time, not once at import)."""
    return Path(os.environ.get("BUGOS_UPDATE_PROGRESS") or STATE_FILE)

STATE_VERSION = 1
# A 'running' state that has not changed for this long belongs to an update that is gone (the computer slept for a
# day, or the tracker was killed together with rpm-ostree): not running any more.
STALE_AFTER = 6 * 3600
# How often the tracker writes the file at most (a layer that finishes or a new step is written at once).
WRITE_EVERY = 0.5
# The last lines of output kept in the state, for 'Details' when an update that Settings picked up did not work.
TAIL_LINES = 40

STEPS = ("prepare", "check", "download", "install", "apps")

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\x1b[()][A-Za-z0-9]")
_SIZE = r"(\d+(?:[.,]\d+)?)\s*([kKMGT]i?B|bytes?|B)"
_NEEDED = re.compile(r"\blayers needed:\s*(\d+)(?:\s*\(" + _SIZE + r"\))?", re.I)
_PRESENT = re.compile(r"\blayers already present:\s*(\d+)", re.I)
_FETCH = re.compile(r"\bFetching\s+(?:ostree\s+chunk|layer|chunk)\s+(?:sha256:)?([0-9a-f]{6,64})?[^\n(]*"
                     r"(?:\(" + _SIZE + r"\))?(?P<rest>.*)$", re.I)
_COUNTER = re.compile(r"\[(\d+)/(\d+)\]")
_PERCENT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?%")
_OF_BYTES = re.compile(_SIZE + r"\s*/\s*" + _SIZE)
_INSTALL = re.compile(r"^(Staging deployment|Checking out tree|Writing OSTree commit|Committing|"
                      r"Merging|Deploying|Copying /etc|Bootloader updated|Pruning|Freed:|Computing|"
                      r"Resolving dependencies|Applying|Generating initramfs|Running pre scripts|Running post scripts|"
                      r"Relabeling|Processing packages|Preparing pkg txn)", re.I)
_RECEIVING = re.compile(r"^Receiving (?:objects|metadata objects|delta parts)", re.I)
_FLATPAK_ITEM = re.compile(r"^\s*(?:Updating|Installing|Updating to)\s+(?:\d+/\d+\S*\s+)?"
                           r"(?:(?:app|runtime)/)?([A-Za-z][\w-]*(?:\.[\w-]+)+)", re.I)


def size_bytes(number: str, unit: str) -> int:
    """'114.9', 'MB' -> 114900000. GLib and rpm-ostree write sizes in powers of 1000 (MB); 'MiB' is 1024."""
    try:
        n = float(number.replace(",", "."))
    except ValueError:
        return 0
    u = unit.lower()
    if u.startswith("byte") or u == "b":
        return int(n)
    power = "kmgt".index(u[0]) + 1
    return int(n * (1024 if "i" in u else 1000) ** power)


def _now() -> float:
    return time.time()


class Tracker:
    """Reads an update's output piece by piece (feed) and keeps what it means (state)."""

    def __init__(self, state: dict | None = None, now=_now):
        self.now = now
        s = dict(state or {})
        self.state: dict = {
            "version": STATE_VERSION, "pid": s.get("pid") or os.getpid(), "state": s.get("state") or "running",
            "started": s.get("started") or now(), "updated": now(), "step": s.get("step") or "prepare",
            "bytes_total": int(s.get("bytes_total") or 0), "bytes_done": int(s.get("bytes_done") or 0),
            "layers_total": int(s.get("layers_total") or 0), "layers_done": int(s.get("layers_done") or 0),
            "layers_cached": int(s.get("layers_cached") or 0), "fraction": 0.0, "item": s.get("item") or "",
            "download_started": s.get("download_started"), "result": s.get("result") or "", "tail": list(s.get("tail") or []),
        }
        self._current_size = 0      # the size of the layer being fetched now (0: not known, or none)
        self._current_open = False  # a 'Fetching' line without its 'done' yet
        self._partial = ""          # the end of the output that has no line end yet
        self._changed_at_once = False
        self._current_id: str | None = None   # the counter ([3/17]) or the hash of the layer being fetched

    # ---------------------------------------------------------------- reading ---
    def feed(self, text: str) -> None:
        """Some output: whole lines, part of a line, or several lines with carriage returns in between."""
        text = self._partial + text
        pieces = re.split(r"\r\n|\n|\r", text)
        self._partial = pieces.pop()
        for piece in pieces:
            self.line(piece, ended=True)
        if self._partial:
            # A terminal bar is redrawn with \r and never ends with a line end: read it already, keep it for later.
            self.line(self._partial, ended=False)

    def flush(self) -> None:
        if self._partial:
            self.line(self._partial, ended=True)
            self._partial = ""

    def line(self, raw: str, ended: bool = True) -> None:
        s = self.state
        text = _ANSI.sub("", raw).strip()
        if not text:
            return
        if ended:
            s["tail"] = (s["tail"] + [text[:300]])[-TAIL_LINES:]
        low = text.lower()
        if s["step"] == "apps":
            m = _FLATPAK_ITEM.match(text)
            if m:
                s["item"] = m.group(1)
            return
        if low.startswith("pulling manifest") or low.startswith("checking for updates") or low.startswith("pulling"):
            self._step("check")
            return
        if low.startswith("importing:") or low.startswith("importing image"):
            self._step("download")
            return
        m = _PRESENT.search(text)
        if m and ended:
            s["layers_cached"] += int(m.group(1))
        m = _NEEDED.search(text)
        if m:
            if ended:
                s["layers_total"] += int(m.group(1))
                if m.group(2):
                    s["bytes_total"] += size_bytes(m.group(2), m.group(3))
            self._step("download")
            return
        m = _FETCH.search(text)
        if m:
            self._fetch(m, ended)
            return
        if _RECEIVING.match(text):
            self._step("download")
            self._percent_in(text)
            return
        if "no upgrade available" in low or low.startswith("no changes in"):
            s["result"] = "uptodate"
            return
        if "changes queued for next boot" in low or 'run "systemctl reboot"' in low:
            self._close_layer()
            s["result"] = "staged"
            self._step("install")
            return
        if _INSTALL.match(text):
            self._close_layer()
            self._step("install")
            return
        if s["step"] == "download" and self._current_open:
            self._percent_in(text)

    def _fetch(self, m, ended: bool) -> None:
        s = self.state
        self._step("download")
        counter = _COUNTER.search(m.string)
        size = size_bytes(m.group(2), m.group(3)) if m.group(2) else 0
        rest = m.group("rest") or ""
        ident = counter.group(1) if counter else m.group(1)
        new_layer = not self._current_open or (ident is not None and ident != self._current_id)
        if self._current_open and new_layer:
            self._close_layer()   # the next layer started without a 'done' for this one: this one is done
        if new_layer:
            self._current_open, self._current_size, self._current_id, s["fraction"] = True, size, ident, 0.0
            if counter and int(counter.group(2)) > s["layers_total"]:
                s["layers_total"] = int(counter.group(2))
        elif size and not self._current_size:
            self._current_size = size
        if ended and re.search(r"\.\.\.\s*done\b|\bdone\s*$", rest, re.I):
            self._close_layer()
        else:
            self._percent_in(rest)

    def _percent_in(self, text: str) -> None:
        """A percentage or 'x MB/y MB' inside the layer being fetched (a terminal bar): how far that layer is."""
        frac = None
        b = _OF_BYTES.search(text)
        if b:
            done, total = size_bytes(b.group(1), b.group(2)), size_bytes(b.group(3), b.group(4))
            if total > 0:
                frac = done / total
                if not self._current_size:
                    self._current_size = total
        else:
            p = _PERCENT.search(text)
            if p:
                frac = float(p.group(1)) / 100
        if frac is not None and 0 <= frac <= 1 and frac >= self.state["fraction"]:
            self.state["fraction"] = frac

    def _close_layer(self) -> None:
        if not self._current_open:
            return
        s = self.state
        s["layers_done"] += 1
        s["bytes_done"] += self._current_size
        if s["bytes_total"] and s["bytes_done"] > s["bytes_total"]:
            s["bytes_total"] = s["bytes_done"]
        if s["layers_total"] and s["layers_done"] > s["layers_total"]:
            s["layers_total"] = s["layers_done"]
        self._current_open, self._current_size, s["fraction"] = False, 0, 0.0
        self._changed_at_once = True

    def _step(self, step: str) -> None:
        s = self.state
        # Never back: a stray 'Pulling' line during the download does not make the bar jump to 'looking'.
        if step in STEPS and STEPS.index(step) > STEPS.index(s["step"]):
            if s["step"] == "download":
                self._close_layer()
            s["step"] = step
            self._changed_at_once = True
            if step == "download" and not s.get("download_started"):
                s["download_started"] = self.now()

    def set_step(self, step: str) -> None:
        """The caller (bugos-updates) says which part starts now (the apps after the system)."""
        self.flush()
        if step == "apps":
            self._close_layer()
            self.state["item"] = ""
        self._step(step)

    # -------------------------------------------------------------- figures ---
    def snapshot(self) -> dict:
        s = dict(self.state)
        s["updated"] = self.now()
        s["percent"] = percent(s, self._current_size)
        s["eta"] = eta(s, self._current_size, s["updated"])
        s["current_size"] = self._current_size
        return s

    def changed_at_once(self) -> bool:
        c, self._changed_at_once = self._changed_at_once, False
        return c


def percent(s: dict, current_size: int = 0) -> float | None:
    """How far the download is, 0..100, or None when we cannot tell (no sizes and no layers known)."""
    frac = float(s.get("fraction") or 0)
    if s.get("bytes_total"):
        done = s.get("bytes_done", 0) + current_size * frac
        return max(0.0, min(100.0, 100.0 * done / s["bytes_total"]))
    if s.get("layers_total"):
        return max(0.0, min(100.0, 100.0 * (s.get("layers_done", 0) + frac) / s["layers_total"]))
    return None


def eta(s: dict, current_size: int, now: float) -> float | None:
    """Seconds left for the download, from how fast it went so far. None until there is enough to go on."""
    if s.get("step") != "download" or not s.get("bytes_total") or not s.get("download_started"):
        return None
    passed = now - float(s["download_started"])
    done = s.get("bytes_done", 0) + current_size * float(s.get("fraction") or 0)
    if passed < 5 or done <= 0:
        return None
    left = max(0, s["bytes_total"] - done)
    return left / (done / passed)


# ============================================================= the state file ===

def write_state(state: dict, path: Path | None = None) -> bool:
    """Write the state for everyone to read: a new file next to it, then in its place (never half a file)."""
    path = path or state_file()
    try:
        path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".progress-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f)
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return True
    except OSError:
        return False


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:   # a process of root: it is there, we may just not signal it
        return True
    except (OSError, ValueError, TypeError):
        return False


def read_state(path: Path | None = None, now: float | None = None) -> dict | None:
    """The state of the last update since the computer started, or None. A 'running' update whose process is gone
    (or that has not moved for hours) comes back as 'interrupted'."""
    try:
        s = json.loads((path or state_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(s, dict) or s.get("version") != STATE_VERSION or s.get("state") not in (
            "running", "done", "failed", "interrupted"):
        return None
    now = time.time() if now is None else now
    if s["state"] == "running" and (not _alive(s.get("pid")) or now - float(s.get("updated") or 0) > STALE_AFTER):
        s["state"] = "interrupted"
    return s


def running(path: Path | None = None) -> dict | None:
    s = read_state(path)
    return s if s is not None and s["state"] == "running" else None


# ============================================================ in plain words ===

def nice_size(n: float) -> str:
    """412000000 -> '412 MB', 1100000000 -> '1.1 GB' (powers of 1000, like rpm-ostree and Files)."""
    n = float(n or 0)
    for unit, power in (("GB", 3), ("MB", 2), ("kB", 1)):
        if n >= 1000 ** power:
            v = n / 1000 ** power
            return f"{v:.1f} {unit}" if v < 10 else f"{v:.0f} {unit}"
    return f"{n:.0f} B"


def nice_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return t("minder dan een minuut", "less than a minute")
    minutes = round(seconds / 60)
    if minutes < 60:
        return t(f"{minutes} min", f"{minutes} min")
    hours, rest = divmod(minutes, 60)
    return t(f"{hours} uur {rest} min", f"{hours} h {rest} min") if rest else t(f"{hours} uur", f"{hours} h")


STEP_NUMBER = {"prepare": 1, "check": 1, "download": 1, "install": 2, "apps": 3, "own": 4}


def step_title(step: str) -> str:
    return {
        "prepare": t("Voorbereiden…", "Getting ready…"),
        "check": t("Zoeken naar de nieuwe versie…", "Looking for the new version…"),
        "download": t("De nieuwe BugOS downloaden…", "Downloading the new BugOS…"),
        "install": t("De nieuwe versie klaarzetten voor de volgende start…",
                     "Setting up the new version for the next start…"),
        "apps": t("Apps bijwerken…", "Updating apps…"),
        "own": t("Je eigen apps bijwerken…", "Updating your own apps…"),
    }.get(step, t("Bezig met updaten…", "Updating…"))


def describe(s: dict, now: float | None = None, steps: int = 4) -> dict:
    """What the Updates page shows for a running update: title, a detail line, a time line, the step ('Step 1 of 4')
    and the percentage for the bar (None = a busy bar: we cannot tell how far)."""
    now = time.time() if now is None else now
    step = s.get("step") or "prepare"
    pct = s.get("percent") if step in ("download",) else None
    detail = ""
    if step == "download":
        if s.get("bytes_total"):
            done = s.get("bytes_done", 0) + (s.get("current_size") or 0) * float(s.get("fraction") or 0)
            detail = t(f"{nice_size(done)} van {nice_size(s['bytes_total'])}",
                       f"{nice_size(done)} of {nice_size(s['bytes_total'])}")
        if s.get("layers_total"):
            delen = t(f"deel {min(s.get('layers_done', 0) + 1, s['layers_total'])} van {s['layers_total']}",
                      f"part {min(s.get('layers_done', 0) + 1, s['layers_total'])} of {s['layers_total']}")
            detail = f"{detail} · {delen}" if detail else delen
    elif step == "apps" and s.get("item"):
        detail = s["item"]
    elif step == "install":
        detail = t("Je kunt gewoon doorwerken.", "You can keep working.")
    when = ""
    started = s.get("started")
    if started:
        when = t(f"Bezig sinds {nice_duration(now - float(started))}", f"Running for {nice_duration(now - float(started))}")
        if s.get("eta") is not None and s["eta"] < 60:
            when += t(" · bijna klaar", " · almost done")
        elif s.get("eta") is not None:
            left = nice_duration(s["eta"])
            when += t(f" · nog ongeveer {left}", f" · about {left} left")
    nr = STEP_NUMBER.get(step, 1)
    return {"title": step_title(step), "detail": detail, "time": when, "percent": pct,
            "step": t(f"Stap {nr} van {steps}", f"Step {nr} of {steps}")}


# =================================================================== the tool ===

def track(path: Path, step: str | None, src=None, dst=None, now=_now) -> int:
    """Pass the output on unchanged (dst) and keep the state file up to date. Nothing here may ever stop the update:
    when Settings is gone (dst broken), reading goes on; when parsing fails, it only passes on."""
    src = src if src is not None else sys.stdin.buffer
    dst = dst if dst is not None else sys.stdout.buffer
    tracker = None
    try:
        tracker = Tracker(read_state(path), now=now)
        tracker.state["state"] = "running"
        if step:
            tracker.set_step(step)
        write_state(tracker.snapshot(), path)
    except Exception:  # noqa: BLE001  (never in the way of the update)
        tracker = None
    written = now()
    out_ok = True
    read = getattr(src, "read1", None) or src.read
    while True:
        try:
            chunk = read(65536)
        except OSError:
            break
        if not chunk:
            break
        if out_ok:
            try:
                dst.write(chunk)
                dst.flush()
            except (OSError, ValueError):
                out_ok = False   # Settings is gone: keep reading, or rpm-ostree would get a broken pipe
        if tracker is None:
            continue
        try:
            tracker.feed(chunk.decode("utf-8", errors="replace"))
            if tracker.changed_at_once() or now() - written >= WRITE_EVERY:
                write_state(tracker.snapshot(), path)
                written = now()
        except Exception:  # noqa: BLE001
            tracker = None
    if tracker is not None:
        try:
            tracker.flush()
            write_state(tracker.snapshot(), path)
        except Exception:  # noqa: BLE001
            pass
    return 0


def start(path: Path, pid: int) -> int:
    """A new update begins: a fresh state (the one of an earlier update today is replaced)."""
    tracker = Tracker({"pid": pid})
    write_state(tracker.snapshot(), path)
    return 0


def finish(path: Path, code: int, result: str = "") -> int:
    s = read_state(path) or Tracker().snapshot()
    s["state"] = "done" if code == 0 else "failed"
    s["code"] = code
    if result:
        s["result"] = result
    s["updated"] = s["finished"] = time.time()
    s["eta"] = None
    write_state(s, path)
    return 0


def main(argv: list[str]) -> int:
    """bugos-update-progress start FILE PID | track FILE [STEP] | finish FILE CODE [RESULT]"""
    if len(argv) >= 2 and argv[0] == "track":
        return track(Path(argv[1]), argv[2] if len(argv) > 2 else None)
    try:
        if len(argv) >= 3 and argv[0] == "start":
            return start(Path(argv[1]), int(argv[2]))
        if len(argv) >= 3 and argv[0] == "finish":
            return finish(Path(argv[1]), int(argv[2]), argv[3] if len(argv) > 3 else "")
    except (OSError, ValueError):
        return 1
    print("Usage: bugos-update-progress start FILE PID | track FILE [STEP] | finish FILE CODE [RESULT]", file=sys.stderr)
    return 2
