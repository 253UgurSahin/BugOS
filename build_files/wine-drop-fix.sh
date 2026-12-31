#!/usr/bin/bash
# Files dragged onto a Windows program arrive where they are dropped (the 'winefix' stage of the Containerfile).
#
# Wine before 12.0 sends dropped files (WM_DROPFILES) to the program's main window instead of the part under the pointer
# that accepts files (drag_drop_drop in dlls/user32/clipboard.c posts to 'hwnd', not to 'hwnd_drop'). A program with a
# file list in part of its window, such as MobaXterm, then gets nothing. Wine 12.0 has it right, but BugOS stays on the
# stable Wine of Fedora's release repo (build.sh), so this builds Wine's user32.dll again from the source of the Wine that
# is installed, with those lines fixed. Only user32.dll (32 and 64 bit) is built; the rest of Wine stays Fedora's.
# The Containerfile copies what is in /uit over the finished image.
#
# Output: /uit/usr/lib64/wine-wow64/wine/{i386,x86_64}-windows/user32.dll, or an empty /uit when this Wine does not need
# the fix. Anything that fails stops with a warning and an empty /uit: a missing fix must not hold back the security
# updates that the same build brings. tools/test_image.sh then fails on it.
set -uo pipefail

mkdir -p /uit /src
leave() { echo "WARNING: wine-drop-fix: $*" >&2; exit 0; }

rpm -q wine-core >/dev/null 2>&1 || leave "no wine-core in this image"
VERSION="$(rpm -q --qf '%{VERSION}' wine-core.x86_64)"
RELEASE="$(rpm -q --qf '%{RELEASE}' wine-core.x86_64)"
LIB=/usr/lib64/wine-wow64/wine
for arch in i386 x86_64; do
    [ -f "$LIB/$arch-windows/user32.dll" ] || leave "no $LIB/$arch-windows/user32.dll"
done
if grep -aq 'Sending WM_DROPFILES: hwnd_drop' "$LIB/x86_64-windows/user32.dll"; then
    echo "wine-drop-fix: Wine $VERSION already sends dropped files to the right window"
    exit 0
fi

dnf5 install -y --setopt=install_weak_deps=False gcc make flex bison gettext-devel cpio patch xz \
    mingw32-gcc mingw64-gcc || leave "the compiler could not be installed"

# The source package of exactly this Wine: from Fedora's source repo, else from its build system (which keeps old ones).
cd /src || leave "no /src"
dnf5 download --srpm --destdir=/src "wine-core-$VERSION-$RELEASE" ||
    curl -fsSL --retry 3 -o "wine-$VERSION-$RELEASE.src.rpm" \
        "https://kojipkgs.fedoraproject.org/packages/wine/$VERSION/$RELEASE/src/wine-$VERSION-$RELEASE.src.rpm" ||
    leave "no source package for wine-$VERSION-$RELEASE"
rpm2cpio ./*.src.rpm | cpio -idm --quiet || leave "the source package could not be unpacked"
tar -xf "wine-${VERSION//\~/-}.tar.xz" || leave "no wine-${VERSION//\~/-}.tar.xz in the source package"
cd "wine-${VERSION//\~/-}" || leave "no source folder wine-${VERSION//\~/-}"

# Fedora's own patches for user32, if it has any: without them this user32.dll would lose them.
for p in /src/*.patch; do
    grep -qs '^+++ [^ ]*dlls/user32/' "$p" || continue
    echo "wine-drop-fix: Fedora's patch $(basename "$p") changes user32, applying it"
    patch -p1 --no-backup-if-mismatch <"$p" || leave "Fedora's patch $(basename "$p") does not apply"
done

# The fix, as in Wine 12.0: the window that accepts files ('hwnd_drop') gets them.
sed -i '/Only send WM_DROPFILES if Drop/,/PostMessageW( *hwnd[a-z_]*, WM_DROPFILES/ {
    s/ScreenToClient( hwnd, /ScreenToClient( hwnd_drop, /
    s/GetClientRect( hwnd, /GetClientRect( hwnd_drop, /
    s/Sending WM_DROPFILES: hwnd %p/Sending WM_DROPFILES: hwnd_drop %p/
    s/files %p (%s)\\n", hwnd,/files %p (%s)\\n", hwnd_drop,/
    s/debugstr_w(files), hwnd,/debugstr_w(files), hwnd_drop,/
    s/PostMessageW( hwnd, WM_DROPFILES/PostMessageW( hwnd_drop, WM_DROPFILES/
}' dlls/user32/clipboard.c
if ! grep -q 'PostMessageW( hwnd_drop, WM_DROPFILES' dlls/user32/clipboard.c ||
    ! grep -q 'Sending WM_DROPFILES: hwnd_drop %p' dlls/user32/clipboard.c; then
    leave "dlls/user32/clipboard.c of Wine $VERSION is different: the fix does not fit"
fi

mkdir -p /src/build
cd /src/build || leave "no build folder"
"../wine-${VERSION//\~/-}/configure" --enable-archs=i386,x86_64 --without-x --without-freetype --disable-tests \
    >/src/configure.log 2>&1 || { tail -n 30 /src/configure.log >&2; leave "configure did not work"; }
make -j"$(nproc)" dlls/user32/i386-windows/user32.dll dlls/user32/x86_64-windows/user32.dll CROSSCFLAGS=-O2 \
    >/src/make.log 2>&1 || { tail -n 30 /src/make.log >&2; leave "user32.dll did not build"; }

for arch in i386 x86_64; do
    install -Dm755 "dlls/user32/$arch-windows/user32.dll" "/uit$LIB/$arch-windows/user32.dll" ||
        { rm -rf /uit/usr; leave "user32.dll ($arch) could not be copied"; }
done
echo "wine-drop-fix: user32.dll of Wine $VERSION built with the drag and drop fix"
