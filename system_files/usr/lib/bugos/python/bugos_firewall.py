"""The firewall behind Settings > Account and privacy > Firewall: firewalld's state, the zone each network connection
uses, what that zone allows in (default or added), which apps listen for connections and whether the firewall lets the
network reach them.

Reads go through firewall-cmd (firewalld's polkit lets every user ask for its zones and services, but not for its
--state: see running()), nmcli and ss, all with LC_ALL=C.UTF-8. /etc/firewalld/zones is root-only (0750), so "default"
means "in the shipped zone file" (/usr/lib/firewalld/zones/<zone>.xml) and everything else the zone allows at runtime
is "added". Changes go through /usr/libexec/bugos-firewall-root (polkit org.bugos.firewall.*); the read-only
`listeners` action names the process and systemd unit behind every listening socket, which a normal user cannot see for
other users' processes.

Every step is one line in the journal (journalctl -t bugos-firewall); raw firewall-cmd output goes there at debug
priority, never on screen. Pure Python without Qt: the root helper imports it for its checks.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

FIREWALLD_LIB = Path(os.environ.get("BUGOS_FIREWALLD_LIB", "/usr/lib/firewalld"))
HELPER = "/usr/libexec/bugos-firewall-root"
# Interfaces BugOS itself binds to a zone: the Android bridge sits in 'trusted' (bugos-android-root). They are no
# network connection of the user, and Restore defaults puts them back.
BUGOS_INTERFACES = {"waydroid0": "trusted"}
# Nor are the inner networks that libvirt, docker and podman make for virtual machines and containers.
INNER_INTERFACE = re.compile(r"virbr|vnet\d|veth|docker\d|podman\d|br-[0-9a-f]{12}$")
SAMPLE = bool(os.environ.get("BUGOS_INSTELLINGEN_VOORBEELD"))

ZONE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_+-]{0,63}$")
SERVICE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}$")
PORT_SPEC = re.compile(r"^([0-9]{1,5})(?:-([0-9]{1,5}))?/(tcp|udp|sctp|dccp)$")
# The rule at the end of firewalld's zones for a hotspot (nm-shared) and for virtual machines (libvirt): what is for this
# computer itself, and no service or port of the zone let in, is refused.
REFUSE_THE_REST = re.compile(r'^rule(?: priority="[0-9]+")? (?:reject|drop)\b')


# ------------------------------------------------------------------------------------------------ checks ---

def valid_zone(name: str) -> bool:
    return bool(ZONE_NAME.match(name or ""))


def valid_service(name: str) -> bool:
    return bool(SERVICE_NAME.match(name or ""))


def valid_port(spec: str) -> bool:
    """'22/tcp' or '1025-65535/udp': ports 1-65535, the range in order."""
    m = PORT_SPEC.match(spec or "")
    if not m:
        return False
    lo = int(m.group(1))
    hi = int(m.group(2) or lo)
    return 1 <= lo <= hi <= 65535


def valid_rule(kind: str, value: str) -> bool:
    return (kind == "service" and valid_service(value)) or (kind == "port" and valid_port(value))


# ------------------------------------------------------------------------------------------------ journal ---

def log(line: str, warning: bool = False, debug: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-firewall). BUGOS_FIREWALL_LOG: also to this file (tests)."""
    path = os.environ.get("BUGOS_FIREWALL_LOG")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-firewall", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_DEBUG if debug else syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never stops Settings
        pass


