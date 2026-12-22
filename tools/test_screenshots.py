#!/usr/bin/env python3
"""The photo studio of the website still works (tools/screenshots).

It is only used when the look of BugOS has changed, and then it was broken in several places: the desktop's stand-ins no longer fitted
the desktop, and every window was half its size (B661). So here it makes:

- the picture of the desktop, of Start and of the quick menu, without a complaint of QML;
- the picture of every app, in an empty home folder (sample_home.py, which fills it, needs Pillow).

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_screenshots.py
"""
from __future__ import annotations

import os
import re
import runpy
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDIO = ROOT / "tools" / "screenshots"
errors = 0


def check(ok: bool, what: str) -> None:
    global errors
    print(("OK    " if ok else "FAIL  ") + what, flush=True)
    errors += not ok


def size(png: Path) -> tuple[int, int]:
    """From the header, so without Qt here."""
    head = png.read_bytes()[:24] if png.is_file() else b""
    return (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")) if head[:4] == b"\x89PNG" else (0, 0)


with tempfile.TemporaryDirectory(prefix="bugos-screenshots-") as tmp:
    out = Path(tmp)
    (out / "home" / "Documents").mkdir(parents=True)
    for name in ("Weekend plan.txt", "garden_planner.py"):
        (out / "home" / "Documents" / name).write_text("print('hello')\n")
    env = dict(os.environ, HOME=str(out / "home"), LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="2",
               BUGOS_BRON=str(ROOT / "system_files"), PYTHONDONTWRITEBYTECODE="1", TMPDIR=tmp)
    env.pop("LANGUAGE", None)

    def run(*command: str, **more: str) -> str:
        """What it says, and why it stopped."""
        try:
            done = subprocess.run([sys.executable, *command], env=env | more, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return "no answer in 300 seconds"
        return done.stdout + done.stderr + (f"\nended with {done.returncode}" if done.returncode else "")

    def desktop(theme: str):
        said = run(str(STUDIO / "shell_photo.py"), theme, tmp, "--app", str(ROOT / "website" / "assets" / f"store-{theme}.webp"))
        sizes = {name: size(out / f"{name}-{theme}.png") for name in ("desktop", "startmenu", "quickmenu")}
        wrong = re.findall(r"QML:.*|ended with.*|\w+Error.*|no answer.*", said)
        return theme, sizes, wrong

    def app(name: str):
        said = run(str(STUDIO / "studio.py"), name, str(out / f"{name}.png"))
        wrong = re.findall(r"ended with.*|\w+Error.*|no answer.*|ERROR.*", said)
        return name, size(out / f"{name}.png"), wrong

    scenes = list(runpy.run_path(str(STUDIO / "studio.py"))["SCENES"])
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        desktops = pool.map(desktop, ("light", "dark"))
        apps = pool.map(app, scenes)
        for theme, sizes, wrong in desktops:
            check(sizes["desktop"] == (2880, 1800) and min(sizes["startmenu"]) > 1000 and min(sizes["quickmenu"]) > 600 and not wrong,
                  f"the desktop, Start and the quick menu in the {theme} theme {sizes} {wrong[:4]}")
        for name, wide_high, wrong in apps:
            part = name.endswith("-crop")   # only a part of the window of Settings
            check(400 < min(wide_high) and (wide_high[0] < 2000 or not part) and not wrong, f"{name} {wide_high} {wrong[:3]}")
    left = sorted(p.name for p in out.iterdir() if p.name.startswith("studio-"))
    check(not left, f"nothing is left behind {left[:5]}")

print(f"{errors} error(s).")
sys.exit(1 if errors else 0)
