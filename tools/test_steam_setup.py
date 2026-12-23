#!/usr/bin/env python3
"""Test of "I'm going to play games" in BugOS Welcome really installing Steam (gaming proposal, phase 0).

The bug: Welcome said Steam "is in the start menu, or is still being downloaded", but on a fresh install nothing
installed Steam (Kinoite has no steam package, so standaard-apps.txt stays empty and bugos-first-boot has nothing to
do).

What we check, with fake programs (flatpak, nmcli, busctl, notify-send) and a fake clock:
  1. bugos_store_request: the small state files the Store writes for an install another program asked for; a bad id
     never becomes a path.
  2. The Store: `bugos-store --install <id>` puts an app of the BugOS selection in its own install queue (the same queue
     as a click on Install), shows the Downloads list, and writes the state (running, done, failed, cancelled). An app
     that is already installed: its page says so. An app outside the BugOS selection: nothing. Twice: queued once.
  3. Welcome's Jij page: the right text for each state: Steam already there, Steam will be installed (online), no
     internet yet, and a phone hotspot. The switch no longer promises that Steam is already in the start menu.
  4. 'Let's go': Steam there: started silently once (A-10). Not there: the wish is written and the helper is started
     (once), as its own user service.
  5. The helper (bugos-welcome --steam): no wish: nothing; online: asks the Store, follows its queue and starts Steam
     silently once it is installed; offline or a hotspot: waits, says so once, keeps the wish; cancelled in the Store:
     forgets the wish; failed: keeps it, tries again at the next sign-in, and stops after MAX_ATTEMPTS; one helper at a
     time; the whole way from Welcome through the real Store queue to the silent start.
  6. `bugos-welcome --steam` as a program: stops at once without a wish, without loading PySide6.

Nothing on your computer changes: a temporary home folder, fake programs, no internet.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_steam_setup.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-steam-setup-test-"))
HOME_DIR = TMP / "home"
(HOME_DIR / ".config").mkdir(parents=True)
RUN = TMP / "run"
RUN.mkdir()
os.environ.update(HOME=str(HOME_DIR), XDG_CONFIG_HOME=str(HOME_DIR / ".config"), XDG_DATA_HOME=str(HOME_DIR / ".local/share"),
                  XDG_CACHE_HOME=str(TMP / "cache"), XDG_RUNTIME_DIR=str(RUN), BUGOS_APPSTREAM=str(TMP / "appstream"),
                  BUGOS_FLATPAK_SYSTEM_DIR=str(TMP / "flatpak"), LC_ALL="en_US.UTF-8", BUGOS_MEERDERE="1",
                  BUGOS_WINKEL_GEEN_VERVERS="1")
for _name in ("LANGUAGE", "LANG", "LC_MESSAGES", "WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP",
             "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD"):
    os.environ.pop(_name, None)

STEAM = "com.valvesoftware.Steam"
FAKE_BIN = TMP / "fake-bin"
FAKE_BIN.mkdir()
LOG = TMP / "flatpak.log"
LOG.write_text("")
INSTALLED = TMP / "installed.txt"   # what the fake flatpak has installed
INSTALLED.write_text("")
NET = TMP / "net"               # what the fake nmcli says: full, none, limited, unknown
NET.write_text("full")
METERED = TMP / "metered"       # what the fake busctl says about NetworkManager's Metered (u 0..4)
METERED.write_text("2")
NOTIFY_LOG = TMP / "notify.log"
NOTIFY_LOG.write_text("")
DEPLOY = TMP / "flatpak" / "app"

# A fake flatpak, as in test_store_queue.py, that also puts the app where Flatpak deploys it (current/active), so the
# helper sees it. QUEUE_FAIL=<id>: that install fails. QUEUE_SLOW=<id>: that install takes 20 seconds.
(FAKE_BIN / "flatpak").write_text(f'''#!/usr/bin/bash
case "$1 $2 $3" in
    "list --app --columns=application") /usr/bin/cat "{INSTALLED}"; exit 0 ;;
    "list --app --columns=application,name,origin")
        while read -r i; do [ -n "$i" ] && printf '%s\\t%s\\tflathub\\n' "$i" "${{i##*.}}"; done < "{INSTALLED}"; exit 0 ;;
esac
if [ "$1" = info ]; then /usr/bin/grep -qx "$2" "{INSTALLED}"; exit $?; fi
if [ "$1" = install ]; then
    id="$5"
    echo "start install $id" >> "{LOG}"
    printf 'Installing 1/1… ████▌      45%%  1.2 MB/s  00:05\\r'
    if [ "$id" = "$QUEUE_SLOW" ]; then
        trap 'echo "stopped install $id" >> "{LOG}"; exit 143' TERM
        for _ in $(seq 200); do /usr/bin/sleep 0.1; done
    fi
    /usr/bin/sleep 0.3
    if [ "$id" = "$QUEUE_FAIL" ]; then
        echo "end install $id (failed)" >> "{LOG}"; echo "error: Unable to connect"; exit 1
    fi
    echo "$id" >> "{INSTALLED}"
    /usr/bin/mkdir -p "{DEPLOY}/$id/x86_64/stable/abc123"
    /usr/bin/touch "{DEPLOY}/$id/x86_64/stable/abc123/metadata"
    /usr/bin/ln -sfn abc123 "{DEPLOY}/$id/x86_64/stable/active"
    /usr/bin/ln -sfn x86_64/stable "{DEPLOY}/$id/current"
    echo "end install $id" >> "{LOG}"
    exit 0
fi
exit 0
''')
(FAKE_BIN / "nmcli").write_text(f'''#!/usr/bin/bash
net="$(/usr/bin/cat "{NET}")"
case "$*" in
    *CONNECTIVITY*) echo "$net" ;;
    *STATE*) if [ "$net" = none ]; then echo disconnected; else echo connected; fi ;;
    *) exit 1 ;;
esac
''')
(FAKE_BIN / "busctl").write_text(f'#!/usr/bin/bash\necho "u $(/usr/bin/cat "{METERED}")"\n')
(FAKE_BIN / "notify-send").write_text(f'#!/usr/bin/bash\nprintf "%s\\n" "$*" >> "{NOTIFY_LOG}"\n')
for _p in FAKE_BIN.iterdir():
    _p.chmod(0o755)
os.environ["PATH"] = f"{FAKE_BIN}:/usr/bin:/bin"

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


def load(name: str, source: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(source))
    spec = importlib.util.spec_from_loader(name, loader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    loader.exec_module(m)
    return m


_NOTIFICATIONS: list[str] = []   # the helper's notifications in part 5 (recorded in order, see ss.notify below)


def notifications() -> list[str]:
    return list(_NOTIFICATIONS)


def wait_for_notifications(_n: int) -> list[str]:
    return notifications()


def place_steam() -> None:
    """Steam installed (as the fake flatpak does it)."""
    d = DEPLOY / STEAM / "x86_64" / "stable" / "abc123"
    d.mkdir(parents=True, exist_ok=True)
    (d / "metadata").touch()
    (d.parent / "active").unlink(missing_ok=True)
    (d.parent / "active").symlink_to("abc123")
    (DEPLOY / STEAM / "current").unlink(missing_ok=True)
    (DEPLOY / STEAM / "current").symlink_to("x86_64/stable")
    if STEAM not in INSTALLED.read_text().split():
        with INSTALLED.open("a") as f:
            f.write(STEAM + "\n")


def remove_steam() -> None:
    import shutil
    shutil.rmtree(DEPLOY / STEAM, ignore_errors=True)
    INSTALLED.write_text("\n".join(i for i in INSTALLED.read_text().split() if i != STEAM) + "\n")


# ======================================================================== 1. bugos_store_request ===
import bugos_store_request as sr  # noqa: E402

check(sr.folder() == RUN / "bugos" / "store-requests",
      f"request states live in the session's runtime folder ({sr.folder()})")
check(sr.read_state(STEAM) == "" and sr.write_state(STEAM, "running") and sr.read_state(STEAM) == "running",
      "request state: nothing at first, then what the Store wrote")
check(not sr.write_state("../../evil.App.x", "done") and not sr.write_state(STEAM, "weird")
      and not (TMP / "evil.App.x").exists() and sr.read_state("../etc/passwd") == "",
      "request state: a bad app id or an unknown state is never written (no path tricks)")
sr.clear_state(STEAM)
check(sr.read_state(STEAM) == "", "request state: cleared")

# ======================================================================== 2. the Store: --install ===
store_mod = load("bugos_store_steam_test", BIN / "bugos-store")
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
store_mod.start = lambda *a: True
store_mod.APP_MAPPEN = [TMP / "applications"]
CAT = store_mod.lees_catalogus(ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json")


def wait(condition, ms: int = 10000) -> bool:
    timer = QElapsedTimer()
    timer.start()
    while not condition() and timer.elapsed() < ms:
        app.processEvents()
    return bool(condition())


check(any(a["id"] == STEAM for a in CAT["apps"]), "Steam is in the BugOS selection of the Store (store.json)")
w = store_mod.Winkel(CAT)
w.show()
wait(lambda: False, 100)
os.environ["QUEUE_SLOW"] = STEAM
w.open_opdracht(["--install", STEAM])
check(len(w.queue) == 1 and w.queue[0].app_id == STEAM and w.queue[0].kind == "install"
      and w.app_state(STEAM) == "running" and w.queue[0].args[-1] == STEAM,
      f"--install: Steam goes into the Store's own install queue ({[(i.app_id, i.state) for i in w.queue]})")
check(w.queue_shown() and w.queue_knop.isVisible() and w.queue_knop.text() == "Installing 1 app",
      f"--install: the Store shows its Downloads list, with progress ({w.queue_knop.text()!r})")
check(sr.read_state(STEAM) == "running",
      f"--install: the Store writes the state for whoever asked ({sr.read_state(STEAM)!r})")
w.tweede_start(["--install", STEAM])   # asked again (Welcome and the sign-in helper), the Store was already open
check(len(w.queue) == 1, "--install twice: queued once")
check(wait(lambda: f"start install {STEAM}" in LOG.read_text(), 4000), "the fake flatpak runs the install")
w.cancel_app(STEAM)
check(wait(lambda: not w.queue_busy(), 20000) and sr.read_state(STEAM) == "cancelled" and STEAM not in w.flatpaks,
      f"cancel in the Store: the state says 'cancelled' ({sr.read_state(STEAM)!r})")
os.environ.pop("QUEUE_SLOW")
os.environ["QUEUE_FAIL"] = STEAM
w.open_opdracht(["--install", STEAM])
check(wait(lambda: not w.queue_busy(), 20000) and sr.read_state(STEAM) == "failed" and w.app_state(STEAM) == "failed",
      f"a failed install: the state says 'failed', and the Store offers Try again ({sr.read_state(STEAM)!r})")
os.environ.pop("QUEUE_FAIL")
w.retry_queue_item(next(i for i in w.queue if i.app_id == STEAM))
check(wait(lambda: sr.read_state(STEAM) == "running", 4000) or sr.read_state(STEAM) == "done",
      "Try again in the Store: the state follows the new attempt")
check(wait(lambda: not w.queue_busy(), 20000) and sr.read_state(STEAM) == "done" and STEAM in w.flatpaks,
      f"installed: the state says 'done' and Steam is installed ({sr.read_state(STEAM)!r})")
sr.clear_state(STEAM)
_before = len(w.queue)
w.open_opdracht(["--install", STEAM])
check(len(w.queue) == _before and w.stapel.currentIndex() == 1 and w.pagina_id == STEAM
      and "already installed" in w.pagina.melding.tekst.text() and sr.read_state(STEAM) == "done",
      f"--install for an installed app: its page says so, nothing queued ({w.pagina.melding.tekst.text()!r})")
_before = len(w.queue)
for _odd in (["--install", "org.example.NotInTheSelection"], ["--install", "../../etc"], ["--install"]):
    w.open_opdracht(_odd)
check(len(w.queue) == _before and not w.queue_busy() and sr.read_state("org.example.NotInTheSelection") == "",
      "--install only takes apps of the BugOS selection: anything else queues nothing")
w.sluit_na = False
w.hide()
remove_steam()
sr.clear_state(STEAM)

# ======================================================================== 3. Welcome's page 'What will you do?' ===
welcome = load("bugos_welkom_steam_test", BIN / "bugos-welcome")
ss = welcome.steam_setup
_started: list = []
welcome.start = lambda *a: _started.append(a) or True


def jij_with(command: tuple, net: str):
    welcome.steam_opdracht = lambda: command
    ss.net_state = lambda: net
    j = welcome.Jij()
    j.gamer.schuif.setChecked(True)
    j.bij_volgende()
    return j


def visible(j) -> list[str]:
    return [n for n in ("steam_uitleg", "steam_queue_note", "steam_nog") if not getattr(j, n).isHidden()]


_real_net_state = ss.net_state
_j0 = welcome.Jij()
_switch_text = " ".join(x.text() for x in _j0.gamer.findChildren(welcome.QLabel))
check("will be soon" not in _switch_text and "Steam is in the start menu" not in _switch_text
      and "BugOS installs Steam for you through the Store" in _switch_text,
      "the switch no longer promises Steam is in the start menu; it says BugOS installs it through the Store")
j = jij_with(("flatpak", "run", STEAM), "offline")
check(visible(j) == ["steam_uitleg"] and "Steam is set up after" in j.steam_uitleg.text()
      and j.steam_straks[:4] == ("flatpak", "run", STEAM, "-silent") and not j.steam_wanted,
      f"Steam already installed: set up silently after 'Let's go', and that is what it says ({visible(j)})")
j = jij_with((), "online")
check(visible(j) == ["steam_queue_note"] and "Steam is installed after" in j.steam_queue_note.text()
      and "Downloads" in j.steam_queue_note.text() and j.steam_wanted and j.steam_straks == (),
      f"not installed, online: the Store installs Steam after 'Let's go', progress under Downloads ({visible(j)})")
j = jij_with((), "offline")
check(visible(j) == ["steam_nog"] and "not online yet" in j.steam_nog.text()
      and "as soon as you are online" in j.steam_nog.text() and "still being downloaded" not in j.steam_nog.text()
      and j.steam_wanted,
      f"not installed, no internet: installed by itself once online, also after a restart ({j.steam_nog.text()!r})")
j = jij_with((), "metered")
check(visible(j) == ["steam_nog"] and "data plan" in j.steam_nog.text() and "Wi-Fi or a cable" in j.steam_nog.text(),
      f"not installed, phone hotspot: waits for Wi-Fi or a cable ({j.steam_nog.text()!r})")
j.gamer.schuif.setChecked(False)
j.bij_volgende()
check(visible(j) == [] and not j.steam_wanted and j.steam_straks == (), "switch off again (Back): no Steam at all")
# The text shows as soon as you turn the switch on, before Next (Next goes straight on to the last page), and goes
# when you turn it off again.
welcome.steam_opdracht = lambda: ()
ss.net_state = lambda: "offline"
j = welcome.Jij()
j.show()
j.gamer.schuif.setChecked(True)
check(visible(j) == ["steam_nog"] and "not online yet" in j.steam_nog.text() and j.steam_wanted,
      f"switch turned on: the Steam text shows at once, without pressing Next ({visible(j)})")
j.gamer.schuif.setChecked(False)
check(visible(j) == [] and not j.steam_wanted, f"switch turned off: the Steam text goes at once ({visible(j)})")
ss.net_state = lambda: "online"
j.gamer.schuif.setChecked(True)
check(visible(j) == ["steam_queue_note"], f"switch on while online: the Store text shows at once ({visible(j)})")
j.hide()

# ======================================================================== 4. 'Let's go' ===
ss.clear_wish()
welcome.steam_opdracht, ss.net_state = (lambda: ()), (lambda: "online")
wc = welcome.Welkom()
jij = next(p for p in wc.paginas if isinstance(p, welcome.Jij))
jij.gamer.schuif.setChecked(True)
jij.bij_volgende()
check(_started == [] and ss.read_wish() is None, "before 'Let's go': nothing is started or written yet")
os.environ["XDG_RUNTIME_DIR"] = str(RUN)
(RUN / "systemd").mkdir(exist_ok=True)
(RUN / "systemd" / "private").touch()
(FAKE_BIN / "systemd-run").write_text("#!/usr/bin/bash\nexit 0\n")
(FAKE_BIN / "systemd-run").chmod(0o755)
wc.steam_klaarzetten()
wc.steam_klaarzetten()
check(ss.read_wish() == {"attempts": 0, "told_offline": False},
      f"'Let's go' without Steam: the wish to install it is written ({ss.read_wish()})")
check(_started == [("systemd-run", "--user", "--quiet", "--collect", "--unit=bugos-steam-setup", "--setenv=LC_ALL",
                    "--", "/usr/bin/bugos-welcome", "--steam")],
      f"'Let's go' without Steam: the helper starts once, as its own user service, in your language ({_started})")
(FAKE_BIN / "systemd-run").unlink()
_path = os.environ["PATH"]
os.environ["PATH"] = str(FAKE_BIN)   # no systemd-run anywhere
check(ss.helper_command() == ["/usr/bin/bugos-welcome", "--steam"],
      "without systemd-run: the helper as a plain program")
os.environ["PATH"] = _path
wc.deleteLater()
_started.clear()
ss.clear_wish()
welcome.steam_opdracht = lambda: ("steam",)
wc = welcome.Welkom()
jij = next(p for p in wc.paginas if isinstance(p, welcome.Jij))
jij.gamer.schuif.setChecked(True)
jij.bij_volgende()
wc.steam_klaarzetten()
wc.steam_klaarzetten()
check(len(_started) == 1 and _started[0][:2] == ("steam", "-silent") and ss.read_wish() is None,
      f"A-10: Steam already there: started silently, once, and no install wish ({_started})")
wc.deleteLater()
ss.net_state = _real_net_state

# ======================================================================== 5. the helper ===
import bugos_base  # noqa: E402

_starts: list = []
_store_on_start = [None]   # what 'bugos-store --install' does in this test (None: nothing)


def fake_start(*cmd) -> bool:
    _starts.append(cmd)
    if cmd[:2] == ("bugos-store", "--install") and _store_on_start[0] is not None:
        _store_on_start[0](list(cmd[1:]))
    return True


bugos_base.start = fake_start
(FAKE_BIN / "systemd-run").write_text("#!/usr/bin/bash\nexit 0\n")   # a user systemd is there (only its name is used)
(FAKE_BIN / "systemd-run").chmod(0o755)
# The real notify-send once (the fake one writes its arguments), then recorded in order: notify-send runs on its own,
# so a late line of one case could land in the next one.
ss.notify("Title", "Body")
_deadline = time.monotonic() + 3
while "Title Body" not in NOTIFY_LOG.read_text() and time.monotonic() < _deadline:
    time.sleep(0.02)
check("-a BugOS -i steam Title Body" in NOTIFY_LOG.read_text().splitlines(),
      f"notifications go through notify-send, as BugOS ({NOTIFY_LOG.read_text().strip()!r})")
ss.notify = lambda title, text: _NOTIFICATIONS.append(f"{title} {text}")


class Clock:
    """A fake clock: sleep() moves it on and runs what the test scripted for that moment."""

    def __init__(self, on_sleep=None):
        self.now = 0.0
        self.on_sleep = on_sleep
        self.sleeps = 0

    def clock(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.now += s
        self.sleeps += 1
        if self.on_sleep is not None:
            self.on_sleep(self)


def stores() -> list:
    return [c for c in _starts if c[:1] == ("bugos-store",)]


def silently_started() -> list:
    """The silent Steam starts, without the 'own scope' wrapper (systemd-run --scope ... --) in front."""
    return [c[c.index("--") + 1:] if c[:1] == ("systemd-run",) else c for c in _starts if "-silent" in c]


def reset() -> None:
    _starts.clear()
    _NOTIFICATIONS.clear()
    sr.clear_state(STEAM)
    remove_steam()
    _store_on_start[0] = None


reset()
ss.clear_wish()
check(ss.run(Clock().sleep, Clock().clock) == "nothing" and not _starts, "helper without a wish: nothing at all")

# Online: asks the Store, follows the queue, then starts Steam silently.
reset()
ss.want()
NET.write_text("full")
METERED.write_text("2")


def store_installs(k: Clock) -> None:
    if k.sleeps == 1:
        sr.write_state(STEAM, "running")
    elif k.sleeps == 3:
        place_steam()
        sr.write_state(STEAM, "done")


k = Clock(store_installs)
outcome = ss.run(k.sleep, k.clock)
check(outcome == "started" and stores() == [("bugos-store", "--install", STEAM)],
      f"online: the helper asks the Store's queue for Steam, once ({outcome}, {stores()})")
check(silently_started() and silently_started()[0][:4] == ("flatpak", "run", STEAM, "-silent") and ss.read_wish() is None,
      f"installed: Steam starts silently (A-10) and the wish is gone ({silently_started()})")
_s = next(c for c in _starts if "-silent" in c)
check(_s[:4] == ("systemd-run", "--user", "--scope", "--quiet") and _s[5].startswith("--unit=app-")
      and _s[5].endswith(".scope"),
      f"Steam runs in a scope of its own: the helper's service ending never stops Steam ({_s[:6]})")
_m = wait_for_notifications(2)
check(any("Installing Steam" in m and "Downloads" in m for m in _m) and any("Steam is being set up" in m for m in _m),
      f"notifications: 'Installing Steam' (follow it under Downloads), then 'Steam is being set up' ({_m})")

# Offline the whole session: waits, says it once, keeps the wish; the next sign-in does not say it again.
reset()
ss.want()
NET.write_text("none")
k = Clock()
outcome = ss.run(k.sleep, k.clock)
check(outcome == "offline" and not stores() and ss.read_wish() == {"attempts": 0, "told_offline": True}
      and k.now >= ss.DEADLINE, f"offline: no Store, the wish stays for the next sign-in ({outcome}, {ss.read_wish()})")
_m = wait_for_notifications(1)
check(len(_m) == 1 and "as soon as you are online" in _m[0], f"offline: one notification ({_m})")
k = Clock()
ss.run(k.sleep, k.clock)
check(len(notifications()) == 1, "offline at the next sign-in too: no second notification")

# Offline, then online a little later: then the Store.
reset()
ss.want()


def comes_online(k: Clock) -> None:
    if k.sleeps == 3:
        NET.write_text("full")
    if k.sleeps == 5:
        place_steam()


NET.write_text("none")
k = Clock(comes_online)
outcome = ss.run(k.sleep, k.clock)
check(outcome == "started" and len(stores()) == 1 and silently_started(),
      f"internet comes later: then the Store installs ({outcome})")

# A phone hotspot: waits for Wi-Fi or a cable.
reset()
ss.want()
NET.write_text("full")
METERED.write_text("3")
k = Clock()
outcome = ss.run(k.sleep, k.clock)
_m = wait_for_notifications(1)
check(outcome == "offline" and not stores() and _m and "Wi-Fi or a cable" in _m[0],
      f"phone hotspot (metered): nothing downloaded, it waits for Wi-Fi or a cable ({outcome}, {_m})")
METERED.write_text("2")

# Cancelled in the Store: your choice, the wish goes.
reset()
ss.want()
k = Clock(lambda k: sr.write_state(STEAM, "cancelled") if k.sleeps == 2 else None)
outcome = ss.run(k.sleep, k.clock)
check(outcome == "cancelled" and ss.read_wish() is None and not silently_started(),
      f"cancelled in the Store: the wish is forgotten, Steam is not started ({outcome})")

# Failed: the wish stays (next sign-in), and after MAX_ATTEMPTS the helper stops by itself.
reset()
ss.want()
attempts = []
for _ in range(ss.MAX_ATTEMPTS):
    _starts.clear()
    sr.clear_state(STEAM)
    k = Clock(lambda k: sr.write_state(STEAM, "failed") if k.sleeps == 1 else None)
    attempts.append((ss.run(k.sleep, k.clock), len(stores())))
check(attempts == [("failed", 1)] * ss.MAX_ATTEMPTS and ss.read_wish()["attempts"] == ss.MAX_ATTEMPTS,
      f"failed: one Store request per sign-in, the wish stays ({attempts}, {ss.read_wish()})")
_starts.clear()
_NOTIFICATIONS.clear()
k = Clock()
outcome = ss.run(k.sleep, k.clock)
_m = wait_for_notifications(1)
check(outcome == "gave_up" and not stores() and ss.read_wish() is None and _m and "Get Steam from the BugOS Store" in _m[0],
      f"after {ss.MAX_ATTEMPTS} failures: it stops asking and points to the Store ({outcome}, {_m})")

# Failed, then 'Try again' in the Store works: Steam is set up after all.
reset()
ss.want()


def tried_again(k: Clock) -> None:
    if k.sleeps == 1:
        sr.write_state(STEAM, "failed")
    elif k.sleeps == 4:
        sr.write_state(STEAM, "running")
    elif k.sleeps == 6:
        place_steam()


k = Clock(tried_again)
outcome = ss.run(k.sleep, k.clock)
check(outcome == "started" and silently_started() and ss.read_wish() is None,
      f"'Try again' in the Store: Steam after all ({outcome})")

# Already installed (for example from the Store yourself): no Store, set up at once.
reset()
ss.want()
place_steam()
k = Clock()
outcome = ss.run(k.sleep, k.clock)
check(outcome == "started" and not stores() and silently_started() and ss.read_wish() is None,
      f"Steam already there: no Store, set up silently at once ({outcome})")

# One helper at a time.
reset()
ss.want()
_held_lock = ss._lock()
k = Clock()
check(ss.run(k.sleep, k.clock) == "busy" and not stores(), "a second helper at the same time does nothing")
_held_lock.close()

# The whole way: Welcome's wish, the helper, the Store's real queue (fake flatpak), the silent start.
reset()
ss.want()
w2 = store_mod.Winkel(CAT)
w2.show()
_store_on_start[0] = w2.tweede_start
k = Clock(lambda k: wait(lambda: False, 150))   # every 'sleep' lets the Store work a little
outcome = ss.run(k.sleep, k.clock)
wait(lambda: [i.state for i in w2.queue if i.app_id == STEAM] == ["done"], 10000)   # on a busy computer flatpak is still closing
check(outcome == "started" and STEAM in w2.flatpaks and f"end install {STEAM}" in LOG.read_text()
      and [i.state for i in w2.queue if i.app_id == STEAM] == ["done"] and silently_started(),
      f"end to end: helper -> Store queue -> installed -> Steam set up silently ({outcome}, "
      f"{[(i.app_id, i.state) for i in w2.queue]})")
w2.sluit_na = False
w2.hide()

# ======================================================================== 6. bugos-welcome --steam as a program ===
ss.clear_wish()
_code = (
    "import runpy, sys\n"
    f"sys.argv = [{str(BIN / 'bugos-welcome')!r}, '--steam']\n"
    "try:\n"
    f"    runpy.run_path({str(BIN / 'bugos-welcome')!r}, run_name='__main__')\n"
    "except SystemExit as e:\n"
    "    print('exit', e.code)\n"
    "print('pyside', any(m.startswith('PySide6') for m in sys.modules))\n"
)
_r = subprocess.run([sys.executable, "-c", _code], capture_output=True, text=True, timeout=60,
                    env={**os.environ, "PYTHONPATH": str(PY)})
check("exit 0" in _r.stdout and "pyside False" in _r.stdout,
      f"bugos-welcome --steam without a wish: stops at once, without loading PySide6 ({_r.stdout.split()}, "
      f"{_r.stderr[-200:]})")
_auto = (ROOT / "system_files/etc/xdg/autostart/bugos-steam-setup.desktop").read_text()
check("Exec=/usr/bin/bugos-welcome --steam" in _auto and "Name[nl]=" in _auto and "NoDisplay=true" in _auto,
      "autostart: the helper tries again at every sign-in while the wish is there")

print(f"\nFailures: {failures}")
sys.exit(1 if failures else 0)
