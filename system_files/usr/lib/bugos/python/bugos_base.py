"""Taal en programma's starten: het deel van bugos_ui dat geen Qt nodig heeft.

Apps halen dit gewoon uit bugos_ui (from bugos_ui import t, start, draai ...).
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import locale
import os
import re
import shutil
import string
import subprocess
import sys
import threading
import time
import traceback
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path


def to_journal(text: str) -> None:
    """To the journal (journalctl -t bugos-files) and to stderr (for a program that the shell started, stderr is the journal
    already). Never fails."""
    text = text.encode("utf-8", "backslashreplace").decode()
    try:
        print(text, file=sys.stderr, flush=True)
        here = os.fstat(sys.stderr.fileno())
        if os.environ.get("JOURNAL_STREAM") != f"{here.st_dev}:{here.st_ino}":
            import syslog
            syslog.openlog(os.path.basename(sys.argv[0]) or "bugos", 0, syslog.LOG_USER)
            syslog.syslog(syslog.LOG_ERR, text)
    except Exception:  # noqa: BLE001  logging never stops anything
        pass


# =================================================================== taal ===

VERTALINGEN = Path("/usr/share/bugos/translations")


def _taal() -> str:
    """Twee-letter taalcode van de gebruiker, bijv. "nl", "en", "de", "tr"."""
    lang = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    if not lang:
        lang = locale.getlocale()[0] or ""
    # De taal die je in KDE kiest staat in LANGUAGE (bijv. "nl:en_US"): die gaat voor, net als bij
    # alle andere programma's. Behalve bij taal C: dan wil iemand bewust Engels.
    eerste = next((x for x in os.environ.get("LANGUAGE", "").split(":") if x), "")
    if eerste and lang.split(".")[0] not in ("C", "POSIX"):
        lang = eerste
    code = lang.split(".")[0].split("_")[0].lower()
    return code if code.isalpha() and len(code) in (2, 3) else "en"


def _parts(text: str) -> Counter | None:
    """What .format() (or printf, in a script) fills in. None: .format() stops with an error on this text."""
    try:
        return Counter(part[1:] for part in string.Formatter().parse(text) if part[1] is not None) + Counter(
            re.findall("%[sd]", text))
    except ValueError:
        return None


def other_parts(translations: dict[str, str]) -> list[str]:
    """The texts of which the translation has other parts to fill in: '{Link}' for '{link}'. A page that shows one does not
    open, or a name is missing in it (B414). Also for tools/collect-translations.py."""
    return [text for text, translation in translations.items()
            if translation and re.search("[{}%]", text + translation) and _parts(text) != _parts(translation)]


def _catalogus(taal: str) -> dict[str, str]:
    """Vertalingen van de community: Engelse tekst -> tekst in deze taal."""
    if taal in ("nl", "en"):
        return {}
    try:
        data = json.loads((VERTALINGEN / f"{taal}.json").read_text(encoding="utf-8"))
        found = {k: v for k, v in data.items() if isinstance(v, str) and v}
    except (OSError, ValueError, AttributeError):   # ook een kapot bestand (geen object) laat geen app vallen
        return {}
    wrong = other_parts(found)
    if wrong:
        to_journal(f"{taal}.json: these translations have other parts to fill in than the text, and are not used: {wrong}")
    return {k: v for k, v in found.items() if k not in wrong}


TAAL = _taal()
_CATALOGUS = _catalogus(TAAL)


def t(nl: str, en: str) -> str:
    """Geef de tekst in de taal van de gebruiker.

    Nederlands en Engels staan in de code zelf. Andere talen komen uit
    /usr/share/bugos/translations/<taal>.json (zie docs/TRANSLATING.md).
    Ontbreekt een vertaling, dan valt BugOS terug op Engels."""
    if TAAL == "nl":
        return nl
    return _CATALOGUS.get(en, en)


# =============================================================== numbers ===

# The languages with a decimal point. (The others that a translation can add have a comma.)
_POINT = {"en", "he", "hi", "ja", "ko", "ms", "th", "zh"}


def number(value: float, decimals: int | None = 1) -> str:
    """'3,2' in Dutch, '3.2' in English: the decimal sign of the language that the texts are in (B672). None: no more decimals
    than it needs."""
    text = f"{value:g}" if decimals is None else f"{value:.{decimals}f}"
    return text.replace(".", ",") if TAAL == "nl" or _CATALOGUS and TAAL not in _POINT else text


def size_text(n: float, exact: bool = False) -> str:
    """'1 byte', '350 MB', '3.2 GB': the size of a file or a drive, in units of 1000 as on its box (B688; memory counts in units of
    1024: bugos_tasks.memory_size). exact: a decimal from MB up for a large number too, for a copy that goes on or two sizes side by
    side."""
    if n < 1000:
        return t("1 byte", "1 byte") if int(n) == 1 else t("{n} bytes", "{n} bytes").format(n=int(n))
    decimals, unit = 0, ""
    for unit in ("kB", "MB", "GB", "TB"):
        n /= 1000
        decimals = 1 if n < 9.95 or exact and unit != "kB" else 0
        if round(n, decimals) < 1000:       # (999.6 kB is 1.0 MB)
            break
    return f"{number(n, decimals)} {unit}"


# ========================================================= this computer ===

MACHINE_ID = Path("/etc/machine-id")


def computer_id() -> str:
    """Eight characters that no other computer or account has, for the folder of a backup (B168). Made from the machine
    id, which itself stays on this computer. "" when there is no machine id."""
    try:
        machine = MACHINE_ID.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""
    if not re.fullmatch(r"[0-9a-f]{32}", machine):
        return ""
    return hashlib.sha256(f"BugOS backup {machine} {os.getuid()}".encode()).hexdigest()[:8]


def computer_folder(name: str) -> str:
    """The name of this computer's folder in a backup: a name you recognise, with the id behind it. Nothing gives a BugOS
    computer a name of its own, so most are 'bugos': then its model says which one it is."""
    if name == "bugos":
        from bugos_hardware import computer_model
        name = re.sub(r"[^A-Za-z0-9_.-]+", "-", computer_model())[:40].strip("-.") or name
    return "-".join(x for x in (name, computer_id()) if x)


def without_id(folder: str) -> str:
    """The part of such a folder name that says something to a person."""
    return re.sub(r"(?<=.)-[0-9a-f]{8}$", "", folder)


# ===================================================== programma's starten ===

def bestaat(programma: str) -> bool:
    return shutil.which(programma) is not None


def eigen_plek(cmd: tuple | list) -> list[str]:
    """Start een programma (met een .desktop-bestand) in zijn eigen systemd-scope, zoals KDE dat doet: dan ziet
    Taakbeheer het als dat programma (niet als deel van wie het startte) en kun je het daar sluiten (U125).
    Zonder systemd voor de gebruiker (of een opdracht zonder .desktop): gewoon zoals het was."""
    naam = os.path.basename(cmd[0]) if cmd else ""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    # Alleen namen die systemd in een eenheid toestaat; anders zou systemd-run weigeren en start er niets (U146).
    if not naam or not runtime or not os.path.exists(os.path.join(runtime, "systemd", "private")) or \
            not shutil.which("systemd-run") or not all(c.isascii() and (c.isalnum() or c in "-_.:") for c in naam):
        return list(cmd)
    mappen = [os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))] + \
        os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    if not any(os.path.exists(os.path.join(m, "applications", f"{naam}.desktop")) for m in mappen if m):
        return list(cmd)
    eenheid = "app-" + naam.replace("\\", "\\x5c").replace("-", "\\x2d") + f"-{os.getpid():x}{os.urandom(3).hex()}.scope"
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={eenheid}", "--", *cmd]


def start_process(*cmd: str) -> subprocess.Popen | None:
    """Like start, for a caller that wants to know when the program is done. None when it could not start."""
    try:
        return subprocess.Popen(eigen_plek(cmd), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except OSError:
        return None


def start(*cmd: str) -> bool:
    """Start een programma los op de achtergrond. Geeft False als het niet kon."""
    return start_process(*cmd) is not None


def open_folder(folder: Path) -> bool:
    """Show this folder in Files, and make it first when it is not there yet. A network drive that is off never answers: the window that
    asks does not wait for it (B706), Files says so. False: Files could not start."""
    def make() -> None:
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            log_error(f"cannot make {folder}")

    maker = threading.Thread(target=make, daemon=True, name="bugos-folder")
    maker.start()
    maker.join(0.15)
    return start("bugos-files", str(folder))


def kwin_script(code: str, naam: str = "bugos") -> bool:
    """Een klein KWin-script draaien (KWin beheert de vensters). Voor wat een app op Wayland zelf niet mag, zoals een
    eigen venster dat al open was naar voren halen. Geeft False als het niet kon (geen KWin, geen gdbus)."""
    import tempfile
    import time
    if not bestaat("gdbus"):
        return False
    map_ = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    naam = f"{naam}-{os.getpid()}-{int(time.time() * 1000)}"
    script = map_ / f"{naam}.js"
    bus = ["gdbus", "call", "--session", "--dest", "org.kde.KWin"]
    try:
        script.write_text(code, encoding="utf-8")
        uit = subprocess.run(bus + ["--object-path", "/Scripting", "--method", "org.kde.kwin.Scripting.loadScript",
                                    str(script), naam], capture_output=True, text=True, timeout=5).stdout
        nummer = uit.strip("()\n ,").split(",")[0].strip()
        if not nummer.lstrip("-").isdigit() or int(nummer) < 0:
            return False
        subprocess.run(bus + ["--object-path", f"/Scripting/Script{nummer}", "--method", "org.kde.kwin.Script.run"],
                       capture_output=True, timeout=5)
        subprocess.run(bus + ["--object-path", "/Scripting", "--method", "org.kde.kwin.Scripting.unloadScript", naam],
                       capture_output=True, timeout=5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        try:
            script.unlink()
        except OSError:
            pass


def naar_voren_script(pid: int) -> str:
    """KWin-script: de vensters van dit programma terug uit de taakbalk halen en het bovenste actief maken."""
    return ("for (const w of workspace.windowList()) {\n"
            "    if (w.pid === %d && w.normalWindow) {\n"
            "        if (w.minimized) { w.minimized = false; }\n"
            "        workspace.activeWindow = w;\n"
            "    }\n"
            "}\n") % int(pid)


def draai(*cmd: str, timeout: int = 20) -> tuple[int, str]:
    """Draai een programma en wacht op het antwoord. Geeft (code, tekst)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def log_error(what: str) -> None:
    """The error that is being handled, with where it happened, to the journal."""
    to_journal(f"{what}\n{traceback.format_exc()}")


