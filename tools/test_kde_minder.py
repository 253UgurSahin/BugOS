#!/usr/bin/env python3
"""KDE-minder (2026-11-30): wat BugOS van KDE verbergt, stilzet of weghaalt, staat er en klopt.

De eigenaar wil zo min mogelijk KDE zien en horen (docs/STANDALONE.md, 'Wat nog KDE is'). Deze test kijkt zonder KDE
(zoals de job 'controle' op GitHub, Ubuntu) naar:
  1. de bestanden in system_files/etc/xdg: kded5rc (modules uit), klaunchrc (geen springend pictogram), de
     .notifyrc-bestanden (geluiden en meldingen stil), en wat er bewust NIET stil mag (batterij, bel, fouten);
  2. de kiosk-regels in style.sh: het echte stuk script draait met een nagemaakte kwriteconfig6;
  3. de lijst KDE_EXTRA in build.sh: het echte stuk script draait met een nagemaakte rpm (wat er is gaat weg, zonder
     --nodeps), en geen pakket dat BugOS nodig heeft staat erin;
  4. dat niets in BugOS (programma's, schil, bouwscripts) nog iets gebruikt van een pakket dat weggaat;
  5. de klassieke sessie heet 'BugOS klassiek' en 'BugOS' staat op het inlogscherm voorop;
  6. de documentatie zegt het nieuwe doel, en build.yml en test_image.sh draaien de controles.
In het gebouwde beeld kijkt tools/test_image.sh (blok 'kde-minder') of het daar ook echt zo werkt: pakketten weg,
modules uit met de mappen van een echte sessie, en krunner die meteen stopt.

Gebruik:  python3 tools/test_kde_minder.py
"""

from __future__ import annotations

