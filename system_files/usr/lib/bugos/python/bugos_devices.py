"""BugOS: every device in this computer and its driver, grouped like Device Manager on Windows.

On Windows you look in Device Manager to see whether every part has a driver, and you install or update drivers
yourself. On BugOS the drivers are part of the system (the Linux kernel, Mesa, and in 'BugOS for Nvidia' the Nvidia
driver) and they are updated with BugOS itself. So this module answers two questions for the Store's Drivers page:
which devices are there, and does each one have a working driver.

Everything comes from /sys, as the kernel describes it: the devices on the PCI and USB buses, the screens on the
graphics cards, keyboards, mice and touchpads, and disks. Names come from the hardware database of hwdata
(/usr/share/hwdata/pci.ids, usb.ids and pnp.ids), read once. Nothing here needs root, starts a program or changes
anything, so devices() is quick enough to call while the page is built.

Each device gets a status:
  ok          a driver is bound to it (it works, as far as the kernel knows)
  no_driver   the device is there but no driver took it: Windows shows a yellow exclamation mark here
  disabled    turned off: Wi-Fi or Bluetooth in airplane mode, a blocked USB device, a screen switched off
  not_needed  no driver bound, and that is normal for this kind of part (a host bridge, a printer that is used
              through the print service, a fingerprint reader that an app talks to directly)

Firmware (BIOS/UEFI, SSDs, docks) is in bugos_firmware (fwupd); the BugOS version and its update state are here
(system_version, os_update_state), because that is where driver updates come from.

Tests: BUGOS_SYS points at a fake /sys, BUGOS_PCI_IDS, BUGOS_USB_IDS, BUGOS_PNP_IDS and BUGOS_FINGERPRINT_LIST at small
id files, BUGOS_IMAGE_INFO at image-info.json.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from bugos_base import t

# The groups, in the order of the page (like Device Manager, with the parts people look for first).
GROUPS = ("graphics", "display", "network", "wifi", "bluetooth", "sound", "storage", "usb_controller", "usb",
          "printer", "input", "other", "system")

# Statuses where something may be wrong: the summary at the top of the page counts these.
PROBLEMS = ("no_driver",)


def _sys() -> Path:
    return Path(os.environ.get("BUGOS_SYS", "/sys"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except (OSError, ValueError):
        return ""


def _link_name(path: Path) -> str:
    """The last part of where a symlink points ('driver' -> 'nvme'), or "" when it is not there."""
    try:
        return os.path.basename(os.readlink(path))
    except OSError:
        return ""


def _real(path: Path) -> str:
    try:
        return os.path.realpath(path)
    except OSError:
        return str(path)


# ================================================================================================ hwdata names ===

def _ids_path(env: str, name: str) -> Path:
    """The id file: the override for tests, else hwdata (Fedora), else /usr/share/misc (Debian, for development)."""
    if os.environ.get(env):
        return Path(os.environ[env])
    for folder in ("/usr/share/hwdata", "/usr/share/misc"):
        p = Path(folder) / name
        if p.exists():
            return p
    return Path("/usr/share/hwdata") / name


@lru_cache(maxsize=8)
def _parse_ids(path: str) -> dict[str, tuple[str, dict[str, str]]]:
    """pci.ids or usb.ids as {vendor: (vendor name, {device: device name})}, ids in lower case without 0x.
    Subsystem lines (two tabs) and the class lists at the end (lines that do not start with a vendor id) are
    skipped. Read once per file: pci.ids has some 40,000 lines."""
    out: dict[str, tuple[str, dict[str, str]]] = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    devices: dict[str, str] | None = None
    vendor_line = re.compile(r"^([0-9a-fA-F]{4})\s+(.+)$")
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        if not line.startswith("\t"):
            m = vendor_line.match(line)
            if m:
                devices = {}
                out[m.group(1).lower()] = (m.group(2).strip(), devices)
            else:
                devices = None   # a class list ('C 03 ...', 'HID 01 ...'): not a vendor
            continue
        if devices is None or line.startswith("\t\t"):
            continue
        m = vendor_line.match(line[1:])
        if m:
            devices[m.group(1).lower()] = m.group(2).strip()
    return out


@lru_cache(maxsize=4)
def _parse_pnp(path: str) -> dict[str, str]:
    """pnp.ids: the three letters in a screen's EDID ('SAM') -> the maker ('Samsung Electric Company')."""
    out: dict[str, str] = {}
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            code, _, name = line.partition("\t")
            if len(code) == 3 and name.strip():
                out[code.upper()] = name.strip()
    except OSError:
        pass
    return out


def _bare(id_: str) -> str:
    return id_.lower().removeprefix("0x").zfill(4) if id_ else ""


