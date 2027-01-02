"""Settings search: find a page, a single setting on a page, or a KDE module, and jump to it.

Like the search in Windows 11 and macOS System Settings, the search field in the title bar of Settings finds:
  * pages (title, one-line description and the page's own `zoekwoorden`);
  * individual settings: every row (Rij) and section heading of every page, from a generated index
    (/usr/share/bugos/settings-index.json, made by tools/build-settings-index.py; tools/test_settings_search.py fails
    when it is stale). Opening one opens its page, opens a collapsed expander around it, scrolls it into view and
    flashes it briefly in the accent colour;
  * every KDE settings module (bugos_kde_modules), by name, description and KDE's own keywords. A module that BugOS
    has its own page for finds that page instead, so nothing shows twice.

Why an index and not a crawl at runtime: most pages are built only when you first open them (Blad, uitgesteld) and
several ask the computer for something when they are built (nmcli, pactl, sysfs). Building all of them just to search
would cost seconds and run that I/O; reading the index costs a few milliseconds. Each entry has both the Dutch and the
English text, so both languages are found whatever the language of the computer.

The matching part has no widgets, so the tests can use it on its own; the jump (scroll, expander, flash) is at the end.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import t, zoeksleutel

INDEX_FILE = Path(__file__).resolve().parents[3] / "share" / "bugos" / "settings-index.json"
MAX_RESULTS = 20
KIND_ORDER = {"page": 0, "setting": 1, "module": 2}


def index_path() -> Path:
    return Path(os.environ.get("BUGOS_SETTINGS_INDEX") or INDEX_FILE)


def slug(text: str) -> str:
    """'Zero RPM' -> 'zero-rpm': the anchor of a setting (from its English title)."""
    return re.sub(r"[^a-z0-9]+", "-", zoeksleutel(text)).strip("-")


_CACHE: dict[str, list[dict]] = {}


def load_index(path: Path | None = None) -> list[dict]:
    """The settings of the generated index (see tools/build-settings-index.py), [] when it is missing or broken."""
    p = Path(path) if path is not None else index_path()
    key = str(p)
    if key not in _CACHE:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            entries = data.get("settings") if isinstance(data, dict) else None
            _CACHE[key] = [e for e in entries or [] if isinstance(e, dict) and e.get("page") and e.get("anchor")
                           and isinstance(e.get("title"), dict)]
        except (OSError, ValueError, AttributeError):
            _CACHE[key] = []
    return _CACHE[key]


def find_entry(page: str, anchor: str, entries: list[dict] | None = None) -> dict | None:
    return next((e for e in (load_index() if entries is None else entries)
                 if e["page"] == page and e["anchor"] == anchor), None)


def text_of(pair: dict | None) -> str:
    """{'nl': ..., 'en': ...} in the language of the computer (through t(), so community translations count too)."""
    if not pair:
        return ""
    return t(pair.get("nl") or pair.get("en", ""), pair.get("en", ""))


def languages(pair: dict | None) -> list[str]:
    """Dutch, English and the language of the computer, without doubles."""
    if not pair:
        return []
    return [x for x in dict.fromkeys((pair.get("nl", ""), pair.get("en", ""), text_of(pair))) if x]


def keys(*texts: str) -> str:
    return zoeksleutel(" ".join(x for x in texts if x))


# ------------------------------------------------------------------------------------------- matching ---

@dataclass
class Candidate:
    kind: str                 # 'page', 'setting' or 'module'
    page: str = ""            # the BugOS page key ('' for a KDE module that opens on its own)
    anchor: str = ""          # the setting on that page ('' for a page)
    title: str = ""           # shown, in the language of the computer
    location: str = ""        # shown under the title: 'Apps and gaming > Graphics card · Performance tuning'
    icon: object = ""         # a line icon name or a QIcon
    titles: list[str] = field(default_factory=list)   # the title in every language (zoeksleutel)
    own: str = ""             # title, description and keywords (zoeksleutel)
    context: str = ""         # the page and section it is on (zoeksleutel)
    module: str = ""          # the KDE module id
    group: str = ""           # the KDE module's group (bugos_kde_modules.GROUPS)
    order: int = 0
    score: int = 99


@dataclass
class PageInfo:
    """What the search knows about a page of Settings (made by bugos-settings from its page classes)."""
    key: str
    title: dict               # {'nl': ..., 'en': ...}
    description: dict
    keywords: str = ""        # the page's zoekwoorden (and the keywords of the KDE modules it covers)
    icon: str = ""
    trail: str = ""           # 'Apps and gaming > Graphics card' in the language of the computer
    trail_keys: str = ""      # the section and page names in every language (zoeksleutel)


def _word_starts(words: list[str], text: str) -> bool:
    parts = re.split(r"[^\w]+", text)
    return all(any(p.startswith(w) for p in parts) for w in words)


def score(words: list[str], c: Candidate) -> int | None:
    """How well a candidate matches (lower is better), or None. Every word must be found, and at least one in the
    candidate's own text (a word that only matches the page a setting is on does not make that setting a hit).
      0 a title starts with what you typed, 1 every word starts a word of a title, 2 every word is in a title,
      3 every word is in the title, description or keywords, 4 only with the page and section it is on."""
    if not words or not any(w in c.own for w in words) or not all(w in c.own or w in c.context for w in words):
        return None
    q = " ".join(words)
    if any(ti.startswith(q) for ti in c.titles):
        return 0
    if any(_word_starts(words, ti) for ti in c.titles):
        return 1
    if any(all(w in ti for w in words) for ti in c.titles):
        return 2
    return 3 if all(w in c.own for w in words) else 4


def rank(query: str, candidates: list[Candidate], limit: int = MAX_RESULTS) -> list[Candidate]:
    """The best candidates first, at most 'limit'. A page that matches comes right before its own settings."""
    words = zoeksleutel(query).split()
    hits: list[Candidate] = []
    for c in candidates:
        s = score(words, c)
        if s is not None:
            c.score = s
            hits.append(c)
    best: dict[str, int] = {}
    for c in hits:
        if c.kind == "setting":
            best[c.page] = min(best.get(c.page, 99), c.score)
    for c in hits:
        if c.kind == "page":
            c.score = min(c.score, best.get(c.page, 99))
    hits.sort(key=lambda c: (c.score, KIND_ORDER.get(c.kind, 3), c.order))
    out: list[Candidate] = []
    done: set[int] = set()
    for c in hits:
        if id(c) in done:
            continue
        if c.kind == "setting":
            page = next((p for p in hits if p.kind == "page" and p.page == c.page and id(p) not in done), None)
            if page is not None:
                out.append(page)
                done.add(id(page))
        out.append(c)
        done.add(id(c))
    return out[:limit]


# The settings of Windows apps that are only there on a computer that can run a virtual machine (anchors of
# settings-index.json). Search leaves them out elsewhere (Settings and Start; tools/test_settings_search.py).
WINDOWS_VM_ANCHORS = frozenset({
    "section-virtual-machine", "windows-virtual-machine", "memory", "processors", "disk", "share-home-folder",
    "windows-desktop", "section-apps-in-the-virtual-machine", "find-apps", "add-app", "remove-virtual-machine",
})


def without_virtual_machine(entries: list[dict]) -> list[dict]:
    """The index without the virtual machine settings of Windows apps."""
    return [e for e in entries if not (e["page"] == "windows-apps" and e["anchor"] in WINDOWS_VM_ANCHORS)]


def candidates(pages: list[PageInfo], entries: list[dict], modules=(), advanced: str = "") -> list[Candidate]:
    """Everything the search can find: the pages, the settings of the index on those pages, and the KDE modules
    (bugos_kde_modules.KdeModule). A module that a BugOS page covers adds its words to that page instead of showing
    on its own. 'advanced': the name of the Advanced page, for the line under a module ('Advanced · Appearance')."""
    from bugos_kde_modules import group_name   # noqa: PLC0415 (no Qt; only needed here)
    by_key = {p.key: p for p in pages}
    covered: dict[str, list[str]] = {}
    for m in modules:
        if m.page in by_key:
            covered.setdefault(m.page, []).append(getattr(m, "search", "") or keys(m.name, m.comment, m.keywords))
    out: list[Candidate] = []
    for i, p in enumerate(pages):
        out.append(Candidate(
            "page", p.key, "", text_of(p.title), text_of(p.description), p.icon,
            titles=[zoeksleutel(x) for x in languages(p.title)],
            own=keys(*languages(p.title), *languages(p.description), p.keywords, *covered.get(p.key, [])),
            order=i))
    for i, e in enumerate(entries):
        p = by_key.get(e["page"])
        if p is None:
            continue
        section = text_of(e.get("section"))
        out.append(Candidate(
            "setting", p.key, e["anchor"], text_of(e["title"]),
            f"{p.trail} · {section}" if section and zoeksleutel(section) != zoeksleutel(text_of(p.title)) else p.trail,
            p.icon,
            titles=[zoeksleutel(x) for x in languages(e["title"])],
            own=keys(*languages(e["title"]), *languages(e.get("description")), e.get("keywords", "")),
            context=keys(*languages(e.get("section")), p.trail_keys),
            order=1000 + i))
    for i, m in enumerate(modules):
        if m.page in by_key:
            continue
        names = getattr(m, "names", "") or m.name
        out.append(Candidate(
            "module", "", "", m.name, f"{advanced} · {group_name(m.group)}" if advanced else group_name(m.group),
            m.icon, titles=[zoeksleutel(x) for x in names.split("\n") if x],
            own=getattr(m, "search", "") or keys(m.name, m.comment, m.keywords, m.id),
            module=m.id, group=m.group, order=5000 + i))
    return out


# ---------------------------------------------------------------------------------------------- the jump ---
# Widgets from here on (imported late, so the matching above stays usable without Qt).

def row_title(row) -> str:
    return row.titel.text() if getattr(row, "titel", None) is not None else ""


def find_widget(page, entry: dict):
    """The row or section heading of an index entry on a built page, or None. Found by its title in the language of
    the computer (the index has every language); of several with that title, the one you can see."""
    from bugos_ui import Knop, Rij   # noqa: PLC0415
    from PySide6.QtWidgets import QLabel   # noqa: PLC0415
    wanted = {zoeksleutel(x) for x in languages(entry.get("title"))}
    if entry.get("kind") == "section":
        found = [w for w in page.findChildren(QLabel) if w.property("rol") in ("sectie", "kop3")
                 and zoeksleutel(w.text()) in wanted]
    elif entry.get("kind") == "action":
        found = [w for w in page.findChildren(Knop) if zoeksleutel(w.text()) in wanted]
    else:
        found = [w for w in page.findChildren(Rij) if zoeksleutel(row_title(w)) in wanted]
    if not found:
        return None
    return next((w for w in found if w.isVisibleTo(page)), found[0])


def reveal(page, widget) -> bool:
    """Make a hidden row visible when it sits behind a collapsed expander (a row with the property 'uitklapbaar',
    like Graphics card > Advanced): open that expander. True when the widget can be seen on the page now."""
    if widget.isVisibleTo(page):
        return True
    parent = widget.parentWidget()
    lay = parent.layout() if parent is not None else None
    if lay is None:
        return False
    expander = None
    for i in range(lay.count()):
        w = lay.itemAt(i).widget()
        if w is widget:
            break
        if w is not None and w.property("uitklapbaar") and not w.isHidden():
            expander = w
    if expander is not None and not expander.property("uitgeklapt"):
        expander.geklikt.emit()
    return widget.isVisibleTo(page)


class Flash:
    """A short accent flash around a row, like Windows does after a search: a rounded accent outline with a soft fill
    that fades out. A child widget on top of the row that lets the mouse through."""

    DURATION = 1800   # ms

    def __init__(self, target):
        from bugos_ui import K, animatie_factor   # noqa: PLC0415
        from PySide6.QtCore import QEasingCurve, Qt, QVariantAnimation   # noqa: PLC0415
        from PySide6.QtGui import QColor, QPainter, QPen   # noqa: PLC0415
        from PySide6.QtWidgets import QWidget   # noqa: PLC0415

        accent = QColor(K["accent"])

        class Overlay(QWidget):
            def __init__(self, parent):
                super().__init__(parent)
                self.setObjectName("searchHighlight")
                self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self.strength = 1.0

            def paintEvent(self, _e):  # noqa: N802
                p = QPainter(self)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                fill = QColor(accent)
                fill.setAlphaF(0.12 * self.strength)
                line = QColor(accent)
                line.setAlphaF(self.strength)
                p.setPen(QPen(line, 2))
                p.setBrush(fill)
                p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
                p.end()

        self.target = target
        self.overlay = Overlay(target)
        self.overlay.setGeometry(target.rect())
        self.overlay.show()
        self.overlay.raise_()
        self.animation = QVariantAnimation(self.overlay)
        self.animation.setStartValue(1.0)
        self.animation.setEndValue(0.0)
        self.animation.setEasingCurve(QEasingCurve.Type.InQuad)
        self.animation.setDuration(max(1, int(self.DURATION * max(animatie_factor(), 0.5))))
        self.animation.valueChanged.connect(self._step)
        self.animation.finished.connect(self.stop)
        self.animation.start()

    def _step(self, value) -> None:
        self.overlay.strength = float(value)
        self.overlay.setGeometry(self.target.rect())
        self.overlay.update()

    def active(self) -> bool:
        try:
            return self.overlay.isVisible()
        except RuntimeError:   # the row is gone
            return False

    def stop(self) -> None:
        try:
            self.animation.stop()
            self.overlay.hide()
            self.overlay.deleteLater()
        except RuntimeError:
            pass


def scroll_to(page, widget) -> int:
    """Scroll the page so the widget is in view: left alone when it already is, else a quarter from the top (like
    Windows). Returns the scroll position."""
    from PySide6.QtCore import QEvent, QPoint   # noqa: PLC0415
    from PySide6.QtWidgets import QApplication   # noqa: PLC0415
    QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
    inner = page.widget()
    bar = page.verticalScrollBar()
    y = widget.mapTo(inner, QPoint(0, 0)).y()
    view = page.viewport().height()
    margin = 24
    if bar.value() + margin <= y and y + widget.height() <= bar.value() + view - margin:
        return bar.value()
    bar.setValue(max(bar.minimum(), min(bar.maximum(), y - view // 4)))
    return bar.value()


def focus_on(widget) -> None:
    """Keyboard focus on the setting itself (its switch or choice), so Space or the arrows change it right away."""
    from PySide6.QtCore import Qt   # noqa: PLC0415
    target = getattr(widget, "rechts", None)
    if target is not None and target.isVisible() and target.focusPolicy() & Qt.FocusPolicy.TabFocus:
        target.setFocus(Qt.FocusReason.OtherFocusReason)
    elif widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
        widget.setFocus(Qt.FocusReason.OtherFocusReason)


class Jump:
    """Open a setting on its page: wait until the page has built (and loaded what it shows), open a collapsed
    expander, scroll the setting into view and flash it. Data that arrives a moment later can move rows: while you
    do not scroll yourself, the setting is kept in view for a moment longer."""

    TICK = 60        # ms
    TRIES = 50       # 3 s: a page that loads in the background (Mouse: the gaming mouse rows)
    HIDDEN = 16      # 1 s: there, but hidden (this computer does not have it), also after opening its expander
    WAIT = 500       # 30 s: the page is still reading what this computer has
    FOLLOW = 10      # ticks after it is found

    def __init__(self, window, page_key: str, entry: dict):
        from PySide6.QtCore import QTimer   # noqa: PLC0415
        self.window, self.page_key, self.entry = window, page_key, entry
        self.widget = None
        self.flash: Flash | None = None
        self.tries = 0
        self.hidden = 0
        self.waited = 0
        self.follow = 0
        self.position: int | None = None
        self.timer = QTimer(window)
        self.timer.setInterval(self.TICK)
        self.timer.timeout.connect(self.step)
        self.timer.start()
        self.step()

    def stop(self) -> None:
        self.timer.stop()

    def step(self) -> None:
        import shiboken6   # noqa: PLC0415
        from bugos_settings_onderdelen import still_reading   # noqa: PLC0415
        page = self.window.paginas.get(self.page_key)
        if page is None or self.window.huidige() != self.page_key:
            self.stop()   # you went somewhere else
            return
        if self.widget is not None:
            if not shiboken6.isValid(self.widget) or self.follow <= 0 \
                    or page.verticalScrollBar().value() != self.position:
                self.stop()   # done, gone, or you scrolled yourself
                return
            self.follow -= 1
            self.position = scroll_to(page, self.widget)
            return
        widget = find_widget(page, self.entry)
        if widget is None or not reveal(page, widget):
            if still_reading(page):   # its answer can bring the setting: nobody can say yet that it is not here (B423)
                self.waited += 1
                if self.waited >= self.WAIT:
                    self.stop()
                return
            self.tries += 1
            self.hidden += widget is not None
            if self.tries >= self.TRIES or self.hidden >= self.HIDDEN:
                self.stop()
                self.unavailable(page)
            return
        self.widget = widget
        self.position = scroll_to(page, widget)
        self.follow = self.FOLLOW
        self.flash = Flash(widget)
        focus_on(widget)

    def unavailable(self, page) -> None:
        """The setting is not on this computer (no fan control on this card, no gaming mouse): say so, briefly."""
        melding = getattr(page, "melding", None)
        if melding is not None:
            melding.toon(t("{name} is niet beschikbaar op deze computer.",
                           "{name} isn't available on this computer.").format(name=text_of(self.entry["title"])),
                         "info", seconden=5)
