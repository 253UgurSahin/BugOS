#!/usr/bin/env python3
"""Test of the 'direct' apps in the BugOS Store: apps that are not on Flathub and come straight from their maker
(bugos_store_direct.py, bugos-store-direct, and their place in bugos-store).

What we check, without internet: a local HTTPS server (a self-signed certificate made here with openssl, trusted
through SSL_CERT_FILE) plays the vendors, and a GnuPG key made here plays the vendor key:
  - the real catalogue: every direct and built-in entry is valid (https only, known format and resolver, a pinned
    fingerprint for apt/rpm-md, a BugOS icon that exists in the theme), Claude Desktop's apt facts, ChatGPT's
    rpm-md and Perplexity's apt facts, Java is built in; the new Flathub apps are not there twice;
  - versions compare like dpkg and rpm; the fingerprint of a key is computed like gpg does;
  - apt: InRelease must be signed by the pinned key (gpgv), Packages must match InRelease, the .deb must match
    Packages; the newest version wins; a key that is missing is fetched and checked against its fingerprint;
  - a .deb (built here: ar + data.tar.xz) is unpacked in Python: nothing outside the app folder, absolute links
    re-rooted, no setuid (Electron's chrome-sandbox), the program found through the package's own .desktop file,
    its icon and StartupWMClass used; an .rpm (lead, headers, gzip cpio) the same way, from a signed rpm-md repo;
  - a .jar from a JSON answer: started with bugos-jar, a BugOS icon; uninstall removes exactly our files;
  - an AppImage inside a .zip, recognised by its magic bytes and not by its name;
  - the 'github' resolver (r2modman): exactly one matching asset of the latest release, from the project's own
    release URL, checked against GitHub's sha256 digest; every failure (no or two matches, no digest, a prerelease,
    a rate limit) is 'unresolved' with one journal line, no connection is 'network';
  - update detection (a newer version, a changed download), and every resolver failure ends in 'unresolved' (the
    Store then offers the download page), never in a fake install;
  - the program bugos-store-direct: PROGRESS / RESULT / ERROR lines, and Cancel (SIGTERM) leaves nothing behind;
  - the Store itself: a direct app installs, opens, updates and is removed through the queue, says 'Downloaded
    from <vendor> (not from Flathub)', shows 'Download page' when it cannot get the app, and Java is 'Built in'.

Nothing on your computer changes: a temporary home folder, a server on localhost, no real downloads.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_store_direct.py
"""

from __future__ import annotations

import gzip
import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import lzma
import os
import shutil
import signal
import ssl
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
DATA = ROOT / "system_files" / "usr" / "share" / "bugos"
THEME = ROOT / "system_files" / "usr" / "share" / "icons" / "BugOS" / "apps" / "scalable"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-store-direct-test-"))
HOME = TMP / "home"
(HOME / ".config").mkdir(parents=True)
FAKE = TMP / "fake-bin"
FAKE.mkdir()
KEYS = TMP / "image-keys"   # stands in for /usr/share/bugos/keys
KEYS.mkdir()
CATALOG_FILE = TMP / "store.json"
for _weg in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD",
             "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_weg, None)
os.environ.update({
    "HOME": str(HOME), "XDG_DATA_HOME": str(HOME / ".local" / "share"), "XDG_CONFIG_HOME": str(HOME / ".config"),
    "XDG_CACHE_HOME": str(TMP / "cache"), "BUGOS_APPSTREAM": str(TMP / "appstream"), "LC_ALL": "en_US.UTF-8",
    "BUGOS_MEERDERE": "1", "BUGOS_WINKEL_GEEN_VERVERS": "1", "BUGOS_DIRECT_KEYS": str(KEYS),
    "BUGOS_STORE_CATALOG": str(CATALOG_FILE), "NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1",
    "PYTHONPATH": str(PY), "PATH": f"{FAKE}:/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
})

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


def skip(what: str) -> None:
    print("SKIP  " + what, flush=True)


import bugos_store_direct as d  # noqa: E402

# ======================================================================== 1. the real catalogue ===
REAL = json.loads((DATA / "store.json").read_text(encoding="utf-8"))
_apps = REAL["apps"]
_ids = [a["id"] for a in _apps]
_special = [a for a in _apps if d.is_direct(a) or d.is_builtin(a)]
_problems = {a["id"]: d.problems(a) for a in _special if d.problems(a)}
check(not _problems and len(_ids) == len(set(_ids)),
      f"catalogue: every direct and built-in entry is valid, every id once ({_problems})")
_by = {a["id"]: a for a in _apps}
_cats = {c["id"] for c in REAL["categorieen"]}
_claude = _by.get("com.anthropic.Claude", {})
_r = _claude.get("direct", {}).get("resolver", {})
check(_claude.get("direct", {}).get("format") == "deb" and _r.get("type") == "apt"
      and _r.get("repo") == "https://downloads.claude.ai/claude-desktop/apt/stable" and _r.get("suite") == "stable"
      and _r.get("component") == "main" and _r.get("package") == "claude-desktop"
      and _r.get("key_url") == "https://downloads.claude.ai/claude-desktop/key.asc"
      and _r.get("fingerprint") == "31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"
      and _claude["direct"].get("page") == "https://claude.com/download",
      "catalogue: Claude Desktop is the official .deb from Anthropic's apt repository, key pinned by fingerprint")
_about = json.dumps(_claude.get("direct", {}).get("about", {}))
check("Cowork" in _about and all(w in _about for w in ("Pro", "Max", "Team", "Enterprise", "qemu-system-x86",
                                                          "ovmf", "virtiofsd")) and "beta" in _claude.get("en", ""),
      "catalogue: Claude Desktop says it is a beta, which plans Claude Code and Cowork need, and Cowork does not work")
_gpt = _by.get("com.openai.ChatGPT", {})
_r = _gpt.get("direct", {}).get("resolver", {})
_key = DATA / "keys" / str(_r.get("key", "-"))
check(_gpt.get("direct", {}).get("format") == "rpm" and _r.get("type") == "rpmmd"
      and _r.get("repo") == "https://persistent.oaistatic.com/codex-app-prod/linux/rpm/x86_64"
      and _r.get("package") == "chatgpt" and _r.get("arch") == "x86_64"
      and _r.get("fingerprint") == "3BFA0E4AE8B8CC16A2D9BA684A3B4A566C4660E4"
      and _key.is_file() and d.key_fingerprint(_key.read_bytes()) == _r["fingerprint"]
      and not d.fallback_only(_gpt),
      "catalogue: ChatGPT Desktop is the official .rpm from OpenAI's signed rpm-md repository; its key (only shipped "
      "inside OpenAI's package, no public URL) is in the image and has the pinned fingerprint")
_ppx = _by.get("ai.perplexity.Perplexity", {})
_r = _ppx.get("direct", {}).get("resolver", {})
check(_ppx.get("direct", {}).get("format") == "deb" and _r.get("type") == "apt"
      and _r.get("repo") == "https://packages.perplexity.ai/deb" and _r.get("suite") == "stable"
      and _r.get("component") == "main" and _r.get("package") == "perplexity"
      and _r.get("key_url") == "https://packages.perplexity.ai/perplexity.gpg"
      and _r.get("fingerprint") == "5CE6FE16BD533152E64EFD93C751F9CAC952A583" and "ai" in _ppx.get("cat", []),
      "catalogue: Perplexity is the official .deb from Perplexity's apt repository, key pinned by fingerprint")
_tech, _cf = _by.get("net.technicpack.Launcher", {}), _by.get("com.curseforge.CurseForge", {})
check(_tech.get("direct", {}).get("format") == "jar"
      and _tech["direct"]["resolver"] == {"type": "json", "url": "https://api.technicpack.net/launcher/version/stable4"}
      and _cf.get("direct", {}).get("format") == "appimage"
      and _cf["direct"]["resolver"].get("url") == "https://curseforge.overwolf.com/downloads/curseforge-latest-linux.zip"
      and "gamen" in _tech.get("cat", []) and "gamen" in _cf.get("cat", []),
      "catalogue: Technic Launcher (.jar from the Technic API) and CurseForge (AppImage in a zip) under Gaming")
_java = _by.get("org.openjdk.Java", {})
check(d.is_builtin(_java) and _java["builtin"].get("command") == "java" and "gamen" in _java.get("cat", []),
      "catalogue: Java is a built-in entry (the java command), under Gaming")
_icons = sorted({(a.get("direct") or a.get("builtin"))["icon"] for a in _special})
_no_icon = [i for i in _icons if not (THEME / f"{i}.svg").is_file()]
check(not _no_icon, f"catalogue: every BugOS icon of a direct or built-in app is in the theme ({_icons}, missing {_no_icon})")
check(all(set(a["cat"]) <= _cats and "aanbevolen" not in a["cat"] for a in _special),
      "catalogue: direct apps are in existing subjects, and not on the first page (those install with one click)")
_wanted = {"com.modrinth.ModrinthApp", "com.mojang.Minecraft", "com.heroicgameslauncher.hgl", "net.lutris.Lutris",
           "com.usebottles.bottles", "net.davidotek.pupgui2", "com.discordapp.Discord", "com.spotify.Client",
           "com.obsproject.Studio"}
check(_wanted <= set(_ids) and len(_ids) >= 120,
      f"catalogue: the gaming and everyday apps are there ({sorted(_wanted - set(_ids))}, {len(_ids)} apps)")

# ======================================================================== 2. versions and keys ===
_dpkg = [("1.0", "1.0", 0), ("1.0-1", "1.0-2", -1), ("1:0.9", "2.0", 1), ("1.0~rc1", "1.0", -1),
         ("0.10.2", "0.9.9", 1), ("1.0", "1.0+b1", -1), ("2.1.0", "2.1", 1)]
check(all((d.dpkg_compare(a, b) > 0) - (d.dpkg_compare(a, b) < 0) == e for a, b, e in _dpkg),
      "versions: compared like dpkg (epochs, revisions, '~' first)")
