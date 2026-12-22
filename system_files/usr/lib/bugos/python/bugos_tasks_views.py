"""BugOS Task Manager: the advanced views, like Windows 11 Task Manager.

- Processes: four small cards with the totals (as on the Overview), then everything that runs, grouped (Apps,
  Background processes, BugOS and system) under section headers, each program with its own processes under it and
  its state ('Part of BugOS', '3 processes') as a second line under its name, like the Overview;
  sortable columns Processor, Memory and Disk with a thin bar in their meter colour, a search box and a right-click
  menu: End task, End process tree, Open file location, Properties, Set priority, Go to details.
- App history: processor time and disk use per program, with bars relative to the busiest.
- Users: a card per person signed in, with the Overview's bars for what they use.
- Services: the systemd services of the computer and of your own session, with Start, Stop and Restart.

Every page uses the design kit of the Overview (bugos_tasks_kit): a section header with a count instead of a loose
grey sentence, the toolbar with one quiet button style, tables drawn like the Overview's rows.

Network and graphics card use per process are not shown: Linux does not keep those per process without extra tools,
and BugOS does not guess them. Disk use per process is only visible for your own processes (/proc/<pid>/io).

The same rules as the simple view: what is part of BugOS (or of the computer itself) or not yours cannot be ended
here, and every action that can lose work asks first. The window (bugos-task-manager) mixes AdvancedPages in.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import bugos_tasks as bt
from bugos_tasks_kit import (
    GROUP_HEADER_ROLE, DOT_ROLE, SUB_ROLE, ListToolbar, MetricRow, StatCard, TmCard, TmTable, tm_page,
    whole_percent,
)
from bugos_tasks_ui import (
    HEAT_ROLE, REGEL_ROL, SORTEER_ROL, TOTAAL, Plooi, app_icoon, meter_fraction, procent_tekst, rate_text, sort_value,
)
from bugos_shell import als_dialoog
from bugos_ui import K, Knop, Pagina, Segment, label, px, start, t, vraag_ja
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QGridLayout, QHBoxLayout, QMenu, QVBoxLayout, QWidget,
)

TAAK_ROLE = int(Qt.ItemDataRole.UserRole) + 4      # the bt.Taak of a program row
GROUP_ROLE = GROUP_HEADER_ROLE                              # the order of a group row (0, 1, 2); None for other rows
KEY_ROLE = int(Qt.ItemDataRole.UserRole) + 6       # what identifies a row (program key or (pid, start))

# The width of Processor, Memory and Disk on the Processes page (at normal letters): a short bar and the number.
PROCESS_COLUMNS = {1: 112, 2: 112, 3: 124}

# The three groups on the Processes page, in this order.
GROUPS = ("app", "background", "system")


def group_of(taak: bt.Taak) -> str:
    """Apps (programs you opened), background processes (yours, without a window) or BugOS and system parts."""
    if taak.soort == "app":
        return "app"
    return "system" if taak.beschermd or taak.soort == "systeem" or not taak.eigen else "background"


def group_name(groep: str) -> str:
    """The section header of a group on the Processes page; its count is drawn next to it (group_count)."""
    if groep == "app":
        return t("Apps", "Apps")
    if groep == "background":
        return t("Achtergrondprocessen", "Background processes")
    return t("BugOS en systeem", "BugOS and system processes")


def group_count(n: int) -> str:
    return t(f"{n} programma", f"{n} program") if n == 1 else t(f"{n} programma's", f"{n} programs")


def processes_count(n: int) -> str:
    return t(f"{n} proces", f"{n} process") if n == 1 else t(f"{n} processen", f"{n} processes")


def duration_text(seconden: float) -> str:
    """0:04:12 (hours:minutes:seconds), like App history in Windows."""
    s = int(seconden)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def protected_reason(eigen: bool) -> str:
    return (t("Dit hoort bij BugOS of bij de computer zelf. Dat kun je hier niet beëindigen.",
              "This is part of BugOS or of the computer itself. You cannot end it here.") if eigen
            else t("Dit is niet van jou. Dat kun je hier niet beëindigen.", "This is not yours. You cannot end it here."))


# ================================================================ Processes ===

def _status_text(beschermd: bool, eigen: bool, staat: str) -> str:
    """The state of a program or process in a few words, for the line under its name ('' when nothing special)."""
    if beschermd and eigen:
        return t("Hoort bij BugOS", "Part of BugOS")
    if not eigen:
        return t("Niet van jou", "Not yours")
    if staat in ("T", "t"):
        return t("Gepauzeerd", "Paused")
    return ""


class ProcessTreeModel(QStandardItemModel):
    """The Processes tree: group rows, program rows, and the processes of a program under it. Updated in place on
    every measurement (keyed by program and by process number plus start time), so the choice and what you opened
    stay where they are."""

    COLUMNS = 4   # Name (with the state under it), Processor, Memory, Disk

    def __init__(self):
        super().__init__()
        self.setHorizontalHeaderLabels([t("Naam", "Name"), t("Processor", "Processor"), t("Geheugen", "Memory"),
                                        t("Schijf", "Disk")])
        self.groepen: dict[str, QStandardItem] = {}
        self.taken: dict[str, list[QStandardItem]] = {}             # program key -> its row
        self.groep_van: dict[str, str] = {}                          # program key -> group
        self.processen: dict[str, dict[tuple[int, int], list[QStandardItem]]] = {}
        for i, groep in enumerate(GROUPS):
            rij = self._rij()
            rij[0].setData(i, GROUP_ROLE)
            rij[0].setData(i, SORTEER_ROL)
            rij[0].setData(groep, KEY_ROLE)
            rij[0].setData(group_name(groep), Qt.ItemDataRole.DisplayRole)
            for item in rij:
                item.setSelectable(False)   # a section header, not a row you act on
            self.appendRow(rij)
            self.groepen[groep] = rij[0]

    def _rij(self) -> list[QStandardItem]:
        rij = [QStandardItem() for _ in range(self.COLUMNS)]
        for i, item in enumerate(rij):
            item.setEditable(False)
            if i >= 1:
                item.setData(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                             Qt.ItemDataRole.TextAlignmentRole)
        return rij

    @staticmethod
    def _zet(item: QStandardItem, waarde, rol) -> None:
        if item.data(rol) != waarde:
            item.setData(waarde, rol)

    def _vul(self, rij: list[QStandardItem], naam: str, sub: str, cpu: float, geheugen: int, disk: float,
             grijs: bool, tip: str) -> None:
        """One row: the name with its second line (sub: the state, the number of processes), then the meters."""
        teksten = (naam, procent_tekst(cpu), bt.maat(geheugen), rate_text(disk))
        sorteer = (naam.lower(), cpu, geheugen, disk)
        warmte = (None, meter_fraction("processor", cpu), meter_fraction("geheugen", geheugen),
                  meter_fraction("schijf", disk) if disk >= 0 else None)
        self._zet(rij[0], sub, SUB_ROLE)
        voorgrond = QColor(K["tekst2"]) if grijs else None
        for item, tekst, s, w in zip(rij, teksten, sorteer, warmte):
            self._zet(item, tekst, Qt.ItemDataRole.DisplayRole)
            self._zet(item, sort_value(s), SORTEER_ROL)
            self._zet(item, w, HEAT_ROLE)
            self._zet(item, tip, Qt.ItemDataRole.ToolTipRole)
            if voorgrond is None:
                if item.data(Qt.ItemDataRole.ForegroundRole) is not None:
                    item.setData(None, Qt.ItemDataRole.ForegroundRole)
            elif item.data(Qt.ItemDataRole.ForegroundRole) != voorgrond:
                item.setData(voorgrond, Qt.ItemDataRole.ForegroundRole)

    @staticmethod
    def _weg(item: QStandardItem) -> None:
        ouder = item.parent()
        if ouder is None:
            ouder = item.model().invisibleRootItem()
        ouder.removeRow(item.row())

    def update(self, taken: list[bt.Taak], regels: list[bt.ProcesRegel]) -> None:
        regel_van = {r.pid: r for r in regels}
        nu = {x.sleutel: x for x in taken}
        # Programs that are gone, or moved to another group.
        for sleutel in list(self.taken):
            if sleutel not in nu or group_of(nu[sleutel]) != self.groep_van.get(sleutel):
                self._weg(self.taken.pop(sleutel)[0])
                self.processen.pop(sleutel, None)
                self.groep_van.pop(sleutel, None)
        tellers = dict.fromkeys(GROUPS, 0)
        for taak in taken:
            groep = group_of(taak)
            tellers[groep] += 1
            rij = self.taken.get(taak.sleutel)
            if rij is None:
                rij = self._rij()
                rij[0].setIcon(app_icoon(taak.icoon, taak.soort))
                rij[0].setData(taak.sleutel, KEY_ROLE)
                self.groepen[groep].appendRow(rij)
                self.taken[taak.sleutel] = rij
                self.groep_van[taak.sleutel] = groep
                self.processen[taak.sleutel] = {}
            eigen_regels = [regel_van[p] for p in taak.pids if p in regel_van]
            meer = len(taak.pids) > 1
            naam = taak.naam
            tip = naam if not taak.beschermd else f"{naam} · {protected_reason(taak.eigen)}"
            # The state and the number of processes as the second line under the name, like an open program on the
            # Overview ('Part of BugOS', '3 processes').
            sub = " · ".join(x for x in (_status_text(taak.beschermd, taak.eigen, taak.staat),
                                         processes_count(len(taak.pids)) if meer else "") if x)
            self._vul(rij, naam, sub, taak.processor, taak.geheugen, taak.disk, taak.beschermd or not taak.eigen, tip)
            rij[0].setData(taak, TAAK_ROLE)
            rij[0].setData(eigen_regels[0] if len(eigen_regels) == 1 else None, REGEL_ROL)
            # The processes under a program (only when there is more than one: one process is the program itself).
            kinderen = self.processen[taak.sleutel]
            gewenst = {(r.pid, r.start): r for r in eigen_regels} if meer else {}
            for sleutel in [k for k in kinderen if k not in gewenst]:
                self._weg(kinderen.pop(sleutel)[0])
            for sleutel, r in gewenst.items():
                kind = kinderen.get(sleutel)
                if kind is None:
                    kind = kinderen[sleutel] = self._rij()
                    kind[0].setData(sleutel, KEY_ROLE)
                    rij[0].appendRow(kind)
                tip = f"{r.naam} · {r.pid}" + (f" · {protected_reason(r.eigen)}" if r.beschermd else "")
                self._vul(kind, r.naam, _status_text(r.beschermd, r.eigen, r.staat), r.processor, r.geheugen,
                          r.disk, r.beschermd, tip)
                kind[0].setData(r, REGEL_ROL)
                kind[0].setData(None, TAAK_ROLE)
        for groep, item in self.groepen.items():
            self._zet(item, group_count(tellers[groep]), SUB_ROLE)
        self.tellers = tellers


class ProcessTreeFilter(QSortFilterProxyModel):
    """Search (name, or the start of a process number) and sorting; the three groups always stay in their order."""

    def __init__(self):
        super().__init__()
        self.zoek = ""
        self.setSortRole(SORTEER_ROL)
        self.setRecursiveFilteringEnabled(True)   # a program shows when one of its processes matches
        self.setAutoAcceptChildRows(True)         # and a matching program shows all its processes
        self.setDynamicSortFilter(False)          # sorted once after every update (not 1500 times)

    def zet_zoek(self, tekst: str) -> None:
        self.zoek = tekst.strip().lower()
        self.invalidateFilter()

    def filterAcceptsRow(self, rij: int, ouder) -> bool:  # noqa: N802
        index = self.sourceModel().index(rij, 0, ouder)
        if index.data(GROUP_ROLE) is not None:
            return not self.zoek   # a group shows by itself only without a search (otherwise through its rows)
        if not self.zoek:
            return True
        naam = (index.data(Qt.ItemDataRole.DisplayRole) or "").lower()
        regel = index.data(REGEL_ROL)
        return self.zoek in naam or (regel is not None and str(regel.pid).startswith(self.zoek))

    def lessThan(self, links, rechts) -> bool:  # noqa: N802
        a, b = links.data(GROUP_ROLE), rechts.data(GROUP_ROLE)
        if a is not None and b is not None:
            # Groups never move: whichever way the column sorts, Apps stays on top.
            return a < b if self.sortOrder() == Qt.SortOrder.AscendingOrder else a > b
        return super().lessThan(links, rechts)


class ProcessTreeView(TmTable):
    """The tree on the Processes page: the groups as section headers, the programs like the Overview's rows (icon
    tile, name, the number of processes under it), Processor, Memory and Disk with a thin bar."""

    menu_gevraagd = Signal(object)   # the global position of a right-click (or the Menu key)

    def __init__(self, model: QSortFilterProxyModel):
        super().__init__({1: "processor", 2: "geheugen", 3: "schijf"})
        self.setModel(model)
        self.setUniformRowHeights(True)
        self.setRootIsDecorated(False)   # no arrows: a group is a header, a program shows its processes indented
        self.setIndentation(px(28))
        self.setItemsExpandable(True)
        self.setSortingEnabled(True)
        self.sortByColumn(1, Qt.SortOrder.DescendingOrder)   # the busiest first, like Windows
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setAccessibleName(t("Processen", "Processes"))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda plek: self.menu_gevraagd.emit(self.viewport().mapToGlobal(plek)))
        kop = self.header()
        kop.setStretchLastSection(False)
        kop.setSectionsMovable(False)
        # Narrow meter columns (a short bar and the number), so the names get the room; very narrow, Disk goes.
        self.fit_order = (3,)
        self.set_widths(dict(PROCESS_COLUMNS), {0: 200})
        self.setMinimumHeight(px(150))

    def span_group_rows(self) -> None:
        """The group rows span the whole width (a section header, not a cell). Again after every sort or search:
        the view keeps this per row of the filter."""
        model = self.model()
        for i in range(model.rowCount()):
            if not self.isFirstColumnSpanned(i, QModelIndex()):
                self.setFirstColumnSpanned(i, QModelIndex(), True)



# ================================================================ simple tables (users, history, services) ===

@dataclass
class Column:
    """One column of a RowsModel. heat: how full its bar is (0..1). sub: a second line under the text (the name
    column). stip: the state dot before the text ('goed', 'uit', 'fout')."""
    titel: str
    tekst: Callable
    sorteer: Callable
    rechts: bool = False
    heat: Callable | None = None
    sub: Callable | None = None
    stip: Callable | None = None


class RowsModel(QAbstractTableModel):
    """A table of objects, updated in place (keyed by sleutel(object)), like ProcesModel."""

    def __init__(self, kolommen: list[Column], sleutel: Callable, grijs: Callable | None = None,
                 tip: Callable | None = None):
        super().__init__()
        self.kolommen, self.sleutel, self.grijs, self.tip = kolommen, sleutel, grijs, tip
        self.rijen: list = []
        self.icoon: Callable | None = None   # an icon for column 0

    def rowCount(self, ouder=QModelIndex()) -> int:  # noqa: N802
        return 0 if ouder.isValid() else len(self.rijen)

    def columnCount(self, ouder=QModelIndex()) -> int:  # noqa: N802
        return 0 if ouder.isValid() else len(self.kolommen)

    def headerData(self, kolom, richting, rol=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if richting != Qt.Orientation.Horizontal or not 0 <= kolom < len(self.kolommen):
            return None
        if rol == Qt.ItemDataRole.DisplayRole:
            return self.kolommen[kolom].titel
        if rol == Qt.ItemDataRole.TextAlignmentRole:
            return int((Qt.AlignmentFlag.AlignRight if self.kolommen[kolom].rechts else Qt.AlignmentFlag.AlignLeft)
                       | Qt.AlignmentFlag.AlignVCenter)
        return None

    def data(self, index, rol=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rijen):
            return None
        rij, kolom = self.rijen[index.row()], self.kolommen[index.column()]
        if rol == Qt.ItemDataRole.DisplayRole:
            return kolom.tekst(rij)
        if rol == SORTEER_ROL:
            return sort_value(kolom.sorteer(rij))
        if rol == REGEL_ROL:
            return rij
        if rol == HEAT_ROLE and kolom.heat is not None:
            return kolom.heat(rij)
        if rol == SUB_ROLE and kolom.sub is not None:
            return kolom.sub(rij)
        if rol == DOT_ROLE and kolom.stip is not None:
            return kolom.stip(rij)
        if rol == Qt.ItemDataRole.TextAlignmentRole and kolom.rechts:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if rol == Qt.ItemDataRole.ForegroundRole and self.grijs is not None and self.grijs(rij):
            return QColor(K["tekst2"])
        if rol == Qt.ItemDataRole.ToolTipRole and self.tip is not None:
            return self.tip(rij)
        if rol == Qt.ItemDataRole.DecorationRole and index.column() == 0 and self.icoon is not None:
            return self.icoon(rij)
        return None

    def zet(self, rijen: list) -> None:
        nieuw = {self.sleutel(r): r for r in rijen}
        i = len(self.rijen) - 1
        while i >= 0:
            if self.sleutel(self.rijen[i]) in nieuw:
                i -= 1
                continue
            eind = i
            while i >= 0 and self.sleutel(self.rijen[i]) not in nieuw:
                i -= 1
            self.beginRemoveRows(QModelIndex(), i + 1, eind)
            del self.rijen[i + 1:eind + 1]
            self.endRemoveRows()
        gezien = set()
        for j, r in enumerate(self.rijen):
            s = self.sleutel(r)
            self.rijen[j] = nieuw[s]
            gezien.add(s)
        if self.rijen:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rijen) - 1, len(self.kolommen) - 1))
        erbij = [r for s, r in nieuw.items() if s not in gezien]
        if erbij:
            self.beginInsertRows(QModelIndex(), len(self.rijen), len(self.rijen) + len(erbij) - 1)
            self.rijen.extend(erbij)
            self.endInsertRows()


class RowsFilter(QSortFilterProxyModel):
    """Search in the text of the chosen columns, and an extra test (which kind of service)."""

    def __init__(self, kolommen: tuple[int, ...] = (0,)):
        super().__init__()
        self.zoek = ""
        self.kolommen = kolommen
        self.extra: Callable | None = None
        self.setSortRole(SORTEER_ROL)
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setDynamicSortFilter(True)

    def zet_zoek(self, tekst: str) -> None:
        self.zoek = tekst.strip().lower()
        self.invalidateFilter()

    def filterAcceptsRow(self, rij: int, ouder) -> bool:  # noqa: N802
        bron = self.sourceModel()
        obj = bron.index(rij, 0, ouder).data(REGEL_ROL)
        if self.extra is not None and obj is not None and not self.extra(obj):
            return False
        if not self.zoek:
            return True
        return any(self.zoek in str(bron.index(rij, k, ouder).data() or "").lower() for k in self.kolommen)


class Table(TmTable):
    """A flat, sortable table in the look of the Overview's list (meters: column -> meter colour of its bar)."""

    menu_gevraagd = Signal(object)

    def __init__(self, model, breedtes: dict[int, int], naam: str, sorteer: tuple[int, Qt.SortOrder],
                 meters: dict[int, str] | None = None, fit_order: tuple[int, ...] = (), verborgen: tuple[int, ...] = ()):
        super().__init__(meters)
        self.setModel(model)
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setSortingEnabled(True)
        self.sortByColumn(*sorteer)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setAccessibleName(naam)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda plek: self.menu_gevraagd.emit(self.viewport().mapToGlobal(plek)))
        kop = self.header()
        kop.setStretchLastSection(False)
        kop.setSectionsMovable(False)
        # Too narrow for every column: the ones in fit_order go first, never a scroll bar to slide sideways.
        self.fit_order = fit_order
        self.always_hidden = set(verborgen)
        self.set_widths(breedtes, {0: 200})
        self.setMinimumHeight(px(150))

    def gekozen(self):
        sel = self.selectionModel()
        rijen = sel.selectedRows() if sel is not None else []
        return rijen[0].data(REGEL_ROL) if rijen else None


