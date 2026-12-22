"""Fingerprint sign-in (Settings > Login and password > Sign-in options > Fingerprint, Beta): set up a finger with
live progress, list the fingers, remove one.

The backend is fprintd over D-Bus (net.reactivated.Fprint on the system bus), the same calls GNOME Settings and KDE's
own fingerprint page make:
  Manager.GetDefaultDevice -> the reader (error NoSuchDevice: no reader, the row is hidden and the journal says why)
  Device.ListEnrolledFingers('') -> your fingers (error NoEnrolledPrints: none)
  Device.Claim('') -> Device.EnrollStart(finger) -> the EnrollStatus(result, done) signal per touch -> EnrollStop ->
  Device.Release()
  Device.DeleteEnrolledFinger(finger) / DeleteEnrolledFingers2() between Claim and Release
  org.freedesktop.DBus.Properties.Get: num-enroll-stages (how many touches) and scan-type (press or swipe)
Claim, enroll and delete are checked by fprintd's polkit policy (net.reactivated.fprint.device.enroll: allowed for
the user at the computer).

Where the fingerprint is then accepted is set in the image (build_files/build.sh, 'Fingerprint'): authselect's
with-fingerprint feature puts pam_fprintd in system-auth (sudo, polkit password prompts) and the kde-fingerprint PAM
service lets the lock screen take a finger next to the password. Not at the login screen after a restart: SDDM uses
password-auth, which has no fingerprint (Fedora's choice too), because only the password unlocks your keyring and a
fingerprint at that prompt would hold up a typed password.

BUGOS_FPRINT_BUS=session: use the session bus (tools/test_fingerprint.py runs a fake fprintd there). Settings' sample
mode (bugos_config.VOORBEELD) has a sample reader and a simulated enrollment, for pictures and the settings index.
"""

from __future__ import annotations

import os

from bugos_base import dbus_reply, t
from PySide6.QtCore import QObject, QTimer, Signal, Slot

SERVICE = "net.reactivated.Fprint"
MANAGER_PATH = "/net/reactivated/Fprint/Manager"
MANAGER = "net.reactivated.Fprint.Manager"
DEVICE = "net.reactivated.Fprint.Device"
ERROR = "net.reactivated.Fprint.Error."
CALL_TIMEOUT_MS = 600_000   # Claim, EnrollStart and delete can wait for a password window (B145)

# fprintd's finger names, in the order BugOS suggests them (the first one not set up yet is used).
FINGERS = [
    ("right-index-finger", "Rechterwijsvinger", "Right index finger"),
    ("left-index-finger", "Linkerwijsvinger", "Left index finger"),
    ("right-thumb", "Rechterduim", "Right thumb"),
    ("left-thumb", "Linkerduim", "Left thumb"),
    ("right-middle-finger", "Rechtermiddelvinger", "Right middle finger"),
    ("left-middle-finger", "Linkermiddelvinger", "Left middle finger"),
    ("right-ring-finger", "Rechterringvinger", "Right ring finger"),
    ("left-ring-finger", "Linkerringvinger", "Left ring finger"),
    ("right-little-finger", "Rechterpink", "Right little finger"),
    ("left-little-finger", "Linkerpink", "Left little finger"),
]
FINGER_NAMES = {k: (nl, en) for k, nl, en in FINGERS}


def finger_name(finger: str) -> str:
    nl, en = FINGER_NAMES.get(finger, (finger, finger))
    return t(nl, en)


def next_finger(enrolled: list[str]) -> str | None:
    return next((k for k, _nl, _en in FINGERS if k not in enrolled), None)


def preview() -> bool:
    import bugos_config
    return bool(bugos_config.VOORBEELD)


# ------------------------------------------------------------------------------------------------- D-Bus ---

def _bus():
    from PySide6.QtDBus import QDBusConnection
    return QDBusConnection.sessionBus() if os.environ.get("BUGOS_FPRINT_BUS") == "session" \
        else QDBusConnection.systemBus()