def thread_run(run=None, *, failed=None):
    """For run() of every QThread and QRunnable (tools/test_edges.py checks that): an error in it goes to the journal, and
    the thread ends. An error that leaves QThread.run() freezes the whole program for good in PySide6 6.11 (B601).

        @thread_run
        @thread_run(failed=lambda self: self.done.emit(None))

    The signal 'finished' of the thread comes as always. failed: for a window that waits for another signal."""
    if run is None:
        return functools.partial(thread_run, failed=failed)

    @functools.wraps(run)
    def guarded(self) -> None:
        try:
            run(self)
        except BaseException:  # noqa: BLE001
            log_error(f"{type(self).__name__}.run went wrong")
            if failed is not None:
                try:
                    failed(self)
                except BaseException:  # noqa: BLE001  (the window is closed already)
                    log_error(f"{type(self).__name__}.run went wrong, and nobody could be told")
    return guarded


def kde_notice(file: str, groups: str | list[str], key: str, run=None) -> None:
    """Tell the KDE programs that run (KWin, PowerDevil, Plasma) that this setting changed, so that they read it again:
    KConfig's change notice. kwriteconfig6 --notify sends one too, but it stops right after that, and then its notice often
    never arrives (B273). busctl waits until the bus has it. The scripts have the same in lib.sh."""
    group = "\x1d".join([groups] if isinstance(groups, str) else groups)
    (run or draai)("busctl", "--user", "emit", "/" + re.sub(r"[^A-Za-z0-9/]", "_", file), "org.kde.kconfig.notify",
                   "ConfigChanged", "a{saay}", "1", group, "1", str(len(key.encode())), *map(str, key.encode()), timeout=5)


