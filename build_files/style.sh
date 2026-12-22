#!/usr/bin/bash
# BugOS - bouwscript, stap 4: de BugOS-stijl als standaard voor nieuwe gebruikers
# ===============================================================================
# Wordt ingelezen door build.sh (". /ctx/style.sh"), niet los gedraaid: het
# draait dan met dezelfde instellingen (set -ouex pipefail).

# 4. BugOS-stijl als standaard voor nieuwe gebruikers.
kwriteconfig6 --file /etc/xdg/kdeglobals --group KDE --key LookAndFeelPackage org.bugos.desktop
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key ColorScheme BugOSLight
# Dubbelklik om te openen, net als in Windows.
kwriteconfig6 --file /etc/xdg/kdeglobals --group KDE --key SingleClick false

# >>> kde-minder: kiosk-regels (getest door tools/test_kde_minder.py en tools/test_image.sh)
# Zo min mogelijk KDE zien (een echt BugOS-gevoel). Kiosk-regels van KDE voor iedereen:
#  - geen "Over KDE", "Fout melden bij KDE", "Doneren" en "Taal van dit programma" in de Help-menu's;
#  - ook geen "<Programma>-handboek" (F1: KDE's handleiding in KHelpCenter, dat in build.sh weggaat), "Wat is dit?"
#    en "Over <programma>" (een venster met tabbladen over KDE Frameworks): van KDE's eigen Help-menu blijft dan
#    niets over (alleen wat een programma er zelf in zet);
#  - geen "Sneltoetsen instellen...", "Werkbalken instellen..." en "Meldingen instellen..." in het menu Instellingen
#    van KDE-programma's: drie KDE-vensters vol KDE-begrippen. Het gewone "<Programma> instellen..." blijft: daar
#    staan de instellingen van het programma zelf (in de VM nagekeken met KWrite, voor en na);
#  - geen KRunner (Alt+spatie, Alt+F2) in de menu's van Plasma: het BugOS-startmenu zoekt apps, bestanden en
#    instellingen al.
# Met 'action/' ervoor: KDE's menu's vragen KAuthorized::authorizeAction("<naam>"), en dat leest de sleutel
# "action/<naam>". KHelpMenu en KActionCollection (kf6-kxmlgui) zetten een geweigerde actie dan uit én verbergen hem,
# ook zijn sneltoets (F1, Shift+F1). Nagekeken in de VM (KDE Frameworks 6.32): alle namen staan in libKF6XmlGui,
# libKF6ConfigGui en libKF6ConfigWidgets, libKF6XmlGui gebruikt authorizeAction, en een echte KWrite liet de acties
# weg (org.kde.KMainWindow.actionIsEnabled gaf false, en de menu's misten ze).
# Geldt voor de KDE-programma's die in BugOS zelf zitten (KWrite, Konsole, Ark, Dolphin, Spectacle). KDE-apps uit de
# Winkel (Flatpak, zoals Foto's/Gwenview en Okular) zien /etc/xdg van de computer niet; daar blijven deze regels.
for actie in help_about_kde help_report_bug help_donate switch_application_language run_command \
    help_contents help_whats_this help_about_app \
    options_configure_keybinding options_configure_toolbars options_configure_notifications; do
    kwriteconfig6 --file /etc/xdg/kdeglobals --group "KDE Action Restrictions" --key "action/$actie" false
done
# KRunner zelf leest een ANDERE sleutel: zonder 'action/'. /usr/bin/krunner vraagt alleen
# KAuthorized::authorize("run_command") (nm -D: hij gebruikt geen authorizeAction; broncode krunner/main.cpp van
# Plasma 6.8), en dat vóór hij zich op D-Bus aanmeldt. Met alleen action/run_command bleef KRunner gewoon werken. Met
# deze sleutel stopt krunner meteen (exit 255), ook als Alt+F2 of Alt+spatie hem via D-Bus start
# (plasma-krunner.service heeft Restart=no: geen herstart-lus). tools/test_image.sh kijkt dat na in het beeld.
# Niets in BugOS gebruikt KRunner: het startmenu zoekt zelf (bugos-start-data), ook in de klassieke sessie.
kwriteconfig6 --file /etc/xdg/kdeglobals --group "KDE Action Restrictions" --key run_command false
# <<< kde-minder: kiosk-regels
#  - geen "Configureren..." in de rechtermuismenu's van taakbalk, startknop en apps zolang ze op slot staan
#    (bugos-panel zet taakbalk en bureaublad op slot). Zonder slot doet deze regel niets. NOOIT de sleutel
#    plasma/plasmashell/unlockedDesktop gebruiken: dan weigert Plasma de scripts van bugos-panel.
kwriteconfig6 --file /etc/xdg/kdeglobals --group "KDE Action Restrictions" --key plasma/allow_configure_when_locked false
# Het rechtermuismenu van het bureaublad voor nieuwe gebruikers: zonder "Bewerkmodus", "Terminal openen",
# "Scherm vergrendelen", KDE's "Bureaublad en achtergrond" enz. (bestaande gebruikers: bugos-panel standaard).
# Plasma leest dit bestand niet uit /etc/xdg, dus via /etc/skel. Alleen groep 0 (bureaublad), NOOIT groep 1
# (paneel): dan verdwijnt het hele taakbalkmenu. De regel "RightButton;NoModifier=org.kde.contextmenu" moet erin,
# anders heeft het bureaublad helemaal geen menu.
mkdir -p /etc/skel/.config
cat >/etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc <<'EOF'
[ActionPlugins][0]
RightButton;NoModifier=org.kde.contextmenu

[ActionPlugins][0][RightButton;NoModifier]
_add panel=false
_display_settings=false
_lock_screen=false
_logout=false
_open_terminal=false
_run_command=false
_wallpaper=false
add widgets=false
configure=false
configure shortcuts=false
desktop edit mode=false
edit mode=false
manage activities=false
remove=false
EOF
# Het rechtermuismenu op een bestand of map (bureaublad, Dolphin): zonder KDE-onderdelen die BugOS niet gebruikt:
# "Activiteiten >" (Meta+Q gaat ook uit: bugos-panel), "Tags toekennen >", "Via KDE Connect versturen" (KDE Connect
# start niet vanzelf, zie hieronder) en de kluis (Plasma Vault). /etc/xdg wordt hiervoor wel gelezen (KConfig);
# de sleutel is de bestandsnaam van de plug-in in /usr/lib64/qt6/plugins/kf6/kfileitemaction (zonder .so).
# Ook "Openen als beheerder" (kio-admin: Dolphin met beheerdersrechten, een KDE-venster; Dolphin zelf is verborgen).
# Nagekeken in Kinoite 44: alle vijf bestaan in /usr/lib64/qt6/plugins/kf6/kfileitemaction, en geen van hun
# metadata heeft een eigen "Id", dus KIO gebruikt echt de bestandsnaam als sleutel.
# Wat blijft (KDE, met reden): "Eigenschappen" (het KDE-venster met grootte en rechten; BugOS heeft er nog geen eigen
# venster voor) en "Openen met <programma>" (de echte naam van het programma).
for plugin in kactivitymanagerd_fileitem_linking_plugin tagsfileitemaction kdeconnectfileitemaction \
    plasmavaultfileitemaction kio-admin; do
    kwriteconfig6 --file /etc/xdg/kservicemenurc --group Show --key "$plugin" false
