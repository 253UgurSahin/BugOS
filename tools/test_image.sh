#!/usr/bin/bash
# shellcheck disable=SC2016,SC2034  # klopt() voert de controle zelf uit (eval): de $ zijn bedoeld
# Test van het gebouwde BugOS-beeld: draait IN het beeld (niet op je eigen computer).
# Kijkt of de bouw (build.sh, system.sh, style.sh) alles goed heeft neergezet: naam, rechten,
# app-pictogrammen, diensten, instellingen, en of elk BugOS-programma en menu echt laadt
# met de Qt, KDE en Python van Fedora zelf.
#
# Gebruik:  podman run --rm -v "$PWD:/repo:ro" <beeld> bash /repo/tools/test_image.sh
set -u
fouten=0
ok() { echo "OK    $1"; }
fout() { echo "FOUT  $1"; fouten=$((fouten + 1)); }
klopt() { if eval "$1"; then ok "$2"; else fout "$2"; fi; }
REPO="${REPO:-/repo}"

# 1. BugOS is een eigen systeem (system.sh)
# shellcheck source=/dev/null
. /usr/lib/os-release
klopt '[ "$ID" = bugos ] && [ "$NAME" = BugOS ] && [[ "$ID_LIKE" == *fedora* ]]' "os-release: ID=bugos, NAME=BugOS, lijkt op fedora ($PRETTY_NAME)"
klopt '[ -n "${VARIANT_ID:-}" ] && [ -n "${VERSION_ID:-}" ]' "os-release: VARIANT_ID=${VARIANT_ID:-} en VERSION_ID=${VERSION_ID:-} gezet"
klopt '[ -s /usr/share/icons/hicolor/scalable/apps/bugos-logo.svg ] && [ -s /usr/share/pixmaps/bugos-logo.svg ]' "logo: bugos-logo staat in hicolor en pixmaps"
klopt 'grep -q "\"image-name\"" /usr/share/ublue-os/image-info.json' "image-info.json: geschreven"

# 1b. Elk bestand uit system_files staat er precies zo in (build.sh, stap 1). Een lokale bouw liet ooit bestanden die
#     al in de fundering stonden half staan: de oude inhoud met nul-bytes erachter. Alleen bestanden die de bouw
#     daarna niet zelf nog aanpast (AANGEPAST: de vooraf vertaalde Python-bestanden).
AANGEPAST='^usr/lib/bugos/python/__pycache__/'
anders=""
if [ -d "$REPO/system_files" ]; then
    while IFS= read -r -d '' f; do
        rel="${f#"$REPO"/system_files/}"
        [[ "$rel" =~ $AANGEPAST ]] && continue
        cmp -s "$f" "/$rel" || anders="$anders /$rel"
    done < <(find "$REPO/system_files" -type f -print0)
fi
klopt '[ -z "$anders" ]' "bestanden: alles uit system_files staat er ongeschonden in${anders:0:300}"

# 1c. Ook wat de bouw zelf schrijft (cat >, printf >, kwriteconfig6) moet heel zijn. In een lokale bouw met
#     fuse-overlayfs bleef van bestanden die al in de fundering stonden alleen de oude inhoud over, aangevuld met
#     nul-bytes tot de nieuwe lengte (/usr/lib/plasmalogin/defaults.conf: inlogscherm met de achtergrond van KDE;
#     /etc/xdg/kcm-about-distrorc: 'Over deze computer'). Zo'n tekstbestand eindigt op nul-bytes: dat mag nergens
#     in /etc of in de mappen waar de bouw schrijft. (/etc/selinux heeft echte binaire bestanden met nullen.)
kapot="$(python3 - <<'EOF'
import os
plekken = ["/etc", "/usr/lib/plasmalogin", "/usr/share/kde-settings", "/usr/share/plasma/look-and-feel",
           "/usr/share/plasma/shells", "/usr/share/sddm", "/usr/share/bugos"]
kapot = []
for plek in plekken:
    for map_, mappen, bestanden in os.walk(plek):
        mappen[:] = [m for m in mappen if os.path.join(map_, m) != "/etc/selinux"]
        for b in bestanden:
            p = os.path.join(map_, b)
            try:
                if os.path.islink(p) or not 0 < os.path.getsize(p) < 2_000_000:
                    continue
                with open(p, "rb") as h:
                    data = h.read()
            except OSError:
                continue
            # Tekst (geen nul-byte in het begin) met nul-bytes aan het eind: de oude inhoud, opgevuld.
            romp = data.rstrip(b"\0")
            if romp != data and romp and b"\0" not in romp:
                kapot.append(p)
print(" ".join(kapot[:10]))
EOF
)"
klopt '[ -z "$kapot" ]' "bestanden: geen tekstbestand dat eindigt op nul-bytes (half geschreven) ${kapot}"