def users_model() -> RowsModel:
    return RowsModel([
        Column(t("Gebruiker", "User"), lambda u: f"{u.naam}" + (f" ({u.volle_naam})" if u.volle_naam else "")
               + (t(" · jij", " · you") if u.jij else ""), lambda u: u.naam.lower()),
        Column(t("Processen", "Processes"), lambda u: str(u.processen), lambda u: u.processen, True),
        Column(t("Processor", "Processor"), lambda u: procent_tekst(u.processor), lambda u: u.processor, True,
               lambda u: meter_fraction("processor", u.processor)),
        Column(t("Geheugen", "Memory"), lambda u: bt.maat(u.geheugen), lambda u: u.geheugen, True,
               lambda u: meter_fraction("geheugen", u.geheugen)),
        Column(t("Schijf", "Disk"), lambda u: rate_text(u.disk) if u.jij else "–", lambda u: u.disk, True,
               lambda u: meter_fraction("schijf", u.disk) if u.jij else None),
    ], lambda u: u.uid)


class HistoryModel(RowsModel):
    """App history: the bars show each program against the busiest one in the list (so there is always a full one,
    and the rest reads at a glance), like the Overview shows each program against the whole computer."""

    def __init__(self):
        self.top_cpu = self.top_disk = 1.0
        super().__init__([
            Column(t("Naam", "Name"), lambda h: h.naam, lambda h: h.naam.lower()),
            Column(t("Processortijd", "Processor time"), lambda h: duration_text(h.cpu_time), lambda h: h.cpu_time,
                   True, lambda h: h.cpu_time / self.top_cpu),
            Column(t("Schijf (gelezen en geschreven)", "Disk (read and written)"), lambda h: bt.maat(h.disk_total),
                   lambda h: h.disk_total, True, lambda h: h.disk_total / self.top_disk),
            Column(t("Nu", "Now"), lambda h: t("Draait", "Running") if h.running else t("Gesloten", "Closed"),
                   lambda h: h.running, stip=lambda h: "goed" if h.running else "uit"),
        ], lambda h: h.sleutel, grijs=lambda h: not h.running)
        self.icoon = lambda h: app_icoon(h.icoon, "app")

    def zet(self, rijen: list) -> None:
        self.top_cpu = max((h.cpu_time for h in rijen), default=0.0) or 1.0
        self.top_disk = max((h.disk_total for h in rijen), default=0) or 1.0
        super().zet(rijen)


