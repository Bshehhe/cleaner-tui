#!/usr/bin/env bash
set -Eeuo pipefail

REPO="https://github.com/Bshehhe/cleaner-tui.git"
BASE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleaner-tui"
APP_DIR="$BASE_DIR/app"
BIN_DIR="${HOME}/.local/bin"
APP_LAUNCHER="$BIN_DIR/cleaner-tui-launch"
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_FILE="$DESKTOP_DIR/cleaner-tui.desktop"

fail() { printf 'Помилка: %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || fail "потрібен Git."
command -v python3 >/dev/null 2>&1 || fail "потрібен Python 3."
python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" || fail "потрібен Python 3.10 або новіший."

if [[ -e "$APP_DIR" && ! -d "$APP_DIR/.git" ]]; then
    fail "$APP_DIR вже існує, але це не Git-репозиторій. Нічого не змінено."
fi

mkdir -p "$BASE_DIR" "$BIN_DIR" "$DESKTOP_DIR"

if [[ -d "$APP_DIR/.git" ]]; then
    printf 'Знайдено попереднє встановлення. Оновлюю його...\n'
    git -C "$APP_DIR" pull --ff-only || fail "не вдалося оновити наявну копію."
else
    printf 'Завантажую Cleaner TUI...\n'
    git clone "$REPO" "$APP_DIR" || fail "не вдалося завантажити репозиторій."
fi

if ! python3 -m venv "$APP_DIR/.venv" 2>/dev/null; then
    fail "не вдалося створити venv. Установи пакет Python venv засобами свого дистрибутива й повтори встановлення."
fi

"$APP_DIR/.venv/bin/python" -m pip install -r "$APP_DIR/requirements.txt" || fail "не вдалося встановити залежності."

cat > "$APP_LAUNCHER" <<'LAUNCHER'
#!/usr/bin/env bash
set -u
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/cleaner-tui/app"
exec bash "$APP_DIR/launch.sh" "$@"
LAUNCHER
chmod 755 "$APP_LAUNCHER"
chmod 755 "$APP_DIR/launch.sh" "$APP_DIR/update.sh" "$APP_DIR/uninstall.sh"

cat > "$DESKTOP_FILE" <<DESKTOP
[Desktop Entry]
Version=1.0
Type=Application
Name=Cleaner TUI
Comment=Пошук та очищення файлів
Exec="$APP_LAUNCHER"
Icon=utilities-terminal
Terminal=true
Categories=Utility;System;
StartupNotify=true
DESKTOP
chmod 644 "$DESKTOP_FILE"

printf '\nCleaner TUI встановлено. Ярлик додано до меню програм.\n'
printf 'Запуск: %s\n' "$APP_LAUNCHER"
