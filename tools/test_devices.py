#!/usr/bin/python3
"""Test of bugos_devices (every device and its driver), bugos_firmware (fwupd) and the Store's Drivers page.

A fake /sys (BUGOS_SYS) of a laptop: Intel graphics with two screens, an Nvidia card without a driver, Wi-Fi,
Ethernet, sound, an NVMe SSD and a SATA disk, USB devices (a Logitech receiver, a webcam, a fingerprint reader, a
printer, an unknown device without a driver, a blocked one) and Bluetooth in airplane mode, plus small pci.ids,
usb.ids and pnp.ids. fwupdmgr and bugos-updates are fake programs in PATH that answer with real-looking JSON and
write down how they were called. Nothing is installed or updated for real.

    QT_QPA_PLATFORM=offscreen python3 tools/test_devices.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-devices-test-"))
failures = 0


def check(ok: bool, what: str) -> None:
    global failures
    print(("OK    " if ok else "FAIL  ") + what)
    if not ok:
        failures += 1


# ============================================================================================ the id files ===
PCI_IDS = """# a few lines of the real pci.ids
8086  Intel Corporation
\t4621  12th Gen Core Processor Host Bridge/DRAM Registers
\t46a6  Alder Lake-P GT2 [Iris Xe Graphics]
\t51b0  Alder Lake PCI Express x4 Root Port #9
\t51c8  Alder Lake PCH-P High Definition Audio Controller
\t51d3  Alder Lake-P SATA AHCI Controller
\t51e9  Alder Lake PCH Serial IO I2C Controller #1
\t51ed  Alder Lake PCH USB 3.2 xHCI Host Controller
\t51f0  Alder Lake-P PCH CNVi WiFi
\t\t8086 0094  Wi-Fi 6 AX201 160MHz
10de  NVIDIA Corporation
\t2484  GA104 [GeForce RTX 3070]
10ec  Realtek Semiconductor Co., Ltd.
\t522a  RTS522A PCI Express Card Reader
\t8168  RTL8111/8168/8211/8411 PCI Express Gigabit Ethernet Controller
144d  Samsung Electronics Co Ltd
\ta80a  NVMe SSD Controller PM9A1/PM9A3/980PRO
C 03  Display controller
\t00  VGA compatible controller
"""
USB_IDS = """# a few lines of the real usb.ids
03f0  HP, Inc
\t0c53  DeskJet 2700 series
046d  Logitech, Inc.
\tc52b  Unifying Receiver
04f2  Chicony Electronics Co., Ltd
\tb6ea  Integrated Camera
04f3  Elan Microelectronics Corp.
27c6  Shenzhen Goodix Technology Co.,Ltd.
\t609c  Goodix USB2.0 MISC
8087  Intel Corp.
\t0026  AX201 Bluetooth
C 00  (Defined at Interface level)
HID 01  Generic Desktop Controls
"""
LIBFPRINT = """# a few lines of the list that comes with libfprint (60-autosuspend-libfprint-2.hwdb)

# Supported by libfprint driver elanmoc
usb:v04F3p0C7D*
usb:v04F3p0C7E*
 ID_AUTOSUSPEND=1
 ID_PERSIST=0

# Supported by libfprint driver goodixmoc
usb:v27C6p609C*
 ID_AUTOSUSPEND=1
 ID_PERSIST=0

# Supported by libfprint driver realtek
usb:v0BDAp5813*
 ID_AUTOSUSPEND=1
 ID_PERSIST=0

# Known unsupported devices
usb:v04F3p0C4C*
usb:v27C6p5503*
 ID_AUTOSUSPEND=1
 ID_PERSIST=0
