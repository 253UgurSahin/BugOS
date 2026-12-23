"""De codeer-onderdelen van de BugOS Teksteditor (met venster): de kleurtjes, de minikaart, de verkenner (een map
links) en de opdrachtenzoeker (Ctrl+Shift+P).

Jip-en-Janneke:
  - Kleurder: kleurt elke regel met wat bugos_code.kleur_regel zegt, in de kleuren van licht of donker.
  - Minikaart: rechts een piepklein plaatje van het hele bestand. Klik of sleep erin om er snel heen te gaan.
  - Verkenner: open een map (Bestand > Map openen) en je ziet links alle bestanden; klik om er een te openen.
  - Palet: typ een paar letters en kies een opdracht (of, met Ctrl+E, een bestand uit de map).
"""

from __future__ import annotations

import itertools
import os
from collections.abc import Iterator
from pathlib import Path

import bugos_code as bc
import bugos_teksteditor as te
import bugos_ui
from bugos_ui import K, label, lijn_icoon, platte_tip, t
from PySide6.QtCore import QDir, QFileInfo, QModelIndex, QPersistentModelIndex, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QAbstractFileIconProvider, QColor, QFont, QIcon, QImage, QPainter, QPixmap,
                           QSyntaxHighlighter, QTextCharFormat)
from PySide6.QtWidgets import (QFileSystemModel, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QStackedWidget, QTreeView, QVBoxLayout,
                               QWidget)

GROOT = 3_000_000          # meer tekens: geen kleurtjes en geen minikaart (dan blijft alles vlot)
LONG_LINE = 20_000         # characters; a longer line has no colours (every letter would colour all of it again), as in VS Code
VERBORGEN_MAPPEN = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".ruff_cache", ".cache",
                    "dist", "build", ".idea", ".vscode", "target", ".tox"}


def kleur_van(soort: str) -> QColor:
    licht, donker, _stijl = bc.KLEUREN.get(soort, ("#000000", "#FFFFFF", ""))
    return QColor(donker if bugos_ui.DONKER else licht)


class Kleurder(QSyntaxHighlighter):
    """Kleurtjes voor code, regel voor regel."""

    def __init__(self, document, taal: bc.Taal):
        super().__init__(document)
        self.taal = taal
        self.opmaak: dict[str, QTextCharFormat] = {}
        self.maak_opmaak()

    def maak_opmaak(self) -> None:
        self.opmaak = {}
        for soort, (_l, _d, stijl) in bc.KLEUREN.items():
            f = QTextCharFormat()
            f.setForeground(kleur_van(soort))
            if "i" in stijl:
                f.setFontItalic(True)
            if "b" in stijl:
                f.setFontWeight(QFont.Weight.DemiBold)
            self.opmaak[soort] = f

    def zet_taal(self, taal: bc.Taal) -> None:
        if taal is not self.taal:
            self.taal = taal
            self.rehighlight()

    def thema_veranderd(self) -> None:
        self.maak_opmaak()
        self.rehighlight()

    def highlightBlock(self, tekst: str) -> None:  # noqa: N802
        staat = max(0, self.previousBlockState())
        if len(tekst) > LONG_LINE:
            self.setCurrentBlockState(staat)
            return
        stukjes, nieuw = bc.kleur_regel(tekst, staat, self.taal)
        qt = te.utf16_plek(tekst)
        for begin, lengte, soort in stukjes:
            f = self.opmaak.get(soort)
            if f is not None:
                self.setFormat(qt(begin), qt(begin + lengte) - qt(begin), f)
        self.setCurrentBlockState(nieuw)


# ===================================================================================================== minikaart

