"""BugOS Snipping Tool (bugos-knip): the logic without windows (tools/test_knip.py tests it on its own).

Like Lightshot and the Windows 11 Snipping Tool: Print Screen (or Windows+Shift+S) freezes the screen and you drag a
part. The part stays on the frozen screen with a small toolbar next to it: circle, point or draw on it right there,
then copy it (Enter). It is then on the clipboard and in Pictures > Screenshots, and a 'Screenshot' notification
opens the full editor when you click it. The editor never opens by itself.

The photo itself is taken by KDE's Spectacle, quietly in the background (spectacle -b -n -f): on Wayland only a
program KWin trusts may photograph the screen, and Spectacle is one. Everything else (choosing, cropping, drawing,
saving) BugOS does itself.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from bugos_base import t

# Voor de test: in plaats van Spectacle een vaste foto gebruiken.
BRON_VOOR_TEST = "BUGOS_KNIP_BRON"


def werkmap() -> Path:
    """Een eigen map voor de tijdelijke foto (alleen van jou: XDG_RUNTIME_DIR)."""
    basis = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return Path(tempfile.mkdtemp(prefix="bugos-knip-", dir=basis))


def vang_alles(doel: Path, timeout: int = 20) -> bool:
    """Een foto van het hele bureaublad (alle schermen) in doel (PNG). False als het niet lukte."""
    bron = os.environ.get(BRON_VOOR_TEST)
    if bron:
        try:
            shutil.copyfile(bron, doel)
            return True
        except OSError:
            return False
    if not shutil.which("spectacle"):
        return False
    try:
        r = subprocess.run(["spectacle", "--background", "--nonotify", "--fullscreen", "--output", str(doel)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    try:
        return r.returncode == 0 and doel.is_file() and doel.stat().st_size > 0
    except OSError:
        return False


def map_schermafbeeldingen() -> Path:
    """Afbeeldingen > Schermafbeeldingen (zoals Windows: Afbeeldingen > Schermopnamen), in de taal van de map."""
    from bugos_files_plekken import xdg_map
    return xdg_map("PICTURES", "Pictures") / t("Schermafbeeldingen", "Screenshots")


def file_name(now: datetime | None = None) -> str:
    """'Screenshot 2026-11-27 170512'"""
    return f"{t('Schermafbeelding', 'Screenshot')} {now or datetime.now():%Y-%m-%d %H%M%S}"


def nieuwe_naam(map_: Path, nu: datetime | None = None) -> Path:
    """'Schermafbeelding 2026-11-27 170512.png'; bestaat die al, dan '... (2).png'."""
    basis = file_name(nu)
    pad = map_ / f"{basis}.png"
    n = 2
    while pad.exists():
        pad = map_ / f"{basis} ({n}).png"
        n += 1
    return pad


def factor(beeld_breed: int, beeld_hoog: int, virtueel_breed: int, virtueel_hoog: int) -> tuple[float, float]:
    """Hoeveel beeldpunten van de foto er in één beeldpunt van het bureaublad gaan (bij 150 %: 1,5)."""
    if virtueel_breed <= 0 or virtueel_hoog <= 0:
        return 1.0, 1.0
    return beeld_breed / virtueel_breed, beeld_hoog / virtueel_hoog


def naar_beeld(x: float, y: float, b: float, h: float, links: int, boven: int,
               fx: float, fy: float, beeld_breed: int, beeld_hoog: int) -> tuple[int, int, int, int]:
    """Een rechthoek op het bureaublad (x, y vanaf linksboven van alle schermen samen: links, boven) naar
    beeldpunten in de foto, binnen de foto gehouden. Geeft (x, y, breed, hoog)."""
    bx = max(0, min(beeld_breed, round((x - links) * fx)))
    by = max(0, min(beeld_hoog, round((y - boven) * fy)))
    ex = max(0, min(beeld_breed, round((x + b - links) * fx)))
    ey = max(0, min(beeld_hoog, round((y + h - boven) * fy)))
    return bx, by, max(0, ex - bx), max(0, ey - by)


def genoeg(b: float, h: float) -> bool:
    """Een sleep van een paar beeldpunten is een klik, geen knipsel."""
    return b >= 4 and h >= 4


def point_to_image(x: float, y: float, left: int, top: int, fx: float, fy: float) -> tuple[float, float]:
    """A point on the desktop (x, y; left, top is the top left of all screens together) to a point in the photo.
    Not rounded, so a stroke drawn on the frozen screen stays smooth in the photo's pixels (HiDPI)."""
    return (x - left) * fx, (y - top) * fy


def toolbar_position(sel: tuple[float, float, float, float], bar: tuple[int, int], screen: tuple[int, int],
                     gap: int = 8, margin: int = 8) -> tuple[int, int]:
    """Where the toolbar of the frozen screen goes (x, y), all in the overlay's own pixels.

    sel is the selection (x, y, width, height), bar the toolbar's size, screen the overlay's size. In order of
    preference: under the selection, right-aligned with it; above it; to its right; to its left (bottom-aligned);
    and only when none of those fit (a selection of the whole screen), inside its bottom-right corner. Always kept
    `margin` pixels inside the screen, so the bar never covers the selection when that can be avoided."""
    sx, sy, sw, sh = sel
    bw, bh = bar
    width, height = screen

    def inside_x(x: float) -> int:
        return int(max(margin, min(width - margin - bw, x)))

    def inside_y(y: float) -> int:
        return int(max(margin, min(height - margin - bh, y)))

    right_aligned = inside_x(sx + sw - bw)
    for y in (sy + sh + gap, sy - gap - bh):
        if y >= margin and y + bh <= height - margin:
            return right_aligned, int(y)
    y = inside_y(sy + sh - bh)
    for x in (sx + sw + gap, sx - gap - bw):
        if x >= margin and x + bw <= width - margin:
            return int(x), y
    return inside_x(sx + sw - bw - gap), inside_y(sy + sh - bh - gap)
