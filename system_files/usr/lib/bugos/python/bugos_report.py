"""BugOS system report: one archive with what someone helping you needs, without personal files.

Like macOS "Save System Report" and Fedora's `sos report`, but small and as yourself (no root, a few seconds):
Settings > Updates and system > Troubleshoot > Save report, or `bugos-help --report [PATH]`. BugOS never uploads it.

The archive (bugos-report-YYYYMMDD-HHMM.tar.zst, or .zip when you pick that) holds one text file per subject (FILES).
Every file goes through redact() before it is packed: the user names and full names of everybody with an account here,
the computer name, your home folder, MAC, IPv4, IPv6 and e-mail addresses, Wi-Fi network names, serial numbers,
passwords and tokens that a message spells out, and the query part of web addresses.
README.txt lists what is inside and what was removed. A missing program or one that hangs writes "unavailable" into its
file; the report still saves.

Nothing under your home folder is read (only the archive is written there). The system journal needs the wheel, adm
or systemd-journal group; without it, journal-system.txt says so, unless the page got it as an administrator through
/usr/libexec/bugos-troubleshoot-root journal (polkit org.bugos.troubleshoot.journal).
Why not sos report: it needs root, takes minutes and collects configuration that can hold secrets.
"""

from __future__ import annotations

import grp
import io
import ipaddress
import json
import os
import pwd
import re
import shutil
import socket
import subprocess
import tarfile
import time
import zipfile
from collections import deque
from pathlib import Path

from bugos_base import in_place_of, t

UNAVAILABLE = "unavailable"
NEEDS_ADMIN = "Needs an administrator."
TIMEOUT = 20

# (file, what it holds) in the order of README.txt.
FILES = [
    ("checks.txt", "Troubleshoot results"),
    ("image.json", "BugOS image (image-info.json)"),
    ("os-release", "/etc/os-release"),
    ("uname.txt", "Kernel (uname -srvmo)"),
    ("rpm-ostree-status.json", "Deployments (rpm-ostree status --json, without local package names)"),
    ("hardware.txt", "lspci -nnk, lsusb, DMI vendor, product and BIOS (no serial numbers)"),
    ("storage.txt", "lsblk -o NAME,SIZE,TYPE,FSTYPE,FSUSE%,ROTA,TRAN"),
    ("boot.txt", "systemd-analyze time and blame (top 20), systemctl --failed"),
    ("sleep.txt", "Sleep state and the last ten sleeps (bugos-sleep-log)"),
    ("journal-system.txt", "System journal, warnings and errors, this boot and the previous boot"),
    ("journal-bugos.txt", "BugOS's own messages at every level and script errors, this boot and the previous boot"),
    ("journal-user.txt", "Your session's journal, warnings and errors, this boot"),
    ("crashes.txt", "coredumpctl list, last 7 days (no core dumps)"),
    ("audio.txt", "wpctl status"),
    ("display.txt", "kscreen-doctor -o"),
    ("network.txt", "nmcli general and device states (no network names or addresses)"),
    ("apps.txt", "Installed Flatpak apps and versions"),
]
REMOVED = ("user names", "full names", "computer name", "home folder path", "MAC addresses", "IPv4 addresses",
           "IPv6 addresses", "e-mail addresses", "Wi-Fi network names", "serial numbers", "passwords and tokens",
           "the query part of web addresses")
DMI = ("sys_vendor", "product_name", "product_version", "bios_version", "bios_date")
DEPLOYMENT_KEYS = ("id", "osname", "version", "timestamp", "booted", "staged", "pinned", "unlocked", "checksum",
                   "base-checksum", "container-image-reference", "container-image-reference-digest")
