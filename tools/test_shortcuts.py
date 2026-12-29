#!/usr/bin/env python3
"""Test of Settings > Devices > Keyboard > Keyboard shortcuts, the BugOS page instead of KDE's kcm_keys.

A fake kglobalaccel answers the busctl calls of bugos_shortcuts the way KDE's shortcut service does (allComponents,
allShortcutInfos with keys as ints and as four-int sequences, setForeignShortcutKeys) and keeps
the shortcuts it is given, like ~/.config/kglobalshortcutsrc. Checked:

  - reading: BugOS names for the system parts, apps by their own name, KDE internals hidden (activities, KRunner,
    Konsole when BugOS hides it, an org.kde app without a visible .desktop file);
  - writing: the exact setForeignShortcutKeys call, remove, reset one, reset all; other shortcuts are blocked while a
    key is recorded;
  - a key that another shortcut has: Replace takes it away from that one first, Cancel changes nothing;
  - the page: overview, one part's shortcuts, search by name and by keys, the key recording dialog (Ctrl+Alt+T, the
    Windows key alone, Esc), 'Win' instead of 'Meta';
  - Settings: the page sits under Devices right after Keyboard, the Keyboard page links to it, and 'systemsettings
    kcm_keys' (also from the Advanced page) opens it instead of KDE's window.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_shortcuts.py
"""

from __future__ import annotations

import copy
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-shortcuts-test-"))
APPS = TMP / "applications"
APPS.mkdir()
os.environ.update(LC_ALL="C.UTF-8", LANGUAGE="en", HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "config"),
                  BUGOS_APPLICATIONS=str(APPS), QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)

from PySide6.QtCore import QThreadPool, Qt  # noqa: E402
from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QWidget  # noqa: E402

app = QApplication.instance() or QApplication(["test"])
import bugos_config as bi  # noqa: E402
import bugos_settings_shortcuts as page_mod  # noqa: E402
import bugos_shortcuts as sc  # noqa: E402

failures = 0


