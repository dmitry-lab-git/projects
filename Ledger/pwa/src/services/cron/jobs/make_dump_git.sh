#!/bin/bash
set -e

PY="/home/fujitsu-u745/Projects/core/venv/bin/python"
TRACKER="/home/fujitsu-u745/Projects/Ledger/pwa/src/services/cron/jobs/worker_tracker.py"
RUN_ID=$($PY "$TRACKER" start "backup_git" --trigger "SCHEDULED")
on_exit() {
    RC=$?
    if [ $RC -eq 0 ]; then
        $PY "$TRACKER" finish "$RUN_ID" --status "SUCCESS" --code 0
    else
        $PY "$TRACKER" finish "$RUN_ID" --status "FAILED" --code $RC || true
        powershell.exe -Command "(New-Object -ComObject Wscript.Shell).Popup('ОШИБКА резервного копирования Git-репозиториев (код $RC)!', 0, 'Git Backup ERROR', 16)" > /dev/null 2>&1 || true
    fi
}
trap on_exit EXIT

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
[ -f "$SCRIPT_DIR/schedule.conf" ] && source "$SCRIPT_DIR/schedule.conf"

declare -A REPOSITORIES
REPOSITORIES["projects_root"]="/home/fujitsu-u745/Projects"

DATE_FORMAT=$(date +%d%m%y_%a)

for REPO_NAME in "${!REPOSITORIES[@]}"; do
    REPO_PATH="${REPOSITORIES[$REPO_NAME]}"
    echo "Запуск резервного копирования Git-репозитория: ${REPO_NAME}..."
    if [ -d "${REPO_PATH}/.git" ]; then
        BACKUP_PATH="${BACKUP_DIR}/${REPO_NAME}_${DATE_FORMAT}.bundle"
        cd "$REPO_PATH"
        git bundle create "$BACKUP_PATH" --all > /dev/null && echo "Git backup OK: $BACKUP_PATH"
    else
        find "$REPO_PATH" -maxdepth 3 -type d -name ".git" | while read -r gitdir; do
            REPO_DIR=$(dirname "$gitdir")
            NAME=$(basename "$REPO_DIR")
            BACKUP_PATH="${BACKUP_DIR}/${NAME}_${DATE_FORMAT}.bundle"
            cd "$REPO_DIR" && git bundle create "$BACKUP_PATH" --all > /dev/null 2>&1 && echo "OK $BACKUP_PATH"
        done
    fi
done

powershell.exe -Command "(New-Object -ComObject Wscript.Shell).Popup('Резервное копирование Git-репозиториев завершено успешно!', 0, 'Git Backup', 64)" > /dev/null 2>&1 || true
