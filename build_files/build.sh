#!/usr/bin/bash
# BugOS - bouwscript
# ==================
# Dit script draait één keer tijdens het bouwen van BugOS (niet op de pc van
# de gebruiker). Het legt onze bestanden neer, installeert extra programma's
# en zet de BugOS-naam en -stijl goed.

set -ouex pipefail

BUGOS_VARIANT="${BUGOS_VARIANT:-main}"
BUGOS_VERSION="${BUGOS_VERSION:-dev}"

# 1. Onze eigen bestanden (scripts, stijl, logo, instellingen) neerleggen.
# --remove-destination: eerst het bestaande bestand weghalen en dan een nieuw bestand schrijven, in plaats van
# het bestaande bestand te overschrijven. Overschrijven ging in een lokale bouw (podman in Docker Desktop) mis
# bij bestanden die al in de fundering stonden en groter werden (/etc/xdg/user-dirs.defaults,
# /etc/xdg/PlasmaDiscoverUpdates): de nieuwe lengte bleef, maar de oude inhoud kwam terug met nul-bytes erachter.
# Weghalen en opnieuw schrijven is in elke bouwomgeving goed.
cp -av --remove-destination /ctx/system_files/. /
# Vaste rechten, wat de bouwmap ook zegt (vanaf Windows is alles 0777, en dan
# klaagt systemd over "world-writable" diensten): bestanden 0644, mappen 0755,
# alleen de programma's in /usr/bin en /usr/libexec uitvoerbaar.
(cd /ctx/system_files && find . -type f -print0) | while IFS= read -r -d '' f; do chmod 0644 "/${f#./}"; done
(cd /ctx/system_files && find . -mindepth 1 -type d -print0) | while IFS= read -r -d '' d; do chmod 0755 "/${d#./}"; done
# Alle BugOS-hulpjes in /usr/libexec met één patroon, niet met een lijst namen: met een lijst werd een nieuw hulpje
# vergeten (bugos-android-root bleef 0644). pkexec vroeg dan wel je wachtwoord, maar kon het hulpje daarna niet
# starten, en 'Android klaarzetten' leek op een fout wachtwoord. tools/test_image.sh controleert dit.
chmod 0755 /usr/bin/bugos-* /usr/libexec/bugos-*
# systemd-sleep runs only executable hooks: a 0644 hook is skipped without a word (no sleep history, no journal line).
# tools/test_os_system.sh checks that every executable file in system_files is covered by a line here.
chmod 0755 /usr/lib/systemd/system-sleep/bugos-*
# NetworkManager's dispatcher likewise skips a script that is not executable (or not owned by root).
chmod 0755 /usr/lib/NetworkManager/dispatcher.d/90-bugos-updates
# Console mode (docs/GAME_MODE.md): the vendored gamescope-session scripts and BugOS's os-session-select hook.
chmod 0755 /usr/bin/gamescope-session-plus /usr/bin/steamos-session-select /usr/lib/os-session-select /usr/share/gamescope-session-plus/gamescope-session-plus
# De Python-onderdelen van BugOS vooraf vertalen: /usr is straks alleen-lezen, dus anders doet elke app dat bij
# elke start opnieuw. Met een controlegetal (checked-hash): ostree zet de tijden van bestanden gelijk, en een
# veranderd bestand (usr-overlay bij het zoeken naar een fout) wordt dan toch opnieuw gelezen (U313, U319).
find /usr/lib/bugos/python -name __pycache__ -prune -exec rm -rf {} +
python3 -m compileall -q --invalidation-mode checked-hash /usr/lib/bugos/python

# De pictogrammen van de apps in de BugOS Winkel meeleveren. Anders zie je op een vers systeem (de catalogus
# van Flathub is dan nog niet opgehaald) en zonder internet bij Firefox, LibreOffice, Spotify en Steam alleen een
# grijs bestandje. Lukt het ophalen niet (geen internet tijdens het bouwen), dan gaat de bouw gewoon door.
python3 - <<'EOF' || true
import json, pathlib, urllib.request
uit = pathlib.Path("/usr/share/bugos/store-icons")
uit.mkdir(parents=True, exist_ok=True)
# Not the direct apps (not on Flathub) and the built-in ones (Java): they have a BugOS tile in the icon theme.
apps = [a["id"] for a in json.load(open("/usr/share/bugos/store.json", encoding="utf-8"))["apps"]
        if "direct" not in a and "builtin" not in a]
