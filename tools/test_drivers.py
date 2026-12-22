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
import re
import shutil
import subprocess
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
klopt([x.state for x in dr.advice(None, "main")] == ["old"],
      "older Nvidia card on the normal BugOS: also 'old', no switch to a BugOS that cannot drive it (B040)")


def advised(device: str, driver: str = "nouveau") -> str:
    a = dr.advice([dr.GraphicsCard("nvidia", "", driver, "0000:01:00.0", "0x10de", device)], "main")[0]
    return f"{a.state} {a.target}".strip()


# Nvidia numbers its cards in order: the TITAN V (0x1d81) is the last kind that Nvidia's open driver does not know, the
# TITAN RTX (0x1e02) the first that it does (GTX 16 and RTX, from about 2018).
klopt([advised(x) for x in ("0x1287", "0x1b80", "0x1d81", "0x1e02", "0x1f08", "0x2484", "")]
      == ["old", "old", "old"] + ["switch nvidia"] * 4 and advised("0x1287", "") == "none",
      "which Nvidia cards get BugOS for Nvidia: from about 2018 (and one whose number cannot be read)")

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
# After the switch, until the restart: the other BugOS is the first deployment, and not the running one (B041).
SOURCE = "ostree-image-signed:docker://ghcr.io/253ugursahin/bugos"


def deployed(*sources: str) -> dict:
    """What rpm-ostree status says: these sources, in the order they start; the last one is running now."""
    return {"deployments": [{"booted": i == len(sources) - 1, "staged": i < len(sources) - 1,
                             "container-image-reference": s} for i, s in enumerate(sources)]}


klopt(dr.waiting_variant(deployed(f"{SOURCE}-nvidia:latest", f"{SOURCE}:latest")) == "nvidia"
      and dr.waiting_variant(deployed(f"{SOURCE}:latest", f"{SOURCE}-nvidia:latest")) == "main",
      "a switch that waits for a restart: which BugOS comes")
klopt([dr.waiting_variant(x) for x in (deployed(f"{SOURCE}:latest"), deployed(f"{SOURCE}:latest", f"{SOURCE}:latest"),
                                       deployed("docker://example.org/other:latest", f"{SOURCE}:latest"), {})] == [""] * 4,
      "an ordinary update that waits, nothing that waits, or another system: no switch")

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
from bugos_settings_onderdelen import BetaBadge  # noqa: E402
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
klopt(not [x.text() for x in w.scroll.widget().findChildren(QLabel) if x.isVisibleTo(w) and "Flathub" in x.text()],
      "Store: no 'search thousands of apps on Flathub' under the drivers")
knoppen = [k for h in w.lokaal_kaarten for k in h.findChildren(QPushButton) if k.text() == "Overstappen"]
klopt(len(knoppen) == 1, "Store: one 'Switch' button for the Nvidia card")

# Switch: asks first; No does nothing; Yes runs the command and says to restart.
gevraagd: list = []
bugos_shell.vraag_ja = lambda *a, **kw: (gevraagd.append(a[1]), False)[1]
import bugos_drivers  # noqa: E402,F811
real_switch_command = bugos_drivers.switch_command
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

# --- Secure Boot only lets the Nvidia driver in when the computer has its key (B037): added in the Store, confirmed on a
# blue screen at the next start, as the installer does.
HELPER = ROOT / "system_files" / "usr" / "libexec" / "bugos-nvidia-key"
KEY = TMP / "key.der"
KEY.write_bytes(bytes(range(256)) * 5)
dr.NVIDIA_KEY = str(KEY)
SHIM_VAR, EFI_VAR = "605dab50-e046-4300-abb6-3dd810dd8b23", "8be4df61-93ca-11d2-aa0d-00e098032b8c"
EFIVARS = nep_sys("nv-sb", [("0x10de", "0x2484", "nouveau")]) / "firmware" / "efi" / "efivars"
EFIVARS.mkdir(parents=True)
SECURE_BOOT, KEYS, REQUEST = (EFIVARS / f"SecureBoot-{EFI_VAR}", EFIVARS / f"MokListRT-{SHIM_VAR}",
                              EFIVARS / f"MokNew-{SHIM_VAR}")
