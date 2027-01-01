#!/usr/bin/env python3
"""Test of 'X stopped working' (bugos_crash.py, bugos-crash-launcher, bugos-app-stopped): reading a crash, finding
the app, when to stay quiet, the safety net to KDE's DrKonqi (same bytes, same kind of socket), and the window.

Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_crash.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files/usr/lib/bugos/python"
LAUNCHER = ROOT / "system_files/usr/libexec/bugos-crash-launcher"
WINDOW = ROOT / "system_files/usr/bin/bugos-app-stopped"
TMP = Path(tempfile.mkdtemp(prefix="bugos-crash-test-"))
HOME = TMP / "home"
DATA = TMP / "share"
for d in (HOME / ".config", HOME / ".local/share/applications", DATA / "applications"):
    d.mkdir(parents=True, exist_ok=True)
os.environ.pop("LC_ALL", None)
os.environ.pop("BUGOS_CRASH", None)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_DATA_HOME=str(HOME / ".local/share"),
                  XDG_DATA_DIRS=str(DATA), XDG_RUNTIME_DIR=str(TMP), LANG="nl_NL.UTF-8", LANGUAGE="nl",
                  BUGOS_PYTHON=str(PY), BUGOS_THEMA="licht", BUGOS_MEERDERE="1",
                  BUGOS_GPU_RESET_STAMP=str(TMP / "gpu-reset"), BUGOS_GPU_STATE=str(TMP / "gpu"))
sys.path.insert(0, str(PY))

import bugos_crash as bc  # noqa: E402

fouten = 0


def klopt(cond: bool, text: str) -> None:
    global fouten
    print(("OK    " if cond else "FOUT  ") + text, flush=True)
    if not cond:
        fouten += 1


def desktop(name: str, body: str, folder: Path = DATA / "applications") -> Path:
    p = folder / f"{name}.desktop"
    p.write_text("[Desktop Entry]\nType=Application\n" + body, encoding="utf-8")
    return p


desktop("org.kde.kate", "Name=Kate\nName[nl]=Kate (tekst)\nExec=kate -b %U\nIcon=kate\n")
desktop("org.gimp.GIMP", "Name=GIMP\nExec=/usr/bin/flatpak run --branch=stable org.gimp.GIMP %U\nIcon=org.gimp.GIMP\n")
desktop("bugos-fotos", "Name=Photos\nName[nl]=Foto's\nExec=bugos-fotos %F\nIcon=bugos-fotos\n")
desktop("org.kde.kded", "Name=KDE daemon\nExec=kded6\nNoDisplay=true\n")
desktop("org.kde.konsole", "Name=Konsole\nExec=konsole\n")


def entry(**kw) -> bytes:
    base = {"MESSAGE": "Process 4242 (kate) of user 1000 dumped core.", "COREDUMP_PID": "4242",
            "COREDUMP_UID": str(os.getuid()), "COREDUMP_EXE": "/usr/bin/kate", "COREDUMP_COMM": "kate",
            "COREDUMP_CMDLINE": "/usr/bin/kate -b", "COREDUMP_SIGNAL_NAME": "SIGSEGV", "COREDUMP_SIGNAL": "11",
            "COREDUMP_TIMESTAMP": "1765000000000000",
            "COREDUMP_USER_UNIT": "app-org.kde.kate-0f1e2d3c4b5a.scope",
            "COREDUMP_CGROUP": f"/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice/"
                               "app-org.kde.kate-0f1e2d3c4b5a.scope"}
    base.update(kw)
    return json.dumps({k: v for k, v in base.items() if v is not None}).encode()


# ---------------------------------------------------------------------------------------------------- reading
c = bc.parse_entry(entry())
klopt(c is not None and c.pid == 4242 and c.exe == "/usr/bin/kate" and c.signal == "SIGSEGV"
      and c.unit.startswith("app-org.kde.kate") and abs(c.timestamp - 1765000000) < 1 and not c.pickup,
      "parse: pid, program, signal, unit and time (microseconds) from the journal entry")
c2 = bc.parse_entry(json.dumps({"COREDUMP_PID": "7", "COREDUMP_EXE": list(b"/opt/\xffweird"),
                                "COREDUMP_SIGNAL": "6", "_DRKONQI_PICKUP": "1"}))
klopt(c2 is not None and c2.exe.startswith("/opt/") and c2.signal == "SIGABRT" and c2.pickup,
      "parse: a field as a list of bytes (not UTF-8), the signal from its number, a pickup")
klopt(bc.parse_entry(b"not json") is None and bc.parse_entry(b"[1, 2]") is None
      and bc.parse_entry(json.dumps({"MESSAGE": "hello"})) is None,
      "parse: no JSON, no object, or no COREDUMP_ fields: None")

klopt(bc.desktop_id_from_unit("app-org.kde.kate-0f1e2d3c4b5a.scope") == "org.kde.kate"
      and bc.desktop_id_from_unit("app-org.kde.kate@0f1e2d.service") == "org.kde.kate"
      and bc.desktop_id_from_unit("app-flatpak-org.gimp.GIMP-12345.scope") == "org.gimp.GIMP"
      and bc.desktop_id_from_unit("app-bugos\\x2dfotos-ab12.scope") == "bugos-fotos"
      and bc.desktop_id_from_unit("/user.slice/x/app.slice/app-gnome-org.gnome.Calculator-99.scope")
      == "org.gnome.Calculator"
      and bc.desktop_id_from_unit("plasma-plasmashell.service") == ""
      and bc.desktop_id_from_unit("session-2.scope") == "",
      "unit -> desktop id: KDE scope and service, Flatpak, escaped dash, a cgroup path; not for services")

kate = bc.find_desktop("org.kde.kate")
klopt(kate is not None and kate.name == "Kate (tekst)" and kate.icon == "kate"
      and bc.find_desktop("org.kde.kded") is None and bc.find_desktop("../etc/passwd") is None
      and bc.find_desktop("nothing.here") is None,
      "desktop: a visible app with its name in your language; NoDisplay, a path or a missing one: nothing")
desktop("org.kde.kate", "Name=My Kate\nExec=kate\n", HOME / ".local/share/applications")
klopt(bc.find_desktop("org.kde.kate").name == "My Kate", "desktop: your own copy in ~/.local wins")
(HOME / ".local/share/applications/org.kde.kate.desktop").unlink()

script = bc.Crash(pid=5, exe="/usr/bin/python3.14", comm="bugos-fotos",
                  cmdline="/usr/bin/python3 /usr/bin/bugos-fotos foto.jpg")
klopt(getattr(bc.find_app_by_exe(script), "desktop_id", "") == "bugos-fotos"
      and getattr(bc.find_app_by_exe(bc.Crash(exe="/usr/bin/kate", comm="kate")), "desktop_id", "") == "org.kde.kate"
      and bc.find_app_by_exe(bc.Crash(exe="/usr/bin/kded6", comm="kded6")) is None
      and bc.find_app_by_exe(bc.Crash(exe="/usr/libexec/helper", comm="helper")) is None,
      "by program: a BugOS script (python3 + its name), Kate; not kded (hidden) or an unknown helper")

# ---------------------------------------------------------------------------------------------------- deciding
SYS = TMP / "cgroup"
uid = os.getuid()
gone = bc.parse_entry(entry())
d = bc.decide(gone, uid, {}, now=1000.0, sys_fs=str(SYS))
klopt(d.show and d.app.desktop_id == "org.kde.kate", f"decide: Kate crashed and is gone: the window ({d.reason})")
scope = SYS / gone.cgroup.lstrip("/")
scope.mkdir(parents=True)
(scope / "cgroup.procs").write_text("4242\n")
klopt(bc.decide(gone, uid, {}, now=1000.0, sys_fs=str(SYS)).show,
      "decide: only the crashed process left in its scope: still the window")
(scope / "cgroup.procs").write_text("4242\n4300\n")
d = bc.decide(gone, uid, {}, now=1000.0, sys_fs=str(SYS))
klopt(not d.show and "still running" in d.reason, f"decide: something of Kate still runs (a helper or a tab): quiet ({d.reason})")
shell = bc.parse_entry(entry(COREDUMP_USER_UNIT="plasma-plasmashell.service",
                             COREDUMP_CGROUP="/user.slice/user-1000.slice/user@1000.service/session.slice/"
                                             "plasma-plasmashell.service"))
klopt(bc.decide(shell, uid, {}, now=1.0, sys_fs=str(SYS)).show,
      "decide: Kate started from the start menu (in the shell's cgroup): found by its program, the window")
seen: dict[str, float] = {}
first = bc.decide(bc.parse_entry(entry(COREDUMP_CGROUP="")), uid, seen, now=5000.0, sys_fs=str(SYS))
again = bc.decide(bc.parse_entry(entry(COREDUMP_CGROUP="")), uid, seen, now=5030.0, sys_fs=str(SYS))
later = bc.decide(bc.parse_entry(entry(COREDUMP_CGROUP="")), uid, seen, now=5100.0, sys_fs=str(SYS))
klopt(first.show and not again.show and "again" in again.reason and later.show,
      "decide: the same app again within a minute: quiet (a crash loop); after that a window again")
klopt(not bc.decide(bc.parse_entry(entry(COREDUMP_UID=str(uid + 1))), uid, {}).show
      and not bc.decide(bc.parse_entry(entry(_DRKONQI_PICKUP="1")), uid, {}).show
      and not bc.decide(bc.parse_entry(entry(COREDUMP_EXE="/usr/bin/plasmashell", COREDUMP_COMM="plasmashell",
                                             COREDUMP_USER_UNIT="", COREDUMP_CGROUP="")), uid, {}).show
      and not bc.decide(bc.parse_entry(entry(COREDUMP_EXE="/usr/libexec/helper", COREDUMP_COMM="helper",
                                             COREDUMP_USER_UNIT="", COREDUMP_CGROUP="")), uid, {}).show
      and not bc.decide(None, uid, {}).show,
      "decide: quiet for another user, a crash from before you signed in, the desktop itself, a helper, unreadable")
gimp = bc.parse_entry(entry(COREDUMP_EXE="/app/bin/gimp-3.0", COREDUMP_COMM="gimp-3.0",
                            COREDUMP_USER_UNIT="app-flatpak-org.gimp.GIMP-777.scope", COREDUMP_CGROUP=""))
d = bc.decide(gimp, uid, {}, now=1.0)
klopt(d.show and d.app.name == "GIMP", "decide: a Flatpak app (GIMP) is found by its scope, not its program")

path = TMP / "seen.json"
bc.save_seen(path, {"a": 100.0, "old": 1.0}, now=200.0 + 24 * 3600 - 150)
klopt(bc.load_seen(path) == {"a": 100.0} and bc.load_seen(TMP / "none.json") == {},
      "seen: remembered for a day, then forgotten; no file: empty")
(HOME / ".config/bugos").mkdir(parents=True, exist_ok=True)
klopt(not bc.kde_wanted(), "KDE's DrKonqi only if you ask for it")
(HOME / ".config/bugos/drkonqi").touch()
klopt(bc.kde_wanted(), "~/.config/bugos/drkonqi: always KDE's DrKonqi")
(HOME / ".config/bugos/drkonqi").unlink()

# ---------------------------------------------------------------------------------------------- Steam games
desktop("com.valvesoftware.Steam", "Name=Steam\nExec=/usr/bin/flatpak run com.valvesoftware.Steam @@u %U @@\n"
                                   "Icon=com.valvesoftware.Steam\n")
LIB = TMP / "SteamLibrary" / "steamapps"
(LIB / "common").mkdir(parents=True)
(LIB / "appmanifest_8930.acf").write_text('"AppState"\n{\n\t"appid"\t\t"8930"\n\t"name"\t\t"Sid Meier\'s '
                                          'Civilization V"\n\t"installdir"\t\t"Civ V"\n}\n', encoding="utf-8")


def game_entry(exe: str, **kw) -> bytes:
    scope = "app-flatpak-com.valvesoftware.Steam-1234.scope"
    return entry(COREDUMP_EXE=exe, COREDUMP_COMM=os.path.basename(exe)[:15], COREDUMP_CMDLINE=exe,
                 COREDUMP_USER_UNIT=scope, COREDUMP_CGROUP=f"/user.slice/app.slice/{scope}", **kw)


game = bc.parse_entry(game_entry(f"{LIB}/common/Civ V/Civ5XP"))
d = bc.decide(game, uid, {}, now=1.0, sys_fs=str(SYS))
request = bc.window_request(game, d.app) if d.app else {}
klopt(d.show and d.app.name == "Sid Meier's Civilization V" and request.get("uri") == "steam://rungameid/8930"
      and request.get("desktop", "").endswith("com.valvesoftware.Steam.desktop"),
      "a Steam game that crashes is named, not Steam; Reopen starts the game")
d = bc.decide(bc.parse_entry(game_entry(f"{LIB}/common/Unknown Game/bin/game")), uid, {}, now=1.0, sys_fs=str(SYS))
klopt(d.show and d.app.name == "Unknown Game" and not d.app.path and not d.app.uri,
      "without an appmanifest: the folder's name and no Reopen")
d = bc.decide(bc.parse_entry(game_entry(f"{LIB}/common/Civ V/CrashReporter")), uid, {}, now=1.0, sys_fs=str(SYS))
klopt(not d.show, "a game's own crash reporter that crashes says nothing")
klopt(bc.steam_game(bc.parse_entry(game_entry(f"{LIB}/common/Proton 9.0/files/bin/wine64"))) is None,
      "Steam's own tools are not games")

# ---------------------------------------------------------------------------------------- a graphics card reset
kate = bc.parse_entry(entry())                       # crashed at 1765000000
kate_app = bc.find_desktop("org.kde.kate")
stamp = TMP / "gpu-reset"


def reset_at(offset: float) -> dict:
    stamp.touch()
    os.utime(stamp, (kate.timestamp + offset, kate.timestamp + offset))
    return bc.window_request(kate, kate_app)


klopt("gpu_reset" not in bc.window_request(kate, kate_app), "no reset: the window says nothing about the graphics card")
klopt([bool(reset_at(o).get("gpu_reset")) for o in (0, -40, 10, -600, 300)] == [True, True, True, False, False],
      "a crash around a graphics card reset says so; one long before or after it does not")
klopt(reset_at(0).get("gpu_tuned") is False, "default graphics settings: not mentioned")
(TMP / "gpu").mkdir()
(TMP / "gpu" / "state.json").write_text(json.dumps({"cards": {"0c:00.0": {"zero_rpm": True}}}))
klopt(reset_at(0).get("gpu_tuned") is False, "a fan setting alone: not mentioned")
(TMP / "gpu" / "state.json").write_text(json.dumps({"cards": {"0c:00.0": {"voltage_offset": -100}}}))
gpu_request = reset_at(0)
klopt(gpu_request.get("gpu_tuned") is True, "custom voltage: the window names the custom settings")
stamp.unlink()
rule = (ROOT / "system_files/usr/lib/udev/rules.d/62-bugos-gpu-reset.rules").read_text()
klopt('SUBSYSTEM=="drm"' in rule and 'ENV{WEDGED}=="?*"' in rule and bc.GPU_RESET_STAMP in rule,
      "image: udev notes the time of a graphics card reset where the crash window looks for it")

# ---------------------------------------------------------------------------------------------------- the launcher
FAKE = TMP / "fake"
FAKE.mkdir()
WIN_LOG = TMP / "window.log"
KDE_LOG = TMP / "kde.log"
(FAKE / "window").write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" >> '{WIN_LOG}'\n")
(FAKE / "kde").write_text(f"""#!{sys.executable}
import os, socket, json
ok_pid = os.environ.get("LISTEN_PID") == str(os.getpid()) and os.environ.get("LISTEN_FDS") == "1"
s = socket.socket(fileno=3)
packets = []
while True:
    p = s.recv(1 << 20)
    if not p:
        break
    packets.append(p.decode("latin-1"))
