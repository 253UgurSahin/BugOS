#!/usr/bin/bash
# shellcheck disable=SC2016  # het blok voor dbus-run-session staat bewust tussen enkele aanhalingstekens
# Test van bugos-shell (het echte C++-programma) op een eigen, tijdelijke D-Bus (dbus-run-session):
#  - de meldingendienst (org.freedesktop.Notifications): servergegevens, een melding, sluiten, en 'niet storen';
#  - de Meta-toets: KWin roept org.kde.plasmashell /PlasmaShell activateLauncherMenu aan, en dat lukt;
#  - het meldingenportaal van Flatpak-apps (de naam plasmanotify), jouw keuze per app, even stil (Inhibit);
#  - Win+P (org.kde.kscreen.osdService, zoals de sneltoets van kscreen het vraagt), setWallpaper, en KSplash 'desktop'.
# Er verandert niets aan je computer: een eigen sessiebus, een eigen tijdelijke configuratiemap.
#
#  - het systeemvak (fase 2): systeemvak-test naast bugos-shell (cmake -DBUGOS_TESTS=ON) speelt twee apps met een
#    pictogram en een menu na, op dezelfde soort eigen bus.
#
# Gebruik:  bash tools/test_shell_dbus.sh <pad naar bugos-shell>
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$(realpath "${1:?pad naar bugos-shell}")"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
trap 'rm -rf "$TMP"' EXIT
# A runtime folder of its own. Only one shell runs per folder (bugos-shell.lock), and without a session that folder is
# /tmp/runtime-root: a second run of this test at the same time held the lock, and the shell of this one stopped at once.
mkdir -m 700 "$TMP/run"
export ROOT BIN TMP XDG_RUNTIME_DIR="$TMP/run"

# Nep-programma's die opschrijven wat de schil ze vraagt: kscreen-doctor (Win+P leest de schermen) en kwriteconfig6
# (Instellingen leert een app kennen die een melding gaf). En een nep-app met een .desktop-bestand (het portaal zoekt
# daar de naam van de app). Hier, buiten het blok tussen enkele aanhalingstekens: dan blijven de aanhalingstekens leesbaar.
mkdir -p "$TMP/bin" "$TMP/share/applications"
cat >"$TMP/bin/kscreen-doctor" <<EOF
#!/usr/bin/bash
echo "\$*" >> "$TMP/kscreen.log"
echo '{"outputs": []}'
EOF
cat >"$TMP/bin/kwriteconfig6" <<EOF
#!/usr/bin/bash
echo "\$*" >> "$TMP/kw.log"
EOF
chmod +x "$TMP/bin/kscreen-doctor" "$TMP/bin/kwriteconfig6"
printf '[Desktop Entry]\nType=Application\nName=Voorbeeld\nIcon=org.example.App\nExec=x\n' \
    >"$TMP/share/applications/org.example.App.desktop"
# Een klein beeld (het BugOS-pictogram, 32 px) als bytes in GVariant-tekst, voor een pictogram 'bytes' via het portaal.
BYTES="[byte $(od -An -v -tx1 "$ROOT/branding/png/bugos-icon-32.png" | tr -s ' \n' ' ' | sed 's/^ //; s/ $//; s/ /, 0x/g; s/^/0x/')]"
export BYTES
# Two pictures of 8000 x 8000. A photo that becomes sharper while it loads goes over all its pixels ten times, the other one 20,000 times.
# And a PNG with eight packed texts (there can be 8 MB in each): the shell does not read that itself, it starts a process for it.
python3 - "$TMP" <<'EOF' || exit 1
import struct
import sys
import zlib


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


with open(f"{sys.argv[1]}/texts.png", "wb") as f:
    f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
            + chunk(b"zTXt", b"Comment\0\0" + zlib.compress(b"a text")) * 8
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\xde\x2f\x3e" * 64) * 64)) + chunk(b"IEND", b""))
part = bytes.fromhex
for name, times in (("sharper", 10), ("endless", 20000)):
    with open(f"{sys.argv[1]}/{name}.jpg", "wb") as f:
        f.write(part("ffd8ffdb004300") + b"\1" * 64 + part("ffc2000b081f401f4001011100ffc4001400") + b"\1" + bytes(16)
                + part("ffda0008010100000000") * times + part("ffd9"))
EOF

dbus-run-session -- bash -c '
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
mkdir -p "$TMP/config" "$TMP/data"
export XDG_CONFIG_HOME="$TMP/config" XDG_DATA_HOME="$TMP/data" XDG_DATA_DIRS="$TMP/share" QT_QPA_PLATFORM=offscreen
export BUGOS_ACHTERGROND_PAKKET="$ROOT/system_files/usr/share/wallpapers/bugos"
export PATH="$TMP/bin:$PATH"   # de nep-programma s (zie boven het blok)
# Het opstartscherm (KSplash): kijk mee of de schil setStage desktop stuurt (er is hier geen KSplash: de aanroep
# mislukt, maar dbus-monitor ziet hem wel).
dbus-monitor --session "type=method_call,interface=org.kde.KSplash" >"$TMP/ksplash" 2>&1 &
ksplashmon=$!
"$BIN" --qml "$ROOT/system_files/usr/share/bugos/shell/Shell.qml" --stop-na 15000 >"$TMP/uit" 2>"$TMP/fout" &
pid=$!
for _ in $(seq 100); do
    gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.NameHasOwner org.kde.plasmashell 2>/dev/null | grep -q true && break
    sleep 0.05
done
N="gdbus call --session --dest org.freedesktop.Notifications --object-path /org/freedesktop/Notifications"
klopt "$N --method org.freedesktop.Notifications.GetServerInformation | grep -q BugOS" "meldingen: de dienst is van bugos-shell"
klopt "$N --method org.freedesktop.Notifications.GetCapabilities | grep -q actions" "meldingen: knoppen op een melding kunnen"
gdbus monitor --session --dest org.freedesktop.Notifications >"$TMP/monitor" 2>&1 &
mon=$!
sleep 0.3
id="$($N --method org.freedesktop.Notifications.Notify test 0 "" Kop Tekst "[]" "{}" 5000 | sed -n "s/.*uint32 \([0-9]*\).*/\1/p")"
klopt "[ \"\$id\" -ge 1 ]" "meldingen: Notify geeft een nummer ($id)"
id2="$($N --method org.freedesktop.Notifications.Notify test "$id" "" Kop2 Tekst "[]" "{}" 5000 | sed -n "s/.*uint32 \([0-9]*\).*/\1/p")"
klopt "[ \"\$id2\" = \"\$id\" ]" "meldingen: replaces_id vervangt dezelfde melding"
# An app that gives a pipe as its icon: the shell must not wait for a writer (that froze taskbar, Start and
# notifications). Afterwards a writer opens the pipe once, so a shell that did wait can go on with the other checks.
mkfifo "$TMP/pipe-icon.png"
$N --method org.freedesktop.Notifications.Notify test 0 "$TMP/pipe-icon.png" Pipe Text "[]" "{}" 3000 >/dev/null 2>&1 &
sleep 1
klopt "timeout 3 $N --method org.freedesktop.Notifications.GetServerInformation >/dev/null" \
    "notifications: an icon path to a pipe does not freeze the shell"
