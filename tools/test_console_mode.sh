#!/usr/bin/bash
# shellcheck disable=SC2016  # the $ in the fake programs and checks is meant (they run later)
# Test of Console mode (bugos-console, bugos-console-root, os-session-select, the Flatpak shims, the user units, the
# vendored gamescope-session scripts and the update pause). With fake programs (pkexec, systemctl, loginctl, flatpak,
# gamescope, ...) and folders in a temporary directory: nothing on this computer changes.
#
# Usage:  bash tools/test_console_mode.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
trap 'jobs -p | xargs -r kill 2>/dev/null; rm -rf "$TMP"' EXIT
failures=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FAIL  $2"; failures=$((failures + 1)); fi; }
fake() { printf '#!/usr/bin/bash\n%s\n' "$2" >"$TMP/bin/$1"; chmod +x "$TMP/bin/$1"; }

SF="$ROOT/system_files"
CONSOLE="$SF/usr/libexec/bugos-console"
HELPER="$SF/usr/libexec/bugos-console-root"
SELECT="$SF/usr/lib/os-session-select"
U="$SF/usr/lib/systemd/user"

mkdir -p "$TMP/bin" "$TMP/home/.config" "$TMP/run" "$TMP/sddm" "$TMP/sessions" "$TMP/flatpak/app" "$TMP/sys/class/drm" \
    "$TMP/dri"
chmod 0700 "$TMP/run"
cp "$SF/usr/share/wayland-sessions/zz-bugos-console.desktop" "$SF/usr/share/wayland-sessions/z-bugos-klassiek.desktop" \
    "$TMP/sessions/"
printf '[Desktop Entry]\nName=BugOS\nExec=startplasma-wayland\n' >"$TMP/sessions/plasma.desktop"
printf 'UID_MIN %s\nUID_MAX 60000\n' "$(id -u)" >"$TMP/login.defs"
echo sddm >"$TMP/screen"
ME="$(id -un)"
LOG="$TMP/journal"
: >"$LOG"

# --- Fake programs ---------------------------------------------------------------------------------------------------
fake logger 'exit 0'
# pkexec: like the real one, the user is PKEXEC_UID (this test's user). Unlike the real one it keeps the environment,
# so the helper uses the test's folders.
fake pkexec 'echo "$*" >>"'"$TMP"'/pkexec.log"; PKEXEC_UID="$(id -u)" exec "$@"'
fake bugos-inlogscherm 'cat "'"$TMP"'/screen"'
# systemctl: every call in a log; is-active from state files ($TMP/unit-<name>); start of a switch unit succeeds
# unless $TMP/no-user-manager exists.
fake systemctl 'echo "$*" >>"'"$TMP"'/systemctl.log"
if [ "$1" = --user ] && [ "$2" = is-active ]; then cat "'"$TMP"'/unit-$3" 2>/dev/null || echo inactive; exit 0; fi
if [ "$1" = --user ] && [ "$2" = start ] && [ -e "'"$TMP"'/no-user-manager" ]; then exit 1; fi
exit 0'
fake systemd-inhibit 'echo "$*" >>"'"$TMP"'/inhibit.log"; exec sleep 300'
fake notify-send 'echo "$*" >>"'"$TMP"'/notify.log"; cat "'"$TMP"'/notify-answer" 2>/dev/null; exit 0'
fake journalctl 'echo "-- Boot 1 --"; echo "2026-12-16T10:00:00+01:00 bugos-console[1]: session: Steam or gamescope stopped after 1s"'
fake flatpak 'echo "$*" >>"'"$TMP"'/flatpak.log"
case "$*" in *-shutdown*) echo inactive >"'"$TMP"'/unit-gamescope-session-plus@bugos-steam.service";; esac
case "$1" in ps) cat "'"$TMP"'/flatpak-ps" 2>/dev/null;; esac
exit 0'
fake loginctl 'echo "$*" >>"'"$TMP"'/loginctl.log"
case "$1" in
show-user) echo c3;;
show-session) cat "'"$TMP"'/session-state" 2>/dev/null || exit 1;;
esac
exit 0'
fake gdbus 'echo "$*" >>"'"$TMP"'/gdbus.log"; [ -e "'"$TMP"'/signout-works" ] && rm -f "'"$TMP"'/session-state"; exit 0'
fake bugos-vraag 'echo "$1|$2" >>"'"$TMP"'/vraag.log"; exit 0'
fake steam 'echo "$*" >>"'"$TMP"'/steam.log"'
fake steam-shortcuts 'echo "$*" >>"'"$TMP"'/steam-shortcuts.log"'

export HOME="$TMP/home" XDG_CONFIG_HOME="$TMP/home/.config" XDG_STATE_HOME="$TMP/home/.local/state" \
    XDG_DATA_HOME="$TMP/home/.local/share" XDG_RUNTIME_DIR="$TMP/run" LANG=en_US.UTF-8 LANGUAGE=en LC_ALL= \
    BUGOS_LIB="$SF/usr/share/bugos/lib.sh" BUGOS_VRAAG="$TMP/bin/bugos-vraag" BUGOS_CONSOLE_LOG="$LOG" \
    BUGOS_CONSOLE_SELF="$CONSOLE" BUGOS_CONSOLE_ROOT_HELPER="$HELPER" BUGOS_SDDM_CONF_DIR="$TMP/sddm" \
    BUGOS_PLASMALOGIN_CONF_DIR="$TMP/plasmalogin.conf.d" \
    BUGOS_WAYLAND_SESSIONS="$TMP/sessions" BUGOS_INLOGSCHERM="$TMP/bin/bugos-inlogscherm" BUGOS_LOGIN_DEFS="$TMP/login.defs" \
    BUGOS_GAMESCOPE="$TMP/bin/gamescope" BUGOS_CONSOLE_SESSION_CMD="$TMP/bin/fake-session" \
    BUGOS_OS_SESSION_SELECT="$TMP/bin/os-session-select" BUGOS_CONSOLE_SHIM_DIR="$SF/usr/share/bugos/console/shim" \
    BUGOS_CONSOLE_DRM_RESET="$SF/usr/share/bugos/console/drm-reset.py" BUGOS_DRI="$TMP/dri" \
    BUGOS_FLATPAK_SYSTEM_DIR="$TMP/flatpak" BUGOS_STEAM_RPM="$TMP/no-steam" BUGOS_SYS="$TMP/sys" \
    BUGOS_CONSOLE_GRACE=2 BUGOS_CONSOLE_PREVIOUS_WAIT=2 BUGOS_CONSOLE_END_WAIT=1 BUGOS_CONSOLE_STEAM_WAIT=3 \
    BUGOS_CONSOLE_SIGNOUT_WAIT=2 BUGOS_CONSOLE_STEP=1 BUGOS_STEAM_SHORTCUTS="$TMP/bin/steam-shortcuts" PATH="$TMP/bin:$PATH"
