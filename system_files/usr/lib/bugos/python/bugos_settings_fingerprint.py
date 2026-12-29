"""Settings > Sign-in options > Ways to sign in > Fingerprint (Beta): the card on the page and the Set up dialog.
The backend (fprintd over D-Bus) and where a finger is accepted (lock screen, sudo, password prompts) are in
bugos_fingerprint."""

from __future__ import annotations

import bugos_fingerprint as fp
from bugos_ui import Knop, Rij, label, px, t, vraag_ja
from bugos_settings_onderdelen import beta_row, log_hidden, op_achtergrond, run_dialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

try:
    from bugos_ui import LIJN
    LIJN.setdefault("vingerafdruk", '<path d="M7.5 18.5c1-2 1.5-4 1.5-6.5a3 3 0 0 1 6 0c0 2.5-.3 4.8-1 7"/>'
                                    '<path d="M4.5 15.5c.6-1.2 1-2.3 1-3.5a6.5 6.5 0 0 1 11-4.7"/>'
                                    '<path d="M18.3 10c.2.6.2 1.3.2 2 0 3-.5 5.5-1.5 7.5"/><path d="M12 12c0 3-.6 5.8-2 8"/>')
except ImportError:
    pass


class FingerprintSection:
    """The Ways to sign in card on Sign-in options: the Fingerprint row (Set up / Add a finger) and a row per
    finger with Remove. The card and its heading are hidden when there is no reader (the journal says why)."""

    def __init__(self, page):
        self.page = page
        self.state: dict = {}
        self.card = page.kaart(t("Manieren om in te loggen", "Ways to sign in"))
        self.heading = page.lay.itemAt(page.lay.indexOf(self.card) - 1).widget()
        self.setup = Knop(t("Instellen", "Set up"), "gewoon", "lijn:handig")
        self.setup.clicked.connect(lambda _c=False: self.enroll())
        self.row = beta_row(Rij("vingerafdruk", t("Vingerafdruk", "Fingerprint"),
                                t("Ontgrendel het scherm en bevestig wijzigingen met je vinger",
                                  "Unlock the screen and confirm changes with your finger"), self.setup),
                            "inloggen", "fingerprint")
        self.card.voeg(self.row)
        self.finger_rows: dict[str, Rij] = {}
        self.show(False)

    def show(self, on: bool) -> None:
        self.card.setVisible(on)
        self.heading.setVisible(on)

    def refresh(self) -> None:
        op_achtergrond(self.page, fp.read_state, self.fill)

    def fill(self, state) -> None:
        if not isinstance(state, dict):
            return
        self.state = state
        if not state.get("device"):
            log_hidden("Sign-in options > Fingerprint", state.get("why") or "no fingerprint reader")
            self.show(False)
            return
        self.show(True)
        for r in self.finger_rows.values():
            self.card.lay.removeWidget(r)
            r.deleteLater()
        self.finger_rows = {}
        fingers = [f for f, _nl, _en in fp.FINGERS if f in state["fingers"]]
        fingers += [f for f in state["fingers"] if f not in fingers]
        for f in fingers:
            remove = Knop(t("Verwijderen", "Remove"), "stil", "lijn:prullenbak")
            remove.setAccessibleDescription(fp.finger_name(f))
            remove.clicked.connect(lambda _c=False, f=f: self.remove(f))
            r = Rij("vink", fp.finger_name(f), "", remove)
            r.finger = f
            self.card.voeg(r)
            self.finger_rows[f] = r
        free = fp.next_finger(state["fingers"])
        self.setup.setText(t("Vinger toevoegen", "Add a finger") if fingers else t("Instellen", "Set up"))
        self.setup.setVisible(free is not None)

    def enroll(self) -> None:
        finger = fp.next_finger(self.state.get("fingers", []))
        if not self.state.get("device") or finger is None:
            return
        d = FingerprintDialog(self.page, self.state["device"], finger, self.state.get("stages", 0),
                              self.state.get("scan", "press"))
        run_dialog(d)
        self.refresh()

    def remove(self, finger: str) -> None:
        name = fp.finger_name(finger)
        if not vraag_ja(self.page, t("Vingerafdruk verwijderen?", "Remove fingerprint?"),
                        t("{} ontgrendelt het scherm dan niet meer.", "{} will no longer unlock the screen.").format(name),
                        t("Verwijderen", "Remove"), enter_is_nee=True):
            return
        path = self.state.get("device")

        def done(result) -> None:
            ok, err = result if isinstance(result, tuple) else (False, "")
            if not ok:
                self.page.melding.toon(fp.claim_error_text(err) if err in ("AlreadyInUse", "PermissionDenied") else
                                       t("Kan de vingerafdruk niet verwijderen.", "Couldn't remove the fingerprint."),
                                       "fout")
            self.refresh()
        op_achtergrond(self.page, lambda: fp.delete(path, finger), done)


class FingerprintDialog(QDialog):
    """Set up one finger: touch the reader until the bar is full. Live progress from fprintd's EnrollStatus."""

    def __init__(self, parent: QWidget | None, path: str, finger: str, stages: int, scan: str):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle(t("Vingerafdruk instellen", "Set up fingerprint"))
        self.result_ok = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(12)
        icon = QLabel()
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from bugos_ui import lijn_icoon, zet_label_icoon
        zet_label_icoon(icon, lijn_icoon("vingerafdruk", "accent", 64, gekozen=None), 64)
        lay.addWidget(icon)
        self.title = label(fp.finger_name(finger), "kop2")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title)
        first = t("Raak de vingerafdruklezer aan met je {}.", "Touch the fingerprint reader with your {}.") \
            if scan != "swipe" else t("Haal je {} over de vingerafdruklezer.", "Swipe your {} over the fingerprint reader.")
        self.message = label(first.format(fp.finger_name(finger).lower()))
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.message)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, max(int(stages or 0), 0))   # 0..0: busy, when fprintd does not say how many
        self.bar.setValue(0)
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel_button = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        self.cancel_button.clicked.connect(self.reject)
        self.done_button = Knop(t("Klaar", "Done"), "hoofd", "lijn:vink")
        self.done_button.clicked.connect(self.accept)
        self.done_button.hide()
        row.addWidget(self.cancel_button)
        row.addWidget(self.done_button)
        lay.addLayout(row)
        self.setMinimumWidth(px(440))
        self.enrollment = fp.Enrollment(path, finger, stages, scan, self)
        self.enrollment.progress.connect(self.on_progress)
        self.enrollment.finished.connect(self.on_finished)
        self.enrollment.start()

    def on_progress(self, done: int, stages: int, text: str) -> None:
        if stages:
            self.bar.setRange(0, stages)
            self.bar.setValue(min(done, stages))
        self.message.setText(text)

    def on_finished(self, ok: bool, text: str) -> None:
        self.result_ok = ok
        self.message.setText(text)
        if ok:
            self.bar.setRange(0, max(self.bar.maximum(), 1))
            self.bar.setValue(self.bar.maximum())
        self.cancel_button.hide()
        self.done_button.show()
        self.done_button.setFocus()

    def reject(self) -> None:  # noqa: D102  (Cancel, Esc, the window's close button)
        self.enrollment.cancel()
        super().reject()

    def accept(self) -> None:  # noqa: D102
        self.enrollment.cancel()
        super().accept()

