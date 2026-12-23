#!/usr/bin/env python3
"""The design rules of docs/BRAND.md, checked on every BugOS window (see docs/DESIGN-AUDIT.md).

Every app (and the question, print, file chooser and 'stopped working' windows) is started offscreen, in light and in
dark, and looked at right after it opens:

- no focus ring at the start: nobody used the keyboard yet, so no widget has ring=true and no red ring layer shows
  ("keyboard focus is a 2 px red ring", and only keyboard focus);
- one surface: the top of the window has the window colour (achter), like the title bar above it, and there is no
  full-width line under the top row (except the one hairline that ends the window title bar of the design,
  bugos_titlebar.TitleBar);
- at most one red main button in view ("Red is only for the one button that matters");
- the app's name top left in the shared style (rol 'appnaam', or the title in the window title bar), for the apps
  that show one;
- no part of the window is shown before it has its place in there: until then it is a window of its own, that Qt makes
  and throws away again.

And, without starting anything:

- style sheets ask for [ring="true"] instead of :focus (only text fields keep :focus: you type in them);
- colours in the GUI code come from the palette in bugos_ui.py (KLEUREN, ZWART, TINTEN, the logo); the few
  deliberate exceptions (a dark photo or video stage, syntax and terminal colours, file-type colours) are listed
  below with their reason, so a new hard-coded colour fails here.

Nothing on your computer changes. Usage:  python3 tools/test_design_rules.py
"""

from __future__ import annotations

import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import weakref
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYS = ROOT / "system_files"
PY = SYS / "usr" / "lib" / "bugos" / "python"
BIN = SYS / "usr" / "bin"
LIBEXEC = SYS / "usr" / "libexec"

# (name, program, arguments, kind). kind: 'app' (a main window: all checks), 'dialog' (ring and surface only),
# 'welkom' (the welcome wizard: its top is the blurred wallpaper, so no strip check).
APPS = [
    ("settings", "bugos-settings", [], "app"), ("store", "bugos-store", [], "app"),
    ("files", "bugos-files", [], "app"), ("task-manager", "bugos-task-manager", [], "app"),
    ("text-editor", "bugos-teksteditor", [], "app"), ("photos", "bugos-fotos", [], "app"),
    ("music", "bugos-muziek", [], "app"), ("videos", "bugos-videos", [], "app"), ("pdf", "bugos-pdf", [], "app"),
    ("archives", "bugos-uitpakken", [], "app"), ("terminal", "bugos-terminal", [], "app"),
    ("calculator", "bugos-rekenmachine", [], "app"), ("characters", "bugos-tekens", [], "app"),
    ("backup", "bugos-backup", [], "app"), ("cloud-backup", "bugos-cloud-backup", [], "app"),
    ("disks", "bugos-disks", [], "app"), ("welcome", "bugos-welcome", [], "welkom"),
    ("switch", "bugos-switch", [], "app"), ("quarantine", "bugos-quarantaine", [], "app"),
    ("windows", "bugos-windows", [], "app"), ("android", "bugos-android", [], "app"),
    ("print", "bugos-print", ["--preview"], "dialog"), ("app-stopped", "bugos-app-stopped", ["--preview"], "dialog"),
    ("network-sign-in", "bugos-network-sign-in", ["--preview"], "dialog"),
    ("question", "libexec:bugos-vraag", ["vraag", "Do you want to install this program? It comes from the internet."],
     "dialog"),
    ("snipping-tool", "bugos-knip", [], "dialog"),   # offscreen it cannot take a picture: its error question opens
    ("file-chooser", "kiezer", [], "dialog"),
]
# The apps that show their name top left, next to the ≡ menu (or alone, in the quiet pattern). Document apps with tabs
# (text editor, PDF reader, terminal), Files (it shows the place), the calculator (its mode), the single-page tools
# whose page title is the name (Windows programs, Android apps, Quarantine), the character map and the wizard do not.
MET_NAAM = {"settings", "store", "task-manager", "photos", "music", "videos", "archives", "backup", "cloud-backup",
            "disks", "switch"}   # (Troubleshoot, once bugos-help, is a page of Settings)

