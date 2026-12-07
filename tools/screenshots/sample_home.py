#!/usr/bin/env python3
"""An English example home folder for the screenshots of BugOS's own apps (studio.py).

Everything in it is made here, by code: holiday pictures painted with Pillow, music files with tags and a cover
(tools/muziek_maker.py, they do not play), short videos made by ffmpeg from those pictures, the example documents of
make_demo.py, a note, a small Python program and a zip. No real photos, songs or names.

    python3 tools/screenshots/sample_home.py <folder>
"""
from __future__ import annotations

import io
import math
import random
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import muziek_maker as mm  # noqa: E402

# Sky top, sky bottom, sun, far land, near land, water (None: no water)
SCENES = {
    "Sunset at the beach": ((40, 40, 92), (250, 150, 110), (255, 226, 160), (92, 70, 110), (226, 190, 150),
                            (90, 110, 160)),
    "Morning by the lighthouse": ((120, 180, 230), (225, 236, 245), (255, 250, 220), (120, 150, 170),
                                  (210, 200, 170), (70, 130, 180)),
    "Dunes": ((140, 196, 236), (230, 240, 248), (255, 252, 230), (200, 180, 140), (236, 214, 170), None),
    "Harbour at night": ((10, 14, 40), (50, 50, 100), (240, 240, 220), (30, 30, 60), (50, 45, 70),
                         (20, 30, 70)),
    "Walk in the hills": ((150, 200, 240), (236, 244, 250), (255, 250, 225), (110, 150, 120), (80, 130, 80),
                          None),
    "Lake in autumn": ((170, 190, 220), (240, 220, 200), (255, 235, 200), (170, 90, 60), (120, 70, 50),
                       (110, 130, 160)),
}


def _mix(a: tuple, b: tuple, f: float) -> tuple:
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b, strict=True))


def painting(name: str, size: tuple[int, int] = (1600, 1067)) -> Image.Image:
    """A calm landscape: a sky, a sun, hills, sometimes water with a reflection."""
    top, bottom, sun, far, near, water = SCENES[name]
    rnd = random.Random(name)
    w, h = size
    im = Image.new("RGB", size)
    d = ImageDraw.Draw(im)
    horizon = int(h * (0.62 if water else 0.7))
    for y in range(h):
        d.line([(0, y), (w, y)], fill=_mix(top, bottom, min(1.0, y / horizon)))
    sx, sy, r = int(w * rnd.uniform(0.25, 0.75)), int(horizon * rnd.uniform(0.45, 0.8)), int(h * 0.07)
    glow = Image.new("L", size, 0)
    ImageDraw.Draw(glow).ellipse((sx - r * 4, sy - r * 4, sx + r * 4, sy + r * 4), fill=90)
    im.paste(Image.new("RGB", size, sun), mask=glow.filter(ImageFilter.GaussianBlur(r * 2)))
    d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=sun)
    for layer, (colour, base, amp) in enumerate(((far, horizon - h * 0.06, h * 0.08), (near, horizon + h * 0.02,
                                                                                         h * 0.05))):
        if water and layer == 1:
            break
        phase, freq = rnd.uniform(0, 6), rnd.uniform(1.5, 3.5)
        pts = [(x, base - amp * (0.5 + 0.5 * math.sin(phase + freq * x / w * math.pi))
                - amp * 0.3 * math.sin(phase * 2 + 7 * x / w)) for x in range(0, w + 8, 8)]
        d.polygon([(0, h), *pts, (w, h)], fill=colour)
    if water:
        d.rectangle((0, horizon, w, h), fill=water)
        for i in range(120):     # light on the water
            y = horizon + int((h - horizon) * (i / 120) ** 1.6)
            half = int(r * (0.6 + 2.5 * i / 120) * rnd.uniform(0.5, 1.2))
            d.line([(sx - half, y), (sx + half, y)], fill=_mix(water, sun, 0.55 * (1 - i / 140)), width=2)
        d.rectangle((0, h - int(h * 0.12), w, h), fill=near)
    return im.filter(ImageFilter.GaussianBlur(0.8))


def cover(title: str, colour: tuple) -> bytes:
    """A square album cover: a colour, soft circles and the title."""
    im = Image.new("RGB", (600, 600), colour)
    d = ImageDraw.Draw(im)
    rnd = random.Random(title)
    for _ in range(6):
        x, y, r = rnd.randint(0, 600), rnd.randint(0, 600), rnd.randint(60, 220)
        d.ellipse((x - r, y - r, x + r, y + r), fill=_mix(colour, (255, 255, 255), rnd.uniform(0.1, 0.35)))
    im = im.filter(ImageFilter.GaussianBlur(18))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88)
    return out.getvalue()


