"""BugOS Instellingen: toetsenbord (herhalen, NumLock), opstart-apps (~/.config/autostart) en privacy (wat BugOS
onthoudt: recente bestanden, het klembord; de firewall).

Hiermee hoef je voor deze dingen niet meer naar de KDE-instellingen:
  toetsenbord  -> kcminputrc [Keyboard] KeyRepeat, RepeatDelay, RepeatRate, NumLock (kde_schrijf: KWin hoort het)
  opstarten    -> de XDG-autostartmappen: /etc/xdg/autostart en ~/.config/autostart (Hidden=true zet er een uit)
  privacy      -> kdeglobals [RecentDocuments], kactivitymanagerd, gsettings (GTK), klipperrc, firewalld
  privacy and security (2026-12) -> NetworkManager's ConnectivityCheckEnabled (D-Bus), Secure Boot (EFI variable, via
                  bugos_anticheat), device encryption (lsblk), signed updates (rpm-ostree's image reference) and the
                  list of connections BugOS makes (/usr/share/bugos/privacy/connections.json). Raw values go to the
                  journal (journalctl -t bugos-privacy), never on the page.

Hoort bij bugos_config (importeer het via daar). draai, VOORBEELD en _VB komen via bugos_config (_c.draai).
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import bugos_config as _c
import bugos_files_silent as silent
from bugos_desktop import program_there, schrijf_veilig


def _thuis_config() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _thuis_data() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


# ============================================================== toetsenbord ===
# Herhalen: een letter die je ingedrukt houdt, komt vanzelf vaker (aaaaa). Wachten = hoe lang je hem eerst moet
# vasthouden, snelheid = hoe vaak per seconde hij daarna komt. De keuzes zijn die van Windows, in gewone woorden.

WACHTEN = {"kort": 250, "gewoon": 600, "lang": 1000}          # ms (KDE: 600)
SNELHEID = {"langzaam": 10, "gewoon": 25, "snel": 40}         # tekens per seconde (KDE: 25)


def _dichtste(keuzes: dict[str, int], waarde: float) -> str:
    return min(keuzes, key=lambda k: abs(keuzes[k] - waarde))


@dataclass
class Typen:
    herhalen: bool = True
    wachten: str = "gewoon"
    snelheid: str = "gewoon"
    numlock: bool = False


def typen() -> Typen:
    if _c.VOORBEELD:
        return Typen(**_c._VB.setdefault("typen", {}))
    herhaal = _c.kde_lees("kcminputrc", "Keyboard", "KeyRepeat", "repeat")
    try:
        wacht = float(_c.kde_lees("kcminputrc", "Keyboard", "RepeatDelay", "600") or 600)
    except ValueError:
        wacht = 600
    try:
        snel = float(_c.kde_lees("kcminputrc", "Keyboard", "RepeatRate", "25") or 25)
    except ValueError:
        snel = 25
    numlock = _c.kde_lees("kcminputrc", "Keyboard", "NumLock", "2") == "0"
    return Typen(herhaal != "nothing", _dichtste(WACHTEN, wacht), _dichtste(SNELHEID, snel), numlock)


def zet_typen(wat: str, waarde) -> bool:
    """wat: 'herhalen' (bool), 'wachten' ('kort', 'gewoon', 'lang'), 'snelheid' ('langzaam', 'gewoon', 'snel') of
    'numlock' (bool: aan bij het opstarten)."""
    if _c.VOORBEELD:
        _c._VB.setdefault("typen", {})[wat] = waarde
        return True
    if wat == "herhalen":
        return _c.kde_schrijf("kcminputrc", "Keyboard", "KeyRepeat", "repeat" if waarde else "nothing")
    if wat == "wachten" and waarde in WACHTEN:
        return _c.kde_schrijf("kcminputrc", "Keyboard", "RepeatDelay", str(WACHTEN[waarde]))
    if wat == "snelheid" and waarde in SNELHEID:
        return _c.kde_schrijf("kcminputrc", "Keyboard", "RepeatRate", str(SNELHEID[waarde]))
    if wat == "numlock":
        # 0 = aan, 1 = uit, 2 = laten zoals hij was (de KDE-standaard). Uit hier = 'laten zoals hij was'.
        return _c.kde_schrijf("kcminputrc", "Keyboard", "NumLock", "0" if waarde else "2")
    return False


# De sneltoetsen die BugOS zelf meebrengt (de .desktop-bestanden met X-KDE-Shortcuts en de standaard van KDE die
# BugOS houdt). These are the standard keys; what they are now comes from bugos_settings_shortcuts.show_keys.
SNELTOETSEN = [
    ("huis", ("Startmenu openen", "Open the start menu"), "Win"),
    ("lijst", ("Snelle lijst", "Quick list"), "Win + X"),
    ("menu", ("Snelmenu", "Quick menu"), "Win + A"),
    ("bel", ("Meldingen", "Notifications"), "Win + N"),
    ("apps", ("Eerste app op de taakbalk", "First app on the taskbar"), "Win + 1"),
    ("map", ("Bestanden", "Files"), "Win + E"),
    ("schakelaar", ("Instellingen", "Settings"), "Win + I"),
    ("schaar", ("Knipprogramma", "Snipping tool"), "Win + Shift + S"),
    ("smiley", ("Emoji", "Emoji"), "Win + ."),
    ("plak", ("Klembord", "Clipboard"), "Win + V"),
    ("slot", ("Vergrendelen", "Lock"), "Win + L"),
    ("terminal", ("Terminal", "Terminal"), "Ctrl + Alt + T"),
    ("grafiek", ("Taakbeheer", "Task Manager"), "Ctrl + Shift + Esc"),
    ("spel", ("Prestatie-overlay", "Performance overlay"), "Win + Alt + F"),
    ("film", ("Clip bewaren", "Save a clip"), "Win + Alt + G"),
    ("film", ("Opnemen starten of stoppen", "Start or stop recording"), "Win + Alt + R"),
    ("contrast", ("Contrastthema aan of uit", "Contrast theme on or off"), "Alt + Shift + PrtSc"),
    ("schermen", ("Ander venster", "Other window"), "Alt + Tab"),
    ("schermen", ("Indelingen", "Snap layouts"), "Win + Z"),
    ("geluid", ("Schermlezer aan of uit", "Screen reader on or off"), "Win + Ctrl + Enter"),
]


def sneltoetsen() -> list[tuple[str, tuple[str, str], str]]:
    """SNELTOETSEN as this desktop has them: without Win + V where there is no clipboard history."""
    return [s for s in SNELTOETSEN if s[2] != "Win + V" or klembordgeschiedenis_hier()]


# ================================================================ opstarten ===

@dataclass
class OpstartApp:
    id: str             # de bestandsnaam, bv. steam.desktop
    naam: str
    icoon: str
    aan: bool
    pad: str = ""       # het bestand dat telt (eigen of van het systeem)


def _autostart_systeem() -> list[Path]:
    mappen = os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg"
    return [Path(m) / "autostart" for m in mappen.split(":") if m]


def _autostart_eigen() -> Path:
    return _thuis_config() / "autostart"


def _lees_desktop(pad: Path) -> dict[str, str]:
    """De [Desktop Entry] van een .desktop-bestand (sleutel -> waarde)."""
    uit: dict[str, str] = {}
    try:
        regels = silent.text_of(pad).splitlines()
    except OSError:
        return uit
    groep = ""
    for r in regels:
        r = r.strip()
        if r.startswith("["):
            groep = r
            continue
        if groep == "[Desktop Entry]" and "=" in r and not r.startswith("#"):
            k, _, v = r.partition("=")
            uit.setdefault(k.strip(), v.strip())
    return uit


def _naam(d: dict[str, str], taal: str) -> str:
    return d.get(f"Name[{taal}]") or d.get("Name") or ""


def _zichtbare_apps() -> set[str]:
    """De bestandsnamen van de apps die in het startmenu staan (niet NoDisplay)."""
    import bugos_config_meldingen as _m
    uit: set[str] = set()
    for map_ in _m.app_mappen():
        try:
            for pad in map_.glob("*.desktop"):
                d = _lees_desktop(pad)
                if d and d.get("NoDisplay", "").lower() != "true" and d.get("Hidden", "").lower() != "true":
                    uit.add(pad.name)
        except OSError:
            continue
    return uit


def startmenu_apps(taal: str = "nl") -> list[tuple[str, str]]:
    """De apps uit het startmenu (bestandsnaam, naam), om er een bij de opstart-apps te zetten."""
    if _c.VOORBEELD:
        return [("org.mozilla.firefox.desktop", "Firefox"), ("org.mozilla.thunderbird.desktop", "Thunderbird"),
                ("steam.desktop", "Steam"), ("com.discordapp.Discord.desktop", "Discord")]
    import bugos_config_meldingen as _m
    gezien: dict[str, str] = {}
    for map_ in _m.app_mappen():
        try:
            for pad in sorted(map_.glob("*.desktop")):
                if pad.name in gezien:
                    continue
                d = _lees_desktop(pad)
                if (d.get("NoDisplay", "").lower() == "true" or d.get("Hidden", "").lower() == "true"
                        or d.get("Type", "Application") != "Application" or not _naam(d, taal)):
                    gezien.setdefault(pad.name, "")
                    continue
                gezien[pad.name] = _naam(d, taal)
        except OSError:
            continue
    return sorted(((i, n) for i, n in gezien.items() if n), key=lambda x: x[1].lower())


def _voor_kde(d: dict[str, str]) -> bool:
    alleen = [x for x in d.get("OnlyShowIn", "").split(";") if x]
    niet = [x for x in d.get("NotShowIn", "").split(";") if x]
    return (not alleen or "KDE" in alleen) and "KDE" not in niet


def opstart_apps(taal: str = "nl") -> list[OpstartApp]:
    """De apps die starten als je inlogt, zoals 'Opstart-apps' in Windows. Hulpjes van het systeem zelf (KDE,
    BugOS, het toetsenbord, de wachtwoordkluis) staan er niet bij: alleen wat ook een app in het startmenu is, of
    wat je (of een app) zelf in je eigen opstartmap zette."""
    if _c.VOORBEELD:
        return [OpstartApp(**a) for a in _c._VB.setdefault("opstart", [
            {"id": "steam.desktop", "naam": "Steam", "icoon": "steam", "aan": True},
            {"id": "com.discordapp.Discord.desktop", "naam": "Discord", "icoon": "com.discordapp.Discord",
             "aan": False},
            {"id": "org.nextcloud.Nextcloud.desktop", "naam": "Nextcloud", "icoon": "Nextcloud", "aan": True}])]
    systeem: dict[str, Path] = {}
    for map_ in reversed(_autostart_systeem()):   # de eerste map in XDG_CONFIG_DIRS wint
        try:
            for pad in map_.glob("*.desktop"):
                systeem[pad.name] = pad
        except OSError:
            continue
    eigen: dict[str, Path] = {}
    try:
        eigen = {p.name: p for p in _autostart_eigen().glob("*.desktop")}
    except OSError:
        pass
    apps = _zichtbare_apps()
    uit: list[OpstartApp] = []
    for naam_ in sorted(set(systeem) | set(eigen)):
        pad = eigen.get(naam_) or systeem[naam_]
        d = _lees_desktop(pad)
        # Een eigen bestand dat alleen een systeemhulpje uitzet (Hidden=true), telt als dat hulpje.
        if naam_ in systeem and naam_ not in apps:
            continue
        basis = _lees_desktop(systeem[naam_]) if naam_ in systeem and not _naam(d, taal) else d
        if not _voor_kde(basis) or d.get("Type", basis.get("Type", "Application")) != "Application":
            continue
        if not program_there(d if d.get("Exec") else basis):
            continue   # the app was removed
        weergave = _naam(basis, taal) or naam_.removesuffix(".desktop")
        # Only Hidden counts, as in the session (systemd-xdg-autostart-generator) and in Task Manager. GNOME's own
        # X-GNOME-Autostart-enabled=false means nothing here: such an app does start.
        aan = d.get("Hidden", "").lower() != "true"
        uit.append(OpstartApp(naam_, weergave, basis.get("Icon", ""), aan, str(pad)))
    return sorted(uit, key=lambda a: a.naam.lower())


def _key(line: str) -> str:
    """The key of a line in a .desktop file. Spaces around the = are allowed ("Hidden = true")."""
    return line.partition("=")[0].strip()


def zet_opstart(app_id: str, aan: bool) -> bool:
    """Zet een opstart-app aan of uit. Uit: Hidden=true in je eigen opstartmap (het systeembestand blijft zoals het
    is). Aan: dat weer weg.

    The entry can be a link, to the app's own launcher in Start or to a file of the system. It becomes a file of its
    own (schrijf_veilig puts a new file in its place): the switch never writes through the link."""
    if _c.VOORBEELD:
        for a in _c._VB.get("opstart", []):
            if a["id"] == app_id:
                a["aan"] = aan
        return True
    if "/" in app_id or not app_id.endswith(".desktop"):
        return False
    eigen = _autostart_eigen() / app_id
    systeem = next((m / app_id for m in _autostart_systeem() if (m / app_id).is_file()), None)
    try:
        if silent.is_file(eigen):
            regels = silent.text_of(eigen).splitlines()
            regels = [r for r in regels if _key(r) not in ("Hidden", "X-GNOME-Autostart-enabled")]
            inhoud = [r for r in regels if r.strip() and not r.strip().startswith("#")]
            if not (aan and systeem is not None and inhoud == ["[Desktop Entry]"]):
                if not aan:
                    plek = next((i + 1 for i, r in enumerate(regels) if r.strip() == "[Desktop Entry]"), None)
                    if plek is None:
                        regels.insert(0, "[Desktop Entry]")
                        plek = 1
                    regels.insert(plek, "Hidden=true")
                schrijf_veilig(eigen, "\n".join(regels) + "\n")
                return True
            eigen.unlink()   # alleen een 'uit'-briefje voor het systeembestand: weg ermee
        if systeem is None:
            return False
        eigen.parent.mkdir(parents=True, exist_ok=True)
        if not aan:
            schrijf_veilig(eigen, "[Desktop Entry]\nHidden=true\n")
        elif _lees_desktop(systeem).get("Hidden", "").lower() == "true":   # off for the whole computer: an own copy, on
            regels = systeem.read_text(encoding="utf-8", errors="replace").splitlines()
            schrijf_veilig(eigen, "\n".join(r for r in regels if _key(r) != "Hidden") + "\n")
        return True
    except OSError:
        return False


def voeg_opstart_toe(app_id: str) -> bool:
    """Zet een app uit het startmenu bij de opstart-apps (een kopie van zijn .desktop-bestand)."""
    if _c.VOORBEELD:
        lijst = _c._VB.setdefault("opstart", [])
        if not any(a["id"] == app_id for a in lijst):
            lijst.append({"id": app_id, "naam": app_id.removesuffix(".desktop"), "icoon": "", "aan": True})
        return True
    import bugos_config_meldingen as _m
    if "/" in app_id or not app_id.endswith(".desktop"):
        return False
    bron = next((m / app_id for m in _m.app_mappen() if silent.is_file(m / app_id)), None)
    if bron is None:
        return False
    doel = _autostart_eigen() / app_id
    try:
        doel.parent.mkdir(parents=True, exist_ok=True)
        regels = [r for r in silent.text_of(bron).splitlines()
                  if _key(r) not in ("Hidden", "NoDisplay", "X-GNOME-Autostart-enabled", "DBusActivatable")]
        schrijf_veilig(doel, "\n".join(regels) + "\n")
        return True
    except OSError:
        return False


# ================================================================== privacy ===

def _own_config() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos"


def _schil_bestand(naam: str, tekst: str) -> bool:
    """Write a small file of bugos-shell in ~/.config/bugos (a temporary file first, then one rename). The shell
    watches that folder and sees the change at once (Shell.qml, instellingen.veranderd)."""
    try:
        pad = _own_config() / naam
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_name(f".{naam}.new")
        tijdelijk.write_text(tekst, encoding="utf-8")
        os.replace(tijdelijk, pad)
        return True
    except OSError:
        return False


def _vergeet_recente_apps() -> bool:
    """Empty Recently used in Start, and what its search learned (bugos-shell keeps them in ~/.config/bugos/start-recent-apps
    and start-learned, and re-reads them)."""
    ok = _schil_bestand("start-learned", "{}")
    return _schil_bestand("start-recent-apps", "[]") and ok


def _forget_in_apps() -> bool:
    """Empty the lists of BugOS's own apps: File > Recent files of the Text editor (kept with its settings), and where you
    were in PDFs and videos. An app that is open looks at its file again (bugos_recent)."""
    ok = True
    for name in ("pdf-plekken.json", "videos-plekken.json"):
        if (_own_config() / name).exists():
            ok = _schil_bestand(name, "{}") and ok
    try:
        editor = json.loads((_own_config() / "teksteditor.json").read_text(encoding="utf-8"))
        if editor.get("recent"):
            ok = _schil_bestand("teksteditor.json", json.dumps(editor | {"recent": []}, indent=1)) and ok
    except (OSError, ValueError, AttributeError):
        pass   # not there, or broken: the app has no list then
    return ok


def onthoud_recent() -> bool:
    if _c.VOORBEELD:
        return _c._VB.setdefault("onthoud_recent", True)
    return _c.kde_lees("kdeglobals", "RecentDocuments", "UseRecent", "true").lower() != "false"


def zet_onthoud_recent(aan: bool) -> bool:
    """Onthouden welke bestanden je opende (de lijst Recent in het startmenu). Voor KDE-apps (kdeglobals),
    KDE's activiteiten (kactivitymanagerd) en GTK-apps zoals GIMP (gsettings)."""
    if _c.VOORBEELD:
        _c._VB["onthoud_recent"] = aan
        return True
    ok = _c.kde_schrijf("kdeglobals", "RecentDocuments", "UseRecent", "true" if aan else "false")
    # 0 = alles onthouden, 2 = niets (de keuze 'Niet onthouden' van KDE).
    ok = _c.kde_schrijf("kactivitymanagerd-pluginsrc", "Plugin-org.kde.ActivityManager.Resources.Scoring",
                        "what-to-remember", "0" if aan else "2") and ok
    if shutil.which("gsettings"):
        _c.draai("gsettings", "set", "org.gnome.desktop.privacy", "remember-recent-files", "true" if aan else "false",
                 timeout=5)
    # bugos-shell: switched off, Recently used in Start is emptied at once. ~/.config/bugos/remember-recent tells the
    # shell the switch changed, so it reads the setting again (from kdeglobals, through bugos-start-data) and stops
    # recording apps straight away, not only the next time Start opens.
    if not aan:
        _vergeet_recente_apps()
        _forget_in_apps()
    _schil_bestand("remember-recent", ("true" if aan else "false") + "\n")
    return ok


