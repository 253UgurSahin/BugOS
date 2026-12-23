#!/usr/bin/bash
# shellcheck disable=SC2016,SC2034  # de $ in de nep-programma's en controles is bedoeld (wordt later uitgevoerd)
# Test van bugos-exe: een rare bestandsnaam staat goed in de melding, en een mislukte Wine-start
# laat geen halve Windows-map achter. Met nep-programma's (wine, het BugOS-vraagvenster): er wordt niets geïnstalleerd.
#
# Gebruik:  bash tools/test_exe.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
trap 'cat "$TMP"/pids-* 2>/dev/null | xargs -r kill -9 2>/dev/null; rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/thuis"
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
nep() { printf '#!/usr/bin/bash\n%s\n' "$2" >"$TMP/bin/$1"; chmod +x "$TMP/bin/$1"; }
# program FILE...: a small 64-bit Windows program with nothing in it. An empty file is no program (B065). MACHINE and
# SECTIONS: another processor, or more parts than there are in the file.
program() {
    local f
    for f in "$@"; do
        { printf 'MZ'; head -c 58 /dev/zero; printf '%b' "\\x40\\0\\0\\0PE\\0\\0${MACHINE:-\\x64\\x86}${SECTIONS:-\\0\\0}"
          head -c 400 /dev/zero; } >"$f"
    done
}

# msi FILE...: a small whole .msi with nothing in it: a header, a table of the sectors in use, and one sector. An empty
# file is no .msi (B252). USED: more sectors in use than there are in the file.
msi() {
    local f i
    for f in "$@"; do
        { printf '\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'; head -c 22 /dev/zero; printf '\x09\0'; head -c 12 /dev/zero
          printf '\x01\0\0\0'; head -c 20 /dev/zero; printf '\xfe\xff\xff\xff\0\0\0\0\0\0\0\0'; head -c 432 /dev/zero | tr '\0' '\377'
          printf '\xfd\xff\xff\xff'; for ((i = 0; i < ${USED:-1}; i++)); do printf '\xfe\xff\xff\xff'; done
          head -c $((508 - 4 * ${USED:-1})) /dev/zero | tr '\0' '\377'; head -c 512 /dev/zero; } >"$f"
    done
}

sed "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" "$ROOT/system_files/usr/bin/bugos-exe" >"$TMP/exe"
# Het BugOS-vraagvenster (bugos-vraag; vraag en fout in lib.sh) is een nep-versie: lib.sh neemt BUGOS_VRAAG. Hij
# schrijft de soort (vraag, fout) en de tekst op, elk op een eigen regel, en antwoordt zoals het echte venster
# (0 = Ja of gelezen; verderop ook 1 = Nee).
export BUGOS_VRAAG="$TMP/bin/bugos-vraag"
nep bugos-vraag 'printf "%s\n" "$@" >>"'"$TMP"'/dialogen"'
nep notify-send 'exit 0'
nep bugos-theme 'echo licht'
nep wine 'exit 1'                                   # het programma stopt meteen met een fout
nep wineboot 'mkdir -p "$WINEPREFIX/half"; exit 1'  # klaarzetten mislukt halverwege
nep winepath 'echo "$2"'
nep wineserver 'exit 0'                             # de Wine-achtergronddienst: niets om op te wachten
# 'Windows-programma's' (bugos-exe biedt dat aan als een programma meteen stopt): nep, anders opent in het image het
# echte venster en wacht de test tot de tijd om is.
nep bugos-windows 'echo "$*" >>"'"$TMP"'/bugos-windows"'
# umu-run (games with Proton) is a fake too, and absent until a test makes one: in the image the real umu-run is
# installed, and then every program that stops right away would first get the Proton question.
export BUGOS_UMU_RUN="$TMP/bin/umu-run"
# The Python helpers come from this checkout. The install window is absent until the tests at the end: the tests above
# check the plain dialogs (also what happens on a computer without a screen).
export BUGOS_PYLIB="$ROOT/system_files/usr/lib/bugos/python"
export BUGOS_INSTALL_WINDOW="$TMP/bin/geen-venster"
# The Windows VM (bugos-windows-vm) is absent until its tests at the end: in the image the real one is installed.
export BUGOS_WINDOWS_VM="$TMP/bin/bugos-windows-vm"
draai() { HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=nl_NL.UTF-8 bash "$TMP/exe" "$1" >/dev/null 2>&1; echo $?; }

RAAR="$TMP/spel\\nieuw.exe"   # een echte backslash in de naam
program "$RAAR"
code="$(draai "$RAAR")"
klopt '[ "$code" = 1 ] && [ ! -e "$TMP/thuis/.local/share/bugos/windows" ]' \
    "Wine klaarzetten mislukt: duidelijke melding, geen halve Windows-map"
klopt 'grep -q "Klaarzetten voor Windows" "$TMP/dialogen"' "Wine klaarzetten mislukt: de melding zegt wat er is"
# De nep schrijft eerst de soort op een eigen regel: 'fout' (rood uitroepteken, knop Sluiten), geen vraag.
klopt 'grep -qx "fout" "$TMP/dialogen" && ! grep -qx "vraag" "$TMP/dialogen"' \
    "BugOS-vraagvenster: 'klaarzetten lukte niet' is een fout-venster, geen vraag"

nep wineboot 'mkdir -p "$WINEPREFIX"; exit 0'
: >"$TMP/dialogen"
draai "$RAAR" >/dev/null
klopt 'grep -qF "spel\\nieuw.exe" "$TMP/dialogen"' "rare naam (met \\n erin): staat precies zo in de melding, geen nieuwe regel"

# U251: een naam met opmaak (<b>, <img>) wordt niet als opmaak gelezen.
OPMAAK="$TMP/<h1>Gratis.exe"
program "$OPMAAK"
: >"$TMP/dialogen"
draai "$OPMAAK" >/dev/null
klopt '! grep -q "<h1>" "$TMP/dialogen" && grep -q "‹h1›Gratis.exe" "$TMP/dialogen"' "U251: een naam met <opmaak> staat er als gewone tekst"
# B128: U+202E turns the rest of a name around: 'Invoice_<U+202E>fdp.exe' was asked about as 'Invoice_exe.pdf'. Now it has a mark.
TURNED="$TMP/Invoice_"$'\xe2\x80\xae'"fdp.exe"
program "$TURNED"
: >"$TMP/dialogen"
draai "$TURNED" >/dev/null
klopt 'grep -qF "Invoice_�fdp.exe" "$TMP/dialogen" && ! grep -qaF $'"'\\xe2\\x80\\xae'"' "$TMP/dialogen"' \
    "B128: a name that turns itself around has a mark in it ($(grep -m1 Invoice "$TMP/dialogen" | cat -v))"

# U082: Annuleren in een installatie is geen "werkt niet op BugOS".
msi "$TMP/setup.msi"
program "$TMP/MijnSpel-setup.exe" "$TMP/spel.exe"
nep wine 'exit 1602'
: >"$TMP/dialogen"
code="$(draai "$TMP/setup.msi")"
klopt '[ "$code" = 0 ] && ! grep -q "werkt niet" "$TMP/dialogen"' "U082: msiexec Annuleren (1602): geen foutmelding"
nep wine 'exit 2'
: >"$TMP/dialogen"
draai "$TMP/MijnSpel-setup.exe" >/dev/null
klopt 'grep -q "Annuleren" "$TMP/dialogen" && ! grep -q "werkt niet op BugOS" "$TMP/dialogen"' \
    "U082: installatie stopt meteen met 2: vraagt of je op Annuleren klikte"
: >"$TMP/dialogen"
draai "$TMP/spel.exe" >/dev/null
klopt 'grep -q "werkt niet op BugOS" "$TMP/dialogen"' "U082: een gewoon programma dat meteen stopt: zoals eerst"

# U190: 'ChatGPTSetup.exe' is geen Telegram; 'tsetup-x64.5.1.exe' wel.
sed -n '/^zoek_alternatief()/,/^}/p' "$ROOT/system_files/usr/bin/bugos-exe" >"$TMP/zoek.sh"
zoek() { NAAM="$1" ALTERNATIEVEN="$ROOT/system_files/usr/share/bugos/alternatives.txt" bash -c '. "$1"; zoek_alternatief' _ "$TMP/zoek.sh"; }
klopt '[ "$(zoek tsetup-x64.5.1.exe)" = "Telegram|org.telegram.desktop" ] && [ -z "$(zoek ChatGPTSetup.exe)" ] && [ -z "$(zoek MinecraftSetup.exe)" ]' \
    "U190: Telegram herkennen aan het begin van de naam, niet in ChatGPTSetup of MinecraftSetup"

# D-04: veelgebruikte Windows-installaties krijgen ook een BugOS-versie aangeboden (op de echte bestandsnamen).
klopt '[ "$(zoek npp.8.7.1.Installer.x64.exe)" = "de Teksteditor|bugos-teksteditor|the Text editor" ] && [ "$(zoek Audacity-3.7.1-64bit.exe)" = "Audacity|org.audacityteam.Audacity" ] && [ "$(zoek paint.net.5.1.2.install.x64.exe)" = "Pinta|com.github.PintaProject.Pinta" ] && [ "$(zoek 7z2408-x64.exe)" = "Uitpakken|bugos-uitpakken|Archives" ] && [ "$(zoek winrar-x64-701.exe)" = "Uitpakken|bugos-uitpakken|Archives" ] && [ "$(zoek OBS-Studio-31.0.0-Windows-Installer.exe)" = "OBS Studio|com.obsproject.Studio" ] && [ "$(zoek LibreOffice_25.2.0_Win_x86-64.msi)" = "LibreOffice|org.libreoffice.LibreOffice" ]' \
    "D-04: Notepad++, Audacity, Paint.NET, 7-Zip, OBS en LibreOffice: eerst de BugOS-versie aangeboden"
klopt '[ -z "$(zoek happynpp.exe)" ] && [ -z "$(zoek spel.exe)" ]' "D-04: 'npp.' alleen aan het begin van de naam (niet in happynpp.exe)"
klopt '[ "$(zoek AcroRdrDC2400120615_nl_NL.exe)" = "de PDF-lezer|bugos-pdf|the PDF reader" ] && [ "$(zoek FoxitPDFReader20241_L10N_Setup_Prom.exe)" = "de PDF-lezer|bugos-pdf|the PDF reader" ] && [ "$(zoek SumatraPDF-3.5.2-64-install.exe)" = "de PDF-lezer|bugos-pdf|the PDF reader" ]' \
    "Acrobat Reader, Foxit en SumatraPDF: BugOS heeft al een PDF-lezer"
# The first word that matches wins: Microsoft Teams' installer has 'steam' in its name and TeamSpeak's has 'teams'.
klopt '[ "$(zoek MSTeamsSetup.exe)" = "Microsoft Teams (web)|com.github.IsmaelMartinez.teams_for_linux" ] && [ "$(zoek SteamSetup.exe)" = "Steam|com.valvesoftware.Steam" ] && [ "$(zoek TeamSpeak3-Client-win64-3.6.2.exe)" = "TeamSpeak|com.teamspeak.TeamSpeak" ] && [ "$(zoek ShareX-17.0.0-setup.exe)" = "Flameshot|org.flameshot.Flameshot" ] && [ "$(zoek Battle.net-Setup.exe)" = "Lutris|net.lutris.Lutris" ] && [ "$(zoek rufus-4.6.exe)" = "Impression|io.gitlab.adhami3310.Impression" ]' \
    "Teams is not Steam, TeamSpeak is not Teams; ShareX, Battle.net and Rufus get their Store app"

# D-04: staat de BugOS-versie al op de computer (de Teksteditor voor Notepad++), dan meteen die openen, niet de Winkel.
mkdir -p "$TMP/thuis/.local/share/applications"
printf '[Desktop Entry]\nType=Application\nName=Teksteditor\nExec=bugos-teksteditor %%F\n' >"$TMP/thuis/.local/share/applications/bugos-teksteditor.desktop"
nep gio 'echo "$*" >"'"$TMP"'/gio"'
nep bugos-store 'echo "$*" >"'"$TMP"'/winkel"'
nep wine 'echo gestart >"'"$TMP"'/wine-gestart"; exit 0'
program "$TMP/npp.8.7.1.Installer.x64.exe"
: >"$TMP/dialogen"
rm -f "$TMP/gio" "$TMP/winkel" "$TMP/wine-gestart"
XDG_DATA_HOME="$TMP/thuis/.local/share" draai "$TMP/npp.8.7.1.Installer.x64.exe" >/dev/null
klopt 'grep -q "BugOS heeft al de Teksteditor" "$TMP/dialogen" && grep -q "Wil je de Teksteditor openen" "$TMP/dialogen" && grep -q "launch .*bugos-teksteditor.desktop" "$TMP/gio" 2>/dev/null && [ ! -e "$TMP/winkel" ] && [ ! -e "$TMP/wine-gestart" ]' \
    "D-04: Notepad++: de Teksteditor van BugOS openen aangeboden (niet de Winkel, niet Wine)"
