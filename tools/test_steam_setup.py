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
THUIS = TMP / "home"
(THUIS / ".config").mkdir(parents=True)
RUN = TMP / "run"
RUN.mkdir()
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), XDG_DATA_HOME=str(THUIS / ".local/share"),
                  XDG_CACHE_HOME=str(TMP / "cache"), XDG_RUNTIME_DIR=str(RUN), BUGOS_APPSTREAM=str(TMP / "appstream"),
                  BUGOS_FLATPAK_SYSTEM_DIR=str(TMP / "flatpak"), LC_ALL="en_US.UTF-8", BUGOS_MEERDERE="1",
                  BUGOS_WINKEL_GEEN_VERVERS="1")
for _weg in ("LANGUAGE", "LANG", "LC_MESSAGES", "WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP",
             "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD"):
    os.environ.pop(_weg, None)

STEAM = "com.valvesoftware.Steam"
NEP = TMP / "fake-bin"
NEP.mkdir()
LOG = TMP / "flatpak.log"
LOG.write_text("")
STAAT = TMP / "installed.txt"   # what the fake flatpak has installed
STAAT.write_text("")
NET = TMP / "net"               # what the fake nmcli says: full, none, limited, unknown
NET.write_text("full")
METERED = TMP / "metered"       # what the fake busctl says about NetworkManager's Metered (u 0..4)
METERED.write_text("2")
MELDINGEN = TMP / "notify.log"
MELDINGEN.write_text("")
DEPLOY = TMP / "flatpak" / "app"

# A fake flatpak, as in test_store_queue.py, that also puts the app where Flatpak deploys it (current/active), so the
# helper sees it. QUEUE_FAIL=<id>: that install fails. QUEUE_SLOW=<id>: that install takes 20 seconds.
(NEP / "flatpak").write_text(f'''#!/usr/bin/bash
case "$1 $2 $3" in
    "list --app --columns=application") /usr/bin/cat "{STAAT}"; exit 0 ;;
    "list --app --columns=application,name,origin")
        while read -r i; do [ -n "$i" ] && printf '%s\\t%s\\tflathub\\n' "$i" "${{i##*.}}"; done < "{STAAT}"; exit 0 ;;
esac
if [ "$1" = info ]; then /usr/bin/grep -qx "$2" "{STAAT}"; exit $?; fi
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
    echo "$id" >> "{STAAT}"
    /usr/bin/mkdir -p "{DEPLOY}/$id/x86_64/stable/abc123"
    /usr/bin/touch "{DEPLOY}/$id/x86_64/stable/abc123/metadata"
    /usr/bin/ln -sfn abc123 "{DEPLOY}/$id/x86_64/stable/active"
    /usr/bin/ln -sfn x86_64/stable "{DEPLOY}/$id/current"
    echo "end install $id" >> "{LOG}"
    exit 0
fi
exit 0
''')
(NEP / "nmcli").write_text(f'''#!/usr/bin/bash
net="$(/usr/bin/cat "{NET}")"
case "$*" in
    *CONNECTIVITY*) echo "$net" ;;
    *STATE*) if [ "$net" = none ]; then echo disconnected; else echo connected; fi ;;
    *) exit 1 ;;
esac
''')
(NEP / "busctl").write_text(f'#!/usr/bin/bash\necho "u $(/usr/bin/cat "{METERED}")"\n')
(NEP / "notify-send").write_text(f'#!/usr/bin/bash\nprintf "%s\\n" "$*" >> "{MELDINGEN}"\n')
for _p in NEP.iterdir():
    _p.chmod(0o755)
os.environ["PATH"] = f"{NEP}:/usr/bin:/bin"

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def laad(naam: str, bron: Path):
    lader = importlib.machinery.SourceFileLoader(naam, str(bron))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[naam] = m
    lader.exec_module(m)
    return m


_MELDINGEN: list[str] = []   # the helper's notifications in part 5 (recorded in order, see nep_notify)


def meldingen() -> list[str]:
    return list(_MELDINGEN)


def wacht_op_meldingen(_n: int) -> list[str]:
    return meldingen()


