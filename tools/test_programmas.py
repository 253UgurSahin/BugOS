#!/usr/bin/env python3
"""Test van programma's van buiten de Winkel: AppImage (bugos-appimage), Windows-programma's (bugos-windows), Microsoft
365 als web-apps (bugos-webapp) en hun plek in Instellingen > Geïnstalleerde apps.

Wat we nagaan:
  - een AppImage herkennen (ELF met 'AI' en type 2 op plek 8), en een .run-installatiescript;
  - installeren: naam, pictogram en vensterklasse uit het programma zelf (met een echte kleine AppImage, als er een
    C-compiler is), een starter in het startmenu, verplaatst uit je home of gekopieerd van elders, een nieuwere versie
    vervangt de oude; zonder FUSE 2 start hij uitgepakt (APPIMAGE_EXTRACT_AND_RUN=1); verwijderen ruimt alles op;
  - het venster: Installeren, Alleen openen, een script in een terminal, een onbekend bestand;
  - Windows-programma's: de lijst (wine uninstaller --list), verwijderen met een veilige sleutel, onderdelen van
    Microsoft (winetricks -q, alleen de bekende namen), Microsoft 365 in/uit het startmenu, opnieuw beginnen;
  - bugos-webapp: de gekozen browser in een app-venster, anders een andere die het kan, anders gewoon openen;
  - Instellingen toont AppImages en Windows-programma's tussen de apps; Bestanden opent .AppImage, .run en .bat goed.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_programmas.py
"""

from __future__ import annotations

import configparser
import errno
import importlib.machinery
import importlib.util
import os
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "system_files" / "usr" / "lib" / "bugos" / "python"
BIN = ROOT / "system_files" / "usr" / "bin"
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TMP = Path(tempfile.mkdtemp(prefix="bugos-programmas-"))
THUIS = TMP / "thuis"
(THUIS / "Downloads").mkdir(parents=True)
NEP = TMP / "nep"
NEP.mkdir()
LOG = TMP / "log"
os.environ.update({
    "HOME": str(THUIS), "XDG_DATA_HOME": str(THUIS / ".local" / "share"), "XDG_CACHE_HOME": str(THUIS / ".cache"),
    "WINEPREFIX": str(THUIS / ".local" / "share" / "bugos" / "windows"), "NEP_LOG": str(LOG),
    "PATH": f"{NEP}:{os.environ.get('PATH', '/usr/bin:/bin')}", "BUGOS_LIBFUSE2": str(TMP / "geen-libfuse.so.2"),
})
sys.path.insert(0, str(PY))
fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


def nep(naam: str, inhoud: str) -> None:
    p = NEP / naam
    p.write_text("#!/usr/bin/bash\n" + inhoud)
    p.chmod(0o755)


def log() -> str:
    return LOG.read_text() if LOG.exists() else ""


def laad(naam: str, pad: Path):
    """Een programma uit bin als module, met de modules uit deze map (zoals test_quarantaine.py)."""
    kopie = TMP / pad.name
    kopie.write_text(pad.read_text().replace("/usr/lib/bugos/python", str(PY)))
    kopie.chmod(0o755)
    lader = importlib.machinery.SourceFileLoader(naam, str(kopie))
    spec = importlib.util.spec_from_loader(naam, lader)
    m = importlib.util.module_from_spec(spec)
    lader.exec_module(m)
    return m, kopie


# ============================================================================================= AppImage
# The windows below are tested in Dutch, and bugos_base reads the language once: at the first import that needs it.
os.environ["LANG"] = "nl_NL.UTF-8"
import bugos_appimage as ai  # noqa: E402

os.environ["LANG"] = "en_US.UTF-8"   # the name inside an AppImage is first read in English, further on in Dutch

# A real small AppImage: a C program that only writes down how it was started (any run at all, '--appimage-extract'
# included, shows up in the log), with 'AI' and type 2 at offset 8 (the kernel does not look there) and a squashfs
# with the .desktop file and the icon appended after the ELF part, as in an AppImage of type 2.
C_BRON = r'''
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv) {
    const char *l = getenv("NEP_LOG");
    FILE *f = l ? fopen(l, "a") : NULL;
    if (f) {
        const char *e = getenv("APPIMAGE_EXTRACT_AND_RUN");
        fprintf(f, "appimage gestart extract=%s args=", e ? e : "");
        for (int i = 1; i < argc; i++) fprintf(f, "%s ", argv[i]);
        fputs("\n", f);
        fclose(f);
    }
    return 0;
}
'''


def maak_appimage(pad: Path) -> bool:
    cc = shutil.which("cc") or shutil.which("gcc")
    if not cc or not shutil.which("mksquashfs") or not shutil.which("unsquashfs"):
        return False
    (TMP / "ai.c").write_text(C_BRON)
    if subprocess.run([cc, "-O0", "-o", str(pad), str(TMP / "ai.c")], capture_output=True).returncode != 0:
        return False
    wortel = TMP / "appdir"
    wortel.mkdir()
    (wortel / "org.voorbeeld.Tekenen.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Tekenen Pro\nName[nl]=Tekenen Pro NL\n"
        "Comment=Teken iets\nExec=AppRun %F\nIcon=tekenen\nCategories=Graphics;$(rm -rf);\n"
        "StartupWMClass=tekenen-pro\n")
    (wortel / "tekenen.png").write_bytes(b"\x89PNG\r\n\x1a\n0000")
    (wortel / ".DirIcon").symlink_to("tekenen.png")
    (wortel / "AppRun").write_text("#!/bin/sh\n")
    if subprocess.run(["mksquashfs", str(wortel), str(TMP / "app.squashfs"), "-noappend", "-all-root", "-quiet"],
                      capture_output=True).returncode != 0:
        return False
    data = bytearray(pad.read_bytes())
    data[8:11] = b"AI\x02"
    pad.write_bytes(bytes(data) + (TMP / "app.squashfs").read_bytes())
    pad.chmod(0o755)
    return True


bron = TMP / "bron.AppImage"
echt = maak_appimage(bron)
nep_ai = TMP / "nep.AppImage"
nep_ai.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 64)
elf = TMP / "gewoon-programma"
elf.write_bytes(b"\x7fELF\x02\x01\x01\x00\x00\x00\x00" + b"\x00" * 64)
klopt(ai.soort(nep_ai) == 2 and not ai.is_appimage(elf) and not ai.is_appimage(TMP / "weg.AppImage"),
      "een AppImage herkennen (ELF met 'AI' en type 2); een gewoon programma niet")
script = TMP / "installeer.run"
script.write_text("#!/bin/sh\necho hallo\n")
klopt(ai.is_installatiescript(script) and not ai.is_installatiescript(nep_ai)
      and ai.script_opdracht(script)[-2:] == ["bash", str(script.resolve())],
      "een .run-installatiescript: in een terminal met bash (hoeft niet uitvoerbaar te zijn)")
klopt(ai._exec_pad(Path('/a b/c"d$e`f\\g')) == '"/a b/c\\"d\\$e\\`f\\\\g"', "een pad in Exec= staat goed tussen aanhalingstekens")
klopt(ai.slug("Org.KDE Krita!") == "org-kde-krita" and ai.slug("../..") == "programma", "veilige namen voor bestanden")
klopt(ai.lees_info(nep_ai)["naam"] == "nep" and ai.lees_info(TMP / "Krita-5.2.6-x86_64.AppImage")["naam"] == "Krita",
      "zonder iets uit het programma: de naam uit de bestandsnaam (Krita-5.2.6-x86_64 wordt Krita)")
# B128: 'Invoice<U+202E>fdp.AppImage' looks like 'InvoiceegamIppA.pdf': the character that turns it around is shown as a mark.
klopt(ai.lees_info(TMP / "Invoice\u202efdp.AppImage")["naam"] == "Invoice\ufffdfdp" and ai._schoon("Notes\u202efdp") == "Notes\ufffdfdp",
      "B128: a name that turns itself around has a mark in it")

