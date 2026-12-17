#!/usr/bin/env python3
"""The Open with chooser ('How do you want to open this file?', bugos_open_with), without D-Bus.

  A. When Files asks first: a second app for a type that arrived after BugOS started keeping track, and no default you
     picked yourself (~/.config/mimeapps.list). Not for the apps that were already there, not after a choice, not for
     the kinds of file BugOS opens itself (.exe, .deb ...).
  B. What a choice does: Always writes the default (xdg-mime default, faked), Just once does not; the app starts with
     'gio launch <its .desktop file> <file>' (faked); 'Look for an app in the Store' searches for the extension.
  C. The window: the default first ('Keep using this app'), new apps marked and first among the others, More apps,
     Set default mode (Settings), names for a screen reader.
  D. Where it is used: Files (the first open, and Open with > Choose another app), Settings > Default apps, the
     AppChooser portal (tools/test_kiezer.py tests it on its own D-Bus).

Run: QT_QPA_PLATFORM=offscreen python3 tools/test_open_with.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYLIB = ROOT / "system_files/usr/lib/bugos/python"
sys.path.insert(0, str(PYLIB))
TMP = Path(tempfile.mkdtemp(prefix="bugos-open-with-"))
HOME, BIN, LOG = TMP / "home", TMP / "bin", TMP / "log"
APPS = HOME / ".local/share/applications"
for d in (APPS, BIN, HOME / ".config", HOME / "Documents"):
    d.mkdir(parents=True)
LOG.write_text("")
for name, body in (("xdg-mime", f'echo "xdg-mime $*" >>"{LOG}"'), ("gio", f'echo "gio $*" >>"{LOG}"'),
                   ("logger", "exit 0"), ("bugos-store", f'echo "bugos-store $*" >>"{LOG}"')):
    (BIN / name).write_text(f"#!/usr/bin/bash\n{body}\n")
    (BIN / name).chmod(0o755)
os.environ.pop("BUGOS_INSTELLINGEN_VOORBEELD", None)
os.environ.pop("LANGUAGE", None)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=str(HOME / ".config"), XDG_DATA_HOME=str(HOME / ".local/share"),
                  XDG_DATA_DIRS=str(TMP / "none"), PATH=f"{BIN}:{os.environ['PATH']}", LC_ALL="en_US.UTF-8",
                  LANG="en_US.UTF-8", BUGOS_THEMA="licht")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

failures = 0


def check(ok: bool, text: str) -> None:
    global failures
    print(("OK    " if ok else "FAIL  ") + text)
    if not ok:
        failures += 1


def install(desktop_id: str, name: str, mimes: list[str], old: bool = False) -> None:
    """An app with a .desktop file, and the mimeinfo.cache update-desktop-database would write."""
    path = APPS / desktop_id
    path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec=true %f\nIcon=text-x-generic\n"
                    f"MimeType={';'.join(mimes)};\n")
    if old:
        os.utime(path, (time.time() - 86400, time.time() - 86400))
    cache: dict[str, list[str]] = {}
    for desktop in sorted(APPS.glob("*.desktop")):
        for line in desktop.read_text().splitlines():
            if line.startswith("MimeType="):
                for m in filter(None, line[9:].split(";")):
                    cache.setdefault(m, []).append(desktop.name)
    (APPS / "mimeinfo.cache").write_text("[MIME Cache]\n" + "".join(f"{m}={';'.join(v)};\n" for m, v in cache.items()))


def log() -> list[str]:
    return LOG.read_text().splitlines()


import bugos_config as bi  # noqa: E402
import bugos_open_with as ow  # noqa: E402

bi.VOORBEELD = False
EPUB, MD = "application/epub+zip", "text/markdown"

# --- A. When to ask --------------------------------------------------------------------------------------------
install("org.example.Reader.desktop", "Reader", [EPUB, MD], old=True)
install("org.example.Notes.desktop", "Notes", [MD], old=True)
check(not ow.needs_prompt(EPUB) and ow.load_seen()["types"].get(EPUB) == ["org.example.Reader.desktop"],
      "one app for EPUB: no question, and the app is remembered")
check(not ow.needs_prompt(MD), "two apps for Markdown that were there before BugOS kept track: no question")
time.sleep(0.05)
install("org.example.Books.desktop", "Books", [EPUB])
check(ow.needs_prompt(EPUB), "a second app for EPUB installed later: Files asks first")
check(ow.needs_prompt(EPUB), "and keeps asking until you choose")
ow.remember(EPUB)
check(not ow.needs_prompt(EPUB), "after a choice: no question again")
install("org.example.Pages.desktop", "Pages", [EPUB])
(HOME / ".config/mimeapps.list").write_text(f"[Default Applications]\n{EPUB}=org.example.Reader.desktop;\n")
check(not ow.needs_prompt(EPUB) and ow.user_default(EPUB) == "org.example.Reader.desktop",
      "a default you picked yourself (mimeapps.list): no question, even with a new app")
(HOME / ".config/mimeapps.list").unlink()
check(ow.needs_prompt(EPUB), "without it, the new app (Pages) asks again")
check(not ow.needs_prompt("application/x-ms-dos-executable") and not ow.needs_prompt(""),
      "not for what BugOS opens itself (.exe) or an unknown type")
check(ow.new_apps(EPUB, ["org.example.Reader.desktop", "org.example.Books.desktop", "org.example.Pages.desktop"])
      == {"org.example.Pages.desktop"}, "new: only the app that came after the last choice")

# --- B. What a choice does -------------------------------------------------------------------------------------
LOG.write_text("")
doc = HOME / "Documents" / "Boek.epub"
doc.write_bytes(b"PK")


def wait_for(f) -> bool:
    """The fakes run detached (start()): wait up to 3 s for their line."""
    for _ in range(60):
        if f():
            return True
        time.sleep(0.05)
    return False


check(ow.launch("org.example.Books.desktop", str(doc))
      and wait_for(lambda: f"gio launch {APPS / 'org.example.Books.desktop'} {doc}" in log()),
      "an app starts with 'gio launch <its .desktop file> <file>'")
check(not ow.launch("org.example.Missing.desktop", str(doc)), "an app without a .desktop file: does not start")
check(ow.set_always(EPUB, "org.example.Books.desktop") and f"xdg-mime default org.example.Books.desktop {EPUB}" in log(),
      "Always: xdg-mime default (mimeapps.list, for KDE, GTK and the portals)")
check(ow.store_query(EPUB, str(doc)) == "epub" and ow.store_query("application/vnd.oasis.opendocument.text") ==
      "oasis.opendocument.text" and ow.store_query("text/x-python") == "python",
      "the Store searches for the extension, else the type's own name")
LOG.write_text("")
ow.open_store(EPUB, str(doc))
check(wait_for(lambda: "bugos-store --zoek epub" in log()), "Look for an app in the Store: bugos-store --zoek epub")

# --- C. The window -----------------------------------------------------------------------------------------------
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

import bugos_ui  # noqa: E402

app = bugos_ui.maak_app("bugos-files", "bugos-files", ["test"])
apps = ow.handlers(EPUB)
d = ow.ChooserDialog(None, EPUB, apps, "org.example.Reader.desktop", {"org.example.Pages.desktop"}, "Boek.epub")
texts = [d.lijst.item(i).text() for i in range(d.lijst.count())]
check(d.windowTitle() == "How do you want to open this file?" and texts[0] == "Keep using this app"
      and texts[1] == "Reader" and texts[2] == "Other options" and texts[3] == "Pages  ·  New",
      f"the default first, then the others with the new app on top, marked New ({texts})")
check(d.chosen() == "org.example.Reader.desktop" and d.always.isEnabled() and d.once.isEnabled(),
      "the default is chosen; Always and Just once are ready")
names = [QAccessible.queryAccessibleInterface(w).text(QAccessible.Text.Name)
         for w in (d.lijst, d.more, d.store, d.cancel, d.once, d.always)]
check(all(names), f"every control has an accessible name ({names})")
bi.alle_apps = lambda _taal="en": [("org.example.Books.desktop", "Books"), ("org.example.Paint.desktop", "Paint")]
d.more.click()
check(d.ids[-1] == "org.example.Paint.desktop" and d.ids.count("org.example.Books.desktop") == 1 and d.more.isHidden(),
      f"More apps: every app that opens files, once each ({d.ids})")
got: list = []
d.klaar.connect(got.append)
d.lijst.setCurrentRow(d.lijst.count() - 1)
d.once.click()
check(got == [("app", "org.example.Paint.desktop", False)] and d.result() == QDialog.DialogCode.Accepted,
      f"Just once: the app, not always ({got})")
d2 = ow.ChooserDialog(None, EPUB, apps, "", set(), "", "EPUB e-book", mode="default")
check(d2.once is None and d2.always.text() == "Set default" and d2.windowTitle() == "Select a default app for EPUB e-book",
      "Settings: 'Select a default app for …' with one button, Set default")
d3 = ow.ChooserDialog(None, "application/x-ms-dos-executable", apps, "", set(), "x.exe", allow_always=False)
check(d3.always.isHidden() and not d3.once.isHidden(), "what BugOS opens itself: Just once only, no Always")

# choose(): the whole flow, as Files uses it.
LOG.write_text("")


def pick(row_id: str, always: bool):
    def exec_(self):
        self.lijst.setCurrentRow(next(i for i in range(self.lijst.count())
                                      if self.lijst.item(i).data(Qt.ItemDataRole.UserRole) == row_id))
        (self.always if always else self.once).click()
        return QDialog.DialogCode.Accepted
    return exec_


ow.ChooserDialog.exec = pick("org.example.Pages.desktop", True)
check(ow.choose(None, doc, EPUB) and wait_for(lambda: any("gio launch" in r and "Pages" in r for r in log()))
      and f"xdg-mime default org.example.Pages.desktop {EPUB}" in log() and not ow.needs_prompt(EPUB),
      "choose(): Always sets the default, opens the file, and the question is done")
ow.ChooserDialog.exec = lambda self: (self.store.click(), QDialog.DialogCode.Accepted)[1]
check(not ow.choose(None, doc, EPUB), "choose(): the Store link opens nothing")

# --- D. Where it is used ------------------------------------------------------------------------------------------
files = (PYLIB / "bugos_files_venster.py").read_text(encoding="utf-8")
edit = (PYLIB / "bugos_files_bewerken.py").read_text(encoding="utf-8")
settings = (PYLIB / "bugos_settings_meldingen.py").read_text(encoding="utf-8")
check("ow.needs_prompt(mime)" in files and "self.open_with_prompt(pad)" in files,
      "Files: opening a file asks first when a new app arrived")
check('"Choose another app"' in edit and "bugos_open_with.choose(self, pad)" in edit,
      "Files: Open with > Choose another app")
check("bugos_open_with.choose_default(" in settings, "Settings > Default apps uses the same window (Set default)")
conf = (ROOT / "system_files/etc/xdg-desktop-portal/kde-portals.conf").read_text(encoding="utf-8")
check("org.freedesktop.impl.portal.AppChooser=bugos;kde;" in conf, "Store apps: the AppChooser portal is BugOS's")
workflow = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
check("tools/test_open_with.py" in workflow, "CI runs this test")

shutil.rmtree(TMP, ignore_errors=True)
print()
print("All good." if not failures else f"{failures} failure(s).")
sys.stdout.flush()
os._exit(1 if failures else 0)
