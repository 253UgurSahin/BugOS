#!/usr/bin/env python3
"""Test of bugos_wine_install.py (no Qt, no Wine): the installer type and its unattended switches, the imports of a
Windows program, Proton or Wine, and the record of what an install added (for a clean uninstall). Also the silent
uninstall commands and the clean-up after an uninstall in bugos_windows.py, with registry files written here.

Usage:  python3 tools/test_wine_install.py
"""

from __future__ import annotations

import json
import os
import struct
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"))
TMP = Path(tempfile.mkdtemp(prefix="bugos-wine-install-test-"))
os.environ["XDG_DATA_HOME"] = str(TMP / "data")
os.environ["HOME"] = str(TMP / "home")
os.environ["WINEPREFIX"] = str(TMP / "home" / ".local" / "share" / "bugos" / "windows")
os.environ["BUGOS_WINE"] = str(TMP / "no-wine")   # nothing here may start Wine

import bugos_wine_install as wi  # noqa: E402
import bugos_windows as w  # noqa: E402

errors = 0


def check(condition: bool, what: str) -> None:
    global errors
    print(("OK    " if condition else "FAIL  ") + what)
    if not condition:
        errors += 1


def pe(imports: list[str], delay: list[str] = ()) -> bytes:
    """A minimal 64-bit PE file with an import table and a delay-load import table."""
    data = bytearray(0x600)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x40)
    data[0x40:0x44] = b"PE\0\0"
    opt_size = 112 + 16 * 8
    struct.pack_into("<HH", data, 0x44, 0x8664, 1)            # machine, one section
    struct.pack_into("<H", data, 0x40 + 20, opt_size)
    opt = 0x40 + 24
    struct.pack_into("<H", data, opt, 0x20B)                    # PE32+
    struct.pack_into("<I", data, opt + 108, 16)                 # NumberOfRvaAndSizes
    struct.pack_into("<II", data, opt + 112 + 8 * 1, 0x1000, 20 * (len(imports) + 1))
    if delay:
        struct.pack_into("<II", data, opt + 112 + 8 * 13, 0x1080, 32 * (len(delay) + 1))
    sec = opt + opt_size
    data[sec:sec + 8] = b".idata\0\0"
    struct.pack_into("<IIII", data, sec + 8, 0x200, 0x1000, 0x200, 0x400)
    name_rva = 0x1100
    for i, dll in enumerate(imports):
        struct.pack_into("<I", data, 0x400 + 20 * i + 12, name_rva)
        data[0x400 + name_rva - 0x1000:0x400 + name_rva - 0x1000 + len(dll)] = dll.encode()
        name_rva += 0x20
    for i, dll in enumerate(delay):
        struct.pack_into("<I", data, 0x480 + 32 * i + 4, name_rva)
        data[0x400 + name_rva - 0x1000:0x400 + name_rva - 0x1000 + len(dll)] = dll.encode()
        name_rva += 0x20
    return bytes(data)