done
# De Filelight-regel ("schijfgebruik bekijken") op elke map opent Filelight, een KDE-programma dat hieronder (4c) uit
# het startmenu gaat: Bestanden laat zelf zien wat de meeste ruimte inneemt (pakket tools). Die regel is geen
# plug-in maar een los servicemenu-bestand van het pakket filelight (rpm -ql filelight, Kinoite 44). rm -f: geen
# fout als filelight ooit niet meer in de basis zit.
rm -f /usr/share/kio/servicemenus/filelight.desktop
# KWin (vensters, titelbalk, Alt+Tab, vastklikken, animaties, de hete hoek): alles staat in
# system_files/etc/xdg/kwinrc, met uitleg. Schrijf hier NIET met kwriteconfig6 in /etc/xdg/kwinrc: dat haalt de uitleg
# weg en dan klopt het bestand niet meer met de repo (tools/test_image.sh, 1b).
# KDE Connect does not start at sign-in by its own autostart entry: it gave "KDE Connect" notifications nobody asked
# for. Phone Link and Nearby sharing (Settings) start it through bugos-phone-link.service, only while one of them is
# on. Its D-Bus activation goes through that unit too (SystemdService=): a call to org.kde.kdeconnect while both are
# off then fails on the unit's condition instead of starting the daemon behind the settings' back.
if [ -f /etc/xdg/autostart/org.kde.kdeconnect.daemon.desktop ]; then
    printf '%s\n' '[Desktop Entry]' 'Hidden=true' >/etc/xdg/autostart/org.kde.kdeconnect.daemon.desktop
fi
if [ -f /usr/share/dbus-1/services/org.kde.kdeconnect.service ]; then
    sed -i '/^SystemdService=/d' /usr/share/dbus-1/services/org.kde.kdeconnect.service
    printf 'SystemdService=bugos-phone-link.service\n' >>/usr/share/dbus-1/services/org.kde.kdeconnect.service
fi

# The window title bar: BugOS's own KWin decoration (org.bugos.decoration, built in the 'decoration' stage of the
# Containerfile), set in system_files/etc/xdg/kwinrc. Without the plugin, or with one that cannot load (a symbol that
# the KDecoration or Qt of this image does not have, for instance after a framework update above), KWin would show a
# broken fallback, so then the build stops here, loudly. The breezerc settings below give Breeze (for whoever picks
# it in the KDE settings) the BugOS look too; Aurorae (tools/aurorae) stays installed as a fallback.
DECORATION_PLUGIN=""
for map in /usr/lib64/qt6/plugins /usr/lib/qt6/plugins; do
    if [ -f "$map/org.kde.kdecoration3/org.bugos.decoration.so" ]; then
        DECORATION_PLUGIN="$map/org.kde.kdecoration3/org.bugos.decoration.so"
    fi
done
if [ -z "$DECORATION_PLUGIN" ]; then
    echo "ERROR: the BugOS title bar (org.bugos.decoration) is missing, but KWin is set to use it (see kwinrc in system_files)." >&2
    exit 1
fi
if LC_ALL=C ldd -r "$DECORATION_PLUGIN" 2>&1 | grep -E "undefined symbol|not found"; then
    echo "ERROR: the BugOS title bar ($DECORATION_PLUGIN) cannot load in this image (see above)." >&2
    exit 1
fi
kwriteconfig6 --file /etc/xdg/breezerc --group Common --key OutlineCloseButton true
kwriteconfig6 --file /etc/xdg/breezerc --group Common --key ShadowSize ShadowLarge
kwriteconfig6 --file /etc/xdg/breezerc --group Windeco --key ButtonSize ButtonLarge
kwriteconfig6 --file /etc/xdg/breezerc --group Windeco --key DrawTitleBarSeparator false
kwriteconfig6 --file /etc/xdg/breezerc --group Windeco --key DrawBackgroundGradient false
kwriteconfig6 --file /etc/xdg/breezerc --group Windeco --key TitleAlignment AlignLeft

# Alt+Tab (the BugOS window switcher) and the BugOS overview are set in system_files/etc/xdg/kwinrc.

# Eén ontwerptaal voor het hele systeem (zie tools/design/README.md). De eigen
# BugOS-apps tekenen zichzelf; al het andere krijgt dezelfde stijl van:
#  - KDE-programma's (ook KDE Instellingen, Dolphin, Schijfbeheer): de
#    programmastijl Kvantum "BugOS" (licht) of "BugOSDark" (donker);
#  - pictogrammen: het thema "BugOS" (de rest komt van Breeze);
#  - taakbalk, pop-ups en tooltips: de Plasma-stijl "bugos".
# Licht/donker omzetten doet bugos-theme; die zet ook Kvantum om.
kwriteconfig6 --file /etc/xdg/kdeglobals --group KDE --key widgetStyle kvantum
kwriteconfig6 --file /etc/xdg/kdeglobals --group Icons --key Theme BugOS
kwriteconfig6 --file /etc/xdg/plasmarc --group Theme --key name bugos
# Kvantum leest zijn keuze uit ~/.config/Kvantum: nieuwe gebruikers krijgen hem
# via /etc/skel, bestaande via "bugos-theme eerste-keer" bij het inloggen.
for kv in /etc/skel/.config/Kvantum /etc/xdg/Kvantum; do
    mkdir -p "$kv"
    printf '[General]\ntheme=BugOS\n' >"$kv/kvantum.kvconfig"
done
# GTK-programma's (zoals Firefox) zoeken pictogrammen via deze index.
gtk-update-icon-cache -f -t /usr/share/icons/BugOS || true
# Ook hicolor: daar kwamen na de laatste dnf-stap het BugOS-logo en distributor-logo bij (U425).
gtk-update-icon-cache -f -t /usr/share/icons/hicolor || true

