#!/usr/bin/python3
"""Build the game compatibility dataset of the BugOS Store (/usr/share/bugos/games-compat.json.gz).

Runs once per image build (build_files/build.sh, after the Store icons). The user's computer never looks anything up:
the Store reads only the file this script writes (bugos_games_compat).

Sources, both fetched anonymously with User-Agent 'bugos-build':
  - ProtonDB report exports (github.com/bdefore/protondb-data, ODbL 1.0 + DbCL 1.0): the newest monthly dump,
    streamed (tarfile in stream mode) and parsed one report at a time. Per report: app.steam.appId, app.title,
    timestamp and responses.verdict ('yes' / 'no').
  - Are We Anti-Cheat Yet games.json (MIT): name, status, anticheats, storeIds.steam, storeIds.epic, dateChanged,
    native.

Per Steam app id: the reports of the 12 months before the dump (all reports when that is fewer than 5), the share
that says the game runs, and the month of the newest report. A game is kept when AWACY lists it or when it has at
least 5 reports. ProtonDB's own tiers (Platinum, Gold ...) are not used: these numbers are not their formula.

Fail-soft: any problem (no network, a source moved, fewer than 90 % of the reports readable) writes no file, prints
'games-compat: skipped (<reason>)' and exits 0, so the image build goes on. Success prints one summary line.

Usage:  games_compat.py [--out PATH] [--protondb FILE.tar.gz] [--awacy games.json] [--today YYYY-MM-DD]
        (--protondb / --awacy: local files instead of downloading, for tests and for a build without GitHub)
"""

from __future__ import annotations

import argparse
import codecs
import datetime as dt
import gzip
import json
import os
import re
import sys
import tarfile
import tempfile
import unicodedata
from pathlib import Path
from urllib.request import Request, urlopen

OUT = Path("/usr/share/bugos/games-compat.json.gz")
USER_AGENT = "bugos-build"
TIMEOUT = 60
AWACY_URL = "https://raw.githubusercontent.com/AreWeAntiCheatYet/AreWeAntiCheatYet/HEAD/games.json"
PROTONDB_LIST_URL = "https://api.github.com/repos/bdefore/protondb-data/contents/reports"
PROTONDB_RAW_URL = "https://raw.githubusercontent.com/bdefore/protondb-data/master/reports/{}"
PROTONDB_MEMBER = "reports_piiremoved.json"

VERSION = 1
MIN_REPORTS = 5          # fewer reports in a window: no share is computed from it
WINDOW_DAYS = 365        # 'last 12 months', counted back from the dump date
MIN_PARSE_SHARE = 0.90   # fewer readable reports than this: the dump format changed, write nothing
MAX_RECORD = 16 << 20    # one report never needs this much text; more means the JSON is broken
AWACY_STATUSES = ("Supported", "Running", "Planned", "Broken", "Denied")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")
DUMP_NAME = re.compile(r"^reports_([a-z]{3})(\d{1,2})_(\d{4})\.tar\.gz$")


class Skip(Exception):
    """A reason to write no file (printed as 'games-compat: skipped (<reason>)')."""


# ------------------------------------------------------------------------------------------------ network ---

def fetch(url: str, timeout: int = TIMEOUT):
    """An open HTTP response (a file object). Tests replace urlopen in this module."""
    return urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout)


def fetch_bytes(url: str) -> bytes:
    with fetch(url) as r:
        return r.read()


# ---------------------------------------------------------------------------------------- ProtonDB dumps ---

def dump_date(name: str) -> dt.date | None:
    """reports_dec1_2026.tar.gz -> 2026-12-01; None for any other name."""
    m = DUMP_NAME.match(name)
    if not m or m.group(1) not in MONTHS:
        return None
    try:
        return dt.date(int(m.group(3)), MONTHS.index(m.group(1)) + 1, int(m.group(2)))
    except ValueError:
        return None


def newest_dump(listing: list) -> tuple[str, str]:
    """(file name, download url) of the newest dump in a GitHub 'contents' listing."""
    dumps = []
    for e in listing if isinstance(listing, list) else []:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str):
            continue
        datum = dump_date(e["name"])
        if datum is not None:
            dumps.append((datum, e["name"], e.get("download_url") or PROTONDB_RAW_URL.format(e["name"])))
    if not dumps:
        raise Skip("no ProtonDB dump listed")
    _, name, url = max(dumps)
    if not url.startswith("https://"):
        raise Skip("ProtonDB dump url is not https")
    return name, url


