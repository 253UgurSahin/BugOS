# BugOS op eigen benen: de eigen schil (weg A)

> Gekozen door de eigenaar op 2026-11-24: **weg A**. BugOS krijgt een volledig eigen schil (alles wat je ziet en
> aanraakt). KWin blijft alleen de onzichtbare motor die vensters op het scherm tekent. Plasma gaat er helemaal uit.

## Waarom weg A

| Weg | Wat | Werk |
|---|---|---|
| **A. Eigen schil** (gekozen) | Plasma eruit, een eigen BugOS-schil: taakbalk, startmenu, snelmenu, meldingen, bureaublad, systeemvak, vergrendel- en inlogscherm. KWin blijft als motor. | Maanden |
| B. Eigen motor erbij | Daarna ook een eigen compositor (op wlroots of Smithay, zoals COSMIC). | Een jaar of meer |
| C. Alles vanaf nul | Ook alles eronder zelf. | Niet realistisch |

Voor de gebruiker is weg A al "helemaal BugOS": niets van KDE is nog te zien. Bijna elk eigen bureaublad gebruikt een
bestaande motor. Weg B blijft later mogelijk, omdat de schil met gewone Wayland-protocollen praat.

## Hoe de schil in elkaar zit

- **`bugos-shell`**: een klein C++-programma (Qt 6) dat de QML van de schil laadt. C++ en geen Python, omdat KWin de
  vensterlijst (`org_kde_plasma_window_management`) alleen geeft aan een programma dat het herkent aan zijn eigen
  uitvoerbare bestand (`X-KDE-Wayland-Interfaces` in `bugos-shell.desktop`). Een Python-script is voor KWin gewoon
  `python3`.
- **De QML** staat in `/usr/share/bugos/shell/`. Het startmenu en het snelmenu zijn **dezelfde** `StartMenu.qml` en
  `QuickMenu.qml` als in de Plasma-versie: alleen de dunne lijm eromheen is nieuw.
- **De gegevens** komen, net als nu, van `bugos-start-data` (apps, favorieten, snelmenu-status).
- **Vensters op het scherm**: via layer-shell (`org.kde.layershell` van layer-shell-qt): de taakbalk onderaan met
  gereserveerde ruimte, menu's erboven, de achtergrond eronder.

## Wat vervangt wat