_rpm = [("1.0", "1.0", 0), ("1.10", "1.9", 1), ("1.0~rc1", "1.0", -1), ("1.0^git1", "1.0", 1),
        ("1.0^git1", "1.0.1", -1), ("2.0a", "2.0", 1), ("a", "1", -1)]
check(all((d.rpm_vercmp(a, b) > 0) - (d.rpm_vercmp(a, b) < 0) == e for a, b, e in _rpm)
      and d.rpm_compare(("1", "0.1", "1"), ("0", "9.9", "1")) > 0,
      "versions: compared like rpm ('~' before, '^' after, epochs)")

GPG = shutil.which("gpg") and shutil.which("gpgv")
GNUPG = TMP / "gnupg"
GNUPG.mkdir(mode=0o700)


def gpg(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["gpg", "--homedir", str(GNUPG), "--batch", "--yes", "--pinentry-mode", "loopback",
                           "--passphrase", "", *args], input=data, capture_output=True, check=True, timeout=120).stdout


def make_key(uid: str) -> tuple[bytes, str]:
    gpg("--quick-gen-key", uid, "ed25519", "sign", "never")
    armored = gpg("--armor", "--export", uid)
    fpr = next(r.split(":")[9] for r in gpg("--with-colons", "--fingerprint", uid).decode().splitlines()
               if r.startswith("fpr:"))
    return armored, fpr


if GPG:
    VENDOR_KEY, VENDOR_FPR = make_key("BugOS Test Vendor <vendor@example.invalid>")
    OTHER_KEY, OTHER_FPR = make_key("Someone Else <other@example.invalid>")
    check(d.key_fingerprint(VENDOR_KEY) == VENDOR_FPR and d.key_fingerprint(d.dearmor(VENDOR_KEY)) == VENDOR_FPR
          and d._gpg_fingerprint(d.dearmor(VENDOR_KEY)) == VENDOR_FPR,
          f"keys: the fingerprint is computed like gpg does, armored and binary ({VENDOR_FPR})")
    _both = VENDOR_KEY + b"\n" + OTHER_KEY
    try:
        d.pinned_keyring(OTHER_KEY, VENDOR_FPR)
        _wrong = False
    except d.DirectError as e:
        _wrong = e.code == "signature"
    _ring = d.pinned_keyring(_both, VENDOR_FPR)
    check(_wrong and d.key_fingerprint(_ring) == VENDOR_FPR and OTHER_FPR not in
          gpg("--with-colons", "--show-keys", data=_ring).decode(),
          "keys: a key with another fingerprint is refused; extra keys in the file are dropped from the keyring")
else:
    skip("gpg/gpgv are not here: the signature checks are not tested")
    VENDOR_KEY, VENDOR_FPR = b"", "0" * 40


# ======================================================================== 3. a local HTTPS server ===
CERT, KEYFILE = TMP / "cert.pem", TMP / "key.pem"
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(KEYFILE), "-out", str(CERT),
                "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
               capture_output=True, check=True, timeout=120)
os.environ["SSL_CERT_FILE"] = str(CERT)
ROUTES: dict[str, object] = {}   # path -> bytes, or (status, headers, bytes), or a callable(handler)
HITS: list[str] = []


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a) -> None:
        pass

    def answer(self, body: bool) -> None:
        HITS.append(self.path)
        route = ROUTES.get(self.path)
        if callable(route):
            route(self)
            return
        if route is None:
            status, headers, data = 404, {}, b"not here"
        elif isinstance(route, tuple):
            status, headers, data = route
        else:
            status, headers, data = 200, {}, route
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if body:
            self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        self.answer(True)

    def do_HEAD(self) -> None:  # noqa: N802
        self.answer(False)


_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
_ctx.load_cert_chain(str(CERT), str(KEYFILE))
SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
SERVER.socket = _ctx.wrap_socket(SERVER.socket, server_side=True)
SERVER.daemon_threads = True
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
BASE = f"https://localhost:{SERVER.server_address[1]}"

ROUTES["/hello"] = b"hello"
ROUTES["/moved"] = (302, {"Location": f"{BASE}/hello"}, b"")
ROUTES["/to-http"] = (302, {"Location": "http://localhost/hello"}, b"")


def code_of(fn) -> str:
    try:
        fn()
    except d.DirectError as e:
        return e.code
    return "ok"


check(d.fetch(f"{BASE}/hello") == b"hello" and d.fetch(f"{BASE}/moved") == b"hello",
      "https: fetching works, and a redirect to https is followed")
check(code_of(lambda: d.fetch(f"{BASE}/to-http")) == "unresolved"
      and code_of(lambda: d.fetch("http://localhost/hello")) == "unresolved"
      and code_of(lambda: d.fetch(f"{BASE}/nothing")) == "unresolved"
      and code_of(lambda: d.fetch("https://localhost:1/x")) == "network",
      "https: plain http (also after a redirect) is refused, a 404 is 'unresolved', no server is 'network'")


def cut_off(data: bytes, sent: int, chunked: bool = False):
    """A route whose connection ends after `sent` bytes, while the server said that all of `data` comes."""
    def route(handler) -> None:
        handler.send_response(200)
        handler.send_header(*(("Transfer-Encoding", "chunked") if chunked else ("Content-Length", str(len(data)))))
        handler.end_headers()
        if handler.command == "GET":
            handler.wfile.write((f"{len(data):x}\r\n".encode() if chunked else b"") + data[:sent])
        handler.close_connection = True
    return route


def outcome(fn) -> str:
    """Like code_of, but another exception (a crash of the program) is its name instead of the end of this test."""
    try:
        return code_of(fn)
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


# A connection that ends too early (B048) is 'network', whatever way the server announced the size.
ROUTES["/half"] = cut_off(b"hello" * 100, 40)
ROUTES["/half-chunked"] = cut_off(b"hello" * 100, 40, chunked=True)
ROUTES["/not-http"] = lambda handler: handler.wfile.write(b"what?\r\n\r\n")
_cut = {p: (outcome(lambda p=p: d.fetch(BASE + p)), outcome(lambda p=p: d.download(BASE + p, TMP / "half")))
        for p in ("/half", "/half-chunked", "/not-http")}
check(all(x == ("network", "network") for x in _cut.values()),
      f"https: an answer that stops half-way, or is no answer, is 'network' ({_cut})")


# ======================================================================== 4. packages built here ===
ELF = b"\x7fELF\x02\x01\x01" + b"\x00" * 57
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
APPIMAGE = b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 200


