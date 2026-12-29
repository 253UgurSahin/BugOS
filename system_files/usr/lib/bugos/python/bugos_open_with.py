"""BugOS: 'How do you want to open this file?', the Open with chooser (like Windows 11).

One window for three places:
  * Files: the first time you open a kind of file after a new app that opens it was installed (and you never picked a
    default for it yourself), a kind of file that no app opens, and from the right-click menu 'Open with > Choose
    another app'.
  * Settings > Apps > Default apps: picking the app for a kind of file ('Set default').
  * Apps from the Store (Flatpak) that open a file or link through xdg-desktop-portal: the AppChooser portal
    (bugos_kiezer_portal, kde-portals.conf AppChooser=bugos;kde;).

The window lists the apps for the file's MIME type (the default first, as 'Keep using this app'), 'More apps' (every
app that opens files), 'Look for an app in the Store', and 'Always' / 'Just once'. 'Always' writes the default to
~/.config/mimeapps.list (xdg-mime default), the file the KDE, GTK and portal defaults all read. Without any app for the
type there is no list, and the Store is the main button.

'A new app was installed' (no Qt): ~/.config/bugos/open-with-seen.json keeps, per MIME type, the apps BugOS has seen
for it, and since when it keeps track. A type seen for the first time counts the apps whose .desktop file is newer
than that moment as new. Once you choose (Always or Just once), the apps of that moment are the known ones.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import bugos_config as bi
import bugos_files_silent as silent
import bugos_pictures
from bugos_base import TAAL, t, visible_name

DESKTOP_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*\.desktop$")
# What an office app opens: the Store knows no app by 'docx' or 'xls', but it does by 'office'.
OFFICE_RE = re.compile(r"^application/(msword|vnd\.(openxmlformats-officedocument|oasis\.opendocument|visio|"
                       r"ms-(word|excel|powerpoint|visio|publisher|works)|apple\.(pages|numbers|keynote)))")


def log(message: str) -> None:
    try:
        subprocess.run(["logger", "-t", "bugos-open-with", message], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


# ------------------------------------------------------------------------------------------------- data ---

def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def seen_file() -> Path:
    return config_home() / "bugos" / "open-with-seen.json"


def load_seen() -> dict:
    try:
        data = json.loads(seen_file().read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("since"), (int, float)) and isinstance(data.get("types"), dict):
            return data
    except (OSError, ValueError):
        pass
    data = {"since": time.time(), "types": {}}
    save_seen(data)
    return data


def save_seen(data: dict) -> None:
    path = seen_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".open-with-seen.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


def desktop_path(desktop_id: str) -> Path | None:
    """Where an app's .desktop file is (the first of the XDG application folders, as the launcher finds it)."""
    if not DESKTOP_RE.match(desktop_id or ""):
        return None
    return next((m / desktop_id for m in bi.app_mappen() if silent.is_file(m / desktop_id)), None)


def desktop_icon(desktop_id: str) -> str:
    path = desktop_path(desktop_id)
    if path is None:
        return ""
    try:
        head = silent.text_of(path).split("\n[", 1)[0]
    except OSError:
        return ""
    m = re.search(r"^Icon\s*=\s*(.+)$", head, re.M)
    return m.group(1).strip() if m else ""


def handlers(mime: str) -> list[tuple[str, str]]:
    """[(desktop id, name)] of the apps for this type (its own, then its parents'), hidden apps left out."""
    return bi.apps_voor_soort(mime, TAAL) if mime else []


def has_app(mime: str) -> bool:
    """Does any app open this type, also a hidden one (the font viewer, bugos-jar) or one for a type it is a form of
    (text)? Zip does not count: a Word document is a zip file inside, and Archives would only show its parts (B176)."""
    from PySide6.QtCore import QMimeDatabase
    empty = ("application/zip", "application/octet-stream")
    types = [mime] + [x for x in QMimeDatabase().mimeTypeForName(mime).allAncestors() if x not in empty]
    for folder in bi.app_mappen():
        try:
            cache = bi.lees_mimeinfo((folder / "mimeinfo.cache").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if any(desktop_path(a) for x in types for a in cache.get(x, [])):
            return True
    return False


def user_default(mime: str) -> str:
    """The default you picked yourself (~/.config/mimeapps.list, [Default Applications]), or ''. The system's own
    defaults (/etc/xdg) do not count: those were never a choice."""
    if bi.VOORBEELD:
        return bi._VB.setdefault("soort_apps", {}).get(mime, "")
    try:
        text = (config_home() / "mimeapps.list").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    section = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Default Applications]" and line.startswith(mime + "="):
            return next((x for x in line.split("=", 1)[1].split(";") if x), "")
    return ""