# Colours outside the palette that are there on purpose, per file. Anything else is an error.
BEWUST = {
    "bugos-fotos": ({"#0C0D10", "#17181C", "#23252B", "#26282E", "#4A4E58", "#E8E9EC"},
                    "the photo stage and its strip are dark in both themes"),
    "bugos-videos": ({"#17181C", "#1A1A1E", "#1C1D22", "#232327", "#2C2C33", "#7D7D86", "#E8E9EC"},
                     "the player and its menu are dark in both themes"),
    "bugos-knip": ({"#3D7BE0", "#F2C200"}, "pen colours (blue, yellow) to draw on a screenshot"),
    "bugos-muziek": ({"#3F8FD2", "#5E9C95", "#7E6BD6", "#C9A227", "#D84A5B", "#E8843A"}, "playlist cover colours"),
    "bugos-pdf": ({"#8A8F99", "#B8BCC6"}, "the outline of a page that is still loading"),
    "bugos-store": ({"#0EA5E9", "#16A34A", "#3B82F6", "#64748B", "#CA8A04", "#D946EF", "#E11D48", "#F97316"},
                    "letter tiles for apps without an icon"),
    "bugos-uitpakken": ({"#0E9F6E", "#8A8F9A", "#C9CCD4"}, "file-type colours, as in Files"),
    "bugos_code.py": ({"#0550AE", "#0969DA", "#0A3069", "#116329", "#24292F", "#58A6FF", "#6E7781", "#79C0FF",
                       "#7EE787", "#8250DF", "#8B949E", "#953800", "#A5D6FF", "#CF222E", "#D2A8FF", "#E6EDF3",
                       "#FF7B72", "#FFA657"}, "syntax colours of the text editor"),
    "bugos_terminal.py": ({"#096A69", "#0B623A", "#0B8483", "#2259B0", "#2A6FDC", "#3EB7B6", "#5995F7", "#65DA99",
                           "#6A46BB", "#724500", "#8457EA", "#A01A2E", "#A27DF8", "#F5C469", "#FF898D"},
                          "the 16 terminal colours (ANSI)"),
    "bugos_files_kolommen.py": ({"#8A8F9A"}, "file-type colour"),
    "bugos_files_tegels.py": ({"#8A8F9A"}, "file-type colour"),
    "bugos_kiezer_onderdelen.py": ({"#8A8F9A"}, "file-type colour"),
    "bugos_files_plekken.py": ({"#14965A", "#D3263A"}, "the colour of a drive that is healthy or failing"),
    "bugos_pdf_edit.py": ({"#1B2A5E", "#3A3000", "#D9B526", "#FFF1A8"},
                          "ink and sticky notes on the PDF page itself"),
    "bugos_settings_taakbalk.py": ({"#141518", "#2B1F26"}, "the little picture of the taskbar"),
    "bugos_tasks_kit.py": ({"#14995A", "#2C8FC4", "#57B6E0", "#6E63E6", "#8E86F0", "#C98A12"},
                           "one colour per meter (memory, storage, internet, graphics card)"),
}

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FAIL  ") + wat, flush=True)
    if not voorwaarde:
        fouten += 1


# ============================================================================== in a child process: one window ===

