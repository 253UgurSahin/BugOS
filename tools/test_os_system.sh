#!/usr/bin/bash
# shellcheck disable=SC2016  # de $ in de nep-programma's en controles is bedoeld (wordt later uitgevoerd)
# Test van de systeem-scripts (updates, ontwikkelaarsmodus, hulp, lichte stand, game-modus, taal).
# Met nep-programma's (rpm-ostree, flatpak, distrobox, nmcli, ...): er verandert niets aan je computer.
#
# Gebruik:  bash tools/test_os_system.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/system_files/usr/bin"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/thuis"
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
nep() { printf '#!/usr/bin/bash\n%s\n' "$2" >"$TMP/bin/$1"; chmod +x "$TMP/bin/$1"; }
# Een script met lib.sh uit deze map (niet die van de computer).
kopie() { sed "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" "$BIN/$1" >"$TMP/$1"; }
# Zelfde, maar ook /etc/bugos en /var/lib/bugos in de tijdelijke map. bugos-updates bewaart daar de keuze
# 'vanzelf'/'zelf updaten'. Met de gewone kopie schreef de test in de echte mappen van de computer: dat lukt alleen
# als root (en verandert dan de computer), en als gewone gebruiker (de GitHub-runner) faalde de test.
kopie_updates() {
    mkdir -p "$TMP/etc-bugos" "$TMP/var-bugos"
    sed -e "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" -e "s|/etc/bugos|$TMP/etc-bugos|g" \
        -e "s|/var/lib/bugos|$TMP/var-bugos|g" "$BIN/bugos-updates" >"$TMP/bugos-updates"
}
# Draai een gekopieerd script met de nep-programma's, in het Engels (C.UTF-8: die taal is er altijd); geeft de afsluitcode.
draai() {
    local naam="$1"
    shift
    HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" LC_ALL=C.UTF-8 \
        bash "$TMP/$naam" "$@" >"$TMP/uit" 2>&1
    code=$?
}
# shellcheck disable=SC2034  # code wordt gelezen in de controles (via eval)
code=0
# Het BugOS-vraagvenster (bugos-vraag; vraag, fout en info in lib.sh) is een nep-versie: lib.sh neemt BUGOS_VRAAG.
# Zo opent een test nooit een echt venster (dat zou op een klik blijven wachten). Waar een controle wil zien wat er
# gezegd werd, schrijft de nep zijn soort en tekst op ("fout <tekst>").
export BUGOS_VRAAG="$TMP/bin/bugos-vraag"
for p in notify-send bugos-vraag pkexec systemctl; do nep "$p" 'exit 0'; done
nep id 'echo 0'   # doe alsof we beheerder zijn, dan vraagt bugos-updates geen wachtwoord

# U005: "Nu updaten" mag niet "klaar" zeggen als de systeem-update mislukt.
kopie_updates
nep flatpak 'exit 0'
nep rpm-ostree 'exit 1'
draai bugos-updates nu
klopt '[ $code -ne 0 ]' "updates nu: rpm-ostree mislukt -> afsluitcode niet 0"
nep flatpak 'echo flatpak >"'"$TMP"'/flatpak-gedaan"'
draai bugos-updates nu
klopt '[ -f "$TMP/flatpak-gedaan" ]' "updates nu: de apps worden ook dan nog bijgewerkt"
nep rpm-ostree 'exit 0'
nep flatpak 'exit 1'
draai bugos-updates nu
klopt '[ $code -eq 0 ]' "updates nu: rpm-ostree gelukt -> afsluitcode 0 (ook als een app niet lukt)"
nep rpm-ostree 'exit 1'
draai bugos-updates terug
klopt '[ $code -ne 0 ] && ! grep -q Done "$TMP/uit"' "updates terug: rollback mislukt -> afsluitcode niet 0, geen 'Done'"
nep rpm-ostree 'exit 0'
draai bugos-updates terug
klopt '[ $code -eq 0 ] && grep -q Done "$TMP/uit"' "updates terug: rollback gelukt -> 'Done'"
# De 'terug' hierboven bewaarde 'zelf updaten' in de tijdelijke mappen. De controles hieronder beginnen met een
# computer die nog nooit iets koos, dus die keuze weer weg.
rm -rf "$TMP/etc-bugos" "$TMP/var-bugos"

# U033/U034: "terug" zet automatische updates uit (anders komt de nieuwe versie terug), en twee keer
# "terug" gaat niet weer vooruit.
kopie_updates
echo UPDATES=auto >"$TMP/etc-bugos/updates.conf"
nep systemctl 'echo "$*" >>"'"$TMP"'/systemctl"'
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; rollback) echo rollback >>"'"$TMP"'/rollback";; esac'
printf '{"deployments":[{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}' >"$TMP/status.json"
rm -f "$TMP/systemctl" "$TMP/rollback"
draai bugos-updates terug
klopt '[ $code -eq 0 ] && [ -f "$TMP/rollback" ] && grep -qx UPDATES=hand "$TMP/etc-bugos/updates.conf" && grep -q "disable --now rpm-ostreed-automatic.timer" "$TMP/systemctl"' \
    "updates terug (vanzelf): teruggezet, en updates gaan niet meer vanzelf"
klopt 'grep -q "no longer automatic" "$TMP/uit"' "updates terug (vanzelf): zegt dat updates nu uit staan"
# U413: kan de keuze niet bewaard worden (schijf vol), dan geen 'gelukt' en blijft de oude keuze staan.
mkdir -p "$TMP/var-bugos/updates.conf.nieuw"   # schrijven mislukt (ook als beheerder, zoals bij een volle schijf)
draai bugos-updates auto
rmdir "$TMP/var-bugos/updates.conf.nieuw"
klopt '[ $code -ne 0 ] && grep -qx UPDATES=hand "$TMP/var-bugos/updates.conf" && grep -q "could not be saved" "$TMP/uit"' \
    "U413: updatekeuze niet te bewaren: zegt dat, en de oude keuze blijft ($code)"
# U423: 'terug' terwijl de keuze niet bewaard kan worden: wel terug, maar zeggen dat updates nog vanzelf kunnen gaan.
echo UPDATES=auto >"$TMP/var-bugos/updates.conf"
mkdir -p "$TMP/var-bugos/updates.conf.nieuw"
draai bugos-updates terug
rmdir "$TMP/var-bugos/updates.conf.nieuw"
klopt '[ $code -eq 0 ] && grep -v "^bugos-blijft$" "$TMP/uit" | grep -v "^\s*$" | tail -1 | grep -q "could not be saved"' \
    "U423/U431: 'terug' zegt het als 'zelf updaten' niet bewaard kon worden, als laatste regel (die toont Instellingen)"
echo UPDATES=hand >"$TMP/var-bugos/updates.conf"
# U300: elke versie heeft een eigen /etc; de keuze moet ook in /var staan, dat alle versies delen. Na het
# opnieuw opstarten in de oudere versie (die /etc zegt nog 'auto') werkt hij dan niet vanzelf bij.
klopt 'grep -qx UPDATES=hand "$TMP/var-bugos/updates.conf"' "U300: 'terug' zet 'zelf updaten' ook in /var (gedeeld door alle versies)"
echo UPDATES=auto >"$TMP/etc-bugos/updates.conf"   # zoals de /etc van de oudere versie
draai bugos-updates mag-vanzelf
klopt '[ $code -ne 0 ]' "U300: de oudere versie (met 'auto' in zijn eigen /etc) werkt toch niet vanzelf bij"
for f in system/bugos-update-apps.service system/rpm-ostreed-automatic.service.d/50-bugos-keuze.conf user/flatpak-user-update.service.d/50-bugos-keuze.conf; do
    klopt 'grep -q "^ExecCondition=/usr/bin/bugos-updates mag-vanzelf" "$ROOT/system_files/usr/lib/systemd/'"$f"'"' "U300/U301: $f werkt alleen bij 'Updates vanzelf'"
done
# A-15: 'bugos-updates status' in een terminal liet alleen het interne woord 'hand' zien. Nu: een mens krijgt een zin,
# een programma (geen terminal, of --kort) houdt het ene woord. (Hier staat de keuze op 'hand', zie hierboven.)
draai bugos-updates status --kort
klopt '[ $code -eq 0 ] && [ "$(cat "$TMP/uit")" = hand ]' "A-15: 'status --kort' geeft precies het woord 'hand' (voor scripts)"
draai bugos-updates status
klopt '[ "$(cat "$TMP/uit")" = hand ]' "A-15: 'status' zonder terminal (een programma leest het) geeft nog steeds alleen 'hand'"
draai bugos-updates status --zin
klopt 'grep -q "Automatic updates are off" "$TMP/uit" && ! grep -qx hand "$TMP/uit"' "A-15: 'status --zin' is een gewone zin, niet het woord 'hand'"
# Een echte terminal nadoen kan met 'script' (util-linux); zonder dat programma slaan we dit ene stuk over.
if command -v script >/dev/null 2>&1; then
    HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LC_ALL=C.UTF-8 script -qec "bash '$TMP/bugos-updates' status" /dev/null >"$TMP/uit" 2>&1
    klopt 'grep -q "Automatic updates are off" "$TMP/uit"' "A-15: 'status' in een terminal is een zin voor mensen"
fi
draai bugos-updates help
klopt '[ $code -eq 0 ] && grep -q "Settings > Updates" "$TMP/uit" && ! grep -q "mag-vanzelf" "$TMP/uit"' \
    "A-15: 'help' legt het uit voor mensen, zonder het interne 'mag-vanzelf'"
draai bugos-updates onzin
klopt '[ $code -eq 2 ] && ! grep -q "mag-vanzelf" "$TMP/uit"' "A-15: een onbekende keuze noemt 'mag-vanzelf' niet"
# Elke aanroeper die het woord vergelijkt, vraagt er nu uitdrukkelijk om (--kort): zo hangt het niet af van een terminal.
for f in bugos-updatecheck bugos-welcome; do
    klopt 'grep -Eq "bugos-updates status --kort|\"bugos-updates\", \"status\", \"--kort\"" "$BIN/'"$f"'"' "A-15: $f leest 'status --kort'"
done
# Troubleshoot (bugos-help opens it in Settings) keeps its checks in bugos_troubleshoot.py.
klopt 'grep -q "\"bugos-updates\", \"status\", \"--kort\"" "$ROOT/system_files/usr/lib/bugos/python/bugos_troubleshoot.py"' \
    "A-15: Troubleshoot reads 'status --kort'"
rm -f "$TMP/var-bugos/updates.conf"
printf '{"deployments":[{"booted":false,"timestamp":1000},{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates terug
klopt '[ $code -eq 0 ] && [ ! -f "$TMP/rollback" ] && grep -q "already set" "$TMP/uit"' \
    "updates terug, tweede keer: niet weer vooruit, zegt dat het al klaarstaat"
printf '{"deployments":[{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}' >"$TMP/status.json"
echo UPDATES=hand >"$TMP/etc-bugos/updates.conf"
rm -f "$TMP/systemctl"
draai bugos-updates terug
klopt '[ ! -f "$TMP/systemctl" ] && ! grep -q "no longer automatic" "$TMP/uit"' "updates terug (zelf updaten): verder niets aangepast"
# U041: geen vorige versie -> zeggen (code 3), niet "mislukt"; "nu" met een al klaarstaande update -> doorgeven.
printf '{"deployments":[{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates terug
klopt '[ $code -eq 3 ] && [ ! -f "$TMP/rollback" ] && grep -q "no older version" "$TMP/uit"' "U041: terug zonder vorige versie: zegt dat (code 3)"
# B-24: 'kan-terug' zegt dat al vóór de waarschuwing in Instellingen, zonder wachtwoord (geen pkexec, als gewone
# gebruiker), en precies zoals 'terug' het zou zien.
nep id 'echo 1000'
nep pkexec 'echo "$*" >>"'"$TMP"'/pkexec"; exit 0'
rm -f "$TMP/pkexec"
draai bugos-updates kan-terug
klopt '[ $code -eq 3 ] && [ ! -f "$TMP/rollback" ] && [ ! -f "$TMP/pkexec" ] && grep -q "no older version" "$TMP/uit"' \
    "B-24: kan-terug met maar één versie: nee (code 3), zonder wachtwoord"
for _st in '{"deployments":[{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}' \
    '{"deployments":[{"booted":false,"timestamp":1000},{"booted":true,"timestamp":2000}]}' \
    '{"deployments":[{"booted":false,"timestamp":2000},{"booted":true,"timestamp":1000}]}'; do
    printf '%s' "$_st" >"$TMP/status.json"
    draai bugos-updates kan-terug
    klopt '[ $code -eq 0 ] && [ ! -f "$TMP/pkexec" ]' "B-24: kan-terug: ja bij een oudere versie, 'terug' al gekozen of vastzetten ($_st)"
done
printf '{"deployments":[{"booted":true,"timestamp":1000},{"booted":false,"timestamp":2000}]}' >"$TMP/status.json"
draai bugos-updates kan-terug
klopt '[ $code -eq 3 ]' "B-24: kan-terug terwijl de oudste al draait (U044): nee, zoals 'terug'"
: >"$TMP/status.json"
draai bugos-updates kan-terug
klopt '[ $code -eq 0 ]' "B-24: kan-terug zonder antwoord van rpm-ostree: ja (dan vraagt Instellingen het gewoon)"
nep id 'echo 0'
nep pkexec 'exit 0'
printf '{"deployments":[{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
# U044: al teruggegaan en opnieuw opgestart (de oudere draait, de nieuwere staat erna): niet weer vooruit.
printf '{"deployments":[{"booted":true,"timestamp":1000},{"booted":false,"timestamp":2000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates terug
klopt '[ $code -eq 3 ] && [ ! -f "$TMP/rollback" ] && grep -q "no older version" "$TMP/uit"' \
    "U044: terug terwijl de oudste al draait: niet vooruit naar de nieuwere, zegt dat er geen oudere is"
# U379: bij het opstarten de oudere gekozen (Shift/Esc), de nieuwere staat nog als vaste keuze bovenaan: 'terug' maakt
# deze oudere versie vast (rollback), in plaats van 'er is geen oudere versie'.
printf '{"deployments":[{"booted":false,"timestamp":2000},{"booted":true,"timestamp":1000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates terug
klopt '[ $code -eq 0 ] && [ -f "$TMP/rollback" ]' "U379: oudere versie via het opstartmenu gestart: 'terug' maakt hem vast"
# U392: ... ook als er intussen vanzelf weer een update klaarstond (staged): eerst die weg, dan vastzetten.
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; cleanup) echo "cleanup $*" >>"'"$TMP"'/rollback";; rollback) echo rollback >>"'"$TMP"'/rollback";; esac'
printf '{"deployments":[{"booted":false,"staged":true,"timestamp":3000},{"booted":false,"timestamp":2000},{"booted":true,"timestamp":1000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
echo UPDATES=auto >"$TMP/etc-bugos/updates.conf"; rm -f "$TMP/var-bugos/updates.conf"
draai bugos-updates terug
klopt '[ $code -eq 0 ] && grep -q cleanup "$TMP/rollback" && grep -q rollback "$TMP/rollback" && grep -q "This version now stays" "$TMP/uit" && grep -q bugos-blijft "$TMP/uit"' \
    "U392/U393: oude versie gekozen terwijl er al een update klaarstond: toch vastgezet, en geen 'start opnieuw op'"
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; rollback) echo rollback >>"'"$TMP"'/rollback";; esac'
# U043: er staat een update klaar (staged) voor de volgende keer opstarten: eerst weghalen, dan pas terug.
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; cleanup) echo "cleanup $*" >>"'"$TMP"'/rollback";;
rollback) grep -q cleanup "'"$TMP"'/rollback" 2>/dev/null || { echo "error: Staged deployment" >&2; exit 1; }; echo rollback >>"'"$TMP"'/rollback";; esac'
printf '{"deployments":[{"booted":false,"staged":true,"timestamp":3000},{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates terug
klopt '[ $code -eq 0 ] && grep -q "cleanup -p" "$TMP/rollback" && grep -qx rollback "$TMP/rollback"' \
    "U043: terug terwijl er een update op een herstart wacht: die eerst weg, dan wel terug (niet 'mislukt')"
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; upgrade) echo "No upgrade available.";; esac'
printf '{"deployments":[{"booted":false,"timestamp":3000},{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
draai bugos-updates nu
klopt '[ $code -eq 0 ] && grep -qx bugos-update-klaar "$TMP/uit"' "U041: nu, terwijl er al een nieuwere versie klaarstaat: dat wordt doorgegeven"
printf '{"deployments":[{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}' >"$TMP/status.json"
draai bugos-updates nu
klopt '! grep -q bugos-update-klaar "$TMP/uit"' "U041: nu, niets klaar: niets doorgegeven"
# U050: 'terug' gekozen, nog niet opnieuw opgestart, dan toch 'Nu updaten': dat 'terug' wordt eerst ongedaan gemaakt.
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; rollback) echo rollback >>"'"$TMP"'/rollback";;
upgrade) echo "No upgrade available.";; esac'
printf '{"deployments":[{"booted":false,"timestamp":1000},{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates nu
klopt '[ $code -eq 0 ] && grep -qx rollback "$TMP/rollback"' "U050: Nu updaten na een nog wachtend 'terug': het terug wordt ongedaan gemaakt"
printf '{"deployments":[{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates nu
klopt '[ ! -f "$TMP/rollback" ]' "U050: gewoon Nu updaten: geen rollback"
# U055: zonder internet (de update lukt niet) blijft het wachtende 'terug' staan.
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; rollback) echo rollback >>"'"$TMP"'/rollback";;
upgrade) echo "error: no network" >&2; exit 1;; esac'
printf '{"deployments":[{"booted":false,"timestamp":1000},{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
rm -f "$TMP/rollback"
draai bugos-updates nu
klopt '[ $code -ne 0 ] && [ ! -f "$TMP/rollback" ]' "U055: Nu updaten mislukt (geen internet): het wachtende 'terug' blijft staan"
# B052: a version that is kept (ostree admin pin). 'rpm-ostree rollback' takes the first version after the running one,
# and that can then be another one, even a newer one. These two change the list of versions as the real ones do:
# 'cleanup -p' takes every version before the running one away, and 'rollback' fails when just one is left.
nep rpm-ostree 'f="'"$TMP"'/status.json"; here="(.deployments | map(.booted) | index(true)) as \$b"
case "$1" in
    status) cat "$f" ;;
    upgrade) echo "No upgrade available." ;;
    rollback)
        if jq -e ".deployments | length == 1" "$f" >/dev/null; then echo "error: No rollback deployment found"; exit 1; fi
        jq "$here | (if \$b + 1 < (.deployments | length) then \$b + 1 else \$b end) as \$n
            | .deployments |= ([.[\$n]] + del(.[\$n]))" "$f" >"$f.new" && mv "$f.new" "$f" ;;
    cleanup) jq "$here | .deployments |= [to_entries[] | select(.key >= \$b or .value.pinned) | .value]" "$f" >"$f.new" &&
        mv "$f.new" "$f" ;;
esac'
nep ostree 'f="'"$TMP"'/status.json"; [ "$1 $2" = "admin set-default" ] || exit 1
jq --argjson n "$3" ".deployments |= ([.[\$n]] + del(.[\$n]))" "$f" >"$f.new" && mv "$f.new" "$f"'
# versions v3 'v2*' v1+: the versions on this computer, the first one starts next. *: runs now, +: kept, ~: an update
# that waits for the restart.
versions() {
    printf '%s\n' "$@" | jq -Rn '{deployments: [inputs | {version: .[0:2], timestamp: (.[1:2] | tonumber * 1000),
        booted: test("[*]"), pinned: test("[+]"), staged: test("~")}]}' >"$TMP/status.json"
}
starts_next() { jq -r '.deployments[0].version' "$TMP/status.json"; }
versions 'v2*' v3 v1+
draai bugos-updates terug
klopt '[ $code -eq 0 ] && [ "$(starts_next)" = v1 ] && grep -q "Restart the computer to go back" "$TMP/uit"' \
    "B052: back twice, with an old version kept: the older one starts next, not the newer one you left ($(starts_next))"
versions v3 'v2*' v1+
draai bugos-updates terug
klopt '[ $code -eq 0 ] && [ "$(starts_next)" = v2 ] && grep -q "This version now stays" "$TMP/uit"' \
    "B052: the older version chosen at the start: that one stays, not the one that is kept ($(starts_next))"
versions v4~ v3 'v2*' v1+
draai bugos-updates terug
klopt '[ $code -eq 0 ] && [ "$(starts_next)" = v2 ] && grep -q "This version now stays" "$TMP/uit"' \
    "B052: ... also when an update was waiting for the restart ($(starts_next))"
versions v4~ v3 'v2*'
draai bugos-updates terug
klopt '[ $code -eq 0 ] && [ "$(starts_next)" = v2 ] && grep -q "This version now stays" "$TMP/uit"' \
    "B052: ... and without a kept version: no error because this version is the only one left ($code, $(starts_next))"
versions v2 'v3*' v1+
draai bugos-updates nu
klopt '[ $code -eq 0 ] && [ "$(starts_next)" = v3 ]' \
    "B052: 'Update now' undoes a 'Go back' that still waits: this version starts next, not the kept one ($(starts_next))"
rm -f "$TMP/bin/ostree"
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; rollback) echo rollback >>"'"$TMP"'/rollback";;
upgrade) echo "No upgrade available.";; esac'
# Een gewone update die nu pas binnenkomt, is geen "stond al klaar".
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; upgrade)
printf "{\"deployments\":[{\"booted\":false,\"staged\":true,\"timestamp\":3000},{\"booted\":true,\"timestamp\":2000}]}" >"'"$TMP"'/status.json";; esac'
printf '{"deployments":[{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
draai bugos-updates nu
klopt '[ $code -eq 0 ] && ! grep -q bugos-update-klaar "$TMP/uit"' "U041: nu, een update die nu pas binnenkomt: gewoon 'klaar', niet 'stond al klaar'"
nep systemctl 'exit 0'
kopie_updates

# U024: na "terug naar de vorige versie" staat de oude versie bovenaan; dat is geen nieuwe update.
kopie bugos-updatecheck
nep bugos-updates 'echo hand'
nep skopeo 'exit 1'
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"'
status_json() {  # $1 = tijd van de bovenste versie, $2 = tijd van de versie die nu draait
    printf '{"deployments":[{"booted":false,"timestamp":%s},{"booted":true,"timestamp":%s}]}' "$1" "$2" >"$TMP/status.json"
}
nep rpm-ostree 'cat "'"$TMP"'/status.json"'
status_json 1000 2000   # bovenaan staat de oudere versie (na terug)
rm -f "$TMP/meldingen"
draai bugos-updatecheck
klopt '! grep -q "Update is ready" "$TMP/meldingen" 2>/dev/null' "updatecheck: na terugzetten geen 'Update is ready'"
status_json 3000 2000   # bovenaan staat een nieuwere versie
rm -f "$TMP/meldingen"
draai bugos-updatecheck
klopt 'grep -q "Update is ready" "$TMP/meldingen" 2>/dev/null' "updatecheck: nieuwere versie klaar -> 'Update is ready'"
nep notify-send 'exit 0'
# U178: nog geen internet: niet 'niets aan de hand' (0), maar een fout, zodat systemd het later opnieuw probeert.
printf '{"deployments":[{"booted":true,"timestamp":2000,"container-image-reference":"ostree-image-signed:docker://ghcr.io/x/bugos:latest","container-image-reference-digest":"sha256:aa"}]}' >"$TMP/status.json"
nep skopeo 'exit 1'
# Offline for NetworkManager. Without this the real nmcli answered: in the image build NetworkManager is not running,
# so it said nothing, and with the build container's default route that counts as online (lib.sh bugos_online).
nep nmcli 'echo none'
# Two minutes of waiting for internet: counted, not sat out (this test alone took four and a half minutes, close to the
# five test_image.sh gives it in the image build).
nep sleep 'echo "$1" >>"'"$TMP"'/slept"'
rm -f "$TMP/slept"
draai bugos-updatecheck
klopt '[ "$(awk "{ s += \$1 } END { print s + 0 }" "$TMP/slept")" -eq 120 ]' \
    "U178: just after signing in, the check waits up to two minutes for internet ($(awk '{ s += $1 } END { print s + 0 }' "$TMP/slept") s)"