# GTK-programma's (Firefox, GNOME-apps, GTK-Flatpaks): het Breeze-GTK-thema. KDE
# zet daar zelf de BugOS-kleuren in (colors.css); bugos-theme zet er bij het
# inloggen de BugOS-laag bovenop (/usr/share/bugos/gtk, gemaakt door
# tools/gtk/make.py: alleen hoeken, schuifjes, schakelaars en het rood).
# We houden Breeze als naam: alleen dan geeft KDE GTK-vensters dezelfde
# vensterknoppen als alle andere vensters.
if [ ! -f /usr/share/themes/Breeze/gtk-3.0/gtk.css ] || [ ! -f /usr/share/themes/Breeze/gtk-4.0/gtk.css ]; then
    dnf5 install -y --setopt=install_weak_deps=False breeze-gtk-gtk3 breeze-gtk-gtk4 ||
        echo "LET OP: Breeze-GTK ontbreekt; GTK-programma's krijgen dan Adwaita met de BugOS-laag."
fi
for v in 3.0 4.0; do
    mkdir -p "/etc/xdg/gtk-$v"
    cat >"/etc/xdg/gtk-$v/settings.ini" <<'EOF'
[Settings]
gtk-theme-name=Breeze
gtk-icon-theme-name=BugOS
gtk-font-name=Inter 10
gtk-cursor-theme-name=BugOS-cursors
gtk-cursor-theme-size=24
gtk-xft-antialias=1
gtk-xft-hinting=1
gtk-xft-hintstyle=hintslight
gtk-xft-rgba=none
gtk-application-prefer-dark-theme=false
EOF
done

# Terminal (Konsole): het BugOS-profiel (kleuren uit tools/konsole/make.py,
# JetBrains Mono). bugos-theme wisselt licht/donker.
kwriteconfig6 --file /etc/xdg/konsolerc --group "Desktop Entry" --key DefaultProfile BugOS.profile
# Maar de terminal van BugOS is de eigen Terminal (bugos-terminal): 'Terminal hier openen' (in Dolphin), apps met
# Terminal=true (htop) en KDE-opdrachten die een terminal vragen, openen daarin. Konsole blijft als reserve.
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key TerminalApplication bugos-terminal
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key TerminalService bugos-terminal.desktop

# Lettertypes: Inter voor alles, JetBrains Mono voor code (meegeleverd in /usr/share/fonts/bugos).
fc-cache -f /usr/share/fonts/bugos || true
LETTER="Inter,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
for sleutel in font menuFont toolBarFont; do
    kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key "$sleutel" "$LETTER"
done
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key smallestReadableFont "Inter,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key fixed "JetBrains Mono,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
# The window title: 12.5 px Inter medium, as in the design (step 2; bugos_ui.TITLE_BAR title_px and title_weight).
# KDE stores points: 12.5 px at 96 dpi is 9.375 pt (QFont keeps the fraction; tools/test_kwin_bugos.py checks it).
kwriteconfig6 --file /etc/xdg/kdeglobals --group WM --key activeFont "Inter,9.375,-1,5,500,0,0,0,0,0,0,0,0,0,0,1"
# Font smoothing: grey antialiasing with slight hinting, no RGB subpixel rendering. OLED panels (QD-OLED, WOLED)
# do not have the R-G-B stripe that subpixel rendering assumes, so it gives coloured fringes around text there, and
# on a high-DPI screen it adds nothing. The same goes for fontconfig (/etc/fonts/conf.d/12-bugos-antialias.conf) and
# GTK (gtk-xft-* above). What someone picks in KDE's font settings goes into their own files and wins.
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key XftAntialias true
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key XftSubPixel none
kwriteconfig6 --file /etc/xdg/kdeglobals --group General --key XftHintStyle hintslight
# Animations: a little quicker than KDE's own (1.0), so windows and pop-ups feel smooth but never slow. The light mode
# for old computers (bugos-light-mode) sets it to 0 in the user's own kdeglobals and puts it back afterwards.
kwriteconfig6 --file /etc/xdg/kdeglobals --group KDE --key AnimationDurationFactor 0.85
# The mouse pointer for programs that read the GTK or X11 settings before KDE's (kcminputrc in system_files has the
# KDE default): the BugOS pointer (tools/cursors/make.py).
mkdir -p /usr/share/icons/default && rm -f /usr/share/icons/default/index.theme   # (may be a link into another theme)
printf '[Icon Theme]\nInherits=BugOS-cursors\n' >/usr/share/icons/default/index.theme
# Geen aparte KDE-accentkleur: die zou de zachte BugOS-selectie bij elke wissel van
# licht/donker weer fel maken. Het rood zit al in het kleurenschema (DecorationFocus).

# KDE's schakelaar (QQC2 Switch, o.a. in KDE Instellingen) kleurt "aan" met de selectiekleur,
# en die is in BugOS zacht rood. Laat hem net als in de BugOS-apps fel rood zijn met een wit bolletje.
SCHAKEL=/usr/lib64/qt6/qml/org/kde/desktop/private
if [ -f "$SCHAKEL/SwitchIndicator.qml" ]; then
    sed -i         -e 's/indicator.control.checked ? Kirigami.Theme.highlightColor : handleBorderColor/indicator.control.checked ? Kirigami.Theme.focusColor : handleBorderColor/'         -e 's/color: Qt.alpha(Kirigami.Theme.highlightColor, 0.5)/color: Kirigami.Theme.focusColor/'         -e 's/readonly property color handleColor: Kirigami.Theme.backgroundColor/readonly property color handleColor: "#ffffff"/'         "$SCHAKEL/SwitchIndicator.qml"
    # Zonder "prefer" laadt Qt de QML van schijf in plaats van de ingebouwde kopie.
    sed -i '/^prefer :\/qt\/qml\/org\/kde\/desktop\/private\/$/d' "$SCHAKEL/qmldir"
    grep -q focusColor "$SCHAKEL/SwitchIndicator.qml" || echo "LET OP: schakelaar-aanpassing paste niet (nieuwe KDE-versie?)"
fi

