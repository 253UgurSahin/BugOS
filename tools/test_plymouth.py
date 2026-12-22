#!/usr/bin/env python3
"""Test van het BugOS-opstartscherm (het Plymouth-thema 'bugos'), zonder te herstarten.

Een kapot opstartthema kan het wachtwoordveld van een versleutelde schijf onzichtbaar maken; dan start zo'n computer
niet meer. Deze test kijkt daarom alles na wat zonder echte opstart te zien is:
  - bugos.plymouth leest goed, zowel zoals Plymouth het leest (ply-key-file.c) als zoals plymouth-populate-initrd
    het leest (grep), en noemt alleen sleutels die de module two-step kent;
  - elk plaatje dat two-step nodig heeft is er (anders valt Plymouth terug op tekst), is een gewone PNG, en heeft
    een maat die past: het veld valt op elk scherm van 640x480 tot 4K binnen beeld, niets overlapt;
  - het veld is goed te zien: wit veld op het donkere scherm, zwarte bolletjes op het witte veld (contrast);
  - tools/plymouth/make.py maakt precies deze plaatjes (met een kleine marge voor een andere Qt);
  - build_files/style.sh maakt het thema de standaard, zet keymap-render.png erbij en maakt daarna de initramfs.
Wat alleen in het gebouwde beeld kan (staat het thema echt in de initramfs?), doet tools/test_image.sh. Het echte
scherm met een versleutelde schijf in een virtuele computer: tools/plymouth/echt.sh.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_plymouth.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "plymouth"))

import twostep  # noqa: E402

THEMA = ROOT / "system_files" / "usr" / "share" / "plymouth" / "themes" / "bugos"
STYLE = ROOT / "build_files" / "style.sh"

# Sleutels die two-step 24.004.60 leest (create_plugin en load_mode_settings in plugin.c; ook te zien met
# 'strings /usr/lib64/plymouth/two-step.so'). Een tikfout in een sleutel negeert Plymouth zonder melding.
TWO_STEP_SLEUTELS = {
    "ImageDir", "Font", "TitleFont", "MonospaceFont", "HorizontalAlignment", "VerticalAlignment",
    "ProgressBarHorizontalAlignment", "ProgressBarVerticalAlignment", "WatermarkHorizontalAlignment",
    "WatermarkVerticalAlignment", "SecureBootHorizontalAlignment", "SecureBootVerticalAlignment",
    "DialogHorizontalAlignment", "DialogVerticalAlignment", "TitleHorizontalAlignment", "TitleVerticalAlignment",
    "Transition", "TransitionDuration", "BackgroundStartColor", "BackgroundEndColor", "ProgressBarBackgroundColor",
    "ProgressBarForegroundColor", "ProgressBarWidth", "ProgressBarHeight", "ConsoleLogTextColor",
    "DialogClearsFirmwareBackground", "MessageBelowAnimation", "ProgressFunction", "ShowAnimationPercent",
    "ScaleBackgroundImage",
}
STAND_SLEUTELS = {"SuppressMessages", "ProgressBarShowPercentComplete", "UseProgressBar", "UseFirmwareBackground",
                  "UseAnimation", "UseEndAnimation", "Title", "SubTitle"}
THEMA_SLEUTELS = re.compile(r"^(Name|Description)(\[[A-Za-z_@]+\])?$|^ModuleName$")

# Schermen (logische pixels) waarop alles binnen beeld moet passen. HiDPI-schermen tellen met hun logische maat
# (Plymouth kiest schaal 2 vanaf 192 dpi en 1200 hoog): 2560x1600 -> 1280x800, 2256x1504 -> 1128x752, enz.
SCHERMEN = [(640, 480), (800, 600), (1024, 600), (1024, 768), (1128, 752), (1280, 720), (1280, 800), (1360, 768),
            (1366, 768), (1440, 900), (1600, 900), (1920, 1080), (1920, 1200), (2560, 1080), (2560, 1440),
            (3440, 1440), (3840, 2160), (800, 1280)]
# De zin van systemd: in de initramfs Noto Sans op 11 punt; één regel is 20 hoog (gemeten in echt.sh).
LABEL_HOOGTE = 20
# Het toetsenbord-blok met Fedora's keymap-render.png: keyboard.png + 10 + de naam (tot ~90 breed), 50 hoog.
KEYMAP_EXTRA = 90

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def contrast(a, b) -> float:
    """WCAG-contrast tussen twee QColor's."""
    def lum(c):
        def kanaal(v):
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * kanaal(c.red()) + 0.7152 * kanaal(c.green()) + 0.0722 * kanaal(c.blue())
    l1, l2 = sorted((lum(a), lum(b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_bestand() -> twostep.Thema | None:
    pad = THEMA / "bugos.plymouth"
    klopt(pad.is_file(), "thema: bugos.plymouth staat er")
    if not pad.is_file():
        return None
    tekst = pad.read_text(encoding="utf-8")
    try:
        groepen = twostep.lees_sleutelbestand(tekst)
        klopt(True, "bugos.plymouth: elke regel leest Plymouth zoals bedoeld (geen lege waarde, geen opmerking "
                    "achter een waarde, geen dubbele sleutel)")
    except twostep.SleutelFout as e:
        klopt(False, f"bugos.plymouth: {e}")
        return None
    kop = groepen.get("Plymouth Theme", {})
    klopt(kop.get("ModuleName") == "two-step", "bugos.plymouth: ModuleName=two-step (de module van Fedora zelf)")
    klopt(kop.get("Name") == "BugOS", "bugos.plymouth: Name=BugOS")
    vreemd = [s for s in kop if not THEMA_SLEUTELS.match(s)]
    klopt(not vreemd, f"bugos.plymouth: [Plymouth Theme] kent alleen Name, Description en ModuleName {vreemd}")
    ts = groepen.get("two-step", {})
    klopt(ts.get("ImageDir") == "/usr/share/plymouth/themes/bugos",
          f"bugos.plymouth: ImageDir is de eigen map ({ts.get('ImageDir')})")
    vreemd = sorted(set(ts) - TWO_STEP_SLEUTELS)
    klopt(not vreemd, f"bugos.plymouth: [two-step] noemt alleen sleutels die two-step leest {vreemd}")
    groepnamen = set(groepen) - {"Plymouth Theme", "two-step"}
    klopt(groepnamen <= set(twostep.STANDEN), f"bugos.plymouth: alleen standen die two-step kent ({sorted(groepnamen)})")
    for stand in groepnamen:
        vreemd = sorted(set(groepen[stand]) - STAND_SLEUTELS)
        klopt(not vreemd, f"bugos.plymouth: [{stand}] noemt alleen sleutels die two-step leest {vreemd}")
    for stand in ("boot-up", "shutdown", "reboot"):
        # Zonder UseEndAnimation=false zou two-step de throbber-plaatjes als 'eind-animatie' gebruiken en tijdens
        # het wachten niets laten bewegen (view_load_end_animation, oude naamgeving).
        klopt(twostep.als_bool(groepen.get(stand, {}).get("UseEndAnimation", "true")) is False,
              f"bugos.plymouth: [{stand}] UseEndAnimation=false (de bolletjes blijven tijdens het wachten bewegen)")
    for sleutel in sorted(ts):
        waarde = ts[sleutel]
        if sleutel.endswith("Alignment") or sleutel == "TransitionDuration":
            try:
                getal = float(waarde)
                klopt(0.0 <= getal <= 1.0 or sleutel == "TransitionDuration", f"bugos.plymouth: {sleutel}={waarde}")
            except ValueError:
                klopt(False, f"bugos.plymouth: {sleutel}={waarde} is geen getal")
        if sleutel.endswith("Color"):
            klopt(re.fullmatch(r"0x[0-9a-f]{6}", waarde) is not None, f"bugos.plymouth: {sleutel}={waarde} (0xrrggbb)")
    # plymouth-populate-initrd leest met grep: precies één regel per sleutel, en dezelfde waarde als Plymouth.
    for sleutel, verwacht in (("ModuleName", kop.get("ModuleName")), ("ImageDir", ts.get("ImageDir"))):
        gevonden = twostep.populate_grep(tekst, sleutel)
        klopt(gevonden == [verwacht], f"initramfs-script: '{sleutel}' staat op precies één regel ({gevonden})")
    for sleutel in ("Font", "TitleFont"):
        gevonden = twostep.populate_grep(tekst, sleutel)
        klopt(bool(gevonden) and gevonden[0] == ts.get(sleutel),
              f"initramfs-script: '{sleutel}' leest '{gevonden[:1]}', Plymouth '{ts.get(sleutel)}'")
    # De letters: 'Sans' is de standaardletter, die de initramfs toch al heeft (geen extra lettertype erin).
    klopt((ts.get("Font") or "").split()[0] == "Sans", "bugos.plymouth: Font=Sans ... (geen extra lettertype in de initramfs)")
    # Achtergrond donker: Plymouth tekent zijn eigen teksten (de zin van systemd, meldingen) altijd in wit.
    achter = twostep.als_long(ts.get("BackgroundStartColor"), -1)
    klopt(achter == twostep.als_long(ts.get("BackgroundEndColor"), -2), "bugos.plymouth: effen achtergrond")
    r, g, b = (achter >> 16) & 255, (achter >> 8) & 255, achter & 255
    klopt(0.2126 * r + 0.7152 * g + 0.0722 * b < 40, f"bugos.plymouth: achtergrond is donker (Plymouth schrijft wit) "
                                                    f"(0x{achter:06x})")
    return twostep.Thema.laad(THEMA)


def test_plaatjes(thema: twostep.Thema) -> None:
    for naam in twostep.VERPLICHT:
        klopt(naam in thema.maten, f"plaatjes: {naam} staat er (zonder valt Plymouth terug op tekst)")
    bekend = set(twostep.BEKEND)
    vreemd = [n for n in thema.maten if n not in bekend and not n.startswith("throbber-")]
    klopt(not vreemd, f"plaatjes: alleen namen die two-step gebruikt {vreemd}")
    klopt("keymap-render.png" not in thema.maten,
          "plaatjes: keymap-render.png staat NIET in de repo (style.sh kopieert hem uit Fedora's spinner)")
    for naam in sorted(thema.maten):
        with open(THEMA / naam, "rb") as f:
            kop = f.read(26)
        klopt(kop[24] == 8 and kop[25] in (2, 6), f"plaatjes: {naam} is een gewone 8-bits PNG (RGB of RGBA)") \
            if not naam.startswith("throbber-") else None
    reeks = thema.reeks("throbber-")
    klopt(len(reeks) >= 2 and reeks == [f"throbber-{i:04d}.png" for i in range(1, len(reeks) + 1)],
          f"throbber: {len(reeks)} plaatjes, doorgenummerd vanaf 0001")
    klopt(len({thema.maat(n) for n in reeks}) == 1, "throbber: alle plaatjes even groot")
    for n in reeks:
        with open(THEMA / n, "rb") as f:
            kop = f.read(26)
        if not (kop[24] == 8 and kop[25] == 6):
            klopt(False, f"throbber: {n} is geen 8-bits RGBA-PNG")
            break
    lb, lh = thema.maat("lock.png")
    eb, eh = thema.maat("entry.png")
    bb, bh = thema.maat("box.png")
    ub, uh = thema.maat("bullet.png")
    klopt(lh == eh, f"veld: lock.png en entry.png even hoog ({lh} en {eh}), dan sluiten ze naadloos aan")
    klopt(bb >= lb + eb and bh >= eh and (bh - eh) % 2 == 0 and (bb - lb - eb) % 2 == 0,
          f"veld: box.png ({bb}x{bh}) is groot genoeg voor lock + entry en het veld valt op hele pixels")
    klopt(uh <= eh and (eh - uh) % 2 == 0, f"veld: bullet.png ({ub}x{uh}) past in het veld en staat er precies midden in")
    klopt(twostep.max_bolletjes(thema) >= 16, f"veld: er passen {twostep.max_bolletjes(thema)} bolletjes in het veld")
    breedste = max(b for b, _ in thema.maten.values())
    klopt(breedste <= 640, f"plaatjes: niets is breder dan 640 (het kleinste scherm) ({breedste})")


def test_plekken(thema: twostep.Thema) -> None:
    km_b = thema.maat("keyboard.png")[0] + twostep.KEYMAP_TUSSENRUIMTE + KEYMAP_EXTRA
    km_h = max(thema.maat("keyboard.png")[1], 50)
    for b, h in SCHERMEN:
        gewoon = twostep.gewone_stand(thema, b, h)
        goed = all(v.op_scherm(b, h) for k, v in gewoon.items() if k != "bericht")
        goed = goed and not gewoon["header"].raakt(gewoon["throbber"])
        try:
            ww = twostep.wachtwoord_stand(thema, b, h, LABEL_HOOGTE, km_b, km_h)
        except ValueError as e:
            klopt(False, f"scherm {b}x{h}: {e}")
            continue
        veld = [ww["box"], ww["lock"], ww["entry"]]
        goed_ww = all(v.op_scherm(b, h) for v in veld) and 0 <= ww["label"].y and ww["label"].onder <= h
        goed_ww = goed_ww and ww["lock"].rechts == ww["entry"].x and ww["lock"].y == ww["entry"].y
        bol = twostep.bolletjes(thema, ww["entry"], 50)
        goed_ww = goed_ww and all(ww["entry"].x <= v.x and v.rechts <= ww["entry"].rechts for v in bol)
        # Het toetsenbord en Caps Lock: op heel kleine schermen mag Caps Lock de rand raken, maar boven de onderkant.
        onder = max(ww["toetsenbord"].onder, ww["capslock"].onder)
        goed_ww = goed_ww and onder <= h and ww["capslock"].rechts <= b + (0 if b >= 800 else 200)
        klopt(goed and goed_ww, f"scherm {b}x{h}: logo, bolletjes, veld, zin van systemd en toetsenbord binnen beeld")


def test_inhoud(thema: twostep.Thema) -> None:
    from PySide6.QtGui import QColor, QImage
    achter = QColor(f"#{twostep.als_long(thema.two_step('BackgroundStartColor'), 0):06x}")
    entry = QImage(str(THEMA / "entry.png"))
    lock = QImage(str(THEMA / "lock.png"))
    veld = QColor.fromRgba(entry.pixel(entry.width() // 2, entry.height() // 2))
    klopt(veld.alpha() == 255 and contrast(veld, achter) >= 7, f"veld: het witte veld springt eruit op de achtergrond "
                                                              f"(contrast {contrast(veld, achter):.1f})")
    bullet = QImage(str(THEMA / "bullet.png"))
    stip = QColor.fromRgba(bullet.pixel(bullet.width() // 2, bullet.height() // 2))
    klopt(stip.alpha() == 255 and contrast(stip, veld) >= 7, f"veld: bolletjes goed te zien op het veld "
                                                            f"(contrast {contrast(stip, veld):.1f})")
    # Naad: de laatste kolom van lock.png en de eerste van entry.png zijn hetzelfde stuk veld.
    naad = max(abs(QColor.fromRgba(lock.pixel(lock.width() - 1, y)).red() - QColor.fromRgba(entry.pixel(0, y)).red())
               for y in range(entry.height()))
    klopt(naad <= 8, f"veld: lock.png en entry.png sluiten naadloos aan (grootste verschil {naad})")
    rand = QColor.fromRgba(entry.pixel(entry.width() // 2, 0))
    klopt(rand.red() > 180 and rand.green() < 90, f"veld: rode rand bovenaan, zoals het inlogscherm ({rand.name()})")
    box = QImage(str(THEMA / "box.png"))
    midden = [QColor.fromRgba(box.pixel(x, y)).alpha() for y in range((box.height() - thema.maat("entry.png")[1]) // 2,
              (box.height() + thema.maat("entry.png")[1]) // 2) for x in range(0, box.width(), 4)]
    klopt(max(midden) == 0, "box.png: doorzichtig waar het veld komt (het veld wordt erop getekend)")
    inkt = sum(1 for y in range(box.height()) for x in range(0, box.width(), 2)
               if QColor.fromRgba(box.pixel(x, y)).alpha() > 128)
    klopt(inkt > 1500, f"box.png: er staat tekst boven en onder het veld ({inkt})")
    header = QImage(str(THEMA / "header-image.png"))
    rood = sum(1 for y in range(0, header.height(), 2) for x in range(0, header.width(), 2)
               if (c := QColor.fromRgba(header.pixel(x, y))).alpha() > 200 and c.red() > 180 and c.green() < 110)
    klopt(rood > 500, f"header-image.png: het rode lieveheersbeestje staat erin ({rood})")
    # Elk bolletje van de throbber licht een keer fel op en is ook een keer rustig.
    reeks = thema.reeks("throbber-")
    eerste = QImage(str(THEMA / reeks[0]))
    plekken = [eerste.width() // 2 + d for d in (-20, 0, 20)]
    for i, x in enumerate(plekken):
        a = [QColor.fromRgba(QImage(str(THEMA / n)).pixel(x, eerste.height() // 2)).alpha() for n in reeks]
        klopt(max(a) >= 240 and min(a) <= 100, f"throbber: bolletje {i + 1} licht op en dooft weer (dekking {min(a)}..{max(a)})")


def test_maker() -> None:
    import make
    problemen = make.controleer(THEMA)
    for pr in problemen:
        print(f"      {pr}")
    klopt(not problemen, "make.py: maakt precies het thema dat in de repo staat")
    # English first, like the rest of BugOS; the boot screen cannot know your language yet (B029).
    klopt(make.TITEL[0] == "Your files are locked" and make.UITLEG[0].startswith("Type the password")
          and make.CAPS == "Caps Lock is on"
          and all(regel.startswith(("Updating ", "Upgrading ", "Resetting ", "Do not "))
                  for stand in make.STANDEN_TEKST.values() for regel in stand),
          f"texts: English first, Dutch under it; the Caps Lock warning too ({make.TITEL[0]!r}, {make.CAPS!r})")
    # The same on a computer that has another font called Inter (B024): fontconfig here says JetBrains Mono is 'Inter'.
    with tempfile.TemporaryDirectory(prefix="bugos-plymouth-font-") as d:
        fonts = Path(d) / "fonts"
        fonts.mkdir()
        shutil.copy(ROOT / "system_files/usr/share/fonts/bugos/JetBrainsMonoVariable.ttf", fonts / "other.ttf")
        (Path(d) / "fonts.conf").write_text(
            '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
            f"<dir>{fonts}</dir><cachedir>{d}/cache</cachedir>"
            '<match target="scan"><edit name="family" mode="assign"><string>Inter</string></edit></match></fontconfig>')
        r = subprocess.run([sys.executable, str(ROOT / "tools/plymouth/make.py"), "--controleer"], capture_output=True,
                           text=True, timeout=120, env=dict(os.environ, QT_QPA_PLATFORM="offscreen",
                                                            FONTCONFIG_FILE=f"{d}/fonts.conf"))
    klopt(r.returncode == 0, f"make.py: also on a computer with its own font called Inter ({r.stdout.strip()[:200]!r})")


def test_style() -> None:
    tekst = STYLE.read_text(encoding="utf-8")
    zet = tekst.find("plymouth-set-default-theme bugos")
    keymap = tekst.find("spinner/keymap-render.png")
    dracut = tekst.find("dracut --no-hostonly")
    klopt(zet > 0, "style.sh: maakt bugos het standaard-opstartscherm (plymouth-set-default-theme bugos)")
    klopt(0 < keymap < zet, "style.sh: zet Fedora's keymap-render.png in het thema vóór het de standaard wordt")
    klopt(0 < zet < dracut, "style.sh: maakt de initramfs opnieuw NA het kiezen van het thema (anders zit het er niet in)")
    # Fedora's eigen keuze (bgrt) in plymouthd.defaults blijft staan: die probeert Plymouth als 'bugos' niet laadt.
    klopt(not re.search(r"^[^#\n]*(sed|>|install|cp|rm)[^#\n]*plymouthd\.defaults", tekst, re.M),
          "style.sh: laat Fedora's plymouthd.defaults (bgrt) staan als reserve")
    klopt("spinner/watermark.png" in tekst, "style.sh: de reserve (bgrt) toont nog steeds het BugOS-logo")
    # Sharp on big screens: the splash waits for the real graphics driver (never the firmware's lower resolution,
    # stretched by the monitor), and shows without a delay. Written to plymouthd.conf before the initramfs is made.
    instelling = tekst.find("UseSimpledrmNoLuks=0")
    klopt(0 < zet < instelling < dracut and "ShowDelay=0" in tekst[zet:dracut],
          "style.sh: UseSimpledrmNoLuks=0 and ShowDelay=0 in plymouthd.conf, before the initramfs is made")
    klopt(not re.search(r"^[^#\n]*DeviceScale", tekst, re.M),
          "style.sh: no fixed DeviceScale (Plymouth picks 1 or 2 per screen itself)")


def main() -> int:
    from PySide6.QtGui import QGuiApplication
    import make
    make.own_fonts_only()
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841
    thema = test_bestand()
    if thema is not None:
        test_plaatjes(thema)
        test_plekken(thema)
        test_inhoud(thema)
    test_maker()
    test_style()
    print()
    print("Alles goed." if not fouten else f"{fouten} fout(en).")
    return 1 if fouten else 0


if __name__ == "__main__":
    sys.exit(main())
