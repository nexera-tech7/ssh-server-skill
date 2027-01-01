#!/usr/bin/env bash
# Read-only security check. Prints findings as HIGH / MED / LOW / OK lines with a fix.
# Changes nothing. Some checks need root (or passwordless sudo); those say so if skipped.
# Run via: remote.sh <alias> --script scripts/on-server/security_check.sh
export LC_ALL=C
have() { command -v "$1" >/dev/null 2>&1; }
as_root() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo -n "$@" 2>/dev/null; fi; }
high=0; med=0; low=0
say() {
  case $1 in HIGH) high=$((high+1)) ;; MED) med=$((med+1)) ;; LOW) low=$((low+1)) ;; esac
  printf '%-4s  %s\n' "$1" "$2"
  [ -n "${3:-}" ] && printf '      fix: %s\n' "$3"
}

echo "== Security check: $(hostname) ($(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown OS}")) =="
[ "$(id -u)" = 0 ] || sudo -n true 2>/dev/null || echo "(not root and no passwordless sudo: some checks are skipped)"

# --- SSH login -------------------------------------------------------------
cfg=$(as_root sshd -T 2>/dev/null)
src="sshd -T"
if [ -z "$cfg" ]; then
  cfg=$(cat /etc/ssh/sshd_config.d/*.conf /etc/ssh/sshd_config 2>/dev/null | grep -v '^[[:space:]]*#')
  src="config files"
fi
val() { printf '%s\n' "$cfg" | awk -v k="$1" 'tolower($1)==k {print tolower($2); exit}'; }
pa=$(val passwordauthentication); pa=${pa:-yes}
prl=$(val permitrootlogin); prl=${prl:-prohibit-password}
kbd=$(val kbdinteractiveauthentication); [ -z "$kbd" ] && kbd=$(val challengeresponseauthentication)
tries=$(val maxauthtries)

if [ "$pa" = yes ]; then
  say HIGH "SSH accepts password logins (from $src)" "turn off password login after checking key login works (skill section 8, hardening)"
else
  say OK "SSH password login is off"
fi
case $prl in
  yes) if [ "$pa" = yes ]; then
         say HIGH "root can log in over SSH with a password" "PermitRootLogin prohibit-password (hardening flow)"
       else
         say LOW "PermitRootLogin is yes (keys only, because passwords are off)" "PermitRootLogin prohibit-password"
       fi ;;
  *)   say OK "root login: $prl" ;;
esac
[ "$kbd" = yes ] && [ "$pa" != yes ] && say MED "keyboard-interactive login is on (can still allow passwords)" "KbdInteractiveAuthentication no"
[ -n "$tries" ] && [ "$tries" -gt 6 ] 2>/dev/null && say LOW "MaxAuthTries is $tries" "MaxAuthTries 3"
[ "$(val x11forwarding)" = yes ] && say LOW "X11 forwarding is on (rarely needed on a server)" "X11Forwarding no"

if have journalctl; then
  fails=$(as_root journalctl -u ssh -u sshd --since "24 hours ago" --no-pager 2>/dev/null | grep -cE 'Failed password|Invalid user')
  [ "${fails:-0}" -gt 0 ] && echo "info  $fails failed SSH login attempts in the last 24 hours"
fi

# --- firewall and brute-force protection -----------------------------------
fw=""
if have ufw; then
  st=$(as_root ufw status 2>/dev/null | head -1)
  case $st in
    *inactive*) fw=off ;;
    *active*)   fw=on ;;
  esac
fi
if [ -z "$fw" ]; then
  # only rules that filter incoming traffic count (docker and fail2ban add rules of their own)
  ipt=$(as_root iptables -S INPUT 2>/dev/null)
  nft=$(as_root nft list ruleset 2>/dev/null)
  if [ -n "$ipt$nft" ]; then
    if printf '%s\n' "$ipt" | grep -qE '^-P INPUT DROP|^-A INPUT .*-j (DROP|REJECT)' \
       || printf '%s\n' "$nft" | grep -qE 'hook input.*policy drop|^[[:space:]]*(ip|tcp|iif|ct).*(drop|reject)'; then
      fw=on
    else
      fw=off
    fi
  fi
fi
case $fw in
  on)  say OK "firewall is on" ;;
  off) say HIGH "no firewall is active" "ufw allow OpenSSH, ufw allow 80,443/tcp, then ufw enable (unless your provider's cloud firewall already does this)" ;;
  *)   echo "skip  firewall: can't read it without root" ;;
esac

if systemctl is-active --quiet fail2ban 2>/dev/null || systemctl is-active --quiet crowdsec 2>/dev/null; then
  say OK "fail2ban / crowdsec is running"
else
  say MED "no fail2ban or crowdsec, so repeated login attempts aren't blocked" "apt-get install -y fail2ban (the default sshd jail is enough)"
fi

# --- services open to the internet -----------------------------------------
if have ss; then
  public=$(ss -Htuln 2>/dev/null | awk '{print $5}' | grep -E '^(0\.0\.0\.0|\*|\[::\]|::):' | sed 's/.*://' | sort -un)
  others=""
  for p in $public; do
    case $p in
      3306) n="MySQL" ;; 5432) n="PostgreSQL" ;; 6379) n="Redis" ;; 27017) n="MongoDB" ;;
      9200) n="Elasticsearch" ;; 11211) n="Memcached" ;; 5984) n="CouchDB" ;; 2375) n="Docker API (no TLS)" ;;
      *) n="" ;;
    esac
    if [ -n "$n" ]; then
      say HIGH "$n listens on all interfaces (port $p)" "bind it to 127.0.0.1, or use a tunnel (tunnel.sh) to reach it"
    else
      others="$others $p"
    fi
  done
  [ -n "$others" ] && echo "info  other ports open to all interfaces:$others"
fi

# --- updates -----------------------------------------------------------------
if have apt-get; then
  up=$(apt-get -s -o Debug::NoLocking=1 upgrade 2>/dev/null | grep '^Inst')
  sec=$(printf '%s' "$up" | grep -ci security)
  [ "${sec:-0}" -gt 0 ] && say MED "$sec security updates waiting" "DEBIAN_FRONTEND=noninteractive apt-get -y upgrade (plan first)"
  if grep -rqs 'Unattended-Upgrade "1"' /etc/apt/apt.conf.d/; then
    say OK "automatic security updates are on"
  else
    say LOW "automatic security updates are off" "apt-get install -y unattended-upgrades && dpkg-reconfigure -f noninteractive unattended-upgrades"
  fi
fi
[ -f /var/run/reboot-required ] && say MED "a reboot is needed to finish updates (kernel or libraries)" "reboot at a quiet time"

# --- accounts ----------------------------------------------------------------
extra_root=$(awk -F: '$3==0 && $1!="root" {print $1}' /etc/passwd 2>/dev/null | paste -sd, -)
[ -n "$extra_root" ] && say HIGH "other accounts with root's user id 0: $extra_root" "check who made them; remove or give them a normal id"
shadow=$(as_root cat /etc/shadow 2>/dev/null)
if [ -n "$shadow" ]; then
  empty=$(printf '%s\n' "$shadow" | awk -F: '$2=="" {print $1}' | paste -sd, -)
  [ -n "$empty" ] && say HIGH "accounts with no password: $empty" "passwd -l <user> to lock them"
fi
logins=$(awk -F: '$7 !~ /(nologin|false|sync|shutdown|halt)$/ {print $1}' /etc/passwd 2>/dev/null | paste -sd, -)
[ -n "$logins" ] && echo "info  accounts that can log in: $logins"

for h in /root /home/*; do
  f="$h/.ssh/authorized_keys"
  n=$(as_root grep -cE '^(ssh-|ecdsa-|sk-)' "$f" 2>/dev/null)
  [ -n "$n" ] && [ "$n" -gt 0 ] && echo "info  $(basename "$h"): $n SSH key(s) allowed - remove any you don't recognise"
done

dock=$(getent group docker 2>/dev/null | cut -d: -f4)
[ -n "$dock" ] && say LOW "users in the docker group (same as root access): $dock" "keep this list short"
nopw=$(as_root grep -rhsE '^[^#].*NOPASSWD' /etc/sudoers /etc/sudoers.d | paste -sd';' -)
[ -n "$nopw" ] && echo "info  passwordless sudo: $nopw"

# --- secrets readable by everyone ---------------------------------------------
envs=$(as_root find /root/websites /var/www /srv /opt /home -maxdepth 4 -name '.env' -perm -o+r 2>/dev/null | head -10 | paste -sd' ' -)
[ -n "$envs" ] && say MED ".env files readable by every user: $envs" "chmod 600 <file>"

echo
echo "Summary: $high high, $med medium, $low low"
exit 0
