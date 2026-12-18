# Манифест работы с SQL Task Manager (development — Append-Only)

## 1. Архитектурные принципы и подключение
- Единственный источник правды для задач: PostgreSQL (схема `development`, БД `ledger`, профиль Vault `cto`).
- Строгий Append-Only: операции `UPDATE`, `DELETE`, `TRUNCATE` запрещены правами и триггером `forbid_modify_or_delete()`.
- Доступ к БД строго через `from db_connection import get_cursor` (`get_cursor("cto")`) или модуль `workspace_module.task_tracker`.

## 2. Таблицы, представления и функции
- `development.tasks` — реестр задач (`id`, `title`, `description`, `initial_business_value`, `initial_urgency`, `labels`).
- `development.task_events` — неизменяемый журнал событий (`status_changed`, `priority_updated`, `branch_linked`, `note_added`).
- `development.task_dependencies` — граф блокировок (`task_id`, `blocked_by_id`).
- `development.v_tasks_current` — актуальное состояние всех задач.
- `development.v_next_up` — очередь разблокированных приоритетных задач (`in_progress` сверху, далее по `priority_score`).
- SQL-функции: `development.add_task(title, description, value, urgency, due_date)`, `development.start_task(id, branch, comment)`, `development.done_task(id, comment)`.

## 3. Матрица базовых приоритетов по префиксу
- `BUG` / `TECH`: `9 / 9` или `9 / 8`
- `REFACTOR`: `8 / 7`
- `FEAT`: `6 / 5`
- `TASK`: `5 / 6`
- `CONCEPT`: `3 / 2`
