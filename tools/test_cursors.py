#!/usr/bin/env python3
"""Test of the BugOS mouse pointer theme (BugOS-cursors, made by tools/cursors/make.py) and where it is the default.

Checks, without KDE:
  - the theme: index.theme (name, falls back to breeze_cursors), every required pointer name is there in cursors/
    (Xcursor) and in cursors_scalable/ (SVG, what KWin draws), aliases are relative links that stay inside the theme;
  - every Xcursor file parses (header, table of contents, image chunks), has the sizes 24, 32, 48, 64 and 96, square
    images with the hot spot inside and visible pixels; the busy pointers (wait, progress) are animated with the same
    number of frames at every size and a delay;
  - every cursors_scalable/<name>/metadata.json lists SVG files that exist and that Qt's SVG renderer reads, with a
    nominal size and a hot spot inside the canvas; the drawn pointer is opaque at its middle where it should be;
  - the look: the arrow is ink with a white outline (both dark and light pixels), the busy ring has the BugOS red;
  - the files in the repo are what make.py makes now (make.py --check);
  - defaults: /etc/xdg/kcminputrc, the GTK settings and /usr/share/icons/default (build_files/style.sh), SDDM; no
    breeze_cursors left as a default; Settings' "bigger pointer" keeps working (it writes only cursorSize, and 48 is
    one of the Xcursor sizes); shake to find the pointer is not switched off in /etc/xdg/kwinrc;
  - font smoothing and animations (the rest of the look): fontconfig grey antialiasing with slight hinting, the same in
    kdeglobals and GTK, KDE's animation speed and the window open/close effect.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_cursors.py
"""

from __future__ import annotations

import configparser
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
THEME = SYSTEM / "usr/share/icons/BugOS-cursors"
sys.path.insert(0, str(ROOT / "tools" / "cursors"))
sys.path.insert(0, str(ROOT / "tools" / "design"))

from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

import make  # noqa: E402

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


app = QGuiApplication(sys.argv)

# The names programs ask for: CSS (Qt 6, GTK 4, browsers), X11 core and the old KDE/Qt 5 names.
REQUIRED = [
    "default", "left_ptr", "arrow", "top_left_arrow", "pointer", "hand1", "hand2", "pointing_hand",
    "text", "xterm", "ibeam", "vertical-text", "wait", "watch", "progress", "left_ptr_watch", "half-busy",
    "crosshair", "cross", "tcross", "cell", "plus", "move", "fleur", "size_all", "all-scroll",
    "not-allowed", "forbidden", "no-drop", "crossed_circle", "grab", "openhand", "grabbing", "closedhand",
    "dnd-move", "dnd-copy", "dnd-link", "dnd-none", "dnd-ask",
    "help", "question_arrow", "whats_this", "left_ptr_help", "context-menu", "copy", "alias", "link",
    "zoom-in", "zoom-out",
    "n-resize", "s-resize", "e-resize", "w-resize", "ne-resize", "nw-resize", "se-resize", "sw-resize",
    "top_side", "bottom_side", "left_side", "right_side",
    "top_left_corner", "top_right_corner", "bottom_left_corner", "bottom_right_corner",
    "ns-resize", "ew-resize", "nesw-resize", "nwse-resize", "size_ver", "size_hor", "size_bdiag", "size_fdiag",
    "sb_v_double_arrow", "sb_h_double_arrow", "v_double_arrow", "h_double_arrow", "fd_double_arrow",
    "bd_double_arrow", "col-resize", "row-resize", "split_h", "split_v", "right_ptr", "X_cursor",
]
ANIMATED = {"wait", "progress"}

# ============================================================================================ the theme itself
index = configparser.ConfigParser(interpolation=None)
index.optionxform = str
check((THEME / "index.theme").is_file(), "index.theme exists")
index.read(THEME / "index.theme", encoding="utf-8")
it = index["Icon Theme"] if index.has_section("Icon Theme") else {}
check(it.get("Name") == "BugOS" and it.get("Inherits") == "breeze_cursors" and it.get("Comment"),
      f"index.theme: [Icon Theme] Name=BugOS, Inherits=breeze_cursors, a comment ({dict(it)})")

