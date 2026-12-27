"""What kind of file is this? One place for its picture, its name in words and the words you can look for it with.

Files, the Open and Save windows, search in Start (bugos_find_files) and the icon theme (tools/icons/places_paper.py: the
desktop) all use this, so a zip looks the same and is called the same everywhere.

You have to see what a file is without reading its name, so the kinds differ in shape and in colour, not in colour alone:

  page    a sheet full of colour with a white sign: documents, sheets, slides, photos, music, video, code, ...
  zip     an amber folder with a zipper: a file with other files in it
  app     a purple tile: something that you install or start
  disc    a round disc: an .iso
  paper   a white sheet with lines: plain text, and what BugOS does not know

Standard library only, and no Qt: bugos-start-data and the icon maker use it too.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import NamedTuple


class Kind(NamedTuple):
    group: str      # the filter button in Files that shows it (GROUPS)
    colour: str     # white on it is at least 4.5:1, dark ink on the amber too (tools/test_file_kinds.py)
    sign: str       # SIGNS, or a line icon of bugos_ui.LIJN
    shape: str      # see above
    extensions: tuple[str, ...]
    name: tuple[str, str]     # in Dutch and in English; {ext} is the extension in capitals
    words: tuple[str, ...]    # what you can type to find it, as search keys (lower case, no accents)


INK = "#3D2A00"   # on the amber of an archive

KINDS: dict[str, Kind] = {
    "archive": Kind("archives", "#F5B73B", "zip", "zip",
                    ("zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "tbz2", "xz", "txz", "zst", "tzst", "lz4", "lzma", "cab", "ace"),
                    ("{ext}-archief", "{ext} archive"),
                    ("archief", "archieven", "archive", "archives", "zip", "zips", "zipbestand", "ingepakt", "compressed")),
    "windows": Kind("programs", "#7440E8", "doos", "app", ("exe", "msi", "bat", "cmd", "com", "scr", "msix", "appx"),
                    ("Windows-programma", "Windows program"),
                    ("programma", "programma's", "program", "programs", "installer", "setup", "windows")),
    "package": Kind("programs", "#7440E8", "doos", "app", ("deb", "rpm", "flatpak", "flatpakref", "snap", "run"),
                    ("Linux-pakket", "Linux package"),
                    ("programma", "programma's", "program", "programs", "pakket", "package", "installer", "linux")),
    "appimage": Kind("programs", "#7440E8", "doos", "app", ("appimage",), ("Linux-programma", "Linux program"),
                     ("programma", "programma's", "program", "programs", "linux")),
    "java": Kind("programs", "#7440E8", "doos", "app", ("jar",), ("Java-programma", "Java program"),
                 ("programma", "programma's", "program", "programs", "java")),
    "android": Kind("programs", "#7440E8", "doos", "app", ("apk", "xapk", "apks", "aab"), ("Android-app", "Android app"),
                    ("programma", "programma's", "program", "programs", "android")),
    "disc": Kind("programs", "#566273", "cd", "disc", ("iso", "img", "vhd", "vhdx", "vdi", "qcow2"),
                 ("Schijfkopie", "Disc image"), ("schijfkopie", "disc", "disk", "iso")),
    "pdf": Kind("documents", "#D3263A", "pdf", "page", ("pdf", "ps", "djvu"), ("{ext}-document", "{ext} document"),
                ("document", "documenten", "documents")),
    "doc": Kind("documents", "#1F66DB", "lines", "page", ("doc", "docx", "docm", "dot", "dotx", "odt", "rtf"),
                ("Tekstdocument", "Text document"), ("document", "documenten", "documents", "word", "brief", "letter")),
    "sheet": Kind("documents", "#0F7F4B", "grid", "page", ("xls", "xlsx", "xlsm", "ods", "csv", "tsv"),
                  ("Rekenblad", "Spreadsheet"),
                  ("document", "documenten", "documents", "excel", "rekenblad", "spreadsheet", "tabel", "table")),
    "slides": Kind("documents", "#C2500F", "slides", "page", ("ppt", "pptx", "pps", "ppsx", "odp"),
                   ("Presentatie", "Presentation"),
                   ("document", "documenten", "documents", "powerpoint", "presentatie", "presentation", "slides")),
    "book": Kind("documents", "#1F66DB", "leren", "page", ("epub", "mobi", "azw3", "fb2", "cbz", "cbr"), ("E-book", "E-book"),
                 ("document", "documenten", "documents", "boek", "book", "ebook")),
    "text": Kind("documents", "#5B6370", "lines", "paper", ("txt", "md", "log", "nfo"), ("Tekstbestand", "Text file"),
                 ("document", "documenten", "documents", "tekst", "text")),
    "image": Kind("images", "#9A3FA8", "foto", "page",
                  ("jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "tif", "tiff", "heic", "heif", "avif", "jxl", "ico", "raw",
                   "cr2", "nef", "arw", "dng", "psd", "xcf"),
                  ("{ext}-afbeelding", "{ext} image"),
                  ("afbeelding", "afbeeldingen", "foto", "foto's", "plaatje", "image", "images", "photo", "photos", "picture",
                   "pictures")),
    "audio": Kind("audio", "#C92C63", "muziek", "page", ("mp3", "flac", "ogg", "oga", "opus", "wav", "m4a", "aac", "wma", "mid"),
                  ("{ext}-audio", "{ext} audio"), ("muziek", "music", "audio", "geluid", "sound", "nummer", "song")),
    "video": Kind("videos", "#0B7776", "play", "page", ("mp4", "mkv", "avi", "mov", "webm", "m4v", "wmv", "flv", "mpg", "mpeg"),
                  ("{ext}-video", "{ext} video"), ("video", "video's", "videos", "film", "films", "movie", "movies")),
    "code": Kind("other", "#4B5563", "code", "page",
                 ("py", "js", "ts", "css", "scss", "json", "xml", "yml", "yaml", "toml", "ini", "conf", "cfg", "sh", "ps1", "c", "h",
                  "cpp", "cs", "java", "go", "rs", "rb", "php", "lua", "sql", "qml"),
                 ("{ext}-bestand", "{ext} file"), ("code", "script")),
    "web": Kind("other", "#1F66DB", "wereld", "page", ("html", "htm", "xhtml", "url", "webloc"), ("Webpagina", "Web page"),
                ("web", "webpagina", "website")),
    "font": Kind("other", "#4B5563", "letter", "page", ("ttf", "otf", "woff", "woff2"), ("Lettertype", "Font"),
                 ("lettertype", "font", "fonts")),
    "mail": Kind("other", "#1F66DB", "mail", "page", ("eml", "msg"), ("E-mailbericht", "Email message"), ("mail", "email")),
    "torrent": Kind("other", "#4B5563", "download", "page", ("torrent",), ("Torrent", "Torrent"), ("torrent",)),
}
UNKNOWN = Kind("other", "#5B6370", "lines", "paper", (), ("{ext}-bestand", "{ext} file"), ())
KIND_OF: dict[str, Kind] = {ext: kind for kind in KINDS.values() for ext in kind.extensions}

# The filter buttons of Files, in their order.
GROUPS: dict[str, tuple[str, str]] = {
    "archives": ("Archieven", "Archives"), "programs": ("Programma's", "Programs"), "documents": ("Documenten", "Documents"),
    "images": ("Afbeeldingen", "Pictures"), "videos": ("Video's", "Videos"), "audio": ("Muziek", "Music"), "other": ("Overig", "Other"),
}

# Names that people know better than the general one.
_NAMES = {
    "docx": ("Word-document", "Word document"), "doc": ("Word-document", "Word document"),
    "xlsx": ("Excel-werkmap", "Excel workbook"), "xls": ("Excel-werkmap", "Excel workbook"), "csv": ("CSV-tabel", "CSV table"),
    "pptx": ("PowerPoint", "PowerPoint"), "ppt": ("PowerPoint", "PowerPoint"), "jpeg": ("JPG-afbeelding", "JPG image"),
    "msi": ("Windows-installatie", "Windows installer"),
}
_WORDS: dict[str, frozenset[str]] = {}
for _kind in KINDS.values():
    for _word in _kind.words:
        _WORDS[_word] = _WORDS.get(_word, frozenset()) | frozenset(_kind.extensions)
del _kind, _word


def extension(name: str) -> str:
    """'Holiday.ZIP' -> 'zip'; '' for a name without one ('.bashrc' has none either)."""
    stem, dot, ext = name.rpartition(".")
    return ext.lower() if dot and stem.strip(".") and "/" not in ext else ""


def kind_of(name: str) -> Kind:
    return KIND_OF.get(extension(name), UNKNOWN)


def type_name(name: str) -> tuple[str, str]:
    """What it is, in Dutch and in English: ('ZIP-archief', 'ZIP archive')."""
    ext = extension(name)
    if not ext or len(ext) > 10:
        return "Bestand", "File"
    nl, en = _NAMES.get(ext) or KIND_OF.get(ext, UNKNOWN).name
    return nl.replace("{ext}", ext.upper()), en.replace("{ext}", ext.upper())


# The icon of the theme (tools/icons) for a file: of its own type when the theme has one with its extension on it, else of its kind.
_ICONS = {
    "7z": "application-x-7z-compressed", "rar": "application-vnd.rar", "tar": "application-x-tar", "gz": "application-gzip",
    "tgz": "application-gzip", "xz": "application-x-xz", "zip": "application-zip", "exe": "application-x-ms-dos-executable",
    "msi": "application-x-msi", "deb": "application-x-deb", "rpm": "application-x-rpm", "appimage": "application-vnd.appimage",
    "apk": "application-vnd.android.package-archive", "iso": "application-x-cd-image", "pdf": "application-pdf",
    "doc": "application-msword", "docx": "application-vnd.openxmlformats-officedocument.wordprocessingml.document",
    "odt": "application-vnd.oasis.opendocument.text", "xls": "application-vnd.ms-excel",
    "xlsx": "application-vnd.openxmlformats-officedocument.spreadsheetml.sheet", "ods": "application-vnd.oasis.opendocument.spreadsheet",
    "csv": "text-csv", "ppt": "application-vnd.ms-powerpoint",
    "pptx": "application-vnd.openxmlformats-officedocument.presentationml.presentation",
    "odp": "application-vnd.oasis.opendocument.presentation", "epub": "application-epub+zip", "txt": "text-plain", "md": "text-markdown",
    "jpg": "image-jpeg", "jpeg": "image-jpeg", "png": "image-png", "gif": "image-gif", "webp": "image-webp", "svg": "image-svg+xml",
    "heic": "image-heif", "mp3": "audio-mpeg", "flac": "audio-flac", "ogg": "audio-ogg", "wav": "audio-x-wav", "m4a": "audio-mp4",
    "mp4": "video-mp4", "mkv": "video-x-matroska", "webm": "video-webm", "avi": "video-x-msvideo", "mov": "video-quicktime",
    "json": "application-json", "py": "text-x-python", "html": "text-html", "css": "text-css", "js": "text-javascript",
}
_KIND_ICONS = {
    "archive": "package-x-generic", "windows": "application-x-executable", "package": "application-x-executable",
    "appimage": "application-x-executable", "java": "application-x-executable", "android": "application-x-executable",
    "disc": "application-x-cd-image", "pdf": "application-pdf", "doc": "x-office-document", "sheet": "x-office-spreadsheet",
    "slides": "x-office-presentation", "book": "application-epub+zip", "text": "text-x-generic", "image": "image-x-generic",
    "audio": "audio-x-generic", "video": "video-x-generic", "code": "text-x-script", "web": "text-html", "font": "font-ttf",
    "mail": "application-msoutlook", "torrent": "application-x-bittorrent",
}


def icon_name(name: str) -> str:
    """The icon in the theme for a file with this name ('unknown' when BugOS does not know what it is)."""
    ext = extension(name)
    return _ICONS.get(ext) or next((_KIND_ICONS[key] for key, kind in KINDS.items() if ext in kind.extensions), "unknown")


def found_by(words: list[str], key: str, ext: str) -> bool:
    """Does a file with this name (as a search key, see zoeksleutel) and extension go with everything you typed? A word is in the name, or
    it is a word for its kind: 'zip', 'photo', or 'budget excel' for 'Budget 2027.xlsx'."""
    return all(word in key or word == ext or ext in _WORDS.get(word, ()) for word in words)


# ================================================================ the picture ===

SIGNS = {   # on a 24 x 24 grid, like bugos_ui.LIJN
    "lines": '<path d="M5 6.5h14M5 12h14M5 17.5h8"/>',
    "pdf": '<path d="M5 5.5h6v6H5zM15 6h4M15 11h4M5 17.5h14"/>',
    "grid": '<path d="M4 5h16v14H4zM4 9.7h16M4 14.3h16M10 5v14"/>',
    "slides": '<path d="M3.5 5h17v10.5h-17zM12 15.5V20M8 20h8M8 12V9.5M12 12V8M16 12v-1.5"/>',
    "play": '<path fill="{k}" d="M7.5 5v14l11-7z"/>',
}
# The picture is square, 80 x 80; a sheet is 62 wide, in the middle of it.
BOX = 80
_PAGE = "M15 1H53.5L70 17.5V73a6 6 0 0 1-6 6H15a6 6 0 0 1-6-6V7a6 6 0 0 1 6-6z"
_FOLD = "M53.5 1V12a5.5 5.5 0 0 0 5.5 5.5H70z"
_FOLDER = "M8 12H29a5 5 0 0 1 3.6 1.5L38 19H72a6 6 0 0 1 6 6V64a6 6 0 0 1-6 6H8a6 6 0 0 1-6-6V18a6 6 0 0 1 6-6z"
# Where the extension goes: the middle, the top, the widest it may be, how high the letters are.
LABEL = {"page": (39.5, 58, 52, 13), "paper": (39.5, 58, 52, 13), "app": (40, 52, 58, 13), "zip": (27, 49, 40, 14), "disc": (40, 59, 40, 10)}


def _sign(name: str, signs: Mapping[str, str], x: float, y: float, size: float, colour: str, width: float) -> str:
    """A sign of size x size with its corner at x, y; width: of its lines, in the units of the picture."""
    s = size / 24
    inner = (SIGNS.get(name) or signs[name]).replace("{k}", colour)
    return (f'<g transform="translate({x:g} {y:g}) scale({s:g})" fill="none" stroke="{colour}" stroke-width="{width / s:.3g}" '
            f'stroke-linecap="round" stroke-linejoin="round">{inner}</g>')


def label_colour(kind: Kind) -> str:
    """The colour of the extension on the picture ("" on white paper: the colour of the kind itself)."""
    return {"zip": INK, "paper": kind.colour}.get(kind.shape, "#FFFFFF")


def picture(kind: Kind, signs: Mapping[str, str], theme: Callable[[str], str], label: bool = True) -> str:
    """The big picture as the inside of an SVG with viewBox 0 0 80 80. signs: the line icons (bugos_ui.LIJN). theme("surface") and
    theme("edge") give the attributes of what follows light and dark. label: is there room to keep for the extension?"""
    c, white = kind.colour, "#FFFFFF"
    if kind.shape == "paper":
        lines = "M20 27H59M20 36H59M20 45H46" + ("" if label else "M20 54H59M20 63H50")
        return (f'<path fill="{theme("surface")}" d="{_PAGE}"/>'
                f'<path fill="none" stroke="{theme("edge")}" stroke-width="2" stroke-linejoin="round" d="{_PAGE}{_FOLD}"/>'
                f'<path fill="none" stroke="{theme("edge")}" stroke-width="3" stroke-linecap="round" d="{lines}"/>')
    if kind.shape == "zip":
        teeth = "".join(f"M{x} {y}h5" for y, x in zip(range(23, 48, 5), (58, 63, 58, 63, 58)))
        return (f'<path fill="{c}" d="{_FOLDER}"/>'
                f'<path fill="{white}" fill-opacity="0.38" d="M2 29V25a6 6 0 0 1 6-6H72a6 6 0 0 1 6 6v4a6 6 0 0 0-6-6H8a6 6 0 0 0-6 6z"/>'
                f'<path fill="none" stroke="{INK}" stroke-width="3" d="{teeth}"/>'
                f'<path fill="none" stroke="{INK}" stroke-width="3" stroke-linejoin="round" d="M59 48h8v13a4 4 0 0 1-8 0z"/>')
    if kind.shape == "disc":
        return (f'<path fill="{c}" fill-rule="evenodd" d="M40 2a38 38 0 1 0 0 76 38 38 0 0 0 0-76zM40 33a7 7 0 1 1 0 14 7 7 0 0 1 0-14z"/>'
                f'<circle cx="40" cy="40" r="14" fill="none" stroke="{white}" stroke-opacity="0.75" stroke-width="2.5"/>'
                f'<path fill="none" stroke="{white}" stroke-opacity="0.45" stroke-width="4" stroke-linecap="round" '
                f'd="M14.5 33A27 27 0 0 1 33 14.5"/>')
    if kind.shape == "app":
        size, y = (34, 13) if label else (44, 18)
        return (f'<rect x="4" y="5" width="72" height="70" rx="16" fill="{c}"/>'
                + _sign(kind.sign, signs, 40 - size / 2, y, size, white, 3.4))
    size, y = (32, 20) if label else (40, 24)
    return (f'<path fill="{c}" d="{_PAGE}"/><path fill="{white}" fill-opacity="0.45" d="{_FOLD}"/>'
            + _sign(kind.sign, signs, 39.5 - size / 2, y, size, white, 3.4))


def small_picture(kind: Kind, signs: Mapping[str, str], theme: Callable[[str], str]) -> str:
    """The same for a row in a list (16 to 24 pixels), with viewBox 0 0 24 24: no extension, a bigger sign and thicker lines."""
    c, white = kind.colour, "#FFFFFF"
    page = "M6 1.5h8.5L20 7v13.5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-17a2 2 0 0 1 2-2z"
    if kind.shape == "paper":
        return (f'<path fill="{theme("surface")}" d="{page}"/>'
                f'<path fill="none" stroke="{theme("strong")}" stroke-width="1.4" stroke-linejoin="round" d="{page}"/>'
                f'<path fill="none" stroke="{theme("strong")}" stroke-width="1.6" stroke-linecap="round" d="M8 11h8M8 14.5h8M8 18h4.5"/>')
    if kind.shape == "zip":
        return (f'<path fill="{c}" d="M3 3.5h6.2l2.3 2.5H21a2 2 0 0 1 2 2v10.5a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2z"/>'
                f'<path fill="none" stroke="{INK}" stroke-width="1.7" d="M14.5 7.8h2.2M16.7 10.2h2.2M14.5 12.6h2.2"/>'
                f'<path fill="{INK}" d="M15 14.4h3.4v2.6a1.7 1.7 0 0 1-3.4 0z"/>')
    if kind.shape == "disc":
        return (f'<path fill="{c}" fill-rule="evenodd" d="M12 1.5a10.5 10.5 0 1 0 0 21 10.5 10.5 0 0 0 0-21zM12 9.6a2.4 2.4 0 1 1 0 4.8 '
                f'2.4 2.4 0 0 1 0-4.8z"/><circle cx="12" cy="12" r="5" fill="none" stroke="{white}" stroke-width="1.3"/>')
    if kind.shape == "app":
        return f'<rect x="1.5" y="1.5" width="21" height="21" rx="5.5" fill="{c}"/>' + _sign(kind.sign, signs, 5, 5, 14, white, 1.7)
    return (f'<path fill="{c}" d="{page}"/><path fill="{white}" fill-opacity="0.45" d="M14.5 1.5V5a2 2 0 0 0 2 2H20z"/>'
            + _sign(kind.sign, signs, 6, 8.5, 12, white, 1.6))
