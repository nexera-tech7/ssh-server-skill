#!/usr/bin/env bash
# Runs ON the server (via: remote.sh <alias> --script health_check.sh).
# Read-only snapshot; skips tools that are not installed.
have() { command -v "$1" >/dev/null 2>&1; }
S() { [ "$(id -u)" = 0 ] && "$@" || sudo -n "$@" 2>/dev/null || "$@"; }
section() { printf '\n===== %s =====\n' "$1"; }

section "HOST"
echo "$(hostname) | $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown OS}") | kernel $(uname -r)"
uptime
echo "CPUs: $(nproc 2>/dev/null)"

section "MEMORY"
free -h 2>/dev/null

section "DISK (>0% used, excluding tmpfs/overlay)"
df -hT -x tmpfs -x devtmpfs -x overlay -x squashfs 2>/dev/null
df -i -x tmpfs -x devtmpfs -x overlay -x squashfs 2>/dev/null | awk 'NR==1 || $5+0 > 80'

section "TOP PROCESSES (CPU)"
ps aux --sort=-%cpu 2>/dev/null | head -6
section "TOP PROCESSES (MEM)"
ps aux --sort=-%mem 2>/dev/null | head -6

if have systemctl; then
  section "FAILED SYSTEMD UNITS"
  systemctl --failed --no-pager --no-legend 2>/dev/null || true
  [ -z "$(systemctl --failed --no-legend 2>/dev/null)" ] && echo "none"
fi

section "LISTENING PORTS"
if have ss; then S ss -tlnp 2>/dev/null | head -30; elif have netstat; then S netstat -tlnp 2>/dev/null | head -30; fi

if have nginx; then
  section "NGINX"
  S nginx -t 2>&1 | tail -2
  systemctl is-active nginx 2>/dev/null
  echo "enabled sites: $(ls /etc/nginx/sites-enabled 2>/dev/null | tr '\n' ' ')"
  [ -f /var/log/nginx/error.log ] && { echo "--- last errors:"; S tail -n 8 /var/log/nginx/error.log; }
fi

if have pm2; then
  section "PM2"
  pm2 jlist 2>/dev/null | (have python3 && python3 -c '
import json,sys
try: apps=json.load(sys.stdin)
except Exception: sys.exit()
for a in apps:
    e=a.get("pm2_env",{}); m=a.get("monit",{})
    name=str(a.get("name")); st=str(e.get("status")); rs=e.get("restart_time")
    cpu=m.get("cpu"); mem=round((m.get("memory") or 0)/1048576)
    print("%-24s %-10s restarts=%s cpu=%s%% mem=%sMB" % (name, st, rs, cpu, mem))
' || true)
  [ -n "$(pm2 jlist 2>/dev/null)" ] && ! have python3 && pm2 ls --no-color 2>/dev/null
fi

if have docker; then
  section "DOCKER"
  S docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}' 2>/dev/null | head -20
  S docker system df 2>/dev/null
fi

for svc in mysql mariadb postgresql redis-server mongod; do
  if have systemctl && systemctl list-unit-files "$svc.service" >/dev/null 2>&1 \
     && systemctl list-unit-files "$svc.service" --no-legend 2>/dev/null | grep -q .; then
    printf '%-14s %s\n' "$svc" "$(systemctl is-active "$svc" 2>/dev/null)"
  fi
done | { out=$(cat); [ -n "$out" ] && { section "DATABASES"; echo "$out"; }; }

section "RECENT KERNEL / OOM ERRORS"
(S dmesg -T 2>/dev/null || S journalctl -k --no-pager -n 200 2>/dev/null) \
  | grep -iE 'out of memory|killed process|oom|i/o error|segfault' | tail -n 8
echo "(end)"

if have journalctl; then
  section "ERRORS IN LAST HOUR (journal, priority err+)"
  S journalctl -p err --since '1 hour ago' --no-pager -q 2>/dev/null | tail -n 15
fi

section "SECURITY / MAINTENANCE"
[ -f /var/run/reboot-required ] && echo "REBOOT REQUIRED" || echo "no reboot pending"
have ufw && S ufw status 2>/dev/null | head -12
if have apt-get; then
  n=$(apt list --upgradable 2>/dev/null | grep -c upgradable)
  echo "upgradable packages: $n"
fi
have last && { echo "--- recent logins:"; last -n 5 -a 2>/dev/null | head -5; }
