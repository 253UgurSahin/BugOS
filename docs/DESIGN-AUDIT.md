# Design audit of the BugOS apps (December 2026)

The owner said that many windows do not look like "the design". This page checks every BugOS window against that
design, lists what was off and how it was fixed, and lists what was left alone on purpose.

**The design** is [BRAND.md](BRAND.md), mainly "One system, one look":

- one surface per window;
- pop-ups are small windows;
- one size scale;
- Inter;
- keyboard focus is a 2 px red ring;
- red only for the one button that matters.

The palette and sizes are in [`tools/design/tokens.py`](../tools/design/tokens.py) and `bugos_ui.py`. The reference
screenshots are in `docs/images/explorer` and `docs/images/switch`. Those screenshots are older than the December
redesign (display font, pink selection, true black). Where they and BRAND.md disagree, BRAND.md is followed.

**How the audit was done**

1. Every GUI program in `system_files/usr/bin` and `usr/libexec` was started offscreen at 1280 x 800, in light and in
   dark, and grabbed right after its window opened. That covers 26 apps and dialogs, plus the question window and
   the file chooser.
2. Each screenshot was compared with the rules above.
3. After the fixes the same set was taken again, also in true black.

[`tools/test_design_rules.py`](../tools/test_design_rules.py) now checks the rules that can be measured, so they stay
fixed. It is also in CI.

## What was off, and the fix

