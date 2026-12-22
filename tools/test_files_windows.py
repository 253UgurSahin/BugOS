#!/usr/bin/env python3
"""Files for someone coming from Windows: App data in the home folder, and Windows paths in the address bar.

Everything happens in a temporary home folder; your own files are not touched and nothing goes over the network.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_files_windows.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))

TMP = Path(tempfile.mkdtemp(prefix="bugos-files-windows-test-"))
USERS = TMP / "Users-test"
HOME = USERS / "bugie"
os.environ["HOME"] = str(HOME)
os.environ["XDG_CONFIG_HOME"] = str(HOME / ".config")
os.environ["XDG_DATA_HOME"] = str(HOME / ".local" / "share")
os.environ["XDG_CACHE_HOME"] = str(HOME / ".cache")
os.environ["BUGOS_LSBLK"] = ""          # no real drives in the test
os.environ["LC_ALL"] = "en_US.UTF-8"    # the test reads the English texts
os.environ["LANGUAGE"] = "en"
CONFIG, DATA, CACHE = HOME / ".config", HOME / ".local" / "share", HOME / ".cache"
FLATPAK = HOME / ".var" / "app"
for folder in (CONFIG / "discord", CONFIG / "autostart", DATA / "Steam", CACHE / "mesa", FLATPAK / "org.example.App",
               HOME / "Desktop", HOME / "Documenten" / "Werk", HOME / "Downloads", HOME / "Pictures",
               HOME / "Music", HOME / "Videos", USERS / "anna"):
    folder.mkdir(parents=True)
(HOME / "notes.txt").write_text("hello")
# Documents in the language of the user (user-dirs.dirs): C:\Users\<you>\Documents must find it there.
(CONFIG / "user-dirs.dirs").write_text('XDG_DOCUMENTS_DIR="$HOME/Documenten"\n', encoding="utf-8")
PROGRAMS = TMP / "flatpak" / "app"
(PROGRAMS / "org.example.Game").mkdir(parents=True)

lader = importlib.machinery.SourceFileLoader("bestanden", str(ROOT / "system_files" / "usr" / "bin" / "bugos-files"))
spec = importlib.util.spec_from_loader("bestanden", lader)
b = importlib.util.module_from_spec(spec)
sys.modules["bestanden"] = b
lader.exec_module(b)
import bugos_files_drive as drv  # noqa: E402
import bugos_files_appdata as ad  # noqa: E402
import bugos_files_windows_paths as wp  # noqa: E402
import bugos_files_navigeren as nav  # noqa: E402
import bugos_files_programs as progs  # noqa: E402

drv.USERS_DIR, drv.PROGRAMS_DIR = USERS, PROGRAMS

failures = 0


def check(condition: bool, what: str) -> None:
    global failures
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        failures += 1


# ------------------------------------------------------------------------------- Windows paths: the mapping itself
def target(text: str):
    return wp.windows_target(text)


R = Path.resolve
cases = {
    # the drive
    "C:\\": drv.DRIVE, "C:": drv.DRIVE, "c:/": drv.DRIVE, "C:\\\\": drv.DRIVE,
    "C:\\Users": R(USERS), "c:/users/": R(USERS), "C:\\USERS\\": R(USERS),
    "C:\\Users\\bugie": HOME, "C:\\Users\\BUGIE\\": HOME, "c:/users/bugie/Downloads": HOME / "Downloads",
    "C:\\Users\\bugie\\Documents\\werk": HOME / "Documenten" / "Werk",
    "C:\\Users\\bugie\\Desktop": HOME / "Desktop",
    "C:\\Users\\bugie\\AppData": ad.APPDATA,
    "C:\\Users\\bugie\\AppData\\Roaming\\discord": CONFIG / "discord",
    "C:\\Users\\bugie\\AppData\\Local": DATA, "C:\\Users\\bugie\\AppData\\Local\\Temp": CACHE,
    "C:\\Users\\anna": R(USERS) / "anna", "C:\\Users\\Public": R(USERS),
    "C:\\Program Files": progs.PROGRAMS, "C:\\Program Files (x86)\\": progs.PROGRAMS,
    "c:\\programdata": progs.PROGRAMS,
    "C:\\Windows": Path("/"), "C:\\WINDOWS\\": Path("/"),
    # variables
    "%USERPROFILE%": HOME, "%userprofile%\\": HOME, "%HOMEPATH%": HOME, "%HOMEDRIVE%%HOMEPATH%": HOME, "~": HOME,
    "%APPDATA%": CONFIG, "%AppData%\\discord": CONFIG / "discord", "%APPDATA%/discord/": CONFIG / "discord",
    "%LOCALAPPDATA%": DATA, "%LOCALAPPDATA%\\Steam": DATA / "Steam", "%TEMP%": CACHE, "%tmp%\\mesa": CACHE / "mesa",
    "%PROGRAMFILES%": progs.PROGRAMS, "%ProgramFiles(x86)%": progs.PROGRAMS, "%PROGRAMDATA%": progs.PROGRAMS,
    "%WINDIR%": Path("/"), "%SystemRoot%": Path("/"), "%PUBLIC%": R(USERS), "%SYSTEMDRIVE%": drv.DRIVE,
    "C:\\Users\\%USERNAME%\\Downloads": HOME / "Downloads",
    # shell: folders
    "shell:desktop": HOME / "Desktop", "shell:Downloads": HOME / "Downloads", "shell:documents": HOME / "Documenten",
    "shell:Personal": HOME / "Documenten", "shell:pictures": HOME / "Pictures", "shell:My Pictures": HOME / "Pictures",
    "shell:music": HOME / "Music", "shell:videos": HOME / "Videos", "shell:startup": CONFIG / "autostart",
    "shell:RecycleBinFolder": wp.TRASH, "shell:appdata": CONFIG, "shell:Local AppData": DATA,
    "shell:downloads\\": HOME / "Downloads",
    # quotes, as Copy as path in Windows writes them
    '"C:\\Users\\bugie\\Downloads"': HOME / "Downloads",
}
wrong = {text: target(text) for text, want in cases.items() if target(text) != want}
check(not wrong, f"Windows paths: {len(cases)} paths lead to the right place, any case, \\ or /, with or without a "
                 f"trailing \\ ({wrong})")
unknown = ["%FOO%", "%NOSUCHVAR%\\x", "shell:sendto", "shell:SendTo", "shell:nonsense", "shell:::{20D04FE0}",
           "C:\\Program Files\\org.example.Game"]
check(all(target(x) == wp.UNKNOWN for x in unknown),
      f"Windows paths: an unknown %NAME% or shell: name has no place, and Programs has no folders by name "
      f"({[(x, target(x)) for x in unknown]})")
ordinary = ["/usr/share", "Documents", "~/Downloads", "D:\\Games", "notes.txt", "file:///tmp", "C", "50%", "a%b"]
check(all(target(x) is None for x in ordinary),
      f"Windows paths: anything else is no Windows path and works as before ({[(x, target(x)) for x in ordinary]})")
drv.PROGRAMS_DIR, real_apps = TMP / "no-flatpak", progs.SYSTEM_APPS_DIR
progs.SYSTEM_APPS_DIR = TMP / "no-applications"
check(target("C:\\Program Files") == wp.UNKNOWN and target("%PROGRAMFILES%") == wp.UNKNOWN,
      "Windows paths: without Programs on the System drive, Program Files has no place")
drv.PROGRAMS_DIR, progs.SYSTEM_APPS_DIR = PROGRAMS, real_apps

# ------------------------------------------------------------------------------- App data: the folders
names = [(f.key, f.name, f.path) for f in ad.appdata_folders()]
check(names == [("cache", "Cache", R(CACHE)), ("data", "Data", R(DATA)), ("flatpak", "Flatpak apps", R(FLATPAK)),
                ("settings", "Settings", R(CONFIG))],
      f"App data: Settings, Data, Cache and Flatpak apps, each the real folder, by name ({names})")
shutil.rmtree(HOME / ".var")
check([f.key for f in ad.appdata_folders()] == ["cache", "data", "settings"],
      "App data: without ~/.var/app there is no Flatpak apps folder")
FLATPAK.mkdir(parents=True)
check(ad.appdata_parent(CONFIG) == ad.APPDATA and ad.appdata_parent(CONFIG / "discord") is None
      and ad.appdata_parent(HOME) is None, "App data: Up from the top of Settings is App data, nowhere else")

# ------------------------------------------------------------------------------- the window
from PySide6.QtCore import QModelIndex, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

app = QApplication.instance() or b.maak_app("bugos-files", "bugos-files", ["test"])
venster = b.Bestanden(HOME)
venster.resize(1400, 800)
venster.show()


def settle(n: int = 40) -> None:
    for _ in range(n):
        app.processEvents()


def wait_loaded() -> None:
    for _ in range(200):
        settle(5)
        if venster.sorteer.rowCount(venster.lijst.rootIndex()) > 1:
            break
    settle(20)


def rows() -> list[tuple[str, str]]:
    m, root = venster.weergave().model(), venster.weergave().rootIndex()
    return [(m.index(i, 0, root).data(), m.index(i, 0, root).data(b.PAD_ROL)) for i in range(m.rowCount(root))]


def row_of(name: str) -> QModelIndex:
    m, root = venster.weergave().model(), venster.weergave().rootIndex()
    return next(m.index(i, 0, root) for i in range(m.rowCount(root)) if m.index(i, 0, root).data() == name)


def crumbs() -> list[str]:
    return [w.accessibleName() for w in (venster.pad_lay.itemAt(i).widget() for i in range(venster.pad_lay.count()))
            if isinstance(w, QPushButton)]


def beta_visible() -> bool:
    ws = [venster.pad_lay.itemAt(i).widget() for i in range(venster.pad_lay.count())]
    return any(isinstance(w, QLabel) and w.objectName() == "beta" and w.isVisible() for w in ws)


def type_path(text: str) -> None:
    venster.start_path_edit()
    venster.pad_invoer.setText(text)
    venster.finish_path_edit()
    settle(30)


wait_loaded()
listing = rows()
named = [n for n, _p in listing]
check(("App data", str(ad.APPDATA)) in listing and ".config" not in named,
      f"Home: App data is in the home folder, with hidden files off ({named})")
check(named == ["App data", "Desktop", "Documenten", "Downloads", "Music", "Pictures", "Videos", "notes.txt"],
      f"Home: App data is sorted with the folders, by name, before the files ({named})")
venster.wissel_verborgen()
settle(60)
named_hidden = [n for n, _p in rows()]
venster.wissel_verborgen()
settle(60)
check("App data" in named_hidden and ".config" in named_hidden,
      f"Home: App data stays with hidden files on, next to the real folders ({named_hidden})")
venster.ga_naar(HOME / "Downloads")
settle(40)
check("App data" not in [n for n, _p in rows()], "Home: App data is only in the home folder itself")
venster.ga_naar(HOME)
wait_loaded()

# What App data is in the model: a folder to open, never a file on disk.
idx = row_of("App data")
proxy_idx = venster.sorteer.mapToSource(idx)
check(venster.model.isDir(proxy_idx) and not (venster.model.flags(proxy_idx) & Qt.ItemFlag.ItemIsDragEnabled)
      and not (venster.model.flags(proxy_idx) & Qt.ItemFlag.ItemIsEditable)
      and venster.sorteer.index(idx.row(), 2, idx.parent()).data() == "File folder"
      and idx.data(Qt.ItemDataRole.AccessibleTextRole) == "App data",
      "Home: App data is a folder you can choose and open, not drag or rename; a screen reader hears its name")
venster.lijst.setCurrentIndex(idx)
settle(5)
check(venster.gekozen() == [], "Home: App data chosen gives nothing to copy, cut, rename or delete")
asked: list = []
real_ask = venster.vraag_tekst
venster.vraag_tekst = lambda *a, **k: asked.append(a)
QApplication.clipboard().clear()
venster.weggooien()
venster.hernoem()
venster.kopieer()
settle(5)
venster.vraag_tekst = real_ask
check(CONFIG.is_dir() and DATA.is_dir() and not asked
      and not (QApplication.clipboard().mimeData() and QApplication.clipboard().mimeData().hasUrls()),
      "Home: Delete, Rename and Copy do nothing with App data chosen")
menu = venster.maak_menu(venster.lijst.visualRect(idx).center())
check([a.text() for a in menu.actions() if a.text()] == ["Open"],
      f"Home: right-click on App data offers Open ({[a.text() for a in menu.actions() if a.text()]})")

# Open App data: its own level, like System drive.
venster.openen(idx)
settle(30)
level = rows()
check(venster.in_drive and ad.is_appdata(venster.drive_level) and venster.lijst.model() is venster.drive_model
      and level == [("Cache", str(R(CACHE))), ("Data", str(R(DATA))), ("Flatpak apps", str(R(FLATPAK))),
                    ("Settings", str(R(CONFIG)))],
      f"App data: opens with Cache, Data, Flatpak apps and Settings ({level})")
check(crumbs() == ["Home", "App data"] and venster.windowTitle() == "App data" and beta_visible()
      and venster.zijbalk.selectedItems() and venster.zijbalk.selectedItems()[0].data(Qt.ItemDataRole.UserRole)
      == "plek:thuis",
      f"App data: the path reads Home / App data, with Beta; Home is lit in the sidebar ({crumbs()})")
menu = venster.maak_menu(venster.lijst.visualRect(venster.drive_model.index(3, 0)).center())
texts = [a.text() for a in menu.actions() if a.text()]
check("Open" in texts and "Delete" not in texts and "Rename" not in texts,
      f"App data: right-click on Settings has Open, no Delete or Rename ({texts})")
venster.lijst.setCurrentIndex(venster.drive_model.index(3, 0))
venster.openen(venster.drive_model.index(3, 0))
settle(30)
check(venster.huidig == R(CONFIG) and crumbs() == ["Home", "App data", "Settings"]
      and venster.windowTitle() == "Settings" and not beta_visible(),
      f"App data: Settings is ~/.config, the path reads Home / App data / Settings ({crumbs()})")
venster.ga_naar(CONFIG / "discord")
settle(30)
check(crumbs() == ["Home", "App data", "Settings", "discord"],
      f"App data: ~/.config/discord reads Home / App data / Settings / discord ({crumbs()})")
check([n for n, _p in nav.kruimel_delen(CONFIG / "discord", None)] == ["Home", ".config", "discord"],
      "App data: the file chooser keeps the real names")
venster.omhoog()
up1 = venster.huidig
venster.omhoog()
up2 = venster.in_drive and ad.is_appdata(venster.drive_level)
venster.omhoog()
check(up1 == CONFIG and up2 and venster.huidig == HOME and not venster.in_drive,
      f"App data: Up goes discord > Settings > App data > Home ({up1}, {up2}, {venster.huidig})")
venster.terug()
back = venster.in_drive and ad.is_appdata(venster.drive_level)
venster.terug()
check(back and venster.huidig == CONFIG, "App data: Back crosses the level")
venster.vooruit()
venster.zijbalk_klik(next(venster.zijbalk.item(i) for i in range(venster.zijbalk.count())
                          if venster.zijbalk.item(i).data(Qt.ItemDataRole.UserRole) == "systeem"))
settle(20)
on_drive = venster.in_drive and drv.is_drive(venster.drive_level)
venster.terug()
check(on_drive and ad.is_appdata(venster.drive_level) and venster.in_drive,
      "App data: System drive from App data is a step of its own in the history")
shutil.rmtree(HOME / ".var")
venster.ververs()
settle(10)
check([n for n, _p in rows()] == ["Cache", "Data", "Settings"] and venster.melding.isHidden(),
      "App data: without Flatpak apps the folder is left out, with no message")
FLATPAK.mkdir(parents=True)
# The views draw it as a folder: the list and the columns too.
venster.ga_naar(HOME)
wait_loaded()
for view in ("details", "kolommen", "tegels"):
    venster.zet_weergave(view)
    settle(30)
    venster.weergave().setCurrentIndex(row_of("App data"))
    settle(30)
check(venster.huidig == HOME and venster.weergave() is venster.lijst,
      "App data: the list, the columns and the tiles show and choose it")

# ------------------------------------------------------------------------------- Windows paths in the address bar
bar = [
    ("C:\\", lambda: venster.in_drive and drv.is_drive(venster.drive_level) and crumbs() == ["System drive"]),
    ("c:", lambda: venster.in_drive and drv.is_drive(venster.drive_level)),
    ("C:\\Users", lambda: venster.huidig == R(USERS) and crumbs() == ["System drive", "Users"]),
    ("C:\\Users\\bugie\\", lambda: venster.huidig == HOME and crumbs() == ["Home"]),
    ("C:\\Program Files", lambda: venster.in_drive and venster.drive_level == progs.PROGRAMS
     and crumbs() == ["System drive", "Programs"]),
    ("%ProgramFiles%", lambda: venster.in_drive and venster.drive_level == progs.PROGRAMS),
    ("C:\\Windows", lambda: venster.huidig == Path("/") and crumbs() == ["System drive", "System"]),
    ("%APPDATA%", lambda: venster.huidig == R(CONFIG) and crumbs() == ["Home", "App data", "Settings"]),
    ("%appdata%\\discord", lambda: crumbs() == ["Home", "App data", "Settings", "discord"]),
    ("%LOCALAPPDATA%", lambda: venster.huidig == R(DATA) and crumbs() == ["Home", "App data", "Data"]),
    ("%TEMP%", lambda: venster.huidig == R(CACHE) and crumbs() == ["Home", "App data", "Cache"]),
    ("%USERPROFILE%\\AppData", lambda: venster.in_drive and ad.is_appdata(venster.drive_level)),
    ("shell:downloads", lambda: venster.huidig == HOME / "Downloads"),
    ("shell:startup", lambda: venster.huidig == CONFIG / "autostart"),
    ("shell:RecycleBinFolder", lambda: venster.in_prullenbak),
    ("~", lambda: venster.huidig == HOME),
]
bad = []
for text, ok in bar:
    venster.ga_naar(HOME / "Downloads")
    settle(10)
    type_path(text)
    if not (ok() and venster.pad_invoer.isHidden()):
        bad.append((text, str(venster.huidig), crumbs()))
check(not bad, f"Address bar: {len(bar)} Windows paths go to the right place ({bad})")
type_path("C:\\Program Files")
venster.omhoog()
settle(10)
up_programs = venster.in_drive and drv.is_drive(venster.drive_level)
type_path("%APPDATA%\\discord")
venster.omhoog()
venster.omhoog()
check(up_programs and venster.in_drive and ad.is_appdata(venster.drive_level),
      "Address bar: Up from Program Files goes to System drive, from %APPDATA%\\discord through Settings to App data")
venster.ga_naar(HOME / "Downloads")
settle(10)
type_path(str(HOME / "Desktop"))
check(venster.huidig == HOME / "Desktop", "Address bar: an ordinary path works as before")
messages = []
for text in ("%FOO%", "shell:sendto", "C:\\Users\\bugie\\NoSuchFolder", str(HOME / "nothing-here")):
    venster.ga_naar(HOME / "Downloads")
    settle(10)
    type_path(text)
    messages.append((venster.melding.tekst.text(), venster.pad_invoer.isVisible(), venster.huidig == HOME / "Downloads"))
check(all(m == (f"'{x}' does not exist. Check how it is typed.", True, True) for m, x in
          zip(messages, ("%FOO%", "shell:sendto", "C:\\Users\\bugie\\NoSuchFolder", str(HOME / "nothing-here")))),
      f"Address bar: an unknown name says it does not exist, the same as a folder that is not there ({messages})")
venster.cancel_path_edit()

# ------------------------------------------------------------------------------- the command line
check(b.start_pad(["C:\\Users"]) == (R(USERS), None) and b.start_pad(["%APPDATA%\\discord"]) == (CONFIG / "discord", None)
      and b.start_pad([str(HOME / "notes.txt")]) == (HOME, HOME / "notes.txt"),
      "Command line: bugos-files 'C:\\Users' and '%APPDATA%\\discord' open those folders, a file still opens its folder")
# B100: a downloaded folder can have %20 in its name, twice: that is not a %VARIABLE%. The folder that is there wins, also by
# its name alone, in the open folder (address bar) or in the folder of the terminal.
odd = [HOME / "Downloads" / n for n in ("My%20Holiday%20Photos", "%TEMP%", "50% off %", " spaces ", '"quotes"')]
for folder in odd:
    (folder / "in it").mkdir(parents=True)
opened = {}
for folder in odd:
    venster.ga_naar(HOME)
    type_path(str(folder))
    whole = venster.huidig
    venster.ga_naar(folder.parent)
    type_path(folder.name)
    opened[folder.name] = (whole == folder, venster.huidig == (CACHE if folder.name == "%TEMP%" else folder),
                           b.start_pad([str(folder)]) == (folder, None), b.start_level([str(folder)]))
    if folder.name.startswith("My"):
        type_path("file://" + str(folder).replace("%", "%25"))
        opened["as a link"] = (venster.huidig == folder, True, True, None)
        folder.rename(HOME / "My Holiday Photos")
        type_path("file://" + str(HOME) + "/My%20Holiday%20Photos")
        opened["a link with two spaces"] = (venster.huidig == HOME / "My Holiday Photos", True, True, None)
        (HOME / "My Holiday Photos").rename(folder)
check(all(v == (True, True, True, None) for v in opened.values()),
      f"B100: a folder with two percent signs, spaces or quotes in its name opens by its path and by its name ({opened})")
venster.ga_naar(HOME)
type_path("~/Downloads/My%20Holiday%20Photos/in it")
in_home = venster.huidig
was = os.getcwd()
os.chdir(HOME / "Downloads")
named = b.start_pad(["My%20Holiday%20Photos"])
os.chdir(was)
type_path(str(HOME / "Downloads" / "Not%20There%20"))
check(in_home == odd[0] / "in it" and named == (odd[0], None) and venster.huidig == in_home
      and "does not exist" in venster.melding.tekst.text(),
      f"B100: ... with ~, in a terminal, and one that is not there still says so ({in_home}, {named})")
venster.cancel_path_edit()
for folder in odd:
    shutil.rmtree(folder)
venster.ga_naar(HOME)
check(b.start_level(["C:\\"]) == drv.DRIVE and b.start_level(["%USERPROFILE%\\AppData"]) == ad.APPDATA
      and b.start_level(["shell:RecycleBinFolder"]) == wp.TRASH and b.start_level([str(HOME)]) is None
      and b.start_level(["C:\\Program Files"]) == progs.PROGRAMS
      and b.start_pad(["C:\\"]) == (None, None),
      "Command line: C:\\, AppData, Program Files and the recycle bin open the System drive, App data, Programs and the trash")

venster.close()
shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not failures else f"{failures} failure(s).")
sys.exit(1 if failures else 0)
