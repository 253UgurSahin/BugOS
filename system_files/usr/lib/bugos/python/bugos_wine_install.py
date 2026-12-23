"""BugOS: what kind of Windows file this is, and what an install put on the computer. No Qt (tested by
tools/test_wine_install.py).

bugos-exe (bash) asks this module these things through its command line:

    python3 -I bugos_wine_install.py problem <file>   why this .exe or .msi cannot run here, or nothing (see problem)
    python3 -I bugos_wine_install.py kind <file>      the installer type: msi, inno, nsis, burn, installshield, other
    python3 -I bugos_wine_install.py silent <file>    the unattended switches for that type, one per line (none: exit 1)
    python3 -I bugos_wine_install.py runner <file>    proton or wine, and the reason on stderr (see runner_for)
    python3 -I bugos_wine_install.py keys             the 'Programs and Features' keys of the Windows folder now
    python3 -I bugos_wine_install.py record <before-keys-file> <installer name> [<starter>...]
                                                      after an install: note which program it added and which starters
                                                      and file associations came with it (windows-installs.json), so an
                                                      uninstall later removes exactly those
    python3 -I bugos_wine_install.py settle           after an install: stop Wine's background parts when no Windows
                                                      program runs (busy, idle or stopped; see settle)

Unattended installs (only after the user chose Install; bugos-exe falls back to the installer's own window when the
unattended run fails or installs nothing):
    .msi          msiexec /i <file> /qn /norestart   (bugos-exe builds this itself: msiexec, not the file)
    Inno Setup    /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-
    NSIS          /S
    WiX Burn      /install /quiet /norestart        (bundles like the Visual C++ redistributable)
    InstallShield, Squirrel and the rest: no switches; their own window opens.

Proton or Wine (see docs/PROGRAMMAS.md, "Proton or Wine"): Proton is Wine plus DXVK/VKD3D and game fixes, run in
Valve's Steam Linux Runtime by umu-launcher. It is the better choice for games and the worse one for ordinary
programs and installers (no shared Windows folder, a 1 GB first download, no start menu integration, a container
around the program). So: a game goes to Proton, everything else to Wine. A game is an .exe that imports a graphics or
game-input API Windows programs rarely use (Direct3D 9/10/12, Vulkan, XInput, DirectInput 8, XAudio2), or that sits
next to an engine or store runtime (Unity, Unreal, Steamworks, GOG Galaxy, Epic Online Services). Direct3D 11 and DXGI
alone do not count: Electron and Chromium apps use them for drawing.
"""

from __future__ import annotations

import json
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import BinaryIO

SCAN = 8 * 1024 * 1024          # how much of an installer is searched for its type (its markers are near the start)
BLOCK = 1024 * 1024

# ------------------------------------------------------------------------------------------ installer type ---

MARKERS = (
    # (kind, bytes). The first that is found wins; the order matters (an Inno installer can mention NSIS in a licence).
    ("inno", b"Inno Setup Setup Data"),
    ("inno", b"JR.Inno.Setup"),
    ("nsis", b"Nullsoft.NSIS.exehead"),
    ("nsis", b"\xef\xbe\xad\xdeNullsoftInst"),
    ("burn", b".wixburn"),
    ("installshield", b"InstallShield"),
)

SILENT = {
    "inno": ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"],
    "nsis": ["/S"],
    "burn": ["/install", "/quiet", "/norestart"],
}


def _scan(path: Path, limit: int = SCAN):
    """The first `limit` bytes of a file in blocks that overlap a little (a marker can sit across two blocks)."""
    rest = b""
    try:
        with open(path, "rb") as f:
            read = 0
            while read < limit:
                block = f.read(BLOCK)
                if not block:
                    break
                read += len(block)
                yield rest + block
                rest = block[-64:]
    except OSError:
        return


def installer_kind(path: str | Path) -> str:
    """msi, inno, nsis, burn, installshield or other."""
    path = Path(path)
    if path.suffix.lower() == ".msi":
        return "msi"
    for block in _scan(path):
        for kind, marker in MARKERS:
            if marker in block:
                return kind
    return "other"


