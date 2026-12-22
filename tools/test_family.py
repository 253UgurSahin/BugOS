#!/usr/bin/env python3
"""Test of Settings > Account and privacy > Family: the backend (bugos_family), the root helper
(/usr/libexec/bugos-family-root) with its screen time tick, and the page (bugos_settings_family), against fake
loginctl, runuser, nmcli, pkexec, systemctl and resolvectl on PATH. No root needed; nothing on the computer changes.

What we check:
  - the weekday spec ('mo=120@0700-2100,...'): round trip, and every malformed spec refused;
  - the time left: the daily limit, the end of the allowed hours, outside the hours, no limit;
  - pam_time's file: the allowed hours per weekday, a day whose limit is reached refused, nothing for limits off;
  - Family-safe DNS: the resolved drop-in (DNS-over-TLS names, Domains=~.), reading it back, and which connections
    route every name to their own DNS (a '~.' domain, a negative priority, a full-tunnel VPN; not a plain manual DNS);
  - the helper: refuses without root and every bad argument (exit 2) before anything runs, refuses an administrator or
    a system account (exit 3), adds and changes a child, removes one (the account stays), writes and deletes the DNS
    drop-in and reloads resolved, and logs every step;
  - the tick: an active, unlocked session counts, a locked one does not (locked: the lock screen really runs, not only
    logind's hint, which a child may set), a gap (suspend) does not; notifications at 5
    and 1 minutes in the child's language; at the limit the sessions lock, unlocked again they end; past the limit and
    outside the hours sign-in is refused (pam_time file); a new day starts at 0; limits off only count;
  - Console mode (no lock screen, no desktop notifications): Steam shows the same warnings, and the session ends five
    minutes after the limit;
  - a child whose account is gone, or who is an administrator now, leaves Family (tick, bugos-account-cleanup), and the
    page never shows it;
  - the timer: starts with the first child, stops with the last one (removed, without an account, an administrator), never
    starts without children, and writes no lines of its own every minute;
  - the page (preview data): today's screen time per child, Screen time saves through the backend, Add an existing
    account, Remove from family, Family-safe DNS with the dependency line for a connection with its own DNS, and the
    backend's pkexec calls outside preview.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_family.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
HELPER = ROOT / "system_files/usr/libexec/bugos-family-root"
TMP = Path(tempfile.mkdtemp(prefix="bugos-family-test-"))
BIN = TMP / "bin"
STATE = TMP / "fake.json"
CALLS = TMP / "calls.log"
LOG = TMP / "journal.log"
BIN.mkdir(parents=True)
(TMP / "accounts").mkdir()
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.update(HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "home/.config"), LC_ALL="en_US.UTF-8",
                  LANGUAGE="en", BUGOS_FAMILY_DIR=str(TMP / "var/family"),
                  BUGOS_FAMILY_TIME_CONF=str(TMP / "etc/security/bugos-family-time.conf"),
                  BUGOS_FAMILY_REFUSED=str(TMP / "etc/security/bugos-family-refused.txt"),
                  BUGOS_FAMILY_RESOLVED=str(TMP / "etc/resolved.conf.d/60-bugos-family-dns.conf"),
                  BUGOS_FAMILY_RESOLVED_RUN=str(TMP / "run/resolve"), BUGOS_FAMILY_LOG=str(LOG),
                  BUGOS_FAMILY_ACCOUNTS=str(TMP / "accounts"), BUGOS_FAMILY_LOCALE=str(TMP / "locale.conf"),
                  BUGOS_FAMILY_PROC=str(TMP / "proc"),
                  FAKE_STATE=str(STATE), FAKE_CALLS=str(CALLS),
                  PATH=f"{BIN}:{os.environ.get('PATH', '/usr/bin:/bin')}")
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ------------------------------------------------------------------------------------------------- fakes ---
# loginctl answers from FAKE_STATE {"sessions": {user: [{Id, Active, LockedHint, Class, State}]}} and records lock and
# terminate; every fake writes its command line to FAKE_CALLS. Locking also starts the lock screen (lock_screen() below:
# its processes in a /proc of our own).
FAKE = '''#!/usr/bin/env python3
import json, os, sys
name = os.path.basename(sys.argv[0])
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write(json.dumps([name] + sys.argv[1:]) + "\\n")
try:
    state = json.load(open(os.environ["FAKE_STATE"]))
except (OSError, ValueError):
    state = {}
a = sys.argv[1:]
if name == "loginctl":
    s = state.get("sessions", {})
    if a[:1] == ["show-user"]:
        if a[1] not in s:
            sys.exit(1)
        print(" ".join(x["Id"] for x in s[a[1]]))
    elif a[:1] == ["show-session"]:
        for sessions in s.values():
            for x in sessions:
                if x["Id"] == a[1]:
                    for k, v in x.items():
                        print(f"{k}={v}")
                    sys.exit(0)
        sys.exit(1)
    elif a[:1] == ["lock-session"]:
        for sessions in s.values():
            for x in sessions:
                if x["Id"] == a[1]:
                    x["LockedHint"] = "yes"
        json.dump(state, open(os.environ["FAKE_STATE"], "w"))
        if not os.path.islink(os.environ["BUGOS_FAMILY_PROC"]):
            os.symlink("proc.locked", os.environ["BUGOS_FAMILY_PROC"])
    elif a[:1] == ["terminate-user"]:
        s.pop(a[1], None)
        json.dump(state, open(os.environ["FAKE_STATE"], "w"))
elif name == "nmcli":
    conns = state.get("nmcli", [])
    if "--active" in a:
        for c in conns:
            print(c["name"].replace(":", "\\\\:") + ":" + c["uuid"] + ":" + c["type"])
    else:
        for c in conns:
            if c["uuid"] == a[-1]:
                for k, v in c["values"].items():
                    print(k + ":" + v)
elif name == "pkexec":
    sys.exit(state.get("pkexec_exit", 0))
elif name == "systemctl":
    sys.exit(state.get("systemctl_exit", 0))
'''
for name in ("loginctl", "runuser", "nmcli", "pkexec", "systemctl", "resolvectl"):
    (BIN / name).write_text(FAKE)
    (BIN / name).chmod(0o755)


def process(root: Path, pid: int, exe: str, parent: int, uid: int, *open_files: str) -> None:
    """One process in a /proc of our own: exe, status (Uid, PPid) and its open files."""
    p = root / str(pid)
    (p / "fd").mkdir(parents=True)
    (p / "exe").symlink_to(exe)
    (p / "status").write_text(f"Name:\t{Path(exe).name[:15]}\nPid:\t{pid}\nPPid:\t{parent}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
    for i, name in enumerate(open_files):
        (p / "fd" / str(i)).symlink_to(name)


def lock_screen(root: Path, uid: int = 1001, kwin: str = "/usr/bin/kwin_wayland",
                devices: tuple[str, ...] = ("/dev/dri/card1", "/dev/input/event3")) -> None:
    """KDE's lock screen as it runs on a computer: started by the KWin that reads the keyboard and the mouse."""
    process(root, 900, kwin, 1, uid, "/dev/null", *devices)
    process(root, 950, "/usr/libexec/kscreenlocker_greet", 900, uid, "/dev/null")
    process(root, 960, "/usr/bin/konsole", 1, uid)


