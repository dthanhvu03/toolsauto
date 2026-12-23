#!/bin/bash
#
# start.sh — Start / stop ToolsAuto via ecosystem.config.js (source of truth).
#   scripts/start.sh       — pm2 start ecosystem (or direct fallback)
#   scripts/start.sh stop  — stop all known apps
#
set -e
cd "$(dirname "$0")/.."  # script nằm trong scripts/, chạy từ gốc kho (PLAN-263)
APP_DIR="$(pwd)"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

PM2_APPS=(
    FB_Publisher_1 FB_Publisher_2
    AI_Generator_1 AI_Generator_2
    Maintenance Web_Dashboard 9Router_Gateway
    Threads_AutoReply Threads_NewsWorker Threads_Publisher
    FB_Publisher AI_Generator
)

usage() {
    echo -e "${CYAN}Usage:${NC}"
    echo "  scripts/start.sh         Start via PM2 ecosystem.config.js"
    echo "  scripts/start.sh stop    Stop all ToolsAuto PM2 apps"
    echo "  scripts/start.sh -h      Help"
    echo ""
    echo "Web: http://localhost:8000"
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    usage
    exit 0
fi

if [ "${1:-}" = "stop" ]; then
    echo -e "${YELLOW}Stopping ToolsAuto...${NC}"
    if command -v pm2 &>/dev/null; then
        pm2 delete "${PM2_APPS[@]}" 2>/dev/null || true
        pm2 save 2>/dev/null || true
    fi
    [ -f "scripts/stop.sh" ] && bash scripts/stop.sh || true
    echo -e "${GREEN}Stopped.${NC}"
    exit 0
fi

echo -e "${BLUE}=== ToolsAuto — start ===${NC}"

if [ ! -d "venv" ]; then
    echo -e "${RED}Missing venv. Run: python -m venv venv && ./venv/bin/pip install -r requirements.txt${NC}"
    exit 1
fi

VENV_PYTHON="$APP_DIR/venv/bin/python"
if [ ! -x "$VENV_PYTHON" ]; then
    echo -e "${RED}Missing $VENV_PYTHON${NC}"
    exit 1
fi

source venv/bin/activate
export PYTHONPATH="$APP_DIR/apps:$APP_DIR"

echo -e "${YELLOW}DB schema upgrade...${NC}"
python manage.py db upgrade

if command -v ss &>/dev/null; then
    if ss -tlnp 2>/dev/null | grep -q ':8000 '; then
        echo -e "${YELLOW}Warning: port 8000 in use. Consider scripts/start.sh stop first.${NC}"
    fi
elif command -v lsof &>/dev/null; then
    if lsof -i :8000 &>/dev/null; then
        echo -e "${YELLOW}Warning: port 8000 in use.${NC}"
    fi
fi

echo "Cleaning previous ToolsAuto processes..."
if command -v pm2 &>/dev/null; then
    pm2 delete "${PM2_APPS[@]}" 2>/dev/null || true
fi
pkill -f "python apps/toolsauto/features/facebook/workers/publisher.py" 2>/dev/null || true
pkill -f "python apps/toolsauto/features/viral_intake/workers/ai_generator.py" 2>/dev/null || true
pkill -f "python apps/toolsauto/features/system_panel/workers/maintenance.py" 2>/dev/null || true
pkill -f "python apps/toolsauto/features/threads/workers/" 2>/dev/null || true
pkill -f "python workers/" 2>/dev/null || true
pkill -f "uvicorn toolsauto.main:app" 2>/dev/null || true
pkill -f "manage.py serve" 2>/dev/null || true
pkill -f "9router" 2>/dev/null || true
sleep 1

if command -v pm2 &>/dev/null; then
    echo -e "${YELLOW}Starting via ecosystem.config.js...${NC}"
    pm2 start ecosystem.config.js --update-env
    pm2 save
    echo ""
    echo -e "${GREEN}Started (PM2 + ecosystem.config.js).${NC}"
    echo "  pm2 status | pm2 logs | scripts/start.sh stop"
    echo -e "  ${CYAN}Web: http://localhost:8000${NC}"
    exit 0
fi

echo -e "${YELLOW}PM2 not found — starting background processes...${NC}"
if ! command -v xvfb-run &>/dev/null; then
    echo -e "${YELLOW}Warning: xvfb-run missing; browser workers may open windows.${NC}"
fi

$VENV_PYTHON manage.py serve --no-reload > web.log 2>&1 &
echo $! > .run_web.pid
sleep 2
# PLAN-166: FB publisher / AI_Generator / Threads cũ đã bỏ — đăng bài qua Buffer (Maintenance).
$VENV_PYTHON apps/toolsauto/features/system_panel/workers/maintenance.py > maint_worker.log 2>&1 &
echo $! > .run_maint.pid

if command -v 9router &>/dev/null; then
    9router > 9router.log 2>&1 &
    echo $! > .run_9router.pid
else
    echo -e "${YELLOW}9router not installed — skipped.${NC}"
fi

echo ""
echo -e "${GREEN}Started (background PIDs). Prefer: sudo npm i -g pm2 && scripts/start.sh${NC}"
echo -e "  ${CYAN}Web: http://localhost:8000${NC}"
