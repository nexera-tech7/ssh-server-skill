#!/usr/bin/env bash
# Show registered SSH aliases and the project's server notes.
cfg="$HOME/.ssh/config"
echo "== ~/.ssh/config aliases =="
if [[ -f "$cfg" ]]; then
  awk '
    tolower($1)=="host" { if (h!="") print h"\t"u"@"n":"p; h=$2; n=$2; u="(default)"; p=22; next }
    tolower($1)=="hostname" { n=$2 } tolower($1)=="user" { u=$2 } tolower($1)=="port" { p=$2 }
    END { if (h!="") print h"\t"u"@"n":"p }
  ' "$cfg" | grep -v '^\*' | column -t -s $'\t' 2>/dev/null || true
else
  echo "(no ~/.ssh/config yet)"
fi

# servers.md lives at the project root (4 levels up from this script)
notes="$(cd "$(dirname "$0")/../../../.." && pwd)/servers.md"
echo
echo "== server notes ($notes) =="
[[ -f "$notes" ]] && cat "$notes" || echo "(none yet)"
