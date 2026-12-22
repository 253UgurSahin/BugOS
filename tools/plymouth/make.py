#!/usr/bin/env python3
"""Maak het BugOS-opstartscherm opnieuw: het Plymouth-thema 'bugos'.

    QT_QPA_PLATFORM=offscreen python3 tools/plymouth/make.py              alles opnieuw (zo hoort het in de repo)
    QT_QPA_PLATFORM=offscreen python3 tools/plymouth/make.py --controleer alleen kijken of de repo nog klopt

Schrijft naar system_files/usr/share/plymouth/themes/bugos/: bugos.plymouth en alle plaatjes. Niets met de hand
aanpassen daar: verander dit bestand en draai het opnieuw (tools/test_plymouth.py kijkt of het nog klopt).

Wat je ziet (uitleg en plaatjes: tools/plymouth/README.md):
  - Opstarten en uitzetten: het lieveheersbeestje met 'BugOS' eronder en drie rode bolletjes die om de beurt
    oplichten, op het donkere BugOS-zwart. Zelfde maten als het scherm na het inloggen (Splash.qml), zodat
    opstarten, inloggen en bureaublad één geheel zijn.
  - Versleutelde schijf: 'Je bestanden zijn vergrendeld', een wit wachtwoordveld met een rode rand (zoals het
    BugOS-inlogscherm) en de uitleg 'Typ het wachtwoord en druk op Enter', in het Nederlands en het Engels.

Waarom plaatjes (two-step) en geen eigen script-thema: two-step is de module die Fedora zelf gebruikt (bgrt,
spinner) en zit al in BugOS; een script-thema heeft een extra pakket nodig, en een foutje daarin kan het
wachtwoordveld onzichtbaar maken (dan start een versleutelde computer niet meer). Met two-step tekent Plymouth zelf
het veld en de bolletjes; wij leveren alleen de plaatjes. Ontbreekt er toch een verplicht plaatje, dan valt Plymouth
terug op zijn tekstscherm, dat ook om het wachtwoord vraagt.

Taal: het opstartscherm weet nog niet welke taal je koos (dat staat op de versleutelde schijf zelf). Daarom staat
alle tekst er in het Nederlands én in het Engels, het Nederlands eerst (zoals t("Nederlands", "English") in BugOS).

Alles wordt getekend met Qt (QPainter), de letters als vormen (QPainterPath): dan hangt het niet af van de
lettertype-instellingen van de computer waarop je dit draait. Een nieuwere Qt kan randjes nét anders gladmaken;
daarom vergelijkt --controleer de plaatjes met een kleine marge in plaats van byte voor byte.
"""

from __future__ import annotations

import argparse
import atexit
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
REPO = HIER.parent.parent
sys.path.insert(0, str(HIER))
sys.path.insert(0, str(REPO / "tools" / "design"))
sys.path.insert(0, str(REPO / "tools" / "brand"))

import mark as merk  # noqa: E402  (de vorm en kleuren van het lieveheersbeestje: één bron, tools/brand/mark.py)
from tokens import KLEUREN, LIJN, ROOD  # noqa: E402  (kleuren en lijnicoontjes uit bugos_ui.py)

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
    QTransform,
)
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

THEMA = REPO / "system_files" / "usr" / "share" / "plymouth" / "themes" / "bugos"
WOORDMERK = REPO / "branding" / "logo" / "bugos-wordmark-white.svg"
LETTERS = REPO / "system_files" / "usr" / "share" / "fonts" / "bugos"

# ----------------------------------------------------------------------------------------------------- kleuren ---
D = KLEUREN["donker"]
L = KLEUREN["licht"]
# Het BugOS-zwart van het scherm na het inloggen, het inlogscherm en het vergrendelscherm (Splash.qml, SDDM-thema).
ACHTER = "#0E0F13"
TEKST, TEKST2, TEKST3 = D["tekst"], D["tekst2"], D["tekst3"]
# De bolletjes: het rood dat BugOS op een donkere achtergrond gebruikt (accent in de donkere stand; lichter dan ROOD,
# zodat het op bijna-zwart even fel oogt als ROOD op wit).
STIP_ROOD = D["accent"]
# Het invoerveld is precies dat van het BugOS-inlogscherm (SDDM Main.qml): 92 % wit op de donkere achtergrond, een
# rode rand van 2 pixels (ROOD, het veld heeft altijd de focus) en hoeken van 10. Bolletjes in inktzwart.
VELD_RAND = ROOD
VELD_TEKST = L["tekst"]
VELD_ICOON = L["tekst2"]
# Caps Lock: de waarschuwingskleur van BugOS (donkere stand), net als 'let op' in de apps.
LET_OP, LET_OP_ZACHT = D["let_op"], D["let_op_zacht"]

