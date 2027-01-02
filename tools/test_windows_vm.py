#!/usr/bin/env python3
"""Test of Windows apps in a virtual machine (bugos_windows_vm, bugos-windows-vm, Settings > Windows apps), with fakes
for virsh, virt-install, virt-xml, xorriso, xfreerdp and secret-tool: no real VM, nothing downloaded, nothing changed
on this PC.

  - the parsers of virsh's output, the disc image check (label, language, ARM), the account and product key checks;
  - the answer file (well-formed XML, the account escaped, Remote Desktop and RemoteApp on, shutdown at the end);
  - virt-install's command (UEFI with Secure Boot, TPM 2.0, SATA, e1000e, the two discs) and FreeRDP's arguments
    (RemoteApp for FreeRDP 3 and 2, the whole desktop, the shared folders);
  - the whole setup against a fake libvirt: pool, network, disk, the copied disc, the answer disc, the VM; then the
    install ends (the VM stops with Windows on its disk): the discs are taken out and deleted, the VM is ready; an
    install that stopped early, and a disc that never booted, end as failed;
  - running an app and a file of this PC: the VM starts, FreeRDP gets its arguments on stdin (the password never on a
    command line), Find apps adds the new apps (not Windows' own, not uninstallers) with a Start menu entry;
  - the password: in the Secret Service (a fake secret-tool), never in config.json and never in argv; an older
    config.json with the password moves it there once; without a Secret Service it stays in config.json (0600) and
    the journal says why; no password at all: no VM start, no FreeRDP (exit 4);
  - remove an app, delete the VM (and its password); needs-windows.txt; the bugos-windows-vm command;
  - the Settings page: hidden (and why in the journal) without /dev/kvm, shown with Beta in sample mode, its states;
    the setup dialog's checks; the install window's error with an action button.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_windows_vm.py
"""

from __future__ import annotations

import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import xml.dom.minidom
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYLIB = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
TMP = Path(tempfile.mkdtemp(prefix="bugos-windows-vm-test-"))
BIN = TMP / "bin"
BIN.mkdir()
STATE = TMP / "virsh-state.json"
POOLDIR = TMP / "pool"
POOLDIR.mkdir()
errors = 0


def check(condition: bool, what: str) -> None:
    global errors
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        errors += 1


def fake(name: str, body: str) -> Path:
    p = BIN / name
    p.write_text(f"#!{sys.executable}\n" + body)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


# A fake virsh: the state of one libvirt (pool, network, volumes, one domain) in a JSON file; every call is noted.
# Like the real one it takes one command, or several in one string ("a x ; b y", one connection), and -r for a
# read-only connection that refuses every change. Every process is noted in "procs" (read-only or not, its commands).
fake("virsh", r"""
import json, os, re, shlex, shutil, sys
STATE, POOLDIR = os.environ["FAKE_VIRSH_STATE"], os.environ["FAKE_POOL"]
s = json.load(open(STATE))
a = sys.argv[1:]
ro = False
if a[:1] == ["-r"]:
    ro, a = True, a[1:]
if a[:2] == ["-c", "qemu:///system"]:
    a = a[2:]
if len(a) == 1 and (";" in a[0] or " " in a[0]):
    cmds, cur = [], []
    for tok in shlex.split(a[0]):
        if tok == ";":
            cmds.append(cur); cur = []
        else:
            cur.append(tok)
    cmds.append(cur)
else:
    cmds = [a]
s.setdefault("procs", []).append({"ro": ro, "cmds": cmds})
WRITES = {"pool-define-as", "pool-build", "pool-autostart", "pool-start", "net-start", "net-autostart",
          "vol-create-as", "vol-upload", "vol-delete", "define", "start", "shutdown", "destroy", "resume",
          "send-key", "detach-disk", "undefine", "update-device"}
def run(a):
    s["calls"].append(a)
    d = s.get("domain")
    cmd = a[0]
    if ro and cmd in WRITES:
        return 1, "", "operation forbidden: read only access prevents " + cmd
    if cmd == "dominfo":
        if not d: return 1, "", "failed to get domain"
        return 0, f"Name: bugos-windows\nState: {d['state']}\nCPU(s): {d['vcpus']}\nMax memory: {d['mem_kib']} KiB\n", ""
    if cmd == "domstate":
        if not d: return 1, "", "failed to get domain"
        return 0, d["state"] + "\n", ""
    if cmd == "domifaddr":
        if not d or d["state"] != "running": return 0, "", ""
        return 0, " Name MAC address Protocol Address\n----\n vnet0 52:54:00:aa:bb:cc ipv4 127.0.0.1/24\n", ""
    if cmd == "pool-info":
        if not s["pool"]: return 1, "", "pool not found"
        return 0, "Name: default\nState: " + ("running" if s["pool_running"] else "inactive"), ""
    if cmd == "pool-define-as": s["pool"] = True; return 0, "", ""
    if cmd in ("pool-build", "pool-autostart", "net-autostart", "send-key", "resume", "event"): return 0, "", ""
    if cmd == "pool-start": s["pool_running"] = True; return 0, "", ""
    if cmd == "net-info": return 0, "Name: default\nActive: " + ("yes" if s["net_active"] else "no"), ""
    if cmd == "net-start": s["net_active"] = True; return 0, "", ""
    if cmd == "vol-create-as":
        s["vols"][a[2]] = {"capacity": a[3], "allocation": 0}; return 0, "", ""
    if cmd == "vol-upload":
        name, src = a[3], a[4]
        shutil.copy(src, os.path.join(POOLDIR, name))
        s["vols"][name]["allocation"] = os.path.getsize(src); return 0, "", ""
    if cmd == "vol-info":
        v = s["vols"].get(a[3])
        if v is None: return 1, "", "no volume"
        return 0, f"Name: {a[3]}\nType: file\nCapacity: {v['capacity']} bytes\nAllocation: {v['allocation']} bytes", ""
    if cmd == "vol-delete":
        if s["vols"].pop(a[3], None) is None: return 1, "", "no volume"
        return 0, "", ""
    if cmd == "define":
        x = open(a[1]).read()
        s["defined_xml"] = x
        s["domain"] = {"state": "shut off", "mem_kib": int(re.search(r"<memory[^>]*>(\d+)<", x).group(1)),
                       "vcpus": int(re.search(r"<vcpu[^>]*>(\d+)<", x).group(1)),
                       "disks": re.findall(r"<target dev='(\w+)'", x),
                       "graphics": re.search(r"<graphics.*</graphics>|<graphics[^>]*/>", x).group(0)}
        return 0, "", ""
    if cmd == "dumpxml":
        if not d: return 1, "", "failed to get domain"
        return 0, ("<domain type='kvm'><name>bugos-windows</name><devices>"
                   + d.get("graphics", "<graphics type='spice' autoport='yes'><listen type='address'/></graphics>")
                   + "</devices></domain>"), ""
    if cmd == "update-device":
        if "--config" not in a: return 1, "", "only --config in this fake"
        d["graphics"] = open(a[2]).read().strip(); return 0, "", ""
    if cmd == "start":
        if d["state"] == "running": return 1, "", "Domain is already active"
        d["state"] = "running"; return 0, "", ""
    if cmd in ("shutdown", "destroy"):
        if not d: return 1, "", "failed to get domain"
        d["state"] = "shut off"; return 0, "", ""
    if cmd == "detach-disk":
        d["disks"].remove(a[2]); return 0, "", ""
    if cmd == "undefine":
        if not d: return 1, "", "failed to get domain"
        if "--remove-all-storage" in a:
            s["vols"] = {}
        s["domain"] = None; return 0, "", ""
    return 1, "", "unknown command " + cmd
code = 0
for c in cmds:
    code, out, err = run(c)
    if out: print(out)
    if err: print("error: " + err, file=sys.stderr)
json.dump(s, open(STATE, "w"))
sys.exit(code)
""")

