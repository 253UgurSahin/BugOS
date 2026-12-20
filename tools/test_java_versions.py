#!/usr/bin/env python3
"""Test of the Java versions in the BugOS Store: the built-in Java, other LTS versions per user (Eclipse Temurin
from the Adoptium API), and the choice of Java for .jar files (bugos_store_direct.py, bugos-store-direct, bugos-jar
and the Java page of bugos-store).

What we check, without internet: a local HTTPS server (a self-signed certificate made here with openssl, trusted
through SSL_CERT_FILE) plays the Adoptium API (BUGOS_ADOPTIUM_API) and GitHub, with small JRE archives built here:
  - the API answer is read strictly (https link, a sha256, a size, a version of the asked feature);
  - a download whose sha256 does not match is refused; nothing is installed and nothing is left behind;
  - an archive with '..', an absolute name, a link that points outside or a device file is refused as a whole;
  - install puts the JRE in ~/.local/share/bugos/java/<feature>/ (bin/java, never setuid), atomically; remove
    takes it away again (and the choice for .jar files goes back to the built-in Java);
  - update detection: a newer build says 'update', the same or an older one 'current';
  - the program bugos-store-direct: java-install / java-check / java-list / java-remove, PROGRESS / RESULT /
    ERROR lines, and Cancel (SIGTERM) keeps the installed version and leaves nothing behind;
  - the built-in version: from the 'release' file, else from `java -version`, and None without java;
  - bugos-jar: BUGOS_JAVA wins, else the version in ~/.config/bugos/java, else (that one gone) the built-in java;
  - the Store's Java page (offscreen): the built-in version, the explanation (launchers bring their own Java), a
    row per LTS version with Install, progress through the install queue, Copy path, Update, Cancel and Remove,
    and 'Use for .jar files'.

Nothing on your computer changes: a temporary home folder, a server on localhost, no real downloads.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_java_versions.py
"""

from __future__ import annotations

import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import signal
import ssl
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
DATA = ROOT / "system_files" / "usr" / "share" / "bugos"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-java-versions-test-"))
HOME = TMP / "home"
(HOME / ".config").mkdir(parents=True)
FAKE = TMP / "fake-bin"            # flatpak, busctl, bugos-vraag
FAKE.mkdir()
JAVABIN = TMP / "java-bin"         # only the built-in java, so a test can take it away
JAVABIN.mkdir()
MARK = TMP / "started"             # what the fake java programs were asked to start
for _weg in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD", "BUGOS_JAVA",
             "JAVA_HOME", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_weg, None)
os.environ.update({
    "HOME": str(HOME), "XDG_DATA_HOME": str(HOME / ".local" / "share"), "XDG_CONFIG_HOME": str(HOME / ".config"),
    "XDG_CACHE_HOME": str(TMP / "cache"), "BUGOS_APPSTREAM": str(TMP / "appstream"), "LC_ALL": "en_US.UTF-8",
    "LANG": "en_US.UTF-8", "BUGOS_MEERDERE": "1", "BUGOS_WINKEL_GEEN_VERVERS": "1",
    "BUGOS_STORE_CATALOG": str(DATA / "store.json"), "NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1",
    "PYTHONPATH": str(PY), "PATH": f"{JAVABIN}:{FAKE}:/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
    "BUGOS_TEST_MARK": str(MARK), "BUGOS_VRAAG": str(FAKE / "bugos-vraag"),
})

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


def program(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return path


import bugos_store_direct as d  # noqa: E402

JAVA_ROOT = HOME / ".local" / "share" / "bugos" / "java"
CHOICE = HOME / ".config" / "bugos" / "java"


def code_of(fn) -> str:
    try:
        fn()
    except d.DirectError as e:
        return e.code
    return "ok"


def leftovers() -> list[str]:
    return sorted(p.name for p in JAVA_ROOT.glob(".*-*")) if JAVA_ROOT.is_dir() else []


# ======================================================================== 1. a local HTTPS server ===
CERT, KEYFILE = TMP / "cert.pem", TMP / "key.pem"
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(KEYFILE), "-out", str(CERT),
                "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
               capture_output=True, check=True, timeout=120)