class Minikaart(QWidget):
    """Rechts naast de tekst: het hele bestand in het klein, met een vlakje waar je nu kijkt."""

    REGEL = 2        # px per regel in het plaatje
    MAX_REGELS = 20_000

    def __init__(self, blad):
        super().__init__(blad)
        self.blad = blad
        self.setObjectName("minikaart")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(t("Klik of sleep om door het bestand te gaan", "Click or drag to move through the file"))
        self.plaatje: QImage | None = None
        self.klok = QTimer(self, singleShot=True, interval=250, timeout=self.teken_opnieuw)
        blad.document().contentsChanged.connect(self.klok.start)
        blad.verticalScrollBar().valueChanged.connect(lambda _v: self.update())
        self.klok.start()

    def breedte(self) -> int:
        return bugos_ui.px(96)

    def teken_opnieuw(self) -> None:
        doc = self.blad.document()
        if not self.isVisible() or doc.characterCount() > GROOT:
            self.plaatje = None
            self.update()
            return
        regels = min(doc.blockCount(), self.MAX_REGELS)
        b = self.breedte()
        img = QImage(b * 2, max(1, regels * self.REGEL * 2), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        gewoon = QColor(K["tekst"])
        gewoon.setAlpha(110)
        blok = doc.begin()
        y = 0
        tabbreedte = 4
        teken = 1.0      # px per teken (in het dubbele plaatje)
        while blok.isValid() and y < regels:
            tekst = blok.text().expandtabs(tabbreedte)[:int(b * 2 / teken)]
            if tekst.strip():
                kleuren = [None] * len(tekst)
                lay = blok.layout()
                for r in (lay.formats() if lay is not None else []):
                    k = r.format.foreground().color() if r.format.hasProperty(r.format.Property.ForegroundBrush) \
                        else None
                    if k is None:
                        continue
                    for i in range(r.start, min(len(tekst), r.start + r.length)):
                        kleuren[i] = k
                i = 0
                while i < len(tekst):
                    if tekst[i] == " ":
                        i += 1
                        continue
                    j = i
                    while j < len(tekst) and tekst[j] != " " and kleuren[j] == kleuren[i]:
                        j += 1
                    k = QColor(kleuren[i]) if kleuren[i] is not None else QColor(gewoon)
                    k.setAlpha(150 if kleuren[i] is not None else 110)
                    p.fillRect(QRectF(i * teken, y * self.REGEL * 2 + 0.6, (j - i) * teken, self.REGEL * 2 - 1.2), k)
                    i = j
            blok = blok.next()
            y += 1
        p.end()
        self.plaatje = img
        self.update()

    def _vlak(self) -> tuple[float, float]:
        """(hoogte van het plaatje op het scherm, hoogte per regel)."""
        regels = max(1, min(self.blad.document().blockCount(), self.MAX_REGELS))
        per = min(float(self.REGEL), self.height() / regels)
        return regels * per, per

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(K["vlak"]))
        lijn = QColor(K["rand"])
        p.fillRect(QRect(0, 0, 1, self.height()), lijn)
        if self.plaatje is None:
            p.end()
            return
        hoog, per = self._vlak()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(bugos_ui.px(8), 0, self.breedte() - bugos_ui.px(8), hoog), self.plaatje,
                    QRectF(0, 0, self.plaatje.width() - bugos_ui.px(8) * 2, self.plaatje.height()))
        # Waar je nu kijkt.
        eerste = self.blad.firstVisibleBlock().blockNumber()
        zichtbaar = max(1, self.blad.viewport().height() // max(1, self.blad.fontMetrics().height()))
        vlak = QColor(K["tekst"])
        vlak.setAlpha(22 if bugos_ui.DONKER else 14)
        p.fillRect(QRectF(1, eerste * per, self.width() - 1, max(8.0, zichtbaar * per)), vlak)
        p.end()

    def _ga_naar(self, y: int) -> None:
        hoog, per = self._vlak()
        regel = int(min(max(0, y), hoog) / max(per, 0.0001))
        balk = self.blad.verticalScrollBar()
        zichtbaar = max(1, self.blad.viewport().height() // max(1, self.blad.fontMetrics().height()))
        totaal = max(1, self.blad.document().blockCount())
        doel = (regel - zichtbaar / 2) / totaal * (balk.maximum() + balk.pageStep())
        balk.setValue(int(max(0, min(balk.maximum(), doel))))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._ga_naar(int(e.position().y()))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._ga_naar(int(e.position().y()))

    def wheelEvent(self, e) -> None:  # noqa: N802
        self.blad.wheelEvent(e)


# ===================================================================================================== verkenner

class Icoontjes(QAbstractFileIconProvider):
    """Files in the explorer (step 3b): a small rounded square in a colour per kind (Python blue, web purple,
    script yellow, the rest grey). Folders get no icon: the arrow before them is enough."""

    SOORTEN = {"python": "blauw", "html": "paars", "css": "paars", "scss": "paars", "js": "geel", "ts": "geel",
               "json": "geel", "sh": "groen", "rust": "oranje", "go": "turkoois", "c": "blauw", "cpp": "blauw"}

    def __init__(self):
        super().__init__()
        self._cache: dict[str, object] = {}

    def icon(self, info) -> QIcon:
        return self.of(info.fileName()) if isinstance(info, QFileInfo) and not info.isDir() else QIcon()

    def of(self, name: str) -> QIcon:
        """The icon of a file with this name."""
        taal = bc.taal_van(name)
        tint = self.SOORTEN.get(taal.sleutel, "blauw" if taal.is_code else "grijs")
        sleutel = f"{tint}-{bugos_ui.DONKER}"
        if sleutel not in self._cache:
            self._cache[sleutel] = vierkantje(QColor(bugos_ui.TINTEN[tint]))
        return self._cache[sleutel]


def vierkantje(kleur: QColor) -> QIcon:
    """A 16 px icon with a 7 px rounded square in the middle."""
    icoon = QIcon()
    for schaal in (1, 2):
        pm = QPixmap(16 * schaal, 16 * schaal)
        pm.setDevicePixelRatio(schaal)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(kleur)
        p.drawRoundedRect(QRectF(4.5, 4.5, 7, 7), 2, 2)
        p.end()
        icoon.addPixmap(pm, QIcon.Mode.Normal)
        icoon.addPixmap(pm, QIcon.Mode.Selected)   # (Qt would tint it on the chosen row otherwise)
    return icoon


class Boom(QTreeView):
    """De bestandenboom. De kleur onder de gekozen regel (en onder de muis) tekenen we zelf, als één afgerond
    vlak over de hele regel; Qt zelf tekent het inspringvak los, met een naadje ertussen."""

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.onder_muis = QModelIndex()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        idx = self.indexAt(e.position().toPoint())
        if idx != self.onder_muis:
            self.onder_muis = QPersistentModelIndex(idx)
            self.viewport().update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        self.onder_muis = QModelIndex()
        self.viewport().update()
        super().leaveEvent(e)

    def drawRow(self, p: QPainter, opt, idx) -> None:  # noqa: N802
        gekozen = self.selectionModel() is not None and self.selectionModel().isSelected(idx)
        kleur = QColor(bugos_ui.row_colors(gekozen)["knop"]) if gekozen or idx == self.onder_muis else None
        if kleur is not None and not gekozen:
            kleur.setAlpha(120)            # hover: half as strong as the chosen row
        if kleur is not None:
            r = QRectF(opt.rect).adjusted(0, 1, 0, -1)
            r.setLeft(self.viewport().rect().left() + bugos_ui.px(6))
            r.setRight(self.viewport().rect().right() - bugos_ui.px(6))
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(kleur)
            p.drawRoundedRect(r, bugos_ui.px(6), bugos_ui.px(6))
            p.restore()
        super().drawRow(p, opt, idx)


class Verkenner(QFrame):
    """Links: de bestanden van een map. Klik op een bestand en het gaat open."""

    open_bestand = Signal(str)
    open_map = Signal()
    sluiten = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("verkenner")
        self.map: Path | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        kop = QHBoxLayout()
        kop.setContentsMargins(bugos_ui.px(14), bugos_ui.px(10), bugos_ui.px(6), bugos_ui.px(6))
        self.kop = label(t("VERKENNER", "EXPLORER"), "klein", wrap=False)
        self.kop.setObjectName("verkennerkop")
        kop.addWidget(self.kop)
        kop.addStretch(1)
        self.k_map = self._knop("map_open", t("Map openen…", "Open folder…"), self.open_map.emit)
        self.k_dicht = self._knop("kruis", t("Verkenner verbergen (Ctrl+B)", "Hide explorer (Ctrl+B)"),
                                  self.sluiten.emit)
        kop.addWidget(self.k_map)
        kop.addWidget(self.k_dicht)
        lay.addLayout(kop)
        # (The folder's name now stands in the header, in capitals; this label stays for its tooltip only.)
        self.naam = label("", "kop3", wrap=False)
        self.naam.setObjectName("verkennernaam")
        self.naam.hide()

        self.stapel = QStackedWidget()
        # Zonder map: een knop.
        leeg = QWidget()
        ll = QVBoxLayout(leeg)
        ll.setContentsMargins(bugos_ui.px(14), bugos_ui.px(10), bugos_ui.px(14), bugos_ui.px(10))
        uitleg = label(t("Open een map om al je bestanden hier te zien, zoals in een codeerprogramma.",
                         "Open a folder to see all your files here, like in a code editor."), "klein")
        self.k_leeg = QPushButton(t("Map openen…", "Open folder…"))
        self.k_leeg.setProperty("soort", "hoofd")
        bugos_ui.focus_ring_volgen(self.k_leeg)
        self.k_leeg.setCursor(Qt.CursorShape.PointingHandCursor)
        self.k_leeg.clicked.connect(self.open_map.emit)
        ll.addWidget(uitleg)
        ll.addSpacing(bugos_ui.px(8))
        ll.addWidget(self.k_leeg)
        ll.addStretch(1)
        self.stapel.addWidget(leeg)

        self.model = QFileSystemModel(self)
        self.model.setIconProvider(Icoontjes())
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.AllDirs)
        self.model.setReadOnly(True)
        self.boom = Boom()
        self.boom.setObjectName("boom")
        self.boom.setModel(self.model)
        self.boom.setHeaderHidden(True)
        for kolom in (1, 2, 3):
            self.boom.hideColumn(kolom)
        self.boom.setAnimated(True)
        self.boom.setIndentation(bugos_ui.px(14))
        self.boom.setIconSize(QSize(16, 16))
        self.boom.setUniformRowHeights(True)
        self.boom.clicked.connect(self._geklikt)
        self.boom.setExpandsOnDoubleClick(False)    # (een klik klapt een map al open)
        self.boom.activated.connect(lambda idx: None if self.model.isDir(idx) else self._geklikt(idx))
        self.boom.setAccessibleName(t("Bestanden in de map", "Files in the folder"))
        self.stapel.addWidget(self.boom)
        lay.addWidget(self.stapel, 1)
        self.zet_map(None)

    def _knop(self, icoon: str, tip: str, doe) -> QPushButton:
        k = QPushButton()
        k.setObjectName("verkennerknop")
        k.setIcon(lijn_icoon(icoon, "tekst2", 16, gekozen=None))
        k.setIconSize(QSize(16, 16))
        k.setFixedSize(bugos_ui.px(28), bugos_ui.px(28))
        k.setToolTip(platte_tip(tip))
        k.setAccessibleName(tip)
        k.setCursor(Qt.CursorShape.PointingHandCursor)
        k.clicked.connect(lambda _c=False: doe())
        return k

    def zet_map(self, pad: Path | None) -> None:
        self.map = pad if pad is not None and pad.is_dir() else None
        if self.map is None:
            self.naam.setText("")
            self.kop.setText(t("VERKENNER", "EXPLORER"))
            self.kop.setToolTip("")
            self.stapel.setCurrentIndex(0)
            return
        self.naam.setText(self.map.name or str(self.map))
        self.kop.setText((self.map.name or str(self.map)).upper())
        self.kop.setToolTip(platte_tip(str(self.map)))
        wortel = self.model.setRootPath(str(self.map))
        self.boom.setRootIndex(wortel)
        self.stapel.setCurrentIndex(1)

    def toon_bestand(self, pad: Path | None) -> None:
        """Het bestand dat je nu bewerkt, gekozen in de boom (als het in de map staat)."""
        if self.map is None or pad is None:
            return
        try:
            pad.relative_to(self.map)
        except ValueError:
            return
        idx = self.model.index(str(pad))
        if idx.isValid():
            self.boom.setCurrentIndex(idx)
            self.boom.scrollTo(idx)

    def _geklikt(self, idx: QModelIndex) -> None:
        if not idx.isValid():
            return
        if self.model.isDir(idx):
            # Een map: open- of dichtklappen met één klik (zoals in een codeerprogramma).
            self.boom.setExpanded(idx, not self.boom.isExpanded(idx))
            return
        self.open_bestand.emit(self.model.filePath(idx))

    def thema_veranderd(self) -> None:
        self.model.setIconProvider(Icoontjes())
        for k, icoon in ((self.k_map, "map_open"), (self.k_dicht, "kruis")):
            k.setIcon(lijn_icoon(icoon, "tekst2", 16, gekozen=None))


def pijltjes() -> tuple[str, str]:
    """Twee pijltjes (dicht en open) als bestand, voor de mappen in de verkenner (een stijlblad wil een bestand)."""
    from PySide6.QtCore import QStandardPaths
    basis = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation) or
                 Path.home() / ".cache") / "bugos-teksteditor"
    uit = []
    for naam in ("rechts", "onder"):
        pad = basis / f"pijl-{naam}-{K['tekst3'].lstrip('#')}.png"
        if not pad.exists():
            try:
                basis.mkdir(parents=True, exist_ok=True)
                bugos_ui.lijn_pixmap(naam, QColor(K["tekst3"]), 14, 2.0).save(str(pad))
                # (de scherpe voor een scherm met 200 %: Qt zoekt zelf naar '@2x')
                bugos_ui.lijn_pixmap(naam, QColor(K["tekst3"]), 28, 2.0).save(str(pad.with_name(pad.stem + "@2x.png")))
            except OSError:
                pass
        uit.append(pad.as_posix())
    return uit[0], uit[1]