fake gamescope 'exit 0'
fake os-session-select 'echo "$*" >>"'"$TMP"'/os-session-select.log"'
STATE="$XDG_STATE_HOME/bugos-console"
RUN="$XDG_RUNTIME_DIR/bugos-console"
SHARED="$RUN/shared"
ONESHOT="$TMP/sddm/zz-bugos-session.conf"
install_flatpak_steam() {
    mkdir -p "$TMP/flatpak/app/com.valvesoftware.Steam/current/active"
    printf '[Application]\nname=com.valvesoftware.Steam\n\n[Environment]\nPATH=/app/bin:/app/utils/bin:/usr/bin\nTZ=\n' \
        >"$TMP/flatpak/app/com.valvesoftware.Steam/current/active/metadata"
}
reset_logs() { rm -f "$TMP"/*.log; : >"$LOG"; }
in_console_marker() { mkdir -p "$RUN"; sleep 300 & echo "$!" >"$RUN/session-active"; }

# --- 1. The session file ---------------------------------------------------------------------------------------------
D="$SF/usr/share/wayland-sessions/zz-bugos-console.desktop"
klopt 'grep -qx "Name=BugOS Console mode" "$D" && grep -qx "Exec=/usr/libexec/bugos-console session" "$D" && grep -qx "DesktopNames=gamescope" "$D" && grep -qx "TryExec=/usr/bin/gamescope" "$D"' \
    "session file: 'BugOS Console mode', runs bugos-console session in gamescope"
klopt '[ "$(cd "$SF/usr/share/wayland-sessions" && { ls; echo plasma.desktop; } | LC_ALL=C sort | tail -1)" = zz-bugos-console.desktop ]' \
    "session file: sorts after every other session (SDDM never picks it for a new user)"
klopt '! grep -rqs "Session=zz-bugos-console" "$SF/etc" "$SF/usr/lib/sddm"' \
    "no SDDM configuration in the image makes Console mode a default"
klopt '! grep -rqs -e "talk-name=org.freedesktop.Flatpak" -e "flatpak-spawn" "$CONSOLE" "$SF/usr/share/bugos/console" "$SF/usr/share/gamescope-session-plus"' \
    "the Steam Flatpak never gets org.freedesktop.Flatpak (a full sandbox escape)"

# --- 2. Vendored scripts: pinned, unchanged, licensed, executable ------------------------------------------------------
UP="$SF/usr/share/gamescope-session-plus/UPSTREAM"
vendored_ok=1
vendored_n=0
while read -r path _repo commit _file sum; do
    case "$path" in /*) ;; *) continue ;; esac
    vendored_n=$((vendored_n + 1))
    [ "${#commit}" -eq 40 ] || vendored_ok=0
    got="$(grep -v '^# --- ' "$SF$path" 2>/dev/null | sha256sum | cut -d' ' -f1)"
    if [ "$got" != "$sum" ]; then
        echo "      $path: sha256 $got, expected $sum"
        vendored_ok=0
    fi
done <"$UP"
klopt '[ "$vendored_ok" = 1 ] && [ "$vendored_n" -ge 6 ]' \
    "vendored: $vendored_n files match the pinned upstream commit (sha256 without the BugOS header)"
klopt 'grep -q "MIT License" "$SF/usr/share/gamescope-session-plus/LICENSE.gamescope-session" && grep -q "MIT License" "$SF/usr/share/gamescope-session-plus/LICENSE.gamescope-session-steam"' \
    "vendored: both MIT licence texts are installed"
klopt 'grep -q "73d2da84ace7f41006a0f85bd2fdb19ef593a464" "$ROOT/NOTICE.md" && grep -q "1a3fdb7fa15a4bba7204bef69702b7a10a297828" "$ROOT/NOTICE.md"' \
    "vendored: NOTICE.md names both pinned commits"
exec_ok=1
for f in /usr/bin/gamescope-session-plus /usr/bin/steamos-session-select /usr/lib/os-session-select \
    /usr/share/gamescope-session-plus/gamescope-session-plus /usr/libexec/bugos-console /usr/libexec/bugos-console-root; do
    [ -x "$SF$f" ] || { echo "      not executable in the repository: $f"; exec_ok=0; }
    covered=0
    for p in $(sed -n 's/^chmod 0755 //p' "$ROOT/build_files/build.sh"); do
        # shellcheck disable=SC2053  # $p is a glob pattern on purpose
        [[ "$f" == $p ]] && covered=1
    done
    [ "$covered" = 1 ] || { echo "      no chmod 0755 line in build.sh: $f"; exec_ok=0; }
done
klopt '[ "$exec_ok" = 1 ]' "executables: in the repository and in the image (build.sh chmod 0755)"
klopt 'grep -qx "systemctl --global enable bugos-console-login.service bugos-console-desktop.service" "$ROOT/build_files/build.sh"' \
    "build.sh: the login hook and the desktop notice are enabled for every user"

# --- 3. Polkit and units ---------------------------------------------------------------------------------------------
POL="$SF/usr/share/polkit-1/actions/org.bugos.console.policy"
klopt 'python3 - "$POL" <<"EOF"
import sys, xml.etree.ElementTree as ET
acts = {a.get("id"): a for a in ET.parse(sys.argv[1]).getroot().iter("action")}
def d(a, k): return acts[a].find("defaults/" + k).text
def ann(a): return {x.get("key"): x.text for x in acts[a].iter("annotate")}
s, au, c = "org.bugos.console.session", "org.bugos.console.autostart", "org.bugos.console.clear"
ok = (d(s, "allow_active") == "yes" and d(s, "allow_any") == "no" and d(s, "allow_inactive") == "no"
      and d(c, "allow_active") == "yes" and d(c, "allow_any") == "no" and d(c, "allow_inactive") == "yes"
      and ann(c) == {"org.freedesktop.policykit.exec.path": "/usr/libexec/bugos-console-root",
                     "org.freedesktop.policykit.exec.argv1": "clear"}
      and d(au, "allow_active") == "auth_admin_keep" and d(au, "allow_any") == "auth_admin"
      and ann(s) == {"org.freedesktop.policykit.exec.path": "/usr/libexec/bugos-console-root",
                     "org.freedesktop.policykit.exec.argv1": "session"}
      and ann(au)["org.freedesktop.policykit.exec.argv1"] == "autostart")
sys.exit(0 if ok else 1)
EOF' "polkit: switching needs no password in the active session only (undoing it also in one that is not active); Start in Console mode asks an administrator"
units_ok() {
    command -v systemd-analyze >/dev/null 2>&1 || return 0
    local d out
    d="$(mktemp -d "$TMP/units.XXXX")" && [ -d "$d" ] || return 1
    cp "$U"/bugos-console-* "$U/gamescope-session-plus@.service" "$d/"
    mv "$d/bugos-console-switch@.service" "$d/bugos-console-switch@desktop.service"
    mv "$d/gamescope-session-plus@.service" "$d/gamescope-session-plus@bugos-steam.service"
    out="$(XDG_RUNTIME_DIR="$TMP/run" systemd-analyze --user verify --man=no "$d"/* 2>&1 |
        grep -v -E "is not executable|Failed to (connect|lookup|initialize|open)|not running")"
    [ -z "$out" ] || echo "      $out"
    [ -z "$out" ]
}
klopt 'units_ok' "units: systemd-analyze finds no errors in the console units and the vendored session unit"
klopt 'grep -qx "PathExists=%t/bugos-console/shared/request" "$U/bugos-console-bridge.path" && grep -qx "Unit=bugos-console-bridge.service" "$U/bugos-console-bridge.path" && grep -qx "ExecStart=/usr/libexec/bugos-console bridge" "$U/bugos-console-bridge.service"' \
    "bridge: a .path unit watches the request file and runs bugos-console bridge"
klopt 'grep -qx "WantedBy=graphical-session-pre.target" "$U/bugos-console-login.service" && grep -qx "PartOf=graphical-session-pre.target" "$U/bugos-console-login.service" && grep -qx "ExecStart=/usr/libexec/bugos-console do-switch %i" "$U/bugos-console-switch@.service"' \
    "units: the login hook runs at every sign-in; the switch runs in its own unit"

# --- 4. The root helper: one-shot and Start in Console mode ------------------------------------------------------------
reset_logs
touch -d "2099-01-01" "$TMP/sddm/40-from-the-future.conf"
out="$(PKEXEC_UID="$(id -u)" bash "$HELPER" session console 2>&1)"
klopt '[ "$out" = zz-bugos-console.desktop ] && grep -qx "User=$ME" "$ONESHOT" && grep -qx "Session=zz-bugos-console.desktop" "$ONESHOT" && grep -qx "Relogin=true" "$ONESHOT" && grep -qx "\[Autologin\]" "$ONESHOT"' \
    "one-shot: [Autologin] for this user, to Console mode, Relogin=true ($out)"
klopt '[ "$(stat -c %Y "$ONESHOT")" -le "$(date +%s)" ] && [ "$(stat -c %Y "$TMP/sddm/40-from-the-future.conf")" -le "$(date +%s)" ] && [ ! -e "$ONESHOT.new" ]' \
    "one-shot: no time in the future (also another file there is set back to now: Bazzite #6199), no .new left"
klopt 'grep -q "had a time in the future" "$LOG" && grep -q "one-shot written: next sign-in of $ME goes to zz-bugos-console.desktop" "$LOG"' \
    "one-shot: both steps are in the journal"
rm -f "$TMP/sddm/40-from-the-future.conf"
PKEXEC_UID="$(id -u)" bash "$HELPER" session desktop >/dev/null 2>&1
klopt 'grep -qx "Session=plasma.desktop" "$ONESHOT" && grep -qx "Relogin=true" "$ONESHOT"' "one-shot to the desktop: plasma.desktop"
PKEXEC_UID="$(id -u)" bash "$HELPER" session desktop z-bugos-klassiek >/dev/null 2>&1
klopt 'grep -qx "Session=z-bugos-klassiek.desktop" "$ONESHOT"' "one-shot to the desktop: the session that was left (BugOS classic)"
ok_names=1
for bad in zz-bugos-console ../../etc/passwd "plasma.desktop
User=root" nothing-here ""; do
    PKEXEC_UID="$(id -u)" bash "$HELPER" session desktop "$bad" >/dev/null 2>&1
    grep -qx "Session=plasma.desktop" "$ONESHOT" && [ "$(grep -c "^User=" "$ONESHOT")" = 1 ] || { echo "      '$bad'"; ok_names=0; }
done
klopt '[ "$ok_names" = 1 ]' "one-shot to the desktop: Console mode itself, a path, an injected line or a missing session give plasma.desktop"
# A one-shot is only for the SDDM that runs: at SDDM's start (boot, power cut during a switch) it is cleared.
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
touch -d "2 hours ago" "$ONESHOT"
klopt 'grep -qx "ExecStartPre=-/usr/libexec/bugos-console-root boot" "$SF/usr/lib/systemd/system/sddm.service.d/60-bugos-console.conf"' \
    "boot: sddm.service runs 'bugos-console-root boot' before SDDM starts"
PKEXEC_UID="$(id -u)" bash "$HELPER" boot >/dev/null 2>&1
rc=$?
klopt '[ "$rc" = 2 ] && grep -qx "Relogin=true" "$ONESHOT"' "boot: not through pkexec (refused, $rc)"
(unset PKEXEC_UID SUDO_USER; bash "$HELPER" boot >/dev/null 2>&1)
klopt '[ $? = 0 ] && grep -qx "Relogin=false" "$ONESHOT" && ! grep -q "^User=" "$ONESHOT" && grep -q "switch to zz-bugos-console.desktop was still pending when SDDM started; cleared" "$LOG"' \
    "boot: a one-shot left from before SDDM started is cleared (no sign-in without a password after a power cut)"
(unset PKEXEC_UID SUDO_USER; bash "$HELPER" boot >/dev/null 2>&1)
klopt '[ $? = 0 ] && grep -qx "Relogin=false" "$ONESHOT"' "boot: nothing pending, nothing to do"
PKEXEC_UID="$(id -u)" bash "$HELPER" clear >/dev/null 2>&1
klopt 'grep -qx "Relogin=false" "$ONESHOT" && ! grep -q "^User=" "$ONESHOT" && ! grep -q "^Session=" "$ONESHOT"' \
    "clear: the file stays with Relogin=false (SDDM keeps a removed key in memory)"
# SDDM's automatic sign-in uses a one-shot up as root (pam_exec in sddm-autologin), whatever the user's own units do:
# an account that masks bugos-console-login.service must not get signed in again after every sign-out.
autologin_used() { (unset PKEXEC_UID SUDO_USER; PAM_TYPE=open_session PAM_USER="$ME" bash "$HELPER" autologin-used >/dev/null 2>&1); }
klopt 'grep -Eq "^[^#]*pam_exec\.so.*/usr/libexec/bugos-console-root autologin-used" "$ROOT/build_files/build.sh"' \
    "autologin-used: build.sh puts the hook in SDDM's automatic sign-in (sddm-autologin, pam_exec)"
PKEXEC_UID="$(id -u)" bash "$HELPER" session desktop >/dev/null 2>&1
autologin_used
klopt 'grep -qx "Relogin=false" "$ONESHOT" && ! grep -q "^User=" "$ONESHOT"' \
    "autologin-used: a switch to the desktop is used up as root when SDDM signs in with it"
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
autologin_used
klopt 'grep -qx "Relogin=true" "$ONESHOT" && grep -qx "User=$ME" "$ONESHOT"' \
    "autologin-used: a switch to Console mode keeps one retry (a failed start signs in to Console mode once more)"
autologin_used
klopt 'grep -qx "Relogin=false" "$ONESHOT" && ! grep -q "^User=" "$ONESHOT"' \
    "autologin-used: ... and is used up as root at its second sign-in, so it never signs in after every sign-out"
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
PKEXEC_UID="$(id -u)" bash "$HELPER" autologin-used >/dev/null 2>&1
rc=$?
(unset PKEXEC_UID SUDO_USER; PAM_TYPE=close_session bash "$HELPER" autologin-used >/dev/null 2>&1)
klopt '[ "$rc" = 2 ] && grep -qx "Relogin=true" "$ONESHOT" && ! grep -q "signed in once" "$ONESHOT"' \
    "autologin-used: not through pkexec ($rc), and only when a session opens"
# B164: the sign-in screen refuses the automatic sign-in (a child whose allowed hours just ended).
PKEXEC_UID="$(id -u)" bash "$HELPER" autologin-refused >/dev/null 2>&1
rc=$?
klopt '[ "$rc" = 2 ] && grep -qx "Relogin=true" "$ONESHOT"' "autologin-refused: not through pkexec ($rc)"
(unset PKEXEC_UID SUDO_USER; PAM_TYPE=account PAM_USER="$ME" bash "$HELPER" autologin-refused >/dev/null 2>&1)
rc=$?
klopt '[ "$rc" = 0 ] && grep -qx "Relogin=false" "$ONESHOT" && ! grep -q "^User=" "$ONESHOT" && grep -q "automatic sign-in of $ME was refused" "$LOG"' \
    "autologin-refused: the one-shot goes, so nobody's sign-out signs this user in later ($rc)"
before="$(stat -c %Y.%s "$ONESHOT")"
(unset PKEXEC_UID SUDO_USER; PAM_TYPE=account PAM_USER="$ME" bash "$HELPER" autologin-refused >/dev/null 2>&1)
klopt '[ $? = 0 ] && [ "$(stat -c %Y.%s "$ONESHOT")" = "$before" ]' "autologin-refused: nothing pending, nothing to do"
PKEXEC_UID="$(id -u)" bash "$HELPER" clear >/dev/null 2>&1
echo plasma >"$TMP/screen"
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
rc=$?
klopt '[ "$rc" = 3 ] && grep -qx "Relogin=false" "$ONESHOT"' "Plasma Login (not SDDM): no one-shot, code 3 ($rc)"
echo sddm >"$TMP/screen"
(unset PKEXEC_UID SUDO_USER; bash "$HELPER" session console >/dev/null 2>&1)
rc=$?
klopt '[ "$rc" = 2 ]' "without pkexec and without a user name: refused ($rc)"
PKEXEC_UID="$(id -u)" bash "$HELPER" session bogus >/dev/null 2>&1
klopt '[ $? = 2 ] && grep -qx "Relogin=false" "$ONESHOT"' "unknown session word: refused"
PKEXEC_UID="$(id -u)" bash "$HELPER" autostart on >/dev/null 2>&1
klopt 'grep -qx "User=$ME" "$TMP/sddm/60-bugos-console.conf" && grep -qx "Session=zz-bugos-console.desktop" "$TMP/sddm/60-bugos-console.conf" && ! grep -q Relogin "$TMP/sddm/60-bugos-console.conf"' \
    "Start in Console mode on: a persistent drop-in (60-, before the one-shot zz-)"
klopt '[ "$(bash "$CONSOLE" autostart status)" = on ]' "Start in Console mode: status says on"
klopt 'grep -q "^# BugOS: Start in Console mode for $ME (Settings > Apps and gaming > Console mode)" "$TMP/sddm/60-bugos-console.conf"' \
    "Start in Console mode: the file names the page it comes from"
PKEXEC_UID="$(id -u)" bash "$HELPER" autostart off >/dev/null 2>&1
klopt '[ ! -e "$TMP/sddm/60-bugos-console.conf" ] && [ "$(bash "$CONSOLE" autostart status)" = off ]' "Start in Console mode off: the drop-in is gone"
# The password prompt cancelled (126) or not allowed (127): passed on, so Settings shows no error.
install_flatpak_steam
fake pkexec 'exit 126'
bash "$CONSOLE" autostart on >/dev/null 2>&1
rc126=$?
fake pkexec 'exit 127'
bash "$CONSOLE" autostart on >/dev/null 2>&1
rc127=$?
fake pkexec 'exit 1'
bash "$CONSOLE" autostart on >/dev/null 2>&1
rc1=$?
klopt '[ "$rc126" = 126 ] && [ "$rc127" = 127 ] && [ "$rc1" = 1 ] && [ ! -e "$TMP/sddm/60-bugos-console.conf" ]' \
    "autostart: Cancel (126) and not allowed (127) are passed on; another failure is 1 ($rc126 $rc127 $rc1)"
fake pkexec 'echo "$*" >>"'"$TMP"'/pkexec.log"; PKEXEC_UID="$(id -u)" exec "$@"'
mv "$TMP/flatpak/app/com.valvesoftware.Steam" "$TMP/steam-later"
# Sign-in options: turning off "sign in automatically" (bugos-login uit) also turns off Start in Console mode for that
# user, and only for that user; the Accounts code counts the Console file and skips the one-shot.
PKEXEC_UID="$(id -u)" bash "$HELPER" autostart on >/dev/null 2>&1
sed -e "s|/usr/lib/plasmalogin|$TMP/no-plasmalogin|" -e "s|/etc/plasmalogin.conf.d|$TMP/plasmalogin.conf.d|" \
    -e "s|/etc/sddm.conf.d|$TMP/sddm|g" -e "s|/etc/login.defs|$TMP/login.defs|" "$SF/usr/bin/bugos-login" >"$TMP/bugos-login"
fake id 'case "$*" in "-u") echo 0 ;; *) /usr/bin/id "$@" ;; esac'
sed -i "s|^User=$ME\$|User=someone-else|" "$TMP/sddm/60-bugos-console.conf"
bash "$TMP/bugos-login" uit "$ME" >/dev/null 2>&1
klopt '[ -e "$TMP/sddm/60-bugos-console.conf" ]' "bugos-login uit: another user's Start in Console mode stays"
# B161: one automatic sign-in per computer, and the last choice counts. SDDM would take the 60- file of the other person.
bash "$TMP/bugos-login" aan "$ME" >/dev/null 2>&1
klopt '[ ! -e "$TMP/sddm/60-bugos-console.conf" ] && grep -qx "User=$ME" "$TMP/sddm/50-bugos-login.conf"' \
    "bugos-login aan: another user's Start in Console mode goes, so this user is the one who signs in"
mkdir -p "$TMP/plasmalogin.conf.d"
sed -i "s|^User=.*|User=someone-else|" "$TMP/sddm/50-bugos-login.conf"
cp "$TMP/sddm/50-bugos-login.conf" "$TMP/plasmalogin.conf.d/"
PKEXEC_UID="$(/usr/bin/id -u)" bash "$HELPER" autostart on >/dev/null 2>&1
klopt '[ ! -e "$TMP/sddm/50-bugos-login.conf" ] && [ ! -e "$TMP/plasmalogin.conf.d/50-bugos-login.conf" ] && grep -qx "User=$ME" "$TMP/sddm/60-bugos-console.conf"' \
    "Start in Console mode on: another user's sign-in without a password goes, for both sign-in screens"
bash "$TMP/bugos-login" aan "$ME" >/dev/null 2>&1
PKEXEC_UID="$(/usr/bin/id -u)" bash "$HELPER" autostart on >/dev/null 2>&1
klopt 'grep -qx "User=$ME" "$TMP/sddm/50-bugos-login.conf" && grep -qx "User=$ME" "$TMP/sddm/60-bugos-console.conf"' \
    "both for the same user: they stay next to each other"
sed -i "s|^User=someone-else\$|User=$ME|" "$TMP/sddm/60-bugos-console.conf"
printf '[Autologin]\nUser=%s\nSession=plasma\n' "$ME" >"$TMP/sddm/50-bugos-login.conf"
bash "$TMP/bugos-login" uit "$ME" >/dev/null 2>&1
rc=$?
rm -f "$TMP/bin/id"
klopt '[ "$rc" = 0 ] && [ ! -e "$TMP/sddm/60-bugos-console.conf" ] && [ ! -e "$TMP/sddm/50-bugos-login.conf" ]' \
    "bugos-login uit: no automatic sign-in left behind, Start in Console mode included ($rc)"
PKEXEC_UID="$(id -u)" bash "$HELPER" autostart on >/dev/null 2>&1
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
klopt 'python3 -I - "$SF/usr/lib/bugos/python" "$TMP/sddm" "$ME" <<"EOF"
import os, sys
sys.path.insert(0, sys.argv[1])
import bugos_config  # noqa: F401  (loads bugos_config_account the way the apps do)
import bugos_config_account as ca
d, me = sys.argv[2], sys.argv[3]
ca.inlog_bestanden = lambda: (d,)
ca.CONSOLE_AUTOSTART = d + "/60-bugos-console.conf"
on = ca.lees_autologin(ca._inlog_teksten(), me)
os.rename(d + "/60-bugos-console.conf", d + "/60-away")
oneshot_only = ca.lees_autologin(ca._inlog_teksten(), me)
os.rename(d + "/60-away", d + "/60-bugos-console.conf")
ca.inlog_bestanden = lambda: (d + "-plasmalogin-elsewhere",)
other_screen = ca.lees_autologin(ca._inlog_teksten(), me)
sys.exit(0 if on and not oneshot_only and other_screen else 1)
EOF' "Sign-in options: Start in Console mode shows as signing in automatically (also with Plasma Login's folder), a pending one-shot does not"
PKEXEC_UID="$(id -u)" bash "$HELPER" autostart off >/dev/null 2>&1
PKEXEC_UID="$(id -u)" bash "$HELPER" clear >/dev/null 2>&1

