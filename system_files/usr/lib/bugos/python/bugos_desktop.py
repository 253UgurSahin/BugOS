"""Programma's van het bureaublad (.desktop-bestanden): hun naam en icoon, en wat er vanzelf meestart.

Hoort bij bugos_tasks (BugOS Taakbeheer): haal het daar uit (import bugos_tasks as bt; bt.opstart_lijst()).
"""

from __future__ import annotations

import configparser
import itertools
import os
import re
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path

from bugos_base import fit_name


# ================================================================ apps ===

def app_mappen() -> list[Path]:
    thuis = Path.home()
    data = [Path(os.environ.get("XDG_DATA_HOME", thuis / ".local" / "share"))]
    data += [Path(p) for p in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if p]
    data += [thuis / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    return [d / "applications" for d in data]


_APPS: dict[str, tuple[str, str] | None] = {}


def lees_bureaublad(pad: Path) -> configparser.RawConfigParser | None:
    c = configparser.RawConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    try:
        c.read(pad, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return None
    return c if c.has_section("Desktop Entry") else None


def vertaald(sectie: configparser.SectionProxy, sleutel: str) -> str:
    """Name[nl_NL], dan Name[nl], dan Name: in de taal van de gebruiker als dat er is."""
    taal = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    # De taal die je in KDE kiest (LANGUAGE, bijv. "nl:en_US") gaat voor, net als in bugos_base; behalve bij taal C.
    eerste = next((x for x in os.environ.get("LANGUAGE", "").split(":") if x), "")
    if eerste and taal.split(".")[0] not in ("C", "POSIX"):
        taal = eerste
    code = taal.split(".")[0].split("@")[0]
    kandidaten = [f"{sleutel}[{code}]", f"{sleutel}[{code.split('_')[0]}]"] if code else []
    for k in kandidaten + [sleutel]:
        if k in sectie:
            return sectie.get(k, "")
    return ""


# What these start is not in quarantine: a browser of Flatpak, the folder of the installed Windows programs, the virtual
# machine, Android, the games of Steam. (An app of Flatpak itself has X-Flatpak= in its starter, and a box of its own.)
_NEEDS_THE_COMPUTER = {"flatpak", "wine", "wine64", "waydroid", "steam", "bugos-webapp", "bugos-windows-vm"}


def quarantine_can_start(entry) -> bool:
    """Can this starter (its [Desktop Entry]) start in quarantine (bugos-quarantaine)? 'Open in quarantine' is only there
    when it can (B255)."""
    if entry.get("X-Flatpak", "").strip():
        return True
    try:
        words = shlex.split(entry.get("Exec", ""))
    except ValueError:
        return False
    if words and Path(words[0]).name == "env":   # Exec=env "WINEPREFIX=/home/me/x" wine ...
        words = list(itertools.dropwhile(lambda w: w.startswith("-") or "=" in w, words[1:]))
    return bool(words) and Path(words[0]).name not in _NEEDS_THE_COMPUTER


def app_info(app_id: str) -> tuple[str, str] | None:
    """(naam, icoon) van een programma, uit zijn .desktop-bestand."""
    if app_id in _APPS:
        return _APPS[app_id]
    gevonden = None
    for naam in (app_id, app_id.lower()):
        for map_ in app_mappen():
            pad = map_ / f"{naam}.desktop"
            if pad.is_file():
                c = lees_bureaublad(pad)
                if c is not None:
                    s = c["Desktop Entry"]
                    gevonden = (vertaald(s, "Name") or app_id, s.get("Icon", ""))
                    break
        if gevonden:
            break
    _APPS[app_id] = gevonden
    return gevonden


def mooie_naam(app_id: str) -> str:
    """Geen .desktop gevonden? Dan 'org.example.Notities' -> 'Notities'."""
    kort = app_id.rsplit(".", 1)[-1] if "." in app_id else app_id
    return kort[:1].upper() + kort[1:]


# ============================================================== opstarten ===

@dataclass
class Opstart:
    bestand: str        # bv. discord.desktop
    naam: str
    icoon: str
    aan: bool
    van_systeem: bool   # staat in /etc/xdg/autostart (anders alleen bij jou)


def config_thuis() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def systeem_autostart() -> list[Path]:
    return [Path(p) / "autostart" for p in os.environ.get("XDG_CONFIG_DIRS", "/etc/xdg").split(":") if p]


# Onderdelen van het systeem die bij het inloggen starten, maar geen 'programma' zijn dat een gewone gebruiker uit
# moet kunnen zetten (C-16): zet je ze uit, dan werkt er iets niet meer (meldingen van apps, de muis in een VM, de
# wachtwoordvraag, toegankelijkheid). Ze staan niet op de pagina Opstarten. Alleen als ze van het systeem komen
# (/etc/xdg/autostart): een eigen opstartprogramma van de gebruiker verbergen we nooit, ook niet met zo'n naam.
TECHNISCH_OPSTART = {
    "org.kde.kunifiedpush-distributor", "kunifiedpush-distributor", "vboxclient", "vboxclient-all",
    "spice-vdagent", "vmware-user", "open-vm-tools", "xembedsniproxy", "gmenudbusmenuproxy", "kaccess",
    "polkit-kde-authentication-agent-1", "org.kde.polkit-kde-authentication-agent-1", "powerdevil",
    "org.kde.powerdevil", "baloo_file", "at-spi-dbus-bus", "pam_kwallet_init", "xdg-user-dirs", "kxkb2locale1",
    "org.kde.plasma-fallback-session-restore", "geoclue-demo-agent", "org.kde.xwaylandvideobridge",
    "imsettings-start", "ibus-autostart", "orca-autostart", "user-dirs-update-gtk",
    "bugos-panel", "bugos-theme", "bugos-light-mode", "bugos-open-drives",
}
# Gewone namen voor wat wel op de pagina staat, maar een technische naam heeft (geen Name, of een id) (C-16).
MOOIE_OPSTART = {
    "org.kde.kdeconnect.daemon": ("KDE Connect (je telefoon koppelen)", "KDE Connect (link your phone)"),
    "kdeconnectd": ("KDE Connect (je telefoon koppelen)", "KDE Connect (link your phone)"),
    "org.kde.discover.notifier": ("Meldingen over updates", "Update notifications"),
    "nextcloud": ("Nextcloud", "Nextcloud"),
    "com.nextcloud.desktopclient.nextcloud": ("Nextcloud", "Nextcloud"),
}


_FLATPAK_ID = re.compile(r"[A-Za-z0-9_][\w-]*(?:\.[\w-]+){2,}(?=/|$)")   # org.example.App, or org.example.App//stable


def program_there(entry) -> bool:
    """Is the program of a startup entry on this computer? The session needs TryExec and the first word of Exec, and
    skips an entry without them (systemd-xdg-autostart-generator). The first word for an app from Flathub is 'flatpak',
    which is always there, so for those the app itself counts."""
    try:
        words = shlex.split(entry.get("Exec", ""))
    except ValueError:
        return True   # we cannot read it: it stays in the list, with its switch
    test = entry.get("TryExec", "").strip()
    if not words or shutil.which(words[0]) is None or (test and shutil.which(test) is None):
        return False
    if Path(words[0]).name != "flatpak" or "run" not in words:
        return True
    app = next((m.group() for m in map(_FLATPAK_ID.match, words[words.index("run") + 1:]) if m), "")
    roots = (Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "flatpak", Path("/var/lib/flatpak"))
    return (not app or any((r / "app" / app).is_dir() for r in roots)
            or any((m / f"{app}.desktop").is_file() for m in app_mappen()))


def forget_startup(starter: str) -> None:
    """An app is removed: it leaves the startup apps too. Its entry has the name of its starter in Start (Add app in
    Settings > Startup apps copies that, and an app from Flathub that asks the portal gets <id>.desktop)."""
    try:
        (config_thuis() / "autostart" / starter).unlink(missing_ok=True)
    except OSError:
        pass   # no rights: program_there keeps it out of the list


def _taal_nl() -> bool:
    """Is de taal van de gebruiker Nederlands? (Zelfde volgorde als vertaald(): LANGUAGE, LC_ALL, LANG.)"""
    taal = os.environ.get("LANGUAGE", "").split(":")[0] or os.environ.get("LC_ALL") or \
        os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return taal.lower().startswith("nl")


def opstart_lijst() -> list[Opstart]:
    """Programma's die vanzelf starten als je inlogt (zoals 'Opstarten' in Taakbeheer van Windows).
    Zonder de technische onderdelen van het systeem (TECHNISCH_OPSTART), met gewone namen (MOOIE_OPSTART)."""
    systeem: dict[str, Path] = {}
    for map_ in reversed(systeem_autostart()):
        for pad in sorted(map_.glob("*.desktop")):
            systeem[pad.name] = pad
    eigen = {p.name: p for p in sorted((config_thuis() / "autostart").glob("*.desktop"))}
    lijst = []
    for bestand in sorted(set(systeem) | set(eigen)):
        stam = bestand.removesuffix(".desktop")
        if bestand in systeem and stam in TECHNISCH_OPSTART:
            continue   # een onderdeel van het systeem, geen programma om uit te zetten (C-16)
        basis = lees_bureaublad(systeem[bestand]) if bestand in systeem else None
        eigen_c = lees_bureaublad(eigen[bestand]) if bestand in eigen else None
        c = eigen_c if eigen_c is not None and eigen_c["Desktop Entry"].get("Name") else (basis or eigen_c)
        if c is None:
            continue
        s = c["Desktop Entry"]
        bron = basis["Desktop Entry"] if basis is not None else s
        if bron.get("NoDisplay", "false").lower() == "true":
            continue  # onderdelen van het systeem zelf
        alleen = [x for x in bron.get("OnlyShowIn", "").split(";") if x]
        niet = [x for x in bron.get("NotShowIn", "").split(";") if x]
        if (alleen and "KDE" not in alleen) or "KDE" in niet:
            continue
        if not program_there(eigen_c["Desktop Entry"] if eigen_c is not None and eigen_c["Desktop Entry"].get("Exec")
                             else bron):
            continue   # the app was removed
        verborgen = eigen_c is not None and eigen_c["Desktop Entry"].get("Hidden", "false").lower() == "true"
        if basis is not None and basis["Desktop Entry"].get("Hidden", "false").lower() == "true" and eigen_c is None:
            verborgen = True
        naam = vertaald(s, "Name") or vertaald(bron, "Name") or stam
        if stam in MOOIE_OPSTART and (bestand in systeem or naam == stam):
            naam = MOOIE_OPSTART[stam][0 if _taal_nl() else 1]   # een gewone naam (C-16)
        lijst.append(Opstart(bestand, naam,
                             s.get("Icon", "") or bron.get("Icon", ""), not verborgen, bestand in systeem))
    return sorted(lijst, key=lambda x: x.naam.lower())


ALLEEN_UIT = "[Desktop Entry]\nHidden=true\n"  # wat wij neerzetten om een systeem-programma uit te zetten


def met_hidden(tekst: str, waarde: str) -> str:
    """Zet alleen de regel Hidden= in [Desktop Entry]; de rest (ook commentaar en eigen Exec) blijft precies zo."""
    regels = tekst.splitlines()
    groep, invoeg = "", None
    for i, regel in enumerate(regels):
        kaal = regel.strip()
        if kaal.startswith("[") and kaal.endswith("]"):
            groep = kaal
            if groep == "[Desktop Entry]":
                invoeg = i + 1
            continue
        if groep == "[Desktop Entry]" and kaal.split("=", 1)[0].strip() == "Hidden":
            regels[i] = f"Hidden={waarde}"
            return "\n".join(regels) + "\n"
    if invoeg is None:
        return f"[Desktop Entry]\nHidden={waarde}\n" + tekst
    regels.insert(invoeg, f"Hidden={waarde}")
    return "\n".join(regels) + "\n"


def schrijf_veilig(pad: Path, tekst: str) -> None:
    """Eerst naar een tijdelijk bestand, dan in één keer op zijn plek: nooit een half bestand."""
    tijdelijk = pad.with_name(fit_name(f".{pad.name}", ".bugos-nieuw"))
    try:
        tijdelijk.write_text(tekst, encoding="utf-8")
        os.replace(tijdelijk, pad)
    finally:
        tijdelijk.unlink(missing_ok=True)   # still there when it failed (a full disk)


def with_window_class(text: str, path: Path) -> str:
    """The new text of a web app's starter, with the StartupWMClass of the starter that is there now. bugos-webapp adds
    that line when the app opens, and the taskbar finds the icon of the window with it. Another address: without it,
    because the class is made from the address."""
    try:
        old = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return text
    run = next(line for line in text.splitlines() if line.startswith("Exec="))
    window_class = next((line for line in old if line.startswith("StartupWMClass=")), "")
    if not window_class or run not in old:
        return text
    return text.replace(f"{run}\n", f"{run}\n{window_class}\n", 1)   # where bugos-webapp puts it


def _systeem_tekst(bestand: str) -> str | None:
    """De tekst van het systeem-bestand dat geldt (het eerste in de XDG-volgorde)."""
    for map_ in systeem_autostart():
        try:
            return (map_ / bestand).read_text(encoding="utf-8")
        except OSError:
            continue
    return None


def _is_verborgen(tekst: str) -> bool:
    groep = ""
    for regel in tekst.splitlines():
        kaal = regel.strip()
        if kaal.startswith("[") and kaal.endswith("]"):
            groep = kaal
        elif groep == "[Desktop Entry]" and kaal.split("=", 1)[0].strip() == "Hidden":
            return kaal.split("=", 1)[1].strip().lower() == "true" if "=" in kaal else False
    return False


def zet_opstart(item: Opstart, aan: bool) -> None:
    """Aan of uit, alleen voor jou (in ~/.config/autostart). Het origineel blijft heel, en een eigen
    aangepaste versie (andere opdracht, extra opties) ook: we veranderen alleen 'Hidden'."""
    map_ = config_thuis() / "autostart"
    map_.mkdir(parents=True, exist_ok=True)
    pad = map_ / item.bestand
    try:
        eigen = pad.read_text(encoding="utf-8")
    except OSError:
        eigen = None
    if item.van_systeem and (eigen is None or (aan and eigen.strip() == ALLEEN_UIT.strip())):
        systeem = _systeem_tekst(item.bestand)
        if not aan:
            schrijf_veilig(pad, ALLEEN_UIT)
        elif systeem is not None and _is_verborgen(systeem):
            # Staat hij voor de hele computer uit (Hidden=true)? Dan een eigen kopie die wel aan staat (U075).
            schrijf_veilig(pad, met_hidden(systeem, "false"))
        elif eigen is not None:
            pad.unlink(missing_ok=True)  # alleen ons eigen 'uit'-briefje: weg ermee, dan geldt het origineel weer
        return
    if eigen is None:
        return
    schrijf_veilig(pad, met_hidden(eigen, "false" if aan else "true"))