# 2. Rechten (build.sh): programma's uitvoerbaar, de rest niet, geen wereld-schrijfbare bestanden
slecht="$(find /usr/bin -maxdepth 1 -name 'bugos-*' ! -perm 0755 | head -5)"
klopt '[ -z "$slecht" ]' "rechten: elk /usr/bin/bugos-* is 0755 ${slecht}"
# Ook de hulpjes in /usr/libexec: pkexec start die na je wachtwoord. Was er één 0644 (bugos-android-root), dan
# leek 'Android klaarzetten' op een fout wachtwoord.
slecht="$(find /usr/libexec -maxdepth 1 -name 'bugos-*' ! -perm 0755 | head -5)"
klopt '[ -z "$slecht" ]' "rechten: elk /usr/libexec/bugos-* is 0755 ${slecht}"
# Elk programma dat een BugOS-polkitregel aan pkexec belooft (exec.path), moet er zijn en uitvoerbaar zijn.
slecht=""
for pad in $(grep -ho 'policykit.exec.path">[^<]*' /usr/share/polkit-1/actions/org.bugos.*.policy 2>/dev/null | cut -d'>' -f2); do
    [ -x "$pad" ] || slecht="$slecht $pad"
done
klopt '[ -z "$slecht" ]' "rechten: elk pkexec-programma uit org.bugos.*.policy is uitvoerbaar${slecht}"
slecht="$(find /usr/lib/bugos /usr/share/bugos /usr/lib/systemd/system/bugos-* /usr/lib/systemd/user/bugos-* -perm -o+w 2>/dev/null | head -5)"
klopt '[ -z "$slecht" ]' "rechten: niets van BugOS is door iedereen te veranderen ${slecht}"

# Kernel: een map in /usr/lib/modules met de echte kernel (vmlinuz). Een map zonder vmlinuz bevat modules van een
# pakket voor een andere kernel: die laden nooit, en de ISO-bouw koos zo'n map eens als 'de kernel' (2026-11-27).
# Voorlopig een waarschuwing met het pakket erbij, zodat duidelijk is waar het vandaan komt.
kernels="$(find /usr/lib/modules -mindepth 2 -maxdepth 2 -name vmlinuz -printf '%h\n' | xargs -rn1 basename | tr '\n' ' ')"
klopt '[ -n "$kernels" ]' "kernel: er staat een kernel in het beeld ($kernels)"
for m in /usr/lib/modules/*/; do
    [ -e "${m}vmlinuz" ] && continue
    ko="$(find "$m" -name '*.ko*' 2>/dev/null | head -5)"
    van="$( { [ -n "$ko" ] && xargs -r rpm -qf <<<"$ko"; } 2>/dev/null | sort -u | tr '\n' ' ')"
    echo "LET OP kernel: $(basename "$m") heeft geen vmlinuz; $(find "$m" -name '*.ko*' | wc -l) modules, van: ${van:-?}"
done

# 3. App-starters en hun pictogrammen
for d in /usr/share/applications/bugos-*.desktop; do
    uit="$(desktop-file-validate "$d" 2>&1 | grep -v -i 'hint:' || true)"
    klopt '[ -z "$uit" ]' "starter: $(basename "$d") is geldig ${uit:+($uit)}"
    icoon="$(sed -n 's/^Icon=//p' "$d" | head -1)"
    gevonden="$(find /usr/share/icons/BugOS /usr/share/icons/hicolor -name "$icoon.svg" -o -name "$icoon.png" 2>/dev/null | head -1)"
    klopt '[ -n "$gevonden" ]' "pictogram: $icoon (uit $(basename "$d")) bestaat"
done

# 4. Diensten en updates (build.sh stap 6 en 7)
for u in bugos-first-boot.service rpm-ostreed-automatic.timer bugos-update-apps.timer; do
    klopt '[ "$(systemctl is-enabled "$u" 2>/dev/null)" = enabled ]' "dienst: $u staat aan"
done
klopt '[ ! -e /usr/lib/systemd/user/flatpak-user-update.timer ] || [ "$(systemctl --global is-enabled flatpak-user-update.timer 2>/dev/null)" != masked ]' \
    "dienst: flatpak-user-update.timer (apps per gebruiker) staat standaard aan, zoals 'Updates vanzelf' (U117)"
# U087: alleen BugOS werkt de apps bij (anders gaat het door, ook als je 'Updates zelf doen' kiest).
for u in flatpak-system-update.timer uupd.timer rpm-ostree-countme.timer; do
    [ -e "/usr/lib/systemd/system/$u" ] || continue
    klopt '[ "$(systemctl is-enabled "$u" 2>/dev/null)" = masked ]' "dienst: $u van de basis staat uit (masked)"
done
klopt '[ "$(systemctl --global is-enabled bugos-updatecheck.timer 2>/dev/null)" = enabled ]' "dienst: bugos-updatecheck.timer staat aan voor elke gebruiker"
# Het inlogscherm: het BugOS-inlogscherm (SDDM met het thema 'bugos') is de standaard, Plasma Login de reserve
# (bugos-inlogscherm, docs/STANDALONE.md).
if [ -x /usr/bin/sddm ]; then
    klopt '[ -f /usr/share/sddm/themes/bugos/Main.qml ] && [ -f /usr/lib/sddm/sddm.conf.d/50-bugos.conf ] && command -v sddm-greeter-qt6 >/dev/null' \
        "inlogscherm: SDDM met het BugOS-thema en de Qt 6-versie van het inlogscherm staan klaar"
    klopt '[ "$(readlink /etc/systemd/system/display-manager.service)" = /usr/lib/systemd/system/sddm.service ]' \
        "inlogscherm: het BugOS-inlogscherm (SDDM) is de standaard"
    klopt 'systemctl cat sddm.service 2>/dev/null | grep -qx "ExecStartPre=/usr/bin/bugos-inlogscherm controle" && [ -x /usr/bin/bugos-inlogscherm ] && [ -f /usr/lib/systemd/system/bugos-inlogscherm-terug.service ]' \
        "inlogscherm: de vangnetten zitten aan SDDM vast"
    klopt 'grep -q "bugos-inlogscherm gelukt" /etc/pam.d/sddm && /usr/bin/bugos-inlogscherm status >/dev/null' \
        "inlogscherm: inloggen zet de teller van het vangnet op nul (PAM)"
    klopt '[ -f /usr/lib/systemd/system/plasmalogin.service ]' "inlogscherm: Plasma Login staat erin als reserve"
    # Het thema gebruikt QtQuick.Shapes (de pictogrammen) en QtQuick.Effects (de vervaagde achtergrond, de ronde foto).
    klopt 'ls /usr/lib*/qt6/qml/QtQuick/Shapes/qmldir /usr/lib*/qt6/qml/QtQuick/Effects/qmldir >/dev/null 2>&1' \
        "inlogscherm: de Qt-onderdelen voor de pictogrammen en de vervaagde achtergrond staan erin"
