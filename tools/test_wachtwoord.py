#!/usr/bin/env python3
"""Test van het BugOS-wachtwoordvenster (de eigen polkit-agent van BugOS), zonder polkitd en zonder echt wachtwoord.

Hoe: een nep-PAM-gesprek (NepSessie: precies zoals PolkitAgent.Session in polkit 127, nagegaan in de VM), nep-
aanroepen en een nep-polkitd, een nep-/proc, een nep-/sys (het Caps Lock-lampje) en nep-.desktop-bestanden. En, als
PyGObject en dbus-daemon er zijn (in CI wel): de echte D-Bus-code op een eigen, lege berichtenbus, met een tweede
verbinding die de naam van polkitd heeft en een derde die dat niet is.

Wat we nagaan:
  - wat er in het venster staat: de reden in gewone woorden (elke org.bugos.*-actie), welke app het vraagt, bij
    pkexec precies welk programma, wie toestemming geeft (jij eerst, beheerders kiezen), Details;
  - het verloop: goed wachtwoord + Enter -> één keer 'ok'; fout -> melding, leeg veld en een nieuw gesprek;
    a finger or the password, whichever comes first (B138: PAM waits 30 seconds for the finger before it asks);
    Annuleren, Esc en het kruisje -> één keer 'geannuleerd'; polkitd trekt in -> venster dicht; wachtrij en grens;
    alleen polkitd mag bellen; PAM die steeds stopt -> 'kan niet' in plaats van een eindeloze lus;
  - het wachtwoord staat nergens: niet in labels, titels, tips, namen voor de schermlezer of de uitvoer;
  - Caps Lock (lampje en gok), licht/donker live, tekst van buiten blijft gewone tekst;
  - de bedrading: de drop-in, het vangnet (bugos-wachtwoord-of-kde) met nep-programma's, het .desktop-bestand,
    --zelftest, en het venster van KDE als PyGObject ontbreekt of Qt geen GLib-lus heeft;
  - Taakbeheer noemt het proces 'Wachtwoordvenster' en laat het niet stoppen;
  - de opmaak: elk venster past op 1280 x 800 bij 75, 100, 125 en 150 % en met grote letters, in het Nederlands
    en het Engels, zonder afgeknipte tekst of te smalle knoppen (zoals tools/test_native_layout.py).

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_wachtwoord.py
          python3 tools/test_wachtwoord.py --pas 1.5 [--groot]   (alleen de opmaaktest, drukt 'PAS ...' af)
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
LIBEXEC = ROOT / "system_files" / "usr" / "libexec"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True

# Een testtekst, geen echt wachtwoord. Hij mag nergens anders opduiken dan in het nep-PAM-gesprek.
GOED = "proef-goed-7Q3x"
FOUT_WW = "proef-fout-9Z1k"
SCHERM = (1280, 800)
SCHALEN = ("0.75", "1", "1.25", "1.5")
TAAKBALK, TITELBALK = 48, 30     # zoals tools/test_native_layout.py: de taakbalk en de titelbalk van KWin


def omgeving(tmp: Path) -> dict:
    """Alles waar de code naar kijkt, in tijdelijke mappen (vóór Qt en bugos_base geladen worden)."""
    for d in ("thuis/.config", "proc", "sys/class/leds", "iconen", "share/applications"):
        (tmp / d).mkdir(parents=True, exist_ok=True)
    return {"HOME": str(tmp / "thuis"), "XDG_CONFIG_HOME": str(tmp / "thuis/.config"),
            "XDG_DATA_HOME": str(tmp / "thuis/.local/share"), "XDG_DATA_DIRS": str(tmp / "share"),
            "BUGOS_PROC": str(tmp / "proc"), "BUGOS_SYS": str(tmp / "sys"), "BUGOS_ACCOUNTS_ICONEN": str(tmp / "iconen"),
            "BUGOS_POLKIT_ACTIES": str(ROOT / "system_files/usr/share/polkit-1/actions"), "BUGOS_THEMA": "licht",
            "BUGOS_LETTERS": str(ROOT / "system_files/usr/share/fonts/bugos"), "BUGOS_MEERDERE": "1"}


# ===================================================================== opmaaktest (in een eigen proces) ===

def pas(schaal: str, groot: bool) -> int:
    """Bouw het venster in elke stand op een scherm van 1280 x 800 bij deze schaal en druk af wat niet past
    ('PAS stand wat'), en daarna elke zichtbare tekst ('TEKST stand x'). Zelfde regels als test_native_layout."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QLabel, QPushButton, QWidget

    import bugos_ui
    if groot:
        bugos_ui.letter_schaal = lambda _f: 1.5     # zoals KDE 'Grote letters' (12 punten in plaats van 10)
    bugos_ui.maak_app("bugos-wachtwoord", "bugos-wachtwoord", ["test"])
    from bugos_wachtwoord_venster import STANDEN, voorbeeld_venster
    for staat in STANDEN:
        v = voorbeeld_venster(staat)
        v.show()
        for _ in range(6):
            QApplication.processEvents()
        scherm = v.screen() or QApplication.primaryScreen()
        breed, hoog = scherm.geometry().width(), scherm.geometry().height() - TAAKBALK - TITELBALK
        fout = []
        if v.width() > breed or v.height() > hoog:
            fout.append(f"venster {v.width()}x{v.height()} > {breed}x{hoog}")
        binnen = v.rect()
        for w in v.findChildren(QWidget):
            if not w.isVisible() or w.visibleRegion().isEmpty():
                continue
            plek = QRect(w.mapTo(v, QPoint(0, 0)), w.size())   # waar het onderdeel in het venster staat
            if not binnen.contains(plek):
                fout.append(f"valt buiten het venster: {type(w).__name__} {w.objectName()}")
            if isinstance(w, QAbstractScrollArea) and w.horizontalScrollBar().maximum() > 1:
                fout.append(f"schuift opzij ({type(w).__name__})")
            elif isinstance(w, QLabel) and w.text() and w.wordWrap():
                if w.heightForWidth(w.width()) > w.height() + 1:
                    fout.append(f"tekst afgeknipt {w.text()[:40]!r}")
            elif isinstance(w, QPushButton) and w.text() and w.sizeHint().width() > w.width() + 1:
                fout.append(f"knop te smal {w.text()[:30]!r} {w.width()}<{w.sizeHint().width()}")
        for f in fout:
            print(f"PAS {staat} {f}", flush=True)
        for w in v.findChildren(QWidget):
            tekst = w.text() if isinstance(w, (QLabel, QPushButton)) and w.isVisible() else ""
            if tekst.strip():
                print(f"TEKST {staat} {' '.join(tekst.split())}", flush=True)
        print(f"MAAT {staat} {v.width()}x{v.height()}", flush=True)
        v.hide()
        v.deleteLater()
        QApplication.processEvents()
    print("KLAAR", flush=True)
    sys.stdout.flush()
    os._exit(0)


if len(sys.argv) > 2 and sys.argv[1] == "--pas":
    sys.exit(pas(sys.argv[2], "--groot" in sys.argv))


# ============================================================================================ in dit proces ===

TMP = Path(tempfile.mkdtemp(prefix="bugos-wachtwoord-test-"))
os.environ.pop("LANGUAGE", None)
os.environ.update(omgeving(TMP), LC_ALL="nl_NL.UTF-8", LANG="nl_NL.UTF-8")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class Tee(io.TextIOBase):
    """Schrijft door naar het echte scherm en onthoudt alles: zo kunnen we nagaan dat het wachtwoord nooit in de
    uitvoer of het logboek (stderr) belandt."""

    def __init__(self, echt):
        self.echt, self.alles = echt, []

    def write(self, s):
        self.alles.append(s)
        return self.echt.write(s)

    def flush(self):
        self.echt.flush()


UIT, FOUTUIT = Tee(sys.stdout), Tee(sys.stderr)
sys.stdout, sys.stderr = UIT, FOUTUIT
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


def laad(naam: str, pad: Path):
    lader = importlib.machinery.SourceFileLoader(naam, str(pad))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(naam, lader))
    sys.modules[naam] = mod
    lader.exec_module(mod)
    return mod


import bugos_base  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QLineEdit, QWidget  # noqa: E402

app = bugos_ui.maak_app("bugos-wachtwoord", "bugos-wachtwoord", ["test"])
app.setQuitOnLastWindowClosed(False)
import bugos_wachtwoord as bw  # noqa: E402
import bugos_wachtwoord_agent as ag  # noqa: E402
import bugos_wachtwoord_venster as bv  # noqa: E402

UID = os.getuid()


def verwerk(ms: int = 0) -> None:
    """De lus even laten draaien (Qt-timers, en bij de echte D-Bus-proef de GLib-bronnen)."""
    if ms:
        lus = QEventLoop()
        QTimer.singleShot(ms, lus.quit)
        lus.exec()
    for _ in range(4):
        QApplication.processEvents()


def wacht_tot(voorwaarde, ms: int = 5000) -> bool:
    eind = time.monotonic() + ms / 1000
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        verwerk(20)
    return bool(voorwaarde())


class NepSessie:
    """Zoals PolkitAgent.Session in polkit 127 (nagegaan in de VM): initiate() -> 'request' ('Password: ', False);
    response(w) -> 'completed'(w == GOED); cancel() -> meteen (tijdens de aanroep) 'completed'(False).
    stil=True: PAM stopt zonder iets te vragen (een kapotte helper). Bewaart het wachtwoord niet, telt alleen."""
    alle: list = []
    stil = False

    def __init__(self, uid, cookie):
        self.uid, self.cookie, self.signalen = uid, cookie, {}
        self.geannuleerd, self.antwoorden, self.gestart = False, 0, False
        NepSessie.alle.append(self)

    def connect(self, naam, f):
        self.signalen.setdefault(naam, []).append(f)

    def zend(self, naam, *a):
        for f in list(self.signalen.get(naam, [])):
            f(self, *a)

    def initiate(self):
        self.gestart = True
        if NepSessie.stil:
            self.zend("completed", False)
        else:
            self.zend("request", "Password: ", False)

    def response(self, w):
        self.antwoorden += 1
        self.zend("completed", w == GOED)

    def cancel(self):
        self.geannuleerd = True
        self.zend("completed", False)


class FakeReader:
    """The fingerprint reader as the request sees it. works=False: someone else keeps it. slow=True: the test itself
    calls finish()."""

    def __init__(self, works=True, slow=False):
        self.works, self.slow, self.held, self.calls, self.finish = works, slow, False, [], None

    def claim(self, done):
        self.calls.append("claim")

        def finish():
            self.held = self.works
            done()
        self.finish = finish
        if not self.slow:
            finish()

    def release(self):
        self.calls.append("release")
        self.held = False


