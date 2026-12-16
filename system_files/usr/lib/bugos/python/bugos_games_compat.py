"""Game compatibility data for the BugOS Store (key compat-badges): ProtonDB reports and Are We Anti-Cheat Yet.

The data is built into the image once a week (build_files/games_compat.py writes /usr/share/bugos/games-compat.json.gz).
This module only reads that file: no network, no programs started, nothing written. Search text is never logged.

  load(path=None)                -> Dataset | None   (cached; None when the file is missing or unusable)
  search(dataset, query, limit)  -> list[Game]       (every word of the query in the title)
  proton_verdict(game)           -> 'works' | 'issues' | 'broken' | None
  anticheat_verdict(game)        -> 'supported' | 'running' | 'planned' | 'broken' | 'denied' | None

The Store turns the keys into labels; this module has no UI text. No Qt, so the tests and other programs can use it.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import zoeksleutel

PATH = Path("/usr/share/bugos/games-compat.json.gz")
VERSION = 1
MIN_QUERY = 3            # shorter search text finds no games (too many matches to be useful)

# Proton verdict from the share of reports that say the game runs (BugOS's own thresholds, not ProtonDB's tiers).
WORKS_REPORTS, WORKS_SHARE = 10, 0.85
SOME_REPORTS, SOME_SHARE = 5, 0.50

ANTICHEAT = {"Supported": "supported", "Running": "running", "Planned": "planned", "Broken": "broken",
             "Denied": "denied"}


@dataclass
class Game:
    name: str
    steam: int | None = None
    epic: str | None = None
    proton: dict | None = None
    anticheat: dict | None = None
    key: str = field(default="", repr=False)   # title_key(name), for search


@dataclass
class Dataset:
    games: list[Game]
    generated: str
    sources: dict
    by_steam: dict[int, Game] = field(default_factory=dict, repr=False)


def journal(message: str) -> None:
    """One line in the journal (identifier bugos-store, priority notice). Tests replace this function."""
    try:
        import syslog
        syslog.openlog("bugos-store", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_NOTICE, message)
    except OSError:
        pass


_cache: dict[str, Dataset | None] = {}


def title_key(text: str) -> str:
    """Text for matching titles: zoeksleutel (lower case, no accents) with punctuation and symbols as spaces, so
    'half life' finds 'Half-Life' and 'crysis' finds 'Crysis Warhead®'. Same rule as title_key in
    build_files/games_compat.py."""
    return " ".join(re.sub(r"[\W_]+", " ", zoeksleutel(text)).split())


def default_path() -> Path:
    return Path(os.environ.get("BUGOS_GAMES_COMPAT", str(PATH)))


def _game(g) -> Game | None:
    if not isinstance(g, dict) or not isinstance(g.get("name"), str) or not g["name"].strip():
        return None
    steam = g.get("steam")
    steam = steam if isinstance(steam, int) and not isinstance(steam, bool) and steam > 0 else None
    epic = g.get("epic") if isinstance(g.get("epic"), str) else None
    proton = g.get("proton")
    if not (isinstance(proton, dict) and isinstance(proton.get("reports"), int)
            and isinstance(proton.get("runs"), (int, float))):
        proton = None
    anticheat = g.get("anticheat")
    if not (isinstance(anticheat, dict) and anticheat.get("status") in ANTICHEAT):
        anticheat = None
    name = g["name"].strip()
    return Game(name, steam, epic, proton, anticheat, title_key(name))


def parse(raw: bytes) -> tuple[Dataset | None, str]:
    """(dataset, '') or (None, why) for the gzip bytes of a dataset file."""
    try:
        data = json.loads(gzip.decompress(raw))
    except (OSError, EOFError, zlib.error):
        return None, "bad gzip"
    except (ValueError, UnicodeDecodeError):
        return None, "bad JSON"
    if not isinstance(data, dict):
        return None, "bad JSON"
    if data.get("version") != VERSION:
        return None, f"version {data.get('version')} unsupported"
    games = [g for g in map(_game, data.get("games") if isinstance(data.get("games"), list) else []) if g]
    ds = Dataset(games, str(data.get("generated") or ""),
                 data.get("sources") if isinstance(data.get("sources"), dict) else {})
    ds.by_steam = {g.steam: g for g in games if g.steam is not None}
    return ds, ""


def load(path: Path | str | None = None) -> Dataset | None:
    """The dataset, read once per path and kept. None (and one journal line) when it cannot be used. An empty games
    list also gives None: there is nothing to show."""
    p = Path(path) if path is not None else default_path()
    if str(p) in _cache:
        return _cache[str(p)]
    try:
        raw = p.read_bytes()
    except FileNotFoundError:
        ds, why = None, "file missing"
    except OSError as e:
        ds, why = None, f"unreadable ({type(e).__name__})"
    else:
        ds, why = parse(raw)
        if ds is not None and not ds.games:
            ds, why = None, "no games"
    if ds is None:
        journal(f"games-compat: not loaded ({why})")
    _cache[str(p)] = ds
    return ds


def forget() -> None:
    """Drop the cache (tests)."""
    _cache.clear()


def search(dataset: Dataset | None, query: str, limit: int | None = None) -> list[Game]:
    """Games whose title holds every word of the query (case and accents ignored). Exact titles first, then titles
    that start with the query, then by number of reports (a measure of how much the game is played)."""
    if dataset is None:
        return []
    q = title_key(query or "")
    if len(q) < MIN_QUERY:
        return []
    words = q.split()
    hits = [g for g in dataset.games if all(w in g.key for w in words)]

    def rank(g: Game):
        reports = g.proton["reports"] if g.proton else 0
        return (g.key != q, not g.key.startswith(q), -reports, g.key)

    hits.sort(key=rank)
    return hits[:limit] if limit is not None else hits


def proton_verdict(game: Game) -> str | None:
    """'works' (at least 10 reports, at least 85 % runs), 'issues' (at least 5 reports, 50 % up to 85 %), 'broken'
    (at least 5 reports, under 50 %), or None: not enough reports to say (also 5 to 9 reports at 85 % or more)."""
    p = game.proton
    if not p:
        return None
    n, share = p.get("reports", 0), p.get("runs", 0.0)
    if n >= WORKS_REPORTS and share >= WORKS_SHARE:
        return "works"
    if n < SOME_REPORTS or share >= WORKS_SHARE:
        return None
    return "issues" if share >= SOME_SHARE else "broken"


def anticheat_verdict(game: Game) -> str | None:
    """The AWACY status as a key, or None when the game is not listed (never 'no anti-cheat')."""
    return ANTICHEAT.get((game.anticheat or {}).get("status"))
