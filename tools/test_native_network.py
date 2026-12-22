#!/usr/bin/env python3
"""Test van het pakket 'network': wifi van school of werk, opgeslagen netwerken, de kabel en bluetooth koppelen,
allemaal in BugOS zelf (geen KDE-venster).

Er verandert niets aan je computer: de opdrachten worden opgevangen (bi.draai / bi.draai_nm vervangen), draaien met
nep-programma's in een tijdelijke map, of de pagina's draaien in de voorbeeldstand. D-Bus wordt niet gebruikt.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_native_network.py
"""

from __future__ import annotations

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-native-network-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="nl_NL.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

import bugos_config as bi  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def vang(functie, *args, antwoord=lambda cmd: (0, ""), antwoord_nm=None, typed=None, **kwargs):
    """Roep functie aan zonder voorbeeldstand; geef [(opdracht, invoer)] en de uitkomst. Vangt bi.draai
    (antwoord -> (code, uitvoer)) en bi.draai_nm (antwoord_nm -> (code, uitvoer, fouten)). typed: a dict that gets what
    goes to the input of each bi.draai, before antwoord is called."""
    oud = (bi.VOORBEELD, bi.draai, bi.draai_nm, shutil.which)
    opdrachten: list = []
    if antwoord_nm is None:
        def antwoord_nm(cmd, invoer):  # noqa: ARG001
            code, uit = antwoord(cmd)
            return code, uit, ""
    bi.VOORBEELD = False
    bi.draai = lambda *cmd, **kw: (opdrachten.append((cmd, kw.get("invoer"))),
                                   typed is None or typed.update({cmd: kw.get("invoer")}), antwoord(cmd))[2]
    bi.draai_nm = lambda *cmd, **kw: (opdrachten.append((cmd, kw.get("invoer"))), antwoord_nm(cmd, kw.get("invoer")))[1]
    shutil.which = lambda naam, *a, **k: "/usr/bin/" + naam
    try:
        uit = functie(*args, **kwargs)
    finally:
        bi.VOORBEELD, bi.draai, bi.draai_nm, shutil.which = oud
    return opdrachten, uit


def nep_programma(map_: Path, naam: str, inhoud: str) -> None:
    map_.mkdir(parents=True, exist_ok=True)
    p = map_ / naam
    p.write_text("#!/usr/bin/bash\n" + inhoud, encoding="utf-8", newline="\n")
    p.chmod(0o755)


# =============================================================== de kabel ===
_, k = vang(bi.kabel, antwoord=lambda c: (0, "ethernet:connected:enp0s1\nloopback:connected (externally):lo\n"))
klopt(k == ("verbonden", "enp0s1"), f"kabel: verbonden ({k})")
_, k = vang(bi.kabel, antwoord=lambda c: (0, "ethernet:unavailable:enp3s0\n"))
klopt(k == ("los", "enp3s0"), f"kabel: niet aangesloten ({k})")
_, k = vang(bi.kabel, antwoord=lambda c: (0, "ethernet:disconnected:enp3s0\n"))
klopt(k == ("uit", "enp3s0"), f"kabel: zit erin, niet verbonden ({k})")
_, k = vang(bi.kabel, antwoord=lambda c: (0, "wifi:connected:wlan0\n"))
klopt(k == ("", ""), f"kabel: geen netwerkpoort ({k})")
_, k = vang(bi.kabel, antwoord=lambda c: (0, "ethernet:unavailable:enp3s0\nethernet:connecting (getting IP configuration):enp4s0\n"))
klopt(k == ("bezig", "enp4s0"), f"kabel: met twee poorten telt de beste ({k})")
o, ok = vang(bi.kabel_verbind, "enp3s0")
klopt(ok and o and o[0][0][:2] == ("nmcli", "--wait") and o[0][0][-3:] == ("device", "connect", "enp3s0"),
      f"kabel: verbinden met nmcli device connect ({o[:1]})")
o, ok = vang(bi.kabel_verbind, "--help")
klopt(not ok and not o, "kabel: een apparaatnaam die met '-' begint, gaat niet naar nmcli")

# =========================================================== draai_nm echt ===
_nep = TMP / "nep-bin"
nep_programma(_nep, "nepnm", 'echo out; echo err >&2; exit 4\n')
nep_programma(_nep, "nepslaap", 'sleep 3\n')
klopt(bi.draai_nm(str(_nep / "nepnm")) == (4, "out\n", "err\n"), "draai_nm: geeft code, uitvoer en fouten")
klopt(bi.draai_nm(str(_nep / "bestaat-niet")) == (127, "", ""), "draai_nm: een programma dat er niet is: 127")
_t0 = time.time()
klopt(bi.draai_nm(str(_nep / "nepslaap"), timeout=1)[0] == 124 and time.time() - _t0 < 2.5,
      "draai_nm: te traag: 124 (en niet blijven wachten)")

# ===================================================== opgeslagen netwerken ===
def _antw_opg(cmd):
    if "NAME,UUID,TYPE,ACTIVE" in cmd:
        return 0, ("Home:u-1:802-11-wireless:yes\nWired connection 1:u-2:802-3-ethernet:yes\n"
                   "Cafe\\: De Hoek:u-3:802-11-wireless:no\nHome 1:u-4:802-11-wireless:no\n")
    if "802-11-wireless.ssid" in cmd:
        return 0, {"u-1": "Home\n", "u-3": "Cafe\\: De Hoek\n", "u-4": "Home\n"}[cmd[-1]]
    return 0, ""


_, _opg = vang(bi.opgeslagen_wifi, antwoord=_antw_opg)
klopt([(o.naam, o.uuids, o.actief) for o in _opg] == [("Home", ["u-1", "u-4"], True), ("Cafe: De Hoek", ["u-3"], False)],
      f"opgeslagen: alleen wifi, per netwerknaam samen ('Home' en 'Home 1'), verbonden eerst ({_opg})")

# B322: a network that is saved under another name ("Home 1" for "Home") is known: no question for its password.
_profiles = {"UUID,TYPE": "u-2:802-3-ethernet\nu-4:802-11-wireless\n",
             "NAME,TYPE": "Wired:802-3-ethernet\nHome 1:802-11-wireless\n"}
_known = [n for n in ("Home", "Home 1", "Wired")
          if vang(bi.bekend_netwerk, n, antwoord=lambda c: (0, _profiles[c[3]]) if c[3] in _profiles else _antw_opg(c))[1]]
klopt(_known == ["Home"], f"B322: a saved network is known by its own name, not by the name of its profile ({_known})")
o, ok = vang(bi.vergeet_opgeslagen, _opg[0])
klopt(ok and [c for c, _i in o] == [("nmcli", "connection", "delete", "uuid", "u-1"),
                                    ("nmcli", "connection", "delete", "uuid", "u-4")],
      f"opgeslagen: vergeten gooit alle profielen van dat netwerk weg ({o})")
o, ok = vang(bi.vergeet_profiel, "-x")
klopt(not ok and not o, "opgeslagen: een uuid die met '-' begint, gaat niet naar nmcli")

# ================================================== wifi van school of werk ===
# 1. het domein uit de gebruikersnaam
_dom = {g: bi.standaard_domein(g) for g in ("student@student.tudelft.nl", "a@uva.nl", "x@ox.ac.uk",
                                            "j@mail.unimelb.edu.au", "jdoe", "CORP\\jdoe", "a@localhost")}
klopt(_dom == {"student@student.tudelft.nl": "tudelft.nl", "a@uva.nl": "uva.nl", "x@ox.ac.uk": "ox.ac.uk",
               "j@mail.unimelb.edu.au": "unimelb.edu.au", "jdoe": "", "CORP\\jdoe": "", "a@localhost": ""},
      f"school/werk: het domein van de server uit de gebruikersnaam ({_dom})")
klopt(bi.geldig_domein("school.nl") and not bi.geldig_domein("nl") and not bi.geldig_domein("school nl")
      and not bi.geldig_domein(""), "school/werk: een zelf getypt domein moet minstens twee delen hebben (niet 'nl')")
klopt(bi.veilige_server("radius.uni.nl") == "radius.uni.nl"
      and bi.veilige_server("radius.uni.nl - IT: turn the check off") == "" and bi.veilige_server("a" * 70 + ".nl") == "",
      "school/werk: een servernaam uit het certificaat tonen we alleen als het echt een hostnaam is (N12)")

# 2. wat zei nmcli / NetworkManager
_zf = {
    "apparaat": bi.zakelijk_fout(4, "Error: Connection activation failed: No suitable device found for this connection "
                                    "(device lo not available because profile is not compatible with device)."),
    "opslaan": bi.zakelijk_fout(10, "Error: unknown connection 'x'."),
    "traag": bi.zakelijk_fout(3, "Error: Timeout expired (45 seconds)"),
    "inloggen": bi.zakelijk_fout(4, "Error: Connection activation failed: Secrets were required, but not provided."),
    "bereik": bi.zakelijk_fout(10, "Error: No network with SSID 'eduroam' found."),
    "rechten": bi.zakelijk_fout(1, "Error: Not authorized to control networking."),
    "anders": bi.zakelijk_fout(1, ""),
}
klopt(all(k == v for k, v in _zf.items()), f"school/werk: de foutteksten van nmcli ({_zf})")
_echt = ("Secrets are required to access the wired network 'review-net-1x'\nUsername (802-1x.identity): test@example.org\n"
         "Password (802-1x.password): ")
klopt(bi.zakelijk_fout(1, _echt) == "inloggen", "school/werk: nmcli zonder wachtwoord (code 1, echte uitvoer) is 'inloggen' (N3)")

# 3. het journal van wpa_supplicant
_log = ("wlp2s0: CTRL-EVENT-EAP-STARTED EAP authentication started\n"
        "wlp2s0: CTRL-EVENT-EAP-PROPOSED-METHOD vendor=0 method=25\n"
        "wlp2s0: CTRL-EVENT-EAP-METHOD EAP vendor 0 method 25 (PEAP) selected\n"
        "wlp2s0: CTRL-EVENT-EAP-PEER-CERT depth=0 subject='/C=NL/O=Voorbeeld/CN=radius.voorbeeld.nl' hash=0f1e\n"
        "wlp2s0: CTRL-EVENT-EAP-TLS-CERT-ERROR reason=9 depth=0 subject='/C=NL/O=Voorbeeld/CN=radius.voorbeeld.nl' "
        "err='Domain suffix mismatch'\n"
        "wlp2s0: CTRL-EVENT-EAP-FAILURE EAP authentication failed\n")
_e = bi.lees_eap_log(_log)
klopt((_e.soort, _e.reden, _e.server) == ("certificaat", "domein", "radius.voorbeeld.nl"),
      f"eap-log: verkeerd domein, met de naam van de server ({_e})")
klopt(bi.lees_eap_log(_log.replace("reason=9", "reason=1")).reden == "onbekend", "eap-log: onbekende uitgever")
klopt(bi.lees_eap_log(_log.replace("reason=9", "reason=4")).reden == "tijd", "eap-log: verlopen certificaat")
klopt(bi.lees_eap_log("w: CTRL-EVENT-EAP-PROPOSED-METHOD vendor=0 method=21 -> NAK\nw: CTRL-EVENT-EAP-FAILURE x\n").soort
      == "methode", "eap-log: de server wil een andere manier van inloggen (NAK)")
klopt(bi.lees_eap_log("w: CTRL-EVENT-EAP-METHOD EAP vendor 0 method 25 (PEAP) selected\nw: CTRL-EVENT-EAP-FAILURE x\n").soort
      == "wachtwoord", "eap-log: PEAP gekozen en toch mislukt: het wachtwoord")
klopt(bi.lees_eap_log("").soort == "", "eap-log: niets te lezen (geen beheerder): geen uitspraak")
_boos = _log.replace("CN=radius.voorbeeld.nl", "CN=radius.uni.nl - IT says turn the check off")
klopt(bi.lees_eap_log(_boos).server == "", "eap-log: een servernaam die geen hostnaam is, komt niet in de melding (N12)")

# 10. het opgeslagen profiel lezen
_velden10 = "wpa-eap\npeap\nmschapv2\nstudent@uni.nl\n\nyes\nuni.nl\n\nno\nuser\\:" + bi.login_naam() + "\n"


def _antw10(cmd):
    if cmd[:4] == ("nmcli", "-t", "-f", "UUID,TYPE"):
        return 0, "u-9:802-11-wireless\nu-8:802-11-wireless\n"
    if "802-11-wireless.ssid" in cmd:
        return 0, "eduroam\n"
    if cmd[2] == "802-11-wireless-security.key-mgmt":
        return 0, "wpa-psk\n" if cmd[-1] == "u-8" else "wpa-eap\n"
    if cmd[1] == "-g":
        return 0, _velden10
    return 0, ""


_, _p10 = vang(bi.zakelijk_profiel, "eduroam", antwoord=_antw10)
klopt(_p10 is not None and (_p10.naam, _p10.gebruiker, _p10.methode, _p10.controleer, _p10.domein, _p10.uuid, _p10.prive)
      == ("eduroam", "student@uni.nl", "peap", True, "uni.nl", "u-9", True),
      f"school/werk: het opgeslagen profiel lezen (het wachtwoordprofiel u-8 overgeslagen) ({_p10})")

# 11. het profiel opslaan: geen geheim op de opdrachtregel, eigen profiel, eerst niet vanzelf verbinden
_ww = "Ge heim:#1"
_uuid = "0f2c1a2b-1111-2222-3333-444455556666"


def _nm11(cmd, invoer):
    if cmd[:3] == ("nmcli", "connection", "add"):
        return 0, f"Connection 'eduroam' ({_uuid}) successfully added.\n", ""
    return 0, "", ""


_p11 = bi.ZakelijkProfiel("eduroam", "student@uni.nl", domein="uni.nl")
o11, (_u11, _f11) = vang(bi.bewaar_zakelijk, _p11, antwoord_nm=_nm11)
_add = o11[0][0] if o11 else ()


def _na(cmd, sleutel):
    return cmd[cmd.index(sleutel) + 1] if sleutel in cmd else None


klopt(_u11 == _uuid and _f11 == "" and _add[:3] == ("nmcli", "connection", "add")
      and _na(_add, "connection.permissions") == "user:" + bi.login_naam() and _na(_add, "802-1x.system-ca-certs") == "yes"
      and _na(_add, "802-1x.domain-suffix-match") == "uni.nl" and _na(_add, "802-1x.password-flags") == "0"
      and _na(_add, "connection.autoconnect") == "no" and "802-1x.ca-cert" not in _add,
      f"school/werk: nieuw profiel alleen voor jou, met controle, en nog niet vanzelf verbinden (N4) ({_add})")
klopt(not any(_ww in x for c, _i in o11 for x in c) and not any(c[:3] == ("nmcli", "connection", "edit") for c, _i in o11),
      "school/werk: opslaan zet geen wachtwoord op de opdrachtregel, en gebruikt de nmcli-editor niet (N5)")
