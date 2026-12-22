#!/usr/bin/env python3
"""Test of the one calm install window (bugos_install_window.py) and of 'bugos-windows uninstall', offscreen:
  - driven over stdin like bugos-exe does: confirm, the stages, done with Open, error; quit and end of input close it;
  - the uninstall window: one question, then the uninstaller without questions (a fake Wine removes the program from
    the registry files), its starters gone, Done; Cancel changes nothing (exit 2);
  - for the last program it offers to remove the Windows folder too, and that happens, or it says why not.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_install_window.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYLIB = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
TMP = Path(tempfile.mkdtemp(prefix="bugos-install-window-test-"))
errors = 0


def check(condition: bool, what: str) -> None:
    global errors
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        errors += 1


ENV = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(PYLIB), HOME=str(TMP / "home"),
           XDG_DATA_HOME=str(TMP / "data"), XDG_CONFIG_HOME=str(TMP / "config"), XDG_CACHE_HOME=str(TMP / "cache"),
           XDG_RUNTIME_DIR=str(TMP / "run"), DISPLAY=":0", LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8")
(TMP / "run").mkdir(mode=0o700)

# --- Driven over stdin (bugos-exe) ---
DRIVER = r'''
import sys
from PySide6.QtCore import QTimer
import bugos_install_window as iw

def click():
    w = iw.InstallWindow._last
    if w.mode in ("confirm", "done", "error"):
        if w.mode == "confirm" and not w.check.isHidden():
            w.check.setChecked(True)
        w.primary.click()

orig = iw.InstallWindow.__init__
def init(self, *a, **k):
    orig(self, *a, **k)
    iw.InstallWindow._last = self
    t = QTimer(self)
    t.timeout.connect(click)
    t.start(100)
iw.InstallWindow.__init__ = init
sys.exit(iw.main(sys.argv))
'''
commands = ("title\tInstall a Windows program\n"
            "confirm\tInstall \"X\"?\tA Windows program.\tInstall\tChoose options…\n"
            "stage\t1\tPreparing\nnote\tThe first time, this takes a few minutes.\nstage\t2\tInstalling \"X\"\n"
            "stage\t3\tAdding to Start\ndone\t\"X\" is installed\tYou find it in Start.\tOpen\n"
            "error\t\"Y\" was not installed\tOne line.\n"
            "confirm\tUninstall?\t\tUninstall\t\tAlso remove the Windows folder\nquit\n")
try:
    r = subprocess.run([sys.executable, "-c", DRIVER], input=commands, capture_output=True, text=True, env=ENV,
                       timeout=60)
    answers = r.stdout.split()
except subprocess.TimeoutExpired:
    r, answers = None, ["timeout"]
check(r is not None and r.returncode == 0 and r.stdout.splitlines() == ["install", "open", "done", "install checked"],
      f"stdin: confirm, done with Open, error and a ticked checkbox answer, then quit closes it ({answers})")
try:
    r = subprocess.run([sys.executable, "-c", "import sys, bugos_install_window as iw; sys.exit(iw.main(sys.argv))"],
                       input="title\tX\nstage\t2\tInstalling\n", capture_output=True, text=True, env=ENV, timeout=30)
    ended = r.returncode == 0
except subprocess.TimeoutExpired:
    ended = False
check(ended, "stdin: the end of the input closes the window (bugos-exe stopped), also while it works")
no_screen = dict(ENV, DISPLAY="", WAYLAND_DISPLAY="")
r = subprocess.run([sys.executable, "-c", "import sys, bugos_install_window as iw; sys.exit(iw.main(sys.argv))"],
                   input="", capture_output=True, text=True, env=no_screen, timeout=30)
check(r.returncode == 3, "without a screen it exits 3 at once (bugos-exe keeps its plain dialogs)")

# --- bugos-windows uninstall ---
prefix = TMP / "home" / ".local" / "share" / "bugos" / "windows"
prog = prefix / "drive_c" / "Program Files" / "Bug Tool"
prog.mkdir(parents=True)
(prog / "unins000.exe").write_bytes(b"MZ Inno Setup Setup Data")
(prog / "Bug Tool.lnk").write_bytes(b"")
REG = (r'''WINE REGISTRY Version 2

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\BugTool_is1] 1700000000
"DisplayName"="Bug Tool"
"UninstallString"="\"C:\\Program Files\\Bug Tool\\unins000.exe\""
''')
starter = TMP / "data" / "applications" / "wine" / "Programs" / "Bug Tool" / "Bug Tool.desktop"
starter.parent.mkdir(parents=True)
bin_ = TMP / "bin"
bin_.mkdir()
log = TMP / "wine.log"
# A fake Wine: 'uninstaller --list' reads the registry file like Wine; the Inno uninstaller with /VERYSILENT
# removes the program (its registry entry and its shortcut).
(bin_ / "wine").write_text(f'''#!/usr/bin/bash
echo "$*" >>"{log}"
if [ "$1" = uninstaller ] && [ "$2" = --list ]; then
    grep -q BugTool_is1 "$WINEPREFIX/system.reg" && echo "BugTool_is1|||Bug Tool"
    [ ! -e "{TMP}/not-on-disk" ] || echo "Second|||Second"
    exit 0
fi
case "$*" in *unins000.exe*/VERYSILENT*) : >"$WINEPREFIX/system.reg"; rm -f "{prog / 'Bug Tool.lnk'}" ;; esac
exit 0
''')
(bin_ / "wine").chmod(0o755)
for tool in ("logger", "update-desktop-database", "update-mime-database"):
    (bin_ / tool).write_text("#!/usr/bin/bash\nexit 0\n")
    (bin_ / tool).chmod(0o755)
# Its server runs as long as there is a file 'wine-runs'. When it stops, it writes what was installed last (the file
# 'not-on-disk') to the registry file.
(bin_ / "wineserver").write_text(f'''#!/usr/bin/bash
[ "$1" != -k0 ] || {{ [ -e "{TMP}/wine-runs" ]; exit; }}
[ ! -e "{TMP}/not-on-disk" ] || cat "{TMP}/not-on-disk" >>"$WINEPREFIX/system.reg"
rm -f "{TMP}/wine-runs" "{TMP}/not-on-disk"
''')
(bin_ / "wineserver").chmod(0o755)
UNINSTALL = r'''
import runpy, sys
from PySide6.QtCore import QTimer
import bugos_install_window as iw
choice = sys.argv.pop(1)

def click():
    w = iw.InstallWindow._last
    if w.mode == "confirm":
        offered = not w.check.isHidden()
        print("ASK", w.check.text() if offered else "-", flush=True)
        if offered and choice == "folder":
            w.check.setChecked(True)
        (w.cancel if choice == "cancel" else w.primary).click()
    elif w.mode in ("done", "error"):
        print("END", w.mode, w.heading.text(), w.detail.text(), flush=True)
        w.primary.click()

orig = iw.InstallWindow.__init__
def init(self, *a, **k):
    orig(self, *a, **k)
    iw.InstallWindow._last = self
    t = QTimer(self)
    t.timeout.connect(click)
    t.start(100)
iw.InstallWindow.__init__ = init
sys.argv = [sys.argv[1]] + sys.argv[2:]
runpy.run_path(sys.argv[0], run_name="__main__")
'''
SCRIPT = str(ROOT / "system_files" / "usr" / "bin" / "bugos-windows")
uenv = dict(ENV, PATH=f"{bin_}:{os.environ['PATH']}", WINEPREFIX=str(prefix))


def uninstall(choice: str) -> subprocess.CompletedProcess:
    (prefix / "system.reg").write_text(REG, encoding="utf-8")
    starter.write_text("[Desktop Entry]\nType=Application\nName=Bug Tool\n"
                       f'Exec=env "WINEPREFIX={prefix}" wine "C:\\\\\\\\Program Files\\\\\\\\Bug Tool\\\\\\\\Bug Tool.lnk"\n')
    log.write_text("")
    try:
        return subprocess.run([sys.executable, "-c", UNINSTALL, choice, SCRIPT, "uninstall", "--starter", str(starter)],
                              capture_output=True, text=True, env=uenv, timeout=120)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(e.cmd, 124, "", "timeout")


r = uninstall("cancel")
check(r.returncode == 2 and log.read_text() == "" and starter.exists(),
      f"uninstall from Start, Cancel: nothing runs, nothing changes (exit {r.returncode})")
r = uninstall("uninstall")
check(r.returncode == 0 and "END done Bug Tool has been uninstalled" in r.stdout,
      f"uninstall from Start: one question, then 'Bug Tool has been uninstalled' (exit {r.returncode}, "
      f"{r.stdout.strip()!r} {r.stderr.strip()[-300:]!r})")
check("C:\\Program Files\\Bug Tool\\unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART" in log.read_text()
      and "uninstaller --remove" not in log.read_text(),
      "uninstall: the Inno uninstaller ran without questions; Wine's uninstaller window was not needed")
check(not starter.exists() and not starter.parent.exists(), "uninstall: its start menu starter and folder are gone")

# B253: 'Also remove the Windows folder' with the last program. The home folder is a link here, like /home on BugOS.
(TMP / "link").symlink_to(TMP / "home")
uenv |= {"HOME": str(TMP / "link"), "WINEPREFIX": str(TMP / "link" / prefix.relative_to(TMP / "home"))}
OFFER = "ASK Also remove the Windows folder (C: drive)"
second = "\n[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\Second] 1\n\"DisplayName\"=\"Second\"\n"


def last_one(choice: str, just_installed: bool = False, opened: str = "") -> tuple[str, bool]:
    """Uninstall Bug Tool: what the window shows, and whether the Windows folder is still there. opened: the Windows
    folder of a Windows program that is open meanwhile."""
    prog.mkdir(parents=True, exist_ok=True)
    (prog / "unins000.exe").write_bytes(b"MZ Inno Setup Setup Data")
    (prog / "Bug Tool.lnk").write_bytes(b"")
    starter.parent.mkdir(parents=True, exist_ok=True)
    if just_installed:
        (TMP / "not-on-disk").write_text(second, encoding="utf-8")
        (TMP / "wine-runs").touch()
    other = subprocess.Popen(["bash", "-c", r"exec -a 'C:\Other\other.exe' sleep 60"], stderr=subprocess.DEVNULL,
                             env=uenv | {"WINEPREFIX": opened}) if opened else None
    try:
        return uninstall(choice).stdout.strip(), prefix.exists()
    finally:
        if other is not None:
            other.kill()
            other.wait()


said, there = last_one("cancel")
check(said == OFFER and log.read_text() == "",
      f"B253: the last program: it offers to remove the Windows folder too, and starts no Wine for that ({said!r})")
said, there = last_one("folder", just_installed=True)
check(said == "ASK -\nEND done Bug Tool has been uninstalled" and there,
      f"B253: another program that was just installed (only the running Wine knows it): no such offer ({said!r})")
said, there = last_one("folder", opened=uenv["WINEPREFIX"])
check(said == f"{OFFER}\nEND done Bug Tool has been uninstalled The Windows folder was not removed because a Windows "
      "program is still using it." and there,
      f"B253: a Windows program is open: the folder stays, and it says so ({said!r})")
said, there = last_one("folder")
check(said == f"{OFFER}\nEND done Bug Tool has been uninstalled" and not there,
      f"B253: nothing else there: the Windows folder is gone ({said!r}, still there: {there})")
said, there = last_one("folder", opened=str(TMP / "steam" / "compatdata" / "620" / "pfx"))
check(said == f"{OFFER}\nEND done Bug Tool has been uninstalled" and not there,
      f"B253: a game with a Windows folder of its own is open: does not count ({said!r}, still there: {there})")

import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if errors == 0 else f"{errors} failure(s).")
sys.exit(1 if errors else 0)