# -------------------------------------------------------------------------------------------------------- maten ---
# Alles in logische pixels; op een HiDPI-scherm vergroot Plymouth zelf alles twee keer (two-step kent geen @2x).
MERK = 112               # het lieveheersbeestje (vlak van 256 -> 112), zoals Splash.qml (sourceSize 112)
MERK_TOT_WOORD = 22      # ruimte tussen beestje en woordmerk (Splash.qml: topMargin 22)
WOORD_H = 40             # hoogte van het woordmerk (Splash.qml: sourceSize.height 40)
WOORD_TOT_STIPPEN = 26   # ruimte onder het woordmerk tot het throbber-plaatje; samen met de marge in dat plaatje
                         # ongeveer de 30 van Splash.qml
STIP = 10                # doorsnede van een bolletje op zijn grootst
STIP_AFSTAND = 20        # van midden tot midden
THROBBER_B, THROBBER_H = 64, 20
BEELDEN = 60             # Plymouth speelt de throbber in 2 seconden af en tekent 30 keer per seconde: 60 = vloeiend

VELD_H = 48              # zoals het inlogscherm
VELD_HOEK = 10
VELD_RANDDIKTE = 2
SLOT_B = 46              # lock.png: het linkerstuk van het veld, met het slotje
ENTRY_B = 300            # entry.png: de rest van het veld, waar de bolletjes komen
BULLET_B, BULLET_H = 15, 16   # bullet.png: de breedte is ook de afstand tussen de bolletjes; even hoogte zodat
BULLET_STIP = 10              # het bolletje precies in het midden van het veld van 48 valt
BOX_B = 560              # box.png: de tekst boven en onder het veld
BOX_RAND = 78            # hoogte van het stuk boven (en, even groot, onder) het veld; two-step zet het veld in het
                         # midden van box.png, dus boven en onder moeten even hoog zijn
CAPS_H = 34
CAPS_LINKS = 16          # lege ruimte links in capslock.png: two-step zet hem direct tegen het toetsenbordje aan
KEYBOARD = 28

# Plek op het scherm (two-step rekent in delen van de schermhoogte, zie twostep.py):
VERTICAAL = 0.58         # de bolletjes; het logo staat er vast boven (header-image.png)
DIALOOG_VERTICAAL = 0.42 # box.png met het veld; de zin van systemd en het toetsenbord komen er nog onder
TITEL_VERTICAAL = 0.78   # titel en ondertitel bij bijwerken (zeldzaam, zie [updates])

# ------------------------------------------------------------------------------------------------------ teksten ---
# Nederlands eerst, Engels eronder; B1-woorden zoals in de installer ('Mijn bestanden vergrendelen met een
# wachtwoord') en op het inlogscherm ('Hoofdletters staan aan (Caps Lock).').
TITEL = ("Je bestanden zijn vergrendeld", "Your files are locked")
UITLEG = ("Typ het wachtwoord en druk op Enter", "Type the password and press Enter")
CAPS = "Hoofdletters staan aan (Caps Lock)"
# Titels van de zeldzame standen (bijwerken met het scherm van Plymouth: op BugOS normaal niet in gebruik, want
# bootc zet een update klaar en start gewoon opnieuw op). Plymouth tekent ze zelf met een lettertype van het systeem.
# Alleen gewone tekens (ASCII): dan kan geen enkel lettertype in de initramfs er iets vreemds van maken.
STANDEN_TEKST = {
    "updates": ("BugOS wordt bijgewerkt / Updating BugOS", "Zet je computer niet uit / Do not turn off your computer"),
    "system-upgrade": ("BugOS krijgt een nieuwe versie / Upgrading BugOS",
                       "Zet je computer niet uit / Do not turn off your computer"),
    "firmware-upgrade": ("De firmware wordt bijgewerkt / Updating firmware",
                         "Zet je computer niet uit / Do not turn off your computer"),
    "system-reset": ("BugOS wordt teruggezet / Resetting BugOS",
                     "Zet je computer niet uit / Do not turn off your computer"),
}