if echt:
    gedownload = TMP / "Tekenen-1.0.AppImage"
    shutil.copy2(bron, gedownload)
    gedownload.chmod(0o644)   # as after a download: not executable yet
    LOG.unlink(missing_ok=True)
    info0 = ai.lees_info(gedownload)
    klopt(info0["naam"] == "Tekenen Pro" and info0["klasse"] == "tekenen-pro" and info0["icoon"] is not None
          and info0["icoon"].read_bytes().startswith(b"\x89PNG"),
          f"reading name, window class and icon from inside the AppImage, while it is not executable ({info0})")
    klopt("appimage gestart" not in log() and not os.access(gedownload, os.X_OK),
          f"reading its name and icon does not run the AppImage or make it executable ({log()!r})")
    if info0.get("tijdelijk"):
        shutil.rmtree(info0["tijdelijk"], ignore_errors=True)
    download = THUIS / "Downloads" / "Tekenen-2.1-x86_64.AppImage"
    shutil.copy2(bron, download)
    os.environ["LANG"] = "nl_NL.UTF-8"
    gelukt, info = ai.installeer(download)
    klopt(gelukt and info["naam"] == "Tekenen Pro NL" and info["id"] == "org-voorbeeld-tekenen" and info["verplaatst"]
          and not download.exists() and info["pad"].is_file() and os.access(info["pad"], os.X_OK),
          f"installeren: naam uit het programma (in jouw taal), verplaatst uit Downloads, uitvoerbaar ({info})")
    starter = configparser.ConfigParser(interpolation=None)
    starter.optionxform = str
    starter.read(info["starter"])
    e = starter["Desktop Entry"]
    klopt(e["Exec"] == f'bugos-appimage start "{info["pad"]}" %U' and e["StartupWMClass"] == "tekenen-pro"
          and e["Categories"] == "Graphics;rm-rf;" and e["Icon"].endswith("icons/org-voorbeeld-tekenen.png")
          and Path(e["Icon"]).is_file() and e[ai.SLEUTEL] == str(info["pad"]),
          "de starter: Exec via bugos-appimage, eigen pictogram, vensterklasse; rare tekens uit de categorie weg")
    klopt([a["id"] for a in ai.lijst()] == ["org-voorbeeld-tekenen"], "lijst: de geïnstalleerde AppImage")
    stick = TMP / "stick"
    stick.mkdir()
    shutil.copy2(bron, stick / "Tekenen-2.2.AppImage")
    gelukt, info2 = ai.installeer(stick / "Tekenen-2.2.AppImage")
    klopt(gelukt and not info2["verplaatst"] and (stick / "Tekenen-2.2.AppImage").exists() and len(ai.lijst()) == 1
          and len(list(ai.apps_map().glob("*.AppImage"))) == 1,
          "van een USB-stick: gekopieerd (de stick blijft heel); een nieuwere versie vervangt de oude")
    LOG.unlink(missing_ok=True)
    klopt(ai.start(info["pad"], ["bestand.png"]), "starten")
    for _ in range(100):
        if "appimage gestart" in log():
            break
        time.sleep(0.05)
    klopt("extract=1 args=bestand.png" in log(), f"zonder FUSE 2: uitgepakt starten (APPIMAGE_EXTRACT_AND_RUN=1) ({log()!r})")

    # The AppDir layout of the AppImage documentation, and the one electron-builder makes: the .desktop file and
    # .DirIcon are links into usr/share. BugOS only looked at the link: a generic icon, and no name (B035).
    PNG = b"\x89PNG\r\n\x1a\n1111"
    ICON = "usr/share/icons/hicolor/256x256/apps/notes.png"

    def linked_appimage(name: str, links: dict[str, str], desktop: str) -> Path:
        """An AppImage in Downloads with the ELF part of the real one: the .desktop file at `desktop`, the icon in
        usr/share, and these links."""
        appdir = TMP / f"appdir-{name}"
        for file, content in ((desktop, b"[Desktop Entry]\nName=Second Notes\nCategories=Office;\nStartupWMClass=notes\n"),
                              (ICON, PNG)):
            (appdir / file).parent.mkdir(parents=True, exist_ok=True)
            (appdir / file).write_bytes(content)
        for link, target in links.items():
            (appdir / link).symlink_to(target)
        subprocess.run(["mksquashfs", str(appdir), str(TMP / f"{name}.squashfs"), "-noappend", "-all-root", "-quiet"],
                       capture_output=True, check=True)
        out = THUIS / "Downloads" / f"{name}-1.0-x86_64.AppImage"
        out.write_bytes(bron.read_bytes()[:ai.squashfs_offset(bron)] + (TMP / f"{name}.squashfs").read_bytes())
        return out

    def installed_as(appimage: Path) -> tuple[str, str, bytes]:
        """(name, window class, the icon's bytes; b"" for the generic icon) in its launcher; then removed again."""
        _ok, got = ai.installeer(appimage)
        d = ai._lees_desktop(got["starter"])
        icon = Path(d["Icon"]).read_bytes() if d["Icon"].startswith("/") else b""
        ai.verwijder(got["id"])
        return d["Name"], d.get("StartupWMClass", ""), icon

    got = installed_as(linked_appimage("documented", {
        "notes.desktop": "usr/share/applications/notes.desktop", "notes.png": ICON, ".DirIcon": "notes.png"},
        "usr/share/applications/notes.desktop"))
    klopt(got == ("Second Notes", "notes", PNG), f"an AppImage with links into usr/share keeps its name, window class and icon ({got})")
    got = installed_as(linked_appimage("electron", {"notes.png": ICON, ".DirIcon": ICON}, "notes.desktop"))
    klopt(got == ("Second Notes", "notes", PNG), f"the layout of electron-builder (.DirIcon -> usr/share/...): its own icon ({got})")
    # A link that leads out of the AppImage is not followed: not with '..', not with a full path, and not through a
    # folder that is a link itself (the .desktop file makes BugOS unpack that one first).
    (TMP / "outside.png").write_bytes(PNG)
    for name, links in {"dots": {".DirIcon": "../" * 12 + str(TMP / "outside.png").lstrip("/")},
                        "absolute": {".DirIcon": str(TMP / "outside.png")},
                        "folder": {"out": str(TMP), "a.desktop": "out", ".DirIcon": "out/outside.png"}}.items():
        got = installed_as(linked_appimage(name, links, "notes.desktop"))
        klopt(got[2] == b"", f"an icon link that leaves the AppImage ({name}) is not used ({got})")
    os.environ["BUGOS_LIBFUSE2"] = str(bron)   # een bestand dat bestaat: dan 'is' FUSE 2 er
    ai.LIBFUSE2 = [str(bron)]
    klopt("APPIMAGE_EXTRACT_AND_RUN" not in ai.omgeving(), "met FUSE 2: gewoon starten")
else:
    print("(no C compiler or squashfs-tools: the test with a real AppImage was skipped)")



def appimage_header(machine: int = 0x3E) -> bytes:
    """The 64-byte ELF header of an AppImage of type 2 for a processor (0x3E: x86-64), without sections."""
    return b"\x7fELF\x02\x01\x01\x00AI\x02" + bytes(5) + struct.pack("<HHI", 2, machine, 1) + bytes(40)


# An AppImage whose inside BugOS cannot read (type 1, or DwarFS instead of squashfs) is named after the file you
# downloaded. It was named after BugOS's own temporary file: each one was called '.nieuw', and the second replaced the
# first (B036).
known = {a["id"] for a in ai.lijst()}
for file_name, inside in (("Paint-1.3.1-x86_64.AppImage", b"DWARFS paint"), ("Photos-2124-x86_64.AppImage", b"DWARFS photos")):
    (THUIS / "Downloads" / file_name).write_bytes(appimage_header() + inside)
    ai.installeer(THUIS / "Downloads" / file_name)
added = [a for a in ai.lijst() if a["id"] not in known]
klopt([(a["naam"], Path(a["pad"]).read_bytes()[64:]) for a in added] == [("Paint", b"DWARFS paint"), ("Photos", b"DWARFS photos")],
      f"two AppImages BugOS cannot look into: each keeps its own name, and both stay ({[a['naam'] for a in added]})")
for a in added:
    ai.verwijder(a["id"])

# A program built for another processor, and a download that stopped half-way, cannot run here. BugOS says so before it
# moves anything, instead of "is installed" (B043).
arm = THUIS / "Downloads" / "Notes-1.8.10-arm64.AppImage"
arm.write_bytes(appimage_header(0xB7) + bytes(1000))   # 0xB7: AArch64
half = THUIS / "Downloads" / "Notes-2.0-x86_64.AppImage"
# An ELF header with one section, and a squashfs right behind it that says it is 400 KB, in a file of 200 KB.
header = bytearray(appimage_header())
struct.pack_into("<Q", header, 0x28, 64)      # e_shoff
struct.pack_into("<HH", header, 0x3A, 64, 1)  # e_shentsize, e_shnum
half.write_bytes(bytes(header) + bytes(64) + b"hsqs" + bytes(36) + struct.pack("<Q", 400_000) + bytes(200_000))
known = [a["id"] for a in ai.lijst()]
klopt(ai.installeer(arm) == (False, "other-processor") and arm.is_file(), "an AppImage for ARM: refused, and it stays in Downloads")
klopt(ai.installeer(half) == (False, "incomplete") and half.is_file(), "half a download: refused, and it stays in Downloads")
klopt([a["id"] for a in ai.lijst()] == known, "neither of them is in the start menu")