def write(path: Path, data: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_bytes(data)
    return path


# --- The installer type and its unattended switches ---
inno = write(TMP / "inno-setup.exe", b"MZ" + b"\0" * 5000 + b"Inno Setup Setup Data (6.3.0)")
nsis = write(TMP / "nsis-setup.exe", b"MZ" + b"\0" * 200 + b"\xef\xbe\xad\xdeNullsoftInst")
burn = write(TMP / "vc_redist.x64.exe", b"MZ" + b"\0" * 64 + b".wixburn")
other = write(TMP / "Squirrel-Setup.exe", b"MZ nothing to see")
check(wi.installer_kind(inno) == "inno" and wi.silent_args("inno") == ["/VERYSILENT", "/SUPPRESSMSGBOXES",
                                                                       "/NORESTART", "/SP-"],
      "Inno Setup: found, unattended with /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-")
check(wi.installer_kind(nsis) == "nsis" and wi.silent_args("nsis") == ["/S"], "NSIS: found, unattended with /S")
check(wi.installer_kind(burn) == "burn" and wi.silent_args("burn") == ["/install", "/quiet", "/norestart"],
      "WiX Burn (Visual C++ redistributable): /install /quiet /norestart")
check(wi.installer_kind(other) == "other" and wi.silent_args("other") is None,
      "an unknown installer: no switches (its own window)")
check(wi.installer_kind(TMP / "x.msi") == "msi", ".msi: by its name")
# A marker across two read blocks is still found.
cross = write(TMP / "cross-setup.exe", b"MZ" + b"\0" * (wi.BLOCK - 2 - 8) + b"Inno Setup Setup Data")
check(wi.installer_kind(cross) == "inno", "a marker that sits across two read blocks is found")
check(wi.main(["silent", str(other)]) == 1, "command line: 'silent' for an unknown type exits 1")

# --- Imports and Proton or Wine ---
game = write(TMP / "Galaxy" / "Galaxy.exe", pe(["KERNEL32.dll", "d3d9.dll"], ["XINPUT1_3.dll"]))
check(wi.pe_imports(game) == {"kernel32.dll", "d3d9.dll", "xinput1_3.dll"},
      f"PE imports: normal and delay-loaded, in lower case ({sorted(wi.pe_imports(game))})")
check(wi.pe_imports(other) == set() and wi.pe_imports(TMP / "missing.exe") == set(),
      "PE imports: nothing for a file that is no PE or does not exist")
check(wi.runner_for(game) == ("proton", "game: imports d3d9.dll, imports xinput1_3.dll"),
      f"a game (Direct3D 9, XInput): Proton ({wi.runner_for(game)})")
check(wi.runner_for(game, umu=False)[0] == "wine", "a game without umu-run: Wine")
app = write(TMP / "Editor" / "Editor.exe", pe(["KERNEL32.dll", "d3d11.dll", "dxgi.dll"]))
check(wi.runner_for(app)[0] == "wine", "a program with Direct3D 11 only (Electron, Chromium): Wine")
electron = write(TMP / "Chat" / "Chat.exe", pe(["KERNEL32.dll", "d3d9.dll"]))
write(TMP / "Chat" / "libEGL.dll", b"")
write(TMP / "Chat" / "resources.pak", b"")
check(wi.runner_for(electron)[0] == "wine", "an Electron program (libEGL, resources.pak) with d3d9: still Wine")
unity = write(TMP / "Unity" / "Hollow.exe", pe(["KERNEL32.dll"]))
(TMP / "Unity" / "Hollow_Data").mkdir()
check(wi.runner_for(unity)[0] == "proton", "a Unity game (Hollow_Data next to it): Proton")
setup = write(TMP / "Galaxy" / "setup_galaxy.exe", pe(["d3d9.dll"]))
check(wi.runner_for(setup) == ("wine", "an installer"), "an installer of a game: Wine (it installs, it is no game)")

# --- B065: a file that can never run here ---
good = pe(["KERNEL32.dll"])
SECTION = 0x40 + 24 + 112 + 16 * 8


def changed(at: int, value: bytes, data: bytes = good) -> bytes:
    return data[:at] + value + data[at + len(value):]


for what, data, answer in (
        ("a program for x64", good, ""),
        ("a program for x86", changed(0x44, b"\x4c\x01"), ""),
        ("a program for ARM64", changed(0x44, b"\x64\xaa"), "arm"),
        ("a program for 32-bit ARM", changed(0x44, b"\xc4\x01"), "arm"),
        ("a program for Itanium", changed(0x44, b"\x00\x02"), "other-cpu"),
        ("an empty file", b"", "empty"),
        ("a web page", b"\xef\xbb\xbf\r\n<!-- moved -->\n<!DOCTYPE html><html><body>404</body></html>", "web-page"),
        ("a zip file", b"PK\3\4" + b"\0" * 100, "no-program"),
        ("a file without its last section", good[:0x400], "incomplete"),
        ("a file cut off in its header", good[:0x100], "incomplete"),
        ("a file of a few bytes", b"MZ\x90\0", "incomplete"),
        # Wine's own loader takes these, so BugOS does not stop them.
        ("a last block that is not full", good[:0x401], ""),
        ("a section with more data than it uses", changed(SECTION + 16, struct.pack("<I", 0x100000)) + b"\0" * 0xE00, ""),
        ("Windows 3.x", b"MZ".ljust(0x3C, b"\0") + b"\x40\0\0\0NE" + b"\0" * 400, "16-bit"),
        ("MS-DOS", b"MZ\x26\0\x01\0".ljust(0x3C, b"\0") + b"\xff\xff\xff\xff" + b"\x90" * 230, "16-bit"),
        ("a Linux program with this name", b"\x7fELF" + b"\0" * 100, ""),
        ("a script with this name", b"#!/bin/sh\n", "")):
    found = wi.problem(write(TMP / "problem.exe", data))
    check(found == answer, f"B065: {what}: {answer or 'nothing wrong'} ({found!r})")
check(wi.problem(TMP / "missing.exe") == "", "B065: a file that cannot be read: nothing to say")


# --- B252: the same for an .msi ---
def msi(used: int, tables: int = 1, shift: int = 9) -> bytes:
    """A whole .msi (a compound file) with this many sectors in use. Its tables of sectors come first; the header names
    109 of them, and a list in a sector of its own (behind the tables) the others."""
    size, per = 1 << shift, (1 << shift) // 4
    header = bytearray(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1".ljust(0x4C, b"\0") + b"\xff" * 436)
    struct.pack_into("<H", header, 0x1E, shift)
    struct.pack_into("<II", header, 0x2C, tables, 0)
    struct.pack_into("<II", header, 0x44, tables if tables > 109 else 0xFFFFFFFE, int(tables > 109))
    struct.pack_into(f"<{min(tables, 109)}I", header, 0x4C, *range(min(tables, 109)))
    names = list(range(109, tables))
    body = struct.pack(f"<{tables * per}I", *[0xFFFFFFFE] * used, *[0xFFFFFFFF] * (tables * per - used))
    if names:
        body += struct.pack(f"<{per}I", *names, *[0xFFFFFFFF] * (per - 1 - len(names)), 0xFFFFFFFE)
    return bytes(header).ljust(size, b"\0") + body.ljust(used * size, b"\0")


small, big = msi(20), msi(14_000, tables=110)
for what, data, answer in (
        ("a whole one", small, ""),
        ("a whole one with sectors of 4 KB", msi(20, shift=12), ""),
        ("a whole one of 7 MB", big, ""),
        ("with something behind it", small + b"signature", ""),
        ("a last sector that is not full", small[:-500], ""),
        ("a table that ends with the file", msi(1)[:520], ""),
        ("an empty file", b"", "empty"),
        ("a web page", b"<!DOCTYPE html><html><body>404</body></html>", "web-page"),
        ("a zip file", b"PK\3\4" + b"\0" * 100, "no-program"),
        ("a Linux program with this name", b"\x7fELF" + b"\0" * 100, "no-program"),
        ("half of it", small[:len(small) // 2], "cut-off"),
        ("half of the one of 7 MB", big[:len(big) // 2], "cut-off"),
        ("without its last sector", big[:-513], "cut-off"),
        ("only zeros behind its header", small[:512] + b"\0" * 40_000, "cut-off"),
        ("without one of its tables", big[:512 * 110], "cut-off"),
        ("without its list of tables", big[:512 * 111], "cut-off"),
        ("only a header", small[:512], "cut-off"),
        ("a part of the header", small[:100], "cut-off"),
        ("a header with nonsense", small[:0x2C] + b"\xff" * 0x20 + small[0x4C:], "cut-off")):
    began = time.monotonic()
    found = wi.problem(write(TMP / "Problem.MSI", data))
    check(found == answer and time.monotonic() - began < 2,
          f"B252: .msi: {what}: {answer or 'nothing wrong'} ({found!r})")

# --- What an install added ---
apps = TMP / "data" / "applications"
write(apps / "wine-extension-txt.desktop", "[Desktop Entry]\nType=Application\n")
write(TMP / "data" / "mime" / "packages" / "x-wine-extension-txt.xml", "<mime-info/>")
since = os.path.getmtime(apps / "wine-extension-txt.desktop") - 1
check(sorted(Path(p).name for p in wi.association_files(since)) == ["wine-extension-txt.desktop",
                                                                    "x-wine-extension-txt.xml"],
      "the file associations Wine wrote during the install are found")
check(wi.association_files(since + 3600) == [], "older file associations are not")
starter = str(apps / "wine" / "Programs" / "Bug Tool" / "Bug Tool.desktop")
wi.remember("{B0G-1}", "Bug Tool", "BugTool-setup.exe", [starter], wi.association_files(since), "/prefix")
wi.remember("{B0G-1}", "Bug Tool", "BugTool-setup.exe", [starter + "x"], [], "/prefix")
entry = json.loads(wi.records_path().read_text())["{B0G-1}"]
check(entry["starters"] == [starter, starter + "x"] and len(entry["associations"]) == 2,
      "a second install of the same program adds to its record")
check(wi.key_for_starter(starter) == "{B0G-1}" and wi.key_for_starter("/nope.desktop") is None,
      "a starter leads back to its program")
check(wi.forget("{B0G-1}")["name"] == "Bug Tool" and wi.records() == {} and wi.forget("{B0G-1}") is None,
      "forget: the record goes, once")
write(wi.records_path(), "not json")
check(wi.records() == {}, "a broken record file reads as empty, no crash")

# --- Uninstall like Windows (bugos_windows) ---
prefix = Path(os.environ["WINEPREFIX"])
prog = prefix / "drive_c" / "Program Files" / "Bug Tool"
write(prog / "unins000.exe", b"MZ" + b"\0" * 50 + b"Inno Setup Setup Data")
write(prog / "uninst.exe", b"MZ" + b"\0" * 50 + b"Nullsoft.NSIS.exehead")
write(prog / "plain-uninstall.exe", b"MZ")
reg = r'''WINE REGISTRY Version 2

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\BugTool_is1] 1700000000
"DisplayName"="Bug Tool"
"UninstallString"="\"C:\\Program Files\\Bug Tool\\unins000.exe\""

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Nsis Tool] 1700000000
"DisplayName"="Nsis Tool"
"UninstallString"="\"C:\\program files\\bug tool\\uninst.exe\""

[Software\\Wow6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Quiet] 1700000000
"DisplayName"="Quiet One"
"QuietUninstallString"="\"C:\\Program Files\\Q\\remove.exe\" /quiet /x"
"UninstallString"="\"C:\\Program Files\\Q\\remove.exe\""

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Plain] 1700000000
"DisplayName"="Plain"
"UninstallString"="C:\\Program Files\\Bug Tool\\plain-uninstall.exe"

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{AC76BA86-0000}] 1700000000
"DisplayName"="Msi Tool"
"WindowsInstaller"=dword:00000001

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Mozilla Firefox 140.0 (x64 nl)] 1700000000
"DisplayName"="Mozilla Firefox (x64 nl)"
"UninstallString"="\"C:\\Program Files\\Bug Tool\\uninst.exe\""

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Baldur's Gate & \[Beta\]_is1] 1700000000
"DisplayName"="Baldur's Gate"
"UninstallString"="\"C:\\Program Files\\Bug Tool\\unins000.exe\""

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\\x65e5\x672c \xe9\x00e9a \xd83d\xde00] 1700000000
"DisplayName"=str(2):"\x65e5\x672c \"\xfc\" \xd83d\xde00"

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\/i other.msi] 1700000000
"DisplayName"="Msi parts"
"SystemComponent"=dword:00000001
"WindowsInstaller"=dword:00000001

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Plain\\Sub key] 1700000000
"DisplayName"="Not a program"

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Wine Mono] 1700000000
"DisplayName"="Wine Mono Windows Support"

[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Hidden] 1700000000
"DisplayName"="Hidden part"
"SystemComponent"=dword:00000001

[Software\\Classes\\BugTool.Document] 1700000000
@="Bug Tool document"
'''
write(prefix / "system.reg", reg)
wine = os.environ["BUGOS_WINE"]
check(w.stil_verwijder_opdracht("BugTool_is1") == [wine, "C:\\Program Files\\Bug Tool\\unins000.exe",
                                                    "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
      "silent uninstall: Inno Setup (key _is1) with /VERYSILENT")
check(w.stil_verwijder_opdracht("Nsis Tool") == [wine, "C:\\program files\\bug tool\\uninst.exe", "/S"],
      "silent uninstall: NSIS (its uninstaller found with other capitals) with /S")
check(w.stil_verwijder_opdracht("Quiet") == [wine, "C:\\Program Files\\Q\\remove.exe", "/quiet", "/x"],
      "silent uninstall: QuietUninstallString first (also a 32-bit program)")
check(w.stil_verwijder_opdracht("{AC76BA86-0000}") == [wine, "msiexec", "/x", "{AC76BA86-0000}", "/qn",
                                                       "/norestart"],
      "silent uninstall: a Windows Installer program with msiexec /x /qn")
check(w.stil_verwijder_opdracht("Plain") is None and w.stil_verwijder_opdracht("Unknown (x64)") is None
      and w.stil_verwijder_opdracht("a\\b") is None,
      "silent uninstall: an unknown uninstaller, program or key: none (its own window)")
# B063: any character can be in a key. Wine writes [ ] and characters above 127 in its registry files with an escape.
FIREFOX, GATE, ODD = "Mozilla Firefox 140.0 (x64 nl)", "Baldur's Gate & [Beta]_is1", "\u65e5\u672c \xe9\xe9a \U0001f600"
check(w.stil_verwijder_opdracht(FIREFOX) == [wine, "C:\\Program Files\\Bug Tool\\uninst.exe", "/S"]
      and w.stil_verwijder_opdracht(GATE) == [wine, "C:\\Program Files\\Bug Tool\\unins000.exe",
                                              "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
      "silent uninstall: also for a key with brackets, an apostrophe or an &")
check(w.programmas_snel() == {"BugTool_is1": "Bug Tool", "Nsis Tool": "Nsis Tool", "Quiet": "Quiet One",
                              "Plain": "Plain", "{AC76BA86-0000}": "Msi Tool", FIREFOX: "Mozilla Firefox (x64 nl)",
                              GATE: "Baldur's Gate", ODD: "\u65e5\u672c \"\xfc\" \U0001f600"},
      f"the programs from the registry files, without Wine, Mono or system parts ({w.programmas_snel()})")
# Only a product code goes to msiexec: anything else is a file name (or a switch) for it.
check(w.is_msi("{AC76BA86-0000}") and not w.is_msi("/i other.msi"),
      "a Windows Installer program: only by its product code")
uninstall_starter = write(apps / "wine" / "Programs" / "Bug Tool" / "Uninstall Bug Tool.desktop",
                          "[Desktop Entry]\nName=Uninstall Bug Tool\nExec=wine x\n")
check(w.sleutel_voor_starter(uninstall_starter) == "BugTool_is1",
      "a starter without a record ('Uninstall Bug Tool') leads to its program by name")

# B254: file associations as Wine 11 writes them, with the ProgID between quotes. In the registry files a character
# above 127 and a [ have an escape, and a file type with only keys below it has no line of its own.
exec_ = f'Exec=env "WINEPREFIX={prefix}" wine start /ProgIDOpen "%s" %%f\n'
there = {"plain": "BugTool.Document", "capitals": "BUGTOOL.document", "space": "Movie File", "below": "Only.Below",
         "accent": "Caf\xe9.Beta \u65e5", "bracket": "Tool [x64].File", "quote": "Baldur's \\\\\"Gate\\\\\".Save",
         "dollar": "R&D (new) \\\\$5.File"}
(prefix / "system.reg").write_text(reg + r'''
[Software\\Classes\\Movie File] 1700000000

[Software\\Classes\\Only.Below\\shell\\open\\command] 1700000000

[Software\\Classes\\Caf\xe9.Beta \x65e5] 1700000000

[Software\\Classes\\Baldur's "Gate".Save] 1700000000

[Software\\Classes\\R&D (new) $5.File] 1700000000
''', encoding="utf-8")
(prefix / "user.reg").write_text(r'''WINE REGISTRY Version 2

[Software\\Classes\\Tool \[x64\].File] 1700000000
''', encoding="utf-8")
types = {ext: write(apps / f"wine-extension-{ext}.desktop", "[Desktop Entry]\nType=Application\n" + exec_ % name)
         for ext, name in (there | {"gone": "Gone Away.File", "part": "BugTool"}).items()}
gone = sorted(p.name for p in w.associaties_opruimen())
check(gone == ["wine-extension-gone.desktop", "wine-extension-part.desktop"],
      f"B254: after an uninstall the file types of your other Windows programs stay ({gone})")
for file in types.values():
    file.unlink(missing_ok=True)

# B697: the same for the links that a program opens ('discord:'), as Wine 11 writes them.
link = f'[Desktop Entry]\nType=Application\nMimeType=x-scheme-handler/%s;\nExec=env "WINEPREFIX={prefix}" wine start %%u\n'
links = {name: write(apps / f"wine-protocol-{name}.desktop", link % name) for name in ("bugtool", "only-below", "gone-away")}
elsewhere = write(apps / "wine-protocol-elsewhere.desktop", (link % "elsewhere").replace(str(prefix), "/elsewhere"))
with (prefix / "system.reg").open("a", encoding="utf-8") as system:
    system.write("[Software\\\\Classes\\\\BugTool] 1700000000\n\n[Software\\\\Classes\\\\only-below\\\\shell\\\\open\\\\command] 1700000000\n\n")
gone = sorted(p.name for p in w.associaties_opruimen())
check(gone == ["wine-protocol-gone-away.desktop"] and elsewhere.exists(),
      f"B697: after an uninstall the links of a program that is gone open nothing any more, those of others stay ({gone})")
gone = sorted(p.name for p in w.associaties_opruimen(alles=True))
check(gone == ["wine-protocol-bugtool.desktop", "wine-protocol-only-below.desktop"] and elsewhere.exists(),
      f"B697: and all of them when the Windows folder goes ({gone})")
elsewhere.unlink()

# File types that an older BugOS took away come back with the next install, when their program is still there. Wine
# makes no starter again that it has a note of: those notes go, and Wine's menu builder runs. This Wine writes down what
# it is asked.
asked = TMP / "asked"
wine_11 = write(TMP / "wine-11", f'''#!/usr/bin/bash
echo "$*" >>"{asked}"
case "$1" in
regedit) iconv -f utf-16 -t utf-8 "$WINEPREFIX/drive_c/${{3#C:?}}" | tr -d '\\r' >>"{asked}" ;;
esac
''')
wine_11.chmod(0o755)
(prefix / "user.reg").write_text(r'''WINE REGISTRY Version 2

[Software\\Wine\\FileOpenAssociations] 1700000000
"Enable"="Y"

[Software\\Wine\\FileOpenAssociations\\.kept] 1700000000
"ProgID"="BugTool.Document"

[Software\\Wine\\FileOpenAssociations\\.lost] 1700000000
"ProgID"="BugTool.Document"

[Software\\Wine\\FileOpenAssociations\\.caf\xe9] 1700000000
"ProgID"="Movie File"

[Software\\Wine\\FileOpenAssociations\\.ghost] 1700000000
"ProgID"="Removed.Document"

[Software\\Wine\\FileOpenAssociations\\.other] 1700000000
"ProgID"="On another drive"
''', encoding="utf-8")
with (prefix / "system.reg").open("a", encoding="utf-8") as system:
    for name, command in (("BugTool.Document", r'"\"C:\\Bug Tool\\bug.exe\" \"%1\""'),
                          ("Movie File", r'"c:\\bug tool\\BUG.EXE /play %1"'),
                          ("On another drive", r'"D:\\Tool\\tool.exe %1"'),
                          ("Removed.Document", r'"\"C:\\Removed\\old.exe\" \"%1\""')):
        system.write(rf"[Software\\Classes\\{name}\\shell\\open\\command] 1700000000" + f"\n@={command}\n\n")
write(prefix / "drive_c" / "Bug Tool" / "bug.exe", "MZ")
kept = write(apps / "wine-extension-kept.desktop", "[Desktop Entry]\nType=Application\n")
w.WINE = str(wine_11)
wi.record_install(set(), "New-setup.exe", [], 0)
note = "[-HKEY_CURRENT_USER\\Software\\Wine\\FileOpenAssociations\\."
said = asked.read_text(encoding="utf-8")
check(said.endswith("\n".join([r"regedit /S C:\bugos-file-types.reg", "Windows Registry Editor Version 5.00", "",
                               note + "caf\xe9]", "", note + "lost]", "", note + "other]", "winemenubuilder.exe -a",
                               ""]))
      and not list((prefix / "drive_c").glob("*.reg")),
      f"B254: an install brings back the file types that are gone, of programs that are still there ({said!r})")
asked.unlink()
wi.record_install(set(), "New-setup.exe", [], 0)
said = asked.read_text(encoding="utf-8")
check("uninstaller --list" in said and "regedit" not in said and "winemenubuilder" not in said,
      f"B254: only once: a file type that you remove yourself later stays away ({said!r})")
w.WINE = wine
kept.unlink()

# Another Windows folder's are left alone. An older Wine wrote the ProgID without quotes.
exec_ = f'Exec=env WINEPREFIX="{prefix}" wine start /ProgIDOpen %s %%f\n'
write(apps / "wine-extension-old-space.desktop", "[Desktop Entry]\nType=Application\n" + exec_ % "Movie\\\\ File")
write(apps / "wine-extension-btd.desktop", "[Desktop Entry]\nType=Application\n" + exec_ % "BugTool.Document")
write(apps / "wine-extension-old.desktop", "[Desktop Entry]\nType=Application\n" + exec_ % "Gone.File")
write(TMP / "data" / "mime" / "packages" / "x-wine-extension-old.xml", "<mime-info/>")
write(apps / "wine-extension-oth.desktop",
      "[Desktop Entry]\nType=Application\nExec=env WINEPREFIX=\"/elsewhere\" wine start /ProgIDOpen Gone.File %f\n")
gone = sorted(p.name for p in w.associaties_opruimen())
check(gone == ["wine-extension-old.desktop", "x-wine-extension-old.xml"]
      and all((apps / f"wine-extension-{ext}.desktop").exists() for ext in ("btd", "oth", "old-space")),
      f"after an uninstall: only the file types of a program that is gone are removed ({gone})")

# The Windows folder: only removed when no program is left in it.
check(not w.windows_map_weg() and prefix.is_dir(), "the Windows folder stays while programs are in it")
write(prefix / "system.reg", "WINE REGISTRY Version 2\n\n" + reg[reg.index("[Software\\\\Microsoft\\\\Windows\\\\"
      "CurrentVersion\\\\Uninstall\\\\Mozilla"):].split("\n\n")[0] + "\n")
check(list(w.programmas_snel()) == [FIREFOX] and not w.windows_map_weg() and prefix.is_dir(),
      f"the Windows folder also stays when the only program left has brackets in its key ({w.programmas_snel()})")
write(prefix / "system.reg", "WINE REGISTRY Version 2\n")
check(w.windows_map_weg() and not prefix.exists() and not (apps / "wine-extension-btd.desktop").exists(),
      "the last program gone, asked for: the Windows folder and its file types are removed")

import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if errors == 0 else f"{errors} failure(s).")
sys.exit(1 if errors else 0)