elif [ -f /usr/lib/systemd/system/plasmalogin.service ]; then
    klopt '[ "$(readlink /etc/systemd/system/display-manager.service)" = /usr/lib/systemd/system/plasmalogin.service ]' \
        "inlogscherm: zonder SDDM blijft Plasma Login de standaard"
fi
klopt '[ -f /usr/share/plasma/shells/org.bugos.schil/contents/lockscreen/LockScreen.qml ]' "vergrendelscherm: het BugOS-pakket staat erin"
# The lock screen uses QtQuick.Shapes (icons) and QtQuick.Effects (blurred wallpaper, round picture).
klopt 'ls /usr/lib*/qt6/qml/QtQuick/Shapes/qmldir /usr/lib*/qt6/qml/QtQuick/Effects/qmldir >/dev/null 2>&1' \
    "lock screen: the Qt modules for its icons and blurred wallpaper are installed"
# Title bars: BugOS's own (Aurorae theme) when the plugin is there; otherwise Breeze stays (never the broken fallback).
klopt '[ -f /usr/share/aurorae/themes/BugOS/BugOSrc ] && [ -f /usr/share/aurorae/themes/BugOSDark/BugOSDarkrc ] &&
    [ -f /usr/share/aurorae/themes/BugOS/close.svg ] && [ -f /usr/share/aurorae/themes/BugOSDark/decoration.svg ]' \
    "title bar: the BugOS title bars (light and dark) are installed"
if ls /usr/lib*/qt6/plugins/org.kde.kdecoration3/org.kde.kwin.aurorae.so >/dev/null 2>&1; then
    klopt '[ "$(kreadconfig6 --file /etc/xdg/kwinrc --group org.kde.kdecoration2 --key library)" = org.kde.kwin.aurorae ] &&
        [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group org.kde.kdecoration2 --key theme)" = __aurorae__svg__BugOS ]' \
        "title bar: KWin uses the BugOS title bar"
    klopt 'ls /usr/lib*/qt6/qml/org/kde/kwin/decoration/qmldir >/dev/null 2>&1 && [ -f /usr/share/kwin/aurorae/aurorae.qml ]' \
        "title bar: the Aurorae parts it needs (decoration QML) are installed"
else
    klopt '[ "$(kreadconfig6 --file /etc/xdg/kwinrc --group org.kde.kdecoration2 --key library)" = org.kde.breeze ]' \
        "title bar: without Aurorae KWin keeps Breeze"
fi
# Alt+Tab: the BugOS window switcher.
klopt '[ -f /usr/share/kwin-wayland/tabbox/bugos/contents/ui/main.qml ] &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group TabBox --key LayoutName)" = bugos ]' \
    "Alt+Tab: KWin uses the BugOS window switcher"
# The overview: BugOS's own instead of KDE's.
klopt '[ -f /usr/share/kwin-wayland/effects/bugos_overview/contents/ui/main.qml ] &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group Plugins --key overviewEnabled)" = false ] &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group Plugins --key bugos_overviewEnabled)" = true ]' \
    "overview: KWin uses the BugOS overview, KDE's is off"
# KDE System Settings: 'systemsettings' opens BugOS Settings; KDE's app is kept aside, modules open with kcmshell6.
klopt '[ "$(readlink -f /usr/bin/systemsettings)" = /usr/libexec/bugos-systemsettings ] &&
    [ -x /usr/libexec/bugos-systemsettings ] && [ -x /usr/libexec/kde-systemsettings ]' \
    "settings: systemsettings opens BugOS Settings, KDE's app is at /usr/libexec/kde-systemsettings"
klopt 'command -v kcmshell6 >/dev/null' \
    "settings: kcmshell6 is there to open one KDE module on its own"
