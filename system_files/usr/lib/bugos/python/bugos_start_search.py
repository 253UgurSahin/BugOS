"""What search in Start finds besides apps, files and settings (StartMenu.qml, `extra` in the data of bugos-start-data):

  * actions: Shut down, Restart, Sleep, Sign out, Lock, the recycle bin and the calendar;
  * apps of the Store that are not installed: 'spotify' opens the Store on that app instead of finding nothing;
  * `names`: other names people type for an app they have ('paint', 'word', 'control panel').

No Qt: bugos-start-data runs it each time Start opens, and tools/test_start_search.py tests it on its own.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path

import bugos_store_aliases as store_aliases
from bugos_base import t, zoeksleutel

# (id, what it does, nl, en, icon, other names). What it does: `power:<x>` for bugos-start-data --aan-uit, `bin` for the
# recycle bin in Files, `calendar` for the calendar of the shell.
ACTIONS = [
    ("power:uitzetten", "Uitzetten", "Shut down", "system-shutdown", "shutdown power off turn off afsluiten uitschakelen"),
    ("power:herstarten", "Opnieuw opstarten", "Restart", "system-reboot", "reboot herstarten herstart"),
    ("power:slaap", "Slaapstand", "Sleep", "system-suspend", "suspend standby slaap hibernate"),
    ("power:uitloggen", "Afmelden", "Sign out", "system-log-out", "log out logout log off signout uitloggen"),
    ("power:slot", "Vergrendelen", "Lock", "system-lock-screen", "lock screen vergrendel op slot"),
    ("bin", "Prullenbak", "Recycle Bin", "user-trash", "trash wastebasket deleted files verwijderde bestanden"),
    ("calendar", "Agenda", "Calendar", "x-office-calendar", "kalender date datum"),
]

# Names of Windows for apps that are part of BugOS or LibreOffice (its apps have ids of their own, so the names of the Store
# do not reach them).
OWN_NAMES = {
    "bugos-settings.desktop": ["Control Panel", "Configuratiescherm", "PC settings"],
    "bugos-disks.desktop": ["Disk Management", "Schijfbeheer", "diskmgmt"],
    "bugos-task-manager.desktop": ["Resource Monitor", "Broncontrole", "Performance Monitor"],
    "org.libreoffice.LibreOffice.writer.desktop": ["Word", "Microsoft Word", "winword"],
    "org.libreoffice.LibreOffice.calc.desktop": ["Excel", "Microsoft Excel"],
    "org.libreoffice.LibreOffice.impress.desktop": ["PowerPoint", "Microsoft PowerPoint"],
    "org.libreoffice.LibreOffice.base.desktop": ["Access", "Microsoft Access"],
}


def keys(names: Iterable[str]) -> list[str]:
    """Names as search keys, each once."""
    return list(dict.fromkeys(k for k in map(zoeksleutel, names) if k))


def actions(can_sleep: bool) -> list[dict]:
    out = []
    for what, nl, en, icon, words in ACTIONS:
        if what == "power:slaap" and not can_sleep:
            continue
        out.append({
            "id": f"action-{what}", "pad": what, "naam": t(nl, en), "uitleg": t("Actie", "Action"), "icoon": icon,
            "soort": "actie", "zoek": zoeksleutel(f"{nl} {en} {words}"), "names": keys([nl, en]),
        })
    return out


def other_names() -> dict[str, list[str]]:
    """App id (of Flathub, or 'bugos-files') -> the names of Windows and macOS programs it stands in for."""
    out: dict[str, list[str]] = {}
    for alias in store_aliases.aliases():
        for target in alias.targets:
            out.setdefault(target.app_id.lower(), []).extend(alias.terms.values())
    return out


def add_names(apps: list[dict], names: dict[str, list[str]]) -> None:
    """Gives the apps you have their other names, for search only."""
    for a in apps:
        mine = [*OWN_NAMES.get(a["id"], []), *names.get(a["id"].removesuffix(".desktop").lower(), [])]
        if mine:
            a["names"] = keys(mine)
            a["zoek"] = " ".join([a.get("zoek", ""), *a["names"]])


def what_it_is(row: dict) -> str:
    """The line of the Store about an app: only searched in, never shown."""
    return t(row.get("nl") or "", row.get("en") or "")


def store_apps(catalogue: Path, installed: Callable[[str], bool], names: dict[str, list[str]]) -> list[dict]:
    """The apps in the Store's own list that are not on this computer. A damaged or missing list gives none."""
    try:
        rows = json.loads(catalogue.read_text(encoding="utf-8"))["apps"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    out = []
    for row in rows if isinstance(rows, list) else []:
        try:
            app_id, name = row["id"], row["naam"]
            if "builtin" in row or installed(app_id):
                continue
            what = what_it_is(row)
        except (KeyError, TypeError, AttributeError):
            continue
        mine = keys(names.get(app_id.lower(), []))
        out.append({
            "id": f"store-{app_id}", "pad": app_id, "naam": name, "uitleg": t("Ophalen in de Winkel", "Get it in the Store"),
            "icoon": "bugos-store", "soort": "winkel", "names": mine,
            "zoek": zoeksleutel(" ".join([name, what, *mine])),
        })
    return out
