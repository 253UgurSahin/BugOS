#!/usr/bin/env python3
"""Test of the BugOS Print window (bugos_print.py, bugos_print_dialog.py, bugos-print) and the portal's Print
(bugos-portal): page ranges, what the app gets back, the lp command, saving as PDF, the window, and the whole way
over D-Bus (PreparePrint, then Print with the document; the safety net to KDE).

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_print.py

The D-Bus part needs a python with python3-gi (BUGOS_GI_PYTHON=/usr/bin/python3.12 if this one has none), and
dbus-daemon. Without them that part is skipped.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import ClassVar

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
TMP = Path(tempfile.mkdtemp(prefix="bugos-print-test-"))
HOME = TMP / "home"
(HOME / ".config/bugos").mkdir(parents=True)
(HOME / "Documents").mkdir()
# Where xdg-user-dir is installed (the CI runner) it answers $HOME when DOCUMENTS is not set; say it, like on BugOS.
(HOME / ".config/user-dirs.dirs").write_text('XDG_DOCUMENTS_DIR="$HOME/Documents"\n', encoding="utf-8")
os.environ.pop("LC_ALL", None)
os.environ.pop("BUGOS_PRINT", None)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_RUNTIME_DIR=str(TMP), LANG="nl_NL.UTF-8",
                  LANGUAGE="nl", BUGOS_PYTHON=str(PY), BUGOS_THEMA="licht", BUGOS_MEERDERE="1",
                  BUGOS_INSTELLINGEN_VOORBEELD="1")
sys.path.insert(0, str(PY))

import bugos_print as bp  # noqa: E402

fouten = 0


def klopt(cond: bool, text: str) -> None:
    global fouten
    print(("OK    " if cond else "FOUT  ") + text, flush=True)
    if not cond:
        fouten += 1


print("== 1. the rules")
klopt(bp.parse_ranges("1-3, 5") == [(1, 3), (5, 5)] and bp.parse_ranges("2-", 6) == [(2, 6)]
      and bp.parse_ranges("-2") == [(1, 2)] and bp.parse_ranges("4;7") == [(4, 4), (7, 7)]
      and bp.parse_ranges("1–2") == [(1, 2)],
      "pages: '1-3, 5', '2-' (to the end), '-2', a semicolon, a long dash")
klopt(bp.parse_ranges("") is None and bp.parse_ranges("3-1") is None and bp.parse_ranges("0") is None
      and bp.parse_ranges("a") is None and bp.parse_ranges("2-") is None and bp.parse_ranges("1-9", 4) is None
      and bp.parse_ranges("-") is None,
      "pages: empty, backwards, page 0, letters, '2-' without a page count, past the end, a lone dash: refused")
klopt(bp.gtk_ranges([(1, 3), (5, 5)]) == "0-2,4" and bp.from_gtk_ranges("0-2,4") == "1-3, 5"
      and bp.cups_ranges([(1, 3), (5, 5)]) == "1-3,5", "pages: GTK counts from 0, CUPS and you from 1")

req = bp.request_from_portal("org.gnome.TextEditor", "Brief", {"printer": "HP_LaserJet", "n-copies": "3",
                             "print-pages": "ranges", "page-ranges": "1-2", "duplex": "horizontal",
                             "use-color": "false"},
                             {"Orientation": "landscape", "Name": "na_letter"}, {"modal": True})
klopt(req["printer"] == "HP_LaserJet" and req["copies"] == 3 and req["pages"] == "ranges" and req["ranges"] == "2-3"
      and req["two_sided"] and req["color"] is False and req["orientation"] == "landscape" and req["paper"] == "Letter"
      and req["title"] == "Brief", "portal -> request: printer, copies, pages, sides, colour, orientation, paper")

# B614: at its next print an app sends what it kept of the last one: the settings and the page setup, or one of the two
# with a new one for the other. GTK (3 and 4, measured) has the printer's own name for the paper in PPDName, and says
# "custom-ppd_…" in the settings for a paper that it does not know. BugOS looked at neither: a label was forgotten.
NEW = {"PPDName": "A4", "Orientation": "portrait"}


def next_print(paper: str, settings: bool, page_setup: bool) -> str | None:
    """The paper that BugOS hears at the next print of an app that kept these answers of a print on this paper."""
    c = bp.Choice(paper=paper)
    page = {"PPDName": bp.portal_page_setup(c)["PPDName"]} if page_setup else NEW
    return bp.request_from_portal("", "", bp.portal_settings(c) if settings else {}, page, {}).get("paper")


_back = {what: [next_print(x, *kept) for x in ("w102h252", "Photo4x6", "A5", "A4")] for what, kept in
         {"both": (True, True), "settings": (True, False), "page setup": (False, True)}.items()}
klopt(_back == {"both": ["w102h252", "Photo4x6", "A5", "A4"], "settings": ["w102h252", "4x6", "A5", "A4"],
                "page setup": ["w102h252", "Photo4x6", "A5", None]},
      f"B614: the paper of the last print comes back, whatever the app kept of it ({_back})")
_back = [bp.request_from_portal("", "", s, p, {}).get("paper") for s, p in (({}, NEW), ({}, {}), (
    {}, {"Name": "custom"}), ({}, {"Name": "ppd_w102h252"}), ({"paper-format": "custom-iso_a5"}, {}),
    ({}, {"PPDName": "om_small-photo"}))]       # (10 x 15 cm that the app chose itself, in its own page setup)
klopt(_back == [None, None, None, "w102h252", "A5", "100x150mm"],
      f"B614: an app that kept nothing gets the printer's own paper; the names of GTK are understood ({_back})")
klopt(bp.request_from_portal("", "", {"n-copies": "lots"}, {}, {})["copies"] == 1
      and bp.clean_request({"copies": 5000, "pages": "weird", "two_sided": "yes"}) == {
          "title": "", "app": "", "current": False, "page_count": 0, "copies": 999},
      "request: nonsense becomes safe defaults")

c = bp.Choice(printer="HP_LaserJet", copies=2, pages="ranges", ranges="2-3", orientation="landscape",
              two_sided=True, color=False, paper="A4")
s = bp.portal_settings(c)
klopt(s["printer"] == "HP_LaserJet" and s["n-copies"] == "2" and s["print-pages"] == "ranges"
      and s["page-ranges"] == "1-2" and s["duplex"] == "horizontal" and s["use-color"] == "false"
      and s["orientation"] == "landscape" and s["paper-format"] == "iso_a4" and s["paper-width"] == "210",
      "choice -> settings for the app (all text, GTK's names)")
ps = bp.portal_page_setup(c, {"MarginTop": 10.0, "MarginLeft": "x"})
klopt(ps["Name"] == "iso_a4" and ps["Width"] == 210.0 and ps["Height"] == 297.0 and ps["Orientation"] == "landscape"
      and ps["MarginTop"] == 10.0 and ps["MarginLeft"] == bp.DEFAULT_MARGIN_MM, "choice -> page setup (mm, margins)")

klopt(bp.read_answer('noise\n{"result": "print", "printer": "P", "copies": 4, "two_sided": true, '
                     '"extra": {"ppd": {"color": {"kleur": "RGB", "zw": "Gray"}, "two_sided": {"een": "x;rm"}}}}')
      == bp.Choice(printer="P", copies=4, two_sided=True, extra={"ppd": {"color": {"kleur": "RGB", "zw": "Gray"}}})
      and bp.read_answer("") is None and bp.read_answer('{"result": "maybe"}') is None,
      "answer: the last line of JSON; a printer name that looks like a command is dropped; nothing: None")

cmd = bp.lp_command(c, "/tmp/doc.pdf", "Brief\nx", {"two_sided": {"een": "None", "twee": "DuplexNoTumble"},
                                                    "color": {"kleur": "RGB", "zw": "Gray"}})
klopt(cmd[:5] == ["lp", "-d", "HP_LaserJet", "-n", "2"] and "Duplex=DuplexNoTumble" in cmd
      and "ColorModel=Gray" in cmd and "media=A4" in cmd and cmd[-2:] == ["--", "/tmp/doc.pdf"]
      and "Brief x" in cmd and not any(x.startswith("page-ranges") for x in cmd),
      "lp: printer, copies, the printer's own names for sides and colour; no page ranges (the app did that)")
cmd = bp.lp_command(bp.Choice(printer="P", two_sided=True, color=False, pages="ranges", ranges="1,3"), "/f",
                    apply_ranges=True)
klopt("sides=two-sided-long-edge" in cmd and "print-color-mode=monochrome" in cmd and "page-ranges=1,3" in cmd,
      "lp without a PPD: the standard IPP names; CUPS picks the pages for a document that was finished before")

# B506: a paper that is not one of our own (a label printer, a photo printer): the page was A4, and lp was not told
# which paper, so an address label came out at a third of its size.
LABEL = bp.Choice(printer="Label", paper="w79h252")                 # by its name: 79 x 252 points
CARD = bp.Choice(printer="Photo", paper="Postcard", sheet=(100.0, 148.0, 3.0, 4.0, 3.0, 12.5))    # by its driver
_media = [[x for x in bp.lp_command(c, "/f") if x.startswith("media=")] for c in (LABEL, CARD, bp.Choice(paper="A3+SM"),
          bp.Choice(paper="Custom.WIDTHxHEIGHT"), bp.Choice(paper="A4,Manual"), bp.Choice(paper="x -o raw"))]
klopt(_media == [["media=w79h252"], ["media=Postcard"], ["media=A3+SM"], [], [], []],
      f"B506: lp always hears which paper; only what is no name of a paper is left out ({_media})")
_gtk = {"MarginTop": 6.35, "MarginBottom": 14.2, "MarginLeft": 6.35, "MarginRight": 6.35}     # of the A4 that it had
_pages = [bp.portal_page_setup(c, _gtk) for c in (LABEL, CARD)]
klopt([(p["PPDName"], p["Name"], round(p["Width"], 1), round(p["Height"], 1)) for p in _pages]
      == [("w79h252", "ppd_w79h252", 27.9, 88.9), ("Postcard", "ppd_Postcard", 100.0, 148.0)]
      and [p["MarginBottom"] for p in _pages][1] == 12.5 and all(0 < _pages[0][k] < 2 for k in _gtk),
      f"B506: an app gets the size of that paper, and the edges of it that stay white ({_pages})")
_formats = [[bp.portal_settings(c).get(f"paper-{k}") for k in ("format", "width", "height")] for c in (LABEL, CARD)]
klopt(_formats == [["custom-ppd_w79h252", "27.8694", "88.9"], ["custom-ppd_Postcard", "100", "148"]],
      f"B506: the same in the settings, in the words of GTK ({_formats})")
_sent = [bp.read_answer(c.as_json()) for c in (LABEL, CARD, bp.Choice(paper="B7", sheet=(1, 2)),
                                               bp.Choice(paper="B7", sheet=(90.0, 120.0, 50.0, 0.0, 50.0, 0.0)))]
klopt(_sent[:2] == [LABEL, CARD] and [c.sheet for c in _sent[2:]] == [None, None],
      f"B506: the size goes along from the window to the portal, nonsense does not ({_sent[2:]})")

p = bp.default_pdf_path("Factuur: maart/april", HOME / "Documents")
klopt(p == HOME / "Documents/Factuur  maart april.pdf", f"PDF: a safe name in Documents ({p.name})")
p.write_text("x")
klopt(bp.default_pdf_path("Factuur: maart/april", HOME / "Documents").name == "Factuur  maart april (2).pdf"
      and bp.default_pdf_path("", HOME / "Documents").name == "Document.pdf"
      and bp.default_pdf_path("a.pdf", HOME / "Documents").name == "a.pdf",
      "PDF: ' (2)' when taken, 'Document' without a title, no '.pdf.pdf'")
(HOME / "Documents/Lost.pdf").symlink_to(TMP / "gone/Lost.pdf")
klopt(bp.default_pdf_path("Lost", HOME / "Documents").name == "Lost (2).pdf",
      "B631: PDF: a name that a broken shortcut has is taken too")
_names = []
for _i in range(2):      # 120 characters of Japanese are 360 bytes, and a name can be 255 bytes long (B391)
    _names.append(bp.default_pdf_path("日" * 120, HOME / "Documents"))
    try:
        _names[-1].write_text("x")
    except OSError as e:
        print(e)
klopt([(p.exists(), p.name.lstrip("日")) for p in _names] == [(True, ".pdf"), (True, " (2).pdf")],
      f"B391: PDF: the name fits too when the title is Japanese ({[p.name[-9:] for p in _names]})")
src = TMP / "src.pdf"
src.write_bytes(b"%PDF-1.4 hello")
fd = os.open(src, os.O_RDONLY)
os.lseek(fd, 5, 0)
ok = bp.save_pdf(fd, str(HOME / "Documents/out.pdf"))
klopt(ok and (HOME / "Documents/out.pdf").read_bytes() == b"%PDF-1.4 hello"
      and not (HOME / "Documents/out.pdf.part").exists() and os.lseek(fd, 0, 1) >= 0,
      "save: the whole document (from the start), via a temporary file")
klopt(not bp.save_pdf(fd, str(TMP / "no/such/dir/x.pdf")), "save: an impossible place: False, nothing left behind")
# B391: a name can be 255 bytes long, and the temporary name beside it was longer than the name itself.
LONG = HOME / "Documents" / "long names"
LONG.mkdir()
klopt(bp.save_pdf(fd, str(LONG / ("n" * 251 + ".pdf"))) and [len(p.name) for p in LONG.iterdir()] == [255],
      f"B391: a PDF with a name of 255 bytes can be saved ({[len(p.name) for p in LONG.iterdir()]})")
os.close(fd)
klopt(not bp.kde_wanted(), "KDE's print window only if you ask for it")
(HOME / ".config/bugos/print-kde").touch()
klopt(bp.kde_wanted(), "~/.config/bugos/print-kde: KDE's print window")
(HOME / ".config/bugos/print-kde").unlink()

print("== 2. the window")
import bugos_config as bi  # noqa: E402
import bugos_ui  # noqa: E402
from bugos_print_dialog import PDF, PrintDialog, printer_state  # noqa: E402

app = bugos_ui.maak_app("bugos-print", "bugos-print", ["x"])


def until(true, seconds: float = 10) -> bool:
    """Let the window work until this is so."""
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return true()


def ready(window: PrintDialog) -> bool:
    """Wait until the window knows the printers and what the chosen one can do: until then Print is off."""
    app.processEvents()
    return until(window.ok_button.isEnabled)


d = PrintDialog({"title": "Factuur maart", "page_count": 4, "current": True})
d.show()
ready(d)
klopt(d.printer.currentData() == "HP_LaserJet" and "standaard" in d.printer.currentText()
      and d.printer.itemData(d.printer.count() - 1) == PDF and d.state.text() == "Klaar"
      and d.ok_button.text() == "Afdrukken" and d.windowTitle() == "Afdrukken: Factuur maart",
      "window: the default printer first and ready, 'Save as PDF' last")
klopt(d.two_sided.isVisible() and d.color.isVisible() and d.ppd == {"two_sided": {"een": "None",
      "twee": "DuplexNoTumble"}, "color": {"kleur": "RGB", "zw": "Gray"}} and d.paper.currentData() == "A4",
      "window: this printer can do two sides and black and white; paper A4 (from lpoptions)")
d.more.click()
d.more.click()
d.less.click()
klopt(d.copies_value() == 2 and d.less.isEnabled(), "window: + + - gives 2 copies")
d.set_copies(1)
klopt(not d.less.isEnabled(), "window: 1 copy: the minus button is off")
d.ranges.setText("2-3")
klopt(d.pages.currentData() == "ranges" and d.ok_button.isEnabled(), "window: typing pages picks 'Kies pagina's'")
d.ranges.setText("2-9")
klopt(not d.ok_button.isEnabled() and d.range_error.isVisible()
      and all(x in d.range_error.text() for x in ("1-3, 5", "4 pagina's")),
      "window: page 9 of 4: a clear message and Print is off")
d.ranges.setText("2-3")
d.two_sided.setChecked(True)
d.color.setCurrentIndex(1)
ch = d.choice()
klopt(ch.printer == "HP_LaserJet" and ch.ranges == "2-3" and ch.two_sided and not ch.color and ch.result == "print"
      and ch.extra["ppd"]["color"]["zw"] == "Gray", "window: the choice (printer, pages, sides, colour, PPD names)")
d.printer.setCurrentIndex(1)
ready(d)
klopt("Niet bereikbaar" in d.state.text() and not d.two_sided.isVisible() and d.paper.findData("4x6") < 0
      and d.paper.findData("Photo4x6") >= 0,
      "window: the Canon is not reachable (said plainly); no duplexer installed: no two sides; its own papers")
d.printer.setCurrentIndex(d.printer.count() - 1)
app.processEvents()
ch = d.choice()
klopt(d.ok_button.text() == "Opslaan" and not d.copies_box.isVisible() and not d.color.isVisible()
      and d.where.isVisible() and d.where_label.text() == "Factuur maart.pdf"
      and ch.result == "pdf" and ch.pdf_path.endswith("Documents/Factuur maart.pdf") and ch.printer == "",
      "window: Save as PDF: no copies or colour, where it goes, and Save")
d.close()

d2 = PrintDialog({"printer": "Canon_PIXMA", "copies": 3, "orientation": "landscape", "color": False, "pages": "ranges",
                  "ranges": "1"}, printers_fn=list, options_fn=lambda n: None)
d2.show()
ready(d2)
klopt(d2.printer.count() == 1 and d2.printer.currentData() == PDF and d2.no_printer.isVisible()
      and d2.add_printer.isVisible(), "window: no printer yet: say so, offer to add one, Save as PDF still works")
d3 = PrintDialog({"printer": "Canon_PIXMA", "copies": 3, "orientation": "landscape", "color": False})
ready(d3)
klopt(d3.printer.currentData() == "Canon_PIXMA" and d3.copies_value() == 3 and d3.orientation.currentData() ==
      "landscape" and d3.color.currentData() is False, "window: what the app suggested is filled in")
with contextlib.redirect_stderr(io.StringIO()) as _said:
    d4 = PrintDialog({}, printers_fn=lambda: (_ for _ in ()).throw(OSError("no cups")))
    ready(d4)
klopt(d4.printer.count() == 1, "window: CUPS not answering: only Save as PDF, no crash")
# B620: a mistake in our own code gave the same window, "Printing is not available right now", and nothing said why.
_why = [_said.getvalue()]
with contextlib.redirect_stderr(io.StringIO()) as _said:
    d4c = PrintDialog({}, options_fn=lambda name: name.no_such_thing)
    ready(d4c)
    d4c.close()
_why.append(_said.getvalue())
klopt("OSError: no cups" in _why[0] and "AttributeError" in _why[1] and all("Traceback" in x for x in _why),
      f"B620: window: an unexpected error while it asks CUPS something is in the journal ({[x[-60:] for x in _why]})")
# B508: and it says so. It said "There is no printer yet" and asked you to add one, which does not work then either.
_cups = [None]
d4b = PrintDialog({"printer": "Canon_PIXMA"}, printers_fn=lambda: _cups[0])
d4b.show()
ready(d4b)


def no_printers(window: PrintDialog) -> tuple:
    """What the window says when it has no printers, and the buttons for that."""
    return (window.no_printer.text() if window.no_printer.isVisible() else "",
            [b.text() for b in window.findChildren(bugos_ui.Knop) if b.isVisible() and b.text() in
             ("Printer toevoegen", "Opnieuw proberen")], window.printer.currentText())


_off = no_printers(d4b)
klopt(_off == ("Printen is nu niet beschikbaar. Je kunt het wel opslaan als PDF.", ["Opnieuw proberen"],
               "Opslaan als PDF"), f"B508: window: CUPS does not answer: it says so, with 'Try again' ({_off})")
klopt(printer_state(bi.Printer("x", "x", "gestopt", False, gepauzeerd=True)).startswith("Gepauzeerd"),
      "window: a paused printer says how to turn it back on")
_cups[0] = []
d4b.try_again.click()
_asked = d4b.printer.currentText(), d4b.ok_button.isEnabled()
ready(d4b)
_none = no_printers(d4b)
klopt(_asked == ("Printers zoeken…", False) and _none[1:] == (["Printer toevoegen"], "Opslaan als PDF")
      and _none[0].startswith("Er is nog geen printer."),
      f"B508: window: CUPS is back, but there are no printers: then you can add one ({_asked}, {_none})")
_cups[0] = bi.printers()
d4b.look_for_printers()
ready(d4b)
klopt(no_printers(d4b) == ("", [], "Canon PIXMA (boven)"),
      f"B508: window: and with the printers, the one that the app asked for ({no_printers(d4b)})")
for w in (d2, d3, d4, d4b):
    w.close()

# B504: CUPS looks around on the network for a second before each answer. The window waited for two answers before it
# showed itself, and froze for the next one when you chose another printer. Here CUPS answers when the gate opens.
gate = {"printers": threading.Event(), "HP_LaserJet": threading.Event(), "Canon_PIXMA": threading.Event()}


def at_the_gate(what: str, answer):
    gate[what].wait(2)
    return answer


def looks(window: PrintDialog) -> tuple:
    app.processEvents()
    state = window.state.text().strip() if window.state.isVisible() else ""
    return window.printer.currentText(), state, window.ok_button.isEnabled()


d5 = PrintDialog({"title": "Factuur"}, printers_fn=lambda: at_the_gate("printers", bi.printers()),
                 options_fn=lambda name: at_the_gate(name, bi.printer_opties(name)))
d5.show()
_first, _height = looks(d5), d5.height()
d5.printer.showPopup()
gate["printers"].set()
until(lambda: d5.printer.count() == 3)
_second, _open = looks(d5), d5.printer.view().isVisible()
gate["HP_LaserJet"].set()
ready(d5)
klopt(not _open and d5.height() == _height,
      f"B504: a list that you opened too soon closes, and the window does not jump ({_height}, {d5.height()})")
_hp = "Bugie's HP LaserJet (standaard)"
klopt([_first, _second, looks(d5)] == [("Printers zoeken…", "", False), (_hp, "Even kijken…", False),
                                       (_hp, "Klaar", True)],
      f"B504: the window is there at once, and fills itself while CUPS looks around ({_first}, {_second}, {looks(d5)})")
d5.printer.setCurrentIndex(1)
_first = looks(d5)
d5.printer.setCurrentIndex(0)
_back = looks(d5)
gate["Canon_PIXMA"].set()
until(lambda: False, 0.2)          # the answer about the Canon comes, while the HP is chosen
klopt(_first == ("Canon PIXMA (boven)", "Even kijken…", False) and _back[2] and looks(d5) == _back
      and d5.two_sided.isVisible() and d5.paper.findData("Photo4x6") < 0,
      f"B504: another printer: no waiting either; an answer that comes too late is not shown with this one ({_first})")
d5.printer.setCurrentIndex(1)
klopt(looks(d5)[2] and not d5.two_sided.isVisible() and d5.paper.findData("Photo4x6") >= 0,
      "B504: what a printer can do is asked once")
gate["printers"].clear()
d6 = PrintDialog({"title": "Factuur"}, printers_fn=lambda: at_the_gate("printers", bi.printers()))
d6.show()
_words = d6.no_printer.isVisible() or d6.add_printer.isVisible()
d6.printer.setCurrentIndex(d6.printer.findData(PDF))
_first = looks(d6)
gate["printers"].set()
until(lambda: d6.printer.count() == 3)
klopt(not _words and _first == ("Opslaan als PDF", "", True) and looks(d6) == _first and d6.printer.count() == 3,
      f"B504: Save as PDF need not wait, and stays chosen when the printers come ({_first}, {looks(d6)})")
for w in (d5, d6):
    w.close()

# B505: Settings says of the printer's sides and colour "These choices are used every time", but this window always
# started with one side and colour, and sent that to the printer.
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


def sides_and_colour(window: PrintDialog) -> tuple:
    """What the window shows, and what goes to lp."""
    ready(window)
    choice = window.choice()
    command = bp.lp_command(choice, "x.pdf", "", choice.extra.get("ppd"))
    return (window.two_sided.isChecked(), window.color.currentData(),
            [x for x in command if x.startswith(("Duplex=", "ColorModel=", "sides=", "print-color-mode="))])


bi.printer_opties("HP_LaserJet")
bi.zet_printer_opties("HP_LaserJet", {"Duplex": "DuplexNoTumble", "ColorModel": "Gray"})
d7 = PrintDialog({"title": "Brief"})
d7.show()
_own = sides_and_colour(d7)
klopt(_own == (True, False, ["Duplex=DuplexNoTumble", "ColorModel=Gray"]),
      f"B505: the window starts with the sides and the colour that the printer is set to ({_own})")
d7.printer.setCurrentIndex(1)
_other = sides_and_colour(d7)
klopt(_other == (False, True, ["ColorModel=RGB"]),
      f"B505: another printer: its own settings, and nothing about sides when there is nothing to choose ({_other})")
d7.printer.setCurrentIndex(0)
d7.two_sided.click()
QTest.keyClick(d7.color, Qt.Key.Key_Up)
d7.printer.setCurrentIndex(1)
ready(d7)
d7.printer.setCurrentIndex(0)
_mine = sides_and_colour(d7)
klopt(_mine == (False, True, ["Duplex=None", "ColorModel=RGB"]),
      f"B505: what you choose yourself stays, also after a look at another printer ({_mine})")
d8 = PrintDialog({"title": "Brief", "two_sided": False, "color": True})
_asked = sides_and_colour(d8)
klopt(_asked == (False, True, ["Duplex=None", "ColorModel=RGB"]),
      f"B505: an app that asks for one side and colour gets that ({_asked})")
bi.zet_printer_opties("HP_LaserJet", {"Duplex": "None", "ColorModel": "RGB"})
for w in (d7, d8):
    w.close()

# B506, in the window: a label has the name that its maker gave it, and its size goes along with the choice.
ADDRESS = (27.87, 88.9, 1.5, 5.8, 1.0, 1.5)         # the size of a label, and what stays white around it (mm)
_can = {"HP_LaserJet": bi.Opties("w79h252", [("w79h252", "30252 Address")], None, {}, None, {}, {"w79h252": ADDRESS}),
        "Canon_PIXMA": bi.Opties("A4", [("A4", "A4"), ("100x150mm", "Foto 10 x 15 cm")], None, {}, None, {})}
d9 = PrintDialog({"title": "Adres"}, options_fn=_can.get)
d9.show()
ready(d9)
_label = d9.paper.currentText(), d9.choice().paper, d9.choice().sheet
d9.printer.setCurrentIndex(d9.printer.findData(PDF))
_pdf = d9.paper.currentText(), d9.choice().sheet
d9.printer.setCurrentIndex(1)
ready(d9)
klopt(_label == ("30252 Address", "w79h252", ADDRESS) and _pdf == ("A4", None),
      f"B506: the window shows the label by its name and passes on its size; a PDF is on A4 ({_label}, {_pdf})")
_texts = [d9.paper.itemText(i) for i in range(d9.paper.count())]
klopt(_texts == ["A4", "Foto 10 x 15 cm"], f"B506: the papers have the same names here as in Settings ({_texts})")
d9.close()

# B536: a printer that only prints black and white. The window offered "Colour" for it.
_a4 = [("A4", "A4")]
_can = {"HP_LaserJet": bi.Opties("A4", _a4, None, {}, None, {}, color=False),
        "Canon_PIXMA": bi.Opties("A4", _a4, None, {}, None, {})}
d10 = PrintDialog({"title": "Brief"}, options_fn=_can.get)
d10.show()
ready(d10)


def colour_row(window: PrintDialog) -> tuple:
    """Can you choose a colour, and what does the printer hear about it?"""
    c = window.choice()
    said = [x for x in bp.lp_command(c, "x.pdf", "", c.extra.get("ppd")) if "olor" in x]
    return window.color.isVisible(), window.color_row.isVisible(), said


_rows = {"laser": colour_row(d10)}
d10.printer.setCurrentIndex(1)
ready(d10)
_rows["inkjet"] = colour_row(d10)
d10.printer.setCurrentIndex(d10.printer.findData(PDF))
_rows["pdf"] = d10.color.isVisible(), d10.color_row.isVisible(), []
_can.clear()
d10.options.clear()
d10.printer.setCurrentIndex(0)
ready(d10)
_rows["unknown"] = colour_row(d10)
klopt(_rows == {"laser": (False, False, []), "inkjet": (True, True, []), "pdf": (False, False, []),
                "unknown": (True, True, [])},
      f"B536: 'Colour' is only there for a printer that can print in colour ({_rows})")
d10.close()

# B605: a label printer has 60 papers. The list shows ten of them and scrolls (it was a menu as high as the screen). And
# such a printer has no colour and no sides: what stays free goes above the buttons, not into the heading.
_can = {"HP_LaserJet": bi.Opties("w7", [(f"w{n}", f"{30000 + n} Address") for n in range(60)], None, {}, None, {}, {},
                                 False), "Canon_PIXMA": bi.Opties("A4", _a4, None, {}, None, {})}
d11 = PrintDialog({"title": "Adres"}, options_fn=_can.get)
d11.show()
app.processEvents()


def heading(window: PrintDialog) -> int:
    """Where the name of the document is in the window."""
    return window.doc.mapTo(window, window.doc.rect().topLeft()).y()


def paper_list(window: PrintDialog) -> tuple:
    """How many papers you see when the list opens, whether it scrolls, and the paper that is chosen."""
    window.paper.showPopup()
    until(lambda: False, 0.1)
    view = window.paper.view()
    seen = view.viewport().height() // max(1, view.sizeHintForRow(0))
    window.paper.hidePopup()
    return min(seen, window.paper.count()), view.verticalScrollBar().maximum() > 0, window.paper.currentText()


_before = heading(d11)
ready(d11)
_after = heading(d11)
_long = paper_list(d11)
d11.printer.setCurrentIndex(1)
ready(d11)
_short = paper_list(d11)
klopt(_long == (10, True, "30007 Address") and _short == (1, False, "A4"),
      f"B605: 60 papers: ten at a time, in a list that scrolls ({_long}, {_short})")
klopt(_before == _after, f"B605: the heading stays where it is when the rows are known ({_before}, {_after})")
d11.close()

# B614: what an app chose at its last print: a label was forgotten, and photo paper has another name at another printer.
_photo = "Foto 10 x 15 cm"
_can = {"HP_LaserJet": bi.Opties("w1", [("w1", "30252 Address"), ("w2", "30321 Large Address")], None, {}, None, {}),
        "Canon_PIXMA": bi.Opties("A4", [("A4", "A4"), ("Photo4x6", _photo)], None, {}, None, {})}


def starts_with(paper: str, printer: str) -> str:
    """The paper that the window starts with, for an app that asks for this one."""
    window = PrintDialog({"paper": paper, "printer": printer}, options_fn=_can.get)
    ready(window)
    return window.paper.currentData()


_starts = [starts_with(*x) for x in (("w2", "HP_LaserJet"), ("A4", "HP_LaserJet"), ("Photo4x6", "Canon_PIXMA"),
                                     ("4x6", "Canon_PIXMA"), ("100x150mm", "Canon_PIXMA"), ("w2", "Canon_PIXMA"))]
klopt(_starts == ["w2", "w1", "Photo4x6", "Photo4x6", "Photo4x6", "A4"],
      f"B614: the window starts with the paper of the last print, if the printer has it ({_starts})")
_can["HP_LaserJet"] = bi.Opties("A4", [("A4", "A4"), ("4x6", _photo)], None, {}, None, {})
d12 = PrintDialog({"printer": "Canon_PIXMA"}, options_fn=_can.get)
d12.show()
ready(d12)
d12.paper.setCurrentIndex(1)
d12.paper.activated.emit(1)
d12.printer.setCurrentIndex(d12.printer.findData("HP_LaserJet"))
ready(d12)
klopt(d12.choice().paper == "4x6", f"B614: photo paper that you chose stays when you take another printer "
      f"({d12.choice().paper})")
d12.close()

print("== 2b. BugOS's own apps (PDF reader, Text editor) print with the same window")
klopt(bp.page_list(bp.Choice(), 5) is None and bp.page_list(bp.Choice(pages="current"), 5, 3) == [3]
      and bp.page_list(bp.Choice(pages="ranges", ranges="4-9, 1, 2-3"), 5) == [0, 1, 2, 3, 4]
      and bp.page_list(bp.Choice(pages="ranges", ranges="2, 2"), 0) == [1]
      and bp.page_list(bp.Choice(pages="current"), 5, 99) == [4],
      "pages to draw (from 0): all, this page, ranges in order and once, cut off at the end")
import bugos_print_dialog as bpd  # noqa: E402
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QTextDocument  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402


class FakeDialog:
    """Stands in for the window: says yes with this choice (None: Cancel)."""
    answer: bp.Choice | None = None
    requests: ClassVar[list[dict]] = []

    def __init__(self, request, parent=None):
        FakeDialog.requests.append(request)

    def exec(self) -> bool:
        return FakeDialog.answer is not None

    def choice(self) -> bp.Choice:
        return FakeDialog.answer


def pdf_pages(path: Path) -> tuple[int, str]:
    d = QPdfDocument()
    d.load(str(path))
    return d.pageCount(), d.getAllText(0).text() if d.pageCount() else ""


text = QTextDocument()
text.setPlainText("\n".join(f"Line {i} " + "word " * (40 if i == 3 else 1) for i in range(1, 201)))
n = bpd.text_page_count(text)
klopt(3 <= n <= 6 and bpd.text_page_count(text, bp.Choice(orientation="landscape")) > n,
      f"text: how many pages on A4 ({n}); lying down it takes more")


def darkest_dot(path: Path) -> int:
    """The darkest dot on the first page of a PDF on white paper (0 = black, 255 = nothing on it)."""
    pdf = QPdfDocument()
    pdf.load(str(path))
    page = pdf.render(0, QSize(600, 848)).convertToFormat(QImage.Format.Format_ARGB32)
    paper = QImage(page.size(), QImage.Format.Format_Grayscale8)
    paper.fill(255)
    painter = QPainter(paper)
    painter.drawImage(0, 0, page)
    painter.end()
    return min(bytes(paper.constBits()))


# B434: text is black on paper, whatever the theme of the screen (it took the near white text of the dark theme).
_dots = {}
for _theme, _letters in (("light", "#1a1a1a"), ("dark", "#f2f2f2")):
    _colors = QPalette()
    _colors.setColor(QPalette.ColorRole.Text, QColor(_letters))
    app.setPalette(_colors)
    bpd.paint_text_document(text, bpd.pdf_printer(str(TMP / f"{_theme}.pdf"), bp.Choice()), [0])
    _dots[_theme] = darkest_dot(TMP / f"{_theme}.pdf")
app.setPalette(QPalette())
klopt(_dots["dark"] < 60 and _dots["light"] < 60, f"text on paper is black, in the dark theme too (darkest dot: {_dots})")

LP_BIN = TMP / "own_lp"
LP_BIN.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{TMP / 'own_lp.args'}'\n"
                  f"for last; do :; done\ncp \"$last\" '{TMP / 'own_lp.pdf'}'\nexit 0\n")
LP_BIN.chmod(0o755)
os.environ["BUGOS_LP"] = str(LP_BIN)


def draw(printer, pages) -> bool:
    return bpd.paint_text_document(text, printer, pages)


FakeDialog.answer = bp.Choice(printer="HP_LaserJet", copies=2, pages="ranges", ranges="2-3", two_sided=True,
                              extra={"ppd": {"two_sided": {"een": "None", "twee": "DuplexNoTumble"}}})
what, detail = bpd.print_document(None, {"title": "Notes.txt", "page_count": n}, draw, FakeDialog)
args = (TMP / "own_lp.args").read_text().split("\n")
pages, first = pdf_pages(TMP / "own_lp.pdf")
klopt(what == "printed" and detail == "HP_LaserJet" and args[:4] == ["-d", "HP_LaserJet", "-n", "2"]
      and "Duplex=DuplexNoTumble" in args and "Notes.txt" in args and pages == 2 and "Line 1 " not in first
      and not list(TMP.glob("bugos-print-*.pdf")),
      f"print: pages 2-3 as a PDF to lp (2 copies, two sides); the temporary file is gone ({what}, {pages})")

# B506: on a label the page is as big as the label, up to where the printer can print, and the text keeps no 2 cm
# free on both sides of 28 mm (that put one letter on a line).
note = QTextDocument()
note.setPlainText("Jan de Vries\nDorpsstraat 12\n1234 AB Utrecht")
_labels = {}
for _way in ("portrait", "landscape"):
    FakeDialog.answer = bp.Choice(printer="Label", paper="w79h252", sheet=ADDRESS, orientation=_way)
    bpd.print_document(None, {"title": "Label"}, lambda p, pages: bpd.paint_text_document(note, p, pages), FakeDialog)
    doc = QPdfDocument()
    doc.load(str(TMP / "own_lp.pdf"))
    _white = bpd.page_layout(FakeDialog.answer).margins()
    _labels[_way] = ("media=w79h252" in (TMP / "own_lp.args").read_text().split("\n"), doc.pageCount(),
                     doc.pagePointSize(0).toSize().toTuple(),
                     tuple(round(x, 1) for x in (_white.left(), _white.top(), _white.right(), _white.bottom())))
klopt(_labels == {"portrait": (True, 1, (79, 252), (1.5, 5.8, 1.0, 1.5)),
                  "landscape": (True, 1, (252, 79), (5.8, 1.5, 5.8, 1.5))},
      f"B506: the PDF for a label printer has the size of the label, and an address fits on one ({_labels})")
_free = [bpd.text_document_for(note, bpd.pdf_printer("/dev/null", bp.Choice(paper=k))).rootFrame()
         .frameFormat().margin() for k in ("A4", "A6", "4x6")]
klopt([round(x / 96 * 25.4) for x in _free] == [20] * 3, f"text on ordinary paper keeps its margins of 2 cm ({_free})")

FakeDialog.answer = bp.Choice(result="pdf", pdf_path=str(HOME / "Documents/Notes.pdf"), orientation="landscape",
                              pages="current")
what, detail = bpd.print_document(None, {"title": "Notes.txt", "page_count": n, "current_page": 0}, draw,
                                  FakeDialog)
doc = QPdfDocument()
doc.load(detail)
klopt(what == "saved" and detail.endswith("Documents/Notes.pdf") and doc.pageCount() == 1
      and doc.pagePointSize(0).width() > doc.pagePointSize(0).height()
      and not (HOME / "Documents/Notes.pdf.part").exists(),
      "save as PDF: this page, lying down, where you chose")
FakeDialog.answer = bp.Choice(result="pdf", pdf_path=str(LONG / ("m" * 251 + ".pdf")))
what, detail = bpd.print_document(None, {"title": "x"}, draw, FakeDialog)
klopt(what == "saved" and Path(detail).is_file() and len(list(LONG.iterdir())) == 2,
      f"B391: save as PDF: a name of 255 bytes works too ({what})")
FakeDialog.answer = bp.Choice(result="pdf", pdf_path=str(TMP / "no/such/folder/x.pdf"))
what, detail = bpd.print_document(None, {"title": "x"}, draw, FakeDialog)
klopt(what == "failed" and "Opslaan als PDF lukte niet" in detail, "save in a place that does not exist: said plainly")


def print_on_a_full_disk(choice: bp.Choice) -> tuple[str, str]:
    """print_document while no file can become larger than 3000 bytes: the same write error as a full disk gives, and
    Qt keeps it to itself (QPainter.end() says True)."""
    FakeDialog.answer = choice
    limits, handler = resource.getrlimit(resource.RLIMIT_FSIZE), signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (3000, limits[1]))
    try:
        return bpd.print_document(None, {"title": "x"}, draw, FakeDialog)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)
        signal.signal(signal.SIGXFSZ, handler)


# B515: the PDF that was cut off took the place of the old one, and the app said "Saved as".
_old = HOME / "Documents/Notes.pdf"
_before = _old.read_bytes()
what, detail = print_on_a_full_disk(bp.Choice(result="pdf", pdf_path=str(_old)))
klopt(what == "failed" and _old.read_bytes() == _before and not list(_old.parent.glob("*.part")),
      f"B515: save as PDF on a full disk: it says so, and the old file is still there ({what}, {len(_before)} bytes "
      f"before, {len(_old.read_bytes())} now)")
(TMP / "own_lp.args").unlink()
what, detail = print_on_a_full_disk(bp.Choice(printer="HP_LaserJet"))
klopt(what == "failed" and not (TMP / "own_lp.args").exists() and not list(TMP.glob("bugos-print-*.pdf")),
      f"B515: print with no room for the temporary file: no cut off document to the printer ({what})")
FakeDialog.answer = bp.Choice(printer="HP_LaserJet")
os.environ["BUGOS_LP"] = "/bin/false"
what, detail = bpd.print_document(None, {"title": "x"}, draw, FakeDialog)
klopt(what == "failed" and "Staat de printer aan" in detail and not list(TMP.glob("bugos-print-*.pdf")),
      "lp refuses: 'Is the printer on?', nothing left behind")
os.environ["BUGOS_LP"] = str(LP_BIN)
FakeDialog.answer = None
klopt(bpd.print_document(None, {}, draw, FakeDialog)[0] == "cancelled", "Cancel: nothing happens")
(HOME / ".config/bugos/print-kde").touch()
klopt(bpd.print_document(None, {}, draw, FakeDialog)[0] == "kde", "~/.config/bugos/print-kde: the app shows Qt's own")
(HOME / ".config/bugos/print-kde").unlink()
_apps = [p.name for p in sorted((ROOT / "system_files/usr/bin").iterdir())
         if p.is_file() and "QPrinter" in p.read_text(encoding="utf-8", errors="ignore")]
klopt(_apps == ["bugos-fotos", "bugos-pdf", "bugos-teksteditor"]
      and all((ROOT / "system_files/usr/bin" / a).read_text().count("bugos_print_dialog.print_document(") == 1 for a in _apps),
      f"every own app that prints uses it: {_apps}")

# B631: Save as PDF over a shortcut put the PDF in the place of the shortcut, and the file that it points to stayed as it was.
_docs631, _real631, _new631 = TMP / "docs", TMP / "shared/Report.pdf", TMP / "new report.pdf"
_link631 = _docs631 / "Report.pdf"
_docs631.mkdir()
_real631.parent.mkdir()
_link631.symlink_to(_real631)
draw(bpd.pdf_printer(str(_new631), bp.Choice()), None)


def _save631(way: str) -> bool:
    """Save over the shortcut, in one of the three ways that Print has."""
    if way == "own app":
        FakeDialog.answer = bp.Choice(result="pdf", pdf_path=str(_link631))
        return bpd.print_document(None, {"title": "x"}, draw, FakeDialog) == ("saved", str(_link631))
    if way == "some pages":
        return subprocess.run(bp.save_pages_command(bp.Choice(ranges="2-3", pdf_path=str(_link631)), str(_new631)),
                              check=False).returncode == 0
    with open(_new631, "rb") as f:
        return bp.save_pdf(f.fileno(), str(_link631))


def _after631(way: str) -> tuple:
    """Saved?, still a shortcut?, pages in the file it points to, its rights, and everything in the two folders."""
    return (_save631(way), _link631.is_symlink(), pdf_pages(_real631)[0], oct(_real631.stat().st_mode & 0o777) if _real631.exists() else "",
            sorted(p.name for p in [*_docs631.iterdir(), *_real631.parent.iterdir()]))


_over631, _gone631 = {}, {}
for _way in ("own app", "some pages", "whole document"):
    _link631.unlink()
    _link631.symlink_to(_real631)
    _real631.write_bytes(b"old")
    _real631.chmod(0o640)
    _over631[_way] = _after631(_way)
    _link631.unlink()
    _link631.symlink_to(_real631)
    _real631.unlink(missing_ok=True)      # the shortcut points to nothing now: the file comes there
    _gone631[_way] = _after631(_way)
_two631 = ["Report.pdf", "Report.pdf"]
_mask631 = os.umask(0o022)
os.umask(_mask631)
klopt(_over631 == {w: (True, True, k, "0o640", _two631) for w, k in (("own app", n), ("some pages", 2), ("whole document", n))},
      f"B631: Save as PDF over a shortcut: the file that it points to is the new one, with the rights it had ({_over631})")
klopt(_gone631 == {w: (True, True, k, oct(0o666 & ~_mask631), _two631) for w, k in (("own app", n), ("some pages", 2), ("whole document", n))},
      f"B631: ... and when that file is gone it comes there, with the rights of every new file ({_gone631})")

print("== 3. bugos-print (one line of JSON in, one out)")
fake_choice = TMP / "fake_print.py"
fake_choice.write_text(f"""
import json, os, sys
req = json.loads(sys.stdin.readline())
open({str(TMP / 'print.log')!r}, "a").write(json.dumps(req) + "\\n")
mode, _, ranges = open({str(TMP / 'mode')!r}).read().strip().partition(" ")      # "print", "print 2-3", "pdf"...
pages = "ranges" if ranges else "all"
if mode == "print":
    print(json.dumps({{"result": "print", "printer": "HP_LaserJet", "copies": 2, "pages": pages, "ranges": ranges,
                      "orientation": "portrait", "two_sided": False, "color": True, "paper": "A4", "pdf_path": "",
                      "extra": {{"ppd": {{}}}}}}))
