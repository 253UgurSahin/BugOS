#!/usr/bin/bash
# BugOS live-USB klaarmaken (draait tijdens het bouwen van de ISO).
# Gebaseerd op het voorbeeld van Titanoboa (Universal Blue, Apache-2.0).

set -exo pipefail

IMAGE_REF="${IMAGE_REF:?}"
BUGOS_VARIANT="${BUGOS_VARIANT:-main}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$(realpath /root)"
# bwrap/podman willen hierin schrijven tijdens de bouw.
mount -o remount,rw /proc/sys || true

# ---------------------------------------------------------------------------
# 1. Waar het installatieprogramma BugOS vandaan haalt.
#    Gewone stick (iso.yml): van internet, uit GitHub Packages, precies de
#    versie waar de live-omgeving op gebouwd is (IMAGE_DIGEST). Zo staat BugOS
#    maar één keer op de stick (als live-omgeving) en is de ISO ongeveer de
#    helft kleiner. Installeren heeft dan wel internet nodig; bugos-live
#    zegt dat en helpt met wifi. (Zonder internet installeren: de klassieke
#    ISO, of een stick met BUGOS_OFFLINE=1.)
#    Offline stick (BUGOS_OFFLINE=1, en altijd bij een lokale bouw met
#    IMAGE_SOURCE, want die BugOS staat niet op GitHub): BugOS zelf op de stick
#    als "OCI-map" (de ingepakte lagen) in /var/lib/bugos-stick/bugos. Het
#    installatieprogramma leest die rechtstreeks (ostreecontainer --transport=oci).
#    Waarom niet uitgepakt in de containeropslag (zoals Bazzite)? BugOS haalt
#    bestanden van de fundering weg; die "verwijderd"-merktekens (whiteouts)
#    kan de opslag binnen deze bouwstap niet aanmaken.
#    Het wachtwoord voor GitHub Packages komt als "secret" binnen (alleen
#    tijdens het bouwen, het komt niet in de ISO): zie iso_live/Containerfile.
# ---------------------------------------------------------------------------
STICK_OCI=/var/lib/bugos-stick/bugos
# skopeo copy wil --src-authfile/--src-tls-verify, skopeo inspect --authfile/--tls-verify.
SKOPEO_ARGS=()
INSPECT_ARGS=()
if [ -s /run/secrets/ghcr ]; then
    SKOPEO_ARGS+=(--src-authfile /run/secrets/ghcr)
    INSPECT_ARGS+=(--authfile /run/secrets/ghcr)
fi
# IMAGE_SOURCE (alleen voor lokaal testen): haal hem uit een andere opslagplaats,
# bijvoorbeeld een eigen registry op localhost:5000 (dan IMAGE_SOURCE_TLS=false).
# In iso.yml niet gebruikt: daar is de bron gewoon IMAGE_REF.
BRON="${IMAGE_SOURCE:-${IMAGE_REF%:*}}"
if [ "${IMAGE_SOURCE_TLS:-true}" = false ]; then
    SKOPEO_ARGS+=(--src-tls-verify=false)
    INSPECT_ARGS+=(--tls-verify=false)
fi
# Precies dezelfde versie als waar de live-omgeving op gebouwd is (IMAGE_DIGEST,
# door iso.yml doorgegeven). Anders kan er tussendoor een nieuwere BugOS op
# GitHub komen, en installeer je iets anders dan je op de stick probeerde.
if [ -n "${IMAGE_DIGEST:-}" ]; then
    BRON_REF="${BRON}@${IMAGE_DIGEST}"
else
    BRON_REF="${BRON}:${IMAGE_REF##*:}"
fi
if [ -n "${IMAGE_SOURCE:-}" ]; then
    BUGOS_OFFLINE=1
fi
mkdir -p /usr/share/bugos
if [ "${BUGOS_OFFLINE:-0}" = 1 ]; then
    STICK_MODUS=offline
    INSTALL_BRON="--url=${STICK_OCI} --transport=oci"
    rm -rf "$STICK_OCI"
    mkdir -p "$(dirname "$STICK_OCI")"
    # Lokale bouw (tools/iso-local.sh): IMAGE_SOURCE=oci:<map> is een OCI-map die als volume in deze bouwstap zit.
    # Dan een gewone kopie van map naar map, zonder registry en zonder netwerk. Anders uit de registry.
    if [[ "${IMAGE_SOURCE:-}" == oci:* ]]; then
        skopeo copy "$IMAGE_SOURCE" "oci:${STICK_OCI}"
    else
        skopeo copy "${SKOPEO_ARGS[@]}" "docker://${BRON_REF}" "oci:${STICK_OCI}"
    fi
    # Controle: kan het installatieprogramma hem lezen, en is het een bootc-beeld?
    skopeo inspect "oci:${STICK_OCI}" --format '{{index .Labels "containers.bootc"}}' | grep -qx 1
    du -sh "$STICK_OCI"
