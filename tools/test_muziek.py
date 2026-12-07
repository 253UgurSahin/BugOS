#!/usr/bin/env python3
"""Test van Muziek (bugos-muziek): gegevens lezen uit mp3/flac/opus/m4a/wav, de bibliotheek (albums, artiesten,
zoeken), de wachtrij (shuffle, herhalen, vorige), en het venster: afspelen, volgende vanzelf, een kapot bestand
overslaan, onthouden na opnieuw starten, mappen, en nummers van buiten de bibliotheek.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_muziek.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Zonder geluidskaart (zoals hier): via PulseAudio stil 'afspelen'. Het PipeWire-deel van Qt valt om als er geen
# PipeWire draait; op BugOS draait die altijd.
os.environ.setdefault("QT_AUDIO_BACKEND", "pulseaudio")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-muziek-test-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), XDG_CACHE_HOME=str(THUIS / ".cache"),
                  LC_ALL="nl_NL.UTF-8", LANGUAGE="nl", XDG_RUNTIME_DIR=str(TMP),
                  BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"), BUGOS_MEERDERE="1")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
sys.path.insert(0, str(ROOT / "tools"))

import muziek_maker as mm  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_muziek as mz  # noqa: E402

# ------------------------------------------------------------------------------------------------ gegevens lezen
D = TMP / "los"
D.mkdir()
mm.mp3(D / "c.mp3", 380, {"TIT2": "Mp3 titel", "TPE1": "Beyoncé", "TALB": "Album X", "TPE2": "Band", "TRCK": "2/10",
                          "TPOS": "1/2", "TYER": "1999"}, mm.PNG)
mm.mp3(D / "c4.mp3", 380, {"TIT2": "Vier één", "TDRC": "2004-05-01"}, versie=4)
mm.flac(D / "d.flac", 65.5, {"TITLE": "Flac titel", "ARTIST": "Flac artiest", "ALBUM": "Album Y", "TRACKNUMBER": "7",
                             "DATE": "2010", "ALBUMARTIST": "Iedereen"}, mm.PNG)
mm.opus(D / "e.opus", 30, {"TITLE": "Opus titel", "ARTIST": "Opus artiest"}, mm.PNG)
mm.m4a(D / "f.m4a", 200.25, {b"\xa9nam": "M4a titel", b"\xa9ART": "M4a artiest", b"\xa9alb": "Album Z",
                             b"\xa9day": "2020-01-01"}, 3, mm.PNG)
mm.wav(D / "g.wav", 1.5, {"TIT2": "Wav titel", "TPE1": "Wav artiest", "TRCK": "4"})
mm.wav(D / "h.wav", 1.0, info={"INAM": "Info titel", "IART": "Info artiest", "IPRD": "Info album"})
(D / "07 - Zonder gegevens.mp3").write_bytes(b"\0" * 100)
(D / "kapot.flac").write_bytes(b"fLaC\x00\x00")

n, p = mz.lees(D / "c.mp3", met_hoes=True)
klopt((n.titel, n.artiest, n.album, n.albumartiest, n.nummer, n.schijf, n.jaar) ==
      ("Mp3 titel", "Beyoncé", "Album X", "Band", 2, 1, "1999") and abs(n.duur - 380 * 1152 / 44100) < 0.01
      and n.hoes and p == mm.PNG, f"mp3 (ID3v2.3, UTF-16, Xing-kop, hoesje): {n}")
n, _p = mz.lees(D / "c4.mp3")
klopt(n.titel == "Vier één" and n.jaar == "2004", "mp3 met ID3v2.4 (UTF-8, datum)")
n, p = mz.lees(D / "d.flac", met_hoes=True)
klopt((n.titel, n.artiest, n.album, n.albumartiest, n.nummer, n.jaar) == ("Flac titel", "Flac artiest", "Album Y",
                                                                          "Iedereen", 7, "2010")
      and abs(n.duur - 65.5) < 0.01 and p == mm.PNG, "flac (Vorbis-commentaar, STREAMINFO, plaatje)")
n, p = mz.lees(D / "e.opus", met_hoes=True)
klopt(n.titel == "Opus titel" and abs(n.duur - 30) < 0.01 and p == mm.PNG, "opus (OpusTags, duur uit de laatste pagina)")
n, p = mz.lees(D / "f.m4a", met_hoes=True)
klopt((n.titel, n.artiest, n.album, n.nummer, n.jaar) == ("M4a titel", "M4a artiest", "Album Z", 3, "2020")
      and abs(n.duur - 200.25) < 0.01 and p == mm.PNG, "m4a (ilst, mvhd, covr)")
n, _p = mz.lees(D / "g.wav")
klopt(n.titel == "Wav titel" and n.nummer == 4 and abs(n.duur - 1.5) < 0.01, "wav met ID3")
n, _p = mz.lees(D / "h.wav")
klopt((n.titel, n.artiest, n.album) == ("Info titel", "Info artiest", "Info album"), "wav met LIST INFO")
n, _p = mz.lees(D / "07 - Zonder gegevens.mp3")
klopt(n.titel == "" and n.toon_titel == "Zonder gegevens" and n.toon_artiest == "Onbekende artiest",
      "zonder gegevens: de naam van het bestand (zonder '07 - ')")
n, _p = mz.lees(D / "kapot.flac")
klopt(n.toon_titel == "kapot", "kapot bestand: geen fout, gewoon de naam")
klopt(mz.lees(D / "bestaat-niet.mp3")[0].toon_titel == "bestaat-niet", "bestand weg: geen fout")
(D / "cover.jpg").write_bytes(b"\xff\xd8jpg")
klopt(mz.hoes(D / "g.wav") == b"\xff\xd8jpg" and mz.hoes(D / "c.mp3") == mm.PNG,
      "hoesje: uit het bestand, anders cover.jpg ernaast")
klopt(mz.tijd_tekst(185) == "3:05" and mz.tijd_tekst(3723) == "1:02:03" and mz.totaal_tekst(2520) == "42 min"
      and mz.totaal_tekst(3900) == "1 u 5 min" and mz.totaal_tekst(12) == "1 min", "tijden in gewone taal")
klopt(mz.zoeksleutel("Beyoncé") == "beyonce" and mz.sorteer_sleutel("The Beatles") == "beatles",
      "zoeken zonder accenten; 'The Beatles' bij de B")

# ------------------------------------------------------------------------------------------------ bibliotheek
MUZIEK = THUIS / "Music"
(MUZIEK / "Album A").mkdir(parents=True)
(MUZIEK / "Verzamel").mkdir()
(MUZIEK / "Los").mkdir()
(MUZIEK / ".verborgen").mkdir()
for i, naam in enumerate(("Een", "Twee", "Drie")):
    mm.wav(MUZIEK / "Album A" / f"{i + 1}.wav", 1.0, {"TIT2": naam, "TPE1": "Artiest A", "TALB": "Album A",
                                                     "TRCK": str(3 - i)}, hz=300 + 100 * i)
for i, art in enumerate(("Zanger X", "Zanger Y")):
    mm.wav(MUZIEK / "Verzamel" / f"{i}.wav", 1.0, {"TIT2": f"Hit {i}", "TPE1": art, "TALB": "Top 40", "TRCK": str(i + 1)})
mm.wav(MUZIEK / "Los" / "liedje.wav", 1.0, {"TIT2": "Ä los liedje", "TPE1": "Artiest A"})
mm.wav(MUZIEK / ".verborgen" / "geheim.wav", 1.0, {"TIT2": "Geheim"})
(MUZIEK / "Album A" / "notities.txt").write_text("geen muziek")

bib = mz.Bibliotheek(TMP / "index.json")
klopt(bib.bijwerken([MUZIEK]) and len(bib.nummers) == 6, f"bibliotheek: 6 nummers, geen verborgen map ({len(bib.nummers)})")
bib.bewaar_index()
albums = bib.albums()
klopt([(a.toon_naam, a.toon_artiest, [n.toon_titel for n in a.nummers]) for a in albums] ==
      [("Album A", "Artiest A", ["Drie", "Twee", "Een"]), ("Los", "Artiest A", ["Ä los liedje"]),
       ("Top 40", "Verschillende artiesten", ["Hit 0", "Hit 1"])],
      f"albums: op nummer, een map zonder album is een album, een verzamelalbum blijft heel ({[(a.naam, a.artiest) for a in albums]})")
klopt([(naam, len(ns)) for naam, ns in bib.artiesten()] == [("Artiest A", 4), ("Zanger X", 1), ("Zanger Y", 1)],
      "artiesten")
klopt([n.toon_titel for n in mz.Bibliotheek.zoek(bib.alle(), "a los")] == ["Ä los liedje"]
      and len(mz.Bibliotheek.zoek(bib.alle(), "artiest a")) == 4 and mz.Bibliotheek.zoek(bib.alle(), "xyz") == [],
      "zoeken (ook 'a' voor 'Ä', op artiest)")
# Het geheugen: een tweede keer leest alleen wat veranderd is.
bib2 = mz.Bibliotheek(TMP / "index.json")
gelezen = []
oud_lees = mz.lees
mz.lees = lambda pad, met_hoes=False: (gelezen.append(pad), oud_lees(pad, met_hoes))[1]
time.sleep(0.01)
mm.wav(MUZIEK / "Los" / "liedje.wav", 1.0, {"TIT2": "Nieuw liedje", "TPE1": "Artiest A"})
(MUZIEK / "Verzamel" / "1.wav").unlink()
veranderd = bib2.bijwerken([MUZIEK])
mz.lees = oud_lees
klopt(veranderd and gelezen == [str(MUZIEK / "Los" / "liedje.wav")] and len(bib2.nummers) == 5
      and bib2.nummers[str(MUZIEK / "Los" / "liedje.wav")].titel == "Nieuw liedje",
      f"de tweede keer: alleen het veranderde bestand gelezen, het weggegooide is weg ({gelezen})")
klopt(not bib2.bijwerken([MUZIEK]), "niets veranderd: niets te doen")
mm.wav(MUZIEK / "Verzamel" / "1.wav", 1.0, {"TIT2": "Hit 1", "TPE1": "Zanger Y", "TALB": "Top 40", "TRCK": "2"})
mm.wav(MUZIEK / "Los" / "liedje.wav", 1.0, {"TIT2": "Ä los liedje", "TPE1": "Artiest A"})

# ------------------------------------------------------------------------------------------------ wachtrij
w = mz.Wachtrij(random.Random(1))
klopt(w.speel(list("abcde"), 2) == "c" and w.volgende() == "d" and w.volgende() == "e" and w.volgende() is None
      and w.huidig == "e", "wachtrij: vanaf het derde, en aan het eind stoppen")
klopt(w.vorige(5000) == "e" and w.vorige(0) == "d", "vorige: na 3 seconden eerst naar het begin van het nummer")
w.speel(list("abc"), 0)
klopt(w.vorige(0) == "a" and w.pos == 0, "vorige bij het eerste nummer: dat nummer opnieuw")
w.herhaal = "alles"
w.speel(list("abc"), 2)
klopt(w.volgende() == "a" and w.vorige(0) == "c", "herhalen: na het laatste weer het eerste (en terug)")
w.herhaal = "een"
klopt(w.volgende(vanzelf=True) == "c" and w.volgende() == "a", "herhaal één: vanzelf hetzelfde, 'volgende' gaat door")
w.herhaal = "uit"
w.shuffle = True
w.speel(list("abcdefgh"), 3)
klopt(w.huidig == "d" and sorted(w.volgorde) == list(range(8)) and w.volgorde[0] == 3,
      "shuffle: het gekozen nummer eerst, de rest door elkaar")
gespeeld = [w.huidig] + [w.volgende() for _ in range(7)]
klopt(sorted(gespeeld) == list("abcdefgh") and w.volgende() is None, "shuffle: elk nummer één keer")
w = mz.Wachtrij(random.Random(2))
w.speel(list("abcdef"), 1)
w.volgende()
w.zet_shuffle(True)
klopt(w.huidig == "c" and w.volgorde[:3] == [0, 1, 2] and sorted(w.volgorde[3:]) == [3, 4, 5],
      "shuffle aanzetten: wat speelt blijft, wat nog komt gaat door elkaar")
w.zet_shuffle(False)
klopt(w.huidig == "c" and w.volgorde == list(range(6)), "shuffle uit: weer op volgorde, vanaf hetzelfde nummer")
w.voeg_toe(["x"], hierna=True)
w.voeg_toe(["y"])
klopt(w.volgende() == "x" and w.items[-1] == "y" and w.volgorde[-1] == 7, "'Hierna afspelen' en 'Aan wachtrij toevoegen'")
klopt(not w.verwijder(0) and w.huidig == "x" and "a" not in w.items, "een eerder nummer weghalen: speelt gewoon door")
klopt(w.verwijder(w.huidig_index) and w.huidig == "d", "het huidige weghalen: het volgende is aan de beurt")
w.herhaal = "alles"
w.shuffle = True
w.speel(list("abcd"), 0)
for _ in range(3):
    w.volgende()
laatste = w.huidig
klopt(w.volgende() != laatste and sorted(w.volgorde) == [0, 1, 2, 3], "nieuwe ronde door elkaar: niet twee keer hetzelfde")
d = w.naar_dict()
w2 = mz.Wachtrij.uit_dict(json.loads(json.dumps(d)), bestaat=lambda p: p != "b")
klopt(w2.items == ["a", "c", "d"] and w2.huidig == (w.huidig if w.huidig != "b" else w2.huidig) and w2.shuffle
      and w2.herhaal == "alles", "onthouden: wat er niet meer is valt weg")
klopt(mz.Wachtrij.uit_dict({"items": ["a"], "volgorde": [5], "pos": 0}).items == [] and
      mz.Wachtrij.uit_dict("onzin").items == [], "een kapot bestand met de wachtrij: gewoon leeg")

# ------------------------------------------------------------------------------------------------ het venster
print("\n== venster")
lader = importlib.machinery.SourceFileLoader("muziek_app", str(ROOT / "system_files/usr/bin/bugos-muziek"))
spec = importlib.util.spec_from_loader("muziek_app", lader)
rk = importlib.util.module_from_spec(spec)
lader.exec_module(rk)

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDropEvent  # noqa: E402
from PySide6.QtMultimedia import QMediaPlayer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

gestart: list[tuple] = []
rk.start = lambda *cmd: gestart.append(cmd) or True
gekozen_map: list[str] = []


class NepDialoog:
    @staticmethod
    def getExistingDirectory(*_a, **_k):  # noqa: N802
        return gekozen_map.pop(0) if gekozen_map else ""


rk.QFileDialog = NepDialoog
app = rk.maak_app("bugos-muziek", "bugos-muziek.desktop", ["test"])
SPEELT = QMediaPlayer.PlaybackState.PlayingState


def wacht(voorwaarde, ms: int = 6000) -> bool:
    eind = time.monotonic() + ms / 1000
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        QTest.qWait(20)
    return voorwaarde()


v = rk.Muziek([])
v.show()
v.wacht_op_zoeken()
klopt(len(v.bib.nummers) == 6 and v.stapel.currentWidget() is v.p_nummers and v.m_nummers.rowCount() == 6,
      "venster: de muziek uit ~/Music staat erin")
klopt([n.toon_titel for n in v.m_nummers.rijen][:3] == ["Ä los liedje", "Drie", "Een"], "nummers op titel")
v.zoekveld.setText("zanger")
klopt(v.m_nummers.rowCount() == 2, "zoeken: 'zanger'")
v.zoekveld.setText("niets hiervan")
klopt(v.m_nummers.rowCount() == 0 and v.geen_treffers.isVisibleTo(v) and "niets hiervan" in v.geen_treffers.text(),
      "niets gevonden: een zin")
v.zoekveld.clear()

# Albums en artiesten.
v.toon("albums")
klopt(v.v_albums.count() == 3 and v.v_albums.item(0).text() == "Album A\nArtiest A", "albums")
klopt(wacht(lambda: not v._hoes_klok.isActive()), "hoesjes geladen")
v.open_album(0)
klopt(v.stapel.currentWidget() is v.p_detail and [n.toon_titel for n in v.m_detail.rijen] == ["Drie", "Twee", "Een"]
      and v.d_titel.text() == "Album A" and "3 nummers" in v.d_sub.text(), f"een album: '{v.d_sub.text()}'")
v.d_speel.click()
klopt(wacht(lambda: v.speler.playbackState() == SPEELT) and v.wachtrij.huidig.endswith("Album A/3.wav"),
      "'Afspelen': het eerste nummer van het album speelt")
klopt(v.n_titel.toolTip() == "Drie" and v.windowTitle() == "Drie – Muziek" and v.m_detail.huidig == v.wachtrij.huidig,
      "onderin en in de titel: wat er speelt")
klopt(wacht(lambda: v.speler.position() > 100), f"de tijd loopt ({v.speler.position()} ms)")
# Vanzelf door naar het volgende nummer.
klopt(wacht(lambda: v.wachtrij.huidig.endswith("Album A/2.wav"), 5000) and v.speler.playbackState() == SPEELT,
      "na het einde: vanzelf het volgende")
v.volgende()
klopt(v.wachtrij.huidig.endswith("Album A/1.wav"), "volgende")
v.vorige()
klopt(v.wachtrij.huidig.endswith("Album A/2.wav"), "vorige (binnen 3 seconden: het vorige nummer)")
v.volgende()
v.volgende()
klopt(wacht(lambda: v.speler.playbackState() != SPEELT), "na het laatste (zonder herhalen): stoppen")
v.speel_pauze()
klopt(wacht(lambda: v.speler.playbackState() == SPEELT), "afspelen: weer verder")
v.speel_pauze()
klopt(wacht(lambda: v.speler.playbackState() == QMediaPlayer.PlaybackState.PausedState), "pauze")

# Shuffle en herhalen met de knoppen.
v.k_shuffle.click()
klopt(v.wachtrij.shuffle and v.inst["shuffle"], "shuffle aan")
v.k_shuffle.click()
v.k_herhaal.click()
klopt(v.wachtrij.herhaal == "alles" and "alles" in v.k_herhaal.toolTip(), "herhalen: alles")
v.k_herhaal.click()
klopt(v.wachtrij.herhaal == "een", "herhalen: dit nummer")
v.k_herhaal.click()
klopt(v.wachtrij.herhaal == "uit", "herhalen: uit")

# Artiesten.
v.toon("artiesten")
klopt(v.v_artiesten.count() == 3 and v.v_artiesten.item(0).text().startswith("Artiest A"), "artiesten")
v.open_artiest(0)
klopt([n.toon_titel for n in v.m_detail.rijen] == ["Drie", "Twee", "Een", "Ä los liedje"] and v.d_titel.text() ==
      "Artiest A", "een artiest: al zijn nummers, per album")

# De wachtrij.
v.toon("wachtrij")
klopt(v.v_wachtrij.count() == 3, "de wachtrij")
v.voeg_toe([str(MUZIEK / "Los" / "liedje.wav")], hierna=True)
klopt(v.wachtrij.items[-1].endswith("liedje.wav") and v.v_wachtrij.count() == 4 and v.banner_rand.isVisible(),
      "'Hierna afspelen'")
v._wachtrij_gekozen(v.v_wachtrij.item(0))
klopt(wacht(lambda: v.speler.playbackState() == SPEELT) and v.wachtrij.pos == 0, "dubbelklik in de wachtrij: dat nummer")
v.verwijder_uit_wachtrij([v.wachtrij.huidig_index])
klopt(len(v.wachtrij) == 3 and v.v_wachtrij.count() == 3, "uit de wachtrij halen")

# Een kapot bestand: overslaan, met een melding.
kapot = TMP / "kapot.mp3"
kapot.write_bytes(b"dit is geen muziek" * 100)
v.speel_lijst([v.nummer(str(kapot)), v.nummer(str(MUZIEK / "Album A" / "1.wav"))], 0)
klopt(wacht(lambda: v.wachtrij.huidig.endswith("1.wav") and v.speler.playbackState() == SPEELT)
      and "kan niet afgespeeld" in v.banner.tekst.text(), f"een kapot bestand: overgeslagen ('{v.banner.tekst.text()}')")

# Van buiten (dubbelklik in Bestanden): spelen, ook al staat het niet in de bibliotheek.
v.tweede_start([str(D / "g.wav")])
klopt(wacht(lambda: v.wachtrij.huidig == str(D / "g.wav")) and v.stapel.currentWidget() is v.p_wachtrij
      and v.n_titel.toolTip() == "Wav titel", "een bestand van buiten: speelt, en de wachtrij is te zien")
v.tweede_start([str(MUZIEK / "Album A")])
klopt(len(v.wachtrij) == 3 and v.wachtrij.huidig.endswith("1.wav"), "een map erop: alles erin")
data = QMimeData()
data.setUrls([QUrl.fromLocalFile(str(D / "h.wav"))])
v.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier))
klopt(v.wachtrij.items == [str(D / "h.wav")], "erop slepen: speelt")

# Volume.
v.volume.zet(40)
v.volume.wissel()
klopt(v.audio.isMuted() and v.inst["volume"] == 40, "geluid uit")
QTest.keyClick(v, Qt.Key.Key_F9)
klopt(not v.audio.isMuted() and v.volume.waarde == 50, "F9: harder (en geluid weer aan)")

# Spatie = afspelen/pauze (niet in het zoekveld).
v.toon("nummers")
v.v_nummers.setFocus()
v.speler.play()
wacht(lambda: v.speler.playbackState() == SPEELT)
QTest.keyClick(v.v_nummers, Qt.Key.Key_Space)
klopt(wacht(lambda: v.speler.playbackState() != SPEELT), "spatie: pauze")

# Onthouden: opnieuw starten, dan staat de wachtrij er nog (zonder vanzelf te spelen).
v.speel_lijst(v.bib.albums()[0].nummers, 1)
wacht(lambda: v.speler.position() > 200)
v.speler.pause()
v.zet_shuffle(True)
v.close()
inst = json.loads((THUIS / ".config/bugos/muziek.json").read_text())
klopt(inst["volume"] == 50 and inst["shuffle"] and len(inst["wachtrij"]["items"]) == 3 and inst["positie"] > 0,
      "bij sluiten bewaard: volume, shuffle, wachtrij en waar je was")
v2 = rk.Muziek([])
v2.show()
v2.wacht_op_zoeken()
klopt(v2.wachtrij.huidig is not None and v2.wachtrij.huidig.endswith("2.wav") and v2.volume.waarde == 50
      and v2.k_shuffle.isChecked() and v2.speler.playbackState() != SPEELT and v2.n_titel.toolTip() == "Twee",
      "opnieuw gestart: dezelfde wachtrij, klaar om verder te spelen")
klopt(wacht(lambda: v2.speler.position() > 0), f"en op dezelfde plek in het nummer ({v2.speler.position()} ms)")

# Mappen: een map erbij.
extra = TMP / "Meer muziek"
extra.mkdir()
mm.wav(extra / "x.wav", 1.0, {"TIT2": "Extra nummer"})
gekozen_map.append(str(extra))
v2.map_toevoegen()
v2.wacht_op_zoeken()
klopt(str(extra) in v2.inst["mappen"] and any(n.titel == "Extra nummer" for n in v2.bib.nummers.values()),
      "een map toevoegen: de muziek erin komt erbij")
v2.map_weghalen(str(extra))
v2.wacht_op_zoeken()
klopt(not any(n.titel == "Extra nummer" for n in v2.bib.nummers.values()), "en weer weghalen")
v2.close()

# Zonder muziek: uitleg en een knop naar de map Muziek.
shutil.rmtree(MUZIEK)
v3 = rk.Muziek([])
v3.show()
v3.wacht_op_zoeken()
klopt(v3.stapel.currentWidget() is v3.p_leeg and "Music" in v3.leeg_uitleg.text(), "geen muziek: 'Hier komt je muziek'")
gestart.clear()
v3.k_leeg_open.click()
klopt(gestart == [("bugos-files", str(MUZIEK))] and MUZIEK.is_dir(), "'Map Muziek openen' (en hij wordt gemaakt)")
v3.toon("wachtrij")
klopt(v3.stapel.currentWidget() is v3.p_wachtrij, "de wachtrij kan wel")
v3.close()

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