klopt '[ "$code" -ne 0 ] && grep -q "^Restart=on-failure" "$ROOT/system_files/usr/lib/systemd/user/bugos-updatecheck.service"' \
    "U178: updatecheck zonder internet: later opnieuw proberen (code $code), niet pas morgen"
klopt '! grep -qE "^(TimeoutStartSec|RuntimeMaxSec)=[0-9]" "$ROOT/system_files/usr/lib/systemd/user/"bugos-update{check,-question}.service' \
    "U187: geen tijdslimiet op de updatecheck en de vraag (die zou 'Nu updaten' afbreken)"
# U488: 'Nu updaten' in de melding werkt ook je eigen apps en je .rpm/.deb-programma's bij (zoals in Instellingen).
klopt 'grep -A4 "pkexec /usr/bin/bugos-updates nu" "$BIN/bugos-updatecheck" | grep -q "flatpak update --user" && grep -A6 "pkexec /usr/bin/bugos-updates nu" "$BIN/bugos-updatecheck" | grep -q "bugos-package --bijwerken"' \
    "U488: 'Nu updaten' in de melding werkt ook je eigen apps bij"
klopt '[ "$(grep -c "bezig_weg" "$BIN/bugos-updatecheck")" -ge 4 ] && grep -q "notify-send -p" "$BIN/bugos-updatecheck"' \
    "U505: de melding 'Bezig met updaten' gaat weg bij klaar, mislukt of Annuleren"
klopt 'grep -A6 "^ *bezig_weg() {" "$BIN/bugos-updatecheck" | grep -q "return 0"' "U516: Annuleren laat de updatecheck niet als 'mislukt' eindigen (geen nieuwe vraag een half uur later)"
# U192: wel internet, maar de bron is er niet: niet elk half uur opnieuw.
nep nmcli 'echo full'
draai bugos-updatecheck
klopt '[ "$code" -eq 0 ]' "U192: met internet maar kijken lukt niet: morgen weer, niet elk half uur (code $code)"
# Connectivity checks off (Settings > Privacy and security): NetworkManager says 'unknown'. With a default route that
# counts as online (lib.sh bugos_online), so the daily check still runs; without one it is offline (try again later).
mkdir -p "$TMP/net-route" "$TMP/net-geen"
printf 'Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n' >"$TMP/net-geen/route"
cp "$TMP/net-geen/route" "$TMP/net-route/route"
printf 'wlp4s0\t00000000\t0102A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0\n' >>"$TMP/net-route/route"
: >"$TMP/net-route/ipv6_route"
printf '00000000000000000000000000000000 00 00000000000000000000000000000000 00 00000000000000000000000000000000 ffffffff 00000001 00000000 00200200 lo\n' >"$TMP/net-geen/ipv6_route"
nep nmcli 'echo unknown'
export BUGOS_PROC_NET="$TMP/net-route"
draai bugos-updatecheck
klopt '[ "$code" -eq 0 ]' "connectivity check off ('unknown') with a default route: online, so no retry storm (code $code)"
export BUGOS_PROC_NET="$TMP/net-geen"
draai bugos-updatecheck
klopt '[ "$code" -eq 75 ]' "'unknown' without a default route (only the loopback): offline, try again later (code $code)"
unset BUGOS_PROC_NET
rm -f "$TMP/bin/sleep"
nep nmcli 'echo full'
# B337: the question waits for an answer, also under the bell, and the check of the next day must not wait for that. It is a
# service of its own: every check that finds a new version starts it again, one that finds none stops it, and while
# "Update now" is at work a check leaves it alone.
nep skopeo 'echo sha256:bb'
nep systemctl 'echo "$*" >>"'"$TMP"'/services"; case "$*" in *is-active*) [ -e "'"$TMP"'/question-runs" ];; esac'
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"'
mkdir -p "$TMP/run"
check_for_updates() { rm -f "$TMP/services" "$TMP/meldingen"; XDG_RUNTIME_DIR="$TMP/run" draai bugos-updatecheck; }
check_for_updates
klopt '[ "$code" -eq 0 ] && grep -qx -- "--user restart --no-block bugos-update-question.service" "$TMP/services" && [ ! -e "$TMP/meldingen" ]' \
    "a new version: the check starts the question in its own service, and is done"
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"; case "$*" in *--action=nu=*) echo nu;; esac'
nep pkexec 'touch "'"$TMP"'/question-runs"; bash "'"$TMP"'/bugos-updatecheck"; echo "$? $(grep -vc is-active "'"$TMP"'/services")" >"'"$TMP"'/meanwhile"'
rm -f "$TMP/services" "$TMP/meldingen"
XDG_RUNTIME_DIR="$TMP/run" draai bugos-updatecheck question
klopt '[ "$(cat "$TMP/meanwhile")" = "0 0" ] && [ "$(grep -c "A new BugOS is available" "$TMP/meldingen")" = 1 ] && grep -q "Update done" "$TMP/meldingen"' \
    "'Update now' is at work: a check in the meantime leaves it alone and says nothing ($(cat "$TMP/meanwhile"))"
check_for_updates
klopt 'grep -q -- "--user restart" "$TMP/services"' "the update is done: the next check may ask again"
rm -f "$TMP/question-runs"
nep skopeo 'echo sha256:aa'
check_for_updates
klopt '[ "$code" -eq 0 ] && grep -qx -- "--user stop bugos-update-question.service" "$TMP/services"' "nothing new any more: the question of an earlier check goes away"
nep systemctl 'exit 1'
nep skopeo 'echo sha256:bb'
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"'
check_for_updates
klopt '[ "$code" -eq 0 ] && grep -q -- "--action=nu=Update now .*A new BugOS is available" "$TMP/meldingen"' "without the services of a session the check asks it itself"
nep systemctl 'exit 0'
klopt 'grep -qx "ExecStart=/usr/bin/bugos-updatecheck question" "$ROOT/system_files/usr/lib/systemd/user/bugos-update-question.service" &&
    grep -qx "KillSignal=SIGINT" "$ROOT/system_files/usr/lib/systemd/user/bugos-update-question.service"' \
    "the question's service takes its notification back when it stops (notify-send, SIGINT)"
# B337: a program that waits for a click on its notification ends with the session, not with the notification service (notify-send
# does not notice that one going away).
klopt '! grep -LE "^PartOf=graphical-session.target" "$ROOT/system_files/usr/lib/systemd/user/"bugos-{update-question,console-desktop,gpu-notice,download-watch}.service | grep .' \
    "every service that can wait for a click on a notification stops when you sign out"
# U194: Annuleren bij het wachtwoord na 'Nu updaten' is geen 'De update is niet gelukt'.
nep notify-send 'echo nu'
nep pkexec 'exit 126'
nep bugos-vraag 'echo "$*" >>"'"$TMP"'/vensters-log"'
: >"$TMP/vensters-log"
draai bugos-updatecheck question
klopt '! grep -q "niet gelukt\|did not work" "$TMP/vensters-log"' "U194: Annuleren bij het wachtwoord: geen 'De update is niet gelukt'"
# Mislukt de update echt (pkexec en bugos-updates geven 1), dan wel: een fout-venster van BugOS (rood uitroepteken,
# knop Sluiten), en de vraag eindigt gewoon.
nep pkexec 'exit 1'
: >"$TMP/vensters-log"
draai bugos-updatecheck question
klopt 'grep -q "^fout The update did not work" "$TMP/vensters-log" && [ "$code" -eq 0 ]' \
    "BugOS-vraagvenster: een mislukte update is een fout-venster ('The update did not work') ($code)"
for p in notify-send bugos-vraag pkexec; do nep "$p" 'exit 0'; done
rm -f "$TMP/bin/nmcli"
nep skopeo 'exit 1'

# Hulp (bugos-help, Python): één controle draaien met de nep-programma's; print stand en tekst.
# hulp <controle> repareer  -> druk daarna ook op de knop.
hulp() {
    HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LC_ALL="${HULP_LC_ALL-C.UTF-8}" LANG="${HULP_LANG-}" \
        QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 \
        python3 - "$ROOT" "$@" <<'PY' 2>&1
import importlib.machinery, importlib.util, sys, time
root, naam = sys.argv[1], sys.argv[2]
sys.path.insert(0, root + "/system_files/usr/lib/bugos/python")
lader = importlib.machinery.SourceFileLoader("bugos_help", root + "/system_files/usr/bin/bugos-help")
bh = importlib.util.module_from_spec(importlib.util.spec_from_loader("bugos_help", lader))
lader.exec_module(bh)
u = getattr(bh, naam)()
print(u.stand, u.tekst)
if "repareer" in sys.argv[3:] and u.repareer:  # en druk op de knop
    u.repareer()
    time.sleep(1)
PY
}
status_json 1000 2000
klopt '[[ "$(hulp controle_updates)" == ok* ]]' "hulp: na terugzetten staat er geen update klaar"
status_json 3000 2000
klopt '[[ "$(hulp controle_updates)" == let_op* ]]' "hulp: nieuwere versie klaar -> 'An update is ready'"

# U007: ontwikkelaarsmodus mag niet AAN zeggen als het klaarzetten mislukt (bijv. geen internet).
kopie bugos-developer
# shellcheck disable=SC2034  # gelezen in de controles (via eval)
LOGBOEK_DEV="$TMP/thuis/.local/state/bugos/ontwikkelaar.log"
nep flatpak 'exit 1'
nep distrobox 'case "$1" in list) exit 0;; *) exit 1;; esac'
nep bugos-vraag 'echo "$*" >>"'"$TMP"'/vensters"'
nep nmcli 'echo none'
draai bugos-developer aan
klopt '[ $code -ne 0 ] && [ "$(HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" bash "$TMP/bugos-developer" status)" = uit ]' \
    "ontwikkelaar: alles mislukt -> afsluitcode niet 0 en status uit"
klopt 'grep -qi "not online" "$TMP/vensters" 2>/dev/null' "ontwikkelaar: mislukt en NetworkManager zegt 'none' -> 'You are not online'"
klopt 'grep -q "^fout Setting up developer mode did not work" "$TMP/vensters" 2>/dev/null' \
    "BugOS-vraagvenster: 'ontwikkelaarsmodus lukte niet' is een fout-venster (rood uitroepteken, knop Sluiten)"
# Online (NetworkManager: full), maar VS Code lukt niet: dat zeggen, nooit 'Are you online?', en het logboek blijft.
nep flatpak 'echo "error: Unable to load summary from remote flathub: Server returned status 503" >&2; exit 1'
nep nmcli 'echo full'
rm -f "$TMP/vensters"
draai bugos-developer aan
klopt '[ $code -ne 0 ] && grep -q "Visual Studio Code could not be installed" "$TMP/vensters" && ! grep -qi "online" "$TMP/vensters"' \
    "ontwikkelaar: online maar VS Code mislukt -> dat wordt gezegd, geen 'Are you online?'"
klopt 'grep -q "status 503" "$LOGBOEK_DEV" && grep -qF "$LOGBOEK_DEV" "$TMP/vensters"' \
    "ontwikkelaar: wat flatpak zei blijft in ~/.local/state/bugos/ontwikkelaar.log, en de melding noemt dat bestand"
# Connectivity checks off: NetworkManager says 'unknown'. Never 'You are not online' then: say which step failed.
nep nmcli 'echo unknown'
rm -f "$TMP/vensters"
draai bugos-developer aan
klopt '[ $code -ne 0 ] && grep -q "Visual Studio Code could not be installed" "$TMP/vensters" && ! grep -qi "not online" "$TMP/vensters"' \
    "ontwikkelaar: connectivity check off ('unknown'): the failed step, never 'You are not online'"
# Een gastnetwerk met een inlogpagina (NetworkManager: portal): eerst inloggen.
nep nmcli 'echo portal'
rm -f "$TMP/vensters"
draai bugos-developer aan
klopt 'grep -q "sign in" "$TMP/vensters" && ! grep -qi "are you online" "$TMP/vensters"' "developer mode: Wi-Fi with a sign-in page -> 'sign in'"
# U411: mislukt omdat de computer vol is: dat zeggen, niet 'ben je online?'.
nep flatpak 'echo "error: No space left on device" >&2; exit 1'
nep nmcli 'echo none'
rm -f "$TMP/vensters"
draai bugos-developer aan
klopt 'grep -qi "full" "$TMP/vensters" && ! grep -qi "online" "$TMP/vensters"' "U411: ontwikkelaar: computer vol -> dat wordt gezegd"
# B038: flatpak and ostree keep room free and refuse earlier, in other words.
nep flatpak 'echo "error: Writing content object: min-free-space-size 500MB would be exceeded, at least 4.1 kB requested" >&2; exit 1'
rm -f "$TMP/vensters"
draai bugos-developer aan
klopt 'grep -qi "full" "$TMP/vensters" && ! grep -qi "online" "$TMP/vensters"' "developer mode: too little free space -> 'your computer is full'"
nep nmcli 'echo full'
# VS Code zoals de Winkel: systeembreed van de flathub van het systeem, met -y en zonder --noninteractive (dan mag KDE
# om een wachtwoord vragen). Eerst --user zonder flathub voor de gebruiker: dat mislukte altijd.
nep flatpak 'echo "$*" >>"'"$TMP"'/flatpak-args"; case "$1" in info) exit 1;; remotes) echo flathub;; esac; exit 0'
nep distrobox 'exit 0'
nep bugos-vscode-host 'echo "$*" >>"'"$TMP"'/vscode-host-args"'
rm -f "$TMP/vscode-host-args"
rm -f "$TMP/flatpak-args" "$TMP/thuis/.config/bugos/ontwikkelaar-aan"
BUGOS_VSCODE_HOST="$TMP/bin/bugos-vscode-host" draai bugos-developer aan
klopt '[ $code -eq 0 ] && grep -qx "install --system -y flathub com.visualstudio.code" "$TMP/flatpak-args" && ! grep -q -- "--user" "$TMP/flatpak-args"' \
    "ontwikkelaar: VS Code systeembreed van Flathub, zoals de Winkel (geen --noninteractive, geen --user)"
klopt 'grep -qx "app com.visualstudio.code" "$TMP/vscode-host-args"' \
    "developer mode: VS Code's terminal gets the host shell right away, as after an install from the Store"
# Geen flathub op het systeem (bugos-first-boot nog niet klaar): dan de bron voor de gebruiker erbij, en voor jou alleen.
nep flatpak 'echo "$*" >>"'"$TMP"'/flatpak-args"; case "$1" in info|remotes) exit 1;; esac; exit 0'
rm -f "$TMP/flatpak-args" "$TMP/thuis/.config/bugos/ontwikkelaar-aan"
draai bugos-developer aan
klopt '[ $code -eq 0 ] && grep -qx "remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo" "$TMP/flatpak-args" && grep -qx "install --user -y --noninteractive flathub com.visualstudio.code" "$TMP/flatpak-args"' \
    "ontwikkelaar: geen flathub op het systeem -> eerst de flathub van de gebruiker, dan VS Code voor jou"
# Lukt systeembreed niet (geen beheerder, of Annuleren bij het wachtwoord): dan voor jou alleen.
nep flatpak 'echo "$*" >>"'"$TMP"'/flatpak-args"; case "$1 $2" in info*) exit 1;; remotes*) echo flathub;; "install --system") echo "error: Not authorized" >&2; exit 1;; esac; exit 0'
rm -f "$TMP/flatpak-args" "$TMP/thuis/.config/bugos/ontwikkelaar-aan"
draai bugos-developer aan
klopt '[ $code -eq 0 ] && grep -q "install --user" "$TMP/flatpak-args"' "ontwikkelaar: systeembreed geweigerd -> VS Code voor jou alleen"
# Het Fedora-beeld ophalen lukt niet terwijl je online bent (een gastnetwerk dat de server tegenhoudt): dat zeggen.
nep flatpak 'exit 0'
nep distrobox 'case "$1" in list) exit 0;; create) echo "Error: pinging container registry registry.fedoraproject.org: dial tcp: i/o timeout" >&2; exit 1;; esac; exit 0'
rm -f "$TMP/vensters"
draai bugos-developer aan
klopt '[ $code -ne 0 ] && grep -q "dev box could not be made" "$TMP/vensters" && grep -qi "guest network" "$TMP/vensters" && ! grep -qi "are you online" "$TMP/vensters"' \
    "ontwikkelaar: Fedora-beeld niet te halen terwijl je online bent -> 'dev box could not be made', geen 'Are you online?'"
# De pakketten in het doosje lukken niet: dat zeggen, en het halve doosje dat we net maakten weer weg.
nep distrobox 'echo "$*" >>"'"$TMP"'/distrobox-args"; case "$1" in list) exit 0;; enter) exit 1;; esac; exit 0'
rm -f "$TMP/vensters" "$TMP/distrobox-args"
draai bugos-developer aan
klopt '[ $code -ne 0 ] && grep -q "installing the developer tools" "$TMP/vensters" && grep -q "^rm --force dev" "$TMP/distrobox-args"' \
    "ontwikkelaar: pakketten in het doosje mislukt -> dat wordt gezegd, en het halve doosje gaat weg"
nep distrobox 'echo "$*" >>"'"$TMP"'/distrobox-args"; case "$1" in list) echo "x | dev | y";; enter) exit 1;; esac; exit 0'
rm -f "$TMP/distrobox-args"
draai bugos-developer aan
klopt '[ $code -ne 0 ] && ! grep -q "^rm" "$TMP/distrobox-args"' "ontwikkelaar: een doosje dat er al was, blijft altijd staan"
rm -f "$TMP/bin/nmcli" "$TMP/thuis/.config/bugos/ontwikkelaar-aan"
nep flatpak 'exit 0'
nep distrobox 'case "$1" in list) exit 0;; *) exit 1;; esac'
draai bugos-developer aan
klopt '[ $code -ne 0 ] && [ ! -e "$TMP/thuis/.config/bugos/ontwikkelaar-aan" ]' "ontwikkelaar: dev-doosje mislukt -> niet aan"
nep distrobox 'case "$1" in list) exit 0;; enter) exit 1;; *) exit 0;; esac'
draai bugos-developer aan
klopt '[ $code -ne 0 ] && [ ! -e "$TMP/thuis/.config/bugos/ontwikkelaar-aan" ]' "ontwikkelaar: doosje binnengaan mislukt -> niet aan"
nep distrobox 'exit 0'
draai bugos-developer aan
klopt '[ $code -eq 0 ] && [ -e "$TMP/thuis/.config/bugos/ontwikkelaar-aan" ]' "ontwikkelaar: alles gelukt -> aan"
# U262: twee keer tegelijk aan (Welkom en Instellingen): de tweede wacht en ziet het doosje, geen "lukte niet".
rm -f "$TMP/thuis/.config/bugos/ontwikkelaar-aan" "$TMP/doos-er" "$TMP/doos-bezig"
nep distrobox 'case "$1" in
list) [ -e "'"$TMP"'/doos-er" ] && echo "x | dev | y"; exit 0;;
create) { [ -e "'"$TMP"'/doos-er" ] || [ -e "'"$TMP"'/doos-bezig" ]; } && exit 1
    touch "'"$TMP"'/doos-bezig"; /usr/bin/sleep 2; touch "'"$TMP"'/doos-er"; rm -f "'"$TMP"'/doos-bezig";;
esac; exit 0'
: >"$TMP/vensters"
nep bugos-vraag 'echo "$*" >>"'"$TMP"'/vensters"'
draai bugos-developer aan &
/usr/bin/sleep 0.5
draai bugos-developer aan
wait
klopt '! grep -qi "online" "$TMP/vensters" && [ -e "$TMP/thuis/.config/bugos/ontwikkelaar-aan" ]' \
    "U262: twee keer tegelijk ontwikkelaarsmodus aan: geen 'lukte niet', en daarna staat hij aan"
# U270: het doosje blijft draaien (podman/conmon): dat mag het slot niet vasthouden, anders wacht 'uit' eeuwig.
nep distrobox 'case "$1" in list) exit 0;; enter) (/usr/bin/sleep 20 &) ;; esac; exit 0'
draai bugos-developer aan
_t0=$(date +%s)
HOME="$TMP/thuis" XDG_CONFIG_HOME="$TMP/thuis/.config" PATH="$TMP/bin:$PATH" timeout 8 bash "$TMP/bugos-developer" uit >/dev/null 2>&1
_uit=$?
klopt '[ "$_uit" -eq 0 ] && [ $(( $(date +%s) - _t0 )) -lt 5 ]' "U270: 'uit' wacht niet op het draaiende doosje (het slot gaat niet mee)"
pkill -f "/usr/bin/sleep 20" 2>/dev/null || true
klopt '! grep -q "fedora-toolbox:latest" "$BIN/bugos-developer"' "U263: het dev-doosje gebruikt een vaste Fedora-versie, niet 'latest'"
nep bugos-vraag 'exit 0'

# U018: qdbus6 bestaat niet op Fedora 44. Herstarten (Hulp) en KWin herladen (lichte stand) gaan via gdbus.
nep gdbus 'echo "$*" >>"'"$TMP"'/dbus"'
rm -f "$TMP/dbus"
status_json 3000 2000
hulp controle_updates repareer >/dev/null
klopt 'grep -q "org.kde.LogoutPrompt.promptReboot" "$TMP/dbus" 2>/dev/null' "hulp: 'Nu herstarten' vraagt echt om te herstarten (gdbus)"
kopie bugos-light-mode
for p in kreadconfig6 kwriteconfig6 balooctl6; do nep "$p" 'exit 0'; done
rm -f "$TMP/dbus"
draai bugos-light-mode aan
klopt '[ "$(grep -c "org.kde.KWin.reconfigure" "$TMP/dbus" 2>/dev/null)" = 1 ]' "lichte stand aan: KWin wordt herladen (gdbus)"
rm -f "$TMP/dbus"
draai bugos-light-mode uit
klopt '[ "$(grep -c "org.kde.KWin.reconfigure" "$TMP/dbus" 2>/dev/null)" = 1 ]' "lichte stand uit: KWin wordt herladen (gdbus)"

# U008: Hulp leest wat nmcli zegt; in het Nederlands zegt nmcli "ingeschakeld" i.p.v. "enabled".
# Nep-nmcli praat Nederlands, behalve als LC_ALL=C (zoals echte programma's).
nep nmcli 'nl() { [ "${LC_ALL:-}" != C ]; }
case "$*" in
"-t -f TYPE device") echo wifi ;;
"radio wifi") if nl; then echo ingeschakeld; else echo enabled; fi ;;
"-t -f WIFI radio") if nl; then echo ingeschakeld; else echo enabled; fi ;;
esac'
klopt '[[ "$(HULP_LC_ALL="" HULP_LANG=nl_NL.UTF-8 hulp controle_wifi)" == ok* ]]' "hulp in het Nederlands: wifi die aan staat heet 'aan'"

# U022: KDE zet de gekozen taal in LANGUAGE (bijv. "nl:en_US"); BugOS moet die volgen (bash en Python).
taal_sh() { env -i PATH="$PATH" "$@" bash -c '. "$1/system_files/usr/share/bugos/lib.sh"; bugos_taal' _ "$ROOT"; }
taal_py() {
    env -i PATH="$PATH" PYTHONDONTWRITEBYTECODE=1 "$@" python3 -c \
        'import sys; sys.path.insert(0, sys.argv[1]); import bugos_base; print(bugos_base.TAAL)' \
        "$ROOT/system_files/usr/lib/bugos/python"
}
for soort in sh py; do
    klopt '[ "$(taal_$soort LANGUAGE=nl:en_US LANG=en_US.UTF-8)" = nl ]' "taal ($soort): KDE in het Nederlands (LANGUAGE=nl:en_US) -> nl"
    klopt '[ "$(taal_$soort LANGUAGE=en_US LANG=nl_NL.UTF-8)" = en ]' "taal ($soort): KDE in het Engels op een Nederlandse computer -> en"
    klopt '[ "$(taal_$soort LANG=nl_NL.UTF-8)" = nl ]' "taal ($soort): zonder LANGUAGE geldt LANG"
    klopt '[ "$(taal_$soort LANGUAGE=nl LC_ALL=C)" != nl ]' "taal ($soort): LC_ALL=C blijft Engels (zoals bij gettext)"