# virt-install: notes its arguments; with --print-xml it prints the domain (what the setup defines), else it defines
# a running domain with two cdroms.
fake("virt-install", r"""
import json, os, sys
STATE = os.environ["FAKE_VIRSH_STATE"]
s = json.load(open(STATE))
a = sys.argv[1:]
s["virt_install"] = a
mem = int(a[a.index("--memory") + 1]); cpus = int(a[a.index("--vcpus") + 1].split(",")[0])
if "--print-xml" in a:
    print(f"<domain type='kvm'><name>bugos-windows</name><memory unit='KiB'>{mem * 1024}</memory>"
          f"<vcpu placement='static'>{cpus}</vcpu><devices>"
          + "".join(f"<disk><target dev='{t}' bus='sata'/></disk>" for t in ("sda", "sdb", "sdc"))
          + ("<graphics type='spice'><listen type='none'/></graphics>" if "spice,listen=none" in a
             else "<graphics type='spice' autoport='yes'><listen type='address'/></graphics>")
          + "</devices></domain>")
else:
    s["domain"] = {"state": "running", "mem_kib": mem * 1024, "vcpus": cpus, "disks": ["sda", "sdb", "sdc"]}
json.dump(s, open(STATE, "w"))
""")
fake("virt-viewer", r'''
import json, os, sys
open(os.environ["FAKE_LOG"], "a").write(json.dumps({"virt-viewer": sys.argv[1:]}) + "\n")
''')
fake("virt-xml", r'''
import json, os, sys
open(os.environ["FAKE_LOG"], "a").write(json.dumps({"virt-xml": sys.argv[1:]}) + "\n")
''')
# xorriso -as mkisofs ... -o OUT DIR: the "disc" is the answer file itself (the test reads it back from the pool).
fake("xorriso", r'''
import shutil, sys
a = sys.argv[1:]
shutil.copy(a[-1] + "/autounattend.xml", a[a.index("-o") + 1])
''')
# xfreerdp3: notes argv and the arguments it read on stdin; for Find apps it writes Windows' answer in the share.
fake("xfreerdp3", r'''
import json, os, sys
a = sys.argv[1:]
lines = sys.stdin.read().splitlines() if a == ["/args-from:stdin"] else []
open(os.environ["FAKE_LOG"], "a").write(json.dumps({"argv": a, "stdin": lines}) + "\n")
for x in lines:
    if x.startswith("/drive:bugos-scan,"):
        src = os.environ.get("FAKE_SCAN")
        if src:
            open(x.split(",", 1)[1] + "/apps.json", "w", encoding="utf-8").write(open(src, encoding="utf-8").read())
''')

# secret-tool: a Secret Service in a JSON file. Notes argv; FAKE_SECRET_DOWN=1 is a session without one (a locked
# wallet the user did not open, or no session bus).
fake("secret-tool", r'''
import json, os, sys
a = sys.argv[1:]
open(os.environ["FAKE_SECRET_LOG"], "a").write(json.dumps(a) + "\n")
if os.environ.get("FAKE_SECRET_DOWN") == "1":
    print("secret-tool: Cannot autolaunch D-Bus without X11 $DISPLAY", file=sys.stderr)
    sys.exit(1)
path = os.environ["FAKE_SECRETS"]
items = json.load(open(path)) if os.path.exists(path) else []
def attrs(rest):
    return dict(zip(rest[0::2], rest[1::2]))
def matches(item, want):
    return all(item["attrs"].get(k) == v for k, v in want.items())
if a[0] == "store":
    label = [x for x in a[1:] if x.startswith("--label=")][0].split("=", 1)[1]
    want = attrs([x for x in a[1:] if not x.startswith("--label=")])
    secret = sys.stdin.read()
    items = [i for i in items if i["attrs"] != want] + [{"label": label, "attrs": want, "secret": secret}]
elif a[0] == "lookup":
    hit = [i for i in items if matches(i, attrs(a[1:]))]
    if not hit:
        sys.exit(1)
    sys.stdout.write(hit[-1]["secret"])
    sys.exit(0)
elif a[0] == "clear":
    items = [i for i in items if not matches(i, attrs(a[1:]))]
json.dump(items, open(path, "w"))
''')
SECRETS, SECRET_LOG = TMP / "secrets.json", TMP / "secret-tool.log"


def secrets() -> list[dict]:
    return json.loads(SECRETS.read_text()) if SECRETS.exists() else []


