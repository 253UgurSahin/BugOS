#!/usr/bin/env python3
"""Test of the system report (bugos_report; Settings > Troubleshoot > Save report…, and bugos-help --report).

What we check, with fake programs that print a user name, home path, MAC, IPv4, IPv6, e-mail address and Wi-Fi
name (nothing on this computer is read for the report itself):
  - redaction: every one of those is gone from every file, ordinary text (times, versions, 'serial8250') stays;
  - the archive: bugos-report-YYYYMMDD-HHMM.tar.zst (or .zip by its name) with exactly the files of the list and
    README.txt, all in one folder;
  - a program that is missing makes its file say 'unavailable' (and the journal line lists it), never an error;
  - the system journal without access says 'Needs an administrator.';
  - nothing under the home folder is opened except the archive being written (no personal files);
  - the journal line (bugos-report) never has a path of the home folder;
  - the page: Save report… asks (dialog), saves in the background, then 'Report saved' with Show in folder;
    a failure says "Couldn't save the report."

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_report.py
"""

from __future__ import annotations

import builtins
import importlib.machinery
import importlib.util
import io
import json
import os
import pwd
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-report-test-"))
HOME = TMP / "home" / "bugie"
(HOME / "Documents").mkdir(parents=True)
(HOME / ".config").mkdir()
(HOME / "Documents" / "diary.txt").write_text("my secret diary\n")
REPORT_LOG = TMP / "report-journal.log"
os.environ.update(HOME=str(HOME), LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", XDG_CONFIG_HOME=str(HOME / ".config"),
                  XDG_DATA_HOME=str(HOME / ".local/share"), BUGOS_REPORT_LOG=str(REPORT_LOG),
                  BUGOS_SYS=str(TMP / "sys"), QT_QPA_PLATFORM="offscreen", BUGOS_INSTELLINGEN_VOORBEELD="1")
os.environ.pop("LANGUAGE", None)

# Fake programs: each prints something personal, the way the real one would.
BIN = TMP / "bin"
BIN.mkdir()
PERSONAL = {
    "uname": "Linux annas-laptop 6.18.4-200.fc44.x86_64 #1 SMP x86_64 GNU/Linux",
    "lsblk": "NAME SIZE TYPE FSTYPE FSUSE% ROTA TRAN\nnvme0n1 1.8T disk  0 nvme\n/home/bugie/Documents mounted",
    "lspci": "03:00.0 VGA compatible controller [0300]: NVIDIA Corporation AD104 [10de:2782] (rev a1)\n"
             "\tSubsystem: Device SerialNumber=ABC123XYZ\n\tKernel driver in use: nvidia",
    "lsusb": "Bus 001 Device 002: ID 046d:c52b Logitech, Inc. Unifying Receiver\n  iSerial 3 4F3A2B1C",
    "systemd-analyze": "Startup finished in 3.2s (kernel) + 4.8s (initrd) + 20.1s (userspace) = 28.1s",
    "systemctl": "0 loaded units listed.",
    "journalctl": "[ 12.345678] NetworkManager[812]: <info> device (wlp4s0): Activation: starting connection 'Anna Home 5G'\n"
                  "[ 13.000001] wpa_supplicant[900]: wlp4s0: SME: Trying to authenticate with 3c:52:82:aa:bb:cc "
                  "(SSID='Anna Home 5G' freq=5180 MHz)\n"
                  "[ 14.100000] kernel: serial8250: ttyS0 at I/O 0x3f8 (irq = 4, base_baud = 115200) is a 16550A\n"
                  "[ 15.000000] bugie: opened /home/bugie/Documents/diary.txt; mail anna.devries@example.org\n"
                  "[ 16.000000] dhcp4 (wlp4s0): address 192.168.1.23, gateway 192.168.1.1, v6 2a02:a46b:1c2d:0:1e3f::17 "
                  "fe80::1e3f:aaff:fe12:3456\n"
                  "[ 17.000000] Anna de Vries signed in on annas-laptop at 10:00:00; Qt::AlignLeft ok, version 6.18.44",
    "coredumpctl": "TIME PID UID GID SIG COREFILE EXE\nTue 2026-12-15 10:00:00 CET 1234 1000 1000 SIGSEGV present "
                   "/home/bugie/.local/bin/thing",
    "wpctl": "Audio\n ├─ Sinks:\n │  *   48. Anna's Headphones [vol: 0.40]",
    "nmcli": "connected:full:enabled:enabled\nwlp4s0:wifi:connected:Anna Home 5G",
    "flatpak": "org.videolan.VLC\t3.0.21\tstable\tsystem",
    "rpm-ostree": '{"deployments": [{"id": "fedora-1", "version": "44.20261215", "booted": true, '
                  '"origin": "/home/bugie/x", "requested-local-packages": ["x"]}]}',
}
for prog, text in PERSONAL.items():
    (BIN / prog).write_text(f"#!/bin/sh\ncat <<'EOF'\n{text}\nEOF\n")
    (BIN / prog).chmod(0o755)
