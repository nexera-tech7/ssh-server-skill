"""Safety guard for the ssh-servers skill. Works with any AI agent.

Two ways in:
  * Claude Code: .claude/hooks/ssh_guard.py calls parse_call() + evaluate() before a
    Bash command runs and shows Claude Code's own approve / deny prompt.
  * Every other agent (Codex, Cursor, Gemini CLI, Copilot, ...): remote.sh, transfer.sh
    and tunnel.sh call `guard.py gate ...` before they connect. A risky command is
    blocked until the user approves it from their own terminal:
        bash .claude/skills/ssh-servers/scripts/approve.sh <id>

This is a guardrail for an agent that follows its instructions, not a security
boundary: anything running as your user can reach your SSH keys.
"""
import datetime
import hashlib
import json
import os
import re
import shlex
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sshlib  # noqa: E402
from sshlib import READ_ONLY_SCRIPTS, is_read_only  # noqa: E402

PROJECT = sshlib.PROJECT
APPROVALS = os.path.join(PROJECT, "logs", "approvals")
APPROVAL_TTL = 15 * 60  # an approval is good for one run within 15 minutes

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


def is_bundled_script(path):
    """The skill's own on-server scripts are trusted and not content-scanned."""
    return os.path.normpath(os.path.dirname(os.path.abspath(path))).endswith(
        os.path.normpath("ssh-servers/scripts/on-server"))


def read_script(path):
    if is_bundled_script(path):
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def parse_call(cmd):
    """From a whole shell command line: (alias, remote_command, script_text, kind)."""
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
                if not os.path.isabs(path) and not os.path.exists(path):
                    path = os.path.join(PROJECT, path)
                return alias, " ".join(rest[2:]), read_script(path), "script:" + os.path.basename(rest[1])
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


def evaluate(alias, remote, script_text, kind, whole_cmd=""):
    """Why this call needs the user's approval, or None if it can run."""
    haystack = "\n".join([remote, script_text]) if kind != "none" else whole_cmd

    for pattern, why in DANGER + sshlib.danger_words():
        for m in re.finditer(pattern, haystack, re.I | re.M):
            if why == "recursive delete":
                tail = haystack[m.end():].split("\n")[0]
                targets = [t for t in re.split(r"[\s;&|]+", tail) if t and not t.startswith("-")]
                if targets and all(SAFE_RM_TARGETS.match(t) for t in targets[:3]):
                    continue
            return f"{why} on '{alias or '?'}': {m.group(0).strip()[:80]}"

    base = kind.split(":", 1)[-1] if kind.startswith("script:") else ""
    read_only = (kind in ("transfer-down", "tunnel") or base in READ_ONLY_SCRIPTS
                 or (kind in ("cmd", "ssh") and is_read_only(remote)))

    if alias and alias in readonly_hosts() and (kind == "tunnel" or not read_only):
        return f"'{alias}' is marked Mode: readonly in servers.md and this isn't read-only"

    window = sshlib.quiet_window()
    if alias and window and not read_only:
        return f"quiet hours ({window}): this changes '{alias}'. Approve only if it can't wait"
    return None


def notify(text):
    try:
        import notify as n
        n.send(text)
    except Exception:
        pass


def guard_action():
    return "deny" if sshlib.config()["GUARD_ACTION"].lower() == "deny" else "ask"


# ---------------------------------------------------------------- approvals (non-Claude agents)

def _id(kind, alias, what):
    return hashlib.sha1(f"{kind}|{alias}|{what}".encode("utf-8")).hexdigest()[:6]


def _claude_hook_active():
    """Inside Claude Code with the hook registered, the hook already asked the user."""
    if os.environ.get("SSH_GUARD_FORCE") == "1" or not os.environ.get("CLAUDECODE"):
        return False
    try:
        with open(os.path.join(PROJECT, ".claude", "settings.json"), encoding="utf-8") as f:
            return "ssh_guard.py" in f.read()
    except OSError:
        return False


def _log(alias, what):
    path = os.environ.get("SSH_AUDIT_LOG") or os.path.join(PROJECT, "logs", "ssh-audit.log")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s\t%s\texit=blocked\t%s\n" % (
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), alias, what.replace("\n", " ")))
    except OSError:
        pass