def secret_argv() -> str:
    return SECRET_LOG.read_text() if SECRET_LOG.exists() else ""


LOG = TMP / "rdp.log"
os.environ.update(
    FAKE_VIRSH_STATE=str(STATE), FAKE_POOL=str(POOLDIR), FAKE_LOG=str(LOG), PATH=f"{BIN}:{os.environ['PATH']}",
    HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "config"), XDG_DATA_HOME=str(TMP / "data"),
    XDG_CACHE_HOME=str(TMP / "cache"), BUGOS_KVM_DEVICE=str(TMP / "kvm"), BUGOS_ISO_TOOL=str(BIN / "xorriso"),
    BUGOS_WINVM_LOG=str(TMP / "journal"), BUGOS_SETTINGS_LOG=str(TMP / "settings-journal"), BUGOS_WINVM_SETTLE="0",
    FAKE_SECRETS=str(SECRETS), FAKE_SECRET_LOG=str(SECRET_LOG), FAKE_SECRET_DOWN="0",
    BUGOS_INSTELLINGEN_VOORBEELD="1", LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", LANGUAGE="",
    BUGOS_NEEDS_WINDOWS=str(ROOT / "system_files/usr/share/bugos/needs-windows.txt"))
(TMP / "home").mkdir()
sys.path.insert(0, str(PYLIB))


def reset_libvirt(**extra) -> None:
    s = {"pool": False, "pool_running": False, "net_active": False, "domain": None, "vols": {}, "calls": []}
    s.update(extra)
    STATE.write_text(json.dumps(s))


def libvirt() -> dict:
    return json.loads(STATE.read_text())


def _wait_for_log(word: str) -> bool:
    import time
    for _ in range(50):
        if LOG.exists() and word in LOG.read_text():
            return True
        time.sleep(0.1)
    return False


def connections() -> list[dict]:
    """The libvirt connections made since the last forget_connections(): {'ro': read-only, 'cmds': [...]}. A
    read-write one asks for the administrator password (polkit auth_admin_keep, which polkit keeps per process)."""
    return libvirt().get("procs", [])


def forget_connections() -> None:
    s = libvirt()
    s["procs"] = []
    STATE.write_text(json.dumps(s))


def write_connections() -> list[list[str]]:
    """The commands of every read-write connection, one list of command names per connection."""
    return [[c[0] for c in p["cmds"]] for p in connections() if not p["ro"]]


reset_libvirt()
import bugos_windows_vm as vm  # noqa: E402

# ------------------------------------------------------------------------------------------- parsers ---
check(vm.parse_domstate("running\n\n") == "running" and vm.parse_domstate("shut off") == "stopped"
      and vm.parse_domstate("in shutdown") == "stopping" and vm.parse_domstate("paused") == "paused"
      and vm.parse_domstate("") == "stopped", "parse: virsh domstate")
check(vm.parse_dominfo("Id: 3\nName: bugos-windows\nCPU(s):         6\nMax memory:     12582912 KiB\n"
                       "Used memory:    12582912 KiB\n") == {"memory_mib": 12288, "vcpus": 6}, "parse: virsh dominfo")
check(vm.parse_vol_info("Name: x\nType: file\nCapacity:       85899345920 bytes\nAllocation:     2147483648 bytes\n")
      == (85899345920, 2147483648), "parse: virsh vol-info --bytes")
check(vm.parse_domifaddr(" Name       MAC address          Protocol     Address\n---\n vnet3 52:54:00:12:34:56 ipv6 "
                         "fe80::1/64\n vnet3 52:54:00:12:34:56 ipv4 192.168.122.47/24\n") == "192.168.122.47"
      and vm.parse_domifaddr("") == "", "parse: virsh domifaddr, the IPv4 address")


# ------------------------------------------------------------------------------------- the polkit rule ---
rules = (ROOT / "system_files/usr/share/polkit-1/rules.d/50-bugos-libvirt.rules").read_text()
check("polkit.Result.AUTH_ADMIN_KEEP" in rules and "Result.YES" not in rules and '"org.libvirt.unix.manage"' in rules,
      "polkit: an administrator manages the system libvirt with their password (kept a few minutes), never without")

# ------------------------------------------------------------------------------------- the disc image ---
def make_iso(path: Path, label: str) -> Path:
    pvd = bytearray(2048)
    pvd[0], pvd[1:6], pvd[6] = 1, b"CD001", 1
    pvd[40:72] = label.encode().ljust(32)
    path.write_bytes(bytes(32768) + bytes(pvd) + b"windows")
    return path


ISO = make_iso(TMP / "Win11_24H2_Dutch_x64.iso", "CCCOMA_X64FRE_NL-NL_DV9")
check(vm.iso_label(ISO) == "CCCOMA_X64FRE_NL-NL_DV9" and vm.check_iso(ISO) == ""
      and vm.iso_language(vm.iso_label(ISO)) == "nl-NL", "disc: label read, usable, language nl-NL from the label")
check(vm.check_iso(make_iso(TMP / "arm.iso", "CCCOMA_A64FRE_EN-US_DV9")) == "arm"
      and vm.check_iso(TMP / "missing.iso") == "missing", "disc: Windows for ARM and a missing file are refused")
(TMP / "photo.iso").write_bytes(b"\xff" * 40000)
check(vm.check_iso(TMP / "photo.iso") == "not-iso" and vm.iso_language("TINY11") == "en-US",
      "disc: a file that is no ISO 9660 image is refused; an unknown label means en-US")
check(vm.valid_user("Bugie") and vm.valid_user("Jan de Vries") and not vm.valid_user("Administrator")
      and not vm.valid_user("a/b") and not vm.valid_user("x" * 21) and not vm.valid_user("")
      and not vm.valid_user("1234") and not vm.valid_user("name."), "account: Windows' rules for a local account name")
check(vm.valid_product_key("") and vm.valid_product_key("ABCDE-12345-ABCDE-12345-ABCDE")
      and not vm.valid_product_key("ABCDE-12345"), "account: the product key is optional, else 5x5")

