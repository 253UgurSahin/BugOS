"""BugOS: Windows apps in a Windows virtual machine (libvirt + QEMU/KVM, FreeRDP RemoteApp). No Qt.

For Windows programs that do not work with Wine or Proton (Office with activation, Adobe, business apps that check
the system, tools tied to drivers), BugOS can run a real Windows in a virtual machine and show its apps as normal
windows on the desktop, the way WinApps and winboat do:

  - Set up: the user gives a Windows installation disc image (.iso) they own. BugOS never downloads or ships Windows.
    The image is copied into libvirt's 'default' storage pool, an answer file (autounattend.xml, with the account the
    user chose) goes on a small second disc, and Windows installs itself without questions. The last step of the
    answer file turns on Remote Desktop and RemoteApp and shuts Windows down; that shutdown is the sign that the
    install is done (reconcile()).
  - The VM is a system VM (qemu:///system) on libvirt's NAT network 'default', so the host reaches it by its address.
    Reading its state goes over libvirt's read-only socket (no password). Every change asks for an administrator's
    password (polkit auth_admin_keep, 50-bugos-libvirt.rules). polkit keeps that per process, so each change runs on
    one virsh connection (virsh_batch): the setup asks three times, starting or stopping Windows once; nothing here
    runs as root.
  - Apps: each Windows app gets a Start menu entry (bugos-winvm-<slug>.desktop) that runs 'bugos-windows-vm run
    <slug>': the VM starts when it is off, then FreeRDP opens the app as a seamless RemoteApp window (/app, RAIL).
    'Find apps' runs a small PowerShell script in the VM that lists the Start menu shortcuts of Windows.
  - A .exe that fails in Wine, or that is known to need Windows (needs-windows.txt), can be run in the VM from the
    install window (bugos-exe -> 'bugos-windows-vm run-file').

The Windows account's password is kept in the user's Secret Service (org.freedesktop.secrets: KWallet on Plasma),
through secret-tool with the password on stdin. Only when that is not reachable (no session bus, a locked wallet the
user did not open) does it stay in config.json (0600); it moves to the Secret Service the next time it is read.

The page is Settings > Apps and gaming > Windows apps (bugos_settings_windows_vm); the command is
/usr/bin/bugos-windows-vm. Diagnostics go to the journal (journalctl -t bugos-windows-vm), never on screen.
Tested with fake virsh, virt-install, xfreerdp and secret-tool in tools/test_windows_vm.py.
"""

from __future__ import annotations

import base64
import fcntl
import fnmatch
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from bugos_desktop import forget_startup

# ----------------------------------------------------------------------------------------------- constants ---

VM_NAME = "bugos-windows"
URI = "qemu:///system"
POOL = "default"
POOL_DIR = "/var/lib/libvirt/images"
NETWORK = "default"
DISK_VOL = "bugos-windows.qcow2"
ISO_VOL = "bugos-windows-install.iso"
UNATTEND_VOL = "bugos-windows-unattend.iso"
# The two install discs, so finish_install() can take them out again.
ISO_TARGET, UNATTEND_TARGET = "sdb", "sdc"
COMPUTER_NAME = "BUGOS-WINDOWS"   # at most 15 characters (NetBIOS)
RDP_PORT = 3389

# Choices on the setup dialog and the page. RAM in GiB, disk in GB (qcow2: it only takes what Windows writes).
MEMORY_CHOICES = (4, 6, 8, 12, 16, 24, 32)
CPU_CHOICES = (2, 4, 6, 8, 12, 16)
DISK_CHOICES = (64, 80, 128, 256)
DEFAULT_DISK_GB = 80
# Windows itself needs this much room in the pool on top of the copied disc image (the disk grows to ~20-30 GB).
SPACE_NEEDED_GB = 30
# A finished Windows 10/11 install is at least this big on its disk; a smaller disk after the VM stopped means the
# install did not get far (stopped by hand, or the disc never booted).
INSTALLED_MIN_BYTES = 8 * 1024 ** 3
# Ten minutes after the start and still nothing on the disk: the installation disc did not boot.
BOOT_CHECK_S = 600
BOOT_MIN_BYTES = 512 * 1024 ** 2
INSTALL_TIMEOUT_S = 3 * 3600

# Microsoft's generic installation key for Windows 10/11 Pro. It only picks the edition on a multi-edition disc (Home
# has no Remote Desktop host, so RemoteApp needs Pro or higher); it does not activate Windows. The user activates with
# their own licence in Windows, or types their own key in the setup dialog.
GENERIC_PRO_KEY = "VK7JG-NPHTM-C97JM-9MPGT-3V66T"

# Test hooks: every outside program can be replaced by a fake (tools/test_windows_vm.py).
KVM_DEVICE = os.environ.get("BUGOS_KVM_DEVICE", "/dev/kvm")
VIRSH = os.environ.get("BUGOS_VIRSH", "virsh")
VIRT_INSTALL = os.environ.get("BUGOS_VIRT_INSTALL", "virt-install")
VIRT_XML = os.environ.get("BUGOS_VIRT_XML", "virt-xml")
VIRT_VIEWER = os.environ.get("BUGOS_VIRT_VIEWER", "virt-viewer")
SECRET_TOOL = os.environ.get("BUGOS_SECRET_TOOL", "secret-tool")
NEEDS_WINDOWS = Path(os.environ.get("BUGOS_NEEDS_WINDOWS", "/usr/share/bugos/needs-windows.txt"))
FREERDP_NAMES = ("xfreerdp3", "xfreerdp")   # RemoteApp (RAIL) needs the X11 client; it runs under XWayland
ISO_TOOLS = (("xorriso", ["-as", "mkisofs"]), ("genisoimage", []), ("mkisofs", []))

LOG_TAG = "bugos-windows-vm"

# The Secret Service item of the Windows password: these attributes find it, the label names it in KWalletManager.
SECRET_APP = "bugos-windows-vm"
SECRET_LABEL = "Windows apps (BugOS)"
# A locked wallet asks the user to open it; give them time before falling back.
SECRET_TIMEOUT_S = 120


