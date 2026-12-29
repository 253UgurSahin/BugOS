#!/usr/bin/env python3
"""The page VPN of Settings and bugos_vpn: read the list, add a file (WireGuard, OpenVPN), sign in, connect, remove. nmcli is a
stand-in that writes down what it was asked, so nothing of this computer changes."""

import fcntl
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="bugos-test-vpn-"))
os.environ.update(QT_QPA_PLATFORM="offscreen", LANG="en_US.UTF-8", LANGUAGE="", LC_ALL="", HOME=str(TMP), XDG_CONFIG_HOME=str(TMP / "config"),
                  BUGOS_NETWORK_LOG=str(TMP / "journal"), BUGOS_CATALOGUS=str(ROOT / "system_files/usr/share/bugos/store.json"),
                  PATH=f"{TMP / 'bin'}:{os.environ['PATH']}")
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
(TMP / "bin").mkdir()
STATE = TMP / "state.json"
LOCK = TMP / "state.lock"
NMCLI = TMP / "bin/nmcli"
NMCLI.write_text(f"""#!{sys.executable}
import fcntl, json, sys
from pathlib import Path
state = Path({str(STATE)!r})
lock = open({str(LOCK)!r}, "w")
fcntl.flock(lock, fcntl.LOCK_EX)     # (the page can run two at once: each call must stay in the list)
s = json.loads(state.read_text())
a = sys.argv[1:]
stdin = sys.stdin.read() if "edit" in a else ""
entry = {{"args": a, "stdin": stdin}}
if "import" in a:
    entry["file"] = Path(a[-1]).read_text()
s["calls"].append(entry)
state.write_text(json.dumps(s))
def esc(x):
    return x.replace(chr(92), chr(92) * 2).replace(":", chr(92) + ":")
if a[:1] == ["-t"] and "NAME,UUID,TYPE,ACTIVE,AUTOCONNECT" in a:
    for c in s["list"]:
        print(":".join(esc(x) for x in c))
elif "import" in a:
    if s.get("import_fails"):
        sys.exit("Error: failed to import: bad file")
    print("Connection 'x' (0b6f5a4e-0000-4000-8000-000000000009) successfully added.")
elif "vpn.secrets" in a:
    print(s.get("secrets", ""))
elif "up" in a and s.get("up_fails"):
    sys.stderr.write(s["up_fails"])
    sys.exit(4)
""", encoding="utf-8")
NMCLI.chmod(0o755)

import bugos_vpn as vpns  # noqa: E402

failed = 0


def check(ok, what: str) -> None:
    global failed
    failed += not ok
    print("OK   " if ok else "FAIL ", what)


