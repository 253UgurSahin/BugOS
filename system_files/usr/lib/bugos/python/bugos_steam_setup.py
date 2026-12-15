"""Steam for "I'm going to play games" in BugOS Welcome: installed through the BugOS Store, then set up silently.

The bug this fixes: Welcome said Steam "is in the start menu, or is still being downloaded", but on a fresh install
nothing installed Steam. Kinoite has no Steam package, so build.sh never put Steam in standaard-apps.txt, and
bugos-first-boot had nothing to do (phase 0 of the gaming proposal, 2026-12).

How it works now:
  1. Welcome: you turn on "I'm going to play games" and press "Let's go". Steam is already there: it starts silently,
     as before (A-10). Not there: Welcome writes a wish (~/.config/bugos/steam-wanted) and starts this helper
     (`bugos-welcome --steam`, no window).
  2. The helper waits for an internet connection that is not a phone hotspot (Steam and its first update are well
     over a gigabyte). Then it asks the Store: `bugos-store --install com.valvesoftware.Steam`. The Store puts Steam in
     its own install queue (the same queue, progress, Cancel and Try again as a click on Install) and shows its
     Downloads list. It writes how the install goes to a small file (bugos_store_request), which the helper reads.
  3. Steam is installed: the helper starts it silently (in the tray, in BugOS's language) so it can fetch its big first
     update, says so in a notification, and forgets the wish.
  4. No internet before you sign out, or the install failed: the wish stays, and the helper tries again the next time
     you sign in (autostart bugos-steam-setup.desktop), at most MAX_ATTEMPTS times. Cancelled in the Store: that was
     your choice, so the wish goes and BugOS never asks again (Steam stays one click away in the Store).

No Qt here: the helper runs without a window, at every sign-in, and must stop at once when there is nothing to do.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/usr/lib/bugos/python")

import bugos_base  # noqa: E402
import bugos_store_request as store_request  # noqa: E402
from bugos_base import t  # noqa: E402

STEAM_ID = "com.valvesoftware.Steam"
# How many times the helper puts Steam in the Store's queue (over all sign-ins) before it stops by itself. A failure
# that keeps coming back (no administrator password, a full disk) must not ask again at every sign-in.
MAX_ATTEMPTS = 3
# How long one helper keeps going in a session (waiting for internet, then following the Store), in seconds.
DEADLINE = 3 * 3600
# After a failure: how long the helper still waits for 'Try again' in the Store before it stops for this session.
FAILED_GRACE = 30 * 60
POLL = 5          # seconds between looks at the Store's request state while it installs
NET_POLL = 30     # seconds between looks at the network while there is no (usable) internet

# Steam has its own language names (the -language option): the BugOS languages Steam also has. So the sign-in window
# is in Dutch for someone who uses BugOS in Dutch (A-10; the tester saw 'steamwebhelper -lang=en_US').
STEAM_TALEN = {"nl": "dutch", "en": "english", "de": "german", "fr": "french", "es": "spanish", "it": "italian",
               "pt": "portuguese", "pl": "polish", "tr": "turkish", "sv": "swedish", "da": "danish", "fi": "finnish",
               "nb": "norwegian", "no": "norwegian", "cs": "czech", "hu": "hungarian", "ro": "romanian",
               "uk": "ukrainian", "ru": "russian", "el": "greek", "bg": "bulgarian", "ja": "japanese",
               "ko": "koreana", "zh": "schinese", "th": "thai", "vi": "vietnamese", "id": "indonesian"}


# ===================================================================== where things are ===

def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos"


def wish_path() -> Path:
    """The wish 'install Steam for me', written by Welcome. JSON: {"attempts": n, "told_offline": bool}."""
    return config_dir() / "steam-wanted"


def flatpak_app_dirs() -> list[Path]:
    """Where Flatpak deploys apps: for the whole computer (the Store installs there) and for this user only."""
    system = Path(os.environ.get("BUGOS_FLATPAK_SYSTEM_DIR") or "/var/lib/flatpak") / "app"
    user = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "flatpak" / "app"
    return [system, user]


# ===================================================================== is Steam there? ===

def flatpak_installed() -> bool:
    """Is the Steam Flatpak deployed? Only file checks (no flatpak call), so it can be asked every few seconds.
    Flatpak moves an app in as a whole when the download is complete, and only then points 'current/active' at it."""
    return any((d / STEAM_ID / "current" / "active" / "metadata").is_file() for d in flatpak_app_dirs())


def steam_command(thorough: bool = True) -> tuple:
    """How to start Steam: the program (a base with the steam package), the Flatpak, or () when Steam is not there.
    thorough: also ask flatpak itself (another Flatpak installation folder); that takes a moment."""
    if shutil.which("steam"):
        return ("steam",)
    if flatpak_installed():
        return ("flatpak", "run", STEAM_ID)
    if thorough:
        try:
            if shutil.which("flatpak") and subprocess.run(["flatpak", "info", STEAM_ID], capture_output=True,
                                                          timeout=10).returncode == 0:
                return ("flatpak", "run", STEAM_ID)
        except (OSError, subprocess.SubprocessError):
            pass
    return ()


def steam_silent(command: tuple) -> tuple:
    """The Steam command, but silent: '-silent' starts Steam in the tray without its (English) sign-in window, so Steam
    can fetch its big first update in the background. '-language' gives Steam BugOS's language. Whoever opens Steam
    afterwards (start menu or tray) simply gets the sign-in window (A-10)."""
    if not command:
        return ()
    language = STEAM_TALEN.get(bugos_base.TAAL, "")   # a language Steam does not know: Steam picks one itself
    return tuple(command) + ("-silent",) + (("-language", language) if language else ())


# ===================================================================== the network ===

def net_state() -> str:
    """'online' (internet, not metered), 'metered' (internet over a data plan, such as a phone hotspot) or 'offline'.
    From NetworkManager's last look (no new check), so it is quick. 'unknown' with a connection counts as online, as in
    Welcome: NetworkManager's own check may be off or unable to reach its server while the internet works."""
    connectivity = _nmcli("-t", "-f", "CONNECTIVITY", "general")
    if connectivity != "full":
        if connectivity != "unknown" or not _nmcli("-t", "-f", "STATE", "general").startswith("connected"):
            return "offline"
    try:
        out = subprocess.run(["busctl", "get-property", "org.freedesktop.NetworkManager",
                              "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", "Metered"],
                             capture_output=True, text=True, timeout=5).stdout.split()
    except (OSError, subprocess.SubprocessError):
        out = []
    # NMMetered: 1 = yes, 3 = guessed yes (a phone hotspot), as in bugos-first-boot.
    return "metered" if len(out) == 2 and out[1] in ("1", "3") else "online"


