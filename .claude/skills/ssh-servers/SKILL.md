---
name: ssh-servers
description: Connect to and work on remote Linux servers over SSH - run commands, read logs, diagnose problems, check health (CPU, RAM, disk, services, pm2, nginx, docker), back up databases and folders, deploy Node apps with nginx + pm2 + certbot, upload and download files, edit remote config files safely, open tunnels to remote databases, register new servers, and set up SSH key login. Use this skill whenever the user mentions a VPS, server, droplet, EC2/Lightsail box, remote machine, an IP address or hostname to log into, "ssh", "on the server", "prod", "staging", deploying or going live, checking why a site is down, reading server logs, restarting a remote service, backing up a database, copying files to or from a server, or adding a new server - even if they don't say "ssh".
---

# SSH Servers

Lets you work on the user's remote servers directly instead of handing them commands to paste. This works with any AI agent that can run shell commands (Claude Code, Codex, Cursor, Gemini CLI, Copilot and others). You run every command yourself through your shell tool with the bundled scripts, read the output, and keep going until the task is done.

The user chose **full autonomy**: run what the task needs without asking, including restarts, installs, and config changes. Two things limit that:
- A **safety guard** (`scripts/guard.py`) checks every call before it connects. It stops dangerous commands: data loss, lockout and downtime, plus the user's own words in `danger-words.txt`. How you get stopped depends on your agent:
  - **Claude Code**: a hook shows the user an approve / deny prompt. While it waits, the user is deciding.
  - **Any other agent**: the script refuses with `BLOCKED by ssh-servers guard` and exit code 3, and prints an approval id. Stop. Show the user the exact command and why you need it, and ask them to run `bash .claude/skills/ssh-servers/scripts/approve.sh <id>` in their own terminal. After they say it's approved, run the same command again. It works once, within 15 minutes.
  - With `GUARD_ACTION=deny` there's no approval step. Tell the user the exact command and why, so they can run it themselves.

  Never run `approve.sh` yourself, never rephrase a command to get past the guard, and always use the scripts rather than plain `ssh`/`scp`, because the guard lives in the scripts.
