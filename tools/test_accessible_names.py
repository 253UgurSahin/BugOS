#!/usr/bin/env python3
"""Accessible names: every control a screen reader (Orca) or a keyboard user can reach has a name.

Every BugOS app (and the question, print and file chooser windows) is started offscreen, like
tools/test_design_rules.py does, and every page of Settings is built and opened, and its questions with more than one
password field. Then every interactive widget that can be seen is checked:

- buttons (also icon-only and round ones), switches, check boxes, sliders, combo boxes, text fields, lists and
  custom clickable tiles or rows (anything that takes keyboard focus) have an accessible name: what Orca reads.
  Qt gives a button with text its text as the name; an icon-only button, a slider or a tile needs setAccessibleName;
- of a drop-down list Qt on Linux tells only the value: what it is for comes from the one label that belongs to it (B689);
- a button on the right of a row says of which row it is, in its name or its description: a list of apps has a button
  "More" in every row, and hearing "More" eleven times does not help (B410);
- a custom widget that takes keyboard focus has a role a screen reader understands (not a bare 'client' pane);
- a card or a row of our own that shows the hand of a link (you can click it) is reached with Tab too (B570), and so is
  a list where you choose something (B664);
- the main window has a visible keyboard focus style: bugos_ui's focus ring is installed (focus_ring_aan), and every
  place you reach with Tab really looks different with the keyboard on it, in light, in dark and in a contrast theme
  (B400: a chosen card, a switch that is on, the sidebar and more looked the same). A page is no such place. A list shows
  it on the row that you are on, and not with a frame around the list (B710).
  Videos is looked at with a film open too, and every place in its player must have been looked at (B643), with its
  playlist, opened with the keyboard (B664).

And, statically, the QML of the BugOS shell and its menus: an item that is clicked through a MouseArea (a button
made by hand) says what it is (Accessible.name and Accessible.role on the MouseArea or the item around it), so the
taskbar, the start menu, notifications and the lock screen are not a row of silent buttons.

Nothing on your computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_accessible_names.py
"""

from __future__ import annotations

import collections
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import muziek_maker
from pdf_maker import maak_pdf
from screen_reader import list_labels

ROOT = Path(__file__).resolve().parent.parent
SYS = ROOT / "system_files"
PY = SYS / "usr" / "lib" / "bugos" / "python"
BIN = SYS / "usr" / "bin"
LIBEXEC = SYS / "usr" / "libexec"

# (name, program, arguments). The same apps as tools/test_design_rules.py.
APPS = [
    ("settings", "bugos-settings", []), ("store", "bugos-store", []), ("files", "bugos-files", []),
    ("task-manager", "bugos-task-manager", []), ("task-manager-simple", "bugos-task-manager", ["--prestaties"]),
    ("text-editor", "bugos-teksteditor", []),
    ("photos", "bugos-fotos", []), ("music", "bugos-muziek", []), ("videos", "bugos-videos", []),
    ("pdf", "bugos-pdf", []), ("archives", "bugos-uitpakken", []), ("terminal", "bugos-terminal", []),
    ("calculator", "bugos-rekenmachine", []), ("characters", "bugos-tekens", []), ("backup", "bugos-backup", []),
    ("cloud-backup", "bugos-cloud-backup", []), ("disks", "bugos-disks", []), ("welcome", "bugos-welcome", []),
    ("switch", "bugos-switch", []), ("quarantine", "bugos-quarantaine", []), ("windows", "bugos-windows", []),
    ("quarantine-app", "bugos-quarantaine", ["--venster", "true"]), ("password", "password", []),
    ("android", "bugos-android", []), ("print", "bugos-print", ["--preview"]),
    ("app-stopped", "bugos-app-stopped", ["--preview"]),
    ("network-sign-in", "bugos-network-sign-in", ["--preview"]),
    ("question", "libexec:bugos-vraag", ["vraag", "Do you want to install this program? It comes from the internet."]),
    ("file-chooser", "kiezer", []), ("open-with", "open-with", []),
    # With something open: only then these have their lists and panels (B712). ~: the home folder, see draai_kind.
    ("files-list", "bugos-files", ["~/Documents"]), ("files-columns", "bugos-files", ["~/Documents"]),
    ("text-editor-file", "bugos-teksteditor", ["~/Documents/Trip/plan.md"]),
    ("photos-file", "bugos-fotos", ["~/Pictures/photo 1.png"]), ("pdf-file", "bugos-pdf", ["~/Documents/form.pdf"]),
    ("archives-file", "bugos-uitpakken", ["~/Documents/holiday.zip"]), ("backup-one-file", "backup-one-file", []),
]

