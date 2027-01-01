# ssh-server-skill

A Claude Code skill that lets Claude work on your SSH servers and VPSes directly: run commands, check health, read logs, back up, transfer files, open tunnels and deploy apps.

A safety hook stops dangerous commands until you approve them. Every action can also be logged to a Discord channel.

## What it does

- **Runs commands** on a server by its alias, as short, readable commands, one action at a time.
- **Health check**: memory, disk, top processes, failed services, open ports, nginx, pm2, docker, databases and recent errors, in one read-only snapshot.
- **Logs**: finds and tails nginx, pm2, systemd or docker logs, with an optional filter.
- **Backups**: database dumps (MySQL, Postgres) and folder archives to `~/backups` on the server, checked before anything risky.
- **File transfer** up and down, files or whole folders.
- **Tunnels** to reach a server's private port (for example a database) from your machine.
- **Deploys** a Node app: nginx, pm2, MySQL, certbot. See `.claude/skills/ssh-servers/references/deploy.md`.
- **Adds servers** to `~/.ssh/config`, including jump hosts (ProxyJump), and sets up keys.
- **Plan first (dry run)**: for deploys, migrations, upgrades and other risky jobs, Claude shows the full plan (backup, exact commands, how it checks, how it rolls back) and waits for your yes.
- **Edits look like yours**: no "edited by AI" comments or file names left on the server. The record lives in your local log and Discord.

## Safety guard

Before a command reaches a server, a hook checks it. It stops:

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

With `GUARD_ACTION=ask` you get an approval prompt. With `GUARD_ACTION=deny` the command is refused, and Claude tells you what it wanted to run. Use `deny` if you run Claude Code with permission prompts turned off.

## Requirements

- [Claude Code](https://claude.com/claude-code)
- bash and OpenSSH (on Windows, Git Bash is enough)
- Python 3, for the hook and Discord logging
- SSH key access to your servers

## Install

**Option A: use this repo as your workspace.**

```bash
git clone https://github.com/nexera-tech7/ssh-server-skill.git
cd ssh-server-skill
claude
```

**Option B: add it to an existing project.** Copy these into your project's root:

- `.claude/skills/ssh-servers/`
- `.claude/hooks/ssh_guard.py`
- the hook entry from `.claude/settings.json`; merge it with your own settings if you already have a `.claude/settings.json`
- `ssh-servers.config`, `danger-words.txt`, `servers.md`, `.ssh-servers.env.example`

The first time you open the project, Claude Code asks you to trust the folder. The hook runs only after you do.

## Setup

1. **Add a server.** Ask Claude, or run it yourself:

   ```bash
   bash .claude/skills/ssh-servers/scripts/add_server.sh myvps 203.0.113.10 --user root --mode full
   ```

   If you leave out `--user`, `--port`, `--key` or `--mode`, the defaults in `ssh-servers.config` are used. New servers are `readonly` unless you say otherwise.

2. **Describe it in `servers.md`**: what runs there and where. Claude reads this before working.

3. **Optional: Discord log.** Copy `.ssh-servers.env.example` to `.ssh-servers.env`, then paste your webhook URL there. That file is gitignored. Don't paste the URL into the chat.

Then ask things like "check the health of myvps", "why is nginx failing on myvps" or "deploy my app to myvps".

## Settings

| File | What you set |
|---|---|
| `ssh-servers.config` | `DISCORD_LEVEL` (`changes`, `all` or `alerts`), `GUARD_ACTION` (`ask` or `deny`), `PLAN_FIRST` (`risky`, `always` or `off`), `QUIET_HOURS`, defaults for new servers |
| `danger-words.txt` | extra words to stop, one per line; start a line with `re:` for a regex |
| `servers.md` | notes and `Mode: readonly` or `full` for each server |

A local log of every command is kept in `logs/ssh-audit.log` (gitignored).

## License

MIT © 2027 Sangam Neupane. See [LICENSE](LICENSE).
