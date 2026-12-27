#!/usr/bin/env python3
"""Test of the pictures that come from outside (bugos_pictures, B637): a program of our own reads them, only the kinds that are
photos, with a limit on the work and the memory; nothing goes on for a picture that nobody waits for any more; and no program of
ours reads a picture in another way.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_pictures.py
"""
from __future__ import annotations

import ast
import contextlib
import gzip
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
TMP = Path(tempfile.mkdtemp(prefix="bugos-pictures-test-"))
os.environ.update(HOME=str(TMP), XDG_CONFIG_HOME=str(TMP / ".config"), XDG_DATA_DIRS=f"{TMP}/apps:/usr/share")
sys.path.insert(0, str(PY))

import bugos_files_kolommen as columns  # noqa: E402
import bugos_files_silent as silent  # noqa: E402
import bugos_files_tegels as tiles  # noqa: E402
import bugos_fotos as fo  # noqa: E402
import bugos_picture_reader  # noqa: E402
import bugos_pictures as bp  # noqa: E402
import hostile_pictures as hostile  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402
from PySide6.QtCore import QLibraryInfo, QSize  # noqa: E402
from PySide6.QtGui import QColor, QColorSpace, QIcon, QImage, QImageReader, QImageWriter, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
failures = 0
journal: list[str] = []
bp.log = journal.append


def check(ok: bool, what: str) -> None:
    global failures
    print(("OK    " if ok else "FAIL  ") + what)
    failures += not ok


def put(name: str, data: bytes) -> Path:
    (TMP / name).write_bytes(data)
    return TMP / name


def timed(what):
    """(what it gives, the seconds it takes)"""
    start = time.monotonic()
    return what(), time.monotonic() - start


def until(ready, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        QTest.qWait(20)
    return ready()


def gone(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] == "Z"
    except OSError:
        return True


def peak(again: bool = False) -> int:
    """The most memory that this program has had until now (MB). again: count from here."""
    if again:
        Path("/proc/self/clear_refs").write_text("5")
    return int(re.search(r"VmHWM:\s+(\d+)", Path("/proc/self/status").read_text())[1]) >> 10


def programs(of: int = os.getpid()) -> set[int]:
    """The programs that this one started and that are still there: they read a picture, or wait for one."""
    found = set()
    for p in Path("/proc").glob("[0-9]*/stat"):
        with contextlib.suppress(OSError):
            if int(p.read_text().rpartition(")")[2].split()[1]) == of and not gone(int(p.parent.name)):
                found.add(int(p.parent.name))
    return found


# ---------------------------------------------------------------------------------------------- the same as Qt itself
WRITES = {bytes(f.data()).decode() for f in QImageWriter.supportedImageFormats()}
SAMPLES = {}
colours = QImage(90, 60, QImage.Format.Format_ARGB32)
colours.fill(QColor(200, 60, 60))
p = QPainter(colours)
p.fillRect(0, 0, 40, 20, QColor("#2060d0"))
p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
p.fillRect(50, 30, 30, 20, QColor(20, 200, 40, 90))
p.end()
colours.setColorSpace(QColorSpace(QColorSpace.NamedColorSpace.DisplayP3))
colours.setDotsPerMeterX(5000)
colours.setDotsPerMeterY(4000)
colours.setText("Author", "Zoë")
for kind in sorted(WRITES & {"png", "jpg", "bmp", "ico", "pbm", "pgm", "ppm", "tiff", "webp", "xpm", "tga", "avif", "heif", "jxl"}):
    SAMPLES[kind] = TMP / f"colours.{kind}"
    colours.save(str(SAMPLES[kind]))
for name, form in (("table", "Format_Indexed8"), ("grey", "Format_Grayscale8"), ("sixteen", "Format_RGBA64"), ("one-bit", "Format_Mono")):
    SAMPLES[name] = TMP / f"{name}.png"
    colours.convertToFormat(QImage.Format[form]).save(str(SAMPLES[name]))
SAMPLES["from the side"] = put("side.jpg", fo.met_orientatie(SAMPLES["jpg"].read_bytes(), 6))
press = bytes(QColorSpace(QColorSpace.NamedColorSpace.SRgb).iccProfile().data()).replace(b"RGB ", b"CMYK", 1)   # (Qt keeps a profile that it does not know)
colours.setColorSpace(QColorSpace.fromIccProfile(press))
SAMPLES["for a printing press"] = TMP / "press.jpg"
colours.save(str(SAMPLES["for a printing press"]))


def details(img: QImage) -> tuple:
    return (img.format().name, img.colorTable(), img.colorSpace(), bytes(img.colorSpace().iccProfile().data())[:0 if img.colorSpace().isValid() else 200],
            img.dotsPerMeterX(), img.dotsPerMeterY(),
            {k: img.text(k) for k in img.textKeys()})


differs = {}
for name, path in SAMPLES.items():
    plain = QImageReader(str(path))
    plain.setAutoTransform(True)
    plain = plain.read()
    for way, got in (("file", bp.read(path)), ("bytes", bp.read(path.read_bytes()))):
        if plain.isNull() or got != plain or details(got) != details(plain):
            differs[name, way] = details(got), details(plain)
check(not differs, f"a photo is the same as Qt reads it itself: pixels, colours, size on paper, texts ({differs}; {', '.join(SAMPLES)})")
# A TGA without a name (the cover in a song) starts as a mouse cursor does, and Qt takes the first plugin that says yes. Which one that
# is depends on the order of the files in a folder: another one in each image, and by name on a real computer (B756).
tga = bytes([0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 40, 0, 30, 0, 24, 0x20]) + b"\x10\x20\xc0" * 40 * 30 + bytes(8) + b"TRUEVISION-XFILE.\0"
plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)) / "imageformats"
seen = {}
for first in ("libqico.so", "libqtga.so"):
    (TMP / first / "imageformats").mkdir(parents=True)
    (TMP / first / "imageformats" / first).symlink_to(plugins / first)
    os.environ["QT_PLUGIN_PATH"] = str(TMP / first)
    while bp.free:
        bp._end(bp.free.pop())
    got = bp.look(tga)
    seen[first] = (got.kind, got.width, got.height, got.image.pixelColor(5, 5).name() if not got.image.isNull() else "")
