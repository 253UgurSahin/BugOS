"""What Settings > Updates knows about versions and updates, without Qt.

  - What is new: every BugOS image carries its own list of changes (the commit subjects since the previous published
    BugOS, made by build_files/changes.py). The version you use: /usr/share/bugos/changes.json. The update that is
    available: the image label org.bugos.changes, which 'bugos-updates zoek' (Check for updates) and bugos-updatecheck
    read with skopeo before anything is downloaded, and keep in ~/.local/state/bugos/update-check.json. A version that
    is downloaded and waits for a restart: the changes.json inside that deployment.
  - Update details (for advanced users): the versions on this computer (rpm-ostree status), when BugOS last checked
    for updates and last installed one, the packages in the image, packages changed on this computer, Flatpak apps.

Everything fails soft: no file, no network, an old image without a label, or a command that is missing gives None or
an empty list, and the page simply leaves that part out. Commands go through 'run' (cmd -> (code, output)) so the tests
can answer for them.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import time
from pathlib import Path

from bugos_base import t

CHANGES_FILE = Path(os.environ.get("BUGOS_CHANGES", "/usr/share/bugos/changes.json"))
HISTORY_FILE = Path(os.environ.get("BUGOS_UPDATE_HISTORY", "/var/lib/bugos/update-history.json"))
AUTO_CHECKED = Path("/var/lib/bugos/auto-update-system")   # touched when the automatic update ended well
OSTREE_DEPLOY = Path(os.environ.get("BUGOS_OSTREE_DEPLOY", "/ostree/deploy"))


def check_file() -> Path:
    """Where bugos-updates zoek and bugos-updatecheck keep the last answer of the update server (lib.sh)."""
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(state) / "bugos" / "update-check.json"


def run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return r.returncode, r.stdout


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ============================================================== what is new ===

# Commit subjects that are not news for the person using BugOS: merges, tests, documentation, the website, CI,
# translations of the template. They are counted ('and 12 smaller changes'), not listed.
_NOISE = re.compile(r"^\s*(merge|samenvoegen|tests?|test_\w+|docs?|documentation|ci|readme|translations?|vertalingen|"
                    r"screenshots?|website|lint|typo|format(ting)?|refactor|wip|bump)\b", re.I)


def is_noise(subject: str) -> bool:
    return bool(_NOISE.match(subject or ""))


# About how BugOS is made, not about BugOS: never shown, not even counted (older images still carry these).
_NOT_PRODUCT = re.compile(r"CLAUDE\.md|AGENTS\.md|\bAI agents?\b|working rules", re.I)


def split_changes(subjects: list[str]) -> tuple[list[str], int]:
    """(the changes worth listing, how many smaller ones there are besides)."""
    subjects = [s for s in subjects if s and not _NOT_PRODUCT.search(s)]
    main = [s for s in subjects if not is_noise(s)]
    return main, sum(1 for s in subjects if s and is_noise(s))


def _subjects(items) -> list[str]:
    out = []
    for c in items if isinstance(items, list) else []:
        s = c.get("subject") if isinstance(c, dict) else c
        if isinstance(s, str) and s.strip():
            out.append(" ".join(s.split()))
    return out


def _count(value) -> int:
    """How many changes are not in the list (0 when that is not a number)."""
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def read_changes(path: Path | None = None) -> dict | None:
    """This version's own list (changes.json): {'version', 'built', 'subjects', 'more'}, or None."""
    data = _read_json(path or CHANGES_FILE)
    if not data or data.get("format") != 1:
        return None
    return {"version": str(data.get("version") or ""), "built": str(data.get("built") or ""),
            "subjects": _subjects(data.get("changes")), "more": _count(data.get("more"))}


def parse_label(text: str | None) -> dict | None:
    """The org.bugos.changes label of an image: {'version', 'subjects', 'more'}, or None (no label, an old image)."""
    try:
        data = json.loads(text or "")
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("format") != 1:
        return None
    return {"version": str(data.get("version") or ""), "built": "", "subjects": _subjects(data.get("changes")),
            "more": _count(data.get("more"))}


def last_check() -> dict | None:
    """The last answer of the update server, as bugos-updates zoek or bugos-updatecheck kept it."""
    data = _read_json(check_file())
    if not data or not isinstance(data.get("checked"), (int, float)):
        return None
    return data


