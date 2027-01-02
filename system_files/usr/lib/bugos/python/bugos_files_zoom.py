"""Zoom in Files, like the Windows Explorer: Ctrl + mouse wheel, Ctrl+Plus, Ctrl+Minus and Ctrl+0 (back to normal),
and the slider under View > Icon size, make the tiles bigger or smaller (from small to extra large),
or the rows of the list and the columns (with bigger icons and thumbnails).

Every view keeps its own size, like Windows does per view: the tiles can be big while the list stays compact. The
sizes are kept in ~/.config/bugos/bestanden-zoom (JSON), next to the chosen view (bestanden-weergave, see
bugos_files_kolommen), so the next window opens the same way.

Thumbnails follow the size and the screen: on a HiDPI screen (devicePixelRatio 2) a tile asks for a thumbnail of
twice its size in pixels, so a photo stays sharp instead of being blown up (bugos_files_tegels, Voorbeelden)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

from bugos_ui import K, platte_tip, px, ronde_knop, t
from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QMenu, QSlider, QWidget, QWidgetAction

# The sizes each view can have, as a factor of the normal size (1.0). Small steps, so zooming feels smooth.
ZOOM_STEPS: dict[str, tuple[float, ...]] = {
    # Tiles: from small icons (a name under a small picture) to extra large (a big photo per tile).
    "tegels": (0.5, 0.625, 0.75, 0.875, 1.0, 1.125, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0),
    # The list (details): compact rows to big rows with a thumbnail you can recognise.
    "details": (0.75, 0.875, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0),
    # The columns: a little smaller to quite a bit bigger (the columns get wider too).
    "kolommen": (0.875, 1.0, 1.25, 1.5, 1.75, 2.0),
}
DEFAULT_ZOOM = 1.0
WHEEL_STEP = 120   # one notch of a mouse wheel (QWheelEvent.angleDelta); a touchpad gives smaller bits


def zoom_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "bestanden-zoom"


def nearest_step(view: str, value: float) -> int:
    """The index of the step closest to value (a value from an older or hand-edited file still lands on a step)."""
    steps = ZOOM_STEPS.get(view, (DEFAULT_ZOOM,))
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = DEFAULT_ZOOM
    if not math.isfinite(value):
        value = DEFAULT_ZOOM
    return min(range(len(steps)), key=lambda i: (abs(steps[i] - value), steps[i]))


def step_zoom(view: str, value: float, steps: int) -> float:
    """value moved steps steps up (bigger) or down (smaller), never past the smallest or the biggest size."""
    reeks = ZOOM_STEPS.get(view, (DEFAULT_ZOOM,))
    i = max(0, min(len(reeks) - 1, nearest_step(view, value) + steps))
    return reeks[i]


def read_zoom() -> dict[str, float]:
    """The size of each view, from bestanden-zoom; normal (1.0) for a view that is not in it, or a broken file."""
    uit = {view: DEFAULT_ZOOM for view in ZOOM_STEPS}
    try:
        data = json.loads(zoom_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return uit
    if isinstance(data, dict):
        for view in ZOOM_STEPS:
            if view in data and isinstance(data[view], (int, float)) and not isinstance(data[view], bool):
                uit[view] = ZOOM_STEPS[view][nearest_step(view, data[view])]
    return uit


def save_zoom(levels: dict[str, float]) -> bool:
    """Keep the sizes for the next window (written next to it first, then swapped in: never half a file)."""
    pad = zoom_path()
    data = {view: float(levels[view]) for view in ZOOM_STEPS if view in levels}
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_name(pad.name + ".nieuw")
        tijdelijk.write_text(json.dumps(data) + "\n", encoding="utf-8")
        tijdelijk.replace(pad)
        return True
    except OSError:
        return False   # not kept: the next window starts at the normal size, nothing worse


def thumbnail_bucket(pixels: float) -> int:
    """The thumbnail size (in real pixels) for a picture that is drawn pixels wide or high on the screen: the
    freedesktop sizes 256 (large), 512 (x-large) and 1024 (xx-large). Never smaller than 256."""
    for maat in (256, 512, 1024):
        if pixels <= maat:
            return maat
    return 1024


def zoom_percent(value: float) -> str:
    return f"{round(value * 100)}%"


class WheelZoom(QObject):
    """Ctrl + mouse wheel over a view: zoom instead of scrolling. Installed on the viewports of the views.

    A mouse wheel gives 120 per notch: one step. A touchpad gives small bits: they add up, so a long swipe is several
    steps and a tiny one nothing. Without Ctrl the view scrolls, as always."""

    def __init__(self, step, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.step = step       # called with +1 (bigger) or -1 (smaller)
        self.rest = 0

    def eventFilter(self, ding, e) -> bool:  # noqa: N802
        if e.type() != QEvent.Type.Wheel or not (e.modifiers() & Qt.KeyboardModifier.ControlModifier):
            return False
        delta = e.angleDelta().y() or e.angleDelta().x()
        if self.rest and (delta > 0) != (self.rest > 0):
            self.rest = 0   # the other way round: start counting again
        self.rest += delta
        while abs(self.rest) >= WHEEL_STEP:
            richting = 1 if self.rest > 0 else -1
            self.rest -= richting * WHEEL_STEP
            self.step(richting)
        e.accept()
        return True


class ResizeWatch(QObject):
    """Calls back when the widget it watches gets another size or is shown (the tiles fit the view again)."""

    def __init__(self, callback, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.callback = callback

    def eventFilter(self, ding, e) -> bool:  # noqa: N802
        if e.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.callback()
        return False


class ZoomControl(QWidget):
    """Under View > Icon size: a smaller button, a slider and a
    bigger button. changed(value) fires with the new size when you use it; set_view() shows a view's size without
    firing."""

    changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("zoombalk")
        self.view = "tegels"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(8), px(4), px(8), px(4))
        lay.setSpacing(2)
        self.kleiner = ronde_knop("uitzoomen", t("Kleiner (Ctrl+min)", "Smaller (Ctrl+Minus)"), klein=True)
        self.groter = ronde_knop("inzoomen", t("Groter (Ctrl+plus)", "Bigger (Ctrl+Plus)"), klein=True)
        for k in (self.kleiner, self.groter):
            k.setIconSize(QSize(16, 16))
            k.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # the keys are Ctrl+Plus and Ctrl+Minus; Tab goes to the slider
        self.schuif = QSlider(Qt.Orientation.Horizontal)
        self.schuif.setObjectName("zoomschuif")
        self.schuif.setFixedWidth(px(110))
        self.schuif.setPageStep(1)
        self.schuif.setSingleStep(1)
        self.schuif.setCursor(Qt.CursorShape.PointingHandCursor)
        self.schuif.setAccessibleName(t("Grootte van de pictogrammen", "Icon size"))
        self.setStyleSheet(self.stijl())
        lay.addWidget(self.kleiner)
        lay.addWidget(self.schuif)
        lay.addWidget(self.groter)
        self.kleiner.clicked.connect(lambda: self.schuif.setValue(self.schuif.value() - 1))
        self.groter.clicked.connect(lambda: self.schuif.setValue(self.schuif.value() + 1))
        self.schuif.valueChanged.connect(self._schuif)
        self.set_view("tegels", DEFAULT_ZOOM)

    @staticmethod
    def stijl() -> str:
        """A small, quiet slider and small buttons for a menu (those of every app are made for a settings page)."""
        return f"""
