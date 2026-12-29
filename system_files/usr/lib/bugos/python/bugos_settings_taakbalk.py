"""BugOS Settings: the pages Taskbar and Start menu (Display and appearance).

What really changes what:
  - The new BugOS desktop (bugos-shell, BUGOS_SCHIL=1) reads ~/.config/bugos/taakbalkstijl (bi.taakbalkstijl /
    bi.zet_taakbalkstijl) and changes at once: style (fixed, floating, dock), place (bottom or top), size, alignment,
    auto-hide, names, search, background, clock, grouping and which screens get a bar. It has no left-hand bar.
  - It also reads ~/.config/bugos/start-menu: what Start shows below Pinned (All apps, Recently used or nothing) and how
    All apps looks (a list or a grid) (bi.start_menu_style / bi.set_start_menu_style). Only that desktop has these.
  - The classic desktop (Plasma) is set through 'bugos-panel taakbalk stand|zet' (style, place, size, auto-hide,
    names, search, bar background, clock, grouping). bugos-panel only lets a fixed list of keys and values through.
"""

from __future__ import annotations

import os

import bugos_config as bi
import bugos_settings_dependencies as deps
from bugos_ui import K, Kaart, Rij, draai, label, platte_tip, px, ring_around, t
from bugos_settings_onderdelen import Blad, Keuzes, beta_row, in_order, kaart_zonder_kop, log_hidden, op_achtergrond
from bugos_settings_systeem import Schakelaars
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout

# What the example mode (screenshots and tests) shows: the defaults, with the owner's fixed bar (not the design's
# floating one). Only the example mode shows these as the state; elsewhere the page shows what is really set.
VOORBEELD_STAND = {"stijl": "vast", "plek": "bottom", "grootte": "normaal", "verbergen": "none", "namen": "icoon",
                   "zoeken": "uit", "achtergrond": "translucent", "klok": "tijd-datum", "groeperen": "samen",
                   "schermen": "elk"}

