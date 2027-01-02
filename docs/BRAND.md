<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../branding/logo/bugos-logo-white.svg">
    <img src="../branding/logo/bugos-logo.svg" width="320" alt="BugOS">
  </picture>
</p>

# The BugOS style guide

> This is how BugOS looks, and why. For everyone who makes something for BugOS:
> an app, a picture, the website or a presentation.

## In short

1. **Calm and clear.** Lots of space, big buttons, everyday words.
2. **One red button per screen.** Red is for the most important thing: the button you should press.
3. **Always light and dark.** Everything we make works in both.
4. **Talk the way you would talk to Bugie.** Short sentences, say "you", no difficult words.
5. **The dot.** Our little signature: a red dot after the most important sentence,
   like the spot on a ladybug. Use it sparingly: once per page is enough.

### The Bugie test

> Bugie doesn't get it? Then we make it again.

This is our most important rule. Every button, every word and every screen has to pass it.
If Bugie gets it, everyone gets it.

## The logo

<p>
  <img src="../branding/logo/bugos-mark.svg" width="96" alt="The BugOS bug">
  &nbsp;&nbsp;
  <img src="../branding/logo/bugos-icon.svg" width="96" alt="The BugOS app icon, dark">
  &nbsp;&nbsp;
  <img src="../branding/logo/bugos-icon-light.svg" width="96" alt="The BugOS app icon, light">
  &nbsp;&nbsp;
  <img src="images/mark-on-dark.svg" width="96" alt="The BugOS bug for a dark background, with a light head">
</p>

Our logo is a **ladybug**, made of simple shapes:
two red wings with a narrow gap between them, a black head with two white spots
(just like a real ladybug) and two black dots on each wing.

**Why a ladybug?** In computer language, a *bug* is a little mistake.
A ladybug is the friendliest bug there is, and it eats the real
bugs. BugOS is the same: it cleans up the problems for you.
And people say a ladybug brings good luck.

**Every part means something:**

| Part | Meaning |
|---|---|
| Two wings | Today and yesterday. BugOS always keeps the previous version. If something goes wrong, you fly on the other one. |
| Four dots | Four promises: it can't break, it's easy, it's yours and it's free. |
| A friendly head | Two white spots, just like a real ladybug. BugOS is never scary. |

The whole bug is drawn with round shapes and one straight line: the gap between the wings.

### Which file do I use?

All files are in [`branding/logo/`](../branding/logo/) (and as PNG in [`branding/png/`](../branding/png/)).

| File | When |
|---|---|
| `bugos-logo.svg` | The bug with the word BugOS, on a light background. **This is the normal logo.** |
| `bugos-logo-white.svg` | The same, on a dark background or a photo. The head is light, so it doesn't disappear. |
| `bugos-mark.svg` | Just the bug, in color. When there is little space. |
| `bugos-mark-dark.svg` | Just the bug, on a dark background (light head with dark eyes). |
| `bugos-mark-system.svg` | Inside BugOS itself: the head changes color along with light and dark. |
| `bugos-mark-ink.svg`, `-white`, `-red` | In one color, for example for a stamp, sticker or laser. |
| `bugos-icon.svg` | App icon: the bug on a dark, rounded tile. |
| `bugos-icon-light.svg` | App icon on a light tile. |
| `bugos-wordmark.svg`, `-white` | Just the word BugOS. |

### Rules for the logo

- **Space around it:** keep at least the width of the bug's head free on all sides.
- **On dark:** always use a dark variant (`-dark` or `-white`). The normal bug has a black head, and that disappears on a dark background.
- **Not too small:** the bug at least 16 pixels, the logo with the word at least 96 pixels wide.
- **Don't:** stretch or squash it, rotate it, give it other colors, put a shadow or border around it,
  or set the word BugOS in a different font.

## Colors

<img src="../branding/colors.svg" width="760" alt="The BugOS colors for light and dark, with their color codes">

- **Red is used sparingly.** Use it for the most important button, something that is selected, and the logo. Not for large areas of text.
- **Gray is a little warm.** Our grays have a tiny bit of red in them. Never pure gray.
- **Good, warning and error** are only for messages (green, orange and red), always together with a symbol (✓, !, ✕) and text. Color alone is not enough: not everyone sees colors well.
- **The logo** uses a gradient from coral to red: `#FF5C50` → `#E52F3E` (left wing) and `#EE3F49` → `#C41D3A` (right wing), with ink `#16171C`.