def pci_ids(vendor_id: str, device_id: str) -> tuple[str, str]:
    """(vendor name, device name) from pci.ids; "" where unknown."""
    vendor, devices = _parse_ids(str(_ids_path("BUGOS_PCI_IDS", "pci.ids"))).get(_bare(vendor_id), ("", {}))
    return vendor, devices.get(_bare(device_id), "")


def usb_ids(vendor_id: str, product_id: str) -> tuple[str, str]:
    """(vendor name, product name) from usb.ids; "" where unknown."""
    vendor, devices = _parse_ids(str(_ids_path("BUGOS_USB_IDS", "usb.ids"))).get(_bare(vendor_id), ("", {}))
    return vendor, devices.get(_bare(product_id), "")


_SUFFIX = re.compile(r"(?:(?:[,.]\s*|\s+)(?:Inc|Incorporated|Corp|Corporation|Co|Company|Ltd|Limited|LLC|GmbH|AG|SA|S\.A|"
                     r"B\.V|BV|PLC|Technology|Technologies|Semiconductor|Semiconductors|Electronics|Electric|"
                     r"International|Industries|Industrial|Group|Holdings|Computer|Systems)\.?)+\s*$", re.I)


def short_vendor(name: str) -> str:
    """A maker's everyday name: 'Advanced Micro Devices, Inc. [AMD/ATI]' -> 'AMD', 'Intel Corporation' ->
    'Intel', 'Realtek Semiconductor Co., Ltd.' -> 'Realtek', 'Logitech, Inc.' -> 'Logitech'."""
    name = (name or "").strip()
    inside = re.search(r"\[([^\]]+)\]\s*$", name)
    if inside:
        name = inside.group(1).split("/")[0].strip()
    shorter = _SUFFIX.sub("", name).strip(" ,.")
    return shorter or name


def _with_vendor(vendor: str, name: str) -> str:
    """'NVIDIA' + 'GeForce RTX 3070' -> 'NVIDIA GeForce RTX 3070'; no double maker ('Logitech' + 'Logitech G502')."""
    if not vendor:
        return name
    if not name:
        return vendor
    first = name.split()[0].lower()
    if name.lower().startswith(vendor.lower()) or first in [w.lower() for w in vendor.split() if len(w) > 3]:
        return name   # 'Shenzhen Goodix' + 'Goodix USB2.0 MISC' -> 'Goodix USB2.0 MISC'
    return f"{vendor} {name}"


# ===================================================================================================== devices ===

@dataclass
class Device:
    group: str                 # one of GROUPS
    name: str                  # a friendly name: 'Intel Wi-Fi 6 AX201', 'Logitech USB Receiver'
    status: str                # 'ok', 'no_driver', 'disabled' or 'not_needed' (see the module text)
    driver: str = ""           # the kernel driver in use ('iwlwifi'; several for a USB device: 'snd-usb-audio, usbhid')
    module: str = ""           # the kernel module of that driver; "" when it is built into the kernel
    module_version: str = ""   # /sys/module/<m>/version, when the module has one (nvidia: '570.86.16')
    firmware: str = ""         # what the kernel tells about the device's own firmware (NVMe, disks, USB release)
    vendor: str = ""           # the maker's short name
    vendor_id: str = ""        # '0x10de'
    device_id: str = ""        # '0x2484'
    bus: str = ""              # 'pci', 'usb', 'display', 'input', 'disk', 'bluetooth'
    address: str = ""          # PCI slot ('0000:01:00.0'), USB port ('1-2'), connector ('HDMI-A-1')
    kind: str = ""             # what it is, for USB and input devices: 'keyboard', 'mouse', 'webcam' ... (KINDS)
    path: str = ""             # where it is in /sys
    reason: str = ""           # with 'disabled': 'airplane', 'switch', 'blocked' or 'screen_off'
    class_code: str = ""       # PCI class ('0x030000') or USB interface classes ('03,0e')
    extra: list = field(default_factory=list)   # more facts for the details: [(label, value)]

    @property
    def ids(self) -> str:
        """'10de:2484': what you search for on the web to see whether Linux supports a device."""
        if not self.vendor_id:
            return ""
        return f"{_bare(self.vendor_id)}:{_bare(self.device_id)}"


