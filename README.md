# ssh-server-skill

An SSH skill for AI agents. It lets your agent work on your SSH servers and VPSes directly: run commands, check health, read logs, back up, transfer files, open tunnels and deploy apps.

It works with **Claude Code, OpenAI Codex, Cursor, Gemini CLI, GitHub Copilot** and any other agent that can run shell commands.

A safety guard stops dangerous commands until you approve them. Every action can also be logged to a Discord channel.

## What it does

- **Runs commands** on a server by its alias, as short, readable commands, one action at a time.
- **Health check**: memory, disk, top processes, failed services, open ports, nginx, pm2, docker, databases and recent errors, in one read-only snapshot.
- **Logs**: finds and tails nginx, pm2, systemd or docker logs, with an optional filter.
- **Backups**: database dumps (MySQL, Postgres) and folder archives to `~/backups` on the server, checked before anything risky.
- **File transfer** up and down, files or whole folders.
- **Tunnels** to reach a server's private port (for example a database) from your machine.
- **Deploys** a Node app: nginx, pm2, MySQL, certbot. See `.claude/skills/ssh-servers/references/deploy.md`.
- **Adds servers** to `~/.ssh/config`, including jump hosts (ProxyJump), and sets up keys.
- **Plan first (dry run)**: for deploys, migrations, upgrades and other risky jobs, the agent shows the full plan (backup, exact commands, how it checks, how it rolls back) and waits for your yes.
- **Security check**: SSH login settings, firewall, fail2ban, databases open to the internet, security updates, extra root accounts, SSH keys and readable `.env` files, rated high, medium or low, each with a fix. The agent fixes things only after you say yes.
- **Daily report to Discord**: one message each morning with every server's disk, memory, failed services, apps that are down, SSL expiry, security updates and backup age.
- **Edits look like yours**: no "edited by AI" comments or file names left on the server. The record lives in your local log and Discord.

## Safety guard

The guard is built into the scripts, so it works with every agent. Before a command reaches a server, it stops:

- recursive `rm` outside safe targets (such as `/tmp`, `node_modules` or `dist`)
- `DROP` / `TRUNCATE`, `dropdb`, `flushall`
- `mkfs`, `dd`, `fdisk`
- reboot, shutdown, release upgrades
- firewall and iptables changes
- SSH config and `authorized_keys` changes
- docker prune, user deletion, `chmod -R 777 /`
- any word or pattern you add to `danger-words.txt`

During your **quiet hours** (for example `QUIET_HOURS=18:00-23:00`), anything that changes a server asks first. Reads, logs and health checks still run.

Servers marked `Mode: readonly` in `servers.md` allow only read commands without asking.

**How you approve:**
- **Claude Code**: a hook shows you Claude Code's own approve / deny prompt.
- **Any other agent**: the command is blocked and the agent shows you an approval id. Run this in your own terminal, check the command, and type `yes`:
  ```bash
  bash .claude/skills/ssh-servers/scripts/approve.sh <id>     # or no id to list what's waiting
  ```
  The approval works once, within 15 minutes. `approve.sh` refuses to run without a real terminal, so the agent can't approve itself through its tool.

With `GUARD_ACTION=deny` there's no approval step: the command is refused, and the agent tells you what it wanted to run so you can run it yourself. Use `deny` if you run Claude Code with permission prompts turned off.

The guard is a guardrail for an agent that follows its instructions, not a security boundary. Anything running as your user can reach your SSH keys, so only use agents you trust with your servers.

## Requirements

- An AI agent that can run shell commands
- bash and OpenSSH (on Windows, Git Bash is enough)
- Python 3, for the safety guard and Discord logging
- SSH key access to your servers

## Install

Clone the repo and open it with your agent:

```bash
git clone https://github.com/nexera-tech7/ssh-server-skill.git
cd ssh-server-skill
```

| Agent | How it finds the skill |
|---|---|
| Claude Code | Run `claude` here. The skill and the approval hook load automatically once you trust the folder. |
| Codex, Cursor, GitHub Copilot and others | They read `AGENTS.md`, which points them to the skill. |
| Gemini CLI | It reads `GEMINI.md`, which points to the same place. |
| Anything else | Tell it: "Read AGENTS.md and follow it for server work." |

**Adding it to an existing project:** copy these into your project's root:

- `.claude/skills/ssh-servers/` (the skill, its scripts and the guard)
- `AGENTS.md` (and `GEMINI.md` if you use Gemini CLI). If you already have an `AGENTS.md`, paste this one's contents into it.
- `ssh-servers.config`, `danger-words.txt`, `servers.md`, `.ssh-servers.env.example`
- For Claude Code: `.claude/hooks/ssh_guard.py`, and the hook entry from `.claude/settings.json`. Merge it with your own settings if you already have a `.claude/settings.json`.

## Setup

1. **Add a server.** Ask your agent, or run it yourself:

   ```bash
   bash .claude/skills/ssh-servers/scripts/add_server.sh myvps 203.0.113.10 --user root --mode full
   ```

   If you leave out `--user`, `--port`, `--key` or `--mode`, the defaults in `ssh-servers.config` are used. New servers are `readonly` unless you say otherwise.

2. **Describe it in `servers.md`**: what runs there and where. The agent reads this before working.

3. **Optional: Discord log.** Copy `.ssh-servers.env.example` to `.ssh-servers.env`, then paste your webhook URL there. That file is gitignored. Don't paste the URL into the chat.

4. **Optional: daily report.** Schedule it to run every morning. On Windows:

   ```bat
   schtasks /Create /SC DAILY /ST 08:00 /TN "ssh-servers daily report" /TR "python \"C:\path\to\ssh-server-skill\.claude\skills\ssh-servers\scripts\daily_report.py\""
   ```

   On Linux or macOS, add this with `crontab -e`:

   ```
   0 8 * * * cd /path/to/ssh-server-skill && python3 .claude/skills/ssh-servers/scripts/daily_report.py >/dev/null 2>&1
   ```

   Try it first with `python .claude/skills/ssh-servers/scripts/daily_report.py --print`. Your SSH key must work without a passphrase prompt, or be loaded in ssh-agent.

Then ask things like "check the health of myvps", "why is nginx failing on myvps" or "deploy my app to myvps".

## Settings

| File | What you set |
|---|---|
| `ssh-servers.config` | `DISCORD_LEVEL` (`changes`, `all` or `alerts`), `GUARD_ACTION` (`ask` or `deny`), `PLAN_FIRST` (`risky`, `always` or `off`), `QUIET_HOURS`, `REPORT_*` (daily report servers and warning levels), defaults for new servers |
| `danger-words.txt` | extra words to stop, one per line; start a line with `re:` for a regex |
| `servers.md` | notes and `Mode: readonly` or `full` for each server |

A local log of every command, including blocked ones, is kept in `logs/ssh-audit.log` (gitignored).

## License

MIT © 2027 Sangam Neupane. See [LICENSE](LICENSE).