# >>> bureaubladmenu (getest door tools/test_native_shell.py)
# Het rechtermuismenu van het bureaublad: twee BugOS-regels erbij (Scherminstellingen, Achtergrond wijzigen) en
# Ctrl+Shift+D (opent KDE's "Bureaublad en achtergrond", ook als het bureaublad op slot staat) eraf. De mapweergave
# van KDE staat als QML op schijf. Breekt de bouw nooit (set -e): elke grep staat in een if of achter ||.
bureaubladmenu() {
    local ui="$1" bron="$2"
    local laag="$ui/FolderViewLayer.qml" hoofd="$ui/main.qml"
    # 1. Ctrl+Shift+D eraf, los van stap 2: ook als FolderViewLayer.qml in een nieuwe KDE-versie anders is.
    if [ -f "$hoofd" ]; then
        sed -i '/^[[:space:]]*shortcut: *"Ctrl+Shift+D"[[:space:]]*$/d' "$hoofd"
        if grep -q 'Ctrl+Shift+D' "$hoofd"; then
            echo "LET OP: bureaubladmenu: Ctrl+Shift+D staat nog in main.qml (nieuwe KDE-versie?); dat opent KDE's achtergrondvenster."
        fi
    else
        echo "LET OP: bureaubladmenu: $hoofd ontbreekt (nieuwe KDE-versie?)."
    fi
    # 2. De BugOS-regels: één regel achter het scheidingsstreepje dat KDE na zijn eigen regels zet.
    if [ ! -f "$laag" ] || ! grep -q '^ *Plasmoid\.contextualActions\.push(actionSeparator);$' "$laag"; then
        echo "LET OP: bureaubladmenu: FolderViewLayer.qml is anders dan verwacht (nieuwe KDE-versie?); geen BugOS-regels in het bureaubladmenu."
        return 0
    fi
    install -m0644 "$bron" "$ui/BugosBureaubladActies.qml"
    if ! grep -q 'BugosBureaubladActies.qml' "$laag"; then
        # Plasmoid.isContainment: niet in een losse "Mapweergave" die iemand op een paneel zet.
        sed -i 's|^\( *\)Plasmoid\.contextualActions\.push(actionSeparator);$|&\n\1if (Plasmoid.isContainment) { const bugosC = Qt.createComponent("BugosBureaubladActies.qml"); const bugosO = bugosC.status === Component.Ready ? bugosC.createObject(folderViewLayerComponent) : null; if (bugosO) { for (const a of bugosO.acties) Plasmoid.contextualActions.push(a); } else { console.warn("BugOS bureaubladmenu:", bugosC.errorString()); } } // BugOS|' "$laag"
    fi
    grep -q 'BugosBureaubladActies.qml' "$laag" || echo "LET OP: bureaubladmenu: invoegen in FolderViewLayer.qml lukte niet."
    return 0
}
# <<< bureaubladmenu
bureaubladmenu /usr/share/plasma/plasmoids/org.kde.desktopcontainment/contents/ui \
    /usr/share/plasma/plasmoids/org.bugos.taskbar/contents/ui/BureaubladActies.qml

# De kleuren van "BugOS Licht" ook echt in de standaardinstellingen zetten.
# Alleen de naam van het schema is niet genoeg: programma's zoals de verkenner
# lezen de kleuren zelf uit kdeglobals. Zo is alles meteen in BugOS-kleuren.
python3 - <<'PY'
import configparser


def lees(pad):
    c = configparser.RawConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    c.read(pad, encoding="utf-8")
    return c


schema = lees("/usr/share/color-schemes/BugOSLight.colors")
glob = lees("/etc/xdg/kdeglobals")
for groep in schema.sections():
    if groep == "General":
        continue
    if not glob.has_section(groep):
        glob.add_section(groep)
    for sleutel, waarde in schema.items(groep):
        glob.set(groep, sleutel, waarde)
with open("/etc/xdg/kdeglobals", "w", encoding="utf-8") as f:
    glob.write(f, space_around_delimiters=False)
PY

# De verkenner (Dolphin, in BugOS "Bestanden"): rustig en duidelijk.
kwriteconfig6 --file /etc/xdg/dolphinrc --group MainWindow --key MenuBar Disabled
kwriteconfig6 --file /etc/xdg/dolphinrc --group General --key ShowZoomSlider false
kwriteconfig6 --file /etc/xdg/dolphinrc --group General --key ShowSpaceInfo true
kwriteconfig6 --file /etc/xdg/dolphinrc --group General --key RememberOpenedTabs false
kwriteconfig6 --file /etc/xdg/dolphinrc --group General --key BrowseThroughArchives false

# Opstartscherm na het inloggen (KSplash) uit ons look-and-feel-pakket
kwriteconfig6 --file /etc/xdg/ksplashrc --group KSplash --key Engine KSplashQML
kwriteconfig6 --file /etc/xdg/ksplashrc --group KSplash --key Theme org.bugos.desktop

# Vergrendelscherm en inlogscherm: de BugOS-achtergrond.
# Het vergrendelscherm altijd met de DONKERE versie van Stip (A-16): KDE's vergrendelscherm zet de klok en de
# datum in wit met een dunne schaduw. Op de lichte Stip (bijna wit waar de klok staat) waren die in lichte modus
# nauwelijks te lezen. Op de donkere versie zijn ze in licht en donker goed leesbaar (zoals Windows 11, dat zijn
# vergrendelscherm ook niet laat meekleuren). Een vast bestand in plaats van de map: met de map kiest KDE zelf
# licht of donker bij het kleurenschema.
kwriteconfig6 --file /etc/xdg/kscreenlockerrc --group Greeter --group Wallpaper --group org.kde.image --group General \
    --key Image "file:///usr/share/wallpapers/bugos/contents/images_dark/3840x2160.jpg"
kwriteconfig6 --file /etc/xdg/kscreenlockerrc --group Greeter --group Wallpaper --group org.kde.image --group General \
    --key PreviewImage "file:///usr/share/wallpapers/bugos/contents/screenshot.jpg"
# Het inlogscherm. Fedora 44 gebruikt "Plasma Login Manager" (niet meer
# SDDM), met de achtergrond van Fedora. Nu: Stip, en net als het vergrendelscherm altijd de donkere versie: de
# klok en datum zijn wit, en op de lichte Stip waren ze nauwelijks te lezen (VM-test 2026-11-16).
if [ -d /usr/lib/plasmalogin ]; then
    cat >/usr/lib/plasmalogin/defaults.conf <<'EOF'
[Greeter]
WallpaperPlugin=org.kde.image

[Greeter][Wallpaper][org.kde.image][General]
Image=file:///usr/share/wallpapers/bugos/contents/images_dark/3840x2160.jpg
PreviewImage=file:///usr/share/wallpapers/bugos/contents/screenshot.jpg
EOF
fi
# Fase 4 (docs/STANDALONE.md): de gewone sessie is het nieuwe BugOS-bureaublad (bugos-schil), dus op het inlogscherm
# heet hij 'BugOS', niet 'Plasma (Wayland)'. Het klassieke bureaublad is de sessie 'BugOS klassiek'
# (wayland-sessions/z-bugos-klassiek.desktop). Plasma Login zet 'BugOS' bovenaan en kiest hem voor een nieuwe gebruiker:
# het zet sessiebestanden die met 'plasma' beginnen altijd eerst (broncode plasma-login-manager Plasma/6.8,
# sessionmodel.cpp), en neemt de eerste als je nog nooit een sessie koos (GreeterState.qml).
if [ -f /usr/share/wayland-sessions/plasma.desktop ]; then
    sed -i -e '/^Name\[/d' -e '/^Comment\[/d' -e 's/^Name=.*/Name=BugOS/' \
        -e 's/^Comment=.*/Comment=The BugOS desktop/' /usr/share/wayland-sessions/plasma.desktop
    grep -qx 'Name=BugOS' /usr/share/wayland-sessions/plasma.desktop