def kind(naam: str, programma: str, args: list[str], soort: str) -> None:
    """Start one program offscreen, look at its first window and print the findings as JSON (one line)."""
    from PySide6.QtCore import QEventLoop, QPoint, QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QWidget

    sys.path.insert(0, str(PY))
    sys.dont_write_bytecode = True
    import shiboken6
    import bugos_ui
    # The Store's catalogue from the repo: CI has no BugOS installed, so no /usr/share/bugos/store.json.
    import bugos_apps
    bugos_apps.CATALOGUS = SYS / "usr/share/bugos/store.json"

    windows: list = []   # everything that was shown as a window, and where in the code

    def watch(name: str) -> None:
        real = getattr(QWidget, name)

        def shown(w, *on):
            if all(on) and w.isWindow():
                f = sys._getframe(1)
                windows.append((weakref.ref(w), f"{Path(f.f_code.co_filename).name}:{f.f_lineno}"))
            return real(w, *on)
        setattr(QWidget, name, shown)

    watch("setVisible")
    watch("show")

    def kijk(eigen: QWidget | None = None) -> None:
        app = QApplication.instance()
        lus = QEventLoop()
        QTimer.singleShot(700, lus.quit)
        lus.exec()
        vensters = [w for w in app.topLevelWidgets() if w.isVisible() and w.width() > 50 and w.height() > 50]
        w = eigen if isinstance(eigen, QWidget) else (vensters[0] if vensters else None)
        uit: dict = {"venster": w is not None}
        uit["loose"] = sorted({place for ref, place in windows
                               if ref() is not None and shiboken6.isValid(ref()) and not ref().isWindow()})
        if w is not None:
            ringen = [f"{type(x).__name__}#{x.objectName()}" for x in w.findChildren(QWidget)
                      if x.property("ring") is True]
            lagen = [x for x in w.findChildren(bugos_ui.FocusRing) if x.isVisible()]
            uit["ringen"] = ringen + ["FocusRing"] * len(lagen)
            beeld = w.grab().toImage()
            breed = beeld.width()
            achter = bugos_ui.QColor(bugos_ui.K["achter"])
            rand = bugos_ui.QColor(bugos_ui.K["rand"])

            def gelijk(c, d, tol: int = 3) -> bool:
                return abs(c.red() - d.red()) <= tol and abs(c.green() - d.green()) <= tol and \
                    abs(c.blue() - d.blue()) <= tol

            import bugos_titlebar
            # A title bar with colours of its own (set_palette: the terminal's dark bar over the dark terminal while
            # BugOS is light) is one surface with what is under it: then the top row has that bar's colour.
            boven = achter
            eigen = [b for b in w.findChildren(bugos_titlebar.TitleBar) if b.isVisible() and b.colours is not None]
            if eigen and eigen[0].bar_colour() is not None:
                boven = eigen[0].bar_colour()
            xs = range(int(breed * 0.02), int(breed * 0.98))
            uit["boven_achter"] = sum(gelijk(beeld.pixelColor(x, 3), boven) for x in xs) / max(1, len(xs))
            uit["hoek_achter"] = gelijk(beeld.pixelColor(4, beeld.height() - 4), achter)
            # The window title bar of the design (bugos_titlebar.TitleBar) ends in one hairline: that line is the
            # design, any other full-width line in the top rows is not.
            haarlijnen = {round((b.mapTo(w, QPoint(0, 0)).y() + b.bar_height) * beeld.devicePixelRatio())
                          for b in w.findChildren(bugos_titlebar.TitleBar) if b.isVisible() and b.line}
            lijnen = []
            for y in range(1, min(56, beeld.height())):
                vol = sum(gelijk(beeld.pixelColor(x, y), rand, 2) for x in range(breed))
                if y not in haarlijnen and vol >= 0.97 * breed:
                    lijnen.append(y)
            uit["lijnen"] = lijnen

            def in_appkaart(b: QWidget) -> bool:   # the Store's Install pills: ink, not red (its own style)
                p = b.parentWidget()
                while p is not None:
                    if p.objectName() == "appkaart":
                        return True
                    p = p.parentWidget()
                return False

            uit["rood"] = [b.text() for b in w.findChildren(QPushButton)
                           if b.isVisible() and not b.visibleRegion().isEmpty() and b.property("soort") == "hoofd"
                           and not in_appkaart(b)]
            uit["naam"] = [x.text() for x in w.findChildren(QLabel) if x.isVisible()
                           and (x.property("rol") == "appnaam"
                                or x.objectName() in ("appnaam", "appnaam_klein", "titlebar_title"))]
        print("UITSLAG " + json.dumps(uit), flush=True)
        os._exit(0)

    QApplication.exec = lambda self: kijk()
    QDialog.exec = lambda self: (self.show(), kijk(self))[1]
    if programma == "kiezer":
        app = bugos_ui.maak_app("bugos-kiezer", "bugos-kiezer", ["bugos-kiezer"])  # noqa: F841 (kept alive)
        import bugos_kiezer
        bugos_kiezer.kies_bestand(None, "Open a file", str(Path.home() / "Documents"))
    else:
        pad = LIBEXEC / programma[8:] if programma.startswith("libexec:") else BIN / programma
        sys.argv = [str(pad), *args]
        try:
            runpy.run_path(str(pad), run_name="__main__")
        except SystemExit:
            pass
    if QApplication.instance() is not None:
        kijk()
    print("UITSLAG " + json.dumps({"venster": False}), flush=True)
    os._exit(0)