def call(path: str, interface: str, method: str, *args, timeout: int = CALL_TIMEOUT_MS) -> tuple[bool, list, str]:
    """A D-Bus call to fprintd that waits for the answer: (ok, reply arguments, error name). Object paths come back
    as str, variants as their value. For a worker thread (QDBusConnection is thread-safe); the window goes on meanwhile."""
    from PySide6.QtDBus import QDBusMessage, QDBusObjectPath, QDBusVariant
    msg = QDBusMessage.createMethodCall(SERVICE, path, interface, method)
    if args:
        msg.setArguments(list(args))
    reply = dbus_reply(_bus(), msg, timeout)
    if reply.type() == QDBusMessage.MessageType.ErrorMessage:
        return False, [], reply.errorName() or "error"
    out = []
    for a in reply.arguments():
        if isinstance(a, QDBusObjectPath):
            a = a.path()
        elif isinstance(a, QDBusVariant):
            a = a.variant()
        out.append(a)
    return True, out, ""


def _short(error: str) -> str:
    """'net.reactivated.Fprint.Error.NoSuchDevice' -> 'NoSuchDevice'."""
    return error[len(ERROR):] if error.startswith(ERROR) else error


def read_state() -> dict:
    """The reader and your fingers, for the page (worker thread):
    {'device': path, 'fingers': [...], 'stages': n, 'scan': 'press'|'swipe'} or {'device': None, 'why': text}."""
    if preview():
        return {"device": "/preview", "fingers": list(_PREVIEW["fingers"]), "stages": 5, "scan": "press"}
    ok, out, err = call(MANAGER_PATH, MANAGER, "GetDefaultDevice", timeout=5000)
    if not ok:
        if _short(err) == "NoSuchDevice":
            return {"device": None, "why": "fprintd found no fingerprint reader"}
        if err in ("org.freedesktop.DBus.Error.ServiceUnknown", "org.freedesktop.DBus.Error.NameHasNoOwner"):
            return {"device": None, "why": "fprintd is not installed"}
        return {"device": None, "why": f"fprintd did not answer ({err})"}
    path = str(out[0]) if out else ""
    if not path:
        return {"device": None, "why": "fprintd gave no reader"}
    ok, out, err = call(path, DEVICE, "ListEnrolledFingers", "", timeout=5000)
    fingers = [str(f) for f in (out[0] if ok and out else [])]   # NoEnrolledPrints: none yet
    return {"device": path, "fingers": fingers, "stages": _prop(path, "num-enroll-stages", 0),
            "scan": _prop(path, "scan-type", "press")}


def _prop(path: str, name: str, default):
    ok, out, _err = call(path, "org.freedesktop.DBus.Properties", "Get", DEVICE, name, timeout=5000)
    return out[0] if ok and out else default


def delete(path: str, finger: str | None) -> tuple[bool, str]:
    """Remove one finger (None: all of them). (ok, short error)."""
    if preview():
        _PREVIEW["fingers"] = [f for f in _PREVIEW["fingers"] if finger is not None and f != finger]
        return True, ""
    ok, _o, err = call(path, DEVICE, "Claim", "")
    if not ok:
        return False, _short(err)
    if finger is None:
        ok, _o, err = call(path, DEVICE, "DeleteEnrolledFingers2")
    else:
        ok, _o, err = call(path, DEVICE, "DeleteEnrolledFinger", finger)
    call(path, DEVICE, "Release")
    return ok, _short(err)


# ------------------------------------------------------------------------------------------- enrollment ---
# What one EnrollStatus result means: (done, the line to show). Ongoing results that are no progress keep the count.

def status_text(result: str, scan: str = "press") -> str:
    texts = {
        "enroll-stage-passed": t("Til je vinger op en raak de lezer opnieuw aan.",
                                 "Lift your finger and touch the reader again.") if scan != "swipe" else
        t("Haal je vinger nog een keer over de lezer.", "Swipe your finger again."),
        "enroll-retry-scan": t("Dat lukte niet. Probeer het opnieuw.", "That didn't work. Try again."),
        "enroll-swipe-too-short": t("Te kort. Haal je vinger langzamer over de lezer.",
                                    "Too short. Swipe a bit slower."),
        "enroll-finger-not-centered": t("Leg je vinger midden op de lezer.", "Put your finger in the middle of the reader."),
        "enroll-remove-and-retry": t("Til je vinger op en probeer het opnieuw.", "Lift your finger and try again."),
        "enroll-completed": t("Je vingerafdruk is ingesteld.", "Your fingerprint is set up."),
        "enroll-failed": t("Je vinger kon niet worden gelezen. Probeer het opnieuw.",
                           "Couldn't read your finger. Try again."),
        "enroll-data-full": t("De lezer is vol. Verwijder eerst een vingerafdruk.",
                              "The reader is full. Remove a fingerprint first."),
        "enroll-duplicate": t("Deze vinger is al ingesteld.", "This finger is already set up."),
        "enroll-disconnected": t("De vingerafdruklezer is losgekoppeld.", "The fingerprint reader was disconnected."),
    }
    return texts.get(result, t("Er ging iets mis met de lezer.", "Something went wrong with the reader."))


def claim_error_text(error: str) -> str:
    if error == "AlreadyInUse":
        return t("De lezer wordt door een andere app gebruikt.", "Another app is using the reader.")
    if error == "PermissionDenied":
        return t("Je mag de vingerafdrukken hier niet wijzigen.", "You're not allowed to change fingerprints here.")
    return t("Kan de vingerafdruklezer niet starten.", "Couldn't start the fingerprint reader.")


class Enrollment(QObject):
    """One enrollment: start(), then 'progress' per touch and 'finished' once. cancel() stops it, also while the password
    window of Claim is still open. The D-Bus calls run on a worker thread (Claim and EnrollStart may wait for polkit);
    the EnrollStatus signal arrives here on the GUI thread."""

    progress = Signal(int, int, str)     # touches done, touches needed (0: unknown), the line to show
    finished = Signal(bool, str)         # set up?, the line to show

    def __init__(self, path: str, finger: str, stages: int = 0, scan: str = "press", parent: QObject | None = None):
        super().__init__(parent)
        self.path, self.finger, self.stages, self.scan = path, finger, int(stages or 0), scan
        self.done = 0
        self.running = False
        self.scanning = False        # EnrollStart was answered: from then on _end() stops the scan and gives the reader back
        self.connected = False

    def start(self) -> None:
        from bugos_settings_onderdelen import op_achtergrond
        self.running = True
        if preview():
            self._preview_timer = QTimer(self)
            self._preview_timer.setInterval(350)
            self._preview_timer.timeout.connect(self._preview_tick)
            self._preview_timer.start()
            return
        from PySide6.QtCore import SLOT
        self.connected = _bus().connect(SERVICE, self.path, DEVICE, "EnrollStatus", self,
                                        SLOT("on_status(QString,bool)"))

        def work() -> str:
            ok, _o, err = call(self.path, DEVICE, "Claim", "")
            if not ok:
                return "claim:" + _short(err)
            if self.running:
                ok, _o, err = call(self.path, DEVICE, "EnrollStart", self.finger)
                self.scanning = ok
                if ok and self.running:
                    return ""
                if ok:
                    call(self.path, DEVICE, "EnrollStop")
            call(self.path, DEVICE, "Release")      # refused, or cancelled while this was waiting
            return "" if ok else "start:" + _short(err)
        op_achtergrond(self, work, self._started)

    def _started(self, problem) -> None:
        if problem and self.running:
            self._end(False, claim_error_text(str(problem).split(":", 1)[1]))

    @Slot(str, bool)
    def on_status(self, result: str, done: bool) -> None:
        if not self.running:
            return
        if result == "enroll-stage-passed":
            self.done += 1
        if done:
            self._end(result == "enroll-completed", status_text(result, self.scan))
            return
        self.progress.emit(self.done, self.stages, status_text(result, self.scan))

    def cancel(self) -> None:
        if self.running:
            self._end(None, "")

    def _end(self, ok: bool | None, text: str) -> None:
        """Stop listening, stop enrolling and release the reader (worker thread), then say how it went. ok None:
        cancelled (no 'finished')."""
        self.running = False
        if getattr(self, "_preview_timer", None) is not None:
            self._preview_timer.stop()
            if ok:
                _PREVIEW["fingers"].append(self.finger)
        if self.connected:
            from PySide6.QtCore import SLOT
            _bus().disconnect(SERVICE, self.path, DEVICE, "EnrollStatus", self, SLOT("on_status(QString,bool)"))
            self.connected = False
        if self.scanning:
            self.scanning = False
            path = self.path
            from bugos_settings_onderdelen import op_achtergrond

            def work() -> bool:
                call(path, DEVICE, "EnrollStop")
                return call(path, DEVICE, "Release")[0]
            op_achtergrond(self, work, lambda _ok: None)
        if ok is not None:
            self.finished.emit(bool(ok), text)

    def _preview_tick(self) -> None:
        self.on_status("enroll-completed" if self.done + 1 >= self.stages else "enroll-stage-passed",
                       self.done + 1 >= self.stages)


_PREVIEW = {"fingers": []}   # sample mode: no finger yet (the settings index must not list sample fingers)
