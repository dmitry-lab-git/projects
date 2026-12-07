import json
import logging
import re
from typing import Any

from api_manager.service import secure_api_call
from core.db_utils.db_access import db_execute, db_fetch_row
from receipts_processor.status_manager import StatusRegistry

MAX_ENRICH_ITERATIONS = 200

# Обязательные поля для перехода в audit.staging_transactions
REQUIRED_STAGING_FIELDS = [
    "entity_id",
    "category_id",
    "responsible_id",
    "contragent_from_id",
    "contragent_to_id",
    "account_id",
    "type_id",
    "currency_id",
    "amount",
    "operation_date",
]

ENRICHMENT_PROMPT_TEMPLATE = """Ты — строгий финансовый контролер и парсер транзакций.
Твоя задача: заполнить атрибуты финансовой транзакции ТОЛЬКО на основании прямых, однозначных фактов из чека, рукописной заметки и справочников системы.

ЖЕСТКИЕ ПРАВИЛА (ЗАПРЕТ НА ДОГАДКИ):
1. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО ГАДАТЬ. Если в чеке или рукописной заметке нет прямого указания на поле — оставь его `null` в `resolved_fields`. Не пытайся угадать счет, ответственного, сущность или категорию «по вероятности» или «по привычке».
2. Контрагент-источник (`contragent_from_id`): при расходе/оплате по чеку указывай баланс системы (код `CNA-056`).
3. Контрагент-получатель (`contragent_to_id`): заполняй в `resolved_fields` ТОЛЬКО при точном совпадении БИН/ИИН (`bin_iin`) или однозначном совпадении названия продавца со справочником. Если совпадение неточное или по профилю — оставь `null` (можешь указать как кандидата в `ai_suggestions`).
4. Счет (`account_id`) и Ответственный (`responsible_id`): заполняй в `resolved_fields` ТОЛЬКО если на чеке или в рукописной заметке есть явное указание (например, имя ответственного, последние 4 цифры карты или слово из `keywords` счета). Если не написано — строго `null`.
5. Сущность (`entity_id`) и Категория (`category_id`): заполняй в `resolved_fields` ТОЛЬКО если это прямо указано в рукописной заметке либо товары в чеке на 100% однозначно относятся к одной сущности/категории без вариантов. При малейшем сомнении — строго `null` в `resolved_fields` (варианты для оператора положи в `ai_suggestions`).
6. Тип операции (`type_id`): при стандартном кассовом чеке покупки — расход (`TPE-002`), при чеке возврата — возврат (и `amount` со знаком минус `-`).
7. Подсказки для оператора (`ai_suggestions`): сюда можно положить 1–2 наиболее вероятных кандидата из справочников с честной оценкой `confidence` (< 0.95), чтобы оператор в PWA мог выбрать их одним нажатием, но в `resolved_fields` они попадать НЕ должны.
8. Используй ТОЛЬКО реальные UUID из предоставленных ниже справочников.
9. Наименование транзакции (`transaction_name`): формируй строго по регламенту:
   - Если в чеке распознаны конкретные товары/услуги — перечисли их через запятую БЕЗ префиксов «Чек —» и «Товары:» и без цен (например: "Сок Добрый, Стейк из семги, Соевые кусочки, Урбеч" или "Журнал с выкройками 'Я шью', Джинс ш-150 см. Черный деним").
   - Если в чеке только одна обобщённая позиция (например, «Текстиль») — укажи позицию и продавца в скобках: "Текстиль (ИП Аленова О.В.)".
   - Если список товаров пуст — укажи "Покупка — <Название продавца>" или текст из рукописной заметки.
   - Если позиций много, перечисли первые товары так, чтобы общая длина не превышала 250 символов, и добавь в конце "… (+N поз.)".

# В ФОРМАТ ОТВЕТА заменить описание поля transaction_name:
    "transaction_name": "string (Перечисление купленных товаров через запятую по пункту 9 правил, до 250 символов)",


СПРАВОЧНИКИ СИСТЕМЫ:
{dictionaries_json}

ДАННЫЕ ОЦИФРОВАННОГО ЧЕКА И ЗАМЕТКИ:
{receipt_context_json}

ФОРМАТ ОТВЕТА (СТРОГО ВАЛИДНЫЙ JSON БЕЗ MARKDOWN-БЛОКОВ):
{{
  "resolved_fields": {{
    "transaction_name": "string (Краткое фактическое название: например, 'Чек — ТОО ПКФ Атриум' или из рукописной заметки)",
    "entity_id": "uuid или null",
    "category_id": "uuid или null",
    "responsible_id": "uuid или null",
    "contragent_from_id": "uuid или null",
    "contragent_to_id": "uuid или null",
    "account_id": "uuid или null",
    "type_id": "uuid или null",
    "amount": "number или null (отрицательное при возврате)",
    "operation_date": "string YYYY-MM-DD или null",
    "operation_time": "string HH:MM:SS или null"
  }},
  "ai_suggestions": {{
    "entity_id": [{{"id": "uuid", "code": "string", "name": "string", "confidence": 0.0, "reason": "string"}}],
    "category_id": [{{"id": "uuid", "code": "string", "name": "string", "confidence": 0.0, "reason": "string"}}],
    "responsible_id": [{{"id": "uuid", "code": "string", "name": "string", "confidence": 0.0, "reason": "string"}}],
    "contragent_from_id": [{{"id": "uuid", "code": "string", "name": "string", "confidence": 0.0, "reason": "string"}}],
    "contragent_to_id": [{{"id": "uuid", "code": "string", "name": "string", "confidence": 0.0, "reason": "string"}}],
    "account_id": [{{"id": "uuid", "code": "string", "name": "string", "confidence": 0.0, "reason": "string"}}],
    "type_id": [{{"id": "uuid", "code": "string", "name": "string", "confidence": 0.0, "reason": "string"}}]
  }},
  "extracted_notes_summary": "string (Только факты с чека и рукописных заметок, и чего не хватает для проведения)"
}}
"""



