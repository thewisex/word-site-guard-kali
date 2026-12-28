#!/usr/bin/env bash
set -euo pipefail

USER_SYSTEMD_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
APPLICATIONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/word-site-guard-kali"
INSTALL_DIR="${HOME}/.local/lib/word-site-guard-kali"

if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  systemctl --user disable --now word-site-guard.service || true
  systemctl --user daemon-reload
fi

rm -f \
  "$USER_SYSTEMD_DIR/word-site-guard.service" \
  "$APPLICATIONS_DIR/word-site-guard.desktop" \
  "$APPLICATIONS_DIR/word-site-guard-browser.desktop" \
  "$BIN_DIR/word-site-guard" \
  "$BIN_DIR/word-site-guard-browser"
rm -rf -- "$INSTALL_DIR"

printf '%s\n' "Removed Word and Site Guard launchers and service."
printf '%s\n' "Saved word list and extension files are preserved at:"
printf '  %s\n' "$APP_DIR"
printf '%s\n' "Delete that exact directory yourself only if you also want to erase the list and profile."
