#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  ElytestTMS — Smart Startup Script
#  Run this on your Ubuntu machine to start the TMS server
#  Usage: bash start.sh [lan|ngrok|docker]
# ═══════════════════════════════════════════════════════════════

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

MODE="${1:-lan}"
PORT="${PORT:-5000}"

# ── Colors ──────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; WHITE='\033[1;37m'; NC='\033[0m'

print_banner() {
  echo ""
  echo -e "${YELLOW}╔══════════════════════════════════════════════╗${NC}"
  echo -e "${YELLOW}║        ELYTEST TMS — Elytone Electronics     ║${NC}"
  echo -e "${YELLOW}╚══════════════════════════════════════════════╝${NC}"
  echo ""
}

get_ip() {
  hostname -I | awk '{print $1}'
}

check_python() {
  if ! command -v python3 &>/dev/null; then
    echo -e "${RED}✗ Python3 not found. Install with: sudo apt install python3${NC}"
    exit 1
  fi
}

setup_venv() {
  if [ ! -d "venv" ]; then
    echo -e "${CYAN}→ Creating virtual environment...${NC}"
    python3 -m venv venv
  fi
  source venv/bin/activate
  pip install -q -r requirements.txt
}

# ═══════════════════════════════════════════════════════════════
# MODE 1: LAN — accessible to anyone on same WiFi/network
# ═══════════════════════════════════════════════════════════════
start_lan() {
  print_banner
  check_python
  setup_venv

  IP=$(get_ip)

  echo -e "${GREEN}✓ Starting in LAN mode...${NC}"
  echo ""
  echo -e "${WHITE}  Team access URL:${NC}"
  echo -e "${YELLOW}  http://${IP}:${PORT}${NC}"
  echo ""
  echo -e "${CYAN}  Share this URL with your team.${NC}"
  echo -e "${CYAN}  Everyone must be on the same office WiFi/LAN.${NC}"
  echo ""
  echo -e "  Press ${RED}Ctrl+C${NC} to stop the server."
  echo ""

  # Open firewall port (if ufw is active)
  if command -v ufw &>/dev/null && sudo ufw status 2>/dev/null | grep -q "Status: active"; then
    sudo ufw allow ${PORT}/tcp &>/dev/null && echo -e "${GREEN}  ✓ Firewall: port ${PORT} opened${NC}"
  fi

  export TMS_HOST=0.0.0.0
  export TMS_PORT=$PORT

  python3 app.py
}

