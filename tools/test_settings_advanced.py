#!/usr/bin/env python3
"""Tests for Settings > Advanced (all KDE settings in BugOS) and the 'systemsettings' wrapper.

  * bugos_kde_modules: reading KCM metadata and kcm_*.desktop files, the plain groups, the BugOS pages that cover a
    module, and opening a module on its own (never through the wrapper);
  * the Advanced page: groups, search, a covered module opens the BugOS page, the rest opens on its own;
  * bugos-settings --kde-module and /usr/libexec/bugos-systemsettings (with stand-in programs in a temp folder).

Nothing on the computer changes. Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_settings_advanced.py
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
sys.path.insert(0, str(PY))
TMP = Path(tempfile.mkdtemp(prefix="bugos-advanced-test-"))
os.environ.update(BUGOS_INSTELLINGEN_VOORBEELD="1", LC_ALL="nl_NL.UTF-8", HOME=str(TMP), BUGOS_SYS=str(TMP / "sys"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True

import bugos_config as bi
import bugos_kde_modules as km

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ---------------------------------------------------------------- groups and covered modules ---
check(km.group_of("kcm_kwin_effects") == "windows" and km.group_of("kcm_fonts") == "look"
      and km.group_of("kcm_tablet") == "devices", "groups: known modules go to their group")
check(km.group_of("kcm_new", "appearanceandstyle") == "look" and km.group_of("kcm_new", "networksettings") == "network"
      and km.group_of("kcm_new", "") == "other", "groups: an unknown module goes by KDE's category, else 'Other'")
check(km.page_for("kcm_kscreen") == "scherm" and km.page_for("kscreen") == "scherm" and km.page_for("kcm_fonts") == "",
      "covered: Display is a BugOS page (also without 'kcm_'), Fonts is not")
_pages = {"wifi", "bluetooth", "printers", "geluid", "scherm", "energie", "uiterlijk", "meldingen", "muis", "toetsenbord",
          "shortcuts",
          "zien", "tijd", "inloggen", "opstarten", "programmas", "privacy", "firewall", "updates", "over"}
check(set(km.COVERED.values()) <= _pages, f"covered: every page exists ({set(km.COVERED.values()) - _pages or 'all'})")
check(len(km.GROUP_KEYS) == len(set(km.GROUP_KEYS)) and km.GROUP_KEYS[-1] == "other", "groups: unique, 'Other' last")

# ---------------------------------------------------------------- reading metadata ---
meta = {"KPlugin": {"Name": "Fonts", "Name[nl]": "Lettertypen", "Description": "Configure fonts",
                    "Description[nl]": "Lettertypen instellen", "Icon": "preferences-desktop-font"},
        "X-KDE-Keywords": "font,size", "X-KDE-Keywords[nl]": "letter,grootte",
        "X-KDE-System-Settings-Parent-Category": "appearanceandstyle"}
m = km.module_from_metadata("kcm_fonts", meta, "nl")
check(m is not None and m.name == "Lettertypen" and m.comment == "Lettertypen instellen" and m.group == "look"
      and "letter" in m.keywords and "font" in m.keywords, "metadata: Dutch name and description, keywords, group")
check(km.module_from_metadata("kcm_fonts", meta, "nl_BE").name == "Lettertypen"
      and km.module_from_metadata("kcm_fonts", meta, "de").name == "Fonts", "metadata: nl_BE -> nl; German -> English")
check(km.module_from_metadata("kcm_x", {"KPlugin": {}}, "nl") is None, "metadata: no name, not listed")
x11 = dict(meta, **{"X-KDE-OnlyShowOnQtPlatforms": ["xcb"]})
check(km.module_from_metadata("kcm_fonts", x11, "en", "wayland") is None
      and km.module_from_metadata("kcm_fonts", x11, "en", "xcb") is not None,
      "metadata: an X11-only module is not listed on Wayland")
# B292: KDE says for which devices a page is made; its own System Settings leaves out what is not for a computer.
phone = dict(meta, KPlugin=dict(meta["KPlugin"], FormFactors=["handset", "tablet"]))
both = dict(meta, KPlugin=dict(meta["KPlugin"], FormFactors=["desktop", "tablet"]))
check(km.module_from_metadata("kcm_mobile_power", phone, "en") is None
      and km.module_from_metadata("kcm_fonts", both, "en") is not None, "B292 metadata: a page for phones and tablets is not listed")
units = TMP / "systemd"
units.mkdir()
km.DISPLAY_MANAGER = units / "display-manager.service"
login = {}
for unit in ("sddm", "plasmalogin"):
    km.DISPLAY_MANAGER.unlink(missing_ok=True)
    km.DISPLAY_MANAGER.symlink_to(f"/usr/lib/systemd/system/{unit}.service")
    login[unit] = km.module_from_metadata("kcm_plasmalogin", {"KPlugin": {"Name": "Login Screen"}}, "en") is not None
check(login == {"sddm": False, "plasmalogin": True},
      f"B292 metadata: the page of Plasma Login only when this computer starts Plasma Login ({login})")

plugins = TMP / "plugins"
plugins.mkdir()
for name in ("kcm_fonts", "kcm_kscreen", "kcm_broken", "kcm_mobile_power"):
    (plugins / f"{name}.so").write_bytes(b"\0")
desktop = TMP / "applications"
desktop.mkdir()
(desktop / "kcm_proxy.desktop").write_text("[Desktop Entry]\nType=Application\nName=Proxy\nName[nl]=Proxy-server\n"
                                           "Comment=Configure proxies\nIcon=preferences-system-network-proxy\n"
                                           "X-KDE-System-Settings-Parent-Category=networksettings\n"
                                           "[Desktop Action other]\nName=Not this one\n")
(desktop / "kcm_fonts.desktop").write_text("[Desktop Entry]\nType=Application\nName=Fonts from desktop file\n")
(desktop / "kcm_mobile_power.desktop").write_text("[Desktop Entry]\nType=Application\nName=Energy\n")   # no FormFactors here
fake = {"kcm_fonts": meta, "kcm_mobile_power": phone,
        "kcm_kscreen": {"KPlugin": {"Name": "Display Configuration", "Name[nl]": "Beeldscherm"},
                        "X-KDE-System-Settings-Parent-Category": "display"}}


def fake_metadata(path: str) -> dict:
    stem = Path(path).stem
    if stem == "kcm_broken":
        raise ValueError("not a plugin")
    return fake[stem]


mods = km.installed_modules("nl", "wayland", dirs=[str(plugins)], desktop_dir=str(desktop), metadata=fake_metadata)
by_id = {x.id: x for x in mods}
check(set(by_id) == {"kcm_fonts", "kcm_kscreen", "kcm_proxy"}, f"reading: plugins and desktop files ({sorted(by_id)})")
check(by_id["kcm_fonts"].name == "Lettertypen", "reading: a plugin wins from a desktop file with the same id")
check(by_id["kcm_proxy"].name == "Proxy-server" and by_id["kcm_proxy"].group == "network",
      "reading: a desktop file gives name, group (and not the name of an action)")
check(by_id["kcm_kscreen"].page == "scherm", "reading: Display knows its BugOS page")
check([x.group for x in mods] == sorted((x.group for x in mods), key=km.GROUP_KEYS.index),
      "reading: sorted in the order of the groups")
# QPluginLoader really reads metadata from a file (here: a file that is no plugin at all: an empty answer, no crash).
check(km.plugin_metadata(str(plugins / "kcm_broken.so")) == {}, "reading: a file that is no plugin gives nothing")

# ---------------------------------------------------------------- opening a module ---
bin_dir = TMP / "bin"
bin_dir.mkdir()
log = TMP / "started.log"


def stand_in(name: str) -> Path:
    p = bin_dir / name
    p.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\n')
    p.chmod(0o755)
    return p


started: list[tuple] = []
_real_start = km.start
km.start = lambda *cmd: (started.append(cmd), True)[1]
_path = os.environ["PATH"]
try:
    os.environ["PATH"] = str(bin_dir)
    stand_in("kcmshell6")
    check(km.open_module("kcm_fonts") and started[-1] == ("kcmshell6", "kcm_fonts"), "open: with kcmshell6")
    (bin_dir / "kcmshell6").unlink()
    kde_app = stand_in("kde-systemsettings")
    km.KDE_SYSTEMSETTINGS = str(kde_app)
    check(km.open_module("kcm_fonts") and started[-1] == (str(kde_app), "kcm_fonts"),
          "open: without kcmshell6, KDE's own app (moved aside)")
    km.KDE_SYSTEMSETTINGS = str(TMP / "missing")
    wrapper_link = bin_dir / "systemsettings"
    km.WRAPPER = str(TMP / "wrapper")
    Path(km.WRAPPER).write_text("#!/bin/sh\n")
    Path(km.WRAPPER).chmod(0o755)
    wrapper_link.symlink_to(km.WRAPPER)
    before = len(started)
    check(not km.open_module("kcm_fonts") and len(started) == before,
          "open: never through the BugOS wrapper (that would go round in circles)")
    wrapper_link.unlink()
    stand_in("systemsettings")
    check(km.open_module("kcm_fonts") and started[-1] == ("systemsettings", "kcm_fonts"),
          "open: a real systemsettings (no wrapper installed) still works")
finally:
    os.environ["PATH"] = _path
    km.start = _real_start
check(km.module_argument(["--kde-module", "kcm_x"]) == "kcm_x" and km.module_argument(["--kde-module=kcm_y"]) == "kcm_y"
      and km.module_argument(["wifi"]) == "", "arguments: --kde-module")

# ---------------------------------------------------------------- the page ---
loader = importlib.machinery.SourceFileLoader("instellingen", str(ROOT / "system_files" / "usr" / "bin" /
                                                                  "bugos-settings"))
spec = importlib.util.spec_from_loader("instellingen", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["instellingen"] = mod
loader.exec_module(mod)
from PySide6.QtCore import QThreadPool

app = mod.maak_app("bugos-settings", "bugos-settings", ["test"])
window = mod.Instellingen("geavanceerd")
app.processEvents()
page = window.paginas["geavanceerd"]
check(window.huidige() == "geavanceerd" and window.open_blad() is page,
      "page: 'bugos-settings geavanceerd' opens Updates and system > Advanced")
check(window.nav.delen("systeem")[-1] == "geavanceerd" and "nearby" not in window.nav.delen("systeem")
      and window.nav.sleutel(window.nav.currentRow()) == "geavanceerd",
      "page: Advanced is the last sub-page of Updates and system in the sidebar")
names = page.visible_names()
check(len(names) == len(km.SAMPLE), f"page: every module has a row ({len(names)} of {len(km.SAMPLE)})")
check(list(page.groups) == [k for k in km.GROUP_KEYS if any(x.group == k for x in page.modules)],
      "page: one card per group, in the order of the groups")
row = {r.property("kde_module"): r for r, _g, _s in page.rows}
check("BugOS" in row["kcm_kscreen"].uitleg.text() and "Scherm" in row["kcm_kscreen"].uitleg.text(),
      f"page: Display says it is in BugOS ({row['kcm_kscreen'].uitleg.text()!r})")
check("stijl van BugOS" in row["kcm_style"].uitleg.text(), "page: Application Style warns it changes the BugOS style")
check(page.groups["other"][0].isVisibleTo(page) if "other" in page.groups else False,
      "page: an unknown module lands in 'Other'")

page.search.setText("letter")
app.processEvents()
check(page.visible_names() == ["Lettertypen"], f"search: 'letter' finds Fonts ({page.visible_names()})")
check(not page.groups["windows"][0].isVisibleTo(page) and page.groups["look"][0].isVisibleTo(page),
      "search: a group without hits is hidden")
page.search.setText("vensterregels")
app.processEvents()
check(page.visible_names() == ["Vensterregels"], "search: by name in Dutch")
page.search.setText("kcm_proxy")
app.processEvents()
check(page.visible_names() == ["Proxy"], "search: by module id")
page.search.setText("xyzzy")
app.processEvents()
check(page.visible_names() == [] and page.nothing.isVisibleTo(page), "search: nothing found says so")
page.search.setText("")
app.processEvents()
check(len(page.visible_names()) == len(km.SAMPLE) and not page.nothing.isVisibleTo(page), "search: empty shows all again")

row["kcm_kscreen"].geklikt.emit()
app.processEvents()
QThreadPool.globalInstance().waitForDone(5000)
check(window.huidige() == "scherm", f"click: Display opens the BugOS Display page ({window.huidige()})")
window.ga_naar("geavanceerd")
app.processEvents()
opened: list[str] = []
_open = sys.modules["bugos_settings_advanced"].open_module
sys.modules["bugos_settings_advanced"].open_module = lambda i: (opened.append(i), True)[1]
bi.VOORBEELD = False
try:
    row["kcm_fonts"].geklikt.emit()
finally:
    bi.VOORBEELD = True
    sys.modules["bugos_settings_advanced"].open_module = _open
check(opened == ["kcm_fonts"] and window.huidige() == "geavanceerd", "click: Fonts opens on its own, Settings stays")

window.ga_naar("over")
app.processEvents()
from bugos_ui import Rij

advanced_row = next(r for r in window.paginas["over"].findChildren(Rij) if r.titel.text() == "Geavanceerde instellingen")
advanced_row.geklikt.emit()
app.processEvents()
check(window.huidige() == "geavanceerd", "About this computer: 'Advanced settings' opens the Advanced tab")
window.zoekveld.setText("lettertypen")
app.processEvents()
found = [r.titel.text() for r in window.paginas["start"].zoek_kaart.findChildren(Rij)]
check("Geavanceerd" in found, f"search in Settings: 'lettertypen' finds Advanced ({found})")
window.zoekveld.setText("")

# ---------------------------------------------------------------- bugos-settings --kde-module ---
_open_main = mod.open_module
mod.open_module = lambda i: (opened.append("main:" + i), True)[1]
try:
    check(mod.kde_module_args(["--kde-module", "kcm_kscreen"]) == ["scherm"], "--kde-module: Display -> Display page")
    check(mod.kde_module_args(["--kde-module", "kcm_fonts"]) is None and opened[-1] == "main:kcm_fonts",
          "--kde-module: Fonts opens on its own, no Settings window")
    mod.open_module = lambda i: False
    check(mod.kde_module_args(["--kde-module", "kcm_fonts"]) == ["geavanceerd"],
          "--kde-module: cannot open it -> the Advanced tab instead")
    check(mod.kde_module_args(["wifi"]) == ["wifi"], "no --kde-module: arguments stay as they are")
finally:
    mod.open_module = _open_main

# ---------------------------------------------------------------- the wrapper script ---
WRAPPER = ROOT / "system_files" / "usr" / "libexec" / "bugos-systemsettings"
check(os.access(WRAPPER, os.X_OK), "wrapper: executable")
log.unlink(missing_ok=True)
settings_bin = stand_in("bugos-settings")
kde_bin = stand_in("kde-systemsettings")


def wrapper(*args: str, settings: Path = settings_bin) -> str:
    log.unlink(missing_ok=True)
    subprocess.run([str(WRAPPER), *args], check=False, timeout=10,
                   env=dict(os.environ, BUGOS_SETTINGS_BIN=str(settings), BUGOS_KDE_SYSTEMSETTINGS=str(kde_bin)))
    return log.read_text().strip() if log.exists() else ""


check(wrapper() == "bugos-settings geavanceerd", "wrapper: 'systemsettings' -> the Advanced tab")
check(wrapper("kcm_kscreen") == "bugos-settings --kde-module kcm_kscreen", "wrapper: a module goes to bugos-settings")
check(wrapper("--args", "x", "kcm_mouse") == "bugos-settings --kde-module kcm_mouse",
      "wrapper: --args and its value are not the module")
check(wrapper("--list") == "kde-systemsettings --list", "wrapper: --list goes to KDE's app")
check(wrapper("kcm_fonts", settings=TMP / "none") == "kde-systemsettings kcm_fonts",
      "wrapper: without BugOS Settings, KDE's own app with the same arguments")

# ---------------------------------------------------------------- the build script ---
style = (ROOT / "build_files" / "style.sh").read_text()
check("mv /usr/bin/systemsettings /usr/libexec/kde-systemsettings" in style
      and "ln -s /usr/libexec/bugos-systemsettings /usr/bin/systemsettings" in style
      and "[ ! -L /usr/bin/systemsettings ]" in style, "build: style.sh puts the wrapper in place, only once")
base = (PY / "bugos_base.py").read_text()
check('start("systemsettings"' not in base and "open_module" in base,
      "kde_instelling: opens a module on its own (no whole KDE app)")
shutil.rmtree(TMP, ignore_errors=True)

print()
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