done

# U023: een gewone pc met 6 GB (Linux ziet daar zo'n 5,6-5,8 GB van) is niet "oud of traag".
kopie bugos-light-mode
sed -i "s|/proc/meminfo|$TMP/meminfo|" "$TMP/bugos-light-mode"
nep nproc 'echo 4'
licht_auto() {  # $1 = MemTotal in kB; print aan/uit
    printf 'MemTotal:       %s kB\n' "$1" >"$TMP/meminfo"
    rm -rf "$TMP/thuis/.config/bugos"
    draai bugos-light-mode auto
    draai bugos-light-mode status
    cat "$TMP/uit"
}
klopt '[ "$(licht_auto 5800000)" = uit ]' "lichte stand: 6 GB-pc (5,8 GB zichtbaar) -> niet vanzelf aan"
klopt '[ "$(licht_auto 7600000)" = uit ]' "lichte stand: 8 GB-pc -> niet vanzelf aan"
klopt '[ "$(licht_auto 3800000)" = aan ]' "lichte stand: 4 GB-pc -> wel vanzelf aan"
rm -f "$TMP/bin/nproc"

# U017: the performance overlay (MangoHud) reaches games only after signing in again; game mode says so honestly.
# (The overlay levels themselves are tested in tools/test_game_mode.sh.)
kopie bugos-game-mode
nep powerprofilesctl 'echo balanced'
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"'
rm -rf "$TMP/thuis/.config/bugos" "$TMP/thuis/.config/MangoHud" "$TMP/thuis/.config/environment.d" "$TMP/meldingen" "$TMP/dbus"
draai bugos-game-mode aan
# 'aan' zegt het sinds A-04 (VM-test) via de schermmelding van Plasma (gdbus, osdService), zodat 'niet storen'
# hem niet tegenhoudt; zonder Plasma via een gewone melding. Een van de twee moet het zeggen.
klopt 'grep -q "Sign in again" "$TMP/meldingen" 2>/dev/null || grep -q "osdService.showText.*Sign in again" "$TMP/dbus" 2>/dev/null' \
    "game mode on: says the performance overlay comes after signing in again"
rm -f "$TMP/meldingen"
MANGOHUD=1 draai bugos-game-mode uit
klopt 'grep -q "goes away after you sign in again" "$TMP/meldingen"' \
    "U054: game mode off in a session with MangoHud but without our file: the overlay goes after signing in again"
rm -f "$TMP/meldingen" "$TMP/dbus"
CF="$TMP/thuis/.config"
MHC="$CF/MangoHud/bugos.conf"
MANGOHUD=1 MANGOHUD_CONFIGFILE="$MHC" draai bugos-game-mode aan
klopt '! grep -q no_display "$MHC" && ! grep -q "Sign in again" "$TMP/meldingen" "$TMP/dbus" 2>/dev/null' \
    "U049: game mode on in a session that loads our file: visible at once, nothing about signing in"
MANGOHUD=1 MANGOHUD_CONFIGFILE="$MHC" draai bugos-game-mode uit
klopt 'grep -qx no_display "$MHC" && grep -qx MANGOHUD=1 "$CF/environment.d/80-bugos-mangohud.conf" && ! grep -q "sign in again" "$TMP/meldingen"' \
    "U049: game mode off: hidden at once, MangoHud stays ready, nothing about signing in"
# U032: the overlay off while this session still reads our file: keep it, hidden (else MangoHud's full HUD).
MANGOHUD=1 MANGOHUD_CONFIGFILE="$MHC" draai bugos-game-mode overlay off
klopt 'grep -qx no_display "$MHC" && [ ! -f "$CF/environment.d/80-bugos-mangohud.conf" ]' \
    "U032: overlay off in a session that uses it: stays hidden until signing in again"
# U035: your own MangoHud.conf is the Custom level.
mkdir -p "$CF/MangoHud"
printf 'fps_only\nposition=top-right\n' >"$CF/MangoHud/MangoHud.conf"
draai bugos-game-mode overlay custom
klopt 'grep -qx fps_only "$MHC" && grep -qx "position=top-right" "$MHC" && grep -qx no_display "$MHC"' \
    "U035: overlay custom: your own MangoHud layout (hidden while game mode is off)"
MANGOHUD=1 MANGOHUD_CONFIGFILE="$MHC" draai bugos-game-mode aan
klopt 'grep -qx fps_only "$MHC" && ! grep -q no_display "$MHC"' "U035: game mode on: your own layout, visible"
MANGOHUD=1 MANGOHUD_CONFIGFILE="$MHC" draai bugos-game-mode uit
rm -rf "$CF/MangoHud"
draai bugos-game-mode overlay fps
klopt '[ ! -f "$CF/environment.d/90-bugos-game-mode.conf" ]' "daarna game-modus uit: niets van MangoHud blijft staan"
nep notify-send 'exit 0'

# Diensten (systemd). Met systemd-analyze (als dat er is) kijken we of systemd ze kan lezen.
SD="$ROOT/system_files/usr/lib/systemd"
sd_goed() {  # geen klachten behalve "programma bestaat hier niet" (dat komt pas in BugOS zelf)
    command -v systemd-analyze >/dev/null 2>&1 || return 0
    # IPv6, lookup, initialize, connect: meldingen van een container zonder echte systemd, geen fouten in de dienst.
    ! systemd-analyze verify --man=no "$@" 2>&1 |
        grep -v -E "is not executable|IPv6|Failed to (lookup|initialize|connect|open)|not running" | grep -q .
}
# U020: zonder internet mag de eerste start de computer niet in "bezig met opstarten" houden.
klopt '! grep -q "^Type=oneshot" "$SD/system/bugos-ondertekend.service" && sd_goed "$SD/system/bugos-ondertekend.service" && grep -A6 "nm-online" "$BIN/bugos-ondertekend" | grep -q "Metered"' \
    "U236: overstappen op ondertekende updates laat het opstarten niet wachten en downloadt niet over een hotspot"
# TuneD (Power mode) asks ostree for its lock while it starts. An update that is busy then keeps the lock for minutes, and after 45
# seconds systemd stops TuneD: no Power mode until the next restart. It happened at the first start of every new installation.
for f in bugos-ondertekend.service rpm-ostreed-automatic.service; do
    klopt "cat '$SD/system/$f' '$SD/system/$f.d/'*.conf 2>/dev/null | grep -qE '^After=(.* )?tuned\\.service( |\$)'" \
        "B755: $f lets the power service (TuneD) start first"
done
klopt '! grep -q "^Type=oneshot" "$SD/system/bugos-first-boot.service"' \
    "eerste start: geen oneshot (het opstarten wacht dan op het downloaden en opnieuw proberen)"
klopt 'grep -q "^Restart=on-failure" "$SD/system/bugos-first-boot.service"' "eerste start: probeert het later opnieuw"
klopt 'sd_goed "$SD/system/bugos-first-boot.service"' "eerste start: systemd kan de dienst lezen"
# U021: elke dag op de klok, ook op laptops die slapen (een dag "na de vorige keer" telt niet door in slaap).
for klok in "$SD/system/bugos-update-apps.timer" "$SD/user/bugos-updatecheck.timer"; do
    naam="$(basename "$klok")"
    klopt 'grep -q "^OnCalendar=daily" "$klok" && grep -q "^Persistent=true" "$klok" &&
        ! grep -qE "^OnUnit(In)?[Aa]ctiveSec=" "$klok"' "$naam: elke dag op de klok, en inhalen als hij gemist is"
    klopt 'sd_goed "$klok" "${klok%.timer}.service"' "$naam: systemd kan hem lezen"
done
# The memory log: every five minutes for every user, a oneshot that never gets in the way (journal warnings only).
ML="$SD/user/bugos-memory-log"
klopt 'grep -q "^OnUnitActiveSec=5min" "$ML.timer" && grep -q "^WantedBy=timers.target" "$ML.timer" &&
    grep -q "^ExecStart=/usr/libexec/bugos-memory-log$" "$ML.service" && grep -q "^Nice=19" "$ML.service" &&
    [ -x "$ROOT/system_files/usr/libexec/bugos-memory-log" ]' "memory log: a timer every five minutes, a quiet oneshot"
klopt 'sd_goed "$ML.timer" "$ML.service"' "memory log: systemd can read the timer and the service"
klopt 'grep -q "^systemctl --global enable bugos-memory-log.timer" "$ROOT/build_files/build.sh"' \
    "memory log: build.sh turns the timer on for every user"
# Graphics card tuning: the boot guard runs before lactd and marks a clean shutdown; lactd itself is off until
# something is tuned, never runs with bugos.gpu=default, and the session gets a notice after a reset.
GG="$SD/system/bugos-gpu-guard.service"
klopt 'sd_goed "$GG" "$SD/user/bugos-gpu-notice.service" &&
    grep -q "^ExecStart=/usr/libexec/bugos-gpu-root guard-boot$" "$GG" &&
    grep -q "^ExecStop=/usr/libexec/bugos-gpu-root guard-shutdown$" "$GG" && grep -q "^Before=.*lactd.service" "$GG" &&
    [ -x "$ROOT/system_files/usr/libexec/bugos-gpu-root" ]' "graphics card: systemd can read the guard and the notice"
klopt 'grep -q "^ConditionKernelCommandLine=!bugos.gpu=default$" "$SD/system/lactd.service.d/bugos.conf" &&
    grep -q "^Requires=bugos-gpu-guard.service$" "$SD/system/lactd.service.d/bugos.conf"' \
    "graphics card: lactd waits for the guard and stays off with bugos.gpu=default"
klopt 'grep -qx "systemctl enable bugos-gpu-guard.service" "$ROOT/build_files/build.sh" &&
    grep -qx "systemctl disable lactd.service" "$ROOT/build_files/build.sh" &&
    grep -qx "systemctl --global enable bugos-gpu-notice.service" "$ROOT/build_files/build.sh" &&
    grep -q "^rpm -q lact-headless" "$ROOT/build_files/build.sh"' \
    "graphics card: build.sh installs lact-headless, turns the guard on and lactd off"
# U443: ook de systeemupdate van rpm-ostree (zijn eigen timer telt 'na opstarten' en 'na de vorige keer').
DI="$SD/system/rpm-ostreed-automatic.timer.d/50-bugos-elke-dag.conf"
klopt 'grep -qx "OnBootSec=" "$DI" && grep -qx "OnUnitInactiveSec=" "$DI" && grep -qx "OnCalendar=daily" "$DI" && grep -qx "Persistent=true" "$DI"' \
    "U443: de systeemupdate gaat elke dag op de klok, ook op een laptop die slaapt of kort aanstaat"

# U071: "niet storen" van vanochtend (1 uur) is vanavond voorbij: de hele tijd vergelijken, niet alleen de dag.
# shellcheck source=system_files/usr/share/bugos/lib.sh
. "$ROOT/system_files/usr/share/bugos/lib.sh"
dnd() { nep kreadconfig6 "echo '$1'"; PATH="$TMP/bin:$PATH" niet_storen_status; }
klopt '[ "$(dnd "$(date -d "-10 min" +%Y,%-m,%-d,%-H,%-M,7.913)")" = uit ]' "U071: niet storen dat 10 minuten geleden afliep: uit"
klopt '[ "$(dnd "$(date -d "+10 min" +%Y,%-m,%-d,%-H,%-M,7.913)")" = aan ]' "U071: niet storen tot over 10 minuten: aan"
klopt '[ "$(dnd "$(date -u -d "+2 hour" +%Y,%-m,%-d,%-H,%-M,12),UTC")" = aan ] && [ "$(dnd "$(date -u -d "-2 hour" +%Y,%-m,%-d,%-H,%-M,12),UTC")" = uit ]' \
    "U071: met een tijdzone erachter (zoals KDE dat soms schrijft)"
klopt '[ "$(dnd 2999,12,31,0,0,0)" = aan ] && [ "$(dnd "")" = uit ] && [ "$(dnd onzin)" = uit ] && [ "$(dnd 2999-01-01T00:00:00)" = aan ]' \
    "U071: spelmodus (2999), leeg, onzin en ISO-tijd"
# U089: app-updates niet over een verbinding met een databundel (Metered 1 of 3); anders wel, ook zonder NetworkManager.
# Zoals systemd hem draait: $$ wordt $.
voorwaarde="$(sed -n 's|^ExecCondition=\(/bin/bash .*\)|\1|p' "$ROOT/system_files/usr/lib/systemd/system/bugos-update-apps.service")"   # de Metered-regel
voorwaarde="${voorwaarde//\$\$/\$}"
gemeten() { nep busctl "$1"; PATH="$TMP/bin:$PATH" eval "$voorwaarde"; }
klopt '! gemeten "echo \"u 1\"" && ! gemeten "echo \"u 3\""' "U089: app-updates slaan een hotspot (Metered ja/vermoedelijk ja) over"
klopt 'gemeten "echo \"u 2\"" && gemeten "echo \"u 4\"" && gemeten "echo \"u 0\"" && gemeten "exit 1"' \
    "U089: app-updates gaan door bij wifi/kabel, onbekend, of zonder NetworkManager"
klopt 'grep -q "hicolor/scalable/places/distributor-logo.svg" "$ROOT/build_files/system.sh" && ! grep -q "hicolor/scalable/distributor-logo.svg" "$ROOT/build_files/system.sh" && grep -q "BugOS/places/scalable/distributor-logo.svg" "$ROOT/build_files/system.sh"' "U425: het BugOS-logo als distributor-logo staat in een map die echt doorzocht wordt"
klopt 'grep -q "flatpak-system-update.timer" "$ROOT/build_files/system.sh"' "U087: de bouw zet Universal Blue's eigen app-updates uit"
klopt '! grep -q "^ *systemctl --global mask flatpak-user-update" "$ROOT/build_files/system.sh"' \
    "U117: de bouw zet de app-updates per gebruiker niet voor altijd uit"
# U117: 'Updates vanzelf' aan/uit zet ook de app-updates per gebruiker aan/uit (niet voor altijd uit in de bouw).
mkdir -p "$TMP/user-units"
touch "$TMP/user-units/flatpak-user-update.timer"
kopie_updates
nep systemctl 'echo "$*" >>"'"$TMP"'/systemctl-log"'
: >"$TMP/systemctl-log"
BUGOS_SYSTEMD_USER="$TMP/user-units" draai bugos-updates hand
klopt 'grep -q -- "--global mask flatpak-user-update.timer" "$TMP/systemctl-log"' "U117: zelf updaten: ook de app-updates per gebruiker uit"
: >"$TMP/systemctl-log"
BUGOS_SYSTEMD_USER="$TMP/user-units" draai bugos-updates auto
klopt 'grep -q -- "--global unmask flatpak-user-update.timer" "$TMP/systemctl-log"' "U117: updates vanzelf: de app-updates per gebruiker weer aan"
nep systemctl 'exit 0'
# U132: licht/donker wisselen geeft ook geïnstalleerde Windows-programma's de nieuwe kleuren.
kopie bugos-theme
for p in plasma-apply-desktoptheme kwriteconfig6; do nep "$p" 'exit 0'; done
# Het kleurenschema onthouden, zodat bugos-theme kan zien wat er nu aan staat (U169).
nep plasma-apply-colorscheme 'echo "$1" >"'"$TMP"'/schema"'
nep kreadconfig6 'case "$*" in *ColorScheme*) cat "'"$TMP"'/schema" 2>/dev/null ;; esac'
nep wine 'echo "$*" >>"'"$TMP"'/wine-log"'
nep winepath 'echo "Z:$2"'
mkdir -p "$TMP/thuis/.local/share/bugos/windows"
: >"$TMP/wine-log"
draai bugos-theme donker
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -s "$TMP/thuis/.local/share/bugos/windows/.bugos-kleuren" ] && break; sleep 0.2; done
klopt 'grep -q "regedit /S Z:.*donker.reg" "$TMP/wine-log" && grep -q "^donker " "$TMP/thuis/.local/share/bugos/windows/.bugos-kleuren"' \
    "U132: donker: ook de Windows-programma's krijgen de donkere kleuren ($(cat "$TMP/wine-log" "$TMP/uit" 2>&1 | head -3 | tr "\n" " "))"
# U169: intussen alweer teruggezet (snel licht-donker-licht): de oude keuze zet de Windows-kleuren niet meer.
nep plasma-apply-colorscheme 'echo BugOSLight >"'"$TMP"'/schema"'
: >"$TMP/wine-log"
draai bugos-theme donker
sleep 1
klopt '[ ! -s "$TMP/wine-log" ]' "U169: een oudere licht/donker-keuze zet de Windows-kleuren niet meer"
nep plasma-apply-colorscheme 'echo "$1" >"'"$TMP"'/schema"'
# U342: lukt het omzetten niet, dan zegt bugos-theme dat (Instellingen toont dan 'Dat lukte niet', niet 'Klaar').
echo BugOSLight >"$TMP/schema"
nep plasma-apply-colorscheme 'exit 1'
draai bugos-theme donker
klopt '[ "$code" -ne 0 ]' "U342: licht/donker dat niet lukt, geeft een fout terug (niet 'Klaar')"
nep plasma-apply-colorscheme 'echo "$1" >"'"$TMP"'/schema"'
# U372: lukt het schrijven van gtk.css niet (bijv. een volle schijf), dan blijft je eigen gtk.css heel.
mkdir -p "$TMP/thuis/.config/gtk-3.0"
printf 'mijn regel {}\n' >"$TMP/thuis/.config/gtk-3.0/gtk.css"
rm -f "$TMP/thuis/.config/bugos/gtk-3.0"
nep cat 'exit 1'
nep flatpak 'exit 0'
draai bugos-theme inloggen
rm -f "$TMP/bin/cat"
klopt 'grep -qx "mijn regel {}" "$TMP/thuis/.config/gtk-3.0/gtk.css"' "U372: mislukt het schrijven, dan blijft je eigen gtk.css heel"
# U373: licht/donker omzetten laat een accentkleur staan die je zelf in KDE koos.
nep kwriteconfig6 'echo "$*" >>"'"$TMP"'/kw-thema"'
: >"$TMP/kw-thema"
draai bugos-theme donker
klopt '! grep -q "AccentColor --delete" "$TMP/kw-thema"' "U373: licht/donker omzetten laat je eigen accentkleur staan"
# A-01: open KDE-programma's (wachtwoordvraag van polkit, bureaubladmenu, klok-instellingen) hielden de lichte
# Kvantum-knoppen bij donker. bugos-theme wisselt nu de stijlnaam (kvantum <-> kvantum-dark) en stuurt KDE's
# StyleChanged-signaal, zodat ze de stijl opnieuw laden. Nep-KDE: widgetStyle in een bestand, gdbus schrijft een log.
echo kvantum >"$TMP/stijl"
nep kreadconfig6 'case "$*" in *ColorScheme*) cat "'"$TMP"'/schema" 2>/dev/null ;; *widgetStyle*) cat "'"$TMP"'/stijl" ;; esac'
nep kwriteconfig6 'echo "$*" >>"'"$TMP"'/kw-thema"; case "$*" in *widgetStyle*) printf "%s" "${!#}" >"'"$TMP"'/stijl" ;; esac'
nep gdbus 'echo "$*" >>"'"$TMP"'/gdbus-log"'
: >"$TMP/gdbus-log"
draai bugos-theme donker
klopt '[ "$(cat "$TMP/stijl")" = kvantum-dark ] && grep -q "org.kde.KGlobalSettings.notifyChange 2 0" "$TMP/gdbus-log"' \
    "A-01: donker: stijl kvantum-dark en open KDE-programma's horen het (StyleChanged)"
: >"$TMP/gdbus-log"
draai bugos-theme licht
klopt '[ "$(cat "$TMP/stijl")" = kvantum ] && grep -q "notifyChange 2 0" "$TMP/gdbus-log"' \
    "A-01: licht: stijl weer kvantum, en open programma's horen het ook"
# Zelf een andere stijl gekozen (Breeze): bugos-theme laat die staan.
echo Breeze >"$TMP/stijl"
draai bugos-theme donker
klopt '[ "$(cat "$TMP/stijl")" = Breeze ]' "A-01: een zelf gekozen stijl (Breeze) blijft staan bij licht/donker"
# Al donker met de oude naam 'kvantum' (van vóór deze wissel): bij het inloggen 'kvantum-dark'.
echo kvantum >"$TMP/stijl"
echo BugOSDark >"$TMP/schema"
nep flatpak 'exit 0'
draai bugos-theme inloggen
klopt '[ "$(cat "$TMP/stijl")" = kvantum-dark ]' "A-01: inloggen in donker zet de oude stijlnaam kvantum om naar kvantum-dark"
rm -f "$TMP/bin/gdbus"
nep kreadconfig6 'case "$*" in *ColorScheme*) cat "'"$TMP"'/schema" 2>/dev/null ;; esac'
nep kwriteconfig6 'exit 0'
# U302: van vóór de Engelse namen: 'BugOSDonker' wordt 'BugOSDark', en het oude game-modusbestand gaat weg.
echo BugOSDonker >"$TMP/schema"
mkdir -p "$TMP/thuis/.config/environment.d"
echo MANGOHUD=1 >"$TMP/thuis/.config/environment.d/90-bugos-spelmodus.conf"
nep flatpak 'exit 0'
draai bugos-theme inloggen
klopt '[ "$(cat "$TMP/schema")" = BugOSDark ] && [ ! -e "$TMP/thuis/.config/environment.d/90-bugos-spelmodus.conf" ]' \
    "U302: na de update van vóór de Engelse namen: donker blijft donker (BugOSDark), en de FPS-teller niet voor altijd aan"
# U148: na een nieuwe Wine-versie (de map is nog niet bijgewerkt) niet bij licht/donker Wine starten (dat toont een venster).
echo 1 >"$TMP/thuis/.local/share/bugos/windows/.update-timestamp"
: >"$TMP/wine-log"
rm -f "$TMP/thuis/.local/share/bugos/windows/.bugos-kleuren"
if [ -f /usr/share/wine/wine.inf ]; then
    draai bugos-theme licht
    sleep 1
    klopt '[ ! -s "$TMP/wine-log" ]' "U148: nieuwe Wine-versie: niet bij licht/donker bijwerken (dat doet het openen van een programma)"
fi
rm -f "$TMP/thuis/.local/share/bugos/windows/.update-timestamp"
nep wine 'exit 0'
# The logins above turned true black on by default; in the image (where BugOSBlack.colors exists) dark would then
# give the true-black title bar. These checks are about plain dark: this account turned true black off.
mkdir -p "$TMP/thuis/.config/bugos" && touch "$TMP/thuis/.config/bugos/zwart-standaard" && rm -f "$TMP/thuis/.config/bugos/zwart"
# Title bars: light/dark switches the BugOS title bar (Aurorae theme BugOS <-> BugOSDark) and tells KWin, but only
# when a BugOS title bar is in use. Fake KDE: kwinrc's library and theme in files, gdbus writes a log.
kopie bugos-theme
export BUGOS_AURORAE_THEMES="$ROOT/system_files/usr/share/aurorae/themes"
# These checks are about the Aurorae fallback: BugOS's own decoration is not installed here (see decoration_once below).
export BUGOS_DECORATION_PLUGIN="$TMP/nowhere/org.bugos.decoration.so"
echo org.kde.kwin.aurorae >"$TMP/deco-lib"
echo __aurorae__svg__BugOS >"$TMP/deco-theme"
nep kreadconfig6 'case "$*" in *ColorScheme*) cat "'"$TMP"'/schema" 2>/dev/null ;;
    *kdecoration2*library*) cat "'"$TMP"'/deco-lib" ;; *kdecoration2*theme*) cat "'"$TMP"'/deco-theme" ;; esac'
# Like KConfig: deleting 'library' (which /etc/xdg/kwinrc has) leaves 'library[$d]', which hides the system default
# too (KWin then falls back to Breeze); the theme has no system default and just goes.
nep kwriteconfig6 'case "$*" in *kdecoration2*library*--delete) echo "[\$d]" >"'"$TMP"'/deco-lib" ;;
    *kdecoration2*library*) printf "%s\n" "${!#}" >"'"$TMP"'/deco-lib" ;;
    *kdecoration2*theme*--delete) : >"'"$TMP"'/deco-theme" ;; *kdecoration2*theme*) printf "%s\n" "${!#}" >"'"$TMP"'/deco-theme" ;; esac'