del os.environ["QT_PLUGIN_PATH"]
while bp.free:
    bp._end(bp.free.pop())
check(set(seen.values()) == {("tga", 40, 30, "#c02010")}, f"B756: a TGA without a name is read whichever plugin Qt asks first ({seen})")
side, film = bp.look(SAMPLES["from the side"]), bp.look(put("film.gif", hostile.gif(3, 40)), how=bp.FACTS)
check(side.image.size() == QSize(60, 90) and side[1:7] == ("jpeg", 90, 60, 90 * 60 * 4 / 2**20, 1, False),
      f"a photo that was made with the phone on its side stands upright ({side})")
check(film.image.isNull() and film[1:8] == ("gif", 16, 16, 16 * 16 * 4 / 2**20, 3, True, -1), f"what is in a file is known without its pixels ({film})")
big = colours.scaled(900, 600)
big.save(str(TMP / "big.png"))
sizes = [bp.read(TMP / n, *how).size().toTuple() for n in ("big.png", "colours.png")
         for how in ((256, 256), (256, 256, bp.FIT), (256, 256, bp.FILL))]
check(sizes == [(256, 170), (256, 170), (384, 256), (90, 60), (256, 170), (90, 60)], f"a preview is as large as was asked ({sizes})")

# Every kind that our programs call a photo is one that is read.
NAMES = {"jpe": "jpeg", "jfif": "jpeg", "pnm": "ppm"}
endings = {*fo.EXTENSIES, *tiles.AFBEELDING, *columns.BEELDEN} - {".svg"}
odd = sorted(e for e in endings if NAMES.get(e[1:], e[1:]) not in bugos_picture_reader.PIXELS)
check(len(endings) > 8 and not odd, f"every kind of photo that Photos and Files know is read ({odd or sorted(endings)})")

# --------------------------------------------------------------------------------------------- what is no photo at all
small = hostile.svg(1)
NOT = {"svg": small, "svgz": gzip.compress(small), "pdf": hostile.pdf(), "eps": hostile.eps(), "text": b"Not found\n" * 99, "empty": b""}
read_anyway = {}
for name, data in NOT.items():
    path = put(f"{name}.jpg", data)
    for way, what in (("file", path), ("bytes", data)):
        got, took = timed(lambda: bp.read(what))   # noqa: B023
        if not got.isNull() or took > 5:
            read_anyway[name, way] = got.size(), took
check(not read_anyway, f"a drawing, a PDF or a program with the name of a photo is not read ({read_anyway})")
os.mkfifo(TMP / "pipe.png")
got, took = timed(lambda: [bp.read(p) for p in (TMP / "pipe.png", TMP, TMP / "nothing.png", "")])
check(all(i.isNull() for i in got) and took < 5, f"nor a pipe, a folder or a file that is not there, and nothing waits for them ({took:.1f} s)")
drawing = bp.read(TMP / "svg.jpg", 200, 200, bp.FIT, drawings=True)
by_name = [bp.read(put(n, small), 200, 200, how).size().toTuple() for n in ("red.svg", "red.SVGZ") for how in (bp.SMALLER, bp.ICON)]
check(drawing.size() == QSize(200, 200) and drawing.pixelColor(50, 50) == QColor("red") and by_name == [(100, 100), (200, 200)] * 2,
      f"a drawing is read where that is asked for, or when its name says that it is one ({by_name})")

# A JPEG goes over its pixels once, or some ten times when it comes in bit by bit. Not more than a hundred times.
thumbnail = hostile.jpeg(50, 64)
exif = b"\xff\xe1" + (len(thumbnail) + 2).to_bytes(2) + thumbnail
start, table = hostile.jpeg(0, 640, after=b"")[:2], b"\xff\xdd\x00\x04\x00\x01"     # (pieces that start again after every block)
one = b"\xff\xda\x00\x08\x01\x01\x00\x01\x3f\x10"
allowed = {"ordinary": SAMPLES["jpg"].read_bytes(), "a hundred times": hostile.jpeg(100, 640),
           "with a small one in it": start + exif + hostile.jpeg(90, 640)[2:], "with a film behind it": hostile.jpeg(12, 640) + one * 5000}