| Plasma-onderdeel | BugOS-vervanger | Fase |
|---|---|---|
| plasmashell: taakbalk en paneel | `bugos-shell` paneel | 1 |
| Startmenu-plasmoid (Plasma-lijm) | Paneel + `StartMenu.qml` | 1 |
| Snelmenu-plasmoid | Paneel + `QuickMenu.qml` | 1 |
| Klok-plasmoid | Klok in het paneel, kalender als pop-up | 1 |
| Takenlijst (icontasks) | Eigen takenlijst (fase 1 via libtaskmanager, later eigen Wayland-client) | 1, 3 |
| Bureaublad-achtergrond | Achtergrondvenster (layer-shell, onderste laag) | 1 |
| Meldingen (in plasmashell) | Eigen meldingendienst `org.freedesktop.Notifications` in `bugos-shell` | 1 |
| Meta-toets opent het startmenu | `org.kde.plasmashell /PlasmaShell activateLauncherMenu`, door `bugos-shell` zelf | 1 |
| Systeemvak (StatusNotifierItem: Steam, Discord ...) | Eigen systeemvak: host, en zelf de watcher als kded er niet is; menu's via dbusmenu | 2 |
| Pictogrammen op het bureaublad | Eigen bureaublad: je bureaubladmap als pictogrammen, met een menu | 2 |
| Meerdere schermen | Taakbalk en bureaublad per scherm; menu's op het scherm waar je klikte | 2 |
| Rechtermuisknopmenu's van de taakbalk | Start (Win+X), een app (Nieuw venster, Vastmaken, Sluiten), een lege plek, het bureaublad | 2 |
| Vastgezette apps op de taakbalk | `~/.config/bugos/taakbalk`, vanuit het startmenu en de takenlijst | 2 |
| Taakbalk instellen (Plasma: paneel bewerken) | Grootte (klein/normaal/groot) en Start met je apps links of in het midden: `~/.config/bugos/taakbalkstijl` (Instellingen > Uiterlijk > Taakbalk); rechts één knop met internet, geluid en batterij (`bugos-start-data --tray`) | 2 |
| Snelmenu-knoppen kiezen | Het potlood in het snelmenu: `~/.config/bugos/snelmenu.json` (`bugos-start-data --zet verborgen ...`) | 2 |
| Achtergrond (plasma-apply-wallpaperimage) | `~/.config/bugos/achtergrond` (Instellingen schrijft het), licht/donker uit een pakket | 2 |
| Vergrendelscherm (wat je ziet) | Eigen scherm in het shell-pakket `org.bugos.schil`; het wachtwoord controleert kscreenlocker (PAM) | 3 |
| Schermmelding bij volume- en helderheidstoetsen (OSD, in plasmashell) | `org.kde.osdService` in `bugos-shell` | 3 |
| Meldingengeschiedenis (in plasmashell) | Meldingencentrum achter de bel op de taakbalk | 3 |
| Afmelden, opnieuw opstarten, uitzetten (wat je ziet) | Het BugOS-uitzetscherm (`Logout.qml`, was er al) | (al klaar) |
| Inlogscherm | Het BugOS-inlogscherm: SDDM met het thema `/usr/share/sddm/themes/bugos` (de standaard sinds 2026-12-07); Plasma Login blijft als reserve | 3 |
| Window title bars (KWin's Breeze decoration) | BugOS's own title bars: the Aurorae themes `BugOS` and `BugOSDark` (made by `tools/aurorae/make.py`); Breeze stays as the fallback | 3 |
| Alt+Tab window switcher (KWin's default layout) | BugOS's own switcher: `/usr/share/kwin-wayland/tabbox/bugos` | 3 |
| Overview (KWin's Overview effect: Meta+W, four fingers up) | BugOS's own overview: the QML KWin effect `/usr/share/kwin-wayland/effects/bugos_overview`; KDE's Overview is off | 3 |
| KDE System Settings (`systemsettings`) | BugOS Settings > Updates and system > Advanced: every KDE module in plain groups, with search; `/usr/bin/systemsettings` opens BugOS (`/usr/libexec/bugos-systemsettings`) | 3 |
| Sessie (startplasma, ksmserver) | Blijft voorlopig: onzichtbaar loodgieterswerk; pas nodig als plasma-workspace uit het image gaat | 4 |
| Takenlijst (libtaskmanager uit plasma-workspace) | Eigen Wayland-client (plasma-window-management) | 4 |
| plasma-workspace en Plasma-pakketten | Uit het image | 4 |

## Fases

1. **Proefsessie** (gebouwd 2026-11-24): `bugos-shell` met paneel, startmenu, snelmenu, klok, takenlijst, achtergrond en meldingen.
   (Toen een aparte proefsessie; sinds fase 4 de gewone sessie 'BugOS'.)
2. **Compleet voor elke dag** (gebouwd 2026-11-24): systeemvak, bureaubladpictogrammen, meerdere schermen,
   rechtermuisknopmenu's, vastmaken aan de taakbalk, Bureaublad tonen, je eigen achtergrond.
   Wat eerst nog open stond, is nu ook klaar: de meldingengeschiedenis (de bel, fase 3), Alt+F1, een uitleg (tooltip)
   bij het aanwijzen van Start, apps, het systeemvak, de snelknoppen, de klok en de bel, en slepen op het bureaublad
   (pictogrammen op een eigen plek, op een map loslaten verplaatst het bestand erin, bestanden van buiten neerzetten;
   'Pictogrammen sorteren op naam' zet alles terug). De plekken staan in `~/.config/bugos/bureaublad-plekken`.
3. **Eigen sessie** (gebouwd 2026-11-24): het BugOS-vergrendelscherm, de schermmelding bij de volume- en
   helderheidstoetsen, en het meldingencentrum (de bel). Wat je bij afmelden en uitzetten ziet, was al van BugOS.
   - Vergrendelscherm: `bugos-sessie` zet `PLASMA_DEFAULT_SHELL=org.bugos.schil`; kscreenlocker (via KWin) laadt dan
     `/usr/share/plasma/shells/org.bugos.schil/contents/lockscreen/LockScreen.qml`. De gewone sessie haalt die variabele
     weg (`/etc/xdg/plasma-workspace/env/bugos-schil.sh`). Lukt het laden niet, dan toont kscreenlocker zijn eigen
     noodscherm (nagekeken in kscreenlocker Plasma/6.5): niemand wordt buitengesloten.
     Veilig proberen zonder te vergrendelen: `/usr/libexec/kscreenlocker_greet --testing --shell org.bugos.schil`.
   - Look (2026-12-07): the same style as the login screen, with icons instead of text. Clock only: a sharp wallpaper,
     a lock icon and a short hint. Once you press a key or click: a softly blurred wallpaper, your round picture with
     a glow, a pill-shaped password field with an eye icon (show/hide) and a round arrow to unlock, and a round sleep
     button whose name appears on hover. After a fingerprint: one round button with an open lock. Icons are drawn
     with QtQuick.Shapes, blur and round pictures with QtQuick.Effects. Test: `tools/test_lockscreen.py`.
   - Bewust niet in fase 3: de sessie zelf (startplasma) en de takenlijst-client. Die zie je niet, en ze zijn pas
     nodig als plasma-workspace uit het image gaat (fase 4). Ze nu vervangen zou alleen risico geven.
   - Het inlogscherm: zie "Het inlogscherm (SDDM met het BugOS-thema)" hieronder.
4. **De nieuwe schil is de standaard** (gebouwd 2026-11-24).
   - De gewone sessie (op het inlogscherm 'BugOS') geeft het nieuwe bureaublad: `/etc/xdg/plasma-workspace/env/bugos-schil.sh`
     vraagt `bugos-schil kies` en zet dan `BUGOS_SCHIL=1` en `PLASMA_DEFAULT_SHELL=org.bugos.schil`.
   - Terugweg: de sessie **'BugOS klassiek (Plasma)'** op het inlogscherm, de schakelaar **Instellingen > Uiterlijk >
     Het nieuwe BugOS-bureaublad**, of `bugos-schil klassiek`. Een beheerder kan het voor de hele computer kiezen:
     `echo klassiek | sudo tee /etc/bugos/schil`.
   - Vangnet: start de nieuwe schil binnen anderhalve minuut drie keer (hij loopt steeds vast), dan krijg je voor de rest
     van die sessie het klassieke bureaublad, met een melding (`bugos-schil-of-plasma`).
   - **Bewust niet: de Plasma-pakketten uit het image.** `plasma-workspace` is meer dan Plasma: het bevat ook het
     opstarten van de sessie (startplasma, ksmserver), het afmeldscherm waarin het BugOS-uitzetscherm draait
     (ksmserver-logout-greeter), de takenlijst-bibliotheek die de schil gebruikt (libtaskmanager), het herstellen van
     lettertypes en muis bij het inloggen (kcminit), en de pictogrammen van Windows-programma's in het systeemvak
     (xembedsniproxy). Andere pakketten (powerdevil, plasma-nm, xdg-desktop-portal-kde, kscreenlocker) hangen eraan.
     Het eruit halen betekent die hele laag opnieuw schrijven, zonder het te kunnen testen, en dan verdwijnt ook
     'BugOS klassiek' als terugweg. Het blijft dus, net als KWin, als onzichtbare motor. Pas als het nieuwe bureaublad
     een tijd goed werkt op echte computers, kan een volgende stap (een eigen sessie zonder startplasma, een eigen
     takenlijst-client) de klassieke sessie overbodig maken.

Elke fase eindigt met een werkende computer. Sinds fase 4 is 'BugOS klassiek (Plasma)' de terugweg.

## Het inlogscherm (SDDM met het BugOS-thema)

Fedora 44 gebruikt Plasma Login Manager. Het scherm daarvan zit vast in het programma (Main.qml in de qrc, nagekeken in
plasma-login-manager); alleen de achtergrond is in te stellen. Daarom (keuze van de eigenaar, 2026-11-24): SDDM met een
eigen BugOS-thema. Eerst als proef, sinds 2026-12-07 de standaard, met vangnetten.

- **Het scherm** (`Main.qml`): pictogrammen in plaats van tekstknoppen. Een zacht vervaagde achtergrond, de klok, je
  foto (of je eerste letter) met een gloed, je naam, en een wachtwoordveld met een oog (tonen/verbergen), een
  Caps Lock-pijltje en een pijl om in te loggen. Een melding bij een fout wachtwoord. Meer mensen op de computer: hun
  ronde foto's eronder (klik, of pijltje omhoog/omlaag). Linksonder een knop met een beeldscherm voor het bureaublad
  ('BugOS' of 'BugOS klassiek (Plasma)', een lijst met vinkje); rechtsonder ronde knoppen voor slaapstand, opnieuw
  opstarten en uitzetten. De naam van een knop verschijnt als je de muis erop houdt. Zonder gebruikerslijst typ je je
  inlognaam. Op een tweede scherm alleen de achtergrond. De pictogrammen zijn de lijnen uit het BugOS-pictogrammen-
  thema, getekend met QtQuick.Shapes; vervagen en ronde foto's met QtQuick.Effects (allebei uit Qt Quick zelf). Kan de
  computer dat vervagen niet tekenen, dan blijft de gewone achtergrond. Same style as the lock screen. Het thema volgt de afspraken uit de broncode van SDDM (GreeterApp.cpp, GreeterProxy.h, UserModel,
  SessionModel). Test: `tools/test_sddm_thema.py`.
- **De standaard**: `build.sh` zet `sddm.service` aan (alleen als SDDM en het thema er zijn; anders blijft Plasma Login).
  Plasma Login blijft op de computer als reserve.
- **Vangnetten**, zodat je altijd kunt inloggen (`bugos-inlogscherm`, test in `tools/test_os_system.sh`):
  1. Lukt het laden van het thema niet, dan toont SDDM zijn eigen ingebouwde scherm: inloggen kan dan nog steeds.
  2. Start SDDM niet, dan zet OnFailure (`sddm.service.d/50-bugos-vangnet.conf`, `bugos-inlogscherm-terug.service`)
     Plasma Login terug en start het meteen.
  3. Start SDDM drie keer zonder dat iemand inlogt (het scherm staat er, maar inloggen lukt niet), dan zegt
     `bugos-inlogscherm controle` (ExecStartPre van SDDM) nee, en doet vangnet 2 de rest. Inloggen zet de teller
     (`/var/lib/sddm/bugos-starts`) op nul: via `pam_exec` in `/etc/pam.d/sddm` en `sddm-autologin` (style.sh), en ook
     als SDDM zijn `state.conf` bijwerkt. Zonder Plasma Login als reserve zegt `controle` nooit nee.
  4. Kun je niet inloggen terwijl SDDM wel draait: Ctrl+Alt+F3, inloggen, `sudo bugos-inlogscherm plasma`.
- **Zelf kiezen**: `sudo bugos-inlogscherm plasma` (het oude scherm) of `sudo bugos-inlogscherm sddm` (weer het
  BugOS-scherm), daarna opnieuw opstarten. De keuze voor het oude scherm staat in `/etc/bugos/inlogscherm` en blijft
  ook als een update van BugOS SDDM weer aanzet (dan houdt `controle` SDDM tegen). Een vangnet dat inspringt, onthoudt
  dat ook: op die computer werkte SDDM niet.
- **Automatisch inloggen** (`bugos-login`) staat in de instellingen van allebei. Was het aangezet toen SDDM nog niet in
  BugOS zat, dan kopieert `controle` het vóór de eerste start van SDDM, zodat het na de update blijft werken.
- Veilig bekijken zonder iets te veranderen: `sddm-greeter-qt6 --test-mode --theme /usr/share/sddm/themes/bugos`.
- **Nog niet op een echte computer getest**: SDDM op Wayland met KWin als motor (`50-bugos.conf`), en of SELinux
  `pam_exec` in de sessie van SDDM laat werken. Lukt dat laatste niet, dan telt alleen `state.conf`; in het ergste
  geval springt vangnet 3 onterecht in en zie je het oude inlogscherm (je kunt dan gewoon inloggen).

## Title bars, Alt+Tab and the overview (built 2026-12-07)

KWin stays as the engine that draws windows, but the two things of it that you see are now BugOS's own. Both use
KWin's public formats (an Aurorae theme and a window switcher package); everything in them is written for BugOS.

- **Title bars**: an Aurorae SVG theme in two versions, `BugOS` (light) and `BugOSDark` (dark), in
  `/usr/share/aurorae/themes`. The bar has the colour of the window with no line under it, rounded top corners, a soft
  shadow with a hairline edge, the title on the left, and the BugOS line icons as buttons (minimize, maximize/restore,
  close); a rounded patch shows on hover, red behind close. The text colour of an Aurorae theme is fixed, hence two
  themes: `bugos-theme licht|donker` (and every login) switches between them and tells KWin to redraw, but only while a
  BugOS title bar is in use; a title bar you picked yourself in the KDE settings stays. `style.sh` makes it the default
  only when the Aurorae plugin (package `aurorae`) and the theme files are there; otherwise Breeze with the BugOS
  settings stays (KWin would show a broken fallback for a missing plugin). Made from the BugOS colours and icons by
  `python3 tools/aurorae/make.py`; `tools/aurorae/preview.py` draws them the way Aurorae puts the parts together.
  Test: `tools/test_aurorae.py` (parts and sizes, colours, the round corner, the shadow, the red close button,
  readable titles), and the light/dark switch in `tools/test_os_system.sh`.
- **Alt+Tab**: a window switcher package in `/usr/share/kwin-wayland/tabbox/bugos` (`kwinrc [TabBox] LayoutName=bugos`,
  set by `style.sh` when the package is there). A card per window with a live preview, the app icon and the title; the
  window Alt+Tab is on has a red frame. Arrow keys move too, a click brings a window to the front, the round button on
  a card closes that window, minimized windows look dimmer. Many windows wrap into rows that fit the screen. It only
  uses modules every KWin has, because KWin has no switcher at all when the file does not load.
  Test: `tools/test_tabbox.py`, with stand-ins for KWin's types (same names and shape as KWin Plasma/6.5).
- **Overview**: a KWin effect written in QML (`/usr/share/kwin-wayland/effects/bugos_overview`, `X-Plasma-API`
  `declarativescript`), on by default; `style.sh` switches KDE's Overview off (`kwinrc [Plugins]`) when the package is
  there. It opens with KDE's own "Overview" shortcut (the action has the same name, so Meta+W or a key someone set
  keeps working), with Meta+Tab (like Task View in Windows) and with four fingers up on the touchpad (four down
  closes it). Per screen: the wallpaper, dimmed; a search field that takes what you type; the windows of that screen
  and desktop as big previews in centred rows (never bigger than the window itself), each with its icon and title.
  Arrow keys and Enter, or a click, go to a window (a minimized one comes back); the round button or a middle click
  closes one; Escape (after clearing the search) or a click next to the windows closes the overview. Windows that keep
  out of Alt+Tab are not shown. Test: `tools/test_overview.py`, with stand-ins for KWin's types (same names and shape
  as KWin Plasma/6.5).
- **Not yet tested on a real computer**: all three inside a real KWin session (the tests use stand-ins and a drawing of the
  Aurorae layout). If the title bar looks wrong, Settings > Updates and system > Advanced > Window Decorations brings
  back Breeze; for Alt+Tab, Advanced > Task Switcher; for the overview, Advanced > Desktop Effects (turn Overview back
  on).

## KDE System Settings becomes BugOS Settings (built 2026-12-07)

KDE's System Settings app was the last big KDE window you could still open (Settings > About this computer > Advanced
settings, and every "Configure..." link in KDE). Now it is part of BugOS Settings:

- **Updates and system > Advanced** (`bugos_settings_advanced.py`, key `geavanceerd`; `bugos-settings geavanceerd`)
  lists every KDE settings module on the computer, in our own plain groups (Appearance and style, Windows and desktop,
  Devices and input, Network and accounts, Language, time and accessibility, Apps and files, System, Other), with a
  search field. The list is read from the computer, not copied from KDE (`bugos_kde_modules.py`): the JSON metadata of
  the KCM plugins in `<qt6 plugins>/plasma/kcms/systemsettings{,_qwidgets}` (read with `QPluginLoader`, without loading
  them; the Dutch name when KDE has one) and the `kcm_*.desktop` files. A module that is new to us goes by KDE's
  category, or else to Other.
- **What BugOS already does opens in BugOS**: Display, Sound, Wi-Fi, Bluetooth, Printers, Power, Appearance,
  Notifications, Mouse, Keyboard, Easier to see, Time and language, Login, Startup apps, Default programs, Privacy,
  Updates and About (`COVERED`). Their rows say "Also in BugOS: ..." and go to that page.
- **Everything else opens on its own** with `kcmshell6` (package `kf6-kcmutils`): one small window with just that
  module, never the big KDE app. Modules that change the whole look (application style, Plasma style, icons, cursors,
  window decorations, fonts, login and boot screens, Alt+Tab) say so on their row.