# ------------------------------------------------------------------------------------------------- hulpmiddelen ---

_LETTERS_GELADEN: dict[str, str] = {}


def own_fonts_only() -> None:
    """Hide the fonts of this computer from Qt, so only the repo's own (_letter) are left. Call it before the
    QGuiApplication starts. A font of the computer with the same family name wins from addApplicationFont, and many
    computers have an Inter of their own: the pictures then got another size (B024)."""
    d = tempfile.mkdtemp(prefix="bugos-plymouth-fonts-")
    atexit.register(shutil.rmtree, d, ignore_errors=True)
    Path(d, "fonts.conf").write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd">'
                                     f"<fontconfig><cachedir>{d}/cache</cachedir></fontconfig>", encoding="utf-8")
    os.environ["FONTCONFIG_FILE"] = f"{d}/fonts.conf"


def _letter(bestand: str, px: float, gewicht: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Een lettertype uit de repo (niet van de computer zelf), zodat het resultaat overal hetzelfde is."""
    if bestand not in _LETTERS_GELADEN:
        nr = QFontDatabase.addApplicationFont(str(LETTERS / bestand))
        families = QFontDatabase.applicationFontFamilies(nr) if nr >= 0 else []
        if not families:
            raise SystemExit(f"Lettertype {bestand} niet gevonden in {LETTERS}")
        _LETTERS_GELADEN[bestand] = families[0]
    f = QFont(_LETTERS_GELADEN[bestand])
    f.setPixelSize(round(px))
    f.setWeight(gewicht)
    # Vormen zonder 'hinting': hinting schuift lijnen naar hele pixels en hangt af van de computer.
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    f.setKerning(True)
    return f


def inter(px: float, gewicht: QFont.Weight = QFont.Weight.Normal) -> QFont:
    return _letter("InterVariable.ttf", px, gewicht)


def funnel(px: float) -> QFont:
    # Funnel Display is de koptekst-letter van BugOS (DISPLAY in bugos_ui.py); de halfvette staat als eigen bestand.
    return _letter("FunnelDisplay-SemiBold.ttf", px, QFont.Weight.DemiBold)


def tekst(p: QPainter, font: QFont, regel: str, midden_x: float, basislijn: float, kleur: str) -> None:
    """Eén regel tekst, horizontaal gecentreerd op midden_x, als vorm (QPainterPath) getekend."""
    breedte = QFontMetricsF(font).horizontalAdvance(regel)
    pad = QPainterPath()
    pad.addText(QPointF(midden_x - breedte / 2.0, basislijn), font, regel)
    p.fillPath(pad, QColor(kleur))


def tekst_links(p: QPainter, font: QFont, regel: str, x: float, basislijn: float, kleur: str) -> float:
    """Eén regel tekst vanaf x; geeft de breedte terug."""
    pad = QPainterPath()
    pad.addText(QPointF(x, basislijn), font, regel)
    p.fillPath(pad, QColor(kleur))
    return QFontMetricsF(font).horizontalAdvance(regel)


def nieuw(b: int, h: int) -> tuple[QImage, QPainter]:
    """Een doorzichtig plaatje met een gladde (antialiased) tekenaar."""
    img = QImage(b, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.setPen(Qt.PenStyle.NoPen)
    return img, p


def bewaar(img: QImage, pad: Path) -> None:
    # Plymouth leest gewone 8-bits RGBA (niet voorvermenigvuldigd); libpng doet de rest (ply-image.c).
    if not img.convertToFormat(QImage.Format.Format_ARGB32).save(str(pad), "PNG"):
        raise SystemExit(f"Kon {pad} niet schrijven")


def lijn_icoon(p: QPainter, binnen: str, vak: QRectF, kleur: str, dikte: float = 2.0) -> None:
    """Een BugOS-lijnicoon (24-raster, lijn 2, ronde uiteinden), net als lijn_pixmap in bugos_ui.py."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{kleur}" '
           f'stroke-width="{dikte}" stroke-linecap="round" stroke-linejoin="round">{binnen}</svg>')
    QSvgRenderer(QByteArray(svg.encode())).render(p, vak)