class FingerSession(NepSessie):
    """The conversation for someone with a finger set up: pam_fprintd comes before pam_unix, asks for the finger and
    waits 30 seconds (an answer that comes meanwhile helps nobody until then); it goes straight on to the password when
    the reader is in use (pam_fprintd.c, 1.94.5)."""
    reader = FakeReader()
    at_finger = silent = False

    def initiate(self):
        self.gestart = True
        if self.silent:
            return
        self.at_finger = not FingerSession.reader.held
        if self.at_finger:
            self.zend("show-info", "Place your finger on the reader")
        else:
            self.zend("request", "Password: ", False)

    def response(self, w):
        if self.at_finger:
            self.antwoorden += 1
        else:
            super().response(w)

    def timed_out(self, question="Password: ", echo=False):
        self.at_finger = False
        self.zend("show-info", "Verification timed out")
        self.zend("request", question, echo)


class NepUI:
    """Het venster als lijstje van wat de Afhandeling vroeg (voor de tests zonder Qt)."""

    def __init__(self):
        self.log = []

    def toon_vraag(self, tekst, echo):
        self.log.append(("vraag", tekst, echo))

    def toon_info(self, tekst):
        self.log.append(("info", tekst))

    def toon_fout(self, tekst):
        self.log.append(("fout", tekst))

    def fout_wachtwoord(self, pam_fout=""):
        self.log.append(("fout_wachtwoord", pam_fout))

    def bezig(self, aan):
        self.log.append(("bezig", aan))

    def kan_niet(self):
        self.log.append(("kan_niet",))

    def sluit(self):
        self.log.append(("sluit",))


class NepAanroep:
    """Een Gio.DBusMethodInvocation: onthoudt de antwoorden (er hoort er precies één te komen)."""

    def __init__(self):
        self.antwoorden = []

    def return_value(self, _v):
        self.antwoorden.append("ok")

    def return_dbus_error(self, naam, _tekst):
        self.antwoorden.append(naam)


class NepParams:
    def __init__(self, *waarden):
        self.waarden = waarden

    def unpack(self):
        return self.waarden