GENERIC_HOSTS = {"localhost", "localhost.localdomain", "fedora", "bugos", "bugos-live"}
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-report); never a path in the home folder."""
    extra = os.environ.get("BUGOS_REPORT_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-report", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------------------------- redaction ---

class Redactor:
    """What to remove: the words that identify you, the other people on this computer and the computer itself, plus the
    patterns in redact(). others: (user name, full name) of everybody else with an account here."""

    def __init__(self, user: str = "", full_name: str = "", hosts: tuple[str, ...] = (), home: str = "",
                 others: tuple[tuple[str, str], ...] = ()):
        self.user, self.full_name, self.home, self.others = user, full_name, home, others
        self.hosts = tuple(h for h in hosts if h and h.lower() not in GENERIC_HOSTS)

    @classmethod
    def for_this_computer(cls) -> Redactor:
        try:
            entry = pwd.getpwuid(os.getuid())
            user, full_name, home = entry.pw_name, entry.pw_gecos.split(",")[0].strip(), entry.pw_dir
        except KeyError:
            user, full_name, home = os.environ.get("USER", ""), "", os.environ.get("HOME", "")
        hosts = {socket.gethostname(), socket.gethostname().split(".")[0]}
        for path, key in ((Path("/etc/hostname"), ""), (Path("/etc/machine-info"), "PRETTY_HOSTNAME=")):
            text = read_file(path)
            for line in text.splitlines():
                if key and line.startswith(key):
                    hosts.add(line[len(key):].strip().strip('"'))
                elif not key and line.strip():
                    hosts.add(line.strip())
        # 1000 to 60513: people, also with a systemd-homed account. Below that the accounts of the system itself.
        others = tuple((p.pw_name, p.pw_gecos.split(",")[0].strip()) for p in pwd.getpwall()
                       if 1000 <= p.pw_uid <= 60513 and p.pw_name != user)
        return cls(user, full_name, tuple(sorted(hosts, key=len, reverse=True)),
                   str(Path(os.environ.get("HOME") or home)), others)


def _word(text: str, word: str, replacement: str) -> str:
    """Every whole-word use of `word`, in any case: host names are case-insensitive (a NetBIOS name is upper case,
    'smb://UGUR-PC/share') and a log may write the user name capitalised."""
    return re.sub(r"(?<![\w.-])" + re.escape(word) + r"(?![\w-])", replacement, text, flags=re.IGNORECASE)


def _ipv6(m: re.Match) -> str:
    candidate = m.group(0)
    if candidate.count(":") < 2 or len(candidate) < 3:
        return candidate
    try:
        ipaddress.IPv6Address(candidate)
    except ValueError:
        return candidate
    return "<ipv6>"


def _mapped(m: re.Match) -> str:
    """An IPv4-mapped or -compatible IPv6 address ('::ffff:192.168.1.5') as a whole, before the IPv6 and IPv4 passes
    would each take half of it."""
    try:
        ipaddress.IPv6Address(m.group(0))
    except ValueError:
        return m.group(0)
    return "<ipv6>"


# An IPv4 address ends at anything but a word character or '.<digit>': a sentence may end right after it ('... to
# 192.168.1.23.'), while '1.2.3.4.5' is not an address.
_IPV4_END = r"(?![\w]|\.\d)"
_OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
# A quoted name: the closing quote is the one not followed by a letter, so "'Bob's iPhone'" is one name.
_QUOTED = r"(?<!\w)'(?:[^'\n]|'(?=\w))*'(?!\w)"
_BYTE = "[0-9A-Fa-f]{2}"
# A MAC address as most programs write it; as PipeWire and BlueZ do ('bluez_output.A4_C1_...', 'dev_A4_C1_...'); as
# 'nmcli -t' does ('A4\:C1\:...:bt:'); and in the name of a USB network adapter ('enx00e04c680a1b').
_MACS = (r"(?<![\w:])(?:" + _BYTE + r"[:-]){5}" + _BYTE + r"(?![\w:])",
         r"(?<![0-9A-Za-z])(?:" + _BYTE + r"_){5}" + _BYTE + r"(?![0-9A-Za-z])",
         r"(?<![\w:\\])(?:" + _BYTE + r"\\:){5}" + _BYTE + r"(?!\w)",
         r"(?<=\b(?:enx|wlx))[0-9A-Fa-f]{12}\b")
# What comes before the name of an account, also a short one that is a word elsewhere ('jo', 'al'): sudo's lines,
# 'user=jo', '[owned by unix-user:jo]', 'Failed password for jo', 'uid=1000(jo)'.
_BEFORE_NAME = r"(\]:\s+(?=\S+ : )|\b(?:user(?:name)?|logname|ruser)(?:[=:]\s?| )['\"]?|\bfor |\buid=\d+\()"


def redact(text: str, r: Redactor, ipv4: bool = True) -> str:
    """Remove what identifies you or this computer (REMOVED) from one file's text. ipv4=False: for a file that holds
    version numbers of four parts ('1.0.0.85') and no addresses."""
    homes = {r.home} if r.home else set()
    if r.user:
        homes |= {f"/home/{r.user}", f"/var/home/{r.user}"}
    for h in sorted(homes, key=len, reverse=True):
        if h not in ("", "/"):
            text = re.sub(re.escape(h) + r"(?![\w-]|\.\w)", "~", text)   # not the first half of /home/jansen
    # The folders of everybody else, and the mount of a USB stick (run-media-jan-STICK.mount, a '-' in a name is \x2d).
    text = re.sub(r"(/home/|/run/media/)[\w.+-]*\w", r"\1<user>", text)
    text = re.sub(r"(\brun-media-)[\w.\\]+", r"\1<user>", text)
    # An e-mail address, not a service (user@1000.service) and not a screen mode (3440x1440@164.90): the last part of
    # its domain starts with a letter.
    text = re.sub(r"[\w.+-]+@(?![\w.-]*\.(?:service|socket|target|slice|timer|mount)\b)[\w-]+(?:\.[\w-]+)*"
                  r"\.[^\W\d_][\w-]*", "<email>", text)
    # A password or token that a message spells out, and what a web address carries after '?'.
    text = re.sub(r"(?i)(?<![a-z-])((?:password|passwd|token|secret|api[_-]?key|authorization)\s*[=:]\s*"
                  r"(?:(?:bearer|basic)\s+)?[\"']?)[^\s&\"',;<]+", r"\1<removed>", text)
    text = re.sub(r"(https?://[^\s?#'\"]+)\?[^\s'\"]+", r"\1?<removed>", text)
    for mac in _MACS:
        text = re.sub(mac, "<mac>", text)
    text = re.sub(r"(?<![\w:.])[0-9A-Fa-f:]*:" + _OCTET + r"(?:\." + _OCTET + r"){3}" + _IPV4_END, _mapped, text)
    text = re.sub(r"(?<![\w:.])(?=[0-9A-Fa-f]*:[0-9A-Fa-f]*:)[0-9A-Fa-f:]{2,39}(?![\w:])", _ipv6, text)
    if ipv4:
        text = re.sub(r"(?<![\w.])" + _OCTET + r"(?:\." + _OCTET + r"){3}" + _IPV4_END, "<ipv4>", text)
    # Wi-Fi network names: wpa_supplicant ("SSID 'Home'", "ssid=\"Home\""), NetworkManager (connection names are the
    # network's name by default: "starting connection 'Home'", "set 'Home' (wlp4s0) as default"). A name may hold an
    # apostrophe ("Bob's iPhone"): the closing quote is the one that is not followed by a letter.
    text = re.sub(r"(?i)(\bssid[ =:]+)(['\"])(?:(?!\2).|\2(?=\w))*\2(?!\w)", r"\1\2<ssid>\2", text)
    text = re.sub(r"(?i)(\bssid[=:])(?!['\"<])\S+", r"\1<ssid>", text)
    text = re.sub(r"(?im)^(.*(?:NetworkManager|wpa_supplicant|nm-).*)$",
                  lambda m: re.sub(_QUOTED, "'<redacted>'", m.group(1)), text)
    text = re.sub(r"(?i)(\b(?:SerialNumber|Serial[ _]Number|serial|iSerial)(?:\s*[=:]\s*|\s+\d+\s+))(?!<)[\w./-]{3,}",
                  r"\1<serial>", text)
    # A USB sound device has its serial number in its name: alsa_output.usb-Maker_Model_Y7ABCD1234-00.
    text = re.sub(r"(\busb-[\w.+-]*_)(?=[A-Za-z]*\d)[0-9A-Za-z]{4,}(?=-\d\d\b)", r"\1<serial>", text)
    first = r.full_name.split()[0] if len(r.full_name.split()) > 1 else ""
    for name in (r.full_name, *(full_name for _user, full_name in r.others), first):
        if len(name) >= 3:
            text = _word(text, name, "<name>")
    for user in sorted(filter(None, (r.user, *(other for other, _name in r.others))), key=len, reverse=True):
        text = re.sub(_BEFORE_NAME + re.escape(user) + r"(?![\w-])", r"\1<user>", text)
        text = re.sub(r"(?<![\w.-])" + re.escape(user) + r"(?=@)", "<user>", text)
        if len(user) >= 3:
            text = _word(text, user, "<user>")
    for host in r.hosts:
        if len(host) >= 3:
            text = _word(text, host, "<host>")
        else:
            text = re.sub(r"(?<=@)" + re.escape(host) + r"\b", "<host>", text)
    return text


# ------------------------------------------------------------------------------------------- collecting ---

def read_file(path: Path) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def run(*cmd: str, timeout: int = TIMEOUT) -> str:
    """A program's output in English, or 'unavailable' when it is missing, fails to start or hangs."""
    if not shutil.which(cmd[0]):
        return UNAVAILABLE
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, errors="replace",
                           env={**os.environ, "LC_ALL": "C.UTF-8", "SYSTEMD_COLORS": "0", "NO_COLOR": "1"},
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return UNAVAILABLE
    out = ANSI.sub("", (r.stdout or "") + (r.stderr or ""))
    return out if out.strip() else ("" if r.returncode == 0 else UNAVAILABLE)


