#!/usr/bin/env python3
"""Test of games in the BugOS Store search (compat-badges): the Games group, its rows, chips and Steam buttons, and the
game page.

What we check, with the fixture dataset from tools/fixtures/games_compat (built by build_files/games_compat.py in a
temporary folder), a fake flatpak (Steam installed or not) and a fake xdg-open that logs its arguments:
  - the search field says 'Search apps and games';
  - searching 'elden ring' shows a Games group after the Store's own apps and before Flathub, Elden Ring first, with
    'Proton: Works' and 'Anti-cheat: Supported'; at most 3 rows, then 'Show all (N)'; a 2-letter search shows none;
  - Steam installed: View in Steam -> 'xdg-open steam://store/1245620'; Steam not installed: Get Steam puts
    com.valvesoftware.Steam in the install queue (one entry point, Winkel.installeer), the button then reads
    'Installing…' and turns into View in Steam once Steam is there; a game without a Steam id (Valorant) has no
    button, one row;
  - the game page: Proton and Anti-cheat facts, one line about the anti-cheat, Details (closed) with the share and
    window, the sources, the date and links to protondb.com and areweanticheatyet.com;
  - no dataset: no Games group, no message, search works as before;
  - the Games page: the games first, then a 'Mods' group with the mod managers (Limo, NOMM, r2modman, ...), each
    once; the Mods topic has a tile and its own page; searching 'discord' shows Discord, then Vesktop;
  - T-FIT: the search results, the game page and the Games page fit on 1280 x 800 at 100, 125 and 150 %, in Dutch
    and English (nothing scrolls sideways, no text cut off, no button too narrow). Each scale in its own process.

Nothing on your computer changes: a temporary home folder, fake programs, no internet.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_store_games.py
        tools/test_store_games.py --shots <folder>   (also save light and dark screenshots, English)
        (internal: tools/test_store_games.py --fit <scale> <lang>  = one round of the layout test)
"""

from __future__ import annotations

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
BRON = ROOT / "system_files" / "usr" / "bin" / "bugos-store"
FIXTURES = ROOT / "tools" / "fixtures" / "games_compat"
sys.path.insert(0, str(PY))
sys.path.insert(0, str(ROOT / "build_files"))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
SCALES = ("1", "1.25", "1.5")
SCREEN = (1280, 800)


