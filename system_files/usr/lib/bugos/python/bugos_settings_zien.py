"""BugOS Settings: the Accessibility page (key 'zien', formerly Easier to see), and Mouse and touchpad."""

from __future__ import annotations

import threading

import bugos_config as bi
import bugos_gear as gear
import bugos_settings_dependencies as deps
from bugos_ui import Groep, Knop, Rij, bestaat, label, px, schermmaat, sectie, start, t
from bugos_settings_onderdelen import (Blad, Doorloop, Follow, Keuzes, Regelaar, beta_row, in_order, log_hidden, menu_bij,
                                       op_achtergrond, schuifje, tegelijk, run_dialog)
from bugos_settings_outside import Outside
from bugos_settings_shortcuts import in_words, show_keys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QScrollArea, QSlider, QVBoxLayout, QWidget


# ========================================================== accessibility ===
# Settings > Accessibility (the page key stays 'zien', so links and the Start menu keep working), like Windows 11's
# Accessibility: Vision (text size, visual effects, mouse pointer, magnifier, colour filters), Hearing (mono audio,
# flashing the screen for alerts, live captions) and Interaction (keyboard, mouse keys, on-screen keyboard, screen
# reader). Every row is a real KDE/KWin setting (bugos_config_zien); what this image or this KWin cannot do is not
# shown, and why goes to the journal (log_hidden). Contrast themes are a later addition to the Vision card (wave 6).

FILTER_NAMES = {"uit": ("Uit", "Off"), "grijs": ("Grijswaarden", "Grayscale"),
                "deuteranopie": ("Rood-groen (groen zwak, deuteranopie)", "Red-green (green weak, deuteranopia)"),
                "protanopie": ("Rood-groen (rood zwak, protanopie)", "Red-green (red weak, protanopia)"),
                "tritanopie": ("Blauw-geel (tritanopie)", "Blue-yellow (tritanopia)")}


def filter_name(key: str) -> str:
    return t(*FILTER_NAMES.get(key, FILTER_NAMES["uit"]))


