"""Files: finding something back in a full folder.

  - the filter buttons above the files (Archives, Programs, Documents, ...): one click and only the zips are left. They are there
    when a folder has enough files of more than one kind, and in Downloads always;
  - how a folder is sorted, kept for that folder. Downloads starts with the newest on top, like in Windows: what you just
    downloaded is what you are looking for.

A part of the window (Bestanden in bugos_files_venster.py inherits Finding); the Sorteerder in bugos_files_tegels does the work.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path

from bugos_file_kinds import GROUPS, kind_of
from bugos_files_plekken import thuis, xdg_map
from bugos_ui import RING_PILL, K, px, ring_around, schaal_css, t
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSizePolicy, QWidget

ENOUGH = 12        # files in a folder before the filter buttons are of use (Downloads: always)
KEPT = 300         # folders whose sorting is remembered, the oldest go first
SORT_KEYS = ("naam", "datum", "grootte", "soort")


# ================================================================ sorting per folder ===

def downloads() -> Path:
    return xdg_map("DOWNLOAD", "Downloads")


def _sort_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or thuis() / ".config") / "bugos" / "files-sort.json"


def _read_sorts() -> dict[str, list]:
    try:
        data = json.loads(_sort_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, list) and len(v) in (2, 3) and v[0] in SORT_KEYS} if isinstance(data, dict) else {}


def sort_of(folder: Path) -> tuple[str, bool]:
    """How this folder is sorted: (key of the Sorteerder, turned around)."""
    kept = _read_sorts().get(str(folder))
    if kept:
        return kept[0], bool(kept[1])
    return ("datum" if folder == downloads() else "naam"), False


def groups_of(folder: Path) -> bool:
    """Does this folder have groups (Today, Yesterday, ...) when it is sorted on date? Downloads: yes, until you switch them off."""
    kept = _read_sorts().get(str(folder)) or []
    return bool(kept[2]) if len(kept) == 3 else folder == downloads()


def keep_sort(folder: Path, key: str, reverse: bool, groups: bool | None = None) -> None:
    """groups: None leaves that as it is."""
    sorts = _read_sorts()
    before = sorts.pop(str(folder), [])
    sorts[str(folder)] = [key, reverse, *(before[2:] if groups is None else [groups])]
    path = _sort_file()
    try:   # (written next to it first, then swapped in: never half a file)
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_name(path.name + ".new")
        new.write_text(json.dumps(dict(list(sorts.items())[-KEPT:])) + "\n", encoding="utf-8")
        new.replace(path)
    except OSError:
        pass   # not kept: the next window sorts it as always


# ================================================================ the filter buttons ===

def style() -> str:
    return schaal_css(f"""
QPushButton#kind {{ background: transparent; border: 1px solid {K['rand_sterk']}; border-radius: 13px; padding: 0 12px;
    color: {K['tekst']}; font-size: 12.5px; font-weight: 500; }}
