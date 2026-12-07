#!/usr/bin/env python3
"""Test van het wachtwoordvenster voor beheerderstaken (bugos-polkit-agent, bugos-wachtwoord, bugos-wachtwoord-of-kde):
de regels (wie mag het wachtwoord geven, wat PAM vraagt), het venster (typen, fout, een andere beheerder, annuleren),
het vangnet naar KDE, en de bestanden in het image.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_wachtwoord.py

Met BUGOS_POLKIT_ECHT=1, als root, met polkitd en een systeembus: ook de echte weg. Een gewone gebruiker ('klant')
vraagt pkcheck om een beheerdersactie, polkit vraagt onze agent, en PAM controleert het wachtwoord van 'bugie' (een
beheerder, groep sudo of wheel). De test maakt die twee gebruikers aan. Heeft deze python geen python3-gi, geef er dan
een met BUGOS_GI_PYTHON=/usr/bin/python3.12 (en zo nodig GI_TYPELIB_PATH voor Polkit-1.0 en PolkitAgent-1.0).
"""
from __future__ import annotations

import grp
import importlib.machinery
import importlib.util
import io
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
SF = ROOT / "system_files"
TMP = Path(tempfile.mkdtemp(prefix="bugos-wachtwoord-test-"))
os.chmod(TMP, 0o755)
os.environ.pop("LC_ALL", None)
os.environ.update(LANG="nl_NL.UTF-8", LC_CTYPE="C.UTF-8", LANGUAGE="nl", BUGOS_PYTHON=str(PY), BUGOS_MEERDERE="1",
                  BUGOS_THEMA="licht", XDG_CONFIG_HOME=str(TMP / ".config"))
sys.path.insert(0, str(PY))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_polkit as bp  # noqa: E402


def tt(nl: str, _en: str) -> str:
    return nl


# ------------------------------------------------------------------ 1. de regels
print("== 1. regels")
ik = os.getuid()
lijst = bp.gebruikers_uit([("unix-user", {"uid": 0}), ("unix-user", {"uid": ik}), ("unix-user", {"uid": 0}),
                           ("unix-user", {"uid": 4_000_000_000}), ("raar",), ("unix-group", {"gid": 4_000_000_000})],
                          mijn_uid=ik)
klopt([g.uid for g in lijst] == ([ik, 0] if ik else [0]), "jijzelf eerst, root als laatste, elk één keer, onbekend weg")
namen = {p.pw_name for p in pwd.getpwall()}
groep = next((g for g in grp.getgrall() if g.gr_mem and set(g.gr_mem) <= namen), None)
if groep is not None:
    leden = {pwd.getpwnam(m).pw_uid for m in groep.gr_mem}
    uit = {g.uid for g in bp.gebruikers_uit([("unix-group", {"gid": groep.gr_gid})])}
    klopt(leden <= uit, f"een groep ({groep.gr_name}) wordt zijn leden")
klopt(bp.pam_tekst("Password: ", tt) == "Wachtwoord" and bp.pam_tekst("wachtwoord:", tt) == "Wachtwoord",
      "'Password: ' heet 'Wachtwoord'")
klopt(bp.pam_tekst("Verification code: ", tt) == "Verification code", "iets anders blijft, zonder dubbele punt")
klopt(bp.schoon_bericht("", tt).startswith("Een app wil"), "zonder bericht van polkit: een eigen zin")
klopt(bp.schoon_bericht("Om  BugOS\nbij te werken", tt) == "Om BugOS bij te werken", "witruimte netjes")
klopt(bp.programma_uit({"program": "/usr/bin/x", "command_line": "/usr/bin/x --y"}) == "/usr/bin/x --y",
      "pkexec: de hele opdracht bij 'Meer weten'")