# --- 5. Status (what Settings shows) -----------------------------------------------------------------------------------
status_json() { bash "$CONSOLE" status --json; }
klopt '[ "$(status_json | jq -r ".available, .reason")" = "$(printf "false\nno-steam")" ]' \
    "status: no Steam: not available, reason no-steam"
install_flatpak_steam
klopt '[ "$(status_json | jq -c "[.available, .reason, .steam, .session_active, .autostart, .last_failure, .switching, .beta]")" = "[true,\"\",\"flatpak\",false,false,null,false,true]" ]' \
    "status: Steam Flatpak, SDDM: available ($(status_json))"
echo plasma >"$TMP/screen"
klopt '[ "$(status_json | jq -r .reason)" = login-screen ] && [ "$(bash "$CONSOLE" switch console)" = "Not available with this sign-in screen." ]' \
    "status: Plasma Login: reason login-screen; switch console says so (code 3)"
echo sddm >"$TMP/screen"
mkdir -p "$TMP/sys/class/drm/card1/device" "$TMP/sys/class/drm/card1-DP-1"
echo 0x10de >"$TMP/sys/class/drm/card1/device/vendor"
echo 1 >"$TMP/sys/class/drm/card1/device/boot_vga"
klopt '[ "$(status_json | jq -r .gpu)" = nvidia ] && [ "$(status_json | jq -r .available)" = true ]' \
    "status: Nvidia: still available, gpu says nvidia (Settings shows the beta line)"
