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
klopt 'jq -e ".format == 1 and (.changes | type) == \"array\" and (.version | length) > 0" /usr/share/bugos/changes.json >/dev/null' \
    "changes.json: what is new in this version is in the image (Settings > Updates)"
klopt '[ -x /usr/libexec/bugos-update-progress ] && echo "Fetching layer sha256:aa (1 MB)... done" | /usr/libexec/bugos-update-progress track /tmp/progress-test.json | grep -q "Fetching layer" && jq -e ".layers_done == 1" /tmp/progress-test.json >/dev/null' \
    "bugos-update-progress: passes the update's output on and keeps the progress file (Settings > Updates)"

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
kapot="$(python3 - <<'EOF' 2>&1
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

# Fedora's updates came in before anything else (updates.sh, X021): one kernel, and the boot loader that bootupd puts on a
# computer is the one that is in the image now, not the one of the base image.
klopt '[ "$(wc -w <<<"$kernels")" = 1 ]' "kernel: there is one ($kernels)"
klopt '[ -f /usr/share/bugos/security-updates-left ]' "updates: the build brought Fedora's updates ($(wc -l </usr/share/bugos/security-updates-left) lines of security updates did not get in)"
klopt '[ "$(jq -r ".versions[] | .name + \"/\" + (.evr // .rpm_evr)" /usr/lib/bootupd/updates/EFI.json | sort)" = "$(cd /usr/lib/efi && printf "%s\n" */* | sort)" ]' \
    "boot loader: bootupd has the versions that are in the image ($(jq -r .version /usr/lib/bootupd/updates/EFI.json))"
# An update of a package puts back what the base image changed in it (updates.sh, B743). For SELinux that is where things are in an
# image: with another label it refuses what the sign-in screen does in the folder of a new account. And its rules are the ones of the
# package that is in the image now, not those of the base image: the package has them in /var, and that does not come to a computer.
labels="$(matchpathcon -n /var/home/someone /home/someone/.ssh /usr/etc/systemd/system/x.service /usr/lib/opt/x | cut -d: -f3 | xargs)"
klopt '[ "$labels" = "user_home_dir_t ssh_home_t systemd_unit_file_t usr_t" ]' "SELinux: knows the home folders and the other places of an image ($labels)"
rules="$(rpm -q --qf '[%{FILEDIGESTS}  %{FILENAMES}\n]' selinux-policy-targeted |
    sed -nE 's#^([0-9a-f]{64}  )/var/lib(/selinux/targeted/active/modules/100/)#\1/etc\2#p')"
klopt '[ "$(wc -l <<<"$rules")" -gt 1000 ] && sha256sum -c --quiet <<<"$rules"' "SELinux: the rules of the package are the ones in use ($(wc -l <<<"$rules") files)"

# BugSSH comes with BugOS when the build had a token for its private repository (build_files/bugssh/build.sh).
# BUGOS_BUGSSH=true says that it had one, so BugSSH must be there.
if [ "${BUGOS_BUGSSH:-}" = true ] || [ -e /usr/lib/bugssh ]; then
    klopt '[ -x /usr/bin/bugssh ] && [ -s /usr/share/icons/hicolor/512x512/apps/bugssh.png ] && desktop-file-validate /usr/share/applications/bugssh.desktop' \
        "BugSSH: program, icon and menu entry"
    klopt '! ldd /usr/lib/bugssh/bugssh | grep -q "not found"' "BugSSH: every library it needs is in the image"
else
    echo "      BugSSH is not in this build (no token for its repository)"
fi

# 3. App-starters en hun pictogrammen
for d in /usr/share/applications/bugos-*.desktop; do
    uit="$(desktop-file-validate "$d" 2>&1 | grep -v -i 'hint:' || true)"
    klopt '[ -z "$uit" ]' "starter: $(basename "$d") is geldig ${uit:+($uit)}"
    icoon="$(sed -n 's/^Icon=//p' "$d" | head -1)"
    gevonden="$(find /usr/share/icons/BugOS /usr/share/icons/hicolor -name "$icoon.svg" -o -name "$icoon.png" 2>/dev/null | head -1)"
    # A launcher that only shows once a Flatpak app is installed (TryExec in /var/lib/flatpak/exports/bin, like Steam
    # Big Picture) uses that app's icon, which Flatpak exports with it. The image does not have the app yet.
    if [ -z "$gevonden" ] && grep -q '^TryExec=/var/lib/flatpak/exports/bin/' "$d" &&
        [ ! -e "$(sed -n 's/^TryExec=//p' "$d" | head -1)" ]; then
        echo "OK    icon: $icoon (from $(basename "$d")) comes with its Flatpak app, hidden until it is installed"
        continue
    fi
    klopt '[ -n "$gevonden" ]' "pictogram: $icoon (uit $(basename "$d")) bestaat"
done

# 4. Diensten en updates (build.sh stap 6 en 7)
for u in bugos-first-boot.service rpm-ostreed-automatic.timer bugos-update-apps.timer; do
    klopt '[ "$(systemctl is-enabled "$u" 2>/dev/null)" = enabled ]' "dienst: $u staat aan"
done
klopt '[ "$(stat -c "%a %u %g" /usr/lib/NetworkManager/dispatcher.d/90-bugos-updates 2>/dev/null)" = "755 0 0" ] && [ "$(systemctl is-enabled NetworkManager-dispatcher.service 2>/dev/null)" = enabled ]' \
    "updates: NetworkManager runs dispatcher.d/90-bugos-updates (0755, owned by root), which starts updates that are due when a connection comes up"
klopt '[ ! -e /usr/lib/systemd/user/flatpak-user-update.timer ] || [ "$(systemctl --global is-enabled flatpak-user-update.timer 2>/dev/null)" != masked ]' \
    "dienst: flatpak-user-update.timer (apps per gebruiker) staat standaard aan, zoals 'Updates vanzelf' (U117)"
# U087: alleen BugOS werkt de apps bij (anders gaat het door, ook als je 'Updates zelf doen' kiest).
for u in flatpak-system-update.timer uupd.timer rpm-ostree-countme.timer; do
    [ -e "/usr/lib/systemd/system/$u" ] || continue
    klopt '[ "$(systemctl is-enabled "$u" 2>/dev/null)" = masked ]' "dienst: $u van de basis staat uit (masked)"
done
klopt '[ "$(systemctl --global is-enabled bugos-updatecheck.timer 2>/dev/null)" = enabled ]' "dienst: bugos-updatecheck.timer staat aan voor elke gebruiker"
klopt '[ "$(systemctl --global is-enabled bugos-memory-log.timer 2>/dev/null)" = enabled ]' "service: bugos-memory-log.timer is on for every user"
klopt '[ "$(systemctl --global is-enabled bugos-game-watch.service 2>/dev/null)" = enabled ] && [ -x /usr/libexec/bugos-game-watch ]' \
    "service: bugos-game-watch.service (game mode and HDR per game) is on for every user"
# The start-up menu (GRUB) is hidden (bugos-boot-menu), and a start is marked good two minutes after signing in
# (grub-boot-success.timer): without that mark, Fedora's menu_auto_hide shows the menu at every start.
klopt '[ "$(systemctl is-enabled bugos-boot-menu.service 2>/dev/null)" = enabled ] && [ -x /usr/libexec/bugos-boot-menu ]' \
    "service: bugos-boot-menu.service (hidden start-up menu) is enabled"
klopt '[ ! -e /usr/lib/systemd/user/grub-boot-success.timer ] || [ "$(systemctl --global is-enabled grub-boot-success.timer 2>/dev/null)" = enabled ]' \
    "service: grub-boot-success.timer is enabled for every user"
klopt 'command -v grub2-editenv >/dev/null' "start-up menu: grub2-editenv is in the image"
klopt 'command -v secret-tool >/dev/null' "Windows apps: secret-tool is in the image (the Windows password goes to KWallet)"
# Developer tools (packages.txt, the Store's 'Developer tools' tab): each command really on PATH, Node.js at least 24.
klopt '(for c in git node npm python3 pip3 gcc g++ make cmake gh git-lfs; do command -v $c >/dev/null || exit 1; done)' \
    "developer tools: git, node, npm, python3, pip3, gcc, g++, make, cmake, gh and git-lfs are in the image"
klopt '[ "$(node -p "process.versions.node.split(\".\")[0]" 2>/dev/null)" -ge 24 ] 2>/dev/null' \
    "developer tools: Node.js is the LTS from packages.txt (24 or newer)"
klopt '[ -x /usr/libexec/bugos-vscode-host ] && [ "$(systemctl --global is-enabled bugos-vscode-host.service 2>/dev/null)" = enabled ]' \
    "developer tools: bugos-vscode-host.service (VS Code terminal on the host) is on for every user"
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
    # Fingerprint sign-in (build.sh, 'fingerprint'): sudo and polkit through system-auth, the lock screen through
    # kde-fingerprint, the login screen stays on password-auth.
    klopt 'rpm -q fprintd fprintd-pam >/dev/null && authselect current | grep -qx -- "- with-fingerprint"' \
        "fingerprint: fprintd and pam_fprintd, authselect with-fingerprint (sudo, password prompts)"
    klopt 'grep -q pam_fprintd /etc/pam.d/system-auth && ! grep -q pam_fprintd /etc/pam.d/password-auth' \
        "fingerprint: in system-auth, not in password-auth (the login screen)"
    # Fedora's own file reaches pam_fprintd through fingerprint-auth (auth substack fingerprint-auth); BugOS's names it.
    klopt 'f=$(ls /etc/pam.d/kde-fingerprint /usr/lib/pam.d/kde-fingerprint 2>/dev/null | head -1); [ -n "$f" ] && { grep -q pam_fprintd "$f" || { grep -Eq "^[[:space:]]*auth[[:space:]]+(include|substack)[[:space:]]+fingerprint-auth" "$f" && grep -q pam_fprintd /etc/pam.d/fingerprint-auth; }; }' \
        "fingerprint: the lock screen has its kde-fingerprint PAM service"
    klopt 'k=$(ls /etc/pam.d/kde /usr/lib/pam.d/kde 2>/dev/null | head -1); [ -z "$k" ] || ! grep -Eq "(include|substack)[[:space:]]+system-auth" "$k"' \
        "fingerprint: the lock screen's password field never waits for the reader (kde uses password-auth)"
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
# Both screens leave Caps Lock and the keyboard layout out without a word when these parts of Plasma are missing (Keyboard.qml).
klopt 'ls /usr/lib*/qt6/qml/org/kde/plasma/private/keyboardindicator/qmldir /usr/lib*/qt6/qml/org/kde/plasma/workspace/keyboardlayout/qmldir >/dev/null 2>&1' \
    "sign-in and lock screen: the parts of Plasma for Caps Lock and the keyboard layout are installed"
# Title bars: BugOS's own KWin decoration (org.bugos.decoration, decoration/), which loads in this image; the Aurorae
# themes stay installed as a fallback that people can pick.
klopt 'p="$(ls /usr/lib*/qt6/plugins/org.kde.kdecoration3/org.bugos.decoration.so 2>/dev/null | head -1)" && [ -n "$p" ] &&
    ! LC_ALL=C ldd -r "$p" 2>&1 | grep -qE "undefined symbol|not found"' \
    "title bar: BugOS's own decoration is installed and every symbol it needs is in the image"
klopt '[ "$(kreadconfig6 --file /etc/xdg/kwinrc --group org.kde.kdecoration2 --key library)" = org.bugos.decoration ] &&
    [ -z "$(kreadconfig6 --file /etc/xdg/kwinrc --group org.kde.kdecoration2 --key theme)" ]' \
    "title bar: KWin uses BugOS's own title bar"
klopt '[ -f /usr/share/bugos/own-title-bar ]' "title bar: the list of apps that draw their own bar is there"
klopt '[ -f /usr/share/aurorae/themes/BugOS/BugOSrc ] && [ -f /usr/share/aurorae/themes/BugOSDark/BugOSDarkrc ] &&
    [ -f /usr/share/aurorae/themes/BugOS/close.svg ] && [ -f /usr/share/aurorae/themes/BugOSDark/decoration.svg ]' \
    "title bar: the Aurorae fallback (BugOS light and dark) is installed"
# Alt+Tab: the BugOS window switcher.
klopt '[ -f /usr/share/kwin/tabbox/bugos/contents/ui/main.qml ] &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group TabBox --key LayoutName)" = bugos ]' \
    "Alt+Tab: KWin uses the BugOS window switcher"
# The overview: BugOS's own instead of KDE's.
klopt '[ -f /usr/share/kwin/effects/bugos_overview/contents/ui/main.qml ] &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group Plugins --key overviewEnabled)" = false ] &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group Plugins --key bugos_overviewEnabled)" = true ]' \
    "overview: KWin uses the BugOS overview, KDE's is off"
# Snap Assist: the free half suggests the other windows (Settings > Multitasking).
klopt '[ -f /usr/share/kwin/effects/bugos_snapassist/contents/ui/main.qml ] &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group Plugins --key bugos_snapassistEnabled)" = true ]' \
    "Snap Assist: the BugOS effect is installed and on by default"
# Snap layouts: the panel under the maximize button (Settings > Multitasking).
klopt 'HOME="$(mktemp -d)" kpackagetool6 -t KWin/Script -g -s bugos_snaplayouts >/dev/null 2>&1 &&
    [ "$(kreadconfig6 --file /etc/xdg/kwinrc --group Plugins --key bugos_snaplayoutsEnabled)" = true ]' \
    "Snap layouts: KWin finds the script of BugOS, and it is on by default"
# KDE finds both itself. They were in a folder where KWin never looks, and Win+W and Win+Tab did nothing (B748).
klopt 'HOME="$(mktemp -d)" kpackagetool6 -t KWin/Effect -g -s bugos_overview >/dev/null 2>&1 &&
    HOME="$(mktemp -d)" kpackagetool6 -t KWin/Effect -g -s bugos_snapassist >/dev/null 2>&1' \
    "overview and Snap Assist: KWin finds the two effects of BugOS (kpackagetool6)"
