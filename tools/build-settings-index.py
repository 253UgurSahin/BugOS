#!/usr/bin/env python3
"""Build the index of every setting for the Settings search (and the Start menu search).

Usage:  python3 tools/build-settings-index.py            -> writes system_files/usr/share/bugos/settings-index.json
        python3 tools/build-settings-index.py --check    -> exits 1 when that file is stale (tools/test_settings_search.py)
        python3 tools/build-settings-index.py --print    -> prints the index instead of writing it

How it works: it opens BugOS Settings offscreen in sample mode (BUGOS_INSTELLINGEN_VOORBEELD=1), opens every page and
walks its widgets in the order you see them: every row (Rij) with its title and description, and every section heading.
While it does, t("Nederlands", "English") is replaced by a stand-in that remembers which Dutch text belongs to which
English text. That gives each entry both languages, and it is also the filter for sample and dynamic content: a
device name, a network name, a number or a part of the sample computer never went through t(), so it is not in the
index. Rows that only say how something is going (a sentence that ends with a full stop or with '...') are left out,
as are the KDE modules of the Advanced page (the search reads those from the computer itself).

Each entry: the page key, an anchor (the English title as 'zero-rpm', unique on its page), 'row' or 'section', the
title and description in Dutch and English, the section it is under, and extra keywords from the page's
`setting_keywords` ({anchor: words}). Opening an entry: bugos-settings <page> --setting <anchor>.

Run it again after changing a page (the test says so when you forget). After merging work that touches pages, one
command regenerates it: python3 tools/build-settings-index.py
"""

from __future__ import annotations

import difflib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
TARGET = ROOT / "system_files" / "usr" / "share" / "bugos" / "settings-index.json"

# Pages that are not indexed: Start is the search itself; Advanced lists KDE modules (searched on their own).
SKIP_PAGES = {"start", "geavanceerd"}
# Rows that only report a state or a problem, not a setting (English titles).
SKIP_TITLES = {
    "Your screens could not be read",
    "No graphics card found",
    "No recent changes",
    "Nothing found",
    "All good",
    "Not ready for anti-cheat yet",
    "No packages changed",
    "1 document is waiting",
    "No headset found",
    "No battery use in this period",
    "No controllers connected",
}
# Sections that list what this computer has right now (rules, listening apps, problems found): their heading is a
# setting, the rows under it are not. (page, English heading)
DYNAMIC_SECTIONS = {
    ("firewall", "Network connections"),
    ("firewall", "Allowed incoming"),
    ("firewall", "Apps listening for connections"),
    ("troubleshoot", "Problems"),
    ("battery-usage", "Estimated use per app"),
    ("lighting", "Devices"),
    ("spelen", "Recent games"),
}
# Buttons that only make sense next to what they act on: not a search result of their own.
GENERIC_BUTTONS = {"Details", "Apply", "Reset", "Copy details", "Search again", "Try again", "Cancel", "OK", "Close"}
# Pages (or a section or a row of one) whose row descriptions are a state ('Connected', 'Muted', 'Present.'), not a
# description of the setting.
STATE_DESCRIPTIONS = {"troubleshoot", "updatedetails", "firewall", ("spelen", "Ready for anti-cheat?"),
                      ("energie", "Screen off and sleep"), ("windows-apps", "Windows virtual machine")}
# Headings: the small heading above a card, and the title inside a card (Appearance > Theme, Power > Balanced).
HEADING_ROLES = ("sectie", "kop3")
# Sample data and backends: a text that only came from t() in one of these is content, not a setting.
CONTENT_MODULES = ("bugos_config",)
MARK = "\u2063"   # INVISIBLE SEPARATOR: t() returns 'English<MARK>n<MARK>' while the index is built


def _settle(app, rounds: int = 8) -> None:
    from PySide6.QtCore import QThreadPool
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


def _ordered_children(widget):
    """The child widgets of a widget in the order its layout shows them, then any others."""
    from PySide6.QtWidgets import QWidget
    seen: list = []

    def from_layout(lay) -> None:
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if item.widget() is not None:
                seen.append(item.widget())
            elif item.layout() is not None:
                from_layout(item.layout())

    if widget.layout() is not None:
        from_layout(widget.layout())
    ids = {id(w) for w in seen}
    for c in widget.children():
        if isinstance(c, QWidget) and id(c) not in ids:
            seen.append(c)
    return seen