os.environ["BUGOS_SYS"] = str(TMP / "nv-sb")
SECURE_BOOT.write_bytes(b"\x06\0\0\0\x01")
KEYS.write_bytes(b"\x06\0\0\0" + b"Fedora's own key")
states = [dr.key_state()]
REQUEST.touch()   # what 'mokutil --import' leaves behind; only root can read it until the next start
states.append(dr.key_state())
KEYS.write_bytes(b"\x06\0\0\0" + b"Fedora's own key" + KEY.read_bytes() + b"another key")
states.append(dr.key_state())
REQUEST.unlink()
KEYS.write_bytes(b"\x06\0\0\0" + b"Fedora's own key")
SECURE_BOOT.write_bytes(b"\x06\0\0\0\0")
states.append(dr.key_state())
os.environ["BUGOS_SYS"] = str(TMP / "nv-main")   # no UEFI at all
states.append(dr.key_state())
klopt(states == ["add", "confirm", "", "", ""],
      f"the driver's key: to add, to confirm at the next start, there already, Secure Boot off, no UEFI ({states})")
# Secure Boot is off now, and the Nvidia driver runs without its key: the key comes first, or turning on Secure Boot stops
# the driver. Settings > Ready for anti-cheat? asks this (B388).
RUNS = nep_sys("nv-runs", [("0x10de", "0x2484", "nvidia")])
(RUNS / "firmware" / "efi").mkdir(parents=True)
(RUNS / "firmware" / "efi" / "efivars").symlink_to(EFIVARS)
first = [dr.running_driver_key(RUNS)]
REQUEST.touch()
first.append(dr.running_driver_key(RUNS))
KEYS.write_bytes(b"\x06\0\0\0" + b"Fedora's own key" + KEY.read_bytes())
first.append(dr.running_driver_key(RUNS))
REQUEST.unlink()
KEYS.write_bytes(b"\x06\0\0\0" + b"Fedora's own key")
first.append(dr.running_driver_key(TMP / "nv-sb"))   # the open driver: Secure Boot has nothing against it
klopt(first == ["add", "confirm", "there", ""],
      f"the key before Secure Boot goes on: to add, to confirm, there already, not Nvidia's driver ({first})")
SECURE_BOOT.write_bytes(b"\x06\0\0\0\x01")
os.environ["BUGOS_SYS"] = str(TMP / "nv-sb")
_refused = [x.state for x in dr.advice(None, "nvidia")]
SECURE_BOOT.write_bytes(b"\x06\0\0\0\0")
klopt((_refused, [x.state for x in dr.advice(None, "nvidia")]) == (["key"], ["none"]),
      f"BugOS for Nvidia, and Secure Boot refuses the driver: an RTX 3070 is not called an older card ({_refused})")

# The helper that asks the firmware, as root: one fixed key, checked first; nothing from outside reaches mokutil.
helper_text = HELPER.read_text(encoding="utf-8") if HELPER.is_file() else ""
installer = (ROOT / "iso_live" / "src" / "build.sh").read_text(encoding="utf-8")
pinned = re.findall(r"^KEY_SHA256=([0-9a-f]{64})$", helper_text, re.M)
klopt(pinned == re.findall(r"^ *SB_SHA256=([0-9a-f]{64})$", installer, re.M) and len(pinned) == 1
      and "\nKEY=/etc/pki/akmods/certs/akmods-ublue.der\n" in helper_text and os.access(HELPER, os.X_OK),
      f"bugos-nvidia-key adds the same key as the installer ({pinned})")