QPushButton#rond_klein {{ min-width: {px(28)}px; max-width: {px(28)}px; min-height: {px(28)}px; max-height: {px(28)}px;
  border-radius: {px(28) // 2}px; }}
QSlider#zoomschuif {{ min-height: 24px; max-height: 24px; }}
QSlider#zoomschuif::groove:horizontal {{ height: 4px; border-radius: 2px; background: {K['rand_sterk']}; }}
QSlider#zoomschuif::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {K['tekst3']}; }}
QSlider#zoomschuif::handle:horizontal {{ width: 16px; height: 16px; margin: -7px 0; border-radius: 8px;
  background: #FFFFFF; border: 1px solid {K['rand_sterk']}; }}
QSlider#zoomschuif::handle:horizontal:hover {{ border-color: {K['accent']}; }}
QSlider#zoomschuif[ring="true"]::handle:horizontal {{ border: 3px solid {K['accent']}; }}
"""

    def value(self) -> float:
        return ZOOM_STEPS[self.view][self.schuif.value()]

    def set_view(self, view: str, value: float) -> None:
        """Show this view's steps and its size now, without firing changed."""
        self.view = view if view in ZOOM_STEPS else "tegels"
        stappen = ZOOM_STEPS[self.view]
        self.schuif.blockSignals(True)
        self.schuif.setRange(0, len(stappen) - 1)
        self.schuif.setValue(nearest_step(self.view, value))
        self.schuif.blockSignals(False)
        self._bijwerken()

    def _schuif(self, _i: int) -> None:
        self._bijwerken()
        self.changed.emit(self.value())

    def _bijwerken(self) -> None:
        i, laatste = self.schuif.value(), self.schuif.maximum()
        self.kleiner.setEnabled(i > 0)
        self.groter.setEnabled(i < laatste)
        tip = t(f"Grootte: {zoom_percent(self.value())} (Ctrl + muiswiel, Ctrl+0: normaal)",
                f"Size: {zoom_percent(self.value())} (Ctrl + mouse wheel, Ctrl+0: normal)")
        self.schuif.setToolTip(platte_tip(tip))
        self.schuif.setAccessibleDescription(zoom_percent(self.value()))


def zoom_shortcuts(venster: QWidget, bigger, smaller, reset) -> list[QShortcut]:
    """Ctrl+Plus (also Ctrl+= and the + on the number pad, like Windows), Ctrl+Minus and Ctrl+0. One shortcut per
    action with all its keys: two shortcuts on the same key would cancel each other out in Qt."""
    uit = []
    for toetsen, doe in ((("Ctrl++", "Ctrl+=", "Ctrl+Shift+="), bigger), (("Ctrl+-", "Ctrl+_"), smaller),
                         (("Ctrl+0",), reset)):
        sc = QShortcut(venster)
        sc.setKeys([QKeySequence(k) for k in toetsen])
        sc.activated.connect(lambda f=doe: f())
        uit.append(sc)
    return uit


class Zoom:
    """Zooming: a part of the Files window (Bestanden in bugos_files_venster inherits it, like Navigeren and
    Bewerken). The window has self.lijst (tiles), self.details (list), self.kolommen (columns), self.voorbeelden and
    the View menu; zoom_setup() is called once they are made."""

    def zoom_setup(self) -> None:
        self.zoom_levels = read_zoom()
        self.zoom_balk = ZoomControl()
        self.zoom_balk.changed.connect(lambda v: self.set_zoom(v))
        self.size_menu = QMenu(t("Pictogramgrootte", "Icon size"), self)    # a part of the View menu (bugos_files_bar)
        slider = QWidgetAction(self.size_menu)
        slider.setDefaultWidget(self.zoom_balk)
        self.size_menu.addAction(slider)
        self.zoom_wiel = WheelZoom(self.zoom_step, self)
        for vp in (self.lijst.viewport(), self.details.viewport(), self.kolommen.viewport()):
            vp.installEventFilter(self.zoom_wiel)
        self.kolommen.wiel_filter = self.zoom_wiel   # also on every column it makes later
        self.tile_watch = ResizeWatch(self.fit_tiles, self)
        self.lijst.installEventFilter(self.tile_watch)
        for kolom in self.kolommen.kolom_lijsten():
            kolom.viewport().installEventFilter(self.zoom_wiel)
        self.zoom_toetsen = zoom_shortcuts(self, lambda: self.zoom_step(1), lambda: self.zoom_step(-1),
                                           self.zoom_reset)
        for view in ZOOM_STEPS:
            self.apply_zoom(view)
        self.zoom_balk.set_view(self.zoom_view(), self.zoom_levels[self.zoom_view()])

    def zoom_view(self) -> str:
        """Which view's size the keys and the slider change now: the tiles (also in the trash), the list or the
        columns."""
        weergave = self.weergave()
        if weergave is self.details:
            return "details"
        if weergave is self.kolommen:
            return "kolommen"
        return "tegels"

    def zoom_step(self, steps: int) -> None:
        if getattr(self, "in_computer", False):
            return   # Storage has no tiles to zoom
        view = self.zoom_view()
        self.set_zoom(step_zoom(view, self.zoom_levels[view], steps))

    def zoom_reset(self) -> None:
        if not getattr(self, "in_computer", False):
            self.set_zoom(DEFAULT_ZOOM)

    def set_zoom(self, value: float, view: str | None = None) -> None:
        """The size of a view (the current one by default): drawn at once, the slider follows, kept for next time."""
        view = view or self.zoom_view()
        value = ZOOM_STEPS[view][nearest_step(view, value)]
        if value != self.zoom_levels.get(view):
            self.zoom_levels[view] = value
            self.apply_zoom(view)
            save_zoom(self.zoom_levels)
        if view == self.zoom_view():
            self.zoom_balk.set_view(view, value)

    def apply_zoom(self, view: str) -> None:
        """Give a view its size: the tile grid, the row height of the list, the rows and widths of the columns. The
        item under the selection stays in sight."""
        value = self.zoom_levels.get(view, DEFAULT_ZOOM)
        if view == "tegels":
            self.fit_tiles()
            weergave = self.lijst
        elif view == "details":
            self.details.zet_zoom(value)
            weergave = self.details
        else:
            self.kolommen.zet_zoom(value)
            weergave = self.kolommen
        self.zoom_thumbnails()
        huidig = weergave.currentIndex()
        if huidig.isValid() and weergave is not self.kolommen:
            # Not the columns: zet_zoom() already showed every column's chosen row and scrolled to the deepest
            # column; QColumnView.scrollTo() would slide back to the chosen row's column and cut off the preview.
            weergave.scrollTo(huidig)
        weergave.viewport().update()

    def fit_tiles(self) -> None:
        """The tiles at the chosen size, but never wider than the view (large letters, zoomed in, a narrow window):
        then they are drawn as big as fits, and at the chosen size again when the window gets wider. Measured as if
        the scroll bar is there, so it showing up or going away never makes the tiles jump back and forth."""
        if not hasattr(self, "zoom_levels"):
            return
        lijst = self.lijst
        tekenaar = lijst.itemDelegate()
        value = self.zoom_levels.get("tegels", DEFAULT_ZOOM)
        room = 0
        if lijst.isVisible():
            room = lijst.maximumViewportSize().width() - lijst.verticalScrollBar().sizeHint().width()
        zoom = tekenaar.fit_zoom(value, room)
        if zoom == tekenaar.zoom and lijst.gridSize() == tekenaar.maat(zoom):
            return
        tekenaar.zoom = zoom
        lijst.setGridSize(tekenaar.maat(zoom))
        lijst.viewport().update()

    def zoom_thumbnails(self) -> None:
        """How big the thumbnails must be: the biggest picture any view draws now, times the screen's pixel ratio."""
        dpr = max(1.0, self.devicePixelRatioF())
        tegel = self.lijst.itemDelegate().preview_size(self.zoom_levels.get("tegels", DEFAULT_ZOOM))
        nodig = max(tegel.width(), tegel.height(), self.details.icon_size(), self.kolommen.icon_size()) * dpr
        self.voorbeelden.zet_maat(thumbnail_bucket(nodig))

    def zoom_follow_view(self) -> None:
        """Another view (or the trash): the slider shows that view's size."""
        if not hasattr(self, "zoom_balk"):
            return
        view = self.zoom_view()
        self.zoom_balk.set_view(view, self.zoom_levels[view])
