# Servers

Notes about each server, so the AI knows what's where. Connection details live in `~/.ssh/config`. Never put passwords or keys here.

**Mode** controls what the AI may do without asking:
- `Mode: full`: runs anything it needs. Dangerous commands still ask first.
- `Mode: readonly`: only looks (logs, status, health checks). Every change asks you first.

<!-- Copy this block for each server:

## <alias>
- Mode: readonly
- Purpose: main VPS, hosts my web apps
- OS: Ubuntu 24.04
- Apps: myapp (pm2, /root/websites/myapp, port 3000, https://myapp.example.com)
- Database: MySQL, db `myapp`
- Notes: other sites on this box are off-limits

-->
