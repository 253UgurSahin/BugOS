"""BugOS Terminal - het hart, zonder Qt: het scherm van de terminal, de toetsen en het proces (de shell).

Jip-en-Janneke: een programma in de terminal (bash, nano, htop, vim) stuurt tekst met stuurcodes ('ga naar regel 3',
'maak dit rood', 'wis de regel'). Scherm leest die codes en houdt bij welke letter in welk vakje staat, met welke
kleur. Het venster (bugos-terminal) tekent dat alleen maar. Andersom maakt toets() van een toets op het toetsenbord
de bytes die het programma verwacht (pijltje omhoog = ESC [ A).

Wat Scherm kent, is wat xterm-256color belooft (TERM): de VT100/VT220-codes, 256 kleuren en ware kleuren, een
tweede scherm voor programma's die het hele scherm gebruiken (vim, htop, less), een scrollgebied, muis, 'plakken
tussen haakjes' (zodat plakken niet meteen iets uitvoert), titels, brede tekens (中文, emoji) en de lijntjes van DEC.
Niets wordt uitgevoerd: een stuurcode kan alleen het scherm veranderen of een kort, vast antwoord vragen (waar staat
de cursor?). Het klembord schrijven (OSC 52) doet Scherm bewust niet: dat zou elk programma stiekem kunnen.

Sessie start de shell in een pseudo-terminal (pty), zoals elke terminal dat doet.
"""
from __future__ import annotations

import bisect
import codecs
import contextlib
import fcntl
import functools
import os
import pwd
import re
import shlex
import shutil
import signal
import struct
import subprocess
import termios
import unicodedata
from collections import deque
from dataclasses import dataclass

GESCHIEDENIS = 10_000      # zoveel regels kun je terugscrollen

# ===================================================================================================== kleuren
# De kleuren van BugOS voor de terminal (dezelfde als het Konsole-profiel, zie tools/konsole/make.py en
# tools/test_terminal.py, dat ze naast elkaar legt). 0-7 gewoon, 8-15 fel (zwart, rood, groen, geel, blauw, paars,
# cyaan, wit). Het venster zelf gebruikt alleen het accent; deze kleuren zijn voor wat programma's zelf kleuren
# (ls, git, een prompt), anders kun je geen fouten van gewone regels onderscheiden. Eén verschil met Konsole: fel
# wit (15) is in licht ook echt wit. Programma's zetten dat op een gekleurde balk (htop, mc: wit op blauw); in het
# Konsole-profiel is het daar zwart.
PALETTEN = {
    "licht": {
        "achter": "#FFFFFF", "voor": "#16171C",
        "ansi": ["#16171C", "#C8213A", "#0E7A48", "#8F5600", "#2A6FDC", "#8457EA", "#0B8483", "#D5D0D0",
                 "#6B7080", "#A01A2E", "#0B623A", "#724500", "#2259B0", "#6A46BB", "#096A69", "#FFFFFF"],
    },
    "donker": {
        "achter": "#0B0B0D", "voor": "#EDEEF1",
        "ansi": ["#3A3B42", "#FF6B70", "#3FD17F", "#F2B544", "#2F7BF5", "#8B5CF6", "#0EA5A4", "#A3A8B4",
                 "#868C98", "#FF898D", "#65DA99", "#F5C469", "#5995F7", "#A27DF8", "#3EB7B6", "#EDEEF1"],
    },
}

WARE_KLEUR = 0x1000000     # voor/achter >= dit: een ware kleur (0xRRGGBB erin), anders een nummer uit 256


