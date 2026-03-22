# ElytestTMS — Office Server Deployment Guide

## Architecture
```
Office LAN
├── Ubuntu VM Server
│     ├── ElytestTMS  → http://server-ip:5000  (auto-starts on boot)
│     └── Ollama LLM  → localhost:11434         (free local AI)
│
└── Team members access via browser
      http://server-ip:5000
```

## One-time server setup

### Step 1 — Copy files to server
From your laptop:
```bash
scp ~/Downloads/elyte_tms.zip user@server-ip:~/
ssh user@server-ip
unzip elyte_tms.zip
```

### Step 2 — Run deployment script
```bash
cd ~/elyte_tms
bash deploy-office.sh
```

This installs everything and starts both services automatically.

### Step 3 — Share with team
Tell everyone: **http://server-ip:5000**

---

## Daily operations

### Check everything is running
```bash
sudo systemctl status elytest-tms
ollama list
```

### View live logs
```bash
sudo journalctl -u elytest-tms -f
```

### Restart after update
```bash
cd ~/elyte_tms
git pull  # or copy new files
sudo systemctl restart elytest-tms
```

### Update the app (copy new zip)
```bash
# From your laptop
scp ~/Downloads/elyte_tms.zip user@server-ip:~/

# On server
cd ~
unzip -o elyte_tms.zip
sudo systemctl restart elytest-tms
```

---

## AI model options

| Model | RAM needed | Quality | Command |
|---|---|---|---|
| llama3.2 (default) | 4GB | Good | `ollama pull llama3.2` |
| llama3.1:8b | 8GB | Better | `ollama pull llama3.1:8b` |
| mistral:7b | 8GB | Good for code | `ollama pull mistral:7b` |
| llama3.1:70b | 40GB | Excellent | `ollama pull llama3.1:70b` |

Change model in service:
```bash
sudo systemctl edit elytest-tms
# Add: Environment=OLLAMA_MODEL=llama3.1:8b
sudo systemctl restart elytest-tms
```

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| OLLAMA_URL | http://localhost:11434 | Ollama server address |
| OLLAMA_MODEL | llama3.2 | Model to use |
| TMS_PORT | 5000 | Port for ElytestTMS |
| TMS_DB | elyte_tms.db | Database file path |

---

## Backup the database
```bash
# Run daily (add to crontab)
cp ~/elyte_tms/elyte_tms.db ~/backups/elyte_tms_$(date +%Y%m%d).db
```

Add to crontab:
```bash
crontab -e
# Add this line:
0 18 * * * cp ~/elyte_tms/elyte_tms.db ~/backups/elytest_$(date +\%Y\%m\%d).db
```

---

## Access from outside office (optional)
If you need access from home, set up a simple reverse proxy:
```bash
sudo apt install nginx
# Configure nginx to proxy port 80 → 5000
# Add password protection with htpasswd
```
Or use Tailscale (free VPN): https://tailscale.com
