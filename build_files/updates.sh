#!/usr/bin/bash
# BugOS - Fedora's updates
# ========================
# Runs once, in the first stage of the build (Containerfile); everything else in BugOS is built on the result.
#
# The base image is a copy of Fedora of the day it was made, and it can be weeks old: Universal Blue did not make its
# kinoite-main:44 again after 4 December 2026. The BugOS of 21 December, built on that one, missed 22 security updates that
# Fedora had published (X021). So every build brings them itself.
# Always the whole system at once, never a few packages: a part that is newer than the rest breaks (D-09 in build.sh).

set -ouex pipefail

WITHOUT=()
# BugOS for Nvidia: /nvidia is Universal Blue's image with the Nvidia driver (DRIVERS_IMAGE in the Containerfile); it is empty for
# the normal BugOS. The driver is made and signed for exactly one kernel, and that kernel is in the same image. With another one
# there is no picture. So Fedora's kernel stays out of the update here, and this one comes in below, together with the driver.
KERNEL=()
KERNEL_VERSION=""
if [ -d /nvidia/rpms ]; then
    KERNEL_VERSION="$(sed -n 's|^KERNEL_VERSION=||p' /nvidia/rpms/kmods/nvidia-vars)"
    for name in kernel kernel-core kernel-modules kernel-modules-core kernel-modules-extra; do
        KERNEL+=("/nvidia/kernel-rpms/$name-$KERNEL_VERSION.rpm")
    done
    WITHOUT=("--exclude=kernel,kernel-core,kernel-modules,kernel-modules-core,kernel-modules-extra")
fi
REPOS=()
# From negativo17 (ffmpeg and other codecs) and Cisco (openh264) only newer versions of what the base image has. They also
# have packages that say that they replace Fedora's own, and nobody chose those for BugOS.
HERE="$(rpm -qa --qf '%{NAME},')"
# Since Fedora 45 Fedora's own repositories (Cisco's too) are in /usr. (dnf5 stops at an option for one that is not there.)
for repo in fedora-multimedia fedora-cisco-openh264; do
    if grep -qsxF "[$repo]" /etc/yum.repos.d/*.repo /usr/share/dnf5/repos.d/*.repo; then
        REPOS+=(--setopt="$repo.includepkgs=$HERE")
    fi
done

# The base image changes files of Fedora's packages, so that they fit a system that comes as one image: where the home folders are
# for SELinux, how a kernel is put in place, which units stay off. An update of such a package puts its own file back (rpm leaves
# only configuration in /etc alone). So: remember them now, and do it again afterwards. Without this SELinux knew no home folder
# any more, and signing in to a new account could not write there (B743). What packages have in these places is not in the image.
KEPT="$(mktemp -d)"
LEFT_OUT=()
rpm -Va --nodeps --noscripts --nomtime --nomode --nouser --nogroup --nolinkto --nordev --nocaps >"$KEPT.list" || true
while read -r state file; do
    if [ "$state" = missing ]; then
        LEFT_OUT+=("$file")
    else
        cp -a --parents "$file" "$KEPT"
    fi
done < <(awk -v skip='\\.pyc$|^/(afs|boot|run|var|usr/local|usr/etc)(/|$)' \
    '{ file = substr($0, index($0, "/")) } file !~ skip { print $1, file }' "$KEPT.list")

dnf5 upgrade -y --refresh "${WITHOUT[@]}" "${REPOS[@]}"

if [ -n "$KERNEL_VERSION" ]; then
    # As Universal Blue does it: first the old kernel out, else there are two. Then its own script puts the driver in; that is how
    # the Nvidia base image was made that BugOS had until Universal Blue stopped it (7 November 2026).
    rpm --erase --nodeps kernel kernel-core kernel-modules kernel-modules-core kernel-modules-extra
    dnf5 install -y "${KERNEL[@]}"
    # The script asks a server of Copr where Universal Blue's own packages are, unless that is known here already. That server does
    # not always answer (30 December 2026), and the one with the packages did. It is only for this script: BugOS does not keep it.
    cat >/etc/yum.repos.d/_copr_ublue-os-staging.repo <<'REPO'
[copr:copr.fedorainfracloud.org:ublue-os:staging]
name=Copr repo for staging owned by ublue-os
baseurl=https://download.copr.fedorainfracloud.org/results/ublue-os/staging/fedora-$releasever-$basearch/
type=rpm-md
skip_if_unavailable=True
gpgcheck=1
gpgkey=https://download.copr.fedorainfracloud.org/results/ublue-os/staging/pubkey.gpg
repo_gpgcheck=0
enabled=0
enabled_metadata=1
REPO
    IMAGE_NAME=kinoite AKMODNV_PATH=/nvidia/rpms /nvidia/rpms/ublue-os/nvidia-install.sh
    rm -f /etc/yum.repos.d/_copr_ublue-os-staging.repo
    if [ "$(echo /usr/lib/modules/*/vmlinuz)" != "/usr/lib/modules/$KERNEL_VERSION/vmlinuz" ] \
        || ! modinfo -k "$KERNEL_VERSION" nvidia >/dev/null; then
        echo "The Nvidia driver does not fit the kernel ($KERNEL_VERSION expected): there would be no picture." >&2
        exit 1
    fi
