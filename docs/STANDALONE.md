# BugOS op eigen benen: de eigen schil (weg A)

> Gekozen door de eigenaar op 2026-11-24: **weg A**. BugOS krijgt een volledig eigen schil (alles wat je ziet en
> aanraakt). KWin blijft alleen de onzichtbare motor die vensters op het scherm tekent. Plasma gaat er helemaal uit.

## Waarom weg A

| Weg | Wat | Werk |
|---|---|---|
| **A. Eigen schil** (gekozen) | Plasma eruit, een eigen BugOS-schil: taakbalk, startmenu, snelmenu, meldingen, bureaublad, systeemvak, vergrendel- en inlogscherm. KWin blijft als motor. | Maanden |
| B. Eigen motor erbij | Daarna ook een eigen compositor (op wlroots of Smithay, zoals COSMIC). | Een jaar of meer |
| C. Alles vanaf nul | Ook alles eronder zelf. | Niet realistisch |

Het doel van weg A (wens van de eigenaar): de gebruiker ziet en hoort zo min mogelijk van KDE. Elk scherm is van
BugOS, ziet eruit als BugOS en zegt het in gewone BugOS-woorden. Kan iets van KDE (nog) niet weg, dan verbergen we het
of zetten we het stil, zonder dat er iets stukgaat. Dat is nog niet af: wat er nog van KDE te zien is, en waarom, staat
in [Wat nog KDE is](#wat-nog-kde-is). Helemaal nul wordt het niet zolang KWin de motor is (het venstermenu, het
vergrootglas, de vragen bij bediening op afstand en het noodscherm van het vergrendelscherm horen bij KWin).
Bijna elk eigen bureaublad gebruikt een bestaande motor. Weg B blijft later mogelijk, omdat de schil met gewone
Wayland-protocollen praat.

## Hoe de schil in elkaar zit