# KDE System Settings: 'systemsettings' opens BugOS Settings; KDE's app is kept aside, modules open with kcmshell6.
klopt '[ "$(readlink -f /usr/bin/systemsettings)" = /usr/libexec/bugos-systemsettings ] &&
    [ -x /usr/libexec/bugos-systemsettings ] && [ -x /usr/libexec/kde-systemsettings ]' \
    "settings: systemsettings opens BugOS Settings, KDE's app is at /usr/libexec/kde-systemsettings"
klopt 'command -v kcmshell6 >/dev/null' \
    "settings: kcmshell6 is there to open one KDE module on its own"
# Fase 4: de gewone sessie heet 'BugOS' (het nieuwe bureaublad), met 'BugOS klassiek (Plasma)' ernaast.
if [ -f /usr/share/wayland-sessions/plasma.desktop ]; then
    klopt 'grep -qx "Name=BugOS" /usr/share/wayland-sessions/plasma.desktop && [ -f /usr/share/wayland-sessions/z-bugos-klassiek.desktop ]' \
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
# Graphics card tuning (Settings > Apps and gaming > Graphics card): LACT headless from the pinned RPM, lactd off until
# something is tuned, the boot guard before it and the session notice; no second settings app in the menu or the Store.
klopt 'rpm -q lact-headless >/dev/null 2>&1' "graphics card: lact-headless is installed ($(rpm -q lact-headless 2>/dev/null))"
klopt '[ "$(systemctl is-enabled lactd.service 2>/dev/null)" = disabled ]' "graphics card: lactd.service is disabled until something is tuned"
klopt '[ "$(systemctl is-enabled bugos-gpu-guard.service 2>/dev/null)" = enabled ]' "graphics card: bugos-gpu-guard.service is enabled"
klopt '[ "$(systemctl --global is-enabled bugos-gpu-notice.service 2>/dev/null)" = enabled ]' "graphics card: bugos-gpu-notice.service is enabled for every user"
klopt '[ ! -e /usr/share/applications/io.github.ilya_zlobintsev.LACT.desktop ] && [ ! -e /usr/share/metainfo/io.github.ilya_zlobintsev.LACT.metainfo.xml ]' \
    "graphics card: LACT's own menu entry and AppStream data are removed"
klopt '[ -x /usr/libexec/bugos-gpu-root ]' "graphics card: /usr/libexec/bugos-gpu-root is executable"
# Moving to BugOS for Nvidia with Secure Boot on (Store > Drivers): the key that the helper adds comes with the base image.
klopt '(eval "$(grep "^KEY" /usr/libexec/bugos-nvidia-key)" && sha256sum -c --status <<<"$KEY_SHA256  $KEY") && command -v mokutil >/dev/null' \
    "drivers: mokutil and the key that bugos-nvidia-key adds are in the image, and it is the expected key"
uit="$(systemd-analyze verify /usr/lib/systemd/system/bugos-gpu-guard.service 2>&1 | grep -v -E 'Failed to (connect|open)|Cannot|not running|IPv6' || true)"
klopt '[ -z "$uit" ]' "graphics card: systemd-analyze verify finds no errors in bugos-gpu-guard.service ${uit:+($uit)}"
# Family (Settings > Account and privacy > Family): the screen time unit and timer enabled, pam_time with BugOS's own
# file in the sign-in screen's account stack, and the file itself without rules (no child accounts yet).
klopt '[ "$(systemctl is-enabled bugos-family.service 2>/dev/null)" = enabled ] && [ "$(systemctl is-enabled bugos-family.timer 2>/dev/null)" = enabled ]' \
    "family: bugos-family.service and bugos-family.timer are enabled"
klopt 'grep -q "^account *\\[success=1 perm_denied=bad default=1\\] *pam_time.so conffile=/etc/security/bugos-family-time.conf" /etc/pam.d/sddm && [ -f /etc/security/bugos-family-time.conf ] && ! grep -qv "^#" /etc/security/bugos-family-time.conf' \
    "family: the sign-in screen checks the allowed hours (pam_time), no rules until there is a child account"
klopt '[ "$(grep -h -A1 "^account.*pam_time.so" /etc/pam.d/{sddm,sddm-autologin,login} | grep -c "^account *optional *pam_echo.so file=/etc/security/bugos-family-refused.txt")" = 3 ] && [ -e /usr/lib64/security/pam_echo.so ]' \
    "family: the line after pam_time says why it refuses (pam_echo)"
uit="$(systemd-analyze verify /usr/lib/systemd/system/bugos-family.service /usr/lib/systemd/system/bugos-family.timer 2>&1 | grep -v -E 'Failed to (connect|open)|Cannot|not running|IPv6' || true)"
klopt '[ -z "$uit" ]' "family: systemd-analyze verify finds no errors in bugos-family.service and .timer ${uit:+($uit)}"
klopt '[ -x /usr/libexec/bugos-family-root ] && { /usr/libexec/bugos-family-root >/dev/null 2>&1; [ $? -eq 2 ]; }' \
    "family: /usr/libexec/bugos-family-root is executable and refuses a call without an action"
for actie in set-policy remove-child set-dns; do
    klopt 'grep -q "<action id=\"org.bugos.family.$actie\">" /usr/share/polkit-1/actions/org.bugos.family.policy' \
        "family: polkit action org.bugos.family.$actie"
done
# Reset this PC (Settings > Updates > Recovery): enabled from /usr (the reset puts /etc back), and it only starts when
# a reset was asked.
klopt '[ -L /usr/lib/systemd/system/sysinit.target.wants/bugos-reset.service ] && [ -x /usr/libexec/bugos-reset ] && [ ! -e /var/lib/bugos-reset ]' \
    "reset: bugos-reset.service is enabled from /usr and nothing is asked"
uit="$(systemd-analyze verify /usr/lib/systemd/system/bugos-reset.service 2>&1 | grep -v -E 'Failed to (connect|open)|Cannot|not running|IPv6' || true)"
klopt '[ -z "$uit" ]' "reset: systemd-analyze verify finds no errors in bugos-reset.service ${uit:+($uit)}"
# Removed accounts: what is kept under their login name goes when /etc/passwd changes, and once at every start.
klopt '[ "$(systemctl is-enabled bugos-account-cleanup.path 2>/dev/null)" = enabled ] && [ "$(systemctl is-enabled bugos-account-cleanup.service 2>/dev/null)" = enabled ]' \
    "accounts: bugos-account-cleanup.path and .service are enabled"
uit="$(systemd-analyze verify /usr/lib/systemd/system/bugos-account-cleanup.path /usr/lib/systemd/system/bugos-account-cleanup.service 2>&1 | grep -v -E 'Failed to (connect|open)|Cannot|not running|IPv6' || true)"
klopt '[ -z "$uit" ]' "accounts: systemd-analyze verify finds no errors in bugos-account-cleanup.path and .service ${uit:+($uit)}"
klopt '/usr/libexec/bugos-account-cleanup' "accounts: /usr/libexec/bugos-account-cleanup runs (nothing to delete in the image)"
# The performance overlay's global shortcut (Win+Alt+F): a hidden app, so kglobalaccel reads it from applications/.
klopt 'grep -qx "X-KDE-Shortcuts=Meta+Alt+F" /usr/share/applications/bugos-performance-overlay.desktop' \
    "performance overlay: bugos-performance-overlay.desktop registers Win+Alt+F"
# Nvidia graphics card tuning: LACT dlopens NVML from the driver (build.sh stops the Nvidia build without it), and
# Settings reads NVML's limits through the read-only probe action.
klopt 'grep -q "<action id=\"org.bugos.gpu.probe\">" /usr/share/polkit-1/actions/org.bugos.gpu.policy' \
    "graphics card: polkit action org.bugos.gpu.probe (read NVML's limits without a password)"