def meng(voor: str, alfa: float, achter: str) -> str:
    """voor met dekking alfa over achter, als ondoorzichtige kleur (zoals het scherm hem toont)."""
    a, b = QColor(voor), QColor(achter)
    return QColor(round(a.red() * alfa + b.red() * (1 - alfa)), round(a.green() * alfa + b.green() * (1 - alfa)),
                  round(a.blue() * alfa + b.blue() * (1 - alfa))).name()


# Het veld: 92 % wit op ACHTER, net als Qt.rgba(1, 1, 1, 0.92) op het inlogscherm.
VELD = meng("#FFFFFF", 0.92, ACHTER)


# ------------------------------------------------------------------------------------------- het lieveheersbeestje ---

def teken_merk(p: QPainter, x: float, y: float, maat: float) -> None:
    """Het BugOS-merkteken in de stijl 'donker' (lichte kop), als vormen getekend uit tools/brand/mark.py.

    Niet via de SVG: Qt tekent de kleurverlopen van het schild net anders dan een browser (de officiële PNG's in
    branding/png komen uit Chromium). Met dezelfde maten en kleuren als mark.py en het verloop over de hele cirkel
    (objectBoundingBox, zoals in de SVG) komt het overeen met branding/png/bugos-mark-dark-256.png.
    """
    s = maat / 256.0
    p.save()
    p.translate(x, y)
    p.scale(s, s)
    cx, cy, r = merk.CX, merk.CY, merk.R
    # Rond het schild blijft een randje vrij van de kop (het masker 'kop' in mark.py).
    ring = QPainterPath()
    ring.addEllipse(QPointF(cx, cy), r + merk.RAND, r + merk.RAND)
    kop = QPainterPath()
    kop.addEllipse(QPointF(merk.HX, merk.HY), merk.HR, merk.HR)
    p.fillPath(kop.subtracted(ring), QColor(merk.KOP_DONKER))
    # De twee kopvlekjes (ellipsen 8,5 x 6,5, gedraaid), in inkt op de lichte kop.
    for dx, dy, hoek in merk.VLEKJES:
        vlek = QPainterPath()
        vlek.addEllipse(QPointF(0, 0), 8.5, 6.5)
        vlek = QTransform().translate(merk.HX + dx, merk.HY + dy).rotate(hoek).map(vlek)
        p.fillPath(vlek.subtracted(ring), QColor(merk.INKT))
    # Het schild: twee halve cirkels met elk een verloop, en een spleet in het midden.
    spleet = QPainterPath()
    spleet.addRect(QRectF(cx - merk.SPLEET / 2.0, 0, merk.SPLEET, 256))
    cirkel = QPainterPath()
    cirkel.addEllipse(QPointF(cx, cy), r, r)
    links, rechts = QPainterPath(), QPainterPath()
    links.addRect(QRectF(0, 0, cx, 256))
    rechts.addRect(QRectF(cx, 0, 256 - cx, 256))
    bx, by, bb = cx - r, cy - r, 2.0 * r
    for helft, (x1, y1, x2, y2), (k1, k2) in (
            (links, (0, 0, 0.7, 1), (merk.ROOD["l1"], merk.ROOD["l2"])),
            (rechts, (0.3, 0, 1, 1), (merk.ROOD["r1"], merk.ROOD["r2"]))):
        verloop = QLinearGradient(bx + x1 * bb, by + y1 * bb, bx + x2 * bb, by + y2 * bb)
        verloop.setColorAt(0, QColor(k1))
        verloop.setColorAt(1, QColor(k2))
        p.fillPath(cirkel.intersected(helft).subtracted(spleet), verloop)
    # De stippen: twee per vleugel, in inkt.
    stippen = QPainterPath()
    for sx, sy, sr in merk.STIPPEN:
        stippen.addEllipse(QPointF(sx, sy), sr, sr)
        stippen.addEllipse(QPointF(256 - sx, sy), sr, sr)
    p.fillPath(stippen.subtracted(spleet), QColor(merk.INKT))
    p.restore()


