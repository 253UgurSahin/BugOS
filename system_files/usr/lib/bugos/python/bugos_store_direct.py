"""BugOS Store: "direct" apps, desktop apps that are not on Flathub and come straight from their maker. No Qt here.

Some apps people ask for are not on Flathub: Claude Desktop, ChatGPT, the Technic Launcher, CurseForge, r2modman. The
Store offers them as ordinary entries (Install, Open, Remove, Update, in the download queue). This module is the part
without a window, so it can be tested: the Store (bugos-store) runs it as a separate program, `bugos-store-direct`,
and reads its progress lines; the daily update timer runs `bugos-store-direct update-all`.

A catalogue entry (store.json) with a `direct` block:

    "direct": {
        "vendor": "Anthropic",                  who makes it ('Downloaded from <vendor> (not from Flathub)')
        "page": "https://claude.com/download",  the vendor's download page (the fallback, see below)
        "format": "deb",                        jar | appimage | deb | rpm
        "resolver": {"type": "apt", ...},       how to find the newest download (see resolve())
        "wmclass": "Claude",                    optional: StartupWMClass when we know it
        "exec": "usr/lib/x/x",                  optional (deb/rpm): the program inside the package
        "icon": "bugos-direct-technic"          the BugOS icon when the package has none of its own
    }

Resolver types: apt, rpmmd (a signed repository), json (an API answer that names the download), url (a fixed
'latest' address), github ({"repo": "owner/name", "asset": "^name-[0-9.]+\\.AppImage$"}: the newest release on
GitHub, bugos_github_release), none (only the download page).

and a `builtin` block for something that is part of BugOS itself and only shown in the Store (Java):
    "builtin": {"command": "java", "icon": "bugos-direct-java"}

Installing, per user and without root:
  ~/.local/share/bugos/direct/<id>/             everything of the app (state.json, app/ or root/, icon.*)
  ~/.local/share/applications/bugos-direct-<id>.desktop
                                                Name, Icon, Exec, StartupWMClass (when known), X-BugOS-Direct=<id>
Removing deletes exactly those two things. Your own files of the app (~/.config/Claude, ~/.technic) stay, as with
a Flatpak removed without 'also delete its files'.

Every install is built in a staging folder next to the final one and moved in as a whole at the end, so a cancelled
or failed install leaves the old version (or nothing) as it was.

Integrity: only https (also after a redirect). An apt repository is checked like apt does: InRelease (or Release
with its detached Release.gpg when there is no InRelease) must carry a valid signature (gpgv) of the vendor key pinned
by fingerprint in the catalogue; the Packages index must match its SHA256 in that Release text; the .deb must match its SHA256 in Packages. An rpm-md repository the same way (repomd.xml.asc,
primary checksum, package checksum). A GitHub release asset must match the sha256 GitHub publishes for it (its
'digest'); an asset without one is not installed. For a plain URL or a JSON API there is nothing to compare with but
https.

Vendor keys: /usr/share/bugos/keys/<file> is put in the image at build time (build_files/build.sh calls
fetch_vendor_keys(), which checks the fingerprint in Python and again with gpg). Is it not there (a build without
internet), then the first install downloads it to ~/.local/share/bugos/direct/keys/ with the same fingerprint check.
A key with another fingerprint is never used.

Java versions per user (Eclipse Temurin from Adoptium, next to the built-in Java): see "Java versions" below.

Fail soft: a source that cannot be resolved (moved, changed, not filled in yet) raises DirectError('unresolved');
the Store then shows the entry with 'Open the download page' and a short explanation, never a fake install.
"""

from __future__ import annotations

import base64
import bz2
import contextlib
import email.utils
import fcntl
import gzip
import hashlib
import http.client
import io
import json
import lzma
import os
import re
import shlex
import shutil
import signal
import ssl
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path, PurePosixPath

import bugos_github_release as gh
from bugos_desktop import forget_startup

CATALOG = Path("/usr/share/bugos/store.json")
KEYS = Path("/usr/share/bugos/keys")   # vendor keys in the image (build_files/build.sh)
DESKTOP_PREFIX = "bugos-direct-"
DESKTOP_KEY = "X-BugOS-Direct"
FORMATS = ("jar", "appimage", "deb", "rpm")
RESOLVERS = ("apt", "rpmmd", "json", "url", "github", "none")
# The same rule as bugos_apps.APP_ID (not imported: that module needs Qt). The id is also a folder name.
APP_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")
USER_AGENT = "BugOS-Store/1.0"
TIMEOUT = 30
MAX_DOWNLOAD = 2 * 1024 ** 3          # an app bigger than 2 GB is not what we expect
MAX_INDEX = 128 * 1024 * 1024         # a Packages or primary.xml index (unpacked)
MAX_SMALL = 4 * 1024 * 1024           # InRelease, repomd.xml, a JSON answer, a key
BLOCK = 256 * 1024
# The catalogue category -> a freedesktop main category, for a .desktop file when the package has none.
CATEGORIES = {"gamen": "Game;", "ai": "Utility;", "programmeren": "Development;", "kantoor": "Office;",
              "internet": "Network;", "praten": "Network;InstantMessaging;", "foto": "Graphics;",
              "muziek": "AudioVideo;", "leren": "Education;", "handig": "Utility;"}


