"""Keyboard shortcuts for Settings > Devices > Keyboard > Keyboard shortcuts, without Qt widgets.

Every global shortcut on BugOS lives in KDE's shortcut service, kglobalaccel (part of KWin), which keeps them in
~/.config/kglobalshortcutsrc. This module reads and changes them over D-Bus with busctl, the way KDE's own module
(kcm_keys) does, and hides what BugOS does not expose:

    /kglobalaccel  org.kde.KGlobalAccel        allComponents -> ao, setForeignShortcutKeys(as, a(ai)),
                                               blockGlobalShortcuts(b)
    /component/X   org.kde.kglobalaccel.Component  allShortcutInfos -> a(ssssssaiai):
        action id, action name, component id, component name, context id, context name, keys, default keys

An action is named by [component id, action id, component name, action name]. A key is a Qt key combination (the key
plus the Qt modifier bits, e.g. Meta+E = 268435525). kglobalaccel 6 sends a key either as one int or as a sequence of
four ints ((ai), the VM test of bugos-panel with KWin 6.8.3); both are read, and only the first key of a sequence is
used (BugOS sets one key per shortcut). setForeignShortcutKeys tells the app that owns the action, like kcm_keys.

kglobalaccel does not refuse a key that another action already has (bugos-panel, VM test 2026-11-30), so conflicts
are found here (conflicts()) and Settings asks before it takes a key away from another action.

Hidden: KDE parts BugOS does not ship or replaces (activities, KRunner, the emoji picker, Spectacle, Dolphin, the KDE
system monitor, Konsole when BugOS hides it), and any org.kde app whose .desktop file is gone or hidden. Never hidden: the
parts in SYSTEM, also when their name looks like an app (org.kde.kscreen.desktop has Windows key + P). Test hooks:
BUGOS_APPLICATIONS (the folder of .desktop files). Tested by tools/test_shortcuts.py with a fake kglobalaccel.
"""

from __future__ import annotations

import copy
import os
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import bugos_config as _c
from bugos_base import t

DEST = "org.kde.kglobalaccel"
MAIN_PATH, MAIN_IFACE = "/kglobalaccel", "org.kde.KGlobalAccel"
COMPONENT_IFACE = "org.kde.kglobalaccel.Component"

# KDE components BugOS does not expose: activities (no activities in BugOS), KRunner (Start search does that), and
# KDE apps that BugOS replaces with its own (Characters, Snipping Tool, Files, Task Manager, Terminal).
HIDDEN = {"ActivityManager", "org.kde.krunner.desktop", "org.kde.plasma.emojier.desktop", "org.kde.spectacle.desktop",
          "org.kde.dolphin.desktop", "org.kde.plasma-systemmonitor.desktop", "org.kde.kmenuedit.desktop",
          "org.kde.konsole.desktop", "kded5", "kded6", "khotkeys", "plasma_containmentactions"}

# The system parts, in this order, with their BugOS name. Everything else that is not an app comes after them.
SYSTEM = (
    ("kwin", "Vensters en bureaubladen", "Windows and desktops"),
    ("plasmashell", "Taakbalk en Start", "Taskbar and Start"),
    ("ksmserver", "Afmelden en vergrendelen", "Sign out and lock"),
    ("org_kde_powerdevil", "Energie", "Power"),
    ("kmix", "Geluid", "Sound"),
    ("mediacontrol", "Media", "Media"),
    ("KDE Keyboard Layout Switcher", "Toetsenbordindeling", "Keyboard layout"),
    ("kaccess", "Toegankelijkheid", "Accessibility"),
    ("kcm_touchpad", "Touchpad", "Touchpad"),
    ("kscreen", "Beeldscherm", "Display"),
    ("org_kde_kscreen", "Beeldscherm", "Display"),
    # The same three in Plasma 6.8 (files in /usr/share/kglobalaccel, not apps).
    ("org.kde.screenreader.desktop", "Toegankelijkheid", "Accessibility"),
    ("org.kde.touchpadshortcuts.desktop", "Touchpad", "Touchpad"),
    ("org.kde.kscreen.desktop", "Beeldscherm", "Display"),
)
SYSTEM_IDS = [cid for cid, _nl, _en in SYSTEM]

# Not for a key: the title bar asks for this one when the pointer rests on the maximize button.
HIDDEN_ACTIONS = {("kwin", "BugOS Snap Layouts Pointer")}

