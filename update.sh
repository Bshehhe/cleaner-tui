#!/usr/bin/env bash
set -euo pipefail

REPO="https://github.com/Bshehhe/cleaner-tui.git"
DIR="${HOME}/cleaner-tui-github"

if ! command -v git >/dev/null 2>&1; then
    echo "Помилка: Git не встановлений."
    exit 1
fi

if [[ -d "$DIR/.git" ]]; then
    cd "$DIR"
    echo "Отримую оновлення..."
    git pull --ff-only
elif [[ ! -e "$DIR" ]]; then
    echo "Завантажую Cleaner TUI..."
    git clone "$REPO" "$DIR"
    cd "$DIR"
else
    echo "Помилка: $DIR існує, але це не Git-репозиторій."
    exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "Помилка: Python 3 не встановлений."
    exit 1
fi

if [[ ! -d .venv ]]; then
    python3 -m venv .venv
fi

.venv/bin/python -m pip install -r requirements.txt
echo "Запускаю Cleaner TUI 1.0..."
exec .venv/bin/python main.py