def zet_steam_neer() -> None:
    """Steam installed (as the fake flatpak does it)."""
    d = DEPLOY / STEAM / "x86_64" / "stable" / "abc123"
    d.mkdir(parents=True, exist_ok=True)
    (d / "metadata").touch()
    (d.parent / "active").unlink(missing_ok=True)
    (d.parent / "active").symlink_to("abc123")
    (DEPLOY / STEAM / "current").unlink(missing_ok=True)
    (DEPLOY / STEAM / "current").symlink_to("x86_64/stable")
    if STEAM not in STAAT.read_text().split():
        with STAAT.open("a") as f:
            f.write(STEAM + "\n")


def haal_steam_weg() -> None:
    import shutil
    shutil.rmtree(DEPLOY / STEAM, ignore_errors=True)
    STAAT.write_text("\n".join(i for i in STAAT.read_text().split() if i != STEAM) + "\n")


# ======================================================================== 1. bugos_store_request ===
import bugos_store_request as sr  # noqa: E402

klopt(sr.folder() == RUN / "bugos" / "store-requests",
      f"request states live in the session's runtime folder ({sr.folder()})")
klopt(sr.read_state(STEAM) == "" and sr.write_state(STEAM, "running") and sr.read_state(STEAM) == "running",
      "request state: nothing at first, then what the Store wrote")
klopt(not sr.write_state("../../evil.App.x", "done") and not sr.write_state(STEAM, "weird")
      and not (TMP / "evil.App.x").exists() and sr.read_state("../etc/passwd") == "",
      "request state: a bad app id or an unknown state is never written (no path tricks)")
sr.clear_state(STEAM)
klopt(sr.read_state(STEAM) == "", "request state: cleared")

