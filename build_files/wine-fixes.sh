#!/usr/bin/bash
# BugOS's own changes to Wine (the 'winefix' stage of the Containerfile). BugOS stays on the stable Wine of Fedora's
# release repo (build.sh), so this builds a few of Wine's files again from the source of the Wine that is installed,
# with the changes below. The rest of Wine stays Fedora's. The Containerfile copies what is in /uit over the finished
# image.
#
# 1. Files dragged onto a Windows program arrive where they are dropped (user32.dll). Wine before 12.0 sends dropped
#    files (WM_DROPFILES) to the program's main window instead of the part under the pointer that accepts files
#    (drag_drop_drop in dlls/user32/clipboard.c posts to 'hwnd', not to 'hwnd_drop'). A program with a file list in part
#    of its window, such as MobaXterm, then gets nothing. Wine 12.0 has it right.
# 2. Windows programs get the BugOS file window (comdlg32.dll, shell32.dll, explorer.exe): Open, Save and "choose a
#    folder", and a folder that a program opens, show BugOS Files instead of Wine's own windows
#    (build_files/wine-dialogs, system_files/usr/libexec/bugos-wine-chooser).
#
# Output: /uit/usr/lib64/wine-wow64/wine/{i386,x86_64}-windows/ with the files that were built. A change that does not
# work stops with a warning and leaves Fedora's files in place: a missing change must not hold back the security
# updates that the same build brings. tools/test_image.sh then fails on it.
set -uo pipefail

CTX="$(cd "$(dirname "$0")" && pwd)"
mkdir -p /uit /src
warn() { echo "WARNING: wine-fixes: $*" >&2; }
leave() { warn "$*"; exit 0; }

rpm -q wine-core >/dev/null 2>&1 || leave "no wine-core in this image"
VERSION="$(rpm -q --qf '%{VERSION}' wine-core.x86_64)"
RELEASE="$(rpm -q --qf '%{RELEASE}' wine-core.x86_64)"
LIB=/usr/lib64/wine-wow64/wine
for arch in i386 x86_64; do
    [ -f "$LIB/$arch-windows/user32.dll" ] || leave "no $LIB/$arch-windows/user32.dll"
done

dnf5 install -y --setopt=install_weak_deps=False gcc make flex bison gettext-devel cpio patch xz \
    mingw32-gcc mingw64-gcc || leave "the compiler could not be installed"

# The source package of exactly this Wine: from Fedora's source repo, else from its build system (which keeps old ones).
cd /src || leave "no /src"
dnf5 download --srpm --destdir=/src "wine-core-$VERSION-$RELEASE" ||
    curl -fsSL --retry 3 -o "wine-$VERSION-$RELEASE.src.rpm" \
        "https://kojipkgs.fedoraproject.org/packages/wine/$VERSION/$RELEASE/src/wine-$VERSION-$RELEASE.src.rpm" ||
    leave "no source package for wine-$VERSION-$RELEASE"
rpm2cpio ./*.src.rpm | cpio -idm --quiet || leave "the source package could not be unpacked"
SOURCE="wine-${VERSION//\~/-}"
tar -xf "$SOURCE.tar.xz" || leave "no $SOURCE.tar.xz in the source package"
cd "$SOURCE" || leave "no source folder $SOURCE"

# Fedora's own patches for the parts that are built again, if it has any: without them these files would lose them.
for p in /src/*.patch; do
    grep -Eqs '^\+\+\+ [^ ]*(dlls/(user32|comdlg32|shell32)|programs/explorer)/' "$p" || continue
    echo "wine-fixes: applying Fedora's patch $(basename "$p")"
    patch -p1 --no-backup-if-mismatch <"$p" || leave "Fedora's patch $(basename "$p") does not apply"
done

# 1. Drag and drop, as in Wine 12.0: the window that accepts files ('hwnd_drop') gets them.
DROP=()
if grep -aq 'Sending WM_DROPFILES: hwnd_drop' "$LIB/x86_64-windows/user32.dll"; then
    echo "wine-fixes: Wine $VERSION already sends dropped files to the right window"
else
    sed -i '/Only send WM_DROPFILES if Drop/,/PostMessageW( *hwnd[a-z_]*, WM_DROPFILES/ {
        s/ScreenToClient( hwnd, /ScreenToClient( hwnd_drop, /
        s/GetClientRect( hwnd, /GetClientRect( hwnd_drop, /
        s/Sending WM_DROPFILES: hwnd %p/Sending WM_DROPFILES: hwnd_drop %p/
        s/files %p (%s)\\n", hwnd,/files %p (%s)\\n", hwnd_drop,/
        s/debugstr_w(files), hwnd,/debugstr_w(files), hwnd_drop,/
        s/PostMessageW( hwnd, WM_DROPFILES/PostMessageW( hwnd_drop, WM_DROPFILES/
    }' dlls/user32/clipboard.c
    if grep -q 'PostMessageW( hwnd_drop, WM_DROPFILES' dlls/user32/clipboard.c &&
        grep -q 'Sending WM_DROPFILES: hwnd_drop %p' dlls/user32/clipboard.c; then
        DROP=(dlls/user32/user32.dll)
    else
        warn "dlls/user32/clipboard.c of Wine $VERSION is different: the drag and drop fix does not fit"
    fi
fi

# 2. The BugOS file window. patch.py changes nothing when one of its places is not in this Wine.
DIALOGS=()
if python3 -I "$CTX/wine-dialogs/patch.py" "$PWD"; then
    DIALOGS=(dlls/comdlg32/comdlg32.dll dlls/shell32/shell32.dll programs/explorer/explorer.exe)
else
    warn "the file dialogs of Wine $VERSION are different: Windows programs keep Wine's own file windows"
fi
[ "${#DROP[@]}" -gt 0 ] || [ "${#DIALOGS[@]}" -gt 0 ] || leave "nothing to build"

mkdir -p /src/build
cd /src/build || leave "no build folder"
"../$SOURCE/configure" --enable-archs=i386,x86_64 --without-x --without-freetype --disable-tests \
    >/src/configure.log 2>&1 || { tail -n 30 /src/configure.log >&2; leave "configure did not work"; }

# Builds a group of files for both architectures and copies it to /uit only when all of them are there: a program
# must never get one of the two architectures, or half of a change.
build() {
    local name="$1" part arch targets=()
    shift
    for part in "$@"; do
        for arch in i386 x86_64; do
            targets+=("${part%/*}/$arch-windows/${part##*/}")
        done
    done
    make -j"$(nproc)" "${targets[@]}" CROSSCFLAGS=-O2 >"/src/make-$name.log" 2>&1 ||
        { tail -n 30 "/src/make-$name.log" >&2; warn "$name did not build"; return; }
    for part in "$@"; do
        for arch in i386 x86_64; do
            [ -f "$LIB/$arch-windows/${part##*/}" ] || { warn "no $LIB/$arch-windows/${part##*/}: $name left out"; return; }
        done
    done
    for part in "$@"; do
        for arch in i386 x86_64; do
            install -Dm755 "${part%/*}/$arch-windows/${part##*/}" "/uit$LIB/$arch-windows/${part##*/}" ||
                { rm -rf /uit/usr; leave "${part##*/} ($arch) could not be copied"; }
        done
    done
    echo "wine-fixes: $name of Wine $VERSION built"
}
[ "${#DROP[@]}" -eq 0 ] || build "drag and drop" "${DROP[@]}"
[ "${#DIALOGS[@]}" -eq 0 ] || build "the BugOS file window" "${DIALOGS[@]}"
