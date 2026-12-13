"""BugOS Bestanden: het venster zelf.

Jip-en-Janneke: hier wordt het venster opgebouwd (zijbalk, balk bovenin, tegels,
de knoppenbalk onderin en de sneltoetsen) en bijgehouden wat er te zien is.
Wat je in het venster kunt doen, staat in de andere bugos_files_*-stukjes:
navigeren, bewerken, Deze computer en schijven.
"""

from __future__ import annotations

import os
from pathlib import Path

from bugos_ui import (ActieBalk, K, Knop, Melding, Venster, Zijbalk, label, lijn_pixmap, px, ronde_knop,
                      start, t)
from bugos_drives import Schijf, mooie_maat
from bugos_files_plekken import PAD_ROL, bijzondere_mappen, schijf_van, thuis, vrije_ruimte, zit_in
from bugos_files_acties import Klus
from bugos_files_tegels import Sorteerder, TegelTekenaar, Voorbeelden, teken_map
from bugos_files_onderdelen import RechtsKlik, ZijbalkTekenaar, Zoekbalk, stijl
from bugos_files_navigeren import Navigeren
from bugos_files_bewerken import Bewerken, eigen_opener, laat_klembord_los
from bugos_files_move import MoveCopy
from bugos_files_computer import Computer
from bugos_files_kolommen import Kolommen, bewaar_weergave, kolom_uitleg, lees_weergave
from bugos_files_details import Details, details_uitleg
from bugos_files_schijven import Schijven
from bugos_files_zoom import Zoom, ZoomControl
from PySide6.QtCore import QDir, QEvent, QPoint, QRect, QRectF, QSize, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPainter, QPixmap, QShortcut, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileSystemModel, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QScrollArea,
    QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)


# ================================================================ venster ===

# The view buttons at the top right, in their order on screen: tiles, list, columns.
WEERGAVE_KNOPPEN = ("tegels", "details", "kolommen")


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