timeout 1 bash -c "exec 3>\"$TMP/pipe-icon.png\"" 2>/dev/null
$N --method org.freedesktop.Notifications.CloseNotification "$id" >/dev/null

# --- Meldingen van Flatpak-apps (Firefox) via het meldingenportaal. kde-portals.conf stuurt ze naar plasmanotify; zonder
# plasmashell had niemand die naam en gingen ze stil verloren. De schil neemt hem (alleen als hij het bureaublad is).
heeft() { gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.NameHasOwner "$1" 2>/dev/null | grep -q true; }
for _ in $(seq 40); do heeft org.freedesktop.impl.portal.desktop.plasmanotify && break; sleep 0.05; done
klopt "heeft org.freedesktop.impl.portal.desktop.plasmanotify" "portaal: de naam plasmanotify (van plasmashell) is van de schil"
P="gdbus call --session --dest org.freedesktop.impl.portal.desktop.plasmanotify --object-path /org/freedesktop/portal/desktop"
versie="$($P --method org.freedesktop.DBus.Properties.Get org.freedesktop.impl.portal.Notification version 2>&1)"
klopt "echo \"\$versie\" | grep -q \"uint32 2\"" "portaal: version 2, zoals xdg-desktop-portal 1.22 hem beschrijft ($versie)"
uit1="$($P --method org.freedesktop.impl.portal.Notification.AddNotification org.example.App n1 "{\"title\": <\"Download klaar\">, \"body\": <\"rapport.pdf <is> klaar\">, \"icon\": <(\"themed\", <[\"document-save\"]>)>, \"buttons\": <[{\"label\": <\"Openen\">, \"action\": <\"open\">}]>}" 2>&1)"
klopt "[ \"\$uit1\" = \"()\" ]" "portaal: AddNotification (tekst, pictogram uit het thema, een knop) lukt ($uit1)"
uit2="$($P --method org.freedesktop.impl.portal.Notification.AddNotification org.example.App n2 "{\"title\": <\"Plaatje\">, \"icon\": <(\"bytes\", <$BYTES>)>}" 2>&1)"
klopt "[ \"\$uit2\" = \"()\" ]" "portaal: een pictogram als bytes (versie 1) lukt ook ($uit2)"
klopt "$P --method org.freedesktop.impl.portal.Notification.RemoveNotification org.example.App n2 >/dev/null" "portaal: RemoveNotification lukt"
for _ in $(seq 40); do grep -q org.example.App "$TMP/kw.log" 2>/dev/null && break; sleep 0.05; done
klopt "grep -q \"^--file plasmanotifyrc --group Applications --group org.example.App --key Seen true\$\" \"\$TMP/kw.log\"" \
    "portaal: het kaartje is er (en de app komt in Instellingen > Meldingen, via kwriteconfig6)"
# Jouw keuze in Instellingen > Meldingen (ShowPopups=false voor een app) geldt nu ook in de schil.
printf "[Applications][org.example.Stil]\nShowPopups=false\n" >"$XDG_CONFIG_HOME/plasmanotifyrc"
id4="$($N --method org.freedesktop.Notifications.Notify Stil 0 "" Psst Tekst "[]" "{\"desktop-entry\": <\"org.example.Stil\">}" 0 | sed -n "s/.*uint32 \([0-9]*\).*/\1/p")"
# KDE vraagt elk jaar om te doneren (donationmessage): die komt er niet door.
id5="$($N --method org.freedesktop.Notifications.Notify "Request for Donation" 0 kde-symbolic Doneer Tekst "[]" "{\"x-kde-appname\": <\"donationmessage\">}" 0 | sed -n "s/.*uint32 \([0-9]*\).*/\1/p")"
# Even stil (Inhibit, zoals xdg-desktop-portal-kde bij scherm delen). gdbus stopt meteen na de aanroep: dan houdt het
# stil zijn vanzelf op, en komt het volgende kaartje gewoon (het wordt dus NIET meteen "vervallen").
koekje="$($N --method org.freedesktop.Notifications.Inhibit org.example.App "Scherm delen" "{}" | sed -n "s/.*uint32 \([0-9]*\).*/\1/p")"
klopt "[ \"\${koekje:-0}\" -ge 1 ]" "even stil: Inhibit geeft een nummer ($koekje)"
klopt "$N --method org.freedesktop.Notifications.UnInhibit 9999 >/dev/null" "even stil: UnInhibit met een onbekend nummer geeft geen fout"
sleep 0.3
rm -f "$XDG_CONFIG_HOME/plasmanotifyrc"
id6="$($N --method org.freedesktop.Notifications.Notify test 0 "" "Na het delen" Tekst "[]" "{}" 0 | sed -n "s/.*uint32 \([0-9]*\).*/\1/p")"
# Niet storen (snelmenu): geen kaartje, de app hoort meteen dat de melding vervallen is.
printf "[DoNotDisturb]\nUntil=2999,12,31,0,0,0\n" >"$XDG_CONFIG_HOME/plasmanotifyrc"
id3="$($N --method org.freedesktop.Notifications.Notify test 0 "" Stil Tekst "[]" "{}" 5000 | sed -n "s/.*uint32 \([0-9]*\).*/\1/p")"
sleep 0.5
kill "$mon" 2>/dev/null
klopt "grep -q \"NotificationClosed (uint32 \$id, uint32 3)\" \"\$TMP/monitor\"" "meldingen: CloseNotification sluit hem (reden 3)"
klopt "grep -q \"NotificationClosed (uint32 \$id3, uint32 1)\" \"\$TMP/monitor\"" "meldingen: niet storen: geen kaartje, meteen vervallen"
klopt "grep -q \"NotificationClosed (uint32 \$id4, uint32 1)\" \"\$TMP/monitor\"" "meldingen: deze app staat uit in Instellingen: geen kaartje"
klopt "grep -q \"NotificationClosed (uint32 \$id5, uint32 1)\" \"\$TMP/monitor\"" "meldingen: de vraag van KDE om te doneren komt er niet door"
klopt "[ -n \"\$id6\" ] && ! grep -q \"NotificationClosed (uint32 \$id6, uint32 1)\" \"\$TMP/monitor\"" \
    "even stil: stopt wie het vroeg (gdbus), dan komen kaartjes weer gewoon"
