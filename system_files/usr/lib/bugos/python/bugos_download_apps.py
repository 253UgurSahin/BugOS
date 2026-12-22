"""Downloaded apps: install them, not only extract them. The logic, without a window (Beta).

People download apps from the app's own website: code-stable-x64-1797643138.tar.gz for Visual Studio Code,
discord-0.0.76.deb, Obsidian-1.7.7.AppImage. On their own, those only extract or end up in a container. BugOS
recognises them by their file name (/usr/share/bugos/linux-downloads.txt) and offers the same app from the Store,
where it gets updates with everything else (bugos_download_window.py shows the offer; bugos-uitpakken, bugos-package
and bugos-appimage ask it first, and the downloads watcher offers it as a notification).

An archive that is not a known app but holds a Linux program (a folder with an ELF program, a .desktop file or a bin/
folder) can be installed as it is: it is extracted into ~/.local/share/bugos/apps/<name>/, its program and icon are
found, and a starter bugos-downloaded-<name>.desktop goes into ~/.local/share/applications, so it is in Start.
Removing it (Settings > Apps, or My apps in the Store) deletes that folder and the starter. A newer version replaces
what the older archive brought and nothing else: many games and portable programs save in their own folder.

No Qt here: the downloads watcher and the tests use it too.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from bugos_base import t, visible_name
from bugos_desktop import forget_startup

LIST = Path(os.environ.get("BUGOS_LINUX_DOWNLOADS", "/usr/share/bugos/linux-downloads.txt"))
CATALOG = Path(os.environ.get("BUGOS_STORE_JSON", "/usr/share/bugos/store.json"))
APP_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")

ARCHIVES = (".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tbz", ".tar.zst", ".tzst", ".zip")
# A browser writes a download under one of these names and renames it when it is complete.
PARTIAL = (".part", ".crdownload", ".download", ".partial", ".tmp", ".opdownload", ".!ut")

# The generic install of a program archive.
PREFIX = "bugos-downloaded-"
KEY = "X-BugOS-Downloaded"
# Programs in an archive that are never the app itself.
NOT_MAIN = re.compile(r"(^|[-_.])(sandbox|crashpad|crash[-_]?handler|chrome[-_]sandbox|update|updater|uninstall|"
                      r"helper|launcher[-_]helper|elevate|gpu[-_]process|inspector|fsnotifier|repair|restarter|"
                      r"jcef[-_]helper|ltedit|remote[-_]dev[-_]server|format|ssh|askpass)($|[-_.])", re.I)
# Scripts in the top of a source tarball: such an archive is source code, not a program to install.
SOURCE_MARKERS = {"configure", "configure.ac", "cmakelists.txt", "makefile.am", "meson.build", "setup.py",
                  "pyproject.toml", "cargo.toml", "package.json", "go.mod", "build.gradle", "pom.xml"}
NO_EXTENSION_OK = (".appimage", ".x86_64", ".x86-64", ".bin", ".run")
MAX_ICON = 5_000_000
# In the program's folder: the files its archive brought. The rest is the user's (saved games, settings).
LIST_FILE = ".bugos-files.json"
MAX_SUM = 64 * 1024 * 1024   # a bigger file is no settings file: not worth reading it for a checksum
# Words that do not say which program it is, in the name of a download or of its program file.
NO_NAME = re.compile(r"v?\d+|x\d+|x86|amd64|arm64|aarch64|linux\d*|app|application|bin|build|client|demo|download|game|"
                     r"latest|launch|launcher|main|new|player|portable|program|programma|release|run|setup|start|test")


# ============================================================================================ recognising ===

@dataclass(frozen=True)
class DownloadApp:
    """A known app a download belongs to: the Store id and its name (name_en when the name holds a Dutch word)."""
    id: str
    name: str
    name_en: str = ""
    pattern: str = ""

    @property
    def display(self) -> str:
        return t(self.name, self.name_en or self.name)


def kind(name: str | os.PathLike) -> str:
    """'archive', 'deb', 'rpm', 'appimage' or '' (not something this handles), by the file name."""
    low = Path(name).name.lower()
    if low.endswith(ARCHIVES):
        return "archive"
    for ext in ("deb", "rpm", "appimage"):
        if low.endswith("." + ext):
            return ext
    return ""


def is_partial(name: str | os.PathLike) -> bool:
    """A download that is not complete yet (a browser renames it when it is), or a hidden file."""
    low = Path(name).name.lower()
    return low.startswith(".") or low.endswith(PARTIAL)


def load_list(path: Path | None = None) -> list[DownloadApp]:
    """The lines of linux-downloads.txt (pattern|Name|id[|English name]); a broken line is skipped."""
    out = []
    try:
        lines = (path or LIST).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        f = line.split("|")
        if len(f) < 3 or not f[0] or not f[1] or not APP_ID.match(f[2]):
            continue
        out.append(DownloadApp(f[2], f[1], f[3] if len(f) > 3 else "", f[0].lower()))
    return out


_LIST_CACHE: list[DownloadApp] | None = None


def recognise(name: str | os.PathLike, entries: list[DownloadApp] | None = None) -> DownloadApp | None:
    """The app a downloaded file belongs to, or None. Only for the kinds this handles, never for a partial download.
    'code-stable-x64-1797643138 (1).tar.gz' (a second download of the same file) is recognised too."""
    global _LIST_CACHE
    base = Path(name).name
    if not kind(base) or is_partial(base):
        return None
    low = re.sub(r" \(\d+\)(?=\.)", "", base.lower())
    if entries is None:
        if _LIST_CACHE is None:
            _LIST_CACHE = load_list()
        entries = _LIST_CACHE
    return next((e for e in entries if fnmatch.fnmatchcase(low, e.pattern)), None)


def catalog_app(app_id: str) -> dict | None:
    """The app's entry in store.json, or None."""
    try:
        apps = json.loads(CATALOG.read_text(encoding="utf-8")).get("apps", [])
    except (OSError, ValueError, AttributeError):
        return None
    return next((a for a in apps if isinstance(a, dict) and a.get("id") == app_id), None)