def recente_lijsten() -> list[Path]:
    """De lijsten met recente bestanden: die van jou en die van elke app uit de Winkel (Flatpak)."""
    lijsten = [_thuis_data() / "recently-used.xbel"]
    try:
        lijsten += sorted((Path.home() / ".var" / "app").glob("*/data/recently-used.xbel"))
    except OSError:
        pass
    return lijsten


def wis_geschiedenis() -> bool:
    """Gooi de lijsten met recente bestanden weg, en vraag KDE om zijn eigen lijst te vergeten."""
    if _c.VOORBEELD:
        return True
    ok = True
    for pad in recente_lijsten():
        try:
            pad.unlink(missing_ok=True)
        except OSError:
            ok = False
    oud = _thuis_data() / "RecentDocuments"
    try:
        for p in oud.glob("*.desktop"):
            p.unlink(missing_ok=True)
    except OSError:
        ok = False
    code, answer = _c.draai("gdbus", "call", "--session", "--dest", "org.kde.ActivityManager", "--object-path",
                            "/ActivityManager/Resources/Scoring", "--method",
                            "org.kde.ActivityManager.ResourcesScoring.DeleteRecentStats", "", "0", "everything", timeout=5)
    if code != 0 and (_thuis_data() / "kactivitymanagerd/resources/database").exists():
        privacy_journal(f"recent files: KDE's activity manager kept its list ({answer.strip()[:200]})", warning=True)
        ok = False
    # The apps in Recently used (Start) too: the row says the switch covers them.
    for forget in (_vergeet_recente_apps, _forget_in_apps):
        ok = forget() and ok
    return ok


