"""Scaling for apps that do not scale well by themselves (Settings > Display > Advanced scaling). No Qt.

Three parts, each on a real backend:

  * Xwayland apps (X11 apps, Wine and older games): KWin's kwinrc [Xwayland] XwaylandClientsScale. true (Plasma's
    default, 'Fix scaling for apps' on): the apps get the real pixels and scale themselves, so they are sharp; an app
    that cannot scale is small. false: KWin scales them up like a picture, the right size but blurry. Written with
    kwriteconfig6 --notify and applied with org.kde.KWin.reconfigure (the same as Plasma's Display settings).
  * Windows programs (Wine, the BugOS Windows folder ~/.local/share/bugos/windows): LogPixels under
    HKCU\\Control Panel\\Desktop, the 'text size' Windows programs draw at (96 = 100 %). Automatic: the display scale
    while apps scale themselves (then Wine draws at the real pixels, so 150 % needs 144 DPI), 96 while KWin scales
    them. Or a fixed 100-200 %.
  * One Windows program: its 'High DPI scaling override', as on the Compatibility tab in Windows: the Image File
    Execution Options value dpiAwareness of its .exe (0 = system scales it, 2 = the program scales itself), which
    Wine's user32 reads at start (dpiaware_init, LdrQueryImageFileExecutionOptions); 'default' removes the value so
    the program's manifest decides.

The choices live in ~/.config/bugos/app-scaling.json. The Windows part is applied to the Windows folder right away
(one 'wine regedit /S' with a generated .reg file) and again by bugos-exe when the .reg text changed (a stamp in
$WINEPREFIX/.bugos-scaling), so a Windows folder made later, or a display scale changed outside Settings, catches up.
Qt5 and GTK apps follow the Wayland scale themselves (Qt 5.15 and GTK 3 on Wayland); BugOS sets no QT_SCALE_FACTOR or
GDK_SCALE: those would scale twice under Wayland and cannot be undone per app.

CLI (bugos-exe): python3 -I bugos_app_scaling.py apply-wine   apply the Windows part when it changed (exit 0 always).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DPI_CHOICES = ("auto", 100, 125, 150, 175, 200)
APP_CHOICES = ("default", "application", "system")
APP_AWARENESS = {"application": 2, "system": 0}
IFEO = r"HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
STAMP = ".bugos-scaling"
EXE = re.compile(r"^[^\\/:*?\"<>|]{1,200}\.exe$", re.IGNORECASE)


def log(message: str, warning: bool = False) -> None:
    """One line to the journal (bugos-app-scaling); never fails."""
    try:
        subprocess.run(["logger", "-t", "bugos-app-scaling", "-p", "user.warning" if warning else "user.info",
                        message], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def config_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "app-scaling.json"


def load() -> dict:
    """{'wine_dpi': 'auto' or a percentage, 'scale': the display scale last seen, 'apps': {exe: choice}}."""
    try:
        data = json.loads(config_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    dpi = data.get("wine_dpi", "auto")
    apps = data.get("apps") if isinstance(data.get("apps"), dict) else {}
    scale = data.get("scale", 1.0)
    return {"wine_dpi": dpi if dpi in DPI_CHOICES else "auto",
            "scale": float(scale) if isinstance(scale, (int, float)) and 0.5 <= scale <= 4 else 1.0,
            "apps": {k.lower(): v for k, v in apps.items() if isinstance(k, str) and EXE.match(k) and v in APP_CHOICES}}


def save(data: dict) -> bool:
    path = config_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".app-scaling.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
        return True
    except OSError as e:
        log(f"cannot save {path}: {e}", warning=True)
        return False


# ------------------------------------------------------------------------------------------------- Xwayland ---

def _run(*cmd: str, timeout: int = 10) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def kwin_available() -> bool:
    """Is there a KWin config tool to read and write the setting (not on a system without Plasma)?"""
    import shutil
    return bool(shutil.which("kreadconfig6") and shutil.which("kwriteconfig6"))


def apps_scale_themselves() -> bool:
    """'Fix scaling for apps': kwinrc [Xwayland] XwaylandClientsScale (default true)."""
    code, out = _run("kreadconfig6", "--file", "kwinrc", "--group", "Xwayland", "--key", "XwaylandClientsScale",
                     "--default", "true")
    return code != 0 or out.strip().lower() != "false"


def set_apps_scale_themselves(on: bool) -> bool:
    """Write the KWin setting, tell KWin, and check it stuck. True when it worked."""
    code, _out = _run("kwriteconfig6", "--file", "kwinrc", "--group", "Xwayland", "--key", "XwaylandClientsScale",
                      "--notify", "true" if on else "false")
    if code != 0:
        log("XwaylandClientsScale: kwriteconfig6 failed", warning=True)
        return False
    _run("gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/KWin", "--method",
         "org.kde.KWin.reconfigure")
    ok = apps_scale_themselves() == on
    log(f"XwaylandClientsScale={'true' if on else 'false'}" + ("" if ok else " (did not stick)"), warning=not ok)
    return ok


# ---------------------------------------------------------------------------------------------------- Wine ---

def log_pixels(data: dict, scale_themselves: bool) -> int:
    """The DPI Windows programs draw at: a fixed choice, or Automatic (see the module docstring)."""
    choice = data.get("wine_dpi", "auto")
    if choice != "auto":
        return round(96 * int(choice) / 100)
    return round(96 * float(data.get("scale", 1.0))) if scale_themselves else 96


def reg_text(dpi: int, apps: dict[str, str]) -> str:
    """The .reg file for the Windows folder: LogPixels, and per program its dpiAwareness (or none)."""
    lines = ["REGEDIT4", "", r"[HKEY_CURRENT_USER\Control Panel\Desktop]", f'"LogPixels"=dword:{dpi:08x}', ""]
    for exe in sorted(apps):
        value = APP_AWARENESS.get(apps[exe])
        lines.append(f"[{IFEO}\\{exe}]")
        lines.append(f'"dpiAwareness"=dword:{value:08x}' if value is not None else '"dpiAwareness"=-')
        lines.append("")
    return "\r\n".join(lines) + "\r\n"


def wine_prefix() -> Path:
    import bugos_windows
    return bugos_windows.prefix()


def apply_wine(data: dict | None = None, scale_themselves: bool | None = None, force: bool = False) -> bool:
    """Write the Windows part into the Windows folder when it changed (or force). False only when Wine failed; a
    Windows folder that is not there yet is not an error (bugos-exe applies it after making one)."""
    import bugos_windows
    data = load() if data is None else data
    if scale_themselves is None:
        scale_themselves = apps_scale_themselves() if kwin_available() else True
    text = reg_text(log_pixels(data, scale_themselves), data["apps"])
    prefix = wine_prefix()
    if not bugos_windows.is_klaar():
        return True
    stamp = hashlib.sha256(text.encode()).hexdigest()[:16]
    stamp_file = prefix / STAMP
    try:
        if not force and stamp_file.read_text(encoding="utf-8").strip() == stamp:
            return True
    except OSError:
        pass
    reg = prefix / "drive_c" / "bugos-scaling.reg"
    try:
        reg.write_text(text, encoding="utf-8")
    except OSError as e:
        log(f"cannot write {reg}: {e}", warning=True)
        return False
    code, out = bugos_windows.draai(bugos_windows.WINE, "regedit", "/S", r"C:\bugos-scaling.reg", timeout=120)
    if code != 0:
        log(f"Windows programs: regedit failed ({code}): {out.strip()[-300:]}", warning=True)
        return False
    try:
        stamp_file.write_text(stamp + "\n", encoding="utf-8")
    except OSError:
        pass
    log(f"Windows programs: LogPixels={log_pixels(data, scale_themselves)}, "
        f"per program: {data['apps'] or 'none'}")
    return True


def set_wine_dpi(choice) -> bool:
    if choice not in DPI_CHOICES:
        return False
    data = load()
    data["wine_dpi"] = choice
    return save(data) and apply_wine(data)


def remember_scale(scale: float) -> None:
    """The display scale Settings shows: Automatic follows it (and catches up in the Windows folder)."""
    data = load()
    if abs(data["scale"] - scale) < 0.001:
        return
    data["scale"] = round(scale, 3)
    if save(data) and data["wine_dpi"] == "auto":
        apply_wine(data)


# ----------------------------------------------------------------------------------------- one program ---

def exe_for(key: str) -> str | None:
    """The .exe of an installed Windows program (its uninstall entry's DisplayIcon, as Windows shows it), or None."""
    import bugos_windows
    section = bugos_windows._registry_sectie(key)
    icon = bugos_windows._reg_waarde(section, "DisplayIcon") if section else None
    if not icon:
        return None
    path = icon.strip().strip('"').split(",")[0].strip().strip('"')
    name = re.split(r"[\\/]", path)[-1]
    return name.lower() if EXE.match(name) else None


def app_choice(exe: str) -> str:
    return load()["apps"].get(exe.lower(), "default")


def set_app_choice(exe: str, choice: str) -> bool:
    if choice not in APP_CHOICES or not EXE.match(exe or ""):
        return False
    data = load()
    data["apps"][exe.lower()] = choice   # 'default' stays listed once, so its value is removed from the registry
    return save(data) and apply_wine(data)


def main(argv: list[str]) -> int:
    if argv[1:2] == ["apply-wine"]:
        try:
            apply_wine()
        except Exception as e:  # noqa: BLE001 (bugos-exe must start the program whatever happens here)
            log(f"apply-wine: {e}", warning=True)
        return 0
    print("Usage: bugos_app_scaling.py apply-wine", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # run as python3 -I (bugos-exe)
    sys.exit(main(sys.argv))
