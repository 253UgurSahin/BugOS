#!/usr/bin/bash
# shellcheck disable=SC2016  # de $ in de nep-programma's en controles is bedoeld (wordt later uitgevoerd)
# Test van bugos-game-mode: twee keer 'aan' en dan 'uit' moet alles terugzetten zoals het was.
# Met nep-programma's (powerprofilesctl, systemctl, meldingen): er verandert niets aan je computer.
#
# Gebruik:  bash tools/test_game_mode.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/thuis"
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
nep() { printf '#!/usr/bin/bash\n%s\n' "$2" >"$TMP/bin/$1"; chmod +x "$TMP/bin/$1"; }

sed "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" "$ROOT/system_files/usr/bin/bugos-game-mode" >"$TMP/spelmodus"
mkdir -p "$TMP/shm"
export BUGOS_GAMER_MAP="$TMP/shm"
# Nep-stroomprofiel: onthoudt de stand in een bestand.
echo balanced >"$TMP/profiel"
nep powerprofilesctl 'case "$1" in get) cat "'"$TMP"'/profiel";; set) echo "$2" >"'"$TMP"'/profiel";; esac'
# Het BugOS-vraagvenster (vraag, fout en info in lib.sh) is hier een nep-versie die meteen 0 geeft: lib.sh neemt
# BUGOS_VRAAG. Zo opent de test nooit een echt venster dat op een klik blijft wachten.
export BUGOS_VRAAG="$TMP/bin/bugos-vraag"
for p in systemctl notify-send bugos-vraag qdbus qdbus6 gdbus busctl dbus-send; do nep "$p" 'exit 0'; done

