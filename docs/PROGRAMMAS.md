# Programma's van buiten de Winkel

De Winkel blijft de beste plek voor apps: die krijgen vanzelf updates. Maar mensen downloaden ook programma's van een
website. Dit is wat BugOS dan doet (gebouwd 2026-11-24).

## Linux-programma's van een website

| Bestand | Dubbelklik doet | Programma |
|---|---|---|
| `.AppImage` | Vraagt: **Installeren** (in je startmenu, met eigen naam en pictogram), **Alleen openen**, of **In quarantaine proberen** | `bugos-appimage` |
| `.run` (installatiescript) | Uitleg, en dan openen in een terminal (je ziet wat het doet, kunt antwoorden) | `bugos-appimage` |
| `.rpm`, `.deb` | Eerst de Winkel; anders in een eigen "doosje" (distrobox) | `bugos-package` (was er al) |

- Een geïnstalleerde AppImage staat in `~/.local/share/bugos/appimages/`. Uit je home wordt hij verplaatst, van een
  USB-stick gekopieerd. Een nieuwere versie van hetzelfde programma vervangt de oude.
- Naam, pictogram en vensterklasse komen uit het programma zelf (`--appimage-extract`, zonder FUSE).
- Zonder FUSE 2 (`libfuse.so.2`) start BugOS hem uitgepakt (`APPIMAGE_EXTRACT_AND_RUN=1`). `fuse-libs` zit in het image.
- Weghalen: **Instellingen > Mijn apps** (daar staan ze tussen de andere apps), of `bugos-appimage verwijder <id>`.

## Windows-programma's

- **Dubbelklik** op `.exe`, `.msi`, `.lnk` (snelkoppeling) of `.bat`/`.cmd` (eerst een vraag: een script kan
  bestanden veranderen) opent het met Wine (`bugos-exe`, zoals eerst).
- **Microsoft Office**: `OfficeSetup.exe` en de installatie van 365 worden herkend. Office 365, 2019 en nieuwer
  werken niet goed met Wine (installeren, activeren en inloggen lopen vast). BugOS biedt dan **Microsoft 365 in je
  startmenu** aan: Word, Excel, PowerPoint, Outlook en OneDrive als web-apps, elk in een eigen venster (de echte Office
  in je browser, gratis met een Microsoft-account). Nee kiezen probeert het installatieprogramma toch.
- **Start een programma meteen niet**, dan vraagt BugOS of je onderdelen van Microsoft wilt toevoegen.
- **Welkom** > "Wat ga je doen?" heeft de schakelaar **Ik gebruik Microsoft Office**: dan staat Microsoft 365 meteen in het startmenu.
- **Windows-programma's** (in het startmenu, en in Instellingen > Mijn apps) = `bugos-windows`:
  - je Windows-programma's, met **Verwijderen** (hun eigen verwijderprogramma, zoals in Windows);
  - **Onderdelen van Microsoft**: Visual C++ 2015-2022, .NET Framework 4.8, .NET Desktop Runtime 8,
    Microsoft-lettertypen, DirectX 9, Visual Basic 6 (via `winetricks -q`, dat ze bij Microsoft haalt);
  - de schakelaar **Microsoft 365 in je startmenu**;
  - **C:-schijf openen** en **Opnieuw beginnen** (een lege Windows-map; de oude blijft bewaard).
- `bugos-webapp <https-adres>` opent een web-app in de browser die je in Welkom koos als die een app-venster kan (Edge,
  Chrome, Chromium, Brave), anders een andere geïnstalleerde die het kan, en anders gewoon in de browser.

## De vragen en meldingen: een BugOS-venster

