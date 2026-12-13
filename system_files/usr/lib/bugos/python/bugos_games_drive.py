"""BugOS: 'Use for games', a second drive inside the computer as the place for your games library.

The owner's problem (2026-12-13): a 2 TB ext4 drive 'Games' was only open after he opened it in Files (udisks, at
/run/media/<name>/Games), and Steam (the Flatpak com.valvesoftware.Steam) said "This is not a supported location for
a Steam library folder": the Flatpak sandbox cannot see that folder. One click now fixes both:

  1. as administrator (pkexec /usr/libexec/bugos-drive-games on <device> <user>): one /etc/fstab line by UUID, so the
     system opens the drive at startup at /var/mnt/<name>, and its top folder becomes yours;
  2. as you (grant): the game launchers that are installed (Steam, Heroic, Lutris; Flatpak) may use that folder
     ('flatpak override --user --filesystem=/var/mnt/<name>');
  3. the next step in plain words: "In Steam: Settings > Storage > Add drive > choose Games."

'Stop using for games' undoes it ('off'). No Qt here: the helper runs this as root (see games_refusal), Disks and
Files show the texts. The fstab lines themselves are read by bugos_drives (games_lines, games_mounts).
"""

from __future__ import annotations

import os
import re
import subprocess

from bugos_base import t
from bugos_drives import (
    ESP_TYPES, GAMES_FS, LINUX_BOOT_TYPES, LINUX_SYSTEM_TYPES, SLOT_FS, VERBORGEN_FS, VERBORGEN_TYPES, WINDOWS_TYPES,
    GamesLine, _alle, _hoofddeel, _is_boot_deel, _plekken_van, fstab_noemt, fstab_sleutels, games_mounts, koppelingen,
    linux_teken, mmc_soort, op_media_plek, station_inhoud, stations_in_gebruik, systeem_plek, windows_teken,
)

HELPER = "/usr/libexec/bugos-drive-games"

# The game launchers that may get the folder, in this order. Flatpak IDs; only the ones installed get an override.
LAUNCHERS = (("com.valvesoftware.Steam", "Steam"), ("com.heroicgameslauncher.hgl", "Heroic"),
             ("net.lutris.Lutris", "Lutris"))
STEAM = "com.valvesoftware.Steam"

# Filesystems Steam on Linux handles badly (no Unix permissions, no symlinks, case-insensitive names): the helper
# refuses them with its own exit code, and the window offers to erase the drive as a Linux drive first.
NOT_LINUX_FS = {"ntfs", "ntfs3", "exfat", "vfat", "fat", "fat12", "fat16", "fat32", "msdos"}

# Partition types that start or are part of a system (never a games drive).
SYSTEM_TYPES = VERBORGEN_TYPES | ESP_TYPES | LINUX_BOOT_TYPES | LINUX_SYSTEM_TYPES | WINDOWS_TYPES | {
    "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f",   # Linux swap
    "e6d6d379-f507-44c2-a23c-238f2a3df928",   # Linux LVM
    "a19d880f-05fc-4d3b-a006-743f0f84911e",   # Linux RAID
    "0x82", "0x8e", "0xfd",                   # swap, LVM, RAID on the old (MBR) table
}

# The reasons games_refusal gives (also the [token] the helper prints, so the window can explain it).
SYSTEM, REMOVABLE, NOT_LINUX, UNSUPPORTED, ENCRYPTED, FSTAB, OS, BUSY, NOT_OURS = (
    "system", "removable", "not-linux", "unsupported", "encrypted", "fstab", "os", "busy", "not-ours")


# ===================================================================== which drive may become a games drive ===

def removable(st: dict) -> bool:
    """A USB stick, external drive, SD card or CD: not always there, so never a games library."""
    naam = st.get("name") or ""
    if st.get("type") == "rom" or st.get("rm") or st.get("hotplug") or st.get("tran") == "usb":
        return True
    return naam.startswith("mmcblk") and mmc_soort(naam) != "MMC"