def kde_write(file: str, groups: str | list[str], key: str, value: str | None, run=None) -> bool:
    """Write one KDE setting (None: take it away) and tell the KDE programs that run. False: kwriteconfig6 could not write it."""
    groups = [groups] if isinstance(groups, str) else list(groups)
    cmd = ["kwriteconfig6", "--file", file, *(x for g in groups for x in ("--group", g)), "--key", key]
    if (run or draai)(*cmd, "--delete" if value is None else value, timeout=5)[0] != 0:
        return False
    kde_notice(file, groups, key, run)
    return True


def dbus_reply(bus, message, ms: int):
    """Send a D-Bus call and wait for its answer (a QDBusMessage; an error message after ms milliseconds). For a worker
    thread, and for calls that can take long because a password window opens first.

    Not bus.call(message, Block): PySide6 keeps Python's lock for as long as that waits, so the whole window stands
    still, also when the call runs on a worker thread (B137). asyncCall comes back at once and sleep lets go of the lock."""
    pending, pause = bus.asyncCall(message, ms), 0.001
    while not pending.isFinished():
        time.sleep(pause)
        pause = min(pause * 1.5, 0.05)
    return pending.reply()


def dbus_object(conn, path: str, interface, call, get=None, put=None) -> int:
    """Put an object on D-Bus (conn: a Gio.DBusConnection). Returns its number, for unregister_object. GLib 2.84 has a new
    name for this and writes a warning in the journal for the old one; an older GLib (the tests in CI) has only the old."""
    register = getattr(conn, "register_object_with_closures2", None) or conn.register_object
    return register(path, interface, call, get, put)