echo 0x1002 >"$TMP/sys/class/drm/card1/device/vendor"

# --- 6. Switching from Settings and from Steam --------------------------------------------------------------------------
reset_logs
bash "$CONSOLE" switch console >/dev/null 2>&1
klopt '[ $? = 0 ] && grep -qx -- "--user start --no-block bugos-console-switch@console.service" "$TMP/systemctl.log"' \
    "switch console: handed to bugos-console-switch@console.service (outside the session)"
reset_logs
bash "$CONSOLE" switch desktop >/dev/null 2>&1
klopt '[ $? = 0 ] && [ ! -e "$TMP/systemctl.log" ]' "switch desktop while not in Console mode: nothing happens"
for w in plasma plasma-wayland plasma-wayland-persistent plasma-x11-persistent desktop gamescope; do
    reset_logs
    bash "$SELECT" "$w" >/dev/null 2>&1
    want=desktop
    [ "$w" = gamescope ] && want=console
    klopt 'grep -qx -- "--user start --no-block bugos-console-switch@$want.service" "$TMP/systemctl.log" && grep -q "os-session-select: '"'"'$w'"'"' -> $want" "$LOG"' \
        "os-session-select $w: switch to $want (journal line)"
done
reset_logs
bash "$SELECT" "rm -rf" >/dev/null 2>&1
klopt '[ $? = 1 ] && [ ! -e "$TMP/systemctl.log" ]' "os-session-select: an unknown word does nothing"
reset_logs
touch "$TMP/no-user-manager"
fake fake-console 'echo "$*" >>"'"$TMP"'/fake-console.log"'
BUGOS_CONSOLE_TOOL="$TMP/bin/fake-console" bash "$SELECT" plasma >/dev/null 2>&1
rm -f "$TMP/no-user-manager"
klopt 'grep -qx "do-switch desktop" "$TMP/fake-console.log"' "os-session-select: without a user manager it switches itself"

# Console -> desktop: one-shot to the desktop, Steam closes, the session ends. A symlink planted at the host's switch
# marker (as a sandbox could, if it saw the folder) is replaced, never written through.
reset_logs
in_console_marker
echo active >"$TMP/unit-gamescope-session-plus@bugos-steam.service"
echo "precious user data" >"$HOME/.bashrc"
ln -sfn "$HOME/.bashrc" "$RUN/switching"
bash "$CONSOLE" do-switch desktop >/dev/null 2>&1
klopt 'grep -qx "Session=plasma.desktop" "$ONESHOT" && grep -qx "Relogin=true" "$ONESHOT" && grep -q "run com.valvesoftware.Steam -shutdown" "$TMP/flatpak.log" && [ "$(cat "$RUN/switching")" = desktop ]' \
    "do-switch desktop: one-shot to the desktop, Steam asked to close, switch marked"
klopt '[ "$(cat "$HOME/.bashrc")" = "precious user data" ] && [ ! -L "$RUN/switching" ]' \
    "do-switch desktop: a symlink at the switch marker is replaced; the file it pointed to is unchanged"
rm -f "$RUN/switching"
klopt 'grep -q "switch: Steam closed; the session ends" "$LOG" && ! grep -q -- "--user stop gamescope-session-plus" "$TMP/systemctl.log"' \
    "do-switch desktop: Steam closed by itself, so gamescope is not killed"
reset_logs
echo active >"$TMP/unit-gamescope-session-plus@bugos-steam.service"
fake flatpak 'echo "$*" >>"'"$TMP"'/flatpak.log"; exit 0'
bash "$CONSOLE" do-switch desktop >/dev/null 2>&1
klopt 'grep -q "Steam did not close within 3s; stopping gamescope (SIGTERM)" "$LOG" && grep -qx -- "--user stop gamescope-session-plus@bugos-steam.service" "$TMP/systemctl.log"' \
    "do-switch desktop: Steam hangs: gamescope gets SIGTERM, then the session unit stops"
