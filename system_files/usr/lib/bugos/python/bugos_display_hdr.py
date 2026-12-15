"""HDR, SDR brightness and variable refresh rate (VRR) per screen, through kscreen-doctor. No Qt: unit-tested in
tools/test_settings_gaming.py.

What kscreen-doctor (libkscreen 6.8.4, the version in the BugOS image) does, read from its source and --help:

- 'kscreen-doctor -j' lists every output. libkscreen's ConfigSerializer only writes a key when the output has the
  matching capability, so the keys themselves say what a screen can do:
    "hdr" (bool) and "sdr-brightness" (int, nits)   only with Capability::HighDynamicRange
    "wcg" (bool)                                     only with Capability::WideColorGamut
    "vrrPolicy" (int: 0 never, 1 always, 2 automatic) only with Capability::Vrr
  KDE's own display settings offer HDR only when a screen has both HDR and wide colour gamut; so do we.
- Setting: 'output.<name>.hdr.enable|disable', 'output.<name>.sdr-brightness.<50..10000>' and
  'output.<name>.vrrpolicy.never|always|automatic'. A value it does not accept exits with code 9 (message on stderr);
  a change KWin refuses still exits with 0 and prints 'applying config failed!' on stdout. So we only send values
  from fixed lists, and read the outputs back afterwards to see whether the change is really there.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass

import bugos_config as _c
from bugos_base import t

KSCREEN_TIME = 25            # seconds, as bugos_config_scherm.KSCREEN_TIJD (kscreen-doctor -j took 12 s in the VM)
REREAD_WAIT = 0.7            # seconds between two read-backs (KWin can be a moment late; tests set 0)

# The order KDE shows them in, and the numbers in 'kscreen-doctor -j' (KScreen::Output::VrrPolicy).
VRR_POLICIES = ("never", "automatic", "always")
VRR_FROM_NUMBER = {0: "never", 1: "always", 2: "automatic"}

# SDR brightness: how bright ordinary (non-HDR) content is while HDR is on, in nits. The slider shows 0-100 % like
# Windows ('SDR content brightness'), which maps 0..100 to 80..480 nits. KWin's own default is 200 nits.
SDR_MIN_NITS, SDR_MAX_NITS, SDR_DEFAULT_NITS = 80, 480, 200


@dataclass
class ScreenColor:
    """What one screen can do and how it is set now (HDR, SDR brightness, VRR)."""
    name: str                   # the connector, e.g. DP-1
    enabled: bool
    hdr_capable: bool
    hdr_on: bool
    sdr_nits: int | None        # None: no HDR on this screen
    vrr_capable: bool
    vrr: str | None             # 'never' | 'automatic' | 'always', None: no VRR on this screen


def _number(value, default: int | None = None) -> int | None:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def read_screens(json_text: str) -> dict[str, ScreenColor]:
    """From 'kscreen-doctor -j': the connected screens by connector name. Odd output gives an empty dict."""
    try:
        data = json.loads(json_text or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("outputs"), list):
        return {}
    screens: dict[str, ScreenColor] = {}
    for o in data["outputs"]:
        if not isinstance(o, dict) or not o.get("name") or not o.get("connected", True):
            continue
        name = str(o["name"])
        # "enabled" is only written when the screen can be turned off (Capability::Disable); a screen that cannot,
        # is on.
        enabled = bool(o.get("enabled", True))
        hdr_capable = isinstance(o.get("hdr"), bool) and isinstance(o.get("wcg"), bool)
        nits = _number(o.get("sdr-brightness")) if hdr_capable else None
        vrr = VRR_FROM_NUMBER.get(_number(o.get("vrrPolicy"), -1)) if "vrrPolicy" in o else None
        screens[name] = ScreenColor(name=name, enabled=enabled, hdr_capable=hdr_capable,
                                    hdr_on=hdr_capable and o.get("hdr") is True, sdr_nits=nits,
                                    vrr_capable=vrr is not None, vrr=vrr)
    return screens


def hdr_screen_present(screens: dict[str, ScreenColor] | None) -> bool:
    """Is there a screen that is on and can show HDR (or has HDR on)? Then 'HDR in games' makes sense."""
    return any(s.enabled and (s.hdr_capable or s.hdr_on) for s in (screens or {}).values())


# ---------------------------------------------------------------------------------------- SDR brightness ---

def nits_to_percent(nits: int | None) -> int:
    """80 nits -> 0 %, 480 nits -> 100 % (Windows' scale); outside that range it sticks to the end."""
    if nits is None:
        nits = SDR_DEFAULT_NITS
    p = round((nits - SDR_MIN_NITS) * 100 / (SDR_MAX_NITS - SDR_MIN_NITS))
    return max(0, min(100, p))


def percent_to_nits(percent: int) -> int:
    percent = max(0, min(100, int(percent)))
    return round(SDR_MIN_NITS + percent * (SDR_MAX_NITS - SDR_MIN_NITS) / 100)


# ------------------------------------------------------------------------------------------- the steps ---

_NAME = r"(?!-)[A-Za-z0-9_-]+"   # kscreen-doctor splits on '.', so a name cannot hold a dot
_STEP = re.compile(r"output\.(" + _NAME + r")\.(hdr\.(?:enable|disable)|sdr-brightness\.(\d{2,3})|"
                   r"vrrpolicy\.(?:never|always|automatic))")


def valid_step(step: str) -> bool:
    """Only steps BugOS builds itself, with values from fixed lists (SDR brightness 80..480 nits)."""
    if not isinstance(step, str):
        return False
    m = _STEP.fullmatch(step)
    if m is None:
        return False
    return m.group(3) is None or SDR_MIN_NITS <= int(m.group(3)) <= SDR_MAX_NITS


def hdr_step(name: str, on: bool) -> str:
    return f"output.{name}.hdr.{'enable' if on else 'disable'}"


def sdr_step(name: str, nits: int) -> str:
    return f"output.{name}.sdr-brightness.{max(SDR_MIN_NITS, min(SDR_MAX_NITS, int(nits)))}"


def vrr_step(name: str, policy: str) -> str:
    if policy not in VRR_POLICIES:
        raise ValueError(policy)
    return f"output.{name}.vrrpolicy.{policy}"


def _parse(step: str) -> tuple[str, str, str]:
    """'output.DP-1.hdr.enable' -> ('DP-1', 'hdr', 'enable')."""
    _o, name, kind, value = step.split(".", 3)
    return name, kind, value


def applied(steps: list[str], screens: dict[str, ScreenColor]) -> bool:
    """Is everything now as the steps said? (kscreen-doctor's exit code does not tell.)"""
    for step in steps:
        name, kind, value = _parse(step)
        s = screens.get(name)
        if s is None:
            return False
        if kind == "hdr" and s.hdr_on != (value == "enable"):
            return False
        if kind == "sdr-brightness" and (s.sdr_nits is None or abs(s.sdr_nits - int(value)) > 2):
            return False
        if kind == "vrrpolicy" and s.vrr != value:
            return False
    return True


# ------------------------------------------------------------------------------------ reading and applying ---

def _run(*cmd: str, timeout: int = KSCREEN_TIME) -> tuple[int, str]:
    """Run a command; (code, stdout and stderr together). kscreen-doctor warns on stderr."""
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, ""
    except (OSError, subprocess.SubprocessError):
        return 1, ""


RUN = _run   # tests put a fake kscreen-doctor here


def _preview_outputs() -> list[dict]:
    """Preview mode (BUGOS_INSTELLINGEN_VOORBEELD): the screens of bugos_config_scherm's preview, with HDR and VRR.
    The laptop panel can do both (an OLED laptop), the TV only HDR. BUGOS_VB_HDR=0: no HDR or VRR anywhere."""
    outputs = _c._VB["kscreen"]["outputs"]
    if os.environ.get("BUGOS_VB_HDR") != "0":
        for o in outputs:
            if "hdr" not in o and o.get("name") == "eDP-1":
                o.update({"hdr": False, "sdr-brightness": SDR_DEFAULT_NITS, "wcg": False, "vrrPolicy": 2})
            elif "hdr" not in o and o.get("name") == "HDMI-A-1":
                o.update({"hdr": False, "sdr-brightness": SDR_DEFAULT_NITS, "wcg": False})
    return outputs


def _apply_preview(steps: list[str]) -> None:
    outputs = {o["name"]: o for o in _preview_outputs()}
    for step in steps:
        name, kind, value = _parse(step)
        o = outputs.get(name)
        if o is None:
            continue
        if kind == "hdr":
            o["hdr"] = value == "enable"
        elif kind == "sdr-brightness":
            o["sdr-brightness"] = int(value)
        elif kind == "vrrpolicy":
            o["vrrPolicy"] = {v: k for k, v in VRR_FROM_NUMBER.items()}[value]


def read_doc():
    """'kscreen-doctor -j' as it is (normally a dict), or None when kscreen-doctor is missing or does not answer. Also used by
    bugos_game_settings, which hands it to bugos_scope."""
    if _c.VOORBEELD:
        return {"outputs": _preview_outputs()}
    code, out = RUN("kscreen-doctor", "-j")
    if code != 0:
        return None
    # -j prints the JSON on stdout (first in 'out'); a Qt warning on stderr follows it. Take the one JSON object.
    start = out.find("{")
    if start < 0:
        return None
    try:
        data, _end = json.JSONDecoder().raw_decode(out[start:])
    except ValueError:
        return None
    return data


def read() -> dict[str, ScreenColor] | None:
    """The screens now; None when kscreen-doctor is missing or does not answer."""
    data = read_doc()
    return None if data is None else read_screens(json.dumps(data))


@dataclass
class Result:
    ok: bool
    reason: str = ""            # '', 'invalid', 'missing', 'refused', 'not_applied', 'no_answer'


def apply(steps: list[str]) -> Result:
    """Give the steps to kscreen-doctor and read back whether they are really there."""
    if not steps:
        return Result(True)
    if not all(valid_step(s) for s in steps):
        return Result(False, "invalid")
    if _c.VOORBEELD:
        _apply_preview(steps)
        return Result(True)
    code, out = RUN("kscreen-doctor", *steps)
    if code == 127:
        return Result(False, "missing")
    if code == 124:
        return Result(False, "no_answer")
    low = out.lower()
    if code != 0 or "failed" in low or "wrong input" in low or "unable to parse" in low:
        return Result(False, "refused")
    for attempt in range(3):
        if attempt:
            time.sleep(REREAD_WAIT)
        screens = read()
        if screens is not None and applied(steps, screens):
            return Result(True)
    return Result(False, "not_applied")


def failure_text(reason: str) -> str:
    """What went wrong, in plain words."""
    if reason == "missing":
        return t("Dat lukte niet: het onderdeel voor schermen (kscreen-doctor) ontbreekt. Herstel BugOS onder Updates.",
                 "That did not work: the display tool (kscreen-doctor) is missing. Repair BugOS under Updates.")
    if reason == "no_answer":
        return t("Dat lukte niet: het scherm reageerde niet op tijd. Probeer het zo nog eens.",
                 "That did not work: the display did not answer in time. Try again in a moment.")
    if reason in ("refused", "not_applied"):
        return t("Je scherm nam dit niet aan. Zit het aan met DisplayPort of HDMI 2.1, en staat HDR of FreeSync aan "
                 "in het menu van het scherm zelf?",
                 "Your screen did not accept this. Is it connected with DisplayPort or HDMI 2.1, and is HDR or "
                 "FreeSync on in the screen's own menu?")
    return t("Dat lukte niet. Probeer het nog eens.", "That did not work. Try again.")
