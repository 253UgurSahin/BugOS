"""BugOS Instellingen: de pagina's Makkelijker zien, en Muis en touchpad."""

from __future__ import annotations

import threading

import bugos_config as bi
import bugos_gear as gear
from bugos_ui import Groep, Knop, Rij, label, px, schermmaat, sectie, t
from bugos_settings_onderdelen import (Blad, Doorloop, Keuzes, Regelaar, beta_row, menu_bij, op_achtergrond, schuifje,
                                       tegelijk)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QScrollArea, QSlider, QVBoxLayout, QWidget


# ======================================================= makkelijker zien ===

class ZienPagina(Blad):
    sleutel, icoon = "zien", "oog"
    titel_nl, titel_en = "Makkelijker zien", "Easier to see"
    uitleg_nl = "Grotere letters, een grotere muisaanwijzer en een vergrootglas."
    uitleg_en = "Bigger letters, a bigger mouse pointer and a magnifier."
    zoekwoorden = ("lettergrootte tekstgrootte vergroten zien ogen bril slecht groot grote letters tekst lettertype muisaanwijzer cursor vergrootglas "
                   "inzoomen zoom toegankelijkheid plaktoetsen langzame toetsen schermlezer voorlezen easier to see "
                   "accessibility eyes vision big large text letters font size mouse pointer cursor magnifier zoom "
                   "sticky keys slow keys screen reader read aloud orca")
    kde = "kcm_access"

    def bouw(self) -> None:
        g = self.kaart()
        self.tekst = schuifje(False, lambda aan: self.zet(bi.zet_grote_tekst, aan, t(
            "Klaar. Programma's die al open staan, krijgen de nieuwe letters als je ze opnieuw opent.",
            "Done. Programs that are already open get the new letters when you open them again.")))
        g.voeg(Rij("letter", t("Grote letters", "Big letters"),
                   t("In menu's, knoppen en vensters", "In menus, buttons and windows"), self.tekst))
        self.aanwijzer = schuifje(False, lambda aan: self.zet(bi.zet_grote_aanwijzer, aan))
        g.voeg(Rij("muis", t("Grote muisaanwijzer", "Big mouse pointer"), t("Twee keer zo groot", "Twice as big"),
                   self.aanwijzer))
        self.schud = schuifje(True, lambda aan: self.zet(bi.zet_schud_aanwijzer, aan))
        g.voeg(Rij("zoek", t("Muisaanwijzer kwijt? Schud de muis", "Lost the pointer? Shake the mouse"),
                   t("Dan wordt hij even groot, zodat je hem terugvindt", "It grows for a moment so you can find it"),
                   self.schud))
        contrast = Rij("contrast", t("Contrastthema's", "Contrast themes"),
                       t("Kleuren met veel contrast", "High-contrast colours"), klikbaar=True)
        contrast.geklikt.connect(lambda: self.venster.ga_naar("contrast"))
        g.voeg(contrast)
        g2 = self.kaart(t("Vergrootglas", "Magnifier"))
        knoppen = QWidget()
        # Doorloop: op een half scherm (640 px) gaat 'Gewoon' naar een tweede regel (B-02).
        kl = Doorloop(8)
        knoppen.setLayout(kl)
        kl.setContentsMargins(0, 0, 0, 0)
        for tekst, stap in ((t("Dichterbij", "Closer"), 1), (t("Verder weg", "Further"), -1), (t("Gewoon", "Normal"), 0)):
            k = Knop(tekst, "gewoon")
            k.clicked.connect(lambda _c=False, s=stap: self.zoom(s))
            kl.addWidget(k)
        g2.voeg(Rij("oog", t("Het hele scherm dichterbij halen", "Bring the whole screen closer"),
                    t("Of houd de Windows-toets ingedrukt en druk op + of −",
                      "Or hold the Windows key and press + or −"), knoppen))
        g3 = self.kaart(t("Toetsenbord en voorlezen", "Keyboard and reading aloud"))
        self.plak = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("plaktoetsen", a), aan))
        g3.voeg(Rij("toetsenbord", t("Plaktoetsen", "Sticky keys"),
                    t("Toetsen na elkaar in plaats van tegelijk: eerst Ctrl, dan C",
                      "Keys one after the other instead of together: first Ctrl, then C"), self.plak))
        self.langzaam = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("langzame_toetsen", a), aan))
        g3.voeg(Rij("klok", t("Langzame toetsen", "Slow keys"),
                    t("Een toets telt pas als je hem even vasthoudt, tegen per ongeluk drukken",
                      "A key only counts when you hold it a moment, against accidental presses"), self.langzaam))
        self.lezer = schuifje(False, lambda aan: self.zet(lambda a: bi.zet_toetshulp("schermlezer", a), aan))
        self.lezer_rij = Rij("geluid", t("Schermlezer", "Screen reader"),
                             t("Leest voor wat op het scherm staat", "Reads aloud what is on the screen"), self.lezer)
        g3.voeg(self.lezer_rij)

    def ververs(self) -> None:
        op_achtergrond(self, lambda: tegelijk(bi.grote_tekst, bi.grote_aanwijzer, bi.schud_aanwijzer,
                                              lambda: bi.toetshulp("plaktoetsen"),
                                              lambda: bi.toetshulp("langzame_toetsen"),
                                              lambda: bi.toetshulp("schermlezer"), bi.kan_schermlezer), self.toon)

    def toon(self, uitkomst) -> None:
        if not uitkomst:
            return
        tekst, aanwijzer, schud, plak, langzaam, lezer, kan_lezer = uitkomst
        for schuif, aan in ((self.tekst, tekst), (self.aanwijzer, aanwijzer), (self.schud, schud), (self.plak, plak),
                            (self.langzaam, langzaam), (self.lezer, lezer)):
            schuif.zet_stil(bool(aan))
        self.lezer_rij.setVisible(bool(kan_lezer))

    def zet(self, werk, aan: bool, tekst: str = "") -> None:
        op_achtergrond(self, lambda: werk(aan), lambda _u: self.melding.toon(tekst, "goed") if tekst else None)

    def zoom(self, stap: int) -> None:
        op_achtergrond(self, lambda: bi.vergrootglas(stap), lambda ok: None if ok else self.melding.toon(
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
        klaar = Knop(t("Sluiten", "Close"), "hoofd")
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
        weg = Knop(t("Annuleren", "Cancel"), "stil")
        weg.clicked.connect(self.reject)
        ok = Knop(t("Opslaan", "Save"), "hoofd")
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
    uitleg_nl = "Hoe snel de aanwijzer beweegt, en wat klikken en scrollen doen."
    uitleg_en = "How fast the pointer moves, and what clicking and scrolling do."
    zoekwoorden = ("dubbelklikken dubbelklik muis touchpad aanwijzer cursor snelheid linkshandig scrollen scrollrichting tikken klikken "
                   "dubbelklik mouse touchpad trackpad pointer cursor speed left-handed left handed scrolling "
                   "scroll direction natural scrolling tap click double click "
                   "gaming mouse gamingmuis dpi cpi polling rate report rate hz knoppen buttons profiel profile "
                   "macro batterij battery logitech razer steelseries g hub synapse piper")
    # Extra words for single settings in Settings search (tools/build-settings-index.py), by anchor.
    setting_keywords = {"polling-rate": "report rate hz rapportagesnelheid"}
    kde = "kcm_mouse"
    COMMIT_MS = 800   # writes to a gaming mouse wait this long for the next change, then one Commit

    def bouw(self) -> None:
        self.vak = QWidget()
        self.vak_lay = QVBoxLayout(self.vak)
        self.vak_lay.setContentsMargins(0, 0, 0, 0)
        self.vak_lay.setSpacing(14)
        self.lay.addWidget(self.vak)
        g = self.kaart(t("Klikken", "Clicking"))
        self.dubbel = schuifje(True, lambda aan: op_achtergrond(self, lambda: bi.zet_dubbelklik(aan), lambda _u: None))
        g.voeg(Rij("vink", t("Dubbelklikken om te openen", "Double-click to open"),
                   t("Zoals in Windows. Uit: één klik opent een bestand of map.",
                     "Like in Windows. Off: one click opens a file or folder."), self.dubbel))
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
            if a.touchpad and "aan" in a.kan:
                g.voeg(Rij("schakelaar", t("Touchpad aan", "Touchpad on"), "",
                           schuifje(a.aan, lambda aan, x=a: self.zet(x, "aan", aan))))
            if "snelheid" in a.kan:
                r = Regelaar(a.snelheid)
                r.veranderd.connect(lambda w, x=a: self.zet(x, "snelheid", w))
                g.voeg(Rij("muis", t("Snelheid van de aanwijzer", "Pointer speed"), "", r))
            if a.touchpad and "tikken" in a.kan:
                g.voeg(Rij("vink", t("Tikken om te klikken", "Tap to click"),
                           t("Een tikje op het touchpad is een klik", "A tap on the touchpad is a click"),
                           schuifje(a.tikken, lambda aan, x=a: self.zet(x, "tikken", aan))))
            if "natuurlijk" in a.kan:
                # Uit = zoals in Windows (de BugOS-standaard, bugos-invoer). Aan = zoals op een Mac of telefoon: omhoog
                # vegen schuift de pagina omhoog, je gaat verder naar beneden (U160).
                g.voeg(Rij("onder", t("Scrollen zoals op een Mac", "Scroll like on a Mac"),
                           t("Veeg omhoog om verder naar beneden te gaan. Uit: zoals in Windows.",
                             "Swipe up to go further down. Off: like on Windows.") if a.touchpad else
                           t("Wieltje naar je toe gaat omhoog. Uit: zoals in Windows.",
                             "Wheel towards you goes up. Off: like on Windows."),
                           schuifje(a.natuurlijk, lambda aan, x=a: self.zet(x, "natuurlijk", aan))))
            if "linkshandig" in a.kan:
                g.voeg(Rij("links", t("Linkshandig", "Left-handed"),
                           t("Linker- en rechterknop omgewisseld", "Left and right buttons swapped"),
                           schuifje(a.linkshandig, lambda aan, x=a: self.zet(x, "linkshandig", aan))))
        if not apparaten:
            g = Groep()
            g.lay.setContentsMargins(4, 4, 4, 4)
            g.voeg(Rij("muis", t("Geen muis of touchpad gevonden", "No mouse or touchpad found"),
                       t("Sluit een muis aan; BugOS ziet hem vanzelf.", "Connect a mouse; BugOS sees it by itself.")))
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
            g.voeg(beta_row(Rij("grafiek", t("DPI", "DPI"), "", dpi), "muis", "dpi"))
        if len(p.report_rates) > 1:
            snelheid = keuze_knop(f"{p.report_rate} Hz")
            snelheid.clicked.connect(lambda _c=False, m=m, p=p, k=snelheid: menu_bij(k, [
                ("vink" if hz == p.report_rate else "klok", f"{hz} Hz",
                 lambda hz=hz: self.kies_snelheid(m, p, hz, k)) for hz in sorted(p.report_rates)]))
            g.voeg(beta_row(Rij("klok", t("Pollingrate", "Polling rate"), "", snelheid), "muis", "polling-rate"))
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
        d.exec()

    def open_stappen(self, m: gear.Mouse, p: gear.Profile) -> None:
        d = StagesDialog(self.window(), p)
        if d.exec() != QDialog.DialogCode.Accepted:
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
        op_achtergrond(self, lambda: bi.zet_aanwijzer(a, wat, waarde), klaar)