os.environ["SSL_CERT_FILE"] = str(CERT)
ROUTES: dict[str, object] = {}   # path (with the query) -> bytes, (status, headers, bytes) or a callable(handler)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        route = ROUTES.get(self.path)
        if callable(route):
            route(self)
            return
        status, headers, data = (404, {}, b"not here") if route is None else \
            route if isinstance(route, tuple) else (200, {}, route)
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
_ctx.load_cert_chain(str(CERT), str(KEYFILE))
SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
SERVER.socket = _ctx.wrap_socket(SERVER.socket, server_side=True)
SERVER.daemon_threads = True
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
BASE = f"https://localhost:{SERVER.server_address[1]}"
os.environ["BUGOS_ADOPTIUM_API"] = f"{BASE}/v3"
ARCH = d.java_arch()


# ======================================================================== 2. JRE archives built here ===
def fake_java(name: str) -> bytes:
    """The bin/java of a fake JRE: answers -version, and notes what it was asked to start."""
    return (f'#!/bin/sh\nif [ "$1" = "-version" ]; then echo \'openjdk version "{name}"\' >&2; exit 0; fi\n'
            f'echo "{name} $*" >>"$BUGOS_TEST_MARK"\n').encode()


def jre(version: str, extra: list[tuple] = (), top: str | None = None) -> bytes:
    """A .tar.gz like Temurin's: one top folder with bin/java (setuid in the archive: it must not stay so), a release
    file, and a relative link inside (like legal/). extra: (name, kind, data_or_target) with kind f, l, c or d."""
    top = top or f"jdk-{version}-jre"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        def add(name: str, kind: str, data: bytes | str = b"", mode: int = 0o644) -> None:
            info = tarfile.TarInfo(name)
            info.mode = mode
            body = None
            if kind == "d":
                info.type = tarfile.DIRTYPE
            elif kind == "l":
                info.type, info.linkname = tarfile.SYMTYPE, str(data)
            elif kind == "c":
                info.type, info.devmajor, info.devminor = tarfile.CHRTYPE, 1, 3
            else:
                body = data if isinstance(data, bytes) else data.encode()
                info.size = len(body)
            tar.addfile(info, io.BytesIO(body) if body is not None else None)
        add(f"{top}/", "d", mode=0o755)
        add(f"{top}/bin/", "d", mode=0o755)
        add(f"{top}/bin/java", "f", fake_java(f"temurin-{version}"), mode=0o4755)
        add(f"{top}/release", "f", f'JAVA_VERSION="{version}"\n')
        add(f"{top}/NOTICE", "f", "notice\n")
        add(f"{top}/legal/java.base/NOTICE", "l", "../../NOTICE")
        for name, kind, data in extra:
            add(name, kind, data, mode=0o755)
    return buf.getvalue()


def publish(feature: int, version: str, archive: bytes | object, checksum: str | None = None,
            link: str | None = None) -> None:
    """Adoptium's answer for this feature (and the archive on 'GitHub')."""
    name = f"/github/OpenJDK{feature}U-jre_{ARCH}_linux_{version.replace('+', '_')}.tar.gz"
    ROUTES[name] = archive
    size = len(archive) if isinstance(archive, bytes) else 64 * 1024 * 100
    som = checksum or (hashlib.sha256(archive).hexdigest() if isinstance(archive, bytes) else "0" * 64)
    ROUTES[f"/v3/assets/latest/{feature}/hotspot?architecture={ARCH}&image_type=jre&os=linux&vendor=eclipse"] = \
        json.dumps([{"binary": {"image_type": "jre", "package": {"link": link or BASE + name, "checksum": som,
                                                                  "size": size, "name": name[8:]}},
                     "release_name": f"jdk-{version}", "vendor": "eclipse",
                     "version": {"openjdk_version": version}}]).encode()