else
    STICK_MODUS=online
    # Een digest is verplicht: zonder vaste versie zou de stick installeren wat er die dag op GitHub staat.
    [ -n "${IMAGE_DIGEST:-}" ] || { echo "build.sh: een stick die van internet installeert heeft IMAGE_DIGEST nodig" >&2; exit 1; }
    INSTALL_BRON="--url=${BRON_REF} --transport=registry"
    # Controle: is precies deze versie er, en is het een bootc-beeld? En de lagen met hun grootte, voor de
    # voortgang tijdens het installeren (bugos_voortgang.py); dat is een klein bestand, niet BugOS zelf.
    skopeo inspect "${INSPECT_ARGS[@]}" "docker://${BRON_REF}" --format '{{index .Labels "containers.bootc"}}' | grep -qx 1
    skopeo inspect "${INSPECT_ARGS[@]}" --raw "docker://${BRON_REF}" >/usr/share/bugos/stick-manifest.json
    python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); assert m["layers"], "geen lagen"' /usr/share/bugos/stick-manifest.json
fi
# Voor bugos-live: zegt het "installeren kan zonder internet" of "verbind eerst met internet"?
echo "$STICK_MODUS" >/usr/share/bugos/stick-modus

# ---------------------------------------------------------------------------
# 2. Kernel: voor Secure Boot moet de live-stick een door Fedora ondertekende
#    kernel hebben. Is dat al zo, dan laten we hem staan.
# ---------------------------------------------------------------------------
if [ "$(rpm -q --qf '%{VENDOR}' kernel-core)" != "Fedora Project" ]; then
    kernel_pkgs=(kernel kernel-core kernel-modules kernel-modules-core kernel-modules-extra)
    dnf -y versionlock delete "${kernel_pkgs[@]}" kernel-devel kernel-devel-matched || true
    dnf --setopt=protect_running_kernel=False -y remove "${kernel_pkgs[@]}" || true
    (cd /usr/lib/modules && rm -rf -- ./*)
    dnf -y --repo fedora,updates --setopt=tsflags=noscripts install kernel kernel-core
    depmod "$(find /usr/lib/modules -mindepth 2 -maxdepth 2 -name vmlinuz -printf '%h\n' | xargs -rn1 basename | sort -V | tail -1)"
fi
dnf install -yq nvidia-gpu-firmware || true

# Live-opstartbestand (initramfs) maken.
dnf install -y dracut-live
# De kernel van dit beeld: de map in /usr/lib/modules met een vmlinuz. Niet zomaar de eerste map: een pakket met losse
# modules voor een nieuwere kernel (een kmod) maakt er ook een, zonder de kernel zelf. Die werd gekozen, en dan
# 'kernel module overlay is not available' en geen exfat (ISO-bouw 2026-11-27). Bij meer kernels: de nieuwste.
ls -1 /usr/lib/modules
kernel=$(find /usr/lib/modules -mindepth 2 -maxdepth 2 -name vmlinuz -printf '%h\n' | xargs -rn1 basename | sort -V | tail -1)
[ -n "$kernel" ] || { echo "Geen kernel (vmlinuz) gevonden in /usr/lib/modules" >&2; exit 1; }
echo "Kernel voor de live-stick: $kernel"
# Mappen zonder kernel (losse modules voor een kernel die er niet is) weg: ze laden op de stick toch nooit, en Titanoboa
# (build_iso.sh) pakt /usr/lib/modules/*/initramfs.img en */vmlinuz in één keer. Met twee mappen ging het kopiëren mis
# ('cp: target .../initrd.img: No such file or directory', ISO-bouw 2026-11-27).
for m in /usr/lib/modules/*/; do
    if [ "$(basename "$m")" != "$kernel" ]; then
        echo "Weg van de stick (geen kernel): $m"
        rm -rf -- "$m"
    fi
done
# exfat: BugOS Switch (Windows) zet BugOS op een gewone exFAT-stick die in Windows bruikbaar blijft (label BUGOS,
# root=live:LABEL=BUGOS), in plaats van de ISO er rauw op te schrijven. Daarvoor moet dit opstartbestand exFAT kunnen
# lezen. --no-hostonly neemt alle bestandssystemen al mee; hier staat het er voor de zekerheid nog eens bij.
EXFAT=()
if modinfo -k "$kernel" exfat >/dev/null 2>&1; then
    EXFAT=(--add-drivers exfat)
fi
DRACUT_NO_XATTR=1 dracut -v --force --zstd --reproducible --no-hostonly \
    --add "dmsquash-live dmsquash-live-autooverlay" "${EXFAT[@]}" \
    "/usr/lib/modules/${kernel}/initramfs.img" "${kernel}"
# Zit exfat er echt in? Dan mag de Switch de bruikbare stick maken (het merkteken bugos.stick=2 in grub.cfg, stap 5).
# (Eerst de hele lijst, dan zoeken: 'lsinitrd | grep -q' faalt met pipefail, want grep stopt bij de eerste vondst en
# lsinitrd krijgt dan SIGPIPE. Zo kreeg de ISO van 2026-11-25 ten onrechte geen merkteken.)
BUGOS_STICK_EXFAT=0
INHOUD="$(lsinitrd "/usr/lib/modules/${kernel}/initramfs.img" 2>/dev/null || true)"
if grep -q '/exfat\.ko' <<<"$INHOUD"; then
    BUGOS_STICK_EXFAT=1
fi
unset INHOUD
echo "exFAT in het opstartbestand: $BUGOS_STICK_EXFAT"

# Live-gebruiker die vanzelf inlogt, in het KDE-bureaublad.
dnf install -y livesys-scripts
sed -i "s/^livesys_session=.*/livesys_session=kde/" /etc/sysconfig/livesys
systemctl enable livesys.service livesys-late.service
# BugOS signs in with SDDM (build_files/build.sh), but livesys-kde writes the live autologin only into Plasma Login's
# config when that package is installed (it is, as a fallback). Then the stick stopped at the sign-in screen. The
# same autologin for SDDM; the session 'plasma.desktop' is the BugOS desktop (build_files/style.sh).
mkdir -p /etc/sddm.conf.d
printf '[Autologin]\nUser=liveuser\nSession=plasma.desktop\n' >/etc/sddm.conf.d/zz-bugos-live.conf
# No lock screen on the stick: after five idle minutes it locked, and someone trying BugOS does not know the live
# user's (empty) password. Only the stick: the installed BugOS still locks as usual.
mkdir -p /etc/xdg
printf '\n[Daemon]\nAutolock=false\nLockOnResume=false\n' >>/etc/xdg/kscreenlockerrc

# ---------------------------------------------------------------------------
# 3. Het installatieprogramma (Anaconda, de nieuwe web-versie).
# ---------------------------------------------------------------------------
dnf versionlock clear -qy || true
dnf install -qy --allowerasing firefox anaconda-live anaconda-webui \
    libblockdev-btrfs libblockdev-lvm libblockdev-dm yad jq
mkdir -p /var/lib/rpm-state

# Echte voortgang tijdens het kopiëren van BugOS (20 tot 40 minuten). Anaconda liet al die tijd alleen
# "Deployment starting: /var/lib/bugos-stick/bugos" zien, omdat ostree zelf niets zegt. bugos_voortgang.py telt
# de lagen die al binnen zijn: "Copying BugOS: 37% done (12 minutes so far)". Heeft installation.py een andere
# vorm (Anaconda bijgewerkt), dan stopt het bouwen hier.
ANA="$(python3 -c 'import os, pyanaconda; print(os.path.dirname(pyanaconda.__file__))')"
OSTREE_PY="$ANA/modules/payloads/payload/rpm_ostree"
install -Dm0644 "$SRC/bugos_voortgang.py" "$OSTREE_PY/bugos_voortgang.py"
python3 "$SRC/bugos_voortgang.py" patch "$OSTREE_PY/installation.py"
python3 -m py_compile "$OSTREE_PY/installation.py" "$OSTREE_PY/bugos_voortgang.py"

# shellcheck source=/dev/null
. /etc/os-release
mkdir -p /etc/anaconda/profile.d
cat >/etc/anaconda/profile.d/bugos.conf <<EOF
# BugOS: zo min mogelijk vragen tijdens het installeren.
[Profile]
profile_id = bugos
# Alles wat we hier niet zelf zeggen, zoals bij Fedora Kinoite (de fundering
# van BugOS): een alleen-lezen systeem met btrfs.
base_profile = fedora-kinoite

[Profile Detection]
os_id = ${ID}

[Network]
default_on_boot = FIRST_WIRED_WITH_LINK

[Bootloader]
efi_dir = fedora
menu_auto_hide = True

[Storage]
default_scheme = BTRFS
btrfs_compression = zstd:1
default_partitioning =
    /     (min 1 GiB, max 70 GiB)
    /home (min 500 MiB, free 50 GiB)
    /var  (btrfs)

[User Interface]
# Het KDE-profiel van Fedora (fedora-kde, onder fedora-kinoite) verbergt de
# pagina's "Account" en "Datum en tijd": daar maakt KDE's eerste-keer-assistent
# (plasma-setup) de gebruiker. Die staat bij BugOS uit (system.sh), dus het
# installatieprogramma moet ze tonen. Zonder deze regel was er na het
# installeren GEEN gebruiker (je kon niet inloggen) en stond de klok op New York.
hidden_webui_pages =

# De pagina "Date and time" is dus zichtbaar: BugOS is voor de hele wereld,
# dus de gebruiker kiest zelf zijn tijdzone (er staat er geen vast in de
# kickstart hieronder).

[Localization]
# Niet via internet raden: dat vraagt het aan een Fedora-server, en BugOS
# verzamelt niets. BugOS begint in het Engels; de gebruiker kiest op de eerste
# pagina zelf een andere taal (alle talen van Fedora zijn er).
use_geolocation = False

[Timezone]
geolocation_provider =
EOF

echo "BugOS release ${VERSION_ID:-1}" >/etc/system-release

# Het venster heette "Anaconda Web UI".
sed -i 's|<title translate>Anaconda Web UI</title>|<title>Install BugOS</title>|' \
    /usr/share/cockpit/anaconda-webui/index.html

# Nederlandse teksten van het installatieprogramma: waar "Fedora" in staat
# wordt "BugOS", en een paar zinnen die nog niet vertaald waren. We zetten
# extra regels achteraan in het woordenboek; de laatste telt.
python3 - <<'PY'
import gzip
import json

pad = "/usr/share/cockpit/anaconda-webui/po.nl.js.gz"
tekst = gzip.open(pad, "rt", encoding="utf-8").read()
extra = {
    "Welcome to Fedora Linux": "Welkom bij BugOS",
    "About Fedora": "Over BugOS",
    "About": "Over",
    "Reinstall Fedora": "BugOS opnieuw installeren",
    "Fedora linux requires at least $0 of disk space.": "BugOS heeft minstens $0 schijfruimte nodig.",
    # De zinnen van 'De schijf delen' (met en zonder ': $0') staan nu in bugos_webui.py (WOORDEN), met Engels erbij.
    "Use local account": "Account op deze computer",
    "A standard user account with admin access for making system-wide changes.":
        "Een gewoon account dat ook de computer mag instellen.",
    "Installation of the system failed": "Het installeren is niet gelukt",
    "Not enough available free space": "Niet genoeg vrije ruimte",
    "$0 is required, but only $1 is available.": "Er is $0 nodig, maar er is maar $1 vrij.",
    "Insufficient disk space": "Niet genoeg schijfruimte",
    "Please select at least one disk to continue": "Kies minstens één schijf om verder te gaan",
    "The Anaconda installation has stopped unexpectedly.": "Het installatieprogramma is onverwacht gestopt.",
}
eind = tekst.rstrip().rfind("\n});")
assert eind > 0, "po.nl.js heeft een onbekende vorm"
nieuw = "".join(",\n " + json.dumps(k, ensure_ascii=False) + ": [null, " + json.dumps(v, ensure_ascii=False) + "]"
                for k, v in extra.items())
tekst = tekst[:eind] + nieuw + tekst[eind:]
with gzip.open(pad, "wt", encoding="utf-8") as f:
    f.write(tekst)
PY
# Kies je in het installatieprogramma Engels, dan gebruikt het de Engelse
# zinnen uit het programma zelf. Daar ook "Fedora" -> "BugOS" (alleen deze
# zichtbare zinnen; de controles op de systeemnaam in de code blijven heel).
WEBUI_JS=/usr/share/cockpit/anaconda-webui/index.js.gz
zcat "$WEBUI_JS" | sed \
    -e 's/Welcome to Fedora Linux/Welcome to BugOS/g' \
    -e 's/Reinstall Fedora/Reinstall BugOS/g' \
    -e 's/About Fedora/About BugOS/g' \
    -e 's/Fedora linux requires at least/BugOS requires at least/g' \
    | gzip -9 >"$WEBUI_JS.nieuw"
mv "$WEBUI_JS.nieuw" "$WEBUI_JS"
# Het Nederlandse woordenboek gebruikt de Engelse zin als sleutel. Nu de
# Engelse zinnen veranderd zijn, ook de nieuwe sleutels toevoegen.
python3 - <<'PY'
import gzip
import json

pad = "/usr/share/cockpit/anaconda-webui/po.nl.js.gz"
tekst = gzip.open(pad, "rt", encoding="utf-8").read()
extra = {
    "Welcome to BugOS": "Welkom bij BugOS",
    "Reinstall BugOS": "BugOS opnieuw installeren",
    "About BugOS": "Over BugOS",
    "BugOS requires at least $0 of disk space.": "BugOS heeft minstens $0 schijfruimte nodig.",
}
eind = tekst.rstrip().rfind("\n});")
assert eind > 0, "po.nl.js heeft een onbekende vorm"
nieuw = "".join(",\n " + json.dumps(k, ensure_ascii=False) + ": [null, " + json.dumps(v, ensure_ascii=False) + "]"
                for k, v in extra.items())
with gzip.open(pad, "wt", encoding="utf-8") as f:
    f.write(tekst[:eind] + nieuw + tekst[eind:])
PY
# Bewaakt dat er na de vervanging in onze eigen regels geen Fedora meer staat.
if zcat /usr/share/cockpit/anaconda-webui/po.nl.js.gz | grep -q '\[null, "[^"]*Fedora'; then
    echo "Let op: er staat nog 'Fedora' in de Nederlandse teksten van het installatieprogramma" >&2
fi
# iso_live/src/bugos_webui.py:
# - Tijdzone: het vinkje "Automatically set timezone" deed niets (er wordt niets op internet gevraagd) en zette
#   de keuzelijsten vast op New York. Het start nu uit (de CSS hieronder verbergt het), en het installatieprogramma
#   raadt de zone uit het land van de gekozen taal (Nederlands (Nederland) -> Europe/Amsterdam). Kies je zelf een
#   zone, dan blijft die staan.
# - Gewone woorden, Engels en Nederlands: "Password" in plaats van "Passphrase", "Use the whole disk", "Finish" ...
#   Engels krijgt een eigen woordenboek (po.en_US.js.gz en de andere Engelse talen van Anaconda); Nederlands komt
#   achteraan in po.nl.js.gz, na de regels hierboven, zodat onze woorden winnen. Ook 'De schijf delen' en het venster
#   om ruimte te maken, in gewone woorden ('je', geen 'partities' of 'aankoppelpunten').
# - Engels vanaf de eerste pagina: het venster (slitherer) vraagt geen taal aan cockpit, dus po.js bleef leeg tot je
#   zelf een taal aanklikte. index.html laadt nu eerst bugos-en.js (onze Engelse woorden), daarna pas po.js.
# - Het vinkje 'De klok vanzelf gelijkzetten (via internet)' (NTP) blijft aan, zoals Anaconda het geeft: dan houdt
#   chronyd in het geïnstalleerde BugOS de klok gelijk. Het is een ander vinkje dan dat van de tijdzone.
# Klopt de vorm van een bestand niet meer (nieuwe versie van het installatieprogramma), dan stopt het bouwen hier.
python3 "$SRC/bugos_webui.py" /usr/share/cockpit/anaconda-webui

# Waarschuwing voor BitLocker, vóórdat het installatieprogramma opent.
# Dit zat eerst in de kickstart, maar daar kwam het venster niet op het
# scherm en de controle zag de schijven niet (lsblk --json zet partities
# "onder" de schijf). Nu een klein programma dat als de live-gebruiker draait.
install -Dm0755 "$SRC/bugos-install" /usr/bin/bugos-install

# Wat het installatieprogramma doet.
# Nooit 'timezone' of 'timesource' in deze kickstart (of in bugos-updates.ks): dan zet Anaconda de zone met voorrang 70,
# en wint onze gok op basis van de taal (voorrang 30, zie bugos_webui.py) nooit meer. tools/test_native_installer.py let erop.
# Daardoor blijft ook NTPEnabled op True staan (Anaconda's standaard; 'timesource --ntp-disable' of 'timezone --nontp'
# zou hem uitzetten): het vinkje 'De klok vanzelf gelijkzetten' staat aan en chronyd houdt straks de klok gelijk.
mkdir -p /usr/share/anaconda/post-scripts
cat >>/usr/share/anaconda/interactive-defaults.ks <<EOF

%pre
mkdir -p /tmp/bugos_logs
%end

# Standaard Engels met het Amerikaanse toetsenbord. In het installatieprogramma
# kiest de gebruiker zelf een andere taal, een ander toetsenbord en de tijdzone.
lang en_US.UTF-8
keyboard --vckeymap=us --xlayouts='us'

# The disk is erased before BugOS is copied to it, so this screen cannot promise that nothing was changed (B185).
%onerror
tail -n 60 /tmp/anaconda.log | run0 --user=liveuser --setenv=WAYLAND_DISPLAY=wayland-0 --setenv=DISPLAY=:0 \\
    yad --timeout=0 --text-info --no-buttons --width=680 --height=560 \\
    --title=BugOS --text="Installing BugOS did not work. If you had already pressed Install, the disk may be erased or changed. Take a photo of this screen and report it at github.com/253UgurSahin/BugOS/issues\nThat page is public: check the photo for your name, your computer's name or other personal details first.\n\nHet installeren van BugOS is niet gelukt. Had je al op Installeren gedrukt, dan kan de schijf gewist of veranderd zijn. Maak een foto van dit scherm en meld het op github.com/253UgurSahin/BugOS/issues\nDie pagina is openbaar: kijk eerst of je naam, de naam van je computer of andere persoonlijke gegevens op de foto staan."
%end

# BugOS installeren: van internet (gewone stick) of van de stick zelf (offline stick), zie stap 1.
ostreecontainer ${INSTALL_BRON} --no-signature-verification
%include /usr/share/anaconda/post-scripts/bugos-updates.ks

# Merkteken voor bugos-install: het installeren is gelukt. Dit is de laatste echte stap (daarna kopieert Anaconda
# alleen nog zijn logboeken en zet het de SELinux-labels); ging er eerder iets mis, dan komt Anaconda hier niet.
# Regel 1 = seconden sinds het opstarten (de klok kan tijdens het installeren verzetten), regel 2 = de gekozen taal.
# Anaconda schrijft LANG="nl_NL.UTF-8" (met aanhalingstekens); lukt dat lezen niet, dan de taal van Anaconda zelf.
# Leesbaar voor de live-gebruiker (0644), wat de umask ook is.
%post --nochroot
install -d -m 0755 /run/bugos-install
taal="\$(sed -n 's/^LANG=//p' "\${ANA_INSTALL_PATH:-/mnt/sysroot}/etc/locale.conf" 2>/dev/null | tr -d '"' | head -n 1)"
[ -n "\$taal" ] || taal="\${LANG:-}"
printf '%s\n%s\n' "\$(cut -d. -f1 /proc/uptime)" "\$taal" >/run/bugos-install/gelukt
chmod 0644 /run/bugos-install/gelukt
%end
EOF

# Na het installeren: updates voortaan van GitHub halen, van de gewone tag (latest). BugOS kwam van een vaste
# versie (digest) of van de OCI-map op de stick; zonder dit zou de computer daar naar updates blijven zoeken.
# bootc switch --mutate-in-place past alleen die verwijzing aan, er wordt niets gedownload.
cat >/usr/share/anaconda/post-scripts/bugos-updates.ks <<EOF
%post --erroronfail --log=/tmp/bugos_logs/bootc-switch.log
bootc switch --mutate-in-place --transport registry ${IMAGE_REF}
%end
EOF

# Nvidia-versie: de stuurprogramma's zijn ondertekend met de sleutel van
# Universal Blue. Die moet bij Secure Boot één keer worden toegevoegd.
if [ "$BUGOS_VARIANT" = nvidia ]; then
    mkdir -p /usr/share/bugos
    # Vaste versie (commit) en controlegetal: de pc gaat deze sleutel vertrouwen, dus nooit
    # zomaar "wat er nu op main staat". Nieuwe sleutel bij Universal Blue? Dan hier beide bijwerken.
    SB_COMMIT=20fce9fe76de494ff901f017a50d6f4dfc1661e0
    SB_SHA256=4e5c68474cb133fd8984d9599762cece9100c3e6cd8a9709aeaabd85dd9e70d1
    curl -fsSL --retry 3 -o /usr/share/bugos/sb_pubkey.der \
        "https://github.com/ublue-os/akmods/raw/${SB_COMMIT}/certs/public_key.der"
    echo "${SB_SHA256}  /usr/share/bugos/sb_pubkey.der" | sha256sum -c -
    cat >>/usr/share/anaconda/post-scripts/bugos-updates.ks <<'EOF'
%post --nochroot --log=/tmp/bugos_logs/secureboot.log
if [ -d /sys/firmware/efi ] && mokutil --sb-state 2>/dev/null | grep -q enabled; then
    # Zonder dit telt het blauwe scherm 10 seconden af en start de computer door: dan is de sleutel weg (U289).
    mokutil --timeout -1 || true
    if printf 'bugos\nbugos\n' | mokutil --import /usr/share/bugos/sb_pubkey.der; then
        run0 --user=liveuser --setenv=WAYLAND_DISPLAY=wayland-0 --setenv=DISPLAY=:0 \
            yad --on-top --width=560 --title=BugOS --button=OK:0 \
            --text="<b>One more step when the computer restarts</b>\n\nYour computer will show a blue screen (MOK Manager). <b>Press a key</b> when it says 'Press any key'. Then choose:\n  1. <b>Enroll MOK</b>\n  2. <b>Continue</b>\n  3. <b>Yes</b>\n  4. Type the password: <b>bugos</b>\n  5. <b>Reboot</b>\n\nThis is needed so your Nvidia graphics card works properly.\n\n<b>Nog één stap als de computer opnieuw opstart</b>\n\nJe ziet een blauw scherm (MOK Manager). <b>Druk op een toets</b> als er 'Press any key' staat. Kies daarna:\n  1. <b>Enroll MOK</b>\n  2. <b>Continue</b>\n  3. <b>Yes</b>\n  4. Typ het wachtwoord: <b>bugos</b>\n  5. <b>Reboot</b>\n\nDit is nodig zodat je Nvidia-videokaart goed werkt." || true
    else
        echo "BugOS: mokutil --import lukte niet" >&2
        run0 --user=liveuser --setenv=WAYLAND_DISPLAY=wayland-0 --setenv=DISPLAY=:0 \
            yad --on-top --width=560 --title=BugOS --button=OK:0 \
            --text="<b>The Nvidia key could not be added</b>\n\nBugOS is installed, but with Secure Boot on, the Nvidia driver may not start.\nTurn Secure Boot off in the BIOS/UEFI settings (search the internet for your computer's model and 'Secure Boot off').\n\n<b>De Nvidia-sleutel kon niet worden toegevoegd</b>\n\nBugOS is geïnstalleerd, maar met Secure Boot aan start het Nvidia-stuurprogramma misschien niet.\nZet Secure Boot uit in de BIOS/UEFI-instellingen (zoek op internet naar het type van je computer en 'Secure Boot uitzetten')." || true
    fi
fi
%end
EOF
fi

# ---------------------------------------------------------------------------
# 4. De live-omgeving zelf.
# ---------------------------------------------------------------------------
# Welkomstscherm met "Proberen" of "Installeren".
install -Dm0644 "$SRC/bugos-live.desktop" /etc/xdg/autostart/bugos-live.desktop
# The same file in /usr/share/applications (NoDisplay): KWin finds a window's icon by its app id (bugos-live)
# there, for the BugOS icon on the left of the title bar.
install -Dm0644 "$SRC/bugos-live.desktop" /usr/share/applications/bugos-live.desktop
install -Dm0755 "$SRC/bugos-live" /usr/bin/bugos-live
# bugos-live gebruikt onderdelen van BugOS zelf (bugos_ui.vraag_ja, op_achtergrond, ...). Is BASE_IMAGE een oudere
# BugOS zonder die onderdelen, dan zou het welkomstscherm op de stick zonder melding niet opengaan. Dan liever hier
# stoppen: laad het programma (zonder het te starten), dan zijn alle imports nagekeken.
QT_QPA_PLATFORM=offscreen python3 - <<'PY'
import importlib.machinery
import importlib.util

lader = importlib.machinery.SourceFileLoader("bugos_live", "/usr/bin/bugos-live")
spec = importlib.util.spec_from_loader("bugos_live", lader)
try:
    lader.exec_module(importlib.util.module_from_spec(spec))
except ImportError as e:
    raise SystemExit(f"bugos-live past niet bij deze BugOS (BASE_IMAGE te oud?): {e}") from e
PY

# Precies één installeer-knop, en die heet BugOS.
# De live-scripts van Fedora (livesys-kde) zetten liveinst.desktop
# ("Install to Hard Drive", met een leeg pictogram) vanzelf op het bureaublad
# en in het menu. In plaats van er een tweede knop naast te zetten, maken we
# van dát bestand de BugOS-knop. Zo staat er altijd maar één.
# 0755: livesys kopieert hem naar het bureaublad; met het uitvoerbit vraagt
# KDE niet of je deze "onbekende starter" wel vertrouwt.
install -Dm0755 "$SRC/bugos-install.desktop" /usr/share/applications/liveinst.desktop
rm -f /usr/share/applications/bugos-install.desktop /etc/skel/Desktop/bugos-install.desktop
# Anaconda's eigen bureaubladhulpje (doet op deze stick niets) en BugOS'
# automatisch openen van interne schijven: dat laatste kan het verkleinen of
# wissen van Windows laten mislukken ("apparaat bezet"). Op de stick dus niet.
rm -f /etc/xdg/autostart/liveinst-setup.desktop /etc/xdg/autostart/bugos-open-drives.desktop
# Geen vraag om een "portemonnee"-wachtwoord (KWallet) op de stick.
printf '[Wallet]\nEnabled=false\n' >/etc/xdg/kwalletrc

# Dingen die op een live-stick niet horen te draaien.
# Updates en het klaarzetten van apps zouden op de stick honderden MB binnen-
# halen, in het geheugen (de stick kan niet schrijven). Dat maakt hem traag en
# het geheugen kan vollopen. Na het installeren draaien ze gewoon wel (dit
# geldt alleen voor de stick).
for s in rpm-ostreed-automatic.timer bugos-update-apps.timer uupd.timer rpm-ostree-countme.service \
    bootloader-update.service bugos-first-boot.service bugos-first-boot.timer \
    flatpak-preinstall.service brew-setup.service brew-update.timer brew-upgrade.timer \
    rpm-ostree-countme.timer ublue-system-setup.service tailscaled.service; do
    systemctl disable "$s" 2>/dev/null || true
done
systemctl --global disable bugos-updatecheck.timer 2>/dev/null || true
systemctl --global disable ublue-user-setup.service 2>/dev/null || true

# Taal op de stick: Engels, met het Amerikaanse toetsenbord. Alle BugOS-
# schermen zijn er ook in andere talen (zie docs/TRANSLATING.md); in het
# installatieprogramma kies je zelf de taal en het toetsenbord voor de computer.
echo "LANG=en_US.UTF-8" >/etc/locale.conf
echo "KEYMAP=us" >/etc/vconsole.conf
mkdir -p /etc/X11/xorg.conf.d
cat >/etc/X11/xorg.conf.d/00-keyboard.conf <<'EOF'
Section "InputClass"
    Identifier "system-keyboard"
    MatchIsKeyboard "on"
    Option "XkbLayout" "us"
EndSection
EOF

# De klok op de stick: een 24-uursklok en een datum die iedereen goed leest (22:40 en 2026-11-12), in plaats van de
# Amerikaanse notatie (10:40 PM en 11/12/26; dat laatste leest de halve wereld als 11 december). Alleen LC_TIME: de
# taal blijft Engels. Alleen op de stick: plasma-localerc in /etc/xdg geldt voor de live-gebruiker (Plasma zet
# [Formats] bij het inloggen in de omgeving); het geïnstalleerde BugOS komt uit de OCI-map en krijgt dit niet.
# Waarom en_SE: van de Engelse notaties is dat de enige met ISO-datums én 24 uur (Qt: 'HH:mm' en 'yyyy-MM-dd'), en
# glibc kent hem (glibc-all-langpacks), dus geen setlocale-waarschuwingen in de terminal.
# De tijdzone blijft UTC (zie stap 5): BugOS vraagt nooit waar je bent. In het installatieprogramma kies je de echte
# zone voor de computer (geraden uit je taal). Ontbreekt en_SE ooit, dan blijft de klok zoals hij was (geen fout).
# grep zonder -q leest alles: met pipefail kan -q 'locale -a' anders een SIGPIPE geven (en dan lijkt het mislukt).
if locale -a 2>/dev/null | grep -x 'en_SE.utf8' >/dev/null; then
    printf '[Formats]\nLC_TIME=en_SE.UTF-8\n' >/etc/xdg/plasma-localerc
else
    echo "Let op: glibc kent en_SE niet; de klok op de stick blijft in de Amerikaanse notatie" >&2
fi

# Het installatieprogramma in BugOS-kleuren, met het lieveheersbeestje.
# Het programma (Anaconda WebUI) haalt zijn logo en kleuren uit de
# "branding" van Cockpit. Zonder eigen map kreeg je die van Fedora: blauw,
# met het Fedora-logo. /etc/cockpit/branding wordt als eerste gelezen,
# wat er ook in os-release staat.
[ -f /usr/share/bugos/brand/mark-dark-256.png ] || {
    echo "Basisbeeld te oud: /usr/share/bugos/brand ontbreekt (eerst BugOS opnieuw bouwen)" >&2
    exit 1
}
BRANDING=/etc/cockpit/branding
mkdir -p "$BRANDING"
install -m0644 /usr/share/bugos/brand/mark-dark-256.png "$BRANDING/logo.png"
install -m0644 /usr/share/bugos/brand/mark-256.png "$BRANDING/apple-touch-icon.png"
install -m0644 /usr/share/bugos/brand/mark-256.png "$BRANDING/favicon.ico"
cat >"$BRANDING/branding.css" <<'EOF'
/* BugOS: het installatieprogramma in de huisstijl (docs/BRAND.md). */
#badge {
    inline-size: 80px;
    block-size: 80px;
    background-image: url("logo.png");
    background-size: contain;
    background-repeat: no-repeat;
}