for real in ("cat", "env", "sh", "zstd", "xdg-user-dir"):
    if shutil.which(real):
        (BIN / real).symlink_to(shutil.which(real))
# No kscreen-doctor: its file must say 'unavailable'.
os.environ["PATH"] = str(BIN)

import bugos_report as report  # noqa: E402

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


# zstd: the real program (in the image, on the CI runner) or Python 3.14's module; without either (an older Python
# on a developer machine) the archive format is checked with a pass-through stand-in.
try:
    from compression import zstd as _pyzstd  # type: ignore[import-not-found]
except ImportError:
    _pyzstd = None
ECHTE_ZSTD = shutil.which("zstd", path=str(BIN)) is not None or _pyzstd is not None
if not ECHTE_ZSTD:
    report._zstd = lambda data: b"FAKEZSTD" + data


def unzstd(data: bytes) -> bytes:
    if not ECHTE_ZSTD:
        assert data.startswith(b"FAKEZSTD")
        return data[len(b"FAKEZSTD"):]
    if shutil.which("zstd", path=str(BIN)):
        return subprocess.run([str(BIN / "zstd"), "-d", "-c"], input=data, capture_output=True, check=True).stdout
    return _pyzstd.decompress(data)


R = report.Redactor(user="bugie", full_name="Anna de Vries", hosts=("annas-laptop",), home=str(HOME))
SECRETS = ["bugie", "Anna de Vries", "annas-laptop", str(HOME), "3c:52:82:aa:bb:cc", "192.168.1.23", "192.168.1.1",
           "2a02:a46b:1c2d:0:1e3f::17", "fe80::1e3f:aaff:fe12:3456", "anna.devries@example.org", "Anna Home 5G",
           "ABC123XYZ", "4F3A2B1C"]

# ================================================================================================== redaction ===
_tekst = report.redact(PERSONAL["journalctl"] + "\n" + PERSONAL["uname"] + "\n" + PERSONAL["lspci"] + "\n"
                       + PERSONAL["lsusb"] + "\nssid=CoffeeShop\n", R)
_over = [s for s in SECRETS if s in _tekst] + (["CoffeeShop"] if "CoffeeShop" in _tekst else [])
klopt(not _over, f"redaction: user name, full name, computer name, home path, MAC, IPv4, IPv6, e-mail, Wi-Fi name and "
                 f"serials are removed ({_over})")
for _blijft in ("10:00:00", "Qt::AlignLeft", "serial8250", "6.18.44", "wlp4s0", "NVIDIA Corporation AD104 [10de:2782]",
                "~/Documents/diary.txt"):
    klopt(_blijft in _tekst, f"redaction: ordinary text stays: {_blijft!r}")
klopt(report.redact("the bo tree, /home/bo/x", report.Redactor(user="bo", home="/home/bo")) == "the bo tree, ~/x",
      "redaction: a user name of 2 letters stays as a word (too common), its home path still goes")