def find(apparaten: list[dict], waar: str) -> tuple[dict | None, dict | None]:
    """(whole drive, filesystem) for a device (/dev/sdc1, also /dev/disk/by-uuid/...) or a mount point."""
    echt = os.path.realpath(waar) if waar.startswith("/dev/") else ""
    for st in apparaten:
        for a in _alle(st):
            pad = a.get("path") or f"/dev/{a.get('name')}"
            if waar.startswith("/dev/"):
                if waar == pad or echt == os.path.realpath(pad):
                    return st, a
            elif waar in _plekken_van(a):
                return st, a
    return None, None


def mounted_at(a: dict) -> list[str]:
    """Where this filesystem is open now: what lsblk says, and /proc/self/mountinfo (the source is its device)."""
    pad = a.get("path") or f"/dev/{a.get('name')}"
    uit = list(_plekken_van(a))
    for k in koppelingen():
        if k.bron.startswith("/dev/") and (k.bron == pad or os.path.realpath(k.bron) == os.path.realpath(pad)) \
                and k.plek not in uit:
            uit.append(k.plek)
    return uit


def games_refusal(st: dict, a: dict, line: GamesLine | None = None) -> str:
    """Why this filesystem (a raw lsblk entry 'a' on drive 'st') may not become a games drive; '' if it may. One of
    the reason words above. 'line': its games line in /etc/fstab, if it has one (then its /var/mnt mount point does
    not count as 'the system uses it', and that line does not count as 'in fstab for something else')."""
    uuid = str(a.get("uuid") or "").lower()
    if line is None and uuid:
        line = games_mounts().get(uuid)
    eigen = {line.mountpoint} if line is not None else set()
    if st.get("type") == "rom":
        return UNSUPPORTED
    if (st.get("kname") or st.get("name") or "") in stations_in_gebruik(behalve=eigen):
        return SYSTEM
    plekken_ = mounted_at(a)
    if any(systeem_plek(m) for x in _alle(st) for m in _plekken_van(x)) or any(systeem_plek(m) for m in plekken_):
        return SYSTEM
    if removable(st):
        return REMOVABLE
    fs = a.get("fstype") or ""
    if fs in SLOT_FS or a.get("type") == "crypt" or any(k.get("type") == "crypt" for k in a.get("children") or []):
        return ENCRYPTED
    if fs in NOT_LINUX_FS:
        return NOT_LINUX
    if fs in VERBORGEN_FS or str(a.get("parttype") or "").lower() in SYSTEM_TYPES:
        return SYSTEM
    if fs not in GAMES_FS or not uuid or a.get("type") not in ("part", "disk"):
        return UNSUPPORTED
    if a.get("type") == "part" and _is_boot_deel(a):
        return SYSTEM   # a small Linux part without a name of its own: a /boot
    if station_inhoud(st)[0] == "oud_systeem" and a is _hoofddeel(st):
        return OS
    for m in plekken_:
        if not (op_media_plek(m) or m in eigen):
            return SYSTEM   # open somewhere else: the system (or the administrator) uses it
        if windows_teken(m) or linux_teken(m):
            return OS
    sleutels = fstab_sleutels(skip={line.index} if line is not None else frozenset())
    if any(fstab_noemt(x, sleutels) for x in _alle(a)):
        return FSTAB
    return ""


def safe_name(label: str) -> str:
    """The folder name under /var/mnt from the drive's label: letters, digits, '.', '_' and '-' ('My Games!' ->
    'My-Games'); 'Games' when nothing is left."""
    naam = re.sub(r"[^A-Za-z0-9._-]+", "-", label.strip()).strip("-._")[:40].strip("-._")
    return naam or "Games"


# ===================================================================== the game launchers (as you, not root) ===

