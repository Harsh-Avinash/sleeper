#!/bin/sh
# setup_ssh.sh — one-time SSH setup helper
# Run this ON THE PHONE (via terminal app or serial console)

set -e

echo "==> Installing and enabling SSH..."
apk add --no-cache openssh
rc-update add sshd default
rc-service sshd start

echo "==> Allowing root login for hardware access..."
if ! grep -q "PermitRootLogin yes" /etc/ssh/sshd_config; then
  echo "PermitRootLogin yes" >> /etc/ssh/sshd_config
fi
rc-service sshd restart

echo "==> Setting up LED udev rule (allows non-root Glyph access)..."
cat > /etc/udev/rules.d/99-glyph-leds.rules << 'EOF'
SUBSYSTEM=="leds", ACTION=="add", RUN+="/bin/chmod a+w /sys/class/leds/%k/brightness"
EOF
udevadm control --reload-rules
udevadm trigger

echo ""
echo "==> Done. From your laptop:"
echo "    ssh user@$(ip route get 1 | awk '{print $7; exit}' 2>/dev/null || echo '172.16.42.1')"
echo ""
echo "    To set up SSH keys (recommended):"
echo "    ssh-keygen -t ed25519 -f ~/.ssh/nothing_phone"
echo "    ssh-copy-id -i ~/.ssh/nothing_phone.pub user@172.16.42.1"
