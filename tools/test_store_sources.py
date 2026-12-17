#!/usr/bin/env python3
"""Offline test of the Store's install sources and of the release check that resolves them (check_store_sources.py).

What we check, without internet:
  - every catalogue that leads to an install is read: store.json (Flathub and direct entries), windows-apps.json
    (alternatives and Windows programs), overstap-apps.json (BugOS Switch) and alternatives.txt; every Flathub id is
    a real app id; every direct entry is valid (bugos_store_direct.problems) and its vendor key is either in the
    image or has a key_url; every Windows program has a GitHub project and an anchored installer pattern;
  - the release check classifies answers honestly: gone, end-of-life, no x86_64 build, a bad signature or no
    matching asset is FAIL; no connection, a timeout or GitHub's rate limit is SKIP; without any network the whole
    check is one SKIP line and exit 0, so it never blocks an offline build.

The real check (needs internet):  python3 tools/check_store_sources.py
Usage:  python3 tools/test_store_sources.py
"""

from __future__ import annotations

import io
import json
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.dont_write_bytecode = True

import check_store_sources as cs  # noqa: E402

direct = cs.direct
gh = cs.gh
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


def outcome(fn, *args) -> str:
    try:
        fn(*args)
        return "OK"
    except cs.Fail:
        return "FAIL"
    except cs.Skip:
        return "SKIP"


# ============================================================================ 1. the list of sources ===
store = cs._json("store.json")
ids = cs.flathub_ids()
_store_flathub = {a["id"] for a in store["apps"] if not (direct.is_direct(a) or direct.is_builtin(a))}
_alts = {a["id"] for a in cs._json("windows-apps.json")["alternatieven"]}
_switch = {a["id"] for a in cs._json("overstap-apps.json")["apps"] if a.get("soort") == "winkel" and a.get("id")}
check(_store_flathub <= set(ids) and _alts <= set(ids) and _switch <= set(ids),
      f"sources: every Flathub app of store.json, windows-apps.json and overstap-apps.json is checked ({len(ids)} ids)")
check(all("alternatives.txt" in w for i, w in ids.items() if i == "com.valvesoftware.Steam"),
      "sources: alternatives.txt is read too (Steam is named there)")
_bad_ids = sorted(i for i in ids if not direct.APP_ID.match(i))
check(not _bad_ids, f"sources: every Flathub id is a real app id ({_bad_ids})")
_direct = cs.direct_entries()
check({a["id"] for a in _direct} == {a["id"] for a in store["apps"] if direct.is_direct(a)} and len(_direct) >= 6,
      f"sources: every direct entry is checked ({[a['id'] for a in _direct]})")
check(not (set(ids) & {a["id"] for a in _direct}), "sources: a direct app is never also looked up on Flathub")
_problems = {a["id"]: direct.problems(a) for a in _direct if direct.problems(a)}
check(not _problems, f"direct: every entry is valid ({_problems})")
_keyless = []
for a in _direct:
    r = a["direct"]["resolver"]
    if r["type"] in ("apt", "rpmmd") and not (cs.DATA / "keys" / r["key"]).is_file() and not r.get("key_url"):
        _keyless.append(a["id"])
check(not _keyless, f"direct: every signed repository has its key in the image or a key_url ({_keyless})")
_wine = cs.wine_entries()
_wine_bad = [p.get("sleutel") for p in _wine
             if not gh.valid_repo(p.get("repo")) or not direct._anchored_pattern(p.get("bestand"))
             or not re.search(r"\\\.(exe|msi)\$$", p.get("bestand", ""))]
check(_wine and not _wine_bad,
      f"wine: every Windows program has a GitHub project and an anchored .exe/.msi pattern ({_wine_bad})")

# ============================================================================ 2. how answers count ===
_app = {"id": "org.example.App"}


def fake_fetch(answers: dict):
    def fetch(url: str):
        for key, value in answers.items():
            if url.endswith(key):
                if isinstance(value, Exception):
                    raise value
                return value
        raise cs.Fail(f"HTTP 404 for {url}")
    return fetch


_good = {"/appstream/org.example.App": {"id": "org.example.App", "name": "App"},
         "/summary/org.example.App": {"arches": ["x86_64", "aarch64"]}}
