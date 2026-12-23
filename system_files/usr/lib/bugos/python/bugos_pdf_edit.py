"""Fill in forms, sign and add notes to a PDF, for the PDF reader (bugos-pdf). No window here: so it can be tested.

  available()                     is pypdf there (the part that reads and writes form fields)?
  Source                          the PDF as it was opened, also when the file is moved, replaced or deleted meanwhile
  has_form(src, password)         is it a form? (for a PDF that is protected: bugos_pdf cannot look into that one)
  read_fields(src, password)      the form fields: what kind, where on which page, what is filled in
  others_notes(src, password)     the pages on which others put something: a stamp, a note, a highlight, pen strokes
  Mark                            something put on a page: a signature, a text, a note, a highlight, a tick
  paint_mark(), paint_field()     draw them with a QPainter: on the screen and in the saved PDF, the same drawing
  save(src, dst, ...)             write the PDF: the fields filled in, the marks laid onto the pages; or everything
                                  'flattened' into the pages, so every program and every printer shows it the same.
                                  Pypdf writes the file; what each box looks like in other programs is our own drawing
  SignatureStore                  the drawn signature, kept for next time (only on this computer, only for you)

Positions are in points (1/72 inch) from the top-left corner of the page as you see it, like QPdfDocument gives
them: the page's rotation and crop box are already applied. PageBox turns them into PDF user space and back.

Qt's PDF engine (PDFium without its form part) never draws form fields, not even values that are already filled
in. That is why the reader paints the fields itself with paint_field().
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import bugos_files_silent as silent
from bugos_base import fit_name, t

# Field flags (PDF 32000, 12.7.3.1 and the tables for each field type), counted from bit 1.
FF_READONLY = 1 << 0
FF_MULTILINE = 1 << 12
FF_PASSWORD = 1 << 13
FF_RADIO = 1 << 15
FF_PUSHBUTTON = 1 << 16
FF_COMBO = 1 << 17
FF_EDIT = 1 << 18
FF_COMB = 1 << 24
# Flags of an annotation (12.5.3): it is there, but not to be seen.
HIDDEN = 1 << 1 | 1 << 5

MARK_KINDS = ("signature", "text", "note", "highlight", "tick")
INK = "#1B2A5E"           # signature and text on the page: dark blue-black ink, like a pen
NOTE_BG, NOTE_EDGE = "#FFF1A8", "#D9B526"
HIGHLIGHT = (255, 214, 0, 105)
INK_FIELD = (17, 17, 17)  # the letters in a field, unless the form has a colour for them
CHOSEN = (153, 193, 218)  # the chosen line in a list, as in other PDF readers
FIELD_BG = (221, 230, 255, 150)   # where you can type, as in other PDF readers (only on the screen)
NOTE_WIDTH = 170.0
WRITING = 10.0            # seconds that a drive gets to take what you save


class SaveError(Exception):
    """Saving did not work; the message is meant for the person (already translated)."""


def available() -> bool:
    try:
        import pypdf  # noqa: F401
    except ImportError:
        return False
    return True


# ===================================================================================================== the file

class Source:
    """The PDF as it was when you opened it. What you fill in is saved from here, so your answers do not depend on what
    happens to the file in the meantime: moved, replaced, written over or deleted."""

    IN_MEMORY = 100 * 1024 * 1024   # up to this size keep() holds the whole PDF; of a bigger one only the open file

    def __init__(self, path, copy: Callable[[int], None] | None = None):
        """copy: the drive of this file can stop answering (bugos_files_silent), so everything is read from a copy on the disk of this
        computer (B723). It hears how much is there, in percent."""
        self._file = open(path, "rb")   # noqa: SIM115 - open as long as the PDF is
        self._mark = self._mark_of(os.fstat(self._file.fileno()))
        self._later: set[tuple[int, int]] = set()   # versions of after this one that were seen
        self._data: bytes | None = None
        self._ends = b""
        if copy is not None:
            self._file = self._copied(self._file, copy)

    def _copied(self, there, tell: Callable[[int], None]):
        try:
            here = tempfile.TemporaryFile(dir="/var/tmp")   # noqa: SIM115
        except OSError:
            return there
        count = 0
        while piece := there.read(1 << 20):   # (when this goes wrong whoever opens it has to say so)
            count += len(piece)
            try:
                here.write(piece)
                here.flush()
            except OSError:                    # no room for it: then from where it is
                here.close()
                return there
            tell(min(99, 100 * count // max(1, self.size())))
        there.close()
        return here

    @staticmethod
    def _mark_of(st: os.stat_result) -> tuple[int, int, int, int]:
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns

    def keep(self) -> None:
        """Somebody starts filling in: from now on the contents have to stay what they are."""
        try:
            if self._mark[2] <= self.IN_MEMORY:
                self._file.seek(0)
                self._data = self._file.read()
            else:
                self._ends = self._ends_of(self._file)
        except OSError:                 # the stick is out: saving will say so
            pass

    @staticmethod
    def _ends_of(fh) -> bytes:
        """The first and the last megabyte. The end of a PDF says where everything is: other contents, another end."""
        size = fh.seek(0, os.SEEK_END)
        fh.seek(0)
        first = fh.read(1 << 20)
        fh.seek(max(0, size - (1 << 20)))
        return size.to_bytes(8, "big") + first + fh.read(1 << 20)

    def let_go(self) -> None:
        """Nobody fills in any more: the memory is free again."""
        self._data = None

    def in_memory(self) -> bool:
        return self._data is not None

    def data(self) -> bytes | None:
        return self._data

    def path(self) -> str:
        """Opens the very file that was opened, also when there is another one with its name now or none at all."""
        return f"/proc/self/fd/{self._file.fileno()}"

    def stream(self):
        """The PDF to read from, at its start."""
        if self._data is not None:
            return io.BytesIO(self._data)
        self._file.seek(0)
        return self._file

    def size(self) -> int:
        return self._mark[2]

    def newer(self, path) -> bool:
        """Is there another version at this path than the ones that were seen? For a network drive, where also another computer writes."""
        return (mark := self._mark_of(os.stat(path))[2:]) != self._mark[2:] and mark not in self._later

    def seen(self, other: Source) -> None:
        self._later.add(other._mark[2:])

    def unchanged(self, path) -> bool:
        """Is this path still the same file with the same date? (Its rights or its labels can have changed.)"""
        try:
            return self._mark_of(os.stat(path)) == self._mark
        except OSError:
            return False

    def written_over(self, path) -> bool:
        """Did another program write into the file itself (and not put a new one in its place)?"""
        try:
            return os.path.samestat(os.stat(path), os.fstat(self._file.fileno()))
        except OSError:
            return False

    def same_contents(self, path) -> bool:
        """After keep(): does this path hold the same PDF as when you started?"""
        try:
            with open(path, "rb") as fh:
                if self._data is None:
                    return self._ends_of(fh) == self._ends
                at = 0
                while piece := fh.read(1 << 20):
                    if self._data[at:at + len(piece)] != piece:
                        return False
                    at += len(piece)
                return at == len(self._data)
        except OSError:
            return False

    def close(self) -> None:
        self._file.close()
        self._data = None


# ===================================================================================================== page geometry

@dataclass
class PageBox:
    """The visible part of a page (the crop box) and how it is turned. left/bottom/width/height in PDF user space."""
    left: float
    bottom: float
    width: float
    height: float
    rotate: int = 0

    @classmethod
    def of(cls, page) -> PageBox:
        crop, whole = ([float(v) for v in (min(b.left, b.right), min(b.bottom, b.top), max(b.left, b.right), max(b.bottom, b.top))]
                       for b in (page.cropbox, page.mediabox))
        # A crop box can stick out of the page; it counts only as far as the page goes (14.11.2).
        left, bottom, right, top = (f(c, w) for f, c, w in zip((max, max, min, min), crop, whole, strict=True))
        if right <= left or top <= bottom:
            left, bottom, right, top = whole
        return cls(left, bottom, right - left, top - bottom, int(page.get("/Rotate", 0) or 0) % 360)

    @property
    def view_size(self) -> tuple[float, float]:
        return (self.height, self.width) if self.rotate in (90, 270) else (self.width, self.height)

    def to_view(self, x: float, y: float) -> tuple[float, float]:
        """A point in PDF user space -> the page as you see it (from the top-left)."""
        u, v = x - self.left, y - self.bottom
        if self.rotate == 90:
            return v, u
        if self.rotate == 180:
            return self.width - u, v
        if self.rotate == 270:
            return self.height - v, self.width - u
        return u, self.height - v

    def rect_to_view(self, rect) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = (float(c) for c in rect)
        a = self.to_view(x0, y0)
        b = self.to_view(x1, y1)
        return min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1])

    def overlay_matrix(self) -> tuple[float, float, float, float, float, float]:
        """The PDF matrix that lays a page of the view's size (origin bottom-left, as QPdfWriter makes it) onto the
        real page, so that what you drew at a spot is at that same spot on the page."""
        _vw, vh = self.view_size
        cl, cb = self.left, self.bottom
        if self.rotate == 90:
            return 0, 1, -1, 0, cl + vh, cb
        if self.rotate == 180:
            return -1, 0, 0, -1, cl + self.width, cb + self.height
        if self.rotate == 270:
            return 0, -1, 1, 0, cl, cb + self.height
        return 1, 0, 0, 1, cl, cb


# ===================================================================================================== from others

def others_notes(src, password: str = "") -> dict[int, list[tuple[tuple[float, float, float, float], str]]] | None:
    """What others put on the pages with their own program: stamps, notes, highlights, pen strokes. Only the pages that have
    any, each with the places where there is something to read (on the page as you see it) and what it says. None: this
    PDF cannot be looked into, so there can be something on every page."""
    found: dict[int, list] = {}
    try:
        for nr, page in enumerate(_open(src, password).pages):
            annots = page.get("/Annots")
            for ref in (annots.get_object() if annots is not None else None) or []:
                try:
                    a = ref.get_object()
                    kind = str(a.get("/Subtype", ""))
                    if kind in ("/Link", "/Widget", "/Popup") or int(a.get("/F", 0) or 0) & HIDDEN:
                        continue
                    says = found.setdefault(nr, [])
                    text = str(a.get("/Contents") or "").strip()
                    if text and kind != "/FreeText":        # (that one stands on the page already)
                        says.append((PageBox.of(page).rect_to_view(a["/Rect"]), text.replace("\r\n", "\n").replace("\r", "\n")))
                except Exception:   # noqa: BLE001 - one strange thing on a page: Qt may be able to draw it
                    found.setdefault(nr, [])
    except Exception:   # noqa: BLE001 - a broken or strange PDF
        return None
    return found


# ===================================================================================================== form fields

@dataclass
class Widget:
    page: int
    rect: tuple[float, float, float, float]   # x, y, width, height on the page as you see it
    state: str = ""                           # a button: the name of its 'on' state, for radio buttons the choice it stands for
    rotate: int = 0                           # how far what is in it is turned: with the page, or because the form says so
    edge: tuple[int, int, int] | None = None  # the colour of the line around it (None: no line)
    back: tuple[int, int, int] | None = None  # its background (None: you see the page)
    line: float = 1.0                         # how thick that line is
    style: str = "S"                          # the line: around it (S), dashed (D) or only under it (U)
    look: bytes = b""                         # a digital signature: what it looks like, as a PDF of one page
    picture: object = None                    # that page, as big as it was drawn last
    fitted: tuple[str, float] = ("", 0.0)     # the text that was drawn last, and how big its letters could be
    hidden: bool = False                      # the maker of the form switched it off
    annot: object = field(default=None, repr=False, compare=False)   # while saving: the box in the PDF


@dataclass
class Field:
    name: str                                 # the full name ('address.street'): what save() needs
    kind: str                                 # text, check, radio, choice, signature
    label: str                                # what to show the person: the tooltip of the field, or its name
    value: str | bool
    widgets: list[Widget] = field(default_factory=list)
    options: list[tuple[str, str]] = field(default_factory=list)   # (value in the PDF, what you see)
    multiline: bool = False
    password: bool = False
    readonly: bool = False
    signed: bool = False                      # a digital signature is in it (BugOS does not check whether it is valid)
    comb: bool = False
    max_len: int = 0
    combo: bool = True                        # a choice: a drop-down, or (False) a list that shows its lines
    more: list[str] = field(default_factory=list)   # a list where more lines are chosen already: the other ones
    editable: bool = False                    # a drop-down where you may also type something else
    font_size: float = 0.0                    # from the field's /DA; 0 = fit the field
    ink: tuple[int, int, int] | None = None   # the colour of its letters, also from there
    align: int = 0                            # 0 left, 1 centre, 2 right
    ticks: bool = False                       # radio, but shown as tick boxes ('Yes' and 'No'): you can untick them too

    @property
    def page(self) -> int:
        return self.widgets[0].page if self.widgets else 0

    def shown(self, value=None) -> str:
        """The text you see for a value (for a choice: its name in the list)."""
        v = self.value if value is None else value
        if self.kind == "choice":
            return next((s for e, s in self.options if e == v), str(v or ""))
        return "" if isinstance(v, bool) else str(v or "")


def _get(obj, key, default=None):
    """A key of a field, also when it is set on a parent (the 'inheritable' keys: /FT, /Ff, /V, /DA, /Q, /Opt)."""
    from pypdf.generic import NullObject
    seen = 0
    while obj is not None and seen < 32:
        if key in obj:
            v = obj[key].get_object() if hasattr(obj[key], "get_object") else obj[key]
            return default if isinstance(v, NullObject) else v      # ('null' is the same as nothing)
        parent = obj.get("/Parent")
        obj = parent.get_object() if parent is not None else None
        seen += 1
    return default


def _full_name(obj) -> str:
    parts: list[str] = []
    seen = 0
    while obj is not None and seen < 32:
        if "/T" in obj:
            parts.append(str(obj["/T"]))
        parent = obj.get("/Parent")
        obj = parent.get_object() if parent is not None else None
        seen += 1
    return ".".join(reversed(parts))


def _field_of(annot):
    """The field a widget belongs to: the widget itself (one widget, one field) or its parent (radio buttons)."""
    if "/T" in annot or "/Parent" not in annot:
        return annot
    return annot["/Parent"].get_object()


def _font_size(da) -> float:
    """'/Helv 11 Tf 0 g' -> 11.0 (0 = automatic)."""
    words = str(da or "").split()
    for i, w in enumerate(words):
        if w == "Tf" and i >= 1:
            try:
                return max(0.0, float(words[i - 1]))
            except ValueError:
                return 0.0
    return 0.0


def _colour(parts) -> tuple[int, int, int] | None:
    """A colour as a PDF gives it: grey, RGB or CMYK, from 0 to 1. None: no colour."""
    c = [min(1.0, max(0.0, float(v))) for v in parts or []]
    if len(c) == 1:
        c = c * 3
    elif len(c) == 4:
        c = [(1 - v) * (1 - c[3]) for v in c[:3]]
    return (round(255 * c[0]), round(255 * c[1]), round(255 * c[2])) if len(c) == 3 else None


def _ink(da) -> tuple[int, int, int] | None:
    """'/Helv 11 Tf 0 0 1 rg' -> blue."""
    words = str(da or "").split()
    for count, operator in ((1, "g"), (3, "rg"), (4, "k")):
        if operator in words:
            at = words.index(operator)
            try:
                return _colour(words[max(0, at - count):at])
            except ValueError:
                return None
    return None


def _turned(annot) -> int:
    """How far the form itself turns what is in a box, against the clock (/MK /R): so that you can read it on a page that
    lies on its side."""
    mk = _get(annot, "/MK")
    return int(mk.get("/R", 0) or 0) % 360 if mk is not None else 0


def _dress(w: Widget, annot) -> None:
    """The line around a box and its background."""
    mk, border = _get(annot, "/MK"), _get(annot, "/BS")
    if mk is not None:
        w.edge, w.back = _colour(mk.get("/BC")), _colour(mk.get("/BG"))
    if border is not None:
        w.line, w.style = max(0.0, float(border.get("/W", 1))), str(border.get("/S", "/S"))[1:]
    elif (old := _get(annot, "/Border")) is not None and len(old) > 2:
        w.line = max(0.0, float(old[2]))


def _states(annot) -> list[str]:
    ap = annot.get("/AP")
    ap = ap.get_object() if ap is not None else None
    n = ap.get("/N") if ap is not None else None
    n = n.get_object() if n is not None else None
    if not hasattr(n, "keys"):
        return []
    return [str(k)[1:] for k in n if str(k) != "/Off"]


def _look_of(annot, rotate: int) -> bytes:
    """What the signature in a box looks like (its /AP), as a PDF of one page as big as the box and turned like the page: that is
    something Qt can draw. b"" when it does not look like anything."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
    try:
        look = annot["/AP"].get_object()["/N"].get_object()
        if "/BBox" not in look:                             # one for each state
            look = look[annot["/AS"]].get_object()
        x0, y0, x1, y1 = (float(v) for v in annot["/Rect"])
        w, h = abs(x1 - x0), abs(y1 - y0)
        if min(w, h) < 1:
            return b""
        # 12.5.5: its own box, turned by its matrix, goes exactly into the box on the page.
        bx0, by0, bx1, by1 = (float(v) for v in look["/BBox"])
        m = [float(v) for v in look.get("/Matrix", (1, 0, 0, 1, 0, 0))]
        corners = [(m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]) for x in (bx0, bx1) for y in (by0, by1)]
        left, low = min(x for x, _y in corners), min(y for _x, y in corners)
        sx = w / ((max(x for x, _y in corners) - left) or w)
        sy = h / ((max(y for _x, y in corners) - low) or h)
        writer = PdfWriter()
        page = writer.add_blank_page(w, h)
        page[NameObject("/Rotate")] = NumberObject(rotate)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject(
            {NameObject("/Look"): look.clone(writer).indirect_reference})})
        draw = DecodedStreamObject()
        draw.set_data(f"q {sx:.6f} 0 0 {sy:.6f} {-left * sx:.6f} {-low * sy:.6f} cm /Look Do Q".encode())
        page[NameObject("/Contents")] = writer._add_object(draw)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except Exception:   # noqa: BLE001 - it has none, or a strange one
        return b""


