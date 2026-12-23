"""BugOS: reading from a drive for a window, in threads of its own (Reader)."""

from __future__ import annotations

import threading

from bugos_base import log_error
from PySide6.QtCore import QObject, Qt, Signal

PATIENCE = 0.15     # seconds that a window waits for a drive: one that works answers much sooner


class Reader(QObject):
    """Reads from a drive for the window, in threads of its own. A drive can be slow, and a network drive that is off does
    not answer at all: the window would stand still with it, for good (B566). Nothing waits for these threads, also not
    when the program ends."""
    _answered = Signal(object, object, object)

    def __init__(self, window: QObject):
        super().__init__(window)
        self._answered.connect(self._late, Qt.ConnectionType.QueuedConnection)

    def ask(self, work, then, patience: float = 0.0, later=None) -> None:
        """then(work()) in the thread of the window. An answer within so many seconds of patience is there when ask()
        returns, so that nothing flickers with a drive that works. Otherwise the window goes on, and it comes later;
        later() is called after it then, to show again what was shown without it."""
        lock, ready, answer, went_on = threading.Lock(), threading.Event(), [], []

        def read() -> None:
            try:
                result = work()
            except Exception:   # noqa: BLE001  (in the journal; the window hears None)
                log_error("reading a file for the window went wrong")
                result = None
            with lock:
                answer.append(result)
            ready.set()
            if went_on:
                try:
                    self._answered.emit(then, result, later)
                except RuntimeError:   # the window is closed
                    pass

        if not patience:
            went_on.append(True)
        threading.Thread(target=read, daemon=True, name="bugos-read").start()
        if not patience:
            return
        ready.wait(patience)
        with lock:
            if not answer:
                went_on.append(True)
                return
        then(answer[0])

    def _late(self, then, result, later) -> None:
        then(result)
        if later is not None:
            later()