def klembord_bewaren() -> bool:
    if _c.VOORBEELD:
        return _c._VB.setdefault("klembord_bewaren", True)
    return _c.kde_lees("klipperrc", "General", "KeepClipboardContents", "true").lower() != "false"


_KLEMBORD_GELOGD = False


def klembordgeschiedenis_hier() -> bool:
    """Is there a clipboard history (Win + V) on this desktop? Klipper lives only in plasmashell's tray, so the BugOS
    shell (BUGOS_SCHIL=1) has none: its Clipboard card and the Win + V shortcut are not shown (the journal says why).
    The example mode shows everything."""
    global _KLEMBORD_GELOGD
    if os.environ.get("BUGOS_SCHIL") != "1" or _c.VOORBEELD:
        return True
    if not _KLEMBORD_GELOGD:
        _KLEMBORD_GELOGD = True
        privacy_journal("clipboard history hidden: Klipper runs only in plasmashell, and bugos-shell has no clipboard "
                        "history of its own")
    return False


def zet_klembord_bewaren(aan: bool) -> bool:
    """Wat je kopieerde, ook na opnieuw opstarten nog in de klembordgeschiedenis (Windows-toets + V)."""
    if _c.VOORBEELD:
        _c._VB["klembord_bewaren"] = aan
        return True
    return _c.kde_schrijf("klipperrc", "General", "KeepClipboardContents", "true" if aan else "false")