fi

while read -r file; do
    { [ -e "$file" ] || [ -L "$file" ]; } || continue    # the package does not have it any more
    diff -q --no-dereference "$KEPT$file" "$file" >/dev/null && continue
    if [[ $file == *file_contexts.subs_dist ]]; then
        # The new list of the package, with the changes of the base image: rpm-ostree names the reason before each of them.
        sed 's|^/var/home[[:space:]]|# &|' "$file" >"$KEPT.new"
        awk '/^#/ && index($0, "/rpm-ostree/") { print; getline; print }' "$KEPT$file" >>"$KEPT.new"
        cat "$KEPT.new" >"$file"
    else
        cp -a --remove-destination "$KEPT$file" "$file"
    fi
    echo "Changed again, as the base image has it: $file"
done < <(find "$KEPT" ! -type d -printf '/%P\n')
for file in "${LEFT_OUT[@]}"; do
    if [ -f "$file" ] || [ -L "$file" ]; then
        rm -f "$file"
        echo "Left out again, as in the base image: $file"
    fi
done
rm -rf "$KEPT" "$KEPT.list" "$KEPT.new"

# SELinux's rules: the package has them in /var, and what an image has there does not come to a computer that updates. So the base
# image keeps them in /etc (store-root in semanage.conf), and there the new ones have to go; else the old ones stay in use.
RULES=/var/lib/selinux/targeted/active/modules/100
STORE=/etc/selinux/targeted/active/modules/100
if [ -d "$RULES" ]; then
    rm -rf "$STORE"
    cp -a "$RULES" "$STORE"
    rm -rf /var/lib/selinux /etc/selinux/targeted/contexts/files/file_contexts.pre
    semodule -B -n -s targeted
    # What the package does after its own update as well. (They end with 1 when there is nothing to do, which is normal.)
    /usr/libexec/selinux/varrun-convert.sh targeted || true
    /usr/libexec/selinux/binsbin-convert.sh targeted || true
fi
if [[ "$(matchpathcon -n /var/home/someone)" != *:user_home_dir_t:* ]]; then
    echo "SELinux does not know what a home folder is: signing in would go wrong. See file_contexts.subs_dist above." >&2
    exit 1
fi

# What another package keeps back (it needs the older version, most of the time for a few days). That is no reason to keep all
# the other updates from everybody: build.yml publishes this BugOS, and then fails with this list. It is asked of the same
# metadata as the upgrade just now, so nothing that Fedora publishes in the meantime is on it. In BugOS for Nvidia the kernel is on
# it too, when Fedora has a safer one than Universal Blue has made the driver for.
mkdir -p /usr/share/bugos
dnf5 -q advisory list --updates --security "${REPOS[@]}" >/usr/share/bugos/security-updates-left

# The boot loader that new installations get, and that computers update to (bootupd): from the packages of now. What rpm puts
# in /boot is not used: on a computer /boot is a place of its own. And style.sh makes the initramfs with the BugOS boot screen;
# the one that came with the kernel would only make every update of BugOS 250 MB bigger.
bootupctl backend generate-update-metadata
find /boot -mindepth 1 -delete
rm -f /usr/lib/modules/*/initramfs.img
