# BugOS - gedeelde hulpjes voor alle bugos-* scripts.
# shellcheck shell=bash

# Taal van de gebruiker als twee letters, bijv. nl, en, de, tr.
bugos_taal() {
    local lang="${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}" eerste
    # De taal die je in KDE kiest staat in LANGUAGE (bijv. "nl:en_US"): die gaat voor, net als bij
    # alle andere programma's. Behalve bij taal C: dan wil iemand bewust Engels.
    # ${LANGUAGE:-}: callers with set -u (bugos-console) must not stop when LANGUAGE is unset.
    eerste="${LANGUAGE:-}"
    eerste="${eerste#:}"
    eerste="${eerste%%:*}"
    case "$lang" in
    C | C.* | POSIX) ;;
    *) [ -n "$eerste" ] && lang="$eerste" ;;
    esac
    lang="${lang%%.*}"
    lang="${lang%%_*}"
    echo "${lang,,}"
}

# t "Nederlandse tekst" "English text"  -> geeft de juiste taal terug.
# Andere talen komen uit /usr/share/bugos/translations/<taal>.json (Engels -> vertaling).
t() {
    local taal bestand vertaald
    taal="$(bugos_taal)"
    if [ "$taal" = nl ]; then
        echo "$1"
        return
    fi
    bestand="/usr/share/bugos/translations/$taal.json"
    if [ "$taal" != en ] && [ -f "$bestand" ] && command -v jq >/dev/null 2>&1; then
        vertaald="$(jq -r --arg k "$2" '.[$k] // empty' "$bestand" 2>/dev/null)"
        if [ -n "$vertaald" ]; then
            echo "$vertaald"
            return
        fi
    fi
    echo "$2"
}

# visible_name NAME: a file name for the screen, with a mark for each invisible character that changes the reading direction.
# With one of those 'Invoice_<U+202E>fdp.exe' looks like 'Invoice_exe.pdf' (B128). The same characters as visible_name in
# bugos_base.py (U+061C, U+200E, U+200F, U+202A-202E, U+2066-2069), by their bytes: so it works in every locale.
visible_name() {
    printf '%s' "$1" | LC_ALL=C sed \
        $'s/\xd8\x9c/\xef\xbf\xbd/g; s/\xe2\x80[\x8e\x8f\xaa-\xae]/\xef\xbf\xbd/g; s/\xe2\x81[\xa6-\xa9]/\xef\xbf\xbd/g'
}

# note_text TEXT: a text for the body of a notification, shown as it is: < > and & are markup there (B564). The title is always
# plain text. The same as note_text in bugos_base.py.
note_text() {
    visible_name "$1" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g'
}

# Kleine melding rechtsonder in beeld.
melding() {
    # Met een desktop-entry: anders zet KDE het onder 'overig', en dat komt niet in de meldingengeschiedenis (U323).
    notify-send --app-name=BugOS --icon=bugos-logo --hint=string:desktop-entry:bugos-settings \
        "$1" "$(note_text "${2:-}")" 2>/dev/null ||
        echo "$1: ${2:-}"
}

# --- Vensters: vraag, fout en info ---
# Een vraag of melding in een BugOS-venster: /usr/libexec/bugos-vraag (Python, de BugOS-stijl, licht/donker, past op
# elk scherm). Vroeger was dat kdialog van KDE; dat zag eruit als KDE en niet als BugOS. kdialog blijft alleen in het
# beeld omdat winetricks hem nodig heeft (het pakket eist kdialog of zenity); BugOS zelf gebruikt hem nergens meer.
#
# De teksten mogen \n bevatten (printf %b maakt er een nieuwe regel van, zoals altijd): de eerste zin wordt de kop
# van het venster, de rest de uitleg. Het venster toont alles als gewone tekst, nooit als opmaak.
#
# Afsluitcodes van bugos-vraag, dezelfde als die van kdialog (dus "if vraag ...; then" blijft werken):
#   0 = Ja (of: gelezen en gesloten), 1 = Nee / Escape / het kruisje, 2 = verkeerd gebruikt, 3 = geen scherm.
# Lukt het venster niet (geen scherm, of het programma ontbreekt), dan: vraag = Nee (het veilige antwoord, zoals
# eerst), en fout en info zetten de tekst in de terminal, zoals eerst.
#
# BUGOS_VRAAG: alleen voor de tests (tools/test_*.sh), die zetten hier een nep-venster neer dat opschrijft wat er
# gevraagd werd en zelf een antwoord geeft (net als eerst een nep-kdialog). Net zoals BUGOS_SHELL_BIN in bugos-schil.
BUGOS_VRAAG="${BUGOS_VRAAG:-/usr/libexec/bugos-vraag}"

# _bugos_venster <soort> <tekst>: het venster tonen en wachten tot het dicht is. Geeft de afsluitcode terug.
# 2>/dev/null: de meldingen van Qt zelf (Wayland, lettertypes) horen niet in de uitvoer van het script.
_bugos_venster() {
    "$BUGOS_VRAAG" "$1" "$(printf '%b' "$2")" 2>/dev/null
}