def disk_full_at(path: Path) -> None:
    """Writing this file gives the real 'No space left on device'."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    path.symlink_to("/dev/full")


def try_install(appimage: Path):
    try:
        return ai.installeer(appimage)
    except OSError as e:
        return e


def left_behind() -> list[str]:
    return [p.name for folder in (ai.apps_map(), ai.starters_map()) for p in folder.rglob("*") if "nieuw" in p.name]


# The disk is full while an AppImage is installed (B044): the download stays where it was, the version you had is still
# there, and no hidden half copy fills the last of the disk.
paint = THUIS / "Downloads" / "Paint-1.0.AppImage"
paint.write_bytes(appimage_header() + b"DWARFS version 1")
ai.installeer(paint)
paint = THUIS / "Downloads" / "Paint-2.0.AppImage"
paint.write_bytes(appimage_header() + b"DWARFS version 2")
disk_full_at(ai.starters_map() / f"{ai.VOORVOEGSEL}paint.nieuw")
got = try_install(paint)
klopt(got == (False, "geen-ruimte"), f"no room for the start menu entry: 'geen-ruimte' ({got!r})")
klopt(paint.is_file() and (ai.apps_map() / "paint.AppImage").read_bytes().endswith(b"version 1") and not left_behind(),
      f"... and the new download and the old version are both still there, nothing is left behind ({left_behind()})")
stick_file = TMP / "Paint-2.0.AppImage"
stick_file.write_bytes(appimage_header() + b"DWARFS version 2")
disk_full_at(ai.apps_map() / f".nieuw-{os.getpid()}.AppImage")
got = try_install(stick_file)
klopt(got == (False, "geen-ruimte") and stick_file.is_file() and not left_behind(),
      f"no room for a copy from a USB stick: 'geen-ruimte', and no half copy stays on the disk ({got!r}, {left_behind()})")

klopt(ai.installeer(elf) == (False, "geen-appimage"), "installeren van iets dat geen AppImage is: nee")
klopt(not ai.verwijder("../../etc") and not ai.verwijder("bestaat-niet"), "verwijderen: alleen een veilige, bekende naam")

# ------------------------------------------------------------------------------------------- het venster
import bugos_ui  # noqa: E402

app = bugos_ui.maak_app("bugos-programmas-test", "bugos-programmas-test", ["test"])
stap = {}


def until(ready, for_: float = 20) -> bool:
    end = time.monotonic() + for_
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return bool(ready())


def doe(w) -> int:
    w.show()
    app.processEvents()
    until(lambda: getattr(w, "soort", True))      # (the AppImage window reads its file in a thread)
    stap["f"](w)
    w.close()
    return 0


def press(w, button) -> None:
    """Click it, and wait until what it does is ready."""
    button.click()
    until(lambda: getattr(w, "job", None) is None)


bugos_ui.uitvoeren = lambda _a, w: doe(w)
bugos_ui.vraag_ja = lambda *_a, **_k: True


def balk(w, naam: str, titels: tuple[str, str]) -> None:
    """The small-app title bar: the window's name at 14 px, minimize and close, no hairline, nothing above it."""
    from PySide6.QtCore import QPoint
    b = w.titlebar
    titel = b.title.mapTo(w, QPoint(0, 0)) if b.title is not None else None
    knoppen = b.window_buttons
    klopt(isinstance(b, bugos_ui.TitleBar) and b.height() == 38 and not b.line and b.mapTo(w, QPoint(0, 0)) == QPoint(0, 0),
          f"{naam}: its own 38 px title bar on top, no hairline")
    klopt(titel is not None and b.title.text() in titels and titel.x() == 14,
          f"{naam}: the title sits in the bar, 14 px in ({b.title.text() if b.title else None!r})")
    klopt(knoppen.buttons() == [knoppen.min, knoppen.close_]
          and knoppen.mapTo(w, QPoint(0, 0)).x() + knoppen.width() == w.width() - 6,
          f"{naam}: minimize and close, flush right")
    klopt(not [lab for lab in w.findChildren(bugos_ui.QLabel) if lab.text() in titels and lab.isVisible()
               and lab is not b.title],
          f"{naam}: no big page title with the same name any more")
nep("bugos-terminal", 'echo "bugos-terminal $*" >>"$NEP_LOG"\n')
nep("bugos-store", 'echo "store $*" >>"$NEP_LOG"\n')
nep("bugos-quarantaine", 'echo "quarantaine $*" >>"$NEP_LOG"\n')
venster_ai, kopie_ai = laad("bugos_appimage_app", BIN / "bugos-appimage")

if echt:
    tweede = THUIS / "Downloads" / "Tekenen-3.0.AppImage"
    shutil.copy2(bron, tweede)
    tweede.chmod(0o644)   # zoals na een download: nog niet uitvoerbaar

    LOG.unlink(missing_ok=True)

    def stap_appimage(w):
        balk(w, "AppImage", ("Programma installeren", "Install program"))
        klopt(w.soort == "appimage" and "Tekenen Pro NL" in w.titel.text() and w.derde.isVisible(),
              f"venster: AppImage herkend, de naam uit het programma ({w.titel.text()!r})")
        klopt("appimage gestart" not in log() and not os.access(tweede, os.X_OK),
              f"window: before you choose, the AppImage has not run and is not made executable ({log()!r})")
        press(w, w.hoofd)
        klopt(w.geinstalleerd is not None and w.melding.soort == "goed" and "startmenu" in w.melding.tekst.text()
              and w.hoofd.text() == "Openen", f"venster: Installeren, en dan 'staat in je startmenu' ({w.melding.tekst.text()!r})")

    stap["f"] = stap_appimage
    venster_ai.venster(tweede)

    # The program disappeared, or cannot start after all: Open says so instead of closing the window (B043).
    def step_open_fails(w):
        press(w, w.hoofd)
        Path(w.geinstalleerd["pad"]).unlink()
        w.hoofd.click()
        klopt(w.isVisible() and (w.melding.soort, w.melding.tekst.text()) == ("fout", "Openen lukte niet."),
              f"window: Open of an installed program that does not start says so ({w.melding.tekst.text()!r})")

    shutil.copy2(bron, tweede)
    stap["f"] = step_open_fails
    venster_ai.venster(tweede)

def step_disk_full(w):
    press(w, w.hoofd)
    klopt((w.melding.soort, w.melding.tekst.text()) == ("fout", "Je computer is vol. Maak eerst ruimte en probeer het dan "
                                                                "nog eens.") and w.hoofd.isEnabled(),
          f"window: the disk is full: it says so, and you can try again ({w.melding.tekst.text()!r})")


disk_full_at(ai.starters_map() / f"{ai.VOORVOEGSEL}paint.nieuw")
stap["f"] = step_disk_full
venster_ai.venster(paint)
ai.verwijder("paint")

for file, reason in ((arm, "andere processor"), (half, "kapot of niet helemaal gedownload")):
    def step_refused(w):
        for button in (w.hoofd, w.tweede):   # Install, Just open
            w.melding.zet("")
            press(w, button)
            klopt(w.isVisible() and w.geinstalleerd is None and w.melding.soort == "fout" and reason in w.melding.tekst.text(),
                  f"window: {file.name}, {button.text()}: says what is wrong ({w.melding.tekst.text()!r})")

    stap["f"] = step_refused
    venster_ai.venster(file)

LOG.unlink(missing_ok=True)


def stap_script(w):
    balk(w, "AppImage (script)", ("Programma installeren", "Install program"))
    klopt(w.soort == "script" and not w.derde.isVisible(), "venster: een .run-installatiescript herkend")
    w.hoofd.click()
    eind = time.monotonic() + 5
    while "bugos-terminal" not in log() and time.monotonic() < eind:
        time.sleep(0.05)
    klopt(f"bugos-terminal --hold -e bash {script.resolve()}" in log(),
          "venster: het script opent in de Terminal van BugOS (die blijft open tot je hem sluit)")


stap["f"] = stap_script
venster_ai.venster(script)


def step_turned(w):
    texts = [x.text() for x in w.findChildren(bugos_ui.QLabel)]
    klopt("Invoice_\ufffdfdp.run" in texts and not [x for x in texts if "\u202e" in x],
          f"B128: window: a name that turns itself around ('Invoice_nur.pdf') has a mark in it ({ascii(texts)})")


turned = TMP / "Invoice_\u202efdp.run"
turned.write_text(script.read_text())
stap["f"] = step_turned
venster_ai.venster(turned)


def stap_onbekend(w):
    klopt(w.soort == "onbekend" and not w.tweede.isVisible() and w.hoofd.text() in ("Kijk in de Winkel", "Look in the Store"),
          "venster: een onbekend bestand: uitleg en de Winkel, niets uitvoeren")


stap["f"] = stap_onbekend
venster_ai.venster(elf)

# B736: a big program from a USB stick, and a network drive that is off. The window stood still until the copy was there (a minute is nothing
# special), or did not come at all.
import bugos_files_silent as silent  # noqa: E402
from fake_silent_drive import SilentDrive  # noqa: E402

big = TMP / "Big-1.0.AppImage"
big.write_bytes(appimage_header() + bytes(20 << 20))
ai.RUN_FROM = str(TMP / "var-tmp")
Path(ai.RUN_FROM).mkdir()
told: list[int] = []
got = ai.installeer(big, told.append)
klopt(got[0] and told == sorted(told) and told[-1] == big.stat().st_size and len(told) > 3 and big.exists(), f"B736: it says how far the copy is ({told})")
ai.verwijder("big")
(ai.apps_map() / ".nieuw-999999999.AppImage").write_text("half")         # (of an installation that was cut off)
got = ai.installeer(big, None, lambda: True)
klopt(got == (False, "stopped") and big.exists() and not left_behind() and not [a for a in ai.lijst() if a["id"] == "big"],
      f"B736: it can be stopped, and nothing of it stays ({got}, {left_behind()})")