def each_file(folder: Path) -> Iterator[Path]:
    """Alle bestanden in een map (en de mappen erin), zonder verborgen dingen en zonder .git of node_modules."""
    for wortel, mappen, namen in os.walk(folder):
        mappen[:] = sorted(m for m in mappen if not m.startswith(".") and m not in VERBORGEN_MAPPEN)
        for n in sorted(namen):
            if not n.startswith("."):
                yield Path(wortel) / n


def each_real_file(folder: Path) -> Iterator[tuple[Path, Path]]:
    """(name, real path) of the same files, each real file once: a link to a file that comes by itself, or by another
    link, does not count (B438)."""
    root, links = folder.resolve(), {}
    for path in each_file(folder):
        if path.is_symlink():
            links.setdefault(path.resolve(), path)
        else:
            yield path, root / path.relative_to(folder)
    for real, path in links.items():
        parts = real.relative_to(root).parts if real.is_relative_to(root) else (".",)
        if any(p.startswith(".") for p in parts) or VERBORGEN_MAPPEN.intersection(parts[:-1]):
            yield path, real                     # outside the folder, or in a part of it that each_file leaves out


def bestanden_in(map_: Path, max_aantal: int = 5000) -> list[Path]:
    """The first files of a folder, for a list to choose from."""
    return list(itertools.islice(each_file(map_), max_aantal))


