#!/usr/bin/env python3
"""Tests for Settings search: every setting can be found, also the KDE modules of Advanced.

  * the generated index (system_files/usr/share/bugos/settings-index.json) is up to date with the pages
    (tools/build-settings-index.py --check) and holds settings, not sample content;
  * matching: single settings across pages, English and Dutch words whatever the language of the computer, accents and
    capitals, every word must match, the best first, a page right before its own settings;
  * KDE modules: found by name, description and KDE's keywords (only English, Dutch and the computer's language); a
    module that BugOS has its own page for finds that page and does not show twice;
  * the window: the results under the search field, 'Nothing found', Enter opens the first result, a click opens the
    page with the setting in view and flashed (also behind a collapsed expander and on a sub-page), a setting this
    computer does not have says so, 'bugos-settings <page> --setting <anchor>' (also when Settings is already open);
  * the Start menu (bugos-start-data) finds single settings too and opens Settings on them.

Nothing on the computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_settings_search.py
(It runs itself a second time in Dutch for the Dutch checks.)
"""

from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
INDEX = ROOT / "system_files" / "usr" / "share" / "bugos" / "settings-index.json"
DUTCH = "--dutch" in sys.argv
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-settings-search-test-"))
LOCALE = "nl_NL.UTF-8" if DUTCH else "en_US.UTF-8"
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL=LOCALE, LANG=LOCALE, LANGUAGE="", HOME=str(TMP),
                  XDG_CONFIG_HOME=str(TMP / "config"), BUGOS_SYS=str(TMP / "sys"), BUGOS_MEERDERE="1",
                  XDG_RUNTIME_DIR=str(TMP / "run"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ------------------------------------------------------------------------------------- the index file ---
if not DUTCH:
    stale = subprocess.run([sys.executable, str(ROOT / "tools" / "build-settings-index.py"), "--check"],
                           capture_output=True, text=True, timeout=600)
    check(stale.returncode == 0, "index: settings-index.json is up to date (else run: python3 "
                                 "tools/build-settings-index.py)")
    if stale.returncode:
        print(stale.stderr[-6000:])

try:
    data = json.loads(INDEX.read_text(encoding="utf-8"))
except (OSError, ValueError):
    data = {}
entries = data.get("settings") or []
by_anchor = {(e["page"], e["anchor"]): e for e in entries}
if not DUTCH:
    check(len(entries) >= 150, f"index: holds the settings of every page ({len(entries)})")
    check(len(by_anchor) == len(entries), "index: every anchor is unique on its page")
    check(all(e["title"].get("nl") and e["title"].get("en") for e in entries), "index: every title in Dutch and English")
    zero = by_anchor.get(("graphics-card", "zero-rpm"), {})
    check(zero.get("title") == {"en": "Zero RPM", "nl": "Nul toeren"} and zero.get("kind") == "row"
          and (zero.get("section") or {}).get("en") == "Performance tuning",
          "index: Graphics card > Zero RPM, with both languages and its section")
    check(("graphics-card", "max-memory-clock") in by_anchor and ("captures", "video-codec") in by_anchor,
          "index: rows behind a collapsed expander are in it too")
    check(("firewall", "restore-defaults") in by_anchor and by_anchor[("firewall", "restore-defaults")]["kind"] == "action",
          "index: a button of its own on a sub-page (Firewall > Restore defaults)")
    # Beta (CLAUDE.md): BETA_PAGES and BETA_ROWS name real pages and settings, so taking a label off is one line.
    import bugos_settings_onderdelen as so
    unknown = sorted(r for r in so.BETA_ROWS if tuple(r.split("/", 1)) not in by_anchor and not r.startswith("start/"))   # (Home is not in the index)
    check(not unknown and so.BETA_PAGES <= set(data.get("pages") or {}),
          f"beta: every Beta page and row is a real page and setting ({unknown or sorted(so.BETA_PAGES)})")
    # Every jump to one setting that is written down somewhere leads to a setting that is there (B296). An anchor is the
    # English title of its row: a new title is a new anchor. (The links of DEPENDENCIES: test_settings_dependencies.py.)
    JUMPS = [re.compile(p) for p in (
        r"""instelling:([a-z][a-z0-9-]*)#([a-z0-9][a-z0-9-]*)""",
        r"""\bbugos-settings ([a-z][a-z0-9-]*) --setting[ =]([a-z0-9][a-z0-9-]*)""",
        r"""["']bugos-settings["'],\s*["']([a-z][a-z0-9-]*)["'],\s*["']--setting["'],\s*["']([a-z0-9][a-z0-9-]*)["']""",
        r"""\b(?:ga_naar_instelling|find_entry)\(\s*["']([a-z][a-z0-9-]*)["'],\s*["']([a-z0-9][a-z0-9-]*)["']""")]
    OPENS = re.compile(r"""(?:["']bugos-settings["'],\s*["']|Exec=bugos-settings |instelling:)"""
                       r"""([a-z][a-z0-9-]*)(?=["'#\s])""")
    TEXT_FILES = {"", ".py", ".sh", ".qml", ".js", ".cpp", ".h", ".md", ".html", ".desktop", ".service"}

    def jumps(text: str) -> list[tuple[str, str]]:
        return [m.groups() for p in JUMPS for m in p.finditer(text)]

    old = "instelling:tijd#login-screen", '["bugos-settings", "tijd", "--setting", "login-screen"]', \
        "bugos-settings tijd --setting=login-screen", 'win.ga_naar_instelling("tijd", "login-screen")'
    check([jumps(text) for text in old] == [[("tijd", "login-screen")]] * 4,
          "jumps: the four ways to write one are seen")
    written: dict[tuple[str, str], str] = {}
    opened: dict[str, str] = {}
    for top in ("system_files", "shell", "docs", "tools", "website"):
        for path in sorted((ROOT / top).rglob("*")):
            if path.suffix not in TEXT_FILES or path == Path(__file__).resolve() or path.is_symlink() \
                    or not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            written.update((j, path.name) for j in jumps(text))
            if top in ("system_files", "shell"):   # ('bugos-…': a list of programs)
                opened.update((m.group(1), path.name) for m in OPENS.finditer(text)
                              if not m.group(1).startswith("bugos-"))
    lost = {j: name for j, name in written.items() if j not in by_anchor}
    check(len(written) > 4 and not lost,
          f"jumps: the {len(written)} jumps to one setting in the system, the shell, the documents and the tests lead "
          f"to a setting that is there ({lost})")
    check("instant replay" in by_anchor.get(("captures", "record-what-happened"), {}).get("keywords", ""),
          "index: extra keywords of a single setting (setting_keywords)")
    titles = " | ".join(e["title"]["en"] for e in entries)
    sample = ["Canon PIXMA", "Bugie", "Library free Wi-Fi", "Neighbours", "Homework", "Logitech", "Radeon",
              "Brief aan de bank", "document is waiting", "Systeempakketten"]
    check(not [s for s in sample if s in titles], "index: no sample content (printers, networks, people, devices, "
                                                  f"parts) ({[s for s in sample if s in titles]})")
    check(not any(e["page"] in ("start", "geavanceerd") for e in entries),
          "index: not Start (the search itself) and not the module list of Advanced")
    check(not any(any(ch.isdigit() for ch in e["title"]["en"]) and ":" in e["title"]["en"] for e in entries),
          "index: no clock times or dates")
    # What a row says about this computer right now is not a line about the setting.
    states = {"On", "Off", "On battery", "Plugged in", "Running", "Connected", "Not connected", "Muted", "Present."}
    now = {f"{e['page']}#{e['anchor']}": e["description"]["en"] for e in entries
           if e.get("description", {}).get("en") in states}
    check(not now, f"index: the line under a setting is not the state of the computer that built the index ({now})")

# ------------------------------------------------------------------------------------- the window ---
import bugos_config as bi  # noqa: E402
import bugos_kde_modules as km  # noqa: E402
import bugos_settings_search as ss  # noqa: E402

loader = importlib.machinery.SourceFileLoader("bugos_settings_app", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("bugos_settings_app", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["bugos_settings_app"] = mod
loader.exec_module(mod)

from PySide6.QtCore import QPoint, Qt, QThreadPool  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
bi._VB["gpu_overdrive"] = True   # the sample graphics card with fan control and clocks (behind Advanced)
win = mod.Instellingen("start")
win.resize(1120, 1000)
win.show()


def settle(ms: int = 0) -> None:
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
    if ms:
        QTest.qWait(ms)


settle()


def results(query: str) -> list:
    win.ga_naar("start")
    win.zoekveld.setText(query)
    settle()
    return [c for _row, c in getattr(win.paginas["start"], "resultaten", [])]


def found(query: str, page: str, anchor: str = "", top: int = 3) -> bool:
    res = results(query)[:top]
    return any(c.page == page and c.anchor == anchor for c in res)


def in_view(page, widget) -> bool:
    y = widget.mapTo(page.viewport(), QPoint(0, 0)).y()
    return widget.isVisibleTo(page) and y >= 0 and y + widget.height() <= page.viewport().height()


def flashed(widget) -> bool:
    overlay = widget.findChild(QWidget, "searchHighlight")
    return overlay is not None and overlay.isVisible()


if DUTCH:
    # ------------------------------------------------------------------ Dutch computer, English words ---
    res = results("zero rpm")
    c = res[0] if res else None
    check(c is not None and c.title == "Nul toeren" and c.location == "Apps en gamen > Videokaart · Prestaties afstellen",
          f"nl: 'zero rpm' finds 'Nul toeren', where it is in Dutch ({c.title if c else None}, {c.location if c else None})")
    check(found("battery health", "energie", "battery-health"), "nl: English 'battery health' finds Batterijconditie")
    check(found("laadlimiet", "energie", "charge-limit"), "nl: Dutch 'laadlimiet' finds it too")
    res = results("dictionary")
    check(any(c.module == "kcm_spellchecking" and c.title == "Spellingcontrole"
              and c.location == "Geavanceerd · Taal, tijd en toegankelijkheid" for c in res),
          "nl: a KDE module by its English keyword, with its Dutch name ('Geavanceerd · <groep>')")
    res = results("xyzzy")
    lay = win.paginas["start"].zoek_kaart.lay
    rows = [lay.itemAt(i).widget() for i in range(lay.count()) if isinstance(lay.itemAt(i).widget(), mod.Rij)]
    check(not getattr(win.paginas["start"], "resultaten", []) and [r.titel.text() for r in rows] == ["Niks gevonden"],
          "nl: 'Niks gevonden'")
    win.close()
    sys.exit(1 if failures else 0)

# ---------------------------------------------------------------------------- single settings (EN) ---
CASES = [
    ("zero rpm", "graphics-card", "zero-rpm"),
    ("nul toeren", "graphics-card", "zero-rpm"),                      # Dutch on an English computer
    ("Zero RPM", "graphics-card", "zero-rpm"),                        # capitals
    ("charge limit", "energie", "charge-limit"),
    ("LAADLIMIET", "energie", "charge-limit"),
    ("connectivity checks", "privacy", "connectivity-checks"),
    ("instant replay", "captures", "record-what-happened"),           # a setting's extra keyword
    ("polling rate", "muis", "polling-rate"),
    ("restore defaults firewall", "firewall", "restore-defaults"),    # the page name counts as context
    ("night light", "scherm", "night-light"),
    ("refresh rate", "scherm", "refresh-rate"),
    ("sticky keys", "zien", "sticky-keys"),
    ("plaktoetsen", "zien", "sticky-keys"),
    ("do not disturb", "meldingen", "do-not-disturb"),
    ("hide automatically", "taakbalk", "hide-automatically"),
    ("max memory clock", "graphics-card", "max-memory-clock"),
    ("beste energie-efficientie", "energie", "section-best-power-efficiency"),   # without the ë
    ("ENERGIE-EFFICIËNTIE", "energie", "section-best-power-efficiency"),
    ("num lock", "toetsenbord", "num-lock-on-at-startup"),
    ("pair a new device", "bluetooth", "pair-a-new-device"),
    ("true black", "uiterlijk", "true-black-oled"),
    ("video codec", "captures", "video-codec"),
    ("tap to click", "muis", "tap-to-click"),
    ("let calls through", "spelen", "let-calls-through"),
]
for query, page, anchor in CASES:
    check(found(query, page, anchor), f"search: '{query}' finds {page} > {anchor}")
if opened:
    unknown = {p: name for p, name in opened.items() if p not in mod.PAGE_WORDS}
    check(len(opened) > 15 and not unknown,
          f"jumps: the {len(opened)} pages that BugOS opens by name are there ({unknown})")
# B296 gave these rows the name they have on other systems. Who knows the old one still finds them, in both languages.
OLD_NAMES = [
    ("log in without a password", "inloggen zonder wachtwoord", "inloggen", "sign-in-automatically"),
    ("lock by itself when you step away", "vanzelf op slot als je even weg bent", "inloggen", "lock-automatically"),
    ("stepping away", "even weg", "inloggen", "lock-the-screen"),
    ("login screen", "inlogscherm", "tijd", "sign-in-screen"),
    ("big letters", "grote letters", "zien", "large-text"),
    ("bring the whole screen closer", "het hele scherm dichterbij halen", "zien", "zoom"),
    ("lost the pointer", "muisaanwijzer kwijt", "zien", "shake-the-mouse-to-find-the-pointer"),
    ("scroll like on a mac", "scrollen zoals op een mac", "muis", "natural-scrolling"),
    ("make everything bigger or smaller", "alles groter of kleiner", "scherm", "scale"),
    ("where is this screen", "waar staat dit scherm", "scherm", "position"),
    ("holding a key repeats it", "toets ingedrukt houden herhaalt hem", "toetsenbord", "repeat-keys"),
    ("wait before repeating starts", "wachten voor het herhalen begint", "toetsenbord", "repeat-delay"),
    ("screen off when you do nothing", "scherm uit als je niets doet", "energie", "turn-off-the-screen-after"),
    ("sleep when you do nothing", "slaapstand als je niets doet", "energie", "sleep-after"),
    ("see what a notification looks like", "zo ziet een melding eruit", "meldingen", "test-notification"),
]
for english, dutch, page, anchor in OLD_NAMES:
    check(found(english, page, anchor) and found(dutch, page, anchor),
          f"search: the old names '{english}' and '{dutch}' find {page} > {anchor}")
check(found("log in", "inloggen") and found("login", "inloggen")
      and found("log out", "inloggen", "sign-in-automatically"),
      "search: 'log in', 'login' and 'log out' find Sign-in options and its rows")
check(not found("zero night", "graphics-card", "zero-rpm", top=20), "search: every word must match")

res = results("zero rpm")
check(bool(res) and res[0].kind == "setting" and res[0].title == "Zero RPM"
      and res[0].location == "Apps and gaming > Graphics card · Performance tuning",
      f"search: a result shows the setting and where it is ({res[0].location if res else None})")
rows = [r for r, _c in win.paginas["start"].resultaten]
check(bool(rows) and rows[0].titel.text() == "Zero RPM" and rows[0].uitleg.text().startswith("Apps and gaming"),
      "search: the result row has the name and, under it, where it is")

res = results("charge limit")
check(len(res) >= 2 and res[0].kind == "page" and res[0].page == "energie"
      and res[1].kind == "setting" and res[1].anchor == "charge-limit",
      "ranking: the page (Power) right above its own setting (Charge limit)")
res = results("battery")
kinds = [(c.kind, c.page, c.anchor) for c in res]
# (Battery usage is a page of its own whose title starts with the word too: pages come before settings.)
check(kinds[:3] == [("page", "energie", ""), ("page", "battery-usage", ""), ("setting", "energie", "battery")],
      f"ranking: a title that starts with the word first, its page above it ({kinds[:3]})")
check(len(results("a")) <= ss.MAX_RESULTS, f"ranking: at most {ss.MAX_RESULTS} results")
res = results("gpu")
check(bool(res) and res[0].page == "graphics-card", "search: the page keywords (zoekwoorden) still count")

# 'Nothing found'
res = results("xyzzy qwerty")
start_page = win.paginas["start"]
lay = start_page.zoek_kaart.lay
rows = [lay.itemAt(i).widget() for i in range(lay.count()) if isinstance(lay.itemAt(i).widget(), mod.Rij)]
check(not res and len(rows) == 1 and rows[0].titel.text() == "Nothing found"
      and start_page.zoek_kaart.isVisibleTo(start_page), "search: 'Nothing found' when nothing matches")
win.zoekveld.setText("")
settle()
check(not start_page.zoek_kaart.isVisibleTo(start_page) and start_page.ik_kaart.isVisibleTo(start_page),
      "search: an empty field shows Home again")

# ----------------------------------------------------------------------------------- KDE modules ---
res = results("spell")
mods = [c for c in res if c.kind == "module"]
check(bool(mods) and mods[0].module == "kcm_spellchecking" and mods[0].title == "Spell Check"
      and mods[0].location == "Advanced · Language, time and accessibility",
      f"kde: a module by name, 'Advanced · <group>' under it ({mods[0].location if mods else None})")
check(any(c.module == "kcm_spellchecking" for c in results("dictionary")), "kde: a module by KDE's keyword")
check(any(c.module == "kcm_spellchecking" for c in results("woordenboek")), "kde: a module by its Dutch keyword")
check(any(c.module == "kcm_spellchecking" for c in results("spellingcontrole")), "kde: a module by its Dutch name")
res = results("display configuration")
check(any(c.kind == "page" and c.page == "scherm" for c in res) and not any(c.module == "kcm_kscreen" for c in res),
      "kde: a module that BugOS has a page for (Display Configuration) finds the Display page, not the module")
res = results("vrr")
check(not any(c.module == "kcm_kscreen" for c in res) and any(c.page == "scherm" for c in res),
      "kde: its keywords find the BugOS page and it does not show twice")
res = results("dictionary")
win.open_result(next(c for c in res if c.kind == "module"))
settle()
check(start_page.melding.isVisible() and "Spell Check" in start_page.melding.tekst.text(),
      "kde: a module result opens the module on its own (sample mode: says so)")

# Reading real metadata: English, Dutch and the computer's language only.
meta = {"KPlugin": {"Name": "Spell Check", "Name[nl]": "Spellingcontrole", "Name[de]": "Rechtschreibprüfung",
                    "Description": "Spell Checker Dictionaries", "Description[nl]": "Woordenboeken"},
        "X-KDE-Keywords": "spell,grammar check", "X-KDE-Keywords[nl]": "spelling,grammatica",
        "X-KDE-Keywords[tr]": "yazım", "X-KDE-System-Settings-Parent-Category": "regionalsettings"}
m = km.module_from_metadata("kcm_spellchecking", meta, "en")
check(m.names.split("\n") == ["Spell Check", "Spellingcontrole"] and "grammatica" in m.search
      and "woordenboeken" in m.search and "yazim" not in m.search and "rechtschreib" not in m.search,
      "kde: metadata gives names and keywords in English and Dutch, not in every other language")
m = km.module_from_metadata("kcm_spellchecking", meta, "de")
check("Rechtschreibprüfung" in m.names and "Spell Check" in m.names, "kde: and in the computer's own language")
desktop = TMP / "kcm_proxy.desktop"
desktop.write_text("[Desktop Entry]\nType=Application\nName=Proxy\nName[nl]=Proxyserver\nComment=Configure proxies\n"
                   "X-KDE-Keywords=proxy,socks\nX-KDE-Keywords[nl]=proxy,tussenserver\n")
m = km.module_from_desktop("kcm_proxy", km.read_desktop_file(desktop), "en")
check(m is not None and "tussenserver" in m.search and "socks" in m.search and "Proxyserver" in m.names,
      "kde: a module from a .desktop file too")

# ------------------------------------------------------------------------------------ opening a result ---
win.zoekveld.setText("zero rpm")
settle()
win.zoekveld.returnPressed.emit()
settle(150)
gpu = win.paginas["graphics-card"]
check(win.huidige() == "graphics-card", "open: Enter in the search field opens the first result")
check(in_view(gpu, gpu.zero_rpm_row) and flashed(gpu.zero_rpm_row),
      "open: the setting is in view and flashed (accent highlight)")

gpu.advanced_open = False
gpu.show_advanced()
gpu.verticalScrollBar().setValue(0)
res = results("max memory clock")
row = next(r for r, c in win.paginas["start"].resultaten if c.anchor == "max-memory-clock")
t0 = time.perf_counter()
row.geklikt.emit()
settle(150)
check(win.huidige() == "graphics-card" and gpu.advanced_open and in_view(gpu, gpu.mclk_row) and flashed(gpu.mclk_row),
      "open: a row inside a collapsed expander (Graphics card > Advanced): opened, in view, flashed")

res = results("video codec")
win.open_result(next(c for c in res if c.anchor == "video-codec"))
settle(150)
cap = win.paginas["captures"]
check(win.huidige() == "captures" and in_view(cap, cap.codec_row) and flashed(cap.codec_row),
      "open: Captures > Advanced > Video codec, the same")

res = results("restore defaults")
win.open_result(next(c for c in res if c.anchor == "restore-defaults"))
settle(150)
fw = win.paginas["firewall"]
check(win.huidige() == "firewall" and in_view(fw, fw.restore_button) and flashed(fw.restore_button),
      "open: a sub-page (Account and privacy > Firewall), its button in view and flashed")
check(win.nav.sleutel(win.nav.currentRow()) == "firewall", "open: the sidebar shows the sub-page")

res = results("polling rate")
win.open_result(next(c for c in res if c.anchor == "polling-rate"))
settle(250)
mouse = win.paginas["muis"]
rate = ss.find_widget(mouse, ss.find_entry("muis", "polling-rate"))
check(rate is not None and in_view(mouse, rate) and flashed(rate),
      "open: a row the page makes after it loaded (Mouse > Polling rate)")

res = results("hide automatically")
win.open_result(next(c for c in res if c.anchor == "hide-automatically"))
settle(150)
bar = win.paginas["taakbalk"]
heading = ss.find_widget(bar, ss.find_entry("taakbalk", "hide-automatically"))
check(heading is not None and in_view(bar, heading) and flashed(heading), "open: a card heading (Taskbar)")

check(win.terug_lijst and win.terug_lijst[-1] == "start", "open: Back goes to Home")

# --------------------------------------------------------------------------- leaving search mode ---
# Owner, 2026-12: "search, then clicking a result does not clear the search bar, and Home is then the search result".
# Like Windows 11: opening a result empties the field and leaves search mode; any click in the sidebar does too.
start_page = win.paginas["start"]


def click_sidebar(key: str) -> None:
    row = next(r for r in range(win.nav.count()) if win.nav.sleutel(r) == key)
    rect = win.nav.visualItemRect(win.nav.item(row))
    QTest.mouseClick(win.nav.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())
    settle()


def home_shown() -> bool:
    return (win.huidige() == "start" and start_page.ik_kaart.isVisibleTo(start_page)
            and not start_page.zoek_kaart.isVisibleTo(start_page))


res = results("zero rpm")
row = next(r for r, c in start_page.resultaten if c.anchor == "zero-rpm")
row.geklikt.emit()
settle()
check(win.huidige() == "graphics-card" and win.zoekveld.text() == "",
      "search mode: opening a result empties the search field")
click_sidebar("start")
check(home_shown(), "search mode: after opening a result, Home in the sidebar shows Home, not the results")
results("battery")
win.zoekveld.returnPressed.emit()
settle()
check(win.huidige() == "energie" and win.zoekveld.text() == "", "search mode: Enter opens the first result and empties "
                                                                "the field")
results("battery")
click_sidebar("tijd")
check(win.huidige() == "tijd" and win.zoekveld.text() == "",
      "search mode: a click on another page in the sidebar leaves search mode")
click_sidebar("start")
check(home_shown(), "search mode: ... and Home is Home again")
results("battery")
check(start_page.zoek_kaart.isVisibleTo(start_page), "search mode: the results show on Home")
click_sidebar("start")
check(home_shown() and win.zoekveld.text() == "", "search mode: Home in the sidebar while the results show: Home")
win.ga_naar("wifi")
settle()
win.zoekveld.setText("zero rpm")
settle()
check(win.huidige() == "start" and win.zoekveld.text() == "zero rpm" and start_page.zoek_kaart.isVisibleTo(start_page),
      "search mode: typing on another page still opens the results on Home and keeps what you typed")
res = results("dictionary")
win.open_result(next(c for c in res if c.kind == "module"))
settle()
check(win.zoekveld.text() == "" and home_shown(), "search mode: opening a KDE module result empties the field too")

# Beta badges: next to a page title (Graphics card) and next to rows and a card heading (Gaming and coding).
import bugos_settings_onderdelen as so  # noqa: E402
win.ga_naar("spelen")
settle()
sp = win.paginas["spelen"]
badges = [b.text() for b in sp.findChildren(so.BetaBadge)]
check(sp.beta_label is None and sp.overlay_row.badge is not None and sp.hdr_games_row.badge is not None
      and sp.paused_row.badge is not None and sp.games_auto_row.badge is not None and len(badges) == 7
      and set(badges) == {so.t("Bèta", "Beta")},
      f"beta: Gaming and coding: Turn on with games, Recent games, Performance overlay, Let calls through, While you "
      f"play, HDR in games and the "
      f"anti-cheat card carry Beta, the page title not ({len(badges)})")
# No game played yet: the 'Recent games' heading is hidden, and its Beta badge with it (B031), then both show again.
def lonely(page) -> list[str]:
    """Beta badges that show while the heading next to them does not."""
    return [b.accessibleName() for b in page.findChildren(so.BetaBadge)
            if b.isVisibleTo(page) and b.parentWidget().objectName() == "beta_rij"
            and not b.parentWidget().layout().itemAt(0).widget().isVisibleTo(page)]


played = sp.games_data
sp.show_games({"auto": True, "games": {}})
settle()
none_shown = not sp.games_title.isVisibleTo(sp) and not lonely(sp) and not sp.games_title.parentWidget().isVisibleTo(sp)
sp.show_games(played)
settle()
check(none_shown and sp.games_title.isVisibleTo(sp) and sp.games_title.parentWidget().isVisibleTo(sp),
      f"beta: a hidden heading (Recent games, before a game was played) takes its badge along, and brings it back ({none_shown})")
for key, page_ in list(win.paginas.items()):
    check(not lonely(page_), f"beta: {key}: no Beta badge without its heading")
win.ga_naar("spelen")
settle()
offs = {}
for b in sp.findChildren(so.BetaBadge):
    if b.isVisibleTo(sp) and b.parentWidget().objectName() == "beta_rij":
        heading = b.parentWidget().layout().itemAt(0).widget()
        offs[heading.text()] = heading.y() + heading.contentsRect().center().y() - b.geometry().center().y()
check(len(offs) == 2 and all(abs(o) <= 1 for o in offs.values()),
      f"beta: the badge is level with the words of its heading, not a few pixels higher ({offs})")
gp = win.paginas["graphics-card"]
check(gp.beta_label is not None and gp.beta_label.isVisibleTo(gp)
      and gp.beta_label.parentWidget() is gp.titel.parentWidget(),
      "beta: Graphics card: the badge sits next to the page title")

# A setting this computer does not have: the page opens and says so.
bi._VB["gpu_overdrive"] = False
win.ga_naar("start")
gpu.ververs()
settle()
win.ga_naar_instelling("graphics-card", "zero-rpm")
settle()
QTest.qWait(1400)
settle()
check(win.huidige() == "graphics-card" and not gpu.zero_rpm_row.isVisibleTo(gpu) and gpu.melding.isVisible()
      and "Zero RPM isn't available on this computer." in gpu.melding.tekst.text(),
      "open: a setting this computer does not have: 'Zero RPM isn't available on this computer.'")
bi._VB["gpu_overdrive"] = True
gpu.ververs()
settle()

# B423: a page that is still reading: nobody can say yet that the setting is not on this computer.
class Slow:
    """The Graphics card page takes this long to read what the computer has."""

    def __init__(self, seconds: float):
        self.page, self.seconds = type(gpu), seconds
        self.real = self.page.__dict__["load"]

    def __enter__(self):
        self.page.load = staticmethod(lambda *a: (time.sleep(self.seconds), self.real.__func__(*a))[1])

    def __exit__(self, *_):
        self.page.load = self.real


said = []
for there in (True, False):
    bi._VB["gpu_overdrive"] = there
    win3 = mod.Instellingen("start")
    win3.show()
    settle()
    gpu3 = win3.paginas["graphics-card"]
    with Slow(1.5):
        win3.ga_naar_instelling("graphics-card", "zero-rpm")
        QTest.qWait(1300)
        said.append(gpu3.melding.isVisible() and gpu3.melding.tekst.text())
        settle(300 if there else 1400)
    said.append(gpu3.melding.tekst.text() if gpu3.melding.isVisible() else in_view(gpu3, gpu3.zero_rpm_row) and flashed(gpu3.zero_rpm_row))
    win3.close()
bi._VB["gpu_overdrive"] = True
check(said == [False, True, False, "Zero RPM isn't available on this computer."],
      f"open: a page that takes a moment: the setting shows when the page has it, and only then 'not available' ({said})")

# A jump by an old name (a Start menu that was open during the update, someone's own shortcut) opens the page (B296).
win.ga_naar("start")
win.ga_naar_instelling("inloggen", "log-in-without-a-password")
settle()
signin = win.paginas["inloggen"]
check(win.huidige() == "inloggen" and signin.isVisible() and not signin.melding.isVisible(),
      "open: a setting that has another name now: its page, and nothing about a setting that is not there")

# Command line: bugos-settings <page> --setting <anchor>, also when Settings is open already.
check(mod.setting_argument(["graphics-card", "--setting", "zero-rpm"]) == "zero-rpm"
      and mod.setting_argument(["--setting=zero-rpm"]) == "zero-rpm" and mod.setting_argument(["wifi"]) == ""
      and mod.begin_pagina(["graphics-card", "--setting", "zero-rpm"]) == "graphics-card",
      "cli: --setting <anchor> next to the page")
win.ga_naar("start")
gpu.verticalScrollBar().setValue(0)
win.tweede_start(["graphics-card", "--setting", "zero-rpm"])
settle(150)
check(win.huidige() == "graphics-card" and in_view(gpu, gpu.zero_rpm_row) and flashed(gpu.zero_rpm_row),
      "cli: Settings already open: a second start with --setting opens that setting")
win2 = mod.Instellingen("captures")   # as main() does: the jump starts before the window shows
win2.resize(1120, 700)
win2.ga_naar_instelling("captures", "start-or-stop-recording")
win2.show()
settle(250)
cap2 = win2.paginas["captures"]
rate2 = ss.find_widget(cap2, ss.find_entry("captures", "start-or-stop-recording"))
check(win2.huidige() == "captures" and rate2 is not None and in_view(cap2, rate2) and flashed(rate2)
      and cap2.verticalScrollBar().value() > 0, "cli: a new window opened on a setting at the bottom of the page")
win2.close()

# ---------------------------------------------------------------------------------------- speed ---
ss._CACHE.clear()
t0 = time.perf_counter()
win._candidates = None
for q in ("zero rpm", "battery", "spell", "night light", "a"):
    ss.rank(q, win.search_candidates())
took = (time.perf_counter() - t0) * 1000
check(took < 150, f"speed: reading the index and five searches take {took:.0f} ms")

# ------------------------------------------------------------------------------------- Start menu ---
stub = TMP / "bin"
stub.mkdir()
log = TMP / "started.log"
(stub / "bugos-settings").write_text(f"#!/bin/sh\necho \"bugos-settings $*\" >> '{log}'\n")
(stub / "bugos-settings").chmod(0o755)
env = dict(os.environ, PATH=f"{stub}{os.pathsep}{os.environ.get('PATH', '')}", LC_ALL="en_US.UTF-8")
start_data = ROOT / "system_files" / "usr" / "bin" / "bugos-start-data"
out = subprocess.run([sys.executable, str(start_data)], capture_output=True, text=True, env=env, timeout=60)
try:
    apps = json.loads(out.stdout).get("apps", [])
except ValueError:
    apps = []
zero = next((a for a in apps if a.get("pad") == "instelling:graphics-card#zero-rpm"), None)
check(zero is not None and zero["naam"] == "Zero RPM" and zero["soort"] == "instelling"
      and zero["uitleg"] == "Settings > Graphics card" and "nul toeren" in zero["zoek"],
      "start: the Start menu finds single settings (Zero RPM, also as 'nul toeren')")
check(any(a.get("pad") == "instelling:wifi" for a in apps)
      and [a["pad"] for a in apps if a.get("soort") == "instelling"].index("instelling:wifi")
      < [a["pad"] for a in apps if a.get("soort") == "instelling"].index("instelling:graphics-card#zero-rpm"),
      "start: the pages stay, before the single settings")
subprocess.run([sys.executable, str(start_data), "--start", "instelling:graphics-card#zero-rpm"], env=env, timeout=30)
for _ in range(50):
    if log.exists() and log.read_text().strip():
        break
    time.sleep(0.1)
check(log.exists() and "bugos-settings graphics-card --setting zero-rpm" in log.read_text(),
      "start: opening it runs 'bugos-settings graphics-card --setting zero-rpm'")

# The pages in Start's own list have the titles of Settings, in both languages (B296).
listed = next(ast.literal_eval(node.value) for node in ast.parse(start_data.read_text(encoding="utf-8")).body
              if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "INSTELLINGEN")
titles = {k.sleutel: (k.titel_nl, k.titel_en) for k in mod.PAGINAS}
other = {key: (nl, en, titles.get(key)) for key, nl, en, *_ in listed if (nl, en) != titles.get(key)}
check(len(listed) > 15 and not other,
      f"start: the {len(listed)} pages of its own list have the names of Settings, in both languages ({other})")

# B212: Start finds every page by its name, not only the pages of a list of its own. And only the pages that this computer
# has: the ones Settings itself shows (shown()), here on a computer with everything and on one without the extra hardware.
SHOWN = """
import importlib.machinery, importlib.util, json, sys
sys.path.insert(0, sys.argv[1])
import bugos_family
bugos_family.HELPER = "/bin/sh"   # is in the image
loader = importlib.machinery.SourceFileLoader("settings_app", sys.argv[2])
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("settings_app", loader))
sys.modules["settings_app"] = mod
loader.exec_module(mod)
print(json.dumps({k.sleutel: [k.titel_nl, k.titel_en] for k in mod.PAGINAS if mod.page_shown(k)}))
"""
for program in ("headsetcontrol", "openrgb", "flatpak", "virsh", "virt-install", "xfreerdp3", "kdeconnectd"):
    (stub / program).write_text("#!/bin/sh\nexit 0\n")   # these are in the image too
    (stub / program).chmod(0o755)
rules = TMP / "usb.rules"
rules.write_text('SUBSYSTEMS=="usb", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="2202", TAG+="uaccess"\n')
found: dict[str, tuple[dict, dict, set]] = {}
for computer in ("everything", "nothing extra"):
    base = TMP / computer.replace(" ", "-")
    files = {"sys/module/xpad/initstate": "live"}   # a controller driver, as on every PC
    if computer == "everything":
        files.update({"sys/class/power_supply/BAT0/type": "Battery", "sys/class/bluetooth/hci0/uevent": "", "kvm": "",
                      "sys/bus/usb/devices/1-1/idVendor": "1038", "sys/bus/usb/devices/1-1/idProduct": "2202",
                      "home/.local/share/flatpak/app/com.valvesoftware.Steam/current": ""})
    for name, text in {"sys/class/input/uevent": "", "home/.config/x": "", **files}.items():
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_text(text)
    pc = {**env, "HOME": str(base / "home"), "BUGOS_SYS": str(base / "sys"), "BUGOS_KVM_DEVICE": str(base / "kvm"),
          "XDG_CONFIG_HOME": str(base / "home/.config"), "XDG_CACHE_HOME": str(base / "home/.cache"),
          "BUGOS_FLATPAK_SYSTEM": str(base / "no-system-flatpak"), "BUGOS_KDECONNECTD": str(stub / "kdeconnectd"),
          "BUGOS_HEADSET_RULES": str(rules), "BUGOS_OPENRGB_RULES": str(rules)}
    del pc["BUGOS_INSTELLINGEN_VOORBEELD"]
    out = subprocess.run([sys.executable, "-c", SHOWN, str(PY), str(ROOT / "system_files/usr/bin/bugos-settings")],
                         capture_output=True, text=True, env=pc, timeout=120)
    if out.returncode:
        print(out.stderr[-2000:])
    pages = {key: titles[1] for key, titles in json.loads(out.stdout or "{}").items() if key != "start"}
    out = subprocess.run([sys.executable, str(start_data)], capture_output=True, text=True, env=pc, timeout=60)
    places = [(a["pad"].removeprefix("instelling:"), a["naam"]) for a in json.loads(out.stdout or "{}").get("apps", [])
              if a.get("soort") == "instelling"]
    found[computer] = pages, {k: v for k, v in places if "#" not in k}, {k.split("#")[0] for k, _v in places if "#" in k}
for computer, (pages, in_start, with_settings) in found.items():
    check(len(pages) > 30 and in_start == pages,
          f"start: on a computer with {computer} Start finds the {len(pages)} pages of Settings by their names "
          f"(missing: {sorted(set(pages) - set(in_start))}, too many: {sorted(set(in_start) - set(pages))}, "
          f"another name: {sorted(k for k in pages if in_start.get(k, pages[k]) != pages[k])})")
    check(with_settings and with_settings <= set(pages),
          f"start: and there no settings of a page it does not have ({sorted(with_settings - set(pages))})")
# The virtual machine settings of Windows apps: the page is on every PC, these only with hardware virtualization. Start
# and Settings leave out the same ones, and every one of them is a setting of the index.
start_loader = importlib.machinery.SourceFileLoader("start_data", str(start_data))
start_mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("start_data", start_loader))
sys.modules["start_data"] = start_mod
start_loader.exec_module(start_mod)
indexed = {e["anchor"] for e in ss.load_index() if e["page"] == "windows-apps"}
check(start_mod.WINDOWS_VM_ANCHORS == ss.WINDOWS_VM_ANCHORS and ss.WINDOWS_VM_ANCHORS <= indexed,
      f"windows apps: the same virtual machine settings for Start and Settings, all in the index "
      f"({sorted(ss.WINDOWS_VM_ANCHORS - indexed)})")
left = {e["anchor"] for e in ss.without_virtual_machine(ss.load_index()) if e["page"] == "windows-apps"}
check({"install-a-windows-app", "microsoft-365-in-start", "advanced", "drive-c"} <= left
      and not left & ss.WINDOWS_VM_ANCHORS, f"windows apps: without virtualization the programs stay ({sorted(left)})")

check(len(found["everything"][0]) > len(found["nothing extra"][0]) + 4, "start: the two computers of this test differ")
by_words = {word: [a["pad"] for a in apps if a.get("soort") == "instelling" and "#" not in a["pad"] and word in a["zoek"]]
            for word in ("ouderlijk", "undervolt", "airdrop")}
check(by_words == {"ouderlijk": ["instelling:family"], "undervolt": ["instelling:graphics-card"], "airdrop": ["instelling:nearby"]},
      f"start: and with the same search words as in Settings ({by_words})")

win.close()

# ---------------------------------------------------------------------------------------- Dutch ---
dutch = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--dutch"], capture_output=True, text=True,
                       timeout=600, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
print("\n".join(line for line in dutch.stdout.splitlines() if line.startswith(("OK", "FAIL"))))
failures += dutch.stdout.count("FAIL  ") + (1 if dutch.returncode not in (0, 1) else 0)
if dutch.returncode not in (0, 1):
    print("FAIL  the Dutch run crashed:\n" + dutch.stderr[-2000:])

print(f"\n{'All good' if not failures else f'{failures} failed'}")
sys.exit(1 if failures else 0)
