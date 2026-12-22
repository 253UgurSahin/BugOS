#!/usr/bin/env python3
"""Test of Settings > Account and privacy > Firewall: the backend (bugos_firewall), the root helper
(/usr/libexec/bugos-firewall-root) and the page (bugos_settings_firewall), against fake firewall-cmd, ss, nmcli, pkexec,
systemctl and journalctl on PATH and a fake /usr/lib/firewalld.

What we check:
  - parsing: firewall-cmd --get-active-zones and --info-zone (rich rules too), ss -tulpnH (loopback, IPv6, no owner),
    nmcli -t (an escaped ':' in a name), /proc/<pid>/cgroup -> systemd unit;
  - default vs added: a rule in the shipped zone file is Default, anything else the zone allows now is Added;
  - which zone each NetworkManager connection uses (the Android bridge is no connection);
  - listener -> reachability: allowed by a port or service of the zone, blocked, local only, firewall off, ACCEPT;
  - the helper: every bad zone, service, port or action is refused (exit 2) before anything runs, a shipped rule is
    refused (exit 3), an added rule goes (permanent and now), Restore defaults turns firewalld on, backs up, resets the
    default zone, loads every changed zone's and policy's defaults, deletes custom ones (and their connections go back
    to the default zone), removes direct.xml, keeps the Android bridge in 'trusted', reloads, and logs every step;
  - the page: on, off, no firewalld; Remove and Restore defaults through pkexec, with a short toast (errors in the
    error style, nothing when the password dialog is closed); Details from the journal; the Privacy page's Firewall
    row opens the page; sample mode (BUGOS_INSTELLINGEN_VOORBEELD=1).

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_firewall.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
HELPER = ROOT / "system_files/usr/libexec/bugos-firewall-root"
TMP = Path(tempfile.mkdtemp(prefix="bugos-firewall-test-"))
BIN = TMP / "bin"
LIB = TMP / "lib/firewalld"
STATE = TMP / "state.json"
CALLS = TMP / "calls.log"
LOG = TMP / "journal.log"
for d in (BIN, LIB / "zones", LIB / "services", LIB / "policies", TMP / "home/.config"):
    d.mkdir(parents=True, exist_ok=True)
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.update(HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "home/.config"), LC_ALL="en_US.UTF-8",
                  LANGUAGE="en", BUGOS_FIREWALLD_LIB=str(LIB), BUGOS_FIREWALL_LOG=str(LOG),
                  FAKE_STATE=str(STATE), FAKE_CALLS=str(CALLS), FAKE_LIB=str(LIB),
                  XDG_DATA_DIRS=str(TMP / "share"), XDG_DATA_HOME=str(TMP / "home/.local/share"),
                  PATH=f"{BIN}:{os.environ.get('PATH', '/usr/bin:/bin')}")
sys.path.insert(0, str(PY))

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ------------------------------------------------------------------------------- firewalld as Fedora ships it ---
ZONE = '<?xml version="1.0" encoding="utf-8"?>\n<zone{target}>\n  <short>{short}</short>\n{body}</zone>\n'
(LIB / "zones/FedoraWorkstation.xml").write_text(ZONE.format(target="", short="Fedora Workstation", body=(
    '  <service name="dhcpv6-client"/>\n  <service name="ssh"/>\n  <service name="samba-client"/>\n'
    '  <port protocol="udp" port="1025-65535"/>\n  <port protocol="tcp" port="1025-65535"/>\n  <forward/>\n')))
(LIB / "zones/public.xml").write_text(ZONE.format(target="", short="Public", body=(
    '  <service name="ssh"/>\n  <service name="dhcpv6-client"/>\n')))
(LIB / "zones/trusted.xml").write_text(ZONE.format(target=' target="ACCEPT"', short="Trusted", body="  <forward/>\n"))
(LIB / "zones/drop.xml").write_text(ZONE.format(target=' target="DROP"', short="Drop", body=""))
(LIB / "policies/allow-host-ipv6.xml").write_text('<?xml version="1.0"?>\n<policy target="CONTINUE"/>\n')
SERVICE = '<?xml version="1.0" encoding="utf-8"?>\n<service>\n  <short>{short}</short>\n{body}</service>\n'
for name, short, body in (
        ("ssh", "SSH", '  <port protocol="tcp" port="22"/>\n'),
        ("dhcpv6-client", "DHCPv6 Client", '  <port protocol="udp" port="546"/>\n'),
        ("samba-client", "Samba Client", '  <include service="netbios-ns"/>\n  <port protocol="udp" port="138"/>\n'),
        ("netbios-ns", "NetBIOS NS", '  <port protocol="udp" port="137"/>\n'),
        ("kdeconnect", "KDE Connect", '  <port port="1714-1764" protocol="tcp"/>\n'
                                      '  <port port="1714-1764" protocol="udp"/>\n'),
        ("mdns", "Multicast DNS (mDNS)", '  <port protocol="udp" port="5353"/>\n')):
    (LIB / f"services/{name}.xml").write_text(SERVICE.format(short=short, body=body))
# BugOS's own service for Phone Link, as the image ships it
shutil.copy(ROOT / "system_files/usr/lib/firewalld/services/bugos-phone-link.xml", LIB / "services")

# ----------------------------------------------------------------------------------------------- fake tools ---
FAKE_FIREWALL_CMD = r'''#!/usr/bin/env python3
import json, os, sys, xml.etree.ElementTree as ET
args = sys.argv[1:]
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write("firewall-cmd " + " ".join(args) + "\n")
st = json.load(open(os.environ["FAKE_STATE"]))
def save():
    json.dump(st, open(os.environ["FAKE_STATE"], "w"))
def shipped(z):
    r = ET.parse(os.path.join(os.environ["FAKE_LIB"], "zones", z + ".xml")).getroot()
    return {"target": r.get("target", "default"), "services": [s.get("name") for s in r.findall("service")],
            "ports": [p.get("port") + "/" + p.get("protocol") for p in r.findall("port")], "interfaces": []}
if args == ["--state"]:
    if st.get("standard_account") and st["running"]:   # a D-Bus property: firewalld's polkit wants an administrator
        with open(os.environ["FAKE_CALLS"], "a") as f:
            f.write("PASSWORD QUESTION\n")
        print("Authorization failed.", file=sys.stderr); sys.exit(253)
    print("running" if st["running"] else "not running")
    sys.exit(0 if st["running"] else 252)
if not st["running"] and "--permanent" not in args:
    if st.get("slow_when_off"):   # the real one waits ten seconds for a firewalld that is off
        with open(os.environ["FAKE_CALLS"], "a") as f:
            f.write("TEN SECONDS\n")
    print("FirewallD is not running", file=sys.stderr); sys.exit(252)
perm = "--permanent" in args
args = [a for a in args if a != "--permanent"]
zones = st["permanent"] if perm else st["runtime"]
opt = dict(a[2:].split("=", 1) for a in args if "=" in a)
flags = [a[2:] for a in args if "=" not in a]
zone = opt.get("zone")
if flags == ["get-default-zone"]:
    print(st["default"])
elif "set-default-zone" in opt:
    st["default"] = opt["set-default-zone"]; save(); print("success")
elif flags == ["get-active-zones"]:
    for z, d in st["runtime"].items():
        if d.get("interfaces") or d.get("sources"):
            print(z + (" (default)" if z == st["default"] else ""))
        for k in ("interfaces", "sources"):
            if d.get(k):
                print("  " + k + ": " + " ".join(d[k]))
elif flags == ["get-zones"]:
    print(" ".join(zones))
elif "info-zone" in opt:
    z = opt["info-zone"]
    if z not in zones:
        print("Error: INVALID_ZONE: " + z, file=sys.stderr); sys.exit(112)
    d = zones[z]
    print(z + (" (default)" if z == st["default"] else ""))
    print("  target: " + d.get("target", "default"))
    print("  icmp-block-inversion: no")
    print("  interfaces: " + " ".join(d.get("interfaces", [])))
    print("  sources: ")
    print("  services: " + " ".join(d.get("services", [])))
    print("  ports: " + " ".join(d.get("ports", [])))
    print("  protocols: ")
    print("  forward: yes")
    print("  rich rules: ")
    for r in d.get("rich", []):
        print("\t" + r)
elif "info-service" in opt:
    print(opt["info-service"]); print("  ports: 9999/tcp"); print("  includes: ")
elif any(k in opt for k in ("remove-service", "remove-port", "query-service", "query-port", "query-interface",
                            "add-interface", "add-service")):
    (k, v), = [(k, v) for k, v in opt.items() if k != "zone"]
    action, what = k.split("-", 1)
    key = {"service": "services", "port": "ports", "interface": "interfaces"}[what]
    items = zones.setdefault(zone, {}).setdefault(key, [])
    if action == "query":
        print("yes" if v in items else "no"); sys.exit(0 if v in items else 1)
    if action == "remove" and v in items:
        items.remove(v)
    if action == "add" and v not in items:
        items.append(v)
    save(); print("success")
elif "load-zone-defaults" in opt:
    st["permanent"][opt["load-zone-defaults"]] = shipped(opt["load-zone-defaults"]); save(); print("success")
elif "delete-zone" in opt:
    st["permanent"].pop(opt["delete-zone"], None); save(); print("success")
elif "load-policy-defaults" in opt or "delete-policy" in opt:
    print("success")
elif flags == ["reload"]:
    st["runtime"] = json.loads(json.dumps(st["permanent"]))
    for z, ifs in st.get("nm_interfaces", {}).items():
        st["runtime"].setdefault(z, {}).setdefault("interfaces", []).extend(ifs)
    save(); print("success")
else:
    print("fake firewall-cmd: unknown " + " ".join(sys.argv[1:]), file=sys.stderr); sys.exit(2)
'''
FAKE_TOOL = r'''#!/usr/bin/env python3
import json, os, sys
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write(name + " " + " ".join(args) + "\n")
st = json.load(open(os.environ["FAKE_STATE"]))
def save():
    json.dump(st, open(os.environ["FAKE_STATE"], "w"))
if name == "ss":
    sys.stdout.write(st.get("ss", ""))
elif name == "nmcli":
    if args[:3] == ["-t", "-f", "NAME,TYPE,DEVICE"]:
        sys.stdout.write(st.get("nmcli", ""))
    elif args[:2] == ["-g", "UUID"]:
        print("\n".join(st.get("nm_zones", {})))
    elif args[:2] == ["-g", "connection.zone"]:
        print(st.get("nm_zones", {}).get(args[-1], ""))
    elif args[:2] == ["connection", "modify"]:
        st["nm_zones"][args[2]] = args[4]; save()
elif name == "systemctl":
    if args[:2] == ["enable", "--now"]:
        st["running"] = True; save()
    elif args[:3] == ["show", "-p", "Description"]:
        print({"sshd.service": "OpenSSH server daemon"}.get(args[-1], ""))
elif name == "pkexec":
    code = st.get("pkexec_code", 0)
    if args[1:] == ["listeners"]:
        if "listeners" not in st:
            sys.exit(127)
        print(json.dumps(st["listeners"]))
    sys.exit(code)
elif name == "busctl":
    if args[-3:] == ["NameHasOwner", "s", "org.fedoraproject.FirewallD1"]:
        print("b", "true" if st["running"] else "false")
elif name == "journalctl":
    for stamp, msg in st.get("journal", []):
        print(json.dumps({"__REALTIME_TIMESTAMP": str(stamp * 1000000), "MESSAGE": msg}))
'''
(BIN / "firewall-cmd").write_text(FAKE_FIREWALL_CMD)
for tool in ("ss", "nmcli", "systemctl", "pkexec", "journalctl", "busctl"):
    (BIN / tool).write_text(FAKE_TOOL)
for p in BIN.iterdir():
    p.chmod(0o755)

SS = """\
tcp   LISTEN 0      4096         0.0.0.0:27036      0.0.0.0:*    users:(("steam",pid=4120,fd=40))
udp   UNCONN 0      0            0.0.0.0:27036      0.0.0.0:*    users:(("steam",pid=4120,fd=41))
tcp   LISTEN 0      4096       127.0.0.1:57343      0.0.0.0:*    users:(("steam",pid=4120,fd=45))
tcp   LISTEN 0      4096           [::1]:631           [::]:*
tcp   LISTEN 0      4096 [::ffff:127.0.0.1]:8080          *:*    users:(("python3",pid=77,fd=3))
udp   UNCONN 0      0       127.0.0.53%lo:53        0.0.0.0:*
udp   UNCONN 0      0            0.0.0.0:5353       0.0.0.0:*
tcp   LISTEN 0      128             [::]:22            [::]:*
udp   UNCONN 0      0                  *:1716             *:*    users:(("kdeconnectd",pid=2210,fd=20))
udp   UNCONN 0      0   [fe80::1%wlp2s0]:546           [::]:*
"""
NMCLI = "Home\\: 5G:802-11-wireless:wlp2s0\nWired:802-3-ethernet:enp3s0\nlo:loopback:lo\nwaydroid0:bridge:waydroid0\n"


def base_state(**changes) -> dict:
    fws = {"target": "default", "services": ["dhcpv6-client", "ssh", "samba-client", "kdeconnect"],
           "ports": ["1025-65535/udp", "1025-65535/tcp", "27036/tcp"], "interfaces": []}
    st = {"running": True, "default": "FedoraWorkstation",
          "permanent": {"FedoraWorkstation": json.loads(json.dumps(fws)),
                        "public": {"target": "default", "services": ["ssh"], "ports": [], "interfaces": []},
                        "trusted": {"target": "ACCEPT", "services": [], "ports": [], "interfaces": ["waydroid0"]}},
          "runtime": {}, "nm_interfaces": {"FedoraWorkstation": ["wlp2s0"], "public": ["enp3s0"]},
          "ss": SS, "nmcli": NMCLI, "nm_zones": {"uuid-home": "", "uuid-lab": "myzone"},
          # journalctl prints the oldest line first
          "journal": [[1765814400, "remove-rule FedoraWorkstation port 27036/tcp: removed"],
                      [1765900800, "restore-defaults: done"]]}
    st["runtime"] = json.loads(json.dumps(st["permanent"]))
    for z, ifs in st["nm_interfaces"].items():
        st["runtime"][z]["interfaces"] = st["runtime"][z]["interfaces"] + ifs
    st.update(changes)
    return st


def set_state(st: dict) -> None:
    STATE.write_text(json.dumps(st))
    CALLS.write_text("")


def state() -> dict:
    return json.loads(STATE.read_text())


def calls() -> list[str]:
    return [line for line in CALLS.read_text().splitlines() if line]


set_state(base_state())
import bugos_firewall as fw  # noqa: E402

fw.HELPER = str(HELPER)

# ----------------------------------------------------------------------------------------------------- 1. parsing
active = fw.parse_active_zones("FedoraWorkstation (default)\n  interfaces: wlp2s0 wlan1\ntrusted\n  interfaces: "
                               "waydroid0\npublic (active)\n  sources: 10.0.0.0/8\n")
check(active == {"FedoraWorkstation": ["wlp2s0", "wlan1"], "trusted": ["waydroid0"], "public": []},
      f"parse --get-active-zones: zones with their interfaces, '(default)' dropped ({active})")
info = fw.parse_info_zone("home (active)\n  target: default\n  services: ssh mdns\n  ports: 8080/tcp 60000-61000/udp\n"
                          "  rich rules: \n\trule family=\"ipv4\" source address=\"10.0.0.0/8\" accept\n"
                          "\trule service name=\"ftp\" accept\n")
check(info["services"] == ["ssh", "mdns"] and info["ports"] == ["8080/tcp", "60000-61000/udp"]
      and info["target"] == ["default"] and len(info["rich rules"]) == 2 and info["name"] == ["home"],
      "parse --info-zone: services, ports, target and each rich rule")
listeners = fw.parse_ss(SS)
by = {(x.proto, x.port): x for x in listeners}
check(len(listeners) == 10 and by[("tcp", 27036)].process == "steam" and by[("tcp", 27036)].pid == 4120
      and not by[("tcp", 27036)].local, f"parse ss -tulpnH: 10 sockets, owner and pid where visible ({len(listeners)})")
check(by[("tcp", 631)].local and by[("tcp", 8080)].local and by[("udp", 53)].local and by[("tcp", 57343)].local
      and not by[("udp", 546)].local and not by[("udp", 1716)].local and not by[("tcp", 22)].local,
      "parse ss: 127.0.0.1, [::1], ::ffff:127.0.0.1 and 127.0.0.53%lo are local only; *, [::], link-local are not")
check(by[("tcp", 22)].process == "" and by[("tcp", 22)].pid == 0, "parse ss: a socket without users:(...) has no owner")
check(fw.parse_nmcli_active(NMCLI)[0] == ("Home: 5G", "802-11-wireless", "wlp2s0"),
      "parse nmcli -t: an escaped ':' stays in the connection name")
proc = TMP / "proc"
for pid, text in ((10, "0::/system.slice/sshd.service\n"),
                  (11, "0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
                       "app-flatpak-com.valvesoftware.Steam-1234.scope\n"),
                  (12, "0::/user.slice/user-1000.slice/session-2.scope\n")):
    (proc / str(pid)).mkdir(parents=True)
    (proc / str(pid) / "cgroup").write_text(text)
check(fw.unit_of(10, proc) == "sshd.service"
      and fw.unit_of(11, proc) == "app-flatpak-com.valvesoftware.Steam-1234.scope"
      and fw.unit_of(12, proc) == "" and fw.unit_of(99, proc) == "" and fw.unit_of(0, proc) == "",
      "unit of a process from /proc/<pid>/cgroup (system service, Flatpak app; a login session or none: '')")

# --------------------------------------------------------------------------------------------- 2. validation
check(fw.valid_zone("FedoraWorkstation") and fw.valid_zone("nm-shared") and not fw.valid_zone("../etc")
      and not fw.valid_zone("-x") and not fw.valid_zone("") and not fw.valid_zone("a b")
      and not fw.valid_zone("x" * 70),
      "zone names: letters, digits, - _ +; no path, option, space or very long name")
check(fw.valid_service("samba-client") and fw.valid_service("kdeconnect") and not fw.valid_service("ssh;rm")
      and not fw.valid_service("--all") and not fw.valid_service("a/b"), "service names checked")
check(fw.valid_port("22/tcp") and fw.valid_port("1025-65535/udp") and fw.valid_port("65535/sctp")
      and not fw.valid_port("0/tcp") and not fw.valid_port("70000/tcp") and not fw.valid_port("30-20/tcp")
      and not fw.valid_port("22/icmp") and not fw.valid_port("22") and not fw.valid_port("-1/tcp"),
      "ports: 1-65535, a range in order, tcp/udp/sctp/dccp")

# ------------------------------------------------------------------------------------- 3. status, default vs added
set_state(base_state())
st = fw.status()
fws = st.zones.get("FedoraWorkstation")
rules = {(r.kind, r.value): r for r in fws.rules} if fws else {}
check(st.on and st.default_zone == "FedoraWorkstation" and fws is not None and fws.short == "Fedora Workstation",
      "status: running, default zone FedoraWorkstation with its short name")
check([(c.name, c.zone) for c in st.connections] == [("Home: 5G", "FedoraWorkstation"), ("Wired", "public")],
      f"each NetworkManager connection with its zone; loopback and the Android bridge left out "
      f"({[(c.name, c.zone) for c in st.connections]})")
# B308: no internal words of NetworkManager ("bridge", "tun") and no networks of virtual machines and containers.
_kinds = ("KPN:gsm:cdc-wdm0\nPixel:bluetooth:AA\\:BB\nOffice:vpn:enp3s0\ntailscale0:tun:tailscale0\nbr0:bridge:br0\n"
          "Lab:vlan:enp3s0.5\nvirbr0:bridge:virbr0\nvnet3:tun:vnet3\ndocker0:bridge:docker0\npodman1:bridge:podman1\n"
          "br-0a1b2c3d4e5f:bridge:br-0a1b2c3d4e5f\nveth1:veth:veth1\n")
set_state(base_state(nmcli=_kinds))
_connections = fw.status().connections
check([c.name for c in _connections] == ["KPN", "Pixel", "Office", "tailscale0", "br0", "Lab"],
      f"B308: the networks of virtual machines and containers are not yours ({[c.name for c in _connections]})")
set_state(base_state())
check(rules[("service", "ssh")].default and rules[("service", "samba-client")].default
      and rules[("port", "1025-65535/tcp")].default and not rules[("service", "kdeconnect")].default
      and not rules[("port", "27036/tcp")].default,
      "default vs added: the shipped zone's rules are Default, KDE Connect and 27036/tcp are Added")
check(rules[("service", "samba-client")].ports == [(138, 138, "udp"), (137, 137, "udp")]
      and rules[("service", "kdeconnect")].name == "KDE Connect",
      "a service's ports include the services it includes (samba-client -> netbios-ns), and its short name")
check(set(st.zones) == {"FedoraWorkstation", "public"} and st.zones["public"].rules[0].default,
      "only the zones the connections use are read (not trusted)")
_journal = LOG.read_text() if LOG.exists() else ""
check("Error" not in _journal, "status: nothing went wrong in the journal")
# B305: every account may ask firewalld for its zones, but not for its --state: a standard account got a question for
# an administrator's password, and "Off" while the firewall was on.
set_state(base_state(standard_account=True))
kid = fw.status()
check(kid.on and set(kid.zones) == set(st.zones) and kid.default_zone == st.default_zone
      and "PASSWORD QUESTION" not in calls(),
      f"B305: a standard account sees that the firewall is on, without a password question ({kid.state}, {calls()[:3]})")
set_state(base_state(running=False, slow_when_off=True))
check(fw.status().state == "stopped" and "TEN SECONDS" not in calls(),
      "B305: a firewall that is off is known at once (firewall-cmd waits ten seconds for it)")
set_state(base_state())

# -------------------------------------------------------------------------------------------- 4. reachability
lst = {(x.proto, x.port): x for x in st.listeners}
check(fw.reach(lst[("tcp", 27036)], st) == "allowed" and fw.reach(lst[("udp", 1716)], st) == "allowed",
      "reach: Steam (1025-65535) and KDE Connect are allowed")
check(fw.reach(lst[("tcp", 631)], st) == "local" and fw.reach(lst[("udp", 53)], st) == "local",
      "reach: loopback listeners are local only")
check(fw.reach(lst[("udp", 546)], st) == "allowed" and fw.reach(lst[("tcp", 22)], st) == "allowed",
      "reach: DHCPv6 and SSH are allowed by their services")
st_public = fw.Status("running", "public", {"public": st.zones["public"]}, [fw.Connection("Wired", "x", "e", "public")],
                      st.listeners)
check(fw.reach(lst[("tcp", 27036)], st_public) == "blocked" and fw.reach(lst[("udp", 5353)], st_public) == "blocked"
      and fw.reach(lst[("tcp", 22)], st_public) == "allowed",
      "reach: in a zone without the port range, Steam and mDNS are blocked, SSH still allowed")
st_off = fw.Status("stopped", listeners=st.listeners)
check(fw.reach(lst[("tcp", 27036)], st_off) == "allowed" and fw.reach(lst[("tcp", 631)], st_off) == "local",
      "reach: with the firewall off everything not local is allowed")
st_acc = fw.Status("running", "trusted", {"trusted": fw.zone_from_info("trusted", {"target": ["ACCEPT"]})}, [],
                   st.listeners)
st_drop = fw.Status("running", "drop", {"drop": fw.zone_from_info("drop", {"target": ["DROP"], "ports": ["22/tcp"]})},
                    [], st.listeners)
check(fw.reach(lst[("udp", 5353)], st_acc) == "allowed" and fw.reach(lst[("udp", 5353)], st_drop) == "blocked"
      and st_acc.zones["trusted"].rules[0].kind == "all" and st_acc.zones["trusted"].rules[0].default,
      "reach: a zone with target ACCEPT lets everything in (one Default 'all' rule), DROP nothing that was not opened")
# B307: what other computers can reach was called "Blocked": a port opened in a zone that turns away the rest, a zone
# for some addresses (--add-source), and a rich rule.
check(fw.reach(lst[("tcp", 22)], st_drop) == "allowed", "B307: a port that was opened in the zone drop lets others in")
_home = base_state()
_home["runtime"]["trusted"]["sources"] = ["10.0.0.0/24", "10.8.0.0/24"]
_home["runtime"]["public"].update(ports=[], services=[])
_home["runtime"]["FedoraWorkstation"].update(ports=[], services=[])
set_state(_home)
st_home = fw.status()
check(fw.reach(lst[("tcp", 27036)], st_home) == "allowed" and "trusted" in st_home.zones,
      f"B307: some addresses in the zone trusted: they can reach everything ({sorted(st_home.zones)})")
_rich = {('rule family="ipv4" source address="10.0.0.0/24" port port="27000-27100" protocol="tcp" accept'): [27036],
         'rule service name="ssh" log prefix="x" accept': [22],
         'rule family="ipv4" source address="10.0.0.9" accept': [22, 27036],
         'rule port port="22" protocol="tcp" reject': [], 'rule source-port port="22" protocol="tcp" accept': [],
         'rule port port="22" protocol="udp" accept': []}
_in = {r: [p for p in (22, 27036) if fw.reach(lst[("tcp", p)], fw.Status("running", "x", {
    "x": fw.zone_from_info("x", {"rich rules": [r]})})) == "allowed"] for r in _rich}
check(_in == _rich, f"B307: a rich rule that lets something in counts, too ({_in})")
set_state(base_state())
# B306: firewalld's own zones for a hotspot (nm-shared) and for virtual machines (libvirt) say ACCEPT for what goes
# through this computer to another one, and end with a rule that turns away what is for this computer itself.
hotspot = fw.zone_from_info("nm-shared", fw.parse_info_zone(
    "nm-shared (active)\n  target: ACCEPT\n  interfaces: wlp2s0\n  services: dhcp ssh\n  ports: \n  rich rules: \n"
    "\trule priority=\"32767\" reject\n"))
st_hot = fw.Status("running", "nm-shared", {"nm-shared": hotspot}, [], st.listeners)
check(fw.reach(lst[("tcp", 27036)], st_hot) == "blocked" and fw.reach(lst[("tcp", 22)], st_hot) == "allowed"
      and [r.value for r in hotspot.rules] == ["dhcp", "ssh"],
      f"B306: a hotspot lets nothing in but its own services ({[(r.kind, r.value) for r in hotspot.rules]})")
some = fw.zone_from_info("x", {"target": ["ACCEPT"], "rich rules": ['rule service name="ftp" reject',
                                                                  'rule family="ipv4" source address="10.0.0.9" drop']})
check([(r.kind, r.value) for r in some.rules] == [("all", ""), ("rich", "2")],
      "B306: a rule that turns away one service or one address does not close the zone")
check([x.process for x in fw.users_of(rules[("port", "1025-65535/udp")], st)] == ["steam", "", "kdeconnectd"],
      "the listeners a rule lets in (UDP range: Steam, KDE Connect, mDNS)")

# --------------------------------------------------------------------------------------------- 5. listeners
set_state(base_state(listeners=[{"proto": "tcp", "address": "[::]", "port": 22, "process": "sshd", "pid": 900,
                                 "unit": "sshd.service", "description": "OpenSSH server daemon"}]))
got = fw.listeners()
check(len(got) == 1 and got[0].unit == "sshd.service" and calls()[0].startswith("pkexec " + str(HELPER) + " listeners"),
      "listeners: through the helper's read-only action when it answers")
set_state(base_state())
got = fw.listeners()
check(len(got) == 10 and any(c.startswith("ss -tulpnH") for c in calls()),
      "listeners: falls back to ss as this user when the helper is not allowed")

# ------------------------------------------------------------------------------------------ 6. changes via pkexec
set_state(base_state())
check(fw.remove_rule("FedoraWorkstation", "service", "kdeconnect") == "ok"
      and calls() == [f"pkexec {HELPER} remove-rule FedoraWorkstation service kdeconnect"],
      "remove_rule: pkexec bugos-firewall-root remove-rule ZONE service NAME")
set_state(base_state(pkexec_code=126))
check(fw.remove_rule("FedoraWorkstation", "port", "27036/tcp") == "cancelled",
      "remove_rule: closing the password dialog (126) is 'cancelled'")
set_state(base_state(pkexec_code=1))
check(fw.restore_defaults() == "failed" and calls() == [f"pkexec {HELPER} restore-defaults"],
      "restore_defaults: pkexec bugos-firewall-root restore-defaults; a failure is 'failed'")
set_state(base_state())
check(fw.remove_rule("../x", "service", "ssh") == "failed" and fw.remove_rule("public", "port", "99999/tcp") == "failed"
      and fw.remove_rule("public", "rich", "x") == "failed" and not calls(),
      "remove_rule: a bad argument never reaches pkexec")
# B309: Details shows what changed, not the lines of the journal: only what came of it, each change once, newest first.
_lines = ["remove-rule FedoraWorkstation port 8000/tcp: removed (uid 1000)",
          "remove-rule FedoraWorkstation port 8000/tcp: helper exit 0",
          "remove-rule FedoraWorkstation service kdeconnect: still there (uid 1000)",
          "remove-rule public port 99999/tcp: removed", "remove-rule ../x service ssh: removed",
          "phone-link on: FedoraWorkstation, home (uid 1000)", "phone-link on: no change (uid 1000)",
          "phone-link off: FedoraWorkstation, 1 step(s) failed (uid 1000)",
          "phone-link off: the firewall is not running, nothing to change", "restore-defaults: started (uid 1000)",
          "restore-defaults: FedoraWorkstation back to its defaults", "restore-defaults: done",
          "restore-defaults: done with 2 failed step(s)", "firewall off: done", "firewall on: failed"]
set_state(base_state(journal=[[1765814400 + i, x] for i, x in enumerate(_lines)]))
_changes = [(c.time - 1765814400, c.action, c.rule.value if c.rule else "", c.ok) for c in fw.recent_changes()]
check(_changes == [(14, "on", "", False), (13, "off", "", True), (12, "restore", "", False), (11, "restore", "", True),
                   (7, "remove", "bugos-phone-link", False), (5, "add", "bugos-phone-link", True),
                   (2, "remove", "kdeconnect", False), (0, "remove", "8000/tcp", True)],
      f"B309: the changes from the journal, newest first ({_changes})")
check(calls() == ["journalctl -t bugos-firewall -p info -n 200 -o json --no-pager"],
      f"Details reads the journal (tag bugos-firewall, info and up) ({calls()})")
import bugos_config as bi  # noqa: E402

set_state(base_state())
LOG.write_text("")
bi.zet_firewall(True), bi.zet_firewall(False)   # the stand-in stays on: turning it off fails
set_state(base_state(pkexec_code=126))
bi.zet_firewall(False)
check(LOG.read_text() == "firewall on: done\nfirewall off: failed\n",
      f"B309: turning the firewall on or off is written down, a cancelled password is not ({LOG.read_text()!r})")

# --------------------------------------------------------------------------------------------- 7. the root helper
_ld = importlib.machinery.SourceFileLoader("firewall_root", str(HELPER))
_sp = importlib.util.spec_from_loader("firewall_root", _ld)
helper = importlib.util.module_from_spec(_sp)
_ld.exec_module(helper)
check(helper.fw is fw, "helper: uses bugos_firewall from the same folder")
check(os.access(HELPER, os.X_OK) and HELPER.read_text().startswith("#!/usr/bin/python3"),
      "helper: executable, /usr/bin/python3")
if os.geteuid() != 0:
    check(helper.main(["restore-defaults"]) == 2, "helper: refuses without root (run through pkexec)")
helper.os.geteuid = lambda: 0
ETC = TMP / "etc/firewalld"
helper.FIREWALLD_ETC, helper.BACKUP, helper.USR_ETC = ETC, TMP / "var/bugos-firewall", TMP / "usr-etc/firewalld.conf"
set_state(base_state())
bad = [[], ["listen"], ["remove-rule"], ["remove-rule", "public", "service"], ["remove-rule", "../x", "service", "ssh"],
       ["remove-rule", "public", "service", "ssh;id"], ["remove-rule", "public", "port", "70000/tcp"],
       ["remove-rule", "public", "port", "22/icmp"], ["remove-rule", "public", "rich", "rule"],
       ["remove-rule", "public", "service", "ssh", "x"], ["restore-defaults", "now"], ["--help"]]
codes = [helper.main(a) for a in bad]
check(codes == [2] * len(bad) and not calls(),
      f"helper: every bad action or argument is refused (exit 2) before anything runs ({codes})")
check(helper.main(["remove-rule", "nosuchzone", "service", "ssh"]) == 2, "helper: an unknown zone is refused")
set_state(base_state())
check(helper.main(["remove-rule", "FedoraWorkstation", "service", "ssh"]) == 3
      and helper.main(["remove-rule", "FedoraWorkstation", "port", "1025-65535/tcp"]) == 3
      and "ssh" in state()["permanent"]["FedoraWorkstation"]["services"],
      "helper: a rule of the shipped zone is refused (exit 3): Restore defaults covers it")
set_state(base_state())
LOG.write_text("")
check(helper.main(["remove-rule", "FedoraWorkstation", "service", "kdeconnect"]) == 0
      and "kdeconnect" not in state()["permanent"]["FedoraWorkstation"]["services"]
      and "kdeconnect" not in state()["runtime"]["FedoraWorkstation"]["services"]
      and "remove-rule FedoraWorkstation service kdeconnect: removed" in LOG.read_text(),
      "helper: remove-rule takes an added service out, permanently and now, and logs it")
check(helper.main(["remove-rule", "FedoraWorkstation", "port", "27036/tcp"]) == 0
      and "27036/tcp" not in state()["runtime"]["FedoraWorkstation"]["ports"], "helper: remove-rule for an added port")

# listeners (no password): only the caller's own processes and system services are named; another account's
# process is a bare port, as ss shows it to a normal user.
PROC = TMP / "proc"
for _pid, _uid in ((4120, 1000), (77, 1001), (2210, 1000), (900, 0), (905, 70), (1500, 61200)):
    (PROC / str(_pid)).mkdir(parents=True, exist_ok=True)
    (PROC / str(_pid) / "status").write_text(f"Name:\tx\nUid:\t{_uid}\t{_uid}\t{_uid}\t{_uid}\n")
    (PROC / str(_pid) / "cgroup").write_text(f"0::/system.slice/unit{_pid}.service\n")
helper.PROC = PROC
_ss = SS + 'tcp   LISTEN 0      128          0.0.0.0:2222       0.0.0.0:*    users:(("sshd",pid=900,fd=3))\n' \
    + 'udp   UNCONN 0      0            0.0.0.0:9999       0.0.0.0:*    users:(("dyn",pid=1500,fd=3))\n'
set_state(base_state(ss=_ss))
os.environ["PKEXEC_UID"] = "1000"
_buf = io.StringIO()
with redirect_stdout(_buf):
    _code = helper.main(["listeners"])
_got = {(x["proto"], x["port"]): x for x in json.loads(_buf.getvalue() or "[]")}
check(_code == 0 and _got[("tcp", 27036)]["process"] == "steam" and _got[("tcp", 27036)]["pid"] == 4120
      and _got[("tcp", 2222)]["process"] == "sshd" and _got[("udp", 9999)]["process"] == "dyn",
      "helper listeners: the caller's own apps and system services (also a dynamic service user) are named")
check(("tcp", 8080) in _got and _got[("tcp", 8080)]["process"] == "" and _got[("tcp", 8080)]["pid"] == 0
      and _got[("tcp", 8080)]["unit"] == "" and "python3" not in _buf.getvalue(),
      "helper listeners: another account's process is not named (its port only, as ss shows a normal user)")
os.environ.pop("PKEXEC_UID")

# Phone Link: its own service (bugos-phone-link, 1714-1764 TCP and UDP) in the zones of trusted networks only.
set_state(base_state())
_st = state()
for _z in ("home", "work", "internal"):
    _st["permanent"][_z] = {"target": "default", "services": [], "ports": [], "interfaces": []}
_st["runtime"] = json.loads(json.dumps(_st["permanent"]))
set_state(_st)
LOG.write_text("")
check(helper.main(["phone-link", "on"]) == 0, "helper: phone-link on: exit 0")
_after = state()
check(all("bugos-phone-link" in _after[k][z]["services"] for k in ("permanent", "runtime")
          for z in ("FedoraWorkstation", "home", "work", "internal")),
      "helper: phone-link on: the rule in Fedora Workstation, home, work and internal, permanently and now")
check(all("bugos-phone-link" not in _after[k][z]["services"] for k in ("permanent", "runtime")
          for z in ("public", "trusted")),
      "helper: phone-link on: never in public (or any other zone)")
check("phone-link on: FedoraWorkstation, home, work, internal" in LOG.read_text(),
      f"helper: phone-link on: logged ({LOG.read_text().strip()[-200:]})")
_n = len(calls())
check(helper.main(["phone-link", "on"]) == 0 and not any("--add-service" in c for c in calls()[_n:]),
      "helper: phone-link on twice: nothing added again")
_st = state()
_st["permanent"]["public"]["services"].append("bugos-phone-link")   # e.g. added by hand
set_state(_st)
check(helper.main(["phone-link", "off"]) == 0
      and not any("bugos-phone-link" in z.get("services", []) for k in ("permanent", "runtime")
                  for z in state()[k].values()),
      "helper: phone-link off: the rule leaves every zone, also one it was never put in")
check([helper.main(a) for a in (["phone-link"], ["phone-link", "yes"], ["phone-link", "on", "x"])] == [2, 2, 2],
      "helper: phone-link needs exactly on or off")
set_state(base_state(running=False))
_n = len(calls())
check(helper.main(["phone-link", "on"]) == 0 and not any("service" in c for c in calls()[_n:]),
      "helper: phone-link with the firewall stopped: nothing to open, exit 0")
(LIB / "services/bugos-phone-link.xml").rename(LIB / "services/bugos-phone-link.off")
set_state(base_state())
check(helper.main(["phone-link", "on"]) == 1, "helper: phone-link without its service file: exit 1 (logged)")
(LIB / "services/bugos-phone-link.off").rename(LIB / "services/bugos-phone-link.xml")
pol = (ROOT / "system_files/usr/share/polkit-1/actions/org.bugos.firewall.policy").read_text()
_m = re.search(r'(?s)<action id="org\.bugos\.firewall\.phone-link">.*?</action>', pol)
check(bool(_m) and "<allow_active>auth_admin_keep</allow_active>" in _m.group(0)
      and '<annotate key="org.freedesktop.policykit.exec.argv1">phone-link</annotate>' in _m.group(0),
      "polkit: phone-link is its own action; by default it asks for an administrator's password")
_rules = ROOT / "system_files/usr/share/polkit-1/rules.d/50-bugos-firewall.rules"


def polkit_rule(action: str, groups: list[str], local: bool = True, active: bool = True) -> str:
    """The rule's answer for one subject ('' when it gives none), in node when it is there, else from its text."""
    import shutil as _sh
    import subprocess as _sp
    if not _rules.exists():
        return ""
    if not _sh.which("node"):
        text = _rules.read_text()
        ok = (f'"{action}"' in text and "subject.isInGroup(\"wheel\")" in text and "subject.local" in text
              and "subject.active" in text)
        return "yes" if ok and "wheel" in groups and local and active else ""
    js = ("const rules=[];const polkit={Result:{YES:'yes',NO:'no',AUTH_ADMIN:'auth_admin',"
          "AUTH_ADMIN_KEEP:'auth_admin_keep'},addRule:f=>rules.push(f)};"
          + _rules.read_text()
          + f";const s={{local:{str(local).lower()},active:{str(active).lower()},"
          f"isInGroup:g=>{json.dumps(groups)}.includes(g)}};"
          f"let r='';for(const f of rules){{const x=f({{id:{json.dumps(action)}}},s);if(x){{r=x;break;}}}}"
          "process.stdout.write(r);")
    return _sp.run(["node", "-e", js], capture_output=True, text=True).stdout