def section(title: str, body: str) -> str:
    return f"### {title}\n{body.rstrip()}\n"


def can_read_system_journal() -> bool:
    """Fedora lets root and the wheel, adm and systemd-journal groups read the whole journal."""
    if os.geteuid() == 0:
        return True
    names = set()
    for gid in os.getgroups():
        try:
            names.add(grp.getgrgid(gid).gr_name)
        except KeyError:
            pass
    return bool(names & {"wheel", "adm", "systemd-journal"})


def system_journal_commands() -> list[list[str]]:
    base = ["journalctl", "--no-pager", "-p", "warning", "--no-hostname", "-o", "short-monotonic", "-n", "2000"]
    return [base + ["-b"], base + ["-b", "-1"]]


def system_journal() -> str:
    if not can_read_system_journal():
        return NEEDS_ADMIN
    return "\n".join(section(" ".join(c), run(*c, timeout=30)) for c in system_journal_commands())


# A program of BugOS, by what it was started with; a folder of your own with 'bugos' in its name is not one.
_OWN_PROGRAM = re.compile(r"/usr/(?:bin|libexec)/bugos[-_]|/usr/(?:lib|share)/bugos/")
BUGOS_LINES = 5000


def bugos_journal() -> str:
    """BugOS's own journal lines at every level, and script errors (Python, QML) of any program: what a fault in BugOS
    leaves behind is mostly written below 'warning'. Without journal access this holds your own session only."""
    lines: deque[str] = deque(maxlen=BUGOS_LINES)
    for boot in ("-1", "0"):
        out = run("journalctl", "--no-pager", "--all", "-o", "json", "-b", boot, "-n", "50000", timeout=60)
        if out == UNAVAILABLE and boot == "0":
            return UNAVAILABLE
        for line in out.splitlines():
            try:
                e = json.loads(line)
                message = e["MESSAGE"]
                when = time.localtime(int(e["__REALTIME_TIMESTAMP"]) / 1e6)
            except (ValueError, KeyError, TypeError):
                continue
            if not isinstance(message, str):
                continue
            name = str(e.get("SYSLOG_IDENTIFIER", ""))
            unit = f"{e.get('_SYSTEMD_UNIT', '')} {e.get('_SYSTEMD_USER_UNIT', '')}"
            if (name.startswith("bugos") or "bugos" in unit or _OWN_PROGRAM.search(str(e.get("_CMDLINE", "")))
                    or "Traceback (most recent call last)" in message or ".qml:" in message):
                lines.append(f"{time.strftime('%m-%d %H:%M:%S', when)} {name}[{e.get('_PID', '?')}]: {message}")
    return "\n".join(lines) or "No messages."


