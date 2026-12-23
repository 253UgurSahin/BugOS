#!/usr/bin/env python3
"""Test van Video's (bugos-videos): welke bestanden video's zijn, de volgorde in een map (aflevering 2 voor 10),
ondertitels zoeken en lezen (srt, vtt, oude Windows-codering), onthouden waar je was, en het venster met echte
video's (gemaakt met ffmpeg): plaatjes en duur in het overzicht, zoeken, afspelen, ondertitels op het beeld,
springen, snelheid, verder kijken, de volgende aflevering, een kapot bestand, volledig scherm en het scherm
wakker houden.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_videos.py      (ffmpeg nodig om de video's te maken)
"""
from __future__ import annotations

import contextlib
import errno
import importlib.machinery
import importlib.util
import io
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Zonder geluidskaart: via PulseAudio stil 'afspelen' (het PipeWire-deel van Qt valt om zonder PipeWire).
os.environ.setdefault("QT_AUDIO_BACKEND", "pulseaudio")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-videos-test-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), XDG_CACHE_HOME=str(THUIS / ".cache"),
                  LC_ALL="nl_NL.UTF-8", LANGUAGE="nl", XDG_RUNTIME_DIR=str(TMP),
                  BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"), BUGOS_MEERDERE="1")
os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_ui  # noqa: E402
import bugos_videos as vd  # noqa: E402
from painted import is_pill, luminance, mark_on, ratio  # noqa: E402

# ------------------------------------------------------------------------------------------------ namen en volgorde
klopt(vd.is_video("a.MKV") and vd.is_video("/x/b.mp4") and not vd.is_video("c.srt") and not vd.is_video("d.mp3"),
      "is_video: mkv/mp4 wel, srt/mp3 niet")
namen = ["Aflevering 10.mkv", "Aflevering 2.mkv", "aflevering 1.mkv", "Bonus.mkv"]
klopt(sorted(namen, key=vd.natuurlijk) == ["aflevering 1.mkv", "Aflevering 2.mkv", "Aflevering 10.mkv", "Bonus.mkv"],
      "volgorde zoals mensen tellen: 1, 2, 10 (en hoofdletters maken niet uit)")
klopt(vd.toon_naam("/v/De.Film.2024.mkv") == "De Film 2024" and vd.toon_naam("Mijn film.mp4") == "Mijn film"
      and vd.toon_naam("x_y.avi") == "x y", "namen: 'De.Film.2024' wordt 'De Film 2024'")

L = TMP / "logica"
(L / "Serie").mkdir(parents=True)
(L / ".verborgen").mkdir()
for n in ("Aflevering 1.mkv", "Aflevering 2.mkv", "Aflevering 10.mkv", "notities.txt"):
    (L / "Serie" / n).write_bytes(b"x")
(L / "oud.mp4").write_bytes(b"x")
(L / "nieuw.webm").write_bytes(b"x")
(L / ".verborgen" / "geheim.mp4").write_bytes(b"x")
os.symlink(L / "oud.mp4", L / "Serie" / "link.mp4")
nu = time.time()
for i, p in enumerate(sorted(L.rglob("*"))):
    if p.is_file() and not p.is_symlink():
        os.utime(p, (nu - 1000 + i, nu - 1000 + i))
os.utime(L / "oud.mp4", (nu - 5000, nu - 5000))
os.utime(L / "nieuw.webm", (nu, nu))
gevonden = vd.together([vd.look_in(str(L)), vd.look_in(str(L / "bestaat-niet"))])
klopt(len(gevonden) == 5 and gevonden[0].endswith("nieuw.webm") and gevonden[-1].endswith("oud.mp4")
      and not any("geheim" in g for g in gevonden),
      f"zoeken: nieuwste eerst, geen verborgen mappen, een link maar één keer ({[Path(g).name for g in gevonden]})")
klopt(vd.look_in(str(L), stop=lambda: True) == {}, "zoeken kan stoppen")
s1 = str(L / "Serie" / "Aflevering 1.mkv")
klopt([Path(p).name for p in vd.in_map(s1)] == ["Aflevering 1.mkv", "Aflevering 2.mkv", "Aflevering 10.mkv", "link.mp4"],
      "de video's in een map, in de goede volgorde")
klopt(vd.volgende_in_map(s1) == str(L / "Serie" / "Aflevering 2.mkv")
      and vd.volgende_in_map(str(L / "Serie" / "Aflevering 2.mkv")) == str(L / "Serie" / "Aflevering 10.mkv")
      and vd.volgende_in_map(s1, -1) is None and vd.volgende_in_map(str(L / "Serie" / "link.mp4")) is None,
      "de volgende aflevering (2 na 1, 10 na 2), niets voor de eerste of na de laatste")

# ------------------------------------------------------------------------------------------------ ondertitels zoeken
O = TMP / "ondertitels"
(O / "Subs").mkdir(parents=True)
for n in ("Film.mkv", "Ander.mkv", "Film.srt", "Film.nl.srt", "Film.en.forced.vtt", "Ander.srt", "Film.txt"):
    (O / n).write_text("x")
(O / "Subs" / "Film.de.srt").write_text("x")
naast = vd.ondertitels_naast(str(O / "Film.mkv"))
klopt([n for _p, n in naast] == ["", "Engels (forced)", "Nederlands", "Duits"]
      and not any("Ander" in p for p, _n in naast),
      f"ondertitels bij Film.mkv: Film.srt, .nl, .en.forced en Subs/Film.de, niet die van Ander ({naast})")
E = TMP / "een"
E.mkdir()
(E / "film_2024.mp4").write_text("x")
(E / "Film 2024 NL.srt").write_text("x")
klopt([Path(p).name for p, _n in vd.ondertitels_naast(str(E / "film_2024.mp4"))] == ["Film 2024 NL.srt"],
      "staat er maar één video in de map, dan hoort elke ondertitel erbij (andere naam)")
klopt(vd.taal_naam("nl") == "Nederlands" and vd.taal_naam("ENG") == "Engels" and vd.taal_naam("xx") == "xx", "taalnamen")
(E / "Ice Age.srt").write_text("x")
(E / "ko.srt").write_text("x")
klopt([n for _p, n in vd.ondertitels_naast(str(E / "film_2024.mp4"))] == ["Film 2024 NL", "Ice Age", "Koreaans"],
      "a name that only begins with the code of a language is not a language")
# B568: the names of languages were always Dutch, also when BugOS is in English.
IN_ENGLISH = """
import importlib.machinery, importlib.util, sys, types
import bugos_videos as vd
loader = importlib.machinery.SourceFileLoader("videos_app", sys.argv[1])
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("videos_app", loader))
loader.exec_module(app)
subs = vd.ondertitels_naast(sys.argv[2])
print([n for _p, n in subs], app.Videos._beste_ondertitel(types.SimpleNamespace(ondertitels=subs)).endswith(".en.srt"))
"""
(TMP / "english").mkdir()
for n in ("Film.mkv", "Film.de.srt", "Film.en.srt", "Film.nl.forced.srt"):
    (TMP / "english" / n).write_text("x")
_r = subprocess.run([sys.executable, "-c", IN_ENGLISH, str(ROOT / "system_files/usr/bin/bugos-videos"),
                     str(TMP / "english" / "Film.mkv")], capture_output=True, text=True, timeout=60,
                    env={**os.environ, "LC_ALL": "en_US.UTF-8", "LANGUAGE": "en", "PYTHONPATH": sys.path[0]})
klopt(_r.stdout.strip() == "['German', 'English', 'Dutch (forced)'] True",
      f"B568: in English: subtitles with English names, and yours goes on by itself ({_r.stdout.strip()}{_r.stderr[-300:]})")

# ------------------------------------------------------------------------------------------------ ondertitels lezen
SRT = ("﻿1\r\n00:00:01,000 --> 00:00:03,500\r\n<i>Hallo</i> daar\r\n{\\an8}tweede regel\r\n\r\n"
       "2\r\n00:00:04,000 --> 00:00:05,000\r\nDag\r\n\r\n"
       "3\r\n00:00:06,000 --> 00:00:05,000\r\nverkeerd om\r\n\r\n"
       "4\r\n01:02:03,004 --> 01:02:04,000\r\nLaat\r\n")
regels = vd.lees_ondertitels(SRT)
klopt([(r.begin, r.eind, r.tekst) for r in regels] ==
      [(1000, 3500, "Hallo daar\ntweede regel"), (4000, 5000, "Dag"), (3723004, 3724000, "Laat")],
      f"SRT: tijden, twee regels, opmaak weg, een blok dat verkeerd om staat overgeslagen ({regels})")
VTT = ("WEBVTT\n\nNOTE zomaar\n\n00:01.000 --> 00:02.500 line:0 position:10%\n<v Jan>Een</v>\n\n"
       "intro\n00:00:02.000 --> 00:00:04.000\nTwee\n")
regels = vd.lees_ondertitels(VTT)
klopt([(r.begin, r.eind, r.tekst) for r in regels] == [(1000, 2500, "Een"), (2000, 4000, "Twee")],
      "WebVTT: tijden zonder uren, instellingen achter de tijd, namen van sprekers weg")
# B571: WebVTT (YouTube, most web sites) writes > & and a hard space as &gt; &amp; &nbsp;. SRT is plain text.
_esc = "00:01.000 --> 00:02.000\n&nbsp;<c>&gt;&gt; Tom &amp;</c> Jerry&hellip; &lt;i&gt;\n&nbsp;\n"
_seen = [[r.tekst for r in vd.lees_ondertitels(kind + _esc)] for kind in ("WEBVTT - by YouTube\n\n", "1\n")]
klopt(_seen == [[">> Tom & Jerry… <i>"], ["&nbsp;&gt;&gt; Tom &amp; Jerry&hellip; &lt;i&gt;\n&nbsp;"]],
      f"B571: the signs in subtitles from the web ({_seen})")
o = vd.Ondertitel(regels)
klopt((o.op(500), o.op(1500), o.op(2200), o.op(3000), o.op(4000), o.op(9999)) == ("", "Een", "Een\nTwee", "Twee", "", ""),
      "de tekst op elk moment, ook twee tegelijk")
klopt(o.op(2200, verschuiving=1000) == "Een", "ondertitels verschuiven")
(O / "oud.srt").write_bytes("1\n00:00:01,000 --> 00:00:02,000\nÉén keer café\n".encode("cp1252"))
(O / "utf16.srt").write_bytes("1\n00:00:01,000 --> 00:00:02,000\nÉén\n".encode("utf-16"))
klopt(vd.Ondertitel.lees(str(O / "oud.srt")).op(1500) == "Één keer café"
      and vd.Ondertitel.lees(str(O / "utf16.srt")).op(1500) == "Één",
      "oude Windows-ondertitels (cp1252) en UTF-16 lezen goed")
klopt(len(vd.Ondertitel.lees(str(O / "Film.srt"))) == 0, "een bestand zonder ondertitels: leeg, geen fout")

# ------------------------------------------------------------------------------------------------ waar je was
old_name = {"afspeellijst": [os.fsdecode(b"/films/caf\xe9.mp4"), "/films/café.mp4"]}
klopt(vd.bewaar_json(TMP / "oud" / "videos.json", old_name) and vd.lees_json(TMP / "oud" / "videos.json") == old_name,
      "B548: a video whose name is not UTF-8 is saved like any other, and the settings with it")
