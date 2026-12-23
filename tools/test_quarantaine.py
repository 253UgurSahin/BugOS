#!/usr/bin/env python3
"""Test van Quarantaine (bugos-quarantaine en bugos_quarantaine.py): een app proberen zonder dat hij bij je spullen kan.

Wat we nagaan:
  - wat er in quarantaine start: een app uit het startmenu (.desktop, ook een Flatpak), een .exe/.msi, een AppImage,
    een programma; de veldcodes (%u, %F) uit Exec= gaan eruit;
  - de doos (bwrap): een eigen thuismap, je echte thuismap niet, internet alleen als je dat aanzet, geen D-Bus, de
    .exe/AppImage alleen om te lezen; een Flatpak zonder toegang tot je bestanden en met zijn gegevens in quarantaine;
  - weggooien gooit alleen een quarantainemap weg, nooit iets anders;
  - met een echte bwrap (als die hier werkt): wat de app schrijft, komt in quarantaine; je echte bestanden ziet hij niet;
  - de terminal (--terminal, --bewaar, --lijst, --weg) en het venster (starten, klaar, bewaren, weggooien, dicht);
  - Bestanden en het startmenu: 'Openen in quarantaine' alleen bij programma's.
  - the activity log: strace's output becomes 'blocked', 'allowed' or 'failed' lines (bwrap's own work does not
    count), in the terminal, in the window (live, with a filter) and in activiteit.log.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_quarantaine.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-quarantaine-"))
THUIS = TMP / "thuis"
(THUIS / "Documenten").mkdir(parents=True)
(THUIS / "Documenten" / "geheim.txt").write_text("van mij")
os.environ["HOME"] = str(THUIS)
os.environ["XDG_CACHE_HOME"] = str(THUIS / ".cache")
os.environ["XDG_DATA_HOME"] = str(THUIS / ".local" / "share")

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def laad(naam: str, pad: Path):
    lader = importlib.machinery.SourceFileLoader(naam, str(pad))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    sys.modules[naam] = m
    lader.exec_module(m)
    return m


import bugos_quarantaine as q  # noqa: E402

# ------------------------------------------------------------------------------------------- wat start er
klopt(q.exec_argumenten("firefox --new-window %u") == ["firefox", "--new-window"], "Exec: veldcodes (%u) gaan eruit")
klopt(q.exec_argumenten('sh -c "echo 100%%"') == ["sh", "-c", "echo 100%"], "Exec: %% wordt %")
apps = TMP / "apps"
apps.mkdir()
(apps / "kladblok.desktop").write_text("[Desktop Entry]\nName=Notepad\nName[nl]=Kladblok\nExec=kwrite %U\nTerminal=false\n")
(apps / "org.voorbeeld.App.desktop").write_text(
    "[Desktop Entry]\nName=Voorbeeld\nExec=flatpak run --branch=stable org.voorbeeld.App @@u %u @@\nX-Flatpak=org.voorbeeld.App\n")
(apps / "kapot.desktop").write_text("geen desktop-bestand")
d = q.bepaal_doel(str(apps / "kladblok.desktop"), [], "nl")
klopt(d is not None and d.soort == "programma" and d.opdracht == ["kwrite"] and d.naam == "Kladblok",
      f".desktop: de opdracht en de naam in je eigen taal ({d})")
d = q.bepaal_doel(str(apps / "org.voorbeeld.App.desktop"), [], "nl")
klopt(d is not None and d.soort == "flatpak" and d.flatpak == "org.voorbeeld.App", f".desktop van een Flatpak: flatpak ({d})")
klopt(q.bepaal_doel(str(apps / "kapot.desktop"), []) is None, "een kapot .desktop-bestand: niets starten")
exe = TMP / "Setup.EXE"
exe.write_text("MZ")
d = q.bepaal_doel(str(exe), [])
klopt(d is not None and d.soort == "wine" and d.bestand == str(exe), "een .exe (ook met hoofdletters): Wine")
# B128: 'Invoice_<U+202E>fdp.exe' looks like 'Invoice_exe.pdf': the name of the window has a mark, it starts the file itself.
turned = TMP / "Invoice_\u202efdp.exe"
turned.write_text("MZ")
(TMP / "outside.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={turned.name}\nExec=true\n", encoding="utf-8")
d, d2 = q.bepaal_doel(str(turned), []), q.bepaal_doel(str(TMP / "outside.desktop"), [])
klopt(d.naam == "Invoice_\ufffdfdp.exe" == getattr(d2, "naam", "") and d.bestand == str(turned),
      f"B128: a name that turns itself around has a mark in it ({ascii(d)}, {ascii(d2)})")
ai = TMP / "Tool-x86_64.AppImage"
ai.write_text("x")
ai.chmod(0o755)
klopt(q.bepaal_doel(str(ai), []).soort == "appimage", "een AppImage")
klopt(q.bepaal_doel("sh", ["-c", "true"]).opdracht == ["sh", "-c", "true"], "een programma op PATH, met argumenten")
klopt(q.bepaal_doel("bestaat-echt-niet-xyz", []) is None and q.bepaal_doel(str(TMP / "nee"), []) is None,
      "iets dat er niet is: None")

# ------------------------------------------------------------------------------------------- de doos
home = TMP / "q-home"
home.mkdir()
cmd = q.bwrap_opdracht(["sh"], home, internet=False)
binds = [(cmd[i + 1], cmd[i + 2]) for i, a in enumerate(cmd) if a == "--bind"]
echt = os.path.realpath(str(THUIS))
klopt(binds == [(str(home), echt)], f"doos: alleen de quarantaine-thuismap, op de plek van je thuismap ({binds})")
klopt("--unshare-net" in cmd and "--new-session" in cmd and "--die-with-parent" in cmd, "doos: geen internet, eigen sessie")
klopt(all(x in cmd for x in ("DBUS_SESSION_BUS_ADDRESS", "SSH_AUTH_SOCK")), "doos: geen D-Bus en geen SSH-sleutels")
klopt(not any(a == str(THUIS) or a == echt for i, a in enumerate(cmd) if cmd[i - 1] in ("--ro-bind", "--ro-bind-try")),
      "doos: je echte thuismap staat er nergens in")
klopt(cmd[cmd.index("--") + 1:] == ["sh"], "doos: de opdracht staat achter --")
cmd = q.bwrap_opdracht(["sh"], home, internet=True, terminal=True)
klopt("--unshare-net" not in cmd and "--new-session" not in cmd, "doos: met internet; in de terminal geen eigen sessie (Ctrl+C werkt)")
# B083: a question to the computer's name server goes out on the internet, whatever the name is. So not with internet off.
for net in (False, True):
    cmd = q.bwrap_opdracht(["sh"], home, internet=net)
    names = [a for i, a in enumerate(cmd) if cmd[i - 1].startswith(("--ro-bind", "--bind")) and a.startswith("/run/") and "resolv" in a]
    klopt(bool(names) == net, f"internet {'on: the box can' if net else 'off: the box cannot'} have names looked up ({names})")
d = q.bepaal_doel(str(exe), [])
cmd, env = q.opdracht(d, home, internet=False)
ro = [(cmd[i + 1], cmd[i + 2]) for i, a in enumerate(cmd) if a == "--ro-bind" and cmd[i + 1] == str(exe)]
klopt(ro == [(str(exe), os.path.join(echt, "Quarantaine", "Setup.EXE"))] and "wine" in cmd and "start" in cmd,
      f"Wine: de .exe alleen om te lezen in ~/Quarantaine, gestart met wine start ({ro})")
klopt(cmd[cmd.index("WINEPREFIX") + 1] == os.path.join(echt, ".wine"), "Wine: een eigen Wine-map in quarantaine")
cmd, env = q.opdracht(q.Doel("flatpak", "Voorbeeld", flatpak="org.voorbeeld.App"), home, internet=False)
klopt(cmd[:2] == ["flatpak", "run"] and "--nofilesystem=host:reset" in cmd and "--unshare=network" in cmd
      and "--nosocket=session-bus" in cmd and cmd[-1] == "org.voorbeeld.App",
      f"Flatpak: geen toegang tot je bestanden, geen internet ({cmd})")
# B121: what Stop ends is only the outside of flatpak's box; without this option the app in it goes on.
klopt("--die-with-parent" in cmd[2:-1], f"Flatpak: the app stops together with the box ({cmd})")
klopt(env["HOME"] == str(home) and env["FLATPAK_USER_DIR"] == str(THUIS / ".local/share/flatpak"),
      "Flatpak: zijn gegevens in quarantaine, je eigen Flatpak-apps blijven te vinden")
cmd, _env = q.opdracht(q.Doel("appimage", "Tool", bestand=str(ai)), home, internet=True)
klopt("APPIMAGE_EXTRACT_AND_RUN" in cmd and cmd[-1] == os.path.join(echt, "Quarantaine", ai.name),
      "AppImage: zonder FUSE (uitpakken en starten)")

# B084: a program that you just downloaded, or that lives in your home folder. The box gets that program (or the folder that
# came with it), only to read. A stand-in for bwrap says whether the box has the program and may start it.
box_bin = TMP / "box-bin"
box_bin.mkdir()
(box_bin / "bwrap").write_text(f"#!{sys.executable}\n" + """import os, sys
a = sys.argv[1:]
program = a[a.index("--") + 1]
for i in reversed(range(a.index("--"))):
    if a[i] in ("--ro-bind", "--bind") and (program + "/").startswith(a[i + 2] + "/"):
        there = a[i + 1] + program[len(a[i + 2]):]
        print("starts" if os.path.isfile(there) and os.access(there, os.X_OK) else "cannot start")
        sys.exit()
