#!/usr/bin/env bash
set -Eeuo pipefail

BASE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleaner-tui"
APP_DIR="$BASE_DIR/app"
APP_LAUNCHER="$HOME/.local/bin/cleaner-tui-launch"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/cleaner-tui.desktop"
ICON_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/cleaner-tui.svg"
LOG_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/cleaner-tui"

if [[ "${1:-}" != "--yes" ]]; then
    printf 'The installed application and its launcher will be removed.\n'
    printf 'Logs in %s will be kept.\n' "$LOG_DIR"
    read -r -p 'Continue? [y/N] ' answer
    case "$answer" in
        y|Y|yes|YES) ;;
        *) echo "Cancelled."; exit 0 ;;
    esac
fi

rm -f -- "$DESKTOP_FILE" "$APP_LAUNCHER" "$ICON_FILE"
rm -rf -- "$APP_DIR"
rmdir -- "$BASE_DIR" 2>/dev/null || true
echo "Cleaner TUI has been uninstalled. Logs have been kept."