def tar_bytes(entries: list[tuple], comp: str = "xz") -> bytes:
    """entries: (name, kind, data_or_target, mode). kind: f (file), d (dir), l (symlink), h (hard link)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=f"w:{comp}" if comp else "w") as tar:
        for name, kind, data, mode in entries:
            info = tarfile.TarInfo(name)
            info.mode = mode
            if kind == "d":
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif kind == "l":
                info.type, info.linkname = tarfile.SYMTYPE, data
                tar.addfile(info)
            elif kind == "h":
                info.type, info.linkname = tarfile.LNKTYPE, data
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def ar_bytes(members: list[tuple[str, bytes]]) -> bytes:
    out = b"!<arch>\n"
    for name, data in members:
        out += f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode() + data
        out += b"\n" if len(data) % 2 else b""
    return out


DESKTOP = (b"[Desktop Entry]\nType=Application\nName=Test App\nExec=/usr/bin/testapp %U\nIcon=testapp\n"
           b"StartupWMClass=TestApp\nCategories=Utility;Chat;\n")
PAYLOAD = [
    ("./", "d", None, 0o755),
    ("./opt/", "d", None, 0o755),
    ("./opt/TestApp/", "d", None, 0o755),
    ("./opt/TestApp/testapp", "f", ELF, 0o755),
    ("./opt/TestApp/chrome-sandbox", "f", ELF, 0o4755),
    ("./opt/TestApp/out", "l", "../../../../../../../etc/passwd", 0o777),
    ("./usr/bin/testapp", "l", "/opt/TestApp/testapp", 0o777),
    ("./usr/share/applications/testapp.desktop", "f", DESKTOP, 0o644),
    ("./usr/share/icons/hicolor/48x48/apps/testapp.png", "f", PNG + b"small", 0o644),
    ("./usr/share/icons/hicolor/256x256/apps/testapp.png", "f", PNG + b"big", 0o644),
    ("./usr/share/doc/testapp/copy", "h", "./usr/share/applications/testapp.desktop", 0o644),
    ("../../evil-relative", "f", b"evil", 0o644),
    ("/tmp/evil-absolute-bugos-test", "f", b"evil", 0o644),
]


def deb_bytes(version: str, comp: str = "xz", payload=None) -> bytes:
    control = tar_bytes([("./control", "f", f"Package: testapp\nVersion: {version}\n".encode(), 0o644)], "gz")
    data = tar_bytes(payload or PAYLOAD, comp)
    name = {"xz": "data.tar.xz", "gz": "data.tar.gz", "": "data.tar"}[comp]
    return ar_bytes([("debian-binary", b"2.0\n"), ("control.tar.gz", control), (name, data)])


def cpio_entry(name: str, mode: int, data: bytes = b"", ino: int = 1, nlink: int = 1) -> bytes:
    fields = [ino, mode, 0, 0, nlink, 0, len(data), 0, 0, 0, 0, len(name) + 1, 0]
    out = ("070701" + "".join(f"{v:08X}" for v in fields)).encode() + name.encode() + b"\x00"
    out += b"\x00" * (-len(out) % 4) + data
    return out + b"\x00" * (-len(out) % 4)


def rpm_bytes(entries: list[bytes]) -> bytes:
    """A minimal .rpm: the lead, an empty signature header and header, and a gzip cpio payload."""
    lead = b"\xed\xab\xee\xdb\x03\x00\x00\x00\x00\x01" + b"testapp".ljust(66, b"\x00") + b"\x00\x01\x00\x05" + b"\x00" * 16
    header = b"\x8e\xad\xe8\x01" + b"\x00" * 4 + struct.pack(">II", 0, 0)
    cpio = b"".join(entries) + cpio_entry("TRAILER!!!", 0)
    return lead + header + header + gzip.compress(cpio)


# ---- extracting a .deb in Python
_deb = TMP / "testapp.deb"
_deb.write_bytes(deb_bytes("1.2.0"))
_root = TMP / "unpacked-deb"
_w = d.extract_deb(_deb, _root)
_sandbox = _root / "opt/TestApp/chrome-sandbox"
_link = _root / "usr/bin/testapp"
check((_root / "opt/TestApp/testapp").is_file() and os.access(_root / "opt/TestApp/testapp", os.X_OK)
      and _sandbox.is_file() and not _sandbox.stat().st_mode & (stat.S_ISUID | stat.S_ISGID),
      "deb: data.tar.xz unpacked in Python; the program is executable, chrome-sandbox is never setuid")
check(_link.is_symlink() and not os.readlink(_link).startswith("/") and _link.resolve() == (_root / "opt/TestApp/testapp").resolve(),
      f"deb: an absolute link (/usr/bin -> /opt) is re-rooted into the app folder ({os.readlink(_link) if _link.is_symlink() else '-'})")
check(not (_root / "opt/TestApp/out").exists() and not (TMP / "evil-relative").exists()
      and not Path("/tmp/evil-absolute-bugos-test").exists() and not (_root.parent / "evil-relative").exists()
      and (_root / "tmp/evil-absolute-bugos-test").is_file() is True
      and (_root / "usr/share/doc/testapp/copy").read_bytes() == DESKTOP,
      f"deb: nothing lands outside the folder ('..', a link outside: skipped; '/x' stays inside), hard links work "
      f"({_w.skipped})")
_info = d.inspect_package(_root, {})
check(_info["program"] == _root / "opt/TestApp/testapp" and _info["args"] == ["%U"] and _info["wmclass"] == "TestApp"
      and _info["icon"] == _root / "usr/share/icons/hicolor/256x256/apps/testapp.png"
      and _info["categories"] == "Utility;Chat;",
      f"deb: the program (through the link), the biggest icon, StartupWMClass and categories come from the package ({_info})")
# A launcher script with fixed paths (/usr/lib/...) is replaced by the program it starts.
_script_root = TMP / "unpacked-script"
d.extract_tar(io.BytesIO(tar_bytes([
    ("./usr/lib/scriptapp/scriptapp", "f", ELF, 0o755),
    ("./usr/bin/scriptapp", "f", b"#!/bin/sh\nexec /usr/lib/scriptapp/scriptapp \"$@\"\n", 0o755),
    ("./usr/share/applications/s.desktop", "f", b"[Desktop Entry]\nName=S\nExec=scriptapp --flag %F\n", 0o644)], "")),
    _script_root)
_s = d.inspect_package(_script_root, {})
check(_s["program"] == _script_root / "usr/lib/scriptapp/scriptapp" and _s["args"] == ["--flag", "%F"],
      f"deb: a start script with fixed /usr/lib paths is replaced by the program it starts ({_s['program']})")
# A link target that only leaves the folder through links made earlier (jre/s -> ".", then jre/esc ->
# "s/s/s/../../../..") is skipped; a vendor link like legal/x/LICENSE -> ../java.base/LICENSE still works.
_esc_root = TMP / "unpacked-esc"
_ew = d.extract_tar(io.BytesIO(tar_bytes([
    ("./jre/s", "l", ".", 0o777),
    ("./jre/esc", "l", "s/s/s/../../../..", 0o777),
    ("./jre/abs", "l", "/jre/s/s/../../..", 0o777),
    ("./legal/java.base/LICENSE", "f", b"gpl", 0o644),
    ("./legal/java.desktop/LICENSE", "l", "../java.base/LICENSE", 0o777)], "")), _esc_root)
_outside = [str(p.relative_to(_esc_root)) for p in _esc_root.rglob("*") if p.is_symlink()
            and os.path.commonpath([os.path.realpath(_esc_root), os.path.realpath(p)]) != os.path.realpath(_esc_root)]
check(not _outside and (_esc_root / "legal/java.desktop/LICENSE").read_bytes() == b"gpl",
      f"tar: a link through links made earlier never leads outside; a vendor '../' link inside still works "
      f"(outside: {_outside}, skipped: {_ew.skipped})")
_gz_root = TMP / "unpacked-gz"
_debgz = TMP / "gz.deb"
_debgz.write_bytes(deb_bytes("1.0", "gz"))
d.extract_deb(_debgz, _gz_root)
check((_gz_root / "opt/TestApp/testapp").is_file(), "deb: data.tar.gz works too")
_has_zstd = False
try:
    from compression import zstd as _zstd_mod  # noqa: F401
    _has_zstd = True
except ImportError:
    try:
        import zstandard  # noqa: F401
        _has_zstd = True
    except ImportError:
        _has_zstd = bool(shutil.which("zstd") or shutil.which("unzstd"))
if _has_zstd and shutil.which("zstd"):
    _plain = tar_bytes(PAYLOAD[:4], "")
    _zst = subprocess.run(["zstd", "-q", "-c"], input=_plain, capture_output=True, check=True).stdout
    _debz = TMP / "z.deb"
    _debz.write_bytes(ar_bytes([("debian-binary", b"2.0\n"), ("data.tar.zst", _zst)]))
    d.extract_deb(_debz, TMP / "unpacked-zst")
    check((TMP / "unpacked-zst/opt/TestApp/testapp").is_file(), "deb: data.tar.zst works (a zstd decoder is here)")
else:
    _debz = TMP / "z.deb"
    _debz.write_bytes(ar_bytes([("debian-binary", b"2.0\n"), ("data.tar.zst", b"\x28\xb5\x2f\xfd" + b"\x00" * 20)]))
    check(code_of(lambda: d.extract_deb(_debz, TMP / "unpacked-zst")) == "format",
          "deb: without any zstd decoder, a data.tar.zst is a clear 'format' error (no crash)")
(TMP / "hello.txt").write_bytes(b"not a deb")
check(code_of(lambda: d.extract_deb(TMP / "hello.txt", TMP / "x")) == "format",
      "deb: a file that is not an ar archive is a 'format' error")

# ---- extracting an .rpm in Python
_rpm_entries = [
    cpio_entry("./opt/RpmApp", 0o040755),
    cpio_entry("./opt/RpmApp/rpmapp", 0o100755, ELF),
    cpio_entry("./opt/RpmApp/chrome-sandbox", 0o104755, ELF),
    cpio_entry("./usr/bin/rpmapp", 0o120777, b"/opt/RpmApp/rpmapp"),
    cpio_entry("./usr/share/applications/rpmapp.desktop", 0o100644,
               b"[Desktop Entry]\nName=Rpm App\nExec=rpmapp %U\nIcon=/opt/RpmApp/icon.png\n"),
    cpio_entry("./opt/RpmApp/icon.png", 0o100644, PNG),
    cpio_entry("./opt/RpmApp/a", 0o100644, b"", ino=7, nlink=2),
    cpio_entry("./opt/RpmApp/b", 0o100644, b"shared", ino=7, nlink=2),
    cpio_entry("../evil-rpm", 0o100644, b"evil"),
]
_rpm = TMP / "rpmapp.rpm"
_rpm.write_bytes(rpm_bytes(_rpm_entries))
_rroot = TMP / "unpacked-rpm"
d.extract_rpm(_rpm, _rroot)
_ri = d.inspect_package(_rroot, {})
check(_ri["program"] == _rroot / "opt/RpmApp/rpmapp" and _ri["icon"] == _rroot / "opt/RpmApp/icon.png"
      and (_rroot / "opt/RpmApp/a").read_bytes() == b"shared" == (_rroot / "opt/RpmApp/b").read_bytes()
      and not (_rroot / "opt/RpmApp/chrome-sandbox").stat().st_mode & stat.S_ISUID
      and not (TMP / "evil-rpm").exists(),
      "rpm: lead and headers skipped, the gzip cpio payload unpacked in Python (links, hard links, no setuid, "
      "nothing outside)")

# ---- an AppImage in a zip, by magic bytes
_zip = TMP / "cf.zip"
with zipfile.ZipFile(_zip, "w") as z:
    z.writestr("readme.txt", "hello")
    z.writestr("looks-like.AppImage", "not an AppImage at all, only the name")
    z.writestr("dir/curseforge-1.0.bin", APPIMAGE)
_out = d.appimage_from_download(_zip, TMP / "picked.AppImage")
check(_out.read_bytes() == APPIMAGE, "AppImage: the one inside a .zip is found by its magic bytes, not by its name")
_plain_ai = TMP / "plain-download"
_plain_ai.write_bytes(APPIMAGE)
check(d.appimage_from_download(_plain_ai, TMP / "plain.AppImage").read_bytes() == APPIMAGE,
      "AppImage: a plain AppImage download is taken as it is")
_zip2 = TMP / "none.zip"
with zipfile.ZipFile(_zip2, "w") as z:
    z.writestr("x.AppImage", "text")
check(code_of(lambda: d.appimage_from_download(_zip2, TMP / "n.AppImage")) == "format"
      and code_of(lambda: d.appimage_from_download(TMP / "hello.txt", TMP / "n2.AppImage")) == "format",
      "AppImage: a zip without one, or another file, is a 'format' error")


# ======================================================================== 5. the vendors on the server ===
def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def publish_apt(versions: dict[str, bytes], signer: str = "BugOS Test Vendor <vendor@example.invalid>",
                tamper_packages: bool = False) -> None:
    """An apt repository at /apt: pool files, Packages.xz and a clear-signed InRelease."""
    stanzas = []
    for version, deb in versions.items():
        name = f"pool/main/t/testapp/testapp_{version}_amd64.deb"
        ROUTES[f"/apt/{name}"] = deb
        stanzas.append(f"Package: testapp\nVersion: {version}\nArchitecture: amd64\nFilename: {name}\n"
                       f"Size: {len(deb)}\nSHA256: {sha(deb)}\n")
    stanzas.append("Package: other\nVersion: 99\nArchitecture: amd64\nFilename: pool/o.deb\nSize: 1\nSHA256: "
                   + "0" * 64 + "\n")
    packages = lzma.compress("\n".join(stanzas).encode())
    release = (f"Origin: Test\nSuite: stable\nCodename: stable\nArchitectures: amd64\nComponents: main\nSHA256:\n"
               f" {sha(packages)} {len(packages)} main/binary-amd64/Packages.xz\n")
    ROUTES["/apt/dists/stable/main/binary-amd64/Packages.xz"] = packages + (b"x" if tamper_packages else b"")
    ROUTES["/apt/dists/stable/InRelease"] = gpg("--local-user", signer, "--clearsign", data=release.encode())


APT_APP = {"id": "org.test.AptApp", "naam": "Apt App", "cat": ["ai"], "nl": "Test.", "en": "Test.",
           "direct": {"vendor": "Test Vendor", "page": f"{BASE}/page", "format": "deb",
                      "resolver": {"type": "apt", "repo": f"{BASE}/apt", "suite": "stable", "component": "main",
                                   "arch": "amd64", "package": "testapp", "key": "test-vendor.asc",
                                   "key_url": f"{BASE}/key.asc", "fingerprint": VENDOR_FPR}}}
RPM_APP = {"id": "org.test.RpmApp", "naam": "Rpm App", "cat": ["ai"], "nl": "Test.", "en": "Test.",
           "direct": {"vendor": "Rpm Vendor", "page": f"{BASE}/page", "format": "rpm",
                      "resolver": {"type": "rpmmd", "repo": f"{BASE}/rpm", "package": "rpmapp", "arch": "x86_64",
                                   "key": "test-vendor.asc", "key_url": f"{BASE}/key.asc",
                                   "fingerprint": VENDOR_FPR}}}
JAR_APP = {"id": "org.test.JarApp", "naam": "Jar App", "cat": ["gamen"], "nl": "Test.", "en": "Test.",
           "direct": {"vendor": "Jar Vendor", "page": f"{BASE}/jar-page", "format": "jar", "file": "Launcher.jar",
                      "resolver": {"type": "json", "url": f"{BASE}/api/stable"}, "icon": "bugos-direct-technic"}}
IMG_APP = {"id": "org.test.ImgApp", "naam": "Img App", "cat": ["gamen"], "nl": "Test.", "en": "Test.",
           "direct": {"vendor": "Img Vendor", "page": f"{BASE}/img-page", "format": "appimage",
                      "resolver": {"type": "url", "url": f"{BASE}/downloads/img-latest-linux.zip"},
                      "icon": "bugos-direct-curseforge", "wmclass": "ImgApp"}}
NONE_APP = {"id": "org.test.NoneApp", "naam": "None App", "cat": ["gamen"], "nl": "Test.", "en": "Test.",
            "direct": {"vendor": "None Vendor", "page": f"{BASE}/none-page", "format": "rpm",
                       "resolver": {"type": "none", "_todo": "not known yet"}}}
JAVA = dict(_java)
TEST_APPS = [APT_APP, RPM_APP, JAR_APP, IMG_APP, NONE_APP, JAVA]
check(all(not d.problems(a) for a in TEST_APPS if a is not NONE_APP) and d.fallback_only(NONE_APP)
      and not d.fallback_only(JAR_APP),
      f"test entries are valid ({[(a['id'], d.problems(a)) for a in TEST_APPS if d.problems(a)]})")
CATALOG = {"categorieen": REAL["categorieen"],
           "apps": [a for a in _apps if not (d.is_direct(a) or d.is_builtin(a))][:20] + TEST_APPS}
CATALOG_FILE.write_text(json.dumps(CATALOG), encoding="utf-8")

APPS_DIR = HOME / ".local/share/applications"
DIRECT_DIR = HOME / ".local/share/bugos/direct"


def our_files() -> list[str]:
    """What the direct apps put in the home folder (not the cached vendor keys, not other start menu entries)."""
    out = sorted(str(p.relative_to(HOME)) for p in APPS_DIR.glob("bugos-direct-*")) if APPS_DIR.exists() else []
    if DIRECT_DIR.exists():
        out += sorted(str(p.relative_to(HOME)) for p in DIRECT_DIR.rglob("*")
                      if p.name != ".lock" and p.relative_to(DIRECT_DIR).parts[0] != "keys")
    return out


def desktop(app_id: str) -> dict[str, str]:
    return d._read_desktop(APPS_DIR / f"bugos-direct-{app_id}.desktop")


if GPG:
    # ---- apt: resolving, signatures and checksums
    ROUTES["/key.asc"] = VENDOR_KEY
    DEB_120, DEB_110 = deb_bytes("1.2.0"), deb_bytes("1.1.0")
    publish_apt({"1.1.0": DEB_110, "1.2.0": DEB_120})
    _res = d.resolve(APT_APP)
    check(_res["version"] == "1.2.0" and _res["sha256"] == sha(DEB_120) and _res["size"] == len(DEB_120)
          and _res["url"] == f"{BASE}/apt/pool/main/t/testapp/testapp_1.2.0_amd64.deb",
          f"apt: InRelease (signed) -> Packages.xz -> the newest testapp, with its SHA256 and size ({_res.get('version')})")
    _cached = HOME / ".local/share/bugos/direct/keys/test-vendor.asc"
    check(_cached.is_file() and d.key_fingerprint(_cached.read_bytes()) == VENDOR_FPR,
          "apt: the vendor key was not in the image: fetched from key_url, checked against its fingerprint, kept")
    _bad = json.loads(json.dumps(APT_APP))
    _bad["id"], _bad["direct"]["resolver"]["key"] = "org.test.BadKey", "bad.asc"
    _bad["direct"]["resolver"]["fingerprint"] = OTHER_FPR
    _built = d.fetch_vendor_keys({"apps": [APT_APP, _bad, JAR_APP]}, TMP / "build-keys")
    check(_built == ["test-vendor.asc"] and not (TMP / "build-keys/bad.asc").exists()
          and d.key_fingerprint((TMP / "build-keys/test-vendor.asc").read_bytes()) == VENDOR_FPR,
          "build: the image build keeps a vendor key only when it has the pinned fingerprint")
    _cached.unlink()
    ROUTES["/key.asc"] = OTHER_KEY
    check(code_of(lambda: d.resolve(APT_APP)) == "signature" and not _cached.exists(),
          "apt: a key_url that serves another key is refused (and not kept)")
    (KEYS / "test-vendor.asc").write_bytes(VENDOR_KEY)   # from now on: the key 'in the image'
    publish_apt({"1.2.0": DEB_120}, signer="Someone Else <other@example.invalid>")
    check(code_of(lambda: d.resolve(APT_APP)) == "signature",
          "apt: an InRelease signed by another key is refused")
    publish_apt({"1.2.0": DEB_120}, tamper_packages=True)
    check(code_of(lambda: d.resolve(APT_APP)) == "checksum", "apt: a Packages index that does not match InRelease is refused")
    _clear = ROUTES["/apt/dists/stable/InRelease"]
    publish_apt({"1.2.0": DEB_120})
    _signed = ROUTES["/apt/dists/stable/InRelease"]
    # Text outside the signed part (an attacker adds a stanza after the signature) is never read.
    ROUTES["/apt/dists/stable/InRelease"] = _signed + b"\nSHA256:\n " + b"0" * 64 + b" 1 main/binary-amd64/Packages\n"
    check(d.resolve(APT_APP)["version"] == "1.2.0", "apt: only the signed text of InRelease counts (what gpgv gives)")
    ROUTES["/apt/dists/stable/InRelease"] = _signed

    # A repository with only Release + Release.gpg (no InRelease), like Anthropic's Claude Desktop repository.
    _release_text = d.gpgv_verify(d.vendor_key(APT_APP["direct"]["resolver"]), _signed)
    del ROUTES["/apt/dists/stable/InRelease"]
    ROUTES["/apt/dists/stable/Release"] = _release_text
    ROUTES["/apt/dists/stable/Release.gpg"] = gpg("--local-user", "BugOS Test Vendor <vendor@example.invalid>",
                                                  "--detach-sign", data=_release_text)
    check(d.resolve(APT_APP)["version"] == "1.2.0",
          "apt: no InRelease -> Release with its detached Release.gpg, checked against the pinned key")
    ROUTES["/apt/dists/stable/Release.gpg"] = gpg("--local-user", "Someone Else <other@example.invalid>",
                                                  "--detach-sign", data=_release_text)
    check(code_of(lambda: d.resolve(APT_APP)) == "signature", "apt: a Release.gpg made by another key is refused")
    del ROUTES["/apt/dists/stable/Release.gpg"]
    check(code_of(lambda: d.resolve(APT_APP)) == "unresolved", "apt: a Release without Release.gpg is not used")
    # An InRelease whose signature does not hold next to a good Release + Release.gpg (Anthropic, December 2026).
    ROUTES["/apt/dists/stable/Release.gpg"] = gpg("--local-user", "BugOS Test Vendor <vendor@example.invalid>",
                                                  "--detach-sign", data=_release_text)
    ROUTES["/apt/dists/stable/InRelease"] = _signed.replace(b"Suite: stable", b"Suite: stablE", 1)
    check(_signed != ROUTES["/apt/dists/stable/InRelease"] and d.resolve(APT_APP)["version"] == "1.2.0",
          "apt: an InRelease with a bad signature -> the detached Release.gpg pair, checked against the pinned key")
    ROUTES["/apt/dists/stable/Release.gpg"] = gpg("--local-user", "Someone Else <other@example.invalid>",
                                                  "--detach-sign", data=_release_text)
    check(code_of(lambda: d.resolve(APT_APP)) == "signature",
          "apt: a bad InRelease and a Release.gpg made by another key are refused")
    del ROUTES["/apt/dists/stable/Release.gpg"]
    del ROUTES["/apt/dists/stable/Release"]
    check(code_of(lambda: d.resolve(APT_APP)) == "signature",
          "apt: a bad InRelease without a detached pair keeps its signature error")
    ROUTES["/apt/dists/stable/InRelease"] = _signed

    # ---- apt: install, the desktop entry, and a damaged download
    ROUTES["/apt/pool/main/t/testapp/testapp_1.2.0_amd64.deb"] = DEB_120[:-10] + b"0123456789"
    check(code_of(lambda: d.install(APT_APP)) == "checksum" and our_files() == [],
          "apt: a .deb that does not match its SHA256 is not installed, and nothing is left behind")
    ROUTES["/apt/pool/main/t/testapp/testapp_1.2.0_amd64.deb"] = DEB_120
    _steps: list = []
    _state = d.install(APT_APP, lambda p, s, n: _steps.append((p, s, n)))
    _app_root = DIRECT_DIR / "org.test.AptApp"
    _de = desktop("org.test.AptApp")
    _prog = _app_root / "root/opt/TestApp/testapp"
    check(_state["version"] == "1.2.0" and _de.get("Exec") == f'"{_prog}" %U' and _de.get("StartupWMClass") == "TestApp"
          and _de.get("Icon") == str(_app_root / "icon.png") and (_app_root / "icon.png").read_bytes() == PNG + b"big"
          and _de.get("X-BugOS-Direct") == "org.test.AptApp" and _de.get("Name") == "Apt App"
          and _de.get("Categories") == "Utility;Chat;" and _prog.is_file()
          and not list(DIRECT_DIR.glob(".stage-*")) and not list(DIRECT_DIR.glob(".old-*")),
          f"apt: installed per user: the app folder, a start menu entry with Exec, Icon (the package's own), "
          f"StartupWMClass and X-BugOS-Direct ({_de})")
    check(_steps and _steps[0][1] == 1 and _steps[-1] == (100, 3, 3) and any(s == 2 for _p, s, _n in _steps),
          f"apt: progress in three steps: find, download, install ({_steps[:2]} ... {_steps[-1:]})")
    check(d.check_update(APT_APP)["status"] == "current", "update: the same version is 'current'")
    DEB_130 = deb_bytes("1.3.0")
    publish_apt({"1.2.0": DEB_120, "1.3.0": DEB_130})
    _cu = d.check_update(APT_APP)
    check(_cu["status"] == "update" and _cu["version"] == "1.3.0" and _cu["installed"] == "1.2.0",
          f"update: a newer version in the repository is found ({_cu})")
    d.install(APT_APP)
    check(d.installed_state("org.test.AptApp")["version"] == "1.3.0" and d.check_update(APT_APP)["status"] == "current"
          and _prog.is_file(), "update: installing again puts the new version in place")

    # ---- rpm-md: a signed repository with an .rpm
    _rpmdata = _rpm.read_bytes()
    primary = (f'<?xml version="1.0"?>\n<metadata xmlns="http://linux.duke.edu/metadata/common" packages="2">'
               f'<package type="rpm"><name>rpmapp</name><arch>x86_64</arch><version epoch="0" ver="2.0" rel="1"/>'
               f'<checksum type="sha256" pkgid="YES">{sha(_rpmdata)}</checksum>'
               f'<location href="Packages/rpmapp-2.0-1.x86_64.rpm"/><size package="{len(_rpmdata)}"/></package>'
               f'<package type="rpm"><name>rpmapp</name><arch>x86_64</arch><version epoch="0" ver="1.9" rel="5"/>'
               f'<checksum type="sha256" pkgid="YES">{"0" * 64}</checksum>'
               f'<location href="Packages/old.rpm"/></package></metadata>').encode()
    primary_gz = gzip.compress(primary)
    repomd = (f'<?xml version="1.0"?>\n<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
              f'<checksum type="sha256">{sha(primary_gz)}</checksum><location href="repodata/primary.xml.gz"/>'
              f'</data></repomd>').encode()
    ROUTES["/rpm/repodata/primary.xml.gz"] = primary_gz
    ROUTES["/rpm/repodata/repomd.xml"] = repomd
    ROUTES["/rpm/repodata/repomd.xml.asc"] = gpg("--local-user", "BugOS Test Vendor <vendor@example.invalid>",
                                                 "--armor", "--detach-sign", data=repomd)
    ROUTES["/rpm/Packages/rpmapp-2.0-1.x86_64.rpm"] = _rpmdata
    _rr = d.resolve(RPM_APP)
    _rs = d.install(RPM_APP)
    _rde = desktop("org.test.RpmApp")
    check(_rr["version"] == "2.0-1" and _rr["sha256"] == sha(_rpmdata) and _rs["format"] == "rpm"
          and _rde.get("Exec") == f'"{DIRECT_DIR / "org.test.RpmApp/root/opt/RpmApp/rpmapp"}" %U'
          and _rde.get("Icon") == str(DIRECT_DIR / "org.test.RpmApp/icon.png"),
          f"rpm-md: repomd.xml signed (detached), primary checksum, newest package -> installed from the .rpm ({_rde})")
    _good_asc = ROUTES["/rpm/repodata/repomd.xml.asc"]
    ROUTES["/rpm/repodata/repomd.xml.asc"] = gpg("--local-user", "Someone Else <other@example.invalid>",
                                                 "--armor", "--detach-sign", data=repomd)
    check(code_of(lambda: d.resolve(RPM_APP)) == "signature", "rpm-md: a repomd.xml signed by another key is refused")
    ROUTES["/rpm/repodata/repomd.xml.asc"] = _good_asc
else:
    skip("apt and rpm-md (they need gpg and gpgv)")

# ---- a .jar from a JSON answer (the Technic API's shape is unknown: searched for an https .jar)
JAR = b"PK\x03\x04" + b"\x00" * 60
ROUTES["/api/stable"] = json.dumps({"build": 870, "stream": "stable",
                                    "url": {"exe": f"{BASE}/launcher/870/Launcher.exe",
                                            "jar": f"{BASE}/launcher/870/Launcher.jar"}}).encode()
ROUTES["/launcher/870/Launcher.jar"] = JAR
_jr = d.resolve(JAR_APP)
check(_jr == {"url": f"{BASE}/launcher/870/Launcher.jar", "version": "870"},
      f"json: the https .jar address and the build number are found anywhere in the answer ({_jr})")
_other = APPS_DIR / "someone-else.desktop"
APPS_DIR.mkdir(parents=True, exist_ok=True)
_other.write_text("[Desktop Entry]\nName=Other\nExec=other\n")
_before = set(our_files())
d.install(JAR_APP)
_jd = desktop("org.test.JarApp")
_jar = DIRECT_DIR / "org.test.JarApp/app/Launcher.jar"
check(_jar.read_bytes() == JAR and _jd.get("Exec") == f'bugos-jar "{_jar}"' and _jd.get("Icon") == "bugos-direct-technic"
      and "StartupWMClass" not in _jd and _jd.get("Categories") == "Game;",
      f"jar: downloaded, started with bugos-jar, a BugOS icon (no logo of the vendor) ({_jd})")
_added = set(our_files()) - _before
check(d.uninstall("org.test.JarApp") and set(our_files()) == _before and _other.is_file()
      and not d.uninstall("org.test.JarApp"),
      f"uninstall: removes exactly what install made ({sorted(_added)}), nothing else; twice is fine")
_fake = APPS_DIR / "bugos-direct-org.test.JarApp.desktop"
_fake.write_text("[Desktop Entry]\nName=Not ours\nExec=x\n")
d.uninstall("org.test.JarApp")
check(_fake.is_file() and code_of(lambda: d.uninstall("../../x")) == "invalid",
      "uninstall: a start menu entry without our X-BugOS-Direct mark stays; a strange id is refused")
_fake.unlink()
ROUTES["/api/stable"] = json.dumps({"build": 871, "files": ["https://elsewhere.example/readme.txt"]}).encode()
check(code_of(lambda: d.resolve(JAR_APP)) == "unresolved",
      "json: an answer without an https .jar address is 'unresolved' (then the Store shows the download page)")
ROUTES["/api/stable"] = b"<html>moved</html>"
check(code_of(lambda: d.resolve(JAR_APP)) == "unresolved", "json: an answer that is not JSON is 'unresolved'")

# ---- an AppImage in a zip from a fixed 'latest' address
_cfzip = io.BytesIO()
with zipfile.ZipFile(_cfzip, "w") as z:
    z.writestr("CurseForge-1.2.3.AppImage", APPIMAGE)
ROUTES["/downloads/img-latest-linux.zip"] = (302, {"Location": f"{BASE}/downloads/img-1.2.3-linux.zip"}, b"")
ROUTES["/downloads/img-1.2.3-linux.zip"] = (200, {"ETag": '"abc"'}, _cfzip.getvalue())
_ir = d.resolve(IMG_APP)
d.install(IMG_APP)
_idd = desktop("org.test.ImgApp")
_img = DIRECT_DIR / "org.test.ImgApp/app/org.test.ImgApp.AppImage"
check(_ir["version"] == "img-1.2.3-linux.zip" and _img.read_bytes() == APPIMAGE and os.access(_img, os.X_OK)
      and _idd.get("Exec") == f'bugos-appimage start "{_img}" %U' and _idd.get("StartupWMClass") == "ImgApp"
      and _idd.get("Icon") == "bugos-direct-curseforge",
      f"appimage: the AppImage from the zip, executable, started through bugos-appimage ({_ir.get('version')}, {_idd})")
check(d.check_update(IMG_APP)["status"] == "current", "update: the same file behind 'latest' is current")
ROUTES["/downloads/img-latest-linux.zip"] = (302, {"Location": f"{BASE}/downloads/img-1.2.4-linux.zip"}, b"")
ROUTES["/downloads/img-1.2.4-linux.zip"] = _cfzip.getvalue()
check(d.check_update(IMG_APP)["status"] == "update", "update: 'latest' pointing to another file is an update")
ROUTES["/downloads/img-latest-linux.zip"] = (302, {"Location": "http://localhost/img.zip"}, b"")
check(d.check_update(IMG_APP)["status"] == "unresolved",
      "update: a source that redirects to plain http is 'unresolved', not an update")
ROUTES["/downloads/img-latest-linux.zip"] = (302, {"Location": f"{BASE}/downloads/img-1.2.4-linux.zip"}, b"")

# ---- an AppImage from the newest GitHub release (the 'github' resolver: r2modman)
import contextlib as _contextlib  # noqa: E402

import bugos_github_release as gh  # noqa: E402

# The local server plays api.github.com and github.com.
gh.API = f"{BASE}/gh-api/repos/{{repo}}/releases/latest"
gh.WEB = f"{BASE}/gh"
GH_SEEN: list[tuple[str, str | None, str | None]] = []   # (path, User-Agent, Authorization) of each API request
GH_APP = {"id": "org.test.GhApp", "naam": "Gh App", "cat": ["gamen", "mods"], "nl": "Test.", "en": "Test.",
          "direct": {"vendor": "GitHub", "page": f"{BASE}/gh/test/ghapp/releases/latest", "format": "appimage",
                     "resolver": {"type": "github", "repo": "test/ghapp", "asset": r"^ghapp-[0-9.]+\.AppImage$"},
                     "icon": "bugos-direct-r2modman", "wmclass": "GhApp"}}
GH_IMAGE = APPIMAGE + b"ghapp 1.0.0"


def gh_asset(name: str, data: bytes, tag: str = "v1.0.0", digest: str | None = None, url: str | None = None) -> dict:
    """One asset as the API lists it; its file is served at the project's release URL on the local server."""
    path = f"/gh/test/ghapp/releases/download/{tag}/{name}"
    ROUTES[path] = data
    return {"name": name, "size": len(data), "state": "uploaded", "browser_download_url": url or f"{BASE}{path}",
            "digest": f"sha256:{sha(data)}" if digest is None else digest}