# BugOS names for the shortcuts people look for most (the rest keep KDE's own name, in the session language).
ACTION_NAMES = {
    ("plasmashell", "activate application launcher"): ("Start openen", "Open Start"),
    ("plasmashell", "bugos quick link menu"): ("Snelle lijst", "Quick list"),
    ("plasmashell", "bugos quick menu"): ("Snelmenu", "Quick menu"),
    ("plasmashell", "bugos notifications"): ("Meldingen", "Notifications"),
    **{("plasmashell", f"activate task manager entry {i}"): (f"App {i} op de taakbalk", f"App {i} on the taskbar") for i in range(1, 10)},
    ("ksmserver", "Lock Session"): ("Vergrendelen", "Lock"),
    ("ksmserver", "Log Out"): ("Afmelden", "Sign out"),
    ("kwin", "Overview"): ("Taakweergave", "Task view"),
    ("kwin", "Show Desktop"): ("Bureaublad tonen", "Show desktop"),
    ("kwin", "Window Close"): ("Venster sluiten", "Close window"),
    ("kwin", "Window Maximize"): ("Venster maximaliseren", "Maximize window"),
    ("kwin", "Window Minimize"): ("Venster minimaliseren", "Minimize window"),
    ("kwin", "BugOS Snap Layouts"): ("Indelingen", "Snap layouts"),
    ("kwin", "Walk Through Windows"): ("Wisselen tussen vensters", "Switch between windows"),
}

# The shortcuts that other pages of Settings name (bugos_config_meer.SNELTOETSEN, and three rows of Accessibility), by their
# standard keys: component and action. Each of them can have other keys, so a page asks what they are now
# (bugos_settings_shortcuts.show_keys).
BY_KEYS = {
    "Win": ("plasmashell", "activate application launcher"),
    "Win + X": ("plasmashell", "bugos quick link menu"),
    "Win + A": ("plasmashell", "bugos quick menu"),
    "Win + N": ("plasmashell", "bugos notifications"),
    "Win + 1": ("plasmashell", "activate task manager entry 1"),
    "Win + E": ("bugos-files.desktop", "_launch"),
    "Win + I": ("bugos-settings.desktop", "_launch"),
    "Win + Shift + S": ("bugos-knip.desktop", "_launch"),
    "Win + .": ("bugos-tekens.desktop", "Emoji"),
    "Win + V": ("plasmashell", "show-on-mouse-pos"),
    "Win + L": ("ksmserver", "Lock Session"),
    "Ctrl + Alt + T": ("bugos-terminal.desktop", "_launch"),
    "Ctrl + Shift + Esc": ("bugos-task-manager.desktop", "_launch"),
    "Win + Alt + F": ("bugos-performance-overlay.desktop", "_launch"),
    "Win + Alt + G": ("bugos-captures.desktop", "SaveReplay"),
    "Win + Alt + R": ("bugos-captures.desktop", "Record"),
    "Alt + Shift + PrtSc": ("bugos-contrast.desktop", "_launch"),
    "Win + Z": ("kwin", "BugOS Snap Layouts"),
    "Alt + Tab": ("kwin", "Walk Through Windows"),
    "Win + Ctrl + Enter": ("org.kde.screenreader.desktop", "toggleScreenReader"),
    "Win + =": ("kwin", "view_zoom_in"),
    "Win + -": ("kwin", "view_zoom_out"),
    "Win + Ctrl + I": ("kwin", "Invert"),
}

# Qt key codes the page needs without Qt: the Windows key alone (Qt::Key_Meta).
KEY_META = 0x01000022


@dataclass
class Shortcut:
    component: str              # kglobalaccel's id: 'kwin', 'bugos-captures.desktop'
    component_name: str         # KDE's name of the component
    action: str                 # 'Window Maximize'
    kde_name: str               # KDE's name of the action, in the session language
    name: str                   # what the page shows (a BugOS name, else KDE's)
    keys: list[int] = field(default_factory=list)
    defaults: list[int] = field(default_factory=list)

    @property
    def action_id(self) -> list[str]:
        return [self.component, self.action, self.component_name, self.kde_name]

    @property
    def changed(self) -> bool:
        return sorted(self.keys) != sorted(self.defaults)


@dataclass
class Component:
    id: str
    name: str
    area: str                   # 'system' or 'apps'
    shortcuts: list[Shortcut] = field(default_factory=list)


# ------------------------------------------------------------------------------------------------------ busctl ---