def same_version(a: str | None, b: str | None) -> bool:
    """'2026.12.13' and '2026.12.13' (or one of them not known): the same image as far as we can tell."""
    return not a or not b or a.strip() == b.strip()


def available_notes(version: str | None = None) -> dict | None:
    """What is in the update the server offers (its label), when the last check found a newer BugOS."""
    data = last_check()
    if not data or data.get("result") != "nieuw":
        return None
    notes = parse_label(data.get("changes"))
    if notes is None or not same_version(version, notes["version"] or data.get("version")):
        return None
    notes["version"] = notes["version"] or str(data.get("version") or "")
    return notes


def deployment_notes(dep: dict | None) -> dict | None:
    """The changes.json inside a deployment on this computer (a downloaded version that waits for a restart)."""
    if not dep or not dep.get("checksum"):
        return None
    folder = OSTREE_DEPLOY / str(dep.get("osname") or "default") / "deploy" / f"{dep['checksum']}.{dep.get('serial', 0)}"
    return read_changes(folder / "usr" / "share" / "bugos" / "changes.json")


# ================================================================= versions ===

def read_status(run=run) -> dict | None:
    """rpm-ostree status --json (no password needed), or None."""
    code, out = run(["rpm-ostree", "status", "--json"], timeout=30)
    try:
        data = json.loads(out) if code == 0 else None
    except ValueError:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("deployments"), list) else None


def short_digest(digest: str | None) -> str:
    """'sha256:4f1c0a8e5d2b…' -> '4f1c0a8e5d2b' (the short id people compare)."""
    d = (digest or "").split(":", 1)[-1]
    return d[:12]


def image_name(ref: str | None) -> str:
    """'ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest' -> 'ghcr.io/253ugursahin/bugos:latest'."""
    r = ref or ""
    if "docker://" in r:
        return r.split("docker://", 1)[1]
    return r.split(":", 1)[1] if r.startswith("ostree-") and ":" in r else r


def deployments(status: dict | None) -> list[dict]:
    """The versions on this computer, newest choice first, each with its role:
    current (in use now), pending (downloaded, used after a restart), back (the next start goes back to it),
    previous (you can go back to it), newer (a newer one you did not start)."""
    deps = [d for d in (status or {}).get("deployments", []) if isinstance(d, dict)]
    booted = next((d for d in deps if d.get("booted")), None)
    now_ts = (booted or {}).get("timestamp") or 0
    out = []
    for i, d in enumerate(deps):
        ts = d.get("timestamp") or 0
        if d.get("booted"):
            role = "current"
        elif i == 0 and (d.get("staged") or ts > now_ts):
            role = "pending"
        elif i == 0:
            role = "back"
        elif ts < now_ts:
            role = "previous"
        else:
            role = "newer"
        out.append({
            "role": role, "version": str(d.get("version") or ""), "timestamp": ts or None,
            "digest": d.get("container-image-reference-digest") or "",
            "short": short_digest(d.get("container-image-reference-digest")) or (d.get("checksum") or "")[:12],
            "image": image_name(d.get("container-image-reference") or d.get("origin")),
            "checksum": d.get("checksum") or "", "pinned": bool(d.get("pinned")), "staged": bool(d.get("staged")),
            "osname": d.get("osname") or "default", "serial": d.get("serial", 0),
        })
    return out


def role_name(role: str) -> str:
    return {
        "current": t("Nu in gebruik", "In use now"),
        "pending": t("Wacht op opnieuw opstarten", "Waiting for a restart"),
        "back": t("Bij de volgende start (terug)", "At the next start (going back)"),
        "previous": t("Vorige versie (om naar terug te gaan)", "Previous version (to go back to)"),
        "newer": t("Nieuwere versie (niet in gebruik)", "Newer version (not in use)"),
    }.get(role, role)


def nice_version(v: str) -> str:
    """'44.20261209' or '44.20261209.0' -> '2026.12.9' (as Settings names versions); '2026.12.13' stays."""
    m = re.match(r"^(?:\d+\.)?(20\d\d)(\d\d)(\d\d)", v or "")
    return f"{m.group(1)}.{int(m.group(2))}.{int(m.group(3))}" if m else (v or "")


# ================================================================== history ===

