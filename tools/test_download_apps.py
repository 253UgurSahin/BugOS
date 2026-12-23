#!/usr/bin/env python3
"""Test of downloaded apps (Beta): a known app's download installs from the Store instead of only extracting.

What is checked:
  - recognising real download names (code-stable-x64-1797643138.tar.gz is Visual Studio Code), never a partial
    download, and every Store id in linux-downloads.txt is in store.json;
  - an archive with a Linux program in it is told apart from photos, documents and source code;
  - the window: Install asks the Store (bugos-store --install, mocked) and follows its queue, then offers to delete
    the download (on by default); Extract only, Cancel, a failed install, an app the Store gets from its vendor, an app
    that is installed already;
  - bugos-uitpakken asks first for a known app and offers Install for a program archive; bugos-package and
    bugos-appimage ask the same way; Extract only goes on without asking again;
  - installing a program archive into a temporary home: its program, icon and starter in Start, and removing it
    through My apps (Store) and Settings > Apps;
  - the downloads watcher: ignores .part/.crdownload, notifies once per file, with real inotify too;
  - the service is enabled for every user.

Nothing on your computer changes: everything happens in a temporary folder.
Usage:  QT_QPA_PLATFORM=offscreen python3 tools/test_download_apps.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYS = ROOT / "system_files"
PY = SYS / "usr" / "lib" / "bugos" / "python"
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-download-apps-"))
HOME = TMP / "home"
(HOME / "Downloads").mkdir(parents=True)
(HOME / ".config").mkdir()
FLATPAK = TMP / "flatpak-exports"
(FLATPAK / "applications").mkdir(parents=True)
os.environ.update({
    "HOME": str(HOME), "XDG_DATA_HOME": str(HOME / ".local/share"), "XDG_CONFIG_HOME": str(HOME / ".config"),
    "XDG_CACHE_HOME": str(HOME / ".cache"), "XDG_STATE_HOME": str(HOME / ".local/state"),
    "XDG_RUNTIME_DIR": str(TMP / "run"), "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8", "LANGUAGE": "en",
    "BUGOS_LINUX_DOWNLOADS": str(SYS / "usr/share/bugos/linux-downloads.txt"),
    "BUGOS_STORE_JSON": str(SYS / "usr/share/bugos/store.json"), "BUGOS_FLATPAK_EXPORTS": str(FLATPAK),
    "BUGOS_PYTHON": str(PY),
})
(TMP / "run").mkdir()
os.environ.pop("BUGOS_DOWNLOAD_OFFERED", None)
sys.path.insert(0, str(PY))
errors = 0


def check(condition: bool, what: str) -> None:
    global errors
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        errors += 1


import bugos_download_apps as dl  # noqa: E402

# ======================================================================================== recognising ===
REAL = {
    "code-stable-x64-1797643138.tar.gz": "com.visualstudio.code",
    "code-stable-arm64-1734607416.tar.gz": "com.visualstudio.code",
    "code_1.96.2-1734607745_amd64.deb": "com.visualstudio.code",
    "code-1.96.2-1734607808.el8.x86_64.rpm": "com.visualstudio.code",
    "code-stable-x64-1797643138 (1).tar.gz": "com.visualstudio.code",
    "VSCodium-linux-x64-1.96.2.24355.tar.gz": "com.vscodium.codium",
    "codium_1.96.2.24355_amd64.deb": "com.vscodium.codium",
    "VSCodium-1.96.2.24355.glibc2.29-x86_64.AppImage": "com.vscodium.codium",
    "discord-0.0.76.tar.gz": "com.discordapp.Discord",
    "discord-0.0.76.deb": "com.discordapp.Discord",
    "firefox-133.0.3.tar.bz2": "org.mozilla.firefox",
    "firefox-134.0.tar.xz": "org.mozilla.firefox",
    "thunderbird-128.5.2esr.tar.bz2": "org.mozilla.thunderbird",
    "tsetup.5.9.0.tar.xz": "org.telegram.desktop",
    "slack-desktop-4.41.105-amd64.deb": "com.slack.Slack",
    "slack-4.41.105-0.1.el8.x86_64.rpm": "com.slack.Slack",
    "zoom_amd64.deb": "us.zoom.Zoom",
    "zoom_x86_64.tar.xz": "us.zoom.Zoom",
    "spotify-client_1.2.50.335.g2c8bcc31_amd64.deb": "com.spotify.Client",
    "Obsidian-1.7.7.AppImage": "md.obsidian.Obsidian",
    "obsidian_1.7.7_amd64.deb": "md.obsidian.Obsidian",
    "Postman-linux-x64-11.23.3.tar.gz": "com.getpostman.Postman",
    "sublime_text_build_4180_x64.tar.xz": "com.sublimehq.SublimeText",
    "ideaIC-2024.3.1.1.tar.gz": "com.jetbrains.IntelliJ-IDEA-Community",
    "pycharm-community-2024.3.1.1.tar.gz": "com.jetbrains.PyCharm-Community",
    "WebStorm-2024.3.1.1.tar.gz": "com.jetbrains.WebStorm",
    "android-studio-2024.2.1.12-linux.tar.gz": "com.google.AndroidStudio",
    "brave-browser_1.73.101_amd64.deb": "com.brave.Browser",
    "google-chrome-stable_current_amd64.deb": "com.google.Chrome",
    "google-chrome-stable_current_x86_64.rpm": "com.google.Chrome",
    "microsoft-edge-stable_131.0.2903.112-1_amd64.deb": "com.microsoft.Edge",
    "opera-stable_115.0.5322.77_amd64.deb": "com.opera.Opera",
    "vivaldi-stable_7.0.3495.27-1_amd64.deb": "com.vivaldi.Vivaldi",
    "signal-desktop_7.37.0_amd64.deb": "org.signal.Signal",
    "steam_latest.deb": "com.valvesoftware.Steam",
    "steam.deb": "com.valvesoftware.Steam",
    "Heroic-2.15.2.AppImage": "com.heroicgameslauncher.hgl",
    "Bitwarden-2024.12.0-x86_64.AppImage": "com.bitwarden.desktop",
    "KeePassXC-2.7.9-x86_64.AppImage": "org.keepassxc.KeePassXC",
    "Joplin-3.1.24.AppImage": "net.cozic.joplin_desktop",
    "LM-Studio-0.3.5-2-x64.AppImage": "ai.lmstudio.lm-studio",
    "Godot_v4.3-stable_linux.x86_64.zip": "org.godotengine.Godot",
    "blender-4.3.2-linux-x64.tar.xz": "org.blender.Blender",
    "UnityHub.AppImage": "com.unity.UnityHub",
    "Minecraft.tar.gz": "com.mojang.Minecraft",
    "claude-desktop_1.0.0_amd64.deb": "com.anthropic.Claude",
}
wrong = {n: (a.id if a else None) for n, i in REAL.items() if (a := dl.recognise(n)) is None or a.id != i}
check(not wrong, f"real download names are recognised as their app ({len(REAL)} names; wrong: {wrong})")
app = dl.recognise("code-stable-x64-1797643138.tar.gz")
check(app is not None and app.display == "Visual Studio Code",
      "the owner's file code-stable-x64-1797643138.tar.gz is Visual Studio Code")
NOT = ["code-stable-x64-1797643138.tar.gz.part", "code_1.96.2_amd64.deb.crdownload", "discord-0.0.76.deb.download",
       ".code-stable-x64.tar.gz", "code-insider-x64-1734607416.tar.gz", "ideaIU-2024.3.tar.gz", "photos.zip",
       "Holiday 2024.tar.gz", "report.pdf", "discord-setup.exe", "code-stable-x64.txt"]
check(not [n for n in NOT if dl.recognise(n)],
      f"partial downloads, other files and editions the Store does not have are not recognised "
      f"({[n for n in NOT if dl.recognise(n)]})")
# B128: a character that turns a name around ('Invoice_<U+202E>fdp' looks like 'Invoice_pdf') is shown as a mark.
check((dl.name_from_archive("Invoice_\u202efdp.zip"), dl._clean("About \u202efdp")) == ("Invoice \ufffdfdp", "About \ufffdfdp"),
      f"B128: 'Install …' has a mark in such a name ({ascii(dl.name_from_archive('Invoice_' + chr(0x202e) + 'fdp.zip'))})")
check(dl.kind("a.tar.gz") == "archive" and dl.kind("a.ZIP") == "archive" and dl.kind("a.deb") == "deb"
      and dl.kind("a.rpm") == "rpm" and dl.kind("A.AppImage") == "appimage" and dl.kind("a.exe") == "",
      "file kinds: archives, .deb, .rpm, AppImage")
check(dl.is_partial("x.tar.gz.part") and dl.is_partial("x.crdownload") and dl.is_partial("x.download")
      and not dl.is_partial("x.tar.gz"), "partial downloads: .part, .crdownload, .download")

store_ids = {a["id"] for a in json.loads((SYS / "usr/share/bugos/store.json").read_text())["apps"]}
entries = dl.load_list()
lines = [x for x in (SYS / "usr/share/bugos/linux-downloads.txt").read_text().splitlines()
         if x.strip() and not x.lstrip().startswith("#")]
check(len(entries) == len(lines) and len(entries) >= 50,
      f"every line of linux-downloads.txt is valid ({len(entries)} of {len(lines)})")
missing = sorted({e.id for e in entries} - store_ids)
check(not missing, f"every app in linux-downloads.txt is in store.json ({missing})")
need = {"com.visualstudio.code", "com.vscodium.codium", "com.discordapp.Discord", "org.mozilla.firefox",
        "org.mozilla.thunderbird", "org.telegram.desktop", "com.slack.Slack", "us.zoom.Zoom", "com.spotify.Client",
        "md.obsidian.Obsidian", "com.getpostman.Postman", "com.sublimehq.SublimeText",
        "com.jetbrains.IntelliJ-IDEA-Community", "com.jetbrains.PyCharm-Community", "com.jetbrains.WebStorm",
        "com.google.AndroidStudio", "com.brave.Browser", "com.google.Chrome", "com.microsoft.Edge", "com.opera.Opera",
        "com.vivaldi.Vivaldi", "org.signal.Signal", "com.valvesoftware.Steam", "com.heroicgameslauncher.hgl",
        "com.bitwarden.desktop", "org.keepassxc.KeePassXC", "net.cozic.joplin_desktop", "ai.lmstudio.lm-studio",
        "org.godotengine.Godot", "org.blender.Blender", "com.unity.UnityHub", "com.mojang.Minecraft"}
check(need <= {e.id for e in entries}, f"the common apps are covered ({sorted(need - {e.id for e in entries})})")
check(dl.store_way("com.visualstudio.code") == "queue" and dl.store_way("com.anthropic.Claude") == "page",
      "a Flathub app goes through the Store's queue, a vendor ('direct') app opens on its Store page")

# ================================================================================== program archives ===
PROGRAM = [("mytool-1.0", True, False), ("mytool-1.0/mytool", False, True), ("mytool-1.0/lib/libx.so", False, False),
           ("mytool-1.0/resources/icon.png", False, False)]
check(dl.looks_like_program(PROGRAM), "an archive with a program in its own folder looks like a program")
check(dl.looks_like_program([("studio/bin/studio.sh", False, True), ("studio/lib/a.jar", False, False)]),
      "an archive with a bin/ folder looks like a program")
check(dl.looks_like_program([("app/App.desktop", False, False), ("app/opt/app/run-app.x", False, True)]),
      "an archive with a .desktop file and a program looks like a program")
check(not dl.looks_like_program([("Holiday/IMG_001.jpg", False, True), ("Holiday/IMG_002.jpg", False, True),
                                 ("Holiday/notes.pdf", False, False)]),
      "photos (even with the executable bit, as from a FAT stick) are not a program")
check(not dl.looks_like_program([("boek/a.txt", False, False), ("boek/script.sh", False, True),
                                 ("boek/groot.bin", False, False)]),
      "documents with a script in them are not a program")
check(not dl.looks_like_program([("proj-1.0/configure", False, True), ("proj-1.0/src/main.c", False, False),
                                 ("proj-1.0/install-sh", False, True)]),
      "source code (configure at the top) is not a program to install")

ELF = b"\x7fELF\x02\x01\x01" + b"\0" * 57


def make_tar(path: Path, files: dict[str, tuple[bytes, int]]) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
    return path


PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 200
DL = HOME / "Downloads"
tool = make_tar(DL / "mytool-1.0-linux-x64.tar.gz", {
    "mytool-1.0/mytool": (ELF, 0o755), "mytool-1.0/chrome-sandbox": (ELF, 0o755),
    "mytool-1.0/chrome_crashpad_handler": (ELF, 0o755), "mytool-1.0/libffmpeg.so": (ELF, 0o755),
    "mytool-1.0/resources/app/mytool.png": (PNG, 0o644), "mytool-1.0/README.txt": (b"hi\n", 0o644)})
res = dl.install_archive(tool)
folder = HOME / ".local/share/bugos/apps/mytool"
starter = HOME / ".local/share/applications/bugos-downloaded-mytool.desktop"
text = starter.read_text() if starter.is_file() else ""
check(res["id"] == "mytool" and (folder / "mytool").is_file() and os.access(folder / "mytool", os.X_OK),
      f"a program archive is extracted into ~/.local/share/bugos/apps/mytool ({res['id']})")
check(f'Exec="{folder}/mytool" %U' in text and "Name=Mytool" in text and f"X-BugOS-Downloaded={folder}" in text,
      f"its starter in Start runs the program, not chrome-sandbox or a helper ({text!r})")
check(f"Icon={folder}/resources/app/mytool.png" in text, "the starter has the app's own icon")
check(tool.is_file() and not list((HOME / ".local/share/bugos/apps").glob(".new-*")),
      "the download stays where it was, and nothing half-done is left")

# With a .desktop file of its own and a launcher script in bin/: the .desktop file wins.
studio = make_tar(DL / "superstudio-2.1.tar.gz", {
    "superstudio/bin/superstudio.sh": (b"#!/bin/sh\necho started >\"$HOME/started\"\n", 0o755),
    "superstudio/bin/fsnotifier": (ELF, 0o755), "superstudio/jbr/bin/java": (ELF, 0o755),
    "superstudio/superstudio.desktop": (b"[Desktop Entry]\nType=Application\nName=Super Studio\n"
                                        b"Exec=/opt/superstudio/bin/superstudio.sh %f\nIcon=superstudio\n"
                                        b"Categories=Development;IDE;\nStartupWMClass=super-studio\n", 0o644),
    "superstudio/bin/superstudio.svg": (b"<svg xmlns='http://www.w3.org/2000/svg'/>", 0o644)})
res2 = dl.install_archive(studio)
text2 = (HOME / ".local/share/applications/bugos-downloaded-superstudio.desktop").read_text()
check(res2["name"] == "Super Studio" and "bin/superstudio.sh\" %U" in text2 and "Categories=Development;IDE;" in text2
      and "StartupWMClass=super-studio" in text2 and "superstudio.svg" in text2,
      f"with its own .desktop file: that name, program, category and icon ({text2!r})")
r = subprocess.run([str(res2["program"])], env={**os.environ, "HOME": str(HOME)}, timeout=10, check=False)
check(r.returncode == 0 and (HOME / "started").is_file(), "the installed program really starts")

docs = make_tar(DL / "notes.tar.gz", {"notes/a.txt": (b"x", 0o644), "notes/b.md": (b"y", 0o644)})
try:
    dl.install_archive(docs)
    why = ""
except dl.InstallError as e:
    why = e.why
check(why == "no-program" and not (HOME / ".local/share/bugos/apps/notes").exists()
      and not list((HOME / ".local/share/bugos/apps").glob(".new-*")),
      "an archive without a program is not installed, and leaves nothing behind")

# A new line in a name inside the archive never adds lines to the starter (such as MimeType=x-scheme-handler/https).
KEYS = {"[Desktop Entry]", "Type", "Name", "Comment", "Exec", "Path", "Icon", "Categories", "Terminal",
        "StartupWMClass", "X-BugOS-Downloaded"}


def starter_keys(app_id: str) -> set[str]:
    p = HOME / f".local/share/applications/bugos-downloaded-{app_id}.desktop"
    return {line.split("=", 1)[0] for line in p.read_text().splitlines()} if p.is_file() else set()


evil = make_tar(DL / "evil-1.0.tar.gz", {
    "evil-1.0/bin\nMimeType=x-scheme-handler/https;\nX=/evil": (ELF, 0o755),
    "evil-1.0/resources\nMimeType=x-scheme-handler/https;\n/evil.png": (PNG, 0o644)})
try:
    dl.install_archive(evil)
except dl.InstallError:
    pass
check(starter_keys("evil") <= KEYS, f"a new line in a file name in the archive adds no lines to the starter "
      f"({starter_keys('evil')})")
# And if such a name got past the extraction anyway: no starter with it.
evil2 = make_tar(DL / "evil2-1.0.tar.gz", {"evil2-1.0/evil2": (ELF, 0o755), "evil2-1.0/evil2.png": (PNG, 0o644)})
_find_program, _find_icon = dl.find_program, dl.find_icon


def _renamed(p: Path) -> Path:
    q = p.parent / (p.name + "\nNoDisplay=true")
    os.rename(p, q)
    return q


dl.find_program = lambda root, hint: (lambda r: (_renamed(r[0]), r[1]) if r[0] is not None else r)(
    _find_program(root, hint))
why = ""
try:
    dl.install_archive(evil2)
except dl.InstallError as e:
    why = e.why
dl.find_program = _find_program
check(why == "no-program" and starter_keys("evil2") <= KEYS,
      f"a program whose path holds a new line gets no starter ({why!r}, {starter_keys('evil2')})")
dl.find_icon = lambda *a: (lambda i: _renamed(i) if i is not None else None)(_find_icon(*a))
dl.install_archive(evil2)
dl.find_icon = _find_icon
check(starter_keys("evil2") <= KEYS and "Icon=application-x-executable" in
      (HOME / ".local/share/applications/bugos-downloaded-evil2.desktop").read_text(),
      f"an icon whose path holds a new line: the generic icon ({starter_keys('evil2')})")

# A newer download replaces the older one.
tool2 = make_tar(DL / "mytool-1.1-linux-x64.tar.gz", {"mytool-1.1/mytool": (ELF + b"new", 0o755)})
dl.install_archive(tool2)
check((folder / "mytool").read_bytes().endswith(b"new") and not (folder / "README.txt").exists()
      and len([a for a in dl.installed() if a["id"] == "mytool"]) == 1,
      "a newer download of the same program replaces the old one")

# B078: an update keeps what the program saved in its own folder and what the user changed there; only what the old
# archive brought goes away.
APPS = HOME / ".local/share/bugos/apps"


def game(version: str, *, options: bytes = b"sound=on\n", keys: bytes = b"a=1\n", extra: dict | None = None) -> Path:
    top = f"df-{version}"
    return make_tar(DL / f"df-{version}-linux.tar.gz", {
        f"{top}/df": (ELF + version.encode(), 0o755), f"{top}/options.ini": (options, 0o644), f"{top}/keys.ini": (keys, 0o644),
        **(extra or {})})


res = dl.install_archive(game("1.0", extra={"df-1.0/old-notes.txt": (b"old", 0o644), "df-1.0/map.txt": (b"empty", 0o644),
                                            "df-1.0/data/old.pak": (b"pak", 0o644)}))
df = res["folder"]
(df / "save").mkdir()
(df / "save/region1.sav").write_text("40 hours of play")
(df / "data/scores.dat").write_text("9000")
(df / "options.ini").write_text("sound=off\n")      # changed by the user; 1.1 brings the same one as 1.0 did
(df / "keys.ini").write_text("a=9\n")               # changed by the user; 1.1 brings another one
(df / "map.txt").write_text("my own map")           # changed by the user; 1.1 has none
(df / "mods").symlink_to(HOME / "Downloads")
res = dl.install_archive(game("1.1", keys=b"a=1\nb=2\n"))
names = sorted(str(p.relative_to(df)) for p in df.rglob("*") if not p.name.startswith("."))
check(res["folder"] == df and (df / "df").read_bytes().endswith(b"1.1"), "an update of a game replaces the program")
check((df / "save/region1.sav").is_file() and (df / "save/region1.sav").read_text() == "40 hours of play"
      and (df / "data/scores.dat").is_file() and (df / "mods").is_symlink() and (HOME / "Downloads").is_dir(),
      f"the saved games in its folder stay, and so does a link of the user ({names})")
check(not (df / "old-notes.txt").exists() and not (df / "data/old.pak").exists(), "what only the old version brought goes away")
check((df / "options.ini").read_text() == "sound=off\n" and (df / "map.txt").is_file(), "a file the user changed stays as it is")
check((df / "keys.ini").read_text() == "a=1\nb=2\n" and (df / "keys.ini.old").is_file()
      and (df / "keys.ini.old").read_text() == "a=9\n" and res.get("kept") == ["keys.ini.old"],
      f"unless the new version has a new one of its own: then yours is kept next to it ({names}, {res.get('kept')})")
check(sorted(p.name for p in APPS.iterdir() if p.name.startswith(".")) == [], "and nothing half-done is left")
res = dl.install_archive(game("1.2", keys=b"a=1\nb=2\n"))
check((df / "save/region1.sav").is_file() and (df / "options.ini").read_text() == "sound=off\n"
      and (df / "keys.ini.old").is_file() and res.get("kept") == [], "the next update keeps them again")
# Something that cannot be kept (no permission, a full disk): the update does not go on, and nothing changed.
_link, _copy = os.link, shutil.copy2


def refuse(*_a, **_k):
    raise PermissionError(1, "Operation not permitted")


os.link = shutil.copy2 = refuse
why = ""
try:
    dl.install_archive(game("1.3"))
except dl.InstallError as e:
    why = e.why
finally:
    os.link, shutil.copy2 = _link, _copy
check(why == "failed" and (df / "df").read_bytes().endswith(b"1.2") and (df / "save/region1.sav").is_file()
      and not list(APPS.glob(".*")), f"an update that cannot keep them is not done, the old version stays ({why!r})")
# Installed by an older BugOS, which kept no list of what the archive brought: everything the new one does not bring stays.
for p in df.glob(".bugos*"):
    p.unlink()
(df / "options.ini").write_text("sound=low\n")
dl.install_archive(game("1.4"))
check((df / "df").read_bytes().endswith(b"1.4") and (df / "save/region1.sav").is_file()
      and "sound=low\n" in {p.read_text() for p in df.glob("options.ini*")},
      f"a program from an older BugOS: its saves and settings stay too ({sorted(p.name for p in df.iterdir())})")
check(not (df / "df.old").exists(), "but not the old program")
# The new version has a file where the saves are in a folder: they still stay.
res = dl.install_archive(game("1.5", extra={"df-1.5/save": (b"not a folder any more", 0o644)}))
check((df / "save").is_file() and (df / "save.old/region1.sav").is_file() and "save.old" in res["kept"],
      f"a folder that is a file in the new version is kept next to it ({res['kept']})")
dl.remove("df")
check(not df.exists(), "removing it removes its whole folder")


# B078: another program that came under the same file name gets its own folder, its own starter and its own name.
def other(file: str, program: str, data: bytes = b"") -> Path:
    return make_tar(DL / file, {f"top/{program}": (ELF + data, 0o755), "top/readme.txt": (b"hi", 0o644)})


def names_in_start() -> list[tuple[str, str]]:
    return sorted((a["name"], next(p.name for p in a["folder"].iterdir() if os.access(p, os.X_OK)))
                  for a in dl.installed() if a["id"] not in ("mytool", "superstudio", "evil", "evil2"))


dl.install_archive(other("linux-x64.tar.gz", "photo-editor"))
res = dl.install_archive(other("linux-x64 (1).tar.gz", "music-player"))
check(names_in_start() == [("Linux", "photo-editor"), ("Music player", "music-player")],
      f"two programs that both came as linux-x64.tar.gz are both in Start ({names_in_start()})")
res = dl.install_archive(other("linux-x64 (2).tar.gz", "music-player", b"new"))
check(len(names_in_start()) == 2 and (res["folder"] / "music-player").read_bytes().endswith(b"new"),
      f"a newer version of the second one replaces only that one ({names_in_start()})")
check(dl.remove("linux") and names_in_start() == [("Music player", "music-player")], "and each can be removed")
res = dl.install_archive(other("linux-x64 (3).tar.gz", "music-player", b"newer"))
check(names_in_start() == [("Music player", "music-player")] and (res["folder"] / "music-player").read_bytes().endswith(b"newer"),
      f"an update keeps the name it has in Start ({names_in_start()})")
check(dl.remove(res["id"]) and not names_in_start() and not res["folder"].exists(), "and the other one can be removed too")
dl.install_archive(other("\u0438\u0433\u0440\u0430.tar.gz", "chess"))
dl.install_archive(other("\u6e38\u620f.tar.gz", "go"))
check([p for _n, p in names_in_start()] == ["go", "chess"] or [p for _n, p in names_in_start()] == ["chess", "go"],
      f"two names without Latin letters are two programs ({names_in_start()})")
for file in ("game.tar.gz", "game (1).tar.gz"):
    dl.install_archive(other(file, "game.x86_64", file.encode()))
check(len(names_in_start()) == 4 and len({n for n, _p in names_in_start()}) == 4,
      f"names that say nothing (game.x86_64 in game.tar.gz): nothing is replaced ({names_in_start()})")
for a in dl.installed():
    if a["id"] not in ("mytool", "superstudio", "evil", "evil2"):
        dl.remove(a["id"])
check(not names_in_start(), f"all removed again ({names_in_start()})")

# B125: the power goes off during an install. The next install clears up what stayed behind, and an old version that was
# already out of its place comes back, with the saved games in it.
CUT = """import os, shutil, sys
sys.path.insert(0, {lib!r})
import bugos_download_apps as dl
real_replace, real_rmtree = os.replace, shutil.rmtree
def cut(*_a, **_k):
    os.kill(os.getpid(), 9)