klopt "gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.activateLauncherMenu >/dev/null" \
    "de Meta-toets: activateLauncherMenu werkt"
# Fase 3: de schermmelding bij de volumetoets, zoals het geluid van KDE hem vraagt (org.kde.osdService).
gdbus monitor --session --dest org.kde.plasmashell >"$TMP/osd-monitor" 2>&1 &
osdmon=$!
sleep 0.3
klopt "gdbus call --session --dest org.kde.plasmashell --object-path /org/kde/osdService --method org.kde.osdService.volumeChanged 40 >/dev/null" \
    "OSD: volumeChanged werkt (de volumetoetsen tonen weer iets)"
klopt "gdbus call --session --dest org.kde.plasmashell --object-path /org/kde/osdService --method org.kde.osdService.wifiEnabledChanged false >/dev/null" \
    "OSD: wifiEnabledChanged werkt"
sleep 0.3
kill "$osdmon" 2>/dev/null
klopt "grep -q \"osdProgress (.audio-volume-medium., 40, 100\" \"\$TMP/osd-monitor\"" "OSD: het sein osdProgress (het vergrendelscherm van KDE luistert ernaar)"

# --- Win+P: precies wat de sneltoets van kscreen doet (/usr/share/kglobalaccel/org.kde.kscreen.desktop, Exec=dbus-send ...).
klopt "heeft org.kde.kscreen.osdService" "Win+P: de naam org.kde.kscreen.osdService is van de schil"
klopt "dbus-send --session --type=method_call --print-reply --dest=org.kde.kscreen.osdService /org/kde/kscreen/osdService org.kde.kscreen.osdService.showActionSelector >/dev/null" \
    "Win+P: showActionSelector (zoals de sneltoets het vraagt) werkt"
for _ in $(seq 40); do grep -q -- "-j" "$TMP/kscreen.log" 2>/dev/null && break; sleep 0.05; done
klopt "grep -qx -- \"-j\" \"\$TMP/kscreen.log\"" "Win+P: de BugOS-schermkeuze leest de schermen (kscreen-doctor -j)"
klopt "gdbus call --session --dest org.kde.kscreen.osdService --object-path /org/kde/kscreen/osdService --method org.kde.kscreen.osdService.hideOsd >/dev/null" \
    "Win+P: hideOsd werkt"

# --- Snap layouts: the KWin script asks, and the answer comes when something is chosen or the panel goes away.
# (No single quotes here: this whole part is one single-quoted text.)
SNAP="gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.snapLayouts"
$SNAP "{\"screen\": \"\", \"x\": 300, \"y\": 40, \"pointer\": false}" >"$TMP/snap" 2>&1 & snap=$!
sleep 0.5
klopt "[ ! -s \"\$TMP/snap\" ] && kill -0 $snap" "snap layouts: the script waits while the panel is open"
$SNAP "{\"screen\": \"gone\"}" >"$TMP/snap2" 2>&1
klopt "[ \"\$(tr -dc a-z <\"\$TMP/snap2\")\" = \"\" ] && grep -q , \"\$TMP/snap2\"" "snap layouts: a screen that is not there answers at once with nothing"
wait $snap
klopt "[ \"\$(tr -dc a-z <\"\$TMP/snap\")\" = \"\" ] && grep -q , \"\$TMP/snap\"" "snap layouts: a new question ends the one before it"

# --- Achtergrond instellen vanuit een app (het achtergrondportaal van KDE roept na "Toestaan" setWallpaper aan).
cp "$ROOT/system_files/usr/share/wallpapers/bugos/contents/images/3840x2160.jpg" "$TMP/Vakantie foto.jpg"
klopt "gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.setWallpaper org.kde.image \"{\\\"Image\\\": <\\\"file://\$TMP/Vakantie%20foto.jpg\\\">}\" 0 >/dev/null" \
    "achtergrond: setWallpaper(org.kde.image, {Image: file://...}) werkt"
gekozen="$(head -1 "$XDG_CONFIG_HOME/bugos/achtergrond" 2>/dev/null)"
klopt "case \"\$gekozen\" in \"\$XDG_DATA_HOME/wallpapers/bugos-eigen/Vakantie_foto-\"*.jpg) [ -s \"\$gekozen\" ];; *) false;; esac" \
    "achtergrond: een kopie in wallpapers/bugos-eigen, en die staat in ~/.config/bugos/achtergrond ($gekozen)"
echo geen-beeld >"$TMP/nep.jpg"
klopt "! gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.setWallpaper org.kde.image \"{\\\"Image\\\": <\\\"file://\$TMP/nep.jpg\\\">}\" 0 >/dev/null 2>&1 && [ \"\$(head -1 \"\$XDG_CONFIG_HOME/bugos/achtergrond\")\" = \"\$gekozen\" ]" \
    "achtergrond: iets dat geen beeld is, wordt het niet (een fout, de oude blijft)"
klopt "! gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.setWallpaper org.kde.image \"{\\\"Image\\\": <\\\"file://\$TMP/endless.jpg\\\">}\" 0 >/dev/null 2>&1 && [ \"\$(head -1 \"\$XDG_CONFIG_HOME/bugos/achtergrond\")\" = \"\$gekozen\" ]" \
    "wallpaper: a JPEG that never ends does not become it"
klopt "! gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.setWallpaper org.kde.image \"{\\\"Image\\\": <\\\"https://example.org/x.jpg\\\">}\" 0 >/dev/null 2>&1" \
    "achtergrond: nooit iets van internet"
klopt "gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.setWallpaper org.kde.image \"{\\\"Image\\\": <\\\"file://\$TMP/texts.png\\\">}\" 0 >/dev/null && grep -q \"/bugos-eigen/texts-.*\\.png\" \"\$XDG_CONFIG_HOME/bugos/achtergrond\"" \
    "wallpaper: a picture that can be a lot of work does, a process of its own reads it"