draai() { HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" "$1" >/dev/null 2>&1; }
draai aan
draai aan
draai uit
klopt '[ "$(cat "$TMP/profiel")" = balanced ]' "twee keer aan, dan uit: stroomprofiel weer zoals het was (balanced)"
klopt '[ "$(HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" status)" = uit ]' "daarna staat game-modus uit"

# B001: zoals op Fedora 44 (tuned-ppd): geen powerprofilesctl, wel de dienst op D-Bus (busctl).
rm -f "$TMP/bin/powerprofilesctl"
echo power-saver >"$TMP/profiel"
nep busctl 'case "$2" in get-property) echo "s \"$(cat "'"$TMP"'/profiel")\"";; set-property) echo "$8" >"'"$TMP"'/profiel";; esac'
if command -v powerprofilesctl >/dev/null 2>&1; then
    echo "OK    (overgeslagen: deze computer heeft zelf powerprofilesctl)"
else
    draai aan
    klopt '[ "$(cat "$TMP/profiel")" = performance ]' "zonder powerprofilesctl: game-modus aan zet via D-Bus volle kracht"
    draai uit
    klopt '[ "$(cat "$TMP/profiel")" = power-saver ]' "zonder powerprofilesctl: uit zet het profiel van daarvoor terug (power-saver)"
fi

# U124: 'niet storen' voor 1 uur, dan game-modus aan en uit: weer 'tot over een uur', niet 'voor altijd'.
# U127: game-modus uit terwijl hij al uit stond: niets veranderen.
# Per key: Until in $TMP/until (as before), every other key (BugOSAllowCalls) in $TMP/key-<name>.
nep kreadconfig6 'k=""; while [ $# -gt 0 ]; do [ "$1" = --key ] && k="$2"; shift; done
if [ "$k" = Until ]; then cat "'"$TMP"'/until" 2>/dev/null; else cat "'"$TMP"'/key-$k" 2>/dev/null; fi'
nep kwriteconfig6 'k=""; for a in "$@"; do [ "$p" = --key ] && k="$a"; p="$a"; done
f="'"$TMP"'/key-$k"; [ "$k" = Until ] && f="'"$TMP"'/until"
if [[ " $* " == *" --delete "* ]]; then rm -f "$f"; else echo "${!#}" >"$f"; fi'
nep powerprofilesctl 'case "$1" in get) cat "'"$TMP"'/profiel";; set) echo "$2" >"'"$TMP"'/profiel";; esac'
straks="$(date -d "+1 hour" +%Y,%-m,%-d,%-H,%-M,0)"
echo "$straks" >"$TMP/until"
echo balanced >"$TMP/profiel"
draai aan
klopt '[ "$(cat "$TMP/until")" = "2999,12,31,0,0,0" ]' "U124: tijdens game-modus: niet storen 'voor altijd'"
draai uit
klopt '[ "$(cat "$TMP/until")" = "$straks" ]' "U124: na game-modus: weer 'niet storen tot over een uur' ($(cat "$TMP/until"))"
# U143: tijdens de game-modus zette je 'niet storen' zelf uit: dan komt het na de game-modus niet terug.
echo "$straks" >"$TMP/until"
draai aan
rm -f "$TMP/until"
draai uit
klopt '[ ! -e "$TMP/until" ]' "U143: 'niet storen' tijdens de game-modus zelf uitgezet: blijft uit na de game-modus"
echo power-saver >"$TMP/profiel"
echo "$straks" >"$TMP/until"
draai uit
klopt '[ "$(cat "$TMP/profiel")" = power-saver ] && [ "$(cat "$TMP/until")" = "$straks" ]' \
    "U127: game-modus uit terwijl hij al uit stond: stroomprofiel en 'niet storen' blijven van jou"
# U385: twee gebruikers (snel wisselen): A aan, B aan, A uit, B uit -> de pc mag niet op volle kracht blijven staan.
if [ -e "$TMP/bin/powerprofilesctl" ] || nep powerprofilesctl 'case "$1" in get) cat "'"$TMP"'/profiel";; set) echo "$2" >"'"$TMP"'/profiel";; esac'; then
    echo balanced >"$TMP/profiel"
    nep id 'if [ "$1" = -u ]; then echo "${NEP_UID:-1000}"; else /usr/bin/id "$@"; fi'
    nep getent 'case "$2" in 1999) exit 2;; *) exit 0;; esac'   # 1999: een account dat niet meer bestaat
    # In de test is alles van root: stat zegt het nummer uit de naam, behalve voor het merkje 'nep' (U435).
    nep stat 'f="${@: -1}"; case "$f" in *bugos-spelmodus-1888) echo 1001;; *bugos-spelmodus-*) echo "${f##*-}";; *) /usr/bin/stat "$@";; esac'
    # shellcheck disable=SC2086  # $2 kan "fps status" zijn (twee woorden)
    gebruiker() { NEP_UID="$3" HOME="$TMP/$1" XDG_CONFIG_HOME="$TMP/$1/.config" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" $2 >/dev/null 2>&1; }
    gebruiker anna aan 1001
    gebruiker bram aan 1002
    gebruiker anna uit 1001
    klopt '[ "$(cat "$TMP/profiel")" = performance ]' "U394: anna stopt terwijl bram nog gamet: volle kracht blijft"
    gebruiker bram uit 1002
    klopt '[ "$(cat "$TMP/profiel")" = balanced ]' "U385: twee mensen met game-modus: daarna staat de pc niet voor altijd op volle kracht ($(cat "$TMP/profiel"))"
    # U394: zelf al op volle kracht, dan game-modus aan en uit: jouw volle kracht blijft.
    echo performance >"$TMP/profiel"
    gebruiker carla aan 1003
    gebruiker carla uit 1003
    klopt '[ "$(cat "$TMP/profiel")" = performance ]' "U394: wie zelf 'volle kracht' koos, houdt dat na game-modus uit"    # U404: anna gamet, logt uit (of de pc start opnieuw op): haar merkje blijft, net als haar 'game-modus aan'.
    # Dan is volle kracht niet van dolf, en na zijn game-modus mag het niet voor altijd op volle kracht blijven.
    echo balanced >"$TMP/profiel"
    gebruiker anna aan 1001
    klopt 'grep -q "^GAMER_MAP=\"\${BUGOS_GAMER_MAP:-/var/tmp/bugos-spel}\"" "$TMP/spelmodus" && grep -qx "d /var/tmp/bugos-spel 1777 root root -" "$ROOT/system_files/usr/lib/tmpfiles.d/bugos.conf"' \
        "U404: de merkjes staan niet in /dev/shm (dat wist uitloggen en opnieuw opstarten)"
    rm -f "$BUGOS_GAMER_MAP"/bugos-spelmodus-1001   # oude BugOS: merkje weg, game-modus nog aan
    gebruiker anna "fps status" 1001
    klopt '[ -e "$BUGOS_GAMER_MAP/bugos-spelmodus-1001" ]' "U404: game-modus staat aan maar het merkje is weg: het komt terug"
    gebruiker dolf aan 1004
    gebruiker dolf uit 1004
    gebruiker anna uit 1001
    klopt '[ "$(cat "$TMP/profiel")" = balanced ]' "U404: na anna en dolf staat de pc niet op volle kracht ($(cat "$TMP/profiel"))"
    # U420: een merkje van een gewist account, of van iemand wiens instellingen weg zijn, houdt de pc niet op volle kracht.
    touch "$BUGOS_GAMER_MAP/bugos-spelmodus-1999"
    gebruiker emma aan 1005
    rm -rf "$TMP/emma/.config/bugos"            # emma's instellingen gewist terwijl game-modus aan stond
    gebruiker emma "fps status" 1005
    klopt '[ ! -e "$BUGOS_GAMER_MAP/bugos-spelmodus-1005" ]' "U420: zonder 'game-modus aan' verdwijnt je merkje"
    echo balanced >"$TMP/profiel"
    # U432: 'status' (het snelmenu kijkt steeds) neemt geen merkje weg: dat kan van een 'aan' zijn die nog bezig is.
    touch "$BUGOS_GAMER_MAP/bugos-spelmodus-1007"
    mkdir -p "$TMP/gijs/.config/bugos"
    # Een 'aan' die nog bezig is, houdt het slot vast:
    flock "$TMP/gijs/.config/bugos/.spelmodus.slot" sleep 3 &
    sleep 0.5
    gebruiker gijs status 1007
    klopt '[ -e "$BUGOS_GAMER_MAP/bugos-spelmodus-1007" ]' "U432: 'status' laat het merkje van een 'aan' in uitvoering staan"
    wait
    # U489: niemand is bezig (slot vrij) en game-modus staat uit: dan ruimt 'status' het merkje wel op.
    gebruiker gijs status 1007
    klopt '[ ! -e "$BUGOS_GAMER_MAP/bugos-spelmodus-1007" ]' "U489: 'status' ruimt een merkje van gewiste instellingen op als niemand bezig is"
    rm -f "$BUGOS_GAMER_MAP/bugos-spelmodus-1007"
    # U435: een nep-merkje (nummer 0, of een bestand dat niet van dat account is) telt niet.
    touch "$BUGOS_GAMER_MAP/bugos-spelmodus-0" "$BUGOS_GAMER_MAP/bugos-spelmodus-1888"
    gebruiker frits aan 1006
    gebruiker frits uit 1006
    klopt '[ "$(cat "$TMP/profiel")" = balanced ]' "U420/U435: merkjes van gewiste accounts, van root of nagemaakt houden de pc niet op volle kracht ($(cat "$TMP/profiel"))"
    rm -f "$BUGOS_GAMER_MAP/bugos-spelmodus-0" "$BUGOS_GAMER_MAP/bugos-spelmodus-1888"
fi

# A-04 (VM-test): 'aan' laat zich zien via de schermmelding van Plasma (OSD), die 'niet storen' niet tegenhoudt.
# Een gewone melding hield Plasma vast tot 'uit' (dan zag je 'staat aan' en 'staat uit' tegelijk).
nep gdbus 'printf "%s\n" "gdbus $*" >>"'"$TMP"'/a04.log"; exit 0'
nep notify-send 'printf "%s\n" "notify-send $*" >>"'"$TMP"'/a04.log"; exit 0'
: >"$TMP/a04.log"
LANGUAGE=nl LC_ALL=nl_NL.UTF-8 draai aan
klopt 'grep -q "osdService.showText input-gamepad Game-modus staat aan" "$TMP/a04.log" && ! grep -q "notify-send.*staat aan" "$TMP/a04.log"' \
    "A-04: game-modus aan toont 'Game-modus staat aan' als schermmelding (geen melding die 'niet storen' vasthoudt)"
draai uit
# Zonder Plasma (gdbus faalt): gewoon de melding zoals vroeger, zodat je toch iets ziet.
nep gdbus 'exit 1'
: >"$TMP/a04.log"
LANGUAGE=nl LC_ALL=nl_NL.UTF-8 draai aan
klopt 'grep -q "notify-send.*Game-modus staat aan" "$TMP/a04.log"' "A-04: zonder schermmelding van Plasma: de gewone melding"
draai uit
nep gdbus 'exit 0'
nep notify-send 'exit 0'

# --- Game mode 2.0: pause what gets in the way of a game, and bring back exactly that ---------------------------
# A systemd that remembers: $SD/<unit> holds its state (active, inactive, frozen, downloading, auto-restart),
# $SD/<unit>.enabled whether it is switched on. Every call goes into $SD/log.
SD="$TMP/sd"
mkdir -p "$SD"
cat >"$TMP/bin/systemctl" <<NEP
#!/usr/bin/bash
SD="$SD"
NEP
cat >>"$TMP/bin/systemctl" <<'NEP'
echo "systemctl $*" >>"$SD/log"
args=()
for a in "$@"; do case "$a" in --user | --quiet | --no-block | --value | -p | ActiveState | SubState) ;; *) args+=("$a") ;; esac; done
cmd="${args[0]:-}" unit="${args[1]:-}"
state="$(cat "$SD/$unit" 2>/dev/null || echo inactive)"
case "$cmd" in
is-active) [ "$state" != inactive ] ;;
is-enabled) cat "$SD/$unit.enabled" 2>/dev/null || { echo disabled; exit 1; } ;;
stop)
    echo inactive >"$SD/$unit"
    # The helper's ExecStopPost, the way systemd runs it: while 'uit' still waits for this stop.
    if [ "$unit" = bugos-game-mode-helper.service ] && [ -n "${NEP_STOP_POST:-}" ]; then bash $NEP_STOP_POST restore; fi ;;
