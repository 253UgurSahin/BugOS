#!/usr/bin/bash
# Runs a command, stops it when it takes too long, and tries it again: three times in all.
#   sudo tools/retry.sh 10m podman push ...
# For uploads in .github/workflows/build.yml. On 2026-12-28 'podman push' stood still after 20 seconds, without an error, for
# more than three hours, and the whole build had to be done again. What was already uploaded is not sent again.
# Needs 'sudo' in front of it, not in the command: it has to be allowed to stop the command.
set -u
limit="$1"; shift
tries=3
for ((n = 1; n <= tries; n++)); do
  timeout --kill-after=30s "$limit" "$@" && exit 0
  code=$?
  # 124: stopped by timeout; 137: did not listen to that and was killed.
  case "$code" in 124 | 137) why="took longer than $limit" ;; *) why="failed with exit code $code" ;; esac
  echo "::warning::Try $n of $tries: '$1 ${2:-}' $why."
  if ((n < tries)); then sleep "${RETRY_WAIT:-15}"; fi
done
exit "$code"
