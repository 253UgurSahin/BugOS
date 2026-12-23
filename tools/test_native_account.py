#!/usr/bin/env python3
"""Test van pakket 'account' in BugOS Instellingen: de klok met de hand, andere mensen (toevoegen, beheerder maken,
verwijderen, nieuw wachtwoord), je eigen foto, de notatie van datum en tijd, en de toetsenborden. Alles zonder KDE.

Er verandert niets aan je computer: de opdrachten worden opgevangen (bi.draai vervangen), D-Bus wordt nagedaan
(bi.accounts_roep vervangen) en de pagina's draaien in de voorbeeldstand. Geen root, geen polkit nodig.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_native_account.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-account-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="nl_NL.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"),
                  XDG_RUNTIME_DIR=str(TMP), BUGOS_ACCOUNTS_ICONEN=str(TMP / "iconen"))
os.environ.pop("LANGUAGE", None)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

import bugos_config as bi  # noqa: E402
import bugos_config_account as ca  # noqa: E402
import fake_kconfig  # noqa: E402
import hostile_pictures as hostile  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def vang(functie, *args, antwoord=lambda cmd: (0, ""), **kwargs):
    """Roep functie aan zonder voorbeeldstand, en geef de opdrachten die ze wilde draaien."""
    oud = (bi.VOORBEELD, bi.draai, shutil.which)
    opdrachten: list = []
    bi.VOORBEELD = False

    def run(*cmd, **_kw):
        opdrachten.append(cmd)
        if cmd[0] == "kwriteconfig6":   # saved for real, in the home folder of this test (kde_saved looks there)
            fake_kconfig.save(cmd)
        return antwoord(cmd)

    bi.draai = run
    shutil.which = lambda naam, *a, **k: "/usr/bin/" + naam
    try:
        uit = functie(*args, **kwargs)
    finally:
        bi.VOORBEELD, bi.draai, shutil.which = oud
    return opdrachten, uit


# ================================================================== de klok met de hand (stap 1) ===

def _ntp(aan: bool):
    def antwoord(cmd):
        if cmd[:2] == ("timedatectl", "show"):
            return 0, f"Timezone=Europe/Amsterdam\nNTP={'yes' if aan else 'no'}\nNTPSynchronized=no\n"
        return 0, ""
    return antwoord


# (B-04: de klok gaat via pkexec bugos-tijd, met een Nederlandse zin van BugOS in het wachtwoordvenster.)
KLOK_ZETTEN = ("pkexec", "/usr/bin/bugos-tijd", "klok")
_o14, _u14 = vang(bi.zet_klok, datetime(2026, 11, 11, 9, 30), antwoord=_ntp(False))
klopt(_u14 == (True, "") and KLOK_ZETTEN + ("2026-11-11 09:30:00",) in _o14,
      f"14: klok zetten via bugos-tijd klok (timedatectl set-time), plaatselijke tijd ({_o14})")
_o14b, _u14b = vang(bi.zet_klok, datetime(2026, 11, 11, 9, 30), antwoord=_ntp(True))
klopt(_u14b == (False, "auto") and not any(c[:3] == KLOK_ZETTEN for c in _o14b),
      f"14: tijd gaat nog vanzelf: 'auto', en geen set-time ({_u14b})")
# B-04: ook 'vanzelf gelijkzetten' en de tijdzone gaan via bugos-tijd (geen Engelse vraag van systemd meer).
_o04, _u04 = vang(bi.zet_tijd_auto, False)
_o04z, _u04z = vang(bi.zet_tijdzone, "Europe/Athens")
klopt(_u04 and _o04 == [("pkexec", "/usr/bin/bugos-tijd", "vanzelf", "uit")]
      and _o04z == [("pkexec", "/usr/bin/bugos-tijd", "zone", "Europe/Athens")],
      f"B-04: tijd vanzelf en tijdzone via pkexec bugos-tijd ({_o04}, {_o04z})")


def _weigert(cmd):
    if cmd[:3] == KLOK_ZETTEN:
        return 1, ""
    return _ntp(False)(cmd)


_o14c, _u14c = vang(bi.zet_klok, datetime(2030, 1, 1, 12, 0), antwoord=_weigert)
klopt(_u14c == (False, "fout"), f"14: geweigerd en de klok staat niet op de gevraagde tijd: 'fout' ({_u14c})")
_bijna = datetime.now().replace(microsecond=0)
_bijna = _bijna.replace(year=_bijna.year + 1)   # stel: de klok liep een jaar achter, en het lukte na 25 s toch
_echt_now = ca.datetime
_stap = iter([datetime(2026, 1, 1, 8, 0), _bijna])


class _SprongDatum(datetime):
    @classmethod
    def now(cls, tz=None):   # eerst de oude tijd, daarna (na de time-out) staat de klok op de gevraagde tijd
        return next(_stap, _bijna) if tz is None else _echt_now.now(tz)


ca.datetime = _SprongDatum
try:
    _o14e, _u14e = vang(bi.zet_klok, _bijna, antwoord=_weigert)
finally:
    ca.datetime = _echt_now
klopt(_u14e == (True, ""), f"I5: timedatectl gaf het op, maar de klok staat wel goed: gelukt ({_u14e})")

# ============================================================== andere mensen: lezen (stap 2) ===

klopt(bi.uid_grenzen("UID_MIN 1000\nUID_MAX 60000\n") == (1000, 60000) and bi.uid_grenzen("rommel\nUID_MIN x\n")
      == (1000, 60000) and bi.uid_grenzen("# x\nUID_MIN   2000\n") == (2000, 60000), "1: UID_MIN en UID_MAX lezen")
klopt(bi.lees_ingelogd("   0 root  no closing\n1000 bugie no active\n1501 gast no online\n") == {"bugie", "gast"}
      and bi.lees_ingelogd("1000 bugie\n1501 gast\n") == {"bugie", "gast"},
      "2: wie is ingelogd (closing telt niet; oud systemd met twee kolommen: iedereen)")
(TMP / "iconen").mkdir()
(TMP / "iconen" / "gast").write_bytes(b"x")
_m3 = bi.lees_mensen([("root", 0, "root", "/bin/bash"), ("bugie", 1000, "Bugie,,,", "/bin/bash"),
                      ("gast", 1501, "", "/bin/bash"), ("nobody", 65534, "", "/sbin/nologin"),
                      ("svc", 1505, "", "/usr/sbin/nologin"), ("dicht", 1506, "", "/bin/false")],
                     ["bugie"], (1000, 60000), 1000, {"bugie"}, TMP / "iconen")
_g3 = {p.naam: p for p in _m3}
klopt(set(_g3) == {"bugie", "gast"} and _g3["gast"].volledige_naam == "Gast" and _g3["gast"].foto
      and not _g3["gast"].beheerder and not _g3["gast"].ingelogd and _g3["bugie"].ik and _g3["bugie"].beheerder
      and _g3["bugie"].volledige_naam == "Bugie" and _g3["bugie"].ingelogd,
      f"3: mensen uit pwd: geen systeemaccounts, naam uit gecos of inlognaam, foto, beheerder ({_m3})")

# ======================================================== andere mensen: veranderen (stap 2) ===

_P = bi.Persoon
_ik = _P("bugie", "Bugie", 1000, True, ik=True, ingelogd=True)
_gast = _P("gast", "Gast", 1501, False)
_werk = _P("werk", "Werk", 1502, True)
_alle = [_ik, _gast, _werk]
_real_mensen = ca.mensen
ca.mensen = lambda: list(_alle)      # who is on the computer now: read again before anything changes (B157)
_o17, _u17 = vang(bi.verwijder_persoon, _gast)
_gdbus17 = [c for c in _o17 if c[0] == "gdbus"]
klopt(_u17 == (True, "") and _gdbus17 == [("gdbus", "call", "--system", "--interactive", "--timeout", "600", "--dest",
                                           "org.freedesktop.Accounts", "--object-path", "/org/freedesktop/Accounts",
                                           "--method", "org.freedesktop.Accounts.DeleteUser", "1501", "true")],
      f"17: verwijderen via gdbus DeleteUser <uid> true, met een ruime --timeout (I1) ({_gdbus17})")
klopt(ca._laatst_weg is not None, "17: na het verwijderen weet BugOS wanneer (voor het wachten bij toevoegen)")
_o17b, _u17b = vang(bi.verwijder_persoon, _ik)
klopt(_u17b == (False, "ik") and not _o17b, f"17: jezelf: 'ik', zonder iets te draaien, ook in de CI ({_u17b})")
ca.mensen = lambda: [_P("bugie", "Bugie", 1000, False, ik=True), _P("werk", "Werk", 1502, True)]
_o17c, _u17c = vang(bi.verwijder_persoon, _werk)
klopt(_u17c == (False, "laatste") and not _o17c, f"17: de laatste beheerder: 'laatste' ({_u17c})")
# B157: the page can have an old list. Someone was made an administrator, and the other one a standard user, elsewhere: the
# person that the page calls a standard user is the last administrator now.
_o157, _u157 = vang(bi.verwijder_persoon, _P("werk", "Werk", 1502, False))
klopt(_u157 == (False, "laatste") and not any(c[0] == "gdbus" for c in _o157),
      f"B157: the last administrator is not removed, whatever the page still says about them ({_u157})")
# ... or the person was removed elsewhere, and a new account has their number.
ca.mensen = lambda: [_ik, _P("nieuw", "Nieuw", 1501, False)]
_o157b, _u157b = vang(bi.verwijder_persoon, _gast)
klopt(_u157b == (True, "") and not any(c[0] == "gdbus" for c in _o157b),
      f"B157: someone who is already gone: nothing is removed, also not the new account with the same number ({_o157b})")
ca.mensen = lambda: list(_alle)
_o17d, _u17d = vang(bi.verwijder_persoon, _gast,
                    antwoord=lambda c: (0, "1000 bugie no active\n1501 gast no active\n") if c[0] == "loginctl" else (0, ""))
klopt(_u17d == (False, "ingelogd") and not any(c[0] == "gdbus" for c in _o17d),
      f"17: nog ingelogd: 'ingelogd' en geen gdbus ({_u17d})")
# I1: gdbus gaf het op (rc 1), maar de persoon is wel weg: dan is het gelukt.
_oud_nb = ca.naam_bestaat
ca.naam_bestaat = lambda n: False
ca._laatst_weg = None
_o17e, _u17e = vang(bi.verwijder_persoon, _gast, antwoord=lambda c: (1, "") if c[0] == "gdbus" else (0, ""))
ca.naam_bestaat = lambda n: True
_oud_sleep = ca.time.sleep
ca.time.sleep = lambda s: None
_o17f, _u17f = vang(bi.verwijder_persoon, _gast, antwoord=lambda c: (1, "") if c[0] == "gdbus" else (0, ""))
# B151: someone who signs in without a password, and the window for the administrator's password is closed.
_real_texts, ca._inlog_teksten = ca._inlog_teksten, lambda: ["[Autologin]\nUser=gast\nSession=plasma\n"]
_o151, _u151 = vang(bi.verwijder_persoon, _gast, antwoord=lambda c: (1, "") if c[0] == "gdbus" else (0, ""))
ca._inlog_teksten = _real_texts
ca.time.sleep = _oud_sleep
ca.naam_bestaat = _oud_nb
klopt(_u17e == (True, "") and ca._laatst_weg is not None and _u17f == (False, "geweigerd"),
      f"I1: gdbus gaf op maar de persoon is weg: gelukt; nog daar: geweigerd ({_u17e}, {_u17f})")
klopt(_u151 == (False, "geweigerd") and [c[:2] for c in _o151 if c[0] == "pkexec"] == [],
      f"B151: when the removal is cancelled, the automatic sign-in of that person is still on ({_o151})")
ca.mensen = _real_mensen
# I3: in de voorbeeldstand nooit loginctl of gdbus, en 'jezelf' komt uit p.ik (niet uit os.getuid()).
_o17g: list = []
_oud17g = bi.draai
bi.draai = lambda *c, **k: (_o17g.append(c), (0, ""))[1]
_vb17 = [p for p in bi.mensen() if not p.ik]
_u17g = bi.verwijder_persoon(_vb17[0])
bi.draai = _oud17g
klopt(_u17g == (True, "") and not _o17g and all(p.uid >= 1500 for p in _vb17),
      f"I3: voorbeeldstand: verwijderen draait niets, voorbeeld-uids botsen niet met de CI ({_o17g})")
ca._VB_ACCOUNT["mensen"] = None    # weer de gewone voorbeeldlijst


class Dbus:
    """Doet AccountsService na: onthoudt elke aanroep, en antwoordt wat de test wil."""

    def __init__(self, antwoorden=None):
        self.aanroepen: list = []
        self.antwoorden = antwoorden or {}

    def __call__(self, pad, interface, methode, *args, timeout=600):
        self.aanroepen.append((pad, methode, args))
        a = self.antwoorden.get(methode, (True, "", []))
        return a(pad, args) if callable(a) else a


def met_dbus(nep, functie, *args, **kw):
    oud = (bi.VOORBEELD, bi.accounts_roep, bi.draai)
    bi.VOORBEELD, bi.accounts_roep = False, nep
    opdrachten: list = []
    bi.draai = lambda *c, **k: (opdrachten.append(c), (0, ""))[1]
    try:
        return functie(*args, **kw), opdrachten
    finally:
        bi.VOORBEELD, bi.accounts_roep, bi.draai = oud


_n21 = Dbus()
ca.mensen = lambda: [_ik, _gast]        # (the page can still show a second one: B157)
_u21a, _ = met_dbus(_n21, bi.zet_soort, _ik, False)
klopt(_u21a == (False, "laatste") and not _n21.aanroepen, f"21: de enige beheerder gewone gebruiker: 'laatste' ({_u21a})")
_u157c, _ = met_dbus(_n21, bi.zet_soort, _werk, True)
klopt(_u157c == (False, "fout") and not _n21.aanroepen,
      f"B157: an account that is gone does not become an administrator, nor does the next one with its number ({_u157c})")
ca.mensen = lambda: list(_alle)
_u21b, _ = met_dbus(_n21, bi.zet_soort, _gast, True)
_u21c, _ = met_dbus(_n21, bi.zet_soort, _werk, False)
klopt(_u21b == (True, "") and _u21c == (True, "") and _n21.aanroepen == [
    ("/org/freedesktop/Accounts/User1501", "SetAccountType", (1,)),
    ("/org/freedesktop/Accounts/User1502", "SetAccountType", (0,))], f"21: SetAccountType 1 en 0 ({_n21.aanroepen})")
_n21d = Dbus({"SetAccountType": (False, "org.freedesktop.Accounts.Error.PermissionDenied: Not authorized", [])})
_u21d, _ = met_dbus(_n21d, bi.zet_soort, _gast, True)
_n21e = Dbus({"SetAccountType": (False, "org.freedesktop.DBus.Error.UnknownObject: No such object path", [])})
_u21e, _ = met_dbus(_n21e, bi.zet_soort, _gast, True)
klopt(_u21d == (False, "geweigerd") and _u21e == (False, "later"), f"21: geweigerd en 'na een herstart' ({_u21d}, {_u21e})")
ca.mensen = _real_mensen
_n22 = Dbus()
_u22, _o22 = met_dbus(_n22, bi.zet_wachtwoord_van, 1502, "nieuw-geheim")
klopt(_u22 == (True, "") and len(_n22.aanroepen) == 1 and _n22.aanroepen[0][:2] == ("/org/freedesktop/Accounts/User1502",
                                                                                       "SetPassword")
      and _n22.aanroepen[0][2][0].startswith("$y$") and _n22.aanroepen[0][2][1] == "" and not _o22,
      f"22: nieuw wachtwoord voor iemand anders: één SetPassword met een hash, geen opdracht ({_n22.aanroepen[:1]})")

# B152: your own name reaches AccountsService as you typed it: no program on the way that reads quotes or a dash as its own.
_sent = []
for _name in ('"Piet"', "'Sam'", "-Sam-", "@as []"):
    _n152 = Dbus()
    _u152, _o152 = met_dbus(_n152, bi.zet_volledige_naam, _name)
    _sent.append((_u152, _o152, _n152.aanroepen))
klopt(_sent == [(True, [], [(f"/org/freedesktop/Accounts/User{os.getuid()}", "SetRealName", (n,))])
                for n in ('"Piet"', "'Sam'", "-Sam-", "@as []")], f"B152: the name goes as it is ({_sent})")

# ============================================= what belongs to a removed account goes with it ===
# /usr/libexec/bugos-account-cleanup as root (bugos-account-cleanup.service), here on a folder of our own with a stand-in
# for gdbus. 'root' has an account on every computer, the other names have none.
CLEANUP = ROOT / "system_files/usr/libexec/bugos-account-cleanup"
UNITS = ROOT / "system_files/usr/lib/systemd/system"
_c140 = TMP / "cleanup"
(_c140 / "bin").mkdir(parents=True)
(_c140 / "bin/gdbus").write_text("""#!/usr/bin/env python3
import os, sys
from pathlib import Path
base = Path(os.environ["CLEANUP_TEST"])
with (base / "calls").open("a") as f:
    f.write(" ".join(a for a in sys.argv[1:] if not a.startswith(("--", "/", "net."))) + "|" + sys.argv[-1] + "\\n")