def rpm_ostree_status() -> str:
    out = run("rpm-ostree", "status", "--json")
    try:
        data = json.loads(out)
    except ValueError:
        return UNAVAILABLE
    deployments = [{k: d[k] for k in DEPLOYMENT_KEYS if k in d} for d in data.get("deployments", [])]
    return json.dumps({"deployments": deployments}, indent=2) + "\n"


def hardware() -> str:
    dmi = "\n".join(f"{k}: {read_file(Path(os.environ.get('BUGOS_SYS', '/sys')) / 'class/dmi/id' / k).strip()}"
                    for k in DMI)
    return section("lspci -nnk", run("lspci", "-nnk")) + section("lsusb", run("lsusb")) + section("DMI", dmi)


def boot() -> str:
    blame = run("systemd-analyze", "blame", "--no-pager")
    if blame != UNAVAILABLE:
        blame = "\n".join(blame.splitlines()[:20])
    return (section("systemd-analyze time", run("systemd-analyze", "time"))
            + section("systemd-analyze blame (top 20)", blame)
            + section("systemctl --failed", run("systemctl", "--failed", "--no-pager", "--plain")))


def sleep() -> str:
    """The sleep state (/sys/power/mem_sleep) and the last ten sleeps, newest first, as in journalctl -t bugos-sleep."""
    try:
        import bugos_sleep
        kind, lines = bugos_sleep.summary()
        state = bugos_sleep.mem_sleep() or UNAVAILABLE
    except Exception as e:  # noqa: BLE001  the report must always come out
        return f"{UNAVAILABLE} ({type(e).__name__})"
    return (section("Sleep state", state) + section("Problem among the last sleeps", kind or "none")
            + section("Last sleeps", "\n".join(lines) or "No sleeps recorded."))


