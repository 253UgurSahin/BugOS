#!/usr/bin/env python3
"""Tests for App permissions (bugos_app_permissions, Settings > Privacy and security > App permissions, and an app's
Permissions in Settings > Apps).

Everything runs against a fake flatpak (a small script in a temporary folder) that keeps a permission store, app
metadata and user overrides the way Flatpak does:
  A. the backend: which apps are listed under which permission (only apps that asked, only Flatpak apps), on/off from
     the stored values (location: an accuracy), 'direct' access read from the app's metadata, files outside the app
     from the metadata's home/host grants and the user override;
  B. switching: the right 'flatpak permission-set <table> <id> <app> <value>' (location keeps its timestamp), and for
     files 'flatpak override --user --nofilesystem=...' off, and on again only those entries removed from the
     override file (other overrides stay); a failing flatpak says so and changes nothing;
  C. the page (Beta): a card per permission with the apps and their switches, the empty line, the notes, the
     'direct' line; a switch changes the store; the Privacy page links to it; the page is hidden without flatpak;
  D. Settings > Apps: '...' has Permissions for a Flatpak app (not for a Windows program), and the dialog shows that
     app's switches only.

Nothing on the computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_app_permissions.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
sys.path.insert(0, str(PY))
sys.dont_write_bytecode = True
TMP = Path(tempfile.mkdtemp(prefix="bugos-app-permissions-test-"))
for name in ("LANGUAGE", "BUGOS_INSTELLINGEN_VOORBEELD", "FLATPAK_USER_DIR"):
    os.environ.pop(name, None)
os.environ.update(LC_ALL="en_US.UTF-8", LANG="en_US.UTF-8", HOME=str(TMP / "home"),
                  XDG_DATA_HOME=str(TMP / "home/.local/share"), XDG_CONFIG_HOME=str(TMP / "home/.config"),
                  XDG_RUNTIME_DIR=str(TMP / "run"), BUGOS_SETTINGS_LOG=str(TMP / "hidden.log"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
(TMP / "home/.config").mkdir(parents=True)
(TMP / "run").mkdir()

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what, flush=True)
    if not condition:
        failures += 1


# ---------------------------------------------------------------------------------------------- fake flatpak ---
STATE = TMP / "flatpak.json"
LOG = TMP / "flatpak.log"
BIN = TMP / "bin"
BIN.mkdir()
META = {
    "us.zoom.Zoom": "[Application]\nname=us.zoom.Zoom\n\n[Context]\nshared=network;ipc;\nsockets=x11;pulseaudio;\n"
                    "devices=all;\nfilesystems=home;xdg-download;\n",
    "org.telegram.desktop": "[Application]\nname=org.telegram.desktop\n\n[Context]\nsockets=wayland;pulseaudio;\n"
                            "filesystems=xdg-download;\n\n[Session Bus Policy]\norg.freedesktop.Notifications=talk\n",
    "org.gimp.GIMP": "[Application]\nname=org.gimp.GIMP\n\n[Context]\nfilesystems=host:ro;/tmp;\n",
    "org.mozilla.firefox": "[Application]\nname=org.mozilla.firefox\n\n[Context]\nsockets=wayland;\n"
                           "\n[System Bus Policy]\norg.freedesktop.GeoClue2=talk\n",
}
STATE.write_text(json.dumps({
    "apps": {"us.zoom.Zoom": "Zoom", "org.telegram.desktop": "Telegram", "org.gimp.GIMP": "GIMP",
             "org.mozilla.firefox": "Firefox"},
    "store": [["devices", "camera", "us.zoom.Zoom", ["yes"]], ["devices", "camera", "org.mozilla.firefox", ["no"]],
              ["devices", "microphone", "us.zoom.Zoom", ["yes"]],
              ["devices", "speakers", "us.zoom.Zoom", ["yes"]],
              ["location", "location", "org.mozilla.firefox", ["EXACT", "1700000000"]],
              ["notifications", "notification", "org.telegram.desktop", ["yes"]],
              ["background", "background", "org.telegram.desktop", ["no"]],
              ["background", "background", "org.example.NotInstalled", ["yes"]],
              ["devices", "camera", "", ["yes"]]],
    "meta": META, "fail": False}))
(BIN / "flatpak").write_text(f"""#!{sys.executable}
import json, sys
from pathlib import Path
state_path, log = Path({str(STATE)!r}), Path({str(LOG)!r})
s = json.loads(state_path.read_text())
a = sys.argv[1:]
with log.open("a") as f:
    f.write(" ".join(a) + "\\n")