class ZienPagina(Blad):
    sleutel, icoon = "zien", "oog"
    titel_nl, titel_en = "Toegankelijkheid", "Accessibility"
    uitleg_nl = "Tekstgrootte, aanwijzer, vergrootglas, kleurfilters, geluid, ondertiteling en toetsenbord."
    uitleg_en = "Text size, pointer, magnifier, colour filters, audio, captions and keyboard."
    zoekwoorden = ("lettergrootte tekstgrootte vergroten zien ogen bril slecht groot grote letters tekst lettertype muisaanwijzer cursor vergrootglas "
                   "inzoomen zoom toegankelijkheid plaktoetsen langzame toetsen stuitertoetsen schermlezer voorlezen "
                   "animaties beweging kleurenblind kleurfilter grijs omkeren mono geluid flitsen ondertiteling "
                   "schermtoetsenbord muistoetsen easier to see "
                   "accessibility eyes vision big large text letters font size mouse pointer cursor magnifier zoom "
                   "sticky keys slow keys bounce keys filter keys screen reader narrator read aloud orca animations "
                   "reduce motion visual effects colour color filters colorblind grayscale invert mono audio flash "
                   "live captions subtitles on-screen keyboard mouse keys hearing interaction")
    setting_keywords = {"animation-effects": "reduce motion minder beweging animaties",
                        "large-text": "big letters bigger font size grote letters groter lettertype",
                        "shake-the-mouse-to-find-the-pointer": "lost locate cursor muisaanwijzer kwijt zoeken",
                        "zoom": "magnifier vergrootglas bring the whole screen closer het hele scherm dichterbij halen",
                        "colour-filter": "color filter kleurenblind colorblind grayscale grijswaarden",
                        "mono-audio": "mono geluid één kanaal one channel",
                        "live-captions": "ondertitels subtitles captions",
                        "screen-reader": "narrator verteller orca"}
    kde = "kcm_access"

    def bouw(self) -> None:
        self.deps = deps.Notes(self)   # settings that affect each other (bugos_settings_dependencies)
        # ---- vision
        g = self.kaart(t("Zien", "Vision"))
        self.tekst = schuifje(False, lambda aan: self.zet(bi.zet_grote_tekst, aan, t("Klaar. Open apps die al open "
                                                                                     "staan opnieuw.",
                                                                                     "Done. Reopen apps that are "
                                                                                     "already open.")))
        g.voeg(Rij("letter", t("Grote tekst", "Large text"),
                   t("In menu's, knoppen en vensters", "In menus, buttons and windows"), self.tekst))
        self.animaties = schuifje(True, lambda aan: self.zet(bi.zet_animaties, aan))
        self.animaties_rij = Rij("ster", t("Animatie-effecten", "Animation effects"),
                                 t("Vensters en menu's vervagen en schuiven", "Windows and menus fade and slide"),
                                 self.animaties)
        g.voeg(beta_row(self.animaties_rij, "zien", "animation-effects"))
        self.deps.attach("accessibility-animations-light-mode", self.animaties_rij)
        self.aanwijzer = schuifje(False, lambda aan: self.zet(bi.zet_grote_aanwijzer, aan))
        g.voeg(Rij("muis", t("Grote muisaanwijzer", "Big mouse pointer"), t("Twee keer zo groot", "Twice as big"),
                   self.aanwijzer))
        self.kleur = Keuzes([("zwart", t("Zwart", "Black")), ("wit", t("Wit", "White"))])
        self.kleur.gekozen.connect(lambda k: self.zet(bi.zet_aanwijzer_kleur, k))
        self.kleur_rij = beta_row(Rij("palet", t("Kleur van de aanwijzer", "Pointer colour"), "", self.kleur),
                                  "zien", "pointer-colour")
        g.voeg(self.kleur_rij)
        self.schud = schuifje(True, lambda aan: self.zet(bi.zet_schud_aanwijzer, aan))
        g.voeg(Rij("zoek", t("Schud de muis om de aanwijzer te vinden", "Shake the mouse to find the pointer"),
                   t("De aanwijzer wordt even groot", "The pointer grows for a moment"),
                   self.schud))
        # Text cursor thickness (Windows has it): Plasma 6 has no system-wide setting for it, so no row.
        log_hidden("Text cursor thickness", "Plasma 6 has no system-wide text cursor width")
        contrast = Rij("contrast", t("Contrastthema's", "Contrast themes"),
                       t("Kleuren met veel contrast", "High-contrast colours"), klikbaar=True)
        contrast.geklikt.connect(lambda: self.venster.ga_naar("contrast"))
        g.voeg(contrast)
        g2 = self.kaart(t("Vergrootglas", "Magnifier"))
        knoppen = QWidget()
        # Doorloop: op een half scherm (640 px) gaat 'Normaal' naar een tweede regel (B-02).
        kl = Doorloop(8)
        knoppen.setLayout(kl)
        kl.setContentsMargins(0, 0, 0, 0)
        for tekst, stap in ((t("Inzoomen", "Zoom in"), 1), (t("Uitzoomen", "Zoom out"), -1),
                            (t("Normaal", "Normal"), 0)):
            k = Knop(tekst, "gewoon")
            k.clicked.connect(lambda _c=False, s=stap: self.zoom(s))
            kl.addWidget(k)
        self.zoom_row = Rij("oog", t("Zoom", "Zoom"), t("Windows-toets en + of −", "Windows key and + or −"), knoppen)
        g2.voeg(self.zoom_row)
        self.zoom_keys = {"Win + =": "Win + =", "Win + -": "Win + -"}   # the standard ones, and what they are now
        # ---- colour filters (KWin's colour blindness correction and invert effects)
        self.filter_kaart = self.kaart(t("Kleurfilters", "Colour filters"))
        self.filter_kop = self.lay.itemAt(self.lay.indexOf(self.filter_kaart) - 1).widget()
        self.filter_knop = Knop(filter_name("uit"), "gewoon", "lijn:onder")
        self.filter_knop.setLayoutDirection(Qt.LayoutDirection.RightToLeft)   # the arrow on the right
        self.filter_knop.clicked.connect(self.kies_filter)
        self.filters: list[str] = []
        self.filter_nu = "uit"
        self.filter_rij = beta_row(Rij("palet", t("Kleurfilter", "Colour filter"),
                                       t("Voor kleurenblindheid, of alles in grijs",
                                         "For colour blindness, or greyscale"), self.filter_knop),
                                   "zien", "colour-filter")
        self.filter_kaart.voeg(self.filter_rij)
        omkeren = Knop(t("Omkeren", "Invert"), "gewoon", "lijn:contrast")
        omkeren.clicked.connect(lambda _c=False: op_achtergrond(self, bi.kleuren_omkeren, lambda ok: None if ok else
                                                                self.melding.toon(t("Dat lukte niet.",
                                                                                    "That did not work."), "fout")))
        self.omkeren_rij = beta_row(Rij("verversen", t("Kleuren omkeren", "Invert colours"),
                                        in_words("Win + Ctrl + I"), omkeren), "zien", "invert-colours")
        self.filter_kaart.voeg(self.omkeren_rij)
        # ---- hearing
        self.horen_kaart = self.kaart(t("Horen", "Hearing"))
        self.horen_kop = self.lay.itemAt(self.lay.indexOf(self.horen_kaart) - 1).widget()
        self.mono = schuifje(False, lambda aan: self.zet(bi.zet_mono, aan))
        self.mono_rij = beta_row(Rij("geluid", t("Mono-audio", "Mono audio"),
                                     t("Links en rechts samen op elke luidspreker", "Left and right together on every "
                                       "speaker"), self.mono), "zien", "mono-audio")
        self.horen_kaart.voeg(self.mono_rij)
        self.flits = schuifje(False, lambda aan: self.zet(bi.zet_flits, aan))
        self.flits_rij = beta_row(Rij("bel", t("Scherm laten flitsen bij waarschuwingen", "Flash the screen for alerts"),
                                      t("Bij het geluid van een waarschuwing",
                                        "With the sound of an alert"), self.flits),
                                  "zien", "flash-the-screen-for-alerts")
        self.horen_kaart.voeg(self.flits_rij)
        self.captions_knop = Knop(t("Downloaden in de Winkel", "Get it in the Store"), "gewoon", "lijn:download")
        self.captions_knop.clicked.connect(self.live_captions)
        self.captions_rij = beta_row(Rij("ondertitel", t("Live ondertiteling", "Live captions"),
                                         t("Ondertitels bij alles wat je hoort (Engels)",
                                           "Captions for everything you hear (English)"), self.captions_knop),
                                     "zien", "live-captions")
        self.horen_kaart.voeg(self.captions_rij)
        self.captions_geinstalleerd = False
        # ---- interaction: keyboard, mouse keys, on-screen keyboard, screen reader
        g3 = self.kaart(t("Toetsenbord en voorlezen", "Keyboard and reading aloud"))
        self.plak = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("plaktoetsen", a), aan))
        g3.voeg(Rij("toetsenbord", t("Plaktoetsen", "Sticky keys"),
                    t("Druk toetscombinaties toets voor toets in",
                      "Press key combinations one key at a time"), self.plak))
        self.langzaam = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("langzame_toetsen", a), aan))
        g3.voeg(Rij("klok", t("Langzame toetsen", "Slow keys"),
                    t("Een toets telt pas als je hem even vasthoudt",
                      "A key only counts when you hold it a moment"), self.langzaam))
        self.stuiter = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("stuitertoetsen", a), aan))
        g3.voeg(beta_row(Rij("herhaal", t("Stuitertoetsen", "Bounce keys"),
                             t("Een toets die snel twee keer wordt ingedrukt, telt één keer",
                               "A key pressed twice quickly counts once"), self.stuiter), "zien", "bounce-keys"))
        self.muistoetsen = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("muistoetsen", a), aan))
        g3.voeg(beta_row(Rij("muis", t("Muistoetsen", "Mouse keys"),
                             t("De aanwijzer bewegen met het numerieke toetsenblok",
                               "Move the pointer with the numeric keypad"), self.muistoetsen), "zien", "mouse-keys"))
        self.osk = Keuzes([("never", t("Nooit", "Never")), ("touch", t("Bij aanraken", "With touch")),
                           ("always", t("Altijd", "Always"))])
        self.osk.gekozen.connect(lambda keuze: self.zet(bi.zet_schermtoetsenbord, keuze))
        self.osk_rij = beta_row(Rij("toetsenbord", t("Schermtoetsenbord", "On-screen keyboard"),
                                    t("Verschijnt als je in een tekstveld typt", "Shows when you type in a text field"),
                                    self.osk), "zien", "on-screen-keyboard")
        g3.voeg(self.osk_rij)
        self.lezer = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("schermlezer", a), aan))
        self.lezer_rij = Rij("geluid", t("Schermlezer", "Screen reader"), "", self.lezer)
        self.show_reader_keys("Win + Ctrl + Enter")
        g3.voeg(self.lezer_rij)
        # The quick menu has these four too. (The screen reader is a service of your session.)
        self.quick = Follow(self, lambda: tegelijk(bi.grote_tekst, bi.grote_aanwijzer, lambda: bi.toetshulp("plaktoetsen"),
                                                   lambda: bi.toetshulp("schermlezer")), self.show_quick,
                            wake=Outside(["kdeglobals", "kcminputrc", "kaccessrc",
                                          "systemd/user/graphical-session.target.wants/orca.service"]))

    def ververs(self) -> None:
        self.quick.now()

        def lees():
            return tegelijk(bi.schud_aanwijzer, lambda: bi.toetshulp("langzame_toetsen"), bi.kan_schermlezer,
                            bi.animaties, bi.kan_aanwijzer_kleur, bi.aanwijzer_kleur, bi.kleurfilters, bi.kleurfilter,
                            lambda: bi.kwin_effect("invert"), bi.kan_mono, bi.mono, bi.kan_flits, bi.flits,
                            bi.live_captions, lambda: bi.VOORBEELD or bestaat("bugos-store"),
                            lambda: bi.toetshulp("stuitertoetsen"), lambda: bi.toetshulp("muistoetsen"),
                            bi.schermtoetsenbord_keuzes, bi.schermtoetsenbord)
        op_achtergrond(self, lees, self.toon)
        show_keys(self, {"Win + Ctrl + I": lambda keys: self.omkeren_rij.zet_uitleg(in_words(keys)),
                         "Win + Ctrl + Enter": self.show_reader_keys,
                         **{one: lambda keys, one=one: self.show_zoom_keys(one, keys) for one in self.zoom_keys}})

    def show_reader_keys(self, keys: str) -> None:
        what = t("Leest voor wat op het scherm staat", "Reads aloud what is on the screen")
        self.lezer_rij.zet_uitleg(f"{what} · {in_words(keys)}" if keys else what)

    def show_zoom_keys(self, standard: str, keys: str) -> None:
        self.zoom_keys[standard] = keys
        now = list(self.zoom_keys.values())
        self.zoom_row.zet_uitleg(t("Windows-toets en + of −", "Windows key and + or −") if now == list(self.zoom_keys) else
                                 " · ".join(map(in_words, filter(None, now))) or in_words(""))

    def show_quick(self, answer) -> None:
        for switch, on in zip((self.tekst, self.aanwijzer, self.plak, self.lezer), answer or ()):
            switch.zet_stil(bool(on))

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        (schud, langzaam, kan_lezer, animaties, kan_kleur, kleur, filters, filter_nu, kan_omkeren, kan_mono, mono, kan_flits,
         flits, captions, winkel, stuiter, muistoetsen, osk_keuzes, osk) = uitkomst
        for schuif, aan in ((self.schud, schud), (self.langzaam, langzaam), (self.animaties, animaties), (self.mono, mono),
                            (self.flits, flits), (self.stuiter, stuiter), (self.muistoetsen, muistoetsen)):
            schuif.zet_stil(bool(aan))
        self.osk.knoppen["touch"].setVisible("touch" in osk_keuzes)
        self.osk.zet(osk if osk in osk_keuzes else "never")
        self.kleur.zet(kleur)
        self.filters, self.filter_nu = list(filters or []), filter_nu
        self.filter_knop.setText(filter_name(filter_nu))
        self.captions_geinstalleerd = bool(captions)
        self.captions_knop.setText(t("Openen", "Open") if captions else t("Downloaden in de Winkel",
                                                                          "Get it in the Store"))
        # What this image or this KWin cannot do is not shown; the journal says why.
        for rij, kan, wat, waarom in (
                (self.lezer_rij, kan_lezer, "Screen reader", "Orca is not installed"),
                (self.kleur_rij, kan_kleur, "Pointer colour", "no Breeze_Light cursor theme"),
                (self.filter_rij, bool(self.filters), "Colour filter", "KWin has no colorblindnesscorrection effect"),
                (self.omkeren_rij, kan_omkeren, "Invert colours", "KWin has no invert effect"),
                (self.mono_rij, kan_mono, "Mono audio", f"WirePlumber has no {bi.MONO} setting"),
                (self.flits_rij, kan_flits, "Flash the screen for alerts", "KWin has no systembell effect"),
                (self.captions_rij, captions or winkel, "Live captions", "not installed and no Store"),
                (self.osk_rij, bool(osk_keuzes), "On-screen keyboard", "no Plasma Keyboard or Maliit that KWin "
                 "can show")):
            rij.setVisible(bool(kan))
            if not kan:
                log_hidden(wat, waarom)
        for kaart, kop in ((self.filter_kaart, self.filter_kop), (self.horen_kaart, self.horen_kop)):
            zichtbaar = any(not r.isHidden() for r in kaart.findChildren(Rij))
            kaart.setVisible(zichtbaar)
            kop.setVisible(zichtbaar)
        self.deps.refresh()

    def zet(self, werk, aan, tekst: str = "") -> None:
        def klaar(uit) -> None:
            if uit is False:   # a backend that says it did not work: say so and show the real state
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                self.ververs()
            elif tekst:
                self.melding.toon(tekst, "goed")
        self.quick.change(lambda: werk(aan), klaar)

    def kies_filter(self) -> None:
        menu_bij(self.filter_knop, [("vink" if k == self.filter_nu else "palet", filter_name(k),
                                     lambda k=k: self.zet_filter(k)) for k in ["uit", *self.filters]])

    def zet_filter(self, filter_: str) -> None:
        self.filter_nu = filter_
        self.filter_knop.setText(filter_name(filter_))
        self.zet(bi.zet_kleurfilter, filter_)

    def live_captions(self) -> None:
        if bi.VOORBEELD:
            return
        if self.captions_geinstalleerd:
            start("flatpak", "run", bi.LIVE_CAPTIONS)
        else:
            start("bugos-store", f"appstream://{bi.LIVE_CAPTIONS}")

    def zoom(self, stap: int) -> None:
        in_order(self, lambda: bi.vergrootglas(stap), lambda ok: None if ok else self.melding.toon(
            t("Dat lukte niet.", "That did not work."), "fout"))