def woordmerk_breedte() -> float:
    r = QSvgRenderer(str(WOORDMERK))
    vb = r.viewBoxF()
    return WOORD_H * vb.width() / vb.height()


# ------------------------------------------------------------------------------------------------- de plaatjes ---

def maak_header() -> QImage:
    """header-image.png: beestje en woordmerk, met daaronder de ruimte tot de bolletjes.

    two-step zet dit plaatje horizontaal in het midden, met de onderkant tegen de throbber (on_draw). Dus de
    ruimte tussen woordmerk en bolletjes zit onderin dit plaatje.
    """
    wb = woordmerk_breedte()
    b = math.ceil(max(MERK, wb)) + 4          # +4: een paar pixels lucht voor het gladmaken aan de randen
    b += b % 2                                # even breedte: dan valt het midden op een hele pixel
    h = MERK + MERK_TOT_WOORD + WOORD_H + WOORD_TOT_STIPPEN
    img, p = nieuw(b, h)
    teken_merk(p, (b - MERK) / 2.0, 0, MERK)
    QSvgRenderer(str(WOORDMERK)).render(p, QRectF((b - wb) / 2.0, MERK + MERK_TOT_WOORD, wb, WOORD_H))
    p.end()
    return img


def stip_sterkte(beeld: int, i: int) -> float:
    """Hoe fel bolletje i oplicht in beeld 'beeld' (0 = rustig, 1 = op zijn felst).

    Elk bolletje licht één keer per rondje (2 seconden) zacht op en weer af, telkens 0,3 seconden na het vorige:
    een golfje van links naar rechts, net als de witte bolletjes van het scherm na het inloggen (Splash.qml).
    """
    t = beeld / BEELDEN
    u = (t - i * 0.15) % 1.0          # waar dit bolletje in zijn eigen rondje is
    duur = 0.55                       # 1,1 seconde oplichten en uitdoven, daarna even rust
    return math.sin(math.pi * u / duur) ** 2 if u < duur else 0.0


def maak_throbber(beeld: int) -> QImage:
    """throbber-NNNN.png: drie rode bolletjes; elk wordt bij oplichten iets groter en feller."""
    img, p = nieuw(THROBBER_B, THROBBER_H)
    midden_x = THROBBER_B / 2.0
    for i in range(3):
        a = stip_sterkte(beeld, i)
        straal = STIP / 2.0 * (0.8 + 0.2 * a)
        kleur = QColor(STIP_ROOD)
        kleur.setAlphaF(0.28 + 0.72 * a)
        p.setBrush(kleur)
        p.drawEllipse(QPointF(midden_x + (i - 1) * STIP_AFSTAND, THROBBER_H / 2.0), straal, straal)
    p.end()
    return img


def _veld() -> QImage:
    """Het hele invoerveld in één stuk; lock.png en entry.png zijn daar de twee helften van.

    Zo sluiten ze naadloos op elkaar aan: two-step zet entry.png direct rechts van lock.png, op dezelfde hoogte.
    """
    img, p = nieuw(SLOT_B + ENTRY_B, VELD_H)
    buiten = QPainterPath()
    buiten.addRoundedRect(QRectF(0, 0, SLOT_B + ENTRY_B, VELD_H), VELD_HOEK, VELD_HOEK)
    p.fillPath(buiten, QColor(VELD_RAND))
    d = VELD_RANDDIKTE
    binnen = QPainterPath()
    binnen.addRoundedRect(QRectF(d, d, SLOT_B + ENTRY_B - 2 * d, VELD_H - 2 * d), VELD_HOEK - d, VELD_HOEK - d)
    p.fillPath(binnen, QColor(VELD))
    # Het slotje (lijnicoon 'slot' van BugOS) links in het veld, in de rustige grijze tekstkleur.
    icoon = 20
    lijn_icoon(p, LIJN["slot"], QRectF(15, (VELD_H - icoon) / 2.0, icoon, icoon), VELD_ICOON)
    p.end()
    return img