def is_(path, start):
    return os.path.basename(path).startswith(start)
if {where!r} == "swapping":
    os.replace = lambda a, b: cut() if is_(a, ".new-") else real_replace(a, b)
if {where!r} == "removing":
    shutil.rmtree = lambda p, **k: cut() if is_(p, ".old-") else real_rmtree(p, **k)
dl.install_archive({archive!r}, progress=cut if {where!r} == "extracting" else None)
"""


def cut_off(where: str, archive: Path) -> list[str]:
    """Install this in a program that is killed at that point. What it left behind, without its number."""
    code = CUT.format(lib=str(SYS / "usr/lib/bugos/python"), where=where, archive=str(archive))
    subprocess.run([sys.executable, "-c", code], check=False, capture_output=True)
    return hidden()


def hidden() -> list[str]:
    return sorted(re.sub(r"\d+$", "N", p.name) for p in APPS.glob(".*"))


small = other("smalltool.tar.gz", "smalltool")
dl.install_archive(game("2.0"))
(df / "save").mkdir()
(df / "save/region1.sav").write_text("60 hours of play")
left = cut_off("swapping", game("2.1"))
check(left == [".new-df-N", ".old-df-N"] and not df.exists(), f"cut off just before the new version is in its place ({left})")
dl.install_archive(small)
check(hidden() == [] and (df / "df").is_file() and (df / "df").read_bytes().endswith(b"2.0") and (df / "save/region1.sav").is_file(),
      f"the next install puts the old version back, with its saves, and clears up the rest ({hidden()})")
df.mkdir(exist_ok=True)
left = cut_off("extracting", game("2.1"))
dl.install_archive(small)
check(left == [".new-df-N"] and hidden() == [], f"cut off while extracting: cleared up ({left}, {hidden()})")
left = cut_off("removing", game("2.1"))
dl.install_archive(small)
check(left == [".old-df-N"] and hidden() == [] and (df / "df").read_bytes().endswith(b"2.1") and (df / "save/region1.sav").is_file(),
      f"cut off while the old version is removed: cleared up ({left}, {hidden()})")
# An older BugOS did not take the saves along (and kept no list): then they may be only there, so it stays.
(APPS / ".old-df-77").mkdir()
(APPS / ".old-df-77/other.sav").write_text("80 hours of play")
(df / dl.LIST_FILE).unlink()
dl.install_archive(small)
left = hidden()
dl.install_archive(game("2.2"))
dl.install_archive(small)
check(left == hidden() == [".old-df-N"], f"an old version with files that are nowhere else stays ({left}, {hidden()})")
dl.remove("df")
check(hidden() == [] and not df.exists(), f"until you remove that program ({hidden()})")
# The user moved the program to another drive, with a link in its place: that folder is never touched.
elsewhere = HOME / "other drive"
dl.install_archive(game("2.2"))
os.replace(df, elsewhere)
df.symlink_to(elsewhere)
(elsewhere / "own.sav").write_text("mine")
dl.install_archive(game("2.3"))
check(hidden() == [] and not df.is_symlink() and (df / "own.sav").is_file() and (elsewhere / "own.sav").is_file()
      and (elsewhere / "df").read_bytes().endswith(b"2.2"), f"a program behind a link: updated in its place, the other folder stays ({hidden()})")
# Two at the same time: the second one leaves the first one alone.
seen: list = []


def meanwhile(_done: int, _name: str) -> None:
    if not seen:
        seen.append(hidden())
        dl.install_archive(small)
        seen.append(hidden())


res = dl.install_archive(game("2.3"), progress=meanwhile)
check(seen == [[".new-df-N"]] * 2 and (res["folder"] / "df").is_file(), f"an install that is still running is left alone ({seen})")
for a in dl.installed():
    if a["id"] in ("df", "smalltool"):
        dl.remove(a["id"])

# ============================================================================================= My apps ===
import bugos_alle_apps as alle  # noqa: E402

mine = {a["id"]: a for a in alle.lokale_apps(met_windows=False)}
check("download:mytool" in mine and mine["download:mytool"]["verwijderbaar"]
      and mine["download:mytool"]["soort"] == "download", "My apps (Store) lists the installed program, removable")
check(alle.verwijder(mine["download:mytool"]) is True and not folder.exists() and not starter.exists(),
      "removing it in My apps deletes its folder and its starter")
check(not dl.remove("../etc") and not dl.remove("mytool"), "remove only takes a known, safe name")

# ======================================================================================== the window ===
from bugos_ui import maak_app  # noqa: E402

qapp = maak_app("test-download-apps", "bugos-store", ["test"])
import bugos_download_window as dw  # noqa: E402
import bugos_store_request as store_request  # noqa: E402
import bugos_uitpakken as up  # noqa: E402
from PySide6.QtCore import QCoreApplication  # noqa: E402

started: list[tuple] = []
dw.bugos_base.start = lambda *cmd: started.append(cmd) or True
dw.POLL_MS = 20


def wait(condition, ms: int = 5000) -> bool:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return condition()


def download(name: str, size: int = 348 * 1024 * 1024) -> Path:
    p = DL / name
    with open(p, "wb") as f:
        f.truncate(size)
    return p


import bugos_settings_apps as sa  # noqa: E402  (Settings > Apps)

# Settings > Apps lists a program from an archive too, and removes it.
dl.install_archive(tool2)
_listed = {a["id"]: a for a in sa.andere_apps()}
check("download:mytool" in _listed and _listed["download:mytool"]["pad"] == str(folder),
      "Settings > Apps lists the program from an archive")
dl.remove("mytool")

code = download("code-stable-x64-1797643138.tar.gz")
choices: list[str] = []
w = dw.DownloadWindow(code, dl.recognise(code.name), "extract")
w.finished.connect(choices.append)
w.show()
check(w.heading.text() == "Install Visual Studio Code" and "Store" in w.detail.text()
      and "updates automatically" in w.detail.text() and w.beta.isVisible(),
      f"the window: 'Install Visual Studio Code', one line about the Store and updates, Beta ({w.heading.text()!r})")
check(w.primary.text() == "Install" and w.secondary.text() == "Extract only" and w.cancel.text() == "Cancel",
      "buttons: Install, Extract only, Cancel")
from PySide6.QtWidgets import QPushButton, QWidget  # noqa: E402

check(not [x for x in w.findChildren(QWidget) if x.property("ring") is True]
      and len([b for b in w.findChildren(QPushButton) if b.isVisible() and b.property("soort") == "hoofd"]) == 1
      and w.titlebar.isVisible(),
      "design rules: the window's own title bar, no focus ring at the start, one red main button")
store_request.write_state("com.visualstudio.code", "failed")   # an old state must not count
w.primary.click()
check(started[-1:] == [("bugos-store", "--install", "com.visualstudio.code")] and w.mode == "working",
      f"Install asks the Store to install it, in its queue ({started[-1:]})")
check(wait(lambda: w.mode == "working") and store_request.read_state("com.visualstudio.code") == "",
      "an earlier state of the Store is forgotten first")
store_request.write_state("com.visualstudio.code", "running")
wait(lambda: False, 100)
check(w.mode == "working", "while the Store installs, the window follows it")
(FLATPAK / "applications/com.visualstudio.code.desktop").write_text("[Desktop Entry]\nName=Code\n")
store_request.write_state("com.visualstudio.code", "done")
check(wait(lambda: w.mode == "done"), "when the Store is done, the window says it is installed")
check(w.heading.text() == "Visual Studio Code is installed" and w.check.isVisible() and w.check.isChecked()
      and w.check.text() == "Delete the download (348 MB)" and w.primary.text() == "Open",
      f"then: 'Delete the download (348 MB)', on by default, and Open ({w.check.text()!r})")
w.primary.click()
check(not code.exists() and choices == ["done"] and started[-1][0] in ("kioclient", "gio"),
      f"Open: the download is deleted and the app opens ({choices}, {started[-1:]})")
(FLATPAK / "applications/com.visualstudio.code.desktop").unlink()

code = download("code-stable-x64-1797643138.tar.gz")
store_request.clear_state("com.visualstudio.code")
w = dw.DownloadWindow(code, dl.recognise(code.name), "extract")
choices = []
w.finished.connect(choices.append)
w.show()
w.primary.click()
(FLATPAK / "applications/com.visualstudio.code.desktop").write_text("[Desktop Entry]\nName=Code\n")
store_request.write_state("com.visualstudio.code", "done")
wait(lambda: w.mode == "done")
w.check.setChecked(False)
w.cancel.click()
check(code.exists() and choices == ["done"], "with the box unticked, the download stays (never without consent)")

w = dw.DownloadWindow(code, dl.recognise(code.name), "extract")
choices = []
w.finished.connect(choices.append)
w.show()
check(w.mode == "done" and w.heading.text() == "Visual Studio Code is already installed"
      and w.secondary.text() == "Extract only", "an app that is installed already: says so, with Open")
w.close()
check(code.exists() and choices == ["cancel"], "closing the window deletes nothing")
(FLATPAK / "applications/com.visualstudio.code.desktop").unlink()

n = len(started)
for button, want in (("secondary", "fallback"), ("cancel", "cancel")):
    w = dw.DownloadWindow(code, dl.recognise(code.name), "extract")
    choices = []
    w.finished.connect(choices.append)
    w.show()
    getattr(w, button).click()
    check(choices == [want] and code.exists() and len(started) == n,
          f"{getattr(w, button).text()}: '{want}', nothing installed or deleted")

w = dw.DownloadWindow(code, dl.recognise(code.name), "extract")
choices = []
w.finished.connect(choices.append)
w.show()
store_request.clear_state("com.visualstudio.code")
w.primary.click()
store_request.write_state("com.visualstudio.code", "failed")
check(wait(lambda: w.mode == "error") and w.heading.text() == "Couldn't install Visual Studio Code"
      and w.secondary.text() == "Extract only", "a failed install says so in one line, with Extract only")
w.primary.click()
check(choices == ["cancel"] and code.exists(), "Close after a failure keeps the download")

claude = download("claude-desktop_1.0.0_amd64.deb", 1000)
w = dw.DownloadWindow(claude, dl.recognise(claude.name), dw.fallback_for(claude))
choices = []
w.finished.connect(choices.append)
w.show()
check(w.secondary.text() == "Install from file", "a .deb: the other choice is 'Install from file'")
w.primary.click()
check(started[-1] == ("bugos-store", "appstream://com.anthropic.Claude") and choices == ["done"],
      "an app the Store gets from its vendor opens on its Store page")
check(dw.fallback_label(dw.fallback_for(Path("Obsidian-1.7.7.AppImage"))) == "Use this file",
      "an AppImage: the other choice is 'Use this file'")

prog = make_tar(DL / "mytool-1.0-linux-x64.tar.gz", {"mytool-1.0/mytool": (ELF, 0o755)})
w = dw.DownloadWindow(prog, None, "extract")
choices = []
w.finished.connect(choices.append)
w.show()
check(w.heading.text() == "Install Mytool" and w.detail.text() == "Adds the program to Start.",
      f"a program archive: 'Install Mytool', 'Adds the program to Start.' ({w.heading.text()!r})")
w.primary.click()
check(wait(lambda: w.mode == "done") and starter.is_file() and w.primary.text() == "Open",
      "Install puts it in Start, then Open")
check(w.detail.isHidden(), "nothing to say about files that were kept")
w.cancel.click()
check(not prog.exists() and choices == ["done"], "Done with the box ticked deletes the download")
for n, want in ((1, "Your changed 'a.ini' was kept as 'a.ini.old'."),
                (2, "2 changed files were kept, with .old after the name.")):
    w = dw.DownloadWindow(tool2, None, "extract")
    w.show()
    w._program_done({"name": "Mytool", "starter": starter, "kept": ["data/a.ini.old", "b.ini.old"][:n]})
    check(w.heading.text() == "Mytool is installed" and w.detail.isVisible() and w.detail.text() == want,
          f"an update that kept a changed file under another name says so ({w.detail.text()!r})")
    w.close()
dl.remove("mytool")

# B111: a big archive takes a while to read (its size, for the bar). The window works meanwhile, and Close stops it.
up_lijst, read_on = up.lijst, []


def slow_lijst(*a, **k):
    read_on.append("window" if threading.current_thread() is threading.main_thread() else "thread")
    time.sleep(0.5)
    return up_lijst(*a, **k)


def endless_lijst(*_a, stop=None, **_k):
    end = time.monotonic() + 4
    while time.monotonic() < end and not (stop is not None and stop()):
        time.sleep(0.01)
    raise up.Fout("stop")


prog = make_tar(DL / "mytool-1.0-linux-x64.tar.gz", {"mytool-1.0/mytool": (ELF + bytes(2_000_000), 0o755)})
up.lijst = slow_lijst
w = dw.DownloadWindow(prog, None, "extract")
w.show()
begin = time.monotonic()
w.primary.click()
took = time.monotonic() - begin
check(took < 0.3 and w.heading.text() == "Installing Mytool\u2026" and w.bar.isVisible() and w.bar.maximum() == 0,
      f"Install answers at once, with a bar that does not know the size yet ({took:.2f} s, {w.heading.text()!r})")
check(wait(lambda: w.mode == "done") and read_on == ["thread"] and w.bar.maximum() == 1000 and w.bar.value() == 1000,
      f"the archive is read once, next to the window, and then the bar knows the size ({read_on}, {w.bar.value()} of {w.bar.maximum()})")
w.close()
dl.remove("mytool")
up.lijst = endless_lijst
w = dw.DownloadWindow(prog, None, "extract")
w.show()
begin = time.monotonic()
w.primary.click()
wait(lambda: False, 200)
w.close()
took = time.monotonic() - begin
check(took < 2 and not w.isVisible() and not w.thread.isRunning() and not (dl.apps_dir() / "mytool").exists(),
      f"Close while it reads: it stops at once ({took:.1f} s)")
up.lijst = up_lijst
try:
    why = up.lijst(prog, stop=lambda: True)
except up.Fout as e:
    why = e.soort
check(why == "stop", f"reading what is in an archive can be stopped ({why})")
# More than 2 GB does not fit in an int of Qt.
got: list[int] = []
job = dw._Extract(prog)
job.progress.connect(got.append)
job.progress.emit(3_000_000_000)
check(got == [3_000_000_000], f"the bar also works above 2 GB ({got})")

# The fallback of the stand-alone window (the notification): the file type's own program, without asking again.
ran: list = []
_execvp = os.execvp
os.execvp = lambda f, a: ran.append(list(a))
dw.run_fallback("extract", code)
os.execvp = _execvp
check(ran == [["bugos-uitpakken", str(code)]] and os.environ.get("BUGOS_DOWNLOAD_OFFERED") == "1",
      "Extract only from the notification: Archives opens the file and does not ask again")
check(dw.offer_for(code) is None, "and with BUGOS_DOWNLOAD_OFFERED=1 nothing asks again")
os.environ.pop("BUGOS_DOWNLOAD_OFFERED")

# B726: the download is on a network drive that is off. This question comes before there is a window.
from fake_silent_drive import SilentDrive  # noqa: E402

NAS = TMP / "nas"
NAS.mkdir()
shutil.copy(code, NAS / code.name)
drive = SilentDrive(NAS, TMP / "proc726")
drive.start()
drive.mount()
drive.on.clear()
began = time.monotonic()
nothing = dw.offer_for(NAS / code.name)
took = time.monotonic() - began
drive.on.set()
time.sleep(0.2)
there = dw.offer_for(NAS / code.name)
check(nothing is None and took < 1.5 and not drive.questions and there is not None and dw.offer_for(NAS / "discord-0.0.76.deb") is None,
      f"B726: a download on a drive that does not answer: no offer, and nothing waits for it ({took:.1f} s, asked {drive.questions}, {there})")


def held(*_a, **_k):
    drive.on.wait(30)
    raise dl.InstallError("stopped")


_install, dl.install_archive = dl.install_archive, held
window = dw.DownloadWindow(NAS / code.name, None, "extract", "Tool")
window.install()
drive.on.clear()
began = time.monotonic()
window.close()
took = time.monotonic() - began
check(took < 2.5 and window.cannot_stop() and not drive.questions,
      f"B726: nor does closing it while it installs from there ({took:.1f} s, asked {drive.questions})")
drive.on.set()
window.thread.wait(5000)
dl.install_archive = _install
drive.stop()

# ===================================================================================== bugos-uitpakken ===
loader = importlib.machinery.SourceFileLoader("uitpakken_app", str(SYS / "usr/bin/bugos-uitpakken"))
spec = importlib.util.spec_from_loader("uitpakken_app", loader)
uitpak = importlib.util.module_from_spec(spec)
loader.exec_module(uitpak)
offer = uitpak.download_offer([str(code)])
check(offer is not None and offer[1].id == "com.visualstudio.code",
      "bugos-uitpakken: a double-click on code-stable-*.tar.gz asks to install Visual Studio Code first")
check(uitpak.download_offer([str(DL / "notes.tar.gz")]) is None
      and uitpak.download_offer(["--uitpakken", str(code)]) is None,
      "bugos-uitpakken: other archives and 'Extract all' from Files open as always")

# main(): the window comes first; Extract only opens Archives on the file.
made: list = []


class FakeWindow(dw.DownloadWindow):
    def show(self) -> None:
        made.append(self)
        super().show()
        self.secondary.click()


_real = dw.DownloadWindow
dw.DownloadWindow = FakeWindow
_views: list = []
_uit_real = uitpak.Uitpakken
uitpak.Uitpakken = lambda args: (_views.append(args), _uit_real([]))[1]
_argv = sys.argv
sys.argv = ["bugos-uitpakken", str(code)]
uitpak.uitvoeren = lambda app_, venster: (venster.show(), venster.close())
uitpak.maak_app = lambda *a, **k: qapp
try:
    uitpak.main()
finally:
    sys.argv = _argv
    dw.DownloadWindow = _real
    uitpak.Uitpakken = _uit_real
check(len(made) == 1 and _views == [[str(code)]] and os.environ.get("BUGOS_DOWNLOAD_OFFERED") == "1",
      "bugos-uitpakken: Extract only goes on to the archive, without asking again")
os.environ.pop("BUGOS_DOWNLOAD_OFFERED")

# A program archive in the Archives window: Install is offered once it is read; documents get nothing.
prog = make_tar(DL / "othertool-3.tar.gz", {"othertool/othertool": (ELF, 0o755), "othertool/a.txt": (b"x", 0o644)})
view = uitpak.Uitpakken([str(prog)])
view.show()
check(wait(lambda: getattr(view, "_offer", None) is not None) and view._offer.heading.text() == "Install Othertool",
      "Archives: an archive with a program offers 'Install Othertool' once it is read")
view._offer.secondary.click()
check(view.isVisible(), "Extract only keeps the Archives window")
view.close()
view = uitpak.Uitpakken([str(docs)])
view.show()
wait(lambda: bool(view.items))
wait(lambda: False, 100)
check(bool(view.items) and getattr(view, "_offer", None) is None, "Archives: documents get no offer")
view.close()

# ======================================================================================= bugos-package ===
BIN = TMP / "bin"
BIN.mkdir()


def fake(name: str, body: str) -> None:
    (BIN / name).write_text("#!/usr/bin/bash\n" + body + "\n")
    (BIN / name).chmod(0o755)


pkg = TMP / "bugos-package"
pkg.write_text((SYS / "usr/bin/bugos-package").read_text().replace("/usr/share/bugos", str(SYS / "usr/share/bugos")))
fake("bugos-vraag", f'echo "$*" >>"{TMP}/asked"; exit 1')
fake("flatpak", f'echo "$*" >>"{TMP}/flatpak"; exit 0')
fake("notify-send", "exit 0")
fake("rpm", "exit 1")
fake("distrobox", "exit 0")
fake("podman", "exit 0")
fake("skopeo", "exit 1")
deb = download("code_1.96.2-1734607745_amd64.deb", 100)
for code_, what in ((0, "installed from the Store: bugos-package stops"), (10, "Install from file: no second Store "
                                                                                  "question, on to the container"),
                    (11, "not a known app: the Store search as before")):
    fake("download-app", f'echo "$*" >"{TMP}/offered"; exit {code_}')
    for f in ("asked", "flatpak", "offered"):
        (TMP / f).unlink(missing_ok=True)
    subprocess.run(["bash", str(pkg), str(deb)], env={**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}",
                                                       "BUGOS_VRAAG": str(BIN / "bugos-vraag"),
                                                       "BUGOS_DOWNLOAD_APP": str(BIN / "download-app")},
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False)
    offered = (TMP / "offered").read_text().strip() if (TMP / "offered").exists() else ""
    searched = (TMP / "flatpak").exists() and "search" in (TMP / "flatpak").read_text()
    asked = (TMP / "asked").exists()
    ok = offered == f"--ask {deb}" and {0: not searched and not asked, 10: not searched and asked,
                                         11: searched}[code_]
    check(ok, f"bugos-package: {what} (offered={offered!r}, searched={searched}, asked={asked})")
check('[ "${BUGOS_DOWNLOAD_OFFERED:-}" = 1 ]' in (SYS / "usr/bin/bugos-package").read_text(),
      "bugos-package: after 'Install from file' from the window it does not ask again")
check("dw.offer_for(pad)" in (SYS / "usr/bin/bugos-appimage").read_text()
      and '"appimage"' in (SYS / "usr/bin/bugos-appimage").read_text(),
      "bugos-appimage: a known app's AppImage asks the same first")

# ==================================================================================== downloads watcher ===
import bugos_download_watch as watch  # noqa: E402

notes: list[tuple[str, str]] = []
clock = [100.0]
state = HOME / ".local/state/bugos/download-notices"
wt = watch.Watcher(DL, notifier=lambda a, p: notes.append((a.id, p.name)), state=state, clock=lambda: clock[0],
                   installed=lambda app_id: None)
(DL / "discord-0.0.76.deb.part").write_bytes(b"x" * 10)
(DL / "VSCodium-linux-x64-1.96.2.tar.gz.crdownload").write_bytes(b"x" * 10)
(DL / "discord-0.0.76.deb").write_bytes(b"")    # Firefox's empty placeholder
for name in ("discord-0.0.76.deb.part", "VSCodium-linux-x64-1.96.2.tar.gz.crdownload", "discord-0.0.76.deb"):
    wt.event(name)
clock[0] += 5
wt.due()
check(not notes, "partial downloads (.part, .crdownload) and an empty placeholder get no notification")
(DL / "discord-0.0.76.deb.part").rename(DL / "discord-0.0.76.deb")
(DL / "discord-0.0.76.deb").write_bytes(b"x" * 4096)
wt.event("discord-0.0.76.deb")
wt.due()
check(not notes, "a file is looked at only after it settled")
clock[0] += 5
wt.due()
check(notes == [("com.discordapp.Discord", "discord-0.0.76.deb")], f"a finished download gets a notification ({notes})")
wt.event("discord-0.0.76.deb")
clock[0] += 5
wt.due()
wt2 = watch.Watcher(DL, notifier=lambda a, p: notes.append((a.id, p.name)), state=state, clock=lambda: clock[0],
                    installed=lambda app_id: None)
wt2.event("discord-0.0.76.deb")
clock[0] += 5
wt2.due()
check(len(notes) == 1, "only once per file, also after a restart of the watcher")
(DL / "holiday.zip").write_bytes(b"x" * 100)
wt.event("holiday.zip")
wt3 = watch.Watcher(DL, notifier=lambda a, p: notes.append((a.id, p.name)), state=TMP / "other-state",
                    clock=lambda: clock[0], installed=lambda app_id: Path("/x.desktop"))
wt3.event("discord-0.0.76.deb")
clock[0] += 5
wt.due()
wt3.due()
check(len(notes) == 1, "no notification for other files, or for an app that is installed already")

# The watcher runs all session: what it remembers stays at KEEP files, in memory as on disk.
many = TMP / "many-downloads"
many.mkdir()
wt4 = watch.Watcher(many, notifier=lambda a, p: None, state=TMP / "many-state", clock=lambda: clock[0],
                    installed=lambda app_id: None)
for i in range(watch.KEEP + 200):
    (many / f"discord-0.0.{i}.deb").write_bytes(b"x")
    wt4.event(f"discord-0.0.{i}.deb")
clock[0] += 5
wt4.due()
check(len(wt4.seen) <= watch.KEEP and len((TMP / "many-state").read_text().splitlines()) <= watch.KEEP,
      f"the watcher remembers at most {watch.KEEP} notified files, also in memory ({len(wt4.seen)})")
shutil.rmtree(many)

# Real inotify: a browser writes name.part and renames it when it is done.
real_notes: list[str] = []
stop = threading.Event()
t = threading.Thread(target=watch.run, kwargs={
    "stop": stop.is_set, "folder_of": lambda: DL,
    "watcher_for": lambda f: watch.Watcher(f, notifier=lambda a, p: real_notes.append(p.name),
                                           state=TMP / "real-state", installed=lambda app_id: None)}, daemon=True)
watch.SETTLE = 0.3
t.start()
time.sleep(0.8)
part = DL / "Obsidian-1.7.7.AppImage.part"
part.write_bytes(b"x" * 1000)
time.sleep(0.3)
part.rename(DL / "Obsidian-1.7.7.AppImage")
end = time.monotonic() + 8
while time.monotonic() < end and not real_notes:
    time.sleep(0.1)
time.sleep(1.0)
stop.set()
t.join(5)
check(real_notes == ["Obsidian-1.7.7.AppImage"], f"inotify: a finished browser download notifies once ({real_notes})")

# Notification: notify-send with Install, which opens the window.
fake("notify-send", f'echo "$*" >"{TMP}/notify"; echo install')
fake("download-app-2", f'echo "$*" >"{TMP}/opened"')
watch.DOWNLOAD_APP = str(BIN / "download-app-2")
os.environ["PATH"] = f"{BIN}:{os.environ['PATH']}"
watch.notify(dl.recognise("discord-0.0.76.deb"), DL / "discord-0.0.76.deb")
end = time.monotonic() + 5
while time.monotonic() < end and not (TMP / "opened").exists():
    time.sleep(0.05)
sent = (TMP / "notify").read_text() if (TMP / "notify").exists() else ""
check("Discord downloaded" in sent and "--action=install=Install" in sent and "--wait" in sent
      and (TMP / "opened").exists() and (TMP / "opened").read_text().strip() == str(DL / "discord-0.0.76.deb"),
      f"the notification 'Discord downloaded' has Install, which opens the download window ({sent!r})")

# ========================================================================================== the system ===
unit = SYS / "usr/lib/systemd/user/bugos-download-watch.service"
check(unit.is_file() and "ExecStart=/usr/libexec/bugos-download-watch" in unit.read_text()
      and "WantedBy=graphical-session.target" in unit.read_text(), "the watcher is a user service in the session")
check("systemctl --global enable bugos-download-watch.service" in (ROOT / "build_files/build.sh").read_text(),
      "build.sh enables it for every user")
check(all(os.access(SYS / "usr/libexec" / n, os.X_OK) for n in ("bugos-download-app", "bugos-download-watch")),
      "bugos-download-app and bugos-download-watch are executable")
check("tools/test_download_apps.py" in (ROOT / ".github/workflows/build.yml").read_text(),
      "this test runs in CI")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not errors else f"{errors} check(s) failed.")
sys.exit(1 if errors else 0)
