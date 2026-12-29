"""BugOS: the one calm window for installing or uninstalling a Windows program.

Installing a Windows program used to open a stack of windows and notifications: a busy window to prepare Wine, the
installer, "starting slowly", "installed, open it now?" and Wine's own windows. Now there is one window with one
progress bar and three plain stages (Preparing, Installing <name>, Adding to Start), the same for removing a program
(Removing <name>, Cleaning up). It ends with "Open" or "Done"; an error is one short line (the details are in the
journal and ~/.cache/bugos/exe.log). Only the program's own installer can show a window of its own, and only when it
really needs input.

Two ways to drive it:
  - in the same process (bugos-windows uninstall): make an InstallWindow and call its methods;
  - from a shell script (bugos-exe), through /usr/libexec/bugos-install-window: one command per line on stdin,
    fields separated by a tab; an answer is one line on stdout.

        title <text>                              the window title
        confirm <heading> <detail> <primary> [<secondary>] [<checkbox>]
                                                  -> install | custom | cancel  (custom: the secondary button;
                                                     with a checkbox: 'install checked' when it is ticked)
        stage <1|2|3> <label>                     the stage, the bar moves on
        note <text>                               a second, quieter line under the stage ('' clears it)
        done <heading> <detail> [<open label>]    -> open | done
        error <heading> <detail> [<action label>] -> action | done  (action: the extra button, e.g. 'Run in
                                                     Windows' when the Windows VM is set up)
        quit                                      close the window

Closing the window while it works only minimises it: the work goes on, and it comes back at the end.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QObject, QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from bugos_ui import IcoonChip, Knop, TitleBar, label, t

STAGE_START = {1: 4, 2: 30, 3: 86}   # where the bar is when a stage begins (of 100)
STAGE_END = {1: 28, 2: 84, 3: 98}    # it creeps towards this while the stage runs


class InstallWindow(QWidget):
    """answered(text): the user's choice (see the module docstring)."""

    answered = Signal(str)

    def __init__(self, title: str = ""):
        super().__init__()
        self.setWindowTitle(title or t("Windows-programma", "Windows program"))
        self.setMinimumWidth(460)
        self.mode = "start"
        self._stage = 0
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
        top = self.top = QHBoxLayout()
        top.setSpacing(16)
        self.chip = IcoonChip("bugos-exe", "neutraal", 44, vol=False)
        top.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self.heading = label("", "kop2")
        self.detail = label("", "sub")
        texts.addWidget(self.heading)
        texts.addWidget(self.detail)
        top.addLayout(texts, 1)
        lay.addLayout(top)
        self.check = QCheckBox("")
        self.check.hide()
        lay.addWidget(self.check)
        self.bar = QProgressBar()
        self.bar.setObjectName("dun")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.note = label("", "klein")
        self.note.hide()
        lay.addWidget(self.note)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.secondary = Knop("", "stil")
        self.secondary.clicked.connect(lambda: self._answer("custom" if self.mode == "confirm" else "done"))
        self.cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        self.cancel.clicked.connect(lambda: self._answer("cancel" if self.mode == "confirm" else "done"))
        self.primary = Knop("", "hoofd")
        self.primary.clicked.connect(self._primary)
        for b in (self.secondary, self.cancel, self.primary):
            b.hide()
            buttons.addWidget(b)
        lay.addLayout(buttons)
        self._creep = QTimer(self)
        self._creep.timeout.connect(self._step)
        self._creep.start(700)

    # ----------------------------------------------------------------------------------------------- states ---
    def set_title(self, title: str) -> None:
        self.setWindowTitle(title)
        self.titlebar.set_title(title)

    def _texts(self, heading: str, detail: str) -> None:
        self.heading.setText(heading)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))

    def confirm(self, heading: str, detail: str, primary: str, secondary: str = "", checkbox: str = "") -> None:
        self.mode = "confirm"
        self._texts(heading, detail)
        self.check.setText(checkbox)
        self.check.setChecked(False)
        self.check.setVisible(bool(checkbox))
        self.bar.hide()
        self.note.hide()
        self.primary.setText(primary)
        self.secondary.setText(secondary)
        self.secondary.setVisible(bool(secondary))
        self.cancel.setText(t("Annuleren", "Cancel"))
        self.cancel.show()
        self.primary.show()
        self.primary.setDefault(True)
        self.primary.setFocus()
        self._bring_back()

    def stage(self, n: int, text: str) -> None:
        self.mode = "working"
        self._stage = n
        self.check.hide()
        self.bar.show()
        self.bar.setValue(max(self.bar.value(), STAGE_START.get(n, 0)))
        # The stage is the heading while it works ('Installing "Notepad++"'): the question is answered.
        self._texts(text, "")
        for b in (self.secondary, self.cancel, self.primary):
            b.hide()

    def set_note(self, text: str) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def finish(self, heading: str, detail: str = "", open_label: str = "") -> None:
        self.mode = "done"
        self._end(heading, detail, "vink", "groen")
        self.bar.setValue(100)
        self.primary.setText(open_label or t("Klaar", "Done"))
        self.primary.show()
        if open_label:
            self.secondary.setText(t("Klaar", "Done"))
            self.secondary.show()
        self.primary.setDefault(True)
        self.primary.setFocus()

    def fail(self, heading: str, detail: str = "", action: str = "") -> None:
        """An error in one line; with an action label, that button next to Close (answer 'action')."""
        self.mode = "error"
        self._end(heading, detail, "uitroep", "rood")
        self.primary.setText(action or t("Sluiten", "Close"))
        self.primary.show()
        if action:
            self.secondary.setText(t("Sluiten", "Close"))
            self.secondary.show()
        self.primary.setDefault(True)
        self.primary.setFocus()

    def _end(self, heading: str, detail: str, sign: str, tint: str) -> None:
        self._creep.stop()
        self._texts(heading, detail)
        self.note.hide()
        self.bar.setVisible(self.mode == "done")
        self.cancel.hide()
        self.secondary.hide()
        self.check.hide()
        old, self.chip = self.chip, IcoonChip(sign, tint, 44)
        self.top.replaceWidget(old, self.chip)
        old.hide()
        old.deleteLater()
        self._bring_back()

    def _bring_back(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    # -------------------------------------------------------------------------------------------- behaviour ---
    def _step(self) -> None:
        """Keep the bar alive while a stage runs: a small step towards the end of the stage, slower as it nears it
        (Wine does not say how far an installer is)."""
        if self.mode != "working" or self._stage not in STAGE_END:
            return
        end = STAGE_END[self._stage]
        v = self.bar.value()
        if v < end:
            self.bar.setValue(v + max(1, (end - v) // 12) if end - v > 1 else v)

    def _primary(self) -> None:
        if self.mode == "confirm":
            self._answer("install checked" if not self.check.isHidden() and self.check.isChecked() else "install")
        elif self.mode == "done" and not self.secondary.isHidden():
            self._answer("open")
        elif self.mode == "error" and not self.secondary.isHidden():
            self._answer("action")
        else:
            self._answer("done")

    def _answer(self, text: str) -> None:
        if self.mode in ("confirm", "done", "error"):
            self.mode = "answered" if self.mode != "confirm" else "start"
            self.answered.emit(text)

    def closeEvent(self, e) -> None:  # noqa: N802
        if self.mode == "working":
            e.ignore()
            self.showMinimized()   # the work goes on; the window comes back at the end
            return
        if self.mode == "confirm":
            self._answer("cancel")
        elif self.mode in ("done", "error"):
            self._answer("done")
        super().closeEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key.Key_Escape and self.mode in ("confirm", "done", "error"):
            self.close()
            return
        super().keyPressEvent(e)


class StdinDriver(QObject):
    """Reads the commands of a shell script from stdin and writes the answers to stdout (see the docstring)."""

    def __init__(self, window: InstallWindow, app):
        super().__init__()
        self.window, self.app = window, app
        self.buffer = b""
        self.waiting = False
        self.eof = False
        window.answered.connect(self.answer)
        self.notifier = QSocketNotifier(sys.stdin.fileno(), QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.read)

    def answer(self, text: str) -> None:
        if self.waiting:
            self.waiting = False
            try:
                sys.stdout.write(text + "\n")
                sys.stdout.flush()
            except OSError:
                self.app.exit(0)
                return
            self.run()   # the commands that came in while the window waited for this answer

    def read(self, *_args) -> None:
        try:
            data = os.read(sys.stdin.fileno(), 65536)
        except OSError:
            data = b""
        if not data:
            self.notifier.setEnabled(False)
            self.eof = True
        self.buffer += data
        self.run()

    def run(self) -> None:
        """Carry out the commands in order; a question waits for its answer before the next command."""
        while not self.waiting and b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            self.command(line.decode("utf-8", "replace").split("\t"))
        if self.eof and not self.waiting:
            self.app.exit(0)

    def command(self, f: list[str]) -> None:
        w = self.window
        cmd, args = f[0], f[1:] + [""] * 5
        if cmd == "title":
            w.set_title(args[0])
        elif cmd == "confirm":
            self.waiting = True
            w.confirm(args[0], args[1], args[2] or t("Installeren", "Install"), args[3], args[4])
            w.show()
        elif cmd == "stage":
            w.stage(int(args[0]) if args[0].isdigit() else 2, args[1])
            w.show()
        elif cmd == "note":
            w.set_note(args[0])
        elif cmd == "done":
            self.waiting = True
            w.finish(args[0], args[1], args[2])
            w.show()
        elif cmd == "error":
            self.waiting = True
            w.fail(args[0], args[1], args[2])
            w.show()
        elif cmd == "quit":
            self.app.exit(0)


def main(argv: list[str]) -> int:
    from bugos_ui import maak_app
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return 3   # no screen: the script carries on without the window
    app = maak_app("bugos-windows", "bugos-windows", argv[:1])
    window = InstallWindow()
    driver = StdinDriver(window, app)   # noqa: F841  (kept alive while the app runs)
    code = app.exec()
    window.hide()
    window.deleteLater()
    return code
