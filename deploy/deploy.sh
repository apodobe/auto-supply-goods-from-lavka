#!/usr/bin/env bash
# Deploy lavka-autopilot to VPS. Usage: ./deploy/deploy.sh [user@host]
set -euo pipefail

VPS="${1:-${LAVKA_DEPLOY_HOST:-user@your-vps}}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REMOTE_DIR="/opt/lavka-autopilot"

echo "→ rsync $ROOT → $VPS:$REMOTE_DIR"
rsync -az --delete \
  --exclude '.venv' \
  --exclude '.git' \
  --exclude '.pytest_cache' \
  --exclude '__pycache__' \
  --exclude '*.egg-info' \
  --exclude 'config.yaml' \
  --exclude '.env' \
  --exclude '.cursor' \
  --exclude 'AGENTS.md' \
  "$ROOT/" "$VPS:$REMOTE_DIR/"

echo "→ install venv + deps on VPS"
ssh "$VPS" bash -s <<'REMOTE'
set -euo pipefail
cd /opt/lavka-autopilot
python3 -m venv .venv
.venv/bin/pip install -q -U pip
.venv/bin/pip install -q -e .
mkdir -p /root/.config/yandex-lavka-mcp
chmod 700 /root/.config/yandex-lavka-mcp
if [[ ! -f config.yaml ]]; then
  cp config.example.yaml config.yaml
  echo "Created config.yaml from example (edit on server)"
fi
if [[ ! -f /root/.config/lavka-autopilot.env ]]; then
  cp deploy/lavka-autopilot.env.example /root/.config/lavka-autopilot.env
  chmod 600 /root/.config/lavka-autopilot.env
  echo "Created /root/.config/lavka-autopilot.env — fill TELEGRAM_*"
fi
install -m 644 deploy/lavka-autopilot.service /etc/systemd/system/
install -m 644 deploy/lavka-autopilot.timer /etc/systemd/system/
systemctl daemon-reload
echo "OK: code installed at /opt/lavka-autopilot"
REMOTE

echo ""
echo "Next on VPS (after you provide secrets):"
echo "  ssh $VPS"
echo "  cd /opt/lavka-autopilot && .venv/bin/python scripts/import_cookies.py --header '...'"
echo "  .venv/bin/python -m src.cli use-address --label 'Дом'"
echo "  .venv/bin/python -m src.cli once --dry-run"
echo "  systemctl enable --now lavka-autopilot.timer"
