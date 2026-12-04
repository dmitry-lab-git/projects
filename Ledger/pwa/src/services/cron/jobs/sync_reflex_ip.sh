#!/bin/bash

PROJECT_DIR="/home/fujitsu-u745/Projects/Ledger/pwa"
RXCONFIG="$PROJECT_DIR/rxconfig.py"
LOG_FILE="/tmp/reflex_ip_sync.log"
FLAG_FILE="/mnt/c/Users/FUJITSU-U745/scripts/need_sync.flag"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

# 1. Достаем текущий api_url из rxconfig.py
CONFIG_URL=$(grep -oP 'api_url\s*=\s*["\x27]\Khttp://[0-9.]+:8000' "$RXCONFIG")
OLD_IP=$(echo "$CONFIG_URL" | grep -oP '[0-9.]+(?=:8000)')

# 2. Проверяем доступность бэкенда со стороны Windows (чтобы обойти ограничение NAT loopback в WSL)
WIN_CHECK=$(powershell.exe -NoProfile -Command "try { (Invoke-WebRequest -Uri '${CONFIG_URL}/ping' -UseBasicParsing -TimeoutSec 2).StatusCode } catch { if (\$_.Exception.Response) { [int]\$_.Exception.Response.StatusCode } else { 0 } }" 2>/dev/null | tr -d '\r\n ')

if [[ "$WIN_CHECK" =~ ^(200|404)$ ]]; then
    log "OK: Бэкенд доступен из Windows по ${CONFIG_URL} (код: ${WIN_CHECK})."
    exit 0
fi

log "СБОЙ: Связь с ${CONFIG_URL} потеряна (код: ${WIN_CHECK}). Инициируем восстановление..."

# 3. Узнаем актуальный IP Windows
CURRENT_IP=$(powershell.exe -NoProfile -Command "(Get-NetIPConfiguration | Where-Object { \$_.IPv4DefaultGateway -ne \$null -and \$_.NetAdapter.Status -eq 'Up' } | Select-Object -First 1).IPv4Address.IPAddress" 2>/dev/null | tr -d '\r\n ')

if [[ ! "$CURRENT_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    log "ОШИБКА: Не удалось получить IP Windows."
    exit 1
fi

log "Текущий IP Windows: $CURRENT_IP (в rxconfig.py: $OLD_IP)"

# 4. Если IP изменился — обновляем rxconfig.py
IP_CHANGED=0
if [ "$CURRENT_IP" != "$OLD_IP" ]; then
    log "Обновляем IP в rxconfig.py: $OLD_IP -> $CURRENT_IP"
    sed -i "s|http://${OLD_IP}:8000|http://${CURRENT_IP}:8000|g" "$RXCONFIG"
    IP_CHANGED=1
fi

# 5. Кладем актуальный IP самого WSL в файл-флаг для Windows-воркера
WSL_IP=$(hostname -I | awk '{print $1}')
echo "$WSL_IP" > "$FLAG_FILE"
log "Заявка с WSL IP ($WSL_IP) помещена в очередь ($FLAG_FILE). Ожидаем обработку (до 1 мин)..."

# 6. Перезапускаем Reflex, если IP менялся или процесс не запущен
if [ "$IP_CHANGED" -eq 1 ] || ! pgrep -f "reflex run" > /dev/null; then
    log "Перезапуск сервера Reflex..."
    pkill -f "reflex run" || true
    sleep 2
    cd "$PROJECT_DIR" && nohup .venv/bin/reflex run > /tmp/reflex.log 2>&1 &
fi
