"""BugOS: de regels van het wachtwoordvenster voor beheerderstaken (polkit), zonder Qt en zonder GLib.

Jip-en-Janneke: wil een app iets doen wat alleen een beheerder mag (een schijf wissen, BugOS bijwerken, de firewall
uitzetten), dan vraagt polkit om een wachtwoord. Dat vragen doet een 'agent': in BugOS is dat bugos-polkit-agent
(de dienst, met polkit en PAM) en bugos-wachtwoord (het venster). Die twee praten met regels JSON:

  van de dienst naar het venster (stdin):
    {"soort": "begin", "bericht": ..., "actie": ..., "programma": ..., "gebruikers": [...], "gekozen": 0}
    {"soort": "vraag", "tekst": "Password: ", "zichtbaar": false}     PAM vraagt iets (meestal het wachtwoord)
    {"soort": "info", "tekst": ...}  /  {"soort": "fout", "tekst": ...}   PAM zegt iets (vingerafdruk, ...)
    {"soort": "mislukt"}              het wachtwoord klopte niet: nog eens
    {"soort": "gelukt"}               klaar: het venster gaat dicht
    {"soort": "stop"}                 polkit stopt de vraag (de app gaf het op): het venster gaat dicht
  van het venster naar de dienst (stdout):
    {"soort": "getoond"}              het venster staat op het scherm (anders werkt het venster niet: vangnet)
    {"soort": "antwoord", "tekst": ...}   wat je typte (het wachtwoord: alleen via deze pijp, nooit in een log)
    {"soort": "gebruiker", "index": 1}    een andere beheerder gekozen
    {"soort": "annuleer"}

Zie docs/STANDALONE.md (Het wachtwoordvenster).
"""

from __future__ import annotations

import grp
import json
import os
import pwd
from dataclasses import asdict, dataclass

AGENT_PAD = "/org/bugos/PolicyKit1/AuthenticationAgent"
GEANNULEERD = "org.freedesktop.PolicyKit1.Error.Cancelled"
MAX_REGEL = 64 * 1024   # een bericht van het venster is nooit langer (een wachtwoord van 64 kB: dan klopt er iets niet)


@dataclass
class Gebruiker:
    uid: int
    naam: str           # inlognaam
    volledig: str       # de naam die je ziet ('Bugie de Bug'); leeg = de inlognaam


def _gebruiker(uid: int) -> Gebruiker | None:
    try:
        p = pwd.getpwuid(uid)
    except KeyError:
        return None
    return Gebruiker(uid, p.pw_name, (p.pw_gecos or "").split(",")[0].strip())


def gebruikers_uit(identiteiten: list, mijn_uid: int | None = None) -> list[Gebruiker]:
    """Van wie mag het wachtwoord? polkit geeft gebruikers ('unix-user', {'uid': 1000}) en groepen ('unix-group',
    {'gid': 10}: iedereen in die groep, zoals wheel). Elke gebruiker één keer; jijzelf eerst (dan hoef je niets te
    kiezen), root als laatste (op BugOS heeft root meestal geen wachtwoord)."""
    gezien: dict[int, Gebruiker] = {}

    def voeg(uid: int) -> None:
        if uid not in gezien:
            g = _gebruiker(uid)
            if g is not None:
                gezien[uid] = g

    for item in identiteiten:
        try:
            soort, waarden = item[0], item[1]
        except (TypeError, IndexError):
            continue
        if soort == "unix-user" and "uid" in waarden:
            voeg(int(waarden["uid"]))
        elif soort == "unix-group" and "gid" in waarden:
            try:
                groep = grp.getgrgid(int(waarden["gid"]))
            except KeyError:
                continue
            for naam in groep.gr_mem:
                try:
                    voeg(pwd.getpwnam(naam).pw_uid)
                except KeyError:
                    continue
            for p in pwd.getpwall():   # wie de groep als hoofdgroep heeft, staat niet in gr_mem
                if p.pw_gid == groep.gr_gid:
                    voeg(p.pw_uid)
    mijn_uid = os.getuid() if mijn_uid is None else mijn_uid
    return sorted(gezien.values(), key=lambda g: (g.uid != mijn_uid, g.uid == 0, g.uid))


def pam_tekst(tekst: str, t) -> str:
    """Wat PAM vraagt, in gewone taal. 'Password: ' wordt 'Wachtwoord'; iets anders (een code, een vingerafdruk)
    blijft zoals PAM het zegt, zonder dubbele punt aan het eind."""
    kaal = tekst.strip().rstrip(":").strip()
    if kaal.lower() in ("password", "wachtwoord", "passwort", "mot de passe", "contraseña", ""):
        return t("Wachtwoord", "Password")
    return kaal


def schoon_bericht(bericht: str, t) -> str:
    """De zin van polkit (uit het .policy-bestand van de app), of een eigen zin als er niets staat."""
    bericht = " ".join((bericht or "").split())
    return bericht or t("Een app wil iets doen waarvoor een beheerder nodig is.",
                        "An app wants to do something that needs an administrator.")


def programma_uit(details: dict) -> str:
    """Bij pkexec: welk programma wil als beheerder draaien (voor 'Meer weten')."""
    return str(details.get("command_line") or details.get("program") or "")[:500]


def begin_bericht(actie: str, bericht: str, details: dict, gebruikers: list[Gebruiker], t) -> dict:
    return {"soort": "begin", "actie": actie, "bericht": schoon_bericht(bericht, t),
            "programma": programma_uit(details), "gebruikers": [asdict(g) for g in gebruikers], "gekozen": 0}


def regel(bericht: dict) -> str:
    return json.dumps(bericht, ensure_ascii=False) + "\n"


def lees_regel(tekst: str) -> dict | None:
    """Een regel van het venster; None als hij niet klopt (dan doen we er niets mee)."""
    if len(tekst) > MAX_REGEL:
        return None
    try:
        data = json.loads(tekst)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("soort") not in ("getoond", "antwoord", "gebruiker", "annuleer"):
        return None
    if data["soort"] == "antwoord" and not isinstance(data.get("tekst"), str):
        return None
    if data["soort"] == "gebruiker" and (not isinstance(data.get("index"), int) or isinstance(data["index"], bool)):
        return None
    return data


def kde_agent() -> str:
    """Het wachtwoordvenster van KDE: de reserve (zie bugos-wachtwoord-of-kde). style.sh zet de link
    /usr/libexec/bugos-kde-polkit-agent naar het programma uit plasma-polkit-agent.service."""
    eigen = os.environ.get("BUGOS_KDE_POLKIT_AGENT")
    if eigen:
        return eigen if os.access(eigen, os.X_OK) else ""
    for pad in ("/usr/libexec/bugos-kde-polkit-agent", "/usr/libexec/polkit-kde-authentication-agent-1",
                "/usr/libexec/kf6/polkit-kde-authentication-agent-1"):
        if os.access(pad, os.X_OK):
            return pad
    return ""
