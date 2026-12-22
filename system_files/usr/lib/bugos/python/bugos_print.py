"""BugOS printing: the rules behind the Print window (no Qt here, so it is easy to test).

Who uses it:
  - bugos-portal (org.freedesktop.impl.portal.Print): Flatpak apps and GTK apps (Firefox, GIMP, LibreOffice as a
    Flatpak) ask the portal to print. PreparePrint shows our window (bugos-print) and gives the app the settings it
    renders with; Print then gets the finished document (a PDF) and we send it to the printer with lp, or save it.
  - BugOS's own apps (PDF reader, Text editor, Photos) show the same window in their own process.

The window and the portal talk in one line of JSON:

  request (to bugos-print, on stdin):
    title     the document's name ("Invoice March")
    app       who asks (an app id), for the window title only
    printer, copies, pages ("all", "ranges", "current"), ranges ("1-3, 5"), orientation ("portrait"/"landscape"),
    two_sided (bool), color (bool), paper ("A4"): what the app suggested (from its last print), all optional
    current    the app can print 'this page' (bool)
    page_count how many pages, if known (0 = unknown)

  answer (from bugos-print, on stdout):
    result    "print", "pdf" (save as PDF) or "cancel"
    printer, copies, pages, ranges, orientation, two_sided, color, paper: what was chosen
    sheet     the size of that paper, when only the printer's driver knows it (see Choice)
    pdf_path  where to save, for "pdf"
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from bugos_base import fit_name

OK, CANCELLED, OTHER = 0, 1, 2      # the portal's response codes

# Paper: (our key, GTK name, width mm, height mm). The key is the CUPS PageSize name.
PAPERS = {
    "A4": ("iso_a4", 210.0, 297.0), "A5": ("iso_a5", 148.0, 210.0), "A3": ("iso_a3", 297.0, 420.0),
    "A6": ("iso_a6", 105.0, 148.0), "ISOB5": ("iso_b5", 176.0, 250.0), "Letter": ("na_letter", 215.9, 279.4),
    "Legal": ("na_legal", 215.9, 355.6), "4x6": ("na_index-4x6", 101.6, 152.4),
    "Photo4x6": ("na_index-4x6", 101.6, 152.4), "EnvDL": ("iso_dl", 110.0, 220.0),
    "Env10": ("na_number-10", 104.775, 241.3), "Card4x6": ("na_index-4x6", 101.6, 152.4),
    "100x150mm": ("om_small-photo", 100.0, 150.0),
}
GTK_TO_PAPER = {v[0]: k for k, v in PAPERS.items() if k not in ("Photo4x6", "Card4x6")}
PHOTO = ("4x6", "Photo4x6", "Card4x6", "100x150mm")         # the names that printers have for paper of 10 x 15 cm
DEFAULT_MARGIN_MM = 6.35


@dataclass
class Choice:
    printer: str = ""
    copies: int = 1
    pages: str = "all"              # "all", "ranges" or "current"
    ranges: str = ""                # as you type it: "1-3, 5"
    orientation: str = "portrait"
    two_sided: bool = False
    color: bool = True
    paper: str = "A4"
    sheet: tuple[float, ...] | None = None      # its size if it is not in PAPERS, as sheet_of() gives it
    result: str = "print"           # "print", "pdf" or "cancel"
    pdf_path: str = ""
    extra: dict = field(default_factory=dict)

    def as_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def same_paper(paper: str | None) -> tuple[str, ...]:
    """This paper, and the other names that a printer can have for it."""
    return (paper, *PHOTO) if paper in PHOTO else (paper,) if paper else ()


def last_paper(settings: dict, page_setup: dict) -> str:
    """The paper of an app's last print, by the name that the printer has for it ("" for none). GTK has that name in
    PPDName, or in "ppd_…" for a paper that it does not know. An app that keeps no page setup sends a new one, with
    the sheet of your country: that is no choice, so then the settings count, or else the printer's own paper."""
    paper = _s(page_setup.get("PPDName"))
    if paper and paper not in ("A4", "Letter"):
        return GTK_TO_PAPER.get(paper, paper)
    name = _s(page_setup.get("Name") or settings.get("paper-format")).removeprefix("custom-")
    return GTK_TO_PAPER.get(name) or name.partition("ppd_")[2]


