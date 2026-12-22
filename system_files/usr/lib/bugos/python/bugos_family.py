"""Family behind Settings > Account and privacy > Family: screen time for children's accounts and Family-safe DNS.

Like Microsoft Family Safety and macOS Screen Time, for an administrator who manages standard (child) accounts on
this PC. Pure Python without Qt: the root helper (/usr/libexec/bugos-family-root) and its timer import it too.

State (root-owned, /var/lib/bugos/family):
  policy.json        {"format": 1, "children": {"<user>": {"enabled": true, "days": "<spec>"}}}, 0644. A child is an
                     account listed here; one that does not exist any more, or is an administrator now, is
                     dropped by the next round (bugos-account-cleanup starts one as soon as accounts change). The
                     file exists only while there is a child: bugos-family.timer and .service look at it. <spec> is
                     one entry per weekday, Monday first, e.g. "mo=120@0700-2100,tu=-@0000-2400,..." : the daily limit
                     in minutes ('-' = no limit) and the allowed hours (HHMM-HHMM, 0000-2400 = all day).
  usage/<user>.json  today's screen time: {"date", "seconds", "last", "warned", "locked"}, 0640 root:wheel (only
                     administrators read it; no browsing history, nothing but the seconds). "locked": when the time was
                     up (0: it is not).

Enforcement (bugos-family.timer runs `bugos-family-root tick` every minute while there is a child, and once at boot
before the display manager): the seconds a child has an active, unlocked session (logind) count toward today (locked:
KWin's lock screen really runs; logind's LockedHint alone proves nothing, a session's owner may set it); 5 and 1 minutes
before the limit or the end of the allowed hours a notification goes into the child's session; at 0 the sessions lock
(loginctl lock-session), and a session unlocked again after that ends (loginctl terminate-user). Console mode has no
lock screen and shows no notifications: there Steam shows the messages (bugos-console message), and the session ends
CONSOLE_GRACE minutes after the limit, so a game can be saved. Sign-in outside the allowed hours, or after today's
limit, is refused by pam_time (the display manager's and login's PAM stacks read
/etc/security/bugos-family-time.conf, which the tick rewrites from the policy); pam_echo gives the reason
(/etc/security/bugos-family-refused.txt), which the sign-in screen shows.

Family-safe DNS (per PC): a systemd-resolved drop-in (/etc/systemd/resolved.conf.d/60-bugos-family-dns.conf) that
sends every lookup (Domains=~.) to a family filter resolver over DNS-over-TLS. Changes go through the root helper
(polkit org.bugos.family.*, an administrator's password). Every step is one line in the journal
(journalctl -t bugos-family).
"""

from __future__ import annotations

import fcntl
import grp
import json
import os
import pwd
import re
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

STATE_DIR = Path(os.environ.get("BUGOS_FAMILY_DIR", "/var/lib/bugos/family"))
TIME_CONF = Path(os.environ.get("BUGOS_FAMILY_TIME_CONF", "/etc/security/bugos-family-time.conf"))
REFUSED = Path(os.environ.get("BUGOS_FAMILY_REFUSED", "/etc/security/bugos-family-refused.txt"))
RESOLVED_DROPIN = Path(os.environ.get("BUGOS_FAMILY_RESOLVED", "/etc/systemd/resolved.conf.d/60-bugos-family-dns.conf"))
RESOLVED_RUN = Path(os.environ.get("BUGOS_FAMILY_RESOLVED_RUN", "/run/systemd/resolve"))
PROC = Path(os.environ.get("BUGOS_FAMILY_PROC", "/proc"))
HELPER = "/usr/libexec/bugos-family-root"
TIMER = "bugos-family.timer"
LOCK_SCREEN = "/usr/libexec/kscreenlocker_greet"
KWIN = "/usr/bin/kwin_wayland"
CONSOLE = "/usr/libexec/bugos-console"
SAMPLE = bool(os.environ.get("BUGOS_INSTELLINGEN_VOORBEELD"))