def collect(include_apps: bool = True, checks: str | None = None, journal: str | None = None) -> dict[str, str]:
    """{file name: text} for every file of FILES, not yet redacted. checks: the Troubleshoot results as text (the
    page has them; otherwise they are run now). journal: the system journal read as an administrator."""
    if checks is None:
        import bugos_troubleshoot
        checks = bugos_troubleshoot.als_tekst(bugos_troubleshoot.alles_controleren())
    image = read_file(Path("/usr/share/bugos/image-info.json")) or UNAVAILABLE
    os_release = read_file(Path("/etc/os-release")) or read_file(Path("/usr/lib/os-release")) or UNAVAILABLE
    files = {
        "checks.txt": checks,
        "image.json": image,
        "os-release": os_release,
        "uname.txt": run("uname", "-srvmo"),
        "rpm-ostree-status.json": rpm_ostree_status(),
        "hardware.txt": hardware(),
        "storage.txt": run("lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,FSUSE%,ROTA,TRAN"),
        "boot.txt": boot(),
        "sleep.txt": sleep(),
        "journal-system.txt": journal if journal is not None else system_journal(),
        "journal-bugos.txt": bugos_journal(),
        "journal-user.txt": run("journalctl", "--user", "--no-pager", "-b", "-p", "warning", "-o", "short-monotonic",
                                "-n", "1000", timeout=30),
        "crashes.txt": run("coredumpctl", "list", "--since=-7d", "--no-pager"),
        "audio.txt": run("wpctl", "status"),
        "display.txt": run("kscreen-doctor", "-o"),
        "network.txt": section("nmcli general", run("nmcli", "-t", "-f", "STATE,CONNECTIVITY,WIFI-HW,WIFI", "general"))
        + section("nmcli device", run("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device")),
        "apps.txt": run("flatpak", "list", "--app", "--columns=application,version,branch,installation")
        if include_apps else "Not included.",
    }
    return {name: files[name] for name, _ in FILES}