- **`systemsettings` itself opens BugOS**: `style.sh` moves KDE's app to `/usr/libexec/kde-systemsettings` and links
  `/usr/bin/systemsettings` to `/usr/libexec/bugos-systemsettings`. `systemsettings` alone opens the Advanced tab;
  `systemsettings kcm_x` runs `bugos-settings --kde-module kcm_x` (the BugOS page, or the module on its own);
  `systemsettings --list` still goes to KDE's app. Without BugOS Settings, KDE's app opens as before.
  `kde_instelling()` (used by a few pages) opens a module on its own too, and never through the wrapper.
- **What stays KDE**: the controls inside the modules that BugOS has no page for (in the BugOS colours through
  Kvantum and the BugOS colour scheme). Rewriting all ~70 modules is not worth it for settings you normally never need.
- Test: `tools/test_settings_advanced.py` (reading metadata and desktop files, groups, search, clicks, `--kde-module`,
  the wrapper, the build step). Not yet tested on a real computer: the real list of modules on Kinoite.

## Eigen apps in plaats van KDE-apps (gebouwd 2026-12-07)

Na de schil zelf: ook de eenvoudige apps die je elke dag ziet, zijn van BugOS. De KDE-app blijft als reserve.

| Wat je ziet | Nu | Was | Test |
|---|---|---|---|
| **Teksteditor** (zoals Kladblok, en een codeerprogramma) | `bugos-teksteditor`, logica in `bugos_teksteditor.py`, code-logica in `bugos_code.py`, codeer-onderdelen in `bugos_teksteditor_code.py` | KWrite en Kate (blijven, verborgen; code opent ook in de Teksteditor) | `tools/test_teksteditor.py`, `tools/test_code.py` |
| **Foto's** (zoals Foto's van Windows) | `bugos-fotos`, logica in `bugos_fotos.py` | Gwenview (not in the Store either) | `tools/test_fotos.py` |
| **Rekenmachine** (zoals die van Windows) | `bugos-rekenmachine`, logica in `bugos_rekenmachine.py` | KCalc (not in the Store either) | `tools/test_rekenmachine.py` |
| **PDF-lezer** (zoals die in Edge) | `bugos-pdf`, logica in `bugos_pdf.py` | Okular (not in the Store either) | `tools/test_pdf.py` |
| **Uitpakken** (zoals 'Alles uitpakken' in Windows) | `bugos-uitpakken`, logica in `bugos_uitpakken.py` | Ark (not in the Store either) | `tools/test_uitpakken.py` |
| **Muziek** (zoals Mediaspeler in Windows) | `bugos-muziek`, logica in `bugos_muziek.py`, speler-onderdelen in `bugos_speler.py` | Elisa (not in the Store either) | `tools/test_muziek.py` |
| **Video's** (zoals Films & tv in Windows) | `bugos-videos`, logica in `bugos_videos.py`, speler-onderdelen in `bugos_speler.py` | Haruna (not in the Store either) | `tools/test_videos.py` |
| **Terminal** (zoals Windows Terminal) | `bugos-terminal`, het scherm, de stuurcodes, toetsen en het proces in `bugos_terminal.py` | Konsole (blijft, verborgen) | `tools/test_terminal.py` |
| **Speciale tekens** (zoals Tekenoverzicht en het emojivenster) | `bugos-tekens`, groepen, namen en zoeken in `bugos_tekens.py` | KCharSelect en KDE's emojikiezer (blijven, verborgen) | `tools/test_tekens.py` |
| **Openen en Opslaan als** (in elke app, zoals in Windows) | `bugos-kiezen` (het venster), `/usr/libexec/bugos-portal` (de portal-dienst), regels in `bugos_kiezen.py` | Het bestandsvenster van KDE (blijft de reserve) | `tools/test_kiezen.py` |
| **Wachtwoord voor beheerderstaken** (zoals Gebruikersaccountbeheer) | `bugos-wachtwoord` (het venster), `/usr/libexec/bugos-polkit-agent` (de polkit-agent), regels in `bugos_polkit.py` | Het wachtwoordvenster van KDE (polkit-kde-agent, blijft de reserve) | `tools/test_wachtwoord.py` |
| **App stopped working** (like "X has stopped working" in Windows) | `bugos-app-stopped` (the window), `/usr/libexec/bugos-crash-launcher` (receives the crash), logic in `bugos_crash.py` | DrKonqi (stays as the safety net) | `tools/test_crash.py` |
| **Print** (the print window, like in Windows) | `bugos-print` (the window), `/usr/libexec/bugos-portal` (the portal's Print), logic in `bugos_print.py`, window in `bugos_print_dialog.py` | KDE's print window (stays as the safety net) | `tools/test_print.py` |

Overal in BugOS: lijsten met kolommen (Muziek, Uitpakken, Back-up) hebben een rustige, platte kop in plaats van
het glimmende verloop van Fusion, en een zachte kleur onder de muis (`bugos_ui._stijlblad`).

- Teksteditor: tabbladen, de bekende sneltoetsen, zoeken en vervangen, ga naar regel, zoom, en onderin regel/kolom,
  regeleinden (Windows/Unix) en codering (UTF-8, UTF-16, Windows-1252: oude Windows-bestanden lezen goed). Bewaart
  veilig (eerst ernaast, dan in één keer), vraagt bij sluiten, en ziet het als een ander programma het bestand
  verandert. Een `.txt` opent er standaard in. Opmaak: regelnummers en een zacht balkje op de regel waar je staat
  (Beeld > Regelnummers), JetBrains Mono, een werkbalk met Ongedaan/Opnieuw/Zoeken/Opslaan naast de menu's, een
  zwevend zoekvak rechtsboven, een stip op het tabblad als er iets niet bewaard is, en onderin ook het aantal woorden
  en even 'Opgeslagen' na Ctrl+S.
- Teksteditor als codeerprogramma (zonder AI, alles op je eigen computer): kleurtjes voor ruim twintig talen
  (Python, JavaScript/TypeScript, C/C++, C#, Java, Kotlin, Go, Rust, PHP, HTML, CSS, JSON, YAML, SQL, shell,
  PowerShell, Markdown en meer; herkend aan de naam of de `#!`-regel, te kiezen onderin). Slim typen: Enter springt
  goed in (verder na `:` of `{`), Tab gebruikt de inspringing van het bestand, haakjes en aanhalingstekens gaan
  vanzelf dicht en het paar licht op. Regels: Ctrl+/ (commentaar), Ctrl+D (dupliceren), Alt+↑/↓ (verplaatsen),
  Ctrl+Shift+K (weg). Links de verkenner (Bestand > Map openen, Ctrl+B), rechts een minikaart van het hele bestand,
  lijntjes bij de inspringing, Ctrl+Shift+P (alle opdrachten, om te zoeken) en Ctrl+E (snel een bestand uit de map).
  Een gewone `.txt` blijft rustig: geen kleurtjes en geen minikaart.
- Foto's: de foto's van dezelfde map doorbladeren (pijlen, strook onderin), zoomen (muiswiel, slepen), draaien,
  weggooien naar de prullenbak, gegevens (datum, camera), volledig scherm, als achtergrond instellen. Draaien van een
  JPEG verandert alleen het EXIF-getal: geen kwaliteitsverlies, de gegevens van de camera blijven. Foto's opent
  standaard in deze app. It also crops and compares photos, so Gwenview is no longer installed or in the Store
  (whoever already had it keeps it).
- Rekenmachine: standaard en wetenschappelijk (sin/cos/tan in graden of radialen, ln, log, machten, n!), procent
  zoals Windows (200 + 10% = 220), haakjes en voorrangsregels, geheugen (MC MR M+ M− MS), een geschiedenis die je
  aanklikt om verder te rekenen, en alvast de uitkomst terwijl je typt. Rekent met `Decimal` (0,1 + 0,2 = 0,3, geen
  0,30000000000000004) en een eigen ontleder: nooit `eval`. Het hele toetsenbord werkt (ook de rekenmachine-toets,
  plakken van `1.234,56`). KCalc is no longer installed or in the Store.
- PDF-lezer: met QtPdf (PDFium, zit al in PySide6). Tabbladen, links de inhoud (hoofdstukken) of plaatjes van de
  pagina's, paginanummer typen, zoomen (passende breedte, hele pagina, Ctrl + muiswiel), zoeken (Ctrl+F, F3), tekst
  kiezen met de muis en kopiëren, links aanklikken, wachtwoord, afdrukken (300 dpi), eigenschappen, volledig scherm.
  Opent waar je de vorige keer was, en laadt opnieuw als het bestand verandert.
  Forms: the pencil button (or the banner on a form) fills in text fields, check boxes, radio buttons and lists,
  and adds a signature (drawn once, remembered if you like), text, notes, highlights and ticks anywhere on a page.
  The reader paints the form fields itself, because QtPdf never draws them. Saving writes a copy ("x (signed).pdf")
  with pypdf, either still fillable or flattened, and keeps the password. Logic in `bugos_pdf_edit.py`. Okular is no
  longer installed or in the Store; so `standaard-apps.txt` is empty, and `bugos-first-boot` only sets up Flathub on
  a new computer.
- Uitpakken: een kop met een groot plaatje van het archief en waar het heen gaat ('Komt in: Downloads › boek',
  met 'Andere plek…'), icoontjes in de kleuren van Bestanden, onderin wat je gekozen hebt, een groot sleepvlak als er
  nog niets open is en een vlak dat zegt wat er gebeurt als je iets erheen sleept. Zip, 7z, rar, tar (.gz/.bz2/.xz/.zst), iso en losse .gz/.xz-bestanden bekijken als mappen en
  bestanden. **Alles uitpakken** zet alles in een nieuwe map naast het archief (geen `boek/boek` als alles al in één
  map zit) en laat die map in Bestanden zien. Een deel kiezen en uitpakken, een bestand openen met een dubbelklik, of
  bestanden naar buiten slepen. Wachtwoord (vraagt opnieuw als het fout is), stoppen (niets half achtergelaten). Leest
  met libarchive (via ctypes; zit in de basis van Fedora), met Python zelf als reserve voor zip en tar. Veilig: namen
  met `../` of `/etc/...`, links naar buiten en apparaten worden overgeslagen (zip slip). Bestanden heeft in het menu
  van de rechtermuisknop **Alles uitpakken** (op een archief) en **Inpakken als zip** (op alles). It also makes 7z
  and tar archives, so Ark is no longer installed or in the Store.
- Muziek: zoekt zelf in de map Muziek (en andere mappen die je toevoegt) en laat **Nummers**, **Albums** (met
  hoesjes) en **Artiesten** zien, met zoeken. De gegevens (titel, artiest, album, nummer, jaar, duur, hoesje) leest
  hij zelf uit mp3 (ID3v1/v2), flac, ogg/opus, m4a en wav: geen extra pakketten. Een **wachtrij** (hierna afspelen,
  achteraan toevoegen, weghalen), door elkaar, herhalen (alles of één), en onderin een balk met hoesje, knoppen,
  tijd en volume (dat klinkt zoals je oor het hoort). Onthoudt de wachtrij en waar je was. Afspelen met
  QtMultimedia; een bestand dat niet speelt wordt overgeslagen met een melding. Mediatoetsen werken als het venster
  actief is (nog niet systeembreed: geen MPRIS). With playlists and radio, so Elisa is no longer installed or in the
  Store.
- Video's: een overzicht van je map Video's met plaatjes (uit de video zelf, in `~/.cache/bugos/video-plaatjes`),
  de duur, een rood streepje tot waar je keek en eronder de map of hoeveel er nog over is; bovenaan een plank
  **Verder kijken**; zoeken en meer mappen. De speler is altijd donker en het beeld vult het venster: de knoppen
  liggen erop met een zacht verloop en verdwijnen als je de muis niet beweegt (ook in een gewoon venster), bij pauze
  een grote afspeelknop in het midden, en korte meldingen op het beeld ('+10 s', 'Volume 60%'). Het beeld tekent de
  app zelf (uit een QVideoSink): een QVideoWidget is een eigen venstertje waar geen knoppen overheen kunnen. De
  ondertitels ook: wit met een zwarte rand, en ze schuiven omhoog als de knoppen er zijn. Verder: afspelen/pauze, 10 seconden
  terug of vooruit, de vorige/volgende video uit dezelfde map (aflevering 2 komt na 1, en 10 na 2), volume,
  snelheid (0,5× tot 2×), geluidsspoor (taal) en volledig scherm (de balken en de muispijl verdwijnen als je niets
  doet). Klik op het beeld is pauze, dubbelklik is volledig scherm; de sneltoetsen van YouTube (K, J, L, F, M, C,
  0-9). **Ondertitels**: een `.srt` of `.vtt` naast de video (`Film.srt`, `Film.nl.srt`, of in een map `Subs`) gaat
  vanzelf aan, het liefst in je eigen taal; oude Windows-bestanden (cp1252) lezen goed; ook ondertitels in de video
  zelf (mkv). **Verder kijken**: na 15 seconden onthoudt hij waar je was, in de aftiteling telt de video als gezien.
  Terwijl er iets speelt gaat het scherm niet uit (org.freedesktop.ScreenSaver). Afspelen met QtMultimedia (FFmpeg,
  met de codecs van Universal Blue). A playlist (P) plays several videos in a row, so Haruna is no longer installed
  or in the Store; Dragon (if the base has it) is removed from the image too.
- Instellingen, nieuwe pagina's zodat je de KDE-instellingen bijna nooit meer nodig hebt (`bugos_settings_meer.py`,
  de knoppen in `bugos_config_meer.py`, test `tools/test_settings_meer.py`):
  - Account en privacy > Toetsenbord (naast Tijd en taal, zoals Typen in Windows): of een ingedrukte toets herhaalt, hoe lang hij eerst wacht en hoe snel (Kort/Gewoon/
    Lang, Langzaam/Gewoon/Snel, met een vakje om het uit te proberen), NumLock aan bij het opstarten, en een lijstje
    met de sneltoetsen van BugOS (Win+E, Win+., Ctrl+Alt+T...). Alleen 'Sneltoetsen veranderen' gaat nog naar KDE.
  - Updates en systeem > Opstart-apps: welke apps vanzelf starten als je inlogt, aan of uit (zoals Windows), en 'App
    toevoegen'. Hulpjes van het systeem staan er niet tussen. Uit = Hidden=true in ~/.config/autostart; het
    systeembestand blijft zoals het is.
  - Account en privacy > Privacy: onthouden welke bestanden je opende (ook het startmenu volgt dat)
    en die lijst wissen, het klembord bewaren of wissen (Win+V), en de firewall aan of uit (uitzetten vraagt het
    eerst; als beheerder via pkexec).
