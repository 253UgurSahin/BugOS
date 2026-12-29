"""BugOS: the VPN connections of NetworkManager (Settings > Wi-Fi and internet > VPN).

A VPN comes from the file that the provider or your work gives you: WireGuard (.conf) or OpenVPN (.ovpn). NetworkManager reads
it (nmcli connection import) and keeps the profile; the quick menu shows the same list.
A password never goes on a command line (ps shows those): it goes through the input of 'nmcli connection edit'."""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import bugos_config as bi
import bugos_quick_tiles as qt
from bugos_base import t

OPENVPN_PLUGINS = (Path("/usr/lib/NetworkManager/VPN/nm-openvpn-service.name"),
                   Path("/etc/NetworkManager/VPN/nm-openvpn-service.name"))
MAX_FILE = 1024 * 1024   # a real file is a few kB
WAIT = 60                # seconds that connecting may take


@dataclass
class Vpn:
    uuid: str
    name: str
    active: bool
    kind: str                # 'wireguard' or 'vpn'
    automatic: bool = False   # connects by itself (NetworkManager only does that for WireGuard)


bi._VB.setdefault("vpns", [Vpn("example-1", "Office", True, "vpn"), Vpn("example-2", t("Thuis (WireGuard)", "Home (WireGuard)"), False, "wireguard")])


def parse(nmcli_out: str) -> list[Vpn]:
    """`nmcli -t -f NAME,UUID,TYPE,ACTIVE,AUTOCONNECT connection show`"""
    out = []
    for line in (nmcli_out or "").splitlines():
        f = qt.nmcli_fields(line)
        if len(f) >= 5 and f[1] and f[2] in ("vpn", "wireguard"):
            out.append(Vpn(f[1], f[0], f[3] == "yes", f[2], f[4] == "yes"))
    return sorted(out, key=lambda v: (v.name.casefold(), v.uuid))


def connections() -> list[Vpn] | None:
    """The VPNs that are saved. None: NetworkManager does not answer."""
    if bi.VOORBEELD:
        return list(bi._VB["vpns"])
    code, out, _err = bi.draai_nm("nmcli", "-t", "-f", "NAME,UUID,TYPE,ACTIVE,AUTOCONNECT", "connection", "show")
    return parse(out) if code == 0 else None


def file_kind(path: str | Path) -> str:
    """'wireguard', 'openvpn', or '' when this is not a file with a VPN."""
    try:
        with open(path, "rb") as f:
            text = f.read(MAX_FILE + 1)
    except OSError:
        return ""
    if len(text) > MAX_FILE or b"\0" in text:
        return ""
    text = text.decode("utf-8", "replace")
    if re.search(r"(?mi)^\s*\[Interface\]", text) and re.search(r"(?mi)^\s*PrivateKey\s*=", text):
        return "wireguard"
    return "openvpn" if re.search(r"(?m)^\s*(remote\s+\S|<connection>|client\s*$)", text) else ""


def needs_login(path: str | Path) -> bool:
    """Does this OpenVPN file want a user name and password (auth-user-pass, without a file that has them)?"""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return bool(re.search(r"(?m)^\s*auth-user-pass\s*(#.*)?$", text))


def openvpn_there() -> bool:
    return bi.VOORBEELD or any(p.exists() for p in OPENVPN_PLUGINS)


def device_name(stem: str, taken: set[str]) -> str:
    """The name of a WireGuard file is the name of its network device: at most 15 letters, digits, '-' and '_'."""
    plain = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-")[:15] or "wg"
    name, n = plain, 1
    while name in taken:
        n += 1
        name = f"{plain[:15 - len(str(n)) - 1]}-{n}"
    return name


