<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/logo/bugos-logo-white.svg">
    <img src="branding/logo/bugos-logo.svg" width="300" alt="BugOS">
  </picture>
</p>

<p align="center">
  <img src="docs/images/banner.webp" width="900" alt="BugOS: the computer that just works. Below it a laptop with the BugOS desktop.">
</p>

<p align="center">
  <a href="docs/TESTING.md">Try it</a> ·
  <a href="docs/PLAN.md">The plan</a> ·
  <a href="docs/BRAND.md">Brand style</a> ·
  <a href="docs/TRANSLATING.md">Translate</a> ·
  <a href="docs/WEBSITE.md">Website</a>
</p>

## The story

A *bug* is a little mistake in a computer. A ladybug eats the little bugs that ruin your plants,
and people say it brings good luck. That is why it is our logo: **BugOS cleans up the bugs**,
so you can simply do what you sat down at the computer for.

> **The Bugie test:** if Bugie can't use it without help, we make it again.

## What is BugOS?

BugOS is a free operating system. You use it just like Windows, but it **can't break**.
Did something go wrong after an update? Then you go back to yesterday's version in Settings, and everything is back the way it was. (Does it not start properly? Hold Shift or press Esc while it starts and pick the previous version for that start; then go back for good in Settings. After a start that failed, that menu shows by itself.)

| | |
|---|---|
| **Just easy** | Wi-Fi, Bluetooth, sound and printers work right away. Big buttons and everyday words. |
| **Apps in one click** | The BugOS Store has well-known, safe apps. Downloads from a website work too. |
| **Windows programs** | Double-click an `.exe` and it starts. Is there a better version for BugOS? Then BugOS suggests it. Missing Visual C++ or .NET? Add it in Settings > Apps and gaming > *Windows apps*, where you also install and uninstall Windows apps. Microsoft 365 (Word, Excel, PowerPoint, Outlook) goes in your start menu with one switch. |
| **Linux and Android apps from anywhere** | Double-click an AppImage and it lands in your start menu, with its own name and icon. Android apps run in their own windows (F-Droid or an `.apk`; no Google Play). |
| **Gaming** | Turn on "I'm going to play games" in Welcome and BugOS installs Steam for you through the Store. Game mode and controller support are built in, and there is a version with the Nvidia driver. |
| **Programming** | One switch sets up VS Code, containers and programming languages. |
| **Updates by themselves** | Quietly in the background, and only active when you restart. Rather choose yourself? You can do that too. |
| **Old computers too** | Does your computer have little memory? Then BugOS turns on light mode by itself. |
| **Yours** | No account needed, no ads, and BugOS collects nothing about you. |

## What it looks like

<table>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="website/assets/store-dark.webp">
        <img src="website/assets/store-light.webp" alt="The BugOS Store">
      </picture>
      <p align="center"><b>BugOS Store</b>: apps in one click</p>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="website/assets/help-dark.webp">
        <img src="website/assets/help-light.webp" alt="Troubleshoot in Settings">
      </picture>
      <p align="center"><b>Troubleshoot</b>: find and fix common problems</p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="website/assets/settings-dark.webp">
        <img src="website/assets/settings-light.webp" alt="BugOS Settings: everything in everyday words">
      </picture>
      <p align="center"><b>Settings</b>: Wi-Fi, sound, printers, signing in and more, in everyday words</p>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="website/assets/welcome-dark.webp">
        <img src="website/assets/welcome-light.webp" alt="BugOS Welcome: choose light or dark">
      </picture>
      <p align="center"><b>Welcome</b>: everything set up step by step</p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="website/assets/explorer-dark.webp">
        <img src="website/assets/explorer-light.webp" alt="Files, the BugOS file manager, showing a folder with holiday photos">
      </picture>
      <p align="center"><b>Files</b>: your photos and documents, just like in Windows</p>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="website/assets/backup-dark.webp">
        <img src="website/assets/backup-light.webp" alt="Backup with one button to a USB drive">
      </picture>
      <p align="center"><b>Backup</b>: one button, straight to a USB drive</p>
    </td>
  </tr>
</table>

## Try it

BugOS is still being built (version 0.5). Try it first on a spare computer or in a virtual PC.
[docs/TESTING.md](docs/TESTING.md) explains exactly how.

Still on Windows? The little program **BugOS Switch** (in [`windows-switch/`](windows-switch/))
checks whether your computer can run BugOS, takes your files along and makes the USB stick for you.

<p align="center">
  <img src="docs/images/switch/switch-1.png" width="700" alt="BugOS Switch on Windows, step 1: can my computer run BugOS?">
</p>

## How is the repo organized?

```
Containerfile          the build recipe
build_files/           the build script and the list of extra programs
system_files/          everything that goes into BugOS (apps, style, logo, fonts)
iso_live/              the "try it first" USB stick
disk_config/           settings for the classic USB stick (ISO)
windows-switch/      the Windows program for switching over
website/               the BugOS website (English and Dutch; see docs/WEBSITE.md)
branding/              logos, colors and fonts (see docs/BRAND.md)
tools/                 little helpers for the makers (logo, background, translations)
.github/workflows/     the "bakery" that builds BugOS automatically
docs/                  explanations, plan and brand style
```

## License

BugOS's own work is free to use and its source code is open to everyone, but it may not be used commercially:
[PolyForm Noncommercial 1.0.0](LICENSE). Parts made by others keep their own licenses; see [NOTICE.md](NOTICE.md).
The fonts are under the SIL Open Font License (see [`branding/fonts/`](branding/fonts/)).

BugOS is its own system, built on `kinoite-main` from [Universal Blue](https://universal-blue.org) (just like Bazzite),
[Fedora](https://fedoraproject.org) Kinoite and [KDE](https://kde.org).