class Recorder:
    """Stands in for t() while the index is built. Every text comes back in English with an invisible number after it
    ('Zero RPM<MARK>12<MARK>'), the same number for the same Dutch and English text from the same kind of caller. A
    widget's text then says exactly which t() it came from, and whether it is one whole static text (not glued
    together, not formatted, not an f-string) from the page code rather than from the sample data."""

    def __init__(self, english, literals: set[str]):
        self.english = english
        self.literals = literals
        self.texts: list[tuple[str, str, bool]] = []   # (nl, en, from content)
        self.numbers: dict[tuple[str, str, bool], int] = {}

    def __call__(self, nl: str, en: str) -> str:
        import sys as _sys
        caller = Path(_sys._getframe(1).f_code.co_filename).name
        key = (str(nl), str(en), caller.startswith(CONTENT_MODULES))
        n = self.numbers.get(key)
        if n is None:
            n = self.numbers[key] = len(self.texts)
            self.texts.append(key)
        return f"{self.english(nl, en)}{MARK}{n}{MARK}"

    def pair(self, shown: str) -> dict | None:
        """{'nl', 'en'} when a widget shows exactly one static text of the page code, else None."""
        m = re.fullmatch(f"(.*){MARK}(\\d+){MARK}", shown or "", re.S)
        if not m or MARK in m.group(1):
            return None
        nl, en, content = self.texts[int(m.group(2))]
        if content or m.group(1) != en or en not in self.literals or not en.strip():
            return None
        return {"en": en, "nl": nl}