def sheet_of(c: Choice) -> tuple[float, ...]:
    """The paper in mm: its width and height, and what stays white at the left, the top, the right and the bottom.
    From our own list, from the printer's driver, from its name ("w79h252": points), or else an A4."""
    if c.paper not in PAPERS:
        if c.sheet:
            return c.sheet
        m = re.match(r"w(\d+)h(\d+)", c.paper)
        if m:
            w, h = (int(points) * 25.4 / 72 for points in m.groups())
            return (w, h, *[min(DEFAULT_MARGIN_MM, w / 20, h / 20)] * 4)
    return (*PAPERS.get(c.paper, PAPERS["A4"])[1:], *[DEFAULT_MARGIN_MM] * 4)


def clean_sheet(numbers) -> tuple[float, ...] | None:
    """The six numbers of sheet_of(), if they can be those of a real sheet."""
    if (not isinstance(numbers, (list, tuple)) or len(numbers) != 6
            or not all(isinstance(x, (int, float)) and 0 <= x < 100_000 for x in numbers)):
        return None
    w, h, left, top, right, bottom = numbers
    return tuple(float(x) for x in numbers) if left + right < w and top + bottom < h else None


# ================================================================================================= page ranges

def parse_ranges(text: str, page_count: int = 0) -> list[tuple[int, int]] | None:
    """'1-3, 5, 8-' -> [(1, 3), (5, 5), (8, page_count)] (1-based, as you see them). None if it makes no sense."""
    text = text.replace(" ", "").replace(";", ",").replace("–", "-")
    if not text:
        return None
    out = []
    for part in text.split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)-(\d*)|(\d+)", part)
        if not m:
            return None
        if m.group(3):
            a = b = int(m.group(3))
        else:
            if not m.group(1) and not m.group(2):
                return None
            a = int(m.group(1)) if m.group(1) else 1
            if m.group(2):
                b = int(m.group(2))
            elif page_count:
                b = page_count
            else:
                return None
        if a < 1 or b < a or (page_count and b > page_count):
            return None
        out.append((a, b))
    return out or None


def gtk_ranges(ranges: list[tuple[int, int]]) -> str:
    """GtkPrintSettings counts from 0: [(1, 3), (5, 5)] -> '0-2,4'."""
    return ",".join(f"{a - 1}" if a == b else f"{a - 1}-{b - 1}" for a, b in ranges)


def from_gtk_ranges(text: str) -> str:
    """'0-2,4' -> '1-3, 5' (for the field in the window)."""
    out = []
    for part in text.split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            continue
        a = int(m.group(1)) + 1
        b = int(m.group(2)) + 1 if m.group(2) else a
        out.append(f"{a}" if a == b else f"{a}-{b}")
    return ", ".join(out)


def cups_ranges(ranges: list[tuple[int, int]]) -> str:
    """For lp -o page-ranges=: [(1, 3), (5, 5)] -> '1-3,5'."""
    return ",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges)


def page_list(c: Choice, page_count: int, current: int = 0) -> list[int] | None:
    """The pages to print, counted from 0 (the way our own apps draw them); None for the whole document.
    A range past the end is cut off at the last page; pages appear once, in order."""
    if c.pages == "current":
        return [max(0, min(current, page_count - 1))] if page_count > 0 else None
    if c.pages != "ranges":
        return None
    ranges = parse_ranges(c.ranges, page_count) or parse_ranges(c.ranges)
    if not ranges:
        return None
    last = page_count if page_count > 0 else max(b for _a, b in ranges)
    return sorted({p - 1 for a, b in ranges for p in range(a, min(b, last) + 1)})


