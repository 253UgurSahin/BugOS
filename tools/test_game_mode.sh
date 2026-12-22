#!/usr/bin/bash
# shellcheck disable=SC2016  # de $ in de nep-programma's en controles is bedoeld (wordt later uitgevoerd)
# Test van bugos-game-mode: twee keer 'aan' en dan 'uit' moet alles terugzetten zoals het was.
# Met nep-programma's (powerprofilesctl, systemctl, meldingen): er verandert niets aan je computer.
#
# Gebruik:  bash tools/test_game_mode.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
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
# A systemd that remembers: $SD/<unit> holds its state (active, inactive, frozen, downloading, waiting, auto-restart),
# $SD/<unit>.enabled whether it is switched on. Every call goes into $SD/log. A service of the type oneshot that works
# is 'downloading' (activating, start), never active, and as the real systemd (259) this one refuses to freeze it.
# $SD/keeps-running: a unit that cannot be stopped. $SD/too-slow: the 20 seconds for a stop were not enough.
SD="$TMP/sd"
mkdir -p "$SD"
cat >"$TMP/bin/systemctl" <<NEP
#!/usr/bin/bash
SD="$SD"
NEP
cat >>"$TMP/bin/systemctl" <<'NEP'
echo "systemctl $*" >>"$SD/log"
args=()
asked=()
for a in "$@"; do
    case "$a" in
    --user | --quiet | --no-block | --value | -p) ;;
    ActiveState | SubState | LoadState) asked+=("$a") ;;
    *) args+=("$a") ;;
    esac
done
cmd="${args[0]:-}" unit="${args[1]:-}"
state="$(cat "$SD/$unit" 2>/dev/null || echo inactive)"
case "$cmd" in
is-active) [ "$state" != inactive ] ;;
is-enabled) cat "$SD/$unit.enabled" 2>/dev/null || { echo disabled; exit 1; } ;;
stop)
    if [ "$unit" = "$(cat "$SD/keeps-running" 2>/dev/null)" ]; then echo "Failed to stop $unit" >&2; exit 1; fi
    echo inactive >"$SD/$unit"
    # The helper's ExecStopPost, the way systemd runs it: while 'uit' still waits for this stop.
    if [ "$unit" = bugos-game-mode-helper.service ] && [ -n "${NEP_STOP_POST:-}" ]; then bash $NEP_STOP_POST restore; fi ;;
start) [ -e "$SD/start-fails" ] && exit 1; echo active >"$SD/$unit" ;;
freeze)
    case "$state" in
    active) echo frozen >"$SD/$unit" ;;
    inactive) echo "Failed to freeze unit $unit: Unit is not active" >&2; exit 1 ;;
    *) echo "Failed to freeze unit $unit: Unit has a pending job" >&2; exit 1 ;;
    esac ;;
thaw) [ "$state" = frozen ] || exit 1; echo active >"$SD/$unit" ;;
show)
    ActiveState=activating
    case "$state" in
    active | frozen) ActiveState=active SubState=running ;;
    downloading) SubState=start ;;
    waiting) SubState=start-pre ;;
    auto-restart) SubState=auto-restart ;;
    *) ActiveState=inactive SubState=dead ;;
    esac
    LoadState="$(cat "$SD/$unit.load" 2>/dev/null || echo loaded)"
    for a in "${asked[@]}"; do echo "${!a}"; done ;;
*) exit 0 ;;
esac
NEP
chmod +x "$TMP/bin/systemctl"
nep timeout 'shift; "$@"; code=$?; [ ! -e "'"$SD"'/too-slow" ] || exit 124; exit $code'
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
    echo downloading >"$SD/bugos-cloud-backup.service"       # a backup that is busy right now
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
klopt '[ "$(unit_state bugos-cloud-backup.service)" = inactive ] && grep -qx "restart.bugos-cloud-backup.service" "$PAUSED"' \
    "game mode 2.0: a backup that is busy is stopped, to start again afterwards ($(unit_state bugos-cloud-backup.service))"
