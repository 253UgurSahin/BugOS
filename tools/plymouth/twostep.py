"""Een rekenmodel van Plymouths module 'two-step', waar het BugOS-opstartscherm op draait.

Waarom dit bestand bestaat: Plymouth zelf kan niet buiten een echte opstart draaien (het tekent rechtstreeks op de
videokaart). Om toch zonder herstarten te kunnen zien én testen waar alles op het scherm komt, rekent dit bestand
de plekken uit met precies dezelfde formules als two-step. make.py, preview.py en tools/test_plymouth.py gebruiken
het; het heeft geen Qt nodig (alleen de standaardbibliotheek), zodat ook de test zonder PySide6 de maten kan nakijken.

Bron: plymouth 24.004.60 (Fedora 44), src/plugins/splash/two-step/plugin.c en src/libply-splash-graphics/ply-entry.c,
ply-throbber.c, ply-keymap-icon.c en ply-capslock-icon.c. Bij elke formule staat de functie waar hij vandaan komt.
Gaat Fedora naar een nieuwe Plymouth, kijk dan of die functies nog zo rekenen (tools/plymouth/README.md).

Wat two-step met de plaatjes doet (kort):
  - gewone stand (opstarten, uitzetten): header-image.png staat direct boven de 'throbber' (de drie bolletjes,
    throbber-0001.png ... throbber-0060.png); samen één groep, met de bolletjes op VerticalAlignment x schermhoogte;
  - wachtwoordstand: box.png (onze tekst) met in het midden lock.png + entry.png (samen het witte invoerveld) en
    bullet.png per getypt teken; daaronder de zin van systemd (wit, het lettertype uit Font=) en daaronder het
    toetsenbord (keyboard.png + de naam uit keymap-render.png) met rechts capslock.png als Caps Lock aan staat.
Alle maten zijn 'logische' pixels: op een HiDPI-scherm (Plymouth kiest dan schaal 2) vergroot Plymouth alles x2.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from pathlib import Path

# De plaatjes die two-step echt nodig heeft: ontbreekt er één, dan laadt het thema niet en valt Plymouth terug op
# het tekstscherm (show_splash_screen laadt lock.png, view_load laadt entry.png en bullet.png via ply_entry_load).
VERPLICHT = ("lock.png", "entry.png", "bullet.png")
# Wat two-step verder zelf opzoekt in ImageDir (allemaal niet verplicht). Andere .png-namen gebruikt het niet.
BEKEND = VERPLICHT + (
    "box.png", "corner-image.png", "header-image.png", "background.png", "background-tile.png", "watermark.png",
    "emblem-warning.png", "bgrt-fallback.png", "capslock.png", "keyboard.png", "keymap-render.png",
)
# Reeksen (scandir met versionsort, voorvoegsel + '.png'): throbber- is de lus tijdens het wachten.
REEKSEN = ("throbber-", "progress-", "animation-", "startup-animation-", "shutdown-animation-")

# De standen ('modes') die two-step uit het .plymouth-bestand leest (load_mode_settings).
STANDEN = ("boot-up", "shutdown", "reboot", "updates", "system-upgrade", "firmware-upgrade", "system-reset")

# Vaste getallen uit de broncode.
THROBBER_DUUR = 2.0          # ply-throbber.c THROBBER_DURATION: één rondje van alle throbber-plaatjes, in seconden
BEELDEN_PER_SECONDE = 30     # FRAMES_PER_SECOND: zo vaak tekent Plymouth opnieuw
KEYMAP_TUSSENRUIMTE = 10     # ply-keymap-icon.c SPACING: ruimte tussen keyboard.png en de naam van de indeling


# ------------------------------------------------------------------------------------------------ sleutelbestand ---

class SleutelFout(ValueError):
    """Een regel die Plymouth anders leest dan je denkt (zie lees_sleutelbestand)."""


def lees_sleutelbestand(tekst: str) -> dict[str, dict[str, str]]:
    """Leest een .plymouth-bestand zoals ply-key-file.c dat doet, en weigert wat daar stilletjes misgaat.

    Plymouth leest per regel 'sleutel = waarde' (fscanf " %m[^= \\t\\n] = %m[^\\n] "). Valkuilen die we hier als
    fout melden, omdat Plymouth ze niet meldt:
      - een lege waarde ('Title='): fscanf vindt dan maar één deel, en Plymouth stopt met lezen van HET HELE
        BESTAND (de rest van de groepen bestaat dan niet, zonder foutmelding);
      - opmerking achter een waarde ('Font=Sans 11 # tekst'): '#' telt alleen aan het begin van een regel, dus de
        opmerking wordt deel van de waarde;
      - een sleutel die twee keer voorkomt in één groep (de laatste wint; bijna altijd een vergissing);
      - een regel buiten een groep.
    Geeft {groep: {sleutel: waarde}}.
    """
    groepen: dict[str, dict[str, str]] = {}
    huidig: dict[str, str] | None = None
    for nr, regel in enumerate(tekst.splitlines(), 1):
        kaal = regel.strip()
        if not kaal or kaal.startswith("#"):
            continue
        if kaal.startswith("["):
            if not kaal.endswith("]") or len(kaal) < 3:
                raise SleutelFout(f"regel {nr}: kapotte groepsnaam: {regel!r}")
            naam = kaal[1:-1].strip()
            if naam in groepen:
                raise SleutelFout(f"regel {nr}: groep [{naam}] staat er twee keer in")
            huidig = groepen.setdefault(naam, {})
            continue
        if huidig is None:
            raise SleutelFout(f"regel {nr}: sleutel buiten een [groep]: {regel!r}")
        if "=" not in kaal:
            raise SleutelFout(f"regel {nr}: geen 'sleutel=waarde': {regel!r}")
        sleutel, waarde = (d.strip() for d in kaal.split("=", 1))
        if not sleutel or any(c.isspace() for c in sleutel):
            raise SleutelFout(f"regel {nr}: sleutel met spaties of leeg: {regel!r}")
        if not waarde:
            raise SleutelFout(f"regel {nr}: lege waarde bij {sleutel} (Plymouth stopt dan met lezen van het bestand)")
        if "#" in waarde:
            raise SleutelFout(f"regel {nr}: '#' in de waarde van {sleutel} (een opmerking mag alleen op een eigen regel)")
        if sleutel in huidig:
            raise SleutelFout(f"regel {nr}: {sleutel} staat twee keer in dezelfde groep")
        huidig[sleutel] = waarde
    return groepen


def als_bool(waarde: str | None) -> bool:
    """ply_key_file_get_bool: alleen 1, y, yes en true (hoofdletters maken niet uit) zijn 'waar'."""
    return (waarde or "").lower() in ("1", "y", "yes", "true")


def als_getal(waarde: str | None, standaard: float) -> float:
    """ply_key_file_get_double (ply_strtod): '.382' en '0.5' werken; ontbreekt de sleutel, dan de standaard."""
    return standaard if waarde is None else float(waarde)


def als_long(waarde: str | None, standaard: int) -> int:
    """ply_key_file_get_long: strtol(waarde, NULL, 0), dus '0x0e0f13' is zestientallig."""
    return standaard if waarde is None else int(waarde, 0)


def populate_grep(tekst: str, sleutel: str) -> list[str]:
    """Wat plymouth-populate-initrd (bij het maken van de initramfs) uit het bestand haalt.

    Dat script leest het bestand niet zoals Plymouth, maar met grep en sed:
        MODULE=$(grep "ModuleName *= *" thema.plymouth | sed 's/ModuleName *= *//')
        FONT=$(grep "\\bFont *= *" thema.plymouth | sed 's/Font *= *//' | head -1)
    Het kent dus geen groepen en geen opmerkingen: een opmerking met 'ImageDir=' erin zou als tweede regel
    meetellen, en dan zet het script de verkeerde map in de initramfs (of geen). Deze functie geeft de waarden van
    ALLE regels die het script zou vinden; de test eist er precies één, gelijk aan wat Plymouth zelf leest.
    Voor de lettertypes staat \\b ervoor (zoals in het script): 'TitleFont=' telt dan niet mee voor 'Font'.
    """
    import re
    voor = r"\b" if sleutel.endswith("Font") else ""
    zoek = re.compile(voor + re.escape(sleutel) + r" *= *")
    weg = re.compile(re.escape(sleutel) + r" *= *")
    return [weg.sub("", regel, count=1) for regel in tekst.splitlines() if zoek.search(regel)]


# ------------------------------------------------------------------------------------------------------ plaatjes ---

def png_maat(pad: Path) -> tuple[int, int]:
    """Breedte en hoogte van een PNG, zonder Qt (uit het IHDR-blok)."""
    with open(pad, "rb") as f:
        kop = f.read(24)
    if kop[:8] != b"\x89PNG\r\n\x1a\n" or kop[12:16] != b"IHDR":
        raise ValueError(f"{pad.name} is geen PNG")
    return struct.unpack(">II", kop[16:24])


@dataclass
class Thema:
    """Wat two-step uit het thema haalt: de instellingen en de maten van de plaatjes."""

    map: Path
    instellingen: dict[str, dict[str, str]]
    maten: dict[str, tuple[int, int]] = field(default_factory=dict)

    @classmethod
    def laad(cls, map_: Path, naam: str = "bugos") -> "Thema":
        tekst = (map_ / f"{naam}.plymouth").read_text(encoding="utf-8")
        maten = {p.name: png_maat(p) for p in sorted(map_.glob("*.png"))}
        return cls(map_, lees_sleutelbestand(tekst), maten)

    def two_step(self, sleutel: str) -> str | None:
        return self.instellingen.get("two-step", {}).get(sleutel)

    def getal(self, sleutel: str, standaard: float) -> float:
        return als_getal(self.two_step(sleutel), standaard)

    def maat(self, naam: str) -> tuple[int, int]:
        """(breedte, hoogte) van een plaatje; (0, 0) als het er niet is (two-step slaat het dan over)."""
        return self.maten.get(naam, (0, 0))

    def reeks(self, voorvoegsel: str) -> list[str]:
        """De plaatjes van een reeks in de volgorde van Plymouth (scandir met versionsort)."""
        namen = [n for n in self.maten if n.startswith(voorvoegsel) and n.endswith(".png")]
        # versionsort: getallen als getal vergelijken. Onze namen hebben vaste breedte (0001), dus gewoon sorteren
        # geeft dezelfde volgorde; voor de zekerheid toch op getal.
        def sleutel(n: str):
            kern = n[len(voorvoegsel):-4]
            return (int(kern) if kern.isdigit() else math.inf, n)
        return sorted(namen, key=sleutel)


# --------------------------------------------------------------------------------------------------- de plekken ---

@dataclass
class Vak:
    """Een rechthoek op het scherm, in logische pixels (x, y linksboven)."""

    naam: str
    x: int
    y: int
    b: int
    h: int

    @property
    def rechts(self) -> int:
        return self.x + self.b

    @property
    def onder(self) -> int:
        return self.y + self.h

    def op_scherm(self, breedte: int, hoogte: int) -> bool:
        return self.x >= 0 and self.y >= 0 and self.rechts <= breedte and self.onder <= hoogte

    def raakt(self, ander: "Vak") -> bool:
        return self.x < ander.rechts and ander.x < self.rechts and self.y < ander.onder and ander.y < self.onder


def _c_long(waarde: float) -> int:
    """Een double die C in een long/int stopt: afkappen richting nul (niet afronden)."""
    return int(waarde)


def gewone_stand(thema: Thema, breedte: int, hoogte: int) -> dict[str, Vak]:
    """Plekken in de gewone stand (opstarten en uitzetten), zonder voortgangsbalk.

    view_start_progress_animation: de throbber komt met zijn midden op
      (HorizontalAlignment x breedte, VerticalAlignment x hoogte).
    on_draw: header-image.png staat horizontaal in het midden, met zijn onderkant tegen de bovenkant van de
      throbber (sprite_height = hoogte van de throbber, want wij hebben geen progress-plaatjes).
    view_show_message: een bericht (bijv. van fsck) komt 10 pixels onder de throbber (MessageBelowAnimation).
    """
    uit: dict[str, Vak] = {}
    h_uitlijn = thema.getal("HorizontalAlignment", 0.5)
    v_uitlijn = thema.getal("VerticalAlignment", 0.5)
    tb = th = 0
    reeks = thema.reeks("throbber-")
    if reeks:
        tb = max(thema.maat(n)[0] for n in reeks)
        th = max(thema.maat(n)[1] for n in reeks)
        uit["throbber"] = Vak("throbber", _c_long(h_uitlijn * breedte - tb / 2.0),
                              _c_long(v_uitlijn * hoogte - th / 2.0), tb, th)
    hb, hh = thema.maat("header-image.png")
    if hb:
        # on_draw rekent met double en zet het in ply_rectangle_t (long): afkappen.
        uit["header"] = Vak("header", _c_long(breedte / 2.0 - hb / 2.0),
                            _c_long(v_uitlijn * hoogte - th / 2.0 - hh), hb, hh)
    if "throbber" in uit:
        uit["bericht"] = Vak("bericht", 0, uit["throbber"].onder + 10, breedte, 0)
    wb, wh = thema.maat("watermark.png")
    if wb:
        wx = thema.getal("WatermarkHorizontalAlignment", 1.0)
        wy = thema.getal("WatermarkVerticalAlignment", 0.5)
        uit["watermerk"] = Vak("watermerk", _c_long(breedte * wx - wb * wx), _c_long(hoogte * wy - wh * wy), wb, wh)
    return uit


def wachtwoord_stand(thema: Thema, breedte: int, hoogte: int, label_hoogte: int,
                     keymap_breedte: int | None = None, keymap_hoogte: int | None = None) -> dict[str, Vak]:
    """Plekken in de wachtwoordstand (view_show_prompt in plugin.c).

    label_hoogte: hoe hoog de zin van systemd wordt (hangt af van het lettertype in de initramfs; de echte proef
      in QEMU meet hem). keymap_breedte/-hoogte: de maat van het toetsenbord-blok (keyboard.png + 10 + de naam uit
      keymap-render.png); None = geen keymap-render.png, dan tekent Plymouth geen toetsenbord.
    Let op de 'unsigned' rekensommen van two-step: is box.png breder dan het scherm, of smaller dan lock + entry,
    dan wordt het verschil een reusachtig getal en valt alles buiten beeld. De test kijkt dat dat nooit kan.
    """
    uit: dict[str, Vak] = {}
    d_h = thema.getal("DialogHorizontalAlignment", 0.5)
    d_v = thema.getal("DialogVerticalAlignment", 0.5)
    lb, lh = thema.maat("lock.png")
    eb, eh = thema.maat("entry.png")
    bb, bh = thema.maat("box.png")
    if bb:
        if bb > breedte or bh > hoogte or bb < lb + eb or bh < max(lh, eh):
            raise ValueError(f"box.png ({bb}x{bh}) past niet bij scherm {breedte}x{hoogte} of bij lock+entry")
        dialoog = Vak("box", _c_long((breedte - bb) * d_h), _c_long((hoogte - bh) * d_v), bb, bh)
    else:
        db, dh = lb + eb, max(lh, eh)
        dialoog = Vak("dialoog", _c_long((breedte - db) * d_h), _c_long((hoogte - dh) * d_v), db, dh)
    uit["box"] = dialoog
    lx = _c_long(dialoog.x + (dialoog.b - (lb + eb)) / 2.0)
    ly = _c_long(dialoog.y + (dialoog.h - lh) / 2.0)
    uit["lock"] = Vak("lock", lx, ly, lb, lh)
    ex = lx + lb
    ey = _c_long(dialoog.y + (dialoog.h - eh) / 2.0)
    uit["entry"] = Vak("entry", ex, ey, eb, eh)
    onder = dialoog.onder
    # De zin van systemd: label_width = breedte * 100 / 80 (geen tikfout van ons: two-step maakt hem 125% breed),
    # midden op het scherm, direct onder de box.
    labelbreedte = breedte * 100 // 80
    uit["label"] = Vak("label", (breedte - labelbreedte) // 2, onder, labelbreedte, label_hoogte)
    onder += label_hoogte
    cb, ch = thema.maat("capslock.png")
    kb, kh = (keymap_breedte or 0), (keymap_hoogte or 0)
    rij = max(ch, kh)
    # x = (breedte - keymap) x DialogHorizontalAlignment; capslock direct rechts van de keymap (zonder ruimte).
    kx = _c_long((breedte - kb) * d_h)
    if kb:
        uit["toetsenbord"] = Vak("toetsenbord", kx, _c_long(onder + rij // 2 + (rij - kh) / 2.0), kb, kh)
    if cb:
        uit["capslock"] = Vak("capslock", kx + kb, _c_long(onder + rij // 2 + (rij - ch) / 2.0), cb, ch)
    return uit


def bolletjes(thema: Thema, entry: Vak, aantal: int) -> list[Vak]:
    """Waar de bolletjes (bullet.png) komen: ply_entry_draw_area in ply-entry.c.

    Bolletje i staat op x = entry.x + i x breedte + breedte/2, verticaal in het midden van entry.png. Passen ze
    niet meer, dan tekent Plymouth er zoveel als passen plus een half bolletje links (dat er meer zijn).
    """
    bb, bh = thema.maat("bullet.png")
    zichtbaar = max_bolletjes(thema)
    uit = []
    for i in range(min(aantal, zichtbaar)):
        uit.append(Vak(f"bullet{i}", _c_long(entry.x + i * bb + bb / 2.0), _c_long(entry.y + entry.h / 2.0 - bh / 2.0),
                       bb, bh))
    return uit


def max_bolletjes(thema: Thema) -> int:
    """get_max_number_of_visible_bullets in ply-entry.c (gehele getallen, zoals in C)."""
    bb = thema.maat("bullet.png")[0]
    eb = thema.maat("entry.png")[0]
    return eb // bb - (1 if (eb % bb) < (bb // 2) else 0)


def throbber_beeld(aantal_beelden: int, tijd: float) -> int:
    """Welk throbber-plaatje Plymouth op tijdstip 'tijd' (seconden na de start) laat zien (animate_at_time)."""
    deel = math.fmod(tijd, THROBBER_DUUR) / THROBBER_DUUR
    return int(aantal_beelden * deel)