b = bp.begin_bericht("org.x", "Zin", {}, lijst, tt)
klopt(b["soort"] == "begin" and b["gebruikers"][0]["uid"] == lijst[0].uid and b["gekozen"] == 0, "het begin-bericht")
klopt(json.loads(bp.regel(b)) == b and bp.regel(b).endswith("\n"), "één regel JSON")
klopt(bp.lees_regel('{"soort": "antwoord", "tekst": "geheim"}') == {"soort": "antwoord", "tekst": "geheim"}, "antwoord")
klopt(bp.lees_regel('{"soort": "antwoord", "tekst": 5}') is None, "een antwoord moet tekst zijn")
klopt(bp.lees_regel('{"soort": "gebruiker", "index": true}') is None, "index moet een getal zijn")
klopt(bp.lees_regel('{"soort": "rm -rf"}') is None and bp.lees_regel("{kapot") is None, "onbekend of kapot: niets")
klopt(bp.lees_regel('{"soort": "antwoord", "tekst": "' + "x" * 70000 + '"}') is None, "een te lange regel: niets")

# ------------------------------------------------------------------ 2. het venster
print("== 2. het venster")
import bugos_ui  # noqa: E402,F401  (eerst laden: zet de app-instellingen klaar)

ld = importlib.machinery.SourceFileLoader("bugos_ww", str(SF / "usr/bin/bugos-wachtwoord"))
spec = importlib.util.spec_from_loader("bugos_ww", ld)
ww = importlib.util.module_from_spec(spec)
ld.exec_module(ww)
app = ww.maak_app("bugos-wachtwoord-test", "bugos-wachtwoord", ["x"])


def nieuw(n: int = 1):
    w = ww.Wachtwoord(proef=True)
    w.proef = False   # wel 'sturen' (naar onze nep-stdout), maar niet van stdin lezen
    gebr = [{"uid": ik, "naam": "bugie", "volledig": "Bugie de Bug"}, {"uid": 4242, "naam": "beheer", "volledig": ""}]
    w.verwerk({"soort": "begin", "actie": "org.bugos.updates", "bericht": "Om BugOS bij te werken.",
               "programma": "/usr/bin/bugos-updates", "gebruikers": gebr[:n], "gekozen": 0})
    w.show()
    app.processEvents()
    return w


def vang(doe) -> list[dict]:
    oud = sys.stdout
    sys.stdout = io.StringIO()
    try:
        doe()
        app.processEvents()
        uit = sys.stdout.getvalue()
    finally:
        sys.stdout = oud
    return [json.loads(r) for r in uit.splitlines() if r.strip()]


w = nieuw()
klopt(w.titel.text() == "Je wachtwoord is nodig" and w.naam.text() == "Bugie de Bug" and w.login.text() == "bugie",
      "jouw naam en 'Je wachtwoord is nodig'")
klopt(w.bericht.text() == "Om BugOS bij te werken." and "org.bugos.updates" in w.details.text(),
      "de zin van polkit, en de actie bij 'Meer weten'")
klopt(not w.details.isVisible() and not w.kies_wie.isVisible(), "'Meer weten' dicht; één beheerder: geen keuzelijst")
klopt(not w.ok_knop.isEnabled(), "Toestaan kan pas als PAM iets vraagt")
w.verwerk({"soort": "vraag", "tekst": "Wachtwoord", "zichtbaar": False})
klopt(w.veld.echoMode() == w.veld.EchoMode.Password and not w.ok_knop.isEnabled(), "bolletjes; leeg = nog niet")
w.veld.setText("geheim")
klopt(w.ok_knop.isEnabled(), "getypt: Toestaan kan")
uit = vang(w.toestaan)
klopt(uit == [{"soort": "antwoord", "tekst": "geheim"}], "Toestaan stuurt precies wat je typte")
klopt(not w.ok_knop.isEnabled() and w.ok_knop.text() == "Controleren…" and not w.veld.isEnabled(),
      "terwijl polkit controleert: 'Controleren…'")
uit = vang(w.toestaan)
klopt(uit == [], "twee keer drukken stuurt het niet twee keer")
w.verwerk({"soort": "mislukt"})
w.verwerk({"soort": "vraag", "tekst": "Wachtwoord", "zichtbaar": False})
klopt(w.fout.isVisible() and "klopt niet" in w.fout.text() and w.veld.text() == "" and w.veld.isEnabled(),
      "fout wachtwoord: een rode zin, het veld leeg, nog eens")