def new_apps(mime: str, ids: list[str], data: dict | None = None) -> set[str]:
    data = load_seen() if data is None else data
    known = data["types"].get(mime)
    if known is not None:
        return set(ids) - set(known)
    since = data["since"]
    new = set()
    for desktop_id in ids:
        path = desktop_path(desktop_id)
        try:
            if path is not None and path.stat().st_mtime > since:
                new.add(desktop_id)
        except OSError:
            pass
    return new


def needs_prompt(mime: str) -> bool:
    """Ask 'How do you want to open this file?' before opening: a second app for this type arrived after BugOS started
    keeping track, or no app opens it, and you never picked a default for it yourself. Otherwise remember the apps of
    now, quietly."""
    if not mime or not bi.mag_soort_zetten(mime) or user_default(mime):
        return False
    ids = [a for a, _n in handlers(mime)]
    if not ids and not has_app(mime):
        log(f"{mime}: no app opens this: asking")
        return True
    data = load_seen()
    new = new_apps(mime, ids, data)
    if len(ids) >= 2 and new:
        log(f"{mime}: new app(s) {sorted(new)} next to {sorted(set(ids) - new)}: asking")
        return True
    if data["types"].get(mime) != ids:
        data["types"][mime] = ids
        save_seen(data)
    return False


def remember(mime: str) -> None:
    """After a choice: the apps of now are the known ones (no question again until another app arrives)."""
    if not mime:
        return
    data = load_seen()
    data["types"][mime] = [a for a, _n in handlers(mime)]
    save_seen(data)


def set_always(mime: str, desktop_id: str) -> bool:
    ok = bi.zet_standaard_voor_soort(mime, desktop_id)
    log(f"{mime}: always {desktop_id}" + ("" if ok else " (failed)"))
    return ok


def launch(desktop_id: str, path: str) -> bool:
    """Open the file with this app: gio launch with its .desktop file (as Files does), kioclient without gio."""
    from bugos_base import bestaat, start
    if bi.VOORBEELD:
        bi._VB.setdefault("opened_with", []).append((desktop_id, str(path)))
        return True
    desktop = desktop_path(desktop_id)
    if desktop is None:
        return False
    if bestaat("gio"):
        return start("gio", "launch", str(desktop), str(path))
    if bestaat("kioclient"):
        return start("kioclient", "exec", str(desktop), str(path))
    return False


def store_query(mime: str, path: str = "") -> str:
    """What to search the Store for: the file's extension ('epub'), else the last part of the type."""
    if OFFICE_RE.match(mime):
        return "office"
    ext = Path(path).suffix.lstrip(".").lower() if path else ""
    if ext and re.match(r"^[a-z0-9]{1,8}$", ext):
        return ext
    return re.sub(r"^(x-|vnd\.)", "", mime.split("/")[-1].split("+")[0]) if mime else ""


def open_store(mime: str, path: str = "") -> bool:
    from bugos_base import start
    query = store_query(mime, path)
    if bi.VOORBEELD:
        bi._VB["store_search"] = query
        return True
    return start("bugos-store", "--zoek", query) if query else start("bugos-store")


# ------------------------------------------------------------------------------------------------ window ---

from PySide6.QtCore import QSize, Qt, Signal  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QListWidget, QListWidgetItem,  # noqa: E402
                               QPushButton, QVBoxLayout, QWidget)


def _icon(desktop_id: str) -> QIcon:
    icon = bugos_pictures.icon(desktop_icon(desktop_id))
    return icon if not icon.isNull() else QIcon.fromTheme("application-x-executable")


def app_picture(desktop_id: str) -> QIcon:
    """The icon of an app, for a list to choose from (Settings > Default apps)."""
    return _icon(desktop_id)