def unlock() -> None:
    """The lock screen is gone."""
    if (TMP / "proc").is_symlink():
        (TMP / "proc").unlink()


lock_screen(TMP / "proc.locked")


def set_state(**kw) -> None:
    data = json.loads(STATE.read_text()) if STATE.exists() else {}
    data.update(kw)
    STATE.write_text(json.dumps(data))


def calls(name: str | None = None) -> list[list[str]]:
    if not CALLS.exists():
        return []
    out = [json.loads(line) for line in CALLS.read_text().splitlines()]
    return [c for c in out if name is None or c[0] == name]


def reset_calls() -> None:
    CALLS.write_text("")


import bugos_family as fam  # noqa: E402

# ------------------------------------------------------------------------------------------------- the spec ---
school = fam.Day(120, 7 * 60, 21 * 60)
weekend = fam.Day(None, 0, fam.FULL_DAY)
days = [school] * 5 + [weekend] * 2
spec = fam.format_days(days)
check(spec == "mo=120@0700-2100,tu=120@0700-2100,we=120@0700-2100,th=120@0700-2100,fr=120@0700-2100,"
              "sa=-@0000-2400,su=-@0000-2400", f"spec: one entry per weekday, Monday first ({spec[:40]}…)")
check(fam.parse_days(spec) == days, "spec: parse(format(days)) is the same days")
bad_specs = ["", spec.replace("sa=", "mo="), spec + ",mo=1@0000-2400", spec.replace("0700-2100", "2100-0700", 1),
             spec.replace("120@", "1441@", 1), spec.replace("0700", "0760", 1), spec.replace("2100", "2401", 1),
             spec.replace("mo=120", "mo=abc"), spec.replace(",", ";"), "mo=120@0700-2100"]
check(all(fam.parse_days(s) is None for s in bad_specs), "spec: every malformed spec is refused")
check(fam.valid_user("anna") and not fam.valid_user("root") and not fam.valid_user("../x") and not fam.valid_user("A"),
      "user names: a login name, never root, no path or capitals")

# ------------------------------------------------------------------------------------------------- time left ---
wed = datetime(2026, 12, 16, 20, 0)   # a Wednesday
check(wed.weekday() == 2, "the test's Wednesday is a Wednesday")
check(fam.remaining(school, 30 * 60, wed) == 60 * 60, "time left: the end of the allowed hours comes first (1 h)")
check(fam.remaining(school, 110 * 60, wed) == 10 * 60, "time left: the daily limit comes first (10 min)")
check(fam.remaining(school, 0, wed.replace(hour=6)) == 0 and fam.remaining(school, 0, wed.replace(hour=21)) == 0,
      "time left: 0 before and after the allowed hours")
check(fam.remaining(weekend, 10 ** 6, wed) is None, "time left: no limit, all day: none")
check(fam.remaining(school, 200 * 60, wed) == 0, "time left: never below 0")
check(fam.duration_text(85 * 60 + 59) == (1, 25), "duration: whole minutes")

# ------------------------------------------------------------------------------------------------- pam_time ---
kids = {"anna": fam.Child("anna", True, days), "ben": fam.Child("ben", False, days),
        "cas": fam.Child("cas", True, [weekend] * 7)}
conf = fam.time_conf_text(kids, {"anna": 2, "cas": 2})
lines = [x for x in conf.splitlines() if not x.startswith("#")]
check(lines == ["*;*;anna;Mo0700-2100|Tu0700-2100|We0700-2100|Th0700-2100|Fr0700-2100|Sa0000-2400|Su0000-2400",
                "*;*;anna;!We0000-2400", "*;*;cas;!We0000-2400"],
      f"pam_time: allowed hours per weekday, today refused at the limit, nothing for limits off ({lines})")
check(fam.time_conf_text({}, {}) == (ROOT / "system_files/etc/security/bugos-family-time.conf").read_text(),
      "pam_time: the shipped file is what the tick writes without children (no rewrite at the first tick)")

# B142: pam_time refuses without a word, and the sign-in screen then said that the password is wrong. The line after it in
# the PAM files says why; whoever may sign in skips that line. (build_files/style.sh, 4h, here on files of our own.)
style = (ROOT / "build_files/style.sh").read_text(encoding="utf-8").split("# 4h. Family", 1)[1]
loop = style[style.index("for pam_naam in"):style.index("\ndone\n") + 6]
pam_dir = TMP / "pam.d"
pam_dir.mkdir()
for name in ("sddm", "sddm-autologin"):
    (pam_dir / name).write_text("account     include       password-auth\n")
for _ in range(2):       # a second build on top of the first changes nothing
    subprocess.run(["bash", "-euo", "pipefail", "-c", loop.replace("/etc/pam.d", str(pam_dir))], check=True)
stack = [x.split() for x in (pam_dir / "sddm").read_text().splitlines()]
check(len(stack) == 3 and stack[1] == ["account", "[success=1", "perm_denied=bad", "default=1]", "pam_time.so",
                                       "conffile=/etc/security/bugos-family-time.conf"]
      and stack[2] == ["account", "optional", "pam_echo.so", "file=/etc/security/bugos-family-refused.txt"]
      and '"/etc/security/bugos-family-refused.txt"' in (PY / "bugos_family.py").read_text(),
      f"pam_time: who is refused gets the reason (the next line), everyone else skips it ({stack[1:]})")
# B164: an automatic sign-in that is refused was a switch to Console mode; its one-time sign-in must not wait for a moment
# at which the child is allowed again.
auto = [x.split() for x in (pam_dir / "sddm-autologin").read_text().splitlines()]
check(auto == [stack[0], [x.replace("=1", "=2") for x in stack[1]], stack[2],
               ["account", "optional", "pam_exec.so", "quiet", "/usr/libexec/bugos-console-root", "autologin-refused"]],
      f"pam_time: a refused automatic sign-in is taken back too, everyone else skips both lines ({auto[1:]})")