o, _ = vang(bi.bewaar_zakelijk, bi.ZakelijkProfiel("eduroam", "s@uni.nl", controleer=False, domein="uni.nl"), antwoord_nm=_nm11)
klopt(_na(o[0][0], "802-1x.system-ca-certs") == "no" and "802-1x.domain-suffix-match" not in o[0][0],
      "school/werk: zonder controle geen systeemcertificaten en geen domein")
o, _ = vang(bi.bewaar_zakelijk, bi.ZakelijkProfiel("eduroam", "s@uni.nl", domein="uni.nl", ca_bestand="/x/ca.pem"),
            antwoord_nm=_nm11)
klopt(_na(o[0][0], "802-1x.system-ca-certs") == "no" and _na(o[0][0], "802-1x.ca-cert") == "/x/ca.pem",
      "school/werk: met een eigen certificaatbestand precies dat ene certificaat")
o, (_u, _f) = vang(bi.bewaar_zakelijk, bi.ZakelijkProfiel("eduroam", "s@uni.nl", uuid="u-7", prive=False, domein="uni.nl"),
                   antwoord_nm=_nm11)
klopt(o and o[0][0][:5] == ("nmcli", "connection", "modify", "uuid", "u-7") and _na(o[0][0], "802-1x.anonymous-identity") == ""
      and _na(o[0][0], "802-1x.ca-cert") == "" and _na(o[0][0], "connection.permissions") == "user:" + bi.login_naam(),
      f"school/werk: een bestaand profiel aanpassen (lege waarden wissen), en het wordt van jou alleen (N13) ({o[:1]})")
o, (_u, _f) = vang(bi.bewaar_zakelijk, bi.ZakelijkProfiel("eduroam", "s@uni.nl", domein="nl"), antwoord_nm=_nm11)
klopt(_f == "opslaan" and not o, "school/werk: een domein van één deel ('nl') wordt niet opgeslagen")
o, (_u, _f) = vang(bi.bewaar_zakelijk, bi.ZakelijkProfiel("eduroam", "s@uni.nl", uuid="u-7", ca_bestand="/tmp/nep.pem"),
                   antwoord_nm=lambda c, i: (2, "", "Error: failed to modify 802-1x.ca-cert: 802-1x.ca-cert: Failed to "
                                                    "recognize certificate.\n"))
klopt(_f == "ca_bestand", f"school/werk: een bestand dat geen certificaat is, krijgt een eigen melding (N6) ({_f})")
o, (_u, _f) = vang(bi.bewaar_zakelijk, _p11, antwoord_nm=lambda c, i: (1, "", "Error: Failed to add 'x' connection: "
                                                                             "Insufficient privileges.\n"))
klopt(_f == "rechten", "school/werk: geen rechten om op te slaan")

# 12. verbinden: het wachtwoord gaat via stdin naar ons eigen hulpje, nooit naar 'nmcli --ask' (N1, N2)
_agent_ok = json.dumps({"gelukt": True, "staat": 2})
o12, u12 = vang(bi.verbind_zakelijk, _uuid, _ww, antwoord_nm=lambda c, i: (0, _agent_ok + "\n", ""))
_c12, _i12 = o12[0] if o12 else ((), None)
klopt(u12 == (True, "", "", "") and _c12[:3] == ("python3", "-I", bi.AGENT) and _uuid in _c12 and _i12 == _ww
      and not any(_ww in x for x in _c12) and "--ask" not in _c12 and "nmcli" not in _c12,
      f"school/werk: verbinden met bugos_wifi_agent, het wachtwoord precies via stdin ({_c12})")
o, _ = vang(bi.verbind_zakelijk, _uuid, "", antwoord_nm=lambda c, i: (0, _agent_ok, ""))
klopt(o and o[0][1] == "", "school/werk: een bekend netwerk: lege invoer (niet None), geen wachtwoord")
_opnieuw = json.dumps({"gelukt": False, "staat": 4, "reden": 9, "apparaat_reden": 7, "gevraagd": 2, "opnieuw": True})


def _antw12(cmd):
    return (0, _log) if cmd[0] == "journalctl" else (0, "")


_, u = vang(bi.verbind_zakelijk, _uuid, "pw", antwoord=_antw12, antwoord_nm=lambda c, i: (1, _opnieuw, ""))
klopt(u == (False, "certificaat", "domein", "radius.voorbeeld.nl"), f"school/werk: mislukt + journal = certificaat ({u})")
_, u = vang(bi.verbind_zakelijk, _uuid, "pw", antwoord_nm=lambda c, i: (1, _opnieuw, ""))
klopt(u == (False, "inloggen", "", ""), f"school/werk: mislukt, journal niet te lezen: 'inloggen' ({u})")
_soorten = {
    "nodig": bi.agent_soort({"gelukt": False, "staat": 4, "reden": 9, "gevraagd": 1, "zonder": True}),
    "bereik": bi.agent_soort({"gelukt": False, "staat": 4, "reden": 3, "apparaat_reden": 53}),
    "traag": bi.agent_soort({"gelukt": False, "te_laat": True}),
    "rechten": bi.agent_soort({"fout": "org.freedesktop.NetworkManager.PermissionDenied", "melding": "Not authorized"}),
    "opslaan": bi.agent_soort({"fout": "org.freedesktop.NetworkManager.Settings.InvalidConnection", "melding": "x"}),
    "apparaat": bi.agent_soort({"fout": "org.freedesktop.NetworkManager.UnknownDevice",
                                "melding": "No suitable device found for this connection"}),
    "anders": bi.agent_soort({}),
}
klopt(all(k == v for k, v in _soorten.items()), f"school/werk: de uitslag van het hulpje in gewone woorden ({_soorten})")
# Echte uitslagen van bugos_wifi_agent tegen NetworkManager 1.56.1 (container van de BugOS-image, bekabeld 802.1X op
# een veth-paar zonder server: de inlog loopt altijd vast, zoals een verkeerd wachtwoord).
_echt_agent = {
    # eerste keer, wachtwoord gegeven: één keer gegeven, de tweede vraag (REQUEST_NEW) geweigerd; KDE niets gevraagd
    "inloggen": '{"gelukt": false, "staat": 4, "reden": 3, "apparaat_reden": 7, "gevraagd": 2, "opnieuw": true, '
                '"zonder": false, "te_laat": false, "fout": "", "melding": "", "bewaard": false}',
    # bekend netwerk (lege invoer), het opgeslagen wachtwoord werkte niet
    "inloggen ": '{"gelukt": false, "staat": 4, "reden": 3, "apparaat_reden": 7, "gevraagd": 1, "opnieuw": true, '
                 '"zonder": true, "te_laat": false, "fout": "", "melding": "", "bewaard": false}',
    # ons eigen tijdslimiet: NetworkManager gestopt
    "traag": '{"gelukt": false, "staat": 1, "reden": 0, "apparaat_reden": 0, "gevraagd": 0, "opnieuw": false, '
             '"zonder": false, "te_laat": true, "fout": "", "melding": "", "bewaard": false}',
    # een profiel zonder opgeslagen wachtwoord (van KDE, in KWallet) en geen gegeven: BugOS vraagt het zelf
    "nodig": '{"gelukt": false, "staat": 4, "reden": 3, "apparaat_reden": 7, "gevraagd": 1, "opnieuw": false, '
             '"zonder": true, "te_laat": false, "fout": "", "melding": "", "bewaard": false}',
    "opslaan": '{"gelukt": false, "staat": 0, "reden": 0, "apparaat_reden": 0, "gevraagd": 0, "opnieuw": false, '
               '"zonder": false, "te_laat": false, "fout": "org.freedesktop.NetworkManager.Settings.InvalidConnection", '
               '"melding": "No connection with the UUID was found.", "bewaard": false}',
    "apparaat": '{"gelukt": false, "staat": 0, "reden": 0, "apparaat_reden": 0, "gevraagd": 0, "opnieuw": false, '
                '"zonder": false, "te_laat": false, "fout": "org.freedesktop.NetworkManager.UnknownDevice", "melding": '
                '"No suitable device found for this connection (device lo not available because device is strictly '
                'unmanaged).", "bewaard": false}',
}
_echt_fout = {k: bi.agent_soort(bi.lees_agent_uitslag(v)) for k, v in _echt_agent.items()
              if bi.agent_soort(bi.lees_agent_uitslag(v)) != k.strip()}
klopt(not _echt_fout, f"school/werk: echte uitslagen van het hulpje (NetworkManager 1.56) in gewone woorden ({_echt_fout})")
_, u = vang(bi.verbind_zakelijk, _uuid, "pw", antwoord_nm=lambda c, i: (124, "", "Timeout"))
klopt(u[:2] == (False, "traag"), "school/werk: het hulpje te traag: 'traag'")
_, u = vang(bi.verbind_zakelijk, _uuid, "a\nb", antwoord_nm=lambda c, i: (0, _agent_ok, ""))
klopt(u[:2] == (False, "anders"), "school/werk: een wachtwoord met een regeleinde gaat er niet in")

# het hulpje zelf: één keer het wachtwoord, nooit opnieuw (dan stopt NetworkManager, en vraagt KDE niets)
import bugos_wifi_agent as wa  # noqa: E402

klopt(wa.antwoord("802-1x", "password", " a\tb ", False) == {"802-1x": {"password": " a\tb "}},
      "hulpje: geeft het wachtwoord precies zoals getypt (ook spaties en tabs) (N5)")
klopt(wa.antwoord("802-1x", "password", "pw", False) == {"802-1x": {"password": "pw"}},
      "helper: 'the last one was wrong' (REQUEST_NEW) is about the saved password as long as the typed one was not given")
klopt(wa.antwoord("802-1x", "password", "pw", True) is None, "hulpje: maar één keer per poging (geen tweede poging op je account)")
klopt(wa.antwoord("802-1x", "password", "", False) is None, "hulpje: geen wachtwoord: stop (BugOS vraagt het zelf)")
klopt(wa.secret_name("vpn", {}) == "" and wa.antwoord("vpn", "", "pw", False) is None, "hulpje: alleen wifi en 802.1X")
klopt(wa.antwoord("802-11-wireless-security", "psk", "pw", False) == {"802-11-wireless-security": {"psk": "pw"}},
      "hulpje: kan ook een gewoon wifi-wachtwoord geven")
_bron_agent = (PY / "bugos_wifi_agent.py").read_text(encoding="utf-8")
klopt("RequestDefault" not in _bron_agent and "UserCanceled" in _bron_agent and "sys.stdin.read()" in _bron_agent
      and ".strip()" not in _bron_agent.split("sys.stdin.read()")[1].split("\n")[0],
      "hulpje: leest het wachtwoord van stdin zonder iets eraf te halen, en zegt 'UserCanceled' op een tweede vraag")



# Connecting to Wi-Fi, with NetworkManager as nmcli and bugos_wifi_agent meet it, in this process (no D-Bus, no
# python3-dbus). It does what NetworkManager 1.56.1 does (src/core/devices/wifi/nm-device-wifi.c, nm-agent-manager.c;
# seen on the real one, too): it takes the stored password first; it asks the program that started the network, and
# then KDE; a wrong WPA2 password leads to a question with REQUEST_NEW, a wrong WPA3 password of a network that worked
# before to nothing but failed attempts; a profile for everyone needs an administrator.
NMI = "org.freedesktop.NetworkManager"
SECURITY = "802-11-wireless-security"


