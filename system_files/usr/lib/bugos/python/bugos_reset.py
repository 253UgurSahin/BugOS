"""Reset this PC (Settings > Updates > Recovery): a clean BugOS on the same drive, without an installation USB.

Removed: every account with its files, every app and setting (/var), every change to /etc, packages added with
rpm-ostree and the other versions of BugOS. Kept: the BugOS version that runs, the partitions (so Windows and other
drives are not touched) and the few files in /etc the computer needs to start (KEEP_ETC). After it there is no
account, so the sign-in screen first makes one (bugos-user-check and plasma-setup).

Two steps, both in /usr/libexec/bugos-reset (root):
  schedule   from Settings: writes the request (PENDING) and restarts.
  run        bugos-reset.service, early in that start, before anything writes to /var: erases and restarts.

Erasing never crosses into another mounted file system, except the home partition of BugOS itself (ENTER_MOUNTS, and
only on a local file system). A power cut halfway is fine: the request stays until the end and the next start goes on.

All paths come from a root folder, so the tests run on a made-up system (tools/test_reset.py).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

# /etc entries that describe this computer and its disks, not what someone did with it: they stay.
KEEP_ETC = frozenset({"fstab", "crypttab", "machine-id", "vconsole.conf", "default/grub", "kernel/cmdline"})
# Mounts inside /var that belong to BugOS itself and are erased too (the installer gives /var/home its own partition).
ENTER_MOUNTS = ("home", "log")
LOCAL_FILE_SYSTEMS = frozenset({"btrfs", "ext2", "ext3", "ext4", "xfs", "f2fs", "bcachefs", "tmpfs"})
FLAG_NAME = "bugos-reset"          # /var/lib/bugos-reset: survives the erasing until the very end
LOG_NAME = "bugos-reset.log"       # /var/log/bugos-reset.log: what the reset did, on the new system
MAX_ATTEMPTS = 3
DEEP = 100                         # folders deeper than this move up first (open files and recursion have a limit)


def flag_dir(root: Path) -> Path:
    return root / "var" / "lib" / FLAG_NAME


def pending_file(root: Path) -> Path:
    return flag_dir(root) / "pending"


def cannot_reset(root: Path = Path("/")) -> str:
    """Why this system cannot be reset ('' when it can)."""
    if not (root / "run" / "ostree-booted").exists():
        return "not an installed BugOS (no /run/ostree-booted)"
    try:
        if "rd.live.image" in (root / "proc" / "cmdline").read_text(errors="replace").split():
            return "running from the installation USB"
    except OSError:
        pass
    # The default settings of this version: without them /etc cannot be made new.
    if not (root / "usr" / "etc" / "passwd").is_file():
        return "no default settings in /usr/etc"
    return ""


# ------------------------------------------------------------------ erasing ---

def mount_id(fd: int) -> int:
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            return int(line.split()[1])
    raise OSError("no mnt_id")


def file_system(mnt: int) -> str:
    """The type of the mount with this id ('' when unknown)."""
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        first, _, last = line.partition(" - ")
        if first.split()[0] == str(mnt):
            return last.split()[0]
    return ""


class Eraser:
    """Removes what is in a folder. Never follows a link and never goes into another mount (see the module text).
    Goes on after an error; `errors` lists what stayed."""

    def __init__(self, keep: frozenset[str] = frozenset(), enter: frozenset[str] = frozenset()):
        self.keep = keep          # paths below the top that stay
        self.enter = enter        # paths below the top that may be mounts of their own
        self.errors: list[str] = []
        self.skipped: list[str] = []
        self.removed = 0
        self._deep = 0

    def contents(self, top: Path) -> None:
        fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            self._mount(fd, "", mount_id(fd))
        finally:
            os.close(fd)

    def _mount(self, fd: int, rel: str, mnt: int) -> None:
        """Everything in one mounted file system, starting at its top folder here."""
        while True:   # again while deep folders were moved up to this top
            moved = self._deep
            self._folder(fd, rel, mnt, 0, fd)
            if self._deep == moved:
                return

    def _folder(self, fd: int, rel: str, mnt: int, depth: int, top: int) -> None:
        try:
            with os.scandir(fd) as entries:
                names = [e.name for e in entries]
        except OSError as e:
            self.errors.append(f"{rel or '.'}: {e.strerror}")
            return
        for name in names:
            path = f"{rel}/{name}" if rel else name
            if path in self.keep:
                continue
            try:
                if stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                    self._subfolder(fd, name, path, mnt, depth, top)
                else:
                    os.unlink(name, dir_fd=fd)
                    self.removed += 1
            except FileNotFoundError:
                pass
            except OSError as e:
                self.errors.append(f"{path}: {e.strerror}")

    def _subfolder(self, fd: int, name: str, path: str, mnt: int, depth: int, top: int) -> None:
        child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        try:
            child_mount = mount_id(child)
            if child_mount != mnt:
                if path in self.enter and file_system(child_mount) in LOCAL_FILE_SYSTEMS:
                    self._mount(child, path, child_mount)   # the mount itself stays
                else:
                    self.skipped.append(path)
                return
            if depth >= DEEP:
                self._deep += 1
                os.rename(name, f".bugos-reset-deep-{self._deep}", src_dir_fd=fd, dst_dir_fd=top)
                return
            if os.fstat(child).st_ino == 256:   # a btrfs subvolume: a read-only snapshot would keep its files
                _writable_subvolume(child)
            self._folder(child, path, mnt, depth + 1, top)
        finally:
            os.close(child)
        try:
            os.rmdir(name, dir_fd=fd)
            self.removed += 1
        except OSError as e:
            # Not empty: something inside stayed on purpose (kept, another mount) or is already in errors.
            inside = (*self.keep, *self.skipped, *(x.partition(": ")[0] for x in self.errors))
            if not any(p.startswith(path + "/") for p in inside):
                self.errors.append(f"{path}: {e.strerror}")


def _writable_subvolume(fd: int) -> None:
    if shutil.which("btrfs"):
        subprocess.run(["btrfs", "property", "set", "-f", "-ts", f"/proc/self/fd/{fd}", "ro", "false"],
                       pass_fds=(fd,), capture_output=True, check=False)


# ---------------------------------------------------------------------- /etc ---

def _copy_entry(source: Path, target: Path) -> None:
    """One file or link from the defaults to /etc, ready before it takes the old one's place."""
    info = source.lstat()
    new = target.with_name(target.name + ".bugos-reset")
    if new.is_dir() and not new.is_symlink():
        shutil.rmtree(new)
    elif os.path.lexists(new):
        new.unlink()
    if stat.S_ISLNK(info.st_mode):
        os.symlink(os.readlink(source), new)
    elif stat.S_ISREG(info.st_mode):
        shutil.copyfile(source, new, follow_symlinks=False)
    else:
        return
    _copy_attributes(source, new, info)
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    os.replace(new, target)


