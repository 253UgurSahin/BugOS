"""BugOS Files: files that cannot be shown because of their name.

A file name is a row of bytes, nowadays UTF-8. An old Linux computer or an old zip wrote something else (is_damaged in bugos_base), and Qt
leaves such a file out of every list without a word: a folder full of photos said that it was empty (B479). Files and the file chooser
count those names themselves, say how many there are, and can give them a name that can be read. Undo gives the old names back.
"""

from __future__ import annotations

import contextlib
import os
import threading
from collections.abc import Iterable
from pathlib import Path

from bugos_ui import Melding, t
from bugos_base import is_damaged, readable_names
from bugos_files_acties import Klus, fout_uitleg, hernoem_veilig, name_error
from bugos_files_silent import allowed
from PySide6.QtCore import QObject, QTimer, Signal


def _would_show(folder: str | Path, name: str, hidden: bool, folders_only: bool) -> bool:
    """Would the window show this one if its name were right?"""
    return (hidden or not name.startswith(".")) and (not folders_only or os.path.isdir(os.path.join(folder, name)))


class _Answer(QObject):
    """Brings what the thread found to the window."""
    read = Signal(int, object)


class DamagedNames(QObject):
    """How many damaged names there are in the open folder. A thread reads it: a network drive that does not answer may not hold up the
    window."""

    changed = Signal()   # another answer than the window had when look() was done

    def __init__(self, window: QObject):
        super().__init__(window)
        self._asked: tuple = ((), False, False)
        self._found: dict[str, int] | None = None
        self._turn, self._busy, self._again = 0, False, False
        self._answer = _Answer()
        self._answer.read.connect(self._came_later)
        self._pause = QTimer(self)
        self._pause.setSingleShot(True)
        self._pause.setInterval(400)
        self._pause.timeout.connect(lambda: self._read() if self._again else None)

    def known(self) -> bool:
        """False while this folder is being read for the first time: do not say yet that it is empty."""
        return self._found is not None

    def count(self, folder: Path) -> int:
        return (self._found or {}).get(str(folder), 0)

    def look(self, folders: Iterable[Path], hidden: bool = False, folders_only: bool = False, soon: bool = False) -> None:
        """Read these folders (again). Mostly that is done before this returns, so the window can show it right away. soon: something
        changed in them, which can go on for a while (a big copy); reading them twice a second is enough then."""
        asked = (tuple(dict.fromkeys(map(str, folders))), hidden, folders_only)
        if asked != self._asked:
            self._asked, self._found = asked, None
        elif soon and (self._busy or self._pause.isActive()):
            self._again = True
            return
        self._read(0 if soon else 0.1)

    def _read(self, wait: float = 0) -> None:
        self._turn += 1
        self._busy, self._again = True, False
        found: dict[str, int] = {}
        done = threading.Event()

        def work(asked=self._asked, answer=self._answer, turn=self._turn) -> None:
            folders, hidden, folders_only = asked
            for folder in folders:
                with contextlib.suppress(OSError):   # (the window says itself why it cannot show a folder)
                    found[folder] = sum(is_damaged(n) and _would_show(folder, n, hidden, folders_only) for n in os.listdir(folder))
            done.set()
            with contextlib.suppress(RuntimeError):   # the window is gone
                answer.read.emit(turn, found)

        threading.Thread(target=work, daemon=True, name="bugos-names").start()
        if wait and done.wait(wait):
            self._take(found)

    def _take(self, found: dict[str, int]) -> None:
        self._busy, self._found = False, found
        self._pause.start()

    def _came_later(self, turn: int, found: dict[str, int]) -> None:
        if turn == self._turn and self._busy:   # (else it is about another folder, or we have it already)
            new = found != self._found
            self._take(found)
            if new:
                self.changed.emit()


class RepairNames(Klus):
    """Give the damaged names in a folder one that can be read (readable_names), and never that of another file. In a folder that had such
    a name itself, everything that would still not be shown there as well."""

    def __init__(self, folder: Path, hidden: bool = False, folders_only: bool = False):
        super().__init__([folder], folder, True)
        self.hidden, self.folders_only = hidden, folders_only

    def _kopieer_alles(self) -> None:
        folders = [self.doelmap]
        for folder in folders:   # (it grows while we look: a folder comes after the one that it is in)
            if self.gestopt:
                break
            with contextlib.suppress(OSError), os.scandir(folder) as items:
                folders += [Path(e.path) for e in items if (folder is not self.doelmap or is_damaged(e.name))
                            and _would_show(folder, e.name, self.hidden, False) and e.is_dir(follow_symlinks=False)]
        for folder in reversed(folders):
            try:
                self._repair(folder)
            except OSError as e:   # it cannot be read (or it is gone); that is only worth a word when it is the open folder
                if folder is self.doelmap:
                    self.achter.append((folder, folder.name, fout_uitleg(e.errno)))
        self.klaar.emit(len(self.placed), "")

    def _repair(self, folder: Path) -> None:
        for name, new in readable_names(os.listdir(folder)).items():
            if self.gestopt:
                return
            if _would_show(folder, name, self.hidden, self.folders_only and folder is self.doelmap):
                try:
                    self.placed.append((folder / name, hernoem_veilig(folder / name, folder / new)))
                except FileNotFoundError:
                    pass
                except OSError as e:
                    self.achter.append((folder / name, name, name_error(e)))


