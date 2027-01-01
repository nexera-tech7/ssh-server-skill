"""Post short lines to a Discord webhook. Silent no-op if no webhook is configured.

    python notify.py "<message>"                      # send as-is (approvals, alerts)
    python notify.py event <host> <exit> "<what>"     # audit entry, filtered by DISCORD_LEVEL

Webhook URL: DISCORD_WEBHOOK_URL env var, or the project's .ssh-servers.env (gitignored).
DISCORD_LEVEL in ssh-servers.config: all | changes (default) | alerts.
Never print or log the URL itself.
"""
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sshlib  # noqa: E402


def webhook_url():
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if url:
        return url
    try:
        with open(os.path.join(sshlib.PROJECT, ".ssh-servers.env"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("DISCORD_WEBHOOK_URL="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def send(message):
    url = webhook_url()
    if not url.startswith("https://"):
        return
    body = json.dumps({
        "content": message[:1900],
        "allowed_mentions": {"parse": []},  # command text can never ping @everyone
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "User-Agent": "ssh-servers-log/1.0",
    })
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass  # logging must never break the actual work


def event_message(host, code, what):
    """Return the Discord line for an audit entry, or None if the level filters it out."""
    level = sshlib.config()["DISCORD_LEVEL"].lower()
    failed = code not in ("0", "-")
    if level == "alerts" and not failed:
        return None
    if level == "changes" and not failed and sshlib.is_read_action(what):
        return None
    icon = "❌" if failed else ("🔌" if code == "-" else "✅")
    short = what.replace("`", "'")
    if len(short) > 140:
        short = short[:137] + "..."
    suffix = f" (exit {code})" if failed else ""
    return f"{icon} **{host}** `{short}`{suffix}"


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["event"] and len(args) >= 4:
        msg = event_message(args[1], args[2], " ".join(args[3:]))
        if msg:
            send(msg)
    elif args:
        send(" ".join(args))
