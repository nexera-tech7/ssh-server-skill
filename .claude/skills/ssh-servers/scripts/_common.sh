#!/usr/bin/env bash
# Shared settings for the ssh-servers scripts. Sourced, not run.

SKILL_SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SKILL_SCRIPTS/../../../.." && pwd)"
AUDIT_LOG="${SSH_AUDIT_LOG:-$PROJECT_ROOT/logs/ssh-audit.log}"

SSH_OPTS=(
  -o BatchMode=yes                      # never hang on a password prompt
  -o ConnectTimeout=10
  -o ServerAliveInterval=15
  -o ServerAliveCountMax=4
  -o StrictHostKeyChecking=accept-new   # trust new hosts, refuse changed keys
  -o LogLevel=ERROR                     # hide banners / "Permanently added" noise
)

# Connection reuse: one SSH session shared by later calls for 10 minutes.
# Off by default until verified on this machine: set SSH_MUX=1 to turn on.
if [[ "${SSH_MUX:-0}" == "1" ]]; then
  mkdir -p "$HOME/.ssh/cm"
  SSH_OPTS+=(-o ControlMaster=auto -o "ControlPath=$HOME/.ssh/cm/%C" -o ControlPersist=10m)
fi

# audit <host> <exit_code> <what>: one tab-separated line per remote action.
audit() {
  local what=${3//$'\n'/ ⏎ }
  what=${what//$'\t'/ }
  mkdir -p "$(dirname "$AUDIT_LOG")" 2>/dev/null
  printf '%s\t%s\texit=%s\t%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" "$2" "$what" >> "$AUDIT_LOG" 2>/dev/null || true

  # short one-liner to Discord (filtered by DISCORD_LEVEL), sent in the background
  local py; py=$(command -v python || command -v python3) || return 0
  ( "$py" "$SKILL_SCRIPTS/notify.py" event "$1" "$2" "$what" >/dev/null 2>&1 & ) 2>/dev/null
}

# cfg <KEY> <default>: read a value from ssh-servers.config (parsed, never sourced)
CONFIG_FILE="${SSH_SERVERS_CONFIG:-$PROJECT_ROOT/ssh-servers.config}"
cfg() {
  local v=""
  [[ -f "$CONFIG_FILE" ]] && v=$(grep -E "^[[:space:]]*$1[[:space:]]*=" "$CONFIG_FILE" | tail -1 \
      | cut -d= -f2- | sed -e 's/#.*//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^["'\'']//' -e 's/["'\'']$//')
  echo "${v:-$2}"
}

q() { printf '%q' "$1"; }

# gate <kind> <alias> <what...>: the safety check, for any AI agent. Blocks (exit 3) a
# risky call until the user approves it with approve.sh. Inside Claude Code the hook
# has already asked, so guard.py lets it through.
gate() {
  local py; py=$(command -v python || command -v python3) || {
    echo "[guard] python not found, so this command can't be checked. Not running it." >&2; exit 3; }
  "$py" "$SKILL_SCRIPTS/guard.py" gate "$@" || exit 3
}
