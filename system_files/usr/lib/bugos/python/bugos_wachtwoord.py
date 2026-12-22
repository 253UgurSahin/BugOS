"""BugOS-wachtwoordvenster (polkit), het deel zonder Qt en zonder polkit: wat er gevraagd wordt, door wie, aan wie,
en het verloop van één verzoek. Daardoor is alles hier te testen met nep-onderdelen (tools/test_wachtwoord.py).

Hoe het samenhangt:
  Wil een programma iets als beheerder doen (pkexec, of een systeemdienst die het aan polkit vraagt), dan vraagt
  polkitd de 'agent' van deze sessie om toestemming. Dat is /usr/libexec/bugos-wachtwoord (gestart door
  plasma-polkit-agent.service, zie de drop-in 50-bugos-wachtwoord.conf). Die maakt per verzoek een Afhandeling
  (hieronder) en een WachtwoordVenster (bugos_wachtwoord_venster). Het D-Bus-deel staat in bugos_wachtwoord_agent.

Geheimen:
  Het wachtwoord komt hier alleen langs als argument van Afhandeling.geef_wachtwoord() en gaat meteen door naar de
  helper van polkit (die draait als root en praat met PAM). Het wordt nergens bewaard, getoond of gelogd. De cookie
  van polkitd ook niet: alleen doorgeven aan het PAM-gesprek, nooit tonen of loggen.
  One exception: a password that is typed while PAM still waits for a finger is kept in Afhandeling.typed until PAM
  asks for it (usually well under a second), and dropped when the request ends or another account is chosen.

Alles wat van buiten komt (de melding van polkitd, tekst van PAM, namen uit .desktop-bestanden) is gewone tekst:
het venster zet het in labels met PlainText, zodat '<b>' nooit opmaak wordt.
"""

from __future__ import annotations

import gettext
import grp
import os
import pwd
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from bugos_base import TAAL, t

# Waarmee wij BeginAuthentication beantwoorden. Nagegaan in de VM (polkit 127):
#   GEANNULEERD -> polkitd noemt het 'dismissed' -> pkexec stopt met 126 ('Request dismissed')
#   leeg antwoord zonder geslaagd PAM-gesprek -> pkexec 127 ('Not authorized')
# De BugOS-apps lezen 126 als 'je klikte Annuleren' (bugos_settings_systeem.py, bugos_config_meldingen.py):
# Annuleren moet dus altijd GEANNULEERD zijn, nooit een leeg antwoord.
GEANNULEERD = "org.freedesktop.PolicyKit1.Error.Cancelled"
# Voor wat geen mens deed: een vreemde afzender, een verzoek zonder iemand die toestemming mag geven, een fout.
GEWEIGERD = "org.freedesktop.PolicyKit1.Error.Failed"
# Hooguit zoveel verzoeken wachtend achter het open venster. Meer is geen mens die klikt, maar een programma dat
# blijft vragen: dat krijgt meteen 'geannuleerd' (anders stapelen de vensters zich eindeloos op).
MAX_WACHTEND = 5
# pkexec zonder eigen polkit-regel: dan staat er alleen 'een programma als beheerder starten'. Daarom tonen we
# dan zichtbaar wélk programma (pkexec_opdracht), want daar moet je op letten.
PKEXEC_ACTIE = "org.freedesktop.policykit.exec"


# ------------------------------------------------------------------- het verzoek ---

@dataclass
class Verzoek:
    """Eén BeginAuthentication van polkitd, uitgepakt (D-Bus-signatuur sssa{ss}sa(sa{sv}))."""
    action_id: str
    melding: str              # van polkitd, al in onze taal (zie polkit_locale)
    icoon: str                # meestal leeg (nagegaan in polkit 127)
    details: dict[str, str]   # polkit 127 geeft alleen polkit.subject-pid en polkit.caller-pid (nagegaan)
    cookie: str               # geheim van polkitd: alleen doorgeven, nooit tonen of loggen
    uids: list[int]           # wie toestemming mag geven (polkitd maakt van 'unix-group:wheel' al gebruikers)

    @classmethod
    def uit_dbus(cls, waarden: tuple, groep_leden: Callable[[int], list[int]] | None = None) -> Verzoek:
        """Uit params.unpack(). Identiteiten zien eruit als ('unix-user', {'uid': 1000}) (nagegaan).

        Een groep ('unix-group', {'gid': 10}) stuurt polkitd normaal niet (hij zet die zelf al om in gebruikers);
        komt er toch een, dan nemen we de leden. Een PAM-gesprek kan alleen met een gebruiker, nooit met een groep.
        Andere soorten (unix-netgroup) slaan we over: daar kan dit venster niets mee."""
        action_id, melding, icoon, details, cookie, identiteiten = waarden
        leden = groep_leden or leden_van_groep
        uids: list[int] = []
        for soort, gegevens in identiteiten:
            if not isinstance(gegevens, dict):
                continue
            if soort == "unix-user" and isinstance(gegevens.get("uid"), int):
                uids.append(int(gegevens["uid"]))
            elif soort == "unix-group" and isinstance(gegevens.get("gid"), int):
                uids += leden(int(gegevens["gid"]))
        # Dubbele weg (iemand die zelf én via een groep mag), de volgorde van polkitd houden.
        return cls(str(action_id), str(melding), str(icoon),
                   {str(k): str(v) for k, v in dict(details).items()}, str(cookie), list(dict.fromkeys(uids)))

    def pid(self, sleutel: str) -> int:
        """polkit.subject-pid (wie het vraagt) of polkit.caller-pid (pkexec, of de systeemdienst); 0 = onbekend."""
        waarde = self.details.get(sleutel, "")
        return int(waarde) if waarde.isdigit() else 0


