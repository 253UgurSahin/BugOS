# One design language for the whole system

BugOS's own apps get their look from `bugos_ui.py`. Everything else (KDE apps, KDE Settings,
the taskbar and its pop-ups, icons, GTK and Flatpak apps, the terminal and Windows programs) gets the
same look from these parts:

| Part | Where | Made by |
|---|---|---|
| Icon theme "BugOS" | `system_files/usr/share/icons/BugOS` | `python3 tools/icons/make.py` (one module per group: `apps.py`, `status.py`, `places.py`, `settings.py`) |
| Colour schemes "BugOSLight" / "BugOSDark" / "BugOSBlack" | `system_files/usr/share/color-schemes` | `python3 tools/kvantum/make.py` (the keys that belong to the style) |
| Application style (Kvantum) "BugOS" / "BugOSDark" / "BugOSBlack" | `system_files/usr/share/Kvantum` | see `tools/kvantum/` |
| Plasma style "bugos" (taskbar, pop-ups, tooltips) | `system_files/usr/share/plasma/desktoptheme/bugos` | SVG files |
| Window title bar: BugOS's own KWin decoration `org.bugos.decoration` (C++, follows light/dark/true black and the contrast themes by itself) | `decoration/` (tokens: `decoration/src/bugos_tokens.h`) | `python3 tools/decoration/make.py` (from `TITLE_BAR`, `WINDOW_GLYPHS`, `KLEUREN`/`ZWART`); built in the Containerfile; tests: `decoration-test` and `decoration-preview` (CI job "decoration"), set in `system_files/etc/xdg/kwinrc` |
| Window title bars "BugOS" / "BugOSDark" / "BugOSBlack" (Aurorae, the fallback) | `system_files/usr/share/aurorae/themes` | `python3 tools/aurorae/make.py`; test: `tools/test_aurorae.py` |
| Alt+Tab window switcher | `system_files/usr/share/kwin/tabbox/bugos` | hand-written QML; test: `tools/test_kwin_bugos.py` |
| Overview (all windows, Meta+W / Meta+Tab) | `system_files/usr/share/kwin-wayland/effects/bugos_overview` | hand-written QML (a KWin effect); test: `tools/test_overview.py` |
| Snap Assist (the other windows in the free half after a snap) | `system_files/usr/share/kwin-wayland/effects/bugos_snapassist` | hand-written QML (a KWin effect); test: `tools/test_snap_assist.py` |
| GTK layer `bugos.css` (GTK 3 and 4, also libadwaita) | `system_files/usr/share/bugos/gtk` | `python3 tools/gtk/make.py`; test: `xvfb-run -a python3 tools/gtk/preview.py` |
| Terminal (Konsole) "BugOS" / "BugOSDark" / "BugOSBlack" | `system_files/usr/share/konsole` | `python3 tools/konsole/make.py` |
| Windows programs (Wine system colors) | `system_files/usr/share/bugos/wine` (`licht`, `donker`, `zwart`) | `python3 tools/wine/make.py` |
| QML menus and the desktop shell (`Design.qml`) | `system_files/usr/share/plasma/plasmoids/org.bugos.*/contents/ui` | `python3 tools/design/make_qml.py` (`--check` in CI) |
| Mouse pointer "BugOS-cursors" (SVG for KWin, Xcursor 24 to 96 for the rest) | `system_files/usr/share/icons/BugOS-cursors` | `python3 tools/cursors/make.py` (`--check`); test: `tools/test_cursors.py`; sheet: `tools/cursors/preview.py out.png` |

### How it reaches programs that are not KDE

- **GTK** (Firefox, GIMP, GNOME apps): the theme stays *Breeze*, because only then does KDE put its colors into
  GTK (`~/.config/gtk-3.0/colors.css`) and give GTK windows the same window buttons. At every login and every
  change of theme `bugos-theme` copies `bugos.css` next to it (a contrast theme has its own version, with other
  colors on the accent) and puts `@import 'bugos.css';` at the top of `gtk.css`
  (KDE keeps that line; it only adds its own `colors.css`). The layer only changes corners, sliders, switches and,
  for libadwaita apps, the accent color: KDE passes the *soft* selection color as the accent, and libadwaita would
  turn that into slate blue. Someone who removes the line keeps it removed. A program that is open keeps the version
  it started with.
