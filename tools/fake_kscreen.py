"""Screens that change as they do under KWin 6.8, for the tests: a kscreen-doctor that numbers them as libkscreen does
(src/config.cpp: setOutputPriority and adjustPriorities). A fake that simply gives the chosen screen number 1 hides two
things that happen on a real computer: KWin counts from 0 until the screens are changed for the first time, and '.primary'
does nothing on a screen that already has number 1.

    screens = Screens([output(1, "eDP-1", priority=0), output(2, "HDMI-A-1", priority=1, x=1920)])
    screens.apply(["output.HDMI-A-1.disable"])      one kscreen-doctor call; gives what it prints
    screens.json()                                  what 'kscreen-doctor -j' says
    screens.text()                                  what 'kscreen-doctor -o' says: only the lines with KWin's name for each monitor
    screens.order()                                 KWin's order: the screens that are on, the main one first
    screens.unplug("HDMI-A-1")                      the monitor goes away; screens.plug("HDMI-A-1") brings it back as KWin does

Also as seen with the real programs of 6.8.4: one step that cannot be done, and kscreen-doctor does nothing at all (still
with exit code 0). The numbers of the resolutions ('mode.7') run over all the connected screens and are counted again in
every call. KWin remembers resolution, size, rotation and HDR per monitor, and which screens are on, where and in which order
per set of monitors; it does so at once, so a monitor comes back with the last resolution it was given.
"""

from __future__ import annotations

import copy
import itertools
import json


TURNED = (2, 8)     # on its side
PER_SET = ("enabled", "priority", "pos", "replicationSource")     # what KWin remembers per set of monitors


def output(oid: int, name: str, priority: int, enabled: bool = True, x: int = 0, width: int = 1920,
           height: int = 1080, more: tuple[tuple[int, int, float], ...] = (), hdr: bool | None = None) -> dict:
    """One screen as 'kscreen-doctor -j' gives it. more: the other resolutions it can show (width, height, Hz). hdr: on or
    off; None: it cannot do HDR, and then -j does not name it."""
    size = {"width": width, "height": height}
    color = {} if hdr is None else {"hdr": hdr, "wcg": hdr, "sdr-brightness": 200}
    return color | {"id": oid, "name": name, "type": 7 if name.startswith("eDP") else 0, "connected": True, "enabled": enabled,
            "priority": priority, "pos": {"x": x, "y": 0}, "scale": 1, "rotation": 1, "currentModeId": "1",
            "preferredModes": ["1"], "replicationSource": 0, "size": size,
            "modes": [{"id": str(i), "name": f"{w}x{h}@{round(hz)}", "refreshRate": hz, "size": {"width": w, "height": h}}
                      for i, (w, h, hz) in enumerate([(width, height, 60.0), *more], 1)]}