def run(*cmd: str, timeout: int = 20) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) in the C locale; (127, '', '') when the program is missing."""
    if not shutil.which(cmd[0]):
        return 127, "", ""
    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    env.pop("LANGUAGE", None)
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, env=env, errors="replace",
                           stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout or "", r.stderr or ""
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


def _short(text: str, n: int = 400) -> str:
    return " ".join(text.split())[-n:]


# ------------------------------------------------------------------------------------------------ data ---

@dataclass
class Rule:
    kind: str                       # 'service', 'port', 'all' (target ACCEPT) or 'rich' (rich rules, counted)
    value: str                      # service name, '1025-65535/tcp', '' or the number of rich rules
    default: bool                   # in the shipped zone file
    name: str = ""                  # a service's short name ('SSH')
    ports: list[tuple[int, int, str]] = field(default_factory=list)   # (low, high, protocol) it opens


@dataclass
class Zone:
    name: str
    short: str                      # 'Fedora Workstation'
    target: str = "default"         # default, ACCEPT, DROP, %%REJECT%%
    shipped: bool = True
    rules: list[Rule] = field(default_factory=list)


@dataclass
class Connection:
    name: str
    kind: str                       # nmcli's type: 802-11-wireless, 802-3-ethernet, vpn, wireguard, ...
    device: str
    zone: str


@dataclass
class Listener:
    proto: str                      # tcp or udp
    address: str
    port: int
    process: str = ""               # '' when the owner is not visible (another user's process, no root helper)
    pid: int = 0
    unit: str = ""                  # systemd unit (sshd.service, app-flatpak-com.valvesoftware.Steam-1234.scope)
    description: str = ""           # the unit's Description, for system services
    local: bool = False             # bound to loopback only


@dataclass
class Change:
    time: int                       # seconds since 1970
    action: str                     # 'add' or 'remove' (a rule), 'restore' (the defaults), 'on' or 'off' (the firewall)
    ok: bool
    rule: Rule | None = None


@dataclass
class Status:
    state: str                      # 'missing' (no firewalld), 'stopped' or 'running'
    default_zone: str = ""
    zones: dict[str, Zone] = field(default_factory=dict)
    connections: list[Connection] = field(default_factory=list)
    listeners: list[Listener] = field(default_factory=list)
    sources: dict[str, list[str]] = field(default_factory=dict)   # zone -> addresses put in it (--add-source)

    @property
    def on(self) -> bool:
        return self.state == "running"

    def network_zones(self) -> list[str]:
        """The zones of the network connections, else the default zone."""
        return list(dict.fromkeys(c.zone for c in self.connections if c.zone)) \
            or ([self.default_zone] if self.default_zone else [])

    def used_zones(self) -> list[str]:
        """The zones that apply now: those of the networks, and those for some addresses only."""
        return list(dict.fromkeys([*self.network_zones(), *self.sources]))


# ------------------------------------------------------------------------------------------------ parsing ---

def parse_port(spec: str) -> tuple[int, int, str] | None:
    m = PORT_SPEC.match(spec.strip())
    if not m:
        return None
    lo = int(m.group(1))
    return lo, int(m.group(2) or lo), m.group(3)


def parse_active_zones(text: str, what: str = "interfaces") -> dict[str, list[str]]:
    """firewall-cmd --get-active-zones -> {zone: [interface, ...]}, or with what="sources" its addresses. Header lines
    may end in '(default)'/'(active)'."""
    zones: dict[str, list[str]] = {}
    current = ""
    for line in text.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            current = line.split()[0]
            zones.setdefault(current, [])
        elif current and line.strip().startswith(what + ":"):
            zones[current] += line.split(":", 1)[1].split()
    return zones


def parse_info_zone(text: str) -> dict[str, list[str]]:
    """firewall-cmd --info-zone=Z -> {'services': [...], 'ports': [...], 'target': [...], 'rich rules': [...], ...}."""
    info: dict[str, list[str]] = {}
    key = ""
    for line in text.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            info["name"] = [line.split()[0]]
            continue
        if line.startswith("\t"):
            if key == "rich rules":
                info[key].append(line.strip())
            continue
        if ":" in line:
            key, rest = line.strip().split(":", 1)
            info[key] = rest.split() if key != "rich rules" else ([rest.strip()] if rest.strip() else [])
    return info


def _xml(path: Path) -> ET.Element | None:
    try:
        return ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None


def shipped_zone(name: str) -> dict | None:
    """The zone as firewalld ships it: {'short', 'target', 'services', 'ports'}; None for a zone not shipped."""
    if not valid_zone(name):
        return None
    root = _xml(FIREWALLD_LIB / "zones" / f"{name}.xml")
    if root is None:
        return SAMPLE_ZONES.get(name) if SAMPLE else None
    return {"short": (root.findtext("short") or name).strip(), "target": root.get("target", "default"),
            "services": [s.get("name", "") for s in root.findall("service")],
            "ports": [f"{p.get('port')}/{p.get('protocol')}" for p in root.findall("port")]}


def shipped_policy(name: str) -> bool:
    return valid_zone(name) and (FIREWALLD_LIB / "policies" / f"{name}.xml").is_file()


_SERVICES: dict[str, tuple[str, list[tuple[int, int, str]]]] = {}


def service(name: str, depth: int = 0) -> tuple[str, list[tuple[int, int, str]]]:
    """(short name, ports) of a firewalld service, with the ports of the services it includes."""
    if name in _SERVICES:
        return _SERVICES[name]
    short, ports, includes = name, [], []
    root = _xml(FIREWALLD_LIB / "services" / f"{name}.xml") if valid_service(name) else None
    if root is not None:
        short = (root.findtext("short") or name).strip()
        ports = [p for p in (parse_port(f"{x.get('port')}/{x.get('protocol')}") for x in root.findall("port")) if p]
        includes = [x.get("service", "") for x in root.findall("include")]
    elif SAMPLE and name in SAMPLE_SERVICES:
        short, specs, includes = SAMPLE_SERVICES[name]
        ports = [p for p in (parse_port(x) for x in specs) if p]
    elif valid_service(name) and not SAMPLE:
        # A service defined in /etc/firewalld/services (root-only): ask firewalld.
        code, out, _err = run("firewall-cmd", f"--info-service={name}")
        if code == 0:
            info = parse_info_zone(out)
            ports = [p for p in (parse_port(x) for x in info.get("ports", [])) if p]
            includes = info.get("includes", [])
    if depth < 3:
        for inc in includes:
            ports += service(inc, depth + 1)[1]
    _SERVICES[name] = (short, ports)
    return _SERVICES[name]


def rule_of(kind: str, value: str, default: bool = False) -> Rule:
    """The rule for a service or for a valid port."""
    if kind == "service":
        return Rule(kind, value, default, *service(value))
    return Rule(kind, value, default, value, [parse_port(value)])


def rich_ports(rule: str) -> list[tuple[int, int, str]]:
    """The ports on which a rich rule lets others in: a port, a service, or all of them (for an address)."""
    words = re.sub(r'"[^"]*"', "", rule).split()
    if "accept" not in words:
        return []
    port = re.search(r' port port="([^"]+)" protocol="([^"]+)"', rule)
    name = re.search(r' service name="([^"]+)"', rule)
    if port or name:
        return [p for p in [parse_port(f"{port[1]}/{port[2]}")] if p] if port else service(name[1])[1]
    other = {"source-port", "forward-port", "protocol", "masquerade", "icmp-block", "icmp-type", "tcp-mss-clamp"}
    return [] if other & set(words) else [(1, 65535, "tcp"), (1, 65535, "udp")]


def zone_from_info(name: str, info: dict[str, list[str]]) -> Zone:
    """The zone as it runs now, each rule marked default (in the shipped file) or added."""
    shipped = shipped_zone(name)
    zone = Zone(name, shipped["short"] if shipped else name, (info.get("target") or ["default"])[0],
                shipped is not None)
    rich = [r for r in info.get("rich rules", []) if not REFUSE_THE_REST.match(r)]
    if zone.target == "ACCEPT" and len(rich) < len(info.get("rich rules", [])):
        zone.target = "default"   # ACCEPT is then only about what goes through to another computer
    base_services = set(shipped["services"]) if shipped else set()
    base_ports = set(shipped["ports"]) if shipped else set()
    if zone.target == "ACCEPT":
        zone.rules.append(Rule("all", "", bool(shipped) and shipped["target"] == "ACCEPT"))
    zone.rules += [rule_of("service", s, s in base_services) for s in info.get("services", [])]
    zone.rules += [rule_of("port", p, p in base_ports) for p in info.get("ports", []) if parse_port(p)]
    if rich:
        zone.rules.append(Rule("rich", str(len(rich)), False, ports=[p for r in rich for p in rich_ports(r)]))
    return zone


def parse_nmcli_active(text: str) -> list[tuple[str, str, str]]:
    """nmcli -t -f NAME,TYPE,DEVICE connection show --active -> [(name, type, device)]; '\\:' is a ':' in a name."""
    out = []
    for line in text.splitlines():
        fields, cur, i = [], "", 0
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                cur += line[i + 1]
                i += 2
                continue
            if line[i] == ":":
                fields.append(cur)
                cur = ""
            else:
                cur += line[i]
            i += 1
        fields.append(cur)
        if len(fields) == 3 and fields[0]:
            out.append((fields[0], fields[1], fields[2]))
    return out


def _is_loopback(host: str) -> bool:
    host = host.strip("[]").split("%", 1)[0]
    if host in ("*", ""):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host == "localhost"
    mapped = getattr(ip, "ipv4_mapped", None)
    return ip.is_loopback or bool(mapped and mapped.is_loopback)


_USERS = re.compile(r'\("([^"]*)",pid=(\d+)')


def parse_ss(text: str) -> list[Listener]:
    """ss -tulpnH -> listeners. Columns: netid, state, recv-q, send-q, local address:port, peer, [users:((...))]."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0] not in ("tcp", "udp"):
            continue
        local = parts[4]
        host, _, port = local.rpartition(":")
        if not port.isdigit() or int(port) == 0:
            continue
        m = _USERS.search(line)
        out.append(Listener(parts[0], host, int(port), m.group(1) if m else "", int(m.group(2)) if m else 0,
                            local=_is_loopback(host)))
    return out


