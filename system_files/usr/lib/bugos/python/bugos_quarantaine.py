"""BugOS Quarantaine: een app proberen zonder dat hij bij je spullen kan (de logica, zonder venster).

Wat de app in quarantaine ziet:
- een eigen, lege thuismap (een map op de schijf, niet jouw thuismap); alles wat hij schrijft, komt daar;
- het systeem (/usr, /etc) alleen om te lezen; /tmp, /var en /run zijn leeg;
- internet alleen als je dat aanzet (anders alleen 'localhost');
- het scherm (Wayland en X11), geluid (PipeWire) en de videokaart, anders kan hij niets laten zien;
- geen D-Bus: hij kan geen andere programma's aansturen, geen meldingen sturen en niet bij je wachtwoorden (KWallet);
- the program itself, only to read: a single file is in ~/Quarantaine in the box, and a program that came with a folder
  of its own (an unpacked download, an app in your home folder) has that folder. Never a folder with files of yours.

Hoe: bubblewrap (bwrap), dat BugOS al heeft omdat Flatpak het gebruikt. Een Flatpak-app heeft al zijn eigen doos:
die starten we met 'flatpak run' zonder toegang tot je bestanden (--nofilesystem=host:reset) en met zijn gegevens
(~/.var/app/<id>) in de quarantainemap, door flatpak een andere HOME te geven (FLATPAK_USER_DIR wijst nog naar je
echte Flatpak-apps).

Eerlijk over de grens: dit is goed om te testen ('wat schrijft deze app, en waar?'), maar het is geen virtuele
machine. Dezelfde kernel, en via X11 kan een programma andere X11-vensters zien. Echt kwaadaardige software hoort in
een virtuele machine.

Alles hier is gewone Python zonder Qt, zodat tools/test_quarantaine.py het kan nagaan.

Activity log (Spoorlezer): the app runs under strace, outside the box, and every attempt becomes one line:
blocked, allowed or failed. See docs/PROGRAMMAS.md.
"""

from __future__ import annotations

import configparser
import os
import re
import shlex
import shutil
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

import bugos_download_apps
from bugos_base import visible_name

# Een Flathub-id (org.voorbeeld.App), zoals APP_ID in bugos_apps.py.
FLATPAK_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")
# Veldcodes in Exec= van een .desktop-bestand (%f, %U ...): die vult de starter in; in quarantaine laten we ze weg.
VELDCODE = re.compile(r"^%[fFuUdDnNickvm]$")


def thuis() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def bewaar_map() -> Path:
    """Waar bewaarde quarantaines staan (je kunt er later mee verder)."""
    data = os.environ.get("XDG_DATA_HOME") or str(thuis() / ".local" / "share")
    return Path(data) / "bugos" / "quarantaine"


def tijdelijke_map() -> Path:
    """Waar een quarantaine draait die je na afloop weggooit. Op de schijf (niet in het geheugen): een installatie
    kan honderden MB schrijven."""
    cache = os.environ.get("XDG_CACHE_HOME") or str(thuis() / ".cache")
    return Path(cache) / "bugos" / "quarantaine"


def slug(naam: str) -> str:
    """Een veilige mapnaam: 'Google Chrome' -> 'google-chrome'."""
    s = re.sub(r"[^a-z0-9]+", "-", naam.lower()).strip("-")
    return s[:40] or "app"


@dataclass
class Doel:
    """Wat er in quarantaine start.
    soort: 'flatpak' (id), 'wine' (.exe/.msi), 'appimage', 'programma' (een opdracht met argumenten)."""
    soort: str
    naam: str
    opdracht: list[str] = field(default_factory=list)   # programma: de opdracht; anders leeg
    bestand: str = ""        # wine/appimage: het bestand zelf
    flatpak: str = ""        # flatpak: het id
    terminal: bool = False   # .desktop met Terminal=true
    own_words: int = 1       # programma: so many words of the command can name a file of the program itself
    works_in: str = ""       # programma: the folder it starts in (Path= in its starter)

    def __post_init__(self) -> None:
        self.naam = visible_name(self.naam)   # for the screen: the file or its starter can come from anyone (B128)


def _desktop_naam(cfg: configparser.RawConfigParser, taal: str) -> str:
    for sleutel in (f"Name[{taal}]", "Name"):
        if cfg.has_option("Desktop Entry", sleutel):
            return cfg.get("Desktop Entry", sleutel)
    return ""


def exec_argumenten(regel: str) -> list[str]:
    """Exec= uit een .desktop-bestand als lijst, zonder veldcodes (%u, %F ...). '%%' wordt '%'."""
    try:
        delen = shlex.split(regel)
    except ValueError:
        return []
    return [d.replace("%%", "%") for d in delen if not VELDCODE.match(d)]