def _options(obj) -> list[tuple[str, str]]:
    uit = []
    for o in _get(obj, "/Opt", []) or []:
        o = o.get_object() if hasattr(o, "get_object") else o
        if isinstance(o, list) and len(o) >= 2:
            uit.append((str(o[0]), str(o[1])))
        else:
            uit.append((str(o), str(o)))
    return uit


def _open(src, password: str = ""):
    """src: a path or a Source."""
    from pypdf import PdfReader
    reader = PdfReader(src.stream() if isinstance(src, Source) else str(src))
    if reader.is_encrypted:
        reader.decrypt(password or "")
    return reader


def has_form(src, password: str = "") -> bool:
    """Has this PDF (a path or a Source) fields to fill in, or a form of the XFA kind?"""
    try:
        form = _get(_open(src, password).trailer["/Root"].get_object(), "/AcroForm")
        return form is not None and (bool(_get(form, "/Fields")) or "/XFA" in form)
    except Exception:   # noqa: BLE001 - a broken or strange PDF: then simply no form
        return False


def read_fields(src, password: str = "") -> list[Field]:
    """All form fields of a PDF (a path or a Source), in page order (top to bottom). [] if there are none or pypdf
    cannot read it."""
    try:
        reader = _open(src, password)
        pages = list(reader.pages)
    except Exception:   # noqa: BLE001 - a broken or strange PDF: then simply no fields
        return []
    return _fields_on(pages)