# ------------------------------------------------------------------------------------------------- DNS ---
text = fam.resolved_text("cloudflare")
check("DNS=1.1.1.3#family.cloudflare-dns.com 1.0.0.3#family.cloudflare-dns.com "
      "2606:4700:4700::1113#family.cloudflare-dns.com" in text and "DNSOverTLS=opportunistic" in text
      and "Domains=~." in text and text.startswith("#") and "[Resolve]" in text,
      "resolved drop-in: the family resolvers with their TLS name, DNS-over-TLS, every name (~.)")
check(all(len(p.addresses) == 4 and p.tls_name for p in fam.PROVIDERS.values())
      and set(fam.PROVIDERS) == {"cloudflare", "adguard", "cleanbrowsing"},
      "providers: Cloudflare for Families, AdGuard Family, CleanBrowsing Family, each with IPv4 and IPv6")
drop = Path(os.environ["BUGOS_FAMILY_RESOLVED"])
check(fam.dns_provider(drop) == "off", "DNS: no drop-in is off")
drop.parent.mkdir(parents=True)
for key in fam.PROVIDERS:
    drop.write_text(fam.resolved_text(key))
    check(fam.dns_provider(drop) == key, f"DNS: the drop-in reads back as {key}")
drop.unlink()
check(not fam.dns_available(), "DNS: hidden without systemd-resolved")
Path(os.environ["BUGOS_FAMILY_RESOLVED_RUN"]).mkdir(parents=True)
(Path(os.environ["BUGOS_FAMILY_RESOLVED_RUN"]) / "stub-resolv.conf").write_text("")
check(fam.dns_available(), "DNS: available with systemd-resolved's stub")
check(fam.routes_all_dns("802-11-wireless", {"ipv4.dns-search": "~.,lan"})
      and fam.routes_all_dns("802-3-ethernet", {"ipv6.dns-priority": "-50"})
      and fam.routes_all_dns("vpn", {"ipv4.never-default": "no"})
      and not fam.routes_all_dns("vpn", {"ipv4.never-default": "yes"})
      and not fam.routes_all_dns("802-11-wireless", {"ipv4.dns-search": "lan", "ipv4.dns-priority": "0"}),
      "DNS bypass: '~.', a negative priority or a full-tunnel VPN; not a split VPN or plain search domains")
set_state(nmcli=[{"name": "Home", "uuid": "u1", "type": "802-11-wireless",
                  "values": {"ipv4.dns-search": "lan", "ipv4.dns-priority": "0", "ipv6.dns-search": "",
                             "ipv6.dns-priority": "0", "ipv4.never-default": "no"}},
                 {"name": "Work: VPN", "uuid": "u2", "type": "vpn",
                  "values": {"ipv4.dns-search": "", "ipv4.dns-priority": "50", "ipv6.dns-search": "",
                             "ipv6.dns-priority": "50", "ipv4.never-default": "no"}}])
check(fam.dns_bypass() == "Work: VPN", "DNS bypass: nmcli's active connections, an escaped ':' in a name")
set_state(nmcli=[])
check(fam.dns_bypass() == "", "DNS bypass: none")

# ------------------------------------------------------------------------------------------------- the helper ---
_ld = importlib.machinery.SourceFileLoader("family_root", str(HELPER))
_sp = importlib.util.spec_from_loader("family_root", _ld)
helper = importlib.util.module_from_spec(_sp)
_ld.exec_module(helper)
check(helper.fam is fam, "helper: uses bugos_family from the same folder")
check(os.access(HELPER, os.X_OK) and HELPER.read_text().startswith("#!/usr/bin/python3"),
      "helper: executable, /usr/bin/python3")
if os.geteuid() != 0:
    check(helper.main(["tick"]) == 2, "helper: refuses without root (run through pkexec)")
helper.os.geteuid = lambda: 0


class Pw:
    def __init__(self, name, uid, shell="/bin/bash", gid=None):
        self.pw_name, self.pw_uid, self.pw_shell, self.pw_gid = name, uid, shell, gid if gid is not None else uid


USERS = {"anna": Pw("anna", 1001), "ben": Pw("ben", 1002), "papa": Pw("papa", 1000), "svc": Pw("svc", 990),
         "nobody2": Pw("nobody2", 1500, "/sbin/nologin")}


class FakePwd:
    @staticmethod
    def getpwnam(name):
        if name not in USERS:
            raise KeyError(name)
        return USERS[name]


class FakeGrp:
    class G:
        gr_mem = ["papa"]
        gr_gid = 10

    @staticmethod
    def getgrnam(name):
        if name != "wheel":
            raise KeyError(name)
        return FakeGrp.G


helper.pwd, helper.grp = FakePwd, FakeGrp
fam.pwd, fam.grp = FakePwd, FakeGrp
helper.LOGIN_DEFS = TMP / "login.defs"
helper.LOGIN_DEFS.write_text("UID_MIN 1000\nUID_MAX 60000\n")
real_tick = fam.tick
ticks: list = []
fam.tick = lambda *a, **k: ticks.append(a) or 0

bad = [[], ["nope"], ["set-policy", "anna", "on"], ["set-policy", "Anna", "on", spec],
       ["set-policy", "anna", "maybe", spec], ["set-policy", "anna", "on", "mo=1"], ["remove-child", "../etc"],
       ["set-dns", "quad9"], ["set-dns"], ["tick", "now"]]
import contextlib  # noqa: E402
import io  # noqa: E402
with contextlib.redirect_stderr(io.StringIO()):
    codes = [helper.main(a) for a in bad]
check(all(c == 2 for c in codes) and not (TMP / "var/family/policy.json").exists(),
      f"helper: every bad action or argument is refused (exit 2) before anything runs ({codes})")
check(helper.main(["set-policy", "papa", "on", spec]) == 3 and helper.main(["set-policy", "svc", "on", spec]) == 3
      and helper.main(["set-policy", "nobody2", "on", spec]) == 3 and helper.main(["set-policy", "zed", "on", spec]) == 3
      and not (TMP / "var/family/policy.json").exists(),
      "helper: an administrator, a system account, an account without a login shell or no account: refused (exit 3)")
check(helper.main(["set-policy", "anna", "on", spec]) == 0 and fam.load_policy()["anna"].days == days
      and fam.load_policy()["anna"].enabled and len(ticks) == 1,
      "helper: set-policy makes anna a child with her screen time, then a tick applies it")
check(helper.main(["set-policy", "ben", "off", fam.format_days([weekend] * 7)]) == 0
      and set(fam.load_policy()) == {"anna", "ben"} and not fam.load_policy()["ben"].enabled,
      "helper: a second child, with limits off")
policy_file = TMP / "var/family/policy.json"
check(oct(policy_file.stat().st_mode & 0o777) == "0o644" and json.loads(policy_file.read_text())["format"] == 1,
      "helper: policy.json is 0644, format 1")
journal = LOG.read_text()
check("set-policy anna: added as a child" in journal and "refused, an administrator" in journal,
      "helper: every step is in the journal")