check(polkit_rule("org.bugos.firewall.phone-link", ["wheel"]) == "yes"
      and polkit_rule("org.bugos.firewall.phone-link", ["users"]) == ""
      and polkit_rule("org.bugos.firewall.phone-link", ["wheel"], active=False) == ""
      and polkit_rule("org.bugos.firewall.remove-rule", ["wheel"]) == "",
      "polkit: an administrator at the computer turns Phone Link's rule on or off without a password; another "
      "account types an administrator's password; nothing else is let through")

# Restore defaults: firewalld stopped, the default zone changed, FedoraWorkstation and trusted changed, a zone and a
# policy of the user's own, direct.xml; the Android bridge is in trusted; a connection uses the custom zone.
(ETC / "zones").mkdir(parents=True)
(ETC / "policies").mkdir()
for z in ("FedoraWorkstation", "trusted", "myzone"):
    (ETC / f"zones/{z}.xml").write_text("<zone/>")
(ETC / "zones/bad name.xml").write_text("<zone/>")
(ETC / "policies/allow-host-ipv6.xml").write_text("<policy/>")
(ETC / "policies/mypolicy.xml").write_text("<policy/>")
(ETC / "direct.xml").write_text("<direct/>")
st0 = base_state(running=False, default="myzone")
st0["permanent"]["myzone"] = {"target": "ACCEPT", "services": [], "ports": [], "interfaces": []}
set_state(st0)
LOG.write_text("")
code = helper.main(["restore-defaults"])
after, made, journal = state(), calls(), LOG.read_text()
check(code == 0, f"restore-defaults: exit 0 ({code})")
check(made[1] == "systemctl enable --now firewalld.service" and after["running"],
      "restore-defaults: turns firewalld on first (like Windows' Restore defaults)")