class DirectError(Exception):
    """code: 'unresolved' (the source cannot be found or read: show the download page), 'network' (no connection),
    'checksum', 'signature', 'space', 'format' (the download is not what we expect), 'cancelled', 'invalid' (a bad
    id or catalogue entry), 'busy' (another install of direct apps runs), 'open' (the app runs now, see is_open)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# ============================================================================================ places ===

def data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "bugos" / "direct"


def applications_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"


def keys_dirs() -> list[Path]:
    """Where vendor keys are looked for: the image first, then the ones fetched on first use."""
    return [Path(os.environ.get("BUGOS_DIRECT_KEYS") or KEYS), data_dir() / "keys"]


def _check_id(app_id: str) -> str:
    if not isinstance(app_id, str) or not APP_ID.match(app_id):
        raise DirectError("invalid", f"not an app id: {app_id!r}")
    return app_id


def app_dir(app_id: str) -> Path:
    return data_dir() / _check_id(app_id)


def desktop_path(app_id: str) -> Path:
    return applications_dir() / f"{DESKTOP_PREFIX}{_check_id(app_id)}.desktop"


# =========================================================================================== catalogue ===

def load_catalog(path: Path | None = None) -> dict:
    """store.json (or BUGOS_STORE_CATALOG, for tests)."""
    pad = path or Path(os.environ.get("BUGOS_STORE_CATALOG") or CATALOG)
    return json.loads(pad.read_text(encoding="utf-8"))


def is_direct(app: dict) -> bool:
    return isinstance(app, dict) and isinstance(app.get("direct"), dict)


def is_builtin(app: dict) -> bool:
    return isinstance(app, dict) and isinstance(app.get("builtin"), dict)


def _https(url) -> bool:
    return isinstance(url, str) and url.startswith("https://") and not any(c.isspace() for c in url) \
        and bool(urllib.parse.urlsplit(url).hostname)


def problems(app: dict) -> list[str]:
    """What is wrong with a catalogue entry with a `direct` or `builtin` block ([] = fine). The Store treats an entry
    with problems as fallback-only; tools/test_store_direct.py checks the real catalogue has none."""
    uit: list[str] = []
    if not APP_ID.match(str(app.get("id", ""))):
        uit.append("id")
    if is_builtin(app):
        b = app["builtin"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", str(b.get("command", ""))):
            uit.append("builtin.command")
        if not re.fullmatch(r"[a-z0-9-]+", str(b.get("icon", "x"))):
            uit.append("builtin.icon")
        return uit
    if not is_direct(app):
        return ["no direct block"]
    d = app["direct"]
    if not str(d.get("vendor", "")).strip():
        uit.append("vendor")
    if not _https(d.get("page")):
        uit.append("page (https)")
    if d.get("format") not in FORMATS:
        uit.append("format")
    if "icon" in d and not re.fullmatch(r"[a-z0-9-]+", str(d["icon"])):
        uit.append("icon")
    if "wmclass" in d and not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", str(d["wmclass"])):
        uit.append("wmclass")
    if "exec" in d and (not isinstance(d["exec"], str) or _safe_rel(d["exec"]) is None):
        uit.append("exec")
    r = d.get("resolver")
    if not isinstance(r, dict) or r.get("type") not in RESOLVERS:
        return uit + ["resolver.type"]
    soort = r["type"]
    if soort == "apt":
        if not _https(r.get("repo")):
            uit.append("resolver.repo")
        for k in ("suite", "component", "package"):
            if not re.fullmatch(r"[A-Za-z0-9._+-]+", str(r.get(k, ""))):
                uit.append(f"resolver.{k}")
    if soort == "rpmmd":
        if not _https(r.get("repo")):
            uit.append("resolver.repo")
        if not re.fullmatch(r"[A-Za-z0-9._+-]+", str(r.get("package", ""))):
            uit.append("resolver.package")
    if soort in ("apt", "rpmmd"):
        if not re.fullmatch(r"[0-9A-F]{40}|[0-9A-F]{64}", str(r.get("fingerprint", ""))):
            uit.append("resolver.fingerprint (40 or 64 hex, capitals, no spaces)")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*\.(asc|gpg)", str(r.get("key", ""))):
            uit.append("resolver.key")
        if "key_url" in r and not _https(r["key_url"]):
            uit.append("resolver.key_url")
    if soort in ("json", "url") and not _https(r.get("url")):
        uit.append("resolver.url")
    if soort == "github":
        if not gh.valid_repo(r.get("repo")):
            uit.append("resolver.repo (owner/name)")
        if not _anchored_pattern(r.get("asset")):
            uit.append("resolver.asset (a pattern from ^ to $)")
    return uit


def _anchored_pattern(x) -> bool:
    """A GitHub asset pattern: anchored at both ends (so 'x.AppImage' never also matches 'x.AppImage.zsync'), and
    one Python can compile."""
    if not isinstance(x, str) or not 2 < len(x) <= 200 or not x.startswith("^") or not x.endswith("$"):
        return False
    try:
        re.compile(x)
    except re.error:
        return False
    return True


def direct_apps(catalog: dict) -> list[dict]:
    return [a for a in catalog.get("apps", []) if is_direct(a)]


def find_app(catalog: dict, app_id: str) -> dict | None:
    return next((a for a in catalog.get("apps", []) if a.get("id") == app_id and (is_direct(a) or is_builtin(a))),
                None)


def fallback_only(app: dict) -> bool:
    """True when the Store can only point to the download page: no resolver yet, or a broken entry."""
    return not is_direct(app) or app["direct"].get("resolver", {}).get("type") == "none" or bool(problems(app))


def builtin_present(app: dict) -> bool:
    """Is the program of a built-in entry (Java) really on this computer?"""
    cmd = app.get("builtin", {}).get("command", "")
    return bool(cmd) and shutil.which(cmd) is not None


# =============================================================================================== https ===

class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but never to plain http (or anything else)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _https(newurl):
            raise DirectError("unresolved", f"refused a redirect to {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener():
    # A new default context every time: it reads the system's certificates (and SSL_CERT_FILE, which the test uses).
    return urllib.request.build_opener(_HttpsOnly(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))


def _open(url: str, method: str = "GET", headers: dict | None = None, timeout: int = TIMEOUT):
    if not _https(url):
        raise DirectError("unresolved", f"not an https address: {url}")
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        return _opener().open(req, timeout=timeout)
    except DirectError:
        raise
    except urllib.error.HTTPError as e:
        # The server answered: the address is wrong, gone or refused. Not 'are you online?' but 'cannot be found'.
        raise DirectError("unresolved", f"HTTP {e.code} for {url}") from None
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
        raise DirectError("network", f"{url}: {getattr(e, 'reason', e)}") from None


def _check_whole(answer, got: int, url: str) -> None:
    """Did all of it come? Reading gives no error when a connection ends before the size the server announced."""
    size = answer.headers.get("Content-Length") or ""
    if size.isdigit() and got < int(size):
        raise DirectError("network", f"{url}: the connection ended after {got} of {size} bytes")


def fetch(url: str, limit: int = MAX_SMALL) -> bytes:
    """A small file (an index, a key, a JSON answer) in memory, at most `limit` bytes."""
    with _open(url) as r:
        try:
            data = r.read(limit + 1)
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise DirectError("network", f"{url}: {e}") from None
        if len(data) > limit:
            raise DirectError("format", f"{url} is bigger than {limit} bytes")
        _check_whole(r, len(data), url)
    return data


def head(url: str) -> dict:
    """What the server says about a download without downloading it: the address after redirects, ETag,
    Last-Modified and the size. Some servers refuse HEAD: then a GET of the first byte."""
    try:
        r = _open(url, method="HEAD")
    except DirectError as e:
        if e.code != "unresolved" or "HTTP" not in e.detail:
            raise
        r = _open(url, headers={"Range": "bytes=0-0"})
    with r:
        h = r.headers
        return {"url": r.geturl(), "etag": (h.get("ETag") or "").strip(), "modified": (h.get("Last-Modified") or "").strip(),
                "size": int(h["Content-Length"]) if (h.get("Content-Length") or "").isdigit() and r.status == 200 else None}


def download(url: str, dest: Path, progress=None, limit: int = MAX_DOWNLOAD, sha256: str | None = None,
             size: int | None = None) -> str:
    """Download to dest, with progress(done, total). Checks the size and SHA256 when they are known. Returns the
    SHA256 (hex) of what was downloaded."""
    digest = hashlib.sha256()
    done = 0
    with _open(url, timeout=60) as r:
        total = size or (int(r.headers["Content-Length"]) if (r.headers.get("Content-Length") or "").isdigit() else 0)
        if total > limit:
            raise DirectError("format", f"{url} is too big ({total} bytes)")
        try:
            with open(dest, "wb") as f:
                while True:
                    blok = r.read(BLOCK)
                    if not blok:
                        break
                    done += len(blok)
                    if done > limit:
                        raise DirectError("format", f"{url} is too big")
                    digest.update(blok)
                    f.write(blok)
                    if progress is not None:
                        progress(done, total)
        except (OSError, http.client.HTTPException) as e:
            if getattr(e, "errno", None) == 28:
                raise DirectError("space", str(e)) from None
            raise DirectError("network", f"{url}: {e}") from None
        _check_whole(r, done, url)
    if size is not None and done != size:
        raise DirectError("checksum", f"{url}: {done} bytes, expected {size}")
    hexa = digest.hexdigest()
    if sha256 and hexa != sha256.lower():
        raise DirectError("checksum", f"{url}: SHA256 {hexa}, expected {sha256}")
    return hexa


# ============================================================================================ versions ===

def _dpkg_order(c: str) -> int:
    if not c or c.isdigit():
        return 0
    if c.isalpha():
        return ord(c)
    if c == "~":
        return -1
    return ord(c) + 256


def _dpkg_part(a: str, b: str) -> int:
    i = j = 0
    while i < len(a) or j < len(b):
        while (i < len(a) and not a[i].isdigit()) or (j < len(b) and not b[j].isdigit()):
            ac = _dpkg_order(a[i] if i < len(a) else "")
            bc = _dpkg_order(b[j] if j < len(b) else "")
            if ac != bc:
                return ac - bc
            i += 1
            j += 1
        while i < len(a) and a[i] == "0":
            i += 1
        while j < len(b) and b[j] == "0":
            j += 1
        first = 0
        while i < len(a) and j < len(b) and a[i].isdigit() and b[j].isdigit():
            if not first:
                first = ord(a[i]) - ord(b[j])
            i += 1
            j += 1
        if i < len(a) and a[i].isdigit():
            return 1
        if j < len(b) and b[j].isdigit():
            return -1
        if first:
            return first
    return 0


def _dpkg_split(v: str) -> tuple[int, str, str]:
    epoch = 0
    if ":" in v and v.split(":", 1)[0].isdigit():
        e, v = v.split(":", 1)
        epoch = int(e)
    up, _, rev = v.rpartition("-") if "-" in v else (v, "", "")
    return epoch, up, rev


def dpkg_compare(a: str, b: str) -> int:
    """Compare two Debian versions like dpkg: <0, 0 or >0 (with epochs, revisions and '~' before everything)."""
    ea, ua, ra = _dpkg_split(a)
    eb, ub, rb = _dpkg_split(b)
    if ea != eb:
        return ea - eb
    return _dpkg_part(ua, ub) or _dpkg_part(ra, rb)


def rpm_vercmp(a: str, b: str) -> int:
    """rpmvercmp: compare two version (or release) strings like rpm does: digits as numbers, letters as text, a
    number beats letters, '~' sorts before everything (even the end), '^' after the end but before anything else."""
    if a == b:
        return 0
    i = j = 0
    while i < len(a) or j < len(b):
        while i < len(a) and not a[i].isalnum() and a[i] not in "~^":
            i += 1
        while j < len(b) and not b[j].isalnum() and b[j] not in "~^":
            j += 1
        ta, tb = (a[i] if i < len(a) else ""), (b[j] if j < len(b) else "")
        if ta == "~" or tb == "~":
            if ta != "~":
                return 1
            if tb != "~":
                return -1
            i += 1
            j += 1
            continue
        if ta == "^" or tb == "^":
            if not ta:
                return -1
            if not tb:
                return 1
            if ta != "^":
                return 1
            if tb != "^":
                return -1
            i += 1
            j += 1
            continue
        if not ta or not tb:
            break
        if ta.isdigit():
            if not tb.isdigit():
                return 1
            m, n = re.match(r"\d+", a[i:]).group(), re.match(r"\d+", b[j:]).group()
            x, y = int(m), int(n)
        else:
            if tb.isdigit():
                return -1
            m, n = re.match(r"[A-Za-z]+", a[i:]).group(), re.match(r"[A-Za-z]+", b[j:]).group()
            x, y = m, n
        i += len(m)
        j += len(n)
        if x != y:
            return 1 if x > y else -1
    if i >= len(a) and j >= len(b):
        return 0
    return 1 if i < len(a) else -1


def rpm_compare(a: tuple, b: tuple) -> int:
    """Compare (epoch, version, release) like rpm."""
    ea, va, ra = a
    eb, vb, rb = b
    if int(ea or 0) != int(eb or 0):
        return 1 if int(ea or 0) > int(eb or 0) else -1
    return rpm_vercmp(va, vb) or rpm_vercmp(ra or "", rb or "")


# ============================================================================================= OpenPGP ===

def dearmor(data: bytes) -> bytes:
    """An ASCII-armored OpenPGP block -> its binary packets. Binary input stays as it is."""
    if not data.lstrip().startswith(b"-----BEGIN PGP"):
        return data
    regels = data.decode("ascii", "replace").splitlines()
    try:
        begin = next(i for i, r in enumerate(regels) if r.startswith("-----BEGIN PGP"))
        einde = next(i for i, r in enumerate(regels) if r.startswith("-----END PGP") and i > begin)
    except StopIteration:
        raise DirectError("signature", "broken armor") from None
    lijf = regels[begin + 1:einde]
    if "" in [r.strip() for r in lijf]:   # armor headers (Version: ...) end at the first empty line
        lijf = lijf[[r.strip() for r in lijf].index("") + 1:]
    b64 = "".join(r.strip() for r in lijf if not r.startswith("="))
    try:
        return base64.b64decode(b64, validate=True)
    except ValueError:
        raise DirectError("signature", "broken armor") from None


def _packets(data: bytes):
    """(tag, body) of each OpenPGP packet."""
    i = 0
    while i < len(data):
        b = data[i]
        if not b & 0x80:
            raise DirectError("signature", "not an OpenPGP packet")
        if b & 0x40:   # new format
            tag = b & 0x3F
            o1 = data[i + 1]
            if o1 < 192:
                n, kop = o1, 2
            elif o1 < 224:
                n, kop = ((o1 - 192) << 8) + data[i + 2] + 192, 3
            elif o1 == 255:
                n, kop = struct.unpack(">I", data[i + 2:i + 6])[0], 6
            else:
                raise DirectError("signature", "partial packet lengths are not used in keys")
        else:
            tag = (b >> 2) & 0x0F
            soort = b & 3
            if soort == 3:
                raise DirectError("signature", "indeterminate packet length")
            breed = (1, 2, 4)[soort]
            n = int.from_bytes(data[i + 1:i + 1 + breed], "big")
            kop = 1 + breed
        lijf = data[i + kop:i + kop + n]
        if len(lijf) != n:
            raise DirectError("signature", "truncated packet")
        yield tag, data[i:i + kop + n], lijf
        i += kop + n


def key_fingerprint(key: bytes) -> str:
    """The fingerprint of the first primary key in a public key (armored or binary), in capitals without spaces.
    Version 4: SHA-1 over 0x99, a 2-byte length and the key packet; version 6 (RFC 9580): SHA-256 over 0x9B and a
    4-byte length."""
    for tag, _ruw, lijf in _packets(dearmor(key)):
        if tag != 6:
            continue
        if lijf[:1] == b"\x04":
            return hashlib.sha1(b"\x99" + len(lijf).to_bytes(2, "big") + lijf).hexdigest().upper()
        if lijf[:1] in (b"\x05", b"\x06"):
            voor = b"\x9a" if lijf[:1] == b"\x05" else b"\x9b"
            return hashlib.sha256(voor + len(lijf).to_bytes(4, "big") + lijf).hexdigest().upper()
        raise DirectError("signature", "unsupported key version")
    raise DirectError("signature", "no public key in the file")


def pinned_keyring(key: bytes, fingerprint: str) -> bytes:
    """Only the first key (with its subkeys, user ids and signatures), and only when its fingerprint is the pinned
    one. A file with extra keys never lets those sign for this vendor."""
    if key_fingerprint(key) != fingerprint.upper().replace(" ", ""):
        raise DirectError("signature", f"the key is not {fingerprint}")
    uit = b""
    gezien = False
    for tag, ruw, _lijf in _packets(dearmor(key)):
        if tag == 6:
            if gezien:
                break
            gezien = True
        if gezien:
            uit += ruw
    return uit


def _gpg_fingerprint(key: bytes) -> str | None:
    """The fingerprint according to gpg itself (None without gpg). A second opinion for the build."""
    if not shutil.which("gpg"):
        return None
    with tempfile.TemporaryDirectory(prefix="bugos-gpg-") as home:
        try:
            r = subprocess.run(["gpg", "--homedir", home, "--batch", "--with-colons", "--show-keys"], input=key,
                               capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
    for regel in r.stdout.decode(errors="replace").splitlines():
        if regel.startswith("fpr:"):
            return regel.split(":")[9].upper()
    return None


def vendor_key(resolver: dict, fetch_missing: bool = True) -> bytes:
    """The vendor key of a resolver as a keyring (binary, only the pinned key). From the image, else from the
    user's own copy, else downloaded from key_url (and kept). Always checked against the pinned fingerprint."""
    naam, vinger = resolver["key"], resolver["fingerprint"]
    for map_ in keys_dirs():
        pad = map_ / naam
        if pad.is_file():
            try:
                return pinned_keyring(pad.read_bytes(), vinger)
            except DirectError:
                continue   # a wrong or broken file: try the next place (and never use it)
    if not fetch_missing or not resolver.get("key_url"):
        raise DirectError("signature", f"vendor key {naam} is missing")
    ruw = fetch(resolver["key_url"], MAX_SMALL)
    ring = pinned_keyring(ruw, vinger)
    eigen = data_dir() / "keys"
    eigen.mkdir(parents=True, exist_ok=True)
    tijdelijk = eigen / f".{naam}.{os.getpid()}"
    tijdelijk.write_bytes(ruw)
    os.replace(tijdelijk, eigen / naam)
    return ring


