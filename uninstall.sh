#!/usr/bin/env bash
set -Eeuo pipefail

BASE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleaner-tui"
APP_DIR="$BASE_DIR/app"
APP_LAUNCHER="$HOME/.local/bin/cleaner-tui-launch"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/cleaner-tui.desktop"
LOG_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/cleaner-tui"

if [[ "${1:-}" != "--yes" ]]; then
    printf 'Буде видалено встановлену програму та її ярлик.\n'
    printf 'Журнали в %s залишаться.\n' "$LOG_DIR"
    read -r -p 'Продовжити? [y/N] ' answer
    case "$answer" in
        y|Y|так|ТАК) ;;
        *) echo "Скасовано."; exit 0 ;;
    esac
fi

rm -f -- "$DESKTOP_FILE" "$APP_LAUNCHER"
rm -rf -- "$APP_DIR"
rmdir -- "$BASE_DIR" 2>/dev/null || true
echo "Cleaner TUI видалено. Журнали залишилися."
