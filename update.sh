#!/usr/bin/env bash
set -u

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$APP_DIR" || exit 1

if [[ ! -d .git ]]; then
    echo "Помилка: каталог програми не є Git-репозиторієм."
    exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
    echo "Помилка: віртуальне середовище не знайдено. Запусти install.sh."
    exit 1
fi

if ! git diff --quiet || ! git diff --cached --quiet || [[ -n "$(git ls-files --others --exclude-standard)" ]]; then
    echo "Є локальні зміни. Автоматичне оновлення пропущено, щоб їх не перезаписати."
    exit 0
fi

OLD_HEAD="$(git rev-parse HEAD)" || exit 1
echo "Перевіряю оновлення..."

if ! timeout 12s git -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=5 fetch --quiet origin; then
    echo "Немає зв'язку з GitHub. Запускаю встановлену версію офлайн."
    exit 0
fi

REMOTE_REF="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null || true)"
if [[ -z "$REMOTE_REF" ]]; then
    BRANCH="$(git branch --show-current)"
    REMOTE_REF="origin/$BRANCH"
fi
if ! git show-ref --verify --quiet "refs/remotes/$REMOTE_REF"; then
    echo "Не вдалося визначити віддалену гілку. Лишаю поточну версію."
    exit 0
fi

if [[ "$OLD_HEAD" == "$(git rev-parse "$REMOTE_REF")" ]]; then
    echo "Оновлень немає."
    exit 0
fi

if ! git merge-base --is-ancestor "$OLD_HEAD" "$REMOTE_REF"; then
    echo "Оновлення не є звичайним fast-forward. Поточну версію не змінено."
    exit 0
fi

echo "Знайдено оновлення. Завантажую..."
if ! git merge --ff-only "$REMOTE_REF"; then
    echo "Не вдалося застосувати оновлення. Запускаю попередню версію."
    exit 0
fi

if ! .venv/bin/python -m pip install --timeout 15 --retries 1 -r requirements.txt; then
    echo "Залежності не встановилися. Повертаю попередню версію коду."
    if ! git reset --hard "$OLD_HEAD"; then
        echo "КРИТИЧНО: не вдалося повернути попередній код. Потрібне ручне відновлення."
        exit 1
    fi
    if ! .venv/bin/python -m pip install --timeout 15 --retries 1 -r requirements.txt; then
        echo "Код повернуто, але залежності не вдалося відновити. Запусти install.sh повторно."
        exit 1
    fi
    echo "Попередню версію коду та залежностей відновлено."
    exit 0
fi

echo "Cleaner TUI оновлено."
