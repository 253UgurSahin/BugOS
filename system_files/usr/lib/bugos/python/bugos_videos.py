"""De logica van Video's (bugos-videos), zonder Qt: welke bestanden video's zijn, de video's in een map, ondertitels
(.srt en .vtt) lezen, en onthouden waar je was.

  look_in(folder)              the videos in this folder and in the ones in it: {path: Seen(picture, changed, real)}
  together(folders)            what look_in() found in several folders in one list, the newest first
  look_at(path)                Seen of one video, or None when it is not there
  in_map(pad)                  de video's naast deze, in de volgorde van Bestanden (aflevering 2 voor aflevering 10)
  volgende_in_map(pad)         de video hierna in dezelfde map (de volgende aflevering), of None
  ondertitels_naast(pad)       [(pad, naam)] van .srt/.vtt-bestanden die bij deze video horen
  Ondertitel.lees(pad)         een ondertitelbestand; .op(ms) geeft de tekst op dat moment
  Plekken(json)                waar je was in elke video: .hervat(pad), .onthoud(pad, ms, duur), .voortgang(pad)
  queue_step(queue, cur, step) the video after (or before) this one in your playlist, or None
  clean_queue(paths)           a playlist without missing files and without doubles

What looks at a file can wait for good: a network drive that is off does not answer. So not in the thread of a window
(bugos_speler.Reader).
"""
from __future__ import annotations

import bisect
import contextlib
import hashlib
import html
import json
import os
import re
import stat
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from bugos_base import t
from bugos_recent import with_own_changes

VIDEO_EXT = {".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".wmv", ".asf", ".flv", ".mpg", ".mpeg", ".m2ts",
             ".mts", ".ts", ".vob", ".ogv", ".3gp", ".3g2", ".divx", ".f4v", ".rm", ".rmvb"}
ONDERTITEL_EXT = {".srt", ".vtt"}
SNELHEDEN = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
STANDAARD = {"volume": 80, "snelheid": 1.0, "ondertitels": True, "mappen": [],
             "afspeellijst": []}   # the playlist: videos that play one after the other

def queue_step(queue: list[str], current: str | None, step: int = 1) -> str | None:
    """The video after (step 1) or before (step -1) the current one in the playlist. A video that is not in it: the
    first one comes next. None at either end."""
    if not queue:
        return None
    if current in queue:
        i = queue.index(current) + step
        return queue[i] if 0 <= i < len(queue) else None
    return queue[0] if step > 0 else None


def clean_queue(paths, exists=os.path.isfile) -> list[str]:
    """Absolute paths, only files that are there, each once (in the order you gave them)."""
    out: list[str] = []
    for p in paths:
        if isinstance(p, str) and p:
            p = os.path.abspath(p)
            if p not in out and exists(p):
                out.append(p)
    return out


# Onder deze tijd begin je gewoon opnieuw; zo dicht bij het eind telt hij als gezien.
HERVAT_VANAF_MS = 15_000
KLAAR_MS = 30_000
MAX_PLEKKEN = 300


def is_video(pad: str | os.PathLike) -> bool:
    return Path(pad).suffix.lower() in VIDEO_EXT


def natuurlijk(tekst: str) -> list:
    """Sorteren zoals mensen het doen: 'Aflevering 2' voor 'Aflevering 10'."""
    return [(0, int(d), "") if d else (1, 0, s) for d, s in
            ((m.group(1), m.group(2)) for m in re.finditer(r"(\d+)|(\D+)", tekst.casefold()))]


def toon_naam(pad: str | os.PathLike) -> str:
    """De naam om te laten zien: zonder extensie, en 'De.Film.2024' wordt 'De Film 2024'."""
    stam = Path(pad).stem
    if " " not in stam and re.search(r"[._]", stam):
        stam = re.sub(r"[._]+", " ", stam).strip()
    return stam or Path(pad).name


# --------------------------------------------------------------------------------------------- bestanden zoeken