# Fase 4: de gewone sessie heet 'BugOS' (het nieuwe bureaublad), met 'BugOS klassiek (Plasma)' ernaast.
if [ -f /usr/share/wayland-sessions/plasma.desktop ]; then
    klopt 'grep -qx "Name=BugOS" /usr/share/wayland-sessions/plasma.desktop && [ -f /usr/share/wayland-sessions/bugos-klassiek.desktop ]' \
        "inlogscherm: de sessies 'BugOS' en 'BugOS klassiek (Plasma)'"
fi
klopt '[ -x /usr/bin/bugos-shell ] && [ "$(/usr/bin/bugos-schil kies)" = nieuw ]' "het nieuwe bureaublad is de standaard (bugos-shell is gebouwd)"
klopt 'grep -qx "UPDATES=auto" /etc/bugos/updates.conf' "updates: standaard automatisch"
klopt 'grep -q "^AutomaticUpdatePolicy=stage" /etc/rpm-ostreed.conf' "updates: rpm-ostree zet updates klaar (stage)"
# IPv6, connect, not running: meldingen van de bouwcontainer zelf, geen fouten in de diensten.
uit="$(systemd-analyze verify /usr/lib/systemd/system/bugos-*.service /usr/lib/systemd/system/bugos-*.timer 2>&1 | grep -v -E 'Failed to (connect|open)|Cannot|not running|IPv6' || true)"
klopt '[ -z "$uit" ]' "diensten: systemd-analyze verify vindt geen fouten ${uit:+($uit)}"
# systemd-remount-fs mislukte na elke start (composefs-wortel); onze aanvulling laat die ene mislukking niet als fout
# tellen. Het programma moet op de plek staan die de aanvulling noemt, anders start de dienst helemaal niet meer.
klopt 'grep -qx "ExecStart=-/usr/lib/systemd/systemd-remount-fs" /usr/lib/systemd/system/systemd-remount-fs.service.d/50-bugos-composefs.conf && [ -x /usr/lib/systemd/systemd-remount-fs ] && grep -q "^enabled *= *yes" /usr/lib/ostree/prepare-root.conf' \
    "dienst: systemd-remount-fs telt het niet-opnieuw-koppelen van de composefs-wortel niet als fout"
for p in /usr/share/polkit-1/actions/org.bugos.*.policy; do
    klopt 'python3 -c "import sys, xml.etree.ElementTree as E; E.parse(sys.argv[1])" "$p"' "polkit: $(basename "$p") is geldige XML"
done

# 5. De BugOS-stijl voor nieuwe gebruikers (style.sh)
klopt 'grep -q "LookAndFeelPackage=org.bugos.desktop" /etc/xdg/kdeglobals' "stijl: look-and-feel org.bugos.desktop"
klopt 'grep -A3 "^\[Icons\]" /etc/xdg/kdeglobals | grep -q "Theme=BugOS"' "stijl: pictogramthema BugOS"
klopt 'grep -q "widgetStyle=kvantum" /etc/xdg/kdeglobals && [ -d /usr/share/Kvantum/BugOS ] && [ -d /usr/share/Kvantum/BugOSDark ] && grep -q "^theme=BugOS$" /etc/xdg/Kvantum/kvantum.kvconfig' "stijl: Kvantum met BugOS licht en donker"
klopt '[ -f /usr/share/color-schemes/BugOSLight.colors ] && [ -f /usr/share/color-schemes/BugOSDark.colors ]' "stijl: kleurschema's licht en donker"
klopt '[ -f /usr/share/bugos/wine/licht.reg ] && [ -f /usr/share/bugos/wine/donker.reg ]' "Windows-programma's: licht.reg en donker.reg"
# D-03: de 32-bits ntdll.dll van wine-wow64 krijgt het SELinux-label waarmee Wine hem mag aanpassen (execmod), en
# wine-mono heeft precies de versie die deze Wine zoekt (anders vraagt Wine bij de eerste keer om Mono te downloaden).
NTDLL=/usr/lib64/wine-wow64/wine/i386-windows/ntdll.dll
klopt '[ ! -e "$NTDLL" ] || matchpathcon "$NTDLL" | grep -q textrel_shlib_t' "Windows-programma's: 32-bits ntdll.dll heeft textrel_shlib_t (D-03)"
klopt 'v="$(rpm -q --qf "%{VERSION}" wine-mono)" && [ -d "/usr/share/wine/mono/wine-mono-$v" ] && strings -el /usr/lib64/wine-wow64/wine/x86_64-windows/appwiz.cpl | grep -q "wine-mono-$v"' \
    "Windows-programma's: wine-mono hoort bij deze Wine (geen Mono-download bij de eerste keer) (D-05)"