def haal(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bugos-build"}), timeout=20).read()
for app_id in apps:
    try:
        icoon = json.loads(haal(f"https://flathub.org/api/v2/appstream/{app_id}")).get("icon") or ""
        if icoon.startswith("https://dl.flathub.org/"):
            (uit / f"{app_id}.png").write_bytes(haal(icoon))
    except Exception as e:  # noqa: BLE001
        print("BugOS Winkel: geen pictogram voor", app_id, e)
print(len(list(uit.glob("*.png"))), "van", len(apps), "Winkel-pictogrammen")
EOF
chmod 0644 /usr/share/bugos/store-icons/* 2>/dev/null || true

# Game compatibility in the Store (compat-badges): ProtonDB reports (ODbL) and Are We Anti-Cheat Yet (MIT), built
# into /usr/share/bugos/games-compat.json.gz once per image build; the Store never looks anything up itself. Data,
# not a feature binary: without GitHub the build goes on and the log says 'games-compat: skipped (<reason>)'.
python3 /ctx/games_compat.py --out /usr/share/bugos/games-compat.json.gz \
    || echo "games-compat: skipped (generator exited with $?)"

# The signing keys of the makers of the Store's direct apps (Claude Desktop, Perplexity). Each key is
# only kept when its fingerprint is the one pinned in store.json (checked in Python and again with gpg); the Store
# then checks every apt/rpm-md index with gpgv against that key. No internet while building? Then the build goes on
# and the Store fetches the key itself on first use, with the same fingerprint check (see docs/PROGRAMMAS.md).
# ChatGPT's rpm key has no public address (OpenAI only ships it inside its own package): it is in system_files,
# usr/share/bugos/keys/chatgpt.asc, and the Store checks it against the pinned fingerprint like any other.
mkdir -p /usr/share/bugos/keys
PYTHONPATH=/usr/lib/bugos/python python3 -c '
import pathlib, bugos_store_direct as d
print("BugOS Store: vendor keys:", d.fetch_vendor_keys(d.load_catalog(), pathlib.Path("/usr/share/bugos/keys")))
' || true
chmod 0644 /usr/share/bugos/keys/* 2>/dev/null || true

# 2. Extra programma's installeren.
#    --skip-unavailable: als een pakket (even) niet bestaat, gaat de bouw
#    gewoon door in plaats van te stoppen.
#    Alleen wat de basis nog NIET heeft. 'dnf5 install' van een pakket dat er al is, werkt het bij naar de nieuwste
#    versie in 'updates'; zo'n los bijgewerkt pakket kan nieuwere bibliotheken nodig hebben dan de basis heeft, zonder
#    dat rpm dat weet (zie D-09 hieronder: precies zo ging KWrite stuk). De basis is één geheel dat samen getest is:
#    packages.txt vult aan en werkt niets van de basis stukje voor stukje bij. Nieuwe pakketten mogen wel meenemen
#    wat ze nodig hebben. (Fedora's updates are in already: updates.sh, before this script.)
mapfile -t ALLE_PAKKETTEN < <(grep -vE '^\s*(#|$)' /ctx/packages.txt)
PAKKETTEN=()
for pakket in "${ALLE_PAKKETTEN[@]}"; do
    # rpm -q kent ook 'provides' niet, alleen pakketnamen: precies wat packages.txt bevat.
    if rpm -q "$pakket" >/dev/null 2>&1; then
        echo "packages.txt: $pakket zit al in de basis, blijft zoals de basis hem heeft"
    else
        PAKKETTEN+=("$pakket")
    fi
done
# Wine: the stable release from Fedora's own release repo ('fedora': Wine 11.0 for Fedora 45), not the newest
# development snapshot from 'updates' (11.x, every two weeks). Those snapshots broke Windows programs twice:
#  - MobaXterm 26.7 hangs before its window appears on Wine 11.22: Task Manager shows it, the screen does not
#    (2026-12-14). A deadlock: a thread that exits holds the loader lock and waits for win32u's lock (imm32, Wine commit
#    80614331 of 2026-05-21, still in Wine's master), while the main thread holds that lock and waits for the loader
#    lock. On Wine 11.0 MobaXterm opens normally (container test, same image, same Windows folder).
#  - Notepad++'s menu bar on Wine 11.21 (docs/PLAN.md).
# wine-mono comes from the same repo, so it is the version this Wine looks for (tools/test_image.sh, D-05). No stable
# Wine in the release repo (a new Fedora that has none yet)? Then the newest, as before, with a warning in the log.
# A query that fails (dnf cannot read the release repo: a mirror or metadata error, a wrong repo id) stops the build
# with dnf's own message: otherwise it would quietly ship the development snapshot (review 2026-12-15). Only an empty
# answer from a release repo that dnf could read means "no stable Wine". The choice is written to
# /usr/share/bugos/wine-release for tools/test_image.sh.
# Only when this build installs Wine itself (a base image that already has it keeps its own).
if [[ " ${PAKKETTEN[*]} " == *" wine "* ]]; then
    if ! WINE_STABIEL="$(dnf5 repoquery -q --repo=fedora --latest-limit=1 --arch=x86_64 --qf '%{version}-%{release}\n' wine-core)" ||
        ! MONO_STABIEL="$(dnf5 repoquery -q --repo=fedora --latest-limit=1 --qf '%{version}-%{release}\n' wine-mono)"; then
        echo "ERROR: dnf could not read Fedora's release repo ('fedora') to pick the stable Wine. Stopping the build." >&2
        exit 1
    fi
    WINE_STABIEL="${WINE_STABIEL%%$'\n'*}"
    MONO_STABIEL="${MONO_STABIEL%%$'\n'*}"
    if [[ "$WINE_STABIEL" =~ ^[0-9]+\.0(\.[0-9]+)?- ]] && [ -n "$MONO_STABIEL" ]; then
        echo "Wine: the stable release $WINE_STABIEL with wine-mono $MONO_STABIEL"
        for i in "${!PAKKETTEN[@]}"; do
            case "${PAKKETTEN[$i]}" in
            wine) PAKKETTEN[i]="wine-$WINE_STABIEL" ;;
            wine-mono) PAKKETTEN[i]="wine-mono-$MONO_STABIEL" ;;
            esac
        done
        echo "stable $WINE_STABIEL" >/usr/share/bugos/wine-release
    else
        echo "WARNING: Wine: no stable release in the release repo ('$WINE_STABIEL'), the newest from updates." \
            "Development snapshots have broken Windows programs before (MobaXterm on 11.22)."
        echo "newest (the release repo had no stable Wine: '$WINE_STABIEL')" >/usr/share/bugos/wine-release
    fi
fi
# OpenRGB: Fedora's own app. The base image carries ublue-os's akmods repository, with a package of the same name
# (0.0.git, a kernel module for an old Fedora) that dnf would take, and its akmod fails to build (build of
# 2026-12-17). So the version from Fedora's repos is named exactly; that other version never matches it.
for i in "${!PAKKETTEN[@]}"; do
    [ "${PAKKETTEN[$i]}" = openrgb ] || continue
    if ! OPENRGB_FEDORA="$(dnf5 repoquery -q --repo=fedora --repo=updates --latest-limit=1 --arch=x86_64 \
        --qf '%{version}-%{release}\n' openrgb)" || [ -z "${OPENRGB_FEDORA%%$'\n'*}" ]; then
        echo "ERROR: OpenRGB is not in Fedora's repos ('fedora', 'updates'). Stopping the build." >&2
        exit 1
    fi
    PAKKETTEN[i]="openrgb-${OPENRGB_FEDORA%%$'\n'*}"
    echo "OpenRGB: Fedora's ${PAKKETTEN[i]}"
done
if [ "${#PAKKETTEN[@]}" -gt 0 ]; then
    dnf5 install -y --skip-unavailable "${PAKKETTEN[@]}"
fi

# Het inlogscherm: het BugOS-inlogscherm (SDDM met het thema 'bugos', packages.txt) is de standaard. Plasma Login
# blijft op de computer als reserve: de vangnetten van bugos-inlogscherm zetten het terug als SDDM niet werkt, en
# 'sudo bugos-inlogscherm plasma' kiest het zelf. Ontbreekt SDDM of het thema, dan blijft Plasma Login de standaard.
if [ -f /usr/lib/systemd/system/sddm.service ] && [ -f /usr/share/sddm/themes/bugos/Main.qml ]; then
    systemctl disable plasmalogin.service >/dev/null 2>&1 || true
    systemctl enable --force sddm.service
elif [ -f /usr/lib/systemd/system/plasmalogin.service ]; then
    systemctl disable sddm.service >/dev/null 2>&1 || true
    systemctl enable --force plasmalogin.service
fi

# >>> fingerprint
# Fingerprint sign-in (Settings > Login and password > Sign-in options, bugos_fingerprint; tools/test_fingerprint.py
# and tools/test_image.sh check it). Set here, in the image, never at runtime. Where a finger is accepted:
#   * sudo and password prompts (polkit: the BugOS password window shows fprintd's 'place your finger'): Fedora's own
#     way, authselect's with-fingerprint feature, which puts pam_fprintd in system-auth (both include system-auth).
#     PAM waits 30 seconds for the finger before it asks for the password; the BugOS window takes the password at any
#     time and ends that wait (bugos_wachtwoord.Afhandeling);
#   * the lock screen: kscreenlocker runs the 'kde-fingerprint' PAM service next to the 'kde' password service. The
#     image's own file is kept; without one, BugOS's (/usr/share/bugos/pam/kde-fingerprint). Should the 'kde' service
#     include system-auth (which now has pam_fprintd), it gets password-auth instead, so the password field never
#     waits for the reader and a finger is asked once, by kde-fingerprint;
#   * not the login screen after a restart: sddm stays on password-auth, which has no pam_fprintd (Fedora does the
#     same). Only the password unlocks the keyring (KWallet) there, and SDDM has one PAM conversation: a finger step
#     in it would hold up a typed password until the reader times out.
# pam_fprintd answers 'not available' at once for an account without fingers, so nothing changes until someone sets a
# finger up.
if command -v authselect >/dev/null 2>&1 && authselect current >/dev/null 2>&1; then
    authselect enable-feature with-fingerprint
elif command -v authselect >/dev/null 2>&1 && authselect select local with-fingerprint; then
    # No profile chosen yet: the profile Fedora uses for local accounts (without --force: never over PAM files that
    # authselect did not write).
    echo "fingerprint: authselect profile 'local' with with-fingerprint"
else
    echo "WARNING: fingerprint: authselect could not be set; sudo and password prompts do not take a finger"
fi
if [ ! -e /etc/pam.d/kde-fingerprint ] && [ ! -e /usr/lib/pam.d/kde-fingerprint ]; then
    install -m 0644 /usr/share/bugos/pam/kde-fingerprint /etc/pam.d/kde-fingerprint
fi
for kde_pam in /etc/pam.d/kde /usr/lib/pam.d/kde; do
    if [ -f "$kde_pam" ] && grep -Eq '^[[:space:]]*[a-z-]+[[:space:]]+(include|substack)[[:space:]]+system-auth' "$kde_pam"; then
        sed -E 's/^([[:space:]]*[a-z-]+[[:space:]]+(include|substack)[[:space:]]+)system-auth/\1password-auth/' \
            "$kde_pam" >/etc/pam.d/kde.bugos && mv /etc/pam.d/kde.bugos /etc/pam.d/kde
        break
    fi
done
# <<< fingerprint

# Android-apps (Waydroid, packages.txt): de dienst blijft uit tot je Android klaarzet in 'Android-apps'
# (bugos-android-root zet hem dan aan). Zonder klaargezet Android start hij toch niet, en kost hij alleen opstarttijd.
if [ -f /usr/lib/systemd/system/waydroid-container.service ]; then
    systemctl disable waydroid-container.service >/dev/null 2>&1 || true
fi
# Waydroid's eigen startmenu-item 'Waydroid' opent zonder klaargezet Android een Engels venster dat om 'System OTA' en
# 'Vendor OTA' vraagt en daarna om je wachtwoord (polkit id.waydro.Initializer.Init), en anders het hele Android-scherm
# in één venster. In BugOS gaan Android-apps via de Winkel en het venster Android-apps: één keer je wachtwoord, elke app
# een eigen venster. Daarom een verborgen BugOS-versie van die starter die bugos-android opent (uitleg in het bestand
# zelf). Stap 1 legde hem al neer, maar het pakket (stap 2) schreef zijn eigen versie eroverheen: hier terugzetten.
cp --remove-destination /ctx/system_files/usr/share/applications/Waydroid.desktop /usr/share/applications/Waydroid.desktop
chmod 0644 /usr/share/applications/Waydroid.desktop
# De pictogrammen van de Android-apps in de Winkel meeleveren (zoals de Winkel-pictogrammen van Flathub hierboven), via
# dezelfde nagekeken weg als de Winkel zelf (bugos_fdroid: de handtekening van F-Droid en de sha256 van elk pictogram).
# Dan staan ze er ook vóór het klaarzetten en zonder internet. Lukt het niet (geen internet tijdens het bouwen), dan
# haalt de Winkel ze later zelf, en gaat de bouw gewoon door.
PYTHONPATH=/usr/lib/bugos/python timeout 300 python3 -c 'from pathlib import Path; import bugos_fdroid as f
print(f.bouw_iconen(Path("/usr/share/bugos/android/iconen")), "Android-pictogrammen")' || true
chmod 0644 /usr/share/bugos/android/iconen/* 2>/dev/null || true

# >>> kde-minder: KDE-extra's eruit (getest door tools/test_kde_minder.py en tools/test_image.sh)
# Geen KDE-onderdelen die BugOS niet gebruikt (wens van de eigenaar: zo min mogelijk KDE te zien; docs/STANDALONE.md,
# 'Wat nog KDE is'). De basis (Kinoite) brengt ze mee. Het startmenu verborg de meeste al (style.sh), maar ze kwamen
# toch nog tevoorschijn: een tel:- of sms:-link in de browser opende KDE Connect, F1 in een KDE-programma KHelpCenter,
# een .icc-bestand de kleurprofiel-installer van KDE, een crash KDE's 'Hulp bij crashes' (DrKonqi), en in KDE
# Instellingen (Geavanceerde instellingen) stonden pagina's voor dingen die BugOS niet doet.
# Voor ELK pakket nagekeken (2026-11-30): niets in BugOS gebruikt het (grep in de hele repo; wat er nog naar wijst,
# verbergt of hernoemt alleen en slaat een ontbrekend bestand over), en 'rpm -e --test' slaagt in BugOS (test-VM,
# Fedora 44, Plasma 6.8.3), per groep én alles samen. tools/test_kde_minder.py houdt dat zo: wijst een nieuw stuk
# BugOS naar een pakket uit deze lijst, dan faalt die test.
# Bewust NIET in deze lijst (ze kunnen technisch wel weg):
#  - kamera: telefoon en camera openen in Bestanden (U225, packages.txt): een fotocamera (PTP) gaat via camera:/ van
#    kamera ('Foto's bekijken met bestandsbeheer', /usr/share/solid/actions/solid_camera.desktop) en kio-fuse;
#  - flatpak-kcm: de enige plek om toestemmingen van apps te zien en terug te draaien (bijv. 'Niet toestaan' bij
#    'Op de achtergrond draaien'), in Geavanceerde instellingen; BugOS heeft daar nog geen eigen pagina voor.
#  - plasma-drkonqi: its crash socket (drkonqi-coredump-launcher) is how a crash reaches BugOS's own 'X stopped
#    working' window (bugos-crash-launcher, docs/STANDALONE.md). KDE's DrKonqi window itself no longer shows.
# Zelfde aanpak als Discover hieronder: alleen wat er is, en ZONDER --nodeps. Heeft iets in een nieuwere basis zo'n
# pakket toch nodig, dan stopt de bouw luid, in plaats van dat iets stilletjes stukgaat; haal het dan hier weg.
# Waarom hier, vóór D-09: D-09 test of de teksteditor start ('kwrite --version' én 'kate --version', als ze er zijn)
# en stopt de bouw als dat niet lukt. Kate gaat toch weg, dus mag een kapotte Kate de bouw niet tegenhouden. Na deze
# stap test D-09 alleen KWrite, de editor die BugOS houdt. En ná packages.txt: dat kan dan niets terugbrengen.
KDE_EXTRA=(
    # KDE Connect is NOT in this list any more: it is the backend of Settings > Mobile devices (Phone Link) and
    # Nearby sharing (packages.txt, bugos-phone-link.service). Only its daemon runs, and only while one of them is on.
    # Kate, de editor voor programmeurs ('Kate (voor programmeurs)' in het startmenu, A-14). Als pakket in het beeld
    # kun je hem niet verwijderen; als Flatpak uit de Winkel (Flathub: org.kde.kate) wel, en het startmenu geeft hem
    # dan dezelfde naam (bugos-start-data). KWrite (de Teksteditor) en kate-libs blijven: KWrite heeft kate-libs nodig.
    kate kate-plugins kate-krunner-plugin
    # KCharSelect ('Speciale tekens'). Wie hem mist, haalt hem uit de Winkel (Flathub: org.kde.kcharselect; ook dan
    # 'Speciale tekens' in het startmenu). Een eigen BugOS-tekenkiezer (Win+.) staat op de lijst (docs/STANDALONE.md).
    kcharselect
    # colord-kde: KDE's installer voor kleurprofielen (opende elk .icc-bestand) en een KDE-instellingenpagina uit de
    # X11-tijd. Een kleurprofiel per scherm kiest Plasma 6 bij het scherm zelf (de schermpagina kcm_kscreen, met
    # IccSelector.qml; nagekeken in de VM), niet via colord-kde.
    colord-kde
    # KHelpCenter: KDE's handleidingen (F1 en help:-links). BugOS heeft zijn eigen Hulp; style.sh haalt 'Handboek'
    # uit de menu's van KDE-programma's.
    khelpcenter
    # Verborgen KDE-hulpjes voor gevorderden: zoeken (KFind; Bestanden zoekt zelf), debugmeldingen (KDebugSettings),
    # het systeemlogboek (KJournald), het Info-centrum (KInfoCenter, ook 'Over dit systeem' in KDE Instellingen;
    # BugOS heeft 'Over deze computer') en KWalletManager (de KDE-portemonnee zelf, kwalletd, blijft).
    kfind kdebugsettings kjournald kjournald-libs kinfocenter kwalletmanager5
    # Bureaublad op afstand (KRDP) en scherm delen via VNC (Krfb): servers om je computer van buitenaf te bedienen,
    # alleen in te stellen in KDE Instellingen. Voor hulp op afstand wijst BugOS naar TeamViewer (overstap-apps.json).
    krdp krdp-libs krfb krfb-libs
    # Plasma Vault (KDE's kluis; het menu ervoor stond al uit in style.sh en het systeemvak verbergt hem).
    plasma-vault
    # Audio-cd's als map (audiocd:/) en de KDE-instellingenpagina daarvoor.
    audiocd-kio audiocd-kio-doc
    # Online-accounts van KDE (Google Drive als netwerkmap, met het aanmeldvenster van signon-ui). BugOS gebruikt
    # geen KDE-accounts. kaccounts-integration-qt6 blijft: plasma-desktop en kf6-purpose hebben zijn bibliotheek
    # (libkaccounts6) nodig (rpm -e --test in de VM).
    kaccounts-providers kio-gdrive signon-ui
    # Het tabblad 'Delen' (Samba) in KDE's venster Eigenschappen. Dat venster zie je in BugOS alleen nog via de
    # verborgen Dolphin: Bestanden heeft een eigen venster Eigenschappen (bugos_files_bewerken.py). Samba zelf blijft
    # staan (samba, samba-usershares): wat iemand al deelde, blijft gedeeld; alleen KDE's tabblad gaat weg.
    kdenetwork-filesharing
    # KDE's eigen achtergronden (Altai, Cascade ...): BugOS kiest uit zijn eigen achtergronden. 'Next', de
    # standaard van KDE, zit in plasma-breeze-common en blijft.
    plasma-workspace-wallpapers
    # 'Get Plasma Browser Integration' in het systeemvak (kded-module browserintegrationreminder). De browsers in
    # BugOS zijn Flatpaks. fedora-chromium-config-kde heeft plasma-browser-integration nodig: samen weg.
    plasma-browser-integration fedora-chromium-config-kde
    # 'Je programma's willen te veel bestanden in de gaten houden' met 'Limiet verhogen' (KDE's wachtwoordvenster).
    kde-inotify-survey
)
mapfile -t KDE_WEG < <(rpm -q --qf '%{NAME}\n' "${KDE_EXTRA[@]}" 2>/dev/null | grep -v 'not installed' || true)
if [ "${#KDE_WEG[@]}" -gt 0 ]; then
    rpm -e "${KDE_WEG[@]}"
    echo "kde-minder: ${#KDE_WEG[@]} KDE-pakketten weg: ${KDE_WEG[*]}"
fi
# <<< kde-minder

# D-09: de teksteditor moet echt starten. De basis van Universal Blue (kinoite-main:44 van 2026-11-16) zet zelf Kate
# erbij en haalt daarvoor kate, kate-libs en KWrite 26.08.3 uit 'updates', gebouwd tegen KDE Frameworks 6.32; de
# frameworks van de basis bleven op 6.31 (Fedora's eigen Kinoite had nog 26.08.2, dat paste). De eis van kate-libs op
# libKF6ConfigCore staat er zonder versie in, dus rpm en dnf zien niets, maar KWrite stopte meteen met "symbol lookup
# error: libkateprivate.so.26.08.3: undefined symbol: _ZN7KConfig8copyFromERKS_": geen enkel .txt ging open.
# LD_BIND_NOW=1 zoekt bij het starten alle symbolen op, dus 'kwrite --version' laat zo'n gat meteen zien.
# Is het stuk, dan werken we ALLE KDE Frameworks (de kf6-pakketten met versie 6.x) samen bij naar de versie in
# 'updates': de frameworks horen één set met één versie te zijn (nagegaan 2026-11-16: 81 pakketten, alleen kf6,
# Plasma en de rest blijven zoals ze zijn; Plasma 6.8 werkt met nieuwere frameworks). Zo blijft het geheel kloppen,
# zoals bij een Fedora met alle updates. Alleen als het nodig is: zolang het past, blijft de basis precies de basis.
# Lukt het daarna nog niet, dan stopt de bouw luid: liever geen beeld dan een BugOS waarin niets van tekst opengaat.
# Now that updates.sh brings everything up to date at once, the parts fit; this stays for a day on which they do not.
editor_start() {
    local p
    for p in kwrite kate; do
        command -v "$p" >/dev/null 2>&1 || continue
        LD_BIND_NOW=1 QT_QPA_PLATFORM=offscreen HOME=/tmp timeout 60 "$p" --version >/dev/null 2>&1 || return 1
    done
}
if ! editor_start; then
    echo "D-09: de teksteditor start niet met de KDE Frameworks van de basis; frameworks samen bijwerken"
    mapfile -t FRAMEWORKS < <(rpm -qa --qf '%{NAME} %{VERSION}\n' 'kf6-*' | awk '$2 ~ /^6\./ {print $1}' | sort -u)
    dnf5 upgrade -y "${FRAMEWORKS[@]}"
    if ! editor_start; then
        echo "D-09: de teksteditor start nog steeds niet, ook met bijgewerkte frameworks" >&2
        LD_BIND_NOW=1 QT_QPA_PLATFORM=offscreen HOME=/tmp kwrite --version >&2 || true
        exit 1
    fi
fi

# Graphics card tuning (Settings > Apps and gaming > Graphics card): the LACT daemon, headless (daemon and CLI, no GTK
# app). Not in Fedora; the build of LACT's own COPR (ilyaz/LACT, fedora-45-x86_64), pinned to one RPM and checked with
# sha256, like umu-launcher below. No COPR .repo file is added: LACT is updated with BugOS, by bumping the pin here.
# Stops the build loudly when the download or the check fails. lactd stays disabled: bugos-gpu-root enables it the
# first time something is tuned and disables it again on Reset. LACT is MIT-licensed.
LACT_VERSION=0.10.1-1
LACT_BUILD=10917967
LACT_SHA256=b0e8f66f561e65c2bed7688080a51bd1ded5530423bf62b2a97c1e93108cfde6
LACT_TMP="$(mktemp -d)"
curl -fsSL --retry 3 --retry-delay 5 -o "$LACT_TMP/lact-headless-$LACT_VERSION.x86_64.rpm" \
    "https://download.copr.fedorainfracloud.org/results/ilyaz/LACT/fedora-45-x86_64/$LACT_BUILD-lact-headless/lact-headless-$LACT_VERSION.x86_64.rpm"
echo "$LACT_SHA256  $LACT_TMP/lact-headless-$LACT_VERSION.x86_64.rpm" | sha256sum -c -
dnf5 install -y "$LACT_TMP/lact-headless-$LACT_VERSION.x86_64.rpm"
rm -rf "$LACT_TMP"
rpm -q lact-headless
# Nvidia (bugos-nvidia): lact-headless is built with LACT's nvidia feature and dlopens libnvidia-ml.so.1 (NVML: power
# limit, fan, clock offsets) and, optionally, libnvidia-api.so.1. It has no package dependency on them; the
# Nvidia driver (updates.sh) brings them (negativo17 libnvidia-ml or nvidia-driver-common, and nvidia-driver-libs). Without
# NVML, Nvidia tuning would silently show nothing, so the Nvidia build stops here when it is missing.
if [ "$BUGOS_VARIANT" = nvidia ]; then
    rpm -q --whatprovides 'libnvidia-ml.so.1()(64bit)' \
        || { echo "LET OP: libnvidia-ml.so.1 (NVML) is missing; Nvidia graphics card tuning needs it" >&2; exit 1; }
    rpm -q --whatprovides 'libnvidia-api.so.1()(64bit)' \
        || echo "libnvidia-api.so.1 (NvAPI) is missing: LACT works without it (no hotspot or VRAM temperature)" >&2
fi
# The headless package still ships the GUI's menu entry and AppStream data (Exec=lact gui, which it does not have):
# no second settings app in the Start menu or the Store.
rm -f /usr/share/applications/io.github.ilya_zlobintsev.LACT.desktop \
    /usr/share/metainfo/io.github.ilya_zlobintsev.LACT.metainfo.xml

# Geen KDE Discover: de BugOS Winkel doet alle apps zelf, ook die van buiten de BugOS-selectie (Flathub),
# en opent zelf de .flatpakref-bestanden van flathub.org. Haal hem weg als de basis hem meebrengt, met de
# PackageKit-, systeemupdate- en updatemelder-onderdelen (plasma-discover-notifier werkte Flatpak-apps
# stilletjes bij, ook bij 'Ik kies zelf wanneer' (U321)). Updates doet BugOS zelf (stap 6).
# Zonder --nodeps: hangt er ooit iets van Discover af, dan moet de bouw luid stoppen, niet dat pakket breken.
# Nagegaan op Kinoite 44 (Plasma 6.8.2, 2026-11-12): de basis heeft plasma-discover, -flatpak, -kns, -libs en
# -notifier; rpm -e --test van precies deze lijst slaagt, en niets anders (ook niets uit packages.txt) heeft ze nodig.
mapfile -t TEVEEL < <(rpm -q --qf '%{NAME}\n' plasma-discover plasma-discover-flatpak plasma-discover-kns \
    plasma-discover-libs plasma-discover-packagekit plasma-discover-offline-updates plasma-discover-rpm-ostree \
    plasma-discover-notifier 2>/dev/null | grep -v 'not installed' || true)
if [ "${#TEVEEL[@]}" -gt 0 ]; then
    rpm -e "${TEVEEL[@]}"
fi

# Geen KDE Partition Manager. De basis (Kinoite) brengt hem mee. Het startmenu verbergt hem al (style.sh), maar zijn
# Solid-actie 'Reformat or Edit with Partition Manager' stond nog bij elke USB-stick in 'Schijven en apparaten' (het
# systeemvak). Bestanden maakt zelf USB-sticks leeg en richt een nieuwe schijf zelf in. Een tweede interne schijf
# wissen kan Bestanden pas met het pakket tools, dat ook de knop 'Schijfbeheer (voor gevorderden)' uit Bestanden
# haalt. Zonder dat pakket verdwijnt die knop hier vanzelf (Bestanden laat hem alleen zien als partitionmanager er
# is), en kan BugOS een tweede interne schijf niet meer wissen of indelen: dit hoort dus in hetzelfde beeld als tools.
# Niets anders heeft kde-partitionmanager of kpmcore nodig (rpm -e --test op Kinoite 44 en op BugOS slaagt).
# Zelfde aanpak als bij Discover: alleen als hij er is, en zonder --nodeps.
mapfile -t SCHIJFBEHEER < <(rpm -q --qf '%{NAME}\n' kde-partitionmanager kpmcore 2>/dev/null \
    | grep -v 'not installed' || true)
if [ "${#SCHIJFBEHEER[@]}" -gt 0 ]; then
    rpm -e "${SCHIJFBEHEER[@]}"
fi

# Geen Xwayland Video Bridge. Het stond als technisch icoontje ("Xwayland Video Bridge") onder het pijltje in het
# systeemvak, en Plasma kan dat soort icoon niet verbergen (VM-test A-12). Het enige wat het doet: schermdelen naar
# oude X11-programma's (zoals de oude Discord-app). Bewuste keuze van de eigenaar (2026-11-14): weg ermee. Wie
# schermdelen in zo'n programma mist: de Flatpak-versies uit de Winkel delen het scherm via de portal, zonder brug.
# Niets heeft het pakket nodig (rpm -q --whatrequires op BugOS, 2026-11-14). Zelfde aanpak: alleen als het er is.
mapfile -t BRUG < <(rpm -q --qf '%{NAME}\n' xwaylandvideobridge 2>/dev/null | grep -v 'not installed' || true)
if [ "${#BRUG[@]}" -gt 0 ]; then
    rpm -e "${BRUG[@]}"
fi

# 32-bits Windows-programma's (de meeste installatieprogramma's, zoals die van Notepad++) (D-03).
# Fedora 44 levert Wine als "wow64" in /usr/lib64/wine-wow64. Het SELinux-beleid kent alleen /usr/lib(64)/wine: daar
# krijgen de Windows-dll's het label textrel_shlib_t (Wine moet die in het geheugen kunnen aanpassen: "execmod").
# De wine-wow64-map viel erbuiten (label lib_t), dus weigerde SELinux execmod op i386-windows/ntdll.dll; Wine zei
# "failed to set ... protection on syswow64\ntdll.dll ... noexec filesystem?" en het programma liep vast.
# De boolean selinuxuser_execmod helpt niet: die staat al aan, en de controle gebeurt met de rechten van wie het
# composefs-bestandssysteem van ostree aankoppelde (kernel_t), niet die van de gebruiker (zie de AVC: scontext kernel_t).
# Dus dezelfde regels als Fedora voor /usr/lib/wine, nu ook voor wine-wow64. semanage zet ze in het beleid van het
# image (/etc/selinux, file_contexts.local); ostree labelt /usr met dat beleid als het image wordt neergezet.
# De paden met /usr/lib: SELinux leest /usr/lib64 als /usr/lib (file_contexts.subs_dist). In één 'semanage import'
# (één keer het beleid opnieuw bouwen); nagegaan in het image: matchpathcon geeft daarna textrel_shlib_t.
# In de *-windows-mappen ALLE bestanden, niet alleen .exe/.dll: de Mono-setup laadt appwiz.cpl via rundll32, en ook
# .dll16, .tlb, .msstyles enz. is Windows-code die Wine in het geheugen laadt (VM-test 2026-11-16: execmod geweigerd
# op appwiz.cpl; 1656 bestanden in wine-wow64 hadden nog lib_t).
if [ -d /usr/lib64/wine-wow64 ]; then
    semanage import <<'REGELS'
fcontext -a -t textrel_shlib_t '/usr/lib/wine-wow64/.+\.so'
fcontext -a -t textrel_shlib_t '/usr/lib/wine-wow64/.+-windows/.+'
REGELS
    # Luid stoppen als het toch niet klopt: anders werken 32-bits Windows-programma's stilletjes niet.
    for f in /usr/lib64/wine-wow64/wine/i386-windows/ntdll.dll /usr/lib64/wine-wow64/wine/x86_64-windows/ntdll.dll \
        /usr/lib64/wine-wow64/wine/i386-windows/appwiz.cpl; do
        if [ -e "$f" ] && ! matchpathcon "$f" | grep -q textrel_shlib_t; then
            echo "LET OP: $f krijgt niet het SELinux-label textrel_shlib_t: $(matchpathcon "$f")" >&2
            exit 1
        fi
    done
fi

# Games with Proton outside Steam (bugos-exe --game, "Start as game (Proton)" in Files): umu-launcher, from the
# makers of GE-Proton. It runs Proton the way Steam does, in Valve's Steam Linux Runtime; Bazzite ships it too. It is
# not in Fedora, so the official release: one zipapp (umu-run, with its few Python modules inside), pinned to a
# version and checked with sha256. umu-run downloads Proton and the runtime itself, per user, on first use.
# Stops the build loudly when the download or the check fails: then "Start as game" would silently be missing.
UMU_VERSION=1.4.4
UMU_SHA256=eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851
UMU_TMP="$(mktemp -d)"
curl -fsSL --retry 3 --retry-delay 5 -o "$UMU_TMP/umu.tar" \
    "https://github.com/Open-Wine-Components/umu-launcher/releases/download/$UMU_VERSION/umu-launcher-$UMU_VERSION-zipapp.tar"
echo "$UMU_SHA256  $UMU_TMP/umu.tar" | sha256sum -c -
tar -xf "$UMU_TMP/umu.tar" -C "$UMU_TMP" umu/umu-run
install -m 0755 "$UMU_TMP/umu/umu-run" /usr/bin/umu-run
rm -rf "$UMU_TMP"
umu-run --version

# Apps als Flatpak, niet als pakket in BugOS zelf (wens van de eigenaar, 2026-11-16): alles wat je in de Winkel
# onder 'Mijn apps' ziet, moet je kunnen verwijderen, daar en in Instellingen > Apps. Een pakket in het beeld van BugOS
# kun je niet los verwijderen (het systeem is 'onbreekbaar glas'), een Flatpak wel, en later weer installeren.
# Daarom zitten Firefox en Steam niet meer in het beeld (Firefox stond in packages.txt, Steam werd hier met
# 'dnf5 install steam' toegevoegd); bugos-first-boot zet ze na het installeren klaar als Flatpak van Flathub
# (/usr/share/bugos/standaard-apps.txt), en onthoudt wat je daarna zelf verwijdert.
# Voor Steam als Flatpak blijft steam-devices (packages.txt): de udev-regels voor controllers horen op de computer
# zelf, niet in de Flatpak-doos. Game-modus werkt via de GameMode-portal, de FPS-teller via de MangoHud-uitbreiding
# (bugos-flatpak-style).
#
# Brengt de basis zelf een app mee die ook in de Winkel staat, dan gaat dat pakket er hier ook uit, zodat de app niet
# als 'hoort bij BugOS zelf' (niet te verwijderen) in de Winkel staat. Per regel: pakket, Flathub-id, en of BugOS de
# Flatpak dan klaarzet (ja: je had die app, dus je houdt hem; nee: BugOS heeft er zelf iets voor).
# Zelfde aanpak als bij Discover hierboven: alleen als het pakket er is, en zonder --nodeps. Maar heeft iets anders
# het pakket nodig (rpm -e --test mislukt), dan blijft het staan en gaat de bouw door: een app die blijft, is beter
# dan een beeld dat niet bouwt. De Winkel laat zo'n app dan niet in 'Mijn apps' zien (bugos_apps.mijn_apps_ids),
# zodat daar nooit een app zonder 'Verwijderen' staat.
WINKEL_PAKKETTEN=(
    # kinoite-main brengt Firefox mee, met firefox-langpacks erbij. Die heeft Firefox nodig: dus samen weg
    # (anders weigert rpm -e --test, en had je twee Firefoxen: het pakket en de Flatpak). Komma = samen.
    # 'nee': je kiest je browser zelf in Welkom (bugos-browser); bugos-first-boot zet Firefox alleen terug voor wie
    # BugOS al had (toen zat Firefox erin).
    "firefox,firefox-langpacks org.mozilla.firefox nee"
    # Only when the base has the steam package (Kinoite has not): then whoever had Steam keeps it. On a fresh install
    # Steam comes from "I'm going to play games" in Welcome, through the Store's queue (bugos_steam_setup).
    "steam com.valvesoftware.Steam ja"
    # Filelight is in the base (Kinoite 44), but hidden: Files shows what takes up the most space itself. It is
    # not in the Store either (BugOS has its own app for each of these KDE ones).
    "filelight org.kde.filelight nee"
    # Niet zeker of de basis deze meebrengt; is het zo, dan worden ze een Flatpak die je houdt.
    # BugOS does the maths itself (bugos-rekenmachine): no KCalc Flatpak, and not in the Store.
    "kcalc org.kde.kcalc nee"
    # BugOS plays music itself (bugos-muziek, with playlists and radio): no Elisa Flatpak, and not in the Store.
    "elisa-player org.kde.elisa nee"
    # Video's kijken doet BugOS zelf (bugos-videos). Brengt de basis Dragon (de videospeler van KDE) mee, dan
    # wordt die een app uit de Winkel, net als de rest: geen twee videospelers in het startmenu.
    "dragon org.kde.dragonplayer nee"
    "marble org.kde.marble ja"
    # BugOS shows photos itself (bugos-fotos, with cropping): no Gwenview Flatpak, and not in the Store.
    "gwenview org.kde.gwenview nee"
    # BugOS reads PDFs itself (bugos-pdf, which also fills in and signs forms): no Okular Flatpak, and not in the
    # Store.
    "okular org.kde.okular nee"
    # BugOS opens and makes archives itself (bugos-uitpakken, also 7z and tar): no Ark Flatpak, and not in the
    # Store. libarchive, which Archives reads with, stays: rpm-ostree and flatpak need it too.
    "ark org.kde.ark nee"
)
STANDAARD_APPS=/usr/share/bugos/standaard-apps.txt
for regel in "${WINKEL_PAKKETTEN[@]}"; do
    read -r pakketten app_id klaarzetten <<<"$regel"
    # Het eerste pakket is de app zelf; de rest (na een komma) hoort erbij en gaat mee weg, als het er is.
    pakket="${pakketten%%,*}"
    rpm -q "$pakket" >/dev/null 2>&1 || continue
    weg=()
    IFS=, read -r -a alle <<<"$pakketten"
    for p in "${alle[@]}"; do
        if rpm -q "$p" >/dev/null 2>&1; then weg+=("$p"); fi
    done
    if rpm -e --test "${weg[@]}" >/dev/null 2>&1; then
        rpm -e "${weg[@]}"
        echo "Winkel: pakket $pakket weg; $app_id komt als Flatpak (klaarzetten: $klaarzetten)"
        if [ "$klaarzetten" = ja ] && ! grep -qx "$app_id" "$STANDAARD_APPS"; then
            printf '# Zat in de basis als pakket %s (build.sh): nu een Flatpak die je kunt verwijderen.\n%s\n' \
                "$pakket" "$app_id" >>"$STANDAARD_APPS"
        fi
    else
        echo "LET OP: pakket $pakket kan niet weg (iets anders heeft het nodig); $app_id blijft een deel van BugOS zelf."
    fi
done

# Het BugOS-wachtwoordvenster (de polkit-agent, /usr/libexec/bugos-wachtwoord) moet in dit beeld kunnen draaien:
# PyGObject, de typelibs Polkit-1.0 en PolkitAgent-1.0 (polkit-libs) en Qt met de GLib-lus. Kan dat niet, dan ziet
# iedereen stilletjes weer het venster van KDE (het vangnet in bugos-wachtwoord-of-kde): liever luid stoppen bij het
# bouwen. Hier, na stap 2: PySide6 komt pas met de pakketten. Geen scherm nodig (QCoreApplication); HOME=/tmp en geen
# .pyc schrijven: de zelftest laat niets achter in het beeld. Uitvoerbaar is hij al: chmod 0755 /usr/libexec/bugos-*.
QT_QPA_PLATFORM=offscreen HOME=/tmp PYTHONDONTWRITEBYTECODE=1 /usr/libexec/bugos-wachtwoord --zelftest

# 3. BugOS is een eigen systeem, net als Bazzite (naam, logo, ondertekende updates): zie system.sh.
# shellcheck source=build_files/system.sh
. /ctx/system.sh

# 4. BugOS-stijl als standaard voor nieuwe gebruikers: zie style.sh.
# shellcheck source=build_files/style.sh
. /ctx/style.sh

# 5. Bestandstypes koppelen: .exe -> bugos-exe, .rpm/.deb -> bugos-package.
update-desktop-database /usr/share/applications || true

# 5b. 'Toon in map' (Firefox, Chrome, VS Code, de KDE-apps, en Flatpak-apps via het portaal) opent BugOS Bestanden,
#     nooit Dolphin. Die apps vragen het aan org.freedesktop.FileManager1 op D-Bus, en Dolphin was de enige die die
#     naam aanbood: met een D-Bus-bestand en een eigen systemd-dienst (plasma-dolphin.service, met dezelfde
#     BusName). Nu biedt BugOS Bestanden hem aan (/usr/share/dbus-1/services/org.bugos.files.FileManager1.service,
#     bugos_files_dbus.py). Twee aanbieders voor één naam is onvoorspelbaar (D-Bus kiest er stil één), dus die van
#     Dolphin gaan weg. Dolphin zelf blijft werken; open je hem met de hand, dan vraagt hij de naam nog wel, maar
#     zolang Bestanden hem heeft, wacht Dolphin in de rij (en houdt Bestanden hem vast). rm -f: geen fout als Dolphin
#     ooit niet meer in het beeld zit. tools/test_image.sh controleert dit.
rm -f /usr/share/dbus-1/services/org.kde.dolphin.FileManager1.service /usr/lib/systemd/user/plasma-dolphin.service

# 5c. TGA pictures (games, older programs) in Photos and Files. Two Qt plugins read them and Qt asks its own first, but that one
#     (libqtga.so, qt6-qtimageformats) knows neither version 1 nor compressed pictures: those "cannot be opened". KDE's plugin
#     (kimg_tga.so, kf6-kimageformats) reads them all, so Qt's own goes (B518; tools/test_image.sh, 6b).
if [ -e /usr/lib64/qt6/plugins/imageformats/kimg_tga.so ]; then
    rm -f /usr/lib64/qt6/plugins/imageformats/libqtga.so
fi

# 6. Diensten aanzetten.
systemctl enable bugos-first-boot.service
# Het vangnet voor de standaard-apps: zonder internet bij de eerste start later nog eens (zie de timer zelf).
systemctl enable bugos-first-boot.timer
# Geen gebruiker na het installeren? Dan alsnog KDE's assistent om er een te maken.
systemctl enable bugos-user-check.service
# Reset this PC (Settings > Updates > Recovery). The link is in /usr, not in /etc as 'enable' makes it: the reset puts
# /etc back, and after a power cut halfway it has to start again. It does nothing unless a reset was asked.
install -d /usr/lib/systemd/system/sysinit.target.wants
ln -sf ../bugos-reset.service /usr/lib/systemd/system/sysinit.target.wants/bugos-reset.service
# De systeemdelen (wortel, /boot, EFI) niet als volle, rode schijven in KDE-bestandsvensters (B-06).
systemctl enable bugos-hide-system-drives.service
# Engels als standaard, maar internationaal (dag/maand, 24 uur, A4) als de computer niet in de VS staat.
systemctl enable bugos-taal-standaard.service
# The start-up menu (GRUB) hidden; Shift or Esc shows it (/usr/libexec/bugos-boot-menu). Fedora's menu_auto_hide only
# hides it after a start that was marked good: grub-boot-success.timer (a user timer of grub2-tools-minimal) does that
# two minutes after signing in. Fedora enables it through a preset; enabled here explicitly, so the menu cannot come
# back at every start when a preset is missing.
systemctl enable bugos-boot-menu.service
# Graphics card tuning: the boot guard resets tuning after an unclean shutdown (it runs before lactd); lactd itself is
# off until something is tuned; the session shows the guard's notice once per boot.
systemctl enable bugos-gpu-guard.service
# Family: children's screen time (counted every minute, and once at boot before the sign-in screen); neither unit starts
# while no account is a child (Settings > Account and privacy > Family; the units' condition).
systemctl enable bugos-family.service bugos-family.timer
# A removed account's fingerprints and screen time limits go with it, however it was removed (both are kept under the
# login name).
systemctl enable bugos-account-cleanup.path bugos-account-cleanup.service
systemctl disable lactd.service
systemctl --global enable bugos-gpu-notice.service
if [ -f /usr/lib/systemd/user/grub-boot-success.timer ]; then
    systemctl --global enable grub-boot-success.timer
fi
# Updates: BugOS regelt dit zelf (geen uupd van Universal Blue).
#  - het systeem: rpm-ostree haalt de nieuwe BugOS op de achtergrond op en zet
#    hem klaar ("stage"); hij wordt actief bij de volgende keer opstarten.
#  - de apps (Flatpak): bugos-update-apps.timer, elke dag.
#  bugos-updates auto|hand zet ze allebei aan of uit.
if grep -q '^#\?AutomaticUpdatePolicy=' /etc/rpm-ostreed.conf 2>/dev/null; then
    sed -i 's|^#\?AutomaticUpdatePolicy=.*|AutomaticUpdatePolicy=stage|' /etc/rpm-ostreed.conf
else
    printf '[Daemon]\nAutomaticUpdatePolicy=stage\n' >>/etc/rpm-ostreed.conf
fi
systemctl enable rpm-ostreed-automatic.timer bugos-update-apps.timer
systemctl enable podman.socket || true
# Elke gebruiker: dagelijks kijken of er een update is (doet alleen iets bij "zelf updaten").
systemctl --global enable bugos-updatecheck.timer
# Programma's uit een .rpm/.deb (in hun doosje) ook bijwerken, bij "Updates vanzelf" (U465).
systemctl --global enable bugos-update-doosjes.timer
# Every user: every five minutes a look at where the memory in use goes; only when it is unusual (a leak outside the
# programs, or almost none left) a warning in the journal, which can still be read after a restart.
systemctl --global enable bugos-memory-log.timer
# Laptops: every five minutes a note of which apps used the battery (Settings > Power > Battery usage, an estimate).
# The timer has a condition on a battery's energy_now, so a desktop never runs it.
systemctl --global enable bugos-battery-usage.timer
# Console mode: finish a session switch at every sign-in, and say on the desktop when Console mode could not start.
systemctl --global enable bugos-console-login.service bugos-console-desktop.service
# Console mode: SDDM's automatic sign-in uses a session switch's one-shot up as root (bugos-console-root
# autologin-used), so an account that masks its own login unit cannot keep the computer signing in to it after every
# sign-out. Optional: the sign-in never fails because of it.
autologin_pam=/etc/pam.d/sddm-autologin
if [ ! -f "$autologin_pam" ] && [ -f /usr/lib/pam.d/sddm-autologin ]; then
    cp /usr/lib/pam.d/sddm-autologin "$autologin_pam"
fi
if [ -f "$autologin_pam" ]; then
    grep -q 'bugos-console-root autologin-used' "$autologin_pam" ||
        echo 'session    optional     pam_exec.so quiet /usr/libexec/bugos-console-root autologin-used' >>"$autologin_pam"
else
    echo "WARNING: Console mode: no sddm-autologin PAM service; a session switch is only used up by the user's own unit"
fi
# Add my other games to Steam: bring Steam's non-Steam shortcuts up to date at sign-in, and start the games the Steam
# Flatpak asks for (both do nothing while the switch in Settings > Console mode is off).
systemctl --global enable bugos-steam-shortcuts.service bugos-steam-games.path
# Developer tools: the integrated terminal of VS Code or VSCodium (Flatpak) opens a host shell, where git, node,
# python3, gcc and gh are. Once per account, for an app that is already installed (the Store does it at install).
systemctl --global enable bugos-vscode-host.service
# Phone Link and Nearby sharing: KDE Connect's daemon (kdeconnectd) with BugOS's agent, only while one of them is on
# (the unit's condition, ~/.config/bugos/phone-link.on; Settings writes it). style.sh routes KDE Connect's D-Bus
# activation through this unit, so nothing else can start the daemon while both are off.
systemctl --global enable bugos-phone-link.service
# Game mode and HDR per game: watches for games starting and ending (Settings > Apps and gaming > Gaming).
systemctl --global enable bugos-game-watch.service
# The screen reader on the sign-in screen (Beta): its switch starts Orca in the sddm account (the units' ConditionUser).
systemctl --global enable bugos-signin-reader-switch.path bugos-signin-reader-switch.service
# Downloaded apps (Beta): when an app's installer finishes downloading into Downloads, a notification offers the app
# from the Store (bugos-download-watch: inotify on the XDG Downloads folder, which a .path unit cannot resolve).
systemctl --global enable bugos-download-watch.service

# Windows apps in a virtual machine (bugos-windows-vm): libvirt's modular daemons start on their sockets, so nothing
# runs until the VM is used. Only the sockets that exist (a base without libvirt skips them).
for unit in virtqemud.socket virtnetworkd.socket virtstoraged.socket virtnodedevd.socket virtsecretd.socket \
    virtnwfilterd.socket virtinterfaced.socket virtproxyd.socket virtlogd.socket virtlockd.socket; do
    if [ -f "/usr/lib/systemd/system/$unit" ]; then
        systemctl enable "$unit"
    fi
done

# Firewall: Fedora Workstation's default zone allows SSH, but BugOS ships no running SSH server. Close it in the
# shipped zone itself, so Settings > Firewall shows the closed port as the default and Restore defaults keeps it
# closed. A zone the user changed in /etc/firewalld/zones keeps its own rules. tools/test_image.sh checks this.
# Fedora Workstation's zone also opens every port from 1025 to 65535 (TCP and UDP). BugOS closes them, like Windows
# and macOS: an app that wants incoming connections gets them through Settings > Firewall (Apps listening for
# connections), Phone Link adds its own rule (bugos-phone-link), and Steam on the local network (Remote Play, game
# downloads from another PC) keeps its ports through the bugos-steam service. Replies to connections this PC makes
# are not affected (firewalld is stateful), so online games, browsers and downloads work as before.
ZONE=/usr/lib/firewalld/zones/FedoraWorkstation.xml
sed -i '/<service name="ssh"\/>/d' "$ZONE"
sed -i '/<port [^>]*port="1025-65535"[^>]*\/>/d' "$ZONE"
if ! grep -q '<service name="bugos-steam"/>' "$ZONE"; then
    sed -i 's|</zone>|  <service name="bugos-steam"/>\n</zone>|' "$ZONE"
fi
if grep -q '<service name="ssh"/>' "$ZONE"; then
    echo "FedoraWorkstation zone still allows ssh" >&2
    exit 1
fi
if grep -q 'port="1025-65535"' "$ZONE" || ! grep -q '<service name="bugos-steam"/>' "$ZONE" ||
    [ ! -f /usr/lib/firewalld/services/bugos-steam.xml ]; then
    echo "FedoraWorkstation zone: ports 1025-65535 still open or the bugos-steam service is missing" >&2
    exit 1
fi

# 7. Standaard: updates automatisch (de gebruiker kan dit omzetten).
mkdir -p /etc/bugos
echo "UPDATES=auto" >/etc/bugos/updates.conf

# Opruimen zodat er geen extra softwarebronnen aan blijven staan.
dnf5 clean all
rm -rf /var/lib/dnf /run/dnf
