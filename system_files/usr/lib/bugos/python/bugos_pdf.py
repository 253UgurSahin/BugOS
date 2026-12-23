"""De logica van de BugOS PDF-lezer (bugos-pdf), zonder venster: zo is het te testen.

- onthouden waar je was in elk PDF-bestand (pagina en zoom), en welke je laatst opende;
- een paginanummer dat je typt ('12', of 'iv' als het boek zijn pagina's zo noemt);
- zoomstappen, papierformaat (A4 staand), de PDF-versie;
- recognise whether a PDF is a form to fill in (filling it in and signing: see bugos_pdf_edit).
"""
from __future__ import annotations

import json
import os
import re
import time
import zlib
from pathlib import Path

import bugos_files_silent as silent
from bugos_base import t
from bugos_recent import with_own_changes

MAX_PLEKKEN = 200          # zoveel bestanden onthoudt de PDF-lezer (de oudste vallen eraf)
MAX_FORMULIER_LEZEN = 64 * 1024 * 1024   # groter: niet helemaal doorzoeken op een formulier
ZOOM_STAPPEN = (0.25, 0.33, 0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0)
ZOOM_MIN, ZOOM_MAX = ZOOM_STAPPEN[0], ZOOM_STAPPEN[-1]

# Papierformaten in punten (1/72 inch), staand.
PAPIER = (("A3", 842, 1191), ("A4", 595, 842), ("A5", 420, 595), ("A6", 298, 420), ("Letter", 612, 792),
          ("Legal", 612, 1008), ("Tabloid", 792, 1224))


# ===================================================================================================== bestand

def is_pdf(pad: str | os.PathLike) -> bool:
    """Begint het bestand met '%PDF-' (in de eerste 1024 bytes, zoals de PDF-norm toestaat)?"""
    try:
        with open(pad, "rb") as f:
            return b"%PDF-" in f.read(1024)
    except OSError:
        return False


def pdf_versie(pad: str | os.PathLike) -> str:
    try:
        with open(pad, "rb") as f:
            m = re.search(rb"%PDF-(\d\.\d)", f.read(1024))
    except OSError:
        return ""
    return m.group(1).decode() if m else ""


def _stromen(data: bytes, max_stromen: int = 4000):
    """De ingepakte stukken (FlateDecode) van een PDF, uitgepakt. In PDF 1.5 en nieuwer zit de inhoudsopgave van het
    bestand (en dus ook het formulier) vaak in zo'n stuk."""
    for i, m in enumerate(re.finditer(rb"stream\r?\n", data)):
        if i >= max_stromen:
            return
        eind = data.find(b"endstream", m.end())
        if eind < 0:
            return
        try:
            yield zlib.decompressobj().decompress(data[m.end():eind], 8 * 1024 * 1024)
        except zlib.error:
            continue


_FORMULIER = re.compile(rb"/AcroForm\b")
_VELDEN = re.compile(rb"/Fields\s*(\[\s*\d|\d+\s+\d+\s+R)")
_XFA = re.compile(rb"/XFA\b")


def heeft_formulier(pad: str | os.PathLike) -> bool | None:
    """Is dit een PDF met velden om in te vullen (een AcroForm met velden, of een XFA-formulier)?

    Een lege /AcroForm (zonder velden, bijv. alleen voor een handtekening die er al op staat) telt niet.
    None: it is protected, also when it opens without a password, and its objects are locked in a stream. Only
    bugos_pdf_edit.has_form() can look into that."""
    try:
        if os.path.getsize(pad) > MAX_FORMULIER_LEZEN:
            return False
        data = Path(pad).read_bytes()
    except OSError:
        return False

    def kijk(stuk: bytes) -> bool:
        if _XFA.search(stuk):
            return True
        for m in _FORMULIER.finditer(stuk):
            # De velden staan in het woordenboek van het formulier: vlak erachter, of in het object waar het naar wijst.
            achter = stuk[m.end():m.end() + 400]
            if _VELDEN.search(achter):
                return True
            ref = re.match(rb"\s*(\d+)\s+(\d+)\s+R", achter)
            if ref:
                obj = re.search(rb"(?<!\d)" + ref.group(1) + rb"\s+" + ref.group(2) + rb"\s+obj(.{0,400})", data, re.S)
                if obj and _VELDEN.search(obj.group(1)):
                    return True
        return False

    if kijk(data):
        return True
    if b"/ObjStm" not in data and b"/AcroForm" not in data:
        return False
    if b"/ObjStm" in data and b"/Encrypt" in data:
        return None
    return any(kijk(s) for s in _stromen(data))