# Common variants that slipped through: an address at the end of a sentence, an IPv4-mapped IPv6 address, a network
# name with an apostrophe, and names in another case (host names are case-insensitive; NetBIOS names are upper case).
_R2 = report.Redactor("ugur", "Ugur Sahin", ("ugur-pc",), "/var/home/ugur")
for _in, _uit in (("Failed to connect to 192.168.1.23.", "Failed to connect to <ipv4>."),
                  ("address ::ffff:192.168.1.5 refused", "address <ipv6> refused"),
                  ("NetworkManager[812]: <info> starting connection 'Bob's iPhone' (uuid 1b2c)",
                   "NetworkManager[812]: <info> starting connection '<redacted>' (uuid 1b2c)"),
                  ("kernel: scan: SSID='Bob's iPhone' freq=5180", "kernel: scan: SSID='<ssid>' freq=5180"),
                  ("mount smb://UGUR-PC/share", "mount smb://<host>/share"),
                  ("kded6: UGUR logged in", "kded6: <name> logged in"),
                  ("session of uGuR opened", "session of <name> opened"),
                  ("version 1.2.3.4.5 and 6.18.44", "version 1.2.3.4.5 and 6.18.44")):
    _echt = report.redact(_in, _R2)
    klopt(_echt == _uit, f"redaction: {_in!r} -> {_uit!r} ({_echt!r})")
# B285: addresses as PipeWire, BlueZ, 'nmcli -t' and the name of a USB network adapter write them, a USB headset with
# its serial number, the other people on this computer, and a short name in the places where only a name can be.
_R3 = report.Redactor("jan", "Jan Smit", ("jan-pc",), "/var/home/jan",
                      others=(("anna", "Anna de Vries"), ("jansen", ""), ("kees-jan", "Kees")))
_R4 = report.Redactor("jo", "Jo", ("pc",), "/home/jo")
for _r, _in, _uit in (
        (_R3, "0. Audio/Sink    bluez_output.A4_C1_38_12_34_56.1", "0. Audio/Sink    bluez_output.<mac>.1"),
        (_R3, "bluetoothd[9]: /org/bluez/hci0/dev_A4_C1_38_12_34_56/fd3 failed",
         "bluetoothd[9]: /org/bluez/hci0/dev_<mac>/fd3 failed"),
        (_R3, "A4\\:C1\\:38\\:65\\:43\\:21:bt:disconnected", "<mac>:bt:disconnected"),
        (_R3, "enx00e04c680a1b:ethernet:connected", "enx<mac>:ethernet:connected"),
        (_R3, "0. Audio/Sink    alsa_output.usb-Focusrite_Scarlett_Solo_USB_Y7ABCD1234-00.HiFi__Line1__sink",
         "0. Audio/Sink    alsa_output.usb-Focusrite_Scarlett_Solo_USB_<serial>-00.HiFi__Line1__sink"),
        (_R3, "systemd[1]: run-media-jan-STICK.mount: Failed", "systemd[1]: run-media-<user>-STICK.mount: Failed"),
        (_R3, "systemd[1]: run-media-kees\\x2djan-STICK.mount: Failed", "systemd[1]: run-media-<user>-STICK.mount: Failed"),
        (_R3, "sudo[22]:   anna : 1 incorrect password attempt ; PWD=/home/anna ; USER=root",
         "sudo[22]:   <user> : 1 incorrect password attempt ; PWD=/home/<user> ; USER=root"),
        (_R3, "sudo[23]:   jansen : 1 incorrect password attempt ; PWD=/var/home/jansen/x ; USER=root",
         "sudo[23]:   <user> : 1 incorrect password attempt ; PWD=/var/home/<user>/x ; USER=root"),
        (_R3, "cannot open /var/home/jan/x or /home/gone.old/y.", "cannot open ~/x or /home/<user>/y."),
        (_R3, "greeting Anna de Vries, kees-jan and jan", "greeting <name>, <user> and <name>"),
        (_R3, "systemd[1]: user@1000.service: Failed", "systemd[1]: user@1000.service: Failed"),
        (_R4, "sudo[21]:       jo : 3 incorrect password attempts ; TTY=pts/0 ; PWD=/home/jo ; USER=root",
         "sudo[21]:       <user> : 3 incorrect password attempts ; TTY=pts/0 ; PWD=~ ; USER=root"),
        (_R4, "PipeWire 'pipewire-0' [1.6.12, jo@pc, cookie:21]", "PipeWire 'pipewire-0' [1.6.12, <user>@<host>, cookie:21]"),
        (_R4, "FAILED to authenticate [owned by unix-user:jo]; user=jo; Failed password for jo from <ipv4>",
         "FAILED to authenticate [owned by unix-user:<user>]; user=<user>; Failed password for <user> from <ipv4>"),
        (_R4, "a pc with 00:1f.0 and a jo-jo", "a pc with 00:1f.0 and a jo-jo")):
    _echt = report.redact(_in, _r)
    klopt(_echt == _uit, f"B285 redaction: {_in!r} -> {_uit!r} ({_echt!r})")