Wat `bugos-exe` en `bugos-package` vragen of melden ("Wil je ... installeren?", "... stopte meteen", "Het installeren is
niet gelukt"), en ook de fouten van de ontwikkelaarsmodus en van een mislukte update, staat in een **BugOS-venster**,
niet meer in kdialog van KDE (gebouwd 2026-11-30).

- Het programma is `/usr/libexec/bugos-vraag` (Python met `-I`, de bouwstenen van `bugos_ui`). De scripts roepen het
  aan via `vraag`, `fout` en `info` in `/usr/share/bugos/lib.sh`.
- De eerste zin wordt de kop, de rest de uitleg. Een vraag heeft **Nee** en een rode **Ja** (Enter = Ja, Escape = Nee);
  een fout of mededeling één rode knop **Sluiten**, een fout ook een rood uitroepteken. Licht en donker, en het past op
  1280 x 800 van 75 tot 150 % (ook met grote letters): een lange naam breekt af, een heel lange tekst schuift.
- Afsluitcodes zoals kdialog: 0 = Ja (of gelezen), 1 = Nee, Escape of het kruisje. 2 = verkeerd gebruikt, 3 = geen
  scherm: dan zet `lib.sh` de tekst in de terminal, en een vraag telt als Nee.
- kdialog staat nog in het image, maar alleen omdat het pakket winetricks hem eist ("kdialog of zenity"). BugOS draait
  winetricks altijd met `-q` (zonder venster), dus kdialog komt nooit in beeld.
- Getest in `tools/test_vraag.py` (en de scripts met een nep-venster in `tools/test_exe.sh` en `tools/test_package.sh`).

## Windows games with Proton (built 2026-12-12)

Wine is fine for programs; games mostly need Proton, the game layer of Steam (Wine plus DXVK/VKD3D for DirectX on
Vulkan, and fixes for thousands of games). Steam, Heroic and Lutris bring Proton themselves. For a loose game `.exe`
(itch.io, a GOG installer, an old game) BugOS uses **umu-launcher** (`umu-run`): Proton outside Steam, inside Valve's
Steam Linux Runtime, the way Steam runs it. Bazzite ships the same launcher.

- **In the image:** `build.sh` installs the official umu-launcher zipapp (version and sha256 pinned) as
  `/usr/bin/umu-run`. It is not in Fedora. `vulkan-tools` (packages.txt) gives `vulkaninfo`.
- **Starting a game:** right-click an `.exe` in Files, "Start as game (Proton)" (`bugos-exe --game`); the same action
  is in `bugos-exe.desktop`. When Wine fails right away on an `.exe` that is no installer, BugOS asks "Is it a game?"
  and offers Proton.
- **First time:** umu-run downloads Proton and the runtime into `~/.local/share/umu` (about 1 GB), behind a BugOS busy
  window. After that it also starts offline. Without internet BugOS says that internet is needed.
- **Own folder per game:** `~/Games/<name>` (a Proton prefix, made with `umu-run createprefix`), so one game cannot
  break another. A general name such as `setup.exe` or `launcher.exe` takes the name of its folder.
- **Remembered:** a game that started is written to `~/.local/share/bugos/games.list` (`path<TAB>game folder`); a
  double-click then starts it with Proton again. An `.exe` inside a game folder (put there by a game's installer)
  goes to Proton by itself. "Start as program (Wine)" (`bugos-exe --wine`) goes back to Wine and forgets the game.
- **Installers:** after a game installer finishes, Files opens its game folder; double-click the game's `.exe` there.
- **No Vulkan on a graphics card** (a VM without 3D, or only software Vulkan): BugOS sets `PROTON_USE_WINED3D=1`, so
  DirectX goes via OpenGL: slower, but the game starts.
- **Not in the image on purpose: `wine-dxvk`.** Its install script picks DXVK or Wine's own DirectX with `vulkaninfo`
  at install time, which for an image means in the build container without a graphics card, and then for every
  computer. On a computer without Vulkan (such as a VM) that would break DirectX 11 programs that work today. Games
  get DXVK through Proton instead.
- Tested in `tools/test_exe.sh` (fake umu-run) and `tools/test_files.py` (the menu); `tools/test_image.sh` checks that
  `umu-run --version` works in the image.

## Android-apps

Zie `docs/STANDALONE.md`, "Android-apps": `.apk` met dubbelklik, F-Droid, elke app een eigen venster.

## Eerlijk over de grenzen

- Not every Windows program works with Wine. Games usually do better with Proton: "Start as game (Proton)", or Steam,
  Heroic and Lutris. Games with kernel anti-cheat (such as Valorant) do not work with Proton either.
- Programma's met anti-cheat, stuurprogramma's (drivers) of diepe Windows-koppelingen werken niet.
- Een AppImage of `.run` van een website krijgt geen updates via BugOS: dat doet het programma zelf (of niet).
- Getest met nagemaakte programma's (`tools/test_programmas.py`, `tools/test_exe.sh`), nog niet op een echte computer.

## Sneltoetsen zoals in Windows

Wie van Windows komt, drukt uit gewoonte dezelfde toetsen. In BugOS opent geen enkele toets nog een KDE-programma: een
toets doet wat hij in Windows doet, of hij doet niets en gaat naar het programma waarin je werkt (gebouwd 2026-11-30).

| Toets | In BugOS | Geregeld door |
|---|---|---|
| Win | Startmenu | bugos-shell (in de klassieke sessie: Plasma) |
| Win+R, Win+S | Startmenu, met de cursor in het zoekveld (in Windows: Uitvoeren en Zoeken) | bugos-panel stap 8 (`startmenu-zoeken`) |
| Win+E | Bestanden | `bugos-files.desktop` |
| Win+I | Instellingen | `bugos-settings.desktop` |
| PrtSc, Win+Shift+S, Win+PrtSc, Shift+PrtSc | Knipprogramma (voor het hele scherm: kies 'Alles') | `bugos-knip.desktop` |
| Ctrl+Shift+Esc, Win+Esc | Taakbeheer | `bugos-task-manager.desktop` |
| Win+pijl omhoog | Venster maximaliseren | bugos-panel stap 8 (`maximaliseren`) |
| Win+pijl omlaag | Een gemaximaliseerd of vastgeklikt venster weer gewoon | bugos-panel stap 8 (`terugzetten`) |
| Win+pijl links, Win+pijl rechts | Venster op de linker- of rechterhelft | KWin (standaard) |
| Win+Shift+pijl links of rechts | Venster naar het andere scherm | KWin (standaard) |
| Win+Ctrl+pijl links of rechts | Ander virtueel bureaublad | KWin (standaard) |
| Win+D | Bureaublad tonen | KWin (standaard) |
| Win+L | Vergrendelen | KDE (standaard; je ziet het BugOS-vergrendelscherm) |
| Win+plus, Win+min, Win+0 | Vergrootglas | KWin (standaard) |
| Alt+Tab, Alt+F4 | Wisselen tussen vensters, venster sluiten | KWin (standaard) |
| Ctrl+Alt+Del | Afmelden, opnieuw opstarten of uitzetten | KDE (standaard; je ziet het BugOS-uitzetscherm) |
| Win+P | Kiezen hoe je schermen samenwerken | KDE (standaard; nog een venster van KDE) |

Deze toetsen doen niets meer (ze gaan naar het programma waarin je werkt):

| Toets | Deed eerst (KDE) | Weggehaald door |
|---|---|---|
| Ctrl+F1 tot Ctrl+F4 | Wisselen van virtueel bureaublad; daardoor sloot Ctrl+F4 nooit een tabblad | bugos-panel stap 8 (Win+F1 tot F4 blijven) |
| Ctrl+F7, Ctrl+F9, Ctrl+F10 | Het vensteroverzicht van KWin (in LibreOffice is Ctrl+F10 'opmaaktekens') | bugos-panel stap 8 (met de Windows-toets blijven ze) |
| Ctrl+F12 | Bureaublad tonen in de klassieke sessie (in Word: 'Openen') | bugos-panel stap 8 |
| Win+. | Het emojivenster van KDE | style.sh, `kde_sneltoetsen_uit` |
| Alt+Spatie, Alt+F2 | KRunner, de opdrachtbalk van KDE | style.sh, `kde_sneltoetsen_uit` |
| Win+Ctrl+PrtSc | Spectacle: een foto van het venster onder de muis | style.sh, `kde_sneltoetsen_uit` |
| Win+Shift+R, Win+Alt+R, Win+Ctrl+R | Spectacle: het scherm opnemen (een stuk, alles, een venster) | style.sh, `kde_sneltoetsen_uit` |
| Tools (de instellingentoets op sommige toetsenborden) | De Systeeminstellingen van KDE | style.sh, `kde_sneltoetsen_uit` |

Hoe het werkt:

- **Bij de bouw** (`build_files/style.sh`, functie `kde_sneltoetsen_uit`). KWin vindt de standaardtoetsen van
  programma's op twee plekken: de bestanden in `/usr/share/kglobalaccel/`, en elke app in `/usr/share/applications/`
  met `X-KDE-Shortcuts` (ook een verborgen app). Spectacle, Dolphin, de KDE-instellingen, het emojivenster, KRunner en
  de Systeemmonitor raken op allebei hun toetsen kwijt, en de eigen sneltoetsbestanden van de laatste drie gaan weg.
  De programma's zelf blijven werken (Spectacle is de stille motor van het Knipprogramma). Konsole (Ctrl+Alt+T), Win+P,
  de schermlezer (Win+Alt+S) en het touchpad blijven.
- **Bij het inloggen** (`bugos-panel standaard`, stap 8; in de BugOS-sessie en in de klassieke). Wat KWin en Plasma zelf
  vastzetten, zet BugOS via kglobalaccel om. Elke regel één keer, en alleen als de toetsen nog precies die van KDE zijn:
  wat je zelf koos, blijft van jou. Wat klaar is, staat in `~/.config/bugos/paneel-sneltoetsen-klaar`. Een regel die nog
  niet kan (kglobalaccel antwoordt niet, de actie bestaat nog niet, of een toets is al van een ander), probeert het de
  volgende keer inloggen opnieuw. kglobalaccel zelf houdt een dubbele toets niet tegen; BugOS vraagt het daarom eerst.
- **Lukt een schermafbeelding niet**, dan vraagt het Knipprogramma of je het nog een keer wilt proberen. Vroeger opende
  dan Spectacle, een venster van KDE.
- Nakijken op je eigen computer: `gdbus call --session --dest org.kde.kglobalaccel --object-path /kglobalaccel --method
  org.kde.KGlobalAccel.shortcutKeys "['kwin','Window Maximize','kwin','Window Maximize']"` geeft de toetsen als
  Qt-codes (Win+pijl omhoog is 285212691, Win+PgUp 285212694).
- Getest: `tools/test_sneltoetsen.py` (de bouwstap op een kopie van het echte bestand van Spectacle, en stap 8 met een
  nagemaakte kglobalaccel), `tools/test_image.sh` (het gebouwde beeld), en in de test-VM met een eigen, virtuele KWin
  (Fedora 44, KWin en Plasma 6.8.3).

Eerlijk over de grenzen:

- Win+pijl omhoog op een venster dat al gemaximaliseerd is, zet het terug: KWin kent alleen 'maximaliseren aan/uit'.
  Win+pijl omlaag minimaliseert een gewoon venster niet (Windows wel); minimaliseren kan met Win+PgDn of de knop.
- Win+R en Win+S openen of sluiten het startmenu, net als de Windows-toets zelf.
- Nog niet in de BugOS-sessie: Win+V (klembord), Win+A (snelmenu), Win+N (meldingen), Win+X (het menu van de startknop)
  en Win+1 tot Win+9 (de apps op de taakbalk). Die moet bugos-shell zelf aanmelden.
- Win+. (emoji) doet niets tot BugOS er iets eigens voor heeft. Win+PrtSc opent het Knipprogramma (kies 'Alles');
  in Windows maakt hij meteen een foto van het hele scherm.
- Win+P opent nog het schermkeuzevenster van KDE.

## Quarantine: the activity log

When you open an app in quarantine (`bugos-quarantaine`), BugOS keeps a log of everything the app tries and whether
the quarantine let it:

- **Blocked**: writing in the system (`/usr`, `/etc`: read-only), your own files (invisible in quarantine), internet
  when it is off (also DNS), D-Bus (controlling other programs, notifications), your passwords and keys (KWallet,
  keyring, SSH, GnuPG), things of the computer that are not in the box (`/run/media`, ...), and system actions such
  as `mount`.
- **Allowed**: writing in its own quarantine home, starting programs, the screen, sound, internet when it is on, and
  (under the filter "Everything") every file it reads.
- **Failed**: an attempt the quarantine did not stop, but that did not work (a website that did not answer).

How: the app runs under `strace`, started outside the box (strace → bwrap → app), so the app cannot write into or
fake its own log. What bwrap and flatpak do to build the box does not count. The same attempt counts once (x3 when
it tried three times).

- In the window: a live log with counters and a filter (Blocked / Everything but reading / Everything), and
  afterwards **Save log…**. The switch "Log what the app tries" turns it off (some apps run slower under strace).
- In the terminal: the rules first, then afterwards what was blocked; `--alles` shows everything,
  `--zonder-logboek` turns it off.
- In the quarantine folder: `activiteit.log` (the readable log) and `spoor.log` (strace's raw output).