klopt '[ "$(unit_state bugos-update-doosjes.service)" = inactive ] && grep -qx "restart.bugos-update-doosjes.service" "$PAUSED" && ! grep -q " freeze " "$SD/log"' \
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
klopt '[ "$(unit_state bugos-cloud-backup.service)" = active ] && grep -q "start --no-block bugos-cloud-backup.service" "$SD/log"' \
    "game mode 2.0: the stopped backup starts again afterwards"
klopt '[ "$(unit_state bugos-update-doosjes.service)" = active ] && grep -q "start --no-block bugos-update-doosjes.service" "$SD/log"' \
    "game mode 2.0: the stopped direct-apps update starts again afterwards"
klopt '[ "$(unit_state flatpak-user-update.service)" = active ]' "game mode 2.0: the service that waited to try again runs again"
klopt '[ "$(cat "$TMP/baloo")" = 0 ] && [ ! -e "$PAUSED" ]' "game mode 2.0: file indexing resumes and the state file is gone"
# App updates that download, or that wait for a connection (bugos-update-auto ready): they wait for the game too.
for state in downloading waiting; do
    begin
    echo "$state" >"$SD/flatpak-user-update.service"
    run_gm pause
    klopt '[ "$(unit_state flatpak-user-update.service)" = inactive ] && grep -qx "restart.flatpak-user-update.service" "$PAUSED"' \
        "game mode 2.0: app updates that are $state stop for the game ($(unit_state flatpak-user-update.service))"
    run_gm restore
    klopt '[ "$(unit_state flatpak-user-update.service)" = active ]' "game mode 2.0: app updates that were $state start again afterwards"
done
# Only what really waits is on the list: Settings > Gaming shows it as 'Waiting now'.
begin
echo bugos-cloud-backup.service >"$SD/keeps-running"
run_gm pause
klopt '[ "$(unit_state bugos-cloud-backup.service)" = downloading ] && ! grep -q "bugos-cloud-backup.service" "$PAUSED" && grep -qx "restart.bugos-update-doosjes.service" "$PAUSED"' \
    "game mode 2.0: a backup that could not be stopped is not on the list, the rest is"
run_gm restore
klopt '! grep -q "start .*bugos-cloud-backup.service" "$SD/log" && [ ! -e "$PAUSED" ]' \
    "game mode 2.0: nor is it started a second time afterwards"
begin
echo bugos-updatecheck.timer >"$SD/keeps-running"
run_gm pause
klopt '! grep -q "bugos-updatecheck.timer" "$PAUSED"' "game mode 2.0: nor is a timer that could not be stopped"
begin
touch "$SD/too-slow"   # it is still stopping: that goes on after the 20 seconds, so it does have to start again
run_gm pause
klopt 'grep -qx "restart.bugos-cloud-backup.service" "$PAUSED" && grep -qx "timer.bugos-updatecheck.timer" "$PAUSED"' \
    "game mode 2.0: what takes long to stop is on the list"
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
klopt 'grep -qx "restart.bugos-cloud-backup.service" "$PAUSED"' \
    "game mode 2.0: and the backup that was stopped halfway"
echo not-found >"$SD/bugos-update-doosjes.service.load"
run_gm restore
klopt '! grep -q "bugos-update-doosjes.service" "$PAUSED" && grep -qx "restart.bugos-cloud-backup.service" "$PAUSED"' \
    "game mode 2.0: but not a service that is not there any more"
rm -f "$SD/start-fails"
echo active >"$SD/bugos-game-mode-helper.service"
run_gm restore-at-login
klopt '[ -e "$PAUSED" ]' "game mode 2.0: at login, while the helper of this session runs, the state file is its own"
echo inactive >"$SD/bugos-game-mode-helper.service"
run_gm restore-at-login
klopt '[ ! -e "$PAUSED" ] && [ "$(unit_state bugos-updatecheck.timer)$(unit_state bugos-update-doosjes.timer)" = activeactive ]' \
    "game mode 2.0: the next login brings back the timers the ended session paused"