if [ "${VARIANT_ID:-}" = bugos-nvidia ]; then
    klopt '[ -e /usr/lib64/libnvidia-ml.so.1 ]' "graphics card: /usr/lib64/libnvidia-ml.so.1 (NVML) for Nvidia tuning"
    # The driver (updates.sh) is made for one kernel. With another one, or when Secure Boot does not know its key, there is no picture.
    K="$(basename "$(dirname /usr/lib/modules/*/vmlinuz)")"
    klopt '[ -f "/usr/lib/modules/$K/vmlinuz" ] && [ "$(rpm -q --qf "%{VERSION}-%{RELEASE}.%{ARCH}" kernel-core)" = "$K" ]' \
        "Nvidia: there is one kernel ($K)"
    klopt 'for m in nvidia nvidia-drm nvidia-modeset nvidia-uvm; do [[ "$(modinfo -k "$K" -F vermagic "$m")" = "$K "* ]] || exit 1; done' \
        "Nvidia: the driver is made for this kernel"
    klopt '[ "$(modinfo -k "$K" -F version nvidia)" = "$(rpm -q --qf "%{VERSION}" nvidia-driver)" ]' \
        "Nvidia: the driver in the kernel and the rest of the driver have the same version ($(rpm -q --qf "%{VERSION}" nvidia-driver))"
    klopt '[ "$(modinfo -k "$K" -F sig_key nvidia | tr -d ":")" = "$(openssl x509 -in /etc/pki/akmods/certs/akmods-ublue.der -noout -serial | sed "s/^serial=//")" ]' \
        "Nvidia: the driver is signed with the key that BugOS adds for Secure Boot"
    klopt 'grep -q "/nvidia\.ko" <<<"$(lsinitrd "/usr/lib/modules/$K/initramfs.img" 2>/dev/null)"' "Nvidia: the driver is there at the start of the computer"
    klopt 'grep -qx "blacklist nouveau" /usr/lib/modprobe.d/*.conf' "Nvidia: the old driver (nouveau) stays out of the way"
fi
# Captures (Settings > Apps and gaming > Captures): gpu-screen-recorder from the 'captures' stage of the Containerfile.
# Only the recorder, all its libraries in the image, the pinned version, running as an ordinary user. Capture goes
# through the screen-cast portal: no gsr-kms-server and no file capabilities anywhere.
GSR=/usr/bin/gpu-screen-recorder
GSR_VERSION="$(sed -n 's/^GSR_VERSION=//p' "$REPO/build_files/gpu-screen-recorder.sha256" 2>/dev/null)"
klopt '[ -x "$GSR" ]' "Captures: $GSR is installed"
klopt 'uit="$(ldd -r "$GSR" 2>&1)" && ! grep -q -e "not found" -e "undefined symbol" <<<"$uit"' \
    "Captures: ldd -r finds every library and symbol of gpu-screen-recorder"
klopt '[ -n "$GSR_VERSION" ] && [ "$(setpriv --reuid=65534 --regid=65534 --clear-groups "$GSR" --version 2>/dev/null)" = "$GSR_VERSION" ]' \
    "Captures: gpu-screen-recorder --version as an ordinary user prints the pinned $GSR_VERSION"
klopt '[ -z "$(find /usr /etc -name "gsr-kms-server*" 2>/dev/null | head -1)" ]' "Captures: no gsr-kms-server anywhere"
klopt '[ -z "$(getcap "$GSR" 2>/dev/null)" ]' "Captures: gpu-screen-recorder has no file capabilities"
klopt '[ -s /usr/share/licenses/gpu-screen-recorder/LICENSE ]' "Captures: gpu-screen-recorder's licence text (GPL-3.0)"
klopt '[ -f /usr/lib/systemd/user/bugos-captures.service ] && grep -qx "SystemdService=bugos-captures.service" /usr/share/dbus-1/services/org.bugos.Captures.service && [ -x /usr/libexec/bugos-captures ] && [ -x /usr/libexec/bugos-captures-saved ]' \
    "Captures: the user service, its D-Bus activation file and both helpers"
klopt 'desktop-file-validate /usr/share/applications/bugos-captures.desktop' "Captures: bugos-captures.desktop is valid"
# Devices: gaming headsets (HeadsetControl) and RGB lighting (OpenRGB as the user's own service, off by default).
klopt 'command -v headsetcontrol >/dev/null && [ -f /usr/lib/udev/rules.d/70-headsets.rules ]' \
    "Headset: headsetcontrol and its udev rules"
klopt 'command -v openrgb >/dev/null && [ -f /usr/lib/udev/rules.d/60-openrgb.rules ] && [ -x /usr/bin/bugos-lighting ] && grep -q -- "--server-host 127.0.0.1" /usr/lib/systemd/user/bugos-openrgb.service && [ -f /usr/lib/systemd/user/bugos-lighting.service ]' \
    "Lighting: openrgb, its udev rules, bugos-lighting and the user services (the server only on 127.0.0.1)"
klopt '[ -f /usr/lib/udev/rules.d/61-bugos-smbus.rules ] && [ -x /usr/libexec/bugos-lighting-root ] && grep -q "<action id=\"org.bugos.lighting.smbus-on\">" /usr/share/polkit-1/actions/org.bugos.lighting.policy && [ ! -e /etc/bugos/lighting-smbus ]' \
    "Lighting: the memory and motherboard buses (SMBus) are root's until Lighting is turned on (61-bugos-smbus.rules, bugos-lighting-root)"
klopt '! rpm -q akmod-openrgb >/dev/null 2>&1 && rpm -q --qf "%{version}" openrgb | grep -qv "^0\.0\.git"' \
    "Lighting: OpenRGB is Fedora's app, not the kernel-module package of the akmods COPR"
klopt '[ "$(systemctl --global is-enabled bugos-openrgb.service 2>/dev/null)" != enabled ] && ! systemctl is-enabled openrgb.service >/dev/null 2>&1' \
    "Lighting: no OpenRGB server runs until you turn Lighting on (neither the user nor the root service)"
# Win+Alt+G and Win+Alt+R belong to Captures alone (Spectacle's Win+Alt+R is removed by style.sh).
bezet="$(grep -l -E "^X-KDE-Shortcuts=(.*[,\\t])?Meta\+Alt\+[GR](,|\\\\t|$)" /usr/share/applications/*.desktop /usr/share/kglobalaccel/*.desktop 2>/dev/null \
         | grep -v -e '/bugos-captures\.desktop$' | tr '\n' ' ')"
klopt '[ -z "$bezet" ]' "Captures: no other program has Win+Alt+G or Win+Alt+R ${bezet:+($bezet)}"
# Gaming mouse (Settings > Devices > Mouse and touchpad): ratbagd, D-Bus activated, with the API version bugos_gear.py
# speaks (RATBAG_API); device batteries come from UPower. No system bus in this container, so a private one runs here
# with the image's own policy, and ratbagd is started by hand the way D-Bus would start it.
klopt 'rpm -q libratbag-ratbagd upower >/dev/null' "gaming mouse: libratbag-ratbagd and upower are installed"
klopt 'grep -qx "SystemdService=ratbagd.service" /usr/share/dbus-1/system-services/org.freedesktop.ratbag1.service && [ -f /usr/lib/systemd/system/ratbagd.service ]' \
    "gaming mouse: ratbagd starts through D-Bus (org.freedesktop.ratbag1)"
ratbag_api="$(sed -n 's/^RATBAG_API = \([0-9]*\).*/\1/p' /usr/lib/bugos/python/bugos_gear.py)"
if command -v dbus-daemon >/dev/null && command -v ratbagd >/dev/null && [ ! -S /run/dbus/system_bus_socket ]; then
    mkdir -p /run/dbus
    bus_pid="$(dbus-daemon --system --fork --print-pid 2>/dev/null)"
    ratbagd >/dev/null 2>&1 &
    ratbag_pid=$!
    api=""
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        api="$(busctl --system get-property org.freedesktop.ratbag1 /org/freedesktop/ratbag1 org.freedesktop.ratbag1.Manager APIVersion 2>/dev/null)" && break
        sleep 0.5
    done
    klopt '[ -n "$ratbag_api" ] && [ "$api" = "i $ratbag_api" ]' "gaming mouse: ratbagd reports APIVersion ${api#i } (bugos_gear.py speaks $ratbag_api)"
    kill "$ratbag_pid" 2>/dev/null
    [ -n "$bus_pid" ] && kill "$bus_pid" 2>/dev/null
    rm -f /run/dbus/system_bus_socket /run/dbus/pid
else
    echo "LET OP gaming mouse: no private system bus here (dbus-daemon or ratbagd missing, or a bus already runs); APIVersion not checked"
fi
# Game compatibility in the Store: the data file is optional (the build skips it without GitHub, and the Store then has
# no Games group), but when it is there it must load; the licence texts are always there.
if [ -e /usr/share/bugos/games-compat.json.gz ]; then
    klopt 'PYTHONPATH=/usr/lib/bugos/python python3 -c "import sys, bugos_games_compat as g; d = g.load(); sys.exit(0 if d is not None and len(d.games) > 0 else 1)"' \
        "Store: games-compat.json.gz loads ($(stat -c %s /usr/share/bugos/games-compat.json.gz 2>/dev/null) bytes)"
else
    ok "Store: games-compat.json.gz skipped at build time (no Games group in Store search)"
fi
for f in ODbL-1.0.txt DbCL-1.0.txt AWACY-MIT.txt; do
    klopt '[ -s "/usr/share/licenses/bugos-games-compat/$f" ]' "Store: licence text $f for the game compatibility data"
done

# Office documents: Microsoft's fonts resolve to metric-compatible ones, so .docx/.xlsx keep their line breaks.
klopt 'rpm -q google-carlito-fonts google-crosextra-caladea-fonts >/dev/null' "Office: Carlito and Caladea are installed"
for paar in "Calibri=Carlito" "Cambria=Caladea" "Arial=Liberation Sans" "Times New Roman=Liberation Serif" \
            "Courier New=Liberation Mono"; do
    klopt '[ "$(fc-match -f "%{family[0]}" "${paar%%=*}")" = "${paar#*=}" ]' \
        "Office: fc-match ${paar%%=*} gives ${paar#*=} ($(fc-match -f '%{family[0]}' "${paar%%=*}"))"
done
# Privacy details: the list of connections loads with the image's Python (Settings shows nothing when it does not).
klopt '[ "$(PYTHONPATH=/usr/lib/bugos/python python3 -c "import bugos_config_meer as m; print(len(m.connections()))" 2>/dev/null)" -gt 10 ]' \
    "Privacy: /usr/share/bugos/privacy/connections.json loads in Privacy details"
# Power: the sleep hook is executable, its module imports, it never fails a sleep; tmpfiles creates its state folders.
klopt '[ -x /usr/lib/systemd/system-sleep/bugos-sleep-log ]' "sleep: /usr/lib/systemd/system-sleep/bugos-sleep-log is executable"
klopt 'python3 -I -c "import sys; sys.path.insert(0, \"/usr/lib/bugos/python\"); import bugos_sleep, bugos_power"' \
    "sleep: bugos_sleep and bugos_power import with the image's Python"
klopt 'systemd-tmpfiles --create --prefix=/var/lib/bugos --prefix=/run/bugos >/dev/null 2>&1; [ -d /var/lib/bugos ] && [ -d /run/bugos ]' \
    "sleep: tmpfiles creates /var/lib/bugos and /run/bugos"
klopt '/usr/lib/systemd/system-sleep/bugos-sleep-log pre suspend && /usr/lib/systemd/system-sleep/bugos-sleep-log post suspend' \
    "sleep: bugos-sleep-log pre and post exit 0"
# Console mode (beta, docs/GAME_MODE.md): the session file, the vendored ChimeraOS scripts (MIT, licences kept), the
# backend and its root helper, the user units, and the Start menu entry. Never the default session: zz- sorts last.
for f in /usr/libexec/bugos-console /usr/libexec/bugos-console-root /usr/lib/os-session-select /usr/bin/gamescope-session-plus \
         /usr/bin/steamos-session-select /usr/share/gamescope-session-plus/gamescope-session-plus; do
    klopt '[ "$(stat -c %a "$f" 2>/dev/null)" = 755 ]' "Console mode: $f is executable (0755)"
done
klopt 'grep -qx "Exec=/usr/libexec/bugos-console session" /usr/share/wayland-sessions/zz-bugos-console.desktop && grep -qx "TryExec=/usr/bin/gamescope" /usr/share/wayland-sessions/zz-bugos-console.desktop && [ -x /usr/bin/gamescope ]' \
    "Console mode: zz-bugos-console.desktop starts bugos-console session, and gamescope is installed"
klopt '[ "$(ls /usr/share/wayland-sessions/*.desktop | LC_ALL=C sort | tail -1)" = /usr/share/wayland-sessions/zz-bugos-console.desktop ]' \
    "Console mode: the session sorts last (new users never land in it)"
klopt '[ -f /usr/share/gamescope-session-plus/sessions.d/bugos-steam ] && [ -s /usr/share/gamescope-session-plus/LICENSE.gamescope-session ] && [ -s /usr/share/gamescope-session-plus/LICENSE.gamescope-session-steam ] && [ -s /usr/share/gamescope-session-plus/UPSTREAM ]' \
    "Console mode: the bugos-steam session config, both ChimeraOS licences and UPSTREAM"
for u in bugos-console-bridge.path bugos-console-bridge.service bugos-console-desktop.service bugos-console-login.service \
         bugos-console-switch@.service gamescope-session-plus@.service; do
    klopt '[ -f "/usr/lib/systemd/user/$u" ]' "Console mode: user unit $u"
done
for u in bugos-console-login.service bugos-console-desktop.service; do
    klopt '[ "$(systemctl --global is-enabled "$u" 2>/dev/null)" = enabled ]' "Console mode: $u is enabled for every user"
done
klopt 'grep -q "<action id=\"org.bugos.console.session\">" /usr/share/polkit-1/actions/org.bugos.console.policy && grep -q "<action id=\"org.bugos.console.autostart\">" /usr/share/polkit-1/actions/org.bugos.console.policy && grep -q "<action id=\"org.bugos.console.clear\">" /usr/share/polkit-1/actions/org.bugos.console.policy' \
    "Console mode: polkit actions org.bugos.console.session, org.bugos.console.clear and org.bugos.console.autostart"
klopt 'grep -Eq "^session[[:space:]]+optional[[:space:]]+pam_exec\.so quiet /usr/libexec/bugos-console-root autologin-used" /etc/pam.d/sddm-autologin' \
    "Console mode: SDDM's automatic sign-in uses a session switch up as root (pam_exec in sddm-autologin)"
klopt 'grep -A2 "^account *\[success=2 perm_denied=bad default=2\] *pam_time.so" /etc/pam.d/sddm-autologin | tail -n 1 | grep -Eq "^account +optional +pam_exec\.so quiet /usr/libexec/bugos-console-root autologin-refused$"' \
    "Console mode: ... and takes it back when the sign-in is refused (a child outside the hours)"
klopt '[ -f /usr/share/bugos/console/drm-reset.py ] && [ -f /usr/share/bugos/console/shim/steamos-session-select ] && [ -f /usr/share/bugos/console/shim/dbus-send ]' \
    "Console mode: the display reset and the two Flatpak shims"
klopt 'HOME=/tmp /usr/libexec/bugos-console status --json | jq -e "(.available | type) == \"boolean\" and (.autostart | type) == \"boolean\" and (.reason | type) == \"string\" and (.switching | type) == \"boolean\"" >/dev/null' \
    "Console mode: bugos-console status --json is JSON with available, reason, autostart and switching"
klopt 'systemctl cat sddm.service 2>/dev/null | grep -qx "ExecStartPre=-/usr/libexec/bugos-console-root boot"' \
    "Console mode: sddm.service clears a leftover one-shot sign-in before SDDM starts"
klopt 'desktop-file-validate /usr/share/applications/bugos-console-mode.desktop && grep -qx "TryExec=/var/lib/flatpak/exports/bin/com.valvesoftware.Steam" /usr/share/applications/bugos-console-mode.desktop' \
    "Console mode: bugos-console-mode.desktop (Start menu) is valid and only shows once Steam is installed"
# Troubleshoot and app Advanced options: the root helper and the polkit actions it is started through.
klopt '[ -x /usr/libexec/bugos-troubleshoot-root ]' "Troubleshoot: /usr/libexec/bugos-troubleshoot-root is executable"
klopt '/usr/libexec/bugos-troubleshoot-root >/dev/null 2>&1; [ $? -eq 2 ] && python3 -I -c "import sys; sys.path.insert(0, \"/usr/lib/bugos/python\"); import bugos_network_mounts as n; n.network_mounts()"' \
    "Troubleshoot: the root helper starts (usage, exit 2) and finds bugos_network_mounts"
for actie in org.bugos.troubleshoot.waitonline:troubleshoot org.bugos.troubleshoot.journal:troubleshoot \
             org.bugos.apps.repair:apps org.bugos.printers.clear-queue:printers org.bugos.printers.resume:printers; do
    klopt 'grep -q "<action id=\"${actie%%:*}\"" "/usr/share/polkit-1/actions/org.bugos.${actie#*:}.policy"' \
        "Troubleshoot: polkit action ${actie%%:*}"
done
# Firewall (Settings > Account and privacy > Firewall): the root helper, its polkit actions and the firewalld it drives.
klopt '[ -x /usr/libexec/bugos-firewall-root ]' "Firewall: /usr/libexec/bugos-firewall-root is executable"
klopt '/usr/libexec/bugos-firewall-root >/dev/null 2>&1; [ $? -eq 2 ] && python3 -I -c "import sys; sys.path.insert(0, \"/usr/lib/bugos/python\"); import bugos_firewall as f; assert f.shipped_zone(\"FedoraWorkstation\")"' \
    "Firewall: the root helper starts (usage, exit 2) and bugos_firewall reads the shipped FedoraWorkstation zone"
for actie in listeners phone-link remove-rule restore-defaults; do
    klopt 'grep -q "<action id=\"org.bugos.firewall.$actie\">" /usr/share/polkit-1/actions/org.bugos.firewall.policy' \
        "Firewall: polkit action org.bugos.firewall.$actie"
done
# The screen reader, in your session and on the sign-in screen (bugos-signin-reader, in the sddm account).
klopt '[ -x /usr/bin/orca ] && [ -x /usr/bin/speech-dispatcher ] && [ -x /usr/bin/busctl ] && [ -x /usr/lib64/speech-dispatcher-modules/sd_espeak-ng ]' \
    "Screen reader: Orca, speech-dispatcher and its espeak-ng voice are installed"
for unit in bugos-signin-reader-switch.path bugos-signin-reader-switch.service; do
    klopt '[ "$(systemctl --global is-enabled $unit 2>/dev/null)" = enabled ] && grep -qx ConditionUser=sddm /usr/lib/systemd/user/$unit' \
        "Screen reader: $unit is enabled, for the account of the sign-in screen only"
done
# Phone Link and Nearby sharing (Settings > Mobile devices, Settings > System > Nearby sharing): KDE Connect's daemon
# is in the image, starts only through bugos-phone-link.service, and has its own firewalld service.
klopt '[ -x /usr/bin/kdeconnectd ] && rpm -q kde-connect kdeconnectd fuse-sshfs >/dev/null' \
    "Phone Link: KDE Connect's daemon (kdeconnectd), kde-connect and fuse-sshfs are installed"
klopt '[ "$(systemctl --global is-enabled bugos-phone-link.service 2>/dev/null)" = enabled ]' \
    "Phone Link: bugos-phone-link.service is enabled for every user (it runs only while Phone Link or Nearby sharing is on)"
klopt 'grep -qx "SystemdService=bugos-phone-link.service" /usr/share/dbus-1/services/org.kde.kdeconnect.service && [ "$(grep -c "^SystemdService=" /usr/share/dbus-1/services/org.kde.kdeconnect.service)" = 1 ]' \
    "Phone Link: D-Bus activation of org.kde.kdeconnect goes through bugos-phone-link.service"
klopt 'grep -qx "Hidden=true" /etc/xdg/autostart/org.kde.kdeconnect.daemon.desktop' \
    "Phone Link: KDE Connect's own autostart stays off"
klopt '[ -f /usr/lib/firewalld/services/bugos-phone-link.xml ] && firewall-offline-cmd --info-service=bugos-phone-link 2>/dev/null | grep -q "1714-1764/tcp 1714-1764/udp"' \
    "Phone Link: the firewalld service bugos-phone-link (1714-1764 TCP and UDP) is valid"
klopt '[ -x /usr/bin/bugos-nearby-share ] && [ -x /usr/libexec/bugos-phone-link-agent ] && python3 -I -c "import sys; sys.path.insert(0, \"/usr/lib/bugos/python\"); import bugos_phone_link as p; assert p.available()"' \
    "Nearby sharing: the Share picker and the Phone Link agent are there, and bugos_phone_link finds kdeconnectd"
klopt 'command -v firewall-cmd >/dev/null && command -v ss >/dev/null && command -v nmcli >/dev/null' \
    "Firewall: firewall-cmd, ss and nmcli are installed"
klopt '[ -f /usr/lib/firewalld/zones/FedoraWorkstation.xml ] && ! grep -q "<service name=\"ssh\"/>" /usr/lib/firewalld/zones/FedoraWorkstation.xml' \
    "Firewall: the shipped FedoraWorkstation zone does not allow SSH (build.sh)"
klopt '! grep -q "port=\"1025-65535\"" /usr/lib/firewalld/zones/FedoraWorkstation.xml && grep -q "<service name=\"bugos-steam\"/>" /usr/lib/firewalld/zones/FedoraWorkstation.xml && firewall-offline-cmd --info-service=bugos-steam >/dev/null' \
    "Firewall: ports 1025-65535 are closed by default; Steam on the local network keeps its ports (build.sh)"
# pkexec resolves the program's path (realpath) before it looks for a polkit action: an exec.path that is a symlink
# (/usr/bin/cancel -> cancel.cups, /usr/bin/cupsenable -> cupsaccept) never matches, and pkexec falls back to the
# generic "run as the super user" prompt.
for pad in $(grep -ho 'exec.path">[^<]*' /usr/share/polkit-1/actions/org.bugos.*.policy | sed 's/.*">//' | sort -u); do
    klopt '[ -x "$pad" ] && [ "$(readlink -f "$pad")" = "$pad" ]' "polkit: exec.path $pad is a real program, not a link"
done
# Privacy details lists the LVFS: every enabled fwupd remote on the internet is in connections.json.
for host in $(grep -l '^Enabled=true' /etc/fwupd/remotes.d/*.conf 2>/dev/null | xargs -r grep -ho '^MetadataURI=https://[^/]*' | sed 's|.*//||' | sort -u); do
    klopt 'grep -q "\"$host\"" /usr/share/bugos/privacy/connections.json' "Privacy: fwupd remote $host is listed in Privacy details"
done
klopt 'desktop-file-validate /usr/share/applications/bugos-help.desktop' "Troubleshoot: bugos-help.desktop is valid"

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
# The stable Wine (x.0) from Fedora's release repo, not a development snapshot: MobaXterm hung before its window on
# Wine 11.22 (a deadlock, build.sh). Only when the release repo had no stable Wine (build.sh wrote that down in
# wine-release) may it be another version. No dnf query here: the check also works without internet.
klopt 'v="$(rpm -q --qf "%{VERSION}" wine-core)" && { [[ "$v" =~ ^[0-9]+\.0(\.[0-9]+)?$ ]] && grep -q "^stable $v-" /usr/share/bugos/wine-release || grep -q "^newest" /usr/share/bugos/wine-release; }' \
    "Windows programs: the stable Wine release ($(rpm -q --qf "%{VERSION}" wine-core 2>/dev/null)), not a development snapshot"
# Wine before 12.0 gives dropped files to the program's main window instead of the part under the pointer (MobaXterm then
# gets nothing). build_files/wine-fixes.sh rebuilds user32.dll; Wine 12.0 and later have it right by themselves.
klopt 'for a in i386 x86_64; do grep -aq "Sending WM_DROPFILES: hwnd_drop" "/usr/lib64/wine-wow64/wine/$a-windows/user32.dll" || exit 1; done' \
    "Windows programs: dragged files arrive in the part of the window where you drop them"
# Windows programs get the BugOS file window: wine-fixes.sh rebuilds the files that open Wine's own dialogs and folder
# windows, and they start the chooser and BugOS Files.
klopt 'for a in i386 x86_64; do for f in comdlg32.dll shell32.dll explorer.exe; do grep -aq "/usr/libexec/bugos-wine-chooser\|/usr/bin/bugos-files" "/usr/lib64/wine-wow64/wine/$a-windows/$f" || exit 1; done; done && [ -x /usr/libexec/bugos-wine-chooser ]' \
    "Windows programs: Open, Save and folder windows are those of BugOS Files"
# Games with Proton outside Steam (bugos-exe --game): umu-run from the pinned release, and vulkaninfo for the check
# whether DXVK can run on a real graphics card.
klopt 'umu-run --version 2>&1 | grep -q "umu-launcher version" && command -v vulkaninfo >/dev/null' \
    "Games with Proton: umu-run starts, vulkaninfo is there"
klopt '[ -f /usr/share/plasma/shells/org.kde.plasma.desktop/contents/logout/bugos-aftellen.js ] && [ -f /usr/share/plasma/look-and-feel/org.bugos.desktop/contents/logout/bugos-aftellen.js ]' "uitzetscherm: bugos-aftellen.js staat naast Logout.qml (U088)"
klopt 'fc-list | grep -q "Inter" && fc-list | grep -q "JetBrains Mono"' "letters: Inter en JetBrains Mono geïnstalleerd"
# Taakbalk en bureaublad zonder KDE-bewerkregels (pakket shell).
MAP=/usr/share/plasma/plasmoids/org.kde.desktopcontainment/contents/ui
klopt 'grep -q "plasma/allow_configure_when_locked=false" /etc/xdg/kdeglobals && ! grep -q "unlockedDesktop" /etc/xdg/kdeglobals' "slot: kiosk-sleutel allow_configure_when_locked, niet unlockedDesktop"
klopt 'grep -q BugosBureaubladActies.qml "$MAP/FolderViewLayer.qml" && [ -f "$MAP/BugosBureaubladActies.qml" ]' "bureaubladmenu: BugOS-regels in de mapweergave van KDE"
klopt '! grep -q "Ctrl+Shift+D" "$MAP/main.qml"' "bureaubladmenu: geen Ctrl+Shift+D (KDE's achtergrondvenster)"
klopt 'grep -q "edit mode=false" /etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc && grep -q "RightButton;NoModifier=org.kde.contextmenu" /etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc' "nieuwe gebruikers: bureaubladmenu zonder KDE-regels"
klopt '( for p in kactivitymanagerd_fileitem_linking_plugin tagsfileitemaction kio-admin; do [ -f /usr/lib64/qt6/plugins/kf6/kfileitemaction/$p.so ] && grep -qx "$p=false" /etc/xdg/kservicemenurc || exit 1; done; for p in kdeconnectfileitemaction plasmavaultfileitemaction; do [ ! -f /usr/lib64/qt6/plugins/kf6/kfileitemaction/$p.so ] || grep -qx "$p=false" /etc/xdg/kservicemenurc || exit 1; done )' "bestandsmenu: geen Activiteiten, tags en Openen als beheerder (de plug-ins bestaan en staan uit); KDE Connect (Bestanden heeft eigen Delen) en de kluis zijn weg of staan uit"
klopt '[ ! -e /usr/share/kio/servicemenus/filelight.desktop ]' "bestandsmenu: geen 'Gebruiksstatistieken van schijven bekijken' (Filelight) op mappen"
# Discover en Filelight niet in het startmenu (style.sh, 4c): weg uit het beeld (Discover: pakket store) of verborgen.
# Werkt met en zonder Discover in het beeld. 5b hieronder ziet alleen namen met "Discover" erin, Filelight niet.
klopt '[ ! -f /usr/share/applications/org.kde.discover.desktop ] || grep -qx "NoDisplay=true" /usr/share/applications/org.kde.discover.desktop' "startmenu: geen KDE Discover (weg uit het beeld, of verborgen)"
klopt '[ ! -f /usr/share/applications/org.kde.filelight.desktop ] || grep -qx "NoDisplay=true" /usr/share/applications/org.kde.filelight.desktop' "startmenu: geen Filelight (Bestanden laat zelf zien wat de meeste ruimte inneemt)"
# Firefox is een Flatpak (te verwijderen in de Winkel); het pakket van de basis moet echt weg, anders twee Firefoxen.
klopt '! rpm -q firefox >/dev/null 2>&1' "Firefox: geen pakket in het beeld (Firefox komt als Flatpak)"

klopt '! grep -qE "^(TEMPLATES|PUBLICSHARE)=" /etc/xdg/user-dirs.defaults && grep -q "^DOCUMENTS=" /etc/xdg/user-dirs.defaults'     "thuismap: een nieuwe gebruiker krijgt geen lege mappen Templates en Public (zoals Windows)"
# B243: Fedora starts xdg-user-dirs-update with this unit (and not with its autostart entry), so our condition for it counts; and
# the condition reads what the real program writes.
_moved="$(mktemp -d)"
( export HOME="$_moved" XDG_CONFIG_HOME="$_moved/.config"; xdg-user-dirs-update; /usr/libexec/bugos-folders-ready >/dev/null; echo $?
    xdg-user-dirs-update --set DOCUMENTS "/run/media/x/My \"Data\"/Documents"; /usr/libexec/bugos-folders-ready >/dev/null; echo $? ) >"$_moved/codes" 2>/dev/null
klopt '[ "$(systemctl --global is-enabled xdg-user-dirs.service 2>/dev/null)" = enabled ] && grep -qx "X-systemd-skip=true" /etc/xdg/autostart/xdg-user-dirs.desktop && [ "$(paste -sd " " "$_moved/codes")" = "0 1" ]' \
    "personal folders: one on a drive that is not open yet stays where it is at sign-in ($(paste -sd " " "$_moved/codes"))"
rm -rf "$_moved"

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
# A crash shows the BugOS window (bugos-app-stopped) instead of DrKonqi: our drop-in replaces the program behind
# DrKonqi's socket, and KDE's launcher (the safety net) must be where bugos-crash-launcher looks for it.
klopt '[ -x /usr/libexec/bugos-crash-launcher ] && [ -x /usr/bin/bugos-app-stopped ] && { [ ! -f /usr/lib/systemd/user/drkonqi-coredump-launcher@.service ] || { grep -qx "ExecStart=/usr/libexec/drkonqi-coredump-launcher" /usr/lib/systemd/user/drkonqi-coredump-launcher@.service && [ -x /usr/libexec/drkonqi-coredump-launcher ] && grep -qx "ExecStart=/usr/libexec/bugos-crash-launcher" /usr/lib/systemd/user/drkonqi-coredump-launcher@.service.d/50-bugos.conf; }; }' \
    "crash: BugOS says 'X stopped working' instead of DrKonqi; KDE's launcher is there as the safety net"
# Printing from a Flatpak or GTK app goes through the portal's Print: BugOS's window first, KDE's as the safety net.
klopt '[ -x /usr/bin/bugos-print ] && [ -x /usr/libexec/bugos-portal ] && grep -qx "org.freedesktop.impl.portal.Print=bugosprint;kde;" /etc/xdg-desktop-portal/kde-portals.conf && grep -q "org.freedesktop.impl.portal.Print" /usr/share/xdg-desktop-portal/portals/bugosprint.portal && command -v lp >/dev/null' \
    "print window: the portal asks BugOS (bugos-print, then lp); KDE stays the safety net"
klopt '[ -x /usr/bin/bugos-fotos ] && grep -q "^Name\[nl\]=Foto" /usr/share/applications/bugos-fotos.desktop && grep -q "^image/jpeg=bugos-fotos.desktop" /etc/xdg/kde-mimeapps.list' \
    "startmenu: Foto's is die van BugOS, en een foto opent erin"
klopt '[ -x /usr/bin/bugos-rekenmachine ] && grep -qx "Name\[nl\]=Rekenmachine" /usr/share/applications/bugos-rekenmachine.desktop && [ -L /usr/share/kglobalaccel/bugos-rekenmachine.desktop ] && ! grep -qx org.kde.kcalc /usr/share/bugos/standaard-apps.txt' \
    "startmenu: Rekenmachine is die van BugOS (de rekenmachine-toets opent hem), KCalc komt niet meer vanzelf"
klopt '[ -x /usr/bin/bugos-pdf ] && grep -q "^application/pdf=bugos-pdf.desktop" /etc/xdg/kde-mimeapps.list && python3 -c "from PySide6.QtPdf import QPdfDocument; from PySide6.QtPdfWidgets import QPdfView"' \
    "PDF-lezer: een PDF opent in die van BugOS, en Qt kan PDF's lezen (QtPdf zit in het beeld)"
klopt '[ -x /usr/bin/bugos-uitpakken ] && grep -q "^application/zip=bugos-uitpakken.desktop" /etc/xdg/kde-mimeapps.list && ! grep -qx org.kde.ark /usr/share/bugos/standaard-apps.txt && python3 -c "import sys; sys.path.insert(0, \"/usr/lib/bugos/python\"); import bugos_uitpakken as u; assert u.libarchive() is not None and u.seven_zip()"' \
    "Uitpakken: een zip opent in die van BugOS, libarchive is er (zip, 7z, rar) and 7-Zip (a 7z with a password), Ark komt niet meer vanzelf"
klopt '[ -x /usr/bin/bugos-muziek ] && grep -q "^audio/mpeg=bugos-muziek.desktop" /etc/xdg/kde-mimeapps.list && ! grep -qx org.kde.elisa /usr/share/bugos/standaard-apps.txt && python3 -c "from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput"' \
    "Muziek: een mp3 opent in die van BugOS, QtMultimedia is er (afspelen via GStreamer/FFmpeg), Elisa komt niet meer vanzelf"
klopt '[ -x /usr/bin/bugos-videos ] && grep -q "^video/mp4=bugos-videos.desktop" /etc/xdg/kde-mimeapps.list && ! rpm -q dragon >/dev/null 2>&1 && python3 -c "from PySide6.QtMultimediaWidgets import QVideoWidget"' \
    "Video's: een mp4 opent in die van BugOS, QVideoWidget is er, en geen tweede videospeler (Dragon) in de basis"
klopt 'command -v strace >/dev/null && command -v bwrap >/dev/null' \
    "Quarantine: bwrap for the box and strace for the activity log (what the app tries, what was blocked)"
klopt 'command -v fwupdmgr >/dev/null && [ -s /usr/share/hwdata/pci.ids ] && [ -s /usr/share/hwdata/usb.ids ] && [ -s /usr/share/hwdata/pnp.ids ] && python3 -c "import sys; sys.path.insert(0, \"/usr/lib/bugos/python\"); import bugos_devices as d; d.devices(); assert d.pci_ids(\"0x8086\", \"0x0000\")[0].startswith(\"Intel\")"' \
    "Drivers page: fwupdmgr (firmware updates) and the hwdata id files are in the image, and the device list reads them"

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

# 5c-2. Web links without a default browser (B428): KDE, GTK apps and the portal give them to bugos-open-link, which passes them
#     on to a browser that is on the computer, or asks to get one. Nobody can pick it in a list, and HTML files keep their app.
web_home="$(mktemp -d)"
mkdir -p "$web_home/bin" "$web_home/run" "$web_home/.local/share/applications"
chmod 700 "$web_home/run"
web() {
    env -u XDG_CONFIG_DIRS HOME="$web_home" XDG_RUNTIME_DIR="$web_home/run" XDG_CURRENT_DESKTOP=KDE KDE_FULL_SESSION=true \
        KDE_SESSION_VERSION=6 QT_QPA_PLATFORM=offscreen LC_ALL=C PATH="$web_home/bin:$PATH" timeout 60 dbus-run-session -- bash -c \
        'for f in /etc/xdg/plasma-workspace/env/*.sh; do [ -r "$f" ] && . "$f"; done; "$@"' _ "$@" 2>/dev/null
}
web_apps="$(for m in x-scheme-handler/http x-scheme-handler/https text/html; do web gio mime "$m"; done)"
klopt '[ "$(grep -o "^Default application for .*" <<<"$web_apps" | sed "s/.*: //" | paste -sd" ")" = "bugos-open-link.desktop bugos-open-link.desktop bugos-teksteditor.desktop" ] && [ "$(grep -c bugos-open-link <<<"$web_apps")" = 2 ]' \
    "web links: without a browser they go to bugos-open-link, which no list of apps offers; HTML files open in the Text editor"
printf '#!/bin/sh\necho "$#:$*" >>"%s"\n' "$web_home/got" >"$web_home/bin/new-browser"
chmod +x "$web_home/bin/new-browser"
printf '[Desktop Entry]\nType=Application\nName=New browser\nExec=new-browser %%u\nMimeType=x-scheme-handler/http;x-scheme-handler/https;\nCategories=Network;WebBrowser;\n' \
    >"$web_home/.local/share/applications/org.example.Browser.desktop"
update-desktop-database "$web_home/.local/share/applications"
web bash -c 'kde-open "https://example.org/x?a=1&b=2"; for i in $(seq 100); do [ -s "$HOME/got" ] && break; sleep 0.1; done; sleep 0.5'
klopt '[ "$(cat "$web_home/got" 2>/dev/null)" = "1:https://example.org/x?a=1&b=2" ]' \
    "web links: a browser that was just installed gets them, once, without somebody making it the default ($(cat "$web_home/got" 2>/dev/null))"
web_twice="$(web python3 -c 'import sys; sys.path.insert(0, "/usr/lib/bugos/python")
import bugos_config as bi
rows = {s[0]: [name for _id, name in bi.apps_voor(s[0], "en")] for s in bi.SOORTEN}
assert rows["internet"] == ["New browser"], rows["internet"]
print([(row, names) for row, names in rows.items() if len(names) != len(set(names))])')"
klopt '[ "$web_twice" = "[]" ]' "Settings > Default apps: no program is offered twice, and the new browser is the only one for the web ($web_twice)"

# 5d. A Word document is a zip file inside. Without an office app KDE and the portal then take the app for zip, and Archives
#     shows its parts (B176). The list in /etc/xdg/mimeapps.list must have every such document that this image knows.
documents="$(awk '$2 == "application/zip" && $1 ~ /openxmlformats|ms-visio|apple\.(pages|numbers|keynote)|epub|oxps|xpsdocument/ {print $1}' \
    /usr/share/mime/subclasses | sort -u)"
in_archives=""
for m in $documents; do
    grep -qF "$m=bugos-uitpakken.desktop;org.kde.ark.desktop;" /etc/xdg/mimeapps.list || in_archives="$in_archives $m"
done
klopt '[ "$(echo "$documents" | wc -w)" -gt 10 ] && [ -z "$in_archives" ]' \
    "open with: Word, Excel, PowerPoint, EPUB and other documents do not open in Archives${in_archives:+ (these do:$in_archives)}"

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

# 6b. B518: Photos says that it opens TGA pictures (games, older programs), so every common kind of TGA has to open (build.sh, 5c).
tga="$(python3 - <<'EOF' 2>&1
from PySide6.QtCore import QBuffer, QCoreApplication
from PySide6.QtGui import QImageReader
app = QCoreApplication([])
size = (4).to_bytes(2, "little") + (3).to_bytes(2, "little")
kinds = {   # type and bits per pixel, and 4 x 3 pixels in the colour #102030
    "ordinary": (2, 24, b"\x30\x20\x10" * 12),
    "with transparency": (2, 32, b"\x30\x20\x10\xff" * 12),
    "compressed": (10, 24, b"\x83\x30\x20\x10" * 3),
}
wrong = []
for name, (kind, bits, pixels) in kinds.items():
    for version, end in (1, b""), (2, bytes(8) + b"TRUEVISION-XFILE.\0"):
        buf = QBuffer()
        buf.setData(bytes([0, 0, kind]) + bytes(9) + size + bytes([bits, 0x28 if bits == 32 else 0x20]) + pixels + end)
        buf.open(QBuffer.OpenModeFlag.ReadOnly)
        colour = QImageReader(buf, b"tga").read().pixelColor(1, 1)
        if colour.name() != "#102030":
            wrong.append(f"version {version}, {name}: {colour.name() if colour.isValid() else 'does not open'}")
print("; ".join(wrong))
EOF
)"
klopt '[ -z "$tga" ]' "pictures: a TGA of version 1 and 2 opens, compressed or not ${tga:+($tga)}"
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
    for t in qml-test test_files test_task_manager test_settings test_start_data test_help test_backup test_logout test_edges test_os_settings test_os_apps test_menus test_quickmenu test_store_direct test_game_profiles test_pictures; do
        if (cd "$T" && timeout 300 python3 "tools/$t.py" >"$T/$t.log" 2>&1); then ok "repo-test: $t"; else
            fout "repo-test: $t ($(grep -E '^(FOUT|FAIL)|Error' "$T/$t.log" | head -3 | tr '\n' ' '))"
            grep -qE '^(FOUT|FAIL)|Error' "$T/$t.log" || tail -n 15 "$T/$t.log" | sed 's/^/      | /'
        fi
    done
    for t in test_package test_game_mode test_light_mode test_panel test_exe test_jar test_signed test_windows_start test_os_system; do
        if (cd "$T" && timeout 300 bash "tools/$t.sh" >"$T/$t.log" 2>&1); then ok "repo-test: $t"; else
            fout "repo-test: $t ($(grep -E '^(FOUT|FAIL)' "$T/$t.log" | head -3 | tr '\n' ' '))"
            # Geen FOUT-regel (afgebroken, tijd om)? Dan de laatste regels, anders weet je niet wat er was.
            grep -qE '^(FOUT|FAIL)' "$T/$t.log" || tail -n 15 "$T/$t.log" | sed 's/^/      | /'
        fi
    done
fi

# >>> kde-minder (2026-11-30; dezelfde regels zonder KDE: tools/test_kde_minder.py)
# 8. Zo min mogelijk KDE (docs/STANDALONE.md, 'Wat nog KDE is'), nu in het echte beeld met de echte KDE-programma's.
#    Alles met de mappen van een echte sessie: Fedora's env.sh zet XDG_CONFIG_DIRS op
#    /etc/xdg:/usr/share/kde-settings/kde-profile/default/xdg, en /etc/xdg moet winnen (zoals bij de gio-test in 5c).
#    Een lege thuismap: alleen wat BugOS meegeeft telt, niet wat een gebruiker zelf koos.
sessie_kde() {
    env -u XDG_CONFIG_DIRS -u XDG_CONFIG_HOME HOME="$(mktemp -d)" XDG_CURRENT_DESKTOP=KDE bash -c \
        'for f in /etc/xdg/plasma-workspace/env/*.sh; do [ -r "$f" ] && . "$f"; done; "$@"' _ "$@"
}
# 8a. De KDE-extra's zijn echt weg. De lijst komt uit build.sh zelf (één bron); zonder repo de vaste lijst.
KDE_EXTRA=()
if [ -f "$REPO/build_files/build.sh" ]; then
    eval "$(sed -n '/^KDE_EXTRA=(/,/^)$/p' "$REPO/build_files/build.sh")"
fi
[ "${#KDE_EXTRA[@]}" -gt 0 ] || KDE_EXTRA=(kate kcharselect colord-kde khelpcenter kfind
    kdebugsettings kjournald kinfocenter kwalletmanager5 krdp krfb plasma-vault audiocd-kio kaccounts-providers
    kio-gdrive signon-ui kdenetwork-filesharing plasma-workspace-wallpapers plasma-browser-integration
    kde-inotify-survey)
weg="$(rpm -q "${KDE_EXTRA[@]}" 2>/dev/null | grep -v 'is not installed' | paste -sd, - || true)"
klopt '[ -z "$weg" ]' "KDE-minder: geen KDE-extra's meer in het beeld (${#KDE_EXTRA[@]} pakketten) ${weg:+(nog: $weg)}"
# 8b. kded-modules uit (kded6 leest kded5rc). Bestaat de module nog (zijn pakket blijft), dan moet hij ook echt zo
#     heten: hernoemt KDE hem ooit, dan doet onze regel niets meer, en dat moet deze test zien.
for m in donationmessage devicenotifications kwrited browserintegrationreminder inotify; do
    a="$(sessie_kde kreadconfig6 --file kded5rc --group "Module-$m" --key autoload 2>/dev/null)"
    klopt '[ "$a" = false ]' "KDE-minder: kded-module $m start niet vanzelf (kded5rc autoload=${a:-niets})"
done
for m in donationmessage devicenotifications kwrited; do
    klopt '[ -f "/usr/lib64/qt6/plugins/kf6/kded/$m.so" ]' "KDE-minder: de kded-module $m heet nog zo (anders doet kded5rc niets)"
done
klopt 'strings -el /usr/bin/kded6 | grep -qx kded5rc' "KDE-minder: kded6 leest nog steeds kded5rc (niet kded6rc)"
# 8c. Geluiden en meldingen. --default STANDAARD: dan zie je het verschil tussen 'leeg' (uit) en 'niet ingevuld'.
nr() { sessie_kde kreadconfig6 --file "$1" --group "Event/$2" --key Action --default STANDAARD 2>/dev/null; }
klopt '[ -z "$(nr plasma_workspace.notifyrc startkde)" ] && [ -z "$(nr plasma_workspace.notifyrc exitkde)" ]' \
    "KDE-minder: geen aanmeld- en afmeldgeluid, ook met Fedora's kde-profile in XDG_CONFIG_DIRS"
klopt '[ "$(nr plasma_workspace.notifyrc deviceAdded)" = None ] && [ "$(nr plasma_workspace.notifyrc deviceRemoved)" = None ]' \
    "KDE-minder: geen melding en plopgeluid bij insteken en uittrekken"
klopt '[ "$(nr donationmessage.notifyrc ShowDonationMessage)" = None ]' "KDE-minder: nooit 'Doneer aan KDE'"
klopt '[ "$(nr polkit-kde-authentication-agent-1.notifyrc authenticate)" = None ]' "KDE-minder: geen geluid bij het wachtwoordvenster"
klopt '[ "$(nr networkmanagement.notifyrc NoLongerConnected)" = None ] && [ "$(nr networkmanagement.notifyrc LimitedConnectivity)" = None ] && [ "$(nr networkmanagement.notifyrc CaptivePortal)" = STANDAARD ]' \
    "KDE-minder: geen 'Niet meer verbonden' en 'Beperkte verbinding'; 'Captive portal' (Inloggen) blijft"
# Onze namen moeten bij KDE's eigen gebeurtenissen horen (anders zet de regel niets uit).
ev=""
for paar in plasma_workspace:startkde plasma_workspace:exitkde plasma_workspace:deviceAdded plasma_workspace:deviceRemoved \
    donationmessage:ShowDonationMessage polkit-kde-authentication-agent-1:authenticate \
    networkmanagement:NoLongerConnected networkmanagement:LimitedConnectivity; do
    grep -qx "\[Event/${paar#*:}\]" "/usr/share/knotifications6/${paar%%:*}.notifyrc" 2>/dev/null || ev="$ev $paar"
done
klopt '[ -z "$ev" ]' "KDE-minder: elke stilgezette gebeurtenis bestaat echt in KDE's eigen .notifyrc ${ev}"
# Batterij bijna leeg blijft hoorbaar: geen eigen regel in de config-mappen, en KDE's standaard heeft geluid.
klopt '[ "$(nr powerdevil.notifyrc lowbattery)" = STANDAARD ] && sed -n "/^\[Event\/lowbattery\]/,/^\[/p" /usr/share/knotifications6/powerdevil.notifyrc | grep -q "^Action=.*Sound"' \
    "KDE-minder: 'Batterij bijna leeg' blijft een geluid geven"
# 8d. Geen springend app-pictogram (KWin leest klaunchrc) en de kiosk-regels in kdeglobals.
klopt '[ "$(sessie_kde kreadconfig6 --file klaunchrc --group FeedbackStyle --key BusyCursor)" = false ] && grep -qa klaunchrc /usr/bin/kwin_wayland' \
    "KDE-minder: geen opstartfeedback van KWin naast de aanwijzer (klaunchrc BusyCursor=false)"
mist=""
for a in action/help_contents action/help_whats_this action/help_about_app action/options_configure_keybinding \
    action/options_configure_toolbars action/options_configure_notifications action/help_about_kde run_command; do
    [ "$(sessie_kde kreadconfig6 --file kdeglobals --group "KDE Action Restrictions" --key "$a")" = false ] || mist="$mist $a"
done
klopt '[ -z "$mist" ]' "KDE-minder: kiosk-regels in kdeglobals (Handboek, Wat is dit, Over, Sneltoetsen/Werkbalken/Meldingen instellen, KRunner) ${mist}"
# 8e. KRunner weigert zelf: hij vraagt KAuthorized::authorize("run_command") vóór D-Bus en stopt dan met -1 (255).
#     Op een eigen D-Bus (dbus-run-session): zonder bus stopt KDBusService óók met 255, en dan zegt 255 niets. De
#     tegenproef zonder BugOS' kdeglobals (lege config-map) moet dus NIET 255 geven (hij blijft dan draaien: 124).
#     De bus start zelf niets (geen servicedir). In de tegenproef start krunner wel zelf kactivitymanagerd (los, met
#     setsid, dus buiten zijn procesgroep; gezien in de VM): opruimen() stopt daarna alles met die eigen thuismap.
opruimen() {
    local p
    for p in $(pgrep -u "$(id -u)" 2>/dev/null); do
        grep -qzx "HOME=$1" "/proc/$p/environ" 2>/dev/null && kill "$p" 2>/dev/null
    done
    return 0
}
if command -v krunner >/dev/null && command -v dbus-run-session >/dev/null; then
    bus="$(mktemp -d)"
    printf '%s\n' '<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">' \
        "<busconfig><type>session</type><listen>unix:tmpdir=$bus</listen><auth>EXTERNAL</auth>" \
        '<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>' \
        >"$bus/bus.conf"
    sessie_kde env QT_QPA_PLATFORM=offscreen dbus-run-session --config-file="$bus/bus.conf" -- timeout 20 krunner >/dev/null 2>&1
    kr=$?
    klopt '[ "$kr" = 255 ]' "KDE-minder: krunner stopt meteen (kiosk run_command=false; exit $kr: 255 geweigerd, 124 bleef draaien)"
    leeg="$(mktemp -d)"
    thuis="$(mktemp -d)"
    env HOME="$thuis" XDG_CONFIG_DIRS="$leeg" QT_QPA_PLATFORM=offscreen \
        dbus-run-session --config-file="$bus/bus.conf" -- timeout 8 krunner >/dev/null 2>&1
    tegen=$?
    opruimen "$thuis"
    klopt '[ "$tegen" != 255 ]' "KDE-minder: tegenproef zonder kiosk-regel: krunner stopt dan niet met 255 (exit $tegen)"
else
    echo "LET OP KDE-minder: krunner of dbus-run-session ontbreekt; KRunner niet getest"
fi
# 8f. Het inlogscherm: 'BugOS klassiek', zonder '(Plasma)'.
klopt 'grep -qx "Name=BugOS classic" /usr/share/wayland-sessions/z-bugos-klassiek.desktop && grep -qx "Name\[nl\]=BugOS klassiek" /usr/share/wayland-sessions/z-bugos-klassiek.desktop' \
    "KDE-minder: de klassieke sessie heet 'BugOS klassiek' (zonder '(Plasma)')"
# <<< kde-minder
# >>> sneltoetsen (style.sh kde_sneltoetsen_uit, bugos-panel stap 8; docs/PROGRAMMAS.md "Sneltoetsen zoals in Windows")
# 8. Geen Windows-toets opent nog een KDE-programma. KWin (kglobalaccel 6.8) haalt de standaardtoetsen van programma's
#    uit /usr/share/kglobalaccel (een koppeling naar het .desktop-bestand, of een eigen bestand van het pakket) EN uit
#    elke app in /usr/share/applications met X-KDE-Shortcuts (ook een verborgen app). tools/test_sneltoetsen.py test
#    hetzelfde met een kopie van Spectacle's bestand; hier met het echte beeld.
for f in org.kde.spectacle.desktop org.kde.dolphin.desktop systemsettings.desktop org.kde.plasma.emojier.desktop \
    org.kde.krunner.desktop org.kde.plasma-systemmonitor.desktop; do
    [ -e "/usr/share/applications/$f" ] || continue
    klopt '! grep -q "^X-KDE-Shortcuts=" "/usr/share/applications/$f" && ! grep -qs "^X-KDE-Shortcuts=" "/usr/share/kglobalaccel/$f"' \
        "sneltoetsen: $f heeft geen eigen sneltoetsen meer (BugOS heeft er een eigen app of toets voor)"
done
for f in org.kde.plasma.emojier.desktop org.kde.krunner.desktop org.kde.plasma-systemmonitor.desktop; do
    klopt '[ ! -e "/usr/share/kglobalaccel/$f" ]' "sneltoetsen: /usr/share/kglobalaccel/$f is weg (Win+., Alt+Spatie en Alt+F2, Win+Esc)"
done
# De koppelingen van de BugOS-apps wijzen echt naar een bestand met een sneltoets (een kapotte koppeling: de toets
# doet niets, zonder foutmelding).
for app in bugos-task-manager bugos-files bugos-settings bugos-knip; do
    klopt '[ -f "/usr/share/kglobalaccel/$app.desktop" ] && grep -q "^X-KDE-Shortcuts=." "/usr/share/kglobalaccel/$app.desktop"' \
        "sneltoetsen: /usr/share/kglobalaccel/$app.desktop wijst naar de app, met een sneltoets"
done
# Geen ander programma (van KDE of een ander pakket) heeft nog een toets die bij BugOS hoort of die naar het programma
# moet gaan, op geen van beide plekken. Toetsen staan achter X-KDE-Shortcuts= met komma's of een letterlijke \t ertussen.
bezet="$(python3 - <<'EOF' 2>&1
import glob, os
WINDOWS = {"Meta+R", "Meta+S", "Meta+Up", "Meta+Down", "Print", "Meta+Print", "Shift+Print", "Meta+Shift+S",
           "Meta+Esc", "Meta+.", "Alt+Space", "Alt+F2", "Meta+E", "Meta+I", "Tools"} | {f"Ctrl+F{n}" for n in range(1, 13)}
uit = []
for pad in sorted(glob.glob("/usr/share/kglobalaccel/*.desktop")) + sorted(glob.glob("/usr/share/applications/*.desktop")):
    if os.path.basename(pad).startswith("bugos-"):
        continue
    try:
        regels = open(pad, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        continue
    for regel in regels:
        if regel.startswith("X-KDE-Shortcuts="):
            for toets in regel.split("=", 1)[1].replace("\\t", ",").split(","):
                if toets.strip() in WINDOWS:
                    uit.append(f"{os.path.basename(pad)}: {toets.strip()}")
print(" ".join(uit[:8]))
EOF
)"
klopt '[ -z "$bezet" ]' "sneltoetsen: geen ander programma heeft nog een toets van BugOS ${bezet:+($bezet)}"
# De namen die bugos-panel stap 8 gebruikt, moeten in deze KWin en Plasma bestaan: anders doet die stap stilletjes
# niets (KDE kan een actie een andere naam geven). KWin: gewone tekst in libkwin; Plasma: UTF-16 (QStringLiteral).
# (Window Close: the shell listens to it, for Alt+F4 on the desktop.)
for a in "Window Maximize" "Window Restore" "Window Quick Tile Top" "Window Quick Tile Bottom" "Switch to Desktop %1" \
    "Walk Through Windows" "Window Close"; do
    klopt 'strings -a /usr/lib64/libkwin.so.6 | grep -qxF "$a"' "sneltoetsen: KWin kent de actie '$a'"
done
a="BugOS Task View"
klopt 'grep -qF "name: \"$a\"" /usr/share/kwin/effects/bugos_overview/contents/ui/main.qml' "sneltoetsen: the overview has the action '$a' (Win+Tab)"
for a in "activate application launcher" "show dashboard"; do
    klopt 'strings -a -el /usr/bin/plasmashell | grep -qxF "$a"' "sneltoetsen: Plasma kent de actie '$a'"
done
# The screen reader: the component is the file, the action is the "[Desktop Action ...]" that has the keys (B425).
klopt 'sed -n "/^\[Desktop Action toggleScreenReader\]/,/^\[/p" /usr/share/kglobalaccel/org.kde.screenreader.desktop | grep -q "^X-KDE-Shortcuts=.*Meta+Alt+S"' \
    "sneltoetsen: the screen reader's shortcut is org.kde.screenreader.desktop/toggleScreenReader (Win+Ctrl+Enter is added)"
klopt 'find /usr/lib64/qt6/plugins/kwin -name "*windowview*" -print0 | xargs -0r strings -a -el | grep -qx "ExposeClass"' \
    "sneltoetsen: KWin's vensteroverzicht heet nog Expose, ExposeAll en ExposeClass"
# De test uit de repo, nu met de bash, sed en Qt van het beeld zelf (de kopie van de repo uit stap 7).
if [ -n "${T:-}" ] && [ -f "$T/tools/test_sneltoetsen.py" ]; then
    if (cd "$T" && timeout 300 python3 tools/test_sneltoetsen.py >"$T/test_sneltoetsen.log" 2>&1); then
        ok "repo-test: test_sneltoetsen"
    else
        fout "repo-test: test_sneltoetsen ($(grep -E '^FOUT|Error' "$T/test_sneltoetsen.log" | head -3 | tr '\n' ' '))"
        grep -qE '^FOUT|Error' "$T/test_sneltoetsen.log" || tail -n 15 "$T/test_sneltoetsen.log" | sed 's/^/      | /'
    fi
fi
klopt '[ "$(systemd-analyze cat-config sysctl.d | sed -nE "s/^kernel\.sysrq *= *//p" | tail -1)" = 0 ]' "shortcuts: the kernel leaves Alt + PrtSc to the desktop (B745)"
# <<< sneltoetsen
# --- Vraagvenster (bugos-vraag): de vragen van de scripts in een BugOS-venster, niet meer in KDE's kdialog ---------
# Met de Python en PySide6 van het beeld zelf. In de bouwcontainer is er geen scherm (geen WAYLAND_DISPLAY of DISPLAY):
# dan moet het venster meteen stoppen met code 3 (en nooit blijven wachten), en zet lib.sh de tekst in de terminal.
VRAAG=/usr/libexec/bugos-vraag
klopt '[ -x "$VRAAG" ] && [ "$(head -n 1 "$VRAAG")" = "#!/usr/bin/python3 -I" ]' "vraagvenster: $VRAAG staat er, uitvoerbaar, met python3 -I"
code_vraag="$(env -u WAYLAND_DISPLAY -u DISPLAY XDG_RUNTIME_DIR="$(mktemp -d)" timeout 60 "$VRAAG" fout "Het lukte niet." >/dev/null 2>&1; echo $?)"
klopt '[ "$code_vraag" = 3 ]' "vraagvenster: zonder scherm meteen code 3, met alle onderdelen van het beeld geladen ($code_vraag)"
code_vraag="$(timeout 60 "$VRAAG" onzin "x" >/dev/null 2>&1; echo $?)"
klopt '[ "$code_vraag" = 2 ]' "vraagvenster: verkeerd gebruik geeft code 2 ($code_vraag)"
# Met een (nep)scherm opent het venster en wacht het op een antwoord: timeout stopt het na 8 s (124), zonder Python-fout.
fouten_vraag="$(WAYLAND_DISPLAY=bugos-test QT_QPA_PLATFORM=offscreen timeout 8 "$VRAAG" vraag "Wil je dit?" 2>&1 >/dev/null; echo "code=$?")"
klopt '[[ "$fouten_vraag" == *code=124 ]] && [[ "$fouten_vraag" != *Traceback* ]]' \
    "vraagvenster: met een scherm verschijnt het en wacht het op Ja of Nee (${fouten_vraag:0:300})"
uit_vraag="$(env -u WAYLAND_DISPLAY -u DISPLAY XDG_RUNTIME_DIR="$(mktemp -d)" bash -c '. /usr/share/bugos/lib.sh; fout "Het lukte niet."; vraag "Wil je dit?"; echo "vraag=$?"' 2>&1)"
klopt '[[ "$uit_vraag" == *"Het lukte niet."* ]] && [[ "$uit_vraag" == *vraag=3 ]]' \
    "vraagvenster: lib.sh zonder scherm: fout zegt het in de terminal, vraag is geen Ja (${uit_vraag//$'\n'/ })"
# kdialog blijft alleen in het beeld omdat winetricks hem eist ("kdialog if kdialog else zenity"); BugOS draait
# winetricks altijd met -q (zonder venster). Eist niets hem meer, dan mag hij uit packages.txt: dat melden we.
if rpm -q kdialog >/dev/null 2>&1; then
    eisers="$(rpm -q --whatrequires kdialog --qf '%{NAME}\n' 2>/dev/null | sort -u | paste -sd, -)"
    [ "$eisers" = winetricks ] || echo "LET OP kdialog: nodig voor '${eisers:-niets}' (verwacht: alleen winetricks); BugOS zelf gebruikt hem niet meer"
fi
# De test van het vraagvenster zelf, nu met de PySide6 en de letters van het beeld.
if [ -f "$REPO/tools/test_vraag.py" ]; then
    if (cd "$REPO" && timeout 600 python3 tools/test_vraag.py >"${TMPDIR:-/tmp}/test_vraag.log" 2>&1); then ok "repo-test: test_vraag"; else
        fout "repo-test: test_vraag ($(grep -E '^FOUT|Error' "${TMPDIR:-/tmp}/test_vraag.log" | head -3 | tr '\n' ' '))"
        grep -qE '^FOUT|Error' "${TMPDIR:-/tmp}/test_vraag.log" || tail -n 15 "${TMPDIR:-/tmp}/test_vraag.log" | sed 's/^/      | /'
    fi
fi
# The sign-in page of a hotel network opens in BugOS's own window, also before there is a browser: a small web server plays
# the hotel. --web: Qt's web view has to be in the image (without it the button would open the page in the text editor).
if [ -f "$REPO/tools/test_network_sign_in.py" ]; then
    if (cd "$REPO" && timeout 300 python3 tools/test_network_sign_in.py --web >"${TMPDIR:-/tmp}/test_network_sign_in.log" 2>&1); then ok "repo-test: test_network_sign_in --web"; else
        fout "repo-test: test_network_sign_in --web ($(grep -E '^FAIL|Error' "${TMPDIR:-/tmp}/test_network_sign_in.log" | head -3 | tr '\n' ' '))"
        grep -qE '^FAIL' "${TMPDIR:-/tmp}/test_network_sign_in.log" || tail -n 15 "${TMPDIR:-/tmp}/test_network_sign_in.log" | sed 's/^/      | /'
    fi
fi
klopt 'grep -qx "\[Event/CaptivePortal\]" /usr/share/knotifications6/networkmanagement.notifyrc && strings -a -el /usr/lib64/libKF6Notifications.so.6 | grep -qx x-kde-eventId' \
    "network sign-in: KDE's notification still says CaptivePortal (bugos-shell opens the window for its button)"
# --- [schil] De eigen schil neemt KDE-namen over (shell/: meldingenportaal, Win+P, achtergrond, opstartscherm). --------
# bugos-shell rekent op deze afspraken met KDE- en Fedora-pakketten. Verandert er een (een nieuwe Plasma, een pakket
# eruit), dan zie je het hier en niet pas als meldingen van Firefox weer stil verdwijnen.
# (xdg-desktop-portal leest alleen het eerste kde-portals.conf dat het vindt: dat in /etc gaat voor dat in /usr.)
portaalconf=/etc/xdg-desktop-portal/kde-portals.conf
[ -f "$portaalconf" ] || portaalconf=/usr/share/xdg-desktop-portal/kde-portals.conf
klopt 'grep -q "^org.freedesktop.impl.portal.Notification=plasmanotify" "$portaalconf" && grep -qx "DBusName=org.freedesktop.impl.portal.desktop.plasmanotify" /usr/share/xdg-desktop-portal/portals/plasmanotify.portal' \
    "schil: meldingen van Flatpak-apps gaan naar plasmanotify ($portaalconf), de naam die bugos-shell overneemt"
klopt 'grep -q "version 2 of this interface" /usr/share/dbus-1/interfaces/org.freedesktop.impl.portal.Notification.xml' \
    "schil: het meldingenportaal is nog versie 2 (die spreekt bugos-shell)"
if [ -f /usr/share/kglobalaccel/org.kde.kscreen.desktop ]; then
    klopt 'grep -q "Meta+P" /usr/share/kglobalaccel/org.kde.kscreen.desktop && grep -q "dest=org.kde.kscreen.osdService.*showActionSelector" /usr/share/kglobalaccel/org.kde.kscreen.desktop' \
        "schil: Win+P vraagt org.kde.kscreen.osdService showActionSelector (dan toont bugos-shell de BugOS-schermkeuze)"
else
    fout "schil: /usr/share/kglobalaccel/org.kde.kscreen.desktop is weg (kscreen eruit?): dan moet bugos-shell Win+P zelf bij kglobalaccel aanmelden"
fi
klopt 'command -v kscreen-doctor >/dev/null && command -v kwriteconfig6 >/dev/null' \
    "schil: kscreen-doctor (Win+P) en kwriteconfig6 (Instellingen > Meldingen leert apps kennen) zijn er"
klopt 'grep -q "^Exec=.*plasma_waitforname org.kde.KSplash" /usr/share/dbus-1/services/org.kde.KSplash.service && grep -q "Theme=org.bugos.desktop" /etc/xdg/ksplashrc' \
    "schil: het BugOS-opstartscherm krijgt 'desktop' van bugos-shell (org.kde.KSplash via plasma_waitforname)"
klopt '[ -f /usr/share/bugos/shell/SchermKeuze.qml ] && [ -f /usr/share/bugos/shell/schermkeuze.js ]' "schil: de schermkeuze (Win+P) staat erin"
# The controller overlay (Guide button): its QML, and the joystick nodes are the signed-in user's through systemd's
# uaccess rule (no rule of BugOS's own); steam-devices covers Steam's own controllers.
klopt '[ -f /usr/share/bugos/shell/ControllerOverlay.qml ] && grep -q "ID_INPUT_JOYSTICK" /usr/lib/udev/rules.d/70-uaccess.rules' \
    "shell: the controller overlay is there, and joysticks get uaccess"
# Add my other games to Steam: the backend, and its sign-in service and launch path unit for every user.
klopt '[ -x /usr/libexec/bugos-steam-shortcuts ] && [ "$(systemctl --global is-enabled bugos-steam-shortcuts.service 2>/dev/null)" = enabled ] && [ "$(systemctl --global is-enabled bugos-steam-games.path 2>/dev/null)" = enabled ] && [ -f /usr/lib/systemd/user/bugos-steam-shortcuts-wait.service ]' \
    "Console mode: Add my other games to Steam has its backend, sign-in service, launch path unit and the unit that waits for Steam"
# Window previews on the taskbar (WindowPreview.qml, LiveThumbnail.qml): the live picture needs kpipewire's QML module and
# libtaskmanager's ScreencastingRequest. Without them the previews still work, with the app icon in place of the live picture.
# KWin before 6.8 only streamed a window to a program whose .desktop file lists the screencast protocol; the list stays.
klopt 'grep -q "^X-KDE-Wayland-Interfaces=.*zkde_screencast_unstable_v1" /usr/share/applications/bugos-shell.desktop && [ -f /usr/lib64/qt6/qml/org/kde/pipewire/qmldir ] && grep -rqa ScreencastingRequest /usr/lib64/qt6/qml/org/kde/taskmanager/' \
    "schil: live window thumbnails: KWin's screencast protocol for bugos-shell, org.kde.pipewire (kpipewire) and ScreencastingRequest are there"
klopt '[ -f /usr/share/bugos/shell/WindowPreview.qml ] && [ -f /usr/share/bugos/shell/LiveThumbnail.qml ] && [ -f /usr/share/bugos/shell/AppIcon.qml ]' "schil: the window previews are there"
# Start tokens (shell/src/activation.h): a program that is already open comes to the front when you start it again or click its
# notification or tray icon. They need KF6 WindowSystem, which is optional when the shell is built (Containerfile).
klopt 'grep -qa xdgActivationToken /usr/bin/bugos-shell' "schil: built with start tokens (kf6-kwindowsystem-devel was there)"
# An app can give the path of its icon, often an SVG. 2 kB of that can ask for a billion shapes, so a process of its own draws it, with a
# limit (shell/src/picturereader.h); that needs Qt's SVG plugin. And ../../x is not the name of an icon: KDE's icon loader, which is only
# here, opened that file, and Qt drew it in the shell itself, however long that took (B638).
app="$(mktemp -d)"
printf '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="#00ff00"/></svg>' >"$app/green.svg"
{
    printf '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="64" height="64"><defs><rect id="a0" width="64" height="64" fill="#00ff00"/>'
    for i in $(seq 9); do printf '<g id="a%d">' "$i"; for _ in $(seq 10); do printf '<use xlink:href="#a%d"/>' $((i - 1)); done; printf '</g>'; done
    printf '</defs><use xlink:href="#a9"/></svg>'
} >"$app/billion.svg"
cat >"$app/icons.qml" <<EOF
import QtQuick
Window {
    visible: true
    Repeater {
        model: ["$app/green.svg", "$app/billion.svg", "../../../../../..$app/green", "$app/green.svg"]
        Image {
            required property string modelData
            required property int index
            source: "image://icon/" + encodeURIComponent(modelData)
            sourceSize { width: 64; height: 64 }
            Timer { running: true; interval: 500; onTriggered: parent.grabToImage(r => r.saveToFile("$app/" + parent.index + ".ppm")) }
        }
    }
}
EOF
sessie_kde env QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=kde timeout 20 bugos-shell --geen-dbus --qml "$app/icons.qml" --stop-na 3000 >"$app/log" 2>&1
green() { [ "$(tail -c 3 "$app/$1.ppm" 2>/dev/null | od -An -tu1 | xargs)" = "0 255 0" ]; }
klopt 'green 0 && green 3 && [ -s "$app/1.ppm" ] && ! green 1 && [ -s "$app/2.ppm" ] && ! green 2' \
    "shell: the SVG icon of an app is drawn, not one of a billion shapes and not a file by a name with ../ ($(grep -c "too much work" "$app/log") too much work)"
# The same process reads the kinds of photo that can be any amount of work. A phone makes one of these, so it can be your wallpaper.
QT_QPA_PLATFORM=offscreen python3 - "$app" <<'EOF'
import sys

from PySide6.QtGui import QColor, QImage

photo = QImage(400, 300, QImage.Format.Format_RGB32)
photo.fill(QColor(0, 200, 0))
for kind in ("heic", "avif", "jxl", "tiff"):
    photo.save(f"{sys.argv[1]}/photo.{kind}")
EOF
cat >"$app/photos.qml" <<EOF
import QtQuick
Window {
    visible: true
    Repeater {
        model: ["heic", "avif", "jxl", "tiff"]
        Image {
            required property string modelData
            asynchronous: true
            source: "image://photo/$app/photo." + modelData
            sourceSize { width: 200; height: 150 }
            onStatusChanged: if (status !== Image.Loading) console.warn(modelData, status === Image.Ready ? implicitWidth + "x" + implicitHeight : "not read")
        }
    }
}
EOF
sessie_kde env QT_ASSUME_STDERR_HAS_CONSOLE=1 QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=kde timeout 30 bugos-shell --geen-dbus --qml "$app/photos.qml" --stop-na 5000 >"$app/log" 2>&1
klopt '[ "$(grep -c "200x150$" "$app/log")" -eq 4 ]' "shell: a photo that is a HEIC, AVIF, JPEG XL or TIFF file is read, by the process ($(sed -n "s/^qml: //p" "$app/log" | xargs))"
# The classic desktop when the shell keeps crashing (bugos-schil-of-plasma): KDE's unit and our drop-in together have to allow
# more starts than the wrapper counts, and its window has to be longer than that many starts that hang until TimeoutSec (B336).
unit_value() { cat /usr/lib/systemd/user/plasma-plasmashell.service /usr/lib/systemd/user/plasma-plasmashell.service.d/*.conf | sed -n "s/^$1=\([0-9]*\)\(s\|sec\)\?$/\1/p" | tail -n 1; }
counted="$(sed -n 's/^GRENS=//p' /usr/libexec/bugos-schil-of-plasma)"
window="$(sed -n 's/^VENSTER=//p' /usr/libexec/bugos-schil-of-plasma)"
klopt '[ "$(unit_value StartLimitBurst)" -gt $((counted + 1)) ] && [ "$(unit_value StartLimitIntervalSec)" -ge "$window" ] && [ "$window" -gt $((counted * $(unit_value TimeoutSec))) ]' \
    "schil: systemd allows the starts that bring the classic desktop (limit $(unit_value StartLimitBurst) in $(unit_value StartLimitIntervalSec) s; counted $counted in $window s; a start that hangs takes $(unit_value TimeoutSec) s)"
# Quick menu (bugos-start-data --snel / --zet): the sound output list reads pw-dump and switches with wpctl and
# pw-metadata, the added buttons use rfkill, kde-inhibit under systemd-run, NetworkManager, kscreen-doctor, KWin's
# keyboard layouts and the power profiles on the system bus (tuned-ppd, there is no powerprofilesctl); ip finds the
# connection a hotspot shares, and systemd-cat puts the details of a failed action in the journal.
klopt '(for c in pw-dump pw-metadata wpctl rfkill kde-inhibit systemd-run nmcli kscreen-doctor gdbus ip systemd-cat; do command -v $c >/dev/null || exit 1; done)' \
    "shell: the quick menu's tools are there (pw-dump, pw-metadata, wpctl, rfkill, kde-inhibit, systemd-run, nmcli, kscreen-doctor, gdbus, ip, systemd-cat)"
klopt '[ -f /usr/share/dbus-1/system-services/net.hadess.PowerProfiles.service ]' \
    "shell: the quick menu's Power mode has net.hadess.PowerProfiles on the system bus"
klopt '[ -f /usr/lib/bugos/python/bugos_audio_devices.py ] && [ -f /usr/lib/bugos/python/bugos_quick_tiles.py ]' \
    "shell: the quick menu's sound output and button modules are there"
# --- [schil] einde ----------------------------------------------------------------------------------------------------
# 8. KWin (de vensterbeheerder): de BugOS-vensterwisselaar (Alt+Tab), het voorbeeld bij vastklikken en de rustige
#    effecten uit /etc/xdg/kwinrc. tools/test_kwin_bugos.py controleert dit al zonder KWin; hier met de KWin van het
#    beeld zelf, want een nieuwe KWin kan namen veranderen (en dan valt KWin stil terug op KDE, of meldt het
#    'Window Switcher Broken').
#    - KConfig leest de wisselaar uit /etc/xdg (een lege thuismap, zoals een nieuwe gebruiker);
leeg="$(mktemp -d)"
wissel="$(XDG_CONFIG_HOME="$leeg" kreadconfig6 --file kwinrc --group TabBox --key LayoutName 2>/dev/null)"
klopt '[ "$wissel" = bugos ]' "kwin: een nieuwe gebruiker krijgt de BugOS-wisselaar (TabBox LayoutName=$wissel)"
#    - KPackage (zo zoekt KWin het pakket, soort KWin/WindowSwitcher) vindt het, met main.qml waar KWin die zoekt;
klopt 'HOME="$leeg" kpackagetool6 -t KWin/WindowSwitcher -g -s bugos >/dev/null 2>&1 && [ -s /usr/share/kwin/tabbox/bugos/contents/ui/main.qml ]'     "kwin: het pakket KWin/WindowSwitcher 'bugos' is te vinden (kpackagetool6)"
#    - de onderdelen die de QML gebruikt bestaan: KWin.TabBoxSwitcher en KWin.WindowThumbnail (in libkwin) en Kirigami;
klopt 'grep -aq TabBoxSwitcher /usr/lib64/libkwin.so.6 && grep -aq WindowThumbnail /usr/lib64/libkwin.so.6 && [ -f /usr/lib64/qt6/qml/org/kde/kirigami/qmldir ]'     "kwin: KWin.TabBoxSwitcher, KWin.WindowThumbnail en Kirigami zijn er"
#    - het voorbeeld bij vastklikken: KWin leest nog [Outline] QmlPath, en het bestand staat waar kwinrc het zegt;
rand="$(XDG_CONFIG_HOME="$leeg" kreadconfig6 --file kwinrc --group Outline --key QmlPath 2>/dev/null)"
klopt 'grep -aq QmlPath /usr/lib64/libkwin.so.6 && [ -n "$rand" ] && [ -s "/usr/share/$rand" ]'     "kwin: het BugOS-voorbeeld bij vastklikken staat klaar (Outline QmlPath=$rand)"
#    - Task Manager closes the windows of a program with a KWin script that tells how many there were (bt.sluit_script);
klopt 'grep -aqw callDBus /usr/lib64/libkwin.so.6 && grep -aqw windowList /usr/lib64/libkwin.so.6 && grep -aqw popupWindow /usr/lib64/libkwin.so.6 && grep -aqw managed /usr/lib64/libkwin.so.6' \
    "kwin: what Task Manager's script to close windows uses is still there (callDBus, windowList, popupWindow, managed)"
#    - ... and Set priority gives the systemd unit of a program another weight: your own systemd has to be allowed to;
klopt 'cat /usr/lib/systemd/system/user@.service /usr/lib/systemd/system/user@.service.d/*.conf 2>/dev/null | grep -Eq "^Delegate=(.* )?cpu( |$)"' \
    "Task Manager: your own systemd may divide the processor between programs (user@.service delegates cpu)"
#    - elk effect in [Plugins] bestaat nog in deze KWin (een verkeerde naam zet stilletjes niets uit), en de
#      schermvullende overzichten van KDE staan voor een nieuwe gebruiker echt uit.
onbekend=""
while read -r sleutel; do
    [ -f "/usr/share/kwin/builtin-effects/$sleutel.json" ] || [ -f "/usr/share/kwin/effects/$sleutel/metadata.json" ] ||
        onbekend="$onbekend $sleutel"
done < <(sed -n '/^\[Plugins\]/,/^\[/p' /etc/xdg/kwinrc | grep -o '^[a-z]*Enabled' | sed 's/Enabled$//')
klopt '[ -z "$onbekend" ]' "kwin: alle effecten uit kwinrc bestaan in deze KWin${onbekend:+ (onbekend:$onbekend)}"
# BugOS's own effects (the overview, Snap Assist) also load without a graphics card: KWin still knows this variable, and its
# service is still the one that gets it (B749).
klopt 'grep -aq KWIN_EFFECTS_FORCE_ANIMATIONS /usr/lib64/libkwin.so.6 && [ -f /usr/lib/systemd/user/plasma-kwin_wayland.service ] &&
    grep -qx "Environment=KWIN_EFFECTS_FORCE_ANIMATIONS=1" /usr/lib/systemd/user/plasma-kwin_wayland.service.d/50-bugos-effects.conf' \
    "kwin: the overview and Snap Assist also work without a graphics card"
# They close when the screen locks: that needs Plasma's D-Bus types for QML and the signal of KDE's screen locker (B750).
klopt 'grep -q "/SignalWatcher " /usr/lib64/qt6/qml/org/kde/plasma/workspace/dbus/dbusplugin.qmltypes &&
    grep -aq "signal name=\"AboutToLock\"" /usr/lib64/libKScreenLocker.so.6' \
    "kwin: the overview and Snap Assist hear that the screen locks"
# Settings > Accessibility only shows a setting when this KWin has the effect for it. When Settings looks in the wrong place,
# the settings are gone without a word (B417).
klopt 'PYTHONPATH=/usr/lib/bugos/python python3 -c "import sys, bugos_config as bi; sys.exit(not all(map(bi.kwin_effect, (\"colorblindnesscorrection\", \"invert\", \"systembell\"))))"' \
    "kwin: Settings finds the effects for colour filters, inverted colours and a flash for alerts"
# Settings > Accessibility > On-screen keyboard sets KWin's D-Bus property `mode`, and asks each input device if it is a touch
# screen (`touch`) or a pen (`tabletTool`). With another name in KWin nothing of it works (B416: Settings said "That did not
# work."). In libkwin the names of the properties come after the name of their interface.
names_after() { strings -a /usr/lib64/libkwin.so.6 | grep -xA "$2" "$1"; }
klopt 'names_after org.kde.kwin.VirtualKeyboard 14 | grep -qx mode && [ "$(names_after org.kde.KWin.InputDevice 50 | grep -cxE "touch|tabletTool")" = 2 ]' \
    "kwin: the on-screen keyboard has 'mode', and an input device 'touch' and 'tabletTool', as Settings asks"
uit=""
for e in overview windowview tileseditor windowaperture; do
    [ "$(XDG_CONFIG_HOME="$leeg" kreadconfig6 --file kwinrc --group Plugins --key "${e}Enabled" 2>/dev/null)" = false ] || uit="$uit $e"
done
klopt '[ -z "$uit" ]' "kwin: Overzicht, Vensters presenteren, tegel-editor en vliegende vensters staan uit${uit:+ (aan:$uit)}"
rm -rf "$leeg"
# 8. Opstartscherm (Plymouth, style.sh): het eigen BugOS-thema 'bugos' is de standaard en zit echt in de initramfs.
#    Daar moet het in: het wachtwoordveld van een versleutelde schijf verschijnt vóór de schijf open is, dus alleen
#    wat in de initramfs staat telt. Valt er iets weg, dan toont Plymouth zijn tekstscherm (dat werkt ook, maar is
#    niet BugOS); text.so en text.plymouth moeten daarom ook mee. Zie tools/plymouth/README.md.
if [ -d /usr/share/plymouth/themes ]; then
    klopt '[ "$(plymouth-set-default-theme 2>/dev/null)" = bugos ]' \
        "opstartscherm: plymouth-set-default-theme zegt bugos ($(plymouth-set-default-theme 2>/dev/null))"
    klopt 'grep -q "^Theme=" /usr/share/plymouth/plymouthd.defaults' \
        "opstartscherm: Fedora's eigen keuze in plymouthd.defaults staat er nog (reserve als bugos niet laadt)"
    klopt '[ -f /usr/lib64/plymouth/two-step.so ]' "opstartscherm: de module two-step is er"
    klopt '[ ! -f /usr/share/plymouth/themes/spinner/keymap-render.png ] || cmp -s /usr/share/plymouth/themes/spinner/keymap-render.png /usr/share/plymouth/themes/bugos/keymap-render.png' \
        "opstartscherm: keymap-render.png komt uit Fedora's spinner (past bij deze Plymouth)"
    PLY_KERNEL="$(find /usr/lib/modules -mindepth 2 -maxdepth 2 -name vmlinuz -printf '%h\n' | xargs -rn1 basename | sort -V | tail -1)"
    PLY_IMG="/usr/lib/modules/$PLY_KERNEL/initramfs.img"
    # Eerst de hele lijst, dan zoeken (zie iso_live/src/build.sh: 'lsinitrd | grep -q' faalt met pipefail).
    PLY_INHOUD="$(lsinitrd "$PLY_IMG" 2>/dev/null || true)"
    ontbreekt=""
    for f in usr/share/plymouth/themes/bugos/bugos.plymouth usr/share/plymouth/themes/bugos/lock.png \
            usr/share/plymouth/themes/bugos/entry.png usr/share/plymouth/themes/bugos/bullet.png \
            usr/share/plymouth/themes/bugos/box.png usr/share/plymouth/themes/bugos/header-image.png \
            usr/share/plymouth/themes/bugos/throbber-0001.png usr/share/plymouth/themes/bugos/keymap-render.png \
            usr/lib64/plymouth/two-step.so usr/lib64/plymouth/text.so usr/share/plymouth/themes/text/text.plymouth; do
        grep -q " $f\$" <<<"$PLY_INHOUD" || ontbreekt="$ontbreekt $f"
    done
    klopt '[ -z "$ontbreekt" ]' "opstartscherm: thema bugos, two-step en het tekstscherm (reserve) staan in de initramfs${ontbreekt:+ (ontbreekt:$ontbreekt)}"
    ply_conf="$(lsinitrd -f etc/plymouth/plymouthd.conf "$PLY_IMG" 2>/dev/null || true)"
    klopt 'grep -qx "Theme=bugos" <<<"$ply_conf"' "opstartscherm: de initramfs start met Theme=bugos"
    # Sharp at the screen's own resolution: the splash waits for the real graphics driver instead of drawing on the
    # firmware's framebuffer (often a lower resolution that the monitor stretches), and shows without delay.
    klopt 'grep -qx "UseSimpledrmNoLuks=0" <<<"$ply_conf" && grep -qx "ShowDelay=0" <<<"$ply_conf"' \
        "boot screen: the initramfs has UseSimpledrmNoLuks=0 and ShowDelay=0"
fi
# 8. (verkenner) 'Toon in map': Firefox, Chrome, VS Code, de KDE-apps en, via het portaal OpenURI.OpenDirectory,
#    Flatpak-apps vragen het aan org.freedesktop.FileManager1 op D-Bus. Dat is BugOS Bestanden (bugos-files --dbus,
#    bugos_files_dbus.py), nooit meer Dolphin van KDE (build.sh, stap 5b).
FM1=/usr/share/dbus-1/services/org.bugos.files.FileManager1.service
aanbieders="$(grep -lsx 'Name=org.freedesktop.FileManager1' /usr/share/dbus-1/services/*.service | xargs -rn1 basename | paste -sd, - || true)"
klopt '[ "$aanbieders" = "$(basename "$FM1")" ]' "Toon in map: alleen BugOS Bestanden biedt org.freedesktop.FileManager1 aan (${aanbieders:-niemand})"
klopt 'grep -qx "Exec=/usr/bin/bugos-files --dbus" "$FM1" && [ -x /usr/bin/bugos-files ]' "Toon in map: D-Bus start /usr/bin/bugos-files --dbus"
klopt '[ ! -e /usr/share/dbus-1/services/org.kde.dolphin.FileManager1.service ] && [ ! -e /usr/lib/systemd/user/plasma-dolphin.service ]' \
    "Toon in map: het D-Bus-bestand van Dolphin en plasma-dolphin.service zijn weg"
# Ook geen systemd-dienst die de naam nog voor zich vraagt (zo deed plasma-dolphin.service het: BusName=).
claim="$(grep -lsx 'BusName=org.freedesktop.FileManager1' /usr/lib/systemd/user/*.service | paste -sd, - || true)"
klopt '[ -z "$claim" ]' "Toon in map: geen systemd-dienst met BusName=org.freedesktop.FileManager1 ${claim:+($claim)}"
# Mappen openen in Bestanden, en Dolphin staat er ook als keuze niet meer bij (Removed Associations in
# /etc/xdg/mimeapps.list). gio leest kde-mimeapps.list en mimeapps.list met de mappen van een echte Plasma-sessie,
# net als bij 5c; en zonder de waarschuwing dat kde-mimeapps.list groepen heeft die daar niet mogen.
thuis_fm1="$(mktemp -d)"
mappen="$(env -u XDG_CONFIG_DIRS HOME="$thuis_fm1" XDG_CURRENT_DESKTOP=KDE LC_ALL=C bash -c \
    'for f in /etc/xdg/plasma-workspace/env/*.sh; do [ -r "$f" ] && . "$f"; done; gio mime inode/directory 2>&1')"
klopt 'echo "$mappen" | grep -q "^Default application for .*: bugos-files.desktop" && ! echo "$mappen" | grep -q dolphin' \
    "Toon in map: mappen openen in Bestanden, en Dolphin staat niet bij de keuzes voor mappen ($(echo "$mappen" | head -1))"
klopt '! echo "$mappen" | grep -q "not permitted here"' "Toon in map: gio leest de mimeapps-bestanden zonder waarschuwing"
# De dienst start echt (op een eigen D-Bus, met de D-Bus-bestanden van het beeld) en kent de drie vragen. De uitvoer
# naar een bestand, niet in $(...): de dienst erft de uitvoer van D-Bus, en $(...) wacht tot alle schrijvers weg zijn.
introspectie="$(mktemp)"
( cd / && HOME="$thuis_fm1" XDG_RUNTIME_DIR="$(mktemp -d)" timeout 60 dbus-run-session -- \
    busctl --user introspect org.freedesktop.FileManager1 /org/freedesktop/FileManager1 org.freedesktop.FileManager1 ) \
    >"$introspectie" 2>&1 </dev/null
klopt '( for m in ShowFolders ShowItems ShowItemProperties; do grep -qE "^\.$m +method +ass " "$introspectie" || exit 1; done )' \
    "Toon in map: D-Bus start de dienst, en busctl ziet ShowFolders, ShowItems en ShowItemProperties"
# De hele test uit de repo, nu met de Qt, Python en D-Bus van Fedora zelf ($T: de kopie van de repo uit stap 7).
if [ -n "${T:-}" ] && [ -f "$T/tools/test_filemanager1.py" ]; then
    if (cd "$T" && timeout 300 python3 tools/test_filemanager1.py >"$T/test_filemanager1.log" 2>&1); then ok "repo-test: test_filemanager1"; else
        fout "repo-test: test_filemanager1 ($(grep -E '^FOUT' "$T/test_filemanager1.log" | head -3 | tr '\n' ' '))"
        grep -q '^FOUT' "$T/test_filemanager1.log" || tail -n 15 "$T/test_filemanager1.log" | sed 's/^/      | /'
    fi
fi

echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
