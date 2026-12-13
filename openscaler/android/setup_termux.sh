#!/data/data/com.termux/files/usr/bin/bash
# ============================================================
#  OpenScaler - Track 2 Termux setup (100% free, F-Droid/GitHub)
#  Run inside Termux:
#    bash setup_termux.sh
# ============================================================
set -e

echo "[OpenScaler] Updating Termux packages..."
pkg update -y
pkg install -y python python-numpy python-pillow libjpeg-turbo

echo "[OpenScaler] Installing Python websocket client..."
pip install --upgrade websockets

# optional: Shizuku's rish for privileged phone control (needs Shizuku app running)
if command -v rish >/dev/null 2>&1; then
    echo "[OpenScaler] rish found - Shizuku privileged commands available."
else
    echo "[OpenScaler] rish not found (optional)."
    echo "   1) Install Shizuku from F-Droid or github.com/RikkaApps/Shizuku"
    echo "   2) Start Shizuku (wireless debugging or adb)"
    echo "   3) Copy the 'rish' script into Termux (see android/README.md)"
fi

mkdir -p "$HOME/.openscaler"
cp -n client_config.json "$HOME/.openscaler/config.json" 2>/dev/null || true

echo ""
echo "[OpenScaler] Done. Try:"
echo "   python client.py --direct ws://<PC-IP>:8765 status"
echo "   python client.py --direct ws://<PC-IP>:8765 watch"
echo "   python client.py --relay wss://<relay-host>:8765 --channel home --token SECRET preview shot.jpg"