tools_dir = TMP / "key-bin"
tools_dir.mkdir()
(tools_dir / "mokutil").write_text(f"""#!/usr/bin/bash
echo "mokutil $*$([ "$1" = --import ] && printf ' <'; [ "$1" = --import ] && tr '\\n' '/')" >> "{TMP}/mokutil.log"
[ "$1" = --import ] && [ -e "{TMP}/mokutil-fails" ] && {{ echo "Failed to enroll new keys" >&2; exit 255; }}
exit 0
""")
(tools_dir / "logger").write_text(f"""#!/usr/bin/bash\necho "$*" >> "{TMP}/journal"\n""")
for program in tools_dir.iterdir():
    program.chmod(0o755)
test_helper = TMP / "bugos-nvidia-key"
import hashlib  # noqa: E402

test_helper.write_text(re.sub(r"^KEY_SHA256=.*$", f"KEY_SHA256={hashlib.sha256(KEY.read_bytes()).hexdigest()}",
                              re.sub(r"^KEY=.*$", f"KEY={KEY}", helper_text, flags=re.M), flags=re.M))


def run_helper(*args: str) -> tuple[int, list[str]]:
    (TMP / "mokutil.log").write_text("")
    r = subprocess.run(["bash", str(test_helper), *args], capture_output=True, text=True, timeout=20,
                       env={**os.environ, "PATH": f"{tools_dir}:{os.environ['PATH']}"})
    return r.returncode, (TMP / "mokutil.log").read_text().splitlines()


said = run_helper()
klopt(said == (0, ["mokutil --timeout -1", f"mokutil --import {KEY} <bugos/bugos/"]),
      f"bugos-nvidia-key: the blue screen waits for you, and the password there is 'bugos' ({said})")
klopt(run_helper("/tmp/another.der") == (2, []) and run_helper("") == (2, []),
      "bugos-nvidia-key: an argument is refused, and mokutil is not called")
(TMP / "mokutil-fails").touch()
said = run_helper()
klopt(said[0] == 1 and "Failed to enroll new keys" in (TMP / "journal").read_text(),
      f"bugos-nvidia-key: mokutil fails: exit 1, and why is in the journal ({said[0]})")
(TMP / "mokutil-fails").unlink()
good, KEY_BYTES = KEY.read_bytes(), KEY.read_bytes() + b"x"
KEY.write_bytes(KEY_BYTES)
changed = run_helper()
KEY.unlink()
missing = run_helper()
KEY.write_bytes(good)
klopt(changed == (1, []) and missing == (1, []), f"bugos-nvidia-key: another key, or none: refused ({changed}, {missing})")
policy = (ROOT / "system_files/usr/share/polkit-1/actions/org.bugos.drivers.policy")
policy_text = policy.read_text(encoding="utf-8") if policy.is_file() else ""
klopt(policy_text.count("<action id=") == 1 and policy_text.count(">auth_admin<") == 3
      and ">/usr/libexec/bugos-nvidia-key</annotate>" in policy_text,
      "polkit: adding the key always asks for an administrator's password")

# --- The switch takes minutes (B041): what it does stays in view, the Store does not close under it, and afterwards it
# says what went wrong, or that a restart is needed. A fake rpm-ostree whose 'rebase' ends when the test says so.
fake = TMP / "fake-bin"
fake.mkdir()
(fake / "rpm-ostree").write_text(f"""#!/usr/bin/bash
if [ "$1" = status ]; then cat "{TMP}/status.json"; exit; fi
until [ -e "{TMP}/rebase-ends" ]; do sleep 0.05; done
cat "{TMP}/rebase-says" >&2
if [ "$(cat "{TMP}/rebase-ends")" = 0 ]; then cp "{TMP}/status-after.json" "{TMP}/status.json"; fi
exit "$(cat "{TMP}/rebase-ends")"
""")
(fake / "nmcli").write_text(f"""#!/usr/bin/bash\ncat "{TMP}/network"\n""")
for program in fake.iterdir():
    program.chmod(0o755)