w.oog.setChecked(True)
klopt(w.veld.echoMode() == w.veld.EchoMode.Normal, "het oogje laat het wachtwoord zien")
w.verwerk({"soort": "vraag", "tekst": "Code", "zichtbaar": True})
klopt(w.vraag.text() == "Code" and w.veld.echoMode() == w.veld.EchoMode.Normal, "een zichtbare vraag (een code)")
w.verwerk({"soort": "info", "tekst": "Leg je vinger op de lezer"})
klopt("vinger" in w.fout.text(), "een bericht van PAM staat in beeld")
w.verwerk({"soort": "gelukt"})
klopt(w.klaar and not w.isVisible(), "gelukt: het venster gaat dicht")

w = nieuw(2)
klopt(w.kies_wie.isVisible() and w.kies_wie.count() == 2 and not w.naam.isVisible(), "twee beheerders: een keuzelijst")
uit = vang(lambda: w.ander_gekozen(1))
klopt(uit == [{"soort": "gebruiker", "index": 1}], "een andere beheerder: de dienst hoort het")
klopt(w.titel.text() == "Het wachtwoord van een beheerder is nodig" and "beheer" in w.vraag.text(),
      "iemand anders: 'het wachtwoord van een beheerder'")
from PySide6.QtTest import QTest  # noqa: E402

uit = vang(lambda: QTest.keyClick(w, ww.Qt.Key.Key_Escape))
klopt(uit == [{"soort": "annuleer"}] and w.klaar, "Esc: annuleren")
w = nieuw()
uit = vang(w.close)
klopt(uit == [{"soort": "annuleer"}], "het venster dichtdoen = annuleren")
w = nieuw()
w.verwerk({"soort": "stop"})
klopt(w.klaar, "polkit stopt: het venster gaat dicht")

# Het echte venster als los proces: het zegt 'getoond', en gaat dicht als de dienst stopt (stdin dicht).
p = subprocess.Popen([sys.executable, str(SF / "usr/bin/bugos-wachtwoord")], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, text=True, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
p.stdin.write(json.dumps(b) + "\n")
p.stdin.flush()
eerste = p.stdout.readline()
p.stdin.close()
try:
    code = p.wait(15)
except subprocess.TimeoutExpired:
    p.kill()
    code = None
klopt(json.loads(eerste or "{}") == {"soort": "getoond"}, "los gestart: 'getoond'")
klopt(code == 0, "stdin dicht (de dienst is weg): het venster stopt vanzelf")

# ------------------------------------------------------------------ 3. het vangnet
print("== 3. vangnet")
GI_PY = os.environ.get("BUGOS_GI_PYTHON", sys.executable)
heeft_polkit_gi = subprocess.run([GI_PY, "-c", "import gi; gi.require_version('Polkit','1.0'); "
                                  "gi.require_version('PolkitAgent','1.0'); from gi.repository import Polkit"],
                                 capture_output=True).returncode == 0
RT = TMP / "rt"
RT.mkdir()
NEP_KDE = TMP / "nep-kde-agent"
NEP_KDE.write_text(f"#!/bin/sh\necho kde >> {TMP}/kde-gestart\n", encoding="utf-8")
NEP_KDE.chmod(0o755)
env = {**os.environ, "XDG_RUNTIME_DIR": str(RT), "BUGOS_KDE_POLKIT_AGENT": str(NEP_KDE)}
if heeft_polkit_gi:
    r = subprocess.run([GI_PY, str(SF / "usr/libexec/bugos-polkit-agent")], capture_output=True, text=True, timeout=30,
                       env={**env, "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={TMP}/geen-bus"})
    klopt((TMP / "kde-gestart").exists() and (RT / "bugos-wachtwoord-noodstand").exists(),
          "polkit niet te bereiken: noodstand aan, het venster van KDE start (exec)")
else:
    print("OVERGESLAGEN: geen python met Polkit/PolkitAgent (gi)")
(RT / "bugos-wachtwoord-noodstand").unlink(missing_ok=True)
r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import runpy; "
                    "sys.modules['gi'] = None; runpy.run_path(sys.argv[2], run_name='__main__')",
                    str(PY), str(SF / "usr/libexec/bugos-polkit-agent")],
                   capture_output=True, text=True, timeout=30, env={**env, "BUGOS_POLKIT_GEEN_KDE": "1"})
klopt(r.returncode == 3 and "ontbreekt" in r.stderr and (RT / "bugos-wachtwoord-noodstand").exists(),
      "zonder python3-gi: noodstand aan, stoppen (code 3) zodat systemd de reserve start")