def sent_by(bus, sender, name: str) -> bool:
    """Does this signal (python3-dbus, sender_keyword) come from the program that owns 'name'? Every program on the session bus can
    send every signal, also an app in Flatpak's sandbox: xdg-dbus-proxy only holds back what goes to one program (X012, X027)."""
    try:
        return bool(sender) and str(sender) == str(bus.get_name_owner(name))
    except Exception:  # noqa: BLE001  dbus.DBusException: nobody has that name
        return False


def glib_signal(signum: int, handler) -> int:
    """Handle a signal (SIGTERM and the like) in the GLib loop, between two other events. The new name is
    GLibUnix.signal_add; the old one gives a warning in the journal, but is the only one in an older GLib."""
    import gi
    from gi.repository import GLib
    try:
        gi.require_version("GLibUnix", "2.0")
        from gi.repository import GLibUnix
        add = GLibUnix.signal_add
    except (ImportError, ValueError, AttributeError):
        add = GLib.unix_signal_add
    return add(GLib.PRIORITY_DEFAULT, signum, handler)


def metered() -> bool:
    """A connection with a data plan, such as a phone hotspot? NetworkManager's Metered: 1 = yes, 3 = probably (the same rule
    as the services that update the apps). When it does not know: no."""
    answer = draai("busctl", "get-property", "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager",
                   "org.freedesktop.NetworkManager", "Metered", timeout=5)[1]
    return any(line.split() in (["u", "1"], ["u", "3"]) for line in answer.splitlines())


# What flatpak, ostree, rpm-ostree, bootc, podman and the kernel say when there is too little room. ostree refuses long
# before the last byte: flatpak keeps 500 MB free and a system update 3 % of the disk ("min-free-space-percent '3%' would
# be exceeded"). The scripts have the same list: bugos_disk_full in lib.sh.
DISK_FULL = re.compile(r"no space left on device|not enough (disk |free )?space|insufficient free space|"
                       r"min-free-space.* would be exceeded|disk quota exceeded", re.IGNORECASE)


def disk_full(output: str) -> bool:
    """Did a program fail because the disk is too full, going by what it said?"""
    return DISK_FULL.search(output) is not None


def kde_instelling(module: str) -> None:
    """Open one module of the KDE settings on its own (kcmshell6), not the whole KDE app. See bugos_kde_modules."""
    from bugos_kde_modules import open_module
    open_module(module)


def platte_tip(tekst: str) -> str:
    """Een tooltip die precies de tekst toont. Qt maakt van '<h1>…' in een tooltip opmaak: een bestands- of
    schijfnaam van een andermans stick wordt dan vet of groot (U436)."""
    tekst = visible_name(tekst)
    if "<" not in tekst and "&" not in tekst:
        return tekst
    import html
    return "<qt>" + html.escape(tekst).replace("\n", "<br>") + "</qt>"


def note_text(text: str) -> str:
    """A text for the body of a notification, shown as it is. < > and & are markup there: a download called '<b>x' looked
    different, and a drive or a phone could put a link in its name (B564). The title is always plain text. lib.sh has the same."""
    import html
    return html.escape(visible_name(text), quote=False)


