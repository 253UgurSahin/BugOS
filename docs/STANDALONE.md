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
| Meldingen van Flatpak-apps (het meldingenportaal 'plasmanotify', in plasmashell) | `org.freedesktop.impl.portal.desktop.plasmanotify` in `bugos-shell`: BugOS-kaartjes | 5 |
| Meldingen per app uit/aan, 'niet storen' tijdens scherm delen (Inhibit), KDE-dienstnamen | `bugos-shell` leest plasmanotifyrc zoals Plasma; KDE-diensten heten 'Apparaten', 'Internet', ... | 5 |
| Win+P: schermkeuze van kscreen (`org.kde.kscreen.osdService`) | BugOS-schermkeuze (`SchermKeuze.qml`), toepassen met kscreen-doctor zoals Instellingen > Scherm | 5 |
| Achtergrond instellen vanuit een app (`setWallpaper` op /PlasmaShell) | `bugos-shell` kopieert de foto en schrijft `~/.config/bugos/achtergrond` | 5 |
| Laatste stap van het opstartscherm (KSplash 'desktop', van plasmashell) | `bugos-shell` zodra de taakbalk er staat | 5 |
| Afmelden, opnieuw opstarten, uitzetten (wat je ziet) | Het BugOS-uitzetscherm (`Logout.qml`, was er al) | (al klaar) |
| 'Toon in map' uit andere apps (Dolphin, via `org.freedesktop.FileManager1`; Flatpak-apps via het portaal) | BugOS Bestanden: `bugos-files --dbus` (`bugos_files_dbus.py`) toont de map met het bestand gekozen, in een open venster met die map of een nieuw; Dolphin's D-Bus-bestand gaat eruit (build.sh 5b), en mappen nooit naar Dolphin (`/etc/xdg/mimeapps.list`) | (los van de schil) |
| Inlogscherm | Proef: SDDM met het BugOS-thema (`/usr/share/sddm/themes/bugos`), aan met `sudo bugos-inlogscherm sddm`; de standaard blijft Plasma Login | 3 (proef) |
| Sessie (startplasma, ksmserver) | Blijft voorlopig: onzichtbaar loodgieterswerk; pas nodig als plasma-workspace uit het image gaat | 4 |
| Takenlijst (libtaskmanager uit plasma-workspace) | Eigen Wayland-client (plasma-window-management) | 4 |
| plasma-workspace en Plasma-pakketten | Uit het image | 4 |

## Fases

1. **Proefsessie** (gebouwd 2026-11-24): `bugos-shell` met paneel, startmenu, snelmenu, klok, takenlijst, achtergrond en meldingen.
   (Toen een aparte proefsessie; sinds fase 4 de gewone sessie 'BugOS'.)
2. **Compleet voor elke dag** (gebouwd 2026-11-24): systeemvak, bureaubladpictogrammen, meerdere schermen,
   rechtermuisknopmenu's, vastmaken aan de taakbalk, Bureaublad tonen, je eigen achtergrond.
   Nog open voor een volgende ronde: de meldingengeschiedenis (de bel), uitleg bij het aanwijzen van een pictogram
   in het systeemvak, Alt+F1 (de Meta-toets werkt al; Win+D doet KWin zelf), slepen op het bureaublad.
3. **Eigen sessie** (gebouwd 2026-11-24): het BugOS-vergrendelscherm, de schermmelding bij de volume- en
   helderheidstoetsen, en het meldingencentrum (de bel). Wat je bij afmelden en uitzetten ziet, was al van BugOS.
   - Vergrendelscherm: `bugos-sessie` zet `PLASMA_DEFAULT_SHELL=org.bugos.schil`; kscreenlocker (via KWin) laadt dan
     `/usr/share/plasma/shells/org.bugos.schil/contents/lockscreen/LockScreen.qml`. De gewone sessie haalt die variabele
     weg (`/etc/xdg/plasma-workspace/env/bugos-schil.sh`). Lukt het laden niet, dan toont kscreenlocker zijn eigen
     noodscherm (nagekeken in kscreenlocker Plasma/6.5): niemand wordt buitengesloten.
     Veilig proberen zonder te vergrendelen: `/usr/libexec/kscreenlocker_greet --testing --shell org.bugos.schil`.
   - Bewust niet in fase 3: de sessie zelf (startplasma) en de takenlijst-client. Die zie je niet, en ze zijn pas
     nodig als plasma-workspace uit het image gaat (fase 4). Ze nu vervangen zou alleen risico geven.
   - Het inlogscherm: zie "Open keuze" hieronder.
