"""PreToolUse hook for the ssh-servers skill.

Reads the Bash tool call from stdin. If it touches a remote server and either
  (a) matches a dangerous pattern (data loss, lockout, downtime), or
  (b) targets a server marked `Mode: readonly` in servers.md and isn't read-only,
  (c) contains one of the user's words from danger-words.txt, or
  (d) changes a server during the user's QUIET_HOURS,
it answers "ask" (or "deny", per GUARD_ACTION in ssh-servers.config) so the user decides.
Everything else passes silently.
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

SKILL_SCRIPTS = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "skills", "ssh-servers", "scripts"))
sys.path.insert(0, SKILL_SCRIPTS)
import sshlib  # noqa: E402  shared config, danger words, read-only detection
from sshlib import READ_ONLY_SCRIPTS, is_read_only  # noqa: E402


def notify_discord(text):
    """Best-effort heads-up in the Discord log channel; never blocks the decision."""
    try:
        import notify  # noqa: E402
        notify.send(text)
    except Exception:
        pass


def decide(reason):
    action = "deny" if sshlib.config()["GUARD_ACTION"].lower() == "deny" else "ask"
    head = "⛔ **blocked**" if action == "deny" else "⚠️ **approval needed**"
    notify_discord(head + " - " + reason.replace("`", "'")[:300])
    tail = ("" if action == "ask" else
            " Blocked by GUARD_ACTION=deny: tell the user what you wanted to run and why;"
            " they can run it themselves or switch GUARD_ACTION to ask.")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": action,
        "permissionDecisionReason": "ssh-servers guard: " + reason + tail,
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

    for pattern, why in DANGER + sshlib.danger_words():
        for m in re.finditer(pattern, haystack, re.I | re.M):
            if why == "recursive delete":
                tail = haystack[m.end():].split("\n")[0]
                targets = [t for t in re.split(r"[\s;&|]+", tail) if t and not t.startswith("-")]
                if targets and all(SAFE_RM_TARGETS.match(t) for t in targets[:3]):
                    continue
            decide(f"{why} on '{alias or '?'}': {m.group(0).strip()[:80]}")

    base = kind.split(":", 1)[-1] if kind.startswith("script:") else ""
    read_only = (kind in ("transfer-down", "tunnel") or base in READ_ONLY_SCRIPTS
                 or (kind in ("cmd", "ssh") and is_read_only(remote)))

    if alias and alias in readonly_hosts() and (kind == "tunnel" or not read_only):
        decide(f"'{alias}' is marked Mode: readonly in servers.md and this isn't read-only")

    window = sshlib.quiet_window()
    if alias and window and not read_only:
        decide(f"quiet hours ({window}): this changes '{alias}'. "
               f"Approve only if it can't wait")


if __name__ == "__main__":
    main()