def store_way(app_id: str) -> str:
    """How the Store installs it: 'queue' (a Flathub app: bugos-store --install follows its queue) or 'page' (a
    'direct' or 'builtin' app: the Store opens its page, where Install does the rest)."""
    entry = catalog_app(app_id)
    if entry is not None and (entry.get("direct") or entry.get("builtin")):
        return "page"
    return "queue"


def _flatpak_exports() -> list[Path]:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    roots = os.environ.get("BUGOS_FLATPAK_EXPORTS")
    if roots:
        return [Path(r) for r in roots.split(":") if r]
    return [Path("/var/lib/flatpak/exports/share"), data / "flatpak/exports/share"]


def installed_desktop(app_id: str) -> Path | None:
    """The starter of the app when it is installed (a Flatpak, or a Store 'direct' app), else None."""
    if not APP_ID.match(app_id or ""):
        return None
    for root in _flatpak_exports():
        p = root / "applications" / f"{app_id}.desktop"
        if p.is_file():
            return p
    try:
        import bugos_store_direct as direct
        if app_id in direct.installed_ids():
            p = direct.desktop_path(app_id)
            return p if p.is_file() else None
    except (ImportError, OSError, ValueError):
        pass
    return None


def size_text(n: int) -> str:
    """'348 MB', '1.2 GB' (with a comma in Dutch)."""
    value, unit = float(n), "B"
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024
        if value < 1024 or unit == "TB":
            break
    text = f"{value:.1f}" if value < 10 else f"{value:.0f}"
    if text.endswith(".0"):
        text = text[:-2]
    return (text.replace(".", ",") if t("nl", "en") == "nl" else text) + f" {unit}"


# ============================================================================== a program in an archive ===

def _parts(name: str) -> tuple[str, ...]:
    name = name.replace("\\", "/")
    return tuple(p for p in name.split("/") if p not in ("", "."))


