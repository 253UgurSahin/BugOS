#!/usr/bin/bash
# shellcheck disable=SC2016  # de $ in de nep-programma's en controles is bedoeld (wordt later uitgevoerd)
# Test van bugos-theme licht/donker: snel zichtbaar, het trage deel daarna op de achtergrond, en bij snel
# licht-donker-licht wint de laatste keuze.
# Met nep-programma's (plasma-apply-colorscheme, kreadconfig6, kwriteconfig6, gdbus, wine): er verandert niets aan
# je computer. De nep-programma's schrijven elk wat ze doen, met de tijd, in één logboek.
#
# Gebruik:  bash tools/test_theme.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/thuis/.config" "$TMP/kde" "$TMP/thuis/.local/share/bugos/windows" "$TMP/konsole"
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
nep() { printf '#!/usr/bin/bash\n%s\n' "$2" >"$TMP/bin/$1"; chmod +x "$TMP/bin/$1"; }
K="$TMP/kde"
LOG="$TMP/log"
# Konsole-profielen en Wine-kleuren uit deze map (niet die van de computer).
cp "$ROOT/system_files/usr/share/konsole/BugOS.profile" "$ROOT/system_files/usr/share/konsole/BugOSDark.profile" \
    "$ROOT/system_files/usr/share/konsole/BugOSBlack.profile" "$TMP/konsole/"
sed -e "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" -e "s|/usr/share/konsole|$TMP/konsole|g" \
    -e "s|/usr/share/color-schemes|$ROOT/system_files/usr/share/color-schemes|g" \
    "$ROOT/system_files/usr/bin/bugos-theme" >"$TMP/bugos-theme"

# Nep-KDE-instellingen: één bestand per bestand/groep/sleutel.
# (Een volledig pad als bestand, zoals ~/.config/Kvantum/kvantum.kvconfig: de / wordt een _.)
nep kreadconfig6 'f="'"$K"'/${2//\//_}.$4.$6"; [ -f "$f" ] && cat "$f"; exit 0'
nep kwriteconfig6 'echo "$EPOCHREALTIME kwriteconfig6 $*" >>"'"$LOG"'"; f="'"$K"'/${2//\//_}.$4.$6"
if [[ " $* " == *" --delete "* ]]; then rm -f "$f"; else printf "%s" "${!#}" >"$f"; fi'
# Het kleurenschema: op een oudere laptop duurt dit even (NEP_SCHEMA_TIJD).
# NEP_DONKER_TRAAG: donker duurt nog langer (dan zou een oudere keuze voor donker als laatste klaar zijn).
nep plasma-apply-colorscheme 'echo "$EPOCHREALTIME schema-begin $1" >>"'"$LOG"'"; sleep "${NEP_SCHEMA_TIJD:-0}"
[ "$1" = BugOSDark ] && sleep "${NEP_DONKER_TRAAG:-0}"
printf "%s" "$1" >"'"$K"'/kdeglobals.General.ColorScheme"; echo "$EPOCHREALTIME schema-klaar $1" >>"'"$LOG"'"'
nep plasma-apply-desktoptheme 'echo "$EPOCHREALTIME desktoptheme $*" >>"'"$LOG"'"'
nep gdbus 'echo "$EPOCHREALTIME gdbus $*" >>"'"$LOG"'"'
# Wine is traag om op te starten (een paar seconden op een oudere laptop).
nep wine 'echo "$EPOCHREALTIME wine-begin $*" >>"'"$LOG"'"; sleep "${NEP_WINE_TIJD:-0}"; echo "$EPOCHREALTIME wine-klaar" >>"'"$LOG"'"'
nep winepath 'echo "Z:$2"'
printf bugos >"$K/plasmarc.Theme.name"   # al de BugOS-Plasma-stijl: plasma-apply-desktoptheme hoeft niet
printf kvantum >"$K/kdeglobals.KDE.widgetStyle"
printf BugOSLight >"$K/kdeglobals.General.ColorScheme"

# Every bugos-theme run holds a shared lock on this file. Its background parts (Terminal, Wine and the fake programs)
# inherit the file descriptor, so the lock stays held until the last of them has exited.
BEZIG="$TMP/bezig"
: >"$BEZIG"