# Venster met Ja/Nee. Geeft 0 terug bij Ja.
vraag() {
    _bugos_venster vraag "$1"
}

# Venster met een uitleg dat iets niet lukte (met een rood uitroepteken).
fout() {
    _bugos_venster fout "$1" || echo "$1" >&2
}

# Venster met een gewone mededeling.
info() {
    _bugos_venster info "$1" || echo "$1"
}

# A BugOS window that says BugOS is busy (a moving bar, how long it has taken, and a Hide button), in the background.
# bezig_uit closes it again. bezig_verborgen: did the user hide it (or could it not open)? Then say "ready" with a
# notification instead.
BEZIG_PID=""
bezig_aan() {
    "$BUGOS_VRAAG" bezig "$(printf '%b' "$1")" >/dev/null 2>&1 &
    BEZIG_PID=$!
}
bezig_verborgen() {
    [ -z "$BEZIG_PID" ] || ! kill -0 "$BEZIG_PID" 2>/dev/null
}
bezig_uit() {
    if [ -n "$BEZIG_PID" ]; then
        kill "$BEZIG_PID" 2>/dev/null
        wait "$BEZIG_PID" 2>/dev/null
    fi
    BEZIG_PID=""
}

# Stroomprofiel (power-saver, balanced, performance). Fedora 44 heeft tuned-ppd: dezelfde dienst
# op D-Bus (net.hadess.PowerProfiles), maar zonder het programma powerprofilesctl. Dus: dat als het
# er is, anders rechtstreeks via D-Bus. Mag zonder wachtwoord voor wie achter de computer zit.
STROOM=(net.hadess.PowerProfiles /net/hadess/PowerProfiles net.hadess.PowerProfiles)
stroomprofiel_get() {
    if command -v powerprofilesctl >/dev/null 2>&1; then
        powerprofilesctl get 2>/dev/null
        return
    fi
    local uit
    uit="$(busctl --system get-property "${STROOM[@]}" ActiveProfile 2>/dev/null)" || return 1
    uit="${uit#s \"}"
    printf '%s\n' "${uit%\"}"
}
stroomprofiel_zet() {
    if command -v powerprofilesctl >/dev/null 2>&1; then
        powerprofilesctl set "$1" 2>/dev/null
        return
    fi
    busctl --system set-property "${STROOM[@]}" ActiveProfile s "$1" 2>/dev/null
}

# Write one KDE setting and tell the KDE programs that run (KWin, Plasma), so that they read it again:
#   kde_write FILE GROUP KEY VALUE        (--delete in the place of the value takes it away)
# Not zero: it was not written. The same as kde_write in bugos_base.py. Not 'kwriteconfig6 --notify': that stops right after
# its notice, which then sometimes never arrives (B273). busctl waits until the bus has it.
kde_write() {
    kwriteconfig6 --file "$1" --group "$2" --key "$3" "$4" 2>/dev/null || return
    kde_notice "$1" "$2" "$3"
}