check(after["default"] == "FedoraWorkstation" and "firewall-cmd --set-default-zone=FedoraWorkstation" in made,
      "restore-defaults: the default zone back to the image's (FedoraWorkstation without /usr/etc)")
check("firewall-cmd --permanent --load-zone-defaults=FedoraWorkstation" in made
      and "firewall-cmd --permanent --load-zone-defaults=trusted" in made
      and after["permanent"]["FedoraWorkstation"]["services"] == ["dhcpv6-client", "ssh", "samba-client"]
      and "27036/tcp" not in after["permanent"]["FedoraWorkstation"]["ports"],
      "restore-defaults: every changed shipped zone gets its defaults (KDE Connect and 27036/tcp gone)")
check("firewall-cmd --permanent --delete-zone=myzone" in made and "myzone" not in after["permanent"]
      and after["nm_zones"]["uuid-lab"] == "" and after["nm_zones"]["uuid-home"] == "",
      "restore-defaults: a zone of your own is deleted and its connection goes back to the default zone")
check(not any("bad name" in c for c in made) and "skipped zones/bad name.xml" in journal,
      "restore-defaults: a file with an invalid zone name is skipped (and logged), never passed on")
check("firewall-cmd --permanent --load-policy-defaults=allow-host-ipv6" in made
      and "firewall-cmd --permanent --delete-policy=mypolicy" in made,
      "restore-defaults: policies: shipped ones get their defaults, your own are deleted")
