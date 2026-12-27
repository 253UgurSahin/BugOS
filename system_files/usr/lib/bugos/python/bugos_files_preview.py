"""Files: the preview pane at the right of the tiles and the list, like Alt+P in the Explorer of Windows. The file that you chose: a picture of it
(the photo itself, the first page of a PDF, a frame of a video), the beginning of a text file or what is in a zip, and its type, size and date.

The columns have the same at their end (bugos_files_kolommen.Voorbeeld). What takes time is read in a thread, and never from a drive that does not
answer."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

import bugos_pictures
from bugos_base import visible_name
from bugos_file_kinds import kind_of
from bugos_files_kolommen import Voorbeeld
from bugos_files_links import FILE, folder_look, item_kind, mark_words
from bugos_files_plekken import PAD_ROL
from bugos_ui import K, label, px, t
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QWidget

WIDTH = 260
ROOM = 300           # what the files keep at least
LETTERS = 4000       # of a text file
LINES = 60
ENTRIES = 40         # of a zip
_TEXT = {".txt", ".md", ".csv", ".log", ".json", ".xml", ".yml", ".yaml", ".toml", ".ini", ".conf", ".cfg", ".css", ".js", ".ts", ".py", ".sh",
         ".html", ".htm", ".c", ".h", ".cpp", ".rs", ".go", ".java", ".php", ".rb", ".sql", ".srt", ".bat", ".ps1", ".desktop", ".qml"}


def _pane_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "files-preview"


def read_pane() -> bool:
    try:
        return _pane_file().read_text(encoding="utf-8").strip() == "on"
    except (OSError, ValueError):
        return False


def keep_pane(on: bool) -> None:
    path = _pane_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_name(path.name + ".new")
        new.write_text("on\n" if on else "off\n", encoding="utf-8")
        new.replace(path)
    except OSError:
        pass   # not kept: the next window opens without it


def has_words(name: str) -> bool:
    """Is there more to show of this file than a picture?"""
    return os.path.splitext(name)[1].lower() in _TEXT | {".zip"}


def words_of(path: str, _stopped=None) -> str:
    """The beginning of a text file, or the names at the top of a zip. In a thread; "": nothing to show."""
    try:
        if path.lower().endswith(".zip"):
            return _names_in(path)
        with open(path, "rb") as f:
            raw = f.read(LETTERS)
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError, RuntimeError):
        return ""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", "replace")
    elif b"\0" in raw:
        return ""     # (no text after all)
    else:
        try:
            text = raw.decode("utf-8-sig", "strict" if len(raw) < LETTERS else "ignore")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
    lines = text.expandtabs(4).splitlines()
    return visible_name("\n".join(line[:200] for line in lines[:LINES]).rstrip() + ("\n…" if len(lines) > LINES or len(raw) == LETTERS else ""))


def _names_in(path: str) -> str:
    """Folders first, then the files."""
    with zipfile.ZipFile(path) as z:
        names = [n.replace("\\", "/").lstrip("/") for n in z.namelist()]
    tops = dict.fromkeys(n.split("/", 1)[0] + ("/" if "/" in n else "") for n in names if n)
    rows = sorted(tops, key=lambda n: (not n.endswith("/"), n.casefold()))
    more = len(rows) - ENTRIES
    return visible_name("\n".join(rows[:ENTRIES])) + ("\n" + t("En nog {n}", "And {n} more").format(n=more) if more > 0 else "")


class PreviewPane(Voorbeeld):
    """thumbnails: those of the tiles (bugos_files_tegels.Voorbeelden), for a PDF or a video."""

    def __init__(self, thumbnails) -> None:
        super().__init__()
        self.setObjectName("preview_pane")
        self.setAccessibleName(t("Voorbeeld", "Preview"))
        self.setFixedWidth(px(WIDTH))
        self.viewport().setAutoFillBackground(False)
        self.thumbnails = thumbnails
        thumbnails.bijgewerkt.connect(self._thumbnail_there)
        self.contents = label("", "", narrowest=px(200))
        self.contents.setObjectName("contents")
        lay = self.widget().layout()
        lay.insertWidget(lay.indexOf(self.info) + 1, self.contents)
        self.reader = bugos_pictures.Viewer(words_of, self)
        self.reader.there.connect(self._show_words)
        self.thema_veranderd()
        self.show_nothing()

    def thema_veranderd(self) -> None:
        self.setStyleSheet(f"QScrollArea#preview_pane {{ background: transparent; border: none; border-left: 1px solid {K['rand']}; }}"
                           f"QLabel#contents {{ background: {K['vlak']}; border: 1px solid {K['rand']}; border-radius: 8px; padding: {px(8)}px; "
                           f"color: {K['tekst']}; font-size: {px(12)}px; }}")

    def show_nothing(self, words: str = "") -> None:
        """Nothing chosen, or more than one."""
        self.pad = Path()
        self.pictures.stop()
        self.reader.stop()
        self.beeld.hide()
        self.contents.hide()
        self.naam.setText("")
        self.naam.hide()
        self.info.setText(words or t("Kies een bestand om het hier te bekijken.", "Select a file to preview it here."))

    def toon(self, pad: Path, kind: str = FILE) -> None:
        self.beeld.show()
        self.naam.show()
        super().toon(pad, kind)
        if folder_look(kind) and not mark_words(pad, kind):
            self.info.setText(t("Bestandsmap", "File folder"))
        self.contents.hide()
        self.reader.stop()
        if self.kind == FILE and has_words(pad.name):
            self._show_words()

    def _show_words(self, _there: str = "") -> None:
        words = self.reader.get(self.pad, 0.05)
        if words:
            self.contents.setText(words)
        self.contents.setVisible(bool(words))

    def _show_picture(self, there: str = "") -> None:
        super()._show_picture(there)
        self._thumbnail_there()

    def _thumbnail_there(self) -> None:
        """A PDF, a video or a document: the picture that its tile has."""
        if self.kind != FILE or not self.pad.name or kind_of(self.pad.name).group == "photos" or not self.thumbnails.heeft_voorbeeld(str(self.pad)):
            return
        pm = self.thumbnails.pixmap(str(self.pad))
        if pm is not None and not pm.isNull():
            dpr = max(1.0, self.devicePixelRatioF())
            pm = pm.scaled(self.beeld.size() * dpr, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self.beeld.setPixmap(pm)

    def close_readers(self) -> None:
        self.pictures.close()
        self.reader.close()


class Previews:
    """The part of the window with the pane."""

    def preview_setup(self) -> QWidget:
        """The files with the pane next to them."""
        self.preview_on, self._previewed = read_pane(), None
        self.preview = PreviewPane(self.voorbeelden)
        self.preview.hide()
        self._preview_soon = QTimer(self)
        self._preview_soon.setSingleShot(True)
        self._preview_soon.setInterval(60)       # (the arrow keys go faster than files can be read)
        self._preview_soon.timeout.connect(self._preview_now)
        both = QWidget()
        lay = QHBoxLayout(both)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(8))
        lay.addWidget(self.stapel, 1)
        lay.addWidget(self.preview)
        return both

    def no_preview(self) -> str:
        """Why there can be no pane here now, "": there can."""
        if not self.in_folder:
            return t("niet hier", "not here")
        if self.modus == "kolommen":
            return t("staat al in Kolommen", "already in Columns")
        if self.stapel.parentWidget() is not None and self.stapel.parentWidget().width() < px(WIDTH + ROOM):
            return t("venster te smal", "window too narrow")
        return ""

    def show_preview(self, on: bool) -> None:
        self.preview_on = on
        keep_pane(on)
        self.update_preview()
        self.update_commands()

    def update_preview(self) -> None:
        """Is the pane there, and is it about what you chose?"""
        shown = self.preview_on and not self.no_preview()
        if self.preview.isHidden() == shown:
            self.preview.setVisible(shown)
            self._previewed = None
        if not shown:
            return
        at = self._chosen_rows()
        wanted = [(i.data(PAD_ROL), item_kind(i)) for i in at[:1]] + [len(at)]
        if wanted != self._previewed:
            self._previewed = wanted
            self._preview_soon.start()

    def _chosen_rows(self) -> list:
        chosen = self.weergave().selectionModel()
        return [i for i in chosen.selectedIndexes() if i.column() == 0] if chosen is not None else []

    def _preview_now(self) -> None:
        if self.preview.isHidden() or not self.in_folder:
            return
        chosen = self.gekozen()
        rows = self._chosen_rows()
        if len(chosen) == 1 and rows:
            self.preview.toon(chosen[0], item_kind(rows[0]))
        else:
            self.preview.show_nothing(t("{n} onderdelen gekozen", "{n} items selected").format(n=len(chosen)) if chosen else "")
