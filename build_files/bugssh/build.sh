#!/usr/bin/bash
# Builds BugSSH, the SSH, SFTP, FTP and Remote Desktop client that comes with BugOS, in its own stage of the
# Containerfile. Everything it makes is under /uit and goes into the image from there.
#
# The source is private and needs a token that may read it (the build secret bugssh_token; in GitHub Actions the secret
# BUGSSH_TOKEN). Without a token BugOS is built without BugSSH, so that forks and local builds still work. With a token
# every failure stops the build: a BugOS update must never take BugSSH away from people by accident.
set -euo pipefail

here="$(dirname "$(readlink -f "$0")")"
uit="${BUGSSH_OUT:-/uit}"
token_file="${BUGSSH_TOKEN_FILE:-/run/secrets/bugssh_token}"
repo="${BUGSSH_REPO:-https://github.com/253UgurSahin/BugSSH.git}"

mkdir -p "$uit"
if [ ! -s "$token_file" ]; then
    echo "WARNING: no token for BugSSH (build secret bugssh_token): this BugOS is built without BugSSH" >&2
    exit 0
fi
# shellcheck source=build_files/bugssh/source.pin
. "$here/source.pin"

# git when the base image has none. A home of our own: /root is not there.
command -v git >/dev/null || dnf5 install -y --setopt=install_weak_deps=False git-core
HOME="$(mktemp -d)"
export HOME

node_dir="$(mktemp -d)"
curl -fsSL --retry 3 --retry-delay 5 -o "$node_dir/node.tar.gz" \
    "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-linux-x64.tar.gz"
echo "$NODE_SHA256  $node_dir/node.tar.gz" | sha256sum -c -
tar -xzf "$node_dir/node.tar.gz" -C "$node_dir" --strip-components=1
export PATH="$node_dir/bin:$PATH"

src="$(mktemp -d)"
git init -q "$src"
auth="$(printf 'x-access-token:%s' "$(tr -d '[:space:]' <"$token_file")" | base64 -w0)"
git -C "$src" -c http.extraHeader="Authorization: Basic $auth" fetch -q --depth 1 "$repo" "$BUGSSH_COMMIT"
git -C "$src" checkout -q FETCH_HEAD
cd "$src"
version="$(node -p 'require("./package.json").version')"
[ "$version" = "$BUGSSH_VERSION" ] || { echo "ERROR: BugSSH is $version, source.pin says $BUGSSH_VERSION" >&2; exit 1; }
npm ci --no-audit --no-fund
npx --no-install electron-builder --linux dir

mkdir -p "$uit/usr/lib" "$uit/usr/bin" "$uit/usr/share/applications" "$uit/usr/share/icons/hicolor/512x512/apps"
cp -a dist/linux-unpacked "$uit/usr/lib/bugssh"
chmod -R u+rwX,go+rX,go-w "$uit/usr/lib/bugssh"
ln -s ../lib/bugssh/bugssh "$uit/usr/bin/bugssh"
install -m 0644 "$here/bugssh.desktop" "$uit/usr/share/applications/bugssh.desktop"
install -m 0644 build/icon.png "$uit/usr/share/icons/hicolor/512x512/apps/bugssh.png"
echo "BugSSH $version is in BugOS"
