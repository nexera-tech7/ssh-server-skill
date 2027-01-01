# Automated deploy (Node app + MySQL + nginx + pm2 + certbot on Ubuntu)

Read this when the user asks you to deploy, ship, or "put X live" on one of their servers and wants you to do it. If they say "guide me", "give me the commands" or "step by step", don't run anything yourself. Give one command per message, wait for them to paste the output and say "next", and follow the same steps below.

## Before touching the server, collect these (ask once, all together)

| Need | Example | Notes |
|---|---|---|
| server alias | `vps` | from `list_servers.sh` |
| app name | `shop` | used for the folder, pm2 name, nginx file and DB name |
| git repo URL | `https://github.com/me/shop.git` | if private, see "Private repos" |
| domain | `shop.example.com` | a subdomain of the user's domain |
| database | MySQL (default) / Postgres / none | |
| prod env values | API keys etc. | the user supplies these. Never read their local `.env` |

## Steps

Before step 1, unless `PLAN_FIRST=off` or the user said to just do it: look at the server (what's installed, free ports, existing nginx sites, disk), then show the plan from SKILL.md section 4b with the real app name, domain, port and database. Wait for a yes.

Keep each step small and check its result before moving on. Each step says how to confirm it worked.

1. **Server prep** (skip parts already done; check with `which nginx git curl`, `ufw status`).
   `DEBIAN_FRONTEND=noninteractive apt-get update && apt-get -y upgrade`
   `apt-get -y install git curl nginx`
   Firewall: run `ufw allow OpenSSH`, `ufw allow 80` and `ufw allow 443` *before* `ufw enable`. The hook will ask the user to confirm `ufw enable`; that is expected. Confirm: `ufw status` lists OpenSSH.

2. **Node 20 + pm2 + database**
   Node: `curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && apt-get install -y nodejs`, then `npm i -g pm2`. Confirm: `node -v`, `pm2 -v`.
   MySQL: `apt-get -y install mysql-server`. Generate the password *on the server*, so it never appears in chat:
   `DBPASS=$(openssl rand -hex 16); mysql -e "CREATE DATABASE IF NOT EXISTS shop; CREATE USER IF NOT EXISTS 'shop'@'localhost' IDENTIFIED BY '$DBPASS'; GRANT ALL ON shop.* TO 'shop'@'localhost'; FLUSH PRIVILEGES;"`. Then write it straight into the app's `.env` in the same command (step 3). Don't echo it.

3. **Code + .env**
   `mkdir -p /root/websites && git clone <repo> /root/websites/shop`
   Write `/root/websites/shop/.env` with a quoted heredoc (never an editor). Include `NODE_ENV=production`, the DB settings, a fresh `JWT_SECRET=$(openssl rand -hex 32)` (generate on the server), and the values the user gave you. `chmod 600 .env`. Confirm the keys are there with `cut -d= -f1 .env`, which shows names only, not values.

4. **Install + build**
   `cd /root/websites/shop && npm install && npm run build`. If `server/` has its own `package.json`: `cp .env server/.env && cd server && npm install`, and run the seed script **once** (check the repo's package.json for its name).

5. **Start with pm2**
   `cd /root/websites/shop && NODE_ENV=production pm2 start <entry or "npm -- start"> --name shop && pm2 save`
   `pm2 startup` prints a command. Run that too, so pm2 comes back after a reboot.
   Read the real port from `pm2 logs shop --lines 30 --nostream`. Don't assume 3000. Confirm: `curl -sI localhost:<port>`.

6. **nginx**
   Write `/etc/nginx/sites-available/shop` with a heredoc:
   ```
   server {
       listen 80;
       server_name shop.example.com;
       location / {
           proxy_pass http://127.0.0.1:<port>;
           proxy_http_version 1.1;
           proxy_set_header Upgrade $http_upgrade;
           proxy_set_header Connection "upgrade";
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```
   `ln -sf /etc/nginx/sites-available/shop /etc/nginx/sites-enabled/shop && nginx -t && systemctl reload nginx`.
   **Never modify another site's file** in sites-available or sites-enabled. If `nginx -t` fails because of someone else's config, stop and tell the user.

7. **DNS**: this is the user's job, in Cloudflare. Tell them to add an A record for the subdomain pointing to the server IP, with the proxy **off** (grey cloud) until the certificate works. Then verify it yourself, locally: `dig +short shop.example.com @1.1.1.1` must return the server IP. Wait and retry, don't continue early, because certbot fails without DNS.

8. **HTTPS**
   `certbot --nginx -d shop.example.com --redirect --non-interactive --agree-tos -m <user's email, ask them>` (install with `apt-get -y install certbot python3-certbot-nginx` if missing).
   Then set `FRONTEND_URL=https://shop.example.com` in `.env` and run `pm2 restart shop --update-env`.
   Confirm: `curl -sI https://shop.example.com` returns 200/301/302 with a valid certificate.

Finish with a short report: URL, pm2 name, port, folder, and database name. Don't include passwords. Update the server's entry in `servers.md` with the same facts.

## Private repos

On the server, create a deploy key: `ssh-keygen -t ed25519 -f ~/.ssh/deploy_shop -N "" -C deploy-shop`. Show the user the **public** key (`cat ~/.ssh/deploy_shop.pub`) and ask them to add it under the GitHub repo's Settings > Deploy keys (read-only). Add a host entry on the server:
```
Host github-shop
    HostName github.com
    User git
    IdentityFile ~/.ssh/deploy_shop
    IdentitiesOnly yes
```
Then clone with `git clone git@github-shop:owner/shop.git`.

## Redeploying an existing app

Back up first (`on-server/backup.sh db mysql shop`), then: `git pull`, `npm install`, `npm run build`, `pm2 restart shop --update-env`, and check the logs. If the new version is broken, `git checkout <previous commit>` and rebuild.