def _flatpak(*args: str, timeout: int = 30) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["flatpak", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def installed_launchers() -> list[str]:
    """The game launchers installed as Flatpak (system-wide or for you), in the order of LAUNCHERS."""
    p = _flatpak("list", "--app", "--columns=application")
    if p is None or p.returncode != 0:
        return []
    apps = set(p.stdout.split())
    return [app for app, _naam in LAUNCHERS if app in apps]


def override_commands(mountpoint: str, aan: bool, apps: list[str]) -> list[list[str]]:
    """The flatpak overrides that let these apps use the folder (aan) or not any more."""
    optie = f"--filesystem={mountpoint}" if aan else f"--nofilesystem={mountpoint}"
    return [["flatpak", "override", "--user", optie, app] for app in apps]


def grant(mountpoint: str, aan: bool = True) -> list[str]:
    """Let the installed game launchers use the folder (or take that back). Gives the names of those that worked."""
    gelukt = []
    namen = dict(LAUNCHERS)
    for opdracht in override_commands(mountpoint, aan, installed_launchers()):
        p = _flatpak(*opdracht[1:])
        if p is not None and p.returncode == 0:
            gelukt.append(namen.get(opdracht[-1], opdracht[-1]))
    return gelukt


def steam_running() -> bool:
    """Is the Steam Flatpak running now? Then its new access only applies after Steam > Exit and a new start."""
    p = _flatpak("ps", "--columns=application", timeout=10)
    return p is not None and p.returncode == 0 and STEAM in p.stdout.split()


def helper_mountpoint(uitvoer: str) -> str:
    """The mount point the helper printed ('OK /var/mnt/Games'); '' if it did not."""
    m = re.search(r"^OK (/\S.*)$", uitvoer, re.M)
    return m.group(1).strip() if m else ""


# ===================================================================== the words ===

def state_text() -> str:
    return t("Klaar voor games (gaat open bij het opstarten)", "Ready for games (opens at startup)")


def next_step_text(mountpoint: str) -> str:
    return t("In Steam: Instellingen > Opslag > Schijf toevoegen > kies {naam}.",
             "In Steam: Settings > Storage > Add drive > choose {naam}.").replace(
                 "{naam}", os.path.basename(mountpoint.rstrip("/")) or mountpoint)


def done_text(mountpoint: str, launchers: list[str], running: bool) -> str:
    """What to say after 'Use for games' worked."""
    delen = [t("Klaar: de schijf gaat voortaan open bij het opstarten, in {plek}.",
               "Done: the drive now opens at startup, at {plek}.").replace("{plek}", mountpoint)]
    if launchers:
        delen.append(t("Mag erbij: {namen}.", "Allowed to use it: {namen}.").replace("{namen}", ", ".join(launchers)))
    if running:
        delen.append(t("Steam draait nog: sluit Steam helemaal (Steam > Afsluiten) en start het opnieuw. De nieuwe "
                       "toegang geldt pas vanaf de volgende start.",
                       "Steam is still running: quit Steam fully (Steam > Exit) and start it again. The new access "
                       "applies from its next start."))
    delen.append(next_step_text(mountpoint))
    return " ".join(delen)


def use_question(naam: str) -> tuple[str, str, str]:
    """The question before 'Use for games': (title, text, yes)."""
    return (t("'{naam}' gebruiken voor games?", "Use '{naam}' for games?").replace("{naam}", naam),
            t("BugOS opent deze schijf voortaan bij elk opstarten (in /var/mnt), maakt de bovenste map van jou en laat "
              "Steam, Heroic en Lutris erbij. Wat er al op staat, blijft zoals het is. BugOS vraagt het "
              "beheerderswachtwoord.",
              "BugOS will open this drive at every startup (in /var/mnt), make its top folder yours and let Steam, "
              "Heroic and Lutris use it. What is already on it stays as it is. BugOS asks for the administrator "
              "password."),
            t("Gebruiken voor games", "Use for games"))


def stop_question() -> tuple[str, str, str]:
    """The question before 'Stop using for games': (title, text, yes)."""
    return (t("Niet meer gebruiken voor games?", "Stop using it for games?"),
            t("De schijf gaat dan niet meer vanzelf open bij het opstarten, en Steam, Heroic en Lutris kunnen er niet "
              "meer bij. Je games blijven op de schijf staan. Sluit Steam eerst helemaal (Steam > Afsluiten). BugOS "
              "vraagt het beheerderswachtwoord.",
              "The drive then no longer opens at startup, and Steam, Heroic and Lutris can no longer use it. Your "
              "games stay on the drive. Quit Steam fully first (Steam > Exit). BugOS asks for the administrator "
              "password."),
            t("Niet meer voor games", "Stop using for games"))


def stopped_text() -> str:
    return t("Klaar: de schijf is geen gameschijf meer. Je games staan er nog op.",
             "Done: the drive is no longer a games drive. Your games are still on it.")


def not_linux_text() -> str:
    return t("Steam-games hebben een Linux-schijfformaat nodig. Je kunt de schijf eerst wissen als Linux-schijf (dan "
             "is alles erop weg).",
             "Steam games need a Linux drive format; you can erase it as a Linux drive first (this deletes "
             "everything).")


def refusal_text(reden: str) -> str:
    """A reason from games_refusal (or a [token] in the helper's output) in plain words."""
    return {
        SYSTEM: t("BugOS gebruikt deze schijf zelf. Die kan geen gameschijf worden.",
                  "BugOS uses this drive itself. It cannot become a games drive."),
        REMOVABLE: t("Een USB-stick of externe schijf is er niet altijd, dus een gamebibliotheek daarop is geen goed "
                     "idee. Gebruik een schijf in de computer.",
                     "A USB stick or external drive is not always there, so a games library on it is a bad idea. Use "
                     "a drive inside the computer."),
        NOT_LINUX: not_linux_text(),
        ENCRYPTED: t("Een versleutelde schijf kan hier geen gameschijf worden.",
                     "An encrypted drive cannot become a games drive here."),
        FSTAB: t("Deze schijf staat al in /etc/fstab voor iets anders. BugOS laat dat zoals het is.",
                 "This drive is already in /etc/fstab for something else. BugOS leaves that as it is."),
        OS: t("Op deze schijf staat een systeem. Die wordt geen gameschijf.",
              "A system is on this drive. It does not become a games drive."),
        BUSY: t("De schijf is nog in gebruik. Sluit Steam eerst helemaal (Steam > Afsluiten) en probeer het opnieuw.",
                "The drive is still in use. Close Steam first (Steam > Exit) and try again."),
        NOT_OURS: t("Deze schijf staat met de hand in /etc/fstab, anders dan BugOS het doet. BugOS haalt die regel "
                    "niet weg: pas /etc/fstab zelf aan als je dat wilt.",
                    "This drive was put in /etc/fstab by hand, differently from how BugOS does it. BugOS does not "
                    "remove that line: change /etc/fstab yourself if you want to."),
    }.get(reden, t("Dat kan niet met deze schijf.", "That is not possible with this drive."))


def helper_refusal(uitvoer: str) -> str:
    """The reason word in the helper's output ('bugos-drive-games: [busy] ...'); '' if there is none."""
    m = re.search(r"\[([a-z-]+)\]", uitvoer)
    return m.group(1) if m else ""


def failed_text(uitvoer: str) -> str:
    """What to say when the helper did not work: its reason, the password, or 'nothing changed'."""
    reden = helper_refusal(uitvoer)
    if reden:
        return refusal_text(reden)
    if "dismissed" in uitvoer.lower() or "not authorized" in uitvoer.lower():   # pkexec: cancelled or not allowed
        return t("Er is niets veranderd: daarvoor is het beheerderswachtwoord nodig.",
                 "Nothing was changed: this needs the administrator password.")
    return t("Dat lukte niet: er is niets veranderd.", "That did not work: nothing was changed.")


__all__ = [
    "HELPER", "LAUNCHERS", "STEAM", "NOT_LINUX_FS", "removable", "find", "mounted_at", "games_refusal", "safe_name",
    "installed_launchers", "override_commands", "grant", "steam_running", "helper_mountpoint", "state_text",
    "next_step_text", "done_text", "use_question", "stop_question", "stopped_text", "not_linux_text", "refusal_text",
    "helper_refusal", "failed_text",
]
