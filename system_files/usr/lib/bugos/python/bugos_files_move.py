"""BugOS Files: moving and copying the friendly way, like the Windows Explorer.

In plain words:
  - Drag and drop: on the same drive it moves, to another drive (a USB stick) it copies. Shift always moves, Ctrl
    always copies. While you drag you see which one it will be, and the folder that will receive it lights up: a
    tile, a place in the sidebar (Home, Documents, a pinned folder, a drive) or a piece of the path at the top.
  - The same name is already there: a question (Replace, Skip, Keep both) with 'do the same for the rest'.
  - Undo (Ctrl+Z, or the button in the message) for a move, a copy, a new name, and a new folder or text file.
  - Right-click > Move to / Copy to: recent and common places, or choose a folder.
  - Progress for a big job: how many bytes of how many, and about how long it still takes.

The copying itself is in bugos_files_acties (Klus, kopieer_een, replace_one, UndoJob). This is a part of the window
(Bestanden in bugos_files_venster.py inherits it), like bugos_files_bewerken.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path

from bugos_base import button_text, platte_tip, visible_name
from bugos_ui import Knop, lijn_icoon, t
from bugos_shell import VraagDialoog
from bugos_drives import mooie_maat
from bugos_files_acties import (
    KEEP_BOTH, REPLACE, SKIP, JobRecord, UndoJob, achter_uitleg, find_clashes, fout_uitleg, is_real_dir,
    names_with_reasons, prullenbak, same_kind, zelfde_schijf,
)
from bugos_files_names import undone_text
from bugos_files_onderdelen import DROP_ROL
from bugos_files_plekken import plekken, thuis, vastgezet, zit_in
from bugos_files_rows import WaitsForDrives
from bugos_files_silent import allowed, ask, drive_of, is_folder, is_there
from bugos_files_drive import is_drive_level
from bugos_files_appdata import is_appdata
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QCheckBox


# ============================================================ drag and drop ===

def drop_moves(sources: list[Path], folder: Path, modifiers) -> bool:
    """Does dropping 'sources' on 'folder' move them (True) or copy them (False)? The rule of Windows: on the same
    drive it moves, to another drive it copies. Ctrl always copies, Shift always moves (both: copy, the safe one).

    'The same drive' is the st_dev of the item itself and of the target folder (zelfde_schijf). Also a copy: what is
    in the trash (moving it out would leave its note in the trash behind), and what you may not take away from its
    folder (a folder you cannot write in): moving that would fail halfway."""
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        return False
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        return True
    trash = prullenbak()

    def same_drive(s: Path) -> bool:   # (the question goes by way of the one that can be on a drive that does not answer)
        return (ask(s, lambda p: zelfde_schijf(p, folder), itself=True) if drive_of(s, itself=True)
                else ask(folder, lambda p: zelfde_schijf(s, p))) is True

    return all(same_drive(s) and not zit_in(s, trash) and allowed(s.parent, os.W_OK) for s in sources)


def can_drop_in(sources: list[Path], folder: Path) -> bool:
    """Is there something to do when 'sources' are dropped on 'folder'? Not when it is all already there, not a
    folder into itself (or into a folder inside it), and not into a folder you may not write in."""
    if not is_folder(folder) or not allowed(folder, os.W_OK) or all(s.parent == folder for s in sources):
        return False
    return not any(ask(s, is_real_dir, itself=True) and zit_in(folder, s) for s in sources)


# ================================================================ progress ===

def time_left(seconds: float) -> str:
    """'about 2 minutes left' in plain words, rounded the way people say it."""
    if seconds < 55:
        n = max(5, int(round(seconds / 5.0)) * 5)
        return t(f"nog ongeveer {n} seconden", f"about {n} seconds left")
    if seconds < 90 * 60:
        n = max(1, int(round(seconds / 60.0)))
        return t(f"nog ongeveer {n} {'minuut' if n == 1 else 'minuten'}",
                 f"about {n} {'minute' if n == 1 else 'minutes'} left")
    n = max(2, int(round(seconds / 3600.0)))
    return t(f"nog ongeveer {n} uur", f"about {n} hours left")


def progress_text(move: bool, i: int, n: int, done: int = 0, total: int = 0, busy: float = 0.0,
                  undo: bool = False) -> str:
    """The text in the message while a job runs: 'Moving 3 of 120 · 1.2 GB of 4.8 GB · about 2 minutes left'.

    The bytes only when something is really copied (total > 0; a move on the same drive is instant). The time left
    only after a few seconds (before that the speed says little) and only when it is more than a few seconds."""
    if undo:
        text = t(f"Bezig met ongedaan maken: {i + 1} van {n}", f"Undoing {i + 1} of {n}")
    else:
        text = t(f"Bezig met {'verplaatsen' if move else 'kopiëren'}: {i + 1} van {n}",
                 f"{'Moving' if move else 'Copying'} {i + 1} of {n}")
    if total <= 0:
        return text + "…"
    done = min(done, total)
    text += " · " + t(f"{mooie_maat(done)} van {mooie_maat(total)}", f"{mooie_maat(done)} of {mooie_maat(total)}")
    if busy >= 3 and done > 0:
        rest = (total - done) / (done / busy)
        if rest >= 5:
            text += " · " + time_left(rest)
    return text


# ======================================================= recent folders ===
# The folders you last moved or copied to (Move to / Copy to, like the recent places in Windows). A plain list, one
# path per line, newest first; only for the menu, so a file that cannot be read or written is no problem.
RECENT_MAX = 5


def _recent_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or thuis() / ".config") / "bugos" / "files-recent-folders"


def recent_folders() -> list[Path]:
    try:
        lines = _recent_file().read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    folders: list[Path] = []
    for line in lines:
        p = Path(line.strip())
        if line.strip() and p.is_absolute() and p not in folders and is_folder(p):
            folders.append(p)
    return folders[:RECENT_MAX]


def remember_folder(folder: Path) -> None:
    folders = [folder] + [p for p in recent_folders() if p != folder]
    path = _recent_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_name(path.name + ".new")
        new.write_text("".join(f"{p}\n" for p in folders[:RECENT_MAX]), encoding="utf-8")
        os.replace(new, path)   # in one go: a full disk never leaves half a file
    except OSError:
        pass


# ============================================================ the question ===

def _about(path: Path) -> str:
    """'1.2 MB, modified 12-12-2026 10:00' for the clash question (so you can tell the two apart)."""
    from datetime import datetime
    try:
        st = os.lstat(path)
    except OSError:
        return ""
    when = datetime.fromtimestamp(st.st_mtime).strftime("%d-%m-%Y %H:%M")
    if is_real_dir(path):
        return t(f"gewijzigd {when}", f"modified {when}")
    return t(f"{mooie_maat(st.st_size)}, gewijzigd {when}", f"{mooie_maat(st.st_size)}, modified {when}")


def clash_kind(source: Path, there: Path) -> str:
    """Which question a name clash asks: "merge" (two folders: nothing is deleted), "replace" (two files: the old one
    goes) or "mixed" (a folder and a file: only skip or keep both). An answer only holds for its own question."""
    if is_real_dir(source) and is_real_dir(there):
        return "merge"
    return "replace" if same_kind(source, there) else "mixed"


class ClashDialog(VraagDialoog):
    """The same name is already in the target folder: Replace (a folder: Merge), Skip, or Keep both, with a check
    box 'do the same for the next N' (the clashes with the same question, see clash_kind). The shared BugOS question
    (VraagDialoog) with a third button.

    Enter keeps both: that never loses anything. Closing the question (Esc, the cross) cancels the whole job.
    After exec(): choice is REPLACE, SKIP, KEEP_BOTH or None (cancelled); for_all.isChecked() for the rest."""

    def __init__(self, parent, source: Path, there: Path, rest: int = 0):
        question = clash_kind(source, there)
        can_replace = question != "mixed"
        where = there.parent.name or str(there.parent)
        if question == "merge":
            title = t("Deze map staat er al", "This folder is already there")
            text = t(f"Er staat al een map '{there.name}' in '{where}'.\n\nSamenvoegen: alles uit deze map komt erbij "
                     "in de map die er al staat. Bestanden met dezelfde naam blijven allebei bewaard, met (2) achter "
                     "de naam. Er gaat niets weg.",
                     f"There is already a folder '{there.name}' in '{where}'.\n\nMerge: everything in this folder is "
                     "added to the folder that is there. Files with the same name are both kept, with (2) after the "
                     "name. Nothing is deleted.")
            yes = t("Samenvoegen", "Merge")
        elif can_replace:
            title = t("Dit bestand staat er al", "This file is already there")
            gone = t("gaat naar de prullenbak.", "goes to the trash.") if zelfde_schijf(there, thuis()) else \
                t("wordt voorgoed weggegooid (deze schijf heeft geen prullenbak).",
                  "is deleted for good (this drive has no trash).")
            text = t(f"Er staat al een bestand '{there.name}' in '{where}'.\n\nDat bestand: {_about(there)}\n"
                     f"Dit bestand: {_about(source)}\n\nVervangen: het bestand dat er nu staat {gone}",
                     f"There is already a file '{there.name}' in '{where}'.\n\nThe one there: {_about(there)}\n"
                     f"This one: {_about(source)}\n\nReplace: the file that is there now {gone}")
            yes = t("Vervangen", "Replace")
        else:
            title = t("Deze naam is al in gebruik", "This name is already taken")
            kind = t("een map", "a folder") if is_real_dir(there) else t("een bestand", "a file")
            text = t(f"Er staat al {kind} met de naam '{there.name}' in '{where}'. Een map en een bestand kunnen "
                     "elkaar niet vervangen.",
                     f"There is already {kind} named '{there.name}' in '{where}'. A folder and a file cannot "
                     "replace each other.")
            yes = t("Vervangen", "Replace")
        super().__init__(parent, title, text, yes, t("Overslaan", "Skip"))
        self.choice: str | None = None
        # The three answers all 'accept' the question with their own choice; only Esc or the cross cancels.
        self.ja.clicked.disconnect()
        self.nee.clicked.disconnect()
        self.ja.clicked.connect(lambda: self._choose(REPLACE))
        self.nee.clicked.connect(lambda: self._choose(SKIP))
        self.both = Knop(t("Allebei houden", "Keep both"), "stil", "lijn:kopieer")
        self.both.clicked.connect(lambda: self._choose(KEEP_BOTH))
        buttons = self.layout().itemAt(self.layout().count() - 1).layout()
        buttons.insertWidget(buttons.indexOf(self.ja), self.both)
        self.ja.setVisible(can_replace)
        for k in (self.ja, self.nee):
            k.setDefault(False)
        self.both.setDefault(True)
        self.both.setFocus()
        self.for_all = QCheckBox(t(f"Hetzelfde doen voor de volgende {rest}", f"Do the same for the next {rest}"))
        lay = self.layout()
        lay.insertWidget(lay.count() - 2, self.for_all)   # under the question, above the buttons
        self.for_all.setVisible(rest > 0)

    def _choose(self, choice: str) -> None:
        self.choice = choice
        self.accept()


# ============================================================= the window ===

class MoveCopy(WaitsForDrives):
    """Drag and drop onto folders, name clashes, Undo for a move or copy, and Move to / Copy to: a part of the
    window Bestanden (bugos_files_venster.py)."""

    last_job: JobRecord | None = None

    # ------------------------------------------------------- name clashes
    def ask_clash(self, source: Path, there: Path, rest: int) -> tuple[str | None, bool]:
        """Ask what to do about one name clash (ClashDialog). (choice, the same for the rest); choice None: cancel.
        Tests replace this method, so no question pops up."""
        d = ClashDialog(self, source, there, rest)
        d.exec()
        self.focus_terug()   # (C-08)
        return d.choice, d.for_all.isChecked()

    def ask_clashes(self, sources: list[Path], folder: Path, move: bool) -> dict | None:
        """Before a job starts, in the window (not in the job's thread): which sources have a name that is taken in
        'folder', and what the user wants for each. A dict source -> choice; None when the user cancelled."""
        choices: dict[Path, str] = {}
        for_all: dict[str, str] = {}   # 'the same for the rest', per question: Merge is never an answer about a file
        clashes = find_clashes(sources, folder, move)
        kinds = [clash_kind(source, there) for source, there in clashes]
        for i, (source, there) in enumerate(clashes):
            choice = for_all.get(kinds[i])
            if choice is None:
                choice, same_for_rest = self.ask_clash(source, there, kinds[i + 1:].count(kinds[i]))
                if choice is None:
                    return None
                if same_for_rest:
                    for_all[kinds[i]] = choice
            choices[source] = choice
        return choices

    # ------------------------------------------------------ drag and drop
    def dragged_sources(self, e) -> tuple[list[Path], bool] | None:
        """What is being dragged: (local files that exist, from the internet), or None when it is nothing for us."""
        data = e.mimeData()
        if not data or not data.hasUrls():
            return None
        sources = [Path(u.toLocalFile()) for u in data.urls() if u.isLocalFile()]
        sources = [s for s in sources if is_there(s)]
        from_internet = not sources and any(not u.isLocalFile() for u in data.urls())
        if not sources and not from_internet:
            return None
        return sources, from_internet

    def drop_is_move(self, e, sources: list[Path], folder: Path) -> bool:
        """Move or copy for this drag (drop_moves), but never a move the other program does not offer."""
        if not (e.possibleActions() & Qt.DropAction.MoveAction):
            return False
        return drop_moves(sources, folder, e.modifiers())

    def drop_on(self, e, sources: list[Path], from_internet: bool, folder: Path | None, highlight) -> bool:
        """A drag moves over, or is dropped on, 'folder' (a folder tile, the open folder, a place in the sidebar or
        a piece of the path). highlight(True/False) lights the target up or turns it off. Always handled (True)."""
        busy = bool(self.klus and self.klus.isRunning())
        can = folder is not None and not from_internet and not busy and can_drop_in(sources, folder)
        if e.type() == QEvent.Type.DragMove:
            if can:
                # Show what will happen: the cursor of the drag says Move or Copy (drop_moves).
                move = self.drop_is_move(e, sources, folder)
                e.setDropAction(Qt.DropAction.MoveAction if move else Qt.DropAction.CopyAction)
                e.accept()
            elif folder is not None and (from_internet or busy):
                e.setDropAction(Qt.DropAction.CopyAction)   # dropping is allowed: then we say why it cannot
                e.accept()
            else:
                e.ignore()   # already there, or not a folder for this: nothing to do
            highlight(can)
            return True
        # Dropped
        highlight(False)
        if from_internet and folder is not None:
            # Een plaatje uit Firefox of een bijlage uit Thunderbird is (nog) geen bestand (U522).
            self.melding.toon(t("Dit komt van internet of uit een mail. Bewaar het eerst daar (rechtermuisknop > "
                                "Opslaan als), dan staat het in Downloads.",
                                "This comes from the internet or an e-mail. Save it there first (right-click > Save "
                                "as), then it is in Downloads."), "let_op")
            e.ignore()
            return True
        if busy and folder is not None:
            self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien).",
                                "One moment: something is still busy (copying or deleting)."), "let_op")   # (U521)
            e.ignore()
            return True
        if not can:
            e.ignore()
            return True
        move = self.drop_is_move(e, sources, folder)
        # Start after the drop: a name clash asks a question (a dialog with its own event loop), and that must not
        # run inside the drop itself, where the other program waits for us to finish it.
        QTimer.singleShot(0, lambda: self._start_klus(sources, folder, move, klembord=False))
        # Always report 'copy' back, also when we move: we do the moving ourselves, so the other program (or our own
        # tiles, the source of the drag) must not delete or remove anything after the drop. The cursor during the
        # drag did show Move (see DragMove above); only this final answer is always Copy.
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        return True

    def highlight_tile(self, view, folder: Path | None) -> None:
        """Light up the folder tile (or row) that will receive the drop, or none (folder None)."""
        value = str(folder) if folder is not None else ""
        if (view.property("drop_target") or "") != value:
            view.setProperty("drop_target", value)
            view.viewport().update()

    def sidebar_folder(self, item) -> Path | None:
        """The folder behind a place in the sidebar (Home, Documents, a pinned folder, an open drive), or None."""
        key = (item.data(Qt.ItemDataRole.UserRole) or "") if item is not None else ""
        if key.startswith("plek:"):
            folder = next((p for k, _n, _i, p in plekken() if f"plek:{k}" == key), None)
            return folder if folder is not None and is_folder(folder) else None
        if key.startswith("vast:"):
            return Path(key[5:])
        if key == "systeem":
            return Path("/")   # only a target where you may write (can_drop_in), so normally not
        if key.startswith("schijf:"):
            drive = self.schijf(key[7:])
            return Path(drive.wortel) if drive is not None and drive.wortel and not drive.op_slot else None
        return None

    def highlight_sidebar(self, item) -> None:
        """Light up the place in the sidebar that will receive the drop (ZijbalkTekenaar draws it), or none."""
        for row in range(self.zijbalk.count()):
            it = self.zijbalk.item(row)
            on = it is item
            if bool(it.data(DROP_ROL)) != on:
                it.setData(DROP_ROL, on)

    def drag_over_sidebar(self, e) -> bool:
        """Something is dragged over the sidebar: a place there is a target, with the same rules as a folder tile."""
        if e.type() == QEvent.Type.DragLeave:
            self.highlight_sidebar(None)
            return True
        info = self.dragged_sources(e)
        if info is None:
            e.ignore()
            return True
        if e.type() == QEvent.Type.DragEnter:
            e.setDropAction(Qt.DropAction.CopyAction)   # accept on entering; per movement we say if it can (U519)
            e.accept()
            return True
        item = self.zijbalk.itemAt(e.position().toPoint())
        return self.drop_on(e, *info, self.sidebar_folder(item),
                            lambda on: self.highlight_sidebar(item if on else None))

    def highlight_crumb(self, button, on: bool) -> None:
        if (button.property("drop") == "true") != on:
            button.setProperty("drop", "true" if on else "false")
            button.style().unpolish(button)
            button.style().polish(button)

    def drag_over_crumb(self, e, button) -> bool:
        """Something is dragged over a piece of the path at the top ('Home › Documents'): that folder is a target."""
        if e.type() == QEvent.Type.DragLeave:
            self.highlight_crumb(button, False)
            return True
        info = self.dragged_sources(e)
        if info is None:
            e.ignore()
            return True
        if e.type() == QEvent.Type.DragEnter:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            return True
        folder = button.property("pad")
        return self.drop_on(e, *info, Path(folder) if folder else None, lambda on: self.highlight_crumb(button, on))

    def crumbs_as_targets(self) -> None:
        """Make the pieces of the path drop targets (they are made again for every folder, see bouw_pad)."""
        from PySide6.QtWidgets import QPushButton
        for i in range(self.pad_lay.count()):
            w = self.pad_lay.itemAt(i).widget()
            # Not 'System drive', a level of Programs (Store apps) or App data: they are no folders on disk.
            if isinstance(w, QPushButton) and w.property("pad") and not is_drive_level(w.property("pad")) \
                    and not is_appdata(w.property("pad")):
                w.setAcceptDrops(True)
                w.installEventFilter(self)

    # ------------------------------------------------- Move to / Copy to
    def target_places(self) -> list[tuple[str, str, Path]]:
        """(icon, name, folder) for Move to / Copy to: the recent folders, then Home and the other places, the
        pinned folders and the open drives. Each folder once."""
        places: list[tuple[str, str, Path]] = []
        seen: set[Path] = set()

        def add(icon: str, name: str, folder: Path) -> None:
            if folder not in seen:
                seen.add(folder)
                places.append((icon, visible_name(name), folder))

        for folder in recent_folders():
            add("klok", folder.name or str(folder), folder)
        for _k, name, icon, folder in plekken():
            if is_folder(folder):
                add(icon, name, folder)
        for folder in vastgezet():
            add("punaise", folder.name or str(folder), folder)
        for drive in self.lijst_schijven:
            if drive.wortel and not drive.op_slot:
                add("usb" if drive.los else "schijf_extern", drive.naam, Path(drive.wortel))
        return places

    def move_copy_menus(self, m, chosen: list[Path]) -> None:
        """'Move to ▸' and 'Copy to ▸' in the right-click menu, like Windows: recent and common places, and
        'Choose a folder…' (the BugOS folder chooser)."""
        places = self.target_places()
        for move in (True, False):
            sub = m.addMenu(lijn_icoon("schaar" if move else "kopieer", "tekst", 18, gekozen=None),
                            t("Verplaatsen naar", "Move to") if move else t("Kopiëren naar", "Copy to"))
            sub.setObjectName("move_to" if move else "copy_to")
            for icon, name, folder in places:
                a = sub.addAction(lijn_icoon(icon, "tekst", 18, gekozen=None), button_text(name))
                a.setToolTip(platte_tip(str(folder)))
                # Copying into the folder it is in is fine ('Name (2)'); moving there does nothing.
                a.setEnabled(can_drop_in(chosen, folder) or (not move and allowed(folder, os.W_OK)))
                a.triggered.connect(lambda _c=False, f=folder, mv=move, c=list(chosen): self.send_to(c, f, mv))
            sub.addSeparator()
            a = sub.addAction(lijn_icoon("map_open", "tekst", 18, gekozen=None),
                              t("Kies een map…", "Choose a folder…"))
            a.triggered.connect(lambda _c=False, mv=move, c=list(chosen): self.choose_and_send(c, mv))

    def choose_target(self, move: bool) -> Path | None:
        """The BugOS folder chooser (bugos_kiezer): where to move or copy to. None when cancelled. Tests replace
        this method."""
        import bugos_kiezer
        title = t("Verplaatsen naar", "Move to") if move else t("Kopiëren naar", "Copy to")
        button = t("Hierheen verplaatsen", "Move here") if move else t("Hierheen kopiëren", "Copy here")
        chosen = bugos_kiezer.kies_map(self, title, self.here, sleutel="bugos-files/move-copy-to", knop=button)
        self.focus_terug()
        return Path(chosen) if chosen else None

    def choose_and_send(self, sources: list[Path], move: bool) -> None:
        folder = self.choose_target(move)
        if folder is not None:
            self.send_to(sources, folder, move)

    def send_to(self, sources: list[Path], folder: Path, move: bool) -> None:
        """Move or copy these items to 'folder' (Move to / Copy to), with the same checks as dropping them there."""
        def again(_late) -> None:
            self.send_to(sources, folder, move)

        if self.not_answering(sources, again, itself=True) or self.not_answering([folder], again):
            return
        sources = [s for s in sources if is_there(s)]
        if not sources:
            return
        if any(is_real_dir(s) and zit_in(folder, s) for s in sources):
            self.melding.toon(t("Een map kan niet in zichzelf.", "A folder cannot go inside itself."), "fout")
            return
        if not allowed(folder, os.W_OK):
            self.melding.toon(t(f"In '{folder.name or folder}' mag je niets zetten.",
                                f"You may not put anything in '{folder.name or folder}'."), "fout")
            return
        if move and all(s.parent == folder for s in sources):
            self.melding.toon(t("Dat staat al in die map.", "That is already in that folder."))
            return
        remember_folder(folder)
        self._start_klus(sources, folder, move, klembord=False)

    # --------------------------------------------------------------- undo
    def _undo_made(self, made: Path) -> None:
        """Undo New folder or New text file: it goes away again, but only while there is nothing in it."""
        if self.not_answering([made], itself=True):
            self.last_job = JobRecord(False, made=made)
            return
        if self.in_folder and is_real_dir(made) and zit_in(self.huidig, made):
            self.ga_naar(made.parent)
        try:
            if is_real_dir(made):
                made.rmdir()
            elif os.lstat(made).st_size:
                raise OSError(errno.ENOTEMPTY, os.strerror(errno.ENOTEMPTY))
            else:
                made.unlink()
        except FileNotFoundError:
            self.melding.toon(t("Er is niets om ongedaan te maken.", "There is nothing to undo."))
        except OSError as e:
            if e.errno in (errno.ENOTEMPTY, errno.EEXIST):
                text = t("'{name}' is niet leeg en blijft staan.", "'{name}' is not empty, so it stays.")
            else:
                text = t("'{name}' kon niet weg: {reason}.", "'{name}' could not be deleted: {reason}.")
            self.melding.toon(text.format(name=made.name, reason=fout_uitleg(e.errno)), "let_op")
        else:
            self.melding.toon(t("Ongedaan gemaakt: '{name}' is weer weg.", "Undone: '{name}' is gone again.").format(
                name=made.name), "goed")

    def undo_job(self) -> None:
        """Undo the last move or copy (on the background, see UndoJob)."""
        record = self.last_job
        if record is None:
            return
        if self.klus and self.klus.isRunning():
            self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien).",
                                "One moment: something is still busy (copying or deleting)."), "let_op")
            return
        if record.made is not None:
            self.last_job = None
            self._undo_made(record.made)
            return
        if self.not_answering([now for _was, now in record.placed], itself=True):
            return
        for_good = False
        if not record.move:
            # Copies on a drive without our trash (a USB stick) can only go away for good: ask first. The originals
            # are still where they were, so nothing of the user is lost; the question is because it cannot be undone.
            far = [now for _was, now in record.placed if os.path.lexists(now) and not zelfde_schijf(now, thuis())]
            if far:
                if not self.vraag_ja(t("Kopieën weggooien?", "Delete the copies?"),
                                     t("De kopieën staan op een USB-stick of een andere schijf zonder prullenbak. Ze "
                                       "worden voorgoed weggegooid; de originelen blijven gewoon staan.",
                                       "The copies are on a USB stick or another drive without a trash. They are "
                                       "deleted for good; the originals stay where they are."),
                                     t("Weggooien", "Delete")):
                    return
                for_good = True
        self.last_job = None
        job = UndoJob(record, delete_for_good=for_good)
        self.klus = job

        def stop() -> None:
            job.stop()
            if job.gestopt:
                self.melding.toon(t("Stoppen…", "Stopping…"), seconden=0)

        def show(*_a) -> None:
            if job.gestopt:
                return
            i, n = job.step
            self.melding.toon(progress_text(record.move, i, n, job.bytes_done, job.bytes_total, job.seconds_busy(),
                                            undo=True), knop=t("Stoppen", "Stop"), actie=stop, seconden=0)

        job.voortgang.connect(show)
        job.bytes_progress.connect(show)
        job.klaar.connect(lambda done, error: self._undo_done(done, error, job))
        job.start()

    def _undo_done(self, done: int, error: str, job) -> None:
        failed = getattr(job, "failed", 0)
        if error or failed:
            self.melding.toon(t(f"Niet alles kon terug ({failed}). {error}",
                                f"Not everything could be undone ({failed}). {error}"), "fout",
                              seconden=0 if self.sluit_na_klus else 12)
            self.sluit_na_klus = False
        elif job.gestopt:
            self.melding.toon((t("Gestopt. 1 item teruggezet.", "Stopped. 1 item undone.") if done == 1 else
                               t("Gestopt. {n} items teruggezet.", "Stopped. {n} items undone.")).format(n=done), "let_op")
            self.sluit_na_klus = False
        elif job.achter and job.delete_for_good:   # changed or made since: only the rest of the copy is gone
            n = len(job.achter)
            self.melding.toon((t("1 bestand is niet weggegooid: {lijst}.", "1 file was not deleted: {lijst}.") if n == 1 else
                               t("{n} bestanden zijn niet weggegooid: {lijst}.", "{n} files were not deleted: {lijst}.")).format(
                                   n=n, lijst=names_with_reasons(job.achter)), "let_op", seconden=0)
            self.sluit_na_klus = False
        elif job.achter:   # it changed while it was moved back: the rest is back, this is still where it was
            self.melding.toon(achter_uitleg(job.achter, False), "let_op", seconden=0)
            self.sluit_na_klus = False
        elif job.verplaats and all(was.parent == now.parent for was, now in job.record.placed) and job.back:
            self.melding.toon(undone_text(job), "goed")
        elif job.verplaats:
            self.melding.toon((t("Ongedaan gemaakt: 1 item staat weer op de oude plek.",
                                 "Undone: 1 item is back in the old place.") if done == 1 else
                               t("Ongedaan gemaakt: {n} items staan weer op de oude plek.",
                                 "Undone: {n} items are back in the old place.")).format(n=done), "goed")
        elif job.delete_for_good:
            self.melding.toon(t(f"Ongedaan gemaakt: {done} {'kopie' if done == 1 else 'kopieën'} weggegooid.",
                                f"Undone: {done} {'copy' if done == 1 else 'copies'} deleted."), "goed")
        else:
            self.melding.toon(t(f"Ongedaan gemaakt: {done} {'kopie' if done == 1 else 'kopieën'} naar de prullenbak.",
                                f"Undone: {done} {'copy' if done == 1 else 'copies'} moved to the trash."), "goed")
        if self.sluit_na_klus:
            QTimer.singleShot(0, self.close)