os.environ["PATH"] = f"{fake}:{os.environ['PATH']}"
(TMP / "status.json").write_text(json.dumps(deployed(f"{SOURCE}:latest")))
(TMP / "status-after.json").write_text(json.dumps(deployed(f"{SOURCE}-nvidia:latest", f"{SOURCE}:latest")))
bugos_drivers.switch_command = real_switch_command
w._drivers_beheer = None   # nothing waits for a restart (the switch above did)


def driver_buttons() -> list[str]:
    return [k.text() for h in w.lokaal_kaarten for k in h.findChildren(QPushButton)
            if k.text() in ("Overstappen", "Bezig…", "Opnieuw opstarten")]


def banner() -> str:
    return w.melding.tekst.text() if w.melding.isVisibleTo(w) else ""


def switch(ends: str, says: str, network: str = "full") -> str:
    """Click Switch and let rpm-ostree end like this; gives the message that is on screen afterwards."""
    (TMP / "rebase-ends").unlink(missing_ok=True)
    (TMP / "rebase-says").write_text(says)
    (TMP / "network").write_text(network + "\n")
    w.lijst.kies("aanbevolen")
    w.lijst.kies("_drivers")
    wacht(200)
    next(k for h in w.lokaal_kaarten for k in h.findChildren(QPushButton) if k.text() == "Overstappen").click()
    wacht(200)
    (TMP / "rebase-ends").write_text(ends)
    for _ in range(50):
        if w._driver_proces is None:
            break
        wacht(100)
    wacht(400)   # NetworkManager is asked in the background
    return banner()


(TMP / "rebase-ends").unlink(missing_ok=True)
(TMP / "rebase-says").write_text("")
w.lijst.kies("aanbevolen")
w.lijst.kies("_drivers")
wacht(200)
next(k for h in w.lokaal_kaarten for k in h.findChildren(QPushButton) if k.text() == "Overstappen").click()
wacht(200)
shown = [banner()]
w.lijst.kies("aanbevolen")
wacht(100)
shown.append(banner())
klopt(all("BugOS voor Nvidia wordt opgehaald" in x for x in shown),
      f"while it downloads: the message is there, on the other pages too ({shown})")
w.lijst.kies("_drivers")
wacht(100)
klopt(driver_buttons() == ["Bezig…"] and not w.close() and w.isVisible() and banner().startswith("Even wachten: "),
      f"while it downloads: closing the Store waits, and says why ({banner()!r})")
(TMP / "rebase-ends").write_text("1")
for _ in range(50):
    if w._driver_proces is None:
        break
    wacht(100)
wacht(400)
klopt(w.isVisible() and "lukte niet" in banner(), f"it failed after you wanted to close: the Store is still open and says so ({banner()!r})")
said = switch("1", "error: remote error: Get \"https://ghcr.io/v2/\": dial tcp: lookup ghcr.io: no such host", "none")
klopt("niet online" in said, f"no internet: that is what it says ({said!r})")
said = switch("1", "error: Importing: Writing content object: min-free-space-percent '3%' would be exceeded, at least 4.1 kB "
              "requested")
klopt("je computer is vol" in said, f"too little free space: that is what it says ({said!r})")
said = switch("1", "error: Transaction in progress: upgrade")
klopt("Er loopt al een update" in said, f"BugOS is updating itself: that is what it says ({said!r})")
said = switch("1", "error: rpmostreed OS operation Rebase not allowed for user")
klopt("geen toestemming" in said, f"Cancel in the password window: no error ({said!r})")
# rpm-ostree that does not start at all gives no 'finished': the Store would then wait for ever.
bugos_drivers.switch_command = lambda doel, status=None: [str(TMP / "not-there")]
w.driver_overstappen("nvidia")
wacht(200)
klopt(w._driver_proces is None and "lukte niet" in banner(), f"rpm-ostree does not start: it says so and goes on ({banner()!r})")
bugos_drivers.switch_command = real_switch_command

said = switch("0", "Staging deployment...done")
klopt("staat klaar" in said and driver_buttons() == ["Opnieuw opstarten"],
      f"it worked: a restart is needed, and the card has 'Restart' instead of 'Switch' ({said!r}, {driver_buttons()})")
