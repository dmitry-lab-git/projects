#!/bin/bash
set -e

LOCK="/tmp/catchup_backups.lock"
exec 9>"$LOCK"
flock -n 9 || exit 0

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
[ -f "$SCRIPT_DIR/schedule.conf" ] && source "$SCRIPT_DIR/schedule.conf"

# Проверяем, есть ли дамп ledger моложе 22 часов
FRESH=$(find "$BACKUP_DIR" -maxdepth 1 -type f -name "ledger_*.dump" -mmin -1320 | head -n 1)
if [ -n "$FRESH" ]; then
    exit 0
fi

# Ждём готовности PostgreSQL (до 30 сек после старта WSL)
for i in $(seq 1 15); do
    pg_isready -h localhost -p 5432 >/dev/null 2>&1 && break
    sleep 2
done

/bin/bash "$SCRIPT_DIR/make_dump.sh"
/bin/bash "$SCRIPT_DIR/make_dump_household.sh"
/bin/bash "$SCRIPT_DIR/make_dump_git.sh"
/bin/bash "$SCRIPT_DIR/archive_untouchable.sh"
/bin/bash "$SCRIPT_DIR/clean_and_rotate.sh"