elif mode == "pdf":
    print(json.dumps({{"result": "pdf", "pdf_path": {str(HOME / 'Documents/saved.pdf')!r}, "paper": "A4",
                      "pages": pages, "ranges": ranges}}))
elif mode == "cancel":
    print(json.dumps({{"result": "cancel"}}))
else:
    sys.exit(3)
""", encoding="utf-8")

GI_PY = os.environ.get("BUGOS_GI_PYTHON", sys.executable)
has_gi = subprocess.run([GI_PY, "-c", "import gi; gi.require_version('Gio','2.0'); from gi.repository import Gio"],
                        capture_output=True, check=False).returncode == 0
if not (has_gi and shutil.which("dbus-daemon")):
    print("SKIPPED: no python3-gi or dbus-daemon (see the top of this file)")
else:
    print("== 4. bugos-portal: Print over D-Bus")
    FAKE_KDE = TMP / "fake_kde.py"
    FAKE_KDE.write_text("""
import os
import gi; gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
XML = '''<node><interface name="org.freedesktop.impl.portal.Print">
<method name="PreparePrint"><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="u" direction="out"/><arg type="a{sv}" direction="out"/></method>
<method name="Print"><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="h" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="u" direction="out"/><arg type="a{sv}" direction="out"/></method></interface></node>'''
conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
def m(c, s, p, i, name, params, inv):
    if name == "PreparePrint":
        inv.return_value(GLib.Variant("(ua{sv})", (0, {"token": GLib.Variant("u", 7), "kde": GLib.Variant("b", True)})))
    else:
        fds = inv.get_message().get_unix_fd_list()
        fd = fds.get(params.unpack()[4])
        data = os.read(fd, 100)
        open(os.environ["KDE_LOG"], "a").write(params.unpack()[3] + ":" + data.decode() + ":" + str(params.unpack()[5].get("token")) + "\\n")
        inv.return_value(GLib.Variant("(ua{sv})", (0, {})))
