#!/usr/bin/env bash
# Upload/download files or folders. Folders stream as tar (no rsync needed).
#   transfer.sh up   <alias> <local_path>  <remote_path>
#   transfer.sh down <alias> <remote_path> <local_path>
# A folder is placed INSIDE the destination directory.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

dir=${1:?up|down}; host=${2:?alias}; src=${3:?source}; dst=${4:?destination}
[[ "$dir" == up || "$dir" == down ]] || { echo "first arg must be up or down" >&2; exit 2; }
gate "transfer-$dir" "$host" "$src" "$dst"
trap 'rc=$?; audit "$host" "$rc" "transfer $dir $src -> $dst"' EXIT

case "$dir" in
  up)
    if [[ -d "$src" ]]; then
      parent=$(dirname "$src"); name=$(basename "$src")
      ssh "${SSH_OPTS[@]}" "$host" "mkdir -p $(q "$dst")"
      tar -C "$parent" -czf - "$name" | ssh "${SSH_OPTS[@]}" "$host" "tar -xzf - -C $(q "$dst")"
      echo "uploaded folder $src -> $host:$dst/$name"
    else
      scp "${SSH_OPTS[@]}" -p "$src" "$host:$dst"
      echo "uploaded $src -> $host:$dst"
    fi
    ;;
  down)
    if ssh "${SSH_OPTS[@]}" "$host" "test -d $(q "$src")"; then
      mkdir -p "$dst"
      parent=$(dirname "$src"); name=$(basename "$src")
      ssh "${SSH_OPTS[@]}" "$host" "tar -C $(q "$parent") -czf - $(q "$name")" | tar -xzf - -C "$dst"
      echo "downloaded folder $host:$src -> $dst/$name"
    else
      scp "${SSH_OPTS[@]}" -p "$host:$src" "$dst"
      echo "downloaded $host:$src -> $dst"
    fi
    ;;
  *) echo "first arg must be up or down" >&2; exit 2 ;;
esac
