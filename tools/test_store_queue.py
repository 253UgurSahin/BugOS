#!/usr/bin/env python3
"""Test of the install queue in the BugOS Store (the owner, 2026-12: 'apps installeren queue').

What we check, with a fake flatpak that writes 'start <id>' and 'end <id>' around every install and remove:
  - clicking Install on several apps queues them; exactly one flatpak runs at a time, in the order you clicked,
    installs and removes in the same queue;
  - every place an app appears shows its state: the card, the app's own page, the rows of 'Did you use this on
    Windows?' (Queued, Installing… 45%, Removing…, Try again with a 'Failed' chip);
  - the sidebar button ('Installing 3 apps') and the Downloads list (queued, running, finished, with Cancel and
    Try again), and 'Clear finished';
  - a queued item can be cancelled; a running install can be cancelled (flatpak is stopped) and the next one starts;
  - a failure does not stop the rest, and 'Try again' puts the app back in the queue;
  - the same app twice (a double click) is queued once;
  - closing the Store while the queue works: it stays open, shows the Downloads list, finishes everything and then
    closes by itself; something failed: it stays open with the message.

Nothing on your computer changes: a temporary home folder, fake programs, no internet.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_store_queue.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BRON = ROOT / "system_files" / "usr" / "bin" / "bugos-store"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-store-queue-test-"))
THUIS = TMP / "home"
(THUIS / ".config").mkdir(parents=True)
os.environ["HOME"] = str(THUIS)
os.environ["XDG_DATA_HOME"] = str(THUIS / ".local" / "share")
os.environ["XDG_CONFIG_HOME"] = str(THUIS / ".config")
os.environ["XDG_CACHE_HOME"] = str(TMP / "cache")
os.environ["BUGOS_APPSTREAM"] = str(TMP / "appstream")   # no list from Flathub: only the BugOS selection
os.environ["LC_ALL"] = "en_US.UTF-8"   # the test reads the English texts
os.environ["BUGOS_MEERDERE"] = "1"
os.environ["BUGOS_WINKEL_GEEN_VERVERS"] = "1"   # no refresh of Flathub's list in between
for _weg in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD"):
    os.environ.pop(_weg, None)

NEP = TMP / "fake-bin"
NEP.mkdir()
LOG = TMP / "flatpak.log"
LOG.write_text("")
STAAT = TMP / "installed.txt"   # what the fake flatpak has 'installed'
STAAT.write_text("org.example.Old\n")

# A fake flatpak. install/uninstall: 'start <id>', a little progress, then 'end <id>'. The installed apps live in
# installed.txt. QUEUE_FAIL=<id>: installing or removing that app fails. QUEUE_SLOW=<id>: that install takes 20 seconds (to
# cancel it while it runs). QUEUE_SAYS=<text>: what flatpak says when it fails; fetching Flathub's list fails with it too.
(NEP / "flatpak").write_text(f'''#!/usr/bin/bash
case "$1 $2 $3" in
    "list --app --columns=application") /usr/bin/cat "{STAAT}"; exit 0 ;;
    "list --app --columns=application,name,origin")
        while read -r i; do [ -n "$i" ] && printf '%s\\t%s\\tflathub\\n' "$i" "${{i##*.}}"; done < "{STAAT}"; exit 0 ;;
esac
if [ "$1" = install ]; then
    id="$5"
    echo "start install $id" >> "{LOG}"
    printf 'Installing 1/1… ████▌      45%%  1.2 MB/s  00:05\\r'
    if [ "$id" = "$QUEUE_SLOW" ]; then
        trap 'echo "stopped install $id" >> "{LOG}"; exit 143' TERM
        for _ in $(seq 200); do /usr/bin/sleep 0.1; done
    fi
    /usr/bin/sleep 0.4
    if [ "$id" = "$QUEUE_FAIL" ]; then
        echo "end install $id (failed)" >> "{LOG}"; echo "${{QUEUE_SAYS:-error: Unable to connect}}"; exit 1
    fi
    echo "$id" >> "{STAAT}"
    echo "end install $id" >> "{LOG}"
    exit 0
fi
if [ "$1" = uninstall ]; then
    id="$3"
    echo "start uninstall $id" >> "{LOG}"
    /usr/bin/sleep 0.3
    if [ "$id" = "$QUEUE_FAIL" ]; then echo "error: Flatpak system operation failed"; exit 1; fi
    /usr/bin/grep -vx "$id" "{STAAT}" > "{STAAT}.new"; /usr/bin/mv "{STAAT}.new" "{STAAT}"
    echo "end uninstall $id" >> "{LOG}"
    exit 0
fi
if [ "$1" = update ] && [ -n "$QUEUE_SAYS" ]; then echo "$QUEUE_SAYS" >&2; exit 1; fi
exit 0
''')
(NEP / "flatpak").chmod(0o755)
(NEP / "busctl").write_text("#!/usr/bin/bash\nexit 1\n")
(NEP / "busctl").chmod(0o755)
os.environ["PATH"] = f"{NEP}:/usr/bin:/bin"

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def laad(naam: str):
    lader = importlib.machinery.SourceFileLoader(naam, str(BRON))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[naam] = m
    lader.exec_module(m)
    return m


winkel = laad("bugos_store_queue_test")
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
gestart: list = []
winkel.start = lambda *a: gestart.append(a) or True
APPS = TMP / "applications"
APPS.mkdir()
winkel.APP_MAPPEN = [APPS]
CAT = winkel.lees_catalogus(ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json")


def wacht(voorwaarde, ms: int = 10000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not voorwaarde() and klok.elapsed() < ms:
        app.processEvents()
    return bool(voorwaarde())


def even(ms: int) -> None:
    wacht(lambda: False, ms)


def log() -> list[str]:
    return [r for r in LOG.read_text().splitlines() if r.strip()]


def een_tegelijk(regels: list[str]) -> bool:
    """Never a second 'start' before the 'end' (or 'stopped') of the one before."""
    open_ = 0
    for r in regels:
        if r.startswith("start "):
            open_ += 1
            if open_ > 1:
                return False
        elif r.startswith(("end ", "stopped ")):
            open_ -= 1
    return open_ == 0


def rust(w) -> bool:
    return wacht(lambda: not w.queue_busy(), 20000)


def kaart(w, app_id: str):
    return next((k for k in w.kaarten if k.app["id"] == app_id), None)


w = winkel.Winkel(CAT)
w.show()
even(100)
klopt(not w.queue_knop.isVisible() and not w.queue, "start: no queue, no Downloads button in the sidebar")
# Four apps on Explore that are not installed.
ids = [k.app["id"] for k in w.kaarten if k.app["id"] not in w.installed][:4]
A, B, C, D = ids
naam = {i: w.naam_van(i) for i in ids}

# ============================================================== 1. several Install clicks: a queue, in order ===
os.environ["QUEUE_FAIL"] = B
kaart(w, A).knop.click()
kaart(w, B).knop.click()
kaart(w, C).knop.click()
kaart(w, A).knop.click()   # a double click on the running one: nothing extra
w.installeer(kaart(w, B).app)   # the same app from another place (its page): queued once
_states = [w.app_state(i) for i in (A, B, C, D)]
klopt(_states == ["running", "queued", "queued", ""] and len(w.queue) == 3,
      f"queue: three Install clicks give one running and two queued, each app once ({_states}, {len(w.queue)})")
klopt(kaart(w, A).knop.text().startswith("Installing") and not kaart(w, A).knop.isEnabled()
      and kaart(w, B).knop.text() == "Queued" and not kaart(w, B).knop.isEnabled()
      and kaart(w, D).knop.text() == "Install" and kaart(w, D).knop.isEnabled(),
      f"cards: 'Installing…', 'Queued', and Install stays available for another app "
      f"({kaart(w, A).knop.text()!r}, {kaart(w, B).knop.text()!r}, {kaart(w, D).knop.text()!r})")
klopt(kaart(w, B).stop.isVisibleTo(w) and kaart(w, A).stop.isVisibleTo(w) and not kaart(w, D).stop.isVisibleTo(w),
      "cards: a queued and a running install have a Cancel cross, an app outside the queue has none")
klopt(w.queue_knop.isVisible() and w.queue_knop.text() == "Installing 3 apps",
      f"sidebar: the Downloads button says how many ({w.queue_knop.text()!r})")
# In half of a laptop screen the sidebar shows only its icons (B669): this button too, with its words as the tooltip and as
# the name that the screen reader says.
_size = w.size()
w.setMinimumSize(0, 0)
w.resize(640, 700)
even(50)
_narrow = (w.nav.folded, w.zij.width(), w.queue_knop.text(), w.queue_knop.toolTip(), w.queue_knop.accessibleName())
w.resize(_size)
even(50)
klopt(_narrow == (True, 64, "", "Installing 3 apps", "Installing 3 apps") and not w.nav.folded
      and w.queue_knop.text() == "Installing 3 apps",
      f"B669: with only the icons of the sidebar the Downloads button is an icon too, with its words again when there is room "
      f"({_narrow}, {w.queue_knop.text()!r})")
# A remove joins the same queue (behind the installs).
w.verwijder(winkel.entry_naar_app(w.entry_van("org.example.Old")), False)
klopt(w.app_state("org.example.Old") == "queued" and w.queue_knop.text() == "Working on 4 apps",
      f"queue: a remove waits in the same queue ({w.queue_knop.text()!r})")
# Progress is visible on the running card.
klopt(wacht(lambda: "45%" in kaart(w, A).knop.text(), 4000),
      f"cards: the running app shows how far it is ({kaart(w, A).knop.text()!r})")

# ============================================================== 2. the Downloads list, and cancel a queued one ===
w.show_queue()
even(50)
_rijen = list(w._queue_rows)
klopt(w.kop.text() == "Downloads" and [r.item.app_id for r in _rijen] == [A, B, C, "org.example.Old"]
      and _rijen[0].uitleg.text().startswith("Installing") and _rijen[1].uitleg.text() == "Queued"
      and _rijen[3].uitleg.text() == "Queued for removal",
      f"Downloads: running first, then the queue in order ({[r.uitleg.text() for r in _rijen]})")
klopt(all(r.stop.isVisibleTo(w) for r in _rijen[:3]) and not _rijen[0].opnieuw.isVisibleTo(w)
      and _rijen[0].balk.isVisibleTo(w),
      "Downloads: Cancel on the running and the queued installs, a progress bar on the running one")
_rijen[2].stop.click()   # C, still waiting
klopt(w.app_state(C) == "" and _rijen[2].item.state == "cancelled" and _rijen[2].uitleg.text() == "Cancelled",
      "cancel: a queued app leaves the queue ('Cancelled')")

# ============================================================== 3. one at a time, failure does not stop the rest ===
klopt(rust(w), "queue: everything is done in the end")
even(100)
_log = log()
klopt([r for r in _log if r.startswith("start")] == [f"start install {A}", f"start install {B}",
                                                     "start uninstall org.example.Old"],
      f"order: installs and removes run in the order you chose, the cancelled one not at all ({_log})")
klopt(een_tegelijk(_log), "one at a time: flatpak never ran twice at once")
klopt(A in w.flatpaks and "org.example.Old" not in w.flatpaks and B not in w.flatpaks,
      "result: A installed, Old removed, B (which failed) not installed: the failure did not stop the rest")
w.show_queue()
even(50)
_b = kaart(w, B)
klopt(w.app_state(B) == "failed" and w.queue_knop.text() == "Downloads: 1 failed"
      and any(r.item.app_id == B and r.opnieuw.isVisibleTo(w) and "failed" in r.uitleg.text() for r in w._queue_rows)
      and w.queue_wis.isVisibleTo(w),
      f"failure: the Downloads list says why and has Try again ({[r.uitleg.text() for r in w._queue_rows]})")
w.lijst.setCurrentRow(0)
even(50)
_b = kaart(w, B)
klopt(_b.knop.text() == "Try again" and _b.knop.isEnabled() and _b.chip.isVisibleTo(w) and _b.chip.text() == "Failed"
      and kaart(w, A).knop.text() == "Open",
      f"failure: the card says 'Failed' and 'Try again'; the installed app says 'Open' ({_b.knop.text()!r})")
# Too little free space. flatpak keeps 500 MB free and refuses long before 'No space left on device'; the Store then says
# that the computer is full, not 'Are you online?' (B038). The text is what flatpak 1.18.6 really says.
klopt("Are you online?" in w.queue[1].message, f"failure: no connection -> 'Are you online?' ({w.queue[1].message!r})")
os.environ["QUEUE_SAYS"] = ("error: Failed to install org.kde.Platform: While pulling runtime/org.kde.Platform/x86_64/6.10 from "
                            "remote flathub: Writing content object: min-free-space-size 500MB would be exceeded, at least "
                            "4.1 kB requested")
_b.knop.click()
klopt(rust(w) and "your computer is full" in w.melding.tekst.text() and "online" not in w.melding.tekst.text(),
      f"failure: too little free space -> 'your computer is full' ({w.melding.tekst.text()!r})")
w.zoek.setText("an app the list does not have")
w.haal_lijst()
klopt(wacht(lambda: not w.lijst_bezig()) and "your computer is full" in w.meer_status.text()
      and "online" not in w.meer_status.text(),
      f"list of all apps: too little free space -> 'your computer is full' ({w.meer_status.text()!r})")
os.environ.pop("QUEUE_SAYS")
w.haal_lijst()
klopt(wacht(lambda: not w.lijst_bezig()) and wacht(lambda: "Are you online?" in w.meer_status.text(), 5000),
      f"list of all apps: another failure still asks about the connection ({w.meer_status.text()!r})")
w.zoek.clear()
w.lijst.setCurrentRow(0)
even(50)
_b = kaart(w, B)
os.environ.pop("QUEUE_FAIL")
LOG.write_text("")
_b.knop.click()
klopt(rust(w) and B in w.flatpaks and log()[0] == f"start install {B}" and kaart(w, B).knop.text() == "Open",
      "Try again: the app goes into the queue again, and now it is installed")
w.show_queue()
even(50)
_aantal = len(w.queue)
w.queue_wis.click()
klopt(_aantal >= 4 and w.queue == [] and not w.queue_knop.isVisible(),
      "Clear finished: the list is empty and the sidebar button goes away")
# A removal or a repair that failed: the app is still installed, and that hid 'Try again' (B051).
_app_a = next(a for a in CAT["apps"] if a["id"] == A)
for _kind, _start in (("remove", lambda: w.verwijder(_app_a, False)),
                      ("reinstall", lambda: w.enqueue(_app_a, "reinstall", ["install", "--reinstall", "-y", "flathub", A]))):
    os.environ["QUEUE_FAIL"] = A
    _start()
    rust(w)
    w.show_queue()
    even(50)
    _rij = next(r for r in w._queue_rows if r.item.app_id == A)
    _failed, _offered = _rij.item.state, _rij.opnieuw.isVisibleTo(w)
    os.environ.pop("QUEUE_FAIL")
    _rij.opnieuw.click()
    rust(w)
    klopt(_failed == "failed" and _offered and w.queue[-1].kind == _kind and w.queue[-1].state == "done",
          f"Try again: also for a failed {_kind} ({_failed}, shown: {_offered}, then: {w.queue[-1].kind} {w.queue[-1].state})")
    if _kind == "remove":
        w.installeer(_app_a)
        rust(w)
w.queue_wis.click()

# ============================================================== 4. the app page and cancelling a running install ===
os.environ["QUEUE_SLOW"] = C
LOG.write_text("")
w.toon_pick(next(a for a in CAT["apps"] if a["id"] == C))
w.pagina.installeer_knop.click()
w.installeer(next(a for a in CAT["apps"] if a["id"] == D))
klopt(wacht(lambda: f"start install {C}" in LOG.read_text(), 4000) and w.pagina.stop_knop.isVisibleTo(w.pagina)
      and w.pagina.installeer_knop.text().startswith("Installing"),
      f"page: Installing…, with Cancel ({w.pagina.installeer_knop.text()!r})")
w.toon_pick(next(a for a in CAT["apps"] if a["id"] == D))
klopt(w.pagina.installeer_knop.text() == "Queued" and not w.pagina.installeer_knop.isEnabled()
      and w.pagina.stop_knop.isVisibleTo(w.pagina),
      "page: an app that waits says 'Queued' on its own page too, with Cancel")
w.toon_pick(next(a for a in CAT["apps"] if a["id"] == C))
w.pagina.stop_knop.click()
klopt(wacht(lambda: w.app_state(D) == "running", 8000) and C not in w.flatpaks
      and "stopped install " + C in LOG.read_text() and "cancelled" in w.pagina.melding.tekst.text()
      and w.pagina.installeer_knop.text() == "Install",
      f"cancel running: flatpak is stopped, the app is not there, the page says so, the next one starts "
      f"({w.pagina.melding.tekst.text()!r})")
klopt(rust(w) and D in w.flatpaks and een_tegelijk(log()), "cancel running: the queue goes on")
os.environ.pop("QUEUE_SLOW")

# ============================================================== 5. 'Did you use this on Windows?' rows ===
import bugos_wine_apps as wa  # noqa: E402

_alt = [a for a in wa.lees()["alternatieven"] if a["id"] not in w.installed][:2]
w.lijst.kies("_windows")
even(100)


def alt_rij(app_id: str):
    for k in w.lokaal_kaarten:
        for r in k.findChildren(winkel.AlternatiefRij):
            if r.app["id"] == app_id:
                return r
    return None


if len(_alt) == 2 and alt_rij(_alt[0]["id"]) and alt_rij(_alt[1]["id"]):
    LOG.write_text("")
    alt_rij(_alt[0]["id"]).knop.click()
    alt_rij(_alt[1]["id"]).knop.click()
    klopt(alt_rij(_alt[0]["id"]).knop.text().startswith("Installing") and alt_rij(_alt[1]["id"]).knop.text() == "Queued"
          and alt_rij(_alt[1]["id"]).stop.isVisibleTo(w),
          "Windows page: rows show Installing… and Queued (with Cancel) too")
    klopt(rust(w) and alt_rij(_alt[1]["id"]).knop.text() == "Open" and een_tegelijk(log()),
          "Windows page: both installed, one after the other")
else:
    klopt(False, "Windows page: (could not find two rows to test)")
w.lijst.setCurrentRow(0)
even(50)

# ============================================================== 6. closing while the queue works ===
rest = [k.app["id"] for k in w.kaarten if k.app["id"] not in w.installed][:3]
LOG.write_text("")
for i in rest[:2]:
    kaart(w, i).knop.click()
w.close()
even(50)
klopt(w.isVisible() and w.sluit_na and w.lijst.sleutel(w.lijst.currentRow()) == "_wachtrij"
      and "finishes the queue" in w.melding.tekst.text(),
      f"close: the Store stays open, shows the Downloads list and says why ({w.melding.tekst.text()!r})")
klopt(wacht(lambda: not w.isVisible(), 20000) and all(i in w.flatpaks for i in rest[:2]),
      "close: it finishes the queue and then closes by itself")
# A failure during that: the Store stays open with the message.
w.show()
w.sluit_na = False
w.lijst.setCurrentRow(0)
even(50)
os.environ["QUEUE_FAIL"] = rest[2]
kaart(w, rest[2]).knop.click()
w.close()
even(1500)
klopt(w.isVisible() and not w.queue_busy() and "failed" in w.melding.tekst.text().lower(),
      f"close: something failed: the Store stays open, so you see what ({w.melding.tekst.text()!r})")
os.environ.pop("QUEUE_FAIL")
w.sluit_na = False

# ============================================================== 7. removing fails: the message stays on screen ===
# Every redraw of the list erased a message that was not green, so 'Removing X did not work.' was gone before you could
# read it (B046). An Android app while Android itself is not there, and an app straight from its maker.
import json  # noqa: E402

_starters = THUIS / ".local" / "share" / "applications"
_starters.mkdir(parents=True, exist_ok=True)
(_starters / "waydroid.org.example.chess.desktop").write_text(
    "[Desktop Entry]\nType=Application\nName=Chess\nExec=waydroid app launch org.example.chess\n")
_claude = next(a for a in CAT["apps"] if a["id"] == "com.anthropic.Claude")
_direct = THUIS / ".local" / "share" / "bugos" / "direct" / _claude["id"]
(_direct / "app").mkdir(parents=True)
(_direct / "state.json").write_text(json.dumps({"id": _claude["id"], "version": "1.0", "exec": "x"}))
w.direct_installed = winkel.direct.installed_ids() & set(w.direct_apps)
w.installed |= w.direct_installed
winkel.vraag_ja = lambda *a, **k: True   # 'Remove Chess?' -> Remove
winkel.DIRECT_CMD = [sys.executable, "-c", "raise SystemExit(1)"]   # bugos-store-direct cannot remove it
w.lijst.kies("_mijn")
w.lokaal_laden()
klopt(wacht(lambda: any(a["id"] == "android:org.example.chess" for a in w.lokaal)), "My apps: the Android app is there")
w.verwijder_lokaal(next(a for a in w.lokaal if a["id"] == "android:org.example.chess"))
wacht(lambda: w.lokaal_bezig is None)
even(300)   # the list is read again in the background, and then drawn again
klopt(w.melding.isVisibleTo(w) and w.melding.tekst.text() == "Removing Chess did not work.",
      f"remove fails (Android app): the message is still there after the redraw ({w.melding.tekst.text()!r})")
w.verwijder(_claude, False)
klopt(rust(w) and w.melding.isVisibleTo(w) and "Removing Claude" in w.melding.tekst.text()
      and "did not work" in w.queue_item(_claude["id"]).message,
      f"remove fails (app from its maker): the message is there, and Downloads has the reason ({w.melding.tekst.text()!r}, "
      f"{w.queue_item(_claude['id']).message!r})")
w.toon()
_stays = w.melding.isVisibleTo(w)
w.lijst.kies("aanbevolen")
klopt(_stays and not w.melding.isVisibleTo(w), "a failure stays when the list is drawn again, and goes with another topic")

# ============================================================== 8. an app that is installed twice ===
# For everyone and for this user: 'flatpak uninstall -y ID' asks which one, nobody answers, and Remove never worked
# (B049). This fake flatpak has only that app, and answers like 1.18.6.
import bugos_apps  # noqa: E402

TWICE, COPIES, CALLS = "org.example.Twice", TMP / "copies.txt", TMP / "calls.txt"
(NEP / "flatpak").write_text(f'''#!/usr/bin/bash
copies=($(/usr/bin/cat "{COPIES}"))
case "$1 $2 $3" in
    "list --app --columns=application,name,origin")
        for c in "${{copies[@]}}"; do printf '{TWICE}\\tTwice\\tflathub\\n'; done ;;
    "list --app --columns=ref,installation")
        for c in "${{copies[@]}}"; do printf '{TWICE}/x86_64/stable\\t%s\\n' "$c"; done ;;
    uninstall*)
        echo "$*" >> "{CALLS}"
        case "$*" in *--system*) here=system ;; *--user*) here=user ;; *) here="${{copies[*]}}" ;; esac
        if [ "$here" = "system user" ]; then
            echo "error: No ref chosen to resolve matches for ‘{TWICE}’"; exit 1
        elif [ "$here" = "$QUEUE_FAIL" ]; then
            echo "error: Flatpak system operation Uninstall not allowed for user"; exit 1
        fi
        /usr/bin/sed -i "/^$here\\$/d" "{COPIES}" ;;
esac
''')


def remove_twice(remove, refused: str = "") -> tuple:
    """Remove the app, with its data. (what is still installed, what flatpak was asked, the message)."""
    os.environ["QUEUE_FAIL"] = refused
    CALLS.write_text("")
    said = remove()
    return COPIES.read_text().split(), CALLS.read_text().splitlines(), said


def in_store(start) -> str:
    start()
    rust(w)
    return w.melding.tekst.text()


COPIES.write_text("system\nuser\n")
EACH = [f"uninstall -y --system {TWICE}/x86_64/stable", f"uninstall -y --user {TWICE}/x86_64/stable --delete-data"]
_app = {"id": TWICE, "naam": "Twice"}
_refused = remove_twice(lambda: in_store(lambda: w.verwijder(_app, True)), refused="system")
klopt(_refused == (["system", "user"], EACH[:1], "Removing Twice needs an administrator's password.")
      and w.queue_item(TWICE).state == "failed",
      f"installed twice: no administrator's password: nothing was removed, and the Store says why ({_refused})")
_gone = remove_twice(lambda: in_store(lambda: w.retry_queue_item(w.queue_item(TWICE))))
klopt(_gone == ([], EACH, "Twice has been removed.") and w.queue[-1].state == "done" and TWICE not in w.flatpaks,
      f"installed twice: the Store removes both, and the data only with the last ({_gone})")
COPIES.write_text("system\nuser\n")
_gone = remove_twice(lambda: bugos_apps.verwijder_nu(bugos_apps.verwijder_opdracht(TWICE, True))[0])
klopt(_gone == ([], EACH, 0), f"installed twice: Settings > Apps removes both too ({_gone})")
os.environ.pop("QUEUE_FAIL")
w.hide()

print(f"\nFailures: {fouten}")
sys.exit(1 if fouten else 0)