# ================================================================================================= the portal

def _s(v) -> str:
    return v if isinstance(v, str) else str(v) if isinstance(v, (int, float)) else ""


def request_from_portal(app_id: str, title: str, settings: dict, page_setup: dict, options: dict) -> dict:
    """The portal's PreparePrint (GtkPrintSettings and GtkPageSetup as plain values) -> our request."""
    req: dict = {"title": _s(title)[:300], "app": _s(app_id)[:200], "current": False, "page_count": 0}
    if settings.get("printer"):
        req["printer"] = _s(settings["printer"])
    try:
        req["copies"] = max(1, min(999, int(_s(settings.get("n-copies") or "1"))))
    except ValueError:
        req["copies"] = 1
    pages = _s(settings.get("print-pages"))
    if pages in ("all", "ranges", "current"):
        req["pages"] = pages
    if settings.get("page-ranges"):
        req["ranges"] = from_gtk_ranges(_s(settings["page-ranges"]))
    orientation = _s(page_setup.get("Orientation") or settings.get("orientation"))
    if orientation in ("portrait", "landscape", "reverse_portrait", "reverse_landscape"):
        req["orientation"] = "landscape" if "landscape" in orientation else "portrait"
    duplex = _s(settings.get("duplex"))
    if duplex:
        req["two_sided"] = duplex in ("horizontal", "vertical")
    if _s(settings.get("use-color")) in ("true", "false"):
        req["color"] = _s(settings["use-color"]) == "true"
    paper = last_paper(settings, page_setup)
    if paper:
        req["paper"] = paper
    if options.get("modal") is not None:
        req["modal"] = bool(options["modal"])
    return req


def clean_request(raw) -> dict:
    r = raw if isinstance(raw, dict) else {}
    out = {"title": _s(r.get("title"))[:300], "app": _s(r.get("app"))[:200],
           "current": bool(r.get("current")), "page_count": 0}
    try:
        out["page_count"] = max(0, int(r.get("page_count") or 0))
    except (TypeError, ValueError):
        pass
    for key in ("printer", "ranges", "paper"):
        if isinstance(r.get(key), str):
            out[key] = r[key][:200]
    if r.get("pages") in ("all", "ranges", "current"):
        out["pages"] = r["pages"]
    if r.get("orientation") in ("portrait", "landscape"):
        out["orientation"] = r["orientation"]
    for key in ("two_sided", "color"):
        if isinstance(r.get(key), bool):
            out[key] = r[key]
    try:
        out["copies"] = max(1, min(999, int(r.get("copies") or 1)))
    except (TypeError, ValueError):
        out["copies"] = 1
    return out


def read_answer(text: str) -> Choice | None:
    """The window's last line of JSON -> Choice (None: no answer, it crashed)."""
    lines = [x for x in (text or "").strip().splitlines() if x.strip()]
    if not lines:
        return None
    try:
        d = json.loads(lines[-1])
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("result") not in ("print", "pdf", "cancel"):
        return None
    c = Choice()
    for k in ("printer", "pages", "ranges", "orientation", "paper", "result", "pdf_path"):
        if isinstance(d.get(k), str):
            setattr(c, k, d[k])
    for k in ("two_sided", "color"):
        if isinstance(d.get(k), bool):
            setattr(c, k, d[k])
    c.sheet = clean_sheet(d.get("sheet"))
    try:
        c.copies = max(1, min(999, int(d.get("copies") or 1)))
    except (TypeError, ValueError):
        c.copies = 1
    ppd = (d.get("extra") or {}).get("ppd") if isinstance(d.get("extra"), dict) else None
    if isinstance(ppd, dict):
        clean = {}
        for k in ("two_sided", "color"):
            v = ppd.get(k)
            if isinstance(v, dict) and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", x)
                                           for x in v.values()):
                clean[k] = dict(v)
        c.extra["ppd"] = clean
    if c.pages not in ("all", "ranges", "current"):
        c.pages = "all"
    if c.orientation not in ("portrait", "landscape"):
        c.orientation = "portrait"
    return c