nep gdbus 'echo "$*" >>"'"$TMP"'/gdbus-log"'
: >"$TMP/gdbus-log"
draai bugos-theme donker
klopt '[ "$(cat "$TMP/deco-theme")" = __aurorae__svg__BugOSDark ] && grep -q "org.kde.KWin.reconfigure" "$TMP/gdbus-log"' \
    "title bar: dark switches to the dark BugOS title bar and KWin redraws it"
: >"$TMP/gdbus-log"
draai bugos-theme donker
klopt '[ "$(cat "$TMP/deco-theme")" = __aurorae__svg__BugOSDark ] && ! grep -q "KWin.reconfigure" "$TMP/gdbus-log"' \
    "title bar: already dark: nothing to redraw"
draai bugos-theme licht
klopt '[ "$(cat "$TMP/deco-theme")" = __aurorae__svg__BugOS ]' "title bar: light switches back to the light BugOS title bar"
echo __aurorae__svg__SomethingElse >"$TMP/deco-theme"
: >"$TMP/gdbus-log"
draai bugos-theme donker
klopt '[ "$(cat "$TMP/deco-theme")" = __aurorae__svg__SomethingElse ] && ! grep -q "KWin.reconfigure" "$TMP/gdbus-log"' \
    "title bar: a title bar you picked yourself stays"
echo org.kde.breeze >"$TMP/deco-lib"
echo Breeze >"$TMP/deco-theme"
draai bugos-theme licht
klopt '[ "$(cat "$TMP/deco-theme")" = Breeze ]' "title bar: Breeze (the fallback) stays Breeze"
echo org.kde.kwin.aurorae.v2 >"$TMP/deco-lib"
echo __aurorae__svg__BugOS >"$TMP/deco-theme"
draai bugos-theme donker
klopt '[ "$(cat "$TMP/deco-theme")" = __aurorae__svg__BugOSDark ]' \
    "title bar: also with Plasma's newer Aurorae (org.kde.kwin.aurorae.v2) dark gives the dark title bar"
echo org.kde.kwin.aurorae >"$TMP/deco-lib"
echo __aurorae__svg__BugOS >"$TMP/deco-theme"
echo BugOSDark >"$TMP/schema"
nep flatpak 'exit 0'
draai bugos-theme inloggen
klopt '[ "$(cat "$TMP/deco-theme")" = __aurorae__svg__BugOSDark ]' \
    "title bar: logging in with dark (for example after the update that brought it) gives the dark title bar"
BUGOS_AURORAE_THEMES="$TMP/nowhere" draai bugos-theme licht
klopt '[ "$(cat "$TMP/deco-theme")" = __aurorae__svg__BugOSDark ]' "title bar: without the theme files nothing changes"
# BugOS's own decoration (org.bugos.decoration): at the first login with it installed, an account that still has the
# old BugOS Aurorae title bar in its own kwinrc loses those keys (then /etc/xdg/kwinrc's default counts), once.
mkdir -p "$TMP/plugin" && touch "$TMP/plugin/org.bugos.decoration.so"
echo org.kde.kwin.aurorae.v2 >"$TMP/deco-lib"
echo __aurorae__svg__BugOSDark >"$TMP/deco-theme"
rm -f "$TMP/thuis/.config/bugos/decoration-1"
draai bugos-theme inloggen
klopt '[ "$(cat "$TMP/deco-lib")" = org.kde.kwin.aurorae.v2 ] && [ -s "$TMP/deco-theme" ] && [ ! -e "$TMP/thuis/.config/bugos/decoration-1" ]' \
    "own title bar: not installed: the Aurorae title bar stays and the account is not marked"
: >"$TMP/gdbus-log"
BUGOS_DECORATION_PLUGIN="$TMP/plugin/org.bugos.decoration.so" draai bugos-theme inloggen
klopt '[ "$(cat "$TMP/deco-lib")" = org.bugos.decoration ] && [ ! -s "$TMP/deco-theme" ] && grep -q "org.kde.KWin.reconfigure" "$TMP/gdbus-log" && [ -e "$TMP/thuis/.config/bugos/decoration-1" ]' \
    "own title bar: the old BugOS Aurorae title bar is replaced by BugOS's own once (KWin reconfigures); the library is named, not deleted (library[\$d] would hide the default and give Breeze)"
echo org.kde.kwin.aurorae >"$TMP/deco-lib"
echo __aurorae__svg__BugOS >"$TMP/deco-theme"
BUGOS_DECORATION_PLUGIN="$TMP/plugin/org.bugos.decoration.so" draai bugos-theme inloggen
klopt '[ "$(cat "$TMP/deco-lib")" = org.kde.kwin.aurorae ]' \
    "own title bar: whoever picks the Aurorae BugOS title bar again afterwards keeps it"
rm -f "$TMP/thuis/.config/bugos/decoration-1"
echo org.kde.breeze >"$TMP/deco-lib"
echo Breeze >"$TMP/deco-theme"
BUGOS_DECORATION_PLUGIN="$TMP/plugin/org.bugos.decoration.so" draai bugos-theme inloggen
klopt '[ "$(cat "$TMP/deco-lib")" = org.kde.breeze ] && [ "$(cat "$TMP/deco-theme")" = Breeze ] && [ -e "$TMP/thuis/.config/bugos/decoration-1" ]' \
    "own title bar: a title bar someone picked (Breeze) stays"
unset BUGOS_AURORAE_THEMES BUGOS_DECORATION_PLUGIN
rm -f "$TMP/bin/gdbus"
nep kreadconfig6 'case "$*" in *ColorScheme*) cat "'"$TMP"'/schema" 2>/dev/null ;; esac'
nep kwriteconfig6 'exit 0'
# U180: de eerste start downloadt de apps niet over een telefoon-hotspot (later opnieuw).
nep nm-online 'echo nm-online >>"'"$TMP"'/nm-log"; exit 0'
kopie bugos-first-boot
sed -i -e "s|/var/lib/bugos|$TMP/var-bugos|g" -e "s|/usr/bin/bugos-updates|$TMP/bin/bugos-updates|g" "$TMP/bugos-first-boot"
nep bugos-updates 'exit 0'   # updates vanzelf
nep busctl 'echo "u 1"'
# Een nep-flatpak die onthoudt wat er 'geïnstalleerd' is (fp-geinstalleerd): 'info' klopt alleen voor die apps,
# 'install' zet de app erbij, behalve een app in fp-faal (dan mislukt het, zoals zonder internet). Alles in flatpak-log.
: >"$TMP/fp-geinstalleerd"
: >"$TMP/fp-faal"
nep flatpak 'echo "$*" >>"'"$TMP"'/flatpak-log"
laatste="${*: -1}"
case "$1" in
    info) grep -qxF -- "$laatste" "'"$TMP"'/fp-geinstalleerd" ;;
    install) if grep -qxF -- "$laatste" "'"$TMP"'/fp-faal"; then exit 1; fi; echo "$laatste" >>"'"$TMP"'/fp-geinstalleerd" ;;
    *) exit 0 ;;
esac'
LIJST_ECHT="$ROOT/system_files/usr/share/bugos/standaard-apps.txt"
AANTAL="$(grep -cvE '^\s*(#|$)' "$LIJST_ECHT" || true)"
: >"$TMP/flatpak-log"
draai bugos-first-boot
klopt '[ "$code" -ne 0 ] && ! grep -q "^install" "$TMP/flatpak-log"' "U180: eerste start over een hotspot: nog niets downloaden, later opnieuw"
nep busctl 'exit 0'
: >"$TMP/flatpak-log"
draai bugos-first-boot
klopt '[ "$code" -eq 0 ] && ! grep -qE "org.kde.(gwenview|okular|kcalc|ark|elisa|haruna|dragonplayer)" "$TMP/flatpak-log" && [ -x "$BIN/bugos-pdf" ] && [ -x "$BIN/bugos-fotos" ] && [ -x "$BIN/bugos-uitpakken" ] && [ -x "$BIN/bugos-muziek" ] && [ -x "$BIN/bugos-videos" ]' \
    "U224: na de installatie opent BugOS zelf PDF's, foto's, zip-bestanden, muziek en video's (geen Okular, Gwenview, KCalc, Ark, Elisa of Haruna meer vooraf)"
klopt '! grep -q "org.mozilla.firefox" "$TMP/flatpak-log" && ! grep -qE "LibreOffice|VLC|Steam" "$TMP/flatpak-log"' \
    "Zo weinig mogelijk vooraf: geen Firefox (je kiest je browser in Welkom), geen LibreOffice, VLC of Steam (die haal je uit de Winkel)"
klopt 'grep -qx org.mozilla.firefox "$TMP/var-bugos/standaard-apps-klaargezet"' \
    "Browser: op een nieuwe computer telt Firefox als klaargezet (komt later ook nooit vanzelf)"
klopt '[ "$(grep -c "^install" "$TMP/flatpak-log")" -eq "$AANTAL" ] && [ -e "$TMP/var-bugos/eerste-start-klaar" ] && [ "$(sort -u "$TMP/var-bugos/standaard-apps-klaargezet" | wc -l)" -eq "$((AANTAL + 1))" ]' \
    "Winkel: elke standaard-app apart geïnstalleerd en onthouden als klaargezet ($AANTAL apps, plus Firefox als 'niet vanzelf')"
klopt 'grep -q "remote-modify --system --enable flathub" "$TMP/flatpak-log"' "U466: een uitgeschakelde flathub wordt bij de eerste start weer aangezet"
# Daarna: alles is al klaar. Dan meteen stoppen, zonder op internet te wachten of flatpak iets te laten doen.
: >"$TMP/flatpak-log"
: >"$TMP/nm-log"
draai bugos-first-boot
klopt '[ "$code" -eq 0 ] && ! grep -qE "^(install|remote)" "$TMP/flatpak-log" && [ ! -s "$TMP/nm-log" ]' \
    "Winkel: alles al klaargezet: de dienst stopt meteen (geen wachten op internet bij elke start)"
# Je verwijdert een standaard-app zelf (Winkel of Instellingen > Apps): BugOS zet hem nooit meer vanzelf terug.
# (Met een eigen lijst van één app: de echte lijst is leeg, wat je vooraf nodig hebt zit in BugOS zelf.)
echo org.voorbeeld.Pdf >"$TMP/lijst-een"
export BUGOS_STANDAARD_APPS="$TMP/lijst-een"
: >"$TMP/flatpak-log"
draai bugos-first-boot
klopt '[ "$code" -eq 0 ] && grep -q "flathub org.voorbeeld.Pdf$" "$TMP/flatpak-log"' "Winkel: een app die bij de lijst komt, wordt klaargezet"
sed -i '/^org.voorbeeld.Pdf$/d' "$TMP/fp-geinstalleerd"
: >"$TMP/flatpak-log"
draai bugos-first-boot
unset BUGOS_STANDAARD_APPS
klopt '[ "$code" -eq 0 ] && ! grep -q "^install" "$TMP/flatpak-log"' \
    "Winkel: een standaard-app die je zelf verwijderde, komt niet vanzelf terug"
# Eén app lukt niet (de server hapert): de andere komen toch, en alleen die ene wordt later opnieuw geprobeerd.
# (Met een eigen lijst van twee apps: de echte lijst is leeg.)
printf '%s\n' org.voorbeeld.Foto org.voorbeeld.Pdf >"$TMP/lijst-twee"
export BUGOS_STANDAARD_APPS="$TMP/lijst-twee"
rm -f "$TMP/var-bugos/standaard-apps-klaargezet" "$TMP/var-bugos/eerste-start-klaar"
: >"$TMP/fp-geinstalleerd"
echo org.voorbeeld.Pdf >"$TMP/fp-faal"
: >"$TMP/flatpak-log"
draai bugos-first-boot
klopt '[ "$code" -ne 0 ] && grep -qx org.voorbeeld.Foto "$TMP/var-bugos/standaard-apps-klaargezet" && ! grep -qx org.voorbeeld.Pdf "$TMP/var-bugos/standaard-apps-klaargezet" && [ ! -e "$TMP/var-bugos/eerste-start-klaar" ]' \
    "Winkel: lukt één app niet, dan komen de andere toch, en de dienst probeert het later opnieuw (Restart=on-failure)"
: >"$TMP/fp-faal"
: >"$TMP/flatpak-log"
draai bugos-first-boot
klopt '[ "$code" -eq 0 ] && [ "$(grep -c "^install" "$TMP/flatpak-log")" -eq 1 ] && grep -q "flathub org.voorbeeld.Pdf$" "$TMP/flatpak-log"' \
    "Winkel: de volgende keer alleen de app die nog niet lukte"
unset BUGOS_STANDAARD_APPS
# Een computer van vóór deze versie (de oude vaste lijst: eerste-start-klaar en standaard-apps-2). LibreOffice, VLC,
# Gwenview en Okular zette die al klaar (en wie ze verwijderde, krijgt ze niet terug); Firefox en Steam waren pakketten
# die met deze update weg zijn: die komen als Flatpak, ook als je je updates zelf doet.
rm -f "$TMP/var-bugos/"*
touch "$TMP/var-bugos/eerste-start-klaar" "$TMP/var-bugos/standaard-apps-2"
: >"$TMP/fp-geinstalleerd"
: >"$TMP/flatpak-log"
nep bugos-updates 'exit 1'   # zelf updaten
draai bugos-first-boot
klopt '[ "$code" -eq 0 ] && grep -q "flathub org.mozilla.firefox$" "$TMP/flatpak-log" && [ "$(grep -c "^install" "$TMP/flatpak-log")" -eq 1 ]' \
    "Winkel: na de update van de oude versie: Firefox als Flatpak erbij, de al klaargezette apps niet opnieuw (Steam niet meer vanzelf)"
# U239/U308: een nieuwe standaard-app in een latere BugOS-versie. Met 'zelf updaten' niet vanzelf (U308), wel
# onthouden dat hij is overgeslagen (U320); met 'vanzelf' wel, één keer (U239).
cp "$LIJST_ECHT" "$TMP/lijst-nieuw"
echo org.voorbeeld.Nieuw >>"$TMP/lijst-nieuw"
: >"$TMP/flatpak-log"
export BUGOS_STANDAARD_APPS="$TMP/lijst-nieuw"
draai bugos-first-boot
klopt '[ "$code" -eq 0 ] && ! grep -q "^install" "$TMP/flatpak-log" && [ -e "$TMP/var-bugos/standaard-apps-overgeslagen" ]' \
    "U308: 'zelf updaten': een nieuwe standaard-app komt niet vanzelf (wel onthouden voor later)"
klopt 'grep -q "rm -f /var/lib/bugos/standaard-apps-overgeslagen" "$BIN/bugos-updates" && grep -q "systemctl start --no-block bugos-first-boot.service" "$BIN/bugos-updates"' \
    "U320: zet je updates later op 'vanzelf', dan komen de overgeslagen standaard-apps alsnog"
nep bugos-updates 'exit 0'
: >"$TMP/flatpak-log"
draai bugos-first-boot
klopt '[ "$code" -eq 0 ] && [ "$(grep -c "^install" "$TMP/flatpak-log")" -eq 1 ] && grep -q "flathub org.voorbeeld.Nieuw$" "$TMP/flatpak-log"' \
    "U239: 'vanzelf': de nieuwe standaard-app komt erbij, alleen die"
# Een kapotte regel in de lijst (geen app-id, of een optie) gaat nooit naar flatpak.
printf '%s\n' "-rf.x.y" "geen-id" >"$TMP/lijst-kapot"
: >"$TMP/flatpak-log"
export BUGOS_STANDAARD_APPS="$TMP/lijst-kapot"
draai bugos-first-boot
unset BUGOS_STANDAARD_APPS
klopt '[ "$code" -eq 0 ] && ! grep -qE "geen-id|-rf" "$TMP/flatpak-log"' "Winkel: alleen echte app-ids uit de lijst gaan naar flatpak"
# De dienst: bij elke start (geen ConditionPathExists op een 'klaar'-bestand meer), met een timer als vangnet.
klopt '! grep -q "^ConditionPathExists=!" "$SD/system/bugos-first-boot.service" && grep -q "^OnBootSec=" "$SD/system/bugos-first-boot.timer" && grep -q "^OnUnitInactiveSec=" "$SD/system/bugos-first-boot.timer" && grep -q "systemctl enable bugos-first-boot.timer" "$ROOT/build_files/build.sh"' \
    "Winkel: geen internet bij de eerste start: de dienst probeert het opnieuw, en een timer later nog eens"
klopt 'sd_goed "$SD/system/bugos-first-boot.timer" "$SD/system/bugos-first-boot.service"' "Winkel: systemd kan de timer lezen"
klopt '! grep -qxE "\s*firefox\s*" "$ROOT/build_files/packages.txt" && ! grep -q "dnf5 install -y --skip-unavailable steam" "$ROOT/build_files/build.sh"' \
    "Winkel: Firefox en Steam zitten niet meer als pakket in het beeld"
# VM-test 2026-11-16: kinoite-main brengt Firefox zelf mee, met firefox-langpacks erbij; rpm -e --test firefox
# weigerde daardoor, en dan had je twee Firefoxen (pakket en Flatpak). Samen weghalen.
klopt 'grep -q "\"firefox,firefox-langpacks org.mozilla.firefox nee\"" "$ROOT/build_files/build.sh" && grep -q "rpm -e --test \"\${weg\[@\]}\"" "$ROOT/build_files/build.sh"'     "Winkel: Firefox gaat samen met zijn taalpakketten uit het beeld (anders weigert rpm)"
klopt '[ "$(grep -E "^(x-scheme-handler/https?|text/html)=" "$ROOT/system_files/etc/xdg/kde-mimeapps.list" | cut -d= -f2 | sort -u)" = "bugos-open-link.desktop;" ]' \
    "Browser: BugOS zet geen vaste standaardbrowser meer (je kiest hem in Welkom): only bugos-open-link, for web links (B428)"
klopt 'grep -q "^L+ /var/lib/flatpak/extension/org.mozilla.firefox.systemconfig/x86_64/stable .* /usr/share/bugos/firefox-systemconfig$" "$ROOT/system_files/usr/lib/tmpfiles.d/bugos-firefox.conf" && grep -qF "pref(\"browser.tabs.inTitlebar\", 0);" "$ROOT/system_files/usr/share/bugos/firefox-systemconfig/defaults/pref/bugos.js"' \
    "Winkel: de BugOS-instellingen voor Firefox (zelfde vensterbalk) gelden ook voor de Flatpak"
nep bugos-updates 'exit 0'
klopt 'grep -q "^image/jpeg=bugos-fotos.desktop;" "$ROOT/system_files/etc/xdg/kde-mimeapps.list" && grep -q "^application/pdf=bugos-pdf.desktop;" "$ROOT/system_files/etc/xdg/kde-mimeapps.list" && grep -q "^MimeType=.*image/jpeg;" "$ROOT/system_files/usr/share/applications/bugos-fotos.desktop" && grep -q "^MimeType=application/pdf;" "$ROOT/system_files/usr/share/applications/bugos-pdf.desktop" && grep -q "^application/zip=bugos-uitpakken.desktop;" "$ROOT/system_files/etc/xdg/kde-mimeapps.list" && grep -q "^MimeType=application/zip;.*application/x-7z-compressed;.*application/vnd.rar;" "$ROOT/system_files/usr/share/applications/bugos-uitpakken.desktop" && grep -q "^audio/mpeg=bugos-muziek.desktop;" "$ROOT/system_files/etc/xdg/kde-mimeapps.list" && grep -q "^MimeType=audio/mpeg;.*audio/flac;" "$ROOT/system_files/usr/share/applications/bugos-muziek.desktop" && grep -q "^video/mp4=bugos-videos.desktop;" "$ROOT/system_files/etc/xdg/kde-mimeapps.list" && grep -q "^MimeType=video/mp4;.*video/x-matroska;" "$ROOT/system_files/usr/share/applications/bugos-videos.desktop"' \
    "U224: een foto opent standaard in Foto's van BugOS, een PDF in de PDF-lezer, een zip in Uitpakken, een mp3 in Muziek en een mp4 in Video's"
klopt 'grep -qx "kio-fuse" "$ROOT/build_files/packages.txt"' \
    "U225: een telefoon of camera opent in Bestanden (kio-fuse geeft KDE-adressen als gewone map)"
# U247: inloggen zonder wachtwoord: niet voor root, en het bestand is leesbaar ook met umask 077.
kopie bugos-login
sed -i "s|/etc/plasmalogin.conf.d|$TMP/plasmalogin.conf.d|; s|/etc/sddm.conf.d|$TMP/plasmalogin.conf.d|" "$TMP/bugos-login"
draai bugos-login aan root
klopt '[ "$code" -eq 2 ] && [ ! -e "$TMP/plasmalogin.conf.d/50-bugos-login.conf" ]' "U247: root kan niet vanzelf inloggen"
if [ "$(id -u)" -eq 0 ]; then
    nep id 'case "$*" in "-u") echo 0 ;; "-u nobody") echo 1000 ;; *) /usr/bin/id "$@" ;; esac'
    rm -f "$TMP/plasmalogin.conf.d/50-bugos-login.conf"
    (umask 077; draai bugos-login aan nobody)
    klopt '[ "$(stat -c %a "$TMP/plasmalogin.conf.d/50-bugos-login.conf" 2>/dev/null)" = 644 ]' \
        "U247: het inlogbestand is leesbaar voor het inlogscherm, ook met umask 077"
    # U413: schrijven mislukt (schijf vol): niet 'aan' zeggen.
    rm -f "$TMP/plasmalogin.conf.d/50-bugos-login.conf"
    mkdir -p "$TMP/plasmalogin.conf.d/50-bugos-login.conf.nieuw"
    draai bugos-login aan nobody
    rmdir "$TMP/plasmalogin.conf.d/50-bugos-login.conf.nieuw"
    klopt '[ "$code" -ne 0 ] && ! grep -qx aan "$TMP/uit"' "U413: inloggen zonder wachtwoord: lukt het schrijven niet, dan niet 'aan'"
fi
nep id 'case "$*" in "-u") echo 0 ;; "-u nobody") echo 65534 ;; *) /usr/bin/id "$@" ;; esac'
draai bugos-login aan nobody
klopt '[ "$code" -eq 2 ]' "U258: 'nobody' (65534) en systeemgebruikers boven UID_MAX loggen niet vanzelf in"
nep id 'echo 0'
klopt 'grep -qx "umask 022" "$BIN/bugos-updates"' "U247: de updatekeuze is voor iedereen leesbaar, ook met umask 077"
klopt 'grep -q "rpm-ostree-countme.timer" "$ROOT/build_files/system.sh"' "U250: de bouw zet de wekelijkse countme-tel van Fedora uit (BugOS verzamelt niets)"
# U264: de FPS-teller ook in games uit de Winkel (Flatpak): MangoHud voor elke freedesktop-fundering.
kopie bugos-flatpak-style
nep flatpak 'case "$1" in
remotes) echo flathub;;
list) printf "org.freedesktop.Platform\t24.08\norg.kde.Platform\t6.9\n";;
info) exit 1;;
install) echo "$*" >>"'"$TMP"'/fp-install";;
esac; exit 0'
: >"$TMP/fp-install"
draai bugos-flatpak-style
klopt 'grep -q "org.freedesktop.Platform.VulkanLayer.MangoHud//24.08" "$TMP/fp-install" && grep -q "org.kde.KStyle.Kvantum//6.9" "$TMP/fp-install"' \
    "U264: de FPS-teller werkt ook in games uit de Winkel (MangoHud voor Flatpak)"
klopt '! grep -q "^[A-Za-z]*=.*network-online" "$ROOT/system_files/usr/lib/systemd/system/bugos-first-boot.service" && ! grep -q "^[A-Za-z]*=.*network-online" "$ROOT/system_files/usr/lib/systemd/system/bugos-ondertekend.service" && grep -q "nm-online" "$BIN/bugos-first-boot"' \
    "U312: elke keer opstarten wacht niet op het netwerk voor de eerste-start- en ondertekend-dienst (ze wachten zelf)"