fam.usage_path("ben").parent.mkdir(parents=True, exist_ok=True)
fam.usage_path("ben").write_text("{}")
check(helper.main(["remove-child", "ben"]) == 0 and set(fam.load_policy()) == {"anna"}
      and not fam.usage_path("ben").exists() and helper.main(["remove-child", "ben"]) == 0,
      "helper: remove-child takes the limits and the screen time away (and again is fine)")
reset_calls()
check(helper.main(["set-dns", "adguard"]) == 0 and fam.dns_provider(drop) == "adguard"
      and ["systemctl", "try-reload-or-restart", "systemd-resolved.service"] in calls()
      and ["resolvectl", "flush-caches"] in calls(), "helper: set-dns writes the drop-in, reloads resolved, flushes")
check(helper.main(["set-dns", "off"]) == 0 and not drop.exists() and helper.main(["set-dns", "off"]) == 0,
      "helper: set-dns off deletes the drop-in (and again is fine)")
set_state(systemctl_exit=1)
check(helper.main(["set-dns", "cloudflare"]) == 1 and "resolved reload exit 1" in LOG.read_text(),
      "helper: a failed reload is a failure, in the journal")
set_state(systemctl_exit=0)
helper.main(["set-dns", "off"])
# B148: pkexec keeps the umask of the administrator. /etc/systemd/resolved.conf.d is not in the image: a folder that only
# root can enter would hide the filter from systemd-resolved and from Settings.
drop.parent.rmdir()
strict = os.umask(0o077)
helper.main(["set-dns", "adguard"])
os.umask(strict)
modes = [oct(p.stat().st_mode & 0o777) for p in (drop.parent, drop)]
check(modes == ["0o755", "0o644"], f"helper: everybody can read the filter, also with umask 077 ({modes})")
helper.main(["set-dns", "off"])
fam.tick = real_tick

# B156: who may do that. 'auth_admin_keep' remembers the password for some minutes, also for the child who sits at the
# same window after the parent walked away; so every change asks for it again.
import xml.etree.ElementTree as ET  # noqa: E402
actions = {a.get("id"): a for a in ET.parse(ROOT / "system_files/usr/share/polkit-1/actions/org.bugos.family.policy")
           .getroot().iter("action")}
allowed = {k: {d.text for d in a.find("defaults")} for k, a in actions.items()}
check(allowed == {f"org.bugos.family.{x}": {"auth_admin"} for x in ("set-policy", "remove-child", "set-dns")},
      f"polkit: every Family change asks for an administrator's password, each time again ({allowed})")

# ------------------------------------------------------------------------------------------------- the tick ---
UIDS = {"anna": 1001, "ben": 1002}
fam_policy = {"anna": fam.Child("anna", True, [fam.Day(60, 7 * 60, 21 * 60)] * 7)}
policy_file.write_text(fam.policy_text(fam_policy))
(TMP / "accounts/anna").write_text("[User]\nLanguage=nl_NL.UTF-8\n")
active = {"Id": "3", "Active": "yes", "LockedHint": "no", "Class": "user", "State": "active"}
greeter = {"Id": "c1", "Active": "no", "LockedHint": "no", "Class": "greeter", "State": "online"}
set_state(sessions={"anna": [dict(active), greeter]})
start = datetime(2026, 12, 16, 15, 0, 0)


def tick_at(when: datetime) -> int:
    return fam.tick(when, uid_of=UIDS.get)


reset_calls()
tick_at(start)
check(fam.read_usage("anna", start.date())["seconds"] == 0, "tick: the first tick of the day only starts the clock")
for minute in range(1, 51):
    tick_at(start + timedelta(minutes=minute))
check(fam.read_usage("anna", start.date())["seconds"] == 50 * 60 and not calls("runuser"),
      "tick: 50 minutes in an active, unlocked session count; no notification yet")
usage_file = fam.usage_path("anna")
check(oct(usage_file.stat().st_mode & 0o777) == "0o640", "tick: the screen time file is 0640 (administrators only)")
for minute in range(51, 56):
    tick_at(start + timedelta(minutes=minute))
notes = calls("runuser")
check(len(notes) == 1 and "Nog 5 minuten schermtijd" in notes[0] and notes[0][:4] == ["runuser", "-u", "anna", "--"]
      and "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus" in notes[0],
      "tick: 5 minutes before the limit a notification in anna's session, in her language (Dutch)")
for minute in range(56, 60):
    tick_at(start + timedelta(minutes=minute))
notes = calls("runuser")
check(len(notes) == 2 and "Nog 1 minuut schermtijd" in notes[1], "tick: and one at 1 minute, each only once")
tick_at(start + timedelta(minutes=60))
check(["loginctl", "lock-session", "3"] in calls() and len(calls("runuser")) == 3
      and fam.read_usage("anna", start.date())["locked"] and "greeter" not in str(calls("loginctl")[-1]),
      "tick: at the limit 'time is up' and her session locks (not the sign-in screen's)")
conf_text = Path(os.environ["BUGOS_FAMILY_TIME_CONF"]).read_text()
check("*;*;anna;!We0000-2400" in conf_text and "*;*;anna;Mo0700-2100|" in conf_text,
      "tick: past the limit sign-in is refused for the rest of the day (pam_time), the hours stay")
refused, said = Path(os.environ["BUGOS_FAMILY_REFUSED"]), {}
for lang in ("en_US", "nl_NL"):
    (TMP / "locale.conf").write_text(f'LANG="{lang}.UTF-8"\n')
    tick_at(start + timedelta(minutes=60))
    said[lang] = refused.read_text() if refused.exists() else ""
(TMP / "locale.conf").unlink()
check(said == {"en_US": "No screen time right now. You can sign in later.\n",
               "nl_NL": "Er is nu geen schermtijd. Je kunt later inloggen.\n"}
      and refused.stat().st_mode & 0o777 == 0o644 and "%" not in "".join(said.values()),
      f"tick: the reason for the sign-in screen, in the language of the computer (B142; {said})")
seconds = fam.read_usage("anna", start.date())["seconds"]
tick_at(start + timedelta(minutes=61))
check(fam.read_usage("anna", start.date())["seconds"] == seconds and not any(c[:2] == ["loginctl", "terminate-user"]
                                                                            for c in calls()),
      "tick: a locked session does not count and is left alone")
data = json.loads(STATE.read_text())
data["sessions"]["anna"][0]["LockedHint"] = "no"
STATE.write_text(json.dumps(data))
unlock()
tick_at(start + timedelta(minutes=62))
check(["loginctl", "terminate-user", "anna"] in calls() and "ended the sessions" in LOG.read_text(),
      "tick: unlocked again after the limit, her sessions end")
