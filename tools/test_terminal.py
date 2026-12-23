#!/usr/bin/env python3
"""Test van de Terminal (bugos-terminal): het scherm en de stuurcodes, toetsen, plakken, de muis, het proces in een
pseudo-terminal, en het venster (tabbladen, kopiëren/plakken, zoeken, sluiten).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_terminal.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-terminal-test-"))
THUIS = TMP / "thuis"
(THUIS / ".config").mkdir(parents=True)
(THUIS / "Projecten").mkdir()
os.environ.pop("LC_ALL", None)
os.environ.update(HOME=str(THUIS), XDG_CONFIG_HOME=str(THUIS / ".config"), LANG="nl_NL.UTF-8", LC_CTYPE="C.UTF-8",
                  LANGUAGE="nl",
                  XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1", BUGOS_THEMA="licht", SHELL="/bin/bash", PS1="$ ")
os.environ.pop("PROMPT_COMMAND", None)
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_terminal as bt  # noqa: E402


def scherm(k: int = 20, r: int = 5, **kw) -> bt.Scherm:
    return bt.Scherm(k, r, **kw)


def regels(s: bt.Scherm) -> list[str]:
    return [r.tekst().rstrip() for r in s.regels]


def gezond(s: bt.Scherm) -> bool:
    return (len(s.regels) == s.rijen and 0 <= s.x < s.kolommen and 0 <= s.y < s.rijen
            and all(len(r.tekens) >= s.kolommen and len(r.tekens) == len(r.stijlen) for r in s.regels)
            and 0 <= s.boven <= s.onder < s.rijen)


# ===================================================================================================== kleuren
def lees_schema(pad: Path) -> dict[str, str]:
    uit, groep = {}, ""
    for regel in pad.read_text(encoding="utf-8").splitlines():
        if regel.startswith("["):
            groep = regel.strip("[]")
        elif regel.startswith("Color="):
            uit[groep] = "#%02X%02X%02X" % tuple(int(v) for v in regel[6:].split(","))
    return uit


for thema, bestand in (("licht", "BugOS"), ("donker", "BugOSDark")):
    sch = lees_schema(ROOT / f"system_files/usr/share/konsole/{bestand}.colorscheme")
    pal = bt.PALETTEN[thema]
    verwacht = [sch[f"Color{i}"] for i in range(8)] + [sch[f"Color{i}Intense"] for i in range(8)]
    if thema == "licht":
        verwacht[15] = "#FFFFFF"     # bewust anders: wit op een gekleurde balk (htop) blijft wit
    klopt(pal["ansi"] == verwacht and pal["achter"] == sch["Background"] and pal["voor"] == sch["Foreground"],
          f"kleuren ({thema}): dezelfde als het Konsole-profiel van BugOS (behalve fel wit in licht)")
klopt(bt.kleur256(16, []) == "#000000" and bt.kleur256(231, []) == "#FFFFFF" and bt.kleur256(196, []) == "#FF0000"
      and bt.kleur256(232, []) == "#080808" and bt.kleur256(255, []) == "#EEEEEE",
      "256 kleuren: de kubus van 6x6x6 en 24 grijzen")
klopt(bt.kleur_hex(bt.WARE_KLEUR + 0x123456, [], "#000000") == "#123456" and bt.kleur_hex(-1, [], "#ABCDEF") == "#ABCDEF",
      "ware kleuren en de gewone kleur")

# ===================================================================================================== tekst en cursor
s = scherm()
s.voer(b"hallo\r\nwereld")
klopt(regels(s)[:2] == ["hallo", "wereld"] and (s.x, s.y) == (6, 1), "tekst, Enter (CR LF) en de cursor")
s.voer(b"\x08\x08XY")
klopt(regels(s)[1] == "wereXY", "Backspace zet de cursor terug (overschrijven)")
s.voer(b"\r\n\tA\tB")
klopt(s.regels[2].tekens[8] == "A" and s.regels[2].tekens[16] == "B", "Tab gaat naar elke 8e kolom")
s = scherm(10, 3)
s.voer(b"0123456789")
klopt((s.x, s.y) == (9, 0) and s.regels[0].tekst() == "0123456789", "de laatste kolom: de cursor wacht daar")
s.voer(b"ab")
klopt(regels(s)[:2] == ["0123456789", "ab"] and s.regels[0].door, "pas de volgende letter loopt door (en het onthoudt dat)")
s = scherm(10, 3)
s.voer(b"0123456789\r\n")
klopt(regels(s)[1] == "" and s.y == 1 and not s.regels[0].door,
      "precies vol en dan Enter: geen lege regel ertussen (zoals xterm)")
s = scherm(10, 3)
s.voer(b"\x1b[?7l0123456789abc")
klopt(regels(s)[0] == "012345678c" and s.y == 0, "zonder doorlopen (?7l): alles op de laatste kolom")

s = scherm(20, 5)
s.voer(b"\x1b[3;5HX\x1b[HY\x1b[2;2fZ")
klopt(s.regels[2].tekens[4] == "X" and s.regels[0].tekens[0] == "Y" and s.regels[1].tekens[1] == "Z",
      "cursor ergens heen (CUP, H en f)")
s.voer(b"\x1b[3;10H\x1b[2A\x1b[3D\x1b[1B\x1b[5C")
klopt((s.x, s.y) == (11, 1), f"cursor omhoog, links, omlaag, rechts ({s.x},{s.y})")
s.voer(b"\x1b[99;99H")
klopt((s.x, s.y) == (19, 4), "cursor blijft binnen het scherm")
s.voer(b"\x1b[5G\x1b[2d")
klopt((s.x, s.y) == (4, 1), "kolom (G) en regel (d) los zetten")
s.voer(b"\x1b7\x1b[5;5H\x1b8")
klopt((s.x, s.y) == (4, 1), "cursor bewaren en terugzetten (ESC 7 / ESC 8)")
s.voer(b"\x1b[s\x1b[1;1H\x1b[u")
klopt((s.x, s.y) == (4, 1), "en met CSI s / CSI u")

# ===================================================================================================== wissen en invoegen
s = scherm(10, 3)
s.voer(b"abcdefghij\x1b[1;4H\x1b[K")
klopt(regels(s)[0] == "abc", "wis tot het eind van de regel (K)")
s.voer(b"\x1b[1;2H\x1b[1K")
klopt(regels(s)[0] == "  c", "wis tot de cursor (1K)")
s.voer(b"\r\n\x1b[41mxy\x1b[2K")
klopt(all(st.achter == 1 for st in s.regels[1].stijlen) and regels(s)[1] == "",
      "wissen houdt de achtergrondkleur van nu (zoals xterm)")
s = scherm(10, 3)
s.voer(b"abcdef\x1b[1;3H\x1b[2@")
klopt(regels(s)[0] == "ab  cdef", "spaties invoegen (@)")
s.voer(b"\x1b[3P")
klopt(regels(s)[0] == "abdef", "tekens weghalen (P)")
s.voer(b"\x1b[2X")
klopt(regels(s)[0] == "ab  f", "tekens wissen zonder te schuiven (X)")
s.voer(b"\x1b[4h12\x1b[4l")
klopt(regels(s)[0] == "ab12  f", "invoegmodus (4h)")
s = scherm(10, 4)
s.voer(b"1\r\n2\r\n3\r\n4\x1b[2;1H\x1b[L")
klopt(regels(s) == ["1", "", "2", "3"], "een regel invoegen (L)")
s.voer(b"\x1b[M")
klopt(regels(s) == ["1", "2", "3", ""], "een regel weghalen (M)")
s.voer(b"\x1b[2J")
klopt(regels(s) == ["", "", "", ""], "scherm wissen (2J)")
s.voer(b"x\x1bc")
klopt(regels(s) == ["", "", "", ""] and (s.x, s.y) == (0, 0), "alles opnieuw (ESC c)")
s.voer(b"q\x1b[b")
klopt(regels(s)[0] == "qq", "de vorige letter herhalen (REP)")

# ===================================================================================================== scrollen en geschiedenis
s = scherm(10, 3)
for i in range(6):
    s.voer(f"r{i}\r\n".encode())
klopt(regels(s) == ["r4", "r5", ""] and [r.tekst().rstrip() for r in s.geschiedenis] == ["r0", "r1", "r2", "r3"],
      "wat bovenaan wegschuift, komt in de geschiedenis")
klopt(s.regel_op(s.eerste).tekst().startswith("r0") and s.scherm_id() == 4, "elke regel heeft een vast nummer")
s.voer(b"\x1b[2;3r\x1b[3;1Hx\r\ny\r\nz")
klopt(regels(s) == ["r4", "y", "z"] and len(s.geschiedenis) == 4,
      "een scrollgebied (r): wat daar wegschuift, komt niet in de geschiedenis")
s.voer(b"\x1b[r\x1b[H\x1bM")
klopt(regels(s)[0] == "" and regels(s)[1] == "r4", "omhoog bovenaan (ESC M) schuift alles omlaag")
s.voer(b"\x1b[3J")
klopt(len(s.geschiedenis) == 0 and s.eerste == 4, "geschiedenis wissen (3J); de nummers blijven kloppen")
s = scherm(10, 2, geschiedenis=3)
for i in range(10):
    s.voer(f"{i}\r\n".encode())
klopt(len(s.geschiedenis) == 3 and s.eerste == 6 and s.regel_op(6).tekst().startswith("6"),
      "de geschiedenis heeft een maximum; de oudste regels vallen eraf")

# B465: a program can ask for any number of tabs. (Nine bytes in a file that you show with cat: the window stood still for seconds.)
s = scherm(80, 3)
_places = []
for _codes in (b"\r\x1b[5C\x1b[I", b"\r\x1b[5C\x1b[3I", b"\x1b[99I", b"\x1b[2Z", b"\x1b[Z", b"\x1b[99Z", b"\x1b[3I\x1b[g\x1b[Z\x1b[2I",
               b"\r\x1b[3g\x1b[I", b"\x1b[Z"):
    s.voer(_codes)
    _places.append(s.x)
klopt(_places == [8, 24, 79, 64, 56, 0, 40, 79, 0], f"tabs forward and back ({_places})")
s = scherm(80, 3)
_start = time.monotonic()
s.voer(b"\x1b[999999I\x1b[999999Z")
klopt(time.monotonic() - _start < 1 and s.x == 0, f"a million tabs are no work ({time.monotonic() - _start:.2f} s)")

# Het tweede scherm (vim, htop, less).
s = scherm(20, 3)
s.voer(b"prompt$ vim\x1b[?1049h\x1b[Hvim-tekst")
klopt(s.alt and regels(s)[0] == "vim-tekst", "tweede scherm aan (?1049h): leeg")
for i in range(5):
    s.voer(b"\r\nmeer")
klopt(len(s.geschiedenis) == 0, "op het tweede scherm komt niets in de geschiedenis")
s.voer(b"\x1b[?1049l")
klopt(not s.alt and regels(s)[0] == "prompt$ vim" and (s.x, s.y) == (11, 0),
      "tweede scherm uit: alles en de cursor weer zoals ervoor")
klopt(s.eerste_id() == s.eerste, "en de geschiedenis is weer zichtbaar")

# ===================================================================================================== kleuren en stijl
s = scherm(30, 2)
s.voer(b"\x1b[1;3;4;31;42ma\x1b[0mb\x1b[38;5;208mc\x1b[48;2;1;2;3md\x1b[38:2::10:20:30me\x1b[4:3mf")
st = [s.regels[0].stijlen[i] for i in range(6)]
klopt(st[0].vet and st[0].schuin and st[0].onder == 1 and st[0].voor == 1 and st[0].achter == 2,
      "vet, schuin, onderstreept, rood op groen")
klopt(st[1] is bt.GEWOON, "0m zet alles terug (en gewone vakjes delen één stijl)")
klopt(st[2].voor == 208 and st[3].achter == bt.WARE_KLEUR + 0x010203, "256 kleuren (38;5) en ware kleuren (48;2)")
klopt(st[4].voor == bt.WARE_KLEUR + 0x0A141E and st[5].onder == 3,
      "ook de vorm met dubbele punten (38:2::r:g:b) en een golfje (4:3)")
s.voer(b"\x1b[0;7;9;2;8;90;101mg\x1b[27;29;22;28;39;49mh")
g, h = s.regels[0].stijlen[6], s.regels[0].stijlen[7]
klopt(g.omgekeerd and g.door and g.zwak and g.verborgen and g.voor == 8 and g.achter == 9,
      "omgekeerd, doorgestreept, zwak, verborgen, felle kleuren")
klopt(not (h.omgekeerd or h.door or h.zwak or h.verborgen) and h.voor == -1 and h.achter == -1, "en weer uit")
s.voer(b"\x1b[38;5mi\x1b[38;2;300;0;0mj\x1b[mk")
klopt(s.regels[0].tekens[8:11] == ["i", "j", "k"], "rare kleurcodes: geen fout, gewoon doorgaan")

# ===================================================================================================== antwoorden
s = scherm(20, 5)
s.voer(b"\x1b[3;7H\x1b[6n\x1b[5n\x1b[c\x1b[>c")
klopt(bytes(s.antwoord) == b"\x1b[3;7R\x1b[0n\x1b[?62;22c\x1b[>1;115;0c",
      "antwoorden: waar is de cursor, gaat het goed, wat voor terminal ben je")
s.antwoord.clear()
s.voer(b"\x1b]11;?\x07\x1b]10;?\x1b\\")
klopt(bytes(s.antwoord) == b"\x1b]11;rgb:0b0b/0b0b/0d0d\x07\x1b]10;rgb:eded/eeee/f1f1\x1b\\",
      "de kleuren vragen (vim wil weten of het donker is)")
s.antwoord.clear()
s.voer(b"\x1b]52;c;aGFsbG8=\x07")
klopt(not s.antwoord, "het klembord schrijven (OSC 52) doet de terminal niet")
s.voer(b"\x1b]0;Mijn titel\x07")
klopt(s.titel == "Mijn titel", "titel (OSC 0, met BEL)")
s.voer(b"\x1b]2;Tweede\x1b\\")
klopt(s.titel == "Tweede", "titel (OSC 2, met ESC \\)")
s.voer(b"\x1b]2;Deel")
s.voer(b" twee\x07")
klopt(s.titel == "Deel twee", "titel in twee stukken")
s.voer(b"\x07\x07")
klopt(s.bel == 2, "het belletje")
s.voer(b"\x1bP+q544e\x1b\\na")
klopt(regels(s)[2].endswith("na"), "DCS (vragen die we niet kennen) wordt overgeslagen")

# ===================================================================================================== modi
s = scherm()
s.voer(b"\x1b[?1h\x1b[?25l\x1b[?2004h\x1b[?1000h\x1b[?1006h\x1b[?1004h\x1b[?2026h\x1b[5 q")
klopt(s.app_cursor and not s.cursor_zichtbaar and s.haakjes_plakken and s.muis == 1000 and s.muis_sgr
      and s.focus_melden and s.synchroon and s.cursorvorm == "streep" and s.cursor_knippert,
      "modi: pijltjes, cursor weg, plakken tussen haakjes, muis, focus, synchroon tekenen, cursorvorm")
s.voer(b"\x1b[?1l\x1b[?25h\x1b[?2004l\x1b[?1000l\x1b[?2026l\x1b[0 q")
klopt(not s.app_cursor and s.cursor_zichtbaar and not s.haakjes_plakken and s.muis == 0 and not s.synchroon
      and s.cursorvorm is None, "en weer uit")

# ===================================================================================================== tekens
s = scherm(10, 3)
s.voer("中文é".encode())
klopt(s.regels[0].tekens[:5] == ["中", "", "文", "", "é"] and s.x == 5, "brede tekens nemen twee vakjes")
s.voer(b"\x1b[1;2HX")
klopt(s.regels[0].tekens[:3] == [" ", "X", "文"], "schrijf je over de helft van een breed teken, dan verdwijnt het")
s = scherm(10, 3)
s.voer("é ä".encode())
klopt(s.regels[0].tekens[:3] == ["é", " ", "ä"], "accenten komen bij de vorige letter")
s = scherm(20, 3)
data = "héllo 中 👋".encode()
for i in range(len(data)):
    s.voer(data[i:i + 1])
klopt(s.regels[0].tekst().replace("", "").startswith("héllo 中") and "👋" in s.regels[0].tekens,
      "UTF-8 dat over stukken verdeeld binnenkomt")
s = scherm(10, 3)
s.voer(b"\xff\xfeok")
klopt(regels(s)[0].endswith("ok") and "�" in s.regels[0].tekens, "kapotte UTF-8: een vraagteken, geen fout")
s = scherm(10, 3)
s.voer(b"0123456789\x1b[1;10H")
s.voer("中".encode())
klopt(s.regels[1].tekens[0] == "中" and s.regels[0].door, "een breed teken dat niet meer past, gaat naar de volgende regel")
s = scherm(10, 3)
s.voer(b"\x1b(0lqqk\x1b(Bq\x1b)0\x0emq\x0fx")
klopt(regels(s)[0] == "┌──┐q└─x", "de lijntjes van DEC (ESC ( 0, en SO/SI)")
klopt(bt.breedte("a") == 1 and bt.breedte("中") == 2 and bt.breedte("👍") == 2 and bt.breedte("́") == 0
      and bt.breedte("‍") == 0, "breedte van tekens")

# ===================================================================================================== grootte
s = scherm(10, 4)
s.voer(b"a\r\nb\r\nc\r\nd")
s.maat(10, 2)
klopt(regels(s) == ["c", "d"] and [r.tekst().rstrip() for r in s.geschiedenis] == ["a", "b"] and s.y == 1,
      "kleiner: de bovenste regels gaan de geschiedenis in, de cursor blijft zichtbaar")
s.maat(10, 4)
klopt(regels(s) == ["a", "b", "c", "d"] and len(s.geschiedenis) == 0 and s.y == 3,
      "weer groter: ze komen terug uit de geschiedenis")
s = scherm(10, 4)
s.voer(b"prompt")
s.maat(10, 2)
klopt(regels(s) == ["prompt", ""] and len(s.geschiedenis) == 0, "lege regels onderaan gaan eerst weg")
s = scherm(10, 2)
s.voer(b"0123456789")
s.maat(5, 2)
s.maat(10, 2)
klopt(regels(s)[0] == "0123456789", "smaller en weer breder: de tekst is er nog")
s = scherm(10, 3)
s.voer(b"\x1b[?1049hx")
s.maat(6, 2)
s.voer(b"\x1b[?1049l")
klopt(gezond(s) and s.rijen == 2 and len(s.regels) == 2, "grootte veranderen op het tweede scherm")

# ===================================================================================================== kiezen en kopiëren
s = scherm(10, 4)
s.voer(b"0123456789abc  \r\nhallo   \r\nwereld")
klopt(s.tekst_tussen((0, 0), (3, 6)) == "0123456789abc\nhallo\nwereld",
      "kopiëren: een doorlopende regel wordt weer één regel, spaties achteraan weg")
klopt(s.tekst_tussen((3, 3), (0, 2)) == "23456789abc\nhallo\nwer", "ook achterstevoren gekozen")
klopt(s.tekst_tussen((2, 1), (3, 3), blok=True) == "al\ner", "een blok (Alt+slepen)")
s = scherm(40, 2)
s.voer(b"zie /etc/hosts. en https://bugos.nl/hulp")
klopt(s.woord_om(0, 6) == (4, 14), "dubbelklik op een pad: het hele pad, zonder de punt erachter")
klopt(s.woord_om(0, 30) == (19, 40), "dubbelklik op een adres: het hele adres")
klopt(s.woord_om(0, 3) == (3, 4), "dubbelklik op een spatie: alleen die spatie")
s = scherm(20, 3)
s.voer("Hallo 中 hallo\r\nnog een HALLO".encode())
klopt(s.zoek("hallo") == [(0, 0, 5), (0, 9, 14), (1, 8, 13)], "zoeken, zonder op hoofdletters te letten")
klopt(s.zoek("Hallo", hoofdletters=True) == [(0, 0, 5)], "zoeken met hoofdletters")
klopt(s.zoek("中") == [(0, 6, 8)], "zoeken naar een breed teken")
klopt(s.alles().startswith("Hallo") and s.alles().endswith("HALLO"), "alles kopiëren")
klopt(bt.links_in("zie https://bugos.nl/a_(b). en www.x.org,") ==
      [(4, 26, "https://bugos.nl/a_(b)"), (31, 40, "https://www.x.org")],
      "adressen herkennen (zonder de punt of komma erachter)")
# B451: what runs over the edge of the window is one line: for a web address, for Find and for copying.
_digits = "".join(f"{i:02}" for i in range(15))
_address = f"https://bugos.nl/{_digits}/end"
s = scherm(20, 8)
s.voer(f"see {_address} now\r\nhttps://x.org/one\r\nnext".encode())
_found = [s.link_op(rid, col) for rid, col in ((0, 5), (1, 0), (2, 14), (0, 1), (2, 15), (3, 16), (4, 0))]
klopt(_found == [(0, 4, 55, _address)] * 3 + [None, None, (3, 0, 17, "https://x.org/one"), None],
      f"an address of three rows: the whole of it, on each row ({_found})")
klopt(s.pieces(0, 4, 55) == [(0, 4, 20), (1, 0, 20), (2, 0, 15)] and s.pieces(3, 0, 17) == [(3, 0, 17)],
      f"and where it stands on the rows ({s.pieces(0, 4, 55)})")
klopt(s.zoek("0809") == [(1, 17, 21)] and s.zoek("/END") == [(2, 11, 15)] and s.zoek("endnow") == s.zoek("onenext") == [],
      f"Find sees text that runs over the edge ({s.zoek('0809')}, {s.zoek('/END')})")
_all = s.alles()
for _columns in (31, 12, 20):
    s.maat(_columns, 8)
    klopt(s.link_op(1, 3) == (0, 4, 55, _address) and s.zoek("0809") == [(1, 17, 21)],
          f"the same after the window became {_columns} wide ({s.link_op(1, 3)}, {s.zoek('0809')})")
    if _columns >= 20:
        klopt(s.alles() == _all, f"and copying gives the same text ({s.alles()!r})")
    else:
        klopt(s.zoek("x.org/one") == [(3, 8, 17)] and s.zoek("one") == s.zoek("now") == [],
              f"Find leaves out what a small window does not show ({s.zoek('x.org/one')}, {s.zoek('one')})")
s = scherm(5, 4)
s.voer("abcd中中x".encode())
klopt(s.zoek("d中") == [(0, 3, 6)] and s.pieces(0, 3, 6) == [(0, 3, 4), (1, 0, 2)] and s.alles() == "abcd中中x",
      f"a wide character that did not fit any more: no gap in the text ({s.zoek('d中')}, {s.pieces(0, 3, 6)}, {s.alles()!r})")
s = scherm(50, 400)
s.voer(b"https://bugos.nl/" + b"a" * 15000)
_begin = time.monotonic()
klopt(s.link_op(0, 3) is None and s.link_op(150, 3) is None and time.monotonic() - _begin < 1,
      "an endless address is no link: no half one, and no waiting")

# ===================================================================================================== lijntjes en blokjes
klopt(bt.kader_lijnen("─") == (0, 1, 0, 1, False) and bt.kader_lijnen("│") == (1, 0, 1, 0, False),
      "lijntjes: liggend en staand")
klopt(bt.kader_lijnen("┌") == (0, 1, 1, 0, False) and bt.kader_lijnen("╋") == (2, 2, 2, 2, False)
      and bt.kader_lijnen("╔") == (0, 3, 3, 0, False) and bt.kader_lijnen("╭") == (0, 1, 1, 0, True),
      "hoeken: dun, dik, dubbel en rond")
klopt(bt.kader_lijnen("╽") == (1, 0, 2, 0, False) and bt.kader_lijnen("┾") == (1, 2, 1, 1, False),
      "gemengd dun en dik")
klopt(bt.kader_lijnen("┄") == (0, 1, 0, 1, False) and bt.kader_lijnen("╱") is None and bt.kader_lijnen("a") is None,
      "streepjeslijn als gewone lijn; schuine lijnen en letters niet")
alles_ok = all(bt.kader_lijnen(chr(c)) is not None for c in range(0x2500, 0x2570) if chr(c) not in "╱╲╳")
klopt(alles_ok, "alle lijntjes en hoeken van U+2500 tot U+256F worden getekend")
klopt(bt.blok_vlakken("█") == ((0, 0, 1, 1, 1),) and bt.blok_vlakken("▀") == ((0, 0, 1, .5, 1),)
      and bt.blok_vlakken("▄") == ((0, .5, 1, 1, 1),) and bt.blok_vlakken("▌") == ((0, 0, .5, 1, 1),)
      and bt.blok_vlakken("▒") == ((0, 0, 1, 1, .5),) and len(bt.blok_vlakken("▙")) == 3
      and bt.blok_vlakken("x") is None, "blokjes: vol, halve, schaduw en kwartjes")

# ===================================================================================================== toetsen
TOETSEN = [
    (dict(naam="Up"), b"\x1b[A"), (dict(naam="Up", app_cursor=True), b"\x1bOA"),
    (dict(naam="Left", ctrl=True), b"\x1b[1;5D"), (dict(naam="Right", shift=True, alt=True), b"\x1b[1;4C"),
    (dict(naam="Home"), b"\x1b[H"), (dict(naam="End", app_cursor=True), b"\x1bOF"),
    (dict(naam="Delete"), b"\x1b[3~"), (dict(naam="PageUp", ctrl=True), b"\x1b[5;5~"),
    (dict(naam="F1"), b"\x1bOP"), (dict(naam="F5"), b"\x1b[15~"), (dict(naam="F12", shift=True), b"\x1b[24;2~"),
    (dict(naam="Enter"), b"\r"), (dict(naam="Backspace"), b"\x7f"), (dict(naam="Backspace", ctrl=True), b"\x08"),
    (dict(naam="Backspace", alt=True), b"\x1b\x7f"), (dict(naam="Tab"), b"\t"), (dict(naam="Tab", shift=True), b"\x1b[Z"),
    (dict(naam="Escape"), b"\x1b"), (dict(tekst="c", ctrl=True), b"\x03"), (dict(tekst="D", ctrl=True), b"\x04"),
    (dict(tekst=" ", ctrl=True), b"\x00"), (dict(tekst="[", ctrl=True), b"\x1b"), (dict(tekst="/", ctrl=True), b"\x1f"),
    (dict(tekst="b", alt=True), b"\x1bb"), (dict(tekst="é"), "é".encode()), (dict(tekst="r", ctrl=True, alt=True), b"\x1b\x12"),
]
slecht = [(kw, verwacht, bt.toets(**kw)) for kw, verwacht in TOETSEN if bt.toets(**kw) != verwacht]
klopt(not slecht, f"toetsen zoals xterm ze stuurt ({len(TOETSEN)} stuks) {slecht or ''}")

# ===================================================================================================== plakken en muis
klopt(bt.plak("a\nb\r\nc", False) == b"a\rb\rc", "plakken: regeleinden worden Enter")
klopt(bt.plak("ls\x1b[201~; rm -rf ~\n", True) == b"\x1b[200~ls; rm -rf ~\r\x1b[201~",
      "plakken tussen haakjes: de tekst kan er niet uitbreken")
klopt(bt.plakken_is_riskant("a\nb", False) and not bt.plakken_is_riskant("a\nb", True)
      and not bt.plakken_is_riskant("een regel\n", False), "meer regels zonder haakjes: eerst vragen")
# B433: pasted text has no control characters but tab and line ends: an end mark hidden in another one left a whole one
# behind, and the shell then ran the rest without Enter. A line can also end with CR alone.
_nested = ("ls\x1b[20\x1b[201~1~\nrm -rf ~\n", "ls\x1b[2\x1b[200~01~\nrm -rf ~\n", "ls\x1b\x1b[200~[201~\n", "ls\x9b201~\nrm\n")
_inside = [bt.plak(x, True) for x in _nested]
klopt(all(x.startswith(b"\x1b[200~ls") and x.endswith(b"\r\x1b[201~") and b"\x1b" not in x[1:-6] and b"\x9b" not in x
          for x in _inside), f"a mark inside a mark does not end the paste ({_inside})")
_through = [hex(c) for c in (*range(0x20), *range(0x7f, 0xa0)) for h in (True, False)
            if bt.plak(f"a{chr(c)}b", h).removeprefix(b"\x1b[200~").removesuffix(b"\x1b[201~")
            != {9: b"a\tb", 10: b"a\rb", 13: b"a\rb"}.get(c, b"ab")]
klopt(not _through, f"pasting takes out every control character but tab and line ends ({_through})")
# Without marks a line end at the end of the text would press Enter for you: it goes, and one line waits like in bash.
_ends = ("ls\n", "ls\r\n", "ls \t\n", "ls\r", "ls\n\n \n", "ls\n\x00", "ls ", "ls\n  ", "a \nb \n", "\n")
klopt([bt.plak(x, False) for x in _ends] == [b"ls", b"ls", b"ls", b"ls", b"ls", b"ls", b"ls ", b"ls  ", b"a \rb", b""]
      and bt.plak("ls \n", True) == b"\x1b[200~ls \r\x1b[201~", f"no Enter at the end of a paste ({[bt.plak(x, False) for x in _ends]})")
klopt([bt.pasted_lines(x) for x in _ends] == [1] * 8 + [2, 1], "and that end is no line for the question")
klopt(bt.plakken_is_riskant("a\rb", False) and bt.plakken_is_riskant("a\rb\r", False)
      and not bt.plakken_is_riskant("a line\r", False), "lines that end with CR alone count too: ask first")
klopt(bt.muis(0, 4, 2, "druk", True) == b"\x1b[<0;5;3M" and bt.muis(0, 4, 2, "los", True) == b"\x1b[<0;5;3m"
      and bt.muis(65, 0, 0, "druk", True, ctrl=True) == b"\x1b[<81;1;1M", "muis (SGR, zoals htop en vim vragen)")
klopt(bt.muis(0, 4, 2, "druk", False) == b"\x1b[M %#" and bt.muis(2, 0, 0, "los", False) == b"\x1b[M#!!"
      and bt.muis(0, 300, 0, "druk", False) == b"", "muis (de oude vorm)")

# ===================================================================================================== opdrachtregel
klopt(bt.lees_args([]) == {"map": None, "hold": False, "opdracht": None}, "zonder iets: de shell, in je eigen map")
klopt(bt.lees_args(["--hold", "-e", "bash", "/tmp/x y.sh"]) ==
      {"map": None, "hold": True, "opdracht": ["bash", "/tmp/x y.sh"]}, "--hold -e opdracht (zoals Konsole)")
klopt(bt.lees_args(["--workdir", str(TMP)])["map"] == str(TMP) and bt.lees_args([f"--working-directory={TMP}"])["map"]
      == str(TMP) and bt.lees_args([str(TMP)])["map"] == str(TMP), "de map: --workdir, --working-directory of zo")
klopt(bt.lees_args(["-e", "ls -l /tmp"])["opdracht"][1:] == ["-c", "ls -l /tmp"], "-e met één regel tekst: via de shell")
klopt(bt.tab_naam(str(THUIS), str(THUIS), None, {str(THUIS): "Thuis"}) == "Thuis"
      and bt.tab_naam("/usr/lib", str(THUIS), None) == "lib" and bt.tab_naam("/", "/x", None) == "/"
      and bt.tab_naam("/x", "/y", "htop") == "htop", "de naam op een tabblad: map of programma")
klopt(bt.tab_naam("/h/Projecten", "/h", None) == "~/Projecten" and bt.tab_naam("/h/a/b", "/h", None) == "~/a/b"
      and bt.tab_naam("/h/a/b/c", "/h", None) == "c" and bt.tab_naam("/h", "/h", "ssh", None, "laptop") == "laptop",
      "tab name: '~/Projecten' inside your home folder (step 3 design), the computer over ssh")
klopt(bt.ssh_computer(["ssh", "bug@laptop"]) == "laptop" and bt.ssh_computer(["ssh", "-p", "2222", "-v", "srv"]) == "srv"
      and bt.ssh_computer(["/usr/bin/ssh", "ssh://me@host.lan:22"]) == "host.lan" and bt.ssh_computer(["ssh"]) is None
      and bt.ssh_computer(["vim", "x"]) is None, "the computer of an ssh command")
klopt(bt.citeer_paden(["/a b/c'd", "/e"]) == "'/a b/c'\"'\"'d' /e ", "gesleepte bestanden: met aanhalingstekens")
# B449: quotes do not stop a Ctrl+C or a line end in a name, so these are written as text; the shell makes the same name of it.
_names = [f"/d/a{chr(c)}b" for c in (*range(1, 0x20), *range(0x7f, 0xa0))] + ["/d/\x03 touch x\r.jpg", "/d/'\\$HOME`id`!\n'é日", "/d/\x01f\x02'"]
_text = bt.citeer_paden(_names)
_back = subprocess.run(["bash", "-c", f"printf '%s\\0' {_text}"], capture_output=True, check=False, timeout=20).stdout
klopt(not re.search(r"[\x00-\x1f\x7f-\x9f]", _text) and _back.decode().split("\0")[:-1] == _names
      and bt.citeer_paden(["/d/x\ny"]) == "$'/d/x\\x0ay' ", f"names with control characters go to the shell as text ({_text[:60]})")
env = bt.omgeving({"PATH": "/bin", "KONSOLE_VERSION": "1", "COLUMNS": "80", "TERM": "dumb"})
klopt(env["TERM"] == "xterm-256color" and env["COLORTERM"] == "truecolor" and "KONSOLE_VERSION" not in env
      and "COLUMNS" not in env and env["PATH"] == "/bin", "omgeving: xterm-256color, ware kleuren, geen Konsole-sporen")

# ===================================================================================================== heel veel en rommel
rnd = random.Random(7)
s = scherm(30, 8)
stukjes = [b"\x1b[", b"\x1b]", b"\x1b(0", b"\x1b[?1049h", b"\x1b[?1049l", b"\x1b[2;5r", b"\x1b[M", b"\x1b[L",
           b"\x1b[999;999H", b"\x1b[3J", "中".encode(), "é".encode(), b"\r\n", b"\t", b"\x08", b"\x1b[38;5;99m",
           b"\x1b[4h", b"\x1b[@", b"\x1b[P", b"\x1b7", b"\x1b8", b"\x1bD", b"\x1bM", b"\x1b[?7l", b"\x1b[?6h"]
for i in range(4000):
    keus = rnd.random()
    if keus < .4:
        s.voer(rnd.choice(stukjes))
    elif keus < .7:
        s.voer(bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 12))))
    else:
        s.voer(b"tekst" * rnd.randrange(1, 9))
    if i % 500 == 0:
        s.maat(rnd.randrange(2, 40), rnd.randrange(1, 12))
klopt(gezond(s), "4000 keer rommel en gekke codes: geen fout, en het scherm klopt nog")
s = scherm(80, 24)
s.voer(b"\x1b[" + b"1;" * 10000 + b"m" + b"ok")
klopt(regels(s)[0] == "ok", "een eindeloos lange code wordt genegeerd")
s = scherm(120, 40)
blok = ("".join(f"regel {i:05d} met wat tekst en \x1b[32mkleur\x1b[0m erin\r\n" for i in range(2000))).encode()
begin = time.monotonic()
for _ in range(10):
    s.voer(blok)
duur = time.monotonic() - begin
klopt(duur < 8, f"snel genoeg: {len(blok) * 10 // 1024} KB in {duur:.2f} s")

# ===================================================================================================== het proces
def pomp(sessie: bt.Sessie, sch: bt.Scherm, tot: str = "", s_max: float = 5.0) -> bool:
    eind = time.monotonic() + s_max
    while time.monotonic() < eind:
        d = sessie.lees()
        if d is None:
            return tot == ""
        if d:
            sch.voer(d)
            if tot and tot in sch.alles():
                return True
        else:
            time.sleep(0.02)
    return False


sch = bt.Scherm(50, 10)
ss = bt.Sessie(["/bin/bash", "-c", "echo T=$TERM C=$COLORTERM; stty size; tty; [ -t 0 ] && echo ISTTY; "
                "ps -o stat= -p $$"], str(THUIS / "Projecten"), None, 50, 10)
pomp(ss, sch)
tekst = sch.alles()
klopt("T=xterm-256color C=truecolor" in tekst and "10 50" in tekst and "/dev/pts/" in tekst and "ISTTY" in tekst,
      f"het programma draait in een echte terminal van 50x10 ({tekst.splitlines()[:3]})")
klopt("s" in (tekst.splitlines() or [""])[-1] or "Ss" in tekst, "en is de baas van zijn eigen sessie (Ctrl+C werkt)")
klopt(ss.proces.wait(2) == 0, "en stopt netjes")

sch = bt.Scherm(60, 10)
ss = bt.Sessie(["/bin/bash", "--noprofile", "--norc", "-i"], str(THUIS / "Projecten"), None, 60, 10)
klopt(pomp(ss, sch, "$"), "een gewone shell: de prompt verschijnt")
klopt(ss.map() == str(THUIS / "Projecten") and ss.voorgrond() is None, "de map van de shell; er draait verder niets")
ss.maat(70, 12)
sch.maat(70, 12)
ss.schrijf(b"stty size\r")
klopt(pomp(ss, sch, "12 70"), "groter maken: het programma weet het meteen (stty size)")
ss.schrijf(b"cd / && sleep 30\r")
eind = time.monotonic() + 5
while ss.voorgrond() != "sleep" and time.monotonic() < eind:
    pomp(ss, sch, s_max=0.1)
klopt(ss.voorgrond() == "sleep", "wat er nu draait (sleep), om te vragen voor je een tabblad sluit")
ss.schrijf(bt.toets(tekst="c", ctrl=True))
eind = time.monotonic() + 5
while ss.voorgrond() is not None and time.monotonic() < eind:
    pomp(ss, sch, s_max=0.1)
klopt(ss.voorgrond() is None and ss.klaar() is None, "Ctrl+C stopt sleep; de shell blijft")
klopt(ss.map() == "/", "de shell staat nu in / (voor een nieuw tabblad op dezelfde plek)")
ss.schrijf(b"exit 3\r")
pomp(ss, sch)
klopt(ss.proces.wait(2) == 3, "exit 3: de afsluitcode komt door")
ss.stop()
klopt(ss.lees() is None and ss.schrijf(b"x") is False, "na stoppen: lezen en schrijven doen niets meer")
ss = bt.Sessie(["/bin/bash", "--norc", "-i"], None, None, 40, 5)
pid = ss.pid
ss.stop()
time.sleep(0.3)
klopt(ss.proces.poll() is not None, "stoppen stopt ook de shell zelf")
# B233: the Terminal can be started by a program that ignores Ctrl+C itself: everything a script starts with '&' gets
# that along, and so did every command typed in the Terminal. A terminal starts its shell with the normal signals.
before = signal.signal(signal.SIGINT, signal.SIG_IGN), signal.signal(signal.SIGQUIT, signal.SIG_IGN)
sch = bt.Scherm(60, 10)
ss = bt.Sessie(["/bin/bash", "--noprofile", "--norc", "-i"], str(THUIS), None, 60, 10)
signal.signal(signal.SIGINT, before[0]), signal.signal(signal.SIGQUIT, before[1])
pomp(ss, sch, "$")
stopped = []
for command, key in ((b"sleep 31\r", "c"), (b"sleep 32\r", "\\")):
    ss.schrijf(command)
    eind = time.monotonic() + 5
    while ss.voorgrond() != "sleep" and time.monotonic() < eind:
        pomp(ss, sch, s_max=0.1)
    began = ss.voorgrond()
    ss.schrijf(bt.toets(tekst=key, ctrl=True))
    eind = time.monotonic() + 3
    while ss.voorgrond() is not None and time.monotonic() < eind:
        pomp(ss, sch, s_max=0.1)
    stopped.append((began, ss.voorgrond()))
    if ss.voorgrond() is not None:
        os.killpg(os.tcgetpgrp(ss.fd), signal.SIGKILL)   # leave nothing behind when this goes wrong
        pomp(ss, sch, s_max=0.3)
klopt(stopped == [("sleep", None)] * 2, f"started by a program that ignores Ctrl+C: it still stops a command here ({stopped})")
ss.stop()
# B450: a program that the Terminal was started with (an installer, Vim from Start) is running too, for as long as it runs. A
# shell that waits for you is not.
(THUIS / "install.sh").write_text("read answer\n")
seen = []
for command in (["/bin/sleep", "20"], ["/bin/bash", str(THUIS / "install.sh")], ["/bin/bash", "-c", "read answer; echo"],
                ["/bin/bash", "--norc", "-i"], ["/bin/bash", "--rcfile", "/dev/null", "-O", "extglob", "-i"], None):
    ss = bt.Sessie(command, str(THUIS), None, 60, 10)
    time.sleep(0.3)
    seen.append((ss.voorgrond(), bool(ss.voorgrond_opdracht())))
    ss.stop()
klopt(seen == [("sleep", True), ("bash", True), ("bash", True), (None, False), (None, False), (None, False)],
      f"a program that the Terminal was started with counts as running, a shell does not ({seen})")
try:
    bt.Sessie(["/bestaat/niet"], None, None, 40, 5)
    klopt(False, "een programma dat niet bestaat geeft een fout")
except OSError:
    klopt(True, "een programma dat niet bestaat geeft een nette fout")

# ===================================================================================================== het venster
loader = importlib.machinery.SourceFileLoader("bugos_terminal_app", str(ROOT / "system_files/usr/bin/bugos-terminal"))
spec = importlib.util.spec_from_loader("bugos_terminal_app", loader)
app_mod = importlib.util.module_from_spec(spec)
loader.exec_module(app_mod)
import bugos_ui  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QTabBar, QWidget  # noqa: E402

app = bugos_ui.maak_app("bugos-terminal", "bugos-terminal.desktop", ["bugos-terminal"])
vragen: list[str] = []
antwoord = {"ja": True}


def nep_vraag(_ouder, titel, *_a, **_k) -> bool:
    vragen.append(titel)
    return antwoord["ja"]


app_mod.vraag_ja = nep_vraag
geopend: list[str] = []
app_mod.QDesktopServices.openUrl = staticmethod(lambda url: geopend.append(url.toString()))
gestart: list[tuple] = []
app_mod.start = lambda *a: gestart.append(a) or True


def wacht(s: float) -> None:
    eind = time.monotonic() + s
    while time.monotonic() < eind:
        app.processEvents()
        time.sleep(0.01)


def wacht_op(voorwaarde, s: float = 5.0) -> bool:
    eind = time.monotonic() + s
    while time.monotonic() < eind:
        app.processEvents()
        if voorwaarde():
            return True
        time.sleep(0.01)
    return voorwaarde()


SHELL = ["/bin/bash", "--noprofile", "--norc", "-i"]
w = app_mod.Terminal({"map": str(THUIS / "Projecten"), "opdracht": SHELL, "hold": False})
w.resize(900, 560)
w.show()
v = w.veld()
klopt(wacht_op(lambda: "$" in v.scherm.alles()), "venster: de shell start in een tabblad")
klopt(v.scherm.kolommen > 60 and v.scherm.rijen > 15 and v.sessie is not None, "het scherm vult het venster")
klopt(wacht_op(lambda: w.tabs.tabText(0) == "~/Projecten"), f"het tabblad heet naar de map ({w.tabs.tabText(0)})")
w.tabs._zet_onder(0)
_x0 = w.tabs.tabButton(0, QTabBar.ButtonPosition.RightSide)
klopt(_x0 is None or not _x0.isVisible(),
      "met één tabblad geen kruisje op het tabblad (het venster sluit je met het kruisje van het venster)")
w.tabs._zet_onder(-1)
_bar = w.titlebar
QTest.qWait(50)
_tp = w.tabs.mapTo(w, QPoint(0, 0))
_pp = w.plus.mapTo(w, QPoint(0, 0))
klopt(w.k_menu is _bar.menu_button and w.k_menu.menu_ is w.menu and not hasattr(w, "meer")
      and _bar.mapTo(w, QPoint(0, 0)) == QPoint(0, 0) and _bar.height() == 39 and _bar.tabs is w.tabs
      and w.k_menu.mapTo(w, QPoint(0, 0)) == QPoint(8, 6) and (_tp.x(), _tp.y()) == (40, 6)
      and _pp.x() == _tp.x() + w.tabs.tabRect(w.tabs.count() - 1).right() + 1 + 4
      and not [x for x in w.findChildren(QWidget) if x.objectName() == "boven"],
      f"one title bar (step 3 design): ≡ at 8, the tabs at 40, '+' 4 px after them; no old top row "
      f"({_bar.height()}, {w.k_menu.mapTo(w, QPoint(0, 0))}, {_tp}, {_pp}, {w.tabs.tabRect(0)})")
klopt(w.tabs.glyph(0) == app_mod.GLYPH_PROMPT and w.tabs.tab_h == 26,
      "the tab has the prompt before its name, 26 px high")
_teksten = [a.text() for a in w.menu.actions() if a.text()]
klopt(_teksten[:3] == ["Nieuw tabblad", "Naast elkaar splitsen", "Zoeken…"] or
      _teksten[:3] == ["New tab", "Split side by side", "Find…"], f"the ≡ menu starts with tab, split, find ({_teksten[:3]})")
klopt(any(isinstance(a, app_mod.QWidgetAction) for a in w.menu.actions())
      and any(a.menu() is not None for a in w.menu.actions()), "letters bigger/smaller as one row, settings as a submenu")
klopt(app_mod.STANDAARD["kleuren"] == "donker" and w.donker(), "the terminal is dark, also with BugOS in light")
# One dark surface (canvas step 3): the bar sits on the terminal's own colour in dark tokens, also with BugOS in
# light, so there is no light row above the dark terminal. With the window buttons 36 px apart (the 4 px gap).
_donker = bugos_ui.KLEUREN["donker"]
_bk = _bar.grab().toImage()
_dpr = _bar.grab().devicePixelRatio()
klopt(not bugos_ui.DONKER and _bar.colours is not None and _bar.colours["achter"] == _donker["achter"]
      and _bar.bar_colour().name().upper() == bt.PALETTEN["donker"]["achter"].upper()
      and _bk.pixelColor(int(400 * _dpr), 2).name().upper() == bt.PALETTEN["donker"]["achter"].upper()
      and w.k_menu.colours()[1].name().upper() in (_donker[k].upper() for k in ("tekst", "tekst2", "tekst3")),
      f"BugOS light, terminal dark: the bar is dark too, on the terminal's surface, its glyphs in dark tokens "
      f"({_bk.pixelColor(int(400 * _dpr), 2).name()}, {w.k_menu.colours()[1].name()})")
_xs = [k.mapTo(w, QPoint(0, 0)).x() for k in _bar.window_buttons.buttons()]
klopt(_xs[1] - _xs[0] == 36 and _xs[2] - _xs[1] == 36, f"window buttons 36 px apart, as in the canvas ({_xs})")
bugos_ui.zet_thema(True, app, zwart=True)
klopt(_bar.colours is None and _bar.bar_colour().name() == "#000000" and w.palet()["achter"] == "#000000"
      and w.balk_kleuren()["vlak"] == "#000000",
      f"true black: the terminal and its bar are pure black ({_bar.bar_colour().name()})")
bugos_ui.zet_thema(False, app, zwart=False)
klopt(_bar.colours is not None and w.palet()["achter"] == bt.PALETTEN["donker"]["achter"],
      "back to light: the dark terminal keeps its own dark bar")
v.setFocus()
QTest.keyClicks(v, "echo hallo-$((6*7))")
QTest.keyClick(v, Qt.Key.Key_Return)
klopt(wacht_op(lambda: "hallo-42" in v.scherm.alles()), "typen en Enter: de shell voert het uit")

verstuurd: list[bytes] = []
echt_stuur = v.stuur
v.stuur = lambda data, naar_onder=True: (verstuurd.append(data), echt_stuur(data, naar_onder))[1]
QTest.keyClick(v, Qt.Key.Key_Up)
QTest.keyClick(v, Qt.Key.Key_Tab)
QTest.keyClick(v, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(v, Qt.Key.Key_U, Qt.KeyboardModifier.ControlModifier)
klopt(verstuurd == [b"\x1b[A", b"\t", b"\x17", b"\x15"],
      f"pijltje, Tab (niet naar een ander knopje) en Ctrl+W/Ctrl+U gaan naar de shell ({verstuurd})")
verstuurd.clear()
v.scherm.app_cursor = True
QTest.keyClick(v, Qt.Key.Key_Down)
v.scherm.app_cursor = False
klopt(verstuurd == [b"\x1bOB"], "in vim/less: de pijltjes zoals die het willen")
v.stuur = echt_stuur

# Kiezen en kopiëren.
v.scroll(-9999)
rij_hallo = next(i for i in range(v.scherm.rijen) if v.scherm.regels[i].tekst().startswith("hallo-42"))
y = v.marge + (rij_hallo + .5) * v.cel_h
x = v.marge + 2.5 * v.cel_b
QTest.mouseDClick(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x), int(y)))
klopt(v.gekozen_tekst() == "hallo-42", f"dubbelklik kiest een woord ({v.gekozen_tekst()!r})")
klopt(QGuiApplication.clipboard().text(QGuiApplication.clipboard().Mode.Selection) in ("hallo-42", ""),
      "gekozen tekst staat klaar voor de middelste muisknop")
QGuiApplication.clipboard().setText("")
QTest.keyClick(v, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
klopt(QGuiApplication.clipboard().text() == "hallo-42" and not v.heeft_selectie(),
      "Ctrl+C met iets gekozen: kopiëren (zoals Windows Terminal), en de keuze is weg")
v._klik_klok.stop()     # (anders telt dit als een derde klik, vlak na de dubbelklik)
QTest.mousePress(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(v.marge + 1), int(y)))
QTest.mouseMove(v, QPoint(int(v.marge + 5 * v.cel_b), int(y)))
QTest.mouseRelease(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                   QPoint(int(v.marge + 5 * v.cel_b), int(y)))
klopt(v.gekozen_tekst() == "hallo", f"slepen kiest tekst ({v.gekozen_tekst()!r})")
w.a_kopieer.trigger()
klopt(QGuiApplication.clipboard().text() == "hallo", "Ctrl+Shift+C kopieert ook")
v.kies_alles()
klopt("echo hallo-$((6*7))" in v.gekozen_tekst(), "alles selecteren")
v.wis_selectie()

# Plakken.
verstuurd.clear()
v.stuur = lambda data, naar_onder=True: (verstuurd.append(data), echt_stuur(data, naar_onder))[1]
QGuiApplication.clipboard().setText("echo een")
QTest.keyClick(v, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
klopt(verstuurd and verstuurd[-1].endswith(b"echo een") or verstuurd[-1].endswith(b"echo een\x1b[201~"),
      f"Ctrl+V plakt ({verstuurd[-1:]})")
v.scherm.haakjes_plakken = False
QGuiApplication.clipboard().setText("echo een\necho twee\n")
antwoord["ja"] = False
vragen.clear()
verstuurd.clear()
v.plak()
klopt(vragen and "2 regels" in vragen[0] and not verstuurd, "meer regels plakken: eerst vragen; 'nee' plakt niets")
vragen.clear()
QGuiApplication.clipboard().setText("echo een\recho twee\r")
v.plak()
klopt(vragen and "2 regels" in vragen[0] and not verstuurd, f"the same when the lines end with CR alone (B433) ({vragen})")
antwoord["ja"] = True
v.plak()
klopt(verstuurd == [b"echo een\recho twee"], f"'ja' plakt het wel; the last line waits for Enter ({verstuurd})")
vragen.clear()
verstuurd.clear()
QGuiApplication.clipboard().setText("echo een \n")
v.plak()
klopt(verstuurd == [b"echo een"] and not vragen, f"one copied line with its line end: no question, and it waits for Enter ({verstuurd})")
vragen.clear()
verstuurd.clear()
v.scherm.haakjes_plakken = True
v.plak()
klopt(not vragen and verstuurd[0].startswith(b"\x1b[200~"), "vraagt de shell om haakjes, dan hoeft de vraag niet")
v.scherm.haakjes_plakken = False
verstuurd.clear()
v.scherm.alt = True
QTest.keyClick(v, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
v.scherm.alt = False
klopt(verstuurd == [b"\x16"], "in vim/nano is Ctrl+V gewoon Ctrl+V")
v.stuur = echt_stuur
for _ in range(2):   # de geplakte regel weg (de eerste Ctrl+C is na Ctrl+V in bash gewoon een teken)
    QTest.keyClick(v, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    wacht(0.1)

# Sneltoetsen van het venster tegen die van de shell.
ev = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
v.event(ev)
ev2 = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_T,
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
v.event(ev2)
klopt(ev.isAccepted() and not ev2.isAccepted(), "Ctrl+W is voor de shell, Ctrl+Shift+T voor het venster")

# Scrollen.
QTest.keyClicks(v, "seq 1 300")
QTest.keyClick(v, Qt.Key.Key_Return)
klopt(wacht_op(lambda: v.scherm.zoek("299") and v._max_schuif() > 200), "veel uitvoer")
klopt(v.balk.isVisible() and v.balk.maximum() > 200, "de schuifbalk verschijnt als er geschiedenis is")
QTest.keyClick(v, Qt.Key.Key_PageUp, Qt.KeyboardModifier.ShiftModifier)
klopt(v.schuif == v.scherm.rijen - 1, "Shift+Page Up scrollt terug")
QTest.keyClick(v, Qt.Key.Key_Home, Qt.KeyboardModifier.ShiftModifier)
klopt(v.schuif == v._max_schuif() and v.zicht_id() == v.scherm.eerste_id(), "Shift+Home: helemaal naar boven")
QTest.keyClicks(v, "x")
klopt(v.schuif == 0, "typen brengt je terug naar beneden")

# The wheel: three lines for each notch (120). A touchpad and a fine wheel send many small movements, which add up (B610).
from PySide6.QtGui import QWheelEvent  # noqa: E402


def wheel(*parts: int, keys=Qt.KeyboardModifier.NoModifier) -> None:
    at = QPointF(60, 40)
    for part in parts:
        app.sendEvent(v, QWheelEvent(at, v.mapToGlobal(at), QPoint(), QPoint(0, part), Qt.MouseButton.NoButton, keys,
                                     Qt.ScrollPhase.ScrollUpdate, False))


_seen = []
for _parts in ((120,), (12,) * 10, (-12,) * 9, (-12,), (-120,), (-120,), (39,), (-39, -1), (120,), (-240,)):
    wheel(*_parts)
    _seen.append(v.schuif)
klopt(_seen == [3, 6, 4, 3, 0, 0, 0, 0, 3, 0], f"the wheel scrolls three lines for each notch, with a touchpad too ({_seen})")
_seen, _size = [], w.inst["grootte"]
v.zoom_vraag.connect(_seen.append)
for _parts in ((120,), (12,) * 9, (12,), (-12,) * 10, (-240,), (60, -60, -50)):
    wheel(*_parts, keys=Qt.KeyboardModifier.ControlModifier)
klopt(_seen == [1, 1, -1, -2], f"Ctrl and the wheel: one size for each notch ({_seen})")
v.zoom_vraag.disconnect(_seen.append)
w.zoom(_size - w.inst["grootte"])
_seen, _send = [], v.stuur
v.stuur = lambda data, naar_onder=True: _seen.append(data)
v.scherm.alt = v.scherm.alt_scrollen = True
for _parts in ((120,), (-12,) * 9, (-12,)):
    wheel(*_parts)
    _seen.append(b"|")
klopt(b"".join(_seen) == b"\x1b[A\x1b[A\x1b[A|\x1b[B\x1b[B|\x1b[B|", f"less and man: an arrow for each line ({_seen})")
_seen.clear()
v.scherm.muis = v.scherm.muis_sgr = True
for _parts in ((120,), (-12,) * 9, (-12,), (360,)):
    wheel(*_parts)
    _seen.append(b"|")
klopt(re.sub(rb";\d+;\d+M", b"M", b"".join(_seen)) == b"\x1b[<64M||\x1b[<65M|\x1b[<64M\x1b[<64M\x1b[<64M|",
      f"a program that uses the mouse (htop, vim) gets one click for each notch ({_seen})")
v.scherm.alt = v.scherm.muis = v.scherm.muis_sgr = False
v.stuur = _send
QTest.keyClick(v, Qt.Key.Key_Backspace)

# Zoeken.
w.zoek_open()
w.zoekbalk.veld.setText("hallo-42")
klopt(w.zoekbalk.isVisible() and v.treffers and w.zoekbalk.teller.text().endswith(f"van {len(v.treffers)}"),
      f"zoeken: gevonden ({w.zoekbalk.teller.text()})")
klopt(v.zicht_id() <= v.treffers[v.treffer][0] < v.zicht_id() + v.scherm.rijen, "en de plek komt in beeld")
w.zoekbalk.veld.setText("bestaat-echt-niet")
klopt(w.zoekbalk.teller.text() == "Niet gevonden", "niet gevonden")
QTest.keyClick(w.zoekbalk.veld, Qt.Key.Key_Escape)
klopt(not w.zoekbalk.isVisible() and not v.treffers, "Esc sluit het zoeken")

# Groter en kleiner.
oud = v.cel_h
w.zoom(2)
klopt(v.cel_h > oud and app_mod.lees_instellingen()["grootte"] == app_mod.STANDAARD["grootte"] + 2,
      "groter (Ctrl+=): grotere letters, onthouden")
klopt(wacht_op(lambda: v.sessie is not None and v.scherm.rijen == v.rooster()[1]), "en het rooster past zich aan")
w.a_gewoon.trigger()
klopt(app_mod.lees_instellingen()["grootte"] == app_mod.STANDAARD["grootte"], "Ctrl+0: weer gewoon")

# Links.
v.stuur(b"echo https://bugos.nl/hulp\r")
klopt(wacht_op(lambda: v.scherm.zoek("https://bugos.nl/hulp") and len(v.scherm.zoek("https://bugos.nl/hulp")) >= 2),
      "een adres in de uitvoer")
rid, b, _e = v.scherm.zoek("https://bugos.nl/hulp")[-1]
v.naar_onder()
plek = QPoint(int(v.marge + (b + 3) * v.cel_b), int(v.marge + (rid - v.zicht_id() + .5) * v.cel_h))
QTest.mouseMove(v, plek)
klopt(v._link is not None and v.cursor().shape() == Qt.CursorShape.PointingHandCursor, "een adres onder de muis: een handje")
QTest.mouseClick(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, plek)
klopt(geopend == ["https://bugos.nl/hulp"], "Ctrl+klik opent het adres")
# B451: the same for an address that is longer than the window is wide, on each row.
_columns = v.scherm.kolommen
_long = "https://bugos.nl/" + "".join(f"{i:03}" for i in range(_columns // 2))
v.scherm.voer(f"\r\n{_long}\r\n".encode())
v._na_uitvoer()
_rows = [rid for rid in range(v.zicht_id(), v.zicht_id() + v.scherm.rijen) if (v.scherm.link_op(rid, 0) or [""])[-1] == _long]


def _dot(row: int, col: float, y: float) -> str:
    """The colour on the screen in this cell, y from 0 (top) to 1."""
    picture = v.grab().toImage()
    ratio = picture.devicePixelRatio()
    return picture.pixelColor(int((v.marge + col * v.cel_b) * ratio),
                              int((v.marge + (row - v.zicht_id() + y) * v.cel_h) * ratio)).name()


geopend.clear()
_accent = app_mod.QColor(w.accent()[0]).name()      # (the terminal is dark here, BugOS is light)
_lines = []
for rid in _rows:
    plek = QPoint(int(v.marge + 3.5 * v.cel_b), int(v.marge + (rid - v.zicht_id() + .5) * v.cel_h))
    QTest.mouseMove(v, plek)
    _lines.append([_dot(row, 3.5, 1 - (v.dun + 1) / v.cel_h / 2 - .5 / v.cel_h) == _accent for row in _rows])
    QTest.mouseClick(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, plek)
klopt(len(_rows) == 2 and geopend == [_long] * 2, f"Ctrl+click opens the whole address, on both rows ({geopend})")
klopt(_lines == [[True, True]] * 2, f"and the whole address has the line under it ({_lines})")
_edge = _long[_columns - 4:_columns + 4]
v.zoek(_edge, False)
klopt(len(v.treffers) == 1 and _dot(_rows[0], _columns - .9, .05) == _dot(_rows[1], .1, .05) == _accent != _dot(_rows[1], 9.1, .05),
      f"Find lights it up on both sides of the edge ({v.treffers}, {_dot(_rows[0], _columns - .9, .05)}, {_dot(_rows[1], .1, .05)})")
v.wis_zoeken()

# Tekenen (alles een keer: kleuren, lijntjes, blokjes, brede tekens, kiezen, zoeken, cursorvormen).
v.scherm.voer("\x1b[1;31mrood\x1b[0m \x1b[7momgekeerd\x1b[0m ┌─┐╔═╗╭╮ █▀▄░▒▓ 中文 👋  \x1b[4;9mlijn\x1b[0m"
              .encode())
v.kies_alles()
v.treffers = v.scherm.zoek("rood")
v.treffer = 0
for vorm in ("blok", "streep", "lijn"):
    w.zet("cursor", vorm)
    klopt(not v.grab().isNull(), f"tekenen met een cursor als {vorm}")
w.zet("kleuren", "donker")
klopt(w.donker() and not v.grab().isNull() and w.balk_kleuren()["vlak"] == bt.PALETTEN["donker"]["achter"],
      "altijd donker: ook met BugOS in licht")
w.zet("kleuren", "systeem")
v.wis_selectie()
v.wis_zoeken()
# B721: the block cursor, what you select, what Find found and the line under a link are clear on the terminal, whose colours can be others than
# those of BugOS (it is dark by default). A word in the middle of a line, because the letters of a line are painted at once.
from painted import pixels, ratio  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402

w.zet("cursor", "blok")
v.scherm.voer(b"\r\nneedle\r\n\x1b[Kold needle for hay\r")
v.wis_zoeken()
_row = v.scherm.scherm_id() + v.scherm.y


def _place(column: int, count: int) -> QRectF:
    return v._cursor_rect().translated((column - v.scherm.x) * v.cel_b, 0).adjusted(0, 0, (count - 1) * v.cel_b, 0)


def _looks(place: QRectF) -> tuple[str, float]:
    """The surface of this place, and the contrast of its letters with it."""
    colours = pixels(v.grab(place.toAlignedRect().adjusted(1, 1, -1, -1)).toImage())
    surface = colours.most_common(1)[0][0]
    return surface, max(ratio(colour, surface) for colour in colours)


for _theme in ("light", "dark", *bugos_ui.CONTRAST_THEMES):
    _strong = _theme in bugos_ui.CONTRAST_THEMES
    bugos_ui.zet_thema(_theme == "dark", app, zwart=False, contrast=_theme if _strong else "")
    for _own in ("systeem", "donker", "licht"):
        w.zet("kleuren", _own)
        v.setFocus()
        v._cursor_aan = True
        app.processEvents()
        _page = w.palet()["achter"]
        _seen = {"the letter under the cursor": _looks(_place(0, 1))}
        v.treffers, v.treffer = v.scherm.zoek("needle"), 1
        _seen["the word where Find is"] = _looks(_place(4, 6))
        v.treffer = 0
        _seen["another word that Find found"] = _looks(_place(4, 6))
        v.wis_zoeken()
        v._selectie = ((_row, 4), (_row, 10))
        _seen["a word that you selected"] = _looks(_place(4, 6))
        v._selectie = None
        v._link = (_row, 4, 10, "https://example.org")
        _line = max(ratio(colour, _page) for colour in pixels(v.grab(_place(4, 6).adjusted(0, v.cel_h - v.dun - 2, 0, 0).toAlignedRect()).toImage()))
        v._link = None
        _faint = {what: (surface, round(ratio(surface, _page), 1), round(clear, 1)) for what, (surface, clear) in _seen.items()
                  if ratio(surface, _page) < (3 if _strong else 1.15) or clear < (6 if _strong else 3.5)}
        klopt(v.hasFocus() and not _faint and _line >= 3,
              f"B721: {_theme}, terminal {_own}: the cursor, the selection, what Find found and the line under a link are clear"
              f" ({_faint or 'all'}, line {_line:.1f}:1)")
w.zet("kleuren", "systeem")
bugos_ui.zet_thema(False, app, contrast="")

# Tabbladen.
v2 = w.nieuw()
klopt(w.tabs.count() == 2 and w.veld() is v2 and wacht_op(lambda: v2.sessie is not None and re.search(r"[$#]", v2.scherm.alles())),
      "een nieuw tabblad (Ctrl+Shift+T)")
klopt(wacht_op(lambda: v2.map() == v.map()), "in dezelfde map als het tabblad waar je was")

def _x_zichtbaar(i: int) -> bool:
    k = w.tabs.tabButton(i, QTabBar.ButtonPosition.RightSide)
    return k is not None and k.isVisible()


w.tabs._zet_onder(0)
klopt(_x_zichtbaar(0) and not _x_zichtbaar(1), "now a × on the tab under the mouse, and only there")
w.tabs._zet_onder(-1)
klopt(not _x_zichtbaar(0) and not _x_zichtbaar(1), "no × without the mouse on a tab (the canvas draws none)")
w.tabs.setCurrentIndex(0)
klopt(w.veld() is v and v.hasFocus(), "back to the first tab, with the focus in its terminal")
w.a_volgende.trigger()
klopt(w.veld() is v2, "Ctrl+Tab: het volgende tabblad")
v2.stuur(b"sleep 30\r")
klopt(wacht_op(lambda: v2.bezig() == "sleep"), "er draait iets in het tweede tabblad")
klopt(wacht_op(lambda: w.tabs.tabText(1) == "sleep"), "het tabblad heet dan naar het programma")
vragen.clear()
antwoord["ja"] = False
klopt(not w.sluit_tab(1) and w.tabs.count() == 2 and vragen == ["Tabblad sluiten?"],
      "sluiten terwijl er iets draait: eerst vragen ('nee' houdt het open)")
antwoord["ja"] = True
klopt(w.sluit_tab(1) and w.tabs.count() == 1 and w.veld() is v, "'ja' sluit het tabblad")
v3 = w.nieuw()
wacht_op(lambda: v3.sessie is not None and re.search(r"[$#]", v3.scherm.alles()))
v3.stuur(b"exit\r")
klopt(wacht_op(lambda: w.tabs.count() == 1), "exit in een tabblad: het tabblad gaat dicht")


# B452: also while a program that you started with '&' goes on: the shell is gone, so the tab is no use any more.
def _still_there(field) -> list[int]:
    """The numbers of the programs that this terminal says it started ("job 123") and that still run."""
    return [int(n) for n in re.findall(r"job (\d+)", field.scherm.alles()) if Path("/proc", n).exists()]


v3 = w.nieuw()
wacht_op(lambda: v3.sessie is not None and re.search(r"[$#]", v3.scherm.alles()))
v3.stuur(b"sleep 25 & echo job $!\r")
wacht_op(lambda: bool(_still_there(v3)))
v3.stuur(b"exit\r")
klopt(wacht_op(lambda: w.tabs.count() == 1, 3), "exit while a program runs in the background: the tab closes")
_jobs = _still_there(v3)
klopt(len(_jobs) == 1, f"and that program goes on ({_jobs})")
if w.tabs.count() > 1:                                             # (the rest of this test wants one tab)
    w._vak_weg(w.vakken()[-1])
v3 = w.nieuw(opdracht=["/bin/bash", "-mc", "sleep 25 & echo job $!; seq 1 5000; echo THE END; exit 4"])
klopt(wacht_op(lambda: v3.code == 4, 5) and "5000\nTHE END" in v3.scherm.alles() and v3.bezig() is None,
      f"a program that ends and leaves one behind: all its text is there, and it says that it stopped ({v3.code})")
_jobs += _still_there(v3)
for _pid in _jobs:
    os.kill(_pid, signal.SIGKILL)
w._vak_weg(w.vakken()[-1])
klopt(w.tabs.count() == 1, "one tab again")

# B450: started with a program: closing asks as well.
w5 = app_mod.Terminal({"map": str(THUIS), "opdracht": ["/bin/bash", str(THUIS / "install.sh")], "hold": True})
w5.show()
klopt(wacht_op(lambda: w5.tabs.tabText(0) == "bash"), f"the tab is named after the program ({w5.tabs.tabText(0)})")
vragen.clear()
antwoord["ja"] = False
w5.close()
klopt(w5.isVisible() and vragen == ["Terminal sluiten?"], f"closing while the installer still runs: asks first ({vragen})")
w5.veld().stuur(b"yes\r")
wacht_op(lambda: w5.veld().sessie is None)
vragen.clear()
w5.close()
klopt(not w5.isVisible() and not vragen, f"and not when it is done ({vragen})")
antwoord["ja"] = True
w.activateWindow()
QTest.qWaitForWindowActive(w)

# Klaar met een foutcode: het tabblad blijft, Enter start opnieuw.
v4 = w.nieuw(opdracht=["/bin/bash", "-c", "exit 4"])
klopt(wacht_op(lambda: v4.code == 4) and "code 4" in v4.scherm.alles() and w.tabs.count() == 2,
      "een programma dat met een fout stopt: het tabblad blijft en zegt het")
klopt(wacht_op(lambda: w.tabs.tabText(w.tab_van(v4)) == "Klaar"), "het tabblad heet 'Klaar'")
v4.opdracht = SHELL
QTest.keyClick(v4, Qt.Key.Key_Return)
klopt(wacht_op(lambda: v4.sessie is not None and v4.code is None), "Enter: opnieuw starten")
v4.stuur(b"exit 0\r")
klopt(wacht_op(lambda: w.tabs.count() == 1), "en dan weer gewoon dicht")
v5 = w.nieuw(opdracht=["/bin/bash", "-c", "echo klaar"], hold=True)
klopt(wacht_op(lambda: v5.code == 0) and "Klaar." in v5.scherm.alles() and w.tabs.count() == 2,
      "--hold: ook als het goed ging, blijft het tabblad open (voor installatiescripts)")
QTest.keyClick(v5, Qt.Key.Key_Escape)
klopt(wacht_op(lambda: w.tabs.count() == 1), "Esc sluit dat tabblad")

# Side by side (Ctrl+Shift+D): two terminals in one tab.
w.a_splits.trigger()
vs = w.veld()
klopt(w.tabs.count() == 1 and vs is not v and w.vak_van(vs) is w.vak_van(v) and len(w.vak_van(v).velden()) == 2
      and vs.hasFocus(), "split: a second terminal next to the first, in the same tab, and you type in it")
klopt(wacht_op(lambda: vs.sessie is not None and vs.map() == v.map()), "in the same folder")
klopt(wacht_op(lambda: abs(v.width() - vs.width()) <= 8 and v.width() > 200),
      f"both get half of the width ({v.width()}, {vs.width()})")
QTest.mouseClick(v, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(20, 20))
klopt(w.veld() is v and v.hasFocus(), "click the other one: now you type there")
vs.stuur(b"sleep 30\r")
klopt(wacht_op(lambda: vs.bezig() == "sleep") and wacht_op(lambda: "sleep" not in w.tabs.tabText(0)),
      "the tab is named after the terminal you type in")
vs.setFocus()
klopt(wacht_op(lambda: w.tabs.tabText(0) == "sleep"), "focus the other: the tab follows")
vragen.clear()
antwoord["ja"] = False
klopt(not w.sluit_vak() and len(w.vak_van(v).velden()) == 2 and vragen == ["Dit deel sluiten?"],
      "closing a pane with something running: ask first")
antwoord["ja"] = True
klopt(w.sluit_vak() and w.tabs.count() == 1 and w.vak_van(v).velden() == [v] and w.veld() is v,
      "'yes': only that pane closes, the tab stays with the other")
w.splits()
vs2 = w.veld()
wacht_op(lambda: vs2.sessie is not None and re.search(r"[$#]", vs2.scherm.alles()))
vs2.stuur(b"exit\r")
klopt(wacht_op(lambda: w.vak_van(v).velden() == [v]) and w.tabs.count() == 1 and w.veld() is v,
      "exit in a pane: that pane goes, the tab stays")


# B453: Alt+arrow goes to the terminal on that side. When there is none on that side, the key is for the program.
def _alt(key) -> tuple:
    """Alt+arrow: the terminal where you are then, and what the programs got."""
    sent: list = []
    panes = w.vak_van(w.veld()).velden()
    for p in panes:
        p.stuur = lambda data, naar_onder=True: sent.append(data)
    QTest.keyClick(app_mod.QApplication.focusWidget(), key, Qt.KeyboardModifier.AltModifier)
    for p in panes:
        del p.stuur
    return w.veld(), sent


_left, _right = Qt.Key.Key_Left, Qt.Key.Key_Right
klopt(_alt(_left) == (v, [b"\x1b[1;3D"]) and _alt(_right) == (v, [b"\x1b[1;3C"]), "one terminal: Alt+arrow is for the program")
vs2 = w.splits()
vs3 = w.splits()
_went = [_alt(k) for k in (_left, _left, _left, _right, _right, _right)]
klopt(_went == [(vs2, []), (v, []), (v, [b"\x1b[1;3D"]), (vs2, []), (vs3, []), (vs3, [b"\x1b[1;3C"])],
      f"three side by side: Alt+arrow goes one to that side, and past the last one it is for the program ({_went})")
klopt(_alt(Qt.Key.Key_Up) == (vs3, [b"\x1b[1;3A"]), "Alt+Up is always for the program: nothing stands above")


def _in_menu(text: str) -> tuple | None:
    """Is this in the menu now, can you click it, and its key."""
    w.menu.aboutToShow.emit()
    found = next(((a.isEnabled(), a.shortcut().toString()) for a in w.menu.actions() if a.text() == text and a.isVisible()), None)
    w.menu.aboutToHide.emit()
    return found


klopt((_in_menu("Naar het linkerdeel"), _in_menu("Naar het rechterdeel")) == ((True, "Alt+Left"), (False, "Alt+Right")),
      f"and it is in the menu, with its key ({_in_menu('Naar het linkerdeel')}, {_in_menu('Naar het rechterdeel')})")
klopt(_alt(_left) == (vs2, []), "after the menu the keys still work")
_style = w.inst["cursor"]
w.menu.aboutToShow.emit()
w.menu.aboutToHide.emit()          # (the menu closes first, then comes what you chose in it)
w.cursor_acties["blok"].trigger()
klopt(w.inst["cursor"] == "blok" and w.a_kopieer.isEnabled() and _alt(_left) == (v, []) and _alt(_right) == (vs2, []),
      "and after a choice in Settings in the menu too, also Ctrl+Shift+C")
w.zet("cursor", _style)
for p in (vs3, vs2):
    p.setFocus()
    w.sluit_vak(vragen=False)
klopt(w.veld() is v and _in_menu("Naar het linkerdeel") is None and _in_menu("Dit deel sluiten") is None,
      "with one terminal they are not in the menu")

# Slepen van een bestand, map openen, nieuw venster.
verstuurd.clear()
v.stuur = lambda data, naar_onder=True: (verstuurd.append(data), echt_stuur(data, naar_onder))[1]
from PySide6.QtCore import QMimeData, QUrl  # noqa: E402
from PySide6.QtGui import QDropEvent  # noqa: E402
md = QMimeData()
md.setUrls([QUrl.fromLocalFile(str(THUIS / "mijn foto.jpg"))])
v.dropEvent(QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, md, Qt.MouseButton.NoButton,
                       Qt.KeyboardModifier.NoModifier))
klopt([x.removeprefix(b"\x1b[200~").removesuffix(b"\x1b[201~") for x in verstuurd] == [f"'{THUIS}/mijn foto.jpg' ".encode()],
      f"een bestand erin slepen: het pad, met aanhalingstekens ({verstuurd})")
verstuurd.clear()
md.setUrls([QUrl.fromLocalFile(str(THUIS / "foto\x03  touch it-ran\r.jpg"))])
_drop = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, md, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
v.scherm.haakjes_plakken, _marks = True, v.scherm.haakjes_plakken
v.dropEvent(_drop)
v.scherm.haakjes_plakken = _marks
klopt(verstuurd == [f"\x1b[200~$'{THUIS}/foto\\x03  touch it-ran\\x0d.jpg' \x1b[201~".encode()],
      f"a dropped name cannot press Ctrl+C or Enter, and comes in as pasted text (B449) ({verstuurd})")
v.stuur = echt_stuur
wacht(0.2)
QTest.keyClick(v, Qt.Key.Key_U, Qt.KeyboardModifier.ControlModifier)   # de regel weer leeg
wacht_op(lambda: "mijn foto" not in v.scherm.tekst_tussen((v.scherm.scherm_id() + v.scherm.y, 0),
                                                         (v.scherm.scherm_id() + v.scherm.y, v.scherm.kolommen)))
w.open_in_bestanden()
w.nieuw_venster()
klopt(("bugos-files", v.map()) in gestart and ("bugos-terminal", "--map", v.map()) in gestart,
      "deze map in Bestanden openen; een nieuw venster op dezelfde plek")

# B464: Rename tab says "Leave empty: the name follows the folder or the program again", so an empty name can be saved.
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402


def rename_tab(text: str) -> tuple[bool, str]:
    """(could you press Save?, the name of the tab), after typing this in the question."""
    could = []

    def answer():
        d = QApplication.activeModalWidget()
        if d is None:
            QTimer.singleShot(20, answer)
            return
        d.findChildren(QLineEdit)[0].setText(text)
        could.append(d.ja.isEnabled())
        d.ja.click() if could[0] else d.reject()

    QTimer.singleShot(0, answer)
    w.geef_naam(0)
    return could[0], w.tabs.tabText(0)


_own = w.tabs.tabText(0)
_names = [rename_tab("Mijn server"), rename_tab("  "), rename_tab("Nog een"), rename_tab("")]
klopt(_names == [(True, "Mijn server"), (True, _own), (True, "Nog een"), (True, _own)], f"an empty name brings the automatic one back ({_names})")

# Wissen.
v.wis()
klopt(len(v.scherm.geschiedenis) == 0 and not v.balk.isVisible(), "wissen: ook de geschiedenis weg")

# Het venster sluiten terwijl er iets draait.
v.stuur(b"sleep 30\r")
wacht_op(lambda: v.bezig() == "sleep")
vragen.clear()
antwoord["ja"] = False
w.close()
klopt(w.isVisible() and vragen == ["Terminal sluiten?"], "het venster sluiten terwijl er iets draait: eerst vragen")
antwoord["ja"] = True
w.close()
klopt(not w.isVisible() and v.sessie is None, "'ja': dicht, en alles stopt")

# ===================================================================================================== in BugOS
DESKTOP = (ROOT / "system_files/usr/share/applications/bugos-terminal.desktop").read_text(encoding="utf-8")
klopt("Name[nl]=Terminal" in DESKTOP and "Categories=System;TerminalEmulator;" in DESKTOP
      and "X-KDE-Shortcuts=Ctrl+Alt+T" in DESKTOP and "Icon=bugos-terminal" in DESKTOP,
      "startmenu: 'Terminal' van BugOS, met Ctrl+Alt+T")
STIJL = (ROOT / "build_files/style.sh").read_text(encoding="utf-8")
klopt("--key TerminalApplication bugos-terminal" in STIJL and "--key TerminalService bugos-terminal.desktop" in STIJL,
      "KDE opent een terminal ('Terminal hier openen', htop) in die van BugOS")
klopt("verberg org.kde.konsole.desktop" in STIJL and re.search(r"for app in [^\n]*bugos-terminal[^\n]*; do", STIJL)
      and re.search(r"for f in [^\n]*org\.kde\.konsole\.desktop", STIJL) is not None,
      "Konsole blijft als reserve, verborgen, zonder Ctrl+Alt+T (kde_sneltoetsen_uit)")
SHELL_QML = (ROOT / "system_files/usr/share/bugos/shell/Shell.qml").read_text(encoding="utf-8")
klopt('startApp("bugos-terminal.desktop")' in SHELL_QML and "org.kde.konsole" not in SHELL_QML,
      "Win+X: Terminal opent die van BugOS")
klopt((ROOT / "system_files/usr/share/icons/BugOS/apps/scalable/bugos-terminal.svg").exists(),
      "een eigen pictogram")
klopt(re.search(r"bugos-terminal.*--hold", (ROOT / "system_files/usr/lib/bugos/python/bugos_appimage.py")
                .read_text(encoding="utf-8")) is not None, "installatiescripts (AppImage) openen in de eigen Terminal")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
