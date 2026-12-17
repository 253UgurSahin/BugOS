"""Console mode (beta): what Settings and the Start menu entry need to know, and the gamescope environment file.

No Qt: unit-tested in tools/test_console_settings.py. The page is bugos_settings_console (Settings > Apps and gaming >
Console mode); the Start menu entry (bugos-console-mode.desktop) runs 'bugos-settings --console-switch', which shows
the same confirm dialog.

Console mode is a separate session: Steam's controller UI (-gamepadui) in gamescope, started by gamescope-session-plus
(ChimeraOS, vendored in the image). This module never switches sessions itself; it only talks to the backend, and only
through these three commands:

    /usr/libexec/bugos-console switch console     end this session and sign in to Console mode (exit 0: on its way;
                                                  exit 3: not available here, with one line saying why on stdout)
    /usr/libexec/bugos-console status --json      one JSON object; read here: "autostart" (bool), "switching"
                                                  (bool: a switch is still under way), and optionally "available"
                                                  (bool) with "reason" (str) when the backend refuses
    /usr/libexec/bugos-console autostart on|off   start the PC in Console mode, or not (polkit asks for a password;
                                                  exit 126/127: the prompt was cancelled or not allowed)

What this module reads itself:
- Steam: Flathub com.valvesoftware.Steam (per user or system wide) or the steam rpm (/usr/bin/steam).
- The login screen: 'bugos-inlogscherm status' (sddm, plasma or anders). Console mode needs SDDM: with the Plasma
  Login fallback the one-shot session switch has nowhere to go.
- The graphics card: bugos_gpu (Nvidia gets a beta line: explicit sync stutter, gamescope #1626).
- The displays: 'kscreen-doctor -j' (bugos_config_scherm for the modes, bugos_display_hdr for HDR and VRR).
- The keyboard: ~/.config/kxkbrc ([Layout] LayoutList/VariantList with Use=true), else the system keyboard (localectl).

What it writes: ~/.config/environment.d/10-gamescope-session.conf, the file name Bazzite uses, so their documentation
applies. gamescope-session-plus sources every ~/.config/environment.d/*.conf as shell (set -a; . file), so every value
is checked against a strict pattern first. The variable names are upstream's:

    OUTPUT_CONNECTOR       the chosen display (gamescope --prefer-output)
    SCREEN_WIDTH/HEIGHT    the size gamescope drives it at (-W/-H): the display's native size (its preferred mode,
                           what KDE and Windows mark "recommended"), not the desktop's mode, unless Settings > Console
                           mode > Resolution picked another. gamescope runs games and Steam at the same size (no -w/-h:
                           the nested size follows the output), so a 21:9 display stays 21:9
    BUGOS_CONSOLE_RESOLUTION  empty: native (follows the display); WxH: the size chosen in Settings. Not read by
                           gamescope-session-plus; it lets a later change of display or monitor go back to native
    CUSTOM_REFRESH_RATES   the refresh rates the display has at that size (only passed on when gamescope knows the
                           option: 3.16.31 in Fedora 44 does not, upstream checks with gamescope_has_option)
    ADAPTIVE_SYNC          1 when VRR is on for the display, else empty: upstream tests '-n', so even 0 turns it on.
                           Always written: systemd's environment.d generator puts the file in the user manager at
                           sign-in and never unsets a key that is left out later, so "off" has to be an empty value
    ENABLE_GAMESCOPE_HDR   1 or 0 (upstream compares with "1"); off by default (RDNA 4 colour bugs, gamescope
                           #1967 and #2536). gamescope only sends HDR to a display that can show it.
    XKB_DEFAULT_LAYOUT     the BugOS keyboards, comma separated (else gamescope types US English)
    XKB_DEFAULT_VARIANT    the variants, comma separated; empty when none has one (always written, as above)

Every step goes to the journal with the tag bugos-console (journalctl -t bugos-console).
"""

from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path

import bugos_config as _c