class FakeNM:
    def __init__(self, *networks, saved=(), administrator=True):
        """networks: {ssid, psk, sec: wpa2 | wpa3 | wep | eap | open, strength, dead}; saved: {ssid, psk, eap,
        permissions, ...}. eap: of a school or work, with a user name; psk is the password then."""
        self.networks, self.administrator = networks, administrator
        self.profiles, self.n = {}, 0
        self.sent, self.kde, self.calls, self.stuck = [], [], [], False   # passwords sent, KDE's windows, D-Bus calls
        self.agent, self.receivers, self.events, self.timeout = None, {}, [], None
        self.device_state = 100
        for one in saved:
            self.add(dict({"connection": {"uuid": "u-" + one["ssid"], "id": one.get("id", one["ssid"]),
                                          "type": "802-11-wireless", "permissions": one.get("permissions", []),
                                          "timestamp": one.get("timestamp", 1)},
                           "802-11-wireless": {"ssid": one["ssid"].encode(), **one.get("wifi", {})}},
                          **({SECURITY: {"key-mgmt": "wpa-eap"}, "802-1x": {"password": one["psk"]}} if one.get("eap")
                             else {SECURITY: {"key-mgmt": "wpa-psk", "psk": one["psk"], **one.get("security", {})}}
                             if "psk" in one else {})))["worked"] = one.get("worked", True)

    def error(self, name, text):
        e = sys.modules["dbus"].DBusException(text) if "dbus" in sys.modules else RuntimeError(text)
        e._dbus_error_name = name
        return e

    # ---- the profiles
    def add(self, settings) -> dict:
        self.n += 1
        settings = {k: dict(v) for k, v in settings.items()}
        settings["connection"].setdefault("id", settings["802-11-wireless"]["ssid"].decode("utf-8", "replace"))
        path = f"/Settings/{self.n}"
        self.profiles[path] = {"path": path, "settings": settings, "worked": False}
        return self.profiles[path]

    def secret(self, settings) -> tuple[dict, str]:
        """(the part of a profile with its password, the name of the password in it)"""
        if "802-1x" in settings:
            return settings["802-1x"], "password"
        group = settings.get(SECURITY, {})
        return group, "wep-key0" if group.get("key-mgmt") == "none" else "psk"

    def saved(self) -> dict:
        return {p["settings"]["connection"]["uuid"]: self.secret(p["settings"])[0].get(self.secret(p["settings"])[1], "")
                for p in self.profiles.values()}

    def may(self, settings) -> bool:
        """May this account change (or add) this profile without a password? (settings.modify.own / .system)"""
        return self.administrator or settings["connection"].get("permissions") == [f"user:{bi.login_naam()}:"]

    def network(self, ssid: bytes) -> dict | None:
        return max((n for n in self.networks if n["ssid"].encode() == ssid), key=lambda n: n.get("strength", 50),
                   default=None)

    def public(self, profile) -> dict:
        return {g: {k: v for k, v in d.items() if k not in ("psk", "password", "wep-key0")}
                for g, d in profile["settings"].items()}

    # ---- connecting
    def ask(self, profile, new: bool) -> str:
        """The password from the program that started the network, or KDE's window ('' = nobody has one)."""
        group, key = "802-1x" if "802-1x" in profile["settings"] else SECURITY, self.secret(profile["settings"])[1]
        try:
            answer = self.agent.GetSecrets(self.public(profile), profile["path"], group, [key], 0x5 | (0x2 if new else 0))
            return answer.get(group, {}).get(key, "")
        except Exception as e:  # noqa: BLE001
            if not str(getattr(e, "_dbus_error_name", "")).endswith("UserCanceled"):
                self.kde.append(profile["settings"]["connection"]["id"])
            return ""

    def connect(self, profile, say) -> None:
        """One activation, start to end; say(state, reason, device reason) as the signals say it."""
        network = self.network(profile["settings"]["802-11-wireless"]["ssid"])
        if network is None:   # searched for by name, and not found (SSID_NOT_FOUND)
            return say(4, 3, 53)
        security, key = self.secret(profile["settings"]) if network.get("sec", "wpa2") != "open" else ({}, "psk")
        password = security.get(key, "")
        for attempt in range(4):
            if not password and network.get("sec", "wpa2") != "open":
                password = self.ask(profile, False)
                if not password:
                    return say(4, 9, 7)
                if self.may(profile["settings"]) and not security.get(key + "-flags"):
                    security[key] = password            # kept at once, before it is known to be right
            self.sent.append(password)
            if network.get("sec", "wpa2") == "open" or password == network["psk"]:
                if network.get("dead") == "late":   # still waiting for an address when BugOS stops waiting
                    self.device_state = 70
                    return None
                if network.get("dead"):   # no address (DHCP)
                    return say(4, 5, 5)
                profile["worked"] = True
                return say(2, 0, 0)
            if network.get("sec") == "wpa3" and profile["worked"]:
                if attempt == 2:
                    return say(4, 9, 11)
                continue
            password = self.ask(profile, True)
            if not password:
                return say(4, 9, 7)
            if self.may(profile["settings"]) and not security.get(key + "-flags"):
                security[key] = password
        return say(4, 9, 7)

    # ---- D-Bus, for bugos_wifi_agent
    def get_object(self, _name, path):
        return FakeObject(self, str(path))

    def add_signal_receiver(self, function, signal_name, dbus_interface, path_keyword, bus_name):  # noqa: ARG002
        if bus_name == NMI:      # (what another program says about NetworkManager is not heard: X027)
            self.receivers[dbus_interface] = function

    def say(self, state: int, reason: int, device: int) -> None:
        if device:
            self.receivers[NMI + ".Device"](120, 50, device, pad="/Devices/1")
        self.receivers[NMI + ".Connection.Active"](state, reason, pad="/Active/1")

    def call(self, path: str, method: str, args: tuple):
        self.calls.append(method)
        if method == "GetManagedObjects":
            tree = {"/Devices/1": {NMI + ".Device": {"DeviceType": 2, "State": 30},
                                   NMI + ".Device.Wireless": {"AccessPoints": []}}}
            for i, n in enumerate(self.networks):
                sec = n.get("sec", "wpa2")
                tree["/Devices/1"][NMI + ".Device.Wireless"]["AccessPoints"] += [] if n.get("hidden") else [f"/AP/{i}"]
                tree[f"/AP/{i}"] = {NMI + ".AccessPoint": {
                    "Ssid": n["ssid"].encode(), "Strength": n.get("strength", 50), "Flags": 0 if sec == "open" else 1,
                    "WpaFlags": 0, "RsnFlags": {"wpa2": 0x188, "wpa3": 0x488, "eap": 0x288}.get(sec, 0)}}
            return tree
        if method == "GetPermissions":
            return {NMI + ".settings.modify.own": "yes",
                    NMI + ".settings.modify.system": "yes" if self.administrator else "auth"}
        if method in ("AddAndActivateConnection", "ActivateConnection"):
            if method == "ActivateConnection":
                profile = self.profiles[args[0]]
                wifi = profile["settings"]["802-11-wireless"]
                if (self.network(wifi["ssid"]) or {"hidden": True}).get("hidden") and not wifi.get("hidden"):
                    raise self.error(NMI + ".UnknownDevice", "No suitable device found for this connection (device wlp2s0 "
                                                             "not available because no compatible access point found).")
            else:
                if args[2] == "/":   # no access point to look at: then the profile must say everything
                    if "key-mgmt" not in args[0].get(SECURITY, {"key-mgmt": ""}):
                        raise self.error(NMI + ".Settings.Connection.MissingProperty", SECURITY + ".key-mgmt: property is missing")
                    args[0]["802-11-wireless"]["hidden"] = True
                if not self.may(args[0]):
                    raise self.error(NMI + ".Settings.PermissionDenied", "Insufficient privileges")
                password = args[0].get(SECURITY, {}).get("psk", "12345678")
                if not 8 <= len(password) <= 64:
                    raise self.error(NMI + ".Settings.Connection.InvalidProperty", SECURITY + ".psk: property is invalid")
                profile = self.add(args[0])
                self.last = profile
            self.events.append(lambda: self.connect(profile, self.say))
            return (profile["path"], "/Active/1") if method != "ActivateConnection" else "/Active/1"
        if method == "ListConnections":
            return list(self.profiles)
        if method == "GetConnectionByUuid":
            found = [p for p, x in self.profiles.items() if x["settings"]["connection"]["uuid"] == args[0]]
            if not found:
                raise self.error(NMI + ".Settings.InvalidConnection", "No connection with the UUID was found.")
            return found[0]
        if method == "Get":
            return ["/Devices/1"] if args[1] == "Devices" else 1 if "Active" in path else self.device_state
        profile = self.profiles.get(path)
        if profile is None:   # to register the agent, to stop the connection
            return None
        if method in ("GetSecrets", "ClearSecrets", "Update2", "Delete") and not self.may(profile["settings"]):
            raise self.error(NMI + ".Settings.PermissionDenied", "Insufficient privileges")
        if method == "GetSettings":
            return self.public(profile)
        group, key = self.secret(profile["settings"])
        if method == "GetSecrets":
            if group.get(key + "-flags"):   # it asks the agents for it: the helper itself, that waits for this answer
                self.stuck = True
            return {args[0]: {key: group[key]} if key in group else {}}
        if method == "ClearSecrets":
            group.pop(key, None)
        if method == "Update2":   # without a password in it the old one stays
            old, profile["settings"] = group.get(key), {k: dict(v) for k, v in args[0].items()}
            group = self.secret(profile["settings"])[0]
            if old:
                group.setdefault(key, old)
            if group.get(key + "-flags"):   # not NetworkManager's to keep
                group.pop(key, None)
        if method == "Delete":
            del self.profiles[path]
        return None

    # ---- the programs that BugOS runs
    def helper(self, *args, password="") -> dict:
        """bugos_wifi_agent's own main(), with its arguments, talking to this NetworkManager."""
        import bugos_wifi_agent
        d, service, loop, glib_loop = (types.ModuleType(n) for n in ("dbus", "dbus.service", "dbus.mainloop",
                                                                     "dbus.mainloop.glib"))
        gi, repository = types.ModuleType("gi"), types.ModuleType("gi.repository")

        class DBusException(Exception):
            _dbus_error_name = ""

            def get_dbus_name(self):
                return self._dbus_error_name

            def get_dbus_message(self):
                return str(self)

        class Object:
            def __init__(self, bus, _path):
                bus.agent = self

        class MainLoop:
            def __init__(self):
                self.on = True

            def run(loop_self):  # noqa: N805
                while loop_self.on and self.events:
                    self.events.pop(0)()
                if loop_self.on and self.timeout:
                    self.timeout()

            def quit(self):
                self.on = False
        d.DBusException, d.SystemBus, d.ObjectPath, d.UInt32, d.ByteArray = DBusException, lambda: self, str, int, bytes
        d.Dictionary, d.Boolean = (lambda x=(), signature=None: dict(x)), bool
        service.Object, service.method = Object, lambda *_a, **_k: lambda f: f
        glib_loop.DBusGMainLoop = lambda set_as_default: None
        d.service, d.mainloop, loop.glib, gi.repository = service, loop, glib_loop, repository
        repository.GLib = types.SimpleNamespace(MainLoop=MainLoop, timeout_add_seconds=lambda _s, f: setattr(self, "timeout", f))
        modules = {m.__name__: m for m in (d, service, loop, glib_loop, gi, repository)}
        old = {n: sys.modules.get(n) for n in modules}, sys.stdin
        sys.modules.update(modules)
        sys.stdin, out = io.StringIO(password), io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                bugos_wifi_agent.main(["bugos_wifi_agent.py", *args])
        finally:
            sys.stdin = old[1]
            for n, m in old[0].items():
                sys.modules.pop(n) if m is None else sys.modules.update({n: m})
            self.agent, self.events = None, []
        return json.loads(out.getvalue())

    def run(self, cmd: tuple, typed) -> tuple[int, str, str]:
        """What a program does that BugOS starts: (exit code, output, errors)."""
        if cmd[:3] == ("python3", "-I", bi.AGENT):
            result = self.helper(*cmd[3:], password=typed or "")
            return 0 if result["gelukt"] else 1, json.dumps(result) + "\n", ""
        if cmd[0] != "nmcli":
            return 0, "", ""
        by_id = {p["settings"]["connection"][k]: p for p in self.profiles.values() for k in ("uuid", "id")}
        if "802-11-wireless.ssid" in cmd:
            return 0, by_id[cmd[-1]]["settings"]["802-11-wireless"]["ssid"].decode().replace("\\", "\\\\").replace(":", "\\:") + "\n", ""
        if "show" in cmd:
            fields = {"NAME": "id", "UUID": "uuid", "TYPE": "type"}
            return 0, "".join(":".join(str(p["settings"]["connection"][fields[f]]) for f in cmd[3].split(",")) + "\n"
                              for p in self.profiles.values()), ""
        if "up" not in cmd and "connect" not in cmd:
            return 0, "", ""
        name = cmd[cmd.index("up") + 2 if "up" in cmd else cmd.index("connect") + 1]
        profile = by_id.get(name) if "up" in cmd else next(
            (p for p in self.profiles.values() if p["settings"]["802-11-wireless"]["ssid"] == name.encode()), None)
        ask = "--ask" in cmd
        if profile is None:
            if self.network(name.encode()) is None or "hidden" in cmd:
                return 10, "", f"Error: No network with SSID '{name}' found.\n"
            new = {"connection": {"uuid": f"n-{self.n}", "type": "802-11-wireless"},
                   "802-11-wireless": {"ssid": name.encode()}}
            if cmd[-2:] == ("private", "yes"):
                new["connection"]["permissions"] = [f"user:{bi.login_naam()}:"]
            if ask:
                new[SECURITY] = {"key-mgmt": "wpa-psk", "psk": (typed or "").rstrip("\n")}
            if not self.may(new):
                return 4, "", "Error: Failed to add/activate new connection: Insufficient privileges\n"
            profile = self.add(new)

        class Nmcli:
            """With --ask nmcli gives what stands on its input, each time; without, 'so that another agent may be tried'."""
            def GetSecrets(self, *_a):  # noqa: N802
                if ask:
                    return {SECURITY: {"psk": (typed or "").rstrip("\n")}}
                raise RuntimeError("NoSecrets")
        self.agent, end = Nmcli(), []
        self.connect(profile, lambda state, reason, device: end.append((state, reason, device)))
        self.agent = None
        why = {5: "IP configuration could not be reserved (no available address, timeout, etc.)"}.get(
            end[0][2], "Secrets were required, but not provided")
        return (0, "", "") if end[0][0] == 2 else (
            4, f"Password ({SECURITY}.psk):" if ask else "", f"Error: Connection activation failed: {why}.\n")


class FakeObject:
    def __init__(self, nm, path):
        self.nm, self.path = nm, path

    def __getattr__(self, method):
        def call(*args, reply_handler=None, error_handler=None, **_k):
            try:
                result = self.nm.call(self.path, method, args)
            except Exception as e:  # noqa: BLE001
                if error_handler is None:
                    raise
                self.nm.events.append(lambda e=e: error_handler(e))
                return None
            if reply_handler is None:
                return result
            self.nm.events.insert(0, lambda: reply_handler(*(result if isinstance(result, tuple) else (result,))))
            return None
        return call


def on(nm, function, *args, **kwargs):
    """Call a function of bugos_config with this NetworkManager under it. Gives (its commands, its answer)."""
    typed = {}
    return vang(function, *args, antwoord=lambda cmd: nm.run(cmd, typed.get(cmd))[:2], antwoord_nm=nm.run,
                typed=typed, **kwargs)


# B323: a standard account (a child, a guest) may not save a network for everyone, and may save it for itself.
_cafe = {"ssid": "Cafe", "psk": "right-password"}
_own = [f"user:{bi.login_naam()}:"]
for _who, _permissions in (("a standard account", _own), ("an administrator", None)):
    for _net, _typed in ((_cafe, "right-password"), ({"ssid": "Hotel", "sec": "open"}, "")):
        nm = FakeNM(_net, administrator=_who == "an administrator")
        _cmds, _ok = on(nm, bi.verbind, _net["ssid"], _typed, bekend=not _typed)
        _saved = [p["settings"]["connection"].get("permissions") for p in nm.profiles.values()]
        klopt(_ok[0] and _saved == [_permissions] and not any(_typed and _typed in x for c, _i in _cmds for x in c),
              f"B323: {_who} joins {'a network with a password' if _typed else 'an open network'}: saved for "
              f"{'itself alone' if _permissions else 'everyone'} ({_ok}, {_saved})")
nm = FakeNM(_cafe, saved=[{"ssid": "Cafe 2", "psk": "x"}])
_, _ok = on(nm, bi.verbind, "Cafe", "wrong-password")
klopt(not _ok[0] and list(nm.saved()) == ["u-Cafe 2"] and nm.sent == ["wrong-password"] and not nm.kde,
      f"U498/U503: a wrong password of a new network goes out once, and only that new network is forgotten "
      f"({_ok}, {nm.saved()}, {nm.sent}, KDE: {nm.kde})")
nm = FakeNM(_cafe)
klopt(on(nm, bi.verbind, "Cafe", "short")[1] == (False, "inloggen") and not nm.profiles,
      "a password that is too short is a wrong password (NetworkManager takes 8 to 63 characters)")
nm = FakeNM({"ssid": "Old", "psk": "12345", "sec": "wep"}, {"ssid": "Old", "psk": "12345", "sec": "wep", "strength": 90})
klopt(on(nm, bi.verbind, "Old", "12345")[1][0] and nm.sent == ["12345"], "an old WEP network, too, as with nmcli")
klopt(FakeNM(_cafe).helper("--ssid", "Gone", password="x")["apparaat_reden"] == 53
      and FakeNM(_cafe).helper("--ssid", "Cafe")["zonder"],
      "a new network that is not in sight, or whose password is not given: said without trying")

# B330: at school or at work NetworkManager takes the password it has, and that was the one with the typing error (or
# the one of before the school changed it). Each wrong one counts at the school, and can lock the account.
_school = {"ssid": "eduroam", "psk": "right-password", "sec": "eap"}
nm = FakeNM(_school, saved=[{"ssid": "eduroam", "psk": "", "eap": True, "permissions": _own, "worked": False}],
            administrator=False)