# The portal asks it for every monitor: whoever asks while the photo is being copied gets the same answer.
rm -f "$XDG_DATA_HOME/wallpapers/bugos-eigen/"*
asked=""
for monitor in 0 1; do
    gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell --method org.kde.PlasmaShell.setWallpaper org.kde.image \
        "{\"Image\": <\"file://$TMP/Vakantie%20foto.jpg\">}" "$monitor" >/dev/null & asked="$asked $!"
done
answers=""
for monitor in $asked; do wait "$monitor"; answers="$answers$?"; done
copies="$(find "$XDG_DATA_HOME/wallpapers/bugos-eigen" -type f | wc -l)"
klopt "[ \"\$answers\" = 00 ] && [ \"\$copies\" -eq 1 ] && grep -q \"/bugos-eigen/Vakantie_foto-.*\\.jpg\" \"\$XDG_CONFIG_HOME/bugos/achtergrond\"" \
    "wallpaper: asked for two monitors at once: both get their answer, and there is one copy ($answers, $copies)"

# --- Het opstartscherm: zodra de taakbalk er staat, krijgt KSplash de laatste stap (anders bleef het 40 s staan).
for _ in $(seq 100); do grep -q "string \"desktop\"" "$TMP/ksplash" 2>/dev/null && break; sleep 0.1; done
kill "$ksplashmon" 2>/dev/null
klopt "grep -q \"member=setStage\" \"\$TMP/ksplash\" && grep -q \"string \\\"desktop\\\"\" \"\$TMP/ksplash\"" \
    "opstartscherm: de schil stuurt org.kde.KSplash setStage(desktop) als de taakbalk er staat"
klopt "[ \"\$(grep -c \"member=setStage\" \"\$TMP/ksplash\")\" -eq 1 ]" "opstartscherm: maar één keer"
wait "$pid"
code=$?
klopt "[ $code -eq 0 ] && grep -q \"bugos-shell: OK\" \"\$TMP/uit\"" "bugos-shell liep en stopte netjes (code $code)"
if [ "$fouten" -ne 0 ]; then
    echo "--- stderr van bugos-shell:"
    grep -v "image://icon\|Takenlijst.qml\|taskmanager" "$TMP/fout" | head -20
fi
echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
' || exit 1

# The icon of a file on the desktop, asked for as Bureaublad.qml does (B117). Every starter here has a picture of 32 pixels as its icon;
# one that is not found gets a general icon of the size that was asked for (48), or none at all.
echo "--- the icons of files on the desktop"
mkdir -p "$TMP/desk/Desktop" "$TMP/pictures"
names=("plain" "100% Orange Juice" "50%20off" "C# notes" "What?fill=ffffff" "café & co")
for name in "${names[@]}"; do
    cp "$ROOT/branding/png/bugos-icon-32.png" "$TMP/pictures/$name.png"
    printf '[Desktop Entry]\nType=Application\nIcon=%s\n' "$TMP/pictures/$name.png" >"$TMP/desk/Desktop/$name.desktop"
done
cat >"$TMP/icons.qml" <<EOF
import QtQuick
Window {
    visible: true
    Repeater {
        model: desktopFiles
        Image {
            required property string icon
            required property string fileName
            source: "image://icon/" + encodeURIComponent(icon)
            sourceSize { width: 48; height: 48 }
            Component.onCompleted: console.log("icon " + implicitWidth + " " + fileName)
        }
    }
}
EOF
HOME="$TMP/desk" XDG_CONFIG_HOME="$TMP/desk" QT_QPA_PLATFORM=offscreen \
    timeout 20 "$BIN" --geen-dbus --qml "$TMP/icons.qml" --stop-na 1500 >"$TMP/icons" 2>&1
wrong=0
for name in "${names[@]}"; do
    grep -qxF "qml: icon 32 $name.desktop" "$TMP/icons" || { echo "FOUT  B117: the icon of '$name.desktop'"; wrong=1; }
done
[ "$wrong" -eq 0 ] || { cat "$TMP/icons"; exit 1; }
echo "OK    B117: a file on the desktop gets its own icon, also with a %, a # or a ? in the name of that"

# An app puts its icon into the icon theme itself (a Flatpak in a folder that it exports), and everything asks for it by name: Start, the
# tray, a notification, a file of a kind that the app knows. The icon loaders of KDE and Qt read that file on the thread that asks, here the
# one of the whole desktop: with a small one that asks for minutes of work there was no taskbar and no Start any more (B694).
THEME="$(dirname "$BIN")/libicontheme.so"
if [ -e "$THEME" ]; then
    echo "--- the icons that apps bring into the icon theme"
    python3 - "$TMP/exports/share" <<'EOF' || exit 1
import sys
from pathlib import Path

share = Path(sys.argv[1])
hicolor = share / "icons/hicolor"
places = ("scalable/apps", "scalable/mimetypes")
for place in places:
    (hicolor / place).mkdir(parents=True)
(hicolor / "index.theme").write_text(f"[Icon Theme]\nName=Hicolor\nDirectories={','.join(places)}\n"
                                     + "".join(f"[{place}]\nSize=48\nMinSize=1\nMaxSize=512\nType=Scalable\n" for place in places))
(share / "mime/packages").mkdir(parents=True)
# A square; behind it a billion shapes, for a new Qt, and a thousand times 4000 lines that cross each other, for an older one.
square = '<rect id="a0" width="64" height="64" fill="#00ff00"/>'
shapes = "".join(f'<g id="a{i}">' + f'<use xlink:href="#a{i - 1}"/>' * 10 + "</g>" for i in range(1, 10))
lines = "".join(f"L{i * 7919 % 97} {i % 2 * 99}" for i in range(4000))
shapes += f'<g id="b"><path d="M0 0{lines}" fill="none" stroke="blue" stroke-width="9"/></g>'
heavy = f'<defs>{square}{shapes}</defs>' + '<use xlink:href="#b"/>' * 1000 + '<use xlink:href="#a9"/>'
for app, body in (("good", ""), ("evil", heavy)):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="64" height="64">{body}{square}</svg>'
    (hicolor / f"scalable/apps/org.x.{app}.svg").write_text(svg)
    (hicolor / f"scalable/mimetypes/application-x-{app}.svg").write_text(svg)
    (share / f"mime/packages/org.x.{app}.xml").write_text(
        '<?xml version="1.0"?><mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">'
        f'<mime-type type="application/x-{app}"><comment>x</comment><glob pattern="*.{app}"/></mime-type></mime-info>')
EOF
    asked=(org.x.good org.x.evil org.x.evil.svg org.x.evil-nothere type:application/x-evil org.x.good.svg org.x.good-nothere type:application/x-good)
    cat >"$TMP/theme.qml" <<EOF