def maak_lock() -> QImage:
    return _veld().copy(0, 0, SLOT_B, VELD_H)


def maak_entry() -> QImage:
    return _veld().copy(SLOT_B, 0, ENTRY_B, VELD_H)


def maak_bullet() -> QImage:
    """bullet.png: één bolletje in inktzwart, zoals '●' op het inlogscherm."""
    img, p = nieuw(BULLET_B, BULLET_H)
    p.setBrush(QColor(VELD_TEKST))
    p.drawEllipse(QPointF(BULLET_B / 2.0, BULLET_H / 2.0), BULLET_STIP / 2.0, BULLET_STIP / 2.0)
    p.end()
    return img


def maak_box() -> QImage:
    """box.png: de BugOS-tekst boven en onder het wachtwoordveld (doorzichtig, zonder kader).

    two-step zet lock.png + entry.png precies in het midden van dit plaatje; het stuk erboven en eronder is
    daarom even hoog (BOX_RAND). Daaronder tekent Plymouth zelf de Engelse zin van systemd ('Please enter
    passphrase for disk ...'): die zegt welke schijf het is.
    """
    h = 2 * BOX_RAND + VELD_H
    img, p = nieuw(BOX_B, h)
    m = BOX_B / 2.0
    tekst(p, funnel(26), TITEL[0], m, 32, TEKST)
    tekst(p, inter(15), TITEL[1], m, 55, TEKST2)
    onder = BOX_RAND + VELD_H
    tekst(p, inter(14), UITLEG[0], m, onder + 30, TEKST2)
    tekst(p, inter(13), UITLEG[1], m, onder + 50, TEKST3)
    p.end()
    return img


def maak_capslock() -> QImage:
    """capslock.png: verschijnt rechts naast het toetsenbordje zolang Caps Lock aan staat."""
    font = inter(13, QFont.Weight.DemiBold)
    tb = QFontMetricsF(font).horizontalAdvance(CAPS)
    icoon = 16
    pil_b = math.ceil(14 + icoon + 8 + tb + 16)
    img, p = nieuw(CAPS_LINKS + pil_b, CAPS_H)
    pil = QPainterPath()
    pil.addRoundedRect(QRectF(CAPS_LINKS + 0.5, 0.5, pil_b - 1, CAPS_H - 1), CAPS_H / 2.0 - 0.5, CAPS_H / 2.0 - 0.5)
    p.fillPath(pil, QColor(LET_OP_ZACHT))
    rand = QColor(LET_OP)
    rand.setAlphaF(0.45)
    p.strokePath(pil, rand)
    # Een pijl omhoog met een streepje eronder: het teken op de Caps Lock-toets (⇪), als BugOS-lijnicoon.
    pijl = '<path d="M12 4.5l6.5 7h-3.5v4h-6v-4h-3.5z"/><path d="M9 19.5h6"/>'
    lijn_icoon(p, pijl, QRectF(CAPS_LINKS + 14, (CAPS_H - icoon) / 2.0, icoon, icoon), LET_OP)
    fm = QFontMetricsF(font)
    basis = (CAPS_H + fm.capHeight()) / 2.0
    tekst_links(p, font, CAPS, CAPS_LINKS + 14 + icoon + 8, basis, LET_OP)
    p.end()
    return img


def maak_keyboard() -> QImage:
    """keyboard.png: het toetsenbordje vóór de naam van de toetsenbordindeling (die naam komt uit Fedora's
    keymap-render.png, die style.sh bij het bouwen naast dit thema zet: alleen die past bij Plymouth zelf)."""
    img, p = nieuw(KEYBOARD, KEYBOARD)
    lijn_icoon(p, LIJN["toetsenbord"], QRectF(0, 0, KEYBOARD, KEYBOARD), TEKST2)
    p.end()
    return img