- **Flatpak** apps cannot see `/usr/share`. `bugos-theme` gives them read-only access to `gtk-3.0`, `gtk-4.0`,
  `Kvantum` and `kdeglobals` in `~/.config` (Flatpak binds those into the app's own config folder) and copies the
  Kvantum themes into `~/.config/Kvantum`. Icons work by themselves (Flatpak shows the host's `/usr/share/icons`).
  `bugos-flatpak-style` (after the first start and after the daily app update) installs
  `org.kde.KStyle.Kvantum` for every installed KDE runtime and `org.gtk.Gtk3theme.Breeze`.
- **Terminal:** `bugos-theme licht|donker` picks the profile `BugOS` or `BugOSDark`, unless someone chose another.
- **Wine:** `bugos-exe` writes the BugOS system colors into the Windows folder, again when light/dark changes or
  after an update changes the colors.

All of them take their colours, sizes and line icons from one place: [`tokens.py`](tokens.py), which reads
`KLEUREN`, `ZWART` and `LIJN` straight from `bugos_ui.py`. Change a colour there, and everything follows.

### Three themes: light, dark and true black

`KLEUREN` has light (`licht`) and dark (`donker`); `ZWART` lists only what changes for **true black** (OLED): pure
`#000000` behind everything and the surfaces a step lower. `tokens.kleuren_voor("licht" | "donker" | "zwart")` gives
the full set, and every generator that makes one file per theme also makes the third one, named **BugOSBlack**
(`zwart` for Wine). `bugos-theme donker` uses BugOSBlack when `~/.config/bugos/zwart` exists (Settings > Display and
appearance > Appearance > True black, which runs `bugos-theme zwart aan|uit`); `bugos-theme status` still says
`donker`, `bugos-theme variant` says `zwart`. The BugOS apps see the colour scheme BugOSBlack (`systeem_zwart()`), the
QML menus get `zwart: true` when the window colour of the scheme is pure black. Colour contrast and the three
variants are checked by `tools/test_palette.py`.

After changing a colour, run all the makers (as CI does): `tools/icons/make.py`, `tools/kvantum/make.py`,
`tools/design/make_qml.py`, `tools/plasma/surfaces.py`, `tools/plasma/buttons.py`, `tools/gtk/make.py`,
`tools/konsole/make.py`, `tools/wine/make.py`, `tools/aurorae/make.py`, `tools/decoration/make.py`, and `tools/plymouth/make.py` for the boot
screen (it uses the dark text colours and `rand`).

### The mouse pointer and font smoothing

The pointer theme is drawn in code (`tools/cursors/make.py`): every pointer is a few parts (paths, rounded rectangles,
lines), drawn as a soft shadow, a white outline and an ink fill, so touching parts merge into one silhouette. It
writes SVG cursors with a `metadata.json` each (KWin, Plasma 6.2 and later, draws them sharp at any size) and Xcursor
files (written in Python, no `xcursorgen` needed) for XWayland, GTK 3 and SDDM, plus links for all the other names.
It is the default in `/etc/xdg/kcminputrc`, the GTK settings, `/usr/share/icons/default` and SDDM.
Font smoothing (grey, slight hinting, no RGB subpixels, for OLED panels) is in
`system_files/etc/fonts/conf.d/12-bugos-antialias.conf`, in `/etc/xdg/kdeglobals` and in the GTK settings
(`build_files/style.sh`).

## The test bench: see it without building a USB stick

A container with BugOS, Kvantum and an SVG renderer draws sample sheets of all parts, in light and dark.

```bash
# once: build the test bench on top of a locally built BugOS image (localhost/bugos:lokaal)
podman build -t localhost/bugos-testbank -f - . <<'X'
FROM localhost/bugos:lokaal
RUN dnf5 install -y kvantum librsvg2-tools python3-pillow && dnf5 clean all
X

# then, whenever you like (what: iconen | kvantum | plasma | alles; theme: licht | donker | beide)
podman run --rm -v "$PWD:/repo:ro" -v "$PWD/uit:/uit" localhost/bugos-testbank \
    bash -c 'python3 /repo/tools/design/preview.py alles beide'
```

The sheets land in `uit/`: `iconen-*.png` (each BugOS icon at several sizes, with the Breeze icon next to it),
`kvantum-widgets-*.png`, `kvantum-menu-*.png`, `kvantum-kirigami-*.png` (like KDE Settings) and `plasma-*.png`
(taskbar, a pop-up, a tooltip and the Plasma controls). Add `onderdeel=status` after `iconen` to see only one group.