- **`bugos-shell`**: a small C++ program (Qt 6) that loads the QML of the shell. C++ and not Python, because KWin before
  6.8 gave the list of windows (`org_kde_plasma_window_management`) only to a program that it knew by its own executable
  (`X-KDE-Wayland-Interfaces` in `bugos-shell.desktop`), and for KWin every Python script is `python3`. KWin 6.8 gives it
  to every program that is not in a sandbox. The list in the file stays: it says what the shell uses.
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
| Window previews when you hover an app on the taskbar (Plasma's task manager tooltips) | `bugos-shell`: `WindowPreview.qml`, a card per window with a live picture (`LiveThumbnail.qml`: KWin's screencast protocol and kpipewire) | 5 |
| Pictogrammen op het bureaublad | Eigen bureaublad: je bureaubladmap als pictogrammen (`shell/src/desktopfiles.h`, which never waits for a network drive), met een menu; select like Windows (a rectangle in the accent colour, Ctrl/Shift to add, Esc cancels, Ctrl+A) and move or delete several at once | 2 |
| Meerdere schermen | Taakbalk en bureaublad per scherm; menu's op het scherm waar je klikte | 2 |
| Rechtermuisknopmenu's van de taakbalk | Start (Win+X), an app (its recent files and its own actions, New window, Pin to / Unpin from taskbar, Pin to / Unpin from Start, Close, End task), an empty spot, the desktop (View, Sort by, New folder, New text file, Paste, Undo, Open in Terminal; a file: Open with, Cut, Copy, Rename, Delete, Compress, Properties; an app shortcut: Pin to Start, Pin to taskbar) | 2 |
| Vastgezette apps op de taakbalk | `~/.config/bugos/taakbalk`, from the start menu, the task list and the desktop; drag an app on the taskbar to reorder it (Windows 11: the others slide aside), the new order is saved there | 2 |
| Device notifier (Plasma's popup for a new USB stick) | `bugos-drive-notify`: a BugOS notification "USB stick connected — 'Name' (16 GB)" with Open (opens it in Files) | 5 |
| Taakbalk instellen (Plasma: paneel bewerken) | Grootte (klein/normaal/groot) en Start met je apps links of in het midden: `~/.config/bugos/taakbalkstijl` (Instellingen > Uiterlijk > Taakbalk); what Start shows below Pinned (Recently used: the last 15 apps, the default; All apps as a list or grid; nothing): `~/.config/bugos/start-menu`, the apps in `~/.config/bugos/start-recent-apps`; rechts één knop met internet, geluid en batterij (`bugos-start-data --tray`) | 2 |
| Snelmenu-knoppen kiezen | The pencil in the quick menu (edit mode like Windows 11: unpin, "+ Add", drag to move, Done): `tiles` in `~/.config/bugos/snelmenu.json` (`bugos-start-data --zet tiles ...`; `verborgen` is still written for a rollback) | 2 |
| Achtergrond (plasma-apply-wallpaperimage) | `~/.config/bugos/achtergrond` (Instellingen schrijft het), licht/donker uit een pakket | 2 |
| Vergrendelscherm (wat je ziet) | Eigen scherm in het shell-pakket `org.bugos.schil`; het wachtwoord controleert kscreenlocker (PAM) | 3 |
| Schermmelding bij volume- en helderheidstoetsen (OSD, in plasmashell) | `org.kde.osdService` in `bugos-shell` | 3 |
| Meldingengeschiedenis (in plasmashell) | Meldingencentrum achter de bel op de taakbalk | 3 |
| Meldingen van Flatpak-apps (het meldingenportaal 'plasmanotify', in plasmashell) | `org.freedesktop.impl.portal.desktop.plasmanotify` in `bugos-shell`: BugOS-kaartjes | 5 |
| Meldingen per app uit/aan, 'niet storen' tijdens scherm delen (Inhibit), KDE-dienstnamen | `bugos-shell` leest plasmanotifyrc zoals Plasma, and mutes the sounds of notifications while it is quiet (`notificationsound.cpp`); KDE-diensten heten 'Apparaten', 'Internet', ... | 5 |
| Win+P: schermkeuze van kscreen (`org.kde.kscreen.osdService`) | BugOS-schermkeuze (`SchermKeuze.qml`), toepassen met kscreen-doctor zoals Instellingen > Scherm | 5 |
| Achtergrond instellen vanuit een app (`setWallpaper` op /PlasmaShell) | `bugos-shell` kopieert de foto en schrijft `~/.config/bugos/achtergrond` | 5 |
| Laatste stap van het opstartscherm (KSplash 'desktop', van plasmashell) | `bugos-shell` zodra de taakbalk er staat | 5 |
| What you copied stays when its app closes (Klipper, in plasmashell) | `bugos-shell`: `shell/src/clipboard.cpp`, over KWin's `ext-data-control-v1`; no history | 5 |
| Afmelden, opnieuw opstarten, uitzetten (wat je ziet) | Het BugOS-uitzetscherm (`Logout.qml`, was er al) | (al klaar) |
| 'Toon in map' uit andere apps (Dolphin, via `org.freedesktop.FileManager1`; Flatpak-apps via het portaal) | BugOS Bestanden: `bugos-files --dbus` (`bugos_files_dbus.py`) toont de map met het bestand gekozen, in een open venster met die map of een nieuw; Dolphin's D-Bus-bestand gaat eruit (build.sh 5b), en mappen nooit naar Dolphin (`/etc/xdg/mimeapps.list`) | (los van de schil) |
| Inlogscherm | Het BugOS-inlogscherm: SDDM met het thema `/usr/share/sddm/themes/bugos` (de standaard sinds 2026-12-07); Plasma Login blijft als reserve | 3 |
| Window title bars (KWin's Breeze decoration) | BugOS's own KWin decoration `org.bugos.decoration` (`decoration/`, the title bar of the design canvas); the Aurorae themes `BugOS`/`BugOSDark`/`BugOSBlack` and Breeze stay as fallbacks | 3 |
| Alt+Tab window switcher (KWin's default layout) | BugOS's own switcher: `/usr/share/kwin/tabbox/bugos` | 3 |
| Overview (KWin's Overview effect: Meta+W, four fingers up) | BugOS's own overview: the QML KWin effect `/usr/share/kwin/effects/bugos_overview`; KDE's Overview is off | 3 |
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
   - Accessibility (beta): the same button and switches as on the sign-in screen (large text, high contrast, on-screen keyboard),
     next to the password field. Remembered for you alone in `~/.config/bugos/lock-screen.conf` (`Access.qml`). Until you choose
     there, high contrast goes along with a contrast theme of your desktop. The on-screen keyboard goes away with the clock.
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
   - Terugweg: de sessie **'BugOS klassiek'** op het inlogscherm, de schakelaar **Instellingen > Uiterlijk >
     Het nieuwe BugOS-bureaublad**, of `bugos-schil klassiek`. Een beheerder kan het voor de hele computer kiezen:
     `echo klassiek | sudo tee /etc/bugos/schil`.
   - Safety net: when the new shell starts three times within 200 seconds (it keeps crashing, or hangs at the start), you get
     the classic desktop for the rest of that session, with a notification that stays until you close it
     (`bugos-schil-of-plasma`). The drop-in of the unit makes systemd allow more starts than that, so that it does not give up
     first.
   - **Bewust niet: de Plasma-pakketten uit het image.** `plasma-workspace` is meer dan Plasma: het bevat ook het
     opstarten van de sessie (startplasma, ksmserver), het afmeldscherm waarin het BugOS-uitzetscherm draait
     (ksmserver-logout-greeter), de takenlijst-bibliotheek die de schil gebruikt (libtaskmanager), het herstellen van
     lettertypes en muis bij het inloggen (kcminit), en de pictogrammen van Windows-programma's in het systeemvak
     (xembedsniproxy). Andere pakketten (powerdevil, plasma-nm, xdg-desktop-portal-kde, kscreenlocker) hangen eraan.
     Het eruit halen betekent die hele laag opnieuw schrijven, zonder het te kunnen testen, en dan verdwijnt ook
     'BugOS klassiek' als terugweg. Het blijft dus, net als KWin, als onzichtbare motor. Pas als het nieuwe bureaublad
     een tijd goed werkt op echte computers, kan een volgende stap (een eigen sessie zonder startplasma, een eigen
     takenlijst-client) de klassieke sessie overbodig maken.

5. **Wat plasmashell nog stilletjes deed** (gebouwd 2026-11-30). Zonder plasmashell had een paar KDE-namen op de bus
   niemand meer, of liet de schil KDE-woorden zien. `bugos-shell` neemt die namen alleen als hij zelf
   `org.kde.plasmashell` heeft (dus het bureaublad van de sessie is); in 'BugOS klassiek' blijft alles van Plasma.
   - **Meldingen van Flatpak-apps** (Firefox: downloads, Gmail, WhatsApp Web, Teams) gingen stil verloren: Firefox mag
     `org.freedesktop.Notifications` niet zelf gebruiken en gaat via xdg-desktop-portal, dat ze (volgens
     `kde-portals.conf`) naar `org.freedesktop.impl.portal.desktop.plasmanotify` stuurt. Dat was plasmashell.
     `bugos-shell` is nu die achterkant (versie 2 van `org.freedesktop.impl.portal.Notification`, `shell/src/portaal.cpp`):
     de melding wordt een gewoon BugOS-kaartje met de naam en het pictogram van de app; een knop gaat terug via het
     portaal (`ActionInvoked`) of, bij een actie `app.*`, rechtstreeks naar de app (`ActivateAction`). Nagekeken met de
     echte xdg-desktop-portal 1.22.1 in de test-VM. Aan de portaalinstellingen hoeft niets te veranderen.
   - **Meldingen netjes**: jouw keuze in Instellingen > Meldingen (`[Applications][<app>] ShowPopups`) en de standaarden
     in `/etc/xdg/plasmanotifyrc` gelden nu ook in de schil; een app die een melding geeft, komt in die lijst
     (`Seen=true`, via kwriteconfig6). KDE-diensten heten 'Apparaten', 'Internet', 'Batterij en energie', ... met een
     BugOS-pictogram; KDE's jaarlijkse vraag om te doneren komt er niet door. `Inhibit`/`UnInhibit` (scherm delen):
     dan geen kaartjes, wel in het meldingencentrum, en daarna één kaartje 'er kwamen N meldingen binnen'. Geen
     plaatjes van internet in de tekst van een melding. A picture that an app sends with a notification (`image-data`,
     `image-path`: who wrote the message, the cover of a song) is on the card, kept small and only in memory. Under the bell
     the icon of the app is above its notifications.
   - **Win+P**: de sneltoets van kscreen (`/usr/share/kglobalaccel/org.kde.kscreen.desktop`) en KWin (bij een nieuw
     scherm aan een laptop) vragen `org.kde.kscreen.osdService showActionSelector`. De schil toont dan vier BugOS-tegels
     rechtsonder (alleen scherm 1, hetzelfde beeld, uitbreiden, alleen scherm 2) en zet ze om met kscreen-doctor, met
     dezelfde regels als Instellingen > Scherm (`schermkeuze.js` = `bugos_config_scherm.py`). Blind terug naar je
     eigen scherm: Win+P en dan 1. Gaat kscreen ooit uit het image, dan moet de schil Win+P zelf bij kglobalaccel
     aanmelden (tools/test_image.sh waarschuwt).
   - **Achtergrond vanuit een app**: na 'Toestaan' in het achtergrondportaal roept KDE `setWallpaper` aan op
     `/PlasmaShell`; de schil kopieert de foto (zoals Instellingen) en schrijft `~/.config/bugos/achtergrond`.
   - **Opstartscherm**: KSplash wacht op de stap 'desktop', die van plasmashell kwam. Zonder bleef het BugOS-
     opstartscherm tot systemd het na 40 seconden stopte. Nu stuurt de schil die stap zodra de taakbalk er staat.
   - **The clipboard** (2026-12-22): on Wayland the clipboard belongs to the program that copied, and it is empty when that
     program stops. In Plasma Klipper takes it over; here `shell/src/clipboard.cpp` does, in a thread of its own. It reads
     what you copy at once (files, text, HTML and other text, one picture; 64 MB in all) and keeps it in memory, never on
     disk, and nothing that is marked as a password. While the program is there, nothing changes. When the clipboard becomes
     empty, the shell offers what it kept with the mark `application/x-kde-onlyReplaceEmpty`: KWin takes that only when the
     owner is gone, so a password manager that empties the clipboard after half a minute leaves it empty. One exception, the
     same as with Klipper: KWin cannot tell this for a program on Xwayland, so what such a program empties comes back.
     Test: `clipboard-test` (in `tools/test_shell_dbus.sh`).
   - **Taskbar and notifications (2026-12-13, from the owner's test round)**:
     - Drag to reorder: press an app on the taskbar and move the mouse a little (the system's drag distance, 10 px):
       the icon follows the mouse and the others slide aside (150 ms, OutCubic); on release libtaskmanager moves the
       task (`TasksModel.move`, `syncLaunchers`, SortManual) and the shell saves the pinned order in
       `~/.config/bugos/taakbalk` (`saveTaskbarOrder`; pinned apps that are not installed keep their place). An open app
       that is not pinned keeps its new place for the session, as in Windows. Click, right-click and middle-click work
       as before; the end of a drag is never a click. Test: `tools/test_taskbar.py` (a stand-in TasksModel).
     - Pin to Start in the right-click menu of a taskbar app and of an app shortcut on the desktop: the start menu's
       own favourites, through `bugos-start-data --vastzetten|--losmaken <id>`.
     - USB stick notification: `bugos-drive-notify` (a small Python service, started at sign-in, no Qt) watches udisks
       on the system bus, waits 1.5 s for all partitions of a stick, and asks `bugos_drives.schijven()` what is new.
       The card is a normal org.freedesktop.Notifications notification (as Files) with Open; Open mounts through
       udisks when needed and opens Files there. Not in 'BugOS klassiek' (Plasma has its own popup).
       Test: `tools/test_drive_notify.py` (fake lsblk, stand-ins for python3-dbus and GLib).
     - Motion: menus and pop-ups fade in and grow from their edge (160 ms; `LaagVenster.openAnimation`), new
       notification cards slide in from the right (200 ms), taskbar buttons shrink a little while pressed (120 ms).
     - Window previews ("ik krijg ook geen preview als ik erover hover"): hover an app with windows for 400 ms and a
       card appears above its button (`WindowPreview.qml`, a layer window of the kind `preview`: above everything,
       takes the mouse, never the keyboard). One card per window, side by side (five at full size, more get smaller):
       the app icon, the window title and a live picture of the window; the close button appears on hover. Click a
       picture: that window comes to the front; the close button or a middle click: that window closes, and the card
       follows (it reads the task's windows from libtaskmanager: a grouped app has them as children). From one
       button to the next while a card is open: the next one at once. Leaving the button and the card for 300 ms
       closes it; pressing the button or opening a menu puts it away. A pinned app without windows gets its name as
       a tooltip instead. The live picture is KDE's own way, as in Plasma's task manager: `ScreencastingRequest`
       (libtaskmanager) asks KWin to stream the window over PipeWire (`zkde_screencast_unstable_v1`, one of the
       `X-KDE-Wayland-Interfaces` in `bugos-shell.desktop`), and
       `PipeWireSourceItem` (kpipewire, `packages.txt`) shows it at the window's own pixels. That part is a file of its
       own behind a Loader (`LiveThumbnail.qml`), like the app icon (`AppIcon.qml`, Kirigami): if a module is
       missing, only that file fails and the card shows the app icon large; the shell always loads. A minimized
       window shows the icon until KWin has a picture of it; windows that ask not to be captured
       (`IsExcludedFromCapture`) never get a live picture. Test: `tools/test_taskbar.py` (also with stand-ins for
       kpipewire and ScreencastingRequest) and `tools/test_shell.py`.
   - Testen: `tools/test_shell_dbus.sh` (het echte programma op een eigen D-Bus, met `meldingen-test` voor de
     meldingen van dichtbij) en `tools/test_shell.py` (de QML, met schermafbeeldingen via `BUGOS_SHELL_FOTO`).

Elke fase eindigt met een werkende computer. Sinds fase 4 is 'BugOS klassiek' de terugweg. Op het inlogscherm staat
'BugOS' bovenaan en is die voor een nieuwe gebruiker al gekozen: Plasma Login zet sessiebestanden die met `plasma`
beginnen altijd eerst (`plasma.desktop` heet in BugOS 'BugOS'), en kiest de eerste als je nog nooit een sessie koos
(broncode plasma-login-manager Plasma/6.8, `sessionmodel.cpp` en `GreeterState.qml`).

## Het inlogscherm (SDDM met het BugOS-thema)

Fedora 44 gebruikt Plasma Login Manager. Het scherm daarvan zit vast in het programma (Main.qml in de qrc, nagekeken in
plasma-login-manager); alleen de achtergrond is in te stellen. Daarom (keuze van de eigenaar, 2026-11-24): SDDM met een
eigen BugOS-thema. Eerst als proef, sinds 2026-12-07 de standaard, met vangnetten.

- **Het scherm** (`Main.qml`): pictogrammen in plaats van tekstknoppen. Een zacht vervaagde achtergrond, de klok, je
  foto (of je eerste letter) met een gloed, je naam, en een wachtwoordveld met een oog (tonen/verbergen) en een pijl om
  in te loggen. Een melding bij een fout wachtwoord. Caps Lock (a line under the field, on the lock screen too) and the
  keyboard layout (letters at the bottom left) come from KWin, with KDE's own QML parts (`Keyboard.qml`): on Wayland SDDM
  does not know them. Meer mensen op de computer: hun
  ronde foto's eronder (klik, of pijltje omhoog/omlaag). Linksonder een knop met een beeldscherm voor het bureaublad
  ('BugOS' of 'BugOS klassiek', een lijst met vinkje); rechtsonder ronde knoppen voor slaapstand, opnieuw
  opstarten en uitzetten. De naam van een knop verschijnt als je de muis erop houdt. Zonder gebruikerslijst typ je je
  inlognaam. Op een tweede scherm alleen de achtergrond. De pictogrammen zijn de lijnen uit het BugOS-pictogrammen-
  thema, getekend met QtQuick.Shapes; vervagen en ronde foto's met QtQuick.Effects (allebei uit Qt Quick zelf). Kan de
  computer dat vervagen niet tekenen, dan blijft de gewone achtergrond. Same style as the lock screen. Het thema volgt de afspraken uit de broncode van SDDM (GreeterApp.cpp, GreeterProxy.h, UserModel,
  SessionModel). Test: `tools/test_sddm_thema.py`.
- **Accessibility (beta)**: a button at the bottom right, before Sleep, with three switches. **Large text** lays the screen out for a
  smaller one and draws it up to 1.5 times as large. **High contrast** has the colours of the contrast theme Night sky and no
  picture. **On-screen keyboard** (`OnScreenKeyboard.qml`) is our own: it puts the character on the key in the field, with
  pages for symbols and accented letters, in the order of the real keyboard (QWERTY, AZERTY, QWERTZ). It has Latin letters only.
  `Access.qml` remembers the choices for everyone on the computer (`~/.config/bugos-sign-in.conf` of the sddm account); without
  it the screen still works. The switches (`AccessPanel.qml`) and the keyboard are the same files as on the lock screen; each has a copy,
  and `tools/test_lockscreen.py` checks that they stay the same. The sign-in screen has a fourth switch, the screen reader (Orca; also Win + Ctrl + Enter). A theme cannot
  start a program, so `bugos-signin-reader-switch.path`, a systemd unit of the sddm account, looks at that file and starts or stops
  `bugos-signin-reader.service`. On the lock screen there is no such switch: the screen reader of your own session is there.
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
     The sddm account owns `/var/lib/sddm`, so `controle` (root) removes a counter that is a link or a FIFO and
     writes it with `dd oflag=nofollow,nonblock`: it never writes through a link the sddm account put there.
  4. Kun je niet inloggen terwijl SDDM wel draait: Ctrl+Alt+F3, inloggen, `sudo bugos-inlogscherm plasma`.
- **Zelf kiezen**: `sudo bugos-inlogscherm plasma` (het oude scherm) of `sudo bugos-inlogscherm sddm` (weer het
  BugOS-scherm), daarna opnieuw opstarten. De keuze voor het oude scherm staat in `/etc/bugos/inlogscherm` en blijft
  ook als een update van BugOS SDDM weer aanzet (dan houdt `controle` SDDM tegen). Een vangnet dat inspringt, onthoudt
  dat ook: op die computer werkte SDDM niet.
- **Automatisch inloggen** (`bugos-login`) staat in de instellingen van allebei. Was het aangezet toen SDDM nog niet in
  BugOS zat, dan kopieert `controle` het vóór de eerste start van SDDM, zodat het na de update blijft werken.
- Veilig bekijken zonder iets te veranderen: `sddm-greeter-qt6 --test-mode --theme /usr/share/sddm/themes/bugos`.
- Still to check now that SDDM is the default: SDDM 0.21 sorts the sessions by file name and, without an earlier
  sign-in, picks the first one (`lastIndex` 0, SDDM source `SessionModel.cpp`). That is `z-bugos-klassiek.desktop`, before
  `plasma.desktop`; the BugOS theme should then pick 'BugOS' itself (`userModel.lastUser` is empty then).
- **Nog niet op een echte computer getest**: SDDM op Wayland met KWin als motor (`50-bugos.conf`), en of SELinux
  `pam_exec` in de sessie van SDDM laat werken. Lukt dat laatste niet, dan telt alleen `state.conf`; in het ergste
  geval springt vangnet 3 onterecht in en zie je het oude inlogscherm (je kunt dan gewoon inloggen).

## Title bars, Alt+Tab and the overview (built 2026-12-07)

KWin stays as the engine that draws windows, but the two things of it that you see are now BugOS's own. Both use
KWin's public formats (an Aurorae theme and a window switcher package); everything in them is written for BugOS.

- **Title bars, now** (built 2026-12-14): BugOS's own KWin decoration plugin, `org.bugos.decoration`
  (`decoration/`, C++ against KDecoration 3), replaces the Aurorae theme below as the default (`/etc/xdg/kwinrc` and
  the look-and-feel defaults: `library=org.bugos.decoration`, no theme key). It draws the title bar of the design
  canvas (step 2) for every window KWin decorates: one 38 px bar in the window colour, the app icon (16 px, a click
  opens the window menu) and the title (12.5 px, weight 500, scaled with the `[WM] activeFont` size) on the left,
  minimize, maximize and close on the right (44 x 30, touching, real 1.6 px line glyphs from `WINDOW_GLYPHS`, `knop_hover` on
  hover, red `knop_hoofd` behind close, darker while pressed, dimmed in a window that is not active), a 1 px `rand`
  line under the bar for other apps (none for BugOS apps, app id `bugos-*`: their own header row continues the
  window surface, docs/BRAND.md), 10 px round corners on all four corners (KWin clips the window to them), a 1 px outline
  (`rand_sterk` light and true black, `rand` dark) and the canvas shadow (0 12 30, 10 % light, 18 % dark, 60 % of
  that for inactive windows; none in true black, where the outline is the edge). Maximized windows are square with no
  outline or shadow, and the corner pixel at the top right hits close; a corner against the screen edge (tiled) is
  square. The colours come from the window's colour scheme (`[Colors:Header]`) the moment it changes, so light, dark
  and true black need no restart and no theme key; another scheme (Breeze Dark) keeps its own bar and title colour,
  with hover, pressed and the line under the bar mixed from those two so they still show. Everything is snapped to
  the device pixel grid (also at 125/150/175 %; the outline and the line under the bar are 1 device px up to 175 %
  and 2 at 200 %, rounded down like Breeze), the title is set in device pixels so 12.5 px stays 12.5 px at 200 %, and
  its baseline sits where a browser puts it in the canvas. Apps whose app id is on `/usr/share/bugos/own-title-bar`
  (the BugOS apps that draw their own bar) get no bar, only the corners, outline, shadow and resize edge; their
  modal dialogs keep the bar. The decision is per app id (KDecoration tells a decoration nothing about window types
  or parents), so a listed app must draw its own bar in every window that is not modal; `tools/test_kwin_bugos.py`
  checks its dialog classes. In System Settings > Window Decorations the plugin is "BugOS"; the Aurorae themes are
  listed as "BugOS classic, light/dark/true black". Sizes, glyphs
  and colours come from `bugos_ui.py` through `python3 tools/decoration/make.py`, which writes
  `decoration/src/bugos_tokens.h` (CI checks it is up to date). Built in the `decoration` stage of the Containerfile
  against the KDecoration, KCoreAddons and Qt of the base image; `style.sh` stops the build if the plugin is missing
  or has a symbol the image does not have. `bugos-theme inloggen` moves accounts that still have the old BugOS
  Aurorae title bar in their own `kwinrc` over once (`decoration_once`); it writes `library=org.bugos.decoration`
  instead of deleting the key, because `kwriteconfig6 --delete` leaves `library[$d]`, which also hides the default
  of `/etc/xdg/kwinrc` (KWin then shows Breeze). Tests: `decoration-test` (painting, colours
  per theme, crisp glyphs at every scale, the canvas layout, the shadow, the own-title-bar list) and
  `decoration-preview`, which loads the built plugin through KDecoration's bridge the way KWin does, drives it
  (hover, click, maximize, tile, inactive, colour scheme switches, button layout and border size changes, 200
  windows created and deleted, also under AddressSanitizer) and writes screenshots; both run in the CI job
  "decoration". Also checked in a real KWin 6.8.4 session (virtual backend, OpenGL on llvmpipe; no real GPU yet):
  Qt, GTK 3/4 and XWayland apps, the listed apps with one bar, window states, scale 1.5 and 2, live theme and
  decoration switches, 100 windows, button layouts and border sizes. If the title bar misbehaves, Settings > Updates and system > Advanced > Window Decorations brings back
  Breeze or the Aurorae BugOS theme.
- **Title bars, before** (the fallback): an Aurorae SVG theme in two versions, `BugOS` (light) and `BugOSDark` (dark), in
  `/usr/share/aurorae/themes`. The bar has the colour of the window with no line under it, rounded top corners, a soft
  shadow with a hairline edge, the app's icon on the left with the title after it (like Windows 11), and the BugOS
  line icons as buttons (minimize, maximize/restore, close); a rounded patch shows on hover, red behind close. The
  text colour of an Aurorae theme is fixed, hence two themes: `bugos-theme licht|donker` (and every login) switches
  between them and tells KWin to redraw, but only while a BugOS title bar is in use; a title bar you picked yourself in the KDE settings stays. `/etc/xdg/kwinrc` makes it the default;
  the Aurorae plugin comes from the package `aurorae`, and `style.sh` stops the build if it or the theme files are
  missing (KWin would show a broken fallback). Made from the BugOS colours and icons by
  `python3 tools/aurorae/make.py`; `tools/aurorae/preview.py` draws them the way Aurorae puts the parts together.
  Test: `tools/test_aurorae.py` (parts and sizes, colours, the round corner, the shadow, the red close button,
  readable titles, the app icon), and the light/dark switch in `tools/test_os_system.sh`.
- **The app icon in the title bar** (built 2026-12-13): `kwinrc` `ButtonsOnLeft=M`. The "menu" button of KWin draws
  the window's own icon when the theme has no `menu.svg` (Aurorae v2: `FallbackMenuDecorationButton`, the icon painted
  in its rectangle; v1: `MenuButton.qml`), so the theme has none on purpose. `ButtonWidthMenu=18` makes it an 18 px
  icon (Windows 11: 16 in a 32 px bar; ours is 38), vertically centred, 12 px from the edge and 8 px before the title.
  A click opens KWin's window menu. `CloseOnDoubleClickOnMenu=false` is a decision: in KDecoration that option makes a
  single click do nothing (the menu then only opens on press-and-hold), so a double-click does not close the window as
  it does in Windows; Alt+F4 and the cross do. On Wayland KWin finds the icon (and the name the taskbar shows) through
  the window's app id: `maak_app` in `bugos_ui.py` gives Qt the desktop id without `.desktop` and uses the `Icon=` of
  that same `.desktop` file as the window icon; the file chooser (`bugos-kiezer`), the question window
  (`bugos-vraag`) and the live stick's welcome window have a hidden `.desktop` file for this. Because the icon says
  which app it is, BugOS's apps no longer put their own name in the title: Files shows `Documents`, Photos
  `holiday.jpg`, Terminal the tab's name, a window without a document the app's name once (`Settings`); a window
  without any title gets the name from its `.desktop` file instead of the program name. The taskbar's menu, preview and
  screen-reader name use the app's name (libtaskmanager's `AppName`), not the window title. Test:
  `tools/test_window_identity.py` (every app: a `.desktop` file, its icon in the BugOS theme, the id and icon
  `maak_app` gives Qt; no title ends with the app's own name), `tools/test_aurorae.py`, `tools/test_kwin_bugos.py`
  (`kwinrc` and the look-and-feel defaults) and `tools/test_taskbar.py`.
- **Alt+Tab**: a window switcher package (`KWin/WindowSwitcher`) in `/usr/share/kwin/tabbox/bugos`
  (`kwinrc [TabBox] LayoutName=bugos`): in the middle of the screen a panel with a card per window (icon, title,
  preview), a red ring around the chosen window, the close cross under the mouse, arrow keys and Delete like Windows 11.
  Light and dark through Kirigami.Theme, large text grows with it. Only QtQuick, Kirigami and KWin. Checked in a nested
  KWin 6.8.3 (Fedora 44) with real windows; test: `tools/test_kwin_bugos.py`.
- **Overview**: a KWin effect written in QML (`/usr/share/kwin/effects/bugos_overview`, `X-Plasma-API`
  `declarativescript`), on by default; `/etc/xdg/kwinrc` switches KDE's Overview off and this one on (`[Plugins]`). It opens with KDE's own "Overview" shortcut (the action has the same name, so Meta+W or a key someone set
  keeps working), with Meta+Tab (like Task View in Windows) and with four fingers up on the touchpad (four down
  closes it). Per screen: the wallpaper, dimmed; a search field that takes what you type; the windows of that screen
  and desktop as big previews in centred rows (never bigger than the window itself), each with its icon and title.
  Arrow keys and Enter, or a click, go to a window (a minimized one comes back); the round button or a middle click
  closes one; Escape (after clearing the search) or a click next to the windows closes the overview. Windows that keep
  out of Alt+Tab are not shown. Test: `tools/test_overview.py`, with stand-ins for KWin's types (same names and shape
  as KWin Plasma/6.5).
- **Snap Assist** (Beta): a KWin effect written in QML (`/usr/share/kwin/effects/bugos_snapassist`), on by
  default (`[Plugins] bugos_snapassistEnabled=true`). After a window goes into a quick tile (KWin's
  `quickTileModeChanged`: a drag to an edge or corner, or Meta+arrow), the free part of that screen's quick tile layout
  shows a card per other window; the chosen one goes into the free tile with `Tile.manage()`. It covers the screens with
  the wallpaper and every window drawn live in place, so nothing jumps, and it stays away while a fullscreen window is
  on any screen. Settings > Display and appearance > Multitasking turns it off (and Snap windows, KWin's
  `ElectricBorderTiling`). Test: `tools/test_snap_assist.py`, with stand-ins for KWin's types (KWin 6.8).
- **Snap layouts** (Beta): rest the pointer on a maximize button for half a second, or press Win+Z, and a panel shows the
  halves, the quarters and the whole screen as pictures. Three parts: the KWin script `bugos_snaplayouts` (knows the
  window, does the snapping), the panel `SnapLayouts.qml` in bugos-shell (asked over D-Bus, `snapLayouts` on
  `org.kde.PlasmaShell`, answered with the place that was picked) and the title bars (the decoration plugin and
  `bugos_titlebar.py`, which run the script's shortcut "BugOS Snap Layouts Pointer" after the rest). Settings > Display
  and appearance > Multitasking turns it off. Test: `tools/test_snap_layouts.py` and `tools/test_shell_dbus.sh`, with
  stand-ins; not yet seen in a real KWin.
- **Lists in the quick menu**: the arrow of Wi-Fi, Bluetooth and the volume opens a list in the same panel: networks to
  connect to, devices, the outputs and the volume per app. `bugos-start-data --zet wifi_list|wifi_connect|...` does the
  work (NetworkManager, BlueZ, PipeWire). A secured network that has no saved password opens Settings, which asks for it.
- **Not yet tested on a real computer**. Tested in KWin 6.8.4 on a virtual machine (December 2026): the title bar, Alt+Tab,
  the overview and Snap Assist, also with the screen locked. If the title bar looks wrong, Settings > Updates and system > Advanced > Window Decorations brings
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
  Notifications, Mouse, Keyboard, Easier to see, Time and language, Login, Startup apps, Default apps, Privacy,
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
| **Teksteditor** (zoals Kladblok, en een codeerprogramma) | `bugos-teksteditor`, logica in `bugos_teksteditor.py`, code-logica in `bugos_code.py`, codeer-onderdelen in `bugos_teksteditor_code.py`, compare view in `bugos_teksteditor_vergelijk.py` | KWrite en Kate (blijven, verborgen; code opent ook in de Teksteditor) | `tools/test_teksteditor.py`, `tools/test_code.py` |
| **Foto's** (zoals Foto's van Windows) | `bugos-fotos`, logica in `bugos_fotos.py` | Gwenview (not in the Store either) | `tools/test_fotos.py` |
| **Rekenmachine** (zoals die van Windows) | `bugos-rekenmachine`, logica in `bugos_rekenmachine.py` | KCalc (not in the Store either) | `tools/test_rekenmachine.py` |
| **PDF-lezer** (zoals die in Edge) | `bugos-pdf`, logica in `bugos_pdf.py` | Okular (not in the Store either) | `tools/test_pdf.py` |
| **Uitpakken** (zoals 'Alles uitpakken' in Windows) | `bugos-uitpakken`, logica in `bugos_uitpakken.py` | Ark (not in the Store either) | `tools/test_uitpakken.py` |
| **Muziek** (zoals Mediaspeler in Windows) | `bugos-muziek`, logica in `bugos_muziek.py`, speler-onderdelen in `bugos_speler.py` | Elisa (not in the Store either) | `tools/test_muziek.py` |
| **Video's** (zoals Films & tv in Windows) | `bugos-videos`, logica in `bugos_videos.py`, speler-onderdelen in `bugos_speler.py` | Haruna (not in the Store either) | `tools/test_videos.py` |
| **Terminal** (zoals Windows Terminal) | `bugos-terminal`, het scherm, de stuurcodes, toetsen en het proces in `bugos_terminal.py` | Konsole (blijft, verborgen) | `tools/test_terminal.py` |
| **Speciale tekens** (zoals Tekenoverzicht en het emojivenster) | `bugos-tekens`, groepen, namen en zoeken in `bugos_tekens.py` | KCharSelect en KDE's emojikiezer (blijven, verborgen) | `tools/test_tekens.py` |
| **Open and Save as** (in BugOS apps and Store apps, like in Windows) | `bugos_kiezer.py` (the window, also called directly by the BugOS apps), `/usr/libexec/bugos-kiezer-portal` (the portal service, `bugos_kiezer_portal.py`) | KDE's file window (stays as the fallback) | `tools/test_kiezer.py` |
| **Password for admin tasks** (like User Account Control) | `/usr/libexec/bugos-wachtwoord` (the polkit agent), logic in `bugos_wachtwoord.py`, D-Bus in `bugos_wachtwoord_agent.py`, window in `bugos_wachtwoord_venster.py` | KDE's password window (polkit-kde-agent, stays as the fallback) | `tools/test_wachtwoord.py` |
| **App stopped working** (like "X has stopped working" in Windows) | `bugos-app-stopped` (the window), `/usr/libexec/bugos-crash-launcher` (receives the crash), logic in `bugos_crash.py` | DrKonqi (stays as the safety net) | `tools/test_crash.py` |
| **Network sign-in** (the web page of a hotel, train or guest network; works without a browser) | `bugos-network-sign-in`, window in `bugos_network_sign_in.py`, the web view and its rules in `bugos_webview.py`; opened by Welcome, Troubleshoot and `bugos-shell` (the button of KDE's notification) | the default browser (stays as the safety net) | `tools/test_network_sign_in.py` |
| **Open link** (a web link while nobody chose a default browser: to a browser that is installed, or the question to get one) | `bugos-open-link`, logic in `bugos_open_link.py`; the last choice for http and https in `/etc/xdg/kde-mimeapps.list` | KDE's guess (the app for HTML files: the Text editor) | `tools/test_open_link.py` |
| **Print** (the print window, like in Windows) | `bugos-print` (the window), `/usr/libexec/bugos-portal` (the portal `bugosprint`, Print only), logic in `bugos_print.py`, window in `bugos_print_dialog.py` | KDE's print window (stays as the safety net) | `tools/test_print.py` |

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
  met libarchive (via ctypes; zit in de basis van Fedora), met Python zelf als reserve voor zip en tar. A 7z with a
  password is read by 7-Zip itself (`7z`, the password through a pipe); a RAR with a password cannot be opened, and
  the window says so. Veilig: namen
  met `../` of `/etc/...`, links naar buiten en apparaten worden overgeslagen (zip slip). Bestanden heeft in het menu
  van de rechtermuisknop **Alles uitpakken** (op een archief) en **Inpakken als zip** (op alles). It also makes 7z
  and tar archives, so Ark is no longer installed or in the Store.
- Muziek: zoekt zelf in de map Muziek (en andere mappen die je toevoegt) en laat **Nummers**, **Albums** (met
  hoesjes) en **Artiesten** zien, met zoeken. De gegevens (titel, artiest, album, nummer, jaar, duur, hoesje) leest
  hij zelf uit mp3 (ID3v1/v2), flac, ogg/opus, m4a en wav: geen extra pakketten. Een **wachtrij** (hierna afspelen,
  achteraan toevoegen, weghalen), door elkaar, herhalen (alles of één), en onderin een balk met hoesje, knoppen,
  tijd en volume (dat klinkt zoals je oor het hoort). Onthoudt de wachtrij en waar je was. Afspelen met
  QtMultimedia; een bestand dat niet speelt wordt overgeslagen met een melding. Mediatoetsen werken als het venster
  actief is. With playlists and radio, so Elisa is no longer installed or in the Store. Music is an MPRIS player on
  the session bus (`bugos_mpris.py`): the song, its cover and play/pause/next reach the media card in the quick menu
  (`bugos-start-data --snel` reads every MPRIS player with busctl, also Firefox and Spotify). Test:
  `tools/test_mpris.py`.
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
  (Ctrl+Shift+F), groter/kleiner (Ctrl+= en Ctrl+-, ook Ctrl + muiswiel). Two or more terminals side by side in one
  tab (Ctrl+Shift+D); Alt+Left and Alt+Right go to the one on that side. Kopiëren en plakken zoals Windows
  Terminal: Ctrl+C kopieert als je iets gekozen hebt (anders gewoon 'stop'), Ctrl+V plakt (niet in vim/nano, die
  hebben Ctrl+V zelf), en ook Ctrl+Shift+C/V. Dubbelklik kiest een woord of pad, driemaal een regel, Alt+slepen een
  blok. Plak je meer regels zonder dat de shell 'tussen haakjes' vraagt, dan vraagt hij eerst (anders voert elke
  regel zich meteen uit). Ctrl+klik op een adres opent het; een bestand erin slepen zet het pad erin. Sluit je een
  tabblad of het venster terwijl er iets draait, dan vraagt hij het. Kleuren: alleen het accent voor de cursor en wat
  je kiest; programma's kleuren met de BugOS-kleuren van het Konsole-profiel (fel wit is wel echt wit). Ctrl+Alt+T
  opent hem, net als Terminal in Win+X; KDE ('Terminal hier openen', apps met Terminal=true) en installatiescripts
  van AppImages gebruiken hem ook. Konsole blijft als reserve, verborgen en zonder Ctrl+Alt+T.
- Open and Save as: the BugOS apps call the window directly (`bugos_kiezer.kies_bestand` and friends, in their own
  process, really modal); no BugOS app uses Qt's or KDE's file dialog any more (`tools/test_kiezer.py` checks that).
  Apps from the Store (Flatpak) ask xdg-desktop-portal, and `/etc/xdg-desktop-portal/kde-portals.conf` sends
  `org.freedesktop.impl.portal.FileChooser=bugos;kde;` to `bugos.portal`: D-Bus starts `/usr/libexec/bugos-kiezer-portal`
  (`bugos_kiezer_portal.py`, D-Bus name `org.freedesktop.impl.portal.desktop.bugos`), which shows the same window and
  stops by itself after ten minutes without requests. The window looks like Files (the path is built by the same
  code, `bugos_files_navigeren.kruimel_delen`). Without `bugos.portal`, xdg-desktop-portal falls back to KDE; your own
  `~/.config/xdg-desktop-portal/kde-portals.conf` with `org.freedesktop.impl.portal.FileChooser=kde` brings KDE's window
  back.
- Password for admin tasks: `plasma-polkit-agent.service` now starts `bugos-wachtwoord-of-kde` (drop-in
  `50-bugos-wachtwoord.conf`), which starts BugOS's own polkit agent `/usr/libexec/bugos-wachtwoord`. It speaks the small
  agent protocol of polkitd itself over D-Bus (`bugos_wachtwoord_agent.py`; a Python subclass of
  `PolkitAgent.Listener` crashes in PyGObject 3.56) and runs the PAM conversation with `PolkitAgent.Session`. The window
  (`bugos_wachtwoord_venster.py`) says in plain words what is asked and by whom, for pkexec exactly which program
  starts, who gives permission, and has the password field with an eye, Details, Cancel and Allow. The password is never
  stored, shown or logged. Safety net: if the agent starts three times within two minutes, or `~/.config/bugos/wachtwoordvenster`
  (or `/etc/bugos/wachtwoordvenster`) says `kde`, KDE's agent takes over for that session.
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
- Print: apps that print through xdg-desktop-portal (Flatpaks, GTK and Chromium-based apps) get BugOS's window
  (`kde-portals.conf`: `org.freedesktop.impl.portal.Print=bugosprint;kde;`; `bugosprint.portal`, D-Bus name
  `org.freedesktop.impl.portal.desktop.bugosprint`, served by `/usr/libexec/bugos-portal`).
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

## Wat nog KDE is

Het doel (zie boven): zo min mogelijk KDE zien en horen. Wat al weg of stil is, en wat (nog) blijft:

**Weg of stil** (KDE-minder, 2026-11-30; getest door `tools/test_kde_minder.py`, in het beeld door `tools/test_image.sh`):

| Wat je van KDE zag of hoorde | Wat BugOS doet | Waar |
|---|---|---|
| Elk jaar vanaf 1 december 'Doneer aan KDE' | De kded-module `donationmessage` start niet, en de melding staat ook zelf uit | `/etc/xdg/kded5rc`, `donationmessage.notifyrc` |
| 'USB-apparaat gevonden', 'Beeldscherm gevonden', met plopgeluid | Module `devicenotifications` uit, de gebeurtenissen ook | `kded5rc`, `plasma_workspace.notifyrc` |
| Aanmeld- en afmeldgeluid (Fedora zet dat aan) | Stil; `/etc/xdg` gaat vóór Fedora's kde-profile in `XDG_CONFIG_DIRS` | `plasma_workspace.notifyrc` |
| Geluid als het wachtwoordvenster opent | Stil (het venster zelf blijft tot BugOS een eigen venster heeft) | `polkit-kde-authentication-agent-1.notifyrc` |
| 'Niet meer verbonden', 'Beperkte verbinding' | Stil; 'Captive portal' (met Inloggen) en echte fouten blijven | `networkmanagement.notifyrc` |
| Springend app-pictogram naast de aanwijzer bij elke start | KWin's opstartfeedback uit | `/etc/xdg/klaunchrc` |
| 'Handboek' (F1), 'Wat is dit?', 'Over <programma>', 'Sneltoetsen/Werkbalken/Meldingen instellen' in KDE-programma's | Kiosk-regels `action/...=false`; geldt voor de KDE-programma's in BugOS zelf (KWrite, Konsole, Ark), niet voor Flatpaks uit de Winkel | `style.sh` (kdeglobals) |
| KRunner (Alt+F2, Alt+spatie) | Stopt meteen: kiosk-sleutel `run_command=false` (zonder `action/`) | `style.sh` (kdeglobals) |
| 'Nieuw bericht' van wall/write, de inotify-vraag, 'Get Plasma Browser Integration' | Modules uit (`kwrited`, `inotify`, `browserintegrationreminder`) | `kded5rc` |
| Kate, KCharSelect, KHelpCenter, colord-kde, KFind, KDebugSettings, KJournald, KInfoCenter, KWalletManager, KRDP, Krfb, Plasma Vault, audio-cd's, KDE-accounts, het tabblad Delen, KDE's achtergronden, Plasma Browser Integration, kde-inotify-survey | Pakketten uit het beeld (`rpm -e`, zonder `--nodeps`) | `build.sh` (KDE_EXTRA) |

Kate en KCharSelect staan in de Winkel (Flathub) voor wie ze mist; het startmenu geeft ze dan dezelfde BugOS-naam.
KDE Connect stays in the image: it is the engine of Phone Link and Nearby sharing (Settings). Its own autostart,
tray applet, menu entries and Dolphin menu item stay off; its daemon runs only while one of the two is on
(`bugos-phone-link.service`).
BugOS has its own Special characters app with emoji on Win+. (`bugos-tekens`, like in Windows 11).

**Blijft, met reden:**

- **kamera**: een fotocamera (PTP) openen in Bestanden gaat via `camera:/` en kio-fuse (U225).
- **plasma-drkonqi**: its crash socket brings a crash to BugOS's own 'X stopped working' window
  (`bugos-crash-launcher`); DrKonqi's own window no longer shows.
- **flatpak-kcm**: de enige plek om toestemmingen van apps terug te draaien (Geavanceerde instellingen).
- **De systeembel en de geluiden bij meldingen in KDE-programma's**: nuttige terugkoppeling (ook Windows piept daar).
  **Batterij bijna leeg** blijft hoorbaar.
- **De muisaanwijzer (Breeze) en de geluiden (Ocean)**: nog van KDE, tot er een BugOS-aanwijzer en een
  BugOS-geluidsthema zijn. De geluiden die alleen 'KDE' zeggen (aanmelden, afmelden, insteken, wachtwoordvenster)
  zijn al stil.
- **Het inlogscherm (Plasma Login)**: alleen de achtergrond is van BugOS; indeling en teksten zijn van KDE. Het
  BugOS-inlogscherm is de proef met SDDM hierboven.
- **KDE Instellingen** ('Geavanceerde instellingen'): de ene bewuste deur voor gevorderden.
- **Wat bij KWin hoort** (het venstermenu, het vergrootglas, vragen bij bediening op afstand, het noodscherm van het
  vergrendelscherm) en de pakketten die plasma-workspace nodig heeft (`rpm -e --test` weigert): zie fase 4.

## Android-apps (gebouwd 2026-11-24)

Waydroid: een echt Android (LineageOS, zonder Google) in een container. Elke app krijgt een eigen venster en komt in
het startmenu, zoals een gewone app.

- **Android-apps** in het startmenu (`bugos-android`), ook via Instellingen > Apps en gamen > Mijn apps.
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
