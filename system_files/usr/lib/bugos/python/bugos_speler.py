"""Bouwstenen voor de spelers van BugOS (Muziek en Video's): de tijdbalk en het volume.

  Tijdbalk(speler)   een schuif met de tijd ervoor en de duur erachter; klik ergens om erheen te gaan
  Volume()           een luidsprekerknop (geluid uit/aan) met een schuif ernaast
  Player(window)             a QMediaPlayer that the window never waits for; never make one without it
  cannot_stop(window)        does something of this window wait for a drive? Then the program ends without it
  audio_output(window)       the sound for a QMediaPlayer; never make a QAudioOutput without it
  zet_volume(audio, 0..100)  hoe hard, zoals het oor het hoort (niet rechtlijnig)
  open_file(player, path)    load this file, also when it is the one that was loaded
  Reader(window)             read from a drive without letting the window stand still
  folder_of(path, folders)   the folder with music or videos that has this file: mostly one for each drive
  within_reach(path, folder) is the drive with this song or video there? (for a Reader)
"""
from __future__ import annotations

import contextlib
import mmap
import os
import threading

from bugos_base import log_error
from bugos_ui import K, label, lijn_icoon, platte_tip, ronde_knop, t
from PySide6.QtCore import QObject, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioBufferOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QHBoxLayout, QSlider, QStyle, QStyleOptionSlider, QWidget

PATIENCE = 0.15     # seconds that a window waits for a drive (Reader): one that works answers much sooner


