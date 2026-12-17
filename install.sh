#!/usr/bin/env bash
set -Eeuo pipefail

REPO="https://github.com/Bshehhe/cleaner-tui.git"
BASE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleaner-tui"
APP_DIR="$BASE_DIR/app"
BIN_DIR="${HOME}/.local/bin"
APP_LAUNCHER="$BIN_DIR/cleaner-tui-launch"
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_FILE="$DESKTOP_DIR/cleaner-tui.desktop"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
ICON_FILE="$ICON_DIR/cleaner-tui.svg"

fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || fail "Git is required."
command -v python3 >/dev/null 2>&1 || fail "Python 3 is required."
python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" || fail "Python 3.10 or newer is required."

if [[ -e "$APP_DIR" && ! -d "$APP_DIR/.git" ]]; then
    fail "$APP_DIR already exists but is not a Git repository. No changes were made."
fi

mkdir -p "$BASE_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR"

if [[ -d "$APP_DIR/.git" ]]; then
    printf 'Existing installation found. Updating it...\n'
    git -C "$APP_DIR" pull --ff-only || fail "could not update the existing checkout."
else
    printf 'Downloading Cleaner TUI...\n'
    git clone "$REPO" "$APP_DIR" || fail "could not clone the repository."
fi

if ! python3 -m venv "$APP_DIR/.venv" 2>/dev/null; then
    fail "could not create the virtual environment. Install your distribution's Python venv package and try again."
fi

"$APP_DIR/.venv/bin/python" -m pip install -r "$APP_DIR/requirements.txt" || fail "could not install dependencies."

cat > "$APP_LAUNCHER" <<'LAUNCHER'
#!/usr/bin/env bash
set -u
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleaner-tui/app"
exec bash "$APP_DIR/launch.sh" "$@"
LAUNCHER
cp "$APP_DIR/assets/cleaner-tui-logo.svg" "$ICON_FILE"
chmod 644 "$ICON_FILE"
chmod 755 "$APP_LAUNCHER"
chmod 755 "$APP_DIR/launch.sh" "$APP_DIR/update.sh" "$APP_DIR/uninstall.sh"

cat > "$DESKTOP_FILE" <<DESKTOP
[Desktop Entry]
Version=1.0
Type=Application
Name=Cleaner TUI
Comment=Scan and clean files
Exec="$APP_LAUNCHER"
Icon=cleaner-tui
Terminal=true
Categories=Utility;System;
StartupNotify=true
DESKTOP
chmod 644 "$DESKTOP_FILE"

printf '\nCleaner TUI has been installed. An application-menu entry has been created.\n'
printf 'Launch: %s\n' "$APP_LAUNCHER"