fi
# Oudere systemen met SDDM: daar ook de BugOS-achtergrond.
if [ -d /usr/share/sddm/themes/breeze ]; then
    printf '[General]\nbackground=/usr/share/wallpapers/bugos/contents/images_dark/3840x2160.jpg\ntype=image\n' \
        >/usr/share/sddm/themes/breeze/theme.conf.user
fi

# 4a. Uitzetscherm: het scherm met "Uitzetten", "Opnieuw opstarten" en
#     "Afmelden" dat je ziet als je via het startmenu uitzet. Plasma 6 laadt
#     dat scherm (Logout.qml) uit het SHELL-pakket org.kde.plasma.desktop, niet
#     uit het look-and-feel-pakket; oudere en andere paden kijken juist in het
#     look-and-feel-pakket. Daarom zetten we onze versie op allebei de plekken.
#     Het origineel van KDE blijft ernaast staan als Logout.qml.kde (om terug
#     te kunnen kijken); Plasma gebruikt dat bestand niet.
UITZET=/usr/share/bugos/logout/Logout.qml
UITZET_SHELL=/usr/share/plasma/shells/org.kde.plasma.desktop/contents/logout
if [ -d "$UITZET_SHELL" ]; then
    if [ -f "$UITZET_SHELL/Logout.qml" ] && [ ! -f "$UITZET_SHELL/Logout.qml.kde" ]; then
        cp -a "$UITZET_SHELL/Logout.qml" "$UITZET_SHELL/Logout.qml.kde"
    fi
    install -m0644 "$UITZET" "$UITZET_SHELL/Logout.qml"
    install -m0644 "${UITZET%/*}/bugos-aftellen.js" "$UITZET_SHELL/bugos-aftellen.js"
fi
mkdir -p /usr/share/plasma/look-and-feel/org.bugos.desktop/contents/logout
install -m0644 "$UITZET" /usr/share/plasma/look-and-feel/org.bugos.desktop/contents/logout/Logout.qml
install -m0644 "${UITZET%/*}/bugos-aftellen.js" /usr/share/plasma/look-and-feel/org.bugos.desktop/contents/logout/bugos-aftellen.js

# Opstartscherm (Plymouth): het eigen BugOS-thema 'bugos' (system_files/usr/share/plymouth/themes/bugos, gemaakt
# door tools/plymouth/make.py; uitleg in tools/plymouth/README.md). Het logo met drie rode bolletjes bij opstarten en
# uitzetten, en het BugOS-wachtwoordveld voor een versleutelde schijf, in plaats van Fedora's 'bgrt' met ons logo
# eronder. Het thema draait op 'two-step', de module die Fedora zelf gebruikt (geen extra pakket).
# Veiligheid: plymouth-set-default-theme zet 'Theme=bugos' in /etc/plymouth/plymouthd.conf; Fedora's eigen keuze
# (bgrt, in /usr/share/plymouth/plymouthd.defaults) blijft staan. Laadt ons thema om wat voor reden niet, dan probeert
# Plymouth eerst die en anders zijn tekstscherm: ook dat vraagt om het wachtwoord van de schijf.
PLYMOUTH_THEMAS=/usr/share/plymouth/themes
if [ -f "$PLYMOUTH_THEMAS/bugos/bugos.plymouth" ] && command -v plymouth-set-default-theme >/dev/null; then
    # keymap-render.png: de namen van alle toetsenbordindelingen ('us', 'nl'...) in één plaatje. Plymouth knipt de
    # naam eruit op plekken die IN Plymouth zelf staan, dus alleen Fedora's eigen plaatje van precies deze versie
    # past; daarom kopiëren we het bij elke bouw uit het spinner-thema (pakket plymouth-theme-spinner) en maken we
    # het niet zelf. Ontbreekt het, dan toont het wachtwoordscherm alleen geen naam van de indeling.
    if [ -f "$PLYMOUTH_THEMAS/spinner/keymap-render.png" ]; then
        install -m0644 "$PLYMOUTH_THEMAS/spinner/keymap-render.png" "$PLYMOUTH_THEMAS/bugos/keymap-render.png"
    fi
    if ! plymouth-set-default-theme bugos; then
        echo "LET OP: Plymouth-thema bugos kon niet de standaard worden; het opstartscherm blijft Fedora's bgrt."
    fi
    # Sharp and without delay (a 5120x2160 screen, 2026-12):
    #  - UseSimpledrmNoLuks=0: Fedora's plymouthd.defaults says 1, so without an encrypted disk Plymouth drew the boot
    #    screen at once on the firmware's framebuffer (simpledrm). The firmware often runs a big screen at a lower
    #    resolution (1920x1080 on a 5K2K monitor), which the monitor stretches: a blurry logo, then a jump when the
    #    graphics driver takes over. With 0 Plymouth waits for the real driver (at most DeviceTimeout seconds; the
    #    firmware's logo stays meanwhile) and draws at the screen's own resolution. With an encrypted disk Plymouth
    #    already did this (it ignores simpledrm then), so the password field is not affected. Starting is not slower:
    #    Plymouth never holds up the boot, only when its picture appears.
    #  - ShowDelay=0 and DeviceTimeout=8: Fedora's values, written here too, so they hold whichever of the two files
    #    Plymouth reads them from (no waiting before the boot screen shows).
    PLYMOUTH_CONF=/etc/plymouth/plymouthd.conf
    if grep -q '^\[Daemon\]' "$PLYMOUTH_CONF" 2>/dev/null; then
        sed -i -e '/^ShowDelay=/d' -e '/^DeviceTimeout=/d' -e '/^UseSimpledrmNoLuks=/d' "$PLYMOUTH_CONF"
        # Below the Theme= line, never straight below [Daemon]: plymouth-set-default-theme (and so dracut, which asks it
        # which theme goes into the initramfs) only reads the line right after [Daemon]. With these three lines there,
        # it said 'bgrt' and the BugOS boot screen was not in the initramfs (build of 2026-12-13).
        if grep -q '^Theme=' "$PLYMOUTH_CONF"; then
            sed -i '0,/^Theme=/{/^Theme=/a ShowDelay=0\nDeviceTimeout=8\nUseSimpledrmNoLuks=0
}' "$PLYMOUTH_CONF"
        else
            printf 'ShowDelay=0\nDeviceTimeout=8\nUseSimpledrmNoLuks=0\n' >>"$PLYMOUTH_CONF"
        fi
        if [ "$(plymouth-set-default-theme)" != bugos ]; then
            # Rather a slightly blurry boot screen than none: take the three settings out again.
            echo "LET OP: with ShowDelay/DeviceTimeout/UseSimpledrmNoLuks plymouth-set-default-theme no longer said bugos; taken out again"
            sed -i -e '/^ShowDelay=/d' -e '/^DeviceTimeout=/d' -e '/^UseSimpledrmNoLuks=/d' "$PLYMOUTH_CONF"
            plymouth-set-default-theme bugos || true
        fi
    fi