def make_dataset(folder: Path) -> Path:
    """The fixture dataset: the AWACY sample and a dump of generated reports, through the real generator."""
    import datetime as dt
    import io
    import tarfile

    import games_compat as gen
    now = int(dt.datetime(2026, 11, 20, tzinfo=dt.timezone.utc).timestamp())

    def rep(appid, title, yes, no):
        return [{"app": {"steam": {"appId": str(appid)}, "title": title},
                 "responses": {"verdict": "yes" if i < yes else "no"}, "timestamp": now + i} for i in range(yes + no)]

    reports = (json.loads((FIXTURES / "protondb-sample.json").read_text()) + rep(1245620, "ELDEN RING", 789, 22)
               + rep(2622380, "ELDEN RING NIGHTREIGN", 95, 10) + rep(1172470, "Apex Legends", 2, 140)
               + rep(3000001, "Elden Ring Fan Edition", 5, 5) + rep(3000002, "Elden Ring Tribute", 6, 0)
               + rep(3000003, "Eldenwood Tales", 30, 1) + rep(3000004, "Golden Ring Quest", 6, 0))
    data = json.dumps(reports).encode()
    dump = folder / "reports_dec1_2026.tar.gz"
    with tarfile.open(dump, "w:gz") as tar:
        info = tarfile.TarInfo("reports_piiremoved.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    out = folder / "games-compat.json.gz"
    gen.run(out, dt.date(2026, 12, 14), dump, FIXTURES / "awacy-games.json")
    return out


def fake_env(tmp: Path, steam: bool) -> dict:
    """A home folder, a fake flatpak (Steam installed or not; install writes the app into installed.txt) and a fake
    xdg-open that logs what it was asked to open."""
    home = tmp / "home"
    (home / ".config").mkdir(parents=True, exist_ok=True)
    fake = tmp / "fake-bin"
    fake.mkdir(exist_ok=True)
    state = tmp / "installed.txt"
    state.write_text("com.valvesoftware.Steam\n" if steam else "org.example.Other\n")
    log = tmp / "log.txt"
    log.write_text("")
    (fake / "flatpak").write_text(f'''#!/usr/bin/bash
case "$1 $2 $3" in
    "list --app --columns=application") /usr/bin/cat "{state}"; exit 0 ;;
    "list --app --columns=application,name,origin")
        while read -r i; do [ -n "$i" ] && printf '%s\\t%s\\tflathub\\n' "$i" "${{i##*.}}"; done < "{state}"; exit 0 ;;
esac
if [ "$1" = install ]; then
    echo "flatpak install $5" >> "{log}"
    printf 'Installing 1/1… ████▌      45%%  1.2 MB/s  00:05\\r'
    /usr/bin/sleep "${{STORE_GAMES_SLOW:-0.4}}"
    echo "$5" >> "{state}"
    exit 0
fi
exit 0
''')
    (fake / "xdg-open").write_text(f'#!/usr/bin/bash\necho "xdg-open $*" >> "{log}"\n')
    (fake / "busctl").write_text("#!/usr/bin/bash\nexit 1\n")
    for f in fake.iterdir():
        f.chmod(0o755)
    return {"HOME": str(home), "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(tmp / "cache"),
            "BUGOS_APPSTREAM": str(tmp / "appstream"), "BUGOS_MEERDERE": "1", "BUGOS_WINKEL_GEEN_VERVERS": "1",
            "PATH": f"{fake}:/usr/bin:/bin", "STORE_GAMES_LOG": str(log)}


def clean_env() -> None:
    for name in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD"):
        os.environ.pop(name, None)


def load_store(name: str):
    loader = importlib.machinery.SourceFileLoader(name, str(BRON))
    spec = importlib.util.spec_from_loader(name, loader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    loader.exec_module(m)
    return m


# ============================================================================ T-FIT round (own process) ===

def fit(scale: str, lang: str) -> None:
    """One round of the layout test: search results with games, and a game page, at this scale and language.
    Prints 'FIT <state> <what>' for every problem and 'DONE' at the end."""
    store = load_store("bugos_store_games_fit")
    import bugos_ui
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QAbstractScrollArea,
        QApplication,
        QLabel,
        QPushButton,
        QWidget,
    )

    app = QApplication.instance() or bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
    store.start = lambda *a: True
    w = store.Winkel(store.lees_catalogus(ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json"))
    bugos_ui.pas_in_scherm(w)
    w.show()

    def wait(ms: int = 150) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()
        app.processEvents()

    def look(state: str, area) -> None:
        wait()
        problems = []
        screen = w.screen() or QApplication.primaryScreen()
        if w.width() > screen.geometry().width():
            problems.append(f"window {w.width()} wider than the screen")
        for x in w.findChildren(QWidget):
            if not x.isVisible() or x.visibleRegion().isEmpty():
                continue
            if isinstance(x, QAbstractScrollArea) and not isinstance(x, QAbstractItemView):
                if x.horizontalScrollBar().maximum() > 1:
                    problems.append(f"scrolls sideways {x.horizontalScrollBar().maximum()} px")
            elif isinstance(x, QLabel) and x.text() and x.wordWrap() and (x.pixmap() is None or x.pixmap().isNull()):
                if x.heightForWidth(x.width()) > x.height() + 1:
                    problems.append(f"text cut off {x.text()[:40]!r}")
            elif isinstance(x, QPushButton) and x.text() and x.sizeHint().width() > x.width() + 1:
                problems.append(f"button too narrow {x.text()[:40]!r} {x.width()}<{x.sizeHint().width()}")
        for p in sorted(set(problems)):
            print(f"FIT {state} {p}", flush=True)

    def everywhere(state: str, area) -> None:
        bar = area.verticalScrollBar()
        step = max(50, bar.pageStep() - 40)
        pos = 0
        while True:
            bar.setValue(pos)
            look(f"{state}@{bar.value()}", area)
            if bar.value() >= bar.maximum():
                break
            pos += step
        bar.setValue(0)

    w.zoek.setText("elden ring")
    wait(400)
    print(f"ROWS {len(w.game_rows)}", flush=True)
    everywhere("search", w.scroll)
    w.games_show_all.click()
    wait(200)
    everywhere("search-all", w.scroll)
    w.show_game(w.game_rows[0].game)
    wait(200)
    w.pagina.details_button.click()
    everywhere("page", w.pagina_scroll)
    # While Steam installs (the longest button text): another round of the page.
    w.bezig_met, w.voortgang = "com.valvesoftware.Steam", (45, 1, 2)
    w.ververs_alles()
    everywhere("page-installing", w.pagina_scroll)
    # The Games page with its Mods group.
    w.terug()
    w.zoek.setText("")
    w.bezig_met, w.voortgang = None, None
    w.lijst.setCurrentRow(next(i for i in range(w.lijst.count()) if w.lijst.sleutel(i) == "gamen"))
    wait(200)
    everywhere("games-page", w.scroll)
    print("DONE", flush=True)
    sys.stdout.flush()
    os._exit(0)


def fit_rounds(dataset: Path) -> list[tuple[str, list[str], bool, int]]:
    results = []
    for scale in SCALES:
        for lang in ("nl_NL.UTF-8", "en_US.UTF-8"):
            tmp = Path(tempfile.mkdtemp(prefix=f"bugos-store-games-fit-{scale}-{lang[:2]}-"))
            env = dict(os.environ)
            env.pop("LANGUAGE", None)
            env.update(fake_env(tmp, steam=False))
            conf = tmp / "screen.json"
            conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCREEN[0],
                                                     "height": SCREEN[1], "logicalDpi": 96, "logicalBaseDpi": 96,
                                                     "dpr": 1}]}))
            env.update(QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=scale, LC_ALL=lang, LANG=lang,
                       BUGOS_THEMA="licht", BUGOS_GAMES_COMPAT=str(dataset), PYTHONDONTWRITEBYTECODE="1",
                       BUGOS_LETTERS=str(ROOT / "system_files/usr/share/fonts/bugos"))
            name = f"{lang[:2]} {scale}"
            try:
                p = subprocess.run([sys.executable, __file__, "--fit", scale, lang[:2]], env=env, capture_output=True,
                                   text=True, timeout=300, cwd=str(tmp))
                lines = p.stdout.splitlines()
            except subprocess.TimeoutExpired:
                lines, p = ["FIT hangs (more than 5 minutes)"], None
            problems = [r[4:] for r in lines if r.startswith("FIT ")]
            rows = next((int(r.split()[1]) for r in lines if r.startswith("ROWS ")), 0)
            done = "DONE" in lines
            if not done and p is not None:
                problems.append("crashed: " + " | ".join(p.stderr.strip().splitlines()[-4:]))
            results.append((name, problems, done, rows))
    return results