def _fields_on(pages, saving: bool = False) -> list[Field]:
    """The form fields on some pages, without the hidden ones. saving: also those, and each with its place in the PDF, to fill
    it in. (Reading and saving both go through here, so they agree on what every field and every choice is called.)"""
    fields: dict[str, Field] = {}
    ticked: dict[str, str] = {}               # tick boxes: the name of the value
    for nr, page in enumerate(pages):
        try:
            box = PageBox.of(page)
            annots = page.get("/Annots")
            annots = annots.get_object() if annots is not None else []
        except Exception:   # noqa: BLE001, S112 - a page we cannot read: no fields on it
            continue
        for ref in annots or []:
            try:
                a = ref.get_object()
                if a.get("/Subtype") != "/Widget":
                    continue
                f = _field_of(a)
                name = _full_name(f)
                ft = str(_get(f, "/FT", ""))
                ff = int(_get(f, "/Ff", 0) or 0)
                rect = box.rect_to_view(a["/Rect"])
            except Exception:   # noqa: BLE001, S112 - one odd widget: skip it, keep the rest
                continue
            if not name or ft not in ("/Tx", "/Btn", "/Ch", "/Sig") or (ft == "/Btn" and ff & FF_PUSHBUTTON):
                continue
            v = _get(f, "/V")
            w = Widget(nr, rect)
            try:
                w.hidden = bool(int(a.get("/F", 0) or 0) & HIDDEN)
                w.rotate = (box.rotate - _turned(a)) % 360
                _dress(w, a)
            except Exception:   # noqa: BLE001, S110 - strange flags, a strange line or background: then without
                pass
            if ft == "/Btn":
                states = _states(a)
                if states:
                    w.state = states[0]
                elif ff & FF_RADIO:           # no drawing of its own, so it does not say what it is called: its number
                    w.state = str(len(fields[name].widgets) + 1) if name in fields else "1"
                else:
                    w.state = str(v)[1:] if str(v or "").startswith("/") and v != "/Off" else "Yes"
            if saving:
                w.annot = a
            if name in fields:
                fields[name].widgets.append(w)
                continue
            tu = f.get("/TU")
            label = str(tu) if tu else name.rsplit(".", 1)[-1].replace("_", " ")
            ml = _get(f, "/MaxLen")
            fld = Field(name=name, kind="text", label=label.strip() or name, value="", widgets=[w],
                        readonly=bool(ff & FF_READONLY), font_size=_font_size(_get(f, "/DA")), ink=_ink(_get(f, "/DA")),
                        align=int(_get(f, "/Q", 0) or 0), max_len=int(ml or 0))
            if ft == "/Tx":
                fld.value = str(v) if v is not None else ""
                fld.multiline = bool(ff & FF_MULTILINE)
                fld.password = bool(ff & FF_PASSWORD)
                fld.comb = bool(ff & FF_COMB) and fld.max_len > 0
            elif ft == "/Btn" and ff & FF_RADIO:
                fld.kind = "radio"
                fld.value = str(v)[1:] if v is not None and str(v) != "/Off" else ""
            elif ft == "/Btn":
                fld.kind = "check"
                fld.value = v is not None and str(v) not in ("/Off", "")
                ticked[name] = str(v)[1:] if fld.value else ""
            elif ft == "/Ch":
                fld.kind = "choice"
                fld.options = _options(f)
                fld.combo = bool(ff & FF_COMBO)
                fld.editable = bool(ff & FF_EDIT)
                if isinstance(v, list):
                    fld.more = [str(x) for x in v[1:]]
                    v = v[0] if v else ""
                fld.value = str(v) if v is not None else ""
            else:
                fld.kind = "signature"
                fld.value = ""
                fld.signed = isinstance(v, dict) and bool(v)
                if fld.signed:
                    fld.readonly = True
                    w.look = _look_of(a, box.rotate)
            fields[name] = fld
    for name, value in ticked.items():
        fld = fields[name]
        if len({w.state for w in fld.widgets}) > 1:         # one question with several boxes: one of them can be ticked
            fld.kind, fld.ticks, fld.value = "radio", True, value
    if not saving:
        for fld in fields.values():
            fld.widgets = [w for w in fld.widgets if not w.hidden]
    # (A signature that is not to be seen stays in the list: saving makes it invalid all the same.)
    return sorted((f for f in fields.values() if f.widgets or f.signed), key=lambda f: (
        f.page, *((round(f.widgets[0].rect[1]), f.widgets[0].rect[0]) if f.widgets else (0, 0))))