check(not (ETC / "direct.xml").exists(), "restore-defaults: direct.xml is removed")
check("waydroid0" in after["permanent"]["trusted"]["interfaces"]
      and made.index("firewall-cmd --permanent --zone=trusted --add-interface=waydroid0")
      > made.index("firewall-cmd --permanent --load-zone-defaults=trusted"),
      "restore-defaults: BugOS's own binding (Android bridge in trusted) is put back after trusted's defaults")
check(made[-1] == "firewall-cmd --reload" and "waydroid0" in after["runtime"]["trusted"]["interfaces"],
      "restore-defaults: reloads at the end")
backups = list((TMP / "var/bugos-firewall").glob("backup-*"))
check(len(backups) == 1 and (backups[0] / "zones/myzone.xml").exists() and (backups[0] / "direct.xml").exists()
      and (backups[0] / "policies/mypolicy.xml").exists(),
      "restore-defaults: a copy of the zones, policies and direct.xml is kept first")
check(all(x in journal for x in ("restore-defaults: started", "turned the firewall on", "default zone myzone -> "
                                 "FedoraWorkstation", "FedoraWorkstation back to its defaults", "deleted the zone "
                                 "myzone", "kept waydroid0 in trusted", "reloaded", "restore-defaults: done")),
      "restore-defaults: every step is a line in the journal (bugos-firewall)")
