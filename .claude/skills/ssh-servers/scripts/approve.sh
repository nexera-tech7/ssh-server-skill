#!/usr/bin/env bash
# Approve a command the guard blocked. For YOU to run in your own terminal,
# not for the AI agent.
#   approve.sh          list what's waiting
#   approve.sh <id>     show it and approve it (type yes)
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py=$(command -v python || command -v python3) || { echo "python not found" >&2; exit 1; }

if [[ $# -ge 1 && ! ( -t 0 && -t 1 ) ]]; then
  echo "approve.sh must be run by you in your own terminal, not by the AI agent." >&2
  exit 1
fi
exec "$py" "$here/guard.py" approve "$@"