refused = {"101 times": hostile.jpeg(101, 640), "without an end": hostile.jpeg(300, 640, after=b""),
           "behind a part without a meaning": hostile.jpeg(300, 640, before=table + one + b"\xff\x10\xff\xff"),
           "with a hundred thousand parts": hostile.jpeg(12, 640, after=b"\xff\x10" * 100_000 + hostile.END)}
wrong = {name: got.size() for name, data in allowed.items() if (got := bp.read(data)).isNull()}
wrong |= {name: got.size() for name, data in refused.items() if not (got := bp.read(data)).isNull()}
check(not wrong, f"a JPEG that asks for a hundred times the work of a photo is not read, any other one is ({wrong})")
got, took = timed(lambda: bp.read(put("slow.jpg", hostile.jpeg(300))))
check(got.isNull() and took < 1, f"and that is clear at once ({took:.2f} s)")

# ------------------------------------------------------------------------------------------- with a limit, and only as long as you wait
slow = put("slow.svg", hostile.svg())
photo = str(SAMPLES["png"])
answers: list = []
reading = threading.Thread(target=lambda: answers.append(timed(lambda: bp.read(slow, 256, 256, drawings=True, limit=2))))
reading.start()
got, took = timed(lambda: bp.read(photo, 256, 256))
check(got.size() == QSize(90, 60) and reading.is_alive(), f"a photo does not wait for a drawing that is slow ({took:.1f} s)")
reading.join(30)
check(answers and answers[0][0].isNull() and 1.5 < answers[0][1] < 10 and len(journal) == 1 and str(slow) in journal[0] and "too long" in journal[0],
      f"a drawing that takes too long is given up, and the journal says so ({answers}, {journal})")
got, took = timed(lambda: bp.read(slow, 256, 256, drawings=True, limit=2))
check(got.isNull() and took < 0.5 and len(journal) == 1, f"and it is not tried again ({took:.1f} s)")
slow.write_bytes(hostile.svg(10))
check(bp.read(slow, 256, 256, drawings=True, limit=2).size() == QSize(100, 100), "as long as the file is the same")
slow.write_bytes(hostile.svg())
stopped, before = threading.Event(), programs()
answers.clear()
reading = threading.Thread(target=lambda: answers.append(bp.read(slow, 256, 256, drawings=True, limit=60, stopped=stopped)))
reading.start()
busy = until(lambda: programs() - before or not bp.free, 10)
time.sleep(0.5)
stopped.set()
_none, took = timed(lambda: reading.join(30))
check(busy and answers and answers[0].isNull() and took < 1.5 and len(journal) == 1 and len(programs()) <= len(before),
      f"when nobody waits any more it stops at once, and so does the program that read it ({took:.2f} s, {programs()}, {journal})")
# A drive that is slow (a phone, a share on the network): a photo takes as long as it takes, only the work has a limit.
slow_drive = ("import os, sys, time; sys.path.insert(0, sys.argv[1]); import bugos_picture_reader as r; there = os.path.isfile\n"
              "os.path.isfile = lambda path: (time.sleep(1), there(path))[1]; r.main()")