helper.USR_ETC.parent.mkdir(parents=True)
helper.USR_ETC.write_text("# image\nDefaultZone=public\n")
check(helper.image_default_zone() == "public", "restore-defaults: the image's default zone comes from /usr/etc")
set_state(base_state(running=False))
st_fail = state()
STATE.write_text(json.dumps(st_fail))
(BIN / "systemctl").write_text("#!/bin/sh\nexit 1\n")
LOG.write_text("")
check(helper.main(["restore-defaults"]) == 1 and "firewalld is not running, stopped" in LOG.read_text()
      and not any("load-zone-defaults" in c for c in calls()),
      "restore-defaults: when firewalld cannot start it stops there (exit 1), nothing else changes")
(BIN / "systemctl").write_text(FAKE_TOOL)
(BIN / "systemctl").chmod(0o755)
set_state(base_state(ss="tcp LISTEN 0 128 [::]:22 [::]:* users:((\"sshd\",pid=900,fd=3))\n"))
_unit_of = fw.unit_of
helper.fw.unit_of = lambda pid, *_: "sshd.service" if pid == 900 else ""
out = io.StringIO()
with redirect_stdout(out):
    code = helper.main(["listeners"])
data = json.loads(out.getvalue())
check(code == 0 and data[0]["unit"] == "sshd.service" and data[0]["description"] == "OpenSSH server daemon"
      and data[0]["process"] == "sshd", "helper listeners: ss as root, with the unit and its description, as JSON")
