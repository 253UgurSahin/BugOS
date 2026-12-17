#!/usr/bin/env python3
"""Release check: does every install source the Store offers still resolve? Needs internet; skips without it.

What it checks, against the real services:
  - Flathub: every app id in store.json, windows-apps.json ('Used this on Windows?'), overstap-apps.json (BugOS
    Switch, kind 'winkel') and alternatives.txt exists (/api/v2/appstream/<id>), has an x86_64 build
    (/api/v2/summary/<id>) and is not end-of-life (/api/v2/eol/message);
  - direct apps (store.json 'direct' blocks): the resolver finds the newest download the way the Store does
    (bugos_store_direct.resolve: the apt or rpm-md repository with its signature against the pinned vendor key and
    the index checksums, the JSON API, the fixed URL, the GitHub release asset with its digest), and the download
    itself answers (a HEAD request, nothing is downloaded);
  - Windows programs (windows-apps.json 'wine'): the newest GitHub release has exactly one installer matching the
    pattern, with a sha256 digest.

Every line is OK, FAIL (the source answered and is wrong: gone, end-of-life, bad signature, no matching asset) or
SKIP (no answer: offline, a timeout, GitHub's rate limit or a proxy that blocks it). Exit 1 only when something
FAILed. No network at all: one SKIP line and exit 0.

GitHub: anonymous by default; GITHUB_TOKEN in the environment (CI) is sent only to api.github.com, for the rate limit.
The Store itself never sends a token.

Usage:  python3 tools/check_store_sources.py [--only flathub|direct|wine] [--quiet]
The offline half (the list of sources and how answers are classified) is tested by tools/test_store_sources.py.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import socket
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
DATA = ROOT / "system_files" / "usr" / "share" / "bugos"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True

import bugos_github_release as gh  # noqa: E402
import bugos_store_direct as direct  # noqa: E402

FLATHUB = "https://flathub.org/api/v2"
TIMEOUT = 30
USER_AGENT = "BugOS-release-check/1.0"


class Skip(Exception):
    """No usable answer (offline, timeout, rate limit): neither OK nor FAIL."""


class Fail(Exception):
    """The source answered, and it is wrong."""


# ============================================================================ the list of sources ===

def _json(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def flathub_ids() -> dict[str, list[str]]:
    """Every Flathub id the Store can install, with where it is named ({id: ['store.json', ...]})."""
    builtin = {"org.kde.ark", "org.kde.kwrite"}   # alternatives.txt may name apps that are in the image itself
    out: dict[str, list[str]] = {}

    def add(app_id: str, where: str) -> None:
        if app_id and not app_id.startswith("bugos-") and app_id not in builtin:
            out.setdefault(app_id, [])
            if where not in out[app_id]:
                out[app_id].append(where)

    for a in _json("store.json")["apps"]:
        if not (direct.is_direct(a) or direct.is_builtin(a)):
            add(a["id"], "store.json")
    for a in _json("windows-apps.json").get("alternatieven", []):
        add(a.get("id", ""), "windows-apps.json")
    for a in _json("overstap-apps.json").get("apps", []):
        if a.get("soort") == "winkel":
            add(a.get("id", ""), "overstap-apps.json")
    for line in (DATA / "alternatives.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#") and line.count("|") >= 2:
            add(line.split("|")[2].strip(), "alternatives.txt")
    return out


def direct_entries() -> list[dict]:
    return direct.direct_apps(_json("store.json"))


def wine_entries() -> list[dict]:
    return [p for p in _json("windows-apps.json").get("wine", []) if isinstance(p, dict)]


# ============================================================================================ network ===

def _open(url: str, method: str = "GET"):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=TIMEOUT)


def get_json(url: str):
    """GET a JSON answer. 404 -> Fail; no connection or a 5xx -> Skip."""
    try:
        with _open(url) as r:
            return json.loads(r.read(16 * 1024 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise Fail(f"HTTP 404 for {url}") from None
        raise Skip(f"HTTP {e.code} for {url}") from None
    except (urllib.error.URLError, OSError) as e:
        raise Skip(f"{url}: {getattr(e, 'reason', e)}") from None
    except ValueError:
        raise Fail(f"{url}: the answer is not JSON") from None


def online() -> bool:
    """Is there a route to the internet at all? (DNS for flathub.org.)"""
    try:
        socket.getaddrinfo("flathub.org", 443)
        return True
    except OSError:
        return False


# ============================================================================================ checks ===

def check_flathub(app_id: str, eol: dict, fetch=get_json) -> str:
    """'' when fine; raises Fail or Skip."""
    if app_id in eol:
        raise Fail(f"end-of-life on Flathub: {str(eol[app_id])[:160]}")
    data = fetch(f"{FLATHUB}/appstream/{app_id}")
    if not isinstance(data, dict) or data.get("id") not in (app_id, None) or not data.get("name"):
        raise Fail("Flathub has no app with this id")
    summary = fetch(f"{FLATHUB}/summary/{app_id}")
    arches = summary.get("arches") if isinstance(summary, dict) else None
    if not arches or "x86_64" not in arches:
        raise Fail(f"no x86_64 build on Flathub ({arches})")
    return data["name"]


def check_direct(app: dict, resolve=None, head=None) -> str:
    """Resolve like the Store does, then ask for the download (HEAD, nothing downloaded)."""
    resolve = resolve or direct.resolve
    head = head or direct.head
    try:
        found = resolve(app)
        info = head(found["url"])
    except direct.DirectError as e:
        if e.code == "network" or (e.code == "unresolved" and _github_blocked(e.detail)):
            raise Skip(str(e)) from None
        raise Fail(str(e)) from None
    if found.get("size") and info.get("size") and found["size"] != info["size"]:
        raise Fail(f"the download is {info['size']} bytes, the index says {found['size']}")
    return f"{found.get('version') or '?'} {found['url']}"


def _github_blocked(detail: str) -> bool:
    """A GitHub answer that says nothing about the project: rate limited, or a 403 from a proxy or the API."""
    return "github" in detail and ("rate_limited" in detail or "HTTP 403" in detail or "HTTP 429" in detail
                                   or "offline" in detail)


def _github_opener(request, timeout=TIMEOUT):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token and request.full_url.startswith("https://api.github.com/"):
        request.add_header("Authorization", f"Bearer {token}")
    return urllib.request.urlopen(request, timeout=timeout)


def check_wine(program: dict, latest=None) -> str:
    latest = latest or (lambda repo: gh.latest(repo, opener=_github_opener, timeout=TIMEOUT))
    try:
        release = latest(program["repo"])
        asset = gh.pick(release, program["repo"], program["bestand"], 300 * 1024 * 1024, extensions=(".exe", ".msi"))
    except gh.ReleaseError as e:
        if e.code in ("offline", "rate_limited") or (e.code == "bad_answer" and "HTTP 403" in e.detail):
            raise Skip(f"github {program['repo']}: {e}") from None
        raise Fail(f"github {program['repo']}: {e}") from None
    return f"{release.get('tag_name')} {asset['name']}"


# ============================================================================================== main ===

def run(only: str | None = None, quiet: bool = False, out=print) -> dict[str, int]:
    counts = {"OK": 0, "FAIL": 0, "SKIP": 0}

    def report(kind: str, what: str, detail: str) -> None:
        counts[kind] += 1
        if kind != "OK" or not quiet:
            out(f"{kind:<5} {what}: {detail}")

    def attempt(what: str, fn, *args) -> None:
        try:
            report("OK", what, fn(*args))
        except Fail as e:
            report("FAIL", what, str(e))
        except Skip as e:
            report("SKIP", what, str(e))

    if not online():
        report("SKIP", "all sources", "no network (flathub.org does not resolve)")
        return counts

    if only in (None, "flathub"):
        try:
            eol = get_json(f"{FLATHUB}/eol/message")
        except (Fail, Skip) as e:
            report("SKIP", "Flathub", f"the end-of-life list did not load: {e}")
            eol = None
        if eol is not None:
            ids = flathub_ids()
            with concurrent.futures.ThreadPoolExecutor(8) as pool:
                results = {i: pool.submit(_safe, check_flathub, i, eol) for i in sorted(ids)}
            for app_id, fut in results.items():
                kind, detail = fut.result()
                report(kind, f"flathub {app_id} ({', '.join(ids[app_id])})", detail)

    if only in (None, "direct"):
        # The vendor keys as the image has them (ChatGPT's key is only in the repository), the user part in a
        # temporary folder, so a key fetched from key_url is checked the same way and nothing is kept.
        with tempfile.TemporaryDirectory(prefix="bugos-sources-") as tmp:
            old = {k: os.environ.get(k) for k in ("XDG_DATA_HOME", "BUGOS_DIRECT_KEYS")}
            os.environ["XDG_DATA_HOME"] = tmp
            os.environ["BUGOS_DIRECT_KEYS"] = str(DATA / "keys")
            try:
                for app in direct_entries():
                    if direct.fallback_only(app):
                        report("OK", f"direct {app['id']}", "download page only (no resolver)")
                        continue
                    attempt(f"direct {app['id']} ({app['direct']['resolver']['type']})", check_direct, app)
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    if only in (None, "wine"):
        for program in wine_entries():
            attempt(f"wine {program.get('sleutel')} ({program.get('repo')})", check_wine, program)
    return counts


def _safe(fn, *args) -> tuple[str, str]:
    try:
        return "OK", fn(*args)
    except Fail as e:
        return "FAIL", str(e)
    except Skip as e:
        return "SKIP", str(e)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description="Check that every Store install source still resolves.")
    p.add_argument("--only", choices=("flathub", "direct", "wine"))
    p.add_argument("--quiet", action="store_true", help="print only FAIL and SKIP lines")
    a = p.parse_args(argv)
    counts = run(a.only, a.quiet)
    print(f"\n{counts['OK']} OK, {counts['FAIL']} FAIL, {counts['SKIP']} SKIP")
    if counts["FAIL"]:
        print("A Store source is broken: fix store.json / windows-apps.json before the release.")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
