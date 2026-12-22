"""The order of the screens: which one is the main screen, and the kscreen-doctor steps that keep or change it.

Settings > Display (bugos_config_scherm), Project in the quick menu (bugos_quick_tiles) and bugos-scope use this.
Win+P has the same rules in /usr/share/bugos/shell/schermkeuze.js; tools/test_shell.py compares the two. No Qt, no
programs.
"""

from __future__ import annotations

from collections.abc import Container, Iterable

LAST = 1 << 32      # after every number that KWin gives
TO_THE_END = 100    # the highest number that kscreen-doctor takes


def number(output: dict) -> int:
    """The number of a screen from 'kscreen-doctor -j'. The lowest one is the main screen: KWin counts from 0 until the
    screens are changed for the first time, and from 1 after that. Without a number: last."""
    try:
        value = int(output.get("priority"))
    except (TypeError, ValueError, OverflowError):
        return LAST
    return value if value >= 0 else LAST


def with_all_on(number_: int, on: bool) -> tuple[int, bool]:
    """Sort key: the order that KWin has with every screen on, the main one first. After a change only the screens that
    are on are numbered again, one that is off keeps its number: with the same number, the one that is off was first."""
    return number_, on


def steps(names: Iterable[str], on: Container[str]) -> list[str]:
    """The kscreen-doctor steps that give the screens this order, the main one first.

    Not '.primary' or 1, 2, 3: kscreen-doctor numbers the screens that are on again after each step, and skips a step
    when the screen already has that number (libkscreen 6.8, Config::setOutputPriority). After 'Only screen 1' and then
    'Extend' two screens have number 1, so '.primary' did nothing and the names decided which one became the main screen.
    One after the other to the end gives this order from every state. A screen that is off keeps the number it gets."""
    return [f"output.{name}.priority.{TO_THE_END if name in on else place}" for place, name in enumerate(names, 1)]