import QtQuick
Window {
    visible: true
    Row {
        Repeater {
            model: [$(printf '"%s", ' "${asked[@]}")]
            Image {
                id: icon
                required property string modelData
                required property int index
                source: "image://icon/" + encodeURIComponent(modelData)
                sourceSize { width: 32; height: 32 }
                Timer { running: true; interval: 200; onTriggered: icon.grabToImage(r => r.saveToFile("$TMP/theme" + icon.index + ".ppm")) }
            }
        }
    }
}
EOF
    XDG_DATA_DIRS="$TMP/exports/share:/usr/local/share:/usr/share" QT_QPA_PLATFORM=offscreen \
        timeout 25 env LD_PRELOAD="$THEME" "$BIN" --geen-dbus --qml "$TMP/theme.qml" --stop-na 1500 >"$TMP/theme" 2>&1 && wrong="" || wrong="; the shell stands still"
    for i in "${!asked[@]}"; do
        colour="$(tail -c 3 "$TMP/theme$i.ppm" 2>/dev/null | od -An -tu1 | xargs)"   # of the last pixel
        [[ ${asked[i]} != *good* || $colour = "0 255 0" ]] || wrong="$wrong; ${asked[i]} does not have its icon ('$colour')"
    done
    [ -z "$wrong" ] || { echo "FOUT  B694:${wrong#;}"; head -20 "$TMP/theme"; exit 1; }
    echo "OK    an icon that an app brought into the theme is drawn, by each of its names; one that never ends does not stop the desktop"
    # These rules from close by (shell/test/themeicons_test.cpp).
    QT_QPA_PLATFORM=offscreen "$(dirname "$BIN")/themeicons-test" || exit 1
else
    echo "(no libicontheme.so next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# A shortcut on the desktop to a network drive that is off (B679): whoever asks what it is waits, sometimes for good. No icon showed, and
# as soon as a file arrived the shell stood still: no taskbar, no Start. Here the drive is a folder of silentdrive.cpp.
SILENT="$(dirname "$BIN")/libsilentdrive.so"
if [ -e "$SILENT" ]; then
    echo "--- the desktop with a drive that does not answer"
    mkdir -p "$TMP/home/Desktop/Steam games" "$TMP/home/config" "$TMP/nas/photos" "$TMP/proc/self"
    echo x >"$TMP/home/Desktop/notes.txt"
    ln -s "$TMP/nas/photos" "$TMP/home/Desktop/Holiday photos"
    echo "90 25 0:77 / $TMP/nas rw,nosuid,nodev shared:9 - fuse.sshfs you@nas:/ rw,user_id=1000" >"$TMP/proc/self/mountinfo"
    : >"$TMP/nas.off"
    cat >"$TMP/desktop.qml" <<EOF
import QtQuick
import "file://$ROOT/system_files/usr/share/bugos/shell"
Bureaublad {
    id: desktop
    hoofd: true
    r: QtObject {
        property var o: null
        property bool donker: false
        property bool paneelBoven: false
        property int paneelRuimte: 48
        property real schaal: 1
        property string achtergrondBeeld: ""
        signal hernoemPictogram(string pad)
        function tr(nl, en) { return en }
        function visibleText(text) { return text }
    }
    property int seen: 0
    Timer {
        interval: 100; running: true; repeat: true
        onTriggered: console.log("desktop " + (++desktop.seen) + ": " + Object.keys(desktop.indeling).sort().join(", ") + ".")
    }
}
EOF
    HOME="$TMP/home" XDG_CONFIG_HOME="$TMP/home/config" BUGOS_PROC="$TMP/proc" SILENT_DRIVE="$TMP/nas" LD_PRELOAD="$SILENT" \
        QT_QPA_PLATFORM=offscreen "$BIN" --geen-dbus --qml "$TMP/desktop.qml" --stop-na 6000 >"$TMP/desktop" 2>&1 & pid=$!
    says() { for _ in $(seq 50); do grep -q "^qml: desktop [0-9]*: $1\.\$" "$TMP/desktop" && return 0; sleep 0.1; done; return 1; }
    wrong=""
    says "Holiday photos, Steam games, notes.txt" || wrong="$wrong; the icons do not show"
    echo x >"$TMP/home/Desktop/download.iso"
    says "Holiday photos, Steam games, download.iso, notes.txt" || wrong="$wrong; no icon for a file that arrives"
    count="$(grep -c "^qml: desktop" "$TMP/desktop")"
    sleep 1
    [ "$(grep -c "^qml: desktop" "$TMP/desktop")" -gt "$count" ] || wrong="$wrong; the shell stands still"
    rm "$TMP/nas.off"
    wait "$pid" || wrong="$wrong; it did not stop by itself"
    [ -z "$wrong" ] || { echo "FOUT  B679:${wrong#;}"; grep -v "^qml: desktop" "$TMP/desktop" | head; grep "^qml: desktop" "$TMP/desktop" | tail -2; exit 1; }
    echo "OK    a shortcut to a drive that does not answer: every icon is there, also of a file that arrives, and the shell goes on"
    # What is on the desktop from close by (shell/test/desktopfiles_test.cpp).
    QT_QPA_PLATFORM=offscreen "$(dirname "$BIN")/desktopfiles-test" || exit 1
else
    echo "(no libsilentdrive.so next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# The player chooses the cover of what is playing, and a web page does that for a browser. QML reads whatever comes, to the end, on the one
# thread that reads every photo: after a JPEG that never ends the desktop showed no wallpaper and no picture in a notification (B638).
echo "--- covers from the internet"
cat >"$TMP/web.py" <<'EOF'
import http.server
import sys


