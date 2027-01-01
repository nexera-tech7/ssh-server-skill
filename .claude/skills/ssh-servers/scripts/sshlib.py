"""Shared helpers for the ssh-servers skill: user config, danger words, read-only detection.

Used by notify.py (Discord filtering) and .claude/hooks/ssh_guard.py (approvals).
"""
import os
import re

PROJECT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))

DEFAULTS = {
    "DISCORD_LEVEL": "changes",   # all | changes | alerts
    "GUARD_ACTION": "ask",        # ask | deny
    "PLAN_FIRST": "risky",        # risky | always | off
    "QUIET_HOURS": "",            # e.g. 18:00-23:00; empty = off
    "DEFAULT_USER": "root",
    "DEFAULT_PORT": "22",
    "DEFAULT_KEY": "~/.ssh/id_ed25519",
    "DEFAULT_MODE": "readonly",   # readonly | full
}


def config():
    """KEY=value lines from ssh-servers.config; never executed, only parsed."""
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(PROJECT, "ssh-servers.config"), encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    cfg[k.strip().upper()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return cfg


def danger_words():
    """(regex, label) pairs from danger-words.txt. Plain lines match as literal text,
    case-insensitive; lines starting with 're:' are regular expressions."""
    out = []
    try:
        with open(os.path.join(PROJECT, "danger-words.txt"), encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("re:"):
                    pat = line[3:].strip()
                    try:
                        re.compile(pat)
                    except re.error:
                        continue
                    out.append((pat, "your danger word /" + pat + "/"))
                else:
                    out.append((re.escape(line), "your danger word '" + line + "'"))
    except OSError:
        pass
    return out


def _minutes(hhmm):
    """'18', '18:30' or '6pm'-free 24h text -> minutes after midnight, or None."""
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*", hhmm)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if h == 24 and mi == 0:
        return 24 * 60
    return h * 60 + mi if h < 24 and mi < 60 else None


def quiet_window(now=None):
    """The QUIET_HOURS window the local time falls in ('18:00-23:00'), else ''.
    Several windows may be comma-separated; a window may cross midnight (22:00-06:00)."""
    import datetime
    now = now or datetime.datetime.now()
    t = now.hour * 60 + now.minute
    for part in config().get("QUIET_HOURS", "").split(","):
        if "-" not in part:
            continue
        a, b = (_minutes(x) for x in part.split("-", 1))
        if a is None or b is None or a == b:
            continue
        inside = a <= t < b if a < b else (t >= a or t < b)
        if inside:
            return part.strip()
    return ""


READ_ONLY_CMDS = {
    "cat", "ls", "tail", "head", "grep", "egrep", "zgrep", "zcat", "df", "du", "free", "uptime",
    "ps", "whoami", "id", "hostname", "uname", "date", "journalctl", "wc", "sort", "uniq", "awk",
    "cut", "tr", "column", "stat", "file", "which", "echo", "printf", "test", "true", "dmesg",
    "last", "w", "lsblk", "ss", "netstat", "ping", "dig", "nslookup", "curl", "vmstat", "iostat",
    "lscpu", "nproc", "readlink", "realpath", "basename", "dirname", "find", "sed",
    "top", "ip", "getent", "apt", "dpkg", "lsof", "[", "node", "npm", "cd", "pwd",
}
READ_ONLY_SUB = {
    "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-unit-files", "--failed", "cat", "show"},
    "pm2": {"ls", "list", "jlist", "logs", "status", "describe", "show", "info", "prettylist"},
    "docker": {"ps", "logs", "inspect", "stats", "images", "system", "top", "version", "info"},
    "git": {"status", "log", "diff", "show", "branch", "remote", "rev-parse", "fetch"},
    "nginx": {"-t", "-T", "-v", "-V"},
}
# node/npm only count as reads with these first args
READ_ONLY_FIRST_ARG = {"node": {"-v", "--version"}, "npm": {"-v", "--version", "ls", "list", "view"}}
READ_ONLY_SCRIPTS = {"health_check.sh", "logs.sh", "report.sh", "security_check.sh"}


def is_read_only(remote):
    if not remote.strip():
        return False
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
        if w0 in READ_ONLY_FIRST_ARG:
            if len(words) > 1 and words[1] in READ_ONLY_FIRST_ARG[w0]:
                continue
            return False
        if w0 in READ_ONLY_CMDS:
            continue
        subs = READ_ONLY_SUB.get(w0)
        if subs and len(words) > 1 and words[1] in subs:
            continue
        return False
    return True


def is_read_action(what):
    """Classify an audit entry ('<command>', 'script:<name> args', 'transfer down ...')."""
    if what.startswith("script:"):
        return what[7:].split()[0] in READ_ONLY_SCRIPTS if len(what) > 7 else False
    if what.startswith("transfer "):
        return what.startswith("transfer down")
    if what.startswith("tunnel"):
        return True
    return is_read_only(what)
