#!/usr/bin/env bash
# The photo studio: make every app screenshot for the website again, in English, light and dark.
#
#   bash tools/screenshots/studio.sh [image] [live-image]
#
# Needs podman and a BugOS image (default: localhost/bugos:lokaal, built with tools/iso-local.sh,
# or ghcr.io/253ugursahin/bugos:latest). The apps run from THIS checkout (mounted over the image),
# so the photos show the code as it is now, even with an older image. No screen is needed.
# Output: website/assets/<name>-<light|dark>.webp (and live.webp). Needs Python with Pillow.
# Are the sizes different from before? Then change them in tools/website/page.html too (width, height, srcset), and
# after building the website: python3 tools/website/og.py (the share picture and the banner of the README).
set -euo pipefail

IMAGE="${1:-localhost/bugos:lokaal}"
LIVE_IMAGE="${2:-localhost/bugos-live:lokaal}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
ROOT="$(cd "$HERE" && (pwd -W 2>/dev/null || pwd))"   # pwd -W: Windows path for podman on Git Bash
WORK="$(mktemp -d)"
WORK_HOST="$(cd "$WORK" && (pwd -W 2>/dev/null || pwd))"
trap 'rm -rf "$WORK"' EXIT
export MSYS_NO_PATHCONV=1

run() {  # image, then the command inside it
    local image="$1"; shift
    podman run --rm \
        -v "$ROOT:/repo:ro" \
        -v "$ROOT/system_files/usr/lib/bugos/python:/usr/lib/bugos/python:ro" \
        -v "$ROOT/system_files/usr/share/bugos:/usr/share/bugos:ro" \
        -v "$WORK_HOST:/out" \
        -e QT_QPA_PLATFORM=offscreen -e QT_SCALE_FACTOR=2 -e LANG=en_US.UTF-8 -e LC_ALL=en_US.UTF-8 \
        -e BUGOS_BRON=/repo/system_files -e BUGOS_APPICONEN=/out/icons \
        --entrypoint /usr/bin/bash "$image" -c "$*"
}

to_webp() {  # every photo in WORK -> website/assets
    "$(command -v python3 || command -v python)" - "$WORK_HOST" "$ROOT/website/assets" <<'EOF'
import sys
from pathlib import Path
from PIL import Image
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
n = 0
for png in sorted(src.glob("*.png")):
    photo = Image.open(png).convert("RGB")
    photo.save(dst / f"{png.stem}.webp", "WEBP", quality=88, method=6)
    if png.stem == "desktop-dark":   # the first picture of the website, for a small screen
        photo.resize((1440, 900), Image.LANCZOS).save(dst / "desktop-dark-1440.webp", "WEBP", quality=88, method=6)
    n += 1
print(n, "photos in", dst)
EOF
}

echo "== App icons for the Store (from Flathub, like BugOS itself shows them)"
run "$IMAGE" 'python3 - <<"EOF"
import json, pathlib, urllib.request
out = pathlib.Path("/out/icons"); out.mkdir(exist_ok=True)
apps = [a["id"] for a in json.load(open("/usr/share/bugos/store.json", encoding="utf-8"))["apps"]
        if "direct" not in a and "builtin" not in a]   # those have a BugOS tile, not a Flathub icon
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bugos-studio"}), timeout=20).read()
for i in apps:
    try:
        icon = json.loads(get(f"https://flathub.org/api/v2/appstream/{i}")).get("icon") or ""
        if icon.startswith("https://dl.flathub.org/"):
            (out / f"{i}.png").write_bytes(get(icon))
    except Exception as e:
        print("no icon for", i, e)
print(len(list(out.glob("*.png"))), "icons")
EOF'

echo "== The apps"
# shellcheck disable=SC2016  # runs inside the container: $s and $th expand there
# BugOS's own apps open the files of an English example home (sample_home.py: pictures, music, videos, documents).
run "$IMAGE" 'python3 /repo/tools/screenshots/sample_home.py /tmp/home >/dev/null && export HOME=/tmp/home
for s in welcome help help-crop settings power-crop store backup switch text photos pdf music videos archives \
         calculator tasks chars print stopped; do
    for th in licht donker; do
        name=$s-$([ $th = licht ] && echo light || echo dark)
        case $s in *-crop) name=${s%-crop}-$([ $th = licht ] && echo light || echo dark)-crop;; esac
        BUGOS_THEMA=$th timeout 90 python3 /repo/tools/screenshots/studio.py $s /out/$name.png 2>&1 | grep -E "^(ERROR|[a-z-]+: [0-9]+x)" || true
    done
done'

echo "== The desktop with Start open, and Start and the quick menu by themselves"
# shellcheck disable=SC2016  # runs inside the container
run "$IMAGE" 'for th in light dark; do
    python3 /repo/tools/screenshots/shell_photo.py $th /out --app /out/store-$th.png 2>&1 | grep -E "^(Saved|QML:|Traceback|[A-Za-z]*Error)" || true
done'
to_webp   # Files shows a few of these

echo "== Files (the file manager), in a home folder with example files (see explorer.sh)"
for th in licht donker; do
    name=explorer-$([ $th = licht ] && echo light || echo dark)
    # explorer.sh starts "the program" as user bugie; here that program is the studio.
    # tr: a checkout on Windows can have CRLF line endings, which bash does not accept.
    # shellcheck disable=SC2016  # runs inside the container
    run "$IMAGE" 'chmod 777 /out
        tr -d "\r" < /repo/tools/screenshots/explorer.sh | sed "s#^REPO=.*#REPO=/repo#" > /tmp/explorer.sh
        cat > /tmp/studio-files <<"EOF"
#!/usr/bin/bash
exec python3 /repo/tools/screenshots/studio.py files "$BUGOS_STUDIO_UIT" "$@"
EOF
        chmod 755 /tmp/studio-files
        BUGOS_LSBLK=/repo/tools/screenshots/no-drives.json BUGOS_THEMA='"$th"' BUGOS_STUDIO_UIT=/out/'"$name"'.png timeout 120 bash /tmp/explorer.sh '"$th"' Pictures /tmp/studio-files 2>&1 | grep -E "^(ERROR|files:|Traceback)" || true'
done

echo "== The live stick"
run "$LIVE_IMAGE" 'BUGOS_THEMA=donker timeout 90 python3 /repo/tools/screenshots/studio.py live /out/live.png 2>&1 | grep -E "^(ERROR|live:)" || true'

echo "== To webp"
to_webp