check(outcome(cs.check_flathub, "org.example.App", {}, fake_fetch(_good)) == "OK", "flathub: an app with x86_64 is OK")
check(outcome(cs.check_flathub, "org.example.App", {"org.example.App": "gone"}, fake_fetch(_good)) == "FAIL",
      "flathub: an end-of-life app FAILs")
check(outcome(cs.check_flathub, "org.example.App", {}, fake_fetch({})) == "FAIL", "flathub: an unknown id (404) FAILs")
check(outcome(cs.check_flathub, "org.example.App", {},
              fake_fetch({**_good, "/summary/org.example.App": {"arches": ["aarch64"]}})) == "FAIL",
      "flathub: an app without an x86_64 build FAILs")
check(outcome(cs.check_flathub, "org.example.App", {},
              fake_fetch({"/appstream/org.example.App": cs.Skip("timeout")})) == "SKIP",
      "flathub: no answer (timeout) is SKIP, not FAIL")


def raiser(exc):
    def fn(*_a, **_k):
        raise exc
    return fn


_ok_head = lambda url: {"url": url, "size": 10}   # noqa: E731
_found = lambda app: {"url": "https://example.invalid/a.deb", "version": "1", "size": 10}   # noqa: E731
check(outcome(cs.check_direct, _app, _found, _ok_head) == "OK", "direct: resolved and the download answers: OK")
check(outcome(cs.check_direct, _app, _found, lambda url: {"url": url, "size": 11}) == "FAIL",
      "direct: a download of another size than the index says FAILs")
check(outcome(cs.check_direct, _app, raiser(direct.DirectError("signature", "bad")), _ok_head) == "FAIL",
      "direct: a bad repository signature FAILs")
check(outcome(cs.check_direct, _app, raiser(direct.DirectError("unresolved", "HTTP 404 for x/InRelease")),
              _ok_head) == "FAIL", "direct: a repository that moved (404) FAILs")
check(outcome(cs.check_direct, _app, raiser(direct.DirectError("network", "no route")), _ok_head) == "SKIP",
      "direct: no connection is SKIP")
check(outcome(cs.check_direct, _app, raiser(direct.DirectError(
    "unresolved", "github a/b: rate_limited: HTTP 403, retry in 5 min")), _ok_head) == "SKIP",
      "direct: GitHub's rate limit is SKIP")
check(outcome(cs.check_direct, _app, raiser(direct.DirectError("unresolved", "github a/b: no_asset: none")),
              _ok_head) == "FAIL", "direct: a GitHub release without the expected asset FAILs")

_prog = {"sleutel": "x", "repo": "a/b", "bestand": r"^x-[0-9.]+\.exe$"}
_asset = {"name": "x-1.0.exe", "size": 5, "digest": "sha256:" + "a" * 64,
          "browser_download_url": "https://github.com/a/b/releases/download/v1.0/x-1.0.exe"}
check(outcome(cs.check_wine, _prog, lambda repo: {"tag_name": "v1.0", "assets": [_asset]}) == "OK",
      "wine: one matching installer with a digest is OK")
check(outcome(cs.check_wine, _prog, lambda repo: {"tag_name": "v1.0", "assets": [{**_asset, "digest": None}]})
      == "FAIL", "wine: an installer without a sha256 digest FAILs (the Store would refuse it)")
check(outcome(cs.check_wine, _prog, lambda repo: {"tag_name": "v1.0", "assets": []}) == "FAIL",
      "wine: no matching installer FAILs")
check(outcome(cs.check_wine, _prog, raiser(gh.ReleaseError("rate_limited", "HTTP 403", 5))) == "SKIP",
      "wine: GitHub's rate limit is SKIP")

# ============================================================================ 3. without network ===
_online = cs.online
cs.online = lambda: False
_buf = io.StringIO()
with redirect_stdout(_buf):
    _code = cs.main([])
cs.online = _online
check(_code == 0 and "SKIP" in _buf.getvalue() and "FAIL" not in _buf.getvalue().replace("0 FAIL", ""),
      "offline: the release check says SKIP and exits 0 (an offline build is never blocked)")
check("check_store_sources.py" in (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8"),
      "CI: build.yml runs the release check (a warning when a source broke)")

print()
print("All good." if not failures else f"{failures} check(s) failed.")
sys.exit(1 if failures else 0)