# Every choice: key, (title nl, en), (explanation nl, en), [(value, nl, en)]. The first value is the default.
# The style comes first: the owner chose a fixed bar as the default (December 2026); floating and the dock are options.
# The page shows it as three pictures (STIJLEN), the rest as rows.
OPTIES = [
    ("stijl", ("Stijl", "Style"),
     ("Vast aan de rand, zwevend, of een dock.", "Fixed at the edge, floating, or a dock."),
     [("vast", "Vast", "Fixed"), ("zwevend", "Zwevend", "Floating"), ("dock", "Dock", "Dock")]),
    ("plek", ("Plek op het scherm", "Place on the screen"),
     ("Onder, boven of links.", "Bottom, top or left."),
     [("bottom", "Onder", "Bottom"), ("top", "Boven", "Top"), ("left", "Links", "Left")]),
    ("uitlijning", ("Start en je apps", "Start and your apps"),
     ("Links op de balk, of in het midden.", "On the left of the bar, or centred."),
     [("midden", "In het midden", "Centred"), ("links", "Links", "Left")]),
    ("tray", ("Klok en snelmenu", "Clock and quick menu"),
     ("In de hoek, of in het midden samen met Start en je apps.",
      "In the corner, or together with Start and your apps."),
     [("corner", "In de hoek", "In the corner"), ("with-apps", "Bij je apps", "With your apps")]),
    ("grootte", ("Grootte", "Size"),
     ("De hoogte van de balk en zijn iconen.", "The height of the bar and its icons."),
     [("normaal", "Normaal", "Normal"), ("klein", "Klein", "Small"), ("groot", "Groot", "Large")]),
    # Plasma has no "only for full screen" (a full-screen window always covers the bar). Its middle choice is
    # "Dodge windows": the bar hides when a window would cover it. That is "Smart" here.
    ("verbergen", ("Automatisch verbergen", "Hide automatically"),
     ("Slim: alleen als er een venster onder de balk komt.", "Smart: only when a window would go under the bar."),
     [("none", "Nooit", "Never"), ("dodgewindows", "Slim", "Smart"), ("autohide", "Altijd", "Always")]),
    ("namen", ("Namen bij apps", "Names next to apps"),
     ("Alleen het icoon, of het icoon met de naam van het venster erbij.",
      "Only the icon, or the icon with the name of the window."),
     [("icoon", "Alleen icoon", "Icon only"), ("met", "Met naam", "With name")]),
    ("zoeken", ("Zoeken", "Search"),
     ("Een zoekvak of een knop in de balk.", "A search box or a button in the bar."),
     [("uit", "Uit", "Off"), ("vak", "Zoekvak", "Search box"), ("knop", "Knop", "Button")]),
    ("achtergrond", ("Achtergrond van de balk", "Background of the bar"),
     ("Glas laat je achtergrond doorschemeren.", "Glass lets your background shine through."),
     [("translucent", "Glas", "Glass"), ("opaque", "Effen", "Solid")]),
    ("klok", ("Klok", "Clock"), ("Wat er rechtsonder staat.", "What the corner shows."),
     [("tijd-datum", "Tijd en datum", "Time and date"), ("tijd", "Alleen tijd", "Time only"),
      ("seconden", "Met seconden", "With seconds")]),
    ("groeperen", ("Vensters van één app", "Windows of one app"),
     ("Eén knop per app, of een knop voor elk venster.", "One button for each app, or one for every window."),
     [("samen", "Samen", "Together"), ("los", "Los", "Separate")]),
    ("schermen", ("Meerdere schermen", "Several screens"),
     ("Een balk op elk scherm, of alleen op je hoofdscherm.", "A bar on every screen, or only on your main screen."),
     [("elk", "Elk scherm", "Every screen"), ("hoofd", "Hoofdscherm", "Main screen")]),
]
# The start menu of the new desktop (bugos-shell): the page Start menu. The keys are those
# of ~/.config/bugos/start-menu (bi.START_MENU_CHOICES); the first value is the default.
START_OPTIONS = [
    ("below_pinned", ("Onder Vastgezet", "Below Pinned"),
     ("De apps die je het laatst gebruikte, alle apps van A tot Z, of niets.",
      "The apps you used last, all apps from A to Z, or nothing."),
     [("recent", "Onlangs gebruikt", "Recently used"), ("all", "Alle apps", "All apps"), ("none", "Niets", "Nothing")]),
    ("all_apps_view", ("Alle apps", "All apps"),
     ("Een lijst onder letters, of een raster met tegels zoals Vastgezet.",
      "A list under letters, or a grid of tiles like Pinned."),
     [("list", "Lijst", "List"), ("grid", "Raster", "Grid")]),
]
# The line of the All apps row. While Below Pinned is not All apps the row is greyed out and says why
# (bugos_settings_dependencies, 'taskbar-all-apps-view').
ALL_APPS_VIEW_TEXT = START_OPTIONS[1][2]
# Choices that only the new desktop (bugos-shell) has, and the ones Plasma has.
ALLEEN_SCHIL = {"uitlijning", "tray"}
VAN_PLASMA = {"plek", "verbergen", "namen", "zoeken", "achtergrond", "klok", "groeperen"}
# What the classic desktop (Plasma) cannot do: a bar on every screen. And what bugos-shell cannot: a bar on the left.
# Those values are left out of the card there, and a card with one value left is not there at all (B717).
NIET_OP_PLASMA = {"schermen": {"elk"}}
NIET_IN_SCHIL = {"plek": {"left"}}
# The explanation of 'Place on the screen' on the new desktop, which has no left-hand bar.
PLEK_SCHIL = ("Onderaan of bovenaan je scherm.", "At the bottom or at the top of your screen.")
# The line icon of each choice.
ICONS = {"plek": "taakbalk", "uitlijning": "apps", "tray": "schakelaar", "grootte": "inzoomen", "verbergen": "oog",
         "namen": "letter", "zoeken": "zoek", "achtergrond": "palet", "klok": "klok", "groeperen": "tabs",
         "schermen": "schermen", "below_pinned": "geschiedenis", "all_apps_view": "lijst"}