- Speciale tekens: een teken of emoji zoeken en kopiëren, zoals Tekenoverzicht en het emojivenster van Windows.
  Links de groepen (letters met accenten, leestekens, geld, wiskunde, getallen en breuken, pijlen, Grieks, vormen,
  lijntjes, en de emoji: smileys, mensen, hartjes, dieren, eten, feest, reizen, voorwerpen, vlaggen). Zoeken mag in
  het Nederlands ('euro', 'pijl omhoog', 'e met accent', 'trema', 'hartje', 'belgie'), in het Engels, met de code
  (U+20AC) of met het teken zelf. Bekende tekens en letters met een accent heten Nederlands ('Kleine e met accent
  aigu'). Eén klik = gekopieerd (hij zegt erbij: plak met Ctrl+V); pijltjes en Enter werken ook. 'Erbij zetten'
  zet meer tekens op een rij om ze in één keer te kopiëren. Wat je kopieerde staat bij Recent. Windows+punt opent
  hem bij de emoji (KDE's emojikiezer krijgt die sneltoets niet meer). Alleen de accentkleur; de emoji zelf zijn
  gekleurd, want dat is wat je kopieert.
- Terminal: een eigen terminal, zonder KDE-onderdelen: de shell draait in een pseudo-terminal (pty) en
  `bugos_terminal.Scherm` leest zelf de stuurcodes van xterm-256color (cursor, wissen, invoegen, scrollgebied, 256 en
  ware kleuren, vet/schuin/onderstreept, het tweede scherm voor vim/htop/less, muis, 'plakken tussen haakjes', titels,
  brede tekens en emoji, de DEC-lijntjes). Lijntjes (┌─┐) en blokjes (█▀▄) tekent hij zelf tot de rand van het vakje:
  geen gaatjes in htop, mc of tmux. Tabbladen (Ctrl+Shift+T) die heten naar de map of het programma dat draait,
  een nieuw tabblad in dezelfde map, terugscrollen (10.000 regels, muiswiel of Shift+Page Up), zoeken
  (Ctrl+Shift+F), groter/kleiner (Ctrl+= en Ctrl+-, ook Ctrl + muiswiel). Kopiëren en plakken zoals Windows
  Terminal: Ctrl+C kopieert als je iets gekozen hebt (anders gewoon 'stop'), Ctrl+V plakt (niet in vim/nano, die
  hebben Ctrl+V zelf), en ook Ctrl+Shift+C/V. Dubbelklik kiest een woord of pad, driemaal een regel, Alt+slepen een
  blok. Plak je meer regels zonder dat de shell 'tussen haakjes' vraagt, dan vraagt hij eerst (anders voert elke
  regel zich meteen uit). Ctrl+klik op een adres opent het; een bestand erin slepen zet het pad erin. Sluit je een
  tabblad of het venster terwijl er iets draait, dan vraagt hij het. Kleuren: alleen het accent voor de cursor en wat
  je kiest; programma's kleuren met de BugOS-kleuren van het Konsole-profiel (fel wit is wel echt wit). Ctrl+Alt+T
  opent hem, net als Terminal in Win+X; KDE ('Terminal hier openen', apps met Terminal=true) en installatiescripts
  van AppImages gebruiken hem ook. Konsole blijft als reserve, verborgen en zonder Ctrl+Alt+T.
- Openen en Opslaan als: elke app vraagt het venster aan xdg-desktop-portal (Flatpak-apps altijd; Qt- en KDE-apps
  door `PLASMA_INTEGRATION_USE_PORTAL=1`, GTK-apps door `GTK_USE_PORTAL=1`, allebei in
  `/etc/xdg/plasma-workspace/env/bugos-kiezen.sh`). De portal vraagt het aan BugOS:
  `/etc/xdg/xdg-desktop-portal/kde-portals.conf` (gemaakt door style.sh uit die van KDE) zegt
  `org.freedesktop.impl.portal.FileChooser=bugos;kde`; al het andere (schermdelen, afdrukken...) blijft bij KDE.
  `bugos-portal` (alleen Gio, D-Bus-naam `org.freedesktop.impl.portal.desktop.bugos`, gestart door D-Bus via
  `bugos-portal.service`) start per vraag het venster `bugos-kiezen` en geeft het de vraag als één regel JSON.
  Het venster lijkt op Bestanden: links je plekken, schijven en Computer, bovenin terug/omhoog, het pad, zoeken,
  Nieuwe map en het oogje voor verborgen bestanden (Ctrl+H), in het midden de tegels met voorbeeldjes. Onderin bij
  opslaan de naam (alleen het stuk voor de soort is gekozen), het soort bestand (een andere soort past de naam aan;
  typ je 'Vakantie' bij PNG, dan wordt het 'Vakantie.png'), en de keuzes van de app (vinkjes en lijstjes). Bestaat
  het bestand al, dan vraagt hij of het vervangen mag. Een pad typen mag ook ('~/Afbeeldingen/x.png', de naam van
  een map gaat die map in). Openen: dubbelklik, of meer tegelijk als de app dat vraagt; een map kiezen toont alleen
  mappen. Hij onthoudt per app waar je de vorige keer koos (`~/.config/bugos/kiezen.json`), net als Windows.
  Vangnet: start het venster niet of loopt het vast zonder antwoord, dan stelt `bugos-portal` dezelfde vraag aan
  de portal van KDE; na twee keer gaat de rest van de sessie meteen naar KDE. Altijd het venster van KDE: maak
  `~/.config/bugos/kiezen-kde` aan. KWin geeft het venster meteen de focus (`/etc/xdg/kwinrulesrc`).
- Wachtwoord voor beheerderstaken: `plasma-polkit-agent.service` start nu `bugos-wachtwoord-of-kde` (drop-in
  `50-bugos-wachtwoord.conf`). Dat start `bugos-polkit-agent`: die meldt zich bij polkit voor je sessie en start
  per vraag het venster `bugos-wachtwoord`. Het venster toont de zin van de app (uit zijn .policy-bestand, in je
  eigen taal), jouw naam (of een keuzelijst als er meer beheerders zijn), het wachtwoordveld met een oogje, en
  'Meer weten' (de actie, en bij pkexec de opdracht). Het controleren doet polkit zelf met PAM
  (`PolkitAgent.Session`, `polkit-agent-helper-1`): het venster hoort alleen 'gelukt' of 'mislukt'. Fout
  wachtwoord: een rode zin en nog eens. Het wachtwoord gaat alleen via een pijp van het venster naar de agent;
  nooit op een opdrachtregel of in een log. De agent neemt alleen vragen aan van polkit zelf (anders kon elk
  programma een nep-venster laten zien). Vangnet: kan de agent niet starten (een onderdeel ontbreekt, polkit wil hem
  niet) of komt het venster niet op het scherm, dan zet hij de noodstand aan en wordt hij het venster van KDE
  (`/usr/libexec/bugos-kde-polkit-agent`, de link die style.sh legt); start hij binnen twee minuten drie keer, dan
  ook. Bij de volgende keer inloggen probeert BugOS het weer met het eigen venster. In de container nagekeken
  tegen de echte polkitd en PAM: goed wachtwoord, eerst fout en dan goed, en annuleren
  (`BUGOS_POLKIT_ECHT=1 tools/test_wachtwoord.py`, als root).
- App stopped working: a crash goes from systemd-coredump to DrKonqi's processor, which sends the journal entry
  over the socket `drkonqi-coredump-launcher.socket` (a SEQPACKET socket, one connection per crash). The drop-in
  `drkonqi-coredump-launcher@.service.d/50-bugos.conf` swaps only the program on the receiving end for
  `bugos-crash-launcher`. That reads the entry (JSON) and decides (`bugos_crash.decide`): an app you opened (a
  visible .desktop file, found by its `app-…` scope, also for Flatpaks, or else by its program) that is really gone
  gets the window `bugos-app-stopped`: 'Kate is gestopt', what that means, Reopen (`gio launch` of the .desktop
  file, in a scope of its own via `systemd-run`, because systemd ends the crash service once the window closes) and 'Meer weten' with the program and the signal in plain words. Quiet (one line in the log): background
  parts and the desktop itself, a helper or a browser tab while the app still runs (other processes left in its
  scope), the same app again within a minute, and crashes from an earlier session (DrKonqi's pickup). Safety net:
  an entry we cannot read, or a window that does not start, goes to KDE's own launcher with exactly the same
  packets on a fresh socket of the same kind as fd 3 (with `LISTEN_FDS`/`LISTEN_PID` like systemd sets them). Want
  DrKonqi back: create `~/.config/bugos/drkonqi` (or set `BUGOS_CRASH=kde`).
- Print: apps that print through xdg-desktop-portal (Flatpaks, GTK and Chromium-based apps) get BugOS's window.
  The portal's `PreparePrint` shows `bugos-print`: the printer (the default first, with its state in plain words:
  ready, not reachable, paused), Save as PDF, copies, pages ('1-3, 5'; a wrong range says why and turns Print off),
  paper and orientation, colour and two-sided (only when the printer can). The app gets GTK's settings and page
  setup back plus our token; its `Print` call with that token sends the document straight to `lp` (with the
  printer's own PPD names for duplex and colour when it has them), or saves it as a PDF (in Documents by default).
  A `Print` without `PreparePrint` shows the window first. Safety net: a token we did not hand out, a window that
  does not start, or three failures in a row go to KDE's Print portal with the same file descriptor. Want KDE's
  window back: create `~/.config/bugos/print-kde` (or set `BUGOS_PRINT=kde`). BugOS's own PDF reader and Text
  editor show the same window in their own process (`bugos_print_dialog.print_document`): they draw the chosen
  pages into a PDF with the chosen paper and orientation, which goes to `lp` or is saved; the Text editor always
  prints at 10 pt, however far you zoomed in. Other Qt and KDE apps that print themselves still show Qt's own
  print window; the KWallet password prompt, the screen-share picker and the KDE
  modules under Settings > Advanced also stay KDE's, because KDE offers no way to put another window in their place.
- Nog niet op een echte computer getest; wel volledig zonder scherm (offscreen) en op plaatjes nagekeken.

## Android-apps (gebouwd 2026-11-24)

Waydroid: een echt Android (LineageOS, zonder Google) in een container. Elke app krijgt een eigen venster en komt in
het startmenu, zoals een gewone app.

- **Android-apps** in het startmenu (`bugos-android`), ook via Instellingen > Apps en gamen > Geïnstalleerde apps.
  - Nog niet klaar: één knop, **Android klaarzetten**. Dat is ongeveer 1 GB downloaden, en het vraagt één keer je
    wachtwoord (`pkexec /usr/libexec/bugos-android-root klaarzetten`, polkit `org.bugos.android`).
  - Klaar: **Appwinkel F-Droid installeren**, **Een .apk-bestand installeren…**, Android starten of stoppen, en
    **Android verwijderen** (alle Android-apps en hun gegevens weg).
- **Dubbelklik op een `.apk`** opent Android-apps en installeert de app, na een vraag. Is Android nog niet klaar, dan
  zet BugOS het eerst klaar en installeert daarna meteen die app.
- Wat klaarzetten doet (als beheerder): `waydroid init -s VANILLA` (zonder Google), elke app een eigen venster
  (`persist.waydroid.multi_windows=true` in `/var/lib/waydroid/waydroid.cfg`), de firewall laat het netwerk van
  Android door (`waydroid0` in de zone `trusted`), en `waydroid-container.service` aan. In het image staat die dienst
  uit (`build.sh`) tot je Android klaarzet.
- Terminal: `bugos-android status | klaarzetten | installeer <apk> | fdroid | start | stop | verwijderen`.
- De logica staat in `bugos_android.py`. `tools/test_android.py` test alles met een nagemaakte Waydroid.

Eerlijk over de grenzen:
- **Geen Google Play.** Dat mag BugOS niet meeleveren. Apps komen uit F-Droid of als `.apk`. Apps die Google nodig
  hebben (sommige bank-apps, apps met Google-inlog of -meldingen) werken niet.
- **Apps die alleen voor telefoonprocessors (ARM) gemaakt zijn, werken niet** op een gewone pc. Het meeste uit
  F-Droid werkt wel.
- **Nvidia:** Android tekent dan zonder videokaart. Dat is trager, maar het werkt.
- Nog niet getest op een echte computer (hier alleen met een nagemaakte Waydroid). Waydroid heeft de binder van de
  kernel nodig; die zit in de kernel van Fedora.
