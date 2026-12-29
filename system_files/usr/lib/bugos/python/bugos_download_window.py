"""BugOS: the one window that installs a downloaded app instead of only extracting it (Beta).

Opening code-stable-x64-1797643138.tar.gz used to show what is in the archive and nothing more. Now BugOS sees it is
Visual Studio Code (bugos_download_apps.recognise) and asks first:

    Install Visual Studio Code                                         [Beta]
    Installs from the Store and gets updates automatically.
                                     [Extract only]  [Cancel]  [Install]

Install puts the app in the Store's install queue (bugos-store --install, the same as bugos-exe's offer and Steam
from Welcome) and follows it (bugos_store_request). When it is done, the window offers to delete the download
("Delete the download (348 MB)", on by default; the file goes to the trash). An app the Store installs from its
vendor ('direct' in store.json) opens on its Store page instead. "Extract only" (or "Install from file" for a .deb or
.rpm, "Use this file" for an AppImage) goes on with what that file type normally does.

An archive that is not a known app but holds a Linux program gets the same window with "Install": BugOS extracts it
into ~/.local/share/bugos/apps/<name>/ and puts it in Start (bugos_download_apps.install_archive).

Used in three ways:
  - in the same process: bugos-uitpakken and bugos-appimage make a DownloadWindow and wait for 'finished';
  - /usr/libexec/bugos-download-app <file>: the notification of the downloads watcher; the fallback runs the file
    type's own program with BUGOS_DOWNLOAD_OFFERED=1, so it does not ask again;
  - /usr/libexec/bugos-download-app --ask <file>: bugos-package (bash). Exit 0: handled (installed, or you chose
    Cancel); 10: go on with the file; 11: not a known app; 3: no screen.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import bugos_base
import bugos_download_apps as dl
import bugos_files_silent as silent
import bugos_store_request as store_request
from bugos_ui import IcoonChip, Knop, TitleBar, label, t
from PySide6.QtCore import QFile, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

POLL_MS = 1000
STORE_START_TIMEOUT = 120   # seconds without any state from the Store: it did not start
EXIT_HANDLED, EXIT_FALLBACK, EXIT_UNKNOWN, EXIT_NO_SCREEN = 0, 10, 11, 3
OFFERED = "BUGOS_DOWNLOAD_OFFERED"


def already_offered() -> bool:
    """This file came through the download window already ('Extract only'): do not ask again."""
    return os.environ.get(OFFERED) == "1"


def fallback_for(path: Path) -> str:
    """What the file type normally does: 'extract' (Archives), 'package' (.deb/.rpm) or 'appimage'."""
    k = dl.kind(path)
    return {"deb": "package", "rpm": "package", "appimage": "appimage"}.get(k, "extract")


def fallback_label(fallback: str) -> str:
    return {"package": t("Installeren vanuit bestand", "Install from file"),
            "appimage": t("Dit bestand gebruiken", "Use this file")}.get(fallback,
                                                                         t("Alleen uitpakken", "Extract only"))


def fallback_command(fallback: str, path: Path) -> list[str]:
    program = {"package": "bugos-package", "appimage": "bugos-appimage"}.get(fallback, "bugos-uitpakken")
    return [program, str(path)]


def delete_download(path: Path) -> bool:
    """The download to the trash (like Delete in Files); where there is no trash (a USB stick), removed."""
    if not silent.is_file(path):
        return False
    try:
        moved = QFile.moveToTrash(str(path))
        if (moved[0] if isinstance(moved, tuple) else bool(moved)) and not path.exists():
            return True
    except (OSError, RuntimeError, TypeError):
        pass
    if not path.exists():
        return True
    try:
        path.unlink()
        return True
    except OSError as e:
        print(f"bugos-download-app: could not delete {path.name}: {e}", file=sys.stderr)
        return False


class _Extract(QThread):
    """install_archive on a thread: total(bytes), progress(done_bytes), done(result dict) or failed(why)."""

    total = Signal(object)         # (object: an int of Qt ends at 2 GB)
    progress = Signal(object)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.path = path
        self.stopping = False

    @bugos_base.thread_run
    def run(self) -> None:
        try:
            result = dl.install_archive(self.path, progress=lambda n, _name: self.progress.emit(n),
                                        stop=lambda: self.stopping, total=self.total.emit)
        except dl.InstallError as e:
            self.failed.emit(e.why)
            return
        except Exception as e:  # noqa: BLE001  never a crash in the user's face; the reason goes to the journal
            print(f"bugos-download-app: install failed: {e!r}", file=sys.stderr)
            self.failed.emit("failed")
            return
        self.done.emit(result)


class DownloadWindow(QWidget):
    """finished(choice): 'fallback' (go on with the file as usual), 'done' (installed or opened) or 'cancel'.

    app: the known app (Store) or None for a program archive (program=True). fallback: see fallback_for()."""

    finished = Signal(str)

    def __init__(self, path: Path, app: dl.DownloadApp | None, fallback: str = "extract", program_name: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        if parent is not None:
            self.setWindowFlag(Qt.WindowType.Window, True)
            self.setWindowModality(Qt.WindowModality.WindowModal)
        self.path = Path(path)
        self.app = app
        self.fallback = fallback
        self.name = app.display if app is not None else (program_name or dl.name_from_archive(path))
        self.mode = "confirm"
        self.desktop: Path | None = None   # the starter to open when it is done
        self.thread: _Extract | None = None
        self.total = 0
        self._waited = 0
        self._ended = False
        found = silent.ask(self.path)
        self.size = found.st_size if isinstance(found, os.stat_result) else 0
        self.setWindowTitle(t("App installeren", "Install app"))
        self.setMinimumWidth(480)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.titlebar = TitleBar(line=False, buttons=("min", "close"), title_only=True)
        self.titlebar.set_title(self.windowTitle())
        outer.addWidget(self.titlebar)
        body = QWidget()
        outer.addWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 8, 24, 20)
        lay.setSpacing(12)
        self.top = QHBoxLayout()
        self.top.setSpacing(16)
        self.chip = IcoonChip("lijn:doos", "neutraal", 44, vol=False)
        self.top.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.heading = label("", "kop2")
        head.addWidget(self.heading, 0, Qt.AlignmentFlag.AlignVCenter)
        from bugos_settings_onderdelen import BetaBadge
        self.beta = BetaBadge()
        head.addWidget(self.beta, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        self.detail = label("", "sub")
        texts.addLayout(head)
        texts.addWidget(self.detail)
        self.top.addLayout(texts, 1)
        lay.addLayout(self.top)
        self.bar = QProgressBar()
        self.bar.setObjectName("dun")
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName(t("Voortgang", "Progress"))
        self.bar.hide()
        lay.addWidget(self.bar)
        self.check = QCheckBox("")
        self.check.hide()
        lay.addWidget(self.check)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.secondary = Knop("", "stil")
        self.secondary.clicked.connect(self._secondary)
        self.cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        self.cancel.clicked.connect(self._cancel)
        self.primary = Knop("", "hoofd")
        self.primary.clicked.connect(self._primary)
        for b in (self.secondary, self.cancel, self.primary):
            buttons.addWidget(b)
        lay.addLayout(buttons)
        self.timer = QTimer(self, interval=POLL_MS)
        self.timer.timeout.connect(self._poll)
        self._confirm()

    # ------------------------------------------------------------------------------------------------ states ---
    def _texts(self, heading: str, detail: str) -> None:
        self.heading.setText(heading)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))

    def _buttons(self, primary: str, secondary: str = "", cancel: str = "") -> None:
        self.primary.setText(primary)
        self.primary.setVisible(bool(primary))
        self.secondary.setText(secondary)
        self.secondary.setVisible(bool(secondary))
        self.cancel.setText(cancel)
        self.cancel.setVisible(bool(cancel))
        if primary:
            self.primary.setDefault(True)
            self.primary.setFocus()

    def _chip(self, icon: str, tint: str, full: bool = True) -> None:
        old, self.chip = self.chip, IcoonChip(icon, tint, 44, vol=full)
        self.top.replaceWidget(old, self.chip)
        old.hide()
        old.deleteLater()

    def _confirm(self) -> None:
        self.mode = "confirm"
        if self.app is not None:
            self.desktop = dl.installed_desktop(self.app.id)
            if self.desktop is not None:
                self._installed(already=True)
                return
            self._texts(t("{} installeren", "Install {}").format(self.name),
                        t("Installeert vanuit de Winkel en krijgt vanzelf updates.",
                          "Installs from the Store and gets updates automatically."))
        else:
            self._texts(t("{} installeren", "Install {}").format(self.name),
                        t("Zet het programma in Start.", "Adds the program to Start."))
        self._buttons(t("Installeren", "Install"), fallback_label(self.fallback), t("Annuleren", "Cancel"))

    def _working(self, heading: str) -> None:
        self.mode = "working"
        self._texts(heading, "")
        self.check.hide()
        self.bar.show()
        self._buttons("", "", "")

    def _installed(self, already: bool = False) -> None:
        self.mode = "done"
        self.timer.stop()
        self._chip("vink", "groen")
        self.bar.hide()
        self._texts(t("{} is al geïnstalleerd", "{} is already installed").format(self.name) if already else
                    t("{} is geïnstalleerd", "{} is installed").format(self.name), "")
        if silent.is_file(self.path):
            size = f" ({dl.size_text(self.size)})" if self.size else ""
            self.check.setText(t("De download verwijderen{}", "Delete the download{}").format(size))
            self.check.setChecked(True)
            self.check.show()
        self._buttons(t("Openen", "Open") if self.desktop is not None else t("Klaar", "Done"),
                      fallback_label(self.fallback) if already else "",
                      t("Klaar", "Done") if self.desktop is not None else "")

    def _failed(self, detail: str = "") -> None:
        self.mode = "error"
        self.timer.stop()
        self._chip("uitroep", "rood")
        self.bar.hide()
        self.check.hide()
        self._texts(t("Kan {} niet installeren", "Couldn't install {}").format(self.name), detail)
        self._buttons(t("Sluiten", "Close"), fallback_label(self.fallback), "")

    # -------------------------------------------------------------------------------------------- behaviour ---
    def _primary(self) -> None:
        if self.mode == "confirm":
            self.install()
        elif self.mode == "done":
            self._finish_done(open_app=self.desktop is not None)
        elif self.mode == "error":
            self._end("cancel")

    def _secondary(self) -> None:
        if self.mode in ("confirm", "error", "done"):
            self._end("fallback")

    def _cancel(self) -> None:
        if self.mode == "done":
            self._finish_done(open_app=False)
        else:
            self._end("cancel")

    def _finish_done(self, open_app: bool) -> None:
        if not self.check.isHidden() and self.check.isChecked():
            delete_download(self.path)
        if open_app and self.desktop is not None:
            # Like the start menu: the starter itself (kioclient on KDE, else gio).
            if shutil.which("kioclient"):
                bugos_base.start("kioclient", "exec", str(self.desktop))
            else:
                bugos_base.start("gio", "launch", str(self.desktop))
        self._end("done")

    def install(self) -> None:
        if self.app is None:
            self._install_program()
            return
        if dl.store_way(self.app.id) == "page":
            # Installed by the Store from the vendor: its page has the Install button and says what it needs.
            bugos_base.start("bugos-store", f"appstream://{self.app.id}")
            self._end("done")
            return
        store_request.clear_state(self.app.id)
        if not bugos_base.start("bugos-store", "--install", self.app.id):
            self._failed(t("De Winkel kon niet starten.", "The Store couldn't start."))
            return
        print(f"bugos-download-app: {self.path.name}: asked the Store for {self.app.id}", file=sys.stderr)
        self._working(t("{} installeren…", "Installing {}…").format(self.name))
        self.bar.setRange(0, 0)
        self._waited = 0
        self.timer.start()

    def _poll(self) -> None:
        """Follow the Store's queue for this app."""
        if self.app is None:
            return
        state = store_request.read_state(self.app.id)
        if state == "done":
            self.desktop = dl.installed_desktop(self.app.id)
            self._installed()
        elif state == "failed":
            self._failed(t("Kijk in de Winkel bij Downloads.", "See Downloads in the Store."))
        elif state == "cancelled":
            self._end("cancel")
        elif state == "queued":
            self.detail.setText(t("In de wachtrij", "Queued"))
            self.detail.show()
        elif state == "running":
            self.detail.hide()
        else:
            self._waited += POLL_MS
            if self._waited >= STORE_START_TIMEOUT * 1000:
                self._failed(t("De Winkel reageert niet.", "The Store isn't responding."))

    def _install_program(self) -> None:
        self._working(t("{} installeren…", "Installing {}…").format(self.name))
        self.bar.setRange(0, 0)      # until the archive has been read (_size)
        self.thread = _Extract(self.path, self)
        self.thread.total.connect(self._size)
        self.thread.progress.connect(self._progress)
        self.thread.done.connect(self._program_done)
        self.thread.failed.connect(self._program_failed)
        self.thread.start()

    def _size(self, total: int) -> None:
        self.total = total
        self.bar.setRange(0, 1000 if total else 0)
        self.bar.setValue(0)

    def _progress(self, n: int) -> None:
        if self.total:
            self.bar.setValue(min(1000, int(n * 1000 / self.total)))

    def _program_done(self, result: dict) -> None:
        self.name = result["name"]
        self.desktop = result["starter"]
        self._installed()
        self._texts(self.heading.text(), dl.kept_text(result["kept"]))

    def _program_failed(self, why: str) -> None:
        if why == "stopped":
            self._end("cancel")
            return
        self._failed({
            "no-program": t("Er zit geen programma in om te starten.", "There's no program in it to start."),
            "space": t("Er is niet genoeg ruimte op de schijf.", "There isn't enough disk space."),
        }.get(why, ""))

    def _end(self, choice: str) -> None:
        if self._ended:
            return
        self._ended = True
        self.timer.stop()
        print(f"bugos-download-app: {self.path.name}: {choice}", file=sys.stderr)
        self.hide()
        self.finished.emit(choice)

    def closeEvent(self, e) -> None:  # noqa: N802
        if self.mode == "working" and self.thread is not None and self.thread.isRunning():
            self.thread.stopping = True   # the extraction stops and cleans up; nothing half-installed stays
            self.thread.wait(1000 if silent.silent([self.path], patience=silent.PATIENCE) else 10000)
        if not self._ended:
            # Closing the window while the Store installs: the Store goes on, the window just goes.
            self._ended = True
            self.timer.stop()
            self.finished.emit("cancel")
        super().closeEvent(e)

    def cannot_stop(self) -> bool:
        """It still waits for a drive that does not answer (see bugos_ui.uitvoeren)."""
        return self.thread is not None and self.thread.isRunning()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key.Key_Escape and self.mode != "working":
            self.close()
            return
        super().keyPressEvent(e)