def gh_release(assets: list[dict], tag: str = "v1.0.0", status: int = 200, headers: dict | None = None,
               **extra) -> None:
    body = json.dumps({"tag_name": tag, "draft": False, "prerelease": False, "assets": assets, **extra}).encode()

    def route(h) -> None:
        GH_SEEN.append((h.path, h.headers.get("User-Agent"), h.headers.get("Authorization")))
        h.send_response(status)
        for k, v in (headers or {}).items():
            h.send_header(k, v)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)
    ROUTES["/gh-api/repos/test/ghapp/releases/latest"] = route


def gh_try(app: dict = GH_APP) -> tuple[str, str]:
    """(error code or 'ok', what went to the journal) of one resolve()."""
    err = io.StringIO()
    with _contextlib.redirect_stderr(err):
        code = code_of(lambda: d.resolve(app))
    return code, err.getvalue()


check(not d.problems(GH_APP) and not d.fallback_only(GH_APP) and "github" in d.RESOLVERS,
      f"github: a 'github' resolver entry is valid ({d.problems(GH_APP)})")
_badgh = [json.loads(json.dumps(GH_APP)) for _ in range(4)]
_badgh[0]["direct"]["resolver"]["repo"] = "test/../ghapp"
_badgh[1]["direct"]["resolver"]["repo"] = "ghapp"
_badgh[2]["direct"]["resolver"]["asset"] = r"ghapp-[0-9.]+\.AppImage"
_badgh[3]["direct"]["resolver"]["asset"] = "^ghapp-[$"
check(all(d.problems(b) and d.fallback_only(b) for b in _badgh),
      f"github: a bad repository ('..', no owner) or an asset pattern that is not anchored or not valid is a broken "
      f"entry ({[d.problems(b) for b in _badgh]})")