The colors are also in the code: [`bugos_ui.py`](../system_files/usr/lib/bugos/python/bugos_ui.py) (apps),
[`BugOSLight.colors`](../system_files/usr/share/color-schemes/BugOSLight.colors) and
[`BugOSDark.colors`](../system_files/usr/share/color-schemes/BugOSDark.colors) (desktop).

### What you have to see (December 2026)

The greys used to be so close together that a chosen row, a button and a folder hardly showed. Now these are the lowest contrasts, in
light, dark and true black (`tools/test_palette.py` checks them; everything that is made from the colours follows):

| What | On the page | On a card |
|---|---|---|
| Quiet text (`tekst2`) | 7:1 | 7:1 |
| The quietest text (`tekst3`) | 5.5:1 | 5.5:1 |
| The edge of what you can click (`rand_sterk`), a switch that is off | 3:1 | 3:1 |
| The edge of a card, a line (`rand`) | 1.4:1 | 1.5:1 |
| A chosen row, a button (`knop`) | 1.2:1 | 1.3:1 |
| A folder | 3:1 | |

Folders are slate, not pale grey; an archive stays amber, so you tell them apart at once. Who wants more: the contrast themes.

### Dark, and true black for OLED (December 2026)

Dark is made for deep-black screens (OLED, mini-LED) as much as for ordinary ones:

- **A near-black base** (`#0B0B0D`), not a grey one. Grey "blacks" look washed out on an OLED and light up the whole
  panel.
- **Clear steps up**, each one a little lighter: the page (`#0B0B0D`), a card or list (`#1A1B1F`), a card under the
  mouse (`#24252A`); a button (`#2F3035`), under the mouse (`#3C3D44`) and pressed (`#494B53`). Every button has the
  same three states in every app: rest, hover, pressed.
- **One grey for what is off** (`text_off`: `#7C818B` on dark, `#7E828F` on light): the words and the icon of every
  button, row, field and menu entry that you cannot use now. A contrast theme uses the grey of its outlines for it.
- **Neutral greys.** The old dark greys had a blue cast that looked purple on an OLED; the surfaces are now neutral.
- **Text always readable:** normal and secondary text reach WCAG AA (4.5:1) on every surface; the soft red of what you
  chose is a little richer (`#4A1720`), with red text on it that still reaches 4.5:1.
- **Tooltips stay dark** in dark (a lifted surface with a thin edge), never a bright block that flashes at night.
- **True black (OLED)** is a switch under Settings > Display and appearance > Appearance, **on by default** since
  December 2026: `bugos-theme inloggen` turns it on once per account (marker `~/.config/bugos/zwart-standaard`), and
  whoever turns it off keeps it off. In dark, the page and the
  sidebar become pure `#000000` (an OLED pixel is then simply off) and the cards, buttons and lines move down a step so
  they still stand out. The colours are `ZWART` in `bugos_ui.py`; everything outside the apps has a variant called
  **BugOSBlack** (colour scheme, Kvantum style, title bar, terminal, Windows programs), made by the same generators.
  The BugOS shell follows the window colour of that colour scheme (pure black means true black): the taskbar, start
  and quick menu, menus, calendar, notifications, tooltips, window previews and the OSD get a `#000000` surface
  (`surface` in `Design.qml`, made by `tools/design/make_qml.py`) with their thin edges kept, and Alt+Tab, the
  overview, the logout screen, the lock screen and the splash go black as well. BugOS's own wallpaper (the Dot, when
  nothing else is chosen or "Dot (dark)" is) becomes its true-black version in `contents/images_black` (made by
  `tools/wallpaper/make.js`); a photo of your own is never changed. The login screen keeps the dark Dot: it is the
  same for everyone on the computer, and true black is a choice per person.

### Text on the screen

Text is smoothed in grey with slight hinting, never with coloured (RGB) subpixels: OLED panels do not have the R-G-B
stripe that subpixel smoothing expects and would show red and blue edges around letters. This is set for every
program (fontconfig, KDE and GTK); what you choose yourself in KDE's font settings still wins.

### Movement

Calm and quick, never in the way. Windows fade in while they grow from 90 % (about 170 ms), menus and pop-ups fade, a
page in a BugOS app fades in when you switch to it, switches glide. KDE's animation speed is 0.85; the light mode
for slow computers turns all of it off.

## Fonts