def _copy_attributes(source: Path, target: Path, info: os.stat_result) -> None:
    try:
        os.chown(target, info.st_uid, info.st_gid, follow_symlinks=False)
    except PermissionError:
        pass   # (the tests run as an ordinary user)
    shutil.copystat(source, target, follow_symlinks=False)


def reset_etc(etc: Path, defaults: Path, keep: frozenset[str] = KEEP_ETC) -> list[str]:
    """Make /etc the same as the defaults of this version (/usr/etc), except `keep`. First every default is put in
    place, then what does not belong goes: a needed file is never missing in between."""
    errors: list[str] = []
    for folder, folders, files in os.walk(defaults):
        rel = Path(folder).relative_to(defaults)
        links = [d for d in folders if os.path.islink(os.path.join(folder, d))]
        for name in [d for d in folders if d not in links]:
            path = (rel / name).as_posix()
            target = etc / path
            try:
                if os.path.lexists(target) and (target.is_symlink() or not target.is_dir()):
                    target.unlink()
                target.mkdir(exist_ok=True)
                _copy_attributes(Path(folder) / name, target, (Path(folder) / name).lstat())
            except OSError as e:
                errors.append(f"etc/{path}: {e.strerror}")
        for name in files + links:
            path = (rel / name).as_posix()
            if path in keep and os.path.lexists(etc / path):
                continue
            try:
                _copy_entry(Path(folder) / name, etc / path)
            except OSError as e:
                errors.append(f"etc/{path}: {e.strerror}")
    for folder, folders, files in os.walk(etc, topdown=True):
        rel = Path(folder).relative_to(etc)
        for name in list(folders) + files:
            path = (rel / name).as_posix()
            if path in keep or os.path.lexists(defaults / path):
                continue
            full = Path(folder) / name
            try:
                if full.is_dir() and not full.is_symlink():
                    inside = frozenset(k[len(path) + 1:] for k in keep if k.startswith(path + "/"))
                    eraser = Eraser(keep=inside)
                    eraser.contents(full)
                    errors += [f"etc/{path}/{x}" for x in eraser.errors]
                    folders.remove(name)
                    if not any(full.iterdir()):
                        full.rmdir()
                else:
                    full.unlink()
            except OSError as e:
                errors.append(f"etc/{path}: {e.strerror}")
    return errors