# B573: a full disk: every try to save left one more hidden file behind.
_limit = resource.getrlimit(resource.RLIMIT_FSIZE)
resource.setrlimit(resource.RLIMIT_FSIZE, (0, _limit[1]))
_saved = [vd.bewaar_json(TMP / "full" / "videos.json", {"volume": 5}) for _ in range(3)]
resource.setrlimit(resource.RLIMIT_FSIZE, _limit)
_left = [p.name for p in (TMP / "full").iterdir()]
klopt(_saved == [False] * 3 and _left == [], f"B573: what could not be saved leaves nothing behind ({_saved}, {_left})")
klok = [1000.0]
pl = vd.Plekken(TMP / "plekken.json", nu=lambda: klok[0])
pl.onthoud("/v/a.mp4", 10_000, 3_600_000)
klopt(pl.hervat("/v/a.mp4") == 0 and pl.voortgang("/v/a.mp4") is None, "na 10 seconden: nog niets onthouden")
pl.onthoud("/v/a.mp4", 1_800_000, 3_600_000)
klopt(pl.hervat("/v/a.mp4") == 1_797_000 and pl.voortgang("/v/a.mp4") == 0.5,
      "halverwege een film: verder 3 seconden ervoor, en de voortgang is 50%")
pl.onthoud("/v/a.mp4", 3_500_000, 3_600_000)
klopt(pl.hervat("/v/a.mp4") == 0, "in de aftiteling (laatste 5%): telt als gezien, je begint opnieuw")
pl.onthoud("/v/kort.mp4", 40_000, 60_000)
pl.onthoud("/v/kort2.mp4", 58_000, 60_000)
klopt(pl.hervat("/v/kort.mp4") > 0 and pl.hervat("/v/kort2.mp4") == 0, "een kort filmpje: alleen de laatste 5% telt als klaar")
pl.onthoud("/v/b.mp4", 20_000, 0)
klopt(pl.hervat("/v/b.mp4") == 0, "zonder duur: niets onthouden")
pl.bewaar()
klopt(vd.Plekken(TMP / "plekken.json").hervat("/v/kort.mp4") == 37_000, "bewaard en weer gelezen")
for i in range(vd.MAX_PLEKKEN + 5):
    klok[0] += 1
    pl.onthoud(f"/v/veel{i}.mp4", 20_000, 100_000)
klopt(len(pl.data) == vd.MAX_PLEKKEN and "/v/veel0.mp4" not in pl.data and f"/v/veel{vd.MAX_PLEKKEN + 4}.mp4" in pl.data,
      f"hoogstens {vd.MAX_PLEKKEN} video's onthouden: de oudste gaan eruit")
# B299: Settings > Privacy and security > Clear recent files and Remember the files you opened, with a window open.
KDEGLOBALS = THUIS / ".config/kdeglobals"
KDEGLOBALS.parent.mkdir(parents=True, exist_ok=True)
pl = vd.Plekken(TMP / "cleared.json")
pl.onthoud("/v/a.mp4", 20_000, 100_000)
pl.bewaar()
(TMP / "cleared.json").write_text("{}")
pl.onthoud("/v/b.mp4", 20_000, 100_000)
pl.bewaar()
klopt(list(pl.data) == ["/v/b.mp4"] and list(vd.Plekken(TMP / "cleared.json").data) == ["/v/b.mp4"],
      f"B299 cleared in Settings: an open window does not bring the old names back ({list(pl.data)})")
KDEGLOBALS.write_text("[RecentDocuments]\nUseRecent=false\n")
off = list(vd.Plekken(TMP / "cleared.json").data)
pl.onthoud("/v/a.mp4", 20_000, 100_000)
pl.bewaar()
klopt(off == [] and pl.data == {} and json.loads((TMP / "cleared.json").read_text()) == {},
      f"B299 remembering is off: no list, and nothing in the file ({off}, {list(pl.data)})")
KDEGLOBALS.unlink()
(TMP / "kapot.json").write_text("{kapot")
klopt(vd.Plekken(TMP / "kapot.json").data == {}, "een kapot bestand: gewoon leeg beginnen")

# The playlist: what comes after (or before) a video.
q = ["/v/a.mkv", "/v/b.mkv", "/v/c.mkv"]
klopt(vd.queue_step(q, "/v/a.mkv") == "/v/b.mkv" and vd.queue_step(q, "/v/c.mkv") is None
      and vd.queue_step(q, "/v/b.mkv", -1) == "/v/a.mkv" and vd.queue_step(q, "/v/a.mkv", -1) is None
      and vd.queue_step(q, "/elders.mkv") == "/v/a.mkv" and vd.queue_step([], "/v/a.mkv") is None,
      "playlist: next and previous, the first when the video is not in it")
klopt(vd.clean_queue(["/v/a.mkv", "/v/x.mkv", "/v/a.mkv", 3, ""], exists=lambda p: p != "/v/x.mkv") == ["/v/a.mkv"],
      "playlist: missing files and doubles left out")

(TMP / "inst.json").write_text(json.dumps({"volume": 250, "snelheid": 3.0, "ondertitels": "ja", "mappen": [1, "/m"]}))
inst = vd.lees_instellingen(TMP / "inst.json")
klopt(inst == {"volume": 100, "snelheid": 1.0, "ondertitels": True, "mappen": ["/m"], "afspeellijst": []},
      f"rare instellingen worden netjes ({inst})")
(TMP / "inst.json").write_text(json.dumps({"snelheid": 1.5, "ondertitels": False}))
klopt(vd.lees_instellingen(TMP / "inst.json")["snelheid"] == 1.5, "snelheid 1,5 blijft")
a = vd.plaatje_naam(str(O / "Film.mkv"))
os.utime(O / "Film.mkv", (nu + 100, nu + 100))
klopt(a != vd.plaatje_naam(str(O / "Film.mkv")) and a.endswith(".jpg"), "een veranderde video krijgt een nieuw plaatje")

# ================================================================================================ het venster
if not shutil.which("ffmpeg"):
    print("FOUT  ffmpeg ontbreekt: nodig om echte video's te maken voor de test van het venster")
    sys.exit(1)

VIDEOS = THUIS / "Videos"
(VIDEOS / "Serie").mkdir(parents=True)
(VIDEOS / ".verborgen").mkdir()


def maak(pad: Path, sec: float, bron: str = "testsrc", geluid: bool = False) -> None:
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"{bron}=duration={sec}:size=160x90:rate=10"]
    if geluid:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={sec}", "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "mpeg4", "-q:v", "8", str(pad)]
    subprocess.run(cmd, check=True)


maak(VIDEOS / "Film.mp4", 6, geluid=True)
(VIDEOS / "Film.nl.srt").write_text("1\n00:00:00,000 --> 00:00:04,000\nHallo daar\n\n2\n00:00:04,500 --> 00:00:05,500\nDoei\n")
maak(VIDEOS / "Lang.mp4", 40, "smptebars")
for n in ("Aflevering 1.mkv", "Aflevering 2.mkv", "Aflevering 10.mkv"):
    maak(VIDEOS / "Serie" / n, 3, "smptebars")
maak(VIDEOS / ".verborgen" / "geheim.mp4", 2)
(VIDEOS / "kapot.mp4").write_bytes(b"\0\0\0\x18ftypisom" + os.urandom(3000))
os.utime(VIDEOS / "kapot.mp4", (nu - 9999, nu - 9999))

lader = importlib.machinery.SourceFileLoader("bugos_videos_app", str(ROOT / "system_files/usr/bin/bugos-videos"))
spec = importlib.util.spec_from_loader("bugos_videos_app", lader)
rk = importlib.util.module_from_spec(spec)
lader.exec_module(rk)

from PySide6.QtCore import QEvent, QLocale, QObject, QPointF, QRect, Qt, Slot  # noqa: E402
from PySide6.QtDBus import QDBusError  # noqa: E402
from PySide6.QtGui import (QAccessible, QAction, QColor, QEnterEvent, QFont, QImage, QKeyEvent,  # noqa: E402
                           QMouseEvent)
from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

app = rk.maak_app("bugos-videos", "bugos-videos.desktop", ["test"])
rk.videomap = lambda: VIDEOS
gestart: list = []
rk.start = lambda *cmd: gestart.append(cmd) or True


class NepDialoog:
    """Stands in for the BugOS file chooser (bugos_kiezer.kies_bestand and kies_map)."""
    antwoord = ""

    @staticmethod
    def kies_bestand(*_a, **_k):
        return NepDialoog.antwoord

    @staticmethod
    def kies_map(*_a, **_k):
        return NepDialoog.antwoord


import bugos_kiezer  # noqa: E402

bugos_kiezer.kies_bestand = NepDialoog.kies_bestand
bugos_kiezer.kies_map = NepDialoog.kies_map


def wacht(voorwaarde, sec: float = 8.0) -> bool:
    eind = time.time() + sec
    while time.time() < eind:
        app.processEvents()
        if voorwaarde():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(voorwaarde())


def toets(w, k, mod=Qt.KeyboardModifier.NoModifier, tekst: str = "") -> None:
    w.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, mod, tekst))


S = QMediaPlayer.MediaStatus
P = QMediaPlayer.PlaybackState

v = rk.Videos([])
v.resize(1000, 700)
v.show()
v.wacht_op_zoeken()
namen = [Path(p).name for p in v.videos]
klopt(sorted(namen) == sorted(["Film.mp4", "Lang.mp4", "Aflevering 1.mkv", "Aflevering 2.mkv", "Aflevering 10.mkv",
                               "kapot.mp4"]) and v.lijst.count() == 6,
      f"het overzicht: alle video's uit de map Video's, niet die in een verborgen map ({namen})")
klopt(v.stapel.currentWidget() is v.p_overzicht and v.o_stapel.currentWidget() is v.o_inhoud, "begint bij het overzicht")
klopt("6 video's" in v.o_aantal.text() and not v.plank.isVisibleTo(v), "bovenaan hoeveel video's; nog niets om verder te kijken")
klopt(v.o_kop.text() in ("Bibliotheek", "Library") and v.o_kop.text() != rk.appnaam()
      and v.o_aantal.parentWidget() is v.o_kop.parentWidget(),
      f"the page heading names the view, as in Music, with the count next to it; the app's name is in the bar "
      f"({v.o_kop.text()!r})")
# The window's own title bar over the library (design step 8, as Music): ≡ + "Video's" in a 232 px zone, the search
# field truly centred, the window buttons, a hairline; no old top row.
import bugos_titlebar  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402


def plek(w) -> tuple:
    p = w.mapTo(v, QPoint(0, 0))
    return p.x(), p.y(), w.width(), w.height()


_bar = v.titlebar
_zp = plek(v.zoekveld)
klopt(isinstance(_bar, bugos_titlebar.TitleBar) and plek(_bar) == (0, 0, v.width(), 39) and _bar.line
      and v.k_menu is _bar.menu_button and plek(v.k_menu) == (8, 6, 28, 26) and _bar.title.text() == "Video's"
      and v.zoekveld is _bar.search and _zp[2:] == (340, 26) and abs(_zp[0] + 170 - v.width() / 2) <= 0.5
      and len(_bar.window_buttons.buttons()) == 3,
      f"title bar: the ≡ menu and the name on the left, the search field in the middle ({plek(_bar)}, {_zp})")