def silent_args(kind: str) -> list[str] | None:
    """The unattended switches for an .exe installer of this kind, or None (its own window opens)."""
    return list(SILENT[kind]) if kind in SILENT else None


# ---------------------------------------------------------------------------------------------- PE imports ---

def _rva_to_offset(rva: int, sections: list[tuple[int, int, int]]) -> int | None:
    for virt, size, raw in sections:
        if virt <= rva < virt + size:
            return raw + (rva - virt)
    return None


def _cstring(data: bytes, offset: int) -> str:
    end = data.find(b"\0", offset, offset + 260)
    return data[offset:end if end >= 0 else offset + 260].decode("ascii", "replace")


def pe_imports(path: str | Path, limit: int = 64 * 1024 * 1024) -> set[str]:
    """The DLLs a Windows program imports (normal and delay-loaded), in lower case. Empty for anything that is no
    readable PE file. Reads at most `limit` bytes (the headers and import tables are near the start)."""
    try:
        with open(path, "rb") as f:
            data = f.read(limit)
    except OSError:
        return set()
    try:
        if data[:2] != b"MZ":
            return set()
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            return set()
        n_sections, = struct.unpack_from("<H", data, pe + 6)
        opt_size, = struct.unpack_from("<H", data, pe + 20)
        opt = pe + 24
        magic, = struct.unpack_from("<H", data, opt)
        dirs = opt + (96 if magic == 0x10B else 112)
        n_dirs, = struct.unpack_from("<I", data, dirs - 4)
        sections = []
        sec = opt + opt_size
        for i in range(min(n_sections, 96)):
            vsize, virt, rawsize, raw = struct.unpack_from("<IIII", data, sec + 40 * i + 8)
            sections.append((virt, max(vsize, rawsize), raw))
        out: set[str] = set()
        for index, entry, name_at in ((1, 20, 12), (13, 32, 4)):   # import table, delay-load import table
            if n_dirs <= index:
                continue
            rva, _size = struct.unpack_from("<II", data, dirs + 8 * index)
            off = _rva_to_offset(rva, sections) if rva else None
            for n in range(512 if off is not None else 0):
                desc = data[off + entry * n:off + entry * (n + 1)]
                if len(desc) < entry or not any(desc):
                    break
                name_rva, = struct.unpack_from("<I", desc, name_at)
                name_off = _rva_to_offset(name_rva, sections)
                if name_off is not None and name_off < len(data):
                    out.add(_cstring(data, name_off).lower())
        return out
    except (struct.error, IndexError, ValueError):
        return set()


# ------------------------------------------------------------------------------- a file that cannot run here ---

ARM = (0x1C0, 0x1C2, 0x1C4, 0xAA64)
COMPOUND_FILE = bytes.fromhex("D0CF11E0A1B11AE1")   # how every .msi begins


def _msi_cut_off(f: BinaryIO, size: int, head: bytes) -> bool:
    """Does this .msi lack a part at its end? It is a "compound file": a header and numbered sectors. Which sectors are
    in use is in tables, in sectors of their own. The header names the first 109 tables, a chain of sectors the rest."""
    if len(head) < 512:
        return True
    sector = 1 << struct.unpack_from("<H", head, 0x1E)[0]
    tables, = struct.unpack_from("<I", head, 0x2C)
    following, = struct.unpack_from("<I", head, 0x44)
    if sector not in (512, 4096) or not 0 < tables <= size // sector:
        return True

    def read(number: int) -> bytes:
        """This sector, or nothing when it is not in the file. The last one may be shorter: the rest is not in use."""
        f.seek((number + 1) * sector)
        block = f.read(sector)
        return block.ljust(sector, b"\xff") if block else b""

    names = list(struct.unpack_from("<109I", head, 0x4C))
    while len(names) < tables:
        block = read(following)
        if not block:
            return True
        *more, following = struct.unpack(f"<{sector // 4}I", block)
        names += more
    for i in range(tables - 1, -1, -1):
        block = read(names[i])
        if not block:
            return True
        if used := block.rstrip(b"\xff"):   # a sector that is not in use is FFFFFFFF in its table
            last = (i * sector + len(used) - 1) // 4
            return (last + 1) * sector >= size
    return True


