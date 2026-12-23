"""BugOS-bestandskiezer: de losse onderdelen, zonder het venster zelf.

Jip-en-Janneke: hier staat wat een app vraagt (Opdracht: openen, opslaan, een map kiezen), wat je koos (Uitkomst),
hoe 'Soort bestand' werkt (Filter, 'Foto's (*.jpg *.png)'), hoe BugOS per app onthoudt in welke map je het laatst
was, en hoe één regel van de compacte lijst getekend wordt (voor 150 % met grote letters, als er geen tegels passen).

Het venster staat in bugos_kiezer.py, de portal voor apps uit de Winkel in bugos_kiezer_portal.py. Alles hier kan
zonder venster getest worden (tools/test_kiezer.py), en de portal leest de vragen van apps met deze onderdelen.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from bugos_ui import K, LIJN, DropDown, lijn_pixmap, paint_item_ring, px, row_colors, t
from bugos_base import fit_name, split_ending
from bugos_drives import mooie_maat
from bugos_files_acties import vrije_naam
from bugos_files_links import FILE, folder_look, item_kind, row_kind
from bugos_files_plekken import AFBEELDING, PAD_ROL, SOORTEN, thuis, toon_naam, xdg_map
from bugos_files_silent import allowed, ask, is_folder, is_there, no_answer
from bugos_files_tegels import Sorteerder, paint_mark, teken_map
from PySide6.QtCore import QMimeDatabase, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QStyle, QStyledItemDelegate

# Twee lijnicoontjes die bugos_ui.LIJN (nog) niet heeft. 'boven': naar de map erboven (het pijltje 'onder',
# omgedraaid). 'lijst': de compacte lijst (drie regels met een stipje ervoor). setdefault: komen ze later in
# bugos_ui zelf, dan gelden die. (Niet in bugos_ui zelf gezet: dat bestand hoort bij een ander stuk van BugOS, en
# tools/icons leest LIJN uit de broncode, dus een extra naam daar zou ook de pictogrammen raken.)
LIJN.setdefault("boven", '<path d="m6.5 14.5 5.5-5.5 5.5 5.5"/>')
LIJN.setdefault("lijst", '<path d="M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"/>')

GLOB, MIME = 0, 1   # zoals de portal: (0, '*.png') is een patroon, (1, 'image/png') een MIME-soort


# ================================================================ wat de app vraagt ===

@dataclass(frozen=True)
class Filter:
    """Eén regel in 'Soort bestand': een naam en patronen, precies in de vorm van de portal (sa(us)).
    frozen: een Filter is ook een sleutel (welke staat er gekozen), en verandert nooit meer."""
    naam: str
    patronen: tuple[tuple[int, str], ...] = ()


@dataclass
class Keuze:
    """Een extra keuze van de app (portal 'choices'), bijvoorbeeld 'Codering' in LibreOffice. Zonder opties is het
    een vinkje met de waarde 'true' of 'false' (zo staat het in de portal-spec)."""
    id: str
    tekst: str
    opties: list[tuple[str, str]] = field(default_factory=list)
    gekozen: str = ""


@dataclass
class Opdracht:
    """Alles wat de app vraagt.

    soort: 'open' (een of meer bestanden), 'bewaar' (opslaan als), 'map' (een map kiezen) of 'bewaar_meer' (de
    portal-vraag SaveFiles: één map, waar de app meer bestanden tegelijk in zet)."""
    soort: str = "open"
    titel: str = ""
    map_: Path | None = None       # waar de app wil beginnen (zie begin_map)
    map_vast: bool = False         # True: map_ gaat voor de laatste map (apps via de portal onthouden het zelf)
    naam: str = ""                 # bewaar: de voorgestelde naam; open: dit bestand staat al gekozen
    filters: list[Filter] = field(default_factory=list)
    filter_nu: Filter | None = None
    meer: bool = False             # meer dan één bestand (of map) tegelijk
    knop: str = ""                 # tekst op de rode knop ('' = Openen, Opslaan of Deze map kiezen)
    keuzes: list[Keuze] = field(default_factory=list)
    namen: list[str] = field(default_factory=list)   # bewaar_meer: de namen die in de gekozen map komen
    sleutel: str = ""              # voor 'de laatste map': welke app, en (BugOS-apps) waarvoor ('bugos-knip/Opslaan als')
    modaal: bool = True            # portal: de app wacht op dit venster (dan blijft het boven, zie de portal)
    extensie: bool = True          # opslaan: de extensie van het filter erachter als die ontbreekt (BugOS-apps)
    keep_ending: bool = False      # opslaan: only behind a name without any ending ('todo.py' stays todo.py)
    app_naam: str = ""             # portal: welke app het vraagt ('Firefox'), voor de regel bovenin
    naam_van_app: bool = False     # portal: naam came from the app; taken literally in the folder shown (no ~)

    @property
    def only_folders(self) -> bool:
        return self.soort in ("map", "bewaar_meer")


@dataclass
class Uitkomst:
    """Wat de gebruiker koos: de paden, en (voor de portal) welk filter en welke extra keuzes er stonden."""
    paden: list[Path]
    filter_: Filter | None = None
    keuzes: list[tuple[str, str]] = field(default_factory=list)


# ================================================================ losse hulpjes (zonder venster, goed te testen) ===

def filters_uit_qt(tekst: str) -> list[Filter]:
    """'Afbeeldingen (*.png *.jpg);;Alle bestanden (*)' (de schrijfwijze die apps van Qt gewend zijn) -> twee Filters.

    Zo blijven de aanroepen in de BugOS-apps bijna precies zoals ze waren. Zonder haakjes ('*.exe *.msi') zijn de
    woorden zelf de patronen, en is de hele tekst de naam."""
    uit: list[Filter] = []
    for deel in (tekst or "").split(";;"):
        deel = deel.strip()
        if not deel:
            continue
        m = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", deel)
        if m:
            naam, patronen = m.group(1).strip() or m.group(2).strip(), m.group(2).split()
        else:
            naam, patronen = deel, deel.split()
        uit.append(Filter(naam, tuple((GLOB, p) for p in patronen)))
    return uit


_MIME: list[QMimeDatabase] = []   # één database, pas gemaakt als hij nodig is (niet al bij het laden)


def mime_past(pad: str, patroon: str) -> bool:
    """'image/png', of 'image/*' (een joker voor de subsoort, dat staat de portal toe).

    Alleen op de extensie, niet op de inhoud: snel, ook in een map met duizenden bestanden (de inhoud van elk
    bestand lezen zou de tegels laten haperen, en op een trage USB-stick heel lang duren)."""
    if not _MIME:
        _MIME.append(QMimeDatabase())
    soort = _MIME[0].mimeTypeForFile(pad, QMimeDatabase.MatchMode.MatchExtension)
    if patroon.endswith("/*"):
        begin = patroon[:-1]
        return soort.name().startswith(begin) or any(a.startswith(begin) for a in soort.allAncestors())
    return soort.inherits(patroon)


def past(pad: str, f: Filter | None) -> bool:
    """Past dit bestand bij het filter? Hoofdletters tellen niet: 'FOTO.JPG' past bij '*.jpg', zoals in Windows.

    (De portal noemt patronen hoofdlettergevoelig, maar zegt ook dat een filter alleen een hulp is. Ruimer is hier
    vriendelijker voor mensen die van Windows komen: daar heten foto's van een camera vaak 'IMG_0001.JPG'.)"""
    if f is None or not f.patronen:
        return True
    naam = os.path.basename(pad).lower()
    for soort, patroon in f.patronen:
        if soort == GLOB and fnmatch.fnmatchcase(naam, patroon.lower()):
            return True
        if soort == MIME and mime_past(pad, patroon):
            return True
    return False


def ezelsbrug(tekst: str) -> str:
    """'_Openen' (de schrijfwijze van GTK; zo stuurt de portal 'accept_label') -> '&Openen' voor Qt.

    '__' is een gewone '_', en een '&' in de tekst blijft zichtbaar ('&&'): anders werd 'Zoek & vervang' bij Qt
    'Zoek vervang' met een onderstreepte spatie."""
    uit, i = [], 0
    while i < len(tekst):
        c = tekst[i]
        if c == "_" and i + 1 < len(tekst):
            uit.append("_" if tekst[i + 1] == "_" else "&" + tekst[i + 1].replace("&", "&&"))
            i += 2
            continue
        uit.append("&&" if c == "&" else c)
        i += 1
    return "".join(uit)


def naar_uri(pad: Path) -> str:
    """file:///pad, met %20 en dergelijke. De portal wil altijd 'file://' (en niets anders)."""
    return QUrl.fromLocalFile(str(pad)).toString(QUrl.ComponentFormattingOption.FullyEncoded)


def has_ending(name: str) -> bool:
    """'todo.py' and '.gitignore' do; 'Version 1.2' and 'Notes 22.12.2026' do not (a number is not an ending)."""
    return re.search(r"\.(?=[^.]*[A-Za-z])[A-Za-z0-9_+-]+$", name) is not None


def met_extensie(pad: Path, f: Filter | None) -> Path:
    """Opslaan als 'Verslag' met het filter 'PNG (*.png)': dan wordt het 'Verslag.png', zoals in Windows.

    Alleen bij een gewoon patroon als '*.png' or '*.tar.gz' (niet bij '*' of een MIME-soort: welke extensie hoort
    daarbij?), en alleen als de naam nog niet bij het filter past ('Foto.JPG' blijft 'Foto.JPG')."""
    if f is None or past(str(pad), f):
        return pad
    for soort, patroon in f.patronen:
        m = re.fullmatch(r"\*((?:\.[A-Za-z0-9_+-]+)+)", patroon) if soort == GLOB else None
        if m:
            return pad.with_name(pad.name + m.group(1).lower())
    return pad


def vrije_naam_bij(doel: Path, bezet: set[Path]) -> Path:
    """Zoals vrije_naam van Bestanden ('Naam (2).txt' als 'Naam.txt' al bestaat), maar ook vrij van namen die we in
    dezelfde vraag net al gaven: de portal-vraag SaveFiles mag twee keer dezelfde naam bevatten, en dan mag het
    tweede bestand het eerste niet overschrijven."""
    p = vrije_naam(doel)
    if p not in bezet:
        return p
    stam, ext = split_ending(doel.name)
    i = 2
    while True:
        kandidaat = doel.with_name(fit_name(stam, ext, f" ({i})"))
        if kandidaat not in bezet and not is_there(kandidaat):
            return kandidaat
        i += 1


def naam_fout(e: OSError) -> str:
    """Waarom iets niet lukte, in gewone woorden (niet 'Invalid argument'). Dezelfde zinnen als in Bestanden."""
    import errno
    if e.errno == errno.ENAMETOOLONG:
        return t("de naam is te lang", "the name is too long")
    if e.errno in (errno.EINVAL, errno.EILSEQ):
        return t("de naam heeft een teken dat deze schijf niet kent (zoals : ? * of \")",
                 "the name has a character this drive does not allow (like : ? * or \")")
    if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return t("je mag hier niets veranderen", "you may not change anything here")
    if e.errno == errno.ENOSPC:
        return t("de schijf is vol", "the drive is full")
    return e.strerror or t("er ging iets mis", "something went wrong")


# ================================================================ onthouden (~/.config/bugos/kiezer.json) ===
# Per app (en bij BugOS-apps per doel) de laatste map, en of je tegels of de compacte lijst wilt. Eén klein bestand.

MAX_APPS = 200   # zoveel apps onthouden we; de oudste gaat eruit (elke Flatpak-app is een regel)


def _config_pad() -> Path:
    # Elke keer opnieuw uitrekenen: een test zet XDG_CONFIG_HOME pas na het laden van deze module.
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "kiezer.json"


def lees_config() -> dict:
    """Wat er onthouden is ({'mappen': {sleutel: pad}, 'weergave': ...}); leeg als het bestand er niet is of kapot is."""
    try:
        data = json.loads(_config_pad().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def schrijf_config(data: dict) -> None:
    """Via een tijdelijk bestand en os.replace: twee vensters tegelijk of een stroomstoring geven nooit een half
    bestand. Lukt het niet (geen ruimte, alleen-lezen), dan onthouden we het gewoon niet: dat is geen reden om het
    kiezen te laten mislukken."""
    doel = _config_pad()
    try:
        doel.parent.mkdir(parents=True, exist_ok=True)
        fd, tijdelijk = tempfile.mkstemp(prefix=".kiezer-", dir=doel.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tijdelijk, doel)
        except OSError:
            os.unlink(tijdelijk)
            raise
    except OSError:
        pass


def _remembered(sleutel: str) -> Path | None:
    mappen = lees_config().get("mappen")
    pad = mappen.get(sleutel) if sleutel and isinstance(mappen, dict) else None
    return Path(pad) if isinstance(pad, str) and pad else None


def _opens(folder: Path | None) -> bool:
    return folder is not None and is_folder(folder) and allowed(folder, os.R_OK | os.X_OK)


def laatste_map(sleutel: str) -> Path | None:
    """Waar was je de vorige keer (voor deze app en dit doel)? None als dat er niet (meer) is: een stick die eruit
    is, of een map die je intussen weggooide."""
    p = _remembered(sleutel)
    return p if _opens(p) else None


def onthoud_map(sleutel: str, map_: Path) -> None:
    """Onthoud waar je het laatst was. De nieuwste staat achteraan: zo gaan bij meer dan MAX_APPS de oudste eruit."""
    if not sleutel:
        return
    data = lees_config()
    mappen = data.get("mappen")
    if not isinstance(mappen, dict):
        mappen = data["mappen"] = {}
    mappen.pop(sleutel, None)
    mappen[sleutel] = str(map_)
    while len(mappen) > MAX_APPS:
        mappen.pop(next(iter(mappen)))
    schrijf_config(data)


def weergave() -> str:
    """'tegels' of 'lijst' als je zelf koos (de knop rechtsboven), anders '' (dan kiest het venster zelf: de lijst
    als er minder dan anderhalve rij tegels past)."""
    w = lees_config().get("weergave")
    return w if w in ("tegels", "lijst") else ""


def zet_weergave(w: str) -> None:
    data = lees_config()
    data["weergave"] = w if w in ("tegels", "lijst") else ""
    schrijf_config(data)


def _wishes(o: Opdracht) -> tuple[Path | None, Path | None]:
    last = _remembered(o.sleutel)
    return (o.map_, last) if o.map_vast else (last, o.map_)


def begin_map(o: Opdracht) -> Path:
    """Waar het venster opent.
    - Portal (map_vast): de map van de app gaat voor (Firefox en LibreOffice onthouden zelf waar je was).
    - BugOS-apps: waar je de vorige keer voor DIT doel was (sleutel), anders de map die de app voorstelt.
    - Anders: Documenten bij opslaan, Downloads bij openen (daar staat wat je net binnenhaalde)."""
    std = xdg_map("DOCUMENTS", "Documents") if o.soort in ("bewaar", "bewaar_meer") else xdg_map("DOWNLOAD", "Downloads")
    return next((p for p in _wishes(o) if _opens(p)), std if is_folder(std) else thuis())


def begin_wish(o: Opdracht) -> Path | None:
    """The same, but a folder whose drive does not answer counts too: that drive can be slow or asleep."""
    return next((p for p in _wishes(o) if p is not None and (no_answer(ask(p)) or _opens(p))), None)


def krimp(lijst: QComboBox) -> QComboBox:
    """Een keuzelijst die smaller mag dan zijn langste regel (de hele tekst staat in de lijst die openklapt). Anders
    duwde een lange naam ('West-Europees (ISO-8859-15)') op 150 % de knoppen uit het venster (layout-proef)."""
    lijst.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    lijst.setMinimumContentsLength(8)
    return lijst


class Keuzelijst(DropDown):
    """Een keuzelijst ('Soort bestand', 'Codering') die zo breed wil zijn als zijn langste regel (tot zijn maximum),
    maar op een smal scherm mag krimpen tot acht tekens (zie krimp).

    Waarom: met alleen krimp() bleef hij altijd acht tekens breed, ook als er ruimte genoeg was: dan stond er
    'Windows-progr' terwijl het veld ernaast nog half leeg was."""

    def __init__(self):
        super().__init__()
        krimp(self)

    def sizeHint(self) -> QSize:  # noqa: N802
        basis = super().sizeHint()   # acht tekens breed, met het pijltje en de rand van de stijl erbij
        fm = self.fontMetrics()
        langste = max((fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        rand = max(0, basis.width() - fm.horizontalAdvance("X") * self.minimumContentsLength())
        return QSize(min(self.maximumWidth(), max(basis.width(), langste + rand)), basis.height())


def standaard_knop(soort: str) -> str:
    """De tekst op de rode knop als de app zelf niets zegt."""
    return {"open": t("Openen", "Open"), "bewaar": t("Opslaan", "Save"), "map": t("Deze map kiezen", "Choose this folder"),
            "bewaar_meer": t("Hier opslaan", "Save here")}.get(soort, t("Openen", "Open"))


def standaard_titel(soort: str) -> str:
    """De titel van het venster als de app zelf niets zegt (de portal mag een lege titel sturen)."""
    return {"open": t("Een bestand openen", "Open a file"), "bewaar": t("Opslaan als", "Save as"),
            "map": t("Een map kiezen", "Choose a folder"), "bewaar_meer": t("Waar opslaan?", "Where to save?")}.get(
                soort, t("Een bestand kiezen", "Choose a file"))


# ================================================================ volgorde en filter ===

class KiesSorteerder(Sorteerder):
    """Zoals in Bestanden (mappen eerst, 'Foto 2' voor 'Foto 10', zoeken in de open map), plus het gekozen filter.
    Mappen blijven altijd staan: anders kom je nergens meer. only_folders: nothing else than those."""

    def __init__(self, only_folders: bool = False):
        super().__init__()
        self.filter_: Filter | None = None
        self.only_folders = only_folders

    def zet_filter(self, f: Filter | None) -> None:
        if hasattr(self, "beginFilterChange"):   # Qt 6.10 en nieuwer (zoals Sorteerder.zet_zoek)
            self.beginFilterChange()
            self.filter_ = f
            self.endFilterChange()
        else:
            self.filter_ = f
            self.invalidateFilter()

    def filterAcceptsRow(self, rij: int, ouder) -> bool:  # noqa: N802
        if not super().filterAcceptsRow(rij, ouder):
            return False
        bron = self.sourceModel()
        if bron.filePath(ouder) != self.wortel:
            return True   # de mappen boven de open map (het model is een boom) moeten blijven, anders is alles weg
        index = bron.index(rij, 0, ouder)
        return folder_look(row_kind(bron, index)) or not self.only_folders and past(bron.filePath(index), self.filter_)


# ================================================================ de compacte lijst ===

def mooie_datum(seconden: float) -> str:
    """'30-11-2026 14:05', dezelfde schrijfwijze als Bestanden (Eigenschappen)."""
    if seconden <= 0:
        return ""
    try:
        return datetime.fromtimestamp(seconden).strftime("%d-%m-%Y %H:%M")
    except (OverflowError, OSError, ValueError):
        return ""


def teken_klein_papier(p: QPainter, r: QRectF, ext: str) -> None:
    """Een klein papiertje (een regel in de compacte lijst is maar 36 px hoog). Het grote papiertje van Bestanden
    (teken_papier) zet er een labeltje met 'PDF' op, maar dat wordt op deze maat onleesbaar: hier een gekleurd
    streepje in de kleur van de soort, of het tekentje van muziek, film of een programma (een doos)."""
    kleur, soort = SOORTEN.get(ext, ("#8A8F9A", "tekst"))
    w, h = r.width(), r.height()
    hoek = w * 0.32
    pad = QPainterPath()
    pad.moveTo(r.left() + 3, r.top())
    pad.lineTo(r.right() - hoek, r.top())
    pad.lineTo(r.right(), r.top() + hoek)
    pad.lineTo(r.right(), r.bottom() - 3)
    pad.quadTo(r.right(), r.bottom(), r.right() - 3, r.bottom())
    pad.lineTo(r.left() + 3, r.bottom())
    pad.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - 3)
    pad.lineTo(r.left(), r.top() + 3)
    pad.quadTo(r.left(), r.top(), r.left() + 3, r.top())
    p.fillPath(pad, QColor(K["vlak"]))
    p.setPen(QPen(QColor(K["rand_sterk"]), 1))
    p.drawPath(pad)
    if soort in ("muziek", "film", "doos"):
        dpr = p.device().devicePixelRatioF() if p.device() else 1.0
        m = w * 0.66
        pm = lijn_pixmap(soort, QColor(kleur), max(1, int(m * dpr)), 2.4)
        p.drawPixmap(QRectF(r.center().x() - m / 2, r.top() + h * 0.34, m, m), pm, QRectF())
        return
    p.setPen(QPen(QColor(K["rand_sterk"]), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for i in range(2):
        y = r.top() + h * (0.34 + i * 0.16)
        p.drawLine(int(r.left() + w * 0.22), int(y), int(r.left() + w * (0.78 if i == 0 else 0.6)), int(y))
    band = QPainterPath()
    band.addRoundedRect(QRectF(r.left() + w * 0.2, r.bottom() - h * 0.3, w * 0.6, max(3.0, h * 0.14)), 1.5, 1.5)
    p.fillPath(band, QColor(kleur))


class RijTekenaar(QStyledItemDelegate):
    """De compacte lijst: één regel per map of bestand (klein plaatje, naam, en rechts de datum en de grootte), zoals
    'Details' in Verkenner.

    Waarom: op een laptop van 1280 x 800 op 150 % met grote letters is er in het venster maar zo'n 613 x 132 px
    voor de tegels, en een tegel is daar 222 x 246 px: er past nog geen hele rij (onderzoek, layout-proef). Een regel
    is px(36) hoog, dan zie je er toch vier of meer.

    info(index) geeft (grootte in bytes, gewijzigd in seconden) voor een regel; het venster haalt dat uit
    zijn QFileSystemModel (die heeft het al, dus geen extra werk op de schijf bij elk tekenen)."""

    @staticmethod
    def hoogte() -> int:
        return px(36)

    def __init__(self, voorbeelden, bijzonder: dict[str, str], info):
        super().__init__()
        self.voorbeelden = voorbeelden
        self.bijzonder = bijzonder
        self.info = info

    def sizeHint(self, _optie, _index) -> QSize:  # noqa: N802
        # Breedte 0: in de lijstweergave (zonder afbreken) maakt QListView elke regel zo breed als het vlak.
        return QSize(0, self.hoogte())

    def paint(self, p: QPainter, optie, index) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(optie.rect).adjusted(2, 1, -2, -1)
        gekozen = bool(optie.state & QStyle.StateFlag.State_Selected)
        boven = bool(optie.state & QStyle.StateFlag.State_MouseOver)
        k = row_colors(gekozen)
        if gekozen or boven:
            vak = QPainterPath()
            vak.addRoundedRect(r, 10, 10)
            p.fillPath(vak, QColor(k["knop_hover"] if gekozen else K["knop"]))
            if gekozen:
                p.setPen(QPen(QColor(k["rand_sterk"]), 1.2))
                p.drawPath(vak)
        paint_item_ring(p, optie, r, 10, chosen=gekozen)
        pad = index.data(PAD_ROL) or ""
        kind = item_kind(index)
        is_map = folder_look(kind)
        try:
            grootte, datum = self.info(index)
        except Exception:  # noqa: BLE001  (een regel die net verdween: dan alleen de naam)
            grootte, datum = -1, 0
        # Het plaatje links: een map, een voorbeeldje (foto's) of een klein papiertje.
        s = r.height() - 10
        plek = QRectF(r.left() + 10, r.top() + 5, s, s)
        if is_map:
            m = QRectF(0, 0, s, s * 0.78)
            m.moveCenter(plek.center())
            teken_map(p, m, self.bijzonder.get(pad, ""), k)
            paint_mark(p, m, kind)
        else:
            voorbeeld = self.voorbeelden.pixmap(pad) if kind == FILE else None
            if voorbeeld is not None and not voorbeeld.isNull():
                maat = voorbeeld.size().scaled(plek.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
                doel = QRectF(0, 0, maat.width(), maat.height())
                doel.moveCenter(plek.center())
                rond = QPainterPath()
                rond.addRoundedRect(doel, 4, 4)
                p.setClipPath(rond)
                p.drawPixmap(doel, voorbeeld, QRectF(voorbeeld.rect()))
                p.setClipping(False)
            elif Path(pad).suffix.lower() in AFBEELDING and pad in self.voorbeelden.bezig:
                wacht = QPainterPath()
                wacht.addRoundedRect(plek.adjusted(1, 3, -1, -3), 4, 4)
                p.fillPath(wacht, QColor(K["knop"]))
            else:
                papier = QRectF(0, 0, s * 0.76, s)
                papier.moveCenter(plek.center())
                teken_klein_papier(p, papier, Path(pad).suffix.lower().lstrip("."))
                paint_mark(p, papier, kind)
        # Rechts de datum en de grootte, zolang de naam dan nog genoeg ruimte heeft (eerst gaat de datum weg).
        f = QFont(optie.font)
        f.setPixelSize(px(13))
        fm_klein = QFontMetrics(f)
        links = plek.right() + 12
        rechts = r.right() - 12
        stukken: list[tuple[str, int]] = []
        datum_tekst = mooie_datum(datum)
        maat_tekst = "" if is_map or grootte < 0 else mooie_maat(grootte)
        datum_breed = fm_klein.horizontalAdvance("30-11-2026 22:22") + px(16)
        maat_breed = fm_klein.horizontalAdvance("999 MB") + px(16)
        ruimte = rechts - links
        if ruimte - maat_breed - datum_breed >= px(160):
            stukken = [(maat_tekst, maat_breed), (datum_tekst, datum_breed)]
        elif ruimte - maat_breed >= px(140):
            stukken = [(maat_tekst, maat_breed)]
        p.setFont(f)
        p.setPen(QColor(k["tekst2"]))
        x = rechts
        for tekst, breed in reversed(stukken):
            x -= breed
            p.drawText(QRectF(x, r.top(), breed, r.height()),
                       int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), tekst)
        # De naam (zonder extensie bij gewone dingen, zoals in Bestanden), ingekort in het midden als hij te lang is.
        naam = toon_naam(index.data(Qt.ItemDataRole.DisplayRole) or Path(pad).name, is_map)
        fn = QFont(optie.font)
        fn.setPixelSize(px(14))
        if gekozen:
            fn.setWeight(QFont.Weight.DemiBold)
        p.setFont(fn)
        fm = QFontMetrics(fn)
        breed = max(10, int(x - links - px(8)))
        p.setPen(QColor(k["tekst"]))
        p.drawText(QRectF(links, r.top(), breed, r.height()),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   fm.elidedText(naam, Qt.TextElideMode.ElideMiddle, breed))
        p.restore()