klopt '[ -f /usr/share/plasma/shells/org.kde.plasma.desktop/contents/logout/bugos-aftellen.js ] && [ -f /usr/share/plasma/look-and-feel/org.bugos.desktop/contents/logout/bugos-aftellen.js ]' "uitzetscherm: bugos-aftellen.js staat naast Logout.qml (U088)"
klopt 'fc-list | grep -q "Inter" && fc-list | grep -q "JetBrains Mono"' "letters: Inter en JetBrains Mono geïnstalleerd"
# Taakbalk en bureaublad zonder KDE-bewerkregels (pakket shell).
MAP=/usr/share/plasma/plasmoids/org.kde.desktopcontainment/contents/ui
klopt 'grep -q "plasma/allow_configure_when_locked=false" /etc/xdg/kdeglobals && ! grep -q "unlockedDesktop" /etc/xdg/kdeglobals' "slot: kiosk-sleutel allow_configure_when_locked, niet unlockedDesktop"
klopt 'grep -q BugosBureaubladActies.qml "$MAP/FolderViewLayer.qml" && [ -f "$MAP/BugosBureaubladActies.qml" ]' "bureaubladmenu: BugOS-regels in de mapweergave van KDE"
klopt '! grep -q "Ctrl+Shift+D" "$MAP/main.qml"' "bureaubladmenu: geen Ctrl+Shift+D (KDE's achtergrondvenster)"
klopt 'grep -q "edit mode=false" /etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc && grep -q "RightButton;NoModifier=org.kde.contextmenu" /etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc' "nieuwe gebruikers: bureaubladmenu zonder KDE-regels"
klopt '( for p in kactivitymanagerd_fileitem_linking_plugin tagsfileitemaction kdeconnectfileitemaction plasmavaultfileitemaction kio-admin; do [ -f /usr/lib64/qt6/plugins/kf6/kfileitemaction/$p.so ] && grep -qx "$p=false" /etc/xdg/kservicemenurc || exit 1; done )' "bestandsmenu: geen Activiteiten, tags, KDE Connect, kluis en Openen als beheerder (de plug-ins bestaan en staan uit)"
klopt '[ ! -e /usr/share/kio/servicemenus/filelight.desktop ]' "bestandsmenu: geen 'Gebruiksstatistieken van schijven bekijken' (Filelight) op mappen"
# Discover en Filelight niet in het startmenu (style.sh, 4c): weg uit het beeld (Discover: pakket store) of verborgen.
# Werkt met en zonder Discover in het beeld. 5b hieronder ziet alleen namen met "Discover" erin, Filelight niet.
klopt '[ ! -f /usr/share/applications/org.kde.discover.desktop ] || grep -qx "NoDisplay=true" /usr/share/applications/org.kde.discover.desktop' "startmenu: geen KDE Discover (weg uit het beeld, of verborgen)"
klopt '[ ! -f /usr/share/applications/org.kde.filelight.desktop ] || grep -qx "NoDisplay=true" /usr/share/applications/org.kde.filelight.desktop' "startmenu: geen Filelight (Bestanden laat zelf zien wat de meeste ruimte inneemt)"
# Firefox is een Flatpak (te verwijderen in de Winkel); het pakket van de basis moet echt weg, anders twee Firefoxen.
klopt '! rpm -q firefox >/dev/null 2>&1' "Firefox: geen pakket in het beeld (Firefox komt als Flatpak)"

klopt '! grep -qE "^(TEMPLATES|PUBLICSHARE)=" /etc/xdg/user-dirs.defaults && grep -q "^DOCUMENTS=" /etc/xdg/user-dirs.defaults'     "thuismap: een nieuwe gebruiker krijgt geen lege mappen Templates en Public (zoals Windows)"

# 5b. Het startmenu toont alleen programma's met een gewone naam (style.sh: hernoemen en verbergen).
#     Geen KDE-namen (KFind, Krfb, KCharSelect...), geen hulpjes voor gevorderden.
apps="$(LANG=en_US.UTF-8 /usr/bin/bugos-start-data 2>/dev/null | python3 -c 'import json, sys
for a in json.load(sys.stdin)["apps"]:
    if a.get("soort") == "app":
        print(a["naam"])' 2>/dev/null)"
klopt '[ -n "$apps" ]' "startmenu: bugos-start-data geeft de apps"
raar="$(echo "$apps" | grep -E '^K[A-Z]|^K[a-z]+[A-Z]|^Krfb|Kvantum|DOSBox|Firewall|KDE|Dolphin|Discover|Info Center|System Monitor|Menu Editor' | paste -sd, - || true)"
klopt '[ -z "$raar" ]' "startmenu: geen KDE-namen of hulpjes voor gevorderden tussen de apps ${raar:+($raar)}"
# A-14: 'Teksteditor' is die van BugOS zelf, ook voor code; KWrite en Kate blijven als reserve (verborgen).
klopt '[ -x /usr/bin/bugos-teksteditor ] && grep -qx "Name\[nl\]=Teksteditor" /usr/share/applications/bugos-teksteditor.desktop && grep -qx "NoDisplay=true" /usr/share/applications/org.kde.kwrite.desktop && { [ ! -f /usr/share/applications/org.kde.kate.desktop ] || grep -qx "NoDisplay=true" /usr/share/applications/org.kde.kate.desktop; }' \
    "startmenu: Teksteditor is die van BugOS (KWrite en Kate verborgen als reserve)"
klopt '[ -x /usr/bin/bugos-terminal ] && grep -qx "Name\[nl\]=Terminal" /usr/share/applications/bugos-terminal.desktop && grep -qx "NoDisplay=true" /usr/share/applications/org.kde.konsole.desktop && [ -L /usr/share/kglobalaccel/bugos-terminal.desktop ] && grep -q "^TerminalApplication=bugos-terminal" /etc/xdg/kdeglobals' \
    "startmenu: Terminal is die van BugOS (Ctrl+Alt+T, 'Terminal hier openen'), Konsole verborgen als reserve"