class Web(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        try:
            if self.path == "/more":   # an answer without an end
                for _ in range(400):
                    self.wfile.write(bytes(1 << 20))
                print("sent 400 MB", flush=True)
            else:
                with open(sys.argv[1] + self.path, "rb") as f:
                    self.wfile.write(f.read())
        except OSError:
            print("stopped", flush=True)


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
print(web.server_port, flush=True)
web.serve_forever()
EOF
python3 "$TMP/web.py" "$TMP" >"$TMP/web" 2>/dev/null & web=$!
for _ in $(seq 100); do [ -s "$TMP/web" ] && break; sleep 0.05; done
cat >"$TMP/covers.qml" <<EOF
import QtQuick
Window {
    visible: true
    Repeater {
        model: ["http://127.0.0.1:$(head -1 "$TMP/web")/endless.jpg", "http://127.0.0.1:$(head -1 "$TMP/web")/more",
                "http://127.0.0.1:$(head -1 "$TMP/web")/sharper.jpg", "image://photo/$TMP/sharper.jpg?1234",
                "image://photo/$TMP/texts.png", "image://icon/$TMP/texts.png"]
        Image {
            required property string modelData
            required property int index
            asynchronous: true
            sourceSize { width: 48; height: 48 }
            onStatusChanged: console.log("cover " + index + " " + status + " " + implicitWidth)
            Timer { running: true; interval: 500 * parent.index; onTriggered: parent.source = parent.modelData }
        }
    }
}
EOF
QT_QPA_PLATFORM=offscreen timeout 40 "$BIN" --geen-dbus --qml "$TMP/covers.qml" --stop-na 8000 >"$TMP/covers" 2>&1
kill "$web"; wait "$web" 2>/dev/null
wrong=""
grep -qx "qml: cover 0 3 0" "$TMP/covers" || wrong="$wrong; the one that never ends is read"
grep -qx "qml: cover 1 3 0" "$TMP/covers" && grep -qx stopped "$TMP/web" || wrong="$wrong; the answer without an end goes on"
grep -qx "qml: cover 2 1 48" "$TMP/covers" || wrong="$wrong; no cover after that"
grep -qx "qml: cover 3 1 48" "$TMP/covers" || wrong="$wrong; no photo of this computer after that"
grep -qx "qml: cover 4 1 48" "$TMP/covers" && grep -qx "qml: cover 5 1 48" "$TMP/covers" || wrong="$wrong; not the picture that needs a process of its own"
[ -z "$wrong" ] || { echo "FOUT  covers:${wrong#;}"; grep -v Corrupt "$TMP/covers" | head -20; tail -n +2 "$TMP/web"; exit 1; }
echo "OK    a cover that never ends is not read, and the next cover and the photos of the desktop come"
echo "OK    a picture that can be a lot of work is read by another process, as a photo and as an icon"

# The two ways the menus colour an icon: "?fill=" all of it (on a button in the accent colour, so dark in some contrast themes,
# B230) and "?kleur=" only its lines. The icon here has pixels in the colour of a line and in red, in turn.
echo "--- the colour of icons"
{ printf 'P3 32 32 255\n'; for _ in $(seq 512); do printf '22 23 28 222 47 62\n'; done; } >"$TMP/icon.ppm"
cat >"$TMP/colour.qml" <<EOF
import QtQuick
Window {
    visible: true
    Row {
        Repeater {
            model: ["fill", "kleur"]
            Image {
                id: icon
                required property string modelData
                source: "image://icon/$TMP/icon.ppm?" + modelData + "=102030"
                sourceSize { width: 32; height: 32 }
                Timer { running: true; interval: 200; onTriggered: icon.grabToImage(r => r.saveToFile("$TMP/" + icon.modelData + ".ppm")) }
            }
        }
    }
}
EOF
QT_QPA_PLATFORM=offscreen timeout 20 "$BIN" --geen-dbus --qml "$TMP/colour.qml" --stop-na 1500 >"$TMP/colour" 2>&1
two_pixels() { tail -c 6 "$TMP/$1.ppm" 2>/dev/null | od -An -tu1 | xargs; }
if [ "$(two_pixels fill)" != "16 32 48 16 32 48" ] || [ "$(two_pixels kleur)" != "16 32 48 222 47 62" ]; then
    echo "FOUT  the colour of icons: all of it '$(two_pixels fill)', only the lines '$(two_pixels kleur)'"
    cat "$TMP/colour"
    exit 1
fi
echo "OK    an icon gets the colour that a menu asks for: all of it, or only its lines"

# The sounds of notifications (B262). An app plays its sound itself, so while popups are held back the shell has to mute them:
# WirePlumber's rule for "System Sounds", with pw-metadata, as Plasma's notification applet does. Here a stand-in that keeps
# one rule and answers as pw-metadata of PipeWire 1.6; with the file "off" there is no WirePlumber yet.
echo "--- the sounds of notifications while it is quiet"
S="${TMP:?}/sound"
mkdir -p "$S/bin" "$S/config" "$S/state" && mkdir -m 700 "$S/run"
export S
cat >"$S/bin/pw-metadata" <<'EOF'
#!/usr/bin/bash
echo "$*" >>"${S:?}/calls"
[ ! -e "$S/off" ] || exit 0
[ "$1 $2 $3 $4" = "-n route-settings 0 restore.stream.Output/Audio.media.role:Notification" ] || exit 1
echo 'Found "route-settings" metadata 41'
if [ $# -ge 5 ]; then
    [ "$6" = Spa:String:JSON ] || exit 1
    echo "$5" >"$S/rule"
    echo "set property: id:0 key:$4 value:$5 type:$6"
elif [ -s "$S/rule" ]; then
    echo "update: id:0 key:'$4' value:'$(cat "$S/rule")' type:'Spa:String:JSON'"
fi
EOF
chmod +x "$S/bin/pw-metadata"
printf 'import QtQuick\nWindow {}\n' >"$S/empty.qml"
cat >"$S/run.sh" <<'EOF'
set -u
: "${S:?}" "${BIN:?}"   # never without a folder of our own
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2 (the rule: $(cat "$S/rule"))"; fouten=$((fouten + 1)); fi; }
shell() { "$BIN" --qml "$S/empty.qml" --stop-na 120000 >/dev/null 2>>"$S/log" & pid=$!; }
dnd() {   # as KConfig writes it: a new file over the old one
    case "$1" in on) until=2999,12,31,0,0,0 ;; off) until= ;; *) until="$1" ;; esac
    printf '[DoNotDisturb]\nUntil=%s\n' "$until" >"$S/config/new" && mv "$S/config/new" "$S/config/plasmanotifyrc"
}
rule() { for _ in $(seq 100); do [ "$(cat "$S/rule")" = "$1" ] && return 0; sleep 0.1; done; return 1; }
asked() { for _ in $(seq 100); do [ -s "$S/calls" ] && return 0; sleep 0.1; done; return 1; }
MUTED='{"channels":["FL","FR"],"mute":true,"volumes":[0.064,0.064]}'
SOUND='{"channels":["FL","FR"],"mute":false,"volumes":[0.064,0.064]}'