if (base / "no-reader").exists():
    sys.exit(1)
if sys.argv[-1].endswith("GetDevices"):
    print("([objectpath '/net/reactivated/Fprint/Device/0', '/net/reactivated/Fprint/Device/1'],)")
    if (base / "one-more").exists():     # someone removes another account in a terminal just now
        (base / "one-more").rename(base / "fprint/gone-later")
        (base / "passwd").write_text("changed")
""")
(_c140 / "bin/gdbus").chmod(0o755)


_SIGN_IN = ("plasmalogin.conf.d/50-bugos-login.conf", "sddm.conf.d/50-bugos-login.conf", "sddm.conf.d/60-bugos-console.conf")
for _f in _SIGN_IN:
    (_c140 / "etc" / _f).parent.mkdir(parents=True, exist_ok=True)


def _cleanup(*names: str, **files: str) -> tuple[int, set[str], str]:
    """Run the real script on a fresh folder with fingers of these names: (exit code, names that are left, gdbus calls)."""
    for rest in (_c140 / "fprint", _c140 / "one-more"):
        shutil.rmtree(rest, ignore_errors=True)
    for rest in ("calls", "no-reader"):
        (_c140 / rest).unlink(missing_ok=True)
    (_c140 / "passwd").write_text("start")
    for name in names:
        (_c140 / "fprint" / name / "synaptics/0").mkdir(parents=True)
        (_c140 / "fprint" / name / "synaptics/0/7").write_text("a finger")
    if "later" in files:
        (_c140 / "one-more/synaptics").mkdir(parents=True)
    if "no_reader" in files:
        (_c140 / "no-reader").write_text("")
    try:
        r = subprocess.run([sys.executable, str(CLEANUP)], capture_output=True, text=True, timeout=60, env={
            **os.environ, "PATH": f"{_c140 / 'bin'}:{os.environ['PATH']}", "CLEANUP_TEST": str(_c140),
            "BUGOS_FPRINT_DIR": str(_c140 / "fprint"), "BUGOS_ACCOUNT_FILES": str(_c140 / "passwd"),
            "BUGOS_SIGN_IN_FILES": ":".join(str(_c140 / "etc" / f) for f in _SIGN_IN)})
    except OSError as e:
        return 127, {p.name for p in (_c140 / "fprint").iterdir()}, str(e)
    calls = (_c140 / "calls").read_text() if (_c140 / "calls").exists() else ""
    return r.returncode, {p.name for p in (_c140 / "fprint").iterdir()}, calls + r.stderr


_r140 = _cleanup("root", "gone-person")
klopt(_r140[:2] == (0, {"root"}) and _r140[2].count("|gone-person") == 2 and "|root" not in _r140[2],
      f"B140: the fingerprints of a removed account go, on every reader (a reader may keep them itself); someone who has "
      f"an account keeps them ({_r140})")
_r140b = _cleanup("root", "gone-person", no_reader="yes")
klopt(_r140b[:2] == (0, {"root"}), f"B140: also when no reader is connected now ({_r140b})")
_r140c = _cleanup("root", "--help")
klopt(_r140c[:2] == (0, {"root"}) and "--help" not in _r140c[2], f"B140: a name that is no login name never reaches "
                                                                  f"another program ({_r140c})")
_r140d = _cleanup("gone-person", later="yes")
klopt(_r140d[:2] == (0, set()), f"B140: an account that is removed while this runs is not missed ({_r140d})")
_p140 = [(UNITS / f"bugos-account-cleanup.{x}") for x in ("path", "service")]
_t140 = [p.read_text(encoding="utf-8").splitlines() if p.exists() else [] for p in _p140]
klopt("PathChanged=/etc/passwd" in _t140[0] and "WantedBy=paths.target" in _t140[0]
      and "ExecStart=/usr/libexec/bugos-account-cleanup" in _t140[1] and "WantedBy=multi-user.target" in _t140[1]
      and "systemctl enable bugos-account-cleanup.path bugos-account-cleanup.service\n"
      in (ROOT / "build_files/build.sh").read_text(encoding="utf-8") and os.access(CLEANUP, os.X_OK),
      "B140: it runs whenever /etc/passwd changes (Settings, KDE's Users page, a terminal) and at every start")
# B151: the same for the automatic sign-in: Sign in automatically, and Start in Console mode.
_left = {}
for _who in ("gone-person", "root"):
    for _f in _SIGN_IN:
        (_c140 / "etc" / _f).write_text(f"# BugOS\n[Autologin]\nUser={_who}\nSession=plasma\n")
    _code = _cleanup("root")[0]
    _left[_who] = (_code, [f for f in _SIGN_IN if (_c140 / "etc" / f).exists()])
klopt(_left == {"gone-person": (0, []), "root": (0, list(_SIGN_IN))},
      f"B151: with the account goes its automatic sign-in, of someone else it stays ({_left})")
klopt(all(f"ConditionPathExists=|/etc/{f}" in _t140[1] and f'"/etc/{f}"' in CLEANUP.read_text() for f in _SIGN_IN),
      "B151: the cleanup also runs when that is all there is")

# ===================================== calls that wait for a password window (B136) ===
# The real functions down to QtDBus; only the bus is a stand-in, which writes down how long each call may take. When
# Settings gives up earlier than the password window, it says "That did not work" and the change still happens.

import PySide6.QtDBus as qdbus  # noqa: E402


class RecordingBus:
    limits: list = []     # (method, milliseconds)

    @staticmethod
    def systemBus():      # noqa: N802
        return RecordingBus()

    def _answer(self, message, ms):
        RecordingBus.limits.append((message.member(), ms))
        reply = message.createReply()
        if message.member() == "CreateUser":
            reply.setArguments([qdbus.QDBusObjectPath("/org/freedesktop/Accounts/User1503")])
        return reply

    def call(self, message, _mode, ms):
        return self._answer(message, ms)

    def asyncCall(self, message, ms):      # noqa: N802
        reply = self._answer(message, ms)
        return type("Pending", (), {"isFinished": lambda self: True, "reply": lambda self: reply})()


_real_connection, _oud_nb136, _oud_weg136 = qdbus.QDBusConnection, ca.naam_bestaat, ca._laatst_weg
qdbus.QDBusConnection, ca.naam_bestaat, ca._laatst_weg = RecordingBus, lambda n: False, None
ca.mensen = lambda: list(_alle)
bi.VOORBEELD = False
try:
    _u136 = [bi.zet_wachtwoord("Brand-new-secret-2"), bi.zet_wachtwoord_van(1502, "Brand-new-secret-2"),
             bi.zet_soort(_gast, True), bi.maak_persoon("ida", "Ida", False, "Brand-new-secret-2")]
finally:
    qdbus.QDBusConnection, ca.naam_bestaat, ca._laatst_weg = _real_connection, _oud_nb136, _oud_weg136
    ca.mensen = _real_mensen
    bi.VOORBEELD = True
_l136 = [(m, ms) for m, ms in RecordingBus.limits if m != "Get"]     # (Get only looks whether the account is there)
klopt([m for m, _ms in _l136] == ["SetPassword", "SetPassword", "SetAccountType", "CreateUser", "SetPassword"]
      and all(ms >= 600_000 for _m, ms in _l136) and all(u[0] for u in _u136),
      f"B136: your own password, someone else's, the account type and a new person all wait 10 minutes for the "
      f"password window ({_l136})")

# B137: and the window goes on meanwhile. The real call, to a stand-in for AccountsService on a bus of its own that
# answers after 1.5 s, like a password window that is open for that long; the window's timer shows how long it stood still.
SLOW_ACCOUNTS = """
from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtDBus import QDBusConnection, QDBusVirtualObject
app, bus = QCoreApplication([]), QDBusConnection.systemBus()


