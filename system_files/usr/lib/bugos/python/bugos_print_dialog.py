"""The BugOS Print window (Qt): printer, copies, pages, paper, orientation, colour, two-sided, or save as PDF.

Used by bugos-print (for the portal: Flatpak and GTK apps) and by BugOS's own apps (PDF reader, Text editor, Photos).
The rules are in bugos_print.py; the printers and what they can do come from bugos_config (lpstat, lpoptions). CUPS
looks around on the network for a second before it answers, so a thread asks, and Print is off until the window knows.

    d = PrintDialog(request, parent)        # request: see bugos_print (title, page_count, current, ...)
    if d.exec():
        choice = d.choice()                 # bugos_print.Choice
"""
from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path

import bugos_print as bp
from bugos_base import fit_name, log_error
from bugos_ui import K, Knop, label, lijn_icoon, platte_tip, px, ronde_knop, t, zet_label_icoon
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

PDF = "__pdf__"


def default_papers() -> list[tuple[str, str]]:
    """The papers to choose from for a PDF, and for a printer that does not say which it has."""
    return [("A4", "A4"), ("Letter", t("Letter (VS)", "Letter (US)")), ("A5", "A5"), ("A3", "A3"),
            ("Legal", t("Legal (VS)", "Legal (US)"))]


def _printers() -> list | None:
    """The printers, or None when CUPS does not answer."""
    import bugos_config as bi
    found, why = bi.look_for_printers()
    return None if why else found


def _options(name: str):
    import bugos_config as bi
    return bi.printer_opties(name)


def printer_state(p) -> str:
    """One short line under the printer: is it ready?"""
    if getattr(p, "onbereikbaar", False):
        return t("Niet bereikbaar. Staat hij aan, en op hetzelfde netwerk?",
                 "Not reachable. Is it on, and on the same network?")
    if getattr(p, "gepauzeerd", False):
        return t("Gepauzeerd. Zet hem weer aan in Instellingen > Printers.",
                 "Paused. Turn it back on in Settings > Printers.")
    if p.staat == "gestopt":
        return t("Gestopt", "Stopped") + (f": {p.reden}" if p.reden else "")
    if p.staat == "bezig":
        return t("Bezig met afdrukken", "Printing")
    return t("Klaar", "Ready")