# Zoals Instellingen het doet (subprocess.run met capture_output): de uitvoer via een pijp, en wachten tot die dicht is.
# Geeft de afsluitcode in $code en de duur in $duur (seconden).
draai() {
    local begin=$EPOCHREALTIME
    HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" LC_ALL=C.UTF-8 \
        flock -s "$BEZIG" bash "$TMP/bugos-theme" "$@" 2>&1 | cat >"$TMP/uit"
    code=${PIPESTATUS[0]}
    duur=$(awk -v a="$begin" -v b="$EPOCHREALTIME" 'BEGIN { printf "%.2f", b - a }')
}
# Los starten (zoals Welkom en het snelmenu): niet wachten.
los() {
    HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" LC_ALL=C.UTF-8 \
        flock -s "$BEZIG" bash "$TMP/bugos-theme" "$1" >"$TMP/uit-$2" 2>&1 &
    eval "pid_$2=$!"
}
# Wait until nothing of bugos-theme is running any more (background parts included), at most 20 s.
# An exclusive lock only succeeds once every run and all its children have let go of the shared one. (Polling with
# pgrep missed the moment a background part starts its successor and exits, which made this test flaky.)
rustig() {
    flock -x -w 20 "$BEZIG" true || echo "WARN  rustig: bugos-theme was still running after 20 s"
}
tijd() { grep " $1" "$LOG" | head -1 | cut -d" " -f1; }
na() { awk -v a="$(tijd "$1")" -v b="$(tijd "$2")" 'BEGIN { exit !(a != "" && b != "" && b + 0 >= a + 0) }'; }
schema() { cat "$K/kdeglobals.General.ColorScheme"; }
profiel() { cat "$K/konsolerc.Desktop Entry.DefaultProfile" 2>/dev/null; }

# ---- 1. Eén keer omzetten: het zichtbare eerst, het trage deel na het afsluiten ---------------------------------
: >"$LOG"
export NEP_SCHEMA_TIJD=0.3 NEP_WINE_TIJD=3
draai donker
klopt '[ "$code" -eq 0 ] && [ "$(schema)" = BugOSDark ]' "donker: gelukt, het kleurenschema is BugOSDark"
klopt 'awk -v d="$duur" "BEGIN { exit !(d < 1.5) }"' \
    "donker: bugos-theme is klaar in $duur s, ook met een trage Wine (3 s) en via een pijp zoals Instellingen"
klopt '! grep -q "wine-begin" "$LOG" && ! grep -q "konsolerc" "$LOG"' \
    "donker: Wine en de Terminal wachten niet vóór het afsluiten (die doen het daarna, los)"
# (Kvantum's own file is written next to it, at the same time: that line can be the first one on a busy computer.)
klopt '[ "$(grep -v "kvantum\.kvconfig" "$LOG" | head -1 | cut -d" " -f2)" = schema-begin ] && na schema-klaar "kwriteconfig6 --file kdeglobals"' \
    "donker: het kleurenschema komt eerst; pas daarna wordt de stijl in kdeglobals geschreven"
klopt 'na "kwriteconfig6 --file kdeglobals --group KDE --key widgetStyle" "gdbus emit" && [ "$(cat "$K/kdeglobals.KDE.widgetStyle")" = kvantum-dark ]' \
    "donker: daarna de stijl (kvantum-dark) en StyleChanged voor open KDE-programma's (A-01)"
rustig
klopt '[ "$(profiel)" = BugOSDark.profile ]' "donker: de Terminal krijgt daarna (op de achtergrond) het donkere profiel"
klopt 'grep -q "wine-begin regedit /S Z:.*donker.reg" "$LOG"' "donker: de Windows-programma's krijgen daarna (op de achtergrond) de donkere kleuren"

# ---- 2. Nog eens Donker: niets opnieuw laten opbouwen -------------------------------------------------------------
: >"$LOG"
NEP_WINE_TIJD=0 draai donker
klopt '[ "$code" -eq 0 ] && ! grep -q "gdbus" "$LOG"' \
    "nog eens donker: geen StyleChanged (alle open programma's hun stijl opnieuw laten opbouwen kost seconden)"
rustig