def leden_van_groep(gid: int) -> list[int]:
    """Gebruikers in een groep: de aanvullende leden én wie hem als eerste groep heeft."""
    try:
        groep = grp.getgrgid(gid)
    except (KeyError, OverflowError):
        return []
    uids = []
    for naam in groep.gr_mem:
        try:
            uids.append(pwd.getpwnam(naam).pw_uid)
        except KeyError:
            pass
    return uids + [p.pw_uid for p in pwd.getpwall() if p.pw_gid == gid]


# ------------------------------------------------------------------- wie geeft toestemming ---

@dataclass
class Account:
    uid: int
    naam: str          # inlognaam
    volle_naam: str    # zoals bij het installeren gegeven, anders de inlognaam met een hoofdletter
    foto: str          # foto van AccountsService (pad), of ''
    ik: bool           # dit ben jij


def fotomap() -> Path:
    """Zelfde plek en testvariabele als bugos_config_account.fotomap() (de foto's van het inlogscherm)."""
    return Path(os.environ.get("BUGOS_ACCOUNTS_ICONEN", "/var/lib/AccountsService/icons"))


def accounts(uids: list[int], ik: int | None = None,
             gebruiker: Callable[[int], object] = pwd.getpwuid) -> list[Account]:
    """Wie toestemming mag geven, met naam en foto: jij eerst (als je erbij hoort), root achteraan, de rest op naam.

    Alleen wie polkitd noemde: in dit venster kun je nooit zelf een gebruikersnaam typen (zo kan een programma
    je ook niet laten 'inloggen' als iemand anders dan polkitd toestaat). ik en gebruiker zijn er voor de tests."""
    ik = os.getuid() if ik is None else ik
    lijst = []
    for uid in uids:
        try:
            pw = gebruiker(uid)
        except (KeyError, OverflowError):
            continue      # een uid zonder account (net verwijderd): niet tonen, er kan toch niemand mee inloggen
        if uid == 0:
            vol = t("Beheerder (root)", "Administrator (root)")
        else:
            # De volle naam is het eerste stuk van het GECOS-veld ('Bugie de Vries,,,'), zoals Instellingen.
            vol = (pw.pw_gecos or "").split(",")[0].strip() or pw.pw_name[:1].upper() + pw.pw_name[1:]
        foto = fotomap() / pw.pw_name
        try:
            heeft_foto = foto.is_file() and os.access(foto, os.R_OK)
        except OSError:
            heeft_foto = False
        lijst.append(Account(uid, pw.pw_name, vol, str(foto) if heeft_foto else "", uid == ik))
    lijst.sort(key=lambda a: (not a.ik, a.uid == 0, a.volle_naam.lower(), a.uid))
    return lijst


