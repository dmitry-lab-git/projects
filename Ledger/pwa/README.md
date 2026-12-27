# ledger-pwa

Веб-интерфейс оператора для системы учёта `ledger` (Python, Reflex `0.9.10.post1`, SQLModel / SQLAlchemy, PostgreSQL).

Источник истины, справочники, балансы и сверка остаются в PostgreSQL (`dicts`, `processing`, `audit`, `public`, `reports`). Приложение работает в широком макете `max_width="1280px"` с центрированием `margin_x="auto"` и вызывает SQL-функции в режиме `SECURITY DEFINER`.

## Разделы и маршруты

- **`/`** (`pwa/ui/pages/index.py`): главное меню хаба и сводные метрики.
- **`/new-transaction`** (`pwa/ui/components/transaction_form.py`): ручной ввод операций в `audit.staging_transactions`, работа с шаблонами и очередь неопубликованных записей.
- **`/pre-staging`** (`pwa/ui/pages/pre_staging.py`): доработка чеков из `processing.pre_staging_transactions`, подсветка пустых полей, сплит на 2 счёта, сохранение `template_id` и мягкое скрытие с обязательной причиной.
- **`/staging-audit`** (`pwa/ui/pages/staging_audit.py`): пульт `Staging -> Ledger` (нумерация, откат, перевод в `REVIEWED`, проведение в `public.transactions`, пересчёт `public.ledger`, привязка чеков с поддержкой сплита).
- **`/snapshots-audit`** (`pwa/ui/pages/snapshots_audit.py`): прогон очереди снимков баланса, разбор `needs_attention` (`4` операции до и `1` после), создание корректировки из строки снимка с подписью ответственного, витрина активных счетов и отметка системной проверки.

## Структура проекта

```text
pwa/
├── pwa/__init__.py
├── pwa/db.py
├── pwa/models/__init__.py
├── pwa/models/base.py
├── pwa/models/dicts.py
├── pwa/models/infrastructure.py
├── pwa/models/medicine.py
├── pwa/models/pre_staging.py
├── pwa/models/projects.py
├── pwa/models/time_tracker.py
├── pwa/models/transactions.py
├── pwa/models.py
├── pwa/pwa.py
├── pwa/state/__init__.py
├── pwa/state/dictionaries.py
├── pwa/state/index_dashboard.py
├── pwa/state/infrastructure.py
├── pwa/state/main_state.py
├── pwa/state/medicine.py
├── pwa/state/medicine_report.py
├── pwa/state/pre_staging.py
├── pwa/state/pre_staging_fields.py
├── pwa/state/pre_staging_repo.py
├── pwa/state/pre_staging_split.py
├── pwa/state/pre_staging_split_state.py
├── pwa/state/projects.py
├── pwa/state/snapshot_correction.py
├── pwa/state/snapshots_audit.py
├── pwa/state/staging_audit.py
├── pwa/state/time_tracker.py
├── pwa/state/transaction_templates.py
├── pwa/ui/__init__.py
├── pwa/ui/components/__init__.py
├── pwa/ui/components/dictionaries_form.py
├── pwa/ui/components/index_metrics_cards.py
├── pwa/ui/components/infrastructure_form.py
├── pwa/ui/components/medicine_form.py
├── pwa/ui/components/pre_staging_split_modal.py
├── pwa/ui/components/pre_staging_wizard.py
├── pwa/ui/components/projects.py
├── pwa/ui/components/report_page.py
├── pwa/ui/components/snapshot_correction_modal.py
├── pwa/ui/components/snapshot_page.py
├── pwa/ui/components/time_tracker.py
├── pwa/ui/components/transaction_form.py
├── pwa/ui/components/transaction_form_fields.py
├── pwa/ui/components/transaction_template_form.py
├── pwa/ui/pages/__init__.py
├── pwa/ui/pages/dictionaries.py
├── pwa/ui/pages/index.py
├── pwa/ui/pages/infrastructure.py
├── pwa/ui/pages/medicine.py
├── pwa/ui/pages/medicine_report.py
├── pwa/ui/pages/pre_staging.py
├── pwa/ui/pages/project_editor.py
├── pwa/ui/pages/projects.py
├── pwa/ui/pages/reports.py
├── pwa/ui/pages/snapshots.py
├── pwa/ui/pages/snapshots_audit.py
├── pwa/ui/pages/staging_audit.py
├── pwa/ui/pages/time_tracker.py
├── pwa/ui/pages/transaction_templates.py
├── rxconfig.py
├── src/services/cron/config.py
├── src/services/cron/jobs/git_service.py
├── src/services/cron/jobs/infra_events_collector.py
├── src/services/cron/jobs/metrics_updater.py
├── src/services/cron/jobs/pwa_workers_inspector.py
├── src/services/cron/jobs/readme_updater.py
├── src/services/cron/jobs/traffic_limit.py
├── src/services/cron/jobs/worker_tracker.py
└── src/services/cron/scheduler.py
```

## Потоки данных и защита истории

