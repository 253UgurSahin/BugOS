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
import subprocess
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

import hostile_pictures as hostile  # noqa: E402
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
# B578: an .aac file was read as if it were an mp3, and its length was a made-up number.
_sound = mm.aac(2584)       # a minute
_long = {"whole": _sound, "tag": mm.id3({"TIT2": "Aac"}) + _sound + b"TAG" + b"\0" * 125, "cut": _sound[100:],
         "long": _sound * 5, "mp3": b"\xff\xfb\x90\x64" * 9000, "empty": b""}
_took, _most = {}, mz.MAX_KOP
mz.MAX_KOP = 2_000_000      # of a long recording, not everything is read
for name, data in _long.items():
    (D / f"{name}.aac").write_bytes(data)
    _took[name] = round(mz.lees(D / f"{name}.aac")[0].duur)
mz.MAX_KOP = _most
klopt(_took == {"whole": 60, "tag": 60, "cut": 60, "long": 300, "mp3": 0, "empty": 0},
      f"B578: the length of .aac files, also with a tag, cut out of a stream, and of a long recording ({_took})")
# A file without a frame was walked through byte by byte, and the window stood still for as long as that took. There is a
# limit to what is skipped; a recording that begins in the middle of a frame, or misses a piece, is still counted.
_odd = {"nothing": b"\xff" * mz.MAX_KOP, "piece": _sound[391 * 7 + 50:len(_sound) // 2] + b"\xff" * 9000 + _sound[len(_sound) // 2:],
        "end": _sound + b"\xff" * len(_sound)}
_took, _cpu = {}, 0.0
for name, data in _odd.items():
    (D / f"{name}.aac").write_bytes(data)
    _start = time.thread_time()
    _took[name] = round(mz.lees(D / f"{name}.aac")[0].duur)
    _cpu = max(_cpu, time.thread_time() - _start)
    (D / f"{name}.aac").unlink()
klopt(_took == {"nothing": 0, "piece": 60, "end": 0} and _cpu < 0.8,
      f"B578: a large .aac file without a song in it does not keep Music busy ({_took}, {_cpu:.2f} s)")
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
# B578: Music has the wrong lengths in its memory: only those files are read again. When you play one, it stays right: Qt
# guesses the length of such a file (40 minutes, for a song of four that begins softly).
_index = TMP / "b578.json"
(D / "B578").mkdir()
for name in ("a.aac", "b.wav"):
    (D / "B578" / name).write_bytes(_sound if name == "a.aac" else (D / "g.wav").read_bytes())
_old = mz.Bibliotheek(_index)
_old.bijwerken([D / "B578"])
for n in _old.nummers.values():
    n.duur = 77
_old.bewaar_index()
_index.write_text(_index.read_text().replace(f'{{"versie": {mz.INDEX_VERSIE},', '{"versie": 2,'))
_new = mz.Bibliotheek(_index)
_new.bijwerken([D / "B578"])
_took = [round(_new.nummers[str(D / "B578" / name)].duur) for name in ("a.aac", "b.wav")]
for name in ("a.aac", "b.wav"):
    _new.werk_bij(str(D / "B578" / name), 2400)
_took += [round(_new.nummers[str(D / "B578" / name)].duur) for name in ("a.aac", "b.wav")]
klopt(_took == [60, 77, 60, 2400], f"B578: a wrong length from before is put right, and stays right when you play the song ({_took})")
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
# B582: songs from before the current one are gone, or that one itself: its number in the queue is another one then.
_goes_on = {}
for case, items, order, pos, gone in (("before", "abcde", [0, 1, 2, 3, 4], 3, "ab"), ("itself", "abcde", [0, 1, 2, 3, 4], 2, "abc"),
                                      ("shuffled", "abcde", [4, 2, 0, 1, 3], 2, "ace"), ("twice in it", "abcb", [0, 1, 2, 3], 3, "a"),
                                      ("last", "abc", [0, 1, 2], 2, "c"), ("all", "abc", [0, 1, 2], 1, "abc")):
    w2 = mz.Wachtrij.uit_dict({"items": list(items), "volgorde": order, "pos": pos}, bestaat=lambda p, g=gone: p not in g)
    _goes_on[case] = (w2.huidig, w2.pos, "".join(w2.items[i] for i in w2.komend()))
klopt(_goes_on == {"before": ("d", 1, "e"), "itself": ("d", 0, "e"), "shuffled": ("b", 0, "d"), "twice in it": ("b", 2, ""),
                   "last": ("b", 1, ""), "all": (None, -1, "")},
      f"B582: Music goes on with this song, or with the first after it that is still there ({_goes_on})")
klopt(mz.Wachtrij.uit_dict({"items": ["a"], "volgorde": [5], "pos": 0}).items == [] and
      mz.Wachtrij.uit_dict("onzin").items == [], "een kapot bestand met de wachtrij: gewoon leeg")

# ------------------------------------------------------------------------------------------------ playlists and radio
print("\n== playlists and radio (logic)")
import bugos_music_lists as ml  # noqa: E402

PL = TMP / "pl"
(PL / "sub").mkdir(parents=True)
(PL / "sub" / "a.mp3").write_bytes(b"x")
(PL / "m3u.m3u").write_text("#EXTM3U\n#EXTINF:123,Artist - Song A\nsub/a.mp3\n\n# a comment\n"
                            "file:///muziek/b%20c.flac\nhttp://radio.example/stream.mp3\nC:\\Music\\x.mp3\n"
                            "rtsp://x/y\nsub\\a.mp3\n", encoding="utf-8")
e = ml.read_playlist(PL / "m3u.m3u")
klopt([x.location for x in e] == [str(PL / "sub/a.mp3"), "/muziek/b c.flac", "http://radio.example/stream.mp3",
                                  str(PL / "sub/a.mp3")] and e[0].title == "Artist - Song A" and e[0].duration == 123,
      f"m3u: relative, file://, a stream; Windows paths and rtsp left out ({[x.location for x in e]})")
# B553: a folder whose name begins with '~' is not the home of someone with that name: Music did not open at all.
try:
    e = [x.location for x in ml.parse_m3u("~Favourites/a.mp3\n~/b.mp3\n", PL)]
except RuntimeError as error:
    e = [error]
klopt(e == [str(PL / "~Favourites/a.mp3"), str(Path.home() / "b.mp3")], f"B553: a playlist with a folder '~Favourites' ({e})")
(PL / "oud.m3u").write_bytes("#EXTINF:5,Caf\xe9\nsub/a.mp3\n".encode("latin-1"))
klopt(ml.read_playlist(PL / "oud.m3u")[0].title == "Café", "an old latin-1 .m3u")
# B552: such a list is Windows-1252: with a curly quote, a dash or an ellipsis in the name, the song was not found.
_names = ["Don’t Stop.mp3", "One – Two.mp3", "Wait… what.mp3", "Café.mp3"]
(PL / "winamp.m3u").write_bytes("\r\n".join(_names).encode("cp1252") + b"\r\nodd \x81.mp3\r\n")
_read = [os.path.basename(x.location) for x in ml.read_playlist(PL / "winamp.m3u")]
klopt(_read[:4] == _names and len(_read) == 5, f"B552: an old .m3u from Windows: every name as Windows wrote it ({_read})")
(PL / "radio.pls").write_text("[playlist]\nFile1=https://s.example/live\nTitle1=Live FM\nFile2=sub/a.mp3\n"
                              "Length2=60\nNumberOfEntries=2\n")
e = ml.read_playlist(PL / "radio.pls")
klopt([(x.location, x.title, x.duration) for x in e] == [("https://s.example/live", "Live FM", 0.0),
                                                         (str(PL / "sub/a.mp3"), "", 60.0)], "pls")
klopt(ml.read_playlist(PL / "er-niet.m3u") == [] and ml.is_playlist("x.M3U8") and not ml.is_playlist("x.mp3"),
      "a missing playlist: empty")
ml.write_m3u8(PL / "uit.m3u8", [ml.Entry("/a b/é.mp3", "Zanger - Lied", 61.6), ml.Entry("/c.mp3")])
klopt((PL / "uit.m3u8").read_text() == "#EXTM3U\n#EXTINF:62,Zanger - Lied\n/a b/é.mp3\n/c.mp3\n"
      and [x.location for x in ml.read_playlist(PL / "uit.m3u8")] == ["/a b/é.mp3", "/c.mp3"], "write .m3u8 and read back")
# B551: a line break in a title or in the name of a file (tags have a \r or a U+2028 now and then) made songs that do not exist.
_odd = [ml.Entry(f"/a/one{c}two.mp3", f"Band - One{c}Two", 5.0) for c in "\n\r\u2028\x85\x0b"]
ml.write_m3u8(PL / "odd.m3u8", _odd)
_back = ml.read_playlist(PL / "odd.m3u8", own=True)
klopt([x.location for x in _back] == [x.location for x in _odd] and {x.title for x in _back} == {"Band - One Two"},
      f"B551: a song with a line break in its title or its name is one song in a playlist ({_back})")
klopt([len(ml.parse_m3u(x)) for x in ("/a.mp3\r/b.mp3\r", "/a.mp3\r\n/b.mp3\r\n", "#EXTINF:1,One\u2028Two\n/a.mp3")] == [2, 2, 1]
      and [x.title for x in ml.parse_pls("[playlist]\r\nTitle1=One\u2028File2=/b.mp3\r\nFile1=/a.mp3\r\n")]
      == ["One\u2028File2=/b.mp3"], "and in the playlists of other programs")
# B391: a name can be 255 bytes long, and the temporary name beside it was longer than the name itself.
_long = PL / "long names"
try:
    ml.write_m3u8(_long / ("n" * 250 + ".m3u8"), [ml.Entry("/c.mp3")])
except OSError as e:
    print(e)
klopt([len(p.name) for p in _long.iterdir()] == [255], "B391: a playlist can be saved as a file with a name of 255 bytes")
# B682: saving over a shortcut made a file of the shortcut, and the file that it points to stayed as it was.
_synced, _link = PL / "synced/party.m3u8", PL / "party.m3u8"
_synced.parent.mkdir()
_synced.write_text("old")
_synced.chmod(0o640)
_link.symlink_to("synced/party.m3u8")
ml.write_m3u8(_link, [ml.Entry("/new.mp3")])
_saved = _synced.read_text()
try:
    ml.write_m3u8(_link, [ml.Entry("/\ud800.mp3")])    # (cannot be written)
except ValueError:
    pass
klopt(_link.is_symlink() and os.readlink(_link) == "synced/party.m3u8" and _saved == "#EXTM3U\n/new.mp3\n" == _synced.read_text()
      and _synced.stat().st_mode & 0o777 == 0o640 and [p.name for p in _synced.parent.iterdir()] == ["party.m3u8"]
      and not list(PL.glob(".party*")), f"B682: a playlist saved over a shortcut goes to the file that it points to ({_link.is_symlink()}, {_saved!r})")

lists = ml.Playlists(TMP / "lists")
klopt(lists.names() == [], "no playlists yet")
klopt(lists.create(" Feest  muziek ") == "Feest muziek" and lists.create("Feest muziek", ["/a"]) == "Feest muziek (2)"
      and lists.create("avond") == "avond", "create: spaces cleaned, a second one gets ' (2)'")
klopt(lists.names() == ["avond", "Feest muziek", "Feest muziek (2)"], f"sorted names: {lists.names()}")
for slecht in ("", "  ", "a/b", "..", ".verborgen", "x" * 200):
    try:
        lists.create(slecht)
        klopt(False, f"name {slecht!r}: no error?")
    except ValueError:
        pass
klopt(lists.add("avond", ["/1", "/2", "/3"]) == 3 and lists.load("avond") == ["/1", "/2", "/3"], "add")
klopt(lists.move("avond", 0, 2) == 2 and lists.load("avond") == ["/2", "/3", "/1"], "move")
lists.remove("avond", [1])
klopt(lists.load("avond") == ["/2", "/1"], "remove")
klopt(lists.rename("avond", "Avond") == "Avond" and lists.names()[0] == "Avond", "rename: other capitals")
klopt(lists.rename("Avond", "Feest muziek") == "Feest muziek (3)", "rename onto an existing name: ' (3)'")
# B549: a name that another playlist has, apart from the capitals. The other playlist was gone without a word.
lists.create("Rock", ["/m/1.mp3"]), lists.create("rock", ["/m/2.mp3"])
klopt(lists.rename("rock", "Rock") == "Rock (2)" and lists.load("Rock") == ["/m/1.mp3"]
      and lists.load("Rock (2)") == ["/m/2.mp3"], f"B549: rename 'rock' to 'Rock' while there is a 'Rock': both stay ({lists.names()})")
lists.delete("Rock"), lists.delete("Rock (2)")


class NoCapitals(ml.Playlists):
    """On a drive that does not see capitals (exFAT): every way to write a name finds the file that is there."""

    def path(self, name):
        path = super().path(name)
        return next((p for p in self.folder.iterdir() if p.name.casefold() == path.name.casefold()), path)


usb = NoCapitals(TMP / "exfat")
usb.folder.mkdir()
usb.create("party", ["/m/1.mp3"])
klopt(usb.rename("party", "Party") == "Party" and usb.load("Party") == ["/m/1.mp3"],
      "B549: on a drive that does not see capitals, other capitals are no second playlist: no ' (2)'")
lists.delete("Feest muziek (3)")
klopt("Feest muziek (3)" not in lists.names(), "delete")
# B550: a playlist of your own was cut off at 4 MB (some 34,000 songs), and the next change saved the cut list.
_limit, ml.MAX_PLAYLIST_BYTES = ml.MAX_PLAYLIST_BYTES, 100
_songs = [f"/music/{i}.mp3" for i in range(50)]
lists.create("Everything", _songs)
lists.remove("Everything", [0])
klopt(lists.load("Everything") == _songs[1:] and len(ml.read_playlist(lists.path("Everything"))) < 10,
      f"B550: your own playlist keeps all its songs, however large; only a file from elsewhere has a limit "
      f"({len(lists.load('Everything'))} of 49)")
ml.MAX_PLAYLIST_BYTES = _limit
lists.delete("Everything")

data = [{"name": " Radio  Een ", "url": "http://a/x.pls", "url_resolved": "https://a/stream", "country": "Netherlands",
         "tags": "pop,news,talk,more", "bitrate": 128, "homepage": "https://a.example", "stationuuid": "u1"},
        {"name": "Kapot", "url": "https://b/", "lastcheckok": 0},
        {"name": "Dubbel", "url_resolved": "https://a/stream"},
        {"name": "Geen adres", "url": "ftp://c/"}, "onzin"]
st = ml.stations_from_list(data)
klopt(len(st) == 1 and st[0].name == "Radio Een" and st[0].url == "https://a/stream"
      and st[0].detail == "Netherlands · pop, news, talk · 128 kbit/s",
      f"stations from radio-browser: broken, double and unusable left out ({st})")
klopt(ml.station_from_dict(st[0].to_dict()) == st[0], "a station back from the settings")
# The country in your language; in English, or without the list of countries, what radio-browser.info says.
_iso, _translation = ml.ISO_COUNTRIES, ml.gettext.translation
ml.ISO_COUNTRIES = TMP / "iso_3166-1.json"
ml.ISO_COUNTRIES.write_text('{"3166-1": [{"alpha_2": "NL", "name": "Netherlands"}]}', encoding="utf-8")
ml._iso_countries.cache_clear()
ml.gettext.translation = lambda *_a, **_kw: type("Dutch", (), {"gettext": lambda self, x: "Nederland"})()
klopt(ml.country_name("nl", "The Netherlands", "nl") == "Nederland"
      and ml.country_name("nl", "The Netherlands", "en") == "The Netherlands"
      and ml.country_name("XX", "Nowhere", "nl") == "Nowhere" and ml.country_name("", "Somewhere", "nl") == "Somewhere",
      "a radio station's country in your language")
ml.ISO_COUNTRIES, ml.gettext.translation = _iso, _translation
ml._iso_countries.cache_clear()
gevraagd: list[str] = []


def nep_fetch(url: str) -> bytes:
    gevraagd.append(url)
    if "all.api" in url:
        raise OSError("down")
    return json.dumps(data).encode()


klopt([x.name for x in ml.search_stations("jazz fm", fetcher=nep_fetch)] == ["Radio Een"]
      and "de1.api" in gevraagd[-1] and "name=jazz+fm" in gevraagd[-1] and "hidebroken=true" in gevraagd[-1],
      f"search: the next server when one is down ({gevraagd[-1]})")
ml.search_stations("", "nl", fetcher=nep_fetch)
klopt("countrycode=NL" in gevraagd[-1] and "name=" not in gevraagd[-1], "popular: the country code")
try:
    ml.search_stations("x", fetcher=lambda _u: (_ for _ in ()).throw(OSError("geen internet")))
    klopt(False, "no internet: no error?")
except OSError:
    klopt(True, "no internet: OSError")
klopt(ml.resolve_stream("http://r/x.pls", lambda _u: b"[playlist]\nFile1=http://r/live\n") == "http://r/live"
      and ml.resolve_stream("http://r/live.mp3", nep_fetch) == "http://r/live.mp3"
      and ml.resolve_stream("http://r/hls.m3u8", nep_fetch) == "http://r/hls.m3u8", "resolve a .pls station")
klopt(ml.country_code("nl_NL") == "NL" and ml.country_code("nl-BE") == "BE" and ml.country_code("C") == "",
      "country code from the language setting")

# ------------------------------------------------------------------------------------------------ het venster
print("\n== venster")
lader = importlib.machinery.SourceFileLoader("muziek_app", str(ROOT / "system_files/usr/bin/bugos-muziek"))
spec = importlib.util.spec_from_loader("muziek_app", lader)
rk = importlib.util.module_from_spec(spec)
lader.exec_module(rk)

from PySide6.QtCore import QEventLoop, QMimeData, QPointF, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QAction, QDropEvent  # noqa: E402
from PySide6.QtMultimedia import QMediaPlayer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import bugos_base  # noqa: E402

gestart: list[tuple] = []
rk.start = bugos_base.start = lambda *cmd: gestart.append(cmd) or True
gekozen_map: list[str] = []


# The app asks the BugOS file chooser (bugos_kiezer); here it answers itself.
import bugos_kiezer  # noqa: E402

bugos_kiezer.kies_map = lambda *_a, **_k: gekozen_map.pop(0) if gekozen_map else ""
app = rk.maak_app("bugos-muziek", "bugos-muziek.desktop", ["test"])
SPEELT = QMediaPlayer.PlaybackState.PlayingState


def wacht(voorwaarde, ms: int = 6000) -> bool:
    # A real event loop, like the app's own app.exec(). QTest.qWait holds Python's lock in PySide 6.11 while it waits;
    # Qt's audio thread needs that lock to clean up, and then the two waited for each other for ever.
    eind = time.monotonic() + ms / 1000
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        lus = QEventLoop()
        QTimer.singleShot(20, lus.quit)
        lus.exec()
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
klopt(v.kop_sub["albums"].text().startswith("3 albums · ") and v.k_album_volgorde.nummer() == 1,
      "albums: the count next to the title, A–Z chosen")
v.k_album_volgorde.knoppen[2].click()
klopt([v.v_albums.item(i).text().split("\n")[1] for i in range(3)]
      == sorted(v.v_albums.item(i).text().split("\n")[1] for i in range(3)), "albums by artist")
v.k_album_volgorde.knoppen[1].click()
klopt(v.v_albums.item(0).text() == "Album A\nArtiest A", "back to A–Z")
_eerst = v.albums[0].nummers[0].pad
v.album_tekenaar.speel.emit(0)
klopt(v.wachtrij.huidig == _eerst, "the play button on a cover plays that album")
# With the mouse on a cover: the sign on that button is clear in every theme.
import bugos_ui  # noqa: E402
from painted import mark_on, ringed_rows  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem  # noqa: E402

for _theme in ("", *bugos_ui.CONTRAST_THEMES):
    bugos_ui.zet_thema(False, app, zwart=False, contrast=_theme)
    _opt, _index = QStyleOptionViewItem(), v.v_albums.model().index(0, 0)
    _size = v.album_tekenaar.sizeHint(_opt, _index)
    _opt.rect = QRect(0, 0, _size.width(), _size.height())
    _opt.state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_MouseOver
    _image = QImage(_size, QImage.Format.Format_RGB32)
    _image.fill(0x808080)
    _p = QPainter(_image)
    v.album_tekenaar.paint(_p, _opt, _index)
    _p.end()
    _clear = mark_on(_image, bugos_ui.K["knop_hoofd"], v.album_tekenaar._knop_vak(_opt.rect))
    klopt(_clear >= (6 if _theme else 3.5), f"{_theme or 'light'}: the play sign on a cover is clear ({_clear:.1f}:1)")
bugos_ui.zet_thema(False, app, contrast="")
v.speler.stop()
klopt(wacht(lambda: not v._reading and not any(v._hoes_rij.values())), "hoesjes geladen")
v.open_album(0)
klopt(v.stapel.currentWidget() is v.p_detail and [n.toon_titel for n in v.m_detail.rijen] == ["Drie", "Twee", "Een"]
      and v.d_titel.text() == "Album A" and "3 nummers" in v.d_sub.text(), f"een album: '{v.d_sub.text()}'")
v.d_speel.click()
klopt(wacht(lambda: v.speler.playbackState() == SPEELT) and v.wachtrij.huidig.endswith("Album A/3.wav"),
      "'Afspelen': het eerste nummer van het album speelt")
klopt(v.n_titel.toolTip() == "Drie" and v.windowTitle() == "Drie" and v.m_detail.huidig == v.wachtrij.huidig,
      "onderin en in de titel: wat er speelt")
klopt(wacht(lambda: v.speler.position() > 100), f"de tijd loopt ({v.speler.position()} ms)")
# Vanzelf door naar het volgende nummer.
klopt(wacht(lambda: v.wachtrij.huidig.endswith("Album A/2.wav") and v.speler.playbackState() == SPEELT, 5000),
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

# B556: open the same file again. Qt skips the address it has already, so a song that did not play did nothing at all the
# second time, also when the file was right by then, and a song that was replaced since stayed the old one.
_again = []
for _ in range(2):
    v.melding("")
    v.open_paden([str(kapot)])
    _again.append(wacht(lambda: "kan niet afgespeeld" in v.banner.tekst.text()))
for seconds in (3, 6):           # the copy is complete now, and then another song
    mm.wav(kapot, seconds)
    v.open_paden([str(kapot)])
    _again.append(wacht(lambda: v.speler.position() > 0 and round(v.speler.duration() / 1000) == seconds, 4000))
v.speler.setPosition(4000)
v.speler.pause()
v.open_paden([str(kapot)])
_again.append(wacht(lambda: 0 < v.speler.position() < 3000, 2000))
klopt(_again == [True] * 5,
      f"B556: the same file again: the error again, the complete file, the new file, and from the beginning ({_again})")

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
# B683: Qt drew a red frame around the first song when nothing was chosen, and around a song that you clicked.
wacht(lambda: False, 60)
_framed = [ringed_rows(v.v_nummers)]
QTest.mouseClick(v.v_nummers.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                 v.v_nummers.visualRect(v.m_nummers.index(1, 0)).center())
wacht(lambda: False, 60)
_framed.append(ringed_rows(v.v_nummers))
klopt(_framed == [[], []] and v.v_nummers.currentIndex().row() == 1, f"B683: no frame around a song without the keyboard ({_framed})")


# B555: a list with a chosen row (after a double-click on a song) and a button you clicked kept the space bar for themselves.
def space(widget, before: str = "") -> bool:
    """Does the space bar pause, with the keyboard on this widget?"""
    paused: list[bool] = []
    v.speel_pauze = lambda: paused.append(True)
    QTest.keyClicks(widget, before)
    QTest.keyClick(widget, Qt.Key.Key_Space)
    del v.speel_pauze
    return paused == [True]


v.v_nummers.setCurrentIndex(v.m_nummers.index(0, 1))
_in_list = space(v.v_nummers)
_typing = space(v.v_nummers, "tw")                    # the first letters of a name with a space in it
QTest.mouseClick(v.nav["albums"], Qt.MouseButton.LeftButton)
_clicked = space(v.nav["albums"])
QTest.keyClick(v.nav["albums"], Qt.Key.Key_Tab)       # now with the keyboard: the ring is on the next button
_on = app.focusWidget()
_with_ring = (_on is v.nav["artiesten"], space(_on), v.stapel.currentWidget() is v.p_artiesten)
klopt((_in_list, _clicked, _typing, _with_ring) == (True, True, False, (True, False, True)),
      f"B555: space pauses after a click on a song or a button; it presses a button with the keyboard ring, and it is part of "
      f"a name you type in a list ({_in_list, _clicked, _typing, _with_ring})")
v.toon("nummers")

# Playlists in the window.
klopt(list(v.nav) == ["nummers", "albums", "artiesten", "radio", "lijsten", "wachtrij"]
      and v.nav["wachtrij"].parent() is not v.nav["nummers"].parent(),
      "the sidebar: songs, albums, artists, radio and the playlists; the queue is a button in the player bar")
# The window's own title bar (design step 8): ≡ + "Muziek" over the sidebar, the search field truly centred, the
# window buttons, a hairline; no old top row.
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QMenu, QWidget  # noqa: E402
import bugos_titlebar  # noqa: E402
v.resize(1264, 680)
v.show()
app.processEvents()


def plek(w) -> tuple:
    p = w.mapTo(v, QPoint(0, 0))
    return p.x(), p.y(), w.width(), w.height()


_bar = v.titlebar
_zp = plek(v.zoekveld)
klopt(isinstance(_bar, bugos_titlebar.TitleBar) and plek(_bar) == (0, 0, v.width(), 39) and _bar.line
      and v.k_menu is _bar.menu_button and plek(v.k_menu) == (8, 4, 32, 30) and v.k_menu.menu_ is v.menu
      and _bar.title.text() == "Muziek" and plek(_bar.title)[0] == 48,
      f"title bar: 38 px + hairline, ≡ 32x30 at x=8, 'Muziek' at x=48 ({plek(_bar)}, {plek(v.k_menu)})")
klopt(v.zoekveld is _bar.search and _zp[2:] == (340, 28) and abs(_zp[0] + 170 - v.width() / 2) <= 0.5
      and v.zoekveld.placeholderText() == "Muziek zoeken…",
      f"title bar: the search field 340x28 in the middle of the window ({_zp})")
_knoppen = _bar.window_buttons.buttons()
klopt(len(_knoppen) == 3 and plek(_knoppen[-1])[0] + 44 == v.width() - 6
      and not [w for w in v.findChildren(QWidget) if w.isVisible() and w.objectName() in ("bovenbalk", "appmenu",
                                                                                       "appnaam_klein")],
      "title bar: minimize, maximize, close flush right; the old top row is gone")
v.toon("albums")
QTest.keyClicks(v.zoekveld, "zanger")
klopt(v.stapel.currentWidget() is v.p_nummers and v.m_nummers.rowCount() == 2,
      "typing in the bar's search field shows the songs that match, from another page too")
v.zoekveld.clear()
v.toon("lijsten")
klopt(v.stapel.currentWidget() is v.p_lijsten and v.lists_empty.isVisibleTo(v) and v.v_lijsten.count() == 0,
      "no playlists: an explanation")
antwoorden: list = []
rk.vraag_tekst = lambda *_a, **_k: antwoorden.pop(0) if antwoorden else None
ja_nee: list = []
rk.vraag_ja = lambda *_a, **_k: ja_nee.pop(0) if ja_nee else False
album = v.bib.albums()[0]
paden = [n.pad for n in album.nummers]
antwoorden[:] = ["Mijn lijst"]
klopt(v.new_playlist(paden[:2]) == "Mijn lijst" and v.v_lijsten.count() == 1 and "Mijn lijst" in
      v.v_lijsten.item(0).text() and "2 nummers" in v.v_lijsten.item(0).text(), "a new playlist with two songs")
klopt(v.zij_lijsten.count() == 1 and v.zij_lijsten.item(0).text() == "Mijn lijst"
      and v.kop_sub["lijsten"].text() == "1 afspeellijst", "the new playlist also shows in the sidebar")
pl_bestand = THUIS / ".config/bugos/playlists/Mijn lijst.m3u8"
klopt(pl_bestand.is_file() and "#EXTINF:" in pl_bestand.read_text() and "Artiest A - Drie" in pl_bestand.read_text(),
      "an ordinary .m3u8 file, with 'Artist - Title'")
v.add_to_playlist("Mijn lijst", [paden[2]])
v.open_playlist("Mijn lijst")
klopt(v.stapel.currentWidget() is v.p_detail and v.d_titel.text() == "Mijn lijst" and v.m_detail.rowCount() == 3
      and v.d_meer.isVisibleTo(v) and not v.d_lijst.isVisibleTo(v) and v.nav["lijsten"].isChecked(),
      "open the playlist: three songs, the 'more' button")
v.move_in_playlist(2, -1)
klopt([n.pad for n in v.m_detail.rijen] == [paden[0], paden[2], paden[1]], "move a song up")
v.remove_from_playlist([0])
klopt([n.pad for n in v.m_detail.rijen] == [paden[2], paden[1]] and v.lists.load("Mijn lijst") == [paden[2], paden[1]],
      "remove a song from the playlist")
# A song that is gone stays in the file, but is not shown.
v.lists.add("Mijn lijst", [str(TMP / "weg.mp3")])
v._vul_detail()
klopt(v.m_detail.rowCount() == 2 and "1 niet gevonden" in v.d_sub.text(), f"a missing song: '{v.d_sub.text()}'")
v.d_speel.click()
klopt(wacht(lambda: v.speler.playbackState() == SPEELT) and v.wachtrij.items == [paden[2], paden[1]],
      "play the playlist")
antwoorden[:] = ["Avondlijst"]
v.rename_playlist()
klopt(v.d_titel.text() == "Avondlijst" and v.lists.names() == ["Avondlijst"], "rename the playlist")
# The context menu of a song has 'Add to playlist'.
m = v._playlist_menu([paden[0]])
klopt([a.text() for a in m.actions() if a.text()] == ["Nieuwe afspeellijst…"],
      "the playlist you are looking at is not in its own 'Add to' menu")
v.toon("nummers")
m = v._playlist_menu([paden[0]])
klopt([a.text() for a in m.actions() if a.text()] == ["Avondlijst", "Nieuwe afspeellijst…"], "'Add to playlist' menu")
# B393: an & in a name is an & in the menu too (Qt takes a single one as 'the next letter is the Alt key': 'RB').
v.lists.save("R&B", [paden[0]])
_menus_393 = [v._playlist_menu([paden[0]])]


class Menu393(QMenu):
    def exec(self, *_a) -> None:
        _menus_393.append(self)


_folders_393, v.inst["mappen"], rk.QMenu = v.inst["mappen"], ["/music/Drum & Bass"], Menu393
v._mappen_menu()
v.inst["mappen"], rk.QMenu = _folders_393, QMenu
_seen_393 = [QAction(x.text()).iconText() for m in _menus_393 for x in m.actions()]
klopt("R&B" in _seen_393 and "/music/Drum & Bass" in _seen_393,
      f"B393: a playlist and a folder with an & keep it in the menus ({_seen_393})")
v.lists.delete("R&B")
# The queue as a playlist.
antwoorden[:] = ["Wachtrij van vandaag"]
v.toon("wachtrij")
v.k_queue_save.click()
klopt(v.lists.load("Wachtrij van vandaag") == [v.wachtrij.items[i] for i in v.wachtrij.volgorde],
      "the queue saved as a playlist")
# Export.
doel_export = TMP / "export"


bugos_kiezer.bewaar_als = lambda *_a, **_k: str(doel_export)
v.open_playlist("Avondlijst")
v.export_playlist()
klopt([x.location for x in ml.read_playlist(TMP / "export.m3u8")] == v.lists.load("Avondlijst"),
      "save the playlist as a file elsewhere ('.m3u8' added)")
bugos_kiezer.bewaar_als = lambda *_a, **_k: ""
ja_nee[:] = [False]
v.delete_playlist()
klopt("Avondlijst" in v.lists.names(), "delete: 'Cancel' keeps it")
ja_nee[:] = [True]
v.delete_playlist()
klopt("Avondlijst" not in v.lists.names() and v.stapel.currentWidget() is v.p_lijsten, "delete")
# Double-click an .m3u in Files: its songs play.
(TMP / "los.m3u").write_text(f"{paden[1]}\n{TMP / 'weg.mp3'}\n{paden[0]}\n")
v.tweede_start([str(TMP / "los.m3u")])
klopt(wacht(lambda: v.wachtrij.items == [paden[1], paden[0]]), "open an .m3u from Files: its songs play")

# Radio, with a small web server here as the 'station' (no internet needed).
import http.server  # noqa: E402
import threading  # noqa: E402

STATION = TMP / "station"
STATION.mkdir()
mm.wav(STATION / "live.wav", 20.0, {"TIT2": "Op de radio"})
(STATION / "zender.pls").write_text("[playlist]\nFile1=http://127.0.0.1:{poort}/live.wav\n")


opened: list[str] = []     # every time a listener opens the station


class Stil(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(STATION), **k)

    def do_GET(self):  # noqa: N802
        opened.append(self.path)
        super().do_GET()

    def log_message(self, *_a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stil)
poort = server.server_address[1]
(STATION / "zender.pls").write_text(f"[playlist]\nFile1=http://127.0.0.1:{poort}/live.wav\n")
threading.Thread(target=server.serve_forever, daemon=True).start()
zoekvragen: list = []


def nep_zoek(text, cc=""):
    zoekvragen.append((text, cc))
    if text == "stuk":
        raise OSError("geen internet")
    return [ml.Station("Test FM", f"http://127.0.0.1:{poort}/live.wav", "Netherlands", "pop", bitrate=128,
                       homepage="https://test.example"),
            ml.Station("Pls Radio", f"http://127.0.0.1:{poort}/zender.pls")] if text != "niets" else []


v.search_stations = nep_zoek
v.toon("radio")
v.wait_for_jobs()
klopt(v.stapel.currentWidget() is v.p_radio and zoekvragen[-1] == ("", "NL") and v.v_found.topLevelItemCount() == 2
      and v.found_title.text() == "Populair in Nederland" and not v.v_mine.isVisibleTo(v),
      f"the radio page: popular stations in your country ({zoekvragen[-1]}, '{v.found_title.text()}')")
klopt(v.v_found.topLevelItem(0).text(1) == "Netherlands · pop · 128 kbit/s", "with country, kind and quality")
v.play_station(v.v_found.topLevelItem(0).data(0, rk.DATA))
klopt(wacht(lambda: v.speler.playbackState() == SPEELT and v.speler.position() > 300, 8000)
      and v.radio.name == "Test FM", "a station plays")
klopt(v.n_titel.toolTip() == "Test FM" and v.windowTitle() == "Test FM" and v.tijdbalk.totaal.text() == "Live"
      and not v.k_volgende.isEnabled() and not v.k_shuffle.isEnabled(), "underneath: the station, 'Live', no next")
# What is on now comes in the stream (ICY); a file over http does not carry it, so hand it over here.
from PySide6.QtMultimedia import QMediaMetaData  # noqa: E402

_md = QMediaMetaData()
_md.insert(QMediaMetaData.Key.Title, "Op de radio")
v.speler.metaData = lambda: _md
v._radio_meta()
del v.speler.metaData
klopt(v.radio_title == "Op de radio" and "Op de radio" in v.n_artiest.text(),
      f"what the station says is on now ('{v.radio_title}')")
bezig = v.v_found.topLevelItem(0).font(0).weight() == rk.QFont.Weight.DemiBold
klopt(bezig, "the station that plays is bold in the list")
v.speel_pauze()
klopt(wacht(lambda: v.speler.playbackState() == QMediaPlayer.PlaybackState.StoppedState) and v.speler.source().isEmpty(),
      "pause: the radio stops, and the connection to the station is closed")
_n = len(opened)
v.speel_pauze()
# B025: Qt went on with the old connection: old sound, and 'cannot be reached' once the station had hung up.
klopt(wacht(lambda: v.speler.playbackState() == SPEELT) and wacht(lambda: len(opened) > _n),
      f"and plays again: the station is opened again, so it is live ({len(opened) - _n}x)")
_n = len(opened)
v.play_station(v.radio)
klopt(wacht(lambda: v.speler.playbackState() == SPEELT) and wacht(lambda: len(opened) > _n),
      "the same station chosen again: opened again")
for _naam, _pauze in (("the Pause key", lambda: QTest.keyClick(v, Qt.Key.Key_MediaPause)),
                      ("Pause in the quick menu (MPRIS)", lambda: v.mpris.doe("Pause"))):
    _pauze()
    klopt(wacht(lambda: v.speler.playbackState() == QMediaPlayer.PlaybackState.StoppedState)
          and v.speler.source().isEmpty(), f"{_naam}: the radio stops, a live station cannot wait")
    v.mpris.doe("Play")
    klopt(wacht(lambda: v.speler.playbackState() == SPEELT), f"after {_naam}: Play starts the station again")
v.keep_station(v.radio)
klopt(v.is_mine(v.radio) and v.v_mine.topLevelItemCount() == 1 and v.v_found.topLevelItemCount() == 1
      and v.v_mine.isVisibleTo(v), "keep it in My stations")
# A .pls station: first the address inside.
v.play_station(v.v_found.topLevelItem(0).data(0, rk.DATA))
klopt(wacht(lambda: v.speler.playbackState() == SPEELT, 8000) and v.speler.source().toString().endswith("/live.wav"),
      f"a .pls station: the stream in it plays ({v.speler.source().toString()})")
# A station that is not there.
v.play_station(ml.Station("Weg FM", "http://127.0.0.1:1/live.mp3"))
klopt(wacht(lambda: "niet te bereiken" in v.banner.tekst.text(), 8000) and v.radio.name == "Weg FM"
      and v.wachtrij.items == [paden[1], paden[0]], "a station that cannot be reached: a message, the queue untouched")
# Search.
v.radio_search.setText("niets")
v.radio_search.returnPressed.emit()
v.wait_for_jobs()
klopt(v.v_found.topLevelItemCount() == 0 and "Niets gevonden" in v.radio_status.text()
      and "'niets'" in v.found_title.text(), "search: nothing found")
v.radio_search.setText("stuk")
v.radio_search.returnPressed.emit()
v.wait_for_jobs()
klopt("internet" in v.radio_status.text(), f"no internet: '{v.radio_status.text()}'")
# Add a station by its address.
antwoorden[:] = ["geen adres"]
v.add_station()
klopt(len(v.stations) == 1 and "geen internetadres" in v.banner.tekst.text(), "add a station: not an address")
antwoorden[:] = [f"http://127.0.0.1:{poort}/live.wav?eigen=1"]
v.add_station()
klopt(len(v.stations) == 2 and v.stations[1].name == "127.0.0.1" and v.radio is v.stations[1],
      "add a station by its address: kept and playing")
antwoorden[:] = ["Mijn eigen zender"]
v.rename_station(v.stations[1])
klopt(v.stations[1].name == "Mijn eigen zender" and v.n_titel.toolTip() == "Mijn eigen zender", "rename a station")
# Back to the queue: the radio stops.
v.speel_lijst(album.nummers, 0)
klopt(v.radio is None and wacht(lambda: v.speler.playbackState() == SPEELT) and v.tijdbalk.totaal.text() != "Live"
      and v.k_volgende.isEnabled(), "play a song: the radio stops, the time bar is back")
v.forget_station(v.stations[1])
klopt([x.name for x in v.stations] == ["Test FM"], "remove from My stations")
# A .pls file with only a stream, from Files: plays as a station.
v.tweede_start([str(STATION / "zender.pls")])
klopt(v.radio is not None and v.radio.name == "zender" and v.stapel.currentWidget() is v.p_radio
      and wacht(lambda: v.speler.playbackState() == SPEELT, 8000), "open a .pls with a stream: plays as radio")
v.speel_lijst(album.nummers, 0)
server.shutdown()

# Onthouden: opnieuw starten, dan staat de wachtrij er nog (zonder vanzelf te spelen).
v.speel_lijst(v.bib.albums()[0].nummers, 1)
wacht(lambda: v.speler.position() > 200)
v.speler.pause()
v.zet_shuffle(True)
v.close()
inst = json.loads((THUIS / ".config/bugos/muziek.json").read_text())
klopt(inst["volume"] == 50 and inst["shuffle"] and len(inst["wachtrij"]["items"]) == 3 and inst["positie"] > 0,
      "bij sluiten bewaard: volume, shuffle, wachtrij en waar je was")
klopt([d["name"] for d in inst["radio"]] == ["Test FM"], "and My stations")
v2 = rk.Muziek([])
v2.show()
v2.wacht_op_zoeken()
klopt(v2.wachtrij.huidig is not None and v2.wachtrij.huidig.endswith("2.wav") and v2.volume.waarde == 50
      and v2.k_shuffle.isChecked() and v2.speler.playbackState() != SPEELT and v2.n_titel.toolTip() == "Twee",
      "opnieuw gestart: dezelfde wachtrij, klaar om verder te spelen")
klopt(wacht(lambda: v2.speler.position() > 0), f"en op dezelfde plek in het nummer ({v2.speler.position()} ms)")
klopt([x.name for x in v2.stations] == ["Test FM"] and v2.radio is None, "My stations are back; no radio on its own")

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

# ------------------------------------------------------------------------- in a process of its own
# For bugs that end or freeze the whole program: they must not take this test along. The app is there as `rk`.
OWN = f"""
import importlib.machinery, importlib.util, os, sys, threading, time
from pathlib import Path
sys.path[:0] = [{str(ROOT / "system_files/usr/lib/bugos/python")!r}, {str(ROOT / "tools")!r}]
import muziek_maker as mm
import bugos_muziek as mz
loader = importlib.machinery.SourceFileLoader("muziek_app", {str(ROOT / "system_files/usr/bin/bugos-muziek")!r})
rk = importlib.util.module_from_spec(importlib.util.spec_from_loader("muziek_app", loader))
loader.exec_module(rk)
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtMultimedia import QMediaPlayer
MUSIC, MORE = Path.home() / "Music", Path.home() / "More"
MUSIC.mkdir(), MORE.mkdir()
app = rk.maak_app("bugos-muziek", "bugos-muziek.desktop", ["test"])

def wait(until, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        loop = QEventLoop()
        QTimer.singleShot(20, loop.quit)
        loop.exec()
    return until()

# Does this, and gives the seconds that the window waited for something, such as a drive. On a busy computer it waits for the
# processor too, and that says nothing about the program: the kernel counts what it got and what it waited for, in nanoseconds.
def waited(what):
    def busy():
        try:
            return sum(map(int, open("/proc/thread-self/schedstat").read().split()[:2])) / 1e9
        except OSError:      # a kernel that does not count this
            return time.thread_time()
    begin = time.monotonic() - busy()
    what()
    return time.monotonic() - busy() - begin
"""


def own_process(body: str, seconds: int = 60, **extra: str) -> tuple[int, str]:
    """(exit code, output) of this piece of test; the exit code is -1 when it took too long. extra: for its environment."""
    home = Path(tempfile.mkdtemp(prefix="own-", dir=TMP))
    env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_CACHE_HOME": str(home / ".cache"), **extra}
    try:
        r = subprocess.run([sys.executable, "-c", OWN + body], env=env, capture_output=True, text=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        return -1, "it took too long"
    return r.returncode, r.stdout.strip() or r.stderr.strip()[-300:]


# B537: 'Add folder' while Music is still looking for music. The search that ran was thrown away together with the new
# one, and Qt ended the program.
_code, _out = own_process("""
mm.wav(MUSIC / "a.wav", 0.1, {"TIT2": "One"})
mm.wav(MORE / "b.wav", 0.1, {"TIT2": "Two"})
real, back, went_on = mz.Bibliotheek.bijwerken, threading.Event(), []
def slow(self, *a, **k):
    went_on.append(back.wait(10))    # a large collection: it takes until the window is back, or gives up on that
    return real(self, *a, **k)
mz.Bibliotheek.bijwerken = slow
w = rk.Muziek([])
w.show()
wait(lambda: False, 0.1)
w.map_toevoegen(str(MORE))
back.set()
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 2)
print(w.zoeker is None, sorted(n.toon_titel for n in w.m_nummers.rijen), all(went_on), flush=True)
w.close()
os._exit(0)
""")
klopt((_code, _out) == (0, "True ['One', 'Two'] True"),
      f"B537: a folder added while Music looks for music: both are there, and the window never waits ({_code}, {_out})")

# B548: one song whose file name is not UTF-8 ('café.wav' from an old Windows disk or a zip). Writing it down failed, so the
# library, the settings and the queue were never saved, and in the image the window froze seconds after every start.
_code, _out = own_process("""
mm.wav(MUSIC / "good.wav", 0.1, {"TIT2": "Good"})
os.link(MUSIC / "good.wav", os.fsencode(str(MUSIC)) + b"/caf\\xe9.wav")
os.link(MUSIC / "good.wav", MUSIC / "café.wav")
rk.PLAYLISTS.mkdir(parents=True)
os.close(os.open(os.fsencode(str(rk.PLAYLISTS)) + b"/F\\xeate.m3u8", os.O_CREAT | os.O_WRONLY))
w = rk.Muziek([])
w.show()
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 3)
songs = sorted(n.pad for n in w.bib.alle())
print("library", rk.index_pad().exists(), end=" ")
w.voeg_toe(songs)
w.lists.create("Mix", songs)
w.lists.add("Mix", songs[:1])
print("playlist", w.lists.load("Mix") == [*songs, songs[0]], end=" ")
w.mpris.actief = True
print("cover", w._mpris_hoes_maak(songs[1]) == "", end=" ")
w.close()
w = rk.Muziek([])
print("queue", w.wachtrij.items == songs, "library", sorted(n.pad for n in w.bib.alle()) == songs, flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "library True playlist True cover True queue True library True"),
      f"B548: a song whose name is not UTF-8: the library, the queue and playlists are kept with it ({_code}, {_out})")

# B538: Music goes on where you were, but only with that song. A song you open from Files started at that place too.
_code, _out = own_process("""
mm.wav(MUSIC / "book.wav", 30, {"TIT2": "Audio book"})
mm.wav(MORE / "song.wav", 30, {"TIT2": "Another song"})
rk.CONFIG.mkdir(parents=True)
saved = {"positie": 20000, "wachtrij": {"items": [str(MUSIC / "book.wav")], "volgorde": [0], "pos": 0}}
def start(*args, then=None):
    mz.bewaar_json(rk.INSTELLINGEN, saved)
    w = rk.Muziek([str(a) for a in args])
    if then:
        then(w)
    wait(lambda: w.speler.position() > 0)
    at = w.speler.position()
    w.speler.stop()
    wait(lambda: w.zoeker is None)
    return "end" if at >= 20000 else "start" if at < 5000 else at
print(start(), start(MORE / "song.wav"), start(MUSIC / "book.wav"),
      start(then=lambda w: w.speel_lijst([w.nummer(str(MORE / "song.wav"))])), flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "end start start start"),
      f"B538: a song from Files, or another one you choose, starts at its beginning ({_code}, {_out})")

# B554: the disk is full. 'Remove from playlist' and 'Move down' did nothing without a word, and 'Keep in My stations' said
# that it worked while nothing was saved.
_code, _out = own_process("""
import resource
for i in range(3):
    mm.wav(MUSIC / f"{i}.wav", 0.1, {"TIT2": f"Song {i}"})
songs = [str(MUSIC / f"{i}.wav") for i in range(3)]
w = rk.Muziek([])
w.show()
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 3)
w.lists.create("Party", songs, w._titles)
w.stations = [rk.ml.Station("Old", "https://example.org/old")]
w.bewaar()
w.open_playlist("Party")
rk.vraag_tekst = lambda *a, **k: "New name"
rk.vraag_ja = lambda *a, **k: True
station = rk.ml.Station("One", "https://example.org/one")
said = []
_, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
resource.setrlimit(resource.RLIMIT_FSIZE, (0, hard))
for do in (lambda: w.remove_from_playlist([0]), lambda: w.move_in_playlist(0, 1), lambda: w.keep_station(station),
           lambda: w.rename_station(station), lambda: w.forget_station(station), lambda: w.map_toevoegen(str(MORE)),
           lambda: w.map_weghalen(str(MORE))):
    w.melding("")
    do()
    said.append((w.banner.tekst.text(), w.banner_rand.isVisible()))
resource.setrlimit(resource.RLIMIT_FSIZE, (hard, hard))
print([said.count(("De afspeellijst kon niet bewaard worden.", True)), said.count(("De wijziging kon niet bewaard worden.", True))],
      len(w.lists.load("Party")), [p.name for p in w.lists.folder.iterdir()], end=" ")     # (B573: nothing is left behind)
w.melding("")
w.keep_station(station)
print(w.banner.tekst.text(), flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "[2, 5] 3 ['Party.m3u8'] 'New name' staat nu bij Mijn zenders."),
      f"B554: what cannot be saved is said, for a playlist, a station and a folder ({_code}, {_out})")

# B566: a network drive that is off does not answer at all: whoever looks at a file on it waits for ever. A pipe without a
# writer does that to Qt, and here to Python. The window has to work, and Music has to end when you close it.
_code, _out = own_process("""
from PySide6.QtGui import QImage
cover = QImage(20, 20, QImage.Format.Format_RGB32)
cover.fill(0xff2040)
far, loose = MORE / "far.wav", Path.home() / "loose.wav"
for path, title, album in (MUSIC / "good.wav", "Good", "Here"), (far, "Far", "There"), (loose, "Loose", ""):
    mm.wav(path, 60, {"TIT2": title, "TALB": album})
    cover.save(str(path.parent / "cover.png"))
w = rk.Muziek([])
w.show()
w.map_toevoegen(str(MORE))
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 2)
w.lists.create("Party", [str(far), str(loose), str(MUSIC / "good.wav")], w._titles)
w.speel_lijst([w.nummer(str(p)) for p in (far, loose)], 0)
print(wait(lambda: w.speler.position() > 0), end=" ")
w.close()
for p in (far, loose):
    p.unlink()
    os.mkfifo(p)

def silent(real):
    def ask(path, *a, **k):
        if not isinstance(path, int) and os.fspath(path).startswith((str(MORE), str(loose))):
            threading.Event().wait()
        return real(path, *a, **k)
    return ask
import builtins, io
for name in ("stat", "lstat", "scandir", "listdir", "open"):
    setattr(os, name, silent(getattr(os, name)))
builtins.open = io.open = silent(open)

slow = []
def do(name, what):
    seconds = waited(what)
    if seconds > 1:
        slow.append((name, seconds))

def start():
    global w
    w = rk.Muziek([])
    w.show()
do("start", start)
wait(lambda: False, 0.5)
print(w.n_titel.toolTip(), w.v_wachtrij.count(), end=" ")
do("play", w.speel_pauze)
do("next", w.volgende)
do("playlists", lambda: w.toon("lijsten"))
do("playlist", lambda: w.open_playlist("Party"))
do("album", lambda: w.open_album(next(i for i, a in enumerate(w.albums) if a.naam == "There")))
do("remove", lambda: w.map_weghalen(str(MORE)))
do("radio", lambda: w.play_station(rk.ml.Station("Radio", "http://127.0.0.1:9/")))
do("a good song", lambda: w.speel_lijst([w.nummer(str(MUSIC / "good.wav"))], 0))
print(wait(lambda: w.speler.position() > 0, 5), wait(lambda: w.hoezen.get(str(MUSIC / "good.wav")), 5) is not None, slow,
      flush=True)
QTimer.singleShot(100, w.close)
sys.exit(rk.uitvoeren(app, w))
""", 40)
klopt((_code, _out) == (0, "True Far 2 True True []"),
      f"B566: the music is on a network drive that does not answer: the window of Music works ({_code}, {_out})")

# B725: a song from Files, on such a drive. Music looked at the file before it had a window, so there was never a window.
_code, _out = own_process("""
import errno
from fake_silent_drive import SilentDrive
nas, good = Path.home() / "nas", str(MUSIC / "good.wav")
one, album = str(nas / "one.wav"), str(nas / "Album")
for path, title in (one, "One"), (album + "/two.wav", "Two"), (nas / "new.wav", "New"), (good, "Good"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    mm.wav(Path(path), 60, {"TIT2": title})
drive = SilentDrive(nas, Path.home() / "proc")
drive.start()
drive.mount()
w = None

def start():
    global w
    w = rk.Muziek([one])
    w.show()

def off():
    drive.questions.clear()
    drive.on.clear()

def told():
    return "bereikbaar" in w.banner.tekst.text() and w.banner_rand.isVisible()

def plays(path):
    return wait(lambda: w.wachtrij.huidig == path and w.speler.position() > 0, 5)

off()
print(waited(start) < 1, w.n_titel.toolTip() == "" and not told(), w.stapel.currentWidget() is w.p_nummers or w.stapel.currentWidget() is w.p_leeg,
      drive.questions)
w._asked_klok.start(100)
print(wait(told, 3), drive.questions)
drive.on.set()
print(plays(one), w.stapel.currentWidget() is w.p_wachtrij)

off()                                           # what you choose meanwhile is what you want
w.tweede_start([album])
print(plays(one), end=" ")
w.speel_lijst([w.nummer(good)], 0)
drive.on.set()
wait(lambda: False, 0.5)
print(plays(good), w.wachtrij.items == [good])

w.lists.create("Party", [str(nas / "new.wav")])   # a playlist with a song that Music does not know yet
off()
w.add_to_playlist("Party", [good])
print(w.lists.load("Party") == [str(nas / "new.wav"), good], drive.questions)
drive.on.set()

drive.error = errno.EHOSTDOWN                   # it says itself that it is gone: not "There is no music in there."
w.melding("")
w.tweede_start([one])
print(wait(told, 3))
drive.error = 0
off()
w.tweede_start([album])
QTimer.singleShot(300, w.close)
sys.exit(rk.uitvoeren(app, w))
""", 40)
klopt((_code, _out.split("\n")) == (0, ["True True True []", "True []", "True True", "True True True", "True []", "True"]),
      f"B725: a song on a drive that does not answer: Music opens, says so, and plays it when the drive answers, unless you chose "
      f"something else ({_code}, {_out!r})")

# B706: 'Open Music folder' when that folder is on such a drive. It is made when it is not there yet, and that takes for ever too.
_code, _out = own_process("""
import bugos_base
w = rk.Muziek([])
w.show()
wait(lambda: w.zoeker is None)
opened, there = [], threading.Event()
bugos_base.start_process = lambda *what: opened.append(what) or True
Path.mkdir = lambda *a, **k: there.wait()
print(waited(w.k_leeg_open.click) < 1, opened == [("bugos-files", str(rk.muziekmap()))], flush=True)
os._exit(0)
""", 40)
klopt((_code, _out) == (0, "True True"), f"B706: with a drive that does not answer the button that opens your folder works ({_code}, {_out})")

# B667: the drive stops answering while a song plays from it. At the next song, at the radio and at the end Qt waited for that
# drive, for good, and the window with it. A pipe with only the first seconds of the song does that to Qt, and `there` to Python
# (that reads the whole song: what it takes from the pipe, Qt does not get).
_code, _out = own_process("""
import builtins, fcntl, io, json
from PySide6.QtCore import QThread
from PySide6.QtMultimedia import QAudioOutput
there, whole, open_it = threading.Event(), {}, os.open

def silent(real):
    def ask(path, *a, **k):
        if not isinstance(path, int) and os.fspath(path).startswith(str(MORE)):
            there.wait()
            path = whole.get(os.fspath(path), path)
        return real(path, *a, **k)
    return ask
for name in ("stat", "lstat", "scandir", "listdir", "open"):
    setattr(os, name, silent(getattr(os, name)))
builtins.open = io.open = silent(open)
there.set()

def plays_half(song):
    whole[song] = song.replace("More", "Whole")
    os.rename(song, whole[song])
    os.mkfifo(song)
    pipe = open_it(song, os.O_RDWR)
    fcntl.fcntl(pipe, fcntl.F_SETPIPE_SZ, 1 << 18)
    os.write(pipe, open(song, "rb").read(72_000))           # 4.5 seconds
    w.speel_lijst([w.nummer(p) for p in (song, two, three, good)], 0)
    print(wait(lambda: w.speler.position() > 1000), end=" ")
    there.clear()
    return pipe
MORE.with_name("Whole").mkdir()
good, one, two, three, four = (str(p) for p in (MUSIC / "Good.wav", *(MORE / f"{n}.wav" for n in ("One", "Two", "Three", "Four"))))
for song in (good, one, two, three, four):
    mm.wav(Path(song), 60, {"TIT2": Path(song).stem})
w = rk.Muziek([])
w.show()
w.map_toevoegen(str(MORE))
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 5)
w.speler._still.setInterval(300)      # (that long without anything new, and it says so)
pipe = plays_half(one)
print(wait(lambda: w.banner_rand.isVisible()), w.banner.tekst.text() == "De nummers zijn niet bereikbaar. Controleer of de schijf is "
      "aangesloten.", end=" ")
slow = []
for _ in range(3):                    # two more songs on that drive, and then the good one
    slow.append(waited(w.volgende) > 1)
    wait(lambda: False, 0.3)
print(slow, wait(lambda: w.speler.position() > 200), Path(w.speler.source().toLocalFile()).stem, w.mpris.positie() > 200)
print(len(w.speler.aside), [p.audioOutput() for p in w.speler.aside], len(w.findChildren(QAudioOutput)), end=" ")
there.set()
os.close(pipe)                        # (the drive answers, and the song ends there)
print(wait(lambda: not w.speler.aside), w.speler.playbackState().name, wait(lambda: len(w.findChildren(QMediaPlayer)) == 1))

pipe = plays_half(four)                # and once more, and now Music closes
w.zoek_muziek()                       # (it looks for songs there too)
order, leave, stop = [], os._exit, QThread.wait
def wait_for(thread, *a):
    order.append("window " + ("there" if w.isVisible() else "away"))
    return stop(thread, 100)
rk.QThread.wait = wait_for
w._een_server = type("Name", (), dict(close=lambda self: order.append("name")))()
w.mpris.stop = lambda: order.append("media keys")
def the_end(code):
    saved = json.loads(rk.INSTELLINGEN.read_text())
    print(sorted(set(order[:2])), order[2], saved["positie"] > 0, saved["wachtrij"]["items"][0] == four, flush=True)
    leave(code)
os._exit = the_end
QTimer.singleShot(100, w.close)
sys.exit(rk.uitvoeren(app, w))
""", 60)
klopt(_code == 0 and _out.split("\n") == [
          "True True True [False, False, False] True Good True", "1 [None] 1 True PlayingState True",
          "True ['media keys', 'name'] window away True True"],
      f"B667: the drive stops answering while a song plays: Music says so and goes on with the next song, and closes ({_code}, {_out!r})")

# B567: the drive with your music is pulled out. Music ran through the whole queue, with a message for every song, and Play did
# nothing when the drive was back. A drive that is away leaves no folder, or an empty one (a mount point).
_code, _out = own_process("""
for i in range(40):
    mm.wav(MORE / f"{i:02}.wav", 0.3, {"TIT2": f"Song {i}"})
mm.wav(MUSIC / "here.wav", 0.3, {"TIT2": "Here"})
away = MORE.with_name("away")
w = rk.Muziek([])
w.show()
w.map_toevoegen(str(MORE))
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 41)
said, tell = [], w.melding
w.melding = lambda text, *a: (said.append(text), tell(text, *a))
P = QMediaPlayer.PlaybackState
for empty in (False, True):
    w.speel_lijst([w.nummer(str(p)) for p in sorted(MORE.iterdir())], 0)
    wait(lambda: w.wachtrij.pos == 2)
    del said[:]
    MORE.rename(away)
    if empty:
        MORE.mkdir()
        w._fout(None, "Input/output error")     # Qt was reading this song
    wait(lambda: said)
    wait(lambda: False, 1)
    place = w.wachtrij.pos
    if empty:
        MORE.rmdir()
    away.rename(MORE)
    w.speel_pauze()
    print(place < 6, said, w.wachtrij.pos == place and wait(lambda: w.speler.playbackState() == P.PlayingState), end=" ")
del said[:]
(MORE / "00.wav").unlink()          # only this song is gone: the next one
w.speel_lijst([w.nummer(str(MORE / "00.wav")), w.nummer(str(MUSIC / "here.wav"))], 0)
print(wait(lambda: w.speler.playbackState() == P.PlayingState) and w.wachtrij.pos, said, end=" ")
del said[:]
import threading
gives_up = threading.Event()        # a network drive that does not answer: said after a while, and not again when it gives up
rk.sp.within_reach = lambda *_a: not gives_up.wait(20)
w._reach_klok.setInterval(200)
w.speel_lijst([w.nummer(str(MUSIC / "here.wav"))], 0)
wait(lambda: said, 3)
gives_up.set()
print(wait(lambda: w._opening is None, 3), said, flush=True)
os._exit(0)
""")
_told = "['De nummers zijn niet bereikbaar. Controleer of de schijf is aangesloten.']"
klopt((_code, _out) == (0, f"True {_told} True True {_told} True 1 [\"'Song 0' kan niet afgespeeld worden.\"] True {_told}"),
      f"B567: the drive with the music is pulled out: said once, and Music stays at the song ({_code}, {_out})")

# B570: another place in the song, without a mouse.
_code, _out = own_process("""
import screen_reader
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
mm.wav(MUSIC / "song.wav", 60, {"TIT2": "Song"})
w = rk.Muziek([])
w.show()
w.activateWindow()
w.speel_lijst([w.nummer(str(MUSIC / "song.wav"))], 0)
wait(lambda: w.speler.position() > 100)
w.speler.pause()
bar, places, said = w.tijdbalk.schuif, [], []
for _ in range(60):
    if app.focusWidget() is not bar:
        QTest.keyClick(app.focusWidget() or w, Qt.Key.Key_Tab)
for key in (Qt.Key.Key_Right, Qt.Key.Key_PageUp, Qt.Key.Key_Left, Qt.Key.Key_Home):
    QTest.keyClick(app.focusWidget(), key)
    wait(lambda: False, 0.2)
    places.append(round(w.speler.position() / 1000))
    said.append(QAccessible.queryAccessibleInterface(bar).valueInterface().currentValue())
w.speler.play()
wait(lambda: w.speler.position() > 200)
with screen_reader.heard() as events:
    wait(lambda: False, 1.5)
print(app.focusWidget() is bar, places, said, 1 <= sum(kind == "ValueChanged" for kind, _name in events) <= 2, flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "True [5, 35, 30, 0] [5, 35, 30, 0] True"),
      f"B570: Tab goes to the position in the song, the arrow keys and Page Up change it, and a screen reader hears it in "
      f"seconds, once a second ({_code}, {_out})")

# B565: the first search of a large collection, on a slow drive. Music stayed empty until it was ready, and when you closed
# Music before that, it began from zero the next time.
_code, _out = own_process("""
for i in range(250):
    mm.wav(MUSIC / f"{i:03}.wav", 0.02, {"TIT2": f"Song {i}", "TALB": f"Album {i // 10}"})
real, read = mz.lees, []
def slow(path, met_hoes=False):
    time.sleep(0.01)
    read.extend([] if met_hoes else [path])     # (with a cover: for an album in the window)
    return real(path, met_hoes)
mz.lees = slow
w = rk.Muziek([])
w.show()
shown = wait(lambda: w.m_nummers.rowCount() or w.zoeker is None) and w.zoeker is not None and w.m_nummers.rowCount()
w.close()
first = len(read)
w = rk.Muziek([])
known = len(w.bib.nummers)
wait(lambda: w.zoeker is None)
print(0 < shown < 250, w.v_albums.count(), 0 < first < 250 and known == first, len(read), flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "True 25 True 250"),
      f"B565: a long search shows the songs as they are found, and goes on where it stopped ({_code}, {_out})")

# B636: Music could stand still for good the first time that a song stopped. Qt's thread for the sound then needed Python,
# while the window had Python and waited for Qt. That goes wrong about once in 100 times in the image, and never here. What is
# always there to see: a thread that needs Python gets a number from it.
_code, _out = own_process("""
import ctypes
api, own, start = ctypes.pythonapi, [], threading.Thread.start
api.PyThreadState_Get.restype = ctypes.c_void_p
api.PyThreadState_GetID.argtypes, api.PyThreadState_GetID.restype = [ctypes.c_void_p], ctypes.c_uint64
threading.Thread.start = lambda self: (own.append(self), start(self))[1]

def foreign():      # how many threads have needed Python so far, without the ones that Python started
    number = []
    t = threading.Thread(target=lambda: number.append(api.PyThreadState_GetID(api.PyThreadState_Get())))
    t.start()
    t.join()
    return number[0] - len(own)

def sounds():       # is the thread for the sound there?
    names = []
    for p in Path("/proc/self/task").glob("*/comm"):
        try:
            names.append(p.read_text())
        except OSError:
            pass
    return any("::Audio" in name for name in names)

mm.wav(MUSIC / "song.wav", 60, {"TIT2": "Song"})
w = rk.Muziek([])
w.show()
wait(lambda: w.zoeker is None and w.m_nummers.rowCount())
w.speel_lijst([w.nummer(str(MUSIC / "song.wav"))], 0)
wait(lambda: w.speler.position() > 0)
before = foreign()
print(sounds(), end=" ")
w.speler.stop()
wait(lambda: not sounds())
print(sounds(), foreign() - before, flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "True False 0"),
      f"B636: when a song stops, Qt's thread for the sound does not need Python ({_code}, {_out})")

# B658: with Large text the big Play button was a black square.
_code, _out = own_process("""
import bugos_ui
from painted import is_pill
bugos_ui.SCHAAL = 1.2
w = rk.Muziek([])
w.show()
wait(lambda: False, 0.1)
print(w.k_speel.width(), w.k_speel.height(), is_pill(w, w.k_speel), flush=True)
w.close()
os._exit(0)
""")
klopt((_code, _out) == (0, "43 43 True"), f"B658: with Large text the big Play button is round too ({_code}, {_out})")

# B582: closed in the middle of a song that is gone now: the next one starts at its beginning.
_code, _out = own_process("""
songs = [MUSIC / f"{i}.wav" for i in range(1, 6)]
for i, p in enumerate(songs, 1):
    mm.wav(p, 60, {"TIT2": f"Song {i}"})
w = rk.Muziek([])
w.show()
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 5)
for gone in ([0, 1], [2]):          # songs before it; and then the song itself
    w.speel_lijst([w.nummer(str(p)) for p in songs if p.exists()], [p for p in songs if p.exists()].index(songs[2]))
    wait(lambda: w.speler.position() > 0)
    w.speler.setPosition(30_000)
    wait(lambda: w.speler.position() >= 30_000)
    w.close()
    for i in gone:
        songs[i].unlink()
    w = rk.Muziek([])
    w.show()
    wait(lambda: w.speler.mediaStatus() == QMediaPlayer.MediaStatus.LoadedMedia, 5)
    w.speel_pauze()
    wait(lambda: w.speler.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
    wait(lambda: False, 0.5)
    print(w.nummer(w.wachtrij.huidig).toon_titel, "in the middle" if w.speler.position() >= 30_000 else "at the beginning", end="; ")
print(flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "Song 3 in the middle; Song 4 at the beginning;"),
      f"B582: the song that is still there goes on, the one after a song that is gone starts at its beginning ({_code}, {_out})")

# B637: Qt looks at what is in a cover: a drawing in a song can keep a processor busy for good.
klopt(rk.small_cover(hostile.svg(1), 48) is None and rk.small_cover(hostile.jpeg(300, 640), 48) is None
      and QImage.fromData(rk.small_cover(hostile.jpeg(3, 640), 48)).width() == 48, "B637: the cover of an album is a photo, and not a drawing or a slow one")

# B581: at 150% a cover was made for 100% and then enlarged, so it was blurred, and the note of an album without a cover was
# far from its middle. Here a cover has black and white lines, each one pixel of the screen wide.
_code, _out = own_process("""
from PySide6.QtCore import QBuffer, QEvent, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

def sharp(picture, x, y):
    row = [picture.pixelColor(x + i, y).lightness() for i in range(20)]
    return max(row) - min(row) > 150

wide = rk.HOES * 3 // 2
striped = QImage(wide, wide, QImage.Format.Format_RGB32)
for x in range(wide):
    for y in range(wide):
        striped.setPixel(x, y, 0xFFFFFFFF if x % 2 else 0xFF000000)
buffer = QBuffer()
buffer.open(QIODevice.OpenModeFlag.WriteOnly)
striped.save(buffer, "PNG")
mm.mp3(MUSIC / "1.mp3", 100, {"TIT2": "One", "TPE1": "A", "TALB": "A"}, buffer.data().data())
mm.wav(MUSIC / "2.wav", 10, {"TIT2": "Two", "TPE1": "B", "TALB": "B"})
w = rk.Muziek([])
w.resize(900, 600)
w.show()
w.toon("albums")
wait(lambda: w.zoeker is None and w.v_albums.count() == 2 and str(MUSIC / "1.mp3") in w.hoezen and not w._reading)
page = w.v_albums.viewport().grab().toImage()
print(w.devicePixelRatioF(), end=" ")
for i in range(2):
    r = w.v_albums.visualItemRect(w.v_albums.item(i))
    left, top = int(1.5 * (r.x() + (r.width() - rk.HOES) // 2)), int(1.5 * (r.y() + 4))
    if i == 0:
        print("sharp" if sharp(page, left + wide // 2, top + wide // 2) else "blurred", end=" ")
        continue
    ground = page.pixelColor(left + 20, top + 20)
    ink = [(x, y) for x in range(6, wide - 6) for y in range(6, wide - 6) if page.pixelColor(left + x, top + y) != ground]
    off = [(min(n) + max(n)) / 2 - wide / 2 for n in zip(*ink)]
    print("note in the middle" if ink and max(map(abs, off)) < 5 else f"note off by {off}", end=" ")
w.open_album(0)
w.speel_lijst(w.m_detail.rijen, 0)
print([(p.width(), p.devicePixelRatio()) for p in (w.n_hoes.pixmap(), w.d_hoes.pixmap())],
      sharp(w.d_hoes.pixmap().toImage(), 90, 90), end=" ")
made, real = [], rk.cover_picture
rk.cover_picture = lambda *a: made.append(real(*a)) or made[-1]
w.devicePixelRatioF = lambda: 2.0       # the window goes to another screen
QApplication.sendEvent(w, QEvent(QEvent.Type.DevicePixelRatioChange))
print([(p.width(), p.devicePixelRatio()) for p in made], flush=True)
os._exit(0)
""", QT_SCALE_FACTOR="1.5")
klopt((_code, _out) == (0, "1.5 sharp note in the middle [(72, 1.5), (228, 1.5)] True [(96, 2.0), (304, 2.0)]"),
      f"B581: the covers are made for the scale of the screen ({_code}, {_out})")

# B670: in half of a laptop screen (640 or 683 px; KWin does not look at the smallest size of a window there) Music did not fit.
# The buttons in the headings and next to an album were cut off, lists slid sideways and the name of the song had no room.
# Every page, in both languages, with normal letters, with Large text and with the largest letters that BugOS has.
_code, _out = own_process("""
import bugos_base, bugos_ui, json
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QLabel, QLayout, QLineEdit, QListWidget, QPushButton, QSlider,
                               QTreeView, QWidget)
LONG = "The Long And Winding Road To Somewhere Else (Remastered 2009)"
for i, (title, artist, album) in enumerate(((LONG, LONG, LONG), ("Two", "B", "B"))):
    mm.wav(MUSIC / f"{i}.wav", 1.0, {"TIT2": title, "TPE1": artist, "TALB": album})
rk.CONFIG.mkdir(parents=True)
mz.bewaar_json(rk.INSTELLINGEN, {"radio": [{"name": LONG, "url": "http://127.0.0.1:9/x", "country": "The Netherlands", "tags": "pop, news",
                                            "bitrate": 128}]})

def seen(w, x):      # is all of it in the window, or do its parents cut a piece off?
    r, p = x.rect(), x
    while p is not w:
        r, p = r.translated(p.pos()), p.parentWidget()
        r &= p.rect()
    return r.size() == x.size()

def runs_off(v):     # is there a letter or a cover against the right edge of this list?
    image = v.viewport().grab().toImage()
    edge = range(image.width() - 6, image.width())
    return any(len({image.pixel(x, y) for x in edge}) > 1 for y in range(image.height()))

def cut(w):
    for x in w.findChildren(QWidget):
        if not x.isVisible() or not isinstance(x, (QAbstractButton, QAbstractItemView, QLabel, QLineEdit, QSlider)):
            continue
        name = (x.accessibleName() or getattr(x, "text", str)() or x.objectName())[:30]
        if not seen(w, x):
            yield f"{name}: not all of it is seen"
        if (isinstance(x, QPushButton) or isinstance(x, QLabel) and not x.wordWrap()) and x.text() and x.width() < x.sizeHint().width():
            yield f"{name}: {x.width()} px, needs {x.sizeHint().width()}"
        if isinstance(x, QLabel) and x.wordWrap() and x.height() + 1 < x.heightForWidth(x.width()):
            yield f"{name}: the text is cut off at the bottom"
        if isinstance(x, QTreeView) and x.header().length() > x.viewport().width():
            yield f"{name}: the columns are wider than the list"
        if isinstance(x, QListWidget) and runs_off(x):
            yield f"{name}: something is cut off at the right"
        if isinstance(x, QListWidget) and any(x.visualItemRect(it).width() > x.viewport().width() and LONG not in it.toolTip()
                                              for it in map(x.item, range(x.count()))):
            yield f"{name}: a name that ends in …, and no tooltip that has all of it"

def title_left(page):     # where does the title of this page begin?
    return next(x for x in page.findChildren(QLabel) if x.property("rol") == "titel").mapTo(page, QPoint(0, 0)).x()

def show(w, page):
    w.toon(page if page in w.nav else "lijsten")
    if page == "album":
        w.open_album(next(i for i, a in enumerate(w.albums) if a.naam == LONG))
    elif page == "playlist":
        w.open_playlist(LONG)
    elif page == "empty":
        w.stapel.setCurrentWidget(w.p_leeg)
    if page == "radio":
        wait(lambda: not w.jobs)
    QTest.qWait(40)

wrong, folds, opens = [], [], []
for letters in (1.0, 1.2, 1.5):
    bugos_ui.SCHAAL, font = letters, app.font()
    font.setPixelSize(bugos_ui.px(14))
    app.setFont(font)
    app.setStyleSheet(bugos_ui._stijlblad(bugos_ui.K))
    for language in ("en", "nl"):
        bugos_base.TAAL = language
        w = rk.Muziek([])
        w.search_stations = lambda text, country: []
        w.show()
        wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 2)
        w.lists.save(LONG, w.bib.nummers)
        w.vul_zij_lijsten()
        w.speel_lijst([w.nummer(str(MUSIC / "0.wav")), w.nummer(str(MUSIC / "1.wav"))], 0)
        w.pauzeer()
        w._zoek_voortgang(120, 5000)
        QTest.qWait(40)
        w.layout().setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)      # (as KWin: as narrow as asked for)
        w.setMinimumSize(0, 0)
        for wide in (bugos_ui.px(210) + bugos_ui.px(556), 683, 640):              # (first: the least with the whole sidebar)
            w.resize(wide, 700)
            for page in ("nummers", "albums", "artiesten", "wachtrij", "lijsten", "radio", "album", "playlist", "empty"):
                show(w, page)
                wrong += [f"{language} {letters} {wide} {page}: {what}" for what in dict.fromkeys(cut(w))]
                if page in w.nav and (left := title_left(w.stapel.currentWidget())) != 24:
                    wrong.append(f"{language} {letters} {wide} {page}: the title begins at {left}")
            if (w.width(), w.zij_lijsten.isVisible()) != (wide, wide > 683):
                wrong.append(f"{language} {letters}: {w.width()} px instead of {wide}, or not the right sidebar")
            if w.n_titel.text() != (fits := w.n_titel.fontMetrics().elidedText(LONG, Qt.TextElideMode.ElideRight, w.n_titel.width())):
                wrong.append(f"{language} {letters} {wide}: {w.n_titel.text()} for the song, with room for {fits}")
        w.toon("nummers")
        side, searching = w.findChild(QWidget, "zijbalk"), w.zoek_tekst.isVisible()
        names = [(k.text(), k.accessibleName(), k.toolTip()) for k in side.findChildren(QPushButton) if k.isVisible()]
        QTest.mouseClick(w.nav["lijsten"], Qt.MouseButton.LeftButton)
        folds.append((side.width(), len(names), all(b and (a, b) == ("", c) for a, b, c in names), w.stapel.currentWidget() is w.p_lijsten,
                      searching, w.tijdbalk.width() > w.width() // 2, w.n_titel.text()[:8]))
        w.resize(bugos_ui.px(1080), 700)
        QTest.qWait(40)
        opens.append((side.width() == bugos_ui.px(210), w.zij_lijsten.isVisible(), w.zoek_tekst.isVisible(), w.tijdbalk.width() > w.width() // 2,
                      [k.text() for k in side.findChildren(QPushButton) if k.isVisible()][:1] == [bugos_base.t("Nummers", "Songs")]))
        w._gezocht()
        opens[-1] += (w.zoek_tekst.isVisible(),)
        w.close()
print(len(wrong), wrong[:12], set(folds), set(opens), flush=True)
os._exit(0)
""", seconds=170)
klopt((_code, _out) == (0, "0 [] {(64, 6, True, True, True, True, 'The Long')} {(True, True, True, False, True, False)}"),
      f"B670: Music fits in half of a laptop screen: nothing is cut off, and the sidebar shows its icons, with their names ({_code}, {_out})")

# B704: the texts under a title, such as "The queue is empty", began 4 px to the left of it.
_code, _out = own_process("""
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QLabel
mm.wav(MUSIC / "a.wav", 0.1, {"TIT2": "One"})
w = rk.Muziek([])
w.search_stations = lambda text, country: []
w.show()
wait(lambda: w.zoeker is None and w.m_nummers.rowCount() == 1)
w.zoekveld.setText("nothing has this name")
begins = {}
for page in ("nummers", "wachtrij", "lijsten", "radio"):
    w.toon(page)
    wait(lambda: not w.jobs and not wait(lambda: False, 0.05))
    here = w.stapel.currentWidget()
    begins[page] = [x.mapTo(here, QPoint(0, 0)).x() + x.contentsMargins().left() for x in here.findChildren(QLabel)
                    if x.isVisible() and x.text() and x.mapTo(here, QPoint(0, 0)).x() < 30]
print(begins, flush=True)
os._exit(0)
""")
klopt((_code, _out) == (0, "{'nummers': [24, 24], 'wachtrij': [24, 24], 'lijsten': [24, 24], 'radio': [24, 24, 24, 24]}"),
      f"B704: the texts on a page of Music begin where its title begins ({_code}, {_out})")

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
# Skip Qt's teardown: tearing down the widgets at interpreter exit can segfault (exit code 139 in CI)
# after every check has passed.
sys.stdout.flush()
os._exit(1 if fouten else 0)