def literal_texts() -> set[str]:
    """Every text that is written out in the Python code of BugOS. A text that t() returns but that is not in it was
    made at runtime (an f-string with a name or a number in it): content, not a setting."""
    import ast
    out: set[str] = set()
    for path in (ROOT / "system_files" / "usr").rglob("*"):
        if not path.is_file() or not (path.suffix == ".py" or path.read_bytes()[:40].startswith(b"#!/usr/bin/python3")):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        out |= {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return out


def crawl_page(key: str, page, rec: Recorder, rij_class) -> list[dict]:
    """The rows and section headings of one built page, in the order you see them."""
    from bugos_ui import Knop as knop_class
    from PySide6.QtWidgets import QLabel
    out: list[dict] = []
    state: dict = {"section": None, "card": False}

    def walk(w) -> None:
        if isinstance(w, rij_class):
            title = rec.pair(w.titel.text())
            section_en = (state["section"] or {}).get("en", "")
            if title is None or title["en"] in SKIP_TITLES or title["en"].endswith((".", "…", "...")) \
                    or (key, section_en) in DYNAMIC_SECTIONS:
                return
            state_only = bool(STATE_DESCRIPTIONS & {key, (key, section_en), (key, title["en"])})
            line = w.uitleg.text()
            what, _, keys = line.partition(" · ")   # 'What it does · Windows key + R': without the keys, you can change those
            desc = None if state_only else rec.pair(what if keys.startswith("Windows key") else line)
            out.append({"kind": "row", "title": title, "description": desc, "section": state["section"]})
            return
        if isinstance(w, QLabel) and w.property("rol") in HEADING_ROLES:
            heading = rec.pair(w.text())
            if heading is None and w.property("rol") != "sectie":
                return   # a number or a name in big letters, not a heading
            state["section"] = heading
            state["card"] = w.property("rol") != "sectie"
            if heading is not None:
                out.append({"kind": "section", "title": state["section"], "description": None, "section": None})
            return
        if w is getattr(page, "melding", None):
            return
        if isinstance(w, knop_class):
            # A button of its own on the page (Restore defaults, Pair a new device), not a choice in a row.
            action = rec.pair(w.text())
            if action is not None and action["en"] not in GENERIC_BUTTONS and not action["en"].endswith(("…", "...")):
                out.append({"kind": "action", "title": action, "description": None, "section": None})
            return
        before = dict(state)
        for c in _ordered_children(w):
            walk(c)
        if state["card"]:   # a title inside a card is the heading of that card only
            state.update(before)

    walk(page.widget())
    return out


def build() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="bugos-settings-index-"))
    try:
        os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", LANGUAGE="",
                          HOME=str(tmp), XDG_CONFIG_HOME=str(tmp / "config"), BUGOS_SYS=str(tmp / "sys"),
                          QT_QPA_PLATFORM="offscreen", BUGOS_MEERDERE="1",
                          # The repository's list, not the one of the computer this runs on (CI has none).
                          BUGOS_PRIVACY_CONNECTIONS=str(ROOT / "system_files/usr/share/bugos/privacy/connections.json"),
                          BUGOS_ACHTERGRONDEN=str(ROOT / "system_files/usr/share/wallpapers/bugos/contents"))
        sys.path.insert(0, str(PY))
        sys.dont_write_bytecode = True
        import bugos_base
        rec = Recorder(bugos_base.t, literal_texts())
        bugos_base.t = rec   # before anything else imports t from it
        loader = importlib.machinery.SourceFileLoader("bugos_settings_app",
                                                      str(ROOT / "system_files/usr/bin/bugos-settings"))
        spec = importlib.util.spec_from_loader("bugos_settings_app", loader)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["bugos_settings_app"] = mod
        loader.exec_module(mod)
        from bugos_settings_search import slug
        from bugos_ui import Rij
        app = mod.maak_app("bugos-settings", "bugos-settings", ["build-settings-index"])
        window = mod.Instellingen("start")
        window.resize(1120, 1000)
        window.show()
        _settle(app)
        settings: list[dict] = []
        pages: dict[str, dict] = {}
        for klasse in mod.PAGINAS:
            key = klasse.sleutel
            if key in SKIP_PAGES:
                continue
            # With the search words of the page: Start finds the pages with the same words (bugos-start-data).
            pages[key] = {"title": {"en": klasse.titel_en, "nl": klasse.titel_nl},
                          "keywords": " ".join(klasse.zoekwoorden.split())}
            window.ga_naar(key)
            _settle(app)
            page = window.paginas[key]
            extra = getattr(klasse, "setting_keywords", {}) or {}
            used: dict[str, dict] = {}
            for e in crawl_page(key, page, rec, Rij):
                anchor = slug(e["title"]["en"]) or "setting"
                if e["kind"] == "section":
                    anchor = f"section-{anchor}"
                if anchor in used:   # the same title twice on a page: one entry (the first with a description)
                    if used[anchor]["description"] is None and e["description"] is not None:
                        used[anchor]["description"] = e["description"]
                    continue
                entry = {"page": key, "anchor": anchor, **e}
                if extra.get(anchor):
                    entry["keywords"] = " ".join(extra[anchor].split())
                used[anchor] = entry
                settings.append(entry)
            missing = set(extra) - set(used)
            if missing:
                raise SystemExit(f"{klasse.__name__}.setting_keywords: no setting {sorted(missing)} on page '{key}'")
        window.close()
        for e in settings:
            for k in ("description", "section"):
                if e[k] is None:
                    del e[k]
        return {"about": "Generated by tools/build-settings-index.py: every setting of BugOS Settings, for search.",
                "pages": pages, "settings": settings}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def render(index: dict) -> str:
    return json.dumps(index, ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    text = render(build())
    if "--print" in sys.argv:
        sys.stdout.write(text)
        return 0
    if "--check" in sys.argv:
        old = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if old != text:
            print(f"{TARGET.relative_to(ROOT)} is stale: run python3 tools/build-settings-index.py", file=sys.stderr)
            # What differs, so a failure on another machine (CI) can be read from its log.
            diff = difflib.unified_diff(old.splitlines(), text.splitlines(), "in the repository", "built now", n=2,
                                        lineterm="")
            print("\n".join(list(diff)[:80]), file=sys.stderr)
            return 1
        print(f"{TARGET.relative_to(ROOT)} is up to date")
        return 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)} ({len(json.loads(text)['settings'])} settings)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