4. **De nieuwe schil is de standaard** (gebouwd 2026-11-24).
   - De gewone sessie (op het inlogscherm 'BugOS') geeft het nieuwe bureaublad: `/etc/xdg/plasma-workspace/env/bugos-schil.sh`
     vraagt `bugos-schil kies` en zet dan `BUGOS_SCHIL=1` en `PLASMA_DEFAULT_SHELL=org.bugos.schil`.
   - Terugweg: de sessie **'BugOS klassiek'** op het inlogscherm, de schakelaar **Instellingen > Uiterlijk >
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
     plaatjes van internet in de tekst van een melding.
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
   - Testen: `tools/test_shell_dbus.sh` (het echte programma op een eigen D-Bus, met `meldingen-test` voor de
     meldingen van dichtbij) en `tools/test_shell.py` (de QML, met schermafbeeldingen via `BUGOS_SHELL_FOTO`).

Elke fase eindigt met een werkende computer. Sinds fase 4 is 'BugOS klassiek' de terugweg. Op het inlogscherm staat
'BugOS' bovenaan en is die voor een nieuwe gebruiker al gekozen: Plasma Login zet sessiebestanden die met `plasma`
beginnen altijd eerst (`plasma.desktop` heet in BugOS 'BugOS'), en kiest de eerste als je nog nooit een sessie koos
(broncode plasma-login-manager Plasma/6.8, `sessionmodel.cpp` en `GreeterState.qml`).

## Het inlogscherm (proef met SDDM)

Fedora 44 gebruikt Plasma Login Manager. Het scherm daarvan zit vast in het programma (Main.qml in de qrc, nagekeken in
plasma-login-manager); alleen de achtergrond is in te stellen. Daarom (keuze van de eigenaar, 2026-11-24): SDDM met een
eigen BugOS-thema, eerst als proef.

- BugOS bevat SDDM (`sddm`, `sddm-wayland-plasma` in packages.txt), maar zet het niet aan: `build.sh` houdt Plasma Login
  als standaard (`systemctl enable --force plasmalogin.service`).
- Proberen: `sudo bugos-inlogscherm sddm` en opnieuw opstarten. Terug: `sudo bugos-inlogscherm plasma`.
  Automatisch inloggen (`bugos-login`) gaat mee.
- Het thema volgt de afspraken uit de broncode van SDDM (GreeterApp.cpp, GreeterProxy.h, UserModel, SessionModel).
  Lukt het laden niet, dan toont SDDM zijn ingebouwde scherm: inloggen kan dan nog steeds.
- Start SDDM helemaal niet, dan zet het vangnet (`sddm.service.d/50-bugos-vangnet.conf` met OnFailure=
  `bugos-inlogscherm-terug.service`) vanzelf Plasma Login terug en start het.
- Kun je niet inloggen terwijl SDDM wel draait: Ctrl+Alt+F3, inloggen, `sudo bugos-inlogscherm plasma`. Terug naar een
  vorige BugOS bij het opstarten helpt hier niet: de keuze staat in /etc.
- Veilig bekijken zonder iets te veranderen: `sddm-greeter-qt6 --test-mode --theme /usr/share/sddm/themes/bugos`.
- Let op, nog te doen voor SDDM de standaard kan worden: SDDM 0.21 zet de sessies op bestandsnaam en kiest zonder
  eerdere aanmelding de eerste (`lastIndex` 0, broncode SDDM `SessionModel.cpp`). Dat is `bugos-klassiek.desktop`,
  vóór `plasma.desktop`. Het BugOS-thema moet dan zelf 'BugOS' kiezen (`userModel.lastUser` is dan leeg).
- Werkt de proef goed (inloggen, automatisch inloggen, de proefsessie kiezen), dan wordt SDDM de standaard.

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
| KDE Connect (tel:/sms:-links), Kate, KCharSelect, KHelpCenter, colord-kde, KFind, KDebugSettings, KJournald, KInfoCenter, KWalletManager, KRDP, Krfb, Plasma Vault, audio-cd's, KDE-accounts, het tabblad Delen, KDE's achtergronden, DrKonqi, Plasma Browser Integration, kde-inotify-survey | Pakketten uit het beeld (`rpm -e`, zonder `--nodeps`) | `build.sh` (KDE_EXTRA) |

Kate en KCharSelect ('Speciale tekens') staan in de Winkel (Flathub) voor wie ze mist; het startmenu geeft ze dan
dezelfde BugOS-naam. Een eigen BugOS-kiezer voor emoji en speciale tekens op Win+. (zoals in Windows 11) is een
volgende stap.

**Blijft, met reden:**

- **kamera**: een fotocamera (PTP) openen in Bestanden gaat via `camera:/` en kio-fuse (U225).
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
