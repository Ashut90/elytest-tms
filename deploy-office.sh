#!/bin/bash
# ═══════════════════════════════════════════════════════
# ElytestTMS — Office Server Deployment Script
# Run this ONCE on your Ubuntu VM server
# ═══════════════════════════════════════════════════════
set -e

echo "═══ ElytestTMS Office Server Setup ═══"
SERVER_IP=$(hostname -I | awk '{print $1}')
echo "Server IP: $SERVER_IP"

# ── 1. Install system dependencies ──────────────────────
echo ""
echo "[1/5] Installing system dependencies..."
sudo apt update -qq
sudo apt install -y python3-venv python3-pip curl

# ── 2. Setup ElytestTMS ──────────────────────────────────
echo ""
echo "[2/5] Setting up ElytestTMS..."
cd ~/elyte_tms
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt -q
echo "✓ ElytestTMS installed"

# ── 3. Install Ollama ────────────────────────────────────
echo ""
echo "[3/5] Installing Ollama (local AI)..."
if ! command -v ollama &>/dev/null; then
    curl -fsSL https://ollama.ai/install.sh | sh
    echo "✓ Ollama installed"
else
    echo "✓ Ollama already installed"
fi

# ── 4. Pull AI model ─────────────────────────────────────
echo ""
echo "[4/5] Downloading AI model (llama3.2 ~2GB, one-time)..."
ollama pull llama3.2
echo "✓ Model ready"

# ── 5. Create systemd services ───────────────────────────
echo ""
echo "[5/5] Creating system services (auto-start on boot)..."

# ElytestTMS service
sudo tee /etc/systemd/system/elytest-tms.service > /dev/null << SERVICE
[Unit]
Description=ElytestTMS — Elytone Test Management System
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$HOME/elyte_tms
ExecStart=$HOME/elyte_tms/venv/bin/python3 app.py
Restart=always
RestartSec=5
Environment=OLLAMA_MODEL=llama3.2
Environment=OLLAMA_URL=http://localhost:11434

[Install]
WantedBy=multi-user.target
SERVICE

# Ollama service (may already exist from installer)
sudo systemctl daemon-reload
sudo systemctl enable elytest-tms
sudo systemctl start elytest-tms

# Allow port 5000 through firewall if ufw is active
if sudo ufw status | grep -q "active"; then
    sudo ufw allow 5000/tcp
    echo "✓ Firewall: port 5000 opened"
fi

echo ""
echo "═══════════════════════════════════════════════════════"
echo "✓ DEPLOYMENT COMPLETE"
echo ""
echo "ElytestTMS: http://$SERVER_IP:5000"
echo "Share this URL with your team."
echo ""
echo "Commands:"
echo "  sudo systemctl status elytest-tms   # check status"
echo "  sudo systemctl restart elytest-tms  # restart"
echo "  sudo journalctl -u elytest-tms -f   # view logs"
echo ""
echo "To change AI model:"
echo "  ollama pull llama3.1:8b             # better quality"
echo "  sudo systemctl edit elytest-tms     # change OLLAMA_MODEL"
echo "═══════════════════════════════════════════════════════"
