#!/usr/bin/env python3
"""Test of the game compatibility data of the BugOS Store (compat-badges), without Qt and without network.

  A. build_files/games_compat.py, the image-build generator, on the fixtures in tools/fixtures/games_compat (real
     AWACY entries and real ProtonDB report shapes) plus generated reports packed into a dump tarball:
     schema, the 12-month window and its all-time fallback, the 4/5/10 report thresholds, AWACY-only, ProtonDB-only
     and Epic-only games, an AWACY game without a Steam id taking the ProtonDB game of the same title, the summary
     line; under 90 % readable reports, broken JSON, no network: no file, a 'skipped' line, exit 0. The network path
     with a fake urlopen: the newest dump from the GitHub listing, User-Agent 'bugos-build', and the fallback to
     guessed dump names when the listing is refused. The streaming JSON reader with tiny chunks.
  B. bugos_games_compat.load: missing file, truncated gzip, version 2, empty games list (None and one journal line
     each, never the search text); a good file is read once.
  C. search: 'elden' ranks Elden Ring first, case and accents ignored, punctuation ignored ('half life'), every word
     must match, a 2-letter query finds nothing.
  D. proton_verdict and anticheat_verdict at every boundary of the tables.
  E. Static: bugos_games_compat imports no urllib, socket, http, subprocess or Qt.

Usage:  python3 tools/test_games_compat.py
"""

from __future__ import annotations

import ast
import contextlib
import datetime as dt
import gzip
import io
import json
import os
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
FIXTURES = ROOT / "tools" / "fixtures" / "games_compat"
sys.path.insert(0, str(PY))
sys.path.insert(0, str(ROOT / "build_files"))
sys.dont_write_bytecode = True

import bugos_games_compat as gc  # noqa: E402
import games_compat as gen  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="bugos-games-compat-test-"))
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


DUMP_DAY = dt.date(2026, 12, 1)
DAY = 86400
NOW = int(dt.datetime(2026, 11, 20, tzinfo=dt.timezone.utc).timestamp())    # inside the 12 months
OLD = int(dt.datetime(2024, 6, 1, tzinfo=dt.timezone.utc).timestamp())      # outside the 12 months
EDGE_IN = int(dt.datetime(2025, 12, 1, tzinfo=dt.timezone.utc).timestamp())  # exactly 365 days before the dump


def report(appid, title: str, stamp: int, verdict: str) -> dict:
    """One report in the shape of the ProtonDB export (see tools/fixtures/games_compat/protondb-sample.json)."""
    return {"app": {"steam": {"appId": str(appid)}, "title": title},
            "responses": {"answerToWhatGame": str(appid), "installs": "yes", "type": "steamPlay", "verdict": verdict},
            "timestamp": stamp, "systemInfo": {"os": "Arch Linux", "gpu": "AMD Radeon RX 9070 XT"}}


def many(appid, title: str, yes: int, no: int, stamp: int = NOW) -> list[dict]:
    return ([report(appid, title, stamp + i, "yes") for i in range(yes)]
            + [report(appid, title, stamp + 1000 + i, "no") for i in range(no)])


