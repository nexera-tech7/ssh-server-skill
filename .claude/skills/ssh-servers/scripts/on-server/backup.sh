#!/usr/bin/env bash
# Runs ON the server:
#   remote.sh <alias> --script scripts/on-server/backup.sh db mysql <dbname> [extra mysqldump args]
#   remote.sh <alias> --script scripts/on-server/backup.sh db postgres <dbname>
#   remote.sh <alias> --script scripts/on-server/backup.sh dir <path>
# Writes a timestamped, verified archive to ~/backups (chmod 700) and prints its path.
# Never deletes old backups: pruning is a separate, deliberate step.
set -uo pipefail
kind=${1:?db|dir}; shift
ts=$(date +%Y%m%d-%H%M%S)
dest="$HOME/backups"; mkdir -p "$dest"; chmod 700 "$dest"

fail() { echo "BACKUP FAILED: $*" >&2; rm -f "${out:-/nonexistent}"; exit 1; }

case "$kind" in
  db)
    engine=${1:?mysql|postgres}; name=${2:?database name}; shift 2
    case "$engine" in
      mysql|mariadb)
        out="$dest/${name}-${ts}.sql.gz"
        mysqldump --single-transaction --routines --triggers "$@" "$name" | gzip > "$out" \
          || fail "mysqldump failed. If access was denied, pass credentials, e.g. --defaults-extra-file=/path/.my.cnf"
        ;;
      postgres|postgresql)
        out="$dest/${name}-${ts}.dump"
        if [ "$(id -u)" = 0 ]; then
          runuser -u postgres -- pg_dump -Fc "$name" > "$out" || fail "pg_dump failed"
        else
          sudo -n -u postgres pg_dump -Fc "$name" > "$out" || fail "pg_dump failed (needs sudo -n)"
        fi
        ;;
      *) fail "unknown engine '$engine' (use mysql or postgres)" ;;
    esac
    ;;
  dir)
    path=${1:?path}; path=${path%/}
    [ -d "$path" ] || fail "no such directory: $path"
    out="$dest/$(basename "$path")-${ts}.tar.gz"
    tar -C "$(dirname "$path")" -czf "$out" \
        --exclude='node_modules' --exclude='.cache' --exclude='.next/cache' \
        "$(basename "$path")" || fail "tar failed"
    ;;
  *) fail "first argument must be db or dir" ;;
esac

[ -s "$out" ] || fail "archive is empty"
case "$out" in *.gz) gzip -t "$out" 2>/dev/null || fail "archive is corrupt";; esac
chmod 600 "$out"
echo "BACKUP OK: $out ($(du -h "$out" | cut -f1))"
echo "free space left: $(df -h "$dest" | awk 'NR==2{print $4}')"
