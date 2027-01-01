# Agent instructions: SSH servers

This project lets an AI agent work on the user's SSH servers and VPSes directly.

**Before any server work, read `.claude/skills/ssh-servers/SKILL.md` and follow it.** That includes running commands, checking health, reading logs, backups, deploys, file transfers, tunnels and adding servers. The `.claude` folder name comes from Claude Code, but the instructions and scripts are for any agent.

The rules that matter most:

1. **Use the scripts in `.claude/skills/ssh-servers/scripts/`**, not plain `ssh` or `scp`. They add timeouts, logging and the safety guard.
   ```bash
   bash .claude/skills/ssh-servers/scripts/list_servers.sh
   bash .claude/skills/ssh-servers/scripts/remote.sh <alias> '<command>'
   bash .claude/skills/ssh-servers/scripts/remote.sh <alias> --script .claude/skills/ssh-servers/scripts/on-server/health_check.sh
   ```
2. **If a script prints `BLOCKED by ssh-servers guard`** (exit code 3), stop. Show the user the exact command and why you need it. Ask them to run `bash .claude/skills/ssh-servers/scripts/approve.sh <id>` in their own terminal. After they confirm, run the same command again. Never run `approve.sh` yourself, and never rephrase the command to get around the guard.
3. **Plan first for risky jobs** (deploys, migrations, upgrades): show the plan and wait for a yes. Follow the user's `PLAN_FIRST` and `QUIET_HOURS` in `ssh-servers.config`.
4. **Leave no AI traces on servers.** No "edited by AI", "Claude", "ChatGPT" or similar in files, comments, file names or commits. Edits should look like the user's own work.
5. **Secrets stay secret.** Never print `.env` values, the Discord webhook or private keys.