class Accounts(QDBusVirtualObject):
    timers = []

    def introspect(self, _path):
        return ""

    def handleMessage(self, msg, _conn):
        reply, timer = msg.createReply(), QTimer(singleShot=True, interval=1500)
        timer.timeout.connect(lambda: bus.send(reply))
        timer.start()
        self.timers.append(timer)
        return True


a = Accounts()
print(bus.registerVirtualObject("/org/freedesktop/Accounts", a, QDBusConnection.VirtualObjectRegisterOption.SubPath)
      and bus.registerService("org.freedesktop.Accounts"), flush=True)
app.exec()
"""
WINDOW = """
import sys, time
sys.path.insert(0, sys.argv[1])
import bugos_config as bi
from bugos_settings_onderdelen import op_achtergrond
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget
bi.VOORBEELD = False
app, window, out, beat = QApplication([]), QWidget(), [], [time.monotonic(), 0.0]


def tick():
    now = time.monotonic()
    beat[:] = now, max(beat[1], now - beat[0])


timer = QTimer(interval=20)
timer.timeout.connect(tick)
timer.start()
op_achtergrond(window, lambda: bi.zet_wachtwoord_van(1502, "Brand-new-secret-2"), out.append)
end = time.monotonic() + 15
while not out and time.monotonic() < end:
    app.processEvents()
    time.sleep(0.005)
