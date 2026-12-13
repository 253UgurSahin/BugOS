# The BugOS boot screen (Plymouth theme `bugos`)

What you see before you sign in and while the computer shuts down. It replaces Fedora's `bgrt` theme (the firmware
logo with Fedora's spinner and a small BugOS logo at the bottom).

- **Starting and shutting down:** the BugOS ladybug with "BugOS" under it and three red dots that light up in turn,
  on BugOS black (`#0E0F13`). Same sizes as the splash after signing in (`Splash.qml`), so boot, sign-in and desktop
  look like one thing.
- **Encrypted disk:** "Je bestanden zijn vergrendeld / Your files are locked", a white password field with a red
  border (like the BugOS sign-in screen), "Typ het wachtwoord en druk op Enter / Type the password and press
  Enter". Under it Plymouth shows systemd's own English line (which disk), the keyboard layout, and a BugOS warning
  when Caps Lock is on ("Hoofdletters staan aan (Caps Lock)", the words of the sign-in screen).
- **Updating** (rare on BugOS: bootc just restarts into the new version): the logo, a red progress bar and
  "BugOS wordt bijgewerkt / Updating BugOS".

The boot screen cannot know your language yet (that setting is on the encrypted disk itself), so every text is in
Dutch and English, Dutch first.

## Files

| Where | What |
|---|---|
| `system_files/usr/share/plymouth/themes/bugos/` | the theme: `bugos.plymouth` and the images. **Made by `make.py`; do not edit by hand.** |
| `tools/plymouth/make.py` | draws every image with Qt and writes `bugos.plymouth` (`--controleer`: only check) |
| `tools/plymouth/twostep.py` | the positions two-step computes (copied formulas from Plymouth 24.004.60) and a reader for `.plymouth` files |
| `tools/plymouth/preview.py` | pictures of every screen at any size, without restarting (an imitation) |
| `tools/plymouth/echt.sh` | the **real** Plymouth of Fedora 44 in a virtual machine with an encrypted disk, with screenshots |
| `tools/test_plymouth.py` | the test (CI): file, images, positions on 18 screen sizes, contrast, maker, `style.sh` |
| `build_files/style.sh` | makes `bugos` the default and rebuilds the initramfs |
| `tools/test_image.sh` (block 8) | in the built image: `bugos` is the default and is really inside the initramfs |

```bash
QT_QPA_PLATFORM=offscreen python3 tools/plymouth/make.py            # after a change
QT_QPA_PLATFORM=offscreen python3 tools/test_plymouth.py
QT_QPA_PLATFORM=offscreen python3 tools/plymouth/preview.py uit/ 1366x768 2560x1600@2
bash tools/plymouth/echt.sh uit/ 1360 768                           # 2560 1600 2 = HiDPI laptop
```

## Why it is built this way (safety first)

A broken boot theme can hide the password field of an encrypted disk, and then the computer does not start.

- **Module `two-step`, not a script theme.** It is the module Fedora's own themes use and it is already in BugOS.
  Plymouth draws the field, the dots and the text itself; we only supply images. A script theme needs an extra
  package and our own code for the password field.
- **Fallbacks.** `lock.png`, `entry.png` and `bullet.png` are required by two-step; without them the theme does not
  load. Plymouth then tries Fedora's `bgrt` (still the distribution default in `plymouthd.defaults`; `style.sh`
  only writes `Theme=bugos` to `/etc/plymouth/plymouthd.conf`) and otherwise its text screen, which also asks for the
  password. `tools/test_image.sh` checks that the text screen is in the initramfs too.
- **Readable everywhere.** Plymouth writes its own text (systemd's line, messages) in white, so the background must
  be dark. The field is white with black dots, so text that Plymouth types in black (a question instead of a
  password) is readable too. The box with our text is never wider than 640 pixels: two-step computes with unsigned
  numbers, and an image wider than the screen would push the whole field off-screen. `test_plymouth.py` checks
  every position on 18 screen sizes, from 640x480 to 4K and portrait.
- **Reading pitfalls.** Plymouth stops reading the whole file at an empty value (`Title=`), takes `# ...` after a
  value as part of the value, and `plymouth-populate-initrd` reads `ModuleName`, `ImageDir` and `Font` with `grep`.
  The test reads the file both ways.
- **Keyboard layout.** `keymap-render.png` (the names "us", "nl"...) is Fedora's own image: Plymouth cuts the name
  out at positions compiled into Plymouth itself, so only the image of exactly that Plymouth version fits.
  `style.sh` copies it from the spinner theme at every build; the repo does not contain it.
- **HiDPI.** two-step has no `@2x` images (checked in Plymouth 24.004.60: it only loads `<name>.png`). On a screen
  above 192 dpi (and at least 1200 pixels high) Plymouth uses scale 2 and enlarges the images itself (slightly soft);
  its own text stays sharp. Sizes are in logical pixels. Below 192 dpi, which includes big desktop monitors such as a
  45" 5120x2160 (about 125 dpi), the scale is 1 and every image is drawn pixel for pixel. No fixed `DeviceScale` in
  `plymouthd.conf`: it would count for every screen, also a small laptop's.
- **The screen's own resolution.** Fedora's `plymouthd.defaults` has `UseSimpledrmNoLuks=1`: without an encrypted disk
  Plymouth starts drawing at once on the firmware's framebuffer (simpledrm), in whatever mode the firmware chose. On a
  big screen that is often lower than the screen itself (1920x1080 on a 5K2K monitor), which the monitor stretches: a
  blurry boot screen, then a jump when the graphics driver takes over. `style.sh` writes `UseSimpledrmNoLuks=0` (and
  Fedora's `ShowDelay=0`, `DeviceTimeout=8`) to `/etc/plymouth/plymouthd.conf`: Plymouth waits for the real driver (at
  most 8 seconds; the firmware's logo stays meanwhile) and draws at the screen's resolution. With an encrypted disk
  Plymouth already ignored simpledrm, so the password field works as before. Plymouth never holds up the boot itself.
- **Fonts.** In the initramfs Plymouth always uses the system's default font (Noto Sans) and only reads the size from
  `Font=`. `Sans 11` keeps an extra font out of the initramfs. Our own texts are part of the images (Funnel Display
  and Inter from `system_files/usr/share/fonts/bugos`).

## When Fedora updates Plymouth

`twostep.py` copies formulas from `src/plugins/splash/two-step/plugin.c` (24.004.60): `view_show_prompt`,
`view_start_progress_animation`, `on_draw` and `ply-entry.c`. After a new major version, run `echt.sh` and compare
with `preview.py`; check `strings /usr/lib64/plymouth/two-step.so` for the keys in `test_plymouth.py`.