_pw_uid, _pw_all = pwd.getpwuid, pwd.getpwall
_people = [pwd.struct_passwd((n, "x", u, u, g, f"/var/home/{n}", "/bin/bash")) for n, u, g in (
    ("root", 0, "Super User"), ("sddm", 961, "Login"), ("jan", 1000, "Jan Smit"), ("anna", 1001, "Anna de Vries,,,"),
    ("nobody", 65534, "Kernel Overflow User"))]
pwd.getpwuid, pwd.getpwall = (lambda _uid: _people[2]), (lambda: _people)
_ik = report.Redactor.for_this_computer()
pwd.getpwuid, pwd.getpwall = _pw_uid, _pw_all
klopt(_ik.user == "jan" and _ik.others == (("anna", "Anna de Vries"),),
      f"B285: the accounts of the other people on this computer, not of the system ({_ik.others})")

# Seen on a real computer: screen modes taken for e-mail addresses, Steam's version for an IPv4 address.
for _in, _uit in (("Modes:  1:3440x1440@164.90*!  2:3440x1440@143.97", "Modes:  1:3440x1440@164.90*!  2:3440x1440@143.97"),
                  ("mail a.b@example.co.uk now", "mail <email> now"),
                  ("login token=abc123 Authorization: Bearer zz.9 password: hunter2", "login token=<removed> "
                   "Authorization: Bearer <removed> password: <removed>"),
                  ("GET https://host.example/cb?code=1&x=2 done", "GET https://host.example/cb?<removed> done"),
                  ("Failed password for jo", "Failed password for jo")):
    _echt = report.redact(_in, _R2)
    klopt(_echt == _uit, f"redaction: {_in!r} -> {_uit!r} ({_echt!r})")
klopt(report.redact("com.valvesoftware.Steam\t1.0.0.85", R, ipv4=False).endswith("1.0.0.85"),
      "redaction: an app version of four parts stays in the app list")

# BugOS's own lines at every level and script errors; not what other programs say.
_kept_journalctl = (BIN / "journalctl").read_text()


def _entry(message: str, **fields) -> str:
    return json.dumps({"MESSAGE": message, "__REALTIME_TIMESTAMP": "1798800000000000", "_PID": "7", **fields})


_lines = [_entry("game started", SYSLOG_IDENTIFIER="bugos-game-watch", PRIORITY="6"),
          _entry("ValueError: x", SYSLOG_IDENTIFIER="python3", _CMDLINE="python3 /usr/bin/bugos-settings"),
          _entry("file:///usr/share/x/Main.qml:3: TypeError", SYSLOG_IDENTIFIER="plasmashell"),
          _entry("a line of another program", SYSLOG_IDENTIFIER="firefox", _CMDLINE="firefox /home/x/bugos-notes"),
          _entry("unit line", SYSLOG_IDENTIFIER="systemd", _SYSTEMD_USER_UNIT="bugos-captures.service"), "not json"]
(BIN / "journalctl").write_text("#!/bin/sh\ncat <<'EOF'\n" + "\n".join(_lines) + "\nEOF\n")
_own = report.bugos_journal()
klopt(all(x in _own for x in ("game started", "ValueError: x", "Main.qml:3", "unit line"))
      and "another program" not in _own, f"collect: BugOS's own messages and script errors only ({_own!r})")
(BIN / "journalctl").write_text(_kept_journalctl)