- **Приём и доработка**: `processing.mobile_pre_staging` / чеки -> `processing.pre_staging_transactions` -> `audit.staging_transactions` -> `public.transactions` -> `public.ledger`.
- **Мягкое скрытие в `/pre-staging`**: физический `DELETE` не выполняется (сохраняется внешний ключ `processing.mobile_pre_staging.pre_staging_id`); в `raw_notes` дописывается `[АРХИВ: скрыто из очереди | YYYY-MM-DD | <причина>]`.
- **Сверка с проведёнными**: очередь `/pre-staging` отсекает точные совпадения в `audit.staging_transactions` по `(source_extraction_id, amount, account_id, operation_date)`.
- **Привязка чеков**: `public.update_receipts_from_transactions()` сначала ищет совпадение `1-к-1` по `(amount, operation_date)`, затем сплит (`COUNT(*) > 1`) по `(operation_date, operation_time, contragent_to_id)` с `SUM(amount) = r.amount`, записывая массив UUID в `processing.receipts.transaction_id`.
- **Корректировка по снимку**: берётся активный общий шаблон `Корректировка` из `processing.transaction_templates` (`account_id IS NULL`), счёт снимка и сумма `-discrepancy` (`Decimal`); перед записью в `audit.staging_transactions` выбирается ответственный (подпись).

## Запуск и отладка (WSL)

```bash
cd /home/fujitsu-u745/Projects/Ledger/pwa
REFLEX_CHECK_LATEST_VERSION=0 .venv/bin/reflex run
```

При добавлении нового маршрута `@rx.page` или новых полей `rx.State` пересобрать `.web`:

```bash
pkill -f "reflex run" || true
pkill -f "granian" || true
cd /home/fujitsu-u745/Projects/Ledger/pwa && rm -rf .web && REFLEX_CHECK_LATEST_VERSION=0 .venv/bin/reflex run
```

Проверка импортов без запуска сервера:

```bash
PYTHONPATH="/home/fujitsu-u745/Projects/Ledger/pwa" \
  /home/fujitsu-u745/Projects/Ledger/pwa/.venv/bin/python -c "
import pwa.ui.pages.pre_staging
import pwa.ui.pages.staging_audit
import pwa.ui.pages.snapshots_audit
print('PWA_IMPORTS_OK')
"
```

## Окружение

- Папка: `/home/fujitsu-u745/Projects/Ledger/pwa`.
- Конфигурация: `rxconfig.py` (`telemetry_enabled=False`, `.env` из `/home/fujitsu-u745/Projects/secure_folder/pwa/.env`).
- Порты: фронтенд `3000`, бэкенд `8000`.

## Инструкция для LLM

1. Лимит `<= 200` строк на любой `.py` (`README.md` может превышать лимит). Превышение — делить по смыслу.
2. За сообщение — `1` файл или `1` смысловой блок команд; следующий шаг — после `далее`.
3. После правок проверять `wc -l` и импорт изменённых модулей через `.venv/bin/python`.
4. Денежные суммы считать только через `Decimal`, не через `float`.
5. Не выдумывать UUID и не выполнять физический `DELETE` по буферным таблицам с внешними ключами.
6. Для процедур, читающих или пишущих `public.transactions` и `public.ledger` под ролью PWA, использовать `SECURITY DEFINER` с явным `SET search_path`.
7. Длинные листинги файлов выгружать в `/mnt/c/Users/FUJITSU-U745/Downloads/`, не печатать в консоль.

## Диагностика частых сбоев

| Симптом | Причина | Что делать |
| --- | --- | --- |
| `404` или `no dispatch function for substate` | В `.web` осталась старая сборка фронтенда | Остановить сервер, выполнить `rm -rf .web`, запустить `reflex run` и нажать `Ctrl+F5` |
| `Errno 98: Address already in use` на `:3000` | Остался фоновый процесс `reflex` / `granian` | Выполнить `pkill -f "reflex run"` и `pkill -f "granian"`, затем запустить снова |
| `InsufficientPrivilege` (`42501`) в SQL-функции | Функция создана как `SECURITY INVOKER` | От владельца БД задать `ALTER FUNCTION ... SECURITY DEFINER SET search_path = ...` |
| `AttributeError` при вызове метода из миксина | Событие объявлено в базовом миксине | Возвращать событие дочернего `State` в списке (`[State.load_..., rx.toast.success(...)]`) |
| Выгрузка с Android не видна в `/staging-audit` | Телефон ещё не отправил пакет в БД | Проверить свежую дату в `processing.mobile_pre_staging` и запустить синк на устройстве |

## Выгрузка контекста для LLM (WSL)

```bash
OUT="/mnt/c/Users/FUJITSU-U745/Downloads/ledger_pwa_context.txt"
PROJ="/home/fujitsu-u745/Projects/Ledger/pwa/pwa"
{
  find "\$PROJ" -maxdepth 4 -name "*.py" | sort
  find "\$PROJ" -name "*.py" | sort | while read -r f; do
    echo -e "\n--- FILE: \({f#\)PROJ/} ---"
    cat "\$f"
  done
} > "\(OUT" && wc -l "\)OUT"
```