# ======================================================================== 3. the API answer ===
publish(17, "17.0.13+11", jre("17.0.13+11"))
_info = d.java_resolve(17)
check(_info["version"] == "17.0.13+11" and _info["url"].startswith(BASE + "/github/") and len(_info["sha256"]) == 64
      and _info["size"] > 0 and _info["feature"] == 17,
      f"api: the newest Temurin JRE is read from Adoptium's answer ({_info['version']}, {_info['size']} bytes)")
_api17 = f"/v3/assets/latest/17/hotspot?architecture={ARCH}&image_type=jre&os=linux&vendor=eclipse"
_good = ROUTES[_api17]
_bad = {"not json": b"<html>", "empty list": b"[]", "http link": None, "no sha256": None, "other feature": None}
_bad_codes = []
for what in _bad:
    publish(17, "17.0.13+11", jre("17.0.13+11"))
    a = json.loads(ROUTES[_api17])
    if what == "http link":
        a[0]["binary"]["package"]["link"] = "http://localhost/x.tar.gz"
    elif what == "no sha256":
        a[0]["binary"]["package"]["checksum"] = "abc"
    elif what == "other feature":
        a[0]["version"]["openjdk_version"] = "21.0.5+11"
    ROUTES[_api17] = _bad[what] if _bad[what] is not None else json.dumps(a).encode()
    _bad_codes.append(code_of(lambda: d.java_resolve(17)))
ROUTES[_api17] = _good
check(_bad_codes == ["unresolved"] * len(_bad) and code_of(lambda: d.java_resolve(16)) == "invalid"
      and code_of(lambda: d.java_resolve("../17")) == "invalid",
      f"api: an answer that is not what we expect is 'unresolved'; a version the Store does not offer is refused ({_bad_codes})")
check(d.java_feature_of("1.8.0_432-b06") == 8 and d.java_feature_of("25.0.1") == 25
      and d.java_version_tuple("17.0.14+7") > d.java_version_tuple("17.0.13+11"),
      "versions: Java 8's '1.8.0_x' is feature 8; builds compare by their numbers")

# ======================================================================== 4. refused downloads ===
publish(17, "17.0.13+11", jre("17.0.13+11"), checksum="1" * 64)
check(code_of(lambda: d.java_install(17)) == "checksum" and not (JAVA_ROOT / "17").exists() and not leftovers(),
      "checksum: a download that does not match Adoptium's sha256 is refused; nothing installed, nothing left behind")
_outside = TMP / "evil"
_unsafe = {
    "a '..' name": [("jdk-17.0.13+11-jre/../../../../evil", "f", "x")],
    "an absolute name": [(str(_outside), "f", "x")],
    "a link outside": [("jdk-17.0.13+11-jre/lib/out", "l", "../../../../../../evil")],
    "an absolute link": [("jdk-17.0.13+11-jre/lib/abs", "l", "/etc/passwd")],
    "a device": [("jdk-17.0.13+11-jre/lib/null", "c", "")],
}
_codes = {}
for what, extra in _unsafe.items():
    publish(17, "17.0.13+11", jre("17.0.13+11", extra))
    _codes[what] = code_of(lambda: d.java_install(17))
check(all(c == "format" for c in _codes.values()) and not _outside.exists() and not (JAVA_ROOT / "17").exists()
      and not leftovers(), f"archive: '..', absolute names, links outside, absolute links and devices are refused "
      f"as a whole; nothing lands outside ({_codes})")
_nojava = io.BytesIO()
with tarfile.open(fileobj=_nojava, mode="w:gz") as _t:
    _i = tarfile.TarInfo("jdk/README")
    _i.size = 2
    _t.addfile(_i, io.BytesIO(b"hi"))
publish(17, "17.0.13+11", _nojava.getvalue())
check(code_of(lambda: d.java_install(17)) == "format" and not (JAVA_ROOT / "17").exists(),
      "archive: a download without bin/java is not a Java")