start) [ -e "$SD/start-fails" ] && exit 1; echo active >"$SD/$unit" ;;
freeze) [ "$state" = inactive ] && exit 1; echo frozen >"$SD/$unit" ;;
thaw) [ "$state" = frozen ] || exit 1; echo active >"$SD/$unit" ;;
show)
    case "$state" in
    active | frozen) printf 'active\nrunning\n' ;;
    downloading) printf 'activating\nstart\n' ;;
    auto-restart) printf 'activating\nauto-restart\n' ;;
    *) printf 'inactive\ndead\n' ;;
    esac ;;
*) exit 0 ;;
esac
NEP
chmod +x "$TMP/bin/systemctl"
# The file indexer: $TMP/baloo holds its state, 0 idle or 1 suspended. As in kf6-baloo 6.32, 'state' is a D-Bus
# property (read with org.freedesktop.DBus.Properties.Get), not a method: calling it as a method fails.
# $TMP/baloo-broken: the property cannot be read either.
nep gdbus 'case "$*" in
*"org.freedesktop.DBus.Properties.Get org.kde.baloo.scheduler state"*)
    [ -e "'"$TMP"'/baloo-broken" ] && exit 1
    printf "(<%s>,)\n" "$(cat "'"$TMP"'/baloo")" ;;
