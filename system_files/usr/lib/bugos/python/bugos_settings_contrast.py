"""BugOS Settings: Easier to see > Contrast themes (ContrastPage, key 'contrast').

Where Windows 11 puts it (Accessibility > Contrast themes): None and four high-contrast themes (Aquatic, Desert,
Dusk, Night sky), each with a preview, an Apply button, and the shortcut Alt + Shift + PrtSc that turns the last one
on or off (bugos-contrast.desktop, KGlobalAccel; Windows says Left Alt + Left Shift, but KGlobalAccel does not tell
the left and right keys apart, so either side works). Apply runs 'bugos-theme contrast <name>', which
sets the KDE colour scheme (BugOSContrast*), Kvantum and the window style, and writes ~/.config/bugos/contrast; the
BugOS apps and the shell (Design.qml) follow that file. Every text and control colour pair meets WCAG AAA (7:1),
see tools/test_contrast_themes.py. While a contrast theme is on it decides light or dark, true black and the accent
colour (bugos_settings_dependencies).
"""

from __future__ import annotations

import bugos_config as bi
import bugos_settings_dependencies as deps
import bugos_ui
from bugos_settings_onderdelen import Blad, Doorloop, Follow, op_achtergrond
from bugos_settings_outside import Outside
from bugos_settings_shortcuts import ShortcutChip, show_keys
from bugos_ui import (CONTRAST_NAMES, CONTRAST_SELECTION, CONTRAST_THEMES, Knop, Rij, platte_tip, px, t)
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

SHORTCUT = "Alt + Shift + PrtSc"
CHOICES = ("", "aquatic", "desert", "dusk", "night-sky")


def theme_name(key: str) -> str:
    return t(*CONTRAST_NAMES[key]) if key else t("Geen", "None")