klopt 'grep -q "compileall -q --invalidation-mode checked-hash /usr/lib/bugos/python" "$ROOT/build_files/build.sh" && grep -qx "\*\*/__pycache__" "$ROOT/.dockerignore"' \
    "U313/U314: de Python-onderdelen staan vooraf vertaald in BugOS (en geen oude lokale __pycache__)"
# U321-U326: BugOS binnen KDE.
klopt 'grep -q "plasma-discover-notifier" "$ROOT/build_files/build.sh" && grep -qx "UseUnattendedUpdates=false" "$ROOT/system_files/etc/xdg/PlasmaDiscoverUpdates"' \
    "U321: KDE's updatemelder werkt de apps niet stilletjes bij (ook niet bij 'Ik kies zelf wanneer')"
klopt 'grep -qx "X-KDE-Shortcuts=Meta+E" "$ROOT/system_files/usr/share/applications/bugos-files.desktop" && grep -qx "X-KDE-Shortcuts=Meta+I" "$ROOT/system_files/usr/share/applications/bugos-settings.desktop" && grep -q "X-KDE-Shortcuts=Meta+E\$//. /usr/share/applications/org.kde.dolphin.desktop" "$ROOT/build_files/style.sh"' \
    "U322: Windows+E opent BugOS Bestanden en Windows+I BugOS Instellingen (niet Dolphin en de KDE-instellingen)"
klopt 'grep -q "desktop-entry:bugos-settings" "$ROOT/system_files/usr/share/bugos/lib.sh" && grep -q "desktop-entry:bugos-settings" "$BIN/bugos-updatecheck" && grep -q "expire-time=0" "$BIN/bugos-updatecheck"' \
    "U323: BugOS-meldingen blijven in de meldingengeschiedenis, en 'Nu updaten' verdwijnt niet vanzelf"
klopt 'grep -q "snel.tr(\"Instellingen\", \"Settings\")" "$ROOT/system_files/usr/share/plasma/plasmoids/org.bugos.quickmenu/contents/ui/QuickMenu.qml"' \
    "U324: het tandwiel in het snelmenu heet 'Instellingen' (niet 'Alle instellingen', zo heet de KDE-app)"
klopt 'grep -q "^x-scheme-handler/appstream=bugos-store.desktop" "$ROOT/system_files/etc/xdg/kde-mimeapps.list"' \
    "U326: een 'Installeren'-link van Flathub opent de BugOS Winkel"
kopie bugos-theme
nep kreadconfig6 'case "$*" in *ColorScheme*) echo BreezeDark ;; *BackgroundNormal*) echo 32,35,38 ;; esac'
klopt '[ "$(HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" bash "$TMP/bugos-theme" status 2>/dev/null)" = donker ]' \
    "U325: Breeze Dark (gekozen in de KDE-instellingen) telt als donker"
nep kreadconfig6 'case "$*" in *ColorScheme*) echo BreezeDark ;; *BackgroundNormal*) echo 32,35,38,255 ;; esac'
klopt '[ "$(HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" bash "$TMP/bugos-theme" status 2>/dev/null)" = donker ]' \
    "U331: een donkere kleur met doorzichtigheid (r,g,b,a) telt ook als donker"
# B-04: bugos-tijd (de klok, als beheerder via pkexec met een Nederlandse zin van BugOS). Als root roept het alleen
# timedatectl aan, en alleen met een tijdzone die timedatectl zelf kent en een tijd in de goede vorm.
kopie bugos-tijd
nep id 'echo 0'
# The list comes in parts, like the real one of 600 zones: whoever stops reading at the first match ends it halfway (B144).
nep timedatectl 'case "$1" in list-timezones) printf "Europe/Amsterdam\nEurope/Athens\n"; sleep 0.2; seq -f "Zone/%g" 600 ;; *) echo "$*" >>"'"$TMP"'/timedatectl" ;; esac'
rm -f "$TMP/timedatectl"
draai bugos-tijd vanzelf uit
klopt '[ $code -eq 0 ] && grep -qx "set-ntp false" "$TMP/timedatectl"' "B-04: bugos-tijd vanzelf uit -> timedatectl set-ntp false"
draai bugos-tijd zone Europe/Athens
klopt '[ $code -eq 0 ] && grep -qx "set-timezone Europe/Athens" "$TMP/timedatectl"' \
    "B-04: bugos-tijd zone -> timedatectl set-timezone (B144: also for a zone at the top of the list)"
rm -f "$TMP/timedatectl"
draai bugos-tijd zone "../../etc/shadow"
klopt '[ $code -eq 2 ] && [ ! -f "$TMP/timedatectl" ]' "B-04: bugos-tijd weigert een rare tijdzone (draait als root)"
draai bugos-tijd zone Mars/Olympus
klopt '[ $code -eq 2 ] && [ ! -f "$TMP/timedatectl" ]' "B-04: bugos-tijd weigert een tijdzone die timedatectl niet kent"
draai bugos-tijd klok "2026-11-14 13:05:00"
klopt '[ $code -eq 0 ] && grep -qx "set-time 2026-11-14 13:05:00" "$TMP/timedatectl"' "B-04: bugos-tijd klok -> timedatectl set-time"
rm -f "$TMP/timedatectl"
draai bugos-tijd klok "morgen; rm -rf /"
klopt '[ $code -eq 2 ] && [ ! -f "$TMP/timedatectl" ]' "B-04: bugos-tijd weigert een tijd in een andere vorm"
nep id 'echo 1000'
nep pkexec 'echo "$*" >"'"$TMP"'/pkexec"'
draai bugos-tijd vanzelf aan
klopt 'grep -qx "/usr/bin/bugos-tijd vanzelf aan" "$TMP/pkexec"' "B-04: als gewone gebruiker vraagt bugos-tijd het wachtwoord via pkexec (de eigen polkit-regel)"
nep id 'echo 0'
# B-06: KDE-bestandsvensters toonden de systeemdelen (composefs-wortel 100% vol, /boot, EFI, het btrfs-volume) als
# schijven. bugos-hide-system-drives verbergt precies de volumes onder /, /sysroot, /boot en /boot/efi (udev:
# UDISKS_IGNORE) en de composefs-wortel (x-gvfs-hide in utab), nooit een andere schijf. Met nep-findmnt/lsblk/udevadm.
nep findmnt 'm=""; s=0; while [ $# -gt 0 ]; do case "$1" in -M) m="$2"; shift ;; FSTYPE) s=1 ;; esac; shift; done
case "$m" in
    /) if [ $s = 1 ]; then echo overlay; else echo composefs; fi ;;
    /sysroot) echo /dev/sda3 ;;
    /boot) echo /dev/sda2 ;;
    /boot/efi) echo /dev/sda1 ;;
    *) exit 1 ;;
esac'
nep lsblk 'for a; do d="$a"; done; case "$d" in /dev/sda1) printf "AAAA-1111\n\n" ;; /dev/sda2) printf "boot-uuid\n\n" ;; /dev/sda3) printf "bugos-btrfs\n\n" ;; esac'
nep udevadm 'echo "$*" >>"'"$TMP"'/udevadm"'
cp "$ROOT/system_files/usr/libexec/bugos-hide-system-drives" "$TMP/bugos-hide-system-drives"
export BUGOS_UDEV_REGELS="$TMP/run/udev/90-bugos.rules" BUGOS_UTAB="$TMP/run/mount/utab"
mkdir -p "$TMP/run/mount"
echo "SRC=/dev/sdb1 TARGET=/run/media/test/FOTOS ROOT=/ OPTS=uhelper=udisks2" >"$BUGOS_UTAB"   # iets van udisks zelf
draai bugos-hide-system-drives
draai bugos-hide-system-drives   # twee keer: de regel in utab maar één keer
klopt '[ $code -eq 0 ] && grep -q "ID_FS_UUID}==\"AAAA-1111\", ENV{UDISKS_IGNORE}=\"1\"" "$BUGOS_UDEV_REGELS" && grep -q "boot-uuid" "$BUGOS_UDEV_REGELS" && grep -q "bugos-btrfs" "$BUGOS_UDEV_REGELS"' \
    "B-06: EFI, /boot en het systeemvolume krijgen UDISKS_IGNORE (niet meer als schijf in KDE)"
klopt '[ "$(grep -c UDISKS_IGNORE "$BUGOS_UDEV_REGELS")" -eq 3 ] && ! grep -q "sdb\|FOTOS" "$BUGOS_UDEV_REGELS"' \
    "B-06: alleen de systeemvolumes, nooit een andere schijf (zoals een schijf met foto's)"
klopt '[ "$(grep -cxF "SRC=composefs TARGET=/ ROOT=/ OPTS=x-gvfs-hide" "$BUGOS_UTAB")" -eq 1 ] && grep -q "FOTOS" "$BUGOS_UTAB"' \
    "B-06: de composefs-wortel krijgt x-gvfs-hide (één keer), wat er al in utab stond blijft"
klopt 'grep -q "trigger --action=change --subsystem-match=block --property-match=ID_FS_UUID=boot-uuid" "$TMP/udevadm"' \
    "B-06: udev bekijkt de systeemvolumes opnieuw, zodat udisks (en KDE) het meteen weten"
# Uitvoerbaar: build.sh doet "chmod 0755 /usr/libexec/bugos-*" (één patroon voor alle hulpjes, sinds
# bugos-android-root daar eens vergeten werd); de naam zelf in de chmod-regel mag ook.
klopt 'grep -qx "systemctl enable bugos-hide-system-drives.service" "$ROOT/build_files/build.sh" && grep -qE "^chmod 0755 .*/usr/libexec/bugos-(\*|hide-system-drives)" "$ROOT/build_files/build.sh"' \
    "B-06: de dienst staat aan en het script is uitvoerbaar in het beeld"
unset BUGOS_UDEV_REGELS BUGOS_UTAB

# D-09: build.sh werkt geen pakketten van de basis bij. 'kwrite' in packages.txt haalde KWrite 26.08.3 binnen bovenop
# kf6-kconfig 6.31 van de basis, en dan ging geen enkel .txt-bestand meer open. We knippen het installeerstuk uit
# build.sh en draaien het met een nep-rpm (de 'basis' heeft kwrite en git) en een nep-dnf5 die zijn opdracht opschrijft.
# Verwacht: dnf5 krijgt alleen de nieuwe pakketten, nooit kwrite of git.
mkdir -p "$TMP/ctx"
printf '# uitleg\nkwrite\nwine\n\ngit\nkio-fuse\n' >"$TMP/ctx/packages.txt"
nep rpm 'case "$2" in kwrite|git) exit 0 ;; *) exit 1 ;; esac'
# repoquery (the stable Wine, see below) answers from $TMP/wine-stabiel and is not an install: not in the log.
nep dnf5 "if [ \"\$1\" = repoquery ]; then case \"\$*\" in *wine-core*) cat '$TMP/wine-stabiel' ;; *) echo 10.4.1-2.fc44 ;; esac; else echo \"\$@\" >>'$TMP/dnf5-log'; fi"
: >"$TMP/dnf5-log"; : >"$TMP/wine-stabiel"
{
    sed -n '/^mapfile -t ALLE_PAKKETTEN/,/^    dnf5 install -y --skip-unavailable/p' "$ROOT/build_files/build.sh"
    echo fi
} | sed "s|/ctx/packages.txt|$TMP/ctx/packages.txt|; s|/usr/share/bugos/wine-release|$TMP/wine-release|" >"$TMP/installeer.sh"
PATH="$TMP/bin:$PATH" bash "$TMP/installeer.sh" >/dev/null 2>&1
klopt '[ "$(cat "$TMP/dnf5-log")" = "install -y --skip-unavailable wine kio-fuse" ]' \
    "D-09: build.sh installeert alleen wat de basis nog niet heeft, en werkt KWrite van de basis niet bij ($(cat "$TMP/dnf5-log"))"
# Heeft de basis alles al, dan roept build.sh dnf5 helemaal niet aan (dnf5 install zonder pakketten is een fout).
nep rpm 'exit 0'
: >"$TMP/dnf5-log"
PATH="$TMP/bin:$PATH" bash "$TMP/installeer.sh" >/dev/null 2>&1
klopt '[ ! -s "$TMP/dnf5-log" ]' "D-09: zit alles al in de basis, dan installeert build.sh niets"
# The stable Wine: with one in Fedora's release repo, build.sh installs exactly that version (not the newest
# development snapshot from updates, which hung MobaXterm on 11.22) and notes it for tools/test_image.sh.
nep rpm 'case "$2" in kwrite|git) exit 0 ;; *) exit 1 ;; esac'
echo 11.0-3.fc44 >"$TMP/wine-stabiel"
: >"$TMP/dnf5-log"
PATH="$TMP/bin:$PATH" bash "$TMP/installeer.sh" >/dev/null 2>&1
klopt '[ "$(cat "$TMP/dnf5-log")" = "install -y --skip-unavailable wine-11.0-3.fc44 kio-fuse" ] && [ "$(cat "$TMP/wine-release")" = "stable 11.0-3.fc44" ]' \
    "D-05: build.sh installs the stable Wine from the release repo ($(cat "$TMP/dnf5-log"))"
# D-09, de echte oorzaak: de basis bracht KWrite 26.08.3 mee bovenop KDE Frameworks 6.31. build.sh ziet met
# LD_BIND_NOW=1 kwrite --version dat de editor niet start en werkt dan alle frameworks (alleen kf6 met versie 6.x,
# niet kf6-kirigami-addons met een eigen nummering) samen bij. Nep-kwrite start pas na die update.
sed -n '/^editor_start() {/,/^fi$/p' "$ROOT/build_files/build.sh" >"$TMP/editor.sh"
nep rpm "printf 'kf6-kconfig 6.31.0\nkf6-kirigami-addons 1.15.0\nkf6-ktexteditor 6.31.0\nkf6-kconfig 6.31.0\n'"
nep dnf5 "echo \"\$@\" >>'$TMP/dnf5-log'; : >'$TMP/kf6-bij'"
nep kwrite "[ \"\$LD_BIND_NOW\" = 1 ] && [ -e '$TMP/kf6-bij' ]"
nep kate 'exit 0'
: >"$TMP/dnf5-log"; rm -f "$TMP/kf6-bij"
PATH="$TMP/bin:$PATH" bash -e "$TMP/editor.sh" >/dev/null 2>&1
code=$?
klopt '[ "$code" -eq 0 ] && [ "$(cat "$TMP/dnf5-log")" = "upgrade -y kf6-kconfig kf6-ktexteditor" ]' \
    "D-09: start de teksteditor niet, dan werkt build.sh alle KDE Frameworks samen bij ($(cat "$TMP/dnf5-log"))"
# Start hij wel, dan blijft de basis precies de basis (geen dnf5).
: >"$TMP/dnf5-log"
PATH="$TMP/bin:$PATH" bash -e "$TMP/editor.sh" >/dev/null 2>&1
klopt '[ ! -s "$TMP/dnf5-log" ]' "D-09: start de teksteditor gewoon, dan werkt build.sh niets bij"
# Helpt de update niet, dan stopt de bouw (exit 1) in plaats van een beeld zonder werkende editor.
nep kwrite 'exit 127'
PATH="$TMP/bin:$PATH" bash -e "$TMP/editor.sh" >/dev/null 2>&1
code=$?
klopt '[ "$code" -ne 0 ]' "D-09: start de teksteditor ook na de update niet, dan stopt de bouw"
rm -f "$TMP/bin/rpm" "$TMP/bin/dnf5" "$TMP/bin/kwrite" "$TMP/bin/kate" "$TMP/kf6-bij"

# Standaard-Engels, maar internationaal (eigenaar 2026-11-16: "default taal Engels internationaal, pas als je de
# taal weet aanpassen"). Fedora schrijft LANG=en_US als je bij het installeren 'English' laat staan; buiten de VS
# maakt bugos-taal-standaard daar dag/maand, 24 uur en A4 van (voor iedereen, via /etc/xdg/plasma-localerc).
TS="$ROOT/system_files/usr/libexec/bugos-taal-standaard"
ZI="$TMP/zoneinfo"; mkdir -p "$ZI"
printf 'NL	+5222+00454	Europe/Amsterdam
US	+404251-0740023	America/New_York
' >"$ZI/zone.tab"
taal_geval() {  # taal_geval <naam> <LANG of leeg> <zone of leeg>: een nep-/etc, en draai het script
    local e="$TMP/etc-$1"
    rm -rf "$e"; mkdir -p "$e"
    [ -n "$2" ] && echo "LANG=\"$2\"" >"$e/locale.conf"
    [ -n "$3" ] && ln -s "../usr/share/zoneinfo/$3" "$e/localtime"
    BUGOS_ETC="$e" BUGOS_ZONEINFO="$ZI" bash "$TS" >/dev/null 2>&1
    echo "$e/xdg/plasma-localerc"
}
f="$(taal_geval nl-zone en_US.UTF-8 Europe/Amsterdam)"
klopt 'grep -qx "LC_TIME=en_IE.UTF-8" "$f" && grep -qx "LC_PAPER=en_IE.UTF-8" "$f" && ! grep -q LC_MONETARY "$f"'     "Taal: Engels (VS) in Amsterdam wordt internationaal Engels (dag/maand, 24 uur, A4); geld blijft van het land"
f="$(taal_geval vs en_US.UTF-8 America/New_York)"
klopt '[ ! -e "$f" ]' "Taal: Engels (VS) in New York blijft Amerikaans"
f="$(taal_geval nl nl_NL.UTF-8 Europe/Amsterdam)"
klopt '[ ! -e "$f" ]' "Taal: koos je bij het installeren Nederlands (of een andere taal), dan blijft alles af"
f="$(taal_geval geen-zone "" "")"
klopt 'grep -qx "LC_TIME=en_IE.UTF-8" "$f"' "Taal: geen taal en geen tijdzone: internationaal Engels"
e="$TMP/etc-al"; rm -rf "$e"; mkdir -p "$e/xdg"; echo "LANG=en_US.UTF-8" >"$e/locale.conf"; echo eigen >"$e/xdg/plasma-localerc"
BUGOS_ETC="$e" BUGOS_ZONEINFO="$ZI" bash "$TS" >/dev/null 2>&1
klopt '[ "$(cat "$e/xdg/plasma-localerc")" = eigen ]' "Taal: een bestaande /etc/xdg/plasma-localerc wordt nooit overschreven"
klopt 'grep -qx "systemctl enable bugos-taal-standaard.service" "$ROOT/build_files/build.sh" && grep -qE "^chmod 0755 .*/usr/libexec/bugos-(\*|taal-standaard)" "$ROOT/build_files/build.sh" && sd_goed "$SD/system/bugos-taal-standaard.service" && grep -q "^Before=display-manager.service" "$SD/system/bugos-taal-standaard.service"'     "Taal: de dienst staat aan, is uitvoerbaar en draait vóór het inlogscherm"
if command -v shellcheck >/dev/null 2>&1; then
    klopt 'shellcheck "$TS"' "Taal: shellcheck vindt niets in bugos-taal-standaard"
fi

# Firefox en Steam werden Flatpaks: hun oude map moet mee (anders lege Firefox en alle spellen opnieuw downloaden).
VA="$ROOT/system_files/usr/bin/bugos-verhuis-apps"
VH="$TMP/verhuis-thuis"; rm -rf "$VH"
mkdir -p "$VH/.mozilla/firefox/abc.default" "$VH/.local/share/Steam/steamapps"
echo bladwijzers >"$VH/.mozilla/firefox/abc.default/places.sqlite"
echo spel >"$VH/.local/share/Steam/steamapps/spel.acf"
mkdir -p "$VH/.var/app/com.valvesoftware.Steam/.local/share/Steam"   # leeg, zoals Flatpak hem soms al maakt
HOME="$VH" XDG_DATA_HOME="$VH/.local/share" BUGOS_GEEN_FLATPAKCHECK=1 PATH="$TMP/geen-pgrep:/usr/bin:/bin" bash "$VA" >/dev/null 2>&1
klopt '[ "$(cat "$VH/.var/app/org.mozilla.firefox/.mozilla/firefox/abc.default/places.sqlite")" = bladwijzers ] && [ -L "$VH/.mozilla/firefox" ]'     "Verhuizen: het Firefox-profiel staat bij de losse Firefox, met een verwijzing op de oude plek"
klopt '[ "$(cat "$VH/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/spel.acf")" = spel ] && [ -L "$VH/.local/share/Steam" ]'     "Verhuizen: Steam met je spellen staat bij de losse Steam (een lege map van Flatpak telt niet als 'al iets')"
VH2="$TMP/verhuis-thuis2"; rm -rf "$VH2"
mkdir -p "$VH2/.mozilla/firefox/oud.default" "$VH2/.var/app/org.mozilla.firefox/.mozilla/firefox/nieuw.default"
HOME="$VH2" XDG_DATA_HOME="$VH2/.local/share" BUGOS_GEEN_FLATPAKCHECK=1 bash "$VA" >/dev/null 2>&1
klopt '[ -d "$VH2/.mozilla/firefox/oud.default" ] && [ ! -L "$VH2/.mozilla/firefox" ] && [ -d "$VH2/.var/app/org.mozilla.firefox/.mozilla/firefox/nieuw.default" ]'     "Verhuizen: had de losse Firefox al een eigen profiel, dan blijft alles staan (nooit samenvoegen of overschrijven)"
HOME="$VH" XDG_DATA_HOME="$VH/.local/share" BUGOS_GEEN_FLATPAKCHECK=1 bash "$VA" >/dev/null 2>&1
klopt '[ -L "$VH/.mozilla/firefox" ] && [ -e "$VH/.local/share/bugos/verhuisd-org.mozilla.firefox" ]' "Verhuizen: een tweede keer doet niets"
klopt 'grep -qx "Exec=/usr/bin/bugos-verhuis-apps" "$ROOT/system_files/etc/xdg/autostart/bugos-verhuis-apps.desktop"'     "Verhuizen: draait bij het inloggen"
if command -v shellcheck >/dev/null 2>&1; then
    klopt 'shellcheck "$VA"' "Verhuizen: shellcheck vindt niets in bugos-verhuis-apps"
fi

# Browser kiezen in Welkom (bugos-browser, 2026-11-24): installeren, standaard maken, en zonder internet later.
kopie bugos-browser
: >"$TMP/fp-geinstalleerd"
: >"$TMP/fp-faal"
: >"$TMP/flatpak-log"
: >"$TMP/xdg-log"
nep xdg-settings 'echo "xdg-settings $*" >>"'"$TMP"'/xdg-log"'
nep xdg-mime 'echo "xdg-mime $*" >>"'"$TMP"'/xdg-log"'
nep kwriteconfig6 'echo "kwriteconfig6 $*" >>"'"$TMP"'/xdg-log"'
nep bugos-panel 'echo "bugos-panel $*" >>"'"$TMP"'/xdg-log"'
nep bugos-flatpak-style 'exit 0'
nep flatpak 'echo "$*" >>"'"$TMP"'/flatpak-log"
laatste="${*: -1}"
case "$1" in
    info) grep -qxF -- "$laatste" "'"$TMP"'/fp-geinstalleerd" ;;
    install) echo "$laatste" >>"'"$TMP"'/fp-geinstalleerd" ;;
    *) exit 0 ;;
esac'
nep nm-online 'exit 0'
nep nmcli 'echo full'
draai bugos-browser kies "com.google.Chrome; rm -rf ~"
klopt '[ "$code" -eq 2 ] && ! grep -q "^install" "$TMP/flatpak-log"' "Browser: alleen een browser uit de lijst gaat naar flatpak"
draai bugos-browser kies com.google.Chrome
klopt '[ "$code" -eq 0 ] && grep -qx "install --user -y flathub com.google.Chrome" "$TMP/flatpak-log" && grep -q "xdg-settings set default-web-browser com.google.Chrome.desktop" "$TMP/xdg-log" && grep -q "xdg-mime default com.google.Chrome.desktop x-scheme-handler/https" "$TMP/xdg-log"' \
    "Browser: Chrome gekozen: geïnstalleerd en de standaardbrowser"
klopt 'grep -q "bugos-panel taakbalk vastmaken com.google.Chrome.desktop" "$TMP/xdg-log" && grep -q "bugos-panel taakbalk losmaken org.mozilla.firefox.desktop" "$TMP/xdg-log"' \
    "Browser: Chrome op de taakbalk in plaats van Firefox"
draai bugos-browser status
klopt 'grep -qx com.google.Chrome "$TMP/uit" && [ ! -e "$TMP/thuis/.config/bugos/browser.open" ]' "Browser: de keuze is onthouden, er staat niets meer open"
# Is a browser on its way right now? For a link that is opened meanwhile (bugos-open-link, B428).
_coming=""
for _state in done waiting busy; do
    if [ "$_state" = done ]; then rm -f "$TMP/thuis/.config/bugos/browser.open"; else touch "$TMP/thuis/.config/bugos/browser.open"; fi
    if [ "$_state" = busy ]; then
        flock "$TMP/thuis/.config/bugos/.browser.slot" sleep 20 &
        _keeps=$!
        sleep 0.5
    fi
    draai bugos-browser installing
    _coming="$_coming$_state=$(cat "$TMP/uit");"
done
pkill -P "$_keeps" 2>/dev/null; wait "$_keeps" 2>/dev/null
rm -f "$TMP/thuis/.config/bugos/browser.open"
klopt '[ "$_coming" = "done=;waiting=;busy=Google Chrome;" ]' "Browser: says which browser is being installed right now ($_coming)"
# Too little free space: say that the computer is full (B038).
nep notify-send 'echo "$*" >>"'"$TMP"'/browser-says"'
FAKE_FLATPAK="$(cat "$TMP/bin/flatpak")"
nep flatpak 'case "$1" in info) exit 1;; install) echo "error: Writing content object: min-free-space-size 500MB would be exceeded, at least 4.1 kB requested" >&2; exit 1;; esac; exit 0'
rm -f "$TMP/browser-says"
draai bugos-browser kies com.brave.Browser
klopt '[ "$code" -ne 0 ] && grep -qi "your computer is full\|je computer is vol" "$TMP/browser-says"' \
    "Browser: too little free space -> 'your computer is full' ($(tail -n 1 "$TMP/browser-says" 2>/dev/null))"
nep notify-send 'exit 0'
printf '%s\n' "$FAKE_FLATPAK" >"$TMP/bin/flatpak"
rm -f "$TMP/thuis/.config/bugos/browser.open"
# Zonder internet: onthouden, en bij het volgende inloggen (bugos-browser later) alsnog.
nep nmcli 'echo none'
: >"$TMP/flatpak-log"
draai bugos-browser kies com.brave.Browser
klopt '[ "$code" -ne 0 ] && ! grep -q "^install" "$TMP/flatpak-log" && [ -e "$TMP/thuis/.config/bugos/browser.open" ]' \
    "Browser: geen internet: niets installeren, de keuze blijft open staan"
draai bugos-browser later
klopt '! grep -q "^install" "$TMP/flatpak-log" && [ -e "$TMP/thuis/.config/bugos/browser.open" ]' "Browser: bij inloggen nog steeds geen internet: later"
nep nmcli 'echo full'
draai bugos-browser later
klopt 'grep -qx "install --user -y flathub com.brave.Browser" "$TMP/flatpak-log" && [ ! -e "$TMP/thuis/.config/bugos/browser.open" ]' \
    "Browser: bij inloggen met internet komt de gekozen browser alsnog"
: >"$TMP/flatpak-log"
draai bugos-browser later
klopt '! grep -q "^install" "$TMP/flatpak-log"' "Browser: daarna doet inloggen niets meer"
klopt 'grep -qx "Exec=/usr/bin/bugos-browser later" "$ROOT/system_files/etc/xdg/autostart/bugos-browser.desktop"' "Browser: draait bij het inloggen"
# A Firefox pin from an older layout that was never installed: unpinned once at sign-in, not again after that.
klopt '[ "$(grep -c "bugos-panel taakbalk losmaken org.mozilla.firefox.desktop" "$TMP/xdg-log")" -ge 2 ] && [ -e "$TMP/thuis/.config/bugos/browser-pin-1" ]' \
    "Browser: an old Firefox pin that was never installed is unpinned at sign-in"
: >"$TMP/xdg-log"
draai bugos-browser later
klopt '! grep -q "losmaken" "$TMP/xdg-log"' "Browser: unpinning the old Firefox pin happens only once"
# Firefox picked: pinned once it is installed (the default layout pins no browser).
draai bugos-browser kies org.mozilla.firefox
klopt '[ "$code" -eq 0 ] && grep -q "bugos-panel taakbalk vastmaken org.mozilla.firefox.desktop" "$TMP/xdg-log" && ! grep -q "losmaken" "$TMP/xdg-log"' \
    "Browser: Firefox picked: pinned when installed, not unpinned"
klopt '! grep -q "org.mozilla.firefox" "$ROOT/system_files/usr/share/plasma/look-and-feel/org.bugos.desktop/contents/layouts/org.kde.plasma.desktop-layout.js"' \
    "Browser: the default taskbar pins no browser before one is installed"
# Connectivity checks off (Settings > Privacy and security): NetworkManager says 'unknown'. Without a default route
# that is offline (later); with one the browser comes at once.
nep nmcli 'echo unknown'
export BUGOS_PROC_NET="$TMP/net-geen"
: >"$TMP/flatpak-log"
draai bugos-browser kies com.microsoft.Edge
klopt '[ "$code" -ne 0 ] && ! grep -q "^install" "$TMP/flatpak-log" && [ -e "$TMP/thuis/.config/bugos/browser.open" ]' \
    "Browser: 'unknown' without a default route: not online, the choice stays open"
export BUGOS_PROC_NET="$TMP/net-route"
draai bugos-browser later
klopt 'grep -qx "install --user -y flathub com.microsoft.Edge" "$TMP/flatpak-log" && [ ! -e "$TMP/thuis/.config/bugos/browser.open" ]' \
    "Browser: connectivity check off ('unknown') with a default route: the browser comes at sign-in"
unset BUGOS_PROC_NET
nep nmcli 'echo full'
if command -v shellcheck >/dev/null 2>&1; then
    klopt 'shellcheck -x "$BIN/bugos-browser"' "Browser: shellcheck vindt niets in bugos-browser"
fi

# Het inlogscherm (bugos-inlogscherm): het BugOS-inlogscherm (SDDM) is de standaard, Plasma Login de reserve.
kopie bugos-inlogscherm
IS="$TMP/inlog"
mkdir -p "$IS/systemd" "$IS/thema" "$IS/plasmalogin.conf.d" "$IS/sddm.conf.d" "$IS/etc-bugos" "$IS/sddm-var"
touch "$IS/thema/Main.qml" "$IS/plasmalogin.service"
sed -i -e "s|/etc/plasmalogin.conf.d|$IS/plasmalogin.conf.d|g" -e "s|/etc/sddm.conf.d|$IS/sddm.conf.d|g" "$TMP/bugos-inlogscherm"
# Een nep-systemctl die display-manager.service echt omzet (zoals Alias= in de diensten), en alles opschrijft.
nep systemctl 'echo "$*" >>"'"$IS"'/log"
case "$1" in
    cat) [ -e "'"$IS"'/geen-$2" ] && exit 1; exit 0 ;;
    enable) [ "$2" = --force ] && shift; [ -e "'"$IS"'/kapot-$2" ] && exit 1
            ln -sfn "/usr/lib/systemd/system/$2" "'"$IS"'/systemd/display-manager.service" ;;
    disable) case "$(readlink "'"$IS"'/systemd/display-manager.service")" in */"$2") rm -f "'"$IS"'/systemd/display-manager.service" ;; esac ;;
esac
exit 0'
ln -sfn /usr/lib/systemd/system/sddm.service "$IS/systemd/display-manager.service"
inlog() {
    BUGOS_SYSTEMD_MAP="$IS/systemd" BUGOS_SDDM_THEMA="$IS/thema" BUGOS_PLASMA_DIENST="$IS/plasmalogin.service" \
        BUGOS_INLOG_KEUZE="$IS/etc-bugos/inlogscherm" BUGOS_INLOG_TELLER="$IS/sddm-var/bugos-starts" \
        BUGOS_SDDM_STAAT="$IS/sddm-var/state.conf" BUGOS_INLOG_OUDE_PROEF="$IS/oude-proef" draai bugos-inlogscherm "$@"
}
inlog status
klopt 'grep -qx sddm "$TMP/uit"' "inlogscherm: de standaard is het BugOS-inlogscherm (SDDM)"
printf '[Autologin]\nUser=bugie\nSession=plasma\n' >"$IS/plasmalogin.conf.d/50-bugos-login.conf"
inlog controle
klopt '[ "$code" -eq 0 ] && cmp -s "$IS/plasmalogin.conf.d/50-bugos-login.conf" "$IS/sddm.conf.d/50-bugos-login.conf"' \
    "inlogscherm: automatisch inloggen van vóór SDDM gaat vanzelf mee (anders stopt het na de update)"
rm -f "$IS/plasmalogin.conf.d/50-bugos-login.conf" "$IS/sddm.conf.d/50-bugos-login.conf" "$IS/sddm-var/bugos-starts"

# Vangnet 2: start SDDM drie keer zonder dat iemand inlogt, dan zegt 'controle' nee (dan zet OnFailure Plasma Login terug).
reeks=""
for _ in 1 2 3; do inlog controle; reeks+="$code"; done
inlog controle
klopt '[ "'"$reeks"'" = 000 ] && [ "$code" -eq 1 ] && grep -q "zonder dat iemand inlogde" "$TMP/uit"' \
    "inlogscherm: SDDM start drie keer zonder dat iemand inlogt, de vierde keer niet (terug naar Plasma Login)"
PAM_TYPE=open_session inlog gelukt
inlog controle
klopt '[ "$code" -eq 0 ] && grep -qx 1 "$IS/sddm-var/bugos-starts"' "inlogscherm: inloggen (PAM) zet de teller weer op nul"
PAM_TYPE=close_session inlog gelukt
klopt '[ "$code" -eq 0 ] && [ -e "$IS/sddm-var/bugos-starts" ]' "inlogscherm: uitloggen telt niet als inloggen"
inlog controle; inlog controle
touch -d '+1 minute' "$IS/sddm-var/state.conf"
inlog controle
klopt '[ "$code" -eq 0 ] && grep -qx 1 "$IS/sddm-var/bugos-starts"' \
    "inlogscherm: ook als SDDM zijn state.conf bijwerkt (de laatste gebruiker), telt dat als inloggen"
echo 'rommel' >"$IS/sddm-var/bugos-starts"
inlog controle
klopt '[ "$code" -eq 0 ] && grep -qx 1 "$IS/sddm-var/bugos-starts"' "inlogscherm: een kapotte teller begint gewoon opnieuw"
# The counter is in SDDM's own folder, which the sddm account owns: root never writes through a link it planted there
# (a counter that is a link to /etc/shadow), and a FIFO there does not stop SDDM from starting.
echo "root:secret" >"$IS/shadow"
rm -f "$IS/sddm-var/bugos-starts"; ln -s "$IS/shadow" "$IS/sddm-var/bugos-starts"
inlog controle
klopt '[ "$code" -eq 0 ] && grep -qx "root:secret" "$IS/shadow" && [ ! -L "$IS/sddm-var/bugos-starts" ] && grep -qx 1 "$IS/sddm-var/bugos-starts"' \
    "login screen: a counter that is a link (planted by the sddm account) is replaced, never written through"
rm -f "$IS/sddm-var/bugos-starts"; mkfifo "$IS/sddm-var/bugos-starts"
BUGOS_SYSTEMD_MAP="$IS/systemd" BUGOS_PLASMA_DIENST="$IS/plasmalogin.service" BUGOS_INLOG_KEUZE="$IS/etc-bugos/inlogscherm" \
    BUGOS_INLOG_TELLER="$IS/sddm-var/bugos-starts" BUGOS_SDDM_STAAT="$IS/sddm-var/state.conf" \
    timeout 10 bash "$TMP/bugos-inlogscherm" controle >/dev/null 2>&1
code=$?
klopt '[ "$code" -eq 0 ] && [ -f "$IS/sddm-var/bugos-starts" ] && [ ! -p "$IS/sddm-var/bugos-starts" ]' \
    "login screen: a counter that is a FIFO does not hang SDDM's start ($code); it becomes a plain file"
rm -f "$IS/sddm-var/bugos-starts"; echo 1 >"$IS/sddm-var/bugos-starts"
echo 3 >"$IS/sddm-var/bugos-starts"; rm -f "$IS/sddm-var/state.conf"
rm -f "$IS/plasmalogin.service"
inlog controle
klopt '[ "$code" -eq 0 ]' "inlogscherm: zonder Plasma Login als reserve start SDDM altijd (nooit zonder inlogscherm)"
touch "$IS/plasmalogin.service"
rm -f "$IS/sddm-var/bugos-starts"

# Zelf kiezen; vangnet 3: de keuze blijft, ook als een update SDDM weer aanzet.
printf '[Autologin]\nUser=bugie\nSession=plasma\n' >"$IS/plasmalogin.conf.d/50-bugos-login.conf"
touch "$IS/oude-proef"
inlog plasma
klopt '[ "$code" -eq 0 ] && [ "$(readlink "$IS/systemd/display-manager.service")" = /usr/lib/systemd/system/plasmalogin.service ] && grep -qx plasma "$IS/etc-bugos/inlogscherm" && [ ! -e "$IS/oude-proef" ]' \
    "inlogscherm: 'plasma' zet het oude inlogscherm aan en onthoudt dat"
ln -sfn /usr/lib/systemd/system/sddm.service "$IS/systemd/display-manager.service"   # een update zet SDDM weer aan
inlog controle
klopt '[ "$code" -eq 1 ] && grep -q "oude inlogscherm" "$TMP/uit"' \
    "inlogscherm: na een update die SDDM weer aanzet, blijft je keuze (SDDM start niet, het vangnet zet Plasma Login terug)"
inlog sddm
klopt '[ "$code" -eq 0 ] && [ "$(readlink "$IS/systemd/display-manager.service")" = /usr/lib/systemd/system/sddm.service ] && [ ! -e "$IS/etc-bugos/inlogscherm" ]' \
    "inlogscherm: 'sddm' zet het BugOS-inlogscherm weer aan en vergeet de keuze"
klopt 'cmp -s "$IS/plasmalogin.conf.d/50-bugos-login.conf" "$IS/sddm.conf.d/50-bugos-login.conf"' \
    "inlogscherm: automatisch inloggen gaat mee naar SDDM"
inlog controle
klopt '[ "$code" -eq 0 ]' "inlogscherm: daarna start SDDM weer"

# Vangnet 1: SDDM start niet, dan meteen Plasma Login (en dat blijft zo).
: >"$IS/log"
inlog plasma --nu
klopt 'grep -qx "start plasmalogin.service" "$IS/log" && grep -qx "reset-failed sddm.service" "$IS/log" && grep -qx plasma "$IS/etc-bugos/inlogscherm"' \
    "inlogscherm: het vangnet (SDDM start niet) start meteen Plasma Login en onthoudt dat"
touch "$IS/kapot-sddm.service"
inlog sddm
klopt '[ "$code" -ne 0 ] && [ "$(readlink "$IS/systemd/display-manager.service")" = /usr/lib/systemd/system/plasmalogin.service ]' \
    "inlogscherm: lukt SDDM aanzetten niet, dan blijft Plasma Login (nooit zonder inlogscherm)"
rm -f "$IS/kapot-sddm.service"
touch "$IS/geen-sddm.service"
inlog sddm
klopt '[ "$code" -eq 3 ] && grep -qx plasma <(BUGOS_SYSTEMD_MAP="$IS/systemd" bash "$TMP/bugos-inlogscherm" status)' \
    "inlogscherm: zonder SDDM op de computer gebeurt er niets"
rm -f "$IS/geen-sddm.service" "$IS/thema/Main.qml"
inlog sddm
klopt '[ "$code" -eq 3 ]' "inlogscherm: zonder het BugOS-thema niet naar SDDM"
nep systemctl 'exit 0'
klopt 'grep -q "systemctl enable --force sddm.service" "$ROOT/build_files/build.sh" && grep -q "systemctl disable plasmalogin.service" "$ROOT/build_files/build.sh" && grep -qx sddm "$ROOT/build_files/packages.txt"' \
    "inlogscherm: de bouw zet het BugOS-inlogscherm aan, Plasma Login blijft als reserve"
klopt 'grep -qx "ExecStartPre=/usr/bin/bugos-inlogscherm controle" "$ROOT/system_files/usr/lib/systemd/system/sddm.service.d/50-bugos-vangnet.conf" && grep -qx "OnFailure=bugos-inlogscherm-terug.service" "$ROOT/system_files/usr/lib/systemd/system/sddm.service.d/50-bugos-vangnet.conf"' \
    "inlogscherm: de vangnetten zitten aan SDDM vast (controle vooraf, OnFailure)"
klopt 'grep -q "pam_exec.so quiet /usr/bin/bugos-inlogscherm gelukt" "$ROOT/build_files/style.sh"' \
    "inlogscherm: inloggen via SDDM zet de teller op nul (PAM)"
if command -v shellcheck >/dev/null 2>&1; then
    klopt 'shellcheck "$BIN/bugos-inlogscherm"' "inlogscherm: shellcheck vindt niets"
fi

# Fase 4: het nieuwe bureaublad is de standaard (bugos-schil), met 'BugOS klassiek' en een vangnet.
kopie bugos-schil
SCH="$TMP/schil"
mkdir -p "$SCH/bin" "$SCH/rt"
printf '#!/bin/sh\necho bugos-shell\n' >"$SCH/bin/bugos-shell"
printf '#!/bin/sh\necho plasmashell "$@"\n' >"$SCH/bin/plasmashell"
chmod +x "$SCH/bin/bugos-shell" "$SCH/bin/plasmashell"
schil() { BUGOS_SHELL_BIN="$SCH/bin/bugos-shell" BUGOS_SCHIL_SYSTEEM="$SCH/systeem" draai bugos-schil "$@"; }
rm -f "$TMP/thuis/.config/bugos/schil"
schil kies
klopt 'grep -qx nieuw "$TMP/uit"' "schil: de standaard is het nieuwe bureaublad"
BUGOS_KLASSIEK=1 schil kies
klopt 'grep -qx klassiek "$TMP/uit"' "schil: de sessie 'BugOS klassiek' geeft het klassieke"
schil klassiek
schil kies
klopt 'grep -qx klassiek "$TMP/uit" && grep -qx klassiek "$TMP/thuis/.config/bugos/schil"' "schil: jouw keuze klassiek telt"
schil bureaublad status
klopt 'grep -qx uit "$TMP/uit"' "schil: de schakelaar in Instellingen staat dan uit"
schil bureaublad aan
schil kies
klopt 'grep -qx nieuw "$TMP/uit"' "schil: de schakelaar aan: weer het nieuwe"
BUGOS_KLASSIEK=1 schil bureaublad status
klopt 'grep -qx aan "$TMP/uit"' "schil: in de klassieke sessie toont de schakelaar toch je voorkeur"
rm -f "$TMP/thuis/.config/bugos/schil"
echo klassiek >"$SCH/systeem"
schil kies
klopt 'grep -qx klassiek "$TMP/uit"' "schil: een beheerder kan klassiek kiezen voor de hele computer"
rm -f "$SCH/systeem"
BUGOS_SHELL_BIN="$SCH/geen" BUGOS_SCHIL_SYSTEEM="$SCH/systeem" draai bugos-schil kies
klopt 'grep -qx klassiek "$TMP/uit"' "schil: zonder bugos-shell altijd klassiek"
schil rm-rf
klopt '[ "$code" -eq 2 ]' "schil: onbekend: code 2"
# Het opstartscript van de sessie (bugos-schil.sh, gelezen door startplasma)
ENV_SH="$ROOT/system_files/etc/xdg/plasma-workspace/env/bugos-schil.sh"
nep bugos-schil "echo \${NEP_KEUZE:-nieuw}"
env_na() { (sed "s|/usr/bin/bugos-schil|$TMP/bin/bugos-schil|" "$ENV_SH" >"$SCH/env.sh"; XDG_RUNTIME_DIR="$SCH/rt" PATH="$TMP/bin:$PATH" NEP_KEUZE="$1" bash -c '. "$0"; echo "${BUGOS_SCHIL:-}|${PLASMA_DEFAULT_SHELL:-}"' "$SCH/env.sh"); }
klopt '[ "$(env_na nieuw)" = "1|org.bugos.schil" ]' "sessie: nieuw zet BUGOS_SCHIL en het BugOS-vergrendelscherm"
klopt '[ "$(BUGOS_SCHIL=1 PLASMA_DEFAULT_SHELL=x env_na klassiek)" = "|" ]' "sessie: klassiek haalt ze weg"
# Het vangnet (bugos-schil-of-plasma): drie keer starten binnen anderhalve minuut, dan klassiek voor deze sessie.
WRAP="$ROOT/system_files/usr/libexec/bugos-schil-of-plasma"
start_schil() { BUGOS_SCHIL="${1:-1}" XDG_RUNTIME_DIR="$SCH/rt" BUGOS_SHELL_BIN="$SCH/bin/bugos-shell" BUGOS_PLASMA_BIN="$SCH/bin/plasmashell" \
    PATH="$TMP/bin:$PATH" bash "$WRAP" 2>/dev/null; }
rm -f "$SCH/rt/"*
klopt '[ "$(start_schil)" = bugos-shell ] && [ "$(start_schil)" = bugos-shell ] && [ "$(start_schil)" = bugos-shell ]' \
    "vangnet: de eerste drie keer start de nieuwe schil"
klopt '[ "$(start_schil)" = "plasmashell --no-respawn" ] && [ -e "$SCH/rt/bugos-schil-noodstand" ]' \
    "vangnet: loopt hij steeds vast, dan het klassieke bureaublad voor deze sessie"
klopt '[ "$(start_schil)" = "plasmashell --no-respawn" ]' "vangnet: en dat blijft zo tot je opnieuw inlogt"
# B353: "BugOS tries again the next time you sign in", but not when you did that at once. The mark is in the runtime folder, and
# that stays for ten seconds after you sign out, or longer while something of yours still runs. The password window says and
# does the same (bugos-wachtwoord-of-kde).
touch "$SCH/rt/bugos-wachtwoord-starts" "$SCH/rt/bugos-wachtwoord-noodstand" "$SCH/rt/bugos-shell.lock"
env_na nieuw >/dev/null
klopt '[ "$(ls "$SCH/rt")" = bugos-shell.lock ] && [ "$(start_schil)" = bugos-shell ]' \
    "safety net: signing in again tries BugOS again, also within ten seconds ($(find "$SCH/rt" -type f -printf '%f '))"
rm -f "$TMP/bin/bugos-schil"
rm -f "$SCH/rt/"*
printf '%s\n' 1 2 3 >"$SCH/rt/bugos-schil-starts"
klopt '[ "$(start_schil)" = bugos-shell ]' "vangnet: oude starts (lang geleden) tellen niet"
# B336: the classic desktop never came. KDE's unit allows three starts in 60 seconds (StartLimitBurst=3), so systemd gave up
# before the fourth start, the one that brings it. And a shell that hangs at the start is stopped after 40 seconds each time
# (TimeoutSec): never three starts within the 90 seconds that were counted. tools/test_image.sh compares with KDE's own unit.
rm -f "$SCH/rt/"*
printf '%s\n' $(($(date +%s) - 123)) $(($(date +%s) - 82)) $(($(date +%s) - 41)) >"$SCH/rt/bugos-schil-starts"
klopt '[ "$(start_schil)" = "plasmashell --no-respawn" ]' "safety net: also for a shell that hangs at every start (stopped after 40 seconds each time)"
DROPIN="$ROOT/system_files/usr/lib/systemd/user/plasma-plasmashell.service.d/50-bugos-schil.conf"
limit() { sed -n "s/^$1=\([0-9]*\)$/\1/p" "$2" | tail -n 1; }
klopt '[ "$(limit StartLimitBurst "$DROPIN")" -gt $(($(limit GRENS "$WRAP") + 1)) ] && [ "$(limit StartLimitIntervalSec "$DROPIN")" -ge "$(limit VENSTER "$WRAP")" ]' \
    "safety net: systemd allows more starts than it takes to get the classic desktop"