def wis_klembord() -> bool:
    """Maak de klembordgeschiedenis leeg (Windows-toets + V)."""
    if _c.VOORBEELD:
        return True
    return _c.draai("gdbus", "call", "--session", "--dest", "org.kde.klipper", "--object-path", "/klipper",
                    "--method", "org.kde.klipper.klipper.clearClipboardHistory", timeout=5)[0] == 0


def firewall() -> bool | None:
    """Staat de firewall aan? None: er is geen firewall (firewalld) op deze computer."""
    if _c.VOORBEELD:
        return _c._VB.setdefault("firewall", True)
    if not shutil.which("firewall-cmd"):
        return None
    import bugos_firewall
    return bugos_firewall.running(_c.draai)


def zet_firewall(aan: bool) -> bool:
    """Firewall aan of uit (en zo bij het opstarten). Als beheerder: pkexec vraagt je wachtwoord."""
    if _c.VOORBEELD:
        _c._VB["firewall"] = aan
        return True
    actie = ["enable", "--now"] if aan else ["disable", "--now"]
    code = _c.draai("pkexec", "systemctl", *actie, "firewalld.service", timeout=120)[0]
    if code == 0 and aan:
        _c.draai("firewall-cmd", "--get-default-zone", timeout=20)   # waits until firewalld has started
    ok = code == 0 and firewall() is aan
    if code != 126:   # 126: the password window was closed
        import bugos_firewall
        bugos_firewall.log(f"firewall {'on' if aan else 'off'}: {'done' if ok else 'failed'}", warning=not ok)
    return ok