def plymouth_bestand() -> str:
    """De tekst van bugos.plymouth. Opmerkingen alleen op eigen regels (Plymouth kent geen opmerking achter een
    waarde), geen lege waarden (dan stopt Plymouth met lezen) en de woorden van plymouth-populate-initrd
    (ModuleName, ImageDir, Font met '=') alleen in hun eigen regel: dat script leest dit bestand met grep."""
    regels = [
        "# BugOS-opstartscherm (Plymouth, module two-step).",
        "# Gemaakt door tools/plymouth/make.py: niet hier aanpassen, maar daar, en dan opnieuw maken.",
        "# Uitleg en plaatjes: tools/plymouth/README.md in de BugOS-repo.",
        "[Plymouth Theme]",
        "Name=BugOS",
        "Description=BugOS boot screen: the BugOS logo with three red dots, and the BugOS password field for an "
        "encrypted disk",
        "Description[nl]=Opstartscherm van BugOS: het logo met drie rode bolletjes, en het BugOS-wachtwoordveld voor "
        "een versleutelde schijf",
        "ModuleName=two-step",
        "",
        "[two-step]",
        "ImageDir=/usr/share/plymouth/themes/bugos",
        "# Letters die Plymouth zelf tekent (de zin van systemd onder het veld, meldingen, titels bij bijwerken).",
        "# In de initramfs neemt Plymouth altijd de standaardletter van het systeem en kijkt het alleen naar de",
        "# grootte; 'Sans' is die standaardletter, zo komt er geen extra lettertype in de initramfs.",
        "Font=Sans 11",
        "TitleFont=Sans 16",
        "# De bolletjes (en het logo erboven) en het wachtwoordveld: delen van de schermbreedte en -hoogte.",
        "HorizontalAlignment=.5",
        f"VerticalAlignment={VERTICAAL:g}",
        "DialogHorizontalAlignment=.5",
        f"DialogVerticalAlignment={DIALOOG_VERTICAAL:g}",
        "TitleHorizontalAlignment=.5",
        f"TitleVerticalAlignment={TITEL_VERTICAAL:g}",
        "Transition=none",
        "TransitionDuration=0.0",
        "# Het BugOS-zwart, overal effen (zelfde kleur als na het inloggen en op het inlogscherm).",
        f"BackgroundStartColor=0x{ACHTER[1:].lower()}",
        f"BackgroundEndColor=0x{ACHTER[1:].lower()}",
        "# Voortgangsbalk (alleen bij bijwerken): BugOS-rood op de donkere rand-kleur.",
        f"ProgressBarBackgroundColor=0x{D['rand'][1:].lower()}",
        f"ProgressBarForegroundColor=0x{STIP_ROOD[1:].lower()}",
        "ProgressBarWidth=280",
        "ProgressBarHeight=4",
        "MessageBelowAnimation=true",
        "",
        "# Opstarten, uitzetten en herstarten: alleen het logo met de bolletjes, zonder slot-animatie.",
        "[boot-up]",
        "UseEndAnimation=false",
        "",
        "[shutdown]",
        "UseEndAnimation=false",
        "",
        "[reboot]",
        "UseEndAnimation=false",
    ]
    for stand, (titel, onder) in STANDEN_TEKST.items():
        regels += [
            "",
            f"[{stand}]",
            "SuppressMessages=true",
            "ProgressBarShowPercentComplete=true",
            "UseProgressBar=true",
            f"Title={titel}",
            f"SubTitle={onder}",
        ]
    return "\n".join(regels) + "\n"


def plaatjes() -> dict[str, QImage]:
    """Alle plaatjes van het thema, op naam."""
    uit = {
        "header-image.png": maak_header(),
        "box.png": maak_box(),
        "lock.png": maak_lock(),
        "entry.png": maak_entry(),
        "bullet.png": maak_bullet(),
        "capslock.png": maak_capslock(),
        "keyboard.png": maak_keyboard(),
    }
    for i in range(BEELDEN):
        uit[f"throbber-{i + 1:04d}.png"] = maak_throbber(i)
    return uit


