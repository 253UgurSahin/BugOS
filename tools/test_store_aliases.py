#!/usr/bin/env python3
"""Tests for Store search by Windows and macOS app names (bugos_store_aliases, windows-names.json, bugos-store:
search_aliases).

  A. the data: windows-names.json is valid; every Flathub id is in store.json and every BugOS app has its .desktop
     file; nothing in it repeats a name -> app pair of windows-apps.json (that list is read too, not copied); no name
     is the same as a BugOS app's own name; every name ends up with at least one app;
  B. bugos_store_aliases.find: Word, Excel, PowerPoint, Photoshop, Paint, Notepad (and Dutch 'Kladblok'), iTunes,
     Outlook, Teams, Edge, Premiere, Illustrator, WinRAR, 7-Zip, Media Player, Snipping Tool, foobar2000, ShareX, Visio,
     Publisher, FL Studio, Battle.net, GOG Galaxy, WhatsApp, Lightroom find what they should,
     BugOS's own apps first; short and unrelated searches find nothing; the chip in English and Dutch;
  C. the Store (offscreen, a fake flatpak): searching 'word' shows the rows with an 'Instead of Word' chip above the
     cards and does not repeat them as cards; Install there goes through the queue and becomes Open; 'notepad' opens
     BugOS's Text editor directly; a BugOS app that is not on the computer gets no row; web apps still come below;
     a search without an alias has no rows.

Nothing on the computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_store_aliases.py
"""

from __future__ import annotations

import configparser
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
DATA = ROOT / "system_files" / "usr" / "share" / "bugos"
APPS_DIR = ROOT / "system_files" / "usr" / "share" / "applications"
STORE = ROOT / "system_files" / "usr" / "bin" / "bugos-store"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-store-aliases-test-"))
for name in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD"):
    os.environ.pop(name, None)
