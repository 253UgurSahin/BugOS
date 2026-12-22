#!/usr/bin/env python3
"""A stand-in for kwriteconfig6 in the tests that keeps the value, as the real one does: in the user's own file
($XDG_CONFIG_HOME, or ~/.config). BugOS looks there whether a setting was really saved (bugos_config.kde_saved), so a
stand-in that only says yes is a full disk.

In a test:     fake_kconfig.save(("kwriteconfig6", "--file", "kwinrc", "--group", "NightColor", "--key", "Active", "true"))
As a program:  python3 tools/fake_kconfig.py --file kwinrc --group NightColor --key Active true   (--delete: take it away)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def save(command: tuple[str, ...] | list[str]) -> None:
    file = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / command[command.index("--file") + 1]
    group = "".join(f"[{command[i + 1]}]" for i, x in enumerate(command) if x == "--group")
    key, value = command[command.index("--key") + 1], command[-1]
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    start = lines.index(group) + 1 if group in lines else None
    if start is None:
        lines += ["", group] if lines else [group]
        start = len(lines)
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
    kept = [x for x in lines[start:end] if not x.startswith((f"{key}=", f"{key}[$"))]
    if value != "--delete":
        kept.insert(0, f"{key}={value}")
    file.parent.mkdir(parents=True, exist_ok=True)
    fresh = file.with_name(file.name + ".new")   # KDE puts a new file in place of the old one; it does not write in it
    fresh.write_text("\n".join(lines[:start] + kept + lines[end:]) + "\n", encoding="utf-8")
    fresh.replace(file)


if __name__ == "__main__":
    save(sys.argv[1:])