def papier_naam(breedte_pt: float, hoogte_pt: float) -> str:
    """'A4, staand', 'Letter, liggend', of '21,0 × 29,7 cm' als het geen bekend formaat is."""
    staand = hoogte_pt >= breedte_pt
    korte, lange = sorted((breedte_pt, hoogte_pt))
    for naam, b, h in PAPIER:
        if abs(korte - b) <= 3 and abs(lange - h) <= 3:
            return f"{naam}, " + (t("staand", "portrait") if staand else t("liggend", "landscape"))
    cm = (breedte_pt / 72 * 2.54, hoogte_pt / 72 * 2.54)
    tekst = f"{cm[0]:.1f} × {cm[1]:.1f} cm"
    return tekst.replace(".", ",") if t("nl", "en") == "nl" else tekst


def grootte_tekst(n: int) -> str:
    if n < 1024:
        return t("1 byte", "1 byte") if n == 1 else t("{n} bytes", "{n} bytes").format(n=n)
    for eenheid in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or eenheid == "GB":
            tekst = f"{n:.1f}" if n < 100 else f"{n:.0f}"
            return (tekst.replace(".", ",") if t("nl", "en") == "nl" else tekst) + f" {eenheid}"
    return ""


def schone_tekst(tekst: str) -> str:
    """Tekst uit een PDF om te kopiëren: gewone regeleinden, geen verborgen afbreekstreepjes of nulbreedte-tekens."""
    tekst = tekst.replace("\r\n", "\n").replace("\r", "\n").replace("­", "").replace("​", "")
    tekst = tekst.replace("￾", "").replace("\x02", "-")   # PDFium geeft een afbreekstreepje soms als 0x02
    return "\n".join(r.rstrip() for r in tekst.split("\n")).strip("\n")


# ===================================================================================================== tekst kiezen

def dichtstbij_teken(tekens: list[tuple[float, float, float, float, int]], x: float, y: float) -> int:
    """Welk vakje (een letter, of een stuk van een regel) het dichtst bij een punt staat: (x, y, breedte, hoogte,
    nummer) per vakje -> het nummer, of -1.

    Eerst de regel (wat op die hoogte staat, of anders de dichtstbijzijnde regel), dan op die regel het vakje het
    dichtst bij. Zo kies je ook als je voorbij het eind van een regel sleept, of in de kantlijn begint."""
    if not tekens:
        return -1

    def afstand_y(t) -> float:
        return 0.0 if t[1] <= y <= t[1] + t[3] else min(abs(y - t[1]), abs(y - t[1] - t[3]))

    beste = min(tekens, key=afstand_y)
    # De regel: alles wat op dezelfde hoogte staat (een punt of een komma staat lager dan een hoofdletter).
    onder, boven = beste[1], beste[1] + beste[3]
    regel = [t for t in tekens if t[1] <= boven and t[1] + t[3] >= onder] or [beste]

    def afstand_x(t) -> float:
        return 0.0 if t[0] <= x <= t[0] + t[2] else min(abs(x - t[0]), abs(x - t[0] - t[2]))

    return min(regel, key=lambda t: (afstand_x(t), t[4]))[4]


def woord_rond(tekst: str, i: int) -> tuple[int, int]:
    """Het woord rond letter i: (begin, eind) zonder spaties eromheen (eind niet meegerekend)."""
    if not 0 <= i < len(tekst) or tekst[i].isspace():
        return i, i
    b = e = i
    while b > 0 and not tekst[b - 1].isspace():
        b -= 1
    while e < len(tekst) and not tekst[e].isspace():
        e += 1
    return b, e


# ===================================================================================================== pagina's

