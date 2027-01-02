"""BugOS Music: playlists and internet radio, without a window (so it can be tested).

Playlists
    Each playlist is an ordinary .m3u8 file in ~/.config/bugos/playlists, so any music player can read it. Music can
    also open .m3u, .m3u8 and .pls files from anywhere (double-click in Files): local songs play in the queue, a file
    with only internet addresses plays as a radio station.

Radio
    'My stations' live in the Music settings. Finding stations goes through radio-browser.info, a free, open list of
    stations run by volunteers. BugOS only sends what you search for (or your country code, for the popular stations)
    and a plain 'BugOS-Music' user agent, nothing else.
"""
from __future__ import annotations

import functools
import gettext
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

import bugos_base
from bugos_base import in_place_of

PLAYLIST_EXT = (".m3u", ".m3u8", ".pls")
MAX_NAME = 120
MAX_PLAYLIST_BYTES = 4 * 1024 * 1024
USER_AGENT = "BugOS-Music/1.0"
# radio-browser.info: 'all' picks a server for us; the others are there when that one does not answer.
RADIO_SERVERS = ("https://all.api.radio-browser.info", "https://de1.api.radio-browser.info",
                 "https://fi1.api.radio-browser.info")


def is_playlist(path: str | os.PathLike) -> bool:
    return os.fspath(path).lower().endswith(PLAYLIST_EXT)


def is_stream(location: str) -> bool:
    return location.lower().startswith(("http://", "https://"))


@dataclass
class Entry:
    location: str            # an absolute path, or an http(s) address
    title: str = ""
    duration: float = 0.0    # seconds, 0: unknown


# ===================================================================================================== reading files

def _location(text: str, base: Path | None) -> str | None:
    text = text.strip()
    if not text:
        return None
    if is_stream(text):
        return text
    if text.lower().startswith("file://"):
        text = urllib.parse.unquote(urllib.parse.urlparse(text).path)
    elif "://" in text:
        return None                       # rtsp, mms...: Qt cannot play those anyway
    if re.match(r"^[A-Za-z]:[\\/]", text):
        return None                       # a Windows path (C:\Music\...): not on this computer
    text = text.replace("\\", "/")       # 'Album\song.mp3' from a Windows playlist
    path = Path.home() / text[2:] if text.startswith("~/") else Path(text)     # ('~Name' is a folder, not a person: B553)
    if not path.is_absolute():
        if base is None:
            return None
        path = base / path
    return os.path.normpath(path)


def _lines(text: str) -> list[str]:
    """splitlines() also ends a line at a \\r, a U+2028 and more, and those can be in the middle of a title (B551). Only
    a file from an old Mac has nothing but \\r."""
    return text.split("\n" if "\n" in text else "\r")


def parse_m3u(text: str, base: Path | None = None) -> list[Entry]:
    """An .m3u or .m3u8 playlist: one location per line, '#EXTINF:duration,title' before it."""
    entries: list[Entry] = []
    title, duration = "", 0.0
    for line in _lines(text):
        line = line.strip().lstrip("﻿")
        if not line:
            continue
        if line.startswith("#"):
            if line.upper().startswith("#EXTINF:"):
                info = line[8:]
                length, _comma, rest = info.partition(",")
                try:
                    duration = max(0.0, float(length.split()[0])) if length.split() else 0.0
                except ValueError:
                    duration = 0.0
                title = rest.strip()
            continue
        loc = _location(line, base)
        if loc is not None:
            entries.append(Entry(loc, title, duration))
        title, duration = "", 0.0
    return entries


def parse_pls(text: str, base: Path | None = None) -> list[Entry]:
    """A .pls playlist: File1=..., Title1=..., Length1=..."""
    files: dict[int, str] = {}
    titles: dict[int, str] = {}
    lengths: dict[int, float] = {}
    for line in _lines(text):
        key, eq, value = line.strip().lstrip("﻿").partition("=")
        if not eq:
            continue
        m = re.fullmatch(r"(file|title|length)(\d+)", key.strip().lower())
        if not m:
            continue
        n = int(m.group(2))
        if m.group(1) == "file":
            files[n] = value.strip()
        elif m.group(1) == "title":
            titles[n] = value.strip()
        else:
            try:
                lengths[n] = max(0.0, float(value))
            except ValueError:
                pass
    entries = []
    for n in sorted(files):
        loc = _location(files[n], base)
        if loc is not None:
            entries.append(Entry(loc, titles.get(n, ""), lengths.get(n, 0.0)))
    return entries


def parse_playlist(text: str, name: str = "", base: Path | None = None) -> list[Entry]:
    if name.lower().endswith(".pls") or text.lstrip("﻿ \r\n").lower().startswith("[playlist]"):
        return parse_pls(text, base)
    return parse_m3u(text, base)


