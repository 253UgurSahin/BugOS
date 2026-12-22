"""BugOS Settings: what changes outside it. The quick menu, the keys for brightness, the charger, another program: a page that
is open hears of it from the file or the D-Bus signal of the setting, and reads it again then (Follow in
bugos_settings_onderdelen). As long as nothing changes, nothing runs.

    Follow(page, bi.niet_storen, page.show_dnd, wake=Outside(["plasmanotifyrc"]))
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import SLOT, QFileSystemWatcher, QObject, QTimer, Signal, Slot
from PySide6.QtDBus import QDBusConnection

# D-Bus signals: (on the system's bus, service, object, interface, name). Object "": every object of that service.
_PROPERTIES = ("org.freedesktop.DBus.Properties", "PropertiesChanged")
BRIGHTNESS = [(False, "org.kde.ScreenBrightness", "/org/kde/ScreenBrightness", "org.kde.ScreenBrightness", name)
              for name in ("BrightnessChanged", "BrightnessRangeChanged", "DisplayAdded", "DisplayRemoved")]
BATTERY = [(True, "org.freedesktop.UPower", path, *_PROPERTIES)
           for path in ("/org/freedesktop/UPower", "/org/freedesktop/UPower/devices/DisplayDevice")]
POWER_MODE = [(True, "net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", *_PROPERTIES)]
# A connection has its addresses and its name servers only a moment after it is in the list: then its own state changes.
NETWORK = [(True, "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager", *_PROPERTIES),
           (True, "org.freedesktop.NetworkManager", "", "org.freedesktop.NetworkManager.Connection.Active", "StateChanged")]
SCREENS = "kwinoutputconfig.json"   # KWin writes its screens here after every change, whoever made it
_LIGHT = ("brightness", "autoBrightnessCurve")

_watcher: QFileSystemWatcher | None = None


def watcher() -> QFileSystemWatcher:
    """One for all pages: Linux gives each user a limited number (inotify), for all programs together."""
    global _watcher
    if _watcher is None:
        _watcher = QFileSystemWatcher()
    return _watcher


def contents(path: Path) -> object:
    """What is in a file, to see whether it changed. None: it is being written right now."""
    try:
        data = path.read_bytes()
    except OSError:
        return path.is_symlink()   # not there, or the link of a service
    if path.name != SCREENS:
        return data
    try:   # not for every step of the brightness, which KWin writes in the same file
        return json.loads(data, object_hook=lambda o: {k: v for k, v in o.items() if k not in _LIGHT})
    except ValueError:
        return None


class Outside(QObject):
    """changed: something in one of these files (by name in ~/.config, or a whole path), or one of these D-Bus signals."""

    changed = Signal()

    def __init__(self, files=(), signals=()):
        super().__init__()
        self.config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.files = [self.config / f for f in files]
        self.signalled = False
        self.soon = QTimer(self)   # what comes together, together: a key that you hold down is one signal after the other
        self.soon.setSingleShot(True)
        self.soon.setInterval(150)
        self.soon.timeout.connect(self.look)
        if self.files:
            watcher().fileChanged.connect(self.file_event)
            watcher().directoryChanged.connect(self.file_event)
            self.watch()
        self.seen = [contents(f) for f in self.files]
        for system, *signal in signals:
            bus = QDBusConnection.systemBus() if system else QDBusConnection.sessionBus()
            bus.connect(*signal, self, SLOT("heard()"))

    def watch(self) -> None:
        """The files themselves (KWin writes in its own) and the folders from ~/.config on: KDE puts a new file in the place of
        the old one, and a folder can come later. From the top down, so that nothing comes unseen in between."""
        watcher().addPaths([str(p) for f in self.files for p in (*reversed(f.parents), f)
                            if p == f or p.is_relative_to(self.config)])

    def file_event(self, _path: str) -> None:
        if not self.soon.isActive():
            self.soon.start()

    @Slot()
    def heard(self) -> None:
        self.signalled = True
        if not self.soon.isActive():
            self.soon.start()

    def look(self) -> None:
        if self.files:
            self.watch()   # a file that was replaced is not watched any more
        before = self.seen
        self.seen = [old if new is None else new for old, new in zip(before, map(contents, self.files))]
        if self.signalled or self.seen != before:
            self.signalled = False
            self.changed.emit()
