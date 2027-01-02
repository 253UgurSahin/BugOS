# BugOS - het bouwrecept
# ======================
# Jip-en-Janneke: dit bestand zegt "pak deze fundering, doe er onze
# BugOS-spullen in, en maak er een nieuw systeem van".
#
# BASE_IMAGE is the foundation, the same for every BugOS: ghcr.io/ublue-os/kinoite-main:45.
# DRIVERS_IMAGE is what comes on top of it for some computers:
#   - scratch (nothing)                              -> normal computers (Intel/AMD)
#   - ghcr.io/ublue-os/akmods-nvidia-open:main-45    -> computers with an Nvidia card: Nvidia's driver, and the kernel it is for
# Dat is kaal Fedora Kinoite (Fedora Atomic met KDE) van Universal Blue, met
# alleen codecs en drivers erbij. Geen ander systeem eronder (zoals Aurora):
# BugOS is een eigen systeem, net als Bazzite, dat op dezelfde basis bouwt.
#
# The Fedora number (45) is fixed, also in .github/workflows/build.yml, tools/iso-local.sh and build_files/build.sh (LACT):
# a new Fedora never comes in by itself at night. To move on (to 46): change the number there, make a trial build of a branch,
# and run the update test (.github/workflows/update-test.yml) from the BugOS of now to that one. build.sh says "LET OP" when
# a change no longer fits. Fedora 45 gets updates until 8 December 2027.
#
# The base image itself does not: it stays as it was on the day it was made, and Universal Blue stops making it when it
# likes (its Nvidia version on 7 November 2026). So the 'basis' stage below brings Fedora's updates, in every build (X021).

ARG BASE_IMAGE=ghcr.io/ublue-os/kinoite-main:45
ARG DRIVERS_IMAGE=scratch

# Deze tussenstap houdt de bouwscripts buiten het eindresultaat.
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files

# The Nvidia driver, or nothing. Only updates.sh sees this; it is never in BugOS as a whole.
FROM ${DRIVERS_IMAGE} AS drivers

# The base image with all of Fedora's updates (build_files/updates.sh). Everything below starts from this, so what is
# built here uses the same Qt and ffmpeg as BugOS itself.
FROM ${BASE_IMAGE} AS basis
RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=bind,from=drivers,source=/,target=/nvidia \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/updates.sh

# De eigen BugOS-schil (bugos-shell, docs/STANDALONE.md) bouwen, in een eigen tussenstap: de compiler en de
# -devel-pakketten komen zo nooit in BugOS zelf. Tegen precies dezelfde Qt- en layer-shell-qt-versie als in de stap
# hierboven (ook als Fedora net een nieuwere heeft), anders zou het programma bibliotheken verwachten die BugOS niet heeft.
# Lukt het bouwen niet, dan gaat de bouw van BugOS gewoon door, zonder bugos-shell: de proefsessie staat dan niet op het
# inlogscherm (TryExec), en de gewone sessie merkt er niets van. KF6 WindowSystem is optional: it gives the glass
# taskbar its blur (without it the bar is translucent without blur) and the start tokens that bring an open program to the
# front (without them it stays behind). tools/test_image.sh checks that it was there.
FROM basis AS schil
COPY shell /shell
RUN mkdir -p /uit && \
    v() { rpm -q --qf '%{VERSION}-%{RELEASE}' "$1"; } && \
    if dnf5 install -y --setopt=install_weak_deps=False cmake gcc-c++ \
            "qt6-qtbase-devel-$(v qt6-qtbase)" "qt6-qtdeclarative-devel-$(v qt6-qtdeclarative)" \
            "layer-shell-qt-devel-$(v layer-shell-qt)" && \
        { dnf5 install -y --setopt=install_weak_deps=False "kf6-kwindowsystem-devel-$(v kf6-kwindowsystem)" \
            || echo "bugos-shell: no kf6-kwindowsystem-devel, the taskbar gets no blur and open programs stay behind" >&2; } && \
        cmake -S /shell -B /bouw -DCMAKE_BUILD_TYPE=Release -DBUGOS_LAYERSHELL_VERPLICHT=ON && \
        cmake --build /bouw -j"$(nproc)"; then \
        install -Dm755 /bouw/bugos-shell /uit/bugos-shell; \
    else \
        echo "LET OP: bugos-shell kon niet gebouwd worden; BugOS komt er zonder (alleen de proefsessie ontbreekt)." >&2; \
    fi