def unit_of(pid: int, proc: Path = Path("/proc")) -> str:
    """The systemd unit a process runs in, from /proc/<pid>/cgroup ('' when not readable)."""
    if pid <= 0:
        return ""
    try:
        text = (proc / str(pid) / "cgroup").read_text()
    except OSError:
        return ""
    for line in text.splitlines():
        path = line.split(":", 2)[-1]
        for part in reversed(path.split("/")):
            if part.endswith((".service", ".scope")) and not part.startswith("user@") \
                    and not part.startswith("session-"):
                return part
    return ""


# ------------------------------------------------------------------------------------------------ reading ---

# The bus says who is there: every account may ask that, and the answer comes at once. `firewall-cmd --state` reads a
# D-Bus property of firewalld, for which its polkit wants an administrator's password (FirewallD1.config), and every
# firewall-cmd waits ten seconds for a firewalld that is off.
RUNNING = ("busctl", "--system", "--timeout=5", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
           "org.freedesktop.DBus", "NameHasOwner", "s", "org.fedoraproject.FirewallD1")


def running(ask=run) -> bool:
    """Is firewalld there? It takes its name when its rules are in place. ask: run() or another way to start a
    program that gives (exit code, output, ...)."""
    code, out = ask(*RUNNING, timeout=10)[:2]
    return code == 0 and out.split() == ["b", "true"]


