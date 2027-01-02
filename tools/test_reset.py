#!/usr/bin/env python3
"""Reset this PC (bugos_reset, /usr/libexec/bugos-reset) on a made-up system in a temporary folder.

Nothing on this computer changes. The checks with other drives need real mounts: as root they run in a mount
namespace of their own (unshare), so nothing is left behind. Without root they are skipped and the test says so;
CI runs it with sudo.

Usage:  sudo python3 tools/test_reset.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ROOT / "system_files"
sys.path.insert(0, str(FILES / "usr" / "lib" / "bugos" / "python"))
sys.dont_write_bytecode = True

import bugos_reset as reset  # noqa: E402

MOUNTS = os.geteuid() == 0 and shutil.which("unshare") is not None
if MOUNTS and os.environ.get("BUGOS_RESET_NAMESPACE") != "1":
    if subprocess.run(["unshare", "-m", "--propagation", "private", "true"], capture_output=True).returncode == 0:
        os.environ["BUGOS_RESET_NAMESPACE"] = "1"
        os.execvp("unshare", ["unshare", "-m", "--propagation", "private", sys.executable, __file__])
    MOUNTS = False

TMP = Path(tempfile.mkdtemp(prefix="bugos-reset-test-"))
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


def put(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def mount(target: Path, source: Path | None = None) -> None:
    target.mkdir(parents=True, exist_ok=True)
    command = ["mount", "--bind", str(source), str(target)] if source else ["mount", "-t", "tmpfs", "none", str(target)]
    subprocess.run(command, check=True)


def system(name: str) -> Path:
    """A small installed BugOS that someone used."""
    root = TMP / name
    put(root / "run" / "ostree-booted", "")
    put(root / "proc" / "cmdline", "root=UUID=1 rw")
    defaults = root / "usr" / "etc"
    put(defaults / "passwd", "root:x:0:0::/root:/bin/bash\n")
    put(defaults / "hostname", "bugos\n")
    put(defaults / "fstab", "# default\n")
    put(defaults / "plasma-setup-done", "")
    put(defaults / "sudoers.d" / "default", "wheel")
    (defaults / "localtime").symlink_to("../usr/share/zoneinfo/UTC")
    (defaults / "systemd").mkdir()
    (defaults / "secret").write_text("s")
    (defaults / "secret").chmod(0o600)
    etc = root / "etc"
    shutil.copytree(defaults, etc, symlinks=True)
    put(etc / "passwd", "root:x:0:0::/root:/bin/bash\nsam:x:1000:1000::/var/home/sam:/bin/bash\n")
    put(etc / "fstab", "UUID=abc / btrfs defaults 0 0\n")
    put(etc / "crypttab", "luks-1 UUID=2 none\n")
    put(etc / "default" / "grub", "GRUB_TIMEOUT=1\n")
    put(etc / "default" / "useradd", "SHELL=/bin/zsh\n")
    put(etc / "NetworkManager" / "system-connections" / "wifi.nmconnection", "psk=geheim")
    put(etc / "sudoers.d" / "mine", "sam ALL=(ALL) NOPASSWD: ALL")
    (etc / "localtime").unlink()
    (etc / "localtime").symlink_to("../usr/share/zoneinfo/Europe/Amsterdam")
    (etc / "hostname").unlink()
    (etc / "hostname").mkdir()   # a folder where a file belongs
    (etc / "systemd").rmdir()
    put(etc / "systemd", "a file where a folder belongs")
    put(root / "var" / "lib" / "flatpak" / "app" / "org.example" / "file")
    put(root / "var" / "roothome" / ".bash_history", "secret")
    put(root / "var" / "log" / "old.log")
    put(root / "var" / "home" / "sam" / "Documents" / "letter.txt", "Dear reader")
    return root


def listing(folder: Path) -> list[str]:
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


# ------------------------------------------------------------- when it may ---
root = system("may")
check(reset.cannot_reset(root) == "", "an installed BugOS can be reset")
put(root / "proc" / "cmdline", "root=live:LABEL=x rd.live.image quiet")
check("USB" in reset.cannot_reset(root), "not from the installation USB")
put(root / "proc" / "cmdline", "root=UUID=1")
(root / "usr" / "etc" / "passwd").unlink()
check("/usr/etc" in reset.cannot_reset(root), "not without the default settings")
(root / "run" / "ostree-booted").unlink()
check("ostree" in reset.cannot_reset(root), "not on another system")

# -------------------------------------------------------------------- /etc ---
root = system("etc")
etc, defaults = root / "etc", root / "usr" / "etc"
errors = reset.reset_etc(etc, defaults)
check(errors == [], f"/etc: no errors {errors}")
check((etc / "passwd").read_text() == (defaults / "passwd").read_text(), "/etc: the accounts are gone")
check((etc / "fstab").read_text().startswith("UUID=abc"), "/etc: fstab stays as the installer wrote it")
check((etc / "crypttab").is_file() and (etc / "default" / "grub").is_file(), "/etc: crypttab and default/grub stay")
check(not (etc / "default" / "useradd").exists(), "/etc: other files next to a kept one go")
check(not (etc / "NetworkManager").exists(), "/etc: saved networks and their passwords are gone")
check(listing(etc / "sudoers.d") == ["default"], "/etc: added rules are gone")
check(os.readlink(etc / "localtime").endswith("UTC"), "/etc: a changed link is the default link again")
check((etc / "hostname").is_file() and (etc / "systemd").is_dir(), "/etc: file and folder are put right")
check(((etc / "secret").stat().st_mode & 0o777) == 0o600, "/etc: permissions as in the defaults")
check(not [p for p in listing(etc) if p.endswith(".bugos-reset")], "/etc: no half-written files stay")
expected = sorted({*listing(defaults), "crypttab", "default", "default/grub"})
check(listing(etc) == expected, f"/etc: exactly the defaults and the kept files ({set(listing(etc)) ^ set(expected)})")

# -------------------------------------------------------------------- /var ---
outside = TMP / "outside"
put(outside / "keep.txt")
root = system("var")
var = root / "var"
put(var / "lib" / reset.FLAG_NAME / "pending", "{}")
(var / "home" / "sam" / "link-out").symlink_to(outside)
(var / "home" / "sam" / "file-link").symlink_to(outside / "keep.txt")
os.mkfifo(var / "home" / "sam" / "pipe")
deep = var / "home" / "sam" / "deep"
fd = os.open(var / "home" / "sam", os.O_RDONLY)
for _ in range(1500):   # deeper than Python's recursion and than a usual limit of open files
    os.mkdir("d", dir_fd=fd)
    child = os.open("d", os.O_RDONLY, dir_fd=fd)
    os.close(fd)
    fd = child
os.close(fd)
eraser = reset.erase_var(var)
check(eraser.errors == [], f"/var: no errors {eraser.errors[:3]}")
check(listing(var) == ["lib", f"lib/{reset.FLAG_NAME}", f"lib/{reset.FLAG_NAME}/pending"],
      f"/var: everything is gone but the request ({listing(var)[:8]})")
check((outside / "keep.txt").is_file(), "/var: what a link points to is not touched")

if MOUNTS:
    drive = TMP / "drive"
    put(drive / "game.bin")
    root = system("mounts")
    var = root / "var"
    shutil.rmtree(var / "home")
    mount(var / "home")   # the home partition of BugOS
    put(var / "home" / "sam" / "letter.txt")
    mount(var / "mnt" / "data")   # another drive
    put(var / "mnt" / "data" / "photo.jpg")
    mount(var / "home" / "sam" / "Games", drive)   # another drive inside a home folder
    eraser = reset.erase_var(var)
    check(eraser.errors == [], f"mounts: no errors {eraser.errors}")
    check(not (var / "home" / "sam" / "letter.txt").exists(), "mounts: the home partition of BugOS is erased")
    check((var / "mnt" / "data" / "photo.jpg").is_file(), "mounts: another drive is not touched")
    check((drive / "game.bin").is_file(), "mounts: another drive inside a home folder is not touched")
    check(sorted(eraser.skipped) == ["home/sam/Games", "mnt/data"], f"mounts: both are noted ({eraser.skipped})")
    for target in (var / "home" / "sam" / "Games", var / "mnt" / "data", var / "home"):
        subprocess.run(["umount", str(target)], check=True)
else:
    print("SKIP  mounts: needs root (run with sudo)")

# ----------------------------------------------------------- other versions ---
checksum = "a" * 64
STATUS = f"""  default {checksum}.1 (staged)
    origin refspec: x