fw.unit_of = _unit_of

# ----------------------------------------------------------------------------------------------------- 8. the page
from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

_lader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
_spec = importlib.util.spec_from_loader("instellingen", _lader)
mod = importlib.util.module_from_spec(_spec)
sys.modules["instellingen"] = mod
_lader.exec_module(mod)
import bugos_settings_firewall as sf  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
sf.can_read_system_journal = lambda: True   # an administrator
set_state(base_state())
window = mod.Instellingen("privacy")
window.show()


def wait() -> None:
    for _ in range(5):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


wait()
pp = window.paginas["privacy"]
pp.fw_rij.geklikt.emit()
wait()
page = window.paginas["firewall"]
check(window.huidige() == "firewall" and window.huidige_groep() == "account" and pp.fw_rij.pijl is not None,
      "Privacy and security: the Firewall row has a chevron and opens Firewall (Account and privacy)")
check(sf.FirewallPage in mod.GROEP_VAN["firewall"].paginas and mod.GROEP_VAN["firewall"].sleutel == "account",
      "Firewall is a sub-page of Account and privacy")


check(page.switch.isChecked() and page.switch.isVisible() and page.default_row.isVisible()
      and page.default_row.findChild(sf.Chip).text() == "Fedora Workstation",
      "on: the switch is on, the default zone by its short name")