# VM-test 2026-11-23: in het Engels stond er "BugOS already has KWrite (Teksteditor)". Nu de Engelse naam uit het
# vierde veld van alternatives.txt, en in het Nederlands nog steeds de Nederlandse.
: >"$TMP/dialogen"
XDG_DATA_HOME="$TMP/thuis/.local/share" HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=en_US.UTF-8 \
    bash "$TMP/exe" "$TMP/npp.8.7.1.Installer.x64.exe" >/dev/null 2>&1
klopt 'grep -q "BugOS already has the Text editor" "$TMP/dialogen" && ! grep -q "Teksteditor" "$TMP/dialogen"' \
    "Notepad++ in het Engels: 'the Text editor', geen Nederlands woord in de Engelse vraag"
klopt '[ "$(zoek Audacity-3.7.1-64bit.exe)" = "Audacity|org.audacityteam.Audacity" ]' \
    "Een regel zonder Engelse naam geeft nog steeds 'naam|id' (geen lege derde kolom)"
rm -f "$TMP/thuis/.local/share/applications/bugos-teksteditor.desktop"

# D-02: Wine maakt alleen de laatste map (zoals de echte wineboot: mkdir zonder -p). Op een nieuwe computer bestaat
# ~/.local/share/bugos nog niet: bugos-exe moet die zelf maken, anders mislukt het klaarzetten altijd.
# D-05: het klaarzetten gebeurt zonder scherm (geen Wine-vensters), het programma zelf daarna wel met scherm.
nep wineboot 'echo "DISPLAY=${DISPLAY-weg} WAYLAND=${WAYLAND_DISPLAY-weg}" >>"'"$TMP"'/wineboot"; mkdir "$WINEPREFIX" || exit 1'
nep wineserver 'exit 0'
nep wine 'echo "DISPLAY=${DISPLAY-weg}" >"'"$TMP"'/wine-gestart"; exit 0'
rm -rf "$TMP/thuis/.local" "$TMP/wineboot" "$TMP/wine-gestart"
: >"$TMP/dialogen"
code="$(DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 draai "$TMP/spel.exe")"
klopt '[ "$code" = 0 ] && [ -d "$TMP/thuis/.local/share/bugos/windows" ] && ! grep -q "lukte niet" "$TMP/dialogen"' \
    "D-02: eerste keer op een nieuwe computer (zonder ~/.local/share/bugos): het klaarzetten lukt ($code)"
klopt '[ "$(cat "$TMP/wineboot" 2>/dev/null)" = "DISPLAY=weg WAYLAND=weg" ] && grep -q "DISPLAY=:0" "$TMP/wine-gestart" 2>/dev/null' \
    "D-05: Windows klaarzetten zonder Wine-vensters, het programma daarna gewoon in beeld ($(cat "$TMP/wineboot" 2>/dev/null))"

# VM-test 2026-11-23: de eerste keer klaarzetten duurde ruim 3 minuten, maar de melding ("een minuutje") verdween na
# een paar seconden. Nu blijft hij staan (--expire-time=0) en wordt hij aan het eind vervangen (zelfde nummer), zodat
# er geen 'Even geduld' blijft hangen. Een nep-notify-send schrijft zijn argumenten op en geeft nummer 42 terug.
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"; echo 42'
rm -rf "$TMP/thuis/.local" "$TMP/meldingen"
draai "$TMP/spel.exe" >/dev/null
klopt 'head -1 "$TMP/meldingen" | grep -q -- "--expire-time=0" && head -1 "$TMP/meldingen" | grep -q "paar minuten" && ! grep -q "minuutje" "$TMP/meldingen"' \
    "Eerste keer Windows klaarzetten: de melding blijft staan en zegt eerlijk 'een paar minuten'"
klopt 'tail -1 "$TMP/meldingen" | grep -q -- "--replace-id=42" && tail -1 "$TMP/meldingen" | grep -q "Klaar"' \
    "Eerste keer Windows klaarzetten: aan het eind wordt dezelfde melding vervangen door 'Klaar'"
nep notify-send 'exit 0'

# Een half klaargezette Windows-map (zonder kernel32.dll, van een eerste keer die halverwege stopte) wordt opzij gezet
# en opnieuw gemaakt; een complete map blijft gewoon staan (VM-test 2026-11-16: "could not load kernel32.dll").
nep wineboot 'mkdir -p "$WINEPREFIX/drive_c/windows/system32" "$WINEPREFIX/drive_c/windows/syswow64" && touch "$WINEPREFIX/drive_c/windows/system32/kernel32.dll" "$WINEPREFIX/drive_c/windows/syswow64/kernel32.dll" "$WINEPREFIX/system.reg"'
rm -rf "$TMP/thuis/.local"
mkdir -p "$TMP/thuis/.local/share/bugos/windows/drive_c/windows/system32" "$TMP/thuis/.local/share/bugos/windows/drive_c/windows/syswow64"
# half, zoals in de VM: de 64-bits helft en system.reg wel, de 32-bits helft (syswow64) leeg
touch "$TMP/thuis/.local/share/bugos/windows/drive_c/windows/system32/kernel32.dll" "$TMP/thuis/.local/share/bugos/windows/system.reg"
touch "$TMP/thuis/.local/share/bugos/windows/mijn-spul"
code="$(draai "$TMP/spel.exe")"
klopt '[ "$code" = 0 ] && [ -f "$TMP/thuis/.local/share/bugos/windows/drive_c/windows/system32/kernel32.dll" ] && ls -d "$TMP"/thuis/.local/share/bugos/windows-onaf-* >/dev/null 2>&1 && [ -f "$(ls -d "$TMP"/thuis/.local/share/bugos/windows-onaf-* | head -1)/mijn-spul" ]' \
    "Windows-map half af: opzij gezet (niets weggegooid) en opnieuw klaargezet ($code)"
nep wineboot 'echo opnieuw >>"'"$TMP"'/wineboot-twee"; exit 0'
rm -f "$TMP/wineboot-twee"
draai "$TMP/spel.exe" >/dev/null
klopt '[ ! -e "$TMP/wineboot-twee" ] && [ "$(ls -d "$TMP"/thuis/.local/share/bugos/windows-onaf-* | wc -l)" = 1 ]' \
    "Windows-map compleet: blijft staan, niet opnieuw klaarzetten"

# B062: a second Windows program that is opened while BugOS still prepares the Windows folder waits for the first run.
# It used to move that half-made folder away, and then neither of them started. The fake wineboot is slow like the real
# one, and fails when its folder is gone.
SLOW_WINEBOOT='mkdir -p "$WINEPREFIX/drive_c/windows/system32" "$WINEPREFIX/drive_c/windows/syswow64"
echo begin >>"'"$TMP"'/wineboot-keren"
sleep "$(cat "'"$TMP"'/wineboot-duur")"
cd "$WINEPREFIX/drive_c/windows" && touch system32/kernel32.dll syswow64/kernel32.dll "$WINEPREFIX/system.reg"'
nep wineboot "$SLOW_WINEBOOT"
nep wine 'echo "$*" >>"'"$TMP"'/wine-gestart"; exit 0'
program "$TMP/tweede.exe"
WINFOLDERS="$TMP/thuis/.local/share/bugos"
set_aside() { find "$WINFOLDERS" -maxdepth 1 -name 'windows-onaf-*' 2>/dev/null | wc -l; }
preparing() { for _ in $(seq 50); do [ -s "$TMP/wineboot-keren" ] && return 0; sleep 0.1; done; return 1; }
stop_first() { { kill -9 -- "$1"; wait "$EERSTE"; } 2>/dev/null; }
new_computer() { rm -rf "$TMP/thuis/.local" "$TMP/wineboot-keren" "$TMP/wine-gestart"; : >"$TMP/dialogen"; echo "$1" >"$TMP/wineboot-duur"; }
new_computer 2
(draai "$TMP/spel.exe" >"$TMP/eerste-code") &
EERSTE=$!
preparing
code="$(DISPLAY=:0 draai "$TMP/tweede.exe")"
wait "$EERSTE"
klopt '[ "$code" = 0 ] && [ "$(cat "$TMP/eerste-code")" = 0 ] && [ "$(set_aside)" = 0 ] && [ "$(wc -l <"$TMP/wineboot-keren")" = 1 ] && grep -q "spel.exe" "$TMP/wine-gestart" && grep -q "tweede.exe" "$TMP/wine-gestart"' \
    "B062: a second program during the first preparation waits for it, and both start ($(cat "$TMP/eerste-code"), $code)"
klopt '[ "$(grep -cx "bezig" "$TMP/dialogen")" = 1 ] && ! grep -qx "fout" "$TMP/dialogen"' \
    "B062: the second start shows the same busy window while it waits, and no error"
# A first run that is killed with everything it started leaves no lock behind: the next start makes the folder again.
new_computer 30
HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" setsid bash "$TMP/exe" "$TMP/spel.exe" >/dev/null 2>&1 &
EERSTE=$!
preparing
stop_first "-$EERSTE"
echo 0 >"$TMP/wineboot-duur"
code="$(draai "$TMP/tweede.exe")"
klopt '[ "$code" = 0 ] && [ "$(set_aside)" = 1 ] && [ -f "$WINFOLDERS/windows/system.reg" ] && grep -q "tweede.exe" "$TMP/wine-gestart"' \
    "B062: a first run that was killed does not block the next start; its half-made folder is set aside ($code)"
# Only BugOS's part is killed and Wine goes on: the folder is still being made, so the next start waits for it.
new_computer 2
HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" setsid bash "$TMP/exe" "$TMP/spel.exe" >/dev/null 2>&1 &
EERSTE=$!
preparing
stop_first "$EERSTE"
code="$(draai "$TMP/tweede.exe")"
klopt '[ "$code" = 0 ] && [ "$(set_aside)" = 0 ] && [ "$(wc -l <"$TMP/wineboot-keren")" = 1 ]' \
    "B062: a first run that was killed while Wine goes on: the next start waits and uses that folder ($code)"
# A first run that hangs: the second one stops waiting after a while, says so, and leaves the folder alone.
new_computer 30
HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" setsid bash "$TMP/exe" "$TMP/spel.exe" >/dev/null 2>&1 &
EERSTE=$!
preparing
sed -i.goed 's/--timeout 600 /--timeout 1 /' "$TMP/exe"
code="$(draai "$TMP/tweede.exe")"
mv "$TMP/exe.goed" "$TMP/exe"
klopt '[ "$code" = 1 ] && grep -qx "fout" "$TMP/dialogen" && grep -q "Klaarzetten voor Windows" "$TMP/dialogen" && [ "$(set_aside)" = 0 ] && [ -d "$WINFOLDERS/windows/drive_c" ] && [ "$(wc -l <"$TMP/wineboot-keren")" = 1 ]' \
    "B062: a first run that hangs does not block for ever, and its folder is left alone ($code)"
stop_first "-$EERSTE"
# B251: a Wine that hangs while it makes the folder kept you waiting for ever. BugOS stops it after 10 minutes (here a
# second), also when it tries once more with a screen, and says so.
new_computer 30
nep wineboot 'mkdir -p "$WINEPREFIX"; echo begin >>"'"$TMP"'/wineboot-keren"; exec sleep 30'
nep wineserver 'echo "$*" >>"'"$TMP"'/wineserver"'
sed -i.goed 's/ 600 wineboot/ 1 wineboot/' "$TMP/exe"
DISPLAY=:0 HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=nl_NL.UTF-8 timeout 15 bash "$TMP/exe" "$TMP/spel.exe" \
    >/dev/null 2>&1
code=$?
mv "$TMP/exe.goed" "$TMP/exe"
klopt '[ "$code" = 1 ] && grep -q "Klaarzetten voor Windows" "$TMP/dialogen" && [ "$(wc -l <"$TMP/wineboot-keren")" = 2 ] && [ "$(grep -cx -- "-k" "$TMP/wineserver")" = 2 ] && [ ! -e "$WINFOLDERS/windows" ]' \
    "B251: Wine that hangs in the first preparation is stopped, with an error and no half-made folder ($code)"
rm -f "$TMP/wineserver"
# Wine that only prepares with a screen: also then the folder is ready (and free for the next run) only when Wine's
# background service is gone. It writes system.reg at its end, and without that file the folder counts as half made.
new_computer 0
nep wineboot 'echo "boot ${DISPLAY-none}" >>"'"$TMP"'/wine-stappen"; [ -n "${DISPLAY-}" ] || exit 1
mkdir -p "$WINEPREFIX/drive_c/windows/system32" "$WINEPREFIX/drive_c/windows/syswow64"; touch "$WINEPREFIX"/drive_c/windows/sys{tem32,wow64}/kernel32.dll'
nep wineserver 'echo "server $1" >>"'"$TMP"'/wine-stappen"; [ "$1" != -w ] || [ ! -d "$WINEPREFIX" ] || touch "$WINEPREFIX/system.reg"'
code="$(DISPLAY=:0 draai "$TMP/spel.exe")"
klopt '[ "$code" = 0 ] && [ "$(head -4 "$TMP/wine-stappen" | tr "\n" ,)" = "boot none,server -k,boot :0,server -w," ]' \
    "B062: prepared at the second try (with a screen): BugOS waits until Wine wrote its registry ($code)"
nep wineserver 'exit 0'
rm -rf "$TMP/thuis/.local"