klopt '[ "$(unit_state bugos-cloud-backup.service)" = active ]' "game mode 2.0: and starts the backup again"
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
klopt 'grep -q "start --no-block bugos-cloud-backup.service" "$SD/log" && grep -q "start bugos-updatecheck.timer" "$SD/log" && grep -q "start --no-block bugos-game-mode-helper.service" "$SD/log"' \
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
klopt '[ ! -e "$TMP/key-BugOSAllowCalls" ]' "game mode 2.0: after 'uit', the key is gone and Priority notifications decide about calls again"
# The setting 'Let calls through during game mode' (Settings > Apps and gaming): on by default, 'calls uit' keeps
# calls quiet too, and changing it while game mode is on applies at once.
calls_status() { HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" calls status 2>/dev/null; }
klopt '[ "$(calls_status)" = aan ]' "calls setting: on by default"
run_gm calls uit
klopt '[ "$(calls_status)" = uit ] && [ ! -e "$TMP/key-BugOSAllowCalls" ]' \
    "calls setting: 'calls uit' while game mode is off only saves the setting"
begin
run_gm aan
klopt '[ "$(cat "$TMP/key-BugOSAllowCalls" 2>/dev/null)" = false ]' \
    "calls setting off: game mode 'aan' keeps calls quiet (BugOSAllowCalls=false, over the priority list)"
run_gm calls aan
klopt '[ "$(calls_status)" = aan ] && [ "$(cat "$TMP/key-BugOSAllowCalls" 2>/dev/null)" = true ]' \
    "calls setting: turned on while game mode is on, calls get through at once"
run_gm calls uit
klopt '[ "$(cat "$TMP/key-BugOSAllowCalls" 2>/dev/null)" = false ]' \
    "calls setting: turned off while game mode is on, calls are quiet at once"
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
echo '[["idle","BugOS game mode","Game mode is on","block",0,10]]' >"$TMP/inhibitors"
begin_tijd=$SECONDS
wacht
klopt '[ $? -eq 0 ] && [ $((SECONDS - begin_tijd)) -lt 2 ]' "update wait: such an inhibitor of root (not a normal account) does not count"
echo '[["idle","BugOS game mode","Game mode is on","block",1000,10]]' >"$TMP/inhibitors"
(sleep 3 && echo '[]' >"$TMP/inhibitors") &
begin_tijd=$SECONDS
wacht
klopt '[ $? -eq 0 ] && [ $((SECONDS - begin_tijd)) -ge 2 ] && grep -q "Game mode is off" "$TMP/wacht"' \
    "update wait: while someone plays the update waits, and runs when game mode is off ($((SECONDS - begin_tijd)) s)"
wait
echo '[["idle","BugOS game mode","Game mode is on","block",1000,10]]' >"$TMP/inhibitors"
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
# --- Performance overlay (bugos-game-mode overlay ...) -----------------------------------------------------------
# Levels write MangoHud keys to ~/.config/MangoHud/bugos.conf (the folder the Steam Flatpak can read), game mode and
# the Meta+Alt+F shortcut flip 'no_display' in place, and every change goes to the journal (logger).
OV="$TMP/ov"
rm -rf "$OV"
mkdir -p "$OV/home"
OVCF="$OV/home/.config"
OVCONF="$OVCF/MangoHud/bugos.conf"
OVOLD="$OVCF/bugos/mangohud.conf"
OVENV="$OVCF/environment.d/80-bugos-mangohud.conf"
nep systemctl 'echo "systemctl $*" >>"'"$OV"'/systemctl.log"; exit 0'
nep logger 'echo "$*" >>"'"$OV"'/journal"'
nep gdbus 'echo "gdbus $*" >>"'"$OV"'/osd"; exit 0'
nep notify-send 'echo "notify-send $*" >>"'"$OV"'/osd"; exit 0'
ov() { HOME="$OV/home" XDG_CONFIG_HOME="$OVCF" PATH="$TMP/bin:$PATH" bash "$TMP/spelmodus" "$@" 2>/dev/null; }
# In the session: MangoHud loaded with our file (MANGOHUD=1, MANGOHUD_CONFIGFILE) or with the old one.
ov_new() { MANGOHUD=1 MANGOHUD_CONFIGFILE="$OVCONF" ov "$@"; }
ov_old() { MANGOHUD=1 MANGOHUD_CONFIGFILE="$OVOLD" ov "$@"; }
keys() { grep -v '^#' "${1:-$OVCONF}" | grep -v '^$' | tr '\n' ' ' | sed 's/ $//'; }
klopt '[ "$(ov overlay status)" = fps ] && [ "$(ov overlay position status)" = top-left ]' \
    "overlay: the default level is FPS (today's FPS counter), at the top left"
out="$(ov overlay basic)"
klopt '[ "$(keys)" = "horizontal hud_compact fps frametime cpu_stats gpu_stats frame_timing=0 position=top-left toggle_hud=Shift_R+F12 no_display" ]' \
    "overlay basic: exactly the Basic keys, hidden while game mode is off ($(keys))"
klopt '[ "$(cat "$OVENV")" = "$(printf "MANGOHUD=1\nMANGOHUD_CONFIGFILE=%s" "$OVCONF")" ]' \
    "overlay basic: environment.d loads MangoHud with ~/.config/MangoHud/bugos.conf (the Steam Flatpak reads that folder)"
klopt '[ "$out" = sign-in-needed ] && [ ! -e "$OVOLD" ]' "overlay basic: says a sign-in is needed when this session has no MangoHud"
klopt 'grep -qx -- "-t bugos-game-mode overlay level=basic position=top-left file=$OVCONF visible=0 session_has_layer=0" "$OV/journal"' \
    "overlay: each change is one journal line (logger -t bugos-game-mode) with level, position, file and state"
# shellcheck disable=SC2034  # read in the checks (through eval)
out="$(ov_new overlay fps)"
klopt '[ "$(keys)" = "fps_only position=top-left toggle_hud=Shift_R+F12 no_display" ] && [ -z "$out" ]' \
    "overlay fps: fps_only (and nothing about signing in when the session has MangoHud) ($(keys))"
ov_new overlay detailed >/dev/null
klopt '[ "$(keys)" = "fps frametime frame_timing cpu_stats cpu_temp gpu_stats gpu_temp gpu_power ram vram gamemode position=top-left toggle_hud=Shift_R+F12 no_display" ]' \
    "overlay detailed: fps, frame time graph, CPU/GPU load and temperature, GPU power, RAM, VRAM, GameMode ($(keys))"
ov_new overlay position bottom-right
klopt '[ "$(keys)" = "fps frametime frame_timing cpu_stats cpu_temp gpu_stats gpu_temp gpu_power ram vram gamemode position=bottom-right toggle_hud=Shift_R+F12 no_display" ] && [ "$(ov overlay position status)" = bottom-right ]' \
    "overlay position bottom-right: only the position changes"
klopt '! ov overlay position middle >/dev/null 2>&1 && ! ov overlay huge >/dev/null 2>&1' "overlay: an unknown level or corner is refused"
# Game mode on and off flip no_display (MangoHud reloads the file in place).
# shellcheck disable=SC2034  # read in the checks (through eval)
ino_before="$(stat -c %i "$OVCONF")"
ov_new aan >/dev/null
klopt '! grep -qx no_display "$OVCONF" && grep -qx gpu_temp "$OVCONF"' "overlay: game mode on shows it at once in this session"
ov_new uit >/dev/null
klopt 'grep -qx no_display "$OVCONF" && [ "$(stat -c %i "$OVCONF")" = "$ino_before" ]' \
    "overlay: game mode off hides it again, written in place (the same file, so MangoHud sees the change)"
# The shortcut (bugos-performance-overlay.desktop: overlay toggle).
: >"$OV/osd"
: >"$OV/journal"
# shellcheck disable=SC2034  # read in the checks (through eval)
before="$(grep -vx no_display "$OVCONF")"
ov_new overlay toggle
klopt '! grep -qx no_display "$OVCONF" && [ "$(grep -vx no_display "$OVCONF")" = "$before" ]' \
    "overlay toggle: shows it, without touching the other keys"
klopt 'grep -q "osdService.showText input-gamepad Performance overlay on" "$OV/osd" && grep -qx -- "-t bugos-game-mode overlay toggle visible=1" "$OV/journal"' \
    "overlay toggle: the Plasma OSD says 'Performance overlay on', and the journal 'overlay toggle visible=1'"
ov_new overlay toggle
klopt 'grep -qx no_display "$OVCONF" && grep -q "showText input-gamepad Performance overlay off" "$OV/osd"' \
    "overlay toggle: again hides it ('Performance overlay off')"
nep gdbus 'echo "gdbus $*" >>"'"$OV"'/osd"; exit 1'
: >"$OV/osd"
ov_new overlay toggle
klopt 'grep -q "notify-send.*Performance overlay on" "$OV/osd"' "overlay toggle: without the Plasma OSD (gdbus fails), a notification"
nep gdbus 'echo "gdbus $*" >>"'"$OV"'/osd"; exit 0'
ov_new overlay toggle
: >"$OV/osd"
cp "$OVCONF" "$OV/before"
ov overlay toggle
klopt 'grep -q "showText input-gamepad Sign in again to use the performance overlay." "$OV/osd" && cmp -s "$OVCONF" "$OV/before"' \
    "overlay toggle: MangoHud not loaded in this session: 'Sign in again to use the performance overlay.'"
# Custom: the user's own layout.
mkdir -p "$OVCF/MangoHud"
printf 'fps\ngpu_name\nno_display\nposition=top-right\n' >"$OVCF/MangoHud/MangoHud.conf"
ov_new overlay custom >/dev/null
klopt '[ "$(keys)" = "fps gpu_name position=top-right toggle_hud=Shift_R+F12 no_display" ]' \
    "overlay custom: a copy of the user's MangoHud.conf (its own position kept, its no_display left out) ($(keys))"
printf 'fps\ntoggle_hud=F10\n' >"$OVCF/MangoHud/MangoHud.conf"
ov_new overlay custom >/dev/null
klopt '[ "$(grep -c "^toggle_hud" "$OVCONF")" = 1 ] && grep -qx "toggle_hud=F10" "$OVCONF" && grep -qx "position=bottom-right" "$OVCONF"' \
    "overlay custom: the user's own toggle_hud key stays (no second one); without its own position, ours"
rm -f "$OVCF/MangoHud/MangoHud.conf"
klopt '! ov overlay custom >/dev/null 2>&1' "overlay custom: refused without a MangoHud.conf"
ov_new overlay fps >/dev/null
# Off: no layer from the next sign-in; the file stays (hidden) while this session still loads it.
ov_new overlay off
klopt '[ ! -e "$OVENV" ] && grep -qx no_display "$OVCONF" && grep -q "unset-environment MANGOHUD MANGOHUD_CONFIGFILE" "$OV/systemctl.log"' \
    "overlay off: environment.d no longer loads MangoHud; this session's file stays, hidden (not MangoHud's full HUD)"
ov overlay off
klopt '[ ! -e "$OVENV" ] && [ ! -e "$OVCONF" ]' "overlay off without MangoHud in the session: the file goes too"
: >"$OV/osd"
ov_new overlay toggle
klopt 'grep -q "Performance overlay is turned off" "$OV/osd" && [ ! -e "$OVENV" ]' "overlay toggle while off: says so and turns nothing on"
ov aan >/dev/null
klopt '[ ! -e "$OVENV" ] && [ ! -e "$OVCONF" ]' "overlay off: game mode on does not load MangoHud"
ov uit >/dev/null
# The deprecated 'fps' alias of the old switch.
klopt '[ "$(ov fps status)" = uit ]' "fps status: 'uit' while the overlay is off"
ov fps aan
klopt '[ "$(ov overlay status)" = fps ] && [ "$(ov fps status)" = aan ] && [ -e "$OVENV" ]' "fps aan: level FPS"
ov overlay detailed >/dev/null
ov fps aan
klopt '[ "$(ov overlay status)" = detailed ]' "fps aan: a level that is on stays"
ov fps uit
klopt '[ "$(ov overlay status)" = off ] && [ ! -e "$OVENV" ]' "fps uit: level off"
# Migration from ~/.config/bugos/mangohud.conf ("FPS counter ready at once"), which the Steam Flatpak could not read.
rm -rf "$OVCF"
mkdir -p "$OVCF/bugos" "$OVCF/environment.d"
touch "$OVCF/bugos/fps-meteen"
printf 'no_display\n' >"$OVOLD"
printf 'MANGOHUD=1\nMANGOHUD_CONFIGFILE=%s\n' "$OVOLD" >"$OVENV"
ov_old aan >/dev/null
klopt '! grep -qx no_display "$OVOLD" && ! grep -qx no_display "$OVCONF" && [ "$(keys "$OVOLD")" = "$(keys)" ]' \
    "migration: while this session reads the old file, both files are written (game mode on shows it at once)"
klopt 'grep -qx "MANGOHUD_CONFIGFILE=$OVCONF" "$OVENV"' "migration: the next sign-in uses ~/.config/MangoHud/bugos.conf"
ov_old uit >/dev/null
klopt 'grep -qx no_display "$OVOLD" && grep -qx no_display "$OVCONF"' "migration: game mode off hides it in both"
rm -f "$OVCF/MangoHud/bugos.conf"
printf 'MANGOHUD=1\nMANGOHUD_CONFIGFILE=%s\n' "$OVOLD" >"$OVENV"
touch "$OVCF/bugos/fps-meteen"
rm -f "$OVCF/bugos/overlay"
ov_old restore-at-login
klopt 'grep -qx "MANGOHUD_CONFIGFILE=$OVCONF" "$OVENV" && [ "$(ov overlay status)" = fps ] && [ ! -e "$OVCF/bugos/fps-meteen" ] && [ -e "$OVOLD" ] && grep -qx fps_only "$OVCONF"' \
    "migration at sign-in: 'FPS counter ready at once' becomes level FPS in the new file; the old one stays for this session"
ov_new restore-at-login
klopt '[ ! -e "$OVOLD" ] && [ -e "$OVCONF" ]' "migration: the next sign-in (on the new file) removes the old file"
# Game mode was on across the update with the old MANGOHUD=1 file (MangoHud's full HUD, which game mode could not hide).
rm -rf "$OVCF"
mkdir -p "$OVCF/bugos" "$OVCF/environment.d"
touch "$OVCF/bugos/spelmodus-aan"
printf 'MANGOHUD=1\n' >"$OVCF/environment.d/90-bugos-game-mode.conf"
ov restore-at-login
klopt '[ ! -e "$OVCF/environment.d/90-bugos-game-mode.conf" ] && grep -qx "MANGOHUD_CONFIGFILE=$OVCONF" "$OVENV" && grep -qx fps_only "$OVCONF" && ! grep -qx no_display "$OVCONF"' \
    "migration at sign-in: game mode on with the old MANGOHUD=1 file: the next sign-in uses our file (FPS, visible)"
rm -rf "$OVCF"
ov restore-at-login
klopt '[ ! -e "$OVENV" ] && [ ! -e "$OVCONF" ]' "a new account: nothing is loaded at sign-in until game mode or a level is chosen"
ov aan >/dev/null
klopt 'grep -qx "MANGOHUD_CONFIGFILE=$OVCONF" "$OVENV" && grep -q "showText input-gamepad Game mode is on. Sign in again to use the performance overlay." "$OV/osd"' \
    "a new account: the first 'game mode on' loads MangoHud from the next sign-in, and says so"
ov uit >/dev/null
nep systemctl 'exit 0'
nep gdbus 'exit 0'
nep notify-send 'exit 0'
rm -f "$TMP/bin/logger"
echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