klopt(not [w for w in v.findChildren(QWidget) if w.isVisible() and w.objectName() in ("bovenbalk", "appmenu",
                                                                                   "appnaam_klein")],
      "title bar: the old top row is gone")
v._vul_menu()
klopt([a.text() for a in v.menu.actions() if a.text()][:3] == ["Een video openen…", "Map Video's openen", "Mappen"],
      "≡ menu: open a video, open the Videos folder, folders")
klopt(wacht(lambda: not v.maker.bezig and not v.maker.rij and all(v.lijst.item(i).data(rk.DATA + 1)
                                                                    for i in range(v.lijst.count())), 30),
      "voor elke video een plaatje geprobeerd")
jpg, duur = v.maker.plaatje(str(VIDEOS / "Film.mp4"))
klopt(bool(jpg) and Path(jpg).stat().st_size > 500 and abs(duur - 6000) < 300,
      f"een plaatje uit de video (in ~/.cache/bugos/video-plaatjes) en de duur ({duur} ms)")
jpg_k, _d = v.maker.plaatje(str(VIDEOS / "kapot.mp4"))
klopt(jpg_k == "", "een kapotte video: geen plaatje, en het overzicht loopt niet vast")
klopt((THUIS / ".cache/bugos/video-plaatjes/duren.json").exists() or wacht(
    lambda: (THUIS / ".cache/bugos/video-plaatjes/duren.json").exists(), 3), "de duren worden bewaard")