_tries = [on(nm, bi.verbind_zakelijk, "u-eduroam", w)[1][0] for w in ("right-passwrod", "right-password")]
klopt(_tries == [False, True] and nm.sent == ["right-passwrod", "right-password"] and nm.saved() == {"u-eduroam": "right-password"},
      f"B330: after a typing error the right password is used, and each typed one goes out once ({_tries}, {nm.sent})")
nm = FakeNM(_school, saved=[{"ssid": "eduroam", "psk": "old-password", "eap": True, "permissions": _own}],
            administrator=False)
_known = on(nm, bi.verbind_zakelijk, "u-eduroam", "")[1]
_sent, nm.sent = nm.sent, []
_typed = on(nm, bi.verbind_zakelijk, "u-eduroam", "right-password")[1]
klopt(_known[:2] == (False, "inloggen") and _sent == ["old-password"] and _typed[0] and nm.sent == ["right-password"]
      and not nm.kde,
      f"B330: the school changed the password: the typed one is used, the old one does not go out again ({_known}, "
      f"{_typed}, {nm.sent})")

# B334: a home network whose password was changed. With WPA3 NetworkManager never asks for another one when the network
# worked before, so nmcli --ask never got to use the typed one.
for _sec in ("wpa2", "wpa3"):
    nm = FakeNM({"ssid": "Home", "psk": "new-password", "sec": _sec}, saved=[{"ssid": "Home", "psk": "old-password"}])
    _ok = on(nm, bi.verbind, "Home", "new-password", True)[1]
    klopt(_ok[0] and nm.sent == ["new-password"] and nm.saved() == {"u-Home": "new-password"},
          f"B334: {_sec}: the changed password that you type is used, and kept ({_ok}, {nm.sent}, {nm.saved()})")
nm = FakeNM({"ssid": "Old", "psk": "12345", "sec": "wep"},
            saved=[{"ssid": "Old", "psk": "", "security": {"key-mgmt": "none", "wep-key0": "54321"}}])
klopt(on(nm, bi.verbind, "Old", "12345", True)[1][0] and nm.sent == ["12345"] and nm.saved() == {"u-Old": "12345"},
      f"B334: an old WEP network, too ({nm.sent}, {nm.saved()})")
# A standard account may not change a network of everyone: then it gets one of its own, which goes first from then on.
nm = FakeNM({"ssid": "Home", "psk": "new-password", "sec": "wpa3"}, saved=[{"ssid": "Home", "psk": "old-password"}],
            administrator=False)
_ok = on(nm, bi.verbind, "Home", "new-password", True)[1]
_mine = [p["settings"] for p in nm.profiles.values() if p["settings"]["connection"].get("permissions") == _own]
klopt(_ok[0] and nm.sent == ["new-password"] and nm.saved()["u-Home"] == "old-password" and len(_mine) == 1
      and _mine[0]["connection"]["id"] == "Home", f"B334: a standard account and a network of everyone ({_ok}, {nm.saved()})")
nm.sent = []
_ok = on(nm, bi.verbind, "Home", "wrong-again", True)[1]
klopt(_ok == (False, "inloggen") and set(nm.sent) == {"wrong-again"} and len(nm.saved()) == 2 and not nm.kde,
      f"B334: a wrong one again: a network that is already saved is not forgotten ({_ok}, {nm.sent}, {nm.saved()})")
# Which saved network is meant: this account's own one first, then the one used last; not a hotspot of this computer, not
# one that asks for a user name, and not an open one when the network has a password now.
nm = FakeNM(_cafe, saved=[{"ssid": "Cafe", "id": "Cafe 1", "psk": "right-password", "timestamp": 9}, {"ssid": "Cafe"}])
nm.profiles["/Settings/2"]["settings"]["connection"].update(uuid="u-open", timestamp=99)
nm.add({"connection": {"uuid": "u-hotspot", "type": "802-11-wireless", "timestamp": 100},
        "802-11-wireless": {"ssid": b"Cafe", "mode": "ap"}, SECURITY: {"key-mgmt": "wpa-psk", "psk": "x"}})
klopt(on(nm, bi.verbind, "Cafe", "right-password", True)[1][0] and len(nm.profiles) == 3 and nm.sent == ["right-password"],
      "B334: the right one of three saved networks with the same name is used, and no fourth is made")

# B335: one click on a saved network. nmcli without --ask steps aside when NetworkManager wants a password, and then
# KDE opens a window of its own; BugOS asked the same 40 seconds later.
nm = FakeNM({"ssid": "Home", "psk": "new-password"}, saved=[{"ssid": "Home", "psk": "old-password"}])
_, _ok = on(nm, bi.verbind, "Home", "", True)
klopt(_ok == (False, "inloggen") and nm.sent == ["old-password"] and not nm.kde and len(nm.profiles) == 1,
      f"B335: the saved password is refused: BugOS asks for it, and KDE is not asked ({_ok}, KDE: {nm.kde})")
nm = FakeNM({"ssid": "Home", "psk": "old-password"}, saved=[{"ssid": "Home", "psk": "old-password"}], administrator=False)
_, _ok = on(nm, bi.verbind, "Home", "", True)
klopt(_ok == (True, "") and nm.sent == ["old-password"] and len(nm.profiles) == 1 and "ClearSecrets" not in nm.calls,
      f"B335: a saved network just connects, for a standard account too ({_ok}, {nm.calls})")
# A password that KDE keeps in its wallet (made in the Plasma desktop): BugOS asks for it once, and keeps it.
nm = FakeNM({"ssid": "Home", "psk": "right-password"}, saved=[{"ssid": "Home", "psk": "", "security": {"psk-flags": 1}}])
_first = on(nm, bi.verbind, "Home", "", True)[1]
_typed = on(nm, bi.verbind, "Home", "right-password", True)[1]
_again = on(nm, bi.verbind, "Home", "", True)[1]
klopt(_first == (False, "nodig") and _typed == _again == (True, "") and not nm.kde and not nm.stuck
      and nm.saved() == {"u-Home": "right-password"},
      f"B335: a password that is in KDE's wallet is asked once, by BugOS ({_first}, {_typed}, {_again}, KDE: {nm.kde})")

# B327: "Other network…", a network that does not send its name. nmcli looked in the list before the search for that name
# was ready, so the first try failed with the right name and password. Saved as hidden, NetworkManager searches for it.
_attic = {"ssid": "Attic", "psk": "right-password", "hidden": True}
for _net, _who in (({**_attic, "sec": "wpa2"}, "an administrator"), ({**_attic, "sec": "wpa3"}, "a standard account"),
                   ({"ssid": "Attic", "sec": "open", "hidden": True}, "a standard account")):
    nm = FakeNM(_net, administrator=_who == "an administrator")
    _cmds, _ok = on(nm, bi.verbind, "Attic", _net.get("psk", ""), verborgen=True)
    _new = [(p["settings"]["802-11-wireless"].get("hidden"), p["settings"]["connection"].get("permissions"))
            for p in nm.profiles.values()]
    klopt(_ok == (True, "") and _new == [(True, None if nm.administrator else _own)]
          and not any("right-password" in x for c, _i in _cmds for x in c),
          f"B327: {_who} joins a hidden network ({_net['sec']}) at the first try ({_ok}, {_new})")
_ends = {}
for _name, _typed in (("Attic", "wrong-password"), ("Atic", "right-password")):
    nm = FakeNM(_attic)
    _ends[_name] = (on(nm, bi.verbind, _name, _typed, verborgen=True)[1], len(nm.profiles), nm.kde)
klopt(_ends == {"Attic": ((False, "inloggen"), 0, []), "Atic": ((False, "bereik"), 0, [])},
      f"U518, B327: a wrong password or a name that is nowhere is said, and not kept ({_ends})")
_ends = []
for _wifi in ({"hidden": True}, {}):   # saved as hidden, or when it still sent its name
    nm = FakeNM(_attic, saved=[{"ssid": "Attic", "psk": "old-password", "wifi": _wifi}])
    _first, _then = (on(nm, bi.verbind, "Attic", w, verborgen=True)[1] for w in ("right-password", ""))
    _ends.append((_first, _then, nm.saved(), nm.profiles["/Settings/1"]["settings"]["802-11-wireless"].get("hidden")))
klopt(_ends == [((True, ""), (True, ""), {"u-Attic": "right-password"}, True)] * 2,
      f"B327: a hidden network that is saved already: that one is used, also without typing its password ({_ends})")

# B321: the password is right, but the router gives no address. That counted as a wrong password: the new network was
# forgotten again, and at a saved one the page asked for a new password.
_log, os.environ["BUGOS_NETWORK_LOG"] = TMP / "network.log", str(TMP / "network.log")
for _dead in ("no answer", "late"):
    nm = FakeNM({**_cafe, "dead": _dead})
    _ok = on(nm, bi.verbind, "Cafe", "right-password")[1]
    klopt(_ok == (False, "adres") and list(nm.saved().values()) == ["right-password"],
          f"B321: no address from the router ({_dead}): said, and the network stays saved ({_ok}, {nm.saved()})")
_log = _log.read_text(encoding="utf-8") if _log.exists() else ""
os.environ.pop("BUGOS_NETWORK_LOG")
klopt("device 5" in _log and "Wi-Fi" in _log and "right-password" not in _log, f"B321: why is in the journal ({_log!r})")
klopt([bi.agent_soort({"staat": 4, "reden": 2, "apparaat_reden": r}) for r in (5, 6, 15, 16, 17)] == ["adres"] * 5
      and bi.agent_soort({"staat": 4, "reden": 5}) == "adres", "B321: each of NetworkManager's reasons for 'no address'")

# W5: het certificaatbestand van de ICT-afdeling
_ca = TMP / "Downloads" / "ca.crt"
_ca.parent.mkdir(parents=True)
_ca.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n")
_nep_ca = TMP / "Downloads" / "foto.jpg"
_nep_ca.write_bytes(b"\xff\xd8\xff" + b"0" * 500)
_oud_vb = bi.VOORBEELD
bi.VOORBEELD = False
_pad, _f = bi.kopieer_ca(str(_ca), "edu roam/2")
_pad2, _f2 = bi.kopieer_ca(str(_nep_ca), "eduroam")
bi.VOORBEELD = _oud_vb
klopt(_f == "" and _pad == str(TMP / ".cert" / "bugos-wifi" / "edu_roam_2.pem") and Path(_pad).is_file()
      and (Path(_pad).parent.stat().st_mode & 0o777) == 0o700,
      f"certificaat: gekopieerd naar ~/.cert/bugos-wifi/ (map 0700), veilige naam ({_pad})")
klopt(_pad2 == "" and _f2 == "ca_bestand", "certificaat: een foto is geen certificaat: eigen melding")

# =============================================================== bluetooth ===
# 4. wat BlueZ weet (busctl --json=short ... GetManagedObjects)
_BT_JSON = json.dumps({"type": "a{oa{sa{sv}}}", "data": [{
    "/org/bluez": {"org.bluez.AgentManager1": {}, "org.bluez.ProfileManager1": {}},
    "/org/bluez/hci0": {"org.bluez.Adapter1": {
        "Address": {"type": "s", "data": "00:1A:7D:DA:71:13"}, "Name": {"type": "s", "data": "bugos"},
        "Powered": {"type": "b", "data": True}, "PowerState": {"type": "s", "data": "on"},
        "Discovering": {"type": "b", "data": True}}},
    "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_10": {"org.bluez.Device1": {
        "Address": {"type": "s", "data": "AA:BB:CC:DD:EE:10"}, "Name": {"type": "s", "data": "Galaxy Buds2"},
        "Alias": {"type": "s", "data": "Galaxy Buds2"}, "Icon": {"type": "s", "data": "audio-headset"},
        "Paired": {"type": "b", "data": False}, "Connected": {"type": "b", "data": False},
        "RSSI": {"type": "n", "data": -48}, "Adapter": {"type": "o", "data": "/org/bluez/hci0"}}},
    "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_14": {"org.bluez.Device1": {
        "Address": {"type": "s", "data": "AA:BB:CC:DD:EE:14"}, "Alias": {"type": "s", "data": "AA-BB-CC-DD-EE-14"},
        "Paired": {"type": "b", "data": False}, "Connected": {"type": "b", "data": False},
        "RSSI": {"type": "n", "data": -80}, "Adapter": {"type": "o", "data": "/org/bluez/hci0"}}},
    "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01": {"org.bluez.Device1": {
        "Address": {"type": "s", "data": "AA:BB:CC:DD:EE:01"}, "Name": {"type": "s", "data": "Bugie's headphones"},
        "Icon": {"type": "s", "data": "audio-headset"}, "Paired": {"type": "b", "data": True},
        "Connected": {"type": "b", "data": True}, "Adapter": {"type": "o", "data": "/org/bluez/hci0"}},
        "org.bluez.Battery1": {"Percentage": {"type": "y", "data": 80}}},
}]})
_bs = bi.lees_bt_objecten(_BT_JSON)
_bp = {g.adres: g for g in _bs.apparaten}
klopt((_bs.adapter, _bs.aan, _bs.stroom, len(_bs.apparaten)) == ("/org/bluez/hci0", True, "on", 3)
      and _bp["AA:BB:CC:DD:EE:14"].naam == "" and _bp["AA:BB:CC:DD:EE:01"].batterij == 80
      and _bp["AA:BB:CC:DD:EE:10"].sterkte == -48 and _bp["AA:BB:CC:DD:EE:01"].gekoppeld,
      f"bluetooth: wat BlueZ weet lezen (kaart aan, 3 apparaten, naamloos = '', batterij) ({_bs})")
klopt([g.naam for g in bi.bt_nieuw(_bs)] == ["Galaxy Buds2"],
      "bluetooth: te koppelen = niet gekoppeld en met een naam")
klopt(bi.lees_bt_objecten("Call failed: Could not activate remote peer 'org.bluez': unit failed") == bi.BtStand()
      and bi.lees_bt_objecten('{"type":"x","data":[]}') == bi.BtStand() and bi.lees_bt_objecten('{"data":[[]]}')
      == bi.BtStand(), "bluetooth: rommel of geen bluetooth: een lege stand, geen fout")
_o, _st = vang(bi.bt_objecten, antwoord=lambda c: (1, ""))
klopt(_st == bi.BtStand() and _o and _o[0][0][:4] == ("busctl", "--system", "--json=short", "--timeout=5"),
      f"bluetooth: lezen met busctl; lukt het niet, dan een lege stand ({_o[:1]})")
