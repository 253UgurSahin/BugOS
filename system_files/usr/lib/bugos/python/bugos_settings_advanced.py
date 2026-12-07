"""BugOS Settings: the Advanced page (Updates and system > Advanced).

This page takes the place of the KDE System Settings app. It lists every KDE settings module on the computer in plain
groups, with a search field. A module that BugOS already has a page for says so and opens that BugOS page; every other
module opens on its own (kcmshell6), so you never land in the big KDE app. The modules themselves come from
bugos_kde_modules.
"""

from __future__ import annotations

import bugos_config as bi
from bugos_kde_modules import (
    CHANGES_LOOK,
    GROUP_KEYS,
    KdeModule,
    group_icon,
    group_name,
    installed_modules,
    open_module,
    sample_modules,
)
from bugos_settings_onderdelen import Blad, op_achtergrond
from bugos_ui import TAAL, Groep, Rij, Zoekveld, sectie, t, zoeksleutel
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QVBoxLayout, QWidget


class AdvancedPage(Blad):
    sleutel, icoon = "geavanceerd", "code"
    titel_nl, titel_en = "Geavanceerd", "Advanced"
    uitleg_nl = ("Alle instellingen van KDE, het onderdeel waar BugOS op draait. Wat BugOS zelf al heeft, opent in "
                 "BugOS; de rest opent los. Hier hoef je normaal niet te zijn.")
    uitleg_en = ("All settings of KDE, the part BugOS runs on. What BugOS already has opens in BugOS; the rest opens "
                 "on its own. You normally never need to be here.")
    zoekwoorden = ("geavanceerd geavanceerde instellingen alle instellingen kde systeeminstellingen systemsettings "
                   "voor gevorderden lettertypen lettertype pictogrammen cursor muisaanwijzer vensterregels effecten "
                   "bureaubladeffecten sneltoetsen proxy spellingcontrole bestandskoppelingen achtergronddiensten "
                   "tekentablet virtuele bureaubladen schermranden "
                   "advanced advanced settings all settings kde system settings fonts icons cursor window rules "
                   "desktop effects shortcuts proxy spell check file associations background services tablet "
                   "virtual desktops screen edges")
    kde = ""

    def bouw(self) -> None:
        self.modules: list[KdeModule] = []
        self.rows: list[tuple[Rij, str, str]] = []   # (row, group, the text you can find it by)
        self.groups: dict[str, tuple[QWidget, Groep]] = {}
        self.search = Zoekveld(t("Zoek in de geavanceerde instellingen", "Search the advanced settings"))
        self.search.setAccessibleName(t("Zoek in de geavanceerde instellingen", "Search the advanced settings"))
        self.search.textChanged.connect(self.filter)
        self.lay.addWidget(self.search)
        self.box = QWidget()
        self.box_lay = QVBoxLayout(self.box)
        self.box_lay.setContentsMargins(0, 0, 0, 0)
        self.box_lay.setSpacing(14)
        self.lay.addWidget(self.box)
        self.nothing = Groep()
        self.nothing.voeg(Rij("kruis", t("Niks gevonden", "Nothing found"),
                            t("Probeer een ander woord.", "Try another word.")))
        self.nothing.hide()
        self.lay.addWidget(self.nothing)
        self.waiting = Groep()
        self.waiting.voeg(Rij("klok", t("Even kijken welke instellingen er zijn...", "Looking up the settings...")))
        self.box_lay.addWidget(self.waiting)

    def ververs(self) -> None:
        if self.modules:
            return   # the modules do not change while Settings is open
        if bi.VOORBEELD:
            self.show_modules(sample_modules(TAAL))
            return
        platform = QGuiApplication.platformName()
        op_achtergrond(self, lambda: installed_modules(TAAL, platform), self.show_modules)

    def show_modules(self, modules) -> None:
        if modules is None:
            modules = []
        self.modules = list(modules)
        self.rows = []
        self.groups = {}
        while self.box_lay.count():
            w = self.box_lay.takeAt(0).widget()
            if w is not None:
                w.hide()   # at once: deleteLater only happens in the next round of the event loop
                w.deleteLater()
        if not self.modules:
            g = Groep()
            g.voeg(Rij("info", t("Geen KDE-instellingen gevonden", "No KDE settings found"),
                       t("Alles wat je nodig hebt, staat op de andere pagina's van Instellingen.",
                         "Everything you need is on the other pages of Settings.")))
            self.box_lay.addWidget(g)
            return
        for key in GROUP_KEYS:
            members = [m for m in self.modules if m.group == key]
            if not members:
                continue
            block = QWidget()
            block_lay = QVBoxLayout(block)
            block_lay.setContentsMargins(0, 0, 0, 0)
            block_lay.setSpacing(8)
            block_lay.addWidget(sectie(group_name(key), wrap=True))
            g = Groep()
            g.lay.setContentsMargins(4, 4, 4, 4)
            block_lay.addWidget(g)
            for m in members:
                row = self.make_row(m)
                g.voeg(row)
                self.rows.append((row, key, zoeksleutel(f"{m.name} {m.comment} {m.keywords} {m.id} "
                                                         f"{group_name(key)}")))
            self.groups[key] = (block, g)
            self.box_lay.addWidget(block)
        self.filter(self.search.text())

    def make_row(self, m: KdeModule) -> Rij:
        icon = QIcon.fromTheme(m.icon) if m.icon else QIcon()
        detail = m.comment
        if m.page:
            page_widget = self.venster.paginas.get(m.page) if hasattr(self.venster, "paginas") else None
            name = page_widget.naam() if isinstance(page_widget, Blad) else m.page
            # Only the line below the name says so: an 'In BugOS' chip next to a long name ("Beeldscherminstellingen")
            # made the page scroll sideways when Settings has half the screen.
            detail = t(f"Staat ook in BugOS: {name}", f"Also in BugOS: {name}")
        elif m.id in CHANGES_LOOK:
            if detail and detail[-1] not in ".!?":
                detail += "."
            detail = (detail + " " if detail else "") + t("Let op: dit verandert de stijl van BugOS.",
                                                          "Note: this changes the BugOS style.")
        row = Rij(icon if not icon.isNull() else group_icon(m.group), m.name, detail, None, klikbaar=True,
                  pijl=True)
        row.setProperty("kde_module", m.id)
        row.setAccessibleName(m.name)
        row.geklikt.connect(lambda m=m: self.open_row(m))
        return row

    def open_row(self, m: KdeModule) -> None:
        if m.page and m.page in getattr(self.venster, "paginas", {}):
            self.venster.ga_naar(m.page)
            return
        if bi.VOORBEELD:
            self.melding.toon(t(f"{m.name} opent nu los, in een eigen venster.",
                                f"{m.name} now opens on its own, in a window of its own."), "goed")
            return
        if not open_module(m.id):
            self.melding.toon(t(f"{m.name} kon niet openen.", f"{m.name} could not open."), "fout")

    def filter(self, text: str) -> None:
        words = zoeksleutel(text).split()
        visible: dict[str, int] = {}
        for row, key, haystack in self.rows:
            match = all(w in haystack for w in words)
            row.setVisible(match)
            visible[key] = visible.get(key, 0) + (1 if match else 0)
        for key, (block, g) in self.groups.items():
            block.setVisible(visible.get(key, 0) > 0)
            g.lijnen_bijwerken()
        self.nothing.setVisible(bool(self.rows) and not any(visible.values()))

    def visible_names(self) -> list[str]:
        """The names of the rows you can see now (for the tests)."""
        return [row.titel.text() for row, _key, _text in self.rows if not row.isHidden()]
