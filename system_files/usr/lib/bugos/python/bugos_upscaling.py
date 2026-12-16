"""'Upscaling' on Settings > Apps and gaming > Graphics card: FSR 4 upgrade (AMD RDNA 3/4) and DLSS upgrade (Nvidia).

No Qt: unit-tested in tools/test_upscaling.py.

Proton reads the switch from the game's environment (GE-Proton README, checked 2026-12-15):
- PROTON_FSR4_UPGRADE=1 downloads AMD's amdxcffx64.dll and upgrades games with FSR 3.1 to FSR 4; it covers RDNA 3 as
  well (PROTON_FSR4_RDNA3_UPGRADE is obsolete).
- PROTON_DLSS_UPGRADE=1 downloads newer nvngx_dlss DLLs and selects the latest preset.
Valve's stable Proton ignores both, which is harmless. The download is done by Proton, opt-in, the first time a game
starts with the switch on; BugOS itself fetches nothing and ships no AMD or Nvidia file.

Same mechanism as HDR in games: ~/.config/environment.d/80-bugos-upscaling.conf plus the systemd user manager, and a
Steam restart through bugos_steam_env for at once. Off removes the variable (the file goes when it is empty); the
restart then passes 0.

Which cards: amdgpu IP discovery (GC 11 = RDNA 3/3.5, GC 12 = RDNA 4), else the KFD topology's gfx_target_version,
else the PCI ids of Navi 48/44. DLSS: an Nvidia card bound to the 'nvidia' driver (DLSS itself checks for RTX).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import bugos_config as _c
import bugos_drivers as _drivers
import bugos_steam_env as _se

FILE_NAME = "80-bugos-upscaling.conf"
VARIABLES = {"fsr4": "PROTON_FSR4_UPGRADE", "dlss": "PROTON_DLSS_UPGRADE"}
KINDS = ("fsr4", "dlss")
# Navi 48 (RX 9070 XT, RX 9070, RX 9070 GRE) and Navi 44 (RX 9060 XT): for kernels without IP discovery in sysfs.
RDNA4_DEVICE_IDS = {"0x7550", "0x7551", "0x7590"}
MIN_GC = 11


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _int(text: str) -> int | None:
    try:
        return int(text, 0)
    except ValueError:
        return None


# ----------------------------------------------------------------------------------------------- gating ---

def gc_version(card_dir: Path) -> tuple[int, int, int] | None:
    """The GC (graphics core) IP version from amdgpu's IP discovery sysfs, e.g. (12, 0, 1)."""
    for hw in ("GC", "11"):   # the named directory, or GC_HWID 11
        base = card_dir / "ip_discovery" / "die" / "0" / hw / "0"
        major = _int(_read(base / "major"))
        if major is not None:
            return major, _int(_read(base / "minor")) or 0, _int(_read(base / "revision")) or 0
    return None


def _slot_location(slot: str) -> tuple[int, int] | None:
    """(domain, location_id) of a PCI slot as the KFD topology writes them: location_id = bus << 8 | dev << 3 | fn."""
    m = re.fullmatch(r"([0-9a-f]{4}):([0-9a-f]{2}):([0-9a-f]{2})\.([0-7])", slot.lower())
    if not m:
        return None
    domain, bus, dev, fn = (int(x, 16) for x in m.groups())
    return domain, (bus << 8) | (dev << 3) | fn


def kfd_target_version(slot: str) -> int | None:
    """gfx_target_version of the KFD node of this card (120001 = gfx1201), or None."""
    where = _slot_location(slot)
    if where is None:
        return None
    nodes = _sys() / "class" / "kfd" / "kfd" / "topology" / "nodes"
    try:
        entries = sorted(nodes.iterdir())
    except OSError:
        return None
    for node in entries:
        props: dict[str, int] = {}
        for line in _read(node / "properties").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip("-").isdigit():
                props[parts[0]] = int(parts[1])
        if props.get("location_id") == where[1] and props.get("domain", 0) == where[0]:
            return props.get("gfx_target_version") or None
    return None


def amd_generation(card_dir: Path, slot: str = "", device_id: str = "") -> int | None:
    """The GC major version of an AMD card: 12 = RDNA 4, 11 = RDNA 3/3.5, 10 = RDNA 1/2. None when unknown."""
    gc = gc_version(card_dir)
    if gc:
        return gc[0]
    target = kfd_target_version(slot) if slot else None
    if target:
        return target // 10000
    if device_id.lower() in RDNA4_DEVICE_IDS:
        return 12
    return None


