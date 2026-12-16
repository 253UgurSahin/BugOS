"""GitHub releases: the newest release of a project and one checked asset from it. No Qt, no BugOS imports.

Shared by bugos_wine_apps (Windows programs that run with Wine, Store > Windows programs) and bugos_store_direct
(the 'github' resolver of direct apps such as r2modman). Both need the same three things:

  latest(repo)                 one anonymous request to api.github.com/repos/<repo>/releases/latest. GitHub never
                               returns a draft or a prerelease there; one that says so anyway is refused.
  pick(release, repo, pattern) exactly one uploaded asset whose name matches the pattern, downloaded from that
                               project's own release URL (https://github.com/<repo>/releases/download/...), with a
                               size and the sha256 from GitHub's 'digest' field. None or several matches: refused,
                               rather than the wrong file (an arm64 build, a .sig, a .blockmap).
  sha256_of(digest)            the hex sha256 from 'sha256:<64 hex>'; None for no digest or another algorithm.

Errors are ReleaseError with a code: 'offline' (no connection, a timeout, a dropped connection), 'rate_limited'
(.minutes until GitHub allows anonymous requests again), 'not_found' (404), 'bad_answer' (another HTTP error, not
JSON, too big, a draft or prerelease), 'no_asset' (no single matching, well-formed asset), 'no_digest' (the asset
has no sha256 digest: nothing is installed that cannot be checked).

Privacy: the User-Agent is 'BugOS' for everyone, no account, no token. Anonymous requests are limited to 60 per hour
per connection; one install or one update check is one request (the download itself does not count).

The request goes through the `opener` the caller passes (urllib's urlopen by default). bugos_store_direct passes
its https-only opener; tools/test_store_windows.py replaces bugos_wine_apps.urlopen, which that module passes here.
"""

from __future__ import annotations