# ======================================================== muis en touchpad ===

def keuze_knop(tekst: str) -> Knop:
    """A button that opens a short list, like a drop-down ('1000 Hz ⌄')."""
    k = Knop(tekst, "gewoon", "lijn:onder")
    k.setLayoutDirection(Qt.LayoutDirection.RightToLeft)   # the arrow on the right
    return k


def dialoog_lijst(d: QDialog, titel_tekst: str) -> tuple[QVBoxLayout, Groep]:
    """A dialog with a title and a card of rows that scrolls when the mouse has many buttons or stages. The rows
    keep their own height (a stretch below the card); call lijst_hoogte once the rows are in."""
    d.setWindowTitle(titel_tekst)
    d.setMinimumWidth(schermmaat((px(520), 0))[0][0])
    lay = QVBoxLayout(d)
    lay.setContentsMargins(24, 22, 24, 20)
    lay.setSpacing(12)
    lay.addWidget(label(titel_tekst, "kop2"))
    groep = Groep()
    groep.lay.setContentsMargins(4, 4, 4, 4)
    binnen = QWidget()
    binnen_lay = QVBoxLayout(binnen)
    binnen_lay.setContentsMargins(0, 0, 0, 0)
    binnen_lay.addWidget(groep)
    binnen_lay.addStretch(1)
    vlak = QScrollArea()
    vlak.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
    vlak.setFrameShape(QFrame.Shape.NoFrame)
    vlak.setWidgetResizable(True)
    vlak.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    vlak.setWidget(binnen)
    d.lijst_vlak = vlak
    lay.addWidget(vlak, 1)
    return lay, groep