for sub in ("cursors", "cursors_scalable"):
    missing = [n for n in REQUIRED if not (THEME / sub / n).exists()]
    check(not missing, f"{sub}/: every required pointer name is there ({len(REQUIRED)} names; missing: {missing})")
    bad_links = []
    for p in (THEME / sub).iterdir():
        if p.is_symlink():
            target = os.readlink(p)
            real = p.resolve()
            if "/" in target or not real.exists() or THEME.resolve() not in real.parents:
                bad_links.append(f"{p.name} -> {target}")
            elif (THEME / sub / target).is_symlink():
                bad_links.append(f"{p.name} -> {target} (a link to a link)")
    check(not bad_links, f"{sub}/: aliases are links to a drawn pointer next to them, inside the theme {bad_links[:5]}")

drawn = sorted(make.CURSORS)
check(all((THEME / "cursors" / n).is_file() and not (THEME / "cursors" / n).is_symlink() for n in drawn),
      f"cursors/: the {len(drawn)} drawn pointers are real files")


# ============================================================================================ Xcursor files
def parse_xcursor(data: bytes) -> list[dict]:
    magic, header, version, ntoc = struct.unpack_from("<4sIII", data, 0)
    if magic != b"Xcur" or header != 16 or version != 0x10000:
        raise ValueError(f"bad header {magic!r} {header} {version:#x}")
    images = []
    for i in range(ntoc):
        typ, subtype, pos = struct.unpack_from("<III", data, header + 12 * i)
        if typ != make.XCURSOR_IMAGE:
            continue
        chunk_header, ctype, csub, cver, w, h, xh, yh, delay = struct.unpack_from("<IIIIIIIII", data, pos)
        if chunk_header != 36 or ctype != typ or csub != subtype or cver != 1:
            raise ValueError("bad image chunk")
        pixels = data[pos + 36:pos + 36 + w * h * 4]
        if len(pixels) != w * h * 4:
            raise ValueError("pixels cut off")
        alphas = pixels[3::4]
        images.append({"size": subtype, "w": w, "h": h, "xhot": xh, "yhot": yh, "delay": delay,
                       "visible": sum(1 for a in alphas if a > 200), "pixels": pixels})
    return images


problems = []
for name in drawn:
    try:
        images = parse_xcursor((THEME / "cursors" / name).read_bytes())
    except (ValueError, struct.error) as e:
        problems.append(f"{name}: {e}")
        continue
    sizes = sorted({i["size"] for i in images})
    if sizes != list(make.XCURSOR_SIZES):
        problems.append(f"{name}: sizes {sizes}")
    per_size = {s: [i for i in images if i["size"] == s] for s in sizes}
    counts = {len(v) for v in per_size.values()}
    for i in images:
        if i["w"] != i["size"] or i["h"] != i["size"] or not (0 <= i["xhot"] < i["w"] and 0 <= i["yhot"] < i["h"]):
            problems.append(f"{name} {i['size']}: {i['w']}x{i['h']} hot spot {i['xhot']},{i['yhot']}")
            break
        if i["visible"] < i["size"]:
            problems.append(f"{name} {i['size']}: hardly anything visible ({i['visible']} px)")
            break
    if name in ANIMATED:
        if counts != {make.FRAMES} or any(i["delay"] <= 0 for i in images):
            problems.append(f"{name}: animated? frames per size {counts}, delays {sorted({i['delay'] for i in images})}")
        elif len({bytes(i["pixels"]) for i in per_size[48]}) < make.FRAMES // 2:
            problems.append(f"{name}: the frames do not move")
    elif counts != {1}:
        problems.append(f"{name}: {counts} images per size")
check(not problems, f"Xcursor: {len(drawn)} files parse, sizes {make.XCURSOR_SIZES}, hot spot inside, visible, "
      f"wait and progress animated ({make.FRAMES} frames, {make.DELAY} ms) {problems[:4]}")

# The pixels are premultiplied ARGB: no colour channel above its alpha.
argb = parse_xcursor((THEME / "cursors" / "default").read_bytes())[0]["pixels"]
over = sum(1 for j in range(0, len(argb), 4) if max(argb[j], argb[j + 1], argb[j + 2]) > argb[j + 3])
check(over == 0, f"Xcursor: pixels are premultiplied (colour never above alpha; {over} wrong)")

