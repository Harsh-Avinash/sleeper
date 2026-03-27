#!/bin/sh
# deploy.sh — push SLEEPER to the Nothing Phone from your laptop
# Run from the project root:  ./deploy.sh
#
# Requires: ssh, rsync  (brew install rsync on macOS if needed)
# Phone must be reachable at PHONE_HOST over USB or WiFi

set -e

PHONE_HOST="${PHONE_HOST:-user@172.16.42.1}"
REMOTE_DIR="/opt/claude-os"

echo "==> Deploying SLEEPER to $PHONE_HOST:$REMOTE_DIR"

# Create remote directory
ssh "$PHONE_HOST" "sudo mkdir -p $REMOTE_DIR && sudo chown \$(whoami) $REMOTE_DIR"

# Sync files (exclude secrets and caches)
rsync -avz --delete \
  --exclude='config.env' \
  --exclude='__pycache__' \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='*.pyc' \
  ./ "$PHONE_HOST:$REMOTE_DIR/"

echo "==> Installing system packages..."
ssh "$PHONE_HOST" "sudo apk add --no-cache python3 py3-pip cage firefox-esr curl || true"

echo "==> Installing Python dependencies..."
ssh "$PHONE_HOST" "pip3 install --break-system-packages -r $REMOTE_DIR/requirements.txt"

echo "==> Making scripts executable..."
ssh "$PHONE_HOST" "chmod +x $REMOTE_DIR/start.sh $REMOTE_DIR/deploy.sh $REMOTE_DIR/setup_ssh.sh 2>/dev/null || true"

echo ""
echo "==> Hardware discovery:"
ssh "$PHONE_HOST" "python3 $REMOTE_DIR/hardware.py discover" || echo "(hardware discovery skipped — update paths manually)"

echo ""
echo "==> Smoke test:"
ssh "$PHONE_HOST" "cd $REMOTE_DIR && timeout 5 python3 -c 'import app; print(\"  app.py OK\")' 2>&1 || true"

echo ""
echo "==> Done."
echo ""
echo "Next steps:"
echo "  1. If LED/IMU paths were printed above, update GLYPH_LEDS and IIO_DEVICE in hardware.py"
echo "  2. Copy config.env.example to $REMOTE_DIR/config.env on the phone and add your API key"
echo "  3. Test: ssh -L 5000:localhost:5000 $PHONE_HOST 'python3 $REMOTE_DIR/app.py'"
echo "     Then open http://localhost:5000 in your browser"
echo "  4. Kiosk mode: ssh $PHONE_HOST '$REMOTE_DIR/start.sh'"