# A gap (suspend): the time in between does not count.
set_state(sessions={"anna": [dict(active)]})
fam_policy["anna"].days = [fam.Day(None, 0, fam.FULL_DAY)] * 7
policy_file.write_text(fam.policy_text(fam_policy))
before = fam.read_usage("anna", start.date())["seconds"]
tick_at(start + timedelta(minutes=63))
tick_at(start + timedelta(minutes=120))
check(fam.read_usage("anna", start.date())["seconds"] == before + 60,
      "tick: a gap of an hour (suspend) does not count, the minute before it does")
check("!We" not in Path(os.environ["BUGOS_FAMILY_TIME_CONF"]).read_text()
      and not fam.read_usage("anna", start.date())["locked"],
      "tick: no limit any more (the parent changed it): sign-in allowed again, the lock state cleared")
# A new day starts at 0.
tomorrow = datetime(2026, 12, 17, 9, 0, 0)
tick_at(tomorrow)
tick_at(tomorrow + timedelta(minutes=1))
check(fam.read_usage("anna", tomorrow.date())["seconds"] == 60 and fam.read_usage("anna", tomorrow.date())["date"]
      == "2026-12-17", "tick: a new day starts at 0")
# Outside the allowed hours: locked at once, with 'time is up'.
fam_policy["anna"].days = [fam.Day(None, 7 * 60, 21 * 60)] * 7
policy_file.write_text(fam.policy_text(fam_policy))
reset_calls()
tick_at(datetime(2026, 12, 17, 21, 0, 30))
check(["loginctl", "lock-session", "3"] in calls() and "De schermtijd is op" in str(calls("runuser")),
      "tick: at the end of the allowed hours the session locks")
unlock()


# B147: a parent gives a little extra time (5 minutes or less). That is a new end: warnings, the lock, and only then out.
def evening(hour: int, minute: int, until: int) -> list[str]:
    """What the round at that time does to anna, who may be on the computer until 'until' (minutes after midnight)."""
    fam_policy["anna"].days = [fam.Day(None, 7 * 60, until)] * 7
    policy_file.write_text(fam.policy_text(fam_policy))
    set_state(sessions={"anna": [dict(active)]})
    unlock()
    reset_calls()
    tick_at(datetime(2026, 12, 17, hour, minute, 0))
    return [c[-2] if c[0] == "runuser" else c[1] for c in calls() if c[0] == "runuser" or c[1] in ("lock-session",
                                                                                                    "terminate-user")]


extra = {f"21:{m}": evening(21, m, 21 * 60 + 30) for m in range(26, 32)}
check(["Nog 4 minuten schermtijd"] == extra["21:26"] and extra["21:27"] == extra["21:28"] == []
      and extra["21:29"] == ["Nog 1 minuut schermtijd"] and extra["21:30"][-1:] == ["lock-session"]
      and extra["21:31"] == ["terminate-user"],
      f"tick: extra time after the lock: how much is left, a warning, the lock, and a minute later the end ({extra})")
extra = {f"21:{m}": evening(21, m, 21 * 60 + (45 if m < 45 else 48)) for m in range(39, 49)}
check(extra["21:40"] == ["Nog 5 minuten schermtijd"] and extra["21:44"] == extra["21:47"] == ["Nog 1 minuut schermtijd"]
      and extra["21:48"][-1:] == ["lock-session"],
      f"tick: extra time in the last minute: the warning at 1 minute comes again ({extra})")
unlock()

# B165: the owner of a session may tell logind that it is locked (busctl ... SetLockedHint b true, no password). That only
# counts while the lock screen really runs: this user's, started by the KWin that reads the keyboard and the mouse.
fam_policy["anna"].days = [fam.Day(8, 0, fam.FULL_DAY)] * 7
policy_file.write_text(fam.policy_text(fam_policy))
says_locked = {**active, "LockedHint": "yes"}
set_state(sessions={"anna": [says_locked]})
LOG.write_text("")
reset_calls()
day_b165 = datetime(2026, 12, 18, 15, 0, 0)
for minute in range(4):
    tick_at(day_b165 + timedelta(minutes=minute))
check(fam.read_usage("anna", day_b165.date())["seconds"] == 180 and LOG.read_text().count("no lock screen runs") == 3,
      f"tick: anna says her screen is locked, but no lock screen runs: her minutes count, and the journal says so "
      f"({fam.read_usage('anna', day_b165.date())['seconds']} s)")
fakes = {"a lock screen of someone else": {"uid": 1002},
         "one in a KWin of its own, without keyboard and mouse": {"devices": ("/dev/dri/renderD128",)},
         "one that is not started by KWin": {"kwin": "/usr/bin/bash"}}
for i, (what, how) in enumerate(fakes.items()):
    root = TMP / f"proc.fake{i}"
    lock_screen(root, **how)
    fam.PROC = root
    before = fam.read_usage("anna", day_b165.date())["seconds"]
    tick_at(day_b165 + timedelta(minutes=4 + i))
    check(fam.read_usage("anna", day_b165.date())["seconds"] == before + 60, f"tick: {what} does not help either")
fam.PROC = TMP / "proc"
tick_at(day_b165 + timedelta(minutes=7))
early = ["loginctl", "lock-session", "3"] in calls()
tick_at(day_b165 + timedelta(minutes=8))
check(not early and ["loginctl", "lock-session", "3"] in calls(),
      "tick: and at the limit of 8 minutes her session locks all the same")
seconds = fam.read_usage("anna", day_b165.date())["seconds"]
tick_at(day_b165 + timedelta(minutes=9))
check(fam.read_usage("anna", day_b165.date())["seconds"] == seconds == 480
      and not any(c[:2] == ["loginctl", "terminate-user"] for c in calls()),
      "tick: with the real lock screen on, the hint counts: no more minutes, and the session is left alone")
unlock()
tick_at(day_b165 + timedelta(minutes=10))
check(["loginctl", "terminate-user", "anna"] in calls(),
      "tick: the lock screen is gone and the hint still says 'locked': unlocked again, so her sessions end")

# B166: Console mode has no lock screen and nothing that shows a notification, so the child saw nothing and lost the game a
# minute after the limit. Steam shows the warnings there, and there is time to save the game.
desktop_file = (ROOT / "system_files/usr/share/wayland-sessions/zz-bugos-console.desktop").read_text(encoding="utf-8")
name = next(x.split("=", 1)[1] for x in desktop_file.splitlines() if x.startswith("DesktopNames="))
set_state(sessions={"anna": [{**active, "Desktop": name}]})
day_b166, did = datetime(2026, 12, 19, 15, 0, 0), {}
for minute in range(15):      # the limit of today is 8 minutes
    reset_calls()
    tick_at(day_b166 + timedelta(minutes=minute))
    did[minute] = [c[-2:] if c[0] == "runuser" else c[1] for c in calls()
                   if c[0] == "runuser" or c[1] in ("lock-session", "terminate-user")]
    if minute == 3:
        told, asked = calls("runuser")[0], next(c for c in calls("loginctl") if c[1] == "show-session")