# ===================================================== privacy and security ===

def privacy_journal(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-privacy). BUGOS_PRIVACY_LOG: also to this file (tests)."""
    log = os.environ.get("BUGOS_PRIVACY_LOG")
    if log:
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-privacy", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never stops Settings
        pass


# ---------------------------------------------------------------- the network ---
# NetworkManager checks every 5 minutes whether it reaches http://fedoraproject.org/static/hotspot.txt (the base's
# 20-connectivity-fedora.conf): that is how it detects Wi-Fi sign-in pages. The switch is NetworkManager's own D-Bus
# property; polkit allows it for the active local user (org.freedesktop.NetworkManager.network-control) and
# NetworkManager keeps it across restarts (NetworkManager-intern.conf).

_NM = ("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager")


def _bool_property(name: str) -> bool | None:
    code, out = _c.draai("busctl", "get-property", *_NM, name, timeout=5)
    words = out.split()
    if code != 0 or len(words) != 2 or words[0] != "b":
        return None
    return words[1] == "true"


def connectivity_check() -> bool | None:
    """Is NetworkManager's connectivity check on? None: not available (no NetworkManager, or no check configured)."""
    if _c.VOORBEELD:
        return _c._VB.setdefault("connectivity_check", True)
    if not shutil.which("busctl") or _bool_property("ConnectivityCheckAvailable") is not True:
        return None
    return _bool_property("ConnectivityCheckEnabled")


