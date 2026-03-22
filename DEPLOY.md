# Deploying ElytestTMS

---

## Option 1 — Render.com (Recommended — Free, always on)

### Step 1 — Fork the repo
Go to `github.com/YOUR_USERNAME/elyte-tms` → click **Fork**

### Step 2 — Create Render account
Go to **render.com** → Sign up free with GitHub

### Step 3 — Create Web Service
1. Dashboard → **New** → **Web Service**
2. Connect your forked GitHub repo
3. Render auto-detects `render.yaml` — click **Create Web Service**

### Step 4 — Add secrets in Render dashboard
Go to your service → **Environment** tab → add:
```
SECRET_KEY   →  (click Generate)
RENDER       →  true
```

For Jira (optional):
```
JIRA_URL     →  https://yourname.atlassian.net
JIRA_EMAIL   →  your@email.com
JIRA_TOKEN   →  your_token
JIRA_PROJECT →  PIP
```

### Step 5 — Add persistent disk
Go to **Disks** tab → Add Disk:
```
Name:       tms-data
Mount Path: /data
Size:       1 GB
```

Then set environment variable:
```
TMS_DB  →  /data/elyte_tms.db
```

### Step 6 — Deploy
Click **Deploy** — takes 2-3 minutes first time.

Your URL: `https://your-service-name.onrender.com`

### Step 7 — Connect GitHub Actions
1. Go to your Render service → **Settings** → copy the **Deploy Hook URL**
2. Go to GitHub repo → **Settings** → **Secrets** → **Actions** → add:
   - `RENDER_DEPLOY_HOOK_URL` = the deploy hook URL
   - `RENDER_APP_URL` = `https://your-service.onrender.com`

Now every merge to `main` automatically deploys.

---

## Option 2 — Your office LAN

```bash
bash install.sh
```

Runs as a systemd service, starts on boot.
Team accesses: `http://YOUR_IP:5000`

---

## Option 3 — Docker anywhere

```bash
docker compose up --build -d
```

---

## CI/CD Flow (after setup)

```
Developer pushes code
        │
        ▼
GitHub Actions runs tests (ci.yml)
        │
        ├── Tests fail → PR blocked, notification sent
        │
        └── Tests pass ✓
                │
                ▼
        Merge to main
                │
                ▼
        GitHub Actions triggers deploy (deploy.yml)
                │
                ▼
        Render builds new container
                │
                ▼
        Health check passes (/health returns 200)
                │
                ▼
        Live at https://your-app.onrender.com ✓
```

---

## Free tier limits (Render)

| Resource | Free tier | Paid ($7/mo) |
|---|---|---|
| RAM | 512 MB | 512 MB+ |
| CPU | Shared | Shared |
| Sleep after inactivity | Yes (15 min) | No |
| Custom domain | No | Yes |
| Persistent disk | Paid only | Yes |

**Note on free tier sleep:** Render spins down free services after 15 minutes of inactivity.
First request after sleep takes ~30 seconds. For always-on, use the $7/mo starter plan
or use a free uptime monitor (UptimeRobot) to ping `/health` every 10 minutes.

---

## Keeping the free tier always awake

Use [UptimeRobot](https://uptimerobot.com) (free):
1. Sign up at uptimerobot.com
2. Add monitor → HTTP → `https://your-app.onrender.com/health`
3. Interval: every 5 minutes
4. Done — server never sleeps
