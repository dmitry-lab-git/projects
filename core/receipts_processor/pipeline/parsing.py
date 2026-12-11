import json
import logging
import re

ALLOWED_DOCUMENT_KINDS = {
    "fiscal_receipt",
    "payment_confirmation",
    "activity_history",
    "other",
}

DOC_TITLE_PREFIXES = {
    "fiscal_receipt": ("Чек", "Чеки"),
    "payment_confirmation": ("Подтверждение", "Подтверждения"),
    "activity_history": ("История операций", "История операций"),
    "other": ("Документ", "Документы"),
}


def normalize_document_kind(value) -> str:
    if not isinstance(value, str):
        return "other"
    cleaned = value.strip().lower()
    return cleaned if cleaned in ALLOWED_DOCUMENT_KINDS else "other"


def safe_parse_json(result):
    if not result:
        logging.error("safe_parse_json: Получен пустой результат от API.")
        return None
    if isinstance(result, (dict, list)):
        return result
    try:
        match = re.search(r"\{.*\}", result, re.DOTALL)
        if not match:
            logging.error(f"safe_parse_json: JSON-объект не найден в ответе: {result[:120]}...")
            return None
        parsed = json.loads(match.group(0))
        for doc in parsed.get("extracted_documents", []):
            doc["document_kind"] = normalize_document_kind(doc.get("document_kind"))
            le = doc.get("legal_entity")
            if isinstance(le, dict):
                bin_val = le.get("legal_entity_bin_iin")
                if bin_val and len(str(bin_val).strip()) > 12:
                    le["legal_entity_bin_iin"] = None
        return parsed
    except Exception as exc:
        logging.error(f"safe_parse_json: Ошибка парсинга: {exc}. Сырой ответ: {result[:100]}...")
        return None


def build_receipt_doc_title(documents: list[dict]) -> str:
    """Формирует человекочитаемый doc_title на основе распознанных операций."""
    if not documents:
        return "Документ (не распознан)"

    first = documents[0]
    le = first.get("legal_entity") or {}
    tx = first.get("transaction") or {}
    items = first.get("items") or []

    merchant = (le.get("legal_entity_name") or "").strip()
    if not merchant and items:
        merchant = (items[0].get("name") or "").strip()
    if not merchant:
        merchant = "Неизвестный продавец"

    total_sum = sum(float((d.get("transaction") or {}).get("total_amount") or 0) for d in documents)
    currency = (tx.get("currency") or "KZT").strip()
    op_date = (tx.get("operation_date") or "").strip()
    date_part = f" ({op_date})" if op_date else ""

    singular, plural = DOC_TITLE_PREFIXES[normalize_document_kind(first.get("document_kind"))]
    if len(documents) == 1:
        title = f"{singular}: {merchant} — {total_sum:g} {currency}{date_part}"
    else:
        title = f"{plural} ({len(documents)} шт.): {merchant} и др. — {total_sum:g} {currency}{date_part}"
    return title[:255]
