#!/usr/bin/bash
# shellcheck disable=SC2016,SC2034  # de $ in de nep-programma's en controles is bedoeld (wordt later uitgevoerd)
# Test van 'bugos-panel standaard': lukt het bureaublad niet, dan mag hij het niet als "klaar" onthouden.
# Met nep-programma's (gdbus, qdbus6): er verandert niets aan je computer.
#
# Gebruik:  bash tools/test_panel.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/thuis"
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
nep() { printf '#!/usr/bin/bash\n%s\n' "$2" >"$TMP/bin/$1"; chmod +x "$TMP/bin/$1"; }

sed "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" "$ROOT/system_files/usr/bin/bugos-panel" >"$TMP/paneel"
nep gdbus 'echo "(true,)"'            # het bureaublad is er
nep qdbus6 'exit 1'                   # ... maar antwoordt (nog) niet
# Het BugOS-vraagvenster (vraag, fout en info in lib.sh) is hier een nep-versie die meteen 0 geeft: lib.sh neemt
# BUGOS_VRAAG. Zo opent de test nooit een echt venster dat op een klik blijft wachten.
export BUGOS_VRAAG="$TMP/bin/bugos-vraag"
for p in notify-send bugos-vraag sleep; do nep "$p" 'exit 0'; done
MERK="$TMP/thuis/.config/bugos"
draai() { HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" standaard >/dev/null 2>&1; }

draai
klopt '[ ! -e "$MERK/paneel-standaard-1" ] && [ ! -e "$MERK/paneel-taakbalkruimte-1" ]' \
    "bureaublad antwoordt niet: niets als klaar onthouden (volgende keer opnieuw)"
nep qdbus6 'echo aan'                 # nu lukt het wel
draai
klopt '[ -e "$MERK/paneel-standaard-1" ] && [ -e "$MERK/paneel-systeemvak-1" ] && [ -e "$MERK/paneel-taakbalkruimte-1" ]' \
    "bureaublad antwoordt: alle stappen klaar en onthouden"

# U073: geen KDE-startknop of systeemvak (Plasma geeft 0): niet "staat aan" melden.
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"'
nep qdbus6 'echo 0'
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" startmenu aan >/dev/null 2>&1
code=$?
klopt '[ $code -ne 0 ] && ! grep -q "staat aan\|is on" "$TMP/meldingen" && grep -q "start button\|startknop" "$TMP/meldingen"' \
    "U073: startmenu aan zonder KDE-startknop: zegt dat het niet lukte (code $code)"
: >"$TMP/meldingen"
# Zoals Plasma echt antwoordt: alle print()s achter elkaar, zonder scheiding. Geef "0" voor vervang, "3" voor de rest.
# (Het scriptje begint met de functies zelf; alleen het eind zegt wat er gebeurt.)
nep qdbus6 'eind="${!#}"; eind="${eind: -120}"; case "$eind" in *"vervang("*systeemvak\(*) echo 03 ;; *"vervang("*) echo 0 ;; *) echo 3 ;; esac'
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" snelmenu aan >/dev/null 2>&1
code=$?
klopt '[ $code -ne 0 ] && grep -q "system tray\|systeemvak" "$TMP/meldingen"' "U073: snelmenu aan zonder systeemvak: zegt dat het niet lukte"
nep qdbus6 'echo 1'
: >"$TMP/meldingen"
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" startmenu aan >/dev/null 2>&1
code=$?
klopt '[ $code -eq 0 ] && grep -q "staat aan\|is on" "$TMP/meldingen"' "U073: startmenu aan met een startknop: staat aan"

# U259: een vervangen widget komt op dezelfde plek (niet achteraan, rechts van de klok). Met een nagebootst paneel.
if command -v node >/dev/null 2>&1; then
    awk "/^JS='/{f=1; sub(/^JS='/, \"\")} f&&/^'\$/{exit} f" "$ROOT/system_files/usr/bin/bugos-panel" >"$TMP/paneel.js"
    BEGIN="org.bugos.startmenu,org.kde.plasma.icontasks,org.bugos.taskbar,org.bugos.quickmenu,org.kde.plasma.systemtray,org.kde.plasma.digitalclock,org.kde.plasma.showdesktop"
    UIT="$(node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "$BEGIN" 'vervang("org.bugos.startmenu", "org.kde.plasma.kickoff", "");')"
    klopt '[ "${UIT%%,*}" = org.kde.plasma.kickoff ]' "U259: het KDE-menu komt links, op de plek van het BugOS-startmenu ($UIT)"
    UIT="$(node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "org.kde.plasma.icontasks,org.kde.plasma.systemtray,org.kde.plasma.digitalclock" 'vervang("", "org.bugos.quickmenu", "org.kde.plasma.systemtray");')"
    klopt '[ "$UIT" = "org.kde.plasma.icontasks,org.bugos.quickmenu,org.kde.plasma.systemtray,org.kde.plasma.digitalclock" ]' \
        "U259: het snelmenu komt vóór het systeemvak, niet achter de klok ($UIT)"
    # U302: van vóór de Engelse namen: het oude snelmenu wordt het nieuwe (zelfde plek), en vastgezette apps verhuizen mee.
    UIT="$(LAUNCHERS="applications:bugos-bestanden.desktop,applications:org.mozilla.firefox.desktop,applications:bugos-winkel.desktop" \
        node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "org.bugos.startmenu,org.kde.plasma.icontasks,org.bugos.snelmenu,org.kde.plasma.systemtray" 'hernoemd();')"
    klopt '[ "$(head -1 <<<"$UIT")" = "org.bugos.startmenu,org.kde.plasma.icontasks,org.bugos.quickmenu,org.kde.plasma.systemtray" ] && [ "$(tail -1 <<<"$UIT")" = "applications:bugos-files.desktop,applications:org.mozilla.firefox.desktop,applications:bugos-store.desktop" ]' \
        "U302: na de update van vóór de Engelse namen: het snelmenu en de vastgezette apps werken weer ($UIT)"
    # U456: wat je zelf in het systeemvak verborg (KDE Connect, je eigen app), blijft verborgen als het snelmenu uit gaat.
    UIT="$(HIDDEN="org.kde.kdeconnect,mijn.app" node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "org.kde.plasma.systemtray" \
        'systeemvak(true); systeemvak(true); systeemvak(false);')"
    klopt '[ "$(tail -1 <<<"$UIT")" = "verborgen:org.kde.kdeconnect,mijn.app" ]' \
        "U456: snelmenu aan en uit: wat je zelf verborg in het systeemvak, blijft verborgen ($(tail -1 <<<"$UIT"))"
    # Van een oudere BugOS (de hele lijst verborgen, nog niets bewaard): snelmenu uit laat ze weer zien.
    ALLES="org.kde.plasma.volume,org.kde.plasma.networkmanagement,org.kde.plasma.bluetooth,org.kde.plasma.battery,org.kde.plasma.brightness,org.kde.kscreen,org.kde.plasma.clipboard,org.kde.plasma.keyboardlayout,org.kde.plasma.keyboardindicator,org.kde.plasma.manage-inputmethod,org.kde.plasma.printmanager,org.kde.kdeconnect,org.kde.plasma.weather"
    UIT="$(HIDDEN="mijn.app,$ALLES" node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "org.kde.plasma.systemtray" 'systeemvak(false);')"
    klopt '[ "$(tail -1 <<<"$UIT")" = "verborgen:mijn.app" ]' "U456: na een oudere BugOS: snelmenu uit laat de BugOS-lijst weer zien ($(tail -1 <<<"$UIT"))"
    UIT="$(HIDDEN="mijn.app" node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "org.kde.plasma.systemtray" 'systeemvak(true);')"
    klopt 'grep -q "verborgen:mijn.app,org.kde.plasma.volume" <<<"$UIT"' "U456: snelmenu aan verbergt de BugOS-lijst erbij ($(tail -1 <<<"$UIT"))"
    # 'Vastmaken aan taakbalk' uit het startmenu: achteraan erbij, één keer; losmaken haalt hem weg, ook als KDE
    # hem als file:// had opgeslagen. De rest van de lijst blijft precies staan.
    UIT="$(LAUNCHERS="applications:bugos-files.desktop,preferred://browser" node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" \
        "org.bugos.startmenu,org.kde.plasma.icontasks" 'taakbalkApp("tr.desktop", true); taakbalkApp("tr.desktop", true);')"
    klopt '[ "$(tail -1 <<<"$UIT")" = "applications:bugos-files.desktop,preferred://browser,applications:tr.desktop" ]' \
        "taakbalk: vastmaken zet de app achteraan, en maar één keer ($(tail -1 <<<"$UIT"))"
    UIT="$(LAUNCHERS="applications:bugos-files.desktop,file:///usr/share/applications/tr.desktop,applications:steam.desktop" \
        node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "org.kde.plasma.icontasks" 'taakbalkApp("tr.desktop", false);')"
    klopt '[ "$(tail -1 <<<"$UIT")" = "applications:bugos-files.desktop,applications:steam.desktop" ]' \
        "taakbalk: losmaken haalt de app weg, ook als file:// ($(tail -1 <<<"$UIT"))"
    # Step 6b (Settings > Taskbar): read the settings, then change them on the simulated panel.
    LIJST="org.bugos.startmenu,org.kde.plasma.icontasks,org.bugos.quickmenu,org.kde.plasma.systemtray,org.bugos.clock"
    UIT="$(PRINT=1 node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "$LIJST" 'taakbalkStand();')"
    klopt '[ "$(head -1 <<<"$UIT")" = "print:stijl=zwevend plek=bottom verbergen=none achtergrond=adaptive grootte=normaal namen=icoon groeperen=samen zoeken=uit klok=tijd-datum" ]' \
        "taskbar: the settings as key=value words ($(head -1 <<<"$UIT"))"
    UIT="$(PANEEL=1 node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "$LIJST" 'taakbalkZet("stijl", "zwevend"); verhouding(false);')"
    klopt 'grep -q "^floating=false location=bottom hiding=none lengthMode=fill" <<<"$UIT"' \
        "taskbar: the Windows 11 step makes the bar fixed across the width by default, not floating ($(grep floating <<<"$UIT"))"
    UIT="$(PANEEL=1 node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "$LIJST" 'taakbalkZet("stijl", "zwevend"); verhouding(true);')"
    klopt 'grep -q "^floating=true " <<<"$UIT"' "taskbar: a style you chose yourself (floating) stays ($(grep floating <<<"$UIT"))"
    UIT="$(PRINT=1 node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "org.kde.plasma.icontasks,org.kde.plasma.systemtray" 'taakbalkStand();')"
    klopt '[ "$(head -1 <<<"$UIT")" = "print:geen" ]' "taskbar: a panel without a start menu or quick menu is not the taskbar"
    UIT="$(PANEEL=1 PRINT=1 node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "$LIJST" \
        'taakbalkZet("stijl", "dock"); taakbalkZet("plek", "top"); taakbalkZet("grootte", "groot"); taakbalkZet("verbergen", "autohide"); taakbalkZet("achtergrond", "opaque");')"
    klopt 'grep -qx "floating=true location=top hiding=autohide lengthMode=fit opacity=opaque height=58" <<<"$UIT" && [ "$(grep -c "^print:1$" <<<"$UIT")" = 5 ]' \
        "taskbar: style dock, top, large, auto-hide and solid reach the panel ($(grep floating <<<"$UIT"))"
    UIT="$(PANEEL=1 node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "$LIJST" \
        'taakbalkZet("zoeken", "knop"); taakbalkZet("klok", "seconden"); taakbalkZet("groeperen", "los");')"
    klopt 'grep -q "org.bugos.startmenu {\"zoeken\":\"knop\"}" <<<"$UIT" && grep -q "org.bugos.clock {\"klok\":\"seconden\"}" <<<"$UIT" && grep -q "org.kde.plasma.icontasks {\"groupingStrategy\":0}" <<<"$UIT"' \
        "taskbar: search, clock and grouping go into the config of the start menu, the clock and the task list"
    UIT="$(LAUNCHERS="applications:bugos-files.desktop" PANEEL=1 node "$ROOT/tools/panel-sim.js" "$TMP/paneel.js" "$LIJST" \
        'taakbalkZet("groeperen", "los"); taakbalkZet("namen", "met");')"
    klopt '[ "$(head -1 <<<"$UIT")" = "org.bugos.startmenu,org.kde.plasma.taskmanager,org.bugos.quickmenu,org.kde.plasma.systemtray,org.bugos.clock" ] && grep -q "org.kde.plasma.taskmanager {\"launchers\":\[\"applications:bugos-files.desktop\"\],\"groupingStrategy\":0,\"fill\":false}" <<<"$UIT"' \
        "taskbar: names on swaps the task list in the same place and keeps the pinned apps and grouping"