# ═══════════════════════════════════════════════════════════════
# MODE 2: ngrok — public URL, works from anywhere (internet)
# ═══════════════════════════════════════════════════════════════
start_ngrok() {
  print_banner
  check_python

  # Check ngrok installed
  if ! command -v ngrok &>/dev/null; then
    echo -e "${YELLOW}ngrok not found. Installing...${NC}"
    curl -sSL https://ngrok-agent.s3.amazonaws.com/ngrok.asc \
      | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null
    echo "deb https://ngrok-agent.s3.amazonaws.com buster main" \
      | sudo tee /etc/apt/sources.list.d/ngrok.list
    sudo apt-get update -q && sudo apt-get install ngrok -y -q
    echo ""
    echo -e "${YELLOW}ACTION REQUIRED:${NC}"
    echo -e "  1. Sign up free at ${CYAN}https://ngrok.com${NC}"
    echo -e "  2. Get your authtoken from ${CYAN}https://dashboard.ngrok.com/auth${NC}"
    echo -e "  3. Run: ${WHITE}ngrok config add-authtoken YOUR_TOKEN${NC}"
    echo -e "  4. Run this script again: ${WHITE}bash start.sh ngrok${NC}"
    exit 0
  fi

  setup_venv

  echo -e "${GREEN}✓ Starting server + ngrok tunnel...${NC}"
  echo ""

  # Start TMS in background
  export TMS_HOST=0.0.0.0
  export TMS_PORT=$PORT
  python3 app.py &
  TMS_PID=$!
  sleep 3

  # Start ngrok tunnel
  ngrok http $PORT &
  NGROK_PID=$!
  sleep 2

  # Get public URL from ngrok API
  NGROK_URL=$(curl -s http://localhost:4040/api/tunnels | python3 -c "
import sys,json
try:
  d=json.load(sys.stdin)
  t=d['tunnels']
  https=[x['public_url'] for x in t if x['public_url'].startswith('https')]
  print(https[0] if https else t[0]['public_url'])
except: print('Check http://localhost:4040')
" 2>/dev/null)

  echo -e "${WHITE}  Public URL (share with ANYONE):${NC}"
  echo -e "${YELLOW}  ${NGROK_URL}${NC}"
  echo ""
  echo -e "${CYAN}  This URL works from anywhere — office, home, mobile.${NC}"
  echo -e "${CYAN}  URL changes each restart (upgrade ngrok for fixed URL).${NC}"
  echo ""
  echo -e "  Press ${RED}Ctrl+C${NC} to stop everything."

  # Cleanup on exit
  trap "kill $TMS_PID $NGROK_PID 2>/dev/null; echo 'Stopped.'" EXIT
  wait
}

# ═══════════════════════════════════════════════════════════════
# MODE 3: Docker — containerised, easy to move anywhere
# ═══════════════════════════════════════════════════════════════
start_docker() {
  print_banner

  if ! command -v docker &>/dev/null; then
    echo -e "${YELLOW}Docker not found. Installing...${NC}"
    curl -fsSL https://get.docker.com | bash
    sudo usermod -aG docker $USER
    echo -e "${GREEN}✓ Docker installed.${NC}"
    echo -e "${YELLOW}  You need to log out and back in for group to apply.${NC}"
    echo -e "  Then run: ${WHITE}bash start.sh docker${NC}"
    exit 0
  fi

  if ! command -v docker-compose &>/dev/null && ! docker compose version &>/dev/null 2>&1; then
    sudo apt-get install -y docker-compose-plugin &>/dev/null
  fi

  IP=$(get_ip)

  echo -e "${GREEN}✓ Building and starting with Docker...${NC}"

  # Use 'docker compose' (v2) or 'docker-compose' (v1)
  if docker compose version &>/dev/null 2>&1; then
    COMPOSE="docker compose"
  else
    COMPOSE="docker-compose"
  fi

  $COMPOSE up --build -d

  echo ""
  echo -e "${GREEN}✓ ElytestTMS is running!${NC}"
  echo ""
  echo -e "${WHITE}  Team access URL:${NC}"
  echo -e "${YELLOW}  http://${IP}:${PORT}${NC}"
  echo ""
  echo -e "  ${GREEN}Useful Docker commands:${NC}"
  echo -e "  ${WHITE}$COMPOSE logs -f${NC}          — view live logs"
  echo -e "  ${WHITE}$COMPOSE restart${NC}           — restart server"
  echo -e "  ${WHITE}$COMPOSE down${NC}              — stop server"
  echo -e "  ${WHITE}$COMPOSE up -d${NC}             — start again"
  echo ""
  echo -e "  ${CYAN}Database is stored in a Docker volume — persists forever.${NC}"
  echo -e "  ${CYAN}To backup: docker cp elyte-tms:/data/elyte_tms.db ./backup.db${NC}"
}

# ═══════════════════════════════════════════════════════════════
# HELP
# ═══════════════════════════════════════════════════════════════
show_help() {
  print_banner
  echo -e "  ${WHITE}Usage:${NC} bash start.sh [MODE]"
  echo ""
  echo -e "  ${YELLOW}Modes:${NC}"
  echo -e "  ${WHITE}lan${NC}     → LAN only (same office network) — default"
  echo -e "  ${WHITE}ngrok${NC}   → Public URL (works from anywhere, free)"
  echo -e "  ${WHITE}docker${NC}  → Docker container (recommended for servers)"
  echo ""
  echo -e "  ${YELLOW}Examples:${NC}"
  echo -e "  ${WHITE}bash start.sh${NC}           → start in LAN mode"
  echo -e "  ${WHITE}bash start.sh ngrok${NC}     → start with ngrok tunnel"
  echo -e "  ${WHITE}bash start.sh docker${NC}    → start with Docker"
  echo ""
  echo -e "  ${YELLOW}Set custom port:${NC}"
  echo -e "  ${WHITE}PORT=8080 bash start.sh lan${NC}"
}

# ── Main ────────────────────────────────────────────────────────
case "$MODE" in
  lan)    start_lan    ;;
  ngrok)  start_ngrok  ;;
  docker) start_docker ;;
  help|--help|-h) show_help ;;
  *)
    echo -e "${RED}Unknown mode: $MODE${NC}"
    show_help
    exit 1
    ;;
esac
