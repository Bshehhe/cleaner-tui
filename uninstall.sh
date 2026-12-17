#!/usr/bin/env bash
set -Eeuo pipefail

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}"
CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"

APP_BASE="$DATA_HOME/cleaner-tui"
APP_DIR="$APP_BASE/app"
APP_LAUNCHER="$HOME/.local/bin/cleaner-tui-launch"
MENU_ENTRY="$DATA_HOME/applications/cleaner-tui.desktop"
ICON_FILE="$DATA_HOME/icons/hicolor/scalable/apps/cleaner-tui.svg"
CONFIG_DIR="$CONFIG_HOME/cleaner-tui"
STATE_DIR="$STATE_HOME/cleaner-tui"
CACHE_DIR="$CACHE_HOME/cleaner-tui"

fail() {
    printf 'Error: %s\n' "$*" >&2
    exit 1
}

# Refuse obviously unsafe targets before any recursive removal.
for target in "$APP_BASE" "$APP_DIR" "$CONFIG_DIR" "$STATE_DIR" "$CACHE_DIR"; do
    [[ -n "$target" && "$target" != "/" && "$target" != "$HOME" ]] ||
        fail "Refusing unsafe removal path: '$target'"
done

DESKTOP_DIR=""
if command -v xdg-user-dir >/dev/null 2>&1; then
    DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
fi
[[ -n "$DESKTOP_DIR" ]] || DESKTOP_DIR="$HOME/Desktop"
DESKTOP_SHORTCUT="$DESKTOP_DIR/cleaner-tui.desktop"

if [[ "${1:-}" != "--yes" ]]; then
    printf 'This will completely remove the installed Cleaner TUI application:\n'
    printf ' - application files and its virtual environment\n'
    printf ' - application-menu entry and desktop shortcut\n'
    printf ' - launcher command and application icon\n'
    printf ' - Cleaner TUI settings, cache and logs\n'
    printf '\nYour separate source-code checkout (for example ~/cleaner-tui-new) will NOT be removed.\n'
    read -r -p 'Permanently remove Cleaner TUI and its data? [y/N] ' answer
    case "$answer" in
        y|Y|yes|YES) ;;
        *) echo "Cancelled."; exit 0 ;;
    esac
fi

# Remove only exact Cleaner TUI-owned paths created by the installer.
rm -f -- "$MENU_ENTRY" "$DESKTOP_SHORTCUT" "$APP_LAUNCHER" "$ICON_FILE"
rm -rf -- "$APP_BASE" "$CONFIG_DIR" "$STATE_DIR" "$CACHE_DIR"

# Refresh the hicolor icon cache when the tool and theme index exist.
ICON_THEME_DIR="$DATA_HOME/icons/hicolor"
if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -f "$ICON_THEME_DIR/index.theme" ]]; then
    gtk-update-icon-cache -f -t "$ICON_THEME_DIR" >/dev/null 2>&1 || true
fi

printf 'Cleaner TUI has been completely removed from this user account.\n'
printf 'The separate source-code checkout, if any, was left untouched.\n'