def card_dirs() -> dict[str, Path]:
    """PCI slot -> the card's sysfs device directory (through /sys/class/drm, like bugos_drivers)."""
    found: dict[str, Path] = {}
    root = _sys() / "class" / "drm"
    try:
        entries = sorted((p for p in root.iterdir() if re.fullmatch(r"card\d+", p.name)), key=lambda p: int(p.name[4:]))
    except OSError:
        return found
    for entry in entries:
        device = entry / "device"
        try:
            slot = device.resolve().name
        except OSError:
            slot = entry.name
        found.setdefault(slot, device)
    return found


def offers() -> list[str]:
    """What this computer can use: 'fsr4' (an AMD card with GC 11 or newer) and/or 'dlss' (Nvidia with the nvidia
    driver). A hybrid laptop can get both; an RDNA 2, Intel or no card gets none."""
    if _c.VOORBEELD:
        return list(_c._VB.get("upscaling_offers", ["fsr4"]))
    dirs = card_dirs()
    kinds: list[str] = []
    for card in _drivers.graphics_cards():
        if card.vendor == "amd" and card.driver == "amdgpu" and "fsr4" not in kinds:
            gen = amd_generation(dirs.get(card.slot, Path("/nonexistent")), card.slot, card.device_id)
            if gen is not None and gen >= MIN_GC:
                kinds.append("fsr4")
        elif card.vendor == "nvidia" and card.driver == "nvidia" and "dlss" not in kinds:
            kinds.append("dlss")
    return [k for k in KINDS if k in kinds]


def offer() -> str | None:
    """The first of offers(), or None."""
    found = offers()
    return found[0] if found else None


def describe_cards() -> str:
    """For the journal: 'card0 1002:7550 GC 12.0.1' per card that counts."""
    dirs = card_dirs()
    parts = []
    for card in _drivers.graphics_cards():
        if card.vendor not in ("amd", "nvidia"):
            continue
        ident = f"{card.vendor_id.removeprefix('0x')}:{card.device_id.removeprefix('0x')}"
        gc = gc_version(dirs.get(card.slot, Path("/nonexistent"))) if card.vendor == "amd" else None
        drm = next((p.parent.name for s, p in dirs.items() if s == card.slot), card.slot)
        parts.append(f"{drm} {ident}" + (" GC {}.{}.{}".format(*gc) if gc else f" {card.driver or 'no driver'}"))
    return ", ".join(parts) or "no AMD or Nvidia card"


# ------------------------------------------------------------------------------------------------- file ---

def env_file() -> Path:
    return _se.env_dir() / FILE_NAME


HEADER = "# Made by BugOS Settings (Apps and gaming > Graphics card > Upscaling). Turn it off there, not here.\n"


def is_on(kind: str, path: Path | None = None) -> bool:
    return _se.read_env_file(path or env_file()).get(VARIABLES[kind]) == "1"


def status(kind: str) -> bool:
    return bool(_c._VB.get(f"upscaling_{kind}", False)) if _c.VOORBEELD else is_on(kind)


RUN = _se._run   # tests put a fake here (systemctl, logger)


def log(line: str) -> None:
    """One line for the journal (journalctl -t bugos-settings)."""
    RUN("logger", "-t", "bugos-settings", "-p", "user.info", line)


def set_on(kind: str, on: bool, path: Path | None = None) -> bool:
    """Set or clear the variable in our environment.d file (removed when nothing is left), and tell the systemd user
    manager. True when the file is now as asked."""
    variable = VARIABLES[kind]
    if _c.VOORBEELD:
        _c._VB[f"upscaling_{kind}"] = on
        return True
    path = path or env_file()
    values = {k: v for k, v in _se.read_env_file(path).items() if k in VARIABLES.values()}
    if on:
        values[variable] = "1"
    else:
        values.pop(variable, None)
    if not _se.write_env_file(path, HEADER, values):
        log(f"upscaling: could not write {path}")
        return False
    if on:
        _se.session_env({variable: "1"}, run=RUN)
    else:
        _se.session_env({}, [variable], run=RUN)
    log(f"upscaling: {kind} {'on' if on else 'off'} ({describe_cards()}, file {path})")
    return is_on(kind, path) == on


def restart_steam(kind: str, on: bool) -> str:
    """Restart Steam with the setting ('0' when off): 'started', 'still_running' or 'failed'."""
    return _se.restart_steam({VARIABLES[kind]: "1" if on else "0"})