def guess_dumps(today: dt.date, months: int = 4) -> list[str]:
    """Names to try when the GitHub listing is not available (rate limit): the first of this month and the months
    before, newest first. Dumps are published on the 1st."""
    names, year, month = [], today.year, today.month
    for _ in range(months):
        names.append(f"reports_{MONTHS[month - 1]}1_{year}.tar.gz")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return names


def iter_json_array(stream, chunk: int = 1 << 20):
    """The elements of a top-level JSON array, one at a time, without holding the whole text in memory (the dump is
    over 500 MB of JSON). Raises Skip when the text is not a JSON array."""
    utf8 = codecs.getincrementaldecoder("utf-8")()

    def read(n: int) -> str:
        data = stream.read(n)
        return utf8.decode(data, final=not data)

    decoder = json.JSONDecoder()
    buf = read(chunk)
    pos = 0
    while True:   # the opening bracket
        while pos < len(buf) and buf[pos].isspace():
            pos += 1
        if pos < len(buf):
            break
        more = read(chunk)
        if not more:
            raise Skip("ProtonDB dump is empty")
        buf, pos = buf[pos:] + more, 0
    if buf[pos] != "[":
        raise Skip("ProtonDB dump is not a JSON array")
    pos += 1
    eof = False
    expect_value = True
    while True:
        while pos < len(buf) and (buf[pos].isspace() or (buf[pos] == "," and not expect_value)):
            if buf[pos] == ",":
                expect_value = True
            pos += 1
        if pos >= len(buf):
            if eof:
                raise Skip("ProtonDB dump ends early")
            more = read(chunk)
            buf, pos = buf[pos:] + more, 0
            eof = not more
            continue
        if buf[pos] == "]":
            return
        if not expect_value:
            raise Skip("ProtonDB dump is not valid JSON")
        try:
            value, end = decoder.raw_decode(buf, pos)
        except json.JSONDecodeError:
            if eof or len(buf) - pos > MAX_RECORD:
                raise Skip("ProtonDB dump is not valid JSON") from None
            more = read(chunk)
            buf, pos = buf[pos:] + more, 0
            eof = not more
            continue
        if end >= len(buf) and not eof:
            # A number or literal at the very end of the buffer may continue in the next chunk: read on first.
            more = read(chunk)
            if more:
                buf, pos = buf[pos:] + more, 0
                continue
            eof = True
        yield value
        pos = end
        expect_value = False
        if pos > chunk:
            buf, pos = buf[pos:], 0


def read_report(r) -> tuple[int, str, int, bool] | None:
    """(steam app id, title, timestamp, runs) of one report, or None when a field is missing or odd."""
    try:
        app = r["app"]
        appid = app["steam"]["appId"]
        title = app.get("title")
        stamp = r["timestamp"]
        verdict = r["responses"]["verdict"]
    except (KeyError, TypeError):
        return None
    if isinstance(appid, int):
        appid = str(appid)
    if not isinstance(appid, str) or not appid.isdigit() or not 0 < int(appid) < 1 << 32:
        return None
    if not isinstance(stamp, (int, float)) or isinstance(stamp, bool) or stamp <= 0:
        return None
    if verdict not in ("yes", "no"):
        return None
    return int(appid), title.strip() if isinstance(title, str) else "", int(stamp), verdict == "yes"


def aggregate(reports, reference: dt.date) -> tuple[dict[int, dict], int, int]:
    """Count the reports per Steam app id. Returns (per app, records seen, records readable)."""
    since = dt.datetime.combine(reference - dt.timedelta(days=WINDOW_DAYS), dt.time(),
                                tzinfo=dt.timezone.utc).timestamp()
    apps: dict[int, dict] = {}
    seen = good = 0
    for r in reports:
        seen += 1
        rep = read_report(r)
        if rep is None:
            continue
        good += 1
        appid, title, stamp, runs = rep
        a = apps.get(appid)
        if a is None:
            a = apps[appid] = {"all": 0, "all_yes": 0, "recent": 0, "recent_yes": 0, "newest": 0, "title": ""}
        a["all"] += 1
        a["all_yes"] += runs
        if stamp >= since:
            a["recent"] += 1
            a["recent_yes"] += runs
        if stamp >= a["newest"]:
            a["newest"] = stamp
            if title:
                a["title"] = title
    return apps, seen, good