echo '{ "mute": false, "volumes": [ 0.064000, 0.064000 ], "channels": [ "FL", "FR" ] }' >"$S/rule"
shell
dnd on
klopt 'rule "$MUTED"' "do not disturb on: the sounds of notifications are muted, their volume stays as it was"
dnd off
klopt 'rule "$SOUND"' "do not disturb off: the sounds are back"
dnd "$(date -d '+3 seconds' +%Y,%-m,%-d,%-H,%-M,%-S)"
klopt 'rule "$MUTED" && rule "$SOUND"' "do not disturb until a time: muted, and back at that time"
dnd on
rule "$MUTED"
kill -9 "$pid"; wait "$pid" 2>/dev/null
dnd off
shell
klopt 'rule "$SOUND"' "the shell crashed while they were muted, and it is not quiet any more: back when it starts again"
dnd on
rule "$MUTED"
kill "$pid"; wait "$pid" 2>/dev/null
shell
sleep 2
klopt 'rule "$MUTED"' "the shell starts again while do not disturb is on: they stay muted"
dnd off
klopt 'rule "$SOUND"' "and come back when it goes off"
echo '{"mute":true}' >"$S/rule"
: >"$S/calls"
dnd on
klopt asked "do not disturb on: the shell looks whether they are muted already"
sleep 0.5
dnd off
sleep 1
klopt '[ "$(cat "$S/rule")" = "{\"mute\":true}" ]' "muted by yourself, in a mixer: they stay muted"
echo "$SOUND" >"$S/rule"
: >"$S/calls"
touch "$S/off"
dnd on
asked
rm "$S/off"
klopt 'rule "$MUTED"' "WirePlumber starts later than the shell: muted as soon as it is there"
kill "$pid"; wait "$pid" 2>/dev/null
[ "$fouten" -eq 0 ] || head -20 "$S/log"
echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
EOF
PATH="$S/bin:$TMP/bin:$PATH" XDG_CONFIG_HOME="$S/config" XDG_STATE_HOME="$S/state" XDG_RUNTIME_DIR="$S/run" \
    QT_QPA_PLATFORM=offscreen dbus-run-session -- bash "$S/run.sh" || exit 1

# De Windows-toets via kglobalaccel (KWin 6.8): de schil meldt 'plasmashell / activate application launcher' aan met de
# Meta-toets en Alt+F1, en opent het startmenu als kglobalaccel zegt dat hij is ingedrukt (VM-test 2026-11-27).
NEP="$(dirname "$BIN")/kglobalaccel-nep"
if [ -x "$NEP" ]; then
    echo "--- de Windows-toets (kglobalaccel-nep)"
    export NEP
    dbus-run-session -- bash -c '
    fouten=0
    klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
    S="$TMP/sneltoets"
    mkdir -p "$S/config" "$S/bin"
    # Een nep-bugos-start-data: schrijft op wanneer het startmenu zijn gegevens vraagt (zonder argumenten).
    printf "#!/usr/bin/bash\n[ \$# -eq 0 ] && date +%%s.%%N >> \"%s\"\necho {}\n" "$S/gegevens" >"$S/bin/bugos-start-data"
    chmod +x "$S/bin/bugos-start-data"
    export PATH="$S/bin:$PATH" XDG_CONFIG_HOME="$S/config" QT_QPA_PLATFORM=offscreen
    export BUGOS_ACHTERGROND_PAKKET="$ROOT/system_files/usr/share/wallpapers/bugos"
    "$NEP" 7000 >"$S/nep" 2>&1 &
    nep=$!
    for _ in $(seq 100); do grep -q klaar "$S/nep" && break; sleep 0.05; done
    timeout 20 "$BIN" --qml "$ROOT/system_files/usr/share/bugos/shell/Shell.qml" --stop-na 6000 >/dev/null 2>"$S/fout"
    wait "$nep"
    klopt "grep -q \"aanroep doRegister plasmashell|activate application launcher|plasmashell|Activate Application Launcher\" \"\$S/nep\"" \
        "Windows-toets: de schil meldt de sneltoets van Plasma aan bij kglobalaccel"
    klopt "grep -q \"aanroep setShortcutKeys .*\[16777250,0,0,0 150994992,0,0,0\] 2\$\" \"\$S/nep\"" \
        "Windows-toets: met alleen de Meta-toets en Alt+F1 (actief: SetPresent)"
    klopt "grep -q \"aanroep doRegister plasmashell|bugos quick link menu|plasmashell|Quick Link Menu\" \"\$S/nep\"" \
        "Win+X: the shell registers the quick link menu with kglobalaccel"
    klopt "grep -q \"aanroep setShortcutKeys plasmashell|bugos quick link menu.*\[268435544,0,0,0\] 2\$\" \"\$S/nep\"" \
        "Win+X: with Meta+X (active: SetPresent)"
    for row in "bugos quick menu:268435521:Win+A" "bugos notifications:268435534:Win+N" "activate task manager entry 1:268435505:Win+1" "activate task manager entry 9:268435513:Win+9"; do
        IFS=: read -r action code keys <<<"$row"
        klopt "grep -q \"aanroep setShortcutKeys plasmashell|$action|.*\[$code,0,0,0\] 2\$\" \"\$S/nep\"" "$keys: the shell registers it (active: SetPresent)"
    done
    ingedrukt="$(sed -n "s/^ingedrukt //p" "$S/nep")"
    na="$(awk -v t="$ingedrukt" "\$1 > t { n++ } END { print n + 0 }" "$S/gegevens" 2>/dev/null)"
    klopt "[ -n \"\$ingedrukt\" ] && [ \"\$na\" -ge 1 ]" "Windows-toets: ingedrukt, dan gaat het startmenu open (het vraagt zijn gegevens: $na keer)"
    # Alt+F4: KWin does nothing when a desktop or a taskbar has the keyboard (B746), so the shell answers then, and only then.
    printf "import QtQuick\nWindow {\n    property string soort: \"achtergrond\"\n    visible: true\n    width: 90; height: 90\n    Window { id: menu; property string soort: \"midden\"; width: 50; height: 50 }\n    Timer { interval: 1500; running: true; onTriggered: menu.show() }\n    Connections { target: schil; function onCloseKey() { console.warn(\"close key\") } }\n}\n" >"$S/close.qml"
    "$NEP" 4000 >"$S/nep2" 2>&1 &
    nep=$!
    for _ in $(seq 100); do grep -q klaar "$S/nep2" && break; sleep 0.05; done
    timeout 20 "$BIN" --qml "$S/close.qml" --stop-na 3600 >/dev/null 2>"$S/close"
    wait "$nep"
    klopt "[ \"\$(grep -c \"close key\" \"\$S/close\")\" = 1 ]" \
        "Alt+F4 with the keyboard on the desktop: the shell hears it, and not when a menu has it (B746)"
    [ "$fouten" -eq 0 ] || { cat "$S/nep"; grep -v "image://icon\|Takenlijst.qml\|taskmanager" "$S/fout" | head -10; }
    echo "$fouten fout(en)."
    [ "$fouten" -eq 0 ]
    ' || exit 1