# ------------------------------------------------------------------- wat er gevraagd wordt ---
# De kop van het venster, per actie-id: in gewone woorden wat er gebeurt als je 'Toestaan' kiest. Een lambda, zodat
# t() pas bij het tonen kiest (de taal van dat moment). Voor org.bugos.* staan hier dezelfde zinnen als de
# <description> in de eigen polkit-regels (system_files/usr/share/polkit-1/actions); een nieuwe org.bugos.*-actie
# die hier (nog) niet staat, krijgt vanzelf de <description> uit zijn eigen .policy-bestand (zie _uit_policy).
REDENEN: dict[str, Callable[[], str]] = {
    "org.bugos.android": lambda: t("Android-apps klaarzetten of verwijderen", "Set up or remove Android apps"),
    "org.bugos.login": lambda: t("Inloggen zonder wachtwoord aan- of uitzetten",
                                 "Sign in without a password (on or off)"),
    "org.bugos.printers": lambda: t("Een printer toevoegen of veranderen", "Add or change a printer"),
    "org.bugos.printers.zoeken": lambda: t("Printers met een kabel zoeken", "Look for printers with a cable"),
    "org.bugos.tijd": lambda: t("De klok van deze computer veranderen", "Change the clock of this computer"),
    "org.bugos.updates": lambda: t("Instellen hoe BugOS updatet", "Change how BugOS updates"),
    PKEXEC_ACTIE: lambda: t("Een programma als beheerder starten", "Run a program as administrator"),
    "org.freedesktop.udisks2.filesystem-mount-system": lambda: t("Een schijf in deze computer openen",
                                                                 "Open a drive inside this computer"),
    "org.freedesktop.udisks2.encrypted-unlock-system": lambda: t("Een versleutelde schijf openen",
                                                                 "Unlock an encrypted drive"),
    "org.freedesktop.udisks2.modify-device": lambda: t("Een schijf indelen of wissen", "Partition or erase a drive"),
    "org.freedesktop.udisks2.modify-device-system": lambda: t("Een schijf indelen of wissen",
                                                              "Partition or erase a drive"),
    "org.freedesktop.NetworkManager.settings.modify.system": lambda: t(
        "Een netwerk bewaren voor iedereen op deze computer", "Save a network for everyone on this computer"),
    "org.freedesktop.login1.power-off-multiple-sessions": lambda: t(
        "Uitzetten terwijl er nog iemand anders is ingelogd", "Shut down while someone else is signed in"),
    "org.freedesktop.login1.reboot-multiple-sessions": lambda: t(
        "Opnieuw opstarten terwijl er nog iemand anders is ingelogd", "Restart while someone else is signed in"),
    "org.freedesktop.login1.power-off-ignore-inhibit": lambda: t(
        "Uitzetten, ook al houdt een programma dat nu tegen", "Shut down even though a program is holding it back"),
    "org.freedesktop.login1.reboot-ignore-inhibit": lambda: t(
        "Opnieuw opstarten, ook al houdt een programma dat nu tegen",
        "Restart even though a program is holding it back"),
    "org.freedesktop.timedate1.set-time": lambda: t("De klok van deze computer veranderen",
                                                    "Change the clock of this computer"),
    "org.freedesktop.timedate1.set-timezone": lambda: t("De tijdzone veranderen", "Change the time zone"),
    "org.freedesktop.timedate1.set-ntp": lambda: t("De klok vanzelf gelijk laten lopen (aan of uit)",
                                                   "Set the clock automatically (on or off)"),
    "org.freedesktop.locale1.set-locale": lambda: t("De taal voor iedereen op deze computer veranderen",
                                                    "Change the language for everyone on this computer"),
    "org.freedesktop.locale1.set-keyboard": lambda: t("Het toetsenbord voor iedereen op deze computer veranderen",
                                                      "Change the keyboard for everyone on this computer"),
    "org.freedesktop.hostname1.set-static-hostname": lambda: t("De naam van deze computer veranderen",
                                                               "Change the name of this computer"),
    "org.freedesktop.hostname1.set-hostname": lambda: t("De naam van deze computer veranderen",
                                                        "Change the name of this computer"),
    "org.freedesktop.accounts.user-administration": lambda: t("Een account toevoegen, veranderen of verwijderen",
                                                              "Add, change or remove an account"),
    "org.freedesktop.systemd1.manage-units": lambda: t("Een onderdeel van het systeem starten of stoppen",
                                                       "Start or stop a part of the system"),
    "org.freedesktop.systemd1.manage-unit-files": lambda: t("Kiezen welke onderdelen van het systeem meestarten",
                                                            "Choose which parts of the system start by themselves"),
}
# Voor een hele familie acties: vager dan REDENEN, daarom zet het venster de melding van polkitd er klein onder
# (die noemt vaak precies welke schijf of welk netwerk). De eerste die past, telt.
VOORVOEGSELS: list[tuple[str, Callable[[], str]]] = [
    ("org.freedesktop.udisks2.", lambda: t("Iets met een schijf doen", "Do something with a drive")),
    ("org.freedesktop.NetworkManager.", lambda: t("Iets aan het netwerk veranderen", "Change a network setting")),
    ("org.projectatomic.rpmostree1.", lambda: t("BugOS bijwerken of het systeem veranderen",
                                                "Update BugOS or change the system")),
    ("org.freedesktop.Flatpak.", lambda: t("Apps voor iedereen op deze computer beheren",
                                           "Manage apps for everyone on this computer")),
    ("org.fedoraproject.FirewallD1.", lambda: t("De firewall veranderen", "Change the firewall")),
    ("org.freedesktop.fwupd.", lambda: t("De firmware van deze computer bijwerken",
                                         "Update the firmware of this computer")),
    ("org.opensuse.cupspkhelper.mechanism.", lambda: t("Printers instellen", "Set up printers")),
    ("org.freedesktop.bolt.", lambda: t("Een Thunderbolt-apparaat toestaan", "Allow a Thunderbolt device")),
    ("org.freedesktop.timedate1.", lambda: t("De klok of de tijdzone veranderen", "Change the clock or the time zone")),
    ("org.kde.kcontrol.", lambda: t("Een instelling voor iedereen op deze computer bewaren",
                                    "Save a setting for everyone on this computer")),
]

# Waar polkit zijn regels (.policy) leest. In tests een eigen map (BUGOS_POLKIT_ACTIES).
_POLICY_CACHE: dict[str, dict[str, str]] = {}


def policy_map() -> Path:
    return Path(os.environ.get("BUGOS_POLKIT_ACTIES", "/usr/share/polkit-1/actions"))


def _lees_policies() -> dict[str, dict[str, str]]:
    """Alle <description>'s uit de .policy-bestanden: {actie-id: {taal: tekst}} ('' = de Engelse zonder xml:lang).
    Eén keer per proces, alleen als het nodig is (een actie die niet in REDENEN staat). De bestanden zijn van root
    (/usr/share), dus te vertrouwen; ElementTree haalt geen externe DTD op."""
    if _POLICY_CACHE:
        return _POLICY_CACHE
    import xml.etree.ElementTree as ET
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    try:
        bestanden = sorted(policy_map().glob("*.policy"))
    except OSError:
        bestanden = []
    for bestand in bestanden:
        try:
            boom = ET.parse(bestand)
        except (OSError, ET.ParseError):
            continue      # een kapot bestand van een ander pakket mag ons venster niet stoppen
        for actie in boom.getroot().iter("action"):
            teksten = {}
            for d in actie.findall("description"):
                if d.text and d.text.strip():
                    teksten[d.get(xml_lang, "")] = " ".join(d.text.split())
            if teksten:
                _POLICY_CACHE[actie.get("id", "")] = teksten
    _POLICY_CACHE.setdefault("", {})   # niet leeg: zo lezen we de map maar één keer, ook als er niets in staat
    return _POLICY_CACHE