DAYS = ("mo", "tu", "we", "th", "fr", "sa", "su")          # datetime.weekday() order
PAM_DAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")      # pam_time's day names
FULL_DAY = 1440
WARN_AT = (5, 1)            # minutes before the end: a notification
CONSOLE_DESKTOP = "gamescope"   # logind's Desktop of a session in Console mode (DesktopNames of zz-bugos-console.desktop)
CONSOLE_GRACE = 5           # minutes that Console mode goes on after the end
GAP = 150                   # seconds: a longer gap between two ticks (suspend, the timer stopped) does not count
USER_NAME = re.compile(r"^[a-z_][a-z0-9._-]{0,31}$")
DAY_SPEC = re.compile(r"^(mo|tu|we|th|fr|sa|su)=(-|\d{1,4})@(\d{4})-(\d{4})$")


# ------------------------------------------------------------------------------------------------ journal ---

def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-family). BUGOS_FAMILY_LOG: also to this file (tests). Not below
    'notice': bugos-family.service drops that (systemd's own lines, every minute)."""
    path = os.environ.get("BUGOS_FAMILY_LOG")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-family", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_NOTICE, line)
    except Exception:  # noqa: BLE001  logging never stops anything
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


# ------------------------------------------------------------------------------------------------ policy ---

@dataclass
class Day:
    limit: int | None = None     # minutes of screen time; None: no limit
    start: int = 0               # allowed from (minutes after midnight)
    end: int = FULL_DAY          # allowed until

    @property
    def all_day(self) -> bool:
        return self.start == 0 and self.end == FULL_DAY


@dataclass
class Child:
    user: str
    enabled: bool = True         # screen time limits on (time is counted either way)
    days: list[Day] = field(default_factory=lambda: [Day() for _ in DAYS])

    def today(self, now: datetime) -> Day:
        return self.days[now.weekday()]


def valid_user(name: str) -> bool:
    return bool(USER_NAME.match(name or "")) and name != "root"


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}{minutes % 60:02d}"


def _minutes(hhmm: str) -> int | None:
    h, m = int(hhmm[:2]), int(hhmm[2:])
    if m > 59 or h > 24 or (h == 24 and m):
        return None
    return h * 60 + m


def format_days(days: list[Day]) -> str:
    """[Day] (Monday first) -> 'mo=120@0700-2100,tu=-@0000-2400,...'."""
    return ",".join(f"{d}={'-' if x.limit is None else x.limit}@{_hhmm(x.start)}-{_hhmm(x.end)}"
                    for d, x in zip(DAYS, days))


def parse_days(spec: str) -> list[Day] | None:
    """The other way round; None when anything is off (every weekday once, limits 0-1440, start before end)."""
    parts = (spec or "").split(",")
    if len(parts) != len(DAYS):
        return None
    found: dict[str, Day] = {}
    for part in parts:
        m = DAY_SPEC.match(part)
        if not m or m.group(1) in found:
            return None
        limit = None if m.group(2) == "-" else int(m.group(2))
        start, end = _minutes(m.group(3)), _minutes(m.group(4))
        if start is None or end is None or start >= end or (limit is not None and not 0 <= limit <= FULL_DAY):
            return None
        found[m.group(1)] = Day(limit, start, end)
    return [found[d] for d in DAYS]


def load_policy(path: Path | None = None) -> dict[str, Child]:
    """The children and their screen time settings ({} when there are none, or the file cannot be read)."""
    if SAMPLE:
        return {u: Child(u, c.enabled, [Day(d.limit, d.start, d.end) for d in c.days])
                for u, c in _sample()["children"].items()}
    p = path or STATE_DIR / "policy.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for user, entry in (data.get("children") or {}).items() if isinstance(data, dict) else []:
        if not valid_user(user) or not isinstance(entry, dict):
            continue
        days = parse_days(str(entry.get("days", ""))) or [Day() for _ in DAYS]
        out[user] = Child(user, bool(entry.get("enabled", True)), days)
    return out


def has_limits() -> bool:
    """Is there a child on this computer with a daily limit, or with hours to sign in?"""
    return any(c.enabled and any(d.limit is not None or not d.all_day for d in c.days)
               for c in load_policy().values())


def policy_text(children: dict[str, Child]) -> str:
    return json.dumps({"format": 1, "children": {u: {"enabled": c.enabled, "days": format_days(c.days)}
                                                 for u, c in sorted(children.items())}}, indent=1) + "\n"


# ------------------------------------------------------------------------------------------------ usage ---

def usage_path(user: str) -> Path:
    return STATE_DIR / "usage" / f"{user}.json"