RICHTING = set("\u200e\u200f\u061c\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")   # LRM, RLM, ALM, LRE…PDF, LRI…PDI
_MARKS = dict.fromkeys([*map(ord, RICHTING), *range(0xDC80, 0xDD00)], "\ufffd")   # (the second part: see is_damaged)


def visible_name(name: str) -> str:
    """A file name for the screen, with a mark for each invisible character that changes the reading direction. With one of
    those 'Invoice_<U+202E>fdp.exe' looks like 'Invoice_exe.pdf' (B128). Shell.qml has the same list. The messages and
    questions of BugOS (Melding, Banner, VraagDialoog) and platte_tip do this themselves for their whole text."""
    return name.translate(_MARKS)


def real_name(typed: str, name: str) -> str:
    """The new name of a file from a box that showed visible_name(name): each mark that was left is again the character it stands
    for (Hebrew and Arabic names really have them). A mark that was not in the name goes: it stands for nothing (B395)."""
    if "\ufffd" not in typed:
        return typed
    from difflib import SequenceMatcher
    shown = visible_name(name)
    start = len(os.path.commonprefix([shown, typed]))   # what comes before the change and after it is the name itself
    end = len(os.path.commonprefix([shown[start:][::-1], typed[start:][::-1]]))
    same = [(0, 0, start), (len(shown) - end, len(typed) - end, end)]
    between = SequenceMatcher(None, shown[start:len(shown) - end], typed[start:len(typed) - end], autojunk=False)
    same += [(start + a, start + b, size) for a, b, size in between.get_matching_blocks()]
    own = {b + i: name[a + i] for a, b, size in same for i in range(size)}
    return "".join(own.get(i, "") if c == "\ufffd" else c for i, c in enumerate(typed))


def button_text(name: str) -> str:
    """A name from outside as the text of a button, a menu entry, a tick box, a tab or a label that belongs to a box. Qt takes a
    single & there as 'the next letter is the Alt key' and leaves it out: the folder 'R&D' was 'RD' in a menu (B393)."""
    return visible_name(name).replace("&", "&&")


def fit_name(stem: str, ext: str, extra: str = "", limit: int = 255) -> str:
    """stem + extra + ext as one file name. A name can be 255 bytes long: the stem is cut off when it does not fit."""
    if len(os.fsencode(ext)) > 40:   # an oddly long "extension": part of the name
        stem, ext = stem + ext, ""
    while stem and len(os.fsencode(f"{stem}{extra}{ext}")) > limit:
        stem = stem[:-1]
    return f"{stem}{extra}{ext}"


def split_ending(name: str) -> tuple[str, str]:
    """'Foto.png' -> ('Foto', '.png'), 'backup.tar.gz' -> ('backup', '.tar.gz'), 'Verslag' -> ('Verslag', ''). Only for a file: what
    comes after a dot in the name of a folder is no ending."""
    m = re.fullmatch(r"(.+?)((?:\.tar)?\.[^.]+)", name, re.IGNORECASE | re.DOTALL)
    return (m[1], m[2]) if m else (name, "")


# A name on a drive is a row of bytes, and nowadays those are UTF-8. An old Linux computer or an old zip wrote one byte for each letter,
# from the code page of that time. Python keeps such a byte as U+DC80-U+DCFF; Qt leaves the whole file out of its lists (B479).
_WRONG_BYTE = re.compile("[\udc80-\udcff]")
_CODE_PAGES = ("cp1252", "cp850")   # Windows and old Linux computers (nearly latin-1); DOS and old zips
_ONE_LETTER_WORDS, _RARE_LETTERS = set("àèéóáíÀÈÉÓÁ"), set("ŠšŽžŸÿþÞðÐõÕ")


def is_damaged(name: str) -> bool:
    """Is this the name (or the path) of a file that is not UTF-8? Nothing on screen shows such a file."""
    return not name.isascii() and _WRONG_BYTE.search(name) is not None


def _in_code_page(name: str, page: str) -> str:
    return _WRONG_BYTE.sub(lambda byte: bytes([ord(byte[0]) - 0xDC00]).decode(page, "replace"), name)