klopt '[ "$(start_schil 0)" = "plasmashell --no-respawn" ]' "klassiek: plasmashell, zoals altijd"
# B022: the notification about it was always in Dutch, also for someone with an English desktop.
sed "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" "$WRAP" >"$SCH/wrap.sh"
mkdir -p "$SCH/note"
printf '#!/usr/bin/bash\nexit 0\n' >"$SCH/note/sleep"
# shellcheck disable=SC2016  # expanded by the fake itself
printf '#!/usr/bin/bash\nprintf "%%s\\n" "$@" >"$NOTE.new" && mv "$NOTE.new" "$NOTE"\n' >"$SCH/note/notify-send"
chmod +x "$SCH/note/sleep" "$SCH/note/notify-send"
crash_note() {   # LANGUAGE [SCRIPT]: what the notification says once the shell has crashed three times
    rm -f "$SCH/rt/"* "$SCH/note.txt"
    printf '%s\n' "$(date +%s)" "$(date +%s)" "$(date +%s)" >"$SCH/rt/bugos-schil-starts"
    env -u LC_ALL -u LC_MESSAGES LANG=en_US.UTF-8 LANGUAGE="$1" NOTE="$SCH/note.txt" BUGOS_SCHIL=1 XDG_RUNTIME_DIR="$SCH/rt" \
        BUGOS_SHELL_BIN="$SCH/bin/bugos-shell" BUGOS_PLASMA_BIN="$SCH/bin/plasmashell" PATH="$SCH/note:$TMP/bin:$PATH" \
        bash "${2:-$SCH/wrap.sh}" >/dev/null 2>&1
    for _ in $(seq 50); do
        [ -f "$SCH/note.txt" ] && break
        sleep 0.1
    done
    cat "$SCH/note.txt" 2>/dev/null
}
NOTE_EN="$(crash_note en_US)"
NOTE_NL="$(crash_note nl)"
klopt 'grep -q "did not start properly" <<<"$NOTE_EN" && grep -q "BugOS classic" <<<"$NOTE_EN" && ! grep -qE "bureaublad|klassiek" <<<"$NOTE_EN"' \
    "crash fallback: the notification is in English on an English desktop ($(tr '\n' ' ' <<<"$NOTE_EN"))"
klopt 'grep -q "startte niet goed" <<<"$NOTE_NL" && grep -q "BugOS klassiek" <<<"$NOTE_NL"' "crash fallback: and in Dutch on a Dutch one"
klopt 'grep -qx -- "--urgency=critical" <<<"$NOTE_EN"' "crash fallback: the notification stays until you close it (it is the only thing that says why you have another desktop)"
sed "s|/usr/share/bugos/lib.sh|$SCH/no-lib.sh|g" "$WRAP" >"$SCH/wrap-no-lib.sh"
klopt 'crash_note nl "$SCH/wrap-no-lib.sh" | grep -q "did not start properly"' \
    "crash fallback: without lib.sh (a broken install) it still says so, in English"
klopt 'grep -qx "Exec=/usr/bin/bugos-sessie klassiek" "$ROOT/system_files/usr/share/wayland-sessions/z-bugos-klassiek.desktop" && grep -q "Name=BugOS" "$ROOT/build_files/style.sh"' \
    "inlogscherm: 'BugOS' (het nieuwe) en 'BugOS klassiek (Plasma)'"
if command -v shellcheck >/dev/null 2>&1; then
    klopt '(cd "$ROOT" && shellcheck -x "$BIN/bugos-schil" "$BIN/bugos-sessie" "$WRAP")' "schil: shellcheck vindt niets"
fi

# 'Check for updates' (Settings): bugos-updates zoek asks rpm-ostree and the update server, without a password.
# VM test 2026-12-12: a new version was out and the Updates page did not say so; the update service did not even start.
kopie_updates
export BUGOS_ZOEK_WACHT=0   # (the wait before the second try)
nep id 'echo 1000'
nep pkexec 'echo "$*" >>"'"$TMP"'/pkexec"; exit 0'
rm -f "$TMP/pkexec"
_ref='"container-image-reference":"ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest","container-image-reference-digest":"sha256:oud"'
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; esac'
nep nmcli 'echo full'
nep skopeo 'echo "$*" >"'"$TMP"'/skopeo-args"; cat "'"$TMP"'/skopeo-uit"'
printf '{"deployments":[{"booted":true,"timestamp":2000,%s}]}' "$_ref" >"$TMP/status.json"
echo "sha256:nieuw 2026.12.121" >"$TMP/skopeo-uit"
draai bugos-updates zoek
klopt '[ $code -eq 0 ] && [ "$(tail -1 "$TMP/uit")" = "nieuw 2026.12.121" ] && [ ! -f "$TMP/pkexec" ] && grep -q "docker://ghcr.io/253ugursahin/bugos:latest" "$TMP/skopeo-args"' \
    "zoek: a newer image on the update server -> 'nieuw <version>', no password"
echo "sha256:oud 2026.12.12" >"$TMP/skopeo-uit"
draai bugos-updates zoek
klopt '[ $code -eq 0 ] && [ "$(tail -1 "$TMP/uit")" = bij ]' "zoek: the same image -> 'bij' (up to date)"
echo "sha256:nieuw " >"$TMP/skopeo-uit"
draai bugos-updates zoek
klopt '[ "$(tail -1 "$TMP/uit")" = "nieuw" ]' "zoek: an image without a version label -> 'nieuw' without a version"
printf '{"deployments":[{"booted":false,"timestamp":3000,"version":"2026.12.121"},{"booted":true,"timestamp":2000,%s}]}' "$_ref" >"$TMP/status.json"
draai bugos-updates zoek
klopt '[ "$(tail -1 "$TMP/uit")" = "klaar 2026.12.121" ]' "zoek: a newer version already downloaded -> 'klaar <version>'"
printf '{"deployments":[{"booted":false,"timestamp":1000},{"booted":true,"timestamp":2000,%s}]}' "$_ref" >"$TMP/status.json"
echo "sha256:oud 2026.12.12" >"$TMP/skopeo-uit"
draai bugos-updates zoek
klopt '[ "$(tail -1 "$TMP/uit")" = bij ]' "zoek: an older version on top (you chose 'go back') is not 'klaar'"
nep rpm-ostree 'echo "error: Loading sysroot: exit status 1" >&2; exit 1'
draai bugos-updates zoek
klopt '[ $code -eq 4 ] && grep -q "^dienst" "$TMP/uit" && grep -q "Loading sysroot" "$TMP/uit"' \
    "zoek: rpm-ostree does not answer (its service does not start) -> 'dienst' with what it said (code 4)"
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; esac'
printf '{"deployments":[{"booted":true,"timestamp":2000,%s}]}' "$_ref" >"$TMP/status.json"
# The first question fails (the network not quite ready just after starting up), the second works: no error.
nep skopeo 'if [ -f "'"$TMP"'/skopeo-eerste" ]; then echo "sha256:oud 2026.12.12"; else touch "'"$TMP"'/skopeo-eerste"; echo "lookup ghcr.io: i/o timeout" >&2; exit 1; fi'
rm -f "$TMP/skopeo-eerste"
draai bugos-updates zoek
klopt '[ $code -eq 0 ] && [ "$(tail -1 "$TMP/uit")" = bij ]' "zoek: the first try fails, the second works -> 'bij', no error"
nep skopeo 'echo "unauthorized: authentication required" >&2; exit 1'
draai bugos-updates zoek
klopt '[ $code -eq 6 ] && grep -q "^server" "$TMP/uit" && grep -q unauthorized "$TMP/uit"' "zoek: online, but the server refuses -> 'server' (code 6)"
nep nmcli 'echo none'
draai bugos-updates zoek
klopt '[ $code -eq 5 ] && [ "$(tail -1 "$TMP/uit")" = offline ]' "zoek: not online -> 'offline' (code 5)"
# Connectivity checks off: 'unknown' with a default route is online, so a refusal is the server's, not 'offline'.
nep nmcli 'echo unknown'
export BUGOS_PROC_NET="$TMP/net-route"
draai bugos-updates zoek
klopt '[ $code -eq 6 ] && grep -q "^server" "$TMP/uit"' "zoek: connectivity check off, default route -> 'server', not 'offline' (code $code)"
export BUGOS_PROC_NET="$TMP/net-geen"
draai bugos-updates zoek
klopt '[ $code -eq 5 ] && [ "$(tail -1 "$TMP/uit")" = offline ]' "zoek: 'unknown' and no default route -> 'offline' (code $code)"
unset BUGOS_PROC_NET
printf '{"deployments":[{"booted":true,"timestamp":2000}]}' >"$TMP/status.json"
draai bugos-updates zoek
klopt '[ $code -eq 0 ] && [ "$(tail -1 "$TMP/uit")" = bij ]' "zoek: not installed from an image -> 'bij', nothing to compare"
nep id 'echo 0'
nep pkexec 'exit 0'
klopt 'grep -q "org.opencontainers.image.version=" "$ROOT/.github/workflows/build.yml"' \
    "build.yml: the image carries its BugOS version as a label (zoek names the new version with it)"

# Progress of 'nu' for the Updates page (/usr/libexec/bugos-update-progress keeps a state file that Settings reads,
# also after it was closed and opened again), and the history for Update details (/var/lib/bugos/update-history.json).
kopie_updates
export BUGOS_UPDATE_PROGRESS_TOOL="$ROOT/system_files/usr/libexec/bugos-update-progress"
export BUGOS_UPDATE_PROGRESS="$TMP/progress.json"
export PYTHONPATH="$ROOT/system_files/usr/lib/bugos/python"
export XDG_STATE_HOME="$TMP/thuis/.local/state"
nep id 'echo 0'
nep flatpak 'echo "Updating app/org.mozilla.firefox/x86_64/stable"'
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; upgrade)
printf "Pulling manifest: x\nostree chunk layers needed: 2 (300 MB)\n[0/2] Fetching ostree chunk sha256:aaaaaaaaaaaa (200 MB)... done\n[1/2] Fetching ostree chunk sha256:bbbbbbbbbbbb (100 MB)... done\nStaging deployment... done\n"
printf "{\"deployments\":[{\"booted\":false,\"staged\":true,\"timestamp\":3000,\"checksum\":\"nieuw\",\"version\":\"2026.12.13\"},{\"booted\":true,\"timestamp\":2000,\"checksum\":\"oud\"}]}" >"'"$TMP"'/status.json";; esac'
printf '{"deployments":[{"booted":true,"timestamp":2000,"checksum":"oud"}]}' >"$TMP/status.json"
rm -f "$TMP/progress.json" "$TMP/var-bugos/update-history.json"
draai bugos-updates nu
klopt '[ $code -eq 0 ] && grep -q "Fetching ostree chunk sha256:bbbbbbbbbbbb (100 MB)... done" "$TMP/uit" && jq -e ".state == \"done\" and .layers_done == 2 and .bytes_total == 300000000 and .step == \"apps\" and .item == \"org.mozilla.firefox\"" "$TMP/progress.json" >/dev/null' \
    "progress: 'nu' passes rpm-ostree's output on (Settings reads it) and keeps the progress file up to date"
klopt 'jq -e ".last_install_version == \"2026.12.13\" and .last_install > 0 and .last_check > 0" "$TMP/var-bugos/update-history.json" >/dev/null' \
    "history: 'nu' writes down when it checked, and when it set up a new version (which one)"
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; upgrade) echo "Pulling manifest: x"; echo "No upgrade available.";; esac'
printf '{"deployments":[{"booted":true,"timestamp":2000,"checksum":"oud"}]}' >"$TMP/status.json"
rm -f "$TMP/var-bugos/update-history.json"
draai bugos-updates nu
klopt '[ $code -eq 0 ] && jq -e ".state == \"done\" and .result == \"uptodate\"" "$TMP/progress.json" >/dev/null && jq -e ".last_check > 0 and (has(\"last_install\") | not)" "$TMP/var-bugos/update-history.json" >/dev/null' \
    "progress: nothing new -> done, up to date; the history has a check and no install"
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; upgrade) echo "error: Creating importer: unauthorized: authentication required" >&2; exit 1;; esac'
draai bugos-updates nu
klopt '[ $code -ne 0 ] && grep -q unauthorized "$TMP/uit" && jq -e ".state == \"failed\" and (.tail | join(\" \") | contains(\"unauthorized\"))" "$TMP/progress.json" >/dev/null' \
    "progress: rpm-ostree fails -> its exit code comes through the progress tool, the file says failed with what it said"
# Settings is closed (or stops) during the update: its end of the pipe goes away. The update must go on to the end.
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; upgrade) for i in $(seq 300); do echo "[$i/300] Fetching layer sha256:$i (1 MB)... done"; done
sleep 0.3; for i in $(seq 300); do echo "Staging deployment... $i"; done; touch "'"$TMP"'/rpm-ostree-klaar";; esac'
rm -f "$TMP/rpm-ostree-klaar" "$TMP/nu-code"
(HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LC_ALL=C.UTF-8 bash "$TMP/bugos-updates" nu 2>&1; echo $? >"$TMP/nu-code") | head -c 20 >/dev/null
klopt '[ -f "$TMP/rpm-ostree-klaar" ] && [ "$(cat "$TMP/nu-code")" = 0 ] && jq -e ".state == \"done\" and .layers_done == 300" "$TMP/progress.json" >/dev/null' \
    "progress: Settings goes away during the update (broken pipe): rpm-ostree still runs to the end, and the file says done"
klopt 'grep -q "^    trap '"''"' PIPE" "$BIN/bugos-updates"' "progress: 'nu' ignores SIGPIPE (a closed Settings never stops the update)"
# A big layer: rpm-ostree prints nothing between 'Fetching ...' and '... done' (a 1 GB BugOS layer takes minutes). The
# progress file must still move, by the network bytes that come in (a fake /proc/net/dev), never past 99% of the layer.
export BUGOS_UPDATE_NET_DEV="$TMP/net-dev" BUGOS_UPDATE_DBUS=0 BUGOS_UPDATE_PROGRESS_LOG="$TMP/progress-journal"
netdev() { printf 'Inter-|   Receive\n face |bytes    packets\n    lo: 999999999 1 0 0 0 0 0 0 0\n  eth0: %s 10 0 0 0 0 0 0 0\n' "$1" >"$TMP/net-dev"; }
netdev 1000
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; upgrade)
printf "Pulling manifest: x\nostree chunk layers needed: 1 (100 MB)\n[0/1] Fetching layer sha256:cccccccccccc (100 MB)..."
sleep 0.8; printf "Inter-|\n face |\n  eth0: 60001000 10 0 0 0 0 0 0 0\n" >"'"$TMP"'/net-dev"; sleep 1.5
cp "'"$TMP"'/progress.json" "'"$TMP"'/progress-midway.json"
printf "Inter-|\n face |\n  eth0: 900001000 10 0 0 0 0 0 0 0\n" >"'"$TMP"'/net-dev"; sleep 1.2
cp "'"$TMP"'/progress.json" "'"$TMP"'/progress-late.json"; printf " done\nStaging deployment... done\n";; esac'
printf '{"deployments":[{"booted":true,"timestamp":2000,"checksum":"oud"}]}' >"$TMP/status.json"
rm -f "$TMP/progress-midway.json" "$TMP/progress-late.json" "$TMP/progress-journal"
draai bugos-updates nu
klopt '[ $code -eq 0 ] && jq -e ".step == \"download\" and .layers_done == 0 and .percent > 55 and .percent < 65" "$TMP/progress-midway.json" >/dev/null && jq -e ".percent == 99" "$TMP/progress-late.json" >/dev/null && jq -e ".state == \"done\" and .layers_done == 1" "$TMP/progress.json" >/dev/null' \
    "progress: a big layer with no output still moves the bar by the bytes that came in, capped at 99% until done ($(jq -c .percent "$TMP/progress-midway.json" 2>/dev/null))"
klopt 'grep -q "stage download -> install" "$TMP/progress-journal" && grep -q "comes from: net" "$TMP/progress-journal" && grep -q "update done (code 0" "$TMP/progress-journal"' \
    "progress: the stages and the outcome go to the journal (journalctl -t bugos-update-progress), not on screen"
unset BUGOS_UPDATE_NET_DEV BUGOS_UPDATE_DBUS BUGOS_UPDATE_PROGRESS_LOG
# 'Check for updates' and the daily check remember when they asked and what the new image says is in it.
_ref='"container-image-reference":"ostree-image-signed:docker://ghcr.io/253ugursahin/bugos:latest","container-image-reference-digest":"sha256:oud"'
printf '{"deployments":[{"booted":true,"timestamp":2000,%s}]}' "$_ref" >"$TMP/status.json"
nep rpm-ostree 'case "$1" in status) cat "'"$TMP"'/status.json";; esac'
nep nmcli 'echo full'
nep skopeo 'printf "%s\n" "sha256:nieuw 2026.12.13" "{\"format\":1,\"version\":\"2026.12.13\",\"changes\":[\"Files: zoom\"],\"more\":0}"'
rm -rf "$XDG_STATE_HOME/bugos"
draai bugos-updates zoek
klopt '[ "$(tail -1 "$TMP/uit")" = "nieuw 2026.12.13" ] && jq -e ".result == \"nieuw\" and .version == \"2026.12.13\" and .checked > 0 and (.changes | fromjson | .changes[0]) == \"Files: zoom\"" "$XDG_STATE_HOME/bugos/update-check.json" >/dev/null' \
    "zoek: remembers when it checked, with the new version's own list of changes (its label)"
nep skopeo 'echo "sha256:oud 2026.12.12"'
draai bugos-updates zoek
klopt '[ "$(tail -1 "$TMP/uit")" = bij ] && jq -e ".result == \"bij\" and .changes == \"\"" "$XDG_STATE_HOME/bugos/update-check.json" >/dev/null' \
    "zoek: an image without the label (older BugOS) -> up to date, no list (fail soft)"
kopie bugos-updatecheck
nep bugos-updates 'echo hand'
nep notify-send 'exit 0'
nep skopeo 'printf "%s\n" "sha256:nieuw 2026.12.14" "{\"format\":1,\"version\":\"2026.12.14\",\"changes\":[],\"more\":0}"'
rm -rf "$XDG_STATE_HOME/bugos"
draai bugos-updatecheck
klopt 'jq -e ".result == \"nieuw\" and .version == \"2026.12.14\"" "$XDG_STATE_HOME/bugos/update-check.json" >/dev/null' \
    "updatecheck: the daily check also remembers when it checked and what it found"
unset BUGOS_UPDATE_PROGRESS_TOOL BUGOS_UPDATE_PROGRESS PYTHONPATH XDG_STATE_HOME
rm -f "$TMP/bin/nmcli"
nep skopeo 'exit 1'
nep pkexec 'exit 0'

# B167: the timers of the automatic updates fire while a laptop sleeps, so systemd starts both updates in the second it
# wakes up, before Wi-Fi is back, and they were skipped until the next night. bugos-update-auto remembers when each of
# the two last really worked, and NetworkManager's dispatcher starts the ones that are due when a connection comes up.
AU="$ROOT/system_files/usr/libexec/bugos-update-auto"
mkdir -p "$TMP/au-state" "$TMP/au-run"
sed -e "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" -e "s|/usr/bin/bugos-updates|$TMP/bin/bugos-updates|g" \
    -e "s|/var/lib/bugos|$TMP/au-state|g" -e "s|/run/bugos-update|$TMP/au-run|g" "$AU" >"$TMP/bugos-update-auto" 2>/dev/null
nep bugos-updates 'exit "$(cat "'"$TMP"'/au-choice")"'
nep nmcli 'cat "'"$TMP"'/au-connectivity"'
nep busctl 'echo "u $(cat "'"$TMP"'/au-metered")"'
nep systemctl 'case "$1" in
is-active) [ "$(cat "'"$TMP"'/au-timers")" = on ];;
show) echo "@$(( $(date +%s) + $(cat "'"$TMP"'/au-next") ))";;
start) echo "$*" >>"'"$TMP"'/au-started";;
esac'
# au_default: a laptop that just woke up: automatic updates on, a normal connection with internet, both last worked two
# days ago, and the timers fired (their next time is tonight).
au_default() {
    rm -f "$TMP/au-state"/* "$TMP/au-run"/* "$TMP/au-started"
    echo 0 >"$TMP/au-choice"; echo full >"$TMP/au-connectivity"; echo 4 >"$TMP/au-metered"; echo on >"$TMP/au-timers"
    echo 50000 >"$TMP/au-next"
    touch -d '2 days ago' "$TMP/au-state/auto-update-system" "$TMP/au-state/auto-update-apps"
}
started() { sed 's/^start --no-block //' "$TMP/au-started" 2>/dev/null | tr ' ' '\n' | grep . | sort | paste -sd ' '; }
BOTH="bugos-update-apps.service rpm-ostreed-automatic.service"
au_default
draai bugos-update-auto online
klopt '[ "$(started)" = "$BOTH" ]' "B167: a connection comes up and both updates last worked two days ago: both start ($(started))"
draai bugos-update-auto online
klopt '[ "$(started)" = "$BOTH" ]' "B167: the connection drops and comes back: an update that keeps failing is not started again each time"
touch -d '4 hours ago' "$TMP/au-run"/*
draai bugos-update-auto online
klopt '[ "$(started | wc -w)" = 4 ]' "B167: some hours later a connection that comes up tries again"
au_default
touch -d '21 hours ago' "$TMP/au-state/auto-update-system"; touch -d '1 hour ago' "$TMP/au-state/auto-update-apps"
draai bugos-update-auto online
klopt '[ "$(started)" = rpm-ostreed-automatic.service ]' "B167: only what is due: a day ago (nine yesterday, nine today) starts, an hour ago does not ($(started))"
au_default; echo 1 >"$TMP/au-choice"
draai bugos-update-auto online
klopt '[ -z "$(started)" ]' "B167: you do updates yourself: a connection starts nothing"
for m in 1 3; do
    au_default; echo $m >"$TMP/au-metered"
    draai bugos-update-auto online; first="$(started)"
    echo 4 >"$TMP/au-metered"
    draai bugos-update-auto online
    klopt '[ -z "$first" ] && [ "$(started)" = "$BOTH" ]' "B167: a metered connection ($m, a phone) starts nothing, and Wi-Fi after it still does"
done
for state in portal limited none; do
    au_default; echo $state >"$TMP/au-connectivity"
    draai bugos-update-auto online; first="$(started)"
    echo full >"$TMP/au-connectivity"
    draai bugos-update-auto online
    klopt '[ -z "$first" ] && [ "$(started)" = "$BOTH" ]' "B167: connected without internet ($state): nothing yet, and it starts when the internet works"
done
au_default; echo off >"$TMP/au-timers"
draai bugos-update-auto online
klopt '[ -z "$(started)" ]' "B167: the timers are off (the installer stick): a connection starts nothing"
au_default; echo 900 >"$TMP/au-next"
draai bugos-update-auto online
klopt '[ -z "$(started)" ]' "B167: the timer itself does it in a quarter of an hour (just started up): left to the timer"
au_default; rm -f "$TMP/au-state"/*
draai bugos-update-auto online; first="$(started)"
touch "$TMP/au-state/eerste-start-klaar"
draai bugos-update-auto online
klopt '[ -z "$first" ] && [ "$(started)" = "$BOTH" ]' "B167: a new computer first finishes its first start; an update that never worked yet is due after that"
# The stamp: only a run that ended well. This is what systemd gives ExecStopPost in each case (measured with systemd 259).
stamp() {  # stamp NAME SERVICE_RESULT EXIT_STATUS: does 'done' leave a new stamp?
    rm -f "$TMP/au-state"/*
    SERVICE_RESULT="$2" EXIT_STATUS="$3" draai bugos-update-auto done "$1"
    [ -e "$TMP/au-state/auto-update-$1" ]
}
au_default
klopt 'stamp system success 0 && stamp apps success 0' "B167: an update that ended well is remembered"
klopt '! stamp system exec-condition "" && ! stamp system exit-code 1 && ! stamp system success TERM && ! stamp apps exec-condition ""' \
    "B177: a skipped, failed or stopped update is not"
echo limited >"$TMP/au-connectivity"
klopt '! stamp apps success 0' "B167: 'flatpak update' without internet says there is nothing to update: that is not remembered"
export BUGOS_PROC_NET="$TMP/net-route"
draai bugos-update-auto connected; with=$code
export BUGOS_PROC_NET="$TMP/net-geen"
draai bugos-update-auto connected
klopt '[ $with -eq 0 ] && [ $code -ne 0 ]' "B167: the app update is skipped without any connection (codes $with and $code)"
unset BUGOS_PROC_NET
klopt 'grep -qx "ExecCondition=/usr/libexec/bugos-update-auto connected" "$SD/system/bugos-update-apps.service" &&
    grep -qx "ExecStopPost=-/usr/libexec/bugos-update-auto done apps" "$SD/system/bugos-update-apps.service" &&
    cat "$SD"/system/rpm-ostreed-automatic.service.d/*.conf | grep -qx "ExecStopPost=-/usr/libexec/bugos-update-auto done system"' \
    "B167: both services say when they ended well"
# B608: Nice= gives way only to what runs in the same group of processes, and every service has a group of its own. Measured with
# four busy programs of the user on four processors: an update with Nice=19 still took 69 percent of a processor. What does count
# is the weight of the slice, next to system.slice and user.slice (or next to app.slice, for a service of your own account).
for manager in system user; do
    klopt 'f="$SD/$manager/idle.slice"; grep -qx "CPUWeight=idle" "$f" && grep -qx "IOWeight=10" "$f" && sd_goed "$f"' \
        "B608: $manager/idle.slice: what runs in it only gets what everything else leaves"
done
klopt 'f="$SD/system/updates.slice"; [ -f "$f" ] && ! grep -q "Weight=" "$f" && sd_goed "$f"' "B608: updates.slice: an ordinary weight, until an update that nobody waits for"
for f in system/idle.slice system/updates.slice; do   # (Fedora gives system.slice these, and every slice of your own account)
    klopt 'grep -qx "ManagedOOMMemoryPressure=kill" "$SD/$f" && grep -qx "ManagedOOMMemoryPressureLimit=80%" "$SD/$f"' \
        "B608: $f: an update that eats all memory is still the one to stop"
done
useless="$(grep -rlE "^(Nice|IOSchedulingClass|CPUWeight|IOWeight)=" "$SD/system" "$SD/user" --include="*.service" --include="*.conf" |
    while read -r f; do grep -qE "^Slice=(idle|background)\.slice$" "$f" || echo "${f#"$SD/"}"; done | sort | paste -sd ' ')"
klopt '[ -z "$useless" ]' "B608: every service with a low priority is in idle.slice or background.slice ($useless)"
for f in system/bugos-update-apps.service system/bugos-ondertekend.service system/bugos-first-boot.service user/bugos-update-doosjes.service \
    user/bugos-cloud-backup.service user/bugos-battery-usage.service user/bugos-memory-log.service \
    user/flatpak-user-update.service.d/50-bugos-keuze.conf; do
    klopt 'grep -qx "Slice=idle.slice" "$SD/$f"' "B608: ${f#*/} gives way to what you do"