class PrintDialog(QDialog):
    _answered = Signal(object, object)      # from a thread: (what to do with the answer, the answer)

    def __init__(self, request: dict | None = None, parent: QWidget | None = None, printers_fn=None, options_fn=None):
        super().__init__(parent)
        self.setModal(True)   # shown with exec(); said here too, for KWin's bar (own-title-bar, test_kwin_bugos)
        self.req = bp.clean_request(request or {})
        self.printers_fn = printers_fn or _printers
        self.options_fn = options_fn or _options
        self.printer_list: list = []
        self.options: dict = {}        # what each printer can do, once it is read (None: that did not work)
        self.changed: set[str] = set()      # what you changed yourself in this window
        self.ppd: dict = {}            # what the chosen printer calls its choices (for lp)
        self.sheets: dict = {}         # and the size of its papers that bugos_print does not know
        self.pdf_path = bp.default_pdf_path(self.req.get("title", ""))
        title = self.req.get("title") or ""
        self.setWindowTitle(t(f"Afdrukken: {title}", f"Print: {title}") if title else t("Afdrukken", "Print"))
        self.setObjectName("afdrukken")
        self.thema_veranderd()
        self.setMinimumWidth(px(480))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(28), px(24), px(28), px(20))
        lay.setSpacing(px(14))

        head = QHBoxLayout()
        head.setSpacing(px(14))
        icon = QLabel()
        icon.setObjectName("printericoon")
        zet_label_icoon(icon, lijn_icoon("printer", "accent", 28, gekozen=None), px(28))
        icon.setFixedSize(px(48), px(48))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(px(2))
        words.addWidget(label(t("Afdrukken", "Print"), "kop2"))
        self.doc = label(title, "sub")
        words.addWidget(self.doc)
        head.addLayout(words, 1)
        lay.addLayout(head)
        self.doc.setVisible(bool(title))

        grid = QGridLayout()
        grid.setHorizontalSpacing(px(14))
        grid.setVerticalSpacing(px(10))
        grid.setColumnStretch(1, 1)
        row = 0

        def add(text: str, widget: QWidget) -> QLabel:
            nonlocal row
            lab = label(text, "", wrap=False)
            lab.setBuddy(widget)
            grid.addWidget(lab, row, 0, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(widget, row, 1)
            row += 1
            return lab

        self.printer = QComboBox()
        self.printer.setAccessibleName(t("Printer", "Printer"))
        add(t("Printer", "Printer"), self.printer)
        self.state = label("", "klein")
        self.state.setObjectName("staat")
        self.state.setWordWrap(True)
        grid.addWidget(self.state, row, 1)
        row += 1

        self.where = QWidget()
        wl = QHBoxLayout(self.where)
        wl.setContentsMargins(0, 0, 0, 0)
        self.where_label = label("", "", wrap=False)
        self.where_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.where_button = Knop(t("Andere plek…", "Elsewhere…"), "stil")
        self.where_button.clicked.connect(self.choose_place)
        wl.addWidget(self.where_label, 1)
        wl.addWidget(self.where_button)
        self.where_row = add(t("Opslaan als", "Save as"), self.where)

        self.copies_box = QWidget()
        cl = QHBoxLayout(self.copies_box)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(px(6))
        self.copies = QLineEdit(str(self.req.get("copies", 1)))
        self.copies.setValidator(QIntValidator(1, 999, self.copies))
        self.copies.setAccessibleName(t("Aantal", "Copies"))
        self.copies.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.copies.setFixedWidth(px(72))
        self.less = ronde_knop("min", t("Eén minder", "One less"), klein=True)
        self.more = ronde_knop("plus", t("Eén meer", "One more"), klein=True)
        self.less.clicked.connect(lambda: self.set_copies(self.copies_value() - 1))
        self.more.clicked.connect(lambda: self.set_copies(self.copies_value() + 1))
        self.copies.textChanged.connect(lambda _t: self.copies_changed())
        self.copies.editingFinished.connect(lambda: self.set_copies(self.copies_value()))
        cl.addWidget(self.less)
        cl.addWidget(self.copies)
        cl.addWidget(self.more)
        cl.addStretch(1)
        self.copies_row = add(t("Aantal", "Copies"), self.copies_box)

        pages = QWidget()
        pl = QHBoxLayout(pages)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(px(8))
        self.pages = QComboBox()
        self.pages.addItem(t("Alle pagina's", "All pages"), "all")
        if self.req.get("current"):
            self.pages.addItem(t("Deze pagina", "This page"), "current")
        self.pages.addItem(t("Kies pagina's", "Choose pages"), "ranges")
        self.pages.setAccessibleName(t("Pagina's", "Pages"))
        self.ranges = QLineEdit(self.req.get("ranges", ""))
        self.ranges.setPlaceholderText(t("bijv. 1-3, 5", "e.g. 1-3, 5"))
        self.ranges.setAccessibleName(t("Welke pagina's", "Which pages"))
        pl.addWidget(self.pages)
        pl.addWidget(self.ranges, 1)
        add(t("Pagina's", "Pages"), pages)
        self.range_error = label("", "klein")
        self.range_error.setObjectName("fout")
        self.range_error.hide()
        grid.addWidget(self.range_error, row, 1)
        row += 1

        self.paper = QComboBox()
        self.paper.setAccessibleName(t("Papier", "Paper"))
        self.paper.view().setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        add(t("Papier", "Paper"), self.paper)

        self.orientation = QComboBox()
        self.orientation.addItem(t("Staand", "Portrait"), "portrait")
        self.orientation.addItem(t("Liggend", "Landscape"), "landscape")
        self.orientation.setAccessibleName(t("Richting", "Orientation"))
        add(t("Richting", "Orientation"), self.orientation)

        self.color = QComboBox()
        self.color.addItem(t("Kleur", "Colour"), True)
        self.color.addItem(t("Zwart-wit", "Black and white"), False)
        self.color.setAccessibleName(t("Kleur", "Colour"))
        self.color_row = add(t("Kleur", "Colour"), self.color)

        self.two_sided = QCheckBox(t("Op beide kanten van het papier", "On both sides of the paper"))
        self.two_sided_row = add(t("Kanten", "Sides"), self.two_sided)

        lay.addLayout(grid)
        self.no_printer = label("", "")
        self.no_printer.setWordWrap(True)
        lay.addWidget(self.no_printer)

        buttons = QHBoxLayout()
        self.add_printer = Knop(t("Printer toevoegen", "Add a printer"), "stil", "lijn:printer")
        self.add_printer.clicked.connect(self.open_printer_settings)
        buttons.addWidget(self.add_printer)
        self.try_again = Knop(t("Opnieuw proberen", "Try again"), "stil", "lijn:verversen")
        self.try_again.clicked.connect(lambda _c=False: self.look_for_printers())
        buttons.addWidget(self.try_again)
        buttons.addStretch(1)
        self.cancel_button = Knop(t("Annuleren", "Cancel"), "gewoon")
        self.cancel_button.clicked.connect(self.reject)
        self.ok_button = Knop(t("Afdrukken", "Print"), "hoofd", "lijn:printer")
        self.ok_button.setMinimumWidth(px(130))
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.ok_button)
        lay.addSpacing(px(4))
        lay.addStretch(1)                       # (rows that a printer does not have leave their room here)
        lay.addLayout(buttons)

        self._answered.connect(self._use_answer)
        self._fill_papers(default_papers(), self.req.get("paper") or "A4")
        self._set_initial()
        self.copies_changed()
        self.printer.currentIndexChanged.connect(lambda _i: self.printer_changed())
        for name, signal in (("paper", self.paper.activated), ("color", self.color.activated),
                             ("two_sided", self.two_sided.clicked)):
            signal.connect(lambda _now, name=name: self.changed.add(name))
        self.pages.currentIndexChanged.connect(lambda _i: self.update_state())
        self.ranges.textChanged.connect(lambda _t: self.ranges_typed())
        self.look_for_printers()

    # ------------------------------------------------------------------------------------------------ filling
    def thema_veranderd(self) -> None:
        self.setStyleSheet(f"""
QDialog#afdrukken {{ background: {K['achter']}; }}
QLabel#printericoon {{ background: {K['accent_zacht']}; border-radius: {px(24)}px; }}
QLabel#staat {{ color: {K['tekst2']}; }}
QLabel#staat[soort="let_op"] {{ color: {K['let_op']}; }}
QLabel#fout {{ color: {K['fout']}; }}
""")

    def _ask(self, question, use) -> None:
        """Let a thread ask CUPS something, and hand the answer to use() (None: no answer, CUPS is not there)."""
        def ask() -> None:
            try:
                answer = question()
            except Exception:  # noqa: BLE001
                log_error("Print window: asking about the printers went wrong")
                answer = None
            try:
                self._answered.emit(use, answer)
            except RuntimeError:        # the window is gone
                pass
        threading.Thread(target=ask, daemon=True, name="bugos-print").start()

    def _use_answer(self, use, answer) -> None:
        use(answer)

    def _add_pdf(self) -> None:
        self.printer.addItem(lijn_icoon("document", "tekst2", 18, gekozen=None), t("Opslaan als PDF", "Save as PDF"),
                             PDF)

    def look_for_printers(self) -> None:
        """Ask CUPS for the printers. Until it answers, the list says so (and has Save as PDF)."""
        self.printer.blockSignals(True)
        self.printer.clear()
        self.printer.addItem(lijn_icoon("zoek", "tekst2", 18, gekozen=None),
                             t("Printers zoeken…", "Looking for printers…"), "")
        self._add_pdf()
        self.printer.blockSignals(False)
        self.printer.setFocus()
        for w in (self.no_printer, self.add_printer, self.try_again):
            w.hide()
        self.show_printer()
        self._ask(self.printers_fn, self.fill_printers)

    def fill_printers(self, found: list | None) -> None:
        """The printers are known: the one that the app asked for first, or the default. Only PDF when there are none,
        or when CUPS did not answer (None)."""
        self.printer_list = sorted(found or [], key=lambda p: (not p.standaard, p.omschrijving.lower()))
        wanted = PDF if self.printer.currentData() == PDF else self.req.get("printer")      # (PDF: you were faster)
        self.printer.hidePopup()        # open already? 'Save as PDF' would move away under your mouse
        self.printer.blockSignals(True)
        self.printer.clear()
        for p in self.printer_list:
            text = p.omschrijving + (t(" (standaard)", " (default)") if p.standaard else "")
            self.printer.addItem(lijn_icoon("printer", "tekst2", 18, gekozen=None), text, p.naam)
        self._add_pdf()
        self.printer.setCurrentIndex(max(0, self.printer.findData(wanted) if wanted else 0))
        self.printer.blockSignals(False)
        self.no_printer.setText(
            t("Printen is nu niet beschikbaar. Je kunt het wel opslaan als PDF.",
              "Printing is not available right now. You can still save it as a PDF.") if found is None else
            t("Er is nog geen printer. Voeg er een toe in Instellingen > Printers, of sla het op als PDF.",
              "There is no printer yet. Add one in Settings > Printers, or save it as a PDF."))
        self.no_printer.setVisible(not self.printer_list)
        self.add_printer.setVisible(found == [])
        self.try_again.setVisible(found is None)
        self.printer_changed()

    def _fill_papers(self, papers: list[tuple[str, str]], paper: str) -> None:
        self.paper.clear()
        for k, name in papers:
            self.paper.addItem(name, k)
        # A label printer can have 60: then ten at a time, in a list that scrolls, not a menu as high as the screen.
        self.paper.setStyleSheet("" if len(papers) <= self.paper.maxVisibleItems() else
                                 "QComboBox { combobox-popup: 0; } QComboBox QAbstractItemView::item "
                                 f"{{ min-height: {px(26)}px; padding-left: 4px; }}")
        self.paper.setCurrentIndex(max(0, self.paper.findData(paper)))

    def _set_initial(self) -> None:
        i = self.pages.findData(self.req.get("pages", "all"))
        self.pages.setCurrentIndex(max(0, i))
        self.orientation.setCurrentIndex(max(0, self.orientation.findData(self.req.get("orientation", "portrait"))))
        self.color.setCurrentIndex(0 if self.req.get("color", True) else 1)
        self.two_sided.setChecked(bool(self.req.get("two_sided", False)))

    def current_printer(self):
        name = self.printer.currentData()
        return next((p for p in self.printer_list if p.naam == name), None)

    def waiting(self) -> bool:
        """Is CUPS still busy with the list, or with what this printer can do? (Save as PDF needs neither.)"""
        name = self.printer.currentData()
        return name != PDF and name not in self.options

    def printer_changed(self) -> None:
        p = self.current_printer()
        if p is not None and p.naam not in self.options:
            self._ask(lambda: self.options_fn(p.naam), lambda opts: self.options_read(p.naam, opts))
        self.show_printer()

    def options_read(self, name: str, opts) -> None:
        self.options[name] = opts
        if self.printer.currentData() == name:      # (else you chose another one in the meantime)
            self.show_printer()

    def show_printer(self) -> None:
        """The rows as the chosen printer has them. Until that is known they stay as they were. Paper, colour and sides
        start as the printer is set to in Settings, unless the app asked for something else or you changed it here."""
        is_pdf = self.printer.currentData() == PDF
        p = self.current_printer()
        self.copies_row.setVisible(not is_pdf)
        self.copies_box.setVisible(not is_pdf)
        if not self.waiting():
            opts = self.options.get(p.naam) if p else None      # None: the standard IPP choices
            own = opts.papier if opts else None
            papers = opts.papieren if opts and opts.papieren else default_papers()
            mine = self.paper.currentData() if is_pdf or "paper" in self.changed else None
            wanted = *bp.same_paper(mine), *bp.same_paper(self.req.get("paper")), own
            self._fill_papers(papers, next((k for k in wanted if k in dict(papers)), "A4"))
            self.sheets = opts.sheets if opts else {}
            can_two = bool(opts and opts.zijden is not None)
            if "two_sided" not in self.changed:
                self.two_sided.setChecked(self.req.get("two_sided", bool(opts and opts.zijden == "twee")))
            if "color" not in self.changed:
                gray = bool(opts and opts.kleur == "zw")
                self.color.setCurrentIndex(self.color.findData(self.req.get("color", not gray)))
            self.ppd = {}
            if can_two:
                self.ppd["two_sided"] = dict(opts.zijden_waarde)
            if opts and opts.kleur is not None:
                self.ppd["color"] = dict(opts.kleur_waarde)
            self.two_sided_row.setVisible(can_two)
            self.two_sided.setVisible(can_two)
            can_color = not is_pdf and (opts is None or opts.color)
            self.color_row.setVisible(can_color)
            self.color.setVisible(can_color)
        self.where_row.setVisible(is_pdf)
        self.where.setVisible(is_pdf)
        self.where_label.setText(self.pdf_path.name)
        self.where_label.setToolTip(platte_tip(str(self.pdf_path)))
        self.ok_button.setText(t("Opslaan", "Save") if is_pdf else t("Afdrukken", "Print"))
        self.ok_button.setIcon(lijn_icoon("opslaan" if is_pdf else "printer", "accent_tekst", 18, gekozen=None))
        self.state.setVisible(not is_pdf)
        self.state.setText("\u00a0")            # (keeps the place of the line, while the list says what it does)
        if p is not None:
            self.state.setText(t("Even kijken…", "One moment…") if self.waiting() else printer_state(p))
            self.state.setProperty("soort", "let_op" if p.staat == "gestopt" or p.onbereikbaar else "")
            self.state.style().unpolish(self.state)
            self.state.style().polish(self.state)
        self.update_state()

    # ------------------------------------------------------------------------------------------------ copies
    def copies_value(self) -> int:
        try:
            return max(1, min(999, int(self.copies.text() or "1")))
        except ValueError:
            return 1

    def set_copies(self, n: int) -> None:
        self.copies.setText(str(max(1, min(999, n))))

    def copies_changed(self) -> None:
        n = self.copies_value()
        self.less.setEnabled(n > 1)
        self.more.setEnabled(n < 999)

    # ------------------------------------------------------------------------------------------------ checks
    def ranges_typed(self) -> None:
        if self.ranges.text().strip() and self.pages.currentData() != "ranges":
            self.pages.setCurrentIndex(self.pages.findData("ranges"))
        self.update_state()

    def ranges_ok(self) -> bool:
        if self.pages.currentData() != "ranges":
            return True
        return bp.parse_ranges(self.ranges.text(), self.req.get("page_count", 0)) is not None

    def update_state(self) -> None:
        choose = self.pages.currentData() == "ranges"
        self.ranges.setEnabled(choose)
        ok = self.ranges_ok()
        empty = choose and not self.ranges.text().strip()
        self.range_error.setVisible(choose and not ok and not empty)
        n = self.req.get("page_count", 0)
        self.range_error.setText(
            t("Dit document heeft 1 pagina. Typ 1.", "This document has 1 page. Type 1.") if n == 1 else
            t("Typ paginanummers zoals 1-3, 5. Het document heeft {n} pagina's.",
              "Type page numbers like 1-3, 5. The document has {n} pages.").format(n=n) if n else
            t("Typ paginanummers zoals 1-3, 5.", "Type page numbers like 1-3, 5."))
        self.ok_button.setEnabled(ok and not empty and not self.waiting())

    # ------------------------------------------------------------------------------------------------ actions
    def choose_place(self) -> None:
        import bugos_kiezer as kiezer   # the BugOS file chooser (in the style of Files), not KDE's
        path = kiezer.bewaar_als(self, t("Opslaan als PDF", "Save as PDF"), str(self.pdf_path),
                                 t("PDF-bestand (*.pdf)", "PDF file (*.pdf)"))
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            self.pdf_path = Path(path)
            self.where_label.setText(self.pdf_path.name)
            self.where_label.setToolTip(platte_tip(str(self.pdf_path)))

    def open_printer_settings(self) -> None:
        try:
            subprocess.Popen(["bugos-settings", "printers"], stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass

    def choice(self) -> bp.Choice:
        is_pdf = self.printer.currentData() == PDF
        paper = str(self.paper.currentData() or "A4")
        return bp.Choice(
            printer="" if is_pdf else str(self.printer.currentData() or ""),
            copies=1 if is_pdf else self.copies_value(),
            pages=str(self.pages.currentData() or "all"), ranges=self.ranges.text().strip(),
            orientation=str(self.orientation.currentData()), two_sided=not is_pdf and self.two_sided.isChecked()
            and self.two_sided.isVisibleTo(self), color=True if is_pdf else bool(self.color.currentData()),
            paper=paper, sheet=self.sheets.get(paper), result="pdf" if is_pdf else "print",
            pdf_path=str(self.pdf_path) if is_pdf else "", extra={} if is_pdf else {"ppd": dict(self.ppd)})

    def accept(self) -> None:
        if not self.ok_button.isEnabled():
            return
        super().accept()


# ================================================================================================= for BugOS's own apps

def page_layout(c: bp.Choice):
    """QPageLayout for the paper and orientation in the choice."""
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize
    w, h, left, top, right, bottom = bp.sheet_of(c)
    size = QPageSize(QSizeF(w, h), QPageSize.Unit.Millimeter, c.paper, QPageSize.SizeMatchPolicy.FuzzyMatch)
    orient, white = QPageLayout.Orientation.Portrait, QMarginsF(left, top, right, bottom)
    if c.orientation == "landscape":        # (the printer decides which end goes in first)
        ends, sides = max(top, bottom), max(left, right)
        orient, white = QPageLayout.Orientation.Landscape, QMarginsF(ends, sides, ends, sides)
    return QPageLayout(size, orient, white, QPageLayout.Unit.Millimeter)


def pdf_printer(path: str, c: bp.Choice, title: str = ""):
    """A QPrinter that writes a PDF with the paper and orientation from the choice."""
    from PySide6.QtPrintSupport import QPrinter
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(path)
    printer.setPageLayout(page_layout(c))
    printer.setDocName(title)
    printer.setCreator("BugOS")
    if not c.color:
        printer.setColorMode(QPrinter.ColorMode.GrayScale)
    return printer


def print_document(parent: QWidget | None, request: dict, render, dialog_fn=None) -> tuple[str, str]:
    """BugOS's own apps print with this: the BugOS Print window, then the document as a PDF (render draws it),
    then lp, or the PDF stays where you chose to save it.

    request: as for bugos-print (title, page_count, current, and 'current_page': the page you are on, from 0).
    render(printer, pages) -> bool: draw the document on the QPrinter; pages is a sorted list of page numbers
    from 0, or None for all of them.
    Returns (what, detail): ('printed', printer), ('saved', path), ('cancelled', ''), ('failed', why) or
    ('kde', '') when you asked for KDE's window (the app then shows Qt's own)."""
    if bp.kde_wanted():
        return "kde", ""
    import importlib.util
    if importlib.util.find_spec("PySide6.QtPrintSupport") is None:     # is the part for printing there?
        return "failed", t("Het onderdeel om af te drukken ontbreekt.", "The part for printing is missing.")
    d = (dialog_fn or PrintDialog)(request, parent)
    if not d.exec():
        return "cancelled", ""
    c = d.choice()
    title = str(request.get("title") or "")
    pages = bp.page_list(c, int(request.get("page_count") or 0), int(request.get("current_page") or 0))
    if c.result == "pdf":
        target = Path(c.pdf_path)
        part = target.with_name(fit_name(target.name, ".part"))
        try:
            ok = render(pdf_printer(str(part), c, title), pages) and bp.pdf_complete(part)
            if ok:
                part.replace(target)
        except OSError:
            ok = False
        part.unlink(missing_ok=True)
        if not ok:
            return "failed", t("Opslaan als PDF lukte niet. Kun je op die plek opslaan?",
                               "Saving as PDF did not work. Can you save in that place?")
        return "saved", str(target)
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix="bugos-print-", suffix=".pdf",
                               dir=os.environ.get("XDG_RUNTIME_DIR") or None)
    os.close(fd)
    try:
        if not render(pdf_printer(tmp, c, title), pages) or not bp.pdf_complete(tmp):
            return "failed", t("Afdrukken lukte niet: het document kon niet worden klaargemaakt.",
                               "Printing did not work: the document could not be prepared.")
        if not bp.send_to_printer(c, tmp, title, (c.extra or {}).get("ppd")):
            return "failed", t("Afdrukken lukte niet. Staat de printer aan?", "Printing did not work. Is the printer on?")
        return "printed", c.printer
    finally:
        Path(tmp).unlink(missing_ok=True)


