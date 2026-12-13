# Ledger — Финансовый реестр и вычислительное ядро (VER-004)

Центральный доменный модуль экосистемы **Dmitry Lab Home OS**, обеспечивающий верифицированный финансовый учёт, графовую валидацию операций, сверку снимков балансов и аналитическую отчётность.

> **Источник истины:** PostgreSQL 18.6 (база `ledger`, схема `public`) • **Хронология:** `development.version_updates` (`UVR-001` — `UVR-082+`).

---

## Архитектурные потоки данных

```text
[Источники ввода]                 [Буфер и верификация]             [Ядро и витрины]
─────────────────                 ─────────────────────             ────────────────
LedgerAndroid ──▶ HomeNode ──┐
(SM-J710F)        (port 8090)│
                             ▼
Doc Ingress Hub ──▶ Receipts ──▶ processing.pre_staging ──▶ audit.staging ──▶ public.transactions
(OCR + Gemini)      Processor                                 (REVIEWED)           │
                                                                                   ▼
Reflex PWA ──────────────────────────────────────────────────────────────▶ public.ledger
(/new-transaction, /pre-staging, /snapshots)                                       │
                                                                                   ▼
                                                                      reports.account_state_report
```

---

## Документация модуля (`docs/`)

* **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — гибридное ядро (SQL + Graph), математика балансов (`AccountEffect`), хронологическая ось `code (1..n)`, структура схем БД и сверка снимков (`refresh_account_state_report`).
* **[docs/VALIDATION_AND_GRAPH.md](docs/VALIDATION_AND_GRAPH.md)** — трёхэшелонная валидация `transactions_posting`, каталог жёстких связей (`CNA-056`, `TPE-001..005`), контуры ввода и Тройственный контур бэкапов.
* **[docs/OPERATIONS_RUNBOOK.md](docs/OPERATIONS_RUNBOOK.md)** — операционный пульт SQL-функций для проведения транзакций, обработки снимков, сверки балансов и связывания чеков.
* **[docs/STATUS_MACHINE.md](docs/STATUS_MACHINE.md)** — сквозной жизненный цикл операций и полный справочник конечных автоматов из `dicts.dict_statuses`.

---

## Структура репозитория (`~/Projects/Ledger`)

* **`pwa/`** — веб-приложение на **Reflex** (Dashboard, `/new-transaction`, `/pre-staging`, `/snapshots`, `/active-accounts`, `/medicine`, `/dictionaries`, `/projects/editor`), фоновые воркеры (`src/services/cron/jobs/`) и экспортируемые метрики (`assets/pwa_metrics.json`).
* **`archiving_process/`** — отказоустойчивый контур резервного копирования (дампы БД `ledger`, `household`, `git bundle`, репликация в Google Drive с проверкой квитанции `archive_success.flag`).
* **`core/`** — базовые сервисы предобработки и конфигурации.
* **`aive/`** — модули раннего ИИ-аудита (*AI Validation Engine*) и инструменты ручного разбора инцидентов.
* **`prompts/`** — системные манифесты и регламенты разработки модулей.
* **`docs/`** — актуальная архитектурная спецификация системы.

---

## Технологический стек и регламенты

* **СУБД:** PostgreSQL 18.6 (Ubuntu / WSL), доступ из Python — строго через пул `db_connection` (`get_cursor("cto")` и др.) с секретами в `platform_meta.vault` (`vault.yaml.dpapi`).
* **Бэкенд и UI:** Python 3.14, SQLAlchemy, Reflex PWA, APScheduler + Linux `cron` (телеметрия в `audit.workers_execution_log`).
* **Мобильный контур:** `LedgerAndroid` (Kotlin / Views XML, офлайн) -> `HomeNode` -> `home-node-linux` (`uvicorn`, порт `8090`).
* **Правила разработки:**
  * Жёсткий хардкод UUID статусов и справочников запрещён — резолвинг через `dicts.dict_statuses` по `(entity_type, code)`.
  * Записи в `public.transactions` и `public.acc_balance_snapshot_register` неизменяемы; возвраты проводятся инверсией знака (`amount < 0`).
  * Бинарные файлы и чеки не коммитятся в Git (хранятся в `processing.source_file_blobs` и `/Archive`).
