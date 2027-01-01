"""Claude Code PreToolUse hook for the ssh-servers skill.

The rules live in .claude/skills/ssh-servers/scripts/guard.py, shared with the
script-level gate that other AI agents go through. Here a risky call gets Claude
Code's own prompt: "ask", or "deny" when GUARD_ACTION=deny in ssh-servers.config.
Everything else passes silently.
"""
import json
import os
import re
import sys

SKILL_SCRIPTS = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "skills", "ssh-servers", "scripts"))
sys.path.insert(0, SKILL_SCRIPTS)
import guard  # noqa: E402

REMOTE_HINT = re.compile(r"(remote\.sh|transfer\.sh|tunnel\.sh|\bssh\b|\bscp\b)")


def decide(reason):
    action = guard.guard_action()
    head = "⛔ **blocked**" if action == "deny" else "⚠️ **approval needed**"
    guard.notify(head + " - " + reason.replace("`", "'")[:300])
    tail = ("" if action == "ask" else
            " Blocked by GUARD_ACTION=deny: tell the user what you wanted to run and why;"
            " they can run it themselves or switch GUARD_ACTION to ask.")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": action,
        "permissionDecisionReason": "ssh-servers guard: " + reason + tail,
    }}))
    sys.exit(0)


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
    alias, remote, script_text, kind = guard.parse_call(cmd)
    reason = guard.evaluate(alias, remote, script_text, kind, whole_cmd=cmd)
    if reason:
        decide(reason)


if __name__ == "__main__":
    main()
