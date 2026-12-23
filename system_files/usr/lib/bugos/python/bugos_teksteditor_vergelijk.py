"""Compare two files side by side in the BugOS Teksteditor (step 3b design).

Jip-en-Janneke:
  - Left the other file (an older version, say), right the file you are working on.
  - What is only on the left is light red, what is new on the right light green; inside a changed line the words
    that differ are a little darker.
  - The arrow in the middle takes that change over from the left, with one click (Ctrl+Z puts it back). With the
    keyboard: Up and Down go along the changes, Enter takes one over.
  - '3 differences' at the top, with up and down to jump from one to the next.
The comparing itself (which lines, which words) is in bugos_teksteditor.py, without a window.
"""
from __future__ import annotations

import bisect
import functools
import os
from collections.abc import Callable
from pathlib import Path

import bugos_accessible
import bugos_files_silent as silent
import bugos_teksteditor as te
import bugos_ui
from bugos_ui import K, label, lijn_icoon, t
from PySide6.QtCore import (QDateTime, QLocale, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, QStringListModel, Qt,
                            Signal)
from PySide6.QtGui import (QColor, QFont, QPainter, QPen, QTextBlockFormat, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QTextEdit, QVBoxLayout, QWidget


def tijd_tekst(pad: Path | None) -> str:
    """'today 10:41', 'yesterday 16:02' or a date: when a file was last saved."""
    info = silent.ask(pad) if pad is not None else None
    if not isinstance(info, os.stat_result):
        return ""
    moment = QDateTime.fromSecsSinceEpoch(int(info.st_mtime))
    dagen = moment.date().daysTo(QDateTime.currentDateTime().date())
    uur = QLocale().toString(moment.time(), QLocale.FormatType.ShortFormat)
    if dagen == 0:
        return t(f"vandaag {uur}", f"today {uur}")
    if dagen == 1:
        return t(f"gisteren {uur}", f"yesterday {uur}")
    return QLocale().toString(moment.date(), QLocale.FormatType.ShortFormat)


def count_text(n: int) -> str:
    if n == 0:
        return t("Geen verschillen", "No differences")
    if n == 1:
        return t("1 verschil", "1 difference")
    return t("{n} verschillen", "{n} differences").format(n=n)


def spoken(lines: list[str]) -> str:
    """These lines for a screen reader: in short, without an end sign (the next piece starts after it)."""
    text = " ".join(" ".join(lines[:20]).split())
    text = text if len(text) <= 200 else text[:199] + "…"
    return text.rstrip(".") or t("lege regel", "blank line")


EXACT = "application/x-bugos-text"


def for_clipboard(text: str) -> QMimeData:
    """This text as it is. (Qt itself makes ordinary spaces of the no-break spaces in what you copy, B458.) What other
    programs cannot have goes along in a format of our own, so that nothing is lost when you move text in the editor."""
    # An object that Qt makes. With one of Python still on the clipboard when the program ends, Qt can clean it up after
    # Python has gone: a crash.
    model = QStringListModel([""])
    data = model.mimeData([model.index(0)])
    data.clear()
    data.setText(te.DAMAGED.sub("\ufffd", text))
    if te.NOT_IN_A_SHEET.search(text):
        data.setData(EXACT, text.encode("utf-8", "surrogateescape"))
    return data


def exact_text(data: QMimeData) -> str:
    """The text in that format of our own, or nothing."""
    return bytes(data.data(EXACT)).decode("utf-8", "surrogateescape")


def _tint(sleutel: str, alfa: int) -> QColor:
    c = QColor(K[sleutel])
    c.setAlpha(alfa)
    return c


def mark(key: str, alpha: int) -> QTextCharFormat:
    """A tint under words. In a contrast theme, where you hardly see a tint: the colour itself, with letters in that of the page (B719)."""
    look = QTextCharFormat()
    if bugos_ui.CONTRAST:
        look.setForeground(QColor(K["vlak"]))
    look.setBackground(_tint(key, 255 if bugos_ui.CONTRAST else alpha))
    return look


class Vak(QTextEdit):
    """One side: read-only, with line numbers and the changed lines tinted. (A QTextEdit, not a QPlainTextEdit: only
    this one keeps the roomy line height of the design.)"""

    def __init__(self, kant: str):
        super().__init__()
        self.kant = kant                       # "links" or "rechts"
        self.setObjectName("vergelijkvak")
        self.setReadOnly(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.setAcceptRichText(False)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                     | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.document().setUndoRedoEnabled(False)
        ruim = QTextBlockFormat()
        ruim.setLineHeight(160, 1)             # 1 = QTextBlockFormat.LineHeightTypes.ProportionalHeight
        QTextCursor(self.document()).setBlockFormat(ruim)        # (lines that come in take it over)
        self.regels = [""]
        self.veranderd: set[int] = set()       # line numbers that differ (tinted, with a coloured number)
        self.woorden: Callable[[int], list[tuple[int, int]]] = lambda _nr: []
        self.nummers = QWidget(self)
        self.nummers.paintEvent = self._teken_nummers
        self.verticalScrollBar().valueChanged.connect(lambda _w: (self.nummers.update(), self._mark_words()))

    def blockCount(self) -> int:  # noqa: N802
        return self.document().blockCount()

    def _blok_vak(self, blok) -> QRectF:
        """Where a line is, in the viewport."""
        r = self.document().documentLayout().blockBoundingRect(blok)
        return r.translated(-self.horizontalScrollBar().value(), -self.verticalScrollBar().value())

    def nummer_breedte(self) -> int:
        cijfers = max(2, len(str(max(1, self.blockCount()))))
        return bugos_ui.px(16) + self.fontMetrics().horizontalAdvance("9") * cijfers + bugos_ui.px(10)

    def zet(self, regels: list[str], veranderd: set[int], woorden: Callable[[int], list[tuple[int, int]]]) -> None:
        """woorden(nr): the words that changed in that line; only asked for lines that come on screen."""
        if regels != self.regels:
            self._put_lines(regels)
        self.veranderd, self.woorden = veranderd, woorden
        self._mark_words()
        self.viewport().update()
        self.nummers.update()

    def _put_lines(self, lines: list[str]) -> None:
        """Only build the part again that changed: with a large table that is much quicker (B446)."""
        old, self.regels, self.veranderd = self.regels, lines, set()       # (it can scroll meanwhile: no words yet)
        most = min(len(old), len(lines))
        top = next((i for i in range(most) if old[i] != lines[i]), most)
        end = next((i for i in range(most - top) if old[-1 - i] != lines[-1 - i]), most - top)
        if top in (len(old) - end, len(lines) - end):      # (only lines more, or less: together with one that stays)
            top, end = (top - 1, end) if top else (top, end - 1)
        doc = self.document()
        c = QTextCursor(doc.findBlockByNumber(top))
        last = doc.findBlockByNumber(len(old) - end - 1)
        c.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        c.insertText(te.to_show("\n".join(lines[top:len(lines) - end])))
        if old == [""]:
            self.setTextCursor(QTextCursor(doc))           # (at the top: it went along to the end)
        else:
            self._blok_vak(doc.lastBlock())                # (Qt lays out the rest later; the scroll bar is too short then)
        self.setViewportMargins(self.nummer_breedte(), 0, 0, 0)

    def createMimeDataFromSelection(self) -> QMimeData:  # noqa: N802
        return for_clipboard(self.textCursor().selectedText().replace("\u2029", "\n"))

    def on_screen(self) -> range:
        """The numbers of the lines that are on screen."""
        doc = self.document()
        first, last = (doc.findBlock(self.cursorForPosition(QPoint(0, y)).position()).blockNumber()
                       for y in (0, self.viewport().height()))
        return range(first, last + 1)

    def _mark_words(self) -> None:
        """Tint the words that changed, on screen only: with thousands of them everything gets slow (B446)."""
        groen = self.kant == "rechts"
        kaders = []                            # (the line tints themselves are painted in paintEvent: whole rows)
        for nr in self.on_screen():
            if nr not in self.veranderd:
                continue
            blok = self.document().findBlockByNumber(nr)
            qt = te.utf16_plek(blok.text())
            for a, b in self.woorden(nr):
                w = QTextEdit.ExtraSelection()
                w.format = mark("goed" if groen else "fout", 70 if bugos_ui.DONKER else 50)
                cur = QTextCursor(blok)
                cur.setPosition(blok.position() + qt(a))
                cur.setPosition(blok.position() + qt(b), QTextCursor.MoveMode.KeepAnchor)
                w.cursor = cur
                kaders.append(w)
        self.setExtraSelections(kaders)

    def regel_tint(self) -> QColor:
        return _tint("goed" if self.kant == "rechts" else "fout", 30 if bugos_ui.DONKER else 22)

    def paintEvent(self, e) -> None:  # noqa: N802
        """A changed line is tinted over its full height and width (the selections of Qt leave gaps between
        roomy lines)."""
        if self.veranderd:
            p = QPainter(self.viewport())
            tint = self.regel_tint()
            for nr in self.on_screen():
                if nr in self.veranderd:
                    vak = self._blok_vak(self.document().findBlockByNumber(nr))
                    p.fillRect(QRectF(0, vak.top(), self.viewport().width(), vak.height()), tint)
            p.end()
        super().paintEvent(e)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        r = self.contentsRect()
        self.nummers.setGeometry(QRect(r.left(), r.top(), self.nummer_breedte(), r.height()))
        self._mark_words()

    def regel_y(self, nr: int) -> float | None:
        """Where line nr is on screen (its middle), in this widget's viewport; None if it is not there."""
        blok = self.document().findBlockByNumber(nr)
        if not blok.isValid():
            return None
        return self._blok_vak(blok).center().y()

    def onder_y(self) -> float:
        """Just under the last line (for a change that only exists on the other side, at the end)."""
        blok = self.document().lastBlock()
        return self._blok_vak(blok).bottom()

    def _teken_nummers(self, e) -> None:
        p = QPainter(self.nummers)
        p.fillRect(e.rect(), QColor(K["vlak"]))
        p.setFont(QFont(self.font()))
        blok = self.document().findBlock(self.cursorForPosition(QPoint(0, 0)).position())
        rechts = self.nummers.width() - bugos_ui.px(10)
        kleur = K["goed"] if self.kant == "rechts" else K["fout"]
        while blok.isValid():
            vak = self._blok_vak(blok)
            if vak.top() > e.rect().bottom():
                break
            nr = blok.blockNumber()
            pen = K["tekst3"]
            if nr in self.veranderd:          # (in a contrast theme the number has that colour as its surface: see mark)
                pen, back = (K["vlak"], QColor(kleur)) if bugos_ui.CONTRAST else (kleur, self.regel_tint())
                p.fillRect(QRectF(0, vak.top(), self.nummers.width(), vak.height()), back)
            p.setPen(QColor(pen))
            p.drawText(QRectF(0, vak.top(), rechts, vak.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(nr + 1))
            blok = blok.next()
        p.end()


class Pijlen(QWidget):
    """The strip in the middle: an arrow at each change, to take it over from the left. It has the keyboard: Up and Down go
    along the changes, Enter or Space takes over the one you are at (B468)."""

    overnemen = Signal(int)

    def __init__(self, vergelijker: "Vergelijker"):
        super().__init__()
        self.v = vergelijker
        self.setObjectName("pijlen")
        self.setFixedWidth(bugos_ui.px(44))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.vakken: list[tuple[QRectF, int]] = []
        self.onder_muis = -1
        self.setToolTip(t("Deze versie van links overnemen", "Take this version over from the left"))
        bugos_accessible.items(self)

    # The changes for a screen reader (bugos_accessible).
    def item_count(self) -> int:
        return len(self.v.lijst)

    def item_name(self, i: int) -> str:
        change = self.v.lijst[i]
        left, right = self.v.links.regels[slice(*change.links)], self.v.rechts.regels[slice(*change.rechts)]
        said = [t("Verschil {n} van {total}", "Difference {n} of {total}").format(n=i + 1, total=len(self.v.lijst))]
        if left:
            said.append(t("Links: {text}", "Left: {text}").format(text=spoken(left)))
        if right:
            said.append(t("Rechts: {text}", "Right: {text}").format(text=spoken(right)))
        return ". ".join(said)

    def item_rect(self, i: int) -> QRect:
        return next((vak.toAlignedRect() for vak, nr in self.vakken if nr == i), QRect())

    def current_item(self) -> int:
        return self.v.huidig

    def bij(self) -> None:
        """Other changes, or you went to another one."""
        self.setAccessibleName(count_text(len(self.v.lijst)))
        self.update()
        bugos_accessible.moved(self)

    def focusInEvent(self, e) -> None:  # noqa: N802
        """With the Tab key you come at a change, like in a list."""
        super().focusInEvent(e)
        if self.v.huidig < 0 and e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason):
            self.v.volgende()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key.Key_Down:
            self.v.volgende()
        elif e.key() == Qt.Key.Key_Up:
            self.v.vorige()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.overnemen.emit(self.v.huidig)
            self.v.ga_naar(max(0, self.v.huidig))        # (the next one is in its place: show it)
        else:
            super().keyPressEvent(e)

    def plekken(self) -> list[tuple[QRectF, int]]:
        """The arrows on screen, each with the number of its change."""
        uit = []
        links = self.v.links
        lines = links.on_screen()
        first, last = (bisect.bisect_left(self.v.lijst, nr, key=lambda v: v.links[0])
                       for nr in (lines[0] - 2, lines[-1] + 3))      # (this strip is a little higher than the text)
        # (the left pane is a sibling, not a parent: go through the screen)
        dy = links.viewport().mapToGlobal(QPoint(0, 0)).y() - self.mapToGlobal(QPoint(0, 0)).y()
        maat = bugos_ui.px(24)
        for i, ver in enumerate(self.v.lijst[first:last], first):
            y = links.regel_y(ver.links[0]) if ver.links[1] > ver.links[0] else None
            if y is None:
                y = links.regel_y(ver.links[0]) if ver.links[0] < links.blockCount() else None
                y = (y - links.fontMetrics().height()) if y is not None else links.onder_y()
            y += dy
            uit.append((QRectF((self.width() - maat) / 2, y - maat / 2, maat, maat), i))
        return uit

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.vakken = self.plekken()
        for vak, i in self.vakken:
            if not self.rect().intersects(vak.toAlignedRect()):
                continue
            if i == self.onder_muis or i == self.v.huidig:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(K["knop_hover"] if i == self.onder_muis else K["knop"]))
                p.drawRoundedRect(vak, 6, 6)
            icoon = lijn_icoon("rechts", "accent" if i == self.v.huidig else "tekst2", 16, gekozen=None)
            icoon.paint(p, vak.adjusted(4, 4, -4, -4).toAlignedRect())
            if i == self.v.huidig and bugos_ui.ring_zichtbaar(self):
                p.setPen(QPen(QColor(K["accent"]), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(vak.adjusted(1, 1, -1, -1), 6, 6)
        p.end()

    def _bij(self, pos: QPointF) -> int:
        return next((i for vak, i in self.vakken if vak.contains(pos)), -1)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        i = self._bij(e.position())
        if i != self.onder_muis:
            self.onder_muis = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self.onder_muis = -1
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        i = self._bij(e.position())
        if i >= 0:
            self.overnemen.emit(i)


class Vergelijker(QWidget):
    """Two files next to each other. The right one is the open file (a Blad): taking a change over edits it."""

    aantal_veranderd = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("vergelijker")
        self.blad = None
        self.links_pad: Path | None = None
        self.links_regels: list[str] = []
        self.lijst: list[te.Verschil] = []
        self.huidig = -1
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.links = Vak("links")
        self.rechts = Vak("rechts")
        self.kop_links = label("", "klein", wrap=False)
        self.kop_rechts = label("", "klein", wrap=False)
        for kop, vak in ((self.kop_links, self.links), (self.kop_rechts, self.rechts)):
            kant = QWidget()
            kl = QVBoxLayout(kant)
            kl.setContentsMargins(0, 0, 0, 0)
            kl.setSpacing(0)
            kop.setObjectName("vergelijkkop")
            kl.addWidget(kop)
            kl.addWidget(vak, 1)
            lay.addWidget(kant, 1)
            if vak is self.links:
                self.pijlen = Pijlen(self)
                self.pijlen.overnemen.connect(self.neem_over)
                self.setFocusProxy(self.pijlen)        # (while comparing you start there with the keyboard)
                lay.addWidget(self.pijlen)
        # Scrolling one side scrolls the other one too.
        for a, b in ((self.links, self.rechts), (self.rechts, self.links)):
            a.verticalScrollBar().valueChanged.connect(lambda w, b=b: self._mee(b, w))
        self.links.verticalScrollBar().valueChanged.connect(lambda _w: self.pijlen.update())
        self._bezig = False

    def _mee(self, ander: Vak, waarde: int) -> None:
        if not self._bezig:
            self._bezig = True
            ander.verticalScrollBar().setValue(waarde)
            self._bezig = False

    def zet(self, links_pad: Path, links_tekst: str, blad) -> None:
        """Compare the text of links_pad with the open file blad."""
        if self.blad is not None and self.blad is not blad:
            try:
                self.blad.textChanged.disconnect(self.bij)
            except (RuntimeError, TypeError):
                pass
        if self.blad is not blad:
            blad.textChanged.connect(self.bij)
        self.blad = blad
        self.links_pad = links_pad
        self.links_regels = links_tekst.split("\n")
        if self.links_regels and self.links_regels[-1] == "" and len(self.links_regels) > 1:
            self.links_regels.pop()
        self.huidig = -1
        self.bij()

    def stop(self) -> None:
        if self.blad is not None:
            try:
                self.blad.textChanged.disconnect(self.bij)
            except (RuntimeError, TypeError):
                pass
        self.blad = None
        for side in (self.links, self.rechts):             # (the next two start at the top)
            side.zet([""], set(), lambda _nr: [])

    def rechts_regels(self) -> list[str]:
        regels = self.blad.tekst().split("\n") if self.blad is not None else []
        if regels and regels[-1] == "" and len(regels) > 1:
            regels.pop()
        return regels

    def bij(self) -> None:
        """Compare again (after taking a change over, or after Ctrl+Z)."""
        if self.blad is None:
            return
        links, rechts = self.links_regels, self.rechts_regels()
        self.lijst = te.verschillen(links, rechts)
        rood: set[int] = set()
        groen: set[int] = set()
        to_right: dict[int, int] = {}          # (a changed line on the left -> what it became on the right)
        for v in self.lijst:
            rood.update(range(*v.links))
            groen.update(range(*v.rechts))
            to_right.update(zip(range(*v.links), range(*v.rechts)))
        to_left = {b: a for a, b in to_right.items()}
        words = functools.cache(lambda a, b: te.woord_verschillen(links[a], rechts[b]))
        schuif = self.links.verticalScrollBar().value()
        self.links.zet(links, rood, lambda nr: words(nr, to_right[nr])[0] if nr in to_right else [])
        self.rechts.zet(rechts, groen, lambda nr: words(to_left[nr], nr)[1] if nr in to_left else [])
        self.links.verticalScrollBar().setValue(schuif)
        self.rechts.verticalScrollBar().setValue(schuif)
        self.huidig = min(self.huidig, len(self.lijst) - 1)
        naam_l = self.links_pad.name if self.links_pad else ""
        naam_r = self.blad.naam()
        tijd_l = tijd_tekst(self.links_pad)
        tijd_r = (t("niet opgeslagen", "not saved") if self.blad.document().isModified()
                  else tijd_tekst(self.blad.pad))
        self.kop_links.setText(f"{naam_l} · {tijd_l}" if tijd_l else naam_l)
        self.kop_rechts.setText(f"{naam_r} · {tijd_r}" if tijd_r else naam_r)
        self.pijlen.bij()
        self.aantal_veranderd.emit(len(self.lijst))

    def neem_over(self, i: int) -> None:
        """Take change i over from the left into the open file, as one step (one Ctrl+Z puts it back)."""
        if not 0 <= i < len(self.lijst) or self.blad is None or self.blad.isReadOnly():
            return
        v = self.lijst[i]
        doc = self.blad.document()
        nieuw = self.links_regels[v.links[0]:v.links[1]]
        text = self.blad.to_sheet("\n".join(nieuw))
        c = QTextCursor(doc)
        c.beginEditBlock()
        if v.rechts[1] > v.rechts[0]:
            # Replace lines rechts[0] .. rechts[1]-1.
            begin = doc.findBlockByNumber(v.rechts[0])
            eind = doc.findBlockByNumber(v.rechts[1] - 1)
            c.setPosition(begin.position())
            c.setPosition(eind.position() + eind.length() - 1, QTextCursor.MoveMode.KeepAnchor)
            if nieuw:
                c.insertText(text)
            else:
                # Only on the right: the lines go, with their line break.
                if eind.next().isValid():
                    c.setPosition(eind.next().position(), QTextCursor.MoveMode.KeepAnchor)
                elif begin.previous().isValid():
                    c.setPosition(begin.previous().position() + begin.previous().length() - 1)
                    c.setPosition(eind.position() + eind.length() - 1, QTextCursor.MoveMode.KeepAnchor)
                c.removeSelectedText()
        else:
            # Only on the left: put the lines in before line rechts[0].
            blok = doc.findBlockByNumber(v.rechts[0])
            if blok.isValid() and v.rechts[0] < len(self.rechts_regels()):
                c.setPosition(blok.position())
                c.insertText(text + "\n")
            else:
                c.movePosition(QTextCursor.MoveOperation.End)
                c.insertText(("" if c.atBlockStart() else "\n") + text)
        c.endEditBlock()                       # (the text changed: bij compares again)

    def ga_naar(self, i: int) -> None:
        if not self.lijst:
            return
        self.huidig = i % len(self.lijst)
        v = self.lijst[self.huidig]
        blok = self.links.document().findBlockByNumber(max(0, min(v.links[0], self.links.blockCount() - 1)))
        self.links.setTextCursor(QTextCursor(blok))
        midden = self.links.document().documentLayout().blockBoundingRect(blok).center().y()
        self.links.verticalScrollBar().setValue(round(midden - self.links.viewport().height() / 2))
        self.pijlen.bij()

    def volgende(self) -> None:
        self.ga_naar(self.huidig + 1)

    def vorige(self) -> None:
        self.ga_naar(self.huidig - 1 if self.huidig >= 0 else len(self.lijst) - 1)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(bugos_ui.px(900), bugos_ui.px(500))
