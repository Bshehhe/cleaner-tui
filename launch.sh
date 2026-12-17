#!/usr/bin/env bash
set -u

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$APP_DIR" || exit 1

if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
    printf 'Cleaner TUI: не знайдено віртуальне середовище. Запусти install.sh повторно.\n' >&2
    exit 1
fi

if [[ -x "$APP_DIR/update.sh" ]]; then
    bash "$APP_DIR/update.sh" || printf 'Перевірка оновлень завершилася помилкою. Запускаю встановлену версію.\n'
fi

exec "$APP_DIR/.venv/bin/python" "$APP_DIR/main.py"
