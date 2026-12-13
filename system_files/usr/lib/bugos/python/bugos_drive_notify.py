"""BugOS: a notification when you plug in a USB stick, an external drive or an SD card ("usb plug geeft geen melding").

Windows says "USB drive connected" when you plug one in; KDE only plays a sound. bugos-drive-notify (a small service
started at login, /etc/xdg/autostart/bugos-drive-notify.desktop) watches udisks on the system bus and, a moment after
something changes, reads the drives again with bugos_drives.schijven() (the same list as in Files). A drive that was
not there before gets one notification, for example:

    USB stick connected
    'Holiday photos' (16 GB)                                    [ Open ]

"Open" (or a click on the card) opens the drive in Files, mounting it through udisks first when needed
(bugos_drives.openen_stappen: an encrypted drive asks for its password). Taking the drive out closes the card.

Never a notification for: the drives inside the computer, the disk BugOS runs from (the live stick included: schijven()
leaves it out), and anything that was already there when the service started (plugged in before you signed in). All
partitions of one stick give one notification: the changes are collected for a moment (DEBOUNCE_MS) and grouped by the
whole device (Schijf.station).

This module is only the logic, without D-Bus and without Qt (it runs at every sign-in, see U310), so tests can feed it
a fake lsblk (BUGOS_LSBLK) and a fake notification service. The D-Bus side is in /usr/bin/bugos-drive-notify.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from typing import Callable

from bugos_base import t
from bugos_drives import Schijf, lees_lsblk, mooie_maat, openen_stappen, schijven

# Kinds of drive that get a notification: you plug these in (Schijf.soort). Not "intern" (inside the computer) and not
# "cd" (a disc tray is not "plugged in"; KDE already shows a disc).
NOTIFY_KINDS = ("stick", "extern", "kaart")
# Wait this long after the last udisks change before reading the drives: a stick shows up as a disk first and its
# partitions a moment later, and each of them is a separate udisks event.
DEBOUNCE_MS = 1500
HAS_SIZE = re.compile(r"\([\d.,]+ (bytes|kB|MB|GB|TB)\)$")
# The names bugos_drives gives a drive without a label of its own (in both languages), maybe numbered: "USB stick (2)".
GENERIC = re.compile(r"^(USB-stick|USB stick|Externe schijf|External drive|SD-kaart|SD card|Cd of dvd|CD/DVD|Cd/dvd)( \(\d+\))?$")
ICONS = {"stick": "drive-removable-media-usb", "extern": "drive-harddisk-usb", "kaart": "media-flash-sd-mmc"}


def title_for(kind: str) -> str:
    return {
        "stick": t("USB-stick aangesloten", "USB stick connected"),
        "extern": t("Externe schijf aangesloten", "External drive connected"),
        "kaart": t("SD-kaart aangesloten", "SD card connected"),
    }.get(kind, t("Schijf aangesloten", "Drive connected"))


@dataclass
class Device:
    """One plugged-in device (a whole stick or drive) with the parts of it you see in Files."""
    station: str
    kind: str
    drives: list[Schijf] = field(default_factory=list)

    @property
    def size(self) -> int:
        return sum(s.grootte for s in self.drives)

    def body(self) -> str:
        """'Holiday photos' (16 GB); several parts: 'Photos', 'Backup' (500 GB); a new, empty one: what to do."""
        if all(s.nieuw for s in self.drives):
            return t("Nog leeg. Open hem in Bestanden om hem in gebruik te nemen.",
                     "Still empty. Open it in Files to set it up.")
        # A drive without a label of its own is called by its kind ("USB stick", "USB stick (2)"); the title says that
        # already, so then the body only gives the size.
        names = [s.naam for s in self.drives if not s.nieuw and not GENERIC.match(s.naam)]
        text = ", ".join(f"'{n}'" for n in names[:3])
        if len(names) > 3:
            text += t(f" en nog {len(names) - 3}", f" and {len(names) - 3} more")
        size = mooie_maat(self.size) if self.size > 0 else ""
        # An older name with the size in it ("USB stick (16 GB)"): then not the size twice.
        if size and not (len(names) == 1 and HAS_SIZE.search(names[0])):
            text = f"{text} ({size})" if text else size
        if any(s.op_slot for s in self.drives):
            text += "\n" + t("Versleuteld: je wachtwoord is nodig om hem te openen.",
                              "Encrypted: you need its password to open it.")
        return text

    @property
    def icon(self) -> str:
        return ICONS.get(self.kind, "drive-removable-media")


def devices(drives: list[Schijf]) -> dict[str, Device]:
    """The plugged-in devices, by whole device (/dev/sdb), in the order lsblk gives them."""
    out: dict[str, Device] = {}
    for s in drives:
        if s.soort not in NOTIFY_KINDS:
            continue
        out.setdefault(s.station, Device(s.station, s.soort)).drives.append(s)
    return out


class Notifier:
    """What the watcher needs from the notification service (org.freedesktop.Notifications). The D-Bus version is in
    bugos-drive-notify; the tests use a fake one."""

    def notify(self, title: str, body: str, icon: str, actions: list[str]) -> int:
        raise NotImplementedError

    def close(self, note_id: int) -> None:
        raise NotImplementedError


class DriveWatcher:
    """Keeps track of what is plugged in and notifies about what is new.

    scan() reads the drives (fake lsblk in tests) and compares with the last time. The first scan only remembers what
    is there: drives that were there before you signed in get no notification."""

    def __init__(self, notifier: Notifier, read: Callable[[], list[dict]] = lees_lsblk):
        self.notifier = notifier
        self.read = read
        self.known: dict[str, Device] | None = None   # None: no scan yet
        self.notes: dict[int, str] = {}               # notification id -> station

    def scan(self) -> list[Device]:
        """Read the drives once; notify about new devices. Returns the devices that got a notification."""
        raw = self.read()
        if not raw:
            # lsblk said nothing for a moment (the system disk is always there): know nothing, forget nothing (U200).
            return []
        now = devices(schijven(raw))
        if self.known is None:
            self.known = now
            return []
        new = [d for st, d in now.items() if st not in self.known]
        for st in set(self.known) - set(now):
            self.removed(st)
        self.known = now
        for d in new:
            actions = ["default", t("Openen", "Open"), "open", t("Openen", "Open")]
            note = self.notifier.notify(title_for(d.kind), d.body(), d.icon, actions)
            if note:
                self.notes[note] = d.station
        return new

    def removed(self, station: str) -> None:
        """The device was taken out: its notification is no longer true, so it goes away."""
        for note, st in list(self.notes.items()):
            if st == station:
                del self.notes[note]
                self.notifier.close(note)

    def closed(self, note_id: int) -> None:
        """The notification service closed the card (you clicked the cross, or it timed out)."""
        self.notes.pop(note_id, None)

    def action(self, note_id: int, key: str) -> Device | None:
        """A button on our card: 'open' or 'default' (a click on the card). Returns the device to open, or None."""
        station = self.notes.pop(note_id, None)
        if station is None or key not in ("open", "default") or self.known is None:
            return None
        return self.known.get(station)


MOUNTED_AT = re.compile(r"Mounted \S+ at (.+?)\.?$")


def open_device(device: Device, run=subprocess.run, start=subprocess.Popen,
                read: Callable[[], list[dict]] = lees_lsblk) -> list[str]:
    """Open the device in Files. Mounts the first part that is not open yet (udisks; an encrypted drive asks for its
    password), then reads the drives again to find where it is. Returns the command that opened Files.

    A new, empty drive or one that did not open: Files on "This PC", where it can be set up or opened by hand."""
    parts = [s for s in device.drives if not s.nieuw]
    already_open = next((s for s in parts if s.wortel), None)
    path = already_open.wortel if already_open else ""
    if not path and parts:
        s = parts[0]
        output = ""
        try:
            output = run(openen_stappen(s), capture_output=True, text=True, timeout=600).stdout or ""
        except (OSError, subprocess.SubprocessError):
            pass
        # Where is it now? The fresh list knows (also for an encrypted drive, whose files are on a new device).
        for n in schijven(read() or []):
            if n.apparaat == s.apparaat and n.wortel:
                path = n.wortel
                break
        if not path:
            m = MOUNTED_AT.search(output.strip())
            path = m.group(1) if m else ""
    command = ["bugos-files", path] if path else ["bugos-files", "computer:/"]
    try:
        start(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        pass
    return command