# The QML files of the shell, its menus and the screens around a session.
QML_DIRS = [SYS / "usr/share/bugos/shell", SYS / "usr/share/bugos/logout",
            SYS / "usr/share/plasma/plasmoids", SYS / "usr/share/plasma/shells/org.bugos.schil",
            SYS / "usr/share/kwin/tabbox/bugos", SYS / "usr/share/kwin/effects/bugos_overview",
            SYS / "usr/share/kwin/effects/bugos_snapassist",
            SYS / "usr/share/sddm/themes/bugos"]

# Focusable widgets drawn by hand whose generic role is right, with the reason. Anything else that takes focus says
# what it is through a standard Qt class (a button, a list, a slider), which gives it a proper role.
ROLE_EXCEPTIONS = {
    "Veld": "the terminal's character grid: a text area Orca reads through its name, like Konsole",
}
# What you can click and do not reach with Tab, with the reason.
MOUSE_EXCEPTIONS = {
    "Minikaart": "the small map next to a text: a second scroll bar, and the keys that move the cursor move it too",
    "SchakelRij": "a click on the row is the same as one on its switch, which Tab reaches",
}

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


# ============================================================================== in a child process: one app ===

def interactive(w) -> bool:
    """Is this a control someone operates (and so needs a name)?"""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QComboBox,
                                   QHeaderView, QLineEdit, QScrollBar, QTabBar)
    if isinstance(w, QTabBar) and w.count() == 0:
        return False   # no tabs yet: nothing to operate (Qt names a tab bar after its current tab)
    if isinstance(w, (QScrollBar, QHeaderView)):
        return False   # Qt names scroll bars itself; a header is part of its list (Orca reads it with the columns)
    if isinstance(w, (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QTabBar,
                      QAbstractItemView)):
        return True
    # A widget made in BugOS (a tile, a clickable row, a stat card) that Tab reaches is a control too.
    return bool(w.focusPolicy() & Qt.FocusPolicy.TabFocus) and type(w).__module__ != "PySide6.QtWidgets" \
        and not w.inherits("QAbstractScrollArea") and not w.inherits("QTextEdit") \
        and not w.inherits("QPlainTextEdit")


def beschrijf(w) -> str:
    """Where a widget is: its class and object name, and its nearest named parents."""
    keten = []
    p = w.parentWidget()
    while p is not None and len(keten) < 3:
        if p.objectName() or type(p).__module__ != "PySide6.QtWidgets":
            keten.append(f"{type(p).__name__}{'#' + p.objectName() if p.objectName() else ''}")
        p = p.parentWidget()
    tip = w.toolTip()
    return (f"{type(w).__name__}{'#' + w.objectName() if w.objectName() else ''}"
            f"{' tip=' + repr(tip[:30]) if tip else ''} in {' < '.join(keten) or '?'}")