def field_at(fields: list[Field], page: int, x: float, y: float) -> tuple[Field, Widget] | None:
    for f in fields:
        for w in f.widgets:
            rx, ry, rw, rh = w.rect
            if w.page == page and rx <= x <= rx + rw and ry <= y <= ry + rh:
                return f, w
    return None


def clean_value(f: Field, value) -> str | bool:
    """What may go into a field: no more letters than it holds, one line where it has one, a known choice."""
    if f.kind == "check":
        return bool(value)
    v = "" if value is None or isinstance(value, bool) else str(value)
    if f.kind == "radio":
        return v if v in {w.state for w in f.widgets} else ""
    if f.kind == "choice":
        return v if f.editable or v == "" or v in {e for e, _s in f.options} else ""
    if f.kind == "text":
        if not f.multiline:
            v = " ".join(v.splitlines())
        if f.max_len:
            v = v[:f.max_len]
    return v


# ===================================================================================================== marks

@dataclass
class Mark:
    """Something you put on a page. x/y/w/h on the page as you see it, in points."""
    page: int
    kind: str                       # one of MARK_KINDS
    x: float
    y: float
    w: float
    h: float
    text: str = ""
    strokes: list[list[tuple[float, float]]] = field(default_factory=list)   # signature: 0..1 inside the box
    size: float = 12.0              # text: letter size in points

    def contains(self, x: float, y: float, margin: float = 0.0) -> bool:
        return self.x - margin <= x <= self.x + self.w + margin and self.y - margin <= y <= self.y + self.h + margin

    def to_dict(self) -> dict:
        return {"page": self.page, "kind": self.kind, "x": self.x, "y": self.y, "w": self.w, "h": self.h,
                "text": self.text, "strokes": self.strokes, "size": self.size}