# D-02: mislukt het klaarzetten, dan alleen "vol" zeggen als de schijf echt (bijna) vol is.
nep wineboot 'exit 1'
nep df 'echo "Filesystem 1024-blocks Used Available Capacity Mounted on"; echo "/dev/sda3 100000000 20000000 80000000 20% /var"'
rm -rf "$TMP/thuis/.local"
: >"$TMP/dialogen"
draai "$TMP/spel.exe" >/dev/null
klopt 'grep -q "Klaarzetten voor Windows" "$TMP/dialogen" && ! grep -qi "vol\b\|full" "$TMP/dialogen"' \
    "D-02: klaarzetten mislukt met genoeg ruimte: niet 'is je computer vol?'"
nep df 'echo "Filesystem 1024-blocks Used Available Capacity Mounted on"; echo "/dev/sda3 100000000 99800000 200000 100% /var"'
: >"$TMP/dialogen"
draai "$TMP/spel.exe" >/dev/null
klopt 'grep -q "je computer is vol" "$TMP/dialogen"' "D-02: klaarzetten mislukt met een volle schijf: dat wordt gezegd"
rm -f "$TMP/bin/df"

# D-03: de bouw geeft de 32-bits Windows-dll's van wine-wow64 het SELinux-label waarmee Wine ze mag aanpassen.
BOUW="$ROOT/build_files/build.sh"
klopt 'grep -qF "fcontext -a -t textrel_shlib_t" "$BOUW" && grep -qF "/usr/lib/wine-wow64/.+-windows/" "$BOUW" && grep -qF "matchpathcon" "$BOUW"' \
    "D-03: build.sh zet textrel_shlib_t op /usr/lib64/wine-wow64 (en stopt de bouw als het niet klopt)"

# Microsoft Office: niet Wine proberen, maar Microsoft 365 (web-apps) in het startmenu aanbieden.
nep bugos-vraag 'printf "%s\n" "$@" >>"'"$TMP"'/dialogen"; [ -f "'"$TMP"'/nee" ] && exit 1; exit 0'
nep bugos-windows 'echo "$*" >>"'"$TMP"'/bugos-windows"'
nep wine 'echo "$*" >>"'"$TMP"'/wine-gestart"; exit 0'
nep winepath 'echo "C:\\pad\\$(basename "$2")"'
nep wineboot 'mkdir -p "$WINEPREFIX/drive_c/windows/system32" "$WINEPREFIX/drive_c/windows/syswow64" && touch "$WINEPREFIX/drive_c/windows/system32/kernel32.dll" "$WINEPREFIX/drive_c/windows/syswow64/kernel32.dll" "$WINEPREFIX/system.reg"'
touch "$TMP/opruimen.bat"
program "$TMP/OfficeSetup.exe" "$TMP/Setup.X64.nl-nl_O365ProPlusRetail_abc.exe" "$TMP/kapot.exe"
rm -f "$TMP/wine-gestart" "$TMP/bugos-windows" "$TMP/nee"
: >"$TMP/dialogen"
code="$(draai "$TMP/OfficeSetup.exe")"
klopt '[ "$code" = 0 ] && grep -q "Microsoft Office" "$TMP/dialogen" && grep -qx "office aan" "$TMP/bugos-windows" && [ ! -e "$TMP/wine-gestart" ]' \
    "Office: Microsoft 365 in het startmenu aangeboden, Wine niet gestart"
klopt 'grep -qx "vraag" "$TMP/dialogen" && ! grep -qx "fout" "$TMP/dialogen"' \
    "BugOS-vraagvenster: 'Wil je Word, Excel ... in je startmenu?' is een vraag (Ja/Nee)"
rm -f "$TMP/bugos-windows"
touch "$TMP/nee"
draai "$TMP/Setup.X64.nl-nl_O365ProPlusRetail_abc.exe" >/dev/null
klopt '[ ! -e "$TMP/bugos-windows" ] && grep -q "start /wait /unix" "$TMP/wine-gestart"' \
    "Office (O365 Setup.X64): Nee kiezen probeert het installatieprogramma toch"
rm -f "$TMP/wine-gestart"
draai "$TMP/opruimen.bat" >/dev/null
klopt '[ ! -e "$TMP/wine-gestart" ] && grep -q "Windows-script" "$TMP/dialogen"' ".bat: eerst gevraagd; Nee doet niets"
rm -f "$TMP/nee"
draai "$TMP/opruimen.bat" >/dev/null
klopt 'grep -qxF "start /wait /unix $TMP/opruimen.bat" "$TMP/wine-gestart"' ".bat: Yes runs it"
# B064: "cmd /c <path>" reads a path only up to a bracket or an &, and then nothing runs. Wine's start gives Windows the
# whole path, like for every other file.
nep wine 'printf "[%s]" "$@" >>"'"$TMP"'/wine-gestart"; echo >>"'"$TMP"'/wine-gestart"'
mkdir -p "$TMP/R&D/Tool (1)" && touch "$TMP/R&D/Tool (1)/start (2).CMD"
rm -f "$TMP/wine-gestart"
draai "$TMP/R&D/Tool (1)/start (2).CMD" >/dev/null
klopt 'grep -qxF "[start][/wait][/unix][$TMP/R&D/Tool (1)/start (2).CMD]" "$TMP/wine-gestart" && ! grep -q "^.cmd" "$TMP/wine-gestart"' \
    "B064: a script in a folder with brackets and an & in its name: Windows gets its whole path"
nep wine 'exit 1'
rm -f "$TMP/bugos-windows"
: >"$TMP/dialogen"
draai "$TMP/kapot.exe" >/dev/null
klopt 'grep -q "Visual C++" "$TMP/dialogen" && [ -e "$TMP/bugos-windows" ]' \
    "programma stopt meteen: onderdelen van Microsoft aangeboden (Windows-programma's)"
# Geen scherm (het vraagvenster geeft 3): dan telt het als Nee, net als eerst bij kdialog. Niets openen, gewoon stoppen.
nep bugos-vraag 'printf "%s\n" "$@" >>"'"$TMP"'/dialogen"; exit 3'
rm -f "$TMP/bugos-windows"
: >"$TMP/dialogen"
code="$(draai "$TMP/kapot.exe")"
klopt '[ "$code" = 1 ] && grep -q "Visual C++" "$TMP/dialogen" && [ ! -e "$TMP/bugos-windows" ]' \
    "BugOS-vraagvenster: geen scherm (3) is geen Ja: Windows-programma's gaat niet open ($code)"
nep bugos-vraag 'printf "%s\n" "$@" >>"'"$TMP"'/dialogen"; [ -f "'"$TMP"'/nee" ] && exit 1; exit 0'
# B065: a file that can never run here. BugOS says in one line what is wrong with it. No offer to download Proton (about
# 1 GB), no advice about Microsoft components, and nothing starts.
nep umu-run 'echo "$*" >>"'"$TMP"'/umu-started"; exit 1'
nep wine 'echo "$*" >>"'"$TMP"'/wine-gestart"; exit "$(cat "'"$TMP"'/wine-code")"'
echo 1 >"$TMP/wine-code"
open_en() {
    rm -f "$TMP/wine-gestart" "$TMP/umu-started" "$TMP/bugos-windows"
    : >"$TMP/dialogen"
    HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=en_US.UTF-8 bash "$TMP/exe" "$TMP/$1" </dev/null >/dev/null 2>&1
    echo $?
}
MACHINE='\x64\xaa' program "$TMP/arm.exe"
MACHINE='\0\x02' program "$TMP/itanium.exe"
SECTIONS='\x20\0' program "$TMP/half.exe"
: >"$TMP/empty.exe"
printf '<!DOCTYPE html>\n<html><body>404 Not Found</body></html>\n' >"$TMP/page.exe"
printf 'PK\3\4 a zip file' >"$TMP/R&D.exe"
cp "$TMP/empty.exe" "$TMP/empty.msi"; cp "$TMP/page.exe" "$TMP/page.msi"; cp "$TMP/R&D.exe" "$TMP/zip.msi"   # B252
while IFS='|' read -r file text; do
    code="$(open_en "$file")"
    klopt '[ "$code" = 1 ] && [ "$(cat "$TMP/dialogen")" = "fout
\"$file\" $text" ] && [ ! -e "$TMP/wine-gestart" ] && [ ! -e "$TMP/umu-started" ] && [ ! -e "$TMP/bugos-windows" ]' \
        "B065: $file: one line, and nothing starts ($code: $(tail -n +2 "$TMP/dialogen" | head -n 1))"
done <<'LIST'
arm.exe|is made for computers with an ARM processor. Download the x64 version.
itanium.exe|is made for a different type of computer.
half.exe|is incomplete. Download the file again.
empty.exe|is empty. Download the file again.
page.exe|is a web page, not a program. Download the program again.
R&D.exe|is not a Windows program.
empty.msi|is empty. Download the file again.
page.msi|is a web page, not a program. Download the program again.
zip.msi|is not a Windows program.
LIST
# B252: half a download of an .msi. Wine can still install one that lacks only a bit at its end, so BugOS lets it try,
# and says what is wrong when that failed. Not that you cancelled, no Microsoft component, no other folder.
USED=9 msi "$TMP/half.msi"
echo 0 >"$TMP/wine-code"
code="$(open_en half.msi)"
klopt '[ "$code" = 0 ] && [ ! -s "$TMP/dialogen" ] && grep -q "^msiexec /i $TMP/half.msi " "$TMP/wine-gestart"' \
    "B252: an .msi without its end starts like any other ($code)"
for wine_code in 1 5 91; do
    echo $wine_code >"$TMP/wine-code"
    code="$(open_en half.msi)"
    klopt '[ "$code" = 1 ] && [ "$(cat "$TMP/dialogen")" = "fout
\"half.msi\" is incomplete. Download the file again." ] && [ ! -e "$TMP/umu-started" ] && [ ! -e "$TMP/bugos-windows" ]' \
        "B252: when it was not installed ($wine_code): one line that says what is wrong with it ($code)"
done
# A program for MS-DOS or Windows 3.1 does run (in DOSBox, or with Wine's 16-bit part): BugOS lets it start, and only
# when it stops right away it says what it is.
{ printf 'MZ'; head -c 98 /dev/zero; } >"$TMP/dos.exe"
echo 0 >"$TMP/wine-code"
code="$(open_en dos.exe)"
klopt '[ "$code" = 0 ] && [ ! -s "$TMP/dialogen" ] && grep -qxF "start /wait /unix $TMP/dos.exe" "$TMP/wine-gestart"' \
    "B065: a program for MS-DOS or Windows 3.1 starts like any other ($code)"
echo 1 >"$TMP/wine-code"
code="$(open_en dos.exe)"
klopt '[ "$code" = 1 ] && [ "$(cat "$TMP/dialogen")" = "fout
\"dos.exe\" did not start. It is an old program for MS-DOS or Windows 3.1." ] && [ ! -e "$TMP/umu-started" ] && [ ! -e "$TMP/bugos-windows" ]' \
    "B065: when it does not start: one line that says what it is ($code)"
rm -f "$TMP/bin/umu-run" "$TMP/wine-gestart" "$TMP/bugos-windows"
nep wine 'exit 1'
# Dezelfde herkenning als bugos_windows.is_office_installatie (Instellingen en het venster gebruiken die).
OFFICE_RE="$(grep -o 'officesetup|o365.*\\. \]\]' "$ROOT/system_files/usr/bin/bugos-exe" | sed 's/ \]\]$//')"
verschil=0
for n in OfficeSetup.exe Setup.X64.nl-nl_O365ProPlusRetail.exe "Microsoft 365 setup.exe" office2021.exe \
    "Office 19 Pro.exe" setup.x86.en-us_HomeStudent.exe spel.exe LibreOffice_25.2.0_Win_x86-64.msi officetools.exe \
    npp.8.7.1.Installer.x64.exe; do
    b=nee
    # shellcheck disable=SC2076
    if eval "[[ \"\${n,,}\" =~ $OFFICE_RE ]]"; then b=ja; fi
    p="$(PYTHONPATH="$ROOT/system_files/usr/lib/bugos/python" python3 -c 'import sys, bugos_windows as w; print("ja" if w.is_office_installatie(sys.argv[1]) else "nee")' "$n")"
    [ "$b" = "$p" ] || { echo "      verschil bij $n: bash $b, python $p"; verschil=1; }
done
klopt '[ -n "$OFFICE_RE" ] && [ "$verschil" = 0 ]' "Office-herkenning in bugos-exe en bugos_windows.py is hetzelfde"

# Claude and ChatGPT for Windows only fetch an MSIX package, which Wine cannot install ("MSIX signature is not
# valid"): offer the web app instead. Yes: a starter in the start menu and the website opens; No: try anyway.
sed -e "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" -e "s|/usr/lib/bugos/python|$ROOT/system_files/usr/lib/bugos/python|g" \
    "$ROOT/system_files/usr/bin/bugos-exe" >"$TMP/exe-web"