def portal_settings(c: Choice, page_count: int = 0) -> dict[str, str]:
    """Choice -> GtkPrintSettings for the app (all values are text)."""
    s = {"n-copies": str(c.copies), "collate": "true", "orientation": c.orientation,
         "duplex": "horizontal" if c.two_sided else "simplex", "use-color": "true" if c.color else "false",
         "print-pages": "all"}
    if c.result == "print" and c.printer:
        s["printer"] = c.printer
    if c.pages == "ranges":
        r = parse_ranges(c.ranges, page_count)
        if r:
            s["print-pages"] = "ranges"
            s["page-ranges"] = gtk_ranges(r)
    elif c.pages == "current":
        s["print-pages"] = "current"
    w, h = sheet_of(c)[:2]
    s["paper-format"] = PAPERS[c.paper][0] if c.paper in PAPERS else f"custom-ppd_{c.paper}"
    s["paper-width"] = f"{w:g}"
    s["paper-height"] = f"{h:g}"
    if c.result == "pdf":
        s["output-file-format"] = "pdf"
    return s


def portal_page_setup(c: Choice, incoming: dict | None = None) -> dict:
    """Choice -> GtkPageSetup: paper (name and mm), margins and the orientation. The margins are the app's, or 6.35 mm;
    on a paper that is not in PAPERS (a label) those of the printer: the app's were for the paper that it had."""
    ours = c.paper in PAPERS
    w, h, *edges = sheet_of(c)
    out: dict = {"PPDName": c.paper, "Name": PAPERS[c.paper][0] if ours else f"ppd_{c.paper}", "DisplayName": c.paper,
                 "Width": w, "Height": h, "Orientation": c.orientation}
    for key, edge in zip(("MarginLeft", "MarginTop", "MarginRight", "MarginBottom"), edges, strict=True):
        v = (incoming or {}).get(key) if ours else None
        out[key] = float(v) if isinstance(v, (int, float)) and 0 <= v < 100 else edge
    return out


# ================================================================================================= printing

def lp_command(c: Choice, path: str, title: str = "", ppd: dict | None = None,
               page_count: int = 0, apply_ranges: bool = False) -> list[str]:
    """The lp command for this choice. ppd: the printer's own names, as bugos_config.printer_keuzes found them
    ({'two_sided': {'een': 'None', 'twee': 'DuplexNoTumble'}, 'color': {'kleur': 'RGB', 'zw': 'Gray'}}); without
    them the standard IPP names, which every CUPS printer understands, and only for what was chosen: a printer that is
    set to two sides stays so when the window has nothing to choose there.
    apply_ranges: let CUPS pick the pages, for a document that was finished before you chose them (other documents
    have only those pages already)."""
    cmd = ["lp", "-d", c.printer, "-n", str(c.copies), "-o", "collate=true"]
    if title:
        cmd += ["-t", re.sub(r"[\x00-\x1f]", " ", title)[:200]]
    ppd = ppd or {}
    sides = ppd.get("two_sided") or {}
    if sides:
        cmd += ["-o", f"Duplex={sides['twee'] if c.two_sided else sides['een']}"]
    elif c.two_sided:
        cmd += ["-o", "sides=two-sided-long-edge"]
    colors = ppd.get("color") or {}
    if colors:
        cmd += ["-o", f"ColorModel={colors['kleur'] if c.color else colors['zw']}"]
    elif not c.color:
        cmd += ["-o", "print-color-mode=monochrome"]
    if re.fullmatch(r"(?!Custom\.WIDTH)[^\s,'\"\\{}]+", c.paper):      # a name of a paper, as lpoptions -l gives it
        cmd += ["-o", f"media={c.paper}"]
    if apply_ranges and c.pages == "ranges":
        r = parse_ranges(c.ranges, page_count)
        if r:
            cmd += ["-o", f"page-ranges={cups_ranges(r)}"]
    return [*cmd, "--", path]