#brand::before {
    content: "BugOS";
}

.anaconda {
    /* De balk bovenaan: rustig donker (inkt), zodat rood alleen voor de knop is. */
    --brand-default-light: #2A2B31;
    --brand-default: #16171C;
    --brand-default-dark: #0E0F13;

    .logo {
        background-image: url("logo.png");
        /* Het programma maakt het logo normaal wit; ons beestje blijft in kleur. */
        filter: none;
        mix-blend-mode: normal;
    }
}

:not(.pf-v6-theme-dark) .anaconda {
    /* Knoppen en keuzes: lieveheersbeestjesrood. */
    --pf-t--global--color--brand--default: #DE2F3E;
    --pf-t--global--color--brand--hover: #C41D3A;
}

.pf-v6-theme-dark .anaconda {
    --pf-t--global--color--brand--default: #EE3F49;
    --pf-t--global--color--brand--hover: #DE2F3E;
}

/* Weg met de Fedora-dingen: de QR-code en link naar het Fedora-forum op het
   laatste scherm, "Fout melden" (Red Hat Bugzilla) en "Over Fedora" in het
   menu, en het vinkje voor een root-account (heeft een gewone gebruiker niet
   nodig). */
.anaconda .feedback-section {
    display: none;
}
#about-modal-dropdown-item-report,
#about-modal-dropdown-item-about,
.pf-v6-c-menu__list-item:has(#about-modal-dropdown-item-report),
.pf-v6-c-menu__list-item:has(#about-modal-dropdown-item-about) {
    display: none !important;
}
.anaconda .pf-v6-c-form__section:has(#anaconda-screen-accounts-root-account-enable-root-account) {
    display: none;
}

/* Datum en tijd. Geen vinkje 'tijdzone automatisch': BugOS vraagt nooit waar je bent (geen plaatsbepaling),
   dus het vinkje deed niets en hield de keuzelijsten vast (bugos_webui.py zet het uit). De hele regel weg,
   anders blijft er een lege strook staan. Het vinkje voor de klok zelf (NTP, #...-auto-date-time) blijft wel
   staan, en aan: dat vraagt alleen de tijd, niet waar je bent. */
.anaconda .pf-v6-l-stack__item:has(> .pf-v6-l-flex > * > .pf-v6-c-check > #anaconda-screen-date-time-auto-timezone) {
    display: none;
}
/* De keuzelijsten sprongen in onder dat vinkje; nu staan ze gewoon onder de kop 'Tijdzone'. */
.anaconda .anaconda-screen-date-time__indent:has(#anaconda-screen-date-time-region-toggle) {
    margin-inline-start: 0;
}
/* Altijd even laten nakijken: in het Engels staat er New York tot je zelf kiest. Alleen Engels en Nederlands
   (BugOS' eigen talen); de pagina zet zijn taal in <html lang>. */
html:lang(en) .anaconda .anaconda-screen-date-time__indent:has(#anaconda-screen-date-time-region-toggle)::after,
html:lang(nl) .anaconda .anaconda-screen-date-time__indent:has(#anaconda-screen-date-time-region-toggle)::after {
    flex-basis: 100%;
    color: var(--pf-t--global--text--color--subtle);
    content: "Is this where you live? If not, choose your region and city.";
}
html:lang(nl) .anaconda .anaconda-screen-date-time__indent:has(#anaconda-screen-date-time-region-toggle)::after {
    content: "Woon je hier? Zo niet, kies dan je regio en je stad.";
}
/* Zelf tijdservers kiezen is iets voor kenners (kan later via Instellingen > Geavanceerd). */
#anaconda-screen-date-time-configure-ntp {
    display: none !important;
}

/* Onze letters (zitten in BugOS). */
.anaconda {
    --pf-t--global--font--family--body: "Inter", sans-serif;
    --pf-t--global--font--family--heading: "Funnel Display", "Inter", sans-serif;
}
EOF

# Voor de zekerheid ook op de plek die Cockpit op naam van het systeem kiest
# (ID uit os-release, bij ons "bugos"), mocht /etc/cockpit/branding niet
# gelezen worden.
mkdir -p "/usr/share/cockpit/branding/${ID}"
cp -a "$BRANDING"/. "/usr/share/cockpit/branding/${ID}/"

# Het installatieprogramma heeft veel ruimte nodig in /var/tmp: het zet elk
# onderdeel van BugOS daar eerst helemaal neer. 75% van het geheugen, zodat
# het ook op een pc met weinig geheugen lukt.
find /var/tmp -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null || true
mkdir -p /var/tmp
cat >/etc/systemd/system/var-tmp.mount <<'EOF'
[Unit]
Description=Larger temporary folder for the live USB

[Mount]
What=tmpfs
Where=/var/tmp
Type=tmpfs
Options=size=75%%,nr_inodes=1m

[Install]
WantedBy=local-fs.target
EOF
systemctl enable var-tmp.mount

# ---------------------------------------------------------------------------
# 5. Wat Titanoboa/image-builder nodig heeft om een ISO te maken.
# ---------------------------------------------------------------------------
dnf install -y grub2-efi-x64-cdboot xorriso isomd5sum
mkdir -p /boot/efi
cp -av /usr/lib/efi/*/*/EFI /boot/efi/
cp -v /boot/efi/EFI/fedora/grubx64.efi /boot/efi/EFI/BOOT/fbx64.efi || true
rm -f /etc/localtime
systemd-firstboot --timezone UTC
mkdir -p /usr/lib/bootc-image-builder
cp "$SRC/iso.yaml" /usr/lib/bootc-image-builder/iso.yaml
# Het merkteken voor BugOS Switch (Windows): 'deze ISO start ook van een exFAT-stick met label BUGOS'. De Switch
# leest het in grub.cfg; zonder merkteken schrijft hij de ISO op de oude manier (de hele stick voor BugOS).
# De kernel geeft een onbekende optie als deze gewoon door; niets in BugOS doet er iets mee.
if [ "$BUGOS_STICK_EXFAT" = 1 ]; then
    sed -i 's/ rd\.live\.image/ rd.live.image bugos.stick=2/' /usr/lib/bootc-image-builder/iso.yaml
fi
grep -n 'linux:' /usr/lib/bootc-image-builder/iso.yaml