def set_connectivity_check(on: bool) -> bool:
    """Turn NetworkManager's connectivity check on or off; True when it now is what was asked."""
    if _c.VOORBEELD:
        _c._VB["connectivity_check"] = on
        return True
    code, _out = _c.draai("busctl", "set-property", *_NM, "ConnectivityCheckEnabled", "b",
                          "true" if on else "false", timeout=30)
    now = _bool_property("ConnectivityCheckEnabled")
    privacy_journal(f"connectivity check {'on' if on else 'off'}: busctl exit {code}, now {now}", warning=now is not on)
    return now is on


def has_default_route(proc_net: Path | None = None) -> bool:
    """Is there a default route (IPv4 or IPv6)? Read from /proc/net/route and /proc/net/ipv6_route (BUGOS_PROC_NET in
    tests)."""
    base = proc_net or Path(os.environ.get("BUGOS_PROC_NET", "/proc/net"))
    try:
        for line in (base / "route").read_text().splitlines()[1:]:
            parts = line.split()
            # Iface Destination Gateway Flags ... Mask: destination 0.0.0.0 with mask 0.0.0.0, flag RTF_UP (1).
            if len(parts) >= 8 and parts[1] == "00000000" and parts[7] == "00000000" and int(parts[3], 16) & 1:
                return True
    except (OSError, ValueError):
        pass
    try:
        for line in (base / "ipv6_route").read_text().splitlines():
            parts = line.split()
            # dest dest_len src src_len next_hop metric refcnt use flags iface: ::/0, up, not the loopback.
            if len(parts) >= 10 and parts[0] == "0" * 32 and parts[1] == "00" and int(parts[8], 16) & 1 \
                    and parts[9] != "lo":
                return True
    except (OSError, ValueError):
        pass
    return False


