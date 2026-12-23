"""The program that reads the pictures from outside for bugos_pictures, with a limit on the work and the memory. What goes wrong
in here never harms the program that shows the picture.

There is no Qt in here until it has to read, so a program can have one ready before its own Qt is there: prepare().
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import math
import os
import re
import select
import subprocess
import sys
import threading
from pathlib import Path

# The kinds that are read, as QImageReader names them; the shell has the same list (shell/src/plaatjes.cpp). A PDF and an EPS
# are programs, an MNG can hold loops without an end, and the picture in a Krita file can unpack to gigabytes.
PIXELS = {"avci", "avif", "avifs", "bmp", "cur", "gif", "heic", "heif", "hej2", "ico", "jpeg", "jpg", "jxl", "pbm", "pgm", "png",
          "ppm", "tga", "tif", "tiff", "webp", "xbm", "xpm"}
DRAWINGS = {"svg", "svgz"}            # only where they are asked for
SCANS = 100                           # a JPEG that comes in bit by bit goes over all its pixels some ten times

HEAD = 768                            # MB for the program itself and for what stands in front of the pixels
TIMES = 6                             # and so many times the pixels to work with: HEIC and JPEG XL take the most, 24 bytes for each
QUIET = 30                            # seconds without work, and the program ends
free: list[subprocess.Popen] = []     # programs that wait for the next picture


def start() -> subprocess.Popen:
    program = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, cwd="/",
        start_new_session=True,
        # Without PATH an SVG with an EPS in it starts nothing either. And nothing of the desktop: it has no window.
        env={**os.environ, "PATH": "", "QT_QPA_PLATFORM": "offscreen", "QT_QPA_PLATFORMTHEME": ""})
    with contextlib.suppress(OSError):   # a photo in pieces of 1 MB: a thread waits for its turn in Python after each of them
        fcntl.fcntl(program.stdout, fcntl.F_SETPIPE_SZ, 1 << 20)
    threading.Thread(target=program.wait, daemon=True, name="bugos-pictures").start()   # (so it is really gone when it ends)
    return program


def prepare() -> None:
    """A picture comes in a moment: to start takes as long as to read a photo."""
    with contextlib.suppress(OSError):
        free.append(start())


# ======================================================================================================= the program

_PART = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")   # a part of a JPEG starts (FF 00 and FF D0 to D7 stand between the pixels)


def endless(path: str) -> bool:
    """Does this JPEG go over its pixels more often than a photo does? Of an ordinary one only the start is read."""
    with open(path, "rb") as f:
        data, at, scans, colours = f.read(1 << 18), 2, 0, b""
        for _turn in range(10_000):              # (nor has a photo so many parts)
            part = _PART.search(data, at)
            if (part is None or part.end() + 65535 > len(data)) and (more := f.read(1 << 28)):
                if len(data) > 1 << 28:
                    return True                  # nobody makes one of more than 256 MB that way
                data += more
                continue
            if part is None or part[0] == b"\xff\xd9":
                return False                     # the end (a phone can put a film after it)
            kind, at = part[0][1], part.end()
            if kind in (0xC0, 0xC1):             # not bit by bit
                colours = data[at + 7:at + 8]
            elif kind == 0xDA:
                if scans == 0 and data[at + 2:at + 3] == colours:
                    return False                 # all colours at once: Qt accepts only the end after it
                scans += 1
                if scans > SCANS:
                    break
            if kind >= 0xC0 and kind != 0xD8:    # (Qt does not step over what stands after any other)
                at += max(2, int.from_bytes(data[at:at + 2]))
    return True


def main() -> None:
    """One job after the other: a line of JSON comes in, what there is to say about the picture and its pixels go out. A signal
    ends us when it is too much work, also in the middle of Qt."""
    import resource
    import signal
    signal.pthread_sigmask(signal.SIG_SETMASK, [])      # (whatever the thread that started us did not want to hear)
    with contextlib.suppress(ValueError):
        resource.setrlimit(resource.RLIMIT_CORE, (1, 1))   # no memory left is no crash to report (with 0 it would still be one)
    with contextlib.suppress(OSError):
        Path("/proc/self/oom_score_adj").write_text("1000")   # when the computer has no memory left, this goes first
    fcntl.fcntl(1, fcntl.F_SETOWN, os.getpid())
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)        # what Qt says about odd files is not for the journal
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QImageReader

    half = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") >> 21   # MB: half of what the computer has

    def room(*megabytes: int) -> None:
        resource.setrlimit(resource.RLIMIT_DATA, (min(half, *megabytes) << 20, resource.getrlimit(resource.RLIMIT_DATA)[1]))

    def open_file(path: str, drawings: bool) -> QImageReader:
        """Upright as the camera held it. For a file that is not read: one without a kind, and its picture is empty."""
        with contextlib.suppress(OSError):
            if os.path.isfile(path):                    # (not a pipe: Qt would wait until somebody writes in it)
                found = QImageReader(path)
                kind = bytes(found.format().data()).decode()
                if kind in ("cur", "ico") and not found.imageCount():
                    # Without a name a TGA starts as a cursor does (one with no pictures in it), and which of the two Qt asks
                    # first depends on the order of the files of its plugins.
                    tga = QImageReader(path, b"tga")
                    tga.setAutoDetectImageFormat(False)
                    if tga.canRead():
                        found, kind = tga, "tga"
                if (kind in PIXELS or drawings and kind in DRAWINGS) and not (kind in ("jpeg", "jpg") and endless(path)):
                    found.setAutoTransform(True)
                    return found
        return QImageReader()

    def read(found: QImageReader, width: int, height: int, how: str, most: int, memory: int, **_job) -> tuple[dict, QImage]:
        kind = bytes(found.format().data()).decode()
        if not kind:
            return {}, QImage()
        many = found.imageCount()                       # (first: Qt counts the pages of a TIFF from where it is in the file)
        if kind in {"avci", "heic", "heif", "hej2"}:    # (the size is known when all of it is unpacked)
            room(HEAD + TIMES * most, memory)
        size = found.size()
        pixels = size.width() * size.height() / 2**20 if size.isValid() else math.inf
        room(HEAD + TIMES * math.ceil(min(most, pixels * 4)), memory)
        head = {"kind": kind, "width": size.width(), "height": size.height(), "many": many, "loops": found.loopCount(),
                "megabytes": min(most, pixels * (QImage.toPixelFormat(found.imageFormat()).bitsPerPixel() or 32) / 8)}
        head["moves"] = found.supportsAnimation() and many != 1
        if width and size.isValid():
            new = size.scaled(QSize(width, height), Qt.AspectRatioMode.KeepAspectRatioByExpanding if how == "fill" else
                              Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1))
            if how == "fit" or how == "icon" and kind in DRAWINGS or new.width() < size.width() or new.height() < size.height():
                found.setScaledSize(new)
        got = QImage() if how == "facts" else found.read()
        return head | {"delay": found.nextImageDelay()}, got

    _app = QGuiApplication([])                          # (the letters in an SVG, and how many dots go in a metre)
    jobs, out, film = select.poll(), sys.stdout.buffer, None
    jobs.register(0, select.POLLIN)
    while jobs.poll(None if film else QUIET * 1000) and (line := sys.stdin.buffer.readline()):
        job, data = json.loads(line), None
        if job["bytes"]:                                # not a file: they stand behind the job
            data = open(os.memfd_create("picture"), "wb", 0)
            data.write(sys.stdin.buffer.read(job["bytes"]))
            job["path"] = f"/proc/self/fd/{data.fileno()}"
        # For a photo only the work counts: on a slow drive it takes as long as it takes. A drawing can wait for ever for
        # another file, so there the clock counts.
        clock = signal.ITIMER_REAL if job["drawings"] else signal.ITIMER_PROF
        signal.setitimer(clock, job["limit"])
        # And when the program that waits for our answer is gone, so are we (SIGIO). Not with the pipe that the jobs come from:
        # that signal can also be a late one for this job.
        fcntl.fcntl(1, fcntl.F_SETFL, os.O_ASYNC)
        room(HEAD, job["memory"])
        QImageReader.setAllocationLimit(job["most"])
        found = film if film and job["frame"] else open_file(job["path"], job["drawings"])
        film = None if job["frame"] is None else found  # (it stays open for its next frame)
        head, got = read(found, **job)
        fcntl.fcntl(1, fcntl.F_SETFL, 0)
        signal.setitimer(clock, 0)
        profile = got.colorSpace().iccProfile().data()  # (also one that Qt does not know: it goes back into a photo that you crop)
        if not got.isNull():
            head["pixels"] = [got.width(), got.height(), got.format().value, got.sizeInBytes(), len(profile)]
            texts = {key: got.text(key) for key in got.textKeys()}
            head |= {"colours": got.colorTable(), "dots": [got.dotsPerMeterX(), got.dotsPerMeterY()],
                     "texts": texts if sum(map(len, texts.values())) < 1 << 24 else {}}   # (no program of ours wants a book)
        head = json.dumps(head).encode()
        out.write(len(head).to_bytes(4) + head)
        if not got.isNull():
            out.write(profile)
            out.write(got.constBits())
        out.flush()
        del got, found, data
    os._exit(0)


if __name__ == "__main__":
    main()