def _uit_policy(action_id: str) -> str:
    """De <description> van een BugOS-actie, in jouw taal als die er is, anders de Engelse."""
    teksten = _lees_policies().get(action_id) or {}
    return teksten.get(TAAL) or teksten.get("", "")


def _zin(action_id: str) -> tuple[str, bool]:
    """(kop, precies). precies=False: een vage zin (voorvoegsel of algemeen), dan hoort de melding van polkitd erbij."""
    vast = REDENEN.get(action_id)
    if vast is not None:
        return vast(), True
    if action_id.startswith("org.bugos."):
        # Een nieuwe BugOS-regel die hier nog niet staat: de eigen zin uit de .policy (die schrijft BugOS al in
        # gewone woorden). Zonder .policy: de algemene zin hieronder.
        eigen = _uit_policy(action_id)
        if eigen:
            return eigen, True
    for begin, zin in VOORVOEGSELS:
        if action_id.startswith(begin):
            return zin(), False
    return t("Iets aan deze computer veranderen", "Change something on this computer"), False


def reden(verzoek: Verzoek) -> str:
    """De kop van het venster: wat er gevraagd wordt, in gewone woorden."""
    return _zin(verzoek.action_id)[0]


def systeem_zin(verzoek: Verzoek) -> str:
    """Bij een actie die BugOS niet precies kent: de melding van polkitd zelf (al in jouw taal), klein onder de kop.
    Bij pkexec niet: daar staat het programma zelf al zichtbaar (pkexec_opdracht), en de melding van polkitd is
    dan alleen een lelijke herhaling ('Authenticatie is vereist om `/usr/bin/true' uit te voeren als ...')."""
    if verzoek.action_id == PKEXEC_ACTIE or _zin(verzoek.action_id)[1]:
        return ""
    return " ".join(verzoek.melding.split())[:300]


def uitleg(app: str, ben_beheerder: bool, bekend: bool = True) -> str:
    """De regel onder de kop: wie het vraagt en waarom er een wachtwoord nodig is.

    De naam van een app tussen aanhalingstekens (zoals elders in BugOS: 'BugOS klassiek'): een naam die zelf een
    zin is, las anders als een rare zin ("Er werkt iets niet vraagt dit."). bekend=False: onze eigen woorden
    ('Een programma'), die horen gewoon in de zin."""
    naam = "'{app}'".format(app=app) if bekend else app
    if ben_beheerder:
        tekst = t("{app} vraagt dit. Het geldt voor de hele computer, daarom is je wachtwoord nodig.",
                  "{app} is asking for this. It affects the whole computer, so your password is needed.")
    else:
        tekst = t("{app} vraagt dit. Hiervoor is een beheerder van deze computer nodig: vraag of die even het "
                  "wachtwoord typt.",
                  "{app} is asking for this. This needs an administrator of this computer: ask them to type "
                  "their password.")
    return tekst.format(app=naam)


# ------------------------------------------------------------------- wie het vraagt ---

@dataclass
class App:
    naam: str            # 'Instellingen', of 'Een programma'
    icoon: str           # pictogramnaam uit het .desktop-bestand, of ''
    programma: str       # het programma zelf (opdrachtregel, ingekort), voor Details
    bekend: bool = True  # False: we weten niet wie het vraagt (naam is dan onze eigen 'Een programma')


def proc() -> Path:
    return Path(os.environ.get("BUGOS_PROC", "/proc"))   # nep-/proc in tests, net als Taakbeheer


def _lees(pad: Path) -> str:
    try:
        return pad.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _opdrachtregel(pid: int) -> list[str]:
    """De opdrachtregel van een proces (de delen van /proc/<pid>/cmdline). Leeg als het proces weg is."""
    if pid <= 0:
        return []
    return [d for d in _lees(proc() / str(pid) / "cmdline").split("\0") if d]


# Programma's die een script uitvoeren: dan is het script 'het programma' (/usr/bin/python3 /usr/bin/bugos-settings
# is Instellingen, /usr/bin/bash /usr/bin/bugos-tijd is bugos-tijd).
TOLKEN = re.compile(r"(python\d*(\.\d+)?|bash|sh|dash|zsh|perl\d*(\.\d+)?|ruby|node|gjs)")