def online_from(state: str) -> bool | None:
    """What NetworkManager's connectivity word means for 'are we online?': 'full' yes; 'none', 'limited' and 'portal'
    no; 'unknown' (the connectivity check is off, or cannot reach its server) with a default route: try anyway (None,
    we cannot tell), without one: no. So turning the check off never stops update checks."""
    state = state.strip()
    if state == "full":
        return True
    if state == "unknown" or not state:
        return None if has_default_route() else False
    return False


# ---------------------------------------------------------------- security ---

def secure_boot() -> str:
    """'on', 'off', 'unsupported' (legacy BIOS, or UEFI without Secure Boot) or 'unknown'. One parser for the EFI
    variable: bugos_anticheat's (Ready for anti-cheat reads the same)."""
    if _c.VOORBEELD:
        return _c._VB.setdefault("secure_boot", "on")
    import bugos_anticheat as ac
    item = ac.check_secure_boot(Path(os.environ.get("BUGOS_SYS", "/sys")))
    privacy_journal(f"secure boot: {item.state} {item.why}".rstrip())
    if item.state == ac.OK:
        return "on"
    if item.why in ("legacy", "unsupported"):
        return "unsupported"
    if item.why in ("off", "setup_mode"):
        return "off"
    return "unknown"


_ROOT_MOUNTS = ("/sysroot", "/")