check([(r.titel.text(), r.uitleg.text(), r.rechts.text()) for r in page.network_rows]
      == [("Home: 5G", "Wi-Fi", "Fedora Workstation"), ("Wired", "Ethernet", "Public")],
      "on: each connection with its kind and zone")
_words = {k: sf.kind_of(k)[0] for k in ("gsm", "cdma", "bluetooth", "vpn", "wireguard", "tun", "bridge", "vlan", "bond")}
check(list(_words.values()) == ["Mobile network"] * 2 + ["Bluetooth"] + ["VPN"] * 3 + ["Network"] * 3,
      f"B308: every kind of connection has an ordinary word ({_words})")
rows = page.rule_rows
kde = rows[("FedoraWorkstation", "service", "kdeconnect")]
ssh = rows[("FedoraWorkstation", "service", "ssh")]
rng = rows[("FedoraWorkstation", "port", "1025-65535/tcp")]
check(isinstance(kde.rechts, sf.Knop) and kde.rechts.text() == "Remove"
      and kde.uitleg.text() == "Fedora Workstation · Added · TCP and UDP 1714–1764 · Used by Phone Link",
      f"Allowed incoming: an added service has Remove; with two zones the zone leads ({kde.uitleg.text()})")
check(isinstance(ssh.rechts, sf.Chip) and ssh.rechts.text() == "Default"
      and ssh.uitleg.text() == "Fedora Workstation · TCP 22 · Used by System service",
      f"Allowed incoming: a default rule has a Default chip, no Remove ({ssh.uitleg.text()})")
check(rng.titel.text() == "Ports 1025–65535 (TCP)" and "Steam" in rng.uitleg.text(),
      f"Allowed incoming: a port range reads 'Ports 1025–65535 (TCP)' with what uses it ({rng.uitleg.text()})")
check(rows[("FedoraWorkstation", "port", "27036/tcp")].titel.text() == "Port 27036 (TCP)"
      and ("public", "service", "ssh") in rows, "Allowed incoming: a single port; both zones in use are listed")
apps = page.app_rows
check(apps["Steam"].property("reach") == "allowed" and apps["Steam"].findChild(sf.Chip).text() == "Allowed"
      and apps["Steam"].uitleg.text() == "TCP and UDP 27036",
      f"apps: Steam is allowed, its local-only port left out of the line ({apps['Steam'].uitleg.text()})")
check(apps["System service"].property("reach") == "allowed" and apps["python3"].property("reach") == "local"
      and apps["python3"].findChild(sf.Chip).text() == "Local only",
      "apps: an unknown owner is 'System service'; a loopback listener is 'Local only'")
order = [r.property("reach") for r in page.app_rows.values()]
check(order == sorted(order, key=lambda s: sf.ORDER[s]), f"apps: allowed first, then blocked, then local ({order})")
check(page.restore_button.isVisible() and page.details_button.isVisible(), "on: Restore defaults and Details")
_texts = [w.text() for w in page.findChildren(QLabel)]
check(not any("firewall-cmd" in x or "success" in x or "interfaces:" in x for x in _texts),
      "no raw firewall-cmd output on the page")