# ---- 3. Snel licht-donker-licht: de laatste keuze wint -------------------------------------------------------------
: >"$LOG"
export NEP_SCHEMA_TIJD=0.6 NEP_WINE_TIJD=0.3 NEP_DONKER_TRAAG=0.8
los licht a
sleep 0.15
los donker b
sleep 0.15
los licht c
sleep 0.15
los donker d
sleep 0.15
los licht e
wait "$pid_a"; code_a=$?
wait "$pid_b"; code_b=$?
wait "$pid_c"; code_c=$?
wait "$pid_d"; code_d=$?
wait "$pid_e"; code_e=$?
rustig
klopt '[ "$(schema)" = BugOSLight ] && [ "$(cat "$K/kdeglobals.KDE.widgetStyle")" = kvantum ]' \
    "licht-donker-licht-donker-licht: het systeem staat op licht, de laatste keuze ($(schema), $(cat "$K/kdeglobals.KDE.widgetStyle"))"
klopt '[ "$code_a$code_b$code_c$code_d$code_e" = 00000 ]' \
    "snel klikken: geen enkele keuze zegt 'Dat lukte niet' ($code_a$code_b$code_c$code_d$code_e)"
klopt '[ "$(grep -c schema-begin "$LOG")" -le 2 ]' \
    "snel klikken: het kleurenschema hooguit twee keer gezet (die al bezig was en de laatste), niet vijf ($(grep -c schema-begin "$LOG"))"
klopt '[ "$(grep -c schema-begin "$LOG")" -eq "$(grep -c schema-klaar "$LOG")" ] && ! awk "\$2 ~ /schema-/ { if (\$2 == \"schema-begin\" && open) bad = 1; open = (\$2 == \"schema-begin\") } END { exit !bad }" "$LOG"' \
    "snel klikken: nooit twee keer tegelijk het kleurenschema zetten"
klopt '[ "$(grep schema-klaar "$LOG" | tail -1 | cut -d" " -f3)" = BugOSLight ]' "snel klikken: het laatst gezette kleurenschema is dat van de laatste keuze"
klopt '[ "$(profiel)" = BugOS.profile ] && [ "$(grep -c wine-begin "$LOG")" -le 1 ]' \
    "snel klikken: de Terminal volgt de laatste keuze, en Wine start hooguit één keer ($(grep -c wine-begin "$LOG"))"
klopt '[ "$(grep -c "gdbus emit" "$LOG")" -le 2 ]' "snel klikken: StyleChanged hooguit twee keer ($(grep -c "gdbus emit" "$LOG"))"

unset NEP_DONKER_TRAAG

# ---- 4. Een oudere keuze die op het slot wacht, stopt vóór de nieuwste klaar is ------------------------------------
# (Instellingen zet na 'gelukt' zijn eigen kleuren: een oudere die als laatste 'gelukt' zei, gaf het verkeerde thema.)
: >"$LOG"
export NEP_SCHEMA_TIJD=1 NEP_WINE_TIJD=0
los donker f          # bezig (1 s)
sleep 0.2
los licht g           # wacht op f
sleep 0.2
los donker h          # de nieuwste: g is nu overbodig
wait "$pid_g"
g_klaar=$EPOCHREALTIME
wait "$pid_f" "$pid_h"
h_klaar=$EPOCHREALTIME
rustig
klopt 'awk -v g="$g_klaar" -v h="$h_klaar" "BEGIN { exit !(g < h) }" && ! grep -q "schema-begin BugOSLight" "$LOG" && [ "$(schema)" = BugOSDark ]' \
    "een overbodige oudere keuze stopt meteen (zet niets) en is eerder klaar dan de nieuwste"

# ---- 5. Inloggen en een keuze in Welkom tegelijk: de keuze blijft staan ---------------------------------------------
printf BugOSLight >"$K/kdeglobals.General.ColorScheme"
printf kvantum >"$K/kdeglobals.KDE.widgetStyle"
# Een trage eerste keer (plasma-apply-desktoptheme duurt even): intussen kies je Donker in Welkom.
rm -f "$K/plasmarc.Theme.name"
nep plasma-apply-desktoptheme 'echo "$EPOCHREALTIME desktoptheme $*" >>"'"$LOG"'"; sleep 1; printf bugos >"'"$K"'/plasmarc.Theme.name"'
nep flatpak 'exit 0'
# This account already had its first login with true black on by default and turned it off (see 5c).
mkdir -p "$TMP/thuis/.config/bugos" && touch "$TMP/thuis/.config/bugos/zwart-standaard"
: >"$LOG"
export NEP_SCHEMA_TIJD=0.2
los inloggen i
sleep 0.3
los donker j
wait "$pid_i" "$pid_j"
rustig
klopt '[ "$(schema)" = BugOSDark ] && [ "$(cat "$K/kdeglobals.KDE.widgetStyle")" = kvantum-dark ] && [ "$(profiel)" = BugOSDark.profile ]' \
    "inloggen en tegelijk Donker in Welkom: kleuren, stijl en Terminal staan alle drie op donker"