def tarball(name: str, reports, raw: bytes | None = None) -> Path:
    """A dump tarball like protondb-data's: one member reports_piiremoved.json."""
    data = raw if raw is not None else json.dumps(reports, indent=2).encode()
    path = TMP / name
    with tarfile.open(path, "w:gz") as tar:
        info = tarfile.TarInfo("reports_piiremoved.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return path


def run_main(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = gen.main(list(args))
    return code, out.getvalue().strip()


def read_out(path: Path) -> dict:
    return json.loads(gzip.decompress(path.read_bytes()))


# =========================================================================================== A. generator ===
sample = json.loads((FIXTURES / "protondb-sample.json").read_text())
AWACY = FIXTURES / "awacy-games.json"
reports = list(sample)
reports += many(1245620, "ELDEN RING", 11, 1)                  # with the sample's May 2026 report: 13, 12 'yes'
reports += many(1001, "Four Reports", 4, 0)                    # 4: not kept (not in AWACY)
reports += many(1002, "Five Reports", 3, 2)                    # 5 at 60 %: kept, 'issues'
reports += many(1003, "Ten Reports", 9, 1)                     # 10 at 90 %: 'works'
reports += many(1004, "Nine Perfect", 9, 0)                    # 9 at 100 %: no verdict (not enough for 'works')
reports += many(1005, "Old Game", 2, 1) + many(1005, "Old Game", 6, 0, OLD)   # 3 recent: all time, 9 reports
reports += many(1006, "Fallen Game", 0, 6) + many(1006, "Fallen Game", 20, 0, OLD)  # 6 recent, all 'no'
reports += many(1007, "Edge Game", 5, 0, EDGE_IN) + many(1007, "Edge Game", 0, 5, EDGE_IN - 2 * DAY)
reports += many(1172470, "Apex Legends", 0, 7)                 # AWACY 'Denied' + ProtonDB
reports += many(1824220, "Chivalry 2", 5, 0)                   # AWACY lists it with an Epic id only
reports += many(1008, "Renamed Game", 5, 0, OLD) + [report(1008, "Renamed Game: Remastered", NOW, "yes")]
reports += many(1009, "Ënglish Café", 5, 0)
# A few records that cannot be read (under 10 %): no verdict, an odd app id, no timestamp, the old 'result' field.
bad = [{"app": {"steam": {"appId": "1010"}, "title": "X"}, "responses": {"type": "steamPlay"}, "timestamp": NOW},
       report("abc", "Odd Id", NOW, "yes"),
       {"app": {"steam": {"appId": "1011"}, "title": "Y"}, "responses": {"verdict": "yes"}},
       {"app": {"steam": {"appId": "1012"}, "title": "Z"}, "result": "Gold", "timestamp": NOW}]
good_count = len(reports)
reports += bad
dump = tarball("reports_dec1_2026.tar.gz", reports)

out = TMP / "out" / "games-compat.json.gz"
code, line = run_main("--protondb", str(dump), "--awacy", str(AWACY), "--out", str(out), "--today", "2026-12-14")
check(code == 0 and out.is_file(), f"generator: exit 0 and a file ({line!r})")
data = read_out(out) if out.is_file() else {"games": []}
games = {g["name"]: g for g in data["games"]}
check(line == f"games-compat: {len(data['games'])} games (ProtonDB reports_dec1_2026, AWACY 2026-12-14)",
      f"generator: one summary line for the build log ({line!r})")
check(data.get("version") == 1 and data.get("generated") == "2026-12-14"
      and data.get("sources") == {"protondb": {"dump": "reports_dec1_2026", "license": "ODbL-1.0"},
                                  "awacy": {"fetched": "2026-12-14", "license": "MIT"}},
      f"schema: version 1, generated date, sources with licences ({data.get('sources')})")
check(all(set(g) >= {"name", "steam", "epic", "proton", "anticheat"} for g in data["games"])
      and all(g["proton"] is None or set(g["proton"]) == {"reports", "runs", "window", "newest"} for g in data["games"])
      and all(g["anticheat"] is None or {"status", "engines", "changed"} <= set(g["anticheat"])
              for g in data["games"]),
      "schema: every game has name, steam, epic, proton {reports, runs, window, newest}, anticheat {status, ...}")
er = games.get("Elden Ring", {})
check(er.get("steam") == 1245620 and er.get("proton") == {"reports": 13, "runs": 0.923, "window": "12m",
                                                           "newest": "2026-11"}
      and er.get("anticheat", {}).get("status") == "Supported"
      and er.get("anticheat", {}).get("engines") == ["Easy Anti-Cheat"]
      and er.get("anticheat", {}).get("changed") == "2024-09-08"
      and er.get("anticheat", {}).get("slug") == "elden-ring" and "ELDEN RING" not in games,
      f"AWACY + ProtonDB: one Elden Ring with AWACY's name, 13 recent reports at 92.3 % (12 of 13, rounded "
      f"down) ({er})")
check("Four Reports" not in games and "Five Reports" in games and "Ten Reports" in games,
      "threshold: a game with 4 reports is left out, 5 and 10 are kept")
check(games["Five Reports"]["proton"]["reports"] == 5 and games["Five Reports"]["proton"]["runs"] == 0.6
      and games["Ten Reports"]["proton"]["runs"] == 0.9 and games["Nine Perfect"]["proton"]["runs"] == 1.0,
      "shares: 3 of 5 = 0.6, 9 of 10 = 0.9, 9 of 9 = 1.0")
og = games.get("Old Game", {}).get("proton") or {}
check(og.get("window") == "all" and og.get("reports") == 9 and og.get("runs") == 0.888 and og.get("newest") == "2026-11",
      f"window: fewer than 5 reports in 12 months falls back to all time, share rounded down ({og})")
fg = games.get("Fallen Game", {}).get("proton") or {}
check(fg.get("window") == "12m" and fg.get("reports") == 6 and fg.get("runs") == 0.0,
      f"window: 5 or more recent reports use only the last 12 months, old good reports do not count ({fg})")
eg = games.get("Edge Game", {}).get("proton") or {}
check(eg.get("window") == "12m" and eg.get("reports") == 5 and eg.get("runs") == 1.0,
      f"window: a report exactly 365 days before the dump is inside, two days earlier is outside ({eg})")
check(games.get("Renamed Game: Remastered", {}).get("steam") == 1008 and "Renamed Game" not in games,
      "title: the title of the newest report")
check(games.get("Apex Legends", {}).get("anticheat", {}).get("status") == "Denied"
      and games["Apex Legends"]["proton"]["reports"] == 7,
      "AWACY + ProtonDB: Apex Legends has both its anti-cheat status and its reports")
va = games.get("Valorant", {})
check(va.get("steam") is None and va.get("epic") == "valorant" and va.get("proton") is None
      and va.get("anticheat", {}).get("status") == "Denied",
      f"Epic-only AWACY game: no Steam id, the Epic slug, no Proton data ({va})")
ta = games.get("Escape from Tarkov", {})
check(ta.get("steam") is None and ta.get("epic") is None and ta.get("anticheat", {}).get("status") == "Planned",
      "AWACY-only game without any store id is kept")
ch = [g for g in data["games"] if g["name"] == "Chivalry 2"]
check(len(ch) == 1 and ch[0]["steam"] == 1824220 and ch[0]["epic"] == "chivalry-2"
      and ch[0]["proton"]["reports"] == 5 and ch[0]["anticheat"]["status"] == "Running",
      f"an AWACY game without a Steam id takes the ProtonDB game with the same title: one row ({ch})")
check(games.get("Half-Life", {}).get("native") is True and "native" not in er,
      "native: only set for games AWACY marks as native")
check(games.get("Ënglish Café", {}).get("steam") == 1009 and games.get("Grim Dawn") is None,
      "ProtonDB-only: kept from 5 reports (non-ASCII title intact); one sample report alone is not enough")
check([g["name"] for g in data["games"]] == sorted((g["name"] for g in data["games"]),
                                                   key=lambda n: n.casefold()),
      "games are sorted by name (a stable file between builds)")
check(oct(out.stat().st_mode & 0o777) == "0o644" and not list(out.parent.glob(".games-compat-*")),
      "file: mode 0644, no temporary file left")

# Under 90 % readable: no file.
out2 = TMP / "out2" / "games-compat.json.gz"
dump_bad = tarball("reports_nov1_2026.tar.gz", many(2001, "Some Game", 8, 0) + bad * 1 + bad[:1])
code, line = run_main("--protondb", str(dump_bad), "--awacy", str(AWACY), "--out", str(out2), "--today", "2026-12-14")
check(code == 0 and not out2.exists() and line == "games-compat: skipped (only 61 % of ProtonDB reports readable)",
      f"parse gate: 8 of 13 reports readable writes no file ({line!r})")
check(good_count / len(reports) >= 0.9, f"(the main fixture is above the gate: {good_count}/{len(reports)})")
# Broken JSON, not an array, no member, not a tarball.
for name, raw, why in (("reports_jan1_2026.tar.gz", b'[{"app": {"steam": {"appId": "1"}}, "time', "not valid JSON"),
                       ("reports_feb1_2026.tar.gz", b'{"reports": []}', "not a JSON array"),
                       ("reports_mar1_2026.tar.gz", b"[]", "has no reports")):
    code, line = run_main("--protondb", str(tarball(name, None, raw)), "--awacy", str(AWACY), "--out", str(out2))
    check(code == 0 and not out2.exists() and line.startswith("games-compat: skipped (") and why in line,
          f"broken dump ({why}): no file, exit 0 ({line!r})")
junk = TMP / "reports_apr1_2026.tar.gz"
junk.write_bytes(b"not a tarball at all")
code, line = run_main("--protondb", str(junk), "--awacy", str(AWACY), "--out", str(out2))
check(code == 0 and not out2.exists() and "ProtonDB dump unreadable" in line, f"not a tarball: skipped ({line!r})")
awacy_bad = TMP / "awacy-bad.json"
awacy_bad.write_text('{"games": []}')
code, line = run_main("--protondb", str(dump), "--awacy", str(awacy_bad), "--out", str(out2))
check(code == 0 and not out2.exists() and "AWACY games.json is not a list" in line, f"broken AWACY: skipped ({line!r})")

# The network path, with a fake urlopen.
LISTING = [{"name": n, "download_url": f"https://raw.githubusercontent.com/bdefore/protondb-data/master/reports/{n}"}
           for n in ("reports_oct1_2026.tar.gz", "reports_dec1_2026.tar.gz", "reports_nov1_2026.tar.gz",
                     "README.md", "reports_piiremoved.json")]
requests: list[tuple[str, str]] = []


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_net(routes: dict):
    def urlopen(req, timeout=None):
        url = req.full_url
        requests.append((url, req.get_header("User-agent")))
        answer = routes.get(url)
        if answer is None:
            raise HTTPError(url, 404, "Not Found", {}, None)
        if isinstance(answer, BaseException):
            raise answer
        return FakeResponse(answer)
    return urlopen


RAW = "https://raw.githubusercontent.com/bdefore/protondb-data/master/reports/"
routes = {gen.AWACY_URL: AWACY.read_bytes(), gen.PROTONDB_LIST_URL: json.dumps(LISTING).encode(),
          RAW + "reports_dec1_2026.tar.gz": dump.read_bytes()}
gen.urlopen = fake_net(routes)
out3 = TMP / "out3" / "games-compat.json.gz"
code, line = run_main("--out", str(out3), "--today", "2026-12-14")
check(code == 0 and out3.is_file() and read_out(out3) == data,
      f"network: the same file as from local files ({line!r})")
check([u for u, _ in requests] == [gen.AWACY_URL, gen.PROTONDB_LIST_URL, RAW + "reports_dec1_2026.tar.gz"]
      and all(a == "bugos-build" for _, a in requests),
      f"network: AWACY, the listing (one call), the newest dump; User-Agent bugos-build ({requests})")
# The listing is refused (rate limit): guessed names, newest first; this month's dump is not there yet.
requests.clear()
routes[gen.PROTONDB_LIST_URL] = HTTPError(gen.PROTONDB_LIST_URL, 403, "rate limit exceeded", {}, None)
out3.unlink()
code, line = run_main("--out", str(out3), "--today", "2027-01-05")
check(code == 0 and out3.is_file() and [u for u, _ in requests][2:] == [RAW + "reports_jan1_2027.tar.gz",
                                                                        RAW + "reports_dec1_2026.tar.gz"],
      f"network: listing refused, the guessed names jan1_2027 (missing) then dec1_2026 ({[u for u, _ in requests]})")
check(gen.guess_dumps(dt.date(2026, 2, 10)) == ["reports_feb1_2026.tar.gz", "reports_jan1_2026.tar.gz",
                                                "reports_dec1_2025.tar.gz", "reports_nov1_2025.tar.gz"],
      "guessed names cross the year boundary")
# No network at all.
gen.urlopen = fake_net({u: URLError("Name or service not known") for u in routes})
out4 = TMP / "out4" / "games-compat.json.gz"
code, line = run_main("--out", str(out4))
check(code == 0 and not out4.exists() and line.startswith("games-compat: skipped (URLError"),
      f"no network: no file, exit 0, a 'skipped' line ({line!r})")
check(gen.dump_date("reports_dec1_2026.tar.gz") == dt.date(2026, 12, 1) and gen.dump_date("reports_xyz1_2026.tar.gz")
      is None and gen.dump_date("reports_feb30_2026.tar.gz") is None and gen.dump_date("README.md") is None,
      "dump names: dates read from the name, anything else ignored")

# The streaming reader with tiny chunks: values split at every place, multi-byte characters split too.
text = json.dumps([{"a": "é€😀", "n": 12345}, [1, 2.5e3, True, None], "x", 7], ensure_ascii=False).encode()


class Chunks(io.RawIOBase):
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def read(self, n=-1):
        part = self.data[self.pos:self.pos + max(1, min(n, 3))]
        self.pos += len(part)
        return part


got = list(gen.iter_json_array(Chunks(text), chunk=5))
check(got == [{"a": "é€😀", "n": 12345}, [1, 2500.0, True, None], "x", 7],
      f"streaming reader: same values with 3-byte reads and 5-character chunks ({got})")
try:
    list(gen.iter_json_array(Chunks(b'[{"a": 1} {"b": 2}]'), chunk=4))
    missing_comma = False
except gen.Skip:
    missing_comma = True
check(missing_comma, "streaming reader: two values without a comma is broken JSON")

# ============================================================================================== B. loader ===
journal: list[str] = []
gc.journal = journal.append


def gz_file(name: str, payload) -> Path:
    p = TMP / name
    p.write_bytes(gzip.compress(json.dumps(payload).encode()))
    return p


gc.forget()
check(gc.load(TMP / "nothing-here.json.gz") is None and journal == ["games-compat: not loaded (file missing)"],
      f"load: a missing file gives None and one journal line ({journal})")
journal.clear()
truncated = TMP / "truncated.json.gz"
truncated.write_bytes(out.read_bytes()[:200])
check(gc.load(truncated) is None and journal == ["games-compat: not loaded (bad gzip)"],
      f"load: a truncated gzip gives None ({journal})")
journal.clear()
check(gc.load(gz_file("v2.json.gz", {"version": 2, "games": data["games"]})) is None
      and journal == ["games-compat: not loaded (version 2 unsupported)"], f"load: version 2 is not read ({journal})")
journal.clear()
check(gc.load(gz_file("empty.json.gz", {"version": 1, "generated": "2026-12-14", "games": []})) is None
      and journal == ["games-compat: not loaded (no games)"], f"load: an empty games list gives None ({journal})")
journal.clear()
check(gc.load(truncated) is None and journal == [], "load: once per run (the second call writes no second line)")
ds = gc.load(out)
check(ds is not None and len(ds.games) == len(data["games"]) and ds.generated == "2026-12-14" and journal == []
      and gc.load(out) is ds, "load: a good file is read once and kept, no journal line")
os.environ["BUGOS_GAMES_COMPAT"] = str(out)
check(gc.default_path() == out and gc.load() is ds, "load: BUGOS_GAMES_COMPAT points at another file (tests)")

# ============================================================================================== C. search ===
names = [g.name for g in gc.search(ds, "elden")]
check(names[:2] == ["Elden Ring", "Elden Ring: Nightreign"], f"search: 'elden' ranks Elden Ring first ({names})")
check([g.name for g in gc.search(ds, "  ÉLDEN   rïng ", 1)] == ["Elden Ring"],
      "search: case, accents and spaces ignored, limit honoured")
check([g.name for g in gc.search(ds, "half life")][:1] == ["Half-Life"] and gc.search(ds, "cafe")[0].name ==
      "Ënglish Café", "search: punctuation and accents in titles ignored ('half life' finds Half-Life)")
check([g.name for g in gc.search(ds, "ring elden")] == ["Elden Ring", "Elden Ring: Nightreign"]
      and gc.search(ds, "elden apex") == [], "search: every word must be in the title, in any order")
check(gc.search(ds, "el") == [] and gc.search(ds, "  ") == [] and gc.search(None, "elden") == [],
      "search: a 2-letter query, an empty query or no dataset finds nothing")
check([g.name for g in gc.search(ds, "reports")] == ["Ten Reports", "Five Reports"],
      "search: same kind of match ranks by number of reports (10 before 5)")
check(not [x for x in journal if "elden" in x.lower() or "half" in x.lower()],
      "search text is never written to the journal")

# ============================================================================================ D. verdicts ===


def game(reports=None, runs=None, status=None):
    return gc.Game("G", 1, None, None if reports is None else {"reports": reports, "runs": runs},
                   None if status is None else {"status": status, "engines": []})


table = [((10, 0.85), "works"), ((10, 0.849), "issues"), ((812, 0.93), "works"), ((9, 0.9), None),
         ((5, 0.85), None), ((5, 0.849), "issues"), ((5, 0.5), "issues"), ((5, 0.499), "broken"), ((6, 0.0), "broken"),
         ((4, 0.2), None), ((4, 1.0), None), ((0, 0.0), None)]
wrong = [(args, gc.proton_verdict(game(*args)), want) for args, want in table if gc.proton_verdict(game(*args)) != want]
check(not wrong and gc.proton_verdict(game()) is None,
      f"proton_verdict: works from 10 reports at 85 %, issues from 5 at 50 %, broken under 50 %, else none ({wrong})")
statuses = {"Supported": "supported", "Running": "running", "Planned": "planned", "Broken": "broken",
            "Denied": "denied"}
check(all(gc.anticheat_verdict(game(status=s)) == k for s, k in statuses.items())
      and gc.anticheat_verdict(game()) is None and gc.anticheat_verdict(game(status="Unknown")) is None,
      "anticheat_verdict: the five AWACY statuses, nothing for a game AWACY does not list")
rust = ds.by_steam.get(252490)
check(rust is not None and rust.name == "Rust" and gc.proton_verdict(rust) is None
      and gc.anticheat_verdict(rust) == "denied",
      "an AWACY game without reports: no Proton verdict, its anti-cheat status still there")

# ============================================================================================== E. static ===
tree = ast.parse((PY / "bugos_games_compat.py").read_text())
imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
check(not imported & {"urllib", "socket", "http", "subprocess", "requests", "PySide6"},
      f"bugos_games_compat imports no network, no subprocess and no Qt ({sorted(imported)})")
check("print(" not in (PY / "bugos_games_compat.py").read_text(), "bugos_games_compat prints nothing")
lic = ROOT / "system_files" / "usr" / "share" / "licenses" / "bugos-games-compat"
check((lic / "ODbL-1.0.txt").read_text().startswith("## ODC Open Database License (ODbL)")
      and "Database Contents License (DbCL)" in (lic / "DbCL-1.0.txt").read_text()
      and "Copyright © 2021 Starz0r, Curve" in (lic / "AWACY-MIT.txt").read_text()
      and "ProtonDB" in (ROOT / "NOTICE.md").read_text() and "Are We Anti-Cheat Yet" in (ROOT / "NOTICE.md").read_text(),
      "licences: ODbL, DbCL and AWACY's MIT notice are shipped, NOTICE.md names both sources")
build_sh = (ROOT / "build_files" / "build.sh").read_text()
check("python3 /ctx/games_compat.py --out /usr/share/bugos/games-compat.json.gz" in build_sh
      and 'echo "games-compat: skipped' in build_sh,
      "build.sh runs the generator fail-soft, with a 'skipped' line if it cannot even start")

print()
print("All good." if failures == 0 else f"{failures} check(s) failed.")
sys.exit(1 if failures else 0)