os.environ.update(LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


import bugos_store_aliases as aliases  # noqa: E402
import bugos_wine_apps  # noqa: E402
from bugos_base import zoeksleutel  # noqa: E402

# ================================================================================================== A. data ===
raw = json.loads((DATA / "windows-names.json").read_text(encoding="utf-8"))
store_ids = {a["id"] for a in json.loads((DATA / "store.json").read_text(encoding="utf-8"))["apps"]}
alternatives = bugos_wine_apps.lees()["alternatieven"]
rows = raw["names"]
check(len(aliases._read_names(DATA / "windows-names.json")) == len(rows) and len(rows) >= 25,
      f"windows-names.json: {len(rows)} names, every one valid")


def desktop_names(app_id: str) -> set[str]:
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(APPS_DIR / f"{app_id}.desktop", encoding="utf-8")
    entry = cp["Desktop Entry"] if cp.has_section("Desktop Entry") else {}
    return {zoeksleutel(entry[k]) for k in ("Name", "Name[nl]") if k in entry}


bad_ids = []
for row in rows:
    for app_id in row["apps"]:
        if aliases.BUILTIN.match(app_id):
            if not (APPS_DIR / f"{app_id}.desktop").is_file():
                bad_ids.append(app_id)
        elif app_id not in store_ids:
            bad_ids.append(app_id)
check(not bad_ids, f"every app is in store.json or is a BugOS app with a .desktop file ({bad_ids})")

alt_pairs = set()
for alt in alternatives:
    for n in aliases.split_windows_name(alt["windows"]) + aliases.split_windows_name(alt.get("windows_en") or ""):
        alt_pairs.add((aliases._key(n), alt["id"].lower()))
repeated = [(row["name"], a) for row in rows for a in row["apps"] if (aliases._key(row["name"]), a.lower()) in alt_pairs]
check(not repeated, f"windows-names.json repeats nothing windows-apps.json already says ({repeated})")

own_names = set()
for row in rows:
    for a in row["apps"]:
        if aliases.BUILTIN.match(a):
            own_names |= desktop_names(a)
# BugOS's Snip is named after Windows' Snipping Tool on purpose: its row shows without a chip (checked below).
NAMED_AFTER = {"Snipping Tool"}
clash = [row["name"] for row in rows if row["name"] not in NAMED_AFTER
         and {zoeksleutel(row["name"]), zoeksleutel(row.get("name_nl") or row["name"])} & own_names]
check(not clash, f"no name is a BugOS app's own name (Calculator, Photos: the Start menu finds those) ({clash})")

loaded = aliases.load()
keys = {a.key for a in loaded}
missing = [row["name"] for row in rows if aliases._key(row["name"]) not in keys]
check(not missing, f"every name ends up with at least one app (with windows-apps.json) ({missing})")
check(aliases.load(TMP / "missing.json", []) == [] and aliases.load(DATA / "store.json", []) == [],
      "a missing or wrong file gives no aliases, never an error")
check(aliases.split_windows_name("Microsoft Office (Word, Excel, PowerPoint)") ==
      ["Microsoft Office", "Word", "Excel", "PowerPoint"]
      and aliases.split_windows_name("7-Zip / WinRAR / WinZip") == ["7-Zip", "WinRAR", "WinZip"]
      and aliases.split_windows_name("Camera (Windows-app)") == ["Camera"],
      "windows-apps.json names are split the way people type them")


# ================================================================================================= B. find ===
def ids(query: str) -> list[str]:
    seen: list[str] = []
    for m in aliases.find(query):
        for x in m.alias.targets:
            if x.app_id not in seen:
                seen.append(x.app_id)
    return seen


def chip(query: str) -> str:
    found = aliases.find(query)
    return found[0].chip() if found else ""


EXPECT = {
    "Word": ["org.libreoffice.LibreOffice", "org.onlyoffice.desktopeditors"],
    "excel": ["org.libreoffice.LibreOffice", "org.onlyoffice.desktopeditors"],
    "PowerPoint": ["org.libreoffice.LibreOffice", "org.onlyoffice.desktopeditors"],
    "Photoshop": ["org.gimp.GIMP", "org.kde.krita"],
    "Notepad": ["bugos-teksteditor"],
    "Kladblok": ["bugos-teksteditor"],
    "iTunes": ["bugos-muziek"],
    "Outlook": ["org.mozilla.thunderbird"],
    "Teams": ["com.github.IsmaelMartinez.teams_for_linux"],
    "Edge": ["org.mozilla.firefox"],
    "Premiere": ["org.kde.kdenlive"],
    "Illustrator": ["org.inkscape.Inkscape"],
    "WinRAR": ["bugos-uitpakken"],
    "7-Zip": ["bugos-uitpakken"],
    "Media Player": ["bugos-videos", "bugos-muziek", "org.videolan.VLC"],
    "Snipping Tool": ["bugos-knip"],
    "foobar2000": ["org.fooyin.fooyin", "org.strawberrymusicplayer.strawberry"],
    "ShareX": ["org.flameshot.Flameshot"],
    "Visio": ["com.jgraph.drawio.desktop"],
    "Publisher": ["net.scribus.Scribus"],
    "FL Studio": ["io.lmms.LMMS"],
    "Battle.net": ["net.lutris.Lutris"],
    "GOG Galaxy": ["com.heroicgameslauncher.hgl"],
    "WhatsApp": ["com.rtosta.zapzap"],
    "Lightroom": ["org.darktable.Darktable", "com.rawtherapee.RawTherapee"],
}
for q, want in EXPECT.items():
    got = ids(q)
    check(got[:len(want)] == want, f"'{q}' finds {want} first ({got})")
check(ids("paint")[:2] == ["org.kde.kolourpaint", "com.github.PintaProject.Pinta"],
      f"'paint' finds KolourPaint and Pinta ({ids('paint')})")
check(all(not aliases.find(q) for q in ("muziek", "steam", "google", "drive", "fire", "vlc", "x", "zzzz")),
      "searches that are not a Windows name find no alias (muziek, steam, google, drive, fire, vlc ...)")
check(chip("word") == "Instead of Word" and chip("microsoft word") == "Instead of Microsoft Word"
      and chip("winword") == "Instead of Word" and chip("finder") == "Instead of Finder"
      and chip("Kladblok") == "Instead of Notepad",
      f"the chip names what you meant ({chip('word')!r}, {chip('winword')!r}, {chip('finder')!r}, {chip('Kladblok')!r})")
check(aliases.find("pho") and aliases.find("pho")[0].alias.key == "photoshop" and not aliases.find("ph"),
      "from three letters on a name is found while you type; shorter only when spelled out")
nl = subprocess.run([sys.executable, "-c", "import bugos_store_aliases as a; print(a.find('notepad')[0].chip()); "
                     "print(a.find('word')[0].chip())"], capture_output=True, text=True, cwd=str(PY),
                    env={**os.environ, "LC_ALL": "nl_NL.UTF-8", "LANG": "nl_NL.UTF-8", "PYTHONPATH": str(PY)})
check(nl.stdout.split("\n")[:2] == ["In plaats van Kladblok", "In plaats van Word"],
      f"in Dutch: 'In plaats van Kladblok' ({nl.stdout!r} {nl.stderr[-200:]!r})")

# ================================================================================================ C. Store ===
home = TMP / "home"
(home / ".config").mkdir(parents=True)
fake = TMP / "bin"
fake.mkdir()
state = TMP / "installed.txt"
state.write_text("org.mozilla.firefox\n")
log = TMP / "log.txt"
log.write_text("")
(fake / "flatpak").write_text(f'''#!/usr/bin/bash
case "$1 $2 $3" in
    "list --app --columns=application") /usr/bin/cat "{state}"; exit 0 ;;
    "list --app --columns=application,name,origin")
        while read -r i; do [ -n "$i" ] && printf '%s\\t%s\\tflathub\\n' "$i" "${{i##*.}}"; done < "{state}"; exit 0 ;;
esac
if [ "$1" = install ]; then echo "install $5" >> "{log}"; echo "$5" >> "{state}"; exit 0; fi
exit 0
''')
(fake / "busctl").write_text("#!/usr/bin/bash\nexit 1\n")
for f in fake.iterdir():
    f.chmod(0o755)
os.environ.update(HOME=str(home), XDG_DATA_HOME=str(home / ".local/share"), XDG_CONFIG_HOME=str(home / ".config"),
                  XDG_CACHE_HOME=str(TMP / "cache"), BUGOS_APPSTREAM=str(TMP / "appstream"), BUGOS_MEERDERE="1",
                  BUGOS_WINKEL_GEEN_VERVERS="1", PATH=f"{fake}:/usr/bin:/bin",
                  BUGOS_WEBAPPS=str(DATA / "webapps.json"))

loader = importlib.machinery.SourceFileLoader("bugos_store_aliases_app", str(STORE))
spec = importlib.util.spec_from_loader("bugos_store_aliases_app", loader)
store = importlib.util.module_from_spec(spec)
sys.modules["bugos_store_aliases_app"] = store
loader.exec_module(store)

import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
started: list[tuple] = []
store.start = lambda *a: started.append(a) or True
store.bestaat = lambda p: p == "kioclient"
w = store.Winkel(store.lees_catalogus(DATA / "store.json"))
# BugOS's own apps as on a real BugOS (the .desktop files of the repo); Archives is 'not on this computer'.
w.systeem_ids = {p.stem.lower(): p for p in APPS_DIR.glob("bugos-*.desktop") if p.stem != "bugos-uitpakken"}
w.resize(1180, 800)
w.show()


def wait(condition, ms: int = 4000) -> bool:
    clock = QElapsedTimer()
    clock.start()
    while not condition() and clock.elapsed() < ms:
        app.processEvents()
    return bool(condition())


def search(text: str) -> dict:
    w.zoek.setText(text)
    wait(lambda: False, 80)
    return dict(w._alias_rijen)


found = search("word")
holder = w.lokaal_kaarten[0] if w.lokaal_kaarten else None
place = w.raster.getItemPosition(w.raster.indexOf(holder)) if holder is not None else None
card_ids = {k.app["id"] for k in w.kaarten}
check(list(found) == ["org.libreoffice.libreoffice", "org.onlyoffice.desktopeditors"]
      and all(r.alias_chip.text() == "Instead of Word" for r in found.values())
      and place == (0, 0, 1, w.kolommen),
      f"Store 'word': LibreOffice and OnlyOffice as rows on top, each with 'Instead of Word' ({list(found)}, {place})")
check(not ({"org.libreoffice.LibreOffice", "org.onlyoffice.desktopeditors"} & card_ids)
      and min((w.raster.getItemPosition(w.raster.indexOf(k))[0] for k in w.kaarten), default=1) >= 1,
      f"Store 'word': those apps are not repeated as cards, and cards start below the rows ({sorted(card_ids)})")
lo = found["org.libreoffice.libreoffice"]
check(lo.knop.text() == "Install" and lo.titel.text() == "LibreOffice" and lo.uitleg.text(),
      f"Store 'word': a row has the app's name, a line of text and Install ({lo.knop.text()!r})")
lo.knop.click()
check(wait(lambda: "install org.libreoffice.LibreOffice" in log.read_text()
           and "org.libreoffice.LibreOffice" in w.flatpaks and not w.queue_busy(), 8000),
      "Store 'word': Install on the row installs through the queue (flatpak install)")
found = search("word")
check(found["org.libreoffice.libreoffice"].knop.text() == "Open"
      and found["org.libreoffice.libreoffice"].weg.isVisible(),
      "Store 'word': installed, the row has Open and Remove")

found = search("notepad")
te = found.get("bugos-teksteditor")
check(te is not None and list(found)[0] == "bugos-teksteditor" and te.knop.text() == "Open"
      and not te.weg.isVisible() and te.titel.text() == "Text editor"
      and te.alias_chip.text() == "Instead of Notepad",
      f"Store 'notepad': BugOS's Text editor first, with Open and no Remove ({list(found)})")
started.clear()
te.knop.click()
check(started and started[0][:2] == ("kioclient", "exec") and started[0][2].endswith("bugos-teksteditor.desktop"),
      f"Store 'notepad': Open starts the Text editor directly ({started})")
found = search("winrar")
check("bugos-uitpakken" not in found and "io.github.peazip.peazip" in found,
      f"a BugOS app that is not on this computer gets no row; the Store app still does ({list(found)})")
found = search("snipping tool")
check(list(found) == ["bugos-knip"] and found["bugos-knip"].alias_chip is None and found["bugos-knip"].badge is None,
      "Store 'snipping tool': BugOS's Snipping Tool, without 'Instead of Snipping Tool' next to its own name")
found = search("gmail")
check(not found and w._web_rijen and w.raster.getItemPosition(w.raster.indexOf(w.lokaal_kaarten[0]))[0] == 0,
      "a search without a Windows name: no alias rows, web apps on top as before")
found = search("teams")
check(list(found) == ["com.github.ismaelmartinez.teams_for_linux"]
      and "com.github.IsmaelMartinez.teams_for_linux" not in {k.app["id"] for k in w.kaarten},
      f"Store 'teams': one row, no second card ({list(found)})")
check(not search("qqqzzz") and not search(""), "nothing typed or nothing matching: no rows")
w.close()

print(f"\n{failures} failure(s)" if failures else "\nAll OK")
sys.exit(1 if failures else 0)