| Font | What for |
|---|---|
| **Inter** | All text in BugOS itself: menus, buttons, apps and their headings. Big numbers and names are thin (300), headings semibold (600). |
| **Funnel Display** | Only the word BugOS: the logo, the boot screen and the website. Not in the apps (since the redesign of December 2026). |
| **Atkinson Hyperlegible Next** | Body text on the website. Made especially to be extra easy to read, also for people with poor eyesight. |
| **JetBrains Mono** | Code and the terminal. |
| Segoe UI | Only in BugOS Overstap on Windows (there it belongs to Windows itself). |

All fonts are free and open (license: SIL Open Font License).
They are in [`branding/fonts/`](../branding/fonts/) and are also included in BugOS itself; Inter (the text font) is only in [`system_files/usr/share/fonts/bugos`](../system_files/usr/share/fonts/bugos).
The website uses its own copies and loads **nothing** from Google: that keeps your visit private.

## The wallpaper: "Stip"

<p>
  <img src="../website/assets/dot-light.webp" width="380" alt="The light Stip wallpaper: round layers from soft pink to red, with one black dot">
  <img src="../website/assets/dot-dark.webp" width="380" alt="The dark Stip wallpaper: round layers from deep red to coral, with one black dot">
</p>

Round layers that run from light to deep red, with one black dot ("stip" is Dutch for dot), like the spot on a
ladybug. There is a light and a dark version; BugOS picks the right one by itself.
The wallpaper also comes back in the welcome screen, the boot screen, the login screen,
BugOS Overstap and on the website.

To make it again (in 3840 × 2160 and 3840 × 2400):

```bash
node tools/wallpaper/make.js achtergronden
```

## The mouse pointer

<img src="images/cursors.png" width="760" alt="The BugOS mouse pointers on white, dark grey and black">

BugOS has its own pointer, **BugOS-cursors**: BugOS ink with a crisp white outline, so it is just as clear on a white
page, a dark window and OLED black; round corners and a soft shadow. The only colour is in the **busy ring**: a red
arc that turns smoothly around an ink ring (wait, and small next to the arrow for "starting"). Help, copy, link and
menu add a small ink badge with a white sign. Not allowed is a red ring with a line.

The pointers are drawn in code by [`tools/cursors/make.py`](../tools/cursors/make.py), as SVG (KDE draws them
sharp at any size and display scale, also when you shake the mouse to find it) and as classic files from 24 to 96
pixels for older programs. Settings > Easier to see > Bigger pointer keeps working with it.

## Shapes

- **Round, but not too round.** Buttons are pills (fully round), fields and list rows 8 pixels, cards 12,
  pop-ups and dialogs 16, windows 10.
- **Spacing:** we use steps of 4: 4, 8, 12, 16, 24, 32, 48.
- **Icons:** our own **BugOS line icons**: 24 × 24, line width 2, round ends. The same set
  is in the apps (`LIJN` in [`bugos_ui.py`](../system_files/usr/lib/bugos/python/bugos_ui.py), used
  as `lijn:naam`) and on the website. App icons are only the line drawing, without a tile (December 2026): the line takes the text colour, so it is dark in light mode and light in dark mode, with at most one red accent. Only real app logos (Firefox, Spotify) keep their own colour.
  On the taskbar (16 to 31 px) apps use their own small drawing (`apps/24`): the same glyph with thin, crisp lines of
  1.25 px, never the 48 px drawing scaled down. Tray icons are the theme's 16 px drawings (1 px lines); internet over a
  cable is a screen with a cable (`bugos-internet`, like Windows 11; the quick menu then shows an Ethernet tile), and the bell is the theme's `notifications` icon.
- **Notifications** (December 2026, design A): a card with a header line (app · time, close button), the app's icon
  in red on a soft red tile, the title and text, and the app's buttons as a bar along the bottom, equally wide. The
  notification centre groups them per app (newest app first) on soft tiles, with Do not disturb as a switch and
  Clear all in red at the bottom.