"""
PNP_IDS = "AUO\tAU Optronics\nDEL\tDell Inc.\n"


def edid(maker: str, name: str = "") -> bytes:
    """A 128-byte EDID with this maker code and, when given, a monitor name descriptor."""
    data = bytearray(128)
    data[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    word = sum((ord(c) - 64) << shift for c, shift in zip(maker, (10, 5, 0)))
    data[8], data[9] = word >> 8, word & 0xFF
    if name:
        data[54:59] = b"\x00\x00\x00\xfc\x00"
        data[59:72] = (name.encode() + b"\x0a").ljust(13, b" ")
    return bytes(data)


# ============================================================================================ the fake /sys ===
def fake_sys(name: str, with_problems: bool = True) -> Path:
    root = TMP / name
    pci = root / "devices" / "pci0000:00"

    def write(path: Path, files: dict) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        for k, v in files.items():
            if isinstance(v, bytes):
                (path / k).write_bytes(v)
            else:
                (path / k).write_text(v + "\n")
        return path

    def bind(dev: Path, bus: str, driver: str, module: str = "", version: str = "") -> None:
        d = root / "bus" / bus / "drivers" / driver
        d.mkdir(parents=True, exist_ok=True)
        if module:
            m = root / "module" / module
            m.mkdir(parents=True, exist_ok=True)
            if version:
                (m / "version").write_text(version + "\n")
            if not (d / "module").exists():
                (d / "module").symlink_to(m)
        (dev / "driver").symlink_to(d)

    def link(name_: str, target: Path, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name_).symlink_to(target)

    def pci_dev(slot: str, cls: str, vendor: str, device: str, driver: str = "", module: str = "",
                parent: Path | None = None) -> Path:
        dev = write((parent or pci) / slot, {"class": cls, "vendor": vendor, "device": device, "revision": "0x0c"})
        if driver:
            bind(dev, "pci", driver, module)
        link(slot, dev, root / "bus" / "pci" / "devices")
        return dev

    pci_dev("0000:00:00.0", "0x060000", "0x8086", "0x4621")                                   # host bridge
    gpu = pci_dev("0000:00:02.0", "0x030000", "0x8086", "0x46a6", "i915", "i915")
    xhci = pci_dev("0000:00:14.0", "0x0c0330", "0x8086", "0x51ed", "xhci_hcd")                # built in
    wifi = pci_dev("0000:00:14.3", "0x028000", "0x8086", "0x51f0", "iwlwifi", "iwlwifi")
    i2c = pci_dev("0000:00:15.1", "0x0c8000", "0x8086", "0x51e9", "intel-lpss", "intel_lpss_pci")
    sata = pci_dev("0000:00:17.0", "0x010601", "0x8086", "0x51d3", "ahci", "ahci")
    port = pci_dev("0000:00:1d.0", "0x060400", "0x8086", "0x51b0", "pcieport")
    pci_dev("0000:00:1f.3", "0x040380", "0x8086", "0x51c8", "sof-audio-pci-intel-tgl", "snd_sof_pci_intel_tgl")
    nvme = pci_dev("0000:01:00.0", "0x010802", "0x144d", "0xa80a", "nvme", "nvme", parent=port)
    write(nvme / "nvme" / "nvme0", {"model": "Samsung SSD 980 PRO 1TB", "firmware_rev": "5B2QGXA7"})
    eth = pci_dev("0000:02:00.0", "0x020000", "0x10ec", "0x8168", "r8169", "r8169", parent=port)
    pci_dev("0000:03:00.0", "0xff0000", "0x10ec", "0x522a", "rtsx_pci", "rtsx_pci", parent=port)
    if with_problems:
        pci_dev("0000:04:00.0", "0x030000", "0x10de", "0x2484", parent=port)                 # no driver

    # Network interfaces: Wi-Fi has 'wireless', the cable not.
    for card, ifname, wireless in ((wifi, "wlp0s20f3", True), (eth, "enp2s0", False)):
        n = write(card / "net" / ifname, {"type": "1"})
        (n / "device").symlink_to(card)
        if wireless:
            (n / "wireless").mkdir()
        link(ifname, n, root / "class" / "net")
    write(wifi / "ieee80211" / "phy0" / "rfkill1", {"type": "wlan", "soft": "0", "hard": "0"})
    link("rfkill1", wifi / "ieee80211" / "phy0" / "rfkill1", root / "class" / "rfkill")

    # Screens on the Intel card: the built-in one (no name in its EDID), a Dell switched off, an empty DP port.
    card = write(gpu / "drm" / "card1", {})
    (card / "device").symlink_to(gpu)
    link("card1", card, root / "class" / "drm")
    for conn, status, enabled, data, modes in (
            ("eDP-1", "connected", "enabled", edid("AUO"), "1920x1200\n1600x1200"),
            ("HDMI-A-1", "connected", "disabled", edid("DEL", "DELL U2720Q"), "3840x2160"),
            ("DP-1", "disconnected", "disabled", b"", "")):
        c = write(gpu / "drm" / "card1" / f"card1-{conn}", {"status": status, "enabled": enabled, "edid": data,
                                                            "modes": modes})
        link(f"card1-{conn}", c, root / "class" / "drm")

    # USB, behind the xHCI controller.
    hub = write(xhci / "usb1", {"idVendor": "1d6b", "idProduct": "0002", "bDeviceClass": "09", "product": "xHCI Host Controller"})
    link("usb1", hub, root / "bus" / "usb" / "devices")

    def usb_dev(port_: str, vendor: str, product: str, files: dict, interfaces: list[tuple[str, str, str, str, str, str]]
                ) -> Path:
        dev = write(hub / port_, {"idVendor": vendor, "idProduct": product, "bDeviceClass": "00", "speed": "12",
                                  "bcdDevice": "1211", "authorized": "1", **files})
        link(port_, dev, root / "bus" / "usb" / "devices")
        for i, (c, s, p, drv, mod, ver) in enumerate(interfaces):
            iface = write(dev / f"{port_}:1.{i}", {"bInterfaceClass": c, "bInterfaceSubClass": s,
                                                   "bInterfaceProtocol": p})
            if drv:
                bind(iface, "usb", drv, mod, ver)
            link(f"{port_}:1.{i}", iface, root / "bus" / "usb" / "devices")
        return dev

    usb_dev("1-2", "046d", "c52b", {"manufacturer": "Logitech", "product": "USB Receiver"},
            [("03", "01", "01", "usbhid", "usbhid", ""), ("03", "01", "02", "usbhid", "usbhid", ""),
             ("03", "00", "00", "usbhid", "usbhid", "")])
    usb_dev("1-3", "04f2", "b6ea", {"manufacturer": "Chicony Electronics Co.,Ltd.", "product": "Integrated Camera",
                                    "speed": "480"},
            [("0e", "01", "00", "uvcvideo", "uvcvideo", ""), ("0e", "02", "00", "uvcvideo", "uvcvideo", "")])
    usb_dev("1-4", "27c6", "609c", {"product": "Goodix USB2.0 MISC"}, [("ff", "00", "00", "", "", "")])
    usb_dev("1-6", "03f0", "0c53", {"manufacturer": "HP", "product": "DeskJet 2700 series"},
            [("07", "01", "02", "", "", ""), ("ff", "04", "01", "", "", "")])
    usb_dev("1-7", "0781", "5581", {"manufacturer": "SanDisk", "product": "Ultra", "authorized": "0"}, [])
    bt = usb_dev("1-10", "8087", "0026", {},
                 [("e0", "01", "01", "btusb", "btusb", "0.8"), ("e0", "01", "01", "btusb", "btusb", "0.8")])
    hci = write(bt / "1-10:1.0" / "bluetooth" / "hci0", {})
    link("hci0", hci, root / "class" / "bluetooth")
    write(hci / "rfkill0", {"type": "bluetooth", "soft": "1", "hard": "0"})       # airplane mode
    link("rfkill0", hci / "rfkill0", root / "class" / "rfkill")
    if with_problems:
        usb_dev("1-5", "1234", "5678", {}, [("ff", "ff", "ff", "", "", "")])     # unknown, no driver

    # Keyboard and touchpad of the laptop, a Bluetooth keyboard, and things that are not a device to show.
    def input_dev(parent: Path, n: int, name_: str, bus: str, vendor: str = "0000", product: str = "0000") -> None:
        d = write(parent / "input" / f"input{n}", {"name": name_})
        write(d / "id", {"bustype": bus, "vendor": vendor, "product": product})
        link(f"input{n}", d, root / "class" / "input")

    serio = write(root / "devices" / "platform" / "i8042" / "serio0", {})
    bind(serio, "serio", "atkbd")
    input_dev(serio, 3, "AT Translated Set 2 keyboard", "0011", "0001", "0001")
    pad = write(i2c / "i2c_designware.1" / "i2c-1" / "i2c-ELAN0670:00" / "0018:04F3:3150.0001", {})
    bind(pad, "hid", "hid-multitouch", "hid_multitouch")
    input_dev(pad, 7, "ELAN0670:00 04F3:3150 Touchpad", "0018", "04f3", "3150")
    input_dev(pad, 8, "ELAN0670:00 04F3:3150 Mouse", "0018", "04f3", "3150")
    k380 = write(root / "devices" / "virtual" / "misc" / "uhid" / "0005:046D:B342.0005", {})
    bind(k380, "hid", "logitech-hidpp-device", "hid_logitech_hidpp")
    input_dev(k380, 12, "Keyboard K380 Keyboard", "0005", "046d", "b342")
    input_dev(k380, 13, "Keyboard K380 Consumer Control", "0005", "046d", "b342")
    input_dev(write(root / "devices" / "LNXSYSTM:00" / "LNXPWRBN:00", {}), 2, "Power Button", "0019")

    # A SATA disk behind the AHCI controller.
    disk = write(sata / "ata1" / "host0" / "target0:0:0" / "0:0:0:0",
                 {"model": "Samsung SSD 870 EVO 1TB", "vendor": "ATA", "rev": "SVT02B6Q"})
    bind(disk, "scsi", "sd", "sd_mod")
    blk = write(disk / "block" / "sda", {})
    (blk / "device").symlink_to(disk)
    link("sda", blk, root / "block")
    return root


ids = TMP / "ids"
ids.mkdir()
(ids / "pci.ids").write_text(PCI_IDS)
(ids / "usb.ids").write_text(USB_IDS)
(ids / "pnp.ids").write_text(PNP_IDS)
(ids / "libfprint.hwdb").write_text(LIBFPRINT)
info = TMP / "image-info.json"
info.write_text(json.dumps({"naam": "BugOS", "variant": "main", "versie": "44.20261211"}))
os.environ.update({"BUGOS_PCI_IDS": str(ids / "pci.ids"), "BUGOS_USB_IDS": str(ids / "usb.ids"),
                   "BUGOS_PNP_IDS": str(ids / "pnp.ids"), "BUGOS_FINGERPRINT_LIST": str(ids / "libfprint.hwdb"),
                   "BUGOS_IMAGE_INFO": str(info),
                   "BUGOS_SYS": str(fake_sys("laptop")), "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"})
os.environ.pop("LANGUAGE", None)

# ======================================================================== fake fwupdmgr and bugos-updates ===
BIN = TMP / "bin"
BIN.mkdir()
FW = TMP / "fw"
FW.mkdir()
LOG = TMP / "calls.log"
SYSTEM_ID = "a45df35ac0e948ee180fe216a5f703f32dda163f"
SSD_ID = "71b677ca0f1bc2c5b804fa1d59e52064ce589293"
RECEIVER_ID = "6e0e5b1ed6e39c96a8bf1c4b80c6f2b9a1c3d4e5"
DEVICES = {"Devices": [
    {"Name": "System Firmware", "DeviceId": SYSTEM_ID, "Guid": ["230c8b18-8d9b-53ec-838b-6cfc0383493a"],
     "Summary": "UEFI ESRT device", "Plugin": "uefi_capsule", "Protocols": ["org.uefi.capsule"],
     "Flags": ["internal", "updatable", "require-ac", "supported", "registered", "needs-reboot",
               "usable-during-update"],
     "Vendor": "LENOVO", "VendorIds": ["DMI:LENOVO"], "Version": "0.1.43", "VersionLowest": "0.1.1",
     "VersionFormat": "triplet", "VersionRaw": "0x0001002b", "Icons": ["computer"], "InstallDuration": 300,
     "Created": 1765612800},
    {"Name": "Samsung SSD 980 PRO 1TB", "DeviceId": SSD_ID, "Guid": ["fd4b6a4e-3a0d-5b1f-9e65-7dfb23b6d3f4"],
     "Plugin": "nvme", "Protocols": ["org.nvmexpress"], "Flags": ["internal", "updatable", "require-ac",
                                                                 "supported", "registered", "needs-reboot"],
     "Vendor": "Samsung", "VendorIds": ["NVME:0x144D"], "Version": "5B2QGXA7", "VersionFormat": "plain",
     "Icons": ["drive-harddisk"], "Created": 1765612801},
    {"Name": "Unifying Receiver", "DeviceId": RECEIVER_ID, "Plugin": "logitech_hidpp",
     "Protocols": ["com.logitech.unifying"], "Flags": ["updatable", "supported", "registered",
                                                       "is-bootloader-supported"],
     "Vendor": "Logitech", "Version": "RQR12.10_B0032", "VersionFormat": "plain", "Icons": ["preferences-desktop-keyboard"],
     "Created": 1765612802},
    {"Name": "Core™ i7-1260P", "DeviceId": "4bde70ba4e39b28f9eab1628f9dd6e6244c03027", "Plugin": "cpu",
     "Flags": ["internal", "registered"], "Vendor": "Intel", "Version": "0x00000430", "Icons": ["computer"]},
    {"Name": "TPM", "DeviceId": "c6a80ac3a22083423992a3cb15018989f37834d6", "Plugin": "tpm",
     "Flags": ["internal", "registered", "can-verify"], "Vendor": "Infineon", "Version": "7.85.4555.0"},
]}
UPDATES = {"Devices": [
    {**DEVICES["Devices"][0], "Releases": [
        {"AppstreamId": "com.lenovo.ThinkPadN3BET.firmware", "RemoteId": "lvfs",
         "Name": "ThinkPad X1 Carbon Gen 10 System Update", "Summary": "Lenovo ThinkPad X1 Carbon Gen 10 System Firmware",
         "Description": "<p>Lenovo ThinkPad X1 Carbon Gen 10 System Firmware</p><ul><li>Fixes a sleep issue.</li>"
                        "<li>Security fixes &amp; updates.</li></ul>",
         "Version": "0.1.45", "Filename": "8c95d1fc0e1f0d4bba0b5f7d9e4f9b2d6c7a1e3b-Lenovo-ThinkPad-X1Carbon.cab",
         "Protocol": "org.uefi.capsule", "Checksum": ["0b1f8f1f0a4b6f1c"], "License": "LicenseRef-proprietary",
         "Size": 15364096, "Created": 1763000000, "Locations": ["https://fwupd.org/downloads/x.cab"],
         "Homepage": "https://www.lenovo.com", "Vendor": "Lenovo Ltd.", "InstallDuration": 120,
         "Flags": ["trusted-payload", "trusted-metadata", "is-upgrade"], "Urgency": "high"},
        {"Version": "0.1.44", "Flags": ["trusted-payload", "is-upgrade"], "RemoteId": "lvfs"}]},
    {**DEVICES["Devices"][2], "Releases": [
        {"AppstreamId": "com.logitech.Unifying.RQR12.firmware", "RemoteId": "lvfs", "Name": "Unifying Receiver",
         "Summary": "Firmware for the Logitech Unifying receiver", "Version": "RQR12.11_B0032", "Size": 34816,
         "Vendor": "Logitech", "Flags": ["trusted-payload", "trusted-metadata", "is-upgrade"], "Urgency": "medium"}]},
]}
(FW / "devices.json").write_text(json.dumps(DEVICES, indent=2))
(FW / "updates.json").write_text(json.dumps(UPDATES, indent=2))
(BIN / "fwupdmgr").write_text(f"""#!/bin/sh
printf '%s\\n' "$*" >> "{LOG}"
# What the real fwupdmgr 2.1.9 says with --json when fwupd does not answer, and when there is no device at all.
if [ -e "{FW}/dead" ]; then
  printf '{{\\n  "Error": {{\\n    "Domain": "g-io-error-quark",\\n    "Code": 1,\\n    "Message": "Failed to connect to daemon"\\n  }}\\n}}\\n'; exit 1