# ------------------------------------------------------------------------------------- the answer file ---
answer = vm.autounattend("Bug & <Co>", 'p"w<&>', "nl-NL", "")
dom = xml.dom.minidom.parseString(answer.encode())
values = [n.firstChild.data for n in dom.getElementsByTagName("Value") if n.firstChild]
names = [n.firstChild.data for n in dom.getElementsByTagName("Name") if n.firstChild]
commands = [n.firstChild.data for n in dom.getElementsByTagName("CommandLine")]
check(values == ['p"w<&>', 'p"w<&>'] and "Bug & <Co>" in names, "answer file: well-formed, account and password escaped")
check(vm.GENERIC_PRO_KEY in answer and "<UILanguage>nl-NL</UILanguage>" in answer and "WillWipeDisk" in answer
      and "BypassTPMCheck" in answer and "HideOnlineAccountScreens" in answer,
      "answer file: Pro edition key, the disc's language, disk 0 wiped, TPM check net, no online account screens")
check(any("fDenyTSConnections /t REG_DWORD /d 0" in c for c in commands)
      and any("@FirewallAPI.dll,-28752" in c for c in commands)
      and any("fDisabledAllowList" in c for c in commands) and any("fAllowUnlistedRemotePrograms" in c for c in commands)
      and commands[-1].startswith("shutdown /s"),
      "answer file: Remote Desktop and RemoteApp on (language-independent firewall group), then it shuts down")
check("MYKEY-11111-22222-33333-44444" in vm.autounattend("Bug", "x", "en-US", "MYKEY-11111-22222-33333-44444")
      and vm.GENERIC_PRO_KEY not in vm.autounattend("Bug", "x", "en-US", "MYKEY-11111-22222-33333-44444"),
      "answer file: the user's own product key replaces the generic one")

# ---------------------------------------------------------------------------------- commands for others ---
cmd = vm.install_command(8192, 4)
joined = " ".join(cmd)
check("--connect qemu:///system" in joined and "--import" in cmd and "secure-boot" in joined
      and "backend.version=2.0" in joined and "model=e1000e" in joined and "bus=sata" in joined
      and f"vol=default/{vm.ISO_VOL},device=cdrom" in joined and f"vol=default/{vm.UNATTEND_VOL},device=cdrom" in joined
      and "4,sockets=1,cores=4,threads=1" in cmd and "host-passthrough" in cmd,
      "virt-install: UEFI with Secure Boot, TPM 2.0, SATA disk and discs, e1000e, one socket, --import")
check(cmd[cmd.index("--graphics") + 1] == "spice,listen=none",
      "virt-install: the VM's screen listens on no port (only through libvirt, for the VM window)")
a3 = vm.rdp_args(3, "10.0.0.5", "Bug", "pw", program=r"C:\Office\WINWORD.EXE", name="Word", wm_class="bugos-winvm-word",
                 drives=[("home", "/home/bug")])
check(a3[:3] == ["/v:10.0.0.5", "/u:Bug", "/p:pw"] and "/cert:ignore" in a3
      and r"/app:program:C:\Office\WINWORD.EXE,name:Word" in a3 and "/wm-class:bugos-winvm-word" in a3
      and "/drive:home,/home/bug" in a3 and "/dynamic-resolution" not in a3, "FreeRDP 3: a RemoteApp window")
a2 = vm.rdp_args(2, "10.0.0.5", "Bug", "pw", program="msiexec.exe", program_args='/i "x.msi"', name="x")
check("/app:msiexec.exe" in a2 and '/app-cmd:/i "x.msi"' in a2 and "/cert-ignore" in a2, "FreeRDP 2: its own syntax")
desk = vm.rdp_args(3, "10.0.0.5", "Bug", "pw", name="Windows")
check("/dynamic-resolution" in desk and not any(x.startswith("/app") for x in desk), "FreeRDP: the whole desktop")
check(vm.file_program(Path("/x/Setup.exe")) == ("\\\\tsclient\\bugos-file\\Setup.exe", "")
      and vm.file_program(Path("/x/tool.MSI")) == ("msiexec.exe", '/i "\\\\tsclient\\bugos-file\\tool.MSI"'),
      "a file of this PC: through the shared folder; a .msi with msiexec")

# ---------------------------------------------------------------------------------------- supported ---
check("/dev/kvm" not in vm.unsupported_reason() and "no " in vm.unsupported_reason()
      and not vm.supported(), "supported: no KVM device -> not supported, and the reason names it")
(TMP / "kvm").touch()
os.environ["BUGOS_FREERDP"] = "xfreerdp3"
check(vm.unsupported_reason() == "" and vm.supported() and vm.freerdp() == (str(BIN / "xfreerdp3"), 3),
      "supported: KVM and the programs there -> supported (FreeRDP 3 by its name)")
check(vm.memory_choices(65536) == [4, 6, 8, 12, 16, 24, 32] and vm.default_memory(65536) == 16
      and vm.memory_choices(8192) == [4] and vm.cpu_choices(24)[-1] == 16 and vm.default_cpus(24) == 4
      and vm.cpu_choices(4) == [2], "sizes: leave the PC at least 4 GB and two processors")

# --------------------------------------------------------------------------------------------- setup ---
vm.POOL_DIR = str(POOLDIR)
vm.SPACE_NEEDED_GB = 0
watched = []
vm.watch_install = lambda poll_s=15.0: watched.append(1) or True
reset_libvirt()
vm.write_setup_request(str(ISO), "Bugie", "geheim&1", 8, 4, 80, "")
cfg_mode = stat.S_IMODE(os.stat(vm.config_file()).st_mode)
check(cfg_mode == 0o600 and vm.read_config()["user"] == "Bugie" and "password" not in vm.read_config()
      and "geheim" not in vm.config_file().read_text() and vm.read_state()["phase"] == "copying",
      "setup request: the account name in config.json (0600), the password not")
check(secrets() == [{"label": vm.SECRET_LABEL, "attrs": {"application": "bugos-windows-vm", "user": "Bugie"},
                     "secret": "geheim&1"}] and vm.account() == ("Bugie", "geheim&1"),
      "setup request: the password is in the Secret Service (application, user), read back exactly")
ok = vm.run_setup()
lv = libvirt()
calls = [c[0] for c in lv["calls"]]
check(ok and lv["pool"] and lv["pool_running"] and lv["net_active"] and "pool-define-as" in calls
      and "net-start" in calls, "setup: the storage pool and the NAT network are made and started")
