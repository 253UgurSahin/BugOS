#!/usr/bin/env python3
"""Test of bugos-open-link: a web link while nobody chose a default browser (B428).

  - it is the last choice for http and https, no app list offers it, and HTML files keep their app;
  - it opens web addresses only, and gives them on unchanged;
  - with a browser on the computer the link goes there: the one picked in Welcome, else a real browser before another app;
  - without one there is one question with the way to the Store, or it says that a browser is being installed;
  - Settings > Default apps shows the browser that gets the links, never this program.

Nothing on your computer changes. Usage:  python3 tools/test_open_link.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYS = ROOT / "system_files"
PROGRAM = SYS / "usr/bin/bugos-open-link"
TMP = Path(tempfile.mkdtemp(prefix="bugos-open-link-"))
HOME, BIN, SHARE = TMP / "home", TMP / "bin", TMP / "share"
APPS = SHARE / "applications"
for folder in (HOME, BIN, APPS):
    folder.mkdir(parents=True)
(TMP / "run").mkdir(mode=0o700)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_DATA_HOME=str(HOME / ".local/share"),
                  XDG_DATA_DIRS=str(SHARE), XDG_RUNTIME_DIR=str(TMP / "run"), LC_ALL="C.UTF-8", LANG="C.UTF-8",
                  QT_QPA_PLATFORM="offscreen", BUGOS_PYTHON=str(SYS / "usr/lib/bugos/python"), BUGOS_MEERDERE="1",
                  PATH=f"{BIN}:{os.environ.get('PATH', '/usr/bin')}", PYTHONDONTWRITEBYTECODE="1")
os.environ.pop("LANGUAGE", None)
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
sys.dont_write_bytecode = True
sys.path.insert(0, os.environ["BUGOS_PYTHON"])
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


LOG, PICKED, BUSY, DEFAULT = (TMP / n for n in ("log", "picked", "busy", "default"))


def script(name: str, text: str) -> None:
    (BIN / name).write_text("#!/bin/sh\n" + text)
    (BIN / name).chmod(0o755)


for name in ("gio", "bugos-store"):
    script(name, f'{{ printf "%s" "{name}"; printf "|%s" "$@"; echo; }} >>"{LOG}"\n')
script("bugos-browser", f'case "$1" in status) cat "{PICKED}" ;; installing) cat "{BUSY}" ;; esac 2>/dev/null\n')
script("xdg-mime", f'[ "$1 $2" = "query default" ] && cat "{DEFAULT}"\n')
script("logger", "exit 0\n")


def started() -> list[str]:
    """What was started since the last time (a moment, because the program does not wait for it)."""
    end = time.monotonic() + 3
    while not LOG.exists() and time.monotonic() < end:
        time.sleep(0.05)
    time.sleep(0.1)
    lines = LOG.read_text().splitlines() if LOG.exists() else []
    LOG.unlink(missing_ok=True)
    return lines


def apps(**kinds: str) -> None:
    """The apps on the computer that open web links: name=the lines of its launcher."""
    for f in APPS.iterdir():
        f.unlink()
    for name, lines in kinds.items():
        (APPS / f"org.example.{name}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName={name}\nExec=x %u\n{lines}")
    ids = "".join(f"org.example.{name}.desktop;" for name in kinds)
    (APPS / "mimeinfo.cache").write_text(f"[MIME Cache]\nx-scheme-handler/http={ids}\nx-scheme-handler/https={ids}\n")


def link(*args: str) -> int:
    return subprocess.run([sys.executable, str(PROGRAM), *args], stderr=subprocess.DEVNULL, timeout=60).returncode


# ------------------------------------------------------------------------------------ the last choice, and hidden ---
lines = (SYS / "etc/xdg/kde-mimeapps.list").read_text().splitlines()
web = [x for x in lines if x.startswith(("x-scheme-handler/http=", "x-scheme-handler/https=", "text/html="))]
check(web == [f"x-scheme-handler/{s}=bugos-open-link.desktop;" for s in ("http", "https")],
      f"web links go to bugos-open-link when nobody chose a browser; HTML files keep their app ({web})")
launcher = SYS / "usr/share/applications/bugos-open-link.desktop"
entry = launcher.read_text() if launcher.exists() else ""
check("\nNoDisplay=true\n" in entry and "\nExec=bugos-open-link %u\n" in entry and "MimeType" not in entry,
      "it is not in Start, and it does not say that it opens links: no list of apps offers it")
if not PROGRAM.exists():
    print("FAIL  there is no bugos-open-link")
    sys.exit(1)

import bugos_config as bi  # noqa: E402
import bugos_open_link as ol  # noqa: E402
from bugos_ui import maak_app  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402

# ------------------------------------------------------------------------------------------------- addresses ---
LINK = "https://example.org/a%20b?x=1&y=2#frag"
good = {LINK: "example.org", "HTTP://Example.ORG:8080/": "example.org", "https://bank.example@evil.example/": "evil.example",
        "https://example.org/a b?q='\"$(id)`": "example.org", "http://[::1]:8080/": "::1"}
bad = ["", "https://", "http:example", "example.org", "-h", "--zoek", "file:///etc/passwd", "ftp://example.org/x",
       "javascript:alert(1)", "https://example.org/\nx", "https://example.org/\x1b[2J", "https://[broken/"]
check({a: ol.host(a) for a in good} == good, f"web addresses, and the site that the question names ({[ol.host(a) for a in good]})")
check([a for a in bad if ol.host(a)] == [], f"nothing else is an address ({[a for a in bad if ol.host(a)]})")
apps(Browser="Categories=Network;WebBrowser;\n")
codes = [link(*a) for a in ((), ("--zoek", "x"), ("file:///etc/passwd",), (LINK, "--private-window"))]
check(codes == [2, 2, 2, 2] and not LOG.exists(), f"the program refuses what is not one web address, and starts nothing ({codes})")

# --------------------------------------------------------------------------------- a browser is on the computer ---
code, out = link(LINK), started()
check(code == 0 and out == [f"gio|launch|{APPS}/org.example.Browser.desktop|{LINK}"],
      f"a browser that was just installed gets the link, unchanged and once ({code}, {out})")
apps(Aaa="", Browser="Categories=Network;WebBrowser;\n", Zoo="Categories=Network;WebBrowser;\n", Hidden="NoDisplay=true\n")
picks = [ol.installed_browser()]
for name in ("org.example.Zoo", "org.example.Gone"):
    PICKED.write_text(f"{name}\n")
    picks.append(ol.installed_browser())
apps(Aaa="", Hidden="NoDisplay=true\n")
picks.append(ol.installed_browser())
apps(Hidden="NoDisplay=true\n")
picks.append(ol.installed_browser())
check(picks == [f"org.example.{n}.desktop" for n in ("Browser", "Zoo", "Browser", "Aaa")] + [""],
      f"the browser picked in Welcome first, then a real browser, then another app, never a hidden one ({picks})")

# --------------------------------------------------------------------------------- Settings > Apps > Default apps ---
DEFAULT.write_text("bugos-open-link.desktop\n")
none = bi.standaard_app("internet")
apps(Browser="Categories=Network;WebBrowser;\n")
(APPS / "bugos-open-link.desktop").write_text(entry)
one, offered, more = bi.standaard_app("internet"), bi.apps_voor("internet"), bi.alle_apps("en")
check((none, one) == ("", "org.example.Browser.desktop"),
      f"Default apps: nothing chosen yet without a browser; with one: the browser that gets the links ({none!r}, {one!r})")
check(offered == [("org.example.Browser.desktop", "Browser")] and offered == more,
      f"Default apps and Open with offer the browser once, and never this program ({offered}, {more})")
DEFAULT.write_text("org.example.Zoo.desktop\n")
check(bi.standaard_app("internet") == "org.example.Zoo.desktop", "Default apps: a browser that you chose stays what it was")

# ----------------------------------------------------------------------------------------------- the question ---
apps()
app = maak_app("bugos-open-link", "bugos-open-link", ["bugos-open-link"])


def shown(d) -> tuple[str, str, list[str]]:
    d.show()
    QTest.qWait(100)
    return d.kop.text(), d.uitleg.text(), [b.text() for b in d.findChildren(QPushButton) if b.isVisible()]


d = ol.question(LINK)
seen = shown(d)
check(seen == ("You need a browser to open this link", "example.org", ["Cancel", "Get a browser"]) and d.windowTitle() == seen[0],
      f"without a browser: one question, with the site of the link ({seen})")
d.tweede_start(["https://other.example/x"])
d.tweede_start(["--zoek"])
check(d.uitleg.text() == "other.example", f"another link while it is open: the same window ({d.uitleg.text()!r})")
d.nee.click()
check(not d.isVisible() and not LOG.exists(), "Cancel starts nothing")
d = ol.question(LINK)
shown(d)
d.ja.click()
out = started()
check(not d.isVisible() and out == ["bugos-store|--zoek|browser"], f"Get a browser: the Store on its browsers ({out})")
BUSY.write_text("Firefox\n")
d = ol.question(LINK)
seen = shown(d)
d.ja.click()
time.sleep(0.3)
check(seen == ("Firefox is being installed", "Open the link again when that's done.", ["OK"]) and not LOG.exists(),
      f"a browser is being installed now: it says so ({seen})")

print()
print("All good." if not failures else f"{failures} failure(s).")
sys.stdout.flush()
shutil.rmtree(TMP, ignore_errors=True)
os._exit(1 if failures else 0)