# ======================================================================== 5. install, update, remove ===
# The archive's own sha256: a gzip header holds the time it was made, so two archives made a second apart differ (this
# compared with the first publish's sum and failed now and then in CI).
_archive17 = jre("17.0.13+11")
publish(17, "17.0.13+11", _archive17)
_steps: list[tuple] = []
_state = d.java_install(17, lambda p, s, n: _steps.append((p, s, n)))
_java17 = JAVA_ROOT / "17" / "bin" / "java"
_modes = [p.lstat().st_mode for p in (JAVA_ROOT / "17").rglob("*")]
_notice = JAVA_ROOT / "17" / "legal" / "java.base" / "NOTICE"
# Each part on its own, so a failure says which one (it failed once in CI and passed on the next runs).
_parts = {"java runs": _java17.is_file() and os.access(_java17, os.X_OK), "binary": d.java_binary(17) == _java17,
          "no setuid": not any(m & (stat.S_ISUID | stat.S_ISGID) for m in _modes),
          "notice": _notice.is_file() and _notice.read_text() == "notice\n",
          "version": _state.get("version"), "sha256": d.java_installed_state(17).get("sha256") == hashlib.sha256(_archive17).hexdigest(),
          "installed": sorted(d.java_installed()), "leftovers": leftovers()}
check(_parts["java runs"] and _parts["binary"] and _parts["no setuid"] and _parts["notice"]
      and _parts["version"] == "17.0.13+11" and _parts["sha256"] and _parts["installed"] == [17]
      and not _parts["leftovers"],
      f"install: the JRE is in ~/.local/share/bugos/java/17 (bin/java runs, never setuid), with its version and sha256 "
      f"({_parts})")
check(_steps[0] == (0, 1, 3) and (0, 2, 3) in _steps and _steps[-1] == (100, 3, 3),
      f"install: progress in three steps, like a direct app ({_steps[0]}, {_steps[-1]})")
publish(21, "21.0.5+11", jre("21.0.5+11"))
check(d.java_check(17)["status"] == "current" and d.java_check(21)["status"] == "absent",
      "update: the same build is 'current', a version that is not installed is 'absent'")
publish(17, "17.0.14+7", jre("17.0.14+7"))
_c = d.java_check(17)
check(_c["status"] == "update" and _c["version"] == "17.0.14+7" and _c["installed"] == "17.0.13+11",
      f"update: a newer build at Adoptium is 'update' ({_c})")
publish(17, "17.0.12+7", jre("17.0.12+7"))
check(d.java_check(17)["status"] == "current", "update: an older build at Adoptium is not an update")
ROUTES.pop(_api17)
check(d.java_check(17)["status"] == "unresolved", "update: an answer that cannot be read is 'unresolved', no update")
publish(17, "17.0.14+7", jre("17.0.14+7"))
d.java_install(17)
check(d.java_installed_state(17)["version"] == "17.0.14+7" and b"17.0.14+7" in _java17.read_bytes() and not leftovers(),
      "update: installing again puts the new build in place of the old one")

# The choice for .jar files.
d.java_set_choice(17)
check(CHOICE.read_text() == "17\n" and d.java_choice() == 17 and code_of(lambda: d.java_set_choice(9)) == "invalid",
      "choice: ~/.config/bugos/java holds the feature number; a version the Store does not offer is refused")
CHOICE.write_text("../../etc\n")
check(d.java_choice() is None, "choice: a file with anything else in it means the built-in Java")
d.java_set_choice(17)

# ======================================================================== 6. the program ===
CLI = [sys.executable, "-m", "bugos_store_direct"]
publish(11, "11.0.25+9", jre("11.0.25+9"))
_p = subprocess.run(CLI + ["java-install", "11"], capture_output=True, text=True, timeout=120)
check(_p.returncode == 0 and d.parse_result(_p.stdout) == ("ok", "11.0.25+9") and "PROGRESS 0 1 3" in _p.stdout
      and d.parse_progress(_p.stdout) == (100, 3, 3) and (JAVA_ROOT / "11" / "bin" / "java").is_file(),
      f"program: java-install writes PROGRESS lines and 'RESULT ok <version>' ({_p.stdout[-60:]!r})")