# ===================================================================================================== palet

class Palet(QFrame):
    """De opdrachtenzoeker: bovenin het venster een zoekveld met een lijst. Typ, kies met de pijltjes, Enter."""

    gekozen = Signal(object)

    def __init__(self, ouder: QWidget):
        super().__init__(ouder)
        self.setObjectName("palet")
        schaduw = QGraphicsDropShadowEffect(self)
        schaduw.setBlurRadius(40)
        schaduw.setOffset(0, 10)
        schaduw.setColor(QColor(0, 0, 0, 90))
        self.setGraphicsEffect(schaduw)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(bugos_ui.px(8), bugos_ui.px(8), bugos_ui.px(8), bugos_ui.px(8))
        lay.setSpacing(bugos_ui.px(6))
        self.veld = QLineEdit()
        self.veld.setObjectName("paletveld")
        self.veld.textChanged.connect(self._filter)
        self.veld.installEventFilter(self)
        self.lijst = QListWidget()
        self.lijst.setObjectName("paletlijst")
        self.lijst.setUniformItemSizes(True)
        self.lijst.itemActivated.connect(self._kies)
        self.lijst.itemClicked.connect(self._kies)
        PaletRegel.maak(self.lijst)
        lay.addWidget(self.veld)
        lay.addWidget(self.lijst)
        self.keuzes: list[tuple[str, str, object, object]] = []    # (tekst, rechts, icoon, waarde)
        self.hide()

    def toon(self, keuzes: list[tuple[str, str, object, object]], hint: str, tekst: str = "") -> None:
        self.keuzes = keuzes
        self.veld.setPlaceholderText(hint)
        self.veld.setText(tekst)
        self._filter(tekst)
        ouder = self.parentWidget()
        breed = min(bugos_ui.px(620), ouder.width() - bugos_ui.px(40))
        hoog = min(bugos_ui.px(420), ouder.height() - bugos_ui.px(80))
        self.setGeometry((ouder.width() - breed) // 2, bugos_ui.px(48), breed, hoog)
        self.show()
        self.raise_()
        self.veld.setFocus()

    def _filter(self, tekst: str) -> None:
        self.lijst.clear()
        passend = []
        for i, (naam, rechts, icoon, waarde) in enumerate(self.keuzes):
            score = bc.overeenkomst(tekst, naam)
            if score is None and rechts:
                score = bc.overeenkomst(tekst, rechts)
                score = None if score is None else score + 50
            if score is not None:
                passend.append((score, i, naam, rechts, icoon, waarde))
        passend.sort(key=lambda x: (x[0], x[1]))
        for _s, _i, naam, rechts, icoon, waarde in passend[:200]:
            item = QListWidgetItem(f"{naam}\t{rechts}" if rechts else naam)
            item.setData(Qt.ItemDataRole.UserRole, waarde)
            item.setData(Qt.ItemDataRole.UserRole + 1, (naam, rechts))
            if icoon is not None:
                item.setIcon(icoon)
            self.lijst.addItem(item)
        if self.lijst.count():
            self.lijst.setCurrentRow(0)

    def _kies(self, item: QListWidgetItem | None = None) -> None:
        item = item or self.lijst.currentItem()
        if item is None:
            return
        waarde = item.data(Qt.ItemDataRole.UserRole)
        self.verberg()
        self.gekozen.emit(waarde)

    def verberg(self) -> None:
        self.hide()
        ouder = self.parentWidget()
        if hasattr(ouder, "palet_dicht"):
            ouder.palet_dicht()

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if obj is self.veld and e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                rij = self.lijst.currentRow()
                stap = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: 8, Qt.Key.Key_PageUp: -8}[k]
                if self.lijst.count():
                    self.lijst.setCurrentRow(max(0, min(self.lijst.count() - 1, rij + stap)))
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._kies()
                return True
            if k == Qt.Key.Key_Escape:
                self.verberg()
                return True
        if obj is self.veld and e.type() == QEvent.Type.FocusOut and self.isVisible():
            QTimer.singleShot(0, lambda: self.verberg() if self.isVisible() and not self.hasFocus()
                              and not self.veld.hasFocus() and not self.lijst.hasFocus() else None)
        return super().eventFilter(obj, e)