def damaged_text(n: int) -> str:
    return (t("1 item hier heeft een beschadigde naam en wordt niet getoond", "1 item here has a damaged name and is not shown") if n == 1 else
            t("{n} items hier hebben een beschadigde naam en worden niet getoond",
              "{n} items here have a damaged name and are not shown").format(n=n))


def repair_text(n: int) -> str:
    return t("Naam herstellen", "Repair name") if n == 1 else t("Namen herstellen", "Repair names")


def repaired_text(job: RepairNames) -> str:
    done, failed = len(job.placed), len(job.achter)
    said = [t("Gestopt.", "Stopped.")] if job.gestopt else []
    if done:
        said.append(t("1 naam hersteld.", "1 name repaired.") if done == 1 else
                    t("{n} namen hersteld.", "{n} names repaired.").format(n=done))
    if failed:
        said.append((t("1 naam kon niet hersteld worden: {reason}.", "1 name could not be repaired: {reason}.") if failed == 1 else
                     t("{n} namen konden niet hersteld worden: {reason}.", "{n} names could not be repaired: {reason}.")).format(
                         n=failed, reason=job.achter[0][2]))
    return " ".join(said)


def undone_text(job) -> str:
    """After Undo of a rename: one name, or all those of Repair names."""
    n = len(job.back)
    return (t("Ongedaan gemaakt: de naam is weer '{name}'.", "Undone: the name is '{name}' again.").format(name=job.back[0].name) if n == 1 else
            t("Ongedaan gemaakt: {n} namen zijn weer zoals ze waren.", "Undone: {n} names are as they were.").format(n=n))


class RepairsNames:
    """The line about damaged names above the list and its button, for the windows of Files and the file chooser. Such a window has
    self.melding, self.klus (the job that is busy, or None), ongedaan() for Undo, and tells names_place(): the folder that the line is
    about, whether it shows hidden files, and whether it shows only folders."""

    def make_damaged_line(self) -> Melding:
        self.damaged = DamagedNames(self)
        self.damaged_line = Melding()
        self._repairing = False
        return self.damaged_line

    def look_names(self, soon: bool = False) -> None:
        folder, hidden, folders_only = self.names_place()
        self.damaged.look([self.huidig, folder], hidden, folders_only, soon)

    def show_damaged(self, on: bool) -> None:
        """on: False when the middle of the window says it already, or when no folder is open."""
        folder, line = self.names_place()[0], self.damaged_line
        n = self.damaged.count(folder) if on and not self._repairing else 0
        if not n:
            line.hide()
            return
        text, button = damaged_text(n) + ".", repair_text(n) if can_repair(folder) else ""
        if line.isHidden() or (line.tekst.text(), line.knop.text()) != (text, button):   # (a screen reader reads it aloud every time)
            line.toon(text, "let_op", knop=button, actie=self.repair_names, seconden=0)

    def repair_names(self) -> None:
        if self.klus and self.klus.isRunning():
            self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien).",
                                "One moment: something is still busy (copying or deleting)."), "let_op")
            self.damaged.changed.emit()   # (the button hid its line)
            return
        job = self.klus = RepairNames(*self.names_place())
        self._repairing = True
        self.follow_names_job(job, t("Namen herstellen…", "Repairing names…"))
        job.klaar.connect(lambda _done, error: self.names_repaired(job, error))
        job.start()

    def follow_names_job(self, job: Klus, text: str) -> None:
        """Say what is going on, with Stop. Most of the time it is done before you could read that."""
        def stop() -> None:
            job.stop()
            if job.gestopt:
                self.melding.toon(t("Stoppen…", "Stopping…"), seconden=0)

        def busy() -> None:
            if job.isRunning() and not job.gestopt:
                self.melding.toon(text, knop=t("Stoppen", "Stop"), actie=stop, seconden=0)

        clock = QTimer(job)
        clock.setSingleShot(True)
        clock.timeout.connect(busy)
        clock.start(500)

    def names_repaired(self, job: RepairNames, error: str) -> None:
        self._repairing = False
        if error:   # the job itself went wrong (thread_run)
            job.achter.append((job.doelmap, job.doelmap.name, error))
        text = repaired_text(job)
        if text:
            self.melding.toon(text, "goed" if not job.achter and not job.gestopt else "let_op",
                              knop=t("Ongedaan maken", "Undo") if job.placed else "", actie=self.ongedaan if job.placed else None,
                              seconden=0 if job.achter else 10)
        else:
            self.melding.hide()   # they were gone already
        self.look_names()
        self.damaged.changed.emit()


def can_repair(folder: Path) -> bool:
    return allowed(folder, os.W_OK | os.X_OK)