def state() -> str:
    """'missing' (firewalld not installed), 'stopped' or 'running'."""
    if SAMPLE:
        import bugos_config as _c
        return "running" if _c._VB.setdefault("firewall", True) else "stopped"
    if not shutil.which("firewall-cmd"):
        return "missing"
    return "running" if running() else "stopped"


def listeners() -> list[Listener]:
    """Every listening TCP and UDP socket. Through the root helper's read-only action (polkit: the active session,
    no password) so system services have names; without it, ss as this user (others' processes stay unnamed)."""
    if SAMPLE:
        return [Listener(**x) for x in _sample()["listeners"]]
    if shutil.which("pkexec") and os.access(HELPER, os.X_OK):
        code, out, err = run("pkexec", HELPER, "listeners", timeout=30)
        if code == 0:
            try:
                return [Listener(**x) for x in json.loads(out)]
            except (ValueError, TypeError):
                pass
        log(f"listeners: helper exit {code}, falling back to ss as this user", debug=True)
        log(f"listeners: helper said: {_short(err)}", debug=True)
    code, out, _err = run("ss", "-tulpnH", timeout=10)
    found = parse_ss(out) if code == 0 else []
    for x in found:
        x.unit = unit_of(x.pid)
    return found


def connections(active: dict[str, list[str]], default_zone: str) -> list[Connection]:
    code, out, _err = run("nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active", timeout=10)
    if code != 0:
        return []
    zone_of = {iface: z for z, ifaces in active.items() for iface in ifaces}
    found = []
    for name, kind, device in parse_nmcli_active(out):
        if kind == "loopback" or device in BUGOS_INTERFACES or device == "lo" or INNER_INTERFACE.match(device):
            continue
        found.append(Connection(name, kind, device, zone_of.get(device, default_zone)))
    return found


def zones_now() -> Status:
    """The zones that apply now with what they let in, of a firewall that is on (its listeners are not read)."""
    with ThreadPoolExecutor(4) as pool:
        dz, az = pool.map(lambda q: run("firewall-cmd", q)[1], ("--get-default-zone", "--get-active-zones"))
        default_zone = dz.strip()
        result = Status("running", default_zone, connections=connections(parse_active_zones(az), default_zone),
                        sources={z: a for z, a in parse_active_zones(az, "sources").items() if a})
        names = [z for z in result.used_zones() if valid_zone(z)]
        for z, (code, out, err) in zip(names, pool.map(lambda z: run("firewall-cmd", f"--info-zone={z}"), names)):
            if code == 0:
                result.zones[z] = zone_from_info(z, parse_info_zone(out))
            else:
                log(f"info-zone {z}: exit {code} {_short(err)}", warning=True)
    return result