_p = subprocess.run(CLI + ["java-list"], capture_output=True, text=True, timeout=60)
check(_p.stdout.splitlines() == [f"11\t11.0.25+9\t{JAVA_ROOT}/11/bin/java", f"17\t17.0.14+7\t{JAVA_ROOT}/17/bin/java"],
      f"program: java-list gives each version and its java program ({_p.stdout!r})")
publish(11, "11.0.26+4", jre("11.0.26+4"))
_p = subprocess.run(CLI + ["java-check"], capture_output=True, text=True, timeout=60)
_checked = json.loads(_p.stdout or "{}")
check(_checked.get("11", {}).get("status") == "update" and _checked.get("17", {}).get("status") == "current",
      f"program: java-check says per installed version whether there is a newer build ({_p.stdout.strip()})")
_p = subprocess.run(CLI + ["java-install", "12"], capture_output=True, text=True, timeout=60)
check(_p.returncode == 1 and d.parse_result(_p.stdout)[0] == "invalid", "program: a version that is not offered is refused")
publish(11, "11.0.26+4", jre("11.0.26+4"), checksum="2" * 64)
_p = subprocess.run(CLI + ["java-install", "11"], capture_output=True, text=True, timeout=60)
check(_p.returncode == 1 and d.parse_result(_p.stdout)[0] == "checksum"
      and d.java_installed_state(11)["version"] == "11.0.25+9" and not leftovers(),
      "program: a bad download ends with 'ERROR checksum' and the installed version stays")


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


publish(11, "11.0.27+1", slow)
_proc = subprocess.Popen(CLI + ["java-install", "11"], stdout=subprocess.PIPE, text=True)
_seen = ""
_t0 = time.time()
while "PROGRESS" not in _seen.split("PROGRESS 0 2 3")[-1] and time.time() - _t0 < 30:
    _seen += _proc.stdout.readline()
_proc.send_signal(signal.SIGTERM)
_rest, _ = _proc.communicate(timeout=30)
check(_proc.returncode == 3 and d.parse_result(_seen + _rest)[0] == "cancelled"
      and d.java_installed_state(11)["version"] == "11.0.25+9" and not leftovers(),
      f"program: Cancel (SIGTERM) during the download stops it; the installed version stays, nothing left ({_proc.returncode})")
d.java_set_choice(11)
_p = subprocess.run(CLI + ["java-remove", "11"], capture_output=True, text=True, timeout=60)
check(_p.returncode == 0 and d.parse_result(_p.stdout)[0] == "ok" and not (JAVA_ROOT / "11").exists()
      and d.java_choice() is None and set(d.java_installed()) == {17} and not leftovers(),
      "remove: java-remove takes the version away, and .jar files go back to the built-in Java")

# ======================================================================== 7. the built-in Java ===
_jvm = TMP / "jvm" / "java-25-openjdk-25.0.1.0.8-1.fc44.x86_64"
(_jvm / "bin").mkdir(parents=True)
program(_jvm / "bin" / "java", 'if [ "$1" = "-version" ]; then echo \'openjdk version "25.0.1" 2025-10-21\' >&2; '
        'exit 0; fi\necho "builtin $*" >>"$BUGOS_TEST_MARK"')
(JAVABIN / "java").symlink_to(_jvm / "bin" / "java")
_b = d.builtin_java(run=False)
check(_b is not None and _b["version"] == "" and _b["path"] == str(JAVABIN / "java"),
      "built in: without a release file and without running java, the version is not known yet")
_b = d.builtin_java()
check(_b is not None and _b["version"] == "25.0.1" and _b["feature"] == 25 and _b["home"] == str(_jvm),
      f"built in: else `java -version` says it ({_b})")