ALBUMS = [
    ("The Garden Club", "Sunday Morning", (222, 120, 90),
     ["Coffee on the Porch", "Little Ladybug", "Rain on the Window", "Bicycle Song", "Home Before Dark"]),
    ("Northsea Radio", "Waves", (60, 110, 170), ["Low Tide", "Lighthouse", "Salt and Sand", "The Long Pier"]),
    ("Marie & the Maples", "Autumn Letters", (170, 90, 60), ["Dear Grandma", "Leaves", "Warm Socks"]),
]


def notes() -> str:
    return """Weekend plan

Saturday
- Market in the morning: apples, cheese, flowers for Sanne
- Fix the bike light
- Call Grandma about Sunday lunch

Sunday
- Walk in the hills if it does not rain
- Back up the holiday photos (Backup, one button)

Ideas for the garden
- Lavender along the path
- A small bench under the apple tree
"""


def program() -> str:
    return '''"""Garden planner: how many plants fit in a bed."""

SPACING_CM = {"lavender": 40, "tulip": 10, "tomato": 60}


def plants_per_bed(plant: str, width_cm: int, length_cm: int) -> int:
    """Plants in rows, each plant needs its own square."""
    gap = SPACING_CM[plant]
    return (width_cm // gap) * (length_cm // gap)


if __name__ == "__main__":
    for plant in SPACING_CM:
        print(f"{plant:>10}: {plants_per_bed(plant, 120, 300)} plants")
'''


def make(home: Path, videos: bool = True) -> Path:
    for sub in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", ".config"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    (home / ".config/user-dirs.dirs").write_text("".join(
        f'XDG_{k}_DIR="$HOME/{v}"\n' for k, v in (("DESKTOP", "Desktop"), ("DOCUMENTS", "Documents"),
                                                 ("DOWNLOAD", "Downloads"), ("MUSIC", "Music"),
                                                 ("PICTURES", "Pictures"), ("VIDEOS", "Videos"))))
    (home / ".config/user-dirs.locale").write_text("en_US\n")
    apps = home / ".local/share/applications"
    apps.mkdir(parents=True, exist_ok=True)
    (apps / "photo-editor.desktop").write_text("[Desktop Entry]\nType=Application\nName=Photo Editor\n"
                                               "Exec=photo-editor\nNoDisplay=true\n")

    pictures = home / "Pictures/Holiday by the sea"
    pictures.mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(SCENES, 1):
        path = pictures / f"{name}.jpg"
        if not path.exists():
            painting(name).save(path, "JPEG", quality=86)
        if i == 1:
            shutil.copy(path, home / "Pictures" / "Our new wallpaper.jpg")

    demo = HERE / "demo"
    for f in demo.iterdir():
        shutil.copy(f, home / "Documents" / f.name)
    (home / "Documents/Weekend plan.txt").write_text(notes(), encoding="utf-8")
    (home / "Documents/garden_planner.py").write_text(program(), encoding="utf-8")
    shutil.copy(demo / "Letter from the council.pdf", home / "Downloads")
    with zipfile.ZipFile(home / "Downloads/Holiday photos.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(pictures.iterdir()):
            z.write(f, f"Holiday photos/{f.name}")
        z.writestr("Holiday photos/Read me.txt", "Photos from our week by the sea. Love, Sanne\n")

    for artist, album, colour, songs in ALBUMS:
        folder = home / "Music" / artist / album
        folder.mkdir(parents=True, exist_ok=True)
        art = cover(album, colour)
        for n, title in enumerate(songs, 1):
            mm.mp3(folder / f"{n:02d} {title}.mp3", frames=random.Random(title).randint(6000, 11000),
                   velden={"TIT2": title, "TPE1": artist, "TALB": album, "TRCK": str(n), "TYER": "2026",
                           "TCON": "Pop"}, plaatje=art)

    if videos and shutil.which("ffmpeg"):
        for name, src in (("Holiday at the beach", "Sunset at the beach"), ("Lighthouse walk",
                                                                             "Morning by the lighthouse"),
                          ("Hills in the rain", "Walk in the hills")):
            out = home / "Videos" / f"{name}.mp4"
            if not out.exists():
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-i", str(pictures / f"{src}.jpg"),
                                "-vf", "scale=1280:-2,zoompan=z='1+0.0015*on':d=150:s=1280x854:fps=25", "-t", "6",
                                "-pix_fmt", "yuv420p", str(out)], check=False)
    return home


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    print("example home:", make(Path(sys.argv[1])))
