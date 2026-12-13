# Статусная модель и жизненный цикл данных

Все серверные статусы нормализованы и хранятся в справочнике **`dicts.dict_statuses`** с уникальным ключом `(entity_type, code)`. Жёсткая привязка к UUID в коде запрещена — поиск выполняется исключительно по паре `(entity_type, code)`.

---

## 1. Сквозной поток финансовой операции

Положительный сценарий прохождения операции от мобильного клиента до главной книги:

```text
[LedgerAndroid]  captured (DRAFT) ──▶ confirmed ──▶ sent
                                                     │
[PostgreSQL]     ┌───────────────────────────────────┘
                 ▼
  processing.pre_staging_transactions   ──▶ status_id: TRANSACTION / IMPORTED
                 │  (если заполнены все поля и есть confirmed_at)
                 ▼
  audit.staging_transactions            ──▶ status_id: TRANSACTION / IMPORTED
                 │  (проверка оператором в PWA)
                 ▼
  audit.staging_transactions            ──▶ status_id: TRANSACTION / REVIEWED
                 │  (валидация графа и публикация)
                 ▼
  public.transactions + public.ledger   ──▶ status_id: TRANSACTION / POSTED
```

### Принцип разграничения этапов:
* `confirmed` в мобильном JSON (`ai_suggestions->'mobile_meta'->>'confirmed_at'`) — подтверждение факта ввода пользователем на телефоне.
* Входной статус в `audit.staging_transactions` всегда **`IMPORTED`**, чтобы не смешивать этап создания на клиенте с этапом операторской проверки перед публикацией (**`REVIEWED`**).

---

## 2. Справочник доменов (`dicts.dict_statuses`)

### 2.1. Транзакции (`entity_type = 'TRANSACTION'`)

| Код (`code`) | Описание | Этап |
| --- | --- | --- |
| `IMPORTED` | Импортировано из внешнего источника (мобильный клиент, чеки, выписки) | Вход в `pre_staging` и `staging` |
| `NEED_REVIEW` | Требует просмотра (неполные поля, `proposed_*`, `activity_history`) | Буфер `pre_staging` / `staging` |
| `REVIEWED` | Утверждено оператором перед публикацией | Готово к проводке в `staging` |
| `POSTED` | Опубликовано в неизменяемый регистр `public.transactions` | Финальное состояние в ядре |
| `IMPORT_ERROR` | Ошибка импорта или валидации | Изоляция сбоя |

### 2.2. Входящие файлы (`entity_type = 'source_files'`)

| Код (`code`) | Описание |
| --- | --- |
| `INGESTED` | Принят в `doc_ingress_hub`, ожидает AI-классификации |
| `READY_TO_SEND` | Готов к отправке в целевой обработчик (`receipts_processor`) |
| `PROCESSING` | В обработке (заблокирован потоком) |
| `FINISHED` | Успешно обработан |
| `SPLITED` | Разделён на несколько документов (сплитован) |
| `CLASSIFIED` | Классифицирован (не является чеком) |
| `UNKNOWN` | Тип документа не определён (требует разбора) |
| `NEEDS_REVIEW` | Требует ручного разбора (ответ API не распознан) |
| `API_ERROR` | Ошибка сети или сбой на стороне API |
| `UNREADABLE` | Файл не читается или повреждён |
| `REJECTED` | Отклонён правилами валидации |
| `DELETED` | Исходный файл удалён с диска после завершения срока хранения |

### 2.3. Чеки и подтверждения (`entity_type = 'receipts'`)

| Код (`code`) | Описание |
| --- | --- |
| `NEW` | Чек оцифрован, ожидает привязки к транзакции |
| `PROCESSED` | Транзакция создана, чек обработан |
| `LINKED` | Запись автоматически связана с транзакцией по дате и сумме |
| `NO_TRANSACTION_FOUND` | Подходящая транзакция в реестре не найдена |
| `INSUFFICIENT_DATA` | Недостаточно данных для сопоставления |
| `UNREADABLE` | Чек не читается или повреждён |
| `REJECTED` | Чек отклонён или является дубликатом |

### 2.4. Прочие контуры (`dict_statuses`)
* **`POSTINGS`:** `DRAFT` → `POSTED` / `REVERSED` / `CANCELLED`.
* **`POSTING_RULES`:** `DRAFT` → `ACTIVE` / `DISABLED`.
* **`audit_status`:** `pending_re_audit` → `processing_re_audit` → `verified` / `need_correction` → `corrected` / `manual_review` → `processed`.
* **`api_requests`:** `PENDING` → `SENT` → `FINISHED` / `ERROR_GENERIC` / `ERROR_QUOTA` / `ERROR_RETRY` / `TIMEOUT` / `ABANDONED` / `ERROR_SAFETY`.
* **`legal_entities`:** `UNVERIFIED` → `VERIFIED` / `INACTIVE`.
* **`PRECEDENT`:** `REGISTERED` → `IN_PROGRESS` → `RESOLVED` / `REJECTED` / `ARCHIVED`.
* **`PROJECT`:** `DRAFT` → `QUEUED` → `DEVELOPMENT` → `ACTIVE` → `COMPLETED` / `SUSPENDED`.
* **`SYSTEM_VERIFICATION`:** `SUCCESS` (все счета верифицированы).
* **Справочники (`accounts`, `dict_types`, `entities`, `responsibles`, `addresses`, `contragents`, `dict_categories`, `merchants`, `transaction_template`):** `ACTIVE`, `ARCHIVED`, `INACTIVE`, `CLOSED`, `DISPOSED`.