def tijd_tekst(ms: int) -> str:
    s = max(0, int(ms // 1000))
    u, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{u}:{m:02d}:{s:02d}" if u else f"{m}:{s:02d}"


def audio_output(window: QObject):
    """A QAudioOutput for the player of this window.

    When a sound stops, Qt lets go of this object in a thread of its own, and PySide looks there for a Python version of
    disconnectNotify(). It needs Python for that. Player.stop() has Python at that moment and can be waiting for Qt: then the
    window stands still for good (B636). PySide looks only once, so let it do that here."""
    from PySide6.QtMultimedia import QAudioOutput

    def nothing(_volume: float) -> None:
        pass

    audio = QAudioOutput(window)
    audio.volumeChanged.connect(nothing)
    audio.volumeChanged.disconnect(nothing)
    return audio


def zet_volume(audio, waarde: int) -> None:
    """0..100 zoals je het hoort -> het lineaire volume van Qt. 50 klinkt dan echt als half zo hard."""
    v = max(0, min(100, waarde)) / 100
    try:
        from PySide6.QtMultimedia import QtAudio
        lin = QtAudio.convertVolume(v, QtAudio.VolumeScale.LogarithmicVolumeScale,
                                    QtAudio.VolumeScale.LinearVolumeScale)
    except (ImportError, AttributeError):
        lin = v * v
    audio.setVolume(lin)


def open_file(player, path: str) -> None:
    """Load this file. Qt does nothing with the address it has already, so let go of that first: the file may not have
    played the last time (still being copied), or be another one by now (B556)."""
    player.setSource(QUrl())
    player.setSource(QUrl.fromLocalFile(path))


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


def folder_of(pad: str, folders: list[str]) -> str:
    """The folder with music or videos that you chose and that has this file, or ''."""
    return next((m for m in folders if pad.startswith(os.path.join(m, ""))), "")


def within_reach(pad: str, folder: str = "") -> bool:
    """False: the drive with this song or video is not there (pulled out, or a network drive that is off). It leaves no
    folder, or an empty one: a mount point. A folder that was renamed or deleted, on a drive that is there, counts too: all
    that was in it is gone. True also when only the file itself is gone. folder: the one that folder_of() gives, otherwise
    the folder the file is in. Not for the thread of a window: a drive may not answer (Reader)."""
    # From the drive itself. The computer remembers a file that plays, and with a folder shared by Windows also that it may open
    # it: that says nothing about a drive that has stopped (B667). (0: not all file systems can read past that memory.)
    block = mmap.mmap(-1, mmap.PAGESIZE)
    for direct in (os.O_DIRECT, 0):
        with contextlib.suppress(OSError):
            file = os.open(pad, os.O_RDONLY | direct)
            try:
                os.preadv(file, [block], 0)
                return True
            finally:
                os.close(file)
    try:
        with os.scandir(folder or os.path.dirname(pad)) as items:
            return next(items, None) is not None
    except OSError:
        return False


class Player(QObject):
    """The QMediaPlayer of a window; what is not here is as Qt has it. When the drive of its file stops answering, Qt waits
    for that drive at stop(), at the next file and when the player goes, and the window with it, for good (B667). Then that
    player is put aside until its drive answers, without sound and picture, and this one goes on with a new one."""
    silent = Signal()          # it plays, but for some seconds nothing came: its drive does not answer
    mediaStatusChanged = Signal(QMediaPlayer.MediaStatus)
    playbackStateChanged = Signal(QMediaPlayer.PlaybackState)
    errorOccurred = Signal(QMediaPlayer.Error, str)
    seekableChanged = Signal(bool)
    durationChanged = Signal("qlonglong")
    positionChanged = Signal("qlonglong")
    tracksChanged = Signal()
    metaDataChanged = Signal()

    def __init__(self, window: QObject):
        super().__init__(window)
        self.player: QMediaPlayer | None = None
        self.aside: list[QMediaPlayer] = []      # they still wait for their drive
        self.reader = Reader(self)
        self._sound = self._picture = None
        self._still = QTimer(self, singleShot=True, interval=5000, timeout=self._stands_still)
        for signal in (self.positionChanged, self.playbackStateChanged, self.mediaStatusChanged):
            signal.connect(self._goes_on)
        self._new()

    def __getattr__(self, name: str):
        """For the player of the moment that it is called: MPRIS keeps position()."""
        found = getattr(self.player, name)
        return found if isinstance(found, type) else lambda *args: getattr(self.player, name)(*args)

    def _new(self) -> None:
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self._sound)
        self.player.setVideoSink(self._picture)
        for signal in ("mediaStatusChanged", "playbackStateChanged", "errorOccurred", "seekableChanged", "durationChanged",
                       "positionChanged", "tracksChanged", "metaDataChanged"):
            getattr(self.player, signal).connect(getattr(self, signal))

    def setAudioOutput(self, sound) -> None:  # noqa: N802
        self._sound = sound
        self.player.setAudioOutput(sound)

    def setVideoSink(self, picture) -> None:  # noqa: N802
        self._picture = picture
        self.player.setVideoSink(picture)

    def setSource(self, url: QUrl) -> None:  # noqa: N802
        self._let_go()
        self.player.setSource(url)

    def stop(self) -> None:
        self._let_go()
        self.player.stop()

    def _goes_on(self, _what) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState \
                or self.player.mediaStatus() == QMediaPlayer.MediaStatus.LoadingMedia:
            self._still.start()
        else:
            self._still.stop()

    def _stands_still(self) -> None:
        path, answered = self.player.source().toLocalFile(), []
        if path:
            self.reader.ask(lambda: within_reach(path), answered.append, PATIENCE)
            if not answered:
                self.silent.emit()

    def _let_go(self) -> None:
        """When the drive answers, Qt can let go of the file it has. Otherwise a new player takes over."""
        old, path, answered = self.player, self.player.source().toLocalFile(), []

        def answer(_there: bool) -> None:
            answered.append(True)
            if old in self.aside:      # after all; and what Qt was reading itself is there a moment later
                QTimer.singleShot(1000, old, gone)

        def gone() -> None:
            self.aside.remove(old)
            old.setSource(QUrl())
            old.deleteLater()

        if not path:
            return
        self.reader.ask(lambda: within_reach(path), answer, PATIENCE)
        if answered:
            return
        self.aside.append(old)
        old.disconnect(self)
        old.pause()
        # No sound and no picture. But something has to take them: Qt stops reading for a player that shows nothing, and waits.
        old.setVideoSink(QVideoSink(old))
        old.setAudioBufferOutput(QAudioBufferOutput(old))
        old.setAudioOutput(None)
        self._new()
        self.playbackStateChanged.emit(self.player.playbackState())
        self.mediaStatusChanged.emit(self.player.mediaStatus())
        self.seekableChanged.emit(False)
        self.durationChanged.emit(0)
        self.positionChanged.emit(0)
        self.tracksChanged.emit()
        self.metaDataChanged.emit()


def cannot_stop(window: QObject) -> bool:
    """Something of this window still waits for a drive that does not answer, a player or a search. At the end of the program Qt
    would wait for it, for good (see bugos_ui.uitvoeren)."""
    return any(p.aside for p in window.findChildren(Player)) or any(x.isRunning() for x in window.findChildren(QThread))


class Schuif(QSlider):
    """Een schuif waar een klik meteen naar die plek springt (niet stapje voor stapje, zoals Qt standaard doet)."""
    gesprongen = Signal(int)

    def __init__(self, richting=Qt.Orientation.Horizontal):
        super().__init__(richting)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _waarde_bij(self, x: float) -> int:
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groef = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt,
                                            QStyle.SubControl.SC_SliderGroove, self)
        knop = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt,
                                           QStyle.SubControl.SC_SliderHandle, self)
        begin = groef.x() + knop.width() / 2
        breedte = max(1, groef.width() - knop.width())
        return QStyle.sliderValueFromPosition(opt.minimum, opt.maximum, int(x - begin), int(breedte))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            waarde = self._waarde_bij(e.position().x())
            self.setValue(waarde)
            self.gesprongen.emit(waarde)
        super().mousePressEvent(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        before = self.value()
        super().keyPressEvent(e)
        if self.value() != before:
            self._jumped()

    def _jumped(self) -> None:
        self.gesprongen.emit(self.value())


class TimeSlider(Schuif):
    """The slider of a Tijdbalk. Its value is in whole seconds, because a screen reader says that number (B570). What you see and
    what you do with the mouse goes by the millisecond: in a video of a few seconds, a second is a long way on the screen."""
    dragged = Signal(int)       # in milliseconds, and so is gesprongen

    def __init__(self):
        super().__init__()
        self.place = self.length = 0       # in milliseconds
        self.setSingleStep(5)
        self.setPageStep(30)

    def set_length(self, ms: int) -> None:
        self.length, self.place = ms, min(self.place, ms)
        self.setRange(0, ms // 1000)

    def set_place(self, ms: int) -> None:
        self.place = ms
        self.setValue(ms // 1000)
        self.update()

    def initStyleOption(self, option) -> None:  # noqa: N802
        super().initStyleOption(option)
        option.maximum, option.sliderPosition = self.length, self.place

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton or not self.length:
            e.ignore()
            return
        self.setSliderDown(True)
        self.mouseMoveEvent(e)
        self.gesprongen.emit(self.place)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self.isSliderDown():
            e.ignore()
            return
        self.set_place(self._waarde_bij(e.position().x()))
        self.dragged.emit(self.place)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(False)

    def wheelEvent(self, e) -> None:  # noqa: N802
        e.ignore()          # (in Videos that is the volume, wherever you are)

    def _jumped(self) -> None:
        self.set_place(self.value() * 1000)
        self.gesprongen.emit(self.place)


class Tijdbalk(QWidget):
    """'1:23 ━━━━●──── 4:05' voor een QMediaPlayer. Slepen of klikken gaat naar die plek."""

    def __init__(self, speler=None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.nu = label("0:00", "klein", wrap=False)
        self.totaal = label("0:00", "klein", wrap=False)
        for lab in (self.nu, self.totaal):
            lab.setMinimumWidth(self.nu.fontMetrics().horizontalAdvance("00:00:00"))
        self.nu.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.schuif = TimeSlider()
        self.schuif.setObjectName("tijdschuif")
        self.schuif.set_length(0)
        self.schuif.setAccessibleName(t("Waar je bent in het nummer", "Position"))
        self.schuif.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.schuif.dragged.connect(lambda ms: self.nu.setText(tijd_tekst(ms)))
        self.schuif.sliderReleased.connect(lambda: self._ga(self.schuif.place))
        self.schuif.gesprongen.connect(self._ga)
        lay.addWidget(self.nu)
        lay.addWidget(self.schuif, 1)
        lay.addWidget(self.totaal)
        self.speler = None
        self.is_live = False      # a radio station: no end, no jumping ('Live' instead of the length)
        if speler is not None:
            self.zet_speler(speler)

    def zet_speler(self, speler) -> None:
        self.speler = speler
        speler.durationChanged.connect(self._duur)
        speler.positionChanged.connect(self._positie)
        speler.seekableChanged.connect(lambda kan: self.schuif.setEnabled(kan and not self.is_live))

    def _duur(self, ms: int) -> None:
        if self.is_live:
            return
        self.schuif.set_length(max(0, ms))
        self.totaal.setText(tijd_tekst(ms))

    def live(self, aan: bool) -> None:
        """Radio: the bar stays empty, the time counts up, and the end says 'Live'."""
        self.is_live = aan
        self.schuif.setEnabled(not aan)
        if aan:
            self.schuif.set_length(0)
            self.totaal.setText(t("Live", "Live"))
        elif self.speler is not None:
            self._duur(int(self.speler.duration()))

    def _positie(self, ms: int) -> None:
        if self.is_live:
            self.nu.setText(tijd_tekst(ms))
            return
        if not self.schuif.isSliderDown():
            self.schuif.set_place(ms)
            self.nu.setText(tijd_tekst(ms))

    def _ga(self, ms: int) -> None:
        if self.speler is not None:
            self.speler.setPosition(ms)
        self.nu.setText(tijd_tekst(ms))

    def leeg(self) -> None:
        self.schuif.set_length(0)
        self.nu.setText("0:00")
        self.totaal.setText("0:00")


class Volume(QWidget):
    """Luidspreker (klik: geluid uit of aan) en een schuif. Signaal veranderd(waarde 0..100, uit)."""
    veranderd = Signal(int, bool)

    def __init__(self, waarde: int = 70, kleur: str = "tekst2", breedte: int = 110):
        super().__init__()
        self.kleur = kleur          # Video's: wit, op het beeld
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.uit = False
        self.knop = ronde_knop("geluid", t("Geluid uit (F7)", "Mute (F7)"), klein=True)
        self.knop.clicked.connect(self.wissel)
        self.schuif = Schuif()
        self.schuif.setObjectName("volumeschuif")
        self.schuif.setRange(0, 100)
        self.schuif.setValue(waarde)
        self.schuif.setFixedWidth(breedte)
        self.schuif.setAccessibleName(t("Volume", "Volume"))
        self.schuif.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.schuif.valueChanged.connect(self._schuif)
        lay.addWidget(self.knop)
        lay.addWidget(self.schuif)
        self._icoon()

    @property
    def waarde(self) -> int:
        return self.schuif.value()

    def zet(self, waarde: int) -> None:
        self.schuif.setValue(max(0, min(100, waarde)))

    def stap(self, delta: int) -> None:
        self.uit = False
        self.zet(self.waarde + delta)
        self._icoon()
        self.veranderd.emit(self.waarde, self.uit)

    def wissel(self) -> None:
        self.uit = not self.uit
        self._icoon()
        self.veranderd.emit(self.waarde, self.uit)

    def _schuif(self, _v: int) -> None:
        if self.uit:
            self.uit = False
        self._icoon()
        self.veranderd.emit(self.waarde, self.uit)

    def _icoon(self) -> None:
        stil = self.uit or self.waarde == 0
        self.knop.setIcon(lijn_icoon("geluid_uit" if stil else "geluid", self.kleur, 20, gekozen=None))
        self.knop.setIconSize(QSize(20, 20))
        self.knop.setToolTip(t("Geluid aan (F7)", "Unmute (F7)") if self.uit else t("Geluid uit (F7)", "Mute (F7)"))
        self.schuif.setToolTip(platte_tip(t(f"Volume {self.waarde}%", f"Volume {self.waarde}%")))


def schuif_stijl() -> str:
    """De stijl van de schuiven: dun, rood waar je al bent."""
    return f"""
        QSlider#tijdschuif::groove:horizontal, QSlider#volumeschuif::groove:horizontal {{
            height: 4px; background: {K['rand']}; border-radius: 2px; }}
        QSlider#tijdschuif::sub-page:horizontal, QSlider#volumeschuif::sub-page:horizontal {{
            background: {K['accent']}; border-radius: 2px; }}
        QSlider#tijdschuif::handle:horizontal, QSlider#volumeschuif::handle:horizontal {{
            background: {K['vlak']}; border: 2px solid {K['accent']}; width: 10px; height: 10px; margin: -5px 0;
            border-radius: 7px; }}
        QSlider#tijdschuif::handle:horizontal:disabled {{ border-color: {K['rand_sterk']}; }}
    """
