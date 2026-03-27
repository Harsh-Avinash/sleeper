#!/bin/sh
# start.sh — launch SLEEPER on the phone
# Usage:
#   ./start.sh          — kiosk mode (Cage + Firefox, fullscreen)
#   ./start.sh --dev    — dev mode (Flask only, access via browser)

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP="$SCRIPT_DIR/app.py"
URL="http://localhost:5000"

if [ ! -f "$SCRIPT_DIR/config.env" ]; then
  echo "[warn] config.env not found — copy config.env.example and add your API key"
fi

if [ "$1" = "--dev" ]; then
  echo "[sleeper] dev mode — open $URL in your browser"
  exec python3 "$APP"
fi

# Kiosk mode — start Flask backend then launch Cage + Firefox
echo "[sleeper] starting Flask backend..."
python3 "$APP" &
BACKEND_PID=$!

echo "[sleeper] waiting for backend..."
for i in $(seq 1 15); do
  if curl -sf "$URL/api/status" > /dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "[sleeper] launching kiosk..."
cage -- firefox-esr \
  --kiosk \
  --no-first-run \
  --disable-restore-session-state \
  "$URL" &

wait $BACKEND_PID
