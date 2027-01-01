#!/usr/bin/env bash
# Register a server as a Host alias in ~/.ssh/config, then test it.
#   add_server.sh <alias> <host_or_ip> [--user U] [--port P] [--key K] [--jump <alias>] [--mode readonly|full]
# Anything not given comes from DEFAULT_* in ssh-servers.config.
# --jump: reach this server through another registered server (bastion / ProxyJump).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

alias_=${1:?alias}; hostname=${2:?host or ip}; shift 2
user=$(cfg DEFAULT_USER root); port=$(cfg DEFAULT_PORT 22)
key=$(cfg DEFAULT_KEY "~/.ssh/id_ed25519"); mode=$(cfg DEFAULT_MODE readonly); jump=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --user) user=$2; shift 2 ;;
    --port) port=$2; shift 2 ;;
    --key)  key=$2;  shift 2 ;;
    --jump) jump=$2; shift 2 ;;
    --mode) mode=$2; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
key=${key/#\~/$HOME}
[[ "$mode" =~ ^(readonly|full)$ ]] || { echo "mode must be readonly or full" >&2; exit 2; }

sshcfg="$HOME/.ssh/config"
[[ "$alias_" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "alias may only contain letters, digits, . _ -" >&2; exit 2; }
[[ "$port" =~ ^[0-9]+$ ]] || { echo "port must be a number" >&2; exit 2; }
mkdir -p "$HOME/.ssh"; touch "$sshcfg"

host_exists() { grep -qiE "^[[:space:]]*Host[[:space:]]+(.*[[:space:]])?$1([[:space:]]|$)" "$sshcfg"; }

if host_exists "$alias_"; then
  echo "alias '$alias_' already exists in $sshcfg:" >&2
  awk -v a="$alias_" 'tolower($1)=="host"{p=0; for(i=2;i<=NF;i++) if($i==a) p=1} p' "$sshcfg" >&2
  exit 1
fi
if [[ -n "$jump" ]] && ! host_exists "$jump"; then
  echo "jump host '$jump' is not registered yet; add it first." >&2
  exit 2
fi

[[ -s "$sshcfg" && -n "$(tail -c1 "$sshcfg")" ]] && echo >> "$sshcfg"
{
  echo
  echo "Host $alias_"
  echo "    HostName $hostname"
  echo "    User $user"
  echo "    Port $port"
  echo "    IdentityFile $key"
  echo "    IdentitiesOnly yes"
  echo "    ServerAliveInterval 30"
  [[ -n "$jump" ]] && echo "    ProxyJump $jump"
} >> "$sshcfg"
echo "added '$alias_' -> $user@$hostname:$port${jump:+ via $jump} to $sshcfg"

# start a notes entry in servers.md with the chosen mode (only if none exists)
notes="${SSH_SERVERS_NOTES:-$PROJECT_ROOT/servers.md}"
if ! grep -qE "^##[[:space:]]+$alias_([[:space:]]|$)" "$notes" 2>/dev/null; then
  printf '\n## %s\n- Mode: %s\n- Purpose: (fill in)\n' "$alias_" "$mode" >> "$notes"
  echo "added '$alias_' to servers.md with Mode: $mode"
fi

echo "testing connection..."
if ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new -o LogLevel=ERROR \
     "$alias_" 'echo "connected as $(whoami) on $(hostname)"'; then
  exit 0
else
  echo "connection test failed. If it said 'Permission denied (publickey)', the key is not on the server yet - do first-time key setup." >&2
  exit 3
fi