# ======================================================================== 2. the Store: --install ===
winkel = laad("bugos_store_steam_test", BIN / "bugos-store")
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
winkel.start = lambda *a: True
winkel.APP_MAPPEN = [TMP / "applications"]
CAT = winkel.lees_catalogus(ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json")


def wacht(voorwaarde, ms: int = 10000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not voorwaarde() and klok.elapsed() < ms:
        app.processEvents()
    return bool(voorwaarde())


klopt(any(a["id"] == STEAM for a in CAT["apps"]), "Steam is in the BugOS selection of the Store (store.json)")
w = winkel.Winkel(CAT)
w.show()
wacht(lambda: False, 100)
os.environ["QUEUE_SLOW"] = STEAM
w.open_opdracht(["--install", STEAM])
klopt(len(w.queue) == 1 and w.queue[0].app_id == STEAM and w.queue[0].kind == "install"
      and w.app_state(STEAM) == "running" and w.queue[0].args[-1] == STEAM,
      f"--install: Steam goes into the Store's own install queue ({[(i.app_id, i.state) for i in w.queue]})")
klopt(w.queue_shown() and w.queue_knop.isVisible() and w.queue_knop.text() == "Installing 1 app",
      f"--install: the Store shows its Downloads list, with progress ({w.queue_knop.text()!r})")
klopt(sr.read_state(STEAM) == "running",
      f"--install: the Store writes the state for whoever asked ({sr.read_state(STEAM)!r})")
w.tweede_start(["--install", STEAM])   # asked again (Welcome and the sign-in helper), the Store was already open
klopt(len(w.queue) == 1, "--install twice: queued once")
klopt(wacht(lambda: f"start install {STEAM}" in LOG.read_text(), 4000), "the fake flatpak runs the install")
w.cancel_app(STEAM)
klopt(wacht(lambda: not w.queue_busy(), 20000) and sr.read_state(STEAM) == "cancelled" and STEAM not in w.flatpaks,
      f"cancel in the Store: the state says 'cancelled' ({sr.read_state(STEAM)!r})")
os.environ.pop("QUEUE_SLOW")
os.environ["QUEUE_FAIL"] = STEAM
w.open_opdracht(["--install", STEAM])
klopt(wacht(lambda: not w.queue_busy(), 20000) and sr.read_state(STEAM) == "failed" and w.app_state(STEAM) == "failed",
      f"a failed install: the state says 'failed', and the Store offers Try again ({sr.read_state(STEAM)!r})")
os.environ.pop("QUEUE_FAIL")
w.retry_queue_item(next(i for i in w.queue if i.app_id == STEAM))
klopt(wacht(lambda: sr.read_state(STEAM) == "running", 4000) or sr.read_state(STEAM) == "done",
      "Try again in the Store: the state follows the new attempt")
klopt(wacht(lambda: not w.queue_busy(), 20000) and sr.read_state(STEAM) == "done" and STEAM in w.flatpaks,
      f"installed: the state says 'done' and Steam is installed ({sr.read_state(STEAM)!r})")
sr.clear_state(STEAM)
_voor = len(w.queue)
w.open_opdracht(["--install", STEAM])
klopt(len(w.queue) == _voor and w.stapel.currentIndex() == 1 and w.pagina_id == STEAM
      and "already installed" in w.pagina.melding.tekst.text() and sr.read_state(STEAM) == "done",
      f"--install for an installed app: its page says so, nothing queued ({w.pagina.melding.tekst.text()!r})")
_voor = len(w.queue)
for _vreemd in (["--install", "org.example.NotInTheSelection"], ["--install", "../../etc"], ["--install"]):
    w.open_opdracht(_vreemd)
klopt(len(w.queue) == _voor and not w.queue_busy() and sr.read_state("org.example.NotInTheSelection") == "",
      "--install only takes apps of the BugOS selection: anything else queues nothing")
w.sluit_na = False
w.hide()
haal_steam_weg()
sr.clear_state(STEAM)

# ======================================================================== 3. Welcome's page 'What will you do?' ===
welkom = laad("bugos_welkom_steam_test", BIN / "bugos-welcome")
ss = welkom.steam_setup
_gestart: list = []
welkom.start = lambda *a: _gestart.append(a) or True


def jij_met(opdracht: tuple, net: str):
    welkom.steam_opdracht = lambda: opdracht
    ss.net_state = lambda: net
    j = welkom.Jij()
    j.gamer.schuif.setChecked(True)
    j.bij_volgende()
    return j


def zichtbaar(j) -> list[str]:
    return [n for n in ("steam_uitleg", "steam_wachtrij", "steam_nog") if not getattr(j, n).isHidden()]


_net_echt = ss.net_state
_j0 = welkom.Jij()
_schakel = " ".join(x.text() for x in _j0.gamer.findChildren(welkom.QLabel))
klopt("will be soon" not in _schakel and "Steam is in the start menu" not in _schakel
      and "BugOS installs Steam for you through the Store" in _schakel,
      "the switch no longer promises Steam is in the start menu; it says BugOS installs it through the Store")
j = jij_met(("flatpak", "run", STEAM), "offline")
klopt(zichtbaar(j) == ["steam_uitleg"] and "already on this computer" in j.steam_uitleg.text()
      and j.steam_straks[:4] == ("flatpak", "run", STEAM, "-silent") and not j.steam_wens,
      f"Steam already installed: 'already on this computer', set up silently after 'Let's go' ({zichtbaar(j)})")
j = jij_met((), "online")
klopt(zichtbaar(j) == ["steam_wachtrij"] and "Store installs Steam" in j.steam_wachtrij.text()
      and "Downloads" in j.steam_wachtrij.text() and j.steam_wens and j.steam_straks == (),
      f"not installed, online: the Store installs Steam after 'Let's go', progress under Downloads ({zichtbaar(j)})")
j = jij_met((), "offline")
klopt(zichtbaar(j) == ["steam_nog"] and "not online yet" in j.steam_nog.text()
      and "as soon as you are online" in j.steam_nog.text() and "still being downloaded" not in j.steam_nog.text()
      and j.steam_wens,
      f"not installed, no internet: installed by itself once online, also after a restart ({j.steam_nog.text()!r})")
j = jij_met((), "metered")
klopt(zichtbaar(j) == ["steam_nog"] and "data plan" in j.steam_nog.text() and "Wi-Fi or a cable" in j.steam_nog.text(),
      f"not installed, phone hotspot: waits for Wi-Fi or a cable ({j.steam_nog.text()!r})")
j.gamer.schuif.setChecked(False)
j.bij_volgende()
klopt(zichtbaar(j) == [] and not j.steam_wens and j.steam_straks == (), "switch off again (Back): no Steam at all")

# ======================================================================== 4. 'Let's go' ===
ss.clear_wish()
welkom.steam_opdracht, ss.net_state = (lambda: ()), (lambda: "online")
wk = welkom.Welkom()
jij = next(p for p in wk.paginas if isinstance(p, welkom.Jij))
jij.gamer.schuif.setChecked(True)
jij.bij_volgende()
klopt(_gestart == [] and ss.read_wish() is None, "before 'Let's go': nothing is started or written yet")
os.environ["XDG_RUNTIME_DIR"] = str(RUN)
(RUN / "systemd").mkdir(exist_ok=True)
(RUN / "systemd" / "private").touch()
(NEP / "systemd-run").write_text("#!/usr/bin/bash\nexit 0\n")
(NEP / "systemd-run").chmod(0o755)
wk.steam_klaarzetten()
wk.steam_klaarzetten()
klopt(ss.read_wish() == {"attempts": 0, "told_offline": False},
      f"'Let's go' without Steam: the wish to install it is written ({ss.read_wish()})")
klopt(_gestart == [("systemd-run", "--user", "--quiet", "--collect", "--unit=bugos-steam-setup", "--setenv=LC_ALL",
                    "--", "/usr/bin/bugos-welcome", "--steam")],
      f"'Let's go' without Steam: the helper starts once, as its own user service, in your language ({_gestart})")
(NEP / "systemd-run").unlink()
_pad = os.environ["PATH"]
os.environ["PATH"] = str(NEP)   # no systemd-run anywhere
klopt(ss.helper_command() == ["/usr/bin/bugos-welcome", "--steam"],
      "without systemd-run: the helper as a plain program")
os.environ["PATH"] = _pad
wk.deleteLater()
_gestart.clear()
ss.clear_wish()
welkom.steam_opdracht = lambda: ("steam",)
wk = welkom.Welkom()
jij = next(p for p in wk.paginas if isinstance(p, welkom.Jij))
jij.gamer.schuif.setChecked(True)
jij.bij_volgende()
wk.steam_klaarzetten()
wk.steam_klaarzetten()
klopt(len(_gestart) == 1 and _gestart[0][:2] == ("steam", "-silent") and ss.read_wish() is None,
      f"A-10: Steam already there: started silently, once, and no install wish ({_gestart})")
wk.deleteLater()
ss.net_state = _net_echt

# ======================================================================== 5. the helper ===
import bugos_base  # noqa: E402

_starts: list = []
_store_bij_start = [None]   # what 'bugos-store --install' does in this test (None: nothing)


def nep_start(*cmd) -> bool:
    _starts.append(cmd)
    if cmd[:2] == ("bugos-store", "--install") and _store_bij_start[0] is not None:
        _store_bij_start[0](list(cmd[1:]))
    return True


bugos_base.start = nep_start
(NEP / "systemd-run").write_text("#!/usr/bin/bash\nexit 0\n")   # a user systemd is there (only its name is used)
(NEP / "systemd-run").chmod(0o755)
# The real notify-send once (the fake one writes its arguments), then recorded in order: notify-send runs on its own,
# so a late line of one case could land in the next one.
ss.notify("Title", "Body")
_einde = time.monotonic() + 3
while "Title Body" not in MELDINGEN.read_text() and time.monotonic() < _einde:
    time.sleep(0.02)
klopt("-a BugOS -i steam Title Body" in MELDINGEN.read_text().splitlines(),
      f"notifications go through notify-send, as BugOS ({MELDINGEN.read_text().strip()!r})")
ss.notify = lambda titel, tekst: _MELDINGEN.append(f"{titel} {tekst}")


class Klok:
    """A fake clock: sleep() moves it on and runs what the test scripted for that moment."""

    def __init__(self, bij_slaap=None):
        self.nu = 0.0
        self.bij_slaap = bij_slaap
        self.slapen = 0

    def clock(self) -> float:
        return self.nu

    def sleep(self, s: float) -> None:
        self.nu += s
        self.slapen += 1
        if self.bij_slaap is not None:
            self.bij_slaap(self)


def stores() -> list:
    return [c for c in _starts if c[:1] == ("bugos-store",)]


def stil_gestart() -> list:
    """The silent Steam starts, without the 'own scope' wrapper (systemd-run --scope ... --) in front."""
    return [c[c.index("--") + 1:] if c[:1] == ("systemd-run",) else c for c in _starts if "-silent" in c]


def opnieuw() -> None:
    _starts.clear()
    _MELDINGEN.clear()
    sr.clear_state(STEAM)
    haal_steam_weg()
    _store_bij_start[0] = None


opnieuw()
ss.clear_wish()
klopt(ss.run(Klok().sleep, Klok().clock) == "nothing" and not _starts, "helper without a wish: nothing at all")

# Online: asks the Store, follows the queue, then starts Steam silently.
opnieuw()
ss.want()
NET.write_text("full")
METERED.write_text("2")


def store_installeert(k: Klok) -> None:
    if k.slapen == 1:
        sr.write_state(STEAM, "running")
    elif k.slapen == 3:
        zet_steam_neer()
        sr.write_state(STEAM, "done")


k = Klok(store_installeert)
uit = ss.run(k.sleep, k.clock)
klopt(uit == "started" and stores() == [("bugos-store", "--install", STEAM)],
      f"online: the helper asks the Store's queue for Steam, once ({uit}, {stores()})")
klopt(stil_gestart() and stil_gestart()[0][:4] == ("flatpak", "run", STEAM, "-silent") and ss.read_wish() is None,
      f"installed: Steam starts silently (A-10) and the wish is gone ({stil_gestart()})")
_s = next(c for c in _starts if "-silent" in c)
klopt(_s[:4] == ("systemd-run", "--user", "--scope", "--quiet") and _s[5].startswith("--unit=app-")
      and _s[5].endswith(".scope"),
      f"Steam runs in a scope of its own: the helper's service ending never stops Steam ({_s[:6]})")
_m = wacht_op_meldingen(2)
klopt(any("Installing Steam" in m and "Downloads" in m for m in _m) and any("Steam is being set up" in m for m in _m),
      f"notifications: 'Installing Steam' (follow it under Downloads), then 'Steam is being set up' ({_m})")

# Offline the whole session: waits, says it once, keeps the wish; the next sign-in does not say it again.
opnieuw()
ss.want()
NET.write_text("none")
k = Klok()
uit = ss.run(k.sleep, k.clock)
klopt(uit == "offline" and not stores() and ss.read_wish() == {"attempts": 0, "told_offline": True}
      and k.nu >= ss.DEADLINE, f"offline: no Store, the wish stays for the next sign-in ({uit}, {ss.read_wish()})")
_m = wacht_op_meldingen(1)
klopt(len(_m) == 1 and "as soon as you are online" in _m[0], f"offline: one notification ({_m})")
k = Klok()
ss.run(k.sleep, k.clock)
klopt(len(meldingen()) == 1, "offline at the next sign-in too: no second notification")

# Offline, then online a little later: then the Store.
opnieuw()
ss.want()


def komt_online(k: Klok) -> None:
    if k.slapen == 3:
        NET.write_text("full")
    if k.slapen == 5:
        zet_steam_neer()


NET.write_text("none")
k = Klok(komt_online)
uit = ss.run(k.sleep, k.clock)
klopt(uit == "started" and len(stores()) == 1 and stil_gestart(),
      f"internet comes later: then the Store installs ({uit})")

# A phone hotspot: waits for Wi-Fi or a cable.
opnieuw()
ss.want()
NET.write_text("full")
METERED.write_text("3")
k = Klok()
uit = ss.run(k.sleep, k.clock)
_m = wacht_op_meldingen(1)
klopt(uit == "offline" and not stores() and _m and "Wi-Fi or a cable" in _m[0],
      f"phone hotspot (metered): nothing downloaded, it waits for Wi-Fi or a cable ({uit}, {_m})")
METERED.write_text("2")

# Cancelled in the Store: your choice, the wish goes.
opnieuw()
ss.want()
k = Klok(lambda k: sr.write_state(STEAM, "cancelled") if k.slapen == 2 else None)
uit = ss.run(k.sleep, k.clock)
klopt(uit == "cancelled" and ss.read_wish() is None and not stil_gestart(),
      f"cancelled in the Store: the wish is forgotten, Steam is not started ({uit})")

# Failed: the wish stays (next sign-in), and after MAX_ATTEMPTS the helper stops by itself.
opnieuw()
ss.want()
pogingen = []
for _ in range(ss.MAX_ATTEMPTS):
    _starts.clear()
    sr.clear_state(STEAM)
    k = Klok(lambda k: sr.write_state(STEAM, "failed") if k.slapen == 1 else None)
    pogingen.append((ss.run(k.sleep, k.clock), len(stores())))
klopt(pogingen == [("failed", 1)] * ss.MAX_ATTEMPTS and ss.read_wish()["attempts"] == ss.MAX_ATTEMPTS,
      f"failed: one Store request per sign-in, the wish stays ({pogingen}, {ss.read_wish()})")
_starts.clear()
_MELDINGEN.clear()
k = Klok()
uit = ss.run(k.sleep, k.clock)
_m = wacht_op_meldingen(1)
klopt(uit == "gave_up" and not stores() and ss.read_wish() is None and _m and "Get Steam from the BugOS Store" in _m[0],
      f"after {ss.MAX_ATTEMPTS} failures: it stops asking and points to the Store ({uit}, {_m})")

# Failed, then 'Try again' in the Store works: Steam is set up after all.
opnieuw()
ss.want()


def opnieuw_geprobeerd(k: Klok) -> None:
    if k.slapen == 1:
        sr.write_state(STEAM, "failed")
    elif k.slapen == 4:
        sr.write_state(STEAM, "running")
    elif k.slapen == 6:
        zet_steam_neer()


k = Klok(opnieuw_geprobeerd)
uit = ss.run(k.sleep, k.clock)
klopt(uit == "started" and stil_gestart() and ss.read_wish() is None,
      f"'Try again' in the Store: Steam after all ({uit})")

# Already installed (for example from the Store yourself): no Store, set up at once.
opnieuw()
ss.want()
zet_steam_neer()
k = Klok()
uit = ss.run(k.sleep, k.clock)
klopt(uit == "started" and not stores() and stil_gestart() and ss.read_wish() is None,
      f"Steam already there: no Store, set up silently at once ({uit})")

# One helper at a time.
opnieuw()
ss.want()
_slot = ss._lock()
k = Klok()
klopt(ss.run(k.sleep, k.clock) == "busy" and not stores(), "a second helper at the same time does nothing")
_slot.close()

# The whole way: Welcome's wish, the helper, the Store's real queue (fake flatpak), the silent start.
opnieuw()
ss.want()
w2 = winkel.Winkel(CAT)
w2.show()
_store_bij_start[0] = w2.tweede_start
k = Klok(lambda k: wacht(lambda: False, 150))   # every 'sleep' lets the Store work a little
uit = ss.run(k.sleep, k.clock)
klopt(uit == "started" and STEAM in w2.flatpaks and f"end install {STEAM}" in LOG.read_text()
      and [i.state for i in w2.queue if i.app_id == STEAM] == ["done"] and stil_gestart(),
      f"end to end: helper -> Store queue -> installed -> Steam set up silently ({uit}, "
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
klopt("exit 0" in _r.stdout and "pyside False" in _r.stdout,
      f"bugos-welcome --steam without a wish: stops at once, without loading PySide6 ({_r.stdout.split()}, "
      f"{_r.stderr[-200:]})")
_auto = (ROOT / "system_files/etc/xdg/autostart/bugos-steam-setup.desktop").read_text()
klopt("Exec=/usr/bin/bugos-welcome --steam" in _auto and "Name[nl]=" in _auto and "NoDisplay=true" in _auto,
      "autostart: the helper tries again at every sign-in while the wish is there")

print(f"\nFailures: {fouten}")
sys.exit(1 if fouten else 0)