def kind_name(kind: str) -> str:
    return {
        "keyboard": t("Toetsenbord", "Keyboard"), "mouse": t("Muis", "Mouse"),
        "keyboard_mouse": t("Toetsenbord en muis", "Keyboard and mouse"),
        "touchpad": t("Touchpad", "Touchpad"), "touchscreen": t("Aanraakscherm", "Touchscreen"),
        "pen": t("Pen", "Pen"), "game_controller": t("Gamecontroller", "Game controller"),
        "headset": t("Headset of geluid", "Headset or sound"), "webcam": t("Webcam", "Webcam"),
        "usb_drive": t("USB-stick of schijf", "USB stick or drive"), "printer": t("Printer", "Printer"),
        "bluetooth": t("Bluetooth-adapter", "Bluetooth adapter"), "network": t("Netwerkadapter", "Network adapter"),
        "wifi": t("Wifi-adapter", "Wi-Fi adapter"), "hub": t("USB-hub", "USB hub"),
        "phone": t("Telefoon of tablet", "Phone or tablet"), "card_reader": t("Kaartlezer", "Card reader"),
        "fingerprint": t("Vingerafdruklezer", "Fingerprint reader"), "screen": t("Beeldscherm", "Screen"),
        "builtin_screen": t("Ingebouwd scherm", "Built-in screen"), "disk": t("Schijf", "Drive"),
    }.get(kind, t("Apparaat", "Device"))


def group_name(group: str) -> str:
    return {
        "graphics": t("Videokaart", "Graphics card"), "display": t("Beeldschermen", "Screens"),
        "network": t("Netwerk (kabel)", "Network (Ethernet)"), "wifi": t("Wifi", "Wi-Fi"),
        "bluetooth": t("Bluetooth", "Bluetooth"), "sound": t("Geluid", "Sound"),
        "storage": t("Opslag", "Storage"), "usb_controller": t("USB-aansluitingen", "USB controllers"),
        "usb": t("USB-apparaten", "USB devices"), "printer": t("Printers", "Printers"),
        "input": t("Toetsenbord, muis en touchpad", "Keyboard, mouse and touchpad"),
        "other": t("Overige apparaten", "Other devices"), "system": t("Systeemonderdelen", "System devices"),
    }.get(group, group)


def _driver_info(device_dir: Path) -> tuple[str, str, str]:
    """(driver, module, module version) of the driver bound to this device; ("", "", "") without one."""
    driver = _link_name(device_dir / "driver")
    if not driver:
        return "", "", ""
    module = _link_name(device_dir / "driver" / "module")
    version = _read(_sys() / "module" / module / "version") if module else ""
    return driver, module, version


# --------------------------------------------------------------------------------------------------------- PCI ---

def _pci_group(cls: int) -> str:
    base, sub = cls >> 16, (cls >> 8) & 0xFF
    if base == 0x03:
        return "graphics"
    if base == 0x02:
        return "wifi" if sub == 0x80 else "network"
    if base == 0x0D:
        return "bluetooth" if sub == 0x11 else "wifi"
    if base == 0x04:
        return "sound" if sub in (0x01, 0x03) else "other"
    if base == 0x01 or (base == 0x08 and sub == 0x05):   # disk controllers, and SD card readers
        return "storage"
    if base == 0x0C and sub == 0x03:
        return "usb_controller"
    if base == 0x09:
        return "input"
    if base in (0x05, 0x06, 0x07, 0x08, 0x0B, 0x0C, 0x10, 0x11, 0x13):
        return "system"
    return "other"


def _pci_fallback(cls: int) -> str:
    """A name when pci.ids does not know the device, from what kind of part it is."""
    base, sub = cls >> 16, (cls >> 8) & 0xFF
    return {
        0x03: t("videokaart", "graphics card"), 0x01: t("opslagcontroller", "storage controller"),
        0x09: t("invoerapparaat", "input device"), 0x06: t("brug", "bridge"),
    }.get(base) or {
        (0x02, 0x00): t("netwerkkaart", "network card"), (0x02, 0x80): t("wifi-kaart", "Wi-Fi card"),
        (0x04, 0x03): t("geluidskaart", "sound card"), (0x04, 0x01): t("geluidskaart", "sound card"),
        (0x0C, 0x03): t("USB-controller", "USB controller"), (0x0D, 0x11): t("Bluetooth-adapter", "Bluetooth adapter"),
        (0x08, 0x05): t("kaartlezer", "card reader"),
    }.get((base, sub)) or t("onderdeel", "component")


def _pci_devices() -> list[Device]:
    root = _sys() / "bus" / "pci" / "devices"
    try:
        entries = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    out: list[Device] = []
    for entry in entries:
        try:
            cls = int(_read(entry / "class") or "0", 16)
        except ValueError:
            cls = 0
        vendor_id, device_id = _read(entry / "vendor").lower(), _read(entry / "device").lower()
        driver, module, version = _driver_info(entry)
        if driver == "virtio-pci":
            # A virtual machine: the PCI part only carries the device; the driver that does the work (virtio_net,
            # virtio_blk, virtio_gpu) sits on the virtio device under it.
            for child in sorted(entry.glob("virtio*")):
                d, m, v = _driver_info(child)
                if d:
                    driver, module, version = d, m, v
                    break
        vendor_full, dev_name = pci_ids(vendor_id, device_id)
        group = _pci_group(cls)
        if group == "graphics":
            inside = re.search(r"\[(.+)\]", dev_name)   # 'GA104 [GeForce RTX 3070]' -> 'GeForce RTX 3070'
            dev_name = inside.group(1).strip() if inside else dev_name
        vendor = short_vendor(vendor_full)
        if dev_name:
            name = _with_vendor(vendor, dev_name)
        else:
            what = _pci_fallback(cls)
            name = f"{vendor} {what}" if vendor else what[:1].upper() + what[1:]
        dev = Device(group, name, "ok" if driver else ("not_needed" if group == "system" else "no_driver"),
                     driver, module, version, vendor=vendor, vendor_id=vendor_id, device_id=device_id, bus="pci",
                     address=entry.name, path=_real(entry), class_code=f"0x{cls:06x}")
        revision = _read(entry / "revision")
        if revision:
            dev.extra.append((t("Revisie", "Revision"), revision))
        _nvme_details(entry, dev)
        out.append(dev)
    return out


