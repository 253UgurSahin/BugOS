"""bugos-scope: run a game in gamescope, sized for the screen you play on.

The flags come from the screen as KDE has it right now (kscreen-doctor -j, the same data as Settings > Display):

  -W/-H   the screen's resolution (width and height swapped on a screen turned a quarter)
  -r      its refresh rate
  --adaptive-sync   when VRR is on for that screen (vrrPolicy Always or Automatic)
  --hdr-enabled     when HDR is on for that screen
  -f      fullscreen

and, only when you ask for it, a lower render size that gamescope scales up with FSR 1 (-w/-h -F fsr): a size
(3440x1440), a percentage (67%) or a preset (quality, balanced, performance, ultra-performance; the FSR ratios 1.5,
1.7, 2 and 3).

Everything here is pure (no programs are run) so tools/test_gaming.py can check it. The script
/usr/bin/bugos-scope reads the screen, calls build() and runs the result.
"""

from __future__ import annotations

import math
import shlex
from dataclasses import dataclass, field

# kscreen-doctor -j (libkscreen ConfigSerializer): "vrrPolicy" is KScreen::Output::VrrPolicy (Never 0, Always 1,
# Automatic 2) and is only there when the screen can do VRR; "hdr" is only there when it can do HDR.
# "rotation" is KScreen::Output::Rotation: None 1, Left 2, Inverted 4, Right 8.
VRR_ON = (1, 2)
QUARTER_TURN = (2, 8)

# FSR 1's own ratios: render size = screen size / ratio.
PRESETS = {"quality": 1.5, "balanced": 1.7, "performance": 2.0, "ultra-performance": 3.0}


@dataclass
class Screen:
    name: str
    width: int
    height: int
    refresh: float
    hdr: bool = False
    vrr: bool = False


@dataclass
class Options:
    render: str = ""            # "", "3440x1440", "67%" or a preset name
    output: str = ""            # a screen by name (DP-1); empty: the main screen
    hdr: bool | None = None     # None: as the screen is
    vrr: bool | None = None
    fps: int = 0                # a frame limit (gamescope --framerate-limit); 0: none
    extra: list[str] = field(default_factory=list)   # more gamescope arguments, as they are
    off: bool = False           # no gamescope at all (BUGOS_SCOPE_OFF=1)
    dry_run: bool = False
    steam_options: bool = False
    help: bool = False
    warnings: list[str] = field(default_factory=list)   # settings that were ignored, for stderr (never fatal)


class UsageError(ValueError):
    pass