def status() -> Status:
    """Everything the page shows."""
    if SAMPLE:
        return _sample_status()
    st = state()
    if st == "missing":
        return Status("missing", listeners=listeners())
    with ThreadPoolExecutor(1) as pool:
        lst = pool.submit(listeners)
        result = zones_now() if st == "running" else Status("stopped")
        result.listeners = lst.result()
    return result


def open_ports(zone: Zone) -> list[tuple[int, int, str]]:
    return [p for r in zone.rules for p in r.ports]


def reach(listener: Listener, st: Status) -> str:
    """'local' (loopback only), 'allowed' (others can reach it, all or some of them) or 'blocked' (the firewall stops
    it). What was opened in a zone also counts when the zone turns away the rest (drop, block)."""
    if listener.local:
        return "local"
    if not st.on:
        return "allowed"
    for name in st.used_zones():
        z = st.zones.get(name)
        if z is None:
            continue
        if z.target == "ACCEPT":
            return "allowed"
        if any(lo <= listener.port <= hi and proto == listener.proto for lo, hi, proto in open_ports(z)):
            return "allowed"
    return "blocked"


def users_of(rule: Rule, st: Status) -> list[Listener]:
    """The listeners the network reaches through this rule."""
    return [x for x in st.listeners if not x.local
            and any(lo <= x.port <= hi and proto == x.proto for lo, hi, proto in rule.ports)]


def change_of(line: str, time: int = 0) -> Change | None:
    """The change of which this line of the journal says what came of it; None for every other line (a step, the same
    thing said twice, nothing changed)."""
    line = re.sub(r" \(uid [^)]*\)$", "", line)
    if m := re.fullmatch(r"remove-rule (\S+) (service|port) (\S+): (removed|still there)", line):
        ok = valid_zone(m[1]) and valid_rule(m[2], m[3])
        return Change(time, "remove", m[4] == "removed", rule_of(m[2], m[3])) if ok else None
    if m := re.fullmatch(r"phone-link (on|off): (?!the firewall)(.+?)(, \d+ step\(s\) failed)?", line):
        action = "add" if m[1] == "on" else "remove"
        return Change(time, action, not m[3], rule_of("service", "bugos-phone-link")) if m[3] or m[2] != "no change" \
            else None
    if m := re.fullmatch(r"restore-defaults: (?:(done)|done with \d+ failed step\(s\)|.*, stopped)", line):
        return Change(time, "restore", bool(m[1]))
    m = re.fullmatch(r"firewall (on|off): (done|failed)", line)
    return Change(time, m[1], m[2] == "done") if m else None