def mark_at(marks: list[Mark], page: int, x: float, y: float, margin: float = 2.0) -> Mark | None:
    """The mark under a point (the one on top: the last one placed)."""
    for m in reversed(marks):
        if m.page == page and m.contains(x, y, margin):
            return m
    return None


def normalize_strokes(strokes) -> tuple[list[list[tuple[float, float]]], float]:
    """Lines drawn anywhere -> the same lines inside a 0..1 box that fits them exactly, and width/height of that box.
    ([], 0) when nothing was drawn."""
    pts = [p for s in strokes for p in s]
    if not pts:
        return [], 0.0
    x0 = min(p[0] for p in pts)
    y0 = min(p[1] for p in pts)
    w = max(max(p[0] for p in pts) - x0, 1e-6)
    h = max(max(p[1] for p in pts) - y0, 1e-6)
    # A straight line (only one direction) would become huge in the other: keep it thin.
    w, h = max(w, h / 12), max(h, w / 12)
    uit = [[(round((x - x0) / w, 4), round((y - y0) / h, 4)) for x, y in s] for s in strokes if s]
    return uit, w / h


def signature_mark(page: int, x: float, y: float, strokes, ratio: float, height: float = 42.0) -> Mark:
    """A signature with its middle on (x, y)."""
    ratio = ratio if ratio > 0 else 3.0
    h = height
    w = min(h * ratio, 260.0)
    h = w / ratio
    return Mark(page, "signature", x - w / 2, y - h / 2, w, h, strokes=[list(s) for s in strokes])


def resize(m: Mark, w: float, h: float, keep_ratio: bool = True) -> None:
    """A new size (from dragging the corner). A signature keeps its shape; nothing gets smaller than 8 points."""
    if keep_ratio and m.w > 0 and m.h > 0:
        ratio = m.w / m.h
        w = max(w, h * ratio)
        h = w / ratio
    if min(w, h) < 8:
        f = 8 / max(1e-6, min(w, h))
        w, h = w * f, h * f
    if m.kind == "text" and m.h > 0:
        m.size = max(5.0, min(96.0, m.size * h / m.h))
    m.w, m.h = w, h


# ===================================================================================================== painting

def _qt():
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainterPath, QPen
    return QPointF, QRectF, Qt, QColor, QFont, QFontMetricsF, QPainterPath, QPen


def _dpi(device=None) -> float:
    if device is not None:
        return float(device.logicalDpiY() or 72)
    from PySide6.QtGui import QGuiApplication
    scherm = QGuiApplication.primaryScreen()
    return float(scherm.logicalDotsPerInchY()) if scherm is not None else 96.0


def mark_font(size: float, device=None):
    """A font that is 'size' units of the painter high on that device: one unit is one page point, on the screen
    (96 dpi, scaled by the caller) and in the PDF (72 dpi) alike."""
    from PySide6.QtGui import QFont
    f = QFont()
    f.setPointSizeF(max(0.5, size) * 72.0 / _dpi(device))
    return f


def text_size(text: str, size: float, width: float | None = None) -> tuple[float, float]:
    """How big a text is in page points. width: wrapped at that width."""
    _P, QRectF, Qt, _C, _F, QFontMetricsF, _Pa, _Pe = _qt()
    fm = QFontMetricsF(mark_font(size))
    if width is None:
        lines = text.split("\n") or [""]
        w = max(fm.horizontalAdvance(r) for r in lines)
        return w + 5, fm.lineSpacing() * len(lines) + 4
    r = fm.boundingRect(QRectF(0, 0, width, 10_000), int(Qt.TextFlag.TextWordWrap), text)
    return width, r.height() + 4


def fit_text(m: Mark) -> None:
    """Make the box of a text or a note as big as its text."""
    if m.kind == "text":
        m.w, m.h = text_size(m.text or " ", m.size)
    elif m.kind == "note":
        _w, h = text_size(m.text or " ", 10.0, NOTE_WIDTH - 16)
        m.w, m.h = NOTE_WIDTH, h + 14


def paint_mark(p, m: Mark, selected: bool = False) -> None:
    """Draw a mark with a QPainter whose units are page points (the caller scales for the screen)."""
    QPointF, QRectF, Qt, QColor, _F, _FM, QPainterPath, QPen = _qt()
    p.save()
    p.setRenderHint(p.RenderHint.Antialiasing, True)
    box = QRectF(m.x, m.y, m.w, m.h)
    if m.kind == "signature":
        pen = QPen(QColor(INK), max(0.6, min(m.w, m.h * 3) * 0.012))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for s in m.strokes:
            if not s:
                continue
            path = QPainterPath(QPointF(m.x + s[0][0] * m.w, m.y + s[0][1] * m.h))
            if len(s) == 1:
                path.lineTo(QPointF(m.x + s[0][0] * m.w + 0.3, m.y + s[0][1] * m.h))
            for x, y in s[1:]:
                path.lineTo(QPointF(m.x + x * m.w, m.y + y * m.h))
            p.drawPath(path)
    elif m.kind == "text":
        p.setFont(mark_font(m.size, p.device()))
        p.setPen(QColor(INK))
        p.drawText(box.adjusted(2, 2, -1, -1), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), m.text)
    elif m.kind == "note":
        p.setPen(QPen(QColor(NOTE_EDGE), 0.8))
        p.setBrush(QColor(NOTE_BG))
        p.drawRoundedRect(box, 3, 3)
        p.setFont(mark_font(10.0, p.device()))
        p.setPen(QColor("#3A3000"))
        p.drawText(box.adjusted(8, 7, -8, -7), int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignTop), m.text)
    elif m.kind == "highlight":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*HIGHLIGHT))
        p.drawRect(box)
    elif m.kind == "tick":
        pen = QPen(QColor(INK), max(0.8, m.h * 0.13))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        path = QPainterPath(QPointF(m.x + m.w * 0.12, m.y + m.h * 0.55))
        path.lineTo(QPointF(m.x + m.w * 0.4, m.y + m.h * 0.85))
        path.lineTo(QPointF(m.x + m.w * 0.9, m.y + m.h * 0.15))
        p.drawPath(path)
    if selected:
        pen = QPen(QColor("#DE2F3E"), 0)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box.adjusted(-2, -2, 2, 2))
    p.restore()


