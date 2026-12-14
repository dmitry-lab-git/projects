#!/bin/bash
set -e

PY="/home/fujitsu-u745/Projects/core/venv/bin/python"
TRACKER="/home/fujitsu-u745/Projects/Ledger/pwa/src/services/cron/jobs/worker_tracker.py"
RUN_ID=$($PY "$TRACKER" start "backup_ledger" --trigger "SCHEDULED")
on_exit() {
    RC=$?
    if [ $RC -eq 0 ]; then
        $PY "$TRACKER" finish "$RUN_ID" --status "SUCCESS" --code 0
    else
        $PY "$TRACKER" finish "$RUN_ID" --status "FAILED" --code $RC || true
        powershell.exe -Command "(New-Object -ComObject Wscript.Shell).Popup('ОШИБКА резервного копирования БД Ledger (код $RC)!', 0, 'Ledger Backup ERROR', 16)" > /dev/null 2>&1 || true
    fi
}
trap on_exit EXIT

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
[ -f "$SCRIPT_DIR/schedule.conf" ] && source "$SCRIPT_DIR/schedule.conf"

eval "$($PY -c '
import shlex
from db_connection.vault_loader import get_secrets_for_project
s = get_secrets_for_project("cto")
for k in ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD"):
    print(f"export {k}={shlex.quote(str(s[k]))}")
')"

DATE_FORMAT=$(date +%d%m%y_%a)
BACKUP_PATH="${BACKUP_DIR}/${PGDATABASE}_${DATE_FORMAT}.dump"

echo "Запуск резервного копирования базы данных ${PGDATABASE}..."
pg_dump -U "$PGUSER" -h "$PGHOST" -p "$PGPORT" -d "$PGDATABASE" -F c -b -v -f "$BACKUP_PATH"
unset PGPASSWORD

echo "Резервная копия успешно создана: $BACKUP_PATH"
powershell.exe -Command "(New-Object -ComObject Wscript.Shell).Popup('Резервное копирование БД Ledger завершено успешно!', 0, 'Ledger Backup', 64)" > /dev/null 2>&1 || true
