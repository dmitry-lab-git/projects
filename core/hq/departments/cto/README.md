# CTO Workspace (`core/hq/departments/cto`)

Рабочее пространство технического департамента с модульной архитектурой, контролем границ доступа, дисковой памятью и интеграцией с SQL-трекером задач (`development`).

## Основные правила и ограничения

- **Лимит объёма:** до 200 строк кода на файл; при росте выполняется декомпозиция на небольшие модули.
- **Границы безопасности:** работа ведётся внутри разрешённых `ROOTS` и `workspace_module/`; служебные артефакты (`.cto_agent/`, `__pycache__/`, временные файлы) не попадают в репозиторий.
- **Защищённые файлы ядра:** прямые несогласованные перезаписи критичных файлов ядра (`agent_runner.py`, `fs_tools.py`, `run_cli.py`, `session_store.py`) нежелательны.
- **Секреты и БД:** доступ к PostgreSQL осуществляется исключительно через `db_connection` (`get_conn` / `get_cursor`) и Vault-профили (`cto` — рабочий контур, `tech_auditor` — строго read-only аудит).
- **Память и контекст:** оперативное окно в автономных циклах удерживается на последних 4 сообщениях (`archive_overflow`), полный архив ходов сохраняется без потерь в `.cto_agent/memory/archive.jsonl`, а тематические конспекты индексируются в `.cto_agent/memory/INDEX.md`.

## Структура каталога и модулей

### Базовый контур запуска и сессий

- `run_cli.py` — точка входа консольного чата и автономного цикла (`--overnight`, `--max-cycles`, `--step-limit`, `--fresh`, `--no-cache`, `--cache-ttl`).
- `workspace_module/chat/session_runner.py` — основной цикл интерактивного чата (`run_chat_loop`), маршрутизация команд и делегирование автономных циклов.
- `workspace_module/chat/overnight_runner.py` — автономный цикл выполнения задач на `N` итераций (`/auto <N> <задача>` или `--overnight`) с анти-шторм паузами и автоостановкой по `[TASK_COMPLETE]`.
- `workspace_module/chat/commands.py` — обработка slash-команд (`/help`, `/auto`, `/tasks`, `/task`, `/start`, `/done`, `/add_task`, `/context`, `/compact`, `/reset`, `/cache`, `/paths`, `/uuid`, `/save`, `/load`, `/exit`).
- `workspace_module/chat/disk_memory.py` — дисковая память без потерь: сброс старых ходов в `archive.jsonl`, автосборка оглавления `INDEX.md` (с встройкой `PROGRESS.md`) и поддержка WSL-поиска (`rg`).
- `workspace_module/chat/history_manager.py` — менеджер диалоговой истории для интерактивного режима с оценкой токенов, сжатием на пороге `15 000` и ручным экспортом.

### Интеграция с SQL и аудит БД

- `workspace_module/task_tracker.py` — обёртка над Append-Only таск-менеджером PostgreSQL (схема `development`, БД `ledger`, профиль `cto`): чтение `v_next_up` / `v_tasks_current`, вызовы `add_task`, `start_task`, `done_task`.
- `workspace_module/task_commands.py` — парсер и форматировщик slash-команд управления задачами (`/tasks`, `/task`, `/start`, `/done`, `/add_task`).
- `workspace_module/db_inspector.py` — безопасный read-only SQL-инспектор под ролью `tech_auditor` (`conn.read_only = True`, белый список `SELECT`/`WITH`, лимит 10с и 6000 символов).

### Жизненный цикл, реестр и контроль качества

- `workspace_module/system_registry.py` — регистрация и учёт модулей рабочего пространства.
- `workspace_module/initializer.py` — инициализация инфраструктуры (`SystemInitializer` / `init_system`).
- `workspace_module/main_gatekeeper.py` — координация проверок состояния, запуска и обслуживания (`MainGatekeeper`).
- `workspace_module/orchestrator.py` — оркестрация запуска циклов и подготовка автономного режима (`Orchestrator`).
- `workspace_module/code_autonomy.py` — проверка синтаксиса через `ast.parse` для `.py` файлов перед записью и безопасное сохранение.
- `workspace_module/fs_wrapper.py` — обёртка над записью файлов с предпроверкой через `Orchestrator`.
- `workspace_module/audit_tool.py` — аудит `.py`-файлов на соблюдение лимита строк (до 200 строк на файл).
- `workspace_module/integrity_check.py` — проверка импортируемости ключевых модулей.
- `workspace_module/emergency_cleanup.py` — очистка `__pycache__` и временных файлов без удаления рабочих скриптов.
- `workspace_module/heartbeat.py` — фиксация сигналов активности инфраструктуры.
- `workspace_module/run_test.py` — смоук-проверка инициализации и оркестратора.

## Дополнительные модули (черновики — в резерве до этапа M6 / REFACTOR-006)

Ниже перечислены заготовки, запланированные к консолидации в рамках задачи `REFACTOR-006`:

1. **`workspace_module/security/path_guard.py` (`PathGuard`)** — валидация путей через `.resolve()` относительно `roots` с блокировкой защищённых файлов ядра.
2. **`workspace_module/io/file_ops.py` (`SafeFileIO`)** — обёртка над `Path` и `PathGuard` для `list_dir`, `read_text` и `write_text`.
3. **`workspace_module/chat/runner.py` (`ChatSession`)** — альтернативный класс сессии чата поверх `SafeFileIO` и `HistoryManager`.
4. **`workspace_module/history_manager.py` (файловый ротатор `log_*.txt`)** — файловый вариант ротации логов, отделённый от диалогового менеджера.
5. **`workspace_module/history_compressor.py` (`HistoryCompressor`)** — заготовка сжатия словарных структур истории в JSON.