def text_document_for(doc, printer, font=None):
    """A copy of a QTextDocument laid out on the paper of this printer (2 cm margins, like Qt does; less on a label).
    font: the letters on paper (default: the document's own, so zooming in on screen does not count when given)."""
    from PySide6.QtCore import QSizeF
    from PySide6.QtGui import QFont, QTextOption
    from PySide6.QtPrintSupport import QPrinter
    copy = doc.clone()
    font = QFont(font if font is not None else doc.defaultFont())
    if font.pixelSize() > 0:      # a size in screen pixels would come out tiny on a 1200 dpi printer
        font.setPointSizeF(font.pixelSize() * 72 / 96)
    copy.setDefaultFont(font)
    option = copy.defaultTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)   # long lines go on, not off the paper
    copy.setDefaultTextOption(option)
    copy.documentLayout().setPaintDevice(printer)
    body = printer.pageRect(QPrinter.Unit.DevicePixel)
    copy.setPageSize(QSizeF(body.width(), body.height()))
    area = printer.pageRect(QPrinter.Unit.Millimeter)
    short = min(area.width(), area.height())
    fmt = copy.rootFrame().frameFormat()
    fmt.setMargin((20 if short > 80 else short / 10) / 25.4 * 96)   # the layout scales it up to the printer's dots
    copy.rootFrame().setFrameFormat(fmt)
    return copy


