# Операционный пульт валидации и сверки (SQL Runbook)

Штатный регламент работы с SQL-процедурами проведения транзакций, обработки снимков баланса, привязки чеков и контроля целостности.

---

## 1. Контур проведения транзакций (`audit.staging` -> `public.ledger`)

Порядок публикации проверенных операций из `audit.staging_transactions` в неизменяемый регистр и пересчёта главной книги:

```sql
-- 1. Просмотр очереди неопубликованных операций (кроме POSTED)
SELECT * FROM audit.get_unposted_transactions();

-- 2. Присвоение хронологических кодов (сортировка: operation_date, operation_time, created_at, id)
-- Важно: у всех нумеруемых строк должны быть заполнены operation_date и operation_time
SELECT audit.assign_transaction_codes();

-- 3. Массовое утверждение операций в staging (перевод в статус TRANSACTION / REVIEWED)
SELECT audit.mass_review_transactions();

-- 4. Публикация утверждённых операций (REVIEWED -> POSTED в public.transactions; при сбое -> IMPORT_ERROR)
SELECT * FROM audit.post_reviewed_transactions();

-- 5. Пересчёт накопительных балансов счетов и системы в public.ledger
SELECT public.refresh_ledger();
```

### Откат предварительных кодов (до публикации `POSTED`)
```sql
-- Сбрасывает code в NULL для всех строк staging_transactions, кроме уже проведённых (POSTED)
SELECT audit.rollback_assigned_codes();
```

---

## 2. Обработка снимков баланса (`snapshots`)

Перенос снимков из `processing.mobile_snapshot_pre_staging` (`status = 'pending'`) в неизменяемый регистр `public.acc_balance_snapshot_register`:

```sql
-- Пакетная обработка всех ожидающих снимков (отсортировано по captured_at ASC)
SELECT * FROM processing.process_all_pending_snapshots();

-- Точечная повторная обработка снимка с ручным указанием tr_id (p_override_tr_id)
SELECT * FROM processing.process_snapshot(
    '<snapshot_uuid>'::uuid,
    1042
);
```

### Условия автоматического прохождения (`verified`) и сценарии разбора (`needs_attention`)
Снимок попадает в `public.acc_balance_snapshot_register` только при одновременном выполнении 4 условий:
1. Сумма без копеек (`balance_minor % 100 = 0`, колонка `balance` имеет тип `int4`).
2. Найдена транзакция `tr_id` на или до `snapshot_date + snapshot_time`.
3. `tr_id` совпадает с последней транзакцией счёта в `public.ledger` (`v_ledger_last_tr_id`).
4. Баланс снимка равен расчётному `acc_balance` в `public.ledger`.

При несовпадении функция переводит запись в `status = 'needs_attention'` и возвращает `action_scenario` + 5 ближайших транзакций:
* **Сценарий 1 (Сдвиг по времени / непроведённые операции):** в истории счёта есть транзакция с таким балансом, но в `ledger` уже есть более поздние операции. Решение — провести недостающие операции или передать нужный `tr_id` вторым параметром в `process_snapshot()`.
* **Сценарий 2 (Расхождение суммы на `discrepancy`):** проверить сумму снимка либо внести корректирующую операцию, выполнить `refresh_ledger()` и повторить проверку.

---

## 3. Сверка счетов и акты верификации (`reports`)

```sql
-- 1. Пересчёт витрины состояния счетов (автоматически вызывает log_system_verification())
SELECT public.refresh_account_state_report();

-- 2. Просмотр активных счетов и статусов (verified / outdated / balance_mismatch / no_snapshot)
SELECT * FROM reports.v_active_account_report;

-- 3. Ручной вызов фиксации акта верификации в reports.system_verification_log
-- Записывает строку только если ВСЕ активные счета имеют статус 'verified' (дедупликация по md5-хешу)
SELECT public.log_system_verification();
```

---

## 4. Связывание чеков с транзакциями (`processing.receipts`)

```sql
-- Привязывает несвязанные чеки к public.transactions по точному совпадению amount (> 0) и operation_date
-- Проставляет статус LINKED или NO_TRANSACTION_FOUND
SELECT public.update_receipts_from_transactions();
```