(_jvm / "release").write_text('IMPLEMENTOR="Red Hat, Inc."\nJAVA_VERSION="25.0.2"\n')
os.utime(_jvm / "bin" / "java", ns=(10**9, 10**9))   # (remembered per real path and time: an update changes both)
_b = d.builtin_java(run=False)
check(_b is not None and _b["version"] == "25.0.2" and _b["feature"] == 25,
      f"built in: the 'release' file next to bin/ gives the version without starting java ({_b})")
_path = os.environ["PATH"]
os.environ["PATH"] = f"{FAKE}:/nothing"
check(d.builtin_java() is None, "built in: without the java command there is no built-in Java")
os.environ["PATH"] = _path

# ======================================================================== 8. bugos-jar ===
_jar_copy = TMP / "bugos-jar"
_jar_copy.write_text((BIN / "bugos-jar").read_text().replace("/usr/share/bugos", str(DATA)))
program(FAKE / "bugos-vraag", f'printf "%s\\n" "$@" >>"{TMP}/dialogs"')
_jarfile = TMP / "Downloads" / "Tool.jar"
_jarfile.parent.mkdir()
_jarfile.write_bytes(b"PK\x03\x04")


def run_jar(env_extra: dict | None = None) -> str:
    MARK.unlink(missing_ok=True)
    env = {**os.environ, **(env_extra or {})}
    subprocess.run(["bash", str(_jar_copy), str(_jarfile)], env=env, capture_output=True, timeout=60)
    return MARK.read_text().strip() if MARK.exists() else ""


d.java_set_choice(None)
check(run_jar() == f"builtin -jar {_jarfile}", "bugos-jar: nothing chosen: the built-in java")
d.java_set_choice(17)
check(run_jar() == f"temurin-17.0.14+7 -jar {_jarfile}", "bugos-jar: the version chosen in the Store")
program(TMP / "test-java", 'echo "BUGOS_JAVA $*" >>"$BUGOS_TEST_MARK"')
check(run_jar({"BUGOS_JAVA": str(TMP / "test-java")}) == f"BUGOS_JAVA -jar {_jarfile}", "bugos-jar: BUGOS_JAVA wins")
CHOICE.write_text("21\n")
check(run_jar() == f"builtin -jar {_jarfile}", "bugos-jar: the chosen version is gone: the built-in java")
CHOICE.write_text("17; touch /tmp/x\n")
check(run_jar() == f"builtin -jar {_jarfile}", "bugos-jar: anything but a number in the file: the built-in java")
d.java_set_choice(None)

# ======================================================================== 9. the Store's Java page ===
program(FAKE / "flatpak", "exit 0")
program(FAKE / "busctl", "exit 1")


def load_store():
    copy = TMP / "bugos-store"
    copy.write_text((BIN / "bugos-store").read_text(encoding="utf-8").replace("/usr/lib/bugos/python", str(PY)),
                    encoding="utf-8")
    loader = importlib.machinery.SourceFileLoader("bugos_store_java_test", str(copy))
    spec = importlib.util.spec_from_loader("bugos_store_java_test", loader)
    m = importlib.util.module_from_spec(spec)
    sys.modules["bugos_store_java_test"] = m
    loader.exec_module(m)
    return m


winkel = load_store()
winkel.DIRECT_CMD = CLI
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
QIcon.setThemeSearchPaths([str(ROOT / "system_files" / "usr" / "share" / "icons")] + QIcon.themeSearchPaths())
QIcon.setThemeName("BugOS")
winkel.start = lambda *a: True
winkel.APP_MAPPEN = [TMP / "no-system-apps"]
winkel.vraag_ja = lambda *a, **k: True


def wait(cond, ms: int = 20000) -> bool:
    clock = QElapsedTimer()
    clock.start()
    while not cond() and clock.elapsed() < ms:
        app.processEvents()
    return bool(cond())


w = winkel.Winkel(json.loads((DATA / "store.json").read_text(encoding="utf-8")))
w.show()
JAVA = next(a for a in w.cat["apps"] if a["id"] == "org.openjdk.Java")


def open_page():
    w.toon_pick(JAVA)
    app.processEvents()
    return w.pagina.java