def _busctl(*args: str) -> tuple[int, list]:
    """busctl --user call org.kde.kglobalaccel ... --json=short: (exit code, the return values). busctl prints
    {"type": "ao", "data": [<return value>, ...]}."""
    from bugos_config_zien import lees_busctl
    code, out = _c.draai("busctl", "--user", "call", DEST, *args, "--json=short", timeout=10)[:2]
    values = lees_busctl(out) if code == 0 else []
    return code, (values[0] if values and isinstance(values[0], list) else [])


def first_key(value) -> int:
    """One key from what kglobalaccel sends: an int, or a sequence ([k1, k2, k3, k4], maybe in a struct)."""
    while isinstance(value, (list, tuple)):
        if not value:
            return 0
        value = value[0]
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_keys(value) -> list[int]:
    """kglobalaccel's key list (ai or a(ai)) -> [key, ...] without empty ones."""
    if not isinstance(value, (list, tuple)):
        return []
    keys = []
    for item in value:
        k = first_key(item)
        if k and k not in keys:
            keys.append(k)
    return keys


def _app_hidden(component: str) -> bool:
    """A KDE app (org.kde.*.desktop) whose .desktop file is gone or hidden (NoDisplay): BugOS does not offer it."""
    if not (component.startswith("org.kde.") and component.endswith(".desktop")):
        return False
    path = Path(os.environ.get("BUGOS_APPLICATIONS", "/usr/share/applications")) / component
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True
    return any(line.strip().lower() in ("nodisplay=true", "hidden=true") for line in text.splitlines())


def hidden(component: str) -> bool:
    return component in HIDDEN or component not in SYSTEM_IDS and _app_hidden(component)


def component_name(component: str, kde_name: str) -> str:
    for cid, nl, en in SYSTEM:
        if cid == component:
            return t(nl, en)
    return kde_name or component.removesuffix(".desktop")


def action_name(component: str, action: str, kde_name: str) -> str:
    names = ACTION_NAMES.get((component, action))
    return t(*names) if names else (kde_name or action)


def _order(c: Component) -> tuple:
    return (c.area != "system", SYSTEM_IDS.index(c.id) if c.id in SYSTEM_IDS else len(SYSTEM_IDS), c.name.lower())


def read_components(paths: list[str], infos_of) -> list[Component]:
    """Build the list from allComponents' paths and a function that gives allShortcutInfos of one path."""
    uit: dict[str, Component] = {}
    for path in paths:
        for info in infos_of(path) or []:
            if not isinstance(info, (list, tuple)) or len(info) < 8:
                continue
            action, kde_name, comp, comp_name = (str(x) for x in info[:4])
            if not action or not kde_name or hidden(comp) or (comp, action) in HIDDEN_ACTIONS:
                continue
            c = uit.get(comp)
            if c is None:
                c = uit[comp] = Component(comp, component_name(comp, comp_name),
                                          "apps" if comp.endswith(".desktop") and comp not in SYSTEM_IDS else "system")
            c.shortcuts.append(Shortcut(comp, comp_name, action, kde_name, action_name(comp, action, kde_name),
                                        parse_keys(info[6]), parse_keys(info[7])))
    for c in uit.values():
        c.shortcuts.sort(key=lambda s: s.name.lower())
    return sorted((c for c in uit.values() if c.shortcuts), key=_order)


def components() -> list[Component] | None:
    """Every shortcut BugOS shows, by component. None when kglobalaccel does not answer (no KWin session)."""
    if _c.VOORBEELD:
        if _c._VB.get("sneltoetsen") is None:
            _c._VB["sneltoetsen"] = copy.deepcopy(sample())
        return _c._VB["sneltoetsen"]
    code, out = _busctl(MAIN_PATH, MAIN_IFACE, "allComponents")
    if code != 0 or not out or not isinstance(out[0], list):
        return None

    def infos_of(path: str) -> list:
        code_c, res = _busctl(str(path), COMPONENT_IFACE, "allShortcutInfos")
        return res[0] if code_c == 0 and res and isinstance(res[0], list) else []
    return read_components([str(p) for p in out[0]], infos_of)


def set_keys(sc: Shortcut, keys: list[int]) -> bool:
    """Give an action these keys (empty: no shortcut). kglobalaccel saves them and tells the app."""
    if _c.VOORBEELD:
        for c in components() or []:
            for s in c.shortcuts:
                if s.component == sc.component and s.action == sc.action:
                    s.keys = list(keys)
        sc.keys = list(keys)
        return True
    args = [MAIN_PATH, MAIN_IFACE, "setForeignShortcutKeys", "asa(ai)", "4", *sc.action_id, str(len(keys))]
    for k in keys:
        args += ["4", str(int(k)), "0", "0", "0"]
    ok = _busctl(*args)[0] == 0
    if ok:
        sc.keys = list(keys)
    return ok


