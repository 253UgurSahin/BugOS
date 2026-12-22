"""Put the screens back as they were when nobody keeps a new display setting ('Keep this display?', Settings > Display).

Who does it:
- Settings itself, when the question closes or its 15 seconds are over (bugos_config_scherm.scherm_terug);
- a timer of systemd, when Settings is gone by then (bugos_config_scherm.vangnet_aan): bugos-display-revert NAME LINE...;
- the next sign-in, when the computer went off or you signed out meanwhile (bugos-display-revert.service, pulled in by
  plasma-workspace.target): bugos-display-revert without arguments. KWin keeps a new resolution at once, so without this a
  screen that stayed black is black again after the restart, and the question does not come back.

A monitor often goes away exactly now: the picture is wrong, so you pull its cable. What goes back then follows from what KWin
remembers (6.8, OutputConfigurationStore):
- resolution, scale, rotation and HDR per monitor, also of one that is away: these go back as soon as that monitor is
  there;
- which screens are on, duplicated, where and in which order per set of monitors: these go back when all of them are there.
So the program does what it can and waits for the rest.

What goes back is a list of lines, the same on the command line and in ~/.local/state/bugos/display-revert/NAME:
    output.eDP-1.mode.1920x1200@60   how a screen was: a step for kscreen-doctor (bugos_config_scherm.stappen_herstel)
    monitor.eDP-1.UUID               which monitor that was, by KWin's own name for it; the same on another connector
    done.eDP-1                       this one went back: what is changed there since then is somebody's choice, and stays

No Qt. Journal: journalctl -t bugos-display.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

import bugos_config as _c
import bugos_config_scherm as _s
from bugos_display_hdr import log

PROGRAM = "/usr/libexec/bugos-display-revert"
TRIES = 5                # so often in a row it tries something that KWin refuses
FIRST, LAST = 2, 64      # seconds between two looks: longer and longer, until a monitor is connected or disconnected
KEEP = 30 * 86400        # seconds: a monitor that stays away longer is not waited for any more
PER_MONITOR = ("mode", "rotation", "scale", "hdrAndWcg")      # the rest KWin remembers per set of monitors
_NAME = re.compile(r"bugos-scherm-terug-[0-9-]+")
_EXTRA = re.compile(r"monitor\.(?!-)[A-Za-z0-9_-]+\.[A-Za-z0-9-]{1,64}|done\.(?!-)[A-Za-z0-9_-]+")


def valid(line: str) -> bool:
    return isinstance(line, str) and (_s.geldige_herstel(line) or _EXTRA.fullmatch(line) is not None)


def _monitors() -> dict[str, str]:
    """{connector: KWin's name for the monitor on it}. Only 'kscreen-doctor -o' shows that name, -j does not."""
    if _c.VOORBEELD:
        return {}
    code, out = _c.draai("kscreen-doctor", "-o", timeout=_s.KSCREEN_TIJD)
    out = re.sub(r"\x1b\[[0-9;]*m", "", out)
    return dict(re.findall(r"^Output: \d+ (\S+) (\S+)$", out, re.MULTILINE)) if code == 0 else {}


def monitor_lines() -> list[str]:
    """Which monitor is on which connector now: goes with the steps of stappen_herstel."""
    return [line for line in (f"monitor.{connector}.{uuid}" for connector, uuid in _monitors().items()) if valid(line)]


class Revert:
    """How the screens were, and which of them went back already."""

    def __init__(self, lines: list[str]) -> None:
        self.steps = [line for line in lines if line.startswith("output.")]
        self.monitors = dict(line.split(".")[1:] for line in lines if line.startswith("monitor."))
        self.done = {line.split(".")[1] for line in lines if line.startswith("done.")}
        self.finished = False
        self._failed = 0

    def lines(self) -> list[str]:
        return [*self.steps, *(f"monitor.{name}.{uuid}" for name, uuid in self.monitors.items()),
                *(f"done.{name}" for name in sorted(self.done))]

    def _where(self, screens: list) -> dict[str, str]:
        """{the connector then: the connector its monitor is on now}, without the monitors that are away."""
        here = {s.naam: s.naam for s in screens}
        at = {uuid: connector for connector, uuid in (_monitors() if self.monitors and here else {}).items()}
        found = {}
        for name in {_s._ontleed(step)[0] for step in self.steps}:
            uuid = self.monitors.get(name) if at else None
            found[name] = here.get(at.get(uuid) if uuid else name)      # without KWin's name for it: by connector
        return {name: connector for name, connector in found.items() if connector}

    @staticmethod
    def _sides(screens: list, steps: list[str]) -> list[str]:
        """The places when a screen got another size than it had: every screen on the side where it was, without a gap and
        not over each other."""
        then = _s._na(screens, _s._mode_numbers(steps, screens))
        by = {s.naam: s for s in then}
        for step in steps:
            name, kind, value = _s._ontleed(step)
            if kind == "aan":
                by[name].aan = value == "ja"
            elif kind == "position":
                by[name].x, by[name].y = (int(v) for v in value.split(","))
            elif kind == "mirror":
                by[name].kopie_van = by[value].id if value in by else 0
        places = _s._indeling(then, {s.naam: _s.huidige_kant(then, s.naam) for s in then})
        return [f"output.{name}.position.{x},{y}" for name, (x, y) in places.items()]

    def once(self) -> bool:
        """Put back what can go back now. True when that worked; 'finished' says whether that was everything."""
        screens = _s.beeldschermen() or []
        where = self._where(screens)
        if not where:
            return False      # no monitor at all, or KWin does not answer
        lit = {s.naam for s in screens if s.aan}
        parts = [(step, *_s._ontleed(step)) for step in self.steps]
        away = {name for _step, name, _kind, _value in parts} - where.keys()
        now, kept, went = [], [], set()
        for step, name, kind, value in parts:
            if name in away:
                continue
            step = f"output.{where[name]}" + step[len(f"output.{name}"):]
            if kind not in PER_MONITOR:
                if not away:
                    now.append(f"output.{where[name]}.mirror.{where[value]}" if kind == "mirror" and value in where else step)
            elif name in self.done:
                kept.append(step)
            elif not away or where[name] in lit:
                now.append(step)
                went.add(name)
        again = _s._na(screens, _s._mode_numbers(kept, screens))
        resized = any((a.stand_id, a.draai, a.schaal) != (b.stand_id, b.draai, b.schaal) for a, b in zip(again, screens))
        # The old places only fit all the monitors with the size that they had.
        if away:
            now += _s.plekken_na(screens, _s._mode_numbers(now, screens))      # the others move up, as after every change
        elif resized:
            now = [step for step in now if ".position." not in step] + self._sides(screens, now)
        ok = _s.pas_toe(now, herstel=True, nu=screens)
        self._failed = 0 if ok else self._failed + 1
        if ok:
            self.done |= went
        elif self._failed < TRIES:
            return False
        else:
            log(f"going back: gave up on {', '.join(sorted(where.values()))} after {TRIES} tries", warning=True)
            self.done |= where.keys()
        self.finished = not away
        return ok


# ------------------------------------------------------------------------------------------ after a restart ---

def _folder() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "bugos" / "display-revert"


def save(name: str, lines: list[str]) -> None:
    """Keep what has to go back, also for after a restart. On the disk at once: with a black screen the power button comes
    next. When this fails (a full disk), the timer still has it all on its command line."""
    folder = _folder()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        new = folder / f".{name}"
        with open(new, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, folder / name)
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as e:
        log(f"going back: could not keep it for after a restart: {e}", warning=True)


def forget(name: str) -> bool:
    """The new display stays, or everything went back. False when it could not be forgotten: then it goes back at the next
    sign-in."""
    try:
        (_folder() / name).unlink(missing_ok=True)
        return True
    except OSError as e:
        log(f"going back: could not remove {name}: {e}", warning=True)
        return False


def left() -> list[tuple[str, list[str]]]:
    """What an earlier session left, the oldest first."""
    for path in _folder().glob(".bugos-scherm-terug-*"):
        forget(path.name)      # half a file: the computer went off while it was written
    found = []
    for path in _folder().glob("bugos-scherm-terug-*"):
        try:
            changed, lines = path.stat().st_mtime, path.read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        if time.time() - changed > KEEP or not lines or not all(map(valid, lines)):
            forget(path.name)
        else:
            found.append((changed, path.name, lines))
    return [(name, lines) for _changed, name, lines in sorted(found)]


# --------------------------------------------------------------------------------------------- the program ---

def _connected() -> set[str]:
    """The connectors with a monitor, as the kernel sees them: cheap enough to look every few seconds."""
    found = set()
    for path in (Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "drm").glob("card*-*/status"):
        try:
            if path.read_text().strip() == "connected":
                found.add(path.parent.name)
        except OSError:
            pass
    return found


def _wait(pause: int) -> int:
    """Wait 'pause' seconds, or until a monitor is connected or disconnected. Returns the next pause."""
    before, end = _connected(), time.monotonic() + pause
    while time.monotonic() < end:
        time.sleep(FIRST)
        if _connected() != before:
            return FIRST
    return min(pause * 2, LAST)


def run(todo: dict[str, Revert]) -> None:
    """Go on until everything went back."""
    pause = FIRST
    while True:
        for name, revert in list(todo.items()):
            before = set(revert.done)
            revert.once()
            if revert.done != before:
                log(f"going back: {', '.join(sorted(revert.done - before))} as before"
                    + ("" if revert.finished else "; the rest waits until it is connected again"))
            if revert.finished:
                forget(name)
                del todo[name]
            elif revert.done != before:
                save(name, revert.lines())
        if not todo:
            return
        pause = _wait(pause)


def main(argv: list[str]) -> int:
    """bugos-display-revert NAME LINE... (the timer) or without arguments (at sign-in: what an earlier session left)."""
    items = [(argv[0], argv[1:])] if argv else left()
    todo = {name: Revert(lines) for name, lines in items if _NAME.fullmatch(name) and lines and all(map(valid, lines))}
    if len(todo) != len(items):
        log("going back: a list that BugOS did not make; nothing done", warning=True)
    run(todo)
    return 0