def row(deel, feature: int):
    return next(r for r in deel.rijen if r.feature == feature)


_jd = open_page()
wait(lambda: not w._java_kijkt, 15000)
check(_jd is not None and _jd.ingebouwd.text() == "Java 25 (OpenJDK 25.0.2)" and w.pagina.veilig.isVisibleTo(w)
      and not w.pagina.installeer_knop.isVisibleTo(w),
      f"page: Java's page says which version is built in ({_jd.ingebouwd.text() if _jd else '-'})")
_texts = " ".join(lbl.text() for lbl in w.pagina.findChildren(winkel.QLabel))
check(all(s in _texts for s in ("Other Java versions", "Technic", "CurseForge", "Prism", "official launcher",
                                "own Java", "Java path")),
      "page: it explains that Minecraft launchers bring their own Java, and what other versions are for")
check([r.feature for r in _jd.rijen] == [8, 11, 17, 21, 25] and "Built into BugOS" in row(_jd, 25).uitleg.text()
      and not row(_jd, 25).knop.isVisibleTo(w) and row(_jd, 25).kopieer.isVisibleTo(w)
      and row(_jd, 8).knop.text() == "Install" and row(_jd, 8).knop.isVisibleTo(w)
      and "Not installed" in row(_jd, 8).uitleg.text(),
      "page: a row per LTS version: 25 is built in (path to copy), the others can be installed")
_r17 = row(_jd, 17)
check("Eclipse Temurin 17.0.14+7" in _r17.uitleg.text() and str(_java17) in _r17.uitleg.text()
      and _r17.weg.isVisibleTo(w) and _r17.kopieer.isVisibleTo(w) and not _r17.knop.isVisibleTo(w),
      f"page: an installed version shows its build and the path of its java, with Copy path and Remove "
      f"({_r17.uitleg.text()!r})")
_r17.kopieer.click()
check(QApplication.clipboard().text() == str(_java17) and str(_java17) in w.pagina.melding.tekst.text(),
      f"page: Copy path puts .../17/bin/java on the clipboard ({QApplication.clipboard().text()!r})")
check([b.text() for b in _jd.keuze.knoppen] == ["Built in", "Java 17"] and _jd.keuze.nummer() == 0,
      "page: 'Use for .jar files' offers the built-in Java and the installed versions; built in by default")
_jd.keuze.knoppen[1].click()
app.processEvents()
check(CHOICE.read_text() == "17\n" and "Java 17" in w.pagina.melding.tekst.text(),
      f"page: choosing Java 17 for .jar files writes it for bugos-jar ({w.pagina.melding.tekst.text()!r})")

# Install Java 21 through the queue.
publish(21, "21.0.5+11", jre("21.0.5+11"))
row(_jd, 21).knop.click()
check(w.queue and w.queue[-1].tool == "java" and w.queue[-1].app_id == "org.openjdk.Java.21"
      and w.queue[-1].name == "Java 21" and w.naam_van("org.openjdk.Java.21") == "Java 21",
      "page: Install puts 'Java 21' in the download queue (bugos-store-direct java-install does the work)")
wait(lambda: not w.queue_busy())
_jd = w.pagina.java
_r21 = row(_jd, 21)
check(w.queue[-1].state == "done" and (JAVA_ROOT / "21" / "bin" / "java").is_file()
      and "Java 21 is installed" in w.pagina.melding.tekst.text() and str(JAVA_ROOT / "21" / "bin" / "java")
      in _r21.uitleg.text() and _r21.kopieer.isVisibleTo(w) and not _r21.knop.isVisibleTo(w)
      and [b.text() for b in _jd.keuze.knoppen] == ["Built in", "Java 17", "Java 21"] and _jd.keuze.nummer() == 1,
      f"page: installed: its path, Copy path, and it can be chosen for .jar files ({w.pagina.melding.tekst.text()!r})")