# ============================================================================================ SVG (cursors_scalable)
problems = []
for name in drawn:
    folder = THEME / "cursors_scalable" / name
    try:
        meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        problems.append(f"{name}: metadata.json {e}")
        continue
    if not isinstance(meta, list) or not meta:
        problems.append(f"{name}: metadata.json is not a list of frames")
        continue
    if (len(meta) > 1) != (name in ANIMATED):
        problems.append(f"{name}: {len(meta)} frames")
    for entry in meta:
        f = folder / entry.get("filename", "")
        if not f.is_file():
            problems.append(f"{name}: {entry.get('filename')} missing")
            break
        r = QSvgRenderer(QByteArray(f.read_bytes()))
        if not r.isValid() or r.defaultSize().width() != make.CANVAS:
            problems.append(f"{name}: {f.name} is not a {make.CANVAS} px SVG Qt can read")
            break
        if entry.get("nominal_size") != make.NOMINAL or not (0 <= entry.get("hotspot_x", -1) < make.CANVAS and
                                                              0 <= entry.get("hotspot_y", -1) < make.CANVAS):
            problems.append(f"{name}: nominal size or hot spot {entry}")
            break
        if len(meta) > 1 and entry.get("delay", 0) <= 0:
            problems.append(f"{name}: no delay")
            break
        text = f.read_text(encoding="utf-8")
        if "<filter" in text or "rgba(" in text or "<image" in text:
            problems.append(f"{name}: something KWin's SVG renderer may not draw")
            break
check(not problems, f"cursors_scalable: metadata.json and SVG frames for all {len(drawn)} pointers {problems[:4]}")
check(all((THEME / "cursors_scalable" / n / "metadata.json").is_file() for n in REQUIRED),
      "cursors_scalable: every required name (also through a link) has a metadata.json")

# ============================================================================================ the look
img = make.render(make.frames("default")[0], 96)
hx, hy = (round(v * 96 / make.CANVAS) for v in make.CURSORS["default"][1])
inside = img.pixelColor(round(9 * 3), round(14 * 3))        # in the body of the arrow
edge = img.pixelColor(round(4.9 * 3), round(14 * 3))        # just left of the body: the white outline
corner = img.pixelColor(95, 0)
check(inside.alpha() == 255 and inside.lightness() < 40, f"arrow: ink body ({inside.name()})")
check(edge.alpha() > 200 and edge.lightness() > 220, f"arrow: crisp white outline ({edge.name()} alpha {edge.alpha()})")
check(corner.alpha() == 0, "arrow: the rest of the canvas is see-through")
check(img.pixelColor(hx, hy).alpha() > 0, "arrow: the hot spot is on the tip")
shadow = img.pixelColor(round(14 * 3), round(29.2 * 3))
check(0 < shadow.alpha() < 120, f"arrow: a soft shadow below the tail (alpha {shadow.alpha()})")
ring = make.render(make.frames("wait")[0], 96)

def is_red(c: QColor) -> bool:
    return c.alpha() > 200 and c.red() > 180 and c.green() < 110


reds = sum(1 for x in range(0, 96, 2) for y in range(0, 96, 2) if is_red(ring.pixelColor(x, y)))
check(reds > 20, f"wait: the busy ring has the BugOS red arc ({reds} red samples)")
stop = make.render(make.frames("not-allowed")[0], 96).pixelColor(48, 48 - 28)
check(stop.red() > 180 and stop.green() < 90, f"not-allowed: red ring ({stop.name()})")

# ============================================================================================ up to date
r = subprocess.run([sys.executable, str(ROOT / "tools/cursors/make.py"), "--check"], capture_output=True, text=True)
check(r.returncode == 0, f"tools/cursors/make.py --check: the theme in the repo is what make.py makes ({r.stdout.strip()})")

# ============================================================================================ where it is the default
kcm = configparser.ConfigParser(interpolation=None)
kcm.optionxform = str
kcm.read(SYSTEM / "etc/xdg/kcminputrc", encoding="utf-8")
check(kcm.get("Mouse", "cursorTheme", fallback="") == "BugOS-cursors",
      "/etc/xdg/kcminputrc: [Mouse] cursorTheme=BugOS-cursors (KDE, KWin, the lock screen)")