class PaletRegel:
    """Tekent een regel in het palet: links de naam, rechts grijs (een sneltoets of een map)."""

    @staticmethod
    def maak(lijst: QListWidget):
        from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

        class Tekenaar(QStyledItemDelegate):
            def sizeHint(self, opt, idx) -> QSize:  # noqa: N802
                return QSize(200, bugos_ui.px(34))

            def paint(self, p: QPainter, opt, idx) -> None:
                o = QStyleOptionViewItem(opt)
                self.initStyleOption(o, idx)
                naam, rechts = idx.data(Qt.ItemDataRole.UserRole + 1) or (o.text, "")
                o.text = ""
                ic = o.icon
                o.icon = type(ic)()
                stijl = o.widget.style()
                stijl.drawControl(QStyle.ControlElement.CE_ItemViewItem, o, p, o.widget)
                r = o.rect.adjusted(bugos_ui.px(10), 0, -bugos_ui.px(10), 0)
                chosen = bool(o.state & QStyle.StateFlag.State_Selected)
                k = bugos_ui.row_colors(chosen)
                p.save()
                if not ic.isNull():
                    ic.paint(p, QRect(r.left(), r.center().y() - 8, 16, 16), mode=QIcon.Mode.Selected if chosen else QIcon.Mode.Normal)
                    r.setLeft(r.left() + bugos_ui.px(26))
                f = QFont(o.font)
                f.setPixelSize(bugos_ui.px(12))
                breed_rechts = 0
                if rechts:
                    p.setFont(f)
                    breed_rechts = min(r.width() // 2, p.fontMetrics().horizontalAdvance(rechts) + 4)
                    p.setPen(QColor(k["tekst3"]))
                    p.drawText(QRect(r.right() - breed_rechts, r.top(), breed_rechts, r.height()),
                               Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                               p.fontMetrics().elidedText(rechts, Qt.TextElideMode.ElideLeft, breed_rechts))
                f.setPixelSize(bugos_ui.px(14))
                p.setFont(f)
                p.setPen(QColor(k["tekst"]))
                ruimte = r.width() - breed_rechts - bugos_ui.px(12)
                p.drawText(QRect(r.left(), r.top(), ruimte, r.height()),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           p.fontMetrics().elidedText(naam, Qt.TextElideMode.ElideMiddle, ruimte))
                p.restore()

        lijst.setItemDelegate(Tekenaar(lijst))


def plek_tekst(pad: Path, map_: Path | None) -> str:
    """Voor het palet: de map van een bestand, kort ('src/onderdelen')."""
    if map_ is not None:
        try:
            rel = pad.parent.relative_to(map_)
            return "" if str(rel) == "." else str(rel)
        except ValueError:
            pass
    thuis = Path.home()
    try:
        return "~/" + str(pad.parent.relative_to(thuis))
    except ValueError:
        return str(pad.parent)


__all__ = ["Kleurder", "Minikaart", "Boom", "Verkenner", "Palet", "PaletRegel", "bestanden_in", "plek_tekst", "pijltjes",
           "GROOT"]