check({k: v for k, v in did.items() if v} == {
    3: [["Nog 5 minuten schermtijd", "Sla je game op."]], 7: [["Nog 1 minuut schermtijd", "Sla je game op."]],
    8: [["De schermtijd is op", "Sla je game op. Consolemodus sluit over 5 minuten."]], 13: ["terminate-user"]},
      f"tick: in Console mode the same warnings, and the session ends 5 minutes after the limit ({did})")
check(told[-4:-2] == ["/usr/libexec/bugos-console", "message"] and "Desktop" in asked,
      f"tick: Steam shows them there; logind says which session is Console mode ({told[4:]})")
fam_policy["anna"].days = [fam.Day(None, 7 * 60, 21 * 60)] * 7

# Limits off: only counted.
fam_policy["anna"].enabled = False
policy_file.write_text(fam.policy_text(fam_policy))
set_state(sessions={"anna": [dict(active)]})
reset_calls()
tick_at(datetime(2026, 12, 17, 22, 0, 0))
tick_at(datetime(2026, 12, 17, 22, 1, 0))
check(not calls("runuser") and not any(c[1] in ("lock-session", "terminate-user") for c in calls("loginctl"))
      and "anna" not in "".join(x for x in Path(os.environ["BUGOS_FAMILY_TIME_CONF"]).read_text().splitlines()
                                 if not x.startswith("#")),
      "tick: limits off: time is counted, nothing is locked or refused")
check(fam.user_language("ben") == "en", "tick: notifications in English when the language is unknown")

# B141: an account can be removed in Settings, on KDE's Users page and in a terminal. A child whose account is gone leaves
# Family with its limits, so a new account with that login name starts without them.
everyone = {u: fam.Child(u, True, [fam.Day(30, 7 * 60, 19 * 60)] * 7) for u in ("anna", "gone")}
policy_file.write_text(fam.policy_text(everyone))
fam.usage_path("gone").write_text('{"date": "2026-12-17", "seconds": 60}')
LOG.write_text("")
tick_at(datetime(2026, 12, 17, 22, 2, 0))
check(set(fam.load_policy()) == {"anna"} and not fam.usage_path("gone").exists()
      and "gone" not in Path(os.environ["BUGOS_FAMILY_TIME_CONF"]).read_text()
      and "gone: no longer a child account (no such account)" in LOG.read_text(),
      f"tick: a child whose account is gone leaves Family, with its limits and screen time ({sorted(fam.load_policy())})")
# B143: so does a child who is made administrator ("Make administrator" in Settings, or a group in a terminal): nobody
# with limits can be an administrator, and Family refuses to change them for one.
policy_file.write_text(fam.policy_text(everyone))
fam.usage_path("gone").write_text('{"date": "2026-12-17", "seconds": 60}')
UIDS["gone"] = 1003
for how, user, gid in (("a member of wheel", ["papa", "gone"], 1003), ("with wheel as the main group", ["papa"], 10)):
    everyone["gone"] = fam.Child("gone", True, [fam.Day(30, 7 * 60, 19 * 60)] * 7)
    policy_file.write_text(fam.policy_text(everyone))
    USERS["gone"], FakeGrp.G.gr_mem = Pw("gone", 1003, gid=gid), user
    LOG.write_text("")
    tick_at(datetime(2026, 12, 17, 22, 3, 0))
    check(set(fam.load_policy()) == {"anna"} and not fam.usage_path("gone").exists()
          and "gone" not in Path(os.environ["BUGOS_FAMILY_TIME_CONF"]).read_text()
          and "gone: no longer a child account (an administrator)" in LOG.read_text(),
          f"tick: a child who is an administrator now ({how}) leaves Family ({sorted(fam.load_policy())})")
del UIDS["gone"], USERS["gone"]
FakeGrp.G.gr_mem = ["papa"]
watched = (ROOT / "system_files/usr/lib/systemd/system/bugos-account-cleanup.path").read_text().splitlines()
check("PathChanged=/etc/passwd" in watched and "PathChanged=/etc/group" in watched,
      "administrator now: at once, because the cleanup also runs when /etc/group changes")
# B187: the minute timer only runs while there is a child. policy.json exists only then, and both units look at it, so a
# computer without children starts nothing, also after a restart or an update from a version where the timer always ran.
UNITS = ROOT / "system_files/usr/lib/systemd/system"
timer = (UNITS / "bugos-family.timer").read_text().splitlines()
service = (UNITS / "bugos-family.service").read_text().splitlines()
check("ConditionPathExists=/var/lib/bugos/family/policy.json" in timer
      and "ConditionPathExists=/var/lib/bugos/family/policy.json" in service,
      "units: no timer and no start of the helper while no account is a child")
started, stopped = ["systemctl", "start", "bugos-family.timer"], ["systemctl", "stop", "--no-block", "bugos-family.timer"]
conf_file, shipped = Path(os.environ["BUGOS_FAMILY_TIME_CONF"]), ROOT / "system_files/etc/security/bugos-family-time.conf"


def children_now(*users: str) -> None:
    policy_file.write_text(fam.policy_text({u: fam.Child(u, True, days) for u in users}))
    reset_calls()


policy_file.unlink()
reset_calls()
check(helper.main(["set-policy", "anna", "on", spec]) == 0 and started in calls() and stopped not in calls(),
      f"timer: starts with the first child ({calls('systemctl')})")
set_state(systemctl_exit=1)
check(helper.main(["set-policy", "anna", "on", spec]) == 1 and "bugos-family.timer: start exit 1" in LOG.read_text(),
      "timer: when it cannot start, the change says so (nobody would count the time)")
set_state(systemctl_exit=0)
children_now("anna", "ben")
helper.main(["remove-child", "ben"])
check(stopped not in calls() and set(fam.load_policy()) == {"anna"}, "timer: stays while one child is left")
helper.main(["remove-child", "anna"])
check(calls("systemctl") == [stopped] and not policy_file.exists() and conf_file.read_text() == shipped.read_text(),
      f"timer: stops with the last child, and nobody's sign-in hours are left ({calls('systemctl')})")
for what, users in (("whose account is gone", ("gone-person",)), ("who is an administrator now", ("papa",)),
                    ("(an empty list of an older version)", ())):
    children_now(*users)
    check(helper.main(["tick"]) == 0 and calls("systemctl") == [stopped] and not policy_file.exists(),
          f"timer: stops without a child {what} ({calls('systemctl')})")