# BugOS's own window decoration (org.bugos.decoration, decoration/ and docs/STANDALONE.md): the title bar KWin draws
# around every window. Built in its own stage like bugos-shell, so the compiler and the -devel packages never reach
# BugOS, and against exactly the KDecoration, KCoreAddons and Qt of BugOS. Unlike bugos-shell this one is not
# optional: kwinrc (system_files/etc/xdg/kwinrc) tells KWin to use it, so if it does not build, the build stops here
# (and build_files/style.sh checks again that the plugin is there and loads).
FROM basis AS decoration
COPY decoration /decoration
RUN mkdir -p /uit && \
    v() { rpm -q --qf '%{VERSION}-%{RELEASE}' "$1"; } && \
    dnf5 install -y --setopt=install_weak_deps=False cmake gcc-c++ extra-cmake-modules \
        "qt6-qtbase-devel-$(v qt6-qtbase)" "kdecoration-devel-$(v kdecoration)" \
        "kf6-kcoreaddons-devel-$(v kf6-kcoreaddons)" && \
    cmake -S /decoration -B /bouw -DCMAKE_BUILD_TYPE=Release && \
    cmake --build /bouw -j"$(nproc)" && \
    install -Dm755 /bouw/org.bugos.decoration.so /uit/org.bugos.decoration.so

# Captures (Settings > Apps and gaming > Captures, /usr/libexec/bugos-captures): gpu-screen-recorder, the recorder
# behind instant replay (Win+Alt+G) and recording (Win+Alt+R). It is not packaged in Fedora, so it is built here from a
# pinned tarball (URLs and SHA-256 in build_files/gpu-screen-recorder.sha256) against the ffmpeg, PipeWire and VA-API of
# BugOS; the compiler and -devel packages stay in this stage. The 'sed' adds a type of Nvidia's that the headers of ffmpeg 9
# (Fedora 45) need and that 5.12.3 does not have; version 6 has it, but says other things than bugos_captures.py knows.
# Captures is an OS feature, not an extra: when the
# source cannot be fetched or verified, or the binary does not build or needs a library the base image lacks, the build
# of BugOS stops here (the last check runs it, as an ordinary user: it refuses root). Capture goes through the
# xdg-desktop-portal ScreenCast (KDE's screen chooser): no gsr-kms-server and no file capabilities, so nothing in BugOS
# can grab the screen without asking.
FROM basis AS captures
COPY build_files/gpu-screen-recorder.sha256 /gsr.sha256
RUN set -eu; \
    field() { sed -n "s/^$1=//p" /gsr.sha256; }; \
    ok=""; \
    for url in "$(field GSR_MIRROR)" "$(field GSR_UPSTREAM)"; do \
        if curl -fsSL --retry 3 -o /gsr.tar.gz "$url" \
            && grep -E '^[0-9a-f]{64}  /gsr.tar.gz$' /gsr.sha256 | sha256sum -c -; then ok=1; break; fi; \
        echo "captures: $url could not be downloaded or did not match the SHA-256" >&2; \
    done; \
    [ -n "$ok" ] || { echo "ERROR: no verified gpu-screen-recorder $(field GSR_VERSION) source; Captures needs it" >&2; \
                      exit 1; }; \
    ldconfig -p | awk 'NR > 1 { print $1 }' | sort -u > /base-sonames; \
    v() { rpm -q --qf '%{VERSION}-%{RELEASE}' "$1"; }; \
    devel="ffmpeg-devel-$(v ffmpeg-libs)"; \
    dnf5 install -y --setopt=install_weak_deps=False "$devel" >/dev/null 2>&1 || devel=ffmpeg-devel; \
    dnf5 install -y --setopt=install_weak_deps=False meson gcc gcc-c++ pkgconf-pkg-config binutils util-linux "$devel" \
        libva-devel libdrm-devel libglvnd-devel libcap-devel pulseaudio-libs-devel pipewire-devel wayland-devel \
        vulkan-headers dbus-devel libX11-devel libXcomposite-devel libXrandr-devel libXfixes-devel libXdamage-devel; \
    mkdir -p /gsr /uit; \
    tar -xzf /gsr.tar.gz -C /gsr; \
    sed -i '/^typedef struct CUgraphicsResource_st/i typedef struct { size_t Width, Height, Depth; int Format; unsigned int NumChannels, Flags; } CUDA_ARRAY3D_DESCRIPTOR;' \
        /gsr/include/cuda.h; \
    meson setup /gsr/build /gsr --buildtype=release --prefix=/usr -Dstrip=true -Dsystemd=false -Dcapabilities=false \
        -Dnvidia_suspend_fix=false -Dportal=true -Dapp_audio=true -Dplugin_examples=false; \
    meson compile -C /gsr/build gpu-screen-recorder; \
    missing="$(readelf -d /gsr/build/gpu-screen-recorder | sed -n 's/.*Shared library: \[\(.*\)\]/\1/p' \
               | grep -vxFf /base-sonames || true)"; \
    [ -z "$missing" ] || { echo "ERROR: gpu-screen-recorder needs libraries the base image lacks: $missing" >&2; \
                           exit 1; }; \
    [ "$(setpriv --reuid=65534 --regid=65534 --clear-groups /gsr/build/gpu-screen-recorder --version)" \
      = "$(field GSR_VERSION)" ]; \
    install -Dm755 /gsr/build/gpu-screen-recorder /uit/gpu-screen-recorder