def _candidate_name(base: str) -> bool:
    """A file name that can be a program: no extension, or one programs use (not .so, .txt, .png...)."""
    low = base.lower()
    if low.endswith(NO_EXTENSION_OK):
        return True
    return "." not in low.strip(".") and not NOT_MAIN.search(low)


def looks_like_program(items) -> bool:
    """Does this archive listing look like a Linux program to install (not photos, documents or source code)?

    items: (name, is_dir, executable) for every entry, as bugos_uitpakken.lijst gives them. A program: an executable
    with a program's name near the top (in a folder of its own or in bin/), or a .desktop file next to an executable.
    Source code (configure, CMakeLists.txt, package.json... at the top) does not count."""
    entries = []
    for name, is_dir, executable in items:
        parts = _parts(name)
        if parts and not any(p == ".." for p in parts):
            entries.append((parts, bool(is_dir), bool(executable)))
    if not entries:
        return False
    tops = {p[0] for p, _d, _x in entries}
    strip = 1 if len(tops) == 1 and any(len(p) > 1 for p, _d, _x in entries) else 0
    has_desktop = False
    has_exec = False
    for parts, is_dir, executable in entries:
        rel = parts[strip:]
        if not rel:
            continue
        if len(rel) == 1 and rel[0].lower() in SOURCE_MARKERS:
            return False
        if is_dir:
            continue
        if rel[-1].lower().endswith(".desktop") and len(rel) <= 4:
            has_desktop = True
        if not executable:
            continue
        has_exec = True
        in_bin = len(rel) >= 2 and rel[-2] == "bin" and len(rel) <= 3
        if (len(rel) <= 2 and _candidate_name(rel[-1])) or in_bin:
            return True
    return has_desktop and has_exec


def _clean(text: str, n: int = 200) -> str:
    return visible_name(re.sub(r"[\x00-\x1f\x7f]", " ", str(text)).strip()[:n])


def _control_chars(text: str) -> bool:
    return re.search(r"[\x00-\x1f\x7f]", text) is not None


def slug(text: str) -> str:
    """A safe name for folders and files: lower case letters, digits and dashes."""
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "app"


def name_from_archive(path: str | os.PathLike) -> str:
    """'foo-1.2.3-linux-x64.tar.gz' -> 'Foo', 'My_Tool_v2.zip' -> 'My Tool'."""
    base = Path(path).name
    low = base.lower()
    for ext in ARCHIVES:
        if low.endswith(ext):
            base = base[:-len(ext)]
            break
    base = re.sub(r" \(\d+\)$", "", base)
    first = re.split(r"[-_ .]v?\d", base, maxsplit=1)[0] or base
    first = re.split(r"[-_.](linux|x64|x86|amd64|arm64|aarch64|portable|stable|release)\b", first, flags=re.I)[0] \
        or first
    words = first.replace("_", " ").replace("-", " ").strip()
    return _clean(words[:1].upper() + words[1:], 80) or t("Programma", "Program")


def apps_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "bugos" / "apps"


def starters_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications"


def _is_elf(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def _is_script(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def _inside(root: Path, p: Path) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(root), os.path.realpath(p)]) == os.path.realpath(root)
    except ValueError:
        return False


def _read_desktop(p: Path) -> dict[str, str]:
    """The [Desktop Entry] group of a .desktop file (the first value of a key wins)."""
    values: dict[str, str] = {}
    group = False
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            group = line == "[Desktop Entry]"
            continue
        if group and "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            values.setdefault(k.strip(), v.strip())
    return values


def _walk(root: Path, depth: int = 4):
    """Every file under root up to depth folders down, without following links to folders."""
    stack = [(root, 0)]
    while stack:
        folder, d = stack.pop()
        try:
            children = sorted(folder.iterdir())
        except OSError:
            continue
        for c in children:
            if c.is_dir() and not c.is_symlink():
                if d < depth:
                    stack.append((c, d + 1))
            else:
                yield c, d


