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

  # short one-liner to Discord, if a webhook is configured (sent in the background)
  local icon="✅"; [[ "$2" != "0" ]] && icon="❌"; [[ "$2" == "-" ]] && icon="🔌"
  local short=${what//\`/\'}; (( ${#short} > 140 )) && short="${short:0:137}..."
  local py; py=$(command -v python || command -v python3) || return 0
  ( "$py" "$SKILL_SCRIPTS/notify.py" "$icon **$1** \`$short\`" >/dev/null 2>&1 & ) 2>/dev/null
}

q() { printf '%q' "$1"; }