def text_page_count(doc, c: bp.Choice | None = None, font=None) -> int:
    """How many pages a QTextDocument takes on paper (A4 portrait unless the choice says otherwise)."""
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".pdf", dir=os.environ.get("XDG_RUNTIME_DIR") or None) as f:
        return text_document_for(doc, pdf_printer(f.name, c or bp.Choice()), font).pageCount()


def paint_text_document(doc, printer, pages: list[int] | None = None, font=None) -> bool:
    """Draw a QTextDocument on the printer, only the given pages (from 0), each on its own sheet."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QAbstractTextDocumentLayout, QPainter, QPalette
    copy = text_document_for(doc, printer, font)
    total = copy.pageCount()
    todo = [p for p in (range(total) if pages is None else pages) if 0 <= p < total]
    if not todo:
        return False
    page = copy.pageSize()
    ink = QPalette()
    ink.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black)     # not the theme's: that is near white in dark (B434)
    painter = QPainter()
    if not painter.begin(printer):
        return False
    for i, n in enumerate(todo):
        if i:
            printer.newPage()
        painter.save()
        painter.translate(0, -n * page.height())
        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.palette = ink
        ctx.clip = QRectF(0, n * page.height(), page.width(), page.height())
        painter.setClipRect(ctx.clip)
        copy.documentLayout().draw(painter, ctx)
        painter.restore()
    return painter.end()