def _nvme_details(entry: Path, dev: Device) -> None:
    """An NVMe SSD is its own controller: its model ('Samsung SSD 980 PRO 1TB') is a better name than the
    controller's, and the kernel tells its firmware version."""
    for ctrl in sorted((entry / "nvme").glob("nvme*")) if (entry / "nvme").is_dir() else []:
        model = _read(ctrl / "model")
        if model:
            dev.name, dev.kind = model, "disk"
        firmware = _read(ctrl / "firmware_rev")
        if firmware:
            dev.firmware = firmware
        return


# --------------------------------------------------------------------------------------------------------- USB ---

USB_DEVICE = re.compile(r"^\d+-[\d.]+$")


def _bcd(value: str) -> str:
    """bcdDevice '0112' -> '1.12' (the device's own version, often its firmware)."""
    value = value.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{4}", value):
        return value
    return f"{int(value[:2], 16)}.{value[2:]}"


# Makers whose USB devices in a laptop are fingerprint readers (vendor-specific, used by fprintd without a driver):
# Goodix, Validity, EgisTec, FocalTech, FPC, Synaptics, Elan.
FINGERPRINT_MAKERS = {"27c6", "138a", "1c7a", "2808", "10a5", "06cb", "04f3"}
# The list that comes with libfprint, which fprintd uses: the readers it works with, and after them the ones it does not
# support (yet).
FINGERPRINT_LIST = "/usr/lib/udev/hwdb.d/60-autosuspend-libfprint-2.hwdb"
# USB classes that a program talks to, never a kernel driver: a smart card reader (pcscd) and the 'Billboard' of a USB-C
# adapter, which only tells what the adapter can do.
DRIVERLESS_CLASSES = {0x0B, 0x11}


