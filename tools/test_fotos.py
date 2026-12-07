#!/usr/bin/env python3
"""Test van Foto's (bugos-fotos): de map doorbladeren, zoomen, draaien zonder kwaliteitsverlies (EXIF), weggooien,
de gegevens van een foto, en wat er gebeurt als de map verandert.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_fotos.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import stat
import struct
import sys
import tempfile
import types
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


import bugos_fotos as fo  # noqa: E402
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QTransform  # noqa: E402

# ------------------------------------------------------------------------------------------------ de map
klopt(sorted(["IMG 10.jpg", "img 2.JPG", "IMG 1.jpg", "b.png", "A.png"], key=lambda n: fo.natuurlijke_sleutel(Path(n)))
      == ["A.png", "b.png", "IMG 1.jpg", "img 2.JPG", "IMG 10.jpg"], "volgorde zoals Bestanden: 2 voor 10, A/a gelijk")
klopt(fo.na_weghalen([Path("a"), Path("b"), Path("c")], 1) == 1 and fo.na_weghalen([Path("a"), Path("b")], 1) == 0
      and fo.na_weghalen([Path("a")], 0) == -1, "na weggooien: de volgende, aan het eind de vorige, anders niets")
klopt(fo.passend(4000, 3000, 800, 600) == 0.2 and fo.passend(400, 300, 800, 600) == 1.0
      and fo.passend(400, 300, 800, 600, groter_mag=True) == 2.0, "passend: kleiner maken, niet opblazen")
klopt(fo.volgende_zoom(1.0, True) == 1.25 and fo.volgende_zoom(1.0, False) == 0.75 and fo.volgende_zoom(0.4, True) == 0.5
      and fo.volgende_zoom(32, True) == 32 and fo.volgende_zoom(0.05, False) <= 0.05, "zoomstappen")
klopt(fo.grootte_tekst(500) == "500 bytes" and fo.grootte_tekst(39833) == "38,9 KB"
      and fo.grootte_tekst(5 * 1024 * 1024) == "5,0 MB", "grootte in gewone woorden (Nederlandse komma)")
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
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPEG", kwaliteit)
    return bytes(buf.data())


def zoals_getoond(data: bytes) -> QImage:
    buf = QBuffer()
    buf.setData(QByteArray(data))
    buf.open(QIODevice.OpenModeFlag.ReadOnly)
    r = QImageReader(buf)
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
klopt(fo.met_orientatie(camera, 6) is None,
      "wel EXIF maar geen stand-getal: dat kan niet zomaar (dan wordt de foto echt gedraaid opgeslagen)")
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

lader = importlib.machinery.SourceFileLoader("fotos", str(ROOT / "system_files/usr/bin/bugos-fotos"))
spec = importlib.util.spec_from_loader("fotos", lader)
ft = importlib.util.module_from_spec(spec)
lader.exec_module(ft)

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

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
klopt(w.windowTitle() == "IMG_0002.jpg - Foto's" and w.teller.text() == "2 van 4" and w.strook.count() == 4
      and w.fotoknoppen.isVisible(), f"een foto openen: de map erbij ({w.teller.text()}, strook {w.strook.count()})")
klopt(w.beeld.pix is not None and w.beeld.pas and w.k_zoom.text() == "100 %",
      f"een kleine foto: passend, niet opgeblazen ({w.k_zoom.text()})")
klopt(w.beeld.pijl_links.isVisible() and w.beeld.pijl_rechts.isVisible(), "pijlen links en rechts")
QTest.keyClick(w, Qt.Key.Key_Right)
klopt(w.pad.name == "IMG_0010.jpg" and w.strook.currentRow() == 2, "pijl rechts: de volgende (ook in de strook)")
QTest.keyClick(w, Qt.Key.Key_End)
klopt(w.pad.name == "schets.png" and not w.beeld.pijl_rechts.isVisible(), "End: de laatste, en geen pijl meer naar rechts")
QTest.keyClick(w, Qt.Key.Key_Right)
klopt(w.pad.name == "schets.png", "aan het eind: blijft staan (niet rond)")
QTest.keyClick(w, Qt.Key.Key_Home)
klopt(w.pad.name == "IMG_0001.jpg" and not w.beeld.pijl_links.isVisible(), "Home: de eerste")
w.strook.setCurrentRow(1)
klopt(w.pad.name == "IMG_0002.jpg", "klik in de strook: die foto")
QTest.qWait(50)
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

# De strook uit.
w.zet("strook", False)
klopt(not w.strook.isVisible() and ft.lees_instellingen()["strook"] is False, "de strook uit: weg en onthouden")
w.close()

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