def read_usage(user: str, today: date | None = None) -> dict:
    """Today's record for a child: {'date', 'seconds', 'last', 'warned', 'locked'} (a new day starts at 0)."""
    today = today or date.today()
    fresh = {"date": today.isoformat(), "seconds": 0, "last": 0, "warned": [], "locked": 0}
    if SAMPLE:
        return {**fresh, "seconds": _sample()["usage"].get(user, 0)}
    try:
        data = json.loads(usage_path(user).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fresh
    if not isinstance(data, dict) or data.get("date") != today.isoformat():
        return {**fresh, "last": int(data.get("last", 0)) if isinstance(data, dict) else 0}
    return {**fresh, **{k: data[k] for k in fresh if k in data}}


def today_seconds(user: str) -> int | None:
    """Today's screen time of a child; None when this account may not see it (the folder is for administrators, and a
    child can open Family itself): that is something else than nothing used yet."""
    try:
        if not SAMPLE:
            usage_path(user).stat()
    except PermissionError:
        return None
    except OSError:
        return 0
    try:
        return max(0, int(read_usage(user)["seconds"]))
    except (TypeError, ValueError):
        return 0


def remaining(day: Day, used: int, now: datetime) -> int | None:
    """Seconds of screen time left now: the daily limit or the end of the allowed hours, whichever comes first.
    0 outside the allowed hours; None when neither applies."""
    second = now.hour * 3600 + now.minute * 60 + now.second
    if not day.start * 60 <= second < day.end * 60:
        return 0
    left = []
    if day.end < FULL_DAY:
        left.append(day.end * 60 - second)
    if day.limit is not None:
        left.append(max(0, day.limit * 60 - used))
    return min(left) if left else None


def duration_text(seconds: int) -> tuple[int, int]:
    """(hours, minutes) of a number of seconds, for '1 h 20 min'."""
    minutes = max(0, int(seconds)) // 60
    return minutes // 60, minutes % 60


# ------------------------------------------------------------------------------------------------ pam_time ---

def time_conf_text(children: dict[str, Child], reached: dict[str, int]) -> str:
    """/etc/security/bugos-family-time.conf for pam_time: per child with limits on, the allowed hours of each weekday,
    and a day whose limit is reached ({user: weekday}) refused for the rest of that day."""
    lines = ["# BugOS Family (Settings > Account and privacy > Family): when children may sign in.",
             "# Written by /usr/libexec/bugos-family-root every minute from /var/lib/bugos/family/policy.json;",
             "# changes here do not last. Format: see time.conf(5)."]
    for user, child in sorted(children.items()):
        if not child.enabled or not valid_user(user):
            continue
        if not all(d.all_day for d in child.days):
            times = "|".join(f"{PAM_DAYS[i]}{_hhmm(d.start)}-{_hhmm(d.end)}" for i, d in enumerate(child.days))
            lines.append(f"*;*;{user};{times}")
        if user in reached:
            lines.append(f"*;*;{user};!{PAM_DAYS[reached[user]]}0000-2400")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------------ DNS ---

@dataclass(frozen=True)
class Provider:
    key: str
    name: str
    tls_name: str               # the name its DNS-over-TLS certificate carries
    addresses: tuple[str, ...]  # IPv4 and IPv6


# Family filter resolvers that block adult content and malware, with DNS-over-TLS. (Quad9 blocks malware only, so it is
# not a family filter and not offered here.) Also in /usr/share/bugos/privacy/connections.json ("family-dns").
PROVIDERS: dict[str, Provider] = {
    "cloudflare": Provider("cloudflare", "Cloudflare for Families", "family.cloudflare-dns.com",
                           ("1.1.1.3", "1.0.0.3", "2606:4700:4700::1113", "2606:4700:4700::1003")),
    "adguard": Provider("adguard", "AdGuard DNS Family", "family.adguard-dns.com",
                        ("94.140.14.15", "94.140.15.16", "2a10:50c0::bad1:ff", "2a10:50c0::bad2:ff")),
    "cleanbrowsing": Provider("cleanbrowsing", "CleanBrowsing Family", "family-filter-dns.cleanbrowsing.org",
                              ("185.228.168.168", "185.228.169.168", "2a0d:2a00:1::", "2a0d:2a00:2::")),
}


def resolved_text(key: str) -> str:
    """The resolved drop-in for a provider. Domains=~. makes these servers the route for every name (a link's own
    DNS only answers its own search domains, such as the router's 'lan'). DNSOverTLS=opportunistic: TLS to the
    filter resolver, and a local name on the router's DNS (which has no TLS) still resolves."""
    p = PROVIDERS[key]
    servers = " ".join(f"{a}#{p.tls_name}" for a in p.addresses)
    return ("# BugOS Family-safe DNS (Settings > Account and privacy > Family): " + p.name + ".\n"
            "# Written by /usr/libexec/bugos-family-root; turning it off in Settings deletes this file.\n"
            "[Resolve]\n"
            f"DNS={servers}\n"
            "DNSOverTLS=opportunistic\n"
            "Domains=~.\n")


def dns_provider(path: Path | None = None) -> str:
    """'off' or the key of the provider the resolved drop-in names."""
    if SAMPLE:
        return _sample()["dns"]
    try:
        text = (path or RESOLVED_DROPIN).read_text(encoding="utf-8")
    except OSError:
        return "off"
    for line in text.splitlines():
        if line.strip().startswith("DNS="):
            for p in PROVIDERS.values():
                if f"#{p.tls_name}" in line:
                    return p.key
    return "off"


def dns_available() -> bool:
    """Is systemd-resolved this PC's resolver (Fedora's default)? Without it the drop-in would do nothing."""
    if SAMPLE:
        return True
    return (RESOLVED_RUN / "stub-resolv.conf").exists() or (RESOLVED_RUN / "resolv.conf").exists()


def _nmcli_fields(text: str) -> list[list[str]]:
    """nmcli -t lines -> fields ('\\:' is a ':' in a value)."""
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
        out.append(fields)
    return out


def routes_all_dns(kind: str, values: dict[str, str]) -> bool:
    """Does a NetworkManager connection claim every name for its own DNS servers? A '~.' routing domain, a negative
    DNS priority (exclusive), or a VPN that carries the default route. systemd-resolved then asks those servers as
    well, so the filter may not apply. A plain manual DNS server does not: the drop-in's '~.' wins over it."""
    for v in ("4", "6"):
        if "~." in values.get(f"ipv{v}.dns-search", "").replace(" ", ",").split(","):
            return True
        try:
            if int(values.get(f"ipv{v}.dns-priority", "0") or 0) < 0:
                return True
        except ValueError:
            pass
    return kind in ("vpn", "wireguard") and values.get("ipv4.never-default", "no") != "yes"


DNS_FIELDS = ("ipv4.dns-search", "ipv4.dns-priority", "ipv6.dns-search", "ipv6.dns-priority", "ipv4.never-default")


def dns_bypass() -> str:
    """The name of an active connection that routes every name to its own DNS servers ('' when none)."""
    if SAMPLE:
        return _sample().get("bypass", "")
    code, out, _err = run("nmcli", "-t", "-f", "NAME,UUID,TYPE", "connection", "show", "--active", timeout=10)
    if code != 0:
        return ""
    for fields in _nmcli_fields(out):
        if len(fields) != 3 or fields[2] == "loopback":
            continue
        name, uuid, kind = fields
        c, values, _e = run("nmcli", "-t", "-f", ",".join(DNS_FIELDS), "connection", "show", uuid, timeout=10)
        if c != 0:
            continue
        found = {}
        for f in _nmcli_fields(values):
            if len(f) >= 2:
                found[f[0]] = ":".join(f[1:])
        if routes_all_dns(kind, found):
            return name
    return ""


# ------------------------------------------------------------------------------------------------ changes ---

def _helper(*args: str, timeout: int = 180) -> str:
    """'ok', 'cancelled' (the password dialog was closed) or 'failed'."""
    code, out, err = run("pkexec", HELPER, *args, timeout=timeout)
    log(f"{' '.join(args[:2])}: helper exit {code}", warning=code not in (0, 126))
    if out.strip() or err.strip():
        log(f"{args[0]}: {' '.join((out + ' ' + err).split())[-400:]}")
    return "ok" if code == 0 else "cancelled" if code == 126 else "failed"


def set_child(child: Child) -> str:
    """Make an account a child (standard users only) or change its screen time."""
    if not valid_user(child.user) or parse_days(format_days(child.days)) is None:
        return "failed"
    if SAMPLE:
        _sample()["children"][child.user] = Child(child.user, child.enabled, list(child.days))
        return "ok"
    return _helper("set-policy", child.user, "on" if child.enabled else "off", format_days(child.days))


def remove_child(user: str) -> str:
    """No longer a child: the limits go, the account stays."""
    if not valid_user(user):
        return "failed"
    if SAMPLE:
        _sample()["children"].pop(user, None)
        return "ok"
    return _helper("remove-child", user)


def set_dns(key: str) -> str:
    """Family-safe DNS on with a provider, or 'off'."""
    if key != "off" and key not in PROVIDERS:
        return "failed"
    if SAMPLE:
        _sample()["dns"] = key
        return "ok"
    return _helper("set-dns", key, timeout=120)


# ------------------------------------------------------------------------------------------------ the tick ---
# Root only (bugos-family.timer); every outside call goes through run(), so the test puts fakes on PATH.

def sessions(user: str) -> list[dict[str, str]]:
    """The user's logind sessions with their Id, Active, LockedHint, Class, State and Desktop."""
    code, out, _err = run("loginctl", "show-user", user, "-p", "Sessions", "--value", timeout=10)
    if code != 0:
        return []
    found = []
    for sid in out.split():
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", sid):
            continue
        c, props, _e = run("loginctl", "show-session", sid, "-p", "Id", "-p", "Active", "-p", "LockedHint",
                           "-p", "Class", "-p", "State", "-p", "Desktop", timeout=10)
        if c != 0:
            continue
        info = dict(line.split("=", 1) for line in props.splitlines() if "=" in line)
        info.setdefault("Id", sid)
        found.append(info)
    return found


def in_use(info: dict[str, str]) -> bool:
    """A session that counts as screen time: a user session in the foreground, not locked."""
    return info.get("Class") == "user" and info.get("Active") == "yes" and info.get("LockedHint") != "yes" \
        and info.get("State", "active") in ("active", "online")


def _links(folder: Path) -> list[str]:
    """Where the links in a folder point to (a file that was closed meanwhile is left out)."""
    out = []
    for link in folder.iterdir():
        try:
            out.append(os.readlink(link))
        except OSError:
            continue
    return out


def lock_screen_runs(uid: int) -> bool:
    """Is this user's screen really locked: does KDE's lock screen run, started by the KWin that reads the keyboard and
    the mouse? logind hands those devices only to the compositor of the session in front, so a second KWin in a window
    (or without one) with a lock screen of its own does not count."""
    for p in PROC.glob("[0-9]*"):
        try:
            if os.readlink(p / "exe") != LOCK_SCREEN:
                continue
            status = dict(line.split(":", 1) for line in (p / "status").read_text().splitlines() if ":" in line)
            kwin = PROC / status["PPid"].strip()
            if status["Uid"].split()[0] == str(uid) and os.readlink(kwin / "exe") == KWIN \
                    and any(f.startswith("/dev/input/event") for f in _links(kwin / "fd")):
                return True
        except (OSError, KeyError):   # a process that ended meanwhile
            continue
    return False


def user_language(user: str) -> str:
    """The child's language for notifications: AccountsService's Language=, else the system's LANG. '': the system's."""
    for path, key in ((Path(os.environ.get("BUGOS_FAMILY_ACCOUNTS", "/var/lib/AccountsService/users")) / user,
                       "Language="), (Path(os.environ.get("BUGOS_FAMILY_LOCALE", "/etc/locale.conf")), "LANG=")):
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.startswith(key) and line[len(key):].strip():
                    return line[len(key):].strip().strip('"').split(".")[0].split("_")[0].split(":")[0].lower()
        except OSError:
            continue
    return "en"


def notify(user: str, uid: int, title: str, body: str, console: bool = False) -> bool:
    """A notification in the child's session (as that user, on their session bus); in Console mode Steam shows it."""
    from bugos_base import note_text
    bus = f"/run/user/{uid}"
    show = (CONSOLE, "message") if console else ("notify-send", "--app-name=BugOS", "--urgency=critical",
                                                 "--icon=preferences-system-time")
    code, _out, err = run("runuser", "-u", user, "--", "env", f"DBUS_SESSION_BUS_ADDRESS=unix:path={bus}/bus",
                          f"XDG_RUNTIME_DIR={bus}", *show, title, body if console else note_text(body),
                          timeout=30 if console else 15)
    if code != 0:
        log(f"notify {user}: exit {code} {' '.join(err.split())[-200:]}", warning=True)
    return code == 0


@contextmanager
def _speaking(language: str):
    """t() for that language: the tick itself has none."""
    import bugos_base
    saved = bugos_base.TAAL, bugos_base._CATALOGUS
    try:
        bugos_base.TAAL = language
        bugos_base._CATALOGUS = bugos_base._catalogus(language)
        yield bugos_base.t
    finally:
        bugos_base.TAAL, bugos_base._CATALOGUS = saved


def _refused_text() -> str:
    """What the sign-in screen says to a child outside its hours or past its limit, in the language of the computer.
    pam_time itself says nothing; pam_echo (the line after it) prints this file, so no % in it."""
    with _speaking(user_language("")) as t:
        return t("Er is nu geen schermtijd. Je kunt later inloggen.",
                 "No screen time right now. You can sign in later.").replace("%", "") + "\n"


def _texts(language: str, minutes: int, console: bool = False) -> tuple[str, str]:
    """(title, body) of a warning, in the child's language."""
    with _speaking(language) as t:
        if minutes <= 0:
            return (t("De schermtijd is op", "Screen time is up"),
                    t("Sla je game op. Consolemodus sluit over 5 minuten.",   # (CONSOLE_GRACE)
                      "Save your game. Console mode closes in 5 minutes.") if console else
                    t("De computer gaat op slot.", "The computer locks now."))
        game = t("Sla je game op.", "Save your game.") if console else ""
        if minutes == 1:
            return (t("Nog 1 minuut schermtijd", "1 minute of screen time left"),
                    game or t("Sla je werk op.", "Save your work."))
        return (t("Nog {n} minuten schermtijd", "{n} minutes of screen time left").format(n=minutes),
                game or t("Sla je werk op. Daarna gaat de computer op slot.",
                          "Save your work. The computer locks after that."))


def _write(path: Path, text: str, mode: int = 0o644, group: str = "") -> bool:
    """Write a file atomically when its content changed. True when it changed."""
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.new")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    if group:
        try:
            os.chown(tmp, 0, grp.getgrnam(group).gr_gid)
        except (KeyError, OSError):
            pass
    os.replace(tmp, path)
    return True


@contextmanager
def locked():
    """One at a time: the timer's round, a change from Settings and a removed account can come at the same moment, and
    each of them reads, changes and writes policy.json. A file of root's own (0600): whoever can open it can hold it."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(STATE_DIR / ".lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def save_policy(children: dict[str, Child]) -> None:
    _write(STATE_DIR / "policy.json", policy_text(children), 0o644)


def is_administrator(user: str) -> bool:
    """In the group wheel, as its member or with it as the main group."""
    try:
        wheel = grp.getgrnam("wheel")
        return user in wheel.gr_mem or pwd.getpwnam(user).pw_gid == wheel.gr_gid
    except KeyError:
        return False


def leave_family(children: dict[str, Child], user: str) -> None:
    """No longer a child: its limits and its screen time go."""
    del children[user]
    save_policy(children)
    usage_path(user).unlink(missing_ok=True)


def _nobody_listed() -> bool:
    """policy.json is there and names no child (a damaged file is something else)."""
    try:
        return json.loads((STATE_DIR / "policy.json").read_text(encoding="utf-8")).get("children") == {}
    except (OSError, ValueError, AttributeError):
        return False


def tick(now: datetime | None = None, uid_of=None) -> int:
    """One round (with locked()): drop who cannot be a child any more, count screen time, warn, lock or end sessions past
    the limit, rewrite pam_time's file. Without children the timer stops (bugos-family-root starts it again)."""
    now = now or datetime.now()
    stamp = int(now.timestamp())
    if uid_of is None:
        def uid_of(name: str) -> int | None:
            try:
                return pwd.getpwnam(name).pw_uid
            except KeyError:
                return None
    children = load_policy()
    for user in list(children):
        why = "no such account" if uid_of(user) is None else "an administrator" if is_administrator(user) else ""
        if why:
            leave_family(children, user)
            log(f"tick {user}: no longer a child account ({why})")
    reached: dict[str, int] = {}
    for user, child in children.items():
        uid = uid_of(user)
        usage = read_usage(user, now.date())
        found = sessions(user)
        hint_only = any(s.get("LockedHint") == "yes" for s in found) and not lock_screen_runs(uid)
        if hint_only:
            for s in found:
                s["LockedHint"] = "no"
        active = [s for s in found if in_use(s)]
        gap = stamp - int(usage.get("last") or 0)
        if active and 0 < gap <= GAP:
            usage["seconds"] = int(usage["seconds"]) + gap
            if hint_only:
                log(f"tick {user}: the session says it is locked, but no lock screen runs: these {gap} s count",
                    warning=True)
        usage["last"] = stamp
        day = child.today(now)
        if child.enabled and day.limit is not None and usage["seconds"] >= day.limit * 60:
            reached[user] = now.weekday()
        left = remaining(day, int(usage["seconds"]), now) if child.enabled else None
        if left is None or left > 0:
            # A parent can give extra time: that is a new end, with its own warnings and lock before the sessions end.
            usage["warned"] = [m for m in usage["warned"] if left is not None and left <= m * 60 and not usage["locked"]]
            usage["locked"] = 0
        if active and left is not None and left <= WARN_AT[0] * 60:
            language = user_language(user)
            console = any(s.get("Desktop") == CONSOLE_DESKTOP for s in active)
            if left <= 0:
                if not usage["locked"]:
                    usage["locked"] = stamp
                    notify(user, uid, *_texts(language, 0, console), console)
                    if console:
                        log(f"tick {user}: screen time is up, Console mode closes in {CONSOLE_GRACE} min")
                    else:
                        for s in active:
                            run("loginctl", "lock-session", s["Id"], timeout=10)
                        log(f"tick {user}: screen time is up, locked {len(active)} session(s)")
                elif not console or round((stamp - usage["locked"]) / 60) >= CONSOLE_GRACE:
                    code = run("loginctl", "terminate-user", user, timeout=20)[0]
                    log(f"tick {user}: {'in Console mode' if console else 'unlocked'} after the limit, ended the "
                        f"sessions (exit {code})", warning=code != 0)
            else:
                for minutes in WARN_AT:
                    if left <= minutes * 60 and minutes not in usage["warned"]:
                        usage["warned"] = sorted(set(usage["warned"]) | {m for m in WARN_AT if m >= minutes})
                        notify(user, uid, *_texts(language, max(1, -(-left // 60)), console), console)
                        log(f"tick {user}: {left // 60} min left, warned")
                        break
        try:
            _write(usage_path(user), json.dumps(usage) + "\n", 0o640, "wheel")
        except OSError as e:
            log(f"tick {user}: could not save the screen time: {e}", warning=True)
    try:
        if children:
            _write(REFUSED, _refused_text())
        if _write(TIME_CONF, time_conf_text(children, reached)):
            log(f"tick: sign-in hours updated ({len(children)} child account(s), {len(reached)} at today's limit)")
    except OSError as e:
        log(f"tick: could not write {TIME_CONF}: {e}", warning=True)
        return 1
    if _nobody_listed():
        (STATE_DIR / "policy.json").unlink()
        code = run("systemctl", "stop", "--no-block", TIMER)[0]
        log(f"tick: no child accounts any more; {TIMER}: stop exit {code}")
    return 0


# ------------------------------------------------------------------------------------------------ sample ---
# BUGOS_INSTELLINGEN_VOORBEELD=1 (screenshots, tests): 'Homework' (the sample's standard account) is a child with
# 2 hours on school days and 3 at the weekend, from 7:00 to 21:00, and used 1 h 25 min today.

def _sample() -> dict:
    import bugos_config as _c
    school = Day(120, 7 * 60, 21 * 60)
    weekend = Day(180, 8 * 60, 21 * 60 + 30)
    return _c._VB.setdefault("family", {
        "children": {"huiswerk": Child("huiswerk", True, [school] * 5 + [weekend] * 2)},
        "usage": {"huiswerk": 85 * 60},
        "dns": "off",
        "bypass": "",
    })
