"""The Share picker (bugos-nearby-share): send files to a phone or computer nearby, like Windows' Nearby sharing.

Files' right-click 'Share' and Settings > Mobile devices > Send files open it. It lists the devices KDE Connect can
reach now that the settings allow (bugos_phone_link): paired phones while Phone Link is on, paired computers while
Nearby sharing is on, and computers that are not paired yet with Everyone nearby (a click asks them to pair first and
shows the code to confirm). A click sends; the row shows the progress with Cancel when the agent tracks KDE Connect's
transfers (the BugOS session), otherwise one line that it is on its way (Plasma shows the progress itself). Nothing
on the computer is changed by opening it; 'Turn on' sets Nearby sharing to My devices only.

    bugos-nearby-share FILE...                  pick a device
    bugos-nearby-share --device ID FILE...      send to that device at once (Settings > Mobile devices)
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import bugos_files_silent as silent
import bugos_phone_link as pl
from bugos_files_links import silent_text
from bugos_settings_onderdelen import keep_focus, op_achtergrond
from bugos_ui import LIJN, Groep, Knop, Rij, TitleBar, label, leeg_groep, lijn_icoon, start, t, zet_label_icoon
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

LIJN.setdefault("delen", pl.SHARE_ICON)
DEVICES_MS = 2000
TRANSFERS_MS = 500
UNANNOUNCED_S = 2   # after that a transfer that KDE did not announce is over
PAIR_TIMEOUT_S = 60
KILLED = 1   # KJob::KilledJobError: the transfer was cancelled


def size_text(n: int) -> str:
    for unit, step in (("GB", 10**9), ("MB", 10**6), ("kB", 10**3)):
        if n >= step:
            return f"{n / step:.1f} {unit}".replace(".0 ", " ")
    return f"{n} B"


def usable_files(paths: list[str]) -> list[str]:
    """Existing regular files only: KDE Connect cannot send a folder. (And what is on a drive that does not answer: the window says so.)"""
    return [str(silent.real(p)) for p in paths if silent.ask(p, os.path.isfile) is not False]


def candidates(cfg: dict, found: list) -> list:
    """The devices you can send to now: reachable, and allowed by the settings."""
    out = []
    for d in found:
        if not d.reachable:
            continue
        if d.paired and pl.device_wanted(cfg, d) and d.has("send"):
            out.append(d)
        elif not d.paired and not d.phone and cfg.get("nearby") == "everyone":
            out.append(d)
    return out


class DeviceRow(Rij):
    """One device: icon, name, what is happening, a thin progress bar and the button (Send, Cancel)."""

    def __init__(self, picker: "SharePicker", d):
        bar = QProgressBar()
        bar.setObjectName("dun")
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        bar.setFixedWidth(120)
        bar.hide()
        button = Knop(t("Versturen", "Send"), "gewoon")
        right = QWidget()
        lay = QHBoxLayout(right)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(bar, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(button)
        super().__init__(d.icon, d.name, "", right)
        self.bar, self.button = bar, button
        self.picker = picker
        self.device = d
        button.setAccessibleDescription(d.name)
        button.clicked.connect(self.clicked)

    def clicked(self) -> None:
        send = self.picker.sends.get(self.device.id)
        if send and send["state"] in ("pairing", "sending"):
            self.picker.cancel(self.device)
        else:
            self.picker.send(self.device)


class SharePicker(QWidget):
    def __init__(self, files: list[str], device: str = ""):
        super().__init__()
        self.files = files
        self.auto_device = device
        self.cfg = pl.load()
        self.running = False
        self.tracking = False
        self.turned_on = ""         # what 'Turn on' answered: 'busy', 'ok', 'failed' or 'firewall' (pl.apply)
        self.status_shown = None    # what the card at the top was made for
        self.found: list = []
        self.sends: dict[str, dict] = {}
        self.rows: dict[str, DeviceRow] = {}
        self.setWindowTitle(t("Delen", "Share"))
        self.setMinimumSize(QSize(460, 420))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.titlebar = TitleBar(line=False, buttons=("close",), title_only=True)
        self.titlebar.set_title(self.windowTitle())
        outer.addWidget(self.titlebar)
        body = QWidget()
        outer.addWidget(body, 1)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 8, 24, 20)
        lay.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(14)
        icon = QLabel()
        kind = "document" if len(files) == 1 else "kopieer"
        zet_label_icoon(icon, lijn_icoon(kind, "tekst", 32, gekozen=None), 32)
        top.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        name = Path(files[0]).name if len(files) == 1 else t("{n} bestanden", "{n} files").format(n=len(files))
        self.heading = label(name, "kop2")
        self.detail = label("", "sub")
        self.away: list[str] = []
        self.show_size()
        texts.addWidget(self.heading)
        texts.addWidget(self.detail)
        top.addLayout(texts, 1)
        lay.addLayout(top)
        lay.addWidget(label(t("Apparaten in de buurt", "Nearby devices"), "kop3", wrap=False))
        self.status = Groep()
        self.status.lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.status)
        self.list = Groep()
        self.list.lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.list)
        lay.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.settings_button = Knop(t("Instellingen", "Settings"), "stil")
        self.settings_button.clicked.connect(lambda: start("bugos-settings", "nearby"))
        buttons.addWidget(self.settings_button)
        buttons.addStretch(1)
        self.close_button = Knop(t("Sluiten", "Close"), "hoofd")
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.close_button)
        lay.addLayout(buttons)
        self.devices_timer = QTimer(self)
        self.devices_timer.setInterval(DEVICES_MS)
        self.devices_timer.timeout.connect(self.refresh)
        self.devices_timer.start()
        self.transfers_timer = QTimer(self)
        self.transfers_timer.setInterval(TRANSFERS_MS)
        self.transfers_timer.timeout.connect(self.refresh_transfers)
        self.show_status()
        self.refresh()

    # ---------------------------------------------------------------------------------------------- reading ---
    def show_size(self) -> None:
        """How big they are together, or that they are on a drive that does not respond."""
        found = {f: silent.ask(f) for f in self.files}
        self.away = [f for f, facts in found.items() if silent.no_answer(facts)]
        self.detail.setText(silent_text(self.away) if self.away
                            else size_text(sum(facts.st_size for facts in found.values() if isinstance(facts, os.stat_result))))

    @staticmethod
    def load() -> dict:
        since = time.time()
        cfg = pl.load()
        on = pl.running()
        return {"cfg": cfg, "running": on, "devices": pl.devices() if on else [],
                "tracking": pl.tracks_transfers() if on else False, "since": since}

    def refresh(self) -> None:
        op_achtergrond(self, self.load, self.show_data)

    def show_data(self, data) -> None:
        if not data:
            return
        if self.away:
            self.show_size()
        self.cfg, self.running, self.found, self.tracking = (data["cfg"], data["running"], data["devices"],
                                                             data["tracking"])
        for dev_id, send in list(self.sends.items()):
            d = next((x for x in self.found if x.id == dev_id), None)
            if send["state"] == "pairing" and d is not None and d.paired:
                self.really_send(d)
            elif send["state"] == "pairing":
                # KDE Connect stopped asking: the other person said no, or did not answer (B329).
                refused = d is not None and d.pair_state == pl.PAIR_NONE and data["since"] > send.get("asked", time.time())
                if refused or time.time() - send["since"] > PAIR_TIMEOUT_S:
                    self.not_paired(send)
        self.show_status()
        self.show_devices()
        if self.auto_device:
            d = next((x for x in self.found if x.id == self.auto_device), None)
            if d is not None:
                self.auto_device = ""
                self.send(d)

    def show_status(self) -> None:
        on = pl.wanted(self.cfg) and self.running
        wrong = self.turned_on if self.turned_on == ("firewall" if on else "failed") else ""
        if (on, wrong) == self.status_shown:
            return   # the button stays the same one: somebody may be on it with the keyboard (B324)
        self.status_shown = on, wrong
        with keep_focus(self.status):
            leeg_groep(self.status)
            if not on:
                button = Knop(t("Aanzetten", "Turn on"), "hoofd")
                button.clicked.connect(self.turn_on)
                self.status.voeg(Rij("delen", t("Dichtbij delen staat uit", "Nearby sharing is off"), "", button))
            if wrong:
                self.status.voeg(Rij("uitroep", pl.apply_result_text(wrong, True, t("Dichtbij delen", "Nearby sharing"))))
        self.status.setVisible(bool(not on or wrong))

    def show_devices(self) -> None:
        devices = candidates(self.cfg, self.found)
        ids = [d.id for d in devices]
        for dev_id in self.sends:   # a device that went away while sending stays in the list
            if dev_id not in ids:
                d = next((x for x in self.found if x.id == dev_id), None) or self.sends[dev_id]["device"]
                devices.append(d)
                ids.append(dev_id)
        if [r for r in self.rows] != ids:
            leeg_groep(self.list)
            self.rows = {d.id: self.list.voeg(DeviceRow(self, d)) for d in devices}
        for d in devices:
            self.show_row(self.rows[d.id], d)
        if not devices and self.running and pl.wanted(self.cfg):
            leeg_groep(self.list)
            self.rows = {}
            self.list.voeg(Rij("zoek", t("Zoeken naar apparaten…", "Looking for devices…"),
                               t("Apparaten met KDE Connect op hetzelfde netwerk verschijnen hier.",
                                 "Devices with KDE Connect on the same network show here.")))
        self.list.setVisible(bool(devices) or (self.running and pl.wanted(self.cfg)))

    def show_row(self, row: DeviceRow, d) -> None:
        send = self.sends.get(d.id)
        state = send["state"] if send else ""
        row.bar.setVisible(state in ("sending",) and self.tracking)
        row.button.setVisible(state not in ("sent",) and not (state == "sending" and not send.get("job")))
        if state == "pairing":
            row.zet_uitleg(t("Bevestig code {c} op {n}", "Confirm code {c} on {n}").format(c=d.verification, n=d.name)
                           if d.verification else t("Wacht op {n}", "Waiting for {n}").format(n=d.name))
            row.button.setText(t("Annuleren", "Cancel"))
        elif state == "sending":
            if self.tracking:
                row.bar.setValue(int(send.get("percent", 0)))
                row.zet_uitleg(t("Versturen… {p}%", "Sending… {p}%").format(p=int(send.get("percent", 0))))
                row.button.setText(t("Annuleren", "Cancel"))
            else:
                row.zet_uitleg(t("Wordt verstuurd · de voortgang staat in je meldingen",
                                 "Sending · progress is in your notifications"))
        elif state == "sent":
            row.zet_uitleg(t("Verstuurd", "Sent"))
        elif state in ("failed", "cancelled"):
            row.zet_uitleg(send.get("why") or (t("Geannuleerd", "Cancelled") if state == "cancelled"
                                               else t("Kan niet versturen", "Couldn't send")))
            row.button.setText(t("Opnieuw", "Try again"))
        else:
            row.zet_uitleg(pl.kind_name(d) if d.paired else t("Niet gekoppeld · vraagt eerst om te koppelen",
                                                              "Not paired · asks to pair first"))
            row.button.setText(t("Versturen", "Send"))
        row.button.setEnabled(d.reachable or state in ("pairing", "sending"))

    # ---------------------------------------------------------------------------------------------- sending ---
    def send(self, d) -> None:
        send = {"state": "pairing" if not d.paired else "sending", "since": time.time(), "job": None, "percent": 0,
                "device": d}
        self.sends[d.id] = send
        if not d.paired:
            def asked(ok) -> None:
                if ok:
                    send["asked"] = time.time()
                elif send["state"] == "pairing":
                    self.not_paired(send)
                self.refresh()
            op_achtergrond(self, lambda: pl.request_pairing(d.id), asked)
            self.show_devices()
            return
        self.really_send(d)

    @staticmethod
    def not_paired(send: dict) -> None:
        send.update(state="failed", why=t("Niet gekoppeld", "Not paired"))

    def really_send(self, d) -> None:
        send = self.sends.setdefault(d.id, {"device": d, "job": None, "percent": 0})
        send.update(state="sending", since=time.time(), job=None, percent=0, why="")
        send.pop("asked", None)
        if away := silent.silent(self.files):     # (KDE Connect would wait for that drive, with everything else that it does)
            send.update(state="failed", why=silent_text(away))
            self.show_devices()
            return
        self.show_devices()

        def done(ok) -> None:
            if not ok:
                send.update(state="failed", why=t("Kan niet versturen", "Couldn't send"))
            else:
                send["asked"] = time.time()
                self.transfers_timer.start()   # without the agent Plasma shows the progress; the row says so
            self.show_devices()
        op_achtergrond(self, lambda: pl.share(d.id, self.files), done)

    def cancel(self, d) -> None:
        send = self.sends.get(d.id)
        if not send:
            return
        if send["state"] == "pairing":
            op_achtergrond(self, lambda: pl.cancel_pairing(d.id), lambda _ok: self.refresh())
            send.update(state="cancelled", why=t("Geannuleerd", "Cancelled"))
        elif send.get("job"):
            job = send["job"]
            op_achtergrond(self, lambda: pl.cancel_transfer(job), lambda _ok: None)
        self.show_devices()

    def refresh_transfers(self) -> None:
        if not any(s["state"] == "sending" for s in self.sends.values()) or not self.tracking:
            self.transfers_timer.stop()
            return
        op_achtergrond(self, pl.transfers, self.show_transfers)

    def show_transfers(self, jobs) -> None:
        jobs = [j for j in (jobs or []) if j.get("sending")]
        claimed = {s.get("job") for s in self.sends.values() if s.get("job")}
        now = time.time()
        for dev_id, send in self.sends.items():
            if send["state"] != "sending":
                continue
            job = next((j for j in jobs if j["id"] == send.get("job")), None)
            if job is None and not send.get("job"):
                job = next((j for j in sorted(jobs, key=lambda j: j["started"])
                            if j["id"] not in claimed and j["started"] >= send["since"] - 2), None)
                if job is not None:
                    send["job"] = job["id"]
                    claimed.add(job["id"])
            if job is None:
                # KDE announces a transfer after half a second. A small file is there before that, without a word (B178).
                # (Not while something is still being sent: a file can also join a transfer that already runs.)
                busy = any(not j.get("done") and j["id"] not in claimed for j in jobs)
                if not send.get("job") and not busy and now - send.get("asked", now) > UNANNOUNCED_S:
                    send.update(state="sent")
                continue
            send["percent"] = job.get("percent", 0)
            if job.get("done"):
                if job.get("code") == KILLED:
                    send.update(state="cancelled", why=t("Geannuleerd", "Cancelled"))
                elif job.get("error"):
                    send.update(state="failed", why=t("Kan niet versturen", "Couldn't send"))
                    pl.log(f"share to {dev_id} failed: {job['error']}", warning=True)
                else:
                    send.update(state="sent")
        self.show_devices()

    def turn_on(self) -> None:
        if self.turned_on == "busy":
            return
        self.turned_on = "busy"
        before = dict(self.cfg)
        cfg = {**before, "nearby": "mine" if before["nearby"] == "off" else before["nearby"]}

        def done(result) -> None:
            self.turned_on = result or "failed"
            self.refresh()
        op_achtergrond(self, lambda: pl.apply(cfg, before if pl.running() else dict(pl.DEFAULTS)), done)


def main(argv: list[str]) -> int:
    from bugos_ui import maak_app, uitvoeren
    device = ""
    args = list(argv[1:])
    if args[:1] == ["--device"] and len(args) >= 2:
        device = args[1] if pl.valid_id(args[1]) else ""
        args = args[2:]
    files = usable_files(args)
    if not files:
        print("bugos-nearby-share: no files to share (folders cannot be shared)", file=sys.stderr)
        return 2
    if not pl.available():
        print("bugos-nearby-share: KDE Connect is not installed", file=sys.stderr)
        return 3
    app = maak_app("bugos-nearby-share", "bugos-nearby-share", argv[:1])
    window = SharePicker(files, device)
    window.resize(480, 460)
    return uitvoeren(app, window)