def lijst_hoogte(d: QDialog, groep: Groep) -> None:
    """The list as tall as its rows, at most px(420) (and never taller than the screen allows): then it scrolls."""
    groep.adjustSize()
    hoog = min(px(420), schermmaat((0, 9999))[0][1] - px(200))
    d.lijst_vlak.setMinimumHeight(min(groep.sizeHint().height(), hoog))


class ButtonsDialog(QDialog):
    """What each button of a gaming mouse does (the active profile). A change is saved to the mouse right away;
    macros and keys are shown, not edited."""

    def __init__(self, ouder: QWidget, profiel: gear.Profile, gekozen):
        super().__init__(ouder)
        self.setModal(True)   # shown with exec(); KWin draws its title bar (own-title-bar, test_kwin_bugos)
        lay, groep = dialoog_lijst(self, t("Knoppen", "Buttons"))
        self.knoppen: dict[str, Knop] = {}
        for b in profiel.buttons:
            keuzes = gear.choices_for(b)
            if keuzes and b.action not in (gear.ACTION_MACRO, gear.ACTION_KEY):
                k = keuze_knop(gear.action_name(b.action, b.value))
                k.setMinimumWidth(px(160))   # the arrows line up under each other
                k.setAccessibleDescription(gear.button_name(b))
                k.clicked.connect(lambda _c=False, x=b, kn=k, ks=keuzes: menu_bij(kn, [
                    ("vink" if gear.action_key(x.action, x.value) == key else "muis",
                     gear.action_label(key), lambda key=key, x=x, kn=kn: self.kies(x, key, kn, gekozen))
                    for key in ks]))
                self.knoppen[b.path] = k
                rechts = k
            else:
                rechts = label(gear.action_name(b.action, b.value), "klein", wrap=False)
            groep.voeg(Rij("muis", gear.button_name(b), "", rechts))
        lijst_hoogte(self, groep)
        knoppen = QHBoxLayout()
        knoppen.addStretch(1)
        klaar = Knop(t("Sluiten", "Close"), "hoofd", "lijn:kruis")
        klaar.clicked.connect(self.accept)
        klaar.setDefault(True)
        knoppen.addWidget(klaar)
        lay.addLayout(knoppen)

    @staticmethod
    def kies(b: gear.Button, key: str, knop: Knop, gekozen) -> None:
        action, value = next((a, v) for k, a, v in gear.ACTIONS if k == key)
        knop.setText(gear.action_label(key))
        gekozen(b, action, value)