class Seen(NamedTuple):
    """What the overview shows of a video, so that it does not have to ask its drive (B663)."""
    picture: str       # the name of its picture in the cache (plaatje_naam)
    changed: float     # when, in seconds
    real: str          # the file itself, when this is a link to it


def look_at(pad: str) -> Seen | None:
    """None: it is not there, or not a file."""
    try:
        st = os.stat(pad)
    except (OSError, ValueError):
        return None
    return Seen(plaatje_naam(pad, st), st.st_mtime, os.path.realpath(pad)) if stat.S_ISREG(st.st_mode) else None


def look_in(folder: str, found: dict[str, Seen] | None = None, stop=None) -> dict[str, Seen]:
    """All videos in this folder and in the folders in it, not in hidden ones. Links to a folder are not followed. found
    gets them one by one: when the drive stops answering halfway, there is something to show."""
    found = {} if found is None else found
    todo = [folder]
    while todo and not (stop and stop()):
        here = []
        with contextlib.suppress(OSError), os.scandir(todo.pop(0)) as entries:
            here = [e for e in entries if not e.name.startswith(".")]
        for e in here:
            if is_video(e.name) and (seen := look_at(e.path)):
                found[e.path] = seen
            with contextlib.suppress(OSError):
                if e.is_dir(follow_symlinks=False):
                    todo.append(e.path)
    return found


def together(folders: list[dict[str, Seen]]) -> list[str]:
    """The videos of these folders in one list, the newest first. Each once: a folder can be in another one, or have links
    to it."""
    one: dict[str, tuple[str, Seen]] = {}
    for videos in folders:
        for pad, seen in videos.items():
            one.setdefault(seen.real, (pad, seen))
    return [pad for pad, _seen in sorted(one.values(), key=lambda x: (-x[1].changed, natuurlijk(x[0])))]


def in_map(pad: str) -> list[str]:
    map_ = os.path.dirname(os.path.abspath(pad))
    try:
        namen = [n for n in os.listdir(map_) if not n.startswith(".") and is_video(n)
                 and os.path.isfile(os.path.join(map_, n))]
    except OSError:
        return [os.path.abspath(pad)]
    return [os.path.join(map_, n) for n in sorted(namen, key=natuurlijk)]


def volgende_in_map(pad: str, stap: int = 1, lijst: list[str] | None = None) -> str | None:
    """lijst: what in_map() said about this video; then the drive is not asked."""
    lijst = in_map(pad) if lijst is None else lijst
    pad = os.path.abspath(pad)
    if pad not in lijst:
        return None
    i = lijst.index(pad) + stap
    return lijst[i] if 0 <= i < len(lijst) else None


# --------------------------------------------------------------------------------------------- ondertitels

# The languages of subtitles and of the sound in a film, by their code (ISO 639). Qt knows these names only in English.
TALEN = {
    "ar": t("Arabisch", "Arabic"), "bg": t("Bulgaars", "Bulgarian"), "ca": t("Catalaans", "Catalan"),
    "cs": t("Tsjechisch", "Czech"), "da": t("Deens", "Danish"), "de": t("Duits", "German"), "el": t("Grieks", "Greek"),
    "en": t("Engels", "English"), "es": t("Spaans", "Spanish"), "et": t("Estisch", "Estonian"),
    "fa": t("Perzisch", "Persian"), "fi": t("Fins", "Finnish"), "fr": t("Frans", "French"), "he": t("Hebreeuws", "Hebrew"),
    "hi": t("Hindi", "Hindi"), "hr": t("Kroatisch", "Croatian"), "hu": t("Hongaars", "Hungarian"),
    "id": t("Indonesisch", "Indonesian"), "is": t("IJslands", "Icelandic"), "it": t("Italiaans", "Italian"),
    "ja": t("Japans", "Japanese"), "ko": t("Koreaans", "Korean"), "lt": t("Litouws", "Lithuanian"),
    "lv": t("Lets", "Latvian"), "ms": t("Maleis", "Malay"), "nb": t("Noors", "Norwegian"), "nl": t("Nederlands", "Dutch"),
    "no": t("Noors", "Norwegian"), "pl": t("Pools", "Polish"), "pt": t("Portugees", "Portuguese"),
    "ro": t("Roemeens", "Romanian"), "ru": t("Russisch", "Russian"), "sk": t("Slowaaks", "Slovak"),
    "sl": t("Sloveens", "Slovenian"), "sr": t("Servisch", "Serbian"), "sv": t("Zweeds", "Swedish"),
    "th": t("Thai", "Thai"), "tr": t("Turks", "Turkish"), "uk": t("Oekraïens", "Ukrainian"),
    "vi": t("Vietnamees", "Vietnamese"), "zh": t("Chinees", "Chinese")}