def problem(path: str | Path) -> str:
    """Why this .exe or .msi cannot run here, or "" when BugOS sees nothing wrong with it:

        empty, web-page, no-program   there is no Windows program in the file
        incomplete                    half a download: a part that the header names is not in the file
        arm, other-cpu                made for another processor
        16-bit                        for MS-DOS or Windows 3.1. DOSBox and Wine's 16-bit part do run many of those: this
                                      only explains why one did not start
        cut-off                       an .msi without its last part. Wine can install one when it needs nothing from
                                      that part: this only explains why one was not installed

    'incomplete' follows the check of Wine's own loader, so a file that Wine can start is never called broken."""
    def full(size: int, block: int = 512) -> int:
        return (size + block - 1) & -block

    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            head = f.read(1024)
            if not head:
                return "empty"
            msi = Path(path).suffix.lower() == ".msi"
            if msi and head.startswith(COMPOUND_FILE):
                return "cut-off" if _msi_cut_off(f, size, head) else ""
            if not msi and head.startswith((b"\x7fELF", b"#!")):
                return ""   # a Linux program with this name: Wine starts it
            if msi or head[:2] != b"MZ":
                return "web-page" if re.search(rb"<(!doctype\s+html|html)\b", head, re.IGNORECASE) else "no-program"
            if len(head) < 64:
                return "incomplete"
            last, pages = struct.unpack_from("<HH", head, 2)
            new_style = struct.unpack_from("<H", head, 0x18)[0] >= 0x40
            start, = struct.unpack_from("<I", head, 0x3C)
            f.seek(start)
            header = f.read(24)
            if header[:4] != b"PE\0\0":
                # Without a newer header at the place it names, and shorter than its MS-DOS part says: cut off.
                cut = new_style and len(header) < 4 and size < pages * 512 - (512 - last if last else 0)
                return "incomplete" if cut else "16-bit"
            if len(header) < 24:
                return "incomplete"
            machine, count = struct.unpack_from("<HH", header, 4)
            optional = f.read(struct.unpack_from("<H", header, 20)[0])
            if machine not in (0x14C, 0x8664):
                return "arm" if machine in ARM else "other-cpu"
            sections = f.read(40 * count)
            if len(sections) < 40 * count:
                return "incomplete"
            if len(optional) >= 36 and struct.unpack_from("<I", optional, 32)[0] & 0xFFF:
                return ""   # not in whole pages: Wine maps such a file as it is
            for i in range(count):
                used, _address, length, offset = struct.unpack_from("<IIII", sections, 40 * i + 8)
                flags, = struct.unpack_from("<I", sections, 40 * i + 36)
                if not offset or flags & 0x90000000 == 0x90000000:   # nothing in the file, or shared between programs
                    continue
                part = min(full(length + offset % 512), full(used or length, 4096))
                if part and (offset >= size or offset - offset % 512 + part > full(size)):
                    return "incomplete"
    except (OSError, struct.error):
        pass
    return ""


# ------------------------------------------------------------------------------------------- game or not ---

GAME_IMPORTS = re.compile(r"^(d3d9|d3d10(_1)?|d3d12|vulkan-1|xinput1_[1-4]|xinput9_1_0|dinput8|xaudio2_[0-9]+|"
                          r"x3daudio1_[0-9]+|steam_api(64)?|eossdk-win(32|64)-shipping|galaxy(64)?|openvr_api|"
                          r"gameoverlayrenderer(64)?|physx.*|binkw(32|64)|bink2w(32|64))\.dll$")
GAME_FILES = re.compile(r"^(unityplayer\.dll|gameassembly\.dll|steam_api(64)?\.dll|galaxy(64)?\.dll|"
                        r"eossdk-win(32|64)-shipping\.dll|steam_appid\.txt|goggame-[0-9]+\.info|"
                        r"bink2?w(32|64)\.dll|fmod(studio)?(64)?\.dll|.*\.pak)$", re.I)
