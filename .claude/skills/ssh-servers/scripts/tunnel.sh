#!/usr/bin/env bash
# Forward a port on the server to this PC, e.g. reach the server's MySQL at localhost:3307
# without opening 3306 to the internet. Runs until stopped, so start it in the background.
#   tunnel.sh <alias> <local_port> [remote_port=local_port] [remote_host=localhost]
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

host=${1:?alias}; lport=${2:?local port}; rport=${3:-$lport}; rhost=${4:-localhost}
gate tunnel "$host" "localhost:$lport -> $rhost:$rport"
audit "$host" "-" "tunnel open localhost:$lport -> $rhost:$rport"
echo "tunnel: localhost:$lport -> ($host) $rhost:$rport  (stop the process to close it)"
ssh "${SSH_OPTS[@]}" -N -o ExitOnForwardFailure=yes -L "$lport:$rhost:$rport" "$host"
rc=$?
audit "$host" "$rc" "tunnel closed localhost:$lport"
exit $rc
