#!/usr/bin/env python3
"""Test of Troubleshoot: the checks (bugos_troubleshoot), the page in Settings (Updates and system > Troubleshoot)
and bugos-help, which opens that page.

Every check gets fake answers from the programs it asks (nmcli, pactl, lpstat, systemd-analyze, journalctl...):
nothing on this computer is read or changed. What we check:
  - each troubleshooter's state and fix for the cases in the plan: an HDMI output that is plugged in but off, a
    Bluetooth headset stuck in headset mode, a print job stuck for 12 minutes (the fix clears the queue with
    'cancel -a'), a slow startup (75 s; the slowest units only in the journal), an app that crashed 3 times;
  - the older cases (B003, U090, U091, U092, U100, U174, U177, U237, U290, D-13, graphics card);
  - the page: checks in the background, 'No problems found' / '2 problems found', problem rows with their fix,
    a fix in the background followed by a new check, 'Couldn't fix it.' when a fix fails, a fix that belongs to
    another page opens it (My apps > Advanced options for an app that keeps crashing);
  - the copy is plain OS wording: no 'I ', 'Let me' or 'for you' in the page, the checks or bugos-help;
  - bugos-help opens Settings > Troubleshoot, and prints the results with --tekst.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_help.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-help-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", HOME=str(TMP),
                  XDG_CONFIG_HOME=str(TMP / ".config"), XDG_DATA_HOME=str(TMP / ".local/share"),
                  XDG_STATE_HOME=str(TMP / ".local/state"), BUGOS_SYS=str(TMP / "sys"),
                  BUGOS_TROUBLESHOOT_LOG=str(TMP / "journal.log"), QT_QPA_PLATFORM="offscreen")
os.environ.pop("LANGUAGE", None)
JOURNAL = TMP / "journal.log"

import bugos_base  # noqa: E402
import bugos_troubleshoot as ts  # noqa: E402

lader = importlib.machinery.SourceFileLoader("bugos_help", str(ROOT / "system_files" / "usr" / "bin" / "bugos-help"))
spec = importlib.util.spec_from_loader("bugos_help", lader)
bh = importlib.util.module_from_spec(spec)
lader.exec_module(bh)

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


ECHT = (ts.draai, ts.bestaat, ts.start, ts.t)
gedaan: list[tuple] = []
antwoorden: dict[tuple, tuple[int, str]] = {}


def nep_draai(*cmd, **_kw):
    gedaan.append(cmd)
    if cmd in antwoorden:
        return antwoorden[cmd]
    return antwoorden.get(cmd[:1] + ("*",), (0, ""))


def nep(answers: dict) -> None:
    gedaan.clear()
    antwoorden.clear()
    antwoorden.update(answers)
    ts.draai, ts.bestaat = nep_draai, (lambda _p: True)


def echt() -> None:
    ts.draai, ts.bestaat, ts.start, ts.t = ECHT


def journal() -> str:
    return JOURNAL.read_text() if JOURNAL.exists() else ""


ts.start = lambda *a: gedaan.append(("start",) + a) or True
ECHT = (ts.draai, ts.bestaat, ts.start, ts.t)

# ===================================================================================================== printer ===
nep({("lpstat", "-r"): (0, "scheduler is running\n"), ("lpstat", "-p"): (1, "lpstat: No destinations added.\n"),
     ("lpstat", "-e"): (0, "")})
u = ts.controle_printer()
klopt(u.stand == ts.OK and u.tekst == "No printers" and u.repareer_tekst == "Add printer" and u.instelling == "printers",
      f"B003 printer: without a printer 'No printers' with Add printer ({u.tekst})")
antwoorden.update({("lpstat", "-p"): (0, "printer HP is idle.  enabled since Mon 14 Dec 2026 09:00:00\n"),
                   ("lpstat", "-e"): (0, "HP\n")})
u = ts.controle_printer()
klopt(u.stand == ts.OK and u.tekst == "Ready" and u.repareer is None, f"printer: a printer that is idle is 'Ready' ({u.tekst})")
_nu = time.time()
_oud = time.strftime("%a %b %d %H:%M:%S %Y", time.localtime(_nu - 12 * 60))
_vers = time.strftime("%a %b %d %H:%M:%S %Y", time.localtime(_nu - 4 * 60))
antwoorden.update({("lpstat", "-p"): (0, "printer HP now printing HP-12.  enabled since Mon 14 Dec 2026 09:00:00\n"),
                   ("lpstat", "-o"): (0, f"HP-12 bugie 10240 {_vers}\n")})
u = ts.controle_printer()
klopt(u.stand == ts.OK, f"printer: a job of 4 minutes is not stuck ({u.tekst})")
antwoorden[("lpstat", "-o")] = (0, f"HP-12 bugie 10240 {_oud}\n")
u = ts.controle_printer()
klopt(u.stand == ts.PROBLEEM and u.tekst == "Print queue is stuck" and u.repareer_tekst == "Clear print queue",
      f"printer: a job stuck for 12 minutes is a problem with 'Clear print queue' ({u.stand}, {u.tekst})")
gedaan.clear()
antwoorden[("lpstat", "-o", "HP")] = (0, "")
u.repareer()
klopt(("cancel", "-a", "HP") in gedaan and not any(c[0] == "pkexec" for c in gedaan),
      f"printer: the fix runs 'cancel -a HP' (no password when that cleared it) ({gedaan})")
gedaan.clear()
antwoorden[("lpstat", "-o", "HP")] = (0, f"HP-11 anna 4096 {_oud}\n")   # someone else's job: needs an administrator
_uit = u.repareer()
klopt([c for c in gedaan if c[0] == "pkexec"] == [("pkexec", ts.ROOT_HELPER, "printer-clear", "HP")] and _uit is None,
      f"printer: someone else's job left: one call of the root helper (org.bugos.printers.clear-queue) ({gedaan})")
antwoorden[("pkexec", ts.ROOT_HELPER, "printer-clear", "HP")] = (126, "Request dismissed")
_uit = u.repareer()
klopt(isinstance(_uit, ts.FixFailed) and _uit == "Couldn't clear the print queue.",
      f"printer: Cancel in the password dialog: 'Couldn't clear the print queue.' as a failure ({_uit!r})")
antwoorden.update({("lpstat", "-p"): (0, "printer HP disabled since Mon 14 Dec 2026 09:00:00 -\n\tPaused\n"),
                   ("lpstat", "-o"): (0, "")})
u = ts.controle_printer()
gedaan.clear()
if u.repareer:
    u.repareer()
klopt(u.stand == ts.LET_OP and u.tekst == "Printer paused" and u.repareer_tekst == "Resume"
      and gedaan == [("pkexec", ts.ROOT_HELPER, "printer-resume", "HP")],
      f"printer: a paused printer: Resume through the root helper (org.bugos.printers.resume) ({u.tekst}, {gedaan})")
# A queue that is stuck and stopped, with someone else's job: clearing and resuming in one password prompt.
antwoorden.update({("lpstat", "-p"): (0, "printer HP disabled since Mon 14 Dec 2026 09:00:00 -\n\tUnable to connect\n"),
                   ("lpstat", "-o"): (0, f"HP-11 anna 4096 {_oud}\n"),
                   ("lpstat", "-o", "HP"): (0, f"HP-11 anna 4096 {_oud}\n")})
u = ts.controle_printer()
gedaan.clear()
u.repareer()
klopt(u.tekst == "Print queue is stuck" and [c for c in gedaan if c[0] == "pkexec"]
      == [("pkexec", ts.ROOT_HELPER, "printer-clear", "HP")],
      f"printer: stuck and stopped: one root call clears and resumes (one password) ({gedaan})")
# Only your own job, and the queue stopped: cancel as you, then resume through the helper.
antwoorden[("lpstat", "-o", "HP")] = (0, "")
gedaan.clear()
u.repareer()
klopt([c for c in gedaan if c[0] == "pkexec"] == [("pkexec", ts.ROOT_HELPER, "printer-resume", "HP")],
      f"printer: own job cleared, stopped queue: only the resume needs the password ({gedaan})")
antwoorden.update({("lpstat", "-p"): (0, "printer HP disabled since Mon 14 Dec 2026 09:00:00 -\n\tPaused\n"),
                   ("lpstat", "-o"): (0, "")})
antwoorden[("lpstat", "-r")] = (1, "scheduler is not running\n")
u = ts.controle_printer()
gedaan.clear()
u.repareer()
klopt(u.stand == ts.LET_OP and u.repareer_tekst == "Start service"
      and gedaan == [("pkexec", "/usr/bin/systemctl", "restart", "cups")],
      f"U177 printer: print service not running: Start service waits for pkexec ({gedaan})")

# ==================================================================================================== internet ===
nep({("nmcli", "-t", "-f", "TYPE", "device"): (0, "wifi\nethernet\n"),
     ("nmcli", "-t", "-f", "CONNECTIVITY", "general"): (0, "unknown\n"),
     ("nmcli", "-t", "-f", "STATE", "general"): (0, "connected (site only)\n")})
u = ts.controle_internet()
klopt(u.stand == ts.OK and u.tekst == "Connected", f"U090 internet: 'unknown' with a connection is fine ({u.tekst})")
antwoorden[("nmcli", "-t", "-f", "STATE", "general")] = (0, "disconnected\n")
u = ts.controle_internet()
klopt(u.stand == ts.PROBLEEM and u.repareer_tekst == "Choose Wi-Fi" and u.instelling == "wifi",
      f"U090 internet: 'unknown' and not connected: Not connected, Choose Wi-Fi ({u.tekst})")
antwoorden[("nmcli", "-t", "-f", "TYPE", "device")] = (0, "ethernet\nloopback\n")
u = ts.controle_internet()
klopt("cable" in u.tekst, f"U174 internet: no Wi-Fi in the computer: check the network cable ({u.tekst})")
antwoorden[("nmcli", "-t", "-f", "CONNECTIVITY", "general")] = (0, "portal\n")
u = ts.controle_internet()
klopt(u.stand == ts.LET_OP and u.tekst == "Network sign-in required", f"internet: captive portal ({u.tekst})")
gedaan.clear()
u.repareer()
klopt(u.repareer_tekst == "Sign in" and gedaan == [("start", "bugos-network-sign-in")],
      f"B288 internet: Sign in opens BugOS's own window for the page, a browser is not needed ({u.repareer_tekst}, {gedaan})")
nep({})
ts.herstart_netwerk()
klopt(gedaan and gedaan[-1][0] == "nm-online" and int(gedaan[-1][-1]) <= 10,
      f"U091 internet: after Reconnect wait for the network ({gedaan[-1:]})")

# ===================================================================================================== updates ===
for _modus in ("auto", "hand"):
    nep({("rpm-ostree", "status", "--json"): (0, json.dumps({"deployments": [{"booted": True, "timestamp": 5}]})),
         ("bugos-updates", "status", "--kort"): (0, _modus + "\n")})
    u = ts.controle_updates()
    klopt(u.stand == ts.OK and "up to date" not in u.tekst and "restart" in u.tekst.lower(),
          f"U092 updates ({_modus}): says what it knows, not 'up to date' ({u.tekst})")
    if _modus == "hand":
        klopt("Store" not in u.tekst and u.repareer is not None and u.instelling == "updates",
              f"U100 updates: manual updates point to Settings > Updates, not the Store ({u.repareer_tekst})")
nep({("rpm-ostree", "status", "--json"): (0, json.dumps({"deployments": [{"booted": False, "timestamp": 9},
                                                                       {"booted": True, "timestamp": 5}]}))})
u = ts.controle_updates()
klopt(u.stand == ts.LET_OP and u.tekst == "Restart to finish the update" and u.repareer_tekst == "Restart now",
      f"updates: a newer deployment waits: Restart now ({u.tekst})")

# ============================================================================================ sound output (HDMI) ===
KAART = {
    "name": "alsa_card.pci-0000_01_00.1", "active_profile": "off",
    "profiles": {"off": {"priority": 0, "available": True},
                 "output:hdmi-stereo": {"priority": 5900, "available": True},
                 "output:hdmi-stereo-extra1": {"priority": 5700, "available": True}},
    "ports": {"hdmi-output-0": {"availability": "available", "profiles": ["output:hdmi-stereo"]},
              "hdmi-output-1": {"availability": "not available", "profiles": ["output:hdmi-stereo-extra1"]}},
}
SINKS = [{"name": "alsa_output.pci-0000_01_00.1.hdmi-stereo"}]
nep({("pactl", "-f", "json", "list", "cards"): (0, json.dumps([KAART])),
     ("pactl", "get-default-sink"): (0, "auto_null\n"),
     ("pactl", "-f", "json", "list", "sinks"): (0, json.dumps(SINKS))})
u = ts.check_sound_output()
klopt(u.stand == ts.PROBLEEM and u.tekst == "HDMI audio is off" and u.repareer_tekst == "Use HDMI audio",
      f"sound output: HDMI plugged in but its profile off, no other output: a problem with a fix ({u.tekst})")
gedaan.clear()
u.repareer()
klopt(("pactl", "set-card-profile", "alsa_card.pci-0000_01_00.1", "output:hdmi-stereo") in gedaan
      and ("pactl", "set-default-sink", "alsa_output.pci-0000_01_00.1.hdmi-stereo") in gedaan,
      "sound output: the fix switches to the connected HDMI port's profile and makes it the default")
antwoorden[("pactl", "get-default-sink")] = (0, "alsa_output.pci-0000_00_1f.3.analog-stereo\n")
u = ts.check_sound_output()
klopt(u.stand == ts.OK, f"sound output: speakers on the analog output, HDMI never chosen: fine ({u.tekst})")
_wp = TMP / ".local/state/wireplumber"
_wp.mkdir(parents=True, exist_ok=True)
(_wp / "default-nodes").write_text("[default-nodes]\ndefault.configured.audio.sink=alsa_output.pci-0000_01_00.1.hdmi-stereo\n")
u = ts.check_sound_output()
klopt(u.stand == ts.PROBLEEM, f"sound output: HDMI chosen before but off now: a problem ({u.tekst})")
(_wp / "default-nodes").unlink()
antwoorden[("pactl", "-f", "json", "list", "cards")] = (0, json.dumps([dict(KAART, active_profile="output:hdmi-stereo")]))
klopt(ts.check_sound_output().stand == ts.OK, "sound output: HDMI profile active: fine")

# =============================================================================================== bluetooth audio ===
BT = {"name": "bluez_card.00_1B_66_AA_BB_CC", "active_profile": "headset-head-unit",
      "profiles": {"a2dp-sink-sbc": {"priority": 18, "available": True}, "a2dp-sink": {"priority": 19, "available": True},
                   "headset-head-unit": {"priority": 1, "available": True}, "off": {"priority": 0}}}
nep({("pactl", "-f", "json", "list", "cards"): (0, json.dumps([BT])),
     ("pactl", "-f", "json", "list", "source-outputs"): (0, "[]")})
u = ts.check_bluetooth_audio()
klopt(u.stand == ts.LET_OP and u.tekst == "Headset mode (low quality)" and u.repareer_tekst == "Switch to high quality",
      f"bluetooth audio: headset profile (HFP) and nothing records: attention, with a fix ({u.tekst})")
gedaan.clear()
u.repareer()
klopt(("pactl", "set-card-profile", "bluez_card.00_1B_66_AA_BB_CC", "a2dp-sink") in gedaan,
      "bluetooth audio: the fix switches to the best A2DP profile")
antwoorden[("pactl", "-f", "json", "list", "source-outputs")] = (0, json.dumps([{"index": 7}]))
u = ts.check_bluetooth_audio()
klopt(u.stand == ts.OK and "call" in u.tekst, f"bluetooth audio: headset mode during a call is fine ({u.tekst})")
antwoorden[("pactl", "-f", "json", "list", "cards")] = (0, json.dumps([dict(BT, active_profile="a2dp-sink")]))
klopt(ts.check_bluetooth_audio().tekst == "High quality", "bluetooth audio: A2DP is 'High quality'")

# ===================================================================================================== startup ===
TIME_75 = ("Startup finished in 6.100s (firmware) + 2.000s (loader) + 3.200s (kernel) + 4.800s (initrd) + "
           "1min 7.000s (userspace) = 1min 23.100s\ngraphical.target reached after 1min 6.500s in userspace.\n")
BLAME = ("        20.512s NetworkManager-wait-online.service\n         9.004s plymouth-quit-wait.service\n"
         "         3.221s dnf-makecache.service\n          850ms systemd-udev-settle.service\n")
JOURNAL.write_text("")
# Network mounts come from fstab, /proc/self/mounts and /etc/systemd/system (bugos_network_mounts), here test files.
import bugos_network_mounts as nm  # noqa: E402

_NM = TMP / "netmounts"
(_NM / "etc").mkdir(parents=True)
nm.FSTAB, nm.MOUNTS, nm.ETC_UNITS = _NM / "fstab", _NM / "mounts", _NM / "etc"
FSTAB_BUGOS = ("# /etc/fstab\nUUID=1234 / btrfs subvol=root,compress=zstd:1 0 0\nUUID=5678 /boot ext4 defaults 1 2\n"
               "UUID=9ABC /boot/efi vfat umask=0077,shortname=winnt 0 2\n")
MOUNTS_BUGOS = ("/dev/nvme0n1p3 /sysroot btrfs rw,relatime 0 0\ncomposefs / overlay ro 0 0\n"
                "tmpfs /tmp tmpfs rw 0 0\nportal /run/user/1000/doc fuse.portal rw 0 0\n")
nm.FSTAB.write_text(FSTAB_BUGOS)
nm.MOUNTS.write_text(MOUNTS_BUGOS)
# What list-dependencies really prints on BugOS: systemd-container's var-lib-machines.mount is always there
# (inactive: ConditionPathExists=/var/lib/machines.raw). It must not count as a network mount.
nep({("systemd-analyze", "time"): (0, TIME_75), ("systemd-analyze", "blame", "--no-pager"): (0, BLAME),
     ("systemd-analyze", "critical-chain", "--no-pager"): (0, "The time when unit became active...\n\n"
                                                             "graphical.target @1min 6.5s\n"),
     ("systemctl", "list-dependencies", "--plain", "--no-legend", "--no-pager", "remote-fs.target"):
         (0, "remote-fs.target\n  nfs-client.target\n  var-lib-machines.mount\n"),
     ("systemctl", "is-enabled", "NetworkManager-wait-online.service"): (0, "enabled\n")})
u = ts.check_startup()
_zichtbaar = " ".join([u.naam, u.tekst, u.repareer_tekst] + [a[0] for a in u.acties])
klopt(u.stand == ts.LET_OP and u.tekst == "Slow startup" and u.instelling == "opstarten",
      f"startup: 75 s (kernel + initrd + userspace) is 'Slow startup' ({u.tekst})")
klopt(".service" not in _zichtbaar and "NetworkManager-wait-online.service" in journal()
      and "plymouth-quit-wait.service" in journal() and "critical chain" in journal(),
      "startup: the slowest units and the critical chain go to the journal, never on screen")
klopt([a[0] for a in u.acties] == ["Don't wait for the network"],
      f"startup: wait-online took 20 s and nothing needs the network: offer 'Don't wait for the network' ({u.acties})")
gedaan.clear()
_uit = u.acties[0][1]()
klopt(gedaan == [("pkexec", ts.ROOT_HELPER, "waitonline-off")] and "won't wait" in _uit,
      f"startup: that action runs the root helper through polkit ({gedaan}, {_uit!r})")
for _fstab, _mounts, _unit, _waarom in (
        (FSTAB_BUGOS + "nas:/export /mnt/nas nfs defaults 0 0\n", MOUNTS_BUGOS, "", "/mnt/nas"),
        (FSTAB_BUGOS + "//nas/share /mnt/my\\040share cifs _netdev,credentials=/etc/nas 0 0\n", MOUNTS_BUGOS, "",
         "/mnt/my share"),
        (FSTAB_BUGOS, MOUNTS_BUGOS + "//NAS/media /mnt/media cifs rw 0 0\n", "", "/mnt/media"),
        (FSTAB_BUGOS, MOUNTS_BUGOS + "me@host:/x /home/me/x fuse.sshfs rw 0 0\n", "", "/home/me/x"),
        (FSTAB_BUGOS, MOUNTS_BUGOS, "srv-backup.mount", "srv-backup.mount")):
    nm.FSTAB.write_text(_fstab)
    nm.MOUNTS.write_text(_mounts)
    if _unit:
        (_NM / "etc" / "remote-fs.target.wants").mkdir(exist_ok=True)
        (_NM / "etc" / "remote-fs.target.wants" / _unit).symlink_to("/etc/systemd/system/" + _unit)
    JOURNAL.write_text("")
    u = ts.check_startup()
    klopt(not u.acties and _waarom in journal(),
          f"startup: with a network mount ({_waarom}) the wait stays (no action), and the journal says why")
    if _unit:
        (_NM / "etc" / "remote-fs.target.wants" / _unit).unlink()
nm.FSTAB.write_text(FSTAB_BUGOS + "nas:/export /mnt/nas nfs noauto,user 0 0\n"
                    "//nas/x /mnt/x cifs noauto,x-systemd.automount 0 0\n")
nm.MOUNTS.write_text(MOUNTS_BUGOS)
klopt(nm.network_mounts() == ["/mnt/x"],
      f"startup: a noauto network mount does not count, an automount one does ({nm.network_mounts()})")
nm.FSTAB.write_text(FSTAB_BUGOS)

# The root helper decides with the same function: no network mount -> it disables wait-online; one -> exit 3.
_rl = importlib.machinery.SourceFileLoader("bugos_troubleshoot_root",
                                           str(ROOT / "system_files" / "usr" / "libexec" / "bugos-troubleshoot-root"))
_rspec = importlib.util.spec_from_loader("bugos_troubleshoot_root", _rl)
root_helper = importlib.util.module_from_spec(_rspec)
_rl.exec_module(root_helper)
_root_calls: list = []
root_helper.run = lambda *cmd, **_kw: (_root_calls.append(cmd), (0, ""))[1]
klopt(root_helper.bugos_network_mounts is nm, "root helper: uses bugos_network_mounts from the same folder")
klopt(root_helper.waitonline_off() == 0
      and _root_calls == [("systemctl", "disable", "NetworkManager-wait-online.service")],
      f"root helper: on BugOS as installed (var-lib-machines.mount in remote-fs.target) waitonline-off works "
      f"({_root_calls})")
_root_calls.clear()
nm.MOUNTS.write_text(MOUNTS_BUGOS + "nas:/export /mnt/nas nfs4 rw 0 0\n")
klopt(root_helper.waitonline_off() == 3 and not _root_calls, "root helper: refuses (exit 3) with an NFS mount")
nm.MOUNTS.write_text(MOUNTS_BUGOS)
# Printer actions: names checked before anything runs; clearing resumes a stopped queue.
root_helper.os.geteuid = lambda: 0
_root_calls.clear()
klopt(root_helper.main(["printer-clear", "-a"]) == 2 and root_helper.main(["printer-resume"]) == 2
      and root_helper.main(["printer-clear", "HP", "../x"]) == 2 and not _root_calls,
      "root helper: printer actions refuse a bad or missing printer name")
root_helper.run = lambda *cmd, **_kw: (_root_calls.append(cmd),
                                       (0, "printer HP disabled since x -\n") if cmd[:2] == ("lpstat", "-p") else (0, ""))[1]
klopt(root_helper.main(["printer-clear", "HP"]) == 0
      and _root_calls == [("cancel", "-a", "HP"), ("lpstat", "-p", "HP"), ("/usr/bin/lpadmin", "-p", "HP", "-E")],
      f"root helper: printer-clear cancels every job and resumes a stopped queue ({_root_calls})")
_root_calls.clear()
klopt(root_helper.main(["printer-resume", "HP", "Office_2"]) == 0
      and _root_calls == [("/usr/bin/lpadmin", "-p", "HP", "-E"), ("/usr/bin/lpadmin", "-p", "Office_2", "-E")],
      f"root helper: printer-resume runs lpadmin -p P -E for each ({_root_calls})")

antwoorden[("systemd-analyze", "time")] = (0, "Startup finished in 2.000s (kernel) + 3.000s (initrd) + 20.000s "
                                              "(userspace) = 25.000s\n")
antwoorden[("systemd-analyze", "blame", "--no-pager")] = (0, "  4.100s NetworkManager-wait-online.service\n")
u = ts.check_startup()
klopt(u.stand == ts.OK and u.tekst == "Normal" and not u.acties, f"startup: 25 s is 'Normal' ({u.tekst})")

# ======================================================================================================== apps ===
_apps = TMP / ".local/share/applications"
_apps.mkdir(parents=True, exist_ok=True)
(_apps / "org.videolan.VLC.desktop").write_text("[Desktop Entry]\nType=Application\nName=VLC\nExec=/app/bin/vlc %U\n")
_fp = TMP / "flatpak-apps"
(_fp / "org.videolan.VLC").mkdir(parents=True)
os.environ["BUGOS_FLATPAK_APPS"] = str(_fp)


def coredump(n: int, uid: int, unit: str = "app-flatpak-org.videolan.VLC-1234.scope") -> str:
    return json.dumps({"MESSAGE_ID": ts.CRASH_MESSAGE_ID, "COREDUMP_UID": str(uid), "COREDUMP_PID": str(1000 + n),
                       "COREDUMP_EXE": "/app/bin/vlc", "COREDUMP_COMM": "vlc", "COREDUMP_SIGNAL": "11",
                       "COREDUMP_USER_UNIT": unit, "COREDUMP_TIMESTAMP": str(int(time.time() * 1e6))})


_cmd = ("journalctl", "--no-pager", "-o", "json", "--since=-24h", f"MESSAGE_ID={ts.CRASH_MESSAGE_ID}",
        f"COREDUMP_UID={os.getuid()}")
JOURNAL.write_text("")
nep({_cmd: (0, "\n".join(coredump(i, os.getuid()) for i in range(3)) + "\n")})
u = ts.check_apps()
klopt(u.stand == ts.LET_OP and u.tekst == "VLC keeps crashing" and u.repareer_tekst == "Repair"
      and u.instelling == "mijnapps:org.videolan.VLC",
      f"apps: 3 crashes of VLC in 24 h: 'VLC keeps crashing' with Repair (its Advanced options) ({u.tekst})")
klopt("org.videolan.VLC crashed 3 times" in journal() and "SIGSEGV" in journal(), "apps: the crashes go to the journal")
klopt([a[0] for a in u.acties] == ["Repair all apps"], "apps: 'Repair all apps' is there too")
nep({_cmd: (0, coredump(1, os.getuid()) + "\n" + coredump(2, os.getuid() + 1) + "\n")})
u = ts.check_apps()
klopt(u.stand == ts.OK and u.tekst == "No crashes", f"apps: one crash (and one of another user) is not a pattern ({u.tekst})")
nep({("flatpak", "repair", "--user"): (0, ""), ("pkexec", ts.ROOT_HELPER, "repair-apps"): (0, "")})
_uit = ts.repair_all_apps()
klopt(gedaan == [("flatpak", "repair", "--user"), ("pkexec", ts.ROOT_HELPER, "repair-apps")] and _uit == "Apps repaired.",
      f"apps: Repair all apps runs flatpak repair for you and for the system (polkit) ({gedaan})")
antwoorden[("pkexec", ts.ROOT_HELPER, "repair-apps")] = (126, "Not authorized")
klopt(ts.repair_all_apps() == "Couldn't repair all apps.", "apps: a refused password: 'Couldn't repair all apps.'")

# =================================================================================================== bluetooth ===
_sys = TMP / "sys"
(_sys / "class" / "rfkill" / "rfkill0").mkdir(parents=True)
(_sys / "class" / "rfkill" / "rfkill0" / "type").write_text("bluetooth\n")
(_sys / "class" / "rfkill" / "rfkill0" / "soft").write_text("1\n")
(_sys / "class" / "bluetooth").mkdir(parents=True)
import bugos_config  # noqa: E402

_adapters: dict = {}         # what BlueZ says: adapter -> on
_bluez_answers = True


def _bluez(*cmd, **_kw):
    """BlueZ, asked as Settings asks it."""
    gedaan.append(cmd)
    if "set-property" in cmd:
        _adapters[next(c for c in cmd if c.startswith("/org/bluez/"))] = cmd[-1] == "true"
    said = {p: {"org.bluez.Adapter1": {"Powered": {"type": "b", "data": on}}} for p, on in _adapters.items()}
    return (0, json.dumps({"data": [said]})) if _bluez_answers else (1, "")


_config_asks = bugos_config.draai, bugos_config.draai_nm, bugos_config.VOORBEELD
bugos_config.VOORBEELD = False   # not the sample computer
bugos_config.draai = _bluez
bugos_config.draai_nm = lambda *cmd, **kw: (*_bluez(*cmd, **kw), "")
nep({})
u = ts.controle_bluetooth()
klopt(u.stand == ts.LET_OP and u.repareer is not None and u.repareer_tekst == "Turn on",
      f"U290 bluetooth: switched off by airplane mode: 'Off' with Turn on ({u.tekst})")
# B483: a USB stick with Bluetooth in a computer that has Bluetooth: on while one of the two is on; Turn on is for both.
(_sys / "class" / "bluetooth" / "hci0").mkdir()
_said = []
for _on in ((True, False), (False, True), (False, False)):
    _adapters.clear()
    _adapters.update({"/org/bluez/hci1": _on[1], "/org/bluez/hci0": _on[0]})   # the newest first, as BlueZ does
    u = ts.controle_bluetooth()
    _said.append(u.tekst)
(u.repareer or (lambda: None))()
klopt(_said == ["On", "On", "Off"] and _adapters == {"/org/bluez/hci1": True, "/org/bluez/hci0": True},
      f"B483 bluetooth: on while one of two adapters is on, and Turn on turns on both ({_said}, {_adapters})")
# And an adapter, but no answer from BlueZ: it said "Off", with a Turn on that could not work.
_bluez_answers = False
u = ts.controle_bluetooth()
klopt((u.stand, u.tekst, u.repareer) == (ts.PROBLEEM, "Not responding", None),
      f"B483 bluetooth: BlueZ does not answer: 'Not responding' ({u.tekst})")
bugos_config.draai, bugos_config.draai_nm, bugos_config.VOORBEELD = _config_asks
(_sys / "class" / "bluetooth" / "hci0").rmdir()
echt()

# B291: after 'Restart audio' the devices need a moment: the fix waits for one, so the next check does not say too early
# that it did not help.
_volume = iter([(1, "Could not connect to PipeWire"), (1, "not a valid ID"), (0, "Volume: 0.40")])
nep({})
ts.draai = lambda *cmd, **_kw: (gedaan.append(cmd), next(_volume) if cmd[:2] == ("wpctl", "get-volume") else (0, ""))[1]
_sleep, ts.time.sleep = ts.time.sleep, lambda _s: None
ts.herstart_geluid()
ts.time.sleep = _sleep
klopt([c[0] for c in gedaan] == ["systemctl", "wpctl", "wpctl", "wpctl"], f"B291 sound: Restart audio waits for a device ({gedaan})")
echt()

# ===================================================================================================== storage ===
_oud_du = ts.shutil.disk_usage
ts.shutil.disk_usage = lambda p: namedtuple("du", "total used free")(500 * 1000**3, 0, int(1.5 * 1000**3))
_language, bugos_base.TAAL = bugos_base.TAAL, "nl"
u = ts.controle_opslag()
klopt("1,5 GB" in u.tekst and u.stand == ts.PROBLEEM, f"U237 storage: Dutch writes 1,5 GB with a comma ({u.tekst})")
import bugos_drives  # noqa: E402

ts.shutil.disk_usage = lambda p: namedtuple("du", "total used free")(120 * 1000**3, 0, 49_300_000_000)
u13 = ts.controle_opslag()
ts.shutil.disk_usage = lambda p: namedtuple("du", "total used free")(120 * 1000**3, 0, 9_540_000_000)
u13b = ts.controle_opslag()
bugos_base.TAAL = _language
klopt("49 GB vrij" in u13.tekst and bugos_drives.mooie_maat(49_300_000_000) == "49 GB" and "9,5 GB vrij" in u13b.tekst,
      f"D-13 storage: free space counted like Files (49 GB, not 46; 9,5 GB) ({u13.tekst} | {u13b.tekst})")
klopt(u13b.stand == ts.LET_OP and [a[1] for a in u13b.acties] == [ts.free_up_space],
      f"storage: low on space offers Free up space ({u13b.acties})")
ts.shutil.disk_usage = _oud_du
# B287: Free up space asks first, with what goes for good; it counts only what is really gone, and says so when not
# everything went. A drive that is open in a folder in the Trash (rclone, a NAS) is never emptied with it (B119).
import bugos_files_acties as fa  # noqa: E402

_trash = TMP / ".local/share/Trash"
(_trash / "info").mkdir(parents=True)
(_trash / "files").mkdir()


def _trashed(name: str, days: float, size: int, folder: bool = False) -> Path:
    item = _trash / "files" / name
    if folder:
        item.mkdir()
    (item / "one.bin" if folder else item).write_bytes(b"x" * size)
    (_trash / "info" / f"{name}.trashinfo").write_text(
        f"[Trash Info]\nPath=/home/me/{name}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(time.time() - days * 86400))}\n")
    return item


nep({})
_no_old = ts.free_up_space()
_wedding, _stuck, _drive = (_trashed("Wedding", 45, 300_000, True), _trashed("stuck", 40, 5_000_000, True),
                            _trashed("with a drive", 40, 7_000_000, True))
_letter, _fresh = _trashed("letter.odt", 31, 100_000), _trashed("yesterday.odt", 1, 9_000)
_ask = ts.free_up_space()
klopt((_no_old.title, _no_old.text) == ("Free up space?", "This deletes unused app parts and temporary files.")
      and (_ask.title, _ask.text, _ask.yes) == ("Free up space?", "This deletes unused app parts, temporary files, and files "
                                                "that have been in the Trash for more than 30 days (12 MB).", "Free up space")
      and _wedding.exists() and not gedaan,
      f"B287 storage: first a question that names what goes, with its size; nothing is gone yet ({_ask}; {_no_old})")
_delete_tree, _places = fa.delete_tree, fa.open_places
fa.open_places = lambda: [os.path.realpath(_drive)]


def _delete(folder: Path, places=None) -> None:
    if folder.name == "stuck":
        raise PermissionError(13, "Permission denied", str(folder))
    _delete_tree(folder, places)


fa.delete_tree = _delete
ts.shutil.disk_usage = lambda p: namedtuple("du", "total used free")(120 * 1000**3, 0, 5 * 1000**3)   # only what we count
_said = _ask.run()
fa.delete_tree, fa.open_places = _delete_tree, _places
klopt(not _wedding.exists() and not _letter.exists() and not (_trash / "info/letter.odt.trashinfo").exists()
      and _fresh.exists() and _stuck.exists() and (_drive / "one.bin").exists()
      and (_trash / "info/stuck.trashinfo").exists(),
      "B287 storage: what was in the Trash for more than 30 days is gone; not what is newer, nor a folder with an open drive")
klopt(isinstance(_said, ts.FixFailed) and _said == "Freed 400 kB. Some files in the Trash couldn't be deleted.",
      f"B287 storage: only what is really gone is counted, and what stayed is told ({_said!r})")
for _x in ("stuck", "with a drive"):
    ts.shutil.rmtree(_trash / "files" / _x)
    (_trash / "info" / f"{_x}.trashinfo").unlink()
_trashed("old.odt", 60, 20_000)
_said = ts.free_up_space().run()
klopt(not isinstance(_said, ts.FixFailed) and _said == "Freed 20 kB", f"B287 storage: everything went: 'Freed 20 kB' ({_said!r})")
ts.shutil.disk_usage = _oud_du
echt()
_bron = (PY / "bugos_troubleshoot.py").read_text()
klopt('start("bugos-files"' in _bron, "U291 storage: 'Show what takes up space' opens BugOS Files (not Dolphin)")
klopt('start("bugos-settings", "wifi")' in (ROOT / "system_files/usr/bin/bugos-welcome").read_text()
      and 'instelling="wifi"' in _bron, "U334: 'Choose Wi-Fi' opens the Wi-Fi page of Settings")

# =============================================================================================== graphics card ===
_gpu_state = TMP / "gpu"
_gpu_state.mkdir()
os.environ["BUGOS_GPU_STATE"] = str(_gpu_state)
_g1 = ts.controle_videokaart()
(_gpu_state / "state.json").write_text(json.dumps({"cards": {"0000:03:00.0": {"power_cap": 280}}}))
_g2 = ts.controle_videokaart()
(_gpu_state / "reset-notice").write_text("x\n")
_g3 = ts.controle_videokaart()
_report = ts.als_tekst([_g3])
os.environ.pop("BUGOS_GPU_STATE")
klopt(_g1.stand == ts.OK and _g1.tekst == "Default settings" and _g1.repareer is None,
      f"graphics card: untuned is 'Default settings' without a button ({_g1.tekst})")
klopt(_g2.stand == ts.OK and _g2.tekst == "Custom settings" and _g2.repareer is ts.gpu_reset_all
      and _g2.repareer_tekst == "Reset to default", f"graphics card: tuned is 'Custom settings' with Reset ({_g2.tekst})")
klopt(_g3.stand == ts.PROBLEEM and _g3.tekst == "Settings were reset after a crash" and _g3.repareer_tekst == "Open Settings"
      and _g3.instelling == "graphics-card", f"graphics card: after the guard reset, a problem with Open Settings ({_g3.tekst})")
klopt("Graphics card tuning: custom" in _report and '0000:03:00.0: {"power_cap": 280}' in _report
      and "reset after an unclean shutdown: yes" in _report and "kernel taint:" in _report,
      "graphics card: the text report has the values, the reset and the kernel taint")
# B150: a repair that asks for the administrator and did not work says so (here: the password window was closed).
_said = {}
for _code in (126, 4, 0):
    nep({("lpstat", "-r"): (1, "scheduler is not running\n"), ("pkexec", "*"): (_code, "Request dismissed" if _code else "")})
    JOURNAL.unlink(missing_ok=True)
    _said[_code] = [ts.controle_printer().repareer(), _g2.repareer()]
    _said[f"journal {_code}"] = journal().count(f"exit {_code}")
echt()
klopt(all(isinstance(x, ts.FixFailed) for x in _said[126])
      and _said.pop(4)[1:] == ["The graphics card resets after a restart."] and _said.pop("journal 4") == 2
      and _said == {126: ["Couldn't start the print service.", "Couldn't reset the settings."], "journal 126": 2,
                    0: [None, None], "journal 0": 2},
      f"Start service and Reset to default: a failure is told, and the exit code is in the journal ({_said})")
# B258: App scaling looks at the setting KWin uses (kdeglobals [KScreen]), and Fix scaling changes that one.
import bugos_app_scaling  # noqa: E402

_scaling = (bugos_app_scaling._run, bugos_base.draai)
bugos_app_scaling._run = lambda *cmd, timeout=10: nep_draai(*cmd)
bugos_base.draai = nep_draai
_read = ("kreadconfig6", "--file", "kdeglobals", "--group", "KScreen", "--key", "XwaylandClientsScale", "--default", "true")
_screen = json.dumps({"outputs": [{"name": "eDP-1", "enabled": True, "connected": True, "scale": 1.5}]})
nep({("kscreen-doctor", "-j"): (0, _screen), _read: (0, "false\n"), ("kreadconfig6", "*"): (0, "true\n"),
     ("kreadconfig6", "--file", "kwinrc", "--group", "Xwayland", "--key", "Scale"): (0, "1.5\n")})
_blurry = ts.check_app_scaling()
antwoorden[_read] = (0, "true\n")
_ok, _repair = ts.check_app_scaling(), _blurry.repareer and _blurry.repareer()
_wrote = [c for c in gedaan if c[0] == "kwriteconfig6"]
antwoorden[_read] = (0, "false\n")   # it did not stick (a full disk)
_failed = _blurry.repareer and _blurry.repareer()
bugos_app_scaling._run, bugos_base.draai = _scaling
echt()
klopt((_blurry.tekst, _ok.tekst, _repair) == ("Some apps may look blurry", "Sharp", None)
      and _wrote == [("kwriteconfig6", "--file", "kdeglobals", "--group", "KScreen", "--key", "XwaylandClientsScale", "true")],
      f"B258 app scaling: blurry when KWin scales the apps, and Fix scaling changes the setting KWin uses ({_blurry.tekst}; {_wrote})")
klopt(isinstance(_failed, ts.FixFailed) and _failed == "Couldn't change the setting.", f"B258: a repair that did not stick says so ({_failed!r})")
klopt(ts.controle_videokaart in ts.CONTROLES and ts.ICONEN.get("controle_videokaart") == "lijn:videokaart",
      "graphics card: Troubleshoot checks it, with its own icon")

# ======================================================================================================= sleep ===
# The same verdict as the line on Settings > Power: the history of the system-sleep hook (bugos_sleep). Nothing on
# screen while the last three sleeps went fine; the log lines only in the journal; the fix opens Settings > Power.
_sleep_state = TMP / "sleep-state"
_sleep_state.mkdir()
os.environ["BUGOS_STATE_DIR"] = str(_sleep_state)
_ok = {"action": "suspend", "state": "s2idle", "duration": 3600, "result": "ok"}
_s0 = ts.check_sleep()
(_sleep_state / "sleep-history.json").write_text(json.dumps([_ok, _ok, _ok]))
_s1 = ts.check_sleep()
(_sleep_state / "sleep-history.json").write_text(json.dumps(
    [_ok, {"action": "suspend", "result": "failed", "device": "0000:00:14.0", "errno": -16}]))
JOURNAL.write_text("")
_s2 = ts.check_sleep()
_s2_journal = JOURNAL.read_text()
(_sleep_state / "sleep-history.json").write_text(json.dumps(
    [{"action": "suspend", "state": "s2idle", "duration": 7 * 3600, "result": "drain", "battery": [81, 60],
      "rate": 3.0}, _ok]))
_s3 = ts.check_sleep()
(_sleep_state / "sleep-history.json").write_text(json.dumps(
    [_ok, {"action": "suspend", "state": "s2idle", "duration": 7200, "result": "shallow", "residency": 0}]))
_s4 = ts.check_sleep()
(_sleep_state / "sleep-history.json").write_text(json.dumps([_ok, {"action": "suspend", "state": "s2idle", "duration": 7200,
                                                                   "result": "shallow", "residency": 0, "battery": [100, 100], "rate": 0.0}]))
_s4b = ts.check_sleep()
(_sleep_state / "sleep-history.json").write_text(json.dumps(
    [{"action": "suspend", "result": "failed"}, _ok, _ok, _ok]))
_s5 = ts.check_sleep()
os.environ.pop("BUGOS_STATE_DIR")
klopt(_s0.stand == ts.OK and _s1.stand == ts.OK and _s1.tekst == "Normal" and _s1.repareer is None,
      f"sleep: no history or three good sleeps is 'Normal' without a button ({_s0.tekst}, {_s1.tekst})")
klopt(_s2.stand == ts.LET_OP and _s2.tekst == "Didn't work last time" and _s2.repareer_tekst == "Power settings"
      and _s2.instelling == "energie", f"sleep: a failed last sleep needs attention and opens Power ({_s2.tekst})")
klopt("suspend failed: device 0000:00:14.0 errno -16" in _s2_journal and "0000:00:14.0" not in _s2.tekst,
      "sleep: the failing device goes to the journal, not on screen")
klopt(_s3.stand == ts.LET_OP and _s3.tekst == "Battery drained during sleep",
      f"sleep: a draining sleep among the last three ({_s3.tekst})")
klopt(_s4.stand == ts.LET_OP and _s4.tekst == "Didn't reach low power",
      f"sleep: a desktop sleep that never reached low power ({_s4.tekst})")
klopt(_s4b.stand == ts.LET_OP and _s4b.tekst == "Didn't reach low power",
      f"B266: the same on a laptop that lay on the charger: its battery did not drain ({_s4b.tekst})")
klopt(_s5.stand == ts.OK, f"sleep: a failure older than the last three sleeps is forgotten ({_s5.tekst})")
klopt(ts.check_sleep in ts.CONTROLES and ts.ICONEN.get("check_sleep") == "lijn:maan",
      "sleep: Troubleshoot checks it, with its own icon")

# =========================================================================================== all checks, order ===
_volgorde = [c.__name__ for c in ts.CONTROLES]
klopt(_volgorde[:4] == ["controle_internet", "controle_wifi", "controle_bluetooth", "controle_geluid"]
      and {"check_sound_output", "check_bluetooth_audio", "controle_printer", "check_startup",
           "check_apps"} <= set(_volgorde), f"checks: every troubleshooter is there, in order ({_volgorde})")


def boem():
    raise RuntimeError("broken")


_oud = ts.CONTROLES
ts.CONTROLES = [lambda: ts.Uitslag("A", ts.OK, "fine"), boem, lambda: ts.Uitslag("C", ts.PROBLEEM, "bad")]
_uit = ts.alles_controleren()
ts.CONTROLES = _oud
klopt([u.naam for u in _uit][::2] == ["A", "C"] and _uit[1].stand == ts.ONBEKEND and _uit[1].tekst == "Couldn't check",
      "checks: a check that breaks says 'Couldn't check'; the order stays")
klopt(ts.kop([]) == "No problems found" and ts.kop(_uit) == "1 problem found"
      and ts.kop(_uit + [ts.Uitslag("D", ts.LET_OP, "x")]) == "2 problems found",
      "headline: 'No problems found', '1 problem found', '2 problems found'")

# ======================================================================================================== page ===
lader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
import bugos_config as bi  # noqa: E402
import bugos_settings_troubleshoot as st  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
venster = mod.Instellingen("troubleshoot")
venster.resize(1100, 900)
venster.show()


def wacht(tot, seconden: float = 10) -> bool:
    eind = time.monotonic() + seconden
    while time.monotonic() < eind:
        app.processEvents()
        if tot():
            return True
        time.sleep(0.02)
    return False


page = venster.paginas["troubleshoot"]
# 1.5 s after a fix the page looks again. What a test does next waits for it, or that check comes in the middle of it.
_looks, _look_again = [], page.look_again
page.look_again = lambda: (_looks.append(1), _look_again())


def _looked_again() -> bool:
    """Has the page looked once more since the last time you asked?"""
    done = wacht(lambda: _looks and not page.bezig and not page.fixes, 30)
    _looks.clear()
    return done


klopt(venster.open_blad() is page and mod.GROEP_VAN["troubleshoot"].sleutel == "systeem",
      "page: 'bugos-settings troubleshoot' opens Updates and system > Troubleshoot")
_sys_pages = [k.sleutel for k in next(g for g in mod.GROEPEN if g.sleutel == "systeem").paginas]
klopt(_sys_pages.index("troubleshoot") == _sys_pages.index("over") + 1, f"page: right after About this computer ({_sys_pages})")
klopt(wacht(lambda: page.status_row.titel.text() == "2 problems found"),
      f"page (sample): '2 problems found' ({page.status_row.titel.text()})")
_teksten = [r.titel.text() + " · " + r.uitleg.text() for r in page.problemen.findChildren(bugos_ui.Rij)]
klopt(_teksten == ["Sound · Muted", "Startup · Slow startup"] and page.problemen.isVisibleTo(venster),
      f"page: the problems, with their state ({_teksten})")
# B293: Copy results works once there are results: not while the first check runs, and not when it gave nothing.
_first = mod.Instellingen("troubleshoot")
_fresh = _first.paginas["troubleshoot"]
_fresh.ververs()
_can_copy = [(_fresh.laatste == [], _fresh.kopieer.isEnabled())]
_fresh.toon(None)
_can_copy.append((_fresh.laatste == [], _fresh.kopieer.isEnabled()))
_fresh.toon(st.voorbeeld_uitslagen())
_fresh.copy_results()
_can_copy.append((_fresh.laatste == [], _fresh.kopieer.isEnabled()))
klopt(_can_copy == [(True, False), (True, False), (False, True)] and "Muted" in QApplication.clipboard().text(),
      f"B293: Copy results waits for the first results ({_can_copy})")
_first.close()
_unmute = page.knoppen["controle_geluid"]
klopt([k.text() for k in _unmute] == ["Unmute"] and _unmute[0].property("soort") in ("hoofd", None),
      "page: the problem row has its fix ('Sound · Muted · Unmute')")


def zichtbare_tekst(w) -> list[str]:
    uit = []
    from PySide6.QtWidgets import QAbstractButton, QLabel
    for x in w.findChildren(QLabel) + w.findChildren(QAbstractButton):
        tekst = x.text() if hasattr(x, "text") else ""
        if tekst:
            uit.append(tekst)
    return uit


# Plain OS wording: no first person, no 'for you'.
_bronnen = {
    "page": " ".join(zichtbare_tekst(page)),
    "bugos_troubleshoot.py": (PY / "bugos_troubleshoot.py").read_text(),
    "bugos_settings_troubleshoot.py": (PY / "bugos_settings_troubleshoot.py").read_text(),
    "bugos-help": (ROOT / "system_files/usr/bin/bugos-help").read_text(),
}


def engels(bron: str) -> str:
    """The English strings of t("nl", "en") calls (and the page's text as is)."""
    gevonden = re.findall(r't\(\s*"(?:[^"\\]|\\.)*"\s*,\s*"((?:[^"\\]|\\.)*)"', bron)
    return " ".join(gevonden) if gevonden else bron


for _naam, _bron in _bronnen.items():
    _en = engels(_bron)
    _fout = [w for w in ("I ", "I'", "Let me", "let me", "for you", "For you") if re.search(rf"(^|[^A-Za-z]){re.escape(w)}", _en)]
    klopt(not _fout, f"copy: no first person or 'for you' in {_naam} ({_fout})")

# Real checks in the background: the window keeps responding, then a fix in the background and a new check.
bi.VOORBEELD = False
gerepareerd: list = []


def trage_controle():
    time.sleep(1.0)
    if gerepareerd:
        return ts.Uitslag("Sound", ts.OK, "Working")
    return ts.Uitslag("Sound", ts.PROBLEEM, "Muted", lambda: (time.sleep(0.8), gerepareerd.append(1)), "Unmute")


def eerste_knop():
    """The fix button of the only row (the checks here are test functions: their key is their function name)."""
    return next(k for ks in page.knoppen.values() for k in ks)


ts.CONTROLES = [trage_controle]
begin = time.monotonic()
page.ververs()
klopt(page.bezig and time.monotonic() - begin < 0.5 and page.status_row.titel.text() == "Checking…",
      "page: checking runs in the background ('Checking…')")
klopt(wacht(lambda: page.status_row.titel.text() == "1 problem found"), "page: then '1 problem found'")
knop = eerste_knop()
begin = time.monotonic()
knop.click()
klopt(time.monotonic() - begin < 0.3 and not knop.isEnabled() and knop.text() == "Working…",
      "page: a fix runs in the background, its button says 'Working…'")
klopt(wacht(lambda: gerepareerd == [1] and page.status_row.titel.text() == "No problems found", 15)
      and not page.problemen.isVisibleTo(venster),
      f"page: after the fix it checks again: 'No problems found', no Problems section ({page.status_row.titel.text()})")
_looked_again()
gerepareerd.clear()
ts.CONTROLES = [lambda: ts.Uitslag("Sound", ts.PROBLEEM, "Muted", boem, "Unmute")]
page.ververs()
wacht(lambda: not page.bezig)
eerste_knop().click()
klopt(wacht(lambda: page.melding.tekst.text() == "Couldn't fix it.") and "fix failed: RuntimeError" in journal(),
      f"page: a fix that fails says \"Couldn't fix it.\", the detail goes to the journal ({page.melding.tekst.text()})")
_looked_again()
# A fix that reports its own failure (a refused password, the helper said no): its sentence in the error style,
# never as a green success toast. The real fix, with pkexec answering 126 (Cancel in the polkit dialog).
page.melding.hide()
ts.draai = lambda *cmd, **_kw: (126, "Error executing command as another user: Request dismissed")
ts.CONTROLES = [lambda: ts.Uitslag("Startup", ts.LET_OP, "Slow startup",
                                   acties=[("Don't wait for the network", ts.stop_waiting_for_network)])]
page.ververs()
wacht(lambda: not page.bezig)
eerste_knop().click()
klopt(wacht(lambda: page.melding.isVisible() and page.melding.tekst.text() == "Couldn't change the setting.")
      and page.melding.property("soort") == "fout",
      f"page: a fix that returns its failure is shown as an error ({page.melding.tekst.text()!r}, "
      f"{page.melding.property('soort')!r})")
_looked_again()
page.melding.hide()
ts.CONTROLES = [lambda: ts.Uitslag("Storage", ts.LET_OP, "Low on space", lambda: "Freed 3 GB", "Free up space")]
page.ververs()
wacht(lambda: not page.bezig)
eerste_knop().click()
klopt(wacht(lambda: page.melding.isVisible() and page.melding.tekst.text() == "Freed 3 GB")
      and page.melding.property("soort") == "goed", "page: a fix that worked: its sentence in the success style")
_looked_again()
# B291: most fixes give no answer. When the next check still says the same, the page says that it did not work; not after a
# button that opens a program, and not when the fix helped.
def _after_fix(fix, still: bool) -> tuple[str, str]:
    """Press the fix of 'Sound · Muted': (what the row says after the next check, the message)."""
    page.melding.hide()
    now = ["Muted"]
    ts.CONTROLES = [lambda: ts.Uitslag("Sound", ts.PROBLEEM if now[0] == "Muted" else ts.OK, now[0], fix, "Unmute")]
    page.ververs()
    wacht(lambda: not page.bezig)
    now[0] = "Muted" if still else "Working"
    eerste_knop().click()
    _looked_again()
    return page.laatste[0].tekst, "" if page.melding.isHidden() else page.melding.tekst.text()


_said = {"no help": _after_fix(lambda: None, True), "no help, with output": _after_fix(lambda: (1, "no such device"), True),
         "helped": _after_fix(lambda: None, False), "opened an app": _after_fix(lambda: ts.start("bugos-files"), True)}
klopt(_said == {"no help": ("Muted", "Couldn't fix it."), "no help, with output": ("Muted", "Couldn't fix it."),
                "helped": ("Working", ""), "opened an app": ("Muted", "")},
      f"B291 page: a fix after which the next check says the same: \"Couldn't fix it.\" ({_said})")
# A check that was already looking when you pressed the button says nothing about the fix, and is followed by another one.
page.melding.hide()
_state, _seen = ["Muted"], []


def _slow_check() -> ts.Uitslag:
    was = _state[0]
    _seen.append(was)
    time.sleep(0.1 if len(_seen) == 1 else 2.0)
    return ts.Uitslag("Sound", ts.PROBLEEM if was == "Muted" else ts.OK, was, lambda: _state.__setitem__(0, "Working"), "Unmute")


ts.CONTROLES = [_slow_check]
page.ververs()
wacht(lambda: not page.bezig)
page.ververs()
wacht(lambda: len(_seen) == 2, 2)
eerste_knop().click()
_texts: set = set()
wacht(lambda: (_texts.add(page.melding.tekst.text() if page.melding.isVisible() else ""),
               page.laatste[0].tekst == "Working")[1], 12)
klopt(_texts == {""} and _seen == ["Muted", "Muted", "Working"] and page.laatste[0].tekst == "Working",
      f"B291 page: a fix pressed while a check is running: no message about it, and the page looks once more ({_texts}, {_seen})")
_state[0] = "Muted"
ts.CONTROLES = [lambda: (time.sleep(0.5), ts.Uitslag("Sound", ts.PROBLEEM if _state[0] == "Muted" else ts.OK, _state[0], lambda: (
    time.sleep(1.5), _state.__setitem__(0, "Working")), "Unmute"))[1]]
page.ververs()
wacht(lambda: not page.bezig)
page.ververs()
eerste_knop().click()
wacht(lambda: not page.bezig, 5)
_busy = (page.fixes, eerste_knop().text(), eerste_knop().isEnabled())
klopt(_busy == (1, "Working…", False) and wacht(lambda: page.laatste[0].tekst == "Working" and not page.fixes, 12),
      f"B291 page: a fix that is still busy when that check is done keeps its button ({_busy})")
# B287: a fix that asks first: No runs nothing and gives the button back, Yes runs it.
page.melding.hide()
_asked, _answer, _run = [], [False], []
st.vraag_ja = lambda _parent, *a, **kw: (_asked.append((*a, kw)), _answer[0])[1]
ts.CONTROLES = [lambda: ts.Uitslag("Storage", ts.LET_OP, "Low on space", acties=[("Free up space", lambda: ts.Question(
    "Free up space?", "What goes.", "Free up space", lambda: _run.append(1) or "Freed 3 GB"))])]
page.ververs()
wacht(lambda: not page.bezig)
eerste_knop().click()
wacht(lambda: _asked and not page.fixes, 5)
klopt(_asked == [("Free up space?", "What goes.", "Free up space", {"enter_is_nee": True})] and not _run
      and eerste_knop().isEnabled() and eerste_knop().text() == "Free up space" and page.melding.isHidden(),
      f"B287 page: it asks (Enter is Cancel); Cancel does nothing, and the button is back ({_asked}, {_run})")
_answer[0] = True
eerste_knop().click()
klopt(wacht(lambda: page.melding.isVisible() and page.melding.tekst.text() == "Freed 3 GB") and _run == [1],
      f"B287 page: yes runs it, once ({_run})")
_looked_again()
echt()

# A fix that belongs to another page opens it here: Apps > Repair opens My apps > that app > Advanced options.
import bugos_settings_apps as sa  # noqa: E402

bi.VOORBEELD = True
_geopend: list = []
sa.AppsPagina.options_dialog = lambda self, a: _geopend.append(a["id"])
ts.CONTROLES = [lambda: ts.Uitslag("Apps", ts.LET_OP, "VLC keeps crashing", lambda: None, "Repair",
                                   instelling="mijnapps:org.videolan.VLC")]
bi.VOORBEELD = False
page.ververs()
wacht(lambda: not page.bezig)
bi.VOORBEELD = True   # My apps shows its sample list
eerste_knop().click()
klopt(wacht(lambda: _geopend == ["org.videolan.VLC"]) and venster.open_blad() is venster.paginas["mijnapps"],
      f"page: Repair of an app that keeps crashing opens My apps and its Advanced options ({_geopend})")
QThreadPool.globalInstance().waitForDone(5000)

# Copy results: the text report.
venster.ga_naar("troubleshoot")
page.toon(st.voorbeeld_uitslagen())
page.copy_results()
_klembord = QApplication.clipboard().text()
klopt(_klembord.startswith("BugOS help report") and "Sound" in _klembord and page.melding.tekst.text() == "Results copied.",
      "page: Copy results puts the text report on the clipboard")
klopt(page.report_row.titel.text() == "System report" and page.save_button.text() == "Save report…",
      "page: the System report row with Save report…")
venster.close()

# ================================================================================================== bugos-help ===
_exec: list = []
bh.os.execvp = lambda prog, args: _exec.append((prog, args))
os.environ["WAYLAND_DISPLAY"] = "wayland-0"
bh.main([])
klopt(_exec == [("bugos-settings", ["bugos-settings", "troubleshoot"])],
      f"bugos-help: opens Settings > Troubleshoot ({_exec})")
_desktop = (ROOT / "system_files/usr/share/applications/bugos-help.desktop").read_text()
klopt("Name=Troubleshoot" in _desktop and "Exec=bugos-help" in _desktop,
      "bugos-help.desktop: 'Troubleshoot' in the Start menu")
import contextlib  # noqa: E402
import io  # noqa: E402

bh.alles_controleren = lambda: [ts.Uitslag("Sound", ts.PROBLEEM, "Muted")]
_buf = io.StringIO()
with contextlib.redirect_stdout(_buf):
    bh.main(["--tekst"])
klopt("BugOS help report" in _buf.getvalue() and "Sound: Muted" in _buf.getvalue(),
      f"bugos-help --tekst: the results as text ({_buf.getvalue().splitlines()[:1]})")

# The website names Troubleshoot, not the old "Something is not working" app.
for _pagina in ("index.html", "nl.html"):
    _html = (ROOT / "website" / _pagina).read_text(encoding="utf-8")
    klopt("Something is not working" not in _html and "Er werkt iets niet" not in _html
          and ("Troubleshoot" in _html or "Probleemoplossing" in _html),
          f"website/{_pagina}: names Troubleshoot, not the removed help app")

# ====================================================================================================== polkit ===
# Every pkexec call in Troubleshoot has its own polkit action at that exact program path (and first argument).
# pkexec looks the action up at the resolved path, so never at a link such as /usr/bin/cancel or /usr/bin/cupsenable.
import xml.etree.ElementTree as ET  # noqa: E402

_acties = {}
for _pol in (ROOT / "system_files/usr/share/polkit-1/actions").glob("org.bugos.*.policy"):
    for _a in ET.parse(_pol).getroot().iter("action"):
        _ann = {x.get("key").rsplit(".", 1)[-1]: x.text for x in _a.iter("annotate")}
        _acties[_a.get("id")] = (_ann.get("path"), _ann.get("argv1"))
for _id, _argv1 in (("org.bugos.printers.clear-queue", "printer-clear"), ("org.bugos.printers.resume", "printer-resume"),
                    ("org.bugos.troubleshoot.waitonline", "waitonline-off"), ("org.bugos.troubleshoot.journal", "journal")):
    klopt(_acties.get(_id) == (ts.ROOT_HELPER, _argv1), f"polkit: {_id} is {ts.ROOT_HELPER} {_argv1} ({_acties.get(_id)})")
_links = sorted(p for p, _ in _acties.values() if p in ("/usr/bin/cancel", "/usr/bin/cupsenable", "/usr/sbin/lpadmin"))
klopt(not _links, f"polkit: no action on a program path that is a link in the image ({_links or 'none'})")

print(f"\nFailures: {fouten}")
sys.exit(1 if fouten else 0)