# The style pictures, in the order of OPTIES (the default first).
_STIJL_UITLEG = {"vast": ("over de hele breedte, aan de rand", "across the whole width, at the edge"),
                 "zwevend": ("los van de rand, van glas", "off the edge, made of glass"),
                 "dock": ("alleen zo breed als je apps", "only as wide as your apps")}
STIJLEN = [(waarde, (nl, en), _STIJL_UITLEG[waarde]) for waarde, nl, en in OPTIES[0][3]]


def opties_hier(sleutel: str, opties: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """The values of a choice that this desktop has (bugos-shell has no left-hand bar, Plasma no bar on every
    screen). The example mode has them all: Settings search is made from it."""
    if bi.VOORBEELD:
        return opties
    weg = NIET_IN_SCHIL.get(sleutel, set()) if schil() else NIET_OP_PLASMA.get(sleutel, set())
    return [o for o in opties if o[0] not in weg]


def schil() -> bool:
    """Is this the new BugOS desktop (bugos-shell)? The example mode shows everything."""
    return os.environ.get("BUGOS_SCHIL") == "1" and not bi.VOORBEELD


def lees_stand(uit: str) -> dict[str, str]:
    """'stijl=vast plek=bottom ...' (bugos-panel taakbalk stand) -> {'stijl': 'vast', ...}; 'geen' -> {}."""
    stand = {}
    for woord in (uit or "").split():
        sleutel, _is, waarde = woord.partition("=")
        if _is and sleutel and waarde:
            stand[sleutel] = waarde
    return stand


def taakbalk_stand() -> dict[str, str]:
    """The settings of the taskbar: on the new desktop all from its own file; on the classic one (Plasma) from
    bugos-panel, plus size and alignment of the new desktop's taskbar."""
    if schil():
        return bi.taakbalkstijl()
    if bi.VOORBEELD:
        stand = dict(VOORBEELD_STAND)
    else:
        code, uit = draai("bugos-panel", "taakbalk", "stand", timeout=15)
        stand = lees_stand(uit) if code == 0 else {}
    eigen = bi.taakbalkstijl()
    stand["uitlijning"] = eigen["uitlijning"]
    stand["tray"] = eigen["tray"]
    if "grootte" not in stand:
        stand["grootte"] = eigen["grootte"]
    return stand


def zet_taakbalk(sleutel: str, waarde: str) -> bool:
    """Change one setting. On the new desktop every choice goes to its own file (it sees that at once). On the classic
    desktop the choice goes to bugos-panel; size and alignment also go to the new desktop's file, and so do the
    choices for its start menu (only there)."""
    if sleutel in bi.START_MENU_CHOICES:
        return bi.set_start_menu_style(**{sleutel: waarde})
    if schil():
        return bi.zet_taakbalkstijl(**{sleutel: waarde})
    ok = True
    if sleutel in ("grootte", "uitlijning", "tray"):
        ok = bi.zet_taakbalkstijl(**{sleutel: waarde})
    if sleutel in ALLEEN_SCHIL:
        return ok
    if bi.VOORBEELD:
        VOORBEELD_STAND[sleutel] = waarde
        return ok
    return ok and draai("bugos-panel", "taakbalk", "zet", sleutel, waarde, timeout=20)[0] == 0


def samenvatting(stand: dict[str, str]) -> str:
    """'Vast, in het midden, normaal' for the Taskbar row on Appearance."""
    delen = []
    stijl = next((s for s in STIJLEN if s[0] == stand.get("stijl")), None)
    if stijl:
        delen.append(t(*stijl[1]))
    for sleutel in ("uitlijning", "grootte"):
        opties = next(o[3] for o in OPTIES if o[0] == sleutel)
        keus = next((o for o in opties if o[0] == stand.get(sleutel)), None)
        if keus:
            delen.append(t(keus[1], keus[2]))
    if not delen:
        return ""
    tekst = ", ".join(delen)
    return tekst[:1].upper() + tekst[1:].lower()


class StijlPlaatje(QPushButton):
    """A small picture of a taskbar style: floating (a glass bar off the edge), fixed (across the whole width) or
    dock (only as wide as the apps). Chosen: a red outline, like the theme and background pictures."""

    def __init__(self, stijl: str, naam: str):
        super().__init__()
        self.stijl = stijl
        self.setObjectName("stijlplaatje")
        ring_around(self, 11)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(naam)
        self.setToolTip(platte_tip(naam))
        self.setMinimumSize(px(88), px(84))   # three side by side fit on half a 1280 px screen (B-02)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(px(220), px(112))

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        # The 'desktop': the same deep colour in light and dark, like a photo would be.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2B1F26"))
        p.drawRoundedRect(r, 8, 8)
        balk_h = max(10.0, r.height() * 0.16)
        if self.stijl == "vast":
            pad = QRectF(r.left(), r.bottom() - balk_h, r.width(), balk_h)
            p.save()
            p.setClipRect(pad)
            p.setBrush(QColor("#141518"))
            p.drawRoundedRect(r, 8, 8)
            p.restore()
        else:
            breed = r.width() - 12 if self.stijl == "zwevend" else r.width() * 0.3
            balk = QRectF(r.center().x() - breed / 2, r.bottom() - balk_h - 6, breed, balk_h)
            p.setBrush(QColor(255, 255, 255, 60))
            p.setPen(QPen(QColor(255, 255, 255, 90), 1))
            p.drawRoundedRect(balk, 4, 4)
        if self.isChecked() or self.underMouse():
            p.setPen(QPen(QColor(K["accent"] if self.isChecked() else K["rand_sterk"]), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        p.end()


class ChoiceRow(Rij):
    """One choice of the taskbar or of Start: a row like on every other page, with the values next to each other."""

    def __init__(self, key: str, title: str, line: str, options: list[tuple[str, str, str]]):
        self.segment = Keuzes([(value, t(nl, en)) for value, nl, en in options])
        super().__init__(ICONS.get(key, "taakbalk"), title, line, self.segment)
        self.waarden = [o[0] for o in options]
        self.buttons = list(self.segment.knoppen.values())

    def zet(self, waarde: str | None) -> None:
        self.segment.zet(waarde)


class _Choices(Schakelaars, Blad):
    """What the pages Taskbar and Start menu share: rows of choices that are saved at once and read back."""

    kaarten: dict[str, ChoiceRow]
    deps: deps.Notes

    def rows(self, card, options: list[tuple], keys: tuple[str, ...] | None = None) -> None:
        for key, title, line, values in options:
            if (keys is not None and key not in keys) or (key in ALLEEN_SCHIL and not (schil() or bi.VOORBEELD)):
                continue
            values = opties_hier(key, values)
            if len(values) < 2:
                log_hidden(f"Taskbar: {title[1]}", f"this desktop only has {values[0][2]!r}")
                continue
            if key == "plek" and schil():
                line = PLEK_SCHIL
            row = ChoiceRow(key, t(*title), t(*line), values)
            row.segment.gekozen.connect(lambda value, k=key: self.kies(k, value))
            self.kaarten[key] = card.voeg(row)

    def kies(self, sleutel: str, waarde: str) -> None:
        def klaar(ok) -> None:
            if ok:
                self.melding.toon(t("Klaar.", "Done."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet. Probeer het nog eens.", "That did not work. Try again."), "fout")
                self.ververs()
        in_order(self, lambda: zet_taakbalk(sleutel, waarde), klaar)


class StartMenuPage(_Choices):
    sleutel, icoon = "startmenu", "apps"
    titel_nl, titel_en = "Startmenu", "Start menu"
    uitleg_nl = "Wat Start laat zien."
    uitleg_en = "What Start shows."
    zoekwoorden = ("startmenu start vastgezet alle apps onlangs gebruikt lijst raster windows-toets "
                   "start menu pinned all apps recently used recent list grid windows key")

    def bouw(self) -> None:
        self.kaarten = {}
        self.deps = deps.Notes(self)
        # The choices are of the menu of the new desktop. Below Pinned decides whether List or Grid matters; Recently used is
        # empty when nothing is remembered (bugos_settings_dependencies).
        if schil() or bi.VOORBEELD:
            card = kaart_zonder_kop(self.lay)
            self.rows(card, START_OPTIONS)
            self.kaarten["below_pinned"].segment.gekozen.connect(lambda value: self.deps.update(below_pinned=value))
            self.deps.attach("taskbar-all-apps-view", self.kaarten["all_apps_view"])
            self.deps.attach("taskbar-recently-used-privacy", self.kaarten["below_pinned"])
            self.toon_stand(bi.start_menu_style())
        # The classic desktop: bugos-panel puts this menu on Plasma's bar. The new desktop always has it.
        if not schil():
            card = kaart_zonder_kop(self.lay)
            card.voeg(Rij("menu", t("BugOS-startmenu", "BugOS start menu"),
                          t("De Windows-toets of Alt+F1 opent het. Uit: het eenvoudige menu van het klassieke bureaublad.",
                            "The Windows key or Alt+F1 opens it. Off: the plain menu of the classic desktop."),
                          self.schakel("bugos-panel", "startmenu")))

    def toon_stand(self, stand: dict[str, str]) -> None:
        for key, row in self.kaarten.items():
            row.zet(stand.get(key))
        self.deps.update(below_pinned=stand.get("below_pinned", bi.START_MENU_CHOICES["below_pinned"][0]))

    def ververs(self) -> None:
        if self.kaarten:
            op_achtergrond(self, bi.start_menu_style, lambda stand: self.toon_stand(stand or {}))
            op_achtergrond(self, bi.onthoud_recent, lambda on: self.deps.update(remember_recent=on is not False))
        self.ververs_schakels()
        self.deps.refresh()


class TaakbalkPagina(_Choices):
    sleutel, icoon = "taakbalk", "taakbalk"
    titel_nl, titel_en = "Taakbalk", "Taskbar"
    uitleg_nl = "Stijl, plek en wat er op de balk staat."
    uitleg_en = "Style, place and what is on the bar."
    zoekwoorden = ("taakbalk balk zwevend vast dock verbergen klok seconden zoeken snelmenu vastzetten "
                   "taskbar bar floating fixed dock auto hide clock seconds search quick menu pin panel")

    def bouw(self) -> None:
        self.kaarten = {}
        self.stijlen: dict[str, StijlPlaatje] = {}
        eigen = schil()
        # Style: three pictures (fixed, floating, dock), on both desktops.
        self.stijl_kaart = Kaart(marge=18, ruimte=10)
        kop = QHBoxLayout()
        kop.setSpacing(10)
        kop.addWidget(label(t("Stijl", "Style"), "kop3", wrap=False))
        kop.addWidget(label(t("Hoe de balk eruitziet.", "How the bar looks."), "klein", wrap=False), 1)
        self.stijl_kaart.lay.addLayout(kop)
        rij = QHBoxLayout()
        rij.setSpacing(12)
        groep = self.stijl_groep = QButtonGroup(self)
        for stijl, naam, uitleg in STIJLEN:
            kolom = QVBoxLayout()
            kolom.setSpacing(6)
            plaatje = StijlPlaatje(stijl, t(*naam))
            plaatje.clicked.connect(lambda _c=False, s=stijl: self.kies("stijl", s))
            groep.addButton(plaatje)
            self.stijlen[stijl] = plaatje
            kolom.addWidget(plaatje)
            kolom.addWidget(label(f"<b>{t(*naam)}</b> · {t(*uitleg)}", "klein", rijk=True))
            kolom.addStretch(1)   # the words begin at the same height, also when one of the three needs two lines
            rij.addLayout(kolom, 1)
        self.stijl_kaart.lay.addLayout(rij)
        self.lay.addWidget(self.stijl_kaart)
        self.rows(self.kaart(t("Plek en gedrag", "Position and behaviour")), OPTIES,
                  ("plek", "uitlijning", "tray", "grootte", "verbergen", "schermen"))
        self.rows(self.kaart(t("Op de balk", "On the bar")), OPTIES, ("zoeken", "namen", "groeperen", "klok", "achtergrond"))
        if "tray" in self.kaarten:
            beta_row(self.kaarten["tray"], "taakbalk", "clock-and-quick-menu")
        # Settings that affect each other (bugos_settings_dependencies): True black and a contrast theme make the bar solid
        # whatever its background, and so does Light mode on the classic desktop.
        self.deps = deps.Notes(self)
        self.deps.facts["shell_taskbar"] = eigen or bi.VOORBEELD
        for key, row in (("taskbar-background-true-black", "achtergrond"), ("taskbar-background-contrast", "achtergrond"),
                         ("taskbar-background-light-mode", "achtergrond"), ("taskbar-tray-dock", "tray")):
            if row in self.kaarten:
                self.deps.attach(key, self.kaarten[row])
        # What is set now. The new desktop: its own file (quick, and complete). The classic desktop: only what is ours
        # (size and alignment, and Start); Plasma's own state, the style among it, comes from bugos-panel when the page
        # refreshes (ververs). Until then no style picture is checked: example data must not claim a style.
        if bi.VOORBEELD:
            self.toon_stand(taakbalk_stand())
        elif eigen:
            self.toon_stand(bi.taakbalkstijl())
        else:
            eigen_stijl = bi.taakbalkstijl()
            self.toon_stand({"grootte": eigen_stijl["grootte"], "uitlijning": eigen_stijl["uitlijning"],
                             "tray": eigen_stijl["tray"]})
        # The quick menu on the classic taskbar (bugos-panel puts it on Plasma's bar). The new desktop always has it.
        if eigen:
            return
        kaart_zonder_kop(self.lay).voeg(Rij(
            "schakelaar", t("Snelmenu op de taakbalk", "Quick menu on the taskbar"),
            t("Knoppen voor wifi, bluetooth, niet storen, nachtlampje, donker en game-modus, en het volume.",
              "Buttons for Wi-Fi, Bluetooth, do not disturb, night light, dark and game mode, and the volume."),
            self.schakel("bugos-panel", "snelmenu")))

    def toon_stand(self, stand: dict[str, str]) -> None:
        """Show what is set now. A choice Plasma did not report (no taskbar, an old Plasma) keeps its default; a style it
        did not report shows no picture checked."""
        if stand.get("stijl") in self.stijlen:
            self.stijlen[stand["stijl"]].setChecked(True)
        else:
            # An exclusive group never lets the last checked button go: let go of exclusivity for a moment.
            self.stijl_groep.setExclusive(False)
            for plaatje in self.stijlen.values():
                plaatje.setChecked(False)
            self.stijl_groep.setExclusive(True)
        for sleutel, kaart in self.kaarten.items():
            kaart.zet(stand.get(sleutel))
        if getattr(self, "deps", None) is not None and stand.get("stijl") in self.stijlen:
            self.deps.update(taskbar_style=stand["stijl"])

    def thema_veranderd(self) -> None:
        self.deps.refresh()   # True black only counts in dark

    def ververs(self) -> None:
        op_achtergrond(self, taakbalk_stand, lambda stand: self.toon_stand(stand or {}))
        self.ververs_schakels()
        self.deps.refresh()

    def kies(self, sleutel: str, waarde: str) -> None:
        if sleutel == "stijl":
            self.deps.update(taskbar_style=waarde)   # Clock and quick menu only works with the dock
        super().kies(sleutel, waarde)
