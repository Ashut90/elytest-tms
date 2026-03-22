#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  ElytestTMS — One-Command Install
#  Run on ANY Ubuntu machine:
#    curl -fsSL https://... | bash
#  Or locally:
#    bash install.sh
# ═══════════════════════════════════════════════════════════════

set -e

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; WHITE='\033[1;37m'; NC='\033[0m'

INSTALL_DIR="$HOME/elyte_tms"
PORT=5000

echo ""
echo -e "${YELLOW}╔══════════════════════════════════════════════╗${NC}"
echo -e "${YELLOW}║     ELYTEST TMS — INSTALLER                  ║${NC}"
echo -e "${YELLOW}╚══════════════════════════════════════════════╝${NC}"
echo ""

# ── Step 1: System packages ─────────────────────────────────────
echo -e "${CYAN}[1/5] Installing system packages...${NC}"
sudo apt-get update -q
sudo apt-get install -y -q python3 python3-pip python3-venv unzip curl
echo -e "${GREEN}  ✓ Done${NC}"

# ── Step 2: Check for zip file ──────────────────────────────────
echo -e "${CYAN}[2/5] Locating elyte_tms.zip...${NC}"
ZIP_FILE=""
for loc in "$(pwd)/elyte_tms.zip" "$HOME/elyte_tms.zip" "$HOME/Downloads/elyte_tms.zip"; do
  if [ -f "$loc" ]; then
    ZIP_FILE="$loc"
    break
  fi
done

if [ -z "$ZIP_FILE" ]; then
  echo -e "${RED}  ✗ elyte_tms.zip not found.${NC}"
  echo -e "  Place elyte_tms.zip in your home folder and run again."
  exit 1
fi

echo -e "${GREEN}  ✓ Found: $ZIP_FILE${NC}"

# ── Step 3: Unzip ───────────────────────────────────────────────
echo -e "${CYAN}[3/5] Installing to $INSTALL_DIR...${NC}"
mkdir -p "$INSTALL_DIR"
unzip -o "$ZIP_FILE" -d "$HOME" > /dev/null

if [ -d "$HOME/elyte_tms/elyte_tms" ]; then
  mv "$HOME/elyte_tms/elyte_tms"/* "$INSTALL_DIR/" 2>/dev/null || true
fi

echo -e "${GREEN}  ✓ Done${NC}"

# ── Step 4: Python venv + deps ──────────────────────────────────
echo -e "${CYAN}[4/5] Installing Python dependencies...${NC}"
cd "$INSTALL_DIR"
python3 -m venv venv
source venv/bin/activate
pip install -q -r requirements.txt
echo -e "${GREEN}  ✓ Done${NC}"

# ── Step 5: systemd service ─────────────────────────────────────
echo -e "${CYAN}[5/5] Setting up auto-start service...${NC}"
USERNAME=$(whoami)

sudo tee /etc/systemd/system/elyte-tms.service > /dev/null << EOF
[Unit]
Description=ElytestTMS — Elytone Test Management System
After=network.target
StartLimitIntervalSec=0

[Service]
Type=simple
User=${USERNAME}
WorkingDirectory=${INSTALL_DIR}
ExecStart=${INSTALL_DIR}/venv/bin/python3 app.py
Restart=always
RestartSec=5
Environment=TMS_HOST=0.0.0.0
Environment=TMS_PORT=${PORT}
Environment=TMS_DB=${INSTALL_DIR}/elyte_tms.db
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable elyte-tms
sudo systemctl start elyte-tms

# Open firewall
if command -v ufw &>/dev/null; then
  sudo ufw allow ${PORT}/tcp &>/dev/null && true
fi

# ── Done ─────────────────────────────────────────────────────────
IP=$(hostname -I | awk '{print $1}')
echo ""
echo -e "${GREEN}╔══════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║   ✓ ELYTEST TMS IS INSTALLED & RUNNING       ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════════╝${NC}"
echo ""
echo -e "  ${WHITE}Your PC:${NC}  ${YELLOW}http://localhost:${PORT}${NC}"
echo -e "  ${WHITE}Team:${NC}     ${YELLOW}http://${IP}:${PORT}${NC}"
echo ""
echo -e "  ${CYAN}Share the Team URL with your colleagues.${NC}"
echo -e "  ${CYAN}The server starts automatically on boot.${NC}"
echo ""
echo -e "  ${WHITE}Useful commands:${NC}"
echo -e "  sudo systemctl status elyte-tms    — check status"
echo -e "  sudo systemctl restart elyte-tms   — restart"
echo -e "  journalctl -u elyte-tms -f         — view logs"
echo -e "  bash ${INSTALL_DIR}/start.sh ngrok — add public URL"
echo ""