conn.register_object("/org/freedesktop/portal/desktop", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], m, None, None)
Gio.bus_own_name_on_connection(conn, "org.freedesktop.impl.portal.desktop.kde", 0, None, None)
GLib.MainLoop().run()
""", encoding="utf-8")
    CLIENT = TMP / "client.py"
    CLIENT.write_text("""
import json, os, sys
import gi; gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
what, title = sys.argv[1], sys.argv[2]
NAME, PATH, IFACE = "org.freedesktop.impl.portal.desktop.bugosprint", "/org/freedesktop/portal/desktop", "org.freedesktop.impl.portal.Print"
handle = "/org/freedesktop/portal/desktop/request/1_1/t" + str(os.getpid())
if what == "prepare":
    v = conn.call_sync(NAME, PATH, IFACE, "PreparePrint", GLib.Variant("(osssa{sv}a{sv}a{sv})", (handle, "org.app", "", title,
        {"n-copies": GLib.Variant("s", "2")}, {"MarginTop": GLib.Variant("d", 12.0)}, {})),
        GLib.VariantType("(ua{sv})"), 0, 60000, None)
    code, res = v.unpack()
    print(json.dumps({"code": code, "res": res}))
else:
    token = int(sys.argv[3])
    path = sys.argv[4]
    fd = os.open(path, os.O_RDONLY)
    fds = Gio.UnixFDList.new()
    idx = fds.append(fd)
    opts = {"token": GLib.Variant("u", token)} if token else {}
    app = os.environ.get("CLIENT_APP", "org.app")
    v, _ = conn.call_with_unix_fd_list_sync(NAME, PATH, IFACE, "Print", GLib.Variant("(osssha{sv})", (handle, app, "", title, idx, opts)),
        GLib.VariantType("(ua{sv})"), 0, 60000, fds, None)
    print(json.dumps({"code": v.unpack()[0]}))