def recent_changes(n: int = 20) -> list[Change]:
    """The last changes of the firewall, from the journal, newest first."""
    if SAMPLE:
        return [change_of("restore-defaults: done", 1765900800),
                change_of("remove-rule FedoraWorkstation port 27036/tcp: removed", 1765814400)]
    code, out, _err = run("journalctl", "-t", "bugos-firewall", "-p", "info", "-n", "200", "-o", "json", "--no-pager",
                          timeout=15)
    found = []
    for line in out.splitlines() if code == 0 else []:
        try:
            e = json.loads(line)
            change = change_of(e["MESSAGE"], int(e["__REALTIME_TIMESTAMP"]) // 1_000_000)
        except (ValueError, TypeError, KeyError):
            continue
        if change:
            found.append(change)
    return found[:-n - 1:-1]


# ------------------------------------------------------------------------------------------------ changes ---

def _helper(*args: str, timeout: int = 180) -> int:
    code, out, err = run("pkexec", HELPER, *args, timeout=timeout)
    log(f"{' '.join(args)}: helper exit {code}", warning=code not in (0, 126))
    if out.strip() or err.strip():
        log(f"{' '.join(args)}: {_short(out + ' ' + err)}", debug=True)
    return code


def remove_rule(zone: str, kind: str, value: str) -> str:
    """Remove an added rule (permanent and now). 'ok', 'cancelled' (the password dialog was closed) or 'failed'."""
    if not valid_zone(zone) or not valid_rule(kind, value):
        return "failed"
    if SAMPLE:
        added = _sample()["added"]
        if (kind, value) in added:
            added.remove((kind, value))
        return "ok"
    code = _helper("remove-rule", zone, kind, value)
    return "ok" if code == 0 else "cancelled" if code == 126 else "failed"


def restore_defaults() -> str:
    """Restore defaults: every zone and policy as shipped, the image's default zone, the firewall on.
    'ok', 'cancelled' or 'failed'."""
    if SAMPLE:
        import bugos_config as _c
        _c._VB["firewall"] = True
        _sample()["added"].clear()
        return "ok"
    code = _helper("restore-defaults", timeout=300)
    return "ok" if code == 0 else "cancelled" if code == 126 else "failed"


# ------------------------------------------------------------------------------------------------ sample ---
# BUGOS_INSTELLINGEN_VOORBEELD=1 (screenshots, tests): Fedora Workstation on the Wi-Fi network "Home", its default
# rules plus KDE Connect added, and a few apps listening (Steam, KDE Connect, printing on this computer only, network
# discovery, NetworkManager's DHCP client on a port the zone blocks). As in the image, the zone has no SSH and no
# open range 1025-65535, and lets Steam in on the local network (build.sh).

# firewalld's own files, for sample mode on a computer without firewalld (CI, a developer's machine).
SAMPLE_ZONES = {"FedoraWorkstation": {"short": "Fedora Workstation", "target": "default",
                                      "services": ["dhcpv6-client", "samba-client", "bugos-steam"],
                                      "ports": []}}
SAMPLE_SERVICES = {"ssh": ("SSH", ["22/tcp"], []), "dhcpv6-client": ("DHCPv6 Client", ["546/udp"], []),
                   "samba-client": ("Samba Client", ["138/udp"], ["netbios-ns"]),
                   "netbios-ns": ("NetBIOS NS", ["137/udp"], []),
                   "kdeconnect": ("KDE Connect", ["1714-1764/tcp", "1714-1764/udp"], []),
                   "bugos-steam": ("Steam (local network)", ["27031-27036/udp", "27036-27037/tcp", "27040/tcp"], [])}


def _sample() -> dict:
    import bugos_config as _c
    return _c._VB.setdefault("firewall_sample", {
        "added": [("service", "kdeconnect")],
        "listeners": [
            {"proto": "tcp", "address": "0.0.0.0", "port": 27036, "process": "steam", "pid": 4120,
             "unit": "app-steam@autostart.service"},
            {"proto": "udp", "address": "0.0.0.0", "port": 27036, "process": "steam", "pid": 4120,
             "unit": "app-steam@autostart.service"},
            {"proto": "tcp", "address": "127.0.0.1", "port": 57343, "process": "steam", "pid": 4120,
             "unit": "app-steam@autostart.service", "local": True},
            {"proto": "tcp", "address": "*", "port": 1716, "process": "kdeconnectd", "pid": 2210,
             "unit": "app-org.kde.kdeconnect.daemon@autostart.service"},
            {"proto": "udp", "address": "*", "port": 1716, "process": "kdeconnectd", "pid": 2210,
             "unit": "app-org.kde.kdeconnect.daemon@autostart.service"},
            {"proto": "tcp", "address": "127.0.0.1", "port": 631, "process": "cupsd", "pid": 1180,
             "unit": "cups.service", "description": "CUPS Scheduler", "local": True},
            {"proto": "tcp", "address": "[::1]", "port": 631, "process": "cupsd", "pid": 1180,
             "unit": "cups.service", "description": "CUPS Scheduler", "local": True},
            {"proto": "udp", "address": "0.0.0.0", "port": 5353, "process": "avahi-daemon", "pid": 905,
             "unit": "avahi-daemon.service", "description": "Avahi mDNS/DNS-SD Stack"},
            {"proto": "udp", "address": "0.0.0.0", "port": 68, "process": "NetworkManager", "pid": 870,
             "unit": "NetworkManager.service", "description": "Network Manager"},
        ]})


def _sample_status() -> Status:
    import bugos_config as _c
    s = _sample()
    lst = [Listener(**x) for x in s["listeners"]]
    if not _c._VB.setdefault("firewall", True):
        return Status("stopped", listeners=lst)
    info = {"target": ["default"], "services": ["dhcpv6-client", "samba-client", "bugos-steam"], "ports": []}
    for kind, value in s["added"]:
        info["services" if kind == "service" else "ports"].append(value)
    zone = zone_from_info("FedoraWorkstation", info)
    return Status("running", "FedoraWorkstation", {"FedoraWorkstation": zone},
                  [Connection(_c._VB.get("verbonden") or "Home", "802-11-wireless", "wlp2s0", "FedoraWorkstation")],
                  lst)
