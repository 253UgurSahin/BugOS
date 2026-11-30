#!/usr/bin/env python3
"""Test van 'Toon in map': BugOS Bestanden als bestandsbeheerder op D-Bus (org.freedesktop.FileManager1).

Firefox, Chrome, VS Code en de KDE-apps vragen 'Toon in map' aan org.freedesktop.FileManager1; Flatpak-apps doen het
via het portaal (OpenURI.OpenDirectory), dat dezelfde vraag doorstuurt. Vroeger was dat Dolphin (KDE), nu BugOS
Bestanden (bugos_files_dbus.py, bugos-files --dbus). Deze test kijkt naar:
  1. de bestanden in de repo: het D-Bus-bestand is geldig en start bugos-files --dbus; de bouw haalt Dolphin's
     D-Bus-bestand en plasma-dolphin.service weg; mappen openen in Bestanden, Dolphin staat er niet meer bij
     (kde-mimeapps.list en mimeapps.list);
  2. het lezen van uri's en het maken van taken: rare uri's, te veel mappen, Eigenschappen van één ding;
  3. de echte dienst op een eigen, tijdelijke D-Bus (dbus-run-session): D-Bus start hem en hij kent de drie vragen,
     ShowItems kiest het bestand, een tweede vraag hergebruikt het venster (ook als hij komt terwijl het venster
     nog opstart), ShowFolders opent de map, Eigenschappen opent het BugOS-venster, het startbewijs gaat mee, rare
     vragen openen niets en laten de dienst heel, een venster met een open vraag wordt niet overgenomen, een
     afgeschoten venster hindert niet, en de dienst stopt vanzelf (niet zolang een ander, zoals Dolphin, op de naam
     wacht; wel als de sessie weg is). Daarna start D-Bus hem gewoon opnieuw.
Alles in tijdelijke mappen en op een eigen D-Bus; je echte bestanden en je echte sessie worden niet aangeraakt.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_filemanager1.py   (dbus-run-session en busctl moeten er zijn)
"""

from __future__ import annotations

import configparser
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "system_files"
PYTHON = SYSTEM / "usr" / "lib" / "bugos" / "python"
PROGRAMMA = SYSTEM / "usr" / "bin" / "bugos-files"
DIENSTBESTAND = SYSTEM / "usr" / "share" / "dbus-1" / "services" / "org.bugos.files.FileManager1.service"
DIENST = "org.freedesktop.FileManager1"
OBJECT = "/org/freedesktop/FileManager1"
sys.path.insert(0, str(PYTHON))

fouten = 0