TALEN |= {three: TALEN[two] for three, two in (x.split(":") for x in (
    "ara:ar bul:bg cat:ca ces:cs cze:cs dan:da deu:de ger:de ell:el gre:el eng:en spa:es est:et fas:fa per:fa fin:fi fra:fr "
    "fre:fr heb:he hin:hi hrv:hr hun:hu ind:id isl:is ice:is ita:it jpn:ja kor:ko lit:lt lav:lv msa:ms may:ms nob:nb nld:nl "
    "dut:nl nor:no pol:pl por:pt ron:ro rum:ro rus:ru slk:sk slo:sk slv:sl srp:sr swe:sv tha:th tur:tr ukr:uk vie:vi zho:zh "
    "chi:zh").split())}


def taal_naam(code: str) -> str:
    return TALEN.get(code.lower().split("-")[0].split("_")[0], code)


def ondertitels_naast(pad: str) -> list[tuple[str, str]]:
    """De ondertitels die bij een video horen: 'Film.srt', 'Film.nl.srt', 'Film.en.forced.vtt', en die in een
    map 'Subs' ernaast. Staat er maar één video in de map, dan horen alle ondertitels erbij. [(pad, naam)]"""
    video = Path(os.path.abspath(pad))
    stam = video.stem.casefold()
    alleen = len(in_map(str(video))) <= 1
    uit: list[tuple[str, str]] = []
    plekken = [video.parent] + [video.parent / m for m in ("Subs", "subs", "Subtitles", "subtitles", "Sub", "sub")]
    gezien: set[str] = set()
    for map_ in plekken:
        try:
            namen = sorted(os.listdir(map_), key=natuurlijk)
        except OSError:
            continue
        for naam in namen:
            p = map_ / naam
            if p.suffix.lower() not in ONDERTITEL_EXT or not p.is_file():
                continue
            if str(p.resolve()) in gezien:
                continue
            klein = p.stem.casefold()
            if klein == stam:
                titel = ""                                      # Film.srt
            elif klein.startswith((stam + ".", stam + "_", stam + " ")):
                titel = _ondertitel_naam(p.stem[len(video.stem) + 1:])     # Film.nl.srt -> 'nl'
            elif map_ != video.parent or alleen:
                titel = TALEN.get(klein, p.stem)                # in Subs/, of de enige video in de map
            else:
                continue
            gezien.add(str(p.resolve()))
            uit.append((str(p), titel))
    # Precies dezelfde naam ('Film.srt') eerst: dat is meestal de goede.
    uit.sort(key=lambda x: x[1] != "")
    return uit


def _ondertitel_naam(rest: str) -> str:
    """'nl' -> 'Nederlands'; 'en.forced' -> 'Engels (forced)'; '' -> '' (de app noemt hem dan 'Ondertitels')."""
    delen = [d for d in re.split(r"[._ ]+", rest) if d]
    if delen and delen[0].casefold() in TALEN:
        naam = taal_naam(delen[0])
        extra = " ".join(delen[1:])
        return f"{naam} ({extra})" if extra else naam
    return rest


def lees_tekst(pad: str) -> str:
    """Een tekstbestand met een onbekende codering: UTF-8 (met of zonder BOM), UTF-16, anders Windows-1252 (oude
    Nederlandse ondertitels)."""
    data = Path(pad).read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


