#!/usr/bin/env python3
"""Test of an app's Advanced options (Settings > Apps > My apps > ... > Advanced options, as in Windows 11):
Terminate, Repair and Reset, and Repair's way through the Store (bugos-store --reinstall <id>).

What we check, with a fake flatpak and a fake gio (nothing on this computer changes):
  - Terminate calls 'flatpak kill <id>'; an app that is not running says so; an AppImage's own processes stop;
  - Reset stops the app, then moves ~/.var/app/<id> to the trash (gio trash), never anything else;
  - Repair asks the Store: 'bugos-store --reinstall <id>'; the Store queues 'flatpak install --reinstall' from the
    app's own remote and installation, shows Downloads, says 'Repaired' / "Couldn't repair", Try again works, and a
    bad or unknown id never reaches flatpak;
  - My apps: every app keeps Remove and gets '...'; the dialog shows Terminate, Repair and Reset for a Flatpak app and
    only Terminate for a Windows program; Reset asks first ("This deletes <App>'s settings and data on this
    account."); each action says how it went.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_app_options.py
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
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-app-options-test-"))
HOME = TMP / "home"
(HOME / ".config").mkdir(parents=True)
os.environ.update(HOME=str(HOME), XDG_DATA_HOME=str(HOME / ".local/share"), XDG_CONFIG_HOME=str(HOME / ".config"),
                  XDG_CACHE_HOME=str(TMP / "cache"), XDG_RUNTIME_DIR=str(TMP / "run"), BUGOS_APPSTREAM=str(TMP / "as"),
                  LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", BUGOS_MEERDERE="1", BUGOS_WINKEL_GEEN_VERVERS="1",
                  QT_QPA_PLATFORM="offscreen")
(TMP / "run").mkdir()
for _weg in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD"):
    os.environ.pop(_weg, None)

BIN = TMP / "bin"
BIN.mkdir()
LOG = TMP / "calls.log"
LOG.write_text("")
TRASH = TMP / "trash"
TRASH.mkdir()
(BIN / "flatpak").write_text(f'''#!/usr/bin/bash
echo "flatpak $*" >> "{LOG}"
case "$1" in
  list)
    if [ -n "$FLATPAK_BROKEN" ]; then
        echo "error: While opening repository repo: opening repo: Key file does not have group 'core'" >&2
        exit 1
    fi
    if [ "$3" = --columns=application,name,origin ]; then
        printf 'org.videolan.VLC\\tVLC\\tflathub\\norg.example.Mine\\tMine\\tflathub-beta\\norg.gimp.GIMP\\tGIMP\\tflathub\\n'
    else
        printf 'org.videolan.VLC\\tsystem\\tflathub\\norg.example.Mine\\tuser\\tflathub-beta\\norg.gimp.GIMP\\tsystem\\tflathub\\n'
    fi
    exit 0 ;;
  kill)
    # flatpak speaks the session's language: Dutch unless LC_ALL=C (what 'flatpak kill' says in the image).
    if [ "$2" = org.gimp.GIMP ]; then
        if [ "${{LC_ALL:-}}" = C ]; then echo "error: $2 is not running" >&2; else echo "fout: $2 draait niet" >&2; fi
        exit 1
    fi
    exit 0 ;;
  install)
    id="${{@: -1}}"
    /usr/bin/sleep 0.3
    if [ "$id" = "$REPAIR_FAIL" ]; then echo "error: Unable to connect"; exit 1; fi
    exit 0 ;;
esac
exit 0
''')
(BIN / "gio").write_text(f'''#!/usr/bin/bash
echo "gio $*" >> "{LOG}"
[ "$1" = trash ] || exit 1
shift; [ "$1" = -- ] && shift
/usr/bin/mv "$1" "{TRASH}/$(/usr/bin/basename "$1").$$" || exit 1
''')
(BIN / "busctl").write_text("#!/usr/bin/bash\nexit 1\n")
for p in BIN.iterdir():
    p.chmod(0o755)
os.environ["PATH"] = f"{BIN}:/usr/bin:/bin"

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def calls() -> list[str]:
    return [r for r in LOG.read_text().splitlines() if r.strip()]


import bugos_apps  # noqa: E402

# ================================================================================================== Terminate ===
LOG.write_text("")
klopt(bugos_apps.terminate({"id": "org.videolan.VLC", "soort": "flatpak"}) == "stopped"
      and calls() == ["flatpak kill org.videolan.VLC"], f"terminate: 'flatpak kill <id>' ({calls()})")
os.environ.update(LC_ALL="nl_NL.UTF-8", LANG="nl_NL.UTF-8", LANGUAGE="nl")
klopt(bugos_apps.terminate({"id": "org.gimp.GIMP", "soort": "flatpak"}) == "not_running",
      "terminate: an app that is not running says so, also in a Dutch session (flatpak runs with LC_ALL=C)")
os.environ.update(LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8")
os.environ.pop("LANGUAGE", None)
LOG.write_text("")
klopt(bugos_apps.terminate({"id": "-rf", "soort": "flatpak"}) == "failed" and not calls(),
      "terminate: a bad id never reaches flatpak")
_appimage = HOME / ".local/share/bugos/appimages/thing.AppImage"
_proc = subprocess.Popen(["/usr/bin/sleep", "30"], env={**os.environ, "APPIMAGE": str(_appimage)})
_ander = subprocess.Popen(["/usr/bin/sleep", "30"], env={**os.environ, "APPIMAGE": str(_appimage) + "2"})
time.sleep(0.2)
_uit = bugos_apps.terminate({"id": "appimage:thing", "soort": "appimage", "sleutel": "thing", "pad": str(_appimage)})
try:
    _proc.wait(5)
except subprocess.TimeoutExpired:
    pass
klopt(_uit == "stopped" and _proc.poll() is not None and _ander.poll() is None,
      f"terminate: an AppImage's own processes stop (APPIMAGE=<its file>), others keep running ({_uit})")
_ander.kill()
klopt(bugos_apps.terminate({"soort": "appimage", "pad": str(_appimage)}) == "not_running",
      "terminate: an AppImage that is not running says so")

# ====================================================================================================== Reset ===
_data = HOME / ".var/app/org.videolan.VLC"
(_data / "config/vlc").mkdir(parents=True)
(_data / "config/vlc/vlcrc").write_text("x\n")
(HOME / ".var/app/org.gimp.GIMP").mkdir(parents=True)
LOG.write_text("")
klopt(bugos_apps.reset("org.videolan.VLC") and not _data.exists() and len(list(TRASH.glob("org.videolan.VLC.*/config/vlc/vlcrc"))) == 1
      and (HOME / ".var/app/org.gimp.GIMP").is_dir(),
      "reset: ~/.var/app/<id> goes to the trash, nothing else")
klopt(calls() == ["flatpak kill org.videolan.VLC", f"gio trash -- {_data}"], f"reset: the app is stopped first ({calls()})")
klopt(bugos_apps.reset("org.videolan.VLC"), "reset: an app without data is fine (nothing to delete)")
LOG.write_text("")
klopt(not bugos_apps.reset("../..") and not bugos_apps.reset("") and not calls() and (HOME / ".var/app").is_dir(),
      "reset: a bad id does nothing")

# ===================================================================================================== Repair ===
klopt(bugos_apps.repair_args("org.videolan.VLC") == ["install", "--reinstall", "--system", "-y", "flathub", "org.videolan.VLC"],
      "repair: 'flatpak install --reinstall --system -y flathub <id>' (its own installation and remote)")
klopt(bugos_apps.repair_args("org.example.Mine") == ["install", "--reinstall", "--user", "-y", "flathub-beta", "org.example.Mine"],
      "repair: an app of your own installation from another remote: --user and that remote")
klopt(bugos_apps.repair_args("org.not.Installed") == [] and bugos_apps.repair_args("-rf") == []
      and bugos_apps.repair_args("org.x.Y", {"installation": "system", "origin": "--evil"}) == [],
      "repair: not installed, a bad id or a bad remote name: nothing")
_gestart: list = []
bugos_apps.start = lambda *a: _gestart.append(a) or True
klopt(bugos_apps.repair("org.videolan.VLC") and _gestart == [("bugos-store", "--reinstall", "org.videolan.VLC")],
      "repair: goes through the Store's queue (bugos-store --reinstall <id>)")

# ======================================================================================= Store: --reinstall ===
lader = importlib.machinery.SourceFileLoader("bugos_store_options_test", str(ROOT / "system_files/usr/bin/bugos-store"))
spec = importlib.util.spec_from_loader("bugos_store_options_test", lader)
winkel = importlib.util.module_from_spec(spec)
sys.modules["bugos_store_options_test"] = winkel
lader.exec_module(winkel)
import bugos_store_request  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer, QThreadPool  # noqa: E402

app = bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
winkel.start = lambda *a: True
winkel.APP_MAPPEN = [TMP / "applications"]
CAT = winkel.lees_catalogus(ROOT / "system_files/usr/share/bugos/store.json")


def wacht(voorwaarde, ms: int = 15000) -> bool:
    klok = QElapsedTimer()
    klok.start()
    while not voorwaarde() and klok.elapsed() < ms:
        app.processEvents()
    return bool(voorwaarde())


w = winkel.Winkel(CAT)
w.show()
wacht(lambda: False, 100)
LOG.write_text("")
w.open_opdracht(["--reinstall", "org.videolan.VLC"])
item = next((i for i in w.queue if i.app_id == "org.videolan.VLC"), None)
klopt(item is not None and item.kind == "reinstall" and w.lijst.sleutel(w.lijst.currentRow()) == "_wachtrij",
      "store: --reinstall puts a repair in the queue and shows Downloads")
klopt(item is not None and w.queue_status_text(item).startswith("Repairing") and w.bezig_knop_tekst() == "Repairing…",
      f"store: while it runs: 'Repairing…' ({w.queue_status_text(item) if item else ''})")
klopt(wacht(lambda: not w.queue_busy()) and item.state == "done" and w.queue_status_text(item) == "Repaired"
      and w.melding.tekst.text() == "VLC is repaired.",
      f"store: then 'Repaired' and 'VLC is repaired.' ({w.melding.tekst.text()})")
klopt("flatpak install --reinstall --system -y flathub org.videolan.VLC" in calls(),
      f"store: flatpak install --reinstall from its own remote and installation ({[c for c in calls() if 'install' in c]})")
klopt(bugos_store_request.read_state("org.videolan.VLC") == "done", "store: the request state says 'done'")
os.environ["REPAIR_FAIL"] = "org.example.Mine"
w.reinstall_request("org.example.Mine")
item2 = next(i for i in w.queue if i.app_id == "org.example.Mine")
klopt(wacht(lambda: not w.queue_busy()) and item2.state == "failed" and w.melding.tekst.text() == "Couldn't repair Mine."
      and "Couldn't repair" in w.queue_status_text(item2),
      f"store: a failed repair says \"Couldn't repair …\" ({w.melding.tekst.text()})")
os.environ.pop("REPAIR_FAIL")
w.retry_queue_item(item2)
item3 = next(i for i in reversed(w.queue) if i.app_id == "org.example.Mine")
klopt(item3.kind == "reinstall" and wacht(lambda: not w.queue_busy()) and item3.state == "done",
      "store: Try again repairs it again")
LOG.write_text("")
_n = len(w.queue)
w.reinstall_request("-rf")
w.reinstall_request("org.not.Installed")
klopt(len(w.queue) == _n and not any(c.startswith("flatpak install") for c in calls())
      and "isn't installed" in w.melding.tekst.text(),
      f"store: a bad or unknown id is never repaired ({w.melding.tekst.text()})")
# B298: an error of flatpak is not "no apps": the Store keeps what it knew, and says it on My apps.
os.environ["FLATPAK_BROKEN"] = "1"
w.ververs_geinstalleerd()
_kept = set(w.flatpaks)
w2 = winkel.Winkel(CAT)
w2.lijst.kies("_mijn")
wacht(lambda: False, 100)
_new = (w2.flatpaks, w2.melding.isVisibleTo(w2), w2.melding.tekst.text())
os.environ.pop("FLATPAK_BROKEN")
w2.ververs_geinstalleerd()
klopt(_kept == {"org.videolan.VLC", "org.example.Mine", "org.gimp.GIMP"} == w2.flatpaks
      and _new == (set(), True, "Couldn't read the list"),
      f"B298 store: flatpak gives an error: your apps stay, and a new window says it ({_kept}, {_new}, {w2.flatpaks})")
w2.hide()
w.hide()

# ================================================================================================ Settings page ===
os.environ["BUGOS_INSTELLINGEN_VOORBEELD"] = "1"
import bugos_config as bi  # noqa: E402

bi.VOORBEELD = True
lader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
import bugos_settings_apps as sa  # noqa: E402
from PySide6.QtWidgets import QDialog, QPushButton  # noqa: E402

venster = mod.Instellingen("mijnapps")
venster.show()
page = venster.paginas["mijnapps"]
wacht(lambda: bool(page.apps))
QThreadPool.globalInstance().waitForDone(3000)
app.processEvents()
_meer = [k for k in page.lijst.findChildren(QPushButton) if k.accessibleName() == "More"]
klopt(set(page.knoppen) == set(sa.VOORBEELD_APPS) and all(k.text() == "Remove" for k in page.knoppen.values())
      and len(_meer) == len(page.apps),
      f"my apps: every app keeps Remove and gets '...' ({len(_meer)} of {len(page.apps)})")
# No app at all: one short line that is true (it said BugOS adds "only something to open photos and PDFs"; B034).
_apps = list(page.apps)
page.toon([])
app.processEvents()   # the layout shows a new row in the next round
_leeg = [r.uitleg.text() for r in page.lijst.findChildren(bugos_ui.Rij) if not r.isHidden() and r.titel.text() == "No apps yet"]
klopt(_leeg == ["Apps you install from the Store appear here."], f"my apps: without apps it says where they come from ({_leeg})")
page.toon(_apps)
vlc = next(a for a in page.apps if a["id"] == "org.videolan.VLC")
d = sa.AppOptionsDialog(page, vlc)
klopt(list(d.buttons) == ["terminate", "repair", "reset"] and [b.text() for b in d.buttons.values()]
      == ["Terminate", "Repair", "Reset"] and d.windowTitle() == "Advanced options",
      "advanced options: Terminate, Repair and Reset for a Flatpak app")
d.buttons["reset"].click()
klopt(d.result() == QDialog.DialogCode.Accepted and d.choice == "reset", "advanced options: a button closes it with its choice")
d2 = sa.AppOptionsDialog(page, {"id": "windows:np", "naam": "Notepad++", "soort": "windows", "sleutel": "np"})
d3 = sa.AppOptionsDialog(page, {"id": "appimage:x", "naam": "X", "soort": "appimage", "sleutel": "x", "pad": "/x"})
klopt(list(d2.buttons) == ["terminate"] and list(d3.buttons) == ["terminate"],
      "advanced options: a Windows program or AppImage has only Terminate (no data of its own to repair or reset)")

# The actions, for real against the fakes.
bi.VOORBEELD = False
_vragen: list = []
_antwoord = [False]
sa.vraag_ja = lambda _p, titel, tekst, ja, enter_is_nee=False: (_vragen.append((titel, tekst, ja, enter_is_nee)), _antwoord[0])[1]
(_data / "config").mkdir(parents=True)
page.run_option(vlc, "reset")
klopt(_vragen == [("Reset VLC?", "This deletes VLC's settings and data on this account.", "Reset", True)] and _data.is_dir(),
      f"reset: asks first (Enter is No); Cancel keeps everything ({_vragen})")
_antwoord[0] = True
page.run_option(vlc, "reset")
klopt(wacht(lambda: page.melding.tekst.text() == "VLC was reset.") and not _data.exists(),
      f"reset: then the data goes to the trash: 'VLC was reset.' ({page.melding.tekst.text()})")
page.run_option(vlc, "terminate")
klopt(wacht(lambda: page.melding.tekst.text() == "VLC was terminated."), "terminate: 'VLC was terminated.'")
page.run_option({"id": "org.gimp.GIMP", "naam": "GIMP", "soort": "flatpak"}, "terminate")
klopt(wacht(lambda: page.melding.tekst.text() == "GIMP isn't running."), "terminate: 'GIMP isn't running.'")
_gestart.clear()
page.run_option(vlc, "repair")
klopt(_gestart == [("bugos-store", "--reinstall", "org.videolan.VLC")] and page.melding.tekst.text() == "Repairing VLC in the Store.",
      f"repair: opens the Store's queue ({page.melding.tekst.text()})")
bugos_apps.start = lambda *a: False
page.run_option(vlc, "repair")
klopt(page.melding.tekst.text() == "Couldn't repair VLC.", "repair: the Store does not start: \"Couldn't repair VLC.\"")

# B298: flatpak gives an error (a damaged file after a full disk or a power cut): that is not "No apps yet". Apps from
# elsewhere are still listed; a list that is on screen stays.
_elsewhere = {"id": "appimage:x", "naam": "Drawing", "uitleg": "AppImage", "soort": "appimage", "sleutel": "x", "pad": "/x"}
sa.andere_apps = lambda: [dict(_elsewhere)]


def my_apps() -> list[tuple[str, str]]:
    QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
    rows = [page.lijst.lay.itemAt(i).widget() for i in range(page.lijst.lay.count())]
    return [(r.titel.text(), r.uitleg.text()) for r in rows if isinstance(r, bugos_ui.Rij)]


page.toon([])
os.environ["FLATPAK_BROKEN"] = "1"
page.ververs()
_seen = [my_apps()]
os.environ.pop("FLATPAK_BROKEN")
page.ververs()
_seen.append([title for title, _text in my_apps()])
os.environ["FLATPAK_BROKEN"] = "1"
page.ververs()
_seen.append([title for title, _text in my_apps()])
os.environ.pop("FLATPAK_BROKEN")
klopt(_seen[0] == [("Couldn't read the list", "Apps from the Store"), ("Drawing", "AppImage")],
      f"B298 my apps: flatpak gives an error the first time: it says so, and lists the other apps ({_seen[0]})")
klopt(_seen[1] == _seen[2] and {"VLC", "GIMP", "Mine", "Drawing"} <= set(_seen[1]),
      f"B298 my apps: it reads the list again, and keeps it when flatpak gives an error later ({_seen[1:]})")

# Troubleshoot > Apps > Repair opens the options of that app, also before the list was read.
_open: list = []
sa.AppsPagina.options_dialog = lambda self, a: _open.append(a["id"])
bi.VOORBEELD = True
page.apps = []
page.open_options_for("org.videolan.VLC")
page.ververs()
klopt(wacht(lambda: _open == ["org.videolan.VLC"]), f"open_options_for: waits for the list, then opens ({_open})")
venster.close()

print(f"\nFailures: {fouten}")
sys.exit(1 if fouten else 0)
