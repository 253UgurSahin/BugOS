"""The look of BugOS Welcome around the pages: the step dashes on top and the soft, blurred background.

Belongs to /usr/bin/bugos-welcome. (Since the 2026-12 redesign, step 10: one question per screen, big and
friendly, on a blurred version of your wallpaper; dashes on top show how far you are.)
"""

from __future__ import annotations

import bugos_ui
from bugos_ui import K, achtergrond_beeld, platte_tip, px, t
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget


class Stappenbalk(QWidget):
    """The dashes on top: done steps small and dark, the step you are on a red dash, the rest light grey."""

    def __init__(self, stappen: list[str]):
        super().__init__()
        self.stappen = stappen
        self.huidig = 0
        self.setFixedHeight(px(28))
        # Just as wide as the dashes: they sit in the middle of the title bar, and the rest of it drags the window.
        self.setFixedWidth(px(28) + max(0, len(stappen) - 1) * (px(6) + px(6)))
        self._naam()

    def zet(self, i: int) -> None:
        self.huidig = i
        self._naam()
        self.update()

    def _naam(self) -> None:
        # For screen readers (and a tooltip): which step this is, in words.
        n = len(self.stappen)
        tekst = t(f"Stap {self.huidig + 1} van {n}: {self.stappen[self.huidig]}",
                  f"Step {self.huidig + 1} of {n}: {self.stappen[self.huidig]}") if n else ""
        self.setAccessibleName(tekst)
        self.setToolTip(platte_tip(tekst))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        stip, streep, ruimte = px(6), px(28), px(6)
        breed = streep + (len(self.stappen) - 1) * stip + (len(self.stappen) - 1) * ruimte
        x = (self.width() - breed) / 2
        y = (self.height() - stip) / 2
        for i in range(len(self.stappen)):
            if i == self.huidig:
                p.setBrush(QColor(K["accent"]))
                p.drawRoundedRect(QRectF(x, y, streep, stip), stip / 2, stip / 2)
                x += streep + ruimte
                continue
            p.setBrush(QColor(K["tekst"] if i < self.huidig else K["rand_sterk"]))
            p.drawEllipse(QRectF(x, y, stip, stip))
            x += stip + ruimte


_WAZIG: dict[tuple[bool, int, int], QPixmap] = {}


def wazige_achtergrond(donker: bool, maat: QSize) -> QPixmap:
    """The wallpaper, blurred and faded (light: almost white, dark: almost black), to sit behind the questions.

    Blurring by shrinking to a few dozen pixels and scaling back up smoothly: cheap and soft enough."""
    sleutel = (donker, maat.width(), maat.height())
    if sleutel in _WAZIG:
        return _WAZIG[sleutel]
    uit = QPixmap(maat)
    uit.fill(QColor(K["achter"]))
    beeld = achtergrond_beeld(donker)   # (decoded once, not again for every new window size)
    if not beeld.isNull() and maat.width() > 0 and maat.height() > 0:
        klein = QPixmap.fromImage(beeld.scaled(QSize(32, 20), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                               Qt.TransformationMode.SmoothTransformation))
        groot = klein.scaled(maat, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
        p = QPainter(uit)
        p.drawPixmap(0, 0, groot)
        waas = QColor(K["achter"])
        waas.setAlphaF(0.86 if not donker else 0.82)
        p.fillRect(uit.rect(), waas)
        p.end()
    if len(_WAZIG) > 8:
        _WAZIG.clear()
    _WAZIG[sleutel] = uit
    return uit


class WazigVlak(QWidget):
    """A widget that paints the blurred wallpaper behind everything in it (the Welcome window)."""

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.drawPixmap(0, 0, wazige_achtergrond(bugos_ui.DONKER, self.size()))


class Keuzerondje(QWidget):
    """The caption under a choice card: a round mark (the accent colour with a tick when chosen) and the name.

    Clicking it clicks the card, so the whole column works as one choice."""

    def __init__(self, tekst: str, kaart):
        super().__init__()
        self.tekst = tekst
        self.kaart = kaart
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(px(28))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        kaart.toggled.connect(lambda _=False: self.update())

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.kaart.click()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = self.font()
        f.setPixelSize(px(15))
        f.setWeight(f.Weight.DemiBold if self.kaart.isChecked() else f.Weight.Normal)
        p.setFont(f)
        r = px(9)
        breed = 2 * r + px(10) + p.fontMetrics().horizontalAdvance(self.tekst)
        x = (self.width() - breed) / 2
        midden = self.height() / 2
        rondje = QRectF(x, midden - r, 2 * r, 2 * r)
        if self.kaart.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(K["accent"]))
            p.drawEllipse(rondje)
            pen = p.pen()
            pen.setStyle(Qt.PenStyle.SolidLine)
            pen.setColor(QColor(K["accent_tekst"]))
            pen.setWidthF(px(2))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            cx, cy = rondje.center().x(), rondje.center().y()
            p.drawPolyline([QPointF(cx - r * 0.42, cy + r * 0.02), QPointF(cx - r * 0.1, cy + r * 0.34),
                            QPointF(cx + r * 0.45, cy - r * 0.3)])
        else:
            pen = p.pen()
            pen.setColor(QColor(K["rand_sterk"]))
            pen.setWidthF(px(1.5))
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(rondje.adjusted(0.75, 0.75, -0.75, -0.75))
        p.setPen(QColor(K["tekst"]))
        p.drawText(QRectF(x + 2 * r + px(10), 0, self.width(), self.height()),
                   int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.tekst)