# ---- 5a. Games on a second drive out of the box: Steam, Heroic and Lutris may use /run/media and /var/mnt; once, not
# at every sign-in. Steam does not get the host root (it would see every file and every socket under /run); a sign-in
# that gave it before (marker games-1) takes it back. A Flatpak too old to know host-root still gets the drives.
nep flatpak 'echo "$*" >>"'"$TMP"'/fp-games"'
rm -f "$TMP/fp-games" "$TMP/thuis/.config/bugos/games-1" "$TMP/thuis/.config/bugos/games-2"
touch "$TMP/thuis/.config/bugos/games-1"
draai inloggen
draai inloggen
klopt 'grep -qx "override --user --nofilesystem=host-root --filesystem=/run/media --filesystem=/var/mnt com.valvesoftware.Steam" "$TMP/fp-games" && [ "$(grep -c "com.valvesoftware.Steam" "$TMP/fp-games")" = 1 ] && grep -q "override --user --filesystem=/run/media --filesystem=/var/mnt net.lutris.Lutris" "$TMP/fp-games" && ! grep -q -- "--filesystem=host-root" "$TMP/fp-games"' \
    "games: Steam gets the drives and loses host-root, Heroic and Lutris get the drives; only once"
nep flatpak 'echo "$*" >>"'"$TMP"'/fp-games"; case "$*" in *host-root*) exit 1;; esac; exit 0'
rm -f "$TMP/fp-games" "$TMP/thuis/.config/bugos/games-2"
draai inloggen
klopt 'grep -qx "override --user --filesystem=/run/media --filesystem=/var/mnt com.valvesoftware.Steam" "$TMP/fp-games" && [ -f "$TMP/thuis/.config/bugos/games-2" ]' \
    "games: a Flatpak without host-root still gives Steam the drives"
nep flatpak 'exit 0'

# ---- 5b. True black (OLED): remembered, applied at once in dark, every part follows, and off again ------------------
kv() { cat "$K/_kvantum.kvconfig.General.theme" 2>/dev/null || cat "$K/"*Kvantum_kvantum.kvconfig.General.theme 2>/dev/null; }
export NEP_SCHEMA_TIJD=0 NEP_WINE_TIJD=0
draai donker
rustig
: >"$LOG"
draai zwart aan
rustig
klopt '[ "$code" -eq 0 ] && [ -f "$TMP/thuis/.config/bugos/zwart" ] && [ "$(schema)" = BugOSBlack ]' \
    "true black on (in dark): remembered, and the colour scheme is BugOSBlack right away"
klopt 'grep -q "theme BugOSBlack" "$LOG" && [ "$(profiel)" = BugOSBlack.profile ] && grep -q "wine-begin regedit /S Z:.*zwart.reg" "$LOG"' \
    "true black: Kvantum, the Terminal and Windows programs follow (BugOSBlack, zwart.reg)"
draai status
klopt '[ "$(cat "$TMP/uit")" = donker ]' "true black: 'status' still says donker (it is dark), for everything that asks"
draai variant
klopt '[ "$(cat "$TMP/uit")" = zwart ]' "true black: 'variant' says zwart"
: >"$LOG"
draai zwart uit
rustig
klopt '[ "$code" -eq 0 ] && [ ! -e "$TMP/thuis/.config/bugos/zwart" ] && [ "$(schema)" = BugOSDark ] && [ "$(profiel)" = BugOSDark.profile ]' \
    "true black off (in dark): back to BugOSDark, the Terminal too"
draai licht
rustig
: >"$LOG"
draai zwart aan
klopt '[ "$code" -eq 0 ] && [ "$(schema)" = BugOSLight ] && ! grep -q schema-begin "$LOG"' \
    "true black on while light: only remembered, light stays as it is"