def mouse_only(w) -> bool:
    """Is this a card or a row of our own that you can click (it shows the hand), or a list where you choose something, but
    that Tab does not reach? Buttons and sliders are not looked at here: the keys of the calculator and the zoom buttons
    have a key of their own."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QAbstractSlider, QHeaderView
    if isinstance(w, QAbstractItemView) and not isinstance(w, QHeaderView):
        return w.model() is not None and w.model().rowCount() > 0 and w.isEnabled() \
            and w.selectionMode() != QAbstractItemView.SelectionMode.NoSelection \
            and not w.focusPolicy() & Qt.FocusPolicy.TabFocus
    if type(w).__module__ == "PySide6.QtWidgets" or isinstance(w, (QAbstractButton, QAbstractSlider)) \
            or not w.testAttribute(Qt.WidgetAttribute.WA_SetCursor) \
            or w.cursor().shape() != Qt.CursorShape.PointingHandCursor:
        return False
    return not w.focusPolicy() & Qt.FocusPolicy.TabFocus


def zoek_gaten(top) -> tuple[list[str], list[str], int]:
    """(controls without a name or that do not say of which row they are, custom widgets with a generic role or without the
    keyboard, how many controls were checked)."""
    from PySide6.QtGui import QAccessible
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QWidget
    from bugos_shell import Rij
    from bugos_widgets import Schuif
    zonder, rol, geteld = [], [], 0
    for w in top.findChildren(QWidget):
        if not w.isVisibleTo(top) or w.window() is not top:
            continue
        if mouse_only(w) and type(w).__name__ not in MOUSE_EXCEPTIONS:
            rol.append("only with a mouse: " + beschrijf(w))
        if not interactive(w):
            continue
        geteld += 1
        iface = QAccessible.queryAccessibleInterface(w)
        naam = iface.text(QAccessible.Text.Name).strip() if iface is not None else ""
        if not naam:
            zonder.append(beschrijf(w))
        if isinstance(w, QComboBox) and (len(for_ := list_labels(w)) != 1 or not for_[0].strip()):
            zonder.append(f"{beschrijf(w)}: you hear {naam!r}, and what the list is for from {for_ or 'nothing'}")
        row = w.parentWidget()
        while row is not None and not isinstance(row, Rij):
            row = row.parentWidget()
        if row is not None and isinstance(w, QAbstractButton) and not isinstance(w, Schuif) \
                and row.titel.text() not in f"{naam}\n{iface.text(QAccessible.Text.Description)}":
            zonder.append(f"{naam!r} does not say that it is of {row.titel.text()!r}")
        eigen = type(w).__module__ != "PySide6.QtWidgets" and type(w).__name__ not in ROLE_EXCEPTIONS
        if iface is not None and eigen and not w.inherits("QAbstractScrollArea") and \
                iface.role() in (QAccessible.Role.Client, QAccessible.Role.NoRole, QAccessible.Role.Pane):
            rol.append(beschrijf(w))
    return zonder, rol, geteld


def _light(rgb: int) -> float:
    """How bright a pixel is (the relative luminance of WCAG)."""
    parts = [((rgb >> shift) & 255) / 255 for shift in (16, 8, 0)]
    r, g, b = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def clear_change(one, other) -> int:
    """How many pixels differ clearly between two pictures: a contrast of 3:1 or more, or quite another colour."""
    from PySide6.QtGui import QImage
    if one.size() != other.size():
        return one.width() * one.height()
    rgb = [x.convertToFormat(QImage.Format.Format_RGB32) for x in (one, other)]       # (kept: constBits() does not keep its picture)
    a, b = (memoryview(x.constBits()).cast("I") for x in rgb)
    pairs = collections.Counter(p for p in zip(a, b) if p[0] != p[1])
    count = 0
    for (x, y), n in pairs.items():
        dark, bright = sorted((_light(x), _light(y)))
        if (bright + 0.05) / (dark + 0.05) >= 3 or max(abs((x >> k & 255) - (y >> k & 255)) for k in (0, 8, 16)) >= 100:
            count += n
    return count


def blind_stops(top) -> tuple[list[tuple[str, str]], list]:
    """(what you reach with Tab and hardly changes with the keyboard on it: the kind and the name, what was looked at).
    A button, a switch or a card needs a ring of 2 px all around, and stays as large as it was; in a row of tabs or a slider
    one part shows it, in a list or a tree the row that you are on. A text field shows it with its cursor; an empty list has
    nothing to show."""
    import shiboken6
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QAbstractSlider, QApplication, QLineEdit,
                                   QPlainTextEdit, QScrollArea, QTabBar, QTextEdit, QTreeView, QWidget)

    def fault(w) -> tuple[str, str] | None:
        """What is wrong with how w shows that the keyboard is on it now; None when it is clear."""
        spot = QRect(w.mapTo(top, QPoint(0, 0)), w.size()).adjusted(-8, -8, 8, 8) & top.rect()
        with_focus, size = top.grab(spot).toImage(), w.size()
        w.clearFocus()
        QApplication.processEvents()
        without = top.grab(spot).toImage()
        change = clear_change(with_focus, without)
        whole = isinstance(w, (QAbstractScrollArea, QAbstractSlider, QTabBar)) or hasattr(w, "item_rect")
        what = f"{type(w).__name__}#{w.objectName()}"
        name = w.accessibleName() or getattr(w, "text", str)() or beschrijf(w)
        row, area = QRect(), w
        if isinstance(w, QAbstractItemView):
            row, area = w.visualRect(w.currentIndex()), w.viewport()
            if isinstance(w, QTreeView):
                row = QRect(0, row.top(), area.width(), row.height())
        elif hasattr(w, "item_rect"):       # (a list that a widget paints itself: bugos_accessible)
            row = w.item_rect(w.current_item())
        if not row.isEmpty() and w.size() == size:
            row = (row & area.rect()).translated(area.mapTo(top, QPoint(0, 0)) - spot.topLeft())
            on_it = clear_change(with_focus.copy(row), without.copy(row))
            if on_it < row.width() + row.height() or change - on_it > 60:
                return f"{what}: not on the row that you are on ({on_it} there, {change - on_it} elsewhere)", name
        if w.size() != size:
            return what + " changes size", name
        if change < (60 if whole else 1.3 * 2 * (w.width() + w.height())):
            return what, name
        return None

    blind, looked = [], []
    if top.focusPolicy() & Qt.FocusPolicy.TabFocus:     # B704: the window itself, and nothing can show that
        blind.append(("the window itself", type(top).__name__))
    top.activateWindow()
    QApplication.processEvents()
    for w in top.findChildren(QWidget):
        if not shiboken6.isValid(w) or w.window() is not top or not w.focusPolicy() & Qt.FocusPolicy.TabFocus \
                or w.focusProxy() is not None or not w.isEnabled() or not w.isVisible() \
                or isinstance(w, (QLineEdit, QPlainTextEdit, QTextEdit)) or type(w).__name__ in ROLE_EXCEPTIONS \
                or isinstance(w, QAbstractItemView) and (w.model() is None or not w.model().rowCount()) \
                or isinstance(w, QTabBar) and not w.count():
            continue
        around = w.parentWidget()
        while around is not None and around is not top:
            if isinstance(around, QScrollArea) and around.widget() is not None and around.widget().isAncestorOf(w):
                around.ensureWidgetVisible(w)
            around = around.parentWidget()
        if w.visibleRegion().isEmpty():
            continue
        found = None
        for attempt in range(3):       # (up to three times: a number that changes between the two pictures is not a fault)
            if QApplication.focusWidget() is not None:
                QApplication.focusWidget().clearFocus()
            w.setFocus(Qt.FocusReason.ShortcutFocusReason)   # (counts as the keyboard, as Tab does)
            QApplication.processEvents()
            if QApplication.focusWidget() is not w:
                break
            if not attempt:
                looked.append(w)
            found = fault(w)
            if found is None:
                break
        if found is not None:
            blind.append(found)
    return blind, looked


def kind(naam: str, programma: str, args: list[str]) -> None:
    """Start one program offscreen, look at its windows (for Settings: every page) and print the gaps as JSON."""
    from PySide6.QtCore import QEventLoop, Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QWidget

    sys.path.insert(0, str(PY))
    sys.dont_write_bytecode = True
    import bugos_ui
    import bugos_apps
    bugos_apps.CATALOGUS = SYS / "usr/share/bugos/store.json"
    if naam == "photos-file":
        from PySide6.QtGui import QImage
        for n in (1, 2, 3):
            picture = QImage(640, 400, QImage.Format.Format_RGB32)
            picture.fill(0xFF4060 * n)
            picture.save(str(Path.home() / "Pictures" / f"photo {n}.png"))

    def wacht(ms: int) -> None:
        lus = QEventLoop()
        QTimer.singleShot(ms, lus.quit)
        lus.exec()

    def kijk(eigen: QWidget | None = None) -> None:
        app = QApplication.instance()
        wacht(700)
        vensters = [w for w in app.topLevelWidgets() if w.isVisible() and w.width() > 50 and w.height() > 50]
        w = eigen if isinstance(eigen, QWidget) else (vensters[0] if vensters else None)
        uit: dict = {"venster": w is not None, "zonder": [], "rol": [], "geteld": 0, "paginas": 0, "blind": {}, "stops": 0}
        if w is not None:
            uit["ring"] = bool(getattr(bugos_ui, "_RING_WACHT", None))

            def neem(gaten, waar: str = "") -> None:
                zonder, rol, geteld = gaten
                uit["zonder"] += [f"{waar}{x}" for x in zonder]
                uit["rol"] += [f"{waar}{x}" for x in rol]
                uit["geteld"] += geteld

            looked: set = set()

            def look(where: str) -> None:
                blind, now = blind_stops(w)
                looked.update(now)
                uit["stops"] += len(now)
                for what, name in blind:
                    uit["blind"].setdefault(what, []).append(f"{name!r} in {where}")

            pages: dict = {}     # name -> how to go there
            if naam in ("music", "videos"):
                w.wacht_op_zoeken()
            if naam == "quarantine-app":    # its two lists: a quarantine that you kept, and what the log shows
                w.welke.show()
                w.log_kaart.show()
            if naam == "music":     # B570: its lists, with something in them
                import bugos_music_lists as ml
                w.search_stations = lambda *_a, **_k: [ml.Station("Two FM", "http://127.0.0.1:1/2")]
                w.stations = [ml.Station("One FM", "http://127.0.0.1:1/1")]
                songs = list(w.bib.nummers)
                w.lists.save("Mine", songs, w._titles)
                w.wachtrij.speel(songs, 0)
                pages = {page: lambda page=page: (w.resize(1080, 700), w.toon(page)) for page in w.nav}
                pages["an album"] = lambda: w.open_album(0)
                pages["half a screen"] = lambda: w.resize(640, 700)     # B670: the sidebar has only its icons there
            if naam == "videos":    # B643: its player, with all its buttons (this film is empty, so there is a message too)
                def player() -> None:
                    w.queue = list(w.videos)
                    w.open_video(w.queue[0])
                    for _ in range(250):
                        if w.foutvlak.isVisible():
                            break
                        wacht(20)
                    w.k_hierna.setText("Next: Film 2")
                    w.k_hierna.show()
                    w.k_begin.show()
                    if w.paneel.isVisible():
                        w.toggle_panel()
                    w.activateWindow()
                    w.doek.setFocus()
                    QTest.keyClick(w.doek, Qt.Key.Key_P)
                    uit["playlist"] = w.p_lijst.count() if w.p_lijst.hasFocus() and w.p_lijst.currentRow() == 0 else 0
                    w.doek.schik()
                    w._toon_balken(blijf=True)

                pages = {"the player": player, "the overview": w.terug}
            if naam in ("task-manager", "task-manager-simple"):
                simple = ("programmas", "prestaties", "opstarten", "details")     # (the other pages switch the advanced view on)
                pages = {key: lambda key=key: w.ga_naar(key) for key in
                         (simple if naam == "task-manager-simple" else [key for key in w.paginas if key != "prestaties"])}
            if naam == "store":
                pages = {w.lijst.sleutel(row): lambda row=row: w.lijst.setCurrentRow(row) for row in range(w.lijst.count())}
            if naam == "text-editor-file":
                pages = {"the explorer": lambda: w.zet_map(Path.home() / "Documents" / "Trip"), "replace": lambda: w.zoek_open(True),
                         "commands": w.toon_opdrachten, "compare": lambda: (
                    w.palet.hide(), w.vergelijk(Path.home() / "Documents" / "Trip" / "plan old.md"))}
            if naam == "photos-file":
                pages = {"details": lambda: w.zet("info", True), "crop": w.start_crop, "side by side": lambda: (w.cancel_crop(), w.toggle_compare())}
            if naam == "pdf-file":
                pages = {"the contents": lambda: w.blad().toon_zijbalk_deel("inhoud"), "the pages": lambda: w.blad().toon_zijbalk_deel("paginas"),
                         "search": w.zoek_open, "filling in": w.start_bewerken, "typing on it": lambda: w.kies_gereedschap("text", aan=True)}
            for page, go in pages.items():
                go()
                wacht(150)
                neem(zoek_gaten(w), f"[{page}] ")
                uit["paginas"] += 1
            neem(zoek_gaten(w))
            ga_naar = getattr(w, "ga_naar", None)
            paginas = getattr(ga_naar, "__func__", None)
            paginas = paginas.__globals__.get("PAGINAS") if paginas is not None else None
            if naam == "settings" and paginas:
                for cls in paginas:
                    try:
                        ga_naar(cls.sleutel)
                    except Exception as e:  # noqa: BLE001
                        uit["zonder"].append(f"[{cls.sleutel}] could not open: {e}")
                        continue
                    wacht(150)
                    neem(zoek_gaten(w), f"[{cls.sleutel}] ")
                    uit["paginas"] += 1
                # B153: Orca said "password text" three times in a row, without which is which.
                import bugos_settings_account as sa
                for d in (sa.WachtwoordDialoog(w, huidig=True), sa.WachtwoordVoorDialoog(w, "Kid"), sa.PersoonDialoog(w)):
                    d.show()
                    wacht(50)
                    neem(zoek_gaten(d), f"[{d.windowTitle()}] ")
                    d.close()
            if naam == "text-editor":
                from bugos_teksteditor_dialogs import FontDialog
                d = FontDialog(w, "", "", 11, "Inter")
                d.show()
                wacht(50)
                neem(zoek_gaten(d), "[Font] ")
                d.close()
            for theme, how in (("light", {"donker": False}), ("dark", {"donker": True}),
                               ("contrast theme", {"donker": False, "contrast": "desert"})):
                bugos_ui.zet_thema(**how)
                wacht(50)
                look(theme)
                for page, go in pages.items():
                    go()
                    wacht(30)
                    look(f"{page}, {theme}")
                for cls in paginas if naam == "settings" and paginas else ():
                    ga_naar(cls.sleutel)
                    wacht(30)
                    look(f"{cls.sleutel}, {theme}")
            if naam == "videos":    # (a control that was never on the screen here can be blind too: show it in player())
                uit["missed"] = [beschrijf(x) for x in w.p_speler.findChildren(QWidget)
                                 if x.focusPolicy() & Qt.FocusPolicy.TabFocus and x not in looked]
        uit["zonder"] = sorted(set(uit["zonder"]))
        uit["rol"] = sorted(set(uit["rol"]))
        print("UITSLAG " + json.dumps(uit), flush=True)
        os._exit(0)

    QApplication.exec = lambda self: kijk()
    QDialog.exec = lambda self: (self.show(), kijk(self))[1]
    if programma == "kiezer":
        app = bugos_ui.maak_app("bugos-kiezer", "bugos-kiezer", ["bugos-kiezer"])  # noqa: F841 (kept alive)
        from bugos_kiezer import KiesVenster
        from bugos_kiezer_onderdelen import Filter, Keuze, Opdracht
        encoding = Keuze("encoding", "Encoding", [("utf8", "Unicode (UTF-8)"), ("l1", "Western Europe")], "utf8")
        KiesVenster(None, Opdracht("open", "Open a file", Path.home() / "Documents", keuzes=[encoding],
                                   filters=[Filter("Letters", ((0, "*.odt"),)), Filter("All files", ((0, "*"),))])).exec()
    elif programma == "password":
        app = bugos_ui.maak_app("bugos-password", "bugos-settings", ["bugos-password"])  # noqa: F841
        from bugos_wachtwoord import Account
        from bugos_wachtwoord_venster import WachtwoordVenster
        people = [Account(1000, "sam", "Sam", "", True), Account(1001, "kim", "Kim", "", False)]
        WachtwoordVenster("Change the clock", "Settings asks this.", people, 1000).exec()
    elif programma == "backup-one-file":
        app = bugos_ui.maak_app("bugos-backup", "bugos-backup", ["bugos-backup"])  # noqa: F841
        runpy.run_path(str(BIN / "bugos-backup"))["kies_in_backup"](None, Path.home() / "Documents")
    elif programma == "open-with":
        app = bugos_ui.maak_app("bugos-open-with", "bugos-files", ["bugos-open-with"])  # noqa: F841
        import bugos_open_with
        bugos_open_with.choose(None, str(Path.home() / "Documents" / "Letter.odt"))
    else:
        pad = LIBEXEC / programma[8:] if programma.startswith("libexec:") else BIN / programma
        sys.argv = [str(pad), *args]
        try:
            runpy.run_path(str(pad), run_name="__main__")
        except SystemExit:
            pass
    if QApplication.instance() is not None:
        kijk()
    print("UITSLAG " + json.dumps({"venster": False}), flush=True)
    os._exit(0)


def draai_kind(naam: str, programma: str, args: list[str]) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="bugos-a11y-"))
    thuis = tmp / "home"
    (thuis / ".config").mkdir(parents=True)
    for m in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        (thuis / m).mkdir()
    (thuis / "Documents" / "Letter.odt").write_bytes(b"")
    for film in ("Film.mp4", "Film 2.mp4"):
        (thuis / "Videos" / film).write_bytes(b"")
    trip = thuis / "Documents" / "Trip"
    (trip / "Day 1").mkdir(parents=True)
    for note in ("plan.md", "plan old.md", "Day 1/rain.txt"):
        (trip / note).write_text(f"# Trip\n\n{note}\n")
    with zipfile.ZipFile(thuis / "Documents" / "holiday.zip", "w") as z:
        for note in ("Day 1/one.txt", "Day 1/two.txt", "read me.txt"):
            z.writestr(note, "x")
    maak_pdf(thuis / "Documents" / "form.pdf", [["One"], ["Two"], ["Three"]], hoofdstukken=[("First", 0), ("Second", 1), ("Third", 2)], fields=[
        {"kind": "text", "name": "name", "label": "Your name", "rect": (72, 600, 300, 624)},
        {"kind": "check", "name": "agree", "label": "I agree", "rect": (72, 560, 90, 578), "on": "Yes"},
        {"kind": "choice", "name": "day", "label": "Day", "rect": (72, 520, 300, 544), "options": ["Monday", "Tuesday"], "combo": True},
        {"kind": "radio", "name": "size", "label": "Size", "options": [("Small", (72, 480, 90, 498)), ("Large", (120, 480, 138, 498))]},
        {"kind": "signature", "name": "sign", "label": "Signature", "rect": (72, 400, 300, 450)}])
    if naam in ("files-list", "files-columns"):
        (thuis / ".config" / "bugos").mkdir()
        (thuis / ".config" / "bugos" / "bestanden-weergave").write_text({"files-list": "details", "files-columns": "kolommen"}[naam])
    args = [a.replace("~", str(thuis)) for a in args]
    muziek_maker.wav(thuis / "Music" / "song.wav", 1, {"TIT2": "Song", "TPE1": "Band", "TALB": "Album"})
    if naam == "task-manager-simple":
        (thuis / ".config" / "bugos").mkdir()
        (thuis / ".config" / "bugos" / "task-manager.json").write_text(json.dumps({"advanced": False}))
    scherm = tmp / "screen.json"
    scherm.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": 1600, "height": 1000,
                                               "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    env.update({
        "HOME": str(thuis), "XDG_CONFIG_HOME": str(thuis / ".config"), "XDG_DATA_HOME": str(thuis / ".local/share"),
        "XDG_CACHE_HOME": str(thuis / ".cache"), "XDG_RUNTIME_DIR": str(tmp),
        "BUGOS_INSTELLINGEN_VOORBEELD": "1", "BUGOS_TAKEN_VOORBEELD": "1", "BUGOS_MEERDERE": "1",
        "BUGOS_THEMA": "licht", "BUGOS_LETTERS": str(SYS / "usr/share/fonts/bugos"),
        "BUGOS_ACHTERGRONDEN": str(SYS / "usr/share/wallpapers/bugos/contents"), "BUGOS_LSBLK": "",
        "BUGOS_GEINSTALLEERD": "org.mozilla.firefox", "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8",
        "BUGOS_STORE_CATALOG": str(SYS / "usr/share/bugos/store.json"),
        "QT_QPA_PLATFORM": f"offscreen:configfile={scherm}", "QT_AUDIO_BACKEND": "pulseaudio",
        "QT_ACCESSIBILITY": "1", "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1",
        "WAYLAND_DISPLAY": "wayland-none", "PYTHONDONTWRITEBYTECODE": "1",
    })
    try:
        p = subprocess.run([sys.executable, __file__, "--kind", naam, programma, json.dumps(args)], env=env,
                           capture_output=True, text=True, timeout=300, cwd=str(tmp))
        regel = next((r for r in p.stdout.splitlines() if r.startswith("UITSLAG ")), "")
        uit = json.loads(regel[8:]) if regel else {"venster": False, "fout": (p.stderr or "")[-400:]}
    except subprocess.TimeoutExpired:
        uit = {"venster": False, "fout": "no answer in 300 s"}
    subprocess.run(["rm", "-rf", str(tmp)], check=False)
    return uit


if len(sys.argv) > 1 and sys.argv[1] == "--kind":
    kind(sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))


# ====================================================================================== QML: static ===

def blokken(tekst: str):
    """Every '<Type> {' block in a QML file: (type, start, end, depth) with the text between the braces."""
    stapel: list[tuple[str, int]] = []
    uit = []
    i = 0
    n = len(tekst)
    while i < n:
        c = tekst[i]
        if c in "\"'`":   # a string: skip it whole (it can hold braces)
            j = i + 1
            while j < n and tekst[j] != c:
                j += 2 if tekst[j] == "\\" else 1
            i = j + 1
            continue
        if tekst.startswith("//", i):
            i = tekst.find("\n", i)
            i = n if i < 0 else i
            continue
        if c == "{":
            m = re.search(r"([A-Za-z_][\w.]*)\s*(?:on\s+\w+\s*)?$", tekst[max(0, i - 80):i].rstrip())
            stapel.append((m.group(1) if m else "", i))
        elif c == "}" and stapel:
            soort, begin = stapel.pop()
            uit.append((soort, begin, i, len(stapel)))
        i += 1
    return uit


def qml_gaten(pad: Path) -> list[str]:
    """MouseAreas that act as a button (onClicked) without an Accessible.name on them or the item around them. A
    click-catcher behind the content (close a menu, cancel) says so with Accessible.ignored: true."""
    tekst = pad.read_text(encoding="utf-8")
    alles = blokken(tekst)
    gaten = []
    for soort, begin, eind, diepte in alles:
        if soort != "MouseArea":
            continue
        binnen = tekst[begin:eind]
        # Only its own level: the text of nested blocks does not count for this MouseArea.
        eigen = binnen
        for s2, b2, e2, d2 in alles:
            if b2 > begin and e2 < eind and d2 == diepte + 1:
                eigen = eigen.replace(tekst[b2:e2 + 1], "")
        if not re.search(r"\bonClicked\s*:", eigen):
            continue
        if re.search(r"\benabled\s*:\s*false\b", eigen):
            continue
        knoppen = re.search(r"\bacceptedButtons\s*:\s*([^\n;]+)", eigen)
        if knoppen and "LeftButton" not in knoppen.group(1) and "AllButtons" not in knoppen.group(1):
            continue   # a right-click or middle-click menu on an item that is a control (and named) itself
        # The item around it: the nearest block that contains this one.
        ouder = max((x for x in alles if x[1] < begin and x[2] > eind), key=lambda x: x[1], default=None)
        rond = tekst[ouder[1]:ouder[2]] if ouder else ""
        if ouder:
            for s2, b2, e2, d2 in alles:
                if b2 > ouder[1] and e2 < ouder[2] and d2 == ouder[3] + 1:
                    rond = rond.replace(tekst[b2:e2 + 1], "")
        if "Accessible.name" in eigen or "Accessible.name" in rond or "Accessible.ignored: true" in eigen:
            continue
        regel = tekst.count("\n", 0, begin) + 1
        gaten.append(f"{pad.relative_to(SYS)}:{regel}")
    return gaten


def qml() -> None:
    bestanden = sorted(p for d in QML_DIRS if d.exists() for p in d.rglob("*.qml"))
    klopt(len(bestanden) > 10, f"QML: {len(bestanden)} files of the shell, menus and session screens found")
    gaten = [g for p in bestanden for g in qml_gaten(p)]
    klopt(not gaten, "QML: every MouseArea button has an Accessible.name (on it or on the item around it)" +
          (f": missing at {', '.join(gaten)}" if gaten else ""))


# ====================================================================================== the apps ===

def apps(alleen: list[str]) -> None:
    totaal = 0
    for naam, programma, args in APPS:
        if alleen and naam not in alleen:
            continue
        u = draai_kind(naam, programma, args)
        if not u.get("venster"):
            klopt(False, f"{naam}: opens a window offscreen {u.get('fout', '')}")
            continue
        totaal += u["geteld"]
        extra = f", {u['paginas']} pages" if u.get("paginas") else ""
        klopt(not u["zonder"], f"{naam}: every control has an accessible name, and says of which row it is ({u['geteld']} checked{extra})" +
              ("".join(f"\n        - {x}" for x in u["zonder"]) if u["zonder"] else ""))
        klopt(not u["rol"], f"{naam}: custom widgets have a role, and what you can click you can reach with Tab" +
              ("".join(f"\n        - {x}" for x in u["rol"]) if u["rol"] else ""))
        klopt(u.get("ring", False), f"{naam}: keyboard focus is visible (bugos_ui focus ring installed)")
        klopt(not u["blind"], f"{naam}: every place you reach with Tab shows that you are there ({u['stops']} looked at)" +
              "".join(f"\n        - {what}, {len(where)}x: {'; '.join(where[:3])}" for what, where in u["blind"].items()))
        if "missed" in u:
            klopt(not u["missed"] and u["playlist"] == 2, f"{naam}: and every control of its player was looked at, and P "
                  f"brings you to its playlist ({u['playlist']} videos)" + "".join(f"\n        - {x}" for x in u["missed"]))
    print(f"\n{totaal} controls checked in {len(APPS)} windows.")


if __name__ == "__main__":
    qml()
    if "--qml" not in sys.argv:
        apps([a for a in sys.argv[1:] if not a.startswith("-")])
    print(f"\n{fouten} failure(s).")
    sys.exit(1 if fouten else 0)
