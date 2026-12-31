#!/bin/sh
# Install the GNOME tray indicator for OpenDesign as a per-user helper (no sudo).
set -eu

APP_KEY="opendesign"
APP_NAME="OpenDesign"
SCRIPT_SRC="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/od-tray-indicator.py"
BIN_DIR="${HOME}/.local/bin"
AUTOSTART_DIR="${HOME}/.config/autostart"
TARGET="${BIN_DIR}/od-tray-indicator.py"
DESKTOP="${AUTOSTART_DIR}/od-tray-${APP_KEY}.desktop"

mkdir -p "$BIN_DIR" "$AUTOSTART_DIR"
install -m 755 "$SCRIPT_SRC" "$TARGET"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=${APP_NAME} Tray Indicator
Comment=GNOME tray indicator for the ${APP_NAME} Flatpak
Exec=/usr/bin/python3 ${TARGET} ${APP_KEY}
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
EOF

# Restart a running indicator so it picks up the freshly installed script.
pkill -f "${TARGET} ${APP_KEY}" 2>/dev/null || true
nohup /usr/bin/python3 "$TARGET" "$APP_KEY" >/dev/null 2>&1 &

echo "Installed:  ${TARGET}"
echo "Autostart:  ${DESKTOP}"
echo "Tray indicator started for ${APP_NAME} (visible in the GNOME top bar while the app runs)."