def erase_var(var: Path) -> Eraser:
    eraser = Eraser(keep=frozenset({f"lib/{FLAG_NAME}"}), enter=frozenset(ENTER_MOUNTS))
    eraser.contents(var)
    return eraser


# --------------------------------------------------- other versions of BugOS ---

def parse_deployments(text: str) -> list[dict]:
    """`ostree admin status`: one entry per installed version, in ostree's order (its index)."""
    found: list[dict] = []
    for line in text.splitlines():
        words = line[2:].split()
        if len(line) > 2 and line[0] in " *" and line[1] == " " and len(words) >= 2 and \
                len(words[1].split(".")[0]) == 64:
            found.append({"booted": line[0] == "*", "pinned": False})
        elif found and line.strip().lower().startswith("pinned: yes"):
            found[-1]["pinned"] = True
    return found


def remove_other_deployments(run=subprocess.run) -> list[str]:
    """Every version but the running one goes: each has its own /etc, with the accounts and passwords of then."""
    def ostree(*args: str):
        return run(["ostree", "admin", *args], capture_output=True, text=True, check=False, timeout=600)

    status = ostree("status")
    if status.returncode != 0:
        return [f"ostree admin status: {status.stderr.strip()}"]
    deployments = parse_deployments(status.stdout)
    if sum(d["booted"] for d in deployments) != 1:
        return [f"ostree admin status: no single running version in {len(deployments)}"]
    errors = []
    for index in range(len(deployments) - 1, -1, -1):   # from the end: the indexes before it stay the same
        if deployments[index]["booted"]:
            continue
        if deployments[index]["pinned"]:
            ostree("pin", "--unpin", str(index))
        done = ostree("undeploy", str(index))
        if done.returncode != 0:
            errors.append(f"ostree admin undeploy {index}: {done.stderr.strip()}")
    return errors


# ------------------------------------------------------------------- request ---

def write_request(root: Path = Path("/")) -> None:
    folder = flag_dir(root)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    _write_synced(pending_file(root), {"requested": int(time.time()), "attempts": 0})


def cancel_request(root: Path = Path("/")) -> None:
    shutil.rmtree(flag_dir(root), ignore_errors=True)


def _write_synced(path: Path, data: dict) -> None:
    new = path.with_name(path.name + ".new")
    with open(new, "w", encoding="utf-8") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(new, path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def perform(root: Path = Path("/"), say=print, deployments=remove_other_deployments) -> int:
    """The reset itself (`bugos-reset run`). 0: done, restart now. 1: not done, start as usual."""
    pending = pending_file(root)
    if not pending.is_file():
        say("reset: nothing was asked")
        return 1
    why = cannot_reset(root)
    try:
        attempts = int(json.loads(pending.read_text())["attempts"]) + 1
    except (OSError, ValueError, KeyError, TypeError):
        attempts = 1
    if why or attempts > MAX_ATTEMPTS:
        say(f"reset: not done: {why or f'stopped after {MAX_ATTEMPTS} tries'}")
        cancel_request(root)
        return 1
    _write_synced(pending, {"requested": int(time.time()), "attempts": attempts})

    errors = deployments()
    say("reset: putting the default settings back")
    errors += reset_etc(root / "etc", root / "usr" / "etc")
    say("reset: removing accounts, files, apps and settings")
    eraser = erase_var(root / "var")
    errors += [f"var/{x}" for x in eraser.errors]

    log = root / "var" / "log" / LOG_NAME
    lines = [time.strftime("%Y-%m-%d %H:%M:%S reset done"), f"removed: {eraser.removed} files and folders",
             *(f"not entered (another drive): var/{p}" for p in eraser.skipped),
             *(f"error: {e}" for e in errors)]
    for line in lines:
        say(f"reset: {line}")
    try:
        log.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as e:
        say(f"reset: could not write {log}: {e.strerror}")
    cancel_request(root)
    return 0