# ================================================================================================ collecting ===
# Sleep: the state from /sys/power/mem_sleep and the history of the system-sleep hook (bugos_sleep).
(TMP / "sys" / "power").mkdir(parents=True, exist_ok=True)
(TMP / "sys" / "power" / "mem_sleep").write_text("[s2idle] deep\n")
(TMP / "sleep-state").mkdir()
(TMP / "sleep-state" / "sleep-history.json").write_text(
    '[{"action": "suspend", "state": "s2idle", "duration": 25920, "result": "ok", "battery": [81, 74], "rate": 0.97},'
    ' {"action": "suspend", "result": "failed", "device": "0000:00:14.0", "errno": -16}]')
os.environ["BUGOS_STATE_DIR"] = str(TMP / "sleep-state")
_files = report.build(include_apps=True, checks="Sound: Muted\nTroubleshooting on annas-laptop", journal=None,
                      redactor=R, now=time.mktime((2026, 12, 15, 10, 7, 0, 0, 0, -1)))
klopt("### Sleep state\ns2idle" in _files["sleep.txt"] and "### Problem among the last sleeps\nfailed" in _files["sleep.txt"]
      and _files["sleep.txt"].index("suspend failed: device 0000:00:14.0 errno -16")
      < _files["sleep.txt"].index("suspend s2idle 7h12m ok, battery 81%->74% (0.97%/h)"),
      f"collect: sleep.txt has the sleep state and the last sleeps, newest first ({_files['sleep.txt']!r})")
klopt(list(_files) == report.file_list() and list(_files)[-1] == "README.txt",
      f"collect: exactly the files of the list, then README.txt ({list(_files)})")
klopt(_files["display.txt"].strip() == report.UNAVAILABLE, f"collect: a missing program (kscreen-doctor) says "
                                                           f"'unavailable' ({_files['display.txt'][:40]!r})")
_alles = "\n".join(_files.values())
_over = [s for s in SECRETS if s in _alles]
klopt(not _over, f"collect: nothing personal in any file ({_over})")
klopt('"origin"' not in _files["rpm-ostree-status.json"] and '"version": "44.20261215"' in _files["rpm-ostree-status.json"],
      "collect: rpm-ostree status keeps only the deployment fields that are not personal")
klopt("org.videolan.VLC" in _files["apps.txt"] and
      report.build(include_apps=False, checks="", redactor=R)["apps.txt"] == "Not included.",
      "collect: the app list only with 'Include installed apps'")
klopt("No personal files" in _files["README.txt"] and "MAC addresses" in _files["README.txt"]
      and "does not upload" in _files["README.txt"], "README.txt: says what is in it and what was removed")
_oud = report.can_read_system_journal
report.can_read_system_journal = lambda: False
klopt(report.system_journal() == report.NEEDS_ADMIN, "collect: the system journal without access: 'Needs an administrator.'")
report.can_read_system_journal = _oud

# ============================================================================================ the archive, read ===
opened: list[tuple[str, str]] = []
_echt_open, _echt_io_open, _echt_os_open = builtins.open, io.open, os.open


def _mode(args, kw) -> str:
    return str(args[0] if args else kw.get("mode", "r"))


def spy_open(file, *args, **kw):
    if isinstance(file, (str, os.PathLike)):
        opened.append((os.path.abspath(os.fspath(file)), _mode(args, kw)))
    return _echt_open(file, *args, **kw)


def spy_io_open(file, *args, **kw):
    if isinstance(file, (str, os.PathLike)):
        opened.append((os.path.abspath(os.fspath(file)), _mode(args, kw)))
    return _echt_io_open(file, *args, **kw)


def spy_os_open(path, flags, *args, **kw):
    opened.append((os.path.abspath(os.fspath(path)), "w" if flags & (os.O_WRONLY | os.O_RDWR) else "r"))
    return _echt_os_open(path, flags, *args, **kw)


REPORT_LOG.write_text("")
dest = HOME / "Documents" / report.default_name()
builtins.open, io.open, os.open = spy_open, spy_io_open, spy_os_open
try:
    pad, n, size = report.save(dest, include_apps=True, checks="Sound: Muted", journal=None, redactor=R)
finally:
    builtins.open, io.open, os.open = _echt_open, _echt_io_open, _echt_os_open
klopt(pad == dest and dest.is_file() and n == len(report.file_list()) and size == dest.stat().st_size
      and not list(dest.parent.glob(".*.part")),
      f"save: {dest.name} in Documents, no temporary file left ({n} files, {size} bytes)")