if s.get("fail") and a and a[0] in ("permission-set", "override"):
    sys.stderr.write("error: fake failure\\n"); sys.exit(1)
if a[:1] == [s.get("broken")]:   # a damaged file in one of Flatpak's folders, or no answer from the permission store
    sys.stderr.write("error: While opening repository repo: Key file does not have group 'core'\\n"); sys.exit(1)
if a[:3] == ["list", "--app", "--columns=application,name"]:
    for i, n in s["apps"].items():
        print(f"{{i}}\\t{{n}}")
elif a and a[0] == "permissions":
    for t, o, app, p in s["store"]:
        if len(a) < 2 or t == a[1]:
            print("\\t".join([t, o, app, ",".join(p), "0x00"]))
elif a and a[0] == "permission-set":
    t, o, app, vals = a[1], a[2], a[3], a[4:]
    s["store"] = [r for r in s["store"] if not (r[0] == t and r[1] == o and r[2] == app)] + [[t, o, app, vals]]
elif a[:1] == ["info"] and a[2] not in s["meta"]:
    sys.exit(1)
elif a[:2] == ["info", "--show-metadata"]:
    sys.stdout.write(s["meta"][a[2]])
elif a[:2] in (["override", "--user"], ["info", "--show-permissions"]):
    import configparser, os
    app = a[-1]
    d = Path(os.environ["XDG_DATA_HOME"]) / "flatpak" / "overrides"
    d.mkdir(parents=True, exist_ok=True)

    def keyfile(text):
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read_string(text)
        if not cp.has_section("Context"):
            cp.add_section("Context")
        return cp

    def add(cp, key, entries):   # as Flatpak does: one entry per name, the last one counts
        old = [x for x in cp.get("Context", key, fallback="").split(";") if x]
        for e in entries:
            old = [x for x in old if x.lstrip("!").split(":")[0] != e.lstrip("!").split(":")[0]] + [e]
        cp.set("Context", key, ";".join(old) + ";")

    path = d / app
    if a[0] == "override":
        cp = keyfile(path.read_text() if path.exists() else "")
        add(cp, "filesystems", [("!" if o.startswith("--no") else "") + o.split("=", 1)[1] for o in a[2:-1]])
        with path.open("w") as f:
            cp.write(f, space_around_delimiters=False)
    else:                        # the metadata, the override for every app, the one for this app; what is refused goes
        cp = keyfile(s["meta"][app])
        for p in (d / "global", path):
            over = keyfile(p.read_text() if p.exists() else "")
            for key, value in over["Context"].items():
                add(cp, key, [x for x in value.split(";") if x])
            for policy in [x for x in over.sections() if x.endswith("Policy")]:
                cp.read_dict({{policy: dict(over[policy])}})
        for key, value in cp["Context"].items():
            cp.set("Context", key, ";".join(x for x in value.split(";") if x and x[0] != "!") + ";")
        cp.remove_section("Application")
        cp.write(sys.stdout, space_around_delimiters=False)
if a and a[0] == "permission-set":   # only then: the page asks about more than one app at a time
    state_path.write_text(json.dumps(s))