def history_model() -> RowsModel:
    return HistoryModel()


def services_model() -> RowsModel:
    return RowsModel([
        Column(t("Naam", "Name"), lambda d: d.name.removesuffix(".service"), lambda d: d.name.lower(),
               # No stray ' · ' in front when a service has no description.
               sub=lambda d: " · ".join(x for x in (d.description, t("Hoort bij BugOS", "Part of BugOS")
                                                    if d.protected else "") if x)),
        Column(t("Beschrijving", "Description"), lambda d: d.description, lambda d: d.description.lower()),
        Column(t("Status", "Status"), bt.service_state_text, lambda d: f"{int(not bt.service_running(d))} {d.active}",
               stip=lambda d: "goed" if bt.service_running(d) else ("fout" if d.active == "failed" else "uit")),
        Column(t("Opstarten", "Startup type"), bt.service_startup_text, lambda d: d.enabled),
        Column(t("Soort", "Type"), lambda d: t("Gebruiker", "User") if d.user else t("Systeem", "System"),
               lambda d: d.user),
    ], lambda d: (d.user, d.name), grijs=lambda d: d.protected,
        tip=lambda d: d.name + (" · " + t("Hoort bij BugOS of de computer zelf: hier niet te starten of te stoppen.",
                                          "Part of BugOS or the computer itself: cannot be started or stopped here.")
                                if d.protected else ""))