def fetch_vendor_keys(catalog: dict, target: Path) -> list[str]:
    """For the image build: download every vendor key of the catalogue into target, but only when its fingerprint
    is the pinned one (checked here in Python, and again by gpg when it is there). Returns what was written."""
    gedaan = []
    target.mkdir(parents=True, exist_ok=True)
    for app in direct_apps(catalog):
        r = app["direct"].get("resolver", {})
        if r.get("type") not in ("apt", "rpmmd") or not r.get("key_url") or problems(app):
            continue
        try:
            ruw = fetch(r["key_url"], MAX_SMALL)
            pinned_keyring(ruw, r["fingerprint"])
        except DirectError as e:
            print(f"BugOS Store: vendor key of {app['id']} not taken: {e}", file=sys.stderr)
            continue
        gpg = _gpg_fingerprint(dearmor(ruw))
        if gpg is not None and gpg != r["fingerprint"]:
            print(f"BugOS Store: gpg says the key of {app['id']} is {gpg}, not {r['fingerprint']}", file=sys.stderr)
            continue
        (target / r["key"]).write_bytes(ruw)
        os.chmod(target / r["key"], 0o644)
        gedaan.append(r["key"])
    return gedaan


def gpgv_verify(keyring: bytes, signed: bytes, signature: bytes | None = None, fingerprint: str = "") -> bytes:
    """Check a signature with gpgv against this keyring only. Clear-signed (signature None): returns the signed
    text as gpgv gives it (never the text around it). Detached: returns `signed`. The signature must come from the
    pinned key (VALIDSIG names its primary key)."""
    gpgv = shutil.which("gpgv")
    if gpgv is None:
        raise DirectError("signature", "gpgv is not on this computer")
    with tempfile.TemporaryDirectory(prefix="bugos-gpgv-") as tmp:
        t = Path(tmp)
        (t / "ring.gpg").write_bytes(keyring)
        (t / "data").write_bytes(signed)
        opdracht = [gpgv, "--homedir", str(t), "--status-fd", "1", "--keyring", str(t / "ring.gpg")]
        if signature is None:
            opdracht += ["--output", str(t / "out"), str(t / "data")]
        else:
            (t / "data.sig").write_bytes(signature)
            opdracht += [str(t / "data.sig"), str(t / "data")]
        try:
            r = subprocess.run(opdracht, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            raise DirectError("signature", str(e)) from None
        status = r.stdout.decode(errors="replace").splitlines()
        geldig = [s.split() for s in status if s.startswith("[GNUPG:] VALIDSIG ")]
        vinger = fingerprint.upper().replace(" ", "")
        if r.returncode != 0 or not geldig or (vinger and not any(vinger in (g[2], g[-1]) for g in geldig)):
            raise DirectError("signature", "the signature is not valid: " + r.stderr.decode(errors="replace")[-300:])
        if signature is None:
            return (t / "out").read_bytes()
        return signed


# =========================================================================================== resolvers ===

def parse_deb822(text: str) -> list[dict[str, str]]:
    """Debian control data (InRelease, Packages): a list of stanzas, field -> value (continuation lines kept with
    newlines, as apt does)."""
    stanzas, huidig, laatste = [], {}, None
    for regel in text.splitlines():
        if not regel.strip():
            if huidig:
                stanzas.append(huidig)
            huidig, laatste = {}, None
            continue
        if regel[0] in " \t" and laatste is not None:
            huidig[laatste] += "\n" + regel.strip()
            continue
        if ":" in regel and not regel.startswith("#"):
            k, _, v = regel.partition(":")
            laatste = k.strip()
            huidig[laatste] = v.strip()
    if huidig:
        stanzas.append(huidig)
    return stanzas


def _hash_list(veld: str) -> dict[str, tuple[str, int]]:
    """The SHA256 field of a Release file: path -> (sha256, size)."""
    uit = {}
    for regel in veld.splitlines():
        delen = regel.split()
        if len(delen) == 3 and re.fullmatch(r"[0-9a-f]{64}", delen[0]) and delen[1].isdigit():
            uit[delen[2]] = (delen[0], int(delen[1]))
    return uit


def _decompress(data: bytes, name: str = "") -> bytes:
    """gzip, xz, bzip2, zstd or plain, by magic bytes (the name is only a hint)."""
    try:
        if data[:2] == b"\x1f\x8b":
            return gzip.decompress(data)
        if data[:6] == b"\xfd7zXZ\x00":
            return lzma.decompress(data)
        if data[:3] == b"BZh":
            return bz2.decompress(data)
        if data[:4] == b"\x28\xb5\x2f\xfd":
            with _zstd_reader(io.BytesIO(data)) as r:
                return r.read(MAX_INDEX + 1)
    except (OSError, EOFError, lzma.LZMAError, ValueError) as e:
        raise DirectError("format", f"{name}: {e}") from None
    return data


def _safe_rel(path: str) -> PurePosixPath | None:
    """A relative path inside a folder (no '..', not absolute, not empty), else None."""
    if not isinstance(path, str) or not path or "\x00" in path or path.startswith("/"):
        return None
    p = PurePosixPath(path)
    if not p.parts or any(d in ("..", "", ".") for d in p.parts):
        return None
    return p


def _signed_release(basis: str, ring: bytes, fingerprint: str) -> bytes:
    """The verified text of an apt repository's Release file, read the way apt reads it: InRelease (clear-signed)
    first, and when the repository has none (HTTP 404), Release with its detached Release.gpg. When InRelease is
    there but its signature does not hold, the detached pair is tried too (checked against the same pinned key, so
    nothing weaker is accepted); without that pair the InRelease error stands. Anthropic's Claude Desktop repository
    served an InRelease with a bad signature next to a good Release + Release.gpg (December 2026)."""
    try:
        inrelease = fetch(f"{basis}/InRelease", MAX_SMALL)
    except DirectError as e:
        if e.code != "unresolved" or "HTTP 404" not in e.detail:
            raise
    else:
        try:
            return gpgv_verify(ring, inrelease, fingerprint=fingerprint)
        except DirectError as e:
            if e.code != "signature":
                raise
            try:
                release = fetch(f"{basis}/Release", MAX_SMALL)
                signature = fetch(f"{basis}/Release.gpg", MAX_SMALL)
            except DirectError:
                raise e from None
            return gpgv_verify(ring, release, signature, fingerprint=fingerprint)
    release = fetch(f"{basis}/Release", MAX_SMALL)
    signature = fetch(f"{basis}/Release.gpg", MAX_SMALL)
    return gpgv_verify(ring, release, signature, fingerprint=fingerprint)


def _resolve_apt(r: dict) -> dict:
    root = r["repo"].rstrip("/")
    suite, comp, pakket = r["suite"], r["component"], r["package"]
    arch = r.get("arch", "amd64")
    ring = vendor_key(r)
    basis = f"{root}/dists/{suite}"
    release = parse_deb822(_signed_release(basis, ring, r["fingerprint"]).decode("utf-8", "replace"))
    if not release:
        raise DirectError("unresolved", "empty InRelease")
    rel = release[0]
    if rel.get("Suite") not in (None, suite) and rel.get("Codename") != suite:
        raise DirectError("signature", f"InRelease is for {rel.get('Suite')}, not {suite}")
    if rel.get("Valid-Until"):
        try:
            if email.utils.parsedate_to_datetime(rel["Valid-Until"]).timestamp() < time.time():
                raise DirectError("signature", "InRelease is out of date (Valid-Until)")
        except (TypeError, ValueError):
            pass
    hashes = _hash_list(rel.get("SHA256", ""))
    for naam in (f"{comp}/binary-{arch}/Packages.xz", f"{comp}/binary-{arch}/Packages.gz",
                 f"{comp}/binary-{arch}/Packages"):
        if naam in hashes:
            break
    else:
        raise DirectError("unresolved", f"no {comp}/binary-{arch}/Packages in InRelease")
    som, grootte = hashes[naam]
    ruw = fetch(f"{basis}/{naam}", MAX_INDEX)
    if len(ruw) != grootte or hashlib.sha256(ruw).hexdigest() != som:
        raise DirectError("checksum", f"{naam} does not match InRelease")
    beste = None
    for s in parse_deb822(_decompress(ruw, naam).decode("utf-8", "replace")):
        if s.get("Package") != pakket or s.get("Architecture") not in (arch, "all"):
            continue
        if beste is None or dpkg_compare(s.get("Version", ""), beste.get("Version", "")) > 0:
            beste = s
    if beste is None:
        raise DirectError("unresolved", f"{pakket} is not in {naam}")
    bestand = _safe_rel(beste.get("Filename", ""))
    sha = beste.get("SHA256", "").lower()
    if bestand is None or not re.fullmatch(r"[0-9a-f]{64}", sha) or not beste.get("Size", "").isdigit():
        raise DirectError("unresolved", f"{pakket}: no usable Filename, SHA256 or Size")
    return {"url": f"{root}/{urllib.parse.quote(str(bestand))}", "version": beste["Version"], "sha256": sha,
            "size": int(beste["Size"])}


_REPO = "{http://linux.duke.edu/metadata/repo}"
_COMMON = "{http://linux.duke.edu/metadata/common}"


def _resolve_rpmmd(r: dict) -> dict:
    root = r["repo"].rstrip("/")
    pakket, arch = r["package"], r.get("arch", "x86_64")
    ring = vendor_key(r)
    repomd = fetch(f"{root}/repodata/repomd.xml", MAX_SMALL)
    handtekening = fetch(f"{root}/repodata/repomd.xml.asc", MAX_SMALL)
    gpgv_verify(ring, repomd, handtekening, fingerprint=r["fingerprint"])
    try:
        boom = ET.fromstring(repomd)
    except ET.ParseError as e:
        raise DirectError("unresolved", f"repomd.xml: {e}") from None
    primair = next((d for d in boom.iter(f"{_REPO}data") if d.get("type") == "primary"), None)
    if primair is None:
        raise DirectError("unresolved", "no primary data in repomd.xml")
    som_el, plek_el = primair.find(f"{_REPO}checksum"), primair.find(f"{_REPO}location")
    plek = _safe_rel(plek_el.get("href", "") if plek_el is not None else "")
    if som_el is None or som_el.get("type") != "sha256" or plek is None:
        raise DirectError("unresolved", "primary has no sha256 checksum or location")
    ruw = fetch(f"{root}/{plek}", MAX_INDEX)
    if hashlib.sha256(ruw).hexdigest() != (som_el.text or "").strip().lower():
        raise DirectError("checksum", "primary.xml does not match repomd.xml")
    try:
        boom = ET.fromstring(_decompress(ruw, str(plek)))
    except ET.ParseError as e:
        raise DirectError("unresolved", f"primary.xml: {e}") from None
    beste, beste_evr = None, None
    for p in boom.iter(f"{_COMMON}package"):
        if (p.findtext(f"{_COMMON}name") or "") != pakket or (p.findtext(f"{_COMMON}arch") or "") not in (arch, "noarch"):
            continue
        v = p.find(f"{_COMMON}version")
        if v is None:
            continue
        evr = (v.get("epoch") or "0", v.get("ver") or "", v.get("rel") or "")
        if beste is None or rpm_compare(evr, beste_evr) > 0:
            beste, beste_evr = p, evr
    if beste is None:
        raise DirectError("unresolved", f"{pakket} is not in the repository")
    som = beste.find(f"{_COMMON}checksum")
    plek_el = beste.find(f"{_COMMON}location")
    plek = _safe_rel(plek_el.get("href", "") if plek_el is not None else "")
    sha = (som.text or "").strip().lower() if som is not None and som.get("type") == "sha256" else ""
    grootte = beste.find(f"{_COMMON}size")
    if plek is None or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise DirectError("unresolved", f"{pakket}: no usable location or sha256")
    versie = f"{beste_evr[1]}-{beste_evr[2]}" + (f" (epoch {beste_evr[0]})" if beste_evr[0] not in ("", "0") else "")
    uit = {"url": f"{root}/{urllib.parse.quote(str(plek))}", "version": versie, "sha256": sha}
    if grootte is not None and (grootte.get("package") or "").isdigit():
        uit["size"] = int(grootte.get("package"))
    return uit


def _walk(obj, pad: tuple = ()):
    """Every (key path, scalar) in a JSON value."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, pad + (str(k),))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, pad + (str(i),))
    elif isinstance(obj, (str, int, float)) and not isinstance(obj, bool):
        yield pad, obj


VERSION_KEYS = ("version", "build", "buildnumber", "build_number", "latest", "tag", "release")


def _resolve_json(r: dict, fmt: str) -> dict:
    """A JSON answer (like the Technic API) that names the download somewhere: the first https address that ends in
    the format's extension (searched through the whole answer, since we could not see its shape), and a version or
    build number next to it."""
    try:
        data = json.loads(fetch(r["url"], MAX_SMALL).decode("utf-8", "replace"))
    except ValueError:
        raise DirectError("unresolved", "the answer is not JSON") from None
    ext = r.get("extension") or {"jar": ".jar", "appimage": ".appimage", "deb": ".deb", "rpm": ".rpm"}[fmt]
    adressen = [(pad, v) for pad, v in _walk(data)
                if isinstance(v, str) and _https(v) and urllib.parse.urlsplit(v).path.lower().endswith(ext)]
    if not adressen:
        raise DirectError("unresolved", f"no https address ending in {ext} in the answer")
    # Prefer an address under a key that names the format ('jar'), then the first.
    pad, adres = next(((p, v) for p, v in adressen if any(ext.strip(".") in d.lower() for d in p)), adressen[0])
    versie = None
    for sleutel in VERSION_KEYS:
        versie = next((str(v) for p, v in _walk(data) if p and p[-1].lower() == sleutel
                       and not (isinstance(v, str) and _https(v)) and str(v).strip()), None)
        if versie:
            break
    return {"url": adres, "version": (versie or "").strip()[:80] or None}


def _resolve_url(r: dict) -> dict:
    """A fixed address of 'the newest' download. Its version: the file name after redirects (when that has a
    number in it), else the ETag or Last-Modified the server gives."""
    info = head(r["url"])
    naam = PurePosixPath(urllib.parse.urlsplit(info["url"]).path).name
    vorm = PurePosixPath(urllib.parse.urlsplit(r["url"]).path).name
    versie = naam if naam != vorm and re.search(r"\d", naam) else None
    return {"url": info["url"], "version": versie, "etag": info["etag"], "modified": info["modified"],
            "size": info["size"]}


def _github_open(request, timeout=TIMEOUT):
    """The opener for bugos_github_release: https only, also after a redirect (like every other request here)."""
    return _opener().open(request, timeout=timeout)


def _journal(line: str) -> None:
    """One line for the journal (the Store and the update timer run under systemd: stderr is the journal)."""
    print(f"bugos-store-direct: {line}", file=sys.stderr, flush=True)


def _resolve_github(r: dict) -> dict:
    """The newest release of a project on GitHub: exactly one asset matching the pattern, from that project's own
    release URL, with the sha256 GitHub publishes for it (download() checks it, and the size). Drafts and
    prereleases are never used. No connection: 'network'; anything else (rate limit, no single asset, no digest):
    'unresolved', so the Store offers the download page, and one journal line."""
    repo, pattern = r["repo"], r["asset"]
    try:
        release = gh.latest(repo, opener=_github_open, timeout=TIMEOUT)
        asset = gh.pick(release, repo, pattern, MAX_DOWNLOAD)
    except gh.ReleaseError as e:
        if e.code == "offline":
            raise DirectError("network", f"github {repo}: {e.detail}") from None
        _journal(f"github {repo}: {e.detail or e.code}")
        raise DirectError("unresolved", f"github {repo}: {e.code}: {e.detail}") from None
    return {"url": asset["url"], "version": gh.version_of(release), "sha256": asset["sha256"], "size": asset["size"]}


def resolve(app: dict) -> dict:
    """Where the newest download of this app is: {'url', 'version', and when known 'sha256', 'size', 'etag',
    'modified'}. DirectError('unresolved') when the source cannot be found or read."""
    if problems(app):
        raise DirectError("unresolved", f"broken catalogue entry: {', '.join(problems(app))}")
    d = app["direct"]
    r = d["resolver"]
    soort = r["type"]
    if soort == "none":
        raise DirectError("unresolved", r.get("_todo") or "no download source is known yet")
    if soort == "apt":
        return _resolve_apt(r)
    if soort == "rpmmd":
        return _resolve_rpmmd(r)
    if soort == "json":
        return _resolve_json(r, d["format"])
    if soort == "github":
        return _resolve_github(r)
    return _resolve_url(r)


def version_key(resolved: dict) -> str:
    """What identifies this download, to compare with the installed one."""
    for k in ("version", "sha256", "etag", "modified"):
        if resolved.get(k):
            return f"{k}:{resolved[k]}"
    return f"url:{resolved.get('url', '')}"


# ============================================================================================ archives ===

class _Bounded(io.RawIOBase):
    """A window of a file (an ar member) as a stream."""

    def __init__(self, f, start: int, size: int):
        self.f, self.rest = f, size
        f.seek(start)

    def readable(self) -> bool:
        return True

    def readinto(self, b) -> int:
        if self.rest <= 0:
            return 0
        n = self.f.readinto(memoryview(b)[:min(len(b), self.rest)])
        self.rest -= n or 0
        return n or 0


@contextlib.contextmanager
def _zstd_reader(src):
    """A stream that unpacks zstd. Python 3.14 has compression.zstd (Fedora 44); else the zstandard module; else
    the zstd program (in the image: dracut needs it)."""
    try:
        from compression import zstd   # Python 3.14+
        with zstd.ZstdFile(src) as r:
            yield r
        return
    except ImportError:
        pass
    try:
        import zstandard
        with zstandard.ZstdDecompressor().stream_reader(src, read_across_frames=True) as r:
            yield r
        return
    except ImportError:
        pass
    zstd_bin = shutil.which("zstd") or shutil.which("unzstd")
    if zstd_bin is None:
        raise DirectError("format", "no zstd decoder on this computer")
    with tempfile.TemporaryFile() as tmp:
        shutil.copyfileobj(src, tmp, BLOCK)
        tmp.seek(0)
        proc = subprocess.Popen([zstd_bin, "-dc", "-q"], stdin=tmp, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            yield proc.stdout
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        while proc.stdout.read(BLOCK):   # what the reader left (tar padding): zstd must be able to finish
            pass
        proc.stdout.close()
        if proc.wait(timeout=120) != 0:
            raise DirectError("format", "zstd could not unpack the data")


@contextlib.contextmanager
def _unpacked(src, hint: str = ""):
    """src (a binary stream), unpacked by its magic bytes: gzip, xz, bzip2, zstd or plain."""
    buf = io.BufferedReader(src, BLOCK) if not isinstance(src, io.BufferedReader) else src
    magic = buf.peek(6)[:6]
    if magic[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=buf) as r:
            yield r
    elif magic[:6] == b"\xfd7zXZ\x00":
        with lzma.LZMAFile(buf) as r:
            yield r
    elif magic[:3] == b"BZh":
        with bz2.BZ2File(buf) as r:
            yield r
    elif magic[:4] == b"\x28\xb5\x2f\xfd":
        with _zstd_reader(buf) as r:
            yield r
    else:
        yield buf


class _Writer:
    """Writes the files of a package into one folder, and nothing outside it: no '..', no absolute paths, links
    only to places inside (an absolute link target like /opt/App/app is re-rooted into the folder), no devices.
    Modes keep only the rwx bits for the owner and r-x for the rest: never setuid (an Electron chrome-sandbox from a
    package is setuid root; we do not want that and do not need it, see install())."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.real_root = os.path.realpath(root)
        self.skipped: list[str] = []

    def _target(self, name: str) -> Path | None:
        name = name.lstrip("/")
        while name.startswith("./"):
            name = name[2:]
        p = _safe_rel(name.rstrip("/")) if name.rstrip("/") else None
        if p is None:
            return None
        doel = self.root.joinpath(*p.parts)
        ouder = os.path.realpath(doel.parent)
        if os.path.commonpath([self.real_root, ouder]) != self.real_root:
            return None   # a folder on the way is a link that points outside
        return doel

    def _clear(self, doel: Path) -> None:
        if doel.is_symlink() or doel.is_file():
            doel.unlink()

    def directory(self, name: str) -> None:
        doel = self._target(name)
        if doel is None:
            if name.strip("./"):
                self.skipped.append(name)
            return
        if doel.is_symlink():
            self.skipped.append(name)
            return
        doel.mkdir(parents=True, exist_ok=True)

    def file(self, name: str, mode: int, src) -> None:
        doel = self._target(name)
        if doel is None or (doel.exists() and doel.is_dir() and not doel.is_symlink()):
            self.skipped.append(name)
            return
        doel.parent.mkdir(parents=True, exist_ok=True)
        self._clear(doel)
        try:
            fd = os.open(doel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                shutil.copyfileobj(src, f, BLOCK)
        except OSError as e:
            raise DirectError("space" if e.errno == 28 else "format", f"{name}: {e}") from None
        os.chmod(doel, 0o755 if mode & 0o111 else 0o644)

    def symlink(self, name: str, target: str) -> None:
        doel = self._target(name)
        if doel is None or not target or "\x00" in target:
            self.skipped.append(name)
            return
        doel.parent.mkdir(parents=True, exist_ok=True)
        ouder = os.path.realpath(doel.parent)
        if target.startswith("/"):
            # /usr/bin/app -> /opt/App/app: inside our folder that is root/opt/App/app.
            echt = os.path.normpath(os.path.join(self.real_root, target.lstrip("/")))
            target = os.path.relpath(echt, ouder)
        # Checked against the real tree, not as text: '..' only at the start (after a name, a link written earlier
        # or later could make it mean something else), and no more of them than the link's real folder lies deep
        # inside root. A name further on that is a link is itself checked the same way, so it stays inside too.
        delen = [p for p in target.split("/") if p not in ("", ".")]
        omhoog = 0
        while omhoog < len(delen) and delen[omhoog] == "..":
            omhoog += 1
        if os.path.commonpath([self.real_root, ouder]) != self.real_root:
            self.skipped.append(name)
            return
        diepte = 0 if ouder == self.real_root else len(PurePosixPath(os.path.relpath(ouder, self.real_root)).parts)
        if ".." in delen[omhoog:] or omhoog > diepte:
            self.skipped.append(name)
            return
        if doel.is_dir() and not doel.is_symlink():
            self.skipped.append(name)
            return
        self._clear(doel)
        os.symlink(target, doel)

    def hardlink(self, name: str, target: str) -> None:
        bron = self._target(target)
        if bron is None or not bron.is_file() or bron.is_symlink():
            self.skipped.append(name)
            return
        with open(bron, "rb") as f:
            self.file(name, bron.stat().st_mode, f)


def extract_tar(stream, root: Path, strict: bool = False) -> _Writer:
    """A (streamed) tar into root, through _Writer. strict: refuse the whole archive (DirectError 'format') instead
    of skipping an entry: an absolute name or '..', a link that points outside or to an absolute path, a device, a
    fifo. For an archive that should be plain files and folders (a Java runtime, see java_install)."""
    w = _Writer(root)
    try:
        with tarfile.open(fileobj=stream, mode="r|") as tar:
            for m in tar:
                if strict:
                    naam = m.name.removeprefix("./")
                    if naam.startswith("/") or ".." in PurePosixPath(naam).parts or "\x00" in naam \
                            or not (m.isdir() or m.isreg() or m.issym() or m.islnk()) \
                            or (m.issym() and m.linkname.startswith("/")):
                        raise DirectError("format", f"the archive holds an entry that is not allowed: {m.name!r}")
                if m.isdir():
                    w.directory(m.name)
                elif m.isreg():
                    w.file(m.name, m.mode, tar.extractfile(m))
                elif m.issym():
                    w.symlink(m.name, m.linkname)
                elif m.islnk():
                    w.hardlink(m.name, m.linkname)
                else:
                    w.skipped.append(m.name)
                if strict and w.skipped:
                    raise DirectError("format", f"the archive holds an entry that is not allowed: {w.skipped[0]!r}")
    except (tarfile.TarError, EOFError, lzma.LZMAError, OSError, zlib.error) as e:
        if isinstance(e, OSError) and e.errno == 28:
            raise DirectError("space", str(e)) from None
        raise DirectError("format", f"the package data is damaged: {e}") from None
    return w


def ar_members(path: Path) -> list[tuple[str, int, int]]:
    """The members of an ar archive (a .deb): (name, offset, size)."""
    uit = []
    with open(path, "rb") as f:
        if f.read(8) != b"!<arch>\n":
            raise DirectError("format", "not a .deb (no ar archive)")
        while True:
            kop = f.read(60)
            if len(kop) < 60:
                break
            if kop[58:60] != b"`\n":
                raise DirectError("format", "damaged ar header")
            naam = kop[:16].decode("ascii", "replace").strip().rstrip("/")
            try:
                grootte = int(kop[48:58].decode("ascii").strip())
            except ValueError:
                raise DirectError("format", "damaged ar header") from None
            uit.append((naam, f.tell(), grootte))
            f.seek(grootte + (grootte & 1), 1)
    return uit


def extract_deb(deb: Path, root: Path) -> _Writer:
    """The files of a .deb (its data.tar.{xz,zst,gz,bz2}) into root, in Python: an ar archive is a simple format."""
    lid = next(((n, o, s) for n, o, s in ar_members(deb) if n.startswith("data.tar")), None)
    if lid is None:
        raise DirectError("format", "no data.tar in the .deb")
    with open(deb, "rb") as f:
        with _unpacked(_Bounded(f, lid[1], lid[2]), lid[0]) as data:
            return extract_tar(data, root)


def deb_problem(path: Path) -> str:
    """Why this .deb cannot be installed here: 'damaged' (not a .deb, or only a part of one) or 'processor' (made for
    another one). "" when it can, or when only apt can tell."""
    try:
        members = ar_members(path)
    except DirectError:
        return "damaged"
    control = next((m for m in members if m[0].startswith("control.tar")), None)
    if control is None or not any(name.startswith("data.tar") for name, _offset, _size in members) \
            or sum(members[-1][1:]) > path.stat().st_size:
        return "damaged"
    try:
        with open(path, "rb") as f, _unpacked(_Bounded(f, control[1], control[2]), control[0]) as data, \
                tarfile.open(fileobj=data, mode="r|") as tar:
            for m in tar:
                if m.isreg() and m.name.removeprefix("./") == "control":
                    text = tar.extractfile(m).read(1024 * 1024).decode("utf-8", "replace")
                    arch = re.search(r"^Architecture:[ \t]*(\S+)", text, re.M)
                    return "processor" if arch and arch[1] not in ("amd64", "all", "i386") else ""
    except Exception as e:  # noqa: BLE001 - every way of packing has its own errors; apt gives the real answer
        print(f"cannot read {control[0]}: {e}", file=sys.stderr)
    return ""


def _rpm_payload_offset(f) -> int:
    """Skip the lead (96 bytes), the signature header (padded to 8) and the header of an .rpm: where the payload
    (a compressed cpio archive) starts."""
    lead = f.read(96)
    if len(lead) < 96 or lead[:4] != b"\xed\xab\xee\xdb":
        raise DirectError("format", "not an .rpm")
    for opvullen in (True, False):
        kop = f.read(16)
        if len(kop) < 16 or kop[:3] != b"\x8e\xad\xe8":
            raise DirectError("format", "damaged rpm header")
        n, grootte = struct.unpack(">II", kop[8:16])
        if n > 100_000 or grootte > 64 * 1024 * 1024:
            raise DirectError("format", "damaged rpm header")
        f.seek(16 * n + grootte, 1)
        if opvullen:
            f.seek((8 - f.tell() % 8) % 8, 1)
    return f.tell()


def extract_cpio(stream, root: Path) -> _Writer:
    """A cpio archive in the 'newc' format (070701/070702, what rpm uses) into root, through _Writer."""
    w = _Writer(root)
    wacht: dict[tuple[int, int], list[str]] = {}   # hard links: the names without data, until the one with data
    gelezen = 0

    def lees(n: int) -> bytes:
        nonlocal gelezen
        data = stream.read(n)
        while len(data) < n:
            meer = stream.read(n - len(data))
            if not meer:
                raise DirectError("format", "the package data ends too soon")
            data += meer
        gelezen += n
        return data

    def opvullen() -> None:
        if gelezen % 4:
            lees(4 - gelezen % 4)

    while True:
        kop = lees(110)
        if kop[:6] not in (b"070701", b"070702"):
            raise DirectError("format", "not a cpio archive in the newc format")
        try:
            velden = [int(kop[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        except ValueError:
            raise DirectError("format", "damaged cpio header") from None
        ino, mode, nlink, grootte, naamlengte = velden[0], velden[1], velden[4], velden[6], velden[11]
        naam = lees(naamlengte).rstrip(b"\x00").decode("utf-8", "surrogateescape")
        opvullen()
        if naam == "TRAILER!!!":
            break
        soort = mode & 0o170000
        if soort == stat.S_IFREG:
            sleutel = (velden[8], ino)   # (devmajor, inode)
            if grootte == 0 and nlink > 1:
                wacht.setdefault(sleutel, []).append(naam)
            else:
                w.file(naam, mode, io.BytesIO(lees(grootte)) if grootte < 8 * BLOCK else _CpioData(lees, grootte))
                opvullen()
                for ander in wacht.pop(sleutel, []):
                    w.hardlink(ander, naam)
            continue
        data = lees(grootte) if grootte else b""
        opvullen()
        if soort == stat.S_IFDIR:
            w.directory(naam)
        elif soort == stat.S_IFLNK:
            w.symlink(naam, data.decode("utf-8", "surrogateescape"))
        else:
            w.skipped.append(naam)
    return w


class _CpioData(io.RawIOBase):
    """The data of one big file in a cpio stream, read in blocks (never the whole file in memory)."""

    def __init__(self, lees, n: int):
        self.lees, self.rest = lees, n

    def readable(self) -> bool:
        return True

    def read(self, n: int = -1) -> bytes:
        if self.rest <= 0:
            return b""
        n = self.rest if n is None or n < 0 else min(n, self.rest)
        n = min(n, BLOCK)
        self.rest -= n
        return self.lees(n)

    def readinto(self, b) -> int:
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def extract_rpm(rpm: Path, root: Path) -> _Writer:
    """The files of an .rpm into root, in Python: skip its headers and unpack the cpio payload (zstd on Fedora, xz
    or gzip elsewhere). Without any zstd decoder rpm2cpio (part of rpm) unpacks it."""
    with open(rpm, "rb") as f:
        begin = _rpm_payload_offset(f)
        f.seek(begin)
        try:
            with _unpacked(io.BufferedReader(_Bounded(f, begin, os.path.getsize(rpm) - begin), BLOCK)) as data:
                return extract_cpio(data, root)
        except DirectError as e:
            if "zstd" not in e.detail or not shutil.which("rpm2cpio"):
                raise
    proc = subprocess.Popen(["rpm2cpio", str(rpm)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        return extract_cpio(proc.stdout, root)
    finally:
        proc.stdout.close()
        proc.wait(timeout=60)


def appimage_magic(kop: bytes) -> bool:
    """An AppImage is an ELF program with 'AI' and the type (1 or 2) at offset 8 (like bugos_appimage.soort)."""
    return kop[:4] == b"\x7fELF" and kop[8:10] == b"AI" and kop[10:11] in (b"\x01", b"\x02")


def appimage_from_download(download_: Path, dest: Path) -> Path:
    """The AppImage from a download: the file itself, or the AppImage inside a .zip. Recognised by its magic bytes,
    never by its name. The biggest AppImage wins when a zip has more than one."""
    with open(download_, "rb") as f:
        kop = f.read(11)
    if appimage_magic(kop):
        shutil.move(download_, dest)
        return dest
    if kop[:4] != b"PK\x03\x04":
        raise DirectError("format", "not an AppImage and not a zip")
    try:
        with zipfile.ZipFile(download_) as z:
            kandidaten = []
            for info in z.infolist():
                if info.is_dir() or info.file_size < 11:
                    continue
                with z.open(info) as m:
                    if appimage_magic(m.read(11)):
                        kandidaten.append(info)
            if not kandidaten:
                raise DirectError("format", "no AppImage in the zip")
            beste = max(kandidaten, key=lambda i: i.file_size)
            if beste.file_size > MAX_DOWNLOAD:
                raise DirectError("format", "the AppImage in the zip is too big")
            with z.open(beste) as m, open(dest, "wb") as uit:
                shutil.copyfileobj(m, uit, BLOCK)
    except (zipfile.BadZipFile, zlib.error, EOFError) as e:
        raise DirectError("format", f"damaged zip: {e}") from None
    except OSError as e:
        raise DirectError("space" if e.errno == 28 else "format", str(e)) from None
    download_.unlink(missing_ok=True)
    return dest


# ===================================================================== the program inside a package ===

def _read_desktop(pad: Path) -> dict[str, str]:
    """The [Desktop Entry] group of a .desktop file (the first value of a key wins)."""
    waarden: dict[str, str] = {}
    groep = False
    try:
        regels = pad.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return waarden
    for regel in regels:
        regel = regel.strip()
        if regel.startswith("["):
            groep = regel == "[Desktop Entry]"
            continue
        if groep and "=" in regel and not regel.startswith("#"):
            k, _, v = regel.partition("=")
            waarden.setdefault(k.strip(), v.strip())
    return waarden


def _in_root(root: Path, pad: str | Path, hops: int = 10) -> Path | None:
    """A path as the package means it (/usr/bin/x, maybe a link to /opt/X/x), inside root. Links are followed by
    hand so an absolute target lands in root too; None when it leaves root or does not exist."""
    echt_root = os.path.normpath(root)
    p = Path(os.path.normpath(root / str(pad).lstrip("/"))) if str(pad).startswith("/") else Path(pad)
    for _ in range(hops):
        if os.path.commonpath([echt_root, os.path.normpath(p)]) != echt_root:
            return None
        if p.is_symlink():
            doel = os.readlink(p)
            p = Path(os.path.normpath(root / doel.lstrip("/") if doel.startswith("/") else p.parent / doel))
            continue
        echt = os.path.realpath(root)
        if not p.exists() or os.path.commonpath([echt, os.path.realpath(p)]) != echt:
            return None   # not there, or a folder on the way leads outside root
        return p
    return None


def _is_elf(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def _program(root: Path, exec_: str) -> tuple[Path, list[str]] | None:
    """The program and its arguments from the Exec= of the package's own .desktop file, inside root.

    /usr/bin/app is often a link to the real program in /opt or /usr/lib (followed into root), or a small shell
    script that starts it with fixed paths like /usr/lib/app/app; those paths do not exist outside the package
    folder, so the script would fail. Then the first program that script names and that is in the package is
    used. Arguments: only plain words and the field codes for files/addresses (%U %u %F %f)."""
    try:
        delen = shlex.split(exec_)
    except ValueError:
        return None
    if not delen:
        return None
    if delen[0] == "env":   # Exec=env VAR=1 /usr/bin/app
        delen = [d for d in delen[1:] if "=" not in d or d.startswith("-")]
    prog = delen[0]
    if prog.startswith("/"):
        pad = _in_root(root, prog)
    else:
        pad = next((p for m in ("usr/bin", "bin", "usr/local/bin", "usr/games")
                    if (p := _in_root(root, f"/{m}/{prog}")) is not None), None)
    if pad is None or not pad.is_file():
        return None
    if not _is_elf(pad):
        try:
            tekst = pad.read_text(encoding="utf-8", errors="replace")[:20000]
        except OSError:
            return None
        for kandidaat in re.findall(r"(/(?:opt|usr/lib|usr/lib64|usr/share|usr/libexec)/[^\s\"'$;|&()<>]+)", tekst):
            gevonden = _in_root(root, kandidaat)
            if gevonden is not None and gevonden.is_file() and _is_elf(gevonden) and os.access(gevonden, os.X_OK):
                pad = gevonden
                break
    args = [a for a in delen[1:] if a in ("%U", "%u", "%F", "%f") or re.fullmatch(r"[A-Za-z0-9._=:,/+-]+", a)]
    return pad, args


def _package_icon(root: Path, naam: str) -> Path | None:
    """The package's own icon: a path, or a name in usr/share/icons (the biggest PNG, else an SVG) or pixmaps."""
    if not naam:
        return None
    if naam.startswith("/"):
        p = _in_root(root, naam)
        return p if p is not None and p.is_file() else None
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", naam):
        return None
    beste, beste_maat = None, -1
    iconen = root / "usr/share/icons"
    for p in iconen.glob(f"*/*/apps/{naam}.*") if iconen.is_dir() else []:
        if p.suffix not in (".png", ".svg"):
            continue
        m = re.match(r"(\d+)x\d+", p.parent.parent.name)
        maat = int(m.group(1)) if m else (256 if p.suffix == ".svg" else 0)
        if maat > beste_maat and _in_root(root, "/" + str(p.relative_to(root))) is not None:
            beste, beste_maat = p, maat
    if beste is not None:
        return _in_root(root, "/" + str(beste.relative_to(root)))
    for ext in (".png", ".svg"):
        p = _in_root(root, f"/usr/share/pixmaps/{naam}{ext}")
        if p is not None and p.is_file():
            return p
    return None


def _icon_kind(pad: Path) -> str:
    try:
        with open(pad, "rb") as f:
            begin = f.read(512)
    except OSError:
        return ""
    if begin.startswith(b"\x89PNG"):
        return ".png"
    if b"<svg" in begin or begin.lstrip().startswith(b"<?xml"):
        return ".svg"
    return ""


def inspect_package(root: Path, cfg: dict) -> dict:
    """What a .deb or .rpm brings: the program to start (+ arguments), its icon, StartupWMClass and categories,
    from the package's own .desktop file. cfg['exec'] (a path inside the package) wins over that file."""
    apps = root / "usr/share/applications"
    desktops = sorted(apps.glob("*.desktop")) if apps.is_dir() else []
    eigen = next((d for d in desktops if d.name == cfg.get("desktop")), None)
    zichtbaar = [d for d in desktops if _read_desktop(d).get("NoDisplay", "").lower() != "true"
                 and _read_desktop(d).get("Exec")]
    d = _read_desktop(eigen or (zichtbaar[0] if zichtbaar else desktops[0])) if desktops else {}
    prog = None
    if cfg.get("exec"):
        p = _in_root(root, "/" + cfg["exec"])
        if p is not None and p.is_file():
            exec_args = _program(root, d.get("Exec", "")) if d.get("Exec") else None
            prog = (p, exec_args[1] if exec_args else ["%U"])
    if prog is None and d.get("Exec"):
        prog = _program(root, d["Exec"])
    if prog is None:
        raise DirectError("format", "no program to start found in the package")
    return {"program": prog[0], "args": prog[1], "icon": _package_icon(root, d.get("Icon", "")),
            "wmclass": re.sub(r"[^A-Za-z0-9._ -]", "", d.get("StartupWMClass", ""))[:100],
            "categories": re.sub(r"[^A-Za-z0-9;-]", "", d.get("Categories", ""))[:200]}


# ============================================================================================= install ===

def _exec_quote(word: str) -> str:
    """One word for Exec= in a .desktop file: in double quotes with \\ before ", `, $ and \\; a % doubled."""
    s = word.replace("%", "%%")
    for teken in ("\\", '"', "`", "$"):
        s = s.replace(teken, "\\" + teken)
    return f'"{s}"'


def _clean(text: str, n: int = 200) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(text)).strip()[:n]


def desktop_entry(app: dict, exec_line: str, icon: str, wmclass: str, categories: str) -> str:
    naam_en = _clean(app.get("naam_en") or app["naam"], 80)
    regels = ["[Desktop Entry]", "Type=Application", f"Name={naam_en}"]
    if app.get("naam_en") and app["naam_en"] != app["naam"]:
        regels.append(f"Name[nl]={_clean(app['naam'], 80)}")
    if app.get("en"):
        regels.append(f"Comment={_clean(app['en'])}")
    if app.get("nl"):
        regels.append(f"Comment[nl]={_clean(app['nl'])}")
    regels += [f"Exec={exec_line}", f"Icon={icon}", "Terminal=false", f"Categories={categories}"]
    if wmclass:
        regels.append(f"StartupWMClass={wmclass}")
    regels.append(f"{DESKTOP_KEY}={app['id']}")
    return "\n".join(regels) + "\n"


@contextlib.contextmanager
def _lock(wait: bool = True, folder: Path | None = None):
    """One install, update or removal of direct apps at a time (the Store and the daily timer). folder: whose lock
    (default the direct apps; the Java versions have their own, see java_install)."""
    folder = folder or data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".lock", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise DirectError("busy", "another install of direct apps is running") from None
        yield


def _leftovers(folder: Path | None = None) -> None:
    """Staging and old folders of an install that was stopped hard (power cut, kill -9)."""
    folder = folder or data_dir()
    for p in folder.glob(".*-*-*") if folder.is_dir() else []:
        m = re.fullmatch(r"\.(stage|old)-.+-(\d+)", p.name)
        if not m or not p.is_dir() or p.is_symlink():
            continue
        try:
            os.kill(int(m.group(2)), 0)
            continue   # still running
        except ProcessLookupError:
            shutil.rmtree(p, ignore_errors=True)
        except (PermissionError, OverflowError, ValueError):
            continue


@contextlib.contextmanager
def _no_interrupt():
    """While the new version is moved in: no SIGTERM (Cancel in the Store) halfway."""
    oud = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, oud)


def installed_state(app_id: str) -> dict | None:
    """What is installed of this app (state.json), or None."""
    try:
        pad = app_dir(app_id) / "state.json"
        state = json.loads(pad.read_text(encoding="utf-8"))
    except (OSError, ValueError, DirectError):
        return None
    return state if isinstance(state, dict) and state.get("id") == app_id else None


def is_open(app_id: str) -> bool:
    """Does this app run now, from files that an update replaces? A process has its program from the app's root folder, or
    was started with a script from there. (A .jar and an AppImage are one file, which a running program keeps open.)"""
    folder = app_dir(app_id) / "root"
    starts = (f"{folder}/", f"{os.path.realpath(folder)}/")
    for p in Path("/proc").glob("[0-9]*"):
        words = []
        with contextlib.suppress(OSError):   # it just ended, or it is someone else's
            words = os.fsdecode((p / "cmdline").read_bytes()).split("\0")
            words.append(os.readlink(p / "exe"))
        if any(x.startswith(starts) for x in words):
            return True
    return False


def installed_ids() -> set[str]:
    if not data_dir().is_dir():
        return set()
    return {p.name for p in data_dir().iterdir() if APP_ID.match(p.name) and installed_state(p.name) is not None}


def install(app: dict, progress=None, resolved: dict | None = None) -> dict:
    """Install (or update) a direct app. progress(percent, step, steps): step 1 finds the download, 2 downloads,
    3 unpacks and puts it in the start menu. Returns the new state. Raises DirectError."""
    if problems(app):
        raise DirectError("unresolved", f"broken catalogue entry: {', '.join(problems(app))}")
    app_id = _check_id(app["id"])
    d = app["direct"]
    fmt = d["format"]

    def not_while_open() -> None:
        # Its program reads its files as it goes (a new window, a helper): replacing them breaks the open app (B042).
        if is_open(app_id):
            raise DirectError("open", f"{app_id} is open now, so it is not updated")

    def stap(p: float, n: int) -> None:
        if progress is not None:
            progress(max(0, min(100, int(p))), n, 3)

    with _lock():
        _leftovers()
        not_while_open()
        stap(0, 1)
        info = resolved or resolve(app)
        stage = data_dir() / f".stage-{app_id}-{os.getpid()}"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        try:
            final = app_dir(app_id)
            binnen = stage / "download.part"
            stap(0, 2)
            som = download(info["url"], binnen, lambda klaar, totaal: stap(100 * klaar / totaal if totaal else 0, 2),
                           sha256=info.get("sha256"), size=info.get("size"))
            stap(0, 3)
            icoon_bestand: Path | None = None
            wmclass = d.get("wmclass", "")
            categorieen = CATEGORIES.get(next(iter(app.get("cat", [])), ""), "Utility;")
            if fmt == "jar":
                with open(binnen, "rb") as f:
                    if f.read(4) != b"PK\x03\x04":
                        raise DirectError("format", "the download is not a .jar")
                naam = re.sub(r"[^A-Za-z0-9._-]", "", d.get("file") or "") or f"{app_id.rsplit('.', 1)[-1]}.jar"
                (stage / "app").mkdir()
                os.replace(binnen, stage / "app" / naam)
                exec_line = f"bugos-jar {_exec_quote(str(final / 'app' / naam))}"
            elif fmt == "appimage":
                (stage / "app").mkdir()
                doel = appimage_from_download(binnen, stage / "app" / f"{app_id}.AppImage")
                os.chmod(doel, 0o755)
                try:
                    import bugos_appimage   # reads the name, window class and icon from the AppImage itself
                    ai = bugos_appimage.lees_info(doel)
                except (ImportError, OSError):
                    ai = {}
                if ai.get("icoon") is not None and _icon_kind(ai["icoon"]):
                    icoon_bestand = Path(ai["icoon"])
                wmclass = wmclass or ai.get("klasse", "")
                if ai.get("categorie"):
                    categorieen = ai["categorie"]
                # bugos-appimage start: without FUSE 2 it unpacks and runs (APPIMAGE_EXTRACT_AND_RUN).
                exec_line = f"bugos-appimage start {_exec_quote(str(final / 'app' / doel.name))} %U"
                if ai.get("tijdelijk"):
                    shutil.rmtree(ai["tijdelijk"], ignore_errors=True)
            else:
                # deb and rpm: unpacked in Python under root/, and started from there. The program runs as you,
                # from your home folder; nothing goes into /usr (read-only on BugOS anyway).
                #
                # Electron apps (Claude Desktop, ChatGPT) bring chrome-sandbox, which a package installs setuid
                # root. _Writer never keeps setuid, and that is fine: Chromium first tries its user-namespace
                # sandbox and only falls back to the setuid helper when unprivileged user namespaces are not
                # allowed. Fedora allows them, so the app keeps its full sandbox. Therefore no --no-sandbox here: it
                # would switch the sandbox off completely, and that is only needed where user namespaces are
                # blocked (some Ubuntu set-ups with AppArmor), which is not BugOS.
                (stage / "root").mkdir()
                if fmt == "deb":
                    extract_deb(binnen, stage / "root")
                else:
                    extract_rpm(binnen, stage / "root")
                binnen.unlink(missing_ok=True)
                pk = inspect_package(stage / "root", d)
                rel = pk["program"].relative_to(stage)
                exec_line = " ".join([_exec_quote(str(final / rel))] + pk["args"])
                icoon_bestand = pk["icon"]
                wmclass = wmclass or pk["wmclass"]
                categorieen = pk["categories"] or categorieen
            stap(70, 3)
            icoon = d.get("icon") or "application-x-executable"
            if icoon_bestand is not None and (ext := _icon_kind(icoon_bestand)):
                shutil.copyfile(icoon_bestand, stage / f"icon{ext}")
                icoon = str(final / f"icon{ext}")
            state = {"id": app_id, "format": fmt, "version": info.get("version"), "version_key": version_key(info),
                     "sha256": som, "url": info["url"], "installed_at": int(time.time()), "exec": exec_line,
                     "icon": icoon, "wmclass": wmclass, "vendor": d.get("vendor", ""),
                     "desktop": str(desktop_path(app_id))}
            (stage / "state.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
            invoer = desktop_entry(app, exec_line, icoon, wmclass, categorieen)
            not_while_open()   # again: it can have been opened during the download
            with _no_interrupt():
                oud = None
                if final.exists() or final.is_symlink():
                    if final.is_symlink() or not final.is_dir():
                        final.unlink()
                    else:
                        oud = data_dir() / f".old-{app_id}-{os.getpid()}"
                        os.rename(final, oud)
                os.rename(stage, final)
                applications_dir().mkdir(parents=True, exist_ok=True)
                starter = desktop_path(app_id)
                nieuw = starter.with_name(starter.name + ".new")
                nieuw.write_text(invoer, encoding="utf-8")
                os.replace(nieuw, starter)
                if oud is not None:
                    shutil.rmtree(oud, ignore_errors=True)
        except OSError as e:
            raise DirectError("space" if e.errno == 28 else "format", str(e)) from None
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(applications_dir())], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
    stap(100, 3)
    return state


def uninstall(app_id: str) -> bool:
    """Remove exactly what install() made: the app's folder and its start menu entry (only when that entry is ours,
    X-BugOS-Direct=<id>). Returns whether anything of it was there."""
    _check_id(app_id)
    was = False
    with _lock():
        starter = desktop_path(app_id)
        if starter.is_file() and not starter.is_symlink() and _read_desktop(starter).get(DESKTOP_KEY) == app_id:
            starter.unlink()
            forget_startup(starter.name)
            was = True
        map_ = app_dir(app_id)
        if map_.is_symlink():
            map_.unlink()
            was = True
        elif map_.is_dir():
            shutil.rmtree(map_)
            was = True
    return was


def check_update(app: dict) -> dict:
    """{'status': 'absent' | 'current' | 'update' | 'unresolved' | 'unknown', 'version': newest or None,
    'installed': installed version or None}. 'unknown': no connection (we do not know)."""
    state = installed_state(app["id"]) if APP_ID.match(str(app.get("id", ""))) else None
    uit = {"status": "absent", "version": None, "installed": (state or {}).get("version")}
    try:
        info = resolve(app)
    except DirectError as e:
        uit["status"] = "unknown" if e.code in ("network", "busy") else "unresolved"
        uit["detail"] = e.detail
        return uit
    uit["version"] = info.get("version")
    if state is not None:
        uit["status"] = "current" if state.get("version_key") == version_key(info) else "update"
    return uit


# ================================================================== Java versions (per user, no root) ===
# The image has one Java, java-25-openjdk (build_files/packages.txt), in the read-only /usr. The Store's Java page
# can put other LTS versions next to it, per user: an Eclipse Temurin JRE from the Adoptium API, checked against
# the sha256 the API gives, unpacked strictly (extract_tar(strict=True): nothing outside, no devices, never setuid)
# into a staging folder and moved in with one rename:
#
#   ~/.local/share/bugos/java/<feature>/          the JAVA_HOME of that version (bin/java, lib/, .bugos-java.json)
#   ~/.config/bugos/java                          the version bugos-jar uses for .jar files (a feature number);
#                                                 missing, or that version gone: the built-in java
#
# The Store runs these through `bugos-store-direct java-install <feature>` (PROGRESS / RESULT / ERROR lines, Cancel
# with SIGTERM), like a direct app. BUGOS_ADOPTIUM_API replaces the API address (the tests use a local server).

JAVA_FEATURES = (8, 11, 17, 21, 25)    # the LTS versions the Store offers
ADOPTIUM_API = "https://api.adoptium.net/v3"
JAVA_STATE = ".bugos-java.json"
JAVA_MAX = 1024 ** 3                   # a JRE download is about 50 MB
JAVA_ARCH = {"x86_64": "x64", "amd64": "x64", "aarch64": "aarch64", "arm64": "aarch64"}


def _check_feature(feature) -> int:
    try:
        n = int(str(feature).strip())
    except ValueError:
        n = -1
    if n not in JAVA_FEATURES:
        raise DirectError("invalid", f"not a Java version the Store offers: {feature!r}")
    return n


def java_root() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "bugos" / "java"


def java_home(feature) -> Path:
    """The folder of an installed Java version (its JAVA_HOME)."""
    return java_root() / str(_check_feature(feature))


def java_binary(feature) -> Path:
    """The java program of an installed version: what you give a launcher that asks for a Java path."""
    return java_home(feature) / "bin" / "java"


def java_config_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "java"


def java_api() -> str:
    return (os.environ.get("BUGOS_ADOPTIUM_API") or ADOPTIUM_API).rstrip("/")


def java_arch() -> str:
    import platform
    arch = JAVA_ARCH.get(platform.machine().lower())
    if arch is None:
        raise DirectError("unresolved", f"no Temurin build for {platform.machine()}")
    return arch


def java_version_tuple(version: str) -> tuple[int, ...]:
    """'17.0.13+11' -> (17, 0, 13, 11); '1.8.0_432-b06' -> (1, 8, 0, 432, 6). For comparing builds of one version."""
    return tuple(int(x) for x in re.findall(r"\d+", version or "")[:8])


def java_feature_of(version: str) -> int | None:
    """The feature (major) number of a Java version string: '25.0.1' -> 25, '1.8.0_432' -> 8."""
    nums = java_version_tuple(version)
    if not nums:
        return None
    return nums[1] if nums[0] == 1 and len(nums) > 1 else nums[0]


def java_resolve(feature) -> dict:
    """The newest Temurin JRE of this version from the Adoptium API: {'feature', 'url', 'sha256', 'size',
    'version'}. Raises DirectError ('unresolved' when the answer is not what we expect, 'network' offline)."""
    feature = _check_feature(feature)
    url = (f"{java_api()}/assets/latest/{feature}/hotspot?architecture={java_arch()}&image_type=jre&os=linux"
           "&vendor=eclipse")
    try:
        data = json.loads(fetch(url).decode("utf-8"))
        first = data[0]
        package = first["binary"]["package"]
        link, checksum, size = package["link"], package["checksum"], package["size"]
        version = first["version"]["openjdk_version"]
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise DirectError("unresolved", f"the Adoptium answer for Java {feature} is not what we expect: {e!r}") from None
    if not _https(link):
        raise DirectError("unresolved", f"not an https address: {link!r}")
    if not isinstance(checksum, str) or not re.fullmatch(r"[0-9A-Fa-f]{64}", checksum):
        raise DirectError("unresolved", f"no sha256 for Java {feature}")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= JAVA_MAX:
        raise DirectError("unresolved", f"an unexpected size for Java {feature}: {size!r}")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9][0-9A-Za-z._+-]{0,60}", version) \
            or java_feature_of(version) != feature:
        raise DirectError("unresolved", f"an unexpected version for Java {feature}: {version!r}")
    return {"feature": feature, "url": link, "sha256": checksum.lower(), "size": size, "version": version}


def java_installed_state(feature) -> dict | None:
    """What is installed of this Java version (its .bugos-java.json, and bin/java is there), or None."""
    try:
        home = java_home(feature)
        state = json.loads((home / JAVA_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError, DirectError):
        return None
    if home.is_symlink() or not isinstance(state, dict) or state.get("feature") != int(feature):
        return None
    java = home / "bin" / "java"
    if not java.is_file() or java.is_symlink():
        return None
    return state


def java_installed() -> dict[int, dict]:
    """Every Java version installed per user: feature -> state."""
    return {f: s for f in JAVA_FEATURES if (s := java_installed_state(f)) is not None}


def _java_home_in(folder: Path) -> Path:
    """The unpacked JRE: Temurin puts everything in one top folder (jdk-17.0.13+11-jre/). It must have bin/java."""
    kandidaten = [folder] + sorted(p for p in folder.iterdir() if p.is_dir() and not p.is_symlink())
    for home in kandidaten:
        java = home / "bin" / "java"
        if java.is_file() and not java.is_symlink() and os.access(java, os.X_OK):
            return home
    raise DirectError("format", "there is no bin/java in the download")


def java_install(feature, progress=None, resolved: dict | None = None) -> dict:
    """Install (or update) a Temurin JRE for this user. progress(percent, step, steps): step 1 asks Adoptium, 2
    downloads, 3 unpacks. Returns the new state. Raises DirectError; then the old version (or nothing) is as it was."""
    feature = _check_feature(feature)

    def stap(p: float, n: int) -> None:
        if progress is not None:
            progress(max(0, min(100, int(p))), n, 3)

    root = java_root()
    with _lock(folder=root):
        _leftovers(root)
        stap(0, 1)
        info = resolved or java_resolve(feature)
        stage = root / f".stage-{feature}-{os.getpid()}"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        try:
            pakket = stage / "download.part"
            stap(0, 2)
            som = download(info["url"], pakket, lambda klaar, totaal: stap(100 * klaar / totaal if totaal else 0, 2),
                           limit=JAVA_MAX, sha256=info["sha256"], size=info["size"])
            stap(0, 3)
            uit = stage / "unpacked"
            with open(pakket, "rb") as f, _unpacked(f) as stroom:
                extract_tar(stroom, uit, strict=True)
            pakket.unlink()
            stap(80, 3)
            home = _java_home_in(uit)
            final = java_home(feature)
            state = {"feature": feature, "version": info["version"], "vendor": "Eclipse Temurin (Adoptium)",
                     "sha256": som, "url": info["url"], "installed_at": int(time.time()),
                     "java": str(final / "bin" / "java")}
            (home / JAVA_STATE).unlink(missing_ok=True)   # never write through something the archive put there
            (home / JAVA_STATE).write_text(json.dumps(state, indent=1), encoding="utf-8")
            with _no_interrupt():
                oud = None
                if final.exists() or final.is_symlink():
                    if final.is_symlink() or not final.is_dir():
                        final.unlink()
                    else:
                        oud = root / f".old-{feature}-{os.getpid()}"
                        os.rename(final, oud)
                os.rename(home, final)
                if oud is not None:
                    shutil.rmtree(oud, ignore_errors=True)
        except OSError as e:
            raise DirectError("space" if e.errno == 28 else "format", str(e)) from None
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    stap(100, 3)
    return state


def java_uninstall(feature) -> bool:
    """Remove a Java version installed per user. Was it the one for .jar files, then that goes back to the built-in
    Java. Returns whether it was there."""
    feature = _check_feature(feature)
    was = False
    with _lock(folder=java_root()):
        home = java_home(feature)
        if home.is_symlink() or home.is_file():
            home.unlink()
            was = True
        elif home.is_dir():
            # Through a rename first: a half-removed folder must never look like an installed version.
            weg = java_root() / f".old-{feature}-{os.getpid()}"
            os.rename(home, weg)
            shutil.rmtree(weg, ignore_errors=True)
            was = True
    if java_choice() == feature:
        java_set_choice(None)
    return was


def java_check(feature) -> dict:
    """{'status': 'absent' | 'current' | 'update' | 'unresolved' | 'unknown', 'version': newest or None,
    'installed': installed version or None}. 'update' only for a newer build than the installed one."""
    feature = _check_feature(feature)
    state = java_installed_state(feature)
    uit = {"status": "absent", "version": None, "installed": (state or {}).get("version")}
    try:
        info = java_resolve(feature)
    except DirectError as e:
        uit["status"] = "unknown" if e.code in ("network", "busy") else "unresolved"
        uit["detail"] = e.detail
        return uit
    uit["version"] = info["version"]
    if state is not None:
        nieuw, oud = java_version_tuple(info["version"]), java_version_tuple(state.get("version", ""))
        newer = nieuw > oud if nieuw and oud else info["version"] != state.get("version")
        uit["status"] = "update" if newer else "current"
    return uit


def java_choice() -> int | None:
    """The Java version chosen for .jar files (~/.config/bugos/java), or None: the built-in one. Only the number;
    whether it is still installed is for the caller (bugos-jar falls back to the built-in java)."""
    try:
        tekst = (java_config_path().read_text(encoding="utf-8")[:64].splitlines() or [""])[0].strip()
    except (OSError, ValueError):
        return None
    return int(tekst) if tekst.isdigit() and int(tekst) in JAVA_FEATURES else None


def java_set_choice(feature) -> None:
    """Choose the Java for .jar files: a feature number, or None for the built-in one (the file goes)."""
    pad = java_config_path()
    if feature is None:
        pad.unlink(missing_ok=True)
        return
    feature = _check_feature(feature)
    pad.parent.mkdir(parents=True, exist_ok=True)
    nieuw = pad.with_name(pad.name + ".new")
    nieuw.write_text(f"{feature}\n", encoding="utf-8")
    os.replace(nieuw, pad)


_BUILTIN_JAVA: dict = {}


def builtin_java(command: str = "java", run: bool = True) -> dict | None:
    """The Java that comes with BugOS: {'path' (as found on PATH), 'home', 'version' ('25.0.1'), 'feature' (25)},
    or None when it is not there. Read from the 'release' file next to bin/ (no program started, so fine on the UI
    thread); only when that is missing, and run is True, from `java -version` (up to a few seconds: the Store does
    that in the background). Remembered per real path, so asking again costs nothing."""
    pad = shutil.which(command)
    if not pad:
        return None
    echt = os.path.realpath(pad)
    try:
        sleutel = (pad, echt, os.stat(echt).st_mtime_ns)
    except OSError:
        return None
    if _BUILTIN_JAVA.get("key") == sleutel:
        return dict(_BUILTIN_JAVA["value"])
    home = Path(echt).parent.parent
    versie = ""
    try:
        m = re.search(r'^JAVA_VERSION="([^"\n]{1,60})"', (home / "release").read_text(errors="replace")[:20000],
                      re.MULTILINE)
        versie = m.group(1) if m else ""
    except OSError:
        pass
    if not versie and not run:
        return {"path": pad, "home": str(home), "version": "", "feature": None}   # not remembered: ask again
    if not versie:
        try:
            p = subprocess.run([pad, "-version"], capture_output=True, text=True, timeout=5,
                               check=False, env={**os.environ, "JAVA_TOOL_OPTIONS": ""})
            m = re.search(r'version "([^"\n]{1,60})"', p.stderr + p.stdout)
            versie = m.group(1) if m else ""
        except (OSError, subprocess.SubprocessError):
            pass
    uit = {"path": pad, "home": str(home), "version": versie, "feature": java_feature_of(versie)}
    _BUILTIN_JAVA.update(key=sleutel, value=uit)
    return dict(uit)


# =============================================================================== the program (CLI) ===

def parse_progress(text: str) -> tuple[int, int, int] | None:
    """The last 'PROGRESS <percent> <step> <steps>' line the program wrote, as (percent, step, steps): the same
    shape as the Store's flatpak_voortgang, so the queue shows 'step 2 of 3, 45%' for both."""
    for regel in reversed(text.splitlines()):
        m = re.fullmatch(r"PROGRESS (\d{1,3}) (\d) (\d)", regel.strip())
        if m:
            return int(m.group(1)), int(m.group(2)), int(m.group(3))
    return None


def parse_result(text: str) -> tuple[str, str]:
    """('ok', version) or (error code, detail) from the last RESULT/ERROR line; ('failed', '') without one."""
    for regel in reversed(text.splitlines()):
        regel = regel.strip()
        if regel.startswith("RESULT ok"):
            return "ok", regel[len("RESULT ok"):].strip()
        if regel.startswith("ERROR "):
            code, _, detail = regel[len("ERROR "):].partition(" ")
            return code, detail
    return "failed", ""


def _cancel(_signum, _frame) -> None:
    raise DirectError("cancelled", "stopped")


def java_main(args: list[str]) -> int:
    """The Java commands of bugos-store-direct (see java_install): java-install <feature> | java-remove <feature> |
    java-check [<feature>...] | java-list."""
    wat = args[0]
    if wat == "java-list":
        for f, state in sorted(java_installed().items()):
            print(f"{f}\t{state.get('version') or ''}\t{java_binary(f)}")
        return 0
    if wat == "java-check":
        try:
            features = [_check_feature(f) for f in args[1:]] or sorted(java_installed())
        except DirectError as e:
            print(f"ERROR {e.code} {e.detail}".rstrip(), flush=True)
            return 1
        print(json.dumps({str(f): java_check(f) for f in features}), flush=True)
        return 0
    if len(args) != 2:
        print(main.__doc__, file=sys.stderr)
        return 2
    try:
        if wat == "java-remove":
            java_uninstall(args[1])
            print("RESULT ok", flush=True)
            return 0
        state = java_install(args[1], lambda p, s, n: print(f"PROGRESS {p} {s} {n}", flush=True))
        print(f"RESULT ok {state.get('version') or ''}".rstrip(), flush=True)
        return 0
    except DirectError as e:
        print(f"ERROR {e.code} {e.detail}".rstrip(), flush=True)
        return 3 if e.code == "cancelled" else 1
    except KeyboardInterrupt:
        print("ERROR cancelled", flush=True)
        return 3


JAVA_COMMANDS = ("java-install", "java-remove", "java-check", "java-list")


def main(args: list[str]) -> int:
    """bugos-store-direct install <id> | remove <id> | resolve <id> | check [<id>...] | update-all | list |
    java-install <feature> | java-remove <feature> | java-check [<feature>...] | java-list | deb-check <file>"""
    if args[:1] == ["deb-check"] and len(args) == 2:
        print(deb_problem(Path(args[1])))
        return 0
    if not args or args[0] not in ("install", "remove", "resolve", "check", "update-all", "list") + JAVA_COMMANDS:
        print(main.__doc__, file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, _cancel)
    wat = args[0]
    if wat in JAVA_COMMANDS:
        return java_main(args)
    try:
        catalog = load_catalog()
    except (OSError, ValueError) as e:
        print(f"ERROR invalid cannot read the catalogue: {e}", flush=True)
        return 1
    if wat == "list":
        for i in sorted(installed_ids()):
            print(f"{i}\t{(installed_state(i) or {}).get('version') or ''}")
        return 0
    if wat == "check":
        ids = args[1:] or sorted(installed_ids())
        uit = {i: check_update(a) for i in ids if (a := find_app(catalog, i)) is not None and is_direct(a)}
        print(json.dumps(uit), flush=True)
        return 0
    if wat == "update-all":
        fout = 0
        for a in direct_apps(catalog):
            if installed_state(a["id"]) is None:
                continue
            try:
                info = resolve(a)
                if installed_state(a["id"]).get("version_key") == version_key(info):
                    continue
                with _lock(wait=False):
                    pass   # the Store is busy with direct apps: then not now (tomorrow again)
                install(a, resolved=info)
                print(f"updated {a['id']} to {info.get('version') or 'the newest version'}", flush=True)
            except DirectError as e:
                print(f"{a['id']}: {e}", file=sys.stderr, flush=True)
                fout += e.code not in ("unresolved", "busy", "open")   # those: the next time again
        return 1 if fout else 0
    if len(args) != 2:
        print(main.__doc__, file=sys.stderr)
        return 2
    app = find_app(catalog, args[1])
    try:
        if app is None or not is_direct(app):
            raise DirectError("invalid", f"{args[1]} is not a direct app of the Store")
        if wat == "remove":
            uninstall(app["id"])
            print("RESULT ok", flush=True)
            return 0
        if wat == "resolve":
            # Where the newest download is, without downloading it (the weekly image build uses it as a smoke check).
            print(json.dumps(resolve(app)), flush=True)
            return 0
        state = install(app, lambda p, s, n: print(f"PROGRESS {p} {s} {n}", flush=True))
        print(f"RESULT ok {state.get('version') or ''}".rstrip(), flush=True)
        return 0
    except DirectError as e:
        print(f"ERROR {e.code} {e.detail}".rstrip(), flush=True)
        return 3 if e.code == "cancelled" else 1
    except KeyboardInterrupt:
        print("ERROR cancelled", flush=True)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