fi
if [ -d "$PLYMOUTH_THEMAS/spinner" ]; then
    # Reserve: Fedora's bgrt (de standaard van Fedora, die Plymouth probeert als 'bugos' niet laadt) toont onderaan
    # het BugOS-logo in plaats van dat van Fedora.
    install -m0644 /usr/share/bugos/plymouth-watermark.png "$PLYMOUTH_THEMAS/spinner/watermark.png"
fi
# De initramfs opnieuw maken: daarin staat het opstartscherm (en het wachtwoordveld) dat je ziet vóór de schijf open
# is. plymouth-populate-initrd (via dracut) neemt het thema mee dat plymouth-set-default-theme hierboven koos.
if [ -d "$PLYMOUTH_THEMAS" ]; then
    # De map met de echte kernel (vmlinuz), niet zomaar de eerste: een kmod-pakket kan een map voor een andere kernel
    # maken zonder de kernel zelf (zie iso_live/src/build.sh).
    KERNEL="$(find /usr/lib/modules -mindepth 2 -maxdepth 2 -name vmlinuz -printf '%h\n' | xargs -rn1 basename | sort -V | tail -1)"
    # Does this not work, then the build stops: there is no other one (updates.sh), and without it BugOS does not start.
    dracut --no-hostonly --kver "$KERNEL" --reproducible --zstd --add ostree -f /tmp/initramfs-bugos.img
    install -m0600 /tmp/initramfs-bugos.img "/usr/lib/modules/$KERNEL/initramfs.img"
    rm -f /tmp/initramfs-bugos.img
fi

# 4b. Bekende KDE-programma's een simpele BugOS-naam geven in het startmenu.
#     hernoem <bestand> <Nederlandse naam> <Engelse naam>
hernoem() {
    local f="/usr/share/applications/$1"
    [ -f "$f" ] || return 0
    awk -v nl="$2" -v en="$3" '
        /^\[/ { hoofd = ($0 == "[Desktop Entry]") }
        hoofd && /^Name(\[[^]]*\])?=/ { if (!gedaan) { print "Name=" en; print "Name[nl]=" nl; gedaan = 1 }; next }
        { print }
    ' "$f" >"$f.nieuw" && mv "$f.nieuw" "$f"
}
hernoem org.kde.dolphin.desktop "Dolphin (voor gevorderden)" "Dolphin (advanced)"
hernoem systemsettings.desktop "Alle instellingen" "All settings"
hernoem org.kde.partitionmanager.desktop "Schijfbeheer (voor gevorderden)" "Disk management (advanced)"
hernoem org.kde.plasma-systemmonitor.desktop "Systeemmonitor (voor gevorderden)" "System Monitor (advanced)"
# Windows+E en Windows+I openen BugOS Bestanden en Instellingen (zoals in Windows), niet Dolphin en de
# KDE-instellingen: hun eigen sneltoetsen eraf (U322). Voor de KDE-instellingen (Windows+I en de toets "Tools") doet
# kde_sneltoetsen_uit hieronder dat, samen met alle andere toetsen van KDE-programma's.
sed -i 's/^X-KDE-Shortcuts=Meta+E$//' /usr/share/applications/org.kde.dolphin.desktop
# Print Screen en Windows+Shift+S openen het BugOS-Knipprogramma (bugos-knip), zoals in Windows. Spectacle blijft er
# als de motor die de foto maakt (stil, op de achtergrond), maar zonder die sneltoetsen en niet in het startmenu.
sed -i 's/^X-KDE-Shortcuts=Print,Meta+Shift+S$//; s/^X-KDE-Shortcuts=Meta+Shift+Print$//' \
    /usr/share/applications/org.kde.spectacle.desktop