- Servers marked `Mode: readonly` in `servers.md`. On those, only read-only commands run freely, and anything that changes the server needs the user's approval. Plan around this: diagnose freely, then propose the fix.
- **Plan first** (section 4b). For risky jobs, show the whole plan and wait for the user's yes before changing anything.
- **Quiet hours** (`QUIET_HOURS` in `ssh-servers.config`, the user's local time). Inside that window, the guard stops anything that changes a server. Reads, health checks, downloads and tunnels still run. If a change can wait, diagnose now and tell the user you'll apply the fix after the window ends, or that they can approve it now if it's urgent. Don't schedule the change around the window on your own.

Scripts are in `.claude/skills/ssh-servers/scripts/` (paths below are relative to that folder). The ones in `on-server/` run **on the server** via `remote.sh --script`.

## 1. Figure out which server

Connection details live in `~/.ssh/config` as `Host` aliases. That is the standard place, so plain `ssh prod`, `scp` and VS Code Remote all work too. Extra context goes in `servers.md` at the project root: purpose, apps, paths, domains, and `Mode`.

1. Run `bash scripts/list_servers.sh` to see aliases and notes.
2. Match what the user said ("prod", "the vps", an IP) to an alias. If exactly one server exists, use it. If the IP or name isn't registered, register it (section 7) first.
3. Only ask if it's truly ambiguous.

## 2. Running commands

```bash
bash scripts/remote.sh <alias> '<command>'
bash scripts/remote.sh <alias> --script scripts/on-server/<script>.sh [args]
```

The wrapper never hangs on a password prompt (BatchMode), times out dead connections, trusts new host keys but refuses changed ones, and writes each call to the audit log and to Discord (section 9).

**Write commands the way a careful person types them.** The user reads every command in the Discord log, so:
- One clear action per call: `systemctl restart nginx`, then `systemctl status nginx --no-pager`. Don't chain ten steps into one unreadable line.
- Chaining 2–3 related *reads* with `&&` or `;` is fine, for example `df -h; free -h`.
- Put longer logic in a small local script and run it with `--script`, instead of a giant inline one-liner.
- Single-quote the remote command so `$VARS`, `*` and `|` expand on the server.

Things that hang or flood the output:
- **Never run interactive programs**: `nano`, `vim`, `top`, `less`, `htop`, bare `mysql`, or `pm2 logs` without `--nostream`. Use `top -bn1`, `journalctl --no-pager`, `systemctl status --no-pager`, `mysql -e '...'`.
- **Cap output** with `tail -n 200`, `head` or `grep -m`.
- **Long jobs**: give your shell tool a longer timeout, or run the job with `nohup cmd > /tmp/job.log 2>&1 &` and poll the log.
- **sudo**: use `sudo -n`. If it needs a password, tell the user.
- **apt**: `DEBIAN_FRONTEND=noninteractive apt-get -y ...`.

## 3. Diagnosing and logs

Full snapshot (load, memory, disk, failed services, ports, nginx, pm2, docker, databases, OOM kills, errors in the last hour, firewall, updates):
```bash
bash scripts/remote.sh <alias> --script scripts/on-server/health_check.sh
```

Logs for an app, found automatically in pm2, systemd, docker or nginx:
```bash
bash scripts/remote.sh <alias> --script scripts/on-server/logs.sh                 # list log sources
bash scripts/remote.sh <alias> --script scripts/on-server/logs.sh shop 100        # last 100 lines
bash scripts/remote.sh <alias> --script scripts/on-server/logs.sh shop 50 'error|fail'
bash scripts/remote.sh <alias> --script scripts/on-server/logs.sh nginx 50
```

Typical follow-ups:
- **Site down**: `curl -sI localhost:<port>`, then `nginx -t`, then the app's logs.
- **Disk full**: `du -xh / --max-depth=2 2>/dev/null | sort -h | tail -20`, `journalctl --disk-usage`.
- **Out of memory**: `dmesg -T | grep -i -m20 'killed process'`.

Report back in plain language: what was wrong, what you changed, and how you confirmed it's fixed.

## 4. Backups: before anything risky

Before a migration, a big config change, a redeploy or any delete, take a backup. It's cheap, and the user can't undo without one:
```bash
bash scripts/remote.sh <alias> --script scripts/on-server/backup.sh db mysql <dbname>
bash scripts/remote.sh <alias> --script scripts/on-server/backup.sh db postgres <dbname>
bash scripts/remote.sh <alias> --script scripts/on-server/backup.sh dir /root/websites/<app>
```
Backups go to `~/backups/` on the server, are verified, and are never deleted automatically. If MySQL denies access, pass credentials as an extra arg: `--defaults-extra-file=/path/.my.cnf`. Mention the backup path in your report.

## 4b. Plan first (dry run)

Some jobs are hard to undo halfway through. For those, look first, write the plan, and change nothing until the user says yes. Reading the server to build the plan is fine: check versions, disk, what's running, the current config.

When to plan first depends on `PLAN_FIRST` in `ssh-servers.config`:
- `risky` (default): deploys and redeploys, database migrations or schema changes, package or runtime upgrades (`apt upgrade`, a new Node major, `npm update`), changes to more than one service or config file in one job, anything touching DNS, SSL, the firewall or SSH, and moving or deleting data. A single restart or a one-line fix that the user asked for doesn't need a plan.
- `always`: any job that changes a server.
- `off`: no plan step. The guard and readonly mode still apply.

If the user says "just do it" for this job, skip the plan for this job only.

Show the plan in this shape, filled in with real values from the server:

```
Plan: <one line: what and why> on <alias>

Now:      <what you found, for example "shop v1.4 on pm2, port 3000, 41% disk">
Backup:   <the backup.sh command you will run first, or "none needed" and why>
Steps:
  1. <command>        <- short reason
  2. <command>        <- short reason
  ...
Check:    <how you'll confirm it worked, for example "curl -sI https://shop.example.com gives 200">
If it fails: <how you'll roll back, using the backup>
Downtime: <none / about N seconds during step X>
```

Write the steps as the exact commands you'll run, in the same short human style as section 2, so the user can spot a mistake. Keep the plan to one screen. For a long deploy, group steps by stage rather than listing 40 commands.

Then ask one question: "Run this plan on <alias>?" Wait for the answer.
- **Yes**: post `python scripts/notify.py "📋 **<alias>** plan approved: <one line>"` so Discord records it, then run the steps in order.
- **Changes requested**: update the plan and show it again.
- **No**: stop. Nothing has changed.

While running, stick to the plan. If something unexpected happens (a step fails, or the server isn't what the plan assumed), stop and tell the user what happened and what you'd do next. A small fix needed to finish the same step is fine. Don't add new steps silently. At the end, report each step's result and the check.

## 5. Files: upload, download, edit

```bash
bash scripts/transfer.sh up   <alias> <local_path> <remote_path>
bash scripts/transfer.sh down <alias> <remote_path> <local_path>
```
Files go over scp. Folders are streamed as tar, because there's no rsync on this Windows machine.

**Editing a remote config file:**
1. Read it first (`cat`).
2. Back it up: `cp -a file file.bak.$(date +%Y%m%d-%H%M%S)`.
3. Write the new contents with a quoted heredoc, or write the file locally in the scratchpad and `transfer.sh up` it. Never use an editor.
4. Validate: `nginx -t`, `sshd -t`, `visudo -c`, `docker compose config -q`. If validation fails, restore the backup.
5. Reload and confirm it's healthy.

**Edits must look like the user's own work.** Don't leave comments such as "edited by Claude", "generated by AI", "ChatGPT" or "assistant". Don't put AI or tool names in file names, commit messages, backup names or anything else you leave on the server. Match the file's existing style. The Discord log and the local audit log are where your actions are recorded, not the server.

Don't touch config for sites or apps that your task isn't about, for example other sites' nginx server blocks.

## 6. Deploying

For "deploy this", "put it live", "set up <app> on the VPS", read `references/deploy.md` and follow it. A deploy is a risky job, so show the plan first (section 4b). It covers Node 20, pm2, MySQL, nginx with websockets, Cloudflare DNS and certbot. If the user asks to be guided step by step, give one command at a time instead of running them.

## 7. Registering a new server

```bash
bash scripts/add_server.sh <alias> <host_or_ip> [--user U] [--port P] [--key K] [--jump <bastion-alias>] [--mode readonly|full]
```
This adds a `Host` block to `~/.ssh/config`, starts an entry in `servers.md` with the mode, and tests the connection. Options you leave out come from the user's defaults in `ssh-servers.config` (`DEFAULT_USER`, `DEFAULT_PORT`, `DEFAULT_KEY`, `DEFAULT_MODE`), so usually only the alias and IP are needed. Pass `--mode` only if the user says so. `--jump` reaches a private server through another registered one. Afterwards, fill in the `servers.md` entry (purpose, apps, paths, domains) and keep it updated.

If the test says `Permission denied (publickey)`, go to section 8.

## 8. First-time key setup and hardening

You can't type passwords, and that's deliberate. The user runs the one password step themselves. Give them this to run in their terminal (in Claude Code they can type it after `!`; in other agents, in any terminal), filled in with the real user, host and port:

```powershell
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh -p 22 root@1.2.3.4 "umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys"
```
If there's no key yet, run `ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""` first. Never print the private key.

Once `remote.sh <alias> 'whoami'` works, offer hardening. The guard will stop it for the user's approval:
1. Write `/etc/ssh/sshd_config.d/10-hardening.conf` containing `PasswordAuthentication no`, `KbdInteractiveAuthentication no`, `PermitRootLogin prohibit-password`.
2. Run `sshd -t`. If it fails, delete the file and stop.
3. Reload with `systemctl reload ssh || systemctl reload sshd`. Existing sessions survive this.
4. **Open a brand-new connection** to prove key login still works. If it fails, remove the file and reload.

## 9. Activity log (local + Discord)

Every `remote.sh`, `transfer.sh` and `tunnel.sh` call is appended to `logs/ssh-audit.log` in the project, with time, server, exit code and command. It is also posted to Discord as one short line, like `✅ **vps** \`pm2 restart shop\``. When the guard pauses or blocks a command, Discord gets a `⚠️ approval needed` or `⛔ blocked` message, at every level.

How much reaches Discord depends on `DISCORD_LEVEL` in `ssh-servers.config`:
- `all`: every command.
- `changes` (default): changes and failures only. Reads like `ls`, `tail`, status checks and health checks are skipped.
- `alerts`: failures and approval requests only.

The local audit log always records everything.

The webhook URL is a secret. The user puts it in `.ssh-servers.env` at the project root (gitignored): `DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...`. Don't ask them to paste it into chat. Never print it or copy it anywhere. If no webhook is set, logging to Discord is silently skipped.

## User preferences

The user sets these themselves. Read them, but don't change them unless asked:
- `ssh-servers.config`: `DISCORD_LEVEL`, `GUARD_ACTION` (ask/deny), `PLAN_FIRST` (risky/always/off), `QUIET_HOURS`, and the `DEFAULT_*` values for new servers.
- `danger-words.txt`: extra words or `re:` patterns that always need approval.
- `servers.md`: per-server `Mode`.
- An approval may take a while: the user may be away, or approving from their phone. Wait for it. Don't work around it.

## 10. Tunnels

To reach a server's database or internal port from this PC without opening it to the internet, run this in the background (in Claude Code, the Bash tool's `run_in_background`), because it keeps running:
```bash
bash scripts/tunnel.sh <alias> 3307 3306      # server MySQL -> localhost:3307 here
```
Stop it by stopping that background task when done.

## 11. Speed: connection reuse (optional)

Setting `SSH_MUX=1` before a command reuses one SSH connection for 10 minutes, which saves about a second per call. It's off by default because it isn't yet verified with Git Bash on Windows. To test it, run `SSH_MUX=1 bash scripts/remote.sh <alias> 'echo 1'` twice. If both work, it's safe to use in that session.

## 12. Daily report to Discord

`scripts/daily_report.py` visits every server, runs the read-only `on-server/report.sh`, and posts one summary to Discord. It covers disk, memory, load, failed services, pm2 and docker apps that are down, SSL certificates close to expiry, security updates, reboot needed and backup age. Each server gets one line: ✅ all good, ⚠️ with the problems, or ❌ can't connect.

```bash
python scripts/daily_report.py            # all servers, post to Discord and print
python scripts/daily_report.py --print    # print only
python scripts/daily_report.py vps        # one server
```

It's meant to run on a schedule on the user's own machine, with no agent involved. If the user asks to set it up, give them the command for their system (below) and let them run it, or run it yourself if they ask you to. Use the real project path.

- **Windows** (Task Scheduler, 8:00 every day):
  `schtasks /Create /SC DAILY /ST 08:00 /TN "ssh-servers daily report" /TR "python \"<project>\.claude\skills\ssh-servers\scripts\daily_report.py\""`
- **Linux / macOS** (cron): add with `crontab -e`:
  `0 8 * * * cd <project> && python3 .claude/skills/ssh-servers/scripts/daily_report.py >/dev/null 2>&1`

The machine must be on at that time, and the SSH key must work without a passphrase prompt (or be loaded in ssh-agent). Which servers and when to warn: `REPORT_*` in `ssh-servers.config`. When the user asks "how are my servers" in chat, running this with `--print` is a quick overview. Use `health_check.sh` to dig into one server.

## 13. Security check

When the user asks "is my server secure", "check security" or "harden it", or after setting up a new server, run:
```bash
bash scripts/remote.sh <alias> --script scripts/on-server/security_check.sh
```
It only reads. It prints `HIGH` / `MED` / `LOW` / `OK` lines, each with a fix, and a summary. It covers SSH login settings, firewall, fail2ban, databases open to the internet, security updates and automatic updates, reboot needed, extra root accounts, accounts with no password, authorized SSH keys, the docker group, passwordless sudo, and `.env` files anyone can read. It works best as root or with passwordless sudo, and says which checks it skipped otherwise.

Report it in plain language, worst first, and say what each problem means in practice. For example: "MySQL is reachable from the internet, so anyone can try passwords on it." Then offer to fix the findings. Don't fix anything without a yes:
- Show the fixes as one plan (section 4b), highest first.
- SSH findings: use the hardening flow in section 8. It proves key login works before passwords are turned off.
- Firewall: allow SSH **before** enabling it (`ufw allow OpenSSH`, then the app ports, then `ufw --force enable`), or the user is locked out. Check what the provider's cloud firewall already does.
- A database on all interfaces: set `bind-address = 127.0.0.1` (MySQL) or `listen_addresses = 'localhost'` (PostgreSQL), or `bind 127.0.0.1` (Redis). Check first that no other server connects to it.
- Unknown SSH keys or accounts: only the user knows which are theirs. List them and ask. Never delete one on your own.

Afterwards run the check again and show the new summary.

## Stop and confirm

The guard catches most of these, but use your own judgment too. Ask before:
- Changes to SSH access or the firewall (outside the hardening flow).
- Deleting data that can't be regenerated, or dropping databases, tables or docker volumes.
- `reboot`, `shutdown` or `do-release-upgrade`.
- Anything on a server the user didn't point you at.

Also stop if SSH warns `REMOTE HOST IDENTIFICATION HAS CHANGED`. It could be a reinstall or an interception, and only the user can tell which. Don't clear known_hosts yourself.

## Secrets

Use server secrets, don't display them. Check a value is set with `grep -c '^DB_PASSWORD=' .env`, or list key names with `cut -d= -f1 .env`. Generate new secrets on the server (`openssl rand -hex 32`) so they never pass through chat. Never copy secrets into `servers.md`, commits, Discord or your replies.