def klopt(voorwaarde: object, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def leeft(pid: int) -> bool:
    """Draait dit proces nog? Een zombie (gestopt, nog niet opgeruimd) telt als gestopt."""
    try:
        velden = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return False
    return velden[0] != "Z"


def kleine_png() -> bytes:
    """Een echte PNG van 1 bij 1 (rood), zonder Qt: Bestanden maakt er een voorbeeldje van."""
    import struct
    import zlib

    def stuk(soort: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + soort + data + struct.pack(">I", zlib.crc32(soort + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + stuk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + stuk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + stuk(b"IEND", b""))


def wacht(voorwaarde, seconden: float = 25.0, stap: float = 0.1) -> bool:
    """Wacht tot de voorwaarde klopt (een venster start in de test in 1 tot 3 seconden), hoogstens zo lang."""
    eind = time.monotonic() + seconden
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        time.sleep(stap)
    return bool(voorwaarde())


# ==================================================== 1. de bestanden zelf ===

def bestanden() -> None:
    # Het D-Bus-bestand: D-Bus leest het als ini (met #-uitleg), sleutels hoofdlettergevoelig.
    ini = configparser.ConfigParser(interpolation=None)
    ini.optionxform = str
    ini.read_string(DIENSTBESTAND.read_text(encoding="utf-8"))
    sectie = ini["D-BUS Service"] if ini.has_section("D-BUS Service") else {}
    klopt(sectie.get("Name") == DIENST, f"D-Bus-bestand: {DIENSTBESTAND.name} biedt {DIENST} aan")
    klopt(shlex.split(sectie.get("Exec", "")) == ["/usr/bin/bugos-files", "--dbus"],
          "D-Bus-bestand: start /usr/bin/bugos-files --dbus")
    klopt(PROGRAMMA.is_file() and os.access(PROGRAMMA, os.X_OK), "bugos-files bestaat en is uitvoerbaar (git: +x)")
    # Een SystemdService zonder bijbehorende dienst laat dbus-broker het starten weigeren.
    systemd = sectie.get("SystemdService")
    klopt(not systemd or (SYSTEM / "usr" / "lib" / "systemd" / "user" / systemd).is_file(),
          "D-Bus-bestand: geen SystemdService, of de dienst bestaat ook")
    klopt(DIENSTBESTAND.name != "org.kde.dolphin.FileManager1.service", "D-Bus-bestand: een eigen naam (niet die van Dolphin)")
    andere = [p.name for p in DIENSTBESTAND.parent.glob("*.service") if p != DIENSTBESTAND
              and re.search(rf"^Name={re.escape(DIENST)}$", p.read_text(encoding="utf-8"), re.M)]
    klopt(not andere, f"D-Bus-bestand: geen tweede aanbieder van {DIENST} in de repo {andere or ''}")

    # De bouw haalt Dolphin's aanbod weg (een echte opdracht, geen uitleg).
    bouw = (ROOT / "build_files" / "build.sh").read_text(encoding="utf-8")
    regels = [r for r in bouw.splitlines() if r.strip().startswith("rm ")]
    for weg in ("/usr/share/dbus-1/services/org.kde.dolphin.FileManager1.service",
                "/usr/lib/systemd/user/plasma-dolphin.service"):
        klopt(any(weg in r for r in regels), f"build.sh: haalt {weg.rsplit('/', 1)[1]} weg (Dolphin is geen FileManager1 meer)")

    # Mappen: Bestanden is de standaard (kde-mimeapps.list); Dolphin niet bij de extra keuzes en wel bij de
    # weggehaalde (mimeapps.list). Die twee groepen moeten in mimeapps.list: gio leest ze niet in kde-mimeapps.list.
    def lees(naam: str) -> configparser.ConfigParser:
        ini = configparser.ConfigParser(interpolation=None, strict=False)
        ini.optionxform = str
        ini.read_string((SYSTEM / "etc" / "xdg" / naam).read_text(encoding="utf-8"))
        return ini

    kde, alle = lees("kde-mimeapps.list"), lees("mimeapps.list")

    def lijst(ini: configparser.ConfigParser, groep: str) -> list[str]:
        return [x for x in ini.get(groep, "inode/directory", fallback="").split(";") if x]

    klopt(lijst(kde, "Default Applications") == ["bugos-files.desktop"], "kde-mimeapps.list: mappen openen in Bestanden")
    klopt(not kde.has_section("Added Associations") and not kde.has_section("Removed Associations"),
          "kde-mimeapps.list: alleen standaard-apps (gio negeert extra keuzes daar, met een waarschuwing)")
    klopt(lijst(alle, "Added Associations") == ["bugos-files.desktop"],
          "mimeapps.list: Dolphin staat niet meer bij de keuzes voor mappen (Added Associations)")
    klopt("org.kde.dolphin.desktop" in lijst(alle, "Removed Associations"),
          "mimeapps.list: Dolphin is weggehaald als keuze voor mappen (Removed Associations)")
    klopt(not alle.has_section("Default Applications"),
          "mimeapps.list: geen eigen standaard-apps (die staan op één plek: kde-mimeapps.list)")


# =========================================== 2. uri's lezen en taken maken ===

def onderdelen(tmp: Path) -> None:
    import bugos_files_dbus as fm

    lp = fm.lokaal_pad
    klopt(lp("file:///tmp/a%20b.txt") == "/tmp/a b.txt", "uri: %20 wordt een spatie")
    klopt(lp("file:/tmp/x") == "/tmp/x" and lp("file://localhost/tmp/x") == "/tmp/x", "uri: file:/pad en file://localhost/pad")
    klopt(lp("/tmp//x/../y") == "/tmp/y" and lp("file:////tmp/z") == "/tmp/z", "uri: een kaal pad mag; .. en dubbele / netjes")
    klopt(lp("file:///tmp/caf%C3%A9.txt") == "/tmp/café.txt", "uri: accenten (UTF-8)")
    klopt(lp("file:///tmp/%FF") == os.fsdecode(b"/tmp/\xff"), "uri: een naam die geen UTF-8 is (oude USB-stick) blijft heel")
    for raar in ("http://example.org/a", "smb://server/share/a", "file://andere-pc/etc/passwd", "relatief/pad",
                 "file:relatief", "file:///a%00b", "", "data:text/plain,hoi", "trash:/x", None, 123, ["file:///tmp"]):
        klopt(lp(raar) is None, f"uri: {raar!r} is geen bestand op deze computer (genegeerd)")

    klopt(fm.schoon_token("kwin-1234_ABC.def:5") == "kwin-1234_ABC.def:5", "startbewijs: gewoon bewijs blijft")
    for raar in ("met spatie", "x" * 300, "a\nb", "", None, 5, "é"):
        klopt(fm.schoon_token(raar) == "", f"startbewijs: {str(raar)[:20]!r} wordt weggelaten")

    # Een kleine boom: twee mappen met bestanden, een lege map, een map waar je niet in mag.
    a, b = tmp / "a", tmp / "b map"
    a.mkdir()
    b.mkdir()
    for p in (a / "1.txt", a / "2.txt", b / "3.txt"):
        p.write_text("x")
    taken, over = fm.maak_taken("ShowItems", [(a / "1.txt").as_uri(), (a / "2.txt").as_uri(), (b / "3.txt").as_uri()])
    klopt([(x.map, x.kies) for x in taken] == [(str(a), [str(a / "1.txt"), str(a / "2.txt")]), (str(b), [str(b / "3.txt")])]
          and over == 0, "ShowItems: dingen uit dezelfde map samen in één venster, een andere map apart")
    taken, _ = fm.maak_taken("ShowItems", [a.as_uri()])
    klopt([(x.map, x.kies) for x in taken] == [(str(tmp), [str(a)])], "ShowItems op een map: de map erboven, met de map gekozen")
    taken, _ = fm.maak_taken("ShowFolders", [a.as_uri(), (b / "3.txt").as_uri()])
    klopt([(x.map, x.kies) for x in taken] == [(str(a), []), (str(b), [str(b / "3.txt")])],
          "ShowFolders: een map zelf; een bestand: zijn map, met het bestand gekozen")
    taken, _ = fm.maak_taken("ShowItemProperties", [(a / "1.txt").as_uri(), (a / "2.txt").as_uri(), (b / "3.txt").as_uri()])
    klopt(len(taken) == 1 and taken[0].kies == [str(a / "1.txt")] and taken[0].eigenschappen,
          "ShowItemProperties: alleen het eerste ding, met Eigenschappen")
    taken, over = fm.maak_taken("ShowItems", [(a / "weg.txt").as_uri(), (tmp / "geen-map" / "x.txt").as_uri()])
    klopt([(x.map, x.kies) for x in taken] == [(str(a), [str(a / "weg.txt")])] and over == 1,
          "ShowItems: een verdwenen bestand in een bestaande map (het venster zegt het); een verdwenen map: niets")
    taken, _ = fm.maak_taken("ShowItems", ["file:///"])
    klopt([(x.map, x.kies) for x in taken] == [("/", [])], "ShowItems op / : de wortel zelf")
    veel = []
    for i in range(8):
        (tmp / f"m{i}").mkdir()
        veel.append((tmp / f"m{i}").as_uri())
    taken, over = fm.maak_taken("ShowFolders", veel)
    klopt(len(taken) == fm.MAX_MAPPEN and over == 8 - fm.MAX_MAPPEN, f"te veel mappen in één vraag: hoogstens {fm.MAX_MAPPEN} vensters")
    begin = time.monotonic()
    taken, over = fm.maak_taken("ShowItems", [f"file:///bestaat/niet/{i}" for i in range(100_000)])
    klopt(not taken and over == fm.MAX_URIS and time.monotonic() - begin < 5,
          f"100.000 rare uri's: niets, en snel (we bekijken er hoogstens {fm.MAX_URIS})")
    klopt(fm.maak_taken("ShowItems", None) == ([], 0) and fm.maak_taken("ShowItems", 5) == ([], 0),
          "geen lijst: niets (en geen fout)")
    if os.geteuid() != 0:   # root mag overal in kijken; dan valt dit niet te testen
        dicht = tmp / "dicht"
        dicht.mkdir(mode=0o000)
        taken, over = fm.maak_taken("ShowFolders", [dicht.as_uri()])
        klopt(not taken and over == 1, "ShowFolders: een map waar je niet in mag kijken, opent niet (ook niet de map erboven)")
        dicht.chmod(0o700)

    t1 = fm.Taak(str(a), [str(a / "1.txt"), str(a / "2.txt")])
    klopt(t1.opdracht() == ["--kies", str(a / "1.txt"), str(a / "2.txt")], "nieuw venster: bugos-files --kies <pad>...")
    klopt(fm.Taak(str(a), [str(a / "1.txt")], True).opdracht() == ["--eigenschappen", str(a / "1.txt")],
          "nieuw venster: bugos-files --eigenschappen <pad>")
    klopt(fm.Taak(str(a)).opdracht() == [str(a)], "nieuw venster: bugos-files <map>")
    klopt(fm.lees_opdracht(["--kies", str(a / "1.txt"), str(a / "2.txt")]) == (a, [str(a / "1.txt"), str(a / "2.txt")], False)
          and fm.lees_opdracht(["--eigenschappen", str(a / "1.txt")]) == (a, [str(a / "1.txt")], True),
          "bugos-files --kies / --eigenschappen: de map van het eerste pad")
    klopt(fm.lees_opdracht([str(a)]) is None and fm.lees_opdracht(["--kies"]) is None
          and fm.lees_opdracht(["--kies", "relatief.txt"]) is None
          and fm.lees_opdracht(["--kies", "/bestaat/niet/x.txt"]) is None,
          "bugos-files zonder (goede) --kies: gewoon starten zoals altijd")


# ============================================ 3. de echte dienst op D-Bus ===
# Dit deel draait binnen dbus-run-session (zie buiten()): een eigen D-Bus met alleen ons D-Bus-bestand, dat naar
# bugos-files uit de repo wijst. De vensters zijn echte bugos-files-programma's (offscreen); we vragen hun staat via
# hun eigen adres (bugos_files_dbus.vraag_venster), net zoals de dienst dat doet.

def binnen(tmp: Path) -> int:
    import bugos_files_dbus as fm

    thuis = tmp / "thuis"
    docs, muziek, videos = thuis / "Documenten", thuis / "Muziek", thuis / "Video's"
    runmap = Path(os.environ["XDG_RUNTIME_DIR"]) / fm.VENSTERS
    gezien: set[int] = set()

    def roep(methode: str, uris: list[str], token: str = "", soort: str = "ass") -> tuple[int, str]:
        opdracht = ["busctl", "--user", "call", "--", DIENST, OBJECT, DIENST, methode, soort]
        opdracht += [str(len(uris)), *uris, token] if soort == "ass" else list(uris)
        r = subprocess.run(opdracht, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def vensters() -> dict[int, str]:
        uit = {int(Path(a).name): a for a in fm.open_vensters(runmap)}
        gezien.update(uit)
        return uit

    def staat(pid: int) -> dict:
        return fm.vraag_venster(str(runmap / str(pid)), {"vraag": "staat"}, 3.0) or {}

    def eigenaar() -> int:
        """Het pid van wie nu de naam heeft (0: niemand)."""
        r = subprocess.run(["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                            "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", DIENST],
                           capture_output=True, text=True, timeout=30)
        m = re.match(r"u (\d+)", r.stdout.strip())
        return int(m.group(1)) if r.returncode == 0 and m else 0

    def nieuw_venster(voor: set[int]) -> int:
        """Het pid van het venster dat erbij kwam (0: geen)."""
        erbij = set(vensters()) - voor
        return min(erbij) if erbij else 0

    brief, foto, verborgen = docs / "brief.txt", docs / "foto 1.png", docs / ".verborgen.txt"

    # D-Bus start de dienst zelf, en hij kent de drie vragen (met de soorten uit de afspraak: as uris, s startup_id).
    r = subprocess.run(["busctl", "--user", "introspect", DIENST, OBJECT, DIENST], capture_output=True, text=True, timeout=60)
    for m in ("ShowFolders", "ShowItems", "ShowItemProperties"):
        klopt(re.search(rf"^\.{m}\s+method\s+ass\s", r.stdout, re.M),
              f"D-Bus start de dienst, en hij kent {m}(as uris, s startup_id) (busctl introspect)")
    dienst_pid = eigenaar()
    klopt(dienst_pid and leeft(dienst_pid), "de dienst draait en heeft de naam org.freedesktop.FileManager1")

    # ShowItems: een nieuw venster met de map, het bestand gekozen, en het startbewijs van de app.
    code, uit = roep("ShowItems", [brief.as_uri()], "proef-bewijs-1")
    klopt(code == 0, f"ShowItems: meteen antwoord, zonder fout {uit.strip()[:200] if code else ''}")
    klopt(wacht(lambda: len(vensters()) == 1), "ShowItems: er komt één venster")
    w1 = next(iter(vensters()), 0)
    klopt(wacht(lambda: staat(w1).get("gekozen") == [str(brief)]) and staat(w1).get("map") == str(docs),
          f"ShowItems: het venster laat Documenten zien, met brief.txt gekozen ({staat(w1)})")
    klopt(staat(w1).get("token") == "proef-bewijs-1", "startbewijs: het nieuwe venster startte met het bewijs van de app")

    # Een tweede vraag voor dezelfde map: hetzelfde venster, met het nieuwe bestand gekozen.
    roep("ShowItems", [foto.as_uri()], "proef-bewijs-2")
    klopt(wacht(lambda: staat(w1).get("gekozen") == [str(foto)], 15) and list(vensters()) == [w1],
          "ShowItems: een tweede vraag voor dezelfde map hergebruikt het venster (geen tweede venster)")
    klopt(staat(w1).get("token") == "proef-bewijs-2", "startbewijs: het open venster komt naar voren met het nieuwe bewijs")
    roep("ShowItems", [brief.as_uri(), foto.as_uri()])
    klopt(wacht(lambda: sorted(staat(w1).get("gekozen") or []) == sorted([str(brief), str(foto)]), 15),
          "ShowItems: twee bestanden in één vraag zijn allebei gekozen")
    roep("ShowItems", [verborgen.as_uri()])
    klopt(wacht(lambda: staat(w1).get("gekozen") == [str(verborgen)], 15),
          "ShowItems: ook een verborgen bestand (.verborgen.txt) wordt gekozen")
    roep("ShowItems", [(docs / "weg.txt").as_uri()])
    klopt(wacht(lambda: "weg.txt" in staat(w1).get("melding", ""), 15) and list(vensters()) == [w1],
          f"ShowItems: een bestand dat er niet meer staat: het venster zegt het ({staat(w1).get('melding', '')!r})")

    # ShowFolders: een andere map in een nieuw venster; nog eens dezelfde map: geen derde venster.
    voor = set(vensters())
    code, _ = roep("ShowFolders", [muziek.as_uri()])
    klopt(code == 0 and wacht(lambda: len(vensters()) == 2), "ShowFolders: een andere map opent een nieuw venster")
    w2 = nieuw_venster(voor)
    klopt(wacht(lambda: staat(w2).get("map") == str(muziek)) and staat(w2).get("gekozen") == [],
          "ShowFolders: het venster laat Muziek zien, zonder iets te kiezen")
    roep("ShowFolders", [muziek.as_uri()])
    time.sleep(2.5)
    klopt(set(vensters()) == {w1, w2}, "ShowFolders: nog eens dezelfde map: geen nieuw venster")

    # Twee vragen vlak na elkaar voor een nieuwe map: één venster (de tweede wacht op het venster dat nog opstart).
    voor = set(vensters())
    roep("ShowItems", [(videos / "a.mp4").as_uri()])
    roep("ShowItems", [(videos / "b.mp4").as_uri()])
    klopt(wacht(lambda: len(vensters()) == 3), "twee vragen vlak na elkaar: er komt een venster bij")
    w3 = nieuw_venster(voor)
    klopt(wacht(lambda: staat(w3).get("gekozen") == [str(videos / "b.mp4")], 15),
          "twee vragen vlak na elkaar: dat venster kiest het laatste bestand")
    time.sleep(2)
    klopt(len(vensters()) == 3, "twee vragen vlak na elkaar: geen tweede venster voor dezelfde map")

    # Rare vragen: snel antwoord, geen venster, en de dienst blijft.
    # (Een verdwenen bestand in een map die er wél is, opent die map met een melding: dat test ShowItems hierboven.
    # Hier dus alleen dingen zonder bestaande map, zoals een heel lange naam in een map die er niet is.)
    rare = ["http://example.org/x", "smb://server/share/x", "file://andere-pc/etc/passwd", "", "relatief/pad",
            "file:///tmp/%00x", "data:text/plain,hoi", "-x", "--help", "file:///bestaat/niet/" + "a" * 5000,
            (tmp / "bestaat-niet" / "x.txt").as_uri()]
    code, uit = roep("ShowItems", rare, "met spatie")
    klopt(code == 0, f"rare uri's: gewoon antwoord (de app krijgt geen fout) {uit.strip()[:200] if code else ''}")
    code, _ = roep("ShowFolders", rare)
    klopt(code == 0, "rare uri's in ShowFolders: gewoon antwoord")
    begin = time.monotonic()
    code, _ = roep("ShowItems", [f"file:///bestaat/niet/{i}" for i in range(3000)])
    klopt(code == 0 and time.monotonic() - begin < 10, "3000 uri's in één vraag: snel antwoord")
    if os.geteuid() != 0:
        dicht = thuis / "dicht"
        dicht.mkdir(mode=0o000)
        roep("ShowFolders", [dicht.as_uri()])
    code, uit = roep("ShowItems", ["alleen-een-tekst"], soort="s")
    klopt(code != 0, "een vraag met de verkeerde soort argumenten: een fout (Qt weigert hem zelf)")
    code, _ = roep("ShowNiets", [brief.as_uri()])
    klopt(code != 0, "een vraag die niet bestaat: een fout")
    time.sleep(2.5)
    klopt(len(vensters()) == 3, "rare vragen openen geen venster")
    klopt(eigenaar() == dienst_pid and leeft(dienst_pid), "rare vragen: de dienst draait gewoon door")

    # Eigenschappen: het BugOS-venster Eigenschappen in het venster dat Documenten laat zien.
    code, _ = roep("ShowItemProperties", [brief.as_uri()], "proef-bewijs-3")
    klopt(code == 0 and wacht(lambda: staat(w1).get("dialoog") == "brief.txt", 15),
          f"ShowItemProperties: Eigenschappen van brief.txt (het BugOS-venster) ({staat(w1).get('dialoog')!r})")
    klopt(staat(w1).get("gekozen") == [str(brief)] and len(vensters()) == 3,
          "ShowItemProperties: in hetzelfde venster, met het bestand gekozen")
    # Staat er in een venster een vraag open (zoals Eigenschappen), dan neemt 'Toon in map' het niet over.
    voor = set(vensters())
    roep("ShowItems", [foto.as_uri()])
    klopt(wacht(lambda: len(vensters()) == 4), "een venster met een open vraag wordt niet overgenomen: een nieuw venster")
    w4 = nieuw_venster(voor)
    klopt(wacht(lambda: staat(w4).get("gekozen") == [str(foto)]) and staat(w1).get("dialoog") == "brief.txt",
          "... dat het bestand kiest; de vraag in het andere venster blijft staan")

    # Een afgeschoten venster (vastgelopen, of kill -9) laat zijn adres achter: dat hindert niet en gaat weg.
    os.kill(w1, signal.SIGKILL)
    wacht(lambda: not leeft(w1), 5)
    roep("ShowFolders", [docs.as_uri()])
    klopt(wacht(lambda: not (runmap / str(w1)).exists(), 10) and set(vensters()) == {w2, w3, w4},
          "een afgeschoten venster: zijn oude adres is opgeruimd, het andere venster met Documenten doet het")

    # Stoppen: niet zolang er een venster draait dat geen eigen scope heeft (hier: geen systemd), en niet zolang een
    # ander (zoals Dolphin) op de naam wacht. Daarna wel, en dan start D-Bus de dienst gewoon opnieuw.
    helper = subprocess.Popen([sys.executable, "-c", (
        "import sys, time\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from PySide6.QtDBus import QDBusConnection, QDBusConnectionInterface as I\n"
        "app = QCoreApplication(sys.argv)\n"
        f"QDBusConnection.sessionBus().interface().registerService('{DIENST}', I.ServiceQueueOptions.QueueService,"
        " I.ServiceReplacementOptions.DontAllowReplacement)\n"
        "print('in de rij', flush=True)\n"
        "time.sleep(300)\n")], stdout=subprocess.PIPE, text=True)
    klopt(helper.stdout.readline().strip() == "in de rij", "een ander programma (zoals Dolphin) wacht op de naam")
    for pid in list(vensters()):
        os.kill(pid, signal.SIGTERM)
    klopt(wacht(lambda: not any(leeft(p) for p in gezien), 15), "alle vensters zijn dicht")
    time.sleep(8)   # meer dan twee keer de rusttijd van de test (BUGOS_FILES_DIENST_RUST=3)
    klopt(eigenaar() == dienst_pid and leeft(dienst_pid),
          "de dienst stopt niet zolang een ander op de naam wacht (anders werd Dolphin de bestandsbeheerder)")
    helper.kill()
    helper.wait()
    klopt(wacht(lambda: eigenaar() == 0 and not leeft(dienst_pid), 15),
          "de dienst stopt vanzelf als het stil is (en laat de naam los)")
    voor = set(vensters())
    code, _ = roep("ShowFolders", [docs.as_uri()])
    klopt(code == 0 and wacht(lambda: len(set(vensters()) - voor) == 1), "daarna start D-Bus de dienst gewoon opnieuw")
    nieuw = eigenaar()
    klopt(nieuw and nieuw != dienst_pid, "... een nieuwe dienst")

    # Opruimen. Het pid van de dienst gaat naar buiten: die moet stoppen als deze D-Bus weg is.
    (tmp / "dienst.pid").write_text(str(nieuw))
    for pid in gezien:
        if leeft(pid):
            os.kill(pid, signal.SIGTERM)
    (tmp / "vensters.pids").write_text(" ".join(map(str, sorted(gezien))))
    return fouten


def buiten() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="bugos-fm1-test-"))
    try:
        bestanden()
        (tmp / "onderdelen").mkdir()
        onderdelen(tmp / "onderdelen")
        nodig = [p for p in ("dbus-run-session", "busctl") if not shutil.which(p)]
        klopt(not nodig, f"dbus-run-session en busctl zijn er {nodig or ''}")
        if nodig:
            return fouten

        # Een thuismap met wat bestanden (met spaties, een accent, een apostrof en een verborgen bestand).
        thuis = tmp / "thuis"
        docs, muziek, videos = thuis / "Documenten", thuis / "Muziek", thuis / "Video's"
        for m in (docs, muziek, videos, thuis / ".config", thuis / ".local" / "share", thuis / ".cache"):
            m.mkdir(parents=True)
        (docs / "brief.txt").write_text("hallo bugie")
        (docs / "foto 1.png").write_bytes(kleine_png())   # een echte (anders klaagt het voorbeeldje 'libpng error')
        (docs / ".verborgen.txt").write_text("stil")
        (muziek / "liedje.mp3").write_bytes(b"ID3")
        for naam in ("a.mp4", "b.mp4"):
            (videos / naam).write_bytes(b"\0")
        run = tmp / "run"
        run.mkdir(mode=0o700)
        # Een eigen D-Bus die alleen ons D-Bus-bestand kent, met Exec naar bugos-files uit de repo.
        diensten = tmp / "diensten"
        diensten.mkdir()
        (diensten / DIENSTBESTAND.name).write_text(DIENSTBESTAND.read_text(encoding="utf-8").replace(
            "Exec=/usr/bin/bugos-files --dbus", f"Exec={shlex.quote(str(PROGRAMMA))} --dbus"), encoding="utf-8")
        conf = tmp / "bus.conf"
        conf.write_text(
            '<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"\n'
            ' "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">\n'
            "<busconfig>\n  <type>session</type>\n  <keep_umask/>\n  <listen>unix:tmpdir=/tmp</listen>\n"
            f"  <servicedir>{diensten}</servicedir>\n"
            '  <policy context="default">\n    <allow send_destination="*" eavesdrop="true"/>\n'
            '    <allow eavesdrop="true"/>\n    <allow own="*"/>\n  </policy>\n</busconfig>\n', encoding="utf-8")
        omgeving = {k: v for k, v in os.environ.items()
                    if k not in ("DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY", "DISPLAY", "XDG_ACTIVATION_TOKEN",
                                 "DESKTOP_STARTUP_ID", "BUGOS_MEERDERE")}
        omgeving.update(
            PYTHONPATH=str(PYTHON) + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
            HOME=str(thuis), XDG_CONFIG_HOME=str(thuis / ".config"), XDG_DATA_HOME=str(thuis / ".local" / "share"),
            XDG_CACHE_HOME=str(thuis / ".cache"), XDG_RUNTIME_DIR=str(run), BUGOS_LSBLK="", BUGOS_THEMA="licht",
            # C.UTF-8 bestaat overal (nl_NL niet altijd: dan klaagt Qt); de test kijkt niet naar de taal.
            LC_ALL="C.UTF-8", QT_QPA_PLATFORM="offscreen", BUGOS_FILES_DIENST_RUST="3",
            # Zoals in een BugOS-sessie: dan geeft de dienst het startbewijs als XDG_ACTIVATION_TOKEN mee.
            XDG_SESSION_TYPE="wayland")
        try:
            r = subprocess.run(["dbus-run-session", f"--config-file={conf}", "--", sys.executable, str(Path(__file__).resolve()),
                                "--binnen", str(tmp)], env=omgeving, timeout=900)
            klopt(r.returncode == 0, f"de test op de eigen D-Bus: {r.returncode} fout(en)")
        except subprocess.TimeoutExpired:
            klopt(False, "de test op de eigen D-Bus: klaar binnen 15 minuten")
        try:
            dienst_pid = int((tmp / "dienst.pid").read_text())
        except (OSError, ValueError):
            dienst_pid = 0
        klopt(dienst_pid and wacht(lambda: not leeft(dienst_pid), 15),
              "de dienst stopt vanzelf als de sessie (D-Bus) weg is")
        return fouten
    finally:
        # Niets laten draaien: vensters en een dienst die het niet zelf deden.
        try:
            pids = [int(x) for x in (tmp / "vensters.pids").read_text().split()]
        except (OSError, ValueError):
            pids = []
        try:
            pids.append(int((tmp / "dienst.pid").read_text()))
        except (OSError, ValueError):
            pass
        for pid in pids:
            if leeft(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
        for m in tmp.rglob("*"):   # de map waar je niet in mocht, weer open (anders kan rmtree er niet in)
            try:
                if m.is_dir():
                    m.chmod(0o700)
            except OSError:
                pass
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--binnen"]:
        uitkomst = binnen(Path(sys.argv[2]))
        print(f"{uitkomst} fout(en) op de eigen D-Bus.", flush=True)
        sys.exit(min(uitkomst, 100))
    uitkomst = buiten()
    print(f"{uitkomst} fout(en).")
    sys.exit(1 if uitkomst else 0)