kill "$(cat "$RUN/session-active")" 2>/dev/null
rm -f "$RUN/session-active" "$RUN/switching" "$TMP/unit-gamescope-session-plus@bugos-steam.service"
fake flatpak 'echo "$*" >>"'"$TMP"'/flatpak.log"
case "$*" in *-shutdown*) echo inactive >"'"$TMP"'/unit-gamescope-session-plus@bugos-steam.service";; esac
case "$1" in ps) cat "'"$TMP"'/flatpak-ps" 2>/dev/null;; esac
exit 0'

# Desktop -> console: one-shot, KDE sign-out; a cancelled sign-out undoes the one-shot.
reset_logs
echo active >"$TMP/session-state"
touch "$TMP/signout-works"
ln -sfn "$HOME/.bashrc" "$RUN/switching"
DESKTOP_SESSION=z-bugos-klassiek bash "$CONSOLE" do-switch console >/dev/null 2>&1
klopt '[ $? = 0 ] && grep -qx "Session=zz-bugos-console.desktop" "$ONESHOT" && grep -q "org.kde.Shutdown.logout" "$TMP/gdbus.log" && grep -q "desktop session c3 ended" "$LOG"' \
    "do-switch console: one-shot to Console mode, then KDE's sign-out (apps can save)"
klopt '[ "$(cat "$HOME/.bashrc")" = "precious user data" ] && [ "$(cat "$STATE/desktop-session")" = z-bugos-klassiek ]' \
    "do-switch console: the switch marker is not written through a symlink; the session left (BugOS classic) is remembered"
rm -f "$RUN/switching"
in_console_marker
echo active >"$TMP/unit-gamescope-session-plus@bugos-steam.service"
bash "$CONSOLE" do-switch desktop >/dev/null 2>&1
klopt 'grep -qx "Session=z-bugos-klassiek.desktop" "$ONESHOT"' "do-switch desktop: back to the session that was left (BugOS classic)"
kill "$(cat "$RUN/session-active")" 2>/dev/null
rm -f "$RUN/session-active" "$RUN/switching" "$STATE/desktop-session"
DESKTOP_SESSION=zz-bugos-console bash "$CONSOLE" switch console >/dev/null 2>&1
klopt '[ ! -e "$STATE/desktop-session" ]' "switch console: Console mode itself is never remembered as the desktop"
DESKTOP_SESSION=/usr/share/wayland-sessions/plasma.desktop bash "$CONSOLE" switch console >/dev/null 2>&1
klopt '[ "$(cat "$STATE/desktop-session")" = plasma ]' "switch console: remembers the desktop session it was started from"
rm -f "$STATE/desktop-session"
reset_logs
echo active >"$TMP/session-state"
touch "$TMP/signout-works"
bash "$CONSOLE" do-switch console >/dev/null 2>&1
reset_logs
rm -f "$TMP/signout-works"
echo active >"$TMP/session-state"
bash "$CONSOLE" do-switch console >/dev/null 2>&1
rc=$?
klopt '[ "$rc" = 1 ] && grep -qx "Relogin=false" "$ONESHOT" && grep -q "Couldn'"'"'t switch to Console mode An app stopped the sign-out." "$TMP/notify.log" && [ "$(status_json | jq .switching)" = false ]' \
    "do-switch console: an app stops the sign-out: one-shot undone, one notification, no switch under way ($rc)"
# B159: the same, and the person switches to another account meanwhile. This session is then not the active one, and
# polkit goes by allow_inactive of the action with that first word.
reset_logs
cat >"$TMP/allow_inactive.py" <<'EOF'
import sys, xml.etree.ElementTree as ET
for a in ET.parse(sys.argv[1]).getroot().iter("action"):
    if any(x.get("key") == "org.freedesktop.policykit.exec.argv1" and x.text == sys.argv[2] for x in a.iter("annotate")):
        print(a.find("defaults/allow_inactive").text)
EOF
fake pkexec '[ ! -e "'"$TMP"'/inactive" ] || [ "$(python3 "'"$TMP"'/allow_inactive.py" "'"$POL"'" "$2")" = yes ] || exit 127
touch "'"$TMP"'/inactive"
PKEXEC_UID="$(id -u)" exec "$@"'
bash "$CONSOLE" do-switch console >/dev/null 2>&1
rc=$?
klopt '[ "$rc" = 1 ] && grep -q "one-shot written: next sign-in of $ME goes to zz-bugos-console.desktop" "$LOG" && grep -qx "Relogin=false" "$ONESHOT" && ! grep -q "could not clear" "$LOG"' \
    "do-switch console: ... also when another account is on the screen by then: no sign-in without a password stays behind"
rm -f "$TMP/inactive"
fake pkexec 'echo "$*" >>"'"$TMP"'/pkexec.log"; PKEXEC_UID="$(id -u)" exec "$@"'
rm -f "$TMP/session-state"

# --- 7. The Flatpak bridge: shims and the host side ------------------------------------------------------------------------
reset_logs
mkdir -p "$SHARED"
rm -f "$SHARED/request"
sh "$SF/usr/share/bugos/console/shim/steamos-session-select" plasma
klopt '[ "$(cat "$SHARED/request")" = desktop ] && [ "$(ls "$SHARED" | grep -v -x -e request | wc -l)" = 0 ]' \
    "shim: 'steamos-session-select plasma' writes only the request word 'desktop', in the shared folder"
rm -f "$SHARED/request"
sh "$SF/usr/share/bugos/console/shim/steamos-session-select" gamescope 2>/dev/null
klopt '[ $? = 1 ] && [ ! -e "$SHARED/request" ]' "shim: any other word: refused, nothing written"
sh "$SF/usr/share/bugos/console/shim/dbus-send" --system --print-reply --dest=org.freedesktop.login1 /org/freedesktop/login1 \
    org.freedesktop.login1.Manager.Suspend boolean:true
klopt '[ "$(cat "$SHARED/request")" = suspend ]' "shim: Steam's logind Suspend call becomes the request word 'suspend'"
rm -f "$SHARED/request"
sh "$SF/usr/share/bugos/console/shim/dbus-send" --session --dest=org.example.Nothing / org.example.Nothing.Ping >/dev/null 2>&1
klopt '[ ! -e "$SHARED/request" ]' "shim: every other dbus-send call goes to the real dbus-send"
echo desktop >"$SHARED/request"
bash "$CONSOLE" bridge
klopt '[ ! -e "$SHARED/request" ] && [ ! -e "$TMP/os-session-select.log" ] && grep -q "outside Console mode; ignored" "$LOG"' \
    "bridge: a request outside Console mode is ignored (and removed)"
in_console_marker
echo desktop >"$SHARED/request"
bash "$CONSOLE" bridge
klopt '[ ! -e "$SHARED/request" ] && grep -qx desktop "$TMP/os-session-select.log"' "bridge: 'desktop' runs os-session-select desktop on the host"
echo suspend >"$SHARED/request"
bash "$CONSOLE" bridge
klopt 'grep -qx suspend "$TMP/systemctl.log"' "bridge: 'suspend' runs systemctl suspend"
echo 'rm -rf /' >"$SHARED/request"
bash "$CONSOLE" bridge
klopt '! grep -q rm "$TMP/systemctl.log" && grep -q "unknown request" "$LOG"' "bridge: anything else is ignored"
# The sandbox can put a symlink or a pipe there: never read through, only removed.
echo poweroff >"$TMP/elsewhere"
ln -s "$TMP/elsewhere" "$SHARED/request"
bash "$CONSOLE" bridge
mkfifo "$SHARED/request"
timeout 10 bash "$CONSOLE" bridge
rc=$?
klopt '[ "$rc" = 0 ] && [ ! -e "$SHARED/request" ] && [ "$(cat "$TMP/elsewhere")" = poweroff ] && ! grep -q poweroff "$TMP/systemctl.log"' \
    "bridge: a symlink or a pipe as the request is removed, not read (no action, no hang)"
kill "$(cat "$RUN/session-active")" 2>/dev/null
rm -f "$RUN/session-active"

# B166: a message in Console mode (bugos-family-root: how much screen time is left). Steam shows it.
reset_logs
bash "$CONSOLE" message "Title" "Text" >/dev/null 2>&1
klopt '[ $? = 1 ] && [ ! -e "$TMP/flatpak.log" ]' "message: only in Console mode"
in_console_marker
bash "$CONSOLE" message "1 minute & 50% left?" "Sla je game op; tot ziens, één keer." >/dev/null 2>&1
klopt '[ $? = 0 ] && grep -Eq "^run com.valvesoftware.Steam -ifrunning steam://open_xdg_notification/\?euid=$(id -u)&pid=[0-9]+&notif_id=[0-9]+&app_name=BugOS&summary=1%20minute%20%26%2050%25%20left%3F&body=Sla%20je%20game%20op%3B%20tot%20ziens%2C%20%C3%A9%C3%A9n%20keer\.$" "$TMP/flatpak.log"' \
    "message: handed to the Steam that runs, as SteamOS does with a notification ($(cat "$TMP/flatpak.log" 2>/dev/null))"