gh_release([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE), gh_asset("ghapp-1.0.0-arm64.AppImage", b"arm"),
            gh_asset("ghapp-1.0.0.AppImage.zsync", b"zsync"), gh_asset("latest-linux.yml", b"yml")])
GH_SEEN.clear()
try:
    _gr = d.resolve(GH_APP)
except d.DirectError as _e:
    _gr = {"error": str(_e)}
check(_gr == {"url": f"{BASE}/gh/test/ghapp/releases/download/v1.0.0/ghapp-1.0.0.AppImage", "version": "1.0.0",
              "sha256": sha(GH_IMAGE), "size": len(GH_IMAGE)}
      and GH_SEEN == [("/gh-api/repos/test/ghapp/releases/latest", "BugOS", None)],
      f"github: the one matching asset of the latest release, its version and the sha256 from GitHub's digest; one "
      f"anonymous request as 'BugOS' ({_gr}, {GH_SEEN})")
code_of(lambda: d.install(GH_APP))
_gdd = desktop("org.test.GhApp")
_gimg = DIRECT_DIR / "org.test.GhApp/app/org.test.GhApp.AppImage"
check(_gimg.is_file() and _gimg.read_bytes() == GH_IMAGE and os.access(_gimg, os.X_OK)
      and _gdd.get("Exec") == f'bugos-appimage start "{_gimg}" %U' and _gdd.get("Icon") == "bugos-direct-r2modman"
      and (d.installed_state("org.test.GhApp") or {}).get("version") == "1.0.0"
      and d.check_update(GH_APP)["status"] == "current",
      f"github: installs the AppImage (checked), starts through bugos-appimage, the same release is current ({_gdd})")
