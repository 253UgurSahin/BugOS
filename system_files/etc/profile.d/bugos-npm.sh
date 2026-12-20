# shellcheck shell=sh
# Developer tools: 'npm install -g' installs into your own ~/.local (programs in ~/.local/bin, which is on PATH), as
# /usr is read-only on BugOS and npm's own default (/usr/local) needs root. Not when you chose a prefix yourself
# (NPM_CONFIG_PREFIX, or prefix= in ~/.npmrc).
if [ -z "${NPM_CONFIG_PREFIX:-}" ] && [ -z "${npm_config_prefix:-}" ] && [ -n "${HOME:-}" ] &&
    ! grep -qsE '^[[:space:]]*prefix[[:space:]]*=' "$HOME/.npmrc"; then
    NPM_CONFIG_PREFIX="$HOME/.local"
    export NPM_CONFIG_PREFIX
fi