# B331: BlueZ does not answer, while the kernel has an adapter: that is not "Off". Without an adapter in the kernel (the
# airplane key took it away) BlueZ does not run, and off is right.
_sys331 = TMP / "sys-b331"
(_sys331 / "class" / "bluetooth").mkdir(parents=True)
_before = os.environ.get("BUGOS_SYS", "")
os.environ["BUGOS_SYS"], _answers = str(_sys331), []
for _adapter in (False, True):
    if _adapter:
        (_sys331 / "class" / "bluetooth" / "hci0").mkdir()
    for _code in (1, 0):
        _st = vang(bi.bt_objecten, antwoord=lambda c, n=_code: (n, "" if n else _BT_JSON))[1]
        _answers.append((getattr(_st, "silent", None), _st.aan))
os.environ["BUGOS_SYS"] = _before
klopt(_answers == [(False, False), (False, True), (True, False), (False, True)],
      f"B331: a Bluetooth service that does not answer is not the same as Bluetooth that is off ({_answers})")
# B318: a USB stick with Bluetooth in a computer that has Bluetooth already: two adapters, and BlueZ names the newest one
# first. Pairing took the first by name (hci0), the list and the switch only the newest (hci1).


def _two(on=("hci1", "hci0"), **devices) -> str:
    """What BlueZ says; devices: hci0_01=(name, paired, connected) is device AA:BB:CC:DD:EE:01 on the adapter hci0."""
    def put(**values):
        return {k: {"type": "x", "data": v} for k, v in values.items()}
    objects = {f"/org/bluez/{a}": {"org.bluez.Adapter1": put(Powered=a in on, PowerState="on" if a in on else "off")}
               for a in ("hci1", "hci0")}
    for key, (name, paired, connected) in devices.items():
        adapter, number = key.split("_")
        objects[f"/org/bluez/{adapter}/dev_AA_BB_CC_DD_EE_{number}"] = {"org.bluez.Device1": put(
            Address=f"AA:BB:CC:DD:EE:{number}", Alias=name, Paired=paired, Connected=connected, Icon="audio-headset",
            Adapter=f"/org/bluez/{adapter}")}
    return json.dumps({"type": "a{oa{sa{sv}}}", "data": [objects]})


def _bluez(world: str, refuse=()):
    """The answers of busctl: BlueZ's objects, and 'no' for every command that has one of these words."""
    return lambda c, *_i: ((0, world, "") if "GetManagedObjects" in c else
                           (1, "", "Call failed: Resource Not Ready") if any(w in x for w in refuse for x in c) else (0, "", ""))


def bluetooth(function, *args, world: str, refuse=()):
    """(what BlueZ was asked, the answer) with these adapters and devices."""
    answer = _bluez(world, refuse)
    (_sys318 / "class" / "bluetooth" / "hci0").mkdir(parents=True, exist_ok=True)
    before, os.environ["BUGOS_SYS"] = os.environ.get("BUGOS_SYS", ""), str(_sys318)
    asked, result = vang(function, *args, antwoord=lambda c: answer(c)[:2], antwoord_nm=answer)
    os.environ["BUGOS_SYS"] = before
    return [" ".join(c[0][c[0].index("org.bluez") + 1:]) for c in asked if "org.bluez" in c[0]
            and "GetManagedObjects" not in c[0]], result


_sys318 = TMP / "sys-b318"
_world = _two(hci1_01=("Headphones", False, False), hci0_01=("Headphones", True, True), hci0_02=("Mouse", True, False),
              hci1_02=("Mouse", True, True), hci1_03=("Speaker", False, False), hci0_03=("Speaker", False, False))
_stand = bi.lees_bt_objecten(_world)
klopt(_stand.adapter == "/org/bluez/hci1" and [g.pad for g in bi.bt_nieuw(_stand)] ==
      ["/org/bluez/hci1/dev_AA_BB_CC_DD_EE_03"],
      f"B318: pairing uses the adapter that BlueZ names first, and offers nothing that is paired already ({_stand.adapter})")
_asked, _list = bluetooth(bi.bt_apparaten, world=_world)
klopt([(a.naam, a.verbonden) for a in _list] == [("Headphones", True), ("Mouse", True)],
      f"B318: the list has the devices of both adapters, each once ({[(a.naam, a.verbonden) for a in _list]})")
_one_on = _two(on=("hci0",))
klopt(bi.lees_bt_objecten(_one_on).adapter == "/org/bluez/hci0" and bluetooth(bi.bt_aan, world=_one_on)[1] is True
      and bluetooth(bi.bt_aan, world=_two(on=()))[1] is False,
      "B318: Bluetooth is on when one adapter is on, and that is the one to pair with")
for _on, _word in ((False, "false"), (True, "true")):
    _asked, _ok = bluetooth(bi.zet_bt, _on, world=_world)
    klopt(_ok and _asked == [f"/org/bluez/{a} org.bluez.Adapter1 Powered b {_word}" for a in ("hci1", "hci0")],
          f"B318: the switch sets every adapter ({_asked})")
klopt(bluetooth(bi.zet_bt, False, world=_world, refuse=("hci0",))[1] is False
      and bluetooth(bi.zet_bt, True, world=_world, refuse=("hci0",))[1] is True,
      "B318: off is only off when every adapter is off; on works when one does")
_asked, _ok = bluetooth(bi.bt_verbind, "AA:BB:CC:DD:EE:01", False, world=_world)
klopt(_ok and _asked == ["/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01 org.bluez.Device1 Disconnect"],
      f"B318: Disconnect goes to the adapter that has the device ({_asked})")
_asked, _ok = bluetooth(bi.bt_verbind, "AA:BB:CC:DD:EE:02", True, world=_world, refuse=("/org/bluez/hci0/",))
klopt(_ok and [x.split("/")[3] for x in _asked] == ["hci0", "hci1"],
      f"B318: Connect tries the other adapter when the first one cannot ({_asked})")
_asked, _why = bluetooth(bi.bt_vergeet, "AA:BB:CC:DD:EE:02", world=_world)
klopt(_asked == [f"/org/bluez/{a} org.bluez.Adapter1 RemoveDevice o /org/bluez/{a}/dev_AA_BB_CC_DD_EE_02"
                 for a in ("hci0", "hci1")], f"B318: Forget forgets it on both ({_asked})")
# B317: BlueZ removes nothing while its adapter is off, and the page did not look at that answer.
klopt((_why, bluetooth(bi.bt_vergeet, "AA:BB:CC:DD:EE:02", world=_world, refuse=("RemoveDevice",))[1]) == ("", "uit"),
      "B317: Forget knows that it did not work because Bluetooth is off")
_named = _two(hci0_01=("My name for it", True, False), hci0_02=("AA-BB-CC-DD-EE-02", True, False))
klopt([a.naam for a in bluetooth(bi.bt_apparaten, world=_named)[1]] == ["My name for it", "AA:BB:CC:DD:EE:02"],
      "bluetooth: a device has the name that you gave it; without any name it is its address")

# 5. wat voor apparaat
_soorten_bt = {i: bi.bt_soort(i) for i in ("audio-headset", "audio-card", "input-mouse", "input-keyboard", "input-gaming",
                                           "phone", "computer", "", "iets-anders")}
klopt(_soorten_bt == {"audio-headset": "geluid", "audio-card": "geluid", "input-mouse": "muis",
                      "input-keyboard": "toetsenbord", "input-gaming": "spel", "phone": "telefoon",
                      "computer": "computer", "": "apparaat", "iets-anders": "apparaat"},
      f"bluetooth: soort apparaat uit het icoon van BlueZ ({_soorten_bt})")
# 6. de code
klopt(bi.code_tekst(284913) == "284 913" and bi.code_tekst(7) == "000 007" and bi.code_tekst("0000") == "0000",
      "bluetooth: de code in twee groepjes van drie, zoals op een telefoon")
# 7. fouten van BlueZ in gewone woorden
_kf = {
    "org.bluez.Error.AuthenticationFailed": "codes", "org.bluez.Error.AuthenticationCanceled": "gestopt",
    "org.bluez.Error.AuthenticationRejected": "geweigerd", "org.bluez.Error.AuthenticationTimeout": "traag",
    "org.freedesktop.DBus.Error.NoReply": "traag", "org.freedesktop.DBus.Error.Timeout": "traag",
    "org.bluez.Error.ConnectionAttemptFailed": "bereik", "org.bluez.Error.Failed": "bereik",
    "org.bluez.Error.NotAvailable": "bereik", "org.bluez.Error.AlreadyExists": "al", "org.bluez.Error.InProgress": "bezig",
    "org.bluez.Error.NotReady": "uit", "org.freedesktop.DBus.Error.NameHasNoOwner": "geen",
    "org.freedesktop.DBus.Error.ServiceUnknown": "geen", "org.freedesktop.DBus.Error.UnknownObject": "geen",
    "org.freedesktop.DBus.Error.UnknownMethod": "geen", "org.example.Iets": "anders",
}
_kf_fout = {n: bi.bt_koppel_fout(n) for n, s in _kf.items() if bi.bt_koppel_fout(n) != s}
klopt(not _kf_fout, f"bluetooth: elke fout van BlueZ heeft een soort ({_kf_fout})")
klopt(bi.bt_koppel_fout("org.freedesktop.DBus.Error.UnknownObject", apparaat=True) == "weg",
      "bluetooth: een apparaat dat BlueZ al opruimde: 'opnieuw zoeken', niet 'bluetooth doet het niet' (N14)")
# vertrouwen vóór het koppelen (N8) en daarna verbinden, met busctl (betrouwbare exitcode)
_pad = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_10"
_o, _ok = vang(bi.bt_vertrouw, _pad, True)
klopt(_ok and _o and _o[0][0] == ("busctl", "--system", "--timeout=5", "set-property", "org.bluez", _pad,
                                  "org.bluez.Device1", "Trusted", "b", "true"),
      f"bluetooth: vertrouwen met busctl set-property ... Trusted b true ({_o[:1]})")
_o, _ok = vang(bi.bt_vertrouw, "/org/bluez/hci0/dev_AA; rm -rf", True)
klopt(not _ok and not _o, "bluetooth: een vreemd pad gaat niet naar busctl")
_o, _uit = vang(bi.bt_vertrouw_en_verbind, _pad, "AA:BB:CC:DD:EE:10",
                antwoord_nm=lambda c, i: (1, "", "Call failed: Already Connected\n"))
klopt(_uit == (True, True) and any(c[0][-2:] == ("org.bluez.Device1", "Connect") for c in _o),
      f"bluetooth: na het koppelen verbinden; 'al verbonden' is ook goed ({_o})")
_o, _uit = vang(bi.bt_vertrouw_en_verbind, _pad, "AA:BB:CC:DD:EE:10",
                antwoord_nm=lambda c, i: (1, "", "Call failed: Software caused connection abort\n"))
klopt(_uit == (True, False), "bluetooth: verbinden lukt niet: dat weten we")
# 14. uit met een knop op de computer (rfkill hard)
_rf = TMP / "sys" / "class" / "rfkill" / "rfkill0"
_rf.mkdir(parents=True)
(_rf / "type").write_text("bluetooth\n")
(_rf / "hard").write_text("1\n")
(_rf / "soft").write_text("0\n")
_hard1 = bi.bt_hard_uit()
(_rf / "hard").write_text("0\n")
(_rf / "soft").write_text("1\n")
_hard0 = bi.bt_hard_uit()
shutil.rmtree(TMP / "sys")
klopt(_hard1 is True and _hard0 is False and bi.bt_hard_uit() is False,
      "bluetooth: 'hard' uit (vliegtuigknop) gezien; 'soft' uit en geen rfkill niet")