open({str(KDE_LOG)!r}, "a").write(json.dumps({{"pid_ok": ok_pid, "type": s.type, "packets": packets}}) + "\\n")
""")
for f in FAKE.iterdir():
    f.chmod(0o755)


def launch(packets: list[bytes], extra_env: dict | None = None) -> tuple[int, str]:
    for f in (WIN_LOG, KDE_LOG):
        f.unlink(missing_ok=True)
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    for p in packets:
        ours.send(p)
    ours.shutdown(socket.SHUT_WR)
    env = dict(os.environ, BUGOS_CRASH_WINDOW=str(FAKE / "window"), BUGOS_KDE_CRASH_LAUNCHER=str(FAKE / "kde"))
    env.update(extra_env or {})
    fd = theirs.fileno()
    p = subprocess.run([sys.executable, str(LAUNCHER)], env=env, capture_output=True, text=True, timeout=60, check=False,
                       preexec_fn=lambda: os.dup2(fd, 3), close_fds=False)
    theirs.close()
    ours.close()
    time.sleep(0.3)   # the window is started in the background
    return p.returncode, p.stderr


(TMP / "bugos-crashes.json").unlink(missing_ok=True)
code, err = launch([entry(COREDUMP_CGROUP="")])
win = WIN_LOG.read_text() if WIN_LOG.exists() else ""
req = json.loads(win.splitlines()[1]) if win.count("\n") >= 2 else {}
klopt(code == 0 and win.startswith("--request") and req.get("name") == "Kate (tekst)" and req.get("signal") == "SIGSEGV"
      and req.get("desktop", "").endswith("org.kde.kate.desktop") and not KDE_LOG.exists() and "window" in err,
      f"launcher: a crash of Kate: our window with the name, signal and .desktop; KDE not ({code}, {err.strip()[-120:]})")
code, err = launch([entry(COREDUMP_CGROUP="")])
klopt(code == 0 and not WIN_LOG.exists() and not KDE_LOG.exists() and "within" in err,
      "launcher: Kate again right away: quiet, and no DrKonqi either")
packets = [b'{"COREDUMP_PID": "1", "trunc', b'ated"']
code, err = launch(packets)
k = json.loads(KDE_LOG.read_text()) if KDE_LOG.exists() else {}
klopt(not WIN_LOG.exists() and k.get("packets") == [p.decode() for p in packets] and k.get("pid_ok")
      and k.get("type") == socket.SOCK_SEQPACKET,
      f"launcher: unreadable: KDE's launcher gets the very same packets on a SEQPACKET fd 3 with LISTEN_PID ({k})")
(TMP / "bugos-crashes.json").unlink(missing_ok=True)
code, err = launch([entry(COREDUMP_CGROUP="")], {"BUGOS_CRASH": "kde"})
klopt(not WIN_LOG.exists() and KDE_LOG.exists(), "launcher: BUGOS_CRASH=kde: straight to KDE's DrKonqi")
code, err = launch([entry(COREDUMP_CGROUP="")], {"BUGOS_CRASH_WINDOW": str(TMP / "no-such-window")})
klopt(KDE_LOG.exists(), "launcher: our window does not start: KDE takes over")
code, err = launch([entry(COREDUMP_EXE="/usr/libexec/helper", COREDUMP_COMM="helper", COREDUMP_USER_UNIT="",
                          COREDUMP_CGROUP="")])
klopt(code == 0 and not WIN_LOG.exists() and not KDE_LOG.exists() and "not an app" in err,
      "launcher: a background helper: quiet (no window, no DrKonqi), one line in the log")

# ---------------------------------------------------------------------------------------------------- the window
import runpy  # noqa: E402

g = runpy.run_path(str(WINDOW), run_name="crash_test")
app = g["maak_app"]("bugos-app-stopped", "bugos-app-stopped", ["x"])
kate_desktop = str(DATA / "applications/org.kde.kate.desktop")
w = g["Stopped"]({"name": "Kate", "icon": "kate", "desktop": kate_desktop, "exe": "/usr/bin/kate",
                  "signal": "SIGSEGV", "pid": 4242, "time": time.time()})
w.show()
app.processEvents()
klopt(w.windowTitle() == "Kate is gestopt" and "Kate is gestopt" in w.title.text()
      and "opgeslagen" in w.text.text() and w.reopen_button.isVisible() and w.reopen_button.isDefault(),
      "window: 'Kate is gestopt', what that means, and Reopen as the main button")
klopt(not w.details.isVisible() and "/usr/bin/kate" in w.details.text() and "SIGSEGV" in w.details.text()
      and "geheugen" in w.details.text(), "window: details (program, signal in plain words) only after 'Meer weten'")
w.more.setChecked(True)
app.processEvents()
klopt(w.details.isVisible(), "window: 'Meer weten' shows the details")
started = []
g["subprocess"].Popen = lambda cmd, **kw: started.append(cmd)
w.reopen()
app.processEvents()
cmd = started[0] if started else []
klopt(cmd[-3:] == ["gio", "launch", kate_desktop] and not w.isVisible()
      and (cmd[:3] == ["systemd-run", "--user", "--scope"] or len(cmd) == 3),
      f"window: Reopen starts the app again (in its own scope, so it outlives the crash service) and closes ({cmd})")
klopt(g["reopen_command"](request)[-1] == "steam://rungameid/8930"
      and g["reopen_command"]({**request, "uri": "file:///etc/passwd"})[-1] == request["desktop"],
      "window: Reopen gives Steam the game to start, and nothing else that a request names")
unit = g["unit_name"]("bugos-fotos")
klopt(bc.desktop_id_from_unit(unit) == "bugos-fotos" and unit.endswith(".scope")
      and bc.desktop_id_from_unit(g["unit_name"]("we\u00efrd \u2603 app")) == "we\u00efrd \u2603 app",
      f"window: the scope name of a reopened app reads back as its desktop id ({unit})")
w3 = g["Stopped"]({**gpu_request, "desktop": kate_desktop})
started.clear()
w3.show()
app.processEvents()
klopt(all(x.height() >= x.heightForWidth(x.width()) for x in (w3.text, w3.gpu_note)),
      f"window after a graphics card reset: no line is cut off ({w3.text.height()}, {w3.gpu_note.height()})")
w3.gpu_button.click()
klopt("videokaart" in w3.text.text() and "eigen instellingen" in w3.gpu_note.text() and w3.isVisible()
      and w3.reopen_button.isDefault() and started[-1][-2:] == ["bugos-settings", "graphics-card"],
      "window after a graphics card reset: says so, names the custom settings and opens them")
w3.close()
w4 = g["Stopped"]({"name": "Kate", "desktop": kate_desktop, "gpu_reset": True})
klopt("videokaart" in w4.text.text() and w4.gpu_button is None and w.gpu_button is None and "videokaart" not in
      w.text.text(), "window: no button with default settings; an ordinary crash has neither")
w2 = g["Stopped"]({"name": "Ghost", "desktop": "/nope.desktop"})
klopt(w2.reopen_button.isHidden() and w2.close_button.isDefault(),
      "window: no .desktop file: no Reopen, Close is the default")
# B294: the keyboard, as in any question: Enter is the main button, but a button with the focus does its own thing.
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


def enter(desktop: str, focus: str = "", key=Qt.Key.Key_Return) -> tuple[str, bool, bool]:
    """What had the focus, whether the app was opened again, and whether the window is still there."""
    started.clear()
    window = g["Stopped"]({"name": "Kate", "desktop": desktop})
    window.show()
    window.activateWindow()
    QTest.qWaitForWindowActive(window, 3000)
    if focus:
        getattr(window, focus).setFocus()
    had = app.focusWidget()
    QTest.keyClick(had or window, key)
    app.processEvents()
    result = had.text() if had else "", bool(started), window.isVisible()
    window.close()
    return result


_keys = [enter(kate_desktop), enter(kate_desktop, "close_button"), enter(kate_desktop, "more"),
         enter(kate_desktop, "more", Qt.Key.Key_Space), enter(kate_desktop, key=Qt.Key.Key_Escape), enter("/nope.desktop")]
klopt(_keys == [("Opnieuw openen", True, False), ("Sluiten", False, False), ("Meer weten", True, False),
                ("Meer weten", False, True), ("Opnieuw openen", False, False), ("Sluiten", False, False)],
      f"B294: Enter reopens the app, or closes when that is all there is; on Close it closes; Esc closes ({_keys})")
klopt(g["read_request"](["--request", "{bad"]) is None and g["read_request"](["--preview"])["name"] == "Kate"
      and g["read_request"]([]) is None, "window: a bad request is refused; --preview works")

# ---------------------------------------------------------------------------------------------------- in the image
dropin = (ROOT / "system_files/usr/lib/systemd/user/drkonqi-coredump-launcher@.service.d/50-bugos.conf").read_text()
klopt("ExecStart=\nExecStart=/usr/libexec/bugos-crash-launcher" in dropin,
      "image: the drop-in swaps only the program behind DrKonqi's socket")
klopt(os.access(LAUNCHER, os.X_OK) and os.access(WINDOW, os.X_OK)
      and "NoDisplay=true" in (ROOT / "system_files/usr/share/applications/bugos-app-stopped.desktop").read_text(),
      "image: launcher and window are executable; the window is not in the start menu")
klopt("tools/test_crash.py" in (ROOT / ".github/workflows/build.yml").read_text(), "CI runs this test")

print(f"\n{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
