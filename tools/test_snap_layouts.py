#!/usr/bin/env python3
"""Test of BugOS Snap Layouts: the KWin script (system_files/usr/share/kwin/scripts/bugos_snaplayouts), what the title bars
ask it (decoration/src/button.cpp, bugos_titlebar.py) and the switch in Settings > Multitasking.

KWin is not here: the script runs in a plain QJSEngine with stand-ins for workspace, registerShortcut and callDBus. The panel
itself is tested in tools/test_shell.py.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_snap_layouts.py
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["BUGOS_BRON"] = str(Path(__file__).resolve().parent.parent / "system_files")

from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtQml import QJSEngine  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "system_files/usr/share/kwin/scripts/bugos_snaplayouts"
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))
failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


def settle() -> None:
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()


# ------------------------------------------------------------------------------------------------ the script ---
meta = json.loads((PACKAGE / "metadata.json").read_text(encoding="utf-8"))
MAIN = PACKAGE / "contents" / meta["X-Plasma-MainScript"]
check(meta["KPlugin"]["Id"] == PACKAGE.name and meta["KPackageStructure"] == "KWin/Script" and meta["X-Plasma-API"] == "javascript"
      and MAIN.is_file(), "the package: its id is its folder name, and the script is there")

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication(sys.argv)
engine = QJSEngine()
engine.evaluate("""
    var actions = {}, calls = [], answer = null, done = [];
    function registerShortcut(name, text, keys, f) { actions[name] = { text: text, keys: keys, run: f }; return true; }
    function callDBus(service, path, face, method, request, f) { calls.push([service, path, face, method, JSON.parse(request)]); answer = f; }
    var screen = { name: "DP-2", geometry: { x: 1920, y: 100, width: 2560, height: 1440 } };
    var app = { normalWindow: true, resizeable: true, maximizable: true, fullScreen: false, minimized: false, deleted: false,
                output: screen, frameGeometry: { x: 2000, y: 150, width: 900, height: 600 }, tile: null };
    var other = { normalWindow: true };
    var workspace = { activeWindow: app, cursorPos: { x: 2800, y: 165 } };
    ["Left", "Right", "Top", "Bottom", "TopLeft", "TopRight", "BottomLeft", "BottomRight"].forEach(function (n) {
        workspace["slotWindowQuickTile" + n] = function () { done.push([n, workspace.activeWindow === app]); };
    });
""")
loaded = engine.evaluate(MAIN.read_text(encoding="utf-8"), str(MAIN))
check(not loaded.isError(), f"the script loads ({loaded.toString() if loaded.isError() else 'no errors'})")


def js(code: str):
    value = engine.evaluate(f"JSON.stringify({code})")
    if value.isError():
        raise RuntimeError(value.toString())
    return json.loads(value.toString()) if value.isString() else None


keys = js("Object.keys(actions).map(function (n) { return [n, actions[n].keys]; })")
check(keys == [["BugOS Snap Layouts", "Meta+Z"], ["BugOS Snap Layouts Pointer", ""]], f"two actions: Meta+Z, and one without keys ({keys})")
js("actions['BugOS Snap Layouts Pointer'].run() || 0")
call = js("calls")[-1]
check(call == ["org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell", "snapLayouts",
               {"screen": "DP-2", "x": 880, "y": 90, "pointer": True, "current": ""}],
      f"the pointer: the shell is asked with the place on that screen, under the title bar ({call})")
js("(workspace.activeWindow = other, answer('top-right'), 0)")
check(js("done") == [["TopRight", True]], f"the choice goes to the window it was asked for, also if another one is active now ({js('done')})")
js("(done = [], answer(''), answer('nonsense'), 0)")
check(js("done") == [], "no choice, or a part that does not exist: nothing happens")
js("(app.tile = { relativeGeometry: { x: 0, y: 0, width: 0.5, height: 1 } }, workspace.activeWindow = app, actions['BugOS Snap Layouts'].run(), 0)")
call = js("calls")[-1][4]
check(call == {"screen": "DP-2", "x": 980, "y": 90, "pointer": False, "current": "left"},
      f"Meta+Z: at the end of the title bar, with the part where the window is now ({call})")
js("(answer('left'), 0)")
check(js("done") == [], "the part where the window already is: it stays (KWin would send it to the next screen)")
for change, what in (("app.fullScreen = true", "a fullscreen window"), ("app.fullScreen = false, app.resizeable = false", "a window of a fixed size"),
                     ("app.resizeable = true, workspace.activeWindow = null", "no window")):
    before = len(js("calls"))
    js(f"({change}, actions['BugOS Snap Layouts'].run(), 0)")
    check(len(js("calls")) == before, f"{what}: no panel")

# ------------------------------------------------------------------------- who asks: the title bars and the shell ---
import bugos_titlebar as tb  # noqa: E402

button = (ROOT / "decoration/src/button.cpp").read_text(encoding="utf-8")
shell = (ROOT / "shell/src/schil.h").read_text(encoding="utf-8")
check('"BugOS Snap Layouts Pointer"' in button and "Q_SCRIPTABLE QString snapLayouts(const QString &request)" in shell,
      "the decoration asks for the action that the script has, and the shell has the method that the script calls")

asked: list[str] = []
tb.invoke_kwin = asked.append
tb.own_title_bar_active = lambda app_id=None: True
w = QWidget()
w.resize(600, 300)
buttons = tb.WindowButtons(parent=w)
w.show()
w.activateWindow()
settle()
buttons.max.underMouse = lambda: True   # (offscreen has no pointer)
app.sendEvent(buttons.max, QEvent(QEvent.Type.Enter))
check(buttons.rest.isActive(), "a BugOS app: the pointer on maximize starts to wait")
app.sendEvent(buttons.max, QEvent(QEvent.Type.Leave))
check(not buttons.rest.isActive(), "a BugOS app: and leaves again: no panel")
buttons._rested()
check(asked == ["BugOS Snap Layouts Pointer"], f"a BugOS app: when it rests there, the panel is asked for ({asked})")
w.setFixedSize(600, 300)
buttons._rested()
check(len(asked) == 1, "a BugOS app: not for a window of a fixed size")

# ------------------------------------------------------------------------------------------------- the setting ---
import bugos_config as bi  # noqa: E402
import bugos_settings_multitasking as mt  # noqa: E402

written: list[tuple] = []
bi.VOORBEELD = False
bi.kde_schrijf = lambda *a: written.append(a) or True
bi.kwin_herlees = lambda: written.append("reconfigure")
mt.set_snap_layouts(False)
check(written == [("kwinrc", "Plugins", "bugos_snaplayoutsEnabled", "false"), "reconfigure"], f"the switch writes what KWin reads ({written})")
kwinrc = (ROOT / "system_files/etc/xdg/kwinrc").read_text(encoding="utf-8")
check(re.search(r"^bugos_snaplayoutsEnabled=true$", kwinrc, re.M) is not None, "on by default")

print("\nAll good." if not failures else f"\n{failures} check(s) failed.")
sys.exit(1 if failures else 0)
