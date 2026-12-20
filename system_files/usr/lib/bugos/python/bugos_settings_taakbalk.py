"""BugOS Settings: the Taskbar page (step 6b), reached from Display and appearance > Appearance > Taskbar.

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
from bugos_ui import K, Kaart, Rij, Segment, draai, label, px, ring_zichtbaar, sectie, t
from bugos_settings_onderdelen import Blad, Kolommen, beta_next_to, op_achtergrond
from bugos_settings_systeem import Schakelaars
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout

# What the example mode (screenshots and tests) shows: the defaults, with the owner's fixed bar (not the design's
# floating one). Only the example mode shows these as the state; elsewhere the page shows what is really set.
VOORBEELD_STAND = {"stijl": "vast", "plek": "bottom", "grootte": "normaal", "verbergen": "none", "namen": "icoon",
                   "zoeken": "uit", "achtergrond": "translucent", "klok": "tijd-datum", "groeperen": "samen"}

# Every choice: key, (title nl, en), (explanation nl, en), [(value, nl, en)]. The first value is the default.
# The style comes first: the owner chose a fixed bar as the default (December 2026); floating and the dock are options.
# The page shows it as three pictures (STIJLEN), the rest as small cards.
OPTIES = [
    ("stijl", ("Stijl", "Style"),
     ("Vast over de hele breedte aan de rand, zwevend los van de rand, of een dock zo breed als je apps.",
      "Fixed across the whole width at the edge, floating off the edge, or a dock as wide as your apps."),
     [("vast", "Vast", "Fixed"), ("zwevend", "Zwevend", "Floating"), ("dock", "Dock", "Dock")]),
    ("plek", ("Plek op het scherm", "Place on the screen"),
     ("Onder, boven, of links als smalle balk van boven naar beneden.",
      "Bottom, top, or on the left as a narrow bar from top to bottom."),
     [("bottom", "Onder", "Bottom"), ("top", "Boven", "Top"), ("left", "Links", "Left")]),
    ("uitlijning", ("Start en je apps", "Start and your apps"),
     ("Links zoals Windows 10, in het midden zoals Windows 11.", "Left like Windows 10, centred like Windows 11."),
     [("midden", "In het midden", "Centred"), ("links", "Links", "Left")]),
    ("tray", ("Klok en snelmenu", "Clock and quick menu"),
     ("In de hoek, of in het midden samen met Start en je apps.",
      "In the corner, or together with Start and your apps."),
     [("corner", "In de hoek", "In the corner"), ("with-apps", "Bij je apps", "With your apps")]),
    ("grootte", ("Grootte", "Size"),
     ("Klein past meer op je scherm; groot is makkelijker te raken.", "Small leaves more room; large is easier to hit."),
     [("normaal", "Normaal", "Normal"), ("klein", "Klein", "Small"), ("groot", "Groot", "Large")]),
    # Plasma has no "only for full screen" (a full-screen window always covers the bar). Its middle choice is
    # "Dodge windows": the bar hides when a window would cover it. That is "Smart" here.
    ("verbergen", ("Automatisch verbergen", "Hide automatically"),
     ("De balk schuift weg en komt terug als je de muis naar de rand beweegt. Slim: alleen als er een venster "
      "onder de balk komt.",
      "The bar slides away and comes back when you move the mouse to the edge. Smart: only when a window would go "
      "under the bar."),
     [("none", "Nooit", "Never"), ("dodgewindows", "Slim", "Smart"), ("autohide", "Altijd", "Always")]),
    ("namen", ("Namen bij apps", "Names next to apps"),
     ("Alleen het icoon, of het icoon met de naam van het venster erbij.",
      "Only the icon, or the icon with the name of the window."),
     [("icoon", "Alleen icoon", "Icon only"), ("met", "Met naam", "With name")]),
    ("zoeken", ("Zoeken", "Search"),
     ("Geen (Start zoekt zodra je typt), een zoekvak of alleen een knop.",
      "None (Start searches as soon as you type), a search box or just a button."),
     [("uit", "Uit", "Off"), ("vak", "Zoekvak", "Search box"), ("knop", "Knop", "Button")]),
    ("achtergrond", ("Achtergrond van de balk", "Background of the bar"),
     ("Glas laat je achtergrond doorschemeren; effen is rustiger en sneller op oude computers.",
      "Glass lets your background shine through; solid is calmer and faster on old computers."),
     [("translucent", "Glas", "Glass"), ("opaque", "Effen", "Solid")]),
    ("klok", ("Klok", "Clock"), ("Wat er rechtsonder staat.", "What the corner shows."),
     [("tijd-datum", "Tijd en datum", "Time and date"), ("tijd", "Alleen tijd", "Time only"),
      ("seconden", "Met seconden", "With seconds")]),
    ("groeperen", ("Vensters van één app", "Windows of one app"),
     ("Drie vensters van Bestanden als één knop, of elk venster een eigen knop.",
      "Three Files windows as one button, or a button for every window."),
     [("samen", "Samen", "Together"), ("los", "Los", "Separate")]),
    ("schermen", ("Meerdere schermen", "Several screens"),
     ("Met een tweede scherm: een balk op elk scherm, of alleen op je hoofdscherm.",
      "With a second screen: a bar on every screen, or only on your main screen."),
     [("elk", "Elk scherm", "Every screen"), ("hoofd", "Hoofdscherm", "Main screen")]),
    ("vastzetten", ("Apps vastzetten", "Pin apps"),
     ("Rechtsklik op een app in de balk of in Start: Vastzetten of Losmaken. Slepen om de volgorde te veranderen.",
      "Right-click an app in the bar or in Start: Pin or Unpin. Drag to change the order."), []),
    ("snelmenu", ("Snelmenu", "Quick menu"),
     ("Open het snelmenu en kies het potlood om knoppen toe te voegen, te verwijderen of te verplaatsen.",
      "Open the quick menu and select the pencil to add, remove or move buttons."),
     []),   # chosen in the quick menu itself (edit mode, like Windows 11): an information card, like Pin apps
]
# The start menu of the new desktop (bugos-shell): the same kind of cards, under the heading "Start". The keys are those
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
# The line of the All apps card. While Below Pinned is not All apps the card is greyed out and says why
# (bugos_settings_dependencies, 'taskbar-all-apps-view').
ALL_APPS_VIEW_TEXT = START_OPTIONS[1][2]
# Choices that only the new desktop (bugos-shell) has, and the ones Plasma has.
ALLEEN_SCHIL = {"uitlijning", "tray"}
VAN_PLASMA = {"plek", "verbergen", "namen", "zoeken", "achtergrond", "klok", "groeperen"}
# What the classic desktop (Plasma) cannot do: a bar on every screen. And what bugos-shell cannot: a bar on the left.
# Those values are left out of the card there.
NIET_OP_PLASMA = {"schermen": {"elk"}}
NIET_IN_SCHIL = {"plek": {"left"}}
# The explanation of 'Several screens' on Plasma, where there is no choice.
SCHERMEN_PLASMA = ("De balk staat op je hoofdscherm. Een balk op elk scherm kun je hier niet kiezen.",
                   "The bar is on your main screen. A bar on every screen is not a choice here.")
# The explanation of 'Place on the screen' on the new desktop, which has no left-hand bar.
PLEK_SCHIL = ("Onderaan of bovenaan je scherm.", "At the bottom or at the top of your screen.")
# The style pictures, in the order of OPTIES (the default first).
_STIJL_UITLEG = {"vast": ("over de hele breedte, aan de rand", "across the whole width, at the edge"),
                 "zwevend": ("los van de rand, van glas", "off the edge, made of glass"),
                 "dock": ("alleen zo breed als je apps, klok in de hoek", "only as wide as your apps, clock in the corner")}
STIJLEN = [(waarde, (nl, en), _STIJL_UITLEG[waarde]) for waarde, nl, en in OPTIES[0][3]]


def opties_hier(sleutel: str, opties: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """The values of a choice that this desktop has (bugos-shell has no left-hand bar, Plasma no bar on every
    screen)."""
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
        stand = bi.taakbalkstijl()
        stand.update(bi.start_menu_style())
        return stand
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
    stand.update(bi.start_menu_style())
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
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(naam)
        self.setToolTip(naam)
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
        if self.isChecked() or self.underMouse() or ring_zichtbaar(self):
            kleur = QColor(K["accent"]) if self.isChecked() else QColor(K["rand_sterk"])
            pen = QPen(kleur, 2)
            if ring_zichtbaar(self) and not self.isChecked():
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        p.end()


class OptieKaart(Kaart):
    """One choice of the taskbar as a small card: a title, a grey line, and a segmented choice under it.

    With fewer than two values there is nothing to choose: the card only explains (no one-button selector that looks
    like a setting but changes nothing)."""

    def __init__(self, titel: str, uitleg: str, opties: list[tuple[str, str, str]]):
        super().__init__(marge=18, ruimte=8)
        self.kop = label(titel, "kop3", wrap=False)
        self.lay.addWidget(self.kop)
        self.uitleg = label(uitleg, "klein")
        self.lay.addWidget(self.uitleg)
        self.waarden = [o[0] for o in opties]
        self.segment = Segment([t(o[1], o[2]) for o in opties], 0, titel) if len(opties) > 1 else None
        if self.segment is not None:
            self.lay.addWidget(self.segment, 0, Qt.AlignmentFlag.AlignLeft)
        self.lay.addStretch(1)

    def zet(self, waarde: str | None) -> None:
        if self.segment is not None and waarde in self.waarden:
            self.segment.zet(self.waarden.index(waarde))


class TaakbalkPagina(Schakelaars, Blad):
    sleutel, icoon = "taakbalk", "laptop"
    titel_nl, titel_en = "Taakbalk", "Taskbar"
    uitleg_nl = "Hoe de balk onderaan je scherm eruitziet, wat erop staat, en wat Start laat zien."
    uitleg_en = "How the bar at the bottom of your screen looks, what is on it, and what Start shows."
    zoekwoorden = ("taakbalk balk zwevend vast dock verbergen klok seconden zoeken startmenu snelmenu vastzetten "
                   "alle apps onlangs gebruikt lijst raster "
                   "taskbar bar floating fixed dock auto hide clock seconds search start menu quick menu pin panel "
                   "all apps recently used recent list grid")

    def bouw(self) -> None:
        self.kaarten: dict[str, OptieKaart] = {}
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
            rij.addLayout(kolom, 1)
        self.stijl_kaart.lay.addLayout(rij)
        self.lay.addWidget(self.stijl_kaart)
        # The other choices as small cards, three next to each other (two or one on a narrow window).
        self.raster = Kolommen(12)
        for sleutel, titel, uitleg, opties in OPTIES:
            if sleutel == "stijl":
                continue   # the pictures above
            if sleutel in ALLEEN_SCHIL and not (eigen or bi.VOORBEELD):
                continue
            opties = opties_hier(sleutel, opties)
            if sleutel == "schermen" and not eigen:
                uitleg = SCHERMEN_PLASMA
            elif sleutel == "plek" and eigen:
                uitleg = PLEK_SCHIL
            kaart = OptieKaart(t(*titel), t(*uitleg), opties)
            if kaart.segment is not None:
                kaart.segment.gekozen.connect(lambda i, s=sleutel, k=kaart: self.kies(s, k.waarden[i]))
            self.kaarten[sleutel] = kaart
            self.raster.voeg(kaart)
            if sleutel == "tray":
                beta_next_to(kaart.kop, "taakbalk", "section-clock-and-quick-menu")
        self.lay.addWidget(self.raster)
        # Start (only the new desktop): what it shows below Pinned, and how All apps looks. Grid only matters with
        # All apps, so it is greyed out with the other two.
        self.start_raster = None
        if eigen or bi.VOORBEELD:
            self.lay.addWidget(sectie(t("Start", "Start")))
            self.start_raster = Kolommen(12)
            for sleutel, titel, uitleg, opties in START_OPTIONS:
                kaart = OptieKaart(t(*titel), t(*uitleg), opties)
                kaart.segment.gekozen.connect(lambda i, s=sleutel, k=kaart: self.kies(s, k.waarden[i]))
                self.kaarten[sleutel] = kaart
                self.start_raster.voeg(kaart)
            below = self.kaarten["below_pinned"]
            below.segment.gekozen.connect(lambda i, k=below: self.toon_start_weergave(k.waarden[i] == "all"))
            self.lay.addWidget(self.start_raster)
        # Settings that affect each other (bugos_settings_dependencies): True black makes the bar solid black whatever
        # its background; List or Grid is only about All apps.
        self.deps = deps.Notes(self)
        self.deps.facts["shell_taskbar"] = eigen or bi.VOORBEELD
        for key, card in (("taskbar-background-true-black", "achtergrond"), ("taskbar-all-apps-view", "all_apps_view"),
                          ("taskbar-tray-dock", "tray")):
            kaart = self.kaarten.get(card)
            if kaart is not None and kaart.segment is not None:
                self.deps.attach(key, layout=kaart.lay, index=2, blocks=[kaart.segment])
        # What is set now. The new desktop: its own file (quick, and complete). The classic desktop: only what is ours
        # (size and alignment, and Start); Plasma's own state, the style among it, comes from bugos-panel when the page
        # refreshes (ververs). Until then no style picture is checked: example data must not claim a style.
        if bi.VOORBEELD:
            self.toon_stand(taakbalk_stand())
        elif eigen:
            self.toon_stand({**bi.taakbalkstijl(), **bi.start_menu_style()})
        else:
            eigen_stijl = bi.taakbalkstijl()
            self.toon_stand({"grootte": eigen_stijl["grootte"], "uitlijning": eigen_stijl["uitlijning"],
                             "tray": eigen_stijl["tray"],
                             **bi.start_menu_style()})
        # The BugOS start menu and quick menu on the classic taskbar (bugos-panel puts them on Plasma's bar). The new
        # desktop always has them: there 'BugOS start menu: off' would only confuse.
        if eigen:
            return
        g = self.kaart(t("Op de taakbalk", "On the taskbar"))
        for onderdeel, ic, (nl, en), (unl, uen) in (
                ("startmenu", "apps", ("BugOS-startmenu", "BugOS start menu"),
                 ("De Windows-toets of Alt+F1 opent het. Uit: het eenvoudige menu van KDE.",
                  "The Windows key or Alt+F1 opens it. Off: KDE's plain menu.")),
                ("snelmenu", "schakelaar", ("Snelmenu op de taakbalk", "Quick menu on the taskbar"),
                 ("Knoppen voor wifi, bluetooth, niet storen, nachtlampje, donker en game-modus, en het volume.",
                  "Buttons for Wi-Fi, Bluetooth, do not disturb, night light, dark and game mode, and the volume."))):
            g.voeg(Rij(ic, t(nl, en), t(unl, uen), self.schakel("bugos-panel", onderdeel)))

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
        if "below_pinned" in self.kaarten:
            default = bi.START_MENU_CHOICES["below_pinned"][0]
            self.toon_start_weergave(stand.get("below_pinned", default) == "all")

    def toon_start_weergave(self, alle_apps: bool) -> None:
        """List or grid is only about All apps: with Recently used or nothing below Pinned it is greyed out, and a line
        on it says which choice turns it on, with a link to it (bugos_settings_dependencies)."""
        if getattr(self, "deps", None) is not None:
            self.deps.update(below_pinned="all" if alle_apps else "not-all")

    def thema_veranderd(self) -> None:
        self.deps.refresh()   # True black only counts in dark

    def ververs(self) -> None:
        op_achtergrond(self, taakbalk_stand, lambda stand: self.toon_stand(stand or {}))
        self.ververs_schakels()
        self.deps.refresh()

    def kies(self, sleutel: str, waarde: str) -> None:
        if sleutel == "stijl":
            self.deps.update(taskbar_style=waarde)   # Clock and quick menu only works with the dock
        def klaar(ok) -> None:
            if ok:
                self.melding.toon(t("Klaar.", "Done."), "goed")
            else:
                self.melding.toon(t("Dat lukte niet. Staat de taakbalk er wel?",
                                    "That did not work. Is the taskbar there?"), "fout")
                self.ververs()
        op_achtergrond(self, lambda: zet_taakbalk(sleutel, waarde), klaar)