import configparser
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
XDG = ROOT / "system_files" / "etc" / "xdg"
BUILD = ROOT / "build_files" / "build.sh"
STYLE = ROOT / "build_files" / "style.sh"
TMP = Path(tempfile.mkdtemp(prefix="bugos-kde-minder-test-"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    """Eén controle: OK of FOUT op een eigen regel (net als de andere tests), en tel de fouten."""
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def lees_kconfig(pad: Path) -> configparser.ConfigParser | None:
    """Een KDE-configbestand lezen zoals KConfig het doet, voor zover deze test het nodig heeft.

    - Hoofdletters in sleutels blijven (optionxform = str): KDE kijkt naar 'Action', niet naar 'action'.
    - strict: een groep of sleutel twee keer is hier een fout (KConfig neemt stilletjes de laatste; dat verbergt
      een vergissing).
    - Een lege waarde ('Action=') blijft een lege tekst: dat is in KDE echt iets anders dan 'niet ingevuld'.
    - Regels met '#' zijn uitleg (KConfig slaat ze ook over).
    Geeft None als het bestand ontbreekt of niet te lezen is (de test meldt dat dan zelf)."""
    if not pad.is_file():
        return None
    cp = configparser.ConfigParser(interpolation=None, strict=True, comment_prefixes=("#",),
                                   inline_comment_prefixes=None, delimiters=("=",))
    cp.optionxform = str  # type: ignore[assignment]
    try:
        cp.read_string(pad.read_text(encoding="utf-8"))
    except (configparser.Error, UnicodeDecodeError) as e:
        print(f"      | {pad.name}: {e}")
        return None
    return cp


def waarde(cp: configparser.ConfigParser | None, groep: str, sleutel: str) -> str | None:
    """De waarde van groep/sleutel, of None als die er niet staat (een lege waarde blijft '')."""
    if cp is None or not cp.has_section(groep):
        return None
    return cp[groep].get(sleutel)


def tussen(tekst: str, begin: str, eind: str) -> str:
    """De hele regels tussen twee merkregels, zonder de merkregels zelf; leeg als een van beide ontbreekt.

    Een merkregel is een regel die met 'begin' of 'eind' begint (na eventuele spaties); er mag uitleg achter staan,
    zoals '# >>> kde-minder: kiosk-regels (getest door ...)'. Hele regels, zodat dat staartje niet als opdracht in
    bash belandt."""
    regels = tekst.splitlines()
    start = next((i for i, r in enumerate(regels) if r.lstrip().startswith(begin)), None)
    if start is None:
        return ""
    stop = next((i for i in range(start + 1, len(regels)) if regels[i].lstrip().startswith(eind)), None)
    return "\n".join(regels[start + 1:stop]) + "\n" if stop is not None else ""


def zonder(tekst: str, begin: str, eind: str) -> str:
    """De tekst zonder het blok tussen twee merkregels (de merkregels zelf ook weg). Werkt op regels, dus ook met
    Windows-regeleinden in een lokale kopie."""
    regels = tekst.splitlines()
    start = next((i for i, r in enumerate(regels) if r.lstrip().startswith(begin)), None)
    stop = next((i for i in range((start or 0) + 1, len(regels)) if regels[i].lstrip().startswith(eind)), None) \
        if start is not None else None
    if start is None or stop is None:
        return tekst
    return "\n".join(regels[:start] + regels[stop + 1:])


# ==================================================================================================================
# 1. De bestanden in /etc/xdg
# ==================================================================================================================

# Elk nieuw bestand begint met uitleg (huisregel) en heeft geen tabs (huisregel: spaties).
NIEUW = ["kded5rc", "klaunchrc", "plasma_workspace.notifyrc", "donationmessage.notifyrc",
         "polkit-kde-authentication-agent-1.notifyrc", "networkmanagement.notifyrc"]
for naam in NIEUW:
    pad = XDG / naam
    tekst = pad.read_text(encoding="utf-8") if pad.is_file() else ""
    klopt(tekst.startswith("# BugOS:") and "\t" not in tekst and lees_kconfig(pad) is not None,
          f"/etc/xdg/{naam}: staat er, begint met uitleg, geen tabs, en KDE kan het lezen")

# 1a. kded5rc. kded6 leest echt kded5rc (de tekst staat in /usr/bin/kded6 en kcm_kded.so, nagekeken in de VM);
#     een kded6rc leest niemand, dus die mag er niet staan (dat lijkt een 'verbetering', maar zet niets uit).
KDED_UIT = ["donationmessage", "devicenotifications", "browserintegrationreminder", "kwrited", "inotify"]
kded = lees_kconfig(XDG / "kded5rc")
klopt(all(waarde(kded, f"Module-{m}", "autoload") == "false" for m in KDED_UIT),
      "kded5rc: Doneren, USB/beeldscherm-meldingen, Browser Integration, wall-berichten en inotify starten niet "
      "(autoload=false)")
klopt(kded is not None and sorted(kded.sections()) == sorted(f"Module-{m}" for m in KDED_UIT)
      and all(list(kded[s].keys()) == ["autoload"] for s in kded.sections()),
      "kded5rc: alleen die vijf modules, en alleen 'autoload'")
klopt(not (XDG / "kded6rc").exists(), "kded5rc: geen kded6rc ernaast (kded6 leest kded5rc; kded6rc doet niets)")
# Nuttige waarschuwingen blijven tot BugOS ze zelf in eigen woorden geeft (roadmap): weinig ruimte, geheugen op,
# een schijf die stukgaat, Thunderbolt, printers. Die mogen hier dus (nog) niet uit staan.
NUTTIG = ["freespacenotifier", "oom_notifier", "smart", "kded_bolt", "printmanager"]
klopt(kded is not None and not [m for m in NUTTIG if kded.has_section(f"Module-{m}")],
      "kded5rc: nuttige KDE-waarschuwingen (weinig ruimte, geheugen op, schijf stuk, Thunderbolt, printer) blijven aan")

# 1b. klaunchrc: KWin's opstartfeedback helemaal uit. Alleen Bouncing=false geeft nog een stilstaand KDE-pictogram
#     aan de aanwijzer (broncode KWin startupfeedback.cpp), dus BusyCursor=false is nodig.
launch = lees_kconfig(XDG / "klaunchrc")
klopt(waarde(launch, "FeedbackStyle", "BusyCursor") == "false",
      "klaunchrc: geen opstartfeedback van KWin naast de aanwijzer ([FeedbackStyle] BusyCursor=false)")
klopt(waarde(launch, "BusyCursorSettings", "Bouncing") == "false"
      and waarde(launch, "BusyCursorSettings", "Blinking") == "false",
      "klaunchrc: zet iemand het weer aan, dan stilstaand in plaats van springend (Bouncing=false, Blinking=false)")
klopt(waarde(launch, "FeedbackStyle", "TaskbarButton") is None,
      "klaunchrc: het 'bezig'-knopje van de klassieke taakbalk blijft zoals KDE het heeft")

# 1c. Geluiden en meldingen van plasma_workspace. Leeg ('Action=') bij aan- en afmelden, 'None' bij insteken.
pw = lees_kconfig(XDG / "plasma_workspace.notifyrc")
klopt(waarde(pw, "Event/startkde", "Action") == "" and waarde(pw, "Event/exitkde", "Action") == "",
      "plasma_workspace.notifyrc: geen aanmeld- en afmeldgeluid (lege Action wint van Fedora's Action=Sound)")
klopt(waarde(pw, "Event/deviceAdded", "Action") == "None" and waarde(pw, "Event/deviceRemoved", "Action") == "None",
      "plasma_workspace.notifyrc: geen melding en plopgeluid bij insteken en uittrekken (Action=None)")
klopt(pw is not None and sorted(pw.sections()) == sorted(["Event/startkde", "Event/exitkde", "Event/deviceAdded",
                                                          "Event/deviceRemoved"]),
      "plasma_workspace.notifyrc: de systeembel, foutgeluiden en 'prullenbak geleegd' blijven (alleen die vier stil)")

# 1d. De tweede grendel voor 'Doneer aan KDE', en het geluid van KDE's wachtwoordvenster.
dm = lees_kconfig(XDG / "donationmessage.notifyrc")
klopt(waarde(dm, "Event/ShowDonationMessage", "Action") == "None",
      "donationmessage.notifyrc: ook als de module ooit weer aan gaat, geen 'Doneer aan KDE' (Action=None)")
pk = lees_kconfig(XDG / "polkit-kde-authentication-agent-1.notifyrc")
klopt(waarde(pk, "Event/authenticate", "Action") == "None",
      "polkit-kde-authentication-agent-1.notifyrc: geen KDE-geluid als het wachtwoordvenster opent")

# 1e. Netwerk: de twee van B-25 en nu ook 'Niet meer verbonden' en 'Beperkte verbinding'. Captive portal (met de
#     knop Inloggen) en echte fouten blijven aan.
nm = lees_kconfig(XDG / "networkmanagement.notifyrc")
NM_STIL = ["Event/ConnectionActivated", "Event/ConnectionDeactivated", "Event/NoLongerConnected",
           "Event/LimitedConnectivity"]
klopt(all(waarde(nm, g, "Action") == "None" for g in NM_STIL),
      "networkmanagement.notifyrc: 'Niet meer verbonden' en 'Beperkte verbinding' stil, naast de twee van B-25")
klopt(nm is not None and sorted(nm.sections()) == sorted(NM_STIL),
      "networkmanagement.notifyrc: 'Captive portal' en de Failed...-meldingen blijven aan")

# 1f. Wat bewust hoorbaar blijft: batterij bijna leeg (powerdevil) en de systeembel (kaccessrc [Bell]).
klopt(not (XDG / "powerdevil.notifyrc").exists(), "batterij bijna leeg blijft hoorbaar (geen powerdevil.notifyrc)")
bel = lees_kconfig(XDG / "kaccessrc")
klopt(waarde(bel, "Bell", "SystemBell") in (None, "true"), "de systeembel blijft (geen SystemBell=false)")


# ==================================================================================================================
# 2. De kiosk-regels in style.sh: het echte stuk script, met een nagemaakte kwriteconfig6
# ==================================================================================================================

def draai_bash(script: str, nep: dict[str, str]) -> tuple[subprocess.CompletedProcess, list[str]]:
    """Draai een stuk bash met nagemaakte programma's voorop in PATH (net als de andere tests in tools/).

    Elk nagemaakt programma krijgt $LOG mee: een bestand waarin het opschrijft hoe het werd aangeroepen. Geeft het
    resultaat van bash en de regels uit $LOG terug. Elke aanroep krijgt een eigen map, zodat niets doorloopt.
    'set -euo pipefail' net als in build.sh (daar -ouex): een fout in het stuk script laat de test dus ook falen."""
    nepmap = Path(tempfile.mkdtemp(prefix="nep-", dir=TMP))
    for naam, inhoud in nep.items():
        p = nepmap / naam
        p.write_text("#!/usr/bin/bash\n" + inhoud, encoding="utf-8")
        p.chmod(0o755)
    log = nepmap / "log"
    omgeving = dict(os.environ, PATH=f"{nepmap}:{os.environ.get('PATH', '/usr/bin:/bin')}", LOG=str(log))
    r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + script], capture_output=True, text=True,
                       env=omgeving, timeout=60)
    return r, (log.read_text(encoding="utf-8").splitlines() if log.exists() else [])


