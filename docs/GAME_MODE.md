# Game mode

Game mode is one switch (Settings > Gaming and coding, the quick menu, or "Game mode on/off" in the start menu). It
is `bugos-game-mode aan|uit|wissel|status`. This page is for the people who work on it.

## What it does

| While game mode is on | How | Back afterwards |
|---|---|---|
| Full power | power profile `performance` (power-profiles-daemon / tuned-ppd) | the profile from before, unless someone else still plays |
| Notifications quiet | Do not disturb (`plasmanotifyrc [DoNotDisturb] Until`) | your own Do not disturb as it was |
| ...but calls get through (a setting, on by default) | `[DoNotDisturb] BugOSAllowCalls=true`: the BugOS shell shows a notification with the category `call.incoming` | the key is removed |
| FPS counter in games | MangoHud (`MANGOHUD=1`, or the "FPS counter ready at once" file) | hidden |
| Updates and backups wait | see [Pauses](#pauses) | exactly what was paused starts again |
| File indexing waits | Baloo suspended over D-Bus (`org.kde.baloo /scheduler suspend`) | resumed, unless you had suspended it yourself |
| Night Light off | KWin's own inhibit (`org.kde.KWin.NightLight.inhibit` on `/org/kde/KWin/NightLight`) | ends with the helper |
| Screen stays on, no sleep | `org.freedesktop.ScreenSaver.Inhibit`, `org.freedesktop.PowerManagement.Inhibit.Inhibit`, and a logind `sleep:idle` block inhibitor named `BugOS game mode` | ends with the helper |

Night Light matters for more than colour: in KWin 6.8 it makes every frame go through the compositor (no direct
scanout, KDE bug 530155).

## The helper

`bugos-game-mode aan` starts the user service `bugos-game-mode-helper.service`, and `uit` stops it.

- `ExecStartPre=bugos-game-mode pause` pauses what runs now and writes what it paused to
  `~/.config/bugos/game-mode-paused`. Each line is `<kind>\t<unit>`.
- `ExecStart=/usr/libexec/bugos-game-mode-helper` is a small PySide6 program that holds the inhibits. Each one belongs
  to its D-Bus connection or, for logind, to its child `systemd-inhibit`. When the process ends for any reason,
  KWin, PowerDevil and logind drop them by themselves. If KWin restarts, the helper asks again.
- `ExecStopPost=bugos-game-mode restore` brings back exactly what is in the state file. It runs on `uit`, on a
  crash, on logout (`PartOf=graphical-session.target`) and after `RuntimeMaxSec=12h`.
- If the user manager is already shutting down, a timer cannot be started again. It then stays in the state file,
  and at the next login `bugos-game-mode-restore.service` restores it. That unit is pulled in by
  `graphical-session.target.d/50-bugos-game-mode.conf`, so it does not need to be enabled.

Game mode itself (full power, Do not disturb, the FPS counter) stays on across a logout, as before. The pauses do
not: they end with the session in which you turned game mode on. If you turn game mode "on" again while it is
already on, the helper starts again.

## Pauses

Security updates must never stay paused. Everything below is paused for one session, at most 12 hours, and is
always restored.

- **User timers**: `bugos-updatecheck.timer`, `bugos-update-doosjes.timer`, `flatpak-user-update.timer` and
  `bugos-cloud-backup.timer`.
  - Only the ones that are running are stopped. They are not disabled.
  - Afterwards a timer starts again only if it is still enabled. If you turned off cloud backup during the game, it
    stays off.
  - They are all `Persistent=true`, so a daily run that fell inside game mode happens right afterwards.
- **User services**: `bugos-update-doosjes.service`, `flatpak-user-update.service` and `bugos-cloud-backup.service`.
  - A service that is busy is frozen (`systemctl --user freeze`, the cgroup freezer) and thawed afterwards, so it
    goes on where it was.
  - A service that waits to try again (`Restart=on-failure`) is stopped and started again afterwards. Its own
    `ExecCondition` still decides whether it may run.
- **System-wide updates**: `rpm-ostreed-automatic.service` (the system image, policy `stage`) and
  `bugos-update-apps.service` (Flatpak apps).
  - These belong to the whole computer, so a user cannot stop them. Instead they wait by themselves: the drop-in
    `60-bugos-game-mode.conf` adds `ExecCondition=/usr/libexec/bugos-game-mode-wait`.
  - It waits while logind holds a block inhibitor named `BugOS game mode` for an account with uid 1000 or higher.
    Only a running helper holds one, so a file left behind cannot fool it.
  - It never skips an update. It waits at most 12 hours, then the update runs anyway.
  - An update that had already started before game mode finishes as usual.

## Calls during Do not disturb

The BugOS shell (`shell/src/meldingen.cpp`) already lets through two kinds of notification during Do not disturb:
critical ones (`urgency` 2, or portal priority `urgent`), and apps that may show during Do not disturb
(`ShowPopupsInDndMode`). Game mode adds one narrow exception: an **incoming call**, which is a notification with the
category `call.incoming` (the `category` hint of org.freedesktop.Notifications, or the `category` of the notification
portal version 2).

- It applies only while `[DoNotDisturb] BugOSAllowCalls=true`, which game mode sets, and never while notifications
  are held back for screen sharing.
- It is a setting: "Let calls through" under Game mode in Settings, `bugos-game-mode calls aan|uit|status`. It is on
  by default; turning it off writes `~/.config/bugos/game-mode-no-calls`. Changing it while game mode is on applies
  at once.
- A missed or ended call, or a chat message, stays quiet.
- Discord: as far as we know, the desktop app sends calls without a category, so they cannot be told apart from
  messages. Its own ringing window and sound still work. If a Discord version sends `call.incoming`, or critical
  urgency, its calls show.

## GameMode (Feral)

`gamemode` 1.8 is in the image (`packages.txt`). Its daemon `gamemoded` starts on demand over D-Bus
(`com.feralinteractive.GameMode`). The GameMode portal of xdg-desktop-portal (`org.freedesktop.portal.GameMode`) is
how a Flatpak game, or Steam from Flathub, reaches it. Use `gamemoderun %command%` in Steam, or a game that asks for
it itself.

BugOS leaves its configuration alone (`/usr/share/gamemode/gamemode.ini`). In particular it does not force core
pinning or parking: GameMode only detects them on 7900X3D/7950X3D and hybrid Intel CPUs, and on a 5900X they gain
nothing. BugOS game mode and GameMode are independent. Either can be on without the other.

## bugos-scope

Use it in Steam as a launch option: `bugos-scope -- %command%`. It reads the current screen from `kscreen-doctor -j`
(the same data as Settings > Display). That gives the resolution and refresh rate of the current mode, `hdr`, and
`vrrPolicy` (Always or Automatic means VRR). On a screen turned a quarter, width and height swap. With that it runs
gamescope nested:

    gamescope -W 5120 -H 2160 -r 165 [-w 3440 -h 1440 -F fsr] [--adaptive-sync] [--hdr-enabled] -f -- <game>

- Render lower with `--render 3440x1440`, `--render 67%`, or a preset: `quality`, `balanced`, `performance` or
  `ultra-performance` (FSR 1 ratios 1.5, 1.7, 2 and 3). The same goes in `BUGOS_SCOPE_RENDER`.
- Other settings: `--output DP-1`, `--hdr`/`--no-hdr`, `--vrr`/`--no-vrr` and `--fps N`. As environment variables:
  `BUGOS_SCOPE_OUTPUT`, `BUGOS_SCOPE_HDR=0/1`, `BUGOS_SCOPE_VRR=0/1`, `BUGOS_SCOPE_FPS`, plus `BUGOS_SCOPE_ARGS`
  for extra gamescope arguments (`-e` is never passed on, because it crashes a nested gamescope).
- Steam's overlay is in `LD_PRELOAD`. gamescope runs without it, and the game gets it back, so the overlay and Steam
  Input keep working (the ScopeBuddy fix).
- bugos-scope runs the game directly when gamescope is missing, when `BUGOS_SCOPE_OFF=1` or `--off` is set, or when
  it already runs inside gamescope.
- `--dry-run` prints the command.
- **Steam from Flathub** (the BugOS default) cannot see `/usr/bin/bugos-scope` inside its sandbox. For it,
  `bugos-scope --steam-options` prints the launch options to paste instead, for example
  `gamescope -W 5120 -H 2160 -r 165 --adaptive-sync --hdr-enabled -f -- %command%`. This needs the Flathub
  extension `org.freedesktop.Platform.VulkanLayer.gamescope`, in the branch of Steam's own runtime
  (`flatpak info --show-runtime com.valvesoftware.Steam`, `org.freedesktop.Platform/x86_64/26.08` in 2026-12).
  BugOS does not install it on its own; Settings offers it (see below).
- Known issue: on a Radeon RX 9070 XT, a nested gamescope can fall back to SDR (gamescope #1967).

The flags are built in `system_files/usr/lib/bugos/python/bugos_scope.py` (no side effects) and tested in
`tools/test_gaming.py`.

## In Settings

Settings > Apps and gaming > Gaming and coding (`SpelenPagina` in `bugos_settings_systeem.py`; the logic without Qt is
in `bugos_game_settings.py`):

- **Game mode**, **FPS counter ready at once** and **Let calls through**: switches for `bugos-game-mode`,
  `bugos-game-mode fps` and `bugos-game-mode calls`.
- **While you play**: what game mode holds off. With game mode on, it also lists what waits right now, read from
  `~/.config/bugos/game-mode-paused`.
- **HDR in games** and **Ready for anti-cheat?**: see `bugos_hdr_games.py` and `bugos_anticheat.py`.
- **Games in gamescope** (only when Steam is installed):
  - **Game render size**: Screen, Quality, Balanced, Performance or Ultra performance. It writes
    `BUGOS_SCOPE_RENDER=<preset>` to `~/.config/environment.d/80-bugos-scope.conf` (and tells the systemd user
    manager), so `bugos-scope` uses it.
  - **Launch options for Steam**, with a Copy button: `bugos-scope -- %command%` for a Steam that sees `/usr/bin`,
    or for Steam from Flathub the gamescope line for the screen as it is now, with the render size in it.
  - **Gamescope for Steam**: shown for Steam from Flathub while the add-on is missing. Install runs
    `flatpak install --system -y --noninteractive flathub runtime/org.freedesktop.Platform.VulkanLayer.gamescope/<arch>/<branch>`,
    for the whole computer like the Store (the Flatpak polkit rule lets an administrator do that without a password).

## Steam Big Picture

`bugos-steam-big-picture.desktop` runs `flatpak run com.valvesoftware.Steam -gamepadui steam://open/bigpicture`
with Steam's own icon. `-gamepadui` starts Steam in Big Picture. The `steam://` link switches a Steam that is already
open. The entry has `TryExec=/var/lib/flatpak/exports/bin/com.valvesoftware.Steam`, so it is only in the start menu
when Steam is installed for the whole computer, the way BugOS installs it. `bugos-start-data` honours `TryExec`, as
KDE's menus do.

## Tests

- `bash tools/test_game_mode.sh`: on/off, the calls setting, the pauses and their restore with a systemd that remembers, the logout
  and login path, no deadlock between `uit` and the helper's `ExecStopPost`, and the update wait.
- `python3 tools/test_settings_gaming.py`: the Settings rows above (calls, what waits, render size, launch options,
  the gamescope add-on), next to HDR in games and the anti-cheat check.
- `python3 tools/test_gaming.py`: bugos-scope, the helper on a private D-Bus with a fake KWin, screen saver and power
  management, and the start menu entry.
- `shell/test/meldingen_test.cpp` (through `tools/test_shell_dbus.sh`): calls during Do not disturb.