def read_playlist(path: str | os.PathLike, own: bool = False) -> list[Entry]:
    """The entries of a playlist file; relative paths count from the folder the file is in. [] if it cannot be read.
    own: a file of write_m3u8, always UTF-8 with the bytes of a name that is not UTF-8 as they are, and never cut off: the
    next change writes back what was read here (B550)."""
    path = Path(path)
    try:
        with open(path, "rb") as f:
            data = f.read(-1 if own else MAX_PLAYLIST_BYTES)
    except OSError:
        return []
    try:
        text = data.decode("utf-8", "surrogateescape" if own else "strict")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")    # an old .m3u from Windows
    return parse_playlist(text, path.name, path.parent.absolute())


def write_m3u8(path: str | os.PathLike, entries: Iterable[Entry]) -> None:
    """Write an extended .m3u8 (UTF-8), in one go."""
    path = Path(path)
    lines = ["#EXTM3U"]
    for e in entries:
        if e.title or e.duration:
            lines.append(f"#EXTINF:{round(e.duration) if e.duration else -1},{' '.join(e.title.splitlines())}")
        lines.append(Path(e.location).as_uri() if "\n" in e.location and e.location.startswith("/") else e.location)
    path.parent.mkdir(parents=True, exist_ok=True)
    with in_place_of(path) as new:
        # surrogateescape: a song whose file name is not UTF-8 goes in with the bytes it has on the disk (B548).
        new.write_text("\n".join(lines) + "\n", encoding="utf-8", errors="surrogateescape")


# ===================================================================================================== playlists

def valid_name(name: str) -> str | None:
    """The name cleaned up, or None when it cannot be a playlist name ('', '/', only dots, too long)."""
    name = " ".join(name.split())
    if not name or "/" in name or "\\" in name or name.strip(".") == "" or name.startswith("."):
        return None
    if len(name) > MAX_NAME or any(unicodedata.category(c) == "Cc" for c in name):
        return None
    return name


def sort_key(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()


class Playlists:
    """The playlists in one folder: '<name>.m3u8' each."""

    def __init__(self, folder: str | os.PathLike):
        self.folder = Path(folder)

    def path(self, name: str) -> Path:
        return self.folder / f"{name}.m3u8"

    def names(self) -> list[str]:
        try:
            found = [p.name[:-5] for p in self.folder.iterdir()
                     if p.name.lower().endswith(".m3u8") and not p.name.startswith(".") and p.is_file()]
        except OSError:
            return []
        return sorted(found, key=sort_key)

    def exists(self, name: str) -> bool:
        return self.path(name).is_file()

    def free_name(self, name: str) -> str:
        """'Party' -> 'Party (2)' when 'Party' is already there."""
        if not self.exists(name):
            return name
        n = 2
        while self.exists(f"{name} ({n})"):
            n += 1
        return f"{name} ({n})"

    def load(self, name: str) -> list[str]:
        """The locations in a playlist, in order (missing songs too: they may be on a USB stick)."""
        return [e.location for e in read_playlist(self.path(name), own=True)]

    def save(self, name: str, locations: Iterable[str], titles: Callable[[str], tuple[str, float]] | None = None) -> None:
        entries = []
        for loc in locations:
            title, duration = titles(loc) if titles is not None else ("", 0.0)
            entries.append(Entry(loc, title, duration))
        write_m3u8(self.path(name), entries)

    def create(self, name: str, locations: Iterable[str] = (), titles=None) -> str:
        """Make a new playlist; returns the name it got (maybe with ' (2)')."""
        clean = valid_name(name)
        if clean is None:
            raise ValueError(name)
        clean = self.free_name(clean)
        self.save(clean, locations, titles)
        return clean

    def rename(self, old: str, new: str) -> str:
        clean = valid_name(new)
        if clean is None:
            raise ValueError(new)
        if clean == old:
            return old
        # Other capitals only: a drive that does not see those (exFAT) finds this same playlist under the new name.
        if not (self.exists(clean) and os.path.samefile(self.path(old), self.path(clean))):
            clean = self.free_name(clean)
        os.replace(self.path(old), self.path(clean))
        return clean

    def delete(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)

    def add(self, name: str, locations: Iterable[str], titles=None) -> int:
        now = self.load(name)
        new = list(locations)
        self.save(name, now + new, titles)
        return len(new)

    def remove(self, name: str, indices: Iterable[int], titles=None) -> None:
        weg = set(indices)
        self.save(name, [loc for i, loc in enumerate(self.load(name)) if i not in weg], titles)

    def move(self, name: str, index: int, to: int, titles=None) -> int:
        """Move one entry to another place; returns where it ended up."""
        items = self.load(name)
        if not 0 <= index < len(items):
            return index
        to = max(0, min(len(items) - 1, to))
        items.insert(to, items.pop(index))
        self.save(name, items, titles)
        return to


# ===================================================================================================== radio

@dataclass
class Station:
    name: str
    url: str
    country: str = ""
    tags: str = ""
    codec: str = ""
    bitrate: int = 0
    homepage: str = ""
    uuid: str = ""
    countrycode: str = ""

    @property
    def country_label(self) -> str:
        """The country in your language ('country' is what radio-browser.info says, in English)."""
        return country_name(self.countrycode, self.country)

    @property
    def detail(self) -> str:
        """'Netherlands · pop, news · 128 kbit/s'"""
        parts = []
        if self.country:
            parts.append(self.country_label)
        tags = [x.strip() for x in self.tags.split(",") if x.strip()][:3]
        if tags:
            parts.append(", ".join(tags))
        if self.bitrate:
            parts.append(f"{self.bitrate} kbit/s")
        return " · ".join(parts)

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v}