def proton_entry(a: dict) -> dict:
    """The 'proton' object of one game: 12 months when there are enough reports, else all time."""
    if a["recent"] >= MIN_REPORTS:
        n, yes, window = a["recent"], a["recent_yes"], "12m"
    else:
        n, yes, window = a["all"], a["all_yes"], "all"
    # Rounded down, so a share just under a threshold never moves above it.
    runs = int(yes * 1000 // n) / 1000 if n else 0.0
    newest = dt.datetime.fromtimestamp(a["newest"], dt.timezone.utc).strftime("%Y-%m")
    return {"reports": n, "runs": runs, "window": window, "newest": newest}


def read_protondb(tarball, reference: dt.date | None = None) -> tuple[dict[int, dict], int, int]:
    """Stream a dump tarball (a path or an open binary stream) and aggregate its reports."""
    opened = open(tarball, "rb") if isinstance(tarball, (str, Path)) else tarball
    try:
        try:
            with tarfile.open(fileobj=opened, mode="r|gz") as tar:
                for member in tar:
                    if Path(member.name).name != PROTONDB_MEMBER or not member.isfile():
                        continue
                    f = tar.extractfile(member)
                    if f is None:
                        break
                    return aggregate(iter_json_array(f), reference or dt.datetime.now(dt.timezone.utc).date())
        except (tarfile.TarError, OSError, EOFError, UnicodeDecodeError) as e:
            raise Skip(f"ProtonDB dump unreadable: {type(e).__name__}") from None
    finally:
        if opened is not tarball:
            opened.close()
    raise Skip(f"no {PROTONDB_MEMBER} in the ProtonDB dump")


# ------------------------------------------------------------------------------------------------- AWACY ---

def read_awacy(data: bytes | str) -> list[dict]:
    """The usable entries of AWACY's games.json: name, status, engines, Steam id, Epic slug, date."""
    try:
        games = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        raise Skip("AWACY games.json is not valid JSON") from None
    if not isinstance(games, list):
        raise Skip("AWACY games.json is not a list")
    out = []
    for g in games:
        if not isinstance(g, dict) or not isinstance(g.get("name"), str) or not g["name"].strip():
            continue
        if g.get("status") not in AWACY_STATUSES:
            continue
        ids = g.get("storeIds") if isinstance(g.get("storeIds"), dict) else {}
        steam = ids.get("steam")
        steam = int(steam) if isinstance(steam, str) and steam.isdigit() else steam if isinstance(steam, int) else None
        epic = ids.get("epic")
        epic = epic.get("slug") if isinstance(epic, dict) else epic if isinstance(epic, str) else None
        engines = [a.strip() for a in g.get("anticheats") or [] if isinstance(a, str) and a.strip()]
        changed = g.get("dateChanged") if isinstance(g.get("dateChanged"), str) else ""
        changed = changed[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", changed) else None
        slug = g.get("slug") if isinstance(g.get("slug"), str) and SLUG.match(g["slug"]) else None
        out.append({"name": g["name"].strip(), "steam": steam or None, "epic": epic or None, "slug": slug,
                    "status": g["status"], "engines": engines, "changed": changed, "native": g.get("native") is True})
    if not out:
        raise Skip("AWACY games.json has no games")
    return out


# ---------------------------------------------------------------------------------------------- dataset ---

def title_key(name: str) -> str:
    """A title for comparing: lower case, no accents, punctuation and symbols (®, ™, ':') as spaces. The same rule as
    the search key in bugos_games_compat."""
    t = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", name).lower()).replace("ß", "ss")
    return " ".join(re.sub(r"[\W_]+", " ", t).split())


def build(apps: dict[int, dict], awacy: list[dict], dump: str, today: dt.date) -> dict:
    """The dataset (schema version 1). An AWACY game without a Steam id takes the ProtonDB game with exactly the same
    title (the one with the most reports), so the same game is not listed twice."""
    games = []
    by_steam: dict[int, dict] = {}
    no_steam: dict[str, dict] = {}
    for g in awacy:
        game = {"name": g["name"], "steam": g["steam"], "epic": g["epic"], "proton": None,
                "anticheat": {"status": g["status"], "engines": g["engines"], "changed": g["changed"]}}
        if g["slug"]:
            game["anticheat"]["slug"] = g["slug"]   # its page: areweanticheatyet.com/game/<slug>
        if g["native"]:
            game["native"] = True
        if g["steam"] is not None:
            if g["steam"] in by_steam:
                continue   # AWACY lists a few games twice: the first one wins
            by_steam[g["steam"]] = game
        else:
            no_steam.setdefault(title_key(g["name"]), game)
        games.append(game)
    for appid, a in sorted(apps.items(), key=lambda kv: (-kv[1]["all"], kv[0])):
        game = by_steam.get(appid)
        if game is None:
            if a["all"] < MIN_REPORTS or not a["title"]:
                continue
            game = no_steam.pop(title_key(a["title"]), None)
            if game is not None:
                game["steam"] = appid
            else:
                game = {"name": a["title"], "steam": appid, "epic": None, "proton": None, "anticheat": None}
                games.append(game)
        game["proton"] = proton_entry(a)
    games.sort(key=lambda g: (g["name"].casefold(), g["steam"] or 0))
    return {"version": VERSION, "generated": today.isoformat(),
            "sources": {"protondb": {"dump": dump.removesuffix(".tar.gz"), "license": "ODbL-1.0"},
                        "awacy": {"fetched": today.isoformat(), "license": "MIT"}},
            "games": games}


def write(dataset: dict, out: Path) -> None:
    """Write the gzip file in one go (a temporary file next to it, then a rename)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(dataset, ensure_ascii=False, separators=(",", ":")).encode()
    fd, tmp = tempfile.mkstemp(prefix=".games-compat-", dir=out.parent)
    try:
        with os.fdopen(fd, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=9) as gz:
            gz.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def summary(dataset: dict) -> str:
    n = f"{len(dataset['games']):,}".replace(",", " ")
    return (f"games-compat: {n} games (ProtonDB {dataset['sources']['protondb']['dump']}, "
            f"AWACY {dataset['sources']['awacy']['fetched']})")


def run(out: Path, today: dt.date, protondb: Path | None = None, awacy: Path | None = None) -> str:
    """Fetch, aggregate and write. Returns the line for the build log; raises Skip when there is no file."""
    if awacy is not None:
        awacy_games = read_awacy(awacy.read_bytes())
    else:
        awacy_games = read_awacy(fetch_bytes(AWACY_URL))
    if protondb is not None:
        name = protondb.name
        reference = dump_date(name) or today
        apps, seen, good = read_protondb(protondb, reference)
    else:
        try:
            candidates = [newest_dump(json.loads(fetch_bytes(PROTONDB_LIST_URL)))]
        except (OSError, ValueError, Skip):
            candidates = [(n, PROTONDB_RAW_URL.format(n)) for n in guess_dumps(today)]
        for i, (name, url) in enumerate(candidates):
            try:
                with fetch(url, timeout=300) as response:
                    apps, seen, good = read_protondb(response, dump_date(name) or today)
                break
            except OSError:
                if i == len(candidates) - 1:
                    raise
    if seen == 0:
        raise Skip("ProtonDB dump has no reports")
    if good < seen * MIN_PARSE_SHARE:
        raise Skip(f"only {good * 100 // seen} % of ProtonDB reports readable")
    dataset = build(apps, awacy_games, name, today)
    write(dataset, out)
    return summary(dataset)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build the BugOS Store game compatibility dataset.")
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--protondb", type=Path, help="a local ProtonDB dump (reports_<mon><d>_<yyyy>.tar.gz)")
    p.add_argument("--awacy", type=Path, help="a local AWACY games.json")
    p.add_argument("--today", type=dt.date.fromisoformat, default=None)
    a = p.parse_args(argv)
    today = a.today or dt.datetime.now(dt.timezone.utc).date()
    try:
        print(run(a.out, today, a.protondb, a.awacy), flush=True)
    except Skip as e:
        print(f"games-compat: skipped ({e})", flush=True)
    except (OSError, ValueError) as e:   # network, HTTP errors (HTTPError is an OSError), disk
        print(f"games-compat: skipped ({type(e).__name__}: {e})", flush=True)
    except Exception as e:  # noqa: BLE001 - data, not a feature: never stop the image build
        print(f"games-compat: skipped ({type(e).__name__})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
