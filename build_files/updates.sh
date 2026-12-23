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

dnf5 upgrade -y --refresh "${WITHOUT[@]}"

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
# metadata as the upgrade just now, so nothing that Fedora publishes in the meantime is on it.
mkdir -p /usr/share/bugos
dnf5 -q advisory list --updates --security "${WITHOUT[@]}" >/usr/share/bugos/security-updates-left

# The boot loader that new installations get, and that computers update to (bootupd): from the packages of now. What rpm puts
# in /boot is not used: on a computer /boot is a place of its own. And style.sh makes the initramfs with the BugOS boot screen;
# the one that came with the kernel would only make every update of BugOS 250 MB bigger.
bootupctl backend generate-update-metadata
find /boot -mindepth 1 -delete
rm -f /usr/lib/modules/*/initramfs.img
