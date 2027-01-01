"""PreToolUse hook for the ssh-servers skill.

Reads the Bash tool call from stdin. If it touches a remote server and either
  (a) matches a dangerous pattern (data loss, lockout, downtime), or
  (b) targets a server marked `Mode: readonly` in servers.md and isn't read-only,
it answers "ask" so the user has to approve it. Everything else passes silently.
"""
import json
import os
import re
import shlex
import sys

PROJECT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", ".."))

REMOTE_HINT = re.compile(r"(remote\.sh|transfer\.sh|tunnel\.sh|\bssh\b|\bscp\b)")

DANGER = [
    (r"\brm\s+(-[^\s]*\s+)*-[^\s]*[rR][^\s]*", "recursive delete"),
    (r"\b(drop\s+(database|schema|table)|truncate\s+table)\b", "drops database data"),
    (r"\bdropdb\b|\bflushall\b|\bflushdb\b", "wipes a database"),
    (r"\bmkfs(\.\w+)?\b|\bwipefs\b|\bdd\s+[^|;]*of=/dev/|\b(fdisk|parted|sfdisk)\b", "formats or rewrites a disk"),
    (r"\b(reboot|shutdown|poweroff|halt)\b|\binit\s+[06]\b|\bdo-release-upgrade\b", "reboot / shutdown / OS upgrade"),
    (r"\bufw\s+(--force\s+)?(enable|disable|deny|reject|reset|delete|default)\b", "firewall change (can lock you out)"),
    (r"\biptables\s+(-F|--flush|-P|-X)|\bnft\s+flush\b", "firewall flush (can lock you out)"),
    (r"sshd_config|/etc/ssh/", "changes SSH server config (can lock you out)"),
    (r"\bauthorized_keys\b\s*$|>\s*~?/?[\w/.]*authorized_keys", "overwrites authorized_keys"),
    (r"\bdocker\s+(volume\s+(rm|prune)|system\s+prune)", "deletes docker volumes/data"),
    (r"\b(userdel|deluser)\b|\bpasswd\s+-[dl]\b", "removes or locks a user"),
    (r"\bchmod\s+-R\s+777\s+/|\bchown\s+-R\s+\S+\s+/(\s|$)", "recursive permission change on /"),
]

# rm -r on these is routine cleanup, not data loss
SAFE_RM_TARGETS = re.compile(
    r"^(/tmp/|/var/tmp/|\S*node_modules/?$|\S*(dist|build|\.next|\.cache|__pycache__|\.turbo)/?$|"
    r"\S*\.bak(\.\S*)?$|/var/cache/)")

READ_ONLY_CMDS = {
    "cat", "ls", "tail", "head", "grep", "egrep", "zgrep", "zcat", "df", "du", "free", "uptime",
    "ps", "whoami", "id", "hostname", "uname", "date", "journalctl", "wc", "sort", "uniq", "awk",
    "cut", "tr", "column", "stat", "file", "which", "echo", "printf", "test", "true", "dmesg",
    "last", "w", "lsblk", "ss", "netstat", "ping", "dig", "nslookup", "curl", "vmstat", "iostat",
    "lscpu", "nproc", "env-check", "readlink", "realpath", "basename", "dirname", "find", "sed",
    "top", "ip", "getent", "apt", "dpkg", "lsof", "[",
}
READ_ONLY_SUB = {
    "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-unit-files", "--failed", "cat", "show"},
    "pm2": {"ls", "list", "jlist", "logs", "status", "describe", "show", "info", "prettylist"},
    "docker": {"ps", "logs", "inspect", "stats", "images", "system", "top", "version", "info", "compose"},
    "git": {"status", "log", "diff", "show", "branch", "remote", "rev-parse", "fetch"},
    "nginx": {"-t", "-T", "-v", "-V"},
    "sudo": None,  # checked on the wrapped command
}
READ_ONLY_SCRIPTS = {"health_check.sh", "logs.sh"}


def notify_discord(text):
    """Best-effort heads-up in the Discord log channel; never blocks the decision."""
    try:
        sys.path.insert(0, os.path.join(PROJECT, ".claude", "skills", "ssh-servers", "scripts"))
        import notify  # noqa: E402
        notify.send(text)
    except Exception:
        pass


def decide(reason):
    notify_discord("⚠️ **approval needed** - " + reason.replace("`", "'")[:300])
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": "ssh-servers guard: " + reason,
    }}))
    sys.exit(0)