gh_release([gh_asset("ghapp-1.1.0.AppImage", GH_IMAGE + b"new", tag="v1.1.0")], tag="v1.1.0")
_gu = d.check_update(GH_APP)
check(_gu["status"] == "update" and _gu["version"] == "1.1.0" and _gu["installed"] == "1.0.0",
      f"github: a newer release is an update ({_gu})")
gh_release([gh_asset("ghapp-1.2.0.AppImage", GH_IMAGE + b"bad", tag="v1.2.0", digest="sha256:" + "ab" * 32)],
           tag="v1.2.0")
check(code_of(lambda: d.install(GH_APP)) == "checksum" and _gimg.is_file() and _gimg.read_bytes() == GH_IMAGE
      and (d.installed_state("org.test.GhApp") or {}).get("version") == "1.0.0",
      "github: a download that does not match GitHub's digest is refused; the installed version stays")
_cases = {
    "no match": ([gh_asset("ghapp-1.0.0.tar.gz", b"tar"), gh_asset("other-1.0.0.AppImage", GH_IMAGE)], {}),
    "two matches": ([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE), gh_asset("ghapp-1.0.1.AppImage", GH_IMAGE)], {}),
    "no digest": ([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE, digest="")], {}),
    "null digest": ([{**gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE), "digest": None}], {}),
    "sha512 digest": ([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE, digest="sha512:" + "a" * 128)], {}),
    "prerelease": ([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE)], {"prerelease": True}),
    "draft": ([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE)], {"draft": True}),
    "plain http asset": ([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE,
                                   url="http://localhost/gh/test/ghapp/releases/download/v1.0.0/ghapp-1.0.0.AppImage")],
                         {}),
    "another project's asset": ([gh_asset("ghapp-1.0.0.AppImage", GH_IMAGE,
                                          url=f"{BASE}/gh/evil/ghapp/releases/download/v1.0.0/ghapp-1.0.0.AppImage")],
                                {}),
}
_got = {}
for _what, (_assets, _extra) in _cases.items():
    gh_release(_assets, **_extra)
    _got[_what] = gh_try()
check(all(c == "unresolved" for c, _ in _got.values()),
      f"github: no match, two matches, no or another digest, a prerelease or draft, an http or foreign asset URL: "
      f"'unresolved' (the download page), never an install ({ {k: c for k, (c, _) in _got.items()} })")
check(_got["no match"][1].strip() == r"bugos-store-direct: github test/ghapp: no asset matches "
      r"^ghapp-[0-9.]+\.AppImage$ (2 assets)"
      and "2 assets match" in _got["two matches"][1] and "digest" in _got["no digest"][1]
      and all(v[1].count("\n") == 1 and v[1].startswith("bugos-store-direct: github test/ghapp: ")
              for v in _got.values()),
      f"github: one journal line per failure, with the repository and the reason ({_got['no match'][1].strip()!r})")
gh_release([], status=403, headers={"Retry-After": "120", "X-RateLimit-Remaining": "0"})
_rl, _rl_log = gh_try()
_rl_check = d.check_update(GH_APP)
gh_release([], status=404)
_nf, _ = gh_try()
check(_rl == "unresolved" and "retry in 2 min" in _rl_log and _rl_check["status"] == "unresolved" and _nf == "unresolved",
      f"github: rate limited (403 with Retry-After) or 404: 'unresolved', not a crash ({_rl}, {_rl_log.strip()!r})")
ROUTES["/gh-api/repos/test/ghapp/releases/latest"] = b"{ not json"
check(gh_try()[0] == "unresolved", "github: an answer that is not JSON is 'unresolved'")
_api = gh.API
gh.API = "https://localhost:1/repos/{repo}/releases/latest"
check(gh_try()[0] == "network" and d.check_update(GH_APP)["status"] == "unknown",
      "github: no connection is 'network' (update status 'unknown'), not 'unresolved'")
