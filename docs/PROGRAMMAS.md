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
- Weghalen: **Instellingen > Geïnstalleerde apps** (daar staan ze tussen de andere apps), of `bugos-appimage verwijder <id>`.

## Windows-programma's

- **Dubbelklik** op `.exe`, `.msi`, `.lnk` (snelkoppeling) of `.bat`/`.cmd` (eerst een vraag: een script kan
  bestanden veranderen) opent het met Wine (`bugos-exe`, zoals eerst).
- **Microsoft Office**: `OfficeSetup.exe` en de installatie van 365 worden herkend. Office 365, 2019 en nieuwer
  werken niet goed met Wine (installeren, activeren en inloggen lopen vast). BugOS biedt dan **Microsoft 365 in je
  startmenu** aan: Word, Excel, PowerPoint, Outlook en OneDrive als web-apps, elk in een eigen venster (de echte Office
  in je browser, gratis met een Microsoft-account). Nee kiezen probeert het installatieprogramma toch.
- **Start een programma meteen niet**, dan vraagt BugOS of je onderdelen van Microsoft wilt toevoegen.
- **Welkom** > "Wat ga je doen?" heeft de schakelaar **Ik gebruik Microsoft Office**: dan staat Microsoft 365 meteen in het startmenu.
- **Windows-programma's** (in het startmenu, en in Instellingen > Geïnstalleerde apps) = `bugos-windows`:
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

## Android-apps

Zie `docs/STANDALONE.md`, "Android-apps": `.apk` met dubbelklik, F-Droid, elke app een eigen venster.

## Eerlijk over de grenzen

- Niet elk Windows-programma werkt met Wine. Spellen gaan meestal beter via Steam (Proton).
- Programma's met anti-cheat, stuurprogramma's (drivers) of diepe Windows-koppelingen werken niet.
- Een AppImage of `.run` van een website krijgt geen updates via BugOS: dat doet het programma zelf (of niet).
- Getest met nagemaakte programma's (`tools/test_programmas.py`, `tools/test_exe.sh`), nog niet op een echte computer.