check(lv["vols"].get(vm.DISK_VOL, {}).get("capacity") == "80G" and (POOLDIR / vm.ISO_VOL).read_bytes()
      == ISO.read_bytes(), "setup: an 80 GB disk, and the disc image copied into the pool")
copied = (POOLDIR / vm.UNATTEND_VOL).read_text()
check("<Name>Bugie</Name>" in copied and "geheim&amp;1" in copied and "<UILanguage>nl-NL</UILanguage>" in copied,
      "setup: the answer disc has the account and the disc's language")
check(lv["domain"]["state"] == "running" and lv["domain"]["mem_kib"] == 8192 * 1024 and watched
      and vm.read_state()["phase"] == "installing" and not vm.setup_request_file().exists(),
      "setup: the VM is defined and started, a key pressed for the disc, installing")
check("password" not in json.dumps(lv["virt_install"]) and "geheim" not in json.dumps(lv["calls"]),
      "setup: the password is never on a command line of virsh or virt-install")
writes = write_connections()
check(len(writes) == 2 and "--print-xml" in lv["virt_install"],
      f"setup: two read-write libvirt connections plus virt-install, so the password is asked at most three times "
      f"({writes})")
check("<listen type='none'/>" in lv["domain"]["graphics"], "setup: the VM is defined with its screen on no port")
starts = [w for w in writes if "start" in w]
check(len(starts) == 1 and starts[0][:2] == ["define", "start"] and starts[0].count("send-key") >= 10
      and starts[0].index("send-key") > starts[0].index("start"),
      "setup: the connection that defines and starts the VM also presses the keys for the disc (no second password "
      "while the disc waits)")
check("geheim" not in secret_argv() and '"lookup"' in secret_argv(),
      "setup: the answer file got the password from the Secret Service; never in secret-tool's argv")

forget_connections()
st = vm.status()
check(st.phase == "installing" and st.state == "running" and st.memory_mib == 8192 and st.vcpus == 4,
      "status: installing, running, 8 GB, 4 processors")
check(connections() and all(p["ro"] for p in connections()) and vm.address() == "127.0.0.1"
      and all(p["ro"] for p in connections()),
      "status and the address: read-only connections only (never a password prompt while the page or Start polls)")
s = libvirt()
s["domain"]["state"] = "shut off"
s["vols"][vm.DISK_VOL]["allocation"] = 21 * 1024 ** 3
STATE.write_text(json.dumps(s))
forget_connections()
st = vm.status()
lv = libvirt()
check(write_connections() == [["detach-disk", "detach-disk", "vol-delete", "vol-delete"]],
      f"install done: the discs are taken out on one read-write connection ({write_connections()})")
check(st.phase == "ready" and st.state == "stopped" and lv["domain"]["disks"] == ["sda"]
      and vm.ISO_VOL not in lv["vols"] and vm.UNATTEND_VOL not in lv["vols"] and st.disk_used == 21 * 1024 ** 3,
      "install done (stopped, Windows on its disk): the discs are taken out and deleted, the VM is ready")

# Install that ends early, and a disc that never boots.
vm.write_state("installing", since=1.0)
s = libvirt()
s["vols"][vm.DISK_VOL]["allocation"] = 300 * 1024 ** 2
STATE.write_text(json.dumps(s))
check(vm.reconcile("stopped") == "failed" and vm.read_state()["error"] == "install",
      "install: the VM stopped with almost nothing on its disk -> failed (install)")
vm.write_state("installing", since=1.0)
check(vm.reconcile("running") == "failed" and vm.read_state()["error"] == "boot",
      "install: still nothing on the disk ten minutes after the start -> failed (the disc did not boot)")
import time as _time  # noqa: E402
vm.write_state("installing", since=_time.time())
check(vm.reconcile("running") == "installing", "install: running and young -> still installing")

# Errors before anything is made.
reset_libvirt()
vm.write_setup_request(str(TMP / "photo.iso"), "Bugie", "x", 8, 4, 80)
check(not vm.run_setup() and vm.read_state() .get("error") == "iso" and libvirt()["domain"] is None,
      "setup: a file that is no disc image fails before anything is made")
real_free = vm.pool_free_bytes
vm.pool_free_bytes = lambda: 0
vm.write_setup_request(str(ISO), "Bugie", "x", 8, 4, 80)
check(not vm.run_setup() and vm.read_state().get("error") == "space" and not libvirt()["vols"],
      "setup: not enough free space fails before anything is copied")
vm.pool_free_bytes = real_free

# ----------------------------------------------------------------------------------- apps and FreeRDP ---
server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen(8)
vm.RDP_PORT = server.getsockname()[1]
threading.Thread(target=lambda: [server.accept()[0].close() for _ in iter(int, 1)], daemon=True).start()

reset_libvirt(pool=True, pool_running=True, net_active=True,
              domain={"state": "shut off", "mem_kib": 8388608, "vcpus": 4, "disks": ["sda"]},
              vols={vm.DISK_VOL: {"capacity": "80G", "allocation": 25 * 1024 ** 3}})
vm.write_state("ready")
# An older BugOS kept the password in config.json: the first run moves it to the Secret Service.
SECRETS.unlink()
vm.write_config({"user": "Bugie", "password": "geheim&1", "share_home": True, "apps": [], "known": []})
check(vm.ready(), "ready: set up, supported and defined")
SCAN = TMP / "scan.json"
icon = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
SCAN.write_text("\ufeff" + json.dumps([
    {"name": "Adobe Photoshop 2025", "path": r"C:\Program Files\Adobe\Photoshop.exe", "args": "", "icon": icon},
    {"name": "Notepad", "path": r"C:\Windows\System32\notepad.exe", "args": "", "icon": ""},
    {"name": "Uninstall Photoshop", "path": r"C:\Program Files\Adobe\uninstall.exe", "args": "", "icon": ""},
    {"name": "Broken", "path": "not a path", "args": "", "icon": ""},
    {"name": "Adobe Photoshop 2025", "path": r"C:\Program Files\Adobe\Photoshop.exe", "args": "", "icon": ""}]),
    encoding="utf-8")
