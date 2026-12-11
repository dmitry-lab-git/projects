# receipts_processor/document_processor.py
import logging
import json
import uuid
from core.db_utils.db_access import db_execute, db_fetch_val

ALLOWED_DOCUMENT_KINDS = {
    "fiscal_receipt",
    "payment_confirmation",
    "activity_history",
    "other",
}


def _normalize_document_kind(value) -> str:
    if not isinstance(value, str):
        return "other"
    cleaned = value.strip().lower()
    return cleaned if cleaned in ALLOWED_DOCUMENT_KINDS else "other"

class DocumentProcessor:
    @staticmethod
    def validate_document(doc):
        """Проверка целостности отдельного чека."""
        transaction = doc.get("transaction", {})
        if transaction.get("total_amount") is None:
            return False, "Отсутствует total_amount"
        return True, None

    @staticmethod
    def process_api_response(receipt_data):
        """Фильтрация всего ответа."""
        valid_docs = []
        documents = receipt_data.get("extracted_documents", [])
        for doc in documents:
            is_valid, error = DocumentProcessor.validate_document(doc)
            if is_valid:
                valid_docs.append(doc)
            else:
                logging.warning(f"Чек пропущен: {error}")
        return valid_docs

    @staticmethod
    def process_and_save(conn, doc, file_uuid, status_receipt, status_legal):
        """Сохранение одного чека в БД."""
        transaction = doc.get("transaction") or {}
        legal_data = doc.get("legal_entity") or {}
        doc_kind = _normalize_document_kind(doc.get("document_kind"))
        doc["document_kind"] = doc_kind
        
        # 1. Поиск/Создание Юрлица
        bin_iin = legal_data.get("legal_entity_bin_iin")
        legal_name = legal_data.get("legal_entity_name")
        legal_uuid = None
        
        if bin_iin and legal_name:
            legal_record = db_fetch_val(conn, "GET_LEGAL_ENTITY_BY_TAX", (bin_iin,))
            legal_uuid = legal_record if legal_record else str(uuid.uuid4())
            if not legal_record:
                db_execute(conn, "INSERT_LEGAL_ENTITY", 
                           (legal_uuid, legal_name, bin_iin, legal_data.get("legal_entity_address"), status_legal))
        
        # 2. Валюта
        currency_code = transaction.get("currency", "KZT")
        currency_uuid = db_fetch_val(conn, "GET_CURRENCY_BY_CODE", (currency_code,))

        # Формируем description с учетом позиций (когда нет продавца, как в истории поездок) и заметки
        items = doc.get("items") or []
        fallback_item = (items[0].get("name") or "").strip() if items and isinstance(items[0], dict) else None
        handwritten = (doc.get("handwritten_notes") or {}).get("raw_text")
        description_parts = [
            p.strip()
            for p in (legal_name or fallback_item, f"Заметка: {handwritten}" if handwritten else None)
            if p and p.strip()
        ]
        receipt_description = " | ".join(description_parts) if description_parts else None

        # 3. Вставка чека
        db_execute(conn, "INSERT_RECEIPT", (
            str(uuid.uuid4()),
            file_uuid,
            doc.get("document_index", 1),
            status_receipt,
            json.dumps(doc, ensure_ascii=False),
            legal_uuid,  # legal_entity_id
            transaction.get("total_amount", 0.0),
            currency_uuid,
            transaction.get("operation_date"),
            transaction.get("operation_time"),
            receipt_description,
            doc_kind,
        ))
        return True, None