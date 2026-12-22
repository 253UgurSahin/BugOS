#!/usr/bin/env python3
"""A fake fprintd for tools/test_fingerprint.py: net.reactivated.Fprint on the bus in DBUS_SESSION_BUS_ADDRESS, with
the same object paths, methods, errors, properties and EnrollStatus signal as the real one (fprintd 1.94), driven by
a JSON state file (argv[1]) that the test changes between steps:

  {"device": true, "fingers": [], "stages": 3, "scan": "press", "claim_error": "", "claim_delay_ms": 0,
   "script": ["enroll-stage-passed", ...], "delay_ms": 40}

Every call is appended to <state>.log as 'Method arg...'. Not shipped in the image (tools/ only).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusObjectPath, QDBusVariant, QDBusVirtualObject

SERVICE = "net.reactivated.Fprint"
DEVICE_PATH = "/net/reactivated/Fprint/Device/0"
DEVICE = "net.reactivated.Fprint.Device"
ERR = "net.reactivated.Fprint.Error."

STATE = Path(sys.argv[1])
LOG = Path(str(STATE) + ".log")
app = QCoreApplication(sys.argv)
bus = QDBusConnection.sessionBus()


def state() -> dict:
    return json.loads(STATE.read_text())


def save(s: dict) -> None:
    STATE.write_text(json.dumps(s))


class Fprintd(QDBusVirtualObject):
    def __init__(self):
        super().__init__()
        self.claimed = False
        self.enrolling = ""
        self.timers: list[QTimer] = []

    def introspect(self, _path: str) -> str:
        return ""

    def reply(self, msg, conn, *args) -> bool:
        r = msg.createReply()
        if args:
            r.setArguments(list(args))
        conn.send(r)
        return True

    def error(self, msg, conn, name: str, text: str = "") -> bool:
        conn.send(msg.createErrorReply(ERR + name if "." not in name else name, text or name))
        return True

    def handleMessage(self, msg, conn) -> bool:  # noqa: N802
        m, args, s = msg.member(), msg.arguments(), state()
        with LOG.open("a") as f:
            f.write(" ".join([m, *[str(a) for a in args]]) + "\n")
        if m == "GetDefaultDevice":
            if not s.get("device"):
                return self.error(msg, conn, "NoSuchDevice", "No devices available")
            return self.reply(msg, conn, QDBusObjectPath(DEVICE_PATH))
        if msg.path() != DEVICE_PATH:
            return self.error(msg, conn, "org.freedesktop.DBus.Error.UnknownObject")
        if m == "Get":
            value = {"num-enroll-stages": int(s.get("stages", 0)), "scan-type": s.get("scan", "press"),
                     "name": "Fake reader"}.get(args[1])
            return self.reply(msg, conn, QDBusVariant(value)) if value is not None else \
                self.error(msg, conn, "org.freedesktop.DBus.Error.InvalidArgs")
        if m == "ListEnrolledFingers":
            if not s["fingers"]:
                return self.error(msg, conn, "NoEnrolledPrints", "No fingerprints enrolled")
            return self.reply(msg, conn, list(s["fingers"]))
        if m == "Claim":
            if s.get("claim_error"):
                return self.error(msg, conn, s["claim_error"])
            if self.claimed:
                return self.error(msg, conn, "AlreadyInUse")
            self.claimed = True
            if s.get("claim_delay_ms"):      # a password window is open first (polkit)
                answer, timer = msg.createReply(), QTimer(singleShot=True, interval=int(s["claim_delay_ms"]))
                timer.timeout.connect(lambda: bus.send(answer))
                timer.start()
                self.claim_timer = timer
                return True
            return self.reply(msg, conn)
        if m == "Release":
            if not self.claimed:
                return self.error(msg, conn, "ClaimDevice")
            self.claimed = False
            return self.reply(msg, conn)
        if not self.claimed:
            return self.error(msg, conn, "ClaimDevice", "Device was not claimed before use")
        if m == "EnrollStart":
            self.enrolling = args[0]
            self.reply(msg, conn)
            for i, result in enumerate(s.get("script", [])):
                timer = QTimer()
                timer.setSingleShot(True)
                timer.timeout.connect(lambda r=result: self.status(r))
                timer.start(int(s.get("delay_ms", 40)) * (i + 1))
                self.timers.append(timer)
            return True
        if m == "EnrollStop":
            for timer in self.timers:
                timer.stop()
            self.timers = []
            self.enrolling = ""
            return self.reply(msg, conn)
        if m == "DeleteEnrolledFinger":
            if args[0] not in s["fingers"]:
                return self.error(msg, conn, "NoEnrolledPrints")
            s["fingers"].remove(args[0])
            save(s)
            return self.reply(msg, conn)
        if m == "DeleteEnrolledFingers2":
            s["fingers"] = []
            save(s)
            return self.reply(msg, conn)
        return self.error(msg, conn, "org.freedesktop.DBus.Error.UnknownMethod")

    def status(self, result: str) -> None:
        if not self.enrolling:
            return
        done = result not in ("enroll-stage-passed", "enroll-retry-scan", "enroll-swipe-too-short",
                              "enroll-finger-not-centered", "enroll-remove-and-retry")
        if result == "enroll-completed":
            s = state()
            s["fingers"].append(self.enrolling)
            save(s)
        sig = QDBusMessage.createSignal(DEVICE_PATH, DEVICE, "EnrollStatus")
        sig.setArguments([result, done])
        bus.send(sig)


fake = Fprintd()
if not (bus.registerVirtualObject("/net/reactivated/Fprint", fake, QDBusConnection.VirtualObjectRegisterOption.SubPath)
        and bus.registerService(SERVICE)):
    sys.exit("fake fprintd: could not register on the bus")
print("ready", flush=True)
app.exec()