def maak(doel: Path) -> list[str]:
    """Schrijf het hele thema in map 'doel'; oude plaatjes die er niet meer bij horen gaan weg."""
    doel.mkdir(parents=True, exist_ok=True)
    nieuwe = plaatjes()
    for oud in doel.glob("*.png"):
        if oud.name not in nieuwe:
            oud.unlink()
    for naam, img in nieuwe.items():
        bewaar(img, doel / naam)
    (doel / "bugos.plymouth").write_text(plymouth_bestand(), encoding="utf-8")
    return sorted(nieuwe) + ["bugos.plymouth"]


# --------------------------------------------------------------------------------------------------- vergelijken ---

def verschil(a: QImage, b: QImage) -> tuple[float, float, int]:
    """(gemiddeld verschil per kanaal, deel van de pixels dat duidelijk anders is, grootste verschil).

    Kleur telt mee naar dekking: een pixel die bijna doorzichtig is, ziet niemand, ook al is zijn kleur anders.
    """
    a = a.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    b = b.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    som = 0
    anders = 0
    grootste = 0
    pa, pb = a.constBits(), b.constBits()
    da, db = bytes(pa)[: a.sizeInBytes()], bytes(pb)[: b.sizeInBytes()]
    for i in range(0, len(da), 4):
        d = max(abs(da[i] - db[i]), abs(da[i + 1] - db[i + 1]), abs(da[i + 2] - db[i + 2]),
                abs(da[i + 3] - db[i + 3]))
        som += d
        if d > 24:
            anders += 1
        if d > grootste:
            grootste = d
    n = max(1, len(da) // 4)
    return som / n, anders / n, grootste


def controleer(map_: Path = THEMA) -> list[str]:
    """Maak alles opnieuw in een tijdelijke map en vergelijk met 'map_'. Geeft een lijst problemen (leeg = goed).

    Marges: gemiddeld hooguit 1,5 (op 255) en hooguit 2 % van de pixels duidelijk anders. Een andere Qt-versie
    maakt randjes net anders glad (dat blijft daar ruim binnen); een andere kleur, tekst of maat valt erbuiten.
    """
    problemen = []
    with tempfile.TemporaryDirectory() as tmp:
        nieuw_map = Path(tmp)
        namen = maak(nieuw_map)
        bestaand = {p.name for p in map_.glob("*.png")} | ({"bugos.plymouth"} if (map_ / "bugos.plymouth").exists()
                                                           else set())
        for extra in sorted(bestaand - set(namen)):
            problemen.append(f"{extra}: staat in de repo maar make.py maakt hem niet (meer)")
        for naam in namen:
            oud = map_ / naam
            if not oud.exists():
                problemen.append(f"{naam}: ontbreekt in de repo")
                continue
            if naam.endswith(".plymouth"):
                if oud.read_text(encoding="utf-8") != (nieuw_map / naam).read_text(encoding="utf-8"):
                    problemen.append(f"{naam}: anders dan wat make.py maakt")
                continue
            a, b = QImage(str(oud)), QImage(str(nieuw_map / naam))
            if a.size() != b.size():
                problemen.append(f"{naam}: maat {a.width()}x{a.height()}, make.py maakt {b.width()}x{b.height()}")
                continue
            gem, deel, grootste = verschil(a, b)
            if gem > 1.5 or deel > 0.02:
                problemen.append(f"{naam}: anders dan wat make.py maakt (gemiddeld {gem:.2f}, "
                                 f"{deel * 100:.1f}% van de pixels, grootste verschil {grootste})")
    return problemen


def main() -> int:
    ap = argparse.ArgumentParser(description="Maak het BugOS-opstartscherm (Plymouth-thema bugos) opnieuw.")
    ap.add_argument("--controleer", action="store_true", help="niets schrijven, alleen kijken of de repo klopt")
    args = ap.parse_args()
    own_fonts_only()
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841  (nodig voor lettertypes)
    if args.controleer:
        problemen = controleer()
        for pr in problemen:
            print(f"FOUT  {pr}")
        if problemen:
            print("Draai: QT_QPA_PLATFORM=offscreen python3 tools/plymouth/make.py (en zet het resultaat in de repo)")
            return 1
        print("OK    het Plymouth-thema in de repo is wat make.py maakt")
        return 0
    namen = maak(THEMA)
    print(f"{len(namen)} bestanden in {THEMA.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