# >>> sneltoetsen (getest door tools/test_sneltoetsen.py; de hele toetsenkaart staat in docs/PROGRAMMAS.md)
# Geen enkele Windows-toets opent nog een KDE-programma: een toets opent iets van BugOS, of hij doet niets (en gaat
# dan gewoon naar het programma waarin je werkt). De standaardtoetsen van een programma zijn de regels
# X-KDE-Shortcuts= in zijn .desktop-bestand ([Desktop Entry] en elke [Desktop Action]). kglobalaccel (in KWin) vindt
# ze op twee plekken (kglobalacceld 6.8.3, globalshortcutsregistry.cpp; nagekeken in de test-VM met een eigen,
# virtuele KWin, 2026-11-30):
#   a. /usr/share/kglobalaccel/*.desktop: een eigen bestand van het pakket, of een koppeling naar
#      /usr/share/applications. Een bestand met NoDisplay=true slaat hij hier over;
#   b. ELKE app in /usr/share/applications met X-KDE-Shortcuts (detectAppsWithShortcuts), ook een verborgen app.
# Daarom gaan de toetsen uit allebei: alleen het bestand in /usr/share/kglobalaccel weghalen was niet genoeg (in de VM
# hielden het emojivenster en de Systeemmonitor zo hun toets).
#  1. KDE-programma's waar BugOS een eigen app of eigen toets voor heeft: ALLE eigen sneltoetsen eraf. De twee
#     sed-regels hierboven halen alleen de toetsen weg die BugOS zelf gebruikt (Win+E, Print, Win+Shift+S,
#     Win+Shift+Print). Spectacle had er nog zes (nagekeken in spectacle 6.8.3 van Kinoite 44): Shift+Print (heel
#     scherm), Win+Print (actief venster), Win+Ctrl+Print, en opnemen met Win+R en Win+Shift+R (stuk), Win+Alt+R
#     (scherm) en Win+Ctrl+R (venster). Win+R is in Windows 'Uitvoeren': in BugOS opent die het startmenu met het
#     zoekveld (bugos-panel, stap 8). De KDE-instellingen hielden Win+I en de toets "Tools" (de instellingentoets op
#     sommige toetsenborden): die opende KDE's Systeeminstellingen. Verder:
#       - org.kde.plasma.emojier: KDE's emojivenster op Win+. (en Win+Ctrl+Alt+Shift+Spatie);
#       - org.kde.krunner: KDE's opdrachtbalk op Alt+Spatie, Alt+F2, de zoektoets en Alt+Shift+F2 (zoeken doe je in het
#         startmenu: de Windows-toets, of Win+R en Win+S);
#       - org.kde.plasma-systemmonitor: KDE's Systeemmonitor op Win+Esc (BugOS Taakbeheer: Ctrl+Shift+Esc).
#       - org.kde.konsole: Ctrl+Alt+T opens the BugOS Terminal (bugos-terminal), not Konsole. Konsole has a real copy
#         in /usr/share/kglobalaccel too (Plasma 6.8.3), so its key goes from both places.
#     Alles in één keer weghalen werkt ook als KDE de toetsen in een nieuwe versie verandert (de sed-regels hierboven
#     kijken naar precies één regel). De programma's zelf blijven en werken (plasma-desktop en plasma-workspace kunnen
#     niet weg); Spectacle blijft de stille motor van het Knipprogramma (bugos_knip.py). Een eigen kopie in
#     /usr/share/kglobalaccel (een andere Fedora) gaat ook schoon; een koppeling niet aanraken: sed -i zou er een los
#     bestand van maken (en het doel in /usr/share/applications is dan al schoon).
#  2. De eigen sneltoetsbestanden van het emojivenster, KRunner en de Systeemmonitor in /usr/share/kglobalaccel (echte
#     bestanden van het pakket, die alleen voor de sneltoets bestaan): weg. rm -f: geen fout als een nieuwe KDE ze
#     niet meer heeft.
#  Bestaande gebruikers merken het bij de volgende keer inloggen (KWin leest de mappen bij het starten). Alleen wie zelf
#  in KDE een andere toets koos, houdt die (dat staat in zijn eigen ~/.config/kglobalshortcutsrc).
#  Bewust NIET: het schermkeuzevenster (Win+P, net als in Windows),
#  de schermlezer Orca (Win+Alt+S) en het touchpad aan/uit. Wat KWin en Plasma zelf op toetsen zetten (Ctrl+F1 tot F4,
#  Win+pijl omhoog/omlaag, ...) staat niet in .desktop-bestanden: dat regelt bugos-panel stap 8 bij het inloggen.
#  $1 = de map met .desktop-bestanden, $2 = de kglobalaccel-map (de test geeft tijdelijke mappen mee). Breekt de bouw
#  nooit (set -e): elke stap staat in een if, en de functie eindigt met return 0.
kde_sneltoetsen_uit() {
    local apps="$1" kga="$2" f
    for f in org.kde.plasma.emojier.desktop org.kde.krunner.desktop org.kde.plasma-systemmonitor.desktop; do
        rm -f "$kga/$f"
    done
    for f in org.kde.spectacle.desktop org.kde.dolphin.desktop systemsettings.desktop org.kde.konsole.desktop \
        org.kde.plasma.emojier.desktop org.kde.krunner.desktop org.kde.plasma-systemmonitor.desktop; do
        if [ -f "$apps/$f" ]; then
            sed -i '/^X-KDE-Shortcuts=/d' "$apps/$f"
        fi
        if [ -f "$kga/$f" ] && [ ! -L "$kga/$f" ]; then
            sed -i '/^X-KDE-Shortcuts=/d' "$kga/$f"
        fi
    done
    return 0
}
# <<< sneltoetsen
kde_sneltoetsen_uit /usr/share/applications /usr/share/kglobalaccel
# De BugOS-apps ook in /usr/share/kglobalaccel (als koppeling), zodat KDE hun sneltoets zeker vindt. Zonder die
# koppeling deden Ctrl+Shift+Esc (Taakbeheer), Windows+E (Bestanden) en Windows+I (Instellingen) niets: een oudere KDE
# las alleen deze map. KWin 6.8 vindt ze ook in /usr/share/applications (zie kde_sneltoetsen_uit), en telt elke app
# dan maar één keer (op naam). The calculator key on a keyboard opens the Calculator, Ctrl+Alt+T the Terminal and
# Windows+period the emoji.
mkdir -p /usr/share/kglobalaccel
for app in bugos-task-manager bugos-files bugos-settings bugos-knip bugos-rekenmachine bugos-terminal bugos-tekens; do
    ln -sf "../applications/$app.desktop" "/usr/share/kglobalaccel/$app.desktop"
done

# 4c. Het startmenu rustig houden (de Bugie-test): hulpjes voor gevorderden en
#     losse onderdelen van Wine (Kladblok, Regedit, Mijnenveger...) verbergen.
#     Ze werken gewoon; een .exe openen gaat via bugos-exe. NoDisplay verandert
#     niets aan wat een bestand opent.
verberg() {
    local f="/usr/share/applications/$1"
    [ -f "$f" ] || return 0
    if grep -q '^NoDisplay=' "$f"; then
        sed -i 's/^NoDisplay=.*/NoDisplay=true/' "$f"
    else
        sed -i '0,/^\[Desktop Entry\]/s//[Desktop Entry]\nNoDisplay=true/' "$f"
    fi
}
for f in /usr/share/applications/wine-*.desktop; do
    [ -e "$f" ] && verberg "$(basename "$f")"
done
# "KDE System Settings" is dezelfde als "All settings" (systemsettings.desktop).
for app in kdesystemsettings.desktop htop.desktop nvtop.desktop org.kde.kdebugsettings.desktop \
    org.kde.drkonqi.coredump.gui.desktop org.kde.kjournaldbrowser.desktop; do
    verberg "$app"
done
# Een echt BugOS-gevoel: de KDE-programma's waar BugOS een eigen app (of knop) voor heeft, staan niet in het
# startmenu. Ze blijven geïnstalleerd en werken gewoon. Samen met de pakketten store en tools opent BugOS er geen
# meer zelf: the KDE settings are now a tab of BugOS Settings (section 4d2 below). Bestanden laat zelf zien
# wat de meeste ruimte inneemt (dus geen Filelight) en opent geen Dolphin of Schijfbeheer meer (pakket tools).
# Discover: de Winkel doet alle apps zelf (pakket store, dat Discover ook uit het beeld haalt). Zolang de basis
# Discover nog meebrengt, blijft hij hier verborgen; is hij weg, dan doet verberg niets (het bestand ontbreekt).
# Geen "Meer apps"-naam meer: niets in BugOS wijst nog naar Discover. (Van de vijf Discover-bestanden in Kinoite 44
# heeft alleen org.kde.discover.desktop geen NoDisplay=true; daar staat NoDisplay=false, dat verberg omzet.)
for app in org.kde.discover.desktop org.kde.dolphin.desktop systemsettings.desktop org.kde.filelight.desktop \
    org.kde.partitionmanager.desktop org.kde.plasma-systemmonitor.desktop org.kde.kinfocenter.desktop \
    org.kde.kwalletmanager.desktop org.kde.kwalletmanager5.desktop org.kde.kmenuedit.desktop \
    org.kde.kdeconnect.app.desktop org.kde.kdeconnect.sms.desktop org.kde.kdeconnect_open.desktop \
    org.kde.kdeconnect-settings.desktop org.kde.kdeconnect.nonplasma.desktop org.kde.plasma.emojier.desktop \
    winetricks.desktop org.kde.khelpcenter.desktop org.kde.plasma-welcome.desktop \
    org.freedesktop.MalcontentControl.desktop; do
    verberg "$app"