def _auto_checked() -> float | None:
    """When the automatic update of BugOS last really looked (bugos-update-auto done), or None. Not when its timer last
    fired: without a connection, or on a metered one, the update is skipped then."""
    try:
        return AUTO_CHECKED.stat().st_mtime
    except OSError:
        return None


def _deploy_written(dep: dict) -> float | None:
    """When a deployment was written on this computer (its .origin file), or None."""
    p = OSTREE_DEPLOY / dep.get("osname", "default") / "deploy" / f"{dep.get('checksum')}.{dep.get('serial', 0)}.origin"
    try:
        return p.stat().st_mtime
    except OSError:
        return None


def history(status: dict | None = None) -> dict:
    """{'last_check': when BugOS last asked for updates, 'last_install': when it last set up a new version,
    'last_install_version'}; a time is seconds since 1970, or None when not known."""
    checks: list[float] = []
    mine = last_check()
    if mine:
        checks.append(float(mine["checked"]))
    rec = _read_json(HISTORY_FILE) or {}
    if isinstance(rec.get("last_check"), (int, float)):
        checks.append(float(rec["last_check"]))
    auto = _auto_checked()
    if auto:
        checks.append(auto)
    installs: list[tuple[float, str]] = []
    if isinstance(rec.get("last_install"), (int, float)):
        installs.append((float(rec["last_install"]), str(rec.get("last_install_version") or "")))
    deps = deployments(status)
    if len(deps) > 1:
        # The newest version on this computer was written when it was installed (also by the automatic updates,
        # which do not go through bugos-updates). With only one version that is the day BugOS was installed: no update.
        newest = max(deps, key=lambda d: d["timestamp"] or 0)
        when = _deploy_written(newest)
        if when:
            installs.append((when, newest["version"]))
    last = max(installs) if installs else (None, "")
    return {"last_check": max(checks) if checks else None, "last_install": last[0], "last_install_version": last[1]}


def nice_when(ts: float | None, now: float | None = None) -> str:
    """'today at 14:02', 'yesterday at 09:10', '3 Dec 2026' (by day, in the user's time); '' when not known."""
    if not ts:
        return ""
    now = time.time() if now is None else now
    day = time.localtime(ts)
    today = time.localtime(now)
    clock = time.strftime("%H:%M", day)
    days = (time.mktime(time.struct_time((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1))) -
            time.mktime(time.struct_time((day.tm_year, day.tm_mon, day.tm_mday, 0, 0, 0, 0, 0, -1)))) / 86400
    days = round(days)
    if days == 0:
        return t(f"vandaag om {clock}", f"today at {clock}")
    if days == 1:
        return t(f"gisteren om {clock}", f"yesterday at {clock}")
    return nice_date(ts)


MONTHS_NL = ("jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec")
MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def nice_date(ts: float | None) -> str:
    if not ts:
        return ""
    d = time.localtime(ts)
    return t(f"{d.tm_mday} {MONTHS_NL[d.tm_mon - 1]} {d.tm_year}", f"{d.tm_mday} {MONTHS_EN[d.tm_mon - 1]} {d.tm_year}")


# ================================================================= packages ===

def rpm_packages(run=run) -> list[tuple[str, str, str]]:
    """Every rpm package in BugOS: (name, version-release, arch), sorted by name."""
    code, out = run(["rpm", "-qa", "--qf", "%{NAME}\\t%{VERSION}-%{RELEASE}\\t%{ARCH}\\n"], timeout=60)
    pk = []
    for line in (out or "").splitlines() if code == 0 else []:
        parts = line.split("\t")
        if len(parts) == 3 and parts[0] and not parts[0].startswith("gpg-pubkey"):
            pk.append((parts[0], parts[1], parts[2]))
    return sorted(set(pk), key=lambda p: (p[0].lower(), p[1]))


def _names(items) -> list[str]:
    out = []
    for x in items if isinstance(items, list) else []:
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, list) and x and isinstance(x[0], str):
            out.append(x[0])
        elif isinstance(x, dict):
            n = x.get("nevra") or x.get("name")
            if isinstance(n, str):
                out.append(n)
    return out


