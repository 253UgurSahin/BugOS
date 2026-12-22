"""MPRIS for BugOS apps: tell the desktop what is playing, and take play/pause/next/previous from it.

MPRIS (org.mpris.MediaPlayer2 on the session bus) is how media players on Linux tell the desktop what plays: the media
card in the BugOS quick menu reads it (bugos-start-data), and so do Plasma's own media controls. Firefox, Spotify and
VLC have it; this module gives it to our own players (Music).

    mpris = Mpris("bugos_muziek", "Muziek", "bugos-muziek", {"PlayPause": app.speel_pauze, ...}, ouder=app)
    mpris.zet(status="Playing", titel="Song", artiest="Band", album="Album", kunst="/path/cover.png",
              volgende=True, vorige=True)

Only the properties the spec requires plus what a remote control needs. A seek bar and a track list are not offered
(CanSeek false, HasTrackList false). Without a session bus (tests, a plain console) nothing happens.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import ClassInfo, Property, QObject, QUrl, Slot
from PySide6.QtDBus import QDBusAbstractAdaptor, QDBusArgument, QDBusConnection, QDBusMessage, QDBusObjectPath

PAD = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
SPELER = "org.mpris.MediaPlayer2.Player"
ACTIES = ("Play", "Pause", "PlayPause", "Stop", "Next", "Previous", "Raise")


@ClassInfo({"D-Bus Interface": ROOT})
class _Root(QDBusAbstractAdaptor):
    def __init__(self, mpris: Mpris):
        super().__init__(mpris)
        self.m = mpris

    def _identity(self) -> str:
        return self.m.naam

    def _desktop(self) -> str:
        return self.m.desktop

    def _waar(self) -> bool:
        return True

    def _onwaar(self) -> bool:
        return False

    def _schemas(self) -> list[str]:
        return ["file"]

    def _soorten(self) -> list[str]:
        return []

    Identity = Property(str, _identity)
    DesktopEntry = Property(str, _desktop)
    CanRaise = Property(bool, _waar)
    CanQuit = Property(bool, _onwaar)
    HasTrackList = Property(bool, _onwaar)
    SupportedUriSchemes = Property("QStringList", _schemas)
    SupportedMimeTypes = Property("QStringList", _soorten)

    @Slot()
    def Raise(self) -> None:  # noqa: N802 (D-Bus name)
        self.m.doe("Raise")

    @Slot()
    def Quit(self) -> None:  # noqa: N802 (D-Bus name)
        pass


@ClassInfo({"D-Bus Interface": SPELER})
class _Speler(QDBusAbstractAdaptor):
    def __init__(self, mpris: Mpris):
        super().__init__(mpris)
        self.m = mpris

    def _status(self) -> str:
        return self.m.staat["PlaybackStatus"]

    def _metadata(self) -> dict:
        return self.m.metadata()

    def _positie(self) -> int:
        return int(self.m.positie() * 1000)

    def _een(self) -> float:
        return 1.0

    def _volume(self) -> float:
        return self.m.staat["Volume"]

    def _set_volume(self, value: float) -> None:
        self.m.set_volume(max(0.0, min(value, 1.0)))

    def _volgende(self) -> bool:
        return self.m.staat["CanGoNext"]

    def _vorige(self) -> bool:
        return self.m.staat["CanGoPrevious"]

    def _spelen(self) -> bool:
        return self.m.staat["CanPlay"]

    def _waar(self) -> bool:
        return True

    def _onwaar(self) -> bool:
        return False

    PlaybackStatus = Property(str, _status)
    Metadata = Property("QVariantMap", _metadata)
    Position = Property("qlonglong", _positie)
    Rate = Property(float, _een)
    MinimumRate = Property(float, _een)
    MaximumRate = Property(float, _een)
    Volume = Property(float, _volume, _set_volume)
    CanGoNext = Property(bool, _volgende)
    CanGoPrevious = Property(bool, _vorige)
    CanPlay = Property(bool, _spelen)
    CanPause = Property(bool, _spelen)
    CanSeek = Property(bool, _onwaar)
    CanControl = Property(bool, _waar)

    @Slot()
    def Play(self) -> None:  # noqa: N802 (D-Bus names, from here on)
        self.m.doe("Play")

    @Slot()
    def Pause(self) -> None:  # noqa: N802
        self.m.doe("Pause")

    @Slot()
    def PlayPause(self) -> None:  # noqa: N802
        self.m.doe("PlayPause")

    @Slot()
    def Stop(self) -> None:  # noqa: N802
        self.m.doe("Stop")

    @Slot()
    def Next(self) -> None:  # noqa: N802
        self.m.doe("Next")

    @Slot()
    def Previous(self) -> None:  # noqa: N802
        self.m.doe("Previous")

    @Slot("qlonglong")
    def Seek(self, _offset: int) -> None:  # noqa: N802
        pass

    @Slot(QDBusObjectPath, "qlonglong")
    def SetPosition(self, _spoor, _positie: int) -> None:  # noqa: N802
        pass

    @Slot(str)
    def OpenUri(self, _uri: str) -> None:  # noqa: N802
        pass


class Mpris(QObject):
    """One player on the session bus as org.mpris.MediaPlayer2.<bus_naam>.

    naam: what the desktop shows ('Music'); desktop: the .desktop file without '.desktop' (for its icon);
    acties: 'PlayPause', 'Next', ... -> a function without arguments; positie: the position in ms (optional);
    set_volume: a function that sets the volume of the player, from 0.0 to 1.0 (optional)."""

    def __init__(self, bus_naam: str, naam: str, desktop: str, acties: dict[str, Callable[[], object]],
                 positie: Callable[[], int] | None = None, ouder: QObject | None = None,
                 set_volume: Callable[[float], object] | None = None):
        super().__init__(ouder)
        self.naam = naam
        self.desktop = desktop
        self.acties = acties
        self.positie = positie or (lambda: 0)
        self.set_volume = set_volume or (lambda _value: None)
        self.staat: dict = {"PlaybackStatus": "Stopped", "CanGoNext": False, "CanGoPrevious": False,
                            "CanPlay": False, "Volume": 1.0}
        self._meta = {"titel": "", "artiest": "", "album": "", "kunst": "", "nummer": 0}
        self._root = _Root(self)
        self._speler = _Speler(self)
        self.bus = QDBusConnection.sessionBus()
        self.actief = (self.bus.isConnected()
                       and self.bus.registerObject(PAD, self, QDBusConnection.RegisterOption.ExportAdaptors)
                       and self.bus.registerService(f"{ROOT}.{bus_naam}"))
        self.dienst = f"{ROOT}.{bus_naam}" if self.actief else ""

    def doe(self, actie: str) -> None:
        f = self.acties.get(actie)
        if f is not None:
            f()

    def metadata(self) -> dict:
        m = self._meta
        if not m["titel"]:
            return {"mpris:trackid": QDBusObjectPath("/org/mpris/MediaPlayer2/TrackList/NoTrack")}
        uit: dict = {"mpris:trackid": QDBusObjectPath(f"/org/bugos/spoor/{m['nummer']}"), "xesam:title": m["titel"]}
        if m["artiest"]:
            uit["xesam:artist"] = [m["artiest"]]
        if m["album"]:
            uit["xesam:album"] = m["album"]
        if m["kunst"]:
            uit["mpris:artUrl"] = bytes(QUrl.fromLocalFile(m["kunst"]).toEncoded()).decode()   # file:///a%20b.png
        return uit

    def zet(self, status: str | None = None, titel: str | None = None, artiest: str | None = None,
            album: str | None = None, kunst: str | None = None, volgende: bool | None = None,
            vorige: bool | None = None, volume: float | None = None) -> None:
        """Change what the desktop sees; only what changed goes out (PropertiesChanged)."""
        veranderd: dict = {}
        nieuw = {"titel": titel, "artiest": artiest, "album": album, "kunst": kunst}
        if any(v is not None and v != self._meta[k] for k, v in nieuw.items()):
            for k, v in nieuw.items():
                if v is not None:
                    self._meta[k] = v
            self._meta["nummer"] += 1
            veranderd["Metadata"] = self.metadata()
        for sleutel, waarde in (("PlaybackStatus", status), ("CanGoNext", volgende), ("CanGoPrevious", vorige),
                                ("Volume", volume)):
            if waarde is not None and self.staat[sleutel] != waarde:
                self.staat[sleutel] = waarde
                veranderd[sleutel] = waarde
        kan = bool(self._meta["titel"])
        if self.staat["CanPlay"] != kan:
            self.staat["CanPlay"] = kan
            veranderd["CanPlay"] = veranderd["CanPause"] = kan
        if veranderd and self.actief:
            self._meld(veranderd)

    def _meld(self, veranderd: dict) -> None:
        bericht = QDBusMessage.createSignal(PAD, "org.freedesktop.DBus.Properties", "PropertiesChanged")
        # The third argument is an empty list of strings ('as'); a plain [] would go out as 'av', and clients that
        # check the signature (Plasma) would then miss the signal.
        leeg = QDBusArgument()
        leeg.beginArray(10)   # QMetaType::QString
        leeg.endArray()
        bericht.setArguments([SPELER, veranderd, leeg])
        self.bus.send(bericht)

    def stop(self) -> None:
        if self.actief:
            self.bus.unregisterService(self.dienst)
            self.bus.unregisterObject(PAD)
            self.actief = False