def gate(kind, alias, what, script_text=""):
    """Exit 0 to let the script connect, 3 to block it."""
    if _claude_hook_active():
        return 0
    reason = evaluate(alias, what, script_text, kind)
    if not reason:
        return 0

    rid = _id(kind, alias, what)
    ok = os.path.join(APPROVALS, rid + ".ok")
    if os.path.exists(ok):
        fresh = time.time() - os.path.getmtime(ok) < APPROVAL_TTL
        os.remove(ok)  # single use
        if fresh:
            return 0

    _log(alias, what)
    shown = f"{kind} {what}".strip()
    if guard_action() == "deny":
        notify(f"⛔ **blocked** - {reason.replace('`', chr(39))[:300]}")
        print(f"BLOCKED by ssh-servers guard: {reason}\n"
              f"GUARD_ACTION=deny: don't run this. Tell the user the exact command and why, "
              f"so they can run it themselves.\n  command: {shown}", file=sys.stderr)
        return 3

    os.makedirs(APPROVALS, exist_ok=True)
    with open(os.path.join(APPROVALS, rid + ".pending"), "w", encoding="utf-8") as f:
        json.dump({"id": rid, "time": time.time(), "alias": alias, "kind": kind,
                   "what": what, "reason": reason}, f)
    notify(f"⚠️ **approval needed** `{rid}` - {reason.replace('`', chr(39))[:300]}")
    print(f"BLOCKED by ssh-servers guard: {reason}\n"
          f"This needs the user's approval. Stop and show the user the exact command and why.\n"
          f"They approve it in their own terminal with:\n"
          f"  bash .claude/skills/ssh-servers/scripts/approve.sh {rid}\n"
          f"then run the same command again. Never run approve.sh yourself.\n"
          f"  command: {shown}", file=sys.stderr)
    return 3


def approve(rid=None):
    """Used by approve.sh, in the user's own terminal."""
    os.makedirs(APPROVALS, exist_ok=True)
    pending = []
    for name in sorted(os.listdir(APPROVALS)):
        if name.endswith(".pending"):
            try:
                with open(os.path.join(APPROVALS, name), encoding="utf-8") as f:
                    pending.append(json.load(f))
            except (OSError, ValueError):
                pass
    if not rid:
        if not pending:
            print("Nothing is waiting for approval.")
        for p in pending:
            age = int((time.time() - p["time"]) / 60)
            print(f"{p['id']}  {p['alias']}  {p['kind']} {p['what']}\n        why: {p['reason']}  ({age} min ago)")
        return 0
    match = [p for p in pending if p["id"] == rid]
    if not match:
        print(f"No pending request '{rid}'. Run approve.sh with no id to list them.")
        return 1
    p = match[0]
    print(f"Server:  {p['alias']}\nCommand: {p['kind']} {p['what']}\nWhy:     {p['reason']}")
    try:
        answer = input("Type yes to approve: ").strip().lower()
    except EOFError:
        answer = ""
    if answer != "yes":
        print("Not approved.")
        return 1
    os.remove(os.path.join(APPROVALS, rid + ".pending"))
    open(os.path.join(APPROVALS, rid + ".ok"), "w").close()
    notify(f"✅ **approved** `{rid}` by the user: {p['alias']} {p['kind']} {p['what'][:120]}")
    print("Approved for one run in the next 15 minutes. Tell the agent to go ahead.")
    return 0


def main(argv):
    if argv[:1] == ["approve"]:
        return approve(argv[1] if len(argv) > 1 else None)
    if argv[:1] == ["gate"] and len(argv) >= 3:
        kind, alias, rest = argv[1], argv[2], argv[3:]
        if kind == "script":
            path = rest[0] if rest else ""
            return gate("script:" + os.path.basename(path), alias,
                        " ".join([os.path.basename(path)] + rest[1:]), read_script(path))
        return gate(kind, alias, " ".join(rest))
    print("usage: guard.py gate <cmd|script|transfer-up|transfer-down|tunnel> <alias> ... | guard.py approve [id]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