class NepFout(Exception):
    """Zoals GLib.Error: met .message."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class NepGLib:
    Error = NepFout


class NepAutoriteit:
    """polkitd zoals Polkit.Authority hem laat zien: aanmelden, afmelden, wie hij is (owner) en notify::owner."""

    def __init__(self, eigenaar=":1.5"):
        self.eigenaar, self.aanmeldingen, self.afmeldingen, self.handlers, self.fout = eigenaar, [], [], [], None

    def connect(self, _signaal, f):
        self.handlers.append(f)

    def get_owner(self):
        return self.eigenaar

    def register_authentication_agent_with_options_sync(self, subject, locale, pad, _opties, _annuleer):
        if self.fout:
            raise self.fout
        self.aanmeldingen.append((subject, locale, pad))
        return True

    def unregister_authentication_agent_sync(self, subject, pad, _annuleer):
        self.afmeldingen.append((subject, pad))
        return True

    def wissel(self, nieuw):
        self.eigenaar = nieuw
        for f in list(self.handlers):
            f(self, None)


class NepSubject:
    def to_string(self):
        return "unix-session:proef"


def begin_params(cookie, action_id="org.bugos.tijd", uids=None, details=None, melding="Typ je wachtwoord"):
    ids = [("unix-user", {"uid": u}) for u in (uids if uids is not None else [UID])]
    return NepParams(action_id, melding, "", details or {"polkit.subject-pid": "4100", "polkit.caller-pid": "4101"},
                     cookie, ids)


def nep_proc(pid: int, cmdline: list[str], cgroup: str = "0::/user.slice/user-1000.slice/session-2.scope") -> None:
    d = TMP / "proc" / str(pid)
    d.mkdir(parents=True, exist_ok=True)
    (d / "cmdline").write_bytes(b"\0".join(c.encode() for c in cmdline) + b"\0")
    (d / "cgroup").write_text(cgroup + "\n")


def desktop(naam: str, tekst: str) -> None:
    (TMP / "share/applications" / f"{naam}.desktop").write_text(tekst, encoding="utf-8")


def bewaar(venster: QWidget) -> QWidget:
    """Een venster dat dichtgaat, gooit zichzelf weg (deleteLater). In de test willen we het daarna nog bekijken
    (is het verborgen, is het veld leeg?): dan alleen verbergen, niet weggooien."""
    venster.deleteLater = lambda: None
    return venster


def alle_teksten(venster: QWidget) -> list[str]:
    """Alles wat het venster ergens laat zien of aan de schermlezer geeft (om te zien dat het wachtwoord er niet in
    staat): teksten van labels en knoppen, titels, tips, namen, beschrijvingen, het plaatshouder-tekstje."""
    uit = [venster.windowTitle(), venster.accessibleName(), venster.accessibleDescription(), venster.toolTip()]
    for w in venster.findChildren(QWidget):
        uit += [w.toolTip(), w.accessibleName(), w.accessibleDescription(), w.windowTitle(), w.statusTip(),
                w.whatsThis()]
        if isinstance(w, (QLabel, QAbstractButton)):
            uit.append(w.text())
        if isinstance(w, QLineEdit):
            uit.append(w.placeholderText())
    return uit


# =========================================================================== het verzoek en wie het vraagt ===

v = bw.Verzoek.uit_dbus(("org.bugos.tijd", "Typ je wachtwoord", "", {"polkit.subject-pid": "12"}, "c1",
                         [("unix-user", {"uid": 1000}), ("unix-group", {"gid": 10}), ("unix-user", {"uid": 1000}),
                          ("unix-netgroup", {"name": "x"})]), groep_leden=lambda gid: [1001, 1000] if gid == 10 else [])
klopt(v.uids == [1000, 1001] and v.pid("polkit.subject-pid") == 12 and v.pid("polkit.caller-pid") == 0,
      f"verzoek: identiteiten uitgepakt, een groep wordt zijn leden, dubbele eruit, volgorde van polkitd ({v.uids})")


class Pw:
    def __init__(self, naam, uid, gecos=""):
        self.pw_name, self.pw_uid, self.pw_gecos = naam, uid, gecos


GEBRUIKERS = {0: Pw("root", 0, "root"), 1000: Pw("bugie", 1000, "Bugie de Vries,,,"), 1001: Pw("anne", 1001, ""),
              1002: Pw("bram", 1002, "Bram Bakker")}


def nep_gebruiker(uid):
    return GEBRUIKERS[uid]


(TMP / "iconen" / "anne").write_bytes(b"x")
lijst = bw.accounts([0, 1002, 1001, 1000, 4242], ik=1000, gebruiker=nep_gebruiker)
klopt([a.naam for a in lijst] == ["bugie", "anne", "bram", "root"],
      f"accounts: jij eerst, root achteraan, de rest op naam, onbekende uid weg ({[a.naam for a in lijst]})")
klopt(lijst[0].volle_naam == "Bugie de Vries" and lijst[0].ik and lijst[1].volle_naam == "Anne"
      and lijst[3].volle_naam == "Beheerder (root)" and lijst[1].foto.endswith("/anne") and not lijst[0].foto,
      "accounts: volle naam uit GECOS (anders de inlognaam), 'Beheerder (root)', foto van AccountsService")
# B637: the photo of an account can be any file. The window shows the letter when it takes long, or is no photo, and does not wait for it.
from PySide6.QtGui import QImage  # noqa: E402
import hostile_pictures as hostile  # noqa: E402
_wide = QImage(600, 400, QImage.Format.Format_RGB32)
_wide.fill(0xff3366)
_wide.save(str(TMP / "iconen" / "wide"), "PNG")
(TMP / "iconen" / "slow").write_bytes(hostile.jpeg(100))
(TMP / "iconen" / "drawing").write_bytes(hostile.svg(1))
_face, _faces = bv.Gezicht(32), {}
for _who in ("wide", "slow", "drawing", ""):
    _start = time.monotonic()
    _face.zet(bw.Account(1, _who, _who or "Zoë", str(TMP / "iconen" / _who) if _who else "", False))
    _took = time.monotonic() - _start
    _there = wacht_tot(lambda: not _face.beeld.isNull(), 10000 if _who == "wide" else 100)
    _faces[_who] = _there, _took < 2, _face.beeld.size().toTuple(), _face.letter
_face.fotos.close()
klopt(_faces == {"wide": (True, True, (96, 96), "W"), "slow": (False, True, (0, 0), "S"), "drawing": (False, True, (0, 0), "D"), "": (False, True, (0, 0), "Z")},
      f"B637: the photo of an account is shown, or its letter; the window never waits for it ({_faces})")

# Elke org.bugos.*-actie uit de eigen polkit-regels: een eigen kop in gewone woorden, in het Nederlands én Engels
# precies de <description> uit de .policy (dezelfde zin), en nooit de melding van polkitd eronder.
import xml.etree.ElementTree as ET  # noqa: E402
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
acties = {}
for pol in sorted((ROOT / "system_files/usr/share/polkit-1/actions").glob("org.bugos.*.policy")):
    for actie in ET.parse(pol).getroot().iter("action"):
        acties[actie.get("id")] = {d.get(XML_LANG, ""): d.text for d in actie.findall("description")}
algemeen = {"Iets aan deze computer veranderen", "Change something on this computer"}
for actie_id, teksten in sorted(acties.items()):
    verzoek = bw.Verzoek(actie_id, "melding", "", {}, "c", [1000])
    zinnen = {}
    for taal in ("nl", "en"):
        bugos_base.TAAL = bw.TAAL = taal
        zinnen[taal] = (bw.reden(verzoek), bw.systeem_zin(verzoek))
    bugos_base.TAAL = bw.TAAL = "nl"
    klopt(zinnen["nl"][0] == teksten.get("nl") and zinnen["en"][0] == teksten.get("") and zinnen["nl"][0] not in algemeen
          and zinnen["nl"][1] == "" and zinnen["en"][1] == "",
          f"reden: {actie_id} -> '{zinnen['nl'][0]}' / '{zinnen['en'][0]}' (zoals de .policy, geen melding eronder)")
klopt(len(acties) >= 6, f"reden: alle {len(acties)} BugOS-acties nagekeken")
# Een nieuwe BugOS-regel die (nog) niet in REDENEN staat: de eigen zin uit zijn .policy, in jouw taal.
NIEUWE = TMP / "acties"
NIEUWE.mkdir()
(NIEUWE / "org.bugos.nieuw.policy").write_text(
    '<?xml version="1.0"?><policyconfig><action id="org.bugos.nieuw"><description>Do a new thing</description>'
    '<description xml:lang="nl">Iets nieuws doen</description></action></policyconfig>', encoding="utf-8")
(NIEUWE / "kapot.policy").write_text("<policyconfig><action", encoding="utf-8")
os.environ["BUGOS_POLKIT_ACTIES"] = str(NIEUWE)
bw._POLICY_CACHE.clear()
klopt(bw.reden(bw.Verzoek("org.bugos.nieuw", "m", "", {}, "c", [1])) == "Iets nieuws doen",
      "reden: een nieuwe org.bugos.*-actie krijgt de zin uit zijn eigen .policy (een kapot bestand ernaast stoort niet)")
os.environ["BUGOS_POLKIT_ACTIES"] = str(ROOT / "system_files/usr/share/polkit-1/actions")
bw._POLICY_CACHE.clear()
vaag = bw.Verzoek("org.freedesktop.udisks2.filesystem-mount-other-seat", "Authenticatie is vereist om <b>X</b> te koppelen",
                  "", {}, "c", [1])
klopt(bw.reden(vaag) == "Iets met een schijf doen" and bw.systeem_zin(vaag).startswith("Authenticatie is vereist"),
      "reden: een familie (udisks2) krijgt een vage kop, met de melding van polkitd er klein onder")
onbekend = bw.Verzoek("com.example.raar", "Iets   raars\nmet regels", "", {}, "c", [1])
klopt(bw.reden(onbekend) == "Iets aan deze computer veranderen" and bw.systeem_zin(onbekend) == "Iets raars met regels",
      "reden: een onbekende actie: de algemene kop en de melding van polkitd (op één regel)")
klopt(bw.reden(bw.Verzoek(bw.PKEXEC_ACTIE, "Authenticatie is vereist om `/usr/bin/x'", "", {}, "c", [1]))
      == "Een programma als beheerder starten"
      and bw.systeem_zin(bw.Verzoek(bw.PKEXEC_ACTIE, "Authenticatie", "", {}, "c", [1])) == "",
      "reden: pkexec zonder eigen regel: 'Een programma als beheerder starten', zonder de melding van polkitd")
klopt(bw.uitleg("Instellingen", True) == "'Instellingen' vraagt dit. Het geldt voor de hele computer, daarom is je "
      "wachtwoord nodig." and "beheerder van deze computer nodig" in bw.uitleg("Instellingen", False)
      and bw.uitleg("Een programma", True, bekend=False).startswith("Een programma vraagt dit."),
      "uitleg: de app tussen aanhalingstekens; zonder beheerder: 'vraag of die even het wachtwoord typt'")

# Welke app het vraagt: de eigen systemd-eenheid (app-<id>-<n>.scope) -> het .desktop-bestand, in jouw taal.
desktop("bugos-settings", "[Desktop Entry]\nName=Settings\nName[nl]=Instellingen\nIcon=bugos-settings\nExec=x\n")
desktop("bugos-tijd", "[Desktop Entry]\nName=Clock\nName[nl]=Klok\nExec=x\n")
nep_proc(4100, ["/usr/bin/python3", "/usr/bin/bugos-settings"],
         "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-bugos\\x2dsettings-1a2b.scope")
app1 = bw.app_van_proces(4100)
klopt(app1.naam == "Instellingen" and app1.icoon == "bugos-settings" and app1.bekend
      and app1.programma == "/usr/bin/python3 /usr/bin/bugos-settings",
      f"app: uit de eenheid app-bugos\\x2dsettings-1a2b.scope -> 'Instellingen' ({app1})")
nep_proc(4102, ["/usr/bin/bash", "-e", "/usr/bin/bugos-tijd", "zet"])
klopt(bw.app_van_proces(4102).naam == "Klok", "app: een script via bash (zonder eigen eenheid): het script zelf")
nep_proc(4103, ["/usr/local/bin/raar-programma", "--x"])
klopt(bw.app_van_proces(4103).naam == "raar-programma" and bw.app_van_proces(4103).bekend,
      "app: zonder .desktop: de naam van het programma")
klopt(bw.app_van_proces(99999).naam == "Een programma" and not bw.app_van_proces(99999).bekend
      and not bw.app_van_proces(0).bekend, "app: een proces dat er niet (meer) is: 'Een programma'")

# pkexec: precies wat er als beheerder gaat draaien (uit de opdrachtregel van pkexec zelf).
nep_proc(4101, ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/systemctl", "restart", "cups"])
pk = bw.Verzoek(bw.PKEXEC_ACTIE, "m", "", {"polkit.subject-pid": "4100", "polkit.caller-pid": "4101"}, "c", [1])
klopt(bw.pkexec_opdracht(pk) == "systemctl restart cups" and bw.pkexec_opdracht(pk, kort=False) == "/usr/bin/systemctl restart cups",
      f"pkexec: de opties van pkexec eruit, een systeemprogramma met alleen zijn naam ({bw.pkexec_opdracht(pk)!r})")
nep_proc(4104, ["pkexec", "--user", "anne", "/tmp/x/systemctl", "-c", "rm -rf ~"])
pk2 = bw.Verzoek(bw.PKEXEC_ACTIE, "m", "", {"polkit.caller-pid": "4104"}, "c", [1])
klopt(bw.pkexec_opdracht(pk2) == "/tmp/x/systemctl -c 'rm -rf ~'",
      f"pkexec: een programma van buiten de systeemmappen met het hele pad, argumenten precies (shlex) ({bw.pkexec_opdracht(pk2)!r})")
nep_proc(4105, ["/usr/bin/pkexec", "/usr/bin/echo"] + ["x" * 50] * 20)
klopt(len(bw.pkexec_opdracht(bw.Verzoek(bw.PKEXEC_ACTIE, "", "", {"polkit.caller-pid": "4105"}, "c", [1]))) == 300,
      "pkexec: een heel lange opdracht wordt ingekort (300 tekens)")
nep_proc(4106, ["/usr/lib/systemd/systemd-timedated"])
klopt(bw.pkexec_opdracht(bw.Verzoek(bw.PKEXEC_ACTIE, "", "", {"polkit.caller-pid": "4106"}, "c", [1])) == "",
      "pkexec: is de vrager geen pkexec, dan geen programma")
regels = dict(bw.details(pk, app1))
klopt(regels.get("Actie") == bw.PKEXEC_ACTIE and regels.get("Start als beheerder") == "/usr/bin/systemctl restart cups"
      and "(pid 4100)" in regels.get("Gevraagd door", "") and regels.get("Melding van het systeem") == "m"
      and not any("c" == w for w in regels.values()),
      "details: actie, wie het vraagt (met pid), het hele programma, de melding; nooit de cookie")

# Caps Lock: het lampje in /sys (nep), en zonder lampje None (dan gokt het venster).
klopt(bw.caps_lock_aan() is None, "Caps Lock: geen lampje -> None (dan de gok aan de letters)")
LAMP = TMP / "sys/class/leds/input3::capslock"
LAMP.mkdir(parents=True)
(LAMP / "brightness").write_text("0\n")
klopt(bw.caps_lock_aan() is False, "Caps Lock: lampje uit -> False")
(LAMP / "brightness").write_text("1\n")
klopt(bw.caps_lock_aan() is True, "Caps Lock: lampje aan -> True")
(LAMP / "brightness").write_text("0\n")
klopt(bw.is_wachtwoordvraag("Password: ") and bw.is_wachtwoordvraag("Wachtwoord：") and not bw.is_wachtwoordvraag("Verification code:"),
      "PAM-vraag: 'Password: ' is ons eigen 'Wachtwoord'; een andere vraag (een code) niet")
klopt(bw.polkit_locale("nl", "en_US.UTF-8") == "nl_NL.UTF-8" and bw.polkit_locale("nl", "nl_BE.UTF-8") == "nl_BE.UTF-8"
      and bw.polkit_locale("en", "C.UTF-8") == "en_US.UTF-8" and bw.polkit_locale("de", "en_US.UTF-8") == "de_DE.UTF-8",
      "taal voor polkitd: die van BugOS (LANGUAGE gaat voor LANG), LANG zelf als die erbij past")

# =========================================================================== één verzoek (zonder venster) ===

antwoorden: list = []
ui = NepUI()
NepSessie.alle.clear()
af = bw.Afhandeling(bw.Verzoek("org.bugos.tijd", "", "", {}, "cookie-a", [1000]), NepSessie, antwoorden.append, ui, 1000)
af.begin()
klopt(ui.log == [("vraag", "Password: ", False)] and len(NepSessie.alle) == 1, "afhandeling: PAM vraagt -> het venster vraagt")
af.geef_wachtwoord(FOUT_WW)
klopt(antwoorden == [] and ("fout_wachtwoord", "") in ui.log and len(NepSessie.alle) == 2
      and NepSessie.alle[1].uid == 1000 and NepSessie.alle[1].cookie == "cookie-a",
      "afhandeling: fout wachtwoord -> melding en een nieuw gesprek met dezelfde gebruiker en cookie, nog geen antwoord")
af.geef_wachtwoord(GOED)
klopt(antwoorden == ["ok"] and ui.log[-1] == ("sluit",) and NepSessie.alle[1].antwoorden == 1,
      "afhandeling: goed wachtwoord -> precies één keer 'ok' en het venster dicht")
af.annuleer()
af.geef_wachtwoord(GOED)
klopt(antwoorden == ["ok"], "afhandeling: na het antwoord doen Annuleren en nog een wachtwoord niets meer")

antwoorden, ui = [], NepUI()
NepSessie.alle.clear()
af = bw.Afhandeling(bw.Verzoek("x", "", "", {}, "cookie-b", [1000, 1001]), NepSessie, antwoorden.append, ui, 1000)
af.begin()
af.kies_account(1001)
klopt(NepSessie.alle[0].geannuleerd and NepSessie.alle[1].uid == 1001 and antwoorden == []
      and not any(x[0] == "fout_wachtwoord" for x in ui.log),
      "afhandeling: een andere beheerder kiezen stopt het oude gesprek (zonder 'fout') en begint er een voor die uid")
af.annuleer()
klopt(antwoorden == ["geannuleerd"] and NepSessie.alle[1].geannuleerd and ui.log[-1] == ("sluit",),
      "afhandeling: Annuleren stopt het gesprek en antwoordt één keer 'geannuleerd'")

antwoorden, ui = [], NepUI()
NepSessie.alle.clear()
NepSessie.stil = True
af = bw.Afhandeling(bw.Verzoek("x", "", "", {}, "cookie-c", [1000]), NepSessie, antwoorden.append, ui, 1000)
af.begin()
NepSessie.stil = False
klopt(len(NepSessie.alle) == bw.Afhandeling.MAX_MISLUKT and ui.log == [("kan_niet",)] and antwoorden == [],
      f"afhandeling: PAM stopt steeds zonder vraag -> na {bw.Afhandeling.MAX_MISLUKT} keer 'kan niet' (geen eindeloze lus)")
af.annuleer()
klopt(antwoorden == ["geannuleerd"], "afhandeling: daarna kan Annuleren nog gewoon")

antwoorden, ui = [], NepUI()
NepSessie.alle.clear()
af = bw.Afhandeling(bw.Verzoek("x", "", "", {}, "cookie-d", [1000]), NepSessie, antwoorden.append, ui, 1000)
af.begin()
oud = NepSessie.alle[0]
oud.zend("show-error", "Je account is verlopen")
af.geef_wachtwoord(FOUT_WW)
klopt(("fout", "Je account is verlopen") in ui.log and ("fout_wachtwoord", "Je account is verlopen") in ui.log,
      "afhandeling: een fout van PAM zelf blijft staan (niet vervangen door 'klopt niet')")
oud.zend("completed", True)
oud.zend("request", "Password: ", False)
klopt(antwoorden == [] and ui.log.count(("vraag", "Password: ", False)) == 2,
      "afhandeling: signalen van een oud (al gestopt) gesprek tellen niet")
af.polkit_annuleert()
klopt(antwoorden == ["geannuleerd"] and NepSessie.alle[-1].geannuleerd, "afhandeling: polkitd trekt in -> 'geannuleerd'")

# B138: a finger or the password, whichever comes first. PAM waits 30 seconds for the finger before it asks for the
# password; a password that is typed meanwhile stops that wait (the reader is held for a moment, so PAM skips it).


def finger_request(**reader):
    """(request, window, answers, reader) with a PAM that waits for a finger first."""
    answers, window, FingerSession.reader = [], NepUI(), FakeReader(**reader)
    NepSessie.alle.clear()
    try:
        a = bw.Afhandeling(bw.Verzoek("x", "", "", {}, "cookie-f", [1000, 1001]), FingerSession, answers.append, window,
                           1000, FingerSession.reader)
    except TypeError:       # the version before B138 knows no reader
        a = bw.Afhandeling(bw.Verzoek("x", "", "", {}, "cookie-f", [1000, 1001]), FingerSession, answers.append, window,
                           1000)
    a.begin()
    return a, window, answers, FingerSession.reader


def kept(a) -> bool:
    """Is a typed password still somewhere in the request?"""
    return any(isinstance(x, str) and x in (GOED, FOUT_WW) for x in vars(a).values())


af, ui, antwoorden, reader = finger_request()
af.geef_wachtwoord(GOED)
klopt(antwoorden == ["ok"] and NepSessie.alle[0].geannuleerd and NepSessie.alle[0].antwoorden == 0
      and [x.antwoorden for x in NepSessie.alle[1:]] == [1] and reader.calls == ["claim", "release"] and not kept(af),
      f"finger or password: a password typed while PAM waits for a finger is checked at once "
      f"({antwoorden}, {reader.calls}, {len(NepSessie.alle)} conversations)")
af, ui, antwoorden, reader = finger_request()
af.geef_wachtwoord(FOUT_WW)
klopt(("fout_wachtwoord", "") in ui.log and antwoorden == [] and len(NepSessie.alle) == 3 and not reader.held
      and ui.log[-1] == ("info", "Place your finger on the reader") and not kept(af),
      f"finger or password: after a wrong password both can be used again ({ui.log[-2:]})")
if len(NepSessie.alle) == 3:
    NepSessie.alle[-1].zend("completed", True)
klopt(antwoorden == ["ok"], "finger or password: ... and then the finger is enough")
FingerSession.silent = True       # typed very fast: before PAM said anything
af, ui, antwoorden, reader = finger_request()
af.geef_wachtwoord(GOED)
klopt(antwoorden == [] and reader.calls == [] and kept(af), "finger or password: typed before PAM said anything: it waits")
FingerSession.silent = False
NepSessie.alle[0].initiate()
klopt(antwoorden == ["ok"] and reader.calls == ["claim", "release"] and not kept(af),
      f"finger or password: ... until PAM asks for a finger, and then it goes in ({reader.calls})")
af, ui, antwoorden, reader = finger_request(slow=True)
af.geef_wachtwoord(GOED)
klopt(kept(af) and len(NepSessie.alle) == 1, "finger or password: the password waits while the reader is not there yet")
af.annuleer()
if reader.finish:
    reader.finish()
klopt(antwoorden == ["geannuleerd"] and len(NepSessie.alle) == 1 and reader.calls == ["claim", "release"] and not kept(af),
      f"finger or password: Cancel meanwhile: no new conversation, the reader goes back, the password is gone "
      f"({reader.calls})")
af, ui, antwoorden, reader = finger_request(slow=True)
af.geef_wachtwoord(GOED)
af.kies_account(1001)
if reader.finish:
    reader.finish()
klopt([x.uid for x in NepSessie.alle] == [1000, 1001] and sum(x.antwoorden for x in NepSessie.alle) == 0 and not kept(af),
      "finger or password: another administrator chosen meanwhile: nobody gets the password that was typed")
af, ui, antwoorden, reader = finger_request(works=False)
af.geef_wachtwoord(GOED)
klopt(len(NepSessie.alle) == 2 and antwoorden == [] and ui.log[-1] == ("info", "Place your finger on the reader"),
      "finger or password: a reader that cannot be held: one new conversation, not an endless loop")
NepSessie.alle[-1].timed_out()
klopt(antwoorden == ["ok"] and not kept(af), "finger or password: ... and the password goes in as soon as PAM asks")
af, ui, antwoorden, reader = finger_request(works=False)
af.geef_wachtwoord(GOED)
NepSessie.alle[-1].timed_out("Verification code: ", True)
klopt(NepSessie.alle[-1].antwoorden == 0 and ui.log[-1] == ("vraag", "Verification code: ", True) and not kept(af),
      "finger or password: PAM asks for something else than a password: that never gets the password")
af, ui, antwoorden, reader = finger_request()
NepSessie.alle[0].timed_out()
af.geef_wachtwoord(GOED)
klopt(antwoorden == ["ok"] and "claim" not in reader.calls and len(NepSessie.alle) == 1,
      "finger or password: after PAM's own 30 seconds the same conversation takes the password")


# B139: a finger that did not match is no reason for a password that is wrong.
af, ui, antwoorden, reader = finger_request()
NepSessie.alle[0].zend("show-error", "Failed to match fingerprint")
NepSessie.alle[0].timed_out()
af.geef_wachtwoord(FOUT_WW)
klopt([x for x in ui.log if x[0] == "fout_wachtwoord"] == [("fout_wachtwoord", "")],
      f"finger or password: after another finger and then a wrong password: 'not right', not 'Failed to match fingerprint' "
      f"({[x for x in ui.log if x[0].startswith('fout')]})")

# B163: polkit's helper runs without a language, so PAM speaks English. fprintd and PAM have the same sentences in
# their own translations (.mo files, here made by hand).


def mo_file(domain: str, language: str, english: str, translated: str) -> None:
    import struct
    a, b = english.encode(), translated.encode()
    head = 7 * 4
    texts = head + 16
    p_ = TMP / "locale" / language / "LC_MESSAGES" / f"{domain}.mo"
    p_.parent.mkdir(parents=True, exist_ok=True)
    p_.write_bytes(struct.pack("<7I", 0x950412de, 0, 1, head, head + 8, 0, 0)
                   + struct.pack("<4I", len(a), texts, len(b), texts + len(a) + 1) + a + b"\0" + b + b"\0")


import gettext  # noqa: E402
swipe = "Swipe your right index finger across the fingerprint reader"
mo_file("fprintd", "nl", swipe, "Veeg met uw rechter wijsvinger over de lezer")
mo_file("Linux-PAM", "nl", "Your account has expired.", "Je account is verlopen.")
gettext._default_localedir = str(TMP / "locale")
af, ui, antwoorden, reader = finger_request()
for signal_, text in (("show-info", swipe), ("show-error", "Your account has expired."), ("show-info", "Something else")):
    NepSessie.alle[0].zend(signal_, text)
klopt(ui.log[1:] == [("info", "Veeg met uw rechter wijsvinger over de lezer"), ("fout", "Je account is verlopen."),
                     ("info", "Something else")],
      f"PAM's lines are in the language of BugOS, and as they are without a translation ({ui.log[1:]})")
# An empty line stays empty: the "translation" of "" is the header of the catalogue.
mo_file("fprintd", "nl", "", "Project-Id-Version: fprintd\nContent-Type: text/plain; charset=UTF-8\n")
gettext._translations.clear()
NepSessie.alle[0].zend("show-info", "")
klopt(ui.log[-1] == ("info", ""), f"an empty line of PAM stays empty ({ui.log[-1]})")

# De wachtrij: één tegelijk, MAX_WACHTEND erachter, de rest meteen 'nee'.
gestart = []
rij = bw.Wachtrij(gestart.append)
klopt(all(rij.voeg_toe(i) for i in range(1 + bw.MAX_WACHTEND)) and not rij.voeg_toe(99) and gestart == [0],
      f"wachtrij: één venster tegelijk, {bw.MAX_WACHTEND} wachtend, de volgende past niet meer")
klopt(rij.haal_weg(lambda i: i == 3) == 3 and rij.haal_weg(lambda i: i == 42) is None, "wachtrij: een wachtende eruit halen")
rij.klaar(7)
klopt(gestart == [0], "wachtrij: 'klaar' voor een verzoek dat niet open is, doet niets")
rij.klaar(0)
klopt(gestart == [0, 1] and rij.bezig == 1, "wachtrij: na het eerste komt het volgende")

# =========================================================================== het venster ===

NepSessie.alle.clear()
mensen = bw.accounts([1000], ik=1000, gebruiker=nep_gebruiker)
antwoorden = []
venster = bewaar(bv.WachtwoordVenster("De klok van deze computer veranderen", bw.uitleg("Instellingen", True), mensen,
                                      1000, "", "", [("Actie", "org.bugos.tijd")]))
af = bw.Afhandeling(bw.Verzoek("org.bugos.tijd", "", "", {}, "cookie-v", [1000]), NepSessie, antwoorden.append,
                    venster, 1000)
venster.toestaan.connect(af.geef_wachtwoord)
venster.annuleren.connect(af.annuleer)
venster.account_gekozen.connect(af.kies_account)
klopt(venster.veld.isEnabled() and not venster.ja.isEnabled(),
      "window: the password can be typed from the start (B138: PAM may wait for a finger first)")
venster.toon()
verwerk()
klopt(venster.veld.hasFocus(), "window: the field has the focus as soon as the window is there")
af.begin()
verwerk()
klopt(venster.isVisible() and venster.veld.isEnabled() and venster.veld.hasFocus()
      and venster.veld.echoMode() == QLineEdit.EchoMode.Password and venster.veld.placeholderText() == "Wachtwoord",
      "venster: na de vraag van PAM staat het veld aan, met de focus, en toont het bolletjes")
klopt(venster.windowFlags() & Qt.WindowType.WindowStaysOnTopHint and not venster.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint,
      "venster: boven alles, en geen knop 'maximaliseren' (een dialoog)")
QTest.keyClick(venster.veld, Qt.Key.Key_Return)
klopt(not venster.ja.isEnabled() and NepSessie.alle[0].antwoorden == 0, "venster: Enter met een leeg veld doet niets")
venster.veld.oog.click()
klopt(venster.veld.echoMode() == QLineEdit.EchoMode.Normal and venster.veld.oog.accessibleName() == "Wachtwoord verbergen"
      and venster.veld.oog.focusPolicy() == Qt.FocusPolicy.TabFocus,
      "venster: het oogje laat het wachtwoord zien, heeft een naam voor de schermlezer en is met Tab te bereiken")
venster.veld.oog.click()
QTest.keyClicks(venster.veld, FOUT_WW)
QTest.keyClick(venster.veld, Qt.Key.Key_Return)
verwerk()
klopt(venster.isVisible() and venster.veld.text() == "" and "klopt niet" in venster.regel.text()
      and venster.regel.isVisible() and venster.veld.isEnabled() and len(NepSessie.alle) == 2 and antwoorden == [],
      "venster: fout wachtwoord -> 'Dat wachtwoord klopt niet', leeg veld, opnieuw typen kan, nog geen antwoord")
gezien = alle_teksten(venster)
QTest.keyClicks(venster.veld, GOED)
gezien_tijdens = alle_teksten(venster)
klopt(venster.ja.isEnabled(), "venster: met iets in het veld kan Toestaan")
QTest.keyClick(venster.veld, Qt.Key.Key_Enter)
verwerk()
klopt(antwoorden == ["ok"] and not venster.isVisible() and NepSessie.alle[1].antwoorden == 1,
      "venster: goed wachtwoord + Enter -> precies één keer 'ok', het venster gaat dicht")
klopt(not any(GOED in x or FOUT_WW in x for x in gezien + gezien_tijdens + alle_teksten(venster)),
      "venster: het wachtwoord staat nergens (labels, knoppen, titel, tips, namen voor de schermlezer)")
klopt(venster.veld.text() == "", "venster: het veld is na Toestaan meteen leeg")


def nieuw_venster(accounts=None, gekozen=1000, opdracht="", systeem_zin="", details=None, sessie=NepSessie):
    """Een venster met een Afhandeling en NepSessie, zoals de agent ze maakt. Geeft (venster, afhandeling, antwoorden)."""
    accounts = accounts or bw.accounts([1000], ik=1000, gebruiker=nep_gebruiker)
    antw: list = []
    # Details zoals de agent ze altijd geeft (minstens de actie): dan staat de knop Details er ook.
    v_ = bewaar(bv.WachtwoordVenster("Kop", "Uitleg", accounts, gekozen, systeem_zin, opdracht,
                                     details or [("Actie", "org.bugos.proef")]))
    a_ = bw.Afhandeling(bw.Verzoek("x", "", "", {}, "cookie", [a.uid for a in accounts]), sessie, antw.append, v_,
                        gekozen, *([sessie.reader] if sessie is FingerSession and hasattr(ag, "Reader") else []))
    v_.toestaan.connect(a_.geef_wachtwoord)
    v_.annuleren.connect(a_.annuleer)
    v_.account_gekozen.connect(a_.kies_account)
    v_.toon()
    a_.begin()
    verwerk()
    return v_, a_, antw


for naam, doe in (("Annuleren", lambda w: w.nee.click()), ("Esc", lambda w: QTest.keyClick(w.veld, Qt.Key.Key_Escape)),
                  ("het kruisje", lambda w: w.close())):
    NepSessie.alle.clear()
    w, a, antw = nieuw_venster()
    doe(w)
    verwerk()
    w.reject()      # nog een keer (dubbelklik, Esc na het kruisje): mag geen tweede antwoord geven
    verwerk()
    klopt(antw == ["geannuleerd"] and NepSessie.alle[0].geannuleerd and not w.isVisible(),
          f"venster: {naam} -> het PAM-gesprek stopt en precies één keer 'geannuleerd'")

# B138 in the window: PAM waits for a finger, and you are typing. Its question later changes nothing under your hands.
FingerSession.reader = FakeReader()
w, a, antw = nieuw_venster(sessie=FingerSession)
klopt(w.veld.isEnabled() and "Place your finger" in w.regel.text(),
      f"window: PAM waits for a finger: its line is there, and the password can be typed ({w.regel.text()!r})")
QTest.keyClicks(w.veld, GOED[:5])
w.details_knop.setFocus()
NepSessie.alle[-1].timed_out()
verwerk()
klopt(w.veld.text() == GOED[:5] and w.details_knop.hasFocus(),
      "window: PAM asks at last: what you typed stays, and the focus stays where you put it")
NepSessie.alle[-1].zend("request", "Verification code: ", True)
klopt(w.veld.text() == "" and w.veld.echoMode() == QLineEdit.EchoMode.Normal,
      "window: another question, one that shows what you type: the password that was typed goes first")
w.nee.click()
verwerk()
FingerSession.reader = FakeReader()
w, a, antw = nieuw_venster(sessie=FingerSession)
QTest.keyClicks(w.veld, GOED)
QTest.keyClick(w.veld, Qt.Key.Key_Return)
verwerk()
klopt(antw == ["ok"] and not w.isVisible(), f"window: password + Enter while PAM waits for a finger: allowed at once ({antw})")

# B139: the new conversation asks for the finger again at once. 'Not right' has to stay long enough to read it: until you
# type, or five seconds.
FingerSession.reader = FakeReader()
klopt(getattr(bv.WachtwoordVenster, "ERROR_MS", 0) == 5000, "window: an error can be read for five seconds")
bv.WachtwoordVenster.ERROR_MS = 400
w, a, antw = nieuw_venster(sessie=FingerSession)
for typing in (True, False):
    QTest.keyClicks(w.veld, FOUT_WW)
    QTest.keyClick(w.veld, Qt.Key.Key_Return)
    verwerk(50)
    at_first, in_red = w.regel.text(), bugos_ui.K["fout"] in w.regel.styleSheet()
    if typing:
        QTest.keyClicks(w.veld, "p")
        later_on = w.regel.text()
        w.veld.clear()
    else:
        verwerk(500)
        later_on = w.regel.text()
    klopt("klopt niet" in at_first and in_red and later_on == "Place your finger on the reader",
          f"window: 'not right' stays until {'you type' if typing else 'some seconds have passed'}, then the line about the "
          f"finger ({at_first!r}, {later_on!r})")
QTest.keyClicks(w.veld, FOUT_WW)
QTest.keyClick(w.veld, Qt.Key.Key_Return)
verwerk(50)
NepSessie.alle[-1].timed_out()
klopt("klopt niet" in w.regel.text() and w.veld.isEnabled(), "window: PAM's question does not take 'not right' away either")
w.nee.click()
verwerk()
bv.WachtwoordVenster.ERROR_MS = 5000

# Geen beheerder: kies er een. Wisselen stopt het oude gesprek en begint er een voor die gebruiker.
NepSessie.alle.clear()
drie = bw.accounts([1002, 1001, 0], ik=1000, gebruiker=nep_gebruiker)
w, a, antw = nieuw_venster(drie, gekozen=drie[0].uid)
klopt(w.wie.combo is not None and w.wie.combo.count() == 3 and w.wie.combo.currentText() == "Anne"
      and w.wie.combo.itemText(2) == "Beheerder (root)" and w.wie.combo.accessibleName() == "Wie geeft toestemming",
      "venster: drie beheerders -> een keuzelijstje (op naam, root achteraan) met een naam voor de schermlezer")
w.wie.combo.setCurrentIndex(1)
verwerk()
klopt(NepSessie.alle[0].geannuleerd and NepSessie.alle[-1].uid == 1002 and antw == [] and w.veld.isEnabled()
      and w.regel.text() == "", "venster: een andere beheerder kiezen -> nieuw PAM-gesprek voor die gebruiker")
w.veld.setText("x")      # (Toestaan doet alleen mee met iets in het veld)
volgorde = []
f = w.wie.combo
for _ in range(6):
    volgorde.append(f)
    f = f.nextInFocusChain()
    # Zoals Tab: alleen wat zichtbaar en aan is en met Tab bereikbaar (TabFocus).
    while f is not None and (not f.isVisible() or not f.isEnabled()
                             or not f.focusPolicy().value & Qt.FocusPolicy.TabFocus.value):
        f = f.nextInFocusChain()
klopt(volgorde[:6] == [w.wie.combo, w.veld, w.veld.oog, w.details_knop, w.nee, w.ja],
      "venster: Tab gaat van het account naar het veld, het oogje, Details, Annuleren en Toestaan")
w.veld.clear()
w.nee.click()
verwerk()

# Caps Lock: het lampje (nep-/sys), en zonder lampje de gok (hoofdletter zonder Shift).
NepSessie.alle.clear()
(LAMP / "brightness").write_text("1\n")
w, a, antw = nieuw_venster()
w._caps_bijwerken(-1)
klopt("Caps Lock" in w.regel.text() and w.regel.isVisible() and bugos_ui.K["let_op"] in w.regel.styleSheet(),
      "venster: Caps Lock-lampje aan -> 'Hoofdletters staan aan (Caps Lock).' in de let-op-kleur")
(LAMP / "brightness").write_text("0\n")
w._caps_bijwerken(-1)
klopt(w.regel.text() == "" and not w.regel.isVisible(), "venster: lampje uit -> de regel weg")
shutil.rmtree(LAMP)
QTest.keyClicks(w.veld, "A")
klopt("Caps Lock" in w.regel.text(), "venster: zonder lampje: een hoofdletter zonder Shift -> Caps Lock-melding")
w.veld.clear()
QTest.keyClicks(w.veld, "a")
klopt("Caps Lock" not in w.regel.text(), "venster: daarna een kleine letter zonder Shift -> melding weg")
# Tekst van buiten (PAM, polkitd, een .desktop-naam) blijft gewone tekst.
w.toon_info("<b>Leg je vinger op de lezer</b>")
klopt(w.regel.text().startswith("<b>Leg je vinger") and w.regel.textFormat() == Qt.TextFormat.PlainText,
      "venster: tekst van PAM wordt nooit opmaak ('<b>' blijft '<b>')")
w.bezig(True)
klopt(not w.veld.isEnabled() and not w.ja.isEnabled() and "Even controleren" in w.regel.text()
      and not w.details_knop.hasFocus(),
      "venster: tijdens het controleren staat het veld uit, 'Even controleren…', en de focus springt niet naar Details")
w.toon_vraag("Verification code:", True)
klopt(w.veld.isEnabled() and w.veld.placeholderText() == "Verification code:" and not w.veld.oog.isVisibleTo(w)
      and w.veld.echoMode() == QLineEdit.EchoMode.Normal and "controleren" not in w.regel.text(),
      "venster: een andere vraag van PAM (een code, echo aan) staat letterlijk in het veld, zonder oogje")
w.kan_niet()
klopt(not w.veld.isEnabled() and not w.ja.isEnabled() and "kan nu niet" in w.regel.text() and w.nee.isEnabled(),
      "venster: 'kan niet' -> alleen Annuleren")
# Licht/donker live: de meldingsregel en de kaders volgen (bugos_ui.zet_thema).
licht_fout = bugos_ui.K["fout"]
bugos_ui.zet_thema(True, app)
verwerk()
klopt(bugos_ui.K["fout"] != licht_fout and bugos_ui.K["fout"] in w.regel.styleSheet()
      and bugos_ui.K["knop"] in w.details.styleSheet(),
      "venster: licht/donker live: de foutkleur en de kaders volgen het thema")
bugos_ui.zet_thema(False, app)
w.nee.click()
verwerk()

# pkexec: het programma zichtbaar, en Details dicht tot je erom vraagt.
NepSessie.alle.clear()
w, a, antw = nieuw_venster(opdracht="systemctl restart cups", details=[("Actie", bw.PKEXEC_ACTIE)])
klopt(w.opdracht.isVisibleTo(w) and w.opdracht.text() == "Programma: systemctl restart cups"
      and w.opdracht.textFormat() == Qt.TextFormat.PlainText and not w.details.isVisibleTo(w),
      "venster: bij pkexec staat het programma zichtbaar ('Programma: systemctl restart cups'), Details dicht")
hoog = w.height()
w.details_knop.click()
verwerk()
klopt(w.details.isVisibleTo(w) and "org.freedesktop.policykit.exec" in w.details.text() and w.height() > hoog,
      "venster: Details klapt open (en het venster groeit mee)")
w.nee.click()
verwerk()

# =========================================================================== de agent (D-Bus-deel), met nep-aanroepen ===

NepSessie.alle.clear()
vensters_gemaakt: list = []


def maker(verzoek, app_, mensen_):
    v_ = bewaar(ag.Agent._echt_venster(verzoek, app_, mensen_))
    vensters_gemaakt.append(v_)
    return v_


aut = NepAutoriteit(":1.5")
agent = ag.Agent(None, NepGLib, None, None, autoriteit=aut, subject=NepSubject(), sessie_maker=NepSessie,
                 venster_maker=maker, accounts=lambda uids: bw.accounts(uids, ik=1000, gebruiker=nep_gebruiker))
agent.polkit_eigenaar = ":1.5"
aut.connect("notify::owner", agent._polkit_veranderd)   # (doet start() normaal; die bouwt hier geen D-Bus-object)
vreemd = NepAanroep()
agent._methode(None, ":1.66", ag.PAD, "x", "BeginAuthentication", begin_params("cookie-1", uids=[1000]), vreemd)
klopt(vreemd.antwoorden == [bw.GEWEIGERD] and not vensters_gemaakt, "agent: een aanroep die niet van polkitd komt: geweigerd, geen venster")
een = NepAanroep()
agent._methode(None, ":1.5", ag.PAD, "x", "BeginAuthentication", begin_params("cookie-1", uids=[1000]), een)
klopt(len(vensters_gemaakt) == 1 and een.antwoorden == [] and vensters_gemaakt[0].kop.text() == "De klok van deze computer veranderen",
      "agent: BeginAuthentication van polkitd -> een venster, met de reden in gewone woorden")
twee, drie_ = NepAanroep(), NepAanroep()
agent._methode(None, ":1.5", ag.PAD, "x", "BeginAuthentication", begin_params("cookie-2", uids=[1000]), twee)
agent._methode(None, ":1.5", ag.PAD, "x", "BeginAuthentication", begin_params("cookie-3", uids=[1000]), drie_)
klopt(len(vensters_gemaakt) == 1, "agent: een tweede en derde verzoek wachten (één venster tegelijk)")
nul = NepAanroep()
agent._methode(None, ":1.5", ag.PAD, "x", "CancelAuthentication", NepParams("cookie-2"), nul)
klopt(twee.antwoorden == [bw.GEANNULEERD] and nul.antwoorden == ["ok"] and len(vensters_gemaakt) == 1,
      "agent: polkitd trekt een wachtend verzoek in -> dat krijgt 'geannuleerd', het open venster blijft")
onbekend_ = NepAanroep()
agent._methode(None, ":1.5", ag.PAD, "x", "CancelAuthentication", NepParams("bestaat-niet"), onbekend_)
klopt(onbekend_.antwoorden == ["ok"], "agent: intrekken van een onbekende cookie: gewoon 'ok', niets kapot")
QTest.keyClicks(vensters_gemaakt[0].veld, GOED)
QTest.keyClick(vensters_gemaakt[0].veld, Qt.Key.Key_Return)
verwerk(50)
klopt(een.antwoorden == ["ok"] and len(vensters_gemaakt) == 2 and drie_.antwoorden == [],
      "agent: na het eerste antwoord ('ok') komt pas het volgende venster")
agent._methode(None, ":1.5", ag.PAD, "x", "CancelAuthentication", NepParams("cookie-3"), NepAanroep())
verwerk(50)
klopt(drie_.antwoorden == [bw.GEANNULEERD] and not vensters_gemaakt[1].isVisible(),
      "agent: polkitd trekt het open verzoek in -> venster dicht, 'geannuleerd'")
vol = [NepAanroep() for _ in range(bw.MAX_WACHTEND + 2)]
for i, aanroep in enumerate(vol):
    agent._methode(None, ":1.5", ag.PAD, "x", "BeginAuthentication", begin_params(f"vol-{i}", uids=[1000]), aanroep)
klopt([x.antwoorden for x in vol[:-1]] == [[]] * (bw.MAX_WACHTEND + 1) and vol[-1].antwoorden == [bw.GEANNULEERD],
      f"agent: meer dan {bw.MAX_WACHTEND} wachtend -> het volgende meteen 'geannuleerd' (geen stapel vensters)")
aut.wissel("")
verwerk(50)
klopt(all(x.antwoorden == [bw.GEANNULEERD] for x in vol[:-1]) and not agent.aangemeld,
      "agent: polkitd weg -> open en wachtende verzoeken vervallen ('geannuleerd')")
aut.wissel(":1.77")
verwerk(50)
klopt(len(aut.aanmeldingen) == 1 and agent.aangemeld and aut.aanmeldingen[0][2] == ag.PAD,
      "agent: een nieuwe polkitd -> opnieuw aanmelden")
niemand = NepAanroep()
agent._methode(None, ":1.77", ag.PAD, "x", "BeginAuthentication", begin_params("cookie-n", uids=[]), niemand)
klopt(niemand.antwoorden == [bw.GEWEIGERD], "agent: niemand mag toestemming geven -> geweigerd")
onbekende_uid = NepAanroep()
agent._methode(None, ":1.77", ag.PAD, "x", "BeginAuthentication", begin_params("cookie-u", uids=[4242]), onbekende_uid)
verwerk(50)
klopt(onbekende_uid.antwoorden == [bw.GEWEIGERD], "agent: alleen onbekende accounts -> geweigerd (en de rij loopt door)")
kapot = NepAanroep()
agent._methode(None, ":1.77", ag.PAD, "x", "BeginAuthentication", NepParams("te", "weinig"), kapot)
klopt(kapot.antwoorden == [bw.GEWEIGERD], "agent: een fout in onze eigen code -> toch één antwoord (pkexec blijft niet hangen)")
# Kan het venster niet open (een fout in onze eigen code), dan: 'geweigerd', het PAM-gesprek gestopt (de helper
# wacht anders op een wachtwoord dat nooit komt), en het volgende verzoek kan gewoon.
NepSessie.alle.clear()


def kapotte_maker(verzoek, app_, mensen_):
    v_ = maker(verzoek, app_, mensen_)

    def toon():
        raise RuntimeError("proef: het venster kan niet open")
    v_.toon = toon
    return v_


agent2 = ag.Agent(None, NepGLib, None, None, autoriteit=NepAutoriteit(":1.5"), subject=NepSubject(),
                  sessie_maker=NepSessie, venster_maker=kapotte_maker,
                  accounts=lambda uids: bw.accounts(uids, ik=1000, gebruiker=nep_gebruiker))
agent2.polkit_eigenaar = ":1.5"
k1 = NepAanroep()
agent2._methode(None, ":1.5", ag.PAD, "x", "BeginAuthentication", begin_params("kapot-1", uids=[1000]), k1)
verwerk(50)
klopt(k1.antwoorden == [bw.GEWEIGERD] and NepSessie.alle and NepSessie.alle[-1].geannuleerd
      and not vensters_gemaakt[-1].isVisible() and agent2.lopend is None and agent2.wachtrij.bezig is None,
      "agent: kan het venster niet open, dan één keer 'geweigerd', het PAM-gesprek stopt en de rij loopt door")
aut.fout = NepFout("An authentication agent already exists for the given subject")
klopt(agent._aanmelden(pogingen=1) is False and agent.code == 0,
      "agent: er is al een ander venster voor deze sessie -> stoppen zonder fout (systemd start niet steeds opnieuw)")
aut.fout = NepFout("Permission denied")
klopt(agent._aanmelden(pogingen=1) is False and agent.code == 1, "agent: een andere fout bij aanmelden -> code 1 (vangnet)")
aut.fout = None
log = "".join(FOUTUIT.alles)
klopt("cookie-1" not in log and "vol-0" not in log and "bugos-wachtwoord: org.bugos.tijd: ok" in log,
      "agent: het logboek noemt actie en uitkomst, nooit de cookie")

# =========================================================================== de echte D-Bus-code, op een eigen bus ===

try:
    _gio, _glib, _polkit, _pa = ag.gi_laden()
    GI = True
except (ImportError, ValueError) as e:
    GI = False
    print(f"LET OP  PyGObject of de polkit-typelib ontbreekt hier ({e}): de proef op een eigen D-Bus slaat over")
if GI:
    # Het einde van de sessie (SIGTERM) komt via de GLib-lus binnen (vang_signaal), zodat de agent netjes kan
    # annuleren en afmelden. Hier met SIGUSR1: als de bron niet werkt, stopt dan alleen deze proef zichtbaar.
    import signal as _signal
    _sig_gezien: list = []
    ag.vang_signaal(_glib, _signal.SIGUSR1, lambda *_a: (_sig_gezien.append(True), False)[1])
    QTimer.singleShot(30, lambda: os.kill(os.getpid(), _signal.SIGUSR1))
    klopt(wacht_tot(lambda: _sig_gezien, 3000), "signalen: een signaal (zoals SIGTERM aan het eind van de sessie) "
          "komt via de GLib-lus bij de agent binnen")
if GI and shutil.which("dbus-daemon"):
    Gio, GLib = _gio, _glib
    lus = app.eventDispatcher().metaObject().className()
    klopt("Glib" in lus, f"Qt draait hier met de GLib-lus ({lus}): de aanroepen van polkitd komen binnen")
    bus_conf = TMP / "bus.conf"
    bus_conf.write_text(
        '<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" '
        '"http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd"><busconfig><type>session</type>'
        f'<listen>unix:path={TMP}/bus</listen><auth>EXTERNAL</auth><policy context="default">'
        # Zoals de gewone sessiebus: alles mag versturen, ontvangen (eavesdrop="true" zonder meer) en elke naam nemen.
        '<allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>')
    daemon = subprocess.Popen(["dbus-daemon", f"--config-file={bus_conf}", "--nofork", "--print-address=1"],
                              stdout=subprocess.PIPE, text=True)
    adres = daemon.stdout.readline().strip()
    try:
        def verbind():
            return Gio.DBusConnection.new_for_address_sync(
                adres, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None, None)

        agent_bus, polkitd, vreemde = verbind(), verbind(), verbind()
        polkitd.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                          GLib.Variant("(su)", (ag.POLKIT_NAAM, 4)), None, Gio.DBusCallFlags.NONE, 2000, None)
        echte_aut = NepAutoriteit(polkitd.get_unique_name())
        NepSessie.alle.clear()
        dbus_agent = ag.Agent(Gio, GLib, _polkit, _pa, bus=agent_bus, autoriteit=echte_aut, subject=NepSubject(),
                              sessie_maker=NepSessie)
        klopt(dbus_agent.start() and echte_aut.aanmeldingen == [(dbus_agent.subject, bw.polkit_locale(), ag.PAD)]
              and dbus_agent.polkit_eigenaar == polkitd.get_unique_name(),
              f"D-Bus: het object staat op de bus en is aangemeld in de taal van BugOS ({bw.polkit_locale()})")

        def bel(verbinding, methode, waarden, uitslag):
            """Roep de agent aan zoals polkitd dat doet; de uitslag ('ok' of de foutnaam) komt in de lijst."""
            def klaar(bron, res, _data=None):
                try:
                    bron.call_finish(res)
                    uitslag.append("ok")
                except GLib.Error as e:
                    uitslag.append(Gio.DBusError.get_remote_error(e) or e.message)
            verbinding.call(agent_bus.get_unique_name(), ag.PAD, "org.freedesktop.PolicyKit1.AuthenticationAgent",
                            methode, waarden, None, Gio.DBusCallFlags.NONE, 15000, None, klaar, None)

        def begin(cookie, actie="org.bugos.android"):
            return GLib.Variant("(sssa{ss}sa(sa{sv}))", (
                actie, "Typ je wachtwoord", "", {"polkit.subject-pid": "4100", "polkit.caller-pid": "4101"}, cookie,
                [("unix-user", {"uid": GLib.Variant("u", UID)})]))

        uit_vreemd: list = []
        bel(vreemde, "BeginAuthentication", begin("d-0"), uit_vreemd)
        klopt(wacht_tot(lambda: uit_vreemd) and uit_vreemd == [bw.GEWEIGERD] and dbus_agent.lopend is None,
              f"D-Bus: een andere afzender dan polkitd -> {uit_vreemd}, geen venster")
        uit1: list = []
        bel(polkitd, "BeginAuthentication", begin("d-1"), uit1)
        klopt(wacht_tot(lambda: dbus_agent.lopend is not None and dbus_agent.lopend.venster.veld.isEnabled()),
              "D-Bus: BeginAuthentication van polkitd -> het venster staat open en vraagt het wachtwoord")
        venster1 = dbus_agent.lopend.venster
        klopt(venster1.kop.text() == "Android-apps klaarzetten of verwijderen" and "'Instellingen' vraagt dit" in venster1.sub.text(),
              f"D-Bus: kop en uitleg in gewone woorden ({venster1.sub.text()!r})")
        uit2: list = []
        bel(polkitd, "BeginAuthentication", begin("d-2"), uit2)
        verwerk(200)
        klopt(dbus_agent.lopend.venster is venster1 and len(dbus_agent.wachtrij.wachtend) == 1 and not uit2,
              "D-Bus: een tweede verzoek tegelijk wacht achter het eerste")
        QTest.keyClicks(venster1.veld, GOED)
        QTest.keyClick(venster1.veld, Qt.Key.Key_Return)
        klopt(wacht_tot(lambda: uit1) and uit1 == ["ok"], f"D-Bus: goed wachtwoord -> BeginAuthentication klaar ({uit1})")
        klopt(wacht_tot(lambda: dbus_agent.lopend is not None and dbus_agent.lopend.venster is not venster1),
              "D-Bus: daarna komt het venster van het tweede verzoek")
        uit_c: list = []
        bel(polkitd, "CancelAuthentication", GLib.Variant("(s)", ("d-2",)), uit_c)
        klopt(wacht_tot(lambda: uit2 and uit_c) and uit2 == [bw.GEANNULEERD] and uit_c == ["ok"]
              and dbus_agent.lopend is None,
              f"D-Bus: CancelAuthentication van polkitd -> het open verzoek 'geannuleerd' ({uit2}), venster dicht")
        uit3: list = []
        bel(polkitd, "BeginAuthentication", begin("d-3", bw.PKEXEC_ACTIE), uit3)
        klopt(wacht_tot(lambda: dbus_agent.lopend is not None and dbus_agent.lopend.venster.veld.isEnabled()),
              "D-Bus: een derde verzoek (pkexec)")
        dbus_agent.lopend.venster.nee.click()
        klopt(wacht_tot(lambda: uit3) and uit3 == [bw.GEANNULEERD],
              f"D-Bus: Annuleren -> {uit3} (pkexec stopt dan met 126, 'je klikte Annuleren')")
        # B138: the reader for real: fprintd's calls on the bus. The helper that just stopped can have it for a moment
        # longer (AlreadyInUse): try again. Everything that was claimed goes back, also when the answer comes too late.
        fprintd_calls: list = []
        busy, waiting = [2], []

        def fprintd(_bus, _sender, path, _interface, method, params, call):
            fprintd_calls.append((path.rsplit("/", 1)[1], method) + tuple(params.unpack()))
            if method == "GetDevices":
                call.return_value(GLib.Variant("(ao)", (["/net/reactivated/Fprint/Device/0",
                                                         "/net/reactivated/Fprint/Device/1"],)))
            elif method == "Claim" and path.endswith("/1"):
                call.return_dbus_error("net.reactivated.Fprint.Error.Internal", "broken")
            elif method == "Claim" and busy[0]:
                busy[0] -= 1        # (None: see below)
                call.return_dbus_error("net.reactivated.Fprint.Error.AlreadyInUse", "in use")
            elif method == "Claim" and busy[0] is None:
                waiting.append(call)           # the reader takes a moment to open
            else:
                call.return_value(None)

        fprint_bus = verbind()
        fprint_bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                             GLib.Variant("(su)", ("net.reactivated.Fprint", 4)), None, Gio.DBusCallFlags.NONE, 2000, None)
        interfaces = Gio.DBusNodeInfo.new_for_xml(
            "<node><interface name='net.reactivated.Fprint.Manager'><method name='GetDevices'>"
            "<arg type='ao' direction='out'/></method></interface><interface name='net.reactivated.Fprint.Device'>"
            "<method name='Claim'><arg type='s' direction='in'/></method><method name='Release'/></interface></node>"
        ).interfaces
        put = getattr(fprint_bus, "register_object_with_closures2", None) or fprint_bus.register_object
        put("/net/reactivated/Fprint/Manager", interfaces[0], fprintd, None, None)
        for number in "01":
            put(f"/net/reactivated/Fprint/Device/{number}", interfaces[1], fprintd, None, None)
        settled: list = []
        reader = ag.Reader(Gio, GLib, agent_bus)
        reader.claim(lambda: settled.append(True))
        klopt(wacht_tot(lambda: settled) and fprintd_calls[:4] == [("Manager", "GetDevices"), ("0", "Claim", "")] +
              [("0", "Claim", "")] * 2 and ("1", "Claim", "") in fprintd_calls,
              f"D-Bus: the reader is claimed as this user, again while the old helper still has it ({fprintd_calls})")
        fprintd_calls.clear()
        reader.release()
        klopt(wacht_tot(lambda: ("0", "Release") in fprintd_calls), f"D-Bus: and it is given back ({fprintd_calls})")
        fprintd_calls.clear()
        settled.clear()
        busy[0] = None
        reader.claim(lambda: settled.append(True))
        wacht_tot(lambda: waiting)
        reader.release()       # Cancel, while the reader is still opening
        for call in waiting:
            call.return_value(None)
        klopt(wacht_tot(lambda: ("0", "Release") in fprintd_calls) and not settled and ("1", "Claim", "") not in fprintd_calls,
              f"D-Bus: a reader that is claimed after Cancel goes back at once ({fprintd_calls})")
        klopt(isinstance(dbus_agent.reader, ag.Reader), "agent: every request can use the reader")
        fprint_bus.close_sync(None)
        dbus_agent.afmelden()
        uit4: list = []
        bel(polkitd, "BeginAuthentication", begin("d-4"), uit4)
        klopt(wacht_tot(lambda: uit4) and uit4 and uit4[0] != "ok" and len(echte_aut.afmeldingen) == 1,
              f"D-Bus: na afmelden staat het object niet meer op de bus ({uit4})")
        log = "".join(FOUTUIT.alles)
        klopt(not any(c in log for c in ("d-1", "d-2", "d-3")), "D-Bus: geen cookie in het logboek")
        for verbinding in (agent_bus, polkitd, vreemde):
            verbinding.close_sync(None)
    except Exception as e:  # noqa: BLE001  (dan de rest van de test toch nog draaien)
        import traceback
        traceback.print_exc()
        klopt(False, f"D-Bus: de proef op een eigen bus liep vast ({type(e).__name__}: {e})")
    finally:
        daemon.terminate()
        daemon.wait(5)
elif GI:
    print("LET OP  dbus-daemon ontbreekt: de proef op een eigen D-Bus slaat over")

# =========================================================================== de bedrading ===

dropin = (ROOT / "system_files/usr/lib/systemd/user/plasma-polkit-agent.service.d/50-bugos-wachtwoord.conf").read_text()
klopt(re.search(r"^Type=exec$", dropin, re.M) and re.search(r"^ExecStart=$", dropin, re.M)
      and re.search(r"^ExecStart=/usr/libexec/bugos-wachtwoord-of-kde$", dropin, re.M)
      and re.search(r"^LimitCORE=0$", dropin, re.M) and not re.search(r"^NoNewPrivileges", dropin, re.M)
      and dropin.index("ExecStart=\n") < dropin.index("ExecStart=/usr"),
      "drop-in: Type=exec, ExecStart= leeg en dan ons programma, LimitCORE=0, geen NoNewPrivileges (de helper is setuid)")
bouw = (ROOT / "build_files/build.sh").read_text(encoding="utf-8")
klopt(re.search(r"^chmod 0755 .*/usr/libexec/bugos-\*", bouw, re.M) is not None
      and all(os.access(LIBEXEC / n, os.X_OK) for n in ("bugos-wachtwoord", "bugos-wachtwoord-of-kde")),
      "bouw: de twee programma's zijn uitvoerbaar (in git, en build.sh doet chmod 0755 /usr/libexec/bugos-*)")
_zelf = re.search(r"^[^#\n]*/usr/libexec/bugos-wachtwoord --zelftest$", bouw, re.M)
klopt(_zelf is not None and bouw.index("dnf5 install") < _zelf.start() < bouw.index("# 3. BugOS is een eigen systeem"),
      "bouw: build.sh draait de zelftest na het installeren van de pakketten (PySide6) en stopt de bouw als die faalt")
werk = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
klopt("python3 tools/test_wachtwoord.py" in werk and "gir1.2-polkit-1.0" in werk,
      "build.yml: draait deze test, met de polkit-typelib erbij")
bureau = (ROOT / "system_files/usr/share/applications/bugos-wachtwoord.desktop").read_text(encoding="utf-8")
klopt("NoDisplay=true" in bureau and "Exec=/usr/libexec/bugos-wachtwoord\n" in bureau and "Name[nl]=Wachtwoordvenster" in bureau,
      "starter: bugos-wachtwoord.desktop (niet in het startmenu) geeft het venster naam en pictogram")
if shutil.which("desktop-file-validate"):
    r = subprocess.run(["desktop-file-validate", str(ROOT / "system_files/usr/share/applications/bugos-wachtwoord.desktop")],
                       capture_output=True, text=True)
    klopt(r.returncode == 0 and not [x for x in (r.stdout + r.stderr).splitlines() if "hint" not in x.lower()],
          f"starter: desktop-file-validate keurt hem goed {r.stdout.strip()} {r.stderr.strip()}")
if shutil.which("shellcheck"):
    r = subprocess.run(["shellcheck", "-x", "system_files/usr/libexec/bugos-wachtwoord-of-kde"], cwd=ROOT,
                       capture_output=True, text=True)
    klopt(r.returncode == 0, f"vangnet: shellcheck vindt niets {r.stdout.strip()[:300]}")
r = subprocess.run([sys.executable, "-m", "py_compile", str(LIBEXEC / "bugos-wachtwoord")], capture_output=True, text=True)
klopt(r.returncode == 0, f"programma: /usr/libexec/bugos-wachtwoord is geldige Python {r.stderr.strip()}")

# Het vangnet met nep-programma's: drie starts binnen twee minuten het BugOS-venster, de vierde KDE (plus noodstand).
NEP = TMP / "nep"
NEP.mkdir()
for naam, tekst in (("bugos", "BUGOS"), ("kde", "KDE"), ("notify-send", "")):
    p = NEP / naam
    p.write_text(f"#!/bin/sh\necho {tekst}\n" if tekst else "#!/bin/sh\nexit 0\n")
    p.chmod(0o755)
RUN = TMP / "run"
RUN.mkdir()


def vangnet(**extra) -> str:
    env = dict(os.environ, XDG_RUNTIME_DIR=str(RUN), BUGOS_WACHTWOORD_BIN=str(NEP / "bugos"),
               BUGOS_KDE_AGENT_BIN=str(NEP / "kde"), BUGOS_WACHTWOORD_SYSTEEM=str(TMP / "systeemkeuze"),
               PATH=f"{NEP}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    env.update(extra)
    r = subprocess.run(["bash", str(LIBEXEC / "bugos-wachtwoord-of-kde")], env=env, capture_output=True, text=True,
                       timeout=30)
    return r.stdout.strip()


starts = [vangnet() for _ in range(4)]
klopt(starts == ["BUGOS", "BUGOS", "BUGOS", "KDE"] and (RUN / "bugos-wachtwoord-noodstand").exists(),
      f"vangnet: drie starts het BugOS-venster, de vierde (steeds vastgelopen) dat van KDE en de noodstand ({starts})")
klopt(vangnet() == "KDE", "vangnet: in de noodstand blijft het de rest van de sessie KDE")
(RUN / "bugos-wachtwoord-noodstand").unlink()
(RUN / "bugos-wachtwoord-starts").write_text(f"{int(time.time()) - 500}\n{int(time.time()) - 400}\nrommel\n\n"
                                             f"{int(time.time()) - 300}\n")
klopt(vangnet() == "BUGOS", "vangnet: oude starts (langer dan twee minuten geleden) en rommel tellen niet mee")
(TMP / "thuis/.config/bugos").mkdir(parents=True, exist_ok=True)
(TMP / "thuis/.config/bugos/wachtwoordvenster").write_text(" KDE \n")
klopt(vangnet() == "KDE", "vangnet: 'kde' in ~/.config/bugos/wachtwoordvenster -> altijd het venster van KDE")
(TMP / "thuis/.config/bugos/wachtwoordvenster").unlink()
(TMP / "systeemkeuze").write_text("kde\n")
klopt(vangnet() == "KDE", "vangnet: 'kde' in /etc/bugos/wachtwoordvenster -> voor de hele computer dat van KDE")
(TMP / "systeemkeuze").unlink()
klopt(vangnet(BUGOS_WACHTWOORD_BIN=str(NEP / "bestaat-niet")) == "KDE",
      "vangnet: ontbreekt het BugOS-venster, dan meteen dat van KDE")

# Het programma zelf: --zelftest, en het venster van KDE als PyGObject ontbreekt of Qt geen GLib-lus heeft.
PROG = [sys.executable, str(LIBEXEC / "bugos-wachtwoord")]
basis_env = dict(os.environ, PYTHONPATH=str(PY), BUGOS_KDE_AGENT_BIN=str(NEP / "kde"), QT_QPA_PLATFORM="offscreen")
if GI:
    r = subprocess.run(PROG + ["--zelftest"], env=basis_env, capture_output=True, text=True, timeout=60)
    klopt(r.returncode == 0 and "GLib-bron in de Qt-lus: ja" in r.stdout,
          f"--zelftest: PyGObject, polkit-typelib en de GLib-lus van Qt zijn er ({r.stdout.strip()[:200]})")
    r = subprocess.run(PROG, env=dict(basis_env, QT_NO_GLIB="1"), capture_output=True, text=True, timeout=60)
    klopt(r.stdout.strip() == "KDE" and "GLib-lus" in r.stderr,
          f"zonder GLib-lus (QT_NO_GLIB=1): meteen het venster van KDE ({r.stdout.strip()!r})")
NEP_GI = TMP / "nep-gi" / "gi"
NEP_GI.mkdir(parents=True)
(NEP_GI / "__init__.py").write_text("raise ImportError('nep: geen PyGObject')\n")
r = subprocess.run(PROG, env=dict(basis_env, PYTHONPATH=f"{NEP_GI.parent}:{PY}"), capture_output=True, text=True, timeout=60)
klopt(r.stdout.strip() == "KDE" and "geen PyGObject" in r.stderr,
      f"zonder PyGObject: meteen het venster van KDE, in hetzelfde proces ({r.stdout.strip()!r})")
r = subprocess.run(PROG + ["--zelftest"], env=dict(basis_env, PYTHONPATH=f"{NEP_GI.parent}:{PY}"), capture_output=True,
                   text=True, timeout=60)
klopt(r.returncode == 1 and "ontbreekt" in r.stdout, "--zelftest zonder PyGObject: 1 (de bouw en de tests zien het)")

# Taakbeheer: het proces heet 'Wachtwoordvenster' (de kernel kort de naam in tot 'bugos-wachtwoor') en is beschermd.
import bugos_tasks as bt  # noqa: E402
taken = bt.groepeer([bt.Proces(700, "bugos-wachtwoor", 1, 1, 1, True,
                               f"/user.slice/user-{UID}.slice/user@{UID}.service/session.slice/plasma-polkit-agent.service")], {})
klopt(len(taken) == 1 and taken[0].naam == "Wachtwoordvenster" and taken[0].beschermd,
      f"Taakbeheer: 'Wachtwoordvenster', niet te stoppen ({[(x.naam, x.beschermd) for x in taken]})")

# =========================================================================== opmaak: past het op 1280 x 800? ===

conf = TMP / "scherm.json"
conf.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": SCHERM[0], "height": SCHERM[1],
                                         "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
# Grote letters ook op 150 % (strenger dan test_native_layout): met Details open moet het venster dan het vak
# Details laten schuiven, anders vallen de knoppen onder de rand (482 px hoog bij 455 px vrij).
rondes = [(s, False, taal) for s in SCHALEN for taal in ("nl", "en")] + \
    [(s, True, taal) for s in ("1", "1.5") for taal in ("nl", "en")]
# Drie rondes tegelijk, niet alle twaalf: elke ronde is een eigen Qt-proces, en lokaal draaien de tests acht tegelijk
# (de rest van de tests mag niet lijden onder een piek van twaalf vensterprogramma's).
TEGELIJK = 3


def start_ronde(schaal: str, groot: bool, taal: str) -> subprocess.Popen:
    """Eén opmaakronde in een eigen proces (QT_SCALE_FACTOR kan maar één keer per proces)."""
    thuis = TMP / f"opmaak-{schaal}-{groot}-{taal}"
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    env.update(omgeving(thuis))
    loc = "nl_NL.UTF-8" if taal == "nl" else "en_US.UTF-8"
    env.update(QT_QPA_PLATFORM=f"offscreen:configfile={conf}", QT_SCALE_FACTOR=schaal, LC_ALL=loc, LANG=loc,
               PYTHONDONTWRITEBYTECODE="1")
    return subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--pas", schaal] + (["--groot"] if groot else []), env=env,
        cwd=str(thuis), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


uitslagen = []
for i in range(0, len(rondes), TEGELIJK):
    groep = [(r, start_ronde(*r)) for r in rondes[i:i + TEGELIJK]]
    for r, p in groep:
        try:
            uit, err = p.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            p.kill()
            uit, err = p.communicate()
        uitslagen.append((r, uit, err))
teksten: dict = {}
for (schaal, groot, taal), uit, err in uitslagen:
    naam = f"{float(schaal) * 100:.0f}%" + (" grote letters" if groot else "") + f" {taal}"
    problemen = [r for r in uit.splitlines() if r.startswith("PAS ")]
    maten = [r.split(" ", 1)[1] for r in uit.splitlines() if r.startswith("MAAT ")]
    klopt("KLAAR" in uit and not problemen,
          f"opmaak {naam}: elk venster past, geen afgeknipte tekst of te smalle knop ({', '.join(maten)})"
          + (f"; {problemen[:4]}" if problemen else "") + ("" if "KLAAR" in uit else f"; kapot: {err.strip()[-300:]}"))
    teksten.setdefault(taal, set()).update(r.split(" ", 2)[2] for r in uit.splitlines() if r.startswith("TEKST "))
nl_woorden = ("Wachtwoord", "Annuleren", "Toestaan", "vraagt dit", "klopt niet", "Programma:", "Hoofdletters", "jij)",
              "Android-apps")
achter = sorted(x for x in teksten.get("en", set()) if any(w in x for w in nl_woorden))
klopt(teksten.get("en") and not achter, f"opmaak: in het Engels geen Nederlandse woorden over{(': ' + str(achter[:3])) if achter else ''}")

# =========================================================================== nergens het wachtwoord ===

klopt(not any(GOED in x or FOUT_WW in x for x in UIT.alles + FOUTUIT.alles),
      "het wachtwoord staat nergens in de uitvoer of het logboek van deze test")
sys.stdout, sys.stderr = UIT.echt, FOUTUIT.echt
shutil.rmtree(TMP, ignore_errors=True)
print(f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