""", encoding="utf-8")
    FAKE_LP = TMP / "fake_lp"
    FAKE_LP.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{TMP / 'lp.args'}'\n"
                       f"for last; do :; done\ncp \"$last\" '{TMP / 'lp.doc'}'\nexit 0\n")
    FAKE_LP.chmod(0o755)
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                           text=True)
    address = bus.stdout.readline().strip()
    env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": address, "BUGOS_PRINT_UI": f"{sys.executable} {fake_choice}",
           "BUGOS_LP": str(FAKE_LP), "KDE_LOG": str(TMP / "kde.log"), "PYTHONDONTWRITEBYTECODE": "1",
           "G_ENABLE_DIAGNOSTIC": "1"}
    service = subprocess.Popen([GI_PY, str(ROOT / "system_files/usr/libexec/bugos-portal")], env=env,
                               stderr=subprocess.PIPE, text=True)
    kde = subprocess.Popen([GI_PY, str(FAKE_KDE)], env=env)
    time.sleep(1.5)

    def client(*args: str, app: str = "org.app") -> dict:
        out = subprocess.run([GI_PY, str(CLIENT), *args], env={**env, "CLIENT_APP": app}, capture_output=True,
                             text=True, timeout=60, check=False)
        try:
            return json.loads(out.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"error": out.stderr[-300:]}

    doc = TMP / "doc.pdf"
    doc.write_bytes(b"%PDF-1.4 the document")
    (TMP / "mode").write_text("print")
    r = client("prepare", "Brief")
    res = r.get("res", {})
    token = res.get("token", 0)
    logged = json.loads((TMP / "print.log").read_text().splitlines()[-1])
    klopt(r.get("code") == 0 and token >= 0x40000000 and res.get("settings", {}).get("printer") == "HP_LaserJet"
          and res["settings"].get("n-copies") == "2" and res.get("page-setup", {}).get("MarginTop") == 12.0
          and logged.get("copies") == 2 and logged.get("title") == "Brief",
          f"PreparePrint: our window; the app gets settings, page setup (its margins) and our token ({r})")
    # Another app that guesses (or knows) the token gets no printout with the first app's settings: our window
    # comes up for it, and the token stays good for the app that made it.
    (TMP / "mode").write_text("cancel")
    windows = len((TMP / "print.log").read_text().splitlines())
    r = client("print", "Brief", str(token), str(doc), app="org.other")
    klopt(r.get("code") == 1 and not (TMP / "lp.args").exists()
          and len((TMP / "print.log").read_text().splitlines()) == windows + 1,
          f"Print with another app's token: our window, nothing printed ({r})")
    (TMP / "mode").write_text("print")
    r2 = client("prepare", "Brief")
    token2 = r2.get("res", {}).get("token", 0)
    klopt(token2 and token2 != token and token2 != token + 1 and token2 % 2 == 1,
          f"PreparePrint: tokens are random, not counted up ({token:#x}, {token2:#x})")
    r = client("print", "Brief", str(token), str(doc))
    args = (TMP / "lp.args").read_text().split("\n") if (TMP / "lp.args").exists() else []
    klopt(r.get("code") == 0 and args[:5] == ["-d", "HP_LaserJet", "-n", "2", "-o"]
          and (TMP / "lp.doc").read_bytes() == doc.read_bytes()
          and not list(TMP.glob("bugos-print-*.pdf")),
          f"Print with our token: no second window, lp gets the document; the temporary copy is gone ({r}, {args[:6]})")
    r = client("print", "Brief", str(token), str(doc))
    klopt(r.get("code") == 0 and "Brief:%PDF" in (TMP / "kde.log").read_text(),
          "Print with a token that was used already: KDE (it may know it), never a crash")
    (TMP / "mode").write_text("pdf")
    r = client("print", "Opslaan", "0", str(doc))
    klopt(r.get("code") == 0 and (HOME / "Documents/saved.pdf").read_bytes() == doc.read_bytes(),
          "Print without PreparePrint: our window first; Save as PDF writes the document")
    # B503: an app that hands over a finished document at once: the pages you chose in our window went nowhere.
    many, saved = TMP / "many.pdf", HOME / "Documents/saved.pdf"
    draw(bpd.pdf_printer(str(many), bp.Choice()), None)
    (TMP / "mode").write_text("print 2-3")
    r = client("print", "Rapport", "0", str(many))
    args = (TMP / "lp.args").read_text().split("\n")
    klopt(r.get("code") == 0 and "page-ranges=2-3" in args and (TMP / "lp.doc").read_bytes() == many.read_bytes(),
          f"B503: Print without PreparePrint, pages 2-3: only those come out of the printer ({r}, {args[4:-2]})")
    (TMP / "lp.args").unlink()
    r = client("print", "Rapport", str(client("prepare", "Rapport").get("res", {}).get("token", 0)), str(many))
    args = (TMP / "lp.args").read_text().split("\n")
    klopt(r.get("code") == 0 and not [a for a in args if a.startswith("page-ranges")],
          "B503: with PreparePrint the app already left the other pages out: not once more")
    (TMP / "mode").write_text("pdf 2-3")
    r = client("print", "Rapport", "0", str(many))
    whole = QPdfDocument()
    whole.load(str(many))
    klopt(r.get("code") == 0 and pdf_pages(saved) == (2, whole.getAllText(1).text()),
          f"B503: Save as PDF, pages 2-3 of {n}: the file has those two ({r}, {pdf_pages(saved)[0]} pages)")
    _before = saved.read_bytes()
    (TMP / "mode").write_text("pdf 8-9")
    r = client("print", "Rapport", "0", str(many))
    klopt(r.get("code") == 2 and saved.read_bytes() == _before and not list(saved.parent.glob("*.part"))
          and not list(TMP.glob("bugos-print-*.pdf")),
          f"B503: pages that the document does not have: the app hears that it failed, the old file stays ({r})")
    (TMP / "mode").write_text("cancel")
    r = client("prepare", "Weg")
    klopt(r.get("code") == 1, "Cancel: 1 back")
    (TMP / "mode").write_text("crash")
    r = client("prepare", "Vangnet")
    klopt(r.get("code") == 0 and r.get("res", {}).get("kde") is True and r["res"].get("token") == 7,
          "the window crashes: KDE's PreparePrint (its token)")
    (TMP / "mode").write_text("print")
    (TMP / "kde.log").unlink(missing_ok=True)
    r = client("print", "KDE-job", "7", str(doc))
    klopt(r.get("code") == 0 and "KDE-job:%PDF-1.4 the document:7" in (TMP / "kde.log").read_text(),
          "Print with KDE's token: to KDE, with the document")
    (HOME / ".config/bugos/print-kde").touch()
    r = client("prepare", "Altijd-KDE")
    klopt(r.get("res", {}).get("kde") is True, "~/.config/bugos/print-kde: KDE's print window")
    (HOME / ".config/bugos/print-kde").unlink()
    for proc in (service, kde, bus):
        proc.terminate()
        proc.wait(5)
    noise = [line for line in service.stderr if "deprecated" in line]
    klopt(not noise, f"bugos-portal: no warning in the journal about an old name of GLib (B390; {noise[:2]})")

print("== 5. in the image")
SF = ROOT / "system_files"
portal = (SF / "usr/share/xdg-desktop-portal/portals/bugosprint.portal").read_text()
service = (SF / "usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.bugosprint.service").read_text()
klopt("DBusName=org.freedesktop.impl.portal.desktop.bugosprint" in portal
      and "Interfaces=org.freedesktop.impl.portal.Print;" in portal and "Exec=/usr/libexec/bugos-portal" in service,
      "bugosprint.portal: only Print, served by bugos-portal")
klopt(".register_object(" not in (SF / "usr/libexec/bugos-portal").read_text(),
      "bugos-portal: GLib 2.88 writes a warning for this old name (B390)")
conf = (SF / "etc/xdg-desktop-portal/kde-portals.conf").read_text()
klopt("org.freedesktop.impl.portal.Print=bugosprint;kde;" in conf.splitlines(), "kde-portals.conf: Print first bugosprint, then kde")
klopt(os.access(SF / "usr/bin/bugos-print", os.X_OK)
      and "NoDisplay=true" in (SF / "usr/share/applications/bugos-print.desktop").read_text(),
      "bugos-print is executable and not in the start menu")
klopt("tools/test_print.py" in (ROOT / ".github/workflows/build.yml").read_text(), "CI runs this test")

print(f"\n{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