def _paint_look(p, w: Widget, screen: bool) -> None:
    """A signature that is there already, with the picture, the name or the date that the other program put in it."""
    from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSize
    from PySide6.QtPdf import QPdfDocument
    if not w.look:
        return
    scale = p.transform().m11() * p.device().devicePixelRatioF() if screen else 300 / 72
    size = QSize(max(1, round(w.rect[2] * scale)), max(1, round(w.rect[3] * scale)))
    if w.picture is None or w.picture.size() != size:
        doc, data = QPdfDocument(), QBuffer()
        data.setData(w.look)
        data.open(QIODevice.OpenModeFlag.ReadOnly)
        doc.load(data)
        w.picture = doc.render(0, size)
        doc.close()
    p.drawImage(QRectF(*w.rect), w.picture)


def _paint_box(p, f: Field, w: Widget, r, screen: bool, focus: bool) -> None:
    """The box itself: its background and its line, as the form has them; on the screen also the light blue."""
    _P, _R, Qt, QColor, _F, _FM, _Pa, QPen = _qt()
    draw = p.drawEllipse if f.kind == "radio" and not f.ticks else p.drawRect
    screen = screen and not f.readonly
    p.setPen(Qt.PenStyle.NoPen)
    if w.back is not None:
        p.setBrush(QColor(*w.back))
        draw(r)
    if screen:
        p.setBrush(QColor(*FIELD_BG))
        p.drawRect(r)
    if w.edge is not None and w.line > 0:
        pen = QPen(QColor(*w.edge), w.line)
        half = w.line / 2
        p.setBrush(Qt.BrushStyle.NoBrush)
        if w.style == "U":
            p.setPen(pen)
            p.drawLine(r.bottomLeft() - _P(0, half), r.bottomRight() - _P(0, half))
        else:
            if w.style == "D":
                pen.setDashPattern([3 / w.line, 3 / w.line])
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            p.setPen(pen)
            draw(r.adjusted(half, half, -half, -half))
    if screen and focus:
        p.setPen(QPen(QColor("#DE2F3E"), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)


def _paint_list(p, f: Field, r, value, size: float) -> None:
    """A list that shows its lines: what is chosen is marked, and always to be seen."""
    _P, QRectF, Qt, QColor, _F, QFontMetricsF, _Pa, _Pe = _qt()
    high = QFontMetricsF(mark_font(size)).lineSpacing()
    marked = {value, *(f.more if value == f.value else [])}
    chosen = next((i for i, (e, _s) in enumerate(f.options) if e == value), -1)
    first = max(0, chosen - max(0, int((r.height() - 2) / high) - 1))
    for i, (e, text) in enumerate(f.options[first:], first):
        line = QRectF(r.x() + 1, r.y() + 1 + (i - first) * high, r.width() - 2, high)
        if i > first and line.bottom() > r.bottom():        # only whole lines
            break
        if e in marked:
            p.fillRect(line, QColor(*CHOSEN))
        p.drawText(line.adjusted(2, 0, -2, 0), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)


def _letter_size(f: Field, w: Widget, text: str, bw: float, bh: float) -> float:
    """How big the letters in a box are: as the form says, or so that the text fits ('0': as other PDF readers do)."""
    if f.font_size:
        return f.font_size
    if w.fitted[0] == text:
        return w.fitted[1]
    _P, QRectF, Qt, _C, _F, QFontMetricsF, _Pa, _Pe = _qt()
    if f.multiline:
        size, room = 10.0, QRectF(0, 0, max(1.0, bw - 6), 10_000)     # (a little less than there is, see paint_field)
        while size > 4 and (QFontMetricsF(mark_font(size)).boundingRect(room, int(Qt.TextFlag.TextWordWrap), text).height()
                            > bh - 2):
            size -= 0.5
    else:
        size = min(11.0, max(6.0, bh * 0.62))
        while size > 5 and QFontMetricsF(mark_font(size)).horizontalAdvance(text) > bw - 4:
            size -= 0.5
    w.fitted = (text, size)
    return size


def paint_field(p, f: Field, w: Widget, value, screen: bool = True, focus: bool = False) -> None:
    """Draw a field with what is in it (the value), at its place. screen=True: with the light blue 'you can type here'."""
    if f.signed:
        _paint_look(p, w, screen)
        return
    QPointF, QRectF, Qt, QColor, _F, _FM, QPainterPath, QPen = _qt()
    x, y, bw, bh = w.rect
    p.save()
    p.setRenderHint(p.RenderHint.Antialiasing, True)
    if w.rotate in (90, 180, 270):
        # Draw as on the unturned page, then turn it with the page around the middle of the field.
        p.translate(x + bw / 2, y + bh / 2)
        p.rotate(w.rotate)
        if w.rotate != 180:
            bw, bh = bh, bw
        x, y = -bw / 2, -bh / 2
    r = QRectF(x, y, bw, bh)
    _paint_box(p, f, w, r, screen, focus)
    ink = QColor(*(f.ink or INK_FIELD))
    if f.kind == "check" or f.ticks:
        if value is True or value and value == w.state:
            pen = QPen(ink, max(0.8, min(bw, bh) * 0.12))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            path = QPainterPath(QPointF(x + bw * 0.2, y + bh * 0.55))
            path.lineTo(QPointF(x + bw * 0.42, y + bh * 0.8))
            path.lineTo(QPointF(x + bw * 0.82, y + bh * 0.22))
            p.drawPath(path)
    elif f.kind == "radio":
        if value and value == w.state:
            d = min(bw, bh) * 0.5
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            p.drawEllipse(r.center(), d / 2, d / 2)
    elif f.kind in ("text", "choice"):
        tekst = "•" * len(str(value or "")) if f.password else f.shown(value)
        if f.kind == "choice" and not f.combo:
            size = f.font_size or 11.0
            p.setFont(mark_font(size, p.device()))
            p.setPen(ink)
            p.setClipRect(r)
            _paint_list(p, f, r, value, size)
        elif tekst:
            p.setFont(mark_font(_letter_size(f, w, tekst, bw, bh), p.device()))
            p.setPen(ink)
            if f.comb and f.max_len:
                cel = bw / f.max_len
                for i, ch in enumerate(tekst[:f.max_len]):
                    p.drawText(QRectF(x + i * cel, y, cel, bh), int(Qt.AlignmentFlag.AlignCenter), ch)
            else:
                h_align = (Qt.AlignmentFlag.AlignHCenter if f.align == 1 else
                           Qt.AlignmentFlag.AlignRight if f.align == 2 else Qt.AlignmentFlag.AlignLeft)
                if f.multiline:
                    flags = int(h_align | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)
                else:
                    flags = int(h_align | Qt.AlignmentFlag.AlignVCenter)
                p.setClipRect(r)
                p.drawText(r.adjusted(2, 1, -2, -1), flags, tekst)
    p.restore()


# ===================================================================================================== saving

def _overlay(pages: dict[int, PageBox], draw) -> bytes:
    """One PDF page per page in 'pages' (in that order), each as big as that page as you see it; draw(painter, nr)
    paints on it in page points."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buf)
    writer.setResolution(72)
    writer.setCreator("BugOS")

    def zet_maat(box: PageBox) -> None:
        vw, vh = box.view_size
        writer.setPageLayout(QPageLayout(QPageSize(QSizeF(vw, vh), QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch),
                                         QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0)))

    volgorde = list(pages)
    zet_maat(pages[volgorde[0]])
    p = QPainter()
    if not p.begin(writer):
        raise SaveError(t("Het tekenen op de pagina lukte niet.", "Drawing on the page did not work."))
    for i, nr in enumerate(volgorde):
        if i:
            zet_maat(pages[nr])
            writer.newPage()
        draw(p, nr)
    p.end()
    buf.close()
    return bytes(data.data())


def _fill_in(writer, values: dict) -> None:
    """Put the answers in the form, each in the field with that full name ('partner.name'), and draw with Qt what its boxes
    show: that drawing is what other programs put on the screen and on paper, so every letter has to be in it."""
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, TextStringObject

    form = writer._root_object["/AcroForm"].get_object()
    asked = form.get("/NeedAppearances")
    # The form can leave the drawing to every reader. Ours are there now, so then all boxes get one.
    every = asked is not None and bool(getattr(asked.get_object(), "value", False))
    draw: list[tuple[Field, Widget, object, str]] = []      # the last one: the state of a button that looks like this
    done = set()
    for f in _fields_on(writer.pages, saving=True):
        answer = f.name in values
        if f.kind == "signature" or not (answer or every):
            continue
        v = clean_value(f, values[f.name]) if answer else f.value
        button = f.kind in ("check", "radio")
        if answer:
            done.add(f.name)
            on = f.widgets[0].state if v is True else v
            for w in f.widgets:
                owner = _field_of(w.annot)
                for key in ("/V", "/RV", "/I"):             # (the last two: the same answer in another way)
                    w.annot.pop(key, None)
                    owner.pop(key, None)
                owner[NameObject("/V")] = NameObject(f"/{on or 'Off'}") if button else TextStringObject(v)
        for w in f.widgets:
            if not button:
                draw.append((f, w, v, ""))
                continue
            w.annot[NameObject("/AS")] = NameObject(f"/{w.state}" if v is True or v and v == w.state else "/Off")
            if not _states(w.annot):
                draw += [(f, w, w.state, w.state), (f, w, "", "Off")]
    if set(values) - done:
        raise LookupError(f"not in the form: {sorted(set(values) - done)}")

    if draw:
        sizes = {}
        for i, (_f, w, _v, _state) in enumerate(draw):
            x0, y0, x1, y1 = (float(c) for c in w.annot["/Rect"])
            sizes[i] = PageBox(0, 0, max(1.0, abs(x1 - x0)), max(1.0, abs(y1 - y0)))

        def paint(p, i: int) -> None:
            f, w, v, state = draw[i]
            size = (0, 0, sizes[i].width, sizes[i].height)
            paint_field(p, f, replace(w, rect=size, rotate=-_turned(w.annot) % 360), bool(v) if f.kind == "check" else v,
                        screen=False)

        for i, page in enumerate(PdfReader(io.BytesIO(_overlay(sizes, paint))).pages):
            f, w, _v, state = draw[i]
            data, top = page.get_contents().get_data(), float(page.mediabox.height)
            look = DecodedStreamObject()
            look.set_data(data if state else b"/Tx BMC\nq\n" + data + b"\nQ\nEMC")
            look.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                         NameObject("/BBox"): ArrayObject([FloatObject(c) for c in (0, top - sizes[i].height, sizes[i].width, top)]),
                         NameObject("/Resources"): page["/Resources"].clone(writer)})
            ref = writer._add_object(look.flate_encode())
            if not state:
                w.annot[NameObject("/AP")] = DictionaryObject({NameObject("/N"): ref})
            else:
                if state != "Off":
                    w.annot[NameObject("/AP")] = DictionaryObject({NameObject("/N"): DictionaryObject()})
                w.annot["/AP"]["/N"][NameObject(f"/{state}")] = ref
    form.pop("/NeedAppearances", None)
    form.pop("/XFA", None)            # the same form a second time, with the old answers: Adobe programs show that one


def _own_contents(writer, numbers) -> None:
    """Pages can share what is on them (the same sheet three times). The ones that we draw on get their own copy, or the
    drawing would be on all of them."""
    from pypdf.generic import IndirectObject, NameObject
    shared: dict[int, int] = {}
    for page in writer.pages:
        ref = page.raw_get("/Contents") if "/Contents" in page else None
        if isinstance(ref, IndirectObject):
            shared[ref.idnum] = shared.get(ref.idnum, 0) + 1
    for nr in numbers:
        page = writer.pages[nr]
        ref = page.raw_get("/Contents") if "/Contents" in page else None
        if isinstance(ref, IndirectObject) and shared[ref.idnum] > 1 and (contents := page.get_contents()) is not None:
            page[NameObject("/Contents")] = writer._add_object(contents)


def save(src, dst, *, values: dict | None = None, marks: list[Mark] | None = None, fields: list[Field] | None = None,
         flatten: bool = False, password: str = "") -> None:
    """Write src (a path or a Source) with the changes to dst (dst may be the same file: it is replaced only when
    everything worked).

    values: {field name: new value}. marks: what to lay onto the pages. flatten: the fields (with their values) and
    the marks become part of the pages, the form is gone: every program and every printer shows the same, and nobody
    can change the answers any more. A PDF with a password keeps that password. Raises SaveError."""
    try:
        from pypdf import PdfReader, PdfWriter, Transformation
        from pypdf.generic import NameObject
    except ImportError as e:
        raise SaveError(t("Opslaan lukt niet: het onderdeel voor PDF-formulieren (pypdf) ontbreekt.",
                          "Saving does not work: the part for PDF forms (pypdf) is missing.")) from e
    values = dict(values or {})
    marks = list(marks or [])
    fields = list(fields or [])
    try:
        reader = _open(src, password)
        encrypted = reader.is_encrypted
        writer = PdfWriter(clone_from=reader)
    except OSError as e:
        raise SaveError(t("De PDF kan niet gelezen worden: {fout}.", "The PDF cannot be read: {fout}.").format(
            fout=e.strerror or e)) from e
    except Exception as e:   # pypdf has many kinds of errors for a broken file
        raise SaveError(t("Deze PDF kan niet bewerkt worden: het bestand is misschien kapot of op een ongewone manier "
                          "beveiligd.", "This PDF cannot be edited: the file may be damaged or protected in an unusual "
                          "way.")) from e
    n = len(writer.pages)
    marks = [m for m in marks if 0 <= m.page < n]
    root = writer._root_object   # pypdf has no public way to change these

    if values and not flatten:
        try:
            _fill_in(writer, values)
        except SaveError:
            raise
        except Exception as e:   # a strange form: any error while filling in
            raise SaveError(t("De antwoorden konden niet in het formulier gezet worden.",
                              "The answers could not be put into the form.")) from e
    # What Adobe Reader may do with the file ('usage rights') is a signature over the original: the new file does not have them.
    if "/Perms" in root:
        rights = root["/Perms"].get_object()
        for key in ("/UR", "/UR3"):
            rights.pop(key, None)
        if not rights:
            del root["/Perms"]

    # What to paint on which page: the marks, and when flattening also every field with its value.
    current = {f.name: values.get(f.name, f.value) for f in fields}
    to_paint: dict[int, PageBox] = {}
    for m in marks:
        to_paint.setdefault(m.page, PageBox.of(writer.pages[m.page]))
    if flatten:
        for f in fields:
            for w in f.widgets:
                if 0 <= w.page < n:
                    to_paint.setdefault(w.page, PageBox.of(writer.pages[w.page]))
    if to_paint:
        to_paint = dict(sorted(to_paint.items()))

        def draw(p, nr: int) -> None:
            if flatten:
                for f in fields:
                    for w in f.widgets:
                        if w.page == nr:
                            paint_field(p, f, w, clean_value(f, current[f.name]), screen=False)
            for m in marks:
                if m.page == nr:
                    paint_mark(p, m)

        overlay = PdfReader(io.BytesIO(_overlay(to_paint, draw)))
        _own_contents(writer, to_paint)
        for i, (nr, box) in enumerate(to_paint.items()):
            writer.pages[nr].merge_transformed_page(overlay.pages[i], Transformation(box.overlay_matrix()))

    if flatten:
        for page in writer.pages:
            annots = page.get("/Annots")
            if annots is None:
                continue
            keep = [a for a in annots.get_object() if a.get_object().get("/Subtype") != "/Widget"]
            if keep:
                from pypdf.generic import ArrayObject
                page[NameObject("/Annots")] = ArrayObject(keep)
            else:
                del page[NameObject("/Annots")]
        root.pop("/AcroForm", None)
    if encrypted:
        try:
            writer.encrypt(password or "", algorithm="AES-256")
        except Exception:   # noqa: BLE001 - no AES (no 'cryptography'): the older RC4 still keeps the password
            writer.encrypt(password or "")

    dst = Path(dst)
    done = silent.ask(silent.real(dst), lambda real: _write(writer, real) or True, patience=WRITING)   # a link stays a link
    if silent.no_answer(done):
        raise SaveError(t("'{name}' kon niet bewaard worden: de schijf reageert niet.",
                          "'{name}' could not be saved: the drive is not responding.").format(name=dst.name))
    if isinstance(done, OSError):
        raise SaveError(t(f"'{dst.name}' kon niet bewaard worden: {done.strerror or done}.",
                          f"'{dst.name}' could not be saved: {done.strerror or done}.")) from done


def _write(writer, real: Path) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".bugos-pdf-", suffix=".pdf", dir=str(real.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            writer.write(fh)
        try:
            mode = real.stat().st_mode & 0o777
        except FileNotFoundError:        # the rights of every new file, not the 0600 of mkstemp
            mask = os.umask(0o077)
            os.umask(mask)
            mode = 0o666 & ~mask
        try:
            os.chmod(tmp, mode)
        except OSError:                  # a disk without rights (a USB stick)
            pass
        os.replace(tmp, real)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def edited_name(path, signed: bool = False) -> str:
    """'contract.pdf' -> 'contract (signed).pdf' / 'form (filled in).pdf': next to the original, which stays."""
    p = Path(path)
    extra = t("ondertekend", "signed") if signed else t("ingevuld", "filled in")
    return fit_name(p.stem, p.suffix or ".pdf", f" ({extra})")


# ===================================================================================================== signature

class SignatureStore:
    """Your signature, drawn once and kept for next time. Only readable by you (mode 600)."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> tuple[list[list[tuple[float, float]]], float] | None:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            strokes = [[(float(x), float(y)) for x, y in s] for s in d["strokes"] if s]
            ratio = float(d["ratio"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if not strokes or not math.isfinite(ratio) or ratio <= 0:
            return None
        return strokes, ratio

    def save(self, strokes, ratio: float) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".new")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"strokes": strokes, "ratio": ratio}, fh)
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    def forget(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass
