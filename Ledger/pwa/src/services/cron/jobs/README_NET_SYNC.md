# Автоматическая синхронизация сети и IP между Windows и WSL2 (Reflex PWA)

## Зачем это нужно
В Windows 10 подсистема WSL2 работает в режиме `NAT`:
1. При каждом перезапуске WSL меняет свой внутренний IP-адрес (`172.x.x.x`), из-за чего старые правила проброса портов (`netsh portproxy`) перестают работать.
2. При переключении сетей на хосте (например, раздача Wi-Fi с телефона) меняется внешний IP Windows (`192.168.x.x`), а Брандмауэр Windows может блокировать входящие соединения на порты `3000` и `8000` для нового сетевого профиля (`Public`).
3. Фронтенд Reflex компилирует адрес бэкенда (`api_url`) из `rxconfig.py`, поэтому при смене IP Windows требуется обновить конфиг и перезапустить сервер.

Поскольку команды настройки сети Windows (`netsh`) требуют прав Администратора, а прямой запуск привилегированных задач из WSL блокируется политикой UAC (`Access is denied`), используется **асинхронная файловая очередь (File-Flag IPC)**.

---

## Архитектура решения

Процесс разделен на два компонента, взаимодействующих через общую директорию (`C:\Users\FUJITSU-U745\scripts` <-> `/mnt/c/Users/FUJITSU-U745/scripts`):

1. **Контроллер внутри WSL (`sync_reflex_ip.sh`)** — запускается по `cron` каждые 10 минут:
   * Проверяет доступность бэкенда (`http://<IP>:8000/ping`) со стороны Windows (чтобы избежать ограничений NAT loopback внутри WSL2).
   * Если бэкенд отвечает `200` или `404` — завершается без изменений.
   * При потере связи: определяет актуальный IPv4 Windows, при необходимости обновляет `api_url` в `rxconfig.py`, записывает текущий внутренний IP WSL (`hostname -I`) в файл-флаг `need_sync.flag` и перезапускает сервер Reflex.
2. **Внешний воркер на стороне Windows (`win_net_sync.ps1`)** — зарегистрирован в Планировщике заданий Windows с наивысшими правами (`RunLevel Highest`, без окна консоли) и запускается каждую минуту:
   * Если файла `need_sync.flag` нет — мгновенно завершается (нагрузка 0%).
   * Если флаг обнаружен — считывает из него IP-адрес WSL, удаляет флаг, сбрасывает и заново прописывает `portproxy` на порты `3000` и `8000`, а также открывает их в Брандмауэре Windows для всех сетевых профилей (`profile=any`).

---

## Расположение файлов

### Внутри WSL (Ubuntu)
* **Скрипт проверки и восстановления:** `/home/fujitsu-u745/Projects/Ledger/pwa/src/services/cron/jobs/sync_reflex_ip.sh`
* **Конфигурация расписания:** `/home/fujitsu-u745/Projects/Ledger/pwa/src/services/cron/jobs/schedule.conf` (`TIME_IP_SYNC="*/10 * * * *"`)
* **Лог работы контроллера:** `/tmp/reflex_ip_sync.log`
* **Лог сервера Reflex:** `/tmp/reflex.log`

### Снаружи WSL (Windows Host)
* **PowerShell-воркер:** `C:\Users\FUJITSU-U745\scripts\win_net_sync.ps1`
* **Файл-очередь (временный):** `C:\Users\FUJITSU-U745\scripts\need_sync.flag`
* **Задача в Планировщике Windows:** `WSL_Reflex_NetSync` (запуск от `FUJITSU-U745`, режим `S4U`, наивысшие права, интервал 1 минута).

---

## Полезные команды

```bash
# Ручной запуск проверки и восстановления из WSL
/bin/bash /home/fujitsu-u745/Projects/Ledger/pwa/src/services/cron/jobs/sync_reflex_ip.sh

# Просмотр лога синхронизации
cat /tmp/reflex_ip_sync.log

# Проверка текущих правил проброса портов в Windows
netsh.exe interface portproxy show all

# Применение изменений в schedule.conf
/bin/bash /home/fujitsu-u745/Projects/Ledger/pwa/src/services/cron/jobs/update_schedule.sh
```

---

## Резервные копии скриптов (на случай восстановления)

### 1. Windows-воркер (`C:\Users\FUJITSU-U745\scripts\win_net_sync.ps1`)
```powershell
\$FlagFile = "C:\Users\FUJITSU-U745\scripts\need_sync.flag"

if (-not (Test-Path \$FlagFile)) {
    exit
}

WslIp = (Get-Content FlagFile -Raw).Trim()
Remove-Item \$FlagFile -Force -ErrorAction SilentlyContinue

if (\(WslIp -notmatch "^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\)") {
    exit
}

netsh interface portproxy reset
netsh interface portproxy add v4tov4 listenport=3000 listenaddress=0.0.0.0 connectport=3000 connectaddress=\$WslIp
netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=\$WslIp

netsh advfirewall firewall delete rule name="Reflex App" 2>\$null
netsh advfirewall firewall add rule name="Reflex App" dir=in action=allow protocol=TCP localport=3000,8000 profile=any
```

### 2. Регистрация задачи в Планировщике Windows (PowerShell от Администратора)
```powershell
\$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-ExecutionPolicy Bypass -WindowStyle Hidden -File `"C:\Users\FUJITSU-U745\scripts\win_net_sync.ps1`""
\$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
Principal = New-ScheduledTaskPrincipal -UserId "env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Highest
Register-ScheduledTask -TaskName "WSL_Reflex_NetSync" -Action \$Action -Trigger Trigger -Principal Principal -Force
```
