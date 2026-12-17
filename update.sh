#!/usr/bin/env bash
set -u

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$APP_DIR" || exit 1

if [[ ! -d .git ]]; then
    echo "Error: application directory is not a Git repository."
    exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
    echo "Error: virtual environment not found. Run install.sh."
    exit 1
fi

if ! git diff --quiet || ! git diff --cached --quiet || [[ -n "$(git ls-files --others --exclude-standard)" ]]; then
    echo "Local changes detected. Skipping automatic update to avoid overwriting them."
    exit 0
fi

OLD_HEAD="$(git rev-parse HEAD)" || exit 1
echo "Checking for updates..."

if ! timeout 12s git -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=5 fetch --quiet origin; then
    echo "GitHub is unreachable. Starting the installed version in offline mode."
    exit 0
fi

REMOTE_REF="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null || true)"
if [[ -z "$REMOTE_REF" ]]; then
    BRANCH="$(git branch --show-current)"
    REMOTE_REF="origin/$BRANCH"
fi
if ! git show-ref --verify --quiet "refs/remotes/$REMOTE_REF"; then
    echo "Could not determine the remote branch. Keeping the current version."
    exit 0
fi

if [[ "$OLD_HEAD" == "$(git rev-parse "$REMOTE_REF")" ]]; then
    echo "No updates available."
    exit 0
fi

if ! git merge-base --is-ancestor "$OLD_HEAD" "$REMOTE_REF"; then
    echo "Update is not a fast-forward. The current version has not been changed."
    exit 0
fi

echo "Update found. Downloading..."
if ! git merge --ff-only "$REMOTE_REF"; then
    echo "Could not apply the update. Starting the previous version."
    exit 0
fi

if ! .venv/bin/python -m pip install --timeout 15 --retries 1 -r requirements.txt; then
    echo "Dependencies could not be installed. Restoring the previous code version."
    if ! git reset --hard "$OLD_HEAD"; then
        echo "CRITICAL: could not restore the previous code. Manual recovery is required."
        exit 1
    fi
    if ! .venv/bin/python -m pip install --timeout 15 --retries 1 -r requirements.txt; then
        echo "Code restored, but dependencies could not be restored. Run install.sh again."
        exit 1
    fi
    echo "Previous code version and dependencies have been restored."
    exit 0
fi

echo "Cleaner TUI has been updated."