gh.API = _api
_cli = subprocess.run([sys.executable, "-m", "bugos_store_direct", "resolve", "org.test.ImgApp"], capture_output=True,
                      text=True, timeout=60, env=os.environ)
try:
    _cli_json = json.loads(_cli.stdout)
except ValueError:
    _cli_json = {}
check(_cli.returncode == 0 and _cli_json.get("url") == f"{BASE}/downloads/img-1.2.4-linux.zip",
      f"bugos-store-direct resolve <id>: where the newest download is, as JSON, without downloading "
      f"({_cli.stdout.strip()[:120]!r} {_cli.stderr.strip()[-200:]!r})")
d.uninstall("org.test.GhApp")

# ---- resolver failures, and Java
check(code_of(lambda: d.resolve(NONE_APP)) == "unresolved" and d.check_update(NONE_APP)["status"] == "unresolved"
      and code_of(lambda: d.install(NONE_APP)) == "unresolved" and not (DIRECT_DIR / "org.test.NoneApp").exists(),
      "fallback: an app without a known source is 'unresolved' (download page), never a fake install")
_broken = json.loads(json.dumps(JAR_APP))
_broken["direct"]["resolver"]["url"] = "http://insecure.example/api"
check(d.problems(_broken) and code_of(lambda: d.resolve(_broken)) == "unresolved" and d.fallback_only(_broken),
      "fallback: an entry with an http address is broken: fallback-only, never fetched")
(FAKE / "java").write_text("#!/bin/sh\nexit 0\n")
(FAKE / "java").chmod(0o755)
_with = d.builtin_present(JAVA)
(FAKE / "java").unlink()
_path = os.environ["PATH"]
os.environ["PATH"] = str(FAKE)
_without = d.builtin_present(JAVA)
os.environ["PATH"] = _path
check(_with and not _without and not d.problems(JAVA), "Java: built in when the java command is there")

# ---- the program: its lines, and Cancel
CLI = [sys.executable, "-m", "bugos_store_direct"]
ROUTES["/api/stable"] = json.dumps({"build": 900, "jar": f"{BASE}/launcher/900/Launcher.jar"}).encode()
ROUTES["/launcher/900/Launcher.jar"] = JAR
_p = subprocess.run(CLI + ["install", "org.test.JarApp"], capture_output=True, text=True, timeout=120)
check(_p.returncode == 0 and d.parse_result(_p.stdout) == ("ok", "900") and d.parse_progress(_p.stdout) == (100, 3, 3)
      and "PROGRESS 0 1 3" in _p.stdout, f"program: install writes PROGRESS lines and 'RESULT ok <version>' ({_p.stdout[-80:]!r})")
_p = subprocess.run(CLI + ["check"], capture_output=True, text=True, timeout=120)
_checked = json.loads(_p.stdout or "{}")
check(_checked.get("org.test.JarApp", {}).get("status") == "current" and "org.test.ImgApp" in _checked,
      f"program: check says per installed app whether there is an update ({ {k: v.get('status') for k, v in _checked.items()} })")
_p = subprocess.run(CLI + ["install", "org.test.NoneApp"], capture_output=True, text=True, timeout=60)
check(_p.returncode == 1 and d.parse_result(_p.stdout)[0] == "unresolved",
      "program: an app without a source ends with 'ERROR unresolved'")
_p = subprocess.run(CLI + ["install", "org.example.NotThere"], capture_output=True, text=True, timeout=60)
check(_p.returncode == 1 and d.parse_result(_p.stdout)[0] == "invalid", "program: an id that is not a direct app is refused")


def slow(handler) -> None:
    """A download that takes ten seconds (to cancel); the client going away is fine."""
    try:
        handler.send_response(200)
        handler.send_header("Content-Length", str(64 * 1024 * 100))
        handler.end_headers()
        for _ in range(100):
            handler.wfile.write(b"P" * 64 * 1024)
            handler.wfile.flush()
            time.sleep(0.1)
    except OSError:
        pass


ROUTES["/api/stable"] = json.dumps({"build": 901, "jar": f"{BASE}/launcher/901/Launcher.jar"}).encode()
ROUTES["/launcher/901/Launcher.jar"] = slow
_proc = subprocess.Popen(CLI + ["install", "org.test.JarApp"], stdout=subprocess.PIPE, text=True)
_seen = ""
_t0 = time.time()
while "PROGRESS" not in _seen.split("PROGRESS 0 2 3")[-1] and time.time() - _t0 < 30:
    _seen += _proc.stdout.readline()
_proc.send_signal(signal.SIGTERM)
_rest, _ = _proc.communicate(timeout=30)
check(_proc.returncode == 3 and d.parse_result(_seen + _rest)[0] == "cancelled"
      and d.installed_state("org.test.JarApp")["version"] == "900"
      and not list(DIRECT_DIR.glob(".stage-*")) and not list(DIRECT_DIR.glob(".old-*")),
      f"program: Cancel (SIGTERM) during the download stops it; the installed version stays and nothing is left "
      f"behind ({_proc.returncode})")
ROUTES["/api/stable"] = json.dumps({"build": 905, "jar": f"{BASE}/launcher/905/Launcher.jar"}).encode()
ROUTES["/launcher/905/Launcher.jar"] = JAR
ROUTES["/downloads/img-latest-linux.zip"] = (302, {"Location": f"{BASE}/nothing-here.zip"}, b"")
_p = subprocess.run(CLI + ["update-all"], capture_output=True, text=True, timeout=120)
check(_p.returncode == 0 and d.installed_state("org.test.JarApp")["version"] == "905" and "ERROR" not in _p.stdout
      and "org.test.ImgApp" in d.installed_ids() and "updated org.test.JarApp" in _p.stdout,
      f"program: update-all (the daily update) installs a newer version; a maker whose download is gone is skipped "
      f"({_p.returncode}, {_p.stdout.strip()!r})")
# ---- A connection that ends half-way (B048): half a .jar counted as installed and stayed so, and one such server stopped
# the updates of every app after it.
ROUTES["/api/stable"] = json.dumps({"build": 906, "jar": f"{BASE}/launcher/906/Launcher.jar"}).encode()
ROUTES["/launcher/906/Launcher.jar"] = cut_off(JAR, 40)
_half = outcome(lambda: d.install(JAR_APP))
check(_half == "network" and d.installed_state("org.test.JarApp")["version"] == "905",
      f"install: half a download is not installed, the old version stays ({_half})")
ROUTES["/api/stable"] = cut_off(ROUTES["/api/stable"], 20, chunked=True)
ROUTES["/downloads/img-latest-linux.zip"] = (302, {"Location": f"{BASE}/downloads/img-1.2.4-linux.zip"}, b"")
_p = subprocess.run(CLI + ["update-all"], capture_output=True, text=True, timeout=120)
check("org.test.JarApp: network" in _p.stderr and "updated org.test.ImgApp" in _p.stdout and "Traceback" not in _p.stderr,
      f"program: update-all goes on with the next app when a server hangs up ({_p.stdout.strip()!r}, "
      f"{(_p.stderr.strip().splitlines() or [''])[-1]!r})")
# ---- An update while the app is open (B042): the running app lost its files, or found those of the new version. It keeps
# them now, and the update comes the next time. (Not for a .jar or an AppImage: a running program keeps that one file.)
OPEN_APP = {"id": "org.test.OpenApp", "naam": "Open App", "cat": ["ai"], "nl": "Test.", "en": "Test.",
            "direct": {"vendor": "Open Vendor", "page": f"{BASE}/page", "format": "deb",
                       "resolver": {"type": "url", "url": f"{BASE}/downloads/openapp.deb"}}}
(TMP / "open-app.json").write_text(json.dumps({"categorieen": [], "apps": [OPEN_APP]}), encoding="utf-8")
_open_root = DIRECT_DIR / "org.test.OpenApp/root/opt/OpenApp"


def open_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(CLI + list(args), env={**os.environ, "BUGOS_STORE_CATALOG": str(TMP / "open-app.json")},
                          capture_output=True, text=True, timeout=120)


def publish_open(version: str) -> None:
    ROUTES["/downloads/openapp.deb"] = (200, {"ETag": f'"{version}"'}, deb_bytes(version, payload=[
        ("./opt/OpenApp/openapp", "f", Path(shutil.which("cat")).read_bytes(), 0o755),
        ("./opt/OpenApp/helper.sh", "f", b"read -r _\n", 0o755), ("./opt/OpenApp/version", "f", version.encode(), 0o644),
        ("./usr/share/applications/openapp.desktop", "f",
         DESKTOP.replace(b"/usr/bin/testapp", b"/opt/OpenApp/openapp"), 0o644)]))