def app_van_proces(pid: int) -> App:
    """Welk programma vraagt het (polkit.subject-pid)? Alleen om te tonen, nooit om iets te beslissen: een nummer
    van een proces kan intussen hergebruikt zijn, en een programma van jezelf kan zich anders noemen.
      1. De systemd-eenheid (app-<id>-<n>.scope, zoals KDE en bugos_base.eigen_plek die maken) -> .desktop-bestand.
      2. Anders de opdrachtregel: bij een tolk (python3, bash) het script, anders het programma zelf."""
    import bugos_desktop   # (hier pas: dit bestand laadt zonder Qt; bugos_desktop ook)
    onbekend = App(t("Een programma", "A program"), "", "", bekend=False)
    delen = _opdrachtregel(pid)
    programma = " ".join(delen[:3])[:200]
    groep = _lees(proc() / str(pid) / "cgroup").strip().split("::", 1)[-1] if pid > 0 else ""
    if groep:
        import bugos_tasks   # soort_van(): dezelfde regels als Taakbeheer (laadt Qt, maar die draait hier toch al)
        soort, app_id, _eenheid = bugos_tasks.soort_van(groep)
        if soort == "app":
            info = bugos_desktop.app_info(app_id)
            if info:
                return App(info[0], info[1], programma)
    if not delen:
        return onbekend
    eerste = os.path.basename(delen[0])
    if TOLKEN.fullmatch(eerste):
        eerste = next((os.path.basename(d) for d in delen[1:] if not d.startswith("-")), eerste)
    info = bugos_desktop.app_info(eerste)
    return App(info[0], info[1], programma) if info else App(eerste, "", programma)


# Mappen van het systeem zelf: een programma daaruit tonen we met alleen zijn naam ('systemctl'). Komt het ergens
# anders vandaan (/tmp, je thuismap), dan het hele pad: dat is precies waar je op moet letten.
SYSTEEM_MAPPEN = ("/usr/bin", "/usr/sbin", "/usr/libexec", "/usr/lib", "/bin", "/sbin", "/usr/local/bin")


def pkexec_delen(verzoek: Verzoek) -> list[str]:
    """Wat pkexec als beheerder gaat starten: de opdrachtregel van pkexec zelf (polkit.caller-pid; leesbaar ook al
    draait pkexec als root, nagegaan), zonder 'pkexec' en zijn eigen opties. Leeg als de vrager geen pkexec is."""
    delen = _opdrachtregel(verzoek.pid("polkit.caller-pid"))
    if not delen or os.path.basename(delen[0]) != "pkexec":
        return []
    rest = delen[1:]
    while rest and rest[0].startswith("-"):
        if rest[0] in ("--user", "-u"):
            rest = rest[2:]            # --user <naam>
        elif rest[0] == "--":
            rest = rest[1:]
            break
        else:
            rest = rest[1:]            # --disable-internal-agent, --keep-cwd, --user=<naam>
    return rest


def pkexec_opdracht(verzoek: Verzoek, kort: bool = True) -> str:
    """Bij pkexec: wat er als beheerder gaat draaien, precies (shlex: 'sh -c "rm -r x"' blijft herkenbaar één
    argument). kort=True: een programma uit een systeemmap met alleen zijn naam ('pkexec /usr/bin/systemctl restart
    cups' -> 'systemctl restart cups'), en hooguit 300 tekens. kort=False: het hele pad (voor Details)."""
    rest = pkexec_delen(verzoek)
    if not rest:
        return ""
    programma = rest[0]
    if kort and os.path.dirname(programma) in SYSTEEM_MAPPEN:
        programma = os.path.basename(programma)
    tekst = shlex.join([programma] + rest[1:])
    grens = 300 if kort else 1000
    return tekst if len(tekst) <= grens else tekst[:grens - 1] + "…"


def details(verzoek: Verzoek, app: App) -> list[tuple[str, str]]:
    """Wat er onder 'Details' staat, voor wie meekijkt of helpt. Alles gewone tekst; nooit de cookie."""
    regels = [(t("Actie", "Action"), verzoek.action_id)]
    if app.programma:
        regels.append((t("Gevraagd door", "Requested by"),
                       "{programma} (pid {pid})".format(programma=app.programma,
                                                         pid=verzoek.pid("polkit.subject-pid"))))
    opdracht = pkexec_opdracht(verzoek, kort=False)
    if opdracht:
        regels.append((t("Start als beheerder", "Runs as administrator"), opdracht))
    if verzoek.melding:
        regels.append((t("Melding van het systeem", "System message"), " ".join(verzoek.melding.split())[:500]))
    return regels


# ------------------------------------------------------------------- toetsenbord en taal ---

def caps_lock_aan() -> bool | None:
    """Staat Caps Lock aan? Het lampje van elk toetsenbord: /sys/class/leds/<n>::capslock/brightness (voor iedereen
    leesbaar, nagegaan; KWin zet het). Op Wayland vertelt Qt het niet. None: geen lampje gevonden (dan raadt het
    venster het aan de letters: een hoofdletter zonder Shift)."""
    basis = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "leds"
    gezien = False
    try:
        lampjes = sorted(basis.glob("*::capslock"))
    except OSError:
        return None
    for lampje in lampjes:
        waarde = _lees(lampje / "brightness").strip()
        if waarde.isdigit():
            gezien = True
            if int(waarde) > 0:
                return True
    return False if gezien else None


# Hoe PAM om het wachtwoord vraagt ('Password: ' bij pam_unix, nagegaan), ook in een paar andere talen. Dan is ons
# eigen veld met 'Wachtwoord' genoeg; een andere vraag (een code, een vingerafdruk) tonen we letterlijk.
WACHTWOORDVRAGEN = {"password", "wachtwoord", "passwort", "mot de passe", "contraseña", "senha", "şifre", "parola",
                    "hasło", "heslo", "lösenord", "adgangskode", "passord", "salasana", "пароль"}