def pagina_uit_invoer(tekst: str, aantal: int, labels: list[str] | None = None) -> int | None:
    """Wat je in het paginavak typt -> de pagina (vanaf 0), of None als het niets is.

    Eerst de naam die het boek zelf gebruikt ('iv', 'A-3'); anders een getal (te groot wordt de laatste)."""
    tekst = (tekst or "").strip()
    if not tekst or aantal <= 0:
        return None
    if labels:
        for i, naam in enumerate(labels):
            if naam and naam.strip().lower() == tekst.lower():
                return i
    m = re.fullmatch(r"(\d+)(\s*/\s*\d+)?", tekst)
    if not m:
        return None
    return max(0, min(aantal - 1, int(m.group(1)) - 1))


def pagina_tekst(pagina: int, aantal: int, label: str = "") -> str:
    """Wat in het paginavak staat: '3', of het eigen nummer van het boek als dat anders is ('iv')."""
    if aantal <= 0:
        return ""
    if label and label != str(pagina + 1):
        return label
    return str(pagina + 1)


def zoom_stap(nu: float, erin: bool) -> float:
    """De volgende vaste zoom: 100 % -> 110 % -> 125 %..., en vanaf 'passend' (bijv. 87 %) naar 90 %."""
    if erin:
        for z in ZOOM_STAPPEN:
            if z > nu * 1.001:
                return z
        return ZOOM_MAX
    for z in reversed(ZOOM_STAPPEN):
        if z < nu * 0.999:
            return z
    return ZOOM_MIN


def zoom_tekst(zoom: float) -> str:
    return f"{round(zoom * 100)} %" if t("nl", "en") == "nl" else f"{round(zoom * 100)}%"


# ===================================================================================================== onthouden

class Plekken:
    """Waar je was in elk PDF-bestand: {pad: {"pagina": 12, "zoom": "breedte"|"pagina"|1.25, "tijd": ...}}."""

    def __init__(self, pad: Path):
        self.pad = Path(pad)
        self.data: dict[str, dict] = {}
        self.changed: set[str] = set()   # by this window, not in the file yet
        self.lees()

    def lees(self) -> None:
        """What is in the file now, and what this window changed: Settings can empty the file while the window is open."""
        try:
            data = json.loads(self.pad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        stored = {}
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(k, str) and isinstance(v, dict) and type(v.get("pagina")) is int and v["pagina"] >= 0:
                    zoom = v.get("zoom")
                    if not (zoom in ("breedte", "pagina") or (type(zoom) in (int, float)
                                                              and ZOOM_MIN <= zoom <= ZOOM_MAX)):
                        zoom = "breedte"
                    tijd = v.get("tijd") if type(v.get("tijd")) in (int, float) else 0
                    stored[k] = {"pagina": v["pagina"], "zoom": zoom, "tijd": tijd}
        self.data = with_own_changes(stored, self.data, self.changed)

    def bewaar(self) -> None:
        self.lees()
        try:
            self.pad.parent.mkdir(parents=True, exist_ok=True)
            nieuw = self.pad.with_suffix(".nieuw")
            nieuw.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            os.replace(nieuw, self.pad)
            self.changed.clear()
        except OSError:
            pass

    @staticmethod
    def sleutel(pad: str | os.PathLike) -> str:
        return str(silent.real(pad))

    def plek(self, pad: str | os.PathLike) -> dict | None:
        return self.data.get(self.sleutel(pad))

    def onthoud(self, pad: str | os.PathLike, pagina: int, zoom, tijd: float | None = None) -> None:
        k = self.sleutel(pad)
        self.data[k] = {"pagina": max(0, int(pagina)), "zoom": zoom, "tijd": time.time() if tijd is None else tijd}
        self.changed.add(k)
        if len(self.data) > MAX_PLEKKEN:
            for k, _v in sorted(self.data.items(), key=lambda kv: kv[1]["tijd"])[:len(self.data) - MAX_PLEKKEN]:
                self.vergeet(k)

    def vergeet(self, pad: str | os.PathLike) -> None:
        k = self.sleutel(pad)
        self.data.pop(k, None)
        self.changed.add(k)

    def recent(self, n: int = 8) -> list[Path]:
        """De laatst geopende PDF's die er nog zijn, nieuwste eerst. (Not those on a drive that does not answer, B723.)"""
        uit = []
        for k, _v in sorted(self.data.items(), key=lambda kv: -kv[1]["tijd"]):
            if silent.is_file(k):
                uit.append(Path(k))
                if len(uit) >= n:
                    break
        return uit
