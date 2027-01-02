"""BugOS Bestanden: de tegels rechts in het venster.

Jip-en-Janneke: voorbeeldjes van foto's en documenten (op de achtergrond geladen),
het tekenen van mappen en papiertjes, en de volgorde (mappen eerst, 'Foto 2' voor 'Foto 10').
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from collections.abc import Iterator
import os
import threading
import zipfile
from pathlib import Path

import bugos_pictures
import bugos_ui
from bugos_base import platte_tip, visible_name
from bugos_drives import mooie_maat
from bugos_file_kinds import (
    BOX, KIND_OF, LABEL, UNKNOWN, extension, found_by, kind_of, label_colour, picture, small_picture, type_name,
)
from bugos_ui import K, lijn_pixmap, px, t, zoeksleutel
from bugos_files_plekken import AFBEELDING, ODF, PAD_ROL, plek_namen, systeem_map, thuis, toon_naam
from bugos_files_appdata import AppDataProxy
from bugos_files_drive import system_locked, system_note
from bugos_files_links import FILE, KIND_ROL, NOWHERE, SILENT, broken_name, folder_look, item_kind, mark_words, row_kind, silent_name
from bugos_files_programs import APP_ICON_ROL, TEKEN_ROL
from bugos_files_silent import drive_of
from PySide6.QtCore import (
    QByteArray, QCollator, QDate, QEvent, QItemSelectionModel, QLocale, QModelIndex, QObject, QPointF, QRectF, QRunnable, QSize, QSortFilterProxyModel, Qt, QThreadPool,
    QTimer, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QFocusEvent, QFont, QFontMetrics, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import QFileSystemModel, QStyle, QStyledItemDelegate


# ============================================================ voorbeelden ===

def _thumb_plek(pad: str) -> tuple[str, str, Path]:
    uri = QUrl.fromLocalFile(pad).toString(QUrl.ComponentFormattingOption.FullyEncoded)
    naam = hashlib.md5(uri.encode()).hexdigest() + ".png"
    return uri, naam, Path(os.environ.get("XDG_CACHE_HOME", thuis() / ".cache")) / "thumbnails"


# The freedesktop thumbnail folders and the size of their pictures (the longest side, in pixels).
THUMB_MAPPEN = (("xx-large", 1024), ("x-large", 512), ("large", 256), ("normal", 128))


def freedesktop_voorbeeld(pad: str, minimaal: int = 0, stopped: threading.Event = bugos_pictures.NEVER) -> QImage:
    """Heeft KDE of een ander programma al een voorbeeldje gemaakt? Gebruik dat (als het bij deze versie
    van het bestand hoort: Thumb::MTime).

    minimaal: the size the tile needs (in real pixels). A thumbnail that is clearly smaller (Dolphin's 'normal' one
    of 128 px, for a tile of 220 px on a HiDPI screen) is only used when there is nothing better: blown up it looks
    blurry. An empty QImage when there is none at all."""
    _uri, naam, cache = _thumb_plek(pad)
    try:
        mtime = str(int(os.stat(pad).st_mtime))
    except OSError:
        mtime = ""
    reserve = QImage()
    for maat, _px in THUMB_MAPPEN:
        p = cache / maat / naam
        if p.exists():
            beeld = bugos_pictures.read(p, stopped=stopped)
            oud = beeld.text("Thumb::MTime")
            if beeld.isNull() or (oud and mtime and oud != mtime):
                continue
            if max(beeld.width(), beeld.height()) * 1.25 >= minimaal:
                return beeld
            if reserve.isNull():
                reserve = beeld
    return reserve


def bewaar_voorbeeld(pad: str, beeld: QImage) -> None:
    """Het gemaakte voorbeeldje bewaren zoals freedesktop dat doet, zodat het de volgende keer niet opnieuw
    hoeft (ook Dolphin gebruikt het dan) (U197). In the folder that fits its size (large, x-large, xx-large)."""
    uri, naam, cache = _thumb_plek(pad)
    langste = max(beeld.width(), beeld.height())
    soort = next((m for m, maat in reversed(THUMB_MAPPEN) if langste <= maat and maat >= 256), "xx-large")
    try:
        map_ = cache / soort
        map_.mkdir(parents=True, exist_ok=True, mode=0o700)   # alleen voor jou, zoals freedesktop wil (U201)
        beeld.setText("Thumb::URI", uri)
        beeld.setText("Thumb::MTime", str(int(os.stat(pad).st_mtime)))
        import tempfile
        fd, tijdelijk = tempfile.mkstemp(prefix=f".{naam}.", suffix=".bugos", dir=map_)   # elke schrijver een eigen naam
        os.close(fd)
        if beeld.save(tijdelijk, "PNG"):
            os.chmod(tijdelijk, 0o600)
            os.replace(tijdelijk, map_ / naam)
        else:
            os.unlink(tijdelijk)
    except OSError:
        pass


# Een tegel tekent een voorbeeldje van zo'n 120 px breed: 256 px is ruim genoeg (ook op 200%), en een map met
# duizenden foto's past zo in het geheugen (U170). Zoomed in (bugos_files_zoom) the tiles ask for 512 or 1024 px.
VOORBEELD_MAAT = 256
CACHE_MAX = 400   # zoveel voorbeeldjes onthouden we, de oudste gaan eruit (U170)


def cache_max(maat: int) -> int:
    """How many thumbnails to keep at this size: about the same memory as 400 of 256 px (big tiles: fewer fit on the
    screen anyway)."""
    return max(40, int(CACHE_MAX * (VOORBEELD_MAAT / max(maat, VOORBEELD_MAAT)) ** 2 * 1.2)) if maat > VOORBEELD_MAAT \
        else CACHE_MAX


def _met_programma(cmd: list[str], uit: Path, stopped: threading.Event) -> QImage:
    """Een voorbeeld laten maken door een ander programma (pdftoppm, ffmpegthumbnailer) als het er is."""
    bugos_pictures.run(cmd, stopped=stopped)
    beeld = bugos_pictures.read(uit, stopped=stopped)
    uit.unlink(missing_ok=True)
    return beeld


def pdf_of_video_voorbeeld(pad: str, maat: int = VOORBEELD_MAAT, stopped: threading.Event = bugos_pictures.NEVER) -> QImage:
    """PDF's en video's: zelf een voorbeeld maken (Bestanden vulde ~/.cache/thumbnails niet zelf) (U172)."""
    import tempfile
    ext = Path(pad).suffix.lower()
    with tempfile.TemporaryDirectory(prefix="bugos-voorbeeld-") as map_:
        if ext == ".pdf":
            return _met_programma(["pdftoppm", "-png", "-singlefile", "-f", "1", "-l", "1", "-scale-to",
                                   str(maat), pad, str(Path(map_) / "v")], Path(map_) / "v.png", stopped)
        if ext in (".mp4", ".mkv", ".webm", ".mov", ".avi"):
            return _met_programma(["ffmpegthumbnailer", "-i", pad, "-o", str(Path(map_) / "v.png"), "-s",
                                   str(maat)], Path(map_) / "v.png", stopped)
    return QImage()


def document_picture(pad: str, stopped: threading.Event) -> QImage:
    """The picture of the first page that LibreOffice keeps in a document: a few kB, at most 256 pixels. Nothing when it is
    far larger: a document of 300 kB that somebody made can unpack to gigabytes, and opening its folder is enough."""
    with zipfile.ZipFile(pad) as z:
        info = z.getinfo("Thumbnails/thumbnail.png")
        # (Only the two ways of packing that a document may use, and only as much as we ask for: the size in the file can be
        # a lie, and then zipfile unpacks all there is.)
        if info.file_size > 4 * 1024 * 1024 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            return QImage()
        with z.open(info) as packed:
            data = packed.read(info.file_size)
    found = bugos_pictures.look(data, stopped=stopped)
    return found.image if max(found.width, found.height) <= 2048 else QImage()


def maak_voorbeeld(pad: str, maat_px: int = VOORBEELD_MAAT, stopped: threading.Event = bugos_pictures.NEVER) -> QImage:
    """A thumbnail of at most maat_px pixels on its longest side (256 normally; 512 or 1024 for big tiles on a HiDPI
    screen, see bugos_files_zoom). stopped: nobody waits for it any more."""
    ext = Path(pad).suffix.lower()
    if ext in AFBEELDING:
        beeld = bugos_pictures.read(pad, maat_px, maat_px, stopped=stopped)
        if not beeld.isNull():
            return beeld
    if ext in ODF:
        try:
            beeld = document_picture(pad, stopped)
            if not beeld.isNull():
                return beeld
        except (OSError, KeyError, zipfile.BadZipFile):
            pass
    beeld = freedesktop_voorbeeld(pad, maat_px, stopped)
    if beeld.isNull() or max(beeld.width(), beeld.height()) * 1.25 < maat_px:
        # None, or only a small one (blurry when blown up): make one of the right size, if we can.
        nieuw = pdf_of_video_voorbeeld(pad, maat_px, stopped)
        if not nieuw.isNull():
            bewaar_voorbeeld(pad, nieuw)
            beeld = nieuw
    if not beeld.isNull() and (beeld.width() > maat_px or beeld.height() > maat_px):
        beeld = beeld.scaled(maat_px, maat_px, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return beeld


def file_stamp(pad: str) -> tuple[int, int] | None:
    """When the file was last written and its size: when these change, its thumbnail is an old one."""
    try:
        st = os.stat(pad)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


class Seinen(QObject):
    klaar = Signal(str, QImage, int, int, object)   # path, thumbnail, generation, size it was made for, file_stamp
    changed = Signal(object, int)                   # files that were changed since (path: file_stamp), generation


class VoorbeeldTaak(QRunnable):
    def __init__(self, pad: str, seinen: Seinen, generatie: int = 0, maat: int = VOORBEELD_MAAT,
                 stopped: threading.Event = bugos_pictures.NEVER):
        super().__init__()
        self.pad, self.seinen, self.generatie, self.maat, self.stopped = pad, seinen, generatie, maat, stopped

    @bugos_ui.thread_run
    def run(self) -> None:
        stamp = file_stamp(self.pad)   # (before reading: written while we read is a change too)
        try:
            beeld = maak_voorbeeld(self.pad, self.maat, self.stopped)
        except Exception:  # een kapot bestand mag nooit de app laten vallen
            beeld = QImage()
        try:
            self.seinen.klaar.emit(self.pad, beeld, self.generatie, self.maat, stamp)
        except RuntimeError:  # het venster is al dicht
            pass


class LookAgain(QRunnable):
    """Which of these files were changed since their thumbnail was made? (In the background: a drive on the network can
    take its time.)"""

    def __init__(self, stamps: dict[str, tuple[int, int] | None], seinen: Seinen, generatie: int):
        super().__init__()
        self.stamps, self.seinen, self.generatie = stamps, seinen, generatie

    @bugos_ui.thread_run(failed=lambda self: self.seinen.changed.emit({}, self.generatie))
    def run(self) -> None:
        now = {pad: file_stamp(pad) for pad in self.stamps}
        try:
            self.seinen.changed.emit({pad: stamp for pad, stamp in now.items() if stamp != self.stamps[pad]}, self.generatie)
        except RuntimeError:  # the window is closed already
            pass


class AwayPool:
    """A QThreadPool for drives that can be silent (bugos_files_silent): nothing waits for its threads, also not when the program ends."""

    def __init__(self):
        self._todo: list[QRunnable] = []
        self._threads, self._lock = 0, threading.Lock()

    def start(self, task: QRunnable, _priority: int = 0) -> None:
        """The newest first, and two at a time."""
        with self._lock:
            self._todo.append(task)
            if self._threads == 2:
                return
            self._threads += 1
        threading.Thread(target=self._work, daemon=True, name="bugos-preview").start()

    def _work(self) -> None:
        while True:
            with self._lock:
                if not self._todo:
                    self._threads -= 1
                    return
                task = self._todo.pop()
            task.run()

    def clear(self) -> None:
        with self._lock:
            self._todo.clear()


class Voorbeelden(QObject):
    """Voorbeeldjes laden op de achtergrond en onthouden."""

    bijgewerkt = Signal()

    def __init__(self):
        super().__init__()
        self.cache: OrderedDict[str, QPixmap | None] = OrderedDict()
        # The size (in real pixels) thumbnails are made at now (zet_maat), and the size each one in the cache was
        # made at: a smaller one stays on screen until the bigger one is ready, so zooming in never flickers.
        self.maat = VOORBEELD_MAAT
        self.cache_maat: dict[str, int] = {}
        self.stamps: dict[str, tuple[int, int] | None] = {}   # the file_stamp of the file each one was made of
        self.drawn: set[str] = set()   # asked for since the last look at their files (_look_again)
        self.changing: dict[str, tuple[int, int] | None] = {}   # files that were changed at the last look (_changed)
        self.looking = False           # a look is still busy (one at a time, for a slow drive)
        self.generatie = 0   # na een andere map tellen de oude, nog lopende voorbeeldjes niet meer (U171)
        self.stopped = threading.Event()   # ... and what is busy with one of them stops at once (B637)
        self.bezig: set[str] = set()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)
        self.away = AwayPool()   # (the others never wait for a drive that can be silent)
        self.drawings = QThreadPool()   # SVG files: one that takes seconds does not keep the photos waiting
        self.drawings.setMaxThreadCount(1)
        self.seinen = Seinen()
        self.seinen.klaar.connect(self._klaar)
        self.seinen.changed.connect(self._changed)
        self.look = QTimer(self)
        self.look.setSingleShot(True)
        self.look.setInterval(500)
        self.look.timeout.connect(self._look_again)
        self.tik = QTimer(self)
        self.tik.setSingleShot(True)
        self.tik.setInterval(60)
        self.tik.timeout.connect(self.bijgewerkt.emit)

    def heeft_voorbeeld(self, pad: str) -> bool:
        ext = Path(pad).suffix.lower()
        return ext in AFBEELDING or ext in ODF or ext in (".pdf", ".mp4", ".mkv", ".webm", ".mov", ".avi")

    def pixmap(self, pad: str) -> QPixmap | None:
        if pad in self.cache:
            self.cache.move_to_end(pad)
            if self.cache_maat.get(pad, VOORBEELD_MAAT) < self.maat and self.cache[pad] is not None:
                self._vraag(pad)   # zoomed in: a sharper one is on its way, this one stays until then
            self._look_soon(pad)
            return self.cache[pad]
        self._vraag(pad)
        return None

    def _look_soon(self, pad: str) -> None:
        self.drawn.add(pad)
        if not self.look.isActive():
            self.look.start()

    def _look_again(self) -> None:
        """Half a second after drawing: was one of these files changed (a photo you cropped, a download that was not
        complete yet)?"""
        if self.looking:
            self.look.start()
            return
        stamps = {pad: self.stamps.get(pad) for pad in self.drawn if pad in self.cache and pad not in self.bezig}
        self.drawn.clear()
        if stamps:
            self.looking = True
            self._pool_for(*stamps).start(LookAgain(stamps, self.seinen, self.generatie))

    def _changed(self, stamps: dict[str, tuple[int, int] | None], generatie: int) -> None:
        """A new one as soon as the file stays the same, not all the time during a download or a recording. (The old one
        stays until then.)"""
        if generatie != self.generatie:
            return
        self.looking = False
        for pad, stamp in stamps.items():
            if self.changing.pop(pad, False) == stamp:
                self._vraag(pad)
            else:
                self.changing[pad] = stamp
                self._look_soon(pad)

    def _vraag(self, pad: str) -> None:
        if pad not in self.bezig and self.heeft_voorbeeld(pad):
            self.bezig.add(pad)
            # Nieuwste vraag eerst: wat je nu ziet (na snel schuiven) wacht niet achter alles wat je voorbij schoof (U512).
            self.volgnummer = getattr(self, "volgnummer", 0) + 1
            self._pool_for(pad).start(VoorbeeldTaak(pad, self.seinen, self.generatie, self.maat, self.stopped), self.volgnummer)

    def _pool_for(self, *paths: str) -> QThreadPool | AwayPool:
        if any(map(drive_of, paths)):
            return self.away
        return self.drawings if all(path.lower().endswith(".svg") for path in paths) else self.pool

    def zet_maat(self, maat: int) -> None:
        """The size thumbnails are made at from now on (bugos_files_zoom: thumbnail_bucket). Bigger: the ones on
        screen are made again, sharper (the old ones stay until then). Smaller: the ones there are good enough."""
        if maat == self.maat:
            return
        groter = maat > self.maat
        self.maat = maat
        while len(self.cache) > cache_max(self.maat):
            self._drop_oldest()
        if groter:
            self.tik.start()   # draw again: the tiles ask for the sharper ones

    def _drop_oldest(self) -> None:
        oud, _pm = self.cache.popitem(last=False)
        self.cache_maat.pop(oud, None)
        self.stamps.pop(oud, None)

    def _klaar(self, pad: str, beeld: QImage, generatie: int = 0, maat: int = VOORBEELD_MAAT, stamp=None) -> None:
        self.bezig.discard(pad)
        if generatie != self.generatie:
            return   # van een map waar je al weg bent
        same_file = stamp == self.stamps.get(pad)
        self.stamps[pad] = stamp
        if beeld.isNull() and self.cache.get(pad) is not None and same_file:
            self.cache_maat[pad] = max(maat, self.maat)   # a sharper one did not work out: keep this one, ask no more
            return
        self.cache[pad] = QPixmap.fromImage(beeld) if not beeld.isNull() else None
        self.cache.move_to_end(pad)
        # A thumbnail smaller than asked for (a small photo, or a PDF without pdftoppm) is as good as it gets.
        self.cache_maat[pad] = maat if beeld.isNull() or max(beeld.width(), beeld.height()) * 1.25 >= maat \
            else max(maat, self.maat)
        while len(self.cache) > cache_max(self.maat):
            self._drop_oldest()
        self.tik.start()

    def vergeet(self) -> None:
        """Naar een andere map: de wachtrij van de oude map weg, zodat de nieuwe meteen voorbeeldjes krijgt (U171)."""
        self.cache.clear()
        self.cache_maat.clear()
        self.stamps.clear()
        self.drawn.clear()
        self.changing.clear()
        self.looking = False
        self.let_go()
        self.stopped = threading.Event()
        self.bezig.clear()
        self.generatie += 1

    def let_go(self) -> bool:
        """Nobody waits for these previews any more. Is a thread of a QThreadPool still busy, for a moment?"""
        self.stopped.set()
        for pool in (self.pool, self.drawings, self.away):
            pool.clear()
        return any(pool.activeThreadCount() for pool in (self.pool, self.drawings))

    def stop(self) -> None:
        self.look.stop()
        self.let_go()
        for pool in (self.pool, self.drawings):
            pool.waitForDone(1500)


# ================================================================ tekenen ===

def teken_map(p: QPainter, r: QRectF, teken: str = "", k: dict[str, str] = K) -> None:
    """Een BugOS-map in twee lagen grijs (step 3 design), met eventueel een tekentje erop, zoals bij Documenten.

    In lagen, van achter naar voor: een zachte schaduw, de achterkant met het lipje, een vel papier dat er net
    uitsteekt, en de voorkant met een verloop en een lichte rand bovenaan. k: the colours of its row (row_colors)."""
    midden, donker, tekenkleur = QColor(k["map_voor"]), QColor(k["map_achter"]), QColor(k["map_teken"])
    licht = midden.lighter(106)
    onder = midden.darker(104)
    w, h = r.width(), r.height()
    straal = w * 0.085
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    # Schaduw: twee vegen onder de map, zodat hij een beetje boven het vlak zweeft.
    for dy, alfa in ((3.0, 26), (1.4, 22)):
        schaduw = QPainterPath()
        schaduw.addRoundedRect(QRectF(r.left() + 2, r.top() + h * 0.24 + dy, w - 4, h * 0.76), straal, straal)
        p.fillPath(schaduw, QColor(0, 0, 0, alfa))
    achter_verloop = QLinearGradient(0, r.top(), 0, r.bottom())
    achter_verloop.setColorAt(0, donker.lighter(104))
    achter_verloop.setColorAt(1, donker.darker(106))
    tab = QPainterPath()
    tab.addRoundedRect(QRectF(r.left(), r.top(), w * 0.42, h * 0.32), straal, straal)
    achter = QPainterPath()
    achter.addRoundedRect(QRectF(r.left(), r.top() + h * 0.1, w, h * 0.9), straal, straal)
    p.fillPath(tab.united(achter), achter_verloop)
    # Het vel papier dat er bovenuit steekt.
    vel = QPainterPath()
    vel.addRoundedRect(QRectF(r.left() + w * 0.07, r.top() + h * 0.15, w * 0.86, h * 0.5), straal * 0.7, straal * 0.7)
    p.fillPath(vel, QColor(k["tekst3"]) if bugos_ui.DONKER and k is K else QColor(k["vlak"]))
    voor = QPainterPath()
    voor_r = QRectF(r.left(), r.top() + h * 0.24, w, h * 0.76)
    voor.addRoundedRect(voor_r, straal, straal)
    verloop = QLinearGradient(0, voor_r.top(), 0, voor_r.bottom())
    verloop.setColorAt(0, licht)
    verloop.setColorAt(1, onder)
    p.fillPath(voor, verloop)
    p.setPen(QPen(QColor(255, 255, 255, 110), 1.2))
    p.drawLine(QPointF(voor_r.left() + straal, voor_r.top() + 0.8),
               QPointF(voor_r.right() - straal, voor_r.top() + 0.8))
    p.restore()
    if teken:
        m = h * 0.38
        dpr = p.device().devicePixelRatioF() if p.device() else 1.0
        pm = lijn_pixmap(teken, tekenkleur, int(m * dpr), 2.2)
        p.drawPixmap(QRectF(voor_r.center().x() - m / 2, voor_r.center().y() - m / 2 + h * 0.02, m, m), pm, QRectF())


def teken_slot(p: QPainter, folder: QRectF) -> None:
    """A small lock on a folder you can not change (System: usr, etc, ...), in the second text colour."""
    paint_badge(p, folder, "slot", "tekst2", 9)


def paint_mark(p: QPainter, r: QRectF, kind: str) -> None:
    """The mark of bugos_files_links on a folder or a paper: a shortcut that leads nowhere, or a drive that does not answer."""
    if kind == NOWHERE:
        paint_badge(p, r, "link-off", "let_op", 12)
    elif kind.startswith(SILENT):
        paint_badge(p, r, "kruis", "fout", 12)


def paint_badge(p: QPainter, r: QRectF, icon: str, colour: str, smallest: float) -> None:
    """A sign on the bottom right of a folder or a paper, drawn like the line icons: a round badge on the surface colour with a
    thin edge."""
    d = max(smallest, min(r.width(), r.height()) * 0.46)
    badge = QRectF(r.right() - d * 0.8, r.bottom() - d * 0.8, d, d)
    p.save()
    p.setPen(QPen(QColor(K["rand_sterk"]), 1))
    p.setBrush(QColor(K["vlak"]))
    p.drawEllipse(badge)
    m = d * 0.66
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = lijn_pixmap(icon, QColor(K[colour]), max(8, int(m * dpr)), 2.2)
    p.drawPixmap(QRectF(badge.center().x() - m / 2, badge.center().y() - m / 2, m, m), pm, QRectF(pm.rect()))
    p.restore()


def teken_app(p: QPainter, r: QRectF, icoon: QIcon) -> None:
    """An app's own icon in the square r (Programs > Store apps, System apps); without one, the apps line icon on a
    soft tile."""
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    if icoon is not None and not icoon.isNull():
        pm = icoon.pixmap(QSize(int(r.width() * dpr), int(r.height() * dpr)))
        if not pm.isNull():
            maat = pm.size().scaled(QSize(int(r.width() * dpr), int(r.height() * dpr)),
                                    Qt.AspectRatioMode.KeepAspectRatio)
            doel = QRectF(0, 0, maat.width() / dpr, maat.height() / dpr)
            doel.moveCenter(r.center())
            p.drawPixmap(doel, pm, QRectF(pm.rect()))
            return
    vak = QPainterPath()
    vak.addRoundedRect(r, r.width() * 0.22, r.width() * 0.22)
    p.fillPath(vak, QColor(K["accent_zacht"]))
    m = r.width() * 0.5
    pm = lijn_pixmap("apps", QColor(K["accent"]), max(8, int(m * dpr)), 2.0)
    p.drawPixmap(QRectF(r.center().x() - m / 2, r.center().y() - m / 2, m, m), pm, QRectF(pm.rect()))


def _kind_pixmap(ext: str, side: float, dpr: float, small: bool) -> QPixmap:
    """The picture of a kind of file (bugos_file_kinds), side x side points. Kept: a folder draws the same few over and over."""
    kind = KIND_OF.get(ext, UNKNOWN)
    pixels = max(8, round(side * dpr))
    label = "" if small or side < 44 else ext.upper()[:4]
    look = {"surface": QColor(K["vlak"]).name(), "edge": QColor(K["rand_sterk"]).name(), "strong": QColor(K["tekst2"]).name()}
    key = (kind.shape, kind.sign, kind.colour, label, pixels, small, *look.values())
    pm = _KIND_CACHE.get(key)
    if pm is not None:
        return pm
    from PySide6.QtSvg import QSvgRenderer
    box = 24 if small else BOX
    inside = small_picture(kind, bugos_ui.LIJN, look.__getitem__) if small else picture(kind, bugos_ui.LIJN, look.__getitem__, bool(label))
    pm = QPixmap(pixels, pixels)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {box} {box}">{inside}</svg>'
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    if label:
        middle, top, widest, height = LABEL[kind.shape]
        s = pixels / BOX
        f = QFont(p.font())
        f.setWeight(QFont.Weight.ExtraBold)
        f.setPixelSize(max(6, round(height * 1.36 * s)))   # (height: of the capitals)
        while f.pixelSize() > 6 and QFontMetrics(f).horizontalAdvance(label) > widest * s:
            f.setPixelSize(f.pixelSize() - 1)
        p.setFont(f)
        p.setPen(QColor(K["tekst2"] if kind.shape == "paper" else label_colour(kind)))
        p.drawText(QRectF((middle - widest) * s, (top - 6) * s, 2 * widest * s, (height + 12) * s), Qt.AlignmentFlag.AlignCenter, label)
    p.end()
    if len(_KIND_CACHE) > 300:
        _KIND_CACHE.clear()
    _KIND_CACHE[key] = pm
    return pm


_KIND_CACHE: dict[tuple, QPixmap] = {}


def teken_papier(p: QPainter, r: QRectF, ext: str, small: bool = False) -> None:
    """The picture of a file without a preview, as high as r and in the middle of it: its shape and colour say what kind of file it is
    (a zip is an amber folder with a zipper, a program a purple tile), and its extension is on it. small: for a row in a list."""
    side = r.height()
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = _kind_pixmap(ext, side, dpr, small)
    p.drawPixmap(QRectF(r.center().x() - side / 2, r.top(), side, side), pm, QRectF(pm.rect()))


def teken_blaadje(p: QPainter, r: QRectF, ext: str) -> None:
    """The same in front of a name in a list: as big as fits (r is a sheet there, the picture is square)."""
    side = r.height() * 1.12
    teken_papier(p, QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side), ext, small=side < 34)


def twee_regels(fm: QFontMetrics, tekst: str, breedte: int) -> list[str]:
    """Naam over hoogstens twee regels, met ... als het niet past."""
    if fm.horizontalAdvance(tekst) <= breedte:
        return [tekst]
    woorden, eerste = tekst.split(" "), ""
    for i in range(len(woorden), 0, -1):
        poging = " ".join(woorden[:i])
        if fm.horizontalAdvance(poging) <= breedte:
            eerste = poging
            rest = " ".join(woorden[i:])
            break
    if not eerste:  # één lang woord: hard afbreken
        n = len(tekst)
        while n > 1 and fm.horizontalAdvance(tekst[:n]) > breedte:
            n -= 1
        eerste, rest = tekst[:n], tekst[n:]
    return [eerste, fm.elidedText(rest, Qt.TextElideMode.ElideMiddle, breedte)] if rest else [eerste]


def is_drop_target(optie, pad: str) -> bool:
    """Is this the folder that receives what is being dragged? The window puts that folder on the view as the property
    'drop_target' while you drag (bugos_files_move.MoveCopy.highlight_tile)."""
    view = getattr(optie, "widget", None)
    return bool(pad) and view is not None and (view.property("drop_target") or "") == pad


def paint_drop_target(p: QPainter, r: QRectF, radius: float) -> None:
    """The folder that will receive a drop: a soft accent surface with an accent edge, like Windows lights it up."""
    vak = QPainterPath()
    vak.addRoundedRect(r, radius, radius)
    p.fillPath(vak, QColor(K["accent_zacht"]))
    pen = QPen(QColor(K["accent"]))
    pen.setWidthF(2.0)
    p.setPen(pen)
    p.drawPath(vak)
    p.setPen(Qt.PenStyle.NoPen)


class TegelTekenaar(QStyledItemDelegate):
    """Tekent elk bestand als een tegel: voorbeeldje boven, naam eronder.

    zoom: the size of the tiles (bugos_files_zoom; 1.0 is normal). The picture grows with it, the name under it keeps
    its letter size, like in the Windows Explorer."""

    # The picture area of a normal tile (zoom 1.0), in points: the folder, the paper and the thumbnail fit in it.
    BEELD_HOOGTE = 92

    @staticmethod
    def maat(zoom: float = 1.0) -> QSize:
        """De tegel groeit mee met 'Grote letters' (de naam eronder past dan nog) (U085), and with the zoom (the
        picture). Never narrower than a short name needs."""
        return QSize(max(px(100), px(148 * zoom)), px(72 + TegelTekenaar.BEELD_HOOGTE * zoom))

    @staticmethod
    def fit_zoom(zoom: float, width: int) -> float:
        """The biggest zoom up to zoom whose tile fits in width pixels. A tile wider than the view ran past its
        right edge (large letters, zoomed in, a narrow window): the picture cut in half and the name cut off by the
        edge instead of ending in '…'. Never smaller than the smallest tile."""
        if width <= 0 or TegelTekenaar.maat(zoom).width() <= width:
            return zoom
        fit = max(0.5, min(zoom, width / px(148)))
        while fit > 0.5 and TegelTekenaar.maat(fit).width() > width:
            fit = max(0.5, fit - 0.005)   # px() rounds: step down to the first that fits
        return fit

    @staticmethod
    def preview_size(zoom: float = 1.0) -> QSize:
        """The biggest picture a tile draws at this zoom, in points (for the size of the thumbnails)."""
        tegel = TegelTekenaar.maat(zoom)
        return QSize(tegel.width() - 10 - 2 * TegelTekenaar._rand(zoom), round(TegelTekenaar.BEELD_HOOGTE * zoom))

    @staticmethod
    def _rand(zoom: float) -> float:
        """The room left and right of the picture: 14 points, less on small tiles (the picture would get too small)."""
        return 14 if zoom >= 1 else max(6.0, 14 * zoom)

    def __init__(self, voorbeelden: Voorbeelden, bijzonder: dict[str, str], namen: dict[str, str] | None = None):
        super().__init__()
        self.voorbeelden = voorbeelden
        self.bijzonder = bijzonder
        self.namen = plek_namen() if namen is None else namen
        self.zoom = 1.0

    def sizeHint(self, _optie, _index) -> QSize:  # noqa: N802
        return self.maat(self.zoom)

    def paint(self, p: QPainter, optie, index) -> None:
        z = self.zoom
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(optie.rect).adjusted(5, 5, -5, -5)
        kind_words = ""
        gekozen = bool(optie.state & QStyle.StateFlag.State_Selected)
        boven = bool(optie.state & QStyle.StateFlag.State_MouseOver)
        pad = index.data(PAD_ROL) or ""
        drop = is_drop_target(optie, pad)
        k = bugos_ui.row_colors(gekozen and not drop)
        if drop:
            paint_drop_target(p, r, 10)   # the folder that receives what you drag
        elif gekozen or boven:
            # Chosen: a calm grey surface, like the chosen place in the sidebar (step 3 design). Under the mouse:
            # a lighter grey.
            vak = QPainterPath()
            vak.addRoundedRect(r, 10, 10)
            p.fillPath(vak, QColor(k["knop_hover"] if gekozen else K["knop"]))
        bugos_ui.paint_item_ring(p, optie, r, 10, chosen=gekozen and not drop)
        app_icoon = index.data(APP_ICON_ROL)
        is_app = isinstance(app_icoon, QIcon)
        # A level of Programs (bugos_files_programs) or App data in the home folder (bugos_files_appdata) is no
        # folder on disk, but it is one on screen.
        kind = "" if is_app else item_kind(index)
        is_map = folder_look(kind)
        rand = self._rand(z)
        plek = QRectF(r.left() + rand, r.top() + 7, r.width() - 2 * rand, self.BEELD_HOOGTE * z)
        if is_app:
            vak = QRectF(0, 0, 60 * z, 60 * z)
            vak.moveCenter(plek.center())
            teken_app(p, vak, app_icoon)
        elif is_map:
            m = QRectF(0, 0, 84 * z, 66 * z)
            m.moveCenter(plek.center())
            teken_map(p, m, index.data(TEKEN_ROL) or self.bijzonder.get(pad, ""), k)
            if system_locked(pad):
                teken_slot(p, m)
            paint_mark(p, m, kind)
        else:
            voorbeeld = self.voorbeelden.pixmap(pad) if kind == FILE else None
            if voorbeeld is not None and not voorbeeld.isNull():
                # The type in words under the name only where the picture does not say it: a document with its first page. A
                # photo or video shows itself, and a drawn file has its shape, colour and extension.
                of = kind_of(Path(pad).name)
                if of.group == "documents" and of.shape == "page":
                    kind_words = t(*type_name(Path(pad).name))
                maat = voorbeeld.size().scaled(plek.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
                doel = QRectF(0, 0, maat.width(), maat.height())
                doel.moveCenter(plek.center())
                hoek = 7 if z >= 0.75 else 5
                schaduw = QPainterPath()
                schaduw.addRoundedRect(doel.translated(0, 2), hoek, hoek)
                p.fillPath(schaduw, QColor(0, 0, 0, 40))
                rond = QPainterPath()
                rond.addRoundedRect(doel, hoek, hoek)
                p.setClipPath(rond)
                p.drawPixmap(doel, voorbeeld, QRectF(voorbeeld.rect()))
                p.setClipping(False)
                p.setPen(QPen(QColor(0, 0, 0, 30), 1))
                p.drawPath(rond)
            elif Path(pad).suffix.lower() in AFBEELDING and pad in self.voorbeelden.bezig:
                wacht = QPainterPath()
                wacht.addRoundedRect(QRectF(plek.center().x() - 50 * z, plek.center().y() - 36 * z, 100 * z, 72 * z),
                                     7, 7)
                p.fillPath(wacht, QColor(K["knop"]))
            else:
                papier = QRectF(0, 0, 62 * z, 80 * z)
                papier.moveCenter(plek.center())
                teken_papier(p, papier, Path(pad).suffix.lower().lstrip("."))
                paint_mark(p, papier, kind)
        naam = self.namen.get(pad) if is_map else None
        if is_app:
            naam = index.data(Qt.ItemDataRole.DisplayRole) or Path(pad).name
        naam = naam or toon_naam(index.data(Qt.ItemDataRole.DisplayRole) or Path(pad).name, is_map)
        notitie = system_note(pad) if is_map else ""   # a folder in System: what it is for, under its name
        f = QFont(optie.font)
        f.setPixelSize(px(14))
        if gekozen:
            f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        fm = QFontMetrics(f)
        breed = int(r.width() - 16)
        regels = [fm.elidedText(naam, Qt.TextElideMode.ElideMiddle, breed)] if notitie else twee_regels(fm, naam, breed)
        p.setPen(QColor(k["tekst"]))
        y = plek.bottom() + 6
        for regel in regels:
            p.drawText(QRectF(r.left() + 8, y, r.width() - 16, fm.height()), Qt.AlignmentFlag.AlignHCenter, regel)
            y += fm.height()
        if notitie := notitie or kind_words:
            f2 = QFont(optie.font)
            f2.setPixelSize(px(12))
            p.setFont(f2)
            fm2 = QFontMetrics(f2)
            p.setPen(QColor(k["tekst2"]))
            p.drawText(QRectF(r.left() + 2, y, r.width() - 4, fm2.height()), Qt.AlignmentFlag.AlignHCenter,
                       fm2.elidedText(notitie, Qt.TextElideMode.ElideRight, int(r.width() - 4)))
        p.restore()


# ================================================================== model ===

def _hidden_way(path: str) -> frozenset[str]:
    """What is hidden on the way to this one, with itself: '~/.config/app' has '~/.config'."""
    return frozenset(str(p) for p in (Path(path), *Path(path).parents) if p.name.startswith("."))


class FileList:
    """For a view with files. When it gets the keys, Qt puts you on the first file, also when there is no ring that shows it (a window that opens):
    the first arrow key then went to the second one. So only with the ring; else you are on no file, and that key goes to the first."""

    def on_no_file(self) -> bool:
        return not self.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)

    def focusInEvent(self, e) -> None:  # noqa: N802
        super().focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason) if self.on_no_file() else e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_End, Qt.Key.Key_PageDown) and not self.currentIndex().isValid():   # (Qt: the first one with every key)
            self.selectionModel().setCurrentIndex(self.model().index(0, 0, self.rootIndex()), QItemSelectionModel.SelectionFlag.NoUpdate)
        super().keyPressEvent(e)


class Sorteerder(QSortFilterProxyModel):
    """Mappen eerst, dan bestanden; 'Foto 2' voor 'Foto 10'. Zoeken binnen de open map. Without the hidden files, which the model has too."""

    def __init__(self):
        super().__init__()
        self.zoek = ""
        self.wortel = ""
        # 'Show hidden files' (Ctrl+H): also shows lost+found at the top of a drive.
        self.verborgen = False
        self._way: frozenset[str] = frozenset()   # the hidden folders on the way to the one that is open: without those it is not there
        # Waarop gesorteerd wordt (menu 'Sorteren op', C-01): naam, datum (nieuwste eerst), grootte (grootste
        # eerst) of soort (op extensie). Mappen staan altijd vooraan, zoals in Windows.
        self.sleutel = "naam"
        # The list view (bugos_files_details) can turn the order around with a second click on a column heading.
        # Folders stay in front either way, like in Windows.
        self.omgekeerd = False
        # Sorted on date, the folders stand among the files (bugos_files_find: Downloads): what came last is on top, also when it is a folder.
        self.mixed = False
        self.group = ""   # the filter button that is on (bugos_file_kinds.GROUPS)
        self.collator = QCollator()
        self.collator.setNumericMode(True)
        self.collator.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.namen = plek_namen()   # 'Pictures' staat als 'Afbeeldingen' bij de A (zo heet hij in beeld)

    def zet_sleutel(self, sleutel: str, omgekeerd: bool = False) -> None:
        if sleutel not in ("naam", "datum", "grootte", "soort") or (sleutel, omgekeerd) == (self.sleutel, self.omgekeerd):
            return
        self.sleutel, self.omgekeerd = sleutel, omgekeerd
        self.invalidate()   # opnieuw sorteren (sort(0) blijft gewoon aan staan)

    def set_mixed(self, mixed: bool) -> None:
        if mixed != self.mixed:
            self.mixed = mixed
            self.invalidate()

    def set_group(self, group: str) -> None:
        """Only the files of this group (bugos_file_kinds.GROUPS), "" for everything."""
        self._filter_by(group=group)

    def file_names(self) -> Iterator[str]:
        """The names of the files in the open folder, whatever the search field and the filter buttons leave out."""
        bron = self.sourceModel()
        folder = bron.index(self.wortel) if self.wortel else QModelIndex()
        for row in range(bron.rowCount(folder) if folder.isValid() else 0):
            idx = bron.index(row, 0, folder)
            name = bron.fileName(idx)
            if (self.verborgen or not name.startswith(".")) and row_kind(bron, idx) == FILE:
                yield name

    # The columns of the list view: QFileSystemModel has Name (0), Size (1), Type (2) and Date modified (3). The tiles
    # and the columns only show column 0; the list view shows all four, in the words and units of the rest of BugOS.
    def headerData(self, sectie: int, richting, rol=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if richting != Qt.Orientation.Horizontal or rol != Qt.ItemDataRole.DisplayRole:
            return None   # (Qt's file model puts an empty picture before "Name", and the headings too high)
        return {0: t("Naam", "Name"), 1: t("Grootte", "Size"), 2: t("Soort", "Type"), 3: t("Gewijzigd", "Date modified")}.get(sectie)

    def data(self, index: QModelIndex, rol=Qt.ItemDataRole.DisplayRole):
        kolom = index.column()
        if kolom and rol == Qt.ItemDataRole.DisplayRole:
            bron = self.sourceModel()
            idx = self.mapToSource(index)
            kind = row_kind(bron, idx)
            if kolom == 1:
                return mooie_maat(bron.size(idx)) if kind == FILE and bron.size(idx) >= 0 else ""
            if kolom == 2 and kind.startswith((NOWHERE, SILENT)):
                return broken_name() if kind == NOWHERE else silent_name()
            if kolom == 2:
                if bron.isDir(idx):   # a folder in System says what it is for (usr: Programs and libraries)
                    return system_note(bron.filePath(idx)) or t("Bestandsmap", "File folder")
                name = bron.fileName(idx)
                return t(*type_name(name)) if extension(name) in KIND_OF else bron.type(idx)
            if kolom == 3:
                tijd = bron.lastModified(idx)
                if not tijd.isValid():
                    return ""
                taal = QLocale()
                days = tijd.date().daysTo(QDate.currentDate())
                if days in (0, 1):   # what you are looking for is mostly from just now
                    day = t("Vandaag", "Today") if days == 0 else t("Gisteren", "Yesterday")
                    return f"{day} {tijd.toString('HH:mm') if taal.language() == QLocale.Language.C else taal.toString(tijd.time(), QLocale.FormatType.ShortFormat)}"
                if taal.language() == QLocale.Language.C:   # no language set: day-month-year, like Windows here
                    return tijd.toString("dd-MM-yyyy HH:mm")
                return taal.toString(tijd, QLocale.FormatType.ShortFormat)
        if kolom == 1 and rol == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if rol == KIND_ROL:
            return row_kind(self.sourceModel(), self.mapToSource(index))
        if rol == Qt.ItemDataRole.ToolTipRole:
            return platte_tip(self._mark_words(index) or self._about(index)) or None
        if rol == Qt.ItemDataRole.AccessibleDescriptionRole:
            return self._mark_words(index) or self._type(index) or None
        return super().data(index, rol)

    def _type(self, index: QModelIndex) -> str:
        """What kind of file it is, in words ("" for a folder): under the name of a tile, and for a screen reader."""
        bron, idx = self.sourceModel(), self.mapToSource(index)
        return t(*type_name(bron.fileName(idx))) if row_kind(bron, idx) == FILE else ""

    def _about(self, index: QModelIndex) -> str:
        """The tip of a file: its whole name (a tile has room for a part of it), type, size and date."""
        kind = self._type(index.siblingAtColumn(0))
        if not kind:
            return ""
        name, size, date = visible_name(self.sourceModel().fileName(self.mapToSource(index))), index.siblingAtColumn(1), index.siblingAtColumn(3)
        return "\n".join(filter(None, (name, " · ".join(filter(None, (kind, size.data(), date.data()))))))

    def _mark_words(self, index: QModelIndex) -> str:
        """The words with the mark on this row, "" for a row without one."""
        bron, idx = self.sourceModel(), self.mapToSource(index)
        return mark_words(bron.filePath(idx), row_kind(bron, idx))

    def _filter_by(self, **what) -> None:
        """Change what the list leaves out."""
        begin, end = getattr(self, "beginFilterChange", lambda: None), getattr(self, "endFilterChange", self.invalidateFilter)   # (Qt 6.10 and later)
        begin()
        for name, value in what.items():
            setattr(self, name, value)
        end()

    def opens(self, folder: str) -> None:
        """This folder is going to be the open one, without a search. Then leads_to(), when the views show it."""
        self._filter_by(zoek="", wortel=folder, _way=self._way | _hidden_way(folder))

    def leads_to(self, path: str) -> None:
        """path: the folder that is open, also when the columns went on to it, or a file in it that you asked for by name. Of the hidden ones only
        those on the way to it are in the list."""
        way = _hidden_way(path)
        if way != self._way and not self.verborgen:
            self._filter_by(_way=way)

    def show_hidden(self, on: bool, folder: str) -> None:
        """folder: the one that is open."""
        self._filter_by(verborgen=on, _way=_hidden_way(folder))

    def zet_zoek(self, tekst: str) -> None:
        self._filter_by(zoek=zoeksleutel(tekst.strip()))

    def hasChildren(self, ouder: QModelIndex | None = None) -> bool:  # noqa: N802
        """A folder always counts as having children, even when it is empty or still loading: the column view
        then gives it its own (empty) column instead of showing the folder as a preview, like the Finder does."""
        if ouder is None:
            ouder = QModelIndex()
        if ouder.isValid():
            bron = self.sourceModel()
            bron_idx = self.mapToSource(ouder)
            if bron is not None and bron_idx.isValid() and bron.isDir(bron_idx):
                return True
        return super().hasChildren(ouder)

    def filterAcceptsRow(self, rij: int, ouder: QModelIndex) -> bool:  # noqa: N802
        bron = self.sourceModel()
        idx = bron.index(rij, 0, ouder)
        if not self.verborgen:
            pad = bron.filePath(idx)
            if pad.startswith(".", pad.rfind("/") + 1) and pad not in self._way:
                return False
            if systeem_map(pad) and bron.filePath(ouder) == self.wortel:
                return False   # lost+found at the top of a drive (see bugos_files_plekken.systeem_map)
        if not row_kind(bron, idx):
            return False   # a pipe, a socket or a device
        if not self.zoek and not self.group:
            return True
        if bron.filePath(ouder) != self.wortel:
            return True
        name, is_file = bron.fileName(idx), row_kind(bron, idx) == FILE
        if self.group and not (is_file and kind_of(name).group == self.group):
            return False
        # Every word you typed is in the name, or is a word for its kind ('zip', 'photo': bugos_file_kinds).
        words = self.zoek.split()
        if found_by(words, zoeksleutel(name), extension(name) if is_file else ""):
            return True
        naam = self.namen.get(bron.filePath(idx))
        return bool(naam) and all(word in zoeksleutel(naam) for word in words)

    def lessThan(self, a: QModelIndex, b: QModelIndex) -> bool:  # noqa: N802
        bron = self.sourceModel()
        if type(bron) is AppDataProxy:
            # Files' model with App data in the home folder (bugos_files_appdata): compare on the QFileSystemModel
            # itself, unless one of the two is App data.
            fa, fb = bron.split(a), bron.split(b)
            if fa is not None and fb is not None:
                a, b, bron = fa, fb, bron.files
        if type(bron) is QFileSystemModel:   # (not hasattr: that took a fifth of the time of the whole sort)
            map_a, map_b = bron.isDir(a), bron.isDir(b)
        else:                                # (a drive that does not answer stays among the folders: bugos_files_rows)
            map_a, map_b = folder_look(bron.kind(a)), folder_look(bron.kind(b))
        if map_a != map_b and not (self.mixed and self.sleutel == "datum"):
            return map_a
        if self.omgekeerd:
            a, b = b, a
        if self.sleutel == "datum":
            da, db = bron.lastModified(a), bron.lastModified(b)
            if da != db:
                return da > db           # nieuwste eerst
        elif self.sleutel == "grootte" and not map_a:
            ga, gb = bron.size(a), bron.size(b)
            if ga != gb:
                return ga > gb           # grootste eerst
        elif self.sleutel == "soort":
            sa, sb = Path(bron.fileName(a)).suffix.lower(), Path(bron.fileName(b)).suffix.lower()
            if sa != sb:
                return self.collator.compare(sa, sb) < 0
        # Gelijk (of op naam): op naam, met 'Foto 2' voor 'Foto 10'.
        if map_a and self.namen:
            na = self.namen.get(bron.filePath(a)) or bron.fileName(a)
            nb = self.namen.get(bron.filePath(b)) or bron.fileName(b)
            return self.collator.compare(na, nb) < 0
        return self.collator.compare(bron.fileName(a), bron.fileName(b)) < 0