# B557: a picture of half a megabyte was drawn and kept for every video there is, also for the ones you do not see.
def on_card(lijst, it) -> QImage:
    """The picture as you see it on this card."""
    lijst.scrollToItem(it)
    app.processEvents()
    r = lijst.visualItemRect(it)
    return lijst.viewport().grab(QRect(r.x() + (r.width() - rk.PB) // 2, r.y() + 8, rk.PB, rk.PH)).toImage()


def alike(a: QImage, b: QImage) -> bool:
    """The same colours, at seven places from left to right (away from the badge with the length)."""
    for i in range(1, 8):
        x, y = (z.pixelColor(z.width() * i // 8, z.height() * 2 // 5) for z in (a, b))
        if max(abs(x.red() - y.red()), abs(x.green() - y.green()), abs(x.blue() - y.blue())) > 60:
            return False
    return True


_same = [alike(on_card(v.lijst, v.lijst.item(i)), QImage(v.maker.plaatje(v.lijst.item(i).data(rk.DATA))[0]))
         for i in range(v.lijst.count()) if v.maker.plaatje(v.lijst.item(i).data(rk.DATA))[0]]
klopt(_same == [True] * 5, f"every card shows the picture that was made for it ({_same})")
_drawn: list = []
_draw = rk.voorbeeld
rk.voorbeeld = lambda *a: _drawn.append(a) or _draw(*a)
_videos, v.videos = v.videos, [str(TMP / "none" / f"{i}.mp4") for i in range(400)]
for i, _p in enumerate(v.videos):
    v.maker.seen[_p] = vd.Seen(vd.plaatje_naam(_p), 0, _p)
    v.maker.duren[v.maker.seen[_p].picture] = 60_000 * (i + 1)
v.vul_lijst()
wacht(lambda: bool(_drawn), 2)
v.lijst.viewport().repaint()
klopt(v.lijst.count() == 400 and 0 < len(_drawn) < 60, f"B557: 400 videos: only those you see are drawn ({len(_drawn)})")
rk.voorbeeld = _draw
v.maker.stop()
v.videos = _videos
v.vul_lijst()

v.zoekveld.setText("afl")
zichtbaar = [v.lijst.item(i).text() for i in range(v.lijst.count()) if not v.lijst.item(i).isHidden()]
klopt(sorted(zichtbaar) == ["Aflevering 1", "Aflevering 10", "Aflevering 2"], f"zoeken op 'afl' ({zichtbaar})")
v.zoekveld.setText("xyz")
klopt(v.o_stapel.currentWidget() is v.p_leeg and "Niets gevonden" in v.leeg_titel.text(), "niets gevonden: dat staat er")
import screen_reader  # noqa: E402

v.zoekveld.setText(".mp4")
v.lijst.setCurrentRow(next(i for i in range(v.lijst.count()) if not v.lijst.item(i).isHidden()))
_wrong = screen_reader.wrong_rows(v.lijst, Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Left)
klopt(not _wrong, f"B406: after a search the screen reader hears the video you are on ({_wrong})")
v.zoekveld.setText("")
klopt(v.o_stapel.currentWidget() is v.o_inhoud, "zoekveld leeg: alles weer")

# Afspelen met ondertitels.
film = str(VIDEOS / "Film.mp4")
for i in range(v.lijst.count()):
    if v.lijst.item(i).data(rk.DATA) == film:
        v.lijst.itemActivated.emit(v.lijst.item(i))
klopt(v.speelt_pagina() and v.huidig == film and "Film" in v.windowTitle(), "klik op een video: hij opent in de speler")
klopt(wacht(lambda: v.speler.playbackState() == P.PlayingState and v.speler.position() > 300),
      f"de video speelt ({v.speler.position()} ms)")
klopt([n for _p, n in v.ondertitels] == ["Nederlands"] and v.ondertitel is not None,
      "de Nederlandse ondertitels naast de video gaan vanzelf aan")
klopt(wacht(lambda: v.doek.tekst == "Hallo daar", 3), f"en staan op het beeld ({v.doek.tekst!r})")
klopt(wacht(lambda: v.doek.heeft_beeld(), 3), "het beeld komt binnen (Doek tekent de video zelf)")
plaat = v.doek.grab().toImage()
midden = plaat.pixelColor(plaat.width() // 2, plaat.height() // 3)
klopt(midden.lightness() > 20, f"en staat echt op het scherm (niet zwart: {midden.name()})")
klopt(v.s_onder.isVisible() and v.s_boven.isVisible() and v.s_titel.text() == "Film" and v.s_map == "",
      "de knoppen liggen op het beeld, bovenin de naam (geen map: hij staat gewoon in Video's)")
# Playing (design step 8): no bar around the video; the title bar lies over it, see-through: Back 28x26 at x=8, the
# name 6 px after it in white, minimize, maximize and close, and it goes and comes with the other controls.
_sb = v.s_balk
_kn = _sb.window_buttons.buttons()
klopt(_sb.overlay and not _sb.auto_hide and not _sb.line and _sb.bar_colour() is None
      and plek(_sb) == (0, 0, v.width(), 38) and plek(v.k_terug) == (8, 6, 28, 26) and v.k_terug is _sb.back_button
      and plek(v.s_titel)[0] == 42 and v.s_titel.colour().name() == "#ffffff"
      and len(_kn) == 3 and plek(_kn[-1])[0] + 32 == v.width() - 6 and all(k.overlay for k in _kn + [v.k_terug]),
      f"playing: the see-through title bar over the video, Back, the name, the window buttons ({plek(_sb)})")
# A long name and folder ('name · folder' on one line) in a narrow window: cut off with '…' 12 px before the window
# buttons, never under them.
_breed, _titel = v.width(), v.s_titel.text()
v.resize(800, v.height())
_sb.set_title("De allerlangste aflevering van het seizoen met een ondertitel die maar doorgaat en doorgaat"
              " · Een heel lange seriemap met een lange naam")
wacht(lambda: False, 0.03)
_eind = v.s_titel.mapTo(_sb, QPoint(v.s_titel.width(), 0)).x()
_knop_x = _kn[0].mapTo(_sb, QPoint(0, 0)).x()
klopt(v.width() == 800 and _sb.right_zone.x() >= 0 and _eind + 12 <= _knop_x
      and v.s_titel.width() < bugos_titlebar.text_width(v.s_titel.text()),
      f"a long overlay title at 800 px stops 12 px before the window buttons ({_eind} vs {_knop_x})")
_sb.set_title(_titel)
v.resize(_breed, v.height())
wacht(lambda: False, 0.03)
klopt(v.p_overzicht.isHidden() and v.titlebar.isHidden() is False and not v.titlebar.isVisible(),
      "playing: the library's bar is not shown above the video")
v.wissel_ondertitels()
klopt(v.ondertitel is None and v.doek.tekst == "" and v.inst["ondertitels"] is False and "uit" in v.osd.text(),
      "C: ondertitels uit (en dat onthoudt hij)")
v.wissel_ondertitels()
klopt(v.ondertitel is not None and v.inst["ondertitels"] is True, "C: weer aan")
NepDialoog.antwoord = str(O / "oud.srt")
v.ondertitel_kiezen()
klopt(v.ondertitel is not None and v.ondertitel.pad == str(O / "oud.srt") and any(p == str(O / "oud.srt")
                                                                                  for p, _n in v.ondertitels),
      "een ander ondertitelbestand kiezen")
v.kies_ondertitel(("bestand", str(VIDEOS / "Film.nl.srt")))
klopt(v.k_ondertitel.text() == "CC" and v.k_ondertitel.property("aan") is True, "CC lights up while subtitles are on")
gevangen = []
v._open_menu = lambda m, _k: gevangen.append(m)
v._ondertitel_menu()
del v._open_menu
koppen = [a.defaultWidget().text() for a in gevangen[0].actions() if hasattr(a, "defaultWidget") and a.defaultWidget()]
gekozen = [a.text() for a in gevangen[0].actions() if a.isChecked()]
klopt(koppen == ["ONDERTITELS", "GELUID (TAAL)"] and gekozen == ["Nederlands", "Origineel"],
      f"CC: one small menu with subtitles and audio ({koppen}, {gekozen})")
_tracks = []
for _lang in (QLocale.Language.German, QLocale.Language.Korean, QLocale.Language.Latin, QLocale.Language.AnyLanguage):
    _md = QMediaMetaData()
    _md.insert(QMediaMetaData.Key.Language, _lang)
    _tracks.append(v._spoor_naam(_md, 1))
klopt(_tracks == ["Duits", "Koreaans", "Latin", "Spoor 2"], f"B568: the sound in the film, by its language ({_tracks})")
# B393: an & in a name is an & in a menu and on a button too (Qt takes a single one as 'the next letter is the Alt key').


class Tracks393:
    """A video with two sound tracks and one subtitle track, with a title of their own."""
    subtitleTracks = lambda _self: [1]   # noqa: E731
    audioTracks = lambda _self: [1, 2]   # noqa: E731
    activeSubtitleTrack = activeAudioTrack = lambda _self: 0   # noqa: E731


_was_393 = (v.speler, v.ondertitels, v.inst["mappen"], v.huidig)
v.speler, v.ondertitels, v.inst["mappen"] = Tracks393(), [("/x.srt", "Salt & pepper")], ["/videos/Tom & Jerry"]
v._spoor_naam = lambda md, _i: f"Q&A {md}"
v._open_menu = lambda m, _k: gevangen.append(m)
gevangen[:] = [QMenu()]
v._vul_mappen(gevangen[0])
v._ondertitel_menu()
v.speler, v.ondertitels, v.inst["mappen"] = _was_393[:3]
del v._open_menu, v._spoor_naam
_seen_393 = [QAction(a.text()).iconText() for m in gevangen for a in m.actions()]
klopt(all(x in _seen_393 for x in ("/videos/Tom & Jerry", "Salt & pepper", "Q&A 1", "Q&A 2")),
      f"B393: folders, subtitles and sound tracks keep the & of their name in the menus ({_seen_393})")

v.speler.pause()
wacht(lambda: v.speler.playbackState() == P.PausedState, 2)
_bar, _at = v.tijdbalk.schuif, []
for ms in (1200, 1800):
    v.speler.setPosition(ms)
    wacht(lambda: abs(v.speler.position() - ms) < 150, 2)
    _image = v.grab(QRect(_bar.mapTo(v, _bar.rect().topLeft()), _bar.size())).toImage()
    _row = _bar.height() // 2 - bugos_ui.px(5)       # (only the knob is that high)
    _knob = [x for x in range(_image.width()) if luminance(_image.pixelColor(x, _row).name()) > 0.5]
    _at.append((QAccessible.queryAccessibleInterface(_bar).valueInterface().currentValue(), sum(_knob) // max(1, len(_knob))))
klopt([s for s, _x in _at] == [1, 1] and 10 < _at[0][1] < _at[1][1] - 20,
      f"B570: a screen reader hears the place in whole seconds, and on the screen it also moves in between ({_at})")
QTest.mouseClick(_bar, Qt.MouseButton.LeftButton, pos=_bar.rect().center())
klopt(wacht(lambda: abs(v.speler.position() - 3000) <= 300, 2) and v.tijdbalk.nu.text() in ("0:02", "0:03"),
      f"a click halfway the time bar goes there ({v.speler.position()}, {v.tijdbalk.nu.text()})")
_at = [QPoint(_bar.width() * part // 100, _bar.height() // 2) for part in (10, 50, 90)]
QTest.mousePress(_bar, Qt.MouseButton.LeftButton, pos=_at[0])
_told = [wacht(lambda: v.speler.position() < 1000, 2)]
for spot in _at[1:]:
    QTest.mouseMove(_bar, spot)
    _told.append(v.tijdbalk.nu.text())
wacht(lambda: False, 0.1)
_told.append(v.speler.position() < 1000)
QTest.mouseRelease(_bar, Qt.MouseButton.LeftButton, pos=_at[2])
klopt(wacht(lambda: abs(v.speler.position() - 5400) <= 200, 2) and _told[0] and _told[1] in ("0:02", "0:03")
      and _told[2:] == ["0:05", True], f"dragging: the time goes along, and the video goes there when you let go ({_told}, "
      f"{v.speler.position()})")
v.speler.setPosition(2000)
wacht(lambda: abs(v.speler.position() - 2000) < 200, 2)
v.spring(10_000)
klopt(wacht(lambda: 5000 <= v.speler.position() <= 5600, 2), f"10 seconden vooruit: niet voorbij het eind ({v.speler.position()})")
v.spring(-10_000)
klopt(wacht(lambda: v.speler.position() < 300, 2), "10 seconden terug: niet voor het begin")
klopt(v.osd.isVisible() and v.osd.text().startswith("−10"), f"op het beeld even '−10 s' ({v.osd.text()!r})")
klopt(v.k_groot.isVisible(), "stilgezet: een grote afspeelknop in het midden")
toets(v, Qt.Key.Key_5, tekst="5")
klopt(wacht(lambda: abs(v.speler.position() - 3000) < 300, 2), f"toets 5: naar 50% ({v.speler.position()})")
toets(v, Qt.Key.Key_Space, tekst=" ")
klopt(wacht(lambda: v.speler.playbackState() == P.PlayingState, 2) and not v.k_groot.isVisible(),
      "spatie: afspelen (en de grote knop is weg)")
toets(v, Qt.Key.Key_K, tekst="k")
klopt(wacht(lambda: v.speler.playbackState() == P.PausedState, 2), "K: pauze")
toets(v, Qt.Key.Key_BracketRight, tekst="]")
klopt(v.inst["snelheid"] == 1.25 and abs(v.speler.playbackRate() - 1.25) < 0.01 and v.k_snelheid.isVisibleTo(v.s_onder)
      and v.k_snelheid.text() == "1,25×", "]: sneller (1,25×), en dat staat onderin")
for _ in range(9):
    v.zet_snelheid_stap(1)
klopt(v.inst["snelheid"] == 2.0, "niet sneller dan 2×")
v.zet_snelheid(1.0)
klopt(v.k_snelheid.isVisibleTo(v.s_onder) and v.k_snelheid.text() == "1×", "normal speed: the button says 1×")
oud_vol = v.volume.waarde
toets(v, Qt.Key.Key_Down)
klopt(v.volume.waarde == oud_vol - 5 and v.osd.text() == f"Volume {oud_vol - 5}%", "↓: zachter, en dat staat op het beeld")
said = []   # B405: what the screen reader has to say
real_announce, rk.announce = getattr(rk, "announce", None), lambda widget, text: said.append((widget is v.osd, text))
v.melding("There is no video in there.", "let_op")
klopt(v.osd.text() == "There is no video in there." and said == [(True, "There is no video in there.")],
      f"a message on the picture is said by the screen reader as well ({said})")
rk.announce = real_announce

fades = []   # B415: with "Animation effects" on it fades away, with that off it is gone at once
for speed in (1.0, 0.0):
    bugos_ui._BEWEGING[:] = [speed]
    v.osd_toon("+10 s")
    v._osd_weg()
    fades.append(v.osd.isVisible())
klopt(fades == [True, False] and wacht(lambda: not v.osd.isVisible(), 2), f"a message on the picture fades away, or goes at "
      f"once with animations off ({fades})")
v.doek.wiel.emit(1)
klopt(v.volume.waarde == oud_vol, "muiswiel omhoog: harder")
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402


def wheel(*parts: int) -> int:
    """The volume after these movements of the wheel, or of two fingers on a touchpad."""
    at = QPointF(200, 150)
    for part in parts:
        QApplication.sendEvent(v.doek, QWheelEvent(at, v.doek.mapToGlobal(at), QPoint(), QPoint(0, part), Qt.MouseButton.NoButton,
                                                   Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False))
    return v.volume.waarde


v.volume.zet(50)
_levels = [wheel(120), wheel(*[12] * 9), wheel(12), wheel(*[-12] * 10), wheel(-240), wheel(60, -60, -50)]
klopt(_levels == [55, 55, 60, 55, 45, 45], f"the wheel: 5 % for each notch, and the small movements of a touchpad add up to one (B610) ({_levels})")
v._toon_balken(blijf=True)
_told = [(_bar.value(), v.volume.waarde)]
QTest.wheelEvent(v.windowHandle(), QPointF(_bar.mapTo(v, _bar.rect().center())), QPoint(0, 120))
app.processEvents()
_told.append((_bar.value(), v.volume.waarde))
klopt(_told[0][0] == _told[1][0] and _told[1][1] == _told[0][1] + 5, "B570: on the time bar the wheel is for the volume too: "
      f"it moved the knob, and not the video ({_told})")
v.volume.zet(oud_vol)
v.doek.wiel.emit(-1)
toets(v, Qt.Key.Key_M, tekst="m")
klopt(v.audio.isMuted(), "M: geluid uit")
toets(v, Qt.Key.Key_M, tekst="m")
klopt(not v.audio.isMuted(), "M: geluid weer aan")

# Het scherm wakker houden.
klopt(v.wakker.cookie is None, "zonder sessiebus: het scherm wakker houden doet gewoon niets")

# B539: with a bus. The lock screen service of KWin takes its number (cookie) back as uint32 only; Python's int goes out as
# int32, and then KWin refused it: the screen stayed on and never locked while Videos was open.
SCREEN_SAVER = """
import sys
from PySide6.QtCore import ClassInfo, QCoreApplication, QObject, Slot
from PySide6.QtDBus import QDBusConnection
log = open(sys.argv[1], "a", buffering=1)

@ClassInfo({"D-Bus Interface": "org.freedesktop.ScreenSaver"})
class ScreenSaver(QObject):
    if sys.argv[2] == "works":
        @Slot(str, str, result="uint")
        def Inhibit(self, app, why):
            log.write(f"on {app}\\n")
            return 9990

        @Slot("uint")
        def UnInhibit(self, cookie):
            log.write(f"off {cookie}\\n")
    else:
        @Slot(str)
        def Inhibit(self, _app):
            pass

app = QCoreApplication(sys.argv)
saver = ScreenSaver()
bus = QDBusConnection.sessionBus()
bus.registerObject("/org/freedesktop/ScreenSaver", saver, QDBusConnection.RegisterOption.ExportAllSlots)
bus.registerService("org.freedesktop.ScreenSaver")
print("ready", flush=True)
app.exec()
"""
KEEP_ON = f"""
import importlib.machinery, importlib.util, os, sys
loader = importlib.machinery.SourceFileLoader("videos_app", {str(ROOT / "system_files/usr/bin/bugos-videos")!r})
rk = importlib.util.module_from_spec(importlib.util.spec_from_loader("videos_app", loader))
loader.exec_module(rk)
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
awake = rk.Wakker()
for _ in range(3):
    awake.aan()
    awake.aan()
    print(awake.cookie, end=" ")
    awake.uit()
sys.stdout.flush()
os._exit(0)
"""


def keep_on(saver: str) -> tuple[str, list[str], list[str]]:
    """Ask three times to keep the screen on: (numbers, what the service got, what went to the journal)."""
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True)
    env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": daemon.stdout.readline().strip()}
    calls = TMP / f"saver-{saver}.log"
    calls.touch()
    service = subprocess.Popen([sys.executable, "-c", SCREEN_SAVER, str(calls), saver], env=env, stdout=subprocess.PIPE,
                               text=True)
    service.stdout.readline()
    r = subprocess.run([sys.executable, "-c", KEEP_ON], env=env, capture_output=True, text=True, timeout=60)
    for p in (service, daemon):
        p.terminate()
        p.wait(10)
    return r.stdout.strip(), calls.read_text().splitlines(), [x for x in r.stderr.splitlines() if x.startswith("bugos-videos:")]


if not shutil.which("dbus-daemon"):
    print("(no dbus-daemon here: B539 skipped)")
else:
    got = keep_on("works")
    klopt(got == ("9990 9990 9990", ["on bugos-videos", "off 9990"] * 3, []),
          f"B539: the lock screen service gets its number back as uint32, so the screen may go dark again ({got})")
    got = keep_on("refuses")
    klopt(got[0] == "None None None" and len(got[2]) == 1,
          f"B539: a service that gives no number: once to the journal, not at every play ({got})")


class NepAntwoord:
    def __init__(self, args):
        self._a = args

    def arguments(self):
        return self._a


class NepBus(QObject):
    """Takes the number back as a uint only, as KWin does (B539)."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def call(self, *a):
        self.calls.append(a)
        return NepAntwoord([42] if a[0] == "Inhibit" else [])

    @Slot("uint")
    def UnInhibit(self, cookie):  # noqa: N802 (D-Bus name)
        self.calls.append(("UnInhibit", cookie))

    @staticmethod
    def lastError():  # noqa: N802 (Qt name)
        return QDBusError()


bus = NepBus()
w2 = rk.Wakker()
w2._bus = lambda: bus
w2.aan()
w2.aan()
w2.uit()
klopt([c[0] for c in bus.calls] == ["Inhibit", "UnInhibit"] and bus.calls[1][1] == 42 and w2.cookie is None,
      "met D-Bus: één keer Inhibit bij afspelen, UnInhibit met hetzelfde nummer bij pauze")

# Volledig scherm. De muis in het midden van het beeld (niet linksboven, op de balk: dan blijft die staan).
rk.QCursor = type("NepMuis", (), {"pos": staticmethod(lambda: v.doek.mapToGlobal(v.doek.rect().center()))})
v.speler.play()
wacht(lambda: v.speler.playbackState() == P.PlayingState, 2)
toets(v, Qt.Key.Key_F, tekst="f")
klopt(wacht(lambda: v.isFullScreen(), 2), "F: volledig scherm")
v._verberg_balken()
klopt(not v.s_onder.isVisible() and not v.s_boven.isVisible(), "volledig scherm: de balken gaan weg als je niets doet")
klopt(v.doek.cursor().shape() == Qt.CursorShape.BlankCursor and v.doek.tekst_omhoog == 0,
      "en de muispijl ook (en de ondertitels zakken weer naar onderen)")
v._toon_balken()
klopt(v.s_onder.isVisible() and v.doek.tekst_omhoog > 0, "en komen terug als je de muis beweegt (ondertitels erboven)")
klopt(v.s_balk.isVisible() and v.k_terug.isVisible() and v.s_balk.window_buttons.isHidden(),
      "full screen: the bar over the video keeps Back and the name, without window buttons")
toets(v, Qt.Key.Key_Escape)
klopt(wacht(lambda: not v.isFullScreen(), 2) and v.s_onder.isVisible(), "Esc: uit volledig scherm, de balken zijn er")
klopt(wacht(lambda: not v.s_balk.window_buttons.isHidden(), 2), "out of full screen: the window buttons are back")
# A double-click on the bar over the video in full screen does what it does on the video: back out of full screen to
# the window's own size, not to maximized (the title bar would otherwise maximize the full-screen window).
v.wissel_vol_scherm()
klopt(wacht(lambda: v.isFullScreen(), 2), "full screen again")
v._toon_balken()

QTest.mouseDClick(v.s_balk, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                  QPoint(v.s_balk.width() // 2, 19))
klopt(wacht(lambda: not v.isFullScreen(), 2) and not v.isMaximized(),
      "double-click on the bar in full screen: out of full screen, not maximized")

# B643: the player without a mouse (that the button with the keyboard on it shows it: tools/test_accessible_names.py).


def press(k) -> None:
    QTest.keyClick(QApplication.focusWidget(), k)
    app.processEvents()


def bars_gone() -> bool:
    v._verberg_balken()
    return not v.s_boven.isVisible() and not v.s_onder.isVisible() and QApplication.focusWidget() is v.doek


v.speler.play()
wacht(lambda: v.speler.playbackState() == P.PlayingState, 2)
v.activateWindow()
v.doek.setFocus()
_told = [bars_gone()]
press(Qt.Key.Key_Right)
_told += [v.osd.text(), bars_gone()]
press(Qt.Key.Key_Space)
_told += [v.speler.playbackState() == P.PausedState]
press(Qt.Key.Key_Space)
v.wissel_vol_scherm()
wacht(lambda: v.isFullScreen() and v.speler.playbackState() == P.PlayingState, 2)
_told += [bars_gone()]
press(Qt.Key.Key_Escape)
_told += [wacht(lambda: not v.isFullScreen(), 2)]
klopt(_told == [True, "+10 s", True, True, True, True],
      f"without a mouse, only the film on the screen: the arrows jump, space pauses, Esc leaves full screen ({_told})")
_told = []
for k in (Qt.Key.Key_Tab, Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
    if not _told:
        bars_gone()
    press(k)
    w = QApplication.focusWidget()
    _told.append((w.accessibleName(), w.isVisible() and w.property("ring") is True and v._verberg_klok.isActive()))
klopt([ok for _name, ok in _told] == [True] * 3 and _told[0] == _told[2] != _told[1],
      f"B643: Tab brings the buttons back, and goes along them ({_told})")
v._verberg_klok.stop()
press(Qt.Key.Key_Left)
klopt(v._verberg_klok.isActive(), "B643: and they stay as long as you use them")
_told = [bars_gone()]
press(Qt.Key.Key_Space)
klopt(_told == [True] and v.speler.playbackState() == P.PausedState and v.speelt_pagina(),
      "B643: when they are gone again, space pauses the film, and does not press a button that you do not see")
# B654: once the mouse had left the film, the buttons went away 0.6 seconds after every move, until you closed Videos.
v.speler.play()
wacht(lambda: v.speler.playbackState() == P.PlayingState, 2)
_stay = []
for _ in range(2):
    v._toon_balken()
    _stay.append(v._verberg_klok.remainingTime())
    QApplication.sendEvent(v.doek, QEvent(QEvent.Type.Leave))
_mouse, rk.QCursor = rk.QCursor, type("OnPlay", (), {"pos": staticmethod(lambda: v.k_speel.mapToGlobal(v.k_speel.rect().center()))})
v._verberg_balken()
_stay.append(v._verberg_klok.remainingTime())
rk.QCursor = _mouse
klopt(v.s_onder.isVisible() and min(_stay) > 2000, f"B654: also after the mouse left the film, the buttons stay 2.5 seconds ({_stay} ms)")



def muis(soort) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    midden = QPointF(v.doek.rect().center())
    e = QMouseEvent(soort, midden, QPointF(v.doek.mapToGlobal(v.doek.rect().center())), Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(v.doek, e)


v.speler.setPosition(0)   # the film is six seconds long: on a busy computer it ended just before the click
v.speler.play()
wacht(lambda: v.speler.playbackState() == P.PlayingState, 2)
muis(QEvent.Type.MouseButtonPress)
klopt(wacht(lambda: v.speler.playbackState() == P.PausedState, 2), "klik op het beeld: pauze")
muis(QEvent.Type.MouseButtonPress)
muis(QEvent.Type.MouseButtonDblClick)
klopt(wacht(lambda: v.isFullScreen(), 2), "dubbelklik op het beeld: volledig scherm")
wacht(lambda: not v.doek._klik.isActive(), 2)
klopt(v.speler.playbackState() == P.PausedState, "en de dubbelklik zet hem niet ook nog op afspelen")
muis(QEvent.Type.MouseButtonDblClick)
klopt(wacht(lambda: not v.isFullScreen(), 2), "nog een dubbelklik: terug")
v.k_groot.click()
klopt(wacht(lambda: v.speler.playbackState() == P.PlayingState, 2), "de grote knop in het midden: afspelen")

# Verder kijken.
lang = str(VIDEOS / "Lang.mp4")
v.open_video(lang)
klopt(wacht(lambda: v.speler.mediaStatus() in (S.BufferedMedia, S.LoadedMedia) and v.speler.duration() > 0, 5),
      "een tweede video openen")
klopt(v.ondertitel is None and v.ondertitels == [], "zonder ondertitels ernaast: geen ondertitels")
# B572: the place was only written when the window closed. The battery can run out in the middle of a film.
place = lambda: vd.lees_json(rk.PLEKKEN).get(lang, {}).get("pos", 0)   # noqa: E731
_wait = v._onthoud_klok.interval()
v.speler.setPosition(30_000)
wacht(lambda: v.speler.position() >= 30_000, 3)
v._onthoud_klok.start(100)
klopt(_wait == 30_000 and wacht(lambda: place() >= 30_000, 3), f"B572: every 30 seconds the place is on the disk ({_wait}, {place()})")
v._onthoud_klok.start(_wait)
v.speler.setPosition(20_000)
wacht(lambda: 20_000 <= v.speler.position() < 30_000, 3)
v.speler.pause()
klopt(20_000 <= place() < 30_000, f"B572: and as soon as you pause ({place()})")
v.speler.play()
v.terug()
klopt(v.stapel.currentWidget() is v.p_overzicht and v.speler.playbackState() != P.PlayingState,
      "Backspace/terug: naar het overzicht, de video staat stil")
klopt(abs((v.plekken.voortgang(lang) or 0) - 0.5) < 0.05, f"halverwege onthouden ({v.plekken.voortgang(lang)})")
plank = [v.plank.item(i).data(rk.DATA) for i in range(v.plank.count())]
klopt(plank == [lang] and v.plank.isVisibleTo(v) and v.k_verder.isVisibleTo(v),
      f"bovenaan 'Verder kijken' met die video ({[Path(x).name for x in plank]})")
meta = v.plank.item(0).data(rk.DATA + 2)
klopt(meta.startswith("nog "), f"op de kaart: hoeveel er nog over is ({meta!r})")
_line = on_card(v.plank, v.plank.item(0))
klopt([_line.pixelColor(rk.PB * n // 4, rk.PH - 2) == QColor(rk.K["accent"]) for n in (1, 3)] == [True, False],
      "and the line at the bottom of its picture is red up to where you were")
serie = next(v.lijst.item(i) for i in range(v.lijst.count()) if v.lijst.item(i).text() == "Aflevering 1")
klopt(serie.data(rk.DATA + 2).startswith("Serie · "), f"een video in een submap: de map op de kaart ({serie.data(rk.DATA + 2)!r})")
v.zoekveld.setText("afl")
klopt(not v.plank.isVisibleTo(v), "tijdens zoeken: geen 'Verder kijken'")
v.zoekveld.setText("")
KDEGLOBALS.write_text("[RecentDocuments]\nUseRecent=false\n")
kept = rk.PLEKKEN.read_text()
v.vul_plank()
klopt(v.plank.count() == 0 and not v.k_verder.isVisibleTo(v), "B299 remembering is off: no 'Continue watching'")
KDEGLOBALS.unlink()
rk.PLEKKEN.write_text(kept)
v.vul_plank()
def plays_at() -> int:
    """Where the video that was opened now plays (ms). Until its first picture, Qt still gives the position of before."""
    wacht(lambda: v.speler.mediaStatus() == S.BufferedMedia, 5)
    moved = []
    c = v.speler.positionChanged.connect(moved.append)
    wacht(lambda: len(moved) > 1, 3)
    v.speler.disconnect(c)
    return moved[-1] if moved else -1


v.open_video(lang)
_at = plays_at()
klopt(16_000 <= _at < 20_000 and v.k_begin.isVisibleTo(v.s_boven) and "Verder bij 0:17" in v.osd.text(),
      f"opnieuw openen: verder waar je was, met een knop 'Vanaf het begin' ({_at} ms)")
# B556: Qt says 'loaded' of the video that it stops too, and that was taken for the new one. The picture said 'Verder bij
# 0:17', or nothing after a shorter video, and the film began at the beginning.
maak(TMP / "Long.mp4", 60)
_at = []
for other in (VIDEOS / "Film.mp4", TMP / "Long.mp4"):
    for back in (True, False):
        v.open_video(str(other))
        plays_at()
        if back:
            v.terug()
        v.plekken.onthoud(lang, 20_000, 40_000)
        v.osd.setText("")
        v.open_video(lang)
        _at.append((plays_at() // 1000, v.k_begin.isVisibleTo(v.s_boven), v.osd.text()))
klopt(_at == [(17, True, "Verder bij 0:17")] * 4, f"B556: also with another video before it, a film goes on where you were ({_at})")
klopt(is_pill(v, v.k_begin) and v.k_begin.height() == 32, "B603: 'From the start' has round ends, like every button "
      f"({v.k_begin.width()} x {v.k_begin.height()})")
v.k_begin.click()
klopt(wacht(lambda: v.speler.position() < 1500, 3) and v.plekken.hervat(lang) == 0, "'Vanaf het begin' werkt")
# B575: another film under the same name (a new recording over the old one) started in the middle, where the old one was.
rec = TMP / "Recording.mp4"
_found = []
for new, length in ((VIDEOS / "Lang.mp4", 40), (None, 30)):
    if new:
        shutil.copy(new, rec)
    else:
        maak(rec, length)
    v.videos.append(str(rec))
    v.maker.seen[str(rec)] = vd.look_at(str(rec))                 # as when it was found
    v.maker.duren[vd.plaatje_naam(str(rec))] = length * 1000      # as when its card has its picture
    v.vul_plank()
    _found.append([str(rec) in [v.plank.item(i).data(rk.DATA) for i in range(v.plank.count())]])
    v.osd.setText("")
    v.open_video(str(rec))
    _found[-1] += [plays_at() < 5000, v.k_begin.isVisibleTo(v.s_boven), v.osd.text()]
    v.speler.setPosition(20_000)
    wacht(lambda: v.speler.position() >= 20_000, 3)
    v.terug()
    _found[-1].append(str(rec) in [v.plank.item(i).data(rk.DATA) for i in range(v.plank.count())])
klopt(_found == [[False, True, False, "", True]] * 2, f"B575: another film under the same name starts at its beginning ({_found})")
v.vergeet(str(rec))
v.videos = [p for p in v.videos if p != str(rec)]
v.open_video(lang)
plays_at()
v.speler.setPosition(25_000)
wacht(lambda: v.speler.position() >= 25_000, 3)
v.close()
klopt(vd.Plekken(rk.PLEKKEN).hervat(lang) >= 20_000 and json.loads(rk.INSTELLINGEN.read_text())["volume"] == oud_vol - 5,
      "sluiten: waar je was en het volume zijn bewaard")

# De volgende aflevering.
v = rk.Videos([str(VIDEOS / "Serie")])
v.show()
a1, a2, a10 = (str(VIDEOS / "Serie" / n) for n in ("Aflevering 1.mkv", "Aflevering 2.mkv", "Aflevering 10.mkv"))
klopt(v.huidig == a1 and v.speelt_pagina(), "een map openen: de eerste aflevering speelt")
klopt(v.s_map == "Serie" and v.s_titel.text() == "Aflevering 1 · Serie" and v.s_titel.isVisibleTo(v.s_boven),
      f"in the bar over the video: the name and the folder of the series ({v.s_titel.text()!r})")
klopt(v.a_volgende.isEnabled() and not v.a_vorige.isEnabled(), "de eerste: wel 'volgende', geen 'vorige'")
klopt(wacht(lambda: v.speler.duration() > 0, 5), "geladen")
v.speler.setPosition(v.speler.duration() - 200)
klopt(wacht(lambda: v.speler.mediaStatus() == S.EndOfMedia, 6) and v.k_hierna.isVisibleTo(v.s_boven)
      and "Aflevering 2" in v.k_hierna.text(), "aan het eind: een knop 'Volgende: Aflevering 2'")
app.processEvents()
klopt(v.k_hierna.height() == v.k_hierna.sizeHint().height() == 32 and is_pill(v, v.k_hierna),
      f"B616: that button has room for its words, and round ends ({v.k_hierna.width()} x {v.k_hierna.height()})")
# That button has the accent colour: its words and its icon are clear in every theme (as on "Open another video").
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402

_other = v.foutvlak.findChild(QPushButton, "pil_hoofd")
for _theme in ("", *bugos_ui.CONTRAST_THEMES):
    bugos_ui.zet_thema(False, app, zwart=False, contrast=_theme)
    _image, _w, _h = v.k_hierna.grab().toImage(), v.k_hierna.width(), v.k_hierna.height()
    _seen = [mark_on(_image, bugos_ui.K["accent"], QRect(bugos_ui.px(12), 0, bugos_ui.px(24), _h)),
             mark_on(_image, bugos_ui.K["accent"], QRect(_w // 3, 0, _w * 2 // 3, _h)),
             mark_on(_other.grab().toImage(), bugos_ui.K["accent"])]
    klopt(min(_seen) >= (6 if _theme else 3.5), f"{_theme or 'light'}: the icon and the words on 'Next' and on 'Open "
          f"another video' are clear ({', '.join(f'{x:.1f}' for x in _seen)}:1)")
    # On the dark film: how far you are, and the button of the playlist while that is open.
    _line = v.tijdbalk.schuif
    _line.set_place(_line.length // 2)
    v.queue, _queue = [a1], v.queue
    v.toggle_panel()
    app.processEvents()
    _image = v.grab().toImage()
    _at = [_line.mapTo(v, QPoint(_line.width() * part // 4, _line.height() // 2)) for part in (1, 3)]
    _seen_part, _rest = (max((_image.pixelColor(p.x(), p.y() + dy).name() for dy in (-1, 0, 1)), key=luminance) for p in _at)
    _button = mark_on(_image, "#000000", QRect(v.k_lijst.mapTo(v, QPoint(0, 0)), v.k_lijst.size()))
    klopt(v.paneel.isVisible() and ratio(_seen_part, _rest) >= 1.5 and _button >= 3,
          f"{_theme or 'light'}: on the film you see how far you are ({_seen_part} and {_rest}, {ratio(_seen_part, _rest):.1f}:1) "
          f"and the button of the open playlist ({_button:.1f}:1)")
    v.toggle_panel()
    v.queue = _queue
bugos_ui.zet_thema(False, app, contrast="")
v.k_hierna.click()
klopt(v.huidig == a2 and not v.k_hierna.isVisibleTo(v.s_boven), "de knop speelt aflevering 2")
v._step = lambda _n: str(VIDEOS / "Serie" / "Tom & Jerry.mkv")   # B393
v._status(S.EndOfMedia)
del v._step
klopt(QAction(v.k_hierna.text()).iconText() == "Volgende: Tom & Jerry",
      f"B393: the button for the next video keeps the & of its name ({v.k_hierna.text()!r})")
v.k_hierna.hide()
toets(v, Qt.Key.Key_N, tekst="n")
klopt(v.huidig == a10 and not v.a_volgende.isEnabled(), "N: aflevering 10, de laatste (dus geen 'volgende')")
toets(v, Qt.Key.Key_N, Qt.KeyboardModifier.ShiftModifier, "N")
klopt(v.huidig == a2, "Shift+N: terug naar aflevering 2")
v.tweede_start([str(VIDEOS / "Film.mp4")])
klopt(v.huidig == film, "nog een keer starten met een video (dubbelklik in Bestanden): die speelt in dit venster")

# The playlist.
v.terug()
_away, _stat = str(TMP / "away.mp4"), os.stat


def _host_down(path, *a, **k):
    if path == _away:
        raise OSError(errno.EHOSTDOWN, "Host is down")
    return _stat(path, *a, **k)


os.stat = _host_down
v.tweede_start([_away])
wacht(lambda: v.o_banner.tekst.text())
os.stat = _stat
klopt(v.o_banner.tekst.text() == rk.out_of_reach(),
      f"B725: a video on a network drive that is gone: not 'There is no video in there.' ({v.o_banner.tekst.text()!r})")
v.melding("")
_drives, _wait, rk.ANSWER_MS = [threading.Event(), threading.Event()], rk.ANSWER_MS, 20
for drive in _drives:
    v._reach(drive.wait, lambda _done: None)
_told = [wacht(lambda: v.o_banner.tekst.text() == rk.out_of_reach(), 2)]
wacht(lambda: False, 0.1)
for drive in _drives:                    # one drive answers after all, and then the other one
    drive.set()
    wacht(lambda: False, 0.1)
    _told.append(v.o_banner.isVisible())
_drives = threading.Event()
v._reach(_drives.wait, lambda _done: None)
wacht(lambda: v.o_banner.isVisible(), 2)
v.melding("Bewaard.", "goed")
_drives.set()
wacht(lambda: False, 0.1)
_told.append(v.o_banner.tekst.text())
v.melding("")
rk.ANSWER_MS = _wait
klopt(_told == [True, True, False, "Bewaard."],
      f"B663: the message about a drive goes when they all answer after all, and another message stays ({_told})")
klopt(not v.q_kop.isVisibleTo(v.o_inhoud) and not v.k_lijst.isVisibleTo(v.s_onder), "no playlist: nothing about it")
v.add_to_queue([film, a10])
klopt(v.queue == [film, a10] and v.q_kop.isVisibleTo(v.o_inhoud) and v.q_plank.count() == 2
      and "2 video's" in v.q_aantal.text(), "add two videos: the playlist shows on the overview")
v.add_to_queue([film])
klopt(v.queue == [film, a10], "the same video twice: only once")
v.add_to_queue([a1], next_=True)
klopt(v.queue == [film, a1, a10], "'play next': right after the video that is open (Film)")
v.move_in_queue(a1, -1)
klopt(v.queue == [a1, film, a10], "move a video up")
klopt(json.loads(rk.INSTELLINGEN.read_text())["afspeellijst"] == [a1, film, a10], "the playlist is saved")
v.k_q_speel.click()
klopt(v.huidig == a1 and v.k_lijst.isVisibleTo(v.s_onder) and "afspeellijst" in v.a_volgende.text(),
      "'Play': the first, 'next' in the menu follows the playlist")
toets(v, Qt.Key.Key_N, tekst="n")
klopt(v.huidig == film, "N: the next in the playlist (not the next in the folder)")
toets(v, Qt.Key.Key_P, tekst="p")
klopt(v.paneel.isVisibleTo(v) and v.p_lijst.count() == 3 and v.p_lijst.item(1).font().weight() == QFont.Weight.DemiBold,
      "P: the playlist on the right, what plays in bold")
klopt(v.paneel.parent() is not v.doek and v.paneel.geometry().left() >= v.doek.geometry().right(),
      "the panel sits next to the video, not over it")
klopt(v.p_aantal.text() == "3 video's" and v.paneel_regel(film) == "Speelt nu" and v.paneel_regel(a10) == "Hierna"
      and v.paneel_regel(a1) == "Video's › Serie", "panel: '3 video's', 'Speelt nu', 'Hierna', and the folder")
klopt(wacht(lambda: v.speler.duration() > 0, 5), "loaded")
v.speler.setPosition(v.speler.duration() - 200)
klopt(wacht(lambda: v.huidig == a10, 8) and not v.k_hierna.isVisibleTo(v.s_boven),
      "at the end: the next one in the playlist plays by itself")
klopt(not v.a_volgende.isEnabled(), "the last one: no 'next'")
_opened, _open = [], v.open_video
v.open_video = lambda pad, *a: (_opened.append(pad), _open(pad, *a))
_spot = v.p_lijst.visualItemRect(v.p_lijst.item(0)).center()
with contextlib.redirect_stderr(io.StringIO()) as _said:
    QTest.mouseClick(v.p_lijst.viewport(), Qt.MouseButton.LeftButton, pos=_spot)
    QTest.mouseDClick(v.p_lijst.viewport(), Qt.MouseButton.LeftButton, pos=_spot)
    app.processEvents()
del v.open_video
klopt(v.huidig == a1 and _opened == [a1] and not _said.getvalue(),
      f"double-click in the panel: that video, once ({[Path(p).name for p in _opened]}, {_said.getvalue()[-90:]!r})")
toets(v, Qt.Key.Key_P, tekst="p")
klopt(not v.paneel.isVisibleTo(v), "P again: the panel goes away")
# B664: that list without a mouse. The arrows went to the volume, so you could look at it, but not choose a video in it.
v.activateWindow()
v.doek.setFocus()
v.wissel_vol_scherm()
_volume = v.volume.waarde
press(Qt.Key.Key_P)
_row = [v.p_lijst.currentRow()]
_told = [QApplication.focusWidget() is v.p_lijst, v.p_lijst.property("ring") is True]
for k in (Qt.Key.Key_Down, Qt.Key.Key_End, Qt.Key.Key_Down, Qt.Key.Key_Up):
    press(k)
    _row.append(v.p_lijst.currentRow())
klopt(_told == [True, True] and _row == [0, 1, 2, 2, 1] and v.volume.waarde == _volume,
      f"B664: with P you are in the playlist, at the video that plays, and the arrows go along the videos ({_told}, {_row})")
wacht(lambda: v.speler.playbackState() == P.PlayingState, 5)
press(Qt.Key.Key_Space)
press(Qt.Key.Key_M)
klopt(v.speler.playbackState() == P.PausedState and v.volume.uit and QApplication.focusWidget() is v.p_lijst
      and v.p_lijst.currentRow() == 1, "B664: the other keys are still for the film")
press(Qt.Key.Key_M)
press(Qt.Key.Key_Return)
klopt(v.huidig == film and QApplication.focusWidget() is v.p_lijst and v.p_lijst.currentRow() == 1,
      f"B664: Enter plays that video, and you can go on in the list ({Path(v.huidig).name}, {v.p_lijst.currentRow()})")
_lines = QAccessible.queryAccessibleInterface(v.p_lijst)
_lines = [[_lines.child(i).text(kind) for kind in (QAccessible.Text.Name, QAccessible.Text.Description)] for i in range(3)]
_wrong = screen_reader.wrong_rows(v.p_lijst, Qt.Key.Key_Down, Qt.Key.Key_Up)
klopt(_lines == [["Aflevering 1", "Video's › Serie"], ["Film", "Speelt nu"], ["Aflevering 10", "Hierna"]] and not _wrong,
      f"B664: a screen reader hears the video you are on, and which one plays now or is next ({_lines}, {_wrong})")
v.move_in_queue(film, 1)
_row = [v.p_lijst.currentRow()]
v.remove_from_queue(film)
_row.append(v.p_lijst.currentRow())
v.add_to_queue([film])
wacht(lambda: v.queue == [a1, a10, film], 2)
v.move_in_queue(film, -1)
klopt(_row == [2, 1] and v.queue == [a1, film, a10] and QApplication.focusWidget() is v.p_lijst,
      f"B664: when the playlist changes, you stay at the video where you were, or at the one that took its place ({_row})")
v.terug()
v.lijst.setFocus()
v.open_video(a2)
_told = [QApplication.focusWidget() is v.doek]
v.p_lijst.setCurrentRow(-1)              # (as when Videos has just started)
for _ in range(2):
    press(Qt.Key.Key_P)
_told += [QApplication.focusWidget() is v.p_lijst, v.p_lijst.currentRow() == 0]
klopt(_told == [True] * 3, "B664: a video from the overview: the keys are for that video; and when it is not in the "
      f"playlist, P brings you to the first one there ({_told})")
v.wissel_vol_scherm()
_told = []
for _ in range(2):
    press(Qt.Key.Key_Escape)
    _told.append((v.paneel.isVisibleTo(v), v.isFullScreen(), QApplication.focusWidget() is v.doek))
klopt(_told == [(False, True, True), (False, False, True)],
      f"B664: Esc closes the playlist, and only the next one leaves full screen ({_told})")
QTest.mouseClick(v.k_lijst, Qt.MouseButton.LeftButton)
press(Qt.Key.Key_Down)
_told = [v.paneel.isVisibleTo(v), v.volume.waarde < _volume]
press(Qt.Key.Key_Escape)
klopt(_told == [True, True] and not v.paneel.isVisibleTo(v),
      f"B664: opened with the mouse, the arrows are still for the volume, and Esc closes it too ({_told})")
v.volume.zet(_volume)
v.remove_from_queue(a10)
v.clear_queue()
klopt(v.queue == [] and not v.k_lijst.isVisibleTo(v.s_onder), "clear the playlist")
# Several videos at once from Files: they become the playlist.
v.tweede_start([a2, film])
klopt(v.queue == [a2, film] and v.huidig == a2, "open two videos at once: a playlist, the first plays")
(TMP / "lijst.m3u").write_text(f"{film}\n{TMP / 'weg.mkv'}\n{a1}\n")
v.tweede_start([str(TMP / "lijst.m3u")])
klopt(v.queue == [film, a1] and v.huidig == film, "an .m3u with videos: its videos as the playlist")
v.clear_queue()

# Kapot.
v.open_video(str(VIDEOS / "kapot.mp4"))
klopt(wacht(lambda: v.foutvlak.isVisibleTo(v), 6) and not v.k_groot.isVisible() and v.fout_tekst.text() ==
      "'kapot' kan niet afgespeeld worden.\nHet bestand is misschien beschadigd of niet helemaal gedownload.",
      f"een kapotte video: een vlak in het midden met wat er is ({v.fout_tekst.text()!r})")
klopt(abs(v.foutvlak.geometry().center().x() - v.doek.rect().center().x()) <= 1,
      f"and really in the middle ({v.foutvlak.geometry().getRect()} on {v.doek.width()})")
# B574: that was half in English, and the same for every file: also for one that is gone, VLC was the advice.
maak(TMP / "codec.avi", 2)
(TMP / "codec.avi").write_bytes((TMP / "codec.avi").read_bytes().replace(b"FMP4", b"ZZZZ").replace(b"fmp4", b"zzzz"))
(TMP / "folder.mp4").mkdir()
_told = []
for n in ("codec.avi", "gone.mp4", "folder.mp4"):
    v.open_video(str(TMP / n))
    wacht(lambda: v.foutvlak.isVisibleTo(v), 6)
    _told.append(v.fout_tekst.text())
klopt(_told == ["'codec' kan niet afgespeeld worden.\nVLC uit de Winkel kan meer soorten video aan.",
                "'gone' is niet gevonden.\nMisschien is het bestand verplaatst of verwijderd.",
                "'folder' kan niet geopend worden.\nMisschien heb je geen toegang tot dit bestand."],
      f"B574: a kind of video that BugOS does not know, a file that is gone, one that you may not open ({_told})")
_pills = v.foutvlak.findChildren(QPushButton)
klopt(len(_pills) == 2 and all(is_pill(v, b) and b.height() == 32 for b in _pills),
      f"B603: the buttons there have round ends too ({', '.join(b.text() for b in _pills)})")
# With a font of your own the lines are lower or higher than with Inter. The buttons were then 31 px high, without round
# ends (Qt leaves those out when a corner is more than half the height), or 34.
_sizes = {}
for _px in (10, 13, 14):
    v.foutvlak.setStyleSheet(f"QPushButton {{ font-size: {_px}px; }}")
    app.processEvents()
    _sizes[_px] = [(b.height(), is_pill(v, b)) for b in _pills]
v.foutvlak.setStyleSheet("")
klopt(all(x == [(32, True)] * 2 for x in _sizes.values()), f"B603: and are 32 px high with every font ({_sizes})")
# Under the mouse, the buttons in the bar with only an icon are circles, and the two with a number are pills: five were squares.
_round = {}
v._toon_balken(blijf=True)
v.k_lijst.show()
app.processEvents()
for b in (v.k_speel, v.k_terugspoel, v.k_vooruit, v.volume.knop, v.k_lijst, v.k_meer, v.k_vol):
    _spot = QPointF(b.rect().center())
    for _event in (QEnterEvent(_spot, _spot, _spot),
                   QMouseEvent(QEvent.Type.MouseMove, _spot, QPointF(b.mapToGlobal(b.rect().center())), Qt.MouseButton.NoButton,
                               Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)):
        QApplication.sendEvent(b, _event)
    _round[b.accessibleName()] = is_pill(v, b)
    QApplication.sendEvent(b, QEvent(QEvent.Type.Leave))
v._knoppen_bij()
klopt(all(_round.values()), f"B603: the buttons in the bar are round under the mouse ({_round})")

# B556: open the same file again. Qt skips the address it has already, so a file that did not play did nothing at all the
# second time, and a file that was replaced since stayed the old one.
copy = TMP / "Copy.mp4"
copy.write_bytes((VIDEOS / "kapot.mp4").read_bytes())
_again = []
for _ in range(2):
    v.open_video(str(copy))
    _again.append(wacht(lambda: v.foutvlak.isVisibleTo(v), 6))
    v.terug()
for new, length in ((VIDEOS / "Lang.mp4", 40), (VIDEOS / "Film.mp4", 6)):   # the copy is complete now, and then another video
    shutil.copy(new, copy)
    v.open_video(str(copy))
    _again.append(wacht(lambda: v.speler.position() > 0 and round(v.speler.duration() / 1000) == length, 4))
klopt(_again == [True] * 4, f"B556: the same file again: the error again, the complete file, the new file ({_again})")
shutil.copy(VIDEOS / "Lang.mp4", copy)
v.open_video(str(copy))
wacht(lambda: v.speler.position() > 0)
v.speler.setPosition(30_000)
wacht(lambda: v.speler.position() >= 30_000)
v.open_video(str(copy))
_there = plays_at() >= 27_000
v.terug()
v.open_video(str(copy), vanaf_begin=True)
klopt((_there, wacht(lambda: 0 < v.speler.position() < 5000, 4)) == (True, True),
      f"B556: the same video again goes on where it was, and 'from the beginning' starts at 0:00 ({v.speler.position()})")
v.terug()

# Een map toevoegen.
extra = TMP / "Extra"
extra.mkdir()
shutil.copy(VIDEOS / "Serie" / "Aflevering 1.mkv", extra / "Huisfilm.mkv")
v.map_toevoegen(str(extra))
v.wacht_op_zoeken()
klopt(any(p.endswith("Huisfilm.mkv") for p in v.videos) and str(extra) in v.inst["mappen"], "een map toevoegen")
v.map_weghalen(str(extra))
v.wacht_op_zoeken()
klopt(not any(p.endswith("Huisfilm.mkv") for p in v.videos), "en weer weghalen")

# B558: 'Add folder' while Videos is still looking (the first thing you do with a new Videos): the search that ran did not
# know the folder, and no other one came.
_real, _busy, _most = vd.look_in, [], []


def _slow(folder, *a):
    _busy.append(folder)
    _most.append(_busy.count(folder))
    time.sleep(0.5)                  # a large disk
    _busy.remove(folder)
    return _real(folder, *a)


vd.look_in = _slow
v.zoek_videos()
wacht(lambda: bool(_busy))
_t = time.monotonic()
v.map_toevoegen(str(extra))
_t = time.monotonic() - _t
wacht(lambda: not v._searching, 5)
klopt(any(p.endswith("Huisfilm.mkv") for p in v.videos) and len(v.videos) == 7 and max(_most) == 1 and _t < 0.3,
      f"B558: a folder added while Videos looks for videos: its videos are there ({len(v.videos)}, {_most}, {_t:.1f} s)")
v.zoek_videos()
wacht(lambda: bool(_busy))
v.map_weghalen(str(extra))
v.close()
app.processEvents()
klopt(not v._searching, "and no new search when Videos closes meanwhile")
vd.look_in = _real

# B663: a network drive that is off does not answer at all: whoever looks at a file on it waits for good. One video of such a
# drive in the playlist, and Videos had no window. Here in a program of its own, where nothing on the drive answers before
# answers(): a pipe without a writer does that to Qt, and silent() to Python.
SILENT_DRIVE = f"""
import builtins, importlib.machinery, importlib.util, io, json, os, sys, threading, time
from pathlib import Path
sys.path.insert(0, {str(ROOT / "system_files/usr/lib/bugos/python")!r})
NAS, HERE, FILES = Path.home() / "nas", Path.home() / "Videos", Path({str(TMP / "b663")!r})
FILM, ONE, TWO, GOOD = map(str, (NAS / "Film.mkv", NAS / "Series/1.mkv", NAS / "Series/2.mkv", HERE / "Good.mkv"))
there, whole, open_it = threading.Event(), {{}}, os.open      # (whole: the film behind a pipe, see B667)

def silent(real):
    def ask(path, *a, **k):
        if not isinstance(path, int) and os.fsdecode(path).startswith(str(NAS)):
            there.wait()
            path = whole.get(os.fsdecode(path), path)
        return real(path, *a, **k)
    return ask
for name in ("stat", "lstat", "scandir", "listdir", "open", "readlink", "mkdir"):
    setattr(os, name, silent(getattr(os, name)))
builtins.open = io.open = silent(open)

def answers(yes=True):
    there.clear()
    for f in FILES.rglob("*.*"):
        to = NAS / f.relative_to(FILES)
        os.unlink(to)
        os.link(f, to) if yes else os.mkfifo(to)
    there.set() if yes else None

loader = importlib.machinery.SourceFileLoader("videos_app", {str(ROOT / "system_files/usr/bin/bugos-videos")!r})
rk = importlib.util.module_from_spec(importlib.util.spec_from_loader("videos_app", loader))
loader.exec_module(rk)
rk.videomap, rk.ANSWER_MS = lambda: HERE, 300
from PySide6.QtCore import QEventLoop, QTimer
app = rk.maak_app("bugos-videos", "bugos-videos.desktop", ["test"])
rk.CONFIG.mkdir(parents=True)
rk.INSTELLINGEN.write_text(json.dumps(dict(volume=0, mappen=[str(NAS), str(HERE)], afspeellijst=[FILM, ONE])))
rk.PLEKKEN.write_text(json.dumps({{FILM: dict(pos=20_000, duur=60_000, tijd=1)}}))

def wait(until, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        loop = QEventLoop()
        QTimer.singleShot(20, loop.quit)
        loop.exec()
    return bool(until())

def says(w):
    here = (w.fout_tekst if w.foutvlak.isVisible() else w.osd) if w.speelt_pagina() else w.o_banner.tekst
    return here.isVisible() and here.text() == rk.out_of_reach()

def plays(w, film):
    return wait(lambda: w.huidig == film and w.doek.heeft_beeld() and w.speler.position() > 0 and not says(w))

def window(*args):
    w = rk.Videos(list(args))
    w.maker._klok.setInterval(300)
    w.show()
    return w

answers(False)
"""


def silent_drive(body: str, seconds: int = 60) -> tuple[int, str]:
    """(exit code, output) of this piece of test; the exit code is -1 when the window stands still."""
    home = Path(tempfile.mkdtemp(prefix="b663-", dir=TMP))
    shutil.copytree(TMP / "b663", home / "nas")
    (home / "Videos").mkdir()
    shutil.copy(TMP / "b663" / "Series" / "1.mkv", home / "Videos" / "Good.mkv")
    env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache")}
    try:
        r = subprocess.run([sys.executable, "-u", "-c", SILENT_DRIVE + body], capture_output=True, text=True,
                           timeout=seconds, env=env)
    except subprocess.TimeoutExpired as e:
        return -1, f"it stands still, after: {(e.stdout or b'').decode().strip()}"
    return r.returncode, r.stdout.strip() or r.stderr.strip()[-300:]


(TMP / "b663" / "Series").mkdir(parents=True)
maak(TMP / "b663" / "Film.mkv", 60)
(TMP / "b663" / "Film.nl.srt").write_text("1\n00:00:00,000 --> 00:01:00,000\nHallo\n")
maak(TMP / "b663" / "Series" / "1.mkv", 20)
maak(TMP / "b663" / "Series" / "2.mkv", 20)

_code, _out = silent_drive("""
w = window()                                    # a playlist of last time, and a place in a film
print(wait(lambda: says(w)), wait(lambda: w.videos == [GOOD] and w.maker.plaatje(GOOD)[0]), w.queue == [FILM, ONE])
w.open_video(FILM)
print(wait(lambda: says(w)))
w.terug()
answers()
print(wait(lambda: len(w.videos) == 4 and w.maker.plaatje(FILM)[0]), w.speelt_pagina(), w.speler.source().isEmpty())
w.open_video(FILM)
print(plays(w, FILM), wait(lambda: w.speler.position() > 15_000, 3), w.doek.tekst)
""")
klopt(_code == 0 and _out.split("\n") == ["True True True", "True", "True False True", "True True Hallo"],
      f"B663: with a playlist from a network drive that is off Videos opens, with the videos that are there, and says what is wrong; "
      f"what you went back from does not play later on, and it all works when the drive answers after all ({_code}, {_out!r})")
_code, _out = silent_drive("""
w = window(TWO)                                 # from Files
print(wait(lambda: says(w)))
w.open_video(GOOD)
print(plays(w, GOOD))
w.add_to_queue([TWO])
w.kies_ondertitel(("bestand", FILM[:-3] + "nl.srt"))
w.tweede_start([TWO])                           # and once more, or dropped on the window
print(wait(lambda: says(w)), w.huidig == GOOD)
answers()
print(plays(w, TWO), TWO in w.queue)
w.remove_from_queue(TWO)
print(w._step(-1) == ONE)                       # the one before it in the folder
answers(False)
w.add_to_queue([ONE])
QTimer.singleShot(500, w.close)
sys.exit(rk.uitvoeren(app, w))
""")
klopt(_code == 0 and _out.split("\n") == ["True", "True", "True True", "True True", "True"],
      f"B663: a film from Files on such a drive opens when it answers, what you chose meanwhile plays, and Videos closes ({_code}, {_out!r})")

# B667: the drive stops answering while a film plays from it, or while Qt has it for its small picture. At the next film and at
# the end Qt waited for that drive, for good, and the window with it. A pipe with only the first seconds does that to Qt.
_code, _out = silent_drive("""
import fcntl
from PySide6.QtMultimedia import QAudioOutput
NEW, leave = str(HERE / "New.mkv"), os._exit

def plays_half(film):
    whole[film] = str(FILES / Path(film).relative_to(NAS))
    os.unlink(film)
    os.mkfifo(film)
    pipe = open_it(film, os.O_RDWR)
    fcntl.fcntl(pipe, fcntl.F_SETPIPE_SZ, 1 << 18)
    data = open(film, "rb").read()
    os.write(pipe, data[:len(data) // 7])
    return pipe

def goes_on(film, pipe):
    os.unlink(film)
    os.link(whole.pop(film), film)
    there.set()
    os.close(pipe)
answers()
w = window()
w.speler._still.setInterval(300)           # (that long without anything new, and it says so)
wait(lambda: len(w.videos) == 4 and all(w.maker.plaatje(film)[0] for film in w.videos))
pipe = plays_half(ONE)
w.open_video(ONE)
print(plays(w, ONE), end=" ")
there.clear()
print(wait(lambda: says(w)), end=" ")
slow = []
for film in (TWO, FILM, GOOD):
    start = time.monotonic()
    w.open_video(film)
    slow.append(time.monotonic() - start > 1)
    wait(lambda: False, 0.3)
print(slow, plays(w, GOOD), len(w.speler.aside), [p.audioOutput() for p in w.speler.aside], len(w.findChildren(QAudioOutput)), end=" ")
goes_on(ONE, pipe)
print(wait(lambda: not w.speler.aside), w.speler.playbackState().name)

w.terug()                                  # the small picture of one that stops, and then of a good one
os.utime(TWO, (1, 1))
os.link(GOOD, NEW)
os.utime(NEW, (2, 2))
pipe, real = plays_half(TWO), w.maker.speler.setSource
w.maker.speler.setSource = lambda url: (real(url), url.toLocalFile() == TWO and there.clear())
w.maker.vraag(TWO), w.maker.vraag(NEW)
print(wait(lambda: not there.is_set()), wait(lambda: w.maker.plaatje(NEW)[0]), len(w.maker.speler.aside), end=" ")
goes_on(TWO, pipe)
print(wait(lambda: not w.maker.speler.aside))

rk.vd.HERVAT_VANAF_MS = 500                # and it closes
pipe = plays_half(FILM)
w.plekken.vergeet(FILM)
w.open_video(FILM)
wait(lambda: w.speler.position() > 1000)
there.clear()
os._exit = lambda code: (print(w.isVisible(), rk.vd.lees_json(rk.PLEKKEN)[FILM]["pos"] > 1000, flush=True), leave(code))
QTimer.singleShot(100, w.close)
sys.exit(rk.uitvoeren(app, w))
""")
klopt(_code == 0 and _out.split("\n") == ["True True [False, False, False] True 1 [None] 1 True PlayingState", "True True 1 True", "False True"],
      f"B667: the drive stops answering while a film plays: Videos says so, opens the next one, and closes ({_code}, {_out!r})")

# Geen video's: uitleg en een knop naar de map.
shutil.rmtree(VIDEOS)
v3 = rk.Videos([])
v3.show()
v3.wacht_op_zoeken()
klopt(v3.o_stapel.currentWidget() is v3.p_leeg and "Nog geen video's" in v3.leeg_titel.text(), "geen video's: uitleg")
gestart.clear()
v3.k_leeg_open.click()
klopt(gestart == [("bugos-files", str(VIDEOS))] and VIDEOS.is_dir(), "'Map Video's openen' (en hij wordt gemaakt)")
v3.close()

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
# Skip Qt's teardown: tearing down the widgets at interpreter exit can segfault (exit code 139 in CI)
# after every check has passed.
sys.stdout.flush()
os._exit(1 if fouten else 0)
