"""Network mounts that startup waits for: the reason to keep NetworkManager-wait-online.service.

Used by Troubleshoot (bugos_troubleshoot, as you) and by /usr/libexec/bugos-troubleshoot-root waitonline-off (as
root), so both decide the same way. Only the standard library: the root helper imports this.

Not `systemctl list-dependencies remote-fs.target`: that lists every Wants= dependency whatever its state, and
systemd-container ships var-lib-machines.mount in remote-fs.target.wants (ConditionPathExists=/var/lib/machines.raw,
inactive on every BugOS install). It counts what really needs the network at startup:
  - /etc/fstab entries with a network file system type or _netdev (not noauto, unless x-systemd.automount);
  - network file systems that are mounted now (/proc/self/mounts);
  - mount units an administrator added to remote-fs.target in /etc/systemd/system.
"""

from __future__ import annotations

import os
from pathlib import Path

# systemd's own list (fstype_is_network() in src/basic/mountpoint-util.c); 'fuse.<type>' counts as <type>.
NETWORK_FS = frozenset({
    "afs", "ceph", "cifs", "smb3", "smbfs", "sshfs", "ncpfs", "ncp", "nfs", "nfs4", "gfs", "gfs2", "glusterfs",
    "pvfs2", "ocfs2", "lustre", "davfs",
})
FSTAB = Path("/etc/fstab")
MOUNTS = Path("/proc/self/mounts")
ETC_UNITS = Path("/etc/systemd/system")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _unescape(field: str) -> str:
    """fstab and /proc/self/mounts write a space as \\040 (and a tab, newline and backslash the same way)."""
    for code, char in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
        field = field.replace(code, char)
    return field


def is_network_fs(fstype: str) -> bool:
    return fstype.removeprefix("fuse.") in NETWORK_FS


def from_fstab(text: str) -> list[str]:
    """Mount points in fstab that remote-fs.target mounts at startup."""
    found = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[0].startswith("#"):
            continue
        fstype = fields[2]
        options = fields[3].split(",") if len(fields) > 3 else []
        if not is_network_fs(fstype) and "_netdev" not in options:
            continue
        if "noauto" in options and "x-systemd.automount" not in options:
            continue
        found.append(_unescape(fields[1]))
    return found


def from_mounts(text: str) -> list[str]:
    """Network file systems that are mounted now."""
    found = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 3 and is_network_fs(fields[2]):
            found.append(_unescape(fields[1]))
    return found


def from_units(etc: Path) -> list[str]:
    """Mount and automount units an administrator put in remote-fs.target (enabled in /etc/systemd/system)."""
    found = []
    for kind in ("wants", "requires"):
        folder = etc / f"remote-fs.target.{kind}"
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        found += [n for n in names if n.endswith((".mount", ".automount"))]
    return found


def network_mounts(fstab: Path | None = None, mounts: Path | None = None, etc: Path | None = None) -> list[str]:
    """What startup waits for the network for: mount points and unit names, sorted, without duplicates."""
    found = from_fstab(_read(fstab or FSTAB)) + from_mounts(_read(mounts or MOUNTS)) + from_units(etc or ETC_UNITS)
    return sorted(set(found))
