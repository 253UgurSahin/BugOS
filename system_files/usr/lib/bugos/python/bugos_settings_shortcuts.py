"""BugOS Settings: Keyboard shortcuts (Devices > Keyboard > Keyboard shortcuts), the BugOS page instead of KDE's
kcm_keys.

The overview lists the system parts (Windows and desktops, Taskbar and Start, Sign out and lock...) and the apps that
have shortcuts; a click opens that part's shortcuts. Search finds a shortcut by its name, its part or its keys. A
shortcut's key button records a new key (other shortcuts are blocked meanwhile; Enter saves, Esc cancels, Backspace is no
shortcut); its '...' menu resets it or removes it. A key that another shortcut already has: BugOS asks first (Replace or Cancel). The data and writes are in
bugos_shortcuts (kglobalaccel over D-Bus).
"""

from __future__ import annotations

import bugos_config as bi
import bugos_shortcuts as sc
from bugos_ui import (Chip, Groep, Knop, Rij, Zoekveld, announce, button_text, label, px, sectie, t, vraag_ja,
                      zoeksleutel)
from bugos_settings_onderdelen import Blad, in_order, meer_knop, op_achtergrond, run_dialog
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

MODIFIERS = (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr,
             Qt.Key.Key_Super_L, Qt.Key.Key_Super_R, Qt.Key.Key_Hyper_L, Qt.Key.Key_Hyper_R)
MODIFIER_MASK = (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
                 | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier
                 | Qt.KeyboardModifier.KeypadModifier)   # for KWin the numeric keypad has keys of its own
NOT_TYPING = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier
SEARCH_LIMIT = 60   # results shown at once while searching
KEY_NAMES = {"Meta": "Win", "Print": "PrtSc", "Return": "Enter"}
ACCENTS = "`´^~¯˘˙¨˚˝ˇ¸˛"   # what is on the accent ("dead") keys, in Qt's order; Qt has no text for them


def fine_alone(key: Qt.Key) -> bool:
    """Can this key be a shortcut without Ctrl, Alt or Win? Only when nobody types with it: the F keys, PrtSc, and the keys for
    media, programs and such (Key_Back and up). Any other key would be gone from every program (B403)."""
    k = Qt.Key
    return (key in (k.Key_Print, k.Key_Pause, k.Key_ScrollLock, k.Key_Help) or k.Key_F1 <= key <= k.Key_F35
            or k.Key_Back <= key < 0x01001000 or key >= k.Key_MediaLast)


def as_kwin_reports(key: Qt.Key, mods: Qt.KeyboardModifier) -> int:
    """These keys in the one form that KWin uses for them, with the rules of KDE's own recorder. In any other form it would
    be a shortcut that never works (B401)."""
    if key == Qt.Key.Key_Backtab:
        key, mods = Qt.Key.Key_Tab, mods | Qt.KeyboardModifier.ShiftModifier
    elif key == Qt.Key.Key_SysReq:   # PrtSc together with Alt
        key = Qt.Key.Key_Print
    symbol = key < 0x01000000 and key != Qt.Key.Key_Space and not chr(key).isalpha()
    if symbol or Qt.Key.Key_Dead_Grave <= key <= Qt.Key.Key_Dead_Longsolidusoverlay:
        mods &= ~Qt.KeyboardModifier.ShiftModifier   # already used: Shift + 1 is '!', and an accent key is another accent
    return int(mods.value) | int(key)


def key_text(key: int, plus: str = "+") -> str:
    """A Qt key combination as people read it, with the names that are on the keys: 268435525 -> 'Win+E'."""
    plain, accent = key & 0x01FFFFFF, ""
    if Qt.Key.Key_Dead_Grave <= plain <= Qt.Key.Key_Dead_Longsolidusoverlay:
        nr = plain - Qt.Key.Key_Dead_Grave
        accent = ACCENTS[nr] if nr < len(ACCENTS) else Qt.Key(plain).name.removeprefix("Key_Dead_").replace("_", " ")
        key += Qt.Key.Key_A - plain   # for the text of the keys before it
    tekst = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText) if key else ""
    *mods, last = tekst[:-1].split("+")   # the last character is always one of the key itself: 'Meta++'
    return plus.join(KEY_NAMES.get(p, p) for p in [*mods, accent or last + tekst[-1:]])


