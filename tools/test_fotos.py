#!/usr/bin/env python3
"""Test van Foto's (bugos-fotos): de map doorbladeren, zoomen, draaien zonder kwaliteitsverlies (EXIF), weggooien,
de gegevens van een foto, en wat er gebeurt als de map verandert.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_fotos.py
"""
from __future__ import annotations

import contextlib
import functools
import importlib.machinery
import importlib.util
import os
import random
import re
import resource
import shutil
import signal
import stat
import struct
import sys
import tempfile
import time
import types
import zlib
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-fotos-test-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), LC_ALL="nl_NL.UTF-8", LANGUAGE="nl",
                  XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_files_tegels as tiles  # noqa: E402
import bugos_fotos as fo  # noqa: E402
import hostile_pictures as hostile  # noqa: E402
from PySide6.QtCore import QLocale, QPoint, QPointF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QColorSpace, QImage, QImageReader, QPainter, QTransform  # noqa: E402

# ------------------------------------------------------------------------------------------------ de map
klopt([p.name for p in fo.by_name([Path(n) for n in ("IMG 10.jpg", "img 2.JPG", "IMG 1.jpg", "b.png", "A.png")])]
      == ["A.png", "b.png", "IMG 1.jpg", "img 2.JPG", "IMG 10.jpg"], "volgorde zoals Bestanden: 2 voor 10, A/a gelijk")
# B525: Photos goes through a folder in the order in which Files shows it, by the rules of your language.
_names = ["Beach 2.png", "Beach 10.png", "Élodie.png", "Évian.png", "Anna.png", "Zoo.png", "Özil.png", "Oslo.png", "_plan.png",
          "(1).png", "a b.png", "ab.png", "①1 plan.png"]
_language = QLocale()
_orders = []
for _which in ("en_US", "nl_NL", "sv_SE"):
    QLocale.setDefault(QLocale(_which))
    _files = sorted(_names, key=functools.cmp_to_key(tiles.Sorteerder().collator.compare))
    _photos = [p.name for p in fo.by_name(map(Path, _names))]
    _orders.append(_photos)
    klopt(_photos == _files, f"B525: the same order as in Files ({_which}: {_photos})")
QLocale.setDefault(_language)
klopt([o.index("Özil.png") < o.index("Zoo.png") for o in _orders] == [True, True, False],
      "B525: Ö comes with the O, and in Swedish after the Z")
klopt(fo.na_weghalen([Path("a"), Path("b"), Path("c")], 1) == 1 and fo.na_weghalen([Path("a"), Path("b")], 1) == 0
      and fo.na_weghalen([Path("a")], 0) == -1, "na weggooien: de volgende, aan het eind de vorige, anders niets")
klopt(fo.passend(4000, 3000, 800, 600) == 0.2 and fo.passend(400, 300, 800, 600) == 1.0
      and fo.passend(400, 300, 800, 600, groter_mag=True) == 2.0, "passend: kleiner maken, niet opblazen")
klopt(fo.volgende_zoom(1.0, True) == 1.25 and fo.volgende_zoom(1.0, False) == 0.75 and fo.volgende_zoom(0.4, True) == 0.5
      and fo.volgende_zoom(32, True) == 32 and fo.volgende_zoom(0.05, False) <= 0.05, "zoomstappen")
klopt(fo.exif_datum("2024:07:21 14:03:09") == (2024, 7, 21, 14, 3) and fo.exif_datum("0000:00:00 00:00:00") is None
      and fo.exif_datum("") is None, "de datum uit EXIF; een lege (0000:00:00) telt niet")