def is_wachtwoordvraag(tekst: str) -> bool:
    """'Password: ' (pam_unix) of dezelfde vraag in een andere taal: dan is ons eigen veld met 'Wachtwoord' genoeg."""
    return tekst.strip().rstrip(":：").strip().lower() in WACHTWOORDVRAGEN


# Een paar talen met hun gewone 'land' (de locale die polkitd kent); voor de rest raden we <taal>_<TAAL>.
LOCALES = {"nl": "nl_NL.UTF-8", "en": "en_US.UTF-8", "da": "da_DK.UTF-8", "sv": "sv_SE.UTF-8", "nb": "nb_NO.UTF-8",
           "cs": "cs_CZ.UTF-8", "uk": "uk_UA.UTF-8", "el": "el_GR.UTF-8", "ja": "ja_JP.UTF-8", "ko": "ko_KR.UTF-8",
           "zh": "zh_CN.UTF-8", "ar": "ar_EG.UTF-8", "fa": "fa_IR.UTF-8", "he": "he_IL.UTF-8"}


def polkit_locale(taal: str | None = None, lang: str | None = None) -> str:
    """De taal die we polkitd bij het aanmelden geven: daarin schrijft hij zijn meldingen (nagegaan: nl_NL.UTF-8 geeft
    de Nederlandse zin van org.bugos.tijd). De taal van BugOS (LANGUAGE gaat voor LANG, zie bugos_base), niet zomaar
    LANG: libpolkit-agent zelf zou alleen naar LANG kijken, en dan kreeg je Engelse meldingen in een Nederlands
    venster. Past LANG bij die taal, dan LANG zelf (met het goede land)."""
    taal = TAAL if taal is None else taal
    lang = os.environ.get("LANG", "") if lang is None else lang
    if lang.split(".")[0].split("_")[0].lower() == taal:
        return lang
    return LOCALES.get(taal) or (f"{taal}_{taal.upper()}.UTF-8" if taal.isalpha() else "en_US.UTF-8")


def pam_text(text: str) -> str:
    """What PAM says, in the language of BugOS: polkit's helper runs without a language, so it always speaks English.
    fprintd ('Swipe your right index finger ...') and PAM itself have these sentences in their own translations."""
    for domain in ("fprintd", "Linux-PAM") if text else ():   # (the translation of "" is the header of the catalogue)
        translated = gettext.translation(domain, languages=[polkit_locale()], fallback=True).gettext(text)
        if translated != text:
            return translated
    return text


# ------------------------------------------------------------------- één verzoek ---

