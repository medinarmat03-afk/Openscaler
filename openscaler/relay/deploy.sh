#!/usr/bin/env bash
# ============================================================
#  OpenScaler relay - one-shot VPS deployment (Track 3)
#  Tested on Ubuntu 22.04/24.04, Debian 12. Run as root on a
#  $4-6/mo VPS (Hetzner CX22, DigitalOcean, Vultr, etc).
#
#    bash deploy.sh
# ============================================================
set -euo pipefail

APP_USER="openscaler"
APP_DIR="/opt/openscaler-relay"
WS_PORT="${OPENSCALER_PORT:-8765}"
HTTP_PORT="${OPENSCALER_HTTP_PORT:-8080}"

echo "== OpenScaler relay installer =="

# 1) dependencies
apt-get update -qq
apt-get install -y -qq python3 python3-pip python3-venv

# 2) app user + files
id -u "$APP_USER" &>/dev/null || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$APP_DIR"
cp "$(dirname "$0")/server.py" "$APP_DIR/"
cp "$(dirname "$0")/../shared/protocol.py" "$APP_DIR/" 2>/dev/null || true
mkdir -p "$APP_DIR/shared"
cp "$(dirname "$0")/../shared/protocol.py" "$APP_DIR/shared/protocol.py"
touch "$APP_DIR/shared/__init__.py"

python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip websockets

# 3) token
TOKEN_FILE="$APP_DIR/token"
if [ ! -f "$TOKEN_FILE" ]; then
    openssl rand -hex 24 > "$TOKEN_FILE" 2>/dev/null || head -c24 /dev/urandom | xxd -p -c24 > "$TOKEN_FILE"
fi
chmod 600 "$TOKEN_FILE"
chown -R "$APP_USER:$APP_USER" "$APP_DIR"

# 4) systemd unit
cp "$(dirname "$0")/systemd/openscaler-relay.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now openscaler-relay

# 5) firewall (if ufw is active)
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
    ufw allow "${WS_PORT}/tcp" comment "openscaler relay ws"
    ufw allow "${HTTP_PORT}/tcp" comment "openscaler relay http api"
fi

TOKEN="$(cat "$TOKEN_FILE")"
echo ""
echo "== Done =="
echo "  WebSocket : ws://$(hostname -f 2>/dev/null || echo YOUR-VPS-IP):${WS_PORT}"
echo "  HTTP API  : http://$(hostname -f 2>/dev/null || echo YOUR-VPS-IP):${HTTP_PORT}/api/cmd"
echo "  Token     : $TOKEN"
echo ""
echo "PC side:   python main.py --relay ws://YOUR-VPS-IP:${WS_PORT} --channel home --token $TOKEN"
echo "Android:   python client.py --relay ws://YOUR-VPS-IP:${WS_PORT} --channel home --token $TOKEN status"
echo ""
echo "Security: plain ws:// is fine for testing. For real use put Caddy/nginx"
echo "in front for wss:// TLS (see relay/README.md)."
