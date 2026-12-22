"""Screens that change as they do under KWin 6.8, for the tests: a kscreen-doctor that numbers them as libkscreen does
(src/config.cpp: setOutputPriority and adjustPriorities). A fake that simply gives the chosen screen number 1 hides two
things that happen on a real computer: KWin counts from 0 until the screens are changed for the first time, and '.primary'
does nothing on a screen that already has number 1.

    screens = Screens([output(1, "eDP-1", priority=0), output(2, "HDMI-A-1", priority=1, x=1920)])
    screens.apply(["output.HDMI-A-1.disable"])      one kscreen-doctor call
    screens.json()                                  what 'kscreen-doctor -j' says
    screens.order()                                 KWin's order: the screens that are on, the main one first
"""

from __future__ import annotations

import copy
import itertools
import json


def output(oid: int, name: str, priority: int, enabled: bool = True, x: int = 0, width: int = 1920,
           height: int = 1080) -> dict:
    """One screen as 'kscreen-doctor -j' gives it."""
    size = {"width": width, "height": height}
    return {"id": oid, "name": name, "type": 7 if name.startswith("eDP") else 0, "connected": True, "enabled": enabled,
            "priority": priority, "pos": {"x": x, "y": 0}, "scale": 1, "rotation": 1, "currentModeId": "1",
            "preferredModes": ["1"], "replicationSource": 0, "size": size,
            "modes": [{"id": "1", "name": f"{width}x{height}@60", "refreshRate": 60.0, "size": dict(size)}]}


class Screens:
    def __init__(self, outputs: list[dict]) -> None:
        self.outputs = {o["name"]: copy.deepcopy(o) for o in outputs}

    def json(self) -> str:
        return json.dumps({"outputs": list(self.outputs.values())})

    def order(self) -> list[str]:
        on = [o for o in self.outputs.values() if o["enabled"]]
        return [o["name"] for o in sorted(on, key=lambda o: o["priority"])]

    def _number(self, keep: dict | None = None) -> None:
        """Config::adjustPriorities: number the screens that are on again from 1, equal ones by name; 'keep' has just got
        its number and is placed as soon as that number is reached."""
        on = [o for o in self.outputs.values() if o["enabled"]]
        following = 1
        for _priority, group in itertools.groupby(sorted(on, key=lambda o: (o["priority"], o["name"])),
                                                  key=lambda o: o["priority"]):
            rest = list(group)
            wait = keep if any(o is keep for o in rest) else None
            rest = [o for o in rest if o is not wait]
            while wait is not None or rest:
                if wait is not None and (wait["priority"] <= following or not rest):
                    wait["priority"], wait = following, None
                else:
                    rest.pop(0)["priority"] = following
                following += 1

    def apply(self, steps: list[str]) -> None:
        for step in steps:
            _output, name, what, *value = step.split(".", 3)
            o = self.outputs[name]
            if what in ("enable", "disable"):
                o["enabled"] = what == "enable"
            elif what in ("primary", "priority"):
                priority = 1 if what == "primary" else int(value[0])
                if o["priority"] != priority:      # setOutputPriority returns at once when it already has that number
                    o["priority"] = priority
                    self._number(o if o["enabled"] else None)
            elif what == "position":
                x, y = value[0].split(",")
                o["pos"] = {"x": int(x), "y": int(y)}
            elif what == "mode":
                o["currentModeId"] = value[0]
            elif what == "scale":
                o["scale"] = float(value[0])
            elif what == "rotation":
                o["rotation"] = {"none": 1, "left": 2, "inverted": 4, "right": 8}[value[0]]
            elif what == "mirror":
                o["replicationSource"] = 0 if value[0] == "none" else self.outputs[value[0]]["id"]
            else:
                raise ValueError(step)
        self._number()


def starts() -> list[list[dict]]:
    """Screens as they can be at the start: two and three, any of them the main one, never changed (from 0) or changed
    before (from 1). A name with a capital sorts before eDP-1, as on every laptop with a monitor."""
    names = ("eDP-1", "DP-1", "HDMI-A-1")
    return [[output(i + 1, name, first + order.index(i), x=1920 * i) for i, name in enumerate(names[:count])]
            for count in (2, 3) for first in (0, 1) for order in itertools.permutations(range(count))]


def main_screen_moves(steps_for, choices: list, starts_: list[list[dict]] | None = None) -> list[str]:
    """Every pair of choices from every start. The main screen has to stay the main one: always when it is on, and again
    when everything is on. steps_for(json, choice) gives the steps for one choice. Returns what went wrong."""
    wrong = []
    for start in starts_ or starts():
        for pair in itertools.product(choices, repeat=2):
            screens = Screens(start)
            main = screens.order()[0]
            for i, choice in enumerate(pair):
                screens.apply(steps_for(screens.json(), choice))
                order = screens.order()
                if main in order and order[0] != main:
                    before = {o["name"]: o["priority"] for o in start}
                    choices_ = " and then ".join(map(str, pair[:i + 1]))
                    wrong.append(f"{before}, {choices_}: the main screen is {order[0]}, not {main}")
                    break
    return wrong