def jpeg(b: int = 60, h: int = 40, kwaliteit: int = 92) -> bytes:
    """Een JPEG die links-boven rood is en rechts-onder blauw (zo zie je hoe hij staat)."""
    img = QImage(b, h, QImage.Format.Format_RGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.fillRect(0, 0, b // 3, h // 3, QColor("#ff0000"))
    p.fillRect(b - b // 3, h - h // 3, b // 3, h // 3, QColor("#0000ff"))
    p.end()
    # (Through a file, not a QBuffer made in Python: see zoals_getoond.)
    tijdelijk = TMP / "jpeg-maken.jpg"
    img.save(str(tijdelijk), "JPEG", kwaliteit)
    data = tijdelijk.read_bytes()
    tijdelijk.unlink()
    return data


def zoals_getoond(data: bytes) -> QImage:
    # Through a file, not a QBuffer made in Python: Qt then waits for Python while it holds the lock of its image plug-ins, and
    # another thread that reads a photo waits for that lock.
    tijdelijk = TMP / "zoals-getoond.bin"
    tijdelijk.write_bytes(data)
    r = QImageReader(str(tijdelijk))
    r.setAutoTransform(True)
    return r.read().convertToFormat(QImage.Format.Format_RGB32)


def hoeken(img: QImage) -> tuple:
    """Welke hoek rood en welke blauw is (een JPEG is niet precies: grof bekeken)."""
    def kleur(x: int, y: int) -> str:
        c = img.pixelColor(x, y)
        return "r" if c.red() > 180 and c.blue() < 90 else ("b" if c.blue() > 180 and c.red() < 90 else "w")
    b, h = img.width() - 1, img.height() - 1
    return (img.width(), img.height(), kleur(2, 2), kleur(b - 2, 2), kleur(b - 2, h - 2), kleur(2, h - 2))


# ------------------------------------------------------------------------------------------------ EXIF en draaien
kaal = jpeg()
klopt(not fo.lees_exif(kaal).heeft_exif and fo.lees_exif(b"geen jpeg").orientatie is None,
      "een JPEG zonder EXIF (en iets dat geen JPEG is): niets gevonden, geen fout")
basis = zoals_getoond(kaal)


def verwacht(orientatie: int) -> tuple:
    """Hoe de foto er volgens de EXIF-regels uitziet: eerst spiegelen, dan rechtsom draaien."""
    r, m = fo._NAAR_DRAAI[orientatie]
    img = (basis.flipped(Qt.Orientation.Horizontal) if hasattr(basis, "flipped") else basis.mirrored(True, False)) \
        if m else basis
    return hoeken(img.transformed(QTransform().rotate(90 * r)))


goed = []
for o in range(1, 9):
    met = fo.met_orientatie(kaal, o)
    goed.append(met is not None and fo.lees_exif(met).orientatie == o and hoeken(zoals_getoond(met)) == verwacht(o))
klopt(all(goed), f"alle 8 EXIF-standen: Qt laat de foto zo zien als wij denken ({goed})")
goed = []
for o in range(1, 9):
    for k in (1, -1, 2, 3):
        nieuw = fo.met_orientatie(kaal, fo.draai_orientatie(o, k))
        voor = zoals_getoond(fo.met_orientatie(kaal, o))
        goed.append(hoeken(zoals_getoond(nieuw)) == hoeken(voor.transformed(QTransform().rotate(90 * k))))
klopt(all(goed), "draaien vanuit elke stand (ook gespiegeld): de foto draait precies zoals je klikt")
een = fo.met_orientatie(kaal, 6)
twee = fo.met_orientatie(een, 3)
klopt(len(twee) == len(een) and fo.lees_exif(twee).orientatie == 3
      and twee[twee.index(b"\xff\xda"):] == kaal[kaal.index(b"\xff\xda"):],
      "nog eens draaien: alleen het getal verandert (zelfde lengte), het beeld zelf blijft precies gelijk")


def exif_blok(orde: str, ifd0: list, sub: list | None = None) -> bytes:
    """Een EXIF-stuk (APP1) met deze tags: [(tag, soort, waarde)]; soort 2 = tekst, 3 = getal."""
    kop = (b"II" if orde == "<" else b"MM") + struct.pack(orde + "HI", 42, 8)
    lijsten = [ifd0] + ([sub] if sub else [])
    plek_ifd = [8]
    plek_ifd.append(8 + 2 + 12 * (len(ifd0) + (1 if sub else 0)) + 4)
    extra_begin = plek_ifd[-1] + (2 + 12 * len(sub) + 4 if sub else 0)
    extra = b""
    delen = b""
    for n, lijst in enumerate(lijsten):
        items = list(lijst)
        if n == 0 and sub:
            items.append((0x8769, 4, plek_ifd[1]))
        delen += struct.pack(orde + "H", len(items))
        for tag, soort, waarde in sorted(items):
            if soort == 2:
                ruw = waarde.encode() + b"\x00"
                if len(ruw) <= 4:
                    delen += struct.pack(orde + "HHI", tag, 2, len(ruw)) + ruw.ljust(4, b"\x00")
                else:
                    delen += struct.pack(orde + "HHII", tag, 2, len(ruw), extra_begin + len(extra))
                    extra += ruw
            elif soort == 3:
                delen += struct.pack(orde + "HHIHH", tag, 3, 1, waarde, 0)
            else:
                delen += struct.pack(orde + "HHII", tag, 4, 1, waarde)
        delen += struct.pack(orde + "I", 0)
    inhoud = b"Exif\x00\x00" + kop + delen + extra
    return b"\xff\xe1" + struct.pack(">H", len(inhoud) + 2) + inhoud


def met_exif(data: bytes, blok: bytes) -> bytes:
    return data[:2] + blok + data[2:]


camera = met_exif(kaal, exif_blok("<", [(0x010F, 2, "Canon"), (0x0110, 2, "Canon EOS 80D")],
                                  [(0x9003, 2, "2024:07:21 14:03:09")]))
e = fo.lees_exif(camera)
klopt(e.heeft_exif and e.camera == "Canon EOS 80D" and e.datum == "2024:07:21 14:03:09" and e.orientatie is None,
      f"EXIF van een camera (Intel-volgorde): datum en camera ({e.camera!r}, {e.datum!r})")
# B501: EXIF without that number (a camera without a position sensor): it is added, and nothing else changes. Photos compressed such a
# photo again, and the date and the camera were gone.
for _order, _name in (("<", "Intel"), (">", "Motorola")):
    _old = met_exif(kaal, exif_blok(_order, [(0x010F, 2, "Canon"), (0x0110, 2, "Canon EOS 80D"), (0x0132, 2, "2024:07:22 10:00:00")],
                                    [(0x9003, 2, "2024:07:21 14:03:09")]))
    _new = fo.met_orientatie(_old, 6)
    _e = fo.lees_exif(_new or b"")
    klopt(_new is not None and _new[_new.index(b"\xff\xdb"):] == kaal[kaal.index(b"\xff\xdb"):] and (_e.camera, _e.datum, _e.orientatie)
          == ("Canon EOS 80D", "2024:07:21 14:03:09", 6) and hoeken(zoals_getoond(_new)) == verwacht(6),
          f"B501: EXIF without an orientation ({_name}): the number is added, the rest and the picture stay ({_e.camera!r}, {_e.datum!r})")
    _again = fo.met_orientatie(_new or b"", 3)
    klopt(_again is not None and len(_again) == len(_new) and hoeken(zoals_getoond(_again)) == verwacht(3),
          f"B501: and the next time only the number changes ({_name})")
_full = met_exif(kaal, exif_blok("<", [(0x010F, 2, "Canon"), (0x9999, 2, "x" * 65400)], [(0x9003, 2, "2024:07:21 14:03:09")]))
klopt(fo.lees_exif(_full).camera == "Canon" and fo.met_orientatie(_full, 6) is None, "B501: no room left in the EXIF: that cannot be done")
telefoon = met_exif(kaal, exif_blok(">", [(0x0112, 3, 1), (0x010F, 2, "Fairphone"), (0x0110, 2, "FP5")]))
nieuw = fo.met_orientatie(telefoon, 8)
klopt(nieuw is not None and len(nieuw) == len(telefoon) and fo.lees_exif(nieuw).orientatie == 8
      and fo.lees_exif(nieuw).camera == "Fairphone FP5" and hoeken(zoals_getoond(nieuw)) == verwacht(8),
      "EXIF met stand-getal (Motorola-volgorde): alleen dat getal verandert, de rest blijft")
klopt(fo.lees_exif(kaal[:2] + b"\xff\xe1\x00\x08Exif\x00\x00" + kaal[2:]).orientatie is None
      and fo.lees_exif(b"\xff\xd8\xff\xe1\xff\xff").orientatie is None, "kapotte EXIF: geen fout")

# ------------------------------------------------------------------------------------------------ de foto's
MAP = THUIS / "Afbeeldingen" / "vakantie"
MAP.mkdir(parents=True)
for naam, b, h in (("IMG_0001.jpg", 120, 80), ("IMG_0002.jpg", 90, 140), ("IMG_0010.jpg", 100, 100)):
    (MAP / naam).write_bytes(jpeg(b, h))
_png = QImage(80, 50, QImage.Format.Format_RGB32)
_png.fill(QColor("#00ff00"))
_png.setPixelColor(0, 0, QColor("#ff0000"))
_png.save(str(MAP / "schets.png"))
(MAP / ".verborgen.jpg").write_bytes(jpeg())
(MAP / "notities.txt").write_text("geen foto")
(MAP / "submap.jpg").mkdir()
klopt([p.name for p in fo.fotos_in_map(MAP)] == ["IMG_0001.jpg", "IMG_0002.jpg", "IMG_0010.jpg", "schets.png"],
      "de foto's in de map: op naam, zonder verborgen bestanden, tekst of mappen")
(MAP / "geheim.jpg").write_bytes(b"x")
os.chmod(MAP / "geheim.jpg", 0o600)
fo.schrijf_veilig(MAP / "geheim.jpg", b"y")
klopt((MAP / "geheim.jpg").read_bytes() == b"y" and stat.S_IMODE((MAP / "geheim.jpg").stat().st_mode) == 0o600
      and not [p for p in MAP.iterdir() if p.name.endswith(".bugos-bezig")], "veilig schrijven houdt de rechten")
(MAP / "geheim.jpg").unlink()
# B391: a name can be 255 bytes long, and the hidden temporary name beside it was longer than the name itself.
LONG = THUIS / "long names"
LONG.mkdir()
for _naam in ("n" * 231 + ".jpg", "n" * 251 + ".jpg", "日" * 83 + "ab.jpg"):
    (LONG / _naam).write_bytes(b"x")
    with contextlib.suppress(OSError):
        fo.schrijf_veilig(LONG / _naam, b"y")
    klopt((LONG / _naam).read_bytes() == b"y", f"B391: a photo with a name of {len(os.fsencode(_naam))} bytes can be saved")
klopt(len(list(LONG.iterdir())) == 3, "B391: no temporary file left")
shutil.rmtree(LONG)

lader = importlib.machinery.SourceFileLoader("fotos", str(ROOT / "system_files/usr/bin/bugos-fotos"))
spec = importlib.util.spec_from_loader("fotos", lader)
ft = importlib.util.module_from_spec(spec)
lader.exec_module(ft)

from PySide6.QtTest import QTest  # noqa: E402
from bugos_titlebar import TitleBar  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

app = ft.maak_app("bugos-fotos", "bugos-fotos.desktop", ["test"])
vragen: list[str] = []
antwoord = [True]
ft.vraag_ja = lambda _o, kop, *_r, **_k: vragen.append(kop) or antwoord[0]
gestart: list[tuple] = []
ft.start = lambda *a: gestart.append(a)
PRULLENBAK = TMP / "prullenbak"
PRULLENBAK.mkdir()
prullenbak_werkt = [True]


def nep_prullenbak(pad: Path) -> bool:
    if not prullenbak_werkt[0]:
        return False
    shutil.move(str(pad), PRULLENBAK / pad.name)
    return True


ft.naar_prullenbak = nep_prullenbak
ft.Fotos.MOMENT, MOMENT = 60, ft.Fotos.MOMENT    # (how fast this computer is does not matter here, only for B637)


def read_ahead(pad: Path) -> QImage | None:
    """This photo, when Photos has read it already (or is busy with it)."""
    job = w.photos._jobs.get(str(pad))
    return job.result[0].image if job is not None and job.done.wait(60) else None

w = ft.Fotos([])
w.show()
QTest.qWait(50)
klopt(w.stapel.currentWidget() is w.leeg and not w.fotoknoppen.isVisible() and w.windowTitle() == "Foto's",
      "zonder foto: 'Foto openen', zonder knoppen die niets doen")
w.close()

w = ft.Fotos([str(MAP / "IMG_0002.jpg")])
w.resize(900, 700)
w.show()
QTest.qWait(80)
klopt(w.windowTitle() == "IMG_0002.jpg" and w.teller.text() == "2 van 4" and w.strook.count() == 4
      and w.fotoknoppen.isVisible(), f"een foto openen: de map erbij ({w.teller.text()}, strook {w.strook.count()})")
# The title bar (design step 8): ≡ and the app name, in the middle 'name · 2 of 4', the (i) toggle before the window
# buttons, 8 px apart; no second row with the name any more.
_b = w.boven
klopt(isinstance(_b, TitleBar) and _b.geometry().topLeft() == QPoint(0, 0) and _b.height() == 39 and _b.line,
      f"the title bar: at the top, 38 px and a hairline ({_b.geometry()})")
_m = w.k_meer.mapTo(_b, QPoint(0, 0))
_t = _b.title.mapTo(_b, QPoint(0, 0)).x() if _b.title is not None else -1
klopt(_b.title is not None and _b.title.text() == "Foto's" and (_m.x(), _m.y(), w.k_meer.width(), w.k_meer.height())
      == (8, 6, 28, 26) and w.k_meer.ink == "tekst" and _t == 44,
      f"≡ at (8, 6) in tekst and the app name at x=44 ({_m}, {_t})")
_n = w.naam.mapTo(_b, QPoint(0, 0)).x()
_eind = w.teller.mapTo(_b, QPoint(w.teller.width(), 0)).x()
klopt(w.naam.text() == "IMG_0002.jpg" and w.punt.isVisible() and w.teller.text() == "2 van 4"
      and abs((_n + _eind) / 2 - _b.width() / 2) <= 1,
      f"in the middle: the file name · 2 of 4, centred ({_n}..{_eind} in {_b.width()})")
klopt(w.punt.ink == "tekst3" and w.teller.ink == "tekst3" and w.teller.weight == 400 and w.naam.ink == "tekst",
      "the counter in tekst3, the name in tekst")
_wk = _b.window_buttons
_i = w.k_info.mapTo(_b, QPoint(w.k_info.width(), 0)).x()
_wx = _wk.mapTo(_b, QPoint(0, 0)).x()
klopt(w.k_info.isVisible() and w.k_info.isCheckable() and (w.k_info.width(), w.k_info.height()) == (32, 26)
      and _wk.isVisible() and _wx - _i == 8,
      f"(i): 32x26, 8 px before the window buttons ({_i}, {_wx})")
_was = w.inst["info"]
w.k_info.click()
klopt(w.inst["info"] != _was and w.info.isVisible() == w.inst["info"] and w.k_info.isChecked() == w.inst["info"],
      "(i) shows and hides the details")
w.k_info.click()
klopt(w.inst["info"] == _was, "(i) again: back")
klopt(not [x for x in w.findChildren(QLabel) if x.objectName() in ("appnaam_klein", "naam")],
      "no old row with the app name and the file name")
# Over a photo the bar is the bar of the dark stage in every theme (canvas step 8): no light strip over the dark
# viewer in the light theme. Dark surface one step up from the stage, light title and glyphs, a dark hairline.
_kl = ft.bugos_ui.KLEUREN
_img = _b.grab().toImage()
_dpr = _b.grab().devicePixelRatio()
_lijn = _img.pixelColor(int(300 * _dpr), int(38 * _dpr))
klopt(not ft.bugos_ui.DONKER and _b.stage and _b.bar_colour() == QColor(_kl["donker"]["vlak_hover"])
      and _img.pixelColor(int(300 * _dpr), int(3 * _dpr)) == QColor(_kl["donker"]["vlak_hover"])
      and _lijn == QColor(_kl["donker"]["rand"]) and w.naam.colour() == QColor(_kl["donker"]["tekst"])
      and w.teller.colour() == QColor(_kl["donker"]["tekst3"]) and w.k_meer.colours()[1] == QColor(_kl["donker"]["tekst"]),
      f"light theme: the viewer bar is the dark stage bar ({_b.bar_colour().name()}, hairline {_lijn.name()}), "
      f"light title and glyphs")
ft.bugos_ui.zet_thema(True, app)
QTest.qWait(30)
klopt(_b.stage and _b.surface == "vlak" and _b.bar_colour() == QColor(ft.bugos_ui.K["vlak"])
      and w.naam.colour() == QColor(ft.bugos_ui.K["tekst"]),
      f"dark theme: the viewer bar on vlak, one step up from the stage ({_b.bar_colour().name()})")
ft.bugos_ui.zet_thema(False, app)
QTest.qWait(30)
klopt(_b.bar_colour() == QColor(_kl["donker"]["vlak_hover"]), "back to light: the stage bar again")
klopt(w.beeld.pix is not None and w.beeld.pas and w.k_zoom.text() == "100 %",
      f"een kleine foto: passend, niet opgeblazen ({w.k_zoom.text()})")
klopt(w.beeld.pijl_links.isVisible() and w.beeld.pijl_rechts.isVisible(), "pijlen links en rechts")
# The next photo is decoded ahead in a thread, and the arrow key uses that (unless the file changed since).
_vooruit = read_ahead(MAP / "IMG_0010.jpg")
klopt(_vooruit is not None and not _vooruit.isNull(), "the next photo is decoded ahead while you look at this one")
QTest.keyClick(w, Qt.Key.Key_Right)
klopt(w.pad.name == "IMG_0010.jpg" and w.strook.currentRow() == 2, "pijl rechts: de volgende (ook in de strook)")
klopt((_vooruit is not None and w.beeld_img is _vooruit),
      "the arrow key shows the photo decoded ahead (no decoding at that moment)")
QTest.keyClick(w, Qt.Key.Key_End)
klopt(w.pad.name == "schets.png" and not w.beeld.pijl_rechts.isVisible(), "End: de laatste, en geen pijl meer naar rechts")
QTest.keyClick(w, Qt.Key.Key_Right)
klopt(w.pad.name == "schets.png", "aan het eind: blijft staan (niet rond)")
QTest.keyClick(w, Qt.Key.Key_Home)
klopt(w.pad.name == "IMG_0001.jpg" and not w.beeld.pijl_links.isVisible(), "Home: de eerste")
w.strook.setCurrentRow(1)
klopt(w.pad.name == "IMG_0002.jpg", "klik in de strook: die foto")
for _ in range(60):   # (the thumbnails are decoded in a thread of their own)
    QTest.qWait(50)
    if all(w.strook.item(i).data(Qt.ItemDataRole.UserRole) == "klaar" for i in range(w.strook.count())):
        break
klopt(all(w.strook.item(i).data(Qt.ItemDataRole.UserRole) == "klaar" for i in range(w.strook.count())),
      "de plaatjes in de strook zijn geladen")

# Zoomen.
w.wissel_passend()
w.zoom_stap(True)
klopt(not w.beeld.pas and w.k_zoom.text() == "125 %", f"inzoomen: 125 % ({w.k_zoom.text()})")
QTest.keyClick(w, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
klopt(w.beeld.pas, "Ctrl+0: weer passend")
w.beeld.zet_zoom(16.0, QPointF(10, 10))
voor = QPointF(w.beeld.midden)
QTest.mousePress(w.beeld, Qt.MouseButton.LeftButton, pos=w.beeld.rect().center())
QTest.mouseMove(w.beeld, w.beeld.rect().center() - QPoint(80, 40))
QTest.mouseRelease(w.beeld, Qt.MouseButton.LeftButton, pos=w.beeld.rect().center())
klopt(w.beeld.midden.x() > voor.x() and w.beeld.midden.y() > voor.y(), "ingezoomd: slepen kijkt rond")
w.beeld.zet_zoom(0.001)
klopt(abs(w.beeld.zoom() - fo.ZOOM_MIN) < 1e-9, "uitzoomen: niet kleiner dan het minimum")
w.beeld.passend_maken()

# Draaien: een JPEG zonder kwaliteitsverlies.
oud = (MAP / "IMG_0002.jpg").read_bytes()
QTest.keyClick(w, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
klopt(w.beeld.pix.width() == 140 and w._draai_klok.isActive(), "Ctrl+R: meteen gedraaid op het scherm")
QTest.keyClick(w, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(w, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
w._draai_klok.stop()
klopt(w.bewaar_draai(), "bewaren lukt")
nu = (MAP / "IMG_0002.jpg").read_bytes()
klopt(fo.lees_exif(nu).orientatie == 6 and nu[nu.index(b"\xff\xda"):] == oud[oud.index(b"\xff\xda"):]
      and zoals_getoond(nu).width() == 140, "drie klikjes (rechts, rechts, links) = één kwartslag rechtsom; het beeld "
      "zelf is precies hetzelfde (alleen het EXIF-getal)")
w.toon(MAP / "IMG_0002.jpg")
klopt(w.beeld.pix.width() == 140, "opnieuw geopend: staat hij nog steeds goed")
# Een PNG: echt gedraaid opgeslagen (zonder verlies).
w.toon(MAP / "schets.png")
w.draai(1)
w.toon(MAP / "IMG_0001.jpg")   # naar een andere foto: wat nog bewaard moest worden, wordt eerst bewaard
p = QImage(str(MAP / "schets.png"))
klopt(p.width() == 50 and p.height() == 80 and p.pixelColor(49, 0) == QColor("#ff0000"),
      "een PNG: echt gedraaid opgeslagen (de rode punt is mee rechtsom gedraaid)")
LONG.mkdir()
_lang = LONG / ("n" * 251 + ".png")
shutil.copy(MAP / "schets.png", _lang)
w.open_pad(str(_lang))
w.draai(1)
w._draai_klok.stop()
_gelukt = w.bewaar_draai()
p = QImage(str(_lang))
klopt(_gelukt and (p.width(), p.height()) == (80, 50) and len(list(LONG.iterdir())) == 1,
      f"B391: a PNG with a name of 255 bytes can be rotated too ({w.banner.tekst.text()!r}, {p.width()} x {p.height()})")
w.open_pad(str(MAP / "IMG_0001.jpg"))
# Mag je niet veranderen (alleen als we geen root zijn).
if os.geteuid() != 0:
    os.chmod(MAP / "IMG_0001.jpg", 0o444)
    os.chmod(MAP, 0o555)
    w.draai(1)
    w._draai_klok.stop()
    klopt(not w.bewaar_draai() and "alleen op het scherm" in w.banner.tekst.text() and w.banner_rand.isVisible(),
          "geen rechten: gedraaid op het scherm, met uitleg")
    os.chmod(MAP, 0o755)
    os.chmod(MAP / "IMG_0001.jpg", 0o644)
    w.toon(MAP / "IMG_0001.jpg")

# Gegevens.
(MAP / "IMG_0010.jpg").write_bytes(camera)
w._herlaad()
w.toon(MAP / "IMG_0010.jpg")
QTest.keyClick(w, Qt.Key.Key_I)
_v = {k: v[1].text() for k, v in w.info_velden.items()}
klopt(w.info.isVisible() and _v["camera"] == "Canon EOS 80D" and "2024" in _v["datum"] and "juli" in _v["datum"]
      and _v["maat"] == "60 × 40" and _v["map"] == "~/Afbeeldingen/vakantie",
      f"i: de gegevens (camera, datum, afmetingen, map) ({_v})")
klopt(ft.lees_instellingen()["info"] is True, "de gegevens open: onthouden")
# B722: a low window, a long name and all the facts.
_was, _long = w.size(), MAP / f"IMG_{'long_name_without_spaces_' * 3}.jpg"
_long.write_bytes(camera)
w._herlaad()
w.toon(_long)
for _height, _bar in ((700, False), (480, False), (w.minimumHeight(), False), (w.minimumHeight(), True)):
    w.melding("Gedraaid, maar alleen op het scherm: deze foto mag je niet veranderen." if _bar else "")   # takes room too
    w.resize(900, _height)
    for _ in range(5):
        QTest.qWait(10)
    _words = [x for pair in w.info_velden.values() for x in pair if x.isVisibleTo(w.info)]
    _buttons = [b for b in w.info.findChildren(QPushButton) if b.isVisible()]
    _boxes = sorted((b.mapTo(w.info, QPoint(0, 0)).y(), b.height()) for b in _buttons)
    klopt(w.height() == _height and all(x.height() >= x.heightForWidth(x.width()) and x.sizeHint().width() <= x.width() for x in _words)
          and len(_boxes) == 2 and _boxes[0][0] + _boxes[0][1] < _boxes[1][0] and _boxes[1][0] + _boxes[1][1] < w.info.height(),
          f"B722: Details in a window of {_height} px{' with a message' if _bar else ''}: every line is there completely, "
          f"and the buttons are apart ({w.height()}, {[(x.height(), x.heightForWidth(x.width())) for x in _words]}, {_boxes})")
w.melding("")
_long.unlink()
w._herlaad()
w.toon(MAP / "IMG_0010.jpg")
w.resize(_was)
QTest.keyClick(w, Qt.Key.Key_I)
klopt(not w.info.isVisible(), "nog eens i: weg")

# Kopiëren.
w.kopieer()
_k = QApplication.clipboard().mimeData()
klopt(_k.hasImage() and _k.urls() and _k.urls()[0].toLocalFile() == str(MAP / "IMG_0010.jpg"),
      "Ctrl+C: de foto (en het bestand) op het klembord")

# De map verandert.
(MAP / "IMG_0005.jpg").write_bytes(jpeg())
w.herlees_map()
klopt(w.strook.count() == 5 and w.teller.text() == "4 van 5" and w.pad.name == "IMG_0010.jpg",
      f"een foto erbij in de map: de lijst wordt bijgewerkt, je blijft bij je foto ({w.teller.text()})")
(MAP / "IMG_0010.jpg").rename(MAP / "weg.bak")
w.herlees_map()
klopt(w.pad.name == "schets.png" and w.strook.count() == 4, "de foto die je bekeek is weg (door een ander): de volgende")
(MAP / "weg.bak").rename(MAP / "IMG_0010.jpg")
w.herlees_map()

# Weggooien.
w.toon(MAP / "IMG_0005.jpg")
vragen.clear()
QTest.keyClick(w, Qt.Key.Key_Delete)
klopt(vragen == ["Naar de prullenbak?"] and (PRULLENBAK / "IMG_0005.jpg").exists() and w.pad.name == "IMG_0010.jpg"
      and w.strook.count() == 4, "Delete: eerst de vraag, dan naar de prullenbak, en de volgende foto")
w.ga_naar(len(w.lijst) - 1)
antwoord[0] = False
QTest.keyClick(w, Qt.Key.Key_Delete)
klopt((MAP / "schets.png").exists() and w.pad.name == "schets.png", "Annuleren: er gebeurt niets")
antwoord[0] = True
QTest.keyClick(w, Qt.Key.Key_Delete)
klopt(w.pad.name == "IMG_0010.jpg" and (PRULLENBAK / "schets.png").exists(), "de laatste weg: de vorige")
prullenbak_werkt[0] = False
vragen.clear()
QTest.keyClick(w, Qt.Key.Key_Delete)
klopt(vragen == ["Naar de prullenbak?", "Definitief verwijderen?"] and not (MAP / "IMG_0010.jpg").exists(),
      "geen prullenbak (een stick): eerst vragen, dan definitief")

# Een kapotte foto.
(MAP / "kapot.jpg").write_bytes(b"\xff\xd8\xff\xe0 dit is geen foto")
w.open_pad(str(MAP / "kapot.jpg"))
klopt(w.beeld.pix is None and "kan niet geopend worden" in w.beeld.melding and not w.k_rechts.isEnabled(),
      "een kapotte foto: een uitleg, niet draaien")

# Een tweede keer starten, en een map openen.
w.tweede_start([str(MAP / "IMG_0001.jpg")])
klopt(w.pad.name == "IMG_0001.jpg", "tweede start: dezelfde vensters, de nieuwe foto")
w.open_pad(str(MAP))
klopt(w.pad.name == "IMG_0001.jpg", "een map openen: de eerste foto")
leeg = THUIS / "leeg"
leeg.mkdir()
w.open_pad(str(leeg))
klopt(w.pad.name == "IMG_0001.jpg" and "geen foto's" in w.banner.tekst.text(), "een lege map: een melding, de foto blijft")

# Volledig scherm.
w.wissel_vol_scherm()
QTest.qWait(50)
klopt(w.isFullScreen() and not w.boven.isVisible() and not w.strook.isVisible() and w.beeld.donker,
      "F11: volledig scherm, zwart, zonder balken")
QTest.keyClick(w, Qt.Key.Key_Escape)
QTest.qWait(50)
klopt(not w.isFullScreen() and w.boven.isVisible() and not w.beeld.donker, "Esc: terug")

# Als achtergrond.
gezet: list[str] = []
sys.modules["bugos_config"] = types.SimpleNamespace(zet_achtergrond=lambda p: gezet.append(p) or True)
w.als_achtergrond()
for _ in range(50):
    QTest.qWait(20)
    if "achtergrond" in w.banner.tekst.text():
        break
klopt(gezet == [str(MAP / "IMG_0001.jpg")] and w.banner.tekst.text() == "Dit is nu je achtergrond.",
      "Als achtergrond instellen (op de achtergrond, met een melding)")

# Cropping (pure logic first).
klopt(fo.crop_for_ratio(4000, 3000, 1.0) == (500.0, 0.0, 3000.0, 3000) and fo.crop_for_ratio(400, 300, None) == (0, 0, 400, 300),
      "crop: the largest square, centred; free = the whole photo")
klopt(fo.crop_ratio("4:3", 300, 400, portrait=True) == 0.75 and fo.crop_ratio("origineel", 400, 300) == 4 / 3
      and fo.crop_ratio("vrij", 400, 300) is None, "crop: 4:3 stands up for a photo that stands up; original = its own")
_r = fo.drag_crop((10, 10, 100, 100), "br", 500, 500, (200, 150))
klopt(_r == (10, 10, 190, 140), f"crop: dragging a corner stops at the edge of the photo ({_r})")
_r = fo.drag_crop((50, 50, 100, 100), "move", -500, 20, (400, 300))
klopt(_r == (0.0, 70, 100, 100), f"crop: moving stays inside the photo ({_r})")
_r = fo.drag_crop((0, 0, 160, 90), "br", 200, 0, (400, 300), 16 / 9)
klopt(abs(_r[2] / _r[3] - 16 / 9) < 1e-9 and _r[0] == 0 and _r[1] == 0 and _r[2] <= 400 and _r[3] <= 300,
      f"crop: with a shape the corner keeps it, and the opposite corner stays ({_r})")
_r = fo.drag_crop((100, 100, 50, 50), "tl", 60, 60, (400, 300))
klopt(_r[2] >= fo.CROP_MINIMUM and _r[3] >= fo.CROP_MINIMUM, f"crop: never smaller than the minimum ({_r})")
klopt(fo.crop_pixels((-3.4, 2.6, 900, 10.2), (100, 50)) == (0, 3, 100, 10), "crop: in whole pixels inside the photo")
_n = fo.cropped_name(MAP / "IMG_0001.jpg")
klopt(_n.name == "IMG_0001 (bijgesneden).jpg", f"crop: the name of the copy ({_n.name})")
_n.write_bytes(b"x")
klopt(fo.cropped_name(MAP / "IMG_0001.jpg").name == "IMG_0001 (bijgesneden 2).jpg"
      and fo.cropped_name(_n).name == "IMG_0001 (bijgesneden 2).jpg", "crop: a second copy gets number 2")
_n.unlink()
_copies = []
for _i in range(3):
    with contextlib.suppress(OSError):
        _copies.append(fo.cropped_name(_lang))
        _copies[-1].write_bytes(b"x")
klopt([(len(p.name), p.name[p.name.index(" "):]) for p in _copies if p.exists()]
      == [(255, " (bijgesneden).png"), (255, " (bijgesneden 2).png"), (255, " (bijgesneden 3).png")],
      f"B391: crop: a photo with a name of 255 bytes gets copies too ({[p.name[-24:] for p in _copies]})")
shutil.rmtree(LONG)
_d = fo.camera_details(camera)
_nieuw = fo.with_camera_details(jpeg(), _d)
_e = fo.lees_exif(_nieuw)
klopt(_e.camera == "Canon EOS 80D" and _e.datum.startswith("2024") and _e.orientatie == 1
      and not zoals_getoond(_nieuw).isNull(), f"crop: the copy keeps date and camera, upright ({_e.camera}, {_e.datum})")
klopt(fo.with_camera_details(jpeg(), {}) == jpeg() and fo.with_camera_details(b"no jpeg", _d) == b"no jpeg",
      "crop: nothing to keep, or no JPEG: unchanged")

# Cropping in the window.
KNIP = THUIS / "knippen"
KNIP.mkdir()
(KNIP / "a.jpg").write_bytes(fo.with_camera_details(jpeg(120, 80), _d))
(KNIP / "b.jpg").write_bytes(jpeg(90, 60))
_png2 = QImage(100, 60, QImage.Format.Format_RGB32)
_png2.fill(QColor("#00ff00"))
_png2.save(str(KNIP / "c.png"))
w.zet("strook", True)
w.open_pad(str(KNIP / "a.jpg"))
QTest.qWait(30)
QTest.keyClick(w, Qt.Key.Key_C)
QTest.qWait(30)
klopt(w.beeld.crop == (0.0, 0.0, 120.0, 80.0) and w.cropbar.isVisible() and w.boven.isVisible()
      and not w.k_info.isVisible() and not w.strook.isVisible() and w.crop_size.text() == "120 × 80",
      "C: cropping starts with the whole photo, its own bar under the title bar (without (i)), no strip")
QTest.keyClick(w, Qt.Key.Key_Right)
klopt(w.pad.name == "a.jpg", "cropping: the arrow keys do not go to another photo")
w.choose_crop_shape("vierkant")
klopt(w.beeld.crop == (20.0, 0.0, 80.0, 80.0) and w.crop_size.text() == "80 × 80", "Square: the largest square")
# Drag the bottom-right corner with the mouse, inward.
_hoek = w.beeld.crop_on_screen().bottomRight().toPoint()
klopt(w.beeld.crop_handle_at(QPointF(_hoek)) == "br" and w.beeld.crop_handle_at(w.beeld.crop_on_screen().center()) == "move",
      "the corner and the inside are found under the mouse")
QTest.mousePress(w.beeld, Qt.MouseButton.LeftButton, pos=_hoek)
QTest.mouseMove(w.beeld, _hoek - QPoint(60, 0))
QTest.mouseRelease(w.beeld, Qt.MouseButton.LeftButton, pos=_hoek - QPoint(60, 0))
_c = w.beeld.crop
klopt(_c[0] == 20.0 and _c[1] == 0.0 and abs(_c[2] - _c[3]) < 1e-6 and _c[2] < 80,
      f"dragging the corner: smaller, still square, the other corner stays ({_c})")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(w.beeld.crop is None and w.boven.isVisible() and not w.cropbar.isVisible() and w.pad.name == "a.jpg",
      "Esc: cropping stops, nothing saved")
klopt(sorted(p.name for p in KNIP.iterdir()) == ["a.jpg", "b.jpg", "c.png"], "Esc: no file written")
w.start_crop()
klopt(not w.save_crop(False) and "hele foto" in w.banner.tekst.text(), "save without cutting anything: a hint")
w.beeld.set_crop((0.0, 0.0, 40.0, 40.0))   # the red corner
QTest.keyClick(w, Qt.Key.Key_Return)
_kopie = KNIP / "a (bijgesneden).jpg"
_ki = QImage(str(_kopie))
klopt(_kopie.exists() and _ki.width() == 40 and _ki.height() == 40 and _ki.pixelColor(5, 5).red() > 200
      and w.pad == _kopie and "a (bijgesneden).jpg" in w.banner.tekst.text(),
      "Enter: saved as a copy next to it, the copy is shown")
_e = fo.lees_exif(_kopie.read_bytes())
klopt(_e.camera == "Canon EOS 80D" and _e.datum.startswith("2024") and (KNIP / "a.jpg").read_bytes() != _kopie.read_bytes(),
      "the copy keeps date and camera; the original is still there")
klopt(w.strook.count() == 4, "the copy is in the strip")
# Replace the original (a PNG, after a question).
w.open_pad(str(KNIP / "c.png"))
w.start_crop()
w.beeld.set_crop((0.0, 0.0, 50.0, 30.0))
vragen.clear()
antwoord[0] = False
klopt(not w.save_crop(True) and vragen == ["Origineel vervangen?"] and QImage(str(KNIP / "c.png")).width() == 100,
      "Replace original: asks first; No = nothing changes")
antwoord[0] = True
klopt(w.save_crop(True) and QImage(str(KNIP / "c.png")).width() == 50 and QImage(str(KNIP / "c.png")).height() == 30
      and w.beeld.crop is None, "Replace original: Yes = the photo itself is cropped")
# B477: a photo that you open through a shortcut (a symbolic link). Rotating a PNG put the turned picture in the place of the shortcut,
# and the photo stayed as it was. Rotate and crop change the photo itself, in the format that the photo has, and the shortcut stays one.
REAL, LINKS = THUIS / "originals", THUIS / "shortcuts"
REAL.mkdir()
LINKS.mkdir()
_formats = {".jpg": b"\xff\xd8", ".png": b"\x89PNG", ".bmp": b"BM"}
_not_so = {}
for _what, _own, _short in (("rotate", "a.jpg", "a.jpg"), ("rotate", "b.png", "b.png"), ("rotate", "c.bmp", "c.bmp"),
                            ("rotate", "d.jpg", "d.png"), ("rotate", "e.png", "e.jpg"), ("crop", "f.jpg", "f.jpg"),
                            ("crop", "g.png", "g.png"), ("crop", "h.jpg", "h.png"), ("crop", "i.png", "i.jpg")):
    _img = QImage(60, 40, QImage.Format.Format_RGB32)
    _img.fill(QColor("#ff0000"))
    _img.save(str(REAL / _own))
    (LINKS / _short).symlink_to(REAL / _own)
    w.open_pad(str(LINKS / _short))
    if _what == "rotate":
        w.draai(1)
        w._draai_klok.stop()
        _done = w.bewaar_draai()
    else:
        w.start_crop()
        w.beeld.set_crop((0.0, 0.0, 30.0, 20.0))
        _done = w.save_crop(True)
    _data = (REAL / _own).read_bytes()
    _size = zoals_getoond(_data).size().toTuple()
    if not (_done and (LINKS / _short).is_symlink() and _size == ((40, 60) if _what == "rotate" else (30, 20))
            and _data.startswith(_formats[Path(_own).suffix])):
        _not_so[f"{_what} {_short} -> {_own}"] = (_done, (LINKS / _short).is_symlink(), _size, _data[:4])
klopt(not _not_so and sorted(p.name for p in LINKS.iterdir() if not p.is_symlink()) == [] and len(list(REAL.iterdir())) == 9,
      f"B477: a photo opened through a shortcut is changed itself, and the shortcut stays ({_not_so})")
w.open_pad(str(LINKS / "b.png"))
w.start_crop()
w.beeld.set_crop((0.0, 0.0, 10.0, 10.0))
klopt(w.save_crop(False) and w.pad == LINKS / "b (bijgesneden).png" and not w.pad.is_symlink()
      and QImage(str(REAL / "b.png")).size().toTuple() == (40, 60),
      f"B477: a cropped copy comes next to the shortcut, and the photo stays as it was ({w.pad})")

# B499: a file with more than one picture in it: a scan of three pages (TIFF), a PNG that moves. Photos shows the first one, and rotating
# or "Replace original" wrote only that one back: the other pages were gone, without a question or a message.
def tiff_pages(colours: list, wide: int = 60, high: int = 40) -> bytes:
    """A TIFF with a page in each of these colours, as a scanner makes it (Qt can only write one page)."""
    out, link = bytearray(b"II*\x00" + bytes(4)), 4        # link: where the place of the next page has to go
    for colour in colours:
        dots, strip = bytes(colour) * (wide * high), len(out)
        out += dots + struct.pack("<3H", 8, 8, 8)
        bits = strip + len(dots)
        out[link:link + 4] = struct.pack("<I", len(out))
        tags = [(256, 3, 1, wide), (257, 3, 1, high), (258, 3, 3, bits), (259, 3, 1, 1), (262, 3, 1, 2), (273, 4, 1, strip),
                (277, 3, 1, 3), (278, 3, 1, high), (279, 4, 1, len(dots))]
        out += struct.pack("<H", len(tags)) + b"".join(struct.pack("<HHII", *x) for x in tags)
        link = len(out)
        out += bytes(4)
    return bytes(out)


def moving_png() -> bytes:
    """A PNG with two frames: red, then blue."""
    def part(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    def frame(n: int) -> bytes:
        return part(b"fcTL", struct.pack(">5I2H2B", n, 60, 40, 0, 0, 1, 2, 0, 0))

    red, blue = (zlib.compress((b"\x00" + bytes(c) * 60) * 40) for c in ((255, 0, 0), (0, 0, 255)))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">2I5B", 60, 40, 8, 2, 0, 0, 0))
            + part(b"iCCP", b"none\x00\x00" + zlib.compress(os.urandom(90000)))      # (a long part before it says that it moves)
            + part(b"acTL", struct.pack(">2I", 2, 0)) + frame(0) + part(b"IDAT", red)
            + frame(1) + part(b"fdAT", struct.pack(">I", 2) + blue) + part(b"IEND", b""))


SCANS = THUIS / "scans"
SCANS.mkdir()
for _name, _data in (("contract.tif", tiff_pages([(255, 0, 0), (0, 255, 0), (0, 0, 255)])), ("moving.png", moving_png())):
    _file = SCANS / _name
    _file.write_bytes(_data)
    w.open_pad(str(_file))
    w.draai(1)
    w._draai_klok.stop()
    _gelukt = w.bewaar_draai()
    klopt(_file.read_bytes() == _data and not _gelukt and w.beeld.pix.size().toTuple() == (40, 60)
          and "alleen op het scherm" in w.banner.tekst.text(),
          f"B499: {_name}: rotated on the screen only, and it says so; the file keeps all its pictures ({w.banner.tekst.text()!r})")
    w.open_pad(str(_file))
    vragen.clear()
    w.start_crop()
    klopt(w.k_crop_copy.isVisible() and not w.k_crop_replace.isVisible(), f"B499: {_name}: a crop can only be saved as a copy")
    w.beeld.set_crop((0.0, 0.0, 20.0, 10.0))
    _gelukt = w.save_crop(True)
    klopt(_file.read_bytes() == _data and not _gelukt and not vragen, f"B499: {_name}: a crop never replaces it ({vragen})")
    w.beeld.set_crop((0.0, 0.0, 20.0, 10.0))
    klopt(w.save_crop(False) and w.pad != _file and QImage(str(w.pad)).size().toTuple() == (20, 10) and _file.read_bytes() == _data,
          f"B499: {_name}: the crop is saved as a copy ({w.pad.name})")
w.open_pad(str(KNIP / "b.jpg"))
w.start_crop()
klopt(w.k_crop_replace.isVisible(), "B499: a photo of one picture can be replaced by its crop, as before")
w.cancel_crop()
(SCANS / "page.tif").write_bytes(tiff_pages([(255, 0, 0)], 300, 200))
_needs = (SCANS / "page.tif").stat().st_size
w.open_pad(str(SCANS / "page.tif"))
w.draai(1)
w._draai_klok.stop()
klopt(w.bewaar_draai() and zoals_getoond((SCANS / "page.tif").read_bytes()).size().toTuple() == (200, 300)
      and (SCANS / "page.tif").stat().st_size < _needs + 200,
      f"B499: a scan of one page is rotated, and does not get larger ({_needs} -> {(SCANS / 'page.tif').stat().st_size} bytes)")
w.start_crop()
w.beeld.set_crop((0.0, 0.0, 200.0, 290.0))
klopt(w.k_crop_replace.isVisible() and w.save_crop(True) and QImage(str(SCANS / "page.tif")).size().toTuple() == (200, 290)
      and (SCANS / "page.tif").stat().st_size < 20000,
      f"B499: a cropped scan is compressed ({(SCANS / 'page.tif').stat().st_size} bytes)")

# B500: another program changes the photo that is open. Photos only followed the folder, which does not change when a program writes in the
# file itself: it kept showing the old picture, and "Replace original" wrote that old picture back over the new one.
EDITED = THUIS / "edited"
EDITED.mkdir()
_edited = EDITED / "holiday.png"


def paint(colour: str) -> bytes:
    """This photo, in one colour, as another program would save it."""
    beside = TMP / "painted.png"
    img = QImage(60, 40, QImage.Format.Format_RGB32)
    img.fill(QColor(colour))
    img.save(str(beside))
    return beside.read_bytes()


def shown() -> str:
    return w.beeld.pix.toImage().pixelColor(30, 20).name() if w.beeld.pix is not None else "nothing"


def shows(colour: str) -> bool:
    """Wait for this colour on the screen, three seconds at most."""
    for _ in range(60):
        if shown() == colour:
            return True
        QTest.qWait(50)
    return False


_edited.write_bytes(paint("#ff0000"))
w.open_pad(str(_edited))
QTest.qWait(400)
_edited.write_bytes(paint("#0000ff"))
klopt(shows("#0000ff"), f"B500: another program writes in the open photo: Photos shows it ({shown()})")
_beside = EDITED / ".new.png"
_beside.write_bytes(paint("#00ff00"))
os.replace(_beside, _edited)
klopt(shows("#00ff00"), f"B500: another program puts a new file in its place: Photos shows it ({shown()})")
_edited.write_bytes(paint("#ff00ff"))
klopt(shows("#ff00ff"), f"B500: and it still follows the photo after that ({shown()})")
w.start_crop()
w.beeld.set_crop((0.0, 0.0, 30.0, 40.0))
_edited.write_bytes(paint("#0000ff"))
klopt(shows("#0000ff") and w.beeld.crop is None and "ander programma" in w.banner.tekst.text(),
      f"B500: also while you crop, and it says why the crop is gone ({w.banner.tekst.text()!r})")


def _while_asking(_o, title, *_r, **_k) -> bool:
    vragen.append(title)
    _edited.write_bytes(paint("#ff0000"))
    QTest.qWait(700)      # (long enough for Photos to load it, while the question is open)
    return True


_asks, ft.vraag_ja = ft.vraag_ja, _while_asking
w.start_crop()
w.beeld.set_crop((0.0, 0.0, 30.0, 40.0))
vragen.clear()
_gelukt = w.save_crop(True)
ft.vraag_ja = _asks
klopt(vragen == ["Origineel vervangen?"] and not _gelukt and _edited.read_bytes() == paint("#ff0000") and shows("#ff0000")
      and "ander programma" in w.banner.tekst.text(),
      f"B500: changed while the question is open: 'Replace original' does not write the old picture over it ({w.banner.tekst.text()!r})")
_edited = EDITED / "turned.jpg"
_edited.write_bytes(jpeg())
w.open_pad(str(_edited))
_loaded, _toon = [], w.toon
w.toon = lambda pad: (_loaded.append(pad), _toon(pad))
w.draai(1)
QTest.qWait(1500)
klopt(not _loaded and w.te_draaien == 0 and hoeken(zoals_getoond(_edited.read_bytes()))[:2] == (40, 60),
      f"B500: a rotation of Photos itself is no reason to load the photo again ({len(_loaded)} times)")
del w.toon

# B514: rotating on a full disk. Qt says that a picture was written although its bytes did not fit (a TIFF always, a PNG or BMP when only the
# last block does not fit), and that broken file came in the place of the photo, without a message.
FULL = THUIS / "full disk"
FULL.mkdir()
_grain = QImage(random.Random(1).randbytes(300 * 200 * 4), 300, 200, QImage.Format.Format_RGB32).copy()   # (does not get smaller)
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
_limits = resource.getrlimit(resource.RLIMIT_FSIZE)
_not_so = {}
for _name in ("scan.tif", "drawing.png", "old.bmp"):
    _file = FULL / _name
    _grain.save(str(_file))
    _data, _needs = _file.read_bytes(), 0
    for _short in (0, 10, 60000):           # so many bytes do not fit (0: they all do)
        w.open_pad(str(_file))
        w.melding("-", "info")
        w.draai(1)
        w._draai_klok.stop()
        if _short:
            resource.setrlimit(resource.RLIMIT_FSIZE, (_needs - _short, _limits[1]))      # (a write past this fails, as on a full disk)
        _gelukt = w.bewaar_draai()
        resource.setrlimit(resource.RLIMIT_FSIZE, _limits)
        if not _short:
            _needs = _file.stat().st_size
            klopt(_gelukt and zoals_getoond(_file.read_bytes()).size().toTuple() == (200, 300),
                  f"B514: {_name}: with room enough it is rotated")
        elif _gelukt or _file.read_bytes() != _data or "opslaan lukte niet" not in w.banner.tekst.text():
            _not_so[f"{_name}: {_short} of {_needs} bytes do not fit"] = (_gelukt, _file.stat().st_size, w.banner.tekst.text())
        _file.write_bytes(_data)
klopt(not _not_so and len(list(FULL.iterdir())) == 3,
      f"B514: rotating on a full disk leaves the photo as it was, and says that it was not saved ({_not_so})")

# B527: a copy of a crop on a full disk: there is no broken picture left.
w.open_pad(str(FULL / "drawing.png"))
w.start_crop()
w.beeld.set_crop((0.0, 0.0, 250.0, 190.0))
resource.setrlimit(resource.RLIMIT_FSIZE, (20000, _limits[1]))
_gelukt = w.save_crop(False)
resource.setrlimit(resource.RLIMIT_FSIZE, _limits)
klopt(not _gelukt and len(list(FULL.iterdir())) == 3 and "Opslaan lukte niet" in w.banner.tekst.text() and w.beeld.crop is not None,
      f"B527: 'Save as copy' on a full disk leaves nothing behind, and you can try again ({[p.name for p in FULL.iterdir()]}, "
      f"{w.banner.tekst.text()!r})")
klopt(w.save_crop(False) and w.pad.name == "drawing (bijgesneden).png" and QImage(str(w.pad)).size() == QSize(250, 190),
      "B527: with room again the copy is saved")

# B501: what the camera or the scanner wrote stays when Photos has to save the picture anew, or only sets the number.
DETAILS = THUIS / "details"
DETAILS.mkdir()


def scan_page(date: bytes) -> bytes:
    """A TIFF of one page that says when it was scanned (tag 306, behind the picture)."""
    data = tiff_pages([(255, 0, 0)])
    at = struct.unpack("<I", data[4:8])[0]
    n = struct.unpack("<H", data[at:at + 2])[0]
    entries = data[at + 2:at + 2 + 12 * n] + struct.pack("<HHII", 306, 2, len(date), at + 2 + 12 * (n + 1) + 4)
    return data[:at] + struct.pack("<H", n + 1) + entries + bytes(4) + date


def webp_with(exif: bytes) -> bytes:
    """A WebP with this EXIF, as cwebp makes it from a photo."""
    beside = TMP / "made.webp"
    zoals_getoond(kaal).save(str(beside), "WEBP", 90)
    part = beside.read_bytes()[12:]
    parts = b"VP8X" + struct.pack("<I", 10) + bytes([8, 0, 0, 0, 59, 0, 0, 39, 0, 0]) + part + b"EXIF" + struct.pack("<I", len(exif)) + exif
    parts += b"\0" * (len(parts) % 2)
    return b"RIFF" + struct.pack("<I", 4 + len(parts)) + b"WEBP" + parts


def turn(name: str, data: bytes, times: int = 1) -> bytes:
    """What Photos makes of this file when you rotate it."""
    (DETAILS / name).write_bytes(data)
    w.open_pad(str(DETAILS / name))
    for _ in range(times):
        w.draai(1)
        w._draai_klok.stop()
        klopt(w.bewaar_draai(), f"B501: {name}: rotated and saved")
    return (DETAILS / name).read_bytes()


_new = turn("full.jpg", _full)
_e = fo.lees_exif(_new)
klopt((_e.camera, _e.datum) == ("Canon", "2024:07:21 14:03:09") and hoeken(zoals_getoond(_new)) == verwacht(6),
      f"B501: a JPEG that has to be saved anew keeps its date and camera ({_e.camera!r}, {_e.datum!r})")
_page = scan_page(b"2004:07:15 14:30:00\0")
_new = turn("scan.tif", _page, 2)
klopt(_new[8:8 + 60 * 40 * 3] == _page[8:8 + 60 * 40 * 3] and b"2004:07:15 14:30:00" in _new
      and struct.unpack("<H", _new[struct.unpack("<I", _new[4:8])[0]:][:2]) == (11,) and zoals_getoond(_new).size().toTuple() == (60, 40),
      "B501: a scan (TIFF) is turned with the same number: the picture and what the scanner wrote stay as they are")
klopt(zoals_getoond(turn("scan.tif", _page)).size().toTuple() == (40, 60), "B501: a scan (TIFF) is shown turned")
_tiff = exif_blok("<", [(0x010F, 2, "Canon"), (0x0112, 3, 6)], [(0x9003, 2, "2024:07:21 14:03:09")])[10:]
_new = turn("photo.webp", webp_with(_tiff))
_e = fo.lees_exif(_new[_new.find(b"EXIF") + 8:])
klopt(zoals_getoond(_new).size().toTuple() == (40, 60) and _new.count(b"EXIF") == 1 and (_e.camera, _e.datum, _e.orientatie)
      == ("Canon", "2024:07:21 14:03:09", 1) and struct.unpack("<I", _new[4:8])[0] == len(_new) - 8,
      f"B501: a WebP keeps its EXIF, and it is upright now ({_e.camera!r}, {_e.datum!r}, {_e.orientatie})")

# B502: a photo with wide colours (Display P3, as newer phones make them): a red of 200, 60, 60 in there is 217, 42, 52 on the screen.
WIDE = TMP / "breed"
WIDE.mkdir()
P3 = QColorSpace(QColorSpace.NamedColorSpace.DisplayP3)


def wide_photo(name: str) -> Path:
    img = QImage(300, 200, QImage.Format.Format_RGB32)
    img.fill(QColor(200, 60, 60))
    img.setColorSpace(P3)
    img.save(str(WIDE / name), None, 100)
    return WIDE / name


def rich(img: QImage) -> bool:
    """Is the middle of this picture the red that it should be on an ordinary screen?"""
    if img.isNull():
        return False
    c = img.pixelColor(img.width() // 2, img.height() // 2)
    return max(abs(c.red() - 217), abs(c.green() - 42), abs(c.blue() - 52)) < 8


for _n in ("a.jpg", "b.jpg", "c.png"):
    wide_photo(_n)
w.open_pad(str(WIDE / "a.jpg"))
klopt(rich(w.beeld.pix.toImage()) and rich(w.beeld.grab().toImage()), "B502: wide colours are right on the screen")
klopt(bool(read_ahead(WIDE / "b.jpg")), "B502: (the next photo is decoded ahead)")
w.stap(1)
klopt(w.pad == WIDE / "b.jpg" and rich(w.beeld.pix.toImage()), "B502: and for the next photo, which was decoded ahead")
klopt(rich(ft.duim_beeld(WIDE / "a.jpg")) and rich(ft.duim_beeld(WIDE / "c.png")), "B502: and in the strip")
w.toggle_compare()
klopt(w.pad2 is not None and rich(w.beeld2.pix.toImage()), "B502: and next to each other")
w.toggle_compare()
w.kopieer()
klopt(rich(QApplication.clipboard().image()), "B502: and when you copy the photo")
QApplication.clipboard().clear()    # (Qt's stand-in for the clipboard, without a screen, crashes at the end when this is still on it)
w.open_pad(str(WIDE / "c.png"))
w.draai(1)
w._draai_klok.stop()
w.bewaar_draai()
_turned = QImage(str(WIDE / "c.png"))
w.start_crop()
w.beeld.set_crop((10.0, 10.0, 100.0, 80.0))
w.save_crop(False)
_cut = QImage(str(w.pad))
klopt(_turned.size() == QSize(200, 300) and _cut.size() == QSize(100, 80) and _turned.colorSpace() == P3 and _cut.colorSpace() == P3
      and _turned.pixelColor(50, 50).red() == _cut.pixelColor(50, 50).red() == 200,
      f"B502: what you save keeps the wide colours ({_turned.size()}, {_turned.colorSpace().description()}; {_cut.size()}, "
      f"{_cut.colorSpace().description()})")

# B516: a digit like ① in a name (Python calls it a digit, but it is no number).
CIRCLE = TMP / "cirkel"
CIRCLE.mkdir()
for _n in ("strand.jpg", "①1 plan.jpg", "kamer 5²3.jpg"):
    (CIRCLE / _n).write_bytes(jpeg())
try:
    w.open_pad(str(CIRCLE / "strand.jpg"))
    _error = ""
except ValueError as e:
    _error = str(e)
klopt(w.pad == CIRCLE / "strand.jpg" and w.beeld.pix is not None and len(w.lijst) == 3,
      f"B516: a photo opens, also next to a file with ① in its name ({_error or [p.name for p in w.lijst]})")

# B531: cropping in a small window: every button in the bar can be read, down to the smallest window.
_before = w.size()
img = QImage(4000, 3000, QImage.Format.Format_RGB32)
img.fill(QColor("green"))
img.save(str(WIDE / "groot.png"))
w.open_pad(str(WIDE / "groot.png"))
w.resize(1300, 700)
w.start_crop()


def cut_off() -> list[str]:
    """The buttons in the bar whose words do not fit."""
    QTest.qWait(20)
    return [b.text() for b in w.cropbar.findChildren(QPushButton) if b.isVisible() and (b.width() < b.sizeHint().width()
                                                                                       or b.geometry().right() > w.cropbar.width())]


_bars = {}
for _width in (1300, 900, 640, w.minimumWidth()):
    w.resize(_width, 700)
    _bars[_width] = cut_off()
klopt(not any(_bars.values()) and w.width() == 480,
      f"B531: the buttons for the original and the copy are never cut off ({_bars})")
w.resize(1300, 700)
QTest.qWait(20)
klopt(w.crop_size.isVisible() and w.k_crop_copy.geometry().center().y() == w.crop_shapes["vrij"].geometry().center().y(),
      "B531: in a wide window all in one row, with the size")
_jumps = set()
w.resize(w.cropbar.sizeHint().width(), 700)
for _size in (4000.0, 90.0, 4000.0):
    w.beeld.set_crop((0.0, 0.0, _size, 90.0))
    QTest.qWait(20)
    _jumps.add(w.cropbar.height())
klopt(len(_jumps) == 1, f"B531: and the bar does not jump while you drag ({_jumps})")
_again = {}
for _width in (480, 560, 940, 1000, 1300):     # (the bar is not there when the window gets another size)
    w.resize(480, 700)
    for _size in (480, _width):
        w.cancel_crop()
        w.resize(_size, 700)
        w.start_crop()
        _again[_width] = cut_off()
klopt(not any(_again.values()), f"B531: nor when you crop again in a window of another size ({_again})")
w.cancel_crop()
w.resize(_before)

# One word for it in all of BugOS: 'trash', as in Files.
_source = (ROOT / "system_files/usr/bin/bugos-fotos").read_text()
_bin = re.findall(r'"([^"\n]*\bbin\b[^"\n]*)"', _source)
klopt(_bin == [] and '"Move to trash"' in _source, f"in English it is the trash, as in Files, not the bin ({_bin})")
klopt('"\'{name}\' goes to the trash. You can restore it from there."' in _source, "and the question can be translated (the name is filled in later)")

# Comparing (the copy sorts before 'a.jpg': 'a (...' < 'a.jpg').
w.open_pad(str(KNIP / "a.jpg"))
QTest.keyClick(w, Qt.Key.Key_V)
QTest.qWait(30)
klopt(w.pad2 is not None and w.pad2.name == "b.jpg" and w.beeld2.isVisible() and w.comparebar.isVisible()
      and w.k_compare.isChecked(), f"V: the next photo next to it ({w.pad2})")
QTest.keyClick(w, Qt.Key.Key_Right)
klopt(w.pad.name == "a.jpg" and w.pad2.name == "c.png" and "c.png" in w.compare_names.text(),
      "comparing: the arrow keys change the photo on the right; the left one stays")
w.strook.setCurrentRow(0)
klopt(w.pad2.name == "a (bijgesneden).jpg" and w.pad.name == "a.jpg", "comparing: the strip picks the photo on the right")
w.beeld.zet_zoom(2.0)
klopt(not w.beeld2.pas and abs(w.beeld2.zoom() * w.beeld2.pix.width() - 2.0 * w.beeld.pix.width()) < 1e-6,
      "comparing: zooming in on one zooms the other just as far (relative to its size)")
w.beeld.passend_maken()
klopt(w.beeld2.pas, "comparing: fit on one, fit on the other")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(w.pad2 is None and not w.beeld2.isVisible() and not w.comparebar.isVisible() and w.pad.name == "a.jpg",
      "Esc: comparing stops")
w.toggle_compare()
w.start_crop()
klopt(w.pad2 is None and w.beeld.crop is not None, "cropping stops comparing first")
w.cancel_crop()

# B637: a small file can ask for minutes of work. The window goes on while it is read, and does not wait for it when you do.
SLOW = TMP / "slow"
SLOW.mkdir()
for _n, _data in (("a.jpg", hostile.jpeg(40)), ("b.jpg", jpeg()), ("c.jpg", hostile.jpeg(300)), ("d.jpg", hostile.svg(1)), ("e.jpg", hostile.pdf())):
    (SLOW / _n).write_bytes(_data)
ft.Fotos.MOMENT = MOMENT


def seconds(what, *args) -> float:
    start = time.monotonic()
    what(*args)
    return time.monotonic() - start


_took = [seconds(w.open_pad, str(SLOW / "a.jpg"))]
_said = w.beeld.melding, w.beeld.pix, w.k_rechts.isEnabled(), w.k_compare.isEnabled(), w.k_weg.isEnabled()
_took.append(seconds(QTest.keyClick, w, Qt.Key.Key_Right))
klopt(max(_took) < 1.5 and _said == ("Laden…", None, False, False, True) and w.pad.name == "b.jpg" and w.beeld.pix is not None,
      f"B637: a photo that takes seconds does not stop the window, and the next one is there at once ({_took}, {_said}, {w.beeld.melding})")
w.toggle_compare()
_took = [seconds(w.show_second, SLOW / "a.jpg")]
_said = w.beeld2.melding, w.beeld2.pix
for _ in range(600):
    if w.beeld2.pix is not None:
        break
    QTest.qWait(50)
klopt(_took[0] < 1.5 and _said == ("Laden…", None) and w.beeld2.pix is not None and w.beeld2.pix.width() == 7900,
      f"B637: and when you wait for it, it comes ({_took}, {_said}, {w.beeld2.melding})")
w.toggle_compare()
_odd = {}
for _n in ("c.jpg", "d.jpg", "e.jpg"):
    _took = seconds(w.open_pad, str(SLOW / _n))
    if _took > 1.5 or w.beeld.pix is not None or "kan niet geopend worden" not in w.beeld.melding:
        _odd[_n] = _took, w.beeld.melding
klopt(not _odd, f"B637: a photo that asks for a hundred times the work, a drawing and a PDF cannot be opened ({_odd})")
_w = ft.Fotos([str(SLOW / "a.jpg")])
_w.show()
_took = seconds(_w.close)
klopt(_w.opening and _took < 1.5, f"B637: and closing the window does not wait for a slow photo ({_took:.2f} s)")
ft.Fotos.MOMENT = 60


def memory() -> int:
    """The most that this program has had until now (MB)."""
    return int(re.search(r"VmHWM:\s+(\d+)", Path("/proc/self/status").read_text())[1]) >> 10


Path("/proc/self/clear_refs").write_text("5")   # (count from here)
_before = memory()
(SLOW / "texts.png").write_bytes(hostile.png())
w.open_pad(str(SLOW / "texts.png"))
klopt("kan niet geopend worden" in w.beeld.melding and memory() - _before < 150,
      f"B637: a small file that unpacks to gigabytes cannot be opened, and does not fill our memory ({w.beeld.melding}, {memory() - _before} MB)")
# A drawing is only opened when its name says that it is one. It stays out of the photos of the folder, as before.
(SLOW / "red.svg").write_bytes(hostile.svg(1))
w.open_pad(str(SLOW / "red.svg"))
klopt(w.beeld.pix is not None and w.beeld.pix.size().toTuple() == (100, 100) and SLOW / "b.jpg" in w.lijst and SLOW / "red.svg" not in fo.fotos_in_map(SLOW, w.extensies),
      f"B637: an SVG that you open is shown ({w.beeld.melding}, {[p.name for p in w.lijst]})")
# One that moves: a program reads its frames, and goes away with it.
(SLOW / "film.gif").write_bytes(hostile.gif(3, 60))
w.open_pad(str(SLOW / "film.gif"))
_colours = []
for _ in range(500):
    _colours.append(w.beeld.pix.toImage().pixelColor(3, 3).name())
    if len(set(_colours)) == 3 and _colours[-1] == _colours[0]:
        break
    QTest.qWait(20)
_reads, _buttons = w.film._program, (w.k_rechts.isEnabled(), w.k_crop.isEnabled(), w.beeld_img)
_took = seconds(w.open_pad, str(SLOW / "b.jpg"))
klopt(set(_colours) == {"#ff0000", "#00ff00", "#0000ff"} and _buttons == (False, False, None) and w.film is None and _took < 1.5 and _reads.wait(5) is not None,
      f"B637: a GIF moves, and stops when you go on to the next photo ({sorted(set(_colours))}, {_buttons}, {_took:.2f} s)")

# Printing goes through the BugOS Print window, like the PDF reader and the Text editor (B059: it was Qt's own).
import bugos_print as bp  # noqa: E402
import bugos_print_dialog as bpd  # noqa: E402
from PySide6 import QtPrintSupport  # noqa: E402
from PySide6.QtPdf import QPdfDocument  # noqa: E402


class _PrintWindow:
    requests: list = []
    answer = None

    def __init__(self, request, parent=None):
        _PrintWindow.requests.append(request)

    def exec(self) -> bool:
        return _PrintWindow.answer is not None

    def choice(self):
        return _PrintWindow.answer


class _QtWindow(QtPrintSupport.QPrintDialog):
    shown = 0

    def exec(self):
        _QtWindow.shown += 1
        return 0


bpd.PrintDialog, QtPrintSupport.QPrintDialog = _PrintWindow, _QtWindow
_PrintWindow.answer = bp.Choice(result="pdf", pdf_path=str(TMP / "photo.pdf"), orientation="landscape")
w.open_pad(str(KNIP / "a.jpg"))
w.afdrukken()
_doc = QPdfDocument()
_doc.load(str(TMP / "photo.pdf"))
_blad = _doc.render(0, _doc.pagePointSize(0).toSize()) if _doc.pageCount() else QImage(8, 8, QImage.Format.Format_RGB32)
_rood = _blad.pixelColor(_blad.width() // 5, _blad.height() // 6)                 # the photo: red at the top left,
_blauw = _blad.pixelColor(_blad.width() * 4 // 5, _blad.height() * 5 // 6)        # blue at the bottom right
klopt(_QtWindow.shown == 0 and _PrintWindow.requests
      == [{"title": "a.jpg", "page_count": 1, "orientation": "landscape"}] and _doc.pageCount() == 1
      and _blad.width() > _blad.height()
      and _rood.red() > 200 and _rood.green() < 60 and _blauw.blue() > 200 and _blauw.red() < 60,
      f"print: the BugOS Print window, lying down for a wide photo, and the photo fills the paper "
      f"({_PrintWindow.requests}, {_rood.name()} {_blauw.name()})")
klopt("photo.pdf" in w.banner.tekst.text(), f"print: says that it was saved, and as what ({w.banner.tekst.text()})")
w.open_pad(str(WIDE / "a.jpg"))
w.afdrukken()
_doc.load(str(TMP / "photo.pdf"))
klopt(rich(_doc.render(0, QSize(420, 300))), "B502: and wide colours are right on paper")
_PrintWindow.answer = None
w.afdrukken()
klopt(_QtWindow.shown == 0 and len(_PrintWindow.requests) == 3, "print: Cancel does nothing")

# De strook uit.
w.zet("strook", False)
klopt(not w.strook.isVisible() and ft.lees_instellingen()["strook"] is False, "de strook uit: weg en onthouden")
w.close()

# B724: a network drive that is off. The window never came with a photo of it, and when the drive went off while you were looking, Photos
# stood still for good at the next photo, a rotation or a folder that changed.
import bugos_files_silent as silent  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402
from PySide6.QtCore import QEvent  # noqa: E402

NAS = TMP / "nas"
NAS.mkdir()
COLOURS = {"a.png": "#ff0000", "b.png": "#00ff00", "c.png": "#0000ff", "d.png": "#ff00ff"}
for _n, _c in COLOURS.items():
    (NAS / _n).write_bytes(paint(_c))
drive = SilentDrive(NAS, TMP / "proc724")
drive.start()
drive.mount()
silent.SLEEPS, _sleeps, ft.WRITING, _writing, ft.Fotos.MOMENT = 0.8, silent.SLEEPS, 0.4, ft.WRITING, MOMENT


def until(ready, for_: float = 5) -> bool:
    end = time.monotonic() + for_
    while not ready() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)   # (the threads go on: QTest.qWait keeps them waiting)
    return bool(ready())


def says() -> str:
    return "" if w.banner_rand.isHidden() else w.banner.tekst.text()


def silent_words(name: str) -> str:
    return f"'{name}' staat op een schijf die niet reageert."


def off() -> None:
    until(lambda: False, 0.1)   # (what it is busy with is ready first)
    drive.on.clear()
    drive.questions.clear()


def come_back() -> None:
    """You come back to this window."""
    QApplication.sendEvent(w, QEvent(QEvent.Type.ActivationChange))


WAITS = "Wachten op de schijf…"
_began = time.monotonic()
w = ft.Fotos([str(NAS / "b.png")])
w.show()
_took, _first = time.monotonic() - _began, says()
klopt(_took < 1.5 and _first == WAITS and w.windowTitle() == "Foto's" and until(lambda: says() == silent_words("b.png")) and not drive.questions,
      f"B724: the window comes with a photo on a drive that does not answer, and says so ({_took:.1f} s, {_first!r}, {says()!r}, asked {drive.questions})")
drive.on.set()
klopt(until(lambda: shown() == "#00ff00") and says() == "" and w.teller.text() == "2 van 4" and w.windowTitle() == "b.png",
      f"B724: and the photo is there as soon as the drive answers ({shown()}, {says()!r}, {w.teller.text()})")
w.zet("strook", True)
w.resize(420, 600)
klopt(until(lambda: len(w._duimen) == 4) and not w.wachter.files() and not w.wachter.directories(),
      f"B724: so are the small ones, and Qt watches nothing on such a drive ({len(w._duimen)}, {w.wachter.files()}, {w.wachter.directories()})")

# It goes off while you look.
off()
_took = [seconds(w.stap, 1)]
_ahead = shown()
_took.append(seconds(w.stap, 1))
_first = w.beeld.melding, w.beeld.pix, w.teller.text()
klopt(_ahead == "#0000ff" and max(_took) < 1.5 and _first == (WAITS, None, "4 van 4") and until(lambda: w.beeld.melding == silent_words("d.png"))
      and not drive.questions,
      f"B724: the drive goes off: the next photo is there, the one after it says what it waits for ({_took}, {_ahead}, {_first}, {w.beeld.melding}, "
      f"asked {drive.questions})")
drive.on.set()
klopt(until(lambda: shown() == "#ff00ff") and w.beeld.melding == "", f"B724: and comes when the drive answers ({shown()}, {w.beeld.melding})")

# What you do with it then.
_was = (NAS / "d.png").read_bytes()
off()
w.draai(1)
w._draai_klok.stop()
_took = [seconds(w.bewaar_draai)]
_said = [says()]
w.start_crop()
w.beeld.set_crop((0.0, 0.0, 20.0, 30.0))
w.k_info.setFocus()
for _replace in (False, True):
    _took.append(seconds(w.save_crop, _replace))
    _said.append(says())
_kept = w.beeld.crop is not None
w.cancel_crop()
vragen.clear()
antwoord[0] = True
_took.append(seconds(w.weggooien))
_said.append(says())
klopt(max(_took) < 1.6 and _said == ["Gedraaid, maar opslaan lukte niet (de schijf reageert niet).", *["Opslaan lukte niet (de schijf reageert niet)."] * 2,
                                     silent_words("d.png")] and _kept and vragen == ["Naar de prullenbak?"] and not drive.questions,
      f"B724: rotating, cropping and deleting say that the drive does not respond ({[round(x, 1) for x in _took]}, {_said}, {_kept}, {vragen}, "
      f"asked {drive.questions})")
drive.on.set()
until(lambda: False, 0.3)
klopt((NAS / "d.png").read_bytes() == _was and len(list(NAS.iterdir())) == 4 and w.pad == NAS / "d.png", "B724: and nothing of that happens later on")
w._herlaad()
_toon, _loaded = w.toon, []
w.toon = lambda pad: (_loaded.append(pad), _toon(pad))
w.draai(1)
w._draai_klok.stop()
klopt(w.bewaar_draai() and QImage(str(NAS / "d.png")).size().toTuple() == (40, 60), f"B724: a drive that works takes a rotation ({says()!r})")

# Nothing tells that something changed on a network drive: Photos looks when you come back to the window.
drive.questions.clear()
come_back()
until(lambda: not w._looking)
klopt(not _loaded, f"B724: coming back to the window: a rotation of Photos itself is no reason to load the photo again ({_loaded})")
(NAS / "d.png").write_bytes(paint("#ffff00"))
(NAS / "aa.png").write_bytes(paint("#123456"))
(NAS / "a.png").write_bytes(paint("#654321"))
come_back()
klopt(until(lambda: shown() == "#ffff00") and w.teller.text() == "5 van 5" and w.strook.count() == 5
      and until(lambda: str(NAS / "aa.png") in w._duimen and str(NAS / "a.png") in w._duimen),
      f"B724: another computer changes a photo and adds one: you see it when you come back to the window ({shown()}, {w.teller.text()}, {w.strook.count()})")
(NAS / "d.png").unlink()
come_back()
klopt(until(lambda: shown() == "#0000ff") and w.pad.name == "c.png" and w.teller.text() == "4 van 4", f"B724: and one that is gone makes room for another ({shown()}, {w.teller.text()})")
del w.toon

# A drive that says itself that it is gone.
off()
drive.error = 107   # ENOTCONN
come_back()
until(lambda: not w._looking)
_kept = shown(), w.teller.text()
w.photos.stop()
w.stap(-1)
_first = w.beeld.melding
drive.error = 0
drive.on.set()
klopt(_kept == ("#0000ff", "4 van 4") and _first == silent_words("b.png") and until(lambda: shown() == "#00ff00"),
      f"B724: a drive that is gone: what you look at stays, the next one says so, and comes when the drive is back ({_kept}, {_first}, {shown()})")

# You go on with something else while you wait.
off()
w.open_pad(str(NAS / "a.png"))
_first = says()
w.open_pad(str(EDITED / "holiday.png"))
_here = w.pad, shown(), says()
drive.on.set()
until(lambda: False, 0.4)
klopt(_first == WAITS and _here == (EDITED / "holiday.png", "#ff0000", "") and w.pad == EDITED / "holiday.png",
      f"B724: a photo of a slow drive does not take the place of the one that you opened after it ({_first!r}, {_here}, {w.pad})")
off()
w.open_pad(str(NAS))
until(lambda: says() == silent_words("nas"))
_first = says()
w.melding("")
until(lambda: False, 1.2)
_later = says()
drive.on.set()
until(lambda: False, 0.4)
klopt(_first == silent_words("nas") and _later == "" and w.pad == EDITED / "holiday.png",
      f"B724: with a photo on the screen it says once that the drive does not respond, and you keep that photo ({_first!r}, {_later!r}, {w.pad})")
w.open_pad(str(NAS))
klopt(until(lambda: shown() == "#654321") and w.pad == NAS / "a.png" and w.teller.text() == "1 van 4", f"B724: a folder on it opens its first photo ({shown()}, {w.teller.text()})")

# Two next to each other.
w.toggle_compare()
off()
w.second.stop()
w.stap(1)
_first = w.beeld2.melding, w.beeld2.pix
drive.on.set()
klopt(_first == (WAITS, None) and until(lambda: w.beeld2.pix is not None) and w.beeld2.pix.toImage().pixelColor(30, 20).name() == "#00ff00",
      f"B724: the same for the photo next to it ({_first}, {w.beeld2.melding})")
w.end_compare()

# A shortcut to a photo on it, among the photos of this computer.
os.symlink(NAS / "a.png", EDITED / "shortcut.png")
off()
_took = seconds(w.open_pad, str(EDITED / "holiday.png"))
klopt(_took < 1.5 and w.pad == EDITED / "holiday.png" and [p.name for p in w.lijst] == ["holiday.png", "turned.jpg"] and not drive.questions,
      f"B724: a folder of this computer with a shortcut to such a drive opens ({_took:.1f} s, {[p.name for p in w.lijst]}, asked {drive.questions})")
drive.on.set()
os.unlink(EDITED / "shortcut.png")
until(lambda: False, 0.5)

# Closing.
w.open_pad(str(NAS / "a.png"))
until(lambda: shown() == "#654321")
off()
w.draai(1)
w.open_pad(str(NAS / "b.png"))
_took = seconds(w.close)
klopt(_took < 2.5 and not drive.questions and not w._wait_klok.isActive(), f"B724: closing does not wait for the drive ({_took:.1f} s, asked {drive.questions})")
drive.stop()
silent.SLEEPS, ft.WRITING = _sleeps, _writing

# A photo with a name of its own kind stays on the screen when something changes in its folder.
ft.Fotos.MOMENT = 60
(EDITED / "scan of 1998").write_bytes(paint("#00ffff"))
w = ft.Fotos([str(EDITED / "scan of 1998")])
w.show()
(EDITED / "one more.png").write_bytes(paint("#ff0000"))
w.herlees_map()
klopt(shown() == "#00ffff" and w.pad.name == "scan of 1998" and w.teller.text() == "4 van 4", f"a photo without .jpg stays when its folder changes ({w.pad.name}, {w.teller.text()})")

# Another program writes in a photo while it is read.
ft.Fotos.MOMENT = 0.1
_edited = EDITED / "holiday.png"
_edited.write_bytes(paint("#ff0000"))
_reads = []


def _slow(pad: str, stopped) -> tuple:
    found = _whole(pad, stopped)
    if not _reads:
        _reads.append(pad)
        _edited.write_bytes(paint("#00ff00"))
        time.sleep(1)
    return found


_whole, w.photos._make = w.photos._make, _slow
w.toon(_edited)
klopt(until(lambda: shown() == "#ff0000") and until(lambda: shown() == "#00ff00", 3), f"a photo that is changed while it is read is read again ({shown()}, {len(_reads)})")
w.close()

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