def known_app(path: Path) -> dl.DownloadApp | None:
    """The known app that this file is the download of. The name says that: a drive that can be silent is only asked about such a file."""
    app = dl.recognise(path)
    return app if app is not None and silent.is_file(path) else None


def offer_for(path: Path) -> dl.DownloadApp | None:
    """The known app to offer for this file, or None (also when the file came through the window already)."""
    return None if already_offered() else known_app(path)


def run_fallback(fallback: str, path: Path) -> int:
    """Go on with the file as its type normally does, without asking again (BUGOS_DOWNLOAD_OFFERED=1)."""
    os.environ[OFFERED] = "1"
    cmd = fallback_command(fallback, path)
    try:
        os.execvp(cmd[0], cmd)
    except OSError as e:
        print(f"bugos-download-app: could not start {cmd[0]}: {e}", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    """/usr/libexec/bugos-download-app [--ask] <file>"""
    args = argv[1:]
    ask = bool(args) and args[0] == "--ask"
    if ask:
        args = args[1:]
    if len(args) != 1:
        print("Usage: bugos-download-app [--ask] <file>", file=sys.stderr)
        return 2
    path = Path(args[0]).absolute()
    app = known_app(path)
    fallback = fallback_for(path)
    if app is None:
        if ask:
            return EXIT_UNKNOWN
        return run_fallback(fallback, path)
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return EXIT_NO_SCREEN if ask else run_fallback(fallback, path)
    from bugos_ui import maak_app, uitvoeren
    qapp = maak_app("bugos-download-app", "bugos-store", argv[:1])
    window = DownloadWindow(path, app, fallback)
    choice = {"value": "cancel"}

    def finished(c: str) -> None:
        choice["value"] = c
        qapp.quit()

    window.finished.connect(finished)
    uitvoeren(qapp, window)
    if choice["value"] == "fallback":
        return EXIT_FALLBACK if ask else run_fallback(fallback, path)
    return EXIT_HANDLED