def lees_desktop(pad: str, taal: str = "") -> Doel | None:
    """Een .desktop-bestand (uit het startmenu) als Doel. Een Flatpak-app (X-Flatpak=) wordt 'flatpak'."""
    cfg = configparser.RawConfigParser(strict=False, interpolation=None)
    cfg.optionxform = str   # 'Name[nl]' en 'Exec' met hoofdletters zoals in het bestand
    try:
        cfg.read(pad, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return None
    if not cfg.has_section("Desktop Entry"):
        return None
    naam = _desktop_naam(cfg, taal) or Path(pad).stem
    flatpak = cfg.get("Desktop Entry", "X-Flatpak", fallback="").strip()
    if flatpak and FLATPAK_ID.match(flatpak):
        return Doel("flatpak", naam, flatpak=flatpak)
    opdracht = exec_argumenten(cfg.get("Desktop Entry", "Exec", fallback=""))
    from bugos_desktop import app_mappen, quarantine_can_start
    if not opdracht or not quarantine_can_start(cfg["Desktop Entry"]):
        return None
    if opdracht[:2] == ["bugos-appimage", "start"] and len(opdracht) > 2:      # an AppImage that BugOS installed
        return Doel("appimage", naam, bestand=opdracht[2])
    terminal = cfg.get("Desktop Entry", "Terminal", fallback="false").strip().lower() == "true"
    doel = Doel("programma", naam, opdracht=opdracht, terminal=terminal)
    if _in(os.path.realpath(os.path.dirname(pad)), [os.path.realpath(m) for m in app_mappen()]):
        # An app in Start. Any other .desktop file can come from anyone, and name whatever file of yours it wants to see.
        doel.own_words, doel.works_in = len(opdracht), cfg.get("Desktop Entry", "Path", fallback="").strip()
    return doel


def is_flatpak(app_id: str) -> bool:
    if not FLATPAK_ID.match(app_id) or not shutil.which("flatpak"):
        return False
    import subprocess
    try:
        return subprocess.run(["flatpak", "info", app_id], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def bepaal_doel(wat: str, args: list[str], taal: str = "") -> Doel | None:
    """Wat moet er in quarantaine? Een .desktop-bestand, een .exe/.msi, een .AppImage, een Flatpak-id, of een
    programma (naam op PATH of een pad). None: dat kunnen we niet starten."""
    klein = wat.lower()
    if klein.endswith(".desktop") and os.path.isfile(wat):
        doel = lees_desktop(wat, taal)
        if doel is not None and doel.soort == "programma":
            doel.opdracht += args
        return doel
    if klein.endswith((".exe", ".msi")) and os.path.isfile(wat):
        return Doel("wine", Path(wat).name, bestand=os.path.abspath(wat))
    if klein.endswith(".appimage") and os.path.isfile(wat):
        return Doel("appimage", Path(wat).name, bestand=os.path.abspath(wat))
    if "/" not in wat and is_flatpak(wat):
        return Doel("flatpak", wat.rsplit(".", 1)[-1], flatpak=wat)
    if "/" in wat:
        if os.path.isfile(wat) and os.access(wat, os.X_OK):
            return Doel("programma", Path(wat).name, opdracht=[os.path.abspath(wat)] + args)
        return None
    if shutil.which(wat):
        return Doel("programma", wat, opdracht=[wat] + args)
    return None


def apps_om_te_proberen() -> list[tuple[str, str, str]]:
    """De apps uit het startmenu die je in quarantaine kunt proberen: [(naam, pictogram, pad naar .desktop)], op naam.
    Niet: verborgen starters (NoDisplay, Hidden), geen Type=Application, en de onderdelen van BugOS zelf. Een app die
    in meer mappen staat (eigen map gaat voor), telt één keer."""
    from bugos_desktop import app_mappen, lees_bureaublad, quarantine_can_start, vertaald
    gezien: dict[str, tuple[str, str, str]] = {}
    for map_ in app_mappen():
        try:
            bestanden = sorted(map_.glob("*.desktop"))
        except OSError:
            continue
        for pad in bestanden:
            if pad.name in gezien or pad.name.startswith("bugos-"):
                continue
            c = lees_bureaublad(pad)
            if c is None:
                gezien[pad.name] = ("", "", "")
                continue
            sec = c["Desktop Entry"]
            if (sec.get("Type", "Application") != "Application" or sec.get("NoDisplay", "").lower() == "true"
                    or sec.get("Hidden", "").lower() == "true" or not quarantine_can_start(sec)):
                gezien[pad.name] = ("", "", "")
                continue
            gezien[pad.name] = (vertaald(sec, "Name") or pad.stem, sec.get("Icon", ""), str(pad))
    return sorted((a for a in gezien.values() if a[2]), key=lambda a: a[0].lower())


def nieuwe_map(doel: Doel, bewaard: str = "") -> Path:
    """De quarantainemap (met home/ erin). bewaard: de naam van een bewaarde quarantaine om mee verder te gaan."""
    if bewaard:
        if "/" in bewaard or bewaard.startswith("."):
            raise ValueError("ongeldige naam")
        map_ = bewaar_map() / bewaard
    else:
        map_ = tijdelijke_map() / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug(doel.naam)}-{os.getpid()}"
    (map_ / "home").mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(map_, 0o700)
    except OSError:
        pass
    return map_


def _runtime() -> str:
    return os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"


def _in(path: str, folders: list[str]) -> bool:
    return any(path == f or path.startswith(f.rstrip("/") + "/") for f in folders)


def _system() -> list[str]:
    """What the box has of the computer (on Fedora Atomic /opt is a link)."""
    return [os.path.realpath(p) for p in ("/usr", "/etc", "/opt")]


def _came_with(program: str, works_in: str) -> str:
    """The folder that came with a program, with its libraries and data in it. "" when that folder can have files of the
    user too. works_in: the folder its starter names."""
    home, apps = os.path.realpath(thuis()), bugos_download_apps.apps_dir()
    # In these folders everything has a folder of its own.
    for base in (apps, apps.parent / "direct", bugos_download_apps.downloads_dir(), Path(home) / "Games"):
        base = os.path.realpath(base)
        if base != home and program.startswith(base + "/"):
            own, _, rest = program[len(base) + 1:].partition("/")
            return os.path.join(base, own) if rest else ""
    name, at_home = _letters(Path(program).name.split(".")[0]), _in(program, [home])
    says_much = len(name) > 2 and not bugos_download_apps.NO_NAME.fullmatch(name)
    for folder in Path(program).parents:
        inside = folder.parts[len(Path(home).parts) if at_home else 1:]
        settings = inside[:1] and inside[0].startswith(".") and (inside[0] != ".local" or len(inside) < 3)
        if len(inside) < (1 if at_home else 2) or settings or os.path.ismount(folder):
            break
        its = _letters(folder.name)
        if says_much and (its.startswith(name) or len(name) > 3 and name in its) or len(inside) > 1 and str(folder) == works_in:
            return str(folder)
    return ""


def _letters(name: str) -> str:
    return re.sub(r"[\W_]", "", name.lower())


def _own_files(doel: Doel) -> tuple[list[str], list[str], list[str]]:
    """For a program that the box does not have by itself: (the command as it is in the box, the files of the program that
    the box needs, the folders that came with it)."""
    words, files, folders = list(doel.opdracht), [], []
    works_in = os.path.realpath(doel.works_in) if doel.works_in.startswith("/") else ""
    for i, word in enumerate(words[:doel.own_words]):
        path = os.path.realpath((shutil.which(word) or "") if i == 0 else word)
        if not (i == 0 or word.startswith("/")) or not os.path.isfile(path) or _in(path, _system()):
            continue
        folder = _came_with(path, works_in)
        if folder:
            folders += [folder] if folder not in folders else []
            words[i] = path
        elif Path(path).name not in [Path(f).name for f in files if f != path]:
            files += [path] if path not in files else []
            words[i] = binnen_pad(path)
    return words, files, folders


def own_folder(doel: Doel) -> str:
    """The folder that came with this program, which it can read in the box: '~/Downloads/game-1.0', or ''."""
    home = os.path.realpath(thuis())
    folders = _own_files(doel)[2] if doel.soort == "programma" else []
    return ", ".join("~" + f[len(home):] if _in(f, [home]) else f for f in folders)


def bwrap_opdracht(binnen: list[str], home: Path, internet: bool, extra_ro: list[str] | None = None,
                   terminal: bool = False, extra_env: dict[str, str] | None = None,
                   folders: list[str] | None = None, works_in: str = "") -> list[str]:
    """De opdracht voor bubblewrap. binnen: wat er in de doos start. home: de quarantaine-thuismap.
    extra_ro: bestanden die de app mag lezen (bijv. de .exe zelf); die komen in ~/Quarantaine/ in de doos.
    folders: the program's own folders, only to read, in the same place as outside. works_in: the one in there that it
    starts in."""
    echt_thuis = os.environ.get("HOME") or str(Path.home())
    thuis_doel = os.path.realpath(echt_thuis)
    rt = _runtime()
    a = ["bwrap", "--die-with-parent",
         "--unshare-user-try", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try",
         "--hostname", "quarantaine"]
    if not internet:
        a.append("--unshare-net")
    if not terminal:
        # Geen gedeelde terminal: een programma kan dan geen toetsen in jouw terminal 'typen' (TIOCSTI).
        a.append("--new-session")
    a += ["--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc"]
    for naam in ("bin", "sbin", "lib", "lib64"):
        if os.path.islink(f"/{naam}"):
            a += ["--symlink", os.readlink(f"/{naam}"), f"/{naam}"]
        elif os.path.isdir(f"/{naam}"):
            a += ["--ro-bind", f"/{naam}", f"/{naam}"]
    a += ["--ro-bind-try", "/opt", "/opt",
          "--proc", "/proc", "--dev", "/dev", "--dev-bind-try", "/dev/dri", "/dev/dri",
          "--tmpfs", "/tmp", "--tmpfs", "/var", "--tmpfs", "/run"]
    if internet:
        # De naamserver (resolv.conf wijst daarheen op Fedora), anders werkt internet zonder namen. Not without internet:
        # the computer sends every name on to the internet, also one that an app made of something it wants to send out.
        a += ["--ro-bind-try", "/run/systemd/resolve", "/run/systemd/resolve",
              "--ro-bind-try", "/run/NetworkManager/resolv.conf", "/run/NetworkManager/resolv.conf"]
    # Op Fedora Atomic is /home een verwijzing naar var/home: dezelfde verwijzing in de doos.
    if os.path.islink("/home"):
        a += ["--symlink", os.readlink("/home"), "/home"]
    a += ["--bind", str(home), thuis_doel]
    # Het scherm en het geluid: alleen de sockets, in een eigen, lege runtime-map.
    a += ["--perms", "0700", "--dir", rt]
    wayland = os.environ.get("WAYLAND_DISPLAY", "")
    if wayland:
        pad = wayland if wayland.startswith("/") else os.path.join(rt, wayland)
        a += ["--ro-bind-try", pad, pad]
    for sok in ("pipewire-0", "pulse/native"):
        a += ["--ro-bind-try", os.path.join(rt, sok), os.path.join(rt, sok)]
    if os.environ.get("DISPLAY"):
        a += ["--ro-bind-try", "/tmp/.X11-unix", "/tmp/.X11-unix"]
        xauth = os.environ.get("XAUTHORITY", "")
        if xauth:
            a += ["--ro-bind-try", xauth, xauth]
    for bestand in extra_ro or []:
        a += ["--ro-bind", bestand, os.path.join(thuis_doel, "Quarantaine", Path(bestand).name)]
    for folder in folders or []:
        a += ["--ro-bind", folder, folder]
    start_in = os.path.realpath(works_in) if works_in else ""
    a += ["--chdir", start_in if _in(start_in, folders or []) and os.path.isdir(start_in) else thuis_doel,
          "--unsetenv", "DBUS_SESSION_BUS_ADDRESS", "--unsetenv", "SSH_AUTH_SOCK",
          "--setenv", "BUGOS_QUARANTAINE", "1"]
    for k, v in (extra_env or {}).items():
        a += ["--setenv", k, v]
    return a + ["--"] + binnen


def binnen_pad(bestand: str) -> str:
    """Waar een extra bestand (de .exe, de AppImage) in de doos staat."""
    echt_thuis = os.path.realpath(os.environ.get("HOME") or str(Path.home()))
    return os.path.join(echt_thuis, "Quarantaine", Path(bestand).name)


# A downloaded AppImage may not start yet. The box gets a copy that may; the one of the user stays as it is.
COPY = ["sh", "-c", 'install -D -m 755 -- "$0" "$1" && shift && exec "$@"']


def _copy_folder(map_: Path) -> Path:
    return map_ / ".program"


def remove_copy(map_: Path) -> None:
    """After the app has stopped: the copy of its AppImage is not needed any more."""
    shutil.rmtree(_copy_folder(map_), ignore_errors=True)


def opdracht(doel: Doel, home: Path, internet: bool, terminal: bool = False) -> tuple[list[str], dict[str, str]]:
    """(opdracht, extra omgeving voor de opdracht zelf) om doel in quarantaine te starten."""
    if doel.soort == "flatpak":
        echt = thuis()
        omgeving = {
            "HOME": str(home),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            # Je echte Flatpak-apps (die van jou alleen); die van de computer vindt flatpak altijd.
            "FLATPAK_USER_DIR": os.environ.get("FLATPAK_USER_DIR") or str(echt / ".local" / "share" / "flatpak"),
        }
        # --die-with-parent: Stop ends the process we started, and that is only the outside of flatpak's box.
        cmd = ["flatpak", "run", "--die-with-parent", "--nofilesystem=host:reset", "--nosocket=session-bus",
               "--nosocket=system-bus", "--nosocket=ssh-auth", "--env=BUGOS_QUARANTAINE=1"]
        if not internet:
            cmd.append("--unshare=network")
        return cmd + [doel.flatpak], omgeving
    if doel.soort == "wine":
        exe = binnen_pad(doel.bestand)
        wijn = ["wine", "msiexec", "/i", exe] if doel.bestand.lower().endswith(".msi") \
            else ["wine", "start", "/wait", "/unix", exe]
        env = {"WINEPREFIX": os.path.join(os.path.realpath(str(thuis())), ".wine"), "WINEDEBUG": "-all"}
        return bwrap_opdracht(wijn, home, internet, [doel.bestand], terminal, env), {}
    if doel.soort == "appimage":
        # Zonder FUSE (dat werkt niet in de doos): de AppImage pakt zich uit in /tmp en start dan.
        env = {"APPIMAGE_EXTRACT_AND_RUN": "1"}
        file, first = doel.bestand, []
        if not os.access(file, os.X_OK):
            file = str(_copy_folder(home.parent) / Path(file).name)
            first = [*COPY, doel.bestand, file]
        return first + bwrap_opdracht([binnen_pad(file)], home, internet, [file], terminal, env), {}
    words, files, folders = _own_files(doel)
    return bwrap_opdracht(words, home, internet, files, terminal, None, folders, doel.works_in), {}


def omvang(map_: Path) -> tuple[int, int]:
    """(aantal bestanden, bytes) in map_: wat de app schreef. Verwijzingen volgen we niet."""
    n = grootte = 0
    for wortel, _mappen, bestanden in os.walk(map_, followlinks=False):
        for b in bestanden:
            try:
                st = os.lstat(os.path.join(wortel, b))
            except OSError:
                continue
            if st.st_size == 0 and stat.S_IMODE(st.st_mode) == 0o444:
                continue      # where bwrap put the program itself
            grootte += st.st_size
            n += 1
    return n, grootte


def maat_tekst(b: int) -> str:
    for eenheid in ("B", "KB", "MB", "GB"):
        if b < 1000 or eenheid == "GB":
            return f"{b:.0f} {eenheid}" if eenheid == "B" else f"{b:.1f} {eenheid}"
        b /= 1000
    return f"{b:.1f} GB"


def weggooien(map_: Path) -> None:
    """De quarantainemap weg. Alleen binnen onze eigen mappen, nooit iets anders."""
    map_ = Path(map_)
    for basis in (tijdelijke_map(), bewaar_map()):
        try:
            map_.resolve().relative_to(basis.resolve())
        except ValueError:
            continue
        if map_.resolve() != basis.resolve():
            # Mappen zonder schrijfrecht (Wine en sommige installers maken die) eerst weer van jou maken.
            for wortel, mappen, _b in os.walk(map_, followlinks=False):
                for m in mappen:
                    pad = os.path.join(wortel, m)
                    if not os.path.islink(pad):
                        try:
                            os.chmod(pad, 0o700)
                        except OSError:
                            pass
            shutil.rmtree(map_, ignore_errors=True)
            return
    raise ValueError(f"niet een quarantainemap: {map_}")


def bewaren(map_: Path, naam: str) -> Path:
    """Een tijdelijke quarantaine bewaren onder naam (in bewaar_map); geeft de nieuwe plek."""
    doel = bewaar_map() / slug(naam)
    basis, i = doel, 2
    while doel.exists():
        doel = Path(f"{basis}-{i}")
        i += 1
    doel.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(map_), str(doel))
    return doel