klopt '[ -x /usr/bin/bugos-tekens ] && grep -qx "Name\[nl\]=Speciale tekens" /usr/share/applications/bugos-tekens.desktop && { [ ! -f /usr/share/applications/org.kde.kcharselect.desktop ] || grep -qx "NoDisplay=true" /usr/share/applications/org.kde.kcharselect.desktop; } && [ -L /usr/share/kglobalaccel/bugos-tekens.desktop ]' \
    "startmenu: Speciale tekens is die van BugOS (Windows+punt), KCharSelect verborgen als reserve"
klopt '[ -x /usr/libexec/bugos-portal ] && [ -x /usr/bin/bugos-kiezen ] && [ -f /usr/share/xdg-desktop-portal/portals/bugos.portal ] && grep -qx "org.freedesktop.impl.portal.FileChooser=bugos;kde" /etc/xdg/xdg-desktop-portal/kde-portals.conf && grep -q "^default=kde" /etc/xdg/xdg-desktop-portal/kde-portals.conf && python3 -c "import gi; gi.require_version(\"Gio\", \"2.0\"); from gi.repository import Gio"' \
    "Openen en Opslaan als: de portal vraagt het venster aan BugOS (KDE blijft de reserve en doet de rest)"
klopt '[ -x /usr/libexec/bugos-polkit-agent ] && [ -x /usr/libexec/bugos-kde-polkit-agent ] && grep -q "ExecStart=/usr/libexec/bugos-wachtwoord-of-kde" /usr/lib/systemd/user/plasma-polkit-agent.service.d/50-bugos-wachtwoord.conf && python3 -c "import gi; gi.require_version(\"Polkit\", \"1.0\"); gi.require_version(\"PolkitAgent\", \"1.0\"); from gi.repository import Polkit, PolkitAgent"' \
    "wachtwoordvenster: de agent van BugOS kan met polkit praten (Polkit en PolkitAgent), KDE als reserve"
# A crash shows the BugOS window (bugos-app-stopped) instead of DrKonqi: our drop-in replaces the program behind
# DrKonqi's socket, and KDE's launcher (the safety net) must be where bugos-crash-launcher looks for it.
klopt '[ -x /usr/libexec/bugos-crash-launcher ] && [ -x /usr/bin/bugos-app-stopped ] && { [ ! -f /usr/lib/systemd/user/drkonqi-coredump-launcher@.service ] || { grep -qx "ExecStart=/usr/libexec/drkonqi-coredump-launcher" /usr/lib/systemd/user/drkonqi-coredump-launcher@.service && [ -x /usr/libexec/drkonqi-coredump-launcher ] && grep -qx "ExecStart=/usr/libexec/bugos-crash-launcher" /usr/lib/systemd/user/drkonqi-coredump-launcher@.service.d/50-bugos.conf; }; }' \
    "crash: BugOS says 'X stopped working' instead of DrKonqi; KDE's launcher is there as the safety net"
# Printing from a Flatpak or GTK app goes through the portal's Print: BugOS's window first, KDE's as the safety net.
klopt '[ -x /usr/bin/bugos-print ] && grep -qx "org.freedesktop.impl.portal.Print=bugos;kde" /etc/xdg/xdg-desktop-portal/kde-portals.conf && grep -q "org.freedesktop.impl.portal.Print" /usr/share/xdg-desktop-portal/portals/bugos.portal && command -v lp >/dev/null' \
    "print window: the portal asks BugOS (bugos-print, then lp); KDE stays the safety net"
klopt '[ -x /usr/bin/bugos-fotos ] && grep -q "^Name\[nl\]=Foto" /usr/share/applications/bugos-fotos.desktop && grep -q "^image/jpeg=bugos-fotos.desktop" /etc/xdg/kde-mimeapps.list' \
    "startmenu: Foto's is die van BugOS, en een foto opent erin"
klopt '[ -x /usr/bin/bugos-rekenmachine ] && grep -qx "Name\[nl\]=Rekenmachine" /usr/share/applications/bugos-rekenmachine.desktop && [ -L /usr/share/kglobalaccel/bugos-rekenmachine.desktop ] && ! grep -qx org.kde.kcalc /usr/share/bugos/standaard-apps.txt' \
    "startmenu: Rekenmachine is die van BugOS (de rekenmachine-toets opent hem), KCalc komt niet meer vanzelf"
klopt '[ -x /usr/bin/bugos-pdf ] && grep -q "^application/pdf=bugos-pdf.desktop" /etc/xdg/kde-mimeapps.list && python3 -c "from PySide6.QtPdf import QPdfDocument; from PySide6.QtPdfWidgets import QPdfView"' \
    "PDF-lezer: een PDF opent in die van BugOS, en Qt kan PDF's lezen (QtPdf zit in het beeld)"
klopt '[ -x /usr/bin/bugos-uitpakken ] && grep -q "^application/zip=bugos-uitpakken.desktop" /etc/xdg/kde-mimeapps.list && ! grep -qx org.kde.ark /usr/share/bugos/standaard-apps.txt && python3 -c "import sys; sys.path.insert(0, \"/usr/lib/bugos/python\"); import bugos_uitpakken as u; assert u.libarchive() is not None"' \
    "Uitpakken: een zip opent in die van BugOS, en libarchive is er (zip, 7z, rar), Ark komt niet meer vanzelf"
