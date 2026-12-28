#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-/usr/bin/python3}"
USER_SYSTEMD_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
APPLICATIONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
BIN_DIR="${HOME}/.local/bin"
INSTALL_DIR="${HOME}/.local/lib/word-site-guard-kali"

if [[ ! -x "$PYTHON" ]]; then
  echo "Python 3 was not found at $PYTHON." >&2
  exit 1
fi

"$PYTHON" -c 'import tkinter' >/dev/null 2>&1 || {
  echo "Tkinter is missing. Install it with: sudo apt install python3-tk" >&2
  exit 1
}

if ! command -v systemctl >/dev/null 2>&1 || ! systemctl --user show-environment >/dev/null 2>&1; then
  echo "A systemd user session is required. Run this from your Kali desktop session." >&2
  exit 1
fi

mkdir -p "$USER_SYSTEMD_DIR" "$APPLICATIONS_DIR" "$BIN_DIR" "$INSTALL_DIR"
rm -f "$APPLICATIONS_DIR/word-site-guard-browser.desktop"
rm -f "$AUTOSTART_DIR/word-site-guard-browser.desktop"
mkdir -p "$HOME/.local/share/word-site-guard-kali"
chmod 700 "$HOME/.local/share/word-site-guard-kali"
install -m 644 \
  "$BASE_DIR/guard_core.py" \
  "$BASE_DIR/guard_service.py" \
  "$BASE_DIR/main.py" \
  "$INSTALL_DIR/"

cat >"$USER_SYSTEMD_DIR/word-site-guard.service" <<EOF
[Unit]
Description=Word and Site Guard local browser service
After=default.target

[Service]
Type=simple
ExecStart=$PYTHON $INSTALL_DIR/guard_service.py
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=default.target
EOF

cat >"$BIN_DIR/word-site-guard" <<EOF
#!/usr/bin/env bash
exec "$PYTHON" "$INSTALL_DIR/main.py" "\$@"
EOF
chmod 755 "$BIN_DIR/word-site-guard"

rm -f "$BIN_DIR/word-site-guard-browser"

cat >"$APPLICATIONS_DIR/word-site-guard.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Word and Site Guard
Comment=Manage blocked words and timed removal requests
Exec=$BIN_DIR/word-site-guard
Terminal=false
Categories=Utility;Security;
EOF

systemctl --user daemon-reload
systemctl --user enable word-site-guard.service
systemctl --user restart word-site-guard.service

echo "Word and Site Guard is installed for this Linux user."
echo "The local service starts at login; the regular Brave extension is set up on demand."
echo "Use the single 'Word and Site Guard' application menu item."
echo "Open the app and click 'Set up normal Brave' for one-time extension setup."
echo "No sudo/root privileges were used."