print(out[0] if out else "no answer", f"{beat[1]:.2f}", sep="|")
"""
if not shutil.which("dbus-daemon"):
    klopt(False, "B137: dbus-daemon is needed for this test (apt-get install dbus)")
else:
    _d137 = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True)
    _e137 = {**os.environ, "DBUS_SYSTEM_BUS_ADDRESS": _d137.stdout.readline().strip()}
    _s137 = subprocess.Popen([sys.executable, "-c", SLOW_ACCOUNTS], stdout=subprocess.PIPE, text=True, env=_e137)
    _r137 = _s137.stdout.readline().strip()
    _w137 = subprocess.run([sys.executable, "-c", WINDOW, str(PY)], capture_output=True, text=True, timeout=60, env=_e137)
    for _p in (_s137, _d137):
        _p.terminate()
        _p.wait(5)
    _u137 = _w137.stdout.strip().split("|")
    klopt(_r137 == "True" and _u137[0] == "(True, '')" and float(_u137[-1]) < 0.8,
          f"B137: Settings goes on while a password window is open for 1.5 s; longest stand-still {_u137[-1]} s "
          f"({_r137}, {_u137[0]}, {_w137.stderr[-300:]!r})")

# ====================================================================== iemand toevoegen (stap 3) ===

_gast_bestaat = lambda n: n == "gast"  # noqa: E731
_f4 = {n: bi.inlognaam_fout(n, _gast_bestaat) for n in
       ("", "a" * 33, "Cafe", "-x", ".x", "a b", "a;rm", "x.", "x-", "2b", "root", "gast", "huis.werk", "creme-2")}
klopt(_f4 == {"": "leeg", "a" * 33: "lang", "Cafe": "teken", "-x": "teken", ".x": "teken", "a b": "teken",
              "a;rm": "teken", "x.": "teken", "x-": "teken", "2b": "teken", "root": "bestaat", "gast": "bestaat",
              "huis.werk": "", "creme-2": ""}, f"4: regels voor een inlognaam ({_f4})")
_v5 = {
    "Gast": bi.inlognaam_voor("Gast", lambda n: False),
    "Crème Brûlée": bi.inlognaam_voor("Crème Brûlée", lambda n: False),
    "creme bezet": bi.inlognaam_voor("Crème Brûlée", lambda n: n == "creme"),
    "beide bezet": bi.inlognaam_voor("Crème Brûlée", lambda n: n in ("creme", "creme.brulee")),
    "!!!": bi.inlognaam_voor("!!!", lambda n: False),
    "2B": bi.inlognaam_voor("2B", lambda n: False),
    "Huiswerk 2": bi.inlognaam_voor("Huiswerk 2", lambda n: False),
    "Łódź Øresund": bi.inlognaam_voor("Łódź Øresund", lambda n: False),
    "Straße": bi.inlognaam_voor("Straße", lambda n: False),
}
klopt(_v5 == {"Gast": "gast", "Crème Brûlée": "creme", "creme bezet": "creme.brulee", "beide bezet": "creme2",
              "!!!": "", "2B": "u2b", "Huiswerk 2": "huiswerk",
              "Łódź Øresund": "lodz", "Straße": "strasse"}, f"5: een inlognaam bij een naam ({_v5})")
_lang = "Abcdefghijklmnopqrstuvwxyzabcdefghijklmn"   # 40 letters
_v5b = bi.inlognaam_voor(_lang, lambda n: n == _lang.lower()[:32])
klopt(len(_v5b) <= 32 and _v5b != _lang.lower()[:32] and _v5b.endswith("2") and bi.inlognaam_fout(_v5b, lambda n: False) == "",
      f"I11: een lange naam die al bestaat wordt toch uniek ({_v5b!r})")
# 6: alles wat wij goedkeuren, mag ook bij bugos-login (U002), anders lukt 'inloggen zonder wachtwoord' later niet.
_regel6 = next(r for r in (BIN / "bugos-login").read_text(encoding="utf-8").splitlines() if "=~" in r)
_patroon6 = re.search(r"\^\S*\$", _regel6).group(0)
_goed6 = [n for n, r in _f4.items() if r == ""] + [v for v in _v5.values() if v] + [_v5b]
klopt(all(re.fullmatch(_patroon6, n) for n in _goed6), f"6: elke goede inlognaam past ook bij bugos-login ({_goed6})")
klopt(bi.volledige_naam_fout("Gast") == "" and bi.volledige_naam_fout("  ") == "leeg"
      and bi.volledige_naam_fout("a:b") == "teken" and bi.volledige_naam_fout("a,b") == "teken"
      and bi.volledige_naam_fout("a\nb") == "teken", "B: een naam zonder : , of nieuwe regel")


def _maak(antwoorden, *args):
    nep = Dbus(antwoorden)
    oud_sleep = ca.time.sleep
    geslapen: list = []
    ca.time.sleep = lambda s: geslapen.append(s)
    try:
        uit, opdrachten = met_dbus(nep, bi.maak_persoon, *args)
    finally:
        ca.time.sleep = oud_sleep
    return uit, nep.aanroepen, opdrachten, geslapen


_oud_nb3 = ca.naam_bestaat
ca.naam_bestaat = lambda n: False
ca._laatst_weg = None
_pad18 = "/org/freedesktop/Accounts/User1501"
_u18, _a18, _o18, _ = _maak({"CreateUser": (True, "", [_pad18])}, "gast", "Gast", False, "geheim-123")
_m18 = [a[1] for a in _a18]
_hash18 = _a18[-1][2][0] if _a18 else ""
klopt(_u18 == (True, "") and _m18 == ["CreateUser", "Get", "SetPassword"] and _a18[0][2] == ("gast", "Gast", 0)
      and _a18[1][0] == _pad18 and _a18[1][2] == ("org.freedesktop.Accounts.User", "UserName")
      and _a18[2][0] == _pad18 and _hash18.startswith("$y$") and _a18[2][2][1] == "",
      f"18: toevoegen: CreateUser, wachten op het account, SetPassword met een hash ({_a18})")
klopt(not any("geheim-123" in " ".join(c) or _hash18 in " ".join(c) for c in _o18),
      "18: het wachtwoord en de hash staan nooit op een opdrachtregel")
_u18b, _a18b, _, _ = _maak({"CreateUser": (True, "", [_pad18])}, "werk", "Werk", True, "geheim-123")
klopt(_a18b[0][2] == ("werk", "Werk", 1), "18: als beheerder: CreateUser met 1")
_u19a, _a19a, _, _ = _maak({"CreateUser": (False, "org.freedesktop.Accounts.Error.PermissionDenied: Not authorized", [])},
                           "gast", "Gast", False, "geheim-123")
_u19b, _, _, _ = _maak({"CreateUser": (False, "org.freedesktop.Accounts.Error.UserExists: A user with name 'gast' "
                                              "already exists", [])}, "gast", "Gast", False, "geheim-123")
_u19c, _, _, _ = _maak({"CreateUser": (False, "org.freedesktop.Accounts.Error.Failed: running '/usr/sbin/useradd' "
                                              "failed: Child process exited with code 9", [])},
                       "video", "Video", False, "geheim-123")
_u19d, _a19d, _, _ = _maak({"CreateUser": (True, "", [_pad18]), "Get": (False, "UnknownObject", [])},
                           "gast", "Gast", False, "geheim-123")
klopt(_u19a == (False, "geweigerd") and [a[1] for a in _a19a] == ["CreateUser"] and _u19b == (False, "bestaat")
      and _u19c == (False, "bestaat") and _u19d == (False, "wachtwoord") and "SetPassword" not in [a[1] for a in _a19d],
      f"19: geweigerd, bestaat al (ook een groep: code 9), en het account komt niet: 'wachtwoord' "
      f"({_u19a}, {_u19b}, {_u19c}, {_u19d})")
_u20a, _a20a, _, _ = _maak({}, "Cafe", "Café", False, "geheim-123")
_u20b, _a20b, _, _ = _maak({}, "cafe", "a:b", False, "geheim-123")
klopt(_u20a == (False, "fout") and _u20b == (False, "fout") and not _a20a and not _a20b,
      "20: een rare naam: 'fout', zonder iets aan AccountsService te vragen")
ca._laatst_weg = time.monotonic()
_u24, _a24, _, _slaap24 = _maak({"CreateUser": (True, "", [_pad18])}, "gast", "Gast", False, "geheim-123")
klopt(_u24 == (True, "") and _slaap24 and _slaap24[0] >= 9 and _a24[0][1] == "CreateUser",
      f"24/I15: net iemand weggehaald: eerst ~10 s wachten, dan pas CreateUser ({_slaap24[:1]})")
ca._laatst_weg = None
ca.naam_bestaat = _oud_nb3

# ====================================================================== je eigen foto (stap 6) ===

_foto23 = TMP / "bugos-foto-test.png"
_foto23.write_bytes(b"png")
_n23 = Dbus()
_u23, _o23 = met_dbus(_n23, bi.zet_foto, str(_foto23))
_u23b, _ = met_dbus(_n23, bi.zet_foto, "")
_n23c = Dbus({"SetIconFile": (False, "org.freedesktop.Accounts.Error.Failed: file too large", [])})
_foto23.write_bytes(b"png")
_u23c, _ = met_dbus(_n23c, bi.zet_foto, str(_foto23))
klopt(_u23 is True and _n23.aanroepen == [(f"/org/freedesktop/Accounts/User{os.getuid()}", "SetIconFile", (str(_foto23),)),
                                          (f"/org/freedesktop/Accounts/User{os.getuid()}", "SetIconFile", ("",))]
      and _u23b is True and _u23c is False and not _foto23.exists() and not _o23,
      f"23: je foto via SetIconFile op je eigen account; '' haalt hem weg; de kopie is daarna weg ({_n23.aanroepen})")

# =========================================================================== toetsenbord (stap 4) ===

_I = bi.Indeling
_lc7 = {
    "be": "   System Locale: LANG=en_US.UTF-8\n       VC Keymap: be\n      X11 Layout: be\n       X11 Model: pc105\n",
    "intl": "   X11 Layout: us\n    X11 Model: pc105\n  X11 Variant: intl\n  X11 Options: terminate:ctrl_alt_bksp\n",
    "niets": "   System Locale: LANG=C.UTF-8\n       VC Keymap: (unset)\n      X11 Layout: (unset)\n",
    "lijst": "      X11 Layout: be,us\n     X11 Variant: ,intl\n",
}
_u7 = {k: bi.lees_localectl(v) for k, v in _lc7.items()}
klopt(_u7 == {"be": _I("be"), "intl": _I("us", "intl"), "niets": None, "lijst": _I("be")}
      and bi.lees_localectl_alles(_lc7["intl"])["options"] == "terminate:ctrl_alt_bksp",
      f"7: het toetsenbord van het systeem uit localectl status ({_u7})")
_evdev8 = ("! model\n  pc105           Generic 105-key PC\n\n! layout\n  us              English (US)\n"
           "  be              Belgian\n\n! variant\n  intl            us: English (US, intl., with dead keys)\n\n"
           "! option\n  grp                  Switching to another layout\n  grp:win_space_toggle Win+Space\n")
_u8 = bi.lees_evdev_lst(_evdev8)
klopt(_u8 == [(_I("us"), "English (US)"), (_I("be"), "Belgian"), (_I("us", "intl"), "English (US, intl., with dead keys)")],
      f"8: evdev.lst: layouts en varianten, geen modellen of opties ({_u8})")
_echt8 = Path(bi.EVDEV[0])
if _echt8.is_file():
    _alle8 = {ind for ind, _b in bi.alle_toetsenborden()}
    _mist8 = [(lay, var) for lay, var, _n, _e in bi.BEKEND if _I(lay, var) not in _alle8]
    klopt(not _mist8, f"8: elk bekend toetsenbord staat in xkb ({_mist8})")
_n9 = (bi.toetsenbord_naam(_I("be"), "Belgian"), bi.toetsenbord_naam(_I("xx", "yy"), "Something (odd)"),
       bi.toetsenbord_naam(_I("xx", "yy")), bi.toetsenbord_naam(_I("xx")))
klopt(_n9 == ("Belgisch (AZERTY)", "Something (odd)", "xx (yy)", "xx"),
      f"9: de naam van een toetsenbord in gewone woorden ({_n9})")
klopt(len({(a, b) for a, b, _n, _e in bi.BEKEND}) == len(bi.BEKEND)
      and all(bi.goede_indeling(_I(a, b)) for a, b, _n, _e in bi.BEKEND), "9: de bekende toetsenborden: uniek en geldig")


def _kxkb(opties: str):
    def antwoord(cmd):
        if cmd[0] == "kreadconfig6" and "Options" in cmd:
            return 0, opties + "\n"
        return 0, ""
    return antwoord


_o11, _u11 = vang(bi.zet_toetsenborden, [_I("us", "intl"), _I("be")], antwoord=_kxkb("caps:escape,grp:alt_shift_toggle"))
_s11 = [c for c in _o11 if c[0] == "kwriteconfig6"]
_told11 = [i for i, c in enumerate(_o11) if c[:4] == ("busctl", "--user", "emit", "/kxkbrc")]
_verwacht11 = [("LayoutList", "us,be"), ("VariantList", "intl,"), ("DisplayNames", ","), ("ResetOldOptions", "true"),
               ("Options", "caps:escape,grp:win_space_toggle")]
klopt(_u11 and [(c[c.index("--key") + 1], c[-1]) for c in _s11[:-1]] == _verwacht11
      and _told11 == [_o11.index(_s11[-1]) + 1] and _s11[-1][-2:] == ("Use", "true")
      and all(c[1:5] == ("--file", "kxkbrc", "--group", "Layout") for c in _s11),
      f"11: twee toetsenborden: eerst alles stil, als laatste Use=true, and then KWin hears it once (KWin past het meteen toe) ({_o11})")
_o11b, _u11b = vang(bi.zet_toetsenborden, [_I("be")], antwoord=_kxkb("caps:escape,grp:win_space_toggle"))
_s11b = {c[c.index("--key") + 1]: c[-1] for c in _o11b if c[0] == "kwriteconfig6"}
klopt(_u11b and _s11b["Options"] == "caps:escape" and _s11b["LayoutList"] == "be" and _s11b["DisplayNames"] == "",
      f"11: één toetsenbord: geen wisseltoets, andere opties blijven ({_s11b})")
_o11c, _ = vang(bi.zet_toetsenborden, [_I("us")], antwoord=_kxkb(""))
klopt(any(c[0] == "kwriteconfig6" and "Options" in c and c[-1] == "--delete" for c in _o11c),
      "11: geen opties over: de sleutel Options gaat weg")
_slecht12 = [[], [_I("us")] * 5, [_I("us;rm")], [_I("us", "a b")], [_I("")], [_I("US")]]
_u12 = [vang(bi.zet_toetsenborden, s) for s in _slecht12]
klopt(all(u is False and not o for o, u in _u12), f"12: rare toetsenborden: niets geschreven ({[u for _o, u in _u12]})")
_o13, _u13 = vang(bi.zet_systeem_toetsenbord, _I("be"), antwoord=lambda c: (0, _lc7["niets"]) if c[1:2] == ("status",)
                  else (0, ""))
_o13b, _u13b = vang(bi.zet_systeem_toetsenbord, _I("be"), antwoord=lambda c: (0, _lc7["intl"]) if c[1:2] == ("status",)
                    else (0, ""))
_set13 = [c for c in _o13 if c[1:2] == ("set-x11-keymap",)]
_set13b = [c for c in _o13b if c[1:2] == ("set-x11-keymap",)]
klopt(_u13 and _set13 == [("localectl", "set-x11-keymap", "be", "", "", "")]
      and _set13b == [("localectl", "set-x11-keymap", "be", "pc105", "", "terminate:ctrl_alt_bksp")],
      f"13/I13: het inlogscherm: localectl set-x11-keymap; model en opties blijven ({_set13}, {_set13b})")
_stand13 = iter([_lc7["niets"], _lc7["be"]])
_o13c, _u13c = vang(bi.zet_systeem_toetsenbord, _I("be"),
                    antwoord=lambda c: (0, next(_stand13)) if c[1:2] == ("status",) else (1, ""))
klopt(_u13c is True, "I5: localectl gaf het op, maar het inlogscherm heeft het toetsenbord wel: gelukt")
_o13d, _u13d = vang(bi.zet_systeem_toetsenbord, _I("us;x"))
klopt(_u13d is False and not _o13d, "13: een rare indeling gaat niet naar localectl")
# Lezen: kxkbrc (Use=true) of anders het systeem; niet gezet = Engels (VS) (I13).
_kx = {"Use": "true", "LayoutList": "us,be", "VariantList": "intl"}
_o13e, _u13e = vang(bi.toetsenborden, antwoord=lambda c: (0, _kx.get(c[c.index("--key") + 1], "")) if c[0] == "kreadconfig6"
                    else (0, ""))
_o13f, _u13f = vang(bi.toetsenborden, antwoord=lambda c: (0, "false") if c[0] == "kreadconfig6" else (0, _lc7["niets"]))
klopt(_u13e == [_I("us", "intl"), _I("be")] and _u13f == [_I("us")],
      f"13: je toetsenborden uit kxkbrc; nog niets gekozen: dat van het systeem, of Engels (VS) ({_u13e}, {_u13f})")

# ======================================================================== notatie (stap 5) ===

def _sleutels(opdrachten) -> dict:
    """{sleutel: waarde of None (weggehaald)} van elke kwriteconfig6-opdracht op plasma-localerc."""
    uit = {}
    for c in opdrachten:
        if c[0] == "kwriteconfig6" and "plasma-localerc" in c:
            uit[c[c.index("--key") + 1]] = None if c[-1] == "--delete" else c[-1]
    return uit


_o15, _u15 = vang(bi.zet_regio, "nl_BE")
_o15b, _u15b = vang(bi.zet_regio, "xx_YY")
klopt(_u15 is True and _sleutels(_o15) == {"LC_TIME": "nl_BE.UTF-8"}
      and all("Formats" in c for c in _o15 if c[0] == "kwriteconfig6") and _u15b is False and not _o15b,
      f"15/I2: notatie: alleen LC_TIME (geen papier, maten of geld erbij); een onbekende regio: niets ({_sleutels(_o15)})")


def _lang(waarde: str):
    return lambda c: (0, waarde + "\n") if c[0] == "kreadconfig6" and "LANG" in c else (0, "")


_oud_env16 = {k: os.environ.pop(k) for k in ("LANG", "LC_TIME") if k in os.environ}
_o16, _ = vang(bi.zet_taal, "nl", antwoord=_lang("en_US.UTF-8"))
_o16b, _ = vang(bi.zet_taal, "en", antwoord=_lang("en_GB.UTF-8"))
_s16, _s16b = _sleutels(_o16), _sleutels(_o16b)
klopt("LC_TIME" in _s16 and _s16["LC_TIME"] is None and "LC_NUMERIC" in _s16 and _s16["LC_NUMERIC"] is None
      and _s16.get("LANG") == "nl_NL.UTF-8" and not [k for k in _s16b if k.startswith("LC_")],
      f"16: een andere taal zet de notatie terug; Engels terwijl je al Engels had: geen LC_ ({_s16}, {_s16b})")
_r16 = {w: vang(bi.regio, antwoord=a)[1] for w, a in (
    ("lc_time", lambda c: (0, "en_US.UTF-8\n") if "LC_TIME" in c else (0, "nl_NL.UTF-8\n")),
    ("lang", lambda c: (0, "") if "LC_TIME" in c else (0, "de_DE.UTF-8\n")),
    ("c", lambda c: (0, "C.UTF-8\n")))}
os.environ.update(_oud_env16)
klopt(_r16 == {"lc_time": "en_US", "lang": "de_DE", "c": "en_US"},
      f"G: de notatie uit plasma-localerc: LC_TIME, anders LANG; C telt niet: Amerikaans ({_r16})")

# ============================================================ het venster van Instellingen (voorbeeldstand) ===

lader = importlib.machinery.SourceFileLoader("instellingen", str(BIN / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
lader.exec_module(mod)
from PySide6.QtCore import QSize, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QLabel, QLineEdit  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
venster = mod.Instellingen("start")
import bugos_settings_account as sa  # noqa: E402


def wacht() -> None:
    for _ in range(3):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


def teksten(w) -> str:
    return " ".join(x.text() for x in w.findChildren(QLabel) if not x.isHidden())


# 30: de klok met de hand via het BugOS-venster.
venster.ga_naar("tijd")
wacht()
tp = venster.paginas["tijd"]
tp.toon((ca.Tijd("Europe/Amsterdam", False, False), "nl"))
_gezet30: list = []


class _NepKlok30:
    def __init__(self, ouder):
        self.wanneer = datetime(2026, 11, 11, 9, 30)


setattr(_NepKlok30, "exec", lambda self: 1)
_oud30 = (sa.KlokDialoog, bi.zet_klok)
sa.KlokDialoog = _NepKlok30
bi.zet_klok = lambda w: (_gezet30.append(w), (True, ""))[1]
_zichtbaar30 = tp.zelf_rij.isVisibleTo(tp)
tp.zelf_rij.geklikt.emit()
wacht()
sa.KlokDialoog, bi.zet_klok = _oud30
klopt(_zichtbaar30 and _gezet30 == [datetime(2026, 11, 11, 9, 30)]
      and "De klok is gezet" in tp.melding.tekst.text(),
      f"30: klok zelf instellen: één keer zet_klok met de gekozen tijd ({_gezet30}, {tp.melding.tekst.text()!r})")
_kd = sa.KlokDialoog(venster)
klopt(_kd.datum.displayFormat().count("y") == 4 and _kd.sizeHint().height() <= 480 and _kd.sizeHint().width() <= 600,
      f"30: het klokvenster: heel jaartal, past op 1280x800 bij 150 % ({_kd.datum.displayFormat()}, {_kd.sizeHint()})")
tp.toon((ca.Tijd("Europe/Amsterdam", True, False), "nl"))
klopt("Wacht op internet" in tp.klok_rij.uitleg.text() and tp.zelf_rij.isHidden(),
      f"F: tijd vanzelf, maar nog niet gelijk: 'wacht op internet' ({tp.klok_rij.uitleg.text()!r})")
# B-04: zolang het wachtwoord gevraagd wordt, staat het schuifje 'tijd vanzelf' op slot (eerst stond het al op 'uit'
# terwijl de vraag nog open was), en daarna mag het weer.
import threading as _th04  # noqa: E402

_los04 = _th04.Event()
_oud04 = bi.zet_tijd_auto
bi.zet_tijd_auto = lambda aan: (_los04.wait(5), True)[1]   # alsof de wachtwoordvraag nog open staat
tp.zet_auto(False)
app.processEvents()
_op_slot04 = not tp.auto.isEnabled() and "wachtwoord" in tp.klok_rij.uitleg.text()
_los04.set()
wacht()
bi.zet_tijd_auto = _oud04
klopt(_op_slot04 and tp.auto.isEnabled(), "B-04: tijdens de wachtwoordvraag staat het schuifje op slot, daarna weer los")
# B-04: het wachtwoordvenster zegt waarom, in gewone woorden: de eigen polkit-regel van bugos-tijd.
_pol04 = (ROOT / "system_files/usr/share/polkit-1/actions/org.bugos.tijd.policy").read_text(encoding="utf-8")
_hulp04 = ROOT / "system_files/usr/bin/bugos-tijd"
klopt('<message xml:lang="nl">Typ je wachtwoord om de klok of de tijdzone te veranderen</message>' in _pol04
      and '"org.freedesktop.policykit.exec.path">/usr/bin/bugos-tijd<' in _pol04 and _hulp04.exists()
      and "exec pkexec /usr/bin/bugos-tijd" in _hulp04.read_text(encoding="utf-8"),
      "B-04: bugos-tijd met een eigen polkit-regel en een Nederlandse zin in het wachtwoordvenster")

_bron_alles = (PY / "bugos_settings_account.py").read_text(encoding="utf-8")
# 25: de kaart Andere mensen (voorbeeldstand).
import bugos_shell  # noqa: E402

venster.ga_naar("inloggen")
wacht()
inl = venster.paginas["inloggen"]
# B267: a lock time that is none of the buttons (KDE's own page has 10 minutes): no button is chosen, the row says what it is.
_locks = {}
for _minutes in (15, 10, 0):
    inl.toon((bi.gebruiker(), _minutes, True))
    _locks[_minutes] = ([k.text() for k in inl.slot.knoppen.values() if k.isChecked()], inl.slot_rij.uitleg.text())
klopt(_locks == {15: (["15 min"], "Als je de computer niet gebruikt"),
                 10: ([], "Nu: 10 min · Als je de computer niet gebruikt"),
                 0: (["Nooit"], "Als je de computer niet gebruikt")},
      f"B267: the screen locks after 10 minutes: no button is chosen, and the row says so ({_locks})")
_rijen25 = {r.titel.text(): r.uitleg.text() for r in inl.mensen_rijen}
klopt(set(_rijen25) == {"Werk", "Huiswerk", "Gast"} and "Bugie" not in _rijen25
      and "Standaard" in _rijen25["Huiswerk"] and "Beheerder" in _rijen25["Werk"]
      and "gebruikersnaam werk" in _rijen25["Werk"]
      and inl.voeg_rij.titel.text() == "Iemand toevoegen" and inl.g3.lay.indexOf(inl.voeg_rij) > 0
      and [r.titel.text() for r in inl.mensen_rijen] == ["Gast", "Huiswerk", "Werk"],
      f"25: Andere mensen: drie mensen op naam (jij niet), soort en inlognaam, onderaan 'Iemand toevoegen' ({_rijen25})")
klopt(inl.alleen_beheerder.isHidden(), "A: een beheerder ziet geen 'alleen met het wachtwoord van een beheerder'")
_gb = bi.Gebruiker("bugie", "Bugie", False, False)
inl.toon((_gb, 15, True))
klopt(not inl.alleen_beheerder.isHidden() and len(inl.mensen_rijen) == 3,
      "A: geen beheerder: de uitleg staat er; een oude aanroep met drie dingen laat de mensen staan")
inl.toon((bi.gebruiker(), 15, True, bi.mensen()))


def _vraag(antwoord: bool):
    """Vervang VraagDialoog.exec: onthoud de vraag en klik 'ja' of 'nee'."""
    gezien: list = []

    def exec_(self):
        gezien.append((self.kop.text(), self.uitleg.text(), self.ja.text(), self.standaard))
        return 1 if antwoord else 0
    return gezien, exec_


# 28: verwijderen via het menu (de vraag: 'Verwijderen', Enter = Annuleren); de laatste beheerder kun je niet weghalen.
_gast28 = next(r.persoon for r in inl.mensen_rijen if r.persoon.naam == "gast")
_gezien28, _exec28 = _vraag(True)
_oud28 = bugos_shell.VraagDialoog.exec
bugos_shell.VraagDialoog.exec = _exec28
next(f for _i, tekst, f in inl.menu_voor(_gast28) if tekst.startswith("Verwijderen"))()
wacht()
bugos_shell.VraagDialoog.exec = _oud28
klopt(len(inl.mensen_rijen) == 2 and "Gast" not in [r.titel.text() for r in inl.mensen_rijen]
      and _gezien28 and _gezien28[0][0] == "Gast verwijderen?"
      and "Dit kan niet ongedaan worden gemaakt." in _gezien28[0][1]
      and _gezien28[0][3] == "Annuleren" and "is verwijderd" in inl.melding.tekst.text(),
      f"28: verwijderen vraagt het eerst (Enter = Annuleren) en dan is Gast weg ({_gezien28}, {inl.melding.tekst.text()!r})")
_een_beheerder = [bi.Persoon("bugie", "Bugie", 1000, False, ik=True), bi.Persoon("werk", "Werk", 1501, True)]
inl.vul_mensen(_een_beheerder)
klopt(not any(tekst.startswith("Verwijderen") for _i, tekst, _f in inl.menu_voor(_een_beheerder[1])),
      "28: de laatste beheerder heeft geen 'Verwijderen…' in het menu")
inl.toon((bi.gebruiker(), 15, True, bi.mensen()))
# C: beheerder maken vraagt het eerst; de tekst is gewone tekst (geen opmaak uit een naam: I8).
_huis = next(r.persoon for r in inl.mensen_rijen if r.persoon.naam == "huiswerk")
_gezien_c, _exec_c = _vraag(False)
bugos_shell.VraagDialoog.exec = _exec_c
next(f for _i, tekst, f in inl.menu_voor(_huis) if tekst == "Beheerder maken")()
wacht()
bugos_shell.VraagDialoog.exec = _oud28
klopt(_gezien_c and _gezien_c[0][0] == "Beheerder maken?" and "Huiswerk kan dan apps installeren" in _gezien_c[0][1]
      and "Standaard" in next(r.uitleg.text() for r in inl.mensen_rijen if r.persoon.naam == "huiswerk"),
      f"C: 'Beheerder maken' vraagt het eerst; Annuleren verandert niets ({_gezien_c})")
_gezien_c2, _exec_c2 = _vraag(True)
bugos_shell.VraagDialoog.exec = _exec_c2
next(f for _i, tekst, f in inl.menu_voor(_huis) if tekst == "Beheerder maken")()
wacht()
bugos_shell.VraagDialoog.exec = _oud28
klopt("Beheerder" in next(r.uitleg.text() for r in inl.mensen_rijen if r.persoon.naam == "huiswerk")
      and "is nu beheerder" in inl.melding.tekst.text(), f"C: en met 'ja' is Huiswerk beheerder ({inl.melding.tekst.text()!r})")
_vd = bugos_shell.VraagDialoog(venster, "x", "<h1>Gast</h1>", "Ja")
klopt(_vd.uitleg.textFormat() == bugos_shell.Qt.TextFormat.PlainText, "I8: een naam in een vraag wordt nooit opmaak")
# E / I6: nieuw wachtwoord voor iemand anders: het venster zegt voor wie.
_wv = sa.WachtwoordVoorDialoog(venster, "Huiswerk", beheerder=False)
_wv_tekst = teksten(_wv)
klopt("Nieuw wachtwoord voor Huiswerk" in _wv_tekst and "wachtwoord van een beheerder" in _wv_tekst
      and _wv.windowTitle() == "Nieuw wachtwoord voor Huiswerk" and "huidige wachtwoord" not in _wv_tekst,
      f"I6: het venster zegt van wie het wachtwoord is, en wiens wachtwoord BugOS daarna vraagt ({_wv_tekst!r})")
_ww_e: list = []


class _NepWw:
    def __init__(self, ouder, naam, beheerder=True):
        _ww_e.append(naam)
        self.wachtwoord = "nieuw-geheim"
        self.een = self.twee = QLineEdit()


setattr(_NepWw, "exec", lambda self: 1)
_oud_e = (sa.WachtwoordVoorDialoog, bi.zet_wachtwoord_van)
sa.WachtwoordVoorDialoog = _NepWw
bi.zet_wachtwoord_van = lambda uid, ww: (_ww_e.append((uid, ww)), (True, ""))[1]
next(f for _i, tekst, f in inl.menu_voor(_huis) if tekst.startswith("Nieuw wachtwoord"))()
wacht()
sa.WachtwoordVoorDialoog, bi.zet_wachtwoord_van = _oud_e
klopt(_ww_e == ["Huiswerk", (1502, "nieuw-geheim")] and "Het wachtwoord van Huiswerk is veranderd" in inl.melding.tekst.text(),
      f"E: nieuw wachtwoord voor Huiswerk ({_ww_e}, {inl.melding.tekst.text()!r})")
# De naam wijzigen gaat met de vraag van BugOS (geen QInputDialog meer).
_gezien_n: list = []


def _exec_naam(self):
    _gezien_n.append(self.kop.text())
    self.veld.setText("Bugie Lieveheersbeestje")
    return 1


bugos_shell.VraagDialoog.exec = _exec_naam
inl.wijzig_naam()
wacht()
bugos_shell.VraagDialoog.exec = _oud28
klopt(_gezien_n == ["Je naam"] and inl.ik.titel.text() == "Bugie Lieveheersbeestje" and "QInputDialog" not in _bron_alles,
      f"naam wijzigen met de vraag van BugOS ({_gezien_n}, {inl.ik.titel.text()!r})")
# B152: a name that cannot be saved: the question stays, with the reason and with what you typed.
_typed, _gezien_n = ["Piet: thuis", "A" * 65, '"Piet"'], []


def _exec_naam(self):
    if not _typed:
        return 0
    _gezien_n.append((self.uitleg.text(), self.veld.text()))
    self.veld.setText(_typed.pop(0))
    return 1


bugos_shell.VraagDialoog.exec = _exec_naam
inl.wijzig_naam()
wacht()
bugos_shell.VraagDialoog.exec = _oud28
klopt(_gezien_n[1:] == [("Een naam mag geen : of , bevatten.", "Piet: thuis"), ("Te lang: hooguit 64 tekens.", "A" * 65)]
      and inl.ik.titel.text() == '"Piet"' and inl.melding.tekst.text() == 'Je naam is veranderd in "Piet".',
      f"B152: the reason, with the name you typed still there ({_gezien_n[1:]}, {inl.melding.tekst.text()!r})")
bi._VB["volledige_naam"] = "Bugie"
ca._VB_ACCOUNT["mensen"] = None
inl.ververs()
wacht()

# E: je eigen foto (voorbeeldstand): kiezen, dan staat hij bij jou; weghalen.
from PySide6.QtGui import QColor, QImage, QImageReader, QImageWriter, QPainter  # noqa: E402

_m_e = [tekst for _i, tekst, _f in inl.menu_ik()]
klopt(_m_e == ["Foto kiezen…", "Naam wijzigen…"], f"E: je eigen menu: foto kiezen en naam wijzigen ({_m_e})")
_groot = QImage(1200, 800, QImage.Format.Format_RGB32)
_groot.fill(QColor("#c0392b"))
_groot.save(str(TMP / "vakantie.jpg"), "JPG")
_voor_e = inl.ik.icoon.pixmap().cacheKey()
inl.zet_foto(str(TMP / "vakantie.jpg"))
wacht()
_kopie_e = ca._VB_ACCOUNT["foto"]
_maat_e = QImage(_kopie_e).size() if _kopie_e else None
klopt(_kopie_e and Path(_kopie_e).parent == TMP and Path(_kopie_e).name.startswith("bugos-foto-")
      and _maat_e is not None and (_maat_e.width(), _maat_e.height()) == (256, 256)
      and (Path(_kopie_e).stat().st_mode & 0o077) == 0 and "Je foto is veranderd" in inl.melding.tekst.text()
      and inl.ik.icoon.pixmap().cacheKey() != _voor_e,
      f"E: een grote foto wordt een vierkant van 256 px, alleen voor jou leesbaar, en staat bij jou ({_kopie_e}, {_maat_e})")
_m_e2 = [tekst for _i, tekst, _f in inl.menu_ik()]
next(f for _i, tekst, f in inl.menu_ik() if tekst == "Foto weghalen")()
wacht()
klopt("Foto weghalen" in _m_e2 and ca._VB_ACCOUNT["foto"] == "" and not Path(_kopie_e).exists()
      and "weggehaald" in inl.melding.tekst.text(), f"E: 'Foto weghalen' ({_m_e2}, {inl.melding.tekst.text()!r})")
(TMP / "kapot.png").write_bytes(b"geen plaatje")
inl.zet_foto(str(TMP / "kapot.png"))
wacht()
klopt("kan BugOS niet openen" in inl.melding.tekst.text() and ca._VB_ACCOUNT["foto"] == "",
      "E: een kapot plaatje: een gewone zin, niets veranderd")
# B635: a phone saves a photo as the sensor saw it and writes in the file which way to turn it (Exif orientation, 1 to 8). A photo
# that was taken upright lay on its side as account photo. _SEEN is the photo as you see it: blue at the top, red at the bottom,
# the right side lighter. _UPRIGHT: where a quarter of the file (row, column) belongs in what you see, for each orientation.
_SEEN = (("#2060d0", "#60a8f8"), ("#c02020", "#f88020"))
_UPRIGHT = {1: lambda r, c: (r, c), 2: lambda r, c: (r, 1 - c), 3: lambda r, c: (1 - r, 1 - c), 4: lambda r, c: (1 - r, c),
            5: lambda r, c: (c, r), 6: lambda r, c: (c, 1 - r), 7: lambda r, c: (1 - c, 1 - r), 8: lambda r, c: (1 - c, r)}


def _phone_photo(orientation: int) -> str:
    """A photo that is upright and 600 x 900 when it is turned as the file says."""
    w, h = (600, 900) if orientation < 5 else (900, 600)
    image = QImage(w, h, QImage.Format.Format_RGB32)
    paint = QPainter(image)
    for r in (0, 1):
        for c in (0, 1):
            y, x = _UPRIGHT[orientation](r, c)
            paint.fillRect(c * w // 2, r * h // 2, w // 2, h // 2, QColor(_SEEN[y][x]))
    paint.end()
    image.save(str(TMP / "phone.jpg"), "JPG", 95)
    raw = (TMP / "phone.jpg").read_bytes()
    exif = b"Exif\0\0II*\0" + struct.pack("<IHHHIHHI", 8, 1, 0x0112, 3, 1, orientation, 0, 0)
    (TMP / "phone.jpg").write_bytes(raw[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + raw[2:])
    return str(TMP / "phone.jpg")


def _is_upright(image: QImage) -> bool:
    """Are the four quarters where they belong?"""
    if image.isNull():
        return False
    n = image.width()
    got = [(image.pixelColor(n // 3 + x * n // 3, n // 3 + y * n // 3), QColor(_SEEN[y][x])) for y in (0, 1) for x in (0, 1)]
    return all(max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue())) < 12 for a, b in got)


_own, _icon = [], []
for _o in _UPRIGHT:
    _phone = _phone_photo(_o)
    inl.zet_foto(_phone)
    wacht()
    if not _is_upright(QImage(ca._VB_ACCOUNT["foto"])):
        _own.append(_o)
    # A photo that another program gave to the system is shown as it is (Settings Home, Account and Family).
    if not _is_upright(sa._foto_icoon(_phone, 22).pixmap(QSize(22, 22), 3.0).toImage()):
        _icon.append(_o)
klopt(not _own, f"B635: an upright photo from a phone is upright as your own photo, for each way to hold the phone (wrong: {_own})")
klopt(not _icon, f"B635: so is the photo of an account in the list of people and in Family (wrong: {_icon})")
_photo_b635 = ca._VB_ACCOUNT["foto"]


def _png(name: str, w: int, h: int, bits: int, colour: int) -> str:
    """A black picture that is large in pixels and small as a file."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    pack, row = zlib.compressobj(1), bytes(1 + w * bits * (3 if colour == 2 else 1) // 8)
    data = b"".join(pack.compress(row) for _ in range(h)) + pack.flush()
    (TMP / name).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bits, colour, 0, 0, 0))
                             + chunk(b"IDAT", data) + chunk(b"IEND", b""))
    return str(TMP / name)