(RT / "bugos-wachtwoord-noodstand").unlink()

OF_KDE = SF / "usr/libexec/bugos-wachtwoord-of-kde"
NEP_EIGEN = TMP / "nep-eigen-agent"
NEP_EIGEN.write_text(f"#!/bin/sh\necho eigen >> {TMP}/gestart\n", encoding="utf-8")
NEP_EIGEN.chmod(0o755)
NEP_KDE.write_text(f"#!/bin/sh\necho kde >> {TMP}/gestart\n", encoding="utf-8")
wenv = {**env, "BUGOS_POLKIT_AGENT_BIN": str(NEP_EIGEN)}


def start_of_kde() -> str:
    (TMP / "gestart").unlink(missing_ok=True)
    subprocess.run(["bash", str(OF_KDE)], env=wenv, capture_output=True, timeout=10)
    return (TMP / "gestart").read_text().strip() if (TMP / "gestart").exists() else ""


klopt([start_of_kde() for _ in range(3)] == ["eigen"] * 3, "de eerste drie starts: het venster van BugOS")
klopt(start_of_kde() == "kde" and (RT / "bugos-wachtwoord-noodstand").exists(),
      "de vierde start binnen twee minuten: KDE, en de noodstand staat aan")
klopt(start_of_kde() == "kde", "in de noodstand: KDE")
(RT / "bugos-wachtwoord-noodstand").unlink()
(RT / "bugos-wachtwoord-starts").write_text("1\n2\nkapot\n", encoding="utf-8")
klopt(start_of_kde() == "eigen", "oude starts (en rommel) tellen niet")
wenv["BUGOS_POLKIT_AGENT_BIN"] = str(TMP / "bestaat-niet")
klopt(start_of_kde() == "kde", "zonder onze agent: KDE")

# ------------------------------------------------------------------ 4. de echte weg (polkit en PAM)
print("== 4. echt: polkit en PAM")
if not os.environ.get("BUGOS_POLKIT_ECHT"):
    print("OVERGESLAGEN: zet BUGOS_POLKIT_ECHT=1 (als root, met polkitd), zie de uitleg bovenaan")
elif os.getuid() != 0 or not heeft_polkit_gi or not shutil.which("pkcheck") or not shutil.which("runuser"):
    print("OVERGESLAGEN: niet als root, of geen pkcheck, runuser of python met Polkit (gi)")
    fouten += 1