class Bestanden(Navigeren, Bewerken, MoveCopy, Computer, Schijven, Zoom, Venster):
    def __init__(self, start: Path | None = None, kies: Path | None = None):
        rechts_w = QWidget()
        super().__init__(t("Bestanden", "Files"), inhoud=rechts_w, maat=(1120, 740), minimum=(940, 560), kopbalk=True)
        self.setStyleSheet(stijl())
        self.terug_lijst: list[Path] = []
        self.vooruit_lijst: list[Path] = []
        self.huidig = thuis()
        self.in_prullenbak = False
        self.klus: Klus | None = None
        self.sluit_na_klus = False
        self.laatst_weg: list[tuple[Path, Path]] = []
        self.last_job = None   # the last move or copy, for Undo (bugos_files_move)
        self.in_computer = False                 # de pagina 'Deze computer' staat open
        self.lijst_schijven: list[Schijf] = []   # USB-sticks en andere schijven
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
        self.onder.addWidget(self.bak_lijst)

        # --- One top row over the whole window (step 3 design): ≡, back, forward and the path on the left, the
        # search field in the middle, the buttons that matter here on the right. Under it the sidebar and the
        # tiles; at the bottom a thin status line ("6 items · 1 selected", the free space).
        HOOGTE = 32   # the controls in the top row
        rechts = QVBoxLayout(rechts_w)
        rechts.setContentsMargins(20, 12, 20, 8)
        rechts.setSpacing(8)
        # Small round buttons without a surface until you point at them: calm next to the path.
        self.terug_knop = ronde_knop("links", t("Terug", "Back"), klein=True)
        self.vooruit_knop = ronde_knop("rechts", t("Vooruit", "Forward"), klein=True)
        self.terug_knop.clicked.connect(self.terug)
        self.vooruit_knop.clicked.connect(self.vooruit)
        for k in (self.terug_knop, self.vooruit_knop):
            k.setFixedSize(px(30), px(30))
            k.setIconSize(QSize(18, 18))
            self.kop_links.addWidget(k)
        self.kop_links.addSpacing(6)
        self.pad_vak = QFrame()
        self.pad_vak.setObjectName("pad")
        self.pad_vak.setFixedHeight(HOOGTE)
        # The path gets the room that is left (not what it would like): bouw_pad makes it fit (U272).
        self.pad_vak.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.pad_vak.setMinimumWidth(px(220))   # enough for 'Thuis › … › map'
        self.pad_vak.installEventFilter(self)   # another width: make the path fit again (U272)
        self.pad_lay = QHBoxLayout(self.pad_vak)
        self.pad_lay.setContentsMargins(0, 0, 0, 0)
        self.pad_lay.setSpacing(0)
        self.titel = label("", "kop3", wrap=False)
        self.kop_links.addWidget(self.pad_vak, 1)
        # Typing a path, like the address bar of the Windows Explorer: Ctrl+L, Alt+D or a click on the empty part of
        # the path. Enter goes there, Esc (or clicking elsewhere) puts the path back (Navigeren.start_path_edit).
        self.pad_invoer = QLineEdit()
        self.pad_invoer.setObjectName("pad_invoer")
        self.pad_invoer.setFixedHeight(HOOGTE)
        self.pad_invoer.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.pad_invoer.setAccessibleName(t("Adres", "Address"))
        self.pad_invoer.setPlaceholderText(t("Typ een map, bijvoorbeeld ~/Documenten", "Type a folder, for example ~/Documents"))
        self.pad_invoer.returnPressed.connect(self.finish_path_edit)
        self.pad_invoer.installEventFilter(self)
        self.pad_invoer.hide()
        self.kop_links.addWidget(self.pad_invoer, 1)
        self.kop_links.addWidget(self.titel, 1)
        self.zoek = Zoekbalk(t("Zoek in deze map", "Search this folder"))
        self.zoek.setFixedWidth(px(300))
        self.zoek.setMinimumHeight(HOOGTE)
        self.zoek.setMaximumHeight(HOOGTE)
        self.zoek.textChanged.connect(self.zoeken)
        self.kop_midden.addWidget(self.zoek)
        self.plak_knop = Knop(t("Plakken", "Paste"), "stil", "lijn:plak")
        self.plak_knop.setToolTip(t("Zet hier neer wat je hebt gekopieerd of geknipt", "Put what you copied or cut here"))
        self.plak_knop.clicked.connect(self.plak)
        self.nieuw_knop = Knop(t("Nieuwe map", "New folder"), "stil", "lijn:map-plus")
        self.nieuw_knop.clicked.connect(self.nieuwe_map)
        # Next to 'New folder': an empty text file, like New > Text document in Windows (C-02).
        self.tekst_knop = Knop(t("Nieuw tekstbestand", "New text file"), "stil", "lijn:document")
        self.tekst_knop.clicked.connect(self.nieuw_tekstbestand)
        self.uitwerp_knop = Knop(t("Veilig verwijderen", "Safely remove"), "stil", "lijn:uitwerpen")
        self.uitwerp_knop.clicked.connect(self.uitwerpen_hier)
        self.leeg_knop = Knop(t("Prullenbak leegmaken", "Empty trash"), "stil", "lijn:prullenbak")
        self.leeg_knop.clicked.connect(self.leegmaken)
        # The buttons at the top, in the order in which they keep their word when room gets short (C-03): 'Paste'
        # and 'Empty trash' say too little with only an icon, so they keep it longest. See pas_knoppen.
        self.balk_knoppen = (self.leeg_knop, self.plak_knop, self.nieuw_knop, self.uitwerp_knop, self.tekst_knop)
        for k in (self.plak_knop, self.nieuw_knop, self.tekst_knop, self.uitwerp_knop, self.leeg_knop):
            k.setMinimumHeight(HOOGTE)
            k.setMaximumHeight(HOOGTE)
            k.setProperty("volle_tekst", k.text())
            k.setAccessibleName(k.text())   # also without its word (narrow window) a name for the screen reader
            k.setToolTip(k.toolTip() or k.text())
            self.rechts.addWidget(k)
        self.plak_knop.hide()
        # Tiles, a list (like the details view of Windows) or columns (like the Finder on a Mac), at the far right.
        # Tiles are the default.
        from bugos_ui import lijn_icoon
        from bugos_widgets import Segment
        self.modus = lees_weergave()
        self.weergave_keuze = Segment(["", "", ""], WEERGAVE_KNOPPEN.index(self.modus), t("Weergave", "View"))
        self.weergave_keuze.setObjectName("segment")
        tegels_tip, kolommen_tip = kolom_uitleg()
        for k, ic, tip in zip(self.weergave_keuze.knoppen, ("apps", "lijst", "kolommen"),
                              (tegels_tip, details_uitleg(), kolommen_tip)):
            k.setIcon(lijn_icoon(ic, "tekst2", 18, gekozen="tekst"))
            k.setIconSize(QSize(18, 18))
            k.setToolTip(tip)
            k.setAccessibleName(tip)
            k.setFixedSize(px(34), HOOGTE - 4)
        self.weergave_keuze.gekozen.connect(lambda i: self.zet_weergave(WEERGAVE_KNOPPEN[i]))
        self.rechts.addWidget(self.weergave_keuze)
        # Everything else is in the ≡ menu, with its shortcut.
        self.app_menu.aboutToShow.connect(self.vul_app_menu)

        # The status line at the bottom: "8 items · 1 selected" on the left, the free space on the right.
        self.status = label("", "", wrap=False)
        self.status_lay.addWidget(self.status, 1)
        self.vrij = label("", "", wrap=False)
        self.status_lay.addWidget(self.vrij)

        self.melding = Melding()
        rechts.addWidget(self.melding)

        # het model: de echte bestanden op de schijf
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.verborgen = False
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot)
        self.sorteer = Sorteerder()
        self.sorteer.setSourceModel(self.model)
        self.sorteer.setDynamicSortFilter(True)
        self.sorteer.sort(0)
        self.bak_model = QStandardItemModel(self)

        self.voorbeelden = Voorbeelden()
        self.lijst = QListView()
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
        self.lijst.setItemDelegate(TegelTekenaar(self.voorbeelden, bijzondere_mappen()))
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
        self.model.directoryLoaded.connect(lambda _p: self.ververs_staat())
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

        self.vul_zijbalk()
        self.apparaten = QTimer(self)
        self.apparaten.timeout.connect(self.vul_zijbalk)
        self.apparaten.start(3000)
        self.ga_naar(start or thuis(), geschiedenis=False)
        if kies:
            QTimer.singleShot(400, lambda: self.selecteer(kies))

    def thema_veranderd(self) -> None:
        # Het eigen stijlblad opnieuw maken bij een wissel van licht/donker (A-03; bugos_ui.zet_thema). De tegels
        # tekenen zichzelf met K, die volgen vanzelf.
        self.setStyleSheet(stijl())
        self.zoom_balk.schuif.setStyleSheet(ZoomControl.stijl())

    def nieuw_venster(self) -> None:
        """Ctrl+N: another Files window on the same folder, like Windows."""
        if not start("bugos-files", str(self.huidig if not self.in_prullenbak and not self.in_computer else thuis())):
            self.melding.toon(t("Een nieuw venster openen lukte niet.", "Could not open a new window."), "fout")

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.zoom_thumbnails()   # now the screen (and its pixel ratio) is known

    # ----------------------------------------------------------- inhoud
    def ververs_staat(self) -> None:
        # Tiles or columns: only in a folder (the trash and This computer have their own view).
        self.weergave_keuze.setVisible(not self.in_prullenbak and not self.in_computer)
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
            self.keuzebalk.toon(0)
            self.plaats_keuzebalk()
            return
        model = self.lijst.model()
        if model is None:
            return
        aantal = model.rowCount(self.lijst.rootIndex())
        gekozen = len(self.gekozen())
        if aantal == 0:
            soort = "map"
            if self.in_prullenbak:
                soort = "bak"
                ic, kop, sub = "prullenbak", t("De prullenbak is leeg", "The trash is empty"), \
                    t("Wat je weggooit, komt eerst hier. Je kunt het terugzetten.", "What you delete comes here first. You can restore it.")
            elif self.sorteer.zoek:
                soort = "zoek"
                ic, kop, sub = "zoek", t("Niks gevonden", "Nothing found"), \
                    t(f"Er staat niks met '{self.zoek.text()}' in deze map.", f"Nothing with '{self.zoek.text()}' in this folder.")
            else:
                ic, kop, sub = "map", t("Deze map is leeg", "This folder is empty"), \
                    t("Sleep er iets naartoe, of maak een nieuwe map.", "Drag something here, or make a new folder.")
            self.leeg_beeld.setPixmap(leeg_plaatje(ic, soort == "map", self.devicePixelRatioF()))
            self.leeg_nieuw.setVisible(soort == "map" and os.access(self.huidig, os.W_OK))
            self.leeg_kop.setText(kop)
            self.leeg_sub.setText(sub)
            self.stapel.setCurrentWidget(self.leeg)
        else:
            self.stapel.setCurrentWidget(self.weergave())
        woord = t("ding" if aantal == 1 else "dingen", "item" if aantal == 1 else "items")
        delen = [f"{aantal} {woord}"]
        if gekozen:
            delen.append(t(f"{gekozen} gekozen", f"{gekozen} selected"))
        self.vrij.setText("")
        if not self.in_prullenbak:
            hier = schijf_van(self.huidig, self.lijst_schijven)
            vrij = mooie_maat(hier.vrij) if hier and hier.vrij is not None else vrije_ruimte(self.huidig)
            if vrij:
                self.vrij.setText(t(f"Nog {vrij} vrij", f"{vrij} free"))
        self.status.setText("  ·  ".join(delen))
        self.leeg_knop.setEnabled(aantal > 0)
        if self.in_prullenbak:
            knoppen = {"terugzetten"}
        else:
            knoppen = {"openen", "kopieer", "knip", "weg"} | ({"naam"} if gekozen == 1 else set())
        self.keuzebalk.toon(gekozen, knoppen)
        self.plaats_keuzebalk()

    def plaats_keuzebalk(self) -> None:
        """Midden onderin over de tegels; de tegels schuiven op zodat er niets onder verdwijnt."""
        balk = self.keuzebalk
        onder = balk.sizeHint().height() + 28 if not balk.isHidden() else 0
        if self.lijst.viewportMargins().bottom() != onder:
            self.lijst.setViewportMargins(0, 0, 0, onder)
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
        """Which buttons at the top keep their word (C-03). The top row has three parts (step 3 design): path on
        the left, search in the middle, buttons on the right; the left and right part each get half of what the
        search leaves. 'New folder' and 'New text file' are in the ≡ menu and the right-click menu too. 'Paste', 'Safely remove' and 'Empty trash' say too little with only an icon: they
        keep their word as long as it fits in the right half. What does not fit: only the icon, with the name as a
        tip and for the screen reader (U398). In a wide window (U398) 'New folder' and 'New text file' get their
        word too, but only with plenty of room to spare, so the top row stays calm in a normal window."""
        zichtbaar = [k for k in self.balk_knoppen if not k.isHidden()]
        midden = self.zoek.width() if not self.zoek.isHidden() else self.titel.sizeHint().width()
        ruimte = (self.width() - midden - 24 - 18) // 2 - 4 * len(zichtbaar)
        for k in zichtbaar:
            k.setText("")
        ruimte -= sum(k.sizeHint().width() for k in zichtbaar)
        extra = px(260)
        for k in zichtbaar:
            volle = k.property("volle_tekst") or ""
            leeg = k.sizeHint().width()
            k.setText(volle)
            erbij = k.sizeHint().width() - leeg
            if erbij + (extra if k in (self.nieuw_knop, self.tekst_knop) else 0) <= ruimte:
                ruimte -= erbij
            else:
                k.setText("")
        # Hidden buttons get their word back (otherwise 'Paste' would appear without its word while there is room
        # enough: pas_knoppen runs again as soon as the buttons change, see bouw_pad).
        for k in self.balk_knoppen:
            if k.isHidden():
                k.setText(k.property("volle_tekst") or "")

    def vul_app_menu(self) -> None:
        """The ≡ menu: what has no button of its own, with its shortcut."""
        m = self.app_menu
        m.clear()
        in_map = not self.in_prullenbak and not self.in_computer
        schrijfbaar = in_map and os.access(self.huidig, os.W_OK)

        def actie(tekst: str, doe, toets: str = "", aan: bool = True, vink: bool | None = None) -> None:
            a = m.addAction(tekst)
            if toets:
                a.setShortcut(QKeySequence(toets))
            a.setEnabled(aan)
            if vink is not None:
                a.setCheckable(True)
                a.setChecked(vink)
            a.triggered.connect(lambda _c=False: doe())

        actie(t("Nieuwe map", "New folder"), self.nieuwe_map, "Ctrl+Shift+N", schrijfbaar)
        actie(t("Nieuw tekstbestand", "New text file"), self.nieuw_tekstbestand, "", schrijfbaar)
        actie(t("Plakken", "Paste"), self.plak, "Ctrl+V", schrijfbaar and not self.plak_knop.isHidden())
        actie(t("Openen in Terminal", "Open in Terminal"),
              lambda: start("bugos-terminal", "--map", str(self.huidig)), "", in_map and self.huidig.is_dir())
        actie(t("Ongedaan maken", "Undo"), self.ongedaan, "Ctrl+Z", bool(self.laatst_weg or self.last_job))
        m.addSeparator()
        actie(t("Verborgen bestanden tonen", "Show hidden files"), self.wissel_verborgen, "Ctrl+H", True, self.verborgen)
        actie(t("Vernieuwen", "Refresh"), self.ververs, "F5")
        m.addSeparator()
        # Zoom, with its keys (Ctrl + mouse wheel works too): the size of the view you see now.
        zoomen = not self.in_computer
        actie(t("Groter", "Zoom in"), lambda: self.zoom_step(1), "Ctrl++", zoomen)
        actie(t("Kleiner", "Zoom out"), lambda: self.zoom_step(-1), "Ctrl+-", zoomen)
        actie(t("Normale grootte", "Normal size"), self.zoom_reset, "Ctrl+0", zoomen)
        m.addSeparator()
        actie(t("Nieuw venster", "New window"), self.nieuw_venster, "Ctrl+N")
        m.addSeparator()
        actie(t("Opslag", "Storage"), self.open_computer)
        actie(t("Prullenbak", "Trash"), self.open_prullenbak)

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.WindowActivate:
            self.ververs_plak()  # er kan in een ander programma iets gekopieerd zijn
        elif e.type() == getattr(QEvent.Type, "DevicePixelRatioChange", None) and hasattr(self, "zoom_balk"):
            self.zoom_thumbnails()   # moved to a screen with another scale (HiDPI): thumbnails of the right size
        return super().event(e)

    def eventFilter(self, ding, e) -> bool:  # noqa: N802
        if ding is getattr(self, "pad_vak", None) and e.type() == QEvent.Type.Resize and hasattr(self, "huidig"):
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
        drag = e.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.DragLeave, QEvent.Type.Drop)
        sidebar = getattr(self, "zijbalk", None)
        if drag and sidebar is not None and ding is sidebar.viewport():
            return self.drag_over_sidebar(e)   # a place in the sidebar as a drop target (bugos_files_move)
        if drag and ding.objectName() == "kruimel" and ding.parent() is getattr(self, "pad_vak", None):
            return self.drag_over_crumb(e, ding)   # a piece of the path at the top as a drop target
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

    def ververs_plak(self) -> None:
        zichtbaar = not self.in_prullenbak and not self.in_computer and self.klembord_heeft_bestanden()
        if zichtbaar != (not self.plak_knop.isHidden()):
            self.plak_knop.setVisible(zichtbaar)
            self.pas_knoppen()   # een knop erbij of eraf: opnieuw kijken welke woorden passen (C-03)

    def escape(self) -> None:
        if not self.pad_invoer.isHidden():
            self.cancel_path_edit()
        elif self.zoek.text():
            self.zoek.clear()
        else:
            self.weergave().clearSelection()

    def zoeken(self, tekst: str) -> None:
        self.sorteer.zet_zoek(tekst)
        self.ververs_staat()

    def ververs(self) -> None:
        if self.in_prullenbak:
            self.open_prullenbak(geschiedenis=False)
            return
        self.voorbeelden.vergeet()
        self.ga_naar(self.huidig, geschiedenis=False)

    def wissel_verborgen(self) -> None:
        self.verborgen = not self.verborgen
        filter_ = QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot
        if self.verborgen:
            filter_ |= QDir.Filter.Hidden
        self.sorteer.verborgen = self.verborgen
        self.model.setFilter(filter_)
        self.sorteer.invalidate()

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
        if not self.in_prullenbak and not self.in_computer:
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
            self.bouw_pad()

    def gekozen(self) -> list[Path]:
        sel = self.weergave().selectionModel()
        if sel is None or self.in_computer:
            return []
        # Alleen de eerste kolom, en elk pad één keer: Ctrl+A kiest ook naam/grootte/soort/datum, en dan kwam elk
        # bestand er vier keer in (vier kopieën, 'niet gelukt' na weggooien) (U506).
        paden = [i.data(PAD_ROL) for i in sel.selectedIndexes() if i.column() == 0 and i.data(PAD_ROL)]
        if self.weergave() is self.kolommen:
            # Qt keeps the folders on the way chosen too (they are the path to the last column): only what is chosen
            # in the column of the current row counts, like the Finder. Otherwise Delete would take the folders along.
            huidig = self.kolommen.currentIndex().data(PAD_ROL)
            if huidig:
                kolom = os.path.dirname(huidig)
                paden = [p for p in paden if os.path.dirname(p) == kolom]
        return [Path(p) for p in dict.fromkeys(paden)]

    def selecteer(self, pad: Path) -> None:
        if self.in_prullenbak or self.in_computer:
            return
        # A delayed choice (after New folder / New text file) must not land in a folder you went to meanwhile.
        if not zit_in(pad, self.huidig) or pad == self.huidig:
            return
        idx = self.sorteer.mapFromSource(self.model.index(str(pad)))
        if idx.isValid():
            self.weergave().setCurrentIndex(idx)
            self.weergave().scrollTo(idx)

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

    def openen(self, index=None) -> None:
        paden = [Path(index.data(PAD_ROL))] if index is not None and index.data(PAD_ROL) else self.gekozen()
        if self.in_prullenbak:
            self.melding.toon(t("Zet het eerst terug om het te openen.", "Restore it first to open it."))
            return
        for pad in paden[:10]:
            if pad.is_dir():
                self.ga_naar(pad)
                return
            # .exe/.msi naar bugos-exe, .deb/.rpm naar bugos-package, rechtstreeks: via kde-open weigerde KIO ze als
            # "uitvoerbaar bestand" en gebeurde er niets dan een KDE-foutmelding (D-01).
            opener = eigen_opener(pad)
            if opener is not None:
                if not start(opener, str(pad)):
                    self.melding.toon(t("Dit bestand openen lukte niet.", "Could not open this file."), "fout")
                continue
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pad)))