stijl = STYLE.read_text(encoding="utf-8")
kiosk = tussen(stijl, "# >>> kde-minder: kiosk-regels", "# <<< kde-minder: kiosk-regels")
klopt(bool(kiosk.strip()), "style.sh: het blok 'kde-minder: kiosk-regels' staat er")
# De nagemaakte kwriteconfig6 schrijft elke aanroep als één regel: bestand, groep, sleutel en waarde, met tabs ertussen.
r, regels = draai_bash(kiosk, {"kwriteconfig6": r'''
f="" g="" k="" w=""
while [ $# -gt 0 ]; do
    case "$1" in
        --file) f="$2"; shift 2 ;;
        --group) g="$2"; shift 2 ;;
        --key) k="$2"; shift 2 ;;
        *) w="$1"; shift ;;
    esac
done
printf '%s\t%s\t%s\t%s\n' "$f" "$g" "$k" "$w" >>"$LOG"
'''})
# {(groep, sleutel): waarde} voor wat er in /etc/xdg/kdeglobals gezet werd (de laatste aanroep wint, net als KDE).
gezet = {tuple(x.split("\t")[1:3]): x.split("\t")[3] for x in regels
         if x.split("\t")[0] == "/etc/xdg/kdeglobals"}
KIOSK = ["help_about_kde", "help_report_bug", "help_donate", "switch_application_language", "run_command",
         "help_contents", "help_whats_this", "help_about_app", "options_configure_keybinding",
         "options_configure_toolbars", "options_configure_notifications"]