def keys_text(keys: list[int]) -> str:
    return ", ".join(key_text(k) for k in keys if k)


class ShortcutChip(Chip):
    """The keys of a shortcut of BugOS, at the end of a row on another page."""

    def __init__(self, standard: str):
        super().__init__(standard, "grijs")
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

    def show_keys(self, keys: str) -> None:
        self.setText(keys or t("Geen", "None"))


def show_keys(page: Blad, shows: dict) -> None:
    """For the ververs() of a page that names shortcuts: what their keys are now. shows: the standard keys (bugos_shortcuts.
    BY_KEYS) -> what gets the text. That is the standard one for as long as it works, and '' for a shortcut without keys."""
    def answer(comps) -> None:
        for standard, show in shows.items():
            found = sc.find(comps or [], *sc.BY_KEYS[standard])
            if found is not None:
                texts = [key_text(k, " + ") for k in found.keys]
                show(standard if standard in texts else next(iter(texts), ""))
    op_achtergrond(page, sc.components, answer)


def in_words(keys: str) -> str:
    """The keys that show_keys() gives, as the line under the title of a row: 'Windows key + L'."""
    return keys.replace("Win", t("Windows-toets", "Windows key"), 1) if keys else t("Geen sneltoets", "No shortcut")


class KeyCaptureDialog(QDialog):
    """'Press the new shortcut': records one key combination (a lone Windows key counts when it is let go). Save is there
    once something was pressed. By themselves Enter saves it, Esc cancels, and Backspace or Delete is 'No shortcut'. Another
    window cancels too: no shortcut works in it for as long as this one is open (B412)."""

    def __init__(self, ouder: QWidget, naam: str, huidig: list[int]):
        super().__init__(ouder)
        self.setModal(True)
        self.setWindowTitle(t("Sneltoets veranderen", "Change shortcut"))
        self.setMinimumWidth(px(440))
        self.key: int | None = None   # what Save saves: 0 is no shortcut, None is nothing pressed yet
        self._alleen_meta = False
        self._closing = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(t("Sneltoets veranderen", "Change shortcut"), "kop2"))
        lay.addWidget(label(naam, "sub"))
        self.toetsen = label(t("Druk op de nieuwe toetsen…", "Press the new keys…"), "kop3")
        self.toetsen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toetsen.setMinimumHeight(px(64))
        self.toetsen.setAccessibleName(t("Nieuwe sneltoets", "New shortcut"))
        lay.addWidget(self.toetsen)
        self.now = (t("Nu: {keys}", "Now: {keys}").format(keys=keys_text(huidig)) if huidig else
                    t("Nu: geen sneltoets", "Now: no shortcut"))
        self.nu = label(self.now, "klein")
        lay.addWidget(self.nu)
        knoppen = QHBoxLayout()
        knoppen.addStretch(1)
        self.annuleer = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        self.annuleer.clicked.connect(self.reject)
        self.annuleer.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bewaar = Knop(t("Opslaan", "Save"), "hoofd", "lijn:opslaan")
        self.bewaar.clicked.connect(self.accept)
        self.bewaar.setEnabled(False)
        self.bewaar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        knoppen.addWidget(self.annuleer)
        knoppen.addWidget(self.bewaar)
        lay.addLayout(knoppen)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.grabKeyboard()   # every key to the recorder, also Tab and keys the buttons would take

    def done(self, r: int) -> None:
        self._closing = True
        self.releaseKeyboard()
        super().done(r)

    def event(self, e) -> bool:  # noqa: D401
        # Tab and Shift+Tab are keys too (Alt+Tab): not focus moves while recording.
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.keyPressEvent(e)
            return True
        if e.type() == QEvent.Type.WindowDeactivate and self.isVisible() and not self._closing:   # (closing gives it too)
            self.reject()
        return super().event(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        key = Qt.Key(e.key())
        mods = e.modifiers() & MODIFIER_MASK
        alone = not mods & ~Qt.KeyboardModifier.KeypadModifier
        if alone and key == Qt.Key.Key_Escape:
            self.reject()
            return
        if key in MODIFIERS or key == Qt.Key.Key_unknown:
            self._alleen_meta = key in (Qt.Key.Key_Meta, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R) and not (
                mods & ~Qt.KeyboardModifier.MetaModifier)
            held = key_text(int(mods.value) | int(Qt.Key.Key_A)).removesuffix("A")   # 'Win+Ctrl+'
            self.toetsen.setText(held + "…" if held else t("Druk op de nieuwe toetsen…", "Press the new keys…"))
            return
        self._alleen_meta = False
        new = as_kwin_reports(key, mods)
        if alone and self.key is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept()
        elif alone and key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.zet(0)
        elif mods & NOT_TYPING or fine_alone(key):
            self.zet(new)
        else:
            self.nu.setText(t("{key} kan alleen met Ctrl, Alt of Win", "{key} needs Ctrl, Alt or Win").format(key=key_text(new)))
            announce(self, self.nu.text())

    def keyReleaseEvent(self, e) -> None:  # noqa: N802
        if self._alleen_meta and Qt.Key(e.key()) in (Qt.Key.Key_Meta, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R):
            self._alleen_meta = False
            self.zet(sc.KEY_META)   # the Windows key on its own (opens Start)
        elif not e.modifiers() & MODIFIER_MASK:
            self.toon()   # Ctrl was held and let go: show again what Enter will save

    def zet(self, key: int) -> None:
        self.key = key
        self.toon()
        self.nu.setText(self.now)
        self.bewaar.setEnabled(True)
        announce(self, self.toetsen.text())

    def toon(self) -> None:
        self.toetsen.setText(key_text(self.key) if self.key else t("Geen sneltoets", "No shortcut") if self.key == 0 else
                             t("Druk op de nieuwe toetsen…", "Press the new keys…"))


class ShortcutsPage(Blad):
    sleutel, icoon = "shortcuts", "sneltoets"
    titel_nl, titel_en = "Sneltoetsen", "Keyboard shortcuts"
    uitleg_nl = "Toetscombinaties voor vensters, de taakbalk en apps."
    uitleg_en = "Key combinations for windows, the taskbar and apps."
    zoekwoorden = ("sneltoets sneltoetsen toetscombinatie toetscombinaties sneltoets veranderen sneltoets wijzigen "
                   "standaard terugzetten windows-toets win "
                   "keyboard shortcuts shortcut hotkey hotkeys key combination change shortcut reset shortcut "
                   "global shortcuts windows key kglobalaccel kcm_keys")
    kde = "kcm_keys"

    comps: list | None = None
    open_id = ""      # the component whose shortcuts are open, or '' for the overview

    def bouw(self) -> None:
        rij = QHBoxLayout()
        rij.setSpacing(8)
        self.zoek = Zoekveld(t("Zoek een sneltoets", "Search shortcuts"))
        self.zoek.textChanged.connect(lambda _t: self.teken())
        rij.addWidget(self.zoek, 1)
        self.alles_terug = Knop(t("Alles terugzetten", "Reset all"), "rand", "lijn:verversen")
        self.alles_terug.setToolTip(t("Alle sneltoetsen terug naar de standaard", "All shortcuts back to their defaults"))
        self.alles_terug.clicked.connect(lambda _c=False: self.vraag_alles_terug())
        rij.addWidget(self.alles_terug)
        self.lay.addLayout(rij)
        self.vak = QWidget()
        self.vak_lay = QVBoxLayout(self.vak)
        self.vak_lay.setContentsMargins(0, 0, 0, 0)
        self.vak_lay.setSpacing(14)
        self.lay.addWidget(self.vak)
        self.laden = label(t("Even kijken…", "One moment…"), "klein")
        self.vak_lay.addWidget(self.laden)

    def ververs(self) -> None:
        op_achtergrond(self, sc.components, self.toon)

    def toon(self, comps) -> None:
        self.comps = comps if isinstance(comps, list) else None
        self.teken()

    # ----------------------------------------------------------------------------------------- drawing ---
    def _leeg(self) -> None:
        while self.vak_lay.count():
            item = self.vak_lay.takeAt(0)
            if item.widget():
                item.widget().hide()   # gone at once, not only when Qt deletes it later
                item.widget().deleteLater()

    def _kaart(self, kopje: str = "") -> Groep:
        if kopje:
            self.vak_lay.addWidget(sectie(kopje, wrap=True))
        g = Groep()
        g.lay.setContentsMargins(4, 4, 4, 4)
        self.vak_lay.addWidget(g)
        return g

    def teken(self) -> None:
        """Draw what fits now: the overview, one part's shortcuts, or the search results."""
        self._leeg()
        self.alles_terug.setEnabled(self.comps is not None)
        if self.comps is None:
            g = self._kaart()
            g.voeg(Rij("info", t("Sneltoetsen zijn nu niet beschikbaar", "Shortcuts are not available right now"),
                       t("De sneltoetsendienst antwoordt niet. Meld je af en weer aan.",
                         "The shortcut service does not answer. Sign out and in again.")))
            return
        woorden = zoeksleutel(self.zoek.text()).split()
        if woorden:
            self.teken_zoeken(woorden)
        elif self.open_id and any(c.id == self.open_id for c in self.comps):
            self.teken_deel(next(c for c in self.comps if c.id == self.open_id))
        else:
            self.open_id = ""
            self.teken_overzicht()

    def teken_overzicht(self) -> None:
        # The ones that people use most, to see and to change at once.
        known = {(s.component, s.action): s for c in self.comps for s in c.shortcuts}
        often = [(icon, name, known[sc.BY_KEYS[keys]]) for icon, name, keys in bi.sneltoetsen()
                 if keys in sc.BY_KEYS and sc.BY_KEYS[keys] in known]
        if often:
            g = self._kaart(t("Vaak gebruikt", "Often used"))
            for icon, name, s in often:
                g.voeg(self.rij(s, icon=icon, name=t(*name)))
        for area, kop in (("system", t("Systeem", "System")), ("apps", t("Apps", "Apps"))):
            deel = [c for c in self.comps if c.area == area]
            if not deel:
                continue
            g = self._kaart(kop)
            for c in deel:
                n = len(c.shortcuts)
                aantal = Chip(str(n), "grijs")
                aantal.setAccessibleName(t("1 sneltoets", "1 shortcut") if n == 1 else
                                         t("{n} sneltoetsen", "{n} shortcuts").format(n=n))
                r = Rij("toetsenbord" if area == "system" else "apps", c.name, "", aantal, klikbaar=True, pijl=True)
                r.geklikt.connect(lambda cid=c.id: self.open_deel(cid))
                g.voeg(r)

    def teken_deel(self, c) -> None:
        terug = Knop(t("Alle sneltoetsen", "All shortcuts"), "stil", "lijn:links")
        terug.clicked.connect(lambda _c=False: self.open_deel(""))
        self.vak_lay.addWidget(terug, 0, Qt.AlignmentFlag.AlignLeft)
        g = self._kaart(c.name)
        for s in c.shortcuts:
            g.voeg(self.rij(s))

    def teken_zoeken(self, woorden: list[str]) -> None:
        gevonden = []
        for c in self.comps:
            for s in c.shortcuts:
                tekst = zoeksleutel(f"{s.name} {s.kde_name} {c.name} {keys_text(s.keys)}")
                if all(w in tekst for w in woorden):
                    gevonden.append((c, s))
        g = self._kaart()
        if not gevonden:
            g.voeg(Rij("kruis", t("Niks gevonden", "Nothing found"), t("Probeer een ander woord.", "Try another word.")))
            return
        for c, s in gevonden[:SEARCH_LIMIT]:
            g.voeg(self.rij(s, c.name))

    def rij(self, s: sc.Shortcut, deel: str = "", icon: str = "sneltoets", name: str = "") -> Rij:
        """One shortcut: its name, its part (when searching) or its default (when changed), the keys as a button that
        records new ones, and '...' with Reset and Remove."""
        uitleg = deel
        if s.changed:
            standaard = keys_text(s.defaults) or t("geen", "none")
            extra = t("Standaard: {keys}", "Default: {keys}").format(keys=standaard)
            uitleg = f"{uitleg} · {extra}" if uitleg else extra
        rechts = QWidget()
        rl = QHBoxLayout(rechts)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        knop = Knop(button_text(keys_text(s.keys)) or t("Geen", "None"), "gewoon")   # (AZERTY has a key for &)
        knop.setToolTip(t("Sneltoets veranderen", "Change shortcut"))
        knop.setAccessibleName(t("{name}: {keys}. Veranderen", "{name}: {keys}. Change").format(
            name=s.name, keys=keys_text(s.keys) or t("geen sneltoets", "no shortcut")))
        knop.clicked.connect(lambda _c=False, x=s: self.verander(x))
        rl.addWidget(knop)
        rl.addWidget(meer_knop(lambda x=s: self.menu(x)))
        r = Rij(icon, name or s.name, uitleg, rechts, hoogte=52)
        r.titel.setWordWrap(True)
        r.setProperty("shortcut", f"{s.component}\n{s.action}")
        return r

    def menu(self, s: sc.Shortcut) -> list:
        items = []
        if s.changed:
            items.append(("verversen", t("Standaard terugzetten", "Reset to default"),
                          lambda: self.schrijf([(s, list(s.defaults))])))
        if s.keys:
            items.append(("kruis", t("Sneltoets weghalen", "Remove shortcut"), lambda: self.schrijf([(s, [])])))
        items.append(("toetsenbord", t("Veranderen…", "Change…"), lambda: self.verander(s)))
        return items

    def open_deel(self, cid: str) -> None:
        self.open_id = cid
        self.teken()
        self.verticalScrollBar().setValue(0)

    # ----------------------------------------------------------------------------------------- changing ---
    def vraag_toets(self, s: sc.Shortcut) -> int | None:
        """The recording dialog (tests replace this). None: cancelled, 0: no shortcut."""
        d = KeyCaptureDialog(self.window(), s.name, s.keys)
        with sc.blocked():
            gekozen = run_dialog(d) == QDialog.DialogCode.Accepted
        return d.key if gekozen else None

    def verander(self, s: sc.Shortcut) -> None:
        key = self.vraag_toets(s)
        nieuw = [key] if key else []
        if key is None or nieuw == s.keys:
            return
        werk = [(s, nieuw)]
        anderen = sc.conflicts(self.comps or [], key, s)
        if anderen:
            namen = ", ".join(f"'{o.name}'" for o in anderen)
            if not vraag_ja(self, t("Sneltoets al in gebruik", "Shortcut already in use"),
                            t("{keys} wordt al gebruikt voor {names}. Vervangen? Dan heeft dat geen sneltoets meer.",
                              "{keys} is already used for {names}. Replace it? That one then has no shortcut.").format(
                                keys=key_text(key), names=namen),
                            t("Vervangen", "Replace"), enter_is_nee=True):
                return
            werk = [(o, [k for k in o.keys if k != key]) for o in anderen] + werk
        self.schrijf(werk)

    def vraag_alles_terug(self) -> None:
        werk = [(s, list(s.defaults)) for c in self.comps or [] for s in c.shortcuts if s.changed]
        if not werk:
            self.melding.toon(t("Alle sneltoetsen staan al op de standaard.", "All shortcuts are already at their defaults."),
                              "goed")
            return
        if vraag_ja(self, t("Alle sneltoetsen terugzetten?", "Reset all shortcuts?"),
                    t("1 veranderde sneltoets gaat terug naar de standaard.",
                      "1 changed shortcut goes back to its default.") if len(werk) == 1 else
                    t("{n} veranderde sneltoetsen gaan terug naar de standaard.",
                      "{n} changed shortcuts go back to their defaults.").format(n=len(werk)),
                    t("Terugzetten", "Reset"), enter_is_nee=True):
            self.schrijf(werk)

    def schrijf(self, werk: list) -> None:
        """Write the keys in the background, then read back what kglobalaccel really has."""
        def doe() -> bool:
            return all([sc.set_keys(s, keys) for s, keys in werk])

        def klaar(ok) -> None:
            if not ok:
                self.melding.toon(t("Dat lukte niet.", "That did not work."), "fout")
            self.ververs()
        in_order(self, doe, klaar)