else
    echo "(geen kglobalaccel-nep naast bugos-shell: bouw met cmake -DBUGOS_TESTS=ON)"
fi

VAK="$(dirname "$BIN")/systeemvak-test"
if [ -x "$VAK" ]; then
    # An app that is busy for half a minute: in the background, the result is at the end of this script.
    dbus-run-session -- "$VAK" busy >"$TMP/busy" 2>&1 & BUSY=$!
    echo "--- het systeemvak (systeemvak-test)"
    dbus-run-session -- "$VAK" 2>&1 | grep -v "fd limit\|XDG_RUNTIME_DIR"
    [ "${PIPESTATUS[0]}" -eq 0 ] || exit 1
else
    echo "(geen systeemvak-test naast bugos-shell: bouw met cmake -DBUGOS_TESTS=ON)"
fi

# De meldingen van dichtbij (shell/test/meldingen_test.cpp): knoppen van portaal-kaartjes (ActionInvoked, of
# rechtstreeks naar de app), pictogrammen als bytes en als open bestand, jouw keuze per app, even stil, KDE-namen.
MT="$(dirname "$BIN")/meldingen-test"
if [ -x "$MT" ]; then
    echo "--- de meldingen (meldingen-test)"
    dbus-run-session -- "$MT" 2>&1 | grep -v "fd limit\|XDG_RUNTIME_DIR"
    [ "${PIPESTATUS[0]}" -eq 0 ] || exit 1
    dbus-run-session -- "$MT" english 2>&1 | grep -v "fd limit\|XDG_RUNTIME_DIR"
    [ "${PIPESTATUS[0]}" -eq 0 ] || exit 1
else
    echo "(geen meldingen-test naast bugos-shell: bouw met cmake -DBUGOS_TESTS=ON)"
fi

# Opening a program (shell/test/opdracht_test.cpp): it gets the start token of the click, so its open window comes to the
# front. No D-Bus needed.
OT="$(dirname "$BIN")/opdracht-test"
if [ -x "$OT" ]; then
    echo "--- opening a program (opdracht-test)"
    QT_QPA_PLATFORM=offscreen "$OT" || exit 1
else
    echo "(no opdracht-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# Which monitor is the main one (shell/test/outputorder_test.cpp), as KWin tells it: from a stand-in compositor on a socket.
WT="$(dirname "$BIN")/outputorder-test"
if [ -x "$WT" ]; then
    echo "--- the order of the monitors (outputorder-test)"
    "$WT" || exit 1
else
    echo "(no outputorder-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# What you copied stays when the app that you copied from closes (shell/test/clipboard_test.cpp), from the same kind of
# stand-in: which formats are kept, passwords, a program that empties the clipboard itself or does not answer.
CT="$(dirname "$BIN")/clipboard-test"
if [ -x "$CT" ]; then
    echo "--- the clipboard (clipboard-test)"
    "$CT" || exit 1
    printf 'import QtQuick\nWindow {}\n' >"$TMP/window.qml"
    dbus-run-session -- "$CT" "$BIN" "$TMP/window.qml" || exit 1
else
    echo "(no clipboard-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# The wallpaper choice (shell/test/instellingen_test.cpp): with true black (OLED) the black Dot, but only for BugOS's
# own wallpaper; your own photo, the light Dot and other packages stay as they are. No D-Bus needed.
IT="$(dirname "$BIN")/instellingen-test"
if [ -x "$IT" ]; then
    echo "--- the wallpaper choice (instellingen-test)"
    QT_QPA_PLATFORM=offscreen "$IT" "$ROOT/system_files/usr/share/wallpapers/bugos" || exit 1
else
    echo "(no instellingen-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# Recently used in Start (shell/test/appstarts_test.cpp): which systemd units are app starts (Flatpak's own scope for
# Chrome and Steam, Start, Files, KIO), and the UnitNew signal of a stand-in systemd user manager on a private bus.
AT="$(dirname "$BIN")/appstarts-test"
if [ -x "$AT" ]; then
    echo "--- app starts for Recently used (appstarts-test)"
    dbus-run-session -- "$AT" 2>&1 | grep -v "fd limit\|XDG_RUNTIME_DIR"
    [ "${PIPESTATUS[0]}" -eq 0 ] || exit 1
else
    echo "(no appstarts-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# The number and the progress that an app shows on its button of the taskbar (shell/test/launcherentries_test.cpp).
LT="$(dirname "$BIN")/launcherentries-test"
if [ -x "$LT" ]; then
    echo "--- numbers and progress of apps on the taskbar (launcherentries-test)"
    dbus-run-session -- "$LT" 2>&1 | grep -v "fd limit\|XDG_RUNTIME_DIR"
    [ "${PIPESTATUS[0]}" -eq 0 ] || exit 1
else
    echo "(no launcherentries-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# Settings from kdeglobals (shell/test/kdeglobaal_test.cpp): one click to open on the desktop and the length of the
# shell's animations, read at start and followed while the shell runs. No D-Bus needed.
KT="$(dirname "$BIN")/kdeglobaal-test"
if [ -x "$KT" ]; then
    echo "--- settings from kdeglobals (kdeglobaal-test)"
    QT_QPA_PLATFORM=offscreen "$KT" || exit 1
else
    echo "(no kdeglobaal-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

# The controller overlay's input (shell/test/gamepads_test.cpp): the Guide button by press or hold, the D-pad, stick,
# A and B, Steam's games, Close game, and controllers that come and go, on fake evdev devices (FIFOs). No D-Bus needed.
GT="$(dirname "$BIN")/gamepads-test"
if [ -x "$GT" ]; then
    echo "--- the controller overlay's input (gamepads-test)"
    QT_QPA_PLATFORM=offscreen "$GT" || exit 1
else
    echo "(no gamepads-test next to bugos-shell: build with cmake -DBUGOS_TESTS=ON)"
fi

if [ -n "${BUSY:-}" ]; then
    echo "--- a tray app that is busy for half a minute (systeemvak-test busy)"
    wait "$BUSY"; busy=$?
    grep "^OK\|^FOUT" "$TMP/busy"
    [ "$busy" -eq 0 ] || exit 1
fi