publish_open("1")
check(d.parse_result(open_cli("install", "org.test.OpenApp").stdout)[0] == "ok", "open app: version 1 is installed")
publish_open("2")
for what, args, program in (("the program itself", ["cat"], str(_open_root / "openapp")),
                            ("a script of it", ["bash", str(_open_root / "helper.sh")], None)):
    with subprocess.Popen(args, executable=program, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as _running:
        _daily, _store = open_cli("update-all"), open_cli("install", "org.test.OpenApp")
        _files = (_open_root / "version").read_text()
        _running.stdin.close()
    check(_files == "1" and _daily.returncode == 0 and "org.test.OpenApp: open" in _daily.stderr
          and d.parse_result(_store.stdout)[0] == "open",
          f"open app ({what} runs): it keeps its files, for the daily update and for Update in the Store "
          f"(version {_files}, {_daily.stderr.strip()[-60:]!r}, {_store.stdout.strip()[-60:]!r})")
_daily = open_cli("update-all")
check("updated org.test.OpenApp" in _daily.stdout and (_open_root / "version").read_text() == "2",
      f"open app: closed again, the next update installs the new version ({_daily.stdout.strip()!r})")
d.uninstall("org.test.OpenApp")
d.uninstall("org.test.JarApp")
d.uninstall("org.test.ImgApp")
if GPG:
    d.uninstall("org.test.AptApp")
    d.uninstall("org.test.RpmApp")
check(our_files() == [] and _other.is_file(),
      f"uninstall: after removing every app nothing of them is left, other entries stay ({our_files()})")


# ======================================================================== 6. the Store itself ===
def load_store():
    copy = TMP / "bugos-store"
    copy.write_text((BIN / "bugos-store").read_text(encoding="utf-8").replace("/usr/lib/bugos/python", str(PY)),
                    encoding="utf-8")
    loader = importlib.machinery.SourceFileLoader("bugos_store_direct_ui_test", str(copy))
    spec = importlib.util.spec_from_loader("bugos_store_direct_ui_test", loader)
    m = importlib.util.module_from_spec(spec)
    sys.modules["bugos_store_direct_ui_test"] = m
    loader.exec_module(m)
    return m


(FAKE / "flatpak").write_text("#!/bin/sh\nexit 0\n")
(FAKE / "flatpak").chmod(0o755)
(FAKE / "busctl").write_text("#!/bin/sh\nexit 1\n")
(FAKE / "busctl").chmod(0o755)
(FAKE / "java").write_text("#!/bin/sh\nexit 0\n")
(FAKE / "java").chmod(0o755)
winkel = load_store()
winkel.DIRECT_CMD = CLI
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
QIcon.setThemeSearchPaths([str(ROOT / "system_files" / "usr" / "share" / "icons")] + QIcon.themeSearchPaths())
QIcon.setThemeName("BugOS")
started: list = []
winkel.start = lambda *a: started.append(a) or True
winkel.APP_MAPPEN = [TMP / "no-system-apps"]


def wait(cond, ms: int = 20000) -> bool:
    clock = QElapsedTimer()
    clock.start()
    while not cond() and clock.elapsed() < ms:
        app.processEvents()
    return bool(cond())


def card(w, app_id: str):
    return next((k for k in w.kaarten if k.app["id"] == app_id), None)


def show(w, subject: str) -> None:
    w.lijst.kies(subject)
    w.toon()
    app.processEvents()


ROUTES["/api/stable"] = json.dumps({"build": 950, "jar": f"{BASE}/launcher/950/Launcher.jar"}).encode()
ROUTES["/launcher/950/Launcher.jar"] = JAR
w = winkel.Winkel(json.loads(CATALOG_FILE.read_text(encoding="utf-8")))
w.show()
show(w, "gamen")
_jc, _java_card, _none = card(w, "org.test.JarApp"), card(w, "org.openjdk.Java"), card(w, "org.test.NoneApp")
check(_jc is not None and _jc.knop.text() == "Install" and _jc.bron.volle == "Downloaded from Jar Vendor (not from Flathub)"
      and not _jc.weg.isVisibleTo(w) and type(_jc) is winkel.AppKaart,
      f"Store: a direct app is an ordinary card with Install and 'Downloaded from <vendor> (not from Flathub)' "
      f"({_jc.knop.text() if _jc else '-'}, {_jc.bron.volle if _jc else '-'})")
check(_java_card is not None and _java_card.knop.text() == "Built in" and not _java_card.knop.isEnabled()
      and not _java_card.weg.isVisibleTo(w) and "cannot be removed" in _java_card.bron.volle
      and "double-click" in winkel.tekst(_java_card.app),
      "Store: Java shows as built in (cannot be removed; .jar programs start with a double-click)")
check(_none is not None and _none.knop.text() == "Download page" and "website" in _none.bron.volle,
      f"Store: an app the Store cannot get shows 'Download page' and why ({_none.bron.volle if _none else '-'})")
started.clear()
_none.knop.click()
check(started == [("xdg-open", f"{BASE}/none-page")], f"Store: 'Download page' opens the vendor's page ({started})")
# Install through the queue.
_jc.knop.click()
check(w.queue and w.queue[-1].tool == "direct" and w.queue[-1].app_id == "org.test.JarApp",
      "Store: Install puts the direct app in the download queue (bugos-store-direct does the work)")
wait(lambda: not w.queue_busy())
_jc = card(w, "org.test.JarApp")
check(_jc.knop.text() == "Open" and _jc.weg.isVisibleTo(w) and w.queue[-1].state == "done"
      and "is installed" in w.melding.tekst.text() and "org.test.JarApp" in w.direct_installed,
      f"Store: installed: Open, and a bin to remove it ({w.melding.tekst.text()!r})")
started.clear()
_jc.knop.click()
check(started and started[0][-1] == str(APPS_DIR / "bugos-direct-org.test.JarApp.desktop"),
      f"Store: Open starts it through its own start menu entry ({started})")
show(w, "_mijn")
check(card(w, "org.test.JarApp") is not None and card(w, "org.openjdk.Java") is None,
      "Store: My apps lists the installed direct app (Java is part of BugOS, not there)")
# An update: the maker publishes build 951; the check (when the Store opens) shows Update.
ROUTES["/api/stable"] = json.dumps({"build": 951, "jar": f"{BASE}/launcher/951/Launcher.jar"}).encode()
ROUTES["/launcher/951/Launcher.jar"] = JAR
w.direct_check()
wait(lambda: w.direct_status.get("org.test.JarApp") == "update", 15000)
show(w, "gamen")
_jc = card(w, "org.test.JarApp")
check(_jc.knop.text() == "Update", f"Store: a newer version shows 'Update' on the card ({_jc.knop.text()!r})")
_jc.knop.click()
wait(lambda: not w.queue_busy())
check(d.installed_state("org.test.JarApp")["version"] == "951" and "has been updated" in w.melding.tekst.text()
      and card(w, "org.test.JarApp").knop.text() == "Open",
      f"Store: Update installs the new version ({w.melding.tekst.text()!r})")
# An update of an app that is open (B042): what to do, and it can be tried again.
_item = winkel.QueueItem(next(a for a in w.cat["apps"] if a["id"] == "org.test.JarApp"), "install", [], "Jar App")
w.klaar_direct(_item, 1, "PROGRESS 0 1 3\nERROR open org.test.JarApp is open", False)
check(_item.state == "failed" and "Jar App is still open. Quit it" in _item.message and "online" not in _item.message,
      f"Store: Update while the app is open says to close it first ({_item.message!r})")
# The page of a direct app.
w.toon_pick(next(a for a in w.cat["apps"] if a["id"] == "org.test.JarApp"))
_pg = w.pagina
check(_pg.veilig.tekst.text().startswith("Downloaded from Jar Vendor (not from Flathub)") and _pg.open_knop.isVisibleTo(w)
      and _pg.weg_knop.isVisibleTo(w) and not _pg.installeer_knop.isVisibleTo(w) and not _pg.pagina_knop.isVisibleTo(w),
      "Store: the app's page says where it comes from, with Open and Remove")
w.terug()
# Remove through the queue (after the question).
winkel.vraag_ja = lambda *a, **k: True
w.vraag_verwijderen(next(a for a in w.cat["apps"] if a["id"] == "org.test.JarApp"))
wait(lambda: not w.queue_busy())
show(w, "gamen")
check(not (DIRECT_DIR / "org.test.JarApp").exists() and not (APPS_DIR / "bugos-direct-org.test.JarApp.desktop").exists()
      and card(w, "org.test.JarApp").knop.text() == "Install" and "has been removed" in w.melding.tekst.text(),
      "Store: Remove takes it away again (its folder and start menu entry)")
# The source disappears: Install fails softly and the card offers the download page.
ROUTES["/api/stable"] = (404, {}, b"gone")
card(w, "org.test.JarApp").knop.click()
wait(lambda: not w.queue_busy())
_jc = card(w, "org.test.JarApp")
check(w.direct_status.get("org.test.JarApp") == "unresolved" and _jc.knop.text() == "Download page"
      and "Open the download page" in w.melding.tekst.text() and not (DIRECT_DIR / "org.test.JarApp").exists(),
      f"Store: when the download cannot be found: a short explanation and 'Download page', no fake install "
      f"({w.melding.tekst.text()!r})")
w.toon_pick(next(a for a in w.cat["apps"] if a["id"] == "org.test.JarApp"))
check(w.pagina.pagina_knop.isVisibleTo(w) and not w.pagina.installeer_knop.isVisibleTo(w),
      "Store: the app's page then has 'Open the download page'")
w.terug()
# Cancel a running direct install from the queue.
ROUTES["/api/stable"] = json.dumps({"build": 960, "jar": f"{BASE}/launcher/960/Launcher.jar"}).encode()
ROUTES["/launcher/960/Launcher.jar"] = slow
w.direct_status.pop("org.test.JarApp", None)
show(w, "gamen")
card(w, "org.test.JarApp").knop.click()
wait(lambda: w.voortgang is not None and w.voortgang[1] == 2, 20000)
w.cancel_app("org.test.JarApp")
wait(lambda: not w.queue_busy())
check(w.queue[-1].state == "cancelled" and not (DIRECT_DIR / "org.test.JarApp").exists()
      and not list(DIRECT_DIR.glob(".stage-*")),
      f"Store: Cancel stops a direct install halfway and leaves nothing ({w.queue[-1].state})")
# The AI page: a direct app between the Flathub apps, with its own BugOS tile until it is installed.
show(w, "ai")
check(card(w, "org.test.AptApp") is not None and winkel.icoon_voor("org.test.JarApp").name() == "bugos-direct-technic"
      and winkel.icoon_voor("org.openjdk.Java").name() == "bugos-direct-java",
      "Store: direct apps appear in their subjects, with a BugOS icon before they are installed")
w.close()

SERVER.shutdown()
if GPG:   # (the agent that gpg starts by itself stays for as long as its folder is there)
    subprocess.run(["gpgconf", "--homedir", str(GNUPG), "--kill", "all"], check=False)
shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not failures else f"{failures} failure(s).")
sys.stdout.flush()
os._exit(1 if failures else 0)