check(kcm.get("Mouse", "cursorSize", fallback="24") == "24", "/etc/xdg/kcminputrc: the usual size 24")
style = (ROOT / "build_files/style.sh").read_text(encoding="utf-8")
check("gtk-cursor-theme-name=BugOS-cursors" in style and "Inherits=BugOS-cursors" in style,
      "style.sh: GTK settings and /usr/share/icons/default point at BugOS-cursors")
check("--file /etc/xdg/kcminputrc" not in style and "/etc/xdg/kcminputrc <<" not in style, "style.sh does not write kcminputrc (it is a file in system_files, test_image.sh 1b)")
sddm = (SYSTEM / "usr/lib/sddm/sddm.conf.d/50-bugos.conf").read_text(encoding="utf-8")
check("CursorTheme=BugOS-cursors" in sddm, "SDDM: CursorTheme=BugOS-cursors (the sign-in screen)")
left = []
for p in list((SYSTEM / "etc").rglob("*")) + list((SYSTEM / "usr/lib/sddm").rglob("*")) + [ROOT / "build_files/style.sh"]:
    if p.is_file() and not p.is_symlink():
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if "breeze_cursors" in text and p.name != "kcminputrc":
            left.append(str(p.relative_to(ROOT)))
check(not left, f"no breeze_cursors left as a default ({left})")
theme = (SYSTEM / "usr/bin/bugos-theme").read_text(encoding="utf-8")
check("aanwijzer_eerste_keer" in theme and "cursorTheme --delete" in theme,
      "bugos-theme: people who had breeze_cursors in their own kcminputrc get the BugOS pointer once")
zien = (SYSTEM / "usr/lib/bugos/python/bugos_config_zien.py").read_text(encoding="utf-8")
_groot = zien[zien.index("def zet_grote_aanwijzer"):zien.index("def schud_aanwijzer")]
check('"cursorSize"' in _groot and "cursorTheme" not in _groot and 48 in make.XCURSOR_SIZES,
      "Settings > bigger pointer: writes only cursorSize (48 is one of the Xcursor sizes), the theme stays BugOS")
kwinrc = (SYSTEM / "etc/xdg/kwinrc").read_text(encoding="utf-8")
check("shakecursorEnabled" not in kwinrc, "kwinrc: shake to find the pointer stays KWin's default (on)")
zien_default = "kde_lees(\"kwinrc\", \"Plugins\", \"shakecursorEnabled\", \"true\")" in zien
check(zien_default, "Settings: shake to find reads 'on' when nothing is set")

# ============================================================================================ fonts and motion
fc = SYSTEM / "etc/fonts/conf.d/12-bugos-antialias.conf"
fctext = fc.read_text(encoding="utf-8") if fc.is_file() else ""
check(all(s in fctext for s in ("<const>hintslight</const>", '"rgba" mode="assign"><const>none</const>',
                                 '"antialias" mode="assign"><bool>true</bool>', "<const>lcdnone</const>")),
      "fontconfig: grey antialiasing, slight hinting, no RGB subpixels (colour fringes on OLED panels)")
check(fc.name < "50-user.conf", "fontconfig: before 50-user.conf, so your own font settings still win")
check(all(f"--key {k} {v}" in style for k, v in (("XftAntialias", "true"), ("XftSubPixel", "none"),
                                                     ("XftHintStyle", "hintslight"))),
      "kdeglobals (style.sh): XftAntialias=true, XftSubPixel=none, XftHintStyle=hintslight")
check("gtk-xft-rgba=none" in style and "gtk-xft-hintstyle=hintslight" in style, "GTK settings: the same smoothing")
check("--key AnimationDurationFactor 0.85" in style, "kdeglobals (style.sh): animation speed 0.85")
ui = (SYSTEM / "usr/lib/bugos/python/bugos_ui.py").read_text(encoding="utf-8")
check("def vervaag_in" in ui and "overgangen_aan(app)" in ui and ":pressed" in ui,
      "bugos_ui: page fade-in, and pressed states for buttons")

print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
