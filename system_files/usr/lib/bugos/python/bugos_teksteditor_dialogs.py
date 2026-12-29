"""The two small windows of the BugOS Text editor (bugos-teksteditor): Font and Settings.

In plain words:
  - Font: choose the letter, its style and its size, with an example underneath. The choice is kept and counts for
    every tab (code keeps its letters of equal width, in the size you chose).
  - Settings: light or dark (that follows BugOS), the font, word wrap, where a file you open from Files goes (a new
    tab or a new window), and what happens when the Text editor starts (continue where you were, or start new).
Loaded only when you open one of them, so starting the Text editor stays fast.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QIntValidator
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import bugos_ui
from bugos_shell import Rij, als_dialoog
from bugos_ui import DropDown, Groep, Kaart, Knop, Schuif, Segment, label, t

SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72)
DEFAULT_SIZE = 11          # points; the editor's own 15 px is about 11 pt, like Notepad's default
SAMPLE = "The quick brown fox jumps over the lazy dog.\n0123456789  ( ) [ ] { }  é ü ñ €"


def make_font(family: str, style: str, size_pt: int, base: QFont) -> QFont:
    """The font for a family, style and size in points. An empty family or style: keep what base has."""
    f = QFont(base)
    if family:
        if style and style in QFontDatabase.styles(family):
            f = QFontDatabase.font(family, style, max(1, size_pt or DEFAULT_SIZE))
        else:
            f.setFamily(family)
            f.setWeight(QFont.Weight.Normal)
            f.setItalic(False)
    elif style:
        fam = base.family()
        if style in QFontDatabase.styles(fam):
            f = QFontDatabase.font(fam, style, max(1, size_pt or DEFAULT_SIZE))
    return f


def font_text(family: str, style: str, size_pt: int, default_family: str) -> str:
    """'Inter, 11 pt' or 'JetBrains Mono Bold, 14 pt' for the Settings row."""
    name = family or default_family
    if style and style not in ("Regular", "Normal", "Book"):
        name += f" {style}"
    return t("{naam}, {n} pt", "{naam}, {n} pt").format(naam=name, n=size_pt or DEFAULT_SIZE)


class FontDialog(QDialog):
    """Family, style and size, with an example of the text underneath (like Notepad's Font settings)."""

    def __init__(self, parent: QWidget | None, family: str, style: str, size_pt: int, default_family: str):
        super().__init__(parent)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        als_dialoog(self)
        self.setObjectName("fontdialog")
        self.setWindowTitle(t("Lettertype", "Font"))
        self.default_family = default_family
        self.setMinimumWidth(bugos_ui.px(520))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Lettertype", "Font"), "kop2"))
        lay.addWidget(label(t("Zo ziet de tekst eruit, in elk tabblad.", "How the text looks, in every tab."),
                            "sub"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        self.family = DropDown()
        self.family.setAccessibleName(t("Lettertype", "Font family"))
        self.family.addItem(t("Standaard ({naam})", "Default ({naam})").format(naam=default_family), "")
        for fam in QFontDatabase.families():
            if not fam.startswith(".") and not QFontDatabase.isPrivateFamily(fam):
                self.family.addItem(fam, fam)
        self.style_box = DropDown()
        self.style_box.setAccessibleName(t("Stijl", "Style"))
        self.size = DropDown()
        self.size.setEditable(True)
        self.size.setInsertPolicy(DropDown.InsertPolicy.NoInsert)
        self.size.lineEdit().setValidator(QIntValidator(4, 400, self))
        self.size.setAccessibleName(t("Grootte in punten", "Size in points"))
        for n in SIZES:
            self.size.addItem(str(n), n)
        for col, (name, box, stretch) in enumerate(((t("Lettertype", "Family"), self.family, 3),
                                                    (t("Stijl", "Style"), self.style_box, 2),
                                                    (t("Grootte", "Size"), self.size, 1))):
            grid.addWidget(label(name, "klein", wrap=False), 0, col)
            grid.addWidget(box, 1, col)
            grid.setColumnStretch(col, stretch)
        lay.addLayout(grid)
        card = Kaart(marge=16)
        self.sample = QLabel(SAMPLE)
        self.sample.setTextFormat(Qt.TextFormat.PlainText)
        self.sample.setObjectName("fontvoorbeeld")
        self.sample.setWordWrap(True)
        self.sample.setMinimumHeight(bugos_ui.px(96))
        self.sample.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.sample.setAccessibleName(t("Voorbeeld", "Example"))
        card.lay.addWidget(self.sample)
        lay.addWidget(card)
        lay.addSpacing(4)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.reset = Knop(t("Standaard", "Default"), "stil", "lijn:ongedaan")
        self.reset.setToolTip(t("Terug naar de letter van BugOS", "Back to the BugOS letter"))
        self.reset.clicked.connect(lambda: self.set_choice("", "", DEFAULT_SIZE))
        buttons.addWidget(self.reset)
        buttons.addStretch(1)
        self.cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        self.cancel.clicked.connect(self.reject)
        self.ok = Knop(t("Gebruiken", "Use font"), "hoofd", "lijn:letter")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        self.family.currentIndexChanged.connect(lambda _i: self._styles())
        self.style_box.currentIndexChanged.connect(lambda _i: self._preview())
        self.size.currentTextChanged.connect(lambda _s: self._preview())
        self.set_choice(family, style, size_pt)

    def set_choice(self, family: str, style: str, size_pt: int) -> None:
        i = self.family.findData(family)
        self.family.setCurrentIndex(i if i >= 0 else 0)
        self._styles(style)
        self.size.setCurrentText(str(size_pt or DEFAULT_SIZE))
        self._preview()

    def _styles(self, wanted: str = "") -> None:
        fam = self.family.currentData() or self.default_family
        keep = wanted or self.style_box.currentText()
        self.style_box.blockSignals(True)
        self.style_box.clear()
        styles = QFontDatabase.styles(fam) or ["Regular"]
        self.style_box.addItems(styles)
        if keep in styles:
            self.style_box.setCurrentText(keep)
        else:
            plain = next((s for s in ("Regular", "Normal", "Book", "Roman") if s in styles), styles[0])
            self.style_box.setCurrentText(plain)
        self.style_box.blockSignals(False)
        self._preview()

    def chosen(self) -> tuple[str, str, int]:
        """(family, style, size in points). Family '' is the BugOS default."""
        try:
            size_pt = max(4, min(400, int(self.size.currentText())))
        except ValueError:
            size_pt = DEFAULT_SIZE
        style = self.style_box.currentText()
        if style in ("Regular", "Normal", "Book", "Roman"):
            style = ""
        return self.family.currentData() or "", style, size_pt

    def _preview(self) -> None:
        family, style, size_pt = self.chosen()
        f = make_font(family, style, size_pt, QFont(self.default_family))
        size_px = max(4, round(bugos_ui.px(size_pt * 4 / 3)))
        f.setPixelSize(size_px)
        self.sample.setFont(f)
        # (the app's style sheet gives every widget 13 px, which wins over setFont: say the size here as well)
        self.sample.setStyleSheet(f"QLabel#fontvoorbeeld {{ font-size: {size_px}px; }}")


def _holder(w: QWidget) -> QWidget:
    """A Segment inside a plain box: a Rij treats a widget with 'knoppen' as its own kind of choice row."""
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(w)
    return box


class SettingsDialog(QDialog):
    """The Text editor's settings, as rows on one card; every change counts right away (like Notepad)."""

    def __init__(self, parent: QWidget | None, settings: dict, font_label: str, on_change, on_font, on_theme):
        super().__init__(parent)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        als_dialoog(self)
        self.setObjectName("settingsdialog")
        self.setWindowTitle(t("Instellingen", "Settings"))
        self.setMinimumWidth(bugos_ui.px(600))
        self.on_change = on_change
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Instellingen", "Settings"), "kop2"))
        group = Groep()
        theme = Knop(t("Instellingen openen", "Open Settings"), "rand", "lijn:schakelaar")
        theme.clicked.connect(on_theme)
        self.row_theme = group.voeg(Rij("zon", t("Licht of donker", "Light or dark"),
                                        t("De Teksteditor volgt BugOS. Je kiest het in Instellingen.",
                                          "The Text editor follows BugOS. You choose it in Settings."), theme))
        font_button = Knop(t("Wijzigen…", "Change…"), "rand", "lijn:potlood")
        font_button.clicked.connect(on_font)
        self.row_font = group.voeg(Rij("letter", t("Lettertype", "Font"), font_label, font_button))
        self.wrap = Schuif(bool(settings.get("terugloop", True)))
        self.wrap.toggled.connect(lambda on: self.on_change("terugloop", bool(on)))
        group.voeg(Rij("lijst", t("Lange regels afbreken", "Word wrap"),
                       t("Een lange regel gaat verder op de volgende regel.",
                         "A long line continues on the next line."), self.wrap))
        self.open_in = Segment([t("Nieuw tabblad", "New tab"), t("Nieuw venster", "New window")],
                               1 if settings.get("open_in") == "window" else 0,
                               t("Bestanden openen", "Opening files"))
        self.open_in.gekozen.connect(lambda i: self.on_change("open_in", "window" if i else "tab"))
        group.voeg(Rij("map_open", t("Bestanden openen", "Opening files"),
                       t("Een bestand dat je opent vanuit Bestanden.", "A file you open from Files."),
                       _holder(self.open_in)))
        self.start_with = Segment([t("Verder gaan", "Continue"), t("Nieuw beginnen", "Start new")],
                                  1 if settings.get("on_start") == "new" else 0,
                                  t("Als de Teksteditor start", "When Text editor starts"))
        self.row_start = Rij("verversen", t("Als de Teksteditor start", "When Text editor starts"), "",
                             _holder(self.start_with))
        self.start_with.gekozen.connect(self._start_changed)
        group.voeg(self.row_start)
        self._start_text(settings.get("on_start") == "new")
        lay.addWidget(group)
        lay.addSpacing(4)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.done_button = Knop(t("Klaar", "Done"), "hoofd", "lijn:vink")
        self.done_button.setDefault(True)
        self.done_button.clicked.connect(self.accept)
        buttons.addWidget(self.done_button)
        lay.addLayout(buttons)

    def _start_text(self, new: bool) -> None:
        self.row_start.zet_uitleg(
            t("Nieuw beginnen: bij sluiten vraagt de Teksteditor of je wilt opslaan.",
              "Start new: closing asks whether you want to save.") if new else
            t("Je tabbladen komen terug, ook wat je nog niet opsloeg.",
              "Your tabs come back, also what you did not save yet."))

    def _start_changed(self, i: int) -> None:
        self.on_change("on_start", "new" if i else "continue")
        self._start_text(bool(i))

    def set_font_label(self, text: str) -> None:
        self.row_font.zet_uitleg(text)