def add(path: str | Path) -> tuple[str, str]:
    """Save the VPN in this file: (uuid, what went wrong). Wrong: 'file', 'openvpn' (no plugin for it) or 'save'."""
    path = Path(path)
    kind = file_kind(path)
    if not kind:
        return "", "file"
    if kind == "openvpn" and not openvpn_there():
        return "", "openvpn"
    if bi.VOORBEELD:
        uuid = f"example-{len(bi._VB['vpns']) + 1}"
        bi._VB["vpns"] = [*bi._VB["vpns"], Vpn(uuid, path.stem, False, "wireguard" if kind == "wireguard" else "vpn")]
        return uuid, ""
    if kind == "openvpn":   # (from its own place: it can name certificates next to it)
        code, out, err = bi.draai_nm("nmcli", "connection", "import", "type", "openvpn", "file", str(path), timeout=30)
    else:
        devices = Path("/sys/class/net")
        name = device_name(path.stem, {d.name for d in devices.iterdir()} if devices.is_dir() else set())
        with tempfile.TemporaryDirectory(prefix="bugos-vpn-") as folder:   # (only this account can read it: it has a key)
            copy = Path(folder) / f"{name}.conf"
            shutil.copyfile(path, copy)
            code, out, err = bi.draai_nm("nmcli", "connection", "import", "type", "wireguard", "file", str(copy), timeout=30)
    found = re.search(r"\(([0-9a-fA-F-]{36})\)", out) if code == 0 else None
    if found is None:
        bi.network_journal(f"VPN: import of a {kind} file failed ({code}): {err.strip()[:300]}")
        return "", "save"
    uuid = found.group(1)
    # Its own name, and not on by itself until you ask for that (WireGuard comes with autoconnect on, and is on at once).
    bi.draai_nm("nmcli", "connection", "modify", "uuid", uuid, "connection.id", path.stem, "connection.autoconnect", "no")
    return uuid, ""


def option(value: str) -> str:
    r"""A value for nmcli's lists of options (vpn.data, vpn.secrets): ',' and '\' get a '\' in front, and so do the spaces at the ends."""
    value = value.replace("\\", "\\\\").replace(",", "\\,")
    if value.startswith(" "):
        value = "\\" + value
    if value.endswith(" ") and len(value) > 1:
        value = value[:-1] + "\\ "
    return value


def login(uuid: str, user: str, password: str) -> bool:
    """Save the user name and password of an OpenVPN connection. The password is saved with the profile (only root reads it)."""
    if bi.VOORBEELD:
        return True
    if not uuid or uuid.startswith("-") or any(c in user + password for c in "\r\n\0"):
        return False
    code, _out, err = bi.draai_nm("nmcli", "connection", "modify", "uuid", uuid, "+vpn.data", f"username={option(user)}",
                                  "+vpn.data", "password-flags=0")
    if code == 0:
        bi.draai_nm("nmcli", "connection", "edit", "uuid", uuid, timeout=30,
                    invoer=f"set vpn.secrets password={option(password)}\nsave persistent\nquit\n")
        code, saved, err = bi.draai_nm("nmcli", "-s", "-g", "vpn.secrets", "connection", "show", "uuid", uuid)
        if code == 0 and "password" in saved:
            return True
    bi.network_journal(f"VPN: saving the sign-in failed ({code}): {err.strip()[:300]}")
    return False


def connect(vpn: Vpn, on: bool) -> str:
    """Connect or disconnect. '' = done, 'login' = the user name or password is missing or wrong, 'failed'."""
    if bi.VOORBEELD:
        bi._VB["vpns"] = [replace(v, active=on) if v.uuid == vpn.uuid else v for v in bi._VB["vpns"]]
        return ""
    code, out, err = bi.draai_nm("nmcli", "--wait", str(WAIT - 5), "connection", "up" if on else "down", "uuid", vpn.uuid,
                                 timeout=WAIT)
    if code == 0:
        return ""
    said = (err + out).strip()
    bi.network_journal(f"VPN: {'connecting' if on else 'disconnecting'} failed ({code}): {said[:300]}")
    return "login" if on and vpn.kind == "vpn" and re.search(r"(?i)secret|password|login|auth", said) else "failed"


def set_automatic(uuid: str, on: bool) -> bool:
    if bi.VOORBEELD:
        bi._VB["vpns"] = [replace(v, automatic=on) if v.uuid == uuid else v for v in bi._VB["vpns"]]
        return True
    return bi.draai_nm("nmcli", "connection", "modify", "uuid", uuid, "connection.autoconnect", "yes" if on else "no")[0] == 0


def remove(uuid: str) -> bool:
    if bi.VOORBEELD:
        bi._VB["vpns"] = [v for v in bi._VB["vpns"] if v.uuid != uuid]
        return True
    return bi.draai_nm("nmcli", "connection", "delete", "uuid", uuid)[0] == 0