fi
# Step 6b: only a known key and value go into the JavaScript.
nep qdbus6 'echo "$*" >>"'"$TMP"'/plasma"; echo 1'
: >"$TMP/plasma"
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" taakbalk zet plek 'top");weg("x' >/dev/null 2>&1
code=$?
klopt '[ $code -eq 2 ] && [ ! -s "$TMP/plasma" ]' "taskbar: an unknown value never reaches Plasma (code $code)"
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" taakbalk zet klok seconden >/dev/null 2>&1
code=$?
klopt '[ $code -eq 0 ] && grep -q "taakbalkZet(\"klok\", \"seconden\")" "$TMP/plasma" && [ ! -e "$MERK/taakbalk-stijl-gekozen" ]' \
    "taskbar: a known setting asks Plasma for taakbalkZet (code $code)"
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" taakbalk zet stijl vast >/dev/null 2>&1
klopt '[ -e "$MERK/taakbalk-stijl-gekozen" ]' "taskbar: choosing a style yourself is remembered (standaard then leaves it alone)"
# De shell laat alleen een gewone naam door naar het JavaScript van Plasma (geen ' " ; of spaties).
nep qdbus6 'echo "$*" >>"'"$TMP"'/plasma"; echo ok:'
: >"$TMP/plasma"
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" taakbalk vastmaken 'x");weg("org.kde.plasma.icontasks' >/dev/null 2>&1
code=$?
klopt '[ $code -eq 2 ] && [ ! -s "$TMP/plasma" ]' "taakbalk: een vreemde naam komt niet in het script van Plasma (code $code)"
UIT="$(HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/paneel" taakbalk vastmaken org.mozilla.firefox.desktop 2>/dev/null)"
klopt 'grep -q "taakbalkApp(\"org.mozilla.firefox.desktop\", true)" "$TMP/plasma" && [ "$UIT" = "ok:" ]' \
    "taakbalk: vastmaken vraagt Plasma om taakbalkApp en geeft zijn antwoord door ($UIT)"
echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