class DpiSlider(QWidget):
    """A slider over the DPI values the mouse supports, with the value next to it."""

    def __init__(self, keuzes: list[int], waarde: int):
        super().__init__()
        self.keuzes = keuzes or [waarde]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.balk = QSlider(Qt.Orientation.Horizontal)
        self.balk.setRange(0, len(self.keuzes) - 1)
        self.balk.setMinimumWidth(px(160))
        self.balk.setPageStep(max(1, len(self.keuzes) // 20))
        self.balk.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(self.balk, 1)
        self.getal = label("", "kop3", wrap=False)
        self.getal.setMinimumWidth(px(96))
        self.getal.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.getal)
        self.balk.valueChanged.connect(lambda _i: self.getal.setText(f"{self.waarde()} DPI"))
        self.balk.setValue(self.keuzes.index(gear.nearest(self.keuzes, waarde)))
        self.getal.setText(f"{self.waarde()} DPI")

    def waarde(self) -> int:
        return self.keuzes[self.balk.value()]


class StagesDialog(QDialog):
    """The DPI value of each stage of the active profile. Save writes the changed stages."""

    def __init__(self, ouder: QWidget, profiel: gear.Profile):
        super().__init__(ouder)
        self.setModal(True)   # shown with exec(); KWin draws its title bar (own-title-bar, test_kwin_bugos)
        lay, groep = dialoog_lijst(self, t("DPI-stappen", "DPI stages"))
        self.balken: list[tuple[gear.Stage, DpiSlider]] = []
        for n, s in enumerate((s for s in profiel.stages if s.usable), start=1):
            balk = DpiSlider(s.choices, s.dpi[0])
            balk.balk.setAccessibleName(t("Stap {n}", "Stage {n}").format(n=n))
            self.balken.append((s, balk))
            groep.voeg(Rij("grafiek", t("Stap {n}", "Stage {n}").format(n=n), "", balk))
        lijst_hoogte(self, groep)
        knoppen = QHBoxLayout()
        knoppen.addStretch(1)
        weg = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        weg.clicked.connect(self.reject)
        ok = Knop(t("Opslaan", "Save"), "hoofd", "lijn:opslaan")
        ok.clicked.connect(self.accept)
        ok.setDefault(True)
        knoppen.addWidget(weg)
        knoppen.addWidget(ok)
        lay.addLayout(knoppen)

    def nieuw(self) -> list[tuple[gear.Stage, tuple[int, ...]]]:
        """The stages that changed, with their new DPI (X and Y keep their ratio)."""
        uit = []
        for s, balk in self.balken:
            x = balk.waarde()
            if x == s.dpi[0]:
                continue
            if len(s.dpi) == 2:
                y = x if s.dpi[0] == s.dpi[1] else gear.nearest(s.choices, round(s.dpi[1] * x / s.dpi[0]))
                uit.append((s, (x, y)))
            else:
                uit.append((s, (x,)))
        return uit


class MuisPagina(Blad):
    sleutel, icoon = "muis", "muis"
    titel_nl, titel_en = "Muis en touchpad", "Mouse and touchpad"
    uitleg_nl = "Snelheid van de aanwijzer, klikken en scrollen."
    uitleg_en = "Pointer speed, clicking and scrolling."
    zoekwoorden = ("dubbelklikken dubbelklik muis touchpad aanwijzer cursor snelheid linkshandig scrollen scrollrichting tikken klikken "
                   "dubbelklik mouse touchpad trackpad pointer cursor speed left-handed left handed scrolling "
                   "scroll direction natural scrolling tap click double click "
                   "gaming mouse gamingmuis dpi cpi polling rate report rate hz knoppen buttons profiel profile "
                   "macro batterij battery logitech razer steelseries g hub synapse piper")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"natural-scrolling": "scroll like on a mac reverse inverted direction "
                                             "scrollen zoals op een mac omgekeerd scrollrichting",
                        "polling-rate": "report rate hz rapportagesnelheid"}
    kde = "kcm_mouse"
    COMMIT_MS = 800   # writes to a gaming mouse wait this long for the next change, then one Commit

    def bouw(self) -> None:
        self.vak = QWidget()
        self.vak_lay = QVBoxLayout(self.vak)
        self.vak_lay.setContentsMargins(0, 0, 0, 0)
        self.vak_lay.setSpacing(14)
        self.lay.addWidget(self.vak)
        g = self.kaart(t("Klikken", "Clicking"))
        self.dubbel = schuifje(True, lambda aan: self.save_setting(lambda: bi.zet_dubbelklik(aan)))
        g.voeg(Rij("vink", t("Dubbelklikken om te openen", "Double-click to open"),
                   t("Uit: één klik opent een bestand of map", "Off: one click opens a file or folder"), self.dubbel))
        # Gaming mice (bugos_gear): per KWin pointer its card, header and ratbag mouse.
        self.kaarten: dict[str, Groep] = {}
        self.batterij_labels: dict[str, object] = {}
        self.gear: dict[str, gear.PointerGear] = {}
        self.ronde = 0                       # a newer refresh makes an older gear result stale
        self.wachtend: dict[str, list[gear.Change]] = {}
        self.dpi_keuzes: dict[str, Keuzes] = {}
        self.bezig = False
        self.commit_klok = QTimer(self)
        self.commit_klok.setSingleShot(True)
        self.commit_klok.setInterval(self.COMMIT_MS)
        self.commit_klok.timeout.connect(self.bewaar)
        self.schrijf_slot = threading.Lock()   # one write to ratbagd at a time (the timer's and a flush on close)

    def ververs(self) -> None:
        op_achtergrond(self, lambda: tegelijk(bi.aanwijzers, bi.dubbelklik), self.toon)

    def kop(self, a: bi.Aanwijzer) -> QWidget:
        """The card's heading: the device name, and its battery on the right (filled in by toon_gear)."""
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(8)
        r.addWidget(sectie(a.naam), 1, Qt.AlignmentFlag.AlignBottom)
        batterij = label("", "klein", wrap=False)
        batterij.setContentsMargins(0, 6, 4, 0)
        batterij.hide()
        r.addWidget(batterij, 0, Qt.AlignmentFlag.AlignBottom)
        self.batterij_labels[a.sysnaam] = batterij
        return w

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        apparaten, dubbel = uitkomst[:2]
        self.dubbel.zet_stil(bool(dubbel))
        while self.vak_lay.count():
            item = self.vak_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.kaarten, self.batterij_labels, self.dpi_keuzes = {}, {}, {}
        for a in apparaten:
            self.vak_lay.addWidget(self.kop(a))
            g = Groep()
            g.lay.setContentsMargins(4, 4, 4, 4)
            self.vak_lay.addWidget(g)
            self.kaarten[a.sysnaam] = g
            rows = []
            if "snelheid" in a.kan:
                r = Regelaar(a.snelheid)
                r.veranderd.connect(lambda w, x=a: self.zet(x, "snelheid", w))
                rows.append(Rij("muis", t("Snelheid van de aanwijzer", "Pointer speed"), "", r))
            if a.touchpad and "tikken" in a.kan:
                rows.append(Rij("vink", t("Tikken om te klikken", "Tap to click"),
                                t("Een tikje op het touchpad is een klik", "A tap on the touchpad is a click"),
                                schuifje(a.tikken, lambda aan, x=a: self.zet(x, "tikken", aan))))
            if "natuurlijk" in a.kan:
                # Uit = zoals in Windows (de BugOS-standaard, bugos-invoer). Aan = zoals op een Mac of telefoon: omhoog
                # vegen schuift de pagina omhoog, je gaat verder naar beneden (U160).
                rows.append(Rij("scrollen", t("Natuurlijk scrollen", "Natural scrolling"),
                                t("De inhoud volgt je vingers", "Content follows your fingers") if a.touchpad else
                                t("De inhoud volgt het wieltje", "Content follows the wheel"),
                                schuifje(a.natuurlijk, lambda aan, x=a: self.zet(x, "natuurlijk", aan))))
            if "linkshandig" in a.kan:
                rows.append(Rij("linkshandig", t("Linkshandig", "Left-handed"),
                                t("Linker- en rechterknop omgewisseld", "Left and right buttons swapped"),
                                schuifje(a.linkshandig, lambda aan, x=a: self.zet(x, "linkshandig", aan))))
            if a.touchpad and "aan" in a.kan:
                switch = schuifje(a.aan, lambda aan, x=a: self.zet(x, "aan", aan))
                g.voeg(Rij("schakelaar", t("Touchpad aan", "Touchpad on"), "", switch))
                if rows:
                    self.deps = notes = deps.Notes(g)   # (of this touchpad, and gone with its card)
                    notes.attach("touchpad-off", rows[0])
                    notes.block_also("touchpad-off", *rows[1:])
                    notes.update(touchpad_on=a.aan)
                    switch.toggled.connect(lambda aan, n=notes: n.update(touchpad_on=aan))
            for row in rows:
                g.voeg(row)
        if not apparaten:
            g = Groep()
            g.lay.setContentsMargins(4, 4, 4, 4)
            g.voeg(Rij("muis", t("Geen muis of touchpad gevonden", "No mouse or touchpad found"),
                       t("Sluit een muis aan.", "Connect a mouse.")))
            self.vak_lay.addWidget(g)
        # Then, without holding up the page: what ratbagd and UPower know about these mice.
        self.ronde += 1
        ronde = self.ronde
        lijst = list(apparaten)
        op_achtergrond(self, lambda: gear.pointer_gear(lijst), lambda uit, r=ronde: self.toon_gear(uit, r))

    # ------------------------------------------------------------------------------------------ gaming mouse ---

    def toon_gear(self, uitkomst, ronde: int | None = None) -> None:
        """Battery in the heading, and DPI, polling rate, profile and buttons in the card of a mouse ratbagd knows."""
        if ronde is not None and ronde != self.ronde:
            return
        self.gear = dict(uitkomst or {})
        for sysnaam, pg in self.gear.items():
            g = self.kaarten.get(sysnaam)
            if g is None:
                continue
            batterij = self.batterij_labels.get(sysnaam)
            if batterij is not None and pg.battery is not None:
                batterij.setText(gear.battery_text(pg.battery))
                batterij.show()
            if pg.mouse is not None and not g.property("gaming"):
                g.setProperty("gaming", True)
                self.gaming_rijen(g, pg.mouse)

    def gaming_rijen(self, g: Groep, m: gear.Mouse) -> None:
        p = m.profile
        if p is None:
            return
        stappen = [s for s in p.stages if s.usable]
        if stappen:
            dpi = Keuzes([(s.path, gear.dpi_text(s.dpi)) for s in stappen])
            actief = next((s for s in stappen if s.active), None)
            if actief is not None:
                dpi.zet(actief.path)
            dpi.gekozen.connect(lambda pad, m=m, p=p: self.kies_stap(m, p, pad))
            self.dpi_keuzes[m.path] = dpi
            g.voeg(beta_row(Rij("meter", t("DPI", "DPI"), "", dpi), "muis", "dpi"))
        if len(p.report_rates) > 1:
            snelheid = keuze_knop(f"{p.report_rate} Hz")
            snelheid.clicked.connect(lambda _c=False, m=m, p=p, k=snelheid: menu_bij(k, [
                ("vink" if hz == p.report_rate else "klok", f"{hz} Hz",
                 lambda hz=hz: self.kies_snelheid(m, p, hz, k)) for hz in sorted(p.report_rates)]))
            g.voeg(beta_row(Rij("verversen", t("Pollingrate", "Polling rate"), "", snelheid), "muis", "polling-rate"))
        profielen = m.enabled_profiles
        if len(profielen) > 1:
            keuze = Keuzes([(q.path, gear.profile_name(q)) for q in profielen])
            keuze.zet(p.path)
            keuze.gekozen.connect(lambda pad, m=m, p=p: self.kies_profiel(m, p, pad))
            g.voeg(beta_row(Rij("lijst", t("Profiel", "Profile"), "", keuze), "muis", "profile"))
        if any(gear.choices_for(b) for b in p.buttons):
            rij = beta_row(Rij("muis", t("Knoppen", "Buttons"), "", klikbaar=True, pijl=True), "muis", "buttons")
            rij.geklikt.connect(lambda m=m, p=p: self.open_knoppen(m, p))
            g.voeg(rij)
        if any(len(s.choices) > 1 for s in stappen):
            rij = beta_row(Rij("getal", t("DPI-stappen", "DPI stages"), "", klikbaar=True, pijl=True), "muis",
                           "dpi-stages")
            rij.geklikt.connect(lambda m=m, p=p: self.open_stappen(m, p))
            g.voeg(rij)
        # Lighting (later wave, plan D1): no row until Settings > Devices > Lighting exists.

    def wacht(self, m: gear.Mouse, ch: gear.Change) -> None:
        """Queue a write; one Commit COMMIT_MS after the last change. A newer change to the same thing replaces it."""
        lijst = self.wachtend.setdefault(m.path, [])
        for oud in list(lijst):
            zelfde = oud.kind == ch.kind and (oud.path == ch.path or (ch.kind == "stage" and oud.profile == ch.profile)
                                              or ch.kind == "profile")
            if zelfde:
                ch.old = oud.old
                lijst.remove(oud)
        lijst.append(ch)
        self.commit_klok.start()

    def kies_stap(self, m: gear.Mouse, p: gear.Profile, pad: str) -> None:
        oud = next((s for s in p.stages if s.active), None)
        for s in p.stages:
            s.active = s.path == pad
        self.wacht(m, gear.Change("stage", pad, p.path, True, oud.dpi if oud else None))

    def kies_snelheid(self, m: gear.Mouse, p: gear.Profile, hz: int, knop: Knop) -> None:
        oud, p.report_rate = p.report_rate, hz
        knop.setText(f"{hz} Hz")
        self.wacht(m, gear.Change("rate", p.path, p.path, hz, oud))

    def kies_profiel(self, m: gear.Mouse, p: gear.Profile, pad: str) -> None:
        if pad == p.path:
            return
        self.wacht(m, gear.Change("profile", pad, pad, True, p.path))

    def kies_knop(self, m: gear.Mouse, p: gear.Profile, b: gear.Button, action: int, value) -> None:
        oud = (b.action, b.value)
        b.action, b.value = action, value
        self.wacht(m, gear.Change("button", b.path, p.path, (action, value), oud))

    def open_knoppen(self, m: gear.Mouse, p: gear.Profile) -> None:
        d = ButtonsDialog(self.window(), p, lambda b, action, value: self.kies_knop(m, p, b, action, value))
        run_dialog(d)

    def open_stappen(self, m: gear.Mouse, p: gear.Profile) -> None:
        d = StagesDialog(self.window(), p)
        if run_dialog(d) != QDialog.DialogCode.Accepted:
            return
        nieuw = d.nieuw()
        for s, dpi in nieuw:
            oud, s.dpi = s.dpi, dpi
            self.wacht(m, gear.Change("stage_dpi", s.path, p.path, dpi, oud))
        keuzes = self.dpi_keuzes.get(m.path)
        for s, dpi in nieuw:
            knop = keuzes.knoppen.get(s.path) if keuzes is not None else None
            if knop is not None:
                knop.setText(gear.dpi_text(dpi))

    def bewaar(self) -> None:
        """Write what is queued (one Commit per mouse); if the mouse did not take it: say so and show its real state."""
        if self.bezig:
            self.commit_klok.start()
            return
        werk, self.wachtend = self.wachtend, {}
        if not werk:
            return
        self.bezig = True

        def klaar(uitkomst) -> None:
            self.bezig = False
            uitkomst = uitkomst or [(pad, False, False) for pad in werk]
            if not all(ok for _p, ok, _prof in uitkomst):
                self.melding.toon(t("Opslaan op de muis is niet gelukt.", "Couldn't save to the mouse."), "fout")
                self.ververs()
            elif any(prof for _p, _ok, prof in uitkomst):
                self.ververs()   # another profile: other stages and buttons

        op_achtergrond(self, lambda: self.schrijf(werk), klaar)

    def schrijf(self, werk: dict[str, list[gear.Change]]) -> list[tuple[str, bool, bool]]:
        with self.schrijf_slot:
            return [(pad, gear.apply(pad, chs), any(c.kind == "profile" for c in chs)) for pad, chs in werk.items()]

    def hideEvent(self, e) -> None:  # noqa: N802
        """A change still waiting for the 800 ms is written now: on another page in the background, and when the
        window closes before the window goes (the timer and the page go with it)."""
        if self._bouw_stand == "klaar":
            if self.window().isVisible():
                if getattr(self, "wachtend", None):
                    self.commit_klok.stop()
                    self.bewaar()
            else:
                # Closing: write what waits, after a write that is still running (the lock waits for it).
                self.commit_klok.stop()
                werk, self.wachtend = getattr(self, "wachtend", None) or {}, {}
                for pad, ok, _prof in self.schrijf(werk):
                    if not ok:
                        gear.log(f"closing Settings: {pad} did not take the last change")
        super().hideEvent(e)

    def zet(self, a: bi.Aanwijzer, wat: str, waarde) -> None:
        def klaar(ok) -> None:
            if not ok:   # de schakelaar terug zoals het echt is (U350)
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
                self.ververs()
        in_order(self, lambda: bi.zet_aanwijzer(a, wat, waarde), klaar)