class ContrastPreview(QPushButton):
    """A small picture of one contrast theme: page, text, a link, disabled text, selected text and a button, in the
    theme's own colours. 'None' shows the current light or dark theme. Chosen: an accent outline."""

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        self.setObjectName("contrastvoorbeeld")
        bugos_ui.ring_around(self, 12)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(theme_name(key))
        self.setToolTip(platte_tip(theme_name(key)))
        self.setMinimumSize(px(132), px(112))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(px(156), px(118))

    def colours(self) -> tuple[dict, tuple[str, str]]:
        if self.key:
            return CONTRAST_THEMES[self.key], CONTRAST_SELECTION[self.key]
        k = bugos_ui.thema_kleuren(bugos_ui.DONKER, bugos_ui.ZWART_AAN)
        return k, (k["accent"], k["accent_tekst"])

    def paintEvent(self, _e) -> None:  # noqa: N802
        k, (sel_bg, sel_fg) = self.colours()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        p.setPen(QPen(QColor(k["rand_sterk"]), 1))
        p.setBrush(QColor(k["achter"]))
        p.drawRoundedRect(r, 8, 8)
        f = QFont(self.font())
        f.setPixelSize(max(px(12), 9))
        p.setFont(f)
        regel = (r.height() - 16) / 5
        x, y, w = r.left() + 10, r.top() + 8, r.width() - 20
        for kleur, tekst in ((k["tekst"], t("Tekst", "Text")), (k["accent"], t("Koppeling", "Hyperlink")),
                             (k["text_off"], t("Uitgeschakeld", "Disabled"))):
            p.setPen(QColor(kleur))
            p.drawText(QRectF(x, y, w, regel), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tekst)
            y += regel
        sel = QRectF(x - 3, y + 1, w * 0.8, regel - 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(sel_bg))
        p.drawRoundedRect(sel, 3, 3)
        p.setPen(QColor(sel_fg))
        p.drawText(sel.adjusted(3, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   t("Geselecteerd", "Selected"))
        y += regel + 2
        knop = QRectF(x - 3, y + 1, w * 0.6, regel - 2)
        p.setPen(QPen(QColor(k["rand_sterk"]), 1))
        p.setBrush(QColor(k["knop"]))
        p.drawRoundedRect(knop, 4, 4)
        p.setPen(QColor(k["tekst"]))
        p.drawText(knop, Qt.AlignmentFlag.AlignCenter, t("Knop", "Button"))
        if self.isChecked() or self.underMouse():
            p.setPen(QPen(QColor(bugos_ui.K["accent"] if self.isChecked() else bugos_ui.K["rand_sterk"]), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 11, 11)
        p.end()


class ContrastPage(Blad):
    sleutel, icoon = "contrast", "contrast"
    titel_nl, titel_en = "Contrastthema's", "Contrast themes"
    uitleg_nl = "Kleuren met veel contrast, voor tekst en knoppen die beter opvallen."
    uitleg_en = "High-contrast colours that make text and controls stand out."
    zoekwoorden = ("contrast hoog contrast contrastthema kleurenschema water woestijn schemer nachthemel slechtziend "
                   "high contrast contrast themes colour scheme color aquatic desert dusk night sky low vision")
    kde = "kcm_colors"

    def bouw(self) -> None:
        self.current = ""
        g = self.kaart(t("Contrastthema", "Contrast theme"))
        kies = QWidget()
        lay = Doorloop(12)
        lay.setContentsMargins(12, 12, 12, 4)
        kies.setLayout(lay)
        groep = QButtonGroup(self)
        groep.setExclusive(True)
        self.previews: dict[str, ContrastPreview] = {}
        for key in CHOICES:
            kolom = QWidget()
            kl = QVBoxLayout(kolom)
            kl.setContentsMargins(0, 0, 0, 0)
            kl.setSpacing(6)
            pv = ContrastPreview(key)
            pv.clicked.connect(lambda _c=False, k=key: self.choose(k))
            groep.addButton(pv)
            kl.addWidget(pv)
            kl.addWidget(bugos_ui.label(theme_name(key), "klein", wrap=False))
            lay.addWidget(kolom)
            self.previews[key] = pv
        g.lay.addWidget(kies)
        knoppen = QHBoxLayout()
        knoppen.setContentsMargins(12, 0, 12, 12)
        knoppen.addStretch(1)
        self.apply_button = Knop(t("Toepassen", "Apply"), "hoofd", "lijn:vink")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply)
        knoppen.addWidget(self.apply_button)
        g.lay.addLayout(knoppen)
        g2 = self.kaart()
        self.shortcut = ShortcutChip(SHORTCUT)
        g2.voeg(Rij("toetsenbord", t("Sneltoets", "Keyboard shortcut"),
                    t("Zet het laatste contrastthema aan of uit", "Turns the last contrast theme on or off"),
                    self.shortcut))
        self.chosen = ""
        # The keyboard shortcut. Not while another one is chosen here that is still to be applied.
        self.follow = Follow(self, bi.contrast, self.show_current, lambda: self.chosen != self.current,
                             Outside(["bugos/contrast"]))
        self.ververs()

    def ververs(self) -> None:
        self.chosen = self.current
        self.follow.now()
        show_keys(self, {SHORTCUT: self.shortcut.show_keys})

    def show_current(self, key) -> None:
        self.current = key if key in CHOICES else ""
        self.choose(self.current)

    def choose(self, key: str) -> None:
        self.chosen = key
        self.previews[key].setChecked(True)
        self.apply_button.setEnabled(key != self.current)

    def thema_veranderd(self) -> None:
        for pv in getattr(self, "previews", {}).values():
            pv.update()

    def apply(self) -> None:
        key = self.chosen
        self.apply_button.setEnabled(False)

        def work():
            ok = bi.zet_contrast(key)
            return (ok, bi.donker(), bi.zwart()) if ok and not key else (ok, None, None)

        def done(result) -> None:
            ok, dark, black = result if result else (False, None, None)
            if not ok:
                self.melding.toon(t("Dat lukte niet. Probeer het nog eens.", "That did not work. Try again."), "fout")
                self.ververs()
                return
            self.current = key
            # Settings itself follows right away, like the other BugOS apps (they watch kdeglobals).
            if key:
                bugos_ui.zet_thema(bugos_ui.DONKER, contrast=key)
            else:
                bugos_ui.zet_thema(bool(dark), zwart=bool(black), contrast="")
            deps.shared_changed()
            self.melding.toon(t("Klaar.", "Done."), "goed")

        op_achtergrond(self, work, done)