w._drivers_beheer = None   # as in a Store that you open later, before the restart
w.lijst.kies("aanbevolen")
w.lijst.kies("_drivers")
wacht(600)
texts = [x.text() for h in w.lokaal_kaarten for x in h.findChildren(QLabel) if x.text()]
klopt(driver_buttons() == ["Opnieuw opstarten"] and any("BugOS voor Nvidia staat klaar" in x for x in texts),
      f"the Store opened again before the restart: still 'Restart' ({driver_buttons()})")
import bugos_settings_systeem  # noqa: E402

asked_restart: list = []
bugos_settings_systeem.start = lambda *a: asked_restart.append(a) or True
next(k for h in w.lokaal_kaarten for k in h.findChildren(QPushButton) if k.text() == "Opnieuw opstarten").click()
klopt(len(asked_restart) == 1 and "org.kde.LogoutPrompt.promptReboot" in asked_restart[0],
      f"Restart asks like the start menu does ({asked_restart})")

(TMP / "status.json").write_text(json.dumps(deployed(f"{SOURCE}:latest")))   # undone in Settings > Updates
w.lijst.kies("aanbevolen")
w.lijst.kies("_drivers")
wacht(600)
klopt(driver_buttons() == ["Overstappen"], f"the switch was undone before the restart: 'Switch' again ({driver_buttons()})")
# With Secure Boot on, the Switch adds the key of the driver too, and says what to do on the blue screen (B037).
betas: dict[str, list[str]] = {}   # what the row says -> its Beta badges


def driver_row() -> tuple[str, list[str]]:
    """The text and the buttons of the graphics card on the Drivers page, as it is built now."""
    w.lijst.kies("aanbevolen")
    w.lijst.kies("_drivers")
    wacht(400)
    rij = next(r for h in w.lokaal_kaarten for r in h.findChildren(bugos_ui.Rij)
               if getattr(r, "apparaat", None) is not None and r.apparaat.group == "graphics")
    betas[rij.uitleg.text()] = [b.text() for b in rij.findChildren(BetaBadge) if b.isVisibleTo(rij)]
    return rij.uitleg.text(), [k.text() for k in rij.findChildren(QPushButton)]


def key_click(answer: str) -> str:
    """Click 'Add key'; the root helper (fake: no pkexec here) ends like this. The message afterwards."""
    (TMP / "key-ends").write_text(answer)
    driver_row()
    next(k for h in w.lokaal_kaarten for k in h.findChildren(QPushButton) if k.text() == "Sleutel toevoegen").click()
    for _ in range(50):
        if w._driver_proces is None:
            break
        wacht(100)
    return banner()


(fake / "bugos-nvidia-key").write_text(f"""#!/usr/bin/bash
[ "$(cat "{TMP}/key-ends")" = 0 ] && touch "{REQUEST}"
exit "$(cat "{TMP}/key-ends")"
""")
(fake / "bugos-nvidia-key").chmod(0o755)
real_key_command, bugos_drivers.KEY_COMMAND = bugos_drivers.KEY_COMMAND, [str(fake / "bugos-nvidia-key")]
klopt(real_key_command == ["pkexec", "/usr/libexec/bugos-nvidia-key"], f"the Store asks through pkexec ({real_key_command})")
SECURE_BOOT.write_bytes(b"\x06\0\0\0\x01")
os.environ["BUGOS_SYS"] = str(TMP / "nv-sb")
questions: list = []
bugos_shell.vraag_ja = lambda *a, **kw: questions.append(a[1:]) or True
asked_restart.clear()
w._drivers_beheer = None
(TMP / "key-ends").write_text("0")
switch("0", "Staging deployment...done")
klopt(len(questions) == 2 and "Secure Boot" in questions[0][1] and "blauw scherm" in questions[0][1],
      f"Switch with Secure Boot on: the question says that there is a key to add ({questions[0]})")
