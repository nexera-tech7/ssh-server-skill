#!/usr/bin/env bash
# Run a command (or a local script) on a server non-interactively. Every call is audited.
#   remote.sh <alias> '<command>'
#   remote.sh <alias> --script <local_script.sh> [args...]
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

if [[ $# -lt 2 ]]; then
  echo "usage: remote.sh <alias> '<command>' | remote.sh <alias> --script <file> [args]" >&2
  exit 2
fi

host=$1; shift

if [[ "$1" == "--script" ]]; then
  file=${2:?missing script path}; shift 2
  [[ -f "$file" ]] || { echo "script not found: $file" >&2; exit 2; }
  args=""
  for a in "$@"; do args+=" $(q "$a")"; done
  gate script "$host" "$file" "$@"
  ssh "${SSH_OPTS[@]}" "$host" "bash -s --$args" < "$file"
  rc=$?
  audit "$host" "$rc" "script:$(basename "$file")$args"
else
  gate cmd "$host" "$*"
  ssh "${SSH_OPTS[@]}" "$host" "$@"
  rc=$?
  audit "$host" "$rc" "$*"
fi

case $rc in
  0) ;;
  255) echo "[remote.sh] SSH connection to '$host' failed (exit 255). Check alias, network, or key setup." >&2 ;;
  *) echo "[remote.sh] remote command exited with $rc" >&2 ;;
esac
exit $rc