maak_uitvoerbaar, ai.maak_uitvoerbaar = ai.maak_uitvoerbaar, lambda path: path.name != big.name or ai.RUN_FROM in str(path) and maak_uitvoerbaar(path)
big.chmod(0o644)
old = Path(ai.RUN_FROM) / "bugos-appimage-run-old"
old.mkdir()
os.utime(old, (1, 1))
Popen = subprocess.Popen
subprocess.Popen = lambda command, **_k: told.append(command)
klopt(ai.start(big, ["a"], told.append) and Path(told[-1][0]).is_relative_to(ai.RUN_FROM) and told[-1][1] == "a" and not old.exists()
      and os.access(told[-1][0], os.X_OK), f"B736: one that cannot be made executable (a stick with FAT) runs from a copy on the disk ({told[-1]})")
subprocess.Popen = Popen

NAS = TMP / "nas"
NAS.mkdir()
shutil.copy(big, NAS / "Big-1.0.AppImage")
drive = SilentDrive(NAS, TMP / "proc736")
drive.start()
drive.mount()
silent.SLEEPS, sleeps = 0.8, silent.SLEEPS
WAITS, SILENT = "Wachten op de schijf…", "'Big-1.0.AppImage' staat op een schijf die niet reageert."
windows: list = []
bugos_ui.uitvoeren = lambda _a, w: windows.append(w) or w.show() or 0
_open = ai._copy
hold = threading.Event()


def slow_copy(source, to, progress, stop) -> None:
    """A slow drive: half of it, and then nothing for a while."""
    to.write_bytes(b"half")
    progress(10 << 20)
    hold.wait(20)
    if stop():
        raise ai.Stopped
    _open(source, to, progress, stop)


def message(w) -> tuple[str, str]:
    return ("", "") if w.melding.isHidden() else (w.melding.soort, w.melding.tekst.text())


drive.on.clear()
drive.questions.clear()
began = time.monotonic()
klopt(venster_ai.main([str(NAS / "Big-1.0.AppImage")]) == 0 and windows, "B736: there is a window")
w = windows.pop()
took, first = time.monotonic() - began, (message(w), w.titel.text(), w.hoofd.isVisible(), w.sluit.isVisible())
klopt(took < 1.5 and first == (("bezig", WAITS), "Big-1.0.AppImage", False, True) and until(lambda: message(w) == ("let_op", SILENT)) and not drive.questions,
      f"B736: a program on a drive that does not answer: the window comes, and says so ({took:.1f} s, {first}, {message(w)}, asked {drive.questions})")
drive.on.set()
klopt(until(lambda: w.soort) and message(w) == ("", "") and w.titel.text() == "Big installeren?" and w.hoofd.isVisible() and w.hoofd.isEnabled(),
      f"B736: and it goes on by itself when the drive answers ({w.titel.text()!r}, {message(w)})")

ai._copy = slow_copy
w.hoofd.click()
first = message(w)
klopt(first == ("bezig", "Bezig met installeren…") and not w.hoofd.isEnabled() and until(lambda: message(w)[1] == "Bezig met installeren… 49%"),
      f"B736: a slow copy: the window goes on, and says how far it is ({first}, {message(w)})")
drive.on.clear()
klopt(until(lambda: message(w) == ("bezig", WAITS)) and not drive.questions, f"B736: the drive goes off halfway: it says what it waits for ({message(w)})")
drive.on.set()
hold.set()
klopt(until(lambda: w.job is None) and w.titel.text() == "Big is geïnstalleerd" and message(w) == ("goed", "Je vindt Big in het startmenu."),
      f"B736: and when it is back the program is installed ({w.titel.text()!r}, {message(w)})")
w.close()
ai.verwijder("big")

hold.clear()
venster_ai.venster(NAS / "Big-1.0.AppImage")
w = windows.pop()
w.hoofd.click()
threading.Timer(0.3, hold.set).start()
began = time.monotonic()
w.close()
took = time.monotonic() - began
klopt(took < 1.5 and not left_behind() and not [a for a in ai.lijst() if a["id"] == "big"], f"B736: Cancel while it installs: nothing of it stays ({took:.1f} s, {left_behind()})")

hold.clear()
venster_ai.venster(NAS / "Big-1.0.AppImage")
w = windows.pop()
told.clear()
subprocess.Popen = lambda command, **_k: told.append(command)
w.tweede.click()
first = message(w)
hold.set()
klopt(first == ("bezig", "Bezig met openen…") and until(lambda: not w.isVisible()) and told and Path(told[-1][0]).is_relative_to(ai.RUN_FROM),
      f"B736: Just open: the same ({first}, {told})")
subprocess.Popen = Popen


def no_room(*_a) -> None:
    raise OSError(errno.ENOSPC, "No space left on device")


def gone(*_a) -> None:
    drive.error = errno.EHOSTDOWN
    raise OSError(errno.EIO, "Input/output error")


for ai._copy, answer in ((no_room, "Je computer is vol. Maak eerst ruimte en probeer het dan nog eens."), (gone, SILENT)):
    venster_ai.venster(NAS / "Big-1.0.AppImage")
    w = windows.pop()
    for button in (w.hoofd, w.tweede):
        press(w, button)
        klopt(message(w) == ("fout", answer) and w.isVisible() and button.isEnabled(), f"B736: {button.text()}: why it did not work ({message(w)})")
        drive.error = 0
    w.close()
ai._copy, ai.maak_uitvoerbaar, silent.SLEEPS = _open, maak_uitvoerbaar, sleeps
drive.stop()
bugos_ui.uitvoeren = lambda _a, w: doe(w)

r = subprocess.run([sys.executable, str(kopie_ai), "lijst"], capture_output=True, text=True)
klopt(r.returncode == 0 and (not echt or "org-voorbeeld-tekenen\tTekenen Pro NL" in r.stdout), f"terminal: lijst ({r.stdout!r})")
r = subprocess.run([sys.executable, str(kopie_ai), "onzin"], capture_output=True, text=True)
klopt(r.returncode == 2, "terminal: iets onbekends: de uitleg (code 2)")

# ============================================================================================= Windows
import bugos_kiezer  # noqa: E402
import bugos_windows as w  # noqa: E402

WINE_WITH_LIST = r'''echo "wine WINEPREFIX=$WINEPREFIX $*" >>"$NEP_LOG"
if [ "$1 $2" = "uninstaller --list" ]; then
    printf '{90160000-008C-0000-1000-0000000FF1CE}|||Notepad++ (64-bit)\nZoom|||Zoom\nkapotte regel\n'
    printf 'Mozilla Firefox 140.0 (x64 nl)|||Mozilla Firefox (x64 nl)\n%s|||Baldur%ss Gate\n' "Baldur's Gate_is1" "'"
    printf 'R&D [beta]; v2|||R&D Tool\n-rf|||Dash\n'
fi
'''
nep("wine", WINE_WITH_LIST)
nep("winetricks", r'''echo "winetricks WINEPREFIX=$WINEPREFIX $*" >>"$NEP_LOG"
[ "$2" = dotnet48 ] && exit 1
echo "$2" >>"$WINEPREFIX/winetricks.log"
''')
klopt(w.programmas() == [], "nog geen Windows-map: geen programma's (en Wine niet gestart)")
(w.prefix() / "drive_c").mkdir(parents=True)
(w.prefix() / "system.reg").write_text("")
lijst = w.programmas()
# B063: a program chooses its own key, with any character in it. Each one is in the list: one that was left out could
# not be removed, and was deleted together with the "last" program.
klopt([p["naam"] for p in lijst] == ["Baldur's Gate", "Dash", "Mozilla Firefox (x64 nl)", "Notepad++ (64-bit)",
                                     "R&D Tool", "Zoom"],
      f"the list from Wine's uninstaller has every program, also with brackets, ' or & in its key ({lijst})")
# B066: the parts of Wine that 'uninstaller --list' starts keep running for as long as any Windows program does, and hold
# on to its output. The list does not wait for them.
nep("wine", 'if [ "$1 $2" = "uninstaller --list" ]; then echo "Zoom|||Zoom" >&2; sleep 8 & fi')
_start = time.monotonic()
_l = [p["naam"] for p in w.programmas()]
_took = time.monotonic() - _start
klopt(_l == ["Zoom"] and _took < 4, f"B066: the list does not wait for other parts of Wine ({_l}, {_took:.1f} s)")
nep("wine", WINE_WITH_LIST)
# The key is one argument for Wine, never a piece of a shell command. Not a key: nothing, or a path in the registry.
klopt(all(w.verwijder_opdracht(k) == [w.WINE, "uninstaller", "--remove", k] for k in (
          "{90160000-008C-0000-1000-0000000FF1CE}", "Mozilla Firefox 140.0 (x64 nl)", "Baldur's Gate_is1",
          "R&D [beta]; v2", "-rf")) and w.verwijder_opdracht("") is None and w.verwijder_opdracht("a\\b") is None,
      "remove: any key goes to Wine's uninstaller as one argument; an empty one or a path does not")
klopt(w.onderdeel_opdracht("rm") is None and w.onderdeel_opdracht("vcrun2022") == [w.WINETRICKS, "-q", "vcrun2022"],
      "onderdelen: alleen de bekende namen gaan naar winetricks, zonder vragen (-q)")
klopt(w.installeer_onderdeel("vcrun2022") == (True, "") and w.onderdelen_erop() == {"vcrun2022"}
      and f"WINEPREFIX={w.prefix()} -q vcrun2022" in log(),
      "een onderdeel toevoegen: in de Windows-map van BugOS; daarna staat het erop")