children_now()
policy_file.write_text('{"format": 1, "chil')
helper.main(["tick"])
check(not calls("systemctl") and policy_file.exists(), "timer: a damaged list is not taken for 'no children'")
children_now("gone-person")
conf_file.unlink()
conf_file.mkdir()
check(helper.main(["tick"]) == 1 and policy_file.exists() and not calls("systemctl"),
      "timer: keeps trying while the sign-in hours cannot be written")
conf_file.rmdir()
# And with children no lines of systemd every minute (Starting, Finished, ...): only what the round itself says.
import syslog  # noqa: E402
levels: list = []
real_syslog, syslog.syslog = syslog.syslog, lambda level, line: levels.append(level)
fam.log("a line about the limits")
fam.log("a warning", warning=True)
syslog.syslog = real_syslog
check("LogLevelMax=notice" in service and levels == [syslog.LOG_NOTICE, syslog.LOG_WARNING],
      f"journal: no lines of systemd every minute, and the lines about the limits stay ({levels})")

# Not only with the next minute: bugos-account-cleanup runs when /etc/passwd changes. 'nobody' has an account everywhere.
import subprocess  # noqa: E402
CLEANUP = ROOT / "system_files/usr/libexec/bugos-account-cleanup"
policy_file.write_text(fam.policy_text({u: fam.Child(u) for u in ("nobody", "gone-person")}))
done = subprocess.run([sys.executable, str(CLEANUP)], capture_output=True, text=True, timeout=60,
                      env={**os.environ, "BUGOS_FPRINT_DIR": str(TMP / "no-fingerprints"),
                           "BUGOS_SIGN_IN_FILES": str(TMP / "no-automatic-sign-in")})
check(done.returncode == 0 and set(fam.load_policy()) == {"nobody"},
      f"removed account: out of Family at once (exit {done.returncode}, {sorted(fam.load_policy())}) {done.stderr[-300:]}")
unit = (ROOT / "system_files/usr/lib/systemd/system/bugos-account-cleanup.service").read_text().splitlines()
check("ConditionPathExists=|/var/lib/bugos/family/policy.json" in unit
      and "ConditionDirectoryNotEmpty=|/var/lib/fprint" in unit,
      "removed account: the cleanup also runs when there are children but no fingerprints")
# The timer's round, a change from Settings and a removed account can come at the same moment: one after the other, on a
# lock that only root can open (a child that could open it could stop the clock with it).
import threading  # noqa: E402
if hasattr(fam, "locked"):
    policy_file.write_text(fam.policy_text({"anna": fam.Child("anna"), "ben": fam.Child("ben")}))
    fam.tick = lambda *a, **k: 0   # (the real one looks 'anna' up on this computer)
    waiting = threading.Thread(target=helper.main, args=(["remove-child", "ben"],))
    with fam.locked():
        waiting.start()
        waiting.join(0.5)
        waited = waiting.is_alive() and "ben" in fam.load_policy()
    waiting.join(10)
    fam.tick = real_tick
    check(waited and set(fam.load_policy()) == {"anna"}, "helper: waits for a round that is busy, then does its work")
    check([oct(p.stat().st_mode & 0o777) for p in (TMP / "var/family").glob(".lock*")] == ["0o600"],
          "helper: only root can take that lock")
else:
    check(False, "helper: one change of policy.json at a time")
policy_file.write_text(fam.policy_text(fam_policy))

# ------------------------------------------------------------------------------------------------- outside preview ---
reset_calls()
set_state(pkexec_exit=0)
check(fam.set_child(fam.Child("anna", True, days)) == "ok"
      and calls("pkexec")[-1] == ["pkexec", fam.HELPER, "set-policy", "anna", "on", spec],
      "backend: set_child runs pkexec bugos-family-root set-policy USER on DAYS")
set_state(pkexec_exit=126)
check(fam.remove_child("anna") == "cancelled" and calls("pkexec")[-1][2:] == ["remove-child", "anna"],
      "backend: closing the password dialog is 'cancelled'")
set_state(pkexec_exit=1)
check(fam.set_dns("cleanbrowsing") == "failed" and fam.set_dns("quad9") == "failed"
      and calls("pkexec")[-1][2:] == ["set-dns", "cleanbrowsing"], "backend: a failure is 'failed'; unknown providers never run")

# B146: the folder with the screen time is for administrators. A child that opens Family may not read it, and "not
# allowed" is not "nothing used yet".


class NotForYou(type(Path())):
    """A file in a folder that this account may not enter (root, who may run this test, can enter every folder)."""

    def _refuse(self, *_a, **_k):
        raise PermissionError(13, "Permission denied", str(self))
    stat = open = read_text = _refuse


real_usage_path, fam.usage_path = fam.usage_path, lambda user: NotForYou(real_usage_path(user))
no_access = fam.today_seconds("anna")
fam.usage_path = lambda user: TMP / "nothing-counted-yet.json"
check(no_access is None and fam.today_seconds("anna") == 0,
      f"screen time: an account that may not read it gets no number, not 0 ({no_access!r})")
fam.usage_path = real_usage_path