import http.client
import json
import math
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = "https://api.github.com/repos/{repo}/releases/latest"
WEB = "https://github.com"   # where a project's release assets live: <WEB>/<repo>/releases/download/<tag>/<name>
HEADERS = {"User-Agent": "BugOS", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
TIMEOUT = 30
MAX_ANSWER = 4 * 1024 * 1024   # a release description (JSON) is never this big (Notepad++: 45 kB)
REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")


class ReleaseError(Exception):
    """code: see the module docstring. minutes: only for 'rate_limited'. detail: for the journal, never the UI."""

    def __init__(self, code: str, detail: str = "", minutes: int = 0):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.minutes = minutes


def valid_repo(repo) -> bool:
    """'owner/name' as GitHub allows it, without '.' or '..' as a part (it becomes part of a URL path)."""
    return isinstance(repo, str) and bool(REPO.match(repo)) and not any(p in (".", "..") for p in repo.split("/"))


def sha256_of(digest) -> str | None:
    """The sha256 from GitHub's 'digest' field ('sha256:<64 hex>') in lower case. None when there is no digest
    (assets uploaded before mid 2025 have none), another algorithm (sha512) or something unreadable."""
    if isinstance(digest, str):
        kind, _, value = digest.strip().partition(":")
        if kind.lower() == "sha256" and re.fullmatch(r"[0-9a-fA-F]{64}", value):
            return value.lower()
    return None


def retry_minutes(headers) -> int:
    """How long to wait after 'too many requests', in minutes (1 to 60): X-RateLimit-Reset (the moment it is allowed
    again) or Retry-After (seconds); without either, an hour (GitHub counts per hour)."""
    now = time.time()
    try:
        reset = float(headers.get("X-RateLimit-Reset") or 0)
    except (TypeError, ValueError):
        reset = 0.0
    if reset > now:
        return max(1, min(60, math.ceil((reset - now) / 60)))
    try:
        wait = float(headers.get("Retry-After") or 0)
    except (TypeError, ValueError):
        wait = 0.0
    if wait > 0:
        return max(1, min(60, math.ceil(wait / 60)))
    return 60


def error_of(e: HTTPError) -> ReleaseError:
    """An HTTP error answer as a ReleaseError. A 403 is only 'rate_limited' when GitHub says so
    (X-RateLimit-Remaining 0, or Retry-After); another 403 is a bad answer."""
    headers = e.headers if e.headers is not None else {}
    try:
        e.close()
    except Exception:  # noqa: BLE001  (nothing to do about it, and it does not matter)
        pass
    if e.code == 429 or (e.code == 403 and (str(headers.get("X-RateLimit-Remaining", "")).strip() == "0"
                                            or headers.get("Retry-After"))):
        minutes = retry_minutes(headers)
        return ReleaseError("rate_limited", f"HTTP {e.code}, retry in {minutes} min", minutes)
    if e.code == 404:
        return ReleaseError("not_found", "HTTP 404")
    return ReleaseError("bad_answer", f"HTTP {e.code}")


def latest(repo: str, opener=None, timeout: float = TIMEOUT) -> dict:
    """The newest release of a project (the JSON object of the GitHub API). Raises ReleaseError."""
    if not valid_repo(repo):
        raise ReleaseError("not_found", f"not a repository: {repo!r}")
    request = Request(API.format(repo=repo), headers=dict(HEADERS))
    try:
        with (opener or urlopen)(request, timeout=timeout) as answer:
            raw = answer.read(MAX_ANSWER + 1)
    except HTTPError as e:   # (first: an HTTPError is also a URLError)
        raise error_of(e) from None
    except (OSError, http.client.HTTPException) as e:
        # URLError (no DNS, no connection, a certificate that does not match, such as a hotel captive portal), a
        # timeout or a connection that drops halfway.
        raise ReleaseError("offline", f"{type(e).__name__}: {getattr(e, 'reason', e)}") from None
    if len(raw) > MAX_ANSWER:
        raise ReleaseError("bad_answer", "the answer is too big")
    try:
        release = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ReleaseError("bad_answer", "the answer is not JSON") from None
    if not isinstance(release, dict):
        raise ReleaseError("bad_answer", "the answer is not a release")
    # 'latest' never gives a draft or a prerelease; if it says so anyway, do not use it.
    if release.get("draft") or release.get("prerelease"):
        raise ReleaseError("bad_answer", "draft or prerelease")
    return release


def pick(release: dict, repo: str, pattern: str, max_size: int | None = None,
         extensions: tuple[str, ...] | None = None) -> dict:
    """Exactly one asset of this release whose name matches `pattern` (re.search; anchor it with ^ and $) and, when
    given, ends in one of `extensions` (lower case, '.exe'). Returns {'name', 'url', 'size', 'sha256'}. Raises
    ReleaseError('no_asset') or ReleaseError('no_digest')."""
    try:
        rx = re.compile(pattern)
    except (TypeError, re.error):
        raise ReleaseError("no_asset", f"not a pattern: {pattern!r}") from None
    assets = release.get("assets") if isinstance(release.get("assets"), list) else []
    hits = [a for a in assets if isinstance(a, dict) and isinstance(a.get("name"), str) and rx.search(a["name"])
            and a.get("state", "uploaded") == "uploaded"]
    if not hits:
        raise ReleaseError("no_asset", f"no asset matches {pattern} ({len(assets)} assets)")
    if len(hits) > 1:
        raise ReleaseError("no_asset", f"{len(hits)} assets match {pattern} ({len(assets)} assets)")
    asset = hits[0]
    if extensions is not None and not asset["name"].lower().endswith(tuple(extensions)):
        raise ReleaseError("no_asset", f"{asset['name']}: not {'/'.join(extensions)}")
    url = asset.get("browser_download_url")
    begin = f"{WEB}/{repo}/releases/download/"
    if not isinstance(url, str) or not url.startswith(begin) or any(c.isspace() for c in url) or "/../" in url:
        raise ReleaseError("no_asset", f"download URL outside {begin}: {url!r}")
    size = asset.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0 or (max_size is not None and size > max_size):
        raise ReleaseError("no_asset", f"bad size {size!r}")
    sha = sha256_of(asset.get("digest"))
    if sha is None:
        raise ReleaseError("no_digest", f"{asset['name']}: digest {asset.get('digest')!r}")
    return {"name": asset["name"], "url": url, "size": size, "sha256": sha}


def version_of(release: dict) -> str | None:
    """The version from tag_name ('v3.2.22' -> '3.2.22'), for display and update checks; None when there is none."""
    tag = release.get("tag_name")
    if not isinstance(tag, str):
        return None
    v = tag.strip()
    if len(v) > 1 and v[0] in "vV" and v[1].isdigit():
        v = v[1:]
    v = re.sub(r"[^0-9A-Za-z._+~-]+", "_", v)[:80]
    return v or None