os.environ["FAKE_SCAN"] = str(SCAN)
installer = TMP / "downloads" / "Photoshop_Set-Up.exe"
installer.parent.mkdir()
installer.write_bytes(b"MZ")
steps = []
code, added = vm.run_file(installer, steps.append)
runs = [json.loads(x) for x in LOG.read_text().splitlines() if '"argv"' in x]
first = runs[0]["stdin"]
check(code == 0 and libvirt()["domain"]["state"] == "running" and steps[:3] == ["starting", "running", "scanning"],
      "run a file: the VM starts, the program runs, then Find apps")
check(all(r["argv"] == ["/args-from:stdin"] for r in runs) and "/p:geheim&1" in first
      and "/v:127.0.0.1" in first and "/u:Bugie" in first, "FreeRDP: everything on stdin, the password never in argv")
check(r"/app:program:\\tsclient\bugos-file\Photoshop_Set-Up.exe,name:Photoshop_Set-Up" in first
      and f"/drive:bugos-file,{installer.parent}" in first and f"/drive:home,{TMP / 'home'}" in first,
      "run a file: its folder is shared as \\\\tsclient\\bugos-file, the Home folder as \\\\tsclient\\home")
check(any(x.startswith("/app:program:powershell.exe") and "bugos-scan" in x for x in runs[1]["stdin"]),
      "Find apps: PowerShell runs the scan script from the shared folder")
check([a["name"] for a in added] == ["Adobe Photoshop 2025"], f"Find apps after a file: only the new app is added ({added})")
desktop = vm.launcher_path(added[0]["slug"])
text = desktop.read_text()
check("Exec=bugos-windows-vm run adobe-photoshop-2025" in text and "StartupWMClass=bugos-winvm-adobe-photoshop-2025"
      in text and f"Icon={vm.icon_path('adobe-photoshop-2025')}" in text
      and vm.icon_path("adobe-photoshop-2025").read_bytes().startswith(b"\x89PNG"),
      "Start menu entry: runs the app, its window class, its icon from Windows")
check(r"C:\Windows\System32\notepad.exe" in vm.read_config()["known"], "Find apps: every path seen is remembered")
check("password" not in vm.read_config() and "geheim" not in vm.config_file().read_text()
      and [i["secret"] for i in secrets()] == ["geheim&1"]
      and stat.S_IMODE(os.stat(vm.config_file()).st_mode) == 0o600
      and vm.read_config()["user"] == "Bugie" and vm.read_config()["known"]
      and "moved from config.json to the Secret Service" in (TMP / "journal").read_text(),
      "migration: a password in config.json moves to the Secret Service once, and out of the file (still 0600)")
n_stores = secret_argv().count('"store"')
vm.account()
check(secret_argv().count('"store"') == n_stores, "migration: only once (then it is read from the Secret Service)")

LOG.write_text("")
check(vm.run_app("adobe-photoshop-2025") == 0, "run an app: FreeRDP ends fine")
run = [json.loads(x) for x in LOG.read_text().splitlines()][0]["stdin"]
check(r"/app:program:C:\Program Files\Adobe\Photoshop.exe,name:Adobe Photoshop 2025" in run
      and "/wm-class:bugos-winvm-adobe-photoshop-2025" in run, "run an app: the RemoteApp and its window class")
check(vm.run_app("nothing") == 2, "run an app that is not there: exit 2")
vm.update_config(share_home=False)
LOG.write_text("")
vm.run_app("adobe-photoshop-2025")
check(not any(x.startswith("/drive:home") for x in json.loads(LOG.read_text().splitlines()[0])["stdin"]),
      "Share Home folder off: the Home folder is not shared")

found = vm.parse_scan(SCAN.read_text(encoding="utf-8"))
check([a["name"] for a in found] == ["Adobe Photoshop 2025", "Notepad"] and vm.is_system_app(found[1]["path"]),
      "parse the scan: BOM, duplicates, uninstallers and bad paths left out; Notepad is Windows' own")
check(vm.parse_scan("") == [] and vm.parse_scan("{not json") == []
      and len(vm.parse_scan(json.dumps({"name": "One", "path": r"C:\a\one.exe"}))) == 1,
      "parse the scan: empty or broken output; one app as an object")
again = vm.add_apps([{"name": "Adobe Photoshop 2025", "path": r"C:\Program Files\Adobe\Photoshop.exe", "args": ""},
                     {"name": "Adobe Photoshop 2025", "path": r"C:\Other\Photoshop.exe", "args": ""}])
check([a["slug"] for a in again] == ["adobe-photoshop-2025-2"], "add apps: the same app once; a second name gets -2")
check(vm.add_app_by_path("Tool", "notapath") is None and vm.add_app_by_path("Tool", r"D:\Tools\tool.exe")["slug"]
      == "tool", "add an app by hand: only a Windows .exe path")
check(vm.remove_app("tool") and not vm.launcher_path("tool").exists() and "tool" not in
      [a["slug"] for a in vm.apps()], "remove an app: its Start entry is gone")

check(vm.set_resources(12, 6) and json.loads(LOG.read_text().splitlines()[-1])["virt-xml"][-4:]
      == ["--memory", "memory=12288,currentMemory=12288", "--vcpus", "6,sockets=1,cores=6,threads=1"],
      "change memory and processors with virt-xml (one socket)")

# No Secret Service (a locked wallet the user did not open, or no session bus): the password stays in config.json.
os.environ["FAKE_SECRET_DOWN"] = "1"
(TMP / "journal").write_text("")
stored = vm.save_account("Bugie", "anders!2")
check(not stored and vm.read_config()["password"] == "anders!2" and vm.read_config()["user"] == "Bugie"
      and stat.S_IMODE(os.stat(vm.config_file()).st_mode) == 0o600 and vm.read_config()["apps"],
      "no Secret Service: the password stays in config.json (0600), the rest of the config kept")
check("the Secret Service did not take it" in (TMP / "journal").read_text() and "Cannot autolaunch" in
      (TMP / "journal").read_text() and "anders" not in (TMP / "journal").read_text(),
      "no Secret Service: the journal says why (never the password)")