klopt(w.installeer_onderdeel("dotnet48") == (False, "mislukt"), "een onderdeel dat niet lukt: 'mislukt'")
# office_aan (Welkom, bugos-windows office aan, bugos-exe) zet de vaste apps neer: Word, Excel, PowerPoint, Outlook,
# OneDrive en Teams. De andere apps van Microsoft 365 installeer je los in de Winkel (tools/test_store_m365.py).
_m365 = sorted(f"bugos-m365-{a.sleutel}" for a in w.OFFICE if a.kern)
klopt(not w.office_staat() and len(w.office_aan()) == 6 and w.office_staat()
      and sorted(p.stem for p in (THUIS / ".local/share/applications").glob("bugos-m365-*.desktop")) == _m365,
      f"Microsoft 365 in het startmenu: Word, Excel, PowerPoint, Outlook, OneDrive en Teams ({_m365})")
word = configparser.ConfigParser(interpolation=None)
word.optionxform = str
word.read(THUIS / ".local/share/applications/bugos-m365-word.desktop")
klopt(word["Desktop Entry"]["Exec"] == "bugos-webapp https://word.cloud.microsoft/"
      and word["Desktop Entry"]["Categories"] == "Office;", "Word: een web-app via bugos-webapp, bij Kantoor")
# De pictogrammen staan in tools/icons/apps.py (EIGEN); tools/icons/make.py maakt er het BugOS-thema van, en de stap
# 'Ontwerptaal is bijgewerkt' in build.yml faalt als het thema in de repo daar niet bij past. Dus: staat elk pictogram
# in EIGEN, dan staat het ook in het thema.
sys.path.insert(0, str(ROOT / "tools" / "icons"))
try:
    import apps as icoon_apps  # noqa: E402
finally:
    sys.path.remove(str(ROOT / "tools" / "icons"))   # alleen voor deze import (daar staan ook base.py en settings.py)

klopt(word["Desktop Entry"]["Icon"] == "bugos-m365-word" and all(a.icoon in icoon_apps.EIGEN for a in w.OFFICE),
      "Microsoft 365: eigen, duidelijke pictogrammen (in het BugOS-thema)")
# Een oude starter (met het oude pictogram) wordt bij het inloggen bijgewerkt; zonder Microsoft 365 gebeurt er niets.
_oud = THUIS / ".local/share/applications/bugos-m365-word.desktop"
_oud.write_text(_oud.read_text().replace("Icon=bugos-m365-word", "Icon=x-office-document"))
klopt(w.office_bijwerken() and "Icon=bugos-m365-word" in _oud.read_text() and not w.office_bijwerken(),
      "Microsoft 365: oude starters krijgen bij het inloggen de nieuwe pictogrammen (één keer)")
w.office_uit()
klopt(not w.office_staat() and not list((THUIS / ".local/share/applications").glob("bugos-m365-*")),
      "Microsoft 365 uit het startmenu")
klopt(not w.office_bijwerken() and not list((THUIS / ".local/share/applications").glob("bugos-m365-*")),
      "bijwerken zet Microsoft 365 niet aan als het uit staat")
klopt(w.is_office_installatie("OfficeSetup.exe") and w.is_office_installatie("Setup.X64.nl-nl_O365ProPlusRetail.exe")
      and not w.is_office_installatie("LibreOffice_25.2.0_Win_x86-64.msi") and not w.is_office_installatie("spel.exe"),
      "het installatieprogramma van Office herkennen (niet LibreOffice)")

# Settings > Apps and gaming > Windows apps: the one page for Windows programs ('bugos-windows' opens it).
nep("bugos-exe", 'echo "exe $*" >>"$NEP_LOG"\n')
venster_w, kopie_w = laad("bugos_windows_app", BIN / "bugos-windows")
import bugos_settings_wine as sw  # noqa: E402
import bugos_settings_windows_vm as sp  # noqa: E402

sw.BUGOS_WINDOWS = kopie_w   # the copy that finds the modules in this repository


def wait_for(condition, seconds: float = 10) -> bool:
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    return condition()


def rows(v) -> list:
    """The rows under 'Installed', as the page shows them now."""
    items = [v.programs_card.lay.itemAt(i).widget() for i in range(v.programs_card.lay.count())]
    return [r for r in items if isinstance(r, bugos_ui.Rij)]


def titles(v) -> list[str]:
    return [r.titel.text() for r in rows(v)]


def open_page():
    page = sp.WindowsAppsPage(None)
    page.resize(900, 900)
    page.show()
    page.ververs()
    return page


def messages(page) -> list[str]:
    said: list[str] = []
    page.melding.toon = lambda text, kind="info", **_k: said.append(f"{kind}: {text}")
    return said


v = open_page()
said = messages(v)
wait_for(lambda: len(rows(v)) > 1)
namen = titles(v)
klopt(any("Notepad++" in n for n in namen) and any("Zoom" in n for n in namen),
      f"page: your Windows programs ({namen})")
shown = {name: (not add.isHidden(), not there.isHidden()) for name, (_row, add, there) in v.component_rows.items()}
klopt(shown.pop("vcrun2022") == (False, True) and set(shown.values()) == {(True, False)},
      "page: Visual C++ is installed, the rest can be added")
klopt(not any(row.isVisibleTo(v) for row, _a, _t in v.component_rows.values()) and not v.drive_row.isVisibleTo(v),
      "page: components, drive C: and reset are closed under Advanced")
v.advanced_row.geklikt.emit()
klopt(all(row.isVisibleTo(v) for row, _a, _t in v.component_rows.values()) and v.drive_row.isVisibleTo(v)
      and v.reset_row.isVisibleTo(v), "page: Advanced opens them")
v.component_rows["corefonts"][1].click()
klopt(wait_for(lambda: not v.adding, 20) and said[-1].startswith("goed") and "corefonts" in w.onderdelen_erop(),
      f"page: adding a component works ({said})")
v.office.click()
app.processEvents()
klopt(w.office_staat(), "page: the switch puts Microsoft 365 in Start")
v.office.click()
app.processEvents()
klopt(not w.office_staat(), "page: and takes it out again")
# A full disk (B056): no file can get any content now. The switch goes back off, and the page says why.
limit, most = resource.getrlimit(resource.RLIMIT_FSIZE)
resource.setrlimit(resource.RLIMIT_FSIZE, (0, most))
try:
    v.office.click()
    app.processEvents()
finally:
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, most))
klopt(said[-1].startswith("fout") and not v.office.isChecked() and not w.office_app_staat("word"),
      f"page: Microsoft 365 on a full disk: the switch is off again, with a message ({said[-1]!r})")
v.close()

# B066: Wine needs seconds to answer, longer when it has to start. The page does not wait for it: it shows at once, with
# the programs in Wine's registry files or "Loading…", and takes Wine's own list when that comes. This Wine answers when
# the file ANSWER is there.
ANSWER, WINE_LIST = TMP / "wine-answers", TMP / "wine-list"
nep("wine", f'''if [ "$1 $2" = "uninstaller --list" ]; then
    for _ in $(seq 160); do [ -e "{ANSWER}" ] && break; sleep 0.05; done
    cat "{WINE_LIST}"
fi''')


def registry(*names: str) -> None:
    """Wine's registry file with these programs in 'Programs and Features'."""
    (w.prefix() / "system.reg").write_text("WINE REGISTRY Version 2\n\n" + "".join(
        f'[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\{n}] 1765000000\n"DisplayName"="{n}"\n\n'
        for n in names))


registry()
WINE_LIST.write_text("")
v = open_page()
klopt(titles(v) in (["Laden…"], ["Loading…"]),
      f"B066: page: shown before Wine has answered, with 'Loading…' and not 'No Windows apps yet' ({titles(v)})")
ANSWER.touch()
klopt(wait_for(lambda: titles(v) in (["Nog geen Windows-apps"], ["No Windows apps yet"])),
      f"B066: page: 'No Windows apps yet' only when Wine says so ({titles(v)})")
v.close()

ANSWER.unlink(missing_ok=True)
registry("Alpha")
WINE_LIST.write_text("Alpha|||Alpha\nBeta|||Beta\n")
v = open_page()
klopt(titles(v) == ["Alpha"], f"B066: page: the programs in the registry files are there at once ({titles(v)})")
ANSWER.touch()
klopt(wait_for(lambda: titles(v) == ["Alpha", "Beta"]),
      f"B066: page: then Wine's own list, with a program that is not in the registry files yet ({titles(v)})")
# Uninstall runs the one uninstall window of bugos-windows and drops the program when that says it is gone.
fake_uninstall = TMP / "fake-uninstall.py"
fake_uninstall.write_text(f"import sys\nopen({str(WINE_LIST)!r}, 'w').write('Beta|||Beta\\n')\n"
                          f"open({str(TMP / 'uninstall-args')!r}, 'w').write(' '.join(sys.argv[1:]))\n")
sw.BUGOS_WINDOWS = fake_uninstall
said = messages(v)
registry("Beta")
buttons = [b for b in rows(v)[0].findChildren(bugos_ui.Knop) if b.text() in ("Verwijderen", "Uninstall")]
buttons[0].click()
klopt(wait_for(lambda: titles(v) == ["Beta"]) and (TMP / "uninstall-args").read_text() == "uninstall Alpha"
      and said[-1].startswith("goed"), f"page: Uninstall removes the program from the list ({titles(v)}, {said})")