import re  # noqa: E402

klopt(re.fullmatch(r"bugos-report-\d{8}-\d{4}\.tar\.zst", report.default_name()) is not None,
      f"save: the name is bugos-report-YYYYMMDD-HHMM.tar.zst ({report.default_name()})")
_home_geopend = sorted({p for p, _m in opened if p.startswith(str(HOME)) and p != str(dest)
                        and not (os.path.dirname(p) == str(dest.parent) and os.path.basename(p).startswith(f".{dest.name}."))})
klopt(not _home_geopend, f"save: nothing in the home folder is opened but the archive itself ({_home_geopend})")
klopt(all(p != str(HOME / "Documents" / "diary.txt") for p, _m in opened), "save: personal files are never read")
with tarfile.open(fileobj=io.BytesIO(unzstd(dest.read_bytes()))) as tar:
    _namen = tar.getnames()
    _inhoud = {m.name.split("/", 1)[1]: tar.extractfile(m).read().decode() for m in tar.getmembers() if m.isfile()}
_map = dest.name.removesuffix(".tar.zst")
klopt(_namen == [f"{_map}/{f}" for f in report.file_list()],
      f"archive (.tar.zst{'' if ECHTE_ZSTD else ', format only: no zstd here'}): exactly the files, in one folder "
      f"({_namen[:3]}…)")
klopt(not [s for s in SECRETS if s in "\n".join(_inhoud.values())], "archive: nothing personal in it")
_log = REPORT_LOG.read_text()
klopt(_log.startswith(f"report written, {n} files, {size} bytes, zst") and "display.txt" in _log
      and str(HOME) not in _log and "bugie" not in _log,
      f"journal: one line with the count, size and what was unavailable, never a home path ({_log.strip()})")
zdest = HOME / "Documents" / "report.zip"
report.save(zdest, include_apps=False, checks="x", journal="", redactor=R)
with zipfile.ZipFile(zdest) as z:
    _znamen = z.namelist()
klopt(len(_znamen) == len(report.file_list()) and all(n.split("/", 1)[1] in report.file_list() for n in _znamen),
      f"archive (.zip by its name): the same files ({len(_znamen)})")
# B391: a name can be 255 bytes long, and the temporary name beside it was longer than the name itself.
_long = HOME / "Documents" / "long names"
_long.mkdir()
try:
    report.write_archive(_long / ("n" * 251 + ".zip"), {"a.txt": "a"})
except OSError as e:
    print(e)
klopt([len(p.name) for p in _long.iterdir()] == [255], "B391: a report with a name of 255 bytes can be saved")
# B682: saving over a shortcut made a file of the shortcut, and the file that it points to stayed as it was.
_real, _links = HOME / "Documents" / "synced", HOME / "Documents" / "shortcuts"
_real.mkdir()
_links.mkdir()
_after = {}
for _name in ("report.zip", "report.tar.zst"):
    (_real / _name).write_bytes(b"old")
    (_links / _name).symlink_to(_real / _name)
    _said = report.write_archive(_links / _name, {"a.txt": "a"})
    _data = (_real / _name).read_bytes()
    _after[_name] = ((_links / _name).is_symlink(), _data != b"old" and b"/a.txt" in (unzstd(_data) if _name.endswith("zst") else _data),
                     _said == _links / _name)
klopt(set(_after.values()) == {(True, True, True)} and sorted(p.name for d in (_real, _links) for p in d.iterdir()) == sorted(list(_after) * 2),
      f"B682: a report saved over a shortcut goes to the file that it points to ({_after})")

# ======================================================================================================= page ===
lader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" / "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", lader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
lader.exec_module(mod)
import bugos_kiezer  # noqa: E402
import bugos_settings_troubleshoot as st  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
venster = mod.Instellingen("troubleshoot")
venster.show()
page = venster.paginas["troubleshoot"]


def wacht(tot, seconden: float = 15) -> bool:
    eind = time.monotonic() + seconden
    while time.monotonic() < eind:
        app.processEvents()
        if tot():
            return True
        time.sleep(0.02)
    return False


