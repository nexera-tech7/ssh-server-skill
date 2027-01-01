#!/usr/bin/env bash
# Runs ON the server:  remote.sh <alias> --script scripts/on-server/logs.sh [app] [lines=100] [grep_regex]
# Finds where <app> logs (pm2, systemd, docker, nginx) and prints the last lines.
# With no app, lists the log sources it can see.
app=${1:-}; lines=${2:-100}; pattern=${3:-}
have() { command -v "$1" >/dev/null 2>&1; }
S() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo -n "$@" 2>/dev/null || "$@"; fi; }
filter() { if [ -n "$pattern" ]; then grep -iE -- "$pattern" | tail -n "$lines"; else cat; fi; }

if [ -z "$app" ]; then
  echo "== log sources on $(hostname) =="
  have pm2 && { echo "-- pm2 apps:"; pm2 jlist 2>/dev/null | grep -o '"name":"[^"]*"' | cut -d'"' -f4 | sort -u; }
  have docker && { echo "-- docker containers:"; S docker ps -a --format '{{.Names}} ({{.Status}})' 2>/dev/null; }
  have systemctl && { echo "-- running services (non-system):"; systemctl list-units --type=service --state=running --no-legend --no-pager 2>/dev/null \
      | awk '{print $1}' | grep -vE '^(systemd|dbus|cron|ssh|getty|user@|polkit|rsyslog|snapd|multipathd|udisks|networkd|unattended|ModemManager|accounts-daemon|serial-getty|irqbalance|packagekit|fwupd|thermald|chrony|qemu-guest)' ; }
  have nginx && echo "-- nginx (use app name 'nginx')"
  exit 0
fi

# when filtering, read more so the grep has something to search
n=$lines; [ -n "$pattern" ] && n=$((lines * 20))

if [ "$app" = nginx ]; then
  for f in /var/log/nginx/error.log /var/log/nginx/access.log; do
    [ -f "$f" ] && { echo "== $f =="; S tail -n "$n" "$f" | filter; }
  done
  exit 0
fi

if have pm2 && pm2 describe "$app" >/dev/null 2>&1; then
  echo "== pm2: $app =="
  pm2 logs "$app" --lines "$n" --nostream --raw 2>&1 | filter
  exit 0
fi

if have systemctl && systemctl cat "$app.service" >/dev/null 2>&1; then
  echo "== journal: $app.service =="
  S journalctl -u "$app" -n "$n" --no-pager -q 2>&1 | filter
  exit 0
fi

if have docker && S docker inspect "$app" >/dev/null 2>&1; then
  echo "== docker: $app =="
  S docker logs --tail "$n" "$app" 2>&1 | filter
  exit 0
fi

echo "no pm2 app, systemd service or docker container named '$app'." >&2
echo "run without arguments to list log sources." >&2
exit 1