# A newer build: Update.
publish(21, "21.0.6+7", jre("21.0.6+7"))
w.java_kijk(opnieuw=True)
wait(lambda: (w.java_status.get(21) or {}).get("status") == "update", 15000)
app.processEvents()
_r21 = row(w.pagina.java, 21)
check(_r21.knop.isVisibleTo(w) and _r21.knop.text() == "Update" and "newer version: 21.0.6+7" in _r21.uitleg.text(),
      f"page: a newer build at Adoptium shows 'Update' ({_r21.knop.text()!r}, {_r21.uitleg.text()!r})")
_r21.knop.click()
wait(lambda: not w.queue_busy())
check(d.java_installed_state(21)["version"] == "21.0.6+7" and "Java 21 has been updated" in w.pagina.melding.tekst.text()
      and not row(w.pagina.java, 21).knop.isVisibleTo(w),
      f"page: Update installs the newer build ({w.pagina.melding.tekst.text()!r})")
# A download that does not pass the check.
publish(8, "1.8.0_432-b06", jre("1.8.0_432-b06"), checksum="3" * 64)
row(w.pagina.java, 8).knop.click()
wait(lambda: not w.queue_busy())
_r8 = row(w.pagina.java, 8)
check(w.queue[-1].state == "failed" and "did not pass BugOS's check" in w.pagina.melding.tekst.text()
      and _r8.knop.text() == "Try again" and not (JAVA_ROOT / "8").exists(),
      f"page: a download that fails the sha256 check is not installed, and says so ({w.pagina.melding.tekst.text()!r})")
# Cancel while it downloads.
publish(8, "1.8.0_432-b06", slow)
row(w.pagina.java, 8).knop.click()
wait(lambda: w.voortgang is not None and w.voortgang[1] == 2, 20000)
_running = row(w.pagina.java, 8).knop.text()
_can_cancel = row(w.pagina.java, 8).stop.isVisibleTo(w)
w.cancel_app("org.openjdk.Java.8")
wait(lambda: not w.queue_busy())
check(_running.startswith("Installing…") and _can_cancel and w.queue[-1].state == "cancelled"
      and not (JAVA_ROOT / "8").exists() and not leftovers() and "cancelled" in w.pagina.melding.tekst.text(),
      f"page: 'Installing… n%' with Cancel; Cancel stops it and leaves nothing ({_running!r}, {w.queue[-1].state})")
# Remove the chosen one: .jar files go back to the built-in Java.
w.pagina.java.keuze.knoppen[2].click()
app.processEvents()
check(d.java_choice() == 21, "page: Java 21 chosen for .jar files")
row(w.pagina.java, 21).weg.click()
wait(lambda: not w.queue_busy())
_jd = w.pagina.java
check(not (JAVA_ROOT / "21").exists() and "Java 21 has been removed" in w.pagina.melding.tekst.text()
      and d.java_choice() is None and [b.text() for b in _jd.keuze.knoppen] == ["Built in", "Java 17"]
      and _jd.keuze.nummer() == 0 and row(_jd, 21).knop.text() == "Install",
      f"page: Remove takes it away; .jar files use the built-in Java again ({w.pagina.melding.tekst.text()!r})")
# The Downloads list shows the Java versions like apps.
_rows = [winkel.QueueRij(i, w) for i in w.queue if i.tool == "java"]
check(_rows and all(r.titel.text().startswith("Java ") and not r.open_.isVisibleTo(w) for r in _rows),
      "Downloads: Java versions are listed by name, without 'Open'")
# Without java on the computer.
os.environ["PATH"] = str(FAKE)
_jd = open_page()
check("not on this computer" in _jd.ingebouwd.text() and row(_jd, 25).knop.isVisibleTo(w)
      and "Built into BugOS" not in row(_jd, 25).uitleg.text(),
      f"page: without java it says so, and every version can be installed ({_jd.ingebouwd.text()!r})")
os.environ["PATH"] = _path
w.close()

SERVER.shutdown()
print()
print("All good." if not failures else f"{failures} failure(s).")
sys.stdout.flush()
os._exit(1 if failures else 0)