done
# The daemon of rpm-ostree does the work of every update of BugOS, also of one that you wait for.
klopt 'cat "$SD"/system/rpm-ostreed.service.d/*.conf 2>/dev/null | grep -qx "Slice=updates.slice"' "B608: rpm-ostree works in updates.slice"
klopt 'cat "$SD"/system/rpm-ostreed-automatic.service.d/*.conf | grep -qx "ExecStartPre=-/usr/libexec/bugos-update-auto priority idle" &&
    cat "$SD"/system/rpm-ostreed-automatic.service.d/*.conf | grep -qx "ExecStopPost=-/usr/libexec/bugos-update-auto priority normal"' \
    "B608: the automatic update makes that slice idle, and puts it back"
nep systemctl 'echo "$*" >>"'"$TMP"'/priority"'
IDLE="set-property --runtime updates.slice CPUWeight=idle IOWeight=10"; NORMAL="set-property --runtime updates.slice CPUWeight= IOWeight="
rm -f "$TMP/priority"
draai bugos-update-auto priority idle; draai bugos-update-auto priority normal
klopt '[ "$(cat "$TMP/priority" 2>/dev/null)" = "$(printf "%s\n%s" "$IDLE" "$NORMAL")" ]' "B608: ... with systemd, until the computer is off ($(paste -sd "|" "$TMP/priority" 2>/dev/null))"
draai bugos-update-auto priority
klopt '[ $code -eq 2 ]' "B608: ... and only these two"
kopie_updates
nep rpm-ostree 'echo "rpm-ostree $1" >>"'"$TMP"'/priority"; [ "$1" != status ] || echo "{\"deployments\":[{\"booted\":true,\"timestamp\":2000}],\"transaction\":null}"'
nep flatpak 'exit 0'
rm -f "$TMP/priority"
draai bugos-updates nu
klopt '[ "$(head -n 1 "$TMP/priority" 2>/dev/null)" = "$NORMAL" ] && grep -q "^rpm-ostree upgrade" "$TMP/priority"' \
    "B608: 'Update now' has the ordinary priority, also when the automatic update was busy ($(head -n 1 "$TMP/priority" 2>/dev/null))"
# The one time that a computer changes to signed updates it downloads all of BugOS in the background.
mkdir -p "$TMP/signed"; echo key >"$TMP/signed/bugos.pub"
sed -e "s|/var/lib/bugos|$TMP/signed|g" -e "s|/etc/pki/containers|$TMP/signed|g" -e "s|/usr/libexec/bugos-update-auto|$TMP/bugos-update-auto|g" \
    "$BIN/bugos-ondertekend" >"$TMP/bugos-ondertekend"
chmod +x "$TMP/bugos-update-auto"
nep nm-online 'exit 0'
for works in 0 1; do
    nep rpm-ostree 'case "$1" in status) echo "{\"deployments\":[{\"booted\":true,\"timestamp\":2000,\"container-image-reference\":\"ostree-unverified-registry:ghcr.io/253ugursahin/bugos:latest\"}]}";;
*) echo "$1" >>"'"$TMP"'/priority"; exit '$works';; esac'
    rm -f "$TMP/priority"
    draai bugos-ondertekend
    klopt '[ "$(cat "$TMP/priority" 2>/dev/null)" = "$(printf "%s\n%s\n%s" "$IDLE" rebase "$NORMAL")" ] && [ $code -eq $works ]' \
        "B608: ... and so does the change to signed updates, $([ $works = 0 ] && echo "when it works" || echo "when it does not") ($code, $(paste -sd "|" "$TMP/priority" 2>/dev/null))"
done
rm -f "$TMP/bin/nm-online" "$TMP/bugos-ondertekend"
nep systemctl 'exit 0'

DISPATCHER="$ROOT/system_files/usr/lib/NetworkManager/dispatcher.d/90-bugos-updates"
sed "s|/usr/libexec/bugos-update-auto|$TMP/bin/update-auto|g" "$DISPATCHER" >"$TMP/dispatcher" 2>/dev/null
nep update-auto 'echo "$*" >>"'"$TMP"'/au-dispatched"'
for action in up connectivity-change down pre-up dhcp4-change hostname; do draai dispatcher wlan0 $action; done
klopt '[ "$(cat "$TMP/au-dispatched" 2>/dev/null)" = "$(printf "online\nonline")" ] && bash -n "$DISPATCHER"' \
    "B167: NetworkManager's 'up' and 'connectivity-change' look for updates that are due, other events do not"
klopt '[ "$(cd "$ROOT" && git ls-files -s "${DISPATCHER#"$ROOT/"}" | cut -c1-6)" = 100755 ] || { ! git -C "$ROOT" rev-parse >/dev/null 2>&1 && [ -x "$DISPATCHER" ]; }' \
    "B167: the dispatcher script is executable (NetworkManager skips one that is not)"
# B241: apps that are installed only for you (the Store's direct apps, a Flatpak app without an administrator's password) are
# updated by two services of your own account, with the same gap: at the moment of waking up the one skipped the whole day, and
# the other ended well without having updated anything. 'ready' waits for a connection that they may use, however long that
# takes: a try that fails is no answer to a train ride on a phone's connection. (With a start limit of four tries in twelve
# hours systemd refused the timer too, and those hours only pass while the laptop is awake: no updates for days.)
nep next-state '# the next line of au-states is how it is from now on: CONNECTIVITY METERED [CHOICE]
[ -s "'"$TMP"'/au-states" ] || exit 1
read -r connectivity metered choice <"'"$TMP"'/au-states"; sed -i 1d "'"$TMP"'/au-states"
echo "$connectivity" >"'"$TMP"'/au-connectivity"; echo "$metered" >"'"$TMP"'/au-metered"; echo "${choice:-0}" >"'"$TMP"'/au-choice"'
nep nm-online 'echo online >>"'"$TMP"'/au-waited"; [ "$(cat "'"$TMP"'/au-connectivity")" != none ] || next-state'
nep sleep 'echo "$1" >>"'"$TMP"'/au-waited"; next-state || kill $PPID'   # (nothing comes any more: do not wait for ever)
ready() {  # ready STATE...: the states one after the other; gives what they waited for, and the code
    printf '%s\n' "$@" >"$TMP/au-states"; : >"$TMP/au-waited"; "$TMP/bin/next-state"
    draai bugos-update-auto ready
    echo "$(paste -sd ' ' "$TMP/au-waited"):$code"
}
a="$(ready "full 4")"; b="$(ready "none 0" "full 4")"
klopt '[ "$a" = ":0" ] && [ "$b" = "online:0" ]' \
    "B241: your own apps are updated when there is a connection, and right after waking up as soon as there is one ($a, $b)"
a="$(ready "none 0" "portal 4" "full 4")"; b="$(ready "full 1" "full 3" "full 4")"; c="$(ready "full 1" "none 0" "full 4")"
klopt '[ "$a" = "online 1800:0" ] && [ "$b" = "1800 1800:0" ] && [ "$c" = "1800 online:0" ]' \
    "B241: ... a sign-in page or a phone: look again in half an hour, until there is a connection that they may use ($a, $b, $c)"
a="$(ready "full 1" "full 4 1")"
klopt '[ "$a" = "1800:1" ]' "B241: ... automatic updates were turned off while they waited: nothing is updated ($a)"
echo 0 >"$TMP/au-choice"
for unit in bugos-update-doosjes.service flatpak-user-update.service.d/50-bugos-keuze.conf; do
    klopt 'f="$SD/user/$unit"; [ "$(grep "^ExecCondition=." "$f")" = "ExecCondition=/usr/bin/bugos-updates mag-vanzelf" ] &&
        grep -qx "ExecStartPre=/usr/libexec/bugos-update-auto ready" "$f" && grep -qx "Restart=on-failure" "$f" &&
        grep -qx "RestartSec=30min" "$f"' \
        "B241: ${unit%%.*}: only 'Automatic updates' off skips the day; an update that failed is tried again"
    klopt 'f="$SD/user/$unit"; ! grep -q "^StartLimit" "$f" && grep -qx "RestartSteps=4" "$f" && grep -qx "RestartMaxDelaySec=1d" "$f"' \
        "B241: ... with longer and longer pauses, not with a limit that also refuses the timer of the next nights"
done
klopt 'grep -qx "ExecCondition=" "$SD/user/flatpak-user-update.service.d/50-bugos-keuze.conf"' \
    "B241: ... the condition of Universal Blue's own unit, which skipped the day, no longer counts"
rm -f "$TMP/bin/nm-online" "$TMP/bin/sleep" "$TMP/bin/next-state"
for p in nmcli systemctl; do nep "$p" 'exit 0'; done
nep busctl 'exit 1'
rm -f "$TMP/bin/bugos-updates" "$TMP/bin/update-auto"

# rpm-ostree does one thing at a time. Now that the automatic update starts when a connection comes up, it is often busy
# just when you open Settings and press Update now: 'nu' waits for it (it failed with "Transaction in progress").
kopie_updates
nep flatpak 'exit 0'
nep rpm-ostree 'case "$1" in
status) n=$(cat "'"$TMP"'/busy"); [ "$n" -gt 0 ] && echo $((n - 1)) >"'"$TMP"'/busy"
    if [ "$n" -gt 0 ]; then echo "{\"deployments\":[{\"booted\":true,\"timestamp\":2000}],\"transaction\":[\"automatic\",\"rpm-ostree\",\"/\"]}"
    else echo "{\"deployments\":[{\"booted\":false,\"staged\":true,\"timestamp\":3000},{\"booted\":true,\"timestamp\":2000}],\"transaction\":null}"; fi;;
upgrade) [ "$(cat "'"$TMP"'/busy")" -gt 0 ] && { echo "error: Transaction in progress: automatic" >&2; exit 1; }; echo "No upgrade available.";;
esac'
echo 3 >"$TMP/busy"
BUGOS_UPDATE_WAIT=0 draai bugos-updates nu
klopt '[ $code -eq 0 ] && [ "$(tail -n 1 "$TMP/uit")" = bugos-update-klaar ]' \
    "B167: 'Update now' while the automatic update is running waits for it, and then says that it is ready (code $code)"
echo 999999 >"$TMP/busy"
BUGOS_UPDATE_WAIT=0 BUGOS_UPDATE_WAITS=5 draai bugos-updates nu
klopt '[ $code -ne 0 ] && grep -q "Transaction in progress" "$TMP/uit"' "B167: 'Update now' does not wait forever"
rm -f "$TMP/bin/flatpak"

# B242: 'Go back' while BugOS is updating itself failed with rpm-ostree's own error. That update is stopped first: going back
# throws it away anyway, like one that waits for a restart. Is something else busy (Update now, another driver), then say so.
nep systemctl 'echo "systemctl $*" >>"'"$TMP"'/steps"'
nep rpm-ostree 'busy="$(cat "'"$TMP"'/busy")"
case "$1" in
status) jq -c --arg busy "$busy" ".transaction = (if \$busy == \"\" then null else [\$busy, \":1.9\", \"/\"] end)" "'"$TMP"'/versions.json"; exit;;
cancel) [ ! -e "'"$TMP"'/stuck" ] || { echo "cancel" >>"'"$TMP"'/steps"; exit 124; }
    : >"'"$TMP"'/busy"
    [ ! -e "'"$TMP"'/after.json" ] || mv "'"$TMP"'/after.json" "'"$TMP"'/versions.json";;
*) [ -z "$busy" ] || { echo "error: Transaction in progress: automatic (stage)" >&2; exit 1; };;
esac
echo "$*" >>"'"$TMP"'/steps"'
two='{"deployments":[{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}'
three='{"deployments":[{"booted":false,"staged":true,"timestamp":3000},{"booted":true,"timestamp":2000},{"booted":false,"timestamp":1000}]}'
go_back() {  # go_back BUSY WITH VERSIONS
    rm -rf "$TMP/etc-bugos" "$TMP/var-bugos" "$TMP/steps"; kopie_updates; : >"$TMP/steps"
    echo "$1" >"$TMP/busy"; echo "$2" >"$TMP/versions.json"
    draai bugos-updates terug
    steps="$(grep -v 'disable\|mask' "$TMP/steps" | paste -sd ',')"
}
STOP="systemctl stop rpm-ostreed-automatic.service" CANCEL="cancel,systemctl stop rpm-ostreed.service"
go_back AutomaticUpdateTrigger "$two"
klopt '[ $code -eq 0 ] && [ "$steps" = "$STOP,$CANCEL,rollback" ] && grep -q "^Done" "$TMP/uit" && ! grep -q "error:" "$TMP/uit"' \
    "B242: 'Go back' while BugOS is updating itself: that update is stopped, and it goes back ($code: $steps)"
echo "$three" >"$TMP/after.json"; go_back AutomaticUpdateTrigger "$two"
klopt '[ $code -eq 0 ] && [ "$steps" = "$STOP,$CANCEL,cleanup -p,rollback" ]' \
    "B242: ... and one that was ready just before it could be stopped is thrown away ($code: $steps)"
go_back "" "$two"
klopt '[ $code -eq 0 ] && [ "$steps" = "$STOP,rollback" ]' \
    "B242: ... and one that still waits (for the end of a game) does not bring the new version back later ($code: $steps)"
say="An update is already running. Try again in a few minutes."
go_back Upgrade "$two"; first="$code $steps"; plain="$(cat "$TMP/uit")"
touch "$TMP/stuck"; go_back AutomaticUpdateTrigger "$two"; rm -f "$TMP/stuck"
klopt '[ "$first" = "4 $STOP" ] && [ "$plain" = "$say" ] && [ "$code $steps" = "4 $STOP,cancel" ] && [ "$(cat "$TMP/uit")" = "$say" ] &&
    ! grep -rq hand "$TMP/etc-bugos" "$TMP/var-bugos" 2>/dev/null' \
    "B242: ... something else is busy, or it cannot be stopped: that is said in plain words, and nothing changes ($first, $code $steps)"
go_back AutomaticUpdateTrigger '{"deployments":[{"booted":true,"timestamp":2000}]}'
klopt '[ $code -eq 3 ] && [ -z "$steps" ]' "B242: ... no older version to go back to: the update goes on ($code: $steps)"
rm -rf "$TMP/etc-bugos" "$TMP/var-bugos"
nep systemctl 'exit 0'
nep rpm-ostree 'exit 0'

# B243: Documents on a second drive was back in your home folder after every restart. xdg-user-dirs-update runs before the
# desktop and gives a folder that is gone back to the home folder; BugOS opens the drives after it. So not while a personal
# folder is on a drive that is not open, and again when the drives are open.
mkdir -p "$TMP/moved/.config" "$TMP/moved/Documents"
open="$(mktemp -d -p /dev/shm)"   # an open drive: another one than those of the system and the home folder
may_look() {  # may_look LINE...: with these lines in user-dirs.dirs, may xdg-user-dirs-update look for folders that are gone?
    printf '%s\n' "# made by xdg-user-dirs-update" "$@" >"$TMP/moved/.config/user-dirs.dirs"
    HOME="$TMP/moved" XDG_CONFIG_HOME="$TMP/moved/.config" bash "$ROOT/system_files/usr/libexec/bugos-folders-ready" >"$TMP/uit" 2>&1
    echo $?
}
own='XDG_DOCUMENTS_DIR="$HOME/Documents"'
a="$(HOME="$TMP/leeg" XDG_CONFIG_HOME="$TMP/leeg/.config" bash "$ROOT/system_files/usr/libexec/bugos-folders-ready" 2>/dev/null; echo $?)"
b="$(may_look "$own")"; c="$(may_look "$own" 'XDG_MUSIC_DIR="$HOME/Music"')"
klopt '[ "$a$b$c" = 000 ]' "B243: a new user, or folders in your home, there or not: xdg-user-dirs-update does what it always did ($a$b$c)"
a="$(may_look "$own" 'XDG_PICTURES_DIR="/run/media/tester/Data/Pictures"')"
b="$(may_look 'XDG_PICTURES_DIR="/mnt/My \$ drive/Photos 1"' "$own")"
ln -s /run/media/tester/Data/Videos "$TMP/moved/Videos"; c="$(may_look "$own" 'XDG_VIDEOS_DIR="$HOME/Videos"')"
klopt '[ "$a$b$c" = 111 ] && grep -q "XDG_VIDEOS_DIR" "$TMP/uit"' \
    "B243: ... one on a drive that is not open (yet), also through a link: nothing goes back to the home folder ($a$b$c)"
mkdir "$open/Photos"; a="$(may_look "XDG_PICTURES_DIR=\"$open/Photos\"" "$own")"
rmdir "$open/Photos"; b="$(may_look "XDG_PICTURES_DIR=\"$open/Photos\"" "$own")"
klopt '[ "$a$b" = 00 ]' "B243: ... the drive is open: a folder that is really gone does go back ($a$b)"
# B740: and one on a network drive that is off. Whoever looks at it waits, minutes or for good, and the desktop waits for this service.
mkdir "$open/Photos"
nep stat 'case " $* " in *" '"$open"'/Photos "*) exec sleep 9 ;; esac; exec /usr/bin/stat "$@"'
SECONDS=0; a="$(PATH="$TMP/bin:$PATH" may_look "$own" "XDG_PICTURES_DIR=\"$open/Photos\"" 'XDG_MUSIC_DIR="$HOME/Music"')"; took=$SECONDS
klopt '[ "$a" = 1 ] && [ "$took" -lt 5 ] && grep -q "does not answer" "$TMP/uit"' \
    "B740: a personal folder on a drive that does not answer: the desktop comes ($a, after $took seconds: $(cat "$TMP/uit"))"
rm -f "$TMP/bin/stat"; rmdir "$open/Photos" "$open"
klopt 'grep -qx "ExecCondition=/usr/libexec/bugos-folders-ready" "$SD/user/xdg-user-dirs.service.d/50-bugos-drives.conf"' \
    "B243: ... its service asks that first"
nep lsblk 'echo "{\"blockdevices\":[{\"name\":\"sdb\",\"path\":\"/dev/sdb\",\"type\":\"disk\",\"size\":500107862016,\"tran\":\"sata\",\"children\":[
    {\"name\":\"sdb1\",\"path\":\"/dev/sdb1\",\"type\":\"part\",\"size\":500106813440,\"fstype\":\"$(cat "'"$TMP"'/fstype")\",\"label\":\"Data\",\"mountpoints\":[null]}]}]}"'
nep udisksctl 'echo "open $3" >>"'"$TMP"'/drives"'
nep systemctl 'echo "$*" >>"'"$TMP"'/drives"'
open_drives() {
    echo "$1" >"$TMP/fstype"; : >"$TMP/drives"
    HOME="$TMP/moved" PATH="$TMP/bin:$PATH" PYTHONPATH="$ROOT/system_files/usr/lib/bugos/python" \
        python3 "$ROOT/system_files/usr/bin/bugos-open-drives" 2>/dev/null
    paste -sd ',' "$TMP/drives"
}
a="$(open_drives ntfs)"; b="$(open_drives crypto_LUKS)"
klopt '[ "$a" = "open /dev/sdb1,--user start --no-block xdg-user-dirs.service" ] && [ -z "$b" ]' \
    "B243: ... and it is started again when the drives are open ($a; nothing to open: $b)"
rm -f "$TMP/bin/lsblk" "$TMP/bin/udisksctl"; nep systemctl 'exit 0'

# Permissions in the image: build.sh sets every file from system_files to 0644 and then restores 0755 with its
# 'chmod 0755 <patterns>' lines. Every file that is executable in the repository must match one of those patterns,
# or it lands in the image as 0644 (the system-sleep hook did: systemd-sleep skips a non-executable hook).
mapfile -t _uitvoerbaar < <(cd "$ROOT" && { git ls-files -s system_files 2>/dev/null | awk '$1 == "100755" {print $4}'; } )
[ "${#_uitvoerbaar[@]}" -gt 0 ] || mapfile -t _uitvoerbaar < <(cd "$ROOT" && find system_files -type f -perm -u+x)
read -r -a _patronen <<<"$(sed -n 's/^chmod 0755 //p' "$ROOT/build_files/build.sh" | tr '\n' ' ')"
_niet_gedekt=""
for _f in "${_uitvoerbaar[@]}"; do
    _pad="/${_f#system_files/}" _ok=0
    for _p in "${_patronen[@]}"; do
        # shellcheck disable=SC2053  # $_p is a glob pattern on purpose
        [[ "$_pad" == $_p ]] && { _ok=1; break; }
    done
    [ "$_ok" -eq 1 ] || _niet_gedekt="$_niet_gedekt $_pad"
done
klopt '[ "${#_uitvoerbaar[@]}" -gt 5 ] && [ -z "$_niet_gedekt" ]' \
    "build.sh: every executable file in system_files stays executable in the image (not covered:${_niet_gedekt:- none})"
klopt 'printf "%s\n" "${_uitvoerbaar[@]}" | grep -qx "system_files/usr/lib/systemd/system-sleep/bugos-sleep-log"' \
    "build.sh: the sleep hook is one of the executable files checked"

echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