wacht(lambda: not page.bezig)
d = st.ReportDialog(None, can_read_journal=False)
klopt(d.windowTitle() == "Save report" and d.apps.isChecked() and not d.logs.isChecked()
      and d.logs_row.isVisibleTo(d) and not d.details.isVisibleTo(d),
      "dialog: Include installed apps (on), Include system logs (off, only without journal access), Details folded")
d.details_button.click()
klopt(d.details.isVisibleTo(d) and d.details.text().splitlines() == report.file_list(), "dialog: Details lists the files")
klopt("system logs" not in d.summary.text() and d.summary.text() == report.summary(False),
      f"dialog: without journal access and the switch off, the line does not promise system logs ({d.summary.text()})")
d.logs.setChecked(True)
klopt(d.summary.text() == report.summary(True) and "system logs" in d.summary.text(),
      f"dialog: Include system logs on: the line names them ({d.summary.text()})")
d2 = st.ReportDialog(None, can_read_journal=True)
klopt(not d2.logs_row.isVisibleTo(d2) and d2.summary.text() == report.summary(True),
      "dialog: with journal access there is no extra switch, and the line names system logs")

_vraag: list = []
st.ReportDialog.exec = lambda self: QDialog.DialogCode.Accepted
bugos_kiezer.bewaar_als = lambda *a, **kw: (_vraag.append((a, kw)), str(HOME / "Documents" / "mine.tar.zst"))[1]
_gestart: list = []
st.start = lambda *a: _gestart.append(a) or True
page.save_button.click()
klopt(page.save_button.text() == "Saving…" and not page.save_button.isEnabled(), "page: Save report… saves in the background")
klopt(wacht(lambda: page.melding.tekst.text() == "Report saved"), f"page: then 'Report saved' ({page.melding.tekst.text()})")
klopt((HOME / "Documents" / "mine.tar.zst").is_file() and _vraag and _vraag[0][1].get("sleutel") == "bugos-settings/report"
      and str(_vraag[0][0][2]).startswith(str(HOME / "Documents" / "bugos-report-")),
      "page: the BugOS file picker, starting in Documents with bugos-report-<date>.tar.zst")
_knop = [k for k in page.melding.findChildren(st.Knop) if k.text() == "Show in folder"]
if _knop:
    _knop[0].click()
klopt(_gestart == [("bugos-files", str(HOME / "Documents"))], f"page: Show in folder opens Files there ({_gestart})")
# B149: "Include system logs" is on, and the question for the administrator's password is closed (pkexec: 126).
ask, page.ask_report = page.ask_report, lambda: (True, True)
bugos_kiezer.bewaar_als = lambda *a, **kw: str(HOME / "Documents" / "logs.ZIP")   # exactly the name that you chose (B303)
_said = {}
for code in (126, 0):
    (BIN / "pkexec").write_text(f"#!/bin/sh\necho 'kernel: a line of the system'\nexit {code}\n")
    (BIN / "pkexec").chmod(0o755)
    page.save_report()
    wacht(lambda: page.save_button.isEnabled())
    with zipfile.ZipFile(HOME / "Documents" / "logs.ZIP") as z:
        _logs = next(z.read(n).decode() for n in z.namelist() if n.endswith("/journal-system.txt"))
    _said[code] = (page.melding.tekst.text(), _logs.strip())
page.ask_report = ask
klopt(_said == {126: ("Report saved without system logs", "Needs an administrator."),
                0: ("Report saved", "kernel: a line of the system")},
      f"page: without the administrator it says that the system logs are not in the report ({_said})")
bugos_kiezer.bewaar_als = lambda *a, **kw: str(TMP / "no-such-folder" / "r.tar.zst")
REPORT_LOG.write_text("")
page.save_button.click()
klopt(wacht(lambda: page.melding.tekst.text() == "Couldn't save the report.") and page.save_button.isEnabled()
      and "no-such-folder" not in REPORT_LOG.read_text() and "report failed" in REPORT_LOG.read_text(),
      f"page: a failure says \"Couldn't save the report.\" (the journal line has no path) ({REPORT_LOG.read_text().strip()})")
venster.close()

shutil.rmtree(TMP, ignore_errors=True)
print(f"\nFailures: {fouten}")
sys.exit(1 if fouten else 0)