klopt '[ -x /usr/bin/bugos-muziek ] && grep -q "^audio/mpeg=bugos-muziek.desktop" /etc/xdg/kde-mimeapps.list && ! grep -qx org.kde.elisa /usr/share/bugos/standaard-apps.txt && python3 -c "from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput"' \
    "Muziek: een mp3 opent in die van BugOS, QtMultimedia is er (afspelen via GStreamer/FFmpeg), Elisa komt niet meer vanzelf"
klopt '[ -x /usr/bin/bugos-videos ] && grep -q "^video/mp4=bugos-videos.desktop" /etc/xdg/kde-mimeapps.list && ! rpm -q dragon >/dev/null 2>&1 && python3 -c "from PySide6.QtMultimediaWidgets import QVideoWidget"' \
    "Video's: een mp4 opent in die van BugOS, QVideoWidget is er, en geen tweede videospeler (Dragon) in de basis"

# 5c. Geen KDE Discover en geen KDE Partition Manager (build.sh, stap 2): de BugOS Winkel doet alle apps van Flathub
#     zelf, ook een .flatpakref uit Firefox (de knop 'Install' op flathub.org) en een flatpak+https://- of
#     appstream://-link (bijv. 'Uninstall or Manage Add-Ons…' in KDE). Zonder Discover is de Winkel de enige die
#     ze kent; de standaard staat in /etc/xdg/kde-mimeapps.list. gio leest die (XDG_CURRENT_DESKTOP=KDE), net als
#     Firefox; LC_ALL=C zodat de zin van gio niet vertaald is, en een lege thuismap zodat alleen BugOS telt.
weg="$(rpm -qa --qf '%{NAME}\n' | grep -E '^(plasma-discover.*|kde-partitionmanager|kpmcore|xwaylandvideobridge)$' | paste -sd, - || true)"
klopt '[ -z "$weg" ]' "pakketten: geen KDE Discover, geen Partition Manager en geen Xwayland Video Bridge ${weg:+($weg)}"
# A-12: de Video Bridge stond als technisch icoon in het systeemvak; bewust weggehaald (zie build.sh).
klopt '[ ! -e /etc/xdg/autostart/org.kde.xwaylandvideobridge.desktop ]' "systeemvak: geen 'Xwayland Video Bridge' meer bij het opstarten (A-12)"
klopt '[ ! -e /usr/share/applications/org.kde.discover.desktop ] && [ ! -e /etc/xdg/autostart/org.kde.discover.notifier.desktop ] && [ ! -e /usr/share/solid/actions/open_in_partitionmanager.desktop ]' \
    "Discover: niet in het startmenu en niet bij het opstarten; geen 'Reformat or Edit with Partition Manager' bij een USB-stick"
# Met de mappen van een echte Plasma-sessie: Plasma leest bij het aanmelden /etc/xdg/plasma-workspace/env/*.sh, en
# env.sh van Fedora (kde-settings-plasma) zet XDG_CONFIG_DIRS op /etc/xdg:/usr/share/kde-settings/kde-profile/default/xdg.
# Dat kde-profile noemt Discover nog (kde-mimeapps.list, kicker-extra-favoritesrc); /etc/xdg staat vooraan en moet dus
# winnen. Daarom gio in een eigen bash, zonder XDG_CONFIG_DIRS (zoals bij het aanmelden) en zonder set -u: env.sh
# leest die variabele zonder standaardwaarde. Is er geen env.sh (een andere basis), dan gewoon met de standaardmappen.
leeg_thuis="$(mktemp -d)"
for m in application/vnd.flatpak.ref application/vnd.flatpak.repo application/vnd.flatpak x-scheme-handler/flatpak+https x-scheme-handler/appstream; do
    standaard="$(env -u XDG_CONFIG_DIRS HOME="$leeg_thuis" XDG_CURRENT_DESKTOP=KDE LC_ALL=C bash -c \
        'for f in /etc/xdg/plasma-workspace/env/*.sh; do [ -r "$f" ] && . "$f"; done; gio mime "$1" 2>/dev/null' _ "$m" \
        | sed -n 's/^Default application for .*: //p')"
    klopt '[ "$standaard" = bugos-store.desktop ]' "openen met: $m opent de BugOS Winkel, ook met de mappen van een Plasma-sessie (${standaard:-niets})"
done

# 6. Alles laadt met de Qt, KDE en Python van het beeld zelf
HOME="$(mktemp -d)"
export QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 HOME