def station_from_dict(d: dict) -> Station | None:
    """A station from the settings or from radio-browser.info; None when it has no usable address."""
    if not isinstance(d, dict):
        return None
    url = str(d.get("url_resolved") or d.get("url") or "").strip()
    if not is_stream(url):
        return None
    name = " ".join(str(d.get("name") or "").split()) or urllib.parse.urlparse(url).hostname or url
    try:
        bitrate = max(0, int(d.get("bitrate") or 0))
    except (TypeError, ValueError):
        bitrate = 0
    homepage = str(d.get("homepage") or "").strip()
    return Station(name=name[:MAX_NAME], url=url, country=str(d.get("country") or "").strip(),
                   tags=str(d.get("tags") or "").strip(), codec=str(d.get("codec") or "").strip(), bitrate=bitrate,
                   homepage=homepage if is_stream(homepage) else "",
                   uuid=str(d.get("stationuuid") or d.get("uuid") or "").strip(),
                   countrycode=str(d.get("countrycode") or "").strip().upper()[:2])


# The country names and their translations that KDE uses too (package iso-codes).
ISO_COUNTRIES = Path("/usr/share/iso-codes/json/iso_3166-1.json")


@functools.lru_cache(maxsize=1)
def _iso_countries() -> dict[str, str]:
    """{'NL': 'Netherlands'}; empty when the list is not there."""
    try:
        data = json.loads(ISO_COUNTRIES.read_text(encoding="utf-8"))
        return {c["alpha_2"]: c["name"] for c in data["3166-1"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def country_name(code: str, given: str, language: str = "") -> str:
    """The country's name in the language of BugOS; 'given' for English and when it cannot be looked up."""
    language = language or bugos_base.TAAL
    name = _iso_countries().get(code.upper()) if code else None
    if language == "en" or not name:
        return given
    translation = gettext.translation("iso_3166-1", languages=[language], fallback=True)
    translated = translation.gettext(name)
    return translated if translated != name else given


def stations_from_list(data) -> list[Station]:
    """Stations from a JSON list; doubles (the same address) only once, broken ones (lastcheckok 0) left out."""
    out: list[Station] = []
    seen: set[str] = set()
    if not isinstance(data, list):
        return out
    for d in data:
        if isinstance(d, dict) and d.get("lastcheckok") in (0, "0"):
            continue
        st = station_from_dict(d)
        if st is not None and st.url not in seen:
            seen.add(st.url)
            out.append(st)
    return out


def search_path(text: str = "", countrycode: str = "", limit: int = 40) -> str:
    """The radio-browser.info address part for a search, or for the popular stations in a country."""
    query = {"limit": str(limit), "hidebroken": "true", "order": "clickcount", "reverse": "true"}
    if text.strip():
        query["name"] = text.strip()
    elif countrycode:
        query["countrycode"] = countrycode.upper()
    return "/json/stations/search?" + urllib.parse.urlencode(query)


def fetch(url: str, timeout: float = 8.0, max_bytes: int = 4 * 1024 * 1024) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, */*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # https (RADIO_SERVERS) or a station address
        return r.read(max_bytes)


def search_stations(text: str = "", countrycode: str = "", fetcher: Callable[[str], bytes] = fetch) -> list[Station]:
    """Stations whose name has the text in it, or the popular ones in a country. Raises OSError without internet."""
    path = search_path(text, countrycode)
    last: Exception | None = None
    for server in RADIO_SERVERS:
        try:
            data = json.loads(fetcher(server + path).decode("utf-8", "replace"))
        except (OSError, ValueError) as e:
            last = e
            continue
        return stations_from_list(data)
    raise OSError(str(last) if last else "no server")


def resolve_stream(url: str, fetcher: Callable[[str], bytes] = fetch) -> str:
    """A station address that points to a .pls or .m3u file: the first stream in it. Anything else stays as it is.
    (.m3u8 is left alone: that is usually HLS, which the player handles itself.)"""
    path = urllib.parse.urlparse(url).path.lower()
    if not path.endswith((".pls", ".m3u")):
        return url
    try:
        data = fetcher(url)
    except OSError:
        return url
    text = data[:MAX_PLAYLIST_BYTES].decode("utf-8", "replace")
    for e in parse_playlist(text, path):
        if is_stream(e.location):
            return e.location
    return url


def country_code(locale_name: str) -> str:
    """'nl_NL' or 'nl-BE' -> 'NL' / 'BE'; '' when there is no country in it."""
    m = re.match(r"^[a-z]{2,3}[_-]([A-Za-z]{2})\b", locale_name or "")
    return m.group(1).upper() if m else ""
