# Архитектура Ledger (VER-004 — Knowledge Kernel)

## 1. Концепция гибридного ядра
Система разделяет ответственность между реляционным источником истины и графовым слоем правил:
* **SQL (`PostgreSQL 18.6`):** источник истины (*Source of Truth*) — неизменяемые реестры, справочники, снимки балансов, логи аудита и жёсткие ограничения целостности.
* **Граф (`Apache AGE` / `nodes` & `edges`):** слой интеллекта (*Knowledge Layer*) — правила связей между сущностями (`[:REQUIRES]`, `[:FORBIDDEN_IF]`, `[:DESCRIBED_BY]`), проверка допустимости операций до фиксации и живая документация.

---

## 2. Вычислительное ядро и математика балансов

### 2.1. Хронологическая ось
* Единственная ось расчёта — строгий автоинкремент **`code` (`1..n`)** в `public.transactions` (`transaction_id` в `public.ledger`), исключая дату и время операции.
* Записи при попадании в регистр проверяются на отсутствие разрывов и семантическую целостность.

### 2.2. Формулы расчёта (`public.refresh_ledger()`)
* **Баланс счёта на следующем шаге:**
  `acc.balance(i+1) = acc.balance(i) + amount(i) * AccountEffect(TypeID)`
* **Совокупный баланс системы по всем счетам:**
  `system_balance(i) = SUM(acc(k).balance(i))`
* **Инверсия возвратов (`UVR-025`):** возвраты средств отражаются отрицательной суммой (`amount < 0`) при сохранении исходного `type_id` и аналитик (категории/проекта). Брутто-обороты считаются через `ABS(amount)`.

### 2.3. Коэффициенты `AccountEffect(TypeID)` (`dicts.dict_types`)

| Код (`type_code`) | Тип операции | `AccountEffect` | Поведение при отрицательной сумме |
| --- | --- | --- | --- |
| `TPE-001` | Доход | `+1` | Уменьшает баланс (возврат дохода) |
| `TPE-002` | Расход | `-1` | Увеличивает баланс (возврат расхода) |
| `TPE-003` | Ревизия | `0` | Не меняет расчётный баланс |
| `TPE-004` | Перенос | `+1` | Внутренний перенос между счетами |
| `TPE-005` | Корректировка | `-1` | Корректирует остаток в зависимости от знака |

---

## 3. Схемы и ключевые таблицы БД `ledger`

* **`public` (Неизменяемое ядро):**
  * `public.transactions` — эталонный реестр операций (`id`, `code`, `amount`, `operation_date`, `operation_time`, `status_id = POSTED`). Защищён триггером `protect_existing_transactions()` от `UPDATE`/`DELETE`.
  * `public.ledger` — расчётная книга с накопленными остатками (`acc_balance`, `system_balance`, `prev_acc_tr_id`, `prev_acc_tr_balance`, `check_sum`).
  * `public.acc_balance_snapshot_register` — неизменяемый реестр снимков баланса (`code`, `account_id`, `tr_id`, `balance`, `registration_date`). Защищён триггером `prevent_snapshot_modification()`.
  * `public.contragent_precedents` — учёт надёжности и претензионных споров с контрагентами.
* **`processing` (Буферы приёма и AI-обогащения):**
  * `processing.mobile_pre_staging` / `mobile_receipt_staging` / `mobile_snapshot_pre_staging` — сырые батчи от `home-node-linux`.
  * `processing.pre_staging_transactions` — единый буфер предварительных записей до выполнения `NOT NULL` ограничений `staging`.
  * `processing.source_files` / `source_file_blobs` / `receipts` — реестр входящих документов, сжатых JPEG BLOB-копий и распознанных чеков.
  * `processing.transaction_templates` — шаблоны типовых операций с подсчётом частоты (`uses_30d`, `uses_total`).
* **`audit` (Верификация и контроль):**
  * `audit.staging_transactions` — зона проверки перед публикацией в `public.transactions`.
  * `audit.workers_registry` / `workers_execution_log` — реестр и телеметрия фоновых задач (`cron` и `APScheduler`).
* **`dicts` (НСИ):** `accounts`, `dict_categories`, `dict_types`, `entities`, `contragents`, `currencies`, `responsibles`, `dict_statuses`, `source_extractions`.
* **`reports` (Витрины и акты сверки):** `account_state_report`, `system_verification_log`, `v_active_account_report`, `v_receipts_metrics`, `v_workers_health`.

---

## 4. Сверка снимков баланса (`refresh_account_state_report`)

Функция сопоставляет расчётный баланс из `public.ledger` с фактическим остатком из `public.acc_balance_snapshot_register` по координате `code` (`tr_id`):

| Статус (`account_balance_status`) | Условие |
| --- | --- |
| `verified` | Снимок актуален по хронологии (`snapshot_tr_id == acc_last_tr_id`) и баланс сходится |
| `balanace_mismatch` | Снимок актуален по хронологии, но есть расхождение сумм |
| `outdated` | После снимка появились новые транзакции (`snapshot_tr_id < acc_last_tr_id`) |
| `no_snapshot` | По счёту нет ни одного снимка баланса |
| `no_transactions` | По счёту нет транзакций |