# ------------------------------------------------------------------------------------------------- the page ---
os.environ["BUGOS_INSTELLINGEN_VOORBEELD"] = "1"
fam.SAMPLE = True
import bugos_config as bi  # noqa: E402
bi.VOORBEELD = True
loader = importlib.machinery.SourceFileLoader("bugos_settings_app", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec_ = importlib.util.spec_from_loader("bugos_settings_app", loader)
mod = importlib.util.module_from_spec(spec_)
sys.modules["bugos_settings_app"] = mod
loader.exec_module(mod)

from PySide6.QtCore import QThreadPool, QTime, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import bugos_settings_family as sf  # noqa: E402
import bugos_settings_onderdelen as so  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
win = mod.Instellingen("start")
win.resize(1120, 900)
win.show()


def settle() -> None:
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


win.ga_naar("family")
settle()
page = win.paginas["family"]
check(win.huidige() == "family" and mod.GROEP_VAN["family"].sleutel == "account" and so.is_beta("family"),
      "page: Family is a sub-page of Account and privacy, with the Beta label")
row = page.child_rows.get("huiswerk")
check(row is not None and row.titel.text() == "Homework" and "Today 1 h 25 min of " in row.uitleg.text(),
      f"page: each child with today's screen time ({row.uitleg.text() if row else None!r})")
# B146: opened by the child itself, who may not read the time that was used.
real_seconds, fam.today_seconds = fam.today_seconds, lambda user: None
page.ververs()
settle()
own = page.child_rows["huiswerk"].uitleg.text()
fam.today_seconds = real_seconds
page.ververs()
settle()
school, hours_only = fam.Day(120, 7 * 60, 21 * 60), fam.Day(None, 7 * 60, 21 * 60)
said = [sf.today_text(fam.Child("kid", on, [day] * 7), None, 0)
        for on, day in ((True, school), (True, fam.Day(90)), (True, hours_only), (True, fam.Day()), (False, school))]
check(own.startswith("Limit today: ") and "Today" not in own and said == [
    "Limit today: 2 h · 07:00–21:00", "Limit today: 1 h 30 min", "No limit · 07:00–21:00", "No limit", "No limit"],
      f"page: the child itself sees its limit and hours, and no used time that is not true ({own!r}, {said})")
check(page.add_row.isVisibleTo(page) and page.existing_row.isVisibleTo(page) and page.dns_row.isVisibleTo(page),
      "page: Add a child, Add an existing account (Guest is a standard account) and Family-safe DNS")


def answer_dialog(action) -> None:
    """Run 'action' on the next modal dialog that opens, then close it."""
    def poke():
        d = QApplication.activeModalWidget()
        if d is None:
            QTimer.singleShot(50, poke)
            return
        action(d)
    QTimer.singleShot(50, poke)


def save_screen_time(d) -> None:
    d.set_limit(5, 240)
    d.ends[0].setTime(d.starts[0].time())   # From = To: Save is off
    check(not d.ok.isEnabled() and "Monday" in d.error.text(), "Screen time: 'From' after 'To' is caught, Save is off")
    d.ends[0].setTime(d.ends[0].time().addSecs(3600 * 14))
    d.copy_monday()
    d.accept()


answer_dialog(save_screen_time)
page.edit_screen_time("huiswerk")
settle()
saved = fam.load_policy()["huiswerk"]
check(saved.days[5].limit == 120 and saved.days[0] == saved.days[6] and page.melding.isVisible(),
      "Screen time: Use Monday for every day copies it, Save stores it through the backend, with a short toast")


def switch_off(d) -> None:
    """Someone types hours that cannot be, thinks better of it and switches the limits off."""
    d.starts[0].setTime(QTime(21, 0))
    d.ends[0].setTime(QTime(7, 0))
    d.starts[1].setTime(QTime(6, 0))
    d.set_enabled(False)
    off_can_be_saved.append(d.ok.isEnabled())
    d.accept()


off_can_be_saved: list[bool] = []
answer_dialog(switch_off)
page.edit_screen_time("huiswerk")
settle()
off = fam.load_policy()["huiswerk"]
check(off_can_be_saved == [True] and not off.enabled and off.days[0] == saved.days[0] and off.days[1].start == 6 * 60
      and page.melding.tekst.text() == "Screen time for Homework saved.",
      f"B154: limits off with 'From' after 'To' on Monday: saved, and Monday keeps its old hours ({off.enabled}, "
      f"{off.days[0]}, {page.melding.tekst.text()!r})")
fam.set_child(saved)
page.ververs()
settle()


def pick_guest(d) -> None:
    d.lijst.setCurrentRow(0)
    d.accept()


answer_dialog(pick_guest)
page.add_existing()
settle()
check("gast" in fam.load_policy() and "gast" in page.child_rows and not page.existing_row.isVisibleTo(page),
      "Add an existing account: Guest is now a child; no other standard account left to add")
import bugos_settings_family  # noqa: E402,F811
bugos_settings_family.vraag_ja = lambda *a, **k: True
page.remove("gast")
settle()
check("gast" not in fam.load_policy() and "gast" not in page.child_rows, "Remove from family: the limits go")

# B141: the page never shows someone who is gone, also in the moment before the cleanup ran.
fam._sample()["children"]["gone"] = fam.Child("gone")
page.ververs()
settle()
check(set(page.child_rows) == {"huiswerk"}, f"page: no row for a child whose account is gone ({sorted(page.child_rows)})")
del fam._sample()["children"]["gone"]
# B143: 'Make administrator' for a child says that the limits go, and then they are gone from Family.
import bugos_settings_account as sa  # noqa: E402
login = sa.InloggenPagina(None)
login.ververs()
settle()
asked: list[str] = []
sa.vraag_ja = lambda _w, _title, text, *_a, **_k: asked.append(text) or True
people = {p.naam: p for p in bi.mensen()}
login.zet_soort(people["gast"], True)
settle()
login.zet_soort(people["huiswerk"], True)
settle()
page.ververs()
settle()
check("limits" not in asked[0] and asked[1].endswith(" The screen time limits are removed.") and not page.child_rows,
      f"Make administrator: the question names the limits of a child, and Family has no row for an administrator "
      f"({asked[1][-60:]!r}, {sorted(page.child_rows)})")
for user in ("gast", "huiswerk"):
    login.zet_soort(next(p for p in bi.mensen() if p.naam == user), False)
settle()
page.ververs()
settle()

# Family-safe DNS, and the line for a connection with its own DNS.
page.set_dns("cloudflare")
settle()
line = page.deps.lines["family-dns-connection"]
check(page.dns_button.text() == "Cloudflare for Families" and not line.isVisibleTo(page),
      "Family-safe DNS: on with Cloudflare for Families; no line without a connection that has its own DNS")
bi._VB["family"]["bypass"] = "Work VPN"
page.ververs()
settle()
check(line.isVisibleTo(page) and "Work VPN uses its own DNS servers" in line.plain,
      f"Family-safe DNS: a connection with its own DNS shows the dependency line ({line.plain!r})")
page.set_dns("off")
settle()
check(not line.isVisibleTo(page) and page.dns_button.text() == "Off", "Family-safe DNS: off, the line goes")

# Add a child: a standard account (no choice of kind), then in the family.


def add_kid(d) -> None:
    check(not d.soort.isVisible(), "Add a child: no choice between Standard and Administrator")
    d.vol.setText("Mila")
    d.inlog.setText("mila")
    d.een.setText("Lang-genoeg-1")
    d.twee.setText("Lang-genoeg-1")
    d.accept()


answer_dialog(add_kid)
page.add_child()
settle()
check(any(p.naam == "mila" and not p.beheerder for p in bi.mensen()) and "mila" in fam.load_policy(),
      "Add a child: a standard account, and a child in the family")
check(sf.FamilyPage.shown(), "page: shown in preview")
bi.VOORBEELD = False
os.environ["BUGOS_SETTINGS_LOG"] = str(TMP / "settings.log")
sf.fam.HELPER = str(TMP / "no-helper")
check(not sf.FamilyPage.shown() and "Family page hidden" in (TMP / "settings.log").read_text(),
      "page: hidden on an image without the helper, and why is in the journal")
bi.VOORBEELD = True

win.close()
print()
print("All family checks passed." if not failures else f"{failures} check(s) FAILED.")
sys.exit(1 if failures else 0)