def log(line: str) -> None:
    """A line for the journal (journalctl -t bugos-windows-vm); BUGOS_WINVM_LOG: also to this file (tests)."""
    extra = os.environ.get("BUGOS_WINVM_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog(LOG_TAG, 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never fails
        pass


# ----------------------------------------------------------------------------------------------- folders ---

def _xdg(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or Path.home() / default)


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "bugos" / "windows-vm"


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share") / "bugos" / "windows-vm"


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache") / "bugos" / "windows-vm"


def applications_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share") / "applications"


def config_file() -> Path:
    return config_dir() / "config.json"


def state_file() -> Path:
    return config_dir() / "state.json"


# ------------------------------------------------------------------------------------------- is it there ---

def kvm_available() -> bool:
    return os.path.exists(KVM_DEVICE)


def freerdp() -> tuple[str, int] | None:
    """(program, major version) of the FreeRDP X11 client, or None. FreeRDP 3 is the default; 2 still works."""
    override = os.environ.get("BUGOS_FREERDP")
    names = (override,) if override else FREERDP_NAMES
    for name in names:
        path = shutil.which(name)
        if not path:
            continue
        major = 3
        if name.endswith("3"):
            return path, 3
        try:
            out = subprocess.run([path, "/version"], capture_output=True, text=True, timeout=10).stdout
            m = re.search(r"version\s+(\d+)\.", out)
            major = int(m.group(1)) if m else 3
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        return path, major
    return None


def missing_tools() -> list[str]:
    """The programs this feature needs that are not on this computer (the image ships them: packages.txt)."""
    missing = [p for p in (VIRSH, VIRT_INSTALL) if not shutil.which(p)]
    if freerdp() is None:
        missing.append("xfreerdp")
    return missing


def unsupported_reason() -> str:
    """'' when this PC can run the Windows VM; else why not, for the journal (the page is then hidden)."""
    if not kvm_available():
        return (f"no {KVM_DEVICE}: the processor has no hardware virtualization, or it is off in the firmware "
                "(AMD-V/SVM or Intel VT-x)")
    missing = missing_tools()
    if missing:
        return "missing programs: " + ", ".join(missing)
    return ""


def supported() -> bool:
    return not unsupported_reason()


# ---------------------------------------------------------------------------------------- configuration ---

def _write_private(path: Path, text: str) -> None:
    """Write a file only the user can read (it can hold the Windows password), atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def read_config() -> dict:
    """{'user', 'share_home', 'apps': [...], 'known': [...]}; {} when there is none. 'password' only when the
    Secret Service could not take it (see account())."""
    try:
        data = json.loads(config_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_config(data: dict) -> None:
    _write_private(config_file(), json.dumps(data, indent=2, ensure_ascii=False))


def update_config(**changes) -> dict:
    data = read_config()
    data.update(changes)
    write_config(data)
    return data


# ------------------------------------------------------------------------------------------ the password ---

def _secret(args: list[str], stdin: str | None = None) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of secret-tool; 127 when it is not there or does not answer. The password only
    ever goes over stdin and comes back on stdout, never in argv."""
    tool = shutil.which(SECRET_TOOL)
    if not tool:
        return 127, "", f"{SECRET_TOOL} is not installed"
    try:
        p = subprocess.run([tool, *args], input=stdin, capture_output=True, text=True, timeout=SECRET_TIMEOUT_S,
                           stdin=None if stdin is not None else subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 127, "", f"no answer within {SECRET_TIMEOUT_S} s"
    except (OSError, subprocess.SubprocessError) as e:
        return 127, "", str(e)


def _why(err: str, code: int) -> str:
    return (err or "").strip().splitlines()[-1][:200] if (err or "").strip() else f"exit {code}"


def secret_store(user: str, password: str) -> bool:
    """Put the Windows password in the Secret Service (it replaces an item with the same attributes)."""
    code, _o, err = _secret(["store", f"--label={SECRET_LABEL}", "application", SECRET_APP, "user", user],
                            stdin=password)
    if code != 0:
        log(f"password: the Secret Service did not take it ({_why(err, code)}); it stays in config.json (0600)")
    return code == 0


def secret_lookup(user: str) -> str | None:
    """The Windows password from the Secret Service: '' when it has none, None when it could not be asked."""
    code, out, err = _secret(["lookup", "application", SECRET_APP, "user", user])
    if code == 0:
        return out   # secret-tool adds no newline when its output is not a terminal
    if code == 1 and not err.strip():
        return ""    # no such item
    log(f"password: could not read it from the Secret Service ({_why(err, code)})")
    return None


def secret_clear() -> None:
    """Remove every Windows password BugOS put in the Secret Service."""
    code, _o, err = _secret(["clear", "application", SECRET_APP])
    if code != 0 and (code != 1 or err.strip()):   # 1 without a message: nothing to remove
        log(f"password: could not remove it from the Secret Service ({_why(err, code)})")


def save_account(user: str, password: str) -> bool:
    """Keep the Windows account: the name in config.json, the password in the Secret Service, or in config.json
    (0600) when that is not reachable. True when the password is in the Secret Service."""
    secret_clear()   # an item of an earlier account name
    stored = secret_store(user, password)
    data = read_config()
    data.update(user=user, share_home=data.get("share_home", True))
    if stored:
        data.pop("password", None)
    else:
        data["password"] = password
    write_config(data)
    return stored


def account() -> tuple[str, str]:
    """(user, password) of the Windows account. A password still in config.json (an older BugOS, or the Secret
    Service was not reachable when it was saved) moves to the Secret Service now, and out of the file."""
    cfg = read_config()
    user, plain = cfg.get("user", ""), cfg.get("password", "")
    if plain:
        if user and secret_store(user, plain):
            cfg = read_config()
            if cfg.get("password") == plain:
                cfg.pop("password")
                write_config(cfg)
            log("password: moved from config.json to the Secret Service")
        return user, plain
    if not user:
        return "", ""
    password = secret_lookup(user)
    if password == "":
        log("password: the Secret Service gave no Windows password for this account (none, or the wallet stayed "
            "locked)")
    return user, password or ""


def read_state() -> dict:
    """The setup's progress: {'phase': 'copying'|'installing'|'ready'|'failed', 'percent', 'error', 'since'}."""
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(phase: str, **extra) -> dict:
    data = {"phase": phase, "updated": time.time(), **extra}
    _write_private(state_file(), json.dumps(data))
    return data


# ---------------------------------------------------------------------------------------------- libvirt ---

def _run_virsh(argv: list[str], timeout: int) -> tuple[int, str, str]:
    try:
        p = subprocess.run([VIRSH, *argv], capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return 127, "", str(e)


def virsh(*args: str, timeout: int = 300) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of one change on the system libvirt (asks for the administrator password). The
    timeout leaves room to type it. Never raises."""
    return _run_virsh(["-c", URI, *args], timeout)


def virsh_ro(*args: str, timeout: int = 60) -> tuple[int, str, str]:
    """virsh on libvirt's read-only socket: every local account may read, so polling never asks for a password."""
    return _run_virsh(["-r", "-c", URI, *args], timeout)


def batch_line(commands: list[tuple[str, ...]]) -> str:
    """Several virsh commands as one argument: 'a x ; b y' (virsh quotes like a shell)."""
    return " ; ".join(" ".join(shlex.quote(str(a)) for a in c) for c in commands)


def virsh_batch(commands: list[tuple[str, ...]], timeout: int = 600) -> tuple[int, str, str]:
    """Several changes on one connection, so the administrator password is asked once (polkit keeps it per process).
    virsh goes on after a command that fails and exits with the last one's code: callers check the outcome with
    read-only queries."""
    if not commands:
        return 0, "", ""
    return _run_virsh(["-c", URI, batch_line(commands)], timeout)


def parse_domstate(text: str) -> str:
    """virsh domstate -> 'running', 'stopped', 'paused', 'stopping' or 'starting'."""
    s = (text or "").strip().splitlines()[0].strip().lower() if (text or "").strip() else ""
    if s in ("running", "idle", "blocked"):
        return "running"
    if s in ("in shutdown",):
        return "stopping"
    if s in ("paused", "pmsuspended"):
        return "paused"
    return "stopped"


def parse_dominfo(text: str) -> dict:
    """virsh dominfo -> {'memory_mib': int, 'vcpus': int}."""
    out = {"memory_mib": 0, "vcpus": 0}
    for line in (text or "").splitlines():
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "max memory":
            m = re.match(r"(\d+)\s*kib", value.lower())
            if m:
                out["memory_mib"] = int(m.group(1)) // 1024
        elif key == "cpu(s)" and value.isdigit():
            out["vcpus"] = int(value)
    return out


def parse_vol_info(text: str) -> tuple[int, int]:
    """virsh vol-info --bytes -> (capacity, allocation) in bytes."""
    found = {}
    for line in (text or "").splitlines():
        key, _, value = line.partition(":")
        m = re.match(r"\s*(\d+)", value)
        if m:
            found[key.strip().lower()] = int(m.group(1))
    return found.get("capacity", 0), found.get("allocation", 0)


def parse_domifaddr(text: str) -> str:
    """virsh domifaddr -> the first IPv4 address ('' when none)."""
    for line in (text or "").splitlines():
        m = re.search(r"\bipv4\s+(\d+\.\d+\.\d+\.\d+)", line)
        if m:
            return m.group(1)
    return ""


def defined() -> bool:
    return virsh_ro("dominfo", VM_NAME)[0] == 0


def domstate() -> str:
    code, out, _ = virsh_ro("domstate", VM_NAME)
    return parse_domstate(out) if code == 0 else "none"


def vol_usage(vol: str) -> tuple[int, int]:
    code, out, _ = virsh_ro("vol-info", "--pool", POOL, vol, "--bytes", timeout=20)
    return parse_vol_info(out) if code == 0 else (0, 0)


def disk_usage() -> tuple[int, int]:
    return vol_usage(DISK_VOL)


def address() -> str:
    for source in ("lease", "arp"):
        code, out, _ = virsh_ro("domifaddr", VM_NAME, "--source", source)
        ip = parse_domifaddr(out) if code == 0 else ""
        if ip:
            return ip
    return ""


@dataclass
class Status:
    """What the page shows. phase: 'none' (not set up), 'copying', 'installing', 'ready' or 'failed'."""

    phase: str = "none"
    state: str = "none"        # running, stopped, paused, stopping, none (no VM)
    percent: int = 0           # copying the disc image
    error: str = ""            # failed: an error code (see the page's error_text)
    memory_mib: int = 0
    vcpus: int = 0
    disk_capacity: int = 0
    disk_used: int = 0
    apps: list = field(default_factory=list)


def sample_status() -> Status:
    """Screenshots and tests (BUGOS_INSTELLINGEN_VOORBEELD): a VM that is set up and running."""
    return Status("ready", "running", 100, "", 8192, 4, 80 * 1000 ** 3, 23 * 1000 ** 3, sample_apps())


def sample_apps() -> list[dict]:
    return [{"slug": "word", "name": "Word", "path": r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"},
            {"slug": "excel", "name": "Excel", "path": r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE"},
            {"slug": "photoshop", "name": "Adobe Photoshop 2025",
             "path": r"C:\Program Files\Adobe\Adobe Photoshop 2025\Photoshop.exe"}]


def status() -> Status:
    """The VM's state, after reconcile() (an install that ended is finished here too)."""
    st = read_state()
    phase = st.get("phase", "none")
    is_defined = defined()
    if not is_defined and phase in ("installing", "ready"):
        # Deleted outside BugOS (virt-manager, virsh undefine): not set up any more.
        log(f"the VM {VM_NAME} is gone; state {phase} -> none")
        clear_state()
        phase = "none"
    state = domstate() if is_defined else "none"
    if phase == "installing":
        phase = reconcile(state)
        st = read_state()
    out = Status(phase=phase, state=state, percent=int(st.get("percent", 0) or 0), error=str(st.get("error", "")),
                 apps=apps())
    if is_defined:
        code, info, _ = virsh_ro("dominfo", VM_NAME)
        if code == 0:
            d = parse_dominfo(info)
            out.memory_mib, out.vcpus = d["memory_mib"], d["vcpus"]
        out.disk_capacity, out.disk_used = disk_usage()
    elif phase not in ("copying", "failed"):
        out.phase = "none"
    return out


def clear_state() -> None:
    try:
        state_file().unlink()
    except OSError:
        pass


def reconcile(state: str) -> str:
    """While installing: the VM stopped with Windows on its disk -> finish the install; stopped with (almost) nothing
    on it, or no progress at all after BOOT_CHECK_S -> failed. Returns the phase."""
    st = read_state()
    _cap, used = disk_usage()
    since = float(st.get("since", 0) or 0)
    if state == "stopped":
        if used >= INSTALLED_MIN_BYTES:
            # Settings and the setup both watch the install: only one takes the discs out (one password prompt).
            config_dir().mkdir(parents=True, exist_ok=True)
            with open(config_dir() / "finish.lock", "w") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    return "installing"
                if read_state().get("phase") == "ready":
                    return "ready"
                return "ready" if finish_install() else "failed"
        log(f"install: the VM stopped with only {used} bytes on its disk")
        write_state("failed", error="install")
        return "failed"
    if state == "running" and since and time.time() - since > BOOT_CHECK_S and used < BOOT_MIN_BYTES:
        log(f"install: {used} bytes on the disk after {BOOT_CHECK_S} s: the installation disc did not boot")
        write_state("failed", error="boot")
        return "failed"
    if since and time.time() - since > INSTALL_TIMEOUT_S:
        log("install: still not done after three hours")
        write_state("failed", error="timeout")
        return "failed"
    return "installing"


def finish_install() -> bool:
    """Take the two install discs out of the VM and delete their copies (one connection); the VM is ready."""
    code, _o, err = virsh_batch([("detach-disk", VM_NAME, t, "--config") for t in (ISO_TARGET, UNATTEND_TARGET)]
                                + [("vol-delete", "--pool", POOL, v) for v in (ISO_VOL, UNATTEND_VOL)])
    if code != 0 or err.strip():
        log(f"finish: {err.strip()}")
    write_state("ready", finished=time.time())
    log("install: Windows is ready")
    return True


# ------------------------------------------------------------------------------------ the install disc ---

def iso_label(path: str | Path) -> str:
    """The volume label of an ISO 9660 image ('' when it is none)."""
    try:
        with open(path, "rb") as f:
            f.seek(32768)
            pvd = f.read(72)
    except OSError:
        return ""
    if len(pvd) < 72 or pvd[1:6] != b"CD001":
        return ""
    return pvd[40:72].decode("ascii", "replace").strip()


def check_iso(path: str | Path) -> str:
    """'' for a usable Windows disc image; else 'missing', 'not-iso' or 'arm' (an ARM64 Windows)."""
    p = Path(path)
    if not p.is_file():
        return "missing"
    label = iso_label(p)
    if not label:
        return "not-iso"
    if re.search(r"A64FRE", label, re.I):
        return "arm"
    return ""


def iso_language(label: str) -> str:
    """Microsoft's discs carry their language in the label ('CCCOMA_X64FRE_NL-NL_DV9' -> 'nl-NL'); Setup must be told
    a language that is on the disc. Unknown -> en-US."""
    m = re.search(r"_([A-Za-z]{2})-([A-Za-z]{2,4})_", label or "")
    return f"{m.group(1).lower()}-{m.group(2).upper()}" if m else "en-US"


RESERVED_USERS = {"administrator", "guest", "defaultaccount", "wdagutilityaccount", "system", "none", "everyone"}


def valid_user(name: str) -> bool:
    """A local Windows account name: 1-20 characters, none of "/\\[]:;|=,+*?<>@ and no names Windows keeps."""
    if not name or len(name) > 20 or name != name.strip() or name.endswith("."):
        return False
    if any(c in name for c in '"/\\[]:;|=,+*?<>@') or any(ord(c) < 32 for c in name):
        return False
    return name.lower() not in RESERVED_USERS and not name.replace(" ", "").isdigit()


def valid_product_key(key: str) -> bool:
    return not key or re.fullmatch(r"[A-Za-z0-9]{5}(-[A-Za-z0-9]{5}){4}", key) is not None


def suggested_user() -> str:
    """The Linux login name when Windows takes it, else 'User'."""
    name = os.environ.get("USER") or ""
    return name if valid_user(name) else "User"


def _first_logon_commands() -> list[str]:
    """What runs once, at the first sign-in, before Windows shuts down. Language-independent (no localized names)."""
    ts = r"HKLM\SYSTEM\CurrentControlSet\Control\Terminal Server"
    policy = r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services"
    allow = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Terminal Server\TSAppAllowList"
    return [
        # Remote Desktop on, through the firewall (the group by its resource name, the same in every language).
        f'reg add "{ts}" /v fDenyTSConnections /t REG_DWORD /d 0 /f',
        'powershell -NoProfile -Command "Enable-NetFirewallRule -Group \'@FirewallAPI.dll,-28752\'"',
        # RemoteApp for any program (no allow list), like WinApps.
        f'reg add "{allow}" /v fDisabledAllowList /t REG_DWORD /d 1 /f',
        f'reg add "{policy}" /v fAllowUnlistedRemotePrograms /t REG_DWORD /d 1 /f',
        # The host's time zone for the session.
        f'reg add "{policy}" /v fEnableTimeZoneRedirection /t REG_DWORD /d 1 /f',
        # A VM never sleeps or hibernates; the power button (virsh shutdown) shuts down.
        "powercfg /change standby-timeout-ac 0",
        "powercfg /change monitor-timeout-ac 0",
        "powercfg /hibernate off",
        "powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS PBUTTONACTION 3",
        "powercfg /setactive SCHEME_CURRENT",
        # Done: the host sees the VM stop and finishes the setup (reconcile).
        'shutdown /s /t 20 /c "BugOS"',
    ]


def autounattend(user: str, password: str, language: str = "en-US", product_key: str = "") -> str:
    """The answer file for an install without questions (Windows 10 and 11, x64, UEFI): wipe disk 0, the edition
    of the key, a local administrator account, no online account screens, Remote Desktop on at the end."""
    u, pw, lang = escape(user), escape(password), escape(language)
    key = escape(product_key or GENERIC_PRO_KEY)
    arch = 'processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS"'
    labconfig = [  # a safety net when the firmware has no TPM or Secure Boot after all
        r"reg add HKLM\SYSTEM\Setup\LabConfig /v BypassTPMCheck /t REG_DWORD /d 1 /f",
        r"reg add HKLM\SYSTEM\Setup\LabConfig /v BypassSecureBootCheck /t REG_DWORD /d 1 /f",
        r"reg add HKLM\SYSTEM\Setup\LabConfig /v BypassRAMCheck /t REG_DWORD /d 1 /f",
    ]
    pe_cmds = "".join(
        f'<RunSynchronousCommand wcm:action="add"><Order>{i}</Order><Path>{escape(c)}</Path></RunSynchronousCommand>'
        for i, c in enumerate(labconfig, 1))
    logon = "".join(
        f'<SynchronousCommand wcm:action="add"><Order>{i}</Order><CommandLine>{escape(c)}</CommandLine>'
        f"</SynchronousCommand>" for i, c in enumerate(_first_logon_commands(), 1))
    nro = r"reg add HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\OOBE /v BypassNRO /t REG_DWORD /d 1 /f"
    return f"""<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
  <settings pass="windowsPE">
    <component name="Microsoft-Windows-International-Core-WinPE" {arch}>
      <SetupUILanguage><UILanguage>{lang}</UILanguage></SetupUILanguage>
      <InputLocale>{lang}</InputLocale><SystemLocale>{lang}</SystemLocale>
      <UILanguage>{lang}</UILanguage><UserLocale>{lang}</UserLocale>
    </component>
    <component name="Microsoft-Windows-Setup" {arch}>
      <DiskConfiguration>
        <Disk wcm:action="add">
          <DiskID>0</DiskID><WillWipeDisk>true</WillWipeDisk>
          <CreatePartitions>
            <CreatePartition wcm:action="add"><Order>1</Order><Type>EFI</Type><Size>300</Size></CreatePartition>
            <CreatePartition wcm:action="add"><Order>2</Order><Type>MSR</Type><Size>16</Size></CreatePartition>
            <CreatePartition wcm:action="add">
              <Order>3</Order><Type>Primary</Type><Extend>true</Extend>
            </CreatePartition>
          </CreatePartitions>
          <ModifyPartitions>
            <ModifyPartition wcm:action="add">
              <Order>1</Order><PartitionID>1</PartitionID><Label>System</Label><Format>FAT32</Format>
            </ModifyPartition>
            <ModifyPartition wcm:action="add"><Order>2</Order><PartitionID>2</PartitionID></ModifyPartition>
            <ModifyPartition wcm:action="add">
              <Order>3</Order><PartitionID>3</PartitionID><Label>Windows</Label><Letter>C</Letter><Format>NTFS</Format>
            </ModifyPartition>
          </ModifyPartitions>
        </Disk>
      </DiskConfiguration>
      <ImageInstall><OSImage>
        <InstallTo><DiskID>0</DiskID><PartitionID>3</PartitionID></InstallTo>
        <InstallToAvailablePartition>false</InstallToAvailablePartition>
      </OSImage></ImageInstall>
      <UserData>
        <AcceptEula>true</AcceptEula><FullName>{u}</FullName><Organization></Organization>
        <ProductKey><Key>{key}</Key><WillShowUI>OnError</WillShowUI></ProductKey>
      </UserData>
      <RunSynchronous>{pe_cmds}</RunSynchronous>
    </component>
  </settings>
  <settings pass="specialize">
    <component name="Microsoft-Windows-Shell-Setup" {arch}>
      <ComputerName>{COMPUTER_NAME}</ComputerName>
    </component>
    <component name="Microsoft-Windows-Deployment" {arch}>
      <RunSynchronous>
        <RunSynchronousCommand wcm:action="add"><Order>1</Order><Path>{escape(nro)}</Path></RunSynchronousCommand>
      </RunSynchronous>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-International-Core" {arch}>
      <InputLocale>{lang}</InputLocale><SystemLocale>{lang}</SystemLocale>
      <UILanguage>{lang}</UILanguage><UserLocale>{lang}</UserLocale>
    </component>
    <component name="Microsoft-Windows-Shell-Setup" {arch}>
      <OOBE>
        <HideEULAPage>true</HideEULAPage><HideOEMRegistrationScreen>true</HideOEMRegistrationScreen>
        <HideOnlineAccountScreens>true</HideOnlineAccountScreens><HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE>
        <HideLocalAccountScreen>true</HideLocalAccountScreen><ProtectYourPC>3</ProtectYourPC>
      </OOBE>
      <UserAccounts><LocalAccounts>
        <LocalAccount wcm:action="add">
          <Name>{u}</Name><DisplayName>{u}</DisplayName><Group>Administrators</Group>
          <Password><Value>{pw}</Value><PlainText>true</PlainText></Password>
        </LocalAccount>
      </LocalAccounts></UserAccounts>
      <AutoLogon>
        <Enabled>true</Enabled><Username>{u}</Username><LogonCount>1</LogonCount>
        <Password><Value>{pw}</Value><PlainText>true</PlainText></Password>
      </AutoLogon>
      <FirstLogonCommands>{logon}</FirstLogonCommands>
    </component>
  </settings>
</unattend>
"""


def iso_tool() -> list[str] | None:
    override = os.environ.get("BUGOS_ISO_TOOL")
    if override:
        return [override]
    for name, args in ISO_TOOLS:
        path = shutil.which(name)
        if path:
            return [path, *args]
    return None


def make_unattend_iso(xml: str, out: Path) -> bool:
    """A small disc with autounattend.xml at its root (Windows Setup looks on every disc for it)."""
    tool = iso_tool()
    if tool is None:
        log("unattend: no xorriso, genisoimage or mkisofs")
        return False
    with tempfile.TemporaryDirectory(prefix="bugos-unattend-") as d:
        Path(d, "autounattend.xml").write_text(xml, encoding="utf-8")
        try:
            p = subprocess.run([*tool, "-quiet", "-J", "-r", "-V", "UNATTEND", "-o", str(out), d],
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            log(f"unattend: {e}")
            return False
        if p.returncode != 0 or not out.is_file():
            log(f"unattend: {tool[0]} exited {p.returncode}: {p.stderr.strip()[-300:]}")
            return False
    return True


# ----------------------------------------------------------------------------------------------- setup ---

def pool_running() -> bool:
    code, out, _ = virsh_ro("pool-info", POOL)
    return code == 0 and re.search(r"state:\s*running", out, re.I) is not None


def pool_commands() -> list[tuple[str, ...]]:
    """What makes libvirt's 'default' storage pool defined and running."""
    code, out, _ = virsh_ro("pool-info", POOL)
    cmds: list[tuple[str, ...]] = []
    if code != 0:
        cmds += [("pool-define-as", POOL, "dir", "--target", POOL_DIR), ("pool-build", POOL), ("pool-autostart", POOL)]
        out = ""
    if "running" not in out.lower():
        cmds.append(("pool-start", POOL))
    return cmds


def network_active() -> bool:
    code, out, _ = virsh_ro("net-info", NETWORK)
    return code == 0 and re.search(r"active:\s*yes", out, re.I) is not None


def network_commands() -> list[tuple[str, ...]]:
    """What makes libvirt's NAT network 'default' (libvirt-daemon-config-network) active and start with the PC."""
    return ([] if network_active() else [("net-start", NETWORK)]) + [("net-autostart", NETWORK)]


def pool_free_bytes() -> int:
    """Free bytes where the pool keeps its volumes (or /var when it is not there yet)."""
    for p in (POOL_DIR, "/var/lib/libvirt", "/var"):
        try:
            s = os.statvfs(p)
            return s.f_bavail * s.f_frsize
        except OSError:
            continue
    return 0


def install_command(memory_mib: int, vcpus: int) -> list[str]:
    """virt-install for a Windows 11 VM from the two discs: UEFI with Secure Boot, a TPM 2.0 (swtpm), SATA and e1000e
    (Windows has drivers for them on the disc; virtio would need an extra driver disc), NAT, SPICE for 'Show screen'
    on no port: virt-viewer reaches it through libvirt, so no other program on this PC can open the VM's screen.
    --import: no two-phase install, so a reboot inside Setup is a normal reboot."""
    return [
        VIRT_INSTALL, "--connect", URI, "--name", VM_NAME, "--osinfo", "win11",
        "--memory", str(memory_mib), "--vcpus", f"{vcpus},sockets=1,cores={vcpus},threads=1",
        "--cpu", "host-passthrough",
        "--boot", "uefi,firmware.feature0.name=secure-boot,firmware.feature0.enabled=yes,"
                  "firmware.feature1.name=enrolled-keys,firmware.feature1.enabled=yes",
        "--tpm", "backend.type=emulator,backend.version=2.0,model=tpm-crb",
        "--disk", f"vol={POOL}/{DISK_VOL},bus=sata,boot.order=1",
        "--disk", f"vol={POOL}/{ISO_VOL},device=cdrom,bus=sata,target.dev={ISO_TARGET},boot.order=2",
        "--disk", f"vol={POOL}/{UNATTEND_VOL},device=cdrom,bus=sata,target.dev={UNATTEND_TARGET}",
        "--network", f"network={NETWORK},model=e1000e",
        "--graphics", "spice,listen=none", "--sound", "ich9",
        "--import", "--noautoconsole",
    ]


def upload_commands(vol: str, source: Path) -> list[tuple[str, ...]]:
    """Copy a file into a new volume of the pool."""
    size = source.stat().st_size
    return [("vol-create-as", POOL, vol, str(size), "--format", "raw", "--allocation", "0"),
            ("vol-upload", "--pool", POOL, vol, str(source))]


def run_copy_batch(commands: list[tuple[str, ...]], vol: str, size: int, report) -> tuple[int, str]:
    """Run the setup's first connection (pool, network, disk and the two discs) and report the percent of the disc
    image copied so far, read on the read-only socket. (exit code, stderr)."""
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as errors:   # a file: a full pipe would stall virsh
        try:
            proc = subprocess.Popen([VIRSH, "-c", URI, batch_line(commands)], stdout=subprocess.DEVNULL,
                                    stderr=errors, text=True)
        except OSError as e:
            return 127, str(e)
        while proc.poll() is None:
            time.sleep(2)
            allocation = vol_usage(vol)[1]
            if allocation and size:
                report(min(99, allocation * 100 // size))
        errors.seek(0)
        return proc.returncode, errors.read()


def boot_key_commands(seconds: int = 20) -> list[tuple[str, ...]]:
    """Windows discs on UEFI wait five seconds for 'Press any key to boot from CD or DVD' and then give up: press a
    key about once a second while the firmware starts (only on the first start, when the disk is still empty).
    'event --timeout 1' is virsh's own one-second wait, so the keys go on the connection that started the VM."""
    wait = ("event", "--domain", VM_NAME, "--event", "reboot", "--timeout", "1")
    return [c for _ in range(seconds) for c in (("send-key", VM_NAME, "KEY_ENTER"), wait)]


def setup_request_file() -> Path:
    return config_dir() / "setup-request.json"


def write_setup_request(iso: str, user: str, password: str, memory_gib: int, vcpus: int, disk_gb: int,
                        product_key: str = "") -> None:
    """What the setup dialog chose. The account is kept for FreeRDP (save_account: the password in the Secret
    Service); the rest is the request the background setup (bugos-windows-vm setup) reads."""
    save_account(user, password)
    _write_private(setup_request_file(), json.dumps({
        "iso": str(iso), "memory_gib": int(memory_gib), "vcpus": int(vcpus), "disk_gb": int(disk_gb),
        "product_key": product_key.strip().upper()}))
    write_state("copying", percent=0)


def run_setup() -> bool:
    """The background setup: check, copy the disc, make the answer disc, define and start the VM, then watch the
    install until Windows shuts down. Writes state.json all the way; returns True when Windows is ready."""
    try:
        req = json.loads(setup_request_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        write_state("failed", error="request")
        return False
    user, password = account()
    iso = Path(req.get("iso", ""))

    def fail(code: str, why: str) -> bool:
        log(f"setup failed ({code}): {why}")
        write_state("failed", error=code)
        return False

    problem = check_iso(iso)
    if problem:
        return fail("iso", f"{iso}: {problem}")
    if not valid_user(user) or not password:
        return fail("account", "no valid Windows account, or its password could not be read")
    if defined():
        return fail("exists", f"a VM named {VM_NAME} exists already")
    need = iso.stat().st_size + SPACE_NEEDED_GB * 1000 ** 3
    if pool_free_bytes() < need:
        return fail("space", f"{pool_free_bytes()} bytes free, {need} needed")
    code, _o, err = virsh_ro("net-info", NETWORK)
    if code != 0:
        return fail("libvirt", f"net-info: {err.strip()}")

    write_state("copying", percent=0)
    language = iso_language(iso_label(iso))
    xml = autounattend(user, password, language, req.get("product_key", ""))
    cache_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bugos-unattend-", dir=cache_dir()) as d:
        disc = Path(d) / "unattend.iso"
        if not make_unattend_iso(xml, disc):
            return fail("tools", "could not make the answer disc")
        # One connection (one password) for the network, the pool, the disk and the two discs. Leftovers of a
        # setup that stopped half-way go first.
        cmds = network_commands() + pool_commands()
        cmds += [("vol-delete", "--pool", POOL, v) for v in (DISK_VOL, ISO_VOL, UNATTEND_VOL)]
        cmds.append(("vol-create-as", POOL, DISK_VOL, f"{int(req.get('disk_gb', DEFAULT_DISK_GB))}G",
                     "--format", "qcow2"))
        cmds += upload_commands(ISO_VOL, iso) + upload_commands(UNATTEND_VOL, disc)
        code, err = run_copy_batch(cmds, ISO_VOL, iso.stat().st_size, lambda pct: write_state("copying", percent=pct))
    if err.strip():
        log(f"setup: {err.strip()[-800:]}")
    if not network_active() or not pool_running():
        return fail("libvirt", "the network or the storage pool did not start")
    if not vol_usage(DISK_VOL)[0]:
        return fail("libvirt", f"vol-create-as {DISK_VOL} did not make the disk")
    if "upload" in err.lower() or not vol_usage(ISO_VOL)[1] or not vol_usage(UNATTEND_VOL)[1]:
        return fail("copy", f"the discs were not copied (exit {code})")
    log(f"setup: disc {iso.name} (label {iso_label(iso)!r}, language {language}), "
        f"{req.get('memory_gib')} GiB, {req.get('vcpus')} processors, {req.get('disk_gb')} GB disk")

    # virt-install writes the VM's definition; one more connection defines and starts it and presses the keys
    # the disc waits for (a second password prompt there would come after the disc gave up).
    cmd = install_command(int(req.get("memory_gib", 8)) * 1024, int(req.get("vcpus", 4))) + ["--print-xml"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        return fail("libvirt", f"virt-install: {e}")
    if p.returncode != 0 or "<domain" not in p.stdout:
        return fail("libvirt", f"virt-install exited {p.returncode}: {p.stderr.strip()[-500:]}")
    with tempfile.TemporaryDirectory(prefix="bugos-define-", dir=cache_dir()) as d:
        definition = Path(d) / f"{VM_NAME}.xml"
        definition.write_text(p.stdout, encoding="utf-8")
        code, _o, err = virsh_batch([("define", str(definition)), ("start", VM_NAME)] + boot_key_commands())
    if not defined() or domstate() != "running":
        return fail("libvirt", f"define and start: {err.strip()[-500:]}")
    write_state("installing", since=time.time())
    try:
        setup_request_file().unlink()
    except OSError:
        pass
    return watch_install()


def watch_install(poll_s: float = 15.0) -> bool:
    """Wait until the install ends (reconcile decides); True when Windows is ready."""
    while True:
        phase = reconcile(domstate())
        if phase != "installing":
            return phase == "ready"
        time.sleep(poll_s)


def cancel_setup() -> None:
    """Stop a setup that is under way and remove what it made (the VM, its disk and the copied discs)."""
    delete_vm()
    try:
        setup_request_file().unlink()
    except OSError:
        pass


# ------------------------------------------------------------------------------------- start, stop, change ---

# The VM's screen without a port: only libvirt (virt-viewer --attach) reaches it.
LOCAL_SCREEN_XML = "<graphics type='spice'><listen type='none'/></graphics>"


def screen_on_network(domain_xml: str) -> bool:
    """True when a SPICE or VNC screen of the domain listens on a TCP port (a VM made by an older BugOS, with libvirt's
    default listen address). A screen is local only when every listen it has is 'none' or a socket."""
    try:
        root = ET.fromstring(domain_xml)
    except ET.ParseError:
        return False
    for g in root.iter("graphics"):
        if g.get("type") not in ("spice", "vnc"):
            continue
        listens = g.findall("listen")
        if not listens or any(x.get("type") not in ("none", "socket") for x in listens):
            return True
    return False


def start_vm() -> bool:
    """Start the VM. A VM whose screen still listens on a TCP port gets its screen on no port first, on the same
    connection (it takes effect with this start)."""
    code, out, _ = virsh_ro("dumpxml", "--inactive", VM_NAME)
    with tempfile.TemporaryDirectory(prefix="bugos-screen-") as d:
        cmds: list[tuple[str, ...]] = []
        if code == 0 and screen_on_network(out):
            screen = Path(d) / "graphics.xml"
            screen.write_text(LOCAL_SCREEN_XML, encoding="utf-8")
            cmds.append(("update-device", VM_NAME, str(screen), "--config"))
            log("start: the VM's screen moves off the network (listen none)")
        cmds.append(("start", VM_NAME))
        code, _o, err = virsh_batch(cmds)
    if cmds[0][0] == "update-device" and "update" in err.lower():
        log(f"start: screen: {err.strip()}")
    if code != 0 and "already active" not in err.lower():
        log(f"start: {err.strip()}")
        return False
    return True


def shutdown_vm() -> bool:
    """Ask Windows to shut down (the power button)."""
    code, _o, err = virsh("shutdown", VM_NAME)
    if code != 0 and "not running" not in err.lower():
        log(f"shutdown: {err.strip()}")
        return False
    return True


def force_stop_vm() -> bool:
    code, _o, err = virsh("destroy", VM_NAME)
    if code != 0 and "not running" not in err.lower():
        log(f"destroy: {err.strip()}")
        return False
    return True


def delete_vm() -> bool:
    """Delete the VM, its disk, its TPM and firmware variables (one connection), and every Start menu entry of its
    apps."""
    cmds: list[tuple[str, ...]] = []
    if domstate() in ("running", "paused", "stopping"):
        cmds.append(("destroy", VM_NAME))
    was_defined = defined()
    if was_defined:
        cmds.append(("undefine", VM_NAME, "--nvram", "--tpm", "--remove-all-storage"))
    cmds += [("vol-delete", "--pool", POOL, vol) for vol in (DISK_VOL, ISO_VOL, UNATTEND_VOL)]
    _code, _o, err = virsh_batch(cmds)
    ok = True
    if was_defined and defined():
        log(f"undefine: {err.strip()}")
        ok = False
    for app in apps():
        remove_app(app["slug"], update_menu=False)
    secret_clear()
    for f in (config_file(), state_file(), setup_request_file()):
        try:
            f.unlink()
        except OSError:
            pass
    _update_menus()
    log("the Windows VM was deleted" if ok else "deleting the Windows VM left the VM in libvirt")
    return ok


def set_resources(memory_gib: int, vcpus: int) -> bool:
    """Change RAM and processors (only while the VM is off; takes effect at its next start)."""
    mib = int(memory_gib) * 1024
    cmd = [VIRT_XML, "--connect", URI, VM_NAME, "--edit",
           "--memory", f"memory={mib},currentMemory={mib}",
           "--vcpus", f"{vcpus},sockets=1,cores={vcpus},threads=1"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        log(f"virt-xml: {e}")
        return False
    if p.returncode != 0:
        log(f"virt-xml exited {p.returncode}: {p.stderr.strip()[-300:]}")
    return p.returncode == 0


def memory_choices(total_mib: int | None = None) -> list[int]:
    """GiB choices that leave the host at least 4 GiB."""
    total = total_mib if total_mib is not None else host_memory_mib()
    return [g for g in MEMORY_CHOICES if g * 1024 <= total - 4096] or [MEMORY_CHOICES[0]]


def cpu_choices(count: int | None = None) -> list[int]:
    """Processor choices that leave the host at least two."""
    n = count if count is not None else (os.cpu_count() or 4)
    return [c for c in CPU_CHOICES if c <= n - 2] or [CPU_CHOICES[0]]


def default_memory(total_mib: int | None = None) -> int:
    choices = memory_choices(total_mib)
    total = total_mib if total_mib is not None else host_memory_mib()
    return max((g for g in choices if g * 1024 <= total // 4), default=choices[0])


def default_cpus(count: int | None = None) -> int:
    choices = cpu_choices(count)
    return 4 if 4 in choices else choices[-1]


def host_memory_mib() -> int:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 8192


# ------------------------------------------------------------------------------------------------ FreeRDP ---

def port_open(ip: str, port: int | None = None, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((ip, port or RDP_PORT), timeout=timeout):
            return True
    except OSError:
        return False


def wait_for_rdp(timeout: float = 180.0, poll: float = 2.0) -> str:
    """The VM's address once Remote Desktop answers ('' after timeout)."""
    end = time.time() + timeout
    while time.time() < end:
        ip = address()
        if ip and port_open(ip):
            return ip
        time.sleep(poll)
    return ""


def rdp_args(major: int, ip: str, user: str, password: str, *, program: str = "", program_args: str = "",
             name: str = "", wm_class: str = "", drives: list[tuple[str, str]] | None = None) -> list[str]:
    """FreeRDP's arguments: a RemoteApp window (program) or the whole Windows desktop (no program). The VM is on
    libvirt's private NAT network on this PC, so its self-signed certificate is not checked."""
    v3 = major >= 3
    args = [f"/v:{ip}", f"/u:{user}", f"/p:{password}", "/cert:ignore" if v3 else "/cert-ignore",
            "+clipboard", "/sound", "+auto-reconnect", "-wallpaper"]
    if wm_class:
        args.append(f"/wm-class:{wm_class}")
    for share, path in drives or []:
        args.append(f"/drive:{share},{path}")
    if program:
        if v3:
            app = f"program:{program}"
            if name:
                app += f",name:{name}"
            if program_args:
                app += f",cmd:{program_args}"
            args.append(f"/app:{app}")
        else:
            args += [f"/app:{program}"] + ([f"/app-name:{name}"] if name else []) + \
                    ([f"/app-cmd:{program_args}"] if program_args else [])
    else:
        args += ["/dynamic-resolution", "/size:1600x900", f"/t:{name or 'Windows'}"]
    return args


def launch_rdp(args: list[str], timeout: float | None = None) -> int:
    """Run FreeRDP and wait for it. FreeRDP 3 reads its arguments from stdin (/args-from:stdin), so the password is
    never on a command line; FreeRDP 2 gets them as arguments (it blanks /p: in its own argv)."""
    found = freerdp()
    if found is None:
        log("no FreeRDP client (xfreerdp)")
        return 127
    program, major = found
    shown = [a if not a.startswith("/p:") else "/p:***" for a in args]
    log(f"rdp: {os.path.basename(program)} {' '.join(shown)}")
    try:
        given = None
        if major >= 3:
            proc = subprocess.Popen([program, "/args-from:stdin"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, text=True)
            given = "\n".join(args) + "\n"   # through communicate(): it copes with a FreeRDP that exits early
        else:
            proc = subprocess.Popen([program, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, text=True)
        try:
            _out, err = proc.communicate(input=given, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            _out, err = proc.communicate()
            log("rdp: stopped after the time limit")
            return 124
    except OSError as e:
        log(f"rdp: {e}")
        return 127
    if proc.returncode not in (0, None):
        tail = " | ".join(x for x in (err or "").strip().splitlines()[-3:])
        log(f"rdp: exit {proc.returncode}: {tail}")
    return proc.returncode or 0


def ensure_running(report=None, timeout: float = 180.0) -> str:
    """Start the VM when it is off and wait for Remote Desktop: its address, or '' (then logged why)."""
    if read_state().get("phase") != "ready":
        log("the Windows VM is not set up")
        return ""
    state = domstate()
    if state == "none":
        log("the Windows VM does not exist")
        return ""
    if state == "paused":
        virsh("resume", VM_NAME)
    elif state != "running":
        if report:
            report("starting")
        if not start_vm():
            return ""
    ip = wait_for_rdp(timeout)
    if not ip:
        log(f"Remote Desktop did not answer within {int(timeout)} s")
        return ""
    if state != "running":
        time.sleep(float(os.environ.get("BUGOS_WINVM_SETTLE", "4")))   # the sign-in service starts a moment later
    return ip


def _home_drive() -> list[tuple[str, str]]:
    return [("home", str(Path.home()))] if read_config().get("share_home", True) else []


def run_program(program: str, program_args: str = "", name: str = "", wm_class: str = "",
                drives: list[tuple[str, str]] | None = None, report=None, timeout: float | None = None) -> int:
    """Start the VM when needed and open one program as a RemoteApp window; waits until its windows close.
    Exit codes: 0 fine, 3 the VM is not there or did not start, 4 no Windows password (the wallet stayed locked),
    else FreeRDP's own."""
    user, password = account()
    if not password:
        return 4
    ip = ensure_running(report)
    if not ip:
        return 3
    found = freerdp()
    major = found[1] if found else 3
    args = rdp_args(major, ip, user, password, program=program, program_args=program_args, name=name,
                    wm_class=wm_class, drives=_home_drive() + list(drives or []))
    if report:
        report("running")
    begin = time.time()
    code = launch_rdp(args, timeout)
    if code not in (0, 124) and time.time() - begin < 8:
        # Right after a start the Remote Desktop service can refuse the first connection: once more.
        time.sleep(5)
        code = launch_rdp(args, timeout)
    return code


def run_desktop() -> int:
    """The whole Windows desktop in a window (for settings, updates and installing from inside Windows)."""
    user, password = account()
    if not password:
        return 4
    ip = ensure_running()
    if not ip:
        return 3
    found = freerdp()
    args = rdp_args(found[1] if found else 3, ip, user, password, name="Windows", wm_class="bugos-winvm-desktop",
                    drives=_home_drive())
    return launch_rdp(args)


def show_screen() -> bool:
    """The VM's own screen (SPICE) in virt-viewer: to watch or help the install. --attach: through libvirt, as the
    screen listens on no port."""
    try:
        subprocess.Popen([VIRT_VIEWER, "--attach", "--connect", URI, "--wait", VM_NAME], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as e:
        log(f"virt-viewer: {e}")
        return False


# --------------------------------------------------------------------------------------- a file in the VM ---

FILE_SHARE = "bugos-file"


def file_program(path: Path) -> tuple[str, str]:
    """(program, its arguments) to run a host file in Windows through FreeRDP's shared folder."""
    unc = f"\\\\tsclient\\{FILE_SHARE}\\{path.name}"
    if path.suffix.lower() == ".msi":
        return "msiexec.exe", f'/i "{unc}"'
    return unc, ""


def run_file(path: Path, report=None) -> tuple[int, list[dict]]:
    """Run a .exe or .msi from this PC in Windows (its folder is shared, so an installer finds the files next to
    it), then look for new apps and add them to Start. (FreeRDP's exit code, the apps added)."""
    path = Path(path).resolve()
    program, args = file_program(path)
    before = {a["path"].lower() for a in apps()} | {k.lower() for k in read_config().get("known", [])}
    code = run_program(program, args, name=path.stem, wm_class="bugos-winvm-installer",
                       drives=[(FILE_SHARE, str(path.parent))], report=report)
    if code in (3, 4):
        return code, []
    if report:
        report("scanning")
    found = scan() or []
    new = [a for a in found if a["path"].lower() not in before and not is_system_app(a["path"])]
    added = add_apps(new) if new else []
    remember_known(found)
    return code, added


# ------------------------------------------------------------------------------------------- finding apps ---

SCAN_SCRIPT = r"""$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Drawing
$shell = New-Object -ComObject WScript.Shell
$dirs = @("$env:ProgramData\Microsoft\Windows\Start Menu\Programs",
          "$env:APPDATA\Microsoft\Windows\Start Menu\Programs")
$seen = @{}
$apps = New-Object System.Collections.ArrayList
foreach ($d in $dirs) {
  Get-ChildItem -LiteralPath $d -Recurse -Filter *.lnk | ForEach-Object {
    $lnk = $shell.CreateShortcut($_.FullName)
    $target = [string]$lnk.TargetPath
    if (-not $target.ToLower().EndsWith('.exe') -or -not (Test-Path -LiteralPath $target)) { return }
    $key = $target.ToLower() + '|' + [string]$lnk.Arguments
    if ($seen.ContainsKey($key)) { return }
    $seen[$key] = $true
    $icon = ''
    try {
      $ico = [System.Drawing.Icon]::ExtractAssociatedIcon($target)
      $ms = New-Object System.IO.MemoryStream
      $ico.ToBitmap().Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
      $icon = [Convert]::ToBase64String($ms.ToArray())
    } catch {}
    $app = [pscustomobject]@{ name = $_.BaseName; path = $target; args = [string]$lnk.Arguments; icon = $icon }
    [void]$apps.Add($app)
  }
}
$json = ConvertTo-Json -InputObject @($apps.ToArray()) -Depth 3 -Compress
$out = Join-Path $PSScriptRoot 'apps.json'
[System.IO.File]::WriteAllText($out, $json, (New-Object System.Text.UTF8Encoding $false))
"""

# Shortcuts in Windows' Start menu that are no app to open from BugOS.
SKIP_NAMES = re.compile(r"uninstall|deinstall|verwijder|readme|read me|release notes|help$|website|license", re.I)


def parse_scan(text: str) -> list[dict]:
    """The JSON of SCAN_SCRIPT -> [{'name', 'path', 'args', 'icon'}], sorted by name, without uninstallers."""
    try:
        data = json.loads((text or "").lstrip("\ufeff") or "[]")
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    out, seen = [], set()
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        name, path = str(item.get("name") or "").strip(), str(item.get("path") or "").strip()
        if not name or not re.match(r"^[A-Za-z]:\\.+\.exe$", path, re.I) or SKIP_NAMES.search(name):
            continue
        key = (path.lower(), str(item.get("args") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": name, "path": path, "args": str(item.get("args") or ""),
                    "icon": str(item.get("icon") or "")})
    return sorted(out, key=lambda a: a["name"].lower())


def is_system_app(path: str) -> bool:
    """A program that comes with Windows itself (Notepad, Paint, Command Prompt): under C:\\Windows."""
    return bool(re.match(r"^[A-Za-z]:\\Windows\\", path or "", re.I))


def scan(report=None, timeout: float = 180.0) -> list[dict] | None:
    """Ask Windows which apps its Start menu has (SCAN_SCRIPT through RemoteApp, a shared folder for the answer).
    None when it could not ask."""
    share = cache_dir() / "scan"
    shutil.rmtree(share, ignore_errors=True)
    share.mkdir(parents=True, exist_ok=True)
    (share / "scan.ps1").write_text(SCAN_SCRIPT, encoding="utf-8")
    args = r"-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \\tsclient\bugos-scan\scan.ps1"
    code = run_program("powershell.exe", args, name="BugOS", wm_class="bugos-winvm-scan",
                       drives=[("bugos-scan", str(share))], report=report, timeout=timeout)
    result = share / "apps.json"
    if not result.is_file():
        log(f"scan: no answer from Windows (FreeRDP exit {code})")
        return None
    found = parse_scan(result.read_text(encoding="utf-8", errors="replace"))
    log(f"scan: {len(found)} apps in Windows' Start menu")
    return found


def remember_known(found: list[dict]) -> None:
    """Every program path seen in Windows so far: after an install only the new ones are added by themselves."""
    cfg = read_config()
    known = sorted(set(cfg.get("known", [])) | {a["path"] for a in found})
    cfg["known"] = known
    write_config(cfg)


# ------------------------------------------------------------------------------------- apps and launchers ---

def apps() -> list[dict]:
    """The Windows apps with a Start menu entry: [{'slug', 'name', 'path', 'args'}]."""
    items = read_config().get("apps", [])
    return [a for a in items if isinstance(a, dict) and SLUG.match(str(a.get("slug", "")))]


SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def slug_for(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "app"
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


def launcher_path(slug: str) -> Path:
    return applications_dir() / f"bugos-winvm-{slug}.desktop"


def icon_path(slug: str) -> Path:
    return data_dir() / "icons" / f"{slug}.png"


def _desktop_value(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text).strip()


def launcher_text(app: dict) -> str:
    slug = app["slug"]
    icon = str(icon_path(slug)) if icon_path(slug).is_file() else "bugos-exe"
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        f"Name={_desktop_value(app['name'])}",
        "Comment=Windows app (virtual machine)",
        "Comment[nl]=Windows-app (virtuele machine)",
        f"Exec=bugos-windows-vm run {slug}",
        "TryExec=bugos-windows-vm",
        f"Icon={icon}",
        "Categories=Utility;",
        f"StartupWMClass=bugos-winvm-{slug}",
        f"X-BugOS-WindowsVM={slug}",
        "",
    ])


def add_apps(found: list[dict]) -> list[dict]:
    """Give apps (from scan()) a Start menu entry; an app that has one already is skipped. Returns the added."""
    cfg = read_config()
    current = [a for a in cfg.get("apps", []) if isinstance(a, dict)]
    taken = {a.get("slug", "") for a in current}
    have = {(a.get("path", "").lower(), a.get("args", "")) for a in current}
    added = []
    for a in found:
        if (a["path"].lower(), a.get("args", "")) in have:
            continue
        slug = slug_for(a["name"], taken)
        taken.add(slug)
        app = {"slug": slug, "name": a["name"], "path": a["path"], "args": a.get("args", "")}
        if a.get("icon"):
            try:
                data = base64.b64decode(a["icon"], validate=True)
                if data.startswith(b"\x89PNG"):
                    icon_path(slug).parent.mkdir(parents=True, exist_ok=True)
                    icon_path(slug).write_bytes(data)
            except (ValueError, OSError):
                pass
        launcher_path(slug).parent.mkdir(parents=True, exist_ok=True)
        launcher_path(slug).write_text(launcher_text(app), encoding="utf-8")
        current.append(app)
        added.append(app)
    cfg["apps"] = current
    write_config(cfg)
    if added:
        log("added to Start: " + ", ".join(a["name"] for a in added))
        _update_menus()
    return added


def add_app_by_path(name: str, path: str) -> dict | None:
    """'Add app' by hand: a name and the program's path in Windows (C:\\...\\app.exe)."""
    if not name.strip() or not re.match(r"^[A-Za-z]:\\.+\.exe$", path.strip(), re.I):
        return None
    added = add_apps([{"name": name.strip(), "path": path.strip(), "args": "", "icon": ""}])
    return added[0] if added else None


def remove_app(slug: str, update_menu: bool = True) -> bool:
    cfg = read_config()
    before = cfg.get("apps", [])
    cfg["apps"] = [a for a in before if a.get("slug") != slug]
    for p in (launcher_path(slug), icon_path(slug)):
        try:
            p.unlink()
        except OSError:
            pass
    forget_startup(launcher_path(slug).name)
    if len(cfg["apps"]) != len(before):
        write_config(cfg)
        if update_menu:
            _update_menus()
        return True
    return False


def _update_menus() -> None:
    if shutil.which("update-desktop-database"):
        try:
            subprocess.run(["update-desktop-database", "-q", str(applications_dir())], timeout=30,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass


def run_app(slug: str, report=None) -> int:
    """A Start menu entry: open this app as its own window."""
    app = next((a for a in apps() if a["slug"] == slug), None)
    if app is None:
        log(f"run: no app {slug!r}")
        return 2
    return run_program(app["path"], app.get("args", ""), name=app["name"], wm_class=f"bugos-winvm-{slug}",
                       report=report)


# ------------------------------------------------------------------------------------ needs Windows itself ---

def needs_windows(filename: str, list_file: Path | None = None) -> bool:
    """Is this installer on the list of programs known to need Windows itself (needs-windows.txt: one shell pattern
    per line, matched against the lower-case file name)?"""
    name = os.path.basename(filename or "").lower()
    try:
        lines = (list_file or NEEDS_WINDOWS).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in lines:
        pattern = line.split("#", 1)[0].strip().lower()
        if pattern and fnmatch.fnmatchcase(name, pattern):
            return True
    return False


def ready() -> bool:
    """Set up and usable: run-file and the install window's 'Run in Windows' need this."""
    return supported() and read_state().get("phase") == "ready" and defined()


def start_setup_worker() -> bool:
    """Run 'bugos-windows-vm setup' in the background, as its own systemd user unit so it goes on when Settings
    closes (falls back to a detached process)."""
    cmd = ["bugos-windows-vm", "setup"]
    if shutil.which("systemd-run") and os.environ.get("XDG_RUNTIME_DIR"):
        unit = ["systemd-run", "--user", "--collect", "--quiet", "--unit", "bugos-windows-vm-setup", "--"]
        try:
            if subprocess.run(unit + cmd, timeout=30, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as e:
        log(f"setup worker: {e}")
        return False


def stop_setup_worker() -> None:
    if shutil.which("systemctl"):
        try:
            subprocess.run(["systemctl", "--user", "stop", "bugos-windows-vm-setup.service"], timeout=30,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