def sample_services() -> list[bt.Service]:
    """A few services for the sample mode (screenshots): nothing is asked of systemctl."""
    return [bt.Service("NetworkManager.service", "Network Manager", "loaded", "active", "running", False, "enabled"),
            bt.Service("cups.service", "CUPS Scheduler", "loaded", "active", "running", False, "enabled"),
            bt.Service("bluetooth.service", "Bluetooth service", "loaded", "active", "running", False, "enabled"),
            bt.Service("sshd.service", "OpenSSH server daemon", "loaded", "inactive", "dead", False, "disabled"),
            bt.Service("systemd-journald.service", "Journal Service", "loaded", "active", "running", False, "static",
                       True),
            bt.Service("syncthing.service", "Syncthing", "loaded", "active", "running", True, "enabled"),
            bt.Service("pipewire.service", "PipeWire Multimedia Service", "loaded", "active", "running", True,
                       "enabled", True)]


# ================================================================ the window's part ===

class AdvancedPages:
    """The pages and actions of the advanced view, mixed into the Task Manager window (Taakbeheer). Uses from the
    window: laatste (the last measurement), draad.voorbeeld, op_achtergrond, ga_naar, sluiten, beeindig_regel,
    sluit_vensters, tabel/proces_filter/details_zoek (the Details page)."""

    # ------------------------------------------------------------ Processes
    def maak_processen(self) -> Pagina:
        p = tm_page(t("Processen", "Processes"), "",
                    t("Alles wat er draait, per programma. Rechtsklik op een regel voor meer.",
                      "Everything that is running, per program. Right-click a row for more."))
        self.processen_pagina = p
        # The totals, like the four cards on the Overview (only updated while this page is shown).
        self.processes_totals = {
            "processor": StatCard("processor", t("Processor", "Processor")),
            "geheugen": StatCard("geheugen", t("Geheugen", "Memory")),
            "schijf": StatCard("schijf", t("Schijf", "Disk")),
            "internet": StatCard("internet", t("Internet", "Internet")),
        }
        self.processen_plooi = Plooi(list(self.processes_totals.values()), 4, ruimte=16, keuzes=(4, 2, 1))
        p.lay.addWidget(self.processen_plooi)
        balk = ListToolbar(t("Zoeken", "Search"), t("Zoek op naam of nummer", "Search by name or number"),
                           t("Zoek een proces op naam of nummer", "Search a process by name or number"))
        self.processen_zoek = balk.zoek
        self.k_taak_beeindigen = balk.knop(t("Taak beëindigen", "End task"), "kruis")
        self.k_taak_beeindigen.setEnabled(False)
        self.k_taak_beeindigen.clicked.connect(lambda _c=False: self.beeindig_keuze())
        p.lay.addSpacing(4)
        p.lay.addWidget(balk)
        self.boom_model = ProcessTreeModel()
        self.boom_filter = ProcessTreeFilter()
        self.boom_filter.setSourceModel(self.boom_model)
        self.boom = ProcessTreeView(self.boom_filter)
        for i in range(self.boom_filter.rowCount()):
            self.boom.expand(self.boom_filter.index(i, 0))
        self.boom.span_group_rows()
        p.lay.addWidget(self.boom, 1)
        self.processen_zoek.textChanged.connect(self._zoek_processen)
        self.boom.menu_gevraagd.connect(self.processen_menu)
        self.boom.selectionModel().selectionChanged.connect(lambda *_: self._keuze_processen())
        weg = QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self.boom)
        weg.setContext(Qt.ShortcutContext.WidgetShortcut)
        weg.activated.connect(self.beeindig_keuze)
        menu = QShortcut(QKeySequence("Shift+F10"), self.boom)
        menu.setContext(Qt.ShortcutContext.WidgetShortcut)
        menu.activated.connect(self._menu_toets)
        p.ververs = self.vul_processen
        return p

    def _zoek_processen(self, tekst: str) -> None:
        self.boom_filter.zet_zoek(tekst)
        if tekst.strip():
            self.boom.expandAll()
        else:
            for i in range(self.boom_filter.rowCount()):
                self.boom.expand(self.boom_filter.index(i, 0))
        self.boom.span_group_rows()
        self.boom.set_empty(None if self.boom_filter.rowCount() else
                            t("Niets gevonden. Zoek op een deel van de naam, of op het nummer van een proces.",
                              "Nothing found. Search for part of the name, or for the number of a process."))

    def vul_processen(self) -> None:
        if self.laatste is None:
            return
        m = self.laatste
        self.boom_model.update(m.get("taken", []), m.get("processen", []))
        kolom = self.boom.header().sortIndicatorSection()
        self.boom_filter.sort(kolom, self.boom.header().sortIndicatorOrder())
        for i in range(self.boom_filter.rowCount()):
            groep = self.boom_filter.index(i, 0)
            if groep.data(KEY_ROLE) not in getattr(self, "_dicht", set()):
                self.boom.expand(groep)
        self.boom.span_group_rows()
        self.processen_pagina.kop.zet_aantal(
            f"{group_count(len(m.get('taken', [])))} · {processes_count(len(m.get('processen', [])))}")
        self._totalen_processen(m)
        self._keuze_processen()

    def _totalen_processen(self, m: dict) -> None:
        """The four cards above the list: the same numbers as the rings on the Overview."""
        k = self.processes_totals
        # The whole computer's processor in whole percents, as on the Overview and Performance (whole_percent).
        k["processor"].zet(whole_percent(m.get("processor", 0.0)), m.get("processor", 0.0) / 100)
        gebruikt, totaal = m.get("geheugen_gebruikt", 0), m.get("geheugen_totaal", 0)
        k["geheugen"].zet(t(f"{bt.maat(gebruikt)} van {bt.maat(totaal)}", f"{bt.maat(gebruikt)} of {bt.maat(totaal)}")
                          if totaal else bt.maat(gebruikt), gebruikt / totaal if totaal else 0)
        k["schijf"].zet(bt.snelheid(m.get("schijf", 0.0)), m.get("schijf_bezig", 0.0) / 100)
        binnen, buiten = m.get("binnen", 0.0), m.get("buiten", 0.0)
        # The busiest the internet was: the window keeps it on every measurement, whichever page is shown, so this
        # ring is as full as the Overview's (and never full just because the page was opened a moment ago).
        top = max(getattr(self, "_internet_top", 1 << 20), binnen + buiten)
        k["internet"].zet(f"↓ {bt.snelheid(binnen)}", (binnen + buiten) / top)

    def keuze_processen(self) -> tuple[bt.Taak | None, bt.ProcesRegel | None]:
        """What is chosen on the Processes page: (program, process). A program with one process gives both."""
        sel = self.boom.selectionModel()
        rijen = sel.selectedRows() if sel is not None else []
        if not rijen:
            return None, None
        return rijen[0].data(TAAK_ROLE), rijen[0].data(REGEL_ROL)

    def _keuze_processen(self) -> None:
        taak, regel = self.keuze_processen()
        mag = (taak is not None and not taak.beschermd and taak.eigen) or (
            taak is None and regel is not None and not regel.beschermd)
        self.k_taak_beeindigen.setEnabled(mag)
        if taak is not None and (taak.beschermd or not taak.eigen):
            self.k_taak_beeindigen.setToolTip(protected_reason(taak.eigen))
        elif regel is not None and regel.beschermd:
            self.k_taak_beeindigen.setToolTip(protected_reason(regel.eigen))
        else:
            self.k_taak_beeindigen.setToolTip("")

    def _menu_toets(self) -> None:
        rect = self.boom.visualRect(self.boom.currentIndex())
        self.processen_menu(self.boom.viewport().mapToGlobal(rect.center()))

    def processen_menu(self, plek) -> None:
        index = self.boom.indexAt(self.boom.viewport().mapFromGlobal(plek))
        if index.isValid():
            self.boom.setCurrentIndex(index)
        taak, regel = self.keuze_processen()
        if taak is None and regel is None:
            return
        menu = self.maak_proces_menu(taak, regel)
        menu.popup(plek)
        self._open_menu = menu   # keep it (the tests look at it)

    def maak_proces_menu(self, taak: bt.Taak | None, regel: bt.ProcesRegel | None) -> QMenu:
        """The right-click menu of a row on the Processes page (or of a process on Details)."""
        menu = QMenu(self)
        beschermd = taak.beschermd or not taak.eigen if taak is not None else regel.beschermd
        hoofd = regel if regel is not None else self.hoofdproces(taak)
        if taak is not None:
            a = menu.addAction(t("Taak beëindigen", "End task"), lambda: self.beeindig_taak(taak))
        else:
            a = menu.addAction(t("Taak beëindigen", "End task"), lambda: self.beeindig_proces(regel))
        a.setEnabled(not beschermd)
        boom = menu.addAction(t("Procesboom beëindigen", "End process tree"),
                              lambda: self.beeindig_boom(taak, hoofd))
        boom.setEnabled(not beschermd and hoofd is not None)
        menu.addSeparator()
        prioriteit = menu.addMenu(t("Prioriteit instellen", "Set priority"))
        if regel is None or regel.beschermd or not regel.eigen:
            prioriteit.setEnabled(False)
            if taak is not None and len(taak.pids) > 1 and regel is None:
                prioriteit.setToolTip(t("Kies eerst één proces van dit programma.", "Choose one process of this program first."))
        else:
            huidig = bt.priority_level(regel.nice)
            for niveau, nice in bt.PRIORITIES:
                actie = prioriteit.addAction(bt.priority_text(niveau),
                                             lambda n=nice, r=regel: self.zet_prioriteit(r, n))
                actie.setCheckable(True)
                actie.setChecked(niveau == huidig)
        menu.addSeparator()
        plek = menu.addAction(t("Bestandslocatie openen", "Open file location"),
                              lambda: self.open_locatie(hoofd))
        plek.setEnabled(hoofd is not None)
        details = menu.addAction(t("Naar details", "Go to details"), lambda: self.naar_details(hoofd))
        details.setEnabled(hoofd is not None)
        eigenschappen = menu.addAction(t("Eigenschappen", "Properties"), lambda: self.eigenschappen(hoofd))
        eigenschappen.setEnabled(hoofd is not None)
        return menu

    def hoofdproces(self, taak: bt.Taak | None) -> bt.ProcesRegel | None:
        """The main process of a program: the one whose parent is not part of the same program."""
        if taak is None or self.laatste is None:
            return None
        regels = {r.pid: r for r in self.laatste.get("processen", []) if r.pid in taak.pids}
        return next((r for r in regels.values() if r.ppid not in regels), next(iter(regels.values()), None))

    def melding_hier(self):
        """The message bar of the page you are looking at (now: ask again for a message that comes later)."""
        return self.paginas[self.huidige()].melding

    # ------------------------------------------------------------ actions
    def beeindig_keuze(self) -> None:
        """'End task' (button, Delete key): a program closes politely like on Overview; one process asks first."""
        taak, regel = self.keuze_processen()
        if taak is not None:
            self.beeindig_taak(taak)
        elif regel is not None:
            self.beeindig_proces(regel)

    def beeindig_taak(self, taak: bt.Taak) -> None:
        if taak.beschermd or not taak.eigen:
            return
        if taak.soort != "app" and not vraag_ja(
                self, t("{naam} beëindigen?", "End {naam}?").replace("{naam}", taak.naam),
                t("Werk dat niet is opgeslagen, kan verloren gaan.", "Work that is not saved may be lost."),
                t("Beëindigen", "End"), enter_is_nee=True):
            return
        self.sluiten(taak)

    def beeindig_proces(self, regel: bt.ProcesRegel) -> None:
        if regel.beschermd:
            return
        if not vraag_ja(self, t("{naam} beëindigen?", "End {naam}?").replace("{naam}", regel.naam),
                        t("Werk dat niet is opgeslagen, kan verloren gaan.", "Work that is not saved may be lost."),
                        t("Beëindigen", "End"), enter_is_nee=True):
            return
        self.beeindig_regel(regel)

    def beeindig_boom(self, taak: bt.Taak | None, hoofd: bt.ProcesRegel | None) -> None:
        """End a process and everything it started (for a program: all its processes and what they started)."""
        if hoofd is None or self.laatste is None:
            return
        regels = self.laatste.get("processen", [])
        if taak is not None:
            pids = set(taak.pids)
            wortels = [r for r in regels if r.pid in pids and r.ppid not in pids]
            naam = taak.naam
        else:
            wortels, naam = [hoofd], hoofd.naam
        if any(w.beschermd for w in wortels):
            return
        onder = {r.pid for w in wortels for r in bt.descendants(w.pid, regels)} | {w.pid for w in wortels}
        if not vraag_ja(self, t("{naam} en alles wat het startte beëindigen?",
                                "End {naam} and everything it started?").replace("{naam}", naam),
                        (t("Dit stopt 1 proces.", "This stops 1 process.") if len(onder) == 1 else
                         t("Dit stopt {n} processen.", "This stops {n} processes.").format(n=len(onder))) + " " +
                        t("Werk dat niet is opgeslagen, kan verloren gaan. Onderdelen van BugOS en processen die niet "
                          "van jou zijn, blijven draaien.", "Work that is not saved may be lost. Parts of BugOS and "
                          "processes that are not yours keep running."),
                        t("Procesboom beëindigen", "End process tree"), enter_is_nee=True):
            return
        if self.draad.voorbeeld:   # (X1) the sample mode never sends a signal
            self.melding_hier().toon(t(f"{naam} is beëindigd.", f"{naam} has ended."), "goed", seconden=5)
            return
        self.end_trees(naam, [(w.pid, w.start) for w in wortels])

    def end_trees(self, naam: str, wanted: list[tuple[int, int]], hard: bool = False) -> None:
        """End these processes (number, start time) and everything they started; then look which ones are gone and tell
        that. What stays can be forced from that message."""
        regels = self.laatste.get("processen", [])
        wortels = [r for r in regels if (r.pid, r.start) in wanted]
        processes = {(r.pid, r.start) for w in wortels for r in [w, *bt.descendants(w.pid, regels)] if not r.beschermd}

        def werk() -> dict[str, int]:
            totaal: dict[str, int] = {}
            for w in wortels:
                for uitkomst, n in bt.end_tree(w, regels, hard).items():
                    totaal[uitkomst] = totaal.get(uitkomst, 0) + n
            return totaal

        def klaar(uitslag) -> None:
            if not isinstance(uitslag, dict):
                self.melding_hier().toon(t("Beëindigen lukte niet. Probeer het opnieuw.",
                                           "Ending did not work. Try again."), "fout")
                return
            overgeslagen = uitslag.get("beschermd", 0) + uitslag.get("mag_niet", 0)
            self.when_gone(sorted(processes), self.END_SECONDS, lambda left: tell(left, overgeslagen))

        def tell(left: list[tuple[int, int]], overgeslagen: int) -> None:
            if hard:
                self.forced(left, t("{naam} is geforceerd gesloten.", "{naam} was force closed.").format(naam=naam))
                return
            if left:
                self.melding_hier().toon(
                    t("{naam} draait nog. Reageert het niet? Sluit het dan geforceerd.",
                      "{naam} is still running. Not responding? Then force it to close.").format(naam=naam),
                    "let_op", knop=t("Geforceerd sluiten", "Force close"),
                    actie=lambda: self.end_trees(naam, left, hard=True), seconden=60)
                return
            gestopt = len(processes)
            tekst = naam + ": " + (t("1 proces gestopt.", "1 process stopped.") if gestopt == 1 else
                                   t("{n} processen gestopt.", "{n} processes stopped.").format(n=gestopt))
            if overgeslagen:
                tekst += " " + t(f"{overgeslagen} overgeslagen (hoort bij BugOS of is niet van jou).",
                                 f"{overgeslagen} skipped (part of BugOS or not yours).")
            self.melding_hier().toon(tekst, "goed" if gestopt else "let_op", seconden=7)

        self.melding_hier().toon(t("{naam} wordt beëindigd…", "Ending {naam}…").replace("{naam}", naam), seconden=6)
        self.op_achtergrond(werk, klaar)

    def zet_prioriteit(self, regel: bt.ProcesRegel, nice: int) -> None:
        """Set priority (renice). Lower is allowed for your own processes; higher asks for the administrator."""
        melding = self.melding_hier()
        niveau = bt.priority_text(bt.priority_level(nice))
        if self.draad.voorbeeld:
            melding.toon(t(f"{regel.naam}: prioriteit {niveau}.", f"{regel.naam}: priority {niveau}."), "goed",
                         seconden=5)
            return
        uitkomst = bt.set_priority(regel, nice)
        if uitkomst == "klaar":
            melding.toon(t(f"{regel.naam}: prioriteit {niveau}.", f"{regel.naam}: priority {niveau}."), "goed",
                         seconden=5)
        elif uitkomst == "admin":
            if not vraag_ja(self, t("Hogere prioriteit geven?", "Give a higher priority?"),
                            t("Een hogere prioriteit mag alleen een beheerder geven. BugOS vraagt zo om het "
                              "beheerderswachtwoord. Een programma met een hoge prioriteit kan de rest van de "
                              "computer trager maken.",
                              "Only an administrator may give a higher priority. BugOS will ask for the administrator "
                              "password. A program with a high priority can slow down the rest of the computer."),
                            t("Doorgaan", "Continue"), enter_is_nee=True):
                return
            opdracht = bt.renice_admin_command(regel, nice)

            def werk() -> bool:
                import subprocess   # noqa: PLC0415
                try:
                    return subprocess.run(opdracht, capture_output=True, timeout=120).returncode == 0
                except (OSError, subprocess.SubprocessError):
                    return False

            self.op_achtergrond(werk, lambda ok: melding.toon(
                t(f"{regel.naam}: prioriteit {niveau}.", f"{regel.naam}: priority {niveau}.") if ok is True
                else t("De prioriteit is niet veranderd.", "The priority was not changed."),
                "goed" if ok is True else "fout", seconden=6))
        elif uitkomst == "weg":
            melding.toon(t(f"{regel.naam} draait al niet meer.", f"{regel.naam} is no longer running."), "goed",
                         seconden=5)
        elif uitkomst == "beschermd":
            melding.toon(t("Dit hoort bij BugOS of is niet van jou: de prioriteit kun je hier niet veranderen.",
                           "This is part of BugOS or not yours: its priority cannot be changed here."), "fout")
        else:
            melding.toon(t("De prioriteit is niet veranderd.", "The priority was not changed."), "fout")

    def open_locatie(self, regel: bt.ProcesRegel | None) -> None:
        """Open file location: Files opens the folder of the program file, with the file chosen."""
        if regel is None:
            return
        pad = None if self.draad.voorbeeld else bt.file_location(regel.pid)
        if pad is None:
            self.melding_hier().toon(
                t("Het bestand van dit programma is hier niet te zien: het is niet van jou, of het draait in een eigen "
                  "doos (een app uit de Winkel).",
                  "The file of this program cannot be shown here: it is not yours, or it runs in its own box (an app "
                  "from the Store)."), "let_op", seconden=7)
            return
        start("bugos-files", "--kies", str(pad))

    def naar_details(self, regel: bt.ProcesRegel | None) -> None:
        """Go to details: the Details page with this process chosen."""
        if regel is None:
            return
        self.ga_naar("details")
        self.details_zoek.setText("")
        self.alleen_eigen.setChecked(False)
        f = self.proces_filter
        for i in range(f.rowCount()):
            r = f.index(i, 0).data(REGEL_ROL)
            if r is not None and r.pid == regel.pid and r.start == regel.start:
                self.tabel.setCurrentIndex(f.index(i, 0))
                self.tabel.scrollTo(f.index(i, 0))
                break

    def eigenschappen(self, regel: bt.ProcesRegel | None) -> None:
        if regel is not None:
            self._eigenschappen = ProcessProperties(self, regel)
            self._eigenschappen.show()

    # ------------------------------------------------------------ App history
    def maak_geschiedenis(self) -> Pagina:
        p = tm_page(t("Appgeschiedenis", "App history"), "",
                    t("Hoeveel processortijd en schijf elk programma gebruikte sinds het startte. Een programma dat "
                      "je sloot terwijl Taakbeheer openstond, blijft in de lijst.",
                      "How much processor time and disk each program used since it started. A program you closed "
                      "while Task Manager was open stays in the list."))
        self.geschiedenis_pagina = p
        self.geschiedenis_model = history_model()
        self.geschiedenis_filter = RowsFilter((0,))
        self.geschiedenis_filter.setSourceModel(self.geschiedenis_model)
        self.geschiedenis = Table(self.geschiedenis_filter, {1: 180, 2: 210, 3: 120}, t("Appgeschiedenis", "App history"),
                                  (1, Qt.SortOrder.DescendingOrder), meters={1: "processor", 2: "schijf"},
                                  fit_order=(3,))
        p.lay.addWidget(self.geschiedenis, 1)
        p.ververs = self.vul_geschiedenis
        return p

    def vul_geschiedenis(self) -> None:
        if self.laatste is not None:
            lijst = self.laatste.get("history", [])
            self.geschiedenis_model.zet(lijst)
            draait = sum(1 for h in lijst if h.running)
            self.geschiedenis_pagina.kop.zet_aantal(
                t(f"{group_count(len(lijst))} · {draait} draaien nu", f"{group_count(len(lijst))} · {draait} running"))
            self.geschiedenis.set_empty(None if lijst else t("Nog niets bijgehouden.", "Nothing recorded yet."))

    # ------------------------------------------------------------ Users
    def maak_gebruikers(self) -> Pagina:
        p = tm_page(t("Ingelogd", "Signed in"), "",
                    t("Wie er op deze computer is ingelogd, en hoeveel ieder gebruikt. Wat van een ander is, kun je "
                      "niet beëindigen.", "Who is signed in on this computer, and how much each uses. What is "
                      "someone else's cannot be ended."))
        self.gebruikers_pagina = p
        # The numbers stay in a model (sortable, searchable, the same as before); each person is shown as a card with
        # the Overview's row in it: a letter tile, the name with the number of processes, three thin bars.
        self.gebruikers_model = users_model()
        self.gebruikers_kaart = TmCard(marge=6, ruimte=2)
        self.user_rows: dict[int, MetricRow] = {}
        p.lay.addWidget(self.gebruikers_kaart)
        p.klaar()
        p.ververs = self.vul_gebruikers
        return p

    def vul_gebruikers(self) -> None:
        if self.laatste is None:
            return
        if self.draad.voorbeeld:
            regels = [bt.UserUsage(1000, "bugie", "Bugie", 43, 14.0, int(4.1e9), 0.4e6, True)]
        else:
            regels = bt.users(self.laatste.get("processen", []))
        self.gebruikers_model.zet(regels)
        nu = {u.uid for u in regels}
        for uid in [u for u in self.user_rows if u not in nu]:
            rij = self.user_rows.pop(uid)
            rij.setParent(None)
            rij.deleteLater()
        for u in sorted(regels, key=lambda x: (not x.jij, x.naam.lower())):
            rij = self.user_rows.get(u.uid)
            if rij is None:
                naam = (u.volle_naam or u.naam) + (t(" (jij)", " (you)") if u.jij else "")
                rij = MetricRow(None, naam, letter=(u.volle_naam or u.naam)[:1].upper(),
                                meters=[(t("Processor", "Processor"), "processor", 52),
                                        (t("Geheugen", "Memory"), "geheugen", 76),
                                        (t("Schijf", "Disk"), "schijf", 80)], naam_breedte=220)
                rij.setAccessibleName(naam)
                self.gebruikers_kaart.lay.addWidget(rij)
                self.user_rows[u.uid] = rij
            rij.zet_sub(t(f"{u.naam} · {processes_count(u.processen)}", f"{u.naam} · {processes_count(u.processen)}"))
            # The same bar lengths as the Overview's rows (meter_fraction).
            rij.meters.zet_meter(0, meter_fraction("processor", u.processor), procent_tekst(u.processor),
                                 u.processor >= 20)
            rij.meters.zet_meter(1, meter_fraction("geheugen", u.geheugen), bt.maat(u.geheugen))
            rij.meters.zet_meter(2, meter_fraction("schijf", u.disk) if u.jij else 0.0,
                                 rate_text(u.disk) if u.jij else "–")
        self.gebruikers_pagina.kop.zet_aantal(
            t(f"{len(regels)} persoon", f"{len(regels)} person") if len(regels) == 1
            else t(f"{len(regels)} personen", f"{len(regels)} people"))

    # ------------------------------------------------------------ Services
    def maak_diensten(self) -> Pagina:
        p = tm_page(t("Diensten", "Services"), "",
                    t("Onderdelen die op de achtergrond draaien (systemd). Een dienst van de computer starten of "
                      "stoppen vraagt om het beheerderswachtwoord. Onderdelen van BugOS zelf staan grijs: die kun "
                      "je hier niet stoppen.",
                      "Parts that run in the background (systemd). Starting or stopping a service of the computer "
                      "asks for the administrator password. Parts of BugOS itself are grey: you cannot stop those "
                      "here."))
        self.diensten_pagina = p
        self.diensten_soort = Segment([t("Alle", "All"), t("Computer", "Computer"), t("Van jou", "Yours")], 0,
                                      t("Welke diensten", "Which services"))
        balk = ListToolbar(t("Zoeken", "Search"), naam=t("Zoek een dienst", "Search a service"),
                           filters=[self.diensten_soort])
        self.diensten_zoek = balk.zoek
        self.dienst_knoppen = {}
        for actie, tekst, icoon in (("start", t("Starten", "Start"), "afspelen"), ("stop", t("Stoppen", "Stop"), "pauze"),
                                    ("restart", t("Opnieuw starten", "Restart"), "verversen")):
            k = balk.knop(tekst, icoon)
            k.setEnabled(False)
            k.clicked.connect(lambda _c=False, a=actie: self.dienst_actie(a))
            self.dienst_knoppen[actie] = k
        vernieuw = balk.knop(t("Vernieuwen", "Refresh"))
        vernieuw.clicked.connect(lambda _c=False: self.laad_diensten())
        p.lay.addWidget(balk)
        self.diensten_model = services_model()
        self.diensten_filter = RowsFilter((0, 1))
        self.diensten_filter.setSourceModel(self.diensten_model)
        # The description is the second line under the name (column 1 never shows).
        self.diensten = Table(self.diensten_filter, {2: 150, 3: 150, 4: 110}, t("Diensten", "Services"),
                              (0, Qt.SortOrder.AscendingOrder), fit_order=(4, 3), verborgen=(1,))
        p.lay.addWidget(self.diensten, 1)
        self.diensten_leeg = self.diensten.leeg
        self.diensten.set_empty(t("Even kijken…", "Taking a look…"))
        self.diensten_zoek.textChanged.connect(self._zoek_diensten)
        self.diensten_soort.gekozen.connect(self._soort_diensten)
        self.diensten.selectionModel().selectionChanged.connect(lambda *_: self._keuze_dienst())
        self.diensten.menu_gevraagd.connect(self.diensten_menu)
        self._diensten_bezig = False
        self._diensten_geladen = False   # until systemctl answered once: 'Taking a look…'
        p.ververs = self.laad_diensten
        return p

    def _zoek_diensten(self, tekst: str) -> None:
        self.diensten_filter.zet_zoek(tekst)
        self._diensten_leeg()

    def _soort_diensten(self, i: int) -> None:
        self.diensten_filter.extra = None if i == 0 else (lambda d, u=(i == 2): d.user == u)
        self.diensten_filter.invalidateFilter()
        self._diensten_leeg()

    def _diensten_leeg(self) -> None:
        """The empty state inside the list, as on Processes and Details: still loading, none at all, or nothing that
        matches the search (or the choice All / Computer / Yours)."""
        if self.diensten_filter.rowCount():
            self.diensten.set_empty(None)
        elif not self.diensten_model.rowCount():
            self.diensten.set_empty(t("Even kijken…", "Taking a look…") if not self._diensten_geladen else
                                     t("Geen diensten gevonden (systemctl gaf niets terug).",
                                       "No services found (systemctl returned nothing)."))
        else:
            self.diensten.set_empty(t("Niets gevonden. Zoek op een deel van de naam of de beschrijving.",
                                       "Nothing found. Search for part of the name or the description."))

    def laad_diensten(self) -> None:
        """Read the services on the background (systemctl can take a moment)."""
        if self.draad.voorbeeld:
            self._diensten_klaar(sample_services())
            return
        if self._diensten_bezig:
            return
        self._diensten_bezig = True
        self.op_achtergrond(lambda: bt.services(False) + bt.services(True), self._diensten_klaar)

    def _diensten_klaar(self, lijst) -> None:
        self._diensten_bezig = False
        self._diensten_geladen = True
        if not isinstance(lijst, list):
            lijst = []
        self.diensten_model.zet(lijst)
        self._diensten_leeg()
        draait = sum(1 for d in lijst if bt.service_running(d))
        self.diensten_pagina.kop.zet_aantal(t(f"{len(lijst)} diensten · {draait} draaien",
                                              f"{len(lijst)} services · {draait} running"))
        self._keuze_dienst()

    def _keuze_dienst(self) -> None:
        d = self.diensten.gekozen()
        loopt = d is not None and bt.service_running(d)
        mag = d is not None and not d.protected
        self.dienst_knoppen["start"].setEnabled(mag and not loopt)
        self.dienst_knoppen["stop"].setEnabled(mag and loopt)
        self.dienst_knoppen["restart"].setEnabled(mag and loopt)
        tip = (t("Dit hoort bij BugOS of bij de computer zelf: hier niet te starten of te stoppen.",
                 "This is part of BugOS or of the computer itself: it cannot be started or stopped here.")
               if d is not None and d.protected else "")
        for k in self.dienst_knoppen.values():
            k.setToolTip(tip)

    def diensten_menu(self, plek) -> None:
        index = self.diensten.indexAt(self.diensten.viewport().mapFromGlobal(plek))
        if index.isValid():
            self.diensten.setCurrentIndex(index)
        d = self.diensten.gekozen()
        if d is None:
            return
        menu = QMenu(self)
        for actie, tekst in (("start", t("Starten", "Start")), ("stop", t("Stoppen", "Stop")),
                             ("restart", t("Opnieuw starten", "Restart"))):
            a = menu.addAction(tekst, lambda x=actie: self.dienst_actie(x))
            a.setEnabled(self.dienst_knoppen[actie].isEnabled())
        menu.addSeparator()
        menu.addAction(t("Naam kopiëren", "Copy name"), lambda: QApplication.clipboard().setText(d.name))
        menu.popup(plek)
        self._open_menu = menu

    def dienst_actie(self, actie: str) -> None:
        """Start, Stop or Restart, after a question. Never for a protected service."""
        d = self.diensten.gekozen()
        if d is None or d.protected:
            return
        naam = d.name.removesuffix(".service")
        vraag = {"start": t("{naam} starten?", "Start {naam}?"), "stop": t("{naam} stoppen?", "Stop {naam}?"),
                 "restart": t("{naam} opnieuw starten?", "Restart {naam}?")}[actie].replace("{naam}", naam)
        uitleg = (t("Programma's die deze dienst nodig hebben, kunnen even niet werken.",
                    "Programs that need this service may not work for a moment.") if actie != "start"
                  else t("De dienst start nu (niet vanzelf bij het opstarten).",
                         "The service starts now (not by itself at startup)."))
        if not d.user:
            uitleg += " " + t("BugOS vraagt om het beheerderswachtwoord.", "BugOS will ask for the administrator password.")
        knop = {"start": t("Starten", "Start"), "stop": t("Stoppen", "Stop"),
                "restart": t("Opnieuw starten", "Restart")}[actie]
        if not vraag_ja(self, vraag, uitleg, knop, enter_is_nee=True):
            return
        melding = self.diensten_pagina.melding
        if self.draad.voorbeeld:
            melding.toon(t(f"{naam}: klaar.", f"{naam}: done."), "goed", seconden=5)
            return
        melding.toon(t(f"{naam}: even geduld…", f"{naam}: one moment…"), seconden=0)

        def klaar(uitkomst) -> None:
            ok, fout = uitkomst if isinstance(uitkomst, tuple) else (False, t("Dat lukte niet.", "That did not work."))
            if ok:
                melding.toon(t(f"{naam}: klaar.", f"{naam}: done."), "goed", seconden=5)
            elif fout:   # (nothing when you cancelled the password: that was your choice)
                melding.toon(f"{naam}: {fout}", "fout", seconden=12)
            else:
                melding.hide()
            QTimer.singleShot(300, self.laad_diensten)

        self.op_achtergrond(lambda: bt.service_action(d, actie), klaar)