LOG.write_text("")
check(vm.account() == ("Bugie", "anders!2") and vm.run_app("adobe-photoshop-2025") == 0
      and "/p:anders!2" in json.loads(LOG.read_text().splitlines()[0])["stdin"],
      "no Secret Service: Windows apps still run with the password from config.json")
os.environ["FAKE_SECRET_DOWN"] = "0"
check(vm.account() == ("Bugie", "anders!2") and "password" not in vm.read_config()
      and [i["secret"] for i in secrets()] == ["anders!2"],
      "Secret Service back: the password moves there and out of config.json")
check("anders" not in secret_argv() and "geheim" not in secret_argv(), "secret-tool: the password never in argv")

# No password at all (the wallet stayed locked): the VM is not started and FreeRDP not run.
SECRETS.write_text("[]")
s = libvirt()
s["domain"]["state"] = "shut off"
STATE.write_text(json.dumps(s))
LOG.write_text("")
check(vm.run_app("adobe-photoshop-2025") == 4 and LOG.read_text() == "" and libvirt()["domain"]["state"] == "shut off"
      and vm.run_desktop() == 4 and vm.run_file(installer) == (4, []),
      "no password: exit 4, the VM not started, no FreeRDP")
vm.save_account("Bugie", "geheim&1")

# A VM made by an older BugOS has its screen on a TCP port: the next start moves it off the network on the same
# connection (no extra password); a VM that is already right is only started.
s = libvirt()
s["domain"].update(state="shut off", graphics="<graphics type='spice' autoport='yes'><listen type='address'/></graphics>")
STATE.write_text(json.dumps(s))
forget_connections()
check(vm.start_vm() and write_connections() == [["update-device", "start"]]
      and libvirt()["domain"]["graphics"] == "<graphics type='spice'><listen type='none'/></graphics>"
      and libvirt()["domain"]["state"] == "running",
      f"an older VM: its screen is taken off the network when it starts, on one connection ({write_connections()})")
s = libvirt()
s["domain"]["state"] = "shut off"
STATE.write_text(json.dumps(s))
forget_connections()
check(vm.start_vm() and write_connections() == [["start"]], "a VM with its screen on no port: only started")
LOG.write_text("")
check(vm.show_screen() and _wait_for_log("virt-viewer")
      and json.loads(LOG.read_text().splitlines()[0])["virt-viewer"][:4] == ["--attach", "--connect", "qemu:///system",
                                                                            "--wait"],
      "Show screen: virt-viewer attaches through libvirt (the screen has no port)")

# A VM that does not start: run_program says 3, no FreeRDP.
s = libvirt()
s["domain"]["state"] = "shut off"
STATE.write_text(json.dumps(s))
vm.start_vm = lambda: False
LOG.write_text("")
check(vm.run_app("adobe-photoshop-2025") == 3 and LOG.read_text() == "",
      "the VM does not start: exit 3 and no FreeRDP")
import importlib  # noqa: E402
vm = importlib.reload(vm)
vm.RDP_PORT = server.getsockname()[1]

# needs-windows.txt
check(vm.needs_windows("OfficeSetup.exe") and vm.needs_windows("Photoshop_Set-Up.exe")
      and vm.needs_windows("/x/AutoCAD_2026_English_Win_64bit.exe") and not vm.needs_windows("npp.8.7.Installer.exe")
      and not vm.needs_windows("Steam.exe"), "needs-windows.txt: Office, Adobe, Autodesk yes; Notepad++ and Steam no")

# Delete.
forget_connections()
s = libvirt()
s["domain"]["state"] = "running"
STATE.write_text(json.dumps(s))
check(vm.delete_vm() and write_connections() == [["destroy", "undefine", "vol-delete", "vol-delete", "vol-delete"]],
      f"delete: one read-write connection for the VM and its storage ({write_connections()})")
check(vm.delete_vm() and libvirt()["domain"] is None and not vm.apps() and not vm.config_file().exists()
      and not list(vm.applications_dir().glob("bugos-winvm-*.desktop")) and secrets() == [],
      "delete: the VM, its storage, the config, the password and every Start entry are gone")
check(vm.status().phase == "none", "after delete: not set up")

# ----------------------------------------------------------------------------------- the command ---
CLI = ROOT / "system_files/usr/bin/bugos-windows-vm"
env = dict(os.environ, BUGOS_PYLIB=str(PYLIB))
p = subprocess.run([sys.executable, str(CLI), "needs-windows", "OfficeSetup.exe"], env=env)
q = subprocess.run([sys.executable, str(CLI), "needs-windows", "notepad.exe"], env=env)
check(p.returncode == 0 and q.returncode == 1, "bugos-windows-vm needs-windows: exit 0 / 1")
r = subprocess.run([sys.executable, str(CLI), "status", "--json"], env=env, capture_output=True, text=True)
check(r.returncode == 0 and json.loads(r.stdout)["phase"] == "none", "bugos-windows-vm status --json")
r = subprocess.run([sys.executable, str(CLI), "supported"], env=dict(env, BUGOS_KVM_DEVICE=str(TMP / "nokvm")),
                   capture_output=True, text=True)
check(r.returncode == 1 and "virtualization" in r.stdout, "bugos-windows-vm supported: no KVM -> exit 1 and why")
r = subprocess.run([sys.executable, str(CLI), "run-file", str(installer)], env=env, capture_output=True, text=True)
check(r.returncode == 3, "bugos-windows-vm run-file without a VM: exit 3 (nothing started)")

# ----------------------------------------------------------------------------------- the page ---
import bugos_config as bi  # noqa: E402
from bugos_ui import maak_app  # noqa: E402
app = maak_app("bugos-settings", "bugos-settings", ["test"])
import bugos_settings_onderdelen as so  # noqa: E402
import bugos_settings_windows_vm as page_mod  # noqa: E402

check("windows-apps" in so.BETA_PAGES, "page: Beta (BETA_PAGES)")
bi.VOORBEELD = False
os.environ["BUGOS_KVM_DEVICE"] = str(TMP / "nokvm")
page_mod.vm.KVM_DEVICE = str(TMP / "nokvm")
check(not page_mod.WindowsAppsPage.vm_supported(), "page: no virtual machine without /dev/kvm")
journal = (TMP / "settings-journal").read_text()
check("Apps and gaming > Windows apps > Virtual machine hidden: no " in journal and "hardware virtualization" in journal,
      "page: why it is hidden goes to the journal")
