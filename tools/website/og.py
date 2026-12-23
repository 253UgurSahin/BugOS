#!/usr/bin/env python3
"""Maak de deelafbeelding (website/assets/og.png, 1200x630) en de README-banner (docs/images/banner.webp,
1600x1200) opnieuw: een foto van de bovenkant van de website zelf, in donker.

Zo zijn ze altijd gelijk aan de site (zelfde tekst, zelfde taal, echte schermfoto's van BugOS), in plaats
van met de hand gemaakte plaatjes die achterblijven.

    python3 tools/website/og.py            (bouw eerst de site: python3 tools/website/build.py)

Nodig: een Chromium-browser die zonder venster kan draaien (Chrome, Chromium of Edge) en Pillow.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "website" / "index.html"
KANDIDATEN = [
    "chromium", "chromium-browser", "google-chrome", "chrome", "msedge",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]


def browser() -> str:
    for k in KANDIDATEN:
        pad = shutil.which(k) or (k if os.path.isfile(k) else None)
        if pad:
            return pad
    sys.exit("Geen Chromium, Chrome of Edge gevonden.")


def foto(breed: int, hoog: int, doel: Path, page: int) -> None:
    """Foto van de bovenkant van de site in donker (?theme=dark zet het donkere thema, zie page.html). The site is `page` pixels wide;
    the picture of it is breed x hoog. The browser's window is higher than the picture: Chromium counts its own bar in the height of the
    window, and leaves the last part of a picture as high as the window half drawn (B661)."""
    with tempfile.TemporaryDirectory() as tmp:
        uit = Path(tmp) / "foto.png"
        url = SITE.resolve().as_uri() + "?theme=dark"
        subprocess.run([browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-prefers-reduced-motion",   # not a picture of words that are still coming in
                        "--force-device-scale-factor=2", f"--window-size={page},{page * hoog // breed + 300}",
                        "--virtual-time-budget=4000", f"--screenshot={uit}", url],
                       check=True, capture_output=True, timeout=120)
        im = Image.open(uit).convert("RGB")
        im = im.crop((0, 0, im.width, im.width * hoog // breed)).resize((breed, hoog), Image.LANCZOS)
        doel.parent.mkdir(parents=True, exist_ok=True)
        if doel.suffix == ".webp":
            im.save(doel, quality=88, method=6)
        else:
            im.save(doel, optimize=True)
        print(doel.relative_to(ROOT), im.size)


def main() -> int:
    if not SITE.exists():
        sys.exit("Eerst de site bouwen: python3 tools/website/build.py")
    foto(1200, 630, ROOT / "website" / "assets" / "og.png", 1520)       # down to the row under the buttons
    foto(1600, 1200, ROOT / "docs" / "images" / "banner.webp", 1440)    # with the laptop
    return 0


if __name__ == "__main__":
    sys.exit(main())