done
# Gezien in "Alle apps" op een verse installatie (2026-11-10): hulpjes die met een ander pakket meekomen en waar
# Bugie niets mee kan. Ze werken gewoon, maar staan niet in het startmenu: de DOS-emulator van Wine, de firewall
# (staat goed; instellen kan via de geavanceerde instellingen), KDE's zoekvenster (Bestanden zoekt zelf), scherm
# delen via VNC, en het hulpprogramma van de vensterstijl.
for app in org.dosbox-staging.dosbox-staging.desktop firewall-config.desktop org.kde.kfind.desktop     org.kde.krfb.desktop org.kde.krfb.virtualmonitor.desktop kvantummanager.desktop; do
    verberg "$app"
done
# Spectacle: vervangen door het Knipprogramma (bugos-knip), dat Spectacle zelf als motor gebruikt.
verberg org.kde.spectacle.desktop
# 'Teksteditor' is die van BugOS zelf (bugos-teksteditor, zoals Kladblok). KWrite blijft geïnstalleerd als reserve
# (een .txt kan er nog mee openen), maar staat niet in het startmenu: anders had je twee Teksteditors. Kate is een
# editor voor programmeurs, met LSP, projecten, git en sessies: de Teksteditor kan nu zelf coderen (kleuren, regelnummers,
# een map openen), dus ook Kate blijft alleen als reserve, verborgen. Code opent in de Teksteditor (kde-mimeapps.list).
verberg org.kde.kwrite.desktop
verberg org.kde.kate.desktop
# 'Terminal' is die van BugOS zelf (bugos-terminal, zoals Windows Terminal). Konsole blijft geïnstalleerd als reserve
# (en voor wie hem zelf terugzet), maar staat niet in het startmenu: anders had je twee Terminals.
verberg org.kde.konsole.desktop
# 'Speciale tekens' is die van BugOS zelf (bugos-tekens, zoals Tekenoverzicht en het emojivenster van Windows).
# KCharSelect blijft als reserve, verborgen; KDE's emojikiezer staat al hierboven bij de verborgen hulpjes.
verberg org.kde.kcharselect.desktop

# 4d. Eigen pictogramnamen voor KDE-programma's waarvan de standaardnaam ook in
#     KDE Instellingen gebruikt wordt (daar is het een lijnicoon, hier een app-tegel).
icoon() {
    local f="/usr/share/applications/$1"
    [ -f "$f" ] && sed -i "0,/^Icon=.*/s//Icon=$2/" "$f"
    return 0
}
icoon systemsettings.desktop systemsettings
icoon org.kde.kinfocenter.desktop org.kde.kinfocenter
icoon org.kde.kwalletmanager.desktop org.kde.kwalletmanager

# 4d2. KDE System Settings becomes BugOS Settings. KDE's app moves to /usr/libexec/kde-systemsettings and
#      /usr/bin/systemsettings points to /usr/libexec/bugos-systemsettings. Whatever opens "systemsettings" (the
#      desktop's "Configure display settings...", a KDE app, the hidden "All settings" entry) then opens BugOS
#      Settings: the BugOS page for that module, or the Advanced tab with every KDE module in plain groups. A module
#      BugOS has no page for opens on its own with kcmshell6, never the big KDE app. Only once (a second run of this
#      script finds the link already there).
if [ -x /usr/libexec/bugos-systemsettings ] && [ -f /usr/bin/systemsettings ] && [ ! -L /usr/bin/systemsettings ]; then
    mv /usr/bin/systemsettings /usr/libexec/kde-systemsettings
    ln -s /usr/libexec/bugos-systemsettings /usr/bin/systemsettings
fi

# (4e and 4f are gone: 'Open', 'Save as', Print and the password window are set up by files in system_files: see
#  /etc/xdg-desktop-portal/kde-portals.conf and plasma-polkit-agent.service.d/50-bugos-wachtwoord.conf.)

# 4g. Het inlogscherm (SDDM met het BugOS-thema, de standaard; build.sh): inloggen zet de teller van het vangnet op nul
#     (bugos-inlogscherm: start SDDM drie keer zonder dat iemand inlogt, dan terug naar Plasma Login). Via pam_exec in
#     de sessie van SDDM (gewoon en automatisch inloggen), 'optional': lukt het niet, dan logt je toch gewoon in. Staat
#     het PAM-bestand alleen in /usr/lib/pam.d, dan een kopie in /etc/pam.d (die gaat voor).
for pam_naam in sddm sddm-autologin; do
    pam_bestand="/etc/pam.d/$pam_naam"
    if [ ! -f "$pam_bestand" ] && [ -f "/usr/lib/pam.d/$pam_naam" ]; then
        cp "/usr/lib/pam.d/$pam_naam" "$pam_bestand"
    fi
    if [ -f "$pam_bestand" ] && ! grep -q 'bugos-inlogscherm gelukt' "$pam_bestand"; then
        printf 'session    optional     pam_exec.so quiet /usr/bin/bugos-inlogscherm gelukt\n' >>"$pam_bestand"
    fi
done

# 4h. Family (Settings > Account and privacy > Family): children may sign in only in their allowed hours and not after
#     today's screen time is used up. pam_time reads BugOS's own file (conffile=), which bugos-family-root rewrites
#     every minute from the policy; with no child accounts it has no rules and everyone signs in as before. In the
#     account stack of the sign-in screens (SDDM, Plasma Login, with and without automatic sign-in) and the text console.
#     A copy in /etc/pam.d when the file is only in /usr/lib/pam.d (as in 4g). Only an explicit time refusal denies: a
#     missing or unreadable file (or any other pam_time error) is ignored, so it can never lock everyone out.
#     pam_time refuses without a word, so the line after it (pam_echo) says why; everyone else skips that line (=1).
#     SDDM's automatic sign-in after its start is a switch to or from Console mode: when that one is refused, the next
#     line takes it back, or SDDM would sign the child in when anyone signs out inside the hours (=2 skips both).
for pam_naam in sddm sddm-autologin plasmalogin plasmalogin-autologin login; do
    pam_bestand="/etc/pam.d/$pam_naam"
    if [ ! -f "$pam_bestand" ] && [ -f "/usr/lib/pam.d/$pam_naam" ]; then
        cp "/usr/lib/pam.d/$pam_naam" "$pam_bestand"
    fi
    if [ -f "$pam_bestand" ] && ! grep -q 'bugos-family-time.conf' "$pam_bestand"; then
        skip=1
        if [ "$pam_naam" = sddm-autologin ]; then skip=2; fi
        {
            printf 'account    [success=%s perm_denied=bad default=%s]    pam_time.so conffile=/etc/security/bugos-family-time.conf\n' "$skip" "$skip"
            printf 'account    optional    pam_echo.so file=/etc/security/bugos-family-refused.txt\n'
            if [ "$skip" = 2 ]; then
                printf 'account    optional    pam_exec.so quiet /usr/libexec/bugos-console-root autologin-refused\n'
            fi
        } >>"$pam_bestand"
    fi
done