# Electron, CEF and Qt programs bring their own graphics DLLs and use Direct3D for drawing: never a game by that alone.
APP_FILES = re.compile(r"^(libegl\.dll|libglesv2\.dll|ffmpeg\.dll|chrome_elf\.dll|libcef\.dll|qt[56]core\.dll|"
                       r"resources\.pak|app\.asar)$", re.I)


def _names_near(exe: Path) -> set[str]:
    folder = exe.parent
    names: set[str] = set()
    try:
        for p in folder.iterdir():
            names.add(p.name.lower())
            if p.is_dir() and p.name.lower() == "resources":
                names.update(q.name.lower() for q in p.iterdir())
    except OSError:
        pass
    return names


def game_reasons(path: str | Path) -> list[str]:
    """Why this .exe looks like a game (empty: it does not). For the log: 'imports d3d9.dll', 'UnityPlayer.dll'."""
    exe = Path(path)
    reasons = []
    near = _names_near(exe)
    found = sorted(n for n in near if GAME_FILES.match(n) and not APP_FILES.match(n))
    if f"{exe.stem.lower()}_data" in near:
        found.insert(0, f"{exe.stem}_Data (Unity)")
    for parent in list(exe.parents)[:5]:
        if (parent / "Engine" / "Binaries").is_dir():
            found.insert(0, "Engine/Binaries (Unreal)")
            break
    reasons += found
    imports = sorted(i for i in pe_imports(exe) if GAME_IMPORTS.match(i))
    reasons += [f"imports {i}" for i in imports]
    if not found and any(APP_FILES.match(n) for n in near) and not any(i.startswith(("steam_api", "xinput",
                                                                                      "dinput8")) for i in imports):
        return []   # an Electron/CEF/Qt program: its graphics imports say nothing about being a game
    return reasons


def is_installer_name(name: str) -> bool:
    n = name.lower()
    return n.endswith(".msi") or any(w in n for w in ("setup", "install", "redist"))


def runner_for(path: str | Path, umu: bool = True) -> tuple[str, str]:
    """('proton' or 'wine', reason). Proton only with umu-run (umu=True) and only for a game that is no installer;
    an installer always goes to Wine (its program lands in the shared Windows folder and the start menu)."""
    p = Path(path)
    if not umu:
        return "wine", "umu-run is not installed"
    if p.suffix.lower() != ".exe":
        return "wine", "not an .exe"
    if is_installer_name(p.name) or installer_kind(p) != "other":
        return "wine", "an installer"
    reasons = game_reasons(p)
    if reasons:
        return "proton", "game: " + ", ".join(reasons[:4])
    return "wine", "a program (no game markers)"


# ------------------------------------------------------------------------------------- what an install added ---

def data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def records_path() -> Path:
    return data_dir() / "bugos" / "windows-installs.json"


