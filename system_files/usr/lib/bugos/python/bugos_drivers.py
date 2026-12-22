"""BugOS: which graphics cards this computer has, and what that means for drivers.

On Windows you install a driver for your graphics card yourself. On BugOS the drivers are part of the system:
AMD and Intel are in every BugOS (Mesa), and Nvidia has its own BugOS ('BugOS for Nvidia', the image bugos-nvidia,
with the Nvidia driver). So 'drivers' in the Store (Winkel.pagina_drivers) means: what card is in here, which driver
runs, and, if that is not the best one, moving to the BugOS that has it (rpm-ostree rebase, active after a restart).

Everything reads /sys (and /usr/share/hwdata/pci.ids for the name), so it is quick and needs no rights. In tests,
BUGOS_SYS points at a fake /sys and BUGOS_PCI_IDS at a small pci.ids.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

NVIDIA, AMD, INTEL = "0x10de", "0x1002", "0x8086"
VENDORS = {NVIDIA: "nvidia", AMD: "amd", INTEL: "intel"}
VENDOR_NAMES = {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}
# Where BugOS gets its updates (build_files/system.sh). Only these are switched between.
REGISTRY = "ghcr.io/253ugursahin/"
IMAGES = {"main": "bugos", "nvidia": "bugos-nvidia"}
# The key that the drivers in BugOS for Nvidia are signed with (Universal Blue's; it is in every BugOS), and what asks this
# computer to trust it: root, a password, and you confirm it on a blue screen at the next start.
NVIDIA_KEY = "/etc/pki/akmods/certs/akmods-ublue.der"
KEY_COMMAND = ["pkexec", "/usr/libexec/bugos-nvidia-key"]


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


@dataclass
class GraphicsCard:
    vendor: str          # "nvidia", "amd", "intel" or "other"
    name: str            # e.g. "GeForce RTX 3070", or "NVIDIA graphics card" when pci.ids does not know it
    driver: str          # the kernel driver in use (nvidia, nouveau, amdgpu, radeon, i915, xe), "" when none
    slot: str            # the PCI address, e.g. 0000:01:00.0
    vendor_id: str = ""
    device_id: str = ""
    memory: int = 0      # dedicated video memory in bytes, when the driver says (amdgpu); 0 = unknown

    @property
    def full_name(self) -> str:
        brand = VENDOR_NAMES.get(self.vendor, "")
        return self.name if not brand or self.name.lower().startswith(brand.lower()) else f"{brand} {self.name}"


def pci_name(vendor_id: str, device_id: str, ids_file: Path | None = None) -> str:
    """The device name from pci.ids: the part in [brackets] when there is one ('GA104 [GeForce RTX 3070]' becomes
    'GeForce RTX 3070'), otherwise the whole name. "" when unknown."""
    ids_file = ids_file or Path(os.environ.get("BUGOS_PCI_IDS", "/usr/share/hwdata/pci.ids"))
    vendor, device = vendor_id.lower().removeprefix("0x"), device_id.lower().removeprefix("0x")
    try:
        with ids_file.open(encoding="utf-8", errors="replace") as f:
            in_vendor = False
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                if not line.startswith("\t"):
                    if in_vendor:
                        return ""
                    in_vendor = line[:4].lower() == vendor
                elif in_vendor and not line.startswith("\t\t") and line[1:5].lower() == device:
                    name = line[5:].strip()
                    inside = re.search(r"\[(.+)\]", name)
                    return inside.group(1).strip() if inside else name
    except OSError:
        return ""
    return ""


def graphics_cards(sys_root: Path | None = None) -> list[GraphicsCard]:
    """Every graphics card (PCI class 0x03), once, in the order of /sys/class/drm (card0 first)."""
    root = (sys_root or _sys()) / "class" / "drm"
    cards: list[GraphicsCard] = []
    seen: set[str] = set()
    try:
        entries = sorted((p for p in root.iterdir() if re.fullmatch(r"card\d+", p.name)),
                         key=lambda p: int(p.name[4:]))
    except OSError:
        entries = []
    for entry in entries:
        device = entry / "device"
        if not _read(device / "class").startswith("0x03"):
            continue
        try:
            slot = device.resolve().name
        except OSError:
            slot = entry.name
        if slot in seen:
            continue
        seen.add(slot)
        vendor_id, device_id = _read(device / "vendor").lower(), _read(device / "device").lower()
        vendor = VENDORS.get(vendor_id, "other")
        try:
            driver = os.path.basename(os.readlink(device / "driver"))
        except OSError:
            driver = ""
        name = pci_name(vendor_id, device_id) or {
            "nvidia": "NVIDIA graphics card", "amd": "AMD graphics card", "intel": "Intel graphics"}.get(
                vendor, "Graphics card")
        memory = 0
        try:
            memory = int(_read(device / "mem_info_vram_total") or 0)
        except ValueError:
            memory = 0
        cards.append(GraphicsCard(vendor, name, driver, slot, vendor_id, device_id, memory))
    return cards


def nvidia_supported(device_id: str) -> bool:
    """Does the driver in BugOS for Nvidia know this Nvidia card? That is Nvidia's open driver: from the GTX 16 and RTX
    20 (about 2018). Nvidia numbers its cards in order, and the first of those is 0x1e02. Unreadable: assume it does."""
    try:
        return int(device_id, 16) >= 0x1E00
    except ValueError:
        return True


def key_state() -> str:
    """What Secure Boot still wants before it lets the driver of BugOS for Nvidia in: 'add' (its key), 'confirm' (the key
    was asked for, and waits for you at the next start) or "" (nothing, or there is no Secure Boot)."""
    import bugos_anticheat
    return _key(_sys()) if bugos_anticheat.check_secure_boot(_sys()).state == bugos_anticheat.OK else ""


def running_driver_key(sys_root: Path | None = None) -> str:
    """The key of the Nvidia driver that runs now, on a computer where Secure Boot is off: 'add' or 'confirm' as in
    key_state(): with Secure Boot on, the driver would not start any more (the installer only adds the key when Secure Boot
    is on). 'there': it can go on. "": no Nvidia driver runs."""
    root = sys_root or _sys()
    return (_key(root) or "there") if any(c.driver == "nvidia" for c in graphics_cards(root)) else ""


def _key(sys_root: Path) -> str:
    """Does this computer trust the key of the Nvidia driver? As key_state(), whatever Secure Boot says. The key can be
    added with Secure Boot off too: neither mokutil nor the blue screen at the start (shim) looks at that."""
    from bugos_anticheat import SHIM_GUID

    def read(path: Path) -> bytes:
        try:
            return path.read_bytes()
        except OSError:
            return b""

    efivars = sys_root / "firmware" / "efi" / "efivars"
    # The keys this computer trusts: the added ones (in more than one part when there are many) and the maker's (db). Each
    # file starts with 4 bytes of attributes.
    trusted = b"".join(read(p)[4:] for name in ("MokListRT*", "db-*") for p in sorted(efivars.glob(name)))
    key = read(Path(NVIDIA_KEY))
    if key and key in trusted:
        return ""
    # A request waits for the next start. (Until then only root can read which key it is for.)
    return "confirm" if (efivars / f"MokNew-{SHIM_GUID}").exists() else "add"


def nvidia_version() -> str:
    """The version of the loaded Nvidia driver ('570.86.16'), or ""."""
    return _read(_sys() / "module" / "nvidia" / "version")


def image_variant() -> str:
    """Which BugOS this is: 'nvidia' (BugOS for Nvidia) or 'main'. From /usr/share/bugos/image-info.json."""
    try:
        info = json.loads(Path(os.environ.get("BUGOS_IMAGE_INFO", "/usr/share/bugos/image-info.json"))
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "main"
    return "nvidia" if info.get("variant") == "nvidia" else "main"


@dataclass
class Advice:
    """What the drivers page says about one card. state: 'ok' (the best driver runs), 'switch' (a better BugOS
    exists: move to target), 'old' (an older Nvidia card that the Nvidia driver does not support, on either BugOS),
    'key' (BugOS for Nvidia, but Secure Boot refuses its driver: key_state()), 'none' (no driver)."""
    card: GraphicsCard
    state: str
    target: str = ""     # with 'switch': 'nvidia' or 'main'


def advice(cards: list[GraphicsCard] | None = None, variant: str | None = None) -> list[Advice]:
    cards = graphics_cards() if cards is None else cards
    variant = image_variant() if variant is None else variant
    has_nvidia = any(c.vendor == "nvidia" for c in cards)
    out: list[Advice] = []
    for c in cards:
        if c.vendor == "nvidia":
            if c.driver == "nvidia":
                out.append(Advice(c, "ok"))
            elif variant != "nvidia" and nvidia_supported(c.device_id):
                out.append(Advice(c, "switch", "nvidia"))
            elif not nvidia_supported(c.device_id):
                out.append(Advice(c, "old" if c.driver == "nouveau" else "none"))
            else:   # BugOS for Nvidia, but its driver did not take the card
                out.append(Advice(c, "key" if key_state() else "none"))
        else:
            out.append(Advice(c, "ok" if c.driver else "none"))
    if variant == "nvidia" and cards and not has_nvidia:
        # BugOS for Nvidia on a computer without Nvidia: the normal BugOS is smaller and fits better.
        out[0] = Advice(out[0].card, "switch", "main") if out[0].state == "ok" else out[0]
    return out


def _ostree_status() -> dict:
    try:
        out = subprocess.run(["rpm-ostree", "status", "--json"], capture_output=True, text=True, timeout=30)
        return json.loads(out.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def booted_reference(status: dict | None = None) -> str:
    """The update source of the running BugOS (rpm-ostree status), e.g.
    'ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest'. "" when unknown."""
    for d in (_ostree_status() if status is None else status).get("deployments", []):
        if d.get("booted"):
            return d.get("container-image-reference") or ""
    return ""


def switch_reference(current: str, target: str) -> str:
    """The same update source for the other BugOS (same transport, registry and tag), or "" when the current one is
    not a BugOS from our registry (then BugOS does not touch it)."""
    if target not in IMAGES:
        return ""
    m = re.fullmatch(r"(?P<pre>.*?" + re.escape(REGISTRY) + r")(?P<image>bugos(?:-nvidia)?)(?P<tag>:[A-Za-z0-9._-]+)?",
                     current)
    if not m:
        return ""
    return f"{m.group('pre')}{IMAGES[target]}{m.group('tag') or ':latest'}"


def waiting_variant(status: dict | None = None) -> str:
    """The other BugOS ('nvidia' or 'main') when this computer was moved to it and it starts after a restart, or ""."""
    status = _ostree_status() if status is None else status
    now = booted_reference(status)
    following = next((d.get("container-image-reference") or "" for d in status.get("deployments", [])), "")
    return next((v for v in IMAGES if following != now and following == switch_reference(now, v)), "")


def switch_command(target: str, status: dict | None = None) -> list[str]:
    """The command that moves this computer to the other BugOS (active after a restart), or [] when it cannot.
    rpm-ostree asks for the password itself (polkit)."""
    ref = switch_reference(booted_reference(status), target)
    return ["rpm-ostree", "rebase", ref] if ref else []