nep bugos-webapp 'echo "$*" >"'"$TMP"'/webapp"'
nep wine 'echo gestart >"'"$TMP"'/wine-gestart"; exit 0'
touch "$TMP/claude-app.msix"
program "$TMP/Claude Setup.exe" "$TMP/ChatGPTSetup.exe"
rm -f "$TMP/nee" "$TMP/webapp" "$TMP/wine-gestart"
: >"$TMP/dialogen"
code="$(XDG_DATA_HOME="$TMP/web-data" BUGOS_WEBAPPS="$ROOT/system_files/usr/share/bugos/webapps.json" HOME="$TMP/thuis" \
    PATH="$TMP/bin:$PATH" LANG=nl_NL.UTF-8 bash "$TMP/exe-web" "$TMP/Claude Setup.exe" >/dev/null 2>&1; echo $?)"
klopt '[ "$code" = 0 ] && grep -q "Claude voor Windows werkt niet op BugOS" "$TMP/dialogen" && grep -q "MSIX" "$TMP/dialogen" && [ "$(cat "$TMP/webapp" 2>/dev/null)" = "https://claude.ai/" ] && [ -f "$TMP/web-data/applications/bugos-web-claude.desktop" ] && [ ! -e "$TMP/wine-gestart" ]' \
    "Claude Setup.exe: says honestly that MSIX does not work, and puts the Claude web app in the start menu ($code)"
touch "$TMP/nee"
rm -f "$TMP/webapp" "$TMP/wine-gestart"
XDG_DATA_HOME="$TMP/web-data2" HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" bash "$TMP/exe-web" "$TMP/ChatGPTSetup.exe" >/dev/null 2>&1
klopt '[ -e "$TMP/wine-gestart" ] && [ ! -e "$TMP/webapp" ]' "ChatGPTSetup.exe, No: the installer is tried anyway"
rm -f "$TMP/nee" "$TMP/wine-gestart"
: >"$TMP/dialogen"
code="$(draai "$TMP/claude-app.msix")"
klopt '[ "$code" = 1 ] && grep -qx "fout" "$TMP/dialogen" && grep -q "Microsoft Store (MSIX)" "$TMP/dialogen" && [ ! -e "$TMP/wine-gestart" ]' \
    ".msix: an honest error (only Windows installs it), Wine is not started ($code)"

# After a Wine update the Windows folder needs an update: BugOS does it without a screen (no Wine window), behind
# its own busy window, before the program starts.
INF="$TMP/wine.inf"
touch "$INF"
export BUGOS_WINE_INF="$INF"
if true; then
    W="$TMP/thuis/.local/share/bugos/windows"
    mkdir -p "$W/drive_c/windows/system32" "$W/drive_c/windows/syswow64"
    touch "$W/drive_c/windows/system32/kernel32.dll" "$W/drive_c/windows/syswow64/kernel32.dll" "$W/system.reg"
    echo 12345 >"$W/.update-timestamp"
    nep wineboot 'echo "$* DISPLAY=${DISPLAY-weg}" >>"'"$TMP"'/wineboot-u"'
    rm -f "$TMP/wineboot-u"
    : >"$TMP/dialogen"
    DISPLAY=:0 draai "$TMP/spel.exe" >/dev/null
    klopt 'grep -qx -- "-u DISPLAY=weg" "$TMP/wineboot-u" 2>/dev/null && grep -qx "bezig" "$TMP/dialogen"' \
        "Wine update: the Windows folder is updated without a screen, behind the BugOS busy window"
    stat -c %Y "$INF" >"$W/.update-timestamp"
    rm -f "$TMP/wineboot-u"
    DISPLAY=:0 draai "$TMP/spel.exe" >/dev/null
    klopt '[ ! -e "$TMP/wineboot-u" ]' "Wine up to date: no update step"
    # Wine writes the stamp with a Windows line end: "1795392000\r\n". BugOS updated at every start because of the \r
    # (container test 2026-12-14, Wine 11.22).
    printf '%s\r\n' "$(stat -c %Y "$INF")" >"$W/.update-timestamp"
    : >"$TMP/dialogen"
    DISPLAY=:0 draai "$TMP/spel.exe" >/dev/null
    klopt '[ ! -e "$TMP/wineboot-u" ] && ! grep -qx "bezig" "$TMP/dialogen"' \
        "Wine up to date, stamp with a Windows line end (\\r\\n): no update step and no busy window"
    # Another Windows program runs (Wine's background service is there): no update now. Waiting for the update to
    # end would stop that program after a minute (wineserver -k).
    echo 12345 >"$W/.update-timestamp"
    nep wineserver '[ "$1" = -w ] && sleep 5; echo "$*" >>"'"$TMP"'/wineserver"; exit 0'
    rm -f "$TMP/wineserver"
    : >"$TMP/dialogen"
    DISPLAY=:0 draai "$TMP/spel.exe" >/dev/null
    klopt '[ ! -e "$TMP/wineboot-u" ] && ! grep -qx "bezig" "$TMP/dialogen" && ! grep -qx -- "-k" "$TMP/wineserver" 2>/dev/null && grep -q "programs are running: not now" "$TMP/thuis/.cache/bugos/exe.log"' \
        "Wine update while another Windows program runs: not now (it would be stopped), the program starts"
    # B251: a second program that you open during the update waits for it. It started in the update's session, and BugOS
    # stopped it with that session a minute later. The stand-in is slow and writes its stamp soon after it began, like
    # Wine.
    nep wineboot 'touch "'"$TMP"'/busy"; echo "update $1" >>"'"$TMP"'/steps"; sleep 1
stat -c %Y "$BUGOS_WINE_INF" >"$WINEPREFIX/.update-timestamp"; sleep 3; echo updated >>"'"$TMP"'/steps"; rm "'"$TMP"'/busy"'
    nep wineserver '[ "$1" != -w ] || while [ -e "'"$TMP"'/busy" ]; do sleep 0.1; done'
    nep wine '[ "$1" != start ] || echo "start ${4##*/}" >>"'"$TMP"'/steps"'
    for when in "before 0.3" "after 1.6"; do
        echo 12345 >"$W/.update-timestamp"
        rm -f "$TMP/steps"
        : >"$TMP/dialogen"
        draai "$TMP/spel.exe" >/dev/null &
        EERSTE=$!
        for _ in $(seq 50); do [ -s "$TMP/steps" ] && break; sleep 0.1; done
        sleep "${when#* }"
        code="$(DISPLAY=:0 draai "$TMP/tweede.exe")"
        wait "$EERSTE"
        klopt '[ "$code" = 0 ] && [ "$(head -2 "$TMP/steps" | tr "\n" ,)" = "update -u,updated," ] && [ "$(tail -n +3 "$TMP/steps" | sort | tr "\n" ,)" = "start spel.exe,start tweede.exe," ]' \
            "B251: a second program during the update, ${when% *} Wine's stamp: waits, then both start ($code, $(tr "\n" , <"$TMP/steps"))"
        klopt 'grep -q "werkt Windows-programma.s bij" "$TMP/dialogen" && ! grep -q "eerste keer" "$TMP/dialogen"' \
            "B251: and its busy window says that Windows programs are being updated"
    done
    nep wineserver 'exit 0'
fi

# The diagnostic log the owner can send (~/.cache/bugos/exe.log): BugOS's own steps and Wine's error messages, only
# there (never on screen), Wine with only its err class, the run before in exe.log.1, and at most about 1 MB.
LOG="$TMP/thuis/.cache/bugos/exe.log"
nep wine 'echo "WINEDEBUG=$WINEDEBUG" >"'"$TMP"'/winedebug"; [ "$1" = start ] && echo "err:module:import_dll Library MSVCP140.dll not found" >&2; exit 0'
echo 12345 >"$W/.update-timestamp"
export BUGOS_WINE_INF="$INF"
rm -rf "$TMP/thuis/.cache"
uit="$(DISPLAY=:0 HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" bash "$TMP/exe" "$TMP/spel.exe" 2>&1)"
klopt 'grep -q "start: spel.exe" "$LOG" && grep -q "wineboot -u" "$LOG" && grep -q "MSVCP140.dll not found" "$LOG" && grep -q "end: spel.exe code=0" "$LOG"' \
    "Diagnostic log: the steps (Windows folder update, start, exit code) and Wine's error messages are in exe.log"
klopt '! printf "%s" "$uit" | grep -q MSVCP140 && [ "$(cat "$TMP/winedebug")" = "WINEDEBUG=-all,err+all" ]' \
    "Diagnostic log: Wine's errors only go to the log, never on screen; Wine runs with only the err class"
nep wine '[ "$1" = start ] && yes "err:module:import_dll a long error line from Wine, again and again" | head -c 1500000 >&2; exit 0'
draai "$TMP/spel.exe" >/dev/null
klopt '[ "$(stat -c %s "$LOG")" -lt 1100000 ] && grep -q "left out" "$LOG" && grep -q "MSVCP140.dll not found" "$LOG.1" && ! grep -q MSVCP140 "$LOG"' \
    "Diagnostic log: at most about 1 MB of Wine output, and the run before is kept in exe.log.1 ($(stat -c %s "$LOG") bytes)"
# From here on the Windows folder is up to date. BUGOS_WINE_INF stays set: in the BugOS image Wine's own wine.inf is there
# too, and with that one every start below first updated the folder and said so.
stat -c %Y "$INF" >"$W/.update-timestamp"

# Games with Proton (umu-launcher). A fake umu-run notes its command, WINEPREFIX, GAMEID, PROTON_USE_WINED3D and
# working folder; "createprefix" makes drive_c like the real one. Each game gets its own folder in BUGOS_GAMES_DIR,
# and a game that started is remembered: a double-click then goes to Proton by itself.
G="$TMP/games"
export BUGOS_GAMES_DIR="$G"
nep umu-run 'echo "$* | $WINEPREFIX | $GAMEID | ${PROTON_USE_WINED3D-} | $PWD" >>"'"$TMP"'/umu"
if [ "$1" = createprefix ]; then
    # The real one takes minutes: the window that says so is there long before it ends, also on a busy computer.
    [ -z "${DISPLAY:-}" ] || for _i in $(seq 200); do grep -qx bezig "'"$TMP"'/dialogen" && break; sleep 0.05; done
    mkdir -p "$WINEPREFIX/drive_c"; mkdir -p "$HOME/.local/share/umu"; exit 0
fi
[ -f "'"$TMP"'/umu-faalt" ] && exit 1; exit 0'
nep vulkaninfo 'echo "deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU"'
nep bugos-files 'echo "$*" >"'"$TMP"'/files"'
nep wine 'echo gestart >"'"$TMP"'/wine-gestart"; exit 1'
rm -rf "$TMP/thuis/.local/share/umu" "$G" "$TMP/umu" "$TMP/nee"
mkdir -p "$TMP/spellen/Hollow Quest"
program "$TMP/spellen/Hollow Quest/HollowQuest.exe" "$TMP/spellen/Hollow Quest/launcher.exe"
: >"$TMP/dialogen"
rm -f "$TMP/wine-gestart"
code="$(DISPLAY=:0 HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=en_US.UTF-8 bash "$TMP/exe" --game "$TMP/spellen/Hollow Quest/HollowQuest.exe" >/dev/null 2>&1; echo $?)"
klopt '[ "$code" = 0 ] && [ -d "$G/HollowQuest/drive_c" ] && grep -q "^createprefix | $G/HollowQuest | umu-default" "$TMP/umu" && grep -q "HollowQuest.exe | $G/HollowQuest | umu-default |  | $TMP/spellen/Hollow Quest$" "$TMP/umu" && [ ! -e "$TMP/wine-gestart" ]' \
    "--game: its own game folder, prepared with umu-run createprefix, then started with Proton from the game's folder ($code)"
klopt 'grep -q "about 1 GB" "$TMP/dialogen" && grep -qx "bezig" "$TMP/dialogen"' \
    "--game the very first time: a BugOS window says Proton is downloaded (about 1 GB)"
klopt 'grep -qF "$TMP/spellen/Hollow Quest/HollowQuest.exe	$G/HollowQuest" "$TMP/thuis/.local/share/bugos/games.list"' \
    "--game: BugOS remembers the game and its folder (games.list)"
: >"$TMP/umu"
: >"$TMP/dialogen"
DISPLAY=:0 draai "$TMP/spellen/Hollow Quest/HollowQuest.exe" >/dev/null
klopt '[ "$(wc -l <"$TMP/umu")" = 1 ] && grep -q "HollowQuest.exe | $G/HollowQuest" "$TMP/umu" && [ ! -e "$TMP/wine-gestart" ] && ! grep -q "about 1 GB\|ongeveer 1 GB" "$TMP/dialogen"' \
    "A remembered game: a double-click starts it with Proton again, without preparing it again"
# A general name (launcher.exe): the folder name instead.
: >"$TMP/umu"
draai_game() { HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=en_US.UTF-8 bash "$TMP/exe" --game "$1" >/dev/null 2>&1; echo $?; }
draai_game "$TMP/spellen/Hollow Quest/launcher.exe" >/dev/null
klopt '[ -d "$G/Hollow Quest/drive_c" ] && grep -q "launcher.exe | $G/Hollow Quest |" "$TMP/umu"' \
    "launcher.exe: the game folder is named after its folder (Hollow Quest), not 'launcher'"