@dataclass
class Regel:
    begin: int      # ms
    eind: int
    tekst: str


_TIJD = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?")
_PIJL = re.compile(r"^\s*(\S+)\s*-->\s*(\S+)")
_TAG = re.compile(r"<[^>]*>|\{\\[^}]*\}")


def _ms(tekst: str) -> int | None:
    m = _TIJD.fullmatch(tekst.strip())
    if not m:
        return None
    u, mi, s, f = m.groups()
    frac = int((f or "0").ljust(3, "0")[:3])
    return ((int(u or 0) * 60 + int(mi)) * 60 + int(s)) * 1000 + frac


def lees_ondertitels(tekst: str) -> list[Regel]:
    """SRT en WebVTT (ze lijken genoeg op elkaar): blokken met 'begin --> eind' en daaronder de tekst. Opmaak
    (<i>, {\\an8}) gaat eruit; het beeld laat platte tekst zien."""
    uit: list[Regel] = []
    plain = html.unescape if tekst.lstrip("\ufeff").startswith("WEBVTT") else str     # there, > is written as &gt; (B571)
    regels = tekst.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = 0
    while i < len(regels):
        m = _PIJL.match(regels[i])
        if not m:
            i += 1
            continue
        begin, eind = _ms(m.group(1)), _ms(m.group(2))
        i += 1
        stuk: list[str] = []
        while i < len(regels) and regels[i].strip() and not _PIJL.match(regels[i]):
            stuk.append(regels[i])
            i += 1
        # Een nummer van het volgende blok (SRT) dat per ongeluk aan de tekst vastzit.
        if stuk and i < len(regels) and _PIJL.match(regels[i]) and stuk[-1].strip().isdigit():
            stuk.pop()
        if begin is None or eind is None or eind <= begin:
            continue
        schoon = "\n".join(s for s in (plain(_TAG.sub("", r)).strip() for r in stuk) if s)
        if schoon:
            uit.append(Regel(begin, eind, schoon))
    uit.sort(key=lambda r: r.begin)
    return uit


class Ondertitel:
    def __init__(self, regels: list[Regel], pad: str = ""):
        self.regels = regels
        self.pad = pad
        self._begins = [r.begin for r in regels]
        self._langste = max((r.eind - r.begin for r in regels), default=0)

    @classmethod
    def lees(cls, pad: str) -> Ondertitel:
        return cls(lees_ondertitels(lees_tekst(pad)), pad)

    def op(self, ms: int, verschuiving: int = 0) -> str:
        """De tekst op dit moment ('' als er niets is). Overlappende regels komen onder elkaar."""
        ms -= verschuiving
        i = bisect.bisect_right(self._begins, ms)
        nu: list[str] = []
        j = i - 1
        while j >= 0 and self.regels[j].begin >= ms - self._langste:
            r = self.regels[j]
            if r.begin <= ms < r.eind:
                nu.append(r.tekst)
            j -= 1
        return "\n".join(reversed(nu))

    def __len__(self) -> int:
        return len(self.regels)


# --------------------------------------------------------------------------------------------- bewaren

def lees_json(pad: Path) -> dict:
    try:
        data = json.loads(Path(pad).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def bewaar_json(pad: Path, data: dict) -> bool:
    """Eerst ernaast schrijven, dan in één keer vervangen: nooit een half bestand. False: niet bewaard."""
    pad = Path(pad)
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=pad.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)   # plain ASCII: a file name that is not UTF-8 has no other way (B548)
            os.replace(tmp, pad)
            return True
        finally:
            Path(tmp).unlink(missing_ok=True)   # still there when it failed (a full disk)
    except OSError:
        return False