""")
(BIN / "flatpak").chmod(0o755)
os.environ["PATH"] = f"{BIN}:{os.environ['PATH']}"


def store() -> dict:
    return {(t, o, a): p for t, o, a, p in json.loads(STATE.read_text())["store"]}


def set_fail(on: bool) -> None:
    s = json.loads(STATE.read_text())
    s["fail"] = on
    STATE.write_text(json.dumps(s))


import bugos_app_permissions as perms  # noqa: E402

# ============================================================================================== A. backend ===
st = perms.read_state()
check(st.apps_for("camera") == ["org.mozilla.firefox", "us.zoom.Zoom"] and st.allowed("camera", "us.zoom.Zoom")
      and not st.allowed("camera", "org.mozilla.firefox"),
      f"camera: Firefox (off) and Zoom (on), by name; a host app ('') is not listed ({st.apps_for('camera')})")
check(st.apps_for("background") == ["org.telegram.desktop"],
      "only installed Flatpak apps are listed (an app that is gone stays out)")
check(st.apps_for("microphone") == ["us.zoom.Zoom"] and st.apps_for("screenshot") == [],
      "microphone: Zoom; screenshots: nobody asked; 'speakers' in the same table is not a permission here")
check(st.allowed("location", "org.mozilla.firefox") and perms.BY_KEY["location"].allowed(["CITY", "0"])
      and not perms.BY_KEY["location"].allowed(["NONE", "0"]),
      "location: an accuracy other than NONE is allowed")
check(st.apps_for("files") == ["org.gimp.GIMP", "us.zoom.Zoom"] and st.files["org.gimp.GIMP"] == ["host"]
      and st.files["us.zoom.Zoom"] == ["home"] and st.allowed("files", "us.zoom.Zoom"),
      f"files outside the app: GIMP (host, read-only counts) and Zoom (home); xdg-download alone does not ({st.files})")
check({("camera", "us.zoom.Zoom"), ("microphone", "us.zoom.Zoom"), ("notifications", "org.telegram.desktop"),
       ("location", "org.mozilla.firefox"), ("microphone", "org.telegram.desktop")} == st.direct,
      f"direct access from the metadata: devices=all, pulseaudio, the Notifications and GeoClue bus names ({st.direct})")
check([p.key for p in st.permissions_of("us.zoom.Zoom")] == ["camera", "microphone", "files"]
      and [p.key for p in st.permissions_of("org.telegram.desktop")] == ["notifications", "background"],
      "per app: the permissions it has a switch for")
check(perms.parse_permissions("Table\tObject\tApp\tPermissions\tData\nbroken line\n"
                              "devices\tcamera\torg.a.B\tyes\t\n") == [("devices", "camera", "org.a.B", ["yes"])],
      "parsing: a header row and broken lines are skipped")

# ============================================================================================ B. switching ===
check(perms.set_allowed("camera", "us.zoom.Zoom", False, st) and store()[("devices", "camera", "us.zoom.Zoom")] == ["no"]
      and not st.allowed("camera", "us.zoom.Zoom"),
      "camera off: flatpak permission-set devices camera us.zoom.Zoom no")
check(perms.set_allowed("location", "org.mozilla.firefox", False, st)
      and store()[("location", "location", "org.mozilla.firefox")] == ["NONE", "1700000000"],
      "location off: NONE, and the stored timestamp stays")
perms.set_allowed("location", "org.mozilla.firefox", True, st)
check(store()[("location", "location", "org.mozilla.firefox")] == ["EXACT", "1700000000"], "location on: EXACT")
override = Path(os.environ["XDG_DATA_HOME"]) / "flatpak/overrides/us.zoom.Zoom"
override.parent.mkdir(parents=True, exist_ok=True)
override.write_text("[Context]\nfilesystems=xdg-music;\n\n[Environment]\nFOO=bar\n")
check(perms.set_allowed("files", "us.zoom.Zoom", False, st) and "!home" in override.read_text()
      and "flatpak override --user --nofilesystem=home us.zoom.Zoom" in "flatpak " + LOG.read_text().splitlines()[-1]
      and not perms.read_state().allowed("files", "us.zoom.Zoom"),
      "files off: flatpak override --user --nofilesystem=home; read back as off")
check(perms.set_allowed("files", "us.zoom.Zoom", True, st) and "!home" not in override.read_text()
      and "xdg-music" in override.read_text() and "FOO=bar" in override.read_text()
      and perms.read_state().allowed("files", "us.zoom.Zoom"),
      "files on again: only '!home' leaves the override file; other overrides stay")
perms.set_allowed("files", "org.gimp.GIMP", False, st)
check("--nofilesystem=host" in LOG.read_text().splitlines()[-1], "files off for a host app: --nofilesystem=host")
set_fail(True)
before = store()
check(perms.set_allowed("camera", "us.zoom.Zoom", True, st) is False and store() == before,
      "a failing flatpak: False, nothing changed")
set_fail(False)
check(perms.set_allowed("camera", "not an id", True) is False and perms.set_allowed("nope", "us.zoom.Zoom", True) is False,
      "a wrong app id or permission is refused before flatpak runs")
perms.set_allowed("camera", "us.zoom.Zoom", True, st)
perms.set_allowed("files", "org.gimp.GIMP", True, st)

# B281: the page says what the app really gets, also with overrides of another tool (Flatseal, 'flatpak override').
full = json.loads(STATE.read_text())
context = "[Application]\nname=x\n\n[Context]\n"
STATE.write_text(json.dumps({**full, "apps": {**full["apps"], "org.example.Editor": "Editor", "org.example.Monitor": "Monitor",
                                              "org.example.Reader": "Reader"},
                             "meta": {**META, "org.example.Editor": context + "filesystems=home;\nsockets=pulseaudio;\n",
                                      "org.example.Monitor": context + "filesystems=host-os:ro;host-etc:ro;\n",
                                      "org.example.Reader": context + "sockets=wayland;\n"}}))
overrides = override.parent


def files_of(app_id: str) -> str:
    """What the page says about the files of this app: 'not listed', 'off', or the names."""
    now = perms.read_state()
    if app_id not in now.apps_for("files"):
        return "not listed"
    return " ".join(now.files[app_id]) if now.allowed("files", app_id) else "off"


check(files_of("org.example.Monitor") == "not listed" and files_of("org.example.Reader") == "not listed",
      "B281 an app that only sees the programs of BugOS (host-os), or asks for nothing, is not in the list")
(overrides / "org.example.Reader").write_text("[Context]\nfilesystems=home;\n")
(overrides / "org.example.Editor").write_text("[Context]\nfilesystems=!home;host:ro;\nsockets=!pulseaudio;\n")
(overrides / "org.telegram.desktop").write_text("[Session Bus Policy]\norg.freedesktop.Notifications=none\n")
check([files_of("org.example.Reader"), files_of("org.example.Editor")] == ["home", "host"],
      f"B281 more access by an override: on, with what it is ({files_of('org.example.Reader')}, {files_of('org.example.Editor')})")
direct = perms.read_state().direct
check(not {("microphone", "org.example.Editor"), ("notifications", "org.telegram.desktop")} & direct
      and {("microphone", "us.zoom.Zoom"), ("microphone", "org.telegram.desktop")} <= direct,
      "B281 'can also do this directly' not for what an override took away")
(overrides / "org.telegram.desktop").unlink()
for app_id in ("org.example.Reader", "org.example.Editor"):
    now = perms.read_state()
    off = perms.set_allowed("files", app_id, False, now) and files_of(app_id) == "off"
    check(off and perms.set_allowed("files", app_id, True, perms.read_state()) and files_of(app_id) not in ("off", "not listed"),
          f"B281 {app_id}: off is off, and on is on again ({files_of(app_id)})")
(overrides / "global").write_text("[Context]\nfilesystems=!home;!host;\n")                 # off for all apps
for gone in ("org.example.Reader", "org.example.Editor", "us.zoom.Zoom", "org.gimp.GIMP"):
    (overrides / gone).unlink(missing_ok=True)
check([files_of(i) for i in ("org.example.Editor", "us.zoom.Zoom", "org.gimp.GIMP")] == ["off"] * 3
      and files_of("org.example.Reader") == files_of("org.telegram.desktop") == "not listed",
      "B281 an override for all apps takes it away: off for the apps that ask, the others stay out of the list")
check(perms.set_allowed("files", "org.gimp.GIMP", True, perms.read_state()) and files_of("org.gimp.GIMP") == "host"
      and "filesystems=host:ro;" in (overrides / "org.gimp.GIMP").read_text() and files_of("us.zoom.Zoom") == "off",
      "B281 on for one app: it gets what it asks for (still read-only), the others stay off")
for name in ("global", "org.gimp.GIMP"):
    (overrides / name).unlink()
STATE.write_text(json.dumps(full))

# ============================================================================================== C. the page ===
import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

loader = importlib.machinery.SourceFileLoader("bugos_settings_perm_app", str(ROOT / "system_files/usr/bin/bugos-settings"))
spec = importlib.util.spec_from_loader("bugos_settings_perm_app", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["bugos_settings_perm_app"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402
import bugos_settings_onderdelen as parts  # noqa: E402
import bugos_settings_permissions as sp  # noqa: E402
from bugos_ui import Rij  # noqa: E402

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
win = mod.Instellingen("app-permissions")
win.resize(1120, 900)
win.show()


def settle() -> None:
    for _ in range(8):
        QThreadPool.globalInstance().waitForDone(5000)
        app.processEvents()


settle()
page = win.paginas.get("app-permissions")
check(page is not None and win.huidige() == "app-permissions" and "app-permissions" in parts.BETA_PAGES
      and page.beta_label is not None,
      "Settings: Privacy and security has an App permissions page, with Beta")


def rows(key: str) -> list:
    return [r for r in page.cards[key].findChildren(Rij)]


cam = rows("camera")
check([r.titel.text() for r in cam] == ["Firefox", "Zoom"]
      and [page.switches.switches[("camera", r.app)].isChecked() for r in cam] == [False, True],
      "the page: Camera lists Firefox (off) and Zoom (on)")
zoom = next(r for r in cam if r.app == "us.zoom.Zoom")
check(zoom.uitleg.text() == "Can also do this directly" and not cam[0].uitleg.isVisible(),
      "an app that can use the camera directly says so in one line; the others have no line")
empty = [lab.text() for lab in page.cards["screenshot"].findChildren(QLabel)]
check(empty == ["No apps have asked for this yet."], f"a permission nobody asked for: one quiet line ({empty})")
files = rows("files")
check([r.uitleg.text() for r in files] == ["All files", "Your home folder"],
      "files outside the app: All files (host) or Your home folder (home)")
texts = [lab.text() for lab in page.findChildren(QLabel)]
check("Screen sharing and recording ask every time." in texts and "Applies the next time the app starts." in texts,
      "the notes: screen sharing asks every time; files apply at the next start")
page.switches.switches[("camera", "org.mozilla.firefox")].click()
settle()
check(store()[("devices", "camera", "org.mozilla.firefox")] == ["yes"], "a switch on the page changes the store")
set_fail(True)
page.switches.switches[("background", "org.telegram.desktop")].click()
settle()
set_fail(False)
settle()
check(page.melding.isVisible() and "Couldn't change this." in page.melding.tekst.text()
      and not page.switches.switches[("background", "org.telegram.desktop")].isChecked(),
      "a change that fails: a short message, and the switch shows the real state again")


# B298: an error of flatpak is not "no apps": the page keeps what it showed, or says that it could not read the list.
def broken(what: str) -> None:
    STATE.write_text(json.dumps(json.loads(STATE.read_text()) | {"broken": what}))


def said(widget) -> set[str]:
    return {lab.text() for lab in widget.findChildren(QLabel) if lab.isVisibleTo(widget) and lab.text()}


for what in ("list", "permissions"):
    broken(what)
    page.ververs()
    settle()
    check([r.titel.text() for r in rows("camera")] == ["Firefox", "Zoom"],
          f"B298 'flatpak {what}' gives an error: the page keeps the apps that it showed")
    win2 = mod.Instellingen("app-permissions")
    settle()
    first = win2.paginas["app-permissions"]
    seen = [said(card) for card in first.cards.values()]
    check(seen == [{"Couldn't read the list"}] * len(perms.PERMISSIONS),
          f"B298 'flatpak {what}' gives an error the first time: each card says so, not that there are no apps ({seen[0]})")
    d3 = sp.AppPermissionsDialog(win, "us.zoom.Zoom", "Zoom")
    settle()
    check(said(d3.group) == {"Couldn't read the list"}, f"B298 the dialog of one app says it too ({said(d3.group)})")
    d3.close()
    broken("")
    first.ververs()
    settle()
    check("Zoom" in said(first.cards["camera"]) and "Couldn't read the list" not in said(first.cards["camera"]),
          "B298 when flatpak answers again the apps are there")
    win2.close()
privacy = win.paginas["privacy"]
win.ga_naar("privacy")
settle()
privacy.machtigingen_rij.geklikt.emit()
settle()
check(win.huidige() == "app-permissions", "Privacy and security: the App permissions row opens the page")
_which = sp.__dict__.get("shutil")
import shutil  # noqa: E402
real_which = shutil.which
shutil.which = lambda name: None if name == "flatpak" else real_which(name)
check(sp.AppPermissionsPage.shown() is False and "App permissions hidden: flatpak is not installed"
      in Path(os.environ["BUGOS_SETTINGS_LOG"]).read_text(),
      "without flatpak the page is not there, and the journal says why")
shutil.which = real_which

# =========================================================================================== D. per app ===
apps_page = win.paginas["mijnapps"]
menu = apps_page.menu_for({"id": "us.zoom.Zoom", "naam": "Zoom", "soort": "flatpak"})
menu_win = apps_page.menu_for({"id": "windows:x", "naam": "X", "soort": "windows"})
check([m[1] for m in menu] == ["Permissions", "Advanced options"] and [m[1] for m in menu_win] == ["Advanced options"],
      "Settings > Apps: '...' has Permissions for a Flatpak app, not for a Windows program")
d = sp.AppPermissionsDialog(win, "us.zoom.Zoom", "Zoom")
settle()
d_rows = d.group.findChildren(Rij)
check([r.titel.text() for r in d_rows] == ["Camera", "Microphone", "Files outside the app"],
      f"the dialog: Zoom's permissions only ({[r.titel.text() for r in d_rows]})")
d.switches.switches[("microphone", "us.zoom.Zoom")].click()
settle()
check(store()[("devices", "microphone", "us.zoom.Zoom")] == ["no"], "a switch in the dialog changes the store")
d.close()
d2 = sp.AppPermissionsDialog(win, "org.gimp.GIMP", "GIMP")
settle()
check([r.titel.text() for r in d2.group.findChildren(Rij)] == ["Files outside the app"], "GIMP: files only")
d2.close()
win.close()

print(f"\n{failures} failure(s)" if failures else "\nAll OK")
sys.exit(1 if failures else 0)