def read_encryption(lsblk_json: str) -> str:
    """From 'lsblk -J -s -o NAME,TYPE,FSTYPE,MOUNTPOINTS' (-s: each mounted device with the devices under it): 'on'
    when the system's root (/sysroot on BugOS, / elsewhere) sits on LUKS, 'off' when it does not, 'unknown' when the
    root is not in the list."""
    try:
        devices = json.loads(lsblk_json).get("blockdevices") or []
    except (ValueError, AttributeError):
        return "unknown"

    def mounts(d: dict) -> list:
        return [m for m in (d.get("mountpoints") or [d.get("mountpoint")]) if m]

    def encrypted(d: dict) -> bool:
        if d.get("type") == "crypt" or d.get("fstype") == "crypto_LUKS":
            return True
        return any(encrypted(c) for c in d.get("children") or [])

    for wanted in _ROOT_MOUNTS:
        for d in devices:
            if wanted in mounts(d):
                return "on" if encrypted(d) else "off"
    return "unknown"


def device_encryption() -> str:
    """'on', 'off' or 'unknown': is the disk BugOS runs from encrypted (LUKS, chosen during installation)?"""
    if _c.VOORBEELD:
        return _c._VB.setdefault("device_encryption", "off")
    code, out = _c.draai("lsblk", "-J", "-s", "-o", "NAME,TYPE,FSTYPE,MOUNTPOINTS", timeout=10)
    state = read_encryption(out) if code == 0 else "unknown"
    privacy_journal(f"device encryption: {state} (lsblk exit {code})")
    return state


def updates_signed(reference: str | None = None) -> str:
    """'signed' (rpm-ostree only takes an image with BugOS's signature: 'ostree-image-signed:'), 'unverified' (any other
    image reference) or 'unknown' (not installed from an image)."""
    if _c.VOORBEELD:
        return _c._VB.setdefault("updates_signed", "signed")
    if reference is None:
        import bugos_drivers
        reference = bugos_drivers.booted_reference()
    privacy_journal(f"update source: {reference or 'unknown'}")
    if not reference:
        return "unknown"
    return "signed" if reference.startswith("ostree-image-signed:") else "unverified"


# ------------------------------------------------------- the connections list ---
# /usr/share/bugos/privacy/connections.json: every connection BugOS itself makes, or switches on for an app, with the
# host, when, and the Settings page that turns it off. tools/test_privacy_connections.py fails when code gets a new
# host that is not in it.

CONNECTIONS_FILE = Path("/usr/share/bugos/privacy/connections.json")


@dataclass
class Connection:
    id: str
    hosts: list[str] = field(default_factory=list)
    to: str = ""            # who receives it, as shown (a host, or a company for traffic an app makes)
    page: str = ""          # the Settings page that turns it off or sets it ('' none)
    group: str = "bugos"    # 'bugos' (BugOS itself) or 'apps' (an app's own, with a BugOS default)


def connections(path: Path | None = None) -> list[Connection]:
    """The entries of connections.json, in its order; [] when it cannot be read."""
    p = path or Path(os.environ.get("BUGOS_PRIVACY_CONNECTIONS", CONNECTIONS_FILE))
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for e in data.get("connections") or []:
        if isinstance(e, dict) and isinstance(e.get("id"), str):
            hosts = [h for h in e.get("hosts") or [] if isinstance(h, str)]
            out.append(Connection(e["id"], hosts, str(e.get("to") or (hosts[0] if hosts else "")),
                                  str(e.get("page") or ""), str(e.get("group") or "bugos")))
    return out