def readonly_hosts():
    hosts, current = set(), None
    try:
        with open(os.path.join(PROJECT, "servers.md"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^##\s+(\S+)", line)
                if m:
                    current = m.group(1)
                elif current and re.match(r"^\s*-\s*Mode:\s*read[- ]?only", line, re.I):
                    hosts.add(current)
    except OSError:
        pass
    return hosts


def parse_call(cmd):
    """Return (alias, remote_command, script_text, kind) for the first remote call found."""
    try:
        toks = shlex.split(cmd, posix=True)
    except ValueError:
        return None, cmd, "", "unparsed"
    for i, t in enumerate(toks):
        base = os.path.basename(t)
        if base == "remote.sh" and i + 1 < len(toks):
            alias, rest = toks[i + 1], toks[i + 2:]
            if rest[:1] == ["--script"] and len(rest) > 1:
                path = rest[1]
                if not os.path.isabs(path):
                    path = os.path.join(PROJECT, path) if not os.path.exists(path) else path
                text = ""
                # the skill's own bundled server scripts are trusted; scan anything else
                if os.path.normpath(os.path.dirname(os.path.abspath(path))).endswith(
                        os.path.normpath("ssh-servers/scripts/on-server")):
                    return alias, " ".join(rest[2:]), "", "script:" + os.path.basename(rest[1])
                try:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except OSError:
                    pass
                return alias, " ".join(rest[2:]), text, "script:" + os.path.basename(rest[1])
            return alias, " ".join(rest), "", "cmd"
        if base == "transfer.sh" and i + 2 < len(toks):
            return toks[i + 2], "", "", "transfer-" + toks[i + 1]
        if base == "tunnel.sh" and i + 1 < len(toks):
            return toks[i + 1], "", "", "tunnel"
        if base in ("ssh", "scp"):
            # ssh [opts] host 'cmd' - skip option tokens and their values
            j = i + 1
            while j < len(toks) and toks[j].startswith("-"):
                j += 2 if toks[j] in ("-o", "-p", "-i", "-J", "-l", "-F", "-L", "-R", "-P") else 1
            if j < len(toks):
                return toks[j].split("@")[-1].split(":")[0], " ".join(toks[j + 1:]), "", base
    return None, "", "", "none"


def is_read_only(remote):
    if re.search(r"(?<![0-9&])>(?!\s*/dev/null)|\btee\b|\bsed\s+(-\w*\s+)*-i", remote):
        return False
    for seg in re.split(r"&&|\|\||[;|\n]", remote):
        words = seg.strip().split()
        while words and re.match(r"^\w+=", words[0]):
            words = words[1:]
        if not words:
            continue
        w0 = os.path.basename(words[0])
        if w0 == "sudo":
            words = [w for w in words[1:] if not w.startswith("-")]
            if not words:
                continue
            w0 = os.path.basename(words[0])
        if w0 == "find" and re.search(r"-delete|-exec", seg):
            return False
        if w0 == "apt" and not (len(words) > 1 and words[1] in ("list", "show", "policy")):
            return False
        if w0 in READ_ONLY_CMDS:
            continue
        subs = READ_ONLY_SUB.get(w0)
        if subs and len(words) > 1 and words[1] in subs:
            continue
        return False
    return True


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except ValueError:
        return
    if data.get("tool_name") != "Bash":
        return
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if not REMOTE_HINT.search(cmd):
        return

    alias, remote, script_text, kind = parse_call(cmd)
    haystack = "\n".join([remote, script_text]) if kind != "none" else cmd

    for pattern, why in DANGER:
        for m in re.finditer(pattern, haystack, re.I | re.M):
            if why == "recursive delete":
                tail = haystack[m.end():].split("\n")[0]
                targets = [t for t in re.split(r"[\s;&|]+", tail) if t and not t.startswith("-")]
                if targets and all(SAFE_RM_TARGETS.match(t) for t in targets[:3]):
                    continue
            decide(f"{why} on '{alias or '?'}': {m.group(0).strip()[:80]}")

    if alias and alias in readonly_hosts():
        base = kind.split(":", 1)[-1] if kind.startswith("script:") else ""
        ok = (kind == "transfer-down" or base in READ_ONLY_SCRIPTS
              or (kind in ("cmd", "ssh") and is_read_only(remote)))
        if not ok:
            decide(f"'{alias}' is marked Mode: readonly in servers.md and this isn't read-only")


if __name__ == "__main__":
    main()
