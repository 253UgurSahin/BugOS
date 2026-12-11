#!/usr/bin/python3
"""Test of bugos_drivers (which graphics card, which driver) and the Store page Drivers.

A fake /sys (BUGOS_SYS) with an Nvidia, AMD or Intel card, and a small pci.ids (BUGOS_PCI_IDS). Nothing is
installed or switched for real.

    QT_QPA_PLATFORM=offscreen python3 tools/test_drivers.py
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
TMP = Path(tempfile.mkdtemp(prefix="bugos-drivers-test-"))
fouten = 0


def klopt(ok: bool, wat: str) -> None:
    global fouten
    print(("OK    " if ok else "FOUT  ") + wat)
    if not ok:
        fouten += 1


PCI_IDS = """# a few lines of the real pci.ids
1002  Advanced Micro Devices, Inc. [AMD/ATI]
\t73bf  Navi 21 [Radeon RX 6800/6800 XT / 6900 XT]
8086  Intel Corporation
\t46a6  Alder Lake-P GT2 [Iris Xe Graphics]
10de  NVIDIA Corporation
\t1c82  GP107 [GeForce GTX 1050 Ti]
\t2484  GA104 [GeForce RTX 3070]
\t\t1043 87b8  a subsystem line, never a device
"""


def nep_sys(naam: str, kaarten: list[tuple[str, str, str]], nvidia_versie: str = "") -> Path:
    """A fake /sys with these cards: (vendor id, device id, driver or '')."""
    root = TMP / naam
    drm = root / "class" / "drm"
    drm.mkdir(parents=True)
    for i, (vendor, device, driver) in enumerate(kaarten):
        apparaat = root / "devices" / "pci0000:00" / f"0000:0{i + 1}:00.0"
        apparaat.mkdir(parents=True)
        (apparaat / "class").write_text("0x030000\n")
        (apparaat / "vendor").write_text(vendor + "\n")
        (apparaat / "device").write_text(device + "\n")
        if driver:
            (root / "bus" / "pci" / "drivers" / driver).mkdir(parents=True, exist_ok=True)
            (apparaat / "driver").symlink_to(root / "bus" / "pci" / "drivers" / driver)
        kaart = drm / f"card{i}"
        kaart.mkdir()
        (kaart / "device").symlink_to(apparaat)
        (drm / f"card{i}-HDMI-A-1").mkdir()   # a connector: never a card
    if nvidia_versie:
        (root / "module" / "nvidia").mkdir(parents=True)
        (root / "module" / "nvidia" / "version").write_text(nvidia_versie + "\n")
    return root


ids = TMP / "pci.ids"
ids.write_text(PCI_IDS)
os.environ["BUGOS_PCI_IDS"] = str(ids)
import bugos_drivers as dr  # noqa: E402

# --- names from pci.ids
klopt(dr.pci_name("0x10de", "0x2484") == "GeForce RTX 3070" and dr.pci_name("0x8086", "0x46a6") == "Iris Xe Graphics"
      and dr.pci_name("0x10de", "0x9999") == "" and dr.pci_name("0x10de", "0x87b8") == "",
      "pci.ids: the name in [brackets]; unknown and subsystem lines give nothing")

# --- an Nvidia card on the normal BugOS, with nouveau: offer BugOS for Nvidia
os.environ["BUGOS_SYS"] = str(nep_sys("nv-main", [("0x10de", "0x2484", "nouveau")]))
kaarten = dr.graphics_cards()
klopt(len(kaarten) == 1 and kaarten[0].vendor == "nvidia" and kaarten[0].driver == "nouveau"
      and kaarten[0].full_name == "NVIDIA GeForce RTX 3070",
      f"one Nvidia card, connectors are not cards ({kaarten})")
a = dr.advice(kaarten, "main")
klopt([(x.state, x.target) for x in a] == [("switch", "nvidia")], "normal BugOS + Nvidia card: switch to BugOS for Nvidia")

# --- BugOS for Nvidia with the Nvidia driver: fine, and its version
os.environ["BUGOS_SYS"] = str(nep_sys("nv-nv", [("0x8086", "0x46a6", "i915"), ("0x10de", "0x2484", "nvidia")],
                                      "570.86.16"))
kaarten = dr.graphics_cards()
klopt([k.vendor for k in kaarten] == ["intel", "nvidia"] and dr.nvidia_version() == "570.86.16",
      "laptop with Intel and Nvidia: both cards, and the Nvidia driver version")
klopt([x.state for x in dr.advice(kaarten, "nvidia")] == ["ok", "ok"], "BugOS for Nvidia with the Nvidia driver: all fine")

# --- an old Nvidia card on BugOS for Nvidia: honest, no button
os.environ["BUGOS_SYS"] = str(nep_sys("nv-oud", [("0x10de", "0x1c82", "nouveau")]))
klopt([x.state for x in dr.advice(None, "nvidia")] == ["old"], "older Nvidia card on BugOS for Nvidia: 'old', no switch")

# --- BugOS for Nvidia without an Nvidia card: the normal BugOS fits better
os.environ["BUGOS_SYS"] = str(nep_sys("amd-nv", [("0x1002", "0x73bf", "amdgpu")]))
a = dr.advice(None, "nvidia")
klopt([(x.state, x.target) for x in a] == [("switch", "main")] and a[0].card.name.startswith("Radeon RX 6800"),
      "BugOS for Nvidia with only an AMD card: switch to the normal BugOS")
klopt([x.state for x in dr.advice(None, "main")] == ["ok"], "normal BugOS with AMD: fine")

# --- the variant from image-info.json
info = TMP / "image-info.json"
info.write_text(json.dumps({"naam": "BugOS", "variant": "nvidia", "versie": "44.20261211"}))
os.environ["BUGOS_IMAGE_INFO"] = str(info)
klopt(dr.image_variant() == "nvidia", "image-info.json: variant nvidia")
info.write_text("not json")
klopt(dr.image_variant() == "main", "broken image-info.json: the normal BugOS")

# --- the switch: same transport, registry and tag; never another image
status = {"deployments": [{"booted": False, "container-image-reference": "x"},
                          {"booted": True, "container-image-reference":
                           "ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest"}]}
klopt(dr.switch_command("nvidia", status) ==
      ["rpm-ostree", "rebase", "ostree-image-signed:docker://ghcr.io/253ugursahin/bugos-nvidia:latest"],
      "switch to Nvidia: the same signed source, bugos-nvidia")
klopt(dr.switch_reference("ostree-unverified-registry:ghcr.io/253ugursahin/bugos-nvidia:stable", "main")
      == "ostree-unverified-registry:ghcr.io/253ugursahin/bugos:stable", "switch back: same transport and tag")
klopt(dr.switch_reference("ostree-unverified-registry:ghcr.io/ublue-os/kinoite-main:latest", "nvidia") == ""
      and dr.switch_reference("", "nvidia") == "" and dr.switch_reference(
          "ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest", "kinoite") == "",
      "switch: never from another image, or to something unknown")

# --- no /sys/class/drm (a container): no cards, no crash
os.environ["BUGOS_SYS"] = str(TMP / "leeg")
klopt(dr.graphics_cards() == [] and dr.advice(None, "main") == [], "no /sys/class/drm: no cards")

# ============================================================================ the Store page ===
os.environ["BUGOS_SYS"] = str(TMP / "nv-main")
os.environ["BUGOS_IMAGE_INFO"] = str(TMP / "geen.json")
thuis = TMP / "thuis"
for m in (".config", ".local/share/applications", ".cache"):
    (thuis / m).mkdir(parents=True, exist_ok=True)
(TMP / "sys-share" / "applications").mkdir(parents=True, exist_ok=True)
os.environ.update({
    "HOME": str(thuis), "XDG_DATA_HOME": str(thuis / ".local/share"), "XDG_CONFIG_HOME": str(thuis / ".config"),
    "XDG_CACHE_HOME": str(thuis / ".cache"), "XDG_DATA_DIRS": str(TMP / "sys-share"),
    "BUGOS_APPSTREAM": str(TMP / "appstream"), "BUGOS_WINKEL_VOORBEELD": "1", "BUGOS_GEINSTALLEERD": "",
    "BUGOS_THEMA": "licht", "LC_ALL": "nl_NL.UTF-8", "LANG": "nl_NL.UTF-8",
})
kopie = TMP / "bugos-store"
kopie.write_text((ROOT / "system_files/usr/bin/bugos-store").read_text(encoding="utf-8")
                 .replace("/usr/lib/bugos/python", str(PY)), encoding="utf-8")
lader = importlib.machinery.SourceFileLoader("bugos_winkel_drivers", str(kopie))
spec = importlib.util.spec_from_loader("bugos_winkel_drivers", lader)
winkel = importlib.util.module_from_spec(spec)
sys.modules["bugos_winkel_drivers"] = winkel
lader.exec_module(winkel)
import bugos_shell  # noqa: E402
import bugos_ui  # noqa: E402
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-store", "bugos-store", ["bugos-store"])
winkel.start = lambda *a: True
w = winkel.Winkel(winkel.lees_catalogus(ROOT / "system_files/usr/share/bugos/store.json"))
w.show()


def wacht(ms: int = 150) -> None:
    lus = QEventLoop()
    QTimer.singleShot(ms, lus.quit)
    lus.exec()


rijen = {w.lijst.sleutel(i): i for i in range(w.lijst.count())}
w.lijst.setCurrentRow(rijen["_drivers"])
wacht()
teksten = [x.text() for h in w.lokaal_kaarten for x in h.findChildren(QLabel) if x.text()]
klopt(w.kop.text() == "Stuurprogramma's" and "NVIDIA GeForce RTX 3070" in teksten
      and any("BugOS voor Nvidia" in x for x in teksten) and any("gewone BugOS" in x for x in teksten),
      f"Store: the Drivers page names the card and what to do ({teksten})")
klopt(not w.onder.isVisibleTo(w), "Store: no 'search thousands of apps on Flathub' under the drivers")
knoppen = [k for h in w.lokaal_kaarten for k in h.findChildren(QPushButton) if k.text() == "Overstappen"]
klopt(len(knoppen) == 1, "Store: one 'Switch' button for the Nvidia card")

# Switch: asks first; No does nothing; Yes runs the command and says to restart.
gevraagd: list = []
bugos_shell.vraag_ja = lambda *a, **kw: (gevraagd.append(a[1]), False)[1]
import bugos_drivers  # noqa: E402,F811
bugos_drivers.switch_command = lambda doel, status=None: ["true"] if doel == "nvidia" else []
knoppen[0].click()
klopt(gevraagd == ["Overstappen naar BugOS voor Nvidia?"] and getattr(w, "_driver_proces", None) is None,
      f"Switch: asks first, No does nothing ({gevraagd})")
bugos_shell.vraag_ja = lambda *a, **kw: True
w.driver_overstappen("nvidia")
for _ in range(30):
    if getattr(w, "_driver_proces", None) is None:
        break
    wacht(100)
klopt("Start je computer opnieuw op" in w.melding.tekst.text(),
      "Switch, Yes: done, and it says to restart")
w.driver_overstappen("main")   # switch_command gives []: not a BugOS source
klopt("Overstappen kan hier niet" in w.melding.tekst.text(),
      "Switch without a BugOS update source: says it cannot")

w.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{fouten} fout(en)")
sys.exit(1 if fouten else 0)
