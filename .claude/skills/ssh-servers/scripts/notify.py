"""Post one short line to a Discord webhook. Silent no-op if no webhook is configured.

Webhook URL comes from the DISCORD_WEBHOOK_URL env var, or from the project's
.ssh-servers.env file (gitignored). Never print or log the URL itself.

    python notify.py "<message>"
"""
import json
import os
import sys
import urllib.request

PROJECT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))


def webhook_url():
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if url:
        return url
    try:
        with open(os.path.join(PROJECT, ".ssh-servers.env"), encoding="utf-8") as f:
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


if __name__ == "__main__":
    if len(sys.argv) > 1:
        send(" ".join(sys.argv[1:]))