def _executables(root: Path) -> list[tuple[Path, int]]:
    """(program, depth) for every executable ELF program or script in the top of root."""
    out = []
    for p, d in _walk(root, 3):
        if not p.is_file() or not _inside(root, p) or not os.access(p, os.X_OK):
            continue
        if _is_elf(p) or _is_script(p):
            out.append((p, d))
    return out


def _from_desktop(root: Path, d: dict[str, str]) -> Path | None:
    """The program a .desktop file in the archive starts: its Exec= word, found inside root (an absolute path such
    as /opt/App/app means 'app' somewhere in the archive)."""
    exec_ = d.get("Exec", "").strip()
    if not exec_:
        return None
    first = exec_.split()[0].strip('"')
    if first == "env":
        words = [w for w in exec_.split()[1:] if "=" not in w]
        first = words[0].strip('"') if words else ""
    base = PurePosixPath(first).name
    if not base or base.startswith("%"):
        return None
    for p, _d in _executables(root):
        if p.name == base:
            return p
    return None


def find_program(root: Path, hint: str) -> tuple[Path | None, dict[str, str]]:
    """The main program in an extracted archive, and the .desktop values it came with ({} without one).

    First the program a .desktop file in the archive starts; else the executable named like the app (hint, e.g.
    'android-studio' finds bin/studio.sh through 'studio'); else the only ELF program near the top. Helpers such as
    chrome-sandbox or crashpad_handler are never the main program."""
    desktops = [p for p, d in _walk(root, 4) if p.suffix == ".desktop" and p.is_file() and _inside(root, p)]
    for dp in desktops:
        d = _read_desktop(dp)
        if d.get("Type", "Application") != "Application" or d.get("NoDisplay", "").lower() == "true":
            continue
        prog = _from_desktop(root, d)
        if prog is not None:
            return prog, d
    candidates = [(p, dep) for p, dep in _executables(root) if not NOT_MAIN.search(p.name)
                  and not p.name.lower().endswith((".so",)) and ".so." not in p.name]
    if not candidates:
        return None, {}
    words = [w for w in re.split(r"[^a-z0-9]+", hint.lower()) if len(w) > 1]

    def named(p: Path) -> bool:
        stem = p.name.lower().removesuffix(".sh").removesuffix(".appimage")
        return stem in (slug(hint), hint.lower().replace(" ", "")) or any(w == stem for w in words)

    def score(item: tuple[Path, int]) -> tuple:
        p, dep = item
        return (not named(p), not _is_elf(p), p.parent.name != "bin" and dep > 0, dep, len(p.name), p.name)

    p = sorted(candidates, key=score)[0][0]
    # A script is only the program when it is named like the app or sits in bin/ (not 'install.sh' in a manual).
    if not _is_elf(p) and not named(p) and p.parent.name != "bin":
        return None, {}
    return p, {}