draai donker
rustig
klopt '[ "$(schema)" = BugOSBlack ]' "and picking dark afterwards gives true black"
draai zwart uit
draai licht
rustig

# ---- 5c. True black is on by default: turned on once at the first login, and whoever turns it off keeps it off ----
B="$TMP/thuis/.config/bugos"
rm -f "$B/zwart" "$B/zwart-standaard"
draai donker
rustig
draai inloggen
rustig
klopt '[ -f "$B/zwart" ] && [ -f "$B/zwart-standaard" ] && [ "$(schema)" = BugOSBlack ] && [ "$(profiel)" = BugOSBlack.profile ]' \
    "true black default: the first login turns it on, and in dark the colours and the Terminal go black right away"
draai zwart uit
rustig
draai inloggen
rustig
klopt '[ ! -e "$B/zwart" ] && [ "$(schema)" = BugOSDark ]' "true black default: turned off, it stays off at the next login"
rm -f "$B/zwart-standaard"
draai licht
rustig
draai inloggen
rustig
klopt '[ -f "$B/zwart" ] && [ "$(schema)" = BugOSLight ]' \
    "true black default: in light the first login only remembers it (light stays light)"
draai zwart uit
rustig

# ---- 5d. Contrast themes: they win over light, dark and true black; 'none' goes back to what was chosen -------------
# BugOS's layer for GTK programs is in place, for GTK 3 and 4: the normal one, or the one for contrast themes ("-contrast").
gtk_layer() {
    local v
    for v in 3.0 4.0; do cmp "$ROOT/system_files/usr/share/bugos/gtk/gtk-$v$1.css" "$TMP/thuis/.config/gtk-$v/bugos.css" || return 1; done
}
draai donker
rustig
: >"$LOG"
draai contrast dusk
rustig
klopt '[ "$code" -eq 0 ] && [ "$(schema)" = BugOSContrastDusk ] && [ "$(cat "$B/contrast")" = dusk ] && [ "$(cat "$B/contrast-vorig")" = donker ]' \
    "contrast dusk: the colour scheme is BugOSContrastDusk, and dark is remembered for later"
klopt 'gtk_layer -contrast' "contrast dusk: GTK programs get the layer with a contrast theme's own colours on the accent (B618)"
draai inloggen
rustig
klopt 'gtk_layer -contrast' "contrast dusk: and keep it at the next login"
draai status
klopt '[ "$(cat "$TMP/uit")" = donker ]' "contrast dusk: 'status' says donker (a dark contrast theme)"
draai licht
rustig
klopt '[ "$code" -eq 0 ] && [ "$(schema)" = BugOSContrastDusk ] && [ "$(cat "$B/contrast-vorig")" = licht ]' \
    "light while a contrast theme is on: only remembered, the contrast theme stays"
draai zwart aan
rustig
klopt '[ "$code" -eq 0 ] && [ "$(schema)" = BugOSContrastDusk ] && [ -f "$B/zwart" ]' \
    "true black while a contrast theme is on: only remembered"
draai contrast desert
rustig
klopt '[ "$(schema)" = BugOSContrastDesert ] && [ "$(cat "$B/contrast-vorig")" = licht ]' \
    "contrast desert after dusk: the scheme changes, and the light/dark choice from before is kept"
draai contrast none
rustig
klopt '[ "$code" -eq 0 ] && [ ! -e "$B/contrast" ] && [ "$(schema)" = BugOSLight ]' \
    "contrast none: back to the remembered light theme"
klopt 'gtk_layer ""' "contrast none: GTK programs get their normal layer again"
draai contrast toggle
rustig
klopt '[ "$(schema)" = BugOSContrastDesert ]' "the shortcut (toggle) turns the last contrast theme on again"
draai contrast toggle
rustig
klopt '[ ! -e "$B/contrast" ] && [ "$(schema)" = BugOSLight ]' "and off again"
draai contrast rainbow
klopt '[ "$code" -eq 2 ] && [ "$(schema)" = BugOSLight ]' "an unknown contrast theme: a usage error, nothing changes"
rm -f "$B/contrast-laatst"
draai contrast toggle
rustig
klopt '[ "$(schema)" = BugOSContrastAquatic ]' "the shortcut with no theme chosen yet: Aquatic, as in Windows"
draai contrast none
draai zwart uit
rustig