# BugSSH (build_files/bugssh/), the SSH and remote desktop client that comes with BugOS, built from a pinned commit of
# its own repository. That repository is private: the token comes in as a build secret and stays out of the image.
# Without the secret the stage makes nothing. Node.js and npm are downloaded and checked in this stage and stay there
# (no image from elsewhere: the build only accepts signed ones, .github/containers/policy.json).
FROM basis AS bugssh
COPY build_files/bugssh /bugssh
RUN --mount=type=secret,id=bugssh_token \
    bash /bugssh/build.sh

FROM basis AS bugos

# BugSSH (see the 'bugssh' stage above): /usr/lib/bugssh and its menu entry, or nothing.
COPY --from=bugssh /uit/ /

# bugos-shell (als het bouwen lukte; anders is /uit leeg en komt er niets bij).
COPY --from=schil /uit/ /usr/bin/

# gpu-screen-recorder for Captures (see the 'captures' stage above). Only the recorder: never gsr-kms-server.
COPY --from=captures /uit/gpu-screen-recorder /usr/bin/gpu-screen-recorder

# The title bar (see the 'decoration' stage above), where KWin looks for window decorations.
COPY --from=decoration /uit/org.bugos.decoration.so /usr/lib64/qt6/plugins/org.kde.kdecoration3/org.bugos.decoration.so

ARG BUGOS_VARIANT=main
ARG BUGOS_VERSION=dev

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    BUGOS_VARIANT="${BUGOS_VARIANT}" BUGOS_VERSION="${BUGOS_VERSION}" /ctx/build.sh

# BugOS's changes to Wine (build_files/wine-fixes.sh): dragged files arrive where they are dropped, and Windows programs
# get the BugOS file window. It starts from the finished image, so it builds for exactly the Wine that is installed; the
# compiler stays in this stage.
FROM bugos AS winefix
RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/wine-fixes.sh

FROM bugos
COPY --from=winefix /uit/ /

# Laatste controle: is het een geldig opstartbaar systeem?
RUN bootc container lint