def _looks_right(name: str, page: str) -> int:
    """How much the name looks like words when its wrong bytes are letters of this code page. A letter beside letters does; a sign or
    a capital in the middle of a word does not."""
    text, points = _in_code_page(name, page), 0
    for i, (was, now) in enumerate(zip(name, text)):
        if was == now:
            continue
        before, after = text[i - 1:i] if i else "", text[i + 1:i + 2]
        if now == "\ufffd":   # nothing at all in this code page
            points -= 3
        elif not now.isalpha() or now in "ƒªºµ":
            points -= before.isalpha() and after.isalpha() and now != "’"
        elif not (before.isalpha() or after.isalpha()):
            points += now in _ONE_LETTER_WORDS
        elif now.isupper() and before.isalpha() and (before.islower() or after.islower()):
            points -= 1
        elif now.islower() and before.isupper() and after.isupper():
            points -= 1
        elif now == "ß":
            points += 2 if before and before.lower() in "aeiouäöü" and not (after and after in "rndm") else -1
        else:
            points += now not in _RARE_LETTERS
    return points


def readable_names(names: Iterable[str]) -> dict[str, str]:
    """For each damaged name in a folder a name that can be read and that nothing else in that folder has (names: all of them). The
    names in one folder mostly come from the same computer, so they choose the code page together; only a name that makes no sense in
    that page, and does in the other one, goes its own way."""
    names = list(names)
    points = {name: [_looks_right(name, page) for page in _CODE_PAGES] for name in names if is_damaged(name)}
    most = sum(second - first for first, second in points.values()) > 0
    taken, new = set(names), {}
    for name, own in sorted(points.items()):   # (the same names every time)
        page = not most if own[most] < 0 < own[not most] else most
        stem, ext = split_ending(_in_code_page(name, _CODE_PAGES[page]))
        free, number = fit_name(stem, ext), 1
        while free in taken:
            number += 1
            free = fit_name(stem, ext, f" ({number})")
        taken.add(free)
        new[name] = free
    return new


def nmcli_fields(line: str) -> list[str]:
    """The values in a line of `nmcli -t` or `nmcli -g`: it puts a '\\' before every ':' and '\\' that is part of a value."""
    fields = [""]
    for sign in re.findall(r"\\.|.", line):
        if sign == ":":
            fields.append("")
        else:
            fields[-1] += sign[-1]
    return fields


def temp_beside(path: Path, suffix: str = ".bugos-bezig") -> tuple[int, str]:
    """A new hidden file beside path, to write in first and then put in its place (os.replace): the open file and its name,
    as mkstemp gives them. The name of path can be 255 bytes long itself, so it is cut off where needed (B391)."""
    import tempfile
    room = 255 - 8 - len(suffix)   # mkstemp puts 8 characters in between
    return tempfile.mkstemp(prefix=fit_name(f".{path.name}", ".", limit=room), suffix=suffix, dir=path.parent)


@contextlib.contextmanager
def in_place_of(path: str | os.PathLike, suffix: str = ".part") -> Iterator[Path]:
    """Save a file in one go: gives a new, empty file to write in the block, and puts it in the place of path when the block is done.
    When the block fails, the file that was there is still whole and the new one is gone. A shortcut stays a shortcut: the file that it
    points to is the one that changes (B631). It keeps the rights it had."""
    real = Path(os.path.realpath(path))
    fd, new = temp_beside(real, suffix)
    os.close(fd)
    try:
        if not real.exists():      # a new file gets the rights that the system gives one, not the 0600 of mkstemp
            os.unlink(new)
            os.close(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o666))
        yield Path(new)
        with contextlib.suppress(OSError):      # (there was no file, or a drive without rights, like a USB stick)
            shutil.copymode(real, new)
        os.replace(new, real)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(new)


def zoeksleutel(tekst: str) -> str:
    """Tekst om in te zoeken: kleine letters zonder accenten, zodat 'izleyici' 'İzleyici' vindt (Turks), 'istanbul'
    'İstanbul tatil.jpg' en 'cafe' 'café' (ook als de é uit twee tekens bestaat, zoals op een Mac) (U268).
    Precies dezelfde regel als zoeksleutel() in StartMenu.qml en bugos-start-data: NFKD, kleine letters, de
    accenten U+0300-U+036F weg, ß wordt ss en ς wordt σ (U280)."""
    import re
    import unicodedata
    t = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", str(tekst)).lower())
    return t.replace("ß", "ss").replace("ς", "σ")