fi
if [ -e "{FW}/no-devices" ] && [ "$1" != refresh ]; then
  printf '{{\\n  "Error": {{\\n    "Domain": "FwupdError",\\n    "Code": 9,\\n    "Message": "No detected devices"\\n  }}\\n}}\\n'; exit 2
fi
case "$1" in
  refresh)
    if [ -e "{FW}/offline" ]; then echo "Failed to download https://cdn.fwupd.org/downloads/firmware.xml.zst: Could not resolve host" >&2; exit 1; fi
    echo "Metadata is up to date; use --force to refresh again."; exit 2 ;;
  get-devices) cat "{FW}/devices.json" ;;
  get-updates)
    if [ -e "{FW}/none" ]; then echo "No updatable devices" >&2; exit 2; fi
    cat "{FW}/updates.json" ;;
  update)
    while [ -e "{FW}/hold" ]; do sleep 0.05; done
    if [ -e "{FW}/fail" ]; then echo "Decompressing…"; echo "failed to update: Cannot install update when not on AC power unless forced"; exit 1; fi
    echo "Downloading…"; echo "Writing…"; echo "Successfully installed firmware"; exit 0 ;;
esac
""")
(BIN / "bugos-updates").write_text(f"""#!/bin/sh
printf 'bugos-updates %s\\n' "$*" >> "{LOG}"
[ "$1" = zoek ] || exit 1
cat "{FW}/os"
""")
(FW / "os").write_text("nieuw 2026.12.20\n")
for p in BIN.iterdir():
    p.chmod(0o755)
os.environ["PATH"] = f"{BIN}:{os.environ['PATH']}"


def calls() -> list[str]:
    return LOG.read_text().splitlines() if LOG.exists() else []


import bugos_devices as dv  # noqa: E402
import bugos_firmware as fw  # noqa: E402

# ====================================================================================== names from hwdata ===
check(dv.pci_ids("0x8086", "0x51f0") == ("Intel Corporation", "Alder Lake-P PCH CNVi WiFi")
      and dv.pci_ids("0x10de", "0x9999") == ("NVIDIA Corporation", "") and dv.pci_ids("0x8086", "0x0094")[1] == ""
      and dv.usb_ids("046d", "c52b") == ("Logitech, Inc.", "Unifying Receiver") and dv.usb_ids("00", "01") == ("", ""),
      "pci.ids and usb.ids: vendor and device; subsystem lines and class lists are not devices")
check([dv.short_vendor(x) for x in ("Advanced Micro Devices, Inc. [AMD/ATI]", "Intel Corporation",
                                    "Realtek Semiconductor Co., Ltd.", "Logitech, Inc.", "Samsung Electronics Co Ltd",
                                    "Shenzhen Goodix Technology Co.,Ltd.", "HP, Inc", "")]
      == ["AMD", "Intel", "Realtek", "Logitech", "Samsung", "Shenzhen Goodix", "HP", ""],
      "makers get their everyday name")
check(dv.edid_info(edid("DEL", "DELL U2720Q")) == ("DEL", "DELL U2720Q") and dv.edid_info(edid("AUO")) == ("AUO", "")
      and dv.edid_info(b"junk") == ("", ""), "EDID: maker code and monitor name")

# ================================================================================================ devices ===
found = dv.devices()
by_name = {d.name: d for d in found}
print("      " + "; ".join(f"{d.group}:{d.name}={d.status}/{d.driver}" for d in found))


def dev(name: str) -> dv.Device:
    return by_name.get(name) or dv.Device("missing", name, "missing")


check([g for g, _ds in dv.grouped(found)] == ["graphics", "display", "network", "wifi", "bluetooth", "sound",
                                              "storage", "usb_controller", "usb", "printer", "input", "other",
                                              "system"], "groups in the order of the page")
gpu = dev("Intel Iris Xe Graphics")
check(gpu.group == "graphics" and gpu.status == "ok" and gpu.driver == "i915" and gpu.module == "i915"
      and gpu.address == "0000:00:02.0", "Intel graphics: name from [brackets], driver i915")
nv = dev("NVIDIA GeForce RTX 3070")
check(nv.status == "no_driver" and nv.driver == "" and nv.ids == "10de:2484",
      "an Nvidia card without a driver: 'no driver', with its id to search for")
check(dev("Realtek RTL8111/8168/8211/8411 PCI Express Gigabit Ethernet Controller").group == "network"
      and dev("Intel Alder Lake-P PCH CNVi WiFi").group == "wifi"
      and dev("Intel Alder Lake-P PCH CNVi WiFi").status == "ok", "Ethernet and Wi-Fi in their own groups")
bt = dev("Intel AX201 Bluetooth")
check(bt.group == "bluetooth" and bt.status == "disabled" and bt.reason == "airplane" and bt.driver == "btusb"
      and bt.module_version == "0.8", "Bluetooth over USB: turned off by airplane mode, driver btusb 0.8")
ssd = dev("Samsung SSD 980 PRO 1TB")
check(ssd.group == "storage" and ssd.firmware == "5B2QGXA7" and ssd.driver == "nvme",
      "NVMe SSD: its model as name and its firmware version")
disk = dev("Samsung SSD 870 EVO 1TB")
check(disk.group == "storage" and disk.firmware == "SVT02B6Q" and disk.driver == "sd" and disk.module == "sd_mod",
      "SATA disk: model, firmware and driver")
xhci = dev("Intel Alder Lake PCH USB 3.2 xHCI Host Controller")
check(xhci.group == "usb_controller" and xhci.status == "ok" and xhci.module == "",
      "USB controller, driver built into the kernel (no module)")
rx = dev("Logitech USB Receiver")
check(rx.group == "usb" and rx.kind == "keyboard_mouse" and rx.driver == "usbhid" and rx.firmware == "18.11"
      and rx.ids == "046d:c52b", "Logitech receiver: keyboard and mouse, usbhid, its device version")
cam = dev("Chicony Integrated Camera")
check(cam.kind == "webcam" and cam.driver == "uvcvideo" and cam.status == "ok", "webcam: uvcvideo")
fp = dev("Fingerprint reader (Goodix USB2.0 MISC)")
check(fp.kind == "fingerprint" and fp.status == "not_needed", "fingerprint reader without a driver: normal (fprintd)")
pr = dev("HP DeskJet 2700 series")
check(pr.group == "printer" and pr.status == "not_needed", "USB printer: in Printers, used through the print service")
check(dev("SanDisk Ultra").status == "disabled" and dev("SanDisk Ultra").reason == "blocked",
      "a blocked USB device: turned off")
unknown = next((d for d in found if d.ids == "1234:5678"), dv.Device("missing", "", ""))
check(unknown.group == "usb" and unknown.status == "no_driver", "an unknown USB device without a driver: 'no driver'")
check(not any(d.name.startswith(("xHCI", "Linux Foundation")) for d in found), "the root hub is not a device")
screens = [d for d in found if d.group == "display"]
check([(d.name, d.status, d.driver) for d in screens] ==
      [("DELL U2720Q", "disabled", "i915"), ("Built-in screen (AU Optronics)", "ok", "i915")],
      f"screens: the connected ones, named from their EDID; one switched off ({[(d.name, d.status) for d in screens]})")
inputs = [(d.name, d.kind, d.driver) for d in found if d.group == "input"]
check(inputs == [("Built-in keyboard", "keyboard", "atkbd"), ("Elan Microelectronics Touchpad", "touchpad", "hid-multitouch"),
                 ("Logitech Keyboard K380", "keyboard", "logitech-hidpp-device")],
      f"input: built-in keyboard, touchpad (one, not two), Bluetooth keyboard; no power button ({inputs})")
system = [d for d in found if d.group == "system"]
check(any(d.status == "not_needed" and "Host Bridge" in d.name for d in system)
      and any(d.driver == "pcieport" for d in system), "system devices: a host bridge needs no driver")
check(dv.counts(found) == {"ok": sum(d.status == "ok" for d in found), "no_driver": 2, "disabled": 3,
                           "not_needed": 3}, f"counts: 2 without a driver, 3 turned off ({dv.counts(found)})")
lines = dict(dv.details(bt))
check(lines.get("Driver version") == "0.8" and lines.get("Device ID") == "8087:0026" and "Path" in lines,
      "details: driver version, device id and path")
check("Driver version: built into Linux " in dv.details_text(xhci) and
      "Driver version: part of Linux " in dv.details_text(gpu), "details: a driver without its own version is part of Linux")

# --- Parts that a program talks to, without a kernel driver, were called 'No driver' (B047): the 'Billboard' of a USB-C to
# HDMI adapter, a smart card reader, and fingerprint readers of a maker that BugOS did not know. A reader that libfprint
# does not support has no driver, and still says so.
for port_, (vendor, product, name_, cls) in {
        "1-1": ("2109", "8817", "USB Billboard Device", "11"), "1-2": ("072f", "90cc", "ACR38 SmartCard Reader", "0b"),
        "1-3": ("04f3", "0c7e", "ELAN:ARM-M4", "ff"), "1-4": ("0bda", "5813", "Realtek USB2.0 Finger Print Bridge", "ff"),
        "1-5": ("04f3", "0c4c", "ELAN:ARM-M4", "ff")}.items():
    part = TMP / "driverless" / "bus" / "usb" / "devices" / port_
    (part / f"{port_}:1.0").mkdir(parents=True)
    for file, text in (("idVendor", vendor), ("idProduct", product), ("product", name_), ("bDeviceClass", "00"),
                       (f"{port_}:1.0/bInterfaceClass", cls)):
        (part / file).write_text(text + "\n")
os.environ["BUGOS_SYS"] = str(TMP / "driverless")
parts = {d.ids: (d.kind, d.status) for d in dv.devices()}
check(parts == {"2109:8817": ("other", "not_needed"), "072f:90cc": ("card_reader", "not_needed"),
                "04f3:0c7e": ("fingerprint", "not_needed"), "0bda:5813": ("fingerprint", "not_needed"),
                "04f3:0c4c": ("fingerprint", "no_driver")},
      f"a USB-C adapter, a smart card reader and fingerprint readers work without a driver ({parts})")

# --- a computer without /sys (a container): nothing, no crash
os.environ["BUGOS_SYS"] = str(TMP / "nothing")
check(dv.devices() == [], "no /sys: no devices, no crash")
os.environ["BUGOS_SYS"] = str(TMP / "laptop")

# --- the BugOS version and its update check
check(dv.system_version() == ("44.20261211", "2026.12.11"), "BugOS version from image-info.json")
check(dv.os_update_state() == ("available", "2026.12.20") and "bugos-updates zoek" in calls(),
      "BugOS update: asks the same check as Settings (bugos-updates zoek)")
for said, wanted in (("klaar 2026.12.20", ("ready", "2026.12.20")), ("bij", ("up_to_date", "")),
                     ("offline", ("offline", "")), ("dienst", ("unknown", ""))):
    (FW / "os").write_text(said + "\n")
    check(dv.os_update_state() == wanted, f"BugOS update: '{said}' is {wanted[0]}")
(FW / "os").write_text("nieuw 2026.12.20\n")

# ================================================================================================ firmware ===
parsed = fw.parse_devices(json.dumps(DEVICES))
check([d.name for d in parsed] == ["System Firmware", "Samsung SSD 980 PRO 1TB", "Unifying Receiver"],
      "fwupd devices: only the updatable ones (not the processor or the TPM)")
ups = fw.parse_updates(json.dumps(UPDATES))
check(set(ups) == {SYSTEM_ID, RECEIVER_ID} and ups[SYSTEM_ID].version == "0.1.45"
      and ups[SYSTEM_ID].description == "Lenovo ThinkPad X1 Carbon Gen 10 System Firmware\n- Fixes a sleep issue.\n"
      "- Security fixes & updates.", "fwupd updates: the newest release, its notes as plain text")
check(fw.parse_devices("WARNING: something\n" + json.dumps(DEVICES))[0].needs_restart
      and fw.parse_devices("not json") == [], "fwupd output: a warning before the JSON, or no JSON at all")
LOG.unlink(missing_ok=True)
state = fw.check()
check(state.available and not state.error and state.checked and state.refreshed is True
      and [d.name for d in state.devices] == ["System Firmware", "Samsung SSD 980 PRO 1TB", "Unifying Receiver"]
      and [d.name for d in state.updates] == ["System Firmware", "Unifying Receiver"],
      "check: refresh, devices (the computer first), two updates")
check(calls() == ["refresh", "get-devices --json", "get-updates --json"], f"check: the fwupdmgr calls ({calls()})")
check(state.devices[0].needs_restart and state.devices[0].needs_power and not state.devices[2].needs_restart,
      "the computer's firmware needs a restart and the charger; the receiver does not")
(FW / "none").touch()
(FW / "offline").touch()
state = fw.check()
check(state.checked and not state.updates and state.refreshed is False,
      "no updates (exit 2) and no internet for the refresh: checked, nothing to do, refresh failed")
(FW / "none").unlink()
(FW / "offline").unlink()
# With --json an error is JSON too: it counted as an answer without devices (B050).
(FW / "dead").touch()
state = fw.check()
check(state.error == "daemon" and not state.checked, f"fwupd does not answer: an error, not 'no updates' ({state})")
(FW / "dead").unlink()
(FW / "no-devices").touch()
state = fw.check()
check(not state.error and state.checked and not state.devices, f"no device with firmware: nothing to do, no error ({state})")
(FW / "no-devices").unlink()
check(fw.update_command(SYSTEM_ID)[1:] == ["update", SYSTEM_ID, "--assume-yes", "--no-reboot-check",
                                           "--no-unreported-check", "--no-metadata-check"],
      "update: one device, not interactive, never restarts by itself")
check(fw.update_error("Request dismissed") == "" and "charger" in fw.update_error("not on AC power")
      and "internet" in fw.update_error("Could not resolve host") and "did not work" in fw.update_error("??"),
      "update errors in plain words; cancelling the password is no error")
path = os.environ["PATH"]
os.environ["PATH"] = str(TMP / "empty")
check(fw.check().error == "missing" and dv.os_update_state() == ("unknown", ""),
      "no fwupdmgr and no bugos-updates: 'missing' and 'unknown', no crash")
os.environ["PATH"] = path

# ============================================================================================ the Store page ===
thuis = TMP / "home"
for m in (".config", ".local/share/applications", ".cache"):
    (thuis / m).mkdir(parents=True, exist_ok=True)
(TMP / "sys-share" / "applications").mkdir(parents=True, exist_ok=True)
os.environ.update({
    "HOME": str(thuis), "XDG_DATA_HOME": str(thuis / ".local/share"), "XDG_CONFIG_HOME": str(thuis / ".config"),
    "XDG_CACHE_HOME": str(thuis / ".cache"), "XDG_DATA_DIRS": str(TMP / "sys-share"),
    "BUGOS_APPSTREAM": str(TMP / "appstream"), "BUGOS_WINKEL_VOORBEELD": "1", "BUGOS_GEINSTALLEERD": "",
    "BUGOS_THEMA": "licht",
})
copy = TMP / "bugos-store"
copy.write_text((ROOT / "system_files/usr/bin/bugos-store").read_text(encoding="utf-8")
                .replace("/usr/lib/bugos/python", str(PY)), encoding="utf-8")
loader = importlib.machinery.SourceFileLoader("bugos_store_devices_test", str(copy))
spec = importlib.util.spec_from_loader("bugos_store_devices_test", loader)
store = importlib.util.module_from_spec(spec)
sys.modules["bugos_store_devices_test"] = store
loader.exec_module(store)
import bugos_shell  # noqa: E402
import bugos_store_drivers as sd  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
started: list = []
store.start = lambda *a: True
sd.start = lambda *a: started.append(a) or True
w = store.Winkel(store.lees_catalogus(ROOT / "system_files/usr/share/bugos/store.json"))
w.resize(1100, 800)
w.show()


def wait(ms: int = 150) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def page_texts() -> list[str]:
    return [x.text() for h in w.lokaal_kaarten for x in h.findChildren(QLabel) if x.isVisibleTo(w) and x.text()]


def wait_for_checks() -> None:
    b = sd.beheer(w)
    for _ in range(100):
        if not b.fw_bezig and not b.os_bezig and b.fw_proces is None:
            break
        wait(100)
    wait(100)


LOG.unlink(missing_ok=True)
w.open_opdracht(["--drivers"])
wait()
check(w.kop.text() == "Drivers" and w.lijst.sleutel(w.lijst.currentRow()) == "_drivers",
      "Store: 'bugos-store --drivers' opens the Drivers page")
wait_for_checks()
texts = page_texts()
print("      " + " | ".join(texts[:14]))
check("2 devices have no driver" in texts, "summary: '2 devices have no driver' on top")
check(any(x.startswith("BugOS 2026.12.11: a BugOS update is available") for x in texts)
      and any(b.text() == "Go to Updates" for h in w.lokaal_kaarten for b in h.findChildren(QPushButton)),
      "summary: the BugOS version, a BugOS update with newer drivers, and 'Go to Updates'")
check("Firmware: 2 updates available (see Firmware below)." in texts, "summary: 2 firmware updates")
for group in ("Graphics card", "Screens", "Network (Ethernet)", "Wi-Fi", "Bluetooth", "Sound", "Storage",
              "USB controllers", "USB devices", "Printers", "Keyboard, mouse and touchpad", "Other devices",
              "Firmware"):
    if group not in texts:
        check(False, f"group heading '{group}' on the page")
        break
else:
    check(True, "every group has its heading, like Device Manager")
rows = [r for h in w.lokaal_kaarten for r in h.findChildren(sd.Rij) if getattr(r, "apparaat", None) is not None]
chips = [c.objectName() for h in w.lokaal_kaarten for c in h.findChildren(sd.Chip) if c.isVisibleTo(w)]
check(chips.count("status_no_driver") == 2 and "status_disabled" in chips and "status_ok" in chips,
      f"status chips: two 'No driver', some 'Turned off' and 'Working' ({chips.count('status_no_driver')})")
row_texts = {r.titel.text(): r.uitleg.text() for r in rows}
check(row_texts.get("Intel Alder Lake-P PCH CNVi WiFi") == "Driver: iwlwifi"
      and row_texts.get("Intel AX201 Bluetooth") == "Turned off (airplane mode, or off in quick settings)"
      and row_texts.get("Intel Iris Xe Graphics", "").startswith("The driver is part of BugOS (i915")
      and row_texts.get("Logitech USB Receiver") == "Keyboard and mouse · Driver: usbhid",
      "rows: driver, turned off, and the graphics advice as before")
system_rows = [r for r in rows if r.apparaat.group == "system"]
toggle = next(b for h in w.lokaal_kaarten for b in h.findChildren(QPushButton) if b.objectName() == "drivers_systeem")
check(system_rows and not any(r.isVisibleTo(w) for r in system_rows) and toggle.text() == "Show system devices (3)",
      f"system devices are hidden behind 'Show system devices' ({toggle.text()})")
toggle.click()
check(all(r.isVisibleTo(w) for r in system_rows) and toggle.text() == "Hide system devices", "… and shown on a click")
toggle.click()

# Details of a device without a driver: what it means and what to try, and Copy details.
unknown_row = next(r for r in rows if r.apparaat.ids == "1234:5678")
unknown_row.geklikt.emit()
wait()
dialog = next((d for d in w.findChildren(sd.DetailsVenster) if d.isVisible()), None)
help_text = " ".join(x.text() for x in dialog.findChildren(QLabel)) if dialog else ""
check(dialog is not None and "Search the web for ‘Linux 1234:5678’" in help_text and "Install the BugOS update" in
      help_text and "fingerprint readers" in help_text, "details of a device without a driver: what to try")
if dialog is not None:
    dialog.kopieer.click()
    clip = QApplication.clipboard().text()
    check(clip.startswith("BugOS 2026.12.11 · Linux ") and "Device ID: 1234:5678" in clip and "Driver: none" in clip
          and dialog.kopieer.text() == "Copied", "Copy details: the BugOS and Linux version and the device's facts")
    dialog.close()
nv_row = next(r for r in rows if r.apparaat.ids == "10de:2484")
nv_row.geklikt.emit()
wait()
dialog = next((d for d in w.findChildren(sd.DetailsVenster) if d.isVisible()), None)
check(dialog is not None and any("The Nvidia driver is in BugOS for Nvidia" in x.text()
                                 for x in dialog.findChildren(QLabel)),
      "details of the Nvidia card without a driver: it points to BugOS for Nvidia")
if dialog is not None:
    dialog.close()

# Firmware: the rows, and Update calls fwupdmgr for that one device.
fw_rows = [r for h in w.lokaal_kaarten for r in h.findChildren(sd.Rij) if getattr(r, "firmware", None) is not None]
updates = [b for h in w.lokaal_kaarten for b in h.findChildren(QPushButton) if b.objectName() == "firmware_bijwerken"]
check([r.titel.text() for r in fw_rows] == ["System Firmware", "Samsung SSD 980 PRO 1TB", "Unifying Receiver"]
      and len(updates) == 2 and fw_rows[0].uitleg.text() == "Version 0.1.43 · new: 0.1.45",
      "firmware: three devices, two with 'Update' and the new version")
asked: list = []
bugos_shell.vraag_ja = lambda *a, **kw: (asked.append(a[1]), False)[1]
LOG.unlink(missing_ok=True)
updates[0].click()
check(asked == ["Update the firmware of System Firmware?"] and not any(c.startswith("update") for c in calls()),
      "Update firmware: asks first; No does nothing")
bugos_shell.vraag_ja = lambda *a, **kw: True
sd.beheer(w).firmware_bijwerken(sd.beheer(w).firmware.devices[0])
wait_for_checks()
check(f"update {SYSTEM_ID} --assume-yes --no-reboot-check --no-unreported-check --no-metadata-check" in calls(),
      f"Update firmware: 'fwupdmgr update <device id>' ({[c for c in calls() if c.startswith('update')]})")
check("Restart the computer to install it" in w.melding.tekst.text(),
      f"UEFI firmware: says a restart installs it ({w.melding.tekst.text()})")
check(calls()[-2:] == ["get-devices --json", "get-updates --json"], "after an update: the firmware list is read again")
# Closing the Store during a firmware update took 'Do not turn the computer off' away (B041): it waits now, as it does for
# an app that is being installed. The message also comes back when you look at another page.
(FW / "hold").touch()
sd.beheer(w).firmware_bijwerken(sd.beheer(w).firmware.devices[0])
wait()
w.lijst.kies("aanbevolen")
wait()
w.lijst.kies("_drivers")
wait()
check(w.melding.isVisibleTo(w) and "Updating the firmware of System Firmware" in w.melding.tekst.text(),
      f"during a firmware update: the message is on the other pages too ({w.melding.tekst.text()!r})")
check(not w.close() and w.isVisible() and "Do not turn the computer off" in w.melding.tekst.text()
      and w.melding.tekst.text().startswith("One moment: "),
      f"during a firmware update: closing the Store waits, and says why ({w.melding.tekst.text()!r})")
(FW / "hold").unlink()
wait_for_checks()
check(w.isVisible() and "Restart the computer to install it" in w.melding.tekst.text(),
      f"... and then says how it went ({w.melding.tekst.text()!r})")
(FW / "fail").touch()
sd.beheer(w).firmware_bijwerken(sd.beheer(w).firmware.devices[-1])
wait_for_checks()
check("Connect the computer to the charger first" in w.melding.tekst.text(),
      f"a failed update says why, in plain words ({w.melding.tekst.text()})")
(FW / "fail").unlink()

# The links: 'Go to Updates' opens Settings > Updates.
next(b for h in w.lokaal_kaarten for b in h.findChildren(QPushButton) if b.objectName() == "drivers_updates").click()
check(("bugos-settings", "updates") in started, "'Go to Updates' opens Settings > Updates")

# A computer where everything works: the summary says so, and the firmware updates come first.
os.environ["BUGOS_SYS"] = str(fake_sys("fine", with_problems=False))
w.toon()
wait()
texts = page_texts()
check("2 firmware updates available" in texts and "Every device has a working driver. 3 devices are turned off."
      in texts, "summary without problems: the firmware updates on top, every device has a driver")
(FW / "none").touch()
(FW / "os").write_text("bij\n")
next(b for h in w.lokaal_kaarten for b in h.findChildren(QPushButton) if b.objectName() == "drivers_opnieuw").click()
wait_for_checks()
texts = page_texts()
check("All drivers are working" in texts and "BugOS 2026.12.11 is up to date, and so are the drivers." in texts
      and "Firmware: everything is up to date." in texts, "Check again: all drivers working, BugOS and firmware up to date")
(FW / "dead").touch()
next(b for h in w.lokaal_kaarten for b in h.findChildren(QPushButton) if b.objectName() == "drivers_opnieuw").click()
wait_for_checks()
texts = page_texts()
check("The firmware service does not answer" in texts and "No firmware to update" not in texts
      and "Firmware: cannot be checked here." in texts, "Check again when fwupd does not answer: the page says so")
(FW / "dead").unlink()

# Narrow window (150 % on a small laptop): the page never scrolls sideways.
w.resize(760, 700)
w.toon()
wait(300)
check(w.scroll.horizontalScrollBar().maximum() <= 1, "narrow window: the Drivers page does not scroll sideways")

w.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{failures} failure(s)")
sys.exit(1 if failures else 0)