kill "$(cat "$RUN/session-active")" 2>/dev/null
rm -f "$RUN/session-active"

# --- 8. The client: Steam with the console flags, and only the bridge folder shared ---------------------------------------
reset_logs
GAMESCOPE_WAYLAND_DISPLAY=gamescope-0 bash "$CONSOLE" client
klopt 'grep -qx "run --env=PATH=$SHARED/bin:/app/bin:/app/utils/bin:/usr/bin --filesystem=xdg-run/bugos-console/shared --filesystem=xdg-run/gamescope-0 com.valvesoftware.Steam -gamepadui -steamos3 -steampal -steamdeck" "$TMP/flatpak.log"' \
    "client: flatpak run with only the shared subfolder, its shim folder first on Steam's own PATH, and the console flags"
klopt 'grep -qx "login" "$TMP/steam-shortcuts.log"' \
    "client: Add my other games to Steam brings the non-Steam shortcuts up to date before Steam starts"
klopt '[ -x "$SHARED/bin/steamos-session-select" ] && [ -x "$SHARED/bin/dbus-send" ] && [ "$(ls "$SHARED/bin" | wc -l)" = 2 ]' \
    "client: exactly the two shims are in the shared folder, executable"
klopt '! grep -q -e "--filesystem=xdg-run/bugos-console " -e "--filesystem=xdg-run/bugos-console:" "$TMP/flatpak.log"' \
    "client: the host's own state (session-active, switching) is not in what the sandbox sees"
# A symlink left in the shared folder's place (or as its bin folder) is removed, not followed.
mkdir -p "$TMP/victim"
rm -rf "${SHARED:?}/bin"
ln -s "$TMP/victim" "$SHARED/bin"
bash "$CONSOLE" client
klopt '[ -z "$(ls -A "$TMP/victim")" ] && [ -d "$SHARED/bin" ] && [ ! -L "$SHARED/bin" ] && [ -x "$SHARED/bin/dbus-send" ]' \
    "client: a symlink as the shim folder is replaced by a real folder; nothing is written where it pointed"
rm -rf "${SHARED:?}"
ln -s "$TMP/victim" "$SHARED"
bash "$CONSOLE" client
klopt '[ -z "$(ls -A "$TMP/victim")" ] && [ -d "$SHARED" ] && [ ! -L "$SHARED" ]' \
    "client: a symlink as the shared folder is replaced by a real folder"
klopt '! grep -q -e "talk-name" -e "--filesystem=host" -e "--filesystem=home" "$TMP/flatpak.log"' \
    "client: no extra D-Bus names, no host or home access"
reset_logs
echo com.valvesoftware.Steam >"$TMP/flatpak-ps"
fake flatpak 'echo "$*" >>"'"$TMP"'/flatpak.log"; case "$1" in ps) cat "'"$TMP"'/flatpak-ps";; esac; case "$*" in *-shutdown*) : >"'"$TMP"'/flatpak-ps";; esac; exit 0'
bash "$CONSOLE" client
klopt 'grep -q "run com.valvesoftware.Steam -shutdown" "$TMP/flatpak.log" && grep -q "Steam from the desktop still runs; closing it first" "$LOG" && tail -1 "$TMP/flatpak.log" | grep -q -- "-steamos3"' \
    "client: Steam still running from the desktop is closed first, then started with the console flags"
rm -f "$TMP/flatpak-ps"

# --- 9. The session: start, the 20-second rule, two failures -> desktop, clean-up ------------------------------------------
fake fake-session 'echo "start $(date +%s) $*" >>"'"$TMP"'/session.log"; b="$(cat "'"$TMP"'/behaviour")"
case "$b" in fail) exit 1;; switch) sleep 1; echo desktop >"$XDG_RUNTIME_DIR/bugos-console/switching";; run*) sleep "${b#run }";; esac
exit 0'
reset_logs
rm -rf "$STATE"
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
echo fail >"$TMP/behaviour"
bash "$CONSOLE" session >/dev/null 2>&1
klopt '[ "$(cat "$STATE/failures")" = 1 ] && grep -qx "Session=zz-bugos-console.desktop" "$ONESHOT" && [ ! -e "$STATE/notice" ] && grep -q "failed start 1 of 2" "$LOG"' \
    "session: the first quick failure is counted; the one-shot stays, so SDDM tries Console mode once more"
klopt 'grep -q "session: display: no settings file" "$LOG"' \
    "session: the journal says when Settings never wrote the display settings (gamescope picks)"
klopt 'grep -q "bugos-steam" "$TMP/session.log" && grep -q -- "--who=BugOS console mode --why=Console mode --mode=block" "$TMP/inhibit.log"' \
    "session: runs gamescope-session-plus bugos-steam and holds the 'BugOS console mode' inhibitor (updates wait)"
klopt 'grep -qx -- "--user start bugos-console-bridge.path" "$TMP/systemctl.log" && grep -qx -- "--user stop bugos-console-bridge.path bugos-console-bridge.service" "$TMP/systemctl.log" && grep -qx -- "--user unset-environment XDG_DESKTOP_PORTAL_DIR" "$TMP/systemctl.log"' \
    "session: the bridge runs only during the session; portals are given back afterwards"
klopt '[ ! -e "$RUN/session-active" ] && [ ! -e "$SHARED" ] && ! pgrep -f "sleep 300" -P $$ >/dev/null && grep -q "cleanup: no display device in" "$LOG" && grep -q "cleanup: graphical-session.target stopped" "$LOG"' \
    "session: after it ends: marker gone, inhibitor gone, display reset step and graphical-session.target wait in the journal"
bash "$CONSOLE" session >/dev/null 2>&1
klopt '[ "$(cat "$STATE/failures")" = 0 ] && [ "$(cat "$STATE/notice")" = start-failed ] && grep -qx "Session=plasma.desktop" "$ONESHOT" && grep -qx "Relogin=true" "$ONESHOT"' \
    "session: the second quick failure in a row: the next sign-in goes to the desktop, with a notice"
klopt 'grep -q "fallback: next sign-in goes to the desktop (start-failed)" "$LOG" && [ "$(jq -r .last_failure.reason <<<"$(status_json)")" = exited ]' \
    "session: the fallback is in the journal; status shows the last failure"
# The desktop starts: the one-shot is used up at once, and the notice shows once (with Details).
reset_logs
bash "$CONSOLE" login-hook
klopt 'grep -qx "Relogin=false" "$ONESHOT" && grep -q "one-shot (plasma.desktop) used up" "$LOG"' \
    "login hook: the desktop uses up the one-shot right away (a failing desktop gets the sign-in screen, no loop)"
echo details >"$TMP/notify-answer"
bash "$CONSOLE" desktop-ready
rm -f "$TMP/notify-answer"
klopt 'grep -q "Console mode couldn'"'"'t start Console mode closed right after it started." "$TMP/notify.log" && grep -q -- "--action=details=Details" "$TMP/notify.log" && [ ! -e "$STATE/notice" ]' \
    "desktop: one notification 'Console mode couldn't start' with Details; then the notice is gone"
klopt 'grep -q "^info|Console mode couldn'"'"'t start." "$TMP/vraag.log" && grep -q "^10:00:00 session: Steam or gamescope stopped after 1s" "$TMP/vraag.log" && ! grep -q Boot "$TMP/vraag.log"' \
    "desktop: Details shows the reason and the journal lines (bugos-console)"
reset_logs
bash "$CONSOLE" desktop-ready
klopt '[ ! -e "$TMP/notify.log" ]' "desktop: without a notice nothing is shown"

# A good start: after 20 s (here 2) the start counts, the one-shot is used up, the failure count is reset.
reset_logs
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
echo 1 >"$STATE/failures"
echo "run 4" >"$TMP/behaviour"
bash "$CONSOLE" session >/dev/null 2>&1
klopt '[ "$(cat "$STATE/failures")" = 0 ] && grep -qx "Relogin=false" "$ONESHOT" && grep -q "start counted as working" "$LOG" && grep -q "session: ended after" "$LOG"' \
    "session: running past the grace time counts as a good start; the one-shot is used up"