QPushButton#kind:hover {{ background: {K['knop']}; }}
QPushButton#kind:checked {{ background: {K['tekst']}; border-color: {K['tekst']}; color: {K['achter']}; font-weight: 600; }}
""")


class KindBar(QWidget):
    """All, Archives 3, Programs 2, ...: a click shows only those files. chosen(group), "" for all."""

    chosen = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setAccessibleName(t("Filter op soort", "Filter by type"))
        self.group = ""
        self._counts: dict[str, int] = {}
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(4, 0, 4, 2)
        self._lay.setSpacing(px(6))
        self._buttons = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for group, words in (("", (t("Alles", "All"),)), *GROUPS.items()):
            b = QPushButton(words[0] if not group else t(*words))
            b.setObjectName("kind")
            b.setCheckable(True)
            ring_around(b, RING_PILL)
            b.setChecked(not group)
            b.setFixedHeight(px(26))
            b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _on=False, g=group: self._click(g))
            self._buttons.addButton(b)
            self._lay.addWidget(b)
            self.buttons[group] = b
        self._lay.addStretch(1)
        self.setStyleSheet(style())
        self.hide()

    def _click(self, group: str) -> None:
        # A second click on the chosen one: all files again.
        self.choose("" if group == self.group else group)

    def choose(self, group: str) -> None:
        self.buttons[group].setChecked(True)
        if group != self.group:
            self.group = group
            self.chosen.emit(group)

    def show_counts(self, counts: dict[str, int], always: bool) -> None:
        """counts: how many files of each group there are here."""
        if self.group and not counts.get(self.group):
            self.choose("")   # the last one is gone
        if counts != self._counts:
            self._counts = counts
            for group, words in GROUPS.items():
                n, b = counts.get(group, 0), self.buttons[group]
                b.setText(f"{t(*words)}  {n}")
                b.setAccessibleName(f"{t(*words)}, " + (t("1 bestand", "1 file") if n == 1 else t("{n} bestanden", "{n} files").format(n=n)))
                b.setVisible(n > 0)
        self._fit()
        self.setVisible(bool(self.group) or len(counts) > 1 and (always or sum(counts.values()) >= ENOUGH))

    def _fit(self) -> None:
        """Narrow window or large letters: the last buttons go, never the chosen one."""
        there = [g for g in GROUPS if self._counts.get(g)]
        room = self.width() - 8 - self.buttons[""].sizeHint().width() - self._lay.spacing()
        for group in sorted(there, key=lambda g: g != self.group):
            room -= self.buttons[group].sizeHint().width() + self._lay.spacing()
            self.buttons[group].setVisible(room >= 0 or group == self.group)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def minimumSizeHint(self):  # noqa: N802  (never what makes the window wide)
        hint = super().minimumSizeHint()
        hint.setWidth(0)
        return hint


class Finding:
    """The part of the window that filters and sorts."""

    def find_setup(self) -> KindBar:
        self._sorted_for: Path | None = None
        self.kinds = KindBar()
        self.kinds.chosen.connect(self._filter_kind)
        self._count_soon = QTimer(self)
        self._count_soon.setSingleShot(True)
        self._count_soon.setInterval(120)
        self._count_soon.timeout.connect(self.count_kinds)
        return self.kinds

    def _filter_kind(self, group: str) -> None:
        self.sorteer.set_group(group)
        self.ververs_staat()

    def count_kinds(self) -> None:
        """How many files of each kind the open folder has, without the hidden ones and whatever the search field says."""
        if not self.in_folder:
            self.kinds.hide()
            return
        self.kinds.show_counts(dict(Counter(kind_of(name).group for name in self.sorteer.file_names())), self.huidig == downloads())

    def sort_for(self, folder: Path) -> None:
        """Another folder opens: all kinds, and sorted the way it was."""
        if folder == self._sorted_for:
            return   # read again (F5)
        self._sorted_for = folder
        self.kinds.choose("")
        key, reverse = sort_of(folder)
        self._group_now(folder, key)
        self.sorteer.zet_sleutel(key, reverse)
        self.details.toon_sortering(key, reverse)

    def _group_now(self, folder: Path, key: str) -> None:
        groups = key == "datum" and groups_of(folder)
        self.sorteer.set_mixed(groups or folder == downloads())   # (in groups a folder is among the files of its day)
        self.lijst.set_grouped(groups)
        self.details.set_grouped(groups)

    def grouped(self) -> bool:
        return self.lijst.grouped

    def show_groups(self, on: bool) -> None:
        """'Group by date', on or off: kept for this folder. On also sorts on date."""
        same = not on or self.sorteer.sleutel == "datum"
        key, reverse = (self.sorteer.sleutel, self.sorteer.omgekeerd) if same else ("datum", False)
        keep_sort(self.huidig, key, reverse, on)
        self.sort_chosen(key, reverse)

    def sort_chosen(self, key: str, reverse: bool) -> None:
        """You chose how to sort: kept for this folder."""
        if self.in_folder:
            self._group_now(self.huidig, key)
        self.sorteer.zet_sleutel(key, reverse)
        self.details.toon_sortering(key, reverse)
        if self.in_folder:
            keep_sort(self.huidig, key, reverse)