| App or window | What was off | Fix |
|---|---|---|
| **All apps** (Cloud backup ≡, Videos ≡, Settings, Store, Files, Task Manager …) | The red focus ring showed when a window opened, before anyone touched the keyboard. Qt's `:focus` is also true when Qt gives the first button the focus, after a click and after `setFocus()`. Cloud backup and Videos showed it on the ≡ button. | Fixed in one place, `bugos_ui.py` ("focus ring"). One `focusChanged` slot gives the focused widget `ring=true` only when its window has Qt's `WA_KeyboardFocusChange` mark (set by Tab, Shift+Tab or a shortcut; cleared by a click or by code). Style sheets now ask for `[ring="true"]` instead of `:focus`, and painted widgets ask `ring_zichtbaar()`. The special case on the ≡ button (`_MenuKnop.focusInEvent`) is gone. Text fields keep `:focus`, because you type in them. |
| **Dialogs**: question (Yes), Print, Snipping Tool ("Try again"), Videos ("Open Videos folder") | The default button had the red ring at start. | Same central fix. |
| **Settings, Files** (`Venster(kopbalk=True)`) | White top row and status line with a hairline, under a grey title bar: two surfaces. | `#vensterkop` and `#statusregel` use the window colour (`achter`), with no line. |
| **Photos, PDF reader, Terminal, Videos, Music** | Same: white top bar with a line under it. Music also had a white player bar and a line beside the sidebar. | Top bars, the player bar and the sidebar use `achter`, with no line. |
| **Quiet pattern**: Switch, Archives, Characters, Quarantine, Snipping Tool | On light the window was white (`vlak`) under a grey title bar. The row hairline was its own colour, not from the palette. | `bugos_rustig.achter()` returns `achter` in both themes and `lijn_kleur()` returns `rand`. The line under the Snipping Tool toolbar is gone. |
| **App name, top left** | Four styles: `kop3` 14 px (Settings, Task Manager), `appnaam` 16 px (sidebar apps), `appnaam_klein` 13 px (quiet pattern, Photos, Music, Videos). Help showed no name. | One rule for `rol="appnaam"` and `#appnaam_klein` (16 px semibold). Settings and the tabs shell use `appnaam`. New `app_naam_label()` in `bugos_shell`, used by Help. |
| **Videos** | Two red buttons on one screen ("Open" in the header and "Open a video" in the empty state). | The header "Open" is a plain button. |
| **Task Manager** (dark) | The app icon tile was a light block (`#E9E7E6`) on a dark row. | Uses `knop`. |
| **Task Manager** (every page but the Overview) | Only the Overview had the new look. The other pages opened with a loose grey sentence, used bordered tables with brown heat cells, small graphs with a hard frame, and margins of their own. | One design kit, `bugos_tasks_kit.py`, taken from the Overview: the page frame (`tm_pagina`, 28/12/28/24, at most 1400 wide), `SectionHeader` (title, count, explanation), `ListToolbar`, `HeroCard` and `StatCard`, `MetricRow` and `Meters`, `TmTabel` (rows like the Overview's, thin bars in the meter colour, the chosen row a card, the empty state inside the list) and one graph painter. Every page uses it; `tools/test_task_manager.py` checks that. |
| **Calculator** | Hard-coded colours for the operator keys, the "=" sign and the scientific keys. | Taken from the palette: `tekst` / `vlak`, `accent_tekst` and `tekst2`. |
| **Welcome** (theme preview) | Hard-coded preview colours, slightly off the palette. | Read from `KLEUREN` and `ROOD`. |
| **Characters** | Search was a pill (round ends, no edge) while every other field is an 8 px field. | Uses the standard field. Only its height and padding are set. |
| **Quarantine** (program chooser) | The list inside the card was an unstyled Qt list (frame, blue selection). | Transparent list with 8 px rows and a calm grey on hover and when chosen, like other BugOS lists. |
| **Print, "App stopped working"** | White dialog background (`vlak`), so cards had no surface to sit on. | Window colour (`achter`). |
| **Shared code** (Files breadcrumbs, disk rows, legend, zoom slider; Settings choices and pictures; Task Manager tiles and rows; password window; Store, Snipping Tool, Music, Videos buttons) | Each had its own `:focus` rule, so each showed a ring after a click. | Each now uses `[ring="true"]` (or `ring_zichtbaar`). |

## Left alone on purpose

| What | Why |
|---|---|
| Text fields and editable combo boxes show their red edge while focused, also after a click | You type in them, so their focus always matters (the same as `:focus-visible` for inputs on the web). |
| Text editor: Notepad-style layout | Recent, deliberate work. |
| Settings sidebar sub-pages | Recent, deliberate work. |
| No app icon inside the window | The title bar shows it since dc5bc73, so the window does not show it a second time. `app_naam_label()` could take an icon later. |
| True black | Recent, deliberate work. The design test checks light and dark; screenshots were also taken in true black. |
| Music: white list area | That is the content (a document-like list), not a bar. Content on `vlak` is allowed. |
| Quiet pattern: hairline lists and red-underline text tabs; the 32 px thin title in Switch | Steps 11 and 12 of the quiet pattern. The title now uses the 32 px size from BRAND.md, which used to be 30 px. |
| No ≡ + name row in Calculator, Windows programs, Android apps, Quarantine chooser, Characters, Text editor, PDF reader, Terminal | The page title, mode or document tab is the window's identity. Files shows the place. |
| Photos and Videos: dark stage in both themes | A photo or video looks best on dark. These colours are listed in the design test with their reason. |
| Syntax, terminal, pen, playlist and file-type colours | They are data colours, not surfaces. They are listed per file in the design test. |
| PDF reader: search and edit bars; the compare header in the Text editor | These are bars inside the document area, not window bars. |

## The design test

`python3 tools/test_design_rules.py` runs in about a minute and is part of CI.

**Without starting anything:**

- Colours in the GUI code must come from the palette. Exceptions are listed per file, each with a reason. An
  exception that is no longer used also fails.
- Style sheets may not use `:focus`, except for text fields.

**For every app and dialog, in light and dark:**

- No widget has `ring=true` and no red ring layer shows at start.
- The bottom-left corner of the window has the window colour (not checked for the Terminal, which is dark by
  design).
- For the main windows:
  - the top row has the window colour;
  - there is no full-width line in the top 56 px;
  - at most one red main button shows;
  - the apps that show a name have exactly one `appnaam` label.

`tools/test_native_layout.py` also checks the ring step by step:

1. No ring when a window opens.
2. None after `setFocus()`.
3. Tab and Shift+Tab move the ring.
4. The ring is red at the button's edge.
5. A click takes the ring away.

Run against the code from before this audit, the design test reports 71 failures.

## What cannot be checked offscreen

- **Real focus on Wayland.** Window activation, focus coming back after Alt+Tab, and the ring after a global
  shortcut depend on KWin. See the checklist in [TESTING.md](TESTING.md#the-new-design).
- **Some windows run without their real content:**
  - The Snipping Tool editor needs a real screenshot.
  - The live password agent needs `gi`.
  - The AppImage installer and the file chooser portal need a session bus.
  - These were checked with their preview modes (`--voorbeeld`, `--preview`) or with the dialog that opens instead.
- **Real fonts.** The Inter and display fonts, and how they render at 125 % and 150 % scaling.