# 400 megapixels in a small file: read it and Settings takes gigabytes. A JPEG with more than one scan does that too when it is
# read small, because all of it is unpacked first. (The JPEG is a small one that says that it is large.) A drawing (SVG, PDF, EPS)
# with the name of a photo is refused too: Qt can draw a file of 2 kB for hours. (These are harmless.)
_limit = QImageReader.allocationLimit()
_writer = QImageWriter(str(TMP / "bomb.jpg"), b"jpg")
_writer.setProgressiveScanWrite(True)
_writer.write(QImage(_phone_photo(1)))
_raw = bytearray((TMP / "bomb.jpg").read_bytes())
_at = _raw.index(b"\xff\xc2") + 5   # the height and the width, in the start of a JPEG with more than one scan
_raw[_at:_at + 4] = struct.pack(">HH", 20000, 20000)
(TMP / "bomb.jpg").write_bytes(_raw)
(TMP / "svg.jpg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300"><rect width="300" height="300"/></svg>')
(TMP / "pdf.jpg").write_text("%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                             "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
(TMP / "eps.jpg").write_text("%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 300 300\n0 0 200 200 rectfill\nshowpage\n")
_png("bomb.png", 40000, 10000, 1, 0)
(TMP / "scans.jpg").write_bytes(hostile.jpeg(300, 640))   # (B637: a JPEG that goes over its pixels 300 times)
_said = {}
for _name in ("bomb.png", "bomb.jpg", "scans.jpg", "svg.jpg", "pdf.jpg", "eps.jpg"):
    inl.melding.tekst.setText("")
    inl.zet_foto(str(TMP / _name))
    wacht()
    if inl.melding.tekst.text() != "Dat plaatje kan BugOS niet openen." or ca._VB_ACCOUNT["foto"] != _photo_b635:
        _said[_name] = inl.melding.tekst.text()
    _photo_b635 = ca._VB_ACCOUNT["foto"]
klopt(not _said, f"B635: a picture of 400 megapixels, a slow one and a drawing are refused, and your photo stays ({_said})")
# 100 megapixels is what a phone can make. That takes a moment, so it is not read in the thread of the window.
_in_window, _square = [], sa.square_photo


def _noted(path: str, side: int, *limit) -> QImage:
    if side == 256:
        _in_window.append(threading.current_thread() is threading.main_thread())
    return _square(path, side, *limit)


sa.square_photo = _noted
_huge = QImage(12000, 8400, QImage.Format.Format_RGB888)
_huge.fill(QColor("#2060d0"))
_huge.save(str(TMP / "huge.jpg"), "JPG", 50)
del _huge
_said = []
for _big in (str(TMP / "huge.jpg"), _png("huge.png", 12000, 8400, 8, 2)):
    _photo_b635 = ca._VB_ACCOUNT["foto"]
    inl.zet_foto(_big)
    wacht()
    _image = QImage(ca._VB_ACCOUNT["foto"])
    _said.append((Path(_big).name, _image.width(), _image.height(), ca._VB_ACCOUNT["foto"] != _photo_b635))
sa.square_photo = _square
klopt(_said == [("huge.jpg", 256, 256, True), ("huge.png", 256, 256, True)] and QImageReader.allocationLimit() == _limit,
      f"B635: a photo of 100 megapixels becomes your photo ({_said}, limit of Qt after that: {QImageReader.allocationLimit()})")
klopt(_in_window == [False, False], f"B635: the window goes on while a photo is read ({_in_window})")
(TMP / "slow").write_bytes(hostile.jpeg(100))   # (somebody else can give an account any photo: this one is 6 seconds of work)
_start = time.monotonic()
_icon = sa._foto_icoon(str(TMP / "slow"))
klopt(_icon is None and time.monotonic() - _start < 3, f"B637: nor does the window wait for the photo of somebody else ({time.monotonic() - _start:.1f} s)")
inl.weg_foto()
wacht()
_bron_e = (PY / "bugos_settings_account.py").read_text(encoding="utf-8")
klopt('xdg_map("PICTURES"' in _bron_e and "mkstemp" in _bron_e and "gettempdir" not in _bron_e,
      "I9: de echte map Afbeeldingen (U114) en een tijdelijke kopie zonder vaste naam")

# 26: 'Iemand toevoegen' opent het BugOS-venster en de nieuwe persoon staat meteen in de lijst.
_open26: list = []


class _NepPersoon:
    def __init__(self, ouder, volledig="", inlog=""):
        _open26.append((volledig, inlog))
        self.volledige_naam, self.inlognaam, self.wachtwoord, self.beheerder = "Gast twee", "gast2", "geheim-12", False

    def wis(self):
        self.wachtwoord = ""


setattr(_NepPersoon, "exec", lambda self: 1)
_oud26 = sa.PersoonDialoog
sa.PersoonDialoog = _NepPersoon
_voor26 = len(inl.mensen_rijen)
inl.voeg_rij.geklikt.emit()
wacht()
sa.PersoonDialoog = _oud26
klopt(len(inl.mensen_rijen) == _voor26 + 1 and "Gast twee" in [r.titel.text() for r in inl.mensen_rijen]
      and "Gast twee kan nu inloggen" in inl.melding.tekst.text() and _open26 == [("", "")],
      f"26: toevoegen: het BugOS-venster, daarna staat 'Gast twee' in de lijst ({inl.melding.tekst.text()!r})")
ca._VB_ACCOUNT["mensen"] = None
inl.ververs()
wacht()
# 27: het echte venster.
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402


def typ(veld, tekst: str) -> None:
    """Typ zoals een mens, letter voor letter (ook é en û: QTest.keyClicks kan alleen ASCII)."""
    for teken in tekst:
        for soort in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            app.sendEvent(veld, QKeyEvent(soort, Qt.Key.Key_unknown, Qt.KeyboardModifier.NoModifier, teken))


_d27 = sa.PersoonDialoog(inl)
_d27.show()
typ(_d27.vol, "Crème Brûlée")
_volgt = _d27.inlog.text()
_d27.een.setText("abc")
_d27.twee.setText("abc")
_kort = (_d27.ok.isEnabled(), _d27.fout.text())
_d27.een.setText("geheim12")
_d27.twee.setText("geheim12")
_goed27 = _d27.ok.isEnabled()
_d27.inlog.clear()
typ(_d27.inlog, "Café")
_klein27 = (_d27.inlog.text(), _d27.fout.text(), _d27.ok.isEnabled())
_d27.inlog.clear()
typ(_d27.inlog, "Huis Werk")
_punt27 = _d27.inlog.text()
typ(_d27.vol, " x")
_blijft27 = _d27.inlog.text()
_d27.inlog.clear()
typ(_d27.inlog, "root")
_root27 = _d27.fout.text()
_maat27 = _d27.sizeHint()
klopt(_volgt == "creme" and not _kort[0] and "te kort" in _kort[1] and _goed27,
      f"27: de inlognaam volgt de naam ('creme'); OK pas met een wachtwoord van 6 tekens ({_volgt!r}, {_kort})")
klopt(_klein27[0] == "café" and "kleine letters" in _klein27[1] and not _klein27[2] and _punt27 == "huis.werk"
      and _blijft27 == "huis.werk" and "bestaat al" in _root27,
      f"27: zelf getypt: kleine letters, spatie wordt punt, volgt de naam dan niet meer; 'root' bestaat al "
      f"({_klein27}, {_punt27!r}, {_blijft27!r}, {_root27!r})")
# 1280x800 bij 150 %: 533 - 48 (taakbalk) - 40 (titelbalk) = 445 px; in de foto's houdt Qt er ~400 over.
_d27.fout.setText("De twee wachtwoorden zijn niet hetzelfde.")
_maat27 = _d27.sizeHint()
klopt(_maat27.height() <= 400 and _maat27.width() <= 600,
      f"27: het venster past op 1280x800 bij 150 %, ook met een foutregel ({_maat27.width()}x{_maat27.height()} <= 600x400)")
_d27.soort.knoppen["beheerder"].click()
klopt(_d27.beheerder and _d27.volledige_naam == "Crème Brûlée x", "27: soort account en naam komen goed terug")
_d27.wis()
klopt(_d27.wachtwoord == "", "B: na gebruik zijn de wachtwoordvelden leeg")
_d27.close()
_d27b = sa.PersoonDialoog(inl)
klopt(_d27b.fout.text() == "" and not _d27b.ok.isEnabled(), "B: een nieuw venster begint zonder rode tekst")
_d27b.close()

# 29: de kaart Toetsenbord (voorbeeldstand: VS-Internationaal en Belgisch; het inlogscherm heeft Engels (VS)).
venster.ga_naar("tijd")
tp.ververs()
wacht()
_t29 = [(r.titel.text(), r.uitleg.text()) for r in tp.toetsenbord_rijen]
klopt(len(_t29) == 2 and _t29[0][0].startswith("VS-Internationaal") and "Wordt eerst gebruikt" in _t29[0][1]
      and "accenten met" in _t29[0][0] and _t29[1][0] == "Belgisch (AZERTY)" and not _t29[1][1]
      and "Windows-toets + spatie" in tp.voeg_toetsenbord.uitleg.text() and "Toetsenbord" in teksten(tp),
      f"29: twee toetsenborden, de eerste wordt eerst gebruikt, wisselen met Windows-toets + spatie ({_t29})")
klopt(tp.inlog_rij is not None and "Engels (VS)" in tp.inlog_rij.uitleg.text(),
      "H: een beheerder ziet dat het inlogscherm een ander toetsenbord heeft")
_m29 = {tekst: f for _i, tekst, f in tp.menu_toetsenbord(tp.toetsenbord_lijst[1])}
_m29a = [tekst for _i, tekst, _f in tp.menu_toetsenbord(tp.toetsenbord_lijst[0])]
klopt(set(_m29) == {"Als eerste gebruiken", "Weghalen"} and _m29a == ["Weghalen"],
      f"H: menu: 'Als eerste gebruiken' (niet bij de eerste) en 'Weghalen' ({list(_m29)}, {_m29a})")
_m29["Als eerste gebruiken"]()
wacht()
klopt([r.titel.text() for r in tp.toetsenbord_rijen][0] == "Belgisch (AZERTY)" and tp.melding.tekst.text() == "Klaar."
      and tp.inlog_rij is not None, f"H: Belgisch als eerste ({tp.melding.tekst.text()!r})")
tp.inlog_rij.rechts.click()
wacht()
klopt(tp.inlog_rij is None and ca._VB_ACCOUNT["toetsenbord_inlog"] == ("be", "")
      and "inlogscherm gebruikt nu ook" in tp.melding.tekst.text(),
      f"H: 'Ook daar gebruiken': het inlogscherm krijgt Belgisch, de regel gaat weg ({tp.melding.tekst.text()!r})")
next(f for _i, tekst, f in tp.menu_toetsenbord(tp.toetsenbord_lijst[1]) if tekst == "Weghalen")()
wacht()
klopt(len(tp.toetsenbord_rijen) == 1 and tp.toetsenbord_rijen[0].rechts is None
      and "AZERTY" in tp.voeg_toetsenbord.uitleg.text() and "weggehaald" in tp.melding.tekst.text(),
      f"H: één toetsenbord over: geen menu, geen 'wisselen' ({tp.melding.tekst.text()!r})")
# Toevoegen: de bekende bovenaan, wat je al hebt niet; met vier kan er niets meer bij.
_kies29: list = []


class _NepKies29:
    def __init__(self, ouder, titel, items, huidig=None, hint=""):
        _kies29.append((titel, items, hint))
        self.gekozen = next(ind for ind, naam in items if naam.startswith("VS-Internationaal ("))


setattr(_NepKies29, "exec", lambda self: 1)
_oud29 = sa.KiesDialoog
sa.KiesDialoog = _NepKies29
tp.voeg_toetsenbord.geklikt.emit()
wacht()
sa.KiesDialoog = _oud29
_items29 = _kies29[0][1] if _kies29 else []
klopt(_kies29 and _kies29[0][0] == "Kies een toetsenbord" and _items29[0][1] == "Engels (VS)"
      and _I("be") not in [i for i, _n in _items29] and "AZERTY" in _kies29[0][2]
      and [r.titel.text() for r in tp.toetsenbord_rijen][1].startswith("VS-Internationaal"),
      f"H: toevoegen: een zoeklijst, de bekende bovenaan, Belgisch (heb je al) niet ({len(_items29)} keuzes)")
if _echt8.is_file():
    # In het Nederlands als de vertaling van xkb er is (op Ubuntu in de CI niet, in BugOS wel).
    _nl29 = any(v.gettext("Belgian") != "Belgian" for v in ca._xkb_vertalingen())
    _naam29 = "internationaal, met dode toetsen" if _nl29 else "intl., with dead keys"
    klopt(len(_items29) > 100 and all(n for _i, n in _items29) and any(_naam29 in n for _i, n in _items29),
          f"H: ook alle andere toetsenborden van xkb ({len(_items29)}, Nederlands: {_nl29})")
ca._VB_ACCOUNT.update(toetsenborden=[("us", ""), ("be", ""), ("nl", ""), ("de", "")], toetsenbord_inlog=("us", ""))
tp.ververs()
wacht()
klopt(len(tp.toetsenbord_rijen) == 4 and tp.voeg_toetsenbord.property("klikbaar") == "false"
      and "Hooguit 4" in tp.voeg_toetsenbord.uitleg.text(), "H: met vier toetsenborden kan er niets meer bij")
klopt(tp.inlog_rij is None, "H: het inlogscherm heeft al het eerste toetsenbord: geen regel")
ca._VB_ACCOUNT.update(toetsenborden=[("us", "intl"), ("be", "")], toetsenbord_inlog=("us", ""))
_oud29g = bi.gebruiker
bi.gebruiker = lambda: bi.Gebruiker("bugie", "Bugie", False, False)
tp.ververs()
wacht()
bi.gebruiker = _oud29g
klopt(tp.inlog_rij is None, "H: wie geen beheerder is, ziet de regel voor het inlogscherm niet")
_tp_nieuw = sa.TijdPagina(venster)
klopt([r.titel.text() for r in _tp_nieuw.g3.findChildren(sa.Rij)] == ["Even kijken…"],
      "I16: tot de toetsenborden gelezen zijn: 'Even kijken…'")
_tp_nieuw.toon_rest(None)
klopt(len(_tp_nieuw.toetsenbord_rijen) == 1, "I16: niet te lezen: toch een toetsenbord en 'toevoegen', nooit eeuwig wachten")
_tp_nieuw.deleteLater()
tp.ververs()
wacht()

# 10 en G: de notatie op de pagina.
from PySide6.QtCore import QLocale  # noqa: E402

_codes10 = [c for c, _nl, _en in bi.REGIOS]
klopt(len(set(_codes10)) == len(_codes10) and all(QLocale(c).language() != QLocale.Language.C for c in _codes10)
      and all(nl and en for _c, nl, en in bi.REGIOS), "10: elke notatie is uniek en Qt kent hem")
klopt(tp.regio_rij.uitleg.text().startswith("Nederland · ") and "week begint op maandag" in tp.regio_rij.uitleg.text(),
      f"G: Notatie: Nederland, met een voorbeeld en de eerste dag van de week ({tp.regio_rij.uitleg.text()!r})")
klopt(not any(c in sa.RICHTING for code in ("ar_MA", "ar_EG") for c in sa.regio_voorbeeld(code)),
      f"G: Arabische notaties zonder richtingtekens (anders door elkaar in de lijst) ({sa.regio_voorbeeld('ar_MA')!r})")
klopt("week begint op zondag" in sa.regio_voorbeeld("en_US") and sa.regio_naam("xx_YY"),
      f"G: Verenigde Staten: de week begint op zondag ({sa.regio_voorbeeld('en_US')!r})")
_kies_g: list = []


class _NepKiesG:
    def __init__(self, ouder, titel, items, huidig=None, hint=""):
        _kies_g.append((titel, items, huidig, hint))
        self.gekozen = "en_US"


setattr(_NepKiesG, "exec", lambda self: 1)
sa.KiesDialoog = _NepKiesG
tp.regio_rij.rechts.click()
wacht()
sa.KiesDialoog = _oud29
klopt(_kies_g and _kies_g[0][2] == "nl_NL" and len(_kies_g[0][1]) == len(bi.REGIOS) and "Zoek een land" == _kies_g[0][3]
      and any(n.startswith("Verenigde Staten — ") for _c, n in _kies_g[0][1])
      and tp.regio_rij.uitleg.text().startswith("Verenigde Staten") and "Meld je af" in tp.melding.tekst.text(),
      f"G: een andere notatie kiezen; daarna afmelden ({tp.melding.tekst.text()!r})")
ca._VB_ACCOUNT["regio"] = "nl_NL"
tp.ververs()
wacht()

# 31: geen sprongen naar KDE meer in de pagina's van dit pakket.
_bron = (PY / "bugos_settings_account.py").read_text(encoding="utf-8")
klopt(not hasattr(sa, "kde_instelling") and "kde_instelling(" not in _bron and "kcm_clock" not in _bron
      and 'kcm_users")' not in _bron, "31: Tijd en taal en Inloggen openen geen KDE-onderdeel meer")

QThreadPool.globalInstance().waitForDone(5000)
venster.close()
shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
