#!/usr/bin/env bash
# Read-only facts for the daily report, one key=value per line. Changes nothing.
# Run via: remote.sh <alias> --script scripts/on-server/report.sh
export LC_ALL=C
have() { command -v "$1" >/dev/null 2>&1; }

echo "host=$(hostname 2>/dev/null)"
[ -r /etc/os-release ] && echo "os=$(. /etc/os-release; echo "${PRETTY_NAME:-$NAME}")"
echo "uptime_days=$(awk '{printf "%d", $1/86400}' /proc/uptime 2>/dev/null)"
echo "load=$(cut -d' ' -f1 /proc/loadavg 2>/dev/null)"
echo "cpus=$(nproc 2>/dev/null || echo 1)"

# memory used %, counting cache as free
awk '/^MemTotal:/{t=$2} /^MemAvailable:/{a=$2} END{if(t) printf "mem_pct=%d\n", (t-a)*100/t}' /proc/meminfo 2>/dev/null

# disk used % for each real filesystem
df -P -x tmpfs -x devtmpfs -x squashfs -x overlay 2>/dev/null | awk 'NR>1 && $2>0 {
  p=0; for (i=2; i<=NF; i++) if ($i ~ /^[0-9]+%$/) { p=i; break }
  if (!p) next
  m=$(p+1); for (i=p+2; i<=NF; i++) m=m " " $i
  sub("%","",$p); print "disk=" m " " $p }'

if have systemctl; then
  echo "failed=$(systemctl --failed --no-legend --plain 2>/dev/null | awk '{print $1}' | paste -sd, -)"
fi

if have pm2; then
  pm2 jlist 2>/dev/null | python3 -c '
import json, sys
try:
    apps = json.load(sys.stdin)
except Exception:
    sys.exit()
bad = ["%s:%s" % (a.get("name"), a.get("pm2_env", {}).get("status")) for a in apps
       if a.get("pm2_env", {}).get("status") != "online"]
print("pm2_total=%d" % len(apps))
print("pm2_bad=" + ",".join(bad))
' 2>/dev/null
fi

if have docker; then
  echo "docker_bad=$(docker ps -a --format '{{.Names}}:{{.Status}}' 2>/dev/null | grep -Ei 'exited|unhealthy|restarting|dead' | cut -d' ' -f1 | paste -sd, -)"
fi

# SSL: days left on certbot certificates
if [ -d /etc/letsencrypt/live ] && have openssl; then
  for d in /etc/letsencrypt/live/*/; do
    c="${d}cert.pem"
    [ -r "$c" ] || continue
    end=$(openssl x509 -enddate -noout -in "$c" 2>/dev/null | cut -d= -f2)
    [ -n "$end" ] || continue
    days=$(( ( $(date -d "$end" +%s) - $(date +%s) ) / 86400 ))
    echo "ssl=$(basename "$d") $days"
  done
fi

# pending updates (simulation only, installs nothing)
if have apt-get; then
  up=$(apt-get -s -o Debug::NoLocking=1 upgrade 2>/dev/null | grep '^Inst')
  echo "updates=$(printf '%s' "$up" | grep -c '^Inst')"
  echo "security=$(printf '%s' "$up" | grep -ci 'security')"
fi
[ -f /var/run/reboot-required ] && echo "reboot=yes"

# newest backup made by backup.sh
if [ -d "$HOME/backups" ]; then
  newest=$(ls -t "$HOME/backups" 2>/dev/null | head -1)
  [ -n "$newest" ] && echo "backup_hours=$(( ( $(date +%s) - $(stat -c %Y "$HOME/backups/$newest") ) / 3600 ))"
fi
exit 0