# No Vulkan on a graphics card (a VM): DirectX via OpenGL (PROTON_USE_WINED3D).
nep vulkaninfo 'echo "deviceType = PHYSICAL_DEVICE_TYPE_CPU"'
: >"$TMP/umu"
draai "$TMP/spellen/Hollow Quest/HollowQuest.exe" >/dev/null
klopt 'grep -q "HollowQuest.exe | $G/HollowQuest | umu-default | 1 |" "$TMP/umu"' \
    "Only software Vulkan (a VM): Proton gets PROTON_USE_WINED3D=1"
nep vulkaninfo 'echo "deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU"'
# --wine: the normal way again, and the game is forgotten.
: >"$TMP/umu"
rm -f "$TMP/wine-gestart"
nep wine 'echo gestart >"'"$TMP"'/wine-gestart"; exit 0'
HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" bash "$TMP/exe" --wine "$TMP/spellen/Hollow Quest/HollowQuest.exe" >/dev/null 2>&1
klopt '[ -e "$TMP/wine-gestart" ] && [ ! -s "$TMP/umu" ] && ! grep -q "HollowQuest.exe" "$TMP/thuis/.local/share/bugos/games.list"' \
    "--wine: starts with Wine and forgets the game"
# An installer: the game lands in its game folder; Files shows it, the installer itself is not remembered. An .exe
# inside a game folder then goes to Proton by itself, with that folder.
program "$TMP/setup_starfall_1.2.exe"
: >"$TMP/umu"
rm -f "$TMP/files"
code="$(draai_game "$TMP/setup_starfall_1.2.exe")"
# bugos-exe opens Files in the background and exits: give the fake a moment (slower in the image).
for _ in $(seq 50); do [ -s "$TMP/files" ] && break; sleep 0.1; done
klopt '[ "$code" = 0 ] && [ -d "$G/setup_starfall_1.2/drive_c" ] && grep -q "$G/setup_starfall_1.2/drive_c" "$TMP/files" 2>/dev/null && ! grep -q "setup_starfall" "$TMP/thuis/.local/share/bugos/games.list"' \
    "A game installer: its game folder opens in Files, the installer is not remembered ($code)"
mkdir -p "$G/setup_starfall_1.2/drive_c/GOG Games/Starfall"
program "$G/setup_starfall_1.2/drive_c/GOG Games/Starfall/Starfall.exe"
: >"$TMP/umu"
draai "$G/setup_starfall_1.2/drive_c/GOG Games/Starfall/Starfall.exe" >/dev/null
klopt 'grep -q "Starfall.exe | $G/setup_starfall_1.2 |" "$TMP/umu" && [ "$(wc -l <"$TMP/umu")" = 1 ]' \
    "An .exe in a game folder: a double-click starts it with Proton, in that folder"
nep wine 'echo gestart >"'"$TMP"'/wine-gestart"; exit 1'
# The game stops right away with an error: an honest message (anti-cheat), not "remembered".
touch "$TMP/umu-faalt"
program "$TMP/spellen/Kapot.exe" "$TMP/spellen/Offline.exe"
: >"$TMP/dialogen"
code="$(draai_game "$TMP/spellen/Kapot.exe")"
klopt '[ "$code" = 1 ] && grep -q "did not start with Proton either" "$TMP/dialogen" && grep -q "anti-cheat" "$TMP/dialogen" && ! grep -q "Kapot.exe" "$TMP/thuis/.local/share/bugos/games.list"' \
    "A game that does not start with Proton: says so honestly (anti-cheat), and is not remembered ($code)"
rm -f "$TMP/umu-faalt"
# Preparing fails without internet (umu-run could not download Proton): says that internet is needed; no half folder.
rm -rf "$TMP/thuis/.local/share/umu"
nep umu-run 'echo "urlopen error [Errno -3] Temporary failure in name resolution" >&2; exit 1'
: >"$TMP/dialogen"
code="$(draai_game "$TMP/spellen/Offline.exe")"
klopt '[ "$code" = 1 ] && grep -q "Is there internet" "$TMP/dialogen" && [ ! -e "$G/Offline" ]' \
    "Preparing without internet: 'Is there internet?', and no half game folder left behind ($code)"
# Wine fails right away on an .exe that is no installer: BugOS first offers Proton. Yes: started with Proton.
nep umu-run 'echo "$* | $WINEPREFIX" >>"'"$TMP"'/umu"; [ "$1" = createprefix ] && mkdir -p "$WINEPREFIX/drive_c" "$HOME/.local/share/umu"; exit 0'
nep bugos-vraag 'printf "%s\n" "$@" >>"'"$TMP"'/dialogen"; [ -f "'"$TMP"'/nee" ] && exit 1; exit 0'
program "$TMP/spellen/Retro.exe"
: >"$TMP/dialogen"
: >"$TMP/umu"
draai "$TMP/spellen/Retro.exe" >/dev/null
klopt 'grep -q "Is het een game" "$TMP/dialogen" && grep -q "Retro.exe | $G/Retro" "$TMP/umu"' \
    "Wine fails right away: BugOS offers Proton, and Yes starts the game with Proton"
touch "$TMP/nee"
: >"$TMP/umu"
rm -f "$TMP/bugos-windows"
draai "$TMP/spellen/Kapot.exe" >/dev/null
klopt '[ ! -s "$TMP/umu" ] && [ ! -e "$TMP/bugos-windows" ]' "Wine fails, No to Proton (and No to the Microsoft component): nothing is started"
rm -f "$TMP/nee"
# Wine hangs while the program starts (container test 2026-12-14, MobaXterm 26.7 on Wine 11.22: a deadlock on the
# loader lock; Task Manager shows the program but its window never comes). A fake Wine says what the real one says and
# keeps a process running that is named after the program's Windows path (winepath -w), like Wine does. What it says
# depends on gedrag-<name>: "vast" (the default) is a real deadlock: the same thread times out on the same lock owner
# again later (real Wine: 65 s later; here 2.5 s, with BUGOS_EXE_HANG_CONFIRM=2). "traag" is a healthy program that
# only waited once (a slow DLL), "anders" two different waits, "snel" the same wait twice right after each other.
# A second start of the same name ("wacht") says nothing and just waits, like a second MobaXterm next to a stuck one.
# duur-<name>: how long the program runs. A stuck one stays: on a busy computer 30 seconds were over before the next step.
printf '%s\n' '0120:err:sync:RtlpWaitForCriticalSection section 7B0E1300 "dlls/ntdll/loader.c: loader_section" wait timed out in thread 0120, blocked by 0164, retrying (60 sec)' >"$TMP/L1"
printf '%s\n' '0168:err:sync:RtlpWaitForCriticalSection section 7B0E1300 "dlls/ntdll/loader.c: loader_section" wait timed out in thread 0168, blocked by 0170, retrying (60 sec)' >"$TMP/L2"
nep wine 'if [ "$1" = start ]; then
n="$(basename "$4")"; d="'"$TMP"'"
echo "$n" >>"$d/starts"
if [ -e "$d/gestart-$n" ]; then g=wacht; else g="$(cat "$d/gedrag-$n" 2>/dev/null || echo vast)"; touch "$d/gestart-$n"; fi
(exec -a "$(winepath -w "$4")" sleep "$(cat "$d/duur-$n" 2>/dev/null || echo 300)") & p=$!
echo "$p" >"$d/vast-pid"; echo "$p" >>"$d/pids-$n"
case "$g" in
vast) cat "$d/L1" >&2; sleep 2.5; cat "$d/L1" >&2 ;;
traag) cat "$d/L1" >&2 ;;
anders) cat "$d/L1" >&2; sleep 2.5; cat "$d/L2" >&2 ;;
snel) cat "$d/L1" "$d/L1" >&2 ;;
esac
wait "$p"; exit $?
fi; exit 0'
cp "$TMP/bin/wine" "$TMP/bin/wine.vast"
export BUGOS_EXE_HANG_CONFIRM=2
mkdir -p "$TMP/vast"
EXELOG="$TMP/thuis/.cache/bugos/exe.log"
# Is the fake stuck program still running? A stopped one can stay a zombie for a moment (kill -0 still works on it).
leeft() { ps -o stat= -p "$1" 2>/dev/null | grep -qv Z; }
# A fresh start: no programs of an earlier test, nothing remembered.
opnieuw() {
    local p
    while read -r p; do kill -9 "$p" 2>/dev/null; done < <(cat "$TMP"/pids-* 2>/dev/null)
    rm -f "$TMP"/gestart-* "$TMP"/pids-* "$TMP"/duur-* "$TMP"/gedrag-* "$TMP/starts" "$TMP/nee"
    rm -rf "$TMP/thuis/.cache/bugos/stuck"
    : >"$TMP/dialogen"
    : >"$TMP/umu"
}
draai_en() { timeout 300 bash -c 'HOME="$1/thuis" PATH="$1/bin:$PATH" LANG=en_US.UTF-8 bash "$1/exe" "$2" >/dev/null 2>&1; echo $?' _ "$TMP" "$1"; }
MOBA="$TMP/vast/MobaXterm_Personal_26.7.exe"
program "$MOBA" "$TMP/vast/Traag.exe" "$TMP/vast/TweeWachten.exe" "$TMP/vast/Snel.exe" "$TMP/vast/Ander.exe"
opnieuw
begin=$SECONDS
code="$(draai_en "$MOBA")"
sleep 0.5
klopt 'grep -q "got stuck while starting" "$TMP/dialogen" && grep -q "Task Manager" "$TMP/dialogen" && grep -q "MobaXterm_Personal_26.7.exe | $G/MobaXterm_Personal_26.7" "$TMP/umu" && ! leeft "$(cat "$TMP/vast-pid")"' \
    "Wine hangs while starting: BugOS says so, stops the stuck program and starts it with Proton ($code, $((SECONDS - begin)) s)"
klopt 'grep -q "Wine is stuck (deadlock, the same wait timed out twice): .*loader_section" "$EXELOG" && grep -q "the user chose Proton" "$EXELOG" && grep -q "watching whether the program is stuck" "$EXELOG"' \
    "Wine hangs: the diagnostic log has Wine's deadlock message and what the user chose"
# No: keep waiting; BugOS asks only once and stops nothing (here the program then ends by itself).
opnieuw
touch "$TMP/nee"
echo 6 >"$TMP/duur-MobaXterm_Personal_26.7.exe"
code="$(timeout 60 bash -c 'HOME="$1/thuis" PATH="$1/bin:$PATH" bash "$1/exe" --wine "$2" >/dev/null 2>&1; echo $?' _ "$TMP" "$MOBA")"
klopt '[ "$code" = 0 ] && [ "$(grep -c "vastgelopen\|got stuck" "$TMP/dialogen")" = 1 ] && [ ! -s "$TMP/umu" ] && grep -q "keeps waiting" "$EXELOG"' \
    "Wine hangs, No: BugOS keeps waiting, asks once and stops nothing ($code)"
# Review 2026-12-15: a healthy program whose DLL starts slowly also gets one "wait timed out" from Wine (after 5 s).
# That is no deadlock: no question (its main button would stop a working program), only a note that it starts slowly.
opnieuw
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"'
rm -f "$TMP/meldingen"
echo traag >"$TMP/gedrag-Traag.exe"
echo 4 >"$TMP/duur-Traag.exe"
code="$(draai_en "$TMP/vast/Traag.exe")"
klopt '[ "$code" = 0 ] && grep -qx Traag.exe "$TMP/starts" && ! grep -q "vastgelopen\|got stuck" "$TMP/dialogen" && [ ! -s "$TMP/umu" ] && grep -q "is starting slowly.*BugOS tells you" "$TMP/meldingen" 2>/dev/null && ! grep -q "Wine is stuck" "$EXELOG"' \
    "A healthy program that waited once for a slow DLL: no 'got stuck' question, only 'is starting slowly' ($code)"
nep notify-send 'exit 0'
opnieuw
echo anders >"$TMP/gedrag-TweeWachten.exe"
echo 4 >"$TMP/duur-TweeWachten.exe"
code="$(draai_en "$TMP/vast/TweeWachten.exe")"
klopt '[ "$code" = 0 ] && grep -qx TweeWachten.exe "$TMP/starts" && ! grep -q "vastgelopen\|got stuck" "$TMP/dialogen" && [ ! -s "$TMP/umu" ]' \
    "Two different slow waits (other threads, other lock owners): no 'got stuck' question ($code)"
opnieuw
echo snel >"$TMP/gedrag-Snel.exe"
echo 4 >"$TMP/duur-Snel.exe"
code="$(draai_en "$TMP/vast/Snel.exe")"
klopt '[ "$code" = 0 ] && grep -qx Snel.exe "$TMP/starts" && ! grep -q "vastgelopen\|got stuck" "$TMP/dialogen" && [ ! -s "$TMP/umu" ]' \
    "The same wait twice right after each other (not Wine's 65 s retry): no 'got stuck' question ($code)"
# A program that works is left alone: no question, even when Wine reports other errors.
nep wine '[ "$1" = start ] && echo "0124:err:ole:CoGetClassObject class not registered" >&2; exit 0'
: >"$TMP/dialogen"
draai "$MOBA" >/dev/null
klopt '! grep -q "vastgelopen\|got stuck" "$TMP/dialogen"' "A program with other Wine errors: no 'got stuck' question"

# Without umu-run (an older BugOS): no Proton question, and --game says it is not set up.
rm -f "$TMP/bin/umu-run"
nep wine 'echo gestart >"'"$TMP"'/wine-gestart"; exit 1'
: >"$TMP/dialogen"
draai "$TMP/spellen/Kapot.exe" >/dev/null
klopt '! grep -q "Is het een game" "$TMP/dialogen"' "Without umu-run: no Proton question"
code="$(draai_game "$TMP/spellen/Kapot.exe")"
klopt '[ "$code" = 1 ] && grep -q "not set up on this computer yet" "$TMP/dialogen"' "Without umu-run: --game says it is not set up ($code)"
unset BUGOS_GAMES_DIR
# Wine hangs without umu-run: BugOS offers to stop the stuck program; Yes stops it.
cp "$TMP/bin/wine.vast" "$TMP/bin/wine"
opnieuw
code="$(draai_en "$MOBA")"
sleep 0.5
klopt '[ "$code" = 1 ] && grep -q "Do you want to stop it" "$TMP/dialogen" && ! grep -q Proton "$TMP/dialogen" && ! leeft "$(cat "$TMP/vast-pid")"' \
    "Wine hangs without umu-run: BugOS offers to stop it, and Yes stops the stuck program ($code)"

# Review 2026-12-15: the user chose No (keep waiting), and then opens the same program again, because nothing shows.
# A second copy would wait for the stuck one, without any message. BugOS asks first; No starts no second copy.
opnieuw
touch "$TMP/nee"
timeout 300 bash -c 'HOME="$1/thuis" PATH="$1/bin:$PATH" LANG=en_US.UTF-8 bash "$1/exe" "$2" >"$1/eerste-code" 2>&1; echo $? >"$1/eerste-code"' _ "$TMP" "$MOBA" &
EERSTE=$!
for _ in $(seq 100); do grep -q "keeps waiting" "$EXELOG" 2>/dev/null && break; sleep 0.1; done
oud="$(cat "$TMP/vast-pid")"
: >"$TMP/dialogen"
code="$(draai_en "$MOBA")"
klopt '[ "$code" = 0 ] && grep -q "still stuck from last time" "$TMP/dialogen" && [ "$(grep -c MobaXterm "$TMP/starts")" = 1 ] && leeft "$oud"' \
    "Opened again while still stuck (No before): BugOS asks first; No starts no second, invisible copy ($code)"
# Yes: the stuck one is stopped and the program starts again. The first run (it was still waiting for the stuck
# program) then ends without a "does not work" message.
rm -f "$TMP/nee"
echo 2 >"$TMP/duur-MobaXterm_Personal_26.7.exe"
: >"$TMP/dialogen"
code="$(draai_en "$MOBA")"
wait "$EERSTE"
klopt '[ "$code" = 0 ] && grep -q "still stuck from last time" "$TMP/dialogen" && ! leeft "$oud" && [ "$(grep -c MobaXterm "$TMP/starts")" = 2 ] && ! grep -q "does not work\|did not start" "$TMP/dialogen" && grep -q "stopped by BugOS because it was stuck" "$EXELOG"' \
    "Opened again while still stuck, Yes: the stuck copy is stopped, the program starts again, no 'does not work' ($code, first run $(cat "$TMP/eerste-code"))"
# A second copy started before BugOS knew the first was stuck (it waits for the first, without Wine messages): Yes
# to the first run's question stops both, and the second run then says nothing.
opnieuw
timeout 300 bash -c 'HOME="$1/thuis" PATH="$1/bin:$PATH" LANG=en_US.UTF-8 bash "$1/exe" "$2" >/dev/null 2>&1' _ "$TMP" "$MOBA" &
EERSTE=$!
sleep 0.5
code="$(draai_en "$MOBA")"
wait "$EERSTE"
klopt '[ "$code" = 1 ] && [ "$(grep -c "got stuck" "$TMP/dialogen")" = 1 ] && ! grep -q "does not work\|did not start" "$TMP/dialogen" && [ "$(wc -l <"$TMP/pids-MobaXterm_Personal_26.7.exe")" = 2 ] && ! leeft "$(head -1 "$TMP/pids-MobaXterm_Personal_26.7.exe")" && ! leeft "$(tail -1 "$TMP/pids-MobaXterm_Personal_26.7.exe")"' \
    "A second copy started before the hang was known: Yes stops both, and the second run says nothing ($code)"

# Review 2026-12-15: another Windows program started while one is still starting must not move the first one's log
# away (exe.log -> exe.log.1): the first one's hang is still seen, and all of its lines stay in one file. The next
# start when nothing runs moves the log as before.
opnieuw
rm -rf "$TMP/thuis/.cache/bugos"
touch "$TMP/nee"
echo 6 >"$TMP/duur-MobaXterm_Personal_26.7.exe"
echo geen >"$TMP/gedrag-Ander.exe"
echo 0.2 >"$TMP/duur-Ander.exe"
timeout 300 bash -c 'HOME="$1/thuis" PATH="$1/bin:$PATH" LANG=en_US.UTF-8 bash "$1/exe" "$2" >/dev/null 2>&1' _ "$TMP" "$MOBA" &
EERSTE=$!
sleep 1
code="$(draai_en "$TMP/vast/Ander.exe")"
wait "$EERSTE"
klopt '[ "$code" = 0 ] && [ "$(grep -c "got stuck" "$TMP/dialogen")" = 1 ] && grep -q "\] start: MobaXterm" "$EXELOG" && grep -q "\] start: Ander.exe" "$EXELOG" && grep -q "Wine is stuck" "$EXELOG" && grep -q "other runs still going" "$EXELOG" && ! grep -q MobaXterm "$EXELOG.1" 2>/dev/null' \
    "Two Windows programs at once: the first one's hang is still seen, and both stay in exe.log ($code)"
draai "$TMP/vast/Ander.exe" >/dev/null
klopt 'grep -q "Wine is stuck" "$EXELOG.1" && grep -q "start: Ander.exe" "$EXELOG.1" && ! grep -q MobaXterm "$EXELOG"' \
    "The next start when no other run is going: the log of both is kept in exe.log.1"
unset BUGOS_EXE_HANG_CONFIRM

# --- .msi, and after an installer is done (VM test 2026-12, MobaXterm) ---
# A fake msiexec (wine msiexec /i FILE /lie LOG) writes its log, and like winemenubuilder the starters of the program in
# the start menu (with its uninstaller) and on the desktop. A fake kioclient notes what is opened; a fake pgrep says
# whether the program already runs (file "draait") and never sees winemenubuilder.
M="$TMP/msi-data"
export XDG_DATA_HOME="$M" XDG_CACHE_HOME="$TMP/msi-cache"
nep xdg-user-dir 'echo "'"$TMP"'/thuis/Desktop"'
nep kioclient 'echo "$*" >"'"$TMP"'/kioclient"'
nep pgrep 'case "$*" in *winemenubuilder*) exit 1 ;; esac; [ -f "'"$TMP"'/draait" ]'
nep notify-send 'echo "$*" >>"'"$TMP"'/meldingen"'
starter() {   # starter FILE NAME EXE: a .desktop like the ones Wine writes
    mkdir -p "$(dirname "$1")"
    printf '[Desktop Entry]\nName=%s\nExec=env "WINEPREFIX=%s" wine "C:\\\\\\\\x.lnk"\nType=Application\nStartupWMClass=%s\n' \
        "$2" "$TMP/thuis/.local/share/bugos/windows" "$3" >"$1"
}
export -f starter
export TMP
# WINE_DUUR, MSI_DUUR: how long the program or the installer runs (after the starters). WINE_TRAAG: msiexec prints
# Wine's loader-lock timeout once (a slow start). The msiexec log names the .msi, so a test can tell whose it is.
nep wine 'echo "$*" >>"'"$TMP"'/wine-gestart"
if [ "$1" != msiexec ]; then [ "$1" = start ] && sleep "${WINE_DUUR:-0}"; exit "${WINE_CODE:-0}"; fi
[ "$4" = /lie ] && printf "MSI (s) Note: 1: 2205\nProduct: %s -- Error 1603.\nAction ended: INSTALL. Return value %s.\n" "$(basename "$3")" "${MSI_UITKOMST:-1}" >"$5"
[ -n "${WINE_TRAAG:-}" ] && { cat "$TMP/L1" >&2; sleep 2.5; }
[ -f "$TMP/geen-starters" ] && { sleep "${MSI_DUUR:-0}"; exit "${MSI_CODE:-0}"; }
P="$XDG_DATA_HOME/applications/wine/Programs/Bug Tool"
starter "$P/Bug Tool.desktop" "Bug Tool" bugtool.exe
starter "$P/Uninstall Bug Tool.desktop" "Uninstall Bug Tool" unins000.exe
starter "$TMP/thuis/Desktop/Bug Tool.desktop" "Bug Tool" bugtool.exe
sleep "${MSI_DUUR:-0}"
exit "${MSI_CODE:-0}"'
draai_en() { HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=en_US.UTF-8 bash "$TMP/exe" "$1" >/dev/null 2>&1; echo $?; }
opnieuw() { rm -rf "$M" "$TMP/thuis/Desktop" "$TMP/kioclient" "$TMP/wine-gestart" "$TMP/meldingen" "$TMP/draait" "$TMP/nee" "$TMP/geen-starters" "$TMP/bugos-windows" "$TMP/msi-cache/bugos/exe.log"; : >"$TMP/dialogen"; }
# A run's own temporary files (mktemp) land here, to see that none stay behind.
export TMPDIR="$TMP/tmpdir" XDG_RUNTIME_DIR="$TMP/run"
mkdir -p "$TMPDIR" "$XDG_RUNTIME_DIR"
RUNS="$TMP/msi-cache/bugos/exe.runs"
# Nothing of finished runs is left: no entry in the run registry, no temporary files, no .msi log of a run.
niets_over() { [ -z "$(find "$RUNS" "$TMPDIR" "$XDG_RUNTIME_DIR" -mindepth 1 2>/dev/null)" ] && [ -z "$(find "$TMP/msi-cache/bugos" -name 'msi-[0-9]*.log')" ]; }
msi "$TMP/BugTool-1.2.msi"

opnieuw
code="$(draai_en "$TMP/BugTool-1.2.msi")"
klopt '[ "$code" = 0 ] && grep -q "^msiexec /i $TMP/BugTool-1.2.msi /lie $TMP/msi-cache/bugos/msi-[0-9]*\.log$" "$TMP/wine-gestart" && grep -q "BugTool-1.2.msi -- Error" "$TMP/msi-cache/bugos/msi-last.log"' \
    ".msi: started with msiexec /i and its own log for this run, kept as ~/.cache/bugos/msi-last.log ($code)"
klopt 'grep -qx "vraag" "$TMP/dialogen" && grep -qF "\"Bug Tool\" is installed. You find it in the start menu." "$TMP/dialogen" && grep -qF "open \"Bug Tool\" now?" "$TMP/dialogen"' \
    ".msi installed: BugOS says it is in the start menu and asks to open it (a .msi without a UI showed nothing)"
klopt '[ "$(cat "$TMP/kioclient" 2>/dev/null)" = "exec $M/applications/wine/Programs/Bug Tool/Bug Tool.desktop" ]' \
    ".msi installed, Yes: the program's start-menu starter is opened (not its uninstaller, not the desktop copy)"
klopt 'niets_over' \
    ".msi installed, Yes (exec kioclient): the run leaves no registry entry, temporary files or .msi log behind"
klopt 'grep -q "start: BugTool-1.2.msi" "$TMP/msi-cache/bugos/exe.log" && grep -q "end: BugTool-1.2.msi code=0" "$TMP/msi-cache/bugos/exe.log" && grep -q "new starters: .*Uninstall Bug Tool.desktop" "$TMP/msi-cache/bugos/exe.log" && grep -q "open: .*Programs/Bug Tool/Bug Tool.desktop" "$TMP/msi-cache/bugos/exe.log"' \
    "exe.log: the start, the exit code, the new starters and what was opened"

opnieuw
touch "$TMP/nee"
draai_en "$TMP/BugTool-1.2.msi" >/dev/null
klopt 'grep -qF "is installed" "$TMP/dialogen" && [ ! -e "$TMP/kioclient" ]' ".msi installed, No: nothing is opened"

# An installer that starts the program itself at "Finish": no question, only a notification.
opnieuw
touch "$TMP/draait"
draai_en "$TMP/BugTool-1.2.msi" >/dev/null
klopt '! grep -qx "vraag" "$TMP/dialogen" && grep -qF "\"Bug Tool\" is installed" "$TMP/meldingen" && [ ! -e "$TMP/kioclient" ]' \
    ".msi installed and the program already runs: a notification, no question to open it again"

# A .msi that worked but asks for a restart: msiexec 3010 (ERROR_SUCCESS_REBOOT_REQUIRED) arrives as 194, 1641 as 105.
# Installed, so the after-install question, not "does not work on BugOS" (review 2026-12, a ScheduleReboot .msi).
for herstart in 194 105; do
    opnieuw
    code="$(MSI_CODE=$herstart draai_en "$TMP/BugTool-1.2.msi")"
    klopt '[ "$code" = 0 ] && ! grep -qF "does not work" "$TMP/dialogen" && grep -qF "\"Bug Tool\" is installed. You find it in the start menu." "$TMP/dialogen" && [ "$(cat "$TMP/kioclient" 2>/dev/null)" = "exec $M/applications/wine/Programs/Bug Tool/Bug Tool.desktop" ]' \
        ".msi that asks for a restart (code $herstart): installed, asks to open it, no 'does not work' ($code)"
    klopt 'grep -q "end: BugTool-1.2.msi code=$herstart" "$TMP/msi-cache/bugos/exe.log" && grep -q "restart requested (code $herstart" "$TMP/msi-cache/bugos/exe.log"' \
        "exe.log: the restart code and that it counts as installed ($herstart)"
done
# The same for an .exe installer (VC_redist.x64.exe gives 3010), but not for a program that is no installer.
opnieuw
touch "$TMP/geen-starters"
program "$TMP/VC_redist.x64.exe"
code="$(WINE_CODE=194 draai_en "$TMP/VC_redist.x64.exe")"
klopt '[ "$code" = 0 ] && ! grep -qF "does not work" "$TMP/dialogen"' \
    "VC_redist.x64.exe that asks for a restart (194): no 'does not work' ($code)"
opnieuw
touch "$TMP/geen-starters" "$TMP/nee"
code="$(WINE_CODE=194 draai_en "$TMP/spel.exe")"
klopt '[ "$code" = 1 ] && grep -qF "does not work" "$TMP/dialogen"' \
    "A plain .exe that stops with 194: still the 'does not work' help ($code)"

# The real check (not the fake): pgrep on the Windows path of the .exe, and not on itself or on a similar name.
sed -n '/^draait_al()/,/^}/p' "$ROOT/system_files/usr/bin/bugos-exe" >"$TMP/draait.sh"
starter "$TMP/echt.desktop" "Bug Tool" "BugTool.exe"
klopt '! PATH="/usr/bin:/bin" bash -c ". \"\$1\"; draait_al \"\$2\"" _ "$TMP/draait.sh" "$TMP/echt.desktop"' \
    "draait_al: a program that does not run is not found (not even its own pgrep)"
cp "$(command -v sleep)" "$TMP/BugTool.exe"
(exec -a 'C:\Program Files\Bug\BugTool.exe' "$TMP/BugTool.exe" 30) &
SLAAP=$!
sleep 0.3
klopt 'PATH="/usr/bin:/bin" bash -c ". \"\$1\"; draait_al \"\$2\"" _ "$TMP/draait.sh" "$TMP/echt.desktop"' \
    "draait_al: a running C:\\...\\BugTool.exe is found (not case-sensitive)"
kill "$SLAAP" 2>/dev/null; wait "$SLAAP" 2>/dev/null

# Which starter is the program: the one named in the installer's file name, not its website or manual.
sed -n '/^hoofd_starter()/,/^}/p;/^starter_naam()/p' "$ROOT/system_files/usr/bin/bugos-exe" >"$TMP/hoofd.sh"
mkdir -p "$TMP/hs/apps"
starter "$TMP/hs/apps/MobaXterm.desktop" "MobaXterm" mobaxterm.exe
starter "$TMP/hs/apps/MobaXterm website.desktop" "MobaXterm website" x.exe
starter "$TMP/hs/apps/Bonus.desktop" "Bonus" bonus.exe
starter "$TMP/hs/MobaXterm.desktop" "MobaXterm" mobaxterm.exe
hoofd() { NAAM="$1" APPS_WINE="$TMP/hs/apps" bash -c '. "$1"; printf "%s\n" "${@:2}" | hoofd_starter' _ "$TMP/hoofd.sh" "${@:2}"; }
klopt '[ "$(hoofd MobaXterm_installer_26.7.msi "$TMP/hs/apps/Bonus.desktop" "$TMP/hs/apps/MobaXterm website.desktop" "$TMP/hs/MobaXterm.desktop" "$TMP/hs/apps/MobaXterm.desktop")" = "$TMP/hs/apps/MobaXterm.desktop" ]' \
    "The program among the new starters: named in the installer's name, in the start menu, not its website"
klopt '[ -z "$(hoofd setup.msi "$TMP/hs/apps/MobaXterm website.desktop")" ]' "Only a website starter: no program to offer"

# A .msi that adds nothing to the start menu (a repair, or a program without shortcuts): a notification, no question.
opnieuw
touch "$TMP/geen-starters"
code="$(draai_en "$TMP/BugTool-1.2.msi")"
klopt '[ "$code" = 0 ] && ! grep -qx "vraag" "$TMP/dialogen" && grep -qF "\"BugTool-1.2.msi\" is done" "$TMP/meldingen"' \
    ".msi without new starters: a notification that it is done ($code)"
# A plain program (no installer) that stops normally: BugOS says nothing.
opnieuw
touch "$TMP/geen-starters"
draai_en "$TMP/spel.exe" >/dev/null
klopt '[ ! -s "$TMP/dialogen" ] && [ ! -e "$TMP/meldingen" ] && [ ! -e "$TMP/kioclient" ]' \
    "A plain .exe that stops normally: no message after it"

# The .msi of a zip, opened alone in Archives (MobaXterm: the .msi without its .dat) fails with 1603 (67): say to
# extract all. Its errors land in exe.log.
opnieuw
touch "$TMP/geen-starters"
U="$TMP/msi-cache/bugos-uitpakken/abc123"
mkdir -p "$U"
msi "$U/MobaXterm_installer_26.7.msi"
code="$(MSI_CODE=67 MSI_UITKOMST=3 draai_en "$U/MobaXterm_installer_26.7.msi")"
klopt '[ "$code" = 1 ] && grep -qx "fout" "$TMP/dialogen" && grep -qF "Extract all" "$TMP/dialogen"' \
    ".msi alone from a zip that fails: says to use 'Extract all' in Archives ($code)"
klopt 'grep -q "end: MobaXterm_installer_26.7.msi code=67" "$TMP/msi-cache/bugos/exe.log" && grep -q "msi: Action ended: INSTALL. Return value 3." "$TMP/msi-cache/bugos/exe.log"' \
    "A failing .msi: its errors from msi-last.log are in exe.log"
# With the files next to it (Extract all), the same failure is not blamed on the zip.
touch "$U/MobaXterm_installer.dat"
: >"$TMP/dialogen"
MSI_CODE=67 draai_en "$U/MobaXterm_installer_26.7.msi" >/dev/null
klopt '! grep -qF "Extract all" "$TMP/dialogen"' ".msi with its neighbour files: no 'Extract all' hint"

# Wait until a run in the background has started its program (at most 10 s).
gestart() { for _ in $(seq 100); do grep -q "\] start: $1 " "$TMP/msi-cache/bugos/exe.log" 2>/dev/null && return 0; sleep 0.1; done; }
# Review 2026-12-15: Windows programs run side by side. A plain program is open while a .msi installs (Yes opens the
# installed program). Closing the plain program later must not say "installed" for that program, nor open it again.
opnieuw
program "$TMP/spel.exe"
(WINE_DUUR=3 draai_en "$TMP/spel.exe" >"$TMP/eerste-code") &
EERSTE=$!
gestart spel.exe
code="$(draai_en "$TMP/BugTool-1.2.msi")"
klopt '[ "$code" = 0 ] && [ "$(grep -c "is installed" "$TMP/dialogen")" = 1 ] && [ -e "$TMP/kioclient" ]' \
    "A .msi installed while a plain program is open: asks once to open it ($code)"
rm -f "$TMP/kioclient"
wait "$EERSTE"
klopt '[ "$(cat "$TMP/eerste-code")" = 0 ] && [ "$(grep -c "is installed" "$TMP/dialogen")" = 1 ] && [ ! -e "$TMP/kioclient" ] && ! grep -qF "is installed" "$TMP/meldingen" 2>/dev/null && grep -q "starter already reported by another run" "$TMP/msi-cache/bugos/exe.log"' \
    "Then the plain program is closed: no 'installed' question or notification for the other program, nothing opened"
klopt 'niets_over' "Both runs at once: nothing of them is left behind"
# The other order: the plain program is closed while the installer still runs (its starters are already there). The
# plain program says nothing; the installer asks when it is done.
opnieuw
(WINE_DUUR=2 draai_en "$TMP/spel.exe" >"$TMP/eerste-code") &
EERSTE=$!
gestart spel.exe
code="$(MSI_DUUR=3 draai_en "$TMP/BugTool-1.2.msi")"
wait "$EERSTE"
klopt '[ "$code" = 0 ] && [ "$(cat "$TMP/eerste-code")" = 0 ] && [ "$(grep -c "is installed" "$TMP/dialogen")" = 1 ] && [ "$(cat "$TMP/kioclient" 2>/dev/null)" = "exec $M/applications/wine/Programs/Bug Tool/Bug Tool.desktop" ] && grep -q "starter left to another run that is still going" "$TMP/msi-cache/bugos/exe.log"' \
    "A plain program closed while a .msi still installs: only the installer asks, once ($code)"
# A reinstall of the same program later (a newer starter): asked again, although an earlier run reported the old one.
opnieuw
draai_en "$TMP/BugTool-1.2.msi" >/dev/null
(WINE_DUUR=4 draai_en "$TMP/spel.exe" >/dev/null) &
EERSTE=$!
gestart spel.exe
draai_en "$TMP/BugTool-1.2.msi" >/dev/null
draai_en "$TMP/BugTool-1.2.msi" >/dev/null
wait "$EERSTE"
klopt '[ "$(grep -c "is installed" "$TMP/dialogen")" = 3 ]' \
    "The same program installed again while another program is open: asked each time"

# Two .msi installs at the same time, one fails: its 'msi:' lines in exe.log come from its own msiexec log.
opnieuw
touch "$TMP/geen-starters"
msi "$TMP/Kapot.msi" "$TMP/Goed.msi"
(MSI_CODE=67 MSI_UITKOMST=3 MSI_DUUR=2 draai_en "$TMP/Kapot.msi" >/dev/null) &
EERSTE=$!
gestart Kapot.msi
code="$(draai_en "$TMP/Goed.msi")"
wait "$EERSTE"
KAPOT="$(grep "start: Kapot.msi" "$TMP/msi-cache/bugos/exe.log" | sed "s/.*\[\([0-9]*\)\].*/\1/")"
klopt '[ "$code" = 0 ] && grep -q "\[$KAPOT\]   msi: Product: Kapot.msi -- Error" "$TMP/msi-cache/bugos/exe.log" && ! grep -q "msi: Product: Goed.msi" "$TMP/msi-cache/bugos/exe.log" && grep -q "Kapot.msi -- Error" "$TMP/msi-cache/bugos/msi-last.log" && niets_over' \
    "Two .msi installs at once, one fails: exe.log has the errors of its own msiexec log, not the other one's"

# Review 2026-12-15: a .msi that starts slowly is watched like an .exe, but only an .exe gets the stuck question. So
# no promise that BugOS says when it gets stuck.
opnieuw
touch "$TMP/geen-starters"
code="$(WINE_TRAAG=1 draai_en "$TMP/BugTool-1.2.msi")"
klopt '[ "$code" = 0 ] && grep -q "is starting slowly" "$TMP/meldingen" && ! grep -q "BugOS tells you" "$TMP/meldingen"' \
    "A .msi that starts slowly: 'is starting slowly', without the promise that BugOS says when it gets stuck ($code)"

# A plain .exe that fails, Yes to "add a component" (exec bugos-windows, which stays open): nothing left behind, so
# it does not count as a running run.
opnieuw
touch "$TMP/geen-starters"
code="$(WINE_CODE=1 draai_en "$TMP/spel.exe")"
klopt '[ -s "$TMP/bugos-windows" ] && niets_over' \
    "A failing .exe, Yes opens Windows programs (exec): no registry entry or temporary files left behind ($code)"

# --- The install window: one calm window, unattended when the installer type allows it ---
# A fake window (bugos-install-window) notes every command it gets and answers like the real one: confirm with the
# answer in file "venster-keuze" (else install), done with the one in "venster-einde" (else done), error with done.
nep venster 'while IFS= read -r regel; do
printf "%s\n" "$regel" >>"'"$TMP"'/venster"
case "$regel" in
confirm*) cat "'"$TMP"'/venster-keuze" 2>/dev/null || echo install ;;
done*) cat "'"$TMP"'/venster-einde" 2>/dev/null || echo done ;;
error*) cat "'"$TMP"'/venster-fout" 2>/dev/null || echo done ;;
quit) exit 0 ;;
esac
done'
# A fake Wine that installs "Bug Tool": its starters, and its key in 'Programs and Features' (wine uninstaller
# --list). Unattended (/VERYSILENT, /qn) with file "stil-faalt": it accepts the switch but installs nothing.
nep wine 'echo "$*" >>"'"$TMP"'/wine-gestart"
[ "$1" = --version ] && { echo wine-11.0; exit 0; }
[ "$1" = start ] || [ "$1" = msiexec ] || [ "$1" = uninstaller ] || exit 0
[ "$1" = uninstaller ] && { [ -f "'"$TMP"'/geinstalleerd" ] && echo "{B0G-1}|||Bug Tool"; exit 0; }
case " $* " in *" /VERYSILENT "* | *" /qn "*) [ -f "'"$TMP"'/stil-faalt" ] && exit 0 ;; esac
[ -f "'"$TMP"'/geen-starters" ] && exit "${WINE_CODE:-0}"
P="$XDG_DATA_HOME/applications/wine/Programs/Bug Tool"
starter "$P/Bug Tool.desktop" "Bug Tool" bugtool.exe
starter "$P/Uninstall Bug Tool.desktop" "Uninstall Bug Tool" unins000.exe
touch "'"$TMP"'/geinstalleerd"
exit "${WINE_CODE:-0}"'
touch "$TMP/thuis/.local/share/bugos/windows/system.reg"
program "$TMP/BugTool-setup.exe" "$TMP/Other-setup.exe"
printf 'Inno Setup Setup Data (6.3.0)' >>"$TMP/BugTool-setup.exe"
vdraai() {
    timeout 60 bash -c 'HOME="$1/thuis" PATH="$1/bin:$PATH" LANG=en_US.UTF-8 DISPLAY=:0 BUGOS_INSTALL_WINDOW="$1/bin/venster" \
        bash "$1/exe" "${@:2}" >/dev/null 2>&1; echo $?' _ "$TMP" "$@"
}
vopnieuw() {
    opnieuw
    rm -f "$TMP/venster" "$TMP/venster-keuze" "$TMP/venster-einde" "$TMP/wine-gestart" "$TMP/geinstalleerd" \
        "$TMP/stil-faalt" "$M/bugos/windows-installs.json"
    : >"$TMP/meldingen"
}
REC="$M/bugos/windows-installs.json"
VLOG="$TMP/msi-cache/bugos/exe.log"

vopnieuw
echo open >"$TMP/venster-einde"
code="$(vdraai "$TMP/BugTool-setup.exe")"
klopt '[ "$code" = 0 ] && grep -q "^confirm.Install \"BugTool-setup.exe\"?" "$TMP/venster" && grep -q "^stage.1.Preparing" "$TMP/venster" && grep -q "^stage.2.Installing" "$TMP/venster" && grep -q "^stage.3.Adding to Start" "$TMP/venster" && grep -q "^done.\"Bug Tool\" is installed.You find it in Start..Open$" "$TMP/venster"' \
    "Install window: one confirm, the three stages, and Open at the end ($code)"
klopt 'grep -qx "start /wait /unix $TMP/BugTool-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-" "$TMP/wine-gestart" && [ "$(grep -c "BugTool-setup.exe" "$TMP/wine-gestart")" = 1 ]' \
    "Install window: an Inno Setup installer runs unattended (/VERYSILENT), once"
klopt '[ ! -s "$TMP/dialogen" ] && [ ! -s "$TMP/meldingen" ] && [ "$(cat "$TMP/kioclient" 2>/dev/null)" = "exec $M/applications/wine/Programs/Bug Tool/Bug Tool.desktop" ]' \
    "Install window: no other dialog or notification, and Open starts the program"
klopt 'python3 -c "import json,sys; e=json.load(open(sys.argv[1]))[\"{B0G-1}\"]; sys.exit(not (e[\"name\"]==\"Bug Tool\" and any(s.endswith(\"/Bug Tool.desktop\") for s in e[\"starters\"])))" "$REC" && niets_over' \
    "Install window: the install is recorded with its starters (for a clean uninstall), nothing left behind"

vopnieuw
touch "$TMP/stil-faalt"
code="$(vdraai "$TMP/BugTool-setup.exe")"
klopt '[ "$code" = 0 ] && [ "$(grep -c "BugTool-setup.exe" "$TMP/wine-gestart")" = 2 ] && grep -qx "start /wait /unix $TMP/BugTool-setup.exe" "$TMP/wine-gestart" && grep -q "^note.The installer needs your input" "$TMP/venster" && grep -q "unattended install of BugTool-setup.exe did not work" "$VLOG" && grep -q "^done.\"Bug Tool\" is installed" "$TMP/venster"' \
    "Install window: unattended installs nothing, then the installer's own window, once ($code)"

vopnieuw
echo custom >"$TMP/venster-keuze"
code="$(vdraai "$TMP/BugTool-setup.exe")"
klopt '[ "$code" = 0 ] && grep -qx "start /wait /unix $TMP/BugTool-setup.exe" "$TMP/wine-gestart" && [ "$(grep -c "BugTool-setup.exe" "$TMP/wine-gestart")" = 1 ] && grep -q "^note.Follow the steps in the installer" "$TMP/venster"' \
    "Install window: 'Choose options' opens the installer's own window, no switches ($code)"

vopnieuw
code="$(vdraai "$TMP/Other-setup.exe")"
klopt '[ "$code" = 0 ] && grep -q "^confirm" "$TMP/venster" && ! grep -q "^confirm.*Choose options" "$TMP/venster" && grep -qx "start /wait /unix $TMP/Other-setup.exe" "$TMP/wine-gestart"' \
    "Install window: an installer of unknown type gets no 'Choose options' and its own window ($code)"

vopnieuw
echo cancel >"$TMP/venster-keuze"
code="$(vdraai "$TMP/BugTool-setup.exe")"
klopt '[ "$code" = 0 ] && ! grep -q "BugTool-setup.exe" "$TMP/wine-gestart" 2>/dev/null && ! grep -q "^stage" "$TMP/venster" && niets_over' \
    "Install window: Cancel starts nothing and leaves nothing behind ($code)"

vopnieuw
code="$(vdraai --install "$TMP/BugTool-1.2.msi")"
klopt '[ "$code" = 0 ] && ! grep -q "^confirm" "$TMP/venster" && grep -q "^msiexec /i $TMP/BugTool-1.2.msi /qn /norestart /lie " "$TMP/wine-gestart" && grep -q "^done" "$TMP/venster"' \
    "Install window: --install (chosen in the Store) asks nothing; a .msi runs with msiexec /qn ($code)"

vopnieuw
touch "$TMP/geen-starters"
code="$(WINE_CODE=5 vdraai --install "$TMP/BugTool-setup.exe")"
klopt '[ "$code" = 1 ] && grep -q "^error.\"BugTool-setup.exe\" was not installed.A Microsoft component may be missing" "$TMP/venster" && [ ! -s "$TMP/dialogen" ] && grep -q "installer BugTool-setup.exe failed (code 5" "$VLOG"' \
    "Install window: a failed install is one short line in the window, the details in the log ($code)"

# B065: an old 16-bit installer that does not start: what it is, no Microsoft component.
vopnieuw
touch "$TMP/geen-starters"
{ printf 'MZ'; head -c 98 /dev/zero; } >"$TMP/Old-setup.exe"
code="$(WINE_CODE=5 vdraai "$TMP/Old-setup.exe")"
klopt '[ "$code" = 1 ] && grep -q "^error.\"Old-setup.exe\" was not installed.It is an old program for MS-DOS or Windows 3.1.$" "$TMP/venster" && [ ! -s "$TMP/dialogen" ]' \
    "B065: install window: an old 16-bit installer that does not start: one line that says what it is ($code)"
vopnieuw
touch "$TMP/geen-starters"
code="$(WINE_CODE=91 vdraai "$TMP/half.msi")"
klopt '[ "$code" = 1 ] && grep -q "^error.\"half.msi\" was not installed.\"half.msi\" is incomplete. Download the file again.$" "$TMP/venster" && [ ! -s "$TMP/dialogen" ]' \
    "B252: install window: half a download of an .msi: one line that says what is wrong with it ($code)"

# Windows apps in a virtual machine: with the VM set up, a failed install offers "Run in Windows" in its error, and a
# program that needs Windows itself (needs-windows.txt) is offered the VM before Wine. A fake bugos-windows-vm: ready
# when file "vm-klaar" exists, Photoshop needs Windows, run-file is noted.
nep bugos-windows-vm 'case "$1" in
ready) [ -f "'"$TMP"'/vm-klaar" ] ;;
needs-windows) case "$2" in *Photoshop*) exit 0 ;; esac; exit 1 ;;
run-file) echo "$*" >>"'"$TMP"'/vm-run" ;;
*) exit 2 ;;
esac'
touch "$TMP/vm-klaar"
vopnieuw
rm -f "$TMP/vm-run"
touch "$TMP/geen-starters"
echo action >"$TMP/venster-fout"
code="$(WINE_CODE=5 vdraai --install "$TMP/BugTool-setup.exe")"
klopt 'grep -q "^error.\"BugTool-setup.exe\" was not installed.It doesn.t work with Wine. You can run it in your Windows virtual machine..Run in Windows$" "$TMP/venster" && [ "$(cat "$TMP/vm-run" 2>/dev/null)" = "run-file $TMP/BugTool-setup.exe" ]' \
    "Windows VM: a failed install offers Run in Windows, and that runs it in the VM ($code)"
vopnieuw
rm -f "$TMP/vm-run" "$TMP/venster-fout" "$TMP/geen-starters"
program "$TMP/Photoshop_Setup.exe"
code="$(vdraai "$TMP/Photoshop_Setup.exe")"
klopt 'grep -q "^confirm.\"Photoshop_Setup.exe\" needs Windows.It runs in your Windows virtual machine, in its own window..Run in Windows.Try with Wine$" "$TMP/venster" && [ "$(cat "$TMP/vm-run" 2>/dev/null)" = "run-file $TMP/Photoshop_Setup.exe" ] && ! grep -q Photoshop "$TMP/wine-gestart" 2>/dev/null' \
    "Windows VM: a program that needs Windows is offered the VM first, and runs there, not in Wine ($code)"
vopnieuw
rm -f "$TMP/vm-run"
echo custom >"$TMP/venster-keuze"
code="$(vdraai "$TMP/Photoshop_Setup.exe")"
klopt '[ ! -e "$TMP/vm-run" ] && grep -q "Photoshop_Setup.exe" "$TMP/wine-gestart" 2>/dev/null' \
    "Windows VM: Try with Wine goes on with Wine ($code)"
vopnieuw
rm -f "$TMP/vm-run" "$TMP/vm-klaar"
code="$(vdraai "$TMP/Photoshop_Setup.exe")"
klopt '! grep -q "needs Windows" "$TMP/venster" 2>/dev/null && [ ! -e "$TMP/vm-run" ]' \
    "Windows VM: not set up, so no Windows question ($code)"
rm -f "$TMP/bin/bugos-windows-vm" "$TMP/Photoshop_Setup.exe"

vopnieuw
touch "$TMP/draait"
code="$(vdraai --install "$TMP/BugTool-setup.exe")"
klopt '[ "$code" = 0 ] && grep -q "^done.\"Bug Tool\" is installed.You find it in Start.$" "$TMP/venster" && [ ! -e "$TMP/kioclient" ]' \
    "Install window: an installer that opened its program itself ends with Done, no Open ($code)"
rm -f "$TMP/draait"

# Proton or Wine: an .exe that is a game (Unity next to it) starts with Proton by itself; when Proton fails right away,
# Wine after all. An installer stays with Wine.
nep umu-run 'echo "$* | $WINEPREFIX" >>"'"$TMP"'/umu"; [ "$1" = createprefix ] && { mkdir -p "$WINEPREFIX/drive_c" "$HOME/.local/share/umu"; exit 0; }; [ -f "'"$TMP"'/umu-faalt" ] && exit 1; exit 0'
export BUGOS_GAMES_DIR="$G"
mkdir -p "$TMP/auto/Galaxy"
program "$TMP/auto/Galaxy/Galaxy.exe"
touch "$TMP/auto/Galaxy/UnityPlayer.dll"
vopnieuw
rm -rf "$G/Galaxy"
code="$(draai_en "$TMP/auto/Galaxy/Galaxy.exe")"
klopt '[ "$code" = 0 ] && grep -q "Galaxy.exe | $G/Galaxy" "$TMP/umu" && ! grep -q "Galaxy.exe" "$TMP/wine-gestart" 2>/dev/null && grep -q "Proton chosen: game: unityplayer.dll" "$VLOG"' \
    "Proton or Wine: a game (Unity) starts with Proton without a question ($code)"
vopnieuw
rm -rf "$G/Galaxy"
sed -i "\|Galaxy.exe|d" "$TMP/thuis/.local/share/bugos/games.list" "$M/bugos/games.list" 2>/dev/null
touch "$TMP/umu-faalt"
code="$(draai_en "$TMP/auto/Galaxy/Galaxy.exe")"
klopt 'grep -q "Galaxy.exe | $G/Galaxy" "$TMP/umu" && grep -q "start /wait /unix $TMP/auto/Galaxy/Galaxy.exe" "$TMP/wine-gestart" && grep -q "did not start with Proton.*with Wine instead" "$VLOG" && [ ! -e "$G/Galaxy" ]' \
    "Proton or Wine: Proton fails right away, then Wine after all and no game folder left ($code)"
rm -f "$TMP/umu-faalt" "$TMP/bin/umu-run"
unset BUGOS_GAMES_DIR

unset XDG_DATA_HOME XDG_CACHE_HOME TMPDIR XDG_RUNTIME_DIR
rm -f "$TMP/bin/pgrep" "$TMP/bin/kioclient" "$TMP/bin/xdg-user-dir"

echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
