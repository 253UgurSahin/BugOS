#!/usr/bin/env python3
"""Scaling for apps (Settings > Display > Advanced scaling, and a Windows program's High DPI scaling).

  A. bugos_app_scaling with fake programs (kreadconfig6, kwriteconfig6, gdbus, wine) in a temporary home: 'Fix
     scaling for apps' writes kdeglobals [KScreen] XwaylandClientsScale, where KWin looks, and tells KWin;
     the Windows text size (LogPixels) is Automatic (the display scale while apps scale themselves, 96 otherwise) or
     fixed; a program's override is its Image File Execution Options dpiAwareness (2 = program, 0 = system, removed
     for default); the .reg goes into the Windows folder once (a stamp), again only when it changed; the .exe comes
     from the uninstall entry's DisplayIcon.
  B. bugos-exe applies it before it starts a program (python3 -I ... apply-wine).
  C. Settings (preview): the Advanced scaling expander under the scale, its rows hidden until it opens (and search
     opens it), Beta labels, the switch and the text size choice; Apps > Advanced options of a Windows program has
     High DPI scaling.

Run: QT_QPA_PLATFORM=offscreen python3 tools/test_app_scaling.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYLIB = ROOT / "system_files/usr/lib/bugos/python"
sys.path.insert(0, str(PYLIB))
TMP = Path(tempfile.mkdtemp(prefix="bugos-app-scaling-"))
BIN, KDE, LOG = TMP / "bin", TMP / "kde", TMP / "log"
for d in (BIN, KDE, TMP / "home/.config", TMP / "home/.local/share/bugos/windows/drive_c"):
    d.mkdir(parents=True)
LOG.write_text("")


def fake(name: str, body: str) -> None:
    (BIN / name).write_text("#!/usr/bin/bash\n" + body + "\n")
    (BIN / name).chmod(0o755)


# kreadconfig6/kwriteconfig6: one file per file/group/key; every write and call goes to the log.
fake("kreadconfig6", f'f="{KDE}/$2.$4.$6"; if [ -f "$f" ]; then cat "$f"; else echo "${{8:-}}"; fi')
fake("kwriteconfig6", f'echo "kwriteconfig6 $*" >>"{LOG}"; printf "%s" "${{!#}}" >"{KDE}/$2.$4.$6"')
fake("busctl", f'echo "busctl $*" >>"{LOG}"')
fake("wine", f'echo "wine $* WINEPREFIX=$WINEPREFIX" >>"{LOG}"; [ "$2" = /S ] && cp "$WINEPREFIX/drive_c/bugos-scaling.reg" "{TMP}/applied.reg"; exit 0')
fake("logger", "exit 0")
os.environ.update(PATH=f"{BIN}:{os.environ['PATH']}", HOME=str(TMP / "home"), XDG_CONFIG_HOME=str(TMP / "home/.config"),
                  WINEPREFIX=str(TMP / "home/.local/share/bugos/windows"), BUGOS_WINE=str(BIN / "wine"), LC_ALL="en_US.UTF-8",
                  LANG="en_US.UTF-8", LANGUAGE="")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

failures = 0


def check(ok: bool, text: str) -> None:
    global failures
    print(("OK    " if ok else "FAIL  ") + text)
    if not ok:
        failures += 1


def log_lines() -> list[str]:
    return LOG.read_text().splitlines()


import bugos_app_scaling as sc  # noqa: E402

# --- A. The backend ----------------------------------------------------------------------------------------------
check(sc.apps_scale_themselves(), "XwaylandClientsScale unset: apps scale themselves (Plasma's default)")
# KWin 6.8 (Workspace::updateXwaylandScale) reads this from kdeglobals [KScreen], and again when it hears that it changed;
# 'reconfigure' does not do it. BugOS wrote it in kwinrc [Xwayland], where nobody looks (B258).
NOTICE = "busctl --user emit /kdeglobals org.kde.kconfig.notify ConfigChanged a{saay} 1 KScreen 1 20 " + \
    " ".join(str(b) for b in b"XwaylandClientsScale")
check(sc.set_apps_scale_themselves(False) and not sc.apps_scale_themselves()
      and log_lines() == ["kwriteconfig6 --file kdeglobals --group KScreen --key XwaylandClientsScale --notify false", NOTICE],
      f"Fix scaling for apps off: kdeglobals [KScreen] XwaylandClientsScale=false, and KWin hears it ({log_lines()})")
check(sc.set_apps_scale_themselves(True) and sc.apps_scale_themselves(), "and on again")

data = sc.load()
check(data == {"wine_dpi": "auto", "scale": 1.0, "apps": {}}, f"no file: Automatic, scale 1.0, no programs ({data})")
data["scale"] = 1.5
check(sc.log_pixels(data, True) == 144 and sc.log_pixels(data, False) == 96,
      "Automatic at 150 %: 144 DPI while apps scale themselves, 96 while KWin scales them")
check(sc.log_pixels({**data, "wine_dpi": 125}, False) == 120, "a fixed 125 %: 120 DPI whatever KWin does")
reg = sc.reg_text(144, {"notepad++.exe": "application", "old.exe": "system", "back.exe": "default"})
check(reg.startswith("REGEDIT4\r\n") and '"LogPixels"=dword:00000090' in reg
      and "Image File Execution Options\\notepad++.exe]\r\n\"dpiAwareness\"=dword:00000002" in reg
      and "Image File Execution Options\\old.exe]\r\n\"dpiAwareness\"=dword:00000000" in reg
      and "Image File Execution Options\\back.exe]\r\n\"dpiAwareness\"=-" in reg,
      "the .reg: LogPixels, dpiAwareness 2 (program) or 0 (system), removed for default")

# No Windows folder yet: nothing to do, and that is fine (bugos-exe applies it after making one).
LOG.write_text("")
check(sc.set_wine_dpi(150) and not any(r.startswith("wine") for r in log_lines()),
      "no Windows folder yet: the choice is saved, Wine is not started")
check(json.loads((TMP / "home/.config/bugos/app-scaling.json").read_text())["wine_dpi"] == 150,
      "saved in ~/.config/bugos/app-scaling.json")
check(not sc.set_wine_dpi(300) and sc.load()["wine_dpi"] == 150, "an unknown size is refused")

(TMP / "home/.local/share/bugos/windows/system.reg").write_text(
    'WINE REGISTRY Version 2\n\n'
    '[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\Notepad++] 1700000000\n'
    '"DisplayIcon"="C:\\\\Program Files\\\\Notepad++\\\\notepad++.exe,0"\n'
    '"DisplayName"="Notepad++"\n\n'
    '[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\NoIcon] 1700000000\n'
    '"DisplayName"="No icon"\n', encoding="utf-8")
check(sc.exe_for("Notepad++") == "notepad++.exe" and sc.exe_for("NoIcon") is None,
      "the .exe of a program: from DisplayIcon (without ',0'); none without one")
LOG.write_text("")
check(sc.apply_wine() and any("wine regedit /S C:\\bugos-scaling.reg" in r and f"WINEPREFIX={TMP / 'home/.local/share/bugos/windows'}" in r
                              for r in log_lines()),
      "a Windows folder: one 'wine regedit /S' in the BugOS Windows folder")
check('"LogPixels"=dword:00000090' in (TMP / "applied.reg").read_bytes().decode(), "150 % fixed: LogPixels 144")
LOG.write_text("")
check(sc.apply_wine() and not log_lines(), "nothing changed: Wine is not started again (the stamp)")
check(sc.set_app_choice("Notepad++.exe", "system") and any("regedit" in r for r in log_lines())
      and "notepad++.exe]\r\n\"dpiAwareness\"=dword:00000000" in (TMP / "applied.reg").read_bytes().decode(),
      "a program set to System: dpiAwareness 0 for notepad++.exe, applied at once")
check(sc.app_choice("notepad++.exe") == "system" and not sc.set_app_choice("x.bat", "system")
      and not sc.set_app_choice("a.exe", "nonsense"), "the choice is read back; a non-.exe or unknown choice refused")
sc.set_app_choice("notepad++.exe", "default")
check('"dpiAwareness"=-' in (TMP / "applied.reg").read_bytes().decode(), "back to Default: the value is removed")
sc.set_wine_dpi("auto")
LOG.write_text("")
sc.remember_scale(1.25)
check('"LogPixels"=dword:00000078' in (TMP / "applied.reg").read_bytes().decode() and sc.load()["scale"] == 1.25,
      "Automatic follows a new display scale (125 %: 120 DPI)")
LOG.write_text("")
sc.remember_scale(1.25)
check(not log_lines(), "the same scale again: nothing to do")
check(sc.main(["x", "apply-wine"]) == 0 and sc.main(["x"]) == 2, "CLI: apply-wine (exit 0 always), usage otherwise")

# --- B. bugos-exe --------------------------------------------------------------------------------------------------
exe = (ROOT / "system_files/usr/bin/bugos-exe").read_text(encoding="utf-8")
check('python3 -I "$PYLIB/bugos_app_scaling.py" apply-wine' in exe
      and exe.find('bugos_app_scaling.py" apply-wine') > exe.find("export WINEPREFIX"),
      "bugos-exe applies the Windows text size before a program starts (after WINEPREFIX is set)")

# --- C. Settings ---------------------------------------------------------------------------------------------------
os.environ["BUGOS_INSTELLINGEN_VOORBEELD"] = "1"
loader = importlib.machinery.SourceFileLoader("bugos_settings_app", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("bugos_settings_app", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["bugos_settings_app"] = mod
loader.exec_module(mod)
import bugos_config as bi  # noqa: E402
import bugos_settings_search as search  # noqa: E402
from bugos_settings_onderdelen import is_beta  # noqa: E402
from PySide6.QtCore import QThreadPool  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
win = mod.Instellingen("scherm")
win.resize(1120, 1000)
win.show()


def settle() -> None:
    for _ in range(6):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


settle()
page = win.paginas["scherm"]
a = page.app_scaling
check(a.expander.isVisibleTo(page) and not a.fix_row.isVisibleTo(page) and not a.wine_row.isVisibleTo(page)
      and a.expander.property("uitklapbaar"), "Display: 'Advanced scaling' under the scale, closed")
lay = page.beeld_kaart.lay
order = [lay.indexOf(w) for w in (page.grootte_rij, a.expander, a.fix_row, a.wine_row)]
check(order == sorted(order) and order[1] - order[0] <= 2, f"right under 'Make everything bigger or smaller' ({order})")
a.expander.geklikt.emit()
settle()
check(a.fix_row.isVisibleTo(page) and a.wine_row.isVisibleTo(page) and a.expander.property("uitgeklapt"),
      "opened: Fix scaling for apps and Windows programs")
check(is_beta("scherm", "fix-scaling-for-apps") and is_beta("scherm", "windows-programs")
      and a.fix_row.badge is not None and a.wine_row.badge is not None, "both rows carry the Beta label")
check(a.fix.isChecked() and a.wine.knoppen["auto"].isChecked(), "preview: on, and Automatic")
a.fix.click()
a.wine.knoppen[150].click()
settle()
check(bi._VB["app_scaling"]["fix"] is False and bi._VB["app_scaling"]["wine_dpi"] == 150,
      "the switch and the size choice save (preview)")
from PySide6.QtGui import QAccessible  # noqa: E402


def a11y_name(w) -> str:
    return QAccessible.queryAccessibleInterface(w).text(QAccessible.Text.Name)


check(all(a11y_name(k) for k in a.wine.knoppen.values()) and a11y_name(a.fix) and a11y_name(a.expander),
      f"every control has an accessible name ({a11y_name(a.fix)!r})")
a.expander.geklikt.emit()
settle()
check(not a.fix_row.isVisibleTo(page), "closed again")
check(search.reveal(page, a.fix_row) and a.fix_row.isVisibleTo(page), "search opens the expander to show the row")

import bugos_settings_apps as sa  # noqa: E402

dlg = sa.AppOptionsDialog(win, {"naam": "Notepad++", "soort": "windows", "sleutel": "Notepad++", "exe": "notepad++.exe"})
check(dlg.dpi is not None and dlg.dpi.knoppen["default"].isChecked(), "Apps > a Windows program: High DPI scaling, Default")
dlg.dpi.knoppen["application"].click()
check(bi._VB["dpi_apps"]["notepad++.exe"] == "application", "picking Program saves it (preview)")
dlg2 = sa.AppOptionsDialog(win, {"naam": "Firefox", "soort": "flatpak", "id": "org.mozilla.firefox"})
check(getattr(dlg2, "dpi", None) is None, "a Store app has no High DPI scaling row")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not failures else f"{failures} failure(s).")
sys.stdout.flush()
os._exit(1 if failures else 0)