@contextmanager
def blocked():
    """While Settings records a new key, other shortcuts must not fire (Win+E would open Files). kglobalaccel keeps them off
    until somebody turns them on again, also when Settings is gone. So a shell does both: it reads what we never send, and
    goes on when our end of that pipe closes, for whatever reason (B412)."""
    if _c.VOORBEELD:
        yield
        return
    call = f"busctl --user --timeout=5 call {DEST} {MAIN_PATH} {MAIN_IFACE} blockGlobalShortcuts b"
    with subprocess.Popen(["sh", "-c", f"trap '' TERM; {call} true; echo; read -r _; {call} false"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as shell:
        shell.stdout.readline()   # they are off now
        yield


def conflicts(comps: list[Component], key: int, own: Shortcut | None = None) -> list[Shortcut]:
    """The other actions that already have this key (also hidden components' are not seen here: those are KDE's)."""
    return [s for c in comps for s in c.shortcuts if key in s.keys
            and not (own is not None and s.component == own.component and s.action == own.action)]


def find(comps: list[Component], component: str, action: str) -> Shortcut | None:
    return next((s for c in comps for s in c.shortcuts if s.component == component and s.action == action), None)


# ------------------------------------------------------------------------------------------------------ sample ---
# Pictures and tests (BUGOS_INSTELLINGEN_VOORBEELD): a few components like a BugOS PC has. KDE's names are plain
# strings (they come from KDE, not from BugOS's translations).
_META, _CTRL, _ALT, _SHIFT = 0x10000000, 0x04000000, 0x08000000, 0x02000000


def sample() -> list[Component]:
    def s(comp, comp_name, action, kde_name, keys, defaults=None):
        return Shortcut(comp, comp_name, action, kde_name, action_name(comp, action, kde_name), list(keys),
                        list(keys if defaults is None else defaults))
    kwin = Component("kwin", component_name("kwin", "KWin"), "system", [
        s("kwin", "KWin", "Overview", "Toggle Overview", [_META | 0x57]),
        s("kwin", "KWin", "Show Desktop", "Peek at Desktop", [_META | 0x44]),
        s("kwin", "KWin", "Window Close", "Close Window", [_ALT | 0x01000033]),
        s("kwin", "KWin", "Window Maximize", "Maximize Window", [_META | 0x01000013, _META | 0x01000016]),
        s("kwin", "KWin", "Window Minimize", "Minimize Window", [_META | 0x4D]),
        s("kwin", "KWin", "Walk Through Windows", "Walk Through Windows", [_ALT | 0x01000001]),
        s("kwin", "KWin", "Switch to Desktop 1", "Switch to Desktop 1", [_META | 0x01000030]),
        s("kwin", "KWin", "Switch to Desktop 2", "Switch to Desktop 2", [_META | 0x01000031]),
    ])
    shell = Component("plasmashell", component_name("plasmashell", "Plasma"), "system", [
        s("plasmashell", "Plasma", "activate application launcher", "Activate Application Launcher",
          [KEY_META, _ALT | 0x01000030]),
        s("plasmashell", "Plasma", "activate task manager entry 1", "Activate Task Manager Entry 1", [_META | 0x31]),
    ])
    session = Component("ksmserver", component_name("ksmserver", "Session Management"), "system", [
        s("ksmserver", "Session Management", "Lock Session", "Lock Session", [_META | 0x4C]),
        s("ksmserver", "Session Management", "Log Out", "Log Out", [_CTRL | _ALT | 0x01000007]),
    ])
    captures = Component("bugos-captures.desktop", "Captures", "apps", [
        s("bugos-captures.desktop", "Captures", "SaveClip", "Save a clip", [_META | _ALT | 0x47]),
        s("bugos-captures.desktop", "Captures", "Record", "Start or stop recording", [_META | _ALT | 0x52]),
    ])
    terminal = Component("bugos-terminal.desktop", "Terminal", "apps", [
        s("bugos-terminal.desktop", "Terminal", "_launch", "Terminal", [_CTRL | _ALT | 0x54]),
    ])
    for c in (kwin, shell, session, captures, terminal):
        c.shortcuts.sort(key=lambda x: x.name.lower())
    return [kwin, shell, session, captures, terminal]