@lru_cache(maxsize=4)
def _fingerprint_readers(path: str) -> frozenset[str] | None:
    """The fingerprint readers that fprintd works with ('04f3:0c7e'); None when there is no list."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    supported = text.partition("# Known unsupported")[0]
    return frozenset(f"{v}:{p}".lower() for v, p in re.findall(r"^usb:v(\w{4})p(\w{4})", supported, re.M))


def _usb_kind(interfaces: list[tuple[int, int, int, str]], device_class: int, name: str, vendor_id: str = "") -> str:
    """What a USB device is, from the classes of its interfaces (class, subclass, protocol, driver)."""
    classes = {c for c, _s, _p, _d in interfaces}
    drivers = {d for _c, _s, _p, d in interfaces}
    low = name.lower()
    if device_class == 0x09 or 0x09 in classes:
        return "hub"
    if "fingerprint" in low or (vendor_id in FINGERPRINT_MAKERS and classes <= {0xFF}):
        return "fingerprint"
    if 0x0E in classes or "uvcvideo" in drivers:
        return "webcam"
    if 0x07 in classes:
        return "printer"
    if 0xE0 in classes or "btusb" in drivers:
        return "bluetooth"
    if "xpad" in drivers or any(c == 0xFF and s in (0x5D, 0x47) for c, s, _p, _d in interfaces) \
            or re.search(r"controller|gamepad|joystick|dualsense|dualshock|xbox|joy-con", low):
        return "game_controller"
    if 0x01 in classes:
        return "headset"
    if 0x08 in classes:
        return "card_reader" if "card reader" in low else "usb_drive"
    if 0x06 in classes:
        return "phone"
    if 0x0B in classes:
        return "card_reader"
    if 0x02 in classes or 0x0A in classes:
        return "network"
    boot = {p for c, s, p, _d in interfaces if c == 0x03 and s == 0x01}
    if 1 in boot and 2 in boot:
        return "keyboard_mouse"
    if 1 in boot or "keyboard" in low:
        return "keyboard"
    if 2 in boot or "mouse" in low:
        return "mouse"
    if "receiver" in low:
        return "keyboard_mouse"
    return "other"


def _usb_devices() -> list[Device]:
    root = _sys() / "bus" / "usb" / "devices"
    try:
        entries = sorted((p for p in root.iterdir() if USB_DEVICE.match(p.name)),
                         key=lambda p: [int(x) for x in re.split(r"[-.]", p.name)])
    except OSError:
        return []
    readers = _fingerprint_readers(os.environ.get("BUGOS_FINGERPRINT_LIST", FINGERPRINT_LIST))
    out: list[Device] = []
    for entry in entries:
        vendor_id, product_id = _read(entry / "idVendor").lower(), _read(entry / "idProduct").lower()
        try:
            device_class = int(_read(entry / "bDeviceClass") or "0", 16)
        except ValueError:
            device_class = 0
        interfaces: list[tuple[int, int, int, str]] = []
        modules: list[tuple[str, str]] = []
        for iface in sorted(entry.glob(f"{entry.name}:*")):
            try:
                c, s, p = (int(_read(iface / f) or "0", 16) for f in
                           ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol"))
            except ValueError:
                c = s = p = 0
            driver, module, _version = _driver_info(iface)
            interfaces.append((c, s, p, driver))
            if driver and driver not in [d for d, _m in modules]:
                modules.append((driver, module))
        vendor_full, ids_name = usb_ids(vendor_id, product_id)
        vendor = short_vendor(vendor_full) or short_vendor(_read(entry / "manufacturer"))
        product = _read(entry / "product")
        known_reader = f"{vendor_id}:{product_id}" in (readers or ())
        kind = "fingerprint" if known_reader else _usb_kind(interfaces, device_class, f"{product} {ids_name}", vendor_id)
        if product or ids_name:
            name = _with_vendor(vendor, product or ids_name)
        elif kind != "other":
            name = _with_vendor(vendor, kind_name(kind))
        else:
            name = _with_vendor(vendor, t("USB-apparaat", "USB device")) if vendor else \
                t("Onbekend USB-apparaat", "Unknown USB device")
        if kind == "fingerprint" and "fingerprint" not in name.lower():
            name = f"{kind_name(kind)} ({name})"   # 'Goodix USB2.0 MISC' says nothing
        drivers = [d for d, _m in modules]
        main_driver, main_module = (modules[0] if modules else ("", ""))
        if drivers:
            # The driver that does the real work first: usbhid next to snd-usb-audio in a headset is a detail.
            main_driver, main_module = next(((d, m) for d, m in modules if d not in ("usbhid", "hub")), modules[0])
        if _read(entry / "authorized") == "0":
            status = "disabled"
        elif drivers:
            status = "ok"
        elif (kind in ("printer", "phone") or DRIVERLESS_CLASSES & {c for c, _s, _p, _d in interfaces}
              or kind == "fingerprint" and (known_reader or readers is None)):
            status = "not_needed"   # used through the print service, the phone connection or an app, not a driver
        else:
            status = "no_driver"
        group = {"hub": "usb_controller", "bluetooth": "bluetooth", "printer": "printer",
                 "network": "network"}.get(kind, "usb")
        dev = Device(group, name, status, ", ".join([main_driver] + [d for d in drivers if d != main_driver])
                     if drivers else "", main_module,
                     _read(_sys() / "module" / main_module / "version") if main_module else "",
                     _bcd(_read(entry / "bcdDevice")), vendor, "0x" + vendor_id if vendor_id else "",
                     "0x" + product_id if product_id else "", "usb", entry.name, kind, _real(entry),
                     reason="blocked" if status == "disabled" else "",
                     class_code=",".join(f"{c:02x}" for c in sorted({c for c, _s, _p, _d in interfaces})))
        speed = _read(entry / "speed")
        if speed:
            dev.extra.append((t("Snelheid", "Speed"), _usb_speed(speed)))
        out.append(dev)
    return out


def _usb_speed(mbit: str) -> str:
    return {"1.5": "USB 1 (1.5 Mbit/s)", "12": "USB 1 (12 Mbit/s)", "480": "USB 2 (480 Mbit/s)",
            "5000": "USB 3 (5 Gbit/s)", "10000": "USB 3 (10 Gbit/s)", "20000": "USB 3 (20 Gbit/s)"}.get(
        mbit, f"{mbit} Mbit/s")


# ------------------------------------------------------------------------------------------------- screens -------

def edid_info(data: bytes) -> tuple[str, str]:
    """(maker code, monitor name) from an EDID: ('DEL', 'DELL U2720Q'). ("", "") when it is not an EDID."""
    if len(data) < 128 or data[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return "", ""
    word = (data[8] << 8) | data[9]
    code = "".join(chr(((word >> shift) & 0x1F) + 64) for shift in (10, 5, 0))
    if not code.isalpha():
        code = ""
    name = ""
    for start in (54, 72, 90, 108):
        block = data[start:start + 18]
        if block[:3] == b"\x00\x00\x00" and block[3] == 0xFC:
            name = block[5:18].split(b"\x0a")[0].decode("ascii", errors="replace").strip()
            break
    return code, name


def _screens(gpus: dict[str, Device]) -> list[Device]:
    """The screens that are connected, from /sys/class/drm/cardN-<connector>."""
    root = _sys() / "class" / "drm"
    try:
        entries = sorted(p for p in root.iterdir() if re.fullmatch(r"card\d+-.+", p.name))
    except OSError:
        return []
    pnp = _parse_pnp(str(_ids_path("BUGOS_PNP_IDS", "pnp.ids")))
    out: list[Device] = []
    for entry in entries:
        if _read(entry / "status") != "connected":
            continue
        card, connector = entry.name.split("-", 1)
        card_dir = root / card / "device"
        driver, module, version = _driver_info(card_dir)
        try:
            data = (entry / "edid").read_bytes()
        except OSError:
            data = b""
        code, model = edid_info(data)
        maker = short_vendor(pnp.get(code, "")) if code else ""
        builtin = connector.startswith(("eDP", "LVDS", "DSI"))
        kind = "builtin_screen" if builtin else "screen"
        if model:
            name = _with_vendor(maker, model) if not model.lower().startswith(maker.lower()[:3]) else model
        else:
            name = f"{kind_name(kind)} ({maker})" if maker else kind_name(kind)
        plug = re.sub(r"-\d+$", "", connector).replace("-A", "").replace("DP", "DisplayPort") \
            .replace("eDisplayPort", t("ingebouwd", "built-in"))
        enabled = _read(entry / "enabled")
        dev = Device("display", name, "disabled" if enabled == "disabled" else "ok", driver, module, version,
                     vendor=maker, bus="display", address=connector, kind=kind, path=_real(entry),
                     reason="screen_off" if enabled == "disabled" else "")
        dev.extra.append((t("Aansluiting", "Connection"), plug))
        modes = _read(entry / "modes").splitlines()
        if modes:
            dev.extra.append((t("Beste resolutie", "Best resolution"), modes[0]))
        card_name = gpus.get(_real(card_dir))
        if card_name is not None:
            dev.extra.append((t("Videokaart", "Graphics card"), card_name.name))
        out.append(dev)
    return out


# ------------------------------------------------------------------------------------------------- input ---------

INPUT_SKIP = re.compile(r"consumer control|system control|wireless radio control|power button|sleep button|"
                        r"lid switch|video bus|pc speaker|hda |hdmi|headphone|mic\b|extra buttons|hid events|"
                        r"hotkeys|wmi|accelerometer", re.I)


def _input_kind(name: str) -> str:
    low = name.lower()
    for pattern, kind in ((r"controller|gamepad|joystick|joy-con|dualsense|dualshock|xbox", "game_controller"),
                          (r"touchpad|trackpad|clickpad", "touchpad"), (r"touchscreen|touch screen", "touchscreen"),
                          (r"\bpen\b|stylus", "pen"), (r"keyboard", "keyboard"),
                          (r"mouse|trackpoint|pointing stick", "mouse")):
        if re.search(pattern, low):
            return kind
    return ""


def _input_devices() -> list[Device]:
    """Keyboards, mice, touchpads, touchscreens and controllers that are not USB devices: built in (PS/2, I2C) or
    over Bluetooth. USB ones are already in the USB list. One device per real part: a Bluetooth keyboard has
    several input nodes ('... Keyboard', '... Mouse', '... Consumer Control')."""
    root = _sys() / "class" / "input"
    try:
        entries = sorted((p for p in root.iterdir() if re.fullmatch(r"input\d+", p.name)), key=lambda p: int(p.name[5:]))
    except OSError:
        return []
    parts: dict[str, Device] = {}
    order = ("game_controller", "keyboard", "touchpad", "touchscreen", "pen", "mouse")
    for entry in entries:
        name = _read(entry / "name")
        try:
            bus = int(_read(entry / "id" / "bustype") or "0", 16)
        except ValueError:
            bus = 0
        if bus not in (0x05, 0x11, 0x18, 0x1C, 0x1F) or not name or INPUT_SKIP.search(name):
            continue
        kind = _input_kind(name)
        if not kind:
            continue
        real = Path(_real(entry))
        parent = real.parent
        driver = module = version = ""
        node = parent
        for _ in range(4):   # the nearest part with a driver: hid-multitouch, atkbd, psmouse, i2c_hid_acpi
            driver, module, version = _driver_info(node)
            if driver or node == node.parent:
                break
            node = node.parent
        key = str(parent)
        clean = re.sub(r"^\S+:\d\d \S{4}:\S{4}\s*", "", name).strip()    # 'ELAN0670:00 04F3:3150 Touchpad'
        clean = re.sub(r"\s+(keyboard|mouse|touchpad)$", "", clean, flags=re.I).strip() or clean
        vendor = ""
        if bus in (0x05, 0x18, 0x1C):
            vendor = short_vendor(usb_ids(_read(entry / "id" / "vendor"), "")[0])
        if bus == 0x11 and kind == "keyboard":
            nice = t("Ingebouwd toetsenbord", "Built-in keyboard")
        elif bus == 0x11 or not clean or clean.lower() == kind:
            nice = _with_vendor(vendor, kind_name(kind))
        else:
            nice = _with_vendor(vendor, clean)
        old = parts.get(key)
        if old is not None:
            if order.index(kind) < order.index(old.kind):
                old.kind = kind
            continue
        dev = Device("input", nice, "ok" if driver else "no_driver", driver, module, version, vendor=vendor,
                     vendor_id="0x" + _read(entry / "id" / "vendor") if bus != 0x11 else "",
                     device_id="0x" + _read(entry / "id" / "product") if bus != 0x11 else "",
                     bus="bluetooth" if bus == 0x05 else "input", address=entry.name, kind=kind, path=str(parent))
        if bus == 0x05:
            dev.extra.append((t("Verbinding", "Connection"), "Bluetooth"))
        parts[key] = dev
    return list(parts.values())


# -------------------------------------------------------------------------------------------------- disks -------

def _disks() -> list[Device]:
    """SATA disks (sda ...): their model and firmware. USB drives are in the USB list, NVMe SSDs are their own
    PCI controller."""
    root = _sys() / "block"
    try:
        entries = sorted(p for p in root.iterdir() if re.fullmatch(r"sd[a-z]+", p.name))
    except OSError:
        return []
    out: list[Device] = []
    for entry in entries:
        dev_dir = entry / "device"
        real = _real(dev_dir)
        if "/ata" not in real:
            continue
        model = _read(dev_dir / "model")
        vendor = _read(dev_dir / "vendor")
        vendor = "" if vendor.upper() == "ATA" else short_vendor(vendor)
        driver, module, version = _driver_info(dev_dir)
        out.append(Device("storage", _with_vendor(vendor, model) or kind_name("disk"), "ok" if driver else "no_driver",
                          driver, module, version, _read(dev_dir / "rev"), vendor, bus="disk", address=entry.name,
                          kind="disk", path=real))
    return out


# ---------------------------------------------------------------------------------------- turned off (rfkill) ---

def _rfkill() -> list[tuple[str, str]]:
    """(path in /sys, 'airplane' or 'switch') for every radio that is turned off."""
    root = _sys() / "class" / "rfkill"
    out: list[tuple[str, str]] = []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return out
    for entry in entries:
        if _read(entry / "hard") == "1":
            out.append((_real(entry), "switch"))
        elif _read(entry / "soft") == "1":
            out.append((_real(entry), "airplane"))
    return out


def _owner(path: str, devices: list[Device]) -> Device | None:
    """The device that this /sys path belongs to: the deepest device whose path is above it."""
    best = None
    for d in devices:
        if d.path and (path == d.path or path.startswith(d.path.rstrip("/") + "/")):
            if best is None or len(d.path) > len(best.path):
                best = d
    return best


def _network_groups(devices: list[Device]) -> None:
    """Wi-Fi or cable, from the network interfaces in /sys/class/net (a Wi-Fi one has 'wireless' or 'phy80211')."""
    root = _sys() / "class" / "net"
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return
    for entry in entries:
        if not (entry / "device").exists():
            continue
        owner = _owner(_real(entry / "device"), devices)
        if owner is None or owner.group not in ("network", "wifi", "usb", "other"):
            continue
        wireless = (entry / "wireless").exists() or (entry / "phy80211").exists()
        if owner.group in ("network", "wifi") or owner.bus == "usb":
            owner.group = "wifi" if wireless else "network"
            if owner.bus == "usb":
                owner.kind = "wifi" if wireless else "network"


def _bluetooth_adapters(devices: list[Device]) -> list[Device]:
    """Bluetooth adapters that are not on USB or PCI (built in over a serial line): from /sys/class/bluetooth."""
    root = _sys() / "class" / "bluetooth"
    out: list[Device] = []
    try:
        entries = sorted(p for p in root.iterdir() if re.fullmatch(r"hci\d+", p.name))
    except OSError:
        return out
    for entry in entries:
        real = _real(entry)
        owner = _owner(real, devices)
        if owner is not None:
            owner.group = "bluetooth"
            continue
        parent = Path(real).parent
        driver, module, version = _driver_info(parent)
        out.append(Device("bluetooth", kind_name("bluetooth"), "ok" if driver else "no_driver", driver, module,
                          version, bus="bluetooth", address=entry.name, kind="bluetooth", path=str(parent)))
    return out


def devices() -> list[Device]:
    """Every device, in the order of GROUPS (and within a group, as the kernel lists them)."""
    found = _pci_devices()
    found += _usb_devices()
    _network_groups(found)
    found += _bluetooth_adapters(found)
    found += _disks()
    gpus = {d.path: d for d in found if d.group == "graphics"}
    found += _screens(gpus)
    found += _input_devices()
    for path, reason in _rfkill():
        owner = _owner(path, found)
        if owner is not None and owner.status == "ok":
            owner.status, owner.reason = "disabled", reason
    rank = {g: i for i, g in enumerate(GROUPS)}
    return sorted(found, key=lambda d: rank.get(d.group, len(GROUPS)))


def grouped(found: list[Device]) -> list[tuple[str, list[Device]]]:
    """[(group, devices)] in the order of GROUPS, only groups that have devices."""
    return [(g, [d for d in found if d.group == g]) for g in GROUPS if any(d.group == g for d in found)]


def counts(found: list[Device]) -> dict[str, int]:
    """How many devices have each status: {'ok': 40, 'no_driver': 1, ...}."""
    out = {"ok": 0, "no_driver": 0, "disabled": 0, "not_needed": 0}
    for d in found:
        out[d.status] = out.get(d.status, 0) + 1
    return out


def kernel_version() -> str:
    return os.uname().release


def details(d: Device) -> list[tuple[str, str]]:
    """Everything known about a device, as (label, value) lines for the details window and 'Copy details'."""
    lines = [(t("Naam", "Name"), d.name)]
    if d.kind and d.kind != "other":
        lines.append((t("Soort", "Type"), kind_name(d.kind)))
    if d.vendor:
        lines.append((t("Maker", "Maker"), d.vendor))
    if d.ids:
        lines.append((t("Apparaat-id", "Device ID"), d.ids))
    lines.append((t("Stuurprogramma", "Driver"), d.driver or t("geen", "none")))
    if d.driver:
        if d.module_version:
            lines.append((t("Versie van het stuurprogramma", "Driver version"), d.module_version))
        elif d.module:
            lines.append((t("Versie van het stuurprogramma", "Driver version"),
                          t("hoort bij Linux {}", "part of Linux {}").format(kernel_version())))
        else:
            lines.append((t("Versie van het stuurprogramma", "Driver version"),
                          t("ingebouwd in Linux {}", "built into Linux {}").format(kernel_version())))
        if d.module and d.module.replace("-", "_") != d.driver.split(",")[0].strip().replace("-", "_"):
            lines.append((t("Module", "Module"), d.module))
    if d.firmware:
        lines.append((t("Apparaatversie (firmware)", "Device version (firmware)") if d.bus == "usb" else
                       t("Firmware", "Firmware"), d.firmware))
    lines += list(d.extra)
    if d.address:
        lines.append((t("Plek", "Location"), d.address))
    if d.class_code:
        lines.append((t("Klasse", "Class"), d.class_code))
    if d.path:
        lines.append((t("Pad", "Path"), d.path))
    return lines


def details_text(d: Device) -> str:
    """The details as plain text, to paste in a message when asking for help."""
    return "\n".join(f"{k}: {v}" for k, v in details(d))


# ============================================================================================ BugOS and updates ===

def system_version() -> tuple[str, str]:
    """(raw version, BugOS name of that version) of this BugOS: ('44.20261211', '2026.12.11'). From
    image-info.json; ("", "") when unknown (a development build says 'dev')."""
    try:
        info = json.loads(Path(os.environ.get("BUGOS_IMAGE_INFO", "/usr/share/bugos/image-info.json"))
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", ""
    raw = str(info.get("versie") or "") if isinstance(info, dict) else ""
    m = re.match(r"^(?:\d+\.)?(20\d\d)(\d\d)(\d\d)", raw)
    return raw, (f"{m.group(1)}.{int(m.group(2))}.{int(m.group(3))}" if m else raw)


def os_update_state(timeout: int = 300) -> tuple[str, str]:
    """Is there a newer BugOS (and so newer drivers)? Asks the same check as Settings > Updates ('bugos-updates
    zoek', no password needed; it looks at the update server, so call it in the background). Gives (state,
    version): 'ready' (downloaded, waits for a restart), 'available', 'up_to_date', 'offline' or 'unknown'."""
    program = shutil.which("bugos-updates")
    if not program:
        return "unknown", ""
    try:
        r = subprocess.run([program, "zoek"], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return "unknown", ""
    words = ((r.stdout or "").strip().splitlines() or [""])[-1].split(maxsplit=1)
    word = words[0] if words else ""
    version = words[1].strip() if len(words) > 1 else ""
    return {"klaar": ("ready", version), "nieuw": ("available", version), "bij": ("up_to_date", ""),
            "offline": ("offline", "")}.get(word, ("unknown", ""))