* default {checksum}.0
    version: 2026.12.30
    origin: <unknown origin type>
  default {"b" * 64}.0 (rollback)
    Pinned: yes
"""
check([d["booted"] for d in reset.parse_deployments(STATUS)] == [False, True, False], "versions: read from ostree")
called: list[list[str]] = []


def fake_ostree(command, **_kw):
    called.append(command[2:])
    return subprocess.CompletedProcess(command, 0, STATUS if command[2] == "status" else "", "")


check(reset.remove_other_deployments(fake_ostree) == [], "versions: no errors")
check(called == [["status"], ["pin", "--unpin", "2"], ["undeploy", "2"], ["undeploy", "0"]],
      f"versions: all but the running one, from the end ({called})")
called.clear()
STATUS = f"  default {checksum}.0\n"
check(bool(reset.remove_other_deployments(fake_ostree)) and called == [["status"]],
      "versions: without a clear running version nothing is removed")

# --------------------------------------------------------- the whole reset ---
said: list[str] = []
root = system("whole")
check(reset.perform(root, said.append, lambda: []) == 1 and (root / "var" / "home" / "sam").is_dir(),
      "reset: nothing happens when nothing was asked")
reset.write_request(root)
check(reset.pending_file(root).is_file(), "reset: the request is written")
check(reset.perform(root, said.append, lambda: []) == 0, "reset: done")
check(not (root / "var" / "home" / "sam").exists(), "reset: the files are gone")
check("sam" not in (root / "etc" / "passwd").read_text(), "reset: the account is gone")
check(not reset.flag_dir(root).exists(), "reset: the request is gone, the next start is a normal one")
log = (root / "var" / "log" / reset.LOG_NAME).read_text()
check("reset done" in log and "error:" not in log, "reset: written down in /var/log/bugos-reset.log")

root = system("tries")
reset.write_request(root)
reset.pending_file(root).write_text(json.dumps({"attempts": reset.MAX_ATTEMPTS}))
check(reset.perform(root, said.append, lambda: []) == 1 and (root / "var" / "home" / "sam").is_dir()
      and not reset.flag_dir(root).exists(), "reset: after three failed tries it stops asking")
root = system("live")
reset.write_request(root)
put(root / "proc" / "cmdline", "rd.live.image")
check(reset.perform(root, said.append, lambda: []) == 1 and (root / "var" / "home" / "sam").is_dir(),
      "reset: refused on the installation USB, and nothing is removed")

# ---------------------------------------------------------- the root helper ---
loader = importlib.machinery.SourceFileLoader("bugos_reset_helper", str(FILES / "usr" / "libexec" / "bugos-reset"))
helper = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(helper)
helper.log = lambda *_a, **_k: None
asked: list[str] = []
reset.cannot_reset = lambda root=Path("/"): ""
reset.write_request = lambda root=Path("/"): asked.append("request")
reset.cancel_request = lambda root=Path("/"): asked.append("cancel")


def answers(packages: list, codes: dict):
    def fake_run(*command, **_kw):
        asked.append(" ".join(command))
        if command[:2] == ("rpm-ostree", "status"):
            return 0, json.dumps({"deployments": [{"requested-packages": packages}]})
        return codes.get(command[1], 0), ""
    return fake_run


helper.run = answers([], {})
check(helper.main(["schedule"]) == 0 and asked == ["rpm-ostree status --json", "request", "systemctl reboot"],
      f"helper: asks and restarts ({asked})")
asked.clear()
helper.run = answers(["vim"], {})
check(helper.main(["schedule"]) == 0 and "rpm-ostree reset --overlays --overrides --initramfs" in asked,
      "helper: added packages are removed first")
asked.clear()
helper.run = answers(["vim"], {"reset": 1})
check(helper.main(["schedule"]) == 3 and "request" not in asked, "helper: when that fails, nothing is asked")
asked.clear()
helper.run = answers([], {"reboot": 1})
check(helper.main(["schedule"]) == 4 and asked[-1] == "cancel",
      "helper: when the restart fails, the request is taken back (no surprise reset later)")
reset.cannot_reset = lambda root=Path("/"): "running from the installation USB"
asked.clear()
check(helper.main(["schedule"]) == 5 and asked == [], "helper: refused where it cannot reset")
check(helper.main([]) == 2 and helper.main(["run", "x"]) == 2, "helper: nothing else is accepted")

# ------------------------------------------------------------------- wiring ---
unit = (FILES / "usr" / "lib" / "systemd" / "system" / "bugos-reset.service").read_text()
check(f"ConditionPathExists=/var/lib/{reset.FLAG_NAME}/pending" in unit, "unit: starts only when asked")
check("SuccessAction=reboot" in unit and "ConditionKernelCommandLine=!rd.live.image" in unit,
      "unit: restarts when done, never on the installation USB")
build = (ROOT / "build_files" / "build.sh").read_text()
check("ln -sf ../bugos-reset.service /usr/lib/systemd/system/sysinit.target.wants/" in build,
      "build: enabled from /usr, which the reset does not change")
policy = (FILES / "usr" / "share" / "polkit-1" / "actions" / "org.bugos.reset.policy").read_text()
check("auth_admin_keep" not in policy and "/usr/libexec/bugos-reset" in policy and ">schedule<" in policy,
      "polkit: an administrator's password every time")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{failures} failed" if failures else "\nAll checks passed")
sys.exit(1 if failures else 0)
