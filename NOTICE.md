# Licenses in BugOS

## BugOS's own work: free to use, not for commercial use

Everything the BugOS project made itself (the apps, scripts, themes, logo, wallpapers, website and documentation in
this repository) is licensed under the **PolyForm Noncommercial License 1.0.0** ([`LICENSE`](LICENSE)).

Required Notice: Copyright 2026 Ugur Sahin (https://github.com/253UgurSahin/BugOS)

In plain words:

- **Allowed:** using BugOS at home, at school, in a library or at a non-profit; reading the source code, changing it and
  sharing your changes (with this license and the notice above), for any noncommercial purpose.
- **Not allowed:** using BugOS's own work to make money: selling it, putting it on computers you sell, offering it as a
  paid service, or using it inside a business. Want to use it commercially? Ask: open an issue on GitHub.

The source code stays open for everyone to read. Because commercial use is not allowed, BugOS's own work is
"source-available" and not "open source" in the strict sense of the Open Source Initiative.

**Earlier versions:** versions published before this change (up to and including commit `43d54db`, November 2026)
were licensed under GPL-3.0-or-later. Whoever got a copy of those under the GPL keeps the GPL rights for that copy.

## Work by others: their own licenses

BugOS is built on the work of others. Those parts keep their own licenses, and the license above does not change them:

| What | License |
|---|---|
| Everything in the BugOS system image that comes from Fedora Kinoite, KDE Plasma, Universal Blue, the Linux kernel, Wine, Flathub apps and other packages | Their own licenses (mostly GPL, LGPL, MIT and similar). They can be found inside BugOS in `/usr/share/licenses` and with `rpm -qi <package>`. |
| The fonts in `branding/fonts/`, `system_files/usr/share/fonts/bugos/` and `website/fonts/` (Funnel Display, Atkinson Hyperlegible Next, Inter, JetBrains Mono) | SIL Open Font License 1.1 (the `OFL-*.txt` next to each font) |
| `iso_live/src/build.sh` follows the example of Titanoboa (Universal Blue) | Apache-2.0 for the parts taken from that example |
| `system_files/usr/share/bugos/windows-tijdzones.json` (Windows time zone names from Unicode CLDR) | Unicode License V3 |
| `/usr/share/bugos/games-compat.json.gz` in the image (the Store's game compatibility, made by `build_files/games_compat.py`): contains information from the [ProtonDB report exports](https://github.com/bdefore/protondb-data), which is made available here under the Open Database License (ODbL) v1.0. The file is a derived database and is offered under the same license. | ODbL 1.0 (database), DbCL 1.0 (contents); texts in `/usr/share/licenses/bugos-games-compat/` |
| The anti-cheat data in the same file, from [Are We Anti-Cheat Yet](https://github.com/AreWeAntiCheatYet/AreWeAntiCheatYet) (Copyright © 2021 Starz0r, Curve) | MIT (`/usr/share/licenses/bugos-games-compat/AWACY-MIT.txt`) |
| LACT 0.10.1 (lact-headless: lactd daemon and CLI), installed in the system image from a pinned COPR RPM (ilyaz/LACT build 10917967, sha256 b0e8f66f561e65c2bed7688080a51bd1ded5530423bf62b2a97c1e93108cfde6) | MIT |
| umu-launcher 1.4.4 ([Open Wine Components](https://github.com/Open-Wine-Components/umu-launcher)), installed unchanged as `/usr/bin/umu-run` from its official release (version and sha256 in `build_files/build.sh`). It holds python-xlib 0.33, six 1.17.0, truststore 0.10.4 and urllib3 2.7.0; the licence text of each part is inside that file (`unzip -l /usr/bin/umu-run`) | GPL-3.0; python-xlib: LGPL-2.0-or-later; six, truststore and urllib3: MIT |
| Console mode's session scripts, vendored from ChimeraOS: [gamescope-session](https://github.com/ChimeraOS/gamescope-session) commit `73d2da84ace7f41006a0f85bd2fdb19ef593a464` (`/usr/bin/gamescope-session-plus`, `/usr/share/gamescope-session-plus/gamescope-session-plus`, `/usr/lib/systemd/user/gamescope-session-plus@.service`, Copyright © 2020-2023 Joaquín Ignacio Aramendía) and [gamescope-session-steam](https://github.com/ChimeraOS/gamescope-session-steam) commit `1a3fdb7fa15a4bba7204bef69702b7a10a297828` (`/usr/bin/steamos-session-select`, Copyright (c) 2023 ChimeraOS; `/usr/share/gamescope-session-plus/sessions.d/bugos-steam` is based on its `steam` session file). Unchanged apart from a header; the sha256 of each upstream file is in `/usr/share/gamescope-session-plus/UPSTREAM`, the licence texts are next to it (`LICENSE.gamescope-session`, `LICENSE.gamescope-session-steam`) | MIT |
| gpu-screen-recorder 5.12.3 (dec05eba), built in the `captures` stage of the Containerfile from the pinned source tarball (URL and sha256 in `build_files/gpu-screen-recorder.sha256`); only `/usr/bin/gpu-screen-recorder` is installed, without `gsr-kms-server`. Licence text in `/usr/share/licenses/gpu-screen-recorder/LICENSE` | GPL-3.0-only |
| BugSSH (by the maintainer of BugOS), built in the `bugssh` stage of the Containerfile from the commit in `build_files/bugssh/source.pin`, installed in `/usr/lib/bugssh` with Electron and its libraries (ssh2, basic-ftp, xterm.js, IronRDP's web client; their licence files stay in the folder) | BugSSH: all rights reserved; Electron and the libraries: MIT, Apache-2.0 and others |

## Contributing

By sending a contribution (code, a translation, a picture), you agree that it is licensed under the same terms as
BugOS's own work, and that the BugOS project may also license it under other terms in the future.

This is not legal advice.