class ChooserDialog(QDialog):
    """The window. mode 'open' (Always / Just once) or 'default' (Set default, from Settings). It emits klaar with
    ('app', desktop_id, always), ('store',) or None (cancelled), like the portal's other windows (bugos_kiezer)."""

    klaar = Signal(object)

    def __init__(self, parent: QWidget | None, mime: str, apps: list[tuple[str, str]], current: str = "",
                 new: set[str] | None = None, file_name: str = "", type_name: str = "", mode: str = "open",
                 allow_always: bool = True):
        super().__init__(parent)
        from bugos_ui import Knop, label, px, ring_around, schermmaat
        self.mime, self.mode, self.result_ = mime, mode, None
        self.new = set(new or ())
        self._done = False
        if parent is not None:      # Settings and Files: modal, so KWin draws the title bar (the portal has no parent)
            self.setModal(True)
        title = (t("Kies een standaard-app voor {naam}", "Select a default app for {naam}").format(
            naam=type_name or mime) if mode == "default" else t("Hoe wil je dit bestand openen?",
                                                                 "How do you want to open this file?"))
        self.setWindowTitle(title)
        self.setMinimumWidth(px(440))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(10)
        lay.addWidget(label(title, "kop2"))
        if file_name:
            lay.addWidget(label(visible_name(file_name), "klein"))
        self.lijst = QListWidget()
        self.lijst.setObjectName("keuzelijst")
        self.lijst.setAccessibleName(t("Apps", "Apps"))
        self.lijst.setIconSize(QSize(px(28), px(28)))
        self.lijst.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.ids: list[str] = []
        self.names: dict[str, str] = {}
        names = dict(apps)
        if current and current in names:
            self._header(t("Deze app blijven gebruiken", "Keep using this app"))
            self._add(current, names[current])
        others = [(a, n) for a, n in apps if a != current]
        if others:
            self._header(t("Andere opties", "Other options"))
            for a, n in sorted(others, key=lambda x: (x[0] not in self.new, x[1].lower())):
                self._add(a, n)
        room = schermmaat((0, 9999))[0][1] - 260
        self.lijst.setMinimumHeight(max(140, min(px(44) * max(len(apps) + 2, 3), room)))
        self.lijst.itemDoubleClicked.connect(lambda _it: self.choose(self.mode == "default"))
        self.lijst.itemSelectionChanged.connect(self._update)
        lay.addWidget(self.lijst, 1)
        self.nothing = label(t("Geen app op deze computer opent dit soort bestanden.",
                               "No app on this computer opens this type of file."))
        lay.addWidget(self.nothing)
        links = QHBoxLayout()
        self.more = QPushButton(t("Meer apps", "More apps"))
        self.more.setObjectName("tekstlink")
        ring_around(self.more, 4)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.clicked.connect(self.more_apps)
        links.addWidget(self.more)
        to_store = t("Een app zoeken in de Winkel", "Look for an app in the Store")
        self.store = QPushButton(to_store)
        self.store.setObjectName("tekstlink")
        ring_around(self.store, 4)
        self.store.setCursor(Qt.CursorShape.PointingHandCursor)
        self.store.clicked.connect(self.to_store)
        links.addWidget(self.store)
        links.addStretch(1)
        lay.addLayout(links)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel = Knop(t("Annuleren", "Cancel"), "stil", "lijn:kruis")
        self.cancel.clicked.connect(self.reject)
        buttons.addWidget(self.cancel)
        if mode == "default":
            self.always = Knop(t("Standaard instellen", "Set default"), "hoofd", "lijn:vink")
            self.once = None
        else:
            self.once = Knop(t("Alleen deze keer", "Just once"), "gewoon", "lijn:openen")
            self.once.clicked.connect(lambda: self.choose(False))
            buttons.addWidget(self.once)
            self.always = Knop(t("Altijd", "Always"), "hoofd", "lijn:vink")
        self.always.clicked.connect(lambda: self.choose(True))
        buttons.addWidget(self.always)
        self.get_app = Knop(to_store, "hoofd", "lijn:winkel")
        self.get_app.clicked.connect(self.to_store)
        buttons.addWidget(self.get_app)
        lay.addLayout(buttons)
        self.allow_always = allow_always
        self._with_list(bool(apps))
        first = next((i for i in range(self.lijst.count()) if self.lijst.item(i).data(Qt.ItemDataRole.UserRole)), None)
        if first is not None:
            self.lijst.setCurrentRow(first)
        self._update()

    def _with_list(self, on: bool) -> None:
        """The list and its buttons. Without an app for this type: one line and the way to the Store, until 'More apps'."""
        for w in (self.lijst, self.once, self.store):
            if w is not None:
                w.setVisible(on)
        self.always.setVisible(on and self.allow_always)
        for w in (self.nothing, self.get_app):
            w.setVisible(not on)
        main = (self.once or self.always) if on else self.get_app   # Enter: the same as a double-click in the list
        main.setDefault(True)
        (self.lijst if on else main).setFocus()

    def _header(self, text: str) -> None:
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setBold(True)
        it.setFont(f)
        it.setSizeHint(QSize(0, 30))
        self.lijst.addItem(it)

    def _add(self, desktop_id: str, name: str) -> None:
        if desktop_id in self.ids:
            return
        text = f"{name}  ·  {t('Nieuw', 'New')}" if desktop_id in self.new else name
        it = QListWidgetItem(_icon(desktop_id), text)
        it.setData(Qt.ItemDataRole.UserRole, desktop_id)
        it.setSizeHint(QSize(0, 44))
        self.lijst.addItem(it)
        self.ids.append(desktop_id)
        self.names[desktop_id] = name

    def _update(self) -> None:
        on = self.chosen() is not None
        for b in (self.always, self.once):
            if b is not None:
                b.setEnabled(on)

    def chosen(self) -> str | None:
        # Not currentItem(): Qt makes the first row that as soon as the list gets the focus, without showing it.
        it = next(iter(self.lijst.selectedItems()), None)
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else None

    def more_apps(self) -> None:
        """Every app that opens files, after the ones for this type."""
        extra = [(a, n) for a, n in bi.alle_apps(TAAL) if a not in self.ids]
        if extra:
            self._header(t("Meer apps", "More apps"))
            for a, n in extra:
                self._add(a, n)
        self.more.hide()
        self._with_list(True)

    def choose(self, always: bool) -> None:
        app = self.chosen()
        if app is None:
            return
        self.result_ = ("app", app, always)
        self.accept()

    def to_store(self) -> None:
        self.result_ = ("store",)
        self.accept()

    def done(self, code: int) -> None:  # noqa: D401 (QDialog.done)
        super().done(code)
        if not self._done:
            self._done = True
            self.klaar.emit(self.result_ if code == QDialog.DialogCode.Accepted else None)

    def breek_af(self) -> None:
        """The portal's Close: shut without an answer."""
        self.result_ = None
        self.reject()