def _fetch_all_rows(conn, sql: str) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql)
        cols = [desc[0] for desc in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def load_dictionaries_context(conn) -> dict[str, Any]:
    """Загружает компактный срез активных справочников для контекста LLM."""
    entities = _fetch_all_rows(
        conn,
        """
        SELECT e.id::text, e.entity_id AS code, e.entity_name AS name, e.category_id AS default_category_code
        FROM dicts.entities e
        JOIN dicts.dict_statuses s ON e.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY e.code
        """,
    )
    categories = _fetch_all_rows(
        conn,
        """
        SELECT c.id::text, c.category_id AS code, c.category_name AS name, c.parent_category_id
        FROM dicts.dict_categories c
        JOIN dicts.dict_statuses s ON c.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY c.code
        """,
    )
    contragents = _fetch_all_rows(
        conn,
        """
        SELECT ca.id::text, ca.contragent_id AS code, ca.contragent_name AS name,
               ca.contragent_type AS type, ca.description, le.tax_number AS bin_iin
        FROM dicts.contragents ca
        JOIN dicts.dict_statuses s ON ca.status_id = s.id
        LEFT JOIN dicts.legal_entities le ON ca.legal_entity_id = le.id
        WHERE s.code = 'ACTIVE'
        ORDER BY ca.code
        """,
    )
    accounts = _fetch_all_rows(
        conn,
        """
        SELECT a.id::text, a.account_id AS code, a.account_name AS name,
               a.entity_id AS entity_code, a.keywords, cur.currency_id AS currency
        FROM dicts.accounts a
        JOIN dicts.dict_statuses s ON a.status_id = s.id
        LEFT JOIN dicts.dicts_currencies cur ON a.currency = cur.id
        WHERE s.code = 'ACTIVE'
        ORDER BY a.code
        """,
    )
    responsibles = _fetch_all_rows(
        conn,
        """
        SELECT r.id::text, r.responsible_id AS code, r.resp_name AS name
        FROM dicts.responsibles r
        JOIN dicts.dict_statuses s ON r.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY r.code
        """,
    )
    types = _fetch_all_rows(
        conn,
        """
        SELECT t.id::text, t.type_id AS code, t.type_name AS name,
               t.net_value_effect, t.needs_entity
        FROM dicts.dict_types t
        JOIN dicts.dict_statuses s ON t.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY t.code
        """,
    )

    return {
        "entities": entities,
        "categories": categories,
        "contragents": contragents,
        "accounts": accounts,
        "responsibles": responsibles,
        "transaction_types": types,
    }


def _parse_llm_json(raw_text: str | None) -> dict[str, Any] | None:
    if not raw_text:
        return None
    try:
        match = re.search(r"\{.*\}", raw_text, re.DOTALL)
        if not match:
            return None
        return json.loads(match.group(0))
    except Exception as exc:
        logging.error(f"transaction_enricher: Ошибка парсинга JSON от LLM: {exc}")
        return None


def _sanitize_uuid(val: Any, valid_uuids: set[str]) -> str | None:
    if not val or not isinstance(val, str):
        return None
    cleaned = val.strip().lower()
    return cleaned if cleaned in valid_uuids else None

def _format_dictionaries_compact(dicts_context: dict[str, Any]) -> str:
    """Форматирует справочники в компактный табличный вид для экономии токенов."""
    lines = []

    lines.append("### ENTITIES (id | code | name | default_cat)")
    for r in dicts_context["entities"]:
        lines.append(f"{r['id']}|{r['code']}|{r['name']}|{r.get('default_category_code') or ''}")

    lines.append("\n### CATEGORIES (id | code | name)")
    for r in dicts_context["categories"]:
        lines.append(f"{r['id']}|{r['code']}|{r['name']}")

    lines.append("\n### CONTRAGENTS (id | code | name | bin_iin | desc)")
    for r in dicts_context["contragents"]:
        desc = (r.get("description") or "").replace("\n", " ")[:60]
        lines.append(f"{r['id']}|{r['code']}|{r['name']}|{r.get('bin_iin') or ''}|{desc}")

    lines.append("\n### ACCOUNTS (id | code | name | entity | currency | keywords)")
    for r in dicts_context["accounts"]:
        kw = (r.get("keywords") or "").replace("\n", " ")
        lines.append(f"{r['id']}|{r['code']}|{r['name']}|{r.get('entity_code') or ''}|{r.get('currency') or ''}|{kw}")

    lines.append("\n### RESPONSIBLES (id | code | name)")
    for r in dicts_context["responsibles"]:
        lines.append(f"{r['id']}|{r['code']}|{r['name']}")

    lines.append("\n### TRANSACTION_TYPES (id | code | name | net_effect | needs_entity)")
    for r in dicts_context["transaction_types"]:
        lines.append(f"{r['id']}|{r['code']}|{r['name']}|{r.get('net_value_effect') or ''}|{r.get('needs_entity')}")

    return "\n".join(lines)

def _normalize_tx_name(raw_name: str | None, max_len: int = 250) -> str | None:
    if not raw_name:
        return None
    cleaned = " ".join(raw_name.strip().split())
    if len(cleaned) <= max_len:
        return cleaned

    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if len(parts) <= 1:
        return cleaned[: max_len - 1].rstrip() + "…"

    acc: list[str] = []
    for idx, part in enumerate(parts):
        remaining = len(parts) - idx
        suffix = f", … (+{remaining} поз.)"
        candidate = ", ".join(acc + [part])
        if len(candidate) + len(suffix) > max_len and acc:
            return ", ".join(acc) + suffix
        acc.append(part)

    return ", ".join(acc)[:max_len]


def run_enrichment_pipeline(client, conn) -> None:
    """Обогащает записи pre_staging_transactions в статусе IMPORTED через LLM."""
    registry = StatusRegistry(conn)
    status_need_review = registry.get("TRANSACTION", "NEED_REVIEW")
    status_reviewed = registry.get("TRANSACTION", "REVIEWED")
    status_posted = registry.get("TRANSACTION", "POSTED")
    status_import_error = registry.get("TRANSACTION", "IMPORT_ERROR")

    dicts_context = load_dictionaries_context(conn)
    dictionaries_json = _format_dictionaries_compact(dicts_context)

    # Собираем множество всех валидных UUID из справочников для защиты от галлюцинаций LLM
    valid_uuids = {
        row["id"].lower()
        for items in dicts_context.values()
        for row in items
        if row.get("id")
    }

    seen_ids = set()
    iterations = 0

    while iterations < MAX_ENRICH_ITERATIONS:
        iterations += 1
        row = db_fetch_row(conn, "GET_NEXT_IMPORTED_PRE_STAGING", ())
        if not row:
            logging.info("Очередь pre_staging (IMPORTED) пуста.")
            break

        pre_staging_id = str(row["id"])
        if pre_staging_id in seen_ids:
            logging.critical(f"АВАРИЙНАЯ ОСТАНОВКА: Запись {pre_staging_id} повторно в выборке!")
            break
        seen_ids.add(pre_staging_id)

        logging.info(f"Обогащение pre_staging [{iterations}/{MAX_ENRICH_ITERATIONS}]: {pre_staging_id}")

        receipt_context = {
            "pre_staging_id": pre_staging_id,
            "operation_date": str(row["operation_date"]) if row.get("operation_date") else None,
            "operation_time": str(row["operation_time"]) if row.get("operation_time") else None,
            "amount": float(row["amount"]) if row.get("amount") is not None else None,
            "currency_code": row.get("currency_code"),
            "already_matched_contragent_to_id": str(row["contragent_to_id"]) if row.get("contragent_to_id") else None,
            "receipt_legal_name": row.get("receipt_legal_name"),
            "receipt_tax_number": row.get("receipt_tax_number"),
            "raw_notes": row.get("raw_notes"),
            "receipt_payload": row.get("receipt_payload"),
        }

        prompt = ENRICHMENT_PROMPT_TEMPLATE.format(
            dictionaries_json=dictionaries_json,
            receipt_context_json=json.dumps(receipt_context, ensure_ascii=False, default=str),
        )

        try:
            response_text = secure_api_call(
                client=client,
                prompt_text=prompt,
                conn=conn,
                source_uuid=pre_staging_id,
                target_name="receipts",
            )
            parsed = _parse_llm_json(response_text)
            if not parsed or "resolved_fields" not in parsed:
                logging.error(f"pre_staging {pre_staging_id}: Некорректный ответ LLM -> IMPORT_ERROR")
                with conn.transaction():
                    db_execute(conn, "UPDATE_PRE_STAGING_STATUS", (status_import_error, pre_staging_id))
                continue

            rf = parsed.get("resolved_fields") or {}
            suggestions = parsed.get("ai_suggestions") or {}
            notes_summary = parsed.get("extracted_notes_summary") or row.get("raw_notes")

            # Валидируем UUID по справочникам
            entity_id = _sanitize_uuid(rf.get("entity_id"), valid_uuids)
            category_id = _sanitize_uuid(rf.get("category_id"), valid_uuids)
            responsible_id = _sanitize_uuid(rf.get("responsible_id"), valid_uuids) or (
                str(row["responsible_id"]) if row.get("responsible_id") else None
            )
            contragent_from_id = _sanitize_uuid(rf.get("contragent_from_id"), valid_uuids)
            contragent_to_id = _sanitize_uuid(rf.get("contragent_to_id"), valid_uuids) or (
                str(row["contragent_to_id"]) if row.get("contragent_to_id") else None
            )
            account_id = _sanitize_uuid(rf.get("account_id"), valid_uuids)
            type_id = _sanitize_uuid(rf.get("type_id"), valid_uuids)

            tx_name = _normalize_tx_name(rf.get("transaction_name"), max_len=250)
            op_date = rf.get("operation_date") or row.get("operation_date")
            op_time = rf.get("operation_time") or row.get("operation_time")
            amount = rf.get("amount") if rf.get("amount") is not None else row.get("amount")
            currency_id = str(row["currency_id"]) if row.get("currency_id") else None

            # Проверяем полноту всех обязательных полей для audit.staging_transactions
            candidate_record = {
                "entity_id": entity_id,
                "category_id": category_id,
                "responsible_id": responsible_id,
                "contragent_from_id": contragent_from_id,
                "contragent_to_id": contragent_to_id,
                "account_id": account_id,
                "type_id": type_id,
                "currency_id": currency_id,
                "amount": amount,
                "operation_date": op_date,
            }
            missing_fields = [field for field in REQUIRED_STAGING_FIELDS if candidate_record.get(field) is None]

            with conn.transaction():
                if not missing_fields:
                    # Все поля заполнены — сохраняем как REVIEWED и сразу отправляем в audit.staging_transactions
                    db_execute(
                        conn,
                        "UPDATE_PRE_STAGING_ENRICHED",
                        (
                            status_reviewed,
                            tx_name,
                            entity_id,
                            op_date,
                            op_date,
                            op_time,
                            category_id,
                            responsible_id,
                            contragent_from_id,
                            contragent_to_id,
                            account_id,
                            type_id,
                            amount,
                            notes_summary,
                            json.dumps(suggestions, ensure_ascii=False),
                            [],
                            pre_staging_id,
                        ),
                    )
                    db_execute(conn, "PROMOTE_PRE_STAGING_TO_STAGING", (status_reviewed, pre_staging_id))
                    db_execute(conn, "UPDATE_PRE_STAGING_STATUS", (status_posted, pre_staging_id))
                    logging.info(f"pre_staging {pre_staging_id}: Полностью распознан и перенесен в staging_transactions.")
                else:
                    # Не хватает полей — оставляем для карточки оператора в PWA (NEED_REVIEW)
                    db_execute(
                        conn,
                        "UPDATE_PRE_STAGING_ENRICHED",
                        (
                            status_need_review,
                            tx_name,
                            entity_id,
                            op_date,
                            op_date,
                            op_time,
                            category_id,
                            responsible_id,
                            contragent_from_id,
                            contragent_to_id,
                            account_id,
                            type_id,
                            amount,
                            notes_summary,
                            json.dumps(suggestions, ensure_ascii=False),
                            missing_fields,
                            pre_staging_id,
                        ),
                    )
                    logging.info(
                        f"pre_staging {pre_staging_id}: Отправлен в NEED_REVIEW (не хватает: {', '.join(missing_fields)})."
                    )
        except Exception as exc:
            logging.exception(f"pre_staging {pre_staging_id}: Ошибка обогащения: {exc}")
            with conn.transaction():
                db_execute(conn, "UPDATE_PRE_STAGING_STATUS", (status_import_error, pre_staging_id))

