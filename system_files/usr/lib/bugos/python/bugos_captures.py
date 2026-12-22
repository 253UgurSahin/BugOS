"""Captures (instant replay and recording): everything without D-Bus or Qt, so it can be tested on its own.

Settings > Apps and gaming > Captures (bugos_settings_captures) writes the settings; the service /usr/libexec/
bugos-captures (org.bugos.Captures on the session bus) runs gpu-screen-recorder with them; the -sc hook
/usr/libexec/bugos-captures-saved names a saved file and makes its thumbnail. All three use this module:

  - the settings file ~/.config/bugos/captures.json (load_settings, save_settings: unknown or broken -> defaults);
  - where captures go (captures_folder: <Videos>/Captures, 'Opnamen' in Dutch) and their names
    ('Clip 2026-12-15 14-03-22.mp4', 'Recording ...', with ' (2)' on a clash);
  - the arguments for gpu-screen-recorder (build_args): always the xdg-desktop-portal ScreenCast (KDE's screen
    chooser, a restore token so it asks once), never '-w screen' (that needs gsr-kms-server, which BugOS does not ship);
  - what the recorder can do on this computer (parse_info: the output of 'gpu-screen-recorder --info');
  - the state the service shares with Settings ($XDG_RUNTIME_DIR/bugos-captures/state.json), so opening the page
    never starts the service.

Numbers (argv, encoder, buffer size) go to the journal (log, journalctl -t bugos-captures), never on screen.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from bugos_base import t

GSR = os.environ.get("BUGOS_GSR", "gpu-screen-recorder")
HOOK = os.environ.get("BUGOS_CAPTURES_HOOK", "/usr/libexec/bugos-captures-saved")
BUS_NAME = "org.bugos.Captures"
OBJECT_PATH = "/org/bugos/Captures"
INTERFACE = "org.bugos.Captures1"
APP_ID = "bugos-captures"           # the .desktop id: portal app id, notification desktop-entry, Inhibit filter
CATEGORY = "x-bugos.capture"         # notifications that get through Do not disturb (bugos-shell meldingregels)

VERSION = 1
SECONDS = (15, 30, 60, 180, 300, 600)        # Record the last: as Windows 11 (15 s ... 10 min)
FPS = (30, 60, 120)                          # 120 only when a screen runs above 100 Hz (Settings decides)
QUALITY = {"standard": "high", "high": "very_high", "very_high": "ultra"}   # our names -> gpu-screen-recorder -q
CODECS = ("auto", "h264", "hevc", "av1")
WHEN = ("gamemode", "always")
STORAGE = ("ram", "disk")                     # where the replay buffer lives (-replay-storage)
HARDWARE_CODECS = ("h264", "hevc", "av1")
# Below 1 GB free no recording starts, and one that runs ends while its file can still be finished: an mp4 only plays
# with the index that is written at the very end (6 to 9 MB per hour).
MIN_FREE_BYTES = 1 << 30
DEFAULTS: dict = {"version": VERSION, "replay": False, "when": "gamemode", "seconds": 30, "battery": False,
                  "audio": True, "mic": False, "fps": 60, "quality": "high", "cursor": True, "codec": "auto",
                  "storage": "ram", "folder": None}
# Rough average bitrate per quality at 1440p60 (Mbit/s), for the replay buffer's size (journal, RAM guard).
MBIT = {"standard": 12, "high": 20, "very_high": 35}
RAM_SHARE = 0.25          # a buffer in RAM may take at most this share of the memory; larger goes to disk


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "bugos"


def settings_path() -> Path:
    return config_dir() / "captures.json"


def token_path() -> Path:
    """The portal restore token (gpu-screen-recorder -portal-session-token-filepath): KDE's screen chooser asks once."""
    return config_dir() / "captures-portal-token"


def game_mode_marker() -> Path:
    """Game mode is on while this file exists (bugos-game-mode, $BUGOS_CONFIG/spelmodus-aan)."""
    return config_dir() / "spelmodus-aan"


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(base) / "bugos-captures"


def state_path() -> Path:
    return runtime_dir() / "state.json"