_ask = sf.vraag_ja
asked = []
sf.vraag_ja = lambda *a, **k: (asked.append(a[1]), True)[1]
CALLS.write_text("")
kde.rechts.click()
wait()
check(asked[-1] == "Remove KDE Connect?" and f"pkexec {HELPER} remove-rule FedoraWorkstation service kdeconnect"
      in calls() and page.melding.tekst.text() == "KDE Connect removed." and page.melding.property("soort") == "goed",
      "Remove: asks, removes through the helper, and says so")
set_state(base_state(pkexec_code=1))
page.ververs()
wait()
page.restore()
wait()
check(asked[-1] == "Restore defaults?" and f"pkexec {HELPER} restore-defaults" in calls()
      and page.melding.tekst.text() == "Couldn't restore defaults." and page.melding.property("soort") == "fout",
      "Restore defaults: asks, runs the helper; a failure is a short toast in the error style")
page.melding.hide()
set_state(base_state(pkexec_code=126))
page.restore()
wait()
check(page.melding.isHidden(), "Restore defaults: closing the password dialog shows nothing")
set_state(base_state())
page.restore()
wait()
check(page.melding.tekst.text() == "Defaults restored." and page.melding.property("soort") == "goed",
      "Restore defaults: success toast")
sf.vraag_ja = lambda *a, **k: False
CALLS.write_text("")
page.restore()
wait()
check(not any(c.startswith("pkexec") for c in calls()), "Restore defaults: Cancel does nothing")
sf.vraag_ja = _ask

set_state(_home)
page.ververs()
wait()
_all = page.rule_rows.get(("trusted", "all", ""))
check(_all is not None and _all.uitleg.text() == "Trusted · Only from 10.0.0.0/24, 10.8.0.0/24"
      and page.app_rows["Steam"].property("reach") == "allowed",
      f"B307: the page says from which addresses everything is let in ({_all and _all.uitleg.text()})")
set_state(base_state())
page.ververs()
wait()

shown = []
sf.ActivityDialog.exec = lambda self: shown.append([r.uitleg.text() for r in self.rows]) or 0
page.details_button.click()
wait()
set_state(base_state(journal=[[1765814400 + i, x] for i, x in enumerate(_lines)]))
page.details_button.click()
wait()
check(shown == [["Defaults restored.", "Port 27036 (TCP) removed."],
                ["Couldn't turn on the firewall.", "Firewall turned off.", "Couldn't restore defaults.",
                 "Defaults restored.", "Couldn't remove Phone Link.", "Phone Link added.",
                 "Couldn't remove KDE Connect.", "Port 8000 (TCP) removed."]],
      f"B309: Details: the recent changes in a sentence each ({shown})")
_may, sf.can_read_system_journal = getattr(sf, "can_read_system_journal", None), lambda: False
_kid = sf.FirewallPage(page.window())
check(_kid.details_button.isHidden() and not page.details_button.isHidden(),
      "B309: an account that may not read the journal has no Details (it said 'No recent changes')")
sf.can_read_system_journal = _may
_kid.deleteLater()

set_state(base_state(running=False))
page.ververs()
wait()
check(not page.switch.isChecked() and page.switch.isEnabled() and page.allowed_card.isHidden()
      and page.networks_card.isHidden() and page.default_row.isHidden() and page.restore_button.isVisible()
      and page.switch_row.uitleg.text().startswith("Off · "),
      "off: switch off, no zones or rules, Restore defaults stays (it turns the firewall on)")
check(page.app_rows["Steam"].property("reach") == "allowed", "off: listeners are reachable")
asked.clear()
sf.vraag_ja = lambda *a, **k: (asked.append(a[2]), False)[1]
set_state(base_state())
page.ververs()
wait()
page.restore()
check(asked == ["This removes every firewall rule you or apps added."], "Restore defaults: Windows wording")
set_state(base_state(running=False))
page.ververs()
wait()
asked.clear()
page.restore()
check("turns the firewall on" in asked[0], "Restore defaults while off: says it turns the firewall on")
sf.vraag_ja = _ask

(BIN / "firewall-cmd").rename(TMP / "firewall-cmd.off")
set_state(base_state())
page.ververs()
wait()
check(page.switch.isHidden() and page.switch_row.uitleg.text() == "Not available on this computer"
      and page.restore_button.isHidden() and page.allowed_card.isHidden() and page.networks_card.isHidden()
      and len(page.app_rows) >= 3, "no firewalld: one honest line, no broken rows; the apps that listen still show")
(TMP / "firewall-cmd.off").rename(BIN / "firewall-cmd")
window.close()

# ------------------------------------------------------------------------------------------------- 9. sample mode
SAMPLE_SCRIPT = r'''
import importlib.machinery, importlib.util, sys
from PySide6.QtCore import QThreadPool
sys.path.insert(0, sys.argv[1] + "/system_files/usr/lib/bugos/python")
l = importlib.machinery.SourceFileLoader("instellingen", sys.argv[1] + "/system_files/usr/bin/bugos-settings")
s = importlib.util.spec_from_loader("instellingen", l); m = importlib.util.module_from_spec(s)
sys.modules["instellingen"] = m; l.exec_module(m)
app = m.maak_app("bugos-settings", "bugos-settings", ["test"])
w = m.Instellingen("firewall"); w.show()
for _ in range(5):
    QThreadPool.globalInstance().waitForDone(5000); app.processEvents()
p = w.paginas["firewall"]
print("NET", [(r.titel.text(), r.uitleg.text()) for r in p.networks_card.findChildren(m.Rij)])
print("RULES", sorted((k[2], r.rechts.text()) for k, r in p.rule_rows.items()))
print("SSHROW", ("FedoraWorkstation", "service", "ssh") in p.rule_rows)
print("APPS", sorted((n, r.property("reach")) for n, r in p.app_rows.items()))
'''
env = {**os.environ, "BUGOS_INSTELLINGEN_VOORBEELD": "1", "PATH": "/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"}
env.pop("BUGOS_FIREWALLD_LIB")
r = subprocess.run([sys.executable, "-c", SAMPLE_SCRIPT, str(ROOT)], capture_output=True, text=True, env=env,
                   timeout=120)
out = {line.split(" ", 1)[0]: line.split(" ", 1)[1] for line in r.stdout.splitlines() if " " in line}
check("('Home', 'Wi-Fi')" in out.get("NET", ""), f"sample: the Wi-Fi connection Home ({out.get('NET')})")
check("('kdeconnect', 'Remove')" in out.get("RULES", "") and "('samba-client', 'Default')" in out.get("RULES", "")
      and "('bugos-steam', 'Default')" in out.get("RULES", "") and "1025-65535" not in out.get("RULES", ""),
      f"sample: BugOS's default rules (Steam on the local network, no open 1025-65535) and KDE Connect added "
      f"({out.get('RULES')})")
check(out.get("SSHROW") == "False" and "ssh" not in out.get("RULES", ""),
      f"sample: SSH is closed, as in the image's zone ({out.get('SSHROW')})")
_expected = ("('Steam', 'allowed')", "('Phone Link', 'allowed')", "('Print service', 'local')",
             "('NetworkManager', 'blocked')")
check(all(x in out.get("APPS", "") for x in _expected),
      f"sample: Steam and Phone Link (kdeconnectd) allowed, printing local only, a blocked one ({out.get('APPS')})")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{failures} failed" if failures else "\nAll firewall tests passed.")
sys.exit(1 if failures else 0)