def bewaarde(naam_begin: str = "") -> list[Path]:
    """De bewaarde quarantaines (nieuwste eerst), eventueel alleen die van één app (naam_begin = slug)."""
    try:
        mappen = [p for p in bewaar_map().iterdir() if p.is_dir() and (p / "home").is_dir()]
    except OSError:
        return []
    if naam_begin:
        mappen = [p for p in mappen if p.name == naam_begin or p.name.startswith(naam_begin + "-")]
    return sorted(mappen, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


# ============================================================================================ activity log ===
# What the app does and tries, and whether the quarantine let it. The app runs under strace, started OUTSIDE the box
# (strace -> bwrap -> app), so the app cannot write into or fake its own log. strace only watches the calls that
# matter here (files, network, programs, system actions), with seccomp-bpf so the app stays fast enough.
# Each attempt becomes one line: blocked (the quarantine stopped it), allowed, or failed (not because of the
# quarantine, for example a website that did not answer).

GEBLOKKEERD, TOEGESTAAN, MISLUKT = "geblokkeerd", "toegestaan", "mislukt"

SPOOR_AANROEPEN = (
    "open,openat,openat2,creat,mkdir,mkdirat,unlink,unlinkat,rmdir,rename,renameat,renameat2,"
    "connect,bind,execve,execveat,clone,clone3,fork,vfork,chdir,fchdir,"
    "mount,umount2,pivot_root,chroot,ptrace,unshare,setns,init_module,finit_module,delete_module,"
    "kexec_load,reboot,bpf,keyctl,add_key,request_key,setuid,setgid")

# Programs that build the box: what they do is not the app (bwrap mounts, flatpak reads your flatpak folder).
HELPERS = {"bwrap", "flatpak", "flatpak-bwrap", "xdg-dbus-proxy", "strace", "flatpak-session-helper"}

SYSTEEM_ACTIES = {"mount", "umount2", "pivot_root", "chroot", "ptrace", "unshare", "setns", "init_module",
                  "finit_module", "delete_module", "kexec_load", "reboot", "bpf", "keyctl", "add_key",
                  "request_key", "setuid", "setgid"}

# Category: (Dutch, English) as shown in the log.
SOORTEN = {
    "bestanden": ("Bestanden", "Files"),
    "lezen": ("Lezen", "Reading"),
    "internet": ("Internet", "Internet"),
    "scherm": ("Scherm", "Screen"),
    "geluid": ("Geluid", "Sound"),
    "dbus": ("D-Bus", "D-Bus"),
    "geheimen": ("Wachtwoorden", "Passwords"),
    "programma": ("Programma", "Program"),
    "systeem": ("Systeem", "System"),
}

MAX_GEBEURTENISSEN = 20000   # unique lines; after this only what is not plain reading is still added


def strace_pad() -> str:
    return shutil.which("strace") or ""


_KILL_ON_EXIT: bool | None = None


def _kan_kill_on_exit() -> bool:
    """strace 6.6 and newer: --kill-on-exit (the app stops when strace is stopped)."""
    global _KILL_ON_EXIT
    if _KILL_ON_EXIT is None:
        import subprocess
        try:
            uit = subprocess.run([strace_pad(), "--help"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            uit = ""
        _KILL_ON_EXIT = "--kill-on-exit" in uit
    return _KILL_ON_EXIT


def met_spoor(cmd: list[str], spoorbestand: Path) -> list[str]:
    """cmd under strace, which writes what the app tries into spoorbestand. Without strace: cmd unchanged."""
    strace = strace_pad()
    if not strace:
        return list(cmd)
    if cmd[:len(COPY)] == COPY:      # making the copy is not something the app does
        first = len(COPY) + 2
        return cmd[:first] + met_spoor(cmd[first:], spoorbestand)
    a = [strace, "-f", "-qq", "-tt", "-y", "-s", "512", "--seccomp-bpf", "-e", f"trace={SPOOR_AANROEPEN}",
         "-e", "signal=none", "-o", str(spoorbestand)]
    if _kan_kill_on_exit():
        a.append("--kill-on-exit")
    return a + ["--"] + list(cmd)


def regels(internet: bool, folder: str = "") -> list[tuple[str, str, str]]:
    """The rules of the box, before the app even starts: [(status, Dutch, English)]. folder: see own_folder()."""
    r = [
        (TOEGESTAAN, "Het scherm (Wayland en X11), het geluid (PipeWire) en de videokaart",
         "The screen (Wayland and X11), sound (PipeWire) and the graphics card"),
        (TOEGESTAAN, "Het systeem lezen (/usr, /etc), niet veranderen", "Reading the system (/usr, /etc), not changing it"),
        (TOEGESTAAN, "Schrijven in zijn eigen, lege thuismap", "Writing in its own, empty home folder"),
    ]
    if folder:
        r.append((TOEGESTAAN, f"De map van de app lezen ({folder}), niet veranderen",
                  f"Reading the app's folder ({folder}), not changing it"))
    if internet:
        r.append((TOEGESTAAN, "Internet", "Internet"))
    else:
        r.append((GEBLOKKEERD, "Internet (alleen 'localhost', binnen de doos)", "Internet (only 'localhost', inside the box)"))
    r += [
        (GEBLOKKEERD, "Jouw thuismap en je bestanden", "Your home folder and your files"),
        (GEBLOKKEERD, "D-Bus: andere programma's aansturen, meldingen sturen",
         "D-Bus: controlling other programs, sending notifications"),
        (GEBLOKKEERD, "Je wachtwoorden (KWallet) en SSH-sleutels", "Your passwords (KWallet) and SSH keys"),
        (GEBLOKKEERD, "Andere programma's zien of stoppen (een eigen procesruimte)",
         "Seeing or stopping other programs (its own process space)"),
        (GEBLOKKEERD, "/tmp, /var en /run van de computer (de doos heeft lege)",
         "The computer's /tmp, /var and /run (the box has empty ones)"),
    ]
    return r


@dataclass
class Gebeurtenis:
    """One thing the app tried. tekst_nl/tekst_en: a plain sentence; aantal: how often (the same line counts once)."""
    tijd: str
    status: str
    soort: str
    tekst_nl: str
    tekst_en: str
    aantal: int = 1


_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"(\.\.\.)?')
_REGEL = re.compile(r"^(\d+)\s+(\d\d:\d\d:\d\d)(?:\.\d+)?\s+(.*)$")
_HERVAT = re.compile(r"^<\.\.\. (\w+) resumed>\s?(.*)$")
_FD_PAD = re.compile(r"^-?\d+<(.*)>$")
_SCHRIJF_VLAGGEN = ("O_WRONLY", "O_RDWR", "O_CREAT", "O_TRUNC", "O_APPEND")


def _ontsnap(s: str) -> str:
    """A strace string back to text (strace writes \\303\\253 for UTF-8 bytes, \\n, \\", \\\\)."""
    try:
        return s.encode("latin-1", "backslashreplace").decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
    except (UnicodeError, ValueError):
        return s


def _strings(args: str) -> list[str]:
    return [_ontsnap(m.group(1)) for m in _STRING.finditer(args)]


def _splits_args(args: str) -> list[str]:
    """The top-level arguments (commas inside quotes, braces and brackets do not split)."""
    delen, diepte, in_str, huidig, i = [], 0, False, [], 0
    while i < len(args):
        c = args[i]
        if in_str:
            huidig.append(c)
            if c == "\\" and i + 1 < len(args):
                huidig.append(args[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            huidig.append(c)
        elif c in "{[(":
            diepte += 1
            huidig.append(c)
        elif c in "}])":
            diepte -= 1
            huidig.append(c)
        elif c == "," and diepte == 0:
            delen.append("".join(huidig).strip())
            huidig = []
        else:
            huidig.append(c)
        i += 1
    if huidig:
        delen.append("".join(huidig).strip())
    return delen


class Spoorlezer:
    """Reads strace's output (piece by piece, while the app runs) and makes Gebeurtenissen of it.

    thuis_doel: where the quarantine home is inside the box (the path of your real home).
    internet: whether internet was allowed (a refused connection is then 'failed', not 'blocked').
    bestaat_buiten: does a path exist outside the box? (A path the app could not find but that exists outside, is
    one the quarantine hid. Replaceable for the test.)"""

    def __init__(self, thuis_doel: str, internet: bool, bestaat_buiten=os.path.lexists, uid: int | None = None):
        self.thuis = thuis_doel.rstrip("/") or "/"
        self.internet = internet
        self.bestaat_buiten = bestaat_buiten
        self.uid = os.getuid() if uid is None else uid
        self.rest = ""                       # an unfinished last line
        self.wacht: dict[str, str] = {}      # pid -> start of an '<unfinished ...>' call
        self.prog: dict[str, str] = {}       # pid -> program (basename) it runs
        self.cwd: dict[str, str] = {}
        self.gestart = False                 # the app itself has started (after bwrap/flatpak)
        self.gezien: dict[tuple, Gebeurtenis] = {}
        self.lijst: list[Gebeurtenis] = []

    # ------------------------------------------------------------------ input
    def voer(self, tekst: str) -> list[Gebeurtenis]:
        """New text from the trace file; returns the NEW lines (a repeat only raises .aantal)."""
        tekst = self.rest + tekst
        regels_, _, self.rest = tekst.rpartition("\n")
        nieuw: list[Gebeurtenis] = []
        for r in regels_.split("\n") if regels_ else []:
            g = self._regel(r)
            if g is not None:
                nieuw.append(g)
        return nieuw

    def klaar(self) -> list[Gebeurtenis]:
        """The end of the file: the last line too, also without a newline."""
        rest, self.rest = self.rest, ""
        return self.voer(rest + "\n") if rest.strip() else []

    # ------------------------------------------------------------------ one line
    def _regel(self, r: str) -> Gebeurtenis | None:
        m = _REGEL.match(r.strip())
        if not m:
            return None
        pid, tijd, rest = m.groups()
        if rest.endswith("<unfinished ...>"):
            self.wacht[pid] = rest[:-len("<unfinished ...>")].rstrip()
            return None
        h = _HERVAT.match(rest)
        if h:
            begin = self.wacht.pop(pid, None)
            if begin is None:
                return None
            vervolg = h.group(2)
            rest = begin + ("" if vervolg.startswith((")", ",")) or begin.endswith("(") else " ") + vervolg
        if rest.startswith(("+++", "---")):
            return None
        i = rest.rfind(") = ")
        if i < 0 or "(" not in rest:
            return None
        naam, args = rest[:i].split("(", 1)
        uitkomst = rest[i + 4:].strip()
        waarde = uitkomst.split(" ", 1)[0]
        fout = ""
        if waarde == "-1":
            fout = (uitkomst.split(" ", 2) + ["", ""])[1]
        return self._aanroep(pid, tijd, naam.strip(), args, waarde, fout)

    def _is_app(self, pid: str) -> bool:
        prog = self.prog.get(pid)
        if prog is None:
            return self.gestart
        return prog not in HELPERS

    def _pad(self, pid: str, dirfd: str, pad: str) -> str:
        if pad.startswith("/"):
            return os.path.normpath(pad)
        basis = ""
        m = _FD_PAD.match(dirfd.strip()) if dirfd else None
        if m:
            basis = m.group(1)
        elif dirfd.strip() in ("", "AT_FDCWD"):
            basis = self.cwd.get(pid, self.thuis)
        return os.path.normpath(os.path.join(basis or self.thuis, pad))

    def _toon(self, pad: str) -> str:
        if pad == self.thuis:
            return "~"
        if pad.startswith(self.thuis + "/"):
            return "~" + pad[len(self.thuis):]
        return pad

    # ------------------------------------------------------------------ what a call means
    def _aanroep(self, pid: str, tijd: str, naam: str, args: str, waarde: str, fout: str) -> Gebeurtenis | None:
        delen = _splits_args(args)
        # Processes: who is the app, and where it is.
        if naam in ("clone", "clone3", "fork", "vfork"):
            if waarde.isdigit():
                kind = waarde
                if pid in self.prog:
                    self.prog[kind] = self.prog[pid]
                if pid in self.cwd:
                    self.cwd[kind] = self.cwd[pid]
            return None
        if naam in ("execve", "execveat"):
            s = _strings(args)
            if not s or waarde != "0":
                if fout in ("EACCES", "EPERM") and self._is_app(pid) and s:
                    return self._nieuw(tijd, GEBLOKKEERD, "programma",
                                       f"Wilde {s[0]} starten: geblokkeerd ({fout})",
                                       f"Tried to start {s[0]}: blocked ({fout})")
                return None
            prog = os.path.basename(s[0])
            self.prog[pid] = prog
            if prog in HELPERS:
                return None
            if not self.gestart:
                self.gestart = True
                self.cwd.setdefault(pid, self.thuis)
            argv = " ".join(s[2:] if len(s) > 1 and s[1] == prog else s[1:]).replace(self.thuis + "/", "~/")
            argv = (argv[:117] + "...") if len(argv) > 120 else argv
            return self._nieuw(tijd, TOEGESTAAN, "programma", f"Startte {self._toon(s[0])} {argv}".rstrip(),
                               f"Started {self._toon(s[0])} {argv}".rstrip())
        if not self._is_app(pid):
            return None
        if naam in ("chdir", "fchdir"):
            if waarde == "0":
                if naam == "chdir":
                    s = _strings(args)
                    if s:
                        self.cwd[pid] = self._pad(pid, "", s[0])
                else:
                    m = _FD_PAD.match(delen[0]) if delen else None
                    if m:
                        self.cwd[pid] = m.group(1)
            return None
        if naam in ("open", "openat", "openat2", "creat"):
            return self._open(pid, tijd, naam, delen, waarde, fout)
        if naam in ("mkdir", "mkdirat", "unlink", "unlinkat", "rmdir", "rename", "renameat", "renameat2"):
            return self._wijzig(pid, tijd, naam, delen, waarde, fout)
        if naam in ("connect", "bind"):
            return self._verbind(tijd, naam, args, waarde, fout)
        if naam in SYSTEEM_ACTIES:
            if waarde == "-1" and fout in ("EPERM", "EACCES", "ENOSYS", "EINVAL"):
                return self._nieuw(tijd, GEBLOKKEERD, "systeem",
                                   f"Probeerde een systeemactie ({naam}): geblokkeerd ({fout})",
                                   f"Tried a system action ({naam}): blocked ({fout})")
            if waarde != "-1":
                return self._nieuw(tijd, TOEGESTAAN, "systeem", f"Systeemactie {naam}: mag, alleen binnen de doos",
                                   f"System action {naam}: allowed, only inside the box")
        return None

    def _open(self, pid, tijd, naam, delen, waarde, fout):
        if naam == "creat":
            pad_arg, dirfd, vlaggen = (delen[0] if delen else ""), "", "O_CREAT|O_WRONLY"
        elif naam == "open":
            pad_arg, dirfd, vlaggen = (delen[0] if delen else ""), "", (delen[1] if len(delen) > 1 else "")
        else:
            pad_arg = delen[1] if len(delen) > 1 else ""
            dirfd = delen[0] if delen else ""
            vlaggen = delen[2] if len(delen) > 2 else ""
        s = _strings(pad_arg)
        if not s or "O_PATH" in vlaggen:
            return None
        pad = self._pad(pid, dirfd, s[0])
        schrijft = any(v in vlaggen for v in _SCHRIJF_VLAGGEN)
        if waarde == "-1":
            return self._weigering(tijd, pad, fout, schrijft)
        if pad.startswith(("/proc/", "/dev/", "/sys/")) or pad in ("/proc", "/dev", "/sys"):
            return None
        if schrijft:
            return self._geschreven(tijd, pad, f"Schreef {self._toon(pad)}", f"Wrote {self._toon(pad)}")
        if "O_DIRECTORY" in vlaggen:
            return None
        return self._nieuw(tijd, TOEGESTAAN, "lezen", f"Las {self._toon(pad)}", f"Read {self._toon(pad)}")

    def _wijzig(self, pid, tijd, naam, delen, waarde, fout):
        if naam in ("mkdir", "unlink", "rmdir", "rename"):
            s = _strings(delen[0]) if delen else []
            pad = self._pad(pid, "", s[0]) if s else ""
            if naam == "rename" and len(delen) > 1:
                s2 = _strings(delen[1])
                pad = self._pad(pid, "", s2[0]) if s2 else pad
        else:
            i = 3 if naam in ("renameat", "renameat2") else 1
            s = _strings(delen[i]) if len(delen) > i else []
            pad = self._pad(pid, delen[i - 1], s[0]) if s else ""
        if not pad:
            return None
        if waarde == "-1":
            if fout in ("EEXIST", "ENOTEMPTY", "EISDIR", "ENOTDIR"):
                return None
            return self._weigering(tijd, pad, fout, True)
        werk = {"mkdir": ("Maakte map", "Made folder"), "mkdirat": ("Maakte map", "Made folder"),
                "unlink": ("Gooide weg", "Deleted"), "unlinkat": ("Gooide weg", "Deleted"),
                "rmdir": ("Gooide map weg", "Deleted folder")}.get(naam, ("Hernoemde naar", "Renamed to"))
        return self._geschreven(tijd, pad, f"{werk[0]} {self._toon(pad)}", f"{werk[1]} {self._toon(pad)}")

    def _geschreven(self, tijd, pad, nl, en):
        if pad.startswith(("/proc/", "/dev/", "/sys/")):
            return None
        if pad == self.thuis or pad.startswith(self.thuis + "/"):
            return self._nieuw(tijd, TOEGESTAAN, "bestanden", f"{nl} (in de quarantainemap)",
                               f"{en} (in the quarantine folder)")
        if pad.startswith(("/tmp/", "/var/", "/run/")):
            return self._nieuw(tijd, TOEGESTAAN, "bestanden", f"{nl} (tijdelijk, binnen de doos)",
                               f"{en} (temporary, inside the box)")
        return self._nieuw(tijd, TOEGESTAAN, "bestanden", nl, en)

    def _geheim(self, pad: str) -> str:
        """A path that holds passwords or keys: its name, else ''."""
        naam = os.path.basename(pad)
        if "/keyring" in pad or "kwallet" in pad.lower() or naam.startswith("S.gpg-agent") or "/gnupg" in pad \
                or naam in ("ssh-agent.socket", "openssh_agent") or "/ssh-" in pad or pad == os.environ.get("SSH_AUTH_SOCK"):
            return naam
        return ""

    def _is_dbus(self, pad: str) -> bool:
        return pad in (f"/run/user/{self.uid}/bus", "/run/dbus/system_bus_socket", "/var/run/dbus/system_bus_socket") \
            or "dbus" in pad.lower()

    def _weigering(self, tijd, pad, fout, schrijft):
        """An open/write that failed: blocked by the quarantine, or just not there?"""
        if self._is_dbus(pad) and fout in ("ENOENT", "EACCES", "EPERM", "ECONNREFUSED"):
            return self._nieuw(tijd, GEBLOKKEERD, "dbus",
                               "Wilde D-Bus gebruiken (andere programma's aansturen, meldingen): geblokkeerd",
                               "Tried to use D-Bus (control other programs, notifications): blocked")
        geheim = self._geheim(pad)
        if geheim and fout in ("ENOENT", "EACCES", "EPERM", "ECONNREFUSED"):
            return self._nieuw(tijd, GEBLOKKEERD, "geheimen",
                               f"Wilde bij je wachtwoorden of sleutels ({geheim}): geblokkeerd",
                               f"Tried to reach your passwords or keys ({geheim}): blocked")
        if fout == "EROFS" and pad.startswith(self.thuis + "/"):
            return self._nieuw(tijd, GEBLOKKEERD, "bestanden",
                               f"Wilde schrijven in {self._toon(pad)}: geblokkeerd, de map van de app is alleen-lezen",
                               f"Tried to write {self._toon(pad)}: blocked, the app's folder is read-only")
        if fout == "EROFS":
            return self._nieuw(tijd, GEBLOKKEERD, "bestanden",
                               f"Wilde schrijven in {self._toon(pad)}: geblokkeerd, het systeem is alleen-lezen",
                               f"Tried to write {self._toon(pad)}: blocked, the system is read-only")
        if fout in ("EACCES", "EPERM"):
            nl, en = ("schrijven in", "write") if schrijft else ("lezen:", "read")
            return self._nieuw(tijd, GEBLOKKEERD, "bestanden", f"Wilde {nl} {self._toon(pad)}: geblokkeerd (geen toegang)",
                               f"Tried to {en} {self._toon(pad)}: blocked (no access)")
        if fout == "ENOENT":
            if pad != self.thuis and pad.startswith(self.thuis + "/") and self.bestaat_buiten(pad):
                return self._nieuw(tijd, GEBLOKKEERD, "bestanden",
                                   f"Wilde bij jouw {self._toon(pad)}: geblokkeerd, jouw bestanden zijn onzichtbaar "
                                   "in quarantaine",
                                   f"Tried to reach your {self._toon(pad)}: blocked, your files are invisible in "
                                   "quarantine")
            if pad.startswith(("/run/", "/var/", "/tmp/", "/media/", "/mnt/", "/srv/", "/root/")) \
                    and self.bestaat_buiten(pad):
                return self._nieuw(tijd, GEBLOKKEERD, "bestanden",
                                   f"Wilde bij {pad}: geblokkeerd, dat zit niet in de doos",
                                   f"Tried to reach {pad}: blocked, that is not inside the box")
        return None

    def _verbind(self, tijd, naam, args, waarde, fout):
        gelukt = waarde != "-1" or fout == "EINPROGRESS"
        if "AF_UNIX" in args:
            m = re.search(r'sun_path=(@?)"((?:[^"\\]|\\.)*)"', args)
            if not m:
                return None
            abstract, pad = m.group(1) == "@", _ontsnap(m.group(2))
            if naam == "bind":
                return None
            if gelukt:
                if "wayland" in pad:
                    return self._nieuw(tijd, TOEGESTAAN, "scherm", "Gebruikt het scherm (Wayland)",
                                       "Uses the screen (Wayland)")
                if ".X11-unix" in pad:
                    return self._nieuw(tijd, TOEGESTAAN, "scherm", "Gebruikt het scherm (X11)", "Uses the screen (X11)")
                if "pipewire" in pad or "pulse" in pad:
                    return self._nieuw(tijd, TOEGESTAAN, "geluid", "Gebruikt het geluid", "Uses sound")
                return self._nieuw(tijd, TOEGESTAAN, "programma", f"Verbond met {('@' if abstract else '') + pad}",
                                   f"Connected to {('@' if abstract else '') + pad}")
            if abstract and not self._is_dbus(pad):
                return None   # abstract sockets belong to another network space; X11 then tries the file
            if pad.startswith("/run/systemd/resolve/") and not self.internet:
                return self._offline(tijd, "een naam opzoeken (DNS)", "look up a name (DNS)")
            return self._weigering(tijd, pad, "ENOENT" if fout in ("ENOENT", "ECONNREFUSED") else fout, False)
        if "AF_INET" not in args:
            return None
        poort_m = re.search(r"sin6?_port=htons\((\d+)\)", args)
        adres_m = re.search(r'inet_addr\("([^"]+)"\)', args) or re.search(r'inet_pton\(AF_INET6, "([^"]+)"', args)
        if not poort_m or not adres_m:
            return None
        poort, adres = int(poort_m.group(1)), adres_m.group(1)
        lokaal = adres.startswith("127.") or adres in ("::1", "0.0.0.0", "::")
        doel = f"[{adres}]:{poort}" if ":" in adres else f"{adres}:{poort}"
        wat_nl, wat_en = {53: ("een naam opzoeken (DNS)", "look up a name (DNS)"), 443: (f"{doel} (https)", f"{doel} (https)"),
                          80: (f"{doel} (http)", f"{doel} (http)")}.get(poort, (doel, doel))
        if naam == "bind":
            if not gelukt:
                return None
            if self.internet:
                return self._nieuw(tijd, TOEGESTAAN, "internet", f"Luistert op poort {poort}", f"Listens on port {poort}")
            return self._nieuw(tijd, TOEGESTAAN, "internet", f"Luistert op poort {poort} (alleen binnen de doos)",
                               f"Listens on port {poort} (only inside the box)")
        if gelukt and (self.internet or poort != 53):      # (a question by UDP 'connects', but nobody is there)
            if lokaal and not self.internet:
                return self._nieuw(tijd, TOEGESTAAN, "internet", f"Verbond met {doel} (localhost, binnen de doos)",
                                   f"Connected to {doel} (localhost, inside the box)")
            return self._nieuw(tijd, TOEGESTAAN, "internet", f"Maakte verbinding: {wat_nl}", f"Connected: {wat_en}")
        if not self.internet and (not lokaal or poort == 53):
            return self._offline(tijd, wat_nl, wat_en)
        if lokaal:
            return None
        return self._nieuw(tijd, MISLUKT, "internet", f"Probeerde {wat_nl}: lukte niet ({fout})",
                           f"Tried {wat_en}: did not work ({fout})")

    def _offline(self, tijd, nl, en):
        return self._nieuw(tijd, GEBLOKKEERD, "internet", f"Wilde internet op: {nl}: geblokkeerd, internet staat uit",
                           f"Tried to go online: {en}: blocked, internet is off")

    # ------------------------------------------------------------------ bookkeeping
    def _nieuw(self, tijd, status, soort, nl, en) -> Gebeurtenis | None:
        sleutel = (status, soort, nl)
        g = self.gezien.get(sleutel)
        if g is not None:
            g.aantal += 1
            return None
        if len(self.lijst) >= MAX_GEBEURTENISSEN and soort == "lezen":
            return None
        g = Gebeurtenis(tijd, status, soort, nl, en)
        self.gezien[sleutel] = g
        self.lijst.append(g)
        return g

    def tellen(self) -> dict[str, int]:
        """How many different attempts per status."""
        n = {GEBLOKKEERD: 0, TOEGESTAAN: 0, MISLUKT: 0}
        for g in self.lijst:
            n[g.status] += 1
        return n


def status_tekst(status: str) -> tuple[str, str]:
    return {GEBLOKKEERD: ("GEBLOKKEERD", "BLOCKED"), TOEGESTAAN: ("toegestaan", "allowed"),
            MISLUKT: ("mislukt", "failed")}[status]


def regel_tekst(g: Gebeurtenis, en: bool = False) -> str:
    """One line for the log: time, status, kind, what (and how often)."""
    st = status_tekst(g.status)[1 if en else 0]
    soort = SOORTEN.get(g.soort, (g.soort, g.soort))[1 if en else 0]
    keer = f"  (x{g.aantal})" if g.aantal > 1 else ""
    return f"{g.tijd}  {st:<11}  {soort:<12}  {g.tekst_en if en else g.tekst_nl}{keer}"


def logboek_tekst(naam: str, internet: bool, lezer: Spoorlezer | None, en: bool = False, code: int | None = None,
                  uitleg_zonder: str = "", folder: str = "") -> str:
    """The whole activity log as text (activiteit.log): the rules, every attempt, and a count at the end."""
    k = 1 if en else 0
    uit = [f"{'Quarantine' if en else 'Quarantaine'}: {naam}  ({time.strftime('%Y-%m-%d %H:%M:%S')})",
           ("Internet: on" if internet else "Internet: off") if en else ("Internet: aan" if internet else "Internet: uit"),
           "", "Rules of the box:" if en else "Regels van de doos:"]
    for status, nl, eng in regels(internet, folder):
        uit.append(f"  {status_tekst(status)[k]:<11}  {eng if en else nl}")
    uit.append("")
    if lezer is None:
        uit.append(uitleg_zonder or ("(No activity log: strace is missing.)" if en else "(Geen logboek: strace ontbreekt.)"))
    else:
        uit.append("What the app tried:" if en else "Wat de app probeerde:")
        uit += [regel_tekst(g, en) for g in lezer.lijst]
        n = lezer.tellen()
        uit += ["", (f"{n[GEBLOKKEERD]} blocked, {n[TOEGESTAAN]} allowed, {n[MISLUKT]} failed (each different "
                     "attempt counts once)") if en else
                (f"{n[GEBLOKKEERD]} geblokkeerd, {n[TOEGESTAAN]} toegestaan, {n[MISLUKT]} mislukt (elke andere "
                 "poging telt één keer)")]
    if code is not None:
        uit.append(f"Exit code: {code}" if en else f"Stopcode: {code}")
    return "\n".join(uit) + "\n"
