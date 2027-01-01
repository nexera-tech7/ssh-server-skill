"""Daily server report: visit every server, post one summary to Discord.

    python daily_report.py            # check all servers, post to Discord, print it too
    python daily_report.py --print    # print only, don't post
    python daily_report.py vps prod   # only these servers

Servers: REPORT_SERVERS in ssh-servers.config, else every `## alias` in servers.md,
else every Host in ~/.ssh/config. Read-only: it only runs on-server/report.sh.
Meant to run on a schedule (Task Scheduler / cron) with no AI agent involved.
"""
import datetime
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import notify  # noqa: E402
import sshlib  # noqa: E402

SKIP_HOSTS = {"github.com", "gitlab.com", "bitbucket.org", "ssh.dev.azure.com"}


def num(key, default):
    try:
        return int(sshlib.config().get(key, default))
    except ValueError:
        return default


def servers():
    listed = [s.strip() for s in sshlib.config().get("REPORT_SERVERS", "").split(",") if s.strip()]
    if listed:
        return listed
    found = []
    try:
        with open(os.path.join(sshlib.PROJECT, "servers.md"), encoding="utf-8") as f:
            text = re.sub(r"<!--.*?-->", "", f.read(), flags=re.S)  # skip the template
        found = re.findall(r"^##\s+(\S+)", text, re.M)
    except OSError:
        pass
    if found:
        return found
    try:
        with open(os.path.expanduser("~/.ssh/config"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*Host\s+(.+)", line, re.I)
                if m:
                    found += [h for h in m.group(1).split()
                              if not any(c in h for c in "*?!") and h not in SKIP_HOSTS]
    except OSError:
        pass
    return found


def find_bash():
    """Git Bash on Windows (not WSL's System32 bash.exe), plain bash elsewhere."""
    import shutil
    if os.name != "nt":
        return shutil.which("bash") or "bash"
    for c in (os.environ.get("SSH_SERVERS_BASH", ""),
              r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe",
              os.path.expanduser(r"~\AppData\Local\Programs\Git\bin\bash.exe")):
        if c and os.path.exists(c):
            return c
    found = shutil.which("bash") or "bash"
    return found


def collect(alias):
    """Run report.sh on the server; return a dict of facts, or an error string."""
    cmd = [find_bash(), os.path.join(HERE, "remote.sh"), alias, "--script",
           os.path.join(HERE, "on-server", "report.sh")]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return "timed out" if isinstance(e, subprocess.TimeoutExpired) else "couldn't run ssh"
    if r.returncode == 255:
        return "can't connect"
    if r.returncode == 3:
        return "blocked by the guard"
    facts = {"disk": [], "ssl": []}
    for line in r.stdout.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k in ("disk", "ssl"):
            facts[k].append(v)
        else:
            facts[k] = v
    if "host" not in facts:
        return "no report (exit %d)" % r.returncode
    return facts


def judge(f):
    """(problems, info) lists for one server's facts."""
    bad, info = [], []
    disk_warn, mem_warn = num("REPORT_DISK_WARN", 85), num("REPORT_MEM_WARN", 90)
    ssl_days, backup_hours = num("REPORT_SSL_DAYS", 14), num("REPORT_BACKUP_HOURS", 0)

    worst = ("", 0)
    for d in f["disk"]:
        mount, _, pct = d.rpartition(" ")
        if pct.isdigit():
            if int(pct) >= disk_warn:
                bad.append(f"disk {mount} {pct}%")
            if int(pct) > worst[1]:
                worst = (mount, int(pct))
    if worst[0] and worst[1] < disk_warn:
        info.append(f"disk {worst[1]}%")

    mem = f.get("mem_pct", "")
    if mem.isdigit():
        (bad if int(mem) >= mem_warn else info).append(f"mem {mem}%")

    try:
        if float(f.get("load", 0)) > 2 * int(f.get("cpus", 1) or 1):
            bad.append(f"load {f['load']} on {f.get('cpus')} cpus")
    except ValueError:
        pass

    if f.get("failed"):
        bad.append("failed: " + f["failed"].replace(".service", ""))
    if f.get("pm2_bad"):
        bad.append("pm2 down: " + f["pm2_bad"])
    if f.get("docker_bad"):
        bad.append("docker: " + f["docker_bad"])

    for s in f["ssl"]:
        domain, _, days = s.rpartition(" ")
        try:
            d = int(days)
        except ValueError:
            continue
        if d < 0:
            bad.append(f"SSL {domain} EXPIRED")
        elif d <= ssl_days:
            bad.append(f"SSL {domain} expires in {d}d")

    sec = int(f.get("security", "0") or 0)
    upd = int(f.get("updates", "0") or 0)
    if sec:
        bad.append(f"{sec} security updates")
    elif upd:
        info.append(f"{upd} updates")
    if f.get("reboot") == "yes":
        bad.append("reboot needed")

    if backup_hours and f.get("backup_hours", "").isdigit() and int(f["backup_hours"]) > backup_hours:
        bad.append(f"last backup {int(f['backup_hours']) // 24}d ago")

    if f.get("uptime_days"):
        info.append(f"up {f['uptime_days']}d")
    return bad, info


def build(aliases):
    today = datetime.datetime.now().strftime("%a %d %b %Y")
    lines, problems = [f"📊 **Daily server report** - {today}"], 0
    for alias in aliases:
        f = collect(alias)
        if isinstance(f, str):
            lines.append(f"❌ **{alias}** - {f}")
            problems += 1
            continue
        bad, info = judge(f)
        if bad:
            problems += 1
            lines.append(f"⚠️ **{alias}** - " + " · ".join(bad) + ("  (" + " · ".join(info) + ")" if info else ""))
        else:
            lines.append(f"✅ **{alias}** - all good · " + " · ".join(info))
    if not aliases:
        lines.append("No servers found. Add one with add_server.sh or list them in REPORT_SERVERS.")
    return lines, problems


def chunks(lines, limit=1800):
    out, cur = [], ""
    for line in lines:
        if cur and len(cur) + len(line) + 1 > limit:
            out.append(cur)
            cur = ""
        cur += line + "\n"
    if cur:
        out.append(cur)
    return out


def main(argv):
    only_print = "--print" in argv
    aliases = [a for a in argv if not a.startswith("--")] or servers()
    lines, problems = build(aliases)
    text = "\n".join(lines)
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", "replace").decode())
    if not only_print:
        if not notify.webhook_url().startswith("https://"):
            print("(no Discord webhook set in .ssh-servers.env, so nothing was posted)")
        for part in chunks(lines):
            notify.send(part)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
