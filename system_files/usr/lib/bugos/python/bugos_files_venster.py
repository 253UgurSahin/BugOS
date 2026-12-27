"""BugOS Bestanden: het venster zelf.

Jip-en-Janneke: hier wordt het venster opgebouwd (zijbalk, balk bovenin, tegels,
de knoppenbalk onderin en de sneltoetsen) en bijgehouden wat er te zien is.
Wat je in het venster kunt doen, staat in de andere bugos_files_*-stukjes:
navigeren, bewerken, Deze computer en schijven.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from bugos_ui import (ActieBalk, K, Knop, Melding, Venster, Zijbalk, label, lijn_pixmap, px, start, t)
from bugos_titlebar import BarButton, TitleLabel, TitleSearch
from bugos_files_drag import DragList
from bugos_files_navigeren import TitleCrumb
from bugos_drives import Schijf, mooie_maat, schijven
from bugos_file_kinds import kind_of
from bugos_files_find import Finding
from bugos_files_find import style as find_style
from bugos_files_plekken import PAD_ROL, bijzondere_mappen, eigen_ruimte, schijf_van, thuis, vrije_ruimte, zit_in
from bugos_files_drive import DRIVE, drive_icons, is_drive_level
from bugos_files_links import nowhere_text, why_nowhere
from bugos_files_rows import waiting_text
from bugos_files_silent import allowed, drive_of, is_folder
from bugos_reader import Reader
from bugos_files_appdata import AppDataProxy, is_appdata
from bugos_files_acties import JobRecord, Klus
from bugos_files_tegels import Sorteerder, TegelTekenaar, Voorbeelden, teken_map
from bugos_files_onderdelen import DriveWatch, RechtsKlik, ZijbalkTekenaar, stijl
from bugos_files_navigeren import Navigeren
from bugos_files_bewerken import Bewerken, eigen_opener, laat_klembord_los
from bugos_files_move import MoveCopy
from bugos_files_names import RepairsNames, can_repair, damaged_text, repair_text
from bugos_files_computer import Computer
from bugos_files_kolommen import Kolommen, bewaar_weergave, kolom_uitleg, lees_weergave
from bugos_files_details import Details, details_uitleg
from bugos_files_schijven import Schijven
from bugos_files_tabs import Tabs
from bugos_files_zoom import Zoom, ZoomControl
from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPainter, QPixmap, QShortcut, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileSystemModel, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QScrollArea,
    QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)


# ================================================================ venster ===

# The view buttons at the top right, in their order on screen: tiles, list, columns.
WEERGAVE_KNOPPEN = ("tegels", "details", "kolommen")

# The glyphs of Files' buttons in the title bar, on the 24 grid (canvas step 3: grid and list; the others in the same
# line style, from bugos_ui.LIJN).
GLYPHS = {
    "tegels": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/>'
              '<rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "details": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "kolommen": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9.5 4v16M14.5 4v16"/>',
    "plak": '<rect x="5" y="4.5" width="14" height="16" rx="2"/><path d="M9 4.5V3.5h6v1M9 10h6M9 13.5h6M9 17h3"/>',
    "prullenbak": '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 12a1.5 1.5 0 0 0 1.5 1.5h6a1.5 1.5 0 0 0 1.5-1.5l1-12'
                  'M10 11v6M14 11v6"/>',
    "uitwerpen": '<path d="M12 4.5 4.5 13h15z"/><path d="M5 18.5h14"/>',
}


class WeergaveKeuze:
    """Tiles, list or columns: three 32x26 toggles in the title bar (canvas step 3), one of them chosen (on knop)."""

    def __init__(self, knoppen: list[BarButton]):
        self.knoppen = knoppen

    def zet(self, i: int) -> None:
        for j, k in enumerate(self.knoppen):
            k.setChecked(j == i)

    def nummer(self) -> int:
        return next((i for i, k in enumerate(self.knoppen) if k.isChecked()), 0)

    def setVisible(self, aan: bool) -> None:  # noqa: N802 (like a widget)
        for k in self.knoppen:
            k.setVisible(aan)

    def isVisible(self) -> bool:  # noqa: N802
        return any(k.isVisible() for k in self.knoppen)


class PadVak(QFrame):
    """The path in the title bar: as wide as its folder names (the rest of the bar stays bar: drag it to move the
    window), with a few px to click next to them to type a path."""

    def sizeHint(self) -> QSize:  # noqa: N802
        lay = self.layout()
        breed = sum(lay.itemAt(i).sizeHint().width() for i in range(lay.count())) if lay is not None else 0
        # vul_balk_kruimels keeps 2 px per folder name spare: without them a bar that gives the path exactly this
        # width (a narrow window, where the search field shrinks first) would shorten the last name to 'H…e'.
        namen = sum(1 for i in range(lay.count()) if lay.itemAt(i).widget() is not None
                    and lay.itemAt(i).widget().objectName() == "kruimel") if lay is not None else 0
        return QSize(breed + px(24) + 2 * namen, px(26))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(px(60), px(26))


def leeg_plaatje(icoon: str, map_: bool, dpr: float = 1.0) -> QPixmap:
    """Het plaatje boven 'Deze map is leeg': een zachte cirkel met een grote map (of een prullenbak, een vergrootglas)."""
    maat = px(120)
    pm = QPixmap(int(maat * dpr), int(maat * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(K["accent_zacht"]))
    p.drawEllipse(QRectF(0, 0, maat, maat))
    if map_:
        r = QRectF(0, 0, maat * 0.52, maat * 0.41)
        r.moveCenter(QRectF(0, 0, maat, maat).center())
        teken_map(p, r)
    else:
        m = maat * 0.42
        beeld = lijn_pixmap(icoon, QColor(K["accent"]), int(m * dpr), 2.0)
        p.drawPixmap(QRectF((maat - m) / 2, (maat - m) / 2, m, m), beeld, QRectF(beeld.rect()))
    p.end()
    return pm


class Bestanden(Navigeren, Tabs, Finding, Bewerken, MoveCopy, Computer, Schijven, Zoom, RepairsNames, Venster):
    def __init__(self, start: Path | None = None, kies: Path | None = None):
        rechts_w = QWidget()
        super().__init__(t("Bestanden", "Files"), inhoud=rechts_w, maat=(1120, 740), minimum=(940, 560),
                         titlebar=True)
        self.setStyleSheet(stijl())
        self.terug_lijst: list[Path] = []
        self.vooruit_lijst: list[Path] = []
        self.huidig = thuis()
        self._for_you: tuple = (0.0, [])   # see keep_in_sight
        self.in_prullenbak = False
        self.klus: Klus | None = None
        self.sluit_na_klus = False
        self.laatst_weg: list[tuple[Path, Path]] = []
        self.last_job = None   # the last move or copy, for Undo (bugos_files_move)
        self.in_computer = False                 # de pagina 'Deze computer' staat open
        self.in_drive = False                    # a level of Files is open: System drive, Programs or App data
        self.drive_level = DRIVE                 # which: System drive, a level of Programs (bugos_files_programs) or
                                                 # App data (bugos_files_appdata.APPDATA)
        self.drive_apps = {}                     # tile path -> the app behind it (Store apps, System apps)
        self.lijst_schijven: list[Schijf] = []   # USB-sticks en andere schijven
        self.reader = Reader(self)               # for not_answering (bugos_files_rows)
        self.bezig: set[str] = set()             # schijven die nu open of dicht gaan
        self.ruimte: dict[str, int] | None = None  # hoe groot Afbeeldingen, Video's, ... zijn (geteld)
        self.ruimte_tijd = 0.0
        # Het tellen van 'Wat de meeste ruimte inneemt' (en de gekleurde balk) loopt op de achtergrond, met een
        # eigen stopknop per telling: zie bugos_files_computer (Computer.tel_grootste).
        self.tellen_bezig = False
        self.grootste = None              # (regels, apps) van de laatste hele telling; None: nog niet geteld
        self.grootste_tijd = -1e9         # wanneer (time.monotonic), voor 'opnieuw na 10 minuten'
        self.grootste_bezig = False       # er loopt nu een telling
        self.grootste_teller = None       # die telling (GrootsteTeller), om hem te kunnen stoppen
        self.grootste_fout = False        # de laatste telling ging mis (dan een zin in plaats van een lijst)

        # --- links: plekken, USB-sticks en de prullenbak (de zijbalk komt van de schil)
        self.zijbalk = self.nav
        self.zijbalk.setItemDelegate(ZijbalkTekenaar(self.zijbalk))   # the size of each drive at the right
        self.zijbalk.itemClicked.connect(self.zijbalk_klik)
        # Ook met Enter (toetsenbord) (U511). KDE's 'enkele klik opent' geeft bij een klik óók itemActivated: dan maar één keer.
        self.zijbalk.itemActivated.connect(lambda it: None if self._net_geklikt(it) else self.zijbalk_klik(it))
        self.zijbalk.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.zijbalk.customContextMenuRequested.connect(self.zijbalk_menu)
        # Drop files on a place in the sidebar (Home, Documents, a pinned folder, a drive), like Windows. Only on the
        # viewport, with our own filter: the list itself must never move its rows around (bugos_files_move).
        self.zijbalk.viewport().setAcceptDrops(True)
        self.zijbalk.viewport().installEventFilter(self)
        # At the bottom: Storage (your drives, how the space is used and what takes up the most: the page that was
        # called 'This computer') and the trash.
        self.bak_lijst = Zijbalk()
        self.bak_lijst.voeg_toe("lijn:taart", t("Opslag", "Storage"), "computer").setToolTip(
            t("Je schijven, hoeveel ruimte er vrij is en wat de meeste ruimte inneemt",
              "Your drives, how much space is free and what takes up the most space"))
        self.bak_lijst.voeg_toe("lijn:prullenbak", t("Prullenbak", "Trash"), "prullenbak")
        self.bak_lijst.setFixedHeight(2 * (px(34) + 2) + 14)
        self.bak_lijst.itemClicked.connect(self.onder_klik)
        self.bak_lijst.itemActivated.connect(lambda it: None if self._net_geklikt(it) else self.onder_klik(it))   # (U511)
        self.bak_lijst.itemClicked.connect(self._geklikt)
        self.zijbalk.itemClicked.connect(self._geklikt)
        self.bak_lijst.viewport().installEventFilter(self)   # (a middle click)
        self.onder.addWidget(self.bak_lijst)

        # --- The title bar of the window (canvas step 3): Back, Forward and the path on the left, the search field
        # in the middle, the buttons that matter here and the view on the right, the window buttons. No ≡: what it
        # had is in the menu of the empty area (right-click) and has its shortcut. Under it the sidebar and the
        # tiles; at the bottom a thin status line ("6 items · 1 selected", the free space).
        HOOGTE = px(26)   # the controls in the bar
        rechts = QVBoxLayout(rechts_w)
        rechts.setContentsMargins(20, 12, 20, 8)
        rechts.setSpacing(8)
        bar = self.titlebar
        bar.set_window_button_gap(4)   # (step 3 lays this bar out with a 4 px gap, also between the window buttons)
        self.terug_knop = bar.add_back(self.terug)
        self.vooruit_knop = bar.add_forward(self.vooruit)
        self.pad_vak = PadVak()
        self.pad_vak.setObjectName("pad")
        self.pad_vak.setFixedHeight(HOOGTE)
        self.pad_vak.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.pad_vak.installEventFilter(self)   # a click next to the folder names: type a path
        self.pad_lay = QHBoxLayout(self.pad_vak)
        self.pad_lay.setContentsMargins(0, 0, 0, 0)
        self.pad_lay.setSpacing(0)
        # The folder names start 12 px after Forward (canvas: 4 + 8), each crumb has px(4) of padding of its own.
        bar.add_left(self.pad_vak, px(8) - TitleCrumb.PAD, fill=True)
        bar.left_zone.installEventFilter(self)   # another width: make the path fit again (U272)
        # Trash and Storage have no path: their name in the bar instead, in the path's place (no room of its own
        # before it), its text where the first folder name's text starts, so the name does not jump.
        self.titel = TitleLabel("")
        self.titel.margin_left = TitleCrumb.PAD
        self.titel.hide()
        bar.add_left(self.titel)
        # Typing a path, like the address bar of the Windows Explorer: Ctrl+L, Alt+D or a click on the empty part of
        # the path. Enter goes there, Esc (or clicking elsewhere) puts the path back (Navigeren.start_path_edit).
        self.pad_invoer = QLineEdit()
        self.pad_invoer.setObjectName("pad_invoer")
        self.pad_invoer.setFixedHeight(HOOGTE)
        self.pad_invoer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.pad_invoer.setAccessibleName(t("Adres", "Address"))
        self.pad_invoer.setPlaceholderText(t("Typ een map, bijvoorbeeld ~/Documenten", "Type a folder, for example ~/Documents"))
        self.pad_invoer.returnPressed.connect(self.finish_path_edit)
        self.pad_invoer.installEventFilter(self)
        self.pad_invoer.hide()
        self.stijl_pad_invoer()
        bar.add_left(self.pad_invoer, px(8), fill=True)
        self.zoek = bar.set_search(t("Zoek in deze map", "Search this folder"), 320)
        self.zoek.textChanged.connect(self.zoeken)
        self.new_tab_button = bar.add_action("plus", t("Nieuw tabblad (Ctrl+T)", "New tab (Ctrl+T)"), self.new_tab)
        self.new_tab_button.setObjectName("new_tab")
        # Buttons that only show when they mean something here (Paste, Empty trash, Safely remove), then the view.
        self.plak_knop = bar.add_action(GLYPHS["plak"], t("Plakken", "Paste"), self.plak)
        self.plak_knop.setToolTip(t("Plakken: zet hier neer wat je hebt gekopieerd of geknipt",
                                    "Paste: put what you copied or cut here"))
        self.uitwerp_knop = bar.add_action(GLYPHS["uitwerpen"], t("Veilig verwijderen", "Safely remove"),
                                           self.uitwerpen_hier)
        self.leeg_knop = bar.add_action(GLYPHS["prullenbak"], t("Prullenbak leegmaken", "Empty trash"), self.leegmaken)
        self.balk_knoppen = (self.leeg_knop, self.plak_knop, self.uitwerp_knop)
        for k in self.balk_knoppen:
            k.setObjectName("balkknop")
            k.hide()
        # Tiles, a list (like the details view of Windows) or columns (like the Finder on a Mac). Tiles are the
        # default.
        self.modus = lees_weergave()
        tegels_tip, kolommen_tip = kolom_uitleg()
        knoppen = []
        for naam, tip in zip(WEERGAVE_KNOPPEN, (tegels_tip, details_uitleg(), kolommen_tip)):
            k = bar.add_action(GLYPHS[naam], tip, lambda n=naam: self.zet_weergave(n), checkable=True)
            k.setObjectName("weergave")
            k.glyph_px = 13
            knoppen.append(k)
        self.weergave_keuze = WeergaveKeuze(knoppen)
        self.weergave_keuze.zet(WEERGAVE_KNOPPEN.index(self.modus))

        # The status line at the bottom: "8 items · 1 selected" on the left, the free space on the right.
        self.status = label("", "", wrap=False)
        self.status_lay.addWidget(self.status, 1)
        self.vrij = label("", "", wrap=False)
        self.status_lay.addWidget(self.vrij)

        self.melding = Melding()
        rechts.addWidget(self.tabs_setup())   # (bugos_files_tabs)
        rechts.addWidget(self.melding)
        rechts.addWidget(self.make_damaged_line())   # "2 items here have a damaged name and are not shown" (bugos_files_names)
        self.damaged.changed.connect(self.ververs_staat)

        rechts.addWidget(self.find_setup())   # the filter buttons: All, Archives, Programs, ... (bugos_files_find)

        # het model: de echte bestanden op de schijf
        # (with one extra folder in the home folder: App data, see bugos_files_appdata)
        self.model = AppDataProxy(QFileSystemModel(self), self)
        self.model.setReadOnly(True)
        self.verborgen = False
        self.sorteer = Sorteerder()
        self.sorteer.setSourceModel(self.model)
        self.sorteer.setDynamicSortFilter(True)
        self.sorteer.sort(0)
        self.bak_model = QStandardItemModel(self)
        self.drive_model = QStandardItemModel(self)   # the System drive level (Navigeren.open_drive)

        self.voorbeelden = Voorbeelden()
        self.lijst = DragList()   # drags with one icon and a count (bugos_files_drag)
        self.lijst.setAccessibleName(t("Bestanden en mappen", "Files and folders"))
        self.lijst.setObjectName("tegels")
        self.lijst.setViewMode(QListView.ViewMode.IconMode)
        self.lijst.setResizeMode(QListView.ResizeMode.Adjust)
        self.lijst.setMovement(QListView.Movement.Static)
        self.lijst.setUniformItemSizes(True)
        self.lijst.setGridSize(TegelTekenaar.maat())
        self.lijst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lijst.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.lijst.setDragEnabled(True)
        self.lijst.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.lijst.viewport().setAcceptDrops(True)  # loslaten vangen we zelf op (zie eventFilter)
        self.lijst.viewport().installEventFilter(self)
        self.lijst.setMouseTracking(True)
        self.lijst.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        # Users and Programs carry their sign on the folder, like Documents (bugos_files_drive).
        self.lijst.setItemDelegate(TegelTekenaar(self.voorbeelden, {**drive_icons(), **bijzondere_mappen()}))
        # Het menu onder de rechtermuisknop: met de muis bij het loslaten (RechtsKlik, C-01), met het toetsenbord
        # (de Menu-toets) via Qt's eigen contextmenu-sein.
        self.lijst.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.lijst.customContextMenuRequested.connect(lambda punt: self.menu(punt, toetsenbord=True))
        self.rechts_klik = RechtsKlik(self, self._rechts_geklikt)
        self.rechts_klik.volg(self.lijst.viewport())
        self.lijst.activated.connect(self.geactiveerd)
        self.lijst.pressed.connect(self._muis_gedrukt)
        self.lijst.clicked.connect(self._muis_gedrukt)   # ook bij loslaten: een trage Ctrl+klik (U528)
        self.voorbeelden.bijgewerkt.connect(self.lijst.viewport().update)

        # The columns: the same model, and every action through the same code (weergave(), gekozen()).
        self.kolommen = Kolommen(self.voorbeelden)
        self.kolommen.setModel(self.sorteer)
        self.kolommen.selectionModel().selectionChanged.connect(lambda *_: self.ververs_staat())
        self.kolommen.activated.connect(self.geactiveerd)
        self.kolommen.pressed.connect(self._muis_gedrukt)
        self.kolommen.clicked.connect(self._muis_gedrukt)
        self.kolommen.menu_gevraagd.connect(lambda punt: self.menu(punt))
        self.kolommen.map_gekozen.connect(self.kolom_map)
        self.model.directoryLoaded.connect(lambda _p: self.kolommen.folder_read())

        # The list (details): the same model, and every action through the same code, like the columns.
        self.details = Details(self.voorbeelden)
        self.details.setModel(self.sorteer)
        self.details.selectionModel().selectionChanged.connect(lambda *_: self.ververs_staat())
        self.details.activated.connect(self.geactiveerd)
        self.details.pressed.connect(self._muis_gedrukt)
        self.details.clicked.connect(self._muis_gedrukt)
        self.details.customContextMenuRequested.connect(lambda punt: self.menu(punt, toetsenbord=True))
        self.details.sorteer_gevraagd.connect(self.sorteer_kolom)
        self.rechts_klik.volg(self.details.viewport())
        self.details.viewport().installEventFilter(self)   # dropping files on it (see eventFilter)
        # Zoom (Ctrl + mouse wheel, Ctrl+Plus/Minus/0 and the slider at the bottom right): bugos_files_zoom.
        self.zoom_setup()
        self.model.directoryLoaded.connect(lambda _p: (self.look_names(soon=True), self.ververs_staat()))
        self.model.directoryLoaded.connect(self.look_if_there, Qt.ConnectionType.QueuedConnection)
        self.model.directoryLoaded.connect(self.keep_in_sight, Qt.ConnectionType.QueuedConnection)
        self.model.directoryLoaded.connect(lambda _p: self.count_kinds())
        for changed in (self.model.rowsInserted, self.model.rowsRemoved, self.model.modelReset):
            changed.connect(lambda *_: self._count_soon.start())
        self.model.folders.slow.connect(self.ververs_staat)
        self.model.not_for_qt.connect(lambda p: self.ga_naar(Path(p)), Qt.ConnectionType.QueuedConnection)
        self.sorteer.rowsInserted.connect(lambda *_: self.ververs_staat())
        self.sorteer.rowsRemoved.connect(lambda *_: self.ververs_staat())
        self.sorteer.layoutChanged.connect(lambda *_: self.ververs_staat())

        self.leeg = QWidget()
        ll = QVBoxLayout(self.leeg)
        ll.addStretch(1)
        self.leeg_beeld = QLabel()
        self.leeg_beeld.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.leeg_beeld.setContentsMargins(0, 0, 0, px(8))
        self.leeg_kop = label("", "kop2")
        self.leeg_kop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.leeg_sub = label("", "sub")
        self.leeg_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for w in (self.leeg_beeld, self.leeg_kop, self.leeg_sub):
            ll.addWidget(w)
        ll.addSpacing(px(10))
        # In een lege map meteen iets om te doen (zoals de lege staat in Windows: niet alleen een zin).
        self.leeg_nieuw = Knop(t("Nieuwe map", "New folder"), "rand", "lijn:map-plus")
        self.leeg_nieuw.clicked.connect(self.nieuwe_map)
        ll.addWidget(self.leeg_nieuw, 0, Qt.AlignmentFlag.AlignHCenter)
        self.leeg_herstel = Knop("", "rand", "lijn:potlood")   # in its place when all the names here are damaged
        self.leeg_herstel.clicked.connect(self.repair_names)
        ll.addWidget(self.leeg_herstel, 0, Qt.AlignmentFlag.AlignHCenter)
        self.leeg.setAcceptDrops(True)  # "Sleep er iets naartoe": dat moet dan ook werken
        self.leeg.installEventFilter(self)
        # Ook in een lege map een menu (Nieuwe map, Nieuw tekstbestand, Plakken): daar staan geen tegels, dus het
        # 'lege' vlak krijgt zelf een rechtermuisknop (C-01).
        self.rechts_klik.volg(self.leeg)
        # Het lege vlak kan de focus krijgen (met een klik, of na een vraag: focus_terug), anders viel die op de
        # knop 'Thuis' in het pad (C-08). Met Tab gaat er niemand naartoe: er valt niets te kiezen.
        self.leeg.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        ll.addStretch(2)
        self.computer = QScrollArea()
        self.computer.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.computer.setFrameShape(QFrame.Shape.NoFrame)
        self.computer.setWidgetResizable(True)
        self.computer.viewport().setAutoFillBackground(False)
        binnen = QWidget()
        binnen.setObjectName("computer_binnen")
        self.computer_lay = QVBoxLayout(binnen)
        self.computer_lay.setContentsMargins(4, 4, 4, 4)
        self.computer_lay.setSpacing(14)
        self.computer.setWidget(binnen)
        self.stapel = QStackedWidget()
        self.stapel.addWidget(self.lijst)
        self.stapel.addWidget(self.kolommen)
        self.stapel.addWidget(self.details)
        self.stapel.addWidget(self.leeg)
        self.stapel.addWidget(self.computer)
        rechts.addWidget(self.stapel, 1)

        # zweeft onderin zodra je iets kiest
        self.keuzebalk = ActieBalk(self)
        self.keuzebalk.knop("openen", "openen", t("Openen", "Open"), self.openen)
        self.keuzebalk.knop("kopieer", "kopieer", t("Kopiëren", "Copy"), self.kopieer)
        self.keuzebalk.knop("knip", "schaar", t("Knippen", "Cut"), self.knip)
        self.keuzebalk.knop("naam", "potlood", t("Naam wijzigen", "Rename"), self.hernoem)
        self.keuzebalk.knop("weg", "prullenbak", t("Weggooien", "Delete"), self.weggooien)
        self.keuzebalk.knop("terugzetten", "terug", t("Zet terug", "Restore"), self.zet_terug)
        self.keuzebalk.klaar()
        self.keuzebalk.gesloten.connect(lambda: self.weergave().clearSelection())
        QApplication.clipboard().dataChanged.connect(self.ververs_plak)

        # sneltoetsen, net als in Windows
        for toets, actie in (
            (QKeySequence.StandardKey.Copy, self.kopieer), (QKeySequence.StandardKey.Cut, self.knip),
            (QKeySequence.StandardKey.Paste, self.plak), (QKeySequence.StandardKey.Delete, self.weggooien),
            (QKeySequence.StandardKey.Find, self.zoek.setFocus), (QKeySequence.StandardKey.Refresh, self.ververs),
            (QKeySequence("F2"), self.hernoem), (QKeySequence("Backspace"), self.terug),
            (QKeySequence("Alt+Left"), self.terug), (QKeySequence("Alt+Right"), self.vooruit),
            (QKeySequence("Alt+Up"), self.omhoog), (QKeySequence("Ctrl+Shift+N"), self.nieuwe_map),
            (QKeySequence("Ctrl+H"), self.wissel_verborgen),
            # Like the Windows Explorer: type a path (Ctrl+L, Alt+D), Properties (Alt+Enter), a new window (Ctrl+N).
            (QKeySequence("Ctrl+L"), self.start_path_edit), (QKeySequence("Alt+D"), self.start_path_edit),
            (QKeySequence("Alt+Return"), self.eigenschappen), (QKeySequence("Alt+Enter"), self.eigenschappen),
            (QKeySequence("Ctrl+N"), self.nieuw_venster),
            # Undo the last delete, move or copy (Ctrl+Z), like Windows. In a text field Ctrl+Z stays its own.
            (QKeySequence.StandardKey.Undo, self.ongedaan),
        ):
            sc = QShortcut(QKeySequence(toets), self)
            sc.activated.connect(lambda f=actie: f())
        wis = QShortcut(QKeySequence("Escape"), self)
        wis.activated.connect(self.escape)

        self.apparaten = DriveWatch(self, schijven, self.vul_zijbalk)
        self.vul_zijbalk()
        if start and drive_of(start):
            self.ga_naar(thuis(), geschiedenis=False)   # (there until that drive answers)
        self.ga_naar(start or thuis(), geschiedenis=False)
        self.stapel.currentWidget().setFocus()   # (else the keyboard is in the sidebar; Qt gives it to the files when they are there)
        if kies:
            QTimer.singleShot(400, lambda: self.choose_soon(kies))

    def thema_veranderd(self) -> None:
        # Het eigen stijlblad opnieuw maken bij een wissel van licht/donker (A-03; bugos_ui.zet_thema). De tegels
        # tekenen zichzelf met K, die volgen vanzelf.
        self.setStyleSheet(stijl())
        self.stijl_pad_invoer()
        self.zoom_balk.setStyleSheet(ZoomControl.stijl())
        self.kinds.setStyleSheet(find_style())

    def stijl_pad_invoer(self) -> None:
        """The field to type a path in looks like the search field of the title bar: 26 px, 12.5 px text."""
        f = TitleSearch.typed_font()
        self.pad_invoer.setFont(f)
        self.pad_invoer.setStyleSheet(
            f"QLineEdit#pad_invoer {{ background: {TitleSearch.field_colour()}; border: 1px solid {K['rand']}; "
            f"border-radius: {px(6)}px; padding: 0 {px(9)}px; font-size: {f.pixelSize()}px; color: {K['tekst']}; }}"
            f"QLineEdit#pad_invoer:focus {{ border: 2px solid {K['accent']}; padding: 0 {px(9) - 1}px; }}")

    def nieuw_venster(self) -> None:
        """Ctrl+N: another Files window on the same folder, like Windows."""
        self.open_in_windows([self.here if self.in_folder else thuis()])

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.zoom_thumbnails()   # now the screen (and its pixel ratio) is known

    # ----------------------------------------------------------- inhoud
    def ververs_staat(self) -> None:
        # Tiles or columns: only in a folder (the trash and This computer have their own view).
        self.weergave_keuze.setVisible(self.in_folder)
        if not self.in_folder:
            self.kinds.hide()
        self.zoom_follow_view()
        if self.in_computer:
            # Vroeger stond hier 'Niets aangesloten' direct onder de titel: dat las als 'deze computer heeft niets'
            # (C-09a). Of er een USB-stick in zit, zegt nu alleen het kopje 'USB-sticks en schijven' onderaan; hier
            # alleen iets als er wel iets aangesloten is.
            n = len(self.lijst_schijven)
            self.status.setText(t(f"{n} USB-stick of schijf aangesloten" if n == 1 else
                                  f"{n} USB-sticks of schijven aangesloten",
                                  f"{n} USB stick or drive connected" if n == 1 else
                                  f"{n} USB sticks or drives connected") if n else "")
            self.vrij.setText("")
            self.stapel.setCurrentWidget(self.computer)
            self.show_damaged(False)
            self.keuzebalk.toon(0)
            self.plaats_keuzebalk()
            return
        model = self.lijst.model()
        if model is None:
            return
        aantal = model.rowCount(self.lijst.rootIndex())
        damaged = self.damaged.count(self.huidig) if self.in_folder else 0   # files that the model leaves out without a word (B479)
        chosen = self.gekozen()
        gekozen = len(chosen)
        loading = self.in_folder and self.model.folders.loading(self.huidig)
        slow = loading and self.model.folders.loading(self.huidig, slow=True)
        soort = ""
        if aantal == 0 and (slow or not self.in_folder or self.damaged.known() and not loading):
            soort = "map"
            if slow:
                soort = "wait"
                ic, kop, sub = "klok", waiting_text(), ""
            elif self.in_prullenbak:
                soort = "bak"
                ic, kop, sub = "prullenbak", t("De prullenbak is leeg", "The trash is empty"), \
                    t("Wat je weggooit, komt eerst hier. Je kunt het terugzetten.", "What you delete comes here first. You can restore it.")
            elif self.in_drive:
                soort = "drive"   # a level of Programs with nothing in it: no folder to drop in or make things in
                ic, kop, sub = "map", t("Deze map is leeg", "This folder is empty"), ""
            elif self.sorteer.zoek:
                soort = "zoek"
                ic, kop, sub = "zoek", t("Niks gevonden", "Nothing found"), \
                    t(f"Er staat niks met '{self.zoek.text()}' in deze map.", f"Nothing with '{self.zoek.text()}' in this folder.")
            elif damaged:
                soort = "names"
                ic, kop, sub = "map", damaged_text(damaged), ""
                self.leeg_herstel.setText(repair_text(damaged))
            else:
                ic, kop, sub = "map", t("Deze map is leeg", "This folder is empty"), \
                    t("Sleep er iets naartoe, of maak een nieuwe map.", "Drag something here, or make a new folder.")
            self.leeg_beeld.setPixmap(leeg_plaatje(ic, ic == "map", self.devicePixelRatioF()))
            self.leeg_nieuw.setVisible(soort == "map" and allowed(self.huidig, os.W_OK))
            self.leeg_herstel.setVisible(soort == "names" and can_repair(self.huidig))
            self.leeg_kop.setText(kop)
            self.leeg_sub.setText(sub)
            self.leeg_sub.setVisible(bool(sub))
            self.stapel.setCurrentWidget(self.leeg)
        else:
            self.stapel.setCurrentWidget(self.weergave())
        self.show_damaged(self.in_folder and soort != "names")
        if self.weergave() is self.kolommen:
            # The items that what you chose is one of; else those of the folder in the path at the top.
            folder = chosen[0].parent if chosen else self.here
            aantal = model.rowCount(self.sorteer.mapFromSource(self.model.index(str(folder))))
            damaged, loading = self.damaged.count(folder), self.model.folders.loading(folder)
        items = aantal + (0 if self.sorteer.zoek else damaged)
        delen = [] if loading else [t("1 item", "1 item") if items == 1 else t("{n} items", "{n} items").format(n=items)]
        if gekozen:
            delen.append(t(f"{gekozen} gekozen", f"{gekozen} selected"))
        self.vrij.setText("")
        if self.in_drive:
            vrij = mooie_maat(eigen_ruimte()[1])   # the same number as the sidebar's tip on System drive
            self.vrij.setText(t(f"Nog {vrij} vrij", f"{vrij} free"))
        elif not self.in_prullenbak:
            hier = schijf_van(self.here, self.lijst_schijven)
            vrij = mooie_maat(hier.vrij) if hier and hier.vrij is not None else vrije_ruimte(self.here)
            if vrij:
                self.vrij.setText(t(f"Nog {vrij} vrij", f"{vrij} free"))
        self.status.setText("  ·  ".join(delen))
        self.leeg_knop.setEnabled(aantal > 0)
        if self.in_prullenbak:
            knoppen = {"terugzetten"}
        elif self.in_drive:
            knoppen = {"openen"}   # a view of the drive: these folders are not copied, renamed or deleted from here
        else:
            knoppen = {"openen", "kopieer", "knip", "weg"} | ({"naam"} if gekozen == 1 else set())
        self.keuzebalk.toon(gekozen, knoppen)
        self.plaats_keuzebalk()

    def plaats_keuzebalk(self) -> None:
        """In the middle at the bottom; every view makes room for it, so that it never covers a file."""
        balk = self.keuzebalk
        onder = balk.sizeHint().height() + 28 if not balk.isHidden() else 0
        for view in (self.lijst, self.kolommen):
            if view.viewportMargins().bottom() != onder:
                view.setViewportMargins(0, 0, 0, onder)
        self.details.zet_onder(onder)
        balk.plaats(QRect(self.stapel.mapTo(self, QPoint(0, 0)), self.stapel.size()))

    def closeEvent(self, e) -> None:  # noqa: N802
        if self.bezig:
            # Een schijf wordt klaargemaakt, gewist, hernoemd of gerepareerd: niet halverwege afbreken (U207).
            self.sluit_na_klus = True
            self.melding.toon(t("Even wachten: de schijf is nog bezig. Haal hem er niet uit; daarna gaat het venster "
                                "vanzelf dicht.", "One moment: the drive is still busy. Do not unplug it; the window "
                                "closes by itself afterwards."), seconden=0)
            e.ignore()
            return
        if self.klus and self.klus.isRunning():
            # Nooit midden in het kopiëren stoppen: wacht tot het klaar is en sluit dan vanzelf.
            self.sluit_na_klus = True
            self.melding.toon(t("Even wachten: er loopt nog iets (kopiëren of weggooien). Daarna gaat het venster vanzelf dicht.",
                                "One moment: something is still busy (copying or deleting). The window closes by itself afterwards."),
                              seconden=0)
            e.ignore()
            return
        self.apparaten.stop()
        self.voorbeelden.stop()
        self.kolommen.voorbeeld.pictures.close()
        self.stop_tellen()   # het tellen van dit venster stoppen (andere vensters tellen gewoon door)
        QThreadPool.globalInstance().waitForDone(2000)
        laat_klembord_los()
        super().closeEvent(e)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        # Smal venster (of grote letters): de knoppen bovenin alleen met hun pictogram (de naam als tip), anders
        # schoof de zoekbalk over het pad en viel 'Veilig verwijderen' half weg (U398).
        if hasattr(self, "leeg_knop"):
            self.pas_knoppen()
        if hasattr(self, "keuzebalk"):
            self.plaats_keuzebalk()

    def pas_knoppen(self) -> None:
        """The buttons at the top are icons with their name as a tip and for the screen reader (canvas step 3), so
        nothing has to be fitted any more; the bar lays itself out again. In a small window with large letters the path needs the
        place of 'New tab' (Ctrl+T and the menu of the folder do the same)."""
        self.new_tab_button.setVisible(self.width() >= px(520))
        self.titlebar.updateGeometry()

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.WindowActivate:
            self.ververs_plak()  # er kan in een ander programma iets gekopieerd zijn
            self.look_if_there()
        elif e.type() == getattr(QEvent.Type, "DevicePixelRatioChange", None) and hasattr(self, "zoom_balk"):
            self.zoom_thumbnails()   # moved to a screen with another scale (HiDPI): thumbnails of the right size
        return super().event(e)

    def eventFilter(self, ding, e) -> bool:  # noqa: N802
        if ding is getattr(getattr(self, "titlebar", None), "left_zone", None) and e.type() == QEvent.Type.Resize \
                and hasattr(self, "huidig"):
            QTimer.singleShot(0, self.pad_passend)
            return False
        if ding is getattr(self, "pad_vak", None) and e.type() == QEvent.Type.MouseButtonPress \
                and e.button() == Qt.MouseButton.LeftButton:
            self.start_path_edit()   # a click next to the folder names: type a path, like Windows
            return True
        if ding is getattr(self, "pad_invoer", None) and e.type() == QEvent.Type.FocusOut:
            QTimer.singleShot(0, self.cancel_path_edit)
            return False
        if ding is getattr(self, "pad_invoer", None) and e.type() == QEvent.Type.KeyPress \
                and e.key() == Qt.Key.Key_Escape:
            self.cancel_path_edit()
            return True
        if e.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) and e.button() == Qt.MouseButton.MiddleButton:
            place = self.place_under(ding, e.position().toPoint())
            if place is not None:     # (the view gets neither: with the press alone it would go on choosing)
                if e.type() == QEvent.Type.MouseButtonRelease:
                    self.new_tab(place, show=False)
                return True
        drag = e.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.DragLeave, QEvent.Type.Drop)
        sidebar = getattr(self, "zijbalk", None)
        if drag and sidebar is not None and ding is sidebar.viewport():
            return self.drag_over_sidebar(e)   # a place in the sidebar as a drop target (bugos_files_move)
        if drag and ding.objectName() == "kruimel" and ding.parent() is getattr(self, "pad_vak", None):
            return self.drag_over_crumb(e, ding)   # a piece of the path at the top as a drop target
        if drag and ding is getattr(self, "tab_bar", None):
            return self.drag_over_tabs(e)
        if e.type() == QEvent.Type.DragLeave and ding in (self.lijst.viewport(), self.details.viewport()):
            self.highlight_tile(self.lijst if ding is self.lijst.viewport() else self.details, None)
            return False
        if e.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop) and \
                ding in (self.lijst.viewport(), self.details.viewport(), self.leeg):
            if self.slepen(e, ding):
                return True
            if e.type() != QEvent.Type.DragMove:
                e.ignore()
                return True
        return super().eventFilter(ding, e)

    def place_under(self, widget, spot: QPoint) -> Path | None:
        """The folder that a middle click here opens in a new tab: a tile or a row, a place in the sidebar, a piece of the path."""
        for view in (self.lijst, self.details):
            if widget is view.viewport():
                index = view.indexAt(spot)
                index = index.siblingAtColumn(0) if index.isValid() else index
                path = index.data(PAD_ROL) if index.isValid() and not self.in_prullenbak else None
                return Path(path) if path and (is_drive_level(path) or is_appdata(path) or is_folder(path)) else None
        for bar in (self.zijbalk, self.bak_lijst):
            if widget is bar.viewport():
                return self.sidebar_place(bar.itemAt(spot))
        if widget.objectName() == "kruimel" and widget.property("pad"):
            return Path(widget.property("pad"))
        return None

    def ververs_plak(self) -> None:
        zichtbaar = self.in_folder and self.klembord_heeft_bestanden()
        if zichtbaar != (not self.plak_knop.isHidden()):
            self.plak_knop.setVisible(zichtbaar)
            self.pas_knoppen()   # een knop erbij of eraf: opnieuw kijken welke woorden passen (C-03)

    def escape(self) -> None:
        if not self.pad_invoer.isHidden():
            self.cancel_path_edit()
        elif self.zoek.text():
            self.zoek.clear()
        elif self.kinds.group and not self.gekozen():
            self.kinds.choose("")
        else:
            self.weergave().clearSelection()

    def zoeken(self, tekst: str) -> None:
        self.sorteer.zet_zoek(tekst)
        self.ververs_staat()

    def ververs(self) -> None:
        if self.in_prullenbak:
            self.open_prullenbak(geschiedenis=False)
            return
        if self.in_drive:
            self.ga_naar(self.drive_level, geschiedenis=False)   # the same level, filled again
            return
        self.voorbeelden.vergeet()
        self.model.folders.read_again()
        self.ga_naar(self.huidig, geschiedenis=False)

    def wissel_verborgen(self) -> None:
        self.verborgen = not self.verborgen
        self.sorteer.show_hidden(self.verborgen, str(self.here))
        self.look_names()
        self.count_kinds()
        self.ververs_staat()

    def onder_klik(self, item) -> None:
        """Storage or Trash, at the bottom of the sidebar."""
        if (item.data(Qt.ItemDataRole.UserRole) or "") == "computer":
            self.open_computer()
        else:
            self.open_prullenbak()

    def _muis_gedrukt(self, _index) -> None:
        import time as _tijd
        self._laatste_muis = _tijd.monotonic()

    def _geklikt(self, item) -> None:
        import time as _tijd
        self._klik = (id(item), _tijd.monotonic())

    def _net_geklikt(self, item) -> bool:
        """Kwam deze 'activated' van dezelfde muisklik (dan niet nog eens openen)?"""
        import time as _tijd
        vorige = getattr(self, "_klik", (None, 0.0))
        return vorige[0] == id(item) and _tijd.monotonic() - vorige[1] < 0.5

    def weergave(self):
        """The view that shows the folder now: the list or the columns (when chosen, in a folder) or the tiles (also
        always in the trash)."""
        if self.in_folder:
            modus = getattr(self, "modus", "tegels")
            if modus == "kolommen":
                return self.kolommen
            if modus == "details":
                return self.details
        return self.lijst

    def zet_weergave(self, weergave: str) -> None:
        """Tiles, list or columns (the three buttons at the top right); kept for the next window."""
        if weergave not in WEERGAVE_KNOPPEN:
            return
        self.modus = weergave
        bewaar_weergave(weergave)
        self.weergave_keuze.zet(WEERGAVE_KNOPPEN.index(weergave))
        self.zoom_follow_view()   # the slider shows this view's own size
        self.lijst.clearSelection()
        self.kolommen.clearSelection()
        self.details.clearSelection()
        self._kolom_pad = None
        self.bouw_pad()
        self.ververs_staat()
        self.weergave().setFocus()

    def kolom_map(self, map_: str) -> None:
        """In the columns the path at the top follows the folder you clicked into, like the Finder. A click on a
        piece of that path opens it (and the columns start there)."""
        pad = Path(map_)
        if self.weergave() is not self.kolommen or not zit_in(pad, self.huidig):
            return
        nieuw = None if pad == self.huidig else pad
        if nieuw != getattr(self, "_kolom_pad", None):
            self._kolom_pad = nieuw
            QTimer.singleShot(0, self, lambda: self.sorteer.leads_to(str(self.here)))   # (not while the columns are busy)
            self.bouw_pad()
            self.look_names()
            self.ververs_staat()

    def names_place(self) -> tuple[Path, bool, bool]:
        """The line about damaged names is about the folder in the path at the top (see RepairsNames)."""
        return self.here, self.verborgen, False

    def names_repaired(self, job, error: str) -> None:
        if job.placed:
            self.last_job, self.laatst_weg = JobRecord(True, list(job.placed)), []   # Undo is about this from now on
        super().names_repaired(job, error)
        if self.sluit_na_klus:
            self.sluit_na_klus = not job.achter and not job.gestopt   # else you can read what did not work
            if self.sluit_na_klus:
                QTimer.singleShot(0, self.close)

    def gekozen(self) -> list[Path]:
        sel = self.weergave().selectionModel()
        if sel is None or self.in_computer:
            return []
        # Alleen de eerste kolom, en elk pad één keer: Ctrl+A kiest ook naam/grootte/soort/datum, en dan kwam elk
        # bestand er vier keer in (vier kopieën, 'niet gelukt' na weggooien) (U506).
        paden = [i.data(PAD_ROL) for i in sel.selectedIndexes() if i.column() == 0 and i.data(PAD_ROL)]
        # App data in the home folder is no folder on disk: it is opened, never copied, renamed or deleted.
        paden = [p for p in paden if not is_appdata(p)]
        if self.weergave() is self.kolommen:
            # Qt keeps the folders on the way chosen too (they are the path to the last column): only what is chosen
            # in the column of the current row counts, like the Finder. Otherwise Delete would take the folders along.
            huidig = self.kolommen.currentIndex().data(PAD_ROL)
            if huidig:
                kolom = os.path.dirname(huidig)
                paden = [p for p in paden if os.path.dirname(p) == kolom]
        return [Path(p) for p in dict.fromkeys(paden)]

    def selecteer(self, pad: Path) -> bool:
        """Choose this one, when it is in the list."""
        if not self.in_folder:
            return False
        # A delayed choice (after New folder / New text file) must not land in a folder you went to meanwhile.
        if not zit_in(pad.parent, self.huidig):   # (a shortcut is here, wherever it points to)
            return False
        if self.kinds.group and (is_folder(pad) or kind_of(pad.name).group != self.kinds.group):
            self.kinds.choose("")   # (it is something that the filter button leaves out)
        self.sorteer.leads_to(str(pad))
        idx = self.sorteer.mapFromSource(self.model.index(str(pad)))
        if self.weergave() is not self.kolommen and idx.parent() != self.lijst.rootIndex():
            return False   # (you went up meanwhile: it would be chosen where you do not see it)
        if idx.isValid():
            self.weergave().setCurrentIndex(idx)
            self.weergave().scrollTo(idx)
            self.chosen_for_you()
        return idx.isValid()

    def chosen_for_you(self) -> None:
        self._for_you = time.monotonic(), self.gekozen()

    def keep_in_sight(self, folder: str) -> None:
        """This folder was read. What was chosen for you while that was still going on can be off the screen by now: other files came in front of it.
        (Once: after that you may scroll.)"""
        when, chosen = self._for_you
        if not chosen or str(chosen[0].parent) != folder:
            return
        self._for_you = 0.0, []
        if time.monotonic() - when < 10 and self.gekozen() == chosen:
            view = self.weergave()
            for part in [view] if view is not self.kolommen else [view, *view.kolom_lijsten()]:
                if part is view or part.rootIndex() == view.currentIndex().parent():
                    part.scrollTo(view.currentIndex())

    def choose_soon(self, path: Path, tries: int = 30) -> None:
        """Choose this one as soon as it is in the list: you just made it, or gave it another name. Not when you chose something else meanwhile."""
        before = self.gekozen()

        def look(left: int) -> None:
            if self.gekozen() in ([], before) and not self.selecteer(path) and left:
                QTimer.singleShot(100, self, lambda: look(left - 1))

        look(tries)

    def geactiveerd(self, index) -> None:
        """Dubbelklik, Enter, of (met KDE's 'enkele klik') één klik."""
        if QApplication.keyboardModifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier) \
                and self._van_muis():
            return   # Ctrl/Shift+klik is kiezen, niet openen (zoals Dolphin) (U520)
        # Enter met meer dingen gekozen: alles openen, zoals de knop Openen (U523).
        sel = self.weergave().selectionModel()
        if sel is not None and sel.isSelected(index) and len(self.gekozen()) > 1:
            self.openen()
        else:
            self.openen(index)

    def _van_muis(self) -> bool:
        import time as _tijd
        return _tijd.monotonic() - getattr(self, "_laatste_muis", 0.0) < 0.5

    def open_with_prompt(self, pad: Path) -> bool:
        """True when the Open with chooser handled this file (opened it, or you cancelled)."""
        try:
            import bugos_open_with as ow
            mime = ow.mime_for(str(pad))
            if not ow.needs_prompt(mime):
                return False
            ow.choose(self, pad, mime)
            return True
        except Exception as e:  # noqa: BLE001  (the chooser must never stop a file from opening)
            print(f"bugos-files: open-with chooser: {e}", file=sys.stderr)
            return False

    def openen(self, index=None) -> None:
        if index is not None and is_appdata(index.data(PAD_ROL)):
            self.ga_naar(Path(index.data(PAD_ROL)))   # App data in the home folder (bugos_files_appdata)
            return
        paden = [Path(index.data(PAD_ROL))] if index is not None and index.data(PAD_ROL) else self.gekozen()
        if self.in_prullenbak:
            self.melding.toon(t("Zet het eerst terug om het te openen.", "Restore it first to open it."))
            return
        self._open(paden[:10])

    def _open(self, paden: list[Path]) -> None:
        away = self.not_answering(paden, self._open)
        nowhere = {pad: reason for pad in paden if pad not in away and (reason := why_nowhere(pad))}
        if nowhere:
            self.melding.toon(nowhere_text(list(nowhere.values())), "let_op")
        for pad in paden:
            if pad in nowhere or pad in away:
                continue
            if is_drive_level(pad):   # Programs and its levels (bugos_files_programs)
                self.ga_naar(pad)
                return
            app = self.drive_app(pad)
            if app is not None:   # an app of Store apps or System apps: its real folder
                self.open_location(app)
                return
            if is_folder(pad):
                self.ga_naar(pad)
                return
            # .exe/.msi naar bugos-exe, .deb/.rpm naar bugos-package, rechtstreeks: via kde-open weigerde KIO ze als
            # "uitvoerbaar bestand" en gebeurde er niets dan een KDE-foutmelding (D-01).
            opener = eigen_opener(pad)
            if opener is not None:
                if not start(opener, str(pad)):
                    self.melding.toon(t("Dit bestand openen lukte niet.", "Could not open this file."), "fout")
                continue
            # A new app for this kind of file since the last time (and no default you picked yourself): ask first,
            # like Windows ('How do you want to open this file?', bugos_open_with). Never in the way of opening.
            if len(paden) == 1 and self.open_with_prompt(pad):
                continue
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pad)))