def kleur256(i: int, ansi: list[str]) -> str:
    """Kleur nummer i (0-255) als #RRGGBB: 0-15 uit het palet, dan een kubus van 6x6x6 en 24 grijzen."""
    if i < 16:
        return ansi[i]
    if i < 232:
        i -= 16
        stap = (0, 95, 135, 175, 215, 255)
        return "#%02X%02X%02X" % (stap[i // 36], stap[i // 6 % 6], stap[i % 6])
    g = 8 + (i - 232) * 10
    return "#%02X%02X%02X" % (g, g, g)


def kleur_hex(waarde: int, ansi: list[str], standaard: str) -> str:
    if waarde < 0:
        return standaard
    if waarde >= WARE_KLEUR:
        return "#%06X" % (waarde - WARE_KLEUR)
    return kleur256(waarde, ansi)


# ===================================================================================================== een vakje

@dataclass(frozen=True, slots=True)
class Stijl:
    """Hoe een letter eruitziet. voor/achter: -1 is de gewone kleur, 0-255 een nummer, >= WARE_KLEUR een ware kleur."""
    voor: int = -1
    achter: int = -1
    vet: bool = False
    zwak: bool = False
    schuin: bool = False
    onder: int = 0          # 0 geen, 1 streep, 2 dubbel, 3 golfje
    knipper: bool = False
    omgekeerd: bool = False
    verborgen: bool = False
    door: bool = False      # doorgestreept


GEWOON = Stijl()
_STIJLEN: dict[Stijl, Stijl] = {GEWOON: GEWOON}


def _uniek(s: Stijl) -> Stijl:
    """Eén object per stijl (zuinig, en 'is' werkt om te vergelijken)."""
    if len(_STIJLEN) > 20_000:      # een programma dat duizenden ware kleuren gebruikt: begin opnieuw
        _STIJLEN.clear()
        _STIJLEN[GEWOON] = GEWOON
    return _STIJLEN.setdefault(s, s)


class Regel:
    """Een regel van het scherm: per vakje een teken en een stijl. Een breed teken (中, een emoji) staat in twee
    vakjes: het teken in het eerste, "" in het tweede. door: de regel loopt vanzelf door op de volgende (te lang); it is
    the number of cells that were used here then, also when the window gets another width (0: it does not run on)."""
    __slots__ = ("tekens", "stijlen", "door")

    def __init__(self, breed: int, stijl: Stijl = GEWOON):
        self.tekens: list[str] = [" "] * breed
        self.stijlen: list[Stijl] = [stijl] * breed
        self.door = 0

    def tekst(self) -> str:
        return "".join(self.tekens)

    def __repr__(self) -> str:
        return f"Regel({self.tekst().rstrip()!r})"


@functools.lru_cache(maxsize=4096)
def breedte(c: str) -> int:
    """Hoeveel vakjes een teken nodig heeft: 0 (een accent dat op de vorige letter komt), 1 of 2 (中, emoji)."""
    o = ord(c)
    if o < 0x300:
        return 1
    if unicodedata.combining(c) or unicodedata.category(c) in ("Mn", "Me", "Cf"):
        return 0
    if 0xFE00 <= o <= 0xFE0F:     # keuze-tekens voor emoji
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


# De lijntjes van DEC (ESC ( 0): wat mc, dialog en oude programma's gebruiken voor kaders.
DEC_LIJNTJES = str.maketrans({
    "`": "◆", "a": "▒", "b": "␉", "c": "␌", "d": "␍", "e": "␊", "f": "°", "g": "±", "h": "␤", "i": "␋",
    "j": "┘", "k": "┐", "l": "┌", "m": "└", "n": "┼", "o": "⎺", "p": "⎻", "q": "─", "r": "⎼", "s": "⎽",
    "t": "├", "u": "┤", "v": "┴", "w": "┬", "x": "│", "y": "≤", "z": "≥", "{": "π", "|": "≠", "}": "£", "~": "·",
})

_GEWONE_TEKST = re.compile(r"[^\x00-\x1f\x7f-\x9f]+")
_OSC_EIND = re.compile(r"[\x07\x1b\x18\x1a]")
_STRING_EIND = re.compile(r"[\x1b\x18\x1a]")

GROND, ESC, ESC_TUSSEN, CSI, OSC, OSC_ESC, STRING, STRING_ESC = range(8)


# ===================================================================================================== het scherm

class Scherm:
    """Wat er op het scherm van de terminal staat, en wat de stuurcodes ermee doen.

    voer(bytes) leest de uitvoer van het programma. Daarna:
      regels           de regels van het scherm (rijen stuks), x/y de cursor
      geschiedenis     regels die bovenaan van het scherm geschoven zijn (om terug te scrollen)
      antwoord         bytes die terug naar het programma moeten (bijvoorbeeld 'de cursor staat op 3;7')
      titel, bel       de titel die het programma vroeg, hoe vaak het belletje ging
    Elke regel heeft een vast nummer (id) dat niet verandert als er regels bij komen: eerste is het nummer van de
    oudste regel in de geschiedenis, scherm_id() dat van de bovenste regel van het scherm."""

    def __init__(self, kolommen: int = 80, rijen: int = 24, geschiedenis: int = GESCHIEDENIS):
        self.kolommen = max(2, kolommen)
        self.rijen = max(1, rijen)
        self.geschiedenis: deque[Regel] = deque(maxlen=max(0, geschiedenis))
        self.eerste = 0
        self.titel = ""
        self._titels: list[str] = []
        self.bel = 0
        self.antwoord = bytearray()
        self.voor_hex = PALETTEN["donker"]["voor"]     # voor het antwoord op 'welke kleur heb je?' (vim vraagt dat)
        self.achter_hex = PALETTEN["donker"]["achter"]
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._staat = GROND
        self._buf = ""
        self._esc_tussen = ""
        self._te_lang = False
        self._herstart()
        self.regels = [self._nieuwe_regel() for _ in range(self.rijen)]

    # ------------------------------------------------------------------------------------------- toestand
    def _herstart(self) -> None:
        """Alles terug zoals bij het begin (ESC c), behalve de geschiedenis."""
        self.x = self.y = 0
        self.stijl = GEWOON
        self.boven, self.onder = 0, self.rijen - 1
        self.autowrap = True
        self.cursor_zichtbaar = True
        self.cursorvorm: str | None = None    # None: wat je zelf koos; anders 'blok', 'streep' of 'lijn'
        self.cursor_knippert: bool | None = None
        self.app_cursor = False               # pijltjes als ESC O A (vim, less) in plaats van ESC [ A
        self.app_keypad = False
        self.invoegen = False
        self.oorsprong = False                # cursor telt vanaf het scrollgebied
        self.haakjes_plakken = False          # plakken tussen ESC [200~ en ESC [201~
        self.muis = 0                         # 0 uit, 9, 1000 (klik), 1002 (slepen), 1003 (alle beweging)
        self.muis_sgr = False
        self.focus_melden = False
        self.alt_scrollen = True              # muiswiel in vim/less als pijltjes (alleen op het tweede scherm)
        self.synchroon = False                # het programma tekent een heel scherm: wacht met tekenen
        self.omgekeerd_scherm = False
        self.alt = False
        self._hoofd: list[Regel] | None = None
        self._wrap_wacht = False
        self._g = ["B", "B"]                  # tekenset G0 en G1: B gewoon, 0 de DEC-lijntjes
        self._gl = 0
        self._bewaard = None
        self._laatste = " "
        self.tabs = set(range(8, 1000, 8))

    def _nieuwe_regel(self, stijl: Stijl = GEWOON) -> Regel:
        return Regel(self.kolommen, stijl)

    def _leeg(self) -> Stijl:
        """De stijl van een gewist vakje: de achtergrond blijft die van nu (zoals xterm)."""
        if self.stijl.achter == -1 and not self.stijl.omgekeerd:
            return GEWOON
        return _uniek(Stijl(achter=self.stijl.achter, omgekeerd=self.stijl.omgekeerd))

    def scherm_id(self) -> int:
        """Het nummer van de bovenste regel van het scherm."""
        return self.eerste + len(self.geschiedenis)

    def eerste_id(self) -> int:
        """Het nummer van de oudste regel die je kunt zien (op het tweede scherm is er geen geschiedenis)."""
        return self.scherm_id() if self.alt else self.eerste

    def regel_op(self, rid: int) -> Regel | None:
        i = rid - self.eerste
        h = len(self.geschiedenis)
        if 0 <= i < h:
            return None if self.alt else self.geschiedenis[i]
        if h <= i < h + self.rijen:
            return self.regels[i - h]
        return None

    # ------------------------------------------------------------------------------------------- lezen
    def voer(self, data: bytes) -> None:
        """Lees uitvoer van het programma (bytes, UTF-8; een teken mag over twee stukken verdeeld zijn)."""
        self._verwerk(self._decoder.decode(data))

    def voer_tekst(self, tekst: str) -> None:
        self._verwerk(tekst)

    def _verwerk(self, s: str) -> None:
        i, n = 0, len(s)
        while i < n:
            st = self._staat
            if st == GROND:
                m = _GEWONE_TEKST.match(s, i)
                if m:
                    self._schrijf(m.group())
                    i = m.end()
                    continue
                c = s[i]
                i += 1
                self._besturing(c)
            elif st == CSI:
                j = i
                while j < n:
                    c = s[j]
                    if "\x40" <= c <= "\x7e" or c < " ":
                        break
                    j += 1
                stuk = s[i:j]
                if len(self._buf) + len(stuk) > 256:
                    self._te_lang = True
                else:
                    self._buf += stuk
                i = j
                if j < n:
                    c = s[j]
                    i += 1
                    if c < " ":
                        if c in "\x18\x1a":
                            self._staat = GROND
                        elif c == "\x1b":
                            self._staat = ESC
                        else:
                            self._besturing(c)    # een stuurteken midden in een reeks: toch uitvoeren
                        continue
                    self._staat = GROND
                    if not self._te_lang:
                        self._csi(self._buf, c)
                    self._buf = ""
                    self._te_lang = False
            elif st == ESC:
                c = s[i]
                i += 1
                self._esc(c)
            elif st == ESC_TUSSEN:
                c = s[i]
                i += 1
                self._staat = GROND
                t = self._esc_tussen
                if t in "()" and c in "0AB12":
                    self._g["()".index(t)] = "0" if c == "0" else "B"
                elif t == "#" and c == "8":
                    self._decaln()
            elif st == OSC:
                m = _OSC_EIND.search(s, i)
                eind = m.start() if m else n
                if len(self._buf) < 65536:
                    self._buf += s[i:eind]
                i = eind
                if m:
                    i += 1
                    c = m.group()
                    if c == "\x07":
                        self._staat = GROND
                        self._osc(self._buf, "\x07")
                        self._buf = ""
                    elif c == "\x1b":
                        self._staat = OSC_ESC
                    else:
                        self._staat = GROND
                        self._buf = ""
            elif st == OSC_ESC:
                self._osc(self._buf, "\x1b\\")
                self._buf = ""
                if s[i] == "\\":
                    i += 1
                    self._staat = GROND
                else:
                    self._staat = ESC          # een nieuwe ESC-reeks begint: die lezen we gewoon verder
            elif st == STRING:
                m = _STRING_EIND.search(s, i)
                if not m:
                    i = n
                else:
                    i = m.end()
                    self._staat = STRING_ESC if m.group() == "\x1b" else GROND
            elif st == STRING_ESC:
                if s[i] == "\\":
                    i += 1
                    self._staat = GROND
                else:
                    self._staat = ESC

    # ------------------------------------------------------------------------------------------- tekst
    def _schrijf(self, tekst: str) -> None:
        if self._g[self._gl] == "0":
            tekst = tekst.translate(DEC_LIJNTJES)
        self._laatste = tekst[-1]
        if tekst.isascii():
            self._schrijf_smal(tekst)
            return
        for c in tekst:
            w = breedte(c)
            if w == 0:
                self._plak_aan(c)
                continue
            if w == 2 and self.kolommen < 2:
                continue
            if self._wrap_wacht or (w == 2 and self.x == self.kolommen - 1):
                if w == 2 and not self._wrap_wacht:
                    self.regels[self.y].tekens[self.x] = " "    # past niet meer: de rest van de regel leeg
                if not self.autowrap:
                    if w == 2:
                        continue
                    self.x = self.kolommen - 1
                else:
                    self._doorloop()
                self._wrap_wacht = False
            r = self.regels[self.y]
            if self.invoegen:
                self._voeg_vakjes_in(r, self.x, w)
            self._breek_breed(r, self.x)
            if w == 2:
                self._breek_breed(r, self.x + 1)
            r.tekens[self.x] = c
            r.stijlen[self.x] = self.stijl
            if w == 2:
                r.tekens[self.x + 1] = ""
                r.stijlen[self.x + 1] = self.stijl
                if self.x + 2 < len(r.tekens) and r.tekens[self.x + 2] == "":
                    r.tekens[self.x + 2] = " "
            elif self.x + 1 < len(r.tekens) and r.tekens[self.x + 1] == "":
                r.tekens[self.x + 1] = " "
            self.x += w
            if self.x >= self.kolommen:
                self.x = self.kolommen - 1
                self._wrap_wacht = True

    def _schrijf_smal(self, tekst: str) -> None:
        """Snel: gewone tekst (alles één vakje breed), regel voor regel in één keer."""
        k = self.kolommen
        while tekst:
            if self._wrap_wacht:
                if self.autowrap:
                    self._doorloop()
                else:
                    tekst = tekst[-1]
                    self.x = k - 1
                self._wrap_wacht = False
            r = self.regels[self.y]
            stuk = tekst[:k - self.x]
            tekst = tekst[len(stuk):]
            n = len(stuk)
            if self.invoegen:
                self._voeg_vakjes_in(r, self.x, n)
            self._breek_breed(r, self.x)
            self._breek_breed(r, self.x + n)
            r.tekens[self.x:self.x + n] = stuk
            r.stijlen[self.x:self.x + n] = [self.stijl] * n
            self.x += n
            if self.x >= k:
                self.x = k - 1
                self._wrap_wacht = True

    def _doorloop(self) -> None:
        """De regel is vol: verder op de volgende (en onthoud dat het één lange regel was)."""
        self.regels[self.y].door = self.kolommen if self._wrap_wacht else self.x      # (x: a wide character does not fit)
        self.x = 0
        self._index()

    def _breek_breed(self, r: Regel, x: int) -> None:
        """Schrijf je over de helft van een breed teken, dan verdwijnt de andere helft ook."""
        if 0 < x < len(r.tekens) and r.tekens[x] == "":
            r.tekens[x - 1] = " "

    def _plak_aan(self, c: str) -> None:
        """Een accent of een emoji-plakteken: bij de vorige letter."""
        x = self.x if self._wrap_wacht else self.x - 1
        r = self.regels[self.y]
        if x < 0:
            return
        if r.tekens[x] == "" and x > 0:
            x -= 1
        if len(r.tekens[x]) < 16:
            r.tekens[x] += c

    def _voeg_vakjes_in(self, r: Regel, x: int, n: int) -> None:
        del r.tekens[self.kolommen:]
        del r.stijlen[self.kolommen:]
        n = min(n, self.kolommen - x)
        r.tekens[x:x] = [" "] * n
        r.stijlen[x:x] = [self._leeg()] * n
        del r.tekens[self.kolommen:]
        del r.stijlen[self.kolommen:]

    # ------------------------------------------------------------------------------------------- stuurtekens
    def _besturing(self, c: str) -> None:
        if c == "\x1b":
            self._staat = ESC
        elif c == "\r":
            self.x = 0
            self._wrap_wacht = False
        elif c in "\n\x0b\x0c":
            self._index()
            self._wrap_wacht = False
        elif c == "\x08":
            if self._wrap_wacht:
                self._wrap_wacht = False
            else:
                self.x = max(0, self.x - 1)
        elif c == "\t":
            self._tab(1)
        elif c == "\x07":
            self.bel += 1
        elif c == "\x0e":
            self._gl = 1
        elif c == "\x0f":
            self._gl = 0

    def _tab(self, n: int) -> None:
        """n tabs forward, or to the last column. (n can be any number that a program sends, so no counting to it.)"""
        self._wrap_wacht = False
        ahead = sorted(t for t in self.tabs if self.x < t < self.kolommen)
        self.x = ahead[n - 1] if n <= len(ahead) else self.kolommen - 1

    def _tab_terug(self, n: int) -> None:
        self._wrap_wacht = False
        behind = sorted((t for t in self.tabs if t < self.x), reverse=True)
        self.x = behind[n - 1] if n <= len(behind) else 0

    def _index(self) -> None:
        """Een regel omlaag; onderaan het scrollgebied schuift alles een regel omhoog."""
        if self.y == self.onder:
            self._scroll_op(1)
        elif self.y < self.rijen - 1:
            self.y += 1

    def _omhoog_index(self) -> None:
        if self.y == self.boven:
            self._scroll_neer(1)
        elif self.y > 0:
            self.y -= 1

    def _scroll_op(self, n: int) -> None:
        n = min(n, self.onder - self.boven + 1)
        for _ in range(n):
            weg = self.regels.pop(self.boven)
            if self.boven == 0 and not self.alt and self.geschiedenis.maxlen:
                if len(self.geschiedenis) == self.geschiedenis.maxlen:
                    self.eerste += 1
                self.geschiedenis.append(weg)
            self.regels.insert(self.onder, self._nieuwe_regel(self._leeg()))

    def _scroll_neer(self, n: int) -> None:
        n = min(n, self.onder - self.boven + 1)
        for _ in range(n):
            del self.regels[self.onder]
            self.regels.insert(self.boven, self._nieuwe_regel(self._leeg()))

    # ------------------------------------------------------------------------------------------- ESC
    def _esc(self, c: str) -> None:
        self._staat = GROND
        if c == "[":
            self._staat, self._buf, self._te_lang = CSI, "", False
        elif c == "]":
            self._staat, self._buf = OSC, ""
        elif c in "PX^_":
            self._staat = STRING
        elif c in "()*+-./#% ":
            self._staat, self._esc_tussen = ESC_TUSSEN, c
        elif c == "7":
            self._bewaar()
        elif c == "8":
            self._herstel()
        elif c == "D":
            self._index()
            self._wrap_wacht = False
        elif c == "E":
            self.x = 0
            self._index()
            self._wrap_wacht = False
        elif c == "M":
            self._omhoog_index()
            self._wrap_wacht = False
        elif c == "H":
            self.tabs.add(self.x)
        elif c == "c":
            self._volledig_herstarten()
        elif c == "=":
            self.app_keypad = True
        elif c == ">":
            self.app_keypad = False
        elif c == "\x1b":
            self._staat = ESC
        elif c < " ":
            self._besturing(c)

    def _volledig_herstarten(self) -> None:
        if self.alt:
            self._naar_hoofd(False)
        self._herstart()
        self.regels = [self._nieuwe_regel() for _ in range(self.rijen)]
        self.titel = ""

    def _bewaar(self) -> None:
        self._bewaard = (self.x, self.y, self.stijl, self.oorsprong, list(self._g), self._gl, self._wrap_wacht)

    def _herstel(self) -> None:
        if self._bewaard is None:
            self.x = self.y = 0
            self.stijl = GEWOON
            self.oorsprong = False
            self._wrap_wacht = False
            return
        x, y, self.stijl, self.oorsprong, g, self._gl, self._wrap_wacht = self._bewaard
        self._g = list(g)
        self.x = min(x, self.kolommen - 1)
        self.y = min(y, self.rijen - 1)

    def _decaln(self) -> None:
        for r in self.regels:
            r.tekens[:] = ["E"] * self.kolommen
            r.stijlen[:] = [GEWOON] * self.kolommen
        self.x = self.y = 0

    # ------------------------------------------------------------------------------------------- CSI
    def _csi(self, reeks: str, eind: str) -> None:
        prive = ""
        if reeks and reeks[0] in "?<>=":
            prive, reeks = reeks[0], reeks[1:]
        k = len(reeks)
        while k and "\x20" <= reeks[k - 1] <= "\x2f":
            k -= 1
        reeks, tussen = reeks[:k], reeks[k:]
        if eind == "m" and not prive and not tussen:
            self._sgr(reeks)
            return
        p = []
        for d in reeks.split(";"):
            d = d.split(":", 1)[0]
            p.append(int(d) if d.isdigit() and len(d) < 7 else 0)

        def a(i: int = 0, std: int = 1) -> int:
            v = p[i] if i < len(p) else 0
            return v if v else std

        if prive == "?":
            if eind in "hl":
                for m in p:
                    self._prive_modus(m, eind == "h")
            elif eind == "n" and a(0, 0) == 6:
                self._antwoord(f"\x1b[?{self._rij_voor_melding()};{self.x + 1}R")
            return
        if prive == ">":
            if eind == "c":
                self._antwoord("\x1b[>1;115;0c")
            elif eind == "q":
                self._antwoord("\x1bP>|BugOS Terminal\x1b\\")
            return
        if prive:
            return
        if tussen == " " and eind == "q":
            v = a(0, 0)
            self.cursorvorm = {0: None, 1: "blok", 2: "blok", 3: "lijn", 4: "lijn", 5: "streep", 6: "streep"}.get(v)
            self.cursor_knippert = None if v == 0 else v % 2 == 1
            return
        if tussen == "!" and eind == "p":
            self._zacht_herstarten()
            return
        if tussen:
            return
        if eind not in "nct":
            self._wrap_wacht = False     # de cursor gaat ergens heen: niet meer 'wachten op de volgende regel'
        k, r = self.kolommen, self.rijen
        if eind == "A":
            grens = self.boven if self.y >= self.boven else 0
            self.y = max(grens, self.y - a())
        elif eind in "Be":
            grens = self.onder if self.y <= self.onder else r - 1
            self.y = min(grens, self.y + a())
        elif eind in "Ca":
            self.x = min(k - 1, self.x + a())
        elif eind == "D":
            self.x = max(0, self.x - a())
        elif eind == "E":
            grens = self.onder if self.y <= self.onder else r - 1
            self.y, self.x = min(grens, self.y + a()), 0
        elif eind == "F":
            grens = self.boven if self.y >= self.boven else 0
            self.y, self.x = max(grens, self.y - a()), 0
        elif eind in "G`":
            self.x = min(k - 1, a() - 1)
        elif eind in "Hf":
            self._ga_naar(a(0) - 1, a(1) - 1)
        elif eind == "d":
            self._ga_naar(a(0) - 1, self.x)
        elif eind == "I":
            self._tab(a())
        elif eind == "Z":
            self._tab_terug(a())
        elif eind == "J":
            self._wis_scherm(a(0, 0))
        elif eind == "K":
            self._wis_regel(a(0, 0))
        elif eind == "X":
            rg = self.regels[self.y]
            n = min(a(), k - self.x)
            self._breek_breed(rg, self.x)
            self._breek_breed(rg, self.x + n)
            rg.tekens[self.x:self.x + n] = [" "] * n
            rg.stijlen[self.x:self.x + n] = [self._leeg()] * n
        elif eind == "@":
            self._voeg_vakjes_in(self.regels[self.y], self.x, a())
        elif eind == "P":
            rg = self.regels[self.y]
            del rg.tekens[k:]
            del rg.stijlen[k:]
            n = min(a(), k - self.x)
            del rg.tekens[self.x:self.x + n]
            del rg.stijlen[self.x:self.x + n]
            rg.tekens.extend([" "] * n)
            rg.stijlen.extend([self._leeg()] * n)
        elif eind == "L":
            if self.boven <= self.y <= self.onder:
                for _ in range(min(a(), self.onder - self.y + 1)):
                    del self.regels[self.onder]
                    self.regels.insert(self.y, self._nieuwe_regel(self._leeg()))
                self.x = 0
        elif eind == "M":
            if self.boven <= self.y <= self.onder:
                for _ in range(min(a(), self.onder - self.y + 1)):
                    del self.regels[self.y]
                    self.regels.insert(self.onder, self._nieuwe_regel(self._leeg()))
                self.x = 0
        elif eind == "S":
            self._scroll_op(a())
        elif eind == "T":
            self._scroll_neer(a())
        elif eind == "b":
            if self._laatste:
                self._schrijf(self._laatste * min(a(), 65535))
        elif eind == "g":
            if a(0, 0) == 0:
                self.tabs.discard(self.x)
            elif a(0, 0) == 3:
                self.tabs.clear()
        elif eind == "r":
            boven, onder = a(0) - 1, a(1, r) - 1
            onder = min(onder, r - 1)
            if boven < onder:
                self.boven, self.onder = boven, onder
                self._ga_naar(0, 0)
        elif eind == "s":
            self._bewaar()
        elif eind == "u":
            self._herstel()
        elif eind in "hl":
            for m in p:
                if m == 4:
                    self.invoegen = eind == "h"
        elif eind == "n":
            if a(0, 0) == 5:
                self._antwoord("\x1b[0n")
            elif a(0, 0) == 6:
                self._antwoord(f"\x1b[{self._rij_voor_melding()};{self.x + 1}R")
        elif eind == "c":
            if a(0, 0) == 0:
                self._antwoord("\x1b[?62;22c")
        elif eind == "t":
            if a(0, 0) == 18:
                self._antwoord(f"\x1b[8;{r};{k}t")
            elif a(0, 0) == 22:
                self._titels = (self._titels + [self.titel])[-10:]
            elif a(0, 0) == 23 and self._titels:
                self.titel = self._titels.pop()

    def _rij_voor_melding(self) -> int:
        return self.y - self.boven + 1 if self.oorsprong else self.y + 1

    def _ga_naar(self, y: int, x: int) -> None:
        self._wrap_wacht = False
        if self.oorsprong:
            self.y = max(self.boven, min(self.onder, y + self.boven))
        else:
            self.y = max(0, min(self.rijen - 1, y))
        self.x = max(0, min(self.kolommen - 1, x))

    def _wis_regel(self, hoe: int) -> None:
        rg = self.regels[self.y]
        k = self.kolommen
        leeg = self._leeg()
        del rg.tekens[k:]
        del rg.stijlen[k:]
        if hoe == 0:
            self._breek_breed(rg, self.x)
            rg.tekens[self.x:] = [" "] * (k - self.x)
            rg.stijlen[self.x:] = [leeg] * (k - self.x)
            rg.door = 0
        elif hoe == 1:
            self._breek_breed(rg, self.x + 1)
            rg.tekens[:self.x + 1] = [" "] * (self.x + 1)
            rg.stijlen[:self.x + 1] = [leeg] * (self.x + 1)
        elif hoe == 2:
            rg.tekens[:] = [" "] * k
            rg.stijlen[:] = [leeg] * k
            rg.door = 0

    def _wis_scherm(self, hoe: int) -> None:
        if hoe == 0:
            self._wis_regel(0)
            for y in range(self.y + 1, self.rijen):
                self.regels[y] = self._nieuwe_regel(self._leeg())
        elif hoe == 1:
            self._wis_regel(1)
            for y in range(self.y):
                self.regels[y] = self._nieuwe_regel(self._leeg())
        elif hoe == 2:
            self.regels = [self._nieuwe_regel(self._leeg()) for _ in range(self.rijen)]
        elif hoe == 3:
            self.wis_geschiedenis()

    def wis_geschiedenis(self) -> None:
        self.eerste += len(self.geschiedenis)
        self.geschiedenis.clear()

    def _prive_modus(self, m: int, aan: bool) -> None:
        if m == 1:
            self.app_cursor = aan
        elif m == 5:
            self.omgekeerd_scherm = aan
        elif m == 6:
            self.oorsprong = aan
            self._ga_naar(0, 0)
        elif m == 7:
            self.autowrap = aan
            if not aan:
                self._wrap_wacht = False
        elif m == 12:
            self.cursor_knippert = aan
        elif m == 25:
            self.cursor_zichtbaar = aan
        elif m in (9, 1000, 1002, 1003):
            self.muis = m if aan else 0
        elif m == 1004:
            self.focus_melden = aan
        elif m == 1006:
            self.muis_sgr = aan
        elif m == 1007:
            self.alt_scrollen = aan
        elif m == 2004:
            self.haakjes_plakken = aan
        elif m == 2026:
            self.synchroon = aan
        elif m == 1049:
            if aan:
                self._bewaar()
                self._naar_alt()
                self._wis_scherm(2)
            else:
                self._naar_hoofd(True)
        elif m == 1047:
            if aan:
                self._naar_alt()
            else:
                if self.alt:
                    self._wis_scherm(2)
                self._naar_hoofd(False)
        elif m == 47:
            if aan:
                self._naar_alt()
            else:
                self._naar_hoofd(False)

    def _naar_alt(self) -> None:
        if self.alt:
            return
        self._hoofd = self.regels
        self.regels = [self._nieuwe_regel() for _ in range(self.rijen)]
        self.alt = True

    def _naar_hoofd(self, herstel: bool) -> None:
        if not self.alt:
            return
        self.regels = self._hoofd if self._hoofd is not None else [self._nieuwe_regel() for _ in range(self.rijen)]
        self._hoofd = None
        self.alt = False
        if herstel:
            self._herstel()
        self._wrap_wacht = False

    def _zacht_herstarten(self) -> None:
        self.cursor_zichtbaar = True
        self.invoegen = self.oorsprong = self.app_cursor = self.app_keypad = False
        self.autowrap = True
        self.stijl = GEWOON
        self.boven, self.onder = 0, self.rijen - 1
        self._g, self._gl = ["B", "B"], 0
        self._bewaard = None
        self._wrap_wacht = False

    # ------------------------------------------------------------------------------------------- kleuren (SGR)
    def _sgr(self, reeks: str) -> None:
        s = self.stijl
        voor, achter, vet, zwak, schuin, onder = s.voor, s.achter, s.vet, s.zwak, s.schuin, s.onder
        knipper, omgekeerd, verborgen, door = s.knipper, s.omgekeerd, s.verborgen, s.door
        delen = reeks.split(";") if reeks else ["0"]
        i = 0
        while i < len(delen):
            d = delen[i]
            i += 1
            if ":" in d:
                sub = [int(x) if x.isdigit() else -1 for x in d.split(":")]
                code = sub[0]
                if code in (38, 48) and len(sub) >= 2:
                    kl = -2
                    if sub[1] == 5 and len(sub) >= 3:
                        kl = sub[2] if 0 <= sub[2] <= 255 else -2
                    elif sub[1] == 2:
                        rgb = sub[3:6] if len(sub) >= 6 else sub[2:5]
                        if len(rgb) == 3 and all(0 <= v <= 255 for v in rgb):
                            kl = WARE_KLEUR + (rgb[0] << 16) + (rgb[1] << 8) + rgb[2]
                    if kl != -2:
                        if code == 38:
                            voor = kl
                        else:
                            achter = kl
                elif code == 4:
                    onder = {0: 0, 1: 1, 2: 2, 3: 3, 4: 1, 5: 1}.get(sub[1] if len(sub) > 1 else 1, 1)
                continue
            code = int(d) if d.isdigit() and len(d) < 5 else (0 if d == "" else -1)
            if code in (38, 48, 58):
                kl = -2
                if i < len(delen) and delen[i] == "5" and i + 1 < len(delen):
                    v = delen[i + 1]
                    kl = int(v) if v.isdigit() and int(v) <= 255 else -2
                    i += 2
                elif i < len(delen) and delen[i] == "2" and i + 3 < len(delen):
                    rgb = delen[i + 1:i + 4]
                    i += 4
                    if all(v.isdigit() and int(v) <= 255 for v in rgb):
                        kl = WARE_KLEUR + (int(rgb[0]) << 16) + (int(rgb[1]) << 8) + int(rgb[2])
                else:
                    break      # onbekend: de rest kunnen we niet betrouwbaar lezen
                if kl != -2 and code == 38:
                    voor = kl
                elif kl != -2 and code == 48:
                    achter = kl
            elif code == 0:
                voor, achter, vet, zwak, schuin, onder = -1, -1, False, False, False, 0
                knipper = omgekeerd = verborgen = door = False
            elif code == 1:
                vet = True
            elif code == 2:
                zwak = True
            elif code == 3:
                schuin = True
            elif code == 4:
                onder = 1
            elif code in (5, 6):
                knipper = True
            elif code == 7:
                omgekeerd = True
            elif code == 8:
                verborgen = True
            elif code == 9:
                door = True
            elif code == 21:
                onder = 2
            elif code == 22:
                vet = zwak = False
            elif code == 23:
                schuin = False
            elif code == 24:
                onder = 0
            elif code == 25:
                knipper = False
            elif code == 27:
                omgekeerd = False
            elif code == 28:
                verborgen = False
            elif code == 29:
                door = False
            elif 30 <= code <= 37:
                voor = code - 30
            elif code == 39:
                voor = -1
            elif 40 <= code <= 47:
                achter = code - 40
            elif code == 49:
                achter = -1
            elif 90 <= code <= 97:
                voor = code - 90 + 8
            elif 100 <= code <= 107:
                achter = code - 100 + 8
        self.stijl = _uniek(Stijl(voor, achter, vet, zwak, schuin, onder, knipper, omgekeerd, verborgen, door))

    # ------------------------------------------------------------------------------------------- OSC
    def _osc(self, inhoud: str, eind: str) -> None:
        nummer, _, rest = inhoud.partition(";")
        if nummer in ("0", "2"):
            self.titel = "".join(c for c in rest if c >= " ")[:200]
        elif nummer in ("10", "11") and rest == "?":
            hx = (self.voor_hex if nummer == "10" else self.achter_hex).lower()
            r, g, b = hx[1:3], hx[3:5], hx[5:7]
            self._antwoord(f"\x1b]{nummer};rgb:{r}{r}/{g}{g}/{b}{b}{eind}")

    def _antwoord(self, tekst: str) -> None:
        if len(self.antwoord) < 4096:
            self.antwoord += tekst.encode()

    # ------------------------------------------------------------------------------------------- grootte
    def maat(self, kolommen: int, rijen: int) -> None:
        """Het venster werd groter of kleiner. Regels worden niet afgekapt (wordt het weer breder, dan staat de
        tekst er nog); worden er rijen minder, dan schuiven de bovenste in de geschiedenis (de cursor blijft
        zichtbaar), worden het er meer, dan komen ze daar weer uit."""
        kolommen, rijen = max(2, kolommen), max(1, rijen)
        if (kolommen, rijen) == (self.kolommen, self.rijen):
            return
        self.kolommen = kolommen
        hoofd_regels = self._hoofd if self.alt else self.regels
        if hoofd_regels is not None:
            self._pas_rijen(hoofd_regels, rijen, hoofd=True)
        if self.alt:
            self._pas_rijen(self.regels, rijen, hoofd=False)
        for regels in (self.regels, self._hoofd or []):
            for rg in regels:
                if len(rg.tekens) < kolommen:
                    extra = kolommen - len(rg.tekens)
                    rg.tekens.extend([" "] * extra)
                    rg.stijlen.extend([GEWOON] * extra)
        self.rijen = rijen
        self.boven, self.onder = 0, rijen - 1
        self.x = min(self.x, kolommen - 1)
        self.y = max(0, min(self.y, rijen - 1))
        self._wrap_wacht = False
        if self._bewaard is not None:
            bx, by, *rest = self._bewaard
            self._bewaard = (min(bx, kolommen - 1), min(by, rijen - 1), *rest)

    def _pas_rijen(self, regels: list[Regel], rijen: int, hoofd: bool) -> None:
        nu = len(regels)
        cursor_op_dit = hoofd != self.alt
        if rijen < nu:
            # Eerst lege regels onderaan weg (onder de cursor); dan pas bovenaan in de geschiedenis.
            while len(regels) > rijen and (not cursor_op_dit or len(regels) - 1 > self.y) and \
                    not regels[-1].tekst().strip():
                regels.pop()
            while len(regels) > rijen:
                weg = regels.pop(0)
                if hoofd and self.geschiedenis.maxlen:
                    if len(self.geschiedenis) == self.geschiedenis.maxlen:
                        self.eerste += 1
                    self.geschiedenis.append(weg)
                if cursor_op_dit:
                    self.y -= 1
        elif rijen > nu:
            extra = rijen - nu
            while extra and hoofd and self.geschiedenis:
                regels.insert(0, self.geschiedenis.pop())
                if cursor_op_dit:
                    self.y += 1
                extra -= 1
            for _ in range(extra):
                regels.append(self._nieuwe_regel())

    # ------------------------------------------------------------------------------------------- lezen voor het venster
    def stukken(self, rg: Regel) -> list[tuple[int, str, Stijl, int]]:
        """De regel in stukken om te tekenen: (kolom, tekst, stijl, vakjes). Gewone letters met dezelfde stijl
        komen samen in één stuk; een bijzonder teken (breed, een lijntje, een emoji) staat apart."""
        uit: list[tuple[int, str, Stijl, int]] = []
        k = min(self.kolommen, len(rg.tekens))
        tekens, stijlen = rg.tekens, rg.stijlen
        x = 0
        while x < k:
            c, s = tekens[x], stijlen[x]
            if c == "":
                x += 1
                continue
            if len(c) == 1 and " " <= c <= "~":
                b = x + 1
                while b < k and stijlen[b] is s and len(tekens[b]) == 1 and " " <= tekens[b] <= "~":
                    b += 1
                uit.append((x, "".join(tekens[x:b]), s, b - x))
                x = b
            else:
                w = 2 if x + 1 < k and tekens[x + 1] == "" else 1
                uit.append((x, c, s, w))
                x += w
        return uit

    def tekst_tussen(self, begin: tuple[int, int], eind: tuple[int, int], blok: bool = False) -> str:
        """De tekst van (regel-id, kolom) tot (regel-id, kolom), zoals je hem kopieert: lege ruimte achteraan een
        regel weg, en een regel die vanzelf doorliep wordt weer één regel. blok: een rechthoek (Alt+slepen)."""
        (r1, k1), (r2, k2) = sorted((begin, eind))
        if blok:
            k1, k2 = sorted((begin[1], eind[1]))
        delen: list[str] = []
        for rid in range(r1, r2 + 1):
            rg = self.regel_op(rid)
            if rg is None:
                continue
            doorlopend = rg.door and rid != r2 and not blok
            van = k1 if (rid == r1 or blok) else 0
            tot = k2 if (rid == r2 or blok) else rg.door if doorlopend else len(rg.tekens)
            stuk = "".join(rg.tekens[van:min(tot, self.kolommen)])
            delen.append(stuk if doorlopend else stuk.rstrip(" "))
            if not doorlopend and rid != r2:
                delen.append("\n")
        return "".join(delen)

    def alles(self) -> str:
        """Alle tekst (geschiedenis en scherm), om op te slaan of te kopiëren."""
        laatste = self.scherm_id() + self.rijen - 1
        while laatste > self.eerste_id() and not (self.regel_op(laatste) or Regel(0)).tekst().strip():
            laatste -= 1
        return self.tekst_tussen((self.eerste_id(), 0), (laatste, self.kolommen))

    def woord_om(self, rid: int, kol: int) -> tuple[int, int]:
        """Het woord (of pad, of adres) rond een kolom, voor een dubbelklik: (begin, eind)."""
        rg = self.regel_op(rid)
        if rg is None:
            return kol, kol + 1
        tekens = rg.tekens[:self.kolommen]
        if not (0 <= kol < len(tekens)):
            return kol, kol + 1
        if tekens[kol] == "" and kol > 0:
            kol -= 1

        def hoort(c: str) -> bool:
            return c == "" or c.isalnum() or c in WOORDTEKENS
        if not hoort(tekens[kol]):
            return kol, kol + 1
        b = kol
        while b > 0 and hoort(tekens[b - 1]):
            b -= 1
        e = kol
        while e < len(tekens) and hoort(tekens[e]):
            e += 1
        while e > b + 1 and tekens[e - 1] in ".,:;":     # 'zie /etc/hosts.' : de punt hoort er niet bij
            e -= 1
        return b, e

    def _long_line(self, rid: int, most: int = 0) -> tuple[str, list[int], list[int]]:
        """The text from row rid on, with the rows on which it runs on (at most about so many cells): the text, the cell of
        every character (they count on from row to row; the last number is the end), and the first cell of every row."""
        text: list[str] = []
        cells: list[int] = []
        rows: list[int] = []
        end = 0
        while (rg := self.regel_op(rid)) is not None:
            rows.append(end)
            used = rg.door or len(rg.tekens)          # (also what a smaller window does not show)
            for x, c in enumerate(rg.tekens[:used], end):
                if c:
                    text.append(c)
                    cells.extend([x] * len(c))       # (an accent is in the cell of its letter)
            end += used
            rid += 1
            if not rg.door or 0 < most <= end:
                break
        return "".join(text), [*cells, end], rows

    @staticmethod
    def _place(rid: int, cells: list[int], rows: list[int], b: int, e: int) -> tuple[int, int, int]:
        """Characters b to e of a _long_line from row rid: (row, first cell, end), see pieces."""
        row = bisect.bisect_right(rows, cells[b]) - 1
        return rid + row, cells[b] - rows[row], cells[bisect.bisect_right(cells, cells[e - 1])] - rows[row]

    def pieces(self, rid: int, b: int, e: int) -> list[tuple[int, int, int]]:
        """Where something is on the screen that starts on row rid: (row, first cell, end) for each row. The end counts on
        from row to row, so for something that fits on one row it is one piece: the same three numbers."""
        found = []
        while e > 0 and (rg := self.regel_op(rid)) is not None:
            used = rg.door or e
            found.append((rid, b, min(e, used)))
            rid, b, e = rid + 1, 0, e - used
        return found

    def link_op(self, rid: int, kol: int) -> tuple[int, int, int, str] | None:
        """The web address in this cell: (row, first cell, end, address), see pieces. Also when it is longer than the window
        is wide; one of more than 8,000 characters is not an address."""
        first, most = rid, 8000
        while first > self.eerste_id() and (above := self.regel_op(first - 1)) is not None and above.door:
            first -= 1
            most += above.door
            if most > 16000:
                break
        text, cells, rows = self._long_line(first, most)
        if rid - first >= len(rows):
            return None
        here = rows[rid - first] + kol
        for b, e, address in links_in(text):
            whole = e - b <= 8000 and (cells[-1] < most or e < len(text))
            if whole and cells[b] <= here <= cells[e - 1]:
                return *self._place(first, cells, rows, b, e), address
        return None

    def zoek(self, term: str, hoofdletters: bool = False) -> list[tuple[int, int, int]]:
        """Alle plekken waar term staat: (regel-id, beginkolom, eindkolom), see pieces."""
        if not term:
            return []
        uit = []
        zoek_term = term if hoofdletters else term.lower()
        rid = self.eerste_id()
        while rid < self.scherm_id() + self.rijen:
            tekst, cells, rows = self._long_line(rid)
            if not hoofdletters:
                tekst = tekst.lower()
            begin = tekst.find(zoek_term)
            while 0 <= begin < len(cells) - 1:
                found = self._place(rid, cells, rows, begin, min(begin + len(zoek_term), len(cells) - 1))
                if any(b < self.kolommen for _r, b, _e in self.pieces(*found)):        # (you can see some of it)
                    uit.append(found)
                begin = tekst.find(zoek_term, begin + max(1, len(zoek_term)))
            rid += max(1, len(rows))
        return uit


WOORDTEKENS = set("-./_~:@%+#=?&")
_LINK = re.compile(r"(?:https?|ftp|file)://[^\s<>\"'`]+|www\.[a-zA-Z0-9-]+\.[^\s<>\"'`]+")


def links_in(tekst: str) -> list[tuple[int, int, str]]:
    """Adressen in een regel tekst: (begin, eind, adres). Een punt of haakje aan het eind hoort er meestal niet bij."""
    uit = []
    for m in _LINK.finditer(tekst):
        b, e = m.start(), m.end()
        while e > b and tekst[e - 1] in ".,;:!?'\")]}>":
            c = tekst[e - 1]
            if c == ")" and tekst[b:e].count("(") >= tekst[b:e].count(")"):
                break
            e -= 1
        adres = tekst[b:e]
        if adres.startswith("www."):
            adres = "https://" + adres
        uit.append((b, e, adres))
    return uit


# ========================================================================================== lijntjes en blokjes
# Lijntjes (┌─┐) en blokjes (█▀▄) tekent het venster zelf, precies op de rand van het vakje: met een letter uit een
# lettertype zitten er gaatjes tussen (htop, mc, tmux en kaders zien er dan rommelig uit).

@functools.lru_cache(maxsize=1024)
def kader_lijnen(c: str) -> tuple[int, int, int, int, bool] | None:
    """Een lijntje uit 'Box Drawing' als (boven, rechts, onder, links, rond): 0 niets, 1 dun, 2 dik, 3 dubbel.
    Gelezen uit de naam van het teken ('BOX DRAWINGS LIGHT DOWN AND RIGHT' = ┌). None: geen lijntje dat we tekenen."""
    if not ("─" <= c <= "╿"):
        return None
    naam = unicodedata.name(c, "")
    if not naam.startswith("BOX DRAWINGS ") or "DIAGONAL" in naam:
        return None
    naam = naam[len("BOX DRAWINGS "):]
    for streep in ("DOUBLE DASH ", "TRIPLE DASH ", "QUADRUPLE DASH "):
        naam = naam.replace(streep, "")
    rond = "ARC " in naam
    naam = naam.replace("ARC ", "")
    gewicht = {"LIGHT": 1, "SINGLE": 1, "HEAVY": 2, "DOUBLE": 3}
    kanten = {"UP": (0,), "RIGHT": (1,), "DOWN": (2,), "LEFT": (3,), "VERTICAL": (0, 2), "HORIZONTAL": (1, 3)}
    uit = [0, 0, 0, 0]
    wacht: list[int] = []
    voor = 0
    for woord in naam.split():
        if woord == "AND":
            continue
        if woord in gewicht:
            if wacht:
                for k in wacht:
                    uit[k] = gewicht[woord]
                wacht = []
                voor = 0
            else:
                voor = gewicht[woord]
        elif woord in kanten:
            if voor:
                for k in kanten[woord]:
                    uit[k] = voor
            else:
                wacht.extend(kanten[woord])
        else:
            return None
    if wacht or not any(uit):
        return None
    return uit[0], uit[1], uit[2], uit[3], rond


@functools.lru_cache(maxsize=256)
def blok_vlakken(c: str) -> tuple[tuple[float, float, float, float, float], ...] | None:
    """Een blokje (█ ▀ ▄ ▌ ▐ ░ ▒ ▓ ▁-▇ ▏-▉ en de kwartjes) als vlakken: (x0, y0, x1, y1, dekking), in delen van
    het vakje."""
    o = ord(c)
    if o == 0x2580:
        return ((0, 0, 1, .5, 1),)
    if 0x2581 <= o <= 0x2588:                   # ▁ tot █: van onderen, achtsten
        h = (o - 0x2580) / 8
        return ((0, 1 - h, 1, 1, 1),)
    if 0x2589 <= o <= 0x258F:                   # ▉ tot ▏: van links, achtsten
        w = (0x2590 - o) / 8
        return ((0, 0, w, 1, 1),)
    if o == 0x2590:
        return ((.5, 0, 1, 1, 1),)
    if 0x2591 <= o <= 0x2593:                   # ░ ▒ ▓
        return ((0, 0, 1, 1, (o - 0x2590) * .25),)
    if o == 0x2594:
        return ((0, 0, 1, 1 / 8, 1),)
    if o == 0x2595:
        return ((7 / 8, 0, 1, 1, 1),)
    kwart = {0x2596: "3", 0x2597: "4", 0x2598: "1", 0x2599: "134", 0x259A: "14", 0x259B: "123", 0x259C: "124",
             0x259D: "2", 0x259E: "23", 0x259F: "234"}
    if o in kwart:
        plek = {"1": (0, 0, .5, .5, 1), "2": (.5, 0, 1, .5, 1), "3": (0, .5, .5, 1, 1), "4": (.5, .5, 1, 1, 1)}
        return tuple(plek[k] for k in kwart[o])
    return None


# ===================================================================================================== toetsen

_TILDE = {"Insert": 2, "Delete": 3, "PageUp": 5, "PageDown": 6, "F5": 15, "F6": 17, "F7": 18, "F8": 19, "F9": 20,
          "F10": 21, "F11": 23, "F12": 24}
_LETTER = {"Up": "A", "Down": "B", "Right": "C", "Left": "D", "Home": "H", "End": "F",
           "F1": "P", "F2": "Q", "F3": "R", "F4": "S"}


def toets(naam: str = "", tekst: str = "", shift: bool = False, alt: bool = False, ctrl: bool = False,
          app_cursor: bool = False) -> bytes:
    """De bytes voor een toets, zoals xterm ze stuurt. naam: 'Up', 'F5', 'Enter', 'Backspace', 'Tab', 'Escape'...
    (of leeg); tekst: wat de toets typt. Met Shift/Alt/Ctrl krijgen pijltjes en F-toetsen een getal (ESC [1;5A)."""
    mod = 1 + shift + 2 * alt + 4 * ctrl
    if naam in _LETTER:
        letter = _LETTER[naam]
        if mod > 1:
            return f"\x1b[1;{mod}{letter}".encode()
        if naam.startswith("F") or app_cursor:
            return f"\x1bO{letter}".encode()
        return f"\x1b[{letter}".encode()
    if naam in _TILDE:
        n = _TILDE[naam]
        return (f"\x1b[{n};{mod}~" if mod > 1 else f"\x1b[{n}~").encode()
    voor = b"\x1b" if alt else b""
    if naam == "Enter":
        return voor + b"\r"
    if naam == "Backspace":
        return voor + (b"\x08" if ctrl else b"\x7f")
    if naam == "Tab":
        return b"\x1b[Z" if shift else voor + b"\t"
    if naam == "Escape":
        return b"\x1b"
    if not tekst:
        return b""
    if ctrl and len(tekst) == 1:
        c = tekst
        if "a" <= c.lower() <= "z":
            return voor + bytes([ord(c.lower()) - 96])
        stuur = {"@": 0, " ": 0, "2": 0, "[": 27, "3": 27, "\\": 28, "4": 28, "]": 29, "5": 29, "^": 30, "6": 30,
                 "_": 31, "7": 31, "/": 31, "-": 31, "8": 127, "?": 127}
        if c in stuur:
            return voor + bytes([stuur[c]])
    return voor + tekst.encode("utf-8", "replace")


# Every control character (C0, DEL and C1) but tab, LF and CR.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def plak(tekst: str, haakjes: bool) -> bytes:
    """Tekst om te plakken: regeleinden worden Enter (\\r). Met haakjes (het programma vroeg erom, bash doet dat)
    komt het tussen ESC [200~ en ESC [201~: dan voert bash niets uit tot jij op Enter drukt. Een ESC [201~ in de
    tekst zelf gaat eruit, anders kon geplakte tekst daar 'uitbreken'.
    Control characters go out as well, with ESC among them: what is left of a mark that was hidden in another mark is
    plain text then, and a Ctrl+C in the text does not press Ctrl+C (B433)."""
    if haakjes:
        return b"\x1b[200~" + _enters(tekst).encode("utf-8", "replace") + b"\x1b[201~"
    return _without_last_enter(_enters(tekst)).encode("utf-8", "replace")


def _enters(text: str) -> str:
    """The text without control characters, with \\r (Enter) at the end of its lines."""
    text = text.replace("\x1b[201~", "").replace("\x1b[200~", "")
    return _CONTROL.sub("", text).replace("\r\n", "\r").replace("\n", "\r")


def _without_last_enter(text: str) -> str:
    """The text without the line ends at its end (and the spaces before them): most copied commands have one, and a shell
    without paste marks would run the command at once (B433). It waits for Enter now, like in bash."""
    body = text.rstrip(" \t\r")
    end = text[len(body):]
    return body + end[end.rfind("\r") + 1:]


def pasted_lines(text: str) -> int:
    """How many lines a shell without paste marks gets when you paste this text. A CR alone ends a line too."""
    return _without_last_enter(_enters(text)).count("\r") + 1


def plakken_is_riskant(tekst: str, haakjes: bool) -> bool:
    """Meer dan één regel plakken zonder haakjes: elke regel wordt meteen uitgevoerd. Dan vragen we het eerst."""
    return not haakjes and pasted_lines(tekst) > 1


def muis(knop: int, x: int, y: int, soort: str, sgr: bool, shift: bool = False, alt: bool = False,
         ctrl: bool = False) -> bytes:
    """Een muisklik voor het programma (htop, mc, vim met muis). knop: 0 links, 1 midden, 2 rechts, 64/65 wiel;
    soort: 'druk', 'los' of 'beweeg'; x en y tellen vanaf 0."""
    b = knop + 4 * shift + 8 * alt + 16 * ctrl
    if soort == "beweeg":
        b += 32
    if sgr:
        return f"\x1b[<{b};{x + 1};{y + 1}{'m' if soort == 'los' else 'M'}".encode()
    if soort == "los":
        b = 3 + 4 * shift + 8 * alt + 16 * ctrl
    if x > 222 or y > 222:
        return b""
    return b"\x1b[M" + bytes([32 + b, 33 + x, 33 + y])


# ===================================================================================================== het proces

def standaard_shell() -> str:
    for kandidaat in (os.environ.get("SHELL", ""), _shell_van_gebruiker(), "/bin/bash", "/bin/sh"):
        if kandidaat and os.path.isabs(kandidaat) and os.access(kandidaat, os.X_OK):
            return kandidaat
    return "/bin/sh"


def _shell_van_gebruiker() -> str:
    try:
        return pwd.getpwuid(os.getuid()).pw_shell
    except (KeyError, OSError):
        return ""


def omgeving(basis: dict[str, str] | None = None) -> dict[str, str]:
    """De omgeving voor de shell: xterm-256color met ware kleuren, zonder sporen van een andere terminal."""
    env = dict(os.environ if basis is None else basis)
    for naam in list(env):
        if naam in ("LINES", "COLUMNS", "VTE_VERSION", "TERM_PROGRAM", "TERM_PROGRAM_VERSION") or \
                naam.startswith("KONSOLE_"):
            del env[naam]
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    env["TERM_PROGRAM"] = "BugOS-Terminal"
    return env


def lees_args(args: list[str]) -> dict:
    """De opdrachtregel: bugos-terminal [--map MAP] [--hold] [-e OPDRACHT ...]. Ook de namen die KDE en andere
    programma's gebruiken (--workdir, --working-directory, --noclose, -x, --)."""
    uit: dict = {"map": None, "hold": False, "opdracht": None}
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-e", "-x", "--"):
            rest = args[i + 1:]
            if len(rest) == 1 and " " in rest[0] and not shutil.which(rest[0]):
                rest = [standaard_shell(), "-c", rest[0]]      # -e "ls -l": één regel tekst, dus via de shell
            uit["opdracht"] = rest or None
            break
        if a in ("--map", "--workdir", "--working-directory", "-w") and i + 1 < len(args):
            uit["map"] = args[i + 1]
            i += 2
            continue
        if a.startswith(("--workdir=", "--working-directory=", "--map=")):
            uit["map"] = a.split("=", 1)[1]
        elif a in ("--hold", "--noclose", "-H"):
            uit["hold"] = True
        elif not a.startswith("-") and os.path.isdir(a) and uit["map"] is None:
            uit["map"] = a
        i += 1
    return uit


def _eigen_terminal() -> None:
    """In the new process (after fork, before exec): the pty becomes the terminal of this session (without it bash says
    'no job control' and Ctrl+C does nothing), and the signals are the normal ones again: a program that a script
    started with '&' ignores Ctrl+C, and what it starts gets that along (B233)."""
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    for s in signal.valid_signals() - {signal.SIGKILL, signal.SIGSTOP}:
        if signal.getsignal(s) is signal.SIG_IGN:
            signal.signal(s, signal.SIG_DFL)


_SHELLS = {"bash", "sh", "dash", "zsh", "fish", "ksh", "mksh", "tcsh", "csh", "nu", "xonsh", "elvish", "pwsh"}


def _waits_for_you(command: list[str]) -> bool:
    """Is this a shell in which you type commands (zsh -l), and not one that runs a script (bash install.sh, sh -c ...)?"""
    if os.path.basename(command[0]) not in _SHELLS:
        return False
    rest = iter(command[1:])
    for a in rest:
        if a in ("--rcfile", "--init-file", "-o", "-O", "+o", "+O"):
            next(rest, None)                   # (the next word belongs to this option)
        elif not a.startswith(("-", "+")):
            return False
    return True


class Sessie:
    """Een programma (meestal de shell) in een pseudo-terminal. lees() geeft wat het programma schreef (b"" als er
    nu niets is, None als het programma klaar is), schrijf() stuurt toetsen."""

    def __init__(self, opdracht: list[str] | None = None, map_: str | None = None, env: dict | None = None,
                 kolommen: int = 80, rijen: int = 24):
        self.opdracht = opdracht or [standaard_shell()]
        map_ = map_ if map_ and os.path.isdir(map_) else os.path.expanduser("~")
        meester, slaaf = os.openpty()
        try:
            attr = termios.tcgetattr(slaaf)
            attr[0] |= termios.IUTF8          # Backspace haalt een hele é of 中 weg, niet een halve
            termios.tcsetattr(slaaf, termios.TCSANOW, attr)
        except (termios.error, AttributeError):
            pass
        self.fd = meester
        self._uit = bytearray()
        self.maat(kolommen, rijen)
        try:
            self.proces = subprocess.Popen(self.opdracht, stdin=slaaf, stdout=slaaf, stderr=slaaf, cwd=map_,
                                           env=omgeving(env), start_new_session=True,
                                           preexec_fn=_eigen_terminal, close_fds=True)
        except BaseException:
            os.close(meester)
            raise
        finally:
            os.close(slaaf)
        os.set_blocking(meester, False)
        self.pid = self.proces.pid
        try:
            self.ended_fd = os.pidfd_open(self.pid)      # (can be read when the program itself has ended)
        except OSError:
            self.ended_fd = -1

    def lees(self) -> bytes | None:
        if self.fd < 0:
            return None
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return b""
        except OSError:          # EIO: het programma is weg
            return None
        return data or None

    def schrijf(self, data: bytes) -> bool:
        """Stuur bytes naar het programma. True als er nog iets wacht (het programma leest even niet)."""
        if self.fd < 0:
            return False
        self._uit += data
        return self.spoel()

    def spoel(self) -> bool:
        while self._uit and self.fd >= 0:
            try:
                n = os.write(self.fd, self._uit[:65536])
            except BlockingIOError:
                return True
            except OSError:
                self._uit.clear()
                return False
            del self._uit[:n]
        return False

    def maat(self, kolommen: int, rijen: int, breed_px: int = 0, hoog_px: int = 0) -> None:
        if self.fd < 0:
            return
        try:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rijen, kolommen, breed_px, hoog_px))
        except OSError:
            pass

    def klaar(self) -> int | None:
        """De afsluitcode als het programma klaar is, anders None."""
        return self.proces.poll()

    def _front(self) -> int:
        """The number of the program in front, or 0 when the shell waits for you. A program that the Terminal was started
        with counts too: closing the window would stop an installer half-way (B450)."""
        if self.fd < 0 or self.klaar() is not None:
            return 0
        try:
            groep = os.tcgetpgrp(self.fd)
        except OSError:
            return 0
        return 0 if groep == self.pid and _waits_for_you(self.opdracht) else max(groep, 0)

    def voorgrond(self) -> str | None:
        """Het programma dat nu vooraan draait (htop, vim, sudo...), of None als de shell zelf wacht op jou."""
        try:
            with open(f"/proc/{self._front()}/comm", encoding="utf-8", errors="replace") as f:
                return f.read().strip() or None
        except OSError:                        # (there is no program 0)
            return None

    def voorgrond_opdracht(self) -> list[str]:
        """The whole command line of the program in front (for ssh: which computer), or [] if none."""
        try:
            with open(f"/proc/{self._front()}/cmdline", "rb") as f:
                return [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
        except OSError:
            return []

    def map(self) -> str | None:
        """De map waar de shell nu staat (voor een nieuw tabblad op dezelfde plek)."""
        try:
            return os.readlink(f"/proc/{self.pid}/cwd")
        except OSError:
            return None

    def stop(self) -> None:
        if self.fd >= 0:
            if self.klaar() is None:
                for sig in (signal.SIGHUP, signal.SIGCONT):
                    try:
                        os.killpg(self.pid, sig)
                    except OSError:
                        pass
            for fd in (self.fd, self.ended_fd):
                if fd >= 0:
                    with contextlib.suppress(OSError):
                        os.close(fd)
            self.fd = self.ended_fd = -1


SSH_MET_WAARDE = set("BbcDEeFIiJLlmOoPpQRSWw")   # ssh options that take a value (ssh -p 22 host)


def ssh_computer(opdracht: list[str]) -> str | None:
    """The computer an ssh command goes to: 'ssh -p 2222 bug@laptop.local' -> 'laptop.local'."""
    if not opdracht or os.path.basename(opdracht[0]) not in ("ssh", "mosh"):
        return None
    i = 1
    while i < len(opdracht):
        a = opdracht[i]
        if a == "--":
            i += 1
            break
        if a.startswith("-") and len(a) > 1:
            if a[-1] in SSH_MET_WAARDE and len(a) == 2:
                i += 1          # the value is the next word
            i += 1
            continue
        break
    if i >= len(opdracht):
        return None
    doel = opdracht[i]
    if doel.startswith("ssh://"):
        doel = doel[6:].split("/", 1)[0].rsplit(":", 1)[0]
    return doel.rsplit("@", 1)[-1] or None


def tab_naam(map_: str | None, thuis: str, programma: str | None, namen: dict[str, str] | None = None,
             computer: str | None = None) -> str:
    """De naam op een tabblad: de computer (over ssh), het programma dat draait (htop), anders de map (Thuis,
    Downloads, ~/Projecten). Inside your home folder up to two folders deep with '~/' in front, as in the step 3
    design; deeper only the last folder, so a tab stays short."""
    if computer:
        return computer
    if programma:
        return programma
    if not map_:
        return "Terminal"
    if namen and map_ in namen:
        return namen[map_]
    if map_ == thuis:
        return "~"
    if map_.startswith(thuis.rstrip("/") + "/"):
        deel = map_[len(thuis.rstrip("/")) + 1:].rstrip("/")
        if deel.count("/") <= 1:
            return f"~/{deel}"
    return os.path.basename(map_.rstrip("/")) or "/"


def _quoted(path: str) -> str:
    """One name for the shell. A name with a control character is written as $'a\\x03b': the shell sees a Ctrl+C or a line
    end in it as a key you press, also between quotes (B449)."""
    if not re.search(r"[\x00-\x1f\x7f-\x9f]", path):
        return shlex.quote(path)
    return "$'" + re.sub(r"[\x00-\x1f\x7f-\x9f'\\]", lambda m: "".join(f"\\x{b:02x}" for b in m[0].encode()), path) + "'"


def citeer_paden(paden: list[str]) -> str:
    """Gesleepte bestanden als tekst voor de shell: met aanhalingstekens waar nodig, en een spatie erachter."""
    return " ".join(_quoted(p) for p in paden) + " "


__all__ = ["Scherm", "Sessie", "Stijl", "Regel", "GEWOON", "PALETTEN", "WARE_KLEUR", "kleur256", "kleur_hex",
           "breedte", "toets", "plak", "pasted_lines", "plakken_is_riskant", "muis", "links_in", "kader_lijnen",
           "blok_vlakken", "standaard_shell", "omgeving", "lees_args", "tab_naam", "ssh_computer", "citeer_paden"]