TAG = "bugos-console"
BACKEND = "/usr/libexec/bugos-console"
STEAM_ID = "com.valvesoftware.Steam"
RPM_STEAM = Path("/usr/bin/steam")
ENV_NAME = "10-gamescope-session.conf"
RESOLUTION_KEY = "BUGOS_CONSOLE_RESOLUTION"
STORE_STEAM = f"appstream://{STEAM_ID}"
KSCREEN_TIME = 25            # seconds, as bugos_config_scherm.KSCREEN_TIJD
SWITCH_TIME = 120            # seconds the backend gets to end this session cleanly
UNAVAILABLE_EXIT = 3         # bugos-console: Console mode is not available here (the reason is on stdout)
MAX_LAYOUTS = 4              # xkb has four groups

# Reasons the page shows one line instead of its rows (see bugos_settings_console.reason_text).
NO_BACKEND, NO_STEAM, LOGIN_SCREEN, UNSUPPORTED = "no-backend", "no-steam", "login-screen", "unsupported"

_CONNECTOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
_LAYOUT = re.compile(r"[a-z0-9_]{1,32}")
_VARIANT = re.compile(r"[a-z0-9_-]{0,32}")
_VALUE = re.compile(r"[A-Za-z0-9_,.-]{0,128}")


def log(line: str, warning: bool = False) -> None:
    """One line for the journal (journalctl -t bugos-console). BUGOS_CONSOLE_LOG: also to this file (tests)."""
    extra = os.environ.get("BUGOS_CONSOLE_LOG")
    if extra:
        try:
            with open(extra, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    try:
        import syslog
        syslog.openlog(TAG, 0, syslog.LOG_USER)
        syslog.syslog(syslog.LOG_WARNING if warning else syslog.LOG_INFO, line)
    except Exception:  # noqa: BLE001  logging never stops a switch
        pass


def _run(*cmd: str, timeout: int = 15) -> tuple[int, str, str]:
    """(exit code, stdout, stderr); 127 when the program is not there."""
    found = os.access(cmd[0], os.X_OK) if os.path.isabs(cmd[0]) else shutil.which(cmd[0])
    if not found:
        return 127, "", ""
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


RUN = _run   # tests put a fake here


def _sample() -> dict:
    return _c._VB if _c.VOORBEELD else {}


# ------------------------------------------------------------------------------------------------- Steam ---

def flatpak_roots() -> list[Path]:
    return [Path.home() / ".local/share/flatpak", Path("/var/lib/flatpak")]


def steam_kind(roots: list[Path] | None = None, rpm: Path | None = None) -> str:
    """'flatpak' (Flathub, preferred), 'rpm' (/usr/bin/steam) or '' (no Steam)."""
    if _c.VOORBEELD:
        return str(_sample().get("console_steam", "flatpak"))
    roots = flatpak_roots() if roots is None else roots
    if any((r / "app" / STEAM_ID / "current").exists() for r in roots):
        return "flatpak"
    return "rpm" if (RPM_STEAM if rpm is None else rpm).exists() else ""


# ------------------------------------------------------------------------------------------ login screen ---

def read_login_screen(output: str) -> str:
    """'bugos-inlogscherm status' prints sddm, plasma or anders."""
    word = (output or "").strip().split("\n", 1)[0].strip()
    return word if word in ("sddm", "plasma") else "other"


def login_screen(run=None, unit: Path | None = None) -> str:
    """'sddm' (the BugOS login screen), 'plasma' (the Plasma Login fallback) or 'other'."""
    if _c.VOORBEELD:
        return str(_sample().get("console_login", "sddm"))
    code, out, _err = (run or RUN)("bugos-inlogscherm", "status")
    if code == 0:
        return read_login_screen(out)
    # Without bugos-inlogscherm: where display-manager.service points, as that script reads it.
    try:
        target = os.readlink(unit or Path("/etc/systemd/system/display-manager.service"))
    except OSError:
        return "other"
    return "sddm" if target.endswith("sddm.service") else "plasma" if target.endswith("plasmalogin.service") else "other"


# ---------------------------------------------------------------------------------------------- graphics ---

def graphics_card() -> tuple[str, str]:
    """(vendor, name) of the card Console mode runs on: the one the Graphics card page opens on (bugos_gpu)."""
    try:
        import bugos_gpu as gpu
        found = gpu.cards()
        slot = gpu.default_slot(found)
        card = next((c for c in found if c.slot == slot), None)
    except Exception as e:  # noqa: BLE001  (no sysfs, no PCI ids: the page still works)
        log(f"graphics card unknown: {e}", warning=True)
        return "", ""
    return (card.vendor, card.full_name) if card else ("", "")


# ---------------------------------------------------------------------------------------------- displays ---

@dataclass
class Display:
    """A connected display as gamescope will drive it."""
    name: str                  # the connector, e.g. DP-1
    width: int
    height: int
    hz: float
    rates: list[int] = field(default_factory=list)   # refresh rates at this size, rounded
    vrr: str | None = None     # 'never' | 'automatic' | 'always', None: no VRR
    hdr_capable: bool = False
    hdr_on: bool = False
    primary: bool = False
    enabled: bool = True
    native: tuple[int, int] = (0, 0)     # the preferred mode's size ("recommended"); Console mode's default
    modes: list[tuple[int, int, float]] = field(default_factory=list)   # every mode: (width, height, Hz)
    preferred_hz: float = 0.0            # the preferred mode's rate (gamescope takes the first mode of a size)
    desktop: tuple[int, int] = (0, 0)    # the desktop's mode now, for the journal only

    @property
    def mode_text(self) -> str:
        return f"{self.width} × {self.height}, {round(self.hz)} Hz" if self.width and self.height else ""

    @property
    def size_text(self) -> str:
        return f"{self.width} × {self.height}" if self.width and self.height else ""

    @property
    def sizes(self) -> list[tuple[int, int]]:
        """Every size the display has, the largest first."""
        return sorted({(w, h) for w, h, _hz in self.modes}, key=lambda s: (s[0] * s[1], s[0]), reverse=True)

    @property
    def is_native(self) -> bool:
        return (self.width, self.height) == self.native

    @property
    def vrr_on(self) -> bool:
        return self.vrr in ("automatic", "always")


def at_size(display: Display, width: int, height: int) -> Display:
    """The display driven at this size: its rates there, and the rate gamescope will most likely pick (the preferred
    mode's at the native size, else the highest). A size the display does not have gives its native size."""
    if (width, height) not in display.sizes:
        width, height = display.native
    hzs = [hz for w, h, hz in display.modes if (w, h) == (width, height) and hz > 0]
    rates = sorted({round(hz) for hz in hzs})
    if (width, height) == display.native and display.preferred_hz > 0:
        hz = display.preferred_hz
    else:
        hz = max(hzs, default=0.0)
    return replace(display, width=width, height=height, hz=hz, rates=rates)


def read_displays(json_text: str) -> list[Display]:
    """From 'kscreen-doctor -j': the connected displays, the primary one first, each at its native size (the preferred
    mode's; without one the current mode's, else the largest). Not the desktop's mode: a desktop set to a lower
    resolution must not shrink Console mode. A display that is off on the desktop is offered too (gamescope can light
    it up)."""
    import bugos_config_scherm as cs
    import bugos_display_hdr as hdr

    colours = hdr.read_screens(json_text)
    found: list[Display] = []
    for s in cs.lees_beeldschermen(json_text):
        if not _CONNECTOR.fullmatch(s.naam):
            continue
        preferred = s.stand(s.voorkeur_id)
        current = s.stand()
        largest = max(s.standen, key=lambda m: (m.breed * m.hoog, m.breed, m.hz), default=None)
        native = preferred or current or largest
        if native is None:
            continue
        c = colours.get(s.naam)
        d = Display(s.naam, native.breed, native.hoog, native.hz, [], c.vrr if c else None,
                    bool(c and c.hdr_capable), bool(c and c.hdr_on), s.hoofd, s.aan,
                    native=(native.breed, native.hoog), modes=[(m.breed, m.hoog, m.hz) for m in s.standen],
                    preferred_hz=preferred.hz if preferred is not None else 0.0,
                    desktop=(current.breed, current.hoog) if current is not None and s.aan else (0, 0))
        found.append(at_size(d, *d.native))
    found.sort(key=lambda d: (not d.primary, not d.enabled))
    return found


def parse_size(text: str) -> tuple[int, int] | None:
    """'5120x2160' -> (5120, 2160); anything else (empty: native) -> None."""
    m = re.fullmatch(r"([1-9][0-9]{2,4})x([1-9][0-9]{2,4})", text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def with_resolution(display: Display | None, size: tuple[int, int] | None) -> Display | None:
    """The display at the chosen size when it still has it, else at its native size."""
    if display is None:
        return None
    return at_size(display, *size) if size else at_size(display, *display.native)


# The owner's PC for the preview (BUGOS_INSTELLINGEN_VOORBEELD) and the screenshots: a 5120x2160 165 Hz HDR OLED on
# DisplayPort; with BUGOS_VB_SCHERMEN=2 also a 4K TV on HDMI (switched off on the desktop).
def _mode(mode_id: str, width: int, height: int, hz: float) -> dict:
    return {"id": mode_id, "name": f"{width}x{height}@{round(hz)}", "refreshRate": hz,
            "size": {"width": width, "height": height}}


SAMPLE_OLED = {"id": 1, "name": "DP-1", "type": 14, "connected": True, "enabled": True, "priority": 1,
               "pos": {"x": 0, "y": 0}, "scale": 2, "rotation": 1, "currentModeId": "1", "preferredModes": ["1"],
               "size": {"width": 5120, "height": 2160},
               "modes": [_mode("1", 5120, 2160, 164.9), _mode("2", 5120, 2160, 144.0), _mode("3", 5120, 2160, 120.0),
                         _mode("4", 5120, 2160, 59.98), _mode("5", 3840, 2160, 60.0)],
               "vrrPolicy": 2, "hdr": False, "sdr-brightness": 250, "wcg": False}
SAMPLE_TV = {"id": 2, "name": "HDMI-A-1", "type": 6, "connected": True, "enabled": False, "priority": 0,
             "pos": {"x": 5120, "y": 0}, "scale": 1, "rotation": 1, "currentModeId": "", "preferredModes": ["12"],
             "size": {"width": 3840, "height": 2160},
             "modes": [_mode("11", 3840, 2160, 120.0), _mode("12", 3840, 2160, 60.0)], "vrrPolicy": 0}


def sample_kscreen() -> str:
    outputs = [SAMPLE_OLED, SAMPLE_TV] if os.environ.get("BUGOS_VB_SCHERMEN") == "2" else [SAMPLE_OLED]
    return json.dumps(_sample().get("console_kscreen", {"outputs": outputs}))


def displays(run=None) -> list[Display]:
    if _c.VOORBEELD:
        return read_displays(sample_kscreen())
    code, out, err = (run or RUN)("kscreen-doctor", "-j", timeout=KSCREEN_TIME)
    if code != 0:
        log(f"kscreen-doctor -j failed ({code}): {err.strip()[:200]}", warning=True)
        return []
    return read_displays(out)


def pick_display(found: list[Display], wanted: str = "") -> Display | None:
    """The display the user chose (OUTPUT_CONNECTOR) when it is still there, else the primary one."""
    return next((d for d in found if d.name == wanted), None) or (found[0] if found else None)


# ---------------------------------------------------------------------------------------------- keyboard ---

def read_kxkbrc(text: str) -> list[tuple[str, str]]:
    """[(layout, variant)] from kxkbrc ([Layout] Use=true, LayoutList, VariantList); [] when not set."""
    group, values = "", {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            group = line[1:-1]
        elif group == "Layout" and "=" in line:
            key, value = (x.strip() for x in line.split("=", 1))
            values[key] = value
    if values.get("Use", "false").lower() != "true":
        return []
    layouts = [x.strip() for x in values.get("LayoutList", "").split(",")] if values.get("LayoutList") else []
    variants = [x.strip() for x in values.get("VariantList", "").split(",")] if values.get("VariantList") else []
    variants += [""] * (len(layouts) - len(variants))
    return [(lay, var) for lay, var in zip(layouts, variants) if lay]


def kxkbrc_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "kxkbrc"


def keyboards(run=None) -> list[tuple[str, str]]:
    """The BugOS keyboards (Settings > Keyboard), first one first; else the system keyboard; else []."""
    if _c.VOORBEELD:
        return [tuple(x) for x in _sample().get("console_keyboards", [("us", "intl")])]
    try:
        found = read_kxkbrc(kxkbrc_path().read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        found = []
    if found:
        return found
    code, out, _err = (run or RUN)("localectl", "status")
    if code != 0:
        return []
    import bugos_config_account as ca
    system = ca.lees_localectl_alles(out)
    layouts = [x.strip() for x in system["layout"].split(",") if x.strip()]
    variants = [x.strip() for x in system["variant"].split(",")]
    variants += [""] * (len(layouts) - len(variants))
    return list(zip(layouts, variants))


# ------------------------------------------------------------------------------------- environment file ---

def env_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "environment.d" / ENV_NAME


HEADER = ("# Console mode: written by BugOS Settings > Apps and gaming > Console mode. Read by gamescope-session-plus\n"
          "# (and by systemd at sign-in). Changes here are overwritten the next time you switch from Settings.\n")


def env_values(display: Display | None, hdr_on: bool, keys: list[tuple[str, str]]) -> dict[str, str]:
    """What goes in the file, in upstream's variable names. Nothing that is not safe to source as shell."""
    values: dict[str, str] = {}
    if display is not None and _CONNECTOR.fullmatch(display.name):
        values["OUTPUT_CONNECTOR"] = display.name
        if display.width > 0 and display.height > 0:
            values["SCREEN_WIDTH"] = str(int(display.width))
            values["SCREEN_HEIGHT"] = str(int(display.height))
        rates = [r for r in display.rates if 0 < r <= 1000] or ([round(display.hz)] if display.hz > 0 else [])
        if rates:
            values["CUSTOM_REFRESH_RATES"] = ",".join(str(r) for r in rates)
        values["ADAPTIVE_SYNC"] = "1" if display.vrr_on else ""
        # Empty: native, so a new monitor or another display gets its own native size; WxH: chosen in Settings.
        chosen = display.width > 0 and display.native != (0, 0) and not display.is_native
        values[RESOLUTION_KEY] = f"{int(display.width)}x{int(display.height)}" if chosen else ""
    # The user's choice as it is: on a display without HDR gamescope stays SDR by itself, and the choice is kept for
    # when the HDR display is chosen again.
    values["ENABLE_GAMESCOPE_HDR"] = "1" if hdr_on else "0"
    keys = [(lay, var) for lay, var in keys if _LAYOUT.fullmatch(lay) and _VARIANT.fullmatch(var)][:MAX_LAYOUTS]
    if keys:
        values["XKB_DEFAULT_LAYOUT"] = ",".join(lay for lay, _var in keys)
        values["XKB_DEFAULT_VARIANT"] = ",".join(var for _lay, var in keys) if any(var for _lay, var in keys) else ""
    return values


def env_text(values: dict[str, str]) -> str:
    return HEADER + "".join(f"{k}={v}\n" for k, v in values.items() if _VALUE.fullmatch(v))


def read_env(path: Path | None = None) -> dict[str, str]:
    """KEY=VALUE lines of the file (comments and odd lines skipped)."""
    try:
        lines = (path or env_file()).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return {}
    values: dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def write_env(values: dict[str, str], path: Path | None = None) -> bool:
    """Write the file atomically (a .new file, then rename). True when it now holds exactly these values."""
    path = path or env_file()
    tmp = path.with_name(path.name + ".new")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(env_text(values), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        log(f"could not write {path}: {e}", warning=True)
        tmp.unlink(missing_ok=True)
        return False
    ok = read_env(path) == {k: v for k, v in values.items() if _VALUE.fullmatch(v)}
    log(f"wrote {path.name}: " + " ".join(f"{k}={v}" for k, v in values.items()), warning=not ok)
    return ok


def saved_resolution(path: Path | None = None) -> tuple[int, int] | None:
    """The size chosen in Settings for the saved display; None: native."""
    v = dict(_sample().get("console_env", {})) if _c.VOORBEELD and path is None else read_env(path)
    return parse_size(v.get(RESOLUTION_KEY, ""))


def saved_choice(path: Path | None = None) -> tuple[str, bool]:
    """(display, HDR on) as the file holds them; ('', False) without a file (HDR is off by default)."""
    v = dict(_sample().get("console_env", {})) if _c.VOORBEELD and path is None else read_env(path)
    return v.get("OUTPUT_CONNECTOR", ""), v.get("ENABLE_GAMESCOPE_HDR") == "1"


# ----------------------------------------------------------------------------------------------- backend ---

def backend_present() -> bool:
    return _c.VOORBEELD or os.access(BACKEND, os.X_OK)


def read_status(output: str) -> dict:
    try:
        data = json.loads(output or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def backend_status(run=None) -> dict:
    """'bugos-console status --json', or {} when it cannot be read."""
    if _c.VOORBEELD:
        return {"autostart": bool(_sample().get("console_autostart", False))}
    code, out, err = (run or RUN)(BACKEND, "status", "--json")
    if code != 0:
        log(f"status --json failed ({code}): {err.strip()[:200]}", warning=True)
        return {}
    return read_status(out)


# The backend's reason words ('bugos-console status --json'): the same hidden states as the page's own checks.
BACKEND_REASONS = {"no-steam": NO_STEAM, "login-screen": LOGIN_SCREEN, "no-gamescope": NO_BACKEND}


def backend_reason(word) -> str:
    """The page's reason for the backend's 'reason' word; UNSUPPORTED for anything else."""
    return BACKEND_REASONS.get(word, UNSUPPORTED) if isinstance(word, str) else UNSUPPORTED


def passwordless(run=None, user: str | None = None) -> bool:
    """Does this account sign in without a password already (Settings > Sign-in options, bugos-login)?"""
    if _c.VOORBEELD:
        return bool(_sample().get("console_passwordless", False))
    code, out, _err = (run or RUN)("bugos-login", "status", user or getpass.getuser())
    return code == 0 and out.strip() == "aan"


@dataclass
class State:
    """Everything the page and the Start menu entry show."""
    reason: str = ""                     # '' (available) or one of NO_BACKEND, NO_STEAM, LOGIN_SCREEN, UNSUPPORTED
    steam: str = ""                      # 'flatpak' | 'rpm' | ''
    login: str = ""
    vendor: str = ""                     # 'amd' | 'nvidia' | 'intel' | ''
    card: str = ""
    displays: list[Display] = field(default_factory=list)
    display: Display | None = None       # the chosen one
    hdr_on: bool = False
    autostart: bool = False
    passwordless: bool = False

    @property
    def available(self) -> bool:
        return not self.reason

    @property
    def nvidia(self) -> bool:
        return self.vendor == "nvidia"


def availability(run=None) -> tuple[str, str, str]:
    """(reason, steam, login screen): the cheap checks, before anything else is read."""
    if not backend_present():
        return NO_BACKEND, "", ""
    steam = steam_kind()
    if not steam:
        return NO_STEAM, steam, ""
    login = login_screen(run)
    if login != "sddm":
        return LOGIN_SCREEN, steam, login
    return "", steam, login


def read_state(run=None) -> State:
    """The state for the page (runs off the UI thread: kscreen-doctor can take seconds)."""
    reason, steam, login = availability(run)
    state = State(reason=reason, steam=steam, login=login)
    if reason:
        log(f"not available: {reason} (steam={steam or 'none'}, login screen={login or 'unknown'})")
        return state
    status = backend_status(run)
    if status.get("available") is False:
        state.reason = backend_reason(status.get("reason"))
        log(f"backend says not available: {status.get('reason', '')}")
        return state
    state.autostart = status.get("autostart") is True or status.get("autostart") == "on"
    state.vendor, state.card = graphics_card()
    state.displays = displays(run)
    wanted, state.hdr_on = saved_choice()
    display = pick_display(state.displays, wanted)
    state.display = with_resolution(display, saved_resolution() if display and display.name == wanted else None)
    state.passwordless = passwordless(run)
    return state


# The display part of the file: kept as it is when the displays cannot be read now.
DISPLAY_KEYS = ("OUTPUT_CONNECTOR", "SCREEN_WIDTH", "SCREEN_HEIGHT", "CUSTOM_REFRESH_RATES", "ADAPTIVE_SYNC",
                RESOLUTION_KEY)


def prepare(display_name: str | None = None, hdr_on: bool | None = None, run=None,
            resolution: tuple[int, int] | str | None = None) -> bool:
    """Write the environment file from what the computer says now: the chosen display at its native size (or the
    size chosen in Settings), its VRR, the HDR choice and the keyboard. None keeps the saved choice; resolution ""
    is native again. Another display starts at its native size. Before every switch and after every change on the
    page. When the displays cannot be read (kscreen-doctor failed or timed out), the saved display stays as it is."""
    wanted, saved_hdr = saved_choice()
    found = displays(run)
    display = pick_display(found, wanted if display_name is None else display_name)
    if resolution is None:
        size = saved_resolution() if display is not None and display.name == wanted else None
    else:
        size = resolution or None
    display = with_resolution(display, size)
    if display is not None:
        if size and (display.width, display.height) != size:
            log(f"{display.name} has no {size[0]}x{size[1]} mode any more; using its native size", warning=True)
        log(f"display {display.name}: {display.width}x{display.height}"
            f" ({'native' if display.is_native else 'chosen'}; native {display.native[0]}x{display.native[1]},"
            f" desktop {display.desktop[0]}x{display.desktop[1]}), rates {display.rates}")
    hdr = saved_hdr if hdr_on is None else hdr_on
    values = env_values(display, hdr, keyboards(run))
    if display is None:
        saved = dict(_sample().get("console_env", {})) if _c.VOORBEELD else read_env()
        kept = {k: saved[k] for k in DISPLAY_KEYS if k in saved and _VALUE.fullmatch(saved[k])}
        if kept:
            log(f"displays unknown; keeping the saved display {kept.get('OUTPUT_CONNECTOR', '')}".rstrip(),
                warning=True)
            values = {**kept, **values}
    if _c.VOORBEELD:
        _sample()["console_env"] = values
        return True
    return write_env(values)


def switch(run=None) -> tuple[bool, str]:
    """Write the file and ask the backend to switch. (True, '') when the switch is on its way (this session ends)."""
    if _c.VOORBEELD:
        prepare(run=run)
        return True, ""
    prepare(run=run)
    log("switch to Console mode requested")
    code, out, err = (run or RUN)(BACKEND, "switch", "console", timeout=SWITCH_TIME)
    if code != 0:
        log(f"switch console failed ({code}): {(err or out).strip()[:300]}", warning=True)
        # Exit 3: not available here; the backend prints one translated line saying why.
        return False, first_line(out) if code == UNAVAILABLE_EXIT else ""
    return True, ""


def first_line(text: str) -> str:
    return next((x.strip() for x in (text or "").splitlines() if x.strip()), "")[:200]


NOT_ALLOWED = (126, 127)     # pkexec: the password prompt was cancelled (126) or not allowed (127)


def set_autostart(on: bool, run=None) -> bool | None:
    """Start the PC in Console mode (on) or on the desktop (off). Turning it on writes the file first, so the first
    start already has the right display. True: done; None: the password prompt was cancelled or not allowed (the
    user's answer, not an error); False: it failed."""
    if _c.VOORBEELD:
        _sample()["console_autostart"] = on
        return True
    if not backend_present():
        return False
    if on:
        prepare(run=run)
    code, _out, err = (run or RUN)(BACKEND, "autostart", "on" if on else "off", timeout=SWITCH_TIME)
    if code in NOT_ALLOWED:
        log(f"autostart {'on' if on else 'off'}: permission not given ({code})")
        return None
    log(f"autostart {'on' if on else 'off'}: " + ("done" if code == 0 else f"failed ({code}): {err.strip()[:200]}"),
        warning=code != 0)
    return code == 0


def switch_pending(run=None) -> bool:
    """Is a switch that was started still under way ('switching' in status --json)? False when it cannot be read."""
    if _c.VOORBEELD:
        return bool(_sample().get("console_switching", False))
    return backend_status(run).get("switching") is True
