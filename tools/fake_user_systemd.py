"""Your own systemd (systemctl --user), for the tests: the calls with which Task Manager gives a program more or less of
the processor, on the fake /proc and /sys of a test. A stand-in that says yes to everything hides what goes wrong on a real
computer, so this one does what systemd 259 of the image does:

    systemd = UserSystemd(proc, sys)
    systemd.unit("app.slice/app-firefox-1.scope")       this unit is there, with the usual weight (cpu.weight, 100)
    systemd.run(["systemctl", "--user", ...], 15)       one call, as bugos_tasks.Commands.run: (exit code, what it said)
    systemd.calls                                       the calls so far, in short
    systemd.sound("app-firefox-1.scope")                Fedora's uresourced: a program that plays sound gets 300 ...
    systemd.sound("app-firefox-1.scope", False)         ... and 100 when the sound stops
    systemd.meanwhile = [function, ...]                 what happens on the computer during the next calls, one each

- One process in the list that is gone, and StartTransientUnit and AttachProcessesToUnit do nothing at all.
- AttachProcessesToUnit only works for a unit with Delegate.
- A weight file that is read-only stays as it is, and systemd does not say so.
- 'CPUWeight=' gives the usual weight again.
"""

from __future__ import annotations

import os
from pathlib import Path

MANAGER = ["org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager"]


class UserSystemd:
    def __init__(self, proc: Path, sys_map: Path, uid: int | None = None) -> None:
        uid = os.getuid() if uid is None else uid
        self.proc, self.cgroups = proc, sys_map / "fs" / "cgroup"
        self.manager = f"/user.slice/user-{uid}.slice/user@{uid}.service"
        self.places: dict[str, str] = {}     # the name of a unit -> its cgroup
        self.delegated: set[str] = set()
        self.calls: list[str] = []
        self.meanwhile: list = []
        self.controller = True               # False: a kernel without the processor controller, so no cpu.weight
        self.stopped = False                 # (as bugos_tasks.Commands)

    def unit(self, place: str, weight: int = 100) -> str:
        """A unit (its place under the user's systemd) with a weight; gives its cgroup."""
        name = place.rsplit("/", 1)[-1]
        self.places[name] = f"{self.manager}/{place}"
        file = self.weight_file(name)
        file.parent.mkdir(parents=True, exist_ok=True)
        if self.controller:
            file.write_text(f"{weight}\n")
        return self.places[name]

    def weight_file(self, name: str) -> Path:
        return self.cgroups / self.places[name].lstrip("/") / "cpu.weight"

    def weight(self, name: str) -> int:
        return int(self.weight_file(name).read_text())

    def weigh(self, name: str, weight: int) -> None:
        file = self.weight_file(name)
        if file.exists() and file.stat().st_mode & 0o200:   # (root could write it all the same; your own systemd is not root)
            file.write_text(f"{weight}\n")

    def sound(self, name: str, playing: bool = True) -> None:
        self.weigh(name, 300 if playing else 100)

    def gone(self, numbers: list[str]) -> bool:
        return any(not (self.proc / n / "stat").exists() for n in numbers)

    def put(self, numbers: list[str], name: str) -> None:
        for n in numbers:
            (self.proc / n / "cgroup").write_text(f"0::{self.places[name]}\n")

    def run(self, command: list[str], timeout: float = 0) -> tuple[int, str]:
        if self.meanwhile:
            self.meanwhile.pop(0)()
        asked = command[1:]
        if asked[:3] == ["--user", "set-property", "--runtime"]:
            name, value = asked[3:]
            self.calls.append(f"{name} {value}")
            if name not in self.places:
                return 1, f"Failed to set unit properties on {name}: Unit {name} not found."
            what, _, number = value.partition("=")
            if what != "CPUWeight" or not (number == "" or 1 <= int(number) <= 10000):
                return 1, f"Failed to parse {value}"
            self.weigh(name, int(number or 100))
            return 0, ""
        if asked[:5] == ["--user", "call", *MANAGER]:
            method, _signature, name, *rest = asked[5:]
            return (self.start if method == "StartTransientUnit" else self.attach)(name, rest)
        return 1, f"not known here: {' '.join(command)}"

    def start(self, name: str, rest: list[str]) -> tuple[int, str]:
        _mode, count, *rest = rest
        given = {}
        for _ in range(int(count)):
            what, kind, *rest = rest
            number = int(rest.pop(0)) if kind.startswith("a") else 1
            given[what], rest = rest[:number], rest[number:]
        self.calls.append(f"start {name} {' '.join(given['PIDs'])} {given['CPUWeight'][0]}")
        if rest != ["0"]:
            return 1, f"Call failed: not the right number of arguments ({rest})"
        if name in self.places:
            return 1, f"Call failed: Unit {name} was already loaded or has a fragment file."
        if self.gone(given["PIDs"]):
            return 1, "Call failed: Failed to set unit properties: No such process"
        self.unit(f"{given['Slice'][0]}/{name}", int(given["CPUWeight"][0]))
        if given.get("Delegate") == ["true"] or given.get("DelegateControllers"):
            self.delegated.add(name)
        self.put(given["PIDs"], name)
        return 0, 'o "/org/freedesktop/systemd1/job/36"'

    def attach(self, name: str, rest: list[str]) -> tuple[int, str]:
        _subgroup, _count, *numbers = rest
        self.calls.append(f"attach {name} {' '.join(numbers)}")
        if name not in self.places:
            return 1, f"Call failed: Unit {name} not loaded."
        if name not in self.delegated:
            return 1, "Call failed: Process migration not available on non-delegated units."
        if self.gone(numbers):
            return 1, "Call failed: No such process"
        self.put(numbers, name)
        return 0, ""
