#!/usr/bin/env python3
"""Tests for the developer tools of BugOS (git, Node.js, Python, C/C++ build tools, GitHub CLI) and the Store's
'Developer tools' tab.

  A. bugos_vscode_host: the integrated terminal of VS Code and VSCodium opens a host shell. A missing or empty
     settings.json gets both keys; existing values are kept (a 'host' profile is added next to the user's own
     profiles); a JSONC file (comments, trailing commas) is left byte for byte, with one journal line; JSON that is
     not an object is left alone; the VSCodium path; a symlinked settings.json; sign-in does it once per account and
     only for an installed app; the Store hook ignores other apps; the /usr/libexec program;
  B. the image: packages.txt has the tools, tools/test_image.sh checks each command, build.sh enables the sign-in
     service, and /etc/profile.d/bugos-npm.sh points 'npm install -g' at ~/.local unless you chose a prefix;
  C. store.json: the subject 'programmeren' is called 'Ontwikkelaarstools' / 'Developer tools'; the built-in entries
     (valid for bugos_store_direct, a BugOS icon in the theme, an 'about' text, no Flathub id); its 'first' list;
  D. the Store (offscreen, a fake flatpak): 'Developer tools' is a sidebar tab; Visual Studio Code leads the page,
     then the built-in tools, then the rest; a built-in card says 'Built in' and its page says it is part of BugOS
     with its about text; installing Visual Studio Code through the queue sets up its terminal.

Nothing on the computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_dev_tools.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
DATA = ROOT / "system_files" / "usr" / "share" / "bugos"
THEME = ROOT / "system_files" / "usr" / "share" / "icons" / "BugOS" / "apps" / "scalable"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-dev-tools-test-"))
HOME = TMP / "home"
(HOME / ".config").mkdir(parents=True)
FAKE = TMP / "fake-bin"
FAKE.mkdir()
LOG = TMP / "journal.log"
for _name in ("LANGUAGE", "BUGOS_GEINSTALLEERD", "BUGOS_INSTELLINGEN_VOORBEELD", "BUGOS_WINKEL_VOORBEELD",
              "XDG_STATE_HOME", "NPM_CONFIG_PREFIX", "npm_config_prefix"):
    os.environ.pop(_name, None)
os.environ.update({
    "HOME": str(HOME), "XDG_DATA_HOME": str(HOME / ".local/share"), "XDG_CONFIG_HOME": str(HOME / ".config"),
    "XDG_CACHE_HOME": str(TMP / "cache"), "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8",
    "BUGOS_MEERDERE": "1", "BUGOS_WINKEL_GEEN_VERVERS": "1", "BUGOS_APPSTREAM": str(TMP / "appstream"),
    "BUGOS_VSCODE_HOST_LOG": str(LOG), "PATH": f"{FAKE}:/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
})

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


import bugos_store_direct as direct  # noqa: E402
import bugos_vscode_host as vh  # noqa: E402

CODE, CODIUM = "com.visualstudio.code", "com.vscodium.codium"
HOST = {"path": "/usr/bin/flatpak-spawn", "args": ["--host", "--env=TERM=xterm-256color", "bash", "-l"],
        "icon": "terminal-linux"}


def journal() -> str:
    return LOG.read_text(encoding="utf-8") if LOG.exists() else ""


def settings(app_id: str, home: Path = HOME) -> dict:
    return json.loads(vh.settings_path(app_id, home).read_text(encoding="utf-8"))


# ============================================================================== A. bugos_vscode_host ===
status, text = vh.add_host_terminal(None)
check(status == "written" and json.loads(text) == {vh.DEFAULT_KEY: "host", vh.PROFILES_KEY: {"host": HOST}},
      "A: no settings.json: the host terminal is the default profile")
check(vh.add_host_terminal("")[0] == "written" and vh.add_host_terminal("  \n")[0] == "written",
      "A: an empty settings.json is treated as {}")
_full = json.dumps({vh.DEFAULT_KEY: "host", vh.PROFILES_KEY: {"host": HOST}})
check(vh.add_host_terminal(_full) == ("complete", None), "A: nothing missing: nothing to write")

_path = vh.settings_path(CODE)
check(_path == HOME / ".var/app/com.visualstudio.code/config/Code/User/settings.json"
      and vh.settings_path(CODIUM) == HOME / ".var/app/com.vscodium.codium/config/VSCodium/User/settings.json",
      "A: the settings.json of the Visual Studio Code and VSCodium Flatpaks")
check(vh.apply(CODE) == "written" and settings(CODE)[vh.DEFAULT_KEY] == "host"
      and settings(CODE)[vh.PROFILES_KEY]["host"] == HOST and "host shell" in journal(),
      "A: apply() writes a missing file (and its folders), with a journal line")
_path.write_text("")
check(vh.apply(CODE) == "written" and settings(CODE)[vh.PROFILES_KEY]["host"] == HOST, "A: apply() fills an empty file")

_own = {"editor.fontSize": 15, vh.DEFAULT_KEY: "zsh",
        vh.PROFILES_KEY: {"zsh": {"path": "/usr/bin/zsh"}}, "files.autoSave": "afterDelay"}
_path.write_text(json.dumps(_own, indent=2))
check(vh.apply(CODE) == "written" and settings(CODE) == {**_own, vh.PROFILES_KEY: {"zsh": {"path": "/usr/bin/zsh"},
                                                                                  "host": HOST}}
      and list(settings(CODE)) == list(_own),
      "A: the user's own default profile and settings stay; 'host' is added next to their profiles, order kept")
_mine = {vh.DEFAULT_KEY: "bash", vh.PROFILES_KEY: {"host": {"path": "/bin/sh"}}}
_path.write_text(json.dumps(_mine))
_before = _path.read_bytes()
check(vh.apply(CODE) == "complete" and _path.read_bytes() == _before,
      "A: a user's own 'host' profile and default are never overwritten (file unchanged)")
_path.write_text(json.dumps({vh.PROFILES_KEY: None}))
check(vh.apply(CODE) == "written" and settings(CODE) == {vh.PROFILES_KEY: None, vh.DEFAULT_KEY: "host"},
      "A: a profiles value that is not an object is kept as it is")

_jsonc = '{\n    // my settings\n    "editor.fontSize": 14,\n}\n'
_path.write_text(_jsonc)
LOG.write_text("")
check(vh.apply(CODE) == "jsonc" and _path.read_text() == _jsonc and len(journal().splitlines()) == 1
      and "not plain JSON" in journal(),
      "A: a JSONC settings.json (comments, trailing comma) is left byte for byte, with one journal line")
_path.write_text("[1, 2]")
check(vh.apply(CODE) == "invalid" and _path.read_text() == "[1, 2]", "A: JSON that is not an object is left alone")

check(vh.apply(CODIUM) == "written" and settings(CODIUM)[vh.DEFAULT_KEY] == "host"
      and (HOME / ".var/app/com.vscodium.codium/config/VSCodium/User/settings.json").is_file(),
      "A: VSCodium gets the same, in its own settings.json")

# B470: settings of extensions can hold keys: the file keeps its rights, also while it is written.
_seen, _real_replace = [], os.replace
for _mode in (0o600, 0o640):
    _path.write_text('{"some.extension.token": "secret"}')
    _path.chmod(_mode)
    os.replace = lambda a, b: (_seen.append(oct(os.stat(a).st_mode & 0o777)), _real_replace(a, b))[1]
    _status = vh.apply(CODE)
    os.replace = _real_replace
    _seen.append((_status, oct(_path.stat().st_mode & 0o777)))
check(_seen == ["0o600", ("written", "0o600"), "0o640", ("written", "0o640")], f"A: settings.json keeps its rights ({_seen})")
_path.write_text('{"window.title": "\\ud83d ${rootName} é"}')
try:
    _status = vh.apply(CODE)
except ValueError as e:
    _status = f"{type(e).__name__}: {e}"
check(_status == "written" and settings(CODE)["window.title"] == "\ud83d ${rootName} é" and "é" in _path.read_text(),
      f"A: half an emoji in a setting stays what it was ({_status})")
_path.write_text(_before_text := '{"editor.tabSize": 2}')
LOG.write_text("")
_real_access, os.access = os.access, lambda p, mode, **k: not (mode & os.W_OK and Path(p) == _path)
_status = vh.apply(CODE)
os.access = _real_access
check(_status == "error" and _path.read_text() == _before_text and "read-only" in journal(),
      f"A: a settings.json that you made read-only is left alone ({_status}, {journal()!r})")

_real = TMP / "dotfiles" / "settings.json"
_real.parent.mkdir()
_real.write_text('{"editor.tabSize": 2}')
_path.unlink()
_path.symlink_to(_real)
check(vh.apply(CODE) == "written" and _path.is_symlink() and json.loads(_real.read_text())[vh.DEFAULT_KEY] == "host"
      and json.loads(_real.read_text())["editor.tabSize"] == 2,
      "A: a symlinked settings.json (dotfiles) stays a symlink; the file it points to is updated")
check(not list(_path.parent.glob("*.bugos-new")) and not list(_real.parent.glob("*.bugos-new")),
      "A: no temporary file left behind")
check(vh.store_installed("org.mozilla.firefox") == "" and not (HOME / ".var/app/org.mozilla.firefox").exists(),
      "A: the Store hook does nothing for other apps")

# Sign-in: once per account, only for an installed app (system-wide or per user).
H2 = TMP / "home2"
SYS = TMP / "flatpak-app"
(SYS / CODE / "current").mkdir(parents=True)
os.environ["XDG_STATE_HOME"] = str(H2 / ".local/state")
check(vh.login(H2, SYS) == {CODE: "written"} and vh.settings_path(CODE, H2).is_file()
      and not vh.settings_path(CODIUM, H2).exists() and (H2 / ".local/state/bugos/vscode-host" / CODE).is_file(),
      "A: sign-in sets up an installed Visual Studio Code, not VSCodium that is not installed, and leaves a marker")
vh.settings_path(CODE, H2).write_text("{}")
check(vh.login(H2, SYS) == {} and vh.settings_path(CODE, H2).read_text() == "{}",
      "A: the next sign-in leaves it alone (a user who removed the profile keeps it removed)")
(H2 / ".local/share/flatpak/app" / CODIUM / "current").mkdir(parents=True)
check(vh.login(H2, SYS) == {CODIUM: "written"}, "A: a per-user VSCodium installed later is set up at the next sign-in")
del os.environ["XDG_STATE_HOME"]

_cli = subprocess.run([sys.executable, str(ROOT / "system_files/usr/libexec/bugos-vscode-host"), "app", CODIUM],
                      capture_output=True, text=True, timeout=30,
                      env={**os.environ, "BUGOS_PYTHON": str(PY), "HOME": str(TMP / "home3")})
_bad = subprocess.run([sys.executable, str(ROOT / "system_files/usr/libexec/bugos-vscode-host"), "app", "x.y.z"],
                      capture_output=True, text=True, timeout=30, env={**os.environ, "BUGOS_PYTHON": str(PY)})
check(_cli.returncode == 0 and vh.settings_path(CODIUM, TMP / "home3").is_file() and _bad.returncode == 2
      and os.access(ROOT / "system_files/usr/libexec/bugos-vscode-host", os.X_OK),
      f"A: /usr/libexec/bugos-vscode-host app <id> works; another id is refused ({_cli.returncode}, {_bad.returncode})")

# ============================================================================================ B. image ===
_packages = [r.strip() for r in (ROOT / "build_files/packages.txt").read_text(encoding="utf-8").splitlines()
             if r.strip() and not r.lstrip().startswith("#")]
_wanted = ["git", "nodejs24", "nodejs24-bin", "nodejs24-npm", "nodejs24-npm-bin", "python3-pip", "gcc", "gcc-c++",
           "make", "cmake", "gh", "git-lfs"]
check(all(p in _packages for p in _wanted) and len(_packages) == len(set(_packages))
      and not {"golang", "rust", "cargo", "dotnet-sdk-8.0"} & set(_packages),
      f"B: packages.txt has the developer tools, each once, and no per-user toolchains "
      f"({[p for p in _wanted if p not in _packages]})")
_image = (ROOT / "tools/test_image.sh").read_text(encoding="utf-8")
_loop = re.search(r"for c in (git node[^;]*);", _image)
check(_loop is not None and {"git", "node", "npm", "python3", "pip3", "gcc", "g++", "make", "cmake", "gh",
                             "git-lfs"} <= set(_loop.group(1).split()) and "bugos-vscode-host.service" in _image,
      "B: tools/test_image.sh checks every command and the sign-in service in the built image")
_build = (ROOT / "build_files/build.sh").read_text(encoding="utf-8")
_unit = (ROOT / "system_files/usr/lib/systemd/user/bugos-vscode-host.service").read_text(encoding="utf-8")
check("systemctl --global enable bugos-vscode-host.service" in _build
      and "ExecStart=/usr/libexec/bugos-vscode-host login" in _unit and "WantedBy=graphical-session.target" in _unit,
      "B: bugos-vscode-host.service runs at sign-in for every user")
_npm = ROOT / "system_files/etc/profile.d/bugos-npm.sh"


def npm_prefix(home: Path, extra: dict | None = None) -> str:
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", **(extra or {})}
    return subprocess.run(["sh", "-c", f'. "{_npm}"; printf %s "${{NPM_CONFIG_PREFIX:-}}"'], capture_output=True,
                          text=True, timeout=30, env=env).stdout


_h4 = TMP / "home4"
_h4.mkdir()
_p1 = npm_prefix(_h4)
(_h4 / ".npmrc").write_text("registry=https://registry.npmjs.org/\n prefix = /opt/mine\n")
_p2 = npm_prefix(_h4)
_p3 = npm_prefix(TMP, {"NPM_CONFIG_PREFIX": "/srv/npm"})
check(_p1 == f"{_h4}/.local" and _p2 == "" and _p3 == "/srv/npm",
      f"B: 'npm install -g' goes to ~/.local, unless ~/.npmrc or NPM_CONFIG_PREFIX names a prefix ({_p1!r}, {_p2!r}, "
      f"{_p3!r})")

# ======================================================================================= C. store.json ===
CAT = json.loads((DATA / "store.json").read_text(encoding="utf-8"))
_dev = next(c for c in CAT["categorieen"] if c["id"] == "programmeren")
check(_dev["nl"] == "Ontwikkelaarstools" and _dev["en"] == "Developer tools",
      "C: the subject 'programmeren' is called Ontwikkelaarstools / Developer tools")
_by = {a["id"]: a for a in CAT["apps"]}
BUILTIN = {"org.bugos.builtin.Git": "git", "org.bugos.builtin.NodeJS": "node", "org.bugos.builtin.Python": "python3",
           "org.bugos.builtin.CBuildTools": "gcc", "org.bugos.builtin.GitHubCLI": "gh"}
_bad_entries = []
for _id, _cmd in BUILTIN.items():
    a = _by.get(_id, {})
    b = a.get("builtin", {})
    about = b.get("about", {})
    if not (direct.is_builtin(a) and b.get("command") == _cmd and not direct.problems(a)
            and a.get("cat") == ["programmeren"] and (THEME / f"{b.get('icon')}.svg").is_file()
            and a["nl"].startswith("Zit in BugOS: ") and a["en"].startswith("Part of BugOS: ")
            and len(a["naam"]) <= 20 and len(a.get("naam_en", "")) <= 20
            and about.get("nl") and about.get("en") and "direct" not in a):
        _bad_entries.append(_id)
check(not _bad_entries, f"C: Git, Node.js, Python, C/C++ build tools and GitHub CLI are valid built-in entries "
                        f"(command, BugOS icon, about) under Developer tools ({_bad_entries})")
check(_by["org.bugos.builtin.CBuildTools"].get("naam_en") == "C/C++ build tools"
      and {a["naam"] for a in CAT["apps"] if a["id"] in BUILTIN} == {"Git", "Node.js", "Python", "C/C++-bouwtools",
                                                                     "GitHub CLI"},
      "C: their names (C/C++ build tools in English)")
check(_dev.get("first", [])[:6] == ["com.visualstudio.code", *BUILTIN] and all(i in _by and "programmeren" in
                                                                                   _by[i]["cat"] for i in _dev["first"]),
      f"C: the 'first' list of Developer tools: Visual Studio Code, then the built-in tools ({_dev.get('first')})")

# ========================================================================================== D. the Store ===
(FAKE / "flatpak").write_text("#!/bin/sh\nexit 0\n")
(FAKE / "busctl").write_text("#!/bin/sh\nexit 1\n")
for _cmd in (*BUILTIN.values(), "java"):
    (FAKE / _cmd).write_text("#!/bin/sh\nexit 0\n")
for _f in FAKE.iterdir():
    _f.chmod(0o755)


def load_store():
    copy = TMP / "bugos-store"
    copy.write_text((BIN / "bugos-store").read_text(encoding="utf-8").replace("/usr/lib/bugos/python", str(PY)),
                    encoding="utf-8")
    loader = importlib.machinery.SourceFileLoader("bugos_store_dev_tools_test", str(copy))
    spec = importlib.util.spec_from_loader("bugos_store_dev_tools_test", loader)
    m = importlib.util.module_from_spec(spec)
    sys.modules["bugos_store_dev_tools_test"] = m
    loader.exec_module(m)
    return m


winkel = load_store()
import bugos_ui  # noqa: E402
from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or bugos_ui.maak_app("bugos-test", "bugos-test", ["test"])
QIcon.setThemeSearchPaths([str(ROOT / "system_files" / "usr" / "share" / "icons")] + QIcon.themeSearchPaths())
QIcon.setThemeName("BugOS")
winkel.start = lambda *a: True
winkel.APP_MAPPEN = [TMP / "no-system-apps"]


def wait(cond, ms: int = 20000) -> bool:
    clock = QElapsedTimer()
    clock.start()
    while not cond() and clock.elapsed() < ms:
        app.processEvents()
    return bool(cond())


w = winkel.Winkel(winkel.lees_catalogus(DATA / "store.json"))
w.show()
_visible = [w.lijst.sleutel(i) for i in range(w.lijst.count()) if not w.lijst.item(i).isHidden()]
check("programmeren" in _visible and w.lijst.item(_visible.index("programmeren")).text() == "Developer tools",
      f"D: 'Developer tools' is a tab in the Store's sidebar ({_visible})")
w.lijst.kies("programmeren")
w.toon()
app.processEvents()
_order = [k.app["id"] for k in w.kaarten]
_expect = _dev["first"] + [a["id"] for a in CAT["apps"] if "programmeren" in a["cat"] and a["id"] not in _dev["first"]]
check(_order == _expect and _order[0] == "com.visualstudio.code" and _order[1:6] == list(BUILTIN),
      f"D: Visual Studio Code leads the tab, then the built-in tools, then the rest in catalogue order ({_order[:8]})")
_git = next(k for k in w.kaarten if k.app["id"] == "org.bugos.builtin.Git")
check(_git.knop.text() == "Built in" and not _git.knop.isEnabled() and not _git.weg.isVisibleTo(w)
      and "cannot be removed" in _git.bron.volle and winkel.icoon_voor("org.bugos.builtin.Git").name() == "bugos-direct-git",
      f"D: a built-in tool's card says 'Built in', cannot be removed, with its BugOS icon ({_git.knop.text()!r}, "
      f"{_git.bron.volle!r}, {winkel.icoon_voor('org.bugos.builtin.Git').name()!r})")
w.toon_pick(_by["org.bugos.builtin.NodeJS"])
app.processEvents()
_pg = w.pagina
_labels = " ".join(lbl.text() for lbl in _pg.findChildren(winkel.QLabel))
check(_pg.veilig.tekst.text().startswith("Node.js is part of BugOS itself") and "npm" in _labels
      and "Java" not in _pg.veilig.tekst.text() and not _pg.installeer_knop.isVisibleTo(w),
      f"D: its page says it is part of BugOS, with its about text, no Install ({_pg.veilig.tekst.text()!r})")
w.terug()

# Installing Visual Studio Code through the queue (fake flatpak) sets up its terminal in this account.
_code_settings = vh.settings_path(CODE)
_code_settings.unlink()
w.installeer(_by[CODE])
wait(lambda: not w.queue_busy())
check(_code_settings.is_file() and settings(CODE)[vh.DEFAULT_KEY] == "host"
      and (HOME / ".local/state/bugos/vscode-host" / CODE).is_file() and "is installed" in w.melding.tekst.text(),
      f"D: after the Store installs Visual Studio Code, its terminal opens a host shell ({w.melding.tekst.text()!r})")
w.close()

print()
print(f"{failures} failure(s)" if failures else "All developer tools tests passed.")
sys.exit(1 if failures else 0)
