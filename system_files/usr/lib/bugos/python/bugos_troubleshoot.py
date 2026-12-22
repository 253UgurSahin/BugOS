"""BugOS Troubleshoot: the checks behind Settings > Updates and system > Troubleshoot and `bugos-help --tekst`.

Like Windows 11 (Settings > System > Troubleshoot) and Fedora: every troubleshooter is one function that looks at the
real backend (NetworkManager, WirePlumber/PipeWire through pactl and wpctl, BlueZ, CUPS, rpm-ostree, systemd,
the journal, KWin) and returns an Uitslag: a short state ("Muted") and at most one fix ("Unmute"), sometimes a second
action. The Settings page (bugos_settings_troubleshoot.TroubleshootPage) and `bugos-help --tekst` show the same
results. Raw values (profiles, durations, exe paths, sizes) go to the journal (journalctl -t bugos-troubleshoot),
never on screen.

The checks moved here from bugos-help without new names (controle_internet ... controle_videokaart), so callers and
tests keep finding them; bugos-help imports them from here. No Qt in this module: `bugos-help --tekst` and the report
(bugos_report) run without a window.

Root: only through pkexec. Restarting CUPS (systemctl); clearing other users' print jobs and resuming a printer
(org.bugos.printers.clear-queue and .resume), "Don't wait for the network" (org.bugos.troubleshoot.waitonline) and
"Repair all apps" for the system installation (org.bugos.apps.repair), all through /usr/libexec/bugos-troubleshoot-root.

New functions have English names (CLAUDE.md); the troubleshooters that moved from bugos-help keep theirs (controle_*).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from bugos_base import bestaat, start, t
from bugos_base import draai as _draai

ROOT_HELPER = "/usr/libexec/bugos-troubleshoot-root"
OK, LET_OP, PROBLEEM, ONBEKEND = "ok", "let_op", "probleem", "onbekend"
CRASH_MESSAGE_ID = "fc2e22bc6ee647b6b90729ab34a250b1"   # systemd-coredump's journal entry (what coredumpctl lists)
STARTUP_SLOW_S = 60          # kernel + initrd + userspace; firmware and boot loader time is outside the OS
WAIT_ONLINE_SLOW_S = 15
STUCK_JOB_S = 10 * 60


def draai(*cmd: str, timeout: int = 20) -> tuple[int, str]:
    """Like draai from bugos_base, but the program speaks English (LC_ALL=C): we parse what it says, and "enabled"
    or "not running" read differently in Dutch or German."""
    return _draai("env", "LC_ALL=C", *cmd, timeout=timeout)


def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-troubleshoot). BUGOS_TROUBLESHOOT_LOG: a copy for the tests."""
    extra = os.environ.get("BUGOS_TROUBLESHOOT_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-troubleshoot", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never stops a check
        pass


class FixFailed(str):
    """What a fix returns when it did not work: the short sentence for the toast, shown in the error style."""


@dataclass
class Question:
    """What a fix returns when it has to ask first: the page asks (the button is `yes`), and then runs `run`."""

    title: str
    text: str
    yes: str
    run: Callable[[], object]


@dataclass
class Uitslag:
    """One troubleshooter's result. tekst: the short state ("Muted"). repareer/repareer_tekst: the one fix. acties:
    more actions [(label, callable)]. instelling: a Settings page key (with ':<arg>') the fix opens inside Settings.
    A fix may return a short sentence for a toast ("Freed 3.2 GB"), a FixFailed one when it did not work, or a
    Question. True (what start() gives) means that it only opened something. After any other answer the page says
    "Couldn't fix it." when the next check finds the same."""

    naam: str
    stand: str
    tekst: str
    repareer: Callable[[], object] | None = None
    repareer_tekst: str = ""
    icoon: str = ""
    acties: list = field(default_factory=list)
    instelling: str = ""
    sleutel: str = ""


def not_checked(naam: str) -> Uitslag:
    return Uitslag(naam, ONBEKEND, t("Kan niet controleren", "Couldn't check"))


# ---------------------------------------------------------------------------------------------- network ---

def is_online(connectiviteit: str, staat: str = "") -> bool:
    """Online for BugOS: NetworkManager says 'full', or it did not check ('unknown': the connectivity check is off
    or still running) while a connection is up. Only 'full' made Troubleshoot say 'Not connected' on a working
    network with the check turned off."""
    connectiviteit = connectiviteit.strip()
    return connectiviteit == "full" or (connectiviteit in ("unknown", "") and staat.strip().startswith("connected"))


def controle_internet() -> Uitslag:
    naam = t("Internet", "Internet")
    if not bestaat("nmcli"):
        return not_checked(naam)
    _, uit = draai("nmcli", "-t", "-f", "CONNECTIVITY", "general")
    stand = uit.strip()
    if stand == "full":
        return Uitslag(naam, OK, t("Verbonden", "Connected"))
    if stand == "portal":
        return Uitslag(naam, LET_OP, t("Aanmelden bij het netwerk vereist", "Network sign-in required"),
                       lambda: start("bugos-network-sign-in"), t("Aanmelden", "Sign in"))
    if stand == "limited":
        return Uitslag(naam, PROBLEEM, t("Geen internettoegang", "No internet access"),
                       herstart_netwerk, t("Opnieuw verbinden", "Reconnect"))
    # "unknown": NetworkManager did not look (yet), for example right after connecting or with the check off (U090).
    if stand in ("unknown", ""):
        staat = draai("nmcli", "-t", "-f", "STATE", "general")[1]
        if is_online(stand, staat):
            log(f"internet: connectivity '{stand or 'empty'}', state '{staat.strip()}': counted as connected")
            return Uitslag(naam, OK, t("Verbonden", "Connected"))
    # A PC without Wi-Fi (on a cable): not 'choose your Wi-Fi' (U174). Both go to BugOS's own Wi-Fi page (U334).
    _, apparaten = draai("nmcli", "-t", "-f", "TYPE", "device")
    if apparaten.strip() and "wifi" not in apparaten.split():
        return Uitslag(naam, PROBLEEM, t("Niet verbonden. Controleer de netwerkkabel.",
                                         "Not connected. Check the network cable."),
                       lambda: start("bugos-settings", "wifi"), t("Netwerk bekijken", "View network"),
                       instelling="wifi")
    return Uitslag(naam, PROBLEEM, t("Niet verbonden", "Not connected"),
                   lambda: start("bugos-settings", "wifi"), t("Wifi kiezen", "Choose Wi-Fi"), instelling="wifi")


def wacht_op_netwerk(seconden: int = 10) -> None:
    """nmcli turns the network on at once; the connection comes a few seconds later. Wait for it, or the next check
    says 'Not connected' too early (U091)."""
    if bestaat("nm-online"):
        draai("nm-online", "-q", "-t", str(seconden), timeout=seconden + 5)
        return
    eind = time.monotonic() + seconden
    while time.monotonic() < eind:
        stand = draai("nmcli", "networking", "connectivity", "check", timeout=10)[1].strip()
        staat = draai("nmcli", "-t", "-f", "STATE", "general")[1] if stand in ("unknown", "") else ""
        if is_online(stand, staat):
            return
        time.sleep(1)


def herstart_netwerk() -> None:
    draai("nmcli", "networking", "off", timeout=10)
    draai("nmcli", "networking", "on", timeout=10)
    wacht_op_netwerk()


def controle_wifi() -> Uitslag:
    naam = t("Wifi", "Wi-Fi")
    if not bestaat("nmcli"):
        return not_checked(naam)
    _, apparaten = draai("nmcli", "-t", "-f", "TYPE", "device")
    if "wifi" not in apparaten.split():
        return Uitslag(naam, OK, t("Geen wifi-adapter", "No Wi-Fi adapter"))
    _, radio = draai("nmcli", "-t", "-f", "WIFI", "radio")
    if radio.strip() != "enabled":
        return Uitslag(naam, PROBLEEM, t("Uit", "Off"),
                       lambda: (draai("rfkill", "unblock", "wifi"), draai("nmcli", "radio", "wifi", "on"),
                                wacht_op_netwerk()),
                       t("Aanzetten", "Turn on"))
    return Uitslag(naam, OK, t("Aan", "On"))


# -------------------------------------------------------------------------------------------- bluetooth ---

def controle_bluetooth() -> Uitslag:
    naam = "Bluetooth"
    if not bestaat("bluetoothctl"):
        return not_checked(naam)
    code, uit = draai("bluetoothctl", "show", timeout=5)
    if code != 0 or "Controller" not in uit:
        # Off through airplane mode or an Fn key: no 'Controller', but there is Bluetooth (U290).
        from bugos_config import bt_hardware   # through bugos_config, as its docstring asks (U297)
        if not bt_hardware():
            return Uitslag(naam, OK, t("Geen bluetooth-adapter", "No Bluetooth adapter"))
    elif "Powered: yes" in uit:
        return Uitslag(naam, OK, t("Aan", "On"))
    return Uitslag(naam, LET_OP, t("Uit", "Off"), bluetooth_aanzetten, t("Aanzetten", "Turn on"))


def bluetooth_aanzetten() -> None:
    """After 'rfkill unblock' the adapter comes back after a moment: wait, then power it on (U290)."""
    draai("rfkill", "unblock", "bluetooth")
    for _ in range(10):
        if "Controller" in draai("bluetoothctl", "show", timeout=3)[1]:
            break
        time.sleep(0.5)
    draai("bluetoothctl", "power", "on")


# ------------------------------------------------------------------------------------------------ sound ---

def controle_geluid() -> Uitslag:
    naam = t("Geluid", "Sound")
    if not bestaat("wpctl"):
        return not_checked(naam)
    code, uit = draai("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@", timeout=5)
    if code != 0:
        return Uitslag(naam, PROBLEEM, t("Geen uitvoerapparaat", "No output device"),
                       herstart_geluid, t("Geluid herstarten", "Restart audio"))
    if "MUTED" in uit:
        return Uitslag(naam, PROBLEEM, t("Gedempt", "Muted"),
                       lambda: draai("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"),
                       t("Dempen opheffen", "Unmute"))
    try:
        volume = float(uit.split()[1])
    except (IndexError, ValueError):
        volume = 1.0
    if volume < 0.1:
        return Uitslag(naam, LET_OP, t("Volume erg laag", "Volume very low"),
                       lambda: draai("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "0.5"), t("Harder", "Turn up"))
    return Uitslag(naam, OK, t("Werkt", "Working"))


def herstart_geluid() -> None:
    """The devices come back a moment after the restart: wait for one, or the next check looks too early."""
    draai("systemctl", "--user", "restart", "wireplumber", "pipewire", "pipewire-pulse", timeout=20)
    for _ in range(10):
        if draai("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@", timeout=5)[0] == 0:
            return
        time.sleep(0.5)


def _pactl_json(*args: str) -> list:
    """pactl -f json list <what>: a list of objects ([] when pactl or the sound server is not there)."""
    code, uit = draai("pactl", "-f", "json", *args, timeout=5)
    if code != 0:
        return []
    try:
        data = json.loads(uit)
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def _named(value) -> dict:
    """pactl's JSON keeps profiles and ports as {name: {...}}; accept a list of {'name': ...} too."""
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if isinstance(v, dict)}
    if isinstance(value, list):
        return {v["name"]: v for v in value if isinstance(v, dict) and "name" in v}
    return {}


def hdmi_choice(kaart: dict) -> tuple[str, str] | None:
    """The HDMI/DisplayPort output profile of this card whose port has something plugged in ('available'): (profile,
    port), the highest priority first. Only the port that is really connected, so on a GPU with four outputs the one
    with the monitor is picked, not the first one."""
    profielen = _named(kaart.get("profiles"))
    beste: tuple[int, str, str] | None = None
    for poort_naam, poort in _named(kaart.get("ports")).items():
        if "hdmi" not in poort_naam.lower() or poort.get("availability") != "available":
            continue
        for profiel in poort.get("profiles") or []:
            info = profielen.get(profiel, {})
            if not profiel.startswith("output:hdmi") or "+input" in profiel or info.get("available") is False:
                continue
            prio = int(info.get("priority") or 0)
            if beste is None or prio > beste[0]:
                beste = (prio, profiel, poort_naam)
    return (beste[1], beste[2]) if beste else None


def _gekozen_standaard() -> str:
    """The sink you picked before, as WirePlumber keeps it (default.configured.audio.sink)."""
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "wireplumber" / "default-nodes"
    try:
        for regel in state.read_text(encoding="utf-8", errors="replace").splitlines():
            if regel.startswith("default.configured.audio.sink="):
                return regel.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def check_sound_output() -> Uitslag:
    """Sound output: a monitor or TV with speakers on HDMI/DisplayPort while that output is switched off (the card's
    profile is 'off' or analog) and there is no other sound output, or you chose HDMI before."""
    naam = t("Geluidsuitvoer", "Sound output")
    if not bestaat("pactl"):
        return not_checked(naam)
    kaarten = _pactl_json("list", "cards")
    standaard = draai("pactl", "get-default-sink", timeout=5)[1].strip()
    gekozen = _gekozen_standaard()
    geen_uitvoer = standaard in ("", "auto_null") or "dummy" in standaard
    for kaart in kaarten:
        keuze = hdmi_choice(kaart)
        actief = str(kaart.get("active_profile") or "")
        if keuze is None or "hdmi" in actief:
            continue
        hdmi_gekozen = "hdmi" in gekozen and "hdmi" not in standaard
        if not (geen_uitvoer or hdmi_gekozen):
            continue
        kaart_naam = str(kaart.get("name", ""))
        log(f"sound output: {kaart_naam} has {keuze[0]} on {keuze[1]} (port available), active profile '{actief}', "
            f"default sink '{standaard}', chosen before '{gekozen}'")
        return Uitslag(naam, PROBLEEM, t("HDMI-geluid staat uit", "HDMI audio is off"),
                       lambda k=kaart_naam, p=keuze[0]: use_hdmi_audio(k, p), t("HDMI-geluid gebruiken", "Use HDMI audio"))
    return Uitslag(naam, OK, t("Werkt", "Working"))


def use_hdmi_audio(kaart: str, profiel: str) -> None:
    """Switch the card to its HDMI profile and make its sink the default (WirePlumber remembers it)."""
    draai("pactl", "set-card-profile", kaart, profiel, timeout=10)
    voorvoegsel = "alsa_output." + kaart.removeprefix("alsa_card.")
    for _ in range(10):
        sinks = [s.get("name", "") for s in _pactl_json("list", "sinks")]
        sink = next((s for s in sinks if s.startswith(voorvoegsel) and "hdmi" in s), "")
        if sink:
            draai("pactl", "set-default-sink", sink, timeout=5)
            log(f"sound output: {kaart} -> {profiel}, default sink {sink}")
            return
        time.sleep(0.3)
    log(f"sound output: {kaart} -> {profiel}, no HDMI sink appeared", warning=True)


def check_bluetooth_audio() -> Uitslag:
    """Bluetooth audio: headphones stuck in the headset profile (HFP: phone quality, mono) while no app records."""
    naam = t("Bluetooth-audio", "Bluetooth audio")
    if not bestaat("pactl"):
        return not_checked(naam)
    kaarten = [k for k in _pactl_json("list", "cards") if str(k.get("name", "")).startswith("bluez_card.")]
    if not kaarten:
        return Uitslag(naam, OK, t("Geen apparaat verbonden", "No device connected"))
    for kaart in kaarten:
        actief = str(kaart.get("active_profile") or "")
        if not actief.startswith(("headset-head-unit", "handsfree")):
            continue
        if _pactl_json("list", "source-outputs"):
            return Uitslag(naam, OK, t("Headsetmodus (in gesprek)", "Headset mode (in a call)"))
        a2dp = sorted(((int(v.get("priority") or 0), k) for k, v in _named(kaart.get("profiles")).items()
                       if k.startswith("a2dp-sink") and v.get("available") is not False), reverse=True)
        if bestaat("wpctl"):
            log(f"bluetooth audio: autoswitch {draai('wpctl', 'settings', 'bluetooth.autoswitch-to-headset-profile', timeout=5)[1].strip()!r}")
        log(f"bluetooth audio: {kaart.get('name')} on '{actief}' with no capture stream; A2DP profiles {[p for _, p in a2dp]}")
        if not a2dp:
            return Uitslag(naam, LET_OP, t("Headsetmodus (lage kwaliteit)", "Headset mode (low quality)"))
        return Uitslag(naam, LET_OP, t("Headsetmodus (lage kwaliteit)", "Headset mode (low quality)"),
                       lambda k=str(kaart.get("name")), p=a2dp[0][1]: draai("pactl", "set-card-profile", k, p, timeout=10),
                       t("Hoge kwaliteit", "Switch to high quality"))
    return Uitslag(naam, OK, t("Hoge kwaliteit", "High quality"))


# ------------------------------------------------------------------------------------------------ print ---

_DATUMS = ("%a %b %d %H:%M:%S %Y", "%a %d %b %Y %I:%M:%S %p", "%a %d %b %Y %H:%M:%S", "%c")


def _job_tijd(tekst: str) -> float | None:
    """The time of a job in 'lpstat -o' (C locale: 'Tue Dec 15 10:00:00 2026'; a time zone word is ignored)."""
    woorden = tekst.split()
    for n in (len(woorden), len(woorden) - 1):
        kandidaat = " ".join(woorden[:n])
        for fmt in _DATUMS:
            try:
                return time.mktime(time.strptime(kandidaat, fmt))
            except (ValueError, OverflowError):
                continue
    return None


def job_ages(lpstat_o: str, nu: float | None = None) -> dict[str, float]:
    """Printer -> age in seconds of its oldest job, from 'lpstat -o' ('HP_LaserJet-12 bugie 1024 <date>')."""
    nu = time.time() if nu is None else nu
    leeftijd: dict[str, float] = {}
    for regel in lpstat_o.splitlines():
        m = re.match(r"^(\S+)-(\d+)\s+\S+\s+\d+\s+(.+)$", regel.strip())
        if not m:
            continue
        tijd = _job_tijd(m.group(3))
        if tijd is not None:
            leeftijd[m.group(1)] = max(leeftijd.get(m.group(1), 0.0), nu - tijd)
    return leeftijd


def printer_states(lpstat_p: str) -> dict[str, str]:
    """Printer -> 'idle', 'printing' or 'disabled' from 'lpstat -p'."""
    staten = {}
    for regel in lpstat_p.splitlines():
        m = re.match(r"^printer (\S+) (.*)$", regel.strip())
        if not m:
            continue
        rest = m.group(2)
        staten[m.group(1)] = "disabled" if "disabled" in rest else "printing" if "printing" in rest else "idle"
    return staten


def controle_printer() -> Uitslag:
    naam = t("Printer", "Printer")
    if not bestaat("lpstat"):
        return not_checked(naam)
    code, uit = draai("lpstat", "-r", timeout=5)
    if code != 0 or "not running" in uit:
        return Uitslag(naam, LET_OP, t("Afdrukservice draait niet", "Print service isn't running"),
                       start_print_service, t("Service starten", "Start service"))
    # Printers? lpstat -e gives only their names (empty without one). Without a printer lpstat -p says "No destinations
    # added." (in the computer's language), and that is not a printer (B003).
    _, namen = draai("lpstat", "-e", timeout=5)
    _, printers = draai("lpstat", "-p", timeout=5)
    if not namen.strip():
        return Uitslag(naam, OK, t("Geen printers", "No printers"),
                       lambda: start("bugos-settings", "printers"), t("Printer toevoegen", "Add printer"),
                       instelling="printers")
    staten = printer_states(printers)
    jobs = job_ages(draai("lpstat", "-o", timeout=5)[1])
    vast = sorted(p for p, s in jobs.items() if s > STUCK_JOB_S and staten.get(p) in ("printing", "disabled"))
    if vast:
        log(f"printing: stuck queue on {', '.join(vast)} (oldest job {max(jobs[p] for p in vast) / 60:.0f} min, "
            f"states {staten})")
        return Uitslag(naam, PROBLEEM, t("Afdrukwachtrij vastgelopen", "Print queue is stuck"),
                       lambda: clear_print_queue(vast, [p for p in vast if staten.get(p) == "disabled"]),
                       t("Wachtrij wissen", "Clear print queue"))
    gepauzeerd = sorted(p for p, s in staten.items() if s == "disabled")
    if gepauzeerd:
        return Uitslag(naam, LET_OP, t("Printer gepauzeerd", "Printer paused"),
                       lambda: resume_printers(gepauzeerd), t("Hervatten", "Resume"))
    return Uitslag(naam, OK, t("Klaar", "Ready"))


def start_print_service() -> FixFailed | None:
    """Wait until the password is entered and the service runs; then the page looks again (U177)."""
    code, uit = draai("pkexec", "/usr/bin/systemctl", "restart", "cups", timeout=120)
    log(f"printing: restart cups: exit {code} {' '.join(uit.split())[-300:]}", warning=code != 0)
    return FixFailed(t("Kan de afdrukservice niet starten.", "Couldn't start the print service.")) if code != 0 else None


def clear_print_queue(printers: list[str], resume: list[str]) -> FixFailed | None:
    """Cancel every job: your own without a password; when other users' jobs are left, all of it in one call of the
    root helper (org.bugos.printers.clear-queue), which also resumes a queue that stopped. Otherwise resume the
    stopped ones (org.bugos.printers.resume)."""
    left = []
    for p in printers:
        code, uit = draai("cancel", "-a", p, timeout=20)
        if draai("lpstat", "-o", p, timeout=5)[1].strip():
            left.append(p)
        else:
            log(f"printing: cleared the queue of {p}")
        if code != 0:
            log(f"printing: cancel -a {p} exit {code}: {' '.join(uit.split())[-200:]}")
    if left:
        code, uit = draai("pkexec", ROOT_HELPER, "printer-clear", *left, timeout=180)
        log(f"printing: printer-clear {' '.join(left)}: exit {code} {' '.join(uit.split())[-300:]}", warning=code != 0)
        if code != 0:
            return FixFailed(t("Kan de afdrukwachtrij niet wissen.", "Couldn't clear the print queue."))
    rest = [p for p in resume if p not in left]
    return resume_printers(rest) if rest else None


def resume_printers(printers: list[str]) -> FixFailed | None:
    """Resume paused printers: one call of the root helper for all of them (org.bugos.printers.resume)."""
    code, uit = draai("pkexec", ROOT_HELPER, "printer-resume", *printers, timeout=180)
    log(f"printing: printer-resume {' '.join(printers)}: exit {code} {' '.join(uit.split())[-300:]}",
        warning=code != 0)
    if code != 0:
        return FixFailed(t("Kan de printer niet hervatten.", "Couldn't resume the printer."))
    return None


# ---------------------------------------------------------------------------------------------- storage ---

def _gb(vrij_gb: float, tekst: str, nl: str, decimalen: int = 1) -> str:
    """'{gb}' in tekst as a number; a decimal comma in Dutch, as everywhere in BugOS (U237)."""
    getal = f"{vrij_gb:.{decimalen}f}"
    if tekst == nl:
        getal = getal.replace(".", ",")
    return tekst.format(gb=getal)


def controle_opslag() -> Uitslag:
    naam = t("Opslag", "Storage")
    try:
        gebruik = shutil.disk_usage(str(Path.home()))
    except OSError:
        return not_checked(naam)
    # D-13: GB of 1000 MB, as Files (mooie_maat in bugos_drives) and the box of a drive; both count the space you may
    # use (statvfs f_bavail).
    vrij_gb = gebruik.free / 1000**3
    # Files > This PC, with its list 'What takes up the most space' (not KDE's Filelight, U291).
    kijken = lambda: start("bugos-files", "computer:/ruimte")   # noqa: E731
    vrijmaken = [(t("Ruimte vrijmaken", "Free up space"), free_up_space)]
    if vrij_gb < 2 or gebruik.free / gebruik.total < 0.03:
        nl = "Bijna vol: nog {gb} GB vrij"
        return Uitslag(naam, PROBLEEM, _gb(vrij_gb, t(nl, "Almost full: {gb} GB free"), nl), kijken,
                       t("Laat zien wat ruimte inneemt", "Show what takes up space"), acties=vrijmaken)
    if vrij_gb < 10:
        nl = "Weinig ruimte: nog {gb} GB vrij"
        return Uitslag(naam, LET_OP, _gb(vrij_gb, t(nl, "Low on space: {gb} GB free"), nl), kijken,
                       t("Laat zien wat ruimte inneemt", "Show what takes up space"), acties=vrijmaken)
    nl = "{gb} GB vrij"
    return Uitslag(naam, OK, _gb(vrij_gb, t(nl, "{gb} GB free"), nl, 0))


def _map_grootte(pad: Path) -> int:
    totaal = 0
    for wortel, _mappen, bestanden in os.walk(pad):
        for b in bestanden:
            try:
                totaal += os.lstat(os.path.join(wortel, b)).st_size
            except OSError:
                pass
    return totaal


def _size(item: Path) -> int:
    """What a file or folder takes; 0 when it is not there."""
    if item.is_dir() and not item.is_symlink():
        return _map_grootte(item)
    return item.lstat().st_size if os.path.lexists(item) else 0


def old_trash(dagen: int = 30, nu: float | None = None) -> list[tuple[Path, Path]]:
    """(the item, its .trashinfo) of what has been in the Trash longer than `dagen` days (by its DeletionDate)."""
    nu = time.time() if nu is None else nu
    bak = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash"
    uit = []
    for info in sorted((bak / "info").glob("*.trashinfo")):
        try:
            datum = next((r.split("=", 1)[1].strip() for r in info.read_text(errors="replace").splitlines()
                          if r.startswith("DeletionDate=")), "")
            wanneer = time.mktime(time.strptime(datum[:19], "%Y-%m-%dT%H:%M:%S"))
        except (OSError, ValueError, StopIteration):
            continue
        if nu - wanneer >= dagen * 86400:
            uit.append((bak / "files" / info.name[: -len(".trashinfo")], info))
    return uit


def empty_old_trash() -> tuple[int, int, int]:
    """Delete old_trash() for good, as Files does it (never what is on a drive that is open in a folder). (items gone,
    bytes that are really gone, items that could not be deleted)."""
    from bugos_files_acties import delete_tree, open_places
    items = freed = failed = 0
    places = open_places()
    for item, info in old_trash():
        size = _size(item)
        try:
            if item.is_dir() and not item.is_symlink():
                delete_tree(item, places)
            else:
                item.unlink(missing_ok=True)
            info.unlink(missing_ok=True)
            items += 1
        except OSError as e:
            failed += 1
            log(f"storage: could not delete a trash item: {e}", warning=True)
        freed += max(0, size - _size(item))
    return items, freed, failed


def free_up_space() -> Question:
    """Free up space: first the question, because what is in the Trash goes for good."""
    from bugos_drives import mooie_maat
    old = [item for item, _info in old_trash()]
    if old:
        text = t("Dit verwijdert ongebruikte app-onderdelen, tijdelijke bestanden en bestanden die langer dan 30 dagen in "
                 "de prullenbak liggen ({}).",
                 "This deletes unused app parts, temporary files, and files that have been in the Trash for more than "
                 "30 days ({}).").format(mooie_maat(sum(_size(item) for item in old)))
    else:
        text = t("Dit verwijdert ongebruikte app-onderdelen en tijdelijke bestanden.",
                 "This deletes unused app parts and temporary files.")
    return Question(t("Ruimte vrijmaken?", "Free up space?"), text, t("Ruimte vrijmaken", "Free up space"), _free_up)


def _free_up() -> str:
    """Trash items older than 30 days, unused Flatpak runtimes (yours, and the system's through flatpak's own polkit),
    the thumbnail cache. Returns 'Freed 3.2 GB'."""
    from bugos_drives import mooie_maat
    try:
        voor = shutil.disk_usage(str(Path.home())).free
    except OSError:
        voor = 0
    items, bak, failed = empty_old_trash()
    duimnagels = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "thumbnails"
    duim = _size(duimnagels)
    if duim:
        shutil.rmtree(duimnagels, ignore_errors=True)
        duim -= _size(duimnagels)
    flatpak = []
    if bestaat("flatpak"):
        for waar in ("--user", "--system"):
            code, uit = draai("flatpak", "uninstall", "--unused", "-y", waar, timeout=900)
            flatpak.append(f"{waar} exit {code}: {' '.join(uit.split())[-300:]}")
    try:
        na = shutil.disk_usage(str(Path.home())).free
    except OSError:
        na = voor
    vrij = max(0, na - voor, bak + duim)
    log(f"storage: freed {vrij} bytes (trash: {items} items, {bak} bytes, {failed} not deleted; "
        f"thumbnails {duim} bytes; flatpak unused: {'; '.join(flatpak)})")
    gelukt = t("{} vrijgemaakt", "Freed {}").format(mooie_maat(vrij))
    if failed:
        rest = t("Niet alles in de prullenbak kon worden verwijderd.", "Some files in the Trash couldn't be deleted.")
        return FixFailed(f"{gelukt}. {rest}" if vrij else rest)
    return gelukt


# ---------------------------------------------------------------------------------------------- updates ---

def controle_updates() -> Uitslag:
    naam = t("Updates", "Updates")
    if not bestaat("rpm-ostree"):
        return not_checked(naam)
    code, uit = draai("rpm-ostree", "status", "--json", timeout=15)
    if code != 0:
        return not_checked(naam)
    try:
        deploys = json.loads(uit).get("deployments", [])
    except ValueError:
        deploys = []
    # Only a newer version on top is an update: after "back to the previous version" the old one is there.
    nu = next((d.get("timestamp") or 0 for d in deploys if d.get("booted")), 0)
    if deploys and not deploys[0].get("booted", True) and (deploys[0].get("timestamp") or 0) > nu:
        return Uitslag(naam, LET_OP, t("Herstart om de update af te ronden", "Restart to finish the update"),
                       # gdbus is always there (qdbus6 does not exist on Fedora 44).
                       lambda: start("gdbus", "call", "--session", "--dest", "org.kde.LogoutPrompt", "--object-path",
                                     "/LogoutPrompt", "--method", "org.kde.LogoutPrompt.promptReboot"),
                       t("Nu herstarten", "Restart now"))
    # Troubleshoot does not look online: say only what it knows (U092). With manual updates: Settings > Updates (U100).
    # --kort: the one word auto/hand (the sentence is for people in a terminal, A-15).
    modus = draai("bugos-updates", "status", "--kort", timeout=5)[1].strip() if bestaat("bugos-updates") else "auto"
    if modus == "hand":
        return Uitslag(naam, OK, t("Geen herstart nodig", "No restart needed"),
                       lambda: start("bugos-settings", "updates"), t("Naar Updates", "Go to Updates"),
                       instelling="updates")
    return Uitslag(naam, OK, t("Geen herstart nodig", "No restart needed"))


# ---------------------------------------------------------------------------------------------- startup ---

def seconden(tekst: str) -> float:
    """'1min 15.234s' / '850ms' / '2h 3min' -> seconds."""
    eenheden = {"h": 3600.0, "min": 60.0, "s": 1.0, "ms": 0.001, "us": 0.000001, "µs": 0.000001}
    return sum(float(g) * eenheden[e] for g, e in re.findall(r"(\d+(?:\.\d+)?)(min|ms|us|µs|h|s)\b", tekst))


def startup_times(analyze_time: str) -> dict[str, float]:
    """'Startup finished in 7.1s (firmware) + ... + 20.3s (userspace) = 36.2s' -> {'firmware': 7.1, ..., 'total': 36.2}."""
    regel = next((r for r in analyze_time.splitlines() if "Startup finished in" in r), "")
    if not regel:
        return {}
    voor, _, totaal = regel.partition(" = ")
    delen = {label: seconden(duur) for duur, label in re.findall(r"([\d.hminuµs ]+?)\s*\((\w+)\)", voor)}
    delen["total"] = seconden(totaal)
    return delen


def blame(uitvoer: str) -> list[tuple[float, str]]:
    """'systemd-analyze blame' -> [(seconds, unit)], slowest first."""
    rijen = []
    for regel in uitvoer.splitlines():
        woorden = regel.split()
        if len(woorden) >= 2 and "." in woorden[-1]:
            rijen.append((seconden(" ".join(woorden[:-1])), woorden[-1]))
    return sorted(rijen, reverse=True)


def network_mounts() -> list[str]:
    """Network mounts that startup waits for; with one, waiting for the network stays. The same function decides
    in the root helper (bugos_network_mounts: fstab, what is mounted now, units an administrator added; not
    list-dependencies, which always lists systemd-container's var-lib-machines.mount)."""
    import bugos_network_mounts
    return bugos_network_mounts.network_mounts()


def check_startup() -> Uitslag:
    naam = t("Opstarten", "Startup")
    if not bestaat("systemd-analyze"):
        return not_checked(naam)
    code, uit = draai("systemd-analyze", "time", timeout=15)
    tijden = startup_times(uit) if code == 0 else {}
    if not tijden:
        return not_checked(naam)
    os_tijd = sum(tijden.get(k, 0.0) for k in ("kernel", "initrd", "userspace")) or tijden["total"]
    traag = blame(draai("systemd-analyze", "blame", "--no-pager", timeout=15)[1])
    keten = draai("systemd-analyze", "critical-chain", "--no-pager", timeout=15)[1]
    log(f"startup: {', '.join(f'{k} {v:.1f}s' for k, v in tijden.items())}; slowest: "
        + ", ".join(f"{u} {s:.1f}s" for s, u in traag[:5]))
    log("startup: critical chain: " + " | ".join(r.strip() for r in keten.splitlines()[2:12] if r.strip()))
    acties = []
    wacht = next((s for s, u in traag if u == "NetworkManager-wait-online.service"), 0.0)
    if wacht > WAIT_ONLINE_SLOW_S:
        mounts = network_mounts()
        log(f"startup: NetworkManager-wait-online.service took {wacht:.1f}s; network mounts: {mounts or 'none'}")
        if not mounts and draai("systemctl", "is-enabled", "NetworkManager-wait-online.service", timeout=5)[1].strip() == "enabled":
            acties.append((t("Niet wachten op het netwerk", "Don't wait for the network"), stop_waiting_for_network))
    if os_tijd > STARTUP_SLOW_S:
        return Uitslag(naam, LET_OP, t("Trage start", "Slow startup"),
                       lambda: start("bugos-settings", "opstarten"), t("Opstart-apps", "Startup apps"),
                       acties=acties, instelling="opstarten")
    return Uitslag(naam, OK, t("Normaal", "Normal"), acties=acties)


def stop_waiting_for_network() -> str:
    code, uit = draai("pkexec", ROOT_HELPER, "waitonline-off", timeout=120)
    if code != 0:
        log(f"startup: waitonline-off failed ({code}): {uit.strip()[-300:]}", warning=True)
        return FixFailed(t("Kan de instelling niet wijzigen.", "Couldn't change the setting."))
    return t("De volgende start wacht niet op het netwerk.", "The next startup won't wait for the network.")


# ------------------------------------------------------------------------------------------------- apps ---

def crashes(journal_json: str, uid: int) -> list:
    """The coredump entries of this user (journalctl -o json lines) as bugos_crash.Crash objects."""
    import bugos_crash
    uit = []
    for regel in journal_json.splitlines():
        c = bugos_crash.parse_entry(regel)
        if c is not None and c.uid == uid:
            uit.append(c)
    return uit


def _app_van(c):
    """(key, name, desktop id) of the app a crash belongs to, or None for a part of the desktop or a helper."""
    import bugos_crash
    exe = os.path.basename(c.exe) or c.comm
    if exe in bugos_crash.QUIET_EXES or c.comm in bugos_crash.QUIET_EXES:
        return None
    desktop_id = bugos_crash.desktop_id_from_unit(c.unit or c.cgroup)
    app = bugos_crash.find_desktop(desktop_id) if desktop_id else None
    if app is None:
        app = bugos_crash.find_app_by_exe(c)
    if app is None:
        return None
    return app.desktop_id, app.name, app.desktop_id


def check_apps() -> Uitslag:
    """Apps: the same app crashed two or more times in the last 24 hours (systemd-coredump's journal entries, the
    ones coredumpctl lists). Repair opens Settings > My apps > that app > Advanced options."""
    naam = t("Apps", "Apps")
    repareer_alles = [(t("Alle apps repareren", "Repair all apps"), repair_all_apps)]
    if not bestaat("journalctl"):
        return not_checked(naam)
    code, uit = draai("journalctl", "--no-pager", "-o", "json", "--since=-24h", f"MESSAGE_ID={CRASH_MESSAGE_ID}",
                      f"COREDUMP_UID={os.getuid()}", timeout=20)
    per_app: dict[str, list] = {}
    namen: dict[str, tuple[str, str]] = {}
    for c in crashes(uit if code == 0 else "", os.getuid()):
        app = _app_van(c)
        if app is None:
            log(f"apps: crash of {c.exe or c.comm} ({c.signal}) is not an app")
            continue
        per_app.setdefault(app[0], []).append(c)
        namen[app[0]] = (app[1], app[2])
    herhaald = sorted(((len(v), k) for k, v in per_app.items() if len(v) >= 2), reverse=True)
    for n, k in herhaald:
        log(f"apps: {k} crashed {n} times in 24 h ({', '.join(sorted({c.signal for c in per_app[k]}))})")
    if not herhaald:
        return Uitslag(naam, OK, t("Geen crashes", "No crashes"), acties=repareer_alles)
    app_naam, desktop_id = namen[herhaald[0][1]]
    from bugos_store_request import APP_ID
    if APP_ID.match(desktop_id) and any((d / desktop_id).is_dir() for d in flatpak_app_dirs()):
        return Uitslag(naam, LET_OP, t("{} crasht steeds", "{} keeps crashing").format(app_naam),
                       lambda: start("bugos-settings", "mijnapps"), t("Repareren", "Repair"),
                       acties=repareer_alles, instelling=f"mijnapps:{desktop_id}")
    return Uitslag(naam, LET_OP, t("{} crasht steeds", "{} keeps crashing").format(app_naam), acties=repareer_alles)


def flatpak_app_dirs() -> list[Path]:
    """Where Flatpak keeps installed apps: the system installation and yours (BUGOS_FLATPAK_APPS: for the tests)."""
    if os.environ.get("BUGOS_FLATPAK_APPS"):
        return [Path(p) for p in os.environ["BUGOS_FLATPAK_APPS"].split(":") if p]
    return [Path("/var/lib/flatpak/app"), Path.home() / ".local/share/flatpak/app"]


def repair_all_apps() -> str:
    """Repair all apps: 'flatpak repair --user' as you, and the system installation as root (org.bugos.apps.repair).
    The output goes to the journal."""
    gelukt = True
    if bestaat("flatpak"):
        code, uit = draai("flatpak", "repair", "--user", timeout=1800)
        log(f"apps: flatpak repair --user exit {code}: {' '.join(uit.split())[-600:]}", warning=code != 0)
        gelukt = code == 0
    code, uit = draai("pkexec", ROOT_HELPER, "repair-apps", timeout=1800)
    log(f"apps: repair-apps exit {code}: {' '.join(uit.split())[-600:]}", warning=code != 0)
    gelukt = gelukt and code == 0
    return t("Apps gerepareerd.", "Apps repaired.") if gelukt else FixFailed(t("Kan niet alle apps repareren.",
                                                                               "Couldn't repair all apps."))


# --------------------------------------------------------------------------------------------- scaling ---

def check_app_scaling() -> Uitslag:
    """App scaling: a scale other than 100 % while KWin scales X11 apps up itself (XwaylandClientsScale=false) and an
    X11 app runs: those apps are blurry."""
    naam = t("Schaal van apps", "App scaling")
    if not bestaat("kscreen-doctor"):
        return not_checked(naam)
    code, uit = draai("kscreen-doctor", "-j", timeout=10)
    try:
        outputs = json.loads(uit).get("outputs", []) if code == 0 else []
    except (ValueError, AttributeError):
        outputs = []
    schalen = [float(o.get("scale") or 1) for o in outputs if o.get("enabled", True) and o.get("connected", True)]
    if not any(abs(s - 1) > 0.01 for s in schalen):
        return Uitslag(naam, OK, t("Scherp", "Sharp"))
    from bugos_app_scaling import apps_scale_themselves
    sharp = apps_scale_themselves()
    x11 = draai("pgrep", "-x", "Xwayland", timeout=5)[0] == 0
    log(f"app scaling: scales {schalen}, XwaylandClientsScale={'true' if sharp else 'false'}, Xwayland running: {x11}")
    if not sharp and x11:
        return Uitslag(naam, LET_OP, t("Sommige apps kunnen wazig zijn", "Some apps may look blurry"),
                       fix_app_scaling, t("Schaal herstellen", "Fix scaling"))
    return Uitslag(naam, OK, t("Scherp", "Sharp"))


def fix_app_scaling() -> str | None:
    """X11 apps scale themselves again (sharp), as Plasma's default: 'Fix scaling for apps' in Settings > Display on."""
    from bugos_app_scaling import set_apps_scale_themselves
    return None if set_apps_scale_themselves(True) else FixFailed(t("Kan de instelling niet wijzigen.",
                                                                    "Couldn't change the setting."))


# ------------------------------------------------------------------------------------------------ sleep ---

def check_sleep() -> Uitslag:
    """Sleep: the history the system-sleep hook writes (bugos_sleep, /var/lib/bugos/sleep-history.json), with the
    same verdict as the line on Settings > Power: a failed, shallow or draining sleep among the last three."""
    import bugos_sleep
    naam = t("Slaapstand", "Sleep")
    history = bugos_sleep.read_history()
    found = bugos_sleep.problem(history)
    if not found:
        return Uitslag(naam, OK, t("Normaal", "Normal"))
    kind, last, entry = found
    log("sleep: " + "; ".join(bugos_sleep.log_line(e) for e in reversed(history[-bugos_sleep.RECENT:])), warning=True)
    if kind == "failed":
        tekst = t("Werkte de vorige keer niet", "Didn't work last time") if last else \
            t("Werkte onlangs niet", "Didn't work recently")
    elif kind == "drain" or entry.get("battery"):
        tekst = t("Batterij liep leeg tijdens slaapstand", "Battery drained during sleep")
    else:
        tekst = t("Bereikte geen laag verbruik", "Didn't reach low power")
    return Uitslag(naam, LET_OP, tekst, lambda: start("bugos-settings", "energie"),
                   t("Energie-instellingen", "Power settings"), instelling="energie")


# -------------------------------------------------------------------------------------- graphics card ---

def gpu_reset_all() -> str | None:
    """Graphics card tuning back to the driver defaults (bugos-gpu-root asks for the password through polkit)."""
    import bugos_gpu
    code, uit = draai("pkexec", bugos_gpu.HELPER, "reset", "all", timeout=300)
    log(f"graphics card: reset all: exit {code} {' '.join(uit.split())[-300:]}", warning=code != 0)
    if code == 4:   # Nvidia, and LACT did not do it
        return t("De videokaart wordt teruggezet na opnieuw opstarten.", "The graphics card resets after a restart.")
    return FixFailed(t("Kon de instellingen niet terugzetten.", "Couldn't reset the settings.")) if code != 0 else None


def controle_videokaart() -> Uitslag:
    """Graphics card tuning (Settings > Apps and gaming > Graphics card): custom values, or a reset after a crash."""
    import bugos_gpu
    naam = t("Videokaart", "Graphics card")
    if bugos_gpu.reset_notice():
        return Uitslag(naam, PROBLEEM, t("Instellingen teruggezet na een crash", "Settings were reset after a crash"),
                       lambda: start("bugos-settings", "graphics-card"), t("Instellingen openen", "Open Settings"),
                       instelling="graphics-card")
    if bugos_gpu.tuned():
        return Uitslag(naam, OK, t("Eigen instellingen", "Custom settings"), gpu_reset_all,
                       t("Standaard terugzetten", "Reset to default"))
    # Nvidia: LACT could not load the driver's NVML (libnvidia-ml.so.1) when Settings asked for the card's limits.
    # The cause is in the journal (journalctl -t bugos-gpu -t lactd) and the report.
    if any(not info.available and info.reason == "nvml" for info in bugos_gpu.nvml_cache().values()):
        return Uitslag(naam, LET_OP, t("Afstellen kan niet: de beheerbibliotheek van Nvidia laadt niet",
                                       "Tuning isn't available: the Nvidia management library didn't load"))
    return Uitslag(naam, OK, t("Standaardinstellingen", "Default settings"))


# ------------------------------------------------------------------------------------------------- all ---

CONTROLES = [controle_internet, controle_wifi, controle_bluetooth, controle_geluid, check_sound_output,
             check_bluetooth_audio, controle_printer, controle_opslag, controle_updates, check_startup,
             check_apps, check_sleep, check_app_scaling, controle_videokaart]

ICONEN = {
    "controle_internet": "lijn:wereld", "controle_wifi": "lijn:wifi", "controle_bluetooth": "lijn:bluetooth",
    "controle_geluid": "lijn:geluid", "check_sound_output": "lijn:schermen",
    "check_bluetooth_audio": "lijn:bluetooth", "controle_printer": "lijn:printer",
    "controle_opslag": "lijn:opslag", "controle_updates": "lijn:verversen", "check_startup": "lijn:klok",
    "check_apps": "lijn:apps", "check_sleep": "lijn:maan", "check_app_scaling": "lijn:vol_scherm",
    "controle_videokaart": "lijn:videokaart",
}
TEKEN = {OK: "✅", LET_OP: "⚠️", PROBLEEM: "❌", ONBEKEND: "❔"}


def _veilig(c) -> Uitslag:
    try:
        u = c()
    except Exception as e:  # noqa: BLE001  one check never stops the others
        log(f"{getattr(c, '__name__', c)}: {type(e).__name__}: {e}", warning=True)
        u = not_checked(getattr(c, "__name__", "?").removeprefix("controle_").removeprefix("check_")
                        .replace("_", " ").capitalize())
    u.sleutel = getattr(c, "__name__", "")
    u.icoon = u.icoon or ICONEN.get(u.sleutel, "")
    return u


def alles_controleren() -> list[Uitslag]:
    """Every troubleshooter, a few at the same time (each waits on a different program), in the order of CONTROLES."""
    controles = list(CONTROLES)
    if len(controles) <= 1:
        return [_veilig(c) for c in controles]
    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(_veilig, controles))


def problemen(uitslagen: list[Uitslag]) -> list[Uitslag]:
    """What needs attention, problems first."""
    return sorted((u for u in uitslagen if u.stand in (PROBLEEM, LET_OP)), key=lambda u: u.stand != PROBLEEM)


def kop(uitslagen: list[Uitslag]) -> str:
    """The headline: 'No problems found' / '1 problem found' / '2 problems found'."""
    n = len(problemen(uitslagen))
    if not n:
        return t("Geen problemen gevonden", "No problems found")
    if n == 1:
        return t("1 probleem gevonden", "1 problem found")
    return t("{} problemen gevonden", "{} problems found").format(n)


def als_tekst(uitslagen: list[Uitslag]) -> str:
    """The results as text: for 'Copy results', `bugos-help --tekst` and checks.txt in the report."""
    regels = [t("BugOS hulp-uitslag", "BugOS help report")]
    try:
        regels.append(Path("/usr/share/bugos/image-info.json").read_text().strip())
    except OSError:
        pass
    for u in uitslagen:
        regels.append(f"{TEKEN[u.stand]} {u.naam}: {u.tekst}")
    try:   # the raw numbers of graphics card tuning (values, overdrive, kernel taint) belong in the report
        import bugos_gpu
        regels += bugos_gpu.report_lines()
    except Exception:  # noqa: BLE001  the report must always come out
        pass
    return "\n".join(regels)