mist = [a for a in KIOSK if gezet.get(("KDE Action Restrictions", f"action/{a}")) != "false"]
klopt(r.returncode == 0 and not mist,
      "style.sh: Handboek (F1), 'Wat is dit?', 'Over <programma>' en Sneltoetsen/Werkbalken/Meldingen instellen uit "
      "in KDE-programma's (action/...=false)" + (f"; mist: {mist}" if mist else "") + (f"; {r.stderr[-300:]}" if r.returncode else ""))
klopt(gezet.get(("KDE Action Restrictions", "run_command")) == "false",
      "style.sh: KRunner stopt meteen (de sleutel run_command zonder 'action/', die krunner zelf leest)")
klopt(not [x for x in regels if not x.startswith("/etc/xdg/kdeglobals\tKDE Action Restrictions\t")],
      "style.sh: het kiosk-blok schrijft alleen in [KDE Action Restrictions] van /etc/xdg/kdeglobals")
# Nooit de kiosk-regels in een eigen system_files/etc/xdg/kdeglobals: style.sh schrijft daarna nog in dat bestand,
# en tools/test_image.sh (1b) eist dat elk bestand uit system_files ongeschonden in het beeld staat.
klopt(not (XDG / "kdeglobals").exists(), "kiosk-regels via style.sh, niet via een eigen /etc/xdg/kdeglobals")


# ==================================================================================================================
# 3. De lijst KDE_EXTRA in build.sh: het echte stuk script, met een nagemaakte rpm
# ==================================================================================================================

bouw = BUILD.read_text(encoding="utf-8")
blok = tussen(bouw, "# >>> kde-minder: KDE-extra's eruit", "# <<< kde-minder")
klopt(bool(blok.strip()), "build.sh: het blok 'kde-minder: KDE-extra's eruit' staat er")
WEG = ["kde-connect", "kde-connect-libs", "kdeconnectd", "kate", "kate-plugins", "kate-krunner-plugin",
       "kcharselect", "colord-kde", "khelpcenter", "kfind", "kdebugsettings", "kjournald", "kjournald-libs",
       "kinfocenter", "kwalletmanager5", "krdp", "krdp-libs", "krfb", "krfb-libs", "plasma-vault", "audiocd-kio",
       "audiocd-kio-doc", "kaccounts-providers", "kio-gdrive", "signon-ui", "kdenetwork-filesharing",
       "plasma-workspace-wallpapers", "plasma-browser-integration", "fedora-chromium-config-kde",
       "kde-inotify-survey"]
