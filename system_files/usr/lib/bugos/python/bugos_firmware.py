"""BugOS: firmware of this computer and its devices, and updates for it, through fwupd.

Drivers come with BugOS itself (see bugos_devices), but firmware is the software inside a device: the BIOS/UEFI of
the computer, an SSD, a dock, a Logitech receiver. Makers publish firmware updates on the LVFS (fwupd.org), and
fwupd, which is part of every BugOS, installs them. This module asks fwupd through its own command, fwupdmgr:

  fwupdmgr refresh                 new firmware lists from the LVFS (no password; skipped when they are fresh)
  fwupdmgr get-devices --json      the devices whose firmware fwupd can update, with their version
  fwupdmgr get-updates --json      the newer firmware the LVFS has for them
  fwupdmgr update <device id>      install it; fwupd asks for the password itself (polkit)

Firmware for the computer itself (UEFI capsules) is installed while the computer restarts: fwupd prepares it, and
the next restart installs it. needs_restart says when.

Nothing here uses Qt. Calls that take a while (refresh, the lists) belong in the background; everything fails
softly: no fwupd, no internet or a daemon that does not answer gives a FirmwareState with an error word, never an
exception. Tests put a fake fwupdmgr first in PATH.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

from bugos_base import t


@dataclass
class FirmwareRelease:
    version: str
    name: str = ""
    summary: str = ""
    description: str = ""     # plain text (the LVFS writes a little HTML)
    vendor: str = ""
    size: int = 0             # bytes
    urgency: str = ""         # 'low', 'medium', 'high', 'critical' or ""
    created: int = 0          # seconds since 1970


@dataclass
class FirmwareDevice:
    device_id: str
    name: str
    vendor: str = ""
    version: str = ""
    plugin: str = ""
    summary: str = ""
    flags: list = field(default_factory=list)
    icons: list = field(default_factory=list)
    update: FirmwareRelease | None = None
    problems: list = field(default_factory=list)

    @property
    def needs_restart(self) -> bool:
        """The update is installed while the computer restarts (UEFI capsules, some docks)."""
        return bool({"needs-reboot", "needs-shutdown"} & set(self.flags)) or self.plugin == "uefi_capsule"

    @property
    def needs_power(self) -> bool:
        return "require-ac" in self.flags

    @property
    def is_computer(self) -> bool:
        return self.plugin == "uefi_capsule" or "computer" in self.icons


@dataclass
class FirmwareState:
    available: bool = False          # fwupdmgr is on this computer
    devices: list = field(default_factory=list)   # FirmwareDevice, the ones fwupd can update
    error: str = ""                  # "", 'missing' (no fwupd), 'daemon' (fwupd does not answer)
    checked: bool = False            # the list of updates was read (else: unknown whether there are updates)
    refreshed: bool | None = None    # new lists from the LVFS: True, False (no internet?), None (not tried)

    @property
    def updates(self) -> list:
        return [d for d in self.devices if d.update is not None]


def program() -> str:
    return shutil.which("fwupdmgr") or ""


def _run(args: list[str], timeout: int) -> tuple[int, str, str]:
    """Run fwupdmgr; (exit code, stdout, stderr). Code -1 when it could not run or took too long."""
    fw = program()
    if not fw:
        return -1, "", "fwupdmgr is missing"
    try:
        r = subprocess.run([fw, *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                           env=_env())
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    except (OSError, subprocess.SubprocessError) as e:
        return -1, "", str(e)
    return r.returncode, r.stdout or "", r.stderr or ""


def _env() -> dict:
    """fwupdmgr in plain English and without colours: BugOS reads what it says."""
    env = dict(os.environ)
    env.update({"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "NO_COLOR": "1"})
    env.pop("LANGUAGE", None)
    return env


def _json(text: str) -> dict:
    """The JSON object in fwupdmgr's output (a warning line before it does not break it)."""
    start = text.find("{")
    if start < 0:
        return {}
    try:
        data = json.loads(text[start:])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _failed(code: int, out: str) -> bool:
    """Did fwupdmgr give an error instead of an answer? With --json an error is JSON as well: {"Error": {"Message": ...}}.
    Exit code 2 is an answer: nothing to do (no devices, no updates)."""
    return code not in (0, 2) and (not _json(out) or "Error" in _json(out))