sw.BUGOS_WINDOWS = kopie_w
v.close()

# B254: "Choose file…" opens the file you choose with bugos-exe. When that is done, the list is read again. This
# bugos-exe installs a program when the file of its name is there.
nep("bugos-exe", f'''for _ in $(seq 200); do [ -e "{TMP}/go-$(basename "$1")" ] && break; sleep 0.05; done
n="$(basename "$1" .exe)"; echo "$n|||$n" >>"{WINE_LIST}"''')
chosen = []
choose = bugos_kiezer.kies_bestand
bugos_kiezer.kies_bestand = lambda *_a, **_k: chosen.pop(0)
WINE_LIST.write_text("Alpha|||Alpha\n")
v = open_page()
chosen.extend([str(TMP / "Gamma.exe"), str(TMP / "Delta.exe"), None])
wait_for(lambda: titles(v) == ["Alpha"])
for _ in range(3):   # the last time you choose nothing
    v.install.click()
(TMP / "go-Gamma.exe").touch()
klopt(wait_for(lambda: titles(v) == ["Alpha", "Gamma"]),
      f"B254: page: a program that you installed from the page is in the list when that is done ({titles(v)})")
v.close()
bugos_kiezer.kies_bestand = choose
(TMP / "go-Delta.exe").touch()
klopt(wait_for(lambda: "Delta" in WINE_LIST.read_text()), "B254: page: an install goes on when you leave the page")
nep("bugos-exe", 'echo "exe $*" >>"$NEP_LOG"\n')
nep("wine", WINE_WITH_LIST)
# 'bugos-windows' itself opens that page (components: at the Microsoft components).
nep("bugos-settings", 'echo "settings $*" >>"$NEP_LOG"\n')
for extra, want in (([], "settings windows-apps"),
                    (["components"], "settings windows-apps --setting microsoft-visual-c-2015-2022")):
    LOG.unlink(missing_ok=True)
    r = subprocess.run([sys.executable, str(kopie_w), *extra], capture_output=True, text=True)
    klopt(r.returncode == 0 and log().strip() == want, f"bugos-windows {' '.join(extra)}: {want} ({log().strip()!r})")
oud = w.opnieuw_beginnen()
klopt(oud is not None and oud.exists() and (oud / "system.reg").exists() and not w.prefix().exists(),
      "opnieuw beginnen: de oude Windows-map blijft bewaard, er komt een nieuwe")
r = subprocess.run([sys.executable, str(kopie_w), "office", "aan"], capture_output=True, text=True)
klopt(r.returncode == 0 and w.office_staat(), "terminal: bugos-windows office aan")
w.office_uit()

# ============================================================================================= bugos-webapp
WEBAPP = BIN / "bugos-webapp"


def webapp(gekozen: str, geinstalleerd: list[str], adres: str = "https://www.office.com/launch/word") -> str:
    LOG.unlink(missing_ok=True)
    nep("bugos-browser", f'[ "$1" = status ] && echo "{gekozen}"\n')
    nep("flatpak", f'''if [ "$1" = info ]; then case " {' '.join(geinstalleerd)} " in *" $2 "*) exit 0 ;; esac; exit 1; fi
echo "flatpak $*" >>"$NEP_LOG"\n''')
    nep("xdg-open", 'echo "xdg-open $*" >>"$NEP_LOG"\n')
    r = subprocess.run(["bash", str(WEBAPP), adres], capture_output=True, text=True)
    return (log().strip() or r.stderr.strip())


klopt(webapp("com.microsoft.Edge", ["com.microsoft.Edge"]) == "flatpak run com.microsoft.Edge --app=https://www.office.com/launch/word",
      "web-app: de gekozen browser (Edge) in een app-venster")
klopt(webapp("org.mozilla.firefox", ["org.mozilla.firefox", "com.google.Chrome"]).startswith("flatpak run com.google.Chrome --app="),
      "web-app: Firefox gekozen maar Chrome is er ook: Chrome voor het app-venster")
klopt(webapp("org.mozilla.firefox", ["org.mozilla.firefox"]) == "flatpak run org.mozilla.firefox --new-window https://www.office.com/launch/word",
      "web-app: alleen Firefox: een nieuw venster")
klopt(webapp("", []) == "xdg-open https://www.office.com/launch/word", "web-app: geen browser bekend: gewoon openen")
klopt(webapp("", [], "https://x.nl/$(id)").startswith("Gebruik") and webapp("", [], "file:///etc/passwd").startswith("Gebruik"),
      "web-app: alleen een gewoon https-adres")

# ============================================================================================= Instellingen en Bestanden
import bugos_settings_apps as sa  # noqa: E402

(w.prefix()).mkdir(parents=True, exist_ok=True)
(w.prefix() / "system.reg").write_text("")
andere = sa.andere_apps()
soorten = sorted({a["soort"] for a in andere})
klopt(soorten == (["appimage", "windows"] if echt else ["windows"]) and any(a["naam"] == "Zoom" for a in andere),
      f"Instellingen > Geïnstalleerde apps: ook AppImages en Windows-programma's ({[a['naam'] for a in andere]})")
import bugos_files_bewerken as fb  # noqa: E402

klopt(fb.eigen_opener(Path("x.AppImage")) == "bugos-appimage" and fb.eigen_opener(Path("y.run")) == "bugos-appimage"
      and fb.eigen_opener(Path("z.BAT")) == "bugos-exe" and fb.eigen_opener(Path("s.lnk")) == "bugos-exe"
      and fb.eigen_opener(Path("doc.txt")) is None, "Bestanden: .AppImage en .run naar bugos-appimage, .bat en .lnk naar bugos-exe")
mime = (ROOT / "system_files/etc/xdg/kde-mimeapps.list").read_text()
klopt("application/vnd.appimage=bugos-appimage.desktop" in mime and "application/x-makeself=bugos-appimage.desktop" in mime,
      "dubbelklik op een AppImage of .run: bugos-appimage")
klopt("fuse-libs" in (ROOT / "build_files/packages.txt").read_text().split(), "FUSE 2 zit in het image (fuse-libs)")
klopt("squashfs-tools" in (ROOT / "build_files/packages.txt").read_text().split(),
      "unsquashfs is in the image (squashfs-tools): an AppImage's name and icon are read without running it")
for naam in ("bugos-appimage", "bugos-windows", "bugos-webapp"):
    klopt(os.access(BIN / naam, os.X_OK), f"{naam} is uitvoerbaar")

# ================================================================== Windows programs: .msi, starters, removing (2026-12)
# A fake Wine with an .msi program (Bug Tool), an Inno one (Bug Inno) and the parts of Wine itself. 'msiexec /x' and
# 'uninstaller --remove' remove the program and its shortcut (.lnk), like the real uninstallers.
MSI_KEY = "{3D786F2B-9FEB-4795-BDBF-487A37D51224}"
INNO_KEY = "BugInno_is1"
nep("wine", r'''echo "wine $*" >>"$NEP_LOG"
if [ "$1 $2" = "uninstaller --list" ]; then
    [ -e "$WINEPREFIX/weg-msi" ] || echo "''' + MSI_KEY + r'''|||Bug Tool"
    [ -e "$WINEPREFIX/weg-inno" ] || echo "''' + INNO_KEY + r'''|||Bug Inno"
    printf '{A1}|||Wine Mono Windows Support\n{A2}|||Wine Gecko (32-bit)\n'
elif [ "$1 $2" = "msiexec /x" ]; then
    touch "$WINEPREFIX/weg-msi"; rm -f "$WINEPREFIX/drive_c/ProgramData/Microsoft/Windows/Start Menu/Programs/Bug Tool/Bug Tool.lnk"
elif [ "$1 $2" = "uninstaller --remove" ]; then
    touch "$WINEPREFIX/weg-inno"
fi
''')
(w.prefix() / "drive_c").mkdir(parents=True, exist_ok=True)
(w.prefix() / "system.reg").write_text(
    "WINE REGISTRY Version 2\n\n"
    f"[Software\\\\Wow6432Node\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\{MSI_KEY}] 1765000000\n"
    '"DisplayName"="Bug Tool"\n"UninstallString"="MsiExec.exe /I' + MSI_KEY + '"\n"WindowsInstaller"=dword:00000001\n\n'
    f"[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\{INNO_KEY}] 1765000000\n"
    '"DisplayName"="Bug Inno"\n"UninstallString"="\\"C:\\\\Program Files\\\\Bug Inno\\\\unins000.exe\\""\n')
klopt([p["naam"] for p in w.programmas()] == ["Bug Inno", "Bug Tool"],
      "Windows programs: Wine Mono and Wine Gecko (parts of Wine itself) are not in the list")
_wine = (NEP / "wine").read_text()
nep("wine", "exit 1")
klopt([p["naam"] for p in w.programmas()] == ["Bug Inno", "Bug Tool"],
      "B066: Wine gives no answer: the list from its registry files, not an empty one")
(NEP / "wine").write_text(_wine)
klopt(w.is_msi(MSI_KEY) and not w.is_msi(INNO_KEY) and not w.is_msi("{00000000-0000-0000-0000-000000000000}"),
      "is_msi: 'WindowsInstaller'=1 in the program's registry entry (also under Wow6432Node)")