# ============================================================================ screenshots (own process) ===

def shots(folder: Path, theme: str) -> None:
    """Light or dark screenshots (English) of the search results with games and of a game page."""
    store = load_store("bugos_store_games_shots")
    import bugos_ui
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
    store.start = lambda *a: True
    w = store.Winkel(store.lees_catalogus(ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json"))
    w.resize(1280, 860)
    w.show()

    def wait(ms: int = 300) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()
        app.processEvents()

    wait()
    w.zoek.setText("elden ring")
    wait(500)
    w.scroll.verticalScrollBar().setValue(w.games_block.y() - 120)
    wait()
    w.grab().save(str(folder / f"store-games-search-{theme}.png"))
    w.show_game(w.game_rows[0].game)
    wait()
    w.pagina.details_button.click()
    wait()
    w.grab().save(str(folder / f"store-games-page-{theme}.png"))
    w.terug()
    w.zoek.setText("valorant")
    wait(500)
    w.show_game(w.game_rows[0].game)
    wait()
    w.grab().save(str(folder / f"store-games-page-epic-{theme}.png"))
    w.terug()
    w.zoek.setText("apex legends")
    wait(500)
    w.game_rows[0].steam_button.click()   # Get Steam: the queue starts
    wait(200)
    w.scroll.verticalScrollBar().setValue(w.games_block.y() - 120)
    wait()
    w.grab().save(str(folder / f"store-games-get-steam-{theme}.png"))
    # Wave 2: the Games page with its Mods group, the Mods tile on Explore, search "discord" and "r2modman".
    w.bezig_met = None
    w.zoek.setText("")
    wait()
    keys = {w.lijst.sleutel(i): i for i in range(w.lijst.count())}
    w.lijst.setCurrentRow(keys["aanbevolen"])
    wait()
    w.scroll.verticalScrollBar().setValue(w.soorten_blok.y() - 40)
    wait()
    w.grab().save(str(folder / f"store-explore-mods-tile-{theme}.png"))
    w.lijst.setCurrentRow(keys["gamen"])
    wait()
    w.scroll.verticalScrollBar().setValue(w.mods_heading.y() - 260)
    wait()
    w.grab().save(str(folder / f"store-games-mods-{theme}.png"))
    w.zoek.setText("discord")
    wait(500)
    w.grab().save(str(folder / f"store-search-discord-{theme}.png"))
    w.zoek.setText("")
    wait()
    w.toon_app("com.github.ebkr.r2modman")
    wait()
    w.grab().save(str(folder / f"store-search-r2modman-{theme}.png"))
    print("SHOTS", flush=True)
    os._exit(0)


if len(sys.argv) >= 4 and sys.argv[1] == "--fit":
    clean_env()
    fit(sys.argv[2], sys.argv[3])
if len(sys.argv) >= 4 and sys.argv[1] == "--shot":
    clean_env()
    shots(Path(sys.argv[2]), sys.argv[3])

# ================================================================================================ the test ===
clean_env()
TMP = Path(tempfile.mkdtemp(prefix="bugos-store-games-"))
DATASET = make_dataset(TMP)

if len(sys.argv) >= 3 and sys.argv[1] == "--shots":
    folder = Path(sys.argv[2]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    for theme, value in (("light", "licht"), ("dark", "donker")):
        tmp = Path(tempfile.mkdtemp(prefix=f"bugos-store-games-shot-{theme}-"))
        env = dict(os.environ)
        env.update(fake_env(tmp, steam=theme == "light"))
        env.update(LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", BUGOS_THEMA=value, BUGOS_GAMES_COMPAT=str(DATASET),
                   STORE_GAMES_SLOW="20", BUGOS_LETTERS=str(ROOT / "system_files/usr/share/fonts/bugos"))
        p = subprocess.run([sys.executable, __file__, "--shot", str(folder), theme], env=env, capture_output=True,
                           text=True, timeout=300)
        print(("OK    " if "SHOTS" in p.stdout else "FAIL  ") + f"screenshots ({theme}) in {folder}"
              + ("" if "SHOTS" in p.stdout else " " + p.stderr[-800:]))
    sys.exit(0)

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


ENV = fake_env(TMP, steam=True)
os.environ.update(ENV)
os.environ["LC_ALL"] = "en_US.UTF-8"   # the test reads the English texts
os.environ["BUGOS_GAMES_COMPAT"] = str(DATASET)
LOG = Path(ENV["STORE_GAMES_LOG"])
STATE = TMP / "installed.txt"

store = load_store("bugos_store_games_test")
import bugos_games_compat as gc  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
journal: list[str] = []
gc.journal = journal.append
CAT = store.lees_catalogus(ROOT / "system_files" / "usr" / "share" / "bugos" / "store.json")


def wait_for(condition, ms: int = 10000) -> bool:
    clock = QElapsedTimer()
    clock.start()
    while not condition() and clock.elapsed() < ms:
        app.processEvents()
    return bool(condition())


def log() -> list[str]:
    return [r for r in LOG.read_text().splitlines() if r.strip()]


def chips(row) -> list[str]:
    return [c.text() for c in row.chips]


w = store.Winkel(CAT)
w.resize(1180, 800)
w.show()
wait_for(lambda: False, 100)
check(w.zoek.placeholderText() == "Search apps and games", f"search field: '{w.zoek.placeholderText()}'")
check(not w.games_block.isVisible(), "Explore: no Games group without search text")

# ---------------------------------------------------------------- the Games group in search results
w.zoek.setText("elden ring")
wait_for(lambda: False, 100)
rows = w.game_rows
order = [w.raster_widget, w.games_block, w.meer_blok]
check(w.games_block.isVisible() and len(rows) == 3 and rows[0].game.name == "Elden Ring"
      and rows[1].game.name == "Elden Ring: Nightreign",
      f"search 'elden ring': a Games group, Elden Ring first ({[r.game.name for r in rows]})")
check(chips(rows[0]) == ["Proton: Works", "Anti-cheat: Supported"]
      and [c.soort for c in rows[0].chips] == ["goed", "goed"]
      and chips(rows[1]) == ["Proton: Works", "Anti-cheat: Works"],
      f"rows: the Proton and anti-cheat chips ({chips(rows[0])}, {chips(rows[1])})")
check(rows[0].titel.text() == "Elden Ring" and rows[0].steam_button.text() == "View in Steam"
      and rows[0].steam_button.isVisibleTo(w) and not rows[0].cancel_button.isVisibleTo(w),
      "rows: Steam installed: 'View in Steam'")
lay = w.scroll.widget().layout()
idx = [lay.indexOf(x) for x in order]
check(idx[0] < idx[1] < idx[2], f"the Games group sits after the Store's own apps and before Flathub ({idx})")
check(w.games_show_all.isVisibleTo(w) and w.games_show_all.text() == "Show all (4)",
      f"more than 3 games: 'Show all (N)' ({w.games_show_all.text()!r})")
w.games_show_all.click()
wait_for(lambda: False, 50)
check(len(w.game_rows) == 4 and not w.games_show_all.isVisibleTo(w) and w.focusWidget() is w.game_rows[3],
      f"Show all: every game, the focus on the first new row ({len(w.game_rows)})")
fan = next(r for r in w.game_rows if r.game.name == "Elden Ring Fan Edition")
trib = next(r for r in w.game_rows if r.game.name == "Elden Ring Tribute")
check(chips(fan) == ["Proton: Some issues"] and chips(trib) == [] and trib.uitleg.text() == "Not enough reports",
      f"rows: 10 reports at 50 % is 'Some issues'; 6 reports at 100 %: no chip, 'Not enough reports' "
      f"({chips(fan)}, {chips(trib)})")

# View in Steam.
rows[0].steam_button.click()
check(wait_for(lambda: "xdg-open steam://store/1245620" in log(), 5000),
      f"View in Steam: xdg-open steam://store/1245620 ({log()})")
# Valorant: no Steam id, no button, one row.
w.zoek.setText("valorant")
wait_for(lambda: False, 50)
check([r.game.name for r in w.game_rows] == ["Valorant"] and not w.game_rows[0].steam_button.isVisibleTo(w)
      and chips(w.game_rows[0]) == ["Anti-cheat: Blocked"] and w.game_rows[0].chips[0].soort == "fout",
      "Valorant (Epic only): one row, 'Anti-cheat: Blocked', no Steam button")
w.show_game(w.game_rows[0].game)
check(not w.pagina.proton.isVisibleTo(w) and w.pagina.anticheat_line_label.text()
      == "The developer blocks Linux. Online play does not work." and not w.pagina.steam_button.isVisibleTo(w),
      "Valorant's page: no Proton fact (not a Steam game), the anti-cheat line, no Steam button")
w.terug()
w.zoek.setText("el")
wait_for(lambda: False, 50)
check(not w.games_block.isVisible() and not w.game_rows, "a 2-letter search: no Games group")
w.zoek.setText("apex")
wait_for(lambda: False, 50)
check(chips(w.game_rows[0]) == ["Proton: Doesn't work", "Anti-cheat: Blocked"],
      f"Apex Legends: 'Proton: Doesn't work' and 'Anti-cheat: Blocked' ({chips(w.game_rows[0])})")

# ---------------------------------------------------------------- the game page
w.zoek.setText("elden ring")
wait_for(lambda: False, 50)
w.game_rows[0].geklikt.emit()
wait_for(lambda: False, 50)
page = w.pagina
check(isinstance(page, store.GamePage) and w.stapel.currentIndex() == 1 and page.name_label.text() == "Elden Ring"
      and [c.text() for c in page.chips] == ["Proton: Works", "Anti-cheat: Supported"],
      "a click on the row opens the game page with the same chips")
check(page.proton.text() == "Works · 812 reports" and page.anticheat.text() == "Easy Anti-Cheat · Supported"
      and page.anticheat_line_label.text() == "Easy Anti-Cheat is enabled for Linux by the developer.",
      f"page: Proton '{page.proton.text()}', Anti-cheat '{page.anticheat.text()}' and one line about it")
check(not page.details.isVisibleTo(w) and page.steam_button.text() == "View in Steam", "page: Details closed at first")
page.details_button.click()
check(page.details.isVisibleTo(w) and page.share.text() == "97 % say it runs · last 12 months"
      and page.sources.text() == "ProtonDB reports (ODbL) · Are We Anti-Cheat Yet (MIT)"
      and page.updated.text() == "14 Dec 2026"
      and [k.text() for k in page.links] == ["protondb.com", "areweanticheatyet.com"]
      and [k.toolTip() for k in page.links] == ["https://www.protondb.com/app/1245620",
                                                "https://areweanticheatyet.com/game/elden-ring"],
      f"Details: share and window, sources, date and the two links ({page.share.text()!r}, "
      f"{page.updated.text()!r})")
LOG.write_text("")
page.links[0].click()
check(wait_for(lambda: log() == ["xdg-open https://www.protondb.com/app/1245620"], 5000), f"link opens ({log()})")
w.terug()
check(w.stapel.currentIndex() == 0 and w.zoek.text() == "elden ring" and w.games_block.isVisible(),
      "Back: the same search results")
w.zoek.setText("tribute")
wait_for(lambda: False, 50)
w.show_game(w.game_rows[0].game)
check(w.pagina.proton.text() == "Not enough reports" and w.pagina.anticheat is None,
      "page of a game with too few reports: 'Not enough reports', no anti-cheat fact")
w.terug()
check(not [x for x in journal if "elden" in x.lower() or "tribute" in x.lower()],
      f"search text is never written to the journal ({journal})")

# ---------------------------------------------------------------- the Games page: a Mods group (mod-managers)
w.zoek.setText("")
wait_for(lambda: False, 50)
rows_by_key = {w.lijst.sleutel(i): i for i in range(w.lijst.count())}
w.lijst.setCurrentRow(rows_by_key["gamen"])
wait_for(lambda: False, 100)
MODS = [a["id"] for a in CAT["apps"] if "gamen" in a["cat"] and "mods" in a["cat"]]
heading = getattr(w, "mods_heading", None)


def grid_row(widget) -> int:
    i = w.raster.indexOf(widget)
    return w.raster.getItemPosition(i)[0] if i >= 0 else -1


main_cards = [k for k in w.kaarten if heading is None or grid_row(k) < grid_row(heading)]
mod_cards = [k for k in w.kaarten if heading is not None and grid_row(k) > grid_row(heading)]
check(heading is not None and heading.text() == "Mods" and heading.isVisibleTo(w)
      and w.raster.getItemPosition(w.raster.indexOf(heading))[1:] == (0, 1, w.kolommen)
      and [k.app["id"] for k in mod_cards] == MODS
      and {"io.github.limo_app.limo", "moe.nomm.Nomm", "com.github.ebkr.r2modman"} <= set(MODS),
      f"Games page: a 'Mods' heading over the full width, then Limo, NOMM, r2modman and the other mod managers "
      f"({[k.app['naam'] for k in mod_cards]})")
check(main_cards and "com.valvesoftware.Steam" in [k.app["id"] for k in main_cards]
      and not [k for k in main_cards if "mods" in k.app["cat"]] and len(main_cards) + len(mod_cards) == len(w.kaarten),
      f"Games page: the games and launchers above the heading, no mod manager twice ({len(main_cards)} + "
      f"{len(mod_cards)})")
w.lijst.setCurrentRow(rows_by_key["mods"])
wait_for(lambda: False, 100)
check(w.lijst.item(rows_by_key["mods"]).isHidden() and [k.app["id"] for k in w.kaarten] == MODS
      and w.kop.text() == "Mods" and "Mods" in [t.naam for t in w.soort_tegels],
      f"the Mods topic: a tile on Explore and its own page with every mod manager ({w.kop.text()!r})")
w.zoek.setText("discord")
wait_for(lambda: False, 100)
found = [k.app["id"] for k in w.kaarten]
check(found[:2] == ["com.discordapp.Discord", "dev.vencord.Vesktop"],
      f"search 'discord': Discord first, then Vesktop ({found})")
w.zoek.setText("")
w.close()

# ---------------------------------------------------------------- Steam not installed: Get Steam via the queue
STATE.write_text("org.example.Other\n")
LOG.write_text("")
w2 = store.Winkel(CAT)
w2.show()
w2.zoek.setText("elden ring")
wait_for(lambda: False, 50)
row = w2.game_rows[0]
check(row.steam_button.text() == "Get Steam" and row.steam_button.property("soort") == "hoofd",
      f"Steam not installed: 'Get Steam' ({row.steam_button.text()!r})")
w2.show_game(row.game)
row.steam_button.click()
check([i.app_id for i in w2.queue] == ["com.valvesoftware.Steam"] and w2.queue[0].kind == "install",
      f"Get Steam: Steam in the install queue ({[(i.app_id, i.state) for i in w2.queue]})")
check(row.steam_button.text().startswith("Installing") and not row.steam_button.isEnabled()
      and w2.pagina.steam_button.text().startswith("Installing") and w2.pagina.cancel_button.isVisibleTo(w2),
      f"while Steam installs: 'Installing…' on the row and the page, with Cancel ({row.steam_button.text()!r})")
row.steam_button.click()
w2.steam_action(row.game)
check(len(w2.queue) == 1, "Get Steam twice: Steam is queued once")
check(wait_for(lambda: not w2.queue_busy(), 15000) and wait_for(lambda: row.steam_button.text() == "View in Steam", 3000),
      f"after the install: 'View in Steam' ({row.steam_button.text()!r}, {log()})")
check(log() == ["flatpak install com.valvesoftware.Steam"] and w2.pagina.steam_button.text() == "View in Steam",
      f"one flatpak install of Steam, the page follows ({log()})")
w2.close()

# ---------------------------------------------------------------- no dataset: no group, no message
gc.forget()
journal.clear()
os.environ["BUGOS_GAMES_COMPAT"] = str(TMP / "missing.json.gz")
w3 = store.Winkel(CAT)
w3.show()
w3.zoek.setText("steam")
wait_for(lambda: False, 50)
check(not w3.games_block.isVisible() and not w3.game_rows and w3.kaarten
      and any(k.app["id"] == "com.valvesoftware.Steam" for k in w3.kaarten) and not w3.melding.tekst.text(),
      "no dataset: no Games group and no message; the Store's own apps are still found")
check(journal == ["games-compat: not loaded (file missing)"], f"no dataset: one journal line ({journal})")
w3.zoek.setText("elden ring")
wait_for(lambda: False, 50)
check(journal == ["games-compat: not loaded (file missing)"], "no dataset: still one journal line per run")
w3.close()

# ---------------------------------------------------------------- T-FIT
for name, problems, done, n in fit_rounds(DATASET):
    check(done and n == 3 and not problems,
          f"T-FIT {name}: search results and game page fit on 1280x800 ({n} rows): "
          + ("; ".join(problems[:6]) if problems else "nothing scrolls sideways, nothing cut off"))

print()
print("All good." if failures == 0 else f"{failures} check(s) failed.")
sys.exit(1 if failures else 0)