page_mod.vm.KVM_DEVICE = str(TMP / "kvm")
class NoWindow:
    pass


page_mod.vm.KVM_DEVICE = str(TMP / "nokvm")
plain = page_mod.WindowsAppsPage(NoWindow())
plain.show()
app.processEvents()
check(plain.install.isVisibleTo(plain) and plain.advanced_row.isVisibleTo(plain)
      and not plain.card.isVisibleTo(plain) and not plain.apps_card.isVisibleTo(plain),
      "page: without /dev/kvm the Windows programs are there, the virtual machine is not")
plain.close()
page_mod.vm.KVM_DEVICE = str(TMP / "kvm")
check(page_mod.WindowsAppsPage.vm_supported(), "page: virtual machine with KVM and the programs")
bi.VOORBEELD = True


class FakeWindow:
    pass


from PySide6.QtGui import QAction  # noqa: E402
found = page_mod.FoundAppsDialog(None, [{"name": "Tom & Jerry", "path": r"C:\Games\tom.exe"}])
shown = [QAction(b.text()).iconText() for b in found.boxes]
check(shown == ["Tom & Jerry"], f"B393: Find apps shows an app name with its & ({shown})")
page = page_mod.WindowsAppsPage(FakeWindow())
page.resize(900, 900)
page.show()
app.processEvents()
check(page.beta_label is not None, "page: the Beta badge next to its title")
page.show_status(vm.Status(phase="none", state="none"))
check(page.action.text() == "Set up" and page.vm_row.uitleg.text() == "Not set up"
      and not any(r.isVisibleTo(page) for r in page.ready_rows) and not page.apps_card.isVisibleTo(page),
      "page: not set up -> one row with Set up, nothing else")
page.show_status(vm.Status(phase="copying", percent=42))
check(page.action.text() == "Cancel" and page.bar_row.isVisibleTo(page) and page.bar.value() == 42
      and "42%" in page.vm_row.uitleg.text(), "page: copying -> progress and Cancel")
page.show_status(vm.Status(phase="installing", state="running"))
check(page.bar.maximum() == 0 and "20 to 40 minutes" in page.vm_row.uitleg.text()
      and any(i[1] == "Show screen" for i in page.more_items()), "page: installing -> busy bar, Show screen")
page.show_status(vm.Status(phase="failed", error="boot", state="running"))
check(page.action.text() == "Try again" and page.vm_row.uitleg.text() == "The disc image didn't start."
      and any(i[1] == "Remove" for i in page.more_items()), "page: failed -> one honest line, Try again, Remove")
page.show_status(vm.Status(phase="ready", state="stopped", memory_mib=8192, vcpus=4, disk_capacity=80 * 10 ** 9,
                           disk_used=23 * 10 ** 9, apps=[{"slug": "word", "name": "Word", "path": "C:\\w.exe"}]))
check(page.action.text() == "Start" and page.memory_row.isEnabled() and page.memory_row.uitleg.text() == "8 GB"
      and page.disk_row.uitleg.text() == "23 GB used of 80 GB" and page.apps_card.isVisibleTo(page),
      "page: ready and stopped -> Start, memory can change, disk use, the apps")
page.show_status(vm.Status(phase="ready", state="running", memory_mib=8192, vcpus=4, apps=[]))
check(page.action.text() == "Stop" and not page.memory_row.isEnabled()
      and "Stop Windows to change this" in page.memory_row.uitleg.text()
      and any(i[1] == "Force stop" for i in page.more_items()),
      "page: running -> Stop; memory and processors disabled with the reason; Force stop in More")
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
rows = [w.titel.text() for w in page.apps_card.findChildren(type(page.vm_row))]
check(rows == ["No apps yet"], f"page: no apps -> one line ({rows})")
check(page_mod.error_text("space") == "Not enough free space on this PC."
      and page_mod.error_text("unknown") == "Setting up Windows failed.", "page: error lines")

d = page_mod.SetupDialog(None)
check(d.problem() == "Choose a Windows disc image.", "setup dialog: a disc image first")
d.set_iso(str(TMP / "photo.iso"))
check(d.problem() == "This file isn't a Windows disc image.", "setup dialog: no ISO -> said at once")
d.set_iso(str(ISO))
d.user.setText("Administrator")
check(d.problem() == "Choose another account name.", "setup dialog: a name Windows keeps -> another name")
d.user.setText("Bugie")
d.password.setText("a")
d.password2.setText("b")
check(d.problem() == "The two passwords are not the same.", "setup dialog: two different passwords")
d.password2.setText("a")
d.memory.gekozen.emit(4)
check(d.problem() == "" and d.request()["memory_gib"] == 4 and d.request()["iso"] == str(ISO),
      "setup dialog: all right -> the request has the choices")

# The install window's error with an action button (bugos-exe: Run in Windows).
from bugos_install_window import InstallWindow, StdinDriver  # noqa: E402
w = InstallWindow("x")
answers = []
w.answered.connect(answers.append)
w.fail("Not installed", "It doesn't work with Wine.", "Run in Windows")
check(w.primary.text() == "Run in Windows" and not w.secondary.isHidden() and w.secondary.text() == "Close",
      "install window: an error with an action -> the action and Close")
w.primary.click()
w.fail("Not installed", "", "Run in Windows")
w.secondary.click()
w.fail("Not installed", "")
w.primary.click()
check(answers == ["action", "done", "done"], f"install window: action, Close and a plain error answer ({answers})")


class FakeApp:
    def exit(self, _code):
        pass


drv = StdinDriver.__new__(StdinDriver)
drv.window, drv.app, drv.waiting = InstallWindow("y"), FakeApp(), False
drv.command(["error", "Head", "Detail", "Run in Windows"])
check(drv.waiting and drv.window.primary.text() == "Run in Windows", "install window over stdin: error with an action")

server.close()
import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
print(f"{errors} error(s).")
sys.exit(1 if errors else 0)
