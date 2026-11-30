#!/usr/bin/bash
# echt.sh - het BugOS-opstartscherm met de ECHTE Plymouth van Fedora 44, in een virtuele computer, met een
# versleutelde schijf. Maakt schermafdrukken van elk scherm (opstarten, wachtwoord, 3 bolletjes, Caps Lock, fout
# wachtwoord, ontgrendeld, een melding, uitzetten en bijwerken).
#
#   bash tools/plymouth/echt.sh <uitmap> [breedte hoogte [schaal]]      bijv. uit/ 1360 768, of uit/ 2560 1600 2
#
# Waarom: preview.py is een nabootsing; dit is wat een gebruiker echt ziet. Het script bouwt (één keer) een
# Fedora 44-container met kernel, dracut, Plymouth, cryptsetup en QEMU, maakt daarin een initramfs met het thema uit
# deze repo (zoals build_files/style.sh dat doet: keymap-render.png uit spinner, plymouth-set-default-theme bugos),
# maakt een LUKS-schijfje (wachtwoord 'testtest') en start QEMU zonder scherm. Een klein Python-script typt via de
# QEMU-monitor en bewaart schermafdrukken; een hulpdienst in de initramfs (99bugosproef) schakelt na het ontgrendelen
# de andere standen in (melding, uitzetten, bijwerken) en meldt elke stap op de seriële poort.
#
# Nodig: podman of docker en internet (Fedora-pakketten, alleen de eerste keer). Geen KVM nodig (wel trager: ~2
# minuten per maat). Breedte: een veelvoud van 8 (de virtuele videokaart kan 1366 niet netjes; neem 1360).
# Niets hiervan komt in BugOS zelf; het is alleen een proefbank.
set -euo pipefail
uit="${1:?gebruik: echt.sh <uitmap> [breedte hoogte [schaal]]}"
breedte="${2:-1360}"; hoogte="${3:-768}"; schaal="${4:-1}"
repo="$(cd "$(dirname "$0")/../.." && pwd)"
mkdir -p "$uit"; uit="$(cd "$uit" && pwd)"
motor="$(command -v podman || command -v docker)" || { echo "podman of docker nodig" >&2; exit 1; }
werk="$(mktemp -d)"; trap 'rm -rf "$werk"' EXIT
# Op Windows (Git Bash met Docker Desktop) wil docker Windows-paden, en mag Git Bash de paden niet ombuigen.
pad() { if command -v cygpath >/dev/null; then cygpath -w "$1"; else printf '%s' "$1"; fi; }
export MSYS_NO_PATHCONV=1

# --- de container (Fedora 44, net als BugOS) ---------------------------------------------------------------------
cat >"$werk/Containerfile" <<'EOF'
FROM registry.fedoraproject.org/fedora:44
# kernel-install zou bij het installeren meteen zelf een initramfs bouwen: overslaan, dat doet het script.
RUN mkdir -p /etc/kernel/install.d && for f in 50-dracut.install 51-dracut-rescue.install 90-loaderentry.install \
        90-uki-copy.install 92-crashkernel.install 60-kdump.install; do ln -sf /dev/null /etc/kernel/install.d/$f; done
RUN dnf -y install --setopt=install_weak_deps=False kernel-core kernel-modules dracut systemd systemd-udev \
        plymouth plymouth-plugin-two-step plymouth-plugin-label plymouth-theme-spinner plymouth-scripts \
        cryptsetup device-mapper qemu-system-x86-core python3 python3-pillow kbd xkeyboard-config \
        google-noto-sans-fonts fontconfig procps-ng util-linux && dnf clean all
EOF
"$motor" build -q -t localhost/bugos-plymouth-proef -f "$(pad "$werk/Containerfile")" "$(pad "$werk")" >/dev/null

# --- de hulpdienst in de initramfs: na het ontgrendelen de andere standen laten zien -----------------------------
mkdir -p "$werk/99bugosproef"
cat >"$werk/99bugosproef/module-setup.sh" <<'EOF'
#!/usr/bin/bash
# Alleen voor deze proef (dracut --add bugosproef).
check() { return 255; }
depends() { echo plymouth; }
install() {
    inst_simple "$moddir/bugos-proef.service" "$systemdsystemunitdir/bugos-proef.service"
    inst_script "$moddir/proef.sh" /usr/bin/bugos-proef
    inst_multiple sleep
    $SYSTEMCTL -q --root "$initdir" add-wants initrd.target bugos-proef.service
}
EOF
cat >"$werk/99bugosproef/bugos-proef.service" <<'EOF'
[Unit]
Description=BugOS Plymouth-proef
After=cryptsetup.target plymouth-start.service
DefaultDependencies=no
[Service]
Type=simple
ExecStart=/usr/bin/bugos-proef
EOF
cat >"$werk/99bugosproef/proef.sh" <<'EOF'
#!/usr/bin/bash
# Elke stap meldt zich op de seriële poort; stuur.py maakt dan een schermafdruk.
m() { echo "BUGOSMARK $1" >/dev/ttyS0; }
sleep 3; m ontgrendeld; sleep 5
plymouth display-message --text="Bericht van fsck (proef)"; sleep 1; m bericht; sleep 4
plymouth display-message --text=""
plymouth change-mode --shutdown; sleep 1; m uitzetten; sleep 5
plymouth change-mode --updates; plymouth system-update --progress=42; sleep 1; m bijwerken; sleep 5
m klaar
EOF
chmod +x "$werk/99bugosproef/"*.sh