# De lijst zoals bash hem leest (met de uitlegregels ertussen), niet zoals een regex hem zou raden.
_definitie = re.search(r"(?ms)^KDE_EXTRA=\(.*?^\)$", blok)
extra: list[str] = []
if _definitie:
    _r, _ = draai_bash(_definitie.group(0) + '\nprintf "%s\\n" "${KDE_EXTRA[@]}"', {})
    extra = _r.stdout.split() if _r.returncode == 0 else []
klopt(sorted(extra) == sorted(WEG),
      f"build.sh: KDE_EXTRA noemt precies de {len(WEG)} pakketten van KDE-minder"
      + (f"; te veel: {sorted(set(extra) - set(WEG))}, mist: {sorted(set(WEG) - set(extra))}" if sorted(extra) != sorted(WEG) else ""))
# Wat BugOS nodig heeft, mag er nooit in staan. Met de reden, zodat niemand het 'opruimt'.
BLIJFT = {
    "kamera": "een fotocamera openen in Bestanden (camera:/ en kio-fuse, U225)",
    "flatpak-kcm": "de enige plek om toestemmingen van apps terug te draaien",
    "kate-libs": "KWrite (de Teksteditor) heeft het nodig",
    "kwrite": "de Teksteditor",
    "kaccounts-integration-qt6": "plasma-desktop en kf6-purpose hebben het nodig",
    "kio-extras": "telefoons (MTP, iPhone) in Bestanden",
    "plasma-breeze-common": "KDE's standaardachtergrond 'Next' en Breeze",
    "konsole": "de Terminal (Win+X)",
    "spectacle": "de motor van het Knipprogramma",
    "samba": "wat al gedeeld is, blijft gedeeld",
    "plasma-drkonqi": "its crash socket brings a crash to BugOS's 'X stopped working' window (bugos-crash-launcher)",
}
klopt(not set(BLIJFT) & set(extra), "build.sh: geen pakket dat BugOS nodig heeft in KDE_EXTRA ("
      + ", ".join(f"{p}: {w}" for p, w in BLIJFT.items() if p in extra) + ")")
pakketten_txt = {r.strip() for r in (ROOT / "build_files" / "packages.txt").read_text(encoding="utf-8").splitlines()
                 if r.strip() and not r.lstrip().startswith("#")}
klopt(not pakketten_txt & set(WEG), "packages.txt: installeert niets wat KDE-minder weer weghaalt")
# Volgorde: na het installeren uit packages.txt (anders kan dat een pakket terugbrengen), vóór D-09 (die test
# 'kate --version' als Kate er is, en een kapotte Kate die toch weggaat mag de bouw niet stoppen) en vóór style.sh.
klopt(0 <= bouw.find("dnf5 install -y --skip-unavailable") < bouw.find("# >>> kde-minder: KDE-extra's eruit")
      < bouw.find("editor_start() {") < bouw.find(". /ctx/style.sh"),
      "build.sh: KDE-extra's gaan eruit na packages.txt, vóór de editortest D-09 en vóór style.sh")

# Het blok echt draaien: de basis heeft bijna alles (niet kjournald-libs en audiocd-kio-doc, om het filteren te
# testen). rpm -q zegt 'package X is not installed' voor wat er niet is (zoals de echte rpm) en rpm -e schrijft op.
NEP_RPM = r'''
if [ "$1" = -q ]; then
    shift; shift; shift   # -q --qf '%{NAME}\n'
    code=0
    for p in "$@"; do
        if grep -qx "$p" "$LOG.basis"; then echo "$p"; else echo "package $p is not installed"; code=1; fi
    done
    exit $code
fi
if [ "$1" = -e ]; then shift; printf '%s\n' "$*" >>"$LOG"; exit 0; fi
exit 9
'''
for scenario, basis in (("bijna alles", [p for p in WEG if p not in ("kjournald-libs", "audiocd-kio-doc")]),
                        ("niets", [])):
    # $LOG.basis: welke pakketten de nagemaakte basis heeft. 'iets-anders' zodat het bestand nooit leeg is.
    r, aanroepen = draai_bash('printf "%s\\n" ' + " ".join(basis or ["iets-anders"]) + ' >"$LOG.basis"\n' + blok,
                              {"rpm": NEP_RPM})
    if basis:
        klopt(r.returncode == 0 and len(aanroepen) == 1 and sorted(aanroepen[0].split()) == sorted(basis),
              f"build.sh ({scenario} in de basis): één rpm -e met precies wat er is" + (f"; {r.stderr[-300:]}" if r.returncode else ""))
        klopt(all("--nodeps" not in a for a in aanroepen),
              "build.sh: rpm -e zonder --nodeps (heeft iets het nodig, dan stopt de bouw luid)")
    else:
        klopt(r.returncode == 0 and not aanroepen, f"build.sh ({scenario} in de basis): geen rpm -e, en de bouw gaat door")