class Afhandeling:
    """Eén verzoek, van het eerste PAM-gesprek tot het ene antwoord aan polkitd.

    sessie_maker(uid, cookie): een PAM-gesprek zoals PolkitAgent.Session (connect/initiate/response/cancel).
        Nagegaan (polkit 127): 'request' komt ±50 ms na initiate() met ('Password: ', False); cancel() geeft meteen,
        nog tijdens de aanroep, 'completed' met False.
    antwoord(soort): 'ok' of 'geannuleerd', precies één keer (deze klasse bewaakt dat).
    ui: het venster (of een nep) met toon_vraag, toon_info, toon_fout, fout_wachtwoord, bezig, kan_niet en sluit.
    reader: the fingerprint reader (bugos_wachtwoord_agent.Reader), or None. A finger or the password, whichever comes
        first: PAM asks for the finger first and waits 30 seconds for it (pam_fprintd comes before pam_unix), so a
        password that comes meanwhile cuts that short (_skip_finger)."""

    # Zo vaak op rij een PAM-gesprek dat stopt zonder dat je iets typte (de helper start niet, PAM is kapot): dan
    # niet eindeloos opnieuw beginnen (dat zou een draaiende lus zijn), maar zeggen dat het nu niet lukt.
    MAX_MISLUKT = 3

    def __init__(self, verzoek: Verzoek, sessie_maker, antwoord: Callable[[str], None], ui, uid: int, reader=None):
        self.verzoek = verzoek
        self.sessie_maker = sessie_maker
        self.antwoord = antwoord
        self.ui = ui
        self.uid = uid
        self.sessie = None        # het PAM-gesprek dat nu loopt (None: geen, of we stopten het zelf)
        self.klaar = False        # True zodra polkitd zijn ene antwoord heeft
        self.gegeven = False      # gaf de gebruiker in dít gesprek al een antwoord (het wachtwoord)?
        self.pam_fout = ""        # wat PAM in dit gesprek als fout meldde (bijv. 'account verlopen')
        self.mislukt = 0          # gesprekken op rij die stopten zonder dat je iets typte
        self.reader = reader
        self.holding = False      # we hold the reader (or are asking for it)
        self.asked = False        # PAM asked its question in this conversation, and has no answer yet
        self.at_finger = False    # PAM said something before its question: it waits for a finger
        self.typed: str | None = None   # a password that came before PAM's question
        self.skipped = False      # the wait for a finger was already cut short for that password

    def begin(self) -> None:
        self._nieuwe_sessie()

    def _nieuwe_sessie(self) -> None:
        """Een nieuw PAM-gesprek met dezelfde cookie en gebruiker. polkitd laat de cookie geldig tot wij antwoorden,
        dus opnieuw proberen na een fout wachtwoord kan zo vaak je wilt (zoals bij KDE en GNOME)."""
        self.gegeven = self.asked = self.at_finger = False
        self.pam_fout = ""
        try:
            s = self.sessie_maker(self.uid, self.verzoek.cookie)
        except Exception:  # noqa: BLE001  (een kapotte polkit-bibliotheek: zeggen dat het niet lukt, niet vastlopen)
            self.sessie = None
            self._drop_typed()
            self.ui.kan_niet()
            return
        s.connect("request", self._vraag)
        s.connect("show-info", self._info)
        s.connect("show-error", self._fout)
        s.connect("completed", self._klaar)
        # Eerst onthouden, dan starten: een nep-gesprek (tests) zegt al iets tijdens initiate().
        self.sessie = s
        s.initiate()

    # --------------------------------------------------- van het PAM-gesprek ---
    # Elk signaal kijkt eerst of het van het gesprek van nú komt: een gesprek dat we zelf stopten (Annuleren, een
    # ander account gekozen) kan nog nagloeien, en dat hoort dan niet meer bij ons.

    def _vraag(self, sessie, tekst: str, echo: bool) -> None:
        if sessie is self.sessie and not self.klaar:
            typed = self.typed
            self._drop_typed()         # PAM is past the finger: the reader is free again
            self.pam_fout = ""         # and 'Failed to match fingerprint' says nothing about the password
            self.asked = True
            if typed is not None and not echo and is_wachtwoordvraag(str(tekst)):
                self._answer(typed)    # (another question, a code, never gets the password)
            else:
                self.ui.toon_vraag(str(tekst), bool(echo))

    def _info(self, sessie, tekst: str) -> None:
        if sessie is self.sessie and not self.klaar:
            self.at_finger = True
            if self.typed is None or not self._skip_finger():
                self.ui.toon_info(pam_text(str(tekst)))

    def _fout(self, sessie, tekst: str) -> None:
        if sessie is self.sessie and not self.klaar:
            self.pam_fout = pam_text(str(tekst))
            self.ui.toon_fout(self.pam_fout)

    def _klaar(self, sessie, gelukt: bool) -> None:
        if sessie is not self.sessie or self.klaar:
            return               # het einde van een gesprek dat we zelf stopten
        if gelukt:
            self._drop_typed()
            # De helper meldde het al zelf aan polkitd (AuthenticationAgentResponse2); wij ronden BeginAuthentication
            # alleen nog af. Zonder dat gelukte gesprek zou een leeg antwoord 'niet toegestaan' (127) geven.
            self.sessie = None
            self._afronden("ok")
            return
        if self.gegeven:
            # PAM zei nee op wat je typte: melding en een nieuw gesprek. polkitd telt de pogingen niet; wij ook niet.
            # (pam_faildelay laat het fout wachtwoord ±2 s duren: dat remt raden genoeg af.)
            self.mislukt = 0
            self.ui.fout_wachtwoord(self.pam_fout)
            self._nieuwe_sessie()
            return
        # Gestopt zonder dat je iets typte: geen fout wachtwoord, maar iets mis met PAM of de helper.
        self.mislukt += 1
        if self.mislukt >= self.MAX_MISLUKT:
            self.sessie = None
            self._drop_typed()
            self.ui.kan_niet()
            return
        self._nieuwe_sessie()

    # --------------------------------------------------- van het venster ---

    def geef_wachtwoord(self, wachtwoord: str) -> None:
        """Van het venster: rechtstreeks door naar de helper van polkit. While PAM still waits for a finger it cannot
        take a password: then that wait stops first, and the password goes in as soon as PAM asks (_vraag)."""
        if self.klaar or self.sessie is None:
            return
        self.ui.bezig(True)
        if self.asked:
            self._answer(wachtwoord)
            return
        self.typed, self.skipped = wachtwoord, False
        if self.at_finger:       # otherwise PAM only just started: its question, or the finger, comes in a moment
            self._skip_finger()

    def _answer(self, wachtwoord: str) -> None:
        self.gegeven, self.asked = True, False
        self.sessie.response(wachtwoord)

    def _skip_finger(self) -> bool:
        """The password is there, but PAM waits for a finger: stop this conversation and start one that does not wait.
        pam_fprintd gives up at once when the reader is in use, so we hold the reader until PAM asks for the password.
        False: not possible, or already tried for this password (then PAM's own 30 seconds have to pass)."""
        if self.reader is None or self.skipped:
            return False
        self.skipped = self.holding = True
        self._stop_sessie()
        self.reader.claim(self._reader_settled)
        return True

    def _reader_settled(self) -> None:
        """We hold the reader, or could not get it: go on either way. Nothing to do when the request ended meanwhile."""
        if not self.klaar and self.typed is not None:
            self._nieuwe_sessie()

    def _drop_typed(self) -> None:
        """Forget the password and give the reader back."""
        self.typed = None
        if self.holding:
            self.holding = False
            self.reader.release()

    def kies_account(self, uid: int) -> None:
        """Een ander account gekozen (meer beheerders): het oude gesprek stoppen, een nieuw beginnen voor die
        gebruiker. De helper weet zo voor wie het wachtwoord is."""
        if self.klaar or uid == self.uid:
            return
        self.uid = uid
        self.mislukt = 0
        self._drop_typed()
        self._stop_sessie()
        self._nieuwe_sessie()

    def annuleer(self) -> None:
        """Annuleren, Esc, het kruisje, of polkitd trok het verzoek in (CancelAuthentication): het gesprek stoppen
        en polkitd 'geannuleerd' antwoorden (pkexec: 126)."""
        self._drop_typed()
        self._stop_sessie()
        self._afronden("geannuleerd")

    # polkitd trok het verzoek zelf in (het programma dat het vroeg, stopte): voor ons hetzelfde als Annuleren.
    polkit_annuleert = annuleer

    def _stop_sessie(self) -> None:
        if self.sessie is not None:
            # Eerst loslaten, dan stoppen: cancel() geeft meteen (tijdens de aanroep) 'completed' met False, en dat
            # hoort dan niet meer bij ons (anders zag _klaar het als 'mislukt' en begon hij een nieuw gesprek).
            oud, self.sessie = self.sessie, None
            try:
                oud.cancel()
            except Exception:  # noqa: BLE001  (een gesprek dat al klaar was: niets meer te stoppen)
                pass

    def _afronden(self, soort: str) -> None:
        if self.klaar:
            return
        self.klaar = True
        try:
            self.antwoord(soort)
        finally:
            self.ui.sluit()      # ook als het antwoord mislukte: het venster mag nooit blijven hangen


