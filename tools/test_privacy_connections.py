#!/usr/bin/env python3
"""Test of Privacy details' list of connections (system_files/usr/share/bugos/privacy/connections.json).

What we check:
  - the file is valid, every entry has a unique id, a row text in English and Dutch (bugos_settings_meer
    .connection_text), an icon, and a Settings page that exists;
  - every host that BugOS code contacts (http://, https:// and docker:// addresses, container registries) in
    /usr/bin, /usr/libexec and /usr/lib/bugos/python is in connections.json, or in the short list below of links people
    open themselves and names that are not a connection (XML namespaces). So a new background connection cannot ship
    without being listed;
  - the hosts of the base image's own background traffic (NetworkManager's connectivity check, chrony, geoclue) and the
    opt-in traffic BugOS switches on for apps (FSR 4 / DLSS upgrade in Proton, mod managers, Firefox) are listed;
  - Firefox's diagnostic data is off by default (pref(), not lockPref()) in BugOS's Firefox defaults.

Usage:  python3 tools/test_privacy_connections.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYS = ROOT / "system_files"
PY = SYS / "usr/lib/bugos/python"
CONNECTIONS = SYS / "usr/share/bugos/privacy/connections.json"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# Hosts in BugOS code that are not a connection BugOS makes by itself: links a person clicks (a website button in the
# Store, Help's "Open browser" on a Wi-Fi sign-in page, a web page shown in a browser), and XML/SVG namespaces.
USER_OPENED = {
    "neverssl.com": "Help and Welcome: 'Open browser' on a Wi-Fi with a sign-in page",
    "apps.gnome.org": "Store: an app's website button",
    "gitlab.gnome.org": "Store: an app's website button",
    "musescore.org": "Store: an app's website button",
    "nickvision.org": "Store: an app's website button",
    "www.strawberrymusicplayer.org": "Store: an app's website button",
    "www.protondb.com": "Store: a game's 'ProtonDB' link",
    "areweanticheatyet.com": "Store: a game's anti-cheat link",
    "claude.com": "Store: the maker's download page of a direct app",
    "claude.ai": "a comment in bugos-webapp (a web app's window class)",
    "drive.google.com": "Cloud backup: 'Open in browser'",
}
NOT_A_CONNECTION = {"www.w3.org", "www.freedesktop.org", "linux.duke.edu",   # XML namespaces and spec links
                    "schemas.microsoft.com"}                                # the Windows answer file's namespace

URL = re.compile(r"\b(?:https?|docker)://([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
REGISTRY = re.compile(r"\b(ghcr\.io|quay\.io|docker\.io|registry\.fedoraproject\.org)/")
# What the base image itself sends in the background (not in BugOS code): NetworkManager's connectivity check
# (/usr/lib/NetworkManager/conf.d/20-connectivity-fedora.conf), chrony's pool, geoclue's Wi-Fi lookups (BeaconDB), and
# fwupd's LVFS remote (/etc/fwupd/remotes.d/lvfs.conf), which the Store's Drivers page refreshes through fwupdmgr.
BASE_IMAGE = {"fedoraproject.org", "2.fedora.pool.ntp.org", "api.beacondb.net", "cdn.fwupd.org"}


def code_files(roots: list[Path]):
    for root in roots:
        for p in sorted(root.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".png", ".svg"):
                yield p


def hosts_in(paths) -> dict[str, set[str]]:
    """{host: {file, ...}} for every address in these files."""
    found: dict[str, set[str]] = {}
    for p in paths:
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in list(URL.finditer(text)) + list(REGISTRY.finditer(text)):
            where = str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)
            found.setdefault(m.group(1).lower(), set()).add(where)
    return found


# ------------------------------------------------------------------------------------------------- the file ---
data = json.loads(CONNECTIONS.read_text(encoding="utf-8"))
entries = data.get("connections") or []
ids = [e.get("id") for e in entries]
check(data.get("format") == 1 and entries and len(ids) == len(set(ids)) and all(isinstance(i, str) for i in ids),
      f"connections.json: format 1, {len(ids)} entries, each with its own id")
check(all(set(e) <= {"id", "hosts", "to", "page", "group"} and e.get("group") in ("bugos", "apps")
          and isinstance(e.get("hosts", []), list) for e in entries),
      "connections.json: only known fields; group is 'bugos' or 'apps'")
check(all(e.get("hosts") or e.get("to") for e in entries), "every entry says who receives it (hosts or 'to')")
listed = {h.lower() for e in entries for h in e.get("hosts") or []}

# Row texts: through t() in bugos_settings_meer (so they are translated), English and Dutch.
import bugos_base  # noqa: E402

texts = {}
for language in ("en", "nl"):
    bugos_base.TAAL = language
    import importlib  # noqa: E402

    import bugos_settings_meer as sm  # noqa: E402
    importlib.reload(sm)
    texts[language] = {i: sm.connection_text(i) for i in ids}
missing = [i for i in ids if not all(texts[lang][i][0] and texts[lang][i][1] for lang in ("en", "nl"))]
check(not missing, f"every entry has a name and a 'when' in English and Dutch ({missing or 'all'})")
check(texts["en"]["firefox"] == ("Firefox diagnostic data", "Off by default · can be turned on in Firefox")
      and texts["en"]["connectivity"][1] == "Every 5 minutes while connected",
      "row texts: short OS wording ('Off by default', 'Every 5 minutes while connected')")
check(set(sm.CONNECTION_ICONS) == set(ids), "every entry has an icon, and no icon without an entry")
check(sm.connection_text("nope") == ("", ""), "an unknown id: no row text (the page skips it)")
# Pages: the keys of Settings pages ('sleutel, icoon = "privacy", ...').
page_keys = set()
for p in PY.glob("bugos_settings_*.py"):
    page_keys |= set(re.findall(r'sleutel, icoon = "([^"]+)"', p.read_text(encoding="utf-8")))
page_keys |= set(re.findall(r'sleutel, icoon = "([^"]+)"', (SYS / "usr/bin/bugos-settings").read_text()))
bad_pages = [e["id"] for e in entries if e.get("page") and e["page"] not in page_keys]
check(not bad_pages and "privacy" in page_keys and "graphics-card" in page_keys,
      f"every 'page' is a Settings page ({bad_pages or 'all'})")

# ------------------------------------------------------------------------------- hosts in BugOS code ---
code = hosts_in(code_files([SYS / "usr/bin", SYS / "usr/libexec", PY]))
check(len(code) > 20 and "ghcr.io" in code and "dl.flathub.org" in code, f"the scan finds BugOS's hosts ({len(code)})")
unlisted = {h: sorted(f) for h, f in code.items() if h not in listed and h not in USER_OPENED
            and h not in NOT_A_CONNECTION}
check(not unlisted, "every host in BugOS code is in connections.json or is a link people open themselves: "
      + (", ".join(f"{h} ({f[0]})" for h, f in sorted(unlisted.items())) or "all"))
stale = sorted(h for h in USER_OPENED if h not in code)
check(not stale, f"the list of links people open has no hosts that are gone from the code ({stale or 'none'})")
# The scan really fails on a new background host: a fake file with one.
with tempfile.TemporaryDirectory() as tmp:
    fake = Path(tmp) / "usr/libexec/bugos-new-thing"
    fake.parent.mkdir(parents=True)
    fake.write_text('curl -s "https://telemetry.example.net/collect"\nskopeo inspect docker://quay.io/x/y\n')
    found = {h for h in hosts_in([fake]) if h not in listed and h not in USER_OPENED}
    check(found == {"telemetry.example.net"}, f"the scan catches a new host in a new script ({found})")

check(BASE_IMAGE <= listed, f"the base image's background traffic is listed ({sorted(BASE_IMAGE - listed) or 'all'})")
by_id = {e["id"]: e for e in entries}
check({"fsr4", "dlss", "mods", "firefox"} <= set(by_id) and all(by_id[i]["group"] == "apps"
                                                                for i in ("fsr4", "dlss", "mods", "firefox")),
      "opt-in traffic apps make (FSR 4 and DLSS upgrade, mod managers, Firefox) is listed under Apps")
check(by_id["fsr4"]["page"] == by_id["dlss"]["page"] == "graphics-card" and by_id["connectivity"]["page"] == "privacy",
      "FSR 4 / DLSS lead to Graphics card, connectivity checks to Privacy and security")
check("api.github.com" in by_id["direct-apps"]["hosts"], "direct apps (api.github.com, daily) are listed")
# Family-safe DNS: resolvers BugOS sends every lookup to over DNS-over-TLS (no http:// address in the code, so the scan
# above cannot see them): each provider's TLS name is listed, and the row leads to Family.
import bugos_family  # noqa: E402
tls_names = {p.tls_name for p in bugos_family.PROVIDERS.values()}
check(tls_names <= set(by_id.get("family-dns", {}).get("hosts", [])) and by_id["family-dns"]["page"] == "family",
      f"Family-safe DNS: every family filter resolver is listed ({sorted(tls_names - set(by_id.get('family-dns', {}).get('hosts', [])))  or 'all'})")
firmware = (PY / "bugos_firmware.py").read_text(encoding="utf-8")
check("refresh" in firmware and by_id.get("firmware", {}).get("hosts") == ["cdn.fwupd.org"],
      "firmware: fwupdmgr refresh (the Store's Drivers page) is listed as the LVFS connection")
nm_conf_note = (PY / "bugos_config_meer.py").read_text(encoding="utf-8")
check("fedoraproject.org/static/hotspot.txt" in nm_conf_note, "the connectivity check's address is documented")

# ------------------------------------------------------------------------------------------------ Firefox ---
js = (SYS / "usr/share/bugos/firefox-systemconfig/defaults/pref/bugos.js").read_text(encoding="utf-8")
prefs = dict(re.findall(r'^pref\("([^"]+)",\s*([^)]+)\);', js, re.M))
off = ("datareporting.healthreport.uploadEnabled", "datareporting.policy.dataSubmissionEnabled",
       "toolkit.telemetry.enabled", "app.shield.optoutstudies.enabled")
check(all(prefs.get(k) == "false" for k in off), "Firefox: diagnostic data, telemetry and studies off by default")
check("lockPref(" not in js and prefs.get("browser.tabs.inTitlebar") == "0",
      "Firefox: defaults only (pref, never lockPref), the title bar default stays")

print()
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