*baloo.scheduler.suspend*) echo 1 >"'"$TMP"'/baloo" ;;
*baloo.scheduler.resume*) echo 0 >"'"$TMP"'/baloo" ;;
*) echo "Error: GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: No such method" >&2; exit 1 ;;
esac; exit 0'
unit_state() { cat "$SD/$1" 2>/dev/null || echo inactive; }
run_gm() { HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" "$@" >/dev/null 2>&1; }
PAUSED="$TMP/thuis/.config/bugos/game-mode-paused"
begin() {
    rm -rf "${SD:?}"/* "$PAUSED"
    for u in bugos-updatecheck.timer bugos-update-doosjes.timer bugos-cloud-backup.timer; do
        echo active >"$SD/$u"
        echo enabled >"$SD/$u.enabled"
    done
    echo enabled >"$SD/flatpak-user-update.timer.enabled"   # switched on, but not running now: stays as it is
    echo downloading >"$SD/bugos-update-doosjes.service"     # busy downloading right now, holding the direct-apps lock
    echo auto-restart >"$SD/flatpak-user-update.service"     # failed (no internet), tries again in half an hour
    echo active >"$SD/bugos-cloud-backup.service"            # a backup that is busy right now
    echo active >"$SD/kde-baloo.service"
    echo 0 >"$TMP/baloo"
    rm -f "$TMP/baloo-broken"
}
begin
run_gm pause
klopt '[ "$(unit_state bugos-updatecheck.timer)$(unit_state bugos-update-doosjes.timer)$(unit_state bugos-cloud-backup.timer)" = inactiveinactiveinactive ]' \
    "game mode 2.0: pause stops the update, box update and cloud backup timers"
klopt '[ "$(unit_state flatpak-user-update.timer)" = inactive ] && ! grep -q "flatpak-user-update.timer" "$PAUSED"' \
    "game mode 2.0: a timer that was not running is not remembered (it will not be started afterwards)"
klopt '[ "$(unit_state bugos-cloud-backup.service)" = frozen ]' "game mode 2.0: a backup that is busy is frozen, not stopped"
klopt '[ "$(unit_state bugos-update-doosjes.service)" = inactive ] && grep -qx "restart.bugos-update-doosjes.service" "$PAUSED" && ! grep -q "freeze bugos-update-doosjes.service" "$SD/log"' \
    "game mode 2.0: the busy direct-apps update is stopped, not frozen (it holds the lock the Store waits for)"
klopt '[ "$(unit_state flatpak-user-update.service)" = inactive ]' "game mode 2.0: a service waiting to try again does not start during the game"
klopt '[ "$(cat "$TMP/baloo")" = 1 ]' "game mode 2.0: file indexing is suspended"
klopt '[ "$(wc -l <"$PAUSED")" -eq 7 ]' "game mode 2.0: the state file lists the seven things that were paused ($(wc -l <"$PAUSED" 2>/dev/null))"
# Meanwhile you turn off 'every day by itself' in Cloud backup: that must stay off afterwards.
echo disabled >"$SD/bugos-cloud-backup.timer.enabled"
run_gm restore
klopt '[ "$(unit_state bugos-updatecheck.timer)$(unit_state bugos-update-doosjes.timer)" = activeactive ]' \
    "game mode 2.0: restore starts the paused timers again"
klopt '[ "$(unit_state bugos-cloud-backup.timer)" = inactive ]' "game mode 2.0: a timer you switched off meanwhile stays off"
klopt '[ "$(unit_state bugos-cloud-backup.service)" = active ] && grep -q "thaw bugos-cloud-backup.service" "$SD/log"' \
    "game mode 2.0: the frozen backup goes on where it was (thaw)"
klopt '[ "$(unit_state bugos-update-doosjes.service)" = active ] && grep -q "start --no-block bugos-update-doosjes.service" "$SD/log"' \
    "game mode 2.0: the stopped direct-apps update starts again afterwards"
klopt '[ "$(unit_state flatpak-user-update.service)" = active ]' "game mode 2.0: the service that waited to try again runs again"
klopt '[ "$(cat "$TMP/baloo")" = 0 ] && [ ! -e "$PAUSED" ]' "game mode 2.0: file indexing resumes and the state file is gone"
# File indexing that you suspended yourself stays suspended.
begin
echo 1 >"$TMP/baloo"
run_gm pause
klopt '! grep -q baloo "$PAUSED"' "game mode 2.0: file indexing you suspended yourself is not remembered as paused by game mode"
run_gm restore
klopt '[ "$(cat "$TMP/baloo")" = 1 ]' "game mode 2.0: file indexing you suspended yourself stays suspended afterwards"
# Its state cannot be read: leave it alone (never undo a suspension of your own).
begin
echo 1 >"$TMP/baloo"
touch "$TMP/baloo-broken"
run_gm pause
run_gm restore
klopt '[ "$(cat "$TMP/baloo")" = 1 ] && ! grep -q "baloo" "$PAUSED" 2>/dev/null' \
    "game mode 2.0: file indexing whose state cannot be read is neither suspended nor resumed"
# The session ends while game mode is on: the user manager shuts down and cannot start the timers again.
begin
run_gm pause
touch "$SD/start-fails"
run_gm restore
klopt '[ -e "$PAUSED" ] && grep -q "bugos-updatecheck.timer" "$PAUSED"' \
    "game mode 2.0: restore that cannot start the timers (logging out) keeps them in the state file"
rm -f "$SD/start-fails"
echo active >"$SD/bugos-game-mode-helper.service"
run_gm restore-at-login
klopt '[ -e "$PAUSED" ]' "game mode 2.0: at login, while the helper of this session runs, the state file is its own"
echo inactive >"$SD/bugos-game-mode-helper.service"
run_gm restore-at-login
klopt '[ ! -e "$PAUSED" ] && [ "$(unit_state bugos-updatecheck.timer)$(unit_state bugos-update-doosjes.timer)" = activeactive ]' \
    "game mode 2.0: the next login brings back the timers the ended session paused"
klopt '! grep -q "start --no-block bugos-game-mode-helper.service" "$SD/log"' \
    "game mode 2.0: at login with game mode off, the helper is not started"
# Logged out (or rebooted) with game mode on: the marker survives, so at login the helper is armed again for this
# session; otherwise the UI says 'on' while Night Light, the screen and sleep are no longer held.
begin
run_gm aan
run_gm pause   # what the helper's ExecStartPre did in the old session
echo inactive >"$SD/bugos-game-mode-helper.service"   # the old session ended
: >"$SD/log"
run_gm restore-at-login
klopt 'grep -q "thaw bugos-cloud-backup.service\|start bugos-updatecheck.timer" "$SD/log" && grep -q "start --no-block bugos-game-mode-helper.service" "$SD/log"' \
    "game mode 2.0: at login with game mode still on, the old pauses end and the helper starts again for this session"
echo inactive >"$SD/bugos-game-mode-helper.service"
run_gm uit
# 'aan' and 'uit': the helper (with its inhibits) starts and stops, calls get through do not disturb.
begin
rm -f "$TMP/key-BugOSAllowCalls"
run_gm aan
klopt 'grep -q "start --no-block bugos-game-mode-helper.service" "$SD/log" && [ "$(cat "$TMP/key-BugOSAllowCalls" 2>/dev/null)" = true ]' \
    "game mode 2.0: 'aan' starts the helper, and do not disturb lets calls through"
run_gm pause   # what the helper's ExecStartPre does
# 'uit' stops the helper; systemd runs its ExecStopPost ('restore') while 'uit' waits: that must not wait for 'uit'.
export NEP_STOP_POST="$TMP/spelmodus"
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" timeout 20 bash "$TMP/spelmodus" uit >/dev/null 2>&1
klopt '[ $? -ne 124 ]' "game mode 2.0: 'uit' while the helper's ExecStopPost runs 'restore': no deadlock"
unset NEP_STOP_POST
klopt '[ "$(unit_state bugos-game-mode-helper.service)" = inactive ] && [ ! -e "$PAUSED" ] && [ "$(unit_state bugos-updatecheck.timer)" = active ]' \
    "game mode 2.0: 'uit' stops the helper and everything is back"
klopt '[ ! -e "$TMP/key-BugOSAllowCalls" ]' "game mode 2.0: after 'uit', do not disturb no longer lets calls through"
# The setting 'Let calls through during game mode' (Settings > Apps and gaming): on by default, 'calls uit' keeps
# calls quiet too, and changing it while game mode is on applies at once.
calls_status() { HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" calls status 2>/dev/null; }
klopt '[ "$(calls_status)" = aan ]' "calls setting: on by default"
run_gm calls uit
klopt '[ "$(calls_status)" = uit ] && [ ! -e "$TMP/key-BugOSAllowCalls" ]' \
    "calls setting: 'calls uit' while game mode is off only saves the setting"
begin
run_gm aan
klopt '[ ! -e "$TMP/key-BugOSAllowCalls" ]' "calls setting off: game mode 'aan' does not let calls through"
run_gm calls aan
klopt '[ "$(calls_status)" = aan ] && [ "$(cat "$TMP/key-BugOSAllowCalls" 2>/dev/null)" = true ]' \
    "calls setting: turned on while game mode is on, calls get through at once"
run_gm calls uit
klopt '[ ! -e "$TMP/key-BugOSAllowCalls" ]' "calls setting: turned off while game mode is on, calls are quiet at once"
run_gm calls aan
echo inactive >"$SD/bugos-game-mode-helper.service"
run_gm uit
klopt '[ ! -e "$TMP/key-BugOSAllowCalls" ] && [ "$(calls_status)" = aan ]' \
    "calls setting: 'uit' removes the key but keeps the setting"
klopt '! HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" calls maybe >/dev/null 2>&1' \
    "calls setting: an unknown word is refused"
begin
# Still on from an earlier session (the pauses ended at login): 'aan' starts the helper again.
run_gm aan
echo inactive >"$SD/bugos-game-mode-helper.service"   # logged out and in again: the helper is gone
: >"$SD/log"
run_gm aan
klopt 'grep -q "is-active.*bugos-game-mode-helper.service" "$SD/log" && grep -q "start --no-block bugos-game-mode-helper.service" "$SD/log"' \
    "game mode 2.0: 'aan' while game mode is already on starts the helper again when it is not running"
echo inactive >"$SD/bugos-game-mode-helper.service"
run_gm uit
nep systemctl 'exit 0'
nep gdbus 'exit 0'

# --- The system-wide updates wait while someone plays (bugos-game-mode-wait, ExecCondition) ----------------------
WAIT="$ROOT/system_files/usr/libexec/bugos-game-mode-wait"
# logind's ListInhibitors as busctl --json=short gives it; $TMP/inhibitors holds the list itself.
nep busctl 'printf "{\"type\":\"a(ssssuu)\",\"data\":[%s]}\n" "$(cat "'"$TMP"'/inhibitors" 2>/dev/null || echo "[]")"'
wacht() { PATH="$TMP/bin:$PATH" BUGOS_GAME_WAIT_STEP=1 BUGOS_GAME_WAIT_MAX="${1:-30}" timeout 40 bash "$WAIT" >"$TMP/wacht" 2>&1; }
echo '[["sleep","PowerDevil","x","delay",1000,10]]' >"$TMP/inhibitors"
begin_tijd=$SECONDS
wacht
klopt '[ $? -eq 0 ] && [ $((SECONDS - begin_tijd)) -lt 2 ]' "update wait: nobody plays: the update runs at once"
echo '[["sleep:idle","BugOS game mode","Game mode is on","block",0,10]]' >"$TMP/inhibitors"
begin_tijd=$SECONDS
wacht
klopt '[ $? -eq 0 ] && [ $((SECONDS - begin_tijd)) -lt 2 ]' "update wait: such an inhibitor of root (not a normal account) does not count"
echo '[["sleep:idle","BugOS game mode","Game mode is on","block",1000,10]]' >"$TMP/inhibitors"
(sleep 3 && echo '[]' >"$TMP/inhibitors") &
begin_tijd=$SECONDS
wacht
klopt '[ $? -eq 0 ] && [ $((SECONDS - begin_tijd)) -ge 2 ] && grep -q "Game mode is off" "$TMP/wacht"' \
    "update wait: while someone plays the update waits, and runs when game mode is off ($((SECONDS - begin_tijd)) s)"
wait
echo '[["sleep:idle","BugOS game mode","Game mode is on","block",1000,10]]' >"$TMP/inhibitors"
begin_tijd=$SECONDS
wacht 2
klopt '[ $? -eq 0 ] && [ $((SECONDS - begin_tijd)) -lt 8 ] && grep -q "updating anyway" "$TMP/wacht"' \
    "update wait: never longer than the limit (12 hours; here 2 s), and then the update runs (never skipped)"
for d in rpm-ostreed-automatic bugos-update-apps; do
    klopt 'grep -qx "ExecCondition=/usr/libexec/bugos-game-mode-wait" "$ROOT/system_files/usr/lib/systemd/system/$d.service.d/60-bugos-game-mode.conf" && grep -qx "TimeoutStartSec=13h" "$ROOT/system_files/usr/lib/systemd/system/$d.service.d/60-bugos-game-mode.conf"' \
        "update wait: $d.service waits for game mode (ExecCondition, with time for it)"
done
# shellcheck disable=SC2034  # U is read in the checks (through eval)
U="$ROOT/system_files/usr/lib/systemd/user"
klopt 'grep -qx "ExecStartPre=/usr/bin/bugos-game-mode pause" "$U/bugos-game-mode-helper.service" && grep -qx "ExecStopPost=/usr/bin/bugos-game-mode restore" "$U/bugos-game-mode-helper.service" && grep -qx "PartOf=graphical-session.target" "$U/bugos-game-mode-helper.service" && grep -q "^RuntimeMaxSec=" "$U/bugos-game-mode-helper.service"' \
    "helper unit: pause before, restore after (also on a crash), ends with the session, and has a time limit"
klopt 'grep -qx "Wants=bugos-game-mode-restore.service" "$U/graphical-session.target.d/50-bugos-game-mode.conf" && grep -qx "ExecStart=/usr/bin/bugos-game-mode restore-at-login" "$U/bugos-game-mode-restore.service"' \
    "restore unit: runs at every login, without having to be enabled"
klopt 'grep -q "\"--who={WHO}\"\|f\"--who={WHO}\"" "$ROOT/system_files/usr/libexec/bugos-game-mode-helper" && grep -q "^WHO = \"BugOS game mode\"" "$ROOT/system_files/usr/libexec/bugos-game-mode-helper" && grep -q "^WHO=\"BugOS game mode\"" "$WAIT"' \
    "the helper's logind inhibitor and the update wait use the same name"
echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