def thumbnail_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or _home() / ".cache") / "bugos" / "captures"


# ------------------------------------------------------------------------------------------------ settings ---

def _valid(settings: dict) -> dict:
    """Every key with a value we know; anything else becomes its default."""
    out = dict(DEFAULTS)
    if not isinstance(settings, dict):
        return out
    known = {"when": WHEN, "seconds": SECONDS, "fps": FPS, "quality": QUALITY, "codec": CODECS, "storage": STORAGE,
             **dict.fromkeys(("replay", "battery", "audio", "mic", "cursor"), (False, True))}
    for key, values in known.items():
        value = settings.get(key)
        if type(value) is type(DEFAULTS[key]) and value in values:
            out[key] = value
    folder = settings.get("folder")
    if isinstance(folder, str) and folder.startswith("/") and "\0" not in folder:
        out["folder"] = folder
    return out


def load_settings(path: Path | None = None) -> dict:
    """The settings; a missing file gives the defaults, a broken one too (logged once by the caller's log)."""
    path = path or settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return dict(DEFAULTS)
    except (OSError, ValueError):
        log(f"settings {path} unreadable, using defaults", warning=True)
        return dict(DEFAULTS)
    return _valid(data)


def save_settings(settings: dict, path: Path | None = None) -> dict:
    """Write the settings (atomically). Gives what was written."""
    path = path or settings_path()
    clean = _valid(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(clean, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return clean


def replay_mode(settings: dict) -> str:
    """'off', 'gamemode' (only while game mode is on) or 'always'."""
    return settings["when"] if settings.get("replay") else "off"


def should_replay(settings: dict, game_mode: bool, on_battery: bool) -> bool:
    """Should the replay buffer run now?"""
    mode = replay_mode(settings)
    if mode == "off" or (mode == "gamemode" and not game_mode):
        return False
    return not on_battery or bool(settings.get("battery"))


# ------------------------------------------------------------------------------------------------- folders ---

def videos_dir() -> Path:
    """The XDG Videos folder (~/.config/user-dirs.dirs, in the user's language), else ~/Videos."""
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "user-dirs.dirs"
    try:
        for line in conf.read_text(encoding="utf-8").splitlines():
            if line.startswith("XDG_VIDEOS_DIR="):
                value = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(_home()))
                path = Path(value)
                if path != _home():
                    return path
    except OSError:
        pass
    return _home() / "Videos"


def default_folder() -> Path:
    """Videos > Captures (like Windows), 'Opnamen' when BugOS speaks Dutch (as Pictures > Screenshots does)."""
    return videos_dir() / t("Opnamen", "Captures")


def captures_folder(settings: dict) -> Path:
    folder = settings.get("folder")
    return Path(folder) if folder else default_folder()


def display_folder(path: Path) -> str:
    """'~/Videos/Captures' for the Settings row."""
    home = str(_home())
    text = str(path)
    return "~" + text[len(home):] if text == home or text.startswith(home + "/") else text


def free_bytes(folder: Path) -> int | None:
    """Free space where the folder is (or would be): the nearest existing parent."""
    probe = folder
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        st = os.statvfs(probe)
    except OSError:
        return None
    return st.f_bavail * st.f_frsize


def space_ok(folder: Path, need: int = MIN_FREE_BYTES) -> bool:
    """Is there room for a recording (or for need bytes)?"""
    free = free_bytes(folder)
    return free is None or free >= need


def inside(path: Path, folder: Path) -> bool:
    """Is path a file inside folder (after resolving links)? The service only announces files there."""
    try:
        p, f = Path(path).resolve(), Path(folder).resolve()
    except OSError:
        return False
    return p != f and f in p.parents


# --------------------------------------------------------------------------------------------------- names ---

_GSR_NAME = re.compile(r"^(Replay|Video)_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})$")


def base_name(kind: str, when: datetime) -> str:
    """'Clip 2026-12-15 14-03-22' (instant replay) or 'Recording 2026-12-15 14-03-22' (Win+Alt+R)."""
    if kind == "screenshot":
        word = t("Schermafbeelding", "Screenshot")
    else:
        word = t("Clip", "Clip") if kind == "replay" else t("Opname", "Recording")
    return f"{word} {when:%Y-%m-%d %H-%M-%S}"


def free_name(folder: Path, stem: str, suffix: str = ".mp4", keep: Path | None = None) -> Path:
    """folder/stem.mp4, or 'stem (2).mp4', 'stem (3).mp4', ... when taken (keep: a path that may be itself)."""
    path = folder / f"{stem}{suffix}"
    n = 2
    while path.exists() and path != keep:
        path = folder / f"{stem} ({n}){suffix}"
        n += 1
    return path


def new_recording_path(folder: Path, now: datetime | None = None) -> Path:
    """The output file of a plain recording (Win+Alt+R while instant replay is off)."""
    return free_name(folder, base_name("regular", now or datetime.now()))


def new_screenshot_path(folder: Path, now: datetime | None = None) -> Path:
    """A screenshot from the controller overlay: 'Screenshot 2026-12-15 14-03-22.png', next to the clips (as the Xbox
    Game Bar keeps both in Captures)."""
    return free_name(folder, base_name("screenshot", now or datetime.now()), ".png")


def final_name(path: Path, kind: str) -> Path:
    """Where a saved file should end up. gpu-screen-recorder names them 'Replay_2026-12-15_14-03-22.mp4' and
    'Video_...'; those become 'Clip 2026-12-15 14-03-22.mp4' and 'Recording ...'. Other names stay."""
    path = Path(path)
    m = _GSR_NAME.match(path.stem)
    if not m:
        return path
    try:
        when = datetime.strptime(f"{m.group(2)} {m.group(3)}:{m.group(4)}:{m.group(5)}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        when = datetime.now()
    return free_name(path.parent, base_name(kind, when), path.suffix or ".mp4", keep=path)


# ---------------------------------------------------------------------------------------- what it can do ---

@dataclass
class Info:
    """'gpu-screen-recorder --info', read. ok=False: it did not run (missing, no display, no OpenGL)."""
    ok: bool = False
    version: str = ""
    vendor: str = ""
    display_server: str = ""
    codecs: list[str] = field(default_factory=list)
    portal: bool = False
    app_audio: bool = False
    monitors: list[tuple[str, str]] = field(default_factory=list)   # (connector, 'WxH')

    @property
    def hardware(self) -> list[str]:
        return [c for c in HARDWARE_CODECS if c in self.codecs]

    @property
    def replay_supported(self) -> bool:
        """Instant replay needs a hardware encoder (a CPU encoder for a buffer that never stops is too heavy)."""
        return self.ok and self.portal and bool(self.hardware)

    @property
    def record_supported(self) -> bool:
        """Recording also works with the CPU encoder (-fallback-cpu-encoding)."""
        return self.ok and self.portal and (bool(self.hardware) or "h264_software" in self.codecs)

    def as_dict(self) -> dict:
        return {"ok": self.ok, "version": self.version, "vendor": self.vendor, "display_server": self.display_server,
                "codecs": list(self.codecs), "portal": self.portal, "app_audio": self.app_audio,
                "monitors": [list(m) for m in self.monitors]}

    @classmethod
    def from_dict(cls, data) -> Info:
        if not isinstance(data, dict):
            return cls()
        return cls(ok=bool(data.get("ok")), version=str(data.get("version", "")), vendor=str(data.get("vendor", "")),
                   display_server=str(data.get("display_server", "")),
                   codecs=[str(c) for c in data.get("codecs") or []], portal=bool(data.get("portal")),
                   app_audio=bool(data.get("app_audio")),
                   monitors=[(str(m[0]), str(m[1])) for m in data.get("monitors") or []
                             if isinstance(m, (list, tuple)) and len(m) == 2])


def parse_info(text: str) -> Info:
    """Read 'gpu-screen-recorder --info' (sections 'section=...', 'key|value' lines, codecs one per line)."""
    info = Info()
    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("section="):
            section = line.split("=", 1)[1]
            info.ok = True
            continue
        key, _, value = line.partition("|")
        if section == "system_info":
            if key == "display_server":
                info.display_server = value
            elif key == "supports_app_audio":
                info.app_audio = value == "yes"
            elif key == "gsr_version":
                info.version = value
        elif section == "gpu_info" and key == "vendor":
            info.vendor = value
        elif section == "video_codecs" and not value:
            info.codecs.append(key)
        elif section == "capture_options":
            if line == "portal":
                info.portal = True
            elif value and re.fullmatch(r"\d+x\d+", value) and not key.startswith("/dev/"):
                info.monitors.append((key, value))
    return info


def summary(info: Info) -> str:
    """One journal line: 'gpu-screen-recorder 5.12.3, amd, wayland, codecs h264 hevc av1, portal yes'."""
    if not info.ok:
        return "gpu-screen-recorder --info failed"
    return (f"gpu-screen-recorder {info.version or '?'}, {info.vendor or '?'}, {info.display_server or '?'}, "
            f"codecs {' '.join(info.codecs) or 'none'}, portal {'yes' if info.portal else 'no'}, "
            f"monitors {' '.join(f'{n} {s}' for n, s in info.monitors) or 'none'}")


def installed() -> bool:
    return bool(shutil.which(GSR) or (os.path.isabs(GSR) and os.access(GSR, os.X_OK)))


# ----------------------------------------------------------------------------------- what the recorder says ---

_WRITING = ("to muxer, reason:", "ould not open '/", "writing header to output file:", "failed to create directory:")
_FULL = ("No space left on device", "Disk quota exceeded")
_GONE = ("Input/output error", "Read-only file system", "No such device", "ould not open '/",
         "failed to create directory:")
_STAMP = re.compile(r"(\d{4}-\d{2}-\d{2})[_ ](\d{2}-\d{2}-\d{2})")


class RecorderOutput:
    """What gpu-screen-recorder prints, turned into what it means for the person at the computer: the one place that
    knows its lines (5.12.3: src/main.cpp and src/encoder/encoder.c; it always runs in the C locale). Every line goes
    through read(), which gives (event, why):
      'started', 'stopped'     a recording inside the replay session runs, or has ended and is saved
      'no-start'               that recording could not start
      'cannot-write'           nothing can be written any more while a recording runs
      'no-clip', 'too-soon'    a clip is not saved ('too-soon': the replay buffer was still empty)
      'no-recording'           a recording is not saved
    why: 'full' (no space), 'folder' (the captures folder cannot be reached) or '' (not known).
    output: the file of a plain recording. broken: the captures that the recorder could not finish (capture_key); it
    calls the save hook for those too."""

    def __init__(self, output: Path | None = None, broken: set[tuple[str, str]] | None = None):
        self.output = output
        self.broken = set() if broken is None else broken
        self.why = ""
        self.cut = 0                  # files without an end, that no other line was about yet

    def read(self, line: str) -> tuple[str, str]:
        if any(x in line for x in _WRITING):
            if any(x in line for x in _FULL):
                self.why = "full"
            elif not self.why and any(x in line for x in _GONE):
                self.why = "folder"
        event = self._event(line)
        if not event:
            return "", ""
        why = self.why
        if event != "cannot-write":   # its recording still has to end, for the same reason
            self.why = ""
        return event, why

    def _event(self, line: str) -> str:
        if line == "Started recording":
            return "started"
        if line == "Stopped recording":
            return "stopped"
        if line == "gsr error: Failed to start recording":
            return "no-start"
        if line == "gsr error: Failed to save recording":
            self.cut = max(0, self.cut - 1)
            return "no-recording"
        if line == "gsr error: end: failed to write trailer":
            self.cut += 1
        elif line == "Failed to write trailer" and self.output is not None:
            self.broken.add(capture_key(self.output, "regular"))
            return "no-recording"
        elif line.startswith("/") and "/Replay_" in line and self.cut:   # this clip is done; now the hook gets it
            self.cut = 0
            self.broken.add(capture_key(Path(line), "replay"))
            return "no-clip"
        elif "failed to find a video keyframe" in line:
            return "too-soon"
        elif line.lower().startswith("gsr error: failed to save replay") or (
                line.startswith("gsr error: start: could not open '") and "/Replay_" in line):
            return "no-clip"
        elif self.why and line.startswith("gsr error: gsr_encoder_receive_packets: failed to write frame"):
            return "cannot-write"
        return ""


def capture_key(path: Path, kind: str) -> tuple[str, str]:
    """The kind and the time in the name: the same for the recorder's own name and for the one the hook gives it."""
    m = _STAMP.search(Path(path).name)
    return kind, f"{m.group(1)} {m.group(2)}" if m else Path(path).name


def never_plays(path: Path) -> bool:
    """Is it certain that nothing can play this capture? The recorder writes the index of an mp4 file (the 'moov' box) when
    it finishes it, and no player opens a file without one. True for an empty file and for an mp4 without any index; False
    whenever there is a doubt: one that is cut off inside its index sometimes plays."""
    try:
        with open(path, "rb") as f:
            end, at = os.fstat(f.fileno()).st_size, 0
            while at < end:
                f.seek(at)
                head = f.read(16)
                size, kind = int.from_bytes(head[:4], "big"), head[4:8]
                if kind == b"moov" or (at == 0 and kind != b"ftyp"):
                    return False
                if size == 0:     # up to the end of the file: the recorder fills this in when it finishes the file
                    return True
                if size == 1:     # more than 4 GB
                    size = int.from_bytes(head[8:], "big")
                if size < 8:
                    return False
                at += size
            return True
    except OSError:
        return False


def failure_text(event: str, why: str = "") -> str:
    """'Couldn't save the clip. The disk is full.' for what RecorderOutput found; 'lost': the recorder was gone in the
    middle of a recording (its file has no end, so nothing plays it)."""
    what = {"no-clip": t("Kan de clip niet bewaren.", "Couldn't save the clip."),
            "no-recording": t("Kan de opname niet bewaren.", "Couldn't save the recording."),
            "lost": t("De opname is gestopt en kon niet worden bewaard.",
                      "The recording stopped and couldn't be saved."),
            "no-start": t("Kan niet opnemen.", "Couldn't start recording.")}[event]
    reason = {"full": t("De schijf is vol.", "The disk is full."),
              "folder": t("De map voor opnamen is niet beschikbaar.", "The captures folder isn't available.")}.get(why)
    return f"{what} {reason}" if reason else what


# --------------------------------------------------------------------------------------------- arguments ---

def audio_arg(settings: dict) -> str | None:
    """Game and app audio (the default output) and/or the microphone, merged into one track."""
    parts = (["default_output"] if settings.get("audio") else []) + (["default_input"] if settings.get("mic") else [])
    return "|".join(parts) or None


def codec_arg(settings: dict, info: Info | None) -> str:
    """The chosen codec when this computer can encode it, else 'auto' (gpu-screen-recorder picks h264, or HEVC/AV1
    when the screen is larger than h264 allows, like 5120 x 2160)."""
    codec = settings.get("codec", "auto")
    if codec == "auto" or info is None or not info.ok or codec not in info.codecs:
        return "auto"
    return codec


def build_args(settings: dict, info: Info | None, mode: str, output: Path | None = None,
               mem_mb: int | None = None) -> list[str]:
    """The gpu-screen-recorder command. mode 'replay': the replay buffer (replay_storage: in RAM or on disk), saved
    with SIGUSR1, and a regular recording inside the same capture session with SIGRTMIN (-ro: one screen permission
    for both). mode 'record': a plain recording to output (stopped with SIGINT), with CPU encoding as the fallback.
    mem_mb: the computer's memory (None: read /proc/meminfo)."""
    folder = captures_folder(settings)
    args = [GSR, "-w", "portal", "-restore-portal-session", "yes", "-portal-session-token-filepath", str(token_path()),
            "-c", "mp4", "-k", codec_arg(settings, info), "-q", QUALITY[settings["quality"]],
            "-f", str(settings["fps"]), "-cursor", "yes" if settings["cursor"] else "no"]
    audio = audio_arg(settings)
    if audio:
        args += ["-a", audio]
    if mode == "replay":
        args += ["-r", str(settings["seconds"]), "-replay-storage", replay_storage(settings, info, mem_mb),
                 "-ro", str(folder), "-o", str(folder)]
    else:
        args += ["-fallback-cpu-encoding", "yes", "-o", str(output or new_recording_path(folder))]
    args += ["-sc", HOOK, "-v", "no"]
    return args


def estimate_mb(settings: dict, info: Info | None = None) -> int:
    """The replay buffer's rough size in MB (bitrate x seconds), scaled to the largest screen --info reports
    (5120 x 2160 has three times the pixels of 1440p)."""
    scale = 1.0
    if info is not None and info.monitors:
        pixels = []
        for _name, size in info.monitors:
            w, _x, h = size.partition("x")
            if w.isdigit() and h.isdigit():
                pixels.append(int(w) * int(h))
        if pixels:
            scale = max(1.0, max(pixels) / (2560 * 1440))
    return round(MBIT[settings["quality"]] * settings["seconds"] / 8 * scale)


def mem_total_mb() -> int | None:
    """MemTotal from /proc/meminfo (BUGOS_PROC in tests), in MB; None when unknown."""
    try:
        for line in (Path(os.environ.get("BUGOS_PROC", "/proc")) / "meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def replay_storage(settings: dict, info: Info | None = None, mem_mb: int | None = None) -> str:
    """'ram' or 'disk' for -replay-storage: the setting, except that a buffer larger than RAM_SHARE of the memory
    goes to disk (10 minutes at Very high on a 5K screen does not fit in 16 GB beside a game)."""
    if settings.get("storage") == "disk":
        return "disk"
    mem_mb = mem_total_mb() if mem_mb is None else mem_mb
    if mem_mb and estimate_mb(settings, info) > mem_mb * RAM_SHARE:
        return "disk"
    return "ram"


# ---------------------------------------------------------------------------------------------- the state ---

def write_state(state: dict, path: Path | None = None) -> None:
    path = path or state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def read_state(path: Path | None = None) -> dict:
    """What the service last said: {'running', 'replay', 'recording', 'since', 'error', 'info', 'on_battery'}. A file of a service
    that is gone (its pid no longer runs) counts as not running."""
    path = path or state_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"running": False}
    if not isinstance(data, dict):
        return {"running": False}
    pid = data.get("pid")
    running = isinstance(pid, int) and pid > 0 and Path(f"/proc/{pid}").exists()
    data["running"] = running
    if not running:
        data["replay"] = data["recording"] = False
    return data


# ------------------------------------------------------------------------------------------------- texts ---

def length_text(seconds: int) -> str:
    """'1 second', '30 seconds', '1 minute', '3 minutes' (whole minutes: never more than it is)."""
    if seconds < 60:
        return t("1 seconde", "1 second") if seconds == 1 else t("{n} seconden", "{n} seconds").format(n=seconds)
    minutes = seconds // 60
    return t("1 minuut", "1 minute") if minutes == 1 else t("{n} minuten", "{n} minutes").format(n=minutes)


def short_length(seconds: int) -> str:
    """'15 s', '1 min' for the choices."""
    return f"{seconds} s" if seconds < 60 else f"{seconds // 60} min"


def duration_text(seconds: float) -> str:
    """'0:42', '4:12', '1:02:05' for a saved recording."""
    s = max(0, int(round(seconds)))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# --------------------------------------------------------------------------------------------- the journal ---

def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-captures). BUGOS_CAPTURES_LOG: also to this file (tests)."""
    extra = os.environ.get("BUGOS_CAPTURES_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog("bugos-captures", 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never stops a capture
        pass


def has_battery() -> bool:
    """A laptop (a system battery in /sys/class/power_supply), for the 'Record on battery power' row."""
    base = Path(os.environ.get("BUGOS_SYS", "/sys")) / "class" / "power_supply"
    try:
        for dev in base.iterdir():
            try:
                kind = (dev / "type").read_text().strip()
                scope = (dev / "scope").read_text().strip() if (dev / "scope").exists() else "System"
            except OSError:
                continue
            if kind == "Battery" and scope != "Device":
                return True
    except OSError:
        pass
    return False