# Ending for a switch is never a failure, even when quick.
reset_logs
echo switch >"$TMP/behaviour"
bash "$CONSOLE" session >/dev/null 2>&1
klopt '[ "$(cat "$STATE/failures")" = 0 ] && grep -q "ended after .* for a switch to desktop" "$LOG"' "session: a quick switch to the desktop is not a failure"
# The previous session's graphical-session.target must be stopped first (Bazzite #4869).
reset_logs
echo deactivating >"$TMP/unit-graphical-session.target"
(sleep 1.2 && echo inactive >"$TMP/unit-graphical-session.target") &
echo "run 0" >"$TMP/behaviour"
begin="$(date +%s.%N)"
bash "$CONSOLE" session >/dev/null 2>&1
started="$(awk '{print $2}' "$TMP/session.log")"
klopt '[ "$started" -ge "${begin%.*}" ] && awk -v s="$started" -v b="$begin" "BEGIN{exit !(s - b >= 1)}" && ! grep -q "still active after" "$LOG"' \
    "session: waits until the previous graphical-session.target is stopped before gamescope starts"
wait
# No Steam at all: straight back to the desktop, with "Install Steam".
reset_logs
mv "$TMP/flatpak/app/com.valvesoftware.Steam" "$TMP/steam-away"
PKEXEC_UID="$(id -u)" bash "$HELPER" session console >/dev/null 2>&1
bash "$CONSOLE" session >/dev/null 2>&1
klopt '[ $? = 1 ] && [ ! -e "$TMP/session.log" ] && [ "$(cat "$STATE/notice")" = no-steam ] && grep -qx "Session=plasma.desktop" "$ONESHOT"' \
    "session without Steam: never starts gamescope; next sign-in goes to the desktop"
bash "$CONSOLE" desktop-ready
klopt 'grep -q "Install Steam to use Console mode." "$TMP/notify.log"' "desktop: the notice says to install Steam"
mv "$TMP/steam-away" "$TMP/flatpak/app/com.valvesoftware.Steam"
PKEXEC_UID="$(id -u)" bash "$HELPER" clear >/dev/null 2>&1

# --- 10. The vendored session with BugOS's Steam session: settings pass through to gamescope and Steam --------------------
# The vendored main script reads sessions.d/<client> from ~/.config/gamescope-session-plus too: put bugos-steam there,
# with the client replaced by a fake that writes down its environment, and a fake gamescope that answers on its socket.
reset_logs
mkdir -p "$HOME/.config/gamescope-session-plus/sessions.d" "$HOME/.config/environment.d"
sed "s|/usr/libexec/bugos-console client|$TMP/bin/fake-client|" "$SF/usr/share/gamescope-session-plus/sessions.d/bugos-steam" \
    >"$HOME/.config/gamescope-session-plus/sessions.d/bugos-steam"
fake fake-client 'env | sort >"'"$TMP"'/client.env"; [ -e "'"$TMP"'/client-reboots" ] && touch "$STEAMOS_STEAM_REBOOT_SENTINEL"; exit 0'
fake gamescope 'if [ "${1:-}" = --help ]; then echo "--prefer-output --adaptive-sync --hdr-enabled --hdr-itm-enabled --custom-refresh-rates --hdr-itm-sdr-nits --hdr-sdr-content-nits"; exit 0; fi
echo "$*" >"'"$TMP"'/gamescope.args"; env | sort >"'"$TMP"'/gamescope.env"
s=""; while [ $# -gt 0 ]; do [ "$1" = -R ] && s="$2"; shift; done
trap "echo TERM >>\"'"$TMP"'/gamescope.signals\"; exit 0" TERM
echo ":7 gamescope-0" >"$s"
while :; do sleep 0.1; done'
fake mangoapp 'sleep 30'
fake reboot 'echo reboot >>"'"$TMP"'/power.log"'
fake poweroff 'echo poweroff >>"'"$TMP"'/power.log"'
fake systemctl 'echo "$*" >>"'"$TMP"'/systemctl.log"; exit 0'
run_vendored() {
    rm -rf "$TMP"/gamescope.* "$TMP/client.env"
    TMPDIR="$TMP" GAMESCOPE_BIN="$TMP/bin/gamescope" timeout 30 bash "$SF/usr/share/gamescope-session-plus/gamescope-session-plus" bugos-steam \
        >"$TMP/vendored.out" 2>&1
}
cat >"$HOME/.config/environment.d/10-gamescope-session.conf" <<'EOF'
OUTPUT_CONNECTOR=DP-1
SCREEN_WIDTH=5120
SCREEN_HEIGHT=2160
CUSTOM_REFRESH_RATES=165
ADAPTIVE_SYNC=1
BUGOS_CONSOLE_RESOLUTION=
ENABLE_GAMESCOPE_HDR=0
XKB_DEFAULT_LAYOUT=us
XKB_DEFAULT_VARIANT=intl
EOF
run_vendored
klopt '! grep -qE -- "(^| )-(w|h) " "$TMP/gamescope.args"' \
    "vendored session: no nested -w/-h, so games and Steam run at the output size (21:9 stays 21:9, not 16:9)"
klopt 'grep -q -- "-W 5120 -H 2160" "$TMP/gamescope.args" && grep -q -- "--adaptive-sync" "$TMP/gamescope.args" && grep -q -- "--custom-refresh-rates 165" "$TMP/gamescope.args" && grep -q -- "--prefer-output DP-1" "$TMP/gamescope.args" && ! grep -q -- "--hdr-enabled" "$TMP/gamescope.args"' \
    "vendored session: display, size, refresh rate and VRR from environment.d reach gamescope; HDR off by default ($(cat "$TMP/gamescope.args" 2>/dev/null))"
klopt 'grep -qx "XKB_DEFAULT_LAYOUT=us" "$TMP/gamescope.env" && grep -qx "XKB_DEFAULT_VARIANT=intl" "$TMP/gamescope.env"' \
    "vendored session: the keyboard layout (US International, common in the Netherlands) passes through to gamescope"
klopt '! grep -q "^STEAM_GAMESCOPE_HDR_SUPPORTED=" "$TMP/client.env" && grep -qx "STEAM_GAMESCOPE_VRR_SUPPORTED=1" "$TMP/client.env" && grep -qx "STEAM_USE_MANGOAPP=1" "$TMP/client.env"' \
    "vendored session: Steam is not told about HDR while the HDR switch is off; VRR and mangoapp flags are set"
klopt 'grep -qx "MANGOHUD_CONFIGFILE=$SHARED/mangohud.conf" "$TMP/client.env" && grep -qx "STEAMOS_STEAM_REBOOT_SENTINEL=$SHARED/reboot-sentinel" "$TMP/client.env" && grep -qx "GAMESCOPE_LIMITER_FILE=$SHARED/gamescope-limiter" "$TMP/client.env" && grep -qx "RADV_FORCE_VRS_CONFIG_FILE=$SHARED/radv_vrs.conf" "$TMP/client.env"' \
    "vendored session: the files Steam writes to are in the folder the Flatpak can see"
klopt '[ "$(cat "$SHARED/mangohud.conf")" = no_display ] && [ "$(cat "$SHARED/radv_vrs.conf")" = 1x1 ]' \
    "vendored session: mangoapp starts hidden, VRS at 1x1 (upstream's first contents)"
# BugOS's performance overlay (bugos-game-mode) puts MANGOHUD=1 and its own config in environment.d, which the main
# script sources after the session file: Steam and mangoapp still get the shared file, and games no MangoHud layer.
printf 'MANGOHUD=1\nMANGOHUD_CONFIGFILE=%s\n' "$HOME/.config/MangoHud/bugos.conf" >"$HOME/.config/environment.d/80-bugos-mangohud.conf"
fake mangoapp 'env | sort >"'"$TMP"'/mangoapp.env"; sleep 30'
rm -f "$TMP/mangoapp.env"
run_vendored
for _i in 1 2 3 4 5 6 7 8 9 10; do [ -s "$TMP/mangoapp.env" ] && break; sleep 0.2; done
pkill -f "$TMP/bin/mangoapp" 2>/dev/null
klopt 'grep -qx "MANGOHUD_CONFIGFILE=$SHARED/mangohud.conf" "$TMP/client.env" && ! grep -q "^MANGOHUD=" "$TMP/client.env" && grep -qx "MANGOHUD_CONFIGFILE=$SHARED/mangohud.conf" "$TMP/mangoapp.env" && ! grep -q "^MANGOHUD=" "$TMP/mangoapp.env"' \
    "vendored session: the desktop performance overlay (80-bugos-mangohud.conf) does not take over Steam's overlay, and no MANGOHUD=1"
rm -f "$HOME/.config/environment.d/80-bugos-mangohud.conf"
fake mangoapp 'sleep 30'
klopt 'grep -qx TERM "$TMP/gamescope.signals"' "vendored session: when Steam exits, gamescope gets SIGTERM (a clean exit resets the display)"
sed -i 's/^ENABLE_GAMESCOPE_HDR=0/ENABLE_GAMESCOPE_HDR=1/' "$HOME/.config/environment.d/10-gamescope-session.conf"
touch "$TMP/client-reboots"
run_vendored
klopt 'grep -q -- "--hdr-enabled" "$TMP/gamescope.args" && grep -qx "STEAM_GAMESCOPE_HDR_SUPPORTED=1" "$TMP/client.env" && grep -qx "DXVK_HDR=1" "$TMP/client.env"' \
    "vendored session: HDR switch on: gamescope --hdr-enabled and Steam's HDR support"
klopt 'grep -qx reboot "$TMP/power.log" && [ ! -e "$SHARED/reboot-sentinel" ]' \
    "vendored session: Steam's restart (the sentinel in the shared folder) restarts the computer"
rm -f "$TMP/client-reboots"
pkill -f "$TMP/bin/mangoapp" 2>/dev/null

# Visits of less than a minute: after five failures in a row the next start goes back to the desktop. Counted per account,
# and one that you ended yourself (Switch to Desktop, Restart, Shut down) is no failure, however short it was (B384).
sed -i "s|/usr/libexec/bugos-console fallback|$TMP/bin/fake-fallback|" "$HOME/.config/gamescope-session-plus/sessions.d/bugos-steam"
fake fake-fallback 'echo "$*" >>"'"$TMP"'/fallback.log"'
fake fake-client 'echo ran >>"'"$TMP"'/client.log"; case "$(cat "'"$TMP"'/client-ends")" in
desktop) echo desktop >"$XDG_RUNTIME_DIR/bugos-console/switching";; restart) touch "$STEAMOS_STEAM_REBOOT_SENTINEL";;
off) touch "$STEAMOS_STEAM_SHUTDOWN_SENTINEL";; esac'
fake mangoapp 'sleep 0.3'
visits() { # visits N HOW: N short visits that end with HOW (crash: by themselves); prints how many of them started Steam
    echo "$2" >"$TMP/client-ends"
    : >"$TMP/client.log"
    for _i in $(seq "$1"); do
        mv -f "$RUN/switching" "$TMP/switched" 2>/dev/null   # 'bugos-console session' starts without it
        run_vendored
    done
    wc -l <"$TMP/client.log"
}
for_everybody="$(cksum /tmp/chimeraos-short-session-tracker 2>&1)"
started="$(visits 6 desktop)"
klopt '[ "$started" = 6 ] && [ ! -e "$TMP/fallback.log" ]' \
    "vendored session: the sixth short visit that you ended with Switch to Desktop starts Steam too (started $started of 6)"