else:
    admin = "sudo" if any(g.gr_name == "sudo" for g in grp.getgrall()) else "wheel"
    for naam, extra in (("bugie", ["-G", admin]), ("klant", [])):
        if subprocess.run(["id", naam], capture_output=True).returncode:
            subprocess.run(["useradd", "-m", "-c", "Bugie de Bug" if naam == "bugie" else "", *extra, naam],
                           check=True)
    subprocess.run(["chpasswd"], input="bugie:geheim123\n", text=True, check=True)
    NEP_UI = TMP / "nep_ui.py"
    NEP_UI.write_text("""
import json, os, sys
overslaan = 0
woorden = [w for w in os.environ.get("NEP_WACHTWOORDEN", "").split(",") if w]
log = open(os.environ["NEP_LOG"], "a")
for regel in sys.stdin:
    b = json.loads(regel)
    log.write(json.dumps(b) + "\\n"); log.flush()
    if b["soort"] == "begin":
        print(json.dumps({"soort": "getoond"}), flush=True)
        namen = [g["naam"] for g in b["gebruikers"]]
        if "bugie" in namen and namen.index("bugie") != 0:
            print(json.dumps({"soort": "gebruiker", "index": namen.index("bugie")}), flush=True)
            overslaan = 1
    elif b["soort"] == "vraag" and overslaan:
        overslaan -= 1
    elif b["soort"] == "vraag":
        w = woorden.pop(0) if woorden else "ANNULEER"
        print(json.dumps({"soort": "annuleer"} if w == "ANNULEER" else {"soort": "antwoord", "tekst": w}), flush=True)
    elif b["soort"] in ("gelukt", "stop"):
        break
""", encoding="utf-8")

    def echt(wachtwoorden: str) -> tuple[int, list[str]]:
        klant_map = TMP / "klant"
        klant_map.mkdir(exist_ok=True)
        klant_map.chmod(0o777)   # de gewone gebruiker 'klant' schrijft hier zijn pid
        pidf, gaf, log = klant_map / "pid", klant_map / "go", TMP / "log"
        for f in (pidf, gaf, log):
            f.unlink(missing_ok=True)
        klant = subprocess.Popen(["runuser", "-u", "klant", "--", "bash", "-c",
                                  f'echo $$ > {pidf}; while [ ! -e {gaf} ]; do sleep 0.1; done; exec pkcheck '
                                  '--action-id org.freedesktop.hostname1.set-static-hostname --process $$ '
                                  '--allow-user-interaction'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        eind = time.time() + 15
        while (not pidf.exists() or not pidf.read_text().strip()) and time.time() < eind:
            time.sleep(0.05)
        if not pidf.exists():
            klant.kill()
            return -2, []
        agent = subprocess.Popen([GI_PY, str(SF / "usr/libexec/bugos-polkit-agent")], stderr=subprocess.PIPE, text=True,
                                 env={**env, "BUGOS_POLKIT_PROCES": pidf.read_text().strip(),
                                      "BUGOS_POLKIT_GEEN_KDE": "1", "NEP_WACHTWOORDEN": wachtwoorden,
                                      "NEP_LOG": str(log), "BUGOS_WACHTWOORD_UI": f"{GI_PY} {NEP_UI}"})
        eind = time.time() + 10
        while time.time() < eind and "wacht op polkit" not in (agent.stderr.readline() or "wacht op polkit"):
            pass
        gaf.touch()
        try:
            code = klant.wait(30)
        except subprocess.TimeoutExpired:
            klant.kill()
            code = -1
        agent.terminate()
        agent.wait(5)
        soorten = [json.loads(r)["soort"] for r in log.read_text().splitlines()] if log.exists() else []
        return code, soorten

    code, soorten = echt("geheim123")
    klopt(code == 0 and soorten[-1] == "gelukt", f"het goede wachtwoord: polkit geeft toestemming ({code}, {soorten})")
    code, soorten = echt("fout,geheim123")
    klopt(code == 0 and "mislukt" in soorten and soorten[-1] == "gelukt",
          f"eerst fout, dan goed: 'mislukt', dan toestemming ({code}, {soorten})")
    code, soorten = echt("fout,ANNULEER")
    klopt(code == 3 and soorten[-1] == "stop", f"fout, dan Annuleren: geen toestemming ({code}, {soorten})")

# ------------------------------------------------------------------ 5. de bestanden eromheen
print("== 5. bestanden in het image")
dropin = (SF / "usr/lib/systemd/user/plasma-polkit-agent.service.d/50-bugos-wachtwoord.conf").read_text()
klopt("ExecStart=\nExecStart=/usr/libexec/bugos-wachtwoord-of-kde" in dropin and "Type=simple" in dropin,
      "plasma-polkit-agent.service start bugos-wachtwoord-of-kde")
style = (ROOT / "build_files/style.sh").read_text(encoding="utf-8")
klopt("/usr/libexec/bugos-kde-polkit-agent" in style, "style.sh legt de link naar het venster van KDE (de reserve)")
regels = (SF / "etc/xdg/kwinrulesrc").read_text(encoding="utf-8")
klopt("rules=bugos-wachtwoord,bugos-kiezen" in regels and regels.count("fsplevelrule=2") == 2,
      "KWin: het wachtwoordvenster en Openen/Opslaan krijgen meteen de focus")
for pad in ("usr/bin/bugos-wachtwoord", "usr/libexec/bugos-polkit-agent", "usr/libexec/bugos-wachtwoord-of-kde"):
    klopt(os.access(SF / pad, os.X_OK), f"{pad} is uitvoerbaar")
bron = (SF / "usr/libexec/bugos-polkit-agent").read_text(encoding="utf-8")
klopt("print(" not in bron.split("def _regel_binnen")[1].split("def klaar")[0],
      "het wachtwoord komt nooit in een log (geen print bij het doorgeven)")

print()
print("Alles goed" if fouten == 0 else f"{fouten} fout(en)")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fouten else 0)