def default_pdf_path(title: str, folder: Path | None = None) -> Path:
    """~/Documents/<title>.pdf, with ' (2)' when that is taken. Never a path out of the folder."""
    if folder is None:
        docs = ""
        try:
            docs = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=3,
                                  check=False).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        folder = Path(docs) if docs and Path(docs).is_dir() else Path.home() / "Documents"
    name = re.sub(r'[\\/\x00-\x1f:*?"<>|]', " ", title or "").strip(" .") or "Document"
    name = name[:120]
    if name.lower().endswith(".pdf"):
        name = name[:-4]
    p = folder / fit_name(name, ".pdf")
    n = 2
    while p.exists():
        p = folder / fit_name(name, ".pdf", f" ({n})")
        n += 1
    return p


def save_pdf(src_fd: int, dst: str) -> bool:
    """Copy the document (the portal's file descriptor) to dst, via a temporary file next to it."""
    tmp = Path(dst).with_name(fit_name(Path(dst).name, ".part"))
    try:
        with os.fdopen(os.dup(src_fd), "rb") as f_in, open(tmp, "wb") as f_out:
            try:
                f_in.seek(0)
            except OSError:
                pass
            shutil.copyfileobj(f_in, f_out)
        os.replace(tmp, dst)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def save_pages_command(c: Choice, src: str) -> list[str]:
    """The program that writes the chosen pages of the PDF src to c.pdf_path (this module, see save_pages). On its own,
    not in the portal's service: a strange document of one app must not stop Print in all the others."""
    return [sys.executable, str(Path(__file__).resolve()), c.ranges, src, c.pdf_path]


def save_pages(ranges: str, src: str, dst: str) -> None:
    """Write only these pages of a PDF ("1-3, 5") to dst, via a temporary file next to it."""
    from pypdf import PdfReader, PdfWriter
    reader, writer = PdfReader(src), PdfWriter()
    pages = page_list(Choice(pages="ranges", ranges=ranges), len(reader.pages))
    if not pages:
        raise ValueError(f"no page {ranges!r} in a document of {len(reader.pages)} pages")
    for p in pages:
        writer.add_page(reader.pages[p])
    tmp = Path(dst).with_name(fit_name(Path(dst).name, ".part"))
    try:
        with open(tmp, "wb") as f:
            writer.write(f)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def pdf_complete(path: str | Path) -> bool:
    """Is this PDF on the disk up to its last line? Qt does not tell when a write failed (a full disk, a network
    drive that is gone): the functions that draw all say True, and the end of the file is missing."""
    try:
        with open(path, "rb") as f:
            os.fsync(f.fileno())        # a network drive may refuse only now
            f.seek(-32, os.SEEK_END)
            return f.read().rstrip().endswith(b"%%EOF")
    except OSError:
        return False


def lp_program() -> str:
    """lp, or BUGOS_LP (the tests use a fake one)."""
    return os.environ.get("BUGOS_LP") or "lp"


def send_to_printer(c: Choice, path: str, title: str = "", ppd: dict | None = None, timeout: int = 60) -> bool:
    """Hand a finished PDF to CUPS. lp returns once CUPS has its own copy, so the file can go right after."""
    cmd = lp_command(c, path, title, ppd)
    cmd[0] = lp_program()
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                              check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def kde_wanted() -> bool:
    """Always KDE's print window: BUGOS_PRINT=kde, or the file ~/.config/bugos/print-kde."""
    if os.environ.get("BUGOS_PRINT") == "kde":
        return True
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return (config / "bugos" / "print-kde").exists()


if __name__ == "__main__":
    save_pages(*sys.argv[1:])