# ---- 5e. The first sign-in: GTK programs get BugOS's colours at once (B640) ------------------------------------------
# KDE (kded) writes those colours, colors.css, at sign-in and at every notice of a new colour scheme, but only into a folder that
# is there. 'busctl' stands in for it here.
nep busctl '[ "$2 $3 $4 $5 $8" = "emit /kdeglobals org.kde.kconfig.notify ConfigChanged General" ] || exit 0
[ "$(printf "%b" "$(printf "\\\\x%x" "${@:11}")")" = ColorScheme ] || exit 0
echo "$EPOCHREALTIME colours-asked" >>"'"$LOG"'"
for v in 3.0 4.0; do [ ! -d "'"$TMP"'/thuis/.config/gtk-$v" ] || echo "@define-color x #123456;" >"'"$TMP"'/thuis/.config/gtk-$v/colors.css"; done'
gtk_colours() { [ -s "$TMP/thuis/.config/gtk-3.0/colors.css" ] && [ -s "$TMP/thuis/.config/gtk-4.0/colors.css" ]; }
rm -rf "$TMP/thuis/.config/gtk-3.0" "$TMP/thuis/.config/gtk-4.0" "$B/gtk-3.0" "$B/gtk-4.0"
: >"$LOG"
draai inloggen
rustig
klopt 'gtk_layer "" && gtk_colours' \
    "first sign-in, KDE was too early for the colours of GTK programs: it is asked to write them again, for GTK 3 and 4 (B640)"
klopt '[ ! -s "$TMP/uit" ]' "first sign-in: nothing strange in the journal ($(head -c 200 "$TMP/uit"))"
rm -f "$TMP/thuis/.config/gtk-4.0/colors.css"
: >"$LOG"
draai inloggen
rustig
klopt 'gtk_colours' "KDE wrote the colours of only one of the two: it is asked again"
: >"$LOG"
draai inloggen
rustig
klopt '! grep -q colours-asked "$LOG"' "the next sign-in: the colours are there, KDE is not asked again"
rm -f "$TMP/bin/busctl"

# ---- 6. Lukt het kleurenschema niet, dan zegt bugos-theme dat (U342), en het trage deel blijft weg ------------------
printf BugOSLight >"$K/kdeglobals.General.ColorScheme"
nep plasma-apply-colorscheme 'exit 1'
: >"$LOG"
draai donker
rustig
klopt '[ "$code" -ne 0 ] && ! grep -q wine-begin "$LOG"' "mislukt: afsluitcode niet 0, en geen Wine voor een thema dat er niet is"

# ---- 7. bugos-flatpak-style: wat er al staat, niet nog eens nakijken of installeren --------------------------------
sed "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" "$ROOT/system_files/usr/bin/bugos-flatpak-style" >"$TMP/fp-stijl"
nep flatpak 'echo "$*" >>"'"$TMP"'/fp-log"; case "$1" in
remotes) echo flathub ;;
list) printf "org.kde.Platform\t6.9\norg.kde.KStyle.Kvantum\t6.9\norg.kde.Platform\t6.8\norg.freedesktop.Platform\t24.08\norg.gtk.Gtk3theme.Breeze\t3.22\n" ;;
esac; exit 0'
: >"$TMP/fp-log"
PATH="$TMP/bin:$PATH" bash "$TMP/fp-stijl" >/dev/null 2>&1
klopt 'grep -q "install .*org.kde.KStyle.Kvantum//6.8" "$TMP/fp-log" && grep -q "install .*VulkanLayer.MangoHud//24.08" "$TMP/fp-log"' \
    "flatpak-stijl: wat nog ontbreekt (Kvantum voor KDE 6.8, MangoHud) wordt geïnstalleerd"
klopt '! grep -q "install .*Kvantum//6.9" "$TMP/fp-log" && ! grep -q "install .*Gtk3theme" "$TMP/fp-log" && ! grep -q "^info" "$TMP/fp-log"' \
    "flatpak-stijl: wat er al staat niet opnieuw, en geen 'flatpak info' per stuk ($(grep -c . "$TMP/fp-log") flatpak-opdrachten)"

echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