def lees_instellingen(pad: Path) -> dict:
    data = lees_json(pad)
    uit = dict(STANDAARD)
    for k, std in STANDAARD.items():
        v = data.get(k)
        if isinstance(std, bool):
            if isinstance(v, bool):
                uit[k] = v
        elif isinstance(std, int):
            if isinstance(v, int) and not isinstance(v, bool):
                uit[k] = max(0, min(100, v))
        elif isinstance(std, float):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) in SNELHEDEN:
                uit[k] = float(v)
        elif isinstance(std, list):
            if isinstance(v, list):
                uit[k] = [str(x) for x in v if isinstance(x, str) and x]
    return uit


class Plekken:
    """Waar je was in elke video, zodat je verder kunt kijken. Alleen als je er echt in zat (na 15 seconden) en nog
    niet bijna aan het eind (de aftiteling telt als gezien)."""

    def __init__(self, pad: Path, nu=time.time):
        self.pad = Path(pad)
        self.nu = nu
        self.data: dict[str, dict] = {}
        self.changed: set[str] = set()   # by this window, not in the file yet
        self.lees()

    def lees(self) -> None:
        """What is in the file now, and what this window changed: Settings can empty the file while the window is open."""
        stored = {k: v for k, v in lees_json(self.pad).items()
                  if isinstance(v, dict) and isinstance(v.get("pos"), int) and isinstance(v.get("duur"), int)}
        self.data = with_own_changes(stored, self.data, self.changed)

    @staticmethod
    def bijna_klaar(pos: int, duur: int) -> bool:
        """Het laatste stukje: 5% (de aftiteling), en bij een lange video minstens 30 seconden."""
        grens = duur // 20
        if duur > 5 * KLAAR_MS:
            grens = max(KLAAR_MS, grens)
        return duur > 0 and duur - pos <= grens

    def onthoud(self, pad: str, pos: int, duur: int) -> None:
        pad = os.path.abspath(pad)
        if duur <= 0:
            return
        if pos < HERVAT_VANAF_MS or self.bijna_klaar(pos, duur):
            self.vergeet(pad)
            return
        self.data[pad] = {"pos": int(pos), "duur": int(duur), "tijd": int(self.nu())}
        self.changed.add(pad)
        if len(self.data) > MAX_PLEKKEN:
            oudste = sorted(self.data, key=lambda k: self.data[k].get("tijd", 0))
            for k in oudste[:len(self.data) - MAX_PLEKKEN]:
                self.vergeet(k)

    def vergeet(self, pad: str) -> None:
        pad = os.path.abspath(pad)
        self.data.pop(pad, None)
        self.changed.add(pad)

    def _place(self, pad: str, duur: int) -> dict | None:
        """What is remembered of this video. duur: how long the file is (0: not known yet). Another length than it had is
        another film under the same name, for example a new recording over the old one (B575)."""
        d = self.data.get(os.path.abspath(pad))
        return d if d and (not duur or abs(duur - d["duur"]) <= 1000) else None

    def hervat(self, pad: str, duur: int = 0) -> int:
        """Waar je verder kijkt (ms), of 0 om vooraan te beginnen. Iets terug, zodat je weet waar je was."""
        d = self._place(pad, duur)
        if not d:
            return 0
        return max(0, d["pos"] - 3000)

    def voortgang(self, pad: str, duur: int = 0) -> float | None:
        d = self._place(pad, duur)
        if not d or d["duur"] <= 0:
            return None
        return max(0.0, min(1.0, d["pos"] / d["duur"]))

    def bewaar(self) -> None:
        self.lees()
        if bewaar_json(self.pad, self.data):
            self.changed.clear()


def plaatje_naam(pad: str, st: os.stat_result | None = None) -> str:
    """De naam van het voorbeeldplaatje in de cache: verandert als de video verandert. st: what its drive said already."""
    try:
        st = st or os.stat(pad)
        sleutel = f"{os.path.abspath(pad)}\0{st.st_size}\0{int(st.st_mtime)}"
    except OSError:
        sleutel = os.path.abspath(pad)
    return hashlib.sha1(sleutel.encode("utf-8", "surrogateescape")).hexdigest() + ".jpg"
