# Dmitry Lab Home Operating System (`VER-004`)

**Проект:** Dmitry Lab Home Operating System  
**Архитектурный базис:** VER-004 — Knowledge Kernel Architecture (PostgreSQL Central Kernel)  
**Базовая онтология:** BFO-2020 (ISO/IEC 21838-2:2021)  
**Целевой срок MVP:** 31 мая 2027, 24:00 (Asia/Almaty, Kazakhstan)  
**Текущий этап:** M1 — Рефакторинг БД `ledger` и построение Home OS Ontology System  

---

## 1. Картина системы (Daily Entry Overview)

- **Single Source of Truth:** PostgreSQL выступает центральным информационным и вычислительным ядром.
- **Распределение слоёв:**
  - **PostgreSQL:** хранение, жёсткие связи, детерминированные расчёты и целостность.
  - **Python:** оркестрация, сервисы интеграции, обработка файлов и воркеры.
  - **Reflex / PWA & Android (`Ledger Android`, `Home Node`, `Traffic Tracker`):** ручной/мобильный ввод и витрины отчётов.
  - **AI / LLM:** интерпретация естественного языка и ассистированный ввод (только через подтверждение человека).
- **Обязательные домены MVP:** `Finance (Ledger)`, `Gardening`, `Repair`, `Textile`, `Development`.
- **Семантический каркас:** **Home OS Ontology System** (BFO-2020) связывает домены общими понятиями (`Entity`, `Object`, `Process`, `Event`, `State`, `Resource`, `Actor`), сохраняя автономию их внутренних таблиц.

---

## 2. Смысловые блоки и текущий фокус (Этап M1)

Согласно `ADR-0001` и `ADR-0002`, рефакторинг БД `household` временно заморожен; фокус сосредоточен на стабилизации ядра и рефакторинге:

| Смысловой блок | Состояние и периметр | Текущие задачи (включая Backlog) |
|---|---|---|
| **А. Ядро БД `ledger`** | Схемы `public`, `audit`, `dicts`, `reports`, `archive`, `processing`. | Полная инвентаризация объектов, чистка легаси, уникальность `code`, канонические `UUID` (`REFACTOR-001`), стандарт времени UTC (`TECH-001` / `ADR-0003`). |
| **Б. Онтология и стандарты** | Базовый маппинг `Ledger` на BFO-2020 (`DL-KK-LED-001`). | Формализация `CORE_ONTOLOGY.md`, `DATABASE_STANDARDS.md` и двустороннего глоссария (`ontology/bfo_mapping.md`). |
| **В. Контур ввода и код** | `Ledger Android`, `Home Node`, `home-node-linux`, `Ledger/pwa`, `infra`. | Аудит папок рабочего кода (`TASK-002`), выравнивание контрактов стейджинга (`INGRESS_SPECIFICATION.md`), выгрузка таблиц с iPad (`TASK-001`). |
| **Г. Целостность и бэкапы** | Запланировано на этапы M2–M3. | Перевод корректировок на строгий **Append-Only**, унификация верификации (`BUG-002`) и нативный бэкап `pg_dump`. |

---

## 3. Навигация по документам

- [Мастер-план реализации (M0–M7)](implementation_plan_md.md)
- [Спецификация ядра VER-004](Kernel%20Architecture.md)
- [Доменная модель Ledger и BFO-2020 (DL-KK-LED-001)](Ledger%20Domain%20Model%20%26%20BFO%20Alignment.md)
- [Аудит и готовность Ledger к MVP (DL-KK-LED-002)](DL-KK-LED-002%20%E2%80%94%20Ledger%20System%20Description%20%26%20MVP%20Readiness%20Assessment.md)
- [Манифест документирования](docs/architecture/documentation_manifest_md.md)
- [Журнал сессий](docs/sessions/SESSION_LOG.md)
- [ADR-0001: Приоритет рефакторинга Ledger](docs/adr/ADR-0001-ledger-first-refactoring.md)
- [ADR-0002: Заморозка рефакторинга Household](docs/adr/ADR-0002-freeze-household-db-until-core-stabilization.md)
- [ADR-0003: Стандарт времени UTC (`timestamptz` + `source_timezone`)](docs/adr/ADR-0003-utc-timestamptz-and-source-timezone.md)