# ==================================================================================================================
# 4. Niets in BugOS gebruikt nog iets van een pakket dat weggaat
# ==================================================================================================================
# Per pakket(groep) de namen waaraan je een gebruik herkent: programma's, .desktop-namen, KIO-protocollen, plug-ins.
# Uitleg-regels (#, //) tellen niet. Wat er dan nog naar wijst, moet in TOEGESTAAN staan, met de reden waarom het
# zonder dat pakket gewoon werkt. Een nieuwe verwijzing (bijv. een knop die kate start) laat deze test falen: houd het
# pakket dan, of maak de verwijzing veilig en zet hem hier met de reden.
TEKENS = {
    "kde-connect": r"kdeconnect|kde-connect",
    "kate": r"\bkate\b(?!-libs)|org\.kde\.kate\b",
    "kcharselect": r"kcharselect",
    "colord-kde": r"colord-kde|colordkde|kcm_colord",
    "khelpcenter": r"khelpcenter",
    "kfind": r"\bkfind\b|org\.kde\.kfind",
    "kdebugsettings": r"kdebugsettings",
    "kjournald": r"kjournald",
    "kinfocenter": r"kinfocenter",
    "kwalletmanager5": r"kwalletmanager",
    "krdp": r"\bkrdp",
    "krfb": r"\bkrfb",
    "plasma-vault": r"plasma-vault|plasmavault|org\.kde\.plasma\.vault",
    "audiocd-kio": r"audiocd",
    "kaccounts": r"kaccounts-providers|kio-gdrive|signon-ui|kcm_kaccounts",
    "kdenetwork-filesharing": r"kdenetwork-filesharing|sambausershare",
    "plasma-workspace-wallpapers": r"plasma-workspace-wallpapers",
    "plasma-browser-integration": r"plasma-browser-integration|browserintegration|chromium-config-kde",
    "kde-inotify-survey": r"inotify-survey|kded\.inotify",
}
STYLE_REDEN = "style.sh verbergt, hernoemt, zet een pictogram of zet een plug-in uit; elke stap slaat een ontbrekend bestand over"
TOEGESTAAN = {
    # Settings > Firewall: friendly names for processes that may listen for connections (KDE Connect can come from
    # Flathub) and firewalld's own 'kdeconnect' service in the sample data; a name in a table is not a dependency.
    "system_files/usr/lib/bugos/python/bugos_firewall.py": {"kde-connect": "only sample data and a firewalld service name"},
    "system_files/usr/lib/bugos/python/bugos_settings_firewall.py": {
        p: "only a process name in the table of known listeners" for p in ("kde-connect", "krfb")},
    # Winkel, pagina Windows-programma's: 'Notepad++ / Kladblok -> Kate' wijst naar Kate van Flathub (org.kde.kate,
    # te installeren in de Winkel), niet naar het systeempakket dat hier weggaat.
    "system_files/usr/share/bugos/windows-apps.json": {"kate": "Flathub-app org.kde.kate via de Winkel, niet het pakket"},
    # De schil zet namen van KDE-diensten in meldingen om naar BugOS-namen; een naam in die tabel is geen gebruik.
    "shell/src/meldingregels.cpp": {p: "alleen een naam in de vertaaltabel van meldingen (KDE -> BugOS)"
                                    for p in ("kde-inotify-survey", "kwalletmanager5", "plasma-drkonqi")},
    "build_files/build.sh": {"kate": "D-09 test 'kate --version' alleen als kate er is (command -v ... || continue)"},
    # 'X stopped working': Kate is only the example in the preview and in comments, not a dependency.
    "system_files/usr/bin/bugos-app-stopped": {"kate": "only the example app of the preview (--preview)"},
    "system_files/usr/lib/bugos/python/bugos_crash.py": {"kate": "only example values in comments"},
    # Special characters: 'kcharselect' is a search word in the start menu, so people who knew KCharSelect find it.
    "system_files/usr/share/applications/bugos-tekens.desktop": {"kcharselect": "only a search word (Keywords=)"},
    # Settings > Advanced: names of KDE settings modules sorted into groups; a module that is not there is skipped.
    "system_files/usr/lib/bugos/python/bugos_kde_modules.py": {p: "only a module name in the group table"
                                                               for p in ("audiocd-kio", "kaccounts", "kde-connect")},
    "build_files/style.sh": {p: STYLE_REDEN for p in ("kde-connect", "kate", "kcharselect", "khelpcenter", "kfind",
                                                      "kdebugsettings", "kjournald", "kinfocenter", "kwalletmanager5",
                                                      "krfb", "plasma-drkonqi", "plasma-vault")},
    "system_files/etc/xdg/kded5rc": {"plasma-browser-integration": "zet de module van dat pakket uit, mocht het terugkomen"},
    "system_files/usr/bin/bugos-panel": {"kde-connect": "lijst van systeemvak-onderdelen om te verbergen",
                                         "plasma-vault": "lijst van systeemvak-onderdelen om te verbergen"},
    "system_files/usr/share/plasma/look-and-feel/org.bugos.desktop/contents/layouts/org.kde.plasma.desktop-layout.js": {
        "kde-connect": "lijst van systeemvak-onderdelen om te verbergen",
        "plasma-vault": "lijst van systeemvak-onderdelen om te verbergen"},
    "system_files/usr/bin/bugos-start-data": {"kate": "alleen een BugOS-naam, ook voor de Flatpak uit de Winkel",
                                              "kcharselect": "alleen een BugOS-naam, ook voor de Flatpak uit de Winkel"},
    "system_files/usr/bin/bugos-store": {"kate": "alleen als voorbeeld in uitleg (docstring)"},
    "system_files/usr/lib/bugos/python/bugos_config_meldingen.py": {"kate": "alleen voorbeeldgegevens (VOORBEELD)"},
    "system_files/usr/lib/bugos/python/bugos_desktop.py": {"kde-connect": "alleen een naam voor de rij in Opstarten"},
    "system_files/usr/lib/bugos/python/bugos_tasks.py": {"kde-connect": "alleen een lijst van hulpjes om te verbergen"},
    "system_files/usr/share/bugos/overstap-apps.json": {"kate": "wijst naar Kate in de Winkel (Flathub), niet het pakket"},
}