def ok(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


def settle(rounds: int = 6) -> None:
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone(3000)
        app.processEvents()


META, CTRL, ALT, SHIFT = 0x10000000, 0x04000000, 0x08000000, 0x02000000
K = {"E": 0x45, "W": 0x57, "L": 0x4C, "T": 0x54, "D": 0x44, "P": 0x50, "S": 0x53, "Display": 0x010000D1, "TouchpadOn": 0x01000111, "F1": 0x01000030, "F4": 0x01000033, "Up": 0x01000013,
     "PgUp": 0x01000016, "Del": 0x01000007, "Tab": 0x01000001, "Meta": 0x01000022}

# .desktop files: Kate is a visible KDE app, Konsole is hidden by BugOS (NoDisplay), Spectacle is gone.
(APPS / "org.kde.kate.desktop").write_text("[Desktop Entry]\nName=Kate\nExec=kate\n")
(APPS / "org.kde.konsole.desktop").write_text("[Desktop Entry]\nName=Konsole\nNoDisplay=true\n")


class FakeKGlobalAccel:
    """kglobalaccel behind 'busctl --user call org.kde.kglobalaccel ... --json=short'."""

    def __init__(self):
        # component -> (friendly name, {action: [friendly, keys, defaults]}, key format: 'seq' (KF6) or 'int')
        self.components = {
            "kwin": ("KWin", {
                "Window Maximize": ["Maximize Window", [META | K["PgUp"], META | K["Up"]], [META | K["PgUp"]]],
                "Window Close": ["Close Window", [ALT | K["F4"]], [ALT | K["F4"]]],
                "Overview": ["Toggle Overview", [META | K["W"]], [META | K["W"]]],
                "Switch to Desktop 1": ["Switch to Desktop 1", [META | K["F1"]], [CTRL | K["F1"]]],
                "Walk Through Windows": ["Walk Through Windows", [ALT | K["Tab"]], [ALT | K["Tab"]]],
            }, "seq"),
            "plasmashell": ("Plasma", {
                "activate application launcher": ["Activate Application Launcher", [K["Meta"], ALT | K["F1"]],
                                                  [K["Meta"], ALT | K["F1"]]],
                "show dashboard": ["Show Desktop", [], [CTRL | 0x0100003B]],
            }, "int"),
            "ksmserver": ("Session Management", {
                "Lock Session": ["Lock Session", [META | K["L"]], [META | K["L"]]],
                "Log Out": ["Log Out", [CTRL | ALT | K["Del"]], [CTRL | ALT | K["Del"]]],
            }, "seq"),
            "ActivityManager": ("Activity Manager", {
                "switch-to-activity-x": ["Switch to activity \"Default\"", [], []],
                "next activity": ["Walk through activities", [META | K["Tab"]], [META | K["Tab"]]],
            }, "seq"),
            "org.kde.konsole.desktop": ("Konsole", {"_launch": ["Konsole", [CTRL | ALT | K["T"]], []]}, "seq"),
            "org.kde.spectacle.desktop": ("Spectacle", {"RectangularRegionScreenShot": ["Capture Region", [], []]},
                                          "seq"),
            "org.kde.krunner.desktop": ("KRunner", {"_launch": ["KRunner", [ALT | 0x20], [ALT | 0x20]]}, "seq"),
            "org.kde.kate.desktop": ("Kate", {"_launch": ["Kate", [], []]}, "seq"),
            # Parts of Plasma 6.8 that only have a file in /usr/share/kglobalaccel, not in /usr/share/applications (B404).
            "org.kde.kscreen.desktop": ("Display Configuration", {
                "ShowOSD": ["Switch Display", [K["Display"], META | K["P"]], [K["Display"], META | K["P"]]]}, "seq"),
            "org.kde.screenreader.desktop": ("Accessibility", {
                "toggleScreenReader": ["Toggle Screen Reader On and Off", [META | ALT | K["S"]], [META | ALT | K["S"]]]}, "seq"),
            "org.kde.touchpadshortcuts.desktop": ("Touchpad", {
                "EnableTouchpad": ["Enable Touchpad", [K["TouchpadOn"]], [K["TouchpadOn"]]]}, "seq"),
            "bugos-captures.desktop": ("Captures", {
                "SaveClip": ["Save a clip", [META | ALT | 0x47], [META | ALT | 0x47]],
                "Record": ["Start or stop recording", [META | ALT | 0x52], [META | ALT | 0x52]],
            }, "seq"),
            "bugos-terminal.desktop": ("Terminal", {"_launch": ["Terminal", [CTRL | ALT | K["T"]],
                                                                [CTRL | ALT | K["T"]]]}, "seq"),
        }
        self.calls: list[tuple] = []
        self.up = True

    def path(self, comp: str) -> str:
        return "/component/" + "".join(ch if ch.isalnum() else "_" for ch in comp)

    def keys_out(self, keys: list[int], fmt: str) -> list:
        return [[[k, 0, 0, 0]] for k in keys] if fmt == "seq" else list(keys)

    def __call__(self, *cmd, timeout=None, **_kw):
        self.calls.append(cmd)
        if not self.up:
            return 1, ""
        if cmd[:4] != ("busctl", "--user", "call", sc.DEST) or cmd[-1] != "--json=short":
            return 1, ""
        path, iface, method, *args = cmd[4:-1]
        if (path, iface, method) == ("/kglobalaccel", "org.kde.KGlobalAccel", "allComponents"):
            return 0, json.dumps({"type": "ao", "data": [[self.path(c) for c in self.components]]}) + "\n"
        if iface == "org.kde.kglobalaccel.Component" and method == "allShortcutInfos":
            comp = next((c for c in self.components if self.path(c) == path), None)
            if comp is None:
                return 1, ""
            name, actions, fmt = self.components[comp]
            infos = [[a, f, comp, name, "default", "Default Context", self.keys_out(keys, fmt),
                      self.keys_out(defaults, fmt)] for a, (f, keys, defaults) in actions.items()]
            return 0, json.dumps({"type": "a(ssssssaiai)", "data": [infos]}) + "\n"
        if method == "setForeignShortcutKeys":
            # asa(ai) 4 comp action compF actionF N (4 k 0 0 0)...
            assert args[0] == "asa(ai)" and args[1] == "4", args
            comp, action = args[2], args[3]
            n = int(args[6])
            rest = args[7:]
            keys = [int(rest[i * 5 + 1]) for i in range(n)]
            assert all(rest[i * 5] == "4" for i in range(n)) and len(rest) == 5 * n, rest
            self.components[comp][1][action][1] = keys
            return 0, json.dumps({"type": "", "data": []}) + "\n"
        return 1, ""

    def keys(self, comp: str, action: str) -> list[int]:
        return self.components[comp][1][action][1]


fake = FakeKGlobalAccel()
real_draai = bi.draai
bi.draai = fake

# ================================================================ reading ===
comps = sc.components()
ids = [c.id for c in comps]
ok(ids == ["kwin", "plasmashell", "ksmserver", "org.kde.screenreader.desktop", "org.kde.touchpadshortcuts.desktop",
           "org.kde.kscreen.desktop", "bugos-captures.desktop", "org.kde.kate.desktop", "bugos-terminal.desktop"],
   f"reading: the system parts first in BugOS order, then the apps; KDE internals hidden ({ids})")
names = {c.id: c.name for c in comps}
ok(names["kwin"] == "Windows and desktops" and names["plasmashell"] == "Taskbar and Start"
   and names["ksmserver"] == "Sign out and lock" and names["bugos-captures.desktop"] == "Captures",
   f"reading: BugOS names for the system parts, the app's own name for apps ({names})")
ok(not any(i in ids for i in ("ActivityManager", "org.kde.konsole.desktop", "org.kde.spectacle.desktop",
                              "org.kde.krunner.desktop")),
   "reading: no activities, no Konsole (hidden by BugOS), no Spectacle (gone), no KRunner")
maximize = sc.find(comps, "kwin", "Window Maximize")
ok(maximize is not None and maximize.name == "Maximize window" and maximize.keys == [META | K["PgUp"], META | K["Up"]]
   and maximize.changed, f"reading: KF6 key sequences (a(ai)) and a BugOS name ({maximize})")
start = sc.find(comps, "plasmashell", "activate application launcher")
ok(start is not None and start.name == "Open Start" and start.keys == [K["Meta"], ALT | K["F1"]] and not start.changed,
   "reading: keys as plain ints (ai) too; the Windows key alone")
ok(sc.parse_keys([[[0, 0, 0, 0]], 5, [7, 1, 0, 0], "x"]) == [5, 7] and sc.first_key([]) == 0,
   "reading: empty and odd keys are skipped")

# ============================================================ the page ===
from bugos_ui import Venster  # noqa: E402

window = Venster("test")
page = page_mod.ShortcutsPage(window)
page.ververs()
settle()


def visible_titles() -> list[str]:
    return [r.titel.text() for r in page.vak.findChildren(page_mod.Rij) if r.isVisibleTo(page)]


page.show()
settle()
over = visible_titles()
often = ["Open the start menu", "Lock", "Terminal", "Start or stop recording", "Other window", "Screen reader on or off"]
ok(over[:len(often)] == often, f"page: the overview starts with the ones that people use most ({over})")
over = over[len(often):]
ok(over == ["Windows and desktops", "Taskbar and Start", "Sign out and lock", "Accessibility", "Touchpad", "Display",
            "Captures", "Kate", "Terminal"],
   f"page: the overview lists the parts, System and Apps ({over})")
rows = [r for r in page.vak.findChildren(page_mod.Rij) if r.titel.text() == "Windows and desktops"]
rows[0].geklikt.emit()
settle()
kwin_rows = visible_titles()
ok(kwin_rows == ["Close window", "Maximize window", "Switch between windows", "Switch to Desktop 1", "Task view"],
   f"page: a part opens with its shortcuts, by name ({kwin_rows})")
max_row = next(r for r in page.vak.findChildren(page_mod.Rij) if r.titel.text() == "Maximize window")
ok(max_row.uitleg.text() == "Default: Win+PgUp" and "Win+PgUp, Win+Up" in [b.text() for b in max_row.findChildren(
    page_mod.Knop)], f"page: keys with 'Win', and the default under a changed shortcut ({max_row.uitleg.text()!r})")
amp_row = page.rij(sc.Shortcut("kwin", "KWin", "Zoom", "Zoom", "Zoom", [META | 0x26]))   # the & key of an AZERTY keyboard
amp_seen = QAction(amp_row.findChildren(page_mod.Knop)[0].text()).iconText()
ok(amp_seen == "Win+&", f"B393: page: a shortcut with the & key shows it ({amp_seen!r})")
ok(page_mod.key_text(META | K["E"]) == "Win+E" and page_mod.key_text(K["Meta"]) == "Win"
   and page_mod.key_text(CTRL | ALT | K["T"]) == "Ctrl+Alt+T", "key names: Win for the Windows key, like the Keyboard page")

page.zoek.setText("maxim")
settle()
found = visible_titles()
ok(found == ["Maximize window"], f"search: by name across all parts ({found})")
page.zoek.setText("lock")
settle()
found = visible_titles()
ok(found == ["Lock", "Sign out"], f"search: by the part's name too (Sign out and lock) ({found})")
page.zoek.setText("win+alt+g")
settle()
ok(visible_titles() == ["Save a clip"], f"search: by keys ({visible_titles()})")
page.zoek.setText("zzzz")
settle()
ok(visible_titles() == ["Nothing found"], "search: nothing found says so")
page.zoek.setText("")
page.open_deel("")
settle()

# ======================================================= changing a key ===
answers: list = []
asked: list = []
page.vraag_toets = lambda s: answers.pop(0)
page_mod.vraag_ja = lambda *a, **kw: (asked.append(a[2]), asked_answer[0])[1]
asked_answer = [False]

comps = page.comps
lock = sc.find(comps, "ksmserver", "Lock Session")
answers.append(META | K["E"])
page.verander(lock)
settle()
ok(fake.keys("ksmserver", "Lock Session") == [META | K["E"]] and not asked,
   "change: a free key is set with setForeignShortcutKeys, no question")
set_call = [c for c in fake.calls if "setForeignShortcutKeys" in c][-1]
ok(list(set_call[4:]) == ["/kglobalaccel", "org.kde.KGlobalAccel", "setForeignShortcutKeys", "asa(ai)", "4", "ksmserver",
                          "Lock Session", "Session Management", "Lock Session", "1", "4", str(META | K["E"]), "0", "0",
                          "0", "--json=short"],
   f"change: the exact call kglobalaccel gets (the action id, one key as a sequence of four) ({set_call[4:]})")

# A key that Terminal already has: Cancel changes nothing, Replace takes it away from Terminal first.
comps = page.comps
close = sc.find(comps, "kwin", "Window Close")
answers.append(CTRL | ALT | K["T"])
asked_answer[0] = False
page.verander(close)
settle()
ok(asked and "Ctrl+Alt+T is already used for 'Terminal'" in asked[-1] and fake.keys("kwin", "Window Close") == [ALT | K["F4"]]
   and fake.keys("bugos-terminal.desktop", "_launch") == [CTRL | ALT | K["T"]],
   f"conflict: asked first ({asked[-1] if asked else ''!r}); Cancel changes nothing")
answers.append(CTRL | ALT | K["T"])
asked_answer[0] = True
page.verander(sc.find(page.comps, "kwin", "Window Close"))
settle()
ok(fake.keys("kwin", "Window Close") == [CTRL | ALT | K["T"]] and fake.keys("bugos-terminal.desktop", "_launch") == [],
   "conflict: Replace gives the key to this shortcut and takes it from Terminal")
# The same for a key of a system part without an app: Windows key + P would keep switching the display (B404).
asked.clear()
asked_answer[0] = False
answers.append(META | K["P"])
page.verander(sc.find(page.comps, "kwin", "Overview"))
settle()
ok(asked and "Win+P is already used for 'Switch Display'" in asked[-1] and fake.keys("kwin", "Overview") == [META | K["W"]],
   f"conflict: Windows key + P belongs to the display, and Settings asks first ({asked[-1:]}, {fake.keys('kwin', 'Overview')})")
answers.append(None)
calls_before = len(fake.calls)
page.verander(sc.find(page.comps, "kwin", "Overview"))
settle()
ok(not any("setForeignShortcutKeys" in c for c in fake.calls[calls_before:]), "change: Cancel in the dialog changes nothing")

# Menu: Reset to default and Remove shortcut.
overview = sc.find(page.comps, "kwin", "Overview")
labels = [text for _ic, text, _f in page.menu(overview)]
ok(labels == ["Remove shortcut", "Change…"], f"menu: an unchanged shortcut has no Reset ({labels})")
next(f for _ic, text, f in page.menu(overview) if text == "Remove shortcut")()
settle()
ok(fake.keys("kwin", "Overview") == [], "menu: Remove shortcut leaves it without keys")
overview = sc.find(page.comps, "kwin", "Overview")
next(f for _ic, text, f in page.menu(overview) if text == "Reset to default")()
settle()
ok(fake.keys("kwin", "Overview") == [META | K["W"]], "menu: Reset to default puts KDE's default back")

# Reset all: every changed shortcut back to its default (asked first).
asked_answer[0] = True
page.vraag_alles_terug()
settle()
ok(fake.keys("kwin", "Window Maximize") == [META | K["PgUp"]] and fake.keys("kwin", "Window Close") == [ALT | K["F4"]]
   and fake.keys("bugos-terminal.desktop", "_launch") == [CTRL | ALT | K["T"]]
   and fake.keys("ksmserver", "Lock Session") == [META | K["L"]]
   and fake.keys("kwin", "Switch to Desktop 1") == [CTRL | K["F1"]],
   "reset all: every changed shortcut is back at its default")
page.melding.hide()
page.vraag_alles_terug()
ok("already at their defaults" in page.melding.tekst.text(), "reset all: nothing changed -> it says so, no question")

# ======================================================== recording a key ===
dialog = page_mod.KeyCaptureDialog(window, "Lock", [META | K["L"]])
dialog.show()
QTest.keyClick(dialog, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
ok(dialog.key == CTRL | ALT | K["T"] and dialog.toetsen.text() == "Ctrl+Alt+T" and dialog.bewaar.isEnabled(),
   f"recording: Ctrl+Alt+T ({dialog.toetsen.text()!r})")
QTest.keyClick(dialog, Qt.Key.Key_Tab, Qt.KeyboardModifier.AltModifier)
ok(dialog.key == ALT | K["Tab"], "recording: Alt+Tab is a key, not a focus move")
# KWin reports a key in one way only; saved in another way it is a shortcut that never works (B401, seen on KWin 6.8.4).
# Shift is used up when it makes another symbol, but counts with a letter or a key with a name. PrtSc has two names. The keys
# of the numeric keypad are keys of their own.
Mod = Qt.KeyboardModifier
KEYPAD = Mod.KeypadModifier.value
for what, key, mods, wanted, shown in (
        ("Win+Shift+1", Qt.Key.Key_Exclam, Mod.MetaModifier | Mod.ShiftModifier, META | 0x21, "Win+!"),
        ("Ctrl+Shift+/", Qt.Key.Key_Question, Mod.ControlModifier | Mod.ShiftModifier, CTRL | 0x3F, "Ctrl+?"),
        # Shift + 6 waits for a letter on a US international keyboard, the usual one in the Netherlands.
        ("Win+Shift+^", Qt.Key.Key_Dead_Circumflex, Mod.MetaModifier | Mod.ShiftModifier, META | 0x01001252, "Win+^"),
        ("Win+Shift+E", Qt.Key.Key_E, Mod.MetaModifier | Mod.ShiftModifier, META | SHIFT | K["E"], "Win+Shift+E"),
        ("Win+Shift+Up", Qt.Key.Key_Up, Mod.MetaModifier | Mod.ShiftModifier, META | SHIFT | K["Up"], "Win+Shift+Up"),
        ("Ctrl+Shift+Space", Qt.Key.Key_Space, Mod.ControlModifier | Mod.ShiftModifier, CTRL | SHIFT | 0x20, "Ctrl+Shift+Space"),
        ("Alt+PrtSc", Qt.Key.Key_SysReq, Mod.AltModifier, ALT | 0x01000009, "Alt+PrtSc"),
        ("Win+1 on the keypad", Qt.Key.Key_1, Mod.MetaModifier | Mod.KeypadModifier, META | KEYPAD | 0x31, "Win+Num+1")):
    QTest.keyClick(dialog, key, mods)
    ok(dialog.key == wanted and shown == dialog.toetsen.text(),
       f"recording: {what} as KWin reports it ({dialog.key:#x}, wanted {wanted:#x}; {dialog.toetsen.text()!r})")
# Qt has no text for an accent key: every one of them had the same strange sign (B476).
accents = {k.name[9:]: page_mod.key_text(CTRL | int(k)) for k in Qt.Key if k.name.startswith("Key_Dead_")}
ok(len(accents) > 40 and [accents[x] for x in ("Grave", "Acute", "Tilde", "Diaeresis", "Ogonek", "Belowdot")]
   == ["Ctrl+`", "Ctrl+´", "Ctrl+~", "Ctrl+¨", "Ctrl+˛", "Ctrl+Belowdot"] and all(ord(c) < 0x300 for x in accents.values() for c in x),
   f"key names: an accent key has its accent ({ascii(accents)[:200]})")
# The window follows the keys that you hold, with the names that they have on it later (B411).
held = []
for key in (Qt.Key.Key_Meta, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift):
    QTest.keyPress(dialog, key, sum((m for _k, m, _t in held), Mod.NoModifier))   # (Qt adds the key itself)
    held.append((key, {Qt.Key.Key_Meta: Mod.MetaModifier, Qt.Key.Key_Control: Mod.ControlModifier,
                       Qt.Key.Key_Alt: Mod.AltModifier, Qt.Key.Key_Shift: Mod.ShiftModifier}[key], dialog.toetsen.text()))
ok([text for *_x, text in held] == ["Win+…", "Win+Ctrl+…", "Win+Ctrl+Alt+…", "Win+Ctrl+Alt+Shift+…"],
   f"recording: the window shows the keys that you hold ({[text for *_x, text in held]})")
QTest.keyPress(dialog, Qt.Key.Key_Meta, Qt.KeyboardModifier.MetaModifier)
QTest.keyRelease(dialog, Qt.Key.Key_Meta)
ok(dialog.key == K["Meta"] and dialog.toetsen.text() == "Win", "recording: the Windows key alone, when it is let go")
QTest.keyClick(dialog, Qt.Key.Key_Escape)
ok(dialog.result() == QDialog.DialogCode.Rejected and not dialog.isVisible(), "recording: Esc cancels")

# A key that people type with is not a shortcut by itself: KWin would take it from every program, also from the search of
# Settings (B403). F keys, PrtSc and the keys for sound and media are fine alone.
NONE = Mod.NoModifier
dialog = page_mod.KeyCaptureDialog(window, "Lock", [META | K["L"]])
dialog.show()
for key, mods in ((Qt.Key.Key_E, NONE), (Qt.Key.Key_E, Mod.ShiftModifier), (Qt.Key.Key_Eacute, NONE), (Qt.Key.Key_1, NONE),
                  (Qt.Key.Key_1, Mod.KeypadModifier), (Qt.Key.Key_Space, NONE), (Qt.Key.Key_Tab, NONE),
                  (Qt.Key.Key_Backtab, Mod.ShiftModifier), (Qt.Key.Key_Return, NONE), (Qt.Key.Key_Enter, Mod.KeypadModifier),
                  (Qt.Key.Key_Left, NONE), (Qt.Key.Key_Home, Mod.ShiftModifier), (Qt.Key.Key_PageDown, NONE),
                  (Qt.Key.Key_CapsLock, NONE), (Qt.Key.Key_Menu, NONE), (Qt.Key.Key_Dead_Acute, NONE)):
    QTest.keyClick(dialog, key, mods)
    ok(not dialog.key and not dialog.bewaar.isEnabled() and dialog.nu.text().endswith(" needs Ctrl, Alt or Win"),
       f"recording: {key.name[4:]} without Ctrl, Alt or Win is refused, with the reason ({dialog.key!r}, {dialog.nu.text()!r})")
for key, mods in ((Qt.Key.Key_F5, NONE), (Qt.Key.Key_F5, Mod.ShiftModifier), (Qt.Key.Key_Print, NONE), (Qt.Key.Key_Pause, NONE),
                  (Qt.Key.Key_VolumeUp, NONE), (Qt.Key.Key_MediaTogglePlayPause, NONE), (Qt.Key.Key_Calculator, NONE)):
    QTest.keyClick(dialog, key, mods)
    ok(dialog.key == key | mods.value and dialog.bewaar.isEnabled() and dialog.nu.text() == "Now: Win+L",
       f"recording: {key.name[4:]} alone is fine ({dialog.key:#x}, {dialog.nu.text()!r})")
QTest.keyClick(dialog, Qt.Key.Key_E)
ok(dialog.key == Qt.Key.Key_Calculator and dialog.toetsen.text() == page_mod.key_text(int(Qt.Key.Key_Calculator)),
   f"recording: a refused key leaves what was recorded ({dialog.toetsen.text()!r})")
QTest.keyClick(dialog, Qt.Key.Key_Escape)

# With only a keyboard: Enter saves what the window shows, Backspace or Delete is "No shortcut", Esc cancels (B402).
CTRL_ALT = Mod.ControlModifier | Mod.AltModifier


def recorder(*presses) -> page_mod.KeyCaptureDialog:
    d = page_mod.KeyCaptureDialog(window, "Lock", [META | K["L"]])
    d.show()
    for key, mods in presses:
        QTest.keyClick(d, key, mods)
    return d


J, RETURN, ENTER = (Qt.Key.Key_J, CTRL_ALT), (Qt.Key.Key_Return, NONE), (Qt.Key.Key_Enter, Mod.KeypadModifier)
for what, presses, wanted in (("Enter", (J, RETURN), CTRL | ALT | 0x4A), ("Enter on the keypad", (J, ENTER), CTRL | ALT | 0x4A),
                              ("Tab, then Enter", (J, (Qt.Key.Key_Tab, NONE), RETURN), CTRL | ALT | 0x4A),
                              ("Backspace, then Enter", ((Qt.Key.Key_Backspace, NONE), RETURN), 0),
                              ("keys, Delete, then Enter", (J, (Qt.Key.Key_Delete, NONE), RETURN), 0)):
    d = recorder(*presses)
    ok(d.result() == QDialog.DialogCode.Accepted and not d.isVisible() and d.key == wanted,
       f"recording: {what} saves ({d.key}, {d.toetsen.text()!r}, {'closed' if not d.isVisible() else 'still open'})")
    d.done(0)
d = recorder(RETURN, ENTER)
ok(d.isVisible() and not d.bewaar.isEnabled(), "recording: Enter does nothing while there is nothing to save")
QTest.keyClick(d, Qt.Key.Key_Backspace)
ok(d.toetsen.text() == "No shortcut" and d.bewaar.isEnabled(), f"recording: Backspace shows 'No shortcut' ({d.toetsen.text()!r})")
QTest.keyClick(d, *J)
QTest.keyPress(d, Qt.Key.Key_Control, NONE)   # (Qt itself adds the key to, or takes it from, the modifiers it reports)
QTest.keyRelease(d, Qt.Key.Key_Control, Mod.ControlModifier)
ok(d.toetsen.text() == "Ctrl+Alt+J",
   f"recording: after letting go of Ctrl the window shows what Enter will save ({d.toetsen.text()!r})")
QTest.keyClick(d, Qt.Key.Key_Escape)
ok(d.result() == QDialog.DialogCode.Rejected and not d.isVisible(), "recording: Esc also cancels when something was recorded")
answers.append(0)
asked.clear()
page.verander(sc.find(page.comps, "ksmserver", "Lock Session"))
settle()
ok(fake.keys("ksmserver", "Lock Session") == [] and not asked, "change: 'No shortcut' takes the keys away, without a question")
fake.components["ksmserver"][1]["Lock Session"][1] = [META | K["L"]]

# While it records, no other shortcut works, in no window at all. So the window is gone as soon as you go to another one, and
# the shortcuts come back also when Settings crashes meanwhile (B412). Here with a stand-in for busctl.
d = recorder(J)
other = QWidget()
other.show()
other.activateWindow()
settle()
ok(not d.isVisible() and d.result() == QDialog.DialogCode.Rejected and other.isActiveWindow(),
   "recording: it stops when you go to another window")
d.done(0)
other.close()
CALLS = TMP / "busctl.log"
(TMP / "bin").mkdir()
(TMP / "bin/busctl").write_text(f'#!/bin/sh\necho "$*" >>"{CALLS}"\n')
(TMP / "bin/busctl").chmod(0o755)
os.environ["PATH"] = f"{TMP}/bin:{os.environ['PATH']}"


def blocked() -> list[str]:
    """What KDE's shortcut service was asked: 'true' is all shortcuts off, 'false' is on again."""
    lines = CALLS.read_text().splitlines() if CALLS.exists() else []
    return [line.split(" blockGlobalShortcuts b ")[1].split()[0] for line in lines]


bi.draai = real_draai
real_exec = page_mod.KeyCaptureDialog.exec
page_mod.KeyCaptureDialog.exec = lambda self: (self.zet(META | K["D"]), during.append(blocked()), QDialog.DialogCode.Accepted)[2]
during: list = []
got = page_mod.ShortcutsPage.vraag_toets(page, sc.find(page.comps, "kwin", "Overview"))
ok(got == META | K["D"] and during == [["true"]] and blocked() == ["true", "false"],
   f"recording: other shortcuts are blocked while recording and unblocked after ({during}, {blocked()})")
page_mod.KeyCaptureDialog.exec = real_exec
CALLS.unlink()
settings = subprocess.Popen([sys.executable, "-c", """import sys, time, types
sys.path.insert(0, sys.argv[1])
from PySide6.QtWidgets import QApplication, QWidget
app = QApplication([])
import bugos_settings_shortcuts as page
page.KeyCaptureDialog.exec = lambda self: (print("open", flush=True), time.sleep(60))
page.ShortcutsPage.vraag_toets(QWidget(), types.SimpleNamespace(name="Lock", keys=[]))""", str(PY)], stdout=subprocess.PIPE)
settings.stdout.readline()
settings.kill()
settings.wait()
for _ in range(50):
    if blocked()[1:]:
        break
    time.sleep(0.1)
ok(blocked() == ["true", "false"], f"recording: the other shortcuts are back when Settings crashed during it ({blocked()})")
bi.draai = fake

# ======================================================= no shortcut service ===
fake.up = False
page.ververs()
settle()
ok(visible_titles() == ["Shortcuts are not available right now"] and not page.alles_terug.isEnabled(),
   "no kglobalaccel (no KWin session): an honest line, nothing to press")
fake.up = True
bi.draai = real_draai

# ========================================================= in Settings ===
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
devices = mod.GROEP_VAN["shortcuts"]
keys = [p.sleutel for p in devices.paginas]
ok(devices.sleutel == "apparaten" and keys.index("shortcuts") == keys.index("toetsenbord") + 1,
   f"Settings: Devices > Keyboard, then Keyboard shortcuts ({keys})")
ok(mod.kde_module_args(["--kde-module", "kcm_keys"]) == ["shortcuts"],
   "Settings: 'systemsettings kcm_keys' opens the BugOS page, not KDE's window")
import bugos_kde_modules as km  # noqa: E402

ok(km.page_for("kcm_keys") == "shortcuts" and km.page_for("keys") == "shortcuts",
   "Advanced: the KDE module list sends Shortcuts to the BugOS page")
import bugos_settings_meer as sm  # noqa: E402

bi.VOORBEELD = True
went: list[str] = []
window.ga_naar = lambda key: went.append(key)
keyboard = sm.ToetsenbordPagina(window)
link = next(r for r in keyboard.findChildren(page_mod.Rij) if r.titel.text() == "Keyboard shortcuts")
link.geklikt.emit()
ok(went == ["shortcuts"], f"Keyboard page: 'Keyboard shortcuts' opens the BugOS page ({went})")

# ------------------------------------------------------ the other pages that name a shortcut (B300) ---
import bugos_config_meer as cm  # noqa: E402
from bugos_ui import Chip, Rij  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402

standard = [keys for _icon, _names, keys in cm.SNELTOETSEN]
ok(sorted(sc.BY_KEYS) == sorted([*standard, "Win + =", "Win + -", "Win + Ctrl + I"]),
   "every shortcut on the Keyboard page, and those that Accessibility names, have their action in the shortcut service")


def qt_name(keys: str) -> str:
    return keys.replace(" ", "").replace("Win", "Meta").replace("PrtSc", "Print").replace("Enter", "Return")


wrong = []
for keys, (component, action) in sc.BY_KEYS.items():   # as kglobalaccel reads them from the .desktop files of BugOS
    file = ROOT / "system_files/usr/share/applications" / component
    if component.startswith("bugos-"):
        group = "[Desktop Entry]" if action == "_launch" else f"[Desktop Action {action}]"
        part = file.read_text(encoding="utf-8").partition(group + "\n")[2].partition("\n[")[0]
        given = next((line.partition("=")[2] for line in part.splitlines() if line.startswith("X-KDE-Shortcuts=")), "")
        if qt_name(keys) not in given.split(","):
            wrong.append((keys, component, action, given))
ok(not wrong and "bugos quick link menu" in (ROOT / "shell/src/schil.cpp").read_text(encoding="utf-8"),
   f"those of BugOS's own apps and shell are the ones that these programs have ({wrong})")

service = {}
for keys, (component, action) in sc.BY_KEYS.items():
    code = QKeySequence.fromString(qt_name(keys))[0].toCombined()
    service.setdefault(component, sc.Component(component, component, "apps")).shortcuts.append(
        sc.Shortcut(component, component, action, action, action, [code], [code]))
bi._VB["sneltoetsen"] = list(service.values())
settings = mod.Instellingen("toetsenbord")
settings.show()


def on_page(key: str) -> dict[str, str]:
    """What a visit to a page says: the title of each row about a shortcut -> its keys."""
    settings.ga_naar("start")
    settings.ga_naar(key)
    settle()
    page = settings.paginas[key]
    if key == "shortcuts":   # there each has a button with its keys, to change them at once
        rows = [r for r in page.vak.findChildren(Rij) if r.property("shortcut")]
        return {r.titel.text(): r.findChildren(page_mod.Knop)[0].text() for r in rows}
    if key == "captures":   # there the keys are the line under the title
        return {r.titel.text(): r.uitleg.text() for r in page.keys_section.findChildren(Rij)}
    return {r.titel.text(): r.findChild(Chip).text() for r in page.findChildren(Rij) if r.findChild(Chip)}


def give(keys: str, *new: int) -> None:
    sc.set_keys(sc.find(sc.components(), *sc.BY_KEYS[keys]), list(new))


names_of = {keys: names[1] for _icon, names, keys in cm.SNELTOETSEN}
card = on_page("shortcuts")
ok(card == {names_of[k]: k.replace(" ", "") for k in standard},
   f"Keyboard shortcuts: 'Often used' with the standard keys, when nothing was changed ({card})")
give("Win + E", META | K["T"])
give("Win + L")
give("Win", K["Meta"], ALT | K["F1"])
give("Win + Shift + S", 0x01000009, SHIFT | 0x01000009)
give("Alt + Tab", META | 0x2B)
card = on_page("shortcuts")
seen = {k: card.get(names_of[k]) for k in ("Win + E", "Win + L", "Win", "Win + Shift + S", "Alt + Tab", "Win + I")}
ok(seen == {"Win + E": "Win+T", "Win + L": "None", "Win": "Win, Alt+F1", "Win + Shift + S": "PrtSc, Shift+PrtSc", "Alt + Tab": "Win++",
            "Win + I": "Win+I"},
   f"Keyboard shortcuts: other keys, no keys, two keys, and the ones you left alone ({seen})")
give("Win + Alt + G", META | ALT | K["S"])
give("Win + Alt + R", META | ALT | K["T"])
captures = on_page("captures")
page_c = settings.paginas["captures"]
ok(captures.get("Save a clip") == "Win + Alt + S" and captures.get("Start or stop recording") == "Win + Alt + T"
   and page_c.replay_row.uitleg.text() == "Save the last moments with Win + Alt + S.",
   f"Captures: the keys as they are now ({captures}, {page_c.replay_row.uitleg.text()!r})")
give("Win + Alt + G")
captures = on_page("captures")
ok(captures.get("Save a clip") == "None" and page_c.replay_row.uitleg.text() == "Save the last moments.",
   f"Captures: a clip without a shortcut ({captures}, {page_c.replay_row.uitleg.text()!r})")
give("Win + Alt + F", META | K["P"])
give("Alt + Shift + PrtSc", META | ALT | 0x01000004)
games, contrast = on_page("spelen"), on_page("contrast")
ok(games.get("Keyboard shortcut") == "Win + P" and contrast.get("Keyboard shortcut") == "Win + Alt + Enter",
   f"Gaming and Contrast themes: the keys as they are now ({games}, {contrast})")


def under_the_title(key: str, *titles: str) -> list[str]:
    """The lines of these rows on a page (B690)."""
    settings.ga_naar("start")
    settings.ga_naar(key)
    settle()
    found = {r.titel.text(): r.uitleg.text() for r in settings.paginas[key].findChildren(Rij)}
    return [found[title] for title in titles]


SEEING = ("Zoom", "Invert colours", "Screen reader")
reads = "Reads aloud what is on the screen"
give("Win + L", META | 0x4C)
ok(under_the_title("inloggen", "Lock the screen") == ["Windows key + L"]
   and under_the_title("zien", *SEEING) == ["Windows key and + or −", "Windows key + Ctrl + I", f"{reads} · Windows key + Ctrl + Enter"],
   "B690: Sign-in options and Accessibility: the standard keys, when nothing was changed")
give("Win + L", META | 0x51)
give("Win + =", META | 0x3D, META | 0x01000016)
give("Win + -", CTRL | ALT | 0x2D)
give("Win + Ctrl + I")
give("Win + Ctrl + Enter", META | 0x52)
seen = [*under_the_title("inloggen", "Lock the screen"), *under_the_title("zien", *SEEING)]
ok(seen == ["Windows key + Q", "Windows key + = · Ctrl + Alt + -", "No shortcut", f"{reads} · Windows key + R"],
   f"B690: these rows name the keys as they are now ({seen})")
for keys in ("Win + =", "Win + -", "Win + Ctrl + Enter"):
    give(keys)
seen = under_the_title("zien", *SEEING)
ok(seen == ["No shortcut", "No shortcut", reads], f"B690: and that there are none ({seen})")
bi._VB["sneltoetsen"] = []   # no shortcut service, or one that does not know these yet
kept = on_page("spelen")
ok(kept.get("Keyboard shortcut") == "Win + P",
   f"no answer from the shortcut service: the keys stay ({kept})")
settings.close()
bi._VB.pop("sneltoetsen")
bi.VOORBEELD = False

print(f"\n{failures} failure(s).")
sys.exit(1 if failures else 0)