def readme(stamp: str) -> str:
    lines = [f"BugOS system report, {stamp}", "", "Files:"]
    lines += [f"  {name:<24} {what}" for name, what in FILES]
    lines += ["", "Removed from every file: " + ", ".join(REMOVED) + ".",
              "No personal files are included. BugOS does not upload this report.", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------- the archive ---

def default_name(now: float | None = None) -> str:
    return time.strftime("bugos-report-%Y%m%d-%H%M.tar.zst", time.localtime(now))


def default_folder() -> Path:
    """Documents (xdg-user-dir DOCUMENTS, else ~/Documents), or the home folder."""
    try:
        r = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=5)
        p = Path(r.stdout.strip())
        if r.returncode == 0 and p.is_dir() and p != Path.home():   # not set up: xdg-user-dir says the home folder
            return p
    except (OSError, subprocess.SubprocessError):
        pass
    documents = Path.home() / "Documents"
    return documents if documents.is_dir() else Path.home()


def _tar_bytes(folder: str, files: dict[str, str], mtime: float) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, text in files.items():
            data = text.encode("utf-8")
            info = tarfile.TarInfo(f"{folder}/{name}")
            info.size, info.mtime, info.mode = len(data), int(mtime), 0o644
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _zstd(data: bytes) -> bytes:
    """zstd compression: the zstd program (in the image), or Python 3.14's compression.zstd."""
    if shutil.which("zstd"):
        r = subprocess.run(["zstd", "-q", "-19", "-c"], input=data, capture_output=True, timeout=120)
        if r.returncode == 0:
            return r.stdout
    try:
        from compression import zstd  # type: ignore[import-not-found]  (Python 3.14)
        return zstd.compress(data)
    except ImportError as e:
        raise OSError("zstd is not available") from e


def write_archive(dest: Path, files: dict[str, str], now: float | None = None) -> Path:
    """Write the archive (.zip by its name, otherwise .tar.zst) with its files in one folder, in one go."""
    now = time.time() if now is None else now
    folder = time.strftime("bugos-report-%Y%m%d-%H%M", time.localtime(now))
    dest = Path(dest)
    with in_place_of(dest) as new:
        if dest.suffix.lower() == ".zip":
            with zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED) as z:
                for name, text in files.items():
                    zi = zipfile.ZipInfo(f"{folder}/{name}", time.localtime(now)[:6])
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(zi, text)
        else:
            new.write_bytes(_zstd(_tar_bytes(folder, files, now)))
    return dest


def build(include_apps: bool = True, checks: str | None = None, journal: str | None = None,
          redactor: Redactor | None = None, now: float | None = None) -> dict[str, str]:
    """Every file of the archive, redacted, plus README.txt."""
    now = time.time() if now is None else now
    redactor = redactor or Redactor.for_this_computer()
    files = {name: redact(text, redactor, ipv4=name != "apps.txt")   # app versions look like IPv4 addresses
             for name, text in collect(include_apps, checks, journal).items()}
    files["README.txt"] = readme(time.strftime("%Y-%m-%d %H:%M", time.localtime(now)))
    return files


def save(dest: str | Path, include_apps: bool = True, checks: str | None = None, journal: str | None = None,
         redactor: Redactor | None = None) -> tuple[Path, int, int]:
    """Collect, redact and write the report. (path, number of files, size in bytes)."""
    now = time.time()
    files = build(include_apps, checks, journal, redactor, now)
    path = write_archive(Path(dest), files, now)
    size = path.stat().st_size
    unavailable = sorted(n for n, text in files.items() if text.strip() in (UNAVAILABLE, NEEDS_ADMIN))
    log(f"report written, {len(files)} files, {size} bytes, {path.suffix.lstrip('.')}"
        + (f", unavailable: {', '.join(unavailable)}" if unavailable else ""))
    return path, len(files), size


def file_list() -> list[str]:
    """For the Details of the save dialog: one line per file, in your language where it matters."""
    return [name for name, _ in FILES] + ["README.txt"]


def summary(system_logs: bool = True) -> str:
    """The one line about what is in the report. system_logs: False for someone without access to the system
    journal who has not chosen to add it (journal-system.txt then says it needs an administrator)."""
    if system_logs:
        return t("Bevat systeemlogboeken en hardwaregegevens. Geen persoonlijke bestanden.",
                 "Includes system logs and hardware details. No personal files.")
    return t("Bevat hardwaregegevens en je eigen logboeken. Geen persoonlijke bestanden.",
             "Includes hardware details and your logs. No personal files.")