def state(**changes) -> None:
    s = {"calls": [], "list": [], **changes}
    with open(LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        STATE.write_text(json.dumps(s))


def calls() -> list[dict]:
    with open(LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return json.loads(STATE.read_text())["calls"]


OFFICE = ["Office: main", "u-1", "vpn", "yes", "no"]
HOME = ["Home", "u-2", "wireguard", "no", "yes"]
state(list=[OFFICE, ["Wi-Fi", "u-3", "802-11-wireless", "yes", "yes"], HOME])
found = vpns.connections()
check([(v.uuid, v.name, v.active, v.kind, v.automatic) for v in found]
      == [("u-2", "Home", False, "wireguard", True), ("u-1", "Office: main", True, "vpn", False)],
      f"the list: only VPNs, by name, a ':' in a name stays ({found})")

wg = TMP / "My work VPN (Amsterdam).conf"
wg.write_text("[Interface]\nPrivateKey = abc=\nAddress = 10.0.0.2/32\n[Peer]\nPublicKey = def=\n")
ovpn = TMP / "office.ovpn"
ovpn.write_text("client\nremote vpn.example.com 1194\nauth-user-pass\n")
text = TMP / "notes.conf"
text.write_text("[General]\nname=x\n")
binary = TMP / "photo.ovpn"
binary.write_bytes(b"client\n\0\0")
check([vpns.file_kind(p) for p in (wg, ovpn, text, binary, TMP / "gone")] == ["wireguard", "openvpn", "", "", ""],
      "a file: WireGuard and OpenVPN are recognised by what is in them, anything else is not a VPN")
check(vpns.needs_login(ovpn) and not vpns.needs_login(wg), "OpenVPN: auth-user-pass asks for a user name and password")
ovpn2 = TMP / "own.ovpn"
ovpn2.write_text("client\nauth-user-pass login.txt\n")
check(not vpns.needs_login(ovpn2), "OpenVPN: a file that names its own sign-in file does not ask")

check(vpns.device_name("My work VPN (Amsterdam)", set()) == "My-work-VPN-Ams" and vpns.device_name("wg0", {"wg0"}) == "wg0-2"
      and vpns.device_name("çç", set()) and len(vpns.device_name("a" * 40, {"a" * 15})) <= 15,
      "WireGuard: the network device gets a name that the kernel takes, and that is free")
state()
uuid, wrong = vpns.add(wg)
c = calls()
imported = next(x for x in c if "import" in x["args"])
check(uuid.endswith("0009") and not wrong and Path(imported["args"][-1]).name == "My-work-VPN-Ams.conf"
      and "PrivateKey" in imported["file"] and not Path(imported["args"][-1]).exists(),
      f"WireGuard: imported under a device name, and the copy with the key is gone after that ({imported['args']})")
check(c[-1]["args"] == ["connection", "modify", "uuid", uuid, "connection.id", "My work VPN (Amsterdam)", "connection.autoconnect", "no"],
      f"WireGuard: it has the name of the file, and does not connect by itself ({c[-1]['args']})")
vpns.OPENVPN_PLUGINS = (TMP / "no-plugin",)
state()
check(vpns.add(ovpn) == ("", "openvpn") and not calls(), "OpenVPN: without its plugin nothing is tried")
vpns.OPENVPN_PLUGINS = (NMCLI,)
state(import_fails=True)
check(vpns.add(ovpn) == ("", "save") and "import of a openvpn file failed" in (TMP / "journal").read_text(),
      "OpenVPN: a file that NetworkManager refuses gives an error, and the journal has why")
check(vpns.add(text) == ("", "file"), "another file: 'not a VPN file'")

SECRET = r"p,a\ss word "
state(secrets="password=x")
ok = vpns.login("u-1", "me,too", SECRET)
c = calls()
check(ok and not any(SECRET.strip() in " ".join(x["args"]) or "a\\\\ss" in " ".join(x["args"]) for x in c),
      "signing in: the password is on no command line")
check(any(x["stdin"].startswith("set vpn.secrets password=p\\,a\\\\ss word\\ \nsave persistent\n") for x in c)
      and any("username=me\\,too" in x["args"] for x in c),
      f"signing in: a comma, a backslash and a space at the end are escaped for nmcli ({[x['stdin'] for x in c if x['stdin']]})")
state()
check(not vpns.login("u-1", "me", "a\nquit") and not calls() and not vpns.login("-x", "me", "a"),
      "signing in: a line break in a password never becomes a command of nmcli")
check(not vpns.login("u-1", "me", "pw"), "signing in: when NetworkManager did not keep the password it says so")

office = next(v for v in found if v.uuid == "u-1")
home = next(v for v in found if v.uuid == "u-2")
state()
check(vpns.connect(office, True) == "" and calls()[-1]["args"][-4:] == ["connection", "up", "uuid", "u-1"], "connecting")
state(up_fails="Error: Connection activation failed: No valid secrets")
check((vpns.connect(office, True), vpns.connect(home, True)) == ("login", "failed"),
      "connecting: a wrong password is told apart from another problem")

# ---- the page
import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

import bugos_ui  # noqa: E402

app = bugos_ui.maak_app("bugos-settings", "bugos-settings", ["test"])
from PySide6.QtCore import QThreadPool  # noqa: E402
from bugos_settings_onderdelen import is_beta  # noqa: E402

loader = importlib.machinery.SourceFileLoader("settings", str(ROOT / "system_files/usr/bin/bugos-settings"))
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("settings", loader))
loader.exec_module(mod)
import bugos_settings_vpn as page_module  # noqa: E402


def settle(rounds: int = 6) -> None:
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
        time.sleep(0.01)


state(list=[OFFICE, HOME])
win = mod.Instellingen("vpn")
win.show()
settle()
page = win.paginas["vpn"]
page.follow.timer.stop()
check(win.huidige() == "vpn" and [r.titel.text() for r in page.rows.values()] == ["Home", "Office: main"]
      and page.switches["u-1"].isChecked() and not page.switches["u-2"].isChecked() and is_beta("vpn"),
      "the page: every VPN with its switch, and the Beta label")
check(page.rows["u-2"].uitleg.text() == "Not connected · connects automatically" and page.switches["u-1"].accessibleName() == "Office: main",
      f"the page: the line says how it is ({page.rows['u-2'].uitleg.text()})")
check([i[1] for i in page.menu("u-2")] == ["Connect automatically", "Remove"] and [i[1] for i in page.menu("u-1")] == ["Change sign-in…", "Remove"],
      "the page: the menu of a VPN has what that kind can do")
state(list=[OFFICE, HOME], up_fails="Error: no secrets")
page.switches["u-2"].click()
settle()
check(page.melding.isVisibleTo(page) and "Home" in page.melding.tekst.text() and not page.switches["u-2"].isChecked()
      and page.switches["u-2"].isEnabled(), f"the page: it did not connect: the switch goes back, with a message ({page.melding.tekst.text()})")
state(list=[OFFICE, HOME])
asked = iter(["me", "secret"])
page_module.vraag_tekst = lambda *a, **k: next(asked)
page.add(str(ovpn))
_until = time.monotonic() + 20   # (it takes a few commands one after the other: on a busy computer longer than one settle())
while time.monotonic() < _until and not any("set vpn.secrets" in x["stdin"] for x in calls()):
    settle(1)
settle()
check(any("import" in x["args"] for x in calls()) and any("set vpn.secrets password=secret" in x["stdin"] for x in calls()),
      "the page: a file that needs a sign-in asks for it at once")
page_module.vraag_ja = lambda *a, **k: False
state(list=[OFFICE, HOME])
page.remove("u-1")
settle()
refused = [x for x in calls() if "delete" in x["args"]]
page_module.vraag_ja = lambda *a, **k: True
page.remove("u-1")
settle()
check(not refused and [x["args"] for x in calls() if "delete" in x["args"]] == [["connection", "delete", "uuid", "u-1"]],
      "the page: removing asks first")
state(list=[])
page.follow.now()
settle()
check(page.list.isHidden(), "the page: without a VPN there is only 'Add VPN'")
win.close()

print(f"{failed} failed" if failed else "all OK")
sys.exit(bool(failed))