def _number(value, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default   # 'inf' and 'nan' are numbers for Python


def screens(doc: dict) -> list[Screen]:
    """kscreen-doctor -j -> the screens that are on, the main screen (priority 1) first."""
    found: list[tuple[int, Screen]] = []
    outputs = doc.get("outputs") if isinstance(doc, dict) else None
    for o in outputs if isinstance(outputs, list) else []:
        if not isinstance(o, dict) or not o.get("enabled") or not o.get("connected", True):
            continue
        mode = next((m for m in o.get("modes") or []
                     if isinstance(m, dict) and str(m.get("id")) == str(o.get("currentModeId"))), None)
        if not mode:
            continue
        size = mode.get("size") or {}
        width, height = int(_number(size.get("width"))), int(_number(size.get("height")))
        if width <= 0 or height <= 0:
            continue
        if o.get("rotation") in QUARTER_TURN:
            width, height = height, width
        priority = int(_number(o.get("priority"), 99)) or 99
        found.append((priority, Screen(name=str(o.get("name") or ""), width=width, height=height,
                                       refresh=_number(mode.get("refreshRate")), hdr=o.get("hdr") is True and o.get("wcg") is not False,
                                       vrr=o.get("vrrPolicy") in VRR_ON)))
    found.sort(key=lambda p: p[0])
    return [s for _p, s in found]


def pick_screen(doc: dict, name: str = "") -> Screen | None:
    """The screen to play on: the one you named, otherwise the main screen."""
    all_screens = screens(doc)
    if name:
        for s in all_screens:
            if s.name == name:
                return s
    return all_screens[0] if all_screens else None


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def render_size(render: str, width: int, height: int) -> tuple[int, int] | None:
    """The size the game renders at, or None for the screen's own size."""
    render = render.strip().lower()
    if not render or render in ("native", "off", "0"):
        return None
    if render in PRESETS:
        ratio = PRESETS[render]
        return _even(width / ratio), _even(height / ratio)
    if render.endswith("%"):
        part = _number(render[:-1])
        if not 10 <= part <= 100:
            raise UsageError(render)
        if part == 100:
            return None
        return _even(width * part / 100), _even(height * part / 100)
    w, sep, h = render.partition("x")
    if sep and w.isdigit() and h.isdigit() and int(w) > 0 and int(h) > 0:
        if int(w) >= width and int(h) >= height and width and height:
            return None   # not lower than the screen: nothing to scale up
        return int(w), int(h)
    raise UsageError(render)


def _switch(value: str | None) -> bool | None:
    if value is None or value.strip() == "":
        return None
    v = value.strip().lower()
    if v in ("1", "on", "yes", "true"):
        return True
    if v in ("0", "off", "no", "false"):
        return False
    return None


def _extra_args(value: str, warnings: list[str]) -> list[str]:
    """BUGOS_SCOPE_ARGS split like a shell does. It usually lives in environment.d and so reaches every game: one with
    an unbalanced quote is ignored (with a warning), so a bad setting never keeps a game from starting."""
    try:
        return shlex.split(value)
    except ValueError as error:
        warnings.append(f"BUGOS_SCOPE_ARGS ignored ({error}): {value}")
        return []


def _render(value: str, warnings: list[str]) -> str:
    """BUGOS_SCOPE_RENDER lives there too: a size that is not one is ignored for the same reason (B181)."""
    try:
        render_size(value, 0, 0)
        return value
    except UsageError:
        warnings.append(f"BUGOS_SCOPE_RENDER ignored (not a size): {value}")
        return ""


def parse(argv: list[str], env: dict[str, str]) -> tuple[Options, list[str]]:
    """Options from the environment first, then from the command line; everything after '--' is the game."""
    warnings: list[str] = []
    opts = Options(
        render=_render(env.get("BUGOS_SCOPE_RENDER", ""), warnings),
        output=env.get("BUGOS_SCOPE_OUTPUT", ""),
        hdr=_switch(env.get("BUGOS_SCOPE_HDR")),
        vrr=_switch(env.get("BUGOS_SCOPE_VRR")),
        fps=int(_number(env.get("BUGOS_SCOPE_FPS"))),
        extra=_extra_args(env.get("BUGOS_SCOPE_ARGS", ""), warnings),
        off=_switch(env.get("BUGOS_SCOPE_OFF")) is True,
        warnings=warnings,
    )
    args = list(argv)
    command: list[str] = []
    if "--" in args:
        i = args.index("--")
        args, command = args[:i], args[i + 1:]
    flags = {"--no-hdr": ("hdr", False), "--hdr": ("hdr", True), "--no-vrr": ("vrr", False),
             "--vrr": ("vrr", True), "--off": ("off", True), "--dry-run": ("dry_run", True),
             "--steam-options": ("steam_options", True), "-h": ("help", True), "--help": ("help", True)}
    i = 0
    while i < len(args):
        name, sep, inline = args[i].partition("=")
        if name in ("--render", "--output", "--fps"):
            if sep:
                v = inline
                i += 1
            elif i + 1 < len(args):
                v = args[i + 1]
                i += 2
            else:
                raise UsageError(name)
            if name == "--render":
                opts.render = v
            elif name == "--output":
                opts.output = v
            elif v.isdigit():
                opts.fps = int(v)
            else:
                raise UsageError(name)
            continue
        if args[i] not in flags:
            raise UsageError(args[i])
        setattr(opts, *flags[args[i]])
        i += 1
    return opts, command


def gamescope_args(screen: Screen | None, opts: Options) -> list[str]:
    """The gamescope arguments (without the program and without '-- game')."""
    out: list[str] = []
    if screen:
        out += ["-W", str(screen.width), "-H", str(screen.height)]
        if screen.refresh > 0:
            out += ["-r", str(round(screen.refresh))]
        size = render_size(opts.render, screen.width, screen.height)
    else:
        # Without the screen's size, only an explicit size can be used (a preset needs the screen).
        w, sep, h = opts.render.lower().partition("x")
        size = (int(w), int(h)) if sep and w.isdigit() and h.isdigit() else None
    if size:
        out += ["-w", str(size[0]), "-h", str(size[1]), "-F", "fsr"]
    vrr = opts.vrr if opts.vrr is not None else bool(screen and screen.vrr)
    hdr = opts.hdr if opts.hdr is not None else bool(screen and screen.hdr)
    if vrr:
        out.append("--adaptive-sync")
    if hdr:
        out.append("--hdr-enabled")
    if opts.fps > 0:
        out += ["--framerate-limit", str(opts.fps)]
    out.append("-f")
    # Steam's '-e' (Steam integration) makes a nested gamescope crash: never pass it on.
    out += [a for a in opts.extra if a not in ("-e", "--steam")]
    return out


def inside_gamescope(env: dict[str, str]) -> bool:
    """Already in a gamescope session (Console mode, or a game started from a gamescope)? Then do not nest."""
    return bool(env.get("GAMESCOPE_WAYLAND_DISPLAY")) or env.get("XDG_CURRENT_DESKTOP", "").lower() == "gamescope"


def build(command: list[str], opts: Options, screen: Screen | None, env: dict[str, str],
          gamescope: str | None) -> tuple[list[str], dict[str, str]]:
    """What to run: (argv, environment). The game alone when gamescope is missing, switched off or already there.

    Steam puts its overlay in LD_PRELOAD. In a nested gamescope that breaks the overlay and Steam Input (the overlay
    then hooks gamescope instead of the game), so gamescope runs without it and the game gets it back (the same fix
    as ScopeBuddy's)."""
    if not command:
        raise UsageError("--")
    if opts.off or not gamescope or inside_gamescope(env):
        return list(command), dict(env)
    new_env = dict(env)
    game = list(command)
    preload = new_env.pop("LD_PRELOAD", "")
    if preload:
        game = ["env", f"LD_PRELOAD={preload}", *game]
    return [gamescope, *gamescope_args(screen, opts), "--", *game], new_env


def steam_launch_options(screen: Screen | None, opts: Options) -> str:
    """For Steam from Flathub: bugos-scope itself is not inside Steam's sandbox, gamescope is (the Flathub extension
    org.freedesktop.Platform.VulkanLayer.gamescope). This is the line to put in a game's launch options."""
    return shlex.join(["gamescope", *gamescope_args(screen, opts), "--"]) + " %command%"