def _plain(html: str) -> str:
    """The LVFS release notes ('<p>Fixes</p><ul><li>a</li></ul>') as plain text."""
    text = re.sub(r"<li>\s*", "- ", html or "")
    text = re.sub(r"</(p|li|ul|ol)>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _release(r: dict) -> FirmwareRelease:
    try:
        size = int(r.get("Size") or 0)
    except (TypeError, ValueError):
        size = 0
    try:
        created = int(r.get("Created") or 0)
    except (TypeError, ValueError):
        created = 0
    return FirmwareRelease(str(r.get("Version") or ""), str(r.get("Name") or ""), str(r.get("Summary") or ""),
                           _plain(str(r.get("Description") or "")), str(r.get("Vendor") or ""), size,
                           str(r.get("Urgency") or ""), created)


def _device(d: dict) -> FirmwareDevice:
    return FirmwareDevice(str(d.get("DeviceId") or ""), str(d.get("Name") or ""), str(d.get("Vendor") or ""),
                          str(d.get("Version") or ""), str(d.get("Plugin") or ""), str(d.get("Summary") or ""),
                          [str(f) for f in d.get("Flags") or []], [str(i) for i in d.get("Icons") or []],
                          problems=[str(p) for p in d.get("Problems") or []])


def parse_devices(text: str) -> list[FirmwareDevice]:
    """'fwupdmgr get-devices --json': only the devices whose firmware fwupd can update (flag 'updatable'), with a
    name, an id and a version. The rest (the processor, the TPM, a disk fwupd only reads) has nothing to do."""
    out: list[FirmwareDevice] = []
    for d in _json(text).get("Devices") or []:
        if not isinstance(d, dict):
            continue
        dev = _device(d)
        if dev.device_id and dev.name and dev.version and \
                {"updatable", "updatable-hidden"} & set(dev.flags):
            out.append(dev)
    return out


def parse_updates(text: str) -> dict[str, FirmwareRelease]:
    """'fwupdmgr get-updates --json': {device id: the newest release that is an upgrade}."""
    out: dict[str, FirmwareRelease] = {}
    for d in _json(text).get("Devices") or []:
        if not isinstance(d, dict) or not d.get("DeviceId"):
            continue
        releases = [r for r in d.get("Releases") or [] if isinstance(r, dict) and r.get("Version")]
        upgrades = [r for r in releases if "is-upgrade" in (r.get("Flags") or [])] or \
            [r for r in releases if not {"is-downgrade"} & set(r.get("Flags") or [])]
        if upgrades:
            out[str(d["DeviceId"])] = _release(upgrades[0])   # fwupd lists the newest first
    return out


NOTHING = ("no updates available", "no updatable devices", "no updates", "nothing to do", "no releases",
           "is up to date", "no upgrades")


def refresh(timeout: int = 90) -> bool:
    """New firmware lists from the LVFS. True when there are fresh lists (just fetched, or still fresh), False
    when it did not work (no internet, the LVFS did not answer)."""
    code, out, err = _run(["refresh"], timeout)
    if code == 0:
        return True
    said = (out + err).lower()
    return code == 2 and ("up to date" in said or "nothing to do" in said or "metadata" in said)


def check(refresh_first: bool = True) -> FirmwareState:
    """What firmware there is and whether there are updates. Slow (seconds; minutes offline at worst, capped by
    the time limits): call it in the background."""
    state = FirmwareState(available=bool(program()))
    if not state.available:
        state.error = "missing"
        return state
    if refresh_first:
        state.refreshed = refresh()
    code, out, err = _run(["get-devices", "--json"], 60)
    if _failed(code, out):
        state.error = "daemon"
        return state
    state.devices = parse_devices(out)
    code, out, err = _run(["get-updates", "--json"], 60)
    if not _failed(code, out):
        updates = parse_updates(out)
        state.checked = True
    elif any(w in (out + err).lower() for w in NOTHING):
        updates = {}
        state.checked = True
    else:
        updates = {}
    for d in state.devices:
        d.update = updates.get(d.device_id)
    # A device fwupd hides from the device list but has an update for: show it with the update.
    known = {d.device_id for d in state.devices}
    if updates and set(updates) - known:
        for d in _json(out).get("Devices") or []:
            if isinstance(d, dict) and str(d.get("DeviceId") or "") in set(updates) - known:
                dev = _device(d)
                dev.update = updates[dev.device_id]
                state.devices.append(dev)
    # The computer itself first, then by name.
    state.devices.sort(key=lambda d: (not d.is_computer, d.name.lower()))
    return state


def update_command(device_id: str) -> list[str]:
    """The command that installs the newest firmware for one device. Not interactive: BugOS asks first, fwupd asks
    for the password (polkit), and it never restarts the computer by itself (--no-reboot-check): BugOS says when
    a restart is needed."""
    return [program() or "fwupdmgr", "update", device_id, "--assume-yes", "--no-reboot-check",
            "--no-unreported-check", "--no-metadata-check"]


def update_error(output: str) -> str:
    """What went wrong with an update, in plain words; "" when you cancelled it yourself (the password question)."""
    low = (output or "").lower()
    if any(w in low for w in ("not authorized", "request dismissed", "authentication", "permission denied",
                              "cancelled", "canceled")):
        return ""
    if "ac power" in low or "power source" in low or "require-ac" in low:
        return t("Sluit de computer eerst aan op de oplader, en probeer het dan opnieuw.",
                 "Connect the computer to the charger first, then try again.")
    if "battery" in low:
        return t("De batterij is te leeg. Laad de computer eerst op, en probeer het dan opnieuw.",
                 "The battery is too low. Charge the computer first, then try again.")
    if any(w in low for w in ("could not resolve", "failed to download", "network", "timed out", "no route")):
        return t("De firmware kon niet worden gedownload. Is er internet? Probeer het straks nog eens.",
                 "The firmware could not be downloaded. Is there internet? Try again later.")
    if any(w in low for w in NOTHING):
        return t("Er is geen nieuwere firmware meer voor dit apparaat.", "There is no newer firmware for this device.")
    return t("Het bijwerken van de firmware lukte niet. Probeer het later opnieuw.",
             "Updating the firmware did not work. Try again later.")