started="$(visits 3 crash)"
klopt '[ "$(cksum /tmp/chimeraos-short-session-tracker 2>&1)" = "$for_everybody" ]' \
    "vendored session: failures are counted per account, not in one file in /tmp that stops Console mode for every account"
started=$((started + $(visits 3 crash)))
klopt '[ "$started" = 5 ] && [ "$(tail -1 "$TMP/fallback.log")" = short-sessions ]' \
    "vendored session: after five visits that failed within a minute the next one goes back to the desktop (started $started of 6)"
fake vendored-session 'TMPDIR="'"$TMP"'" GAMESCOPE_BIN="'"$TMP"'/bin/gamescope" exec bash "'"$SF"'/usr/share/gamescope-session-plus/gamescope-session-plus" "$1" >/dev/null 2>&1'
echo 0 >"$STATE/failures"
: >"$LOG"
for _how in restart off; do
    echo "$_how" >"$TMP/client-ends"
    BUGOS_CONSOLE_SESSION_CMD="$TMP/bin/vendored-session" bash "$CONSOLE" session >/dev/null 2>&1
done
klopt '[ "$(cat "$STATE/failures")" = 0 ] && [ ! -e "$STATE/notice" ] && ! grep -q "failed start" "$LOG"' \
    "session: Restart and Shut down in Steam within 20 seconds, twice in a row, are no failed starts ($(grep "session: .* after" "$LOG" | tr '\n' ';'))"

echo 0 >"$STATE/failures"
echo "run 0" >"$TMP/behaviour"
: >"$LOG"
bash "$CONSOLE" session >/dev/null 2>&1
echo 0 >"$STATE/failures"
klopt 'grep -q "session: display: OUTPUT_CONNECTOR=DP-1 SCREEN_WIDTH=5120 SCREEN_HEIGHT=2160 CUSTOM_REFRESH_RATES=165 ADAPTIVE_SYNC=1 BUGOS_CONSOLE_RESOLUTION= ENABLE_GAMESCOPE_HDR=1$" "$LOG"' \
    "session: the display settings gamescope gets are in the journal ($(grep "session: display:" "$LOG" 2>/dev/null))"

# --- 11. Display clean-up (drm-reset.py) -----------------------------------------------------------------------------------
klopt 'python3 -I - "$SF/usr/share/bugos/console/drm-reset.py" <<"EOF"
import importlib.util, sys
spec = importlib.util.spec_from_file_location("drm_reset", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
objs = [{"kind": "connector", "id": 90, "props": {"HDR_OUTPUT_METADATA": (5, 77), "Colorspace": (6, 9), "DPMS": (7, 3)}},
        {"kind": "crtc", "id": 60, "props": {"CTM": (10, 0), "GAMMA_LUT": (11, 0), "DEGAMMA_LUT": (12, 31)}},
        {"kind": "plane", "id": 40, "props": {"COLOR_PIPELINE": (20, 2), "AMD_PLANE_HDR_MULT": (21, m.HDR_MULT_ONE),
                                               "AMD_PLANE_SHAPER_TF": (22, 3)}}]
got = sorted((k, n, v, d) for k, _, n, _, v, d in m.plan(objs))
want = sorted([("connector", "HDR_OUTPUT_METADATA", 77, 0), ("connector", "Colorspace", 9, 0),
               ("crtc", "DEGAMMA_LUT", 31, 0), ("plane", "COLOR_PIPELINE", 2, 0), ("plane", "AMD_PLANE_SHAPER_TF", 3, 0)])
sys.exit(0 if got == want else print(got) or 1)
EOF' "display clean-up: only HDR/colour properties that are not at their default are reset (DPMS and defaults untouched)"

# --- 12. Updates never install in Console mode, and wait like in game mode ---------------------------------------------------
fake busctl 'printf "{\"type\":\"a(ssssuu)\",\"data\":[%s]}\n" "$(cat "'"$TMP"'/inhibitors" 2>/dev/null || echo "[]")"'
echo '[["idle","BugOS console mode","Console mode","block",'"$(id -u)"',10]]' >"$TMP/inhibitors"
klopt '[ "$(id -u)" -lt 1000 ] || bash "$CONSOLE" active' "active: a 'BugOS console mode' inhibitor of a normal account means Console mode is on"
echo '[["idle","BugOS console mode","Console mode","block",1000,10]]' >"$TMP/inhibitors"
klopt 'bash "$CONSOLE" active' "active: true while the session's inhibitor is there"
echo '[["sleep","PowerDevil","x","delay",1000,10]]' >"$TMP/inhibitors"
klopt '! bash "$CONSOLE" active' "active: false without it"
echo '[["idle","BugOS console mode","Console mode","block",1000,10]]' >"$TMP/inhibitors"
begin=$SECONDS
(sleep 2 && echo '[]' >"$TMP/inhibitors") &
BUGOS_GAME_WAIT_STEP=1 BUGOS_GAME_WAIT_MAX=20 timeout 30 bash "$SF/usr/libexec/bugos-game-mode-wait" >/dev/null 2>&1
klopt '[ $((SECONDS - begin)) -ge 2 ]' "system updates (bugos-update-apps, rpm-ostreed-automatic) wait while someone is in Console mode"
wait
fake fake-active 'exit 0'
sed "s|/usr/share/bugos/lib.sh|$SF/usr/share/bugos/lib.sh|" "$SF/usr/bin/bugos-updates" >"$TMP/bugos-updates"
: >"$TMP/pkexec.log"
out="$(BUGOS_CONSOLE_TOOL="$TMP/bin/fake-active" bash "$TMP/bugos-updates" nu 2>&1)"
rc=$?
klopt '[ "$rc" = 7 ] && [ "$out" = "Console mode is on. Update from the desktop." ] && [ ! -s "$TMP/pkexec.log" ]' \
    "bugos-updates nu: refused in Console mode, before any password or download ($rc: $out)"
sed "s|/usr/share/bugos/lib.sh|$SF/usr/share/bugos/lib.sh|" "$SF/usr/bin/bugos-updatecheck" >"$TMP/bugos-updatecheck"
fake bugos-updates 'echo hand'
fake rpm-ostree 'echo "{}"; echo called >>"'"$TMP"'/rpm-ostree.log"'
BUGOS_CONSOLE_TOOL="$TMP/bin/fake-active" bash "$TMP/bugos-updatecheck" >/dev/null 2>&1
rc=$?
klopt '[ "$rc" = 75 ] && [ ! -e "$TMP/rpm-ostree.log" ]' "bugos-updatecheck: in Console mode it checks again later (code 75), nothing else ($rc)"

echo
echo "$failures failure(s)."
[ "$failures" -eq 0 ]