# ------------------------------------------------------------------------------------------------- flows ---

def mime_for(path: str) -> str:
    from PySide6.QtCore import QMimeDatabase
    return QMimeDatabase().mimeTypeForFile(str(path)).name()


def choose(parent: QWidget | None, path, mime: str | None = None, new: set[str] | None = None) -> bool:
    """Show the chooser for a file and open it with what you pick. True when it opened (False: cancelled, the Store,
    or the app did not start)."""
    path = str(path)
    mime = mime or mime_for(path)
    apps = handlers(mime)
    if new is None:
        new = new_apps(mime, [a for a, _n in apps])
    d = ChooserDialog(parent, mime, apps, bi.standaard_voor_soort(mime), new, Path(path).name,
                      allow_always=bi.mag_soort_zetten(mime))
    d.exec()
    result = d.result_
    if result is None:
        return False
    if result[0] == "store":
        open_store(mime, path)
        return False
    _kind, app, always = result
    if always:
        set_always(mime, app)
    remember(mime)
    return launch(app, path)


def choose_default(parent: QWidget | None, mime: str, type_name: str, apps: list[tuple[str, str]],
                   current: str) -> tuple[str, str] | None:
    """Settings > Default apps: (desktop id, name) of the app picked for this type ('Set default'), or None. The
    caller saves it."""
    d = ChooserDialog(parent, mime, apps, current, set(), "", type_name, mode="default")
    d.exec()
    result = d.result_
    if result and result[0] == "store":
        open_store(mime)
        return None
    return (result[1], d.names.get(result[1], result[1])) if result else None