got = []
for path in (photo, TMP / "red.svg", photo):
    bp.free.append(subprocess.Popen([sys.executable, "-c", slow_drive, str(PY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0))
    got.append(bp.read(path, limit=0.5).size().toTuple())
check(got == [(90, 60), (0, 0), (90, 60)], f"a photo on a slow drive is read, only a drawing has to be there in time ({got})")
# A signal tells it that our program is gone. Not one that the system sends a moment too late, for the job that it has just taken: that
# was the end of one photo in 30,000. (Here it comes for another job, while it is busy with this one.)
busy, facts = bp.free.pop(), {}
job = json.dumps({"path": photo, "bytes": 0, "width": 0, "height": 0, "how": bp.FACTS, "drawings": False, "limit": 5, "most": 256,
                  "memory": 900, "frame": None}).encode() + b"\n"
with contextlib.suppress(OSError, ValueError):
    busy.stdin.write(job)
    time.sleep(0.5)
    busy.stdin.write(job)
    facts = json.loads(busy.stdout.read(int.from_bytes(busy.stdout.read(4))))
check(facts.get("width") == 90, f"what comes in while it is busy does not end it ({facts}, {busy.poll()})")
busy.kill()
big_photo, journal[:] = put("work.jpg", hostile.jpeg(100)), []
got, took = timed(lambda: bp.read(big_photo, limit=0.5))
check(got.isNull() and took < 3 and "too long" in journal[-1], f"but not a photo that is too much work ({took:.1f} s, {journal})")
colours.scaled(5000, 4000).save(str(TMP / "large.png"))   # (76 MB)
got = [bp.read(TMP / "large.png", **how).isNull() for how in ({"most": 70}, {"most": 80}, {"memory": 70}, {"memory": 150})]
check(got == [True, False, True, False], f"a photo of more MB than asked is not read, nor one that needs more to be read ({got})")
# Not only drawings: a TIFF of which all rows are the same megabyte of the file, a PNG with texts that unpack to gigabytes, and a
# drawing with something from another file, that never comes.
pipe, wrong, before = TMP / "pipe.png", {}, peak(again=True)
for name, data, limit, why in (("rows.tif", hostile.tiff(), 1, "too long"), ("texts.png", hostile.png(), 10, "ended with"),
                               ("picture.svg", hostile.svg_with(pipe), 1, "too long"), ("style.svg", hostile.svg_with(pipe, style=True), 1, "too long")):
    journal.clear()
    got, took = timed(lambda: bp.read(put(name, data), 256, 256, limit=limit))   # noqa: B023
    if not got.isNull() or took > limit + 3 or why not in " ".join(journal):
        wrong[name] = got.size(), took, journal[:]
more = peak() - before
check(not wrong and more < 100, f"any kind that asks for a lot of work, memory or patience is given up ({wrong}), and not in our own memory ({more} MB)")
journal.clear()
data = hostile.tiff()
got = bp.read(data, limit=0.5), bp.read(SAMPLES["jpg"].read_bytes() + bytes(5 << 20))
check(got[0].isNull() and journal == [f"gave up on a picture of {len(data)} bytes (it took too long)"] and got[1] == bp.read(SAMPLES["jpg"]),
      f"nor the cover in a song; a large one arrives whole ({got}, {journal})")
few = bp.read(put("few.tif", hostile.tiff(20))), bp.read(hostile.png(1)), bp.read(hostile.png(3))
check([i.size().toTuple() for i in few] == [(8, 20), (64, 64), (64, 64)] and [len(i.text("0")) for i in few[1:]] == [7_900_000, 0],
      f"one of the same kind that asks for little is read; a text as long as a library stays where it is ({[len(i.text('0')) for i in few]})")
of_a_program = [Path(f"/proc/{p.pid}/{n}").read_text() for p in bp.free for n in ("limits", "oom_score_adj")]
limits = [re.search(rf"Max {what} size +(\d+)", text)[1] for text in of_a_program[::2] for what in ("data", "core file")]
# (1 is the kernel's sign for: no report either. Where no program may leave a core file, as in the containers of GitHub, it stays 0.)
core = ("1",) if resource.getrlimit(resource.RLIMIT_CORE)[1] else ("0", "1")
check(limits and int(limits[0]) <= 1 << 30 and limits[1] in core and of_a_program[1].strip() == "1000",
      f"what reads for us has a limit on its memory, goes first when the computer has none left, and that is no crash ({limits}, {of_a_program[1::2]})")

quiet = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import bugos_picture_reader as r\n"
                          "r.QUIET = 0.3; r.main()", str(PY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
try:
    code = quiet.wait(20)
except subprocess.TimeoutExpired:
    code = "still there"
    quiet.kill()
check(code == 0, f"a program that has nothing to read ends by itself ({code})")
bp.free.append(quiet)
check(bp.read(photo).size() == QSize(90, 60) and quiet not in bp.free, "and the next picture gets another one")
bp.free.clear()
bugos_picture_reader.prepare()
early = bp.free[0]
check(bp.read(photo).size() == QSize(90, 60) and bp.free == [early] and early.poll() is None, "one can be ready before the first picture")
parent = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import bugos_pictures as bp\n"
                           "bp.read(sys.argv[2], 256, 256, drawings=True, limit=60)", str(PY), str(slow)])
until(lambda: programs(parent.pid), 20)
time.sleep(1)     # (it has started, and is busy)
its_reader = programs(parent.pid)
parent.kill()
parent.wait()
check(its_reader and until(lambda: all(map(gone, its_reader)), 5), f"when a program of ours crashes, what read for it goes too ({its_reader})")

of_two = subprocess.run([sys.executable, "-c", "import ctypes, sys; sys.path.insert(0, sys.argv[1]); import bugos_pictures as bp\n"
                         "ctypes.CDLL(None).prctl(4, 0, 0, 0, 0); print(bp.read(sys.argv[2]).width(), bp.read(open(sys.argv[2], 'rb').read()).width())",
                         str(PY), photo], capture_output=True, text=True)
check(of_two.stdout.split() == ["90", "90"], f"a program that no other one may look into (it asks for passwords) can show pictures too ({of_two})")

# Programs that make a preview: a page of a PDF, a moment of a film.
_none, took = timed(lambda: bp.run(["sleep", "30"], limit=0.3))
stopped = threading.Event()
threading.Timer(0.3, stopped.set).start()
_none, took_2 = timed(lambda: bp.run(["sleep", "31"], stopped=stopped))
_none, took_3 = timed(lambda: (bp.run(["bugos-is-not-there"]), bp.run(["sleep", "32"], stopped=stopped)))
left = [c for p in programs() if (c := Path(f"/proc/{p}/cmdline").read_bytes().replace(b"\0", b" ")).startswith(b"sleep")]
check(took < 3 and took_2 < 3 and took_3 < 1 and not left, f"another program has a limit too, and stops too ({took:.1f}, {took_2:.1f}, {took_3:.1f} s, {left})")

# ------------------------------------------------------------------------------------------------- the picture that you look at
made: list = []
go_on = threading.Event()


def make(path: str, stop: threading.Event) -> str:
    made.append(Path(path).name)
    if "broken" in path:
        raise ValueError("broken")
    while "slow" in path and not stop.is_set() and not go_on.is_set():
        time.sleep(0.01)
    while "silent" in path:   # (a drive that does not answer)
        time.sleep(1)
    return f"{Path(path).name}{' (stopped)' if stop.is_set() else ''}"


def at_rest() -> bool:
    """Is it done with all pictures?"""
    return not any(job.is_alive() for job in viewer._threads)


viewer, there = bp.Viewer(make), []
viewer.there.connect(there.append)
first = put("first.png", b"1")
check(viewer.get(first) == "first.png" and viewer.get(put("broken.png", b"1")) == () and "broken" in journal[-1],
      "the picture that you look at is there at once, and one that goes wrong is only in the journal")
(got, took), (after, took_2) = timed(lambda: viewer.get(slow, 0.2)), timed(lambda: viewer.get(first))
check(got is None and took < 2 and after == "first.png" and took_2 < 0.29 and there == [], f"the next one does not wait for a slow one ({took:.2f}, {took_2:.2f} s, {there})")
got = viewer.get(slow, 0.05)
go_on.set()
check(got is None and until(lambda: there == [str(slow)], 5) and viewer.get(slow) == "slow.svg", f"a slow one that you wait for comes when it is ready ({there})")
made.clear()
viewer.ahead(first)
until(lambda: made and at_rest(), 5)
check(viewer.get(first) == "first.png" and made == ["first.png"], f"the next one is read while you look at this one, once ({made})")
viewer.ahead(first)
until(lambda: len(made) == 2 and at_rest(), 5)
put("first.png", b"another one")
check(viewer.get(first) == "first.png" and len(made) == 3, f"and again when it was changed since ({made})")
go_on.clear()
made.clear()
got = viewer.get(slow, 0.05)
viewer.ahead(first)
QTest.qWait(200)
check(got is None and made == ["slow.svg"] and viewer.get(first) == "first.png", f"the next one waits for the one that you wait for, until you go on ({made})")
viewer.get(slow, 0.05)
_none, took = timed(viewer.close)
check(took < 0.4 and until(at_rest, 5), f"closing does not wait for a slow one ({took:.2f} s)")
viewer.get("/net/silent.png", 0.05)
(got, took), (_none, took_2) = timed(lambda: viewer.get(first)), timed(viewer.close)
check(got == "first.png" and took < 0.3 and took_2 < 1 and all(job.daemon for job in viewer._threads),
      f"one on a drive that does not answer keeps nothing waiting: not the next one, not closing, not the end of the program ({took:.2f}, {took_2:.2f} s)")
check(until(lambda: [job.path for job in viewer._threads] == ["/net/silent.png"], 5), "and the pictures that you have seen do not stay in memory")

# --------------------------------------------------------------------------------------------------------- one that moves
RED, GREEN, BLUE = "#ff0000", "#00ff00", "#0000ff"


def shown(name: str, count: int, *what) -> tuple[bp.Film, list[str], float]:
    """This film, the colours that it showed when there were this many, and how long that took."""
    played, colours = bp.Film(put(name, hostile.gif(*what))), []
    played.frame.connect(lambda img: colours.append(img.pixelColor(3, 3).name()))
    return played, colours, timed(lambda: until(lambda: len(colours) >= count, 20))[1]


always, colours, took = shown("always.gif", 7, 3, 100)
reads = always._program.pid
check(colours[:7] == [RED, GREEN, BLUE] * 2 + [RED] and 0.5 < took < 5, f"a film shows one frame after the other, and starts again ({took:.1f} s, {colours})")
_none, took = timed(always.close)
many = len(colours)
QTest.qWait(300)
check(took < 0.9 and len(colours) == many and until(lambda: gone(reads), 5), f"until you close it: then what reads it goes too ({took:.2f} s, {len(colours)} of {many})")
some = {how: shown(f"some-{how}.gif", count, *how) for how, count in (((4, 20, None), 4), ((2, 20, 1), 4), ((1, 20, 0), 1))}
QTest.qWait(300)
check([c for _f, c, _t in some.values()] == [[RED, GREEN, BLUE, RED], [RED, GREEN] * 2, [RED]], f"as many times as the film says ({some})")
for played, _colours, _took in some.values():
    played.close()
broken, colours, _took = shown("broken.gif", 2, 3, 100)
journal.clear()
os.kill(broken._program.pid, 9)
check(until(lambda: journal, 5) and "gave up on frame" in journal[0] and set(colours) <= {RED, GREEN, BLUE}, f"what goes wrong in a film is only in the journal ({journal})")
broken.close()

# ------------------------------------------------------------------------------------------------------ the icon of a program
icon = bp.icon(put("icon.svg", hostile.svg(1)))
red = icon.pixmap(QSize(64, 64)).toImage()
check(red.size() == QSize(64, 64) and red.pixelColor(10, 10) == QColor("red") and red.pixelColor(60, 60).alpha() == 0, "the icon of a program can be a drawing")
check(bp.icon(TMP / "icon.svg") is icon and not bp.icon(photo).pixmap(48, 48).isNull(), "that is there once; or a picture")
chosen, off = (icon.pixmap(QSize(64, 64), 1.0, mode).toImage().pixelColor(10, 10) for mode in (QIcon.Mode.Selected, QIcon.Mode.Disabled))
check(chosen == QColor("red") and off.red() == off.green() == off.blue() and 100 < off.alpha() < 155,
      f"on a chosen row it has its own colours (Qt puts the accent colour over it), and it fades when it is off ({chosen.name()}, {off.getRgb()})")
check(not icon.name() and {16, 32, 128} <= {size.width() for size in icon.availableSizes()},
      "KWin gets the icon of a window as pictures in a few sizes, not as a name: it would read the file itself")
none = [n for n in ("", str(TMP / "nothing.svg"), "no/path.png", "no-such-icon", "no\0icon", f"{TMP}/no\0icon") if not bp.icon(n).isNull()]
none += [n for n in ("pdf.jpg", "pipe.png") if not bp.icon(TMP / n).pixmap(48, 48).isNull()]
check(not none, f"no icon when there is none ({none})")
way_around = f"/usr/..{put('slow-icon.svg', hostile.svg())}"
(got, took), (again, took_2) = (timed(lambda: bp.icon(n).pixmap(48, 48)) for n in (TMP / "slow-icon.svg", way_around))   # noqa: B023
check(got.isNull() and again.isNull() and took < 8 and took_2 < 0.5, f"and one that never ends is given up, once ({took:.1f}, {took_2:.1f} s)")

# B731: an app with its icon on a network drive that is off. The window of Quarantine, with all apps in it, never came. And a photo that was
# read before you asked for it, on a drive that went off since.
nas = TMP / "nas"
nas.mkdir()
for name in ("on.svg", "off.svg"):
    put(f"nas/{name}", hostile.svg(1))
photos = bp.Viewer(make)
photos.ahead(put("nas/photo.png", b"1"))
until(lambda: photos._jobs[str(nas / "photo.png")].done.is_set(), 5)
drive = SilentDrive(nas, TMP / "proc731")
drive.start()
drive.mount()
drive.on.set()
there = bp.icon(nas / "on.svg").pixmap(48, 48).toImage().pixelColor(5, 5)
drive.on.clear()
none = bp.icon(nas / "off.svg").isNull(), bp.icon(nas / "on.svg").isNull()
kept = bp._icons[str(nas / "on.svg")][1]
other, early = kept.pixmap(32, 32).toImage(), photos.get(nas / "photo.png")
asked = list(drive.questions)
drive.stop()
until(lambda: not silent._open, 5)
back = kept.pixmap(32, 32).toImage().pixelColor(3, 3), bp.icon(nas / "off.svg").pixmap(48, 48).toImage().pixelColor(5, 5)
photos.close()
check(there == QColor("red") and none == (True, True) and other.pixelColor(3, 3) != there and early == "photo.png" and not asked
      and back == (there, there), f"B731: no icon from a drive that does not answer, until it is back; and the photo that was read already "
      f"({there.name()}, {none}, {early}, asked {asked}, {[c.name() for c in back]})")

# An app brings its icon along, in a folder that belongs to the icon theme (a Flatpak has one). KDE finds it there, or Qt where there
# is no KDE; a program that lets them read it stands still for ever, so this is another one. The system has its own icons, in blue.
APPS, SYSTEM = TMP / "apps", TMP / "system"
for theme, more in (("BugOS", "Inherits=hicolor\n"), ("hicolor", "")):
    (SYSTEM / "icons" / theme).mkdir(parents=True)
    (SYSTEM / "icons" / theme / "index.theme").write_text(f"[Icon Theme]\nName={theme}\n{more}Directories=scalable/apps,apps/scalable\n" + "".join(
        f"[{place}]\nType=Scalable\nSize=48\nMinSize=8\nMaxSize=512\n" for place in ("scalable/apps", "apps/scalable")))
red = hostile.svg(1)


def bring(path: str, data: bytes = red) -> None:
    (APPS / path).parent.mkdir(parents=True, exist_ok=True)
    (APPS / path).write_bytes(data)


for name in ("folder", "application-x-executable"):
    bring(f"../system/icons/BugOS/apps/scalable/{name}.svg", red.replace(b"red", b"blue"))
for name in ("org.x.good", "org.x.b-c", "folder"):
    bring(f"icons/hicolor/scalable/apps/{name}.svg")
bring("icons/hicolor/scalable/apps/org.x.evil.svg", hostile.svg())
bring("icons/BugOS/apps/scalable/org.x.other.svg")
bring("pixmaps/org.x.loose.svg")
for side in (16, 128):
    bring(f"icons/hicolor/{side}x{side}/apps/org.x.sizes.png", b"")
    QImage(photo).scaled(side, side).save(str(APPS / f"icons/hicolor/{side}x{side}/apps/org.x.sizes.png"))
BY_NAME = '''
import json, sys, time
sys.path.insert(0, sys.argv[1])
import bugos_pictures as bp
from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
app = QApplication([])
kde = QIcon.themeName() == "BugOS"
if not kde:
    QIcon.setThemeSearchPaths([f"{folder}/icons" for folder in sys.argv[2:4]])
    QIcon.setThemeName("BugOS")
    bp._in_usr = lambda theme: [f"{sys.argv[3]}/icons/{theme}/apps/scalable/"]
for name in sys.argv[4:]:
    start = time.monotonic()
    image = bp.icon(name).pixmap(96, 96).toImage()
    print(json.dumps([name, [image.width(), image.pixelColor(20, 20).name() if image.width() > 20 else ""], time.monotonic() - start]), flush=True)
    if kde and name == "org.x.good":   # in every state it looks as KDE draws it
        for mode in (QIcon.Mode.Normal, QIcon.Mode.Selected, QIcon.Mode.Disabled):
            two = [i.pixmap(QSize(96, 96), 1.0, mode).toImage() for i in (bp.icon(name), QIcon.fromTheme(name))]
            rows = [[image.pixelColor(x, 20).getRgb()[3 if mode == QIcon.Mode.Disabled else 0:] for x in range(96)] for image in two]   # (its grey is darker)
            print(json.dumps([mode.name, max(abs(a - b) for ours, its in zip(*rows) for a, b in zip(ours, its)), 0]), flush=True)
'''
GOOD = ("org.x.good", "org.x.good.svg", "org.x.good.png", "org.x.good-symbolic", "org.x.good-not-here.png", "org.x.b-c", "org.x.b-c-d", "org.x.loose")
EVIL = ("org.x.evil", "org.x.evil.svg", "org.x.evil-symbolic")
OTHERS = ("org.x.other", "org.x.sizes", "folder", "folder-not-here", "application-x-executable", "org.x.nothing", "org-x")
try:
    said = subprocess.run([sys.executable, "-c", BY_NAME, str(PY), str(APPS), str(SYSTEM), *GOOD, *OTHERS, *EVIL], stdout=subprocess.PIPE, timeout=40,
                          env=os.environ | {"QT_QPA_PLATFORMTHEME": "kde", "XDG_CURRENT_DESKTOP": "KDE"}).stdout
except subprocess.TimeoutExpired as e:
    said = e.stdout or b""
looks = {name: (look, took) for name, look, took in map(json.loads, said.splitlines())}
RED = [96, "#ff0000"]
wrong = {name: looks.get(name) for name in (*GOOD, "org.x.other") if looks.get(name, "")[0] != RED}
check(not wrong, f"the icon of an app has a name too, as the icon theme does it: without the extension, or without what stands behind a dash ({wrong})")
wrong = {mode: looks[mode][0] for mode in ("Normal", "Selected", "Disabled") if mode in looks and looks[mode][0] > 4}
check(not wrong, f"and it looks as KDE draws it, also on a chosen row and when it is off ({wrong or ('Disabled' in looks or 'no KDE here')})")
wrong = {name: looks.get(name) for name in EVIL if name not in looks or looks[name][0] != looks["application-x-executable"][0] or looks[name][1] > 8}
check(not wrong, f"one that never ends does not stop the window: it looks like any program ({wrong or looks['org.x.evil']})")
wrong = {name: looks.get(name) for name in ("folder", "folder-not-here") if looks.get(name, [RED])[0][1] in ("", "#ff0000")}
check(not wrong and looks["org.x.sizes"][0][0] == 96 and looks["org.x.nothing"][0] == looks["org-x"][0] == [0, ""],
      f"what the system has stays its own, one of many sizes is large enough, and no name is no icon ({wrong}, {looks.get('org.x.sizes')}, {looks.get('org-x')})")
early, now = bp.icon("org.x.new").isNull(), []
for colour in (b"red", b"lime"):
    bring("icons/hicolor/64x64/apps/org.x.new.svg", red.replace(b"red", colour))
    now.append(bp.icon("org.x.new").pixmap(48, 48).toImage().pixelColor(10, 10).name())
check(early and now == ["#ff0000", "#00ff00"], f"an app that is new, or was updated, has its own icon at once ({early}, {now})")


# ---------------------------------------------------------------------------------- no program of ours reads a picture in another way
READS = {"QImageReader", "QMovie", "QSvgRenderer", "QSvgWidget", "loadFromData", "fromData", "addFile"}
PICTURE = {"QPixmap", "QImage", "QIcon", "QBitmap", "QSize"}
MADE = PICTURE | {"size", "iconSize", "toSize", "scaled", "copy", "transformed", "convertToFormat", "fromImage", "toImage", "pixmap", "grab"}
# These read what we made ourselves, or a name of our own or of KDE's (fromTheme() reads the icons of apps too, and a path).
OURS = {
    "bin/bugos-knip": ["QImage(str(folder / 'scherm.png'))"],                 # the screen, just now
    "bin/bugos-muziek": ["QImage.fromData(cover)"],                           # small_cover() made it
    "bin/bugos-settings": ["QIcon.fromTheme(c.icon)"],                        # KDE's own pages
    "bin/bugos-videos": ["QPixmap(jpg)"],                                     # the program that makes the previews wrote it
    "lib/bugos/python/bugos_files_tegels.py": ["QSvgRenderer(QByteArray(svg.encode()))"],                        # our own pictures of the types
    "lib/bugos/python/bugos_pages.py": ["QIcon(str(pad))", "QImageReader(pad)", "QPixmap(achtergrond_pad())"],   # our logo and background
    "lib/bugos/python/bugos_picture_reader.py": ["QImageReader(path)", "QImageReader(path, b'tga')"],            # with its limits
    "lib/bugos/python/bugos_pictures.py": ["QIcon(path)", "QIcon.fromTheme(one)"],                               # icon()
    "lib/bugos/python/bugos_settings_advanced.py": ["QIcon.fromTheme(m.icon)"],                                  # KDE's own pages
    "lib/bugos/python/bugos_settings_scherm.py":                                                                 # our backgrounds
        ["QPixmap(str(Path(pad) / 'contents' / 'screenshot.jpg') if Path(pad).is_dir() else pad)"],
    "lib/bugos/python/bugos_ui.py": ["QIcon.fromTheme(icon_name, QIcon.fromTheme('bugos-logo', QIcon('/usr/share/bugos/logo.svg')))",
                                     "QSvgRenderer(QByteArray(svg.encode()))"],                                  # our line icons
    "lib/bugos/python/bugos_widgets.py": ["QIcon.fromTheme(icoon)"],                                             # the sign of a Banner
}


def last_name(node: ast.AST) -> str:
    """'QImage' for QImage and for QtGui.QImage, 'loadFromData' for x.loadFromData."""
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def makers(tree: ast.Module) -> set[str]:
    """What gives a picture and not the path of one: our functions '-> QPixmap', our own kinds of QIconEngine."""
    return {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and f.returns is not None and last_name(f.returns) in PICTURE} \
        | {c.name for c in ast.walk(tree) if isinstance(c, ast.ClassDef) and any(last_name(b) == "QIconEngine" for b in c.bases)}


def ways(tree: ast.Module, made_by: set[str]) -> list[tuple[int, str]]:
    """Every call that may read a picture from a file or from bytes: (line, what it says)."""
    found = []
    for part in [p for top in tree.body for p in (top.body if isinstance(top, ast.ClassDef) else [top])]:   # each function
        nodes = list(ast.walk(part))
        calls = [n for n in nodes if isinstance(n, ast.Call) and n.args]
        pictures = {n.arg for n in nodes if isinstance(n, ast.arg) and n.annotation is not None and last_name(n.annotation) in PICTURE}

        def is_picture(node: ast.AST) -> bool:
            if isinstance(node, ast.IfExp):
                return is_picture(node.body) and is_picture(node.orelse)
            if isinstance(node, ast.BinOp):
                return is_picture(node.left)
            if isinstance(node, ast.Constant):
                return str(node.value).startswith("/usr/")          # (our own)
            return isinstance(node, ast.Name) and node.id in pictures or isinstance(node, ast.Call) and last_name(node.func) in made_by  # noqa: B023

        for n in nodes:
            if isinstance(n, ast.Assign) and is_picture(n.value):
                pictures |= {to.id for to in n.targets if isinstance(to, ast.Name)}
        for c in calls:
            name, first = last_name(c.func), c.args[0]
            text = isinstance(first, (ast.JoinedStr, ast.Constant)) or isinstance(first, ast.Call) and last_name(first.func) == "str"
            if not is_picture(first) and (
                    name in READS or name in PICTURE and name != "QSize" and len(c.args) == 1 or name == "setPixmap" and text
                    or name == "load" and isinstance(c.func, ast.Attribute) and last_name(c.func.value) in pictures
                    or name == "fromTheme" and not isinstance(first, ast.Constant)):
                found.append((c.lineno, ast.unparse(c)))
    return found


seen = ways(ast.parse('''
def one(self, path, data, label, app):
    QImageReader(path).read(); QtGui.QImage(str(path)); QPixmap(path); QMovie(str(path)); QIcon(f"{path}/icon.svg")
    a = QPixmap(); a.load(path); a.loadFromData(data); b = QImage.fromData(data); label.setPixmap(str(path)); QIcon.fromTheme(app.icon)
    return QIcon(path if path else a)
class Two:
    def three(self, pix: QPixmap, size: QSize, path):
        QIcon.fromTheme("folder")
        c = pix.scaled(9, 9); QPixmap(c); QPixmap(size * 2.0); QIcon(four(path)); QPixmap(40, 40); QIcon("/usr/share/x.svg"); json.load(path); QImage(); label.setPixmap(c)
def four(path) -> QPixmap: ...
'''), MADE | {"four"})
check(sorted(line for line, _text in seen) == [3] * 5 + [4] * 5 + [5], f"(the test finds every way to read a picture, and nothing else: {seen})")
sources = {}
for path in sorted((ROOT / "system_files").rglob("*")):
    if path.is_symlink() or not path.is_file() or path.suffix not in ("", ".py"):
        continue
    data = path.read_bytes()
    if path.suffix == ".py" or data.startswith(b"#!") and b"python" in data.partition(b"\n")[0]:
        sources[str(path.relative_to(ROOT / "system_files/usr"))] = ast.parse(data)
made_by = MADE.union(*map(makers, sources.values()))
others = {f"{name}:{line}": text for name, tree in sources.items() for line, text in ways(tree, made_by) if text not in OURS.get(name, [])}
check(len(sources) > 100 and not others, f"no program of ours reads a picture from outside in another way than with bugos_pictures ({others})")
unused = {name: missing for name, texts in OURS.items() if (missing := set(texts) - {text for _line, text in ways(sources[name], made_by)})}
check(not unused, f"(and the list of what we made ourselves is up to date: {unused})")

print()
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