def records() -> dict:
    """{key: {'name', 'installer', 'starters': [...], 'associations': [...], 'prefix', 'time'}}. Never raises."""
    try:
        data = json.loads(records_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_records(data: dict) -> None:
    p = records_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def remember(key: str, name: str, installer: str, starters: list[str], associations: list[str],
             prefix: str) -> None:
    data = records()
    old = data.get(key, {})
    data[key] = {"name": name, "installer": installer, "prefix": prefix, "time": int(time.time()),
                 "starters": sorted(set(old.get("starters", [])) | set(starters)),
                 "associations": sorted(set(old.get("associations", [])) | set(associations))}
    _write_records(data)


def forget(key: str) -> dict | None:
    data = records()
    entry = data.pop(key, None)
    if entry is not None:
        _write_records(data)
    return entry


def key_for_starter(starter: str | Path) -> str | None:
    """The 'Programs and Features' key whose install made this starter, or None."""
    s = str(starter)
    for key, entry in records().items():
        if isinstance(entry, dict) and s in entry.get("starters", []):
            return key
    return None


def association_files(since: float) -> list[str]:
    """The file associations Wine wrote since this time: its 'wine-extension-*.desktop' starters and the MIME types
    that go with them, and those for links ('wine-protocol-*.desktop')."""
    out = []
    for folder, pattern in ((data_dir() / "applications", "wine-extension-*.desktop"),
                            (data_dir() / "applications", "wine-protocol-*.desktop"),
                            (data_dir() / "mime" / "packages", "x-wine-extension-*.xml")):
        try:
            out += [str(p) for p in folder.glob(pattern) if p.stat().st_mtime >= since]
        except OSError:
            pass
    return sorted(out)


def current_keys() -> dict[str, str]:
    """{key: name} of 'Programs and Features' now (asks the running Wine, like bugos_windows.programmas)."""
    import bugos_windows
    return {p["sleutel"]: p["naam"] for p in bugos_windows.programmas()}


def record_install(before: set[str], installer: str, starters: list[str], since: float) -> list[str]:
    """After an install: every new 'Programs and Features' key gets the starters and file associations of this
    install. File types that an earlier uninstall took away come back. Returns the new keys."""
    import bugos_windows
    now = current_keys()
    new = [k for k in now if k not in before]
    assoc = association_files(since)
    for key in new:
        remember(key, now[key], installer, starters, assoc, str(bugos_windows.prefix()))
    bugos_windows.restore_file_types()
    return new


# ---------------------------------------------------------------------------------- leave no Wine behind ---

def user_programs(prefix: str) -> list[int]:
    """The Windows programs (not Wine's own parts) that run in this Windows folder now."""
    import bugos_windows
    real = os.path.realpath(prefix)
    out = []
    for pid in sorted(bugos_windows._wine_processen()):
        try:
            env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        except OSError:
            continue
        value = next((e[len(b"WINEPREFIX="):].decode(errors="replace") for e in env
                      if e.startswith(b"WINEPREFIX=")), None)
        if value is None or os.path.realpath(value) == real:
            out.append(pid)
    return out


def settle(prefix: str, wait_s: float = 15) -> str:
    """After an install or an uninstall: let Wine finish, then stop its background parts (wineserver, explorer.exe,
    services.exe), so no invisible Wine window stays behind on the taskbar. Not while a Windows program of this
    folder runs (an installer that opened its program at Finish). Returns 'busy', 'idle' or 'stopped'."""
    if user_programs(prefix):
        return "busy"
    env = dict(os.environ, WINEPREFIX=prefix)
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env}
    try:
        subprocess.run(["wineserver", "-w"], timeout=wait_s, **quiet)
        return "idle"
    except subprocess.TimeoutExpired:
        pass
    except OSError:
        return "idle"
    if user_programs(prefix):
        return "busy"
    try:
        subprocess.run(["wineserver", "-k"], timeout=10, **quiet)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "stopped"


# ------------------------------------------------------------------------------------------- command line ---

def main(args: list[str]) -> int:
    if len(args) == 2 and args[0] == "kind":
        print(installer_kind(args[1]))
        return 0
    if len(args) == 2 and args[0] == "silent":
        switches = silent_args(installer_kind(args[1]))
        if switches is None:
            return 1
        print("\n".join(switches))
        return 0
    if len(args) == 2 and args[0] == "problem":
        print(problem(args[1]))
        return 0
    if len(args) == 2 and args[0] == "runner":
        umu = os.environ.get("BUGOS_UMU_RUN") or "umu-run"
        import shutil
        runner, reason = runner_for(args[1], umu=shutil.which(umu) is not None)
        print(runner)
        print(reason, file=sys.stderr)
        return 0
    if args == ["settle"]:
        import bugos_windows
        print(settle(os.environ.get("WINEPREFIX") or str(bugos_windows.prefix())))
        return 0
    if args == ["keys"]:
        for key in current_keys():
            print(key)
        return 0
    if len(args) >= 3 and args[0] == "record":
        try:
            before = {k for k in Path(args[1]).read_text(encoding="utf-8").splitlines() if k}
            since = Path(args[1]).stat().st_mtime - 1
        except OSError:
            before, since = set(), time.time() - 3600
        for key in record_install(before, args[2], [s for s in args[3:] if s], since):
            print(key)
        return 0
    print(__doc__.split("Unattended")[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main(sys.argv[1:]))