def draai_kind(naam: str, programma: str, args: list[str], soort: str, thema: str) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="bugos-design-"))
    thuis = tmp / "home"
    (thuis / ".config").mkdir(parents=True)
    for m in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        (thuis / m).mkdir()
    (thuis / "Documents" / "Letter.odt").write_bytes(b"")
    scherm = tmp / "screen.json"
    scherm.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": 1280, "height": 800,
                                               "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    env = dict(os.environ)
    env.pop("LANGUAGE", None)
    env.update({
        "HOME": str(thuis), "XDG_CONFIG_HOME": str(thuis / ".config"), "XDG_DATA_HOME": str(thuis / ".local/share"),
        "XDG_CACHE_HOME": str(thuis / ".cache"), "XDG_RUNTIME_DIR": str(tmp),
        "BUGOS_INSTELLINGEN_VOORBEELD": "1", "BUGOS_TAKEN_VOORBEELD": "1", "BUGOS_MEERDERE": "1",
        "BUGOS_THEMA": thema, "BUGOS_LETTERS": str(SYS / "usr/share/fonts/bugos"),
        "BUGOS_ACHTERGRONDEN": str(SYS / "usr/share/wallpapers/bugos/contents"), "BUGOS_LSBLK": "",
        "BUGOS_GEINSTALLEERD": "org.mozilla.firefox", "LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8",
        "BUGOS_STORE_CATALOG": str(SYS / "usr/share/bugos/store.json"),
        "QT_QPA_PLATFORM": f"offscreen:configfile={scherm}", "QT_AUDIO_BACKEND": "pulseaudio",
        # Help and the question window only open a window when there is a display; offscreen draws it anyway.
        "WAYLAND_DISPLAY": "wayland-none", "PYTHONDONTWRITEBYTECODE": "1",
    })
    try:
        p = subprocess.run([sys.executable, __file__, "--kind", naam, programma, soort, json.dumps(args)], env=env,
                           capture_output=True, text=True, timeout=120, cwd=str(tmp))
        regel = next((r for r in p.stdout.splitlines() if r.startswith("UITSLAG ")), "")
        uit = json.loads(regel[8:]) if regel else {"venster": False, "fout": (p.stderr or "")[-300:]}
    except subprocess.TimeoutExpired:
        uit = {"venster": False, "fout": "no answer in 120 s"}
    subprocess.run(["rm", "-rf", str(tmp)], check=False)
    return uit


if len(sys.argv) > 1 and sys.argv[1] == "--kind":
    kind(sys.argv[2], sys.argv[3], json.loads(sys.argv[5]), sys.argv[4])


# ====================================================================================== the checks ===

def bronnen() -> list[Path]:
    """The Python files of the BugOS apps (launchers and the shared modules)."""
    uit = []
    for f in sorted(list(BIN.glob("bugos-*")) + list(LIBEXEC.glob("bugos-*")) + list(PY.glob("*.py"))):
        try:
            tekst = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if f.suffix == ".py" or tekst.startswith("#!/usr/bin/python3"):
            uit.append(f)
    return uit


def palet() -> set[str]:
    sys.path.insert(0, str(ROOT / "tools" / "design"))
    import tokens
    kleuren = set()
    for thema in tokens.THEMA_NAMEN:
        kleuren |= {v.upper() for v in tokens.kleuren_voor(thema).values() if v.startswith("#")}
    kleuren |= {v.upper() for v in tokens.TINTEN.values()}
    kleuren |= {tokens.ROOD.upper(), *(x.upper() for x in tokens.ROOD_VERLOOP + tokens.ROOD_VERLOOP_DONKER)}
    # White (a knob, a sign on red), black (true black, a video), and the logo's gradient and ink (docs/BRAND.md).
    kleuren |= {"#FFFFFF", "#000000", "#FF5C50", "#E52F3E", "#EE3F49", "#C41D3A", "#16171C"}
    return kleuren