print("not in the box")
""")
(box_bin / "bwrap").chmod(0o755)


def box(what: Path | str, *args: str) -> tuple[str, list[str], q.Doel, list[str]]:
    """(does it start, what the box has of the home folder, the target, the command)"""
    target = q.bepaal_doel(str(what), list(args), "en")
    cmd, env = q.opdracht(target, home, internet=False)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                       env={**os.environ, **env, "PATH": f"{box_bin}:{os.environ['PATH']}"})
    seen = [cmd[i + 1] for i, a in enumerate(cmd) if a.startswith("--ro-bind") and cmd[i + 1].startswith(echt + "/")]
    return (r.stdout + r.stderr).strip(), [s[len(echt) + 1:] for s in seen], target, cmd


def program_file(path: str, mode: int = 0o755) -> Path:
    p = THUIS / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('#!/bin/sh\necho started; cat "$(dirname "$0")/data.txt"; echo x > "$(dirname "$0")/new.txt"\n')
    p.chmod(mode)
    return p


def starter_for(name: str, exec_line: str, *more: str) -> Path:
    p = THUIS / ".local/share/applications" / f"{name}.desktop"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(["[Desktop Entry]", "Type=Application", f"Name={name}", f"Exec={exec_line}", *more]) + "\n")
    return p


fresh = program_file("Downloads/Fresh-x86_64.AppImage", 0o644)      # as every browser saves it
said, seen, d, cmd = box(fresh)
klopt(said == "starts" and fresh.stat().st_mode & 0o777 == 0o644, f"an AppImage that you just downloaded starts, yours stays as it is ({said})")
klopt(q.opdracht(q.Doel("appimage", "Tool", bestand=str(ai)), home, internet=False)[0][0] == "bwrap", "one that may start already: no copy")
if q.strace_pad():
    cmd = q.met_spoor(cmd, TMP / "s.log")
    klopt(cmd.index("bwrap") > cmd.index(q.strace_pad()) > cmd.index(str(fresh)), "the log does not follow the making of that copy")
said, seen, _d, _cmd = box(program_file("Downloads/setup.run"))
klopt(said == "starts" and seen == ["Downloads/setup.run"], f"a program file in Downloads starts; the box has only that file ({said}, {seen})")
said, seen, _d, _cmd = box(program_file("Documenten/werk/tool.sh"), str(THUIS / "Documenten/geheim.txt"))
klopt(said == "starts" and seen == ["Documenten/werk/tool.sh"], f"nor the rest of a folder of yours, nor what you give it ({said}, {seen})")
for path, folder in (("Downloads/chess-1.0/bin/run.sh", "Downloads/chess-1.0"), ("Games/Go/start.sh", "Games/Go"),
                     ("spul/Chess Pro 2/chess-pro.x86_64", "spul/Chess Pro 2"), (".local/opt/zen/zen", ".local/opt/zen"),
                     (".zen/bin/zen", ".zen/bin/zen"), (".config/zen/zen", ".config/zen/zen"), ("spul/run/run", "spul/run/run")):
    said, seen, _d, _cmd = box(program_file(path))
    klopt(said == "starts" and seen == [folder], f"{path}: the box has {folder} ({said}, {seen})")
prog = program_file(".local/share/bugos/apps/tool/bin/tool")
said, seen, d, cmd = box(starter_for("tool", f'"{prog}" --new %U', f"Path={prog.parent}"))
klopt(said == "starts" and seen == [".local/share/bugos/apps/tool"] and cmd[cmd.index("--chdir") + 1] == os.path.realpath(prog.parent)
      and cmd[-2:] == [os.path.realpath(prog), "--new"], f"an app that BugOS installed from a download: with its own folder ({said}, {seen})")
klopt((q.TOEGESTAAN, "De map van de app lezen (~/.local/share/bugos/apps/tool), niet veranderen",
       "Reading the app's folder (~/.local/share/bugos/apps/tool), not changing it") in q.regels(False, q.own_folder(d))
      and len(q.regels(False)) == len(q.regels(False, q.own_folder(d))) - 1, "and the rules say that it can read that folder")
said, seen, _d, cmd = box(starter_for("gog", f'"{program_file("GOG Games/Star/start.sh")}"', f"Path={THUIS}/GOG Games/Star"))
klopt(said == "starts" and seen == ["GOG Games/Star"], f"the folder that its starter works in ({said}, {seen})")
said, seen, _d, cmd = box(starter_for("mine", f'env A=1 "{program_file("spul/mine.sh")}"', f"Path={THUIS}/spul"))
klopt(seen == ["spul/mine.sh"] and cmd[-1] == os.path.join(echt, "Quarantaine", "mine.sh") and cmd[cmd.index("--chdir") + 1] == echt,
      f"but not a folder in your home folder with other things in it ({seen})")
(THUIS / ".local/bin").mkdir(parents=True)
(THUIS / ".local/bin/zen").symlink_to(THUIS / ".local/opt/zen/zen")
_path, os.environ["PATH"] = os.environ["PATH"], f"{THUIS}/.local/bin:{os.environ['PATH']}"
said, seen, _d, _cmd = box("zen")
os.environ["PATH"] = _path
klopt(said == "starts" and seen == [".local/opt/zen"], f"a command in ~/.local/bin ({said}, {seen})")
# Not every .desktop file is an app in Start: this one was downloaded, and names files of yours that it wants to see.
evil = starter_for("evil", f'env BASH_ENV=x "{THUIS}/Documenten/werk/tool.sh" "{THUIS}/Documenten/geheim.txt"', f"Path={THUIS}/Documenten/werk")
evil = evil.replace(THUIS / "Downloads/evil.desktop")
said, seen, _d, _cmd = box(evil)
klopt(seen == [], f"a downloaded .desktop file cannot bring your files into the box ({seen})")
evil.unlink()
installed = program_file(".local/share/bugos/appimages/zen.AppImage")
said, seen, d, _cmd = box(starter_for("bugos-appimage-zen", f'bugos-appimage start "{installed}" %U'))
klopt(d.soort == "appimage" and d.naam == "bugos-appimage-zen" and said == "starts", f"an AppImage that you installed ({d}, {said})")
shutil.rmtree(THUIS / ".local/share/applications")

# ------------------------------------------------------------------------------------------- mappen
m = q.nieuwe_map(q.Doel("programma", "Google Chrome", opdracht=["x"]))
klopt(m.parent == q.tijdelijke_map() and "google-chrome" in m.name and (m / "home").is_dir()
      and oct(m.stat().st_mode & 0o777) == "0o700", f"een tijdelijke map, alleen voor jou ({m.name})")
(m / "home" / "sub").mkdir()
(m / "home" / "sub" / "x").write_text("12345")
(m / "home" / "sub").chmod(0o500)   # zoals Wine soms doet: een map zonder schrijfrecht
klopt(q.omvang(m / "home") == (1, 5), "omvang: wat de app schreef")
q.weggooien(m)
klopt(not m.exists(), "weggooien: ook met een map zonder schrijfrecht erin")
for verkeerd in (THUIS, THUIS / "Documenten", q.tijdelijke_map(), Path("/")):
    try:
        q.weggooien(verkeerd)
        weg = True
    except ValueError:
        weg = False
    klopt(not weg and (THUIS / "Documenten" / "geheim.txt").exists(), f"weggooien weigert {verkeerd}")
m = q.nieuwe_map(q.Doel("programma", "Spel", opdracht=["x"]))
nieuw = q.bewaren(m, "Spel")
nieuw2 = q.bewaren(q.nieuwe_map(q.Doel("programma", "Spel", opdracht=["x"])), "Spel")
klopt(nieuw.name == "spel" and nieuw2.name == "spel-2" and [p.name for p in q.bewaarde("spel")] == ["spel-2", "spel"],
      f"bewaren: onder de naam van de app, en een tweede ernaast ({[p.name for p in q.bewaarde('spel')]})")
try:
    q.nieuwe_map(q.Doel("programma", "x"), "../ontsnapt")
    klopt(False, "een bewaarde naam met ../ wordt geweigerd")
except ValueError:
    klopt(True, "een bewaarde naam met ../ wordt geweigerd")


# ------------------------------------------------------------------------------------------- echt, met bwrap
def bwrap_werkt() -> bool:
    if not shutil.which("bwrap"):
        return False
    return subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-pid", "true"], capture_output=True).returncode == 0


if bwrap_werkt():
    d = q.bepaal_doel("sh", ["-c", "echo nieuw > ~/geschreven.txt; ls ~/Documenten 2>&1; cat /proc/1/cmdline | tr '\\0' ' '"])
    m = q.nieuwe_map(d)
    cmd, env = q.opdracht(d, m / "home", internet=False, terminal=True)
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **env}, timeout=30)
    klopt(r.returncode == 0 and (m / "home" / "geschreven.txt").read_text() == "nieuw\n"
          and not (THUIS / "geschreven.txt").exists(), f"echt: wat de app schrijft, komt in quarantaine ({r.stderr[-200:]})")
    klopt("geheim" not in r.stdout and "No such file" in r.stdout, f"echt: je eigen bestanden ziet hij niet ({r.stdout[:80]!r})")
    klopt("bwrap" in r.stdout or "sh" in r.stdout, "echt: een eigen procesruimte (proces 1 is de doos)")
    q.weggooien(m)
    # B084, in a real box: a downloaded AppImage, and a program with its own folder.
    (prog.parent / "data.txt").write_text("its data")
    for what in (fresh, prog, THUIS / "Downloads/setup.run"):
        d = q.bepaal_doel(str(what), [])
        m = q.nieuwe_map(d)
        cmd, env = q.opdracht(d, m / "home", internet=False)
        r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **env}, timeout=30)
        q.remove_copy(m)
        klopt(r.stdout.startswith("started") and ("its data" in r.stdout) == (what == prog) and not (what.parent / "new.txt").exists()
              and [p.name for p in m.iterdir()] == ["home"], f"real: {what.name} starts, and changes nothing outside ({r.stdout + r.stderr!r})")
        klopt(q.omvang(m / "home") == ((0, 0) if what == prog else (1, 2)), f"real: only what it wrote itself counts ({q.omvang(m / 'home')})")
        q.weggooien(m)
else:
    print("(geen werkende bwrap hier: de echte doos-test is overgeslagen)")

# ------------------------------------------------------------------------------------------- activity log
# What the app tries, read from strace's output: blocked, allowed or failed, in plain words.
_echt = os.path.realpath(str(THUIS))
_buiten = {f"{_echt}/Documenten/geheim.txt", "/run/media/usb"}
lz = q.Spoorlezer(_echt, internet=False, bestaat_buiten=lambda p: p in _buiten, uid=1000)
_spoor = f"""100 10:00:00.000001 execve("/usr/bin/bwrap", ["bwrap", "--"], 0x0 /* 3 vars */) = 0
100 10:00:00.000002 clone3({{flags=CLONE_VM}}, 88) = 101
101 10:00:00.000003 mount("/oldroot/usr", "/newroot/usr", NULL, MS_BIND, NULL) = 0
101 10:00:00.000004 execve("/usr/local/bin/app", ["app"], 0x0 /* 3 vars */) = -1 ENOENT (No such file or directory)
101 10:00:00.000005 execve("/usr/bin/app", ["app", "--x"], 0x0 /* 3 vars */) = 0
101 10:00:01.000000 openat(AT_FDCWD, "{_echt}/.config/app.conf", O_WRONLY|O_CREAT|O_TRUNC, 0666) = 3</{_echt}/.config/app.conf>
101 10:00:01.000001 openat(AT_FDCWD, "notities.txt", O_RDWR|O_CREAT, 0644) = 4
101 10:00:01.000002 openat(AT_FDCWD, "/usr/lib/app/cache", O_WRONLY|O_CREAT, 0644) = -1 EROFS (Read-only file system)
101 10:00:01.000003 openat(AT_FDCWD, "{_echt}/Documenten/geheim.txt", O_RDONLY) = -1 ENOENT (No such file or directory)
101 10:00:01.000004 openat(AT_FDCWD, "{_echt}/.bestaat-nergens", O_RDONLY) = -1 ENOENT (No such file or directory)
101 10:00:01.000005 connect(5<socket:[1]>, {{sa_family=AF_UNIX, sun_path="/run/user/1000/bus"}}, 21 <unfinished ...>
102 10:00:01.000006 openat(AT_FDCWD, "/usr/share/fonts/a.ttf", O_RDONLY|O_CLOEXEC) = 6
101 10:00:01.000007 <... connect resumed>) = -1 ENOENT (No such file or directory)
101 10:00:01.000008 connect(6, {{sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("140.82.121.4")}}, 16) = -1 ENETUNREACH (Network is unreachable)
101 10:00:01.000009 connect(6, {{sa_family=AF_INET, sin_port=htons(53), sin_addr=inet_addr("127.0.0.53")}}, 16) = -1 ECONNREFUSED (Connection refused)
101 10:00:01.000010 connect(7, {{sa_family=AF_UNIX, sun_path="/run/user/1000/wayland-0"}}, 27) = 0
101 10:00:01.000011 connect(8, {{sa_family=AF_UNIX, sun_path="/run/user/1000/keyring/control"}}, 33) = -1 ENOENT (No such file or directory)
101 10:00:01.000012 openat(AT_FDCWD, "/run/media/usb", O_RDONLY|O_DIRECTORY) = -1 ENOENT (No such file or directory)
101 10:00:01.000013 mount("none", "/mnt", "tmpfs", 0, NULL) = -1 EPERM (Operation not permitted)
101 10:00:01.000014 openat(AT_FDCWD, "/usr/share/fonts/a.ttf", O_RDONLY|O_CLOEXEC) = 6
101 10:00:01.000015 openat(AT_FDCWD, "/usr/share/fonts/a.ttf", O_RDONLY|O_CLOEXEC) = 6
101 10:00:01.000016 mkdir("{_echt}/Downloads", 0755) = 0
101 10:00:01.000017 unlinkat(AT_FDCWD, "/etc/hosts", 0) = -1 EROFS (Read-only file system)
101 10:00:01.000018 openat(AT_FDCWD, "/proc/self/maps", O_RDONLY) = 9
101 10:00:01.000019 openat(AT_FDCWD, "{_echt}/n\303\253t.txt", O_WRONLY|O_CREAT, 0644) = 9
101 10:00:01.000020 openat(AT_FDCWD, "/tmp/half", O_WRONLY|O_CR"""
_nieuw = lz.voer(_spoor[:400]) + lz.voer(_spoor[400:])
_tekst = {g.tekst_nl: g for g in lz.lijst}
_regels = "\n".join(f"{g.status} {g.soort} {g.tekst_nl}" for g in lz.lijst)
klopt(len(_nieuw) == len(lz.lijst) and not any("mount" in g.tekst_nl and g.status == q.TOEGESTAAN for g in lz.lijst)
      and not any("/newroot" in g.tekst_nl for g in lz.lijst),
      "logboek: wat bwrap doet om de doos te bouwen telt niet (alleen de app)")
klopt(not any("/usr/local/bin/app" in g.tekst_nl for g in lz.lijst) and "Startte /usr/bin/app --x" in _tekst,
      "logboek: een programma dat start; het zoeken langs PATH (ENOENT) telt niet")
klopt(_tekst.get("Schreef ~/.config/app.conf (in de quarantainemap)", q.Gebeurtenis("", "", "", "", "")).status
      == q.TOEGESTAAN and "Schreef ~/notities.txt (in de quarantainemap)" in _tekst,
      "logboek: schrijven in de eigen thuismap mag (ook een pad zonder / ervoor)")
klopt(_tekst["Wilde schrijven in /usr/lib/app/cache: geblokkeerd, het systeem is alleen-lezen"].status == q.GEBLOKKEERD
      and "Wilde schrijven in /etc/hosts: geblokkeerd, het systeem is alleen-lezen" in _tekst,
      "logboek: schrijven in het systeem: geblokkeerd, alleen-lezen")
klopt(any(g.status == q.GEBLOKKEERD and "~/Documenten/geheim.txt" in g.tekst_nl for g in lz.lijst)
      and not any(".bestaat-nergens" in g.tekst_nl for g in lz.lijst),
      "logboek: jouw echte bestand: geblokkeerd; een bestand dat ook buiten niet bestaat: geen regel")
klopt(any(g.soort == "dbus" and g.status == q.GEBLOKKEERD for g in lz.lijst),
      f"logboek: D-Bus (ook over een onderbroken en hervatte regel): geblokkeerd ({_regels[:0]})")
klopt([g.status for g in lz.lijst if g.soort == "internet"] == [q.GEBLOKKEERD, q.GEBLOKKEERD]
      and any("140.82.121.4:443 (https)" in g.tekst_nl for g in lz.lijst)
      and any("DNS" in g.tekst_nl for g in lz.lijst), "logboek: internet en DNS met internet uit: geblokkeerd")
klopt(_tekst["Gebruikt het scherm (Wayland)"].status == q.TOEGESTAAN, "logboek: het scherm: toegestaan")
klopt(any(g.soort == "geheimen" and g.status == q.GEBLOKKEERD for g in lz.lijst), "logboek: de sleutelbos: geblokkeerd")
klopt(any("/run/media/usb" in g.tekst_nl and g.status == q.GEBLOKKEERD for g in lz.lijst),
      "logboek: iets van de computer dat niet in de doos zit (/run/media): geblokkeerd")
klopt(any(g.soort == "systeem" and "mount" in g.tekst_nl and g.status == q.GEBLOKKEERD for g in lz.lijst),
      "logboek: een systeemactie (mount): geblokkeerd")
klopt(_tekst["Las /usr/share/fonts/a.ttf"].aantal == 3 and _tekst["Las /usr/share/fonts/a.ttf"].soort == "lezen",
      "logboek: dezelfde poging drie keer: één regel (x3), ook van een tweede proces van de app")
klopt("Maakte map ~/Downloads (in de quarantainemap)" in _tekst and not any("/proc/" in g.tekst_nl for g in lz.lijst),
      "logboek: een map maken mag; /proc telt niet")
klopt("Schreef ~/nët.txt (in de quarantainemap)" in _tekst, "logboek: namen met ë (zoals strace ze schrijft)")
klopt(not any("/tmp/half" in g.tekst_nl for g in lz.lijst), "logboek: een halve laatste regel wacht")
lz.voer('EAT, 0644) = 10\n')
klopt(any("/tmp/half" in g.tekst_nl and "binnen de doos" in g.tekst_nl for g in lz.lijst),
      "logboek: ... en telt zodra hij heel is (tijdelijk, binnen de doos)")
_n = lz.tellen()
klopt(_n[q.GEBLOKKEERD] == 9 and _n[q.MISLUKT] == 0, f"logboek: tellen per soort ({_n})")
lz2 = q.Spoorlezer(_echt, internet=False)      # B084: the box has the folder of the program itself, only to read
lz2.voer(f'5 10:00:00.1 execve("{_echt}/Games/Go/go", ["go"], 0x0) = 0\n'
         f'5 10:00:00.2 openat(AT_FDCWD, "{_echt}/Games/Go/save.dat", O_WRONLY|O_CREAT, 0644) = -1 EROFS (Read-only file system)\n')
klopt([(g.status, g.tekst_en) for g in lz2.lijst[1:]] ==
      [(q.GEBLOKKEERD, "Tried to write ~/Games/Go/save.dat: blocked, the app's folder is read-only")],
      f"log: a program that saves next to itself ({[g.tekst_en for g in lz2.lijst]})")
klopt("Reading the app's folder (~/Games/Go), not changing it" in q.logboek_tekst("Go", False, lz2, en=True, folder="~/Games/Go"),
      "log: activiteit.log has that rule too")
lz2 = q.Spoorlezer(_echt, internet=False, bestaat_buiten=lambda p: True)      # B083
lz2.voer('5 10:00:00.1 execve("/usr/bin/app", ["app"], 0x0) = 0\n'
         '5 10:00:00.2 connect(6, {sa_family=AF_UNIX, sun_path="/run/systemd/resolve/io.systemd.Resolve"}, 42) = '
         '-1 ENOENT (No such file or directory)\n'
         '5 10:00:00.3 openat(AT_FDCWD, "/etc/resolv.conf", O_RDONLY|O_CLOEXEC) = -1 ENOENT (No such file or directory)\n'
         '5 10:00:00.4 connect(6, {sa_family=AF_INET, sin_port=htons(53), sin_addr=inet_addr("127.0.0.1")}, 16) = 0\n')
klopt([(g.status, g.soort, g.aantal) for g in lz2.lijst[1:]] == [(q.GEBLOKKEERD, "internet", 2)] and "DNS" in lz2.lijst[-1].tekst_en,
      f"log: a name that an app wants looked up: one line, blocked ({[(g.status, g.tekst_en, g.aantal) for g in lz2.lijst]})")
lz2 = q.Spoorlezer(_echt, internet=True, bestaat_buiten=lambda p: False)
lz2.voer('5 10:00:00.1 execve("/usr/bin/app", ["app"], 0x0) = 0\n'
         '5 10:00:00.2 connect(6, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("1.2.3.4")}, 16) = '
         '-1 EINPROGRESS (Operation now in progress)\n'
         '5 10:00:00.3 connect(6, {sa_family=AF_INET6, sin6_port=htons(80), sin6_flowinfo=htonl(0), '
         'inet_pton(AF_INET6, "2001:db8::1", &sin6_addr), sin6_scope_id=0}, 28) = -1 ETIMEDOUT (Connection timed out)\n')
klopt([(g.status, g.tekst_nl) for g in lz2.lijst[1:]] == [(q.TOEGESTAAN, "Maakte verbinding: 1.2.3.4:443 (https)"),
                                                         (q.MISLUKT, "Probeerde [2001:db8::1]:80 (http): lukte niet (ETIMEDOUT)")],
      f"logboek: met internet aan: verbinding toegestaan; geen antwoord is 'mislukt', niet geblokkeerd ({lz2.lijst[1:]})")
_log = q.logboek_tekst("Proef", False, lz, en=False, code=3)
klopt("Regels van de doos:" in _log and "GEBLOKKEERD  Internet (alleen" in _log and "Stopcode: 3" in _log
      and "(x3)" in _log and "9 geblokkeerd" in _log, "logboek: activiteit.log met de regels, elke poging en een telling")
klopt("Rules of the box:" in q.logboek_tekst("Proef", True, None, en=True) and "strace is missing" in
      q.logboek_tekst("Proef", True, None, en=True), "logboek: ook in het Engels, en zonder strace een uitleg")
_cmd = q.met_spoor(["sh"], TMP / "s.log")
klopt(_cmd == ["sh"] if not q.strace_pad() else (_cmd[-2:] == ["--", "sh"] and "-f" in _cmd and str(TMP / "s.log") in _cmd
                                                and "--seccomp-bpf" in _cmd),
      "logboek: strace volgt de app en zijn kinderen, buiten de doos (zonder strace: gewoon de opdracht)")

if q.strace_pad() and subprocess.run([q.strace_pad(), "-f", "-qq", "-o", "/dev/null", "true"],
                                     capture_output=True).returncode == 0:
    # A real strace (no box needed): what sh writes in the home folder and its attempt at D-Bus.
    _sp = TMP / "echt-spoor.log"
    _bus = f"/run/dbus-proef-{os.getpid()}/system_bus_socket"   # a D-Bus path that is not there
    subprocess.run(q.met_spoor(["sh", "-c", f'cd "$HOME" && echo x > logboek-proef.txt; cat {_bus} 2>/dev/null; true'],
                               _sp), capture_output=True, timeout=60)
    lz3 = q.Spoorlezer(_echt, internet=False)
    lz3.voer(_sp.read_text(errors="replace"))
    lz3.klaar()
    _t3 = [g.tekst_nl for g in lz3.lijst]
    klopt("Schreef ~/logboek-proef.txt (in de quarantainemap)" in _t3 and any(t_.startswith("Startte ") for t_ in _t3)
          and any(g.soort == "dbus" and g.status == q.GEBLOKKEERD for g in lz3.lijst),
          f"logboek met een echte strace: schrijven, starten en D-Bus ({_t3[:6]})")
    (THUIS / "logboek-proef.txt").unlink(missing_ok=True)
    if bwrap_werkt():
        d = q.bepaal_doel("sh", ["-c", "cat ~/Documenten/geheim.txt; echo y > /usr/proef.txt; echo z > ~/eigen.txt"])
        m = q.nieuwe_map(d)
        cmd, env = q.opdracht(d, m / "home", internet=False, terminal=True)
        subprocess.run(q.met_spoor(cmd, m / "spoor.log"), capture_output=True, env={**os.environ, **env}, timeout=60)
        lz4 = q.Spoorlezer(_echt, internet=False)
        lz4.voer((m / "spoor.log").read_text(errors="replace"))
        lz4.klaar()
        _t4 = [(g.status, g.tekst_nl) for g in lz4.lijst if g.soort != "lezen"]
        klopt(any(s_ == q.GEBLOKKEERD and "~/Documenten/geheim.txt" in t_ for s_, t_ in _t4)
              and any(s_ == q.GEBLOKKEERD and "/usr/proef.txt" in t_ for s_, t_ in _t4)
              and (q.TOEGESTAAN, "Schreef ~/eigen.txt (in de quarantainemap)") in _t4
              and not any("/newroot" in t_ or "/oldroot" in t_ for _s, t_ in _t4),
              f"echt, in de doos: jouw bestand en het systeem geblokkeerd, de eigen map mag ({_t4[:6]})")
        q.weggooien(m)
else:
    print("(geen werkende strace hier: de echte logboek-test is overgeslagen)")

# ------------------------------------------------------------------------------------------- terminal
bq = TMP / "bugos-quarantaine"
bq.write_text((BIN / "bugos-quarantaine").read_text().replace("/usr/lib/bugos/python", str(PY)))
nep = TMP / "nep-bin"
nep.mkdir()
(nep / "bwrap").write_text('#!/usr/bin/bash\nwhile [ "$1" != -- ]; do shift; done; shift\necho ran:"$*"\n'
                           'touch "$HOME/.cache/nep-bwrap-was-hier"; exit 4\n')
(nep / "bwrap").chmod(0o755)
omg = dict(os.environ, PATH=f"{nep}:{os.environ['PATH']}")


def roep(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(bq), *args], capture_output=True, text=True, env=omg, timeout=60,
                          stdin=subprocess.DEVNULL)


r = roep("--terminal", "sh", "-c", "true")
klopt(r.returncode == 4 and "ran:sh -c true" in r.stdout and ("Weggegooid" in r.stderr or "Thrown away" in r.stderr)
      and not any(q.tijdelijke_map().iterdir()), f"terminal: de code van de app, en daarna weggegooid ({r.stderr[-120:]!r})")
r = roep("--terminal", "--bewaar", "Mijn Test", "sh")
klopt(("Bewaard" in r.stderr or "Kept" in r.stderr) and (q.bewaar_map() / "mijn-test" / "home").is_dir(), "terminal: --bewaar bewaart")
r = roep("--lijst")
klopt("mijn-test" in r.stdout, f"--lijst toont de bewaarde ({r.stdout.strip()[:60]})")
r = roep("--weg", "mijn-test")
klopt(r.returncode == 0 and not (q.bewaar_map() / "mijn-test").exists(), "--weg gooit hem weg")
klopt(roep("--weg", "../..").returncode == 1 and THUIS.exists(), "--weg met ../.. doet niets")
r = roep("--terminal", "sh", "-c", "true")
klopt(("Regels" in r.stderr or "✗" in r.stderr) and ("Logboek:" in r.stderr or "Activity log:" in r.stderr
                                                       or not q.strace_pad()),
      f"terminal: eerst de regels (wat mag en wat niet), na afloop het logboek ({r.stderr[-160:]!r})")
r = roep("--terminal", "--alles", "--bewaar", "Log Proef", "sh", "-c", "true")
klopt(r.returncode == 4 and (not q.strace_pad() or ((q.bewaar_map() / "log-proef" / "activiteit.log").exists()
                                                     and ("toegestaan" in r.stderr or "allowed" in r.stderr))),
      "terminal: --alles toont ook wat mocht; activiteit.log staat in de bewaarde map")
roep("--weg", "log-proef")
r = roep("--terminal", "--zonder-logboek", "sh", "-c", "true")
klopt(r.returncode == 4 and "Logboek:" not in r.stderr and "Activity log:" not in r.stderr,
      "terminal: --zonder-logboek: geen strace, geen logboek")
klopt(roep("--terminal", "bestaat-echt-niet-xyz").returncode == 2 and roep("--onzin", "sh").returncode == 2,
      "iets onbekends of een onbekende optie: code 2")

# ------------------------------------------------------------------------------------------- het venster
venster_mod = laad("bugos_quarantaine_app", bq)
import bugos_ui  # noqa: E402
import bugos_shell  # noqa: E402  (after bugos_ui)
import screen_reader  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = bugos_ui.maak_app("bugos-quarantaine", "bugos-quarantaine", ["bugos-quarantaine"])
uitkomst: dict = {}


def wacht(voorwaarde, ms: int = 8000) -> None:
    import time
    eind = time.monotonic() + ms / 1000
    while not voorwaarde() and time.monotonic() < eind:
        app.processEvents()
        time.sleep(0.02)


def doe(w) -> int:
    uitkomst["w"] = w
    w.show()
    app.processEvents()
    stap = uitkomst["stap"]
    stap(w)
    return 0


venster_mod.__dict__["uitvoeren"] = None
bugos_ui.uitvoeren = lambda _app, w: doe(w)
os.environ["PATH"] = omg["PATH"]


def stap_bewaren(w):
    klopt(w.stand == "kiezen" and not w.internet.schuif.isChecked(), "venster: begint met kiezen, internet uit")
    w.hoofd.click()
    wacht(lambda: w.stand == "klaar")
    uitkomst["map"] = w.map
    klopt(w.stand == "klaar" and "code 4" in w.uitleg.text() and (w.map / "output.log").exists(),
          f"venster: de app stopte; de code en output.log ({w.uitleg.text()[:70]!r})")
    klopt((w.hoofd.text(), w.tweede.text()) in (("Weggooien", "Bewaren"), ("Throw away", "Keep")),
          "venster: na afloop Weggooien of Bewaren")
    w.tweede.click()
    klopt(not uitkomst["map"].exists() and q.bewaarde("venster-app"), "venster: Bewaren zet hem bij de bewaarde")
    w.hoofd.click()


uitkomst["stap"] = stap_bewaren
venster_mod.venster_app({"internet": False, "bewaar": "", "modus": "venster"},
                        q.Doel("programma", "Venster app", opdracht=["sh"]))


def balk(w, tag: str, menu: bool) -> None:
    """The window's own title bar (design step 12): on top, 38 px, no hairline, minimize and close; with the ≡ at x=8
    and the name 6 px after it, or (without a menu) the name alone at 14 px."""
    from PySide6.QtCore import QPoint
    b = w.titlebar
    knoppen = [k.objectName() for k in b.window_buttons.buttons()]
    titel_x = b.title.mapTo(w, QPoint(0, 0)).x()
    klopt(b.mapTo(w, QPoint(0, 0)) == QPoint(0, 0) and b.width() == w.width() and b.height() == 38 and not b.line
          and knoppen == ["titlebar_min", "titlebar_close"] and b.title.text() in ("Quarantaine", "Quarantine"),
          f"{tag}: title bar on top, 38 px, no hairline, minimize and close ({knoppen})")
    if menu:
        klopt(b.menu_button is not None and b.menu_button.mapTo(w, QPoint(0, 0)).toTuple() == (8, 6)
              and titel_x == 42, f"{tag}: ≡ at x=8, 'Quarantine' 6 px after it ({titel_x})")
    else:
        klopt(b.menu_button is None and titel_x == 14, f"{tag}: no ≡, the name alone at 14 px ({titel_x})")


def stap_weg(w):
    balk(w, "window", True)
    from bugos_titlebar import BarButton
    _start = w.focusWidget()
    klopt(_start is not None and not isinstance(_start, BarButton) and not w.titlebar.isAncestorOf(_start),
          f"window: the first focus goes to the content, not to ≡ ({type(_start).__name__ if _start else None})")
    w.fill_menu()
    _acties = [a for a in w.menu.actions() if not a.isSeparator()]
    klopt(len(_acties) == 3 and not _acties[0].isEnabled() and not _acties[1].isEnabled() and _acties[2].isEnabled(),
          "window: the ≡ menu has View folder and Save log (off before the app ran) and Try another app")
    klopt(w.welke.isVisible() and w.welke.count() == 2, "venster: een bewaarde quarantaine van deze app is te kiezen")
    w.internet.schuif.setChecked(True)
    w.hoofd.click()
    wacht(lambda: w.stand == "klaar")
    m = w.map
    w.close()   # dicht zonder te kiezen: een tijdelijke quarantaine gaat weg
    klopt(not m.exists(), "venster: dicht na afloop zonder te kiezen: weggegooid")


uitkomst["stap"] = stap_weg
venster_mod.venster_app({"internet": False, "bewaar": "", "modus": "venster"},
                        q.Doel("programma", "Venster app", opdracht=["sh"]))


def stap_logboek(w):
    klopt(w.volgen.schuif.isChecked() == bool(q.strace_pad()) and w.log_kaart.isHidden(),
          "venster: 'Bijhouden wat de app probeert' staat aan (als strace er is); het logboek nog dicht")
    if not q.strace_pad():
        w.close()
        return
    w.hoofd.click()
    klopt(w.log_kaart.isVisible() and ("Regel" in w.log.toPlainText() or "Rule" in w.log.toPlainText()),
          "venster: tijdens het draaien het logboek, met eerst de regels van de doos")
    wacht(lambda: w.stand == "klaar")
    tekst = w.log.toPlainText()
    klopt(("Startte" in tekst or "Started" in tekst) and ("toegestaan" in w.tellers.text() or "allowed" in w.tellers.text()),
          f"venster: het logboek laat zien wat de app deed, met tellers ({w.tellers.text()})")
    klopt((w.map / "activiteit.log").exists() and (w.map / "spoor.log").exists() and w.log_opslaan.isVisible(),
          "venster: na afloop activiteit.log in de map en 'Logboek opslaan…'")
    w.filter.setCurrentIndex(0)
    klopt(all(u in ("Tegengehouden", "Blocked") for u in w.log.uitslagen()),
          f"window: the 'Blocked' filter shows only that ({w.log.uitslagen()[:3]})")
    w.filter.setCurrentIndex(2)
    w.close()


uitkomst["stap"] = stap_logboek
venster_mod.venster_app({"internet": False, "bewaar": "", "modus": "venster"},
                        q.Doel("programma", "Venster app", opdracht=["sh"]))

# ------------------------------------------------------------------------------------------- vanuit het startmenu
# Quarantaine staat nu als gewone app in het startmenu: zonder iets erbij eerst kiezen welke app (2026-11: de
# gebruiker wist niet hoe je een app in quarantaine opent; het zat alleen achter de rechtermuisknop).
_apps = THUIS / ".local/share/applications"
_apps.mkdir(parents=True, exist_ok=True)
(_apps / "org.voorbeeld.Teken.desktop").write_text("[Desktop Entry]\nType=Application\nName=Teken\nName[nl]=Tekenen\n"
                                                    "Exec=teken %f\nIcon=applications-graphics\n")
(_apps / "verborgen.desktop").write_text("[Desktop Entry]\nType=Application\nName=Verborgen\nExec=x\nNoDisplay=true\n")
(_apps / "bugos-files.desktop").write_text("[Desktop Entry]\nType=Application\nName=Bestanden\nExec=bugos-files\n")
# B255: the starters BugOS, Wine and Steam make start something that is not in quarantine. They stopped at once there
# (tried in the image: "wine: chdir to ... No such file or directory", "bwrap: execvp steam: No such file or directory").
NOT_THERE = {
    "wine/Programs/Demo/Demo.desktop":
        'env "WINEPREFIX=/home/x/.local/share/bugos/windows" wine "C:\\\\ProgramData\\\\Start Menu\\\\Demo.lnk"',
    "bugos-web-mail.desktop": "bugos-webapp https://mail.example.org/",
    "windows-vm-word.desktop": "bugos-windows-vm run word",
    "waydroid.org.example.app.desktop": "waydroid app launch org.example.app",
    "Some Game.desktop": "steam steam://rungameid/440",
    "own-flatpak-start.desktop": "/usr/bin/flatpak run org.mozilla.firefox --private-window",
}
for _name, _exec in NOT_THERE.items():
    (_apps / _name).parent.mkdir(parents=True, exist_ok=True)
    (_apps / _name).write_text(f"[Desktop Entry]\nType=Application\nName={Path(_name).stem}\nExec={_exec}\n")
os.environ["XDG_DATA_DIRS"] = str(TMP / "leeg")
_lijst = q.apps_om_te_proberen()
klopt([n for n, _i, _p in _lijst] in (["Tekenen"], ["Teken"]) and _lijst[0][2].endswith("org.voorbeeld.Teken.desktop"),
      f"startmenu: Quarantaine laat de apps kiezen (geen verborgen starters, niet BugOS zelf) ({_lijst})")
_can = [n for n in NOT_THERE if q.bepaal_doel(str(_apps / n), [], "en") is not None]
klopt(_can == [], f"B255: a starter of something that is not in quarantine is not started there ({_can})")
_said: list[str] = []
bugos_shell.VraagDialoog.exec = lambda d: _said.append(f"{d.windowTitle()} / {d.uitleg.text()} / {d.nee.isHidden()}") or 0
_code = venster_mod.main(["--venster", str(_apps / "Some Game.desktop")])
klopt(_code == 2 and _said and "Some Game.desktop" in _said[0] and _said[0].endswith("/ True")
      and _said[0].startswith(("Kan niet in quarantaine openen", "Can't open in quarantine")),
      f"B255: opened anyway from an icon: a window says that it does not work there ({_code}, {_said})")
_starter = (ROOT / "system_files/usr/share/applications/bugos-quarantaine.desktop").read_text()
klopt("NoDisplay=true" not in _starter and "Name[nl]=Quarantaine" in _starter and "%f" in _starter,
      "startmenu: Quarantaine staat als gewone app in het startmenu")
_gestart = []
venster_mod.__dict__["start"] = None


def stap_kiezer(w):
    import bugos_ui as _ui
    balk(w, "picker", False)
    klopt(w.lijst.count() == 1 and not w.knop.isEnabled(), "kiezer: één app in de lijst; eerst kiezen, dan de knop")
    w.zoek.setText("xyz")
    klopt(w.lijst.item(0).isHidden(), "kiezer: zoeken verbergt wat niet past")
    for _naam in ("Muziek", "Extra", "Editor"):
        w.lijst.addItem(_naam)
    w.zoek.setText("t")
    w.lijst.setCurrentRow(0)
    _mis = screen_reader.wrong_rows(w.lijst, Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Up)
    klopt(not _mis, f"B406: picker: after a search the screen reader hears the app you are on ({_mis})")
    w.zoek.setText("")
    w.lijst.setCurrentRow(0)
    w.knop.click()
    klopt(_gestart and _gestart[-1][:2] == ("bugos-quarantaine", "--venster")
          and _gestart[-1][2].endswith("org.voorbeeld.Teken.desktop"),
          f"kiezer: de gekozen app gaat open in het quarantainevenster ({_gestart})")


uitkomst["stap"] = stap_kiezer
bugos_ui.start = lambda *a: _gestart.append(a) or True
venster_mod.kiezer()

# B731: an app in Start whose starter is a shortcut to a network drive that is off. The window reads all starters before it shows, so it never
# came. The same for a program on such a drive.
import bugos_base  # noqa: E402
import bugos_desktop  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

_nas = TMP / "nas"
_nas.mkdir()
shutil.copy(_apps / "org.voorbeeld.Teken.desktop", _nas / "there.desktop")
shutil.copy(exe, _nas / "setup.exe")
(_apps / "linked.desktop").symlink_to(_nas / "there.desktop")
_drive = SilentDrive(_nas, TMP / "proc731")
_drive.start()
_drive.mount()
_seen = []
for _on in (True, False):
    (_drive.on.set if _on else _drive.on.clear)()
    bugos_desktop._APPS.clear()
    _seen.append((len(q.apps_om_te_proberen()), bugos_desktop.app_info("linked") is not None))
klopt(_seen == [(2, True), (1, False)] and not _drive.questions,
      f"B731: the list of apps without the one whose starter does not answer ({_seen}, asked {_drive.questions})")
_told, venster_mod.cannot_open = [], lambda *a: _told.append(a)
_code = venster_mod.main(["--venster", str(_nas / "setup.exe")])
_drive.stop()
(_apps / "linked.desktop").unlink()
klopt(_code == 2 and _told == [("setup.exe", bugos_base.t("'setup.exe' staat op een schijf die niet reageert.",
                                                            "'setup.exe' is on a drive that is not responding."))] and not _drive.questions,
      f"B731: a program on a drive that does not answer: the window says why ({_told}, asked {_drive.questions})")

# ------------------------------------------------------------------------------------------- Bestanden, startmenu
import bugos_files_bewerken as fb  # noqa: E402

shutil.copy(bq, nep / "bugos-quarantaine")
(nep / "bugos-quarantaine").chmod(0o755)
doc = TMP / "brief.odt"
doc.write_text("tekst")
doc.chmod(0o755)   # zoals op een USB-stick (FAT): alles 'uitvoerbaar'
script = TMP / "maak.sh"
script.write_text("#!/bin/sh\necho hoi\n")
script.chmod(0o755)
elf = TMP / "programma"
elf.write_bytes(b"\x7fELF" + b"\0" * 20)
elf.chmod(0o755)
klopt(fb.in_quarantaine_kan(exe) and fb.in_quarantaine_kan(ai) and fb.in_quarantaine_kan(script)
      and fb.in_quarantaine_kan(elf), "Bestanden: 'Openen in quarantaine' bij een .exe, AppImage, script en programma")
klopt(not fb.in_quarantaine_kan(doc) and not fb.in_quarantaine_kan(TMP), "Bestanden: niet bij een document of map")
_offered = [n for n in [*NOT_THERE, "org.voorbeeld.Teken.desktop"] if fb.in_quarantaine_kan(_apps / n)]
klopt(_offered == ["org.voorbeeld.Teken.desktop"], f"B255: Files: 'Open in quarantine' only for a starter that can ({_offered})")
sd_bron = (BIN / "bugos-start-data").read_text()
klopt('los_starten("bugos-quarantaine", "--venster", args[1])' in sd_bron and 'args[1].endswith(".desktop")' in sd_bron,
      "startmenu: --quarantaine start alleen een .desktop-bestand, met het venster")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
# Skip Qt's teardown: tearing down the widgets at interpreter exit can segfault (exit code 139)
# after every check has passed.
sys.stdout.flush()
os._exit(1 if fouten else 0)