- **File types** (December 2026): you see what a file is without reading its name, by shape and by colour (never by colour
  alone): an archive is an amber folder with a zipper, a program or package a purple tile, a disc image a disc, a document,
  photo, song or video a sheet full of its own colour with a white sign, and plain text a white sheet. The extension is on it
  and in the list (and under a document's first page) the type stands in words. One place decides it all: `bugos_file_kinds.py`, for Files, the Open window,
  Extract, Start and the icon theme of the desktop (`tools/icons/places_paper.py`).
- **Files: finding things** (Beta): buttons above the files show one type (Archives, Programs, Documents, ...), in Downloads
  always and elsewhere from 12 files on. Downloads has the newest on top, "Today" and "Yesterday" as the date, and folders among
  the files; how you sort a folder is remembered for that folder. The search field knows types too ("zip", "photo").
- **Files: calm** (January 2027, Beta): one line over the files and nothing at the bottom. The name of the folder big (`titel`),
  how many items next to it, the buttons at the right. The free space stands in the sidebar, at the right of each drive
  (its size while it is not open); the icon size is under "..." > View > Icon size (and Ctrl + mouse wheel). A tile has the name at 14 px; the type in words stands under it only for a
  document with its first page as its picture.
- **Files: tabs** (Beta): a row of pills above the folder's name, only from the second tab on, each with its own place, Back,
  search and choice. Ctrl+T, a middle click or "..." > New tab open one; the + stands after the tabs. The open tab is on
  `knop`, the others have an outline (`rand_sterk`).
- **Files: buttons** (Beta): only what you can use now, never grey ones. Nothing chosen: New, Sort, "..." (and Paste when
  there is something to paste). Something chosen: Rename, Cut, Copy, Delete, "...". Buttons that come and go stand at the
  left, so the others do not move. In a narrow window the words go first, then the buttons at the end, which are in "..."
  then. For the keyboard it is one stop with arrows. Files has no floating bar.
- **Files: groups by date** (December 2026, Beta): a heading of 34 px (13 px semibold, `tekst2`) with a thin line (`rand`) after it.
- **Files: preview pane** (December 2026, Beta): 260 px at the right with a line before it, off until you ask for it. The files keep
  at least 300 px, else the button is grey and says why; so it does in the columns, which have their own preview.
- **Files: columns** (December 2026, an option next to the tiles, which stay the default): every folder is a column
  and the folder you choose opens in the next column, so the whole path stands side by side; at the end, a preview
  of the chosen file. Rows are 30 px with a small folder or paper, the folders on the way are the same calm grey as
  a chosen tile, and a thin line separates the columns. The choice is kept per account.
- **Only what needs attention gets color.** If everything is fine, it stays calm gray with a
  small green dot. A problem turns orange or red, with a button that fixes it.
- **No emoji** in apps and on the website. Real icons are fine.

## How we talk

English is the default language of BugOS; Dutch is a built-in translation. The same rules apply to both.

| Not like this | Like this |
|---|---|
| An error has occurred (code 0x80070005). | That didn't work, because you don't have permission. Press "Try again" and choose "Yes" when Windows asks. |
| Rollback to previous deployment | Back to yesterday's version |
| Container | Box |
| Install Flatpak | Install |
| OK | Say what happens: "Copy files", "Make USB stick" |
| Formal and distant ("U" in Dutch) | Talk directly to "you" ("je, jij" in Dutch) |

- **Short sentences.** One thing per sentence.
- **Say what happens** and what someone can do. Never blame anyone.
- **Ask first** when something could be lost, and say exactly what: "Everything on the USB stick will be erased."
- **Need a difficult word?** Explain it right away, in brackets or in a second sentence.

## Making the files again

| What | How |
|---|---|
| All logos (SVG) | `python3 tools/brand/make.py` (needs `uharfbuzz` and `fonttools`) |
| Logo as PNG | `node tools/brand/png.js branding/logo/bugos-icon.svg branding/png/bugos-icon-512.png 512` |
| Wallpaper "Stip" | `node tools/wallpaper/make.js <map>` |
| Color chart above | `branding/colors.svg` (just an SVG; change the codes when the colors change) |
| Website | Edit `tools/website/page.html` and run `python3 tools/website/build.py`. It puts the real logo and the construction drawing into `website/index.html`. |

The PNG and wallpaper helpers use Chromium through [Playwright](https://playwright.dev).

## The app shell

All BugOS apps (Files, Settings, Task Manager, Store) sit in the same shell, from `bugos_ui`:

- **On the left** a 248 px sidebar with the **name of the app** (16 px semibold, rol `appnaam`; the app icon is in
  the title bar), the sections,
  and at the bottom a quiet button for advanced users ("More settings", "System monitor").
- **On the right** pages with a big title, one sentence of explanation, and cards. The content is never wider than
  880 px: that reads calmly, even on a big screen.
- **Rows** (`Rij`): icon, name, one line of explanation, and on the right a switch, a button or an arrow.
  A row should preferably be clickable itself (click the network to connect); separate buttons only where they are
  really needed, the rest behind "…".
- **Choosing** happens with a floating bar at the bottom (`ActieBalk`): "Firefox · Close · Force close". (Files has its buttons beside the folder's name.)
- **Headings** above cards are normal sentences ("Networks nearby"), not all capitals.
- **Red** is only an accent: the main button, a switch that is on, the selected section on the left. Meters,
  small charts and selected tiles are gray; folders have a soft BugOS tint.
- **Notifications** (`Melding`) appear at the top of the page and disappear by themselves, with at most one button
  ("Undo").

## The desktop

- **Taskbar**: by default fixed across the whole width at the bottom, 56 px high and always visible (the owner's choice over the design's floating bar; floating and hiding on hover are options). Start (the ladybug) and the pinned apps in the middle, no search box (Start searches as you type); on the right the tray, one button for Wi-Fi, sound and battery (the quick menu) and the clock. A pinned app that is not installed is not shown. Settings > Appearance > Taskbar changes it, and bugos-shell follows every choice at once (it reads `~/.config/bugos/taakbalkstijl`):
  - **Sizes** (on Normal; they follow the bar's height h): Start 44 × 44 (h − 12) with a 30 px ladybug; app buttons 46 × 50 (h − 6) with the app's own icon (no tile, see Icons) in a 34 px place; the quick menu and the clock 40 high (h − 16), the quick menu 12 px inside on each side (Wi-Fi and sound 16 px, battery 18). Every bar button has 11 px corners, a soft plate when you point at it (white 8 % on dark), and a stronger one (white 12 % on dark, black 8 % on light) while it is pressed or its menu is open. That stronger plate is the one on Start and the quick menu in the step 6 design: that picture shows the start menu and the quick menu open at the same time, and the clock (whose calendar is closed) has none. At rest they sit on the bar without a plate. Small is 48 px, large 64.
  - **App state**: under the icon, 4 px below it, a 16 × 3 pill for the app in front (#FF6B78 on dark and true black, the accent on light) on a soft plate (white 12 % on dark), a 5 × 3 grey dot (#C0C4CD on dark) for an app that is open, nothing for a pinned app that is not. An app that asks for attention: the pill on a plate of the accent at 30 %, until its window is in front. Too many apps for the room: the buttons get narrower, then the rest goes behind a "More apps" button (•••) with a menu, like Windows 11; nothing runs under the tray or the clock.
  - **Clock**: two lines, 12 px, right-aligned: the time in medium weight, under it a short date in grey in the system's language ("wo 9 dec.", "Wed 9 Dec", in US English "Wed Dec 9"). There is no separate bell: like Windows 11 the clock opens the notifications above the calendar, carries the number of new ones on a small red badge, and shows a struck-through bell while Do not disturb is on.
  - **Clicks**: a click on the bar while Start or a menu is open closes it and does what you clicked (an app, a tray icon, the quick menu) in one go; a click on an empty part only closes it. Right-click on an empty part: Task Manager, Show desktop (Show open windows while the desktop shows; it follows KWin) and Taskbar settings (Settings > Taskbar). Clicking the bar never takes the keyboard from the window you are in. Only a click on an empty part with nothing open gives it to the bar: every app button then works with Tab, Enter or Space, and the Menu key or Shift+F10 for its menu (Start and the tray icons too); Esc goes back to the window.
  - **Style**: **Fixed** (the default: a full-width bar against the edge, square corners, a thin line on the inside), **Floating** (8 px off the edge, rounded corners, glass with a soft shadow; windows keep the bar and the gap free) or **Dock** (only as wide as Start and your apps, centred and rounded, with the tray and the clock in their own small rounded part in the corner).
  - **Place**: bottom (default) or top. The menus, previews and notifications then open below the bar. bugos-shell has no bar on the left (the classic Plasma desktop does).
  - **Hide automatically**: Never (default), Smart (the bar slides away only when a window on the current desktop and activity would go under it) or Always (it slides away and comes back when the mouse touches the 2 px strip at the edge or you press the Windows key). It stays while you point at it or while one of its menus or previews is open, and hides 0.6 s after you leave, with a short slide. While it can hide, windows get the whole screen.
  - **Fullscreen**: whatever the setting, the bar steps aside on a screen where the active window is fullscreen (a game or a video), also a game in borderless fullscreen that covers the screen without being maximised. A window that is fullscreen to KWin (which keeps it above the bar) makes the bar slide away and keep its 2 px strip at the edge; a borderless game makes the bar's window go away completely. Only a real window counts: one with a taskbar button and a name, a size, not minimised or hidden (a leftover helper window of an uninstalled Windows program does not). It comes back as soon as another window is active (Alt+Tab), and always while Start or another of its menus is open (the Windows key). Other screens keep their bar.
  - **Size** (normal, small, large), **Start and your apps** (centred or left), **Names next to apps** (icon only or with the window name), **Search** (off, a search box or a button; both open Start), **Background** (glass or solid; true black always solid), **Clock** (time and date, time only, or with seconds), **Windows of one app** (together on one button, or a button for every window) and **Several screens** (a bar on every screen or only on the main screen).
  - Glass is blurred where the compositor and the image's KF6 WindowSystem allow it; without that it is just translucent.
- **Start menu**: one big search bar that finds apps, your files and folders (Beta) and settings (typing anywhere in Start searches; the best match on top, then a group for each, `StartMenu.searchRows`, and files by `bugos-start-data --find`: names only, nothing is indexed or sent anywhere), then one scrolling page like the Windows 11 start menu: pinned apps as tiles (as many rows as you pin), recent files ("Recommended"), and below them **Recently used**: the last 15 apps you used, newest first, so Start shows what you actually use (a fresh install shows "Apps you open will appear here."; "All apps ›" opens the full list from A to Z under small letter headers, 12 px semibold, gray). At the bottom your name with Lock and the power button. Only "Shut down" turns red when you point at it.
  - "All apps ›" next to Pinned scrolls to All apps and marks the first app. The arrows move from the search field over the tiles into the list and back, Enter opens, the Menu key or a right-click gives the app's menu (Pin to Start, Pin to taskbar, Uninstall), Esc closes.
  - Settings > Display and appearance > Start menu chooses what comes below Pinned: **Recently used** (the default: up to 15 apps, newest first, only installed apps and no Settings pages; an app counts as soon as it starts by any route: Start, a pinned taskbar button, Files, a `.desktop` file, a terminal, or a Flatpak app like Chrome or Steam (bugos-shell sees its systemd unit appear: `app-flatpak-<id>-<pid>.scope`, `app-<id>-<random>.scope`, `app-<id>@<random>.service`; apps started at sign-in do not count), and when a window of it opens, on any virtual desktop; switching desktops does not count. Start reads the list again each time it opens, and finds an app by its desktop id, so it survives signing out, restarting and an app moving between the system and user Flatpak installation), All apps or nothing, and All apps as a list (the default) or a grid of tiles like Pinned (no letter headers). bugos-shell reads `~/.config/bugos/start-menu` and changes at once; a saved "All apps" stays. The list (`~/.config/bugos/start-recent-apps`) is only kept while Recently used is chosen and while Settings > Privacy > "Remember the files you opened" is on; otherwise it is cleared. Turning that switch off, or "Clear the list of recent files", empties the list at once (Settings writes `[]` to it, and `~/.config/bugos/remember-recent` tells the shell to read the switch again). The Plasma start menu (no bugos-shell) keeps All apps below Pinned.
- **Quick menu**: six big tiles (on = red gradient, off = calm flat tile), a volume slider and, under it, a brightness slider. Brightness goes through PowerDevil's `org.kde.ScreenBrightness` (a laptop panel, or an external monitor over DDC/CI: `ddcutil`, `i2c-dev` and the `60-bugos-ddc.rules` uaccess rule ship in the image), else the laptop backlight; like Windows 11 there is one slider (the built-in panel, else the first monitor), and it is hidden when no screen can change it. Settings > Display shows the same value. A small arrow next to a tile opens the matching page in Settings.
- **Shutdown screen**: dark over the whole screen, one question in plain words ("Shut down the computer?"), big tiles and one red tile. "Never mind" or Esc goes back.

## One system, one look

BugOS should feel like one whole, the way Windows 11 or macOS do. Every window, menu and pop-up uses
the same surfaces, shapes and letters, whether it is a BugOS app, a KDE program, a GTK program (Firefox,
GNOME apps), an app from the Store (Flatpak), the terminal or a Windows program.

- **One source.** Colors (`KLEUREN`) and sizes (`MATEN`) live only in
  [`bugos_ui.py`](../system_files/usr/lib/bugos/python/bugos_ui.py). Everything else is made from it:

  | Part | Made by |
  |---|---|
  | BugOS apps | `bugos_ui` style sheet (directly) |
  | Start menu and quick menu | `Design.qml`, made by `python3 tools/design/make_qml.py` |
  | KDE programs (buttons, fields, lists) | Kvantum themes `BugOS` / `BugOSDark` and the color schemes, by `python3 tools/kvantum/make.py` |
  | Taskbar, tray pop-ups, notifications | Plasma style `bugos`, by `python3 tools/plasma/surfaces.py` and `buttons.py` |
  | Icons | Icon theme `BugOS`, by `python3 tools/icons/make.py` |
  | GTK programs (Firefox, GNOME apps) | A thin layer `bugos.css` on top of Breeze-GTK, by `python3 tools/gtk/make.py` |
  | Store apps (Flatpak) | The same Kvantum and GTK files, read-only; `bugos-flatpak-style` adds the style extensions |
  | Terminal | Konsole profiles and colors `BugOS` / `BugOSDark`, by `python3 tools/konsole/make.py` |
  | Windows programs (Wine) | System colors `licht.reg` / `donker.reg`, by `python3 tools/wine/make.py` |

  CI fails when a made file is out of date. Never change a made file by hand.
- **One surface per window.** The title bar, the toolbars, the sidebar and the page all have the window color
  (`achter`). Content sits on white cards (`vlak`) with a hairline (`rand`). No differently colored sidebar. The line
  under the title bar (1 px `rand`) follows the design canvas, step 2: the title bar KWin draws around *other* apps
  (Dolphin, Kate, Wine programs) has it, because their own toolbar or page starts right below in another color. A
  BugOS app never gets it from KWin: its own header row continues the window surface, so there is no line between
  the title bar and the window. Once a BugOS app draws its own bar (the window title bar of the design,
  `bugos_titlebar.TitleBar`), it draws the line only where its canvas artboard has one (Settings, Files, Text editor,
  Terminal, PDF, Music, Store and the Photos viewer do; Task Manager and Calculator do not). Over a photo the Photos
  bar is the bar of the dark stage in every theme (`TitleBar.set_stage`): the dark tokens, one step up from the
  stage, with a dark hairline, so the light theme has no light strip over the dark viewer.
- **The window title bar.** One 38 px bar per window (44 for tool windows) holds what the KWin bar, the tab row and
  the menu bar did together, in three zones: left the menu or Back and the title (12.5 px Inter medium) or the tabs,
  centre the search field, a segment or the document name (truly centred on the window; in Calculator and the Snipping
  Tool, as on the canvas, centred in the free room between the left and the right zone), right the actions, 12 px,
  then minimize, maximize and close (44 x 30, touching, 6 px corners, a 1.6 px line glyph; close turns red under the
  pointer). A click right above, below or outside of a button is for that button, so the corner of the screen closes a
  maximized window (`TitleBar.near_button`).
  Sizes and glyphs live in `TITLE_BAR` and `WINDOW_GLYPHS` in `bugos_ui.py`; an inactive window dims the title and the
  glyphs. An app that draws this bar is listed in `/usr/share/bugos/own-title-bar`; its window buttons only show when
  the BugOS window decoration is active, so a window never has two sets; they follow a switch of the decoration
  while the app runs (the app watches kwinrc). `tools/test_titlebar.py` checks the bar.
  Choices for the owner to confirm: the search field in the bar sits one step below the bar, as in the canvas (a
  #F2F0F0 field on a white bar): `knop` on the `achter` bar in light, `vlak` in dark and true black, with a `rand`
  border (2 px `accent` with focus, like every field); typed text is 12.5 px like the hint. The search pill of
  Characters (step 12) follows its canvas: a `vlak` pill without a visible border, also with focus (the caret shows
  the focus). The bar's minimum width covers the left zone, a fixed centre group and the right zone, so a window never
  gets so narrow that the centre is cut off. A new window's first focus goes to its content, not to the ≡ button; Tab
  still reaches ≡. Known limit: a right-click on the bar opens KWin's window menu at the window's top-left corner, not
  under the pointer as KWin's own bar does (`show_window_menu`; still open: the decoration or a KWin script has to
  open it at the pointer).
- **The bar, app by app** (left | centre | right, as each app's own artboard draws it):

  | App | Left | Centre | Right |
  |---|---|---|---|
  | Settings (step 7) | Back 32 x 30, 8 px, "Settings" over the sidebar | search 340 x 28 | min, max, close |
  | Files (step 3) | Back, Forward, the path from x 88 (Trash and Storage put their name there) | search 320 x 28 | Paste, Empty trash or Safely remove when they apply, the view toggles, 12 px, min, max, close |
  | Text editor (steps 3, 3b) | ≡, the tabs (red dot = not saved), '+' | | Find (and the explorer in Extended), 12 px, min, max, close; compare: the 'a ↔ b' tab, then the number of differences and up and down |
  | Terminal (step 3) | ≡, the tabs (a prompt glyph and the folder or host), '+' | | min, max, close |
  | PDF reader (step 9) | ≡ in `tekst`, the tabs 28 high, 2 px apart, '+' | | Find, Print, min, max, close, all touching |

  The window buttons touch in every bar, 12 px after the last action (`set_action_gap`: 8 in the Photos viewer, none in
  Task Manager). The status line under Files and the editor has 12 px text from x 14 (32 px high).
  Tabs: the name is never cut while it fits; when the tabs do not fit, a name shorter than 110 px stays whole and the
  bar scrolls, with two flat 28 x 28 chevrons at its right end. The x to close a tab is an 8 px '×' in a 24 x 24 button (
  1.4 px line, `tekst3` softened toward the tab); where the canvas draws none (editor, terminal) it only shows
  under the pointer and fades out the end of the name instead of shortening it. Glyphs have a real 1.6 px line,
  except a detailed 14 px one such as the printer (1.2 px, `DETAIL_LINE`), whose gaps would fill up. The terminal's
  bar is one surface with the terminal: dark (black in true black) while the terminal is dark, also when the rest of
  BugOS is light (`TitleBar.set_palette`).
- **Pop-ups are small windows.** Tray pop-ups, the start menu and the quick menu have the window color with white
  tiles and cards inside, 16 px corners and the same soft shadow.
- **One size scale.** Buttons are pills (32 px high, 40 for the big main button). Fields, list rows, menus and
  tooltips have 8 px corners, cards and tiles 12, pop-ups and panels 16. Round buttons with only an icon are
  circles. Sliders: track 6 px with a coral-to-red fill, a white knob of 18 px. The on/off switch is 44 x 24, and a click anywhere on its
  row flips it.
- **One set of letters: Inter.** Text 13 px, small 12 px, row names 14 px, section headings 12 px semibold, page
  titles 22 px semibold, big numbers and names (a version, a percentage, a file name) 32 px thin (300). Code is
  JetBrains Mono. The window title uses Inter medium.
- **One way to point and choose.** Pointing at something gives a calm gray (`knop`); the chosen item in a sidebar
  is bold on that same calm gray; keyboard focus is a 2 px red ring. The ring shows only once someone uses the
  keyboard (Tab, arrows), never when a window opens or after a click, like `:focus-visible` on the web; text fields
  keep their red edge while you type in them. A control that has the accent colour itself (the main button, a switch, a
  card or picture to choose) gets the ring around it, 2 px outside its edge (`bugos_ui.ring_around`); a list shows it on
  the row you are on, and a page that scrolls is no stop for Tab. Red is only for the one button that matters and for "something still
  needs you" (a small red dot). `tools/test_design_rules.py` checks these rules for every app.
- **Dress, don't repaint.** Programs that are not ours keep their own layout. BugOS only gives them its colors,
  corners, sliders, switches and red accent, through the route the program itself reads (the color scheme, a
  GTK layer, the terminal profile, Wine's system colors). We never patch one program at a time, and what
  someone chooses themselves (another theme, another terminal profile, removing the GTK layer) stays.
- **As little KDE as possible.** The owner's goal: every surface someone sees or hears is BugOS's own, looks like
  BugOS and speaks plain BugOS words. When a KDE part cannot be replaced yet, we hide it or silence it, safely.
  What is still KDE, and why, is listed in [STANDALONE.md](STANDALONE.md#wat-nog-kde-is).
  - The lock screen and the sign-out screen are BugOS's own. The login screen (Plasma Login) only has the BugOS
    wallpaper and the name BugOS; its layout and words are KDE's, so the BugOS login screen (the SDDM trial) is
    the goal. The boot screen and the boot menu carry the BugOS logo and name.
  - Sounds that only say "KDE" are off: signing in and out, plugging in a device, the password window. The mouse
    pointer (Breeze) and the remaining system sounds (Ocean: the bell, message boxes, low battery) stay until BugOS
    has its own pointer and sound theme; they are calm, and useful feedback should not go silent.
  - Programs that draw everything themselves (Steam, games, Electron apps such as Discord) keep their own look.