# --- typen en kijken via de QEMU-monitor ---------------------------------------------------------------------------
cat >"$werk/stuur.py" <<'EOF'
import os, socket, sys, time
from PIL import Image
sock, serieel, uit = sys.argv[1:4]
for _ in range(100):
    if os.path.exists(sock):
        break
    time.sleep(0.2)
s = socket.socket(socket.AF_UNIX); s.connect(sock); s.settimeout(2)
def opdracht(c):
    s.sendall((c + "\n").encode()); time.sleep(0.3)
    try:
        s.recv(65536)
    except OSError:
        pass
def afdruk(naam):
    p = f"{uit}/{naam}.png"; opdracht(f"screendump {p} -f png"); time.sleep(0.5); return p
def veld_te_zien():
    # Het witte wachtwoordveld: genoeg bijna-witte pixels in het midden van het scherm.
    im = Image.open(afdruk("_kijk")).convert("RGB"); b, h = im.size
    return sum(1 for y in range(h // 4, 3 * h // 4, 3) for x in range(b // 3, 2 * b // 3, 3)
               if min(im.getpixel((x, y))) > 225) > 200
def gezien(woord):
    try:
        return woord in open(serieel, errors="replace").read()
    except FileNotFoundError:
        return False
def typ(tekst):
    for c in tekst:
        opdracht(f"sendkey {c}")
begin = time.time(); n = 0
while not veld_te_zien():
    n += 1
    if n % 5 == 1:
        os.replace(f"{uit}/_kijk.png", f"{uit}/opstarten-{n:03d}.png")
    if time.time() - begin > 400:
        afdruk("geen-veld"); print("FOUT  geen wachtwoordveld te zien"); sys.exit(1)
    time.sleep(1)
print(f"OK    wachtwoordveld na {time.time() - begin:.0f} s")
time.sleep(2); afdruk("wachtwoord-leeg")
typ("abc"); time.sleep(1.5); afdruk("wachtwoord-3")
opdracht("sendkey caps_lock"); time.sleep(1.5); afdruk("capslock"); opdracht("sendkey caps_lock")
for _ in range(3):
    opdracht("sendkey backspace")
typ("fout"); opdracht("sendkey ret"); time.sleep(8); afdruk("na-fout")
typ("testtest"); opdracht("sendkey ret")
for stap in ("ontgrendeld", "bericht", "uitzetten", "bijwerken"):
    t0 = time.time()
    while not gezien("BUGOSMARK " + stap):
        if time.time() - t0 > 120:
            print(f"FOUT  stap '{stap}' kwam niet (ontgrendelen mislukt?)"); sys.exit(1)
        time.sleep(0.5)
    time.sleep(1.5); afdruk(stap)
os.remove(f"{uit}/_kijk.png")
print(f"OK    alle schermen in {uit}")
EOF

# --- in de container: thema zetten zoals style.sh, initramfs maken, opstarten ----------------------------------------
cat >"$werk/binnen.sh" <<'EOF'
#!/usr/bin/bash
set -euo pipefail
B=$1; H=$2; S=$3
T=/usr/share/plymouth/themes
cp -r /repo/system_files/usr/share/plymouth/themes/bugos "$T/"
install -m0644 "$T/spinner/keymap-render.png" "$T/bugos/keymap-render.png"
plymouth-set-default-theme bugos
echo "thema: $(plymouth-set-default-theme)"
cp -r /werk/99bugosproef /usr/lib/dracut/modules.d/
KVER=$(ls /usr/lib/modules | head -1)
# Alleen de stuurprogramma's van de virtuele computer: dan is de initramfs klein en start hij snel.
dracut -q --no-hostonly --kver "$KVER" --zstd -f --add bugosproef \
    --drivers "virtio_pci virtio_blk bochs dm_crypt dm_mod" /tmp/initrd.img 2>/dev/null
lsinitrd /tmp/initrd.img >/uit/lsinitrd.txt 2>&1 || true
truncate -s 64M /tmp/luks.img
printf testtest | cryptsetup luksFormat -q --type luks2 --pbkdf pbkdf2 --pbkdf-force-iterations 1000 /tmp/luks.img -
UUID=$(cryptsetup luksUUID /tmp/luks.img)
qemu-system-x86_64 -m 1536 -smp 2 -kernel "/usr/lib/modules/$KVER/vmlinuz" -initrd /tmp/initrd.img \
    -append "rhgb quiet rd.luks.uuid=$UUID root=/dev/mapper/luks-$UUID vconsole.keymap=us console=tty0 console=ttyS0 plymouth.ignore-serial-consoles video=${B}x${H} plymouth.force-scale=$S rd.udev.log_level=3 systemd.show_status=false" \
    -device "VGA,edid=on,xres=$B,yres=$H,vgamem_mb=64" -drive file=/tmp/luks.img,if=virtio,format=raw \
    -display none -monitor unix:/tmp/mon.sock,server,nowait -serial file:/tmp/serieel.log &
python3 /werk/stuur.py /tmp/mon.sock /tmp/serieel.log /uit
kill %1 2>/dev/null || true
EOF
"$motor" run --rm -v "$(pad "$repo"):/repo:ro" -v "$(pad "$werk"):/werk:ro" -v "$(pad "$uit"):/uit" \
    localhost/bugos-plymouth-proef \
    bash /werk/binnen.sh "$breedte" "$hoogte" "$schaal"
