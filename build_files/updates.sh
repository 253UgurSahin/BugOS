#!/usr/bin/bash
# BugOS - Fedora's updates
# ========================
# Runs once, in the first stage of the build (Containerfile); everything else in BugOS is built on the result.
#
# The base image is a copy of Fedora of the day it was made, and it can be weeks old: Universal Blue stopped its Nvidia
# version on 7 November 2026, and its kinoite-main:44 was not made again after 4 December. The BugOS of 21 December, built
# on that one, missed 22 security updates that Fedora had published (X021). So every build brings them itself.
# Always the whole system at once, never a few packages: a part that is newer than the rest breaks (D-09 in build.sh).

set -ouex pipefail

WITHOUT=()
# The Nvidia driver in the base image is made and signed for exactly the kernel that is in there. With another kernel, or
# with a driver that is built on the computer itself, there is no picture. So those two stay as they are.
if DRIVER="$(rpm -q --qf '%{VERSION}' kmod-nvidia)"; then
    WITHOUT=(--exclude="kernel*$(rpm -qa --qf '%{NAME} %{VERSION}\n' | awk -v v="$DRIVER" '$2 == v {printf ",%s", $1}')")
fi
# From negativo17 (ffmpeg and other codecs) and Cisco (openh264) only newer versions of what the base image has. They also
# have packages that say that they replace Fedora's own, and nobody chose those for BugOS.
HERE="$(rpm -qa --qf '%{NAME},')"
for repo in fedora-multimedia fedora-cisco-openh264; do
    if grep -qsxF "[$repo]" /etc/yum.repos.d/*.repo; then    # (dnf5 stops at an option for one that is not there)
        WITHOUT+=(--setopt="$repo.includepkgs=$HERE")
    fi
done

dnf5 upgrade -y --refresh "${WITHOUT[@]}"

# What another package keeps back (it needs the older version, most of the time for a few days). That is no reason to keep all
# the other updates from everybody: build.yml publishes this BugOS, and then fails with this list. It is asked of the same
# metadata as the upgrade just now, so nothing that Fedora publishes in the meantime is on it.
mkdir -p /usr/share/bugos
dnf5 -q advisory list --updates --security "${WITHOUT[@]}" >/usr/share/bugos/security-updates-left

# The boot loader that new installations get, and that computers update to (bootupd): from the packages of now. What rpm puts
# in /boot is not used: on a computer /boot is a place of its own. And style.sh makes the initramfs with the BugOS boot screen;
# the one that came with the kernel would only make every update of BugOS 250 MB bigger.
bootupctl backend generate-update-metadata
find /boot -mindepth 1 -delete
rm -f /usr/lib/modules/*/initramfs.img