# Only the notice: the KDE programs that run read this setting again and do what goes with it.
#   kde_notice FILE GROUP KEY
kde_notice() {
    local bytes=() byte i
    for ((i = 0; i < ${#3}; i++)); do
        printf -v byte '%d' "'${3:i:1}"
        bytes+=("$byte")
    done
    busctl --user emit "/${1//[!A-Za-z0-9]/_}" org.kde.kconfig.notify ConfigChanged "a{saay}" 1 "$2" 1 "${#3}" "${bytes[@]}" \
        >/dev/null 2>&1 || true   # nobody signed in: nobody to tell
}

# Niet storen (geen berichtjes in beeld). Eén plek voor alle scripts;
# Instellingen (bugos_config.py) schrijft precies dezelfde waarde.
NIET_STOREN_TOT="2999,12,31,0,0,0"
niet_storen_aan() {
    kde_write plasmanotifyrc DoNotDisturb Until "$NIET_STOREN_TOT"
}
niet_storen_uit() {
    kde_write plasmanotifyrc DoNotDisturb Until --delete
}
# Print "aan" als niet storen aanstaat (er staat een tot-tijd die nog niet voorbij is), anders "uit".
niet_storen_status() {
    # De hele tijd vergelijken, niet alleen de dag: "1 uur niet storen" van vanochtend is vanavond voorbij (U071).
    # KDE schrijft "j,m,d,u,min,sec[.ms][,tijdzone]" of een ISO-tijd.
    niet_storen_tot_status "$(kreadconfig6 --file plasmanotifyrc --group DoNotDisturb --key Until 2>/dev/null)"
}
# Zelfde, voor een 'tot'-waarde die je al hebt (bijv. bewaard door de game-modus).
niet_storen_tot_status() {
    local tot="$1" tot_s nu_s j m d u mi s zone
    if [ -z "$tot" ]; then
        echo uit
        return
    fi
    case "$tot" in
    *,*)
        IFS=, read -r j m d u mi s zone _ <<<"$tot"
        s="${s%%.*}"
        tot="$(printf '%04d-%02d-%02d %02d:%02d:%02d' "$j" "$m" "$d" "${u:-0}" "${mi:-0}" "${s:-0}" 2>/dev/null)" || tot=""
        # Een lege TZ betekent UTC: alleen zetten als KDE er een tijdzone bij schreef.
        if [ -z "$tot" ]; then
            tot_s=""
        elif [ -n "$zone" ]; then
            tot_s="$(TZ="$zone" date -d "$tot" +%s 2>/dev/null)"
        else
            tot_s="$(date -d "$tot" +%s 2>/dev/null)"
        fi
        ;;
    *)
        tot_s="$(date -d "$tot" +%s 2>/dev/null)"
        ;;
    esac
    nu_s="$(date +%s)"
    if [ -n "$tot_s" ] && [ "$tot_s" -gt "$nu_s" ] 2>/dev/null; then echo aan; else echo uit; fi
}

# Plek waar BugOS onthoudt wat de gebruiker heeft gekozen.
# shellcheck disable=SC2034 # wordt gebruikt door de scripts die dit inladen
BUGOS_CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/bugos"

# record_update_check RESULT VERSION DIGEST CHANGES: remember when BugOS last asked the update server and what it
# said ('nieuw' or 'bij'), with the newest image's version, digest and list of what is new (its org.bugos.changes
# label). Settings shows when it last checked (Updates > Update details) and the notes of the available update. In
# your own state folder; nothing here may ever make a check fail.
record_update_check() {
    local dir="${XDG_STATE_HOME:-${HOME:-}/.local/state}/bugos"
    [ -n "${HOME:-}${XDG_STATE_HOME:-}" ] && command -v jq >/dev/null 2>&1 || return 0
    mkdir -p "$dir" 2>/dev/null || return 0
    if jq -n --argjson checked "$(date +%s)" --arg result "$1" --arg version "${2:-}" --arg digest "${3:-}" \
        --arg changes "${4:-}" '{checked: $checked, result: $result, version: $version, digest: $digest, changes: $changes}' \
        >"$dir/update-check.json.new" 2>/dev/null; then
        mv -f "$dir/update-check.json.new" "$dir/update-check.json" 2>/dev/null
    fi
    rm -f "$dir/update-check.json.new" 2>/dev/null
    return 0
}

# bugos_disk_full <file>: did a program fail because the disk is too full, going by what it said (saved in that file)?
# flatpak and ostree keep room free and refuse long before 'No space left on device'. The same list as disk_full in
# bugos_base.py.
bugos_disk_full() {
    grep -qiE "no space left on device|not enough (disk |free )?space|insufficient free space|min-free-space.* would be exceeded|disk quota exceeded" "$1"
}

# updates_priority idle|normal (as root): how rpm-ostree, which does the work of every update of BugOS in updates.slice, shares the
# computer with what you do. idle: only what everything else leaves, for an update that nobody waits for. Until a restart.
updates_priority() {
    if [ "$1" = idle ]; then
        systemctl set-property --runtime updates.slice CPUWeight=idle IOWeight=10
    else
        systemctl set-property --runtime updates.slice CPUWeight= IOWeight=
    fi
}

# bugos_online check|passive: is the computer online? NetworkManager's connectivity 'full' is online; 'none',
# 'limited' and 'portal' are not. 'unknown' (its connectivity check is off in Settings > Privacy and security, or cannot reach its
# server) counts as online when there is a default route, so turning the check off never stops update checks.
# 'check': let NetworkManager look again now; 'passive': its last answer. The same rule as
# bugos_config_meer.online_from in Python.
bugos_online() {
    local state
    command -v nmcli >/dev/null 2>&1 || return 1
    if [ "${1:-}" = check ]; then
        state="$(LC_ALL=C nmcli -t networking connectivity check 2>/dev/null | tail -n 1)"
    else
        state="$(LC_ALL=C nmcli -t networking connectivity 2>/dev/null | tail -n 1)"
    fi
    case "$state" in
    full) return 0 ;;
    unknown | "") bugos_default_route ;;
    *) return 1 ;;
    esac
}

# bugos_default_route: is there a default route, IPv4 or IPv6 (/proc/net; BUGOS_PROC_NET in tests)?
bugos_default_route() {
    local net="${BUGOS_PROC_NET:-/proc/net}"
    awk 'NR > 1 && $2 == "00000000" && $8 == "00000000" { found = 1 } END { exit !found }' "$net/route" 2>/dev/null &&
        return 0
    awk '$1 == "00000000000000000000000000000000" && $2 == "00" && $10 != "lo" { found = 1 } END { exit !found }' \
        "$net/ipv6_route" 2>/dev/null
}