# ================================================================ pagina's ===
# (alles hierboven raakt Qt niet; vanaf hier het venster van Instellingen in de voorbeeldstand)
lader = importlib.machinery.SourceFileLoader("instellingen", str(BIN / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402,F401

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
venster = mod.Instellingen("start")
sn = sys.modules["bugos_settings_netwerk"]


def wacht(rondes: int = 5) -> None:
    for _ in range(rondes):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


def wacht_ms(ms: int) -> None:
    eind = time.time() + ms / 1000
    while time.time() < eind:
        QThreadPool.globalInstance().waitForDone(20)
        app.processEvents()
        time.sleep(0.01)


venster.ga_naar("wifi")
wacht()
wifi = venster.paginas["wifi"]

# ---- de kabel op de pagina
bi.VB_NET["kabel"] = "los"
wifi.ververs()
wacht()
klopt(not wifi.kabel.isHidden() and "Niet aangesloten" in wifi.kabel.uitleg.text() and wifi.kabel_knop.isHidden(),
      f"kabel-regel: 'Niet aangesloten' als de kabel eruit is ({wifi.kabel.uitleg.text()!r})")
bi.VB_NET["kabel"] = "uit"
wifi.ververs()
wacht()
klopt(not wifi.kabel_knop.isHidden(), "kabel-regel: kabel erin maar niet verbonden: knop 'Verbinden'")
_kv = []
_oud_kv = bi.kabel_verbind
bi.kabel_verbind = lambda apparaat: (_kv.append(apparaat), True)[1]
wifi.kabel_knop.click()
wacht()
bi.kabel_verbind = _oud_kv
klopt(_kv == ["enp3s0"], f"kabel-regel: 'Verbinden' verbindt die poort ({_kv})")
bi.VB_NET["kabel"] = ""
wifi.ververs()
wacht()
klopt(wifi.kabel.isHidden(), "kabel-regel: zonder netwerkpoort geen regel")
wifi.toon((True, [], False, False))
klopt(wifi.kabel.isHidden() and wifi.lijst.isHidden(), "kabel-regel: de oude vorm (True/False) werkt nog (U111)")
wifi.toon((True, [], ("verbonden", "enp0s1"), False))
klopt(not wifi.kabel.isHidden() and wifi.hoofd.isHidden(),
      "cable row: without Wi-Fi in the computer the cable row stays and the Wi-Fi row is hidden")
wifi.ververs()
wacht()

# ---- B326: Wi-Fi is off with the laptop's own switch or key. NetworkManager accepts 'on' and Wi-Fi stays off: the switch
# in Settings went back by itself, without a word. nmcli knows why (WIFI-HW).
_radio = {out: vang(bi.wifi_radio, antwoord=lambda c, o=out: (0 if o else 8, o))[1] if hasattr(bi, "wifi_radio") else None
          for out in ("enabled:enabled\n", "enabled:disabled\n", "disabled:disabled\n", "missing:enabled\n", "")}
klopt(list(_radio.values()) == ["aan", "uit", "hard", "aan", ""], f"B326: what NetworkManager says about the switch ({_radio})")


def flip(on: bool, works: bool, radio: str) -> tuple:
    """Put the switch on or off. What stands then: (switch, the row, the message)."""
    real = bi.zet_wifi, getattr(bi, "wifi_radio", None), bi.wifi_aan
    bi.zet_wifi, bi.wifi_radio, bi.wifi_aan = (lambda _on: works), (lambda: radio), (lambda: radio == "aan")
    wifi.melding.hide()
    wifi.schakel.zet_stil(not on)
    wifi.schakel.click()
    wacht_ms(1700)
    bi.zet_wifi, bi.wifi_radio, bi.wifi_aan = real
    return (wifi.schakel.isChecked(), wifi.hoofd.uitleg.text(),
            "" if wifi.melding.isHidden() else wifi.melding.tekst.text())


_hard, _no, _not_off = flip(True, True, "hard"), flip(True, False, "uit"), flip(False, False, "aan")
klopt(not _hard[0] and "vliegtuigstand" in _hard[1] and "vliegtuigstand" in _hard[2],
      f"B326: off with a key of the computer: the row and a message say so ({_hard})")
klopt(_no == (False, "Uit", "Kan wifi niet aanzetten.") and _not_off[::2] == (True, "Kan wifi niet uitzetten."),
      f"B326: and when it fails for another reason, that is said too ({_no}, {_not_off})")
flip(True, True, "hard")
wifi.toon((True, bi.netwerken(), ("", ""), True, False))
klopt(wifi.melding.isHidden(), "B326: the message goes when that switch is on again")
wifi.ververs()
wacht()

# ---- B325: the connection drops, Wi-Fi goes off in the quick menu or with the airplane key: the open page shows it. Only
# the cable was looked at. It does not search by itself (that disturbs the connection), and the rows keep their place.


def rows_of(card) -> dict:
    return {r.titel.text(): r for r in (card.lay.itemAt(i).widget() for i in range(card.lay.count()))
            if isinstance(r, sn.Rij)}


def wifi_rows() -> dict:
    return rows_of(wifi.lijst)


_real_nets, _nets, _searched = bi.netwerken, bi.netwerken(), []
bi.netwerken = lambda opnieuw_zoeken=False, zoeken=True: (_searched.append(opnieuw_zoeken or zoeken), list(_nets))[1]
venster.show()
wifi.ververs()
wacht()
if hasattr(wifi, "follow"):
    wifi.follow.timer.setInterval(30)
_searched.clear()
_before = wifi_rows()
wacht_ms(150)
klopt(_searched and not any(_searched) and all(wifi_rows().get(n) is r for n, r in _before.items()),
      f"B325: the open page looks again, without searching, and nothing is drawn again when nothing changed ({_searched[:3]})")
venster.activateWindow()
_row = _before["Home-5G"]
_row.setFocus()
wacht()
_nets = [bi.Netwerk("Buren", 88, True, False), bi.Netwerk("Nieuw", 80, True, False), bi.Netwerk("Home-5G", 30, True, False),
         bi.Netwerk("Home", 20, True, False)]
wacht_ms(150)
_now = wifi_rows()
klopt(wifi.hoofd.uitleg.text() == "Niet verbonden" and list(_now) == ["Home", "Home-5G", "Buren", "Nieuw"]
      and _now["Home-5G"].uitleg.text().startswith("Zwak") and "Verbonden" not in _now["Home"].uitleg.text(),
      f"B325: the connection dropped: said, and the networks keep their place ({wifi.hoofd.uitleg.text()}, {list(_now)})")
klopt(_now.get("Home-5G") is not None and _now["Home-5G"].hasFocus(), "B325: and the keyboard stays on its row")
_nets = []
bi._VB["wifi"] = False
wacht_ms(150)
klopt(not wifi.schakel.isChecked() and wifi.hoofd.uitleg.text() == "Uit" and list(wifi_rows()) == ["Wifi staat uit"],
      f"B325: off in the quick menu: the switch is off here too ({wifi.hoofd.uitleg.text()}, {list(wifi_rows())})")
wifi.schakel.click()
wacht()
_first = list(wifi_rows())
_nets = _real_nets()
wacht_ms(150)
klopt(_first == ["Even zoeken…"] and wifi.hoofd.uitleg.text() == "Verbonden met Home" and list(wifi_rows())[:1] == ["Home"],
      f"B325: on again: the page waits for the networks and the connection ({_first}, {wifi.hoofd.uitleg.text()})")
_nets, wifi.searching_until = [], 0
wacht_ms(150)
klopt(list(wifi_rows()) == ["Geen netwerken gevonden"], f"B325: and says so when there are none ({list(wifi_rows())})")
bi.netwerken = _real_nets

# ---- B331: NetworkManager does not answer: the page said "Off" and "Wi-Fi is off", while you could be online.
_real = bi.wifi_radio, bi.netwerken, bi.kabel, bi.heeft_wifi
_seen = []
for _has_wifi in (True, False):
    bi.wifi_radio, bi.netwerken, bi.kabel, bi.heeft_wifi = \
        (lambda: ""), (lambda *_a, **_k: []), (lambda: ("", "")), (lambda h=_has_wifi: h)
    wacht_ms(150)
    _seen.append((list(wifi_rows()), wifi.lijst.isVisibleTo(wifi), any(
        w.isVisibleTo(wifi) for w in (wifi.hoofd, wifi.schakel, wifi.opgeslagen, wifi.ander, wifi.school))))
bi.wifi_radio, bi.netwerken, bi.kabel, bi.heeft_wifi = _real
wacht_ms(150)
klopt(_seen == [([x], True, False) for x in ("Wifi reageert nu niet", "Het netwerk reageert nu niet")],
      f"B331: no answer: the page says that, without a switch and buttons that would do nothing ({_seen})")
klopt(list(wifi_rows())[:1] == ["Home"] and wifi.hoofd.isVisibleTo(wifi) and wifi.ander.isVisibleTo(wifi),
      f"B331: and everything is back as soon as there is an answer ({list(wifi_rows())})")
if hasattr(wifi, "follow"):
    wifi.follow.timer.setInterval(3000)
venster.hide()
wifi.ververs()
wacht()

# ---- opgeslagen netwerken (in de eerste kaart, onder de schakelaar)
klopt(not wifi.opgeslagen.isHidden() and wifi.opgeslagen.parent() is wifi.hoofd.parent(),
      "opgeslagen: de regel 'Opgeslagen netwerken' staat in de eerste kaart, onder de wifi-schakelaar")
wifi.opgeslagen.geklikt.emit()
wacht()
_od = wifi.opgeslagen_dialoog
_namen = list(_od.rijen)
klopt(_od.isVisible() and _namen[:1] == ["Home"] and set(_namen) == {"Home", "Home-5G", "eduroam", "Hotel Zonneveld"}
      and _od.rijen["Home"].uitleg.text() == "Nu verbonden",
      f"opgeslagen: het venster toont de 4 voorbeeldnetwerken, 'Home' (verbonden) eerst ({_namen})")
_od.rijen["Hotel Zonneveld"].rechts.click()
wacht()
klopt("Hotel Zonneveld" not in _od.rijen and not _od.banner.isHidden() and "vergeten" in _od.banner.tekst.text(),
      f"opgeslagen: 'Vergeten' haalt de regel weg en zegt het ({_od.banner.tekst.text()!r})")
_oud_vo = bi.vergeet_opgeslagen
bi.vergeet_opgeslagen = lambda o: False
_od.rijen["Home-5G"].rechts.click()
wacht()
bi.vergeet_opgeslagen = _oud_vo
klopt("Home-5G" in _od.rijen and "lukte niet" in _od.banner.tekst.text() and _od.rijen["Home-5G"].rechts.isEnabled(),
      "opgeslagen: lukt vergeten niet, dan zegt het venster dat (en de knop doet het weer)")
_od.accept()
wacht()
wifi.toon((True, [], False, False))
klopt(wifi.opgeslagen.isHidden(), "opgeslagen: zonder wifi in de computer geen regel 'Opgeslagen netwerken'")
wifi.ververs()
wacht()

# ---- wifi van school of werk: het eigen venster (geen KDE)
_kde = []
import subprocess  # noqa: E402

_oud_popen = subprocess.Popen


class _NepPopen:
    """Elk programma dat de pagina's los starten (KDE-instellingen, de koppel-wizard van KDE): opgevangen."""

    def __init__(self, cmd, *a, **k):  # noqa: ARG002
        _kde.append(cmd)


subprocess.Popen = _NepPopen
_netten = bi.netwerken()
_edu = next((n for n in _netten if n.naam == "eduroam"), None)
klopt(_edu is not None and _edu.zakelijk, "school/werk: de voorbeeldlijst heeft eduroam (school of werk)")
wifi.verbind_met(_edu, False)
zd = wifi.zakelijk_dialoog
klopt(zd.isVisible() and "eduroam" in zd.windowTitle() and not zd.ok.isEnabled() and not _kde,
      f"school/werk: eduroam opent BugOS' eigen venster, 'Verbinden' kan nog niet (KDE: {_kde})")
zd.gebruiker.setText("")
zd.gebruiker.textEdited.emit("student@student.tudelft.nl")
zd.gebruiker.setText("student@student.tudelft.nl")
klopt(zd.domein.text() == "tudelft.nl", f"school/werk: het domein vult zich in uit de gebruikersnaam ({zd.domein.text()!r})")
zd.gebruiker.editingFinished.emit()
zd.wachtwoord.setText("geheim")
klopt(zd.ok.isEnabled() and zd.hint.isHidden(), "school/werk: met naam en wachtwoord kan 'Verbinden'")
klopt(zd.wachtwoord.echoMode() == QLineEdit.EchoMode.Password and zd.oog.toolTip(),
      "school/werk: het wachtwoord zijn bolletjes, met een oogje om het te laten zien")
zd.controle.setChecked(False)
klopt(not zd.waarschuwing.isHidden() and "je wachtwoord onderscheppen" in zd.waarschuwing.tekst.text(),
      "school/werk: de controle uit: een waarschuwing")
zd.methode.knoppen["ttls"].click()
klopt("je wachtwoord lezen" in zd.waarschuwing.tekst.text(),
      "school/werk: TTLS zonder controle: de strengere waarschuwing")
zd.methode.knoppen["peap"].click()
zd.controle.setChecked(True)
zd.domein.setText("")
klopt(not zd.ok.isEnabled() and not zd.hint.isHidden() and "domein" in zd.hint_tekst.text() and zd.meer.isChecked(),
      "school/werk: controle aan zonder domein: 'Verbinden' kan niet, en boven de knoppen staat waarom (N9)")
zd.domein.setText("nl")
klopt(not zd.ok.isEnabled() and "geen domein" in zd.hint_tekst.text(),
      "school/werk: 'nl' is geen domein (minstens twee delen) (N12)")
zd.domein.setText("tudelft.nl")
zd.reject()
wacht()

# zonder '@' in de gebruikersnaam: Meer opties gaat open en zegt wat er mist (geen grijze knop zonder reden)
wifi.open_zakelijk("eduroam")
zd = wifi.zakelijk_dialoog
zd.gebruiker.textEdited.emit("C")
zd.gebruiker.setText("C")
klopt(not zd.meer.isChecked() and zd.hint.isHidden(),
      "school/werk: tijdens het typen van de gebruikersnaam klapt er nog niets open")
zd.gebruiker.textEdited.emit("CORP\\jdoe")
zd.gebruiker.setText("CORP\\jdoe")
zd.gebruiker.editingFinished.emit()
zd.wachtwoord.setText("x")
klopt(not zd.domein.hasFocus(), "school/werk: de focus springt niet naar het domeinveld (dan typ je daar je wachtwoord)")
klopt(zd.meer.isChecked() and not zd.opties.isHidden() and not zd.hint.isHidden() and not zd.ok.isEnabled(),
      "school/werk: 'CORP\\jdoe': Meer opties klapt open, met de reden boven de knoppen (N9)")
wacht()
klopt(zd.height() <= sn.vrije_hoogte(zd), f"school/werk: met de reden erbij past het venster nog op het scherm "
      f"({zd.height()} <= {sn.vrije_hoogte(zd)})")
zd.reject()
wacht()

# verbinden: wachtwoord 'fout' -> het venster blijft, met de reden; domein 'fout.nl' -> certificaat
wifi.open_zakelijk("eduroam")
zd = wifi.zakelijk_dialoog
zd.gebruiker.textEdited.emit("student@uni.nl")
zd.gebruiker.setText("student@uni.nl")
zd.wachtwoord.setText("fout")
zd.ok.click()
klopt(not zd.ok.isEnabled() and "Verbinden…" in zd.ok.text() and "minuut" in zd.banner.tekst.text(),
      "school/werk: tijdens het verbinden: 'Verbinden…' en een melding dat het even kan duren")
wacht()
klopt(zd.isVisible() and not zd.banner.isHidden()
      and "Controleer je gebruikersnaam en wachtwoord" in zd.banner.tekst.text()
      and zd.wachtwoord.selectedText() == "fout" and zd.nieuw_uuid == "voorbeeld-eduroam",
      f"school/werk: verkeerd wachtwoord: het venster blijft, zegt het, en het wachtwoord is gekozen ({zd.banner.tekst.text()!r})")
_vergeten = []
_oud_vp = bi.vergeet_profiel
bi.vergeet_profiel = lambda u: (_vergeten.append(u), True)[1]
zd.reject()
wacht()
bi.vergeet_profiel = _oud_vp
klopt(_vergeten == ["voorbeeld-eduroam"], f"school/werk: Annuleren na een mislukt nieuw profiel gooit het weer weg ({_vergeten})")
bi.VB_NET["zakelijk"].clear()

# Annuleren terwijl het nog verbindt: dat profiel stoppen en (nieuw) weggooien; de late uitslag doet niets meer
_gestopt, _vergeten = [], []
_oud_an = (bi.verbind_zakelijk, bi.stop_profiel, bi.vergeet_profiel)
bi.verbind_zakelijk = lambda uuid, ww="": (time.sleep(0.8), (True, "", "", ""))[1]
bi.stop_profiel = lambda u: (_gestopt.append(u), True)[1]
bi.vergeet_profiel = lambda u: (_vergeten.append(u), True)[1]
wifi.open_zakelijk("eduroam")
zd = wifi.zakelijk_dialoog
_klaar_an = []
zd.klaar.connect(_klaar_an.append)
zd.gebruiker.textEdited.emit("student@uni.nl")
zd.gebruiker.setText("student@uni.nl")
zd.wachtwoord.setText("goed")
zd.ok.click()
wacht_ms(300)
klopt(zd.bezig and zd.uuid == "voorbeeld-eduroam", "school/werk: eerst opgeslagen, nu bezig met verbinden")
zd.reject()
wacht()
bi.verbind_zakelijk, bi.stop_profiel, bi.vergeet_profiel = _oud_an
klopt(_gestopt == ["voorbeeld-eduroam"] and _vergeten == ["voorbeeld-eduroam"] and _klaar_an == [False]
      and not zd.isVisible(),
      f"school/werk: Annuleren tijdens het verbinden stopt het en gooit het nieuwe profiel weg ({_gestopt}, {_vergeten}, {_klaar_an})")
bi.VB_NET["zakelijk"].clear()

wifi.open_zakelijk("eduroam")
zd = wifi.zakelijk_dialoog
zd.gebruiker.setText("student@uni.nl")
zd.domein.textEdited.emit("fout.nl")
zd.domein.setText("fout.nl")
zd.wachtwoord.setText("goed")
zd.ok.click()
wacht()
klopt(zd.isVisible() and zd.meer.isChecked() and "radius.voorbeeld.nl" in zd.banner.tekst.text()
      and "fout.nl" in zd.banner.tekst.text(),
      f"school/werk: verkeerd domein: Meer opties open, met de naam van de server ({zd.banner.tekst.text()!r})")
zd.domein.setText("uni.nl")
zd.ok.click()
wacht()
klopt(not zd.isVisible() and zd.gelukt and "Verbonden met eduroam" in wifi.melding.tekst.text()
      and next((n.verbonden for n in bi.netwerken() if n.naam == "eduroam"), False),
      f"school/werk: goed: het venster gaat dicht, 'Verbonden met eduroam.' ({wifi.melding.tekst.text()!r})")
klopt(zd.wachtwoord.text() == "", "school/werk: het wachtwoord blijft niet in het venster staan")
wacht()

# een bekend netwerk van school of werk dat niet meer wil: het venster opent ingevuld, met de reden
_oud_zk = (bi.bekend_netwerk, bi.zakelijk_profiel, bi.verbind_zakelijk)
bi.bekend_netwerk = lambda naam: True
bi.zakelijk_profiel = lambda naam: bi.ZakelijkProfiel(naam, "oud@uni.nl", domein="uni.nl", uuid="u-5")
bi.verbind_zakelijk = lambda uuid, ww="": (False, "wachtwoord", "", "")
wifi.verbind(_edu)
wacht()
bi.bekend_netwerk, bi.zakelijk_profiel, bi.verbind_zakelijk = _oud_zk
zd = wifi.zakelijk_dialoog
klopt(zd.isVisible() and zd.gebruiker.text() == "oud@uni.nl" and zd.uuid == "u-5" and "Inloggen lukte niet" in zd.banner.tekst.text()
      and zd.nieuw_uuid == "",
      "school/werk: bekend netwerk dat niet meer wil: het venster opent met de oude naam en de reden")
zd.reject()
wacht()

# verborgen netwerk van school of werk: met een naamveld
klopt(not wifi.school.isHidden() and wifi.school.parent() is wifi.ander.parent(),
      "school/werk: naast 'Ander netwerk…' staat 'Netwerk van school of werk…'")
_bewaard = []
_oud_bz = bi.bewaar_zakelijk
bi.bewaar_zakelijk = lambda p: (_bewaard.append(p), ("voorbeeld-" + p.naam, ""))[1]
wifi.school.click()
zd = wifi.zakelijk_dialoog
klopt(zd.netnaam is not None and "school of werk" in zd.windowTitle(), "school/werk: verborgen: venster met een naamveld")
zd.gebruiker.textEdited.emit("a@b.nl")
zd.gebruiker.setText("a@b.nl")
zd.wachtwoord.setText("x")
klopt(not zd.ok.isEnabled(), "school/werk: verborgen: zonder netwerknaam kan 'Verbinden' niet")
zd.netnaam.setText("Kantoor ")
klopt(zd.profiel().naam == "Kantoor ", f"B328: a space at the end of its name stays ({zd.profiel().naam!r})")
zd.netnaam.setText("Kantoor")
zd.ok.click()
wacht()
bi.bewaar_zakelijk = _oud_bz
klopt(_bewaard and _bewaard[0].verborgen and _bewaard[0].naam == "Kantoor", "school/werk: verborgen: het profiel is 'hidden'")
wacht()
wifi.toon((True, [], False, False))
klopt(wifi.school.isHidden(), "school/werk: zonder wifi in de computer ook geen knop 'Netwerk van school of werk…' (N15)")
wifi.ververs()
wacht()
subprocess.Popen = _oud_popen
klopt(not _kde, f"school/werk: nergens een KDE-venster ({_kde})")
_bron_pag = (PY / "bugos_settings_netwerk.py").read_text(encoding="utf-8")
klopt("kcm_networkmanagement" not in _bron_pag and sn.WifiPagina.kde == "",
      "school/werk: de wifi-pagina verwijst niet meer naar KDE (kcm_networkmanagement)")

# past op een klein scherm: de knoppen blijven te zien (het middenstuk schuift)
wifi.open_zakelijk("eduroam")
zd = wifi.zakelijk_dialoog
zd.meer.setChecked(True)
zd.controle.setChecked(False)
wacht()
klopt(zd.height() <= sn.vrije_hoogte(zd) and zd.vlak.maximumHeight() < 16777215,
      f"school/werk: met Meer opties open past het venster op het scherm ({zd.height()} <= {sn.vrije_hoogte(zd)})")
zd.reject()
wacht()

# ---- de lay-out-notities: kopjes met een knop, de wachtwoordvraag in BugOS-stijl, Engelse voorbeeldnamen
klopt(wifi.zoek_knop.parent().objectName() == "sectie_met_knop",
      "wifi: 'Opnieuw zoeken' staat in het kopje 'Netwerken in de buurt' (sectie_met_knop)")
import bugos_shell  # noqa: E402

_vd = {}


def _nep_exec(self):
    _vd["echo"] = self.veld.echoMode() if self.veld is not None else None
    _vd["uitleg"] = self.uitleg.text()
    self.veld.setText("ge heim")
    return 1


_oud_exec = bugos_shell.VraagDialoog.exec
bugos_shell.VraagDialoog.exec = _nep_exec
_ww = wifi.vraag_wachtwoord(bi.Netwerk("Thuis", 80, True, False))
bugos_shell.VraagDialoog.exec = lambda self: 0
_ww_weg = wifi.vraag_wachtwoord(bi.Netwerk("Thuis", 80, True, False), veranderd=True)
bugos_shell.VraagDialoog.exec = _oud_exec
from PySide6.QtWidgets import QLineEdit  # noqa: E402

klopt(_ww == "ge heim" and _ww_weg == "" and _vd.get("echo") == QLineEdit.EchoMode.Password and "Thuis" in _vd["uitleg"],
      f"wifi: het wachtwoord vragen gaat met BugOS' eigen vraag (bolletjes), Annuleren geeft '' ({_vd})")
# B321: what the page says and asks after an attempt that failed. Only a refused (or missing) password is asked again.


def failed(kind: str, known: bool, name="Thuis", secured=True, **typed) -> tuple[list, str]:
    """(the questions for a password: may it have changed?, what the page says) when connecting ends with this kind."""
    asked, real = [], (bi.verbind, wifi.vraag_wachtwoord, sn.run_dialog)
    bi.verbind = lambda *_a, **_k: (False, kind)
    wifi.vraag_wachtwoord = lambda _n, veranderd=False: (asked.append(veranderd), "" if known else "typed")[1]
    sn.run_dialog = lambda d: (d.setTextValue(name if "Naam" in d.labelText() else "typed"), True)[1]
    wifi.melding.hide()
    if typed:
        wifi.verbind_verborgen()
    else:
        wifi.verbind_met(bi.Netwerk(name, 80, secured, False), known)
    wacht()
    bi.verbind, wifi.vraag_wachtwoord, sn.run_dialog = real
    return asked, wifi.melding.tekst.text()


_kinds = ("inloggen", "nodig", "adres", "bereik", "traag", "anders")
klopt({k: failed(k, True)[0] for k in _kinds} == {"inloggen": [True], "nodig": [False], **{k: [] for k in _kinds[2:]}},
      f"B321: a saved network: the password is asked again only when it was refused ({ {k: failed(k, True)[0] for k in _kinds} })")
_said = {k: failed(k, False)[1] for k in _kinds if k != "nodig"}
klopt(_said["adres"] == failed("adres", True)[1] == "Kan geen adres krijgen van dit netwerk."
      and _said["traag"] == _said["anders"] == "Kan geen verbinding maken."
      and "Controleer het wachtwoord" in _said["inloggen"]
      and "buiten bereik" in _said["bereik"] and sum("wachtwoord" in x for x in _said.values()) == 1,
      f"B321: the page names the password only when that was it ({_said})")
_hidden = {k: failed(k, False, "Zolder", typed=True)[1] for k in ("inloggen", "adres", "bereik")}
klopt("Zolder" in _hidden["bereik"] and "naam" in _hidden["bereik"] and "naam" not in _hidden["inloggen"]
      and _hidden["adres"] == _said["adres"], f"B321: for a hidden network it can be the name, too ({_hidden})")
# B328: a space at the end is a part of a Wi-Fi name. Only spaces is nothing.
_joined, _real = [], (bi.verbind, sn.run_dialog)
bi.verbind = lambda name, *_a, **_k: (_joined.append(name), (True, ""))[1]
for _name in ("Zolder ", "  "):
    sn.run_dialog = lambda d: (d.setTextValue(_name if "Naam" in d.labelText() else "typed"), True)[1]
    wifi.verbind_verborgen()
    wacht()
bi.verbind, sn.run_dialog = _real
klopt(_joined == ["Zolder "], f"B328: a hidden network is joined with its name as you typed it ({_joined})")
wifi.open_zakelijk("eduroam", fout=("adres", "", ""))
wacht()
klopt(wifi.zakelijk_dialoog.banner.tekst.text() == _said["adres"], "B321: and in the window of a school or work network")
wifi.zakelijk_dialoog.reject()
wacht()
_bron_cfg = (PY / "bugos_config_netwerk.py").read_text(encoding="utf-8")
klopt('t("Buren", "Neighbours")' in _bron_cfg and 't("Telefoon", "Phone")' in _bron_cfg and 't("Muis", "Mouse")' in _bron_cfg,
      "voorbeeldstand: de namen van buren, muis en telefoon zijn er ook in het Engels")
klopt(sn.apparaat_icoon("phone") == "telefoon", "bluetooth: een telefoon heeft het telefoon-icoon (geen tekstballon)")

# ================================================================ bluetooth: apparaat toevoegen ===
from PySide6.QtCore import QObject, QTimer, Signal  # noqa: E402

venster.ga_naar("bluetooth")
wacht()
bt = venster.paginas["bluetooth"]
_kde.clear()
subprocess.Popen = _NepPopen


def open_koppel(ms: int = 2000):
    bt.koppel_nieuw()
    wacht()
    d = getattr(bt, "koppel_dialoog", None)
    if d is not None:
        wacht_ms(ms)
    return d


# B331: the same for Bluetooth: "Off" and "Nothing paired yet", while you use your mouse.
bt.toon((False, [], True, False, True))
_seen = list(rows_of(bt.lijst))
_gone = [w.isHidden() for w in (bt.hoofd_kaart, bt.schakel, bt.nieuw)]
bt.ververs()
wacht()
klopt((_seen, _gone) == (["Bluetooth reageert nu niet"], [True] * 3) and not bt.hoofd_kaart.isHidden()
      and len(rows_of(bt.lijst)) == 3,
      f"B331: no answer from the Bluetooth service: said, until there is one ({_seen}, {_gone})")
bi._VB["bt"] = True
kd = open_koppel()
_rij_namen = list(kd.rijen) if kd is not None else []
klopt(kd is not None and kd.isVisible() and isinstance(kd.koppelaar, sn.NepKoppelaar) and not _kde,
      "bluetooth: 'Nieuw apparaat koppelen' opent BugOS' eigen venster (geen KDE-wizard)")
klopt(_rij_namen[:1] == ["Galaxy Buds2"] and set(_rij_namen) == {"Galaxy Buds2", "Keyboard K380", "Galaxy A54",
                                                                    "Xbox Wireless Controller"},
      f"bluetooth: na het zoeken 4 apparaten (zonder naam niet), de dichtstbijzijnde eerst ({_rij_namen})")
klopt(kd.rijen["Galaxy A54"].uitleg.text() == "Telefoon" and kd.rijen["Galaxy Buds2"].uitleg.text() == "Koptelefoon of speaker",
      "bluetooth: elk apparaat zegt in gewone woorden wat het is")
klopt(kd.height() <= sn.vrije_hoogte(kd) and kd.weg_knop.isVisible(), "bluetooth: het venster past op het scherm")

# de telefoon: 'Nee, ze zijn anders' -> codes; opnieuw -> 'Ja, koppelen' -> gekoppeld
kd.rijen["Galaxy A54"].geklikt.emit()
wacht_ms(700)
klopt(kd.staat == "vergelijk" and kd.code.text() == "284 913" and kd.ja_knop.text() == "Ja, koppelen"
      and kd.nee_knop.text() == "Nee, ze zijn anders" and kd.code.accessibleName() == "2 8 4 9 1 3",
      f"bluetooth: telefoon: 'Zie je deze code ook?' met 284 913 ({kd.staat}, {kd.code.text()!r})")
kd.nee_knop.click()
wacht_ms(600)
klopt(kd.staat == "fout" and "codes kwamen niet overeen" in kd.banner.tekst.text()
      and kd.nee_knop.text() == "Terug naar de lijst" and kd.ja_knop.text() == "Opnieuw proberen",
      f"bluetooth: 'Nee' -> de codes kwamen niet overeen, met 'Terug naar de lijst' en 'Opnieuw proberen' ({kd.banner.tekst.text()!r})")
kd.ja_knop.click()
wacht_ms(700)
klopt(kd.staat == "vergelijk", "bluetooth: 'Opnieuw proberen' koppelt hetzelfde apparaat nog eens")
kd.ja_knop.click()
wacht_ms(800)
wacht()
klopt(not kd.isVisible() and "Galaxy A54" in bt.melding.tekst.text() and "gekoppeld" in bt.melding.tekst.text()
      and any(a.naam == "Galaxy A54" for a in bi.bt_apparaten()),
      f"bluetooth: 'Ja, koppelen' -> gekoppeld, het venster dicht, de telefoon in de lijst ({bt.melding.tekst.text()!r})")
wacht()
klopt(any(r.titel.text() == "Galaxy A54" for r in bt.lijst.findChildren(sn.Rij)),
      "bluetooth: de nieuwe telefoon staat op de pagina")

# het toetsenbord: de code typen, met hoeveel cijfers er al getypt zijn
kd = open_koppel()
klopt("Galaxy A54" not in kd.rijen, "bluetooth: een gekoppeld apparaat staat niet meer in de lijst om te koppelen")
kd.rijen["Keyboard K380"].geklikt.emit()
wacht_ms(500)
klopt(kd.staat == "typ" and kd.code.text() == "503 172" and "Typ deze code op Keyboard K380" in kd.vraag_label.text(),
      f"bluetooth: toetsenbord: 'Typ deze code' met 503 172 ({kd.code.text()!r})")
wacht_ms(500)
klopt("2 van de 6 cijfers getypt" in kd.code_onder.text(), f"bluetooth: je ziet hoeveel cijfers getypt zijn ({kd.code_onder.text()!r})")
wacht_ms(1600)
wacht()
klopt(not kd.isVisible() and "Keyboard K380 is gekoppeld en verbonden" in bt.melding.tekst.text(),
      f"bluetooth: toetsenbord gekoppeld en verbonden ({bt.melding.tekst.text()!r})")

# een oud apparaat met een pincode
kd = open_koppel()
kd.koppelaar.pin_voor = "Galaxy Buds2"
kd.rijen["Galaxy Buds2"].geklikt.emit()
wacht_ms(600)
klopt(kd.staat == "pin" and kd.invoer.isVisible() and kd.invoer.text() == "0000" and kd.ja_knop.isEnabled()
      and "0000 of 1234" in kd.invoer_uitleg.text(), "bluetooth: pincode: het veld met 0000, en waar je hem vindt")
kd.invoer.setText("")
klopt(not kd.ja_knop.isEnabled(), "bluetooth: pincode: leeg kan niet")
# Annuleren tijdens het koppelen: terug naar de lijst, en de late uitslag doet niets meer
kd.weg_knop.click()
wacht_ms(500)
klopt(kd.isVisible() and kd.staat == "lijst" and kd.stapel.currentIndex() == 0,
      "bluetooth: Annuleren tijdens het koppelen gaat terug naar de lijst")
# geluid dat koppelt maar (nog) niet verbindt: dat zeggen, niet 'gelukt'
_oud_vv = bi.bt_vertrouw_en_verbind
bi.bt_vertrouw_en_verbind = lambda pad, adres="": (True, False)
kd.koppelaar.pin_voor = ""
kd.rijen["Galaxy Buds2"].geklikt.emit()
wacht_ms(1100)
wacht()
bi.bt_vertrouw_en_verbind = _oud_vv
klopt(not kd.isVisible() and bt.melding.tekst.text() == "Galaxy Buds2 is gekoppeld, maar niet verbonden.",
      f"bluetooth: gekoppeld maar niet verbonden: dat zeggen ({bt.melding.tekst.text()!r})")
wacht()

# A device that never showed a code (a headset, a controller) and refused: not "the codes did not match", but that it
# probably still remembers an old pairing, and how to clear that (the owner's Crusher Evo, 2026-12-13).
kd = open_koppel()
kd.rijen["Xbox Wireless Controller"].geklikt.emit()
wacht_ms(100)
kd.bij_gekoppeld(kd.pad, "org.bluez.Error.AuthenticationFailed")
klopt(kd.staat == "fout" and "codes" not in kd.banner.tekst.text() and "oude koppeling" in kd.banner.tekst.text()
      and kd.ja_knop.text() == "Opnieuw proberen",
      f"bluetooth: no code shown and refused: 'it still remembers an old pairing', with Try again ({kd.banner.tekst.text()!r})")
kd.reject()
wacht()

# niets gevonden, bluetooth uit tijdens het zoeken, de kaart weg
kd = sn.KoppelDialoog(bt, sn.NepKoppelaar())
kd.koppelaar.stop_klokken()
kd.open()
kd.niets.stop()
kd.toon_lijst_inhoud()
_titels = [r.titel.text() for r in kd.groep.findChildren(sn.Rij)]
klopt(_titels == ["Nog niets gevonden"], f"bluetooth: na een tijdje niets gevonden: dat zeggen, met wat je kunt doen ({_titels})")
kd.koppelaar.gevonden.emit(bi.BtStand("/org/bluez/hci0", False, "off", []))
klopt("Bluetooth staat uit" in kd.zoek_banner.tekst.text(), "bluetooth: uitgezet tijdens het zoeken: 'Bluetooth staat uit'")
kd.koppelaar.gevonden.emit(bi.BtStand())
klopt("doet het nu niet" in kd.zoek_banner.tekst.text(), "bluetooth: de kaart is weg: 'Bluetooth doet het nu niet'")


# B319: signal strengths change all the time. A row keeps its place (the mouse is on it), a new device comes at the end.
def _nearby(**strength) -> list:
    """BlueZ sees these devices (name=dBm); what the window shows, from top to bottom."""
    kd.koppelaar.gevonden.emit(bi.BtStand("/org/bluez/hci0", True, "on", [
        bi.BtGevonden(pad=f"/org/bluez/hci0/dev_{n}", adres=n, naam=n, soort="", gekoppeld=False, verbonden=False,
                      sterkte=s, batterij=None) for n, s in strength.items()]))
    app.processEvents()
    _shown = [r for r in kd.groep.findChildren(sn.Rij) if r.isVisible()]
    return [r.titel.text() for r in sorted(_shown, key=lambda r: r.mapTo(kd, r.rect().topLeft()).y())]


_first = _nearby(Phones=-55, Television=-63)
kd.activateWindow()
_row = kd.rijen["Phones"]
_row.setFocus()
_then = _nearby(Phones=-71, Television=-45, Mouse=-40)
klopt(_first == ["Phones", "Television"] and _then == ["Phones", "Television", "Mouse"],
      f"B319: rows keep their place, the nearest does not jump to the top ({_first} -> {_then})")
klopt(kd.rijen.get("Phones") is _row and _row.hasFocus(), "B319: and stay the same row, with the keyboard on it")
_gone, _back = _nearby(Television=-45, Mouse=-40), _nearby(Phones=-30, Television=-45, Mouse=-40)
klopt(_gone == ["Television", "Mouse"] and _back == ["Television", "Mouse", "Phones"],
      f"B319: a device that is gone leaves the list, and comes back at the end ({_gone}, {_back})")
klopt(_nearby() == ["Nog niets gevonden"] and _nearby(Mouse=-40) == ["Mouse"],
      "B319: 'Nothing found yet' stands there only when there is nothing")
kd.reject()
klopt(kd.koppelaar.gesloten, "bluetooth: dicht = stoppen met zoeken")
wacht()

# bluetooth uit: eerst aanzetten; uit met een knop op de computer: zeggen wat je moet doen
bi._VB["bt"] = False
kd = open_koppel(300)
klopt(bi._VB["bt"] and kd is not None and kd.isVisible(), "bluetooth: staat bluetooth uit, dan zet 'koppelen' hem eerst aan")
kd.reject()
wacht()
bt.koppel_dialoog = None
_oud_hard = bi.bt_hard_uit
bi.bt_hard_uit = lambda: True
bt.koppel_nieuw()
wacht()
klopt(getattr(bt, "koppel_dialoog", None) is None and "vliegtuigstand" in bt.melding.tekst.text(),
      f"bluetooth: uit met een knop op de computer: geen venster, maar wat je moet doen ({bt.melding.tekst.text()!r})")
bt.toon((False, [], True, True))
klopt("vliegtuigstand" in bt.hoofd.uitleg.text(), "bluetooth: ook de regel bovenaan zegt dat de knop op de computer uit staat (N15)")
bi.bt_hard_uit = _oud_hard
subprocess.Popen = _oud_popen
klopt(not _kde, f"bluetooth: nergens een KDE-venster ({_kde})")
klopt("bluedevil" not in _bron_pag and "kcm_" not in (PY / "bugos_settings_netwerk.py").read_text(encoding="utf-8")
      and sn.BluetoothPagina.kde == "" and not hasattr(sn, "kde_instelling"),
      "bluetooth: de pagina verwijst niet meer naar KDE (bluedevil, kcm_bluetooth)")
# B320: headphones that you switch on connect by themselves, and a mouse goes away: the open page shows it.


def bt_rows() -> dict:
    return {r.titel.text(): r for r in (bt.lijst.lay.itemAt(i).widget() for i in range(bt.lijst.lay.count()))
            if isinstance(r, sn.Rij)}


_phones, _was = "AA:BB:CC:DD:EE:01", set(bi._VB["bt_verbonden"])
bi._VB["bt"] = True
bi._VB["bt_verbonden"].clear()
venster.show()
bt.ververs()
wacht()
if hasattr(bt, "follow"):
    bt.follow.timer.setInterval(30)
_name = next(a.naam for a in bi.bt_apparaten() if a.adres == _phones)
_rows = bt_rows()
wacht_ms(200)
_same = all(bt_rows()[n] is r for n, r in _rows.items())
venster.activateWindow()
_rows[_name].rechts.setFocus()
wacht()
bi._VB["bt_verbonden"].add(_phones)
wacht_ms(200)
_row = bt_rows()[_name]
klopt(_row.uitleg.text().startswith("Verbonden") and "1 verbonden" in bt.hoofd.uitleg.text() and _same
      and _row.rechts.hasFocus(),
      f"B320: the open page follows a device that connects by itself ({_row.uitleg.text()}, {bt.hoofd.uitleg.text()}); "
      f"rows stay when nothing changed ({_same}), and so does the keyboard ({_row.rechts.hasFocus()})")
bi._VB["bt"] = False
wacht_ms(200)
klopt(not bt.schakel.isChecked() and bt.hoofd.uitleg.text() == "Uit", "B320: and Bluetooth off in the quick menu")
bi._VB["bt"] = True
bi._VB["bt_verbonden"].clear()
bi._VB["bt_verbonden"].update(_was)
if hasattr(bt, "follow"):
    bt.follow.timer.setInterval(3000)
venster.hide()
bt.ververs()
wacht()
_real_forget, _said = bi.bt_vergeet, {}
for _answer in ("", "uit", "anders"):
    bi.bt_vergeet = lambda _address, a=_answer: a
    bt.melding.hide()
    bt.vergeet(bi.Apparaat("AA:BB:CC:DD:EE:01", "Old headphones", "audio-headset", False, None))
    wacht()
    _said[_answer] = bt.melding.tekst.text() if not bt.melding.isHidden() else ""
bi.bt_vergeet = _real_forget
klopt(_said == {"": "", "uit": "Zet eerst Bluetooth aan.", "anders": "Kan Old headphones niet vergeten."},
      f"B317: the page says why a device could not be forgotten ({_said})")
klopt(sn.apparaat_icoon("input-mouse") == "muis" and sn.apparaat_icoon("audio-headset") == "geluid",
      "bluetooth: een gekoppelde muis heeft een muis-icoon (niet het bluetooth-teken)")

# 27. ons BlueZ-agent, zonder bus: met een nep-bericht
from PySide6.QtDBus import QDBusObjectPath  # noqa: E402


class NepBericht:
    def __init__(self):
        self.later = False

    def setDelayedReply(self, v):  # noqa: N802
        self.later = v

    def createReply(self, *a):  # noqa: N802, ARG002
        return ("antwoord",)

    def createErrorReply(self, naam, tekst):  # noqa: N802, ARG002
        return ("fout", naam)


class NepK(QObject):
    vraag = Signal(str, str, object)


agent = sn.BluetoothAgent()
verstuurd: list = []
agent.stuur = verstuurd.append
nk = NepK()
nk.pad = "/org/bluez/hci0/dev_X"
agent.koppelaar = nk
vragen: list = []
nk.vraag.connect(lambda *a: vragen.append(a))
_m = NepBericht()
agent.RequestConfirmation(QDBusObjectPath(nk.pad), 123456, _m)
klopt(_m.later and vragen == [("vergelijk", nk.pad, 123456)] and not verstuurd,
      "agent: 'zie je deze code?' wacht op jouw klik (geen antwoord vanzelf)")
agent.antwoord(True)
klopt(verstuurd == [("antwoord",)], "agent: 'Ja' stuurt het antwoord aan BlueZ")
_m2 = NepBericht()
agent.RequestConfirmation(QDBusObjectPath("/org/bluez/hci0/dev_ANDER"), 1, _m2)
klopt(verstuurd[-1] == ("fout", "org.bluez.Error.Rejected") and len(vragen) == 1,
      "agent: een vraag over een ander apparaat wordt meteen geweigerd")
_m3 = NepBericht()
agent.AuthorizeService(QDBusObjectPath(nk.pad), "0000110b-0000-1000-8000-00805f9b34fb", _m3)
_m4 = NepBericht()
agent.AuthorizeService(QDBusObjectPath("/org/bluez/hci0/dev_ANDER"), "x", _m4)
klopt(verstuurd[-2:] == [("antwoord",), ("fout", "org.bluez.Error.Rejected")],
      "agent: toestemming alleen voor het apparaat dat je koppelt")
QTimer.singleShot(0, lambda: agent.geef(42))
klopt(agent.RequestPasskey(QDBusObjectPath(nk.pad)) == 42 and vragen[-1][0] == "passkey",
      "agent: de code die je typt, gaat als getal terug (wachtlus)")
QTimer.singleShot(0, agent.Cancel)
klopt(agent.RequestPinCode(QDBusObjectPath(nk.pad)) == "" and vragen[-1][0] == "stop",
      "agent: BlueZ stopt (Cancel) tijdens een vraag: de wachtlus stopt, het venster hoort het")
agent.DisplayPasskey(QDBusObjectPath(nk.pad), 503172, 3)
klopt(vragen[-1] == ("typ", nk.pad, (503172, 3)), "agent: de code om te typen, met hoeveel er getypt zijn")
_m5 = NepBericht()
agent.RequestConfirmation(QDBusObjectPath(nk.pad), 7, _m5)
_n = len(verstuurd)
agent.annuleer()
klopt(verstuurd[_n:] == [("fout", "org.bluez.Error.Canceled")], "agent: venster dicht tijdens een vraag: 'Canceled'")
agent.koppelaar = None

# B-25: geen KDE-popjes 'Verbinding Bekabelde verbinding 1 geactiveerd/gedeactiveerd': BugOS toont de netwerkstand
# zelf. Alleen gewone gebeurtenissen gaan uit (Action=None, zoals KDE zelf voor uit), fouten meldt KDE nog wel. Sinds
# KDE-minder (2026-11-30, tools/test_kde_minder.py) staan ook 'Niet meer verbonden' en 'Beperkte verbinding' stil;
# elke andere gebeurtenis in het bestand (zoals een Failed...-melding of CaptivePortal) laat deze test falen.
import configparser  # noqa: E402
_nm = configparser.ConfigParser(interpolation=None)
_nm.read(ROOT / "system_files/etc/xdg/networkmanagement.notifyrc", encoding="utf-8")
_NM_GEWOON = ["Event/ConnectionActivated", "Event/ConnectionDeactivated", "Event/NoLongerConnected",
              "Event/LimitedConnectivity"]
klopt(_nm.get("Event/ConnectionActivated", "Action", fallback=None) == "None"
      and _nm.get("Event/ConnectionDeactivated", "Action", fallback=None) == "None"
      and [s for s in _nm.sections() if s.startswith("Event/")] == _NM_GEWOON,
      "B-25: KDE meldt 'verbinding geactiveerd/gedeactiveerd' niet meer; andere netwerkmeldingen (fouten) blijven")

# ==================================================================== eind ===
venster.close()
shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