def _nmcli(*args: str) -> str:
    try:
        r = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    if r.returncode != 0:
        return ""
    lines = [x.strip() for x in r.stdout.splitlines() if x.strip()]
    return lines[-1] if lines else ""


# ===================================================================== the wish ===

def read_wish() -> dict | None:
    """The wish, or None when there is none. A broken file still counts as a wish (with no attempts yet)."""
    path = wish_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    try:
        attempts = max(0, int(data.get("attempts", 0)))
    except (TypeError, ValueError):
        attempts = 0
    return {"attempts": attempts, "told_offline": bool(data.get("told_offline"))}


def save_wish(wish: dict) -> None:
    path = wish_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".new")
        tmp.write_text(json.dumps(wish) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def want() -> None:
    """Welcome: you chose 'I'm going to play games' and Steam is not there. A new choice starts counting again."""
    save_wish({"attempts": 0, "told_offline": False})


def clear_wish() -> None:
    try:
        wish_path().unlink()
    except OSError:
        pass


# What the helper takes along from Welcome into its own user service: the language (for its notifications and for
# Steam's -language) and the session's display. A user service otherwise only has the user manager's environment.
HELPER_ENV = ("LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES", "WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP")


def _systemd_user() -> bool:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    return bool(runtime) and os.path.exists(os.path.join(runtime, "systemd", "private")) \
        and shutil.which("systemd-run") is not None


def helper_command() -> list[str]:
    """How Welcome starts the helper: as its own short-lived user service when systemd is there (so it is not part of
    Welcome, which closes, and never runs twice: the unit name is fixed), else as a plain program."""
    helper = ["/usr/bin/bugos-welcome", "--steam"]
    if not _systemd_user():
        return helper
    # --setenv=NAME without a value copies NAME from here.
    env_args = [f"--setenv={n}" for n in HELPER_ENV if os.environ.get(n)]
    return ["systemd-run", "--user", "--quiet", "--collect", "--unit=bugos-steam-setup", *env_args, "--", *helper]


def own_scope(command: tuple) -> tuple:
    """Steam in a scope of its own, as KDE starts apps: the helper runs as a short-lived service, and when it ends,
    systemd stops everything still in that service, which must never be Steam."""
    if not command or not _systemd_user():
        return tuple(command)
    unit = f"app-bugos-steam-{os.getpid():x}{os.urandom(3).hex()}.scope"
    return ("systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}", "--", *command)


# ===================================================================== the helper ===

def notify(title: str, body: str) -> None:
    try:
        subprocess.Popen(["notify-send", "-a", "BugOS", "-i", "steam", title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def set_up_now() -> bool:
    """Steam is there: start it silently so it fetches its first update, and say what happens (A-10)."""
    command = steam_silent(steam_command())
    if not command:
        return False
    bugos_base.start(*own_scope(command))
    notify(t("Steam wordt klaargezet", "Steam is being set up"),
           t("Steam haalt eerst een update op (ongeveer 500 MB). Daarna open je Steam in het startmenu en log je in.",
             "Steam first downloads an update (about 500 MB). Then open Steam from the start menu and sign in."))
    return True


def _lock():
    """One helper at a time (Welcome and the autostart at the same sign-in). None: another one runs."""
    import fcntl
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        f = open(config_dir() / ".steam-setup.lock", "w")  # noqa: SIM115  held until the helper ends
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        return None


def run(sleep=time.sleep, clock=time.monotonic) -> str:
    """The helper (see the top of this file). Returns what happened, for the log and the tests: 'nothing' (no wish),
    'busy' (another helper runs), 'started' (Steam is there and was set up), 'gave_up', 'offline', 'cancelled',
    'failed' or 'timeout'."""
    wish = read_wish()
    if wish is None:
        return "nothing"
    held_lock = _lock()
    if held_lock is None:
        return "busy"
    try:
        return _run(wish, sleep, clock)
    finally:
        held_lock.close()


def _run(wish: dict, sleep, clock) -> str:
    if steam_command(thorough=False):
        set_up_now()
        clear_wish()
        return "started"
    if wish["attempts"] >= MAX_ATTEMPTS:
        clear_wish()
        notify(t("Steam is niet geïnstalleerd", "Steam was not installed"),
               t("Het lukte een paar keer niet om Steam vanzelf te installeren. Haal Steam uit de BugOS Winkel; daar "
                 "zie je wat er misgaat.",
                 "Installing Steam by itself did not work a few times. Get Steam from the BugOS Store; there you see "
                 "what goes wrong."))
        return "gave_up"
    deadline = clock() + DEADLINE

    # 1. Wait for internet that is not a data plan.
    while True:
        net = net_state()
        if net == "online":
            break
        if not wish["told_offline"]:
            wish["told_offline"] = True
            save_wish(wish)
            if net == "metered":
                notify(t("Steam komt zodra je wifi of een kabel hebt", "Steam comes once you are on Wi-Fi or a cable"),
                       t("Je bent online via een databundel (zoals een telefoon-hotspot). Steam is meer dan een "
                         "gigabyte, dus BugOS wacht met installeren tot je een andere verbinding hebt.",
                         "You are online over a data plan (such as a phone hotspot). Steam is more than a gigabyte, "
                         "so BugOS waits with installing until you have another connection."))
            else:
                notify(t("Steam komt zodra je internet hebt", "Steam comes as soon as you are online"),
                       t("BugOS installeert Steam vanzelf via de Winkel zodra je online bent, ook na het opnieuw "
                         "opstarten.",
                         "BugOS installs Steam by itself through the Store as soon as you are online, also after a "
                         "restart."))
        if clock() >= deadline:
            return "offline"
        sleep(NET_POLL)
        if steam_command(thorough=False):   # you got it from the Store yourself in the meantime
            set_up_now()
            clear_wish()
            return "started"

    # 2. Ask the Store, and follow its queue.
    wish["attempts"] += 1
    save_wish(wish)
    store_request.clear_state(STEAM_ID)
    notify(t("Steam wordt geïnstalleerd", "Installing Steam"),
           t("Volg het in de BugOS Winkel, bij Downloads. Daarna wordt Steam op de achtergrond klaargezet.",
             "Follow it in the BugOS Store, under Downloads. After that, Steam is set up in the background."))
    bugos_base.start("bugos-store", "--install", STEAM_ID)
    failed_since: float | None = None
    while clock() < deadline:
        sleep(POLL)
        if steam_command(thorough=False):
            set_up_now()
            clear_wish()
            return "started"
        state = store_request.read_state(STEAM_ID)
        if state == "cancelled":
            clear_wish()   # your choice in the Store: never again by itself
            return "cancelled"
        if state == "failed":
            failed_since = clock() if failed_since is None else failed_since
            if clock() - failed_since >= FAILED_GRACE:
                if wish["attempts"] < MAX_ATTEMPTS:
                    notify(t("Steam is nog niet geïnstalleerd", "Steam is not installed yet"),
                           t("BugOS probeert het opnieuw de volgende keer dat je inlogt. Of druk nu in de Winkel, bij "
                             "Downloads, op Opnieuw proberen.",
                             "BugOS tries again the next time you sign in. Or press Try again in the Store, under "
                             "Downloads, now."))
                return "failed"
        else:
            failed_since = None   # 'Try again' in the Store: it is queued or running again
    return "timeout"


def main() -> int:
    """bugos-welcome --steam (Welcome after 'Let's go', and the autostart at every sign-in)."""
    try:
        if "rd.live.image" in Path("/proc/cmdline").read_text():
            return 0   # the live USB: never install anything for a session that is thrown away
    except OSError:
        pass
    outcome = run()
    if outcome != "nothing":
        print(f"bugos-welcome --steam: {outcome}", file=sys.stderr)
    return 0