class Screens:
    def __init__(self, outputs: list[dict]) -> None:
        self.outputs = {o["name"]: copy.deepcopy(o) for o in outputs}
        self.uuids = {o["name"]: f"0000000{i}-0000-4000-8000-000000000000" for i, o in enumerate(outputs, 1)}
        self.away: dict[str, tuple[str, dict]] = {}       # unplugged: {name: (uuid, the screen)}
        self.sets: dict[frozenset, dict[str, dict]] = {}

    def _mode_numbers(self) -> dict[tuple[str, str], str]:
        """{(screen, its own number of a resolution): the number that kscreen-doctor gives it now}."""
        both = [(name, m["id"]) for name, o in self.outputs.items() for m in o["modes"]]
        return {which: str(i) for i, which in enumerate(both, 1)}

    def json(self) -> str:
        number = self._mode_numbers()
        return json.dumps({"outputs": [
            {**o, "currentModeId": number.get((name, o["currentModeId"]), ""),
             "preferredModes": [number[name, i] for i in o["preferredModes"]],
             "modes": [{**m, "id": number[name, m["id"]]} for m in o["modes"]]} for name, o in self.outputs.items()]})

    def text(self) -> str:
        return "".join(f"\x1b[01;32mOutput: \x1b[0;0m{o['id']} {name} {self.uuids[name]}\n\t\x1b[01;32menabled\x1b[0;0m\n"
                       for name, o in self.outputs.items())

    def state(self) -> dict[str, tuple]:
        """Every monitor that is on, by KWin's name for it: resolution, size, rotation, place, what it shows, its place in
        the order and HDR. The others: off."""
        names = {o["id"]: self.uuids[name] for name, o in self.outputs.items()}
        order, now = self.order(), {}
        for name, o in self.outputs.items():
            m = next((m for m in o["modes"] if m["id"] == o["currentModeId"]), {})
            now[self.uuids[name]] = (m.get("name"), m.get("refreshRate"), o["scale"], o["rotation"], o["pos"]["x"], o["pos"]["y"],
                                     names.get(o["replicationSource"], ""), order.index(name),
                                     bool(o.get("hdr") and o.get("wcg"))) if o["enabled"] else ("off",)
        return now

    def _remember(self) -> None:
        self.sets[frozenset(self.uuids.values())] = {
            self.uuids[name]: {k: copy.deepcopy(o[k]) for k in PER_SET} for name, o in self.outputs.items()}

    def _connected(self) -> None:
        """OutputConfigurationStore: other monitors than before. A set that KWin knows gets back what it had; a new one is
        put side by side with everything on."""
        known, x = self.sets.get(frozenset(self.uuids.values())), 0
        for i, (name, o) in enumerate(self.outputs.items()):
            if known is not None:
                o.update(copy.deepcopy(known[self.uuids[name]]))
            else:
                o.update(enabled=True, priority=i, pos={"x": x, "y": 0}, replicationSource=0)
                x += round(o["size"]["width"] / o["scale"])

    def unplug(self, *names: str) -> None:
        self._remember()
        for name in names:
            self.away[name] = (self.uuids.pop(name), self.outputs.pop(name))
        self._connected()

    def plug(self, name: str, connector: str = "") -> None:
        """The monitor that was on 'name' is back, on the same connector or on another one."""
        self._remember()
        uuid, o = self.away.pop(name)
        o["name"] = connector or name
        self.outputs[o["name"]], self.uuids[o["name"]] = o, uuid
        self.outputs = dict(sorted(self.outputs.items(), key=lambda item: item[1]["id"]))
        self._connected()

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

    def apply(self, steps: list[str]) -> str:
        before = copy.deepcopy(self.outputs)
        wrong = self._apply(steps)
        if not wrong and not any(o["enabled"] for o in self.outputs.values()):
            wrong = "applying config failed! Disabling all outputs through configuration changes is not allowed\n"
        if wrong:
            self.outputs = before
        else:
            self._number()
        return wrong

    def _apply(self, steps: list[str]) -> str:
        """The steps one by one; what kscreen-doctor says when one of them cannot be done."""
        numbers = self._mode_numbers()
        for step in steps:
            _output, name, what, *value = step.split(".", 3)
            o = self.outputs.get(name)
            if o is None:
                return f"Output with name or uuid {name} not found.\n"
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
            elif what == "mode":      # by its number, or by '1920x1080@60': then the first one that fits
                m = next((m for m in o["modes"] if value[0] in (numbers[name, m["id"]], m["name"])), None)
                if m is None:
                    return f"Output mode {value[0]} not found.\n"
                o["currentModeId"] = m["id"]
                self._size(o)
            elif what == "scale":
                o["scale"] = float(value[0])
            elif what == "rotation":
                o["rotation"] = {"none": 1, "left": 2, "inverted": 4, "right": 8}[value[0]]
                self._size(o)
            elif what == "mirror":
                if value[0] != "none" and value[0] not in self.outputs:
                    return f"Output with name or uuid {value[0]} not found.\n"
                o["replicationSource"] = 0 if value[0] == "none" else self.outputs[value[0]]["id"]
            elif what == "hdrAndWcg":
                if "hdr" in o:      # a monitor that cannot do it: not a word, and nothing happens
                    o["hdr"] = o["wcg"] = value[0] == "enable"
            else:
                raise ValueError(step)
        return ""

    @staticmethod
    def _size(o: dict) -> None:
        m = next(m for m in o["modes"] if m["id"] == o["currentModeId"])
        w, h = m["size"]["width"], m["size"]["height"]
        o["size"] = {"width": h, "height": w} if o["rotation"] in TURNED else {"width": w, "height": h}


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