def changed_packages(status: dict | None) -> dict[str, list[str]]:
    """Packages changed on this computer, on top of the BugOS image (rpm-ostree install/override). Normally empty."""
    booted = next((d for d in (status or {}).get("deployments", []) if isinstance(d, dict) and d.get("booted")), {})
    out = {
        "added": sorted(set(_names(booted.get("requested-packages")) + _names(booted.get("packages"))
                            + _names(booted.get("requested-local-packages")))),
        "removed": sorted(set(_names(booted.get("requested-base-removals")) + _names(booted.get("base-removals")))),
        "replaced": sorted(set(_names(booted.get("requested-base-local-replacements"))
                               + _names(booted.get("base-local-replacements"))
                               + _names(booted.get("base-remote-replacements")))),
    }
    return {k: v for k, v in out.items() if v}


def flatpak_apps(run=run) -> list[dict]:
    """Flatpak apps (the Store's apps), with their version: {name, id, version, branch, where}."""
    code, out = run(["flatpak", "list", "--app", "--columns=name,application,version,branch,installation"], timeout=60)
    apps = []
    for line in (out or "").splitlines() if code == 0 else []:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].strip():
            parts += [""] * (5 - len(parts))
            apps.append({"name": parts[0].strip() or parts[1].strip(), "id": parts[1].strip(),
                         "version": parts[2].strip(), "branch": parts[3].strip(), "where": parts[4].strip()})
    return sorted(apps, key=lambda a: a["name"].lower())


# =============================================================== all of it ===

def gather(run=run) -> dict:
    """Everything the Update details page shows (slow: run it in the background)."""
    status = read_status(run)
    return {"deployments": deployments(status), "history": history(status),
            "changed": changed_packages(status), "packages": rpm_packages(run), "apps": flatpak_apps(run),
            "status_ok": status is not None}


def support_text(info: dict, version: str = "", updates: str = "") -> str:
    """'Copy details': the versions, the history, changed packages and apps, as plain text for a forum or an issue."""
    lines = [f"BugOS {nice_version(version)}".rstrip()]
    if updates:
        lines.append(f"{t('Updates', 'Updates')}: {updates}")
    for d in info.get("deployments", []):
        built = time.strftime("%Y-%m-%d", time.localtime(d["timestamp"])) if d.get("timestamp") else "?"
        bits = [f"BugOS {nice_version(d['version']) or '?'}", t(f"gebouwd {built}", f"built {built}")]
        if d.get("digest"):
            bits.append(d["digest"])
        if d.get("image"):
            bits.append(d["image"])
        if d.get("pinned"):
            bits.append(t("vastgezet", "pinned"))
        lines.append(f"{role_name(d['role'])}: " + ", ".join(bits))
    h = info.get("history") or {}
    fmt = "%Y-%m-%d %H:%M"
    lines.append(t("Laatst gezocht naar updates: ", "Last checked for updates: ")
                 + (time.strftime(fmt, time.localtime(h["last_check"])) if h.get("last_check") else "?"))
    if h.get("last_install"):
        v = f" (BugOS {nice_version(h['last_install_version'])})" if h.get("last_install_version") else ""
        lines.append(t("Laatste update geïnstalleerd: ", "Last update installed: ")
                     + time.strftime(fmt, time.localtime(h["last_install"])) + v)
    changed = info.get("changed") or {}
    for key, (nl, en) in (("added", ("Toegevoegde pakketten", "Added packages")),
                          ("removed", ("Weggehaalde pakketten", "Removed packages")),
                          ("replaced", ("Vervangen pakketten", "Replaced packages"))):
        if changed.get(key):
            lines.append(f"{t(nl, en)}: " + ", ".join(changed[key]))
    if not changed and info.get("status_ok", True) is not False:   # unknown without an answer from rpm-ostree
        lines.append(t("Veranderde pakketten: geen", "Changed packages: none"))
    lines.append(t(f"Systeempakketten: {len(info.get('packages', []))}", f"System packages: {len(info.get('packages', []))}"))
    lines.append(f"Linux: {platform.release()}")
    apps = info.get("apps") or []
    if apps:
        lines.append(t(f"Flatpak-apps ({len(apps)}):", f"Flatpak apps ({len(apps)}):"))
        lines += [f"  {a['id']} {a['version'] or a['branch']}".rstrip() + (f" ({a['where']})" if a["where"] else "")
                  for a in apps]
    return "\n".join(lines)