klopt(w.verwijder_opdracht(MSI_KEY) == [w.WINE, "msiexec", "/x", MSI_KEY, "/qb"]
      and w.verwijder_opdracht(INNO_KEY) == [w.WINE, "uninstaller", "--remove", INNO_KEY],
      "remove an .msi program with msiexec /x /qb (not its setup wizard again); others with Wine's uninstaller")

# The starters Wine writes: in the start menu and on the desktop. Exec as Wine writes it (backslashes doubled twice).
APPS = THUIS / ".local/share/applications/wine/Programs"
MENU = w.prefix() / "drive_c/ProgramData/Microsoft/Windows/Start Menu/Programs"


def wine_starter(pad: Path, naam: str, lnk: str, wineprefix: Path | None = None) -> Path:
    pad.parent.mkdir(parents=True, exist_ok=True)
    exec_ = f'env "WINEPREFIX={wineprefix or w.prefix()}" wine "{lnk}"'.replace("\\", "\\\\\\\\")
    pad.write_text(f"[Desktop Entry]\nName={naam}\nExec={exec_}\nType=Application\nIcon=x\n")
    return pad


LNK_TOOL = "C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\\Bug Tool\\Bug Tool.lnk"
tool = wine_starter(APPS / "Bug Tool/Bug Tool.desktop", "Bug Tool", LNK_TOOL)
tool_weg = wine_starter(APPS / "Bug Tool/Uninstall Bug Tool.desktop", "Uninstall Bug Tool",
                        LNK_TOOL.replace("Bug Tool.lnk", "Uninstall Bug Tool.lnk"))
bureau = wine_starter(THUIS / "Desktop/Bug Tool.desktop", "Bug Tool", "C:\\users\\Public\\Desktop\\Bug Tool.lnk")
npp = wine_starter(APPS / "Notepad++.desktop", "Notepad++", "C:\\PROGRAMDATA\\Microsoft\\Windows\\START MENU\\Programs\\Notepad++.lnk")
ander = wine_starter(APPS / "Ander/Ander.desktop", "Ander", "C:\\Ander.lnk", TMP / "andere-prefix")
(MENU / "Bug Tool").mkdir(parents=True, exist_ok=True)
(MENU / "Bug Tool/Bug Tool.lnk").write_text("lnk")
(MENU / "Notepad++.lnk").write_text("lnk")   # other capitals than in the starter: Windows does not care
klopt(w.starter_voor("Bug Tool") == tool and w.starter_voor("Notepad++ (64-bit x64)") == npp
      and w.starter_voor("Uninstall") is None and w.starter_voor("Zzz") is None,
      "starter_voor: the program's own starter (same name, or the longest name it starts with), never its uninstaller")
klopt(w._lnk_van(tool) == MENU / "Bug Tool/Bug Tool.lnk" and w._lnk_van(ander) is None,
      "_lnk_van: the shortcut on the C: drive of BugOS's Windows folder; a starter of another Wine folder: None")

LOG.write_text("")
klopt(w.verwijder(MSI_KEY) and "wine msiexec /x " + MSI_KEY + " /qb" in log(),
      "remove an .msi program: msiexec /x, and afterwards it is gone from the list")
klopt(not tool.exists() and not tool_weg.exists() and not bureau.exists() and not (APPS / "Bug Tool").exists(),
      "removed: its starters (start menu and desktop) are gone right away, and its empty start-menu folder")
klopt(npp.exists() and ander.exists(),
      "removed: a starter whose shortcut still exists (other capitals) and one of another Wine folder stay")
start = time.monotonic()
klopt(w.verwijder(INNO_KEY, wacht_s=30) and "wine uninstaller --remove " + INNO_KEY in log()
      and time.monotonic() - start < 25, "remove an Inno program: Wine's uninstaller, then it is gone")
klopt(not w.verwijder("") and not w.verwijder("a\\b"), "remove: nothing for an empty key or a path in the registry")

# A program with an ü or ® in its name (review 2026-12): 'wine uninstaller --list' writes names in the Windows ANSI
# code page (CP1252), on stderr, not in UTF-8. That broke the whole list of My apps and every uninstall afterwards.
nep("wine", r'''echo "wine $*" >>"$NEP_LOG"
if [ "$1 $2" = "uninstaller --list" ]; then
    [ -e "$WINEPREFIX/weg-msi" ] || echo "''' + MSI_KEY + r'''|||Bug Tool"
    printf '{FAB7E2F3-0000-4000-8000-000000000001}|||B\374gt\366\366l Pr\366\n{FAB7E2F3-0000-4000-8000-000000000002}|||Intel\256 Tool\n' >&2
    printf 'Caf\303\251 UTF\n' >&2
elif [ "$1 $2" = "msiexec /x" ]; then
    touch "$WINEPREFIX/weg-msi"
elif [ "$1 $2" = "reg query" ]; then
    case "$3" in *Wow6432Node*"{11111111-2222-3333-4444-555555555555}") printf '\r\nHKEY_LOCAL_MACHINE\\x\r\n    WindowsInstaller    REG_DWORD    0x1\r\n\r\n'; exit 0 ;; esac
    echo "reg: Unable to find the specified registry key" >&2; exit 1
fi
''')
(w.prefix() / "weg-msi").unlink(missing_ok=True)
# Right after an install Wine has not written the program's entry to system.reg yet (it is only in Wine's memory, test
# 2026-12): then is_msi asks the running Wine, so it is still removed with msiexec /x, not with its setup wizard.
LOG.write_text("")
klopt(w.is_msi("{11111111-2222-3333-4444-555555555555}") and "wine reg query HKLM" in log()
      and not w.is_msi("{22222222-2222-3333-4444-555555555555}"),
      "is_msi: an entry that is not in system.reg yet is asked from the running Wine (wine reg query)")
LOG.write_text("")
klopt(w.is_msi(MSI_KEY) and not w.is_msi(INNO_KEY) and "reg query" not in log(),
      "is_msi: an entry in the registry files starts no Wine")
namen = [p["naam"] for p in w.programmas()]
klopt(namen == ["Bug Tool", "Bügtööl Prö", "Intel® Tool"], f"Windows programs: CP1252 names read right ({namen})")
klopt(w.als_tekst("Caf\u00e9 \u00fc\n".encode()) == "Caf\u00e9 \u00fc\n" and w.als_tekst(b"B\xfcg\n\x81x\n") == "B\u00fcg\n\ufffdx\n"
      and w.als_tekst(None) == "", "als_tekst: UTF-8 stays UTF-8, CP1252 per line, never an error")
import bugos_alle_apps  # noqa: E402
apps = bugos_alle_apps.windows_apps()
klopt([a["naam"] for a in apps] == ["Bug Tool", "Bügtööl Prö", "Intel® Tool"],
      f"My apps: Windows programs are listed with a non-ASCII program installed ({[a['naam'] for a in apps]})")
klopt(w.verwijder(MSI_KEY), "remove a program while one with an ü in its name is installed: no crash, it is gone")

# B063: Wine leaves a program with a character above U+00FF in its name or key (Cyrillic, Japanese, a trademark sign) out
# of its own list (Wine 11, in the image). Those come from the registry files, as long as the running Wine has them.
ODD_KEY = "\u041f\u0440\u0438\u0432\u0435\u0442 1.0"
nep("wine", r'''echo "wine $*" >>"$NEP_LOG"
if [ "$1 $2" = "uninstaller --list" ]; then echo "''' + INNO_KEY + r'''|||Bug Inno"
elif [ "$1 $2" = "reg query" ]; then
    case "$3" in *"''' + ODD_KEY + r'''") [ ! -e "$WINEPREFIX/weg-odd" ] ;; *) exit 1 ;; esac
elif [ "$1 $2 $3" = "uninstaller --remove ''' + ODD_KEY + r'''" ]; then touch "$WINEPREFIX/weg-odd"
fi
''')
(w.prefix() / "system.reg").write_text(
    "WINE REGISTRY Version 2\n\n"
    r"[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\\x41f\x440\x438\x432\x435\x442 1.0] 1765000000"
    "\n" r'"DisplayName"="\x41f\x440\x438\x432\x435\x442 \x2122"' "\n")
_l = w.programmas()
klopt({p["sleutel"]: p["naam"] for p in _l}
      == {INNO_KEY: "Bug Inno", ODD_KEY: "\u041f\u0440\u0438\u0432\u0435\u0442 \u2122"},
      f"Windows programs: also one that Wine's own list leaves out ({_l})")
klopt(w.verwijder(ODD_KEY, wacht_s=30) and [p["sleutel"] for p in w.programmas()] == [INNO_KEY],
      "remove such a program: gone from the list at once, also when Wine did not write its registry files yet")