def statisch() -> None:
    kleur = re.compile(r"(?<![&\w])#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})\b")
    focus = re.compile(r"([\w#\]\[\"=]+)(::[\w-]+)?:focus\b")
    goed = palet()
    for f in bronnen():
        tekst = f.read_text(encoding="utf-8")
        if f.name != "bugos_ui.py":   # bugos_ui.py is where the palette itself lives
            gevonden = set()
            for regel in tekst.splitlines():
                if regel.lstrip().startswith("#"):
                    continue
                code = regel.split("  #")[0]
                for m in kleur.finditer(code):
                    h = m.group(1).upper()
                    gevonden.add("#" + (h if len(h) == 6 else "".join(c * 2 for c in h)))
            bewust, _reden = BEWUST.get(f.name, (set(), ""))
            vreemd = sorted(gevonden - goed - bewust)
            klopt(not vreemd, f"palette: {f.name} uses only palette colours" + (f" (not: {', '.join(vreemd)})"
                                                                              if vreemd else ""))
            weg = sorted(bewust - gevonden)
            klopt(not weg, f"palette: the exceptions listed for {f.name} are still used" +
                  (f" (gone: {', '.join(weg)}; remove them from BEWUST)" if weg else ""))
        fout = [m.group(0) for m in focus.finditer(tekst)
                if not m.group(1).lstrip("f\"").startswith(("QLineEdit", "QTextEdit", "QPlainTextEdit"))
                and not m.group(0).endswith(":editable:focus") and "editable" not in m.group(1)]
        # (the row of a list you are on, together with [ring="true"] on the list: B400)
        fout = [x for x in fout if "QComboBox:editable" not in x and not x.endswith('[ring="true"]::item:focus')]
        klopt(not fout, f"focus ring: {f.name} asks for [ring=\"true\"], not :focus" +
              (f" ({', '.join(sorted(set(fout)))})" if fout else ""))
        # B422: a picture set once keeps the colour of the theme that was on then (black on black after a change).
        fixed = [i + 1 for i, regel in enumerate(tekst.splitlines()) if re.search(r"\.setPixmap\((bugos_ui\.)?lijn_icoon\(", regel)]
        klopt(not fixed, f"theme: {f.name} puts a line icon on a label with zet_label_icoon, so it follows a change of theme" +
              (f" (not: line {', '.join(map(str, fixed))})" if fixed else ""))
        # B397: a contrast theme has a light accent colour with dark words on it; white is hardly to be seen there.
        white = [i + 1 for i, regel in enumerate(tekst.splitlines()) if re.search(r"lijn_icoon\([^)]*[\"']#fff", regel, re.I)]
        klopt(not white, f"theme: {f.name} draws an icon on the accent colour in accent_tekst, not in white" +
              (f" (not: line {', '.join(map(str, white))})" if white else ""))
    for naam in BEWUST:
        klopt(any(f.name == naam for f in bronnen()), f"palette: {naam} in the exceptions still exists")
    # B683: with this Qt draws a red frame of its own around the current row, always: also after a click and when nothing is chosen.
    framed = [f.name for f in bronnen() if "setAllColumnsShowFocus(True)" in f.read_text(encoding="utf-8")]
    klopt(not framed, "focus ring: no list has Qt's own frame around a row" + (f" ({', '.join(framed)})" if framed else ""))
    # B710: Qt draws the ring of a tree around one cell and gives the arrow in front of a row a surface of its own.
    own = {"Tree", "TreeList", "Details", "LogLijst"}     # (the last one is a log: you choose nothing in it)
    bare = [f"{f.name}: {made or name}" for f in bronnen()
            for made, name in re.findall(r"= (QTree(?:View|Widget))\(|class (\w+)\([^)]*\bQTree(?:View|Widget)\)", f.read_text(encoding="utf-8"))
            if name not in own]
    klopt(not bare, "focus ring: a tree or a list with columns is a bugos_ui.Tree or TreeList" + (f" ({', '.join(bare)})" if bare else ""))


def vensters() -> None:
    for thema in ("licht", "donker"):
        for naam, programma, args, soort in APPS:
            u = draai_kind(naam, programma, args, soort, thema)
            wie = f"{naam} ({thema})"
            if not u.get("venster"):
                klopt(False, f"{wie}: opens a window offscreen {u.get('fout', '')}")
                continue
            klopt(not u["ringen"], f"{wie}: no focus ring when it opens" +
                  (f" (ring on {', '.join(u['ringen'])})" if u["ringen"] else ""))
            klopt(not u["loose"], f"{wie}: no part of it is a window of its own first" +
                  (f" (shown before it had a place: {', '.join(u['loose'])})" if u["loose"] else ""))
            if naam != "terminal":   # (the terminal itself is its own colour, like a page of text)
                klopt(u["hoek_achter"], f"{wie}: the window has the window colour (achter)")
            if soort == "app":
                klopt(u["boven_achter"] >= 0.5,
                      f"{wie}: the top row has the window colour, like the title bar ({u['boven_achter']:.0%})")
                klopt(not u["lijnen"], f"{wie}: no line under the top row" +
                      (f" (a full-width line at y={u['lijnen']})" if u["lijnen"] else ""))
                klopt(len(u["rood"]) <= 1, f"{wie}: at most one red main button ({u['rood']})")
            if naam in MET_NAAM:
                klopt(len(u["naam"]) == 1, f"{wie}: the app's name top left in the shared style ({u['naam']})")


if __name__ == "__main__":
    statisch()
    vensters()
    print(f"\n{fouten} failure(s).")
    sys.exit(1 if fouten else 0)