def zonder_uitleg(tekst: str) -> str:
    """De tekst zonder uitlegregels: regels die (na spaties) met '#' of '//' beginnen. Een #! bovenaan telt niet mee
    (dat is ook geen gebruik). Zo tellen alleen echte code en gegevens."""
    return "\n".join("" if re.match(r"\s*(#|//)", r) else r for r in tekst.splitlines())


bestanden = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True,
                           text=True).stdout.splitlines()
if not bestanden:   # geen git (bijv. een uitgepakte kopie): dan gewoon alles onder deze mappen
    bestanden = [str(p.relative_to(ROOT)) for d in ("system_files", "build_files", "shell", "iso_live")
                 for p in (ROOT / d).rglob("*") if p.is_file()]
gevonden: dict[str, set[str]] = {}
for rel in bestanden:
    if not rel.startswith(("system_files/", "build_files/", "shell/", "iso_live/")):
        continue   # tools/ en docs/ zijn geen BugOS zelf
    if "/translations/" in rel or rel.startswith("system_files/usr/share/icons/") or \
            rel.endswith((".svg", ".png", ".jpg", ".ico", ".ttf", ".otf", ".woff2", ".wav", ".oga")):
        continue   # vertalingen (gemaakt), pictogrammen en andere niet-code
    try:
        tekst = (ROOT / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        continue
    if rel == "build_files/build.sh":
        # De lijst zelf noemt natuurlijk alles wat weggaat: die telt niet als gebruik.
        tekst = zonder(tekst, "# >>> kde-minder: KDE-extra's eruit", "# <<< kde-minder")
    tekst = zonder_uitleg(tekst)
    for pakket, teken in TEKENS.items():
        if re.search(teken, tekst, re.I) and pakket not in TOEGESTAAN.get(rel, {}):
            gevonden.setdefault(pakket, set()).add(rel)
klopt(not gevonden, "niets in BugOS gebruikt nog een pakket dat KDE-minder weghaalt"
      + ("".join(f"; {p}: {sorted(f)}" for p, f in sorted(gevonden.items())) if gevonden else ""))
# kde-mimeapps.list in het bijzonder: geen enkel bestandstype opent in een programma dat weggaat.
mime = zonder_uitleg((XDG / "kde-mimeapps.list").read_text(encoding="utf-8"))
klopt(not re.search(r"=.*(org\.kde\.kate|kcharselect|khelpcenter|kdeconnect|colordkde|kinfocenter|kfind)", mime),
      "kde-mimeapps.list: geen bestandstype of link opent in een KDE-programma dat weggaat")


# ==================================================================================================================
# 5. De klassieke sessie en het inlogscherm
# ==================================================================================================================

sessie = lees_kconfig(ROOT / "system_files/usr/share/wayland-sessions/z-bugos-klassiek.desktop")
klopt(waarde(sessie, "Desktop Entry", "Name") == "BugOS classic"
      and waarde(sessie, "Desktop Entry", "Name[nl]") == "BugOS klassiek",
      "inlogscherm: de klassieke sessie heet 'BugOS klassiek' / 'BugOS classic', zonder '(Plasma)'")
klopt(waarde(sessie, "Desktop Entry", "Exec") == "/usr/bin/bugos-sessie klassiek"
      and "STANDALONE" not in (waarde(sessie, "Desktop Entry", "Comment") or "")
      and "STANDALONE" not in (waarde(sessie, "Desktop Entry", "Comment[nl]") or ""),
      "inlogscherm: de klassieke sessie start nog steeds 'bugos-sessie klassiek', en de uitleg is gewone taal")
# Plasma Login (broncode plasma-login-manager Plasma/6.8, sessionmodel.cpp): bestanden die met 'plasma' beginnen
# eerst, dan op naam; GreeterState.qml kiest de eerste als je nog nooit een sessie koos. Hier nagedaan met de namen
# zoals ze in BugOS zijn: plasma.desktop heet 'BugOS' (style.sh).
klopt("s/^Name=.*/Name=BugOS/" in stijl, "inlogscherm: style.sh noemt de gewone sessie (plasma.desktop) 'BugOS'")
volgorde = sorted([("z-bugos-klassiek.desktop", "BugOS klassiek"), ("plasma.desktop", "BugOS")],
                  key=lambda s: (not s[0].startswith("plasma"), s[1].casefold()))
klopt(volgorde[0][0] == "plasma.desktop" and not "z-bugos-klassiek.desktop".startswith("plasma"),
      "inlogscherm: Plasma Login zet 'BugOS' voorop en kiest die voor een nieuwe gebruiker")
# SDDM sorts session files by name only and picks index 0 the first time; the 'z-' prefix keeps the classic session
# after plasma.desktop there.
sessies = sorted(p.name for p in (ROOT / "system_files/usr/share/wayland-sessions").glob("*.desktop"))
klopt(sorted(sessies + ["plasma.desktop"])[0] == "plasma.desktop",
      "sign-in: SDDM lists the BugOS session (plasma.desktop) before every BugOS session file")


# ==================================================================================================================
# 6. Documentatie, build.yml en test_image.sh
# ==================================================================================================================

standalone = (ROOT / "docs/STANDALONE.md").read_text(encoding="utf-8")
brand = (ROOT / "docs/BRAND.md").read_text(encoding="utf-8")
klopt("## Wat nog KDE is" in standalone and "niets van KDE is nog te zien" not in standalone,
      "docs/STANDALONE.md: het doel is 'zo min mogelijk KDE', met een lijst van wat er nog is en waarom")
klopt(not [p for p in (ROOT / "docs").rglob("*.md") if "klassiek (Plasma)" in p.read_text(encoding="utf-8")],
      "docs: de klassieke sessie heet overal 'BugOS klassiek'")
klopt("do not need to say BugOS" not in brand and "As little KDE as possible" in brand,
      "docs/BRAND.md: Breeze en Ocean zijn niet meer 'bewust zo', maar wachten op een eigen aanwijzer en geluid")
werk = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
klopt(0 <= werk.find("tools/test_edges.py") < werk.find("tools/test_kde_minder.py"),
      "build.yml: draait deze test, direct na de randgevallen (test_edges)")
beeldtest = (ROOT / "tools/test_image.sh").read_text(encoding="utf-8")
klopt("# >>> kde-minder" in beeldtest and "# <<< kde-minder" in beeldtest and "krunner" in beeldtest,
      "test_image.sh: het blok kde-minder kijkt in het gebouwde beeld (pakketten, modules, krunner)")

shutil.rmtree(TMP, ignore_errors=True)
print(f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