# B250: removing a program waited for every other Windows program that you opened meanwhile, up to an hour: Wine's own
# parts keep an output pipe as long as anything runs, and a new program (or a Windows service) counted as its
# uninstaller.
nep("wine", r"""# The first program starts Wine itself, and that starts the Windows services, with its environment.
[ -e "$WINEPREFIX/service" ] || { (exec -a 'C:\\Tool\\updater.exe' sleep 40) & echo $! >"$WINEPREFIX/service"; }
[ "$1 $2" = "uninstaller --list" ] && [ ! -e "$WINEPREFIX/weg-inno" ] && echo "INNO|||Bug Inno"
[ "$1 $2" = "uninstaller --remove" ] || exit 0
sleep 12 &   # Wine's own parts
sleep 1
case "$(cat "$WINEPREFIX/how")" in
    gone) touch "$WINEPREFIX/weg-inno" ;;
    slow) (exec -a 'C:\\Temp\\_iu14D2N.tmp' bash -c 'sleep 4; touch "$WINEPREFIX/weg-inno"') & ;;
esac
""".replace("INNO|", INNO_KEY + "|"))
(w.prefix() / "system.reg").write_text("WINE REGISTRY Version 2\n")
_clock = time
w.time = SimpleNamespace(monotonic=lambda: _clock.monotonic() * 5, sleep=lambda s: _clock.sleep(s / 5))   # 5 x as fast
for _how, _gone, _least in (("gone", True, 0), ("cancelled", False, 0), ("slow", True, 4)):
    for _f in ("weg-inno", "service"):
        (w.prefix() / _f).unlink(missing_ok=True)
    (w.prefix() / "how").write_text(_how)
    _other: list = []
    threading.Timer(0.3, lambda: _other.append(subprocess.Popen(
        ["bash", "-c", r"exec -a 'C:\Other\other.exe' sleep 40"]))).start()
    start = time.monotonic()
    _r = w.verwijder(INNO_KEY, wacht_s=60)
    _took = time.monotonic() - start
    klopt(_r == _gone and _least <= _took < 11 and _other and _other[0].poll() is None,
          f"B250: another Windows program is open, and the uninstaller is {_how}: done after {_took:.1f} s ({_r})")
    subprocess.run(["kill", (w.prefix() / "service").read_text().strip()])
    for _p in _other:
        _p.kill()
        _p.wait()
w.time = _clock

# ------------------------------------------------------------------------ Office documents (2026-12, wave 3) ---
# Fonts with Microsoft's widths: Carlito (Calibri) and Caladea (Cambria) in the image; Liberation named as a guard.
# Fontconfig's 30-metric-aliases.conf (base) does the mapping: BugOS ships no fontconfig file of its own for it.
_pakketten = [r.strip() for r in (ROOT / "build_files/packages.txt").read_text().splitlines()
              if r.strip() and not r.lstrip().startswith("#")]
klopt({"google-carlito-fonts", "google-crosextra-caladea-fonts", "liberation-sans-fonts", "liberation-serif-fonts",
       "liberation-mono-fonts"} <= set(_pakketten),
      "Office fonts: Carlito and Caladea in the image, Liberation Sans/Serif/Mono named as a guard (packages.txt)")
klopt(not any("metric" in p.name or "carlito" in p.name.lower()
              for p in (ROOT / "system_files").rglob("*.conf")),
      "Office fonts: no BugOS fontconfig file; the base's 30-metric-aliases.conf maps Calibri and Cambria")
# Microsoft 365 web launchers are never registered for file types: Word for the web cannot open a local file.
klopt(w.office_aan() is not None and all("MimeType" not in p.read_text()
                                         for p in (THUIS / ".local/share/applications").glob("bugos-m365-*.desktop"))
      and "MimeType" not in w._starter_tekst(w.OFFICE[0]),
      "Microsoft 365 web apps open no local files (no MimeType in their launchers)")
# Default apps: Word, Excel and PowerPoint files, also with macros and templates.
import bugos_config as bi  # noqa: E402
import bugos_settings_meldingen as smeld  # noqa: E402

_soorten = {s[0]: s for s in bi.SOORTEN}
klopt({"application/vnd.ms-word.document.macroEnabled.12",
       "application/vnd.openxmlformats-officedocument.wordprocessingml.template"} <= set(_soorten["kantoor"][3])
      and {"application/vnd.ms-excel.sheet.macroEnabled.12",
           "application/vnd.openxmlformats-officedocument.spreadsheetml.template"} <= set(_soorten["rekenen"][3]),
      "Default apps: Word and Excel rows also cover .docm, .dotx, .xlsm and .xltx")
_pres = _soorten.get("presentaties")
klopt(_pres is not None and _pres[2] == ("Presentaties (PowerPoint)", "Presentations (PowerPoint)")
      and set(_pres[3]) == {"application/vnd.openxmlformats-officedocument.presentationml.presentation",
                            "application/vnd.ms-powerpoint",
                            "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
                            "application/vnd.oasis.opendocument.presentation"}
      and [s[0] for s in bi.SOORTEN].index("presentaties") == [s[0] for s in bi.SOORTEN].index("rekenen") + 1,
      "Default apps: a 'Presentations (PowerPoint)' row after Spreadsheets (.pptx, .ppt, .ppsx, .odp)")
import bugos_ui as _ui  # noqa: E402

klopt(all(s[1] in _ui.LIJN for s in bi.SOORTEN), "Default apps: every row has an existing line icon")
_xdg: list = []
import bugos_config_meldingen as _cm  # noqa: E402

_oud_draai, _oud_vb, _oud_mappen = bi.draai, bi.VOORBEELD, _cm.app_mappen
_apps = TMP / "default-apps"
_apps.mkdir()
_opens = {"org.libreoffice.LibreOffice.desktop": [m for k in ("kantoor", "rekenen", "presentaties") for m in _soorten[k][3]],
          "bugos-teksteditor.desktop": ["text/plain", "text/html", "text/csv"],
          "org.example.Sheets.desktop": [_soorten["rekenen"][3][0], "text/csv"],
          "org.example.Browser.desktop": ["x-scheme-handler/http", "x-scheme-handler/https"]}
for _app in _opens:
    (_apps / _app).write_text(f"[Desktop Entry]\nType=Application\nName={_app.split('.')[-2]}\nExec=true %U\n")
(_apps / "mimeinfo.cache").write_text("[MIME Cache]\n" + "".join(
    f"{m}={';'.join(a for a, ms in _opens.items() if m in ms)};\n" for m in sorted({m for ms in _opens.values() for m in ms})))
bi.VOORBEELD, _cm.app_mappen = False, lambda: [_apps]
bi.draai = lambda *cmd, **kw: (_xdg.append(cmd), (0, ""))[1]
for _sleutel in ("kantoor", "rekenen", "presentaties"):
    bi.zet_standaard_app(_sleutel, "org.libreoffice.LibreOffice.desktop")
_alles, _xdg = _xdg, []
# B289: a row stands for several kinds. The Text editor opens HTML and CSV files, but no web addresses and no Excel files.
_offered = {k: [a for a, _n in bi.apps_voor(k, "en")] for k in ("internet", "rekenen", "tekst")}
_ok = (bi.zet_standaard_app("rekenen", "org.example.Sheets.desktop"), bi.zet_standaard_app("internet", "org.example.Browser.desktop"),
       bi.zet_standaard_app("internet", "bugos-teksteditor.desktop"))
bi.draai, bi.VOORBEELD, _cm.app_mappen = _oud_draai, _oud_vb, _oud_mappen
klopt([c[:3] for c in _alles] == [("xdg-mime", "default", "org.libreoffice.LibreOffice.desktop")] * 3
      and [c[3:] for c in _alles] == [tuple(_soorten[k][3]) for k in ("kantoor", "rekenen", "presentaties")],
      "Default apps: choosing an app writes every file type of the row that the app opens (xdg-mime default)")
klopt(_offered == {"internet": ["org.example.Browser.desktop"], "tekst": ["bugos-teksteditor.desktop"],
                   "rekenen": ["org.libreoffice.LibreOffice.desktop", "org.example.Sheets.desktop"]},
      f"B289 Default apps: a row offers the apps that open what it is about, not the Text editor for web links ({_offered})")
klopt(_xdg == [("xdg-mime", "default", "org.example.Sheets.desktop", _soorten["rekenen"][3][0], "text/csv"),
               ("xdg-mime", "default", "org.example.Browser.desktop", "x-scheme-handler/http", "x-scheme-handler/https"),
               ("xdg-settings", "set", "default-web-browser", "org.example.Browser.desktop")] and _ok[:2] == (True, True),
      f"B289 Default apps: only the kinds that an app says it opens are set ({_xdg}, {_ok})")
bi.VOORBEELD = True
klopt(bi.apps_voor("presentaties") == [("org.libreoffice.LibreOffice.impress.desktop", "LibreOffice Impress")]
      and bi.standaard_app("presentaties") == "org.libreoffice.LibreOffice.impress.desktop",
      "Default apps (sample mode): Presentations lists LibreOffice Impress")
bi.VOORBEELD = _oud_vb
klopt(smeld.WINKEL_ZOEK.get("presentaties") == "office" and smeld.WINKEL_ZOEK.get("kantoor") == "office",
      "Default apps: no presentation app yet -> the Store searches for office apps")
_m365_mimes = [p for p in (ROOT / "system_files").rglob("*.desktop")
               if "m365" in p.name and "MimeType" in p.read_text(errors="ignore")]
klopt(not _m365_mimes, f"no Microsoft 365 launcher in the image claims a file type ({_m365_mimes})")

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.stdout.flush()
os._exit(1 if fouten else 0)