class Wachtrij:
    """Eén venster tegelijk. polkitd stuurt verzoeken ook tegelijk (nagegaan: twee open BeginAuthentication's);
    KDE weigert dan het tweede ('Another client is already authenticating'), BugOS laat het wachten tot het eerste
    klaar is."""

    def __init__(self, start: Callable[[object], None]):
        self.start = start
        self.bezig = None
        self.wachtend: list = []

    def voeg_toe(self, item) -> bool:
        """False: de rij is vol (de aanroeper antwoordt dan meteen 'geannuleerd')."""
        if self.bezig is None:
            self.bezig = item
            self.start(item)
            return True
        if len(self.wachtend) >= MAX_WACHTEND:
            return False
        self.wachtend.append(item)
        return True

    def klaar(self, item) -> None:
        """Het open verzoek is beantwoord: het volgende (als dat er is) krijgt zijn venster."""
        if item is not self.bezig:
            return
        self.bezig = self.wachtend.pop(0) if self.wachtend else None
        if self.bezig is not None:
            self.start(self.bezig)

    def haal_weg(self, past: Callable[[object], bool]):
        """Een wachtend verzoek dat polkitd intrekt: uit de rij. Geeft het item, of None."""
        for item in list(self.wachtend):
            if past(item):
                self.wachtend.remove(item)
                return item
        return None

    def alles_weg(self) -> list:
        """Alle wachtende verzoeken uit de rij (polkitd weg, of de agent stopt). Het open verzoek blijft."""
        weg, self.wachtend = self.wachtend, []
        return weg


# ------------------------------------------------------------------- voorbeeld (foto's, opmaaktest) ---

def voorbeeld(staat: str = "begin") -> dict:
    """Wat het venster toont in de voorbeeldstand (bugos-wachtwoord --voorbeeld <staat>), zonder polkit en zonder
    echte accounts. staat: begin, fout, details, kiezen (geen beheerder: kies er één), pkexec (een programma als
    beheerder), caps (Caps Lock aan), controleren (Even controleren)."""
    if staat == "kiezen":
        mensen = [Account(1001, "anne", "Anne de Vries", "", False), Account(1002, "bram", "Bram de Vries", "", False),
                  Account(0, "root", t("Beheerder (root)", "Administrator (root)"), "", False)]
    else:
        mensen = [Account(1000, "bugie", "Bugie de Vries", "", True)]
    # Geen echte procesnummers: details() zou dan /proc lezen, en in de voorbeeldstand hoort niets van deze computer.
    if staat == "pkexec":
        verzoek = Verzoek(PKEXEC_ACTIE, "", "", {}, "voorbeeld", [m.uid for m in mensen])
        app = App(t("Probleemoplossing", "Troubleshoot"), "bugos-help",
                  "/usr/bin/python3 /usr/bin/bugos-help")
        opdracht = "systemctl restart cups"
    else:
        verzoek = Verzoek("org.bugos.android", t("Typ je wachtwoord om Android-apps klaar te zetten of te verwijderen",
                                                 "Enter your password to set up or remove Android apps"),
                          "", {}, "voorbeeld", [m.uid for m in mensen])
        app = App(t("Android-apps", "Android apps"), "bugos-android", "/usr/bin/python3 /usr/bin/bugos-android")
        opdracht = ""
    regels = [(t("Actie", "Action"), verzoek.action_id),
              (t("Gevraagd door", "Requested by"), "{programma} (pid 4242)".format(programma=app.programma))]
    if opdracht:
        regels.append((t("Start als beheerder", "Runs as administrator"), "/usr/bin/" + opdracht))
    if verzoek.melding:
        regels.append((t("Melding van het systeem", "System message"), verzoek.melding))
    return {"kop": reden(verzoek), "sub": uitleg(app.naam, any(m.ik for m in mensen), app.bekend), "accounts": mensen,
            "gekozen": mensen[0].uid, "systeem_zin": systeem_zin(verzoek), "opdracht": opdracht, "details": regels}