def find_icon(root: Path, desktop: dict[str, str], hint: str, program: Path | None) -> Path | None:
    """The app's icon in the archive: the .desktop file's Icon= (a path or a name), else a .png/.svg named like the
    app, else one called icon or logo. The biggest PNG wins."""
    names = []
    icon = desktop.get("Icon", "").strip()
    if icon:
        names.append(PurePosixPath(icon).stem.lower() if "/" in icon or icon.endswith((".png", ".svg")) else
                     icon.lower())
    names += [slug(hint), hint.lower().replace(" ", ""), *(w for w in re.split(r"[^a-z0-9]+", hint.lower()) if w)]
    if program is not None:
        names.append(program.name.lower().removesuffix(".sh"))
    names += ["icon", "logo", "app"]
    best: tuple[int, int, Path] | None = None
    for p, _d in _walk(root, 6):
        if p.suffix.lower() not in (".png", ".svg") or not p.is_file() or not _inside(root, p):
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size > MAX_ICON:
            continue
        stem = p.stem.lower()
        rank = next((i for i, n in enumerate(names) if n and (stem == n or stem.startswith(n + "_")
                                                                or stem.startswith(n + "-"))), None)
        if rank is None:
            continue
        m = re.search(r"(\d+)x\d+", str(p.relative_to(root)))
        px = int(m.group(1)) if m else (512 if p.suffix == ".svg" else min(size // 100, 400))
        key = (rank, -px, p)
        if best is None or key[:2] < best[:2]:
            best = key
    return best[2] if best else None


def _exec_quote(word: str) -> str:
    """One word for Exec= in a .desktop file: in double quotes with \\ before ", `, $ and \\; a % doubled."""
    s = word.replace("%", "%%")
    for ch in ("\\", '"', "`", "$"):
        s = s.replace(ch, "\\" + ch)
    return f'"{s}"'


# ================================================================================= a newer version, or another ===

def _files(root: Path) -> list[Path]:
    """Every file and link under root, relative to it (a link to a folder is a link). OSError when a folder cannot be
    read: then it is not known what is in it."""
    def stop(e: OSError) -> None:
        raise e
    out = []
    for folder, dirs, files in os.walk(root, onerror=stop):
        for name in files + [d for d in dirs if os.path.islink(os.path.join(folder, d))]:
            p = Path(folder, name)
            if p.is_symlink() or stat.S_ISREG(p.lstat().st_mode):
                out.append(p.relative_to(root))
    return out


def _content(p: Path) -> str:
    """What is in a file or link, to compare two of them ('' = a folder, or too big to read)."""
    if p.is_symlink():
        return f"-> {os.readlink(p)}"
    if not p.is_file() or p.stat().st_size > MAX_SUM:
        return ""
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _write_list(root: Path, hint: str, program: Path) -> None:
    """Remember what the archive brought, before anything of the user is added."""
    files = {}
    for rel in _files(root):
        st = (root / rel).lstat()
        files[str(rel)] = [st.st_size, st.st_mtime_ns, _content(root / rel)]
    new = root / f"{LIST_FILE}.new"
    new.write_text(json.dumps({"name": hint, "program": str(program), "files": files}), encoding="utf-8")
    os.replace(new, root / LIST_FILE)


def _read_list(root: Path) -> dict:
    """That list; {} for a program an older BugOS installed, or when it cannot be read."""
    try:
        d = json.loads((root / LIST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and isinstance(d.get("files"), dict) else {}


def _starter(app_id: str) -> Path:
    return starters_dir() / f"{PREFIX}{app_id}.desktop"


def _same_program(folder: Path, hint: str, program: Path) -> bool:
    """Is the program in this folder another version of the one being installed? Two programs can come under one file
    name ('linux-x64.tar.gz'), so their program files must have the same name too. In doubt they are two programs."""
    def key(name: str) -> str:
        return re.sub(r"[\W_]+", " ", name.lower()).strip()

    def program_key(name: str) -> str:   # 'Godot_v4.3-stable_linux.x86_64' -> 'godot', 'studio.sh' -> 'studio'
        name = re.sub(r"\.(sh|py|bin|run|x86_64|x86-64|x64|x86|appimage)$", "", Path(name).name, flags=re.I)
        return key(name_from_archive(name))

    known = _read_list(folder)
    if not known:
        starter = _read_desktop(_starter(folder.name))
        if starter.get(KEY) != str(folder):
            return False
        found, _desktop = find_program(folder, hint)
        known = {"name": hint if slug(hint) != "app" else starter.get("Name", ""), "program": found or ""}
    name, main = key(hint), program_key(str(program))
    if all(NO_NAME.fullmatch(word) for word in f"{name} {main}".split()):
        return False
    return key(str(known.get("name"))) == name and program_key(str(known.get("program"))) == main


def _app_id(hint: str, program: Path) -> str:
    """The name of the program's folder: the one an older version of it has, else a free one ('linux', 'linux-2')."""
    first = slug(hint)
    ids = [first, *(f"{first[:55].rstrip('-')}-{n}" for n in range(2, 1000))]
    taken = [i for i in ids if os.path.lexists(apps_dir() / i)]
    return next((i for i in taken if _same_program(apps_dir() / i, hint, program)),
                None) or next(i for i in ids if i not in taken)


def _keep_own_files(old: Path, new: Path) -> list[str]:
    """Put what the archive of the old version did not bring, or what changed since, in the new version too. Where both
    have a file: the changed one stays when the archives bring the same one, else the new one goes in and the changed one
    is kept with '.old' behind its name. Returns those names. Nothing in the old folder changes."""
    known, brings = _read_list(old), _read_list(new)["files"]
    brought = known.get("files", {})
    try:
        installed_ns = _starter(old.name).stat().st_mtime_ns
    except OSError:
        installed_ns = 0
    kept: list[str] = []

    def aside(path: Path) -> Path:
        """This name with '.old' behind it: the new version has something else with that name."""
        while os.path.lexists(path):
            path = path.with_name(f"{path.name}.old")
        return path

    for rel in _files(old):
        source, was = old / rel, brought.get(str(rel))
        st = source.lstat()
        if rel == Path(LIST_FILE) or (was and was[:2] == [st.st_size, st.st_mtime_ns]):
            continue
        target = new
        for part in rel.parts[:-1]:
            target /= part
            if os.path.lexists(target) and (target.is_symlink() or not target.is_dir()):
                target = target.with_name(f"{target.name}.old")   # a folder in the old version, no folder in the new one
                kept += [n for n in (str(target.relative_to(new)),) if n not in kept]
        target /= rel.name
        if os.path.lexists(target):
            now = _content(target)
            if now and now == _content(source):
                continue
            if was and was[2] and was[2] == brings.get(str(rel), ["", "", ""])[2]:
                target.unlink()
            elif not source.is_symlink() and _is_elf(source) or (not known and st.st_ctime_ns <= installed_ns):
                continue   # the old program itself, or (no list) a file that did not change since it was installed
            else:
                target = aside(target)
                kept.append(str(target.relative_to(new)))
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(source, target, follow_symlinks=False)   # in both folders, so it is always in one of them
        except OSError:
            shutil.copy2(source, target, follow_symlinks=False)
    return kept


def kept_text(kept: list[str]) -> str:
    """One line for the user about the files that got another name in an update ('' = none)."""
    if not kept:
        return ""
    if len(kept) == 1:
        new = Path(kept[0]).name
        return t("Je aangepaste '{name}' is bewaard als '{new}'.", "Your changed '{name}' was kept as '{new}'.").format(
            name=re.sub(r"(\.old)+$", "", new), new=new)
    return t("{n} aangepaste bestanden zijn bewaard, met .old achter de naam.",
             "{n} changed files were kept, with .old after the name.").format(n=len(kept))


class InstallError(Exception):
    """why: 'no-program' (nothing to start in it), 'space' (disk full), 'failed'."""

    def __init__(self, why: str, detail: str = ""):
        super().__init__(f"{why}: {detail}")
        self.why = why


def _old_versions(base: Path) -> list[tuple[Path, str]]:
    """(folder, id of the program) of the old versions that an update moved out of the way, the newest first."""
    found = [(p, m[1]) for p in base.glob(".old-*") if (m := re.fullmatch(r"\.old-(.+)-\d+", p.name)) and p.is_dir()]
    return sorted(found, key=lambda x: x[0].lstat().st_ctime_ns, reverse=True)


def _clean_up(base: Path) -> None:
    """What installs that were cut off (no power, a crash) left hidden in base. An old version that was already out of its
    place goes back. One that may have files of the user that are nowhere else stays."""
    for p in base.glob(".new-*"):
        shutil.rmtree(p, ignore_errors=True)
    for p, app_id in _old_versions(base):
        folder, known = base / app_id, base / app_id / LIST_FILE
        if not folder.is_dir() and _starter(app_id).is_file():
            os.replace(p, folder)
        elif known.is_file() and known.stat().st_mtime_ns <= p.lstat().st_ctime_ns:
            # The new version got the files of the user after its list was written, and before it came in this place.
            _delete(p)
        else:      # (from an older BugOS, which did not do that)
            print(f"bugos-download-app: {p} stays: its files may be nowhere else", file=sys.stderr)


def _delete(folder: Path) -> None:
    if folder.is_symlink():      # the program was put on another drive: what is there stays
        folder.unlink(missing_ok=True)
    else:
        shutil.rmtree(folder, ignore_errors=True)


@contextlib.contextmanager
def _installing():
    """Held while a program is installed. When nobody else has it, nobody is using what is hidden in apps_dir()."""
    run = os.environ.get("XDG_RUNTIME_DIR", "")
    folder = Path(run) if run and os.path.isdir(run) else \
        Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "bugos"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        lock = open(folder / "bugos-download-app.lock", "w")      # noqa: SIM115  (closed below)
    except OSError:      # no lock possible: then without, and nothing is cleared up
        yield
        return
    with lock:
        with contextlib.suppress(OSError):      # another install is running
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _clean_up(apps_dir())
        with contextlib.suppress(OSError):
            fcntl.flock(lock, fcntl.LOCK_SH)
        yield


def install_archive(archive: str | os.PathLike, progress=None, stop=None, total=None) -> dict:
    """Install a program archive for this account: extract it into apps_dir()/<slug>/, find its program and icon,
    and put a starter in Start. Returns {'id', 'name', 'folder', 'program', 'starter', 'kept'}; raises InstallError.
    total(bytes): how much there is to extract, before the first progress(done_bytes, name).

    A newer download of the same program replaces the old folder (after the new one is complete, with everything the
    old archive did not bring: see _keep_own_files). Another program with the same file name gets its own folder. The
    archive itself stays where it is."""
    with _installing():
        return _install(Path(archive).resolve(), progress, stop, total)


def _install(archive: Path, progress, stop, total) -> dict:
    import bugos_uitpakken as up
    try:
        items = up.lijst(archive, stop=stop)
    except up.Fout as e:
        raise InstallError("space" if e.soort == "ruimte" else "stopped" if e.soort == "stop" else "failed",
                           e.soort) from None
    if total is not None:
        total(up.totale_grootte(items))
    hint = name_from_archive(archive)
    base = apps_dir()
    tmp = base / f".new-{slug(hint)}-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    strip = 1 if up.gemeenschappelijke_map(items) else 0
    try:
        base.mkdir(parents=True, exist_ok=True)
        up.uitpakken(archive, tmp, strip=strip, voortgang=progress, stop=stop)
    except up.Fout as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise InstallError("space" if e.soort == "ruimte" else "stopped" if e.soort == "stop" else "failed",
                           e.soort) from None
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise InstallError("space" if e.errno == errno.ENOSPC else "failed", str(e)) from None
    program, desktop = find_program(tmp, hint)
    if program is None:
        shutil.rmtree(tmp, ignore_errors=True)
        raise InstallError("no-program", archive.name)
    icon = find_icon(tmp, desktop, hint, program)
    rel_program = program.relative_to(tmp)
    app_slug = _app_id(hint, rel_program)
    folder = base / app_slug
    in_start = {a["id"]: a["name"] for a in installed()}
    lang = (os.environ.get("LANGUAGE") or os.environ.get("LANG") or "en")[:2]
    name = _clean(desktop.get(f"Name[{lang}]") or desktop.get("Name") or in_start.get(app_slug, hint), 80) or hint
    taken = {n.lower() for i, n in in_start.items() if i != app_slug}
    if name.lower() in taken:      # another program is called that already: this one by its program file
        names = [name_from_archive(rel_program.name), *(f"{name} {n}" for n in range(2, len(taken) + 3))]
        name = next(n for n in names if n.lower() not in taken)
    rel_icon = icon.relative_to(tmp) if icon is not None else None
    # Exec, Path and Icon of the starter come from names in the archive: a control character (a new line) there
    # could add lines to it. No starter for such a program; the generic icon for such an icon.
    if _control_chars(str(base / app_slug / rel_program)):
        shutil.rmtree(tmp, ignore_errors=True)
        raise InstallError("no-program", archive.name)
    if rel_icon is not None and _control_chars(str(base / app_slug / rel_icon)):
        rel_icon = None
    old = base / f".old-{app_slug}-{os.getpid()}"
    try:
        _write_list(tmp, hint, rel_program)
        kept = _keep_own_files(folder, tmp) if folder.is_dir() else []
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise InstallError("space" if e.errno == errno.ENOSPC else "failed", str(e)) from None
    try:
        if folder.exists():
            os.replace(folder, old)
        os.replace(tmp, folder)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if old.exists() and not folder.exists():
            os.replace(old, folder)
        raise InstallError("failed", str(e)) from None
    _delete(old)
    program = folder / rel_program
    lines = ["[Desktop Entry]", "Type=Application", f"Name={name}"]
    comment = _clean(desktop.get(f"Comment[{lang}]") or desktop.get("Comment") or "")
    if comment:
        lines.append(f"Comment={comment}")
    lines += [f"Exec={_exec_quote(str(program))} %U", f"Path={program.parent}",
              f"Icon={folder / rel_icon if rel_icon is not None else 'application-x-executable'}",
              f"Categories={re.sub(r'[^A-Za-z0-9;-]', '', desktop.get('Categories', '')) or 'Utility;'}",
              "Terminal=false"]
    wmclass = re.sub(r"[^A-Za-z0-9._ -]", "", desktop.get("StartupWMClass", ""))[:100]
    if wmclass:
        lines.append(f"StartupWMClass={wmclass}")
    lines.append(f"{KEY}={folder}")
    starters = starters_dir()
    starters.mkdir(parents=True, exist_ok=True)
    starter = _starter(app_slug)
    new = starter.with_suffix(".new")
    new.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(new, starter)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(starters)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
    print(f"bugos-download-app: installed {archive.name} as {app_slug} ({rel_program})"
          + (f"; kept {kept}" if kept else ""), file=sys.stderr)
    return {"id": app_slug, "name": name, "folder": folder, "program": program, "starter": starter, "kept": kept}


def installed() -> list[dict]:
    """The programs installed this way: [{'id', 'name', 'folder', 'starter', 'icon'}], by name."""
    out = []
    folder = starters_dir()
    for starter in sorted(folder.glob(f"{PREFIX}*.desktop")) if folder.is_dir() else []:
        d = _read_desktop(starter)
        if KEY not in d:
            continue
        out.append({"id": starter.stem[len(PREFIX):], "name": d.get("Name", starter.stem),
                    "folder": Path(d[KEY]), "starter": starter, "icon": d.get("Icon", "")})
    return sorted(out, key=lambda a: a["name"].lower())


def remove(app_id: str) -> bool:
    """Remove an installed program: its folder (only inside apps_dir()) and its starter."""
    if slug(app_id) != app_id:
        return False
    found = False
    for a in installed():
        if a["id"] != app_id:
            continue
        found = True
        target = a["folder"]
        if target.parent == apps_dir() and target.name == app_id and not target.is_symlink():
            shutil.rmtree(target, ignore_errors=True)
        for old, old_id in _old_versions(apps_dir()):
            if old_id == app_id:
                _delete(old)
        a["starter"].unlink(missing_ok=True)
        forget_startup(a["starter"].name)
    if found:
        print(f"bugos-download-app: removed {app_id}", file=sys.stderr)
    return found


# ============================================================================================ downloads ===

def downloads_dir() -> Path:
    """The XDG Downloads folder (~/.config/user-dirs.dirs, in the user's language), else ~/Downloads."""
    home = Path.home()
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
    try:
        for line in conf.read_text(encoding="utf-8").splitlines():
            if line.startswith("XDG_DOWNLOAD_DIR="):
                path = Path(line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home)))
                if path != home and path.is_absolute():
                    return path
    except OSError:
        pass
    return home / "Downloads"