# 6a. D-09: de standaard-teksteditor (KWrite, zie kde-mimeapps.list) start echt. In een bouw kwam KWrite 26.08.3 bovenop
#     kf6-kconfig 6.31 van de basis; KWrite stopte meteen ("symbol lookup error ... _ZN7KConfig8copyFromERKS_") en geen
#     .txt ging open. Zo'n fout ziet rpm niet (de eis op libKF6ConfigCore staat er zonder versie), dus kijken we zelf:
#     - ldd: elke bibliotheek wordt gevonden;
#     - LD_BIND_NOW=1: alle symbolen worden bij het starten opgezocht, ook die pas later nodig zijn; 'kwrite --version'
#       moet dan gewoon een versie geven;
#     - rpm -V --nofiles: de eisen van kate-libs en kwrite zijn allemaal vervuld (geen 'Unsatisfied dependencies');
#     - KWrite, kate-libs en KTextEditor horen bij de KDE-frameworks van de basis: alle kf6-pakketten van KDE
#       Frameworks hebben één versie (een half bijgewerkte set is precies wat misging).
editor="$(command -v kwrite || true)"
klopt '[ -n "$editor" ]' "teksteditor: kwrite staat in het beeld"
if [ -n "$editor" ]; then
    ontbreekt="$({ ldd "$editor"; ldd /usr/lib64/libkateprivate.so.* 2>/dev/null; } | grep 'not found' | sort -u | paste -sd, - || true)"
    klopt '[ -z "$ontbreekt" ]' "teksteditor: ldd vindt elke bibliotheek van KWrite ${ontbreekt:+($ontbreekt)}"
    versie="$(LD_BIND_NOW=1 timeout 30 "$editor" --version 2>&1 | head -3 | paste -sd' ' -)"
    klopt 'LD_BIND_NOW=1 timeout 30 "$editor" --version >/dev/null 2>&1 && [[ "$versie" == kwrite* ]]' \
        "teksteditor: KWrite start met alle symbolen opgezocht (LD_BIND_NOW=1 kwrite --version: ${versie:0:200})"
fi
eisen="$(rpm -V --nofiles --nodigest --nosignature kate-libs kwrite 2>&1 | grep -i 'unsatisfied\|not installed' | head -3 | paste -sd' ' - || true)"
klopt '[ -z "$eisen" ]' "teksteditor: alle eisen van kate-libs en kwrite zijn vervuld ${eisen:+($eisen)}"
# Alleen de echte KDE Frameworks (versie 6.x, zoals kf6-kconfig): kf6-kirigami-addons e.d. hebben een eigen nummering.
kf6_versies="$(rpm -qa --qf '%{NAME} %{VERSION}\n' 'kf6-*' | awk '$2 ~ /^6\./ {print $2}' | sort -u | paste -sd, -)"
klopt '[ -n "$kf6_versies" ] && [[ "$kf6_versies" != *,* ]]' "KDE Frameworks: één versie voor alle kf6-pakketten ($kf6_versies)"
uit="$(python3 - <<'EOF' 2>&1
import importlib, importlib.machinery, importlib.util, sys
from pathlib import Path
sys.path.insert(0, "/usr/lib/bugos/python")
import bugos_ui, bugos_config, bugos_tasks  # noqa: F401  eerst de ouders
fout = []
for p in sorted(Path("/usr/lib/bugos/python").glob("*.py")):
    try:
        importlib.import_module(p.stem)
    except Exception as e:
        fout.append(f"{p.name}: {type(e).__name__}: {e}")
for p in sorted(Path("/usr/bin").glob("bugos-*")):
    if not p.read_text(errors="replace").startswith("#!/usr/bin/python3"):
        continue
    naam = "p_" + p.name.replace("-", "_")
    lader = importlib.machinery.SourceFileLoader(naam, str(p))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(naam, lader))
    sys.modules[naam] = mod
    try:
        lader.exec_module(mod)
    except SystemExit:
        pass
    except Exception as e:
        fout.append(f"{p.name}: {type(e).__name__}: {e}")
print("\n".join(fout))
EOF
)"
klopt '[ -z "$uit" ]' "laden: elk BugOS-programma en onderdeel laadt ${uit:+($uit)}"
for s in /usr/bin/bugos-*; do
    head -1 "$s" | grep -q bash || continue
    klopt 'bash -n "$s"' "shell: $(basename "$s") heeft geen tikfouten"
done

# 7. De tests uit de repo, maar nu met de echte programma's van Fedora (rsync, udisks, Qt, Plasma-QML)
if [ -d "$REPO/tools" ]; then
    T="$(mktemp -d)"
    cp -a "$REPO/." "$T/"
    for t in qml-test test_files test_task_manager test_settings test_start_data test_help test_backup test_logout test_edges test_os_settings test_os_apps test_menus; do
        if (cd "$T" && timeout 300 python3 "tools/$t.py" >"$T/$t.log" 2>&1); then ok "repo-test: $t"; else
            fout "repo-test: $t ($(grep -E '^FOUT|Error' "$T/$t.log" | head -3 | tr '\n' ' '))"
            grep -qE '^FOUT|Error' "$T/$t.log" || tail -n 15 "$T/$t.log" | sed 's/^/      | /'
        fi
    done
    for t in test_package test_game_mode test_light_mode test_panel test_exe test_signed test_windows_start test_os_system; do
        if (cd "$T" && timeout 300 bash "tools/$t.sh" >"$T/$t.log" 2>&1); then ok "repo-test: $t"; else
            fout "repo-test: $t ($(grep -E '^FOUT' "$T/$t.log" | head -3 | tr '\n' ' '))"
            # Geen FOUT-regel (afgebroken, tijd om)? Dan de laatste regels, anders weet je niet wat er was.
            grep -q '^FOUT' "$T/$t.log" || tail -n 15 "$T/$t.log" | sed 's/^/      | /'
        fi
    done
fi

echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