klopt(all(x in questions[1][1] for x in ("blauw scherm", "MOK Manager", "Enroll MOK", "Continue", "Yes", "bugos", "Reboot"))
      and len(asked_restart) == 1,
      f"... after the download the key is added, with the steps on the blue screen, and 'Restart now' ({questions[1]})")
text, buttons = driver_row()
klopt("staat klaar" in text and "Enroll MOK" in text and buttons == ["Opnieuw opstarten"],
      f"... and the card keeps the steps until the restart ({text!r}, {buttons})")
REQUEST.unlink()
text, buttons = driver_row()
klopt("Secure Boot" in text and buttons == ["Sleutel toevoegen"],
      f"BugOS for Nvidia waits, but the key was not added: the card has 'Add key' ({text!r}, {buttons})")
said = key_click("126")
klopt("niet toegevoegd" in said and driver_row()[1] == ["Sleutel toevoegen"], f"Cancel: said so, and you can try again ({said!r})")
said = key_click("1")
klopt("kon niet worden toegevoegd" in said and "Secure Boot uit in het BIOS" in said,
      f"it cannot be added: what you can do instead ({said!r})")

# Already on BugOS for Nvidia, and the kernel refuses the driver: 'Continue boot' on the blue screen, or Secure Boot
# turned on later. The same button helps there.
(TMP / "geen.json").write_text(json.dumps({"variant": "nvidia"}))
(TMP / "status.json").write_text(json.dumps(deployed(f"{SOURCE}-nvidia:latest")))
text, buttons = driver_row()
klopt("Secure Boot" in text and buttons == ["Sleutel toevoegen"],
      f"BugOS for Nvidia without its driver: Secure Boot is why, with 'Add key' ({text!r}, {buttons})")
key_click("0")
text, buttons = driver_row()
klopt("Enroll MOK" in text and buttons == ["Opnieuw opstarten"], f"... added: the steps, and 'Restart' ({text!r}, {buttons})")
REQUEST.unlink()
(TMP / "geen.json").unlink()
(TMP / "status.json").write_text(json.dumps(deployed(f"{SOURCE}:latest")))
# Beta until the owner has seen the blue screen work: on the row that wants the key or gives the steps, nowhere else.
about_key = {text: badges for text, badges in betas.items() if "Secure Boot" in text or "Enroll MOK" in text}
text, buttons = driver_row()
klopt(len(about_key) == 3 and all(badges == ["Bèta"] for badges in about_key.values())
      and buttons == ["Overstappen"] and betas[text] == [],
      f"the row about the key says 'Beta', the row with 'Switch' does not ({[*about_key.values(), betas[text]]})")

# An older Nvidia card on the normal BugOS: what the page says is true, and nothing to download (B040).
os.environ["BUGOS_SYS"] = str(TMP / "nv-oud")
w.toon()
wacht()
texts = [x.text() for h in w.lokaal_kaarten for x in h.findChildren(QLabel) if x.text()]
klopt("NVIDIA GeForce GTX 1050 Ti" in texts and any(x.startswith("Een oudere Nvidia-kaart: ") for x in texts)
      and driver_buttons() == [], f"an older Nvidia card: said so, and no 'Switch' ({driver_buttons()})")
import bugos_devices  # noqa: E402
import bugos_store_drivers  # noqa: E402


def help_without_driver(device: str) -> str:
    return bugos_store_drivers.no_driver_help(bugos_devices.Device(
        "graphics", "card", "no_driver", vendor_id="0x10de", device_id=device, bus="pci"), "main")


klopt("kies Overstappen" in help_without_driver("0x2484") and "Overstappen" not in help_without_driver("0x1c82")
      and "Nvidia" not in help_without_driver("0x1c82"),
      "details of an Nvidia card without a driver: only a card from about 2018 is sent to 'Switch'")
klopt(w.close() and not w.isVisible(), "nothing is running any more: the Store closes")
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{fouten} fout(en)")
sys.exit(1 if fouten else 0)