class ProcessProperties(QDialog):
    """Properties of one process: everything Task Manager knows about it, selectable, with Copy."""

    def __init__(self, ouder: QWidget, regel: bt.ProcesRegel):
        super().__init__(ouder)
        als_dialoog(self)   # only a close button in the title bar (C-07)
        # Modal: Task Manager draws its own title bar (own-title-bar list), and the BugOS decoration keeps KWin's bar
        # only for modal windows of such an app, so a non-modal dialog would have no bar at all.
        self.setModal(True)
        self.setWindowTitle(t(f"Eigenschappen van {regel.naam}", f"Properties of {regel.naam}"))
        self.setMinimumWidth(px(520))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(regel.naam, "kop2"))
        pad = bt.file_location(regel.pid)
        totaal = TOTAAL["geheugen"]
        self.regels = [
            (t("Procesnummer (PID)", "Process number (PID)"), str(regel.pid)),
            (t("Gestart door (PID)", "Parent (PID)"), str(regel.ppid) if regel.ppid else ""),
            (t("Van", "Owner"), regel.eigenaar),
            (t("Hoort bij", "Part of"), regel.hoort_bij),
            (t("Status", "Status"), bt.state_text(regel.staat)),
            (t("Prioriteit", "Priority"), f"{bt.priority_text(bt.priority_level(regel.nice))} (nice {regel.nice})"),
            (t("Threads", "Threads"), str(regel.threads) if regel.threads else ""),
            (t("Processor", "Processor"), procent_tekst(regel.processor)),
            (t("Geheugen", "Memory"), bt.maat(regel.geheugen) + (f" ({regel.geheugen / totaal * 100:.1f}%)"
                                                                 if totaal else "")),
            (t("Geheugen (RSS)", "Memory (RSS)"), bt.maat(regel.rss) if regel.rss else ""),
            (t("Eigen geheugen", "Private memory"), bt.maat(regel.private) if regel.private >= 0 else ""),
            (t("Schijf", "Disk"), rate_text(regel.disk) if regel.disk >= 0 else ""),
            (t("Programmabestand", "Program file"), str(pad) if pad else ""),
            (t("Opdrachtregel", "Command line"), regel.cmdline),
            (t("Draait in", "Runs in"), regel.groep.rsplit("/", 1)[-1] if regel.groep else ""),
            (t("Kan hier beëindigd worden", "Can be ended here"), t("Nee", "No") if regel.beschermd else t("Ja", "Yes")),
        ]
        rooster = QGridLayout()
        rooster.setHorizontalSpacing(px(18))
        rooster.setVerticalSpacing(px(4))
        rooster.setColumnStretch(1, 1)
        for i, (naam, waarde) in enumerate((n, w) for n, w in self.regels if w):
            rooster.addWidget(label(naam, "klein", wrap=False), i, 0, Qt.AlignmentFlag.AlignTop)
            w = label(waarde, "klein", kopieerbaar=True)
            w.setProperty("sterk", True)
            rooster.addWidget(w, i, 1)
        lay.addLayout(rooster)
        knoppen = QHBoxLayout()
        knoppen.addStretch(1)
        kopieer = Knop(t("Kopiëren", "Copy"), "stil")
        kopieer.clicked.connect(lambda _c=False: QApplication.clipboard().setText(
            "\n".join(f"{n}: {w}" for n, w in self.regels if w)))
        sluit = Knop(t("Sluiten", "Close"), "hoofd")
        sluit.clicked.connect(self.accept)
        sluit.setDefault(True)
        knoppen.addWidget(kopieer)
        knoppen.addWidget(sluit)
        lay.addLayout(knoppen)
