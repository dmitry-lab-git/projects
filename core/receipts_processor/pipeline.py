import json
import logging
import os
import re
import shutil

from api_manager.service import secure_api_call
from core.db_utils.db_access import db_execute, db_fetch_row
from db_connection import get_conn
from db_connection.vault_loader import get_secrets_for_project
from receipts_processor.config import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_TEMP_DIR,
    GEMINI_SECRET_PROJECT,
    VAULT_PROJECT,
)
from receipts_processor.document_processor import DocumentProcessor
from receipts_processor.indexer import index_files
from receipts_processor.prompt_manager import PROMPT_CONTENT
from receipts_processor.status_manager import StatusRegistry
from receipts_processor.transaction_enricher import run_enrichment_pipeline

MAX_ITERATIONS = 200  # Жесткий предохранитель от бесконечного цикла за один запуск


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
        # Защита от превышения длины БИН/ИИН (> 12 символов) при OCR
        for doc in parsed.get("extracted_documents", []):
            le = doc.get("legal_entity")
            if isinstance(le, dict):
                bin_val = le.get("legal_entity_bin_iin")
                if bin_val and len(str(bin_val).strip()) > 12:
                    le["legal_entity_bin_iin"] = None
        return parsed
    except Exception as e:
        logging.error(f"safe_parse_json: Ошибка парсинга: {e}. Сырой ответ: {result[:100]}...")
        return None


def _build_receipt_doc_title(documents: list[dict]) -> str:
    """Формирует человекочитаемый doc_title на основе распознанных чеков."""
    if not documents:
        return "Чек (не распознан)"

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

    amount_str = f"{total_sum:g} {currency}"
    date_part = f" ({op_date})" if op_date else ""

    if len(documents) == 1:
        title = f"Чек: {merchant} — {amount_str}{date_part}"
    else:
        title = f"Чеки ({len(documents)} шт.): {merchant} и др. — {amount_str}{date_part}"

    return title[:255]


def run_receipts_pipeline(
    client,
    prompt_text=PROMPT_CONTENT,
    input_dir=DEFAULT_INPUT_DIR,
    temp_dir=DEFAULT_TEMP_DIR,
    output_dir=DEFAULT_OUTPUT_DIR,
    conn=None,
    db_profile=None,
):
    profile = db_profile or os.getenv("RECEIPTS_DB_PROFILE") or VAULT_PROJECT
    if conn is None:
        with get_conn(profile) as pooled_conn:
            return _execute_pipeline(client, prompt_text, input_dir, temp_dir, output_dir, pooled_conn)
    return _execute_pipeline(client, prompt_text, input_dir, temp_dir, output_dir, conn)


def _execute_pipeline(client, prompt_text, input_dir, temp_dir, output_dir, conn):
    input_dir = os.path.abspath(input_dir)
    temp_dir = os.path.abspath(temp_dir)
    output_dir = os.path.abspath(output_dir)
    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(temp_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)

    # Шаг 1: Индексация новых файлов из input_dir (включая Important) и перенос рабочих копий в temp_dir
    index_files(conn, input_dir, temp_dir)

    # Предзагружаем все статусы за один проход
    registry = StatusRegistry(conn)
    status_legal = registry.get('legal_entities', 'UNVERIFIED')
    status_receipt = registry.get('receipts', 'NEW')
    status_deleted = registry.get('source_files', 'DELETED')
    status_processing = registry.get('source_files', 'PROCESSING')
    status_api_error = registry.get('source_files', 'API_ERROR')
    status_needs_review = registry.get('source_files', 'NEEDS_REVIEW')
    status_finished = registry.get('source_files', 'FINISHED')

    seen_ids = set()
    iterations = 0

    while iterations < MAX_ITERATIONS:
        iterations += 1
        file_record = db_fetch_row(conn, "GET_NEXT_UNPROCESSED_FILE", ())
        if not file_record:
            logging.info("Очередь пуста. Все файлы обработаны.")
            break

        file_uuid = str(file_record.get('id') or file_record.get('file_uuid'))
        file_path = file_record.get('file_path')

        if file_uuid in seen_ids:
            logging.critical(f"АВАРИЙНАЯ ОСТАНОВКА: Файл {file_uuid} повторно попал в выборку! Проверьте UPDATE_FILE_STATUS.")
            break
        seen_ids.add(file_uuid)

        if not file_path or not os.path.exists(file_path):
            logging.warning(f"Файл {file_uuid} не найден на диске ({file_path}). Переводим в статус DELETED.")
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (status_deleted, file_uuid))
            continue

        logging.info(f"Взят в работу файл [{iterations}/{MAX_ITERATIONS}]: {file_uuid}")

        try:
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (status_processing, file_uuid))

            result = secure_api_call(
                client=client,
                prompt_text=prompt_text,
                conn=conn,
                source_uuid=file_uuid,
                file_path=file_path,
            )

            if not result:
                logging.warning(f"Файл {file_uuid}: API не вернул данные.")
                with conn.transaction():
                    db_execute(conn, "UPDATE_FILE_STATUS", (status_api_error, file_uuid))
                continue

            receipt_data = safe_parse_json(result)
            if not receipt_data:
                logging.error(f"Файл {file_uuid}: Не удалось распарсить JSON.")
                with conn.transaction():
                    db_execute(conn, "UPDATE_FILE_STATUS", (status_needs_review, file_uuid))
                continue

            documents = receipt_data.get("extracted_documents", [])
            if not documents:
                logging.warning(f"Файл {file_uuid}: Документ не содержит распознанных чеков (extracted_documents пуст).")
                with conn.transaction():
                    db_execute(conn, "UPDATE_FILE_STATUS", (status_needs_review, file_uuid))
                continue

            final_path = os.path.abspath(os.path.join(output_dir, os.path.basename(file_path)))
            doc_title = _build_receipt_doc_title(documents)
            all_docs_saved = True
            save_errors = []

            with conn.transaction():
                for idx, doc in enumerate(documents, start=1):
                    success, error = DocumentProcessor.process_and_save(
                        conn, doc, file_uuid, status_receipt, status_legal
                    )
                    if not success:
                        all_docs_saved = False
                        save_errors.append(f"doc#{idx}: {error}")

                if not all_docs_saved:
                    raise ValueError(f"Ошибка сохранения чеков в мульти-документе: {'; '.join(save_errors)}")

                db_execute(conn, "UPDATE_FILE_COMPLETED", (status_finished, final_path, doc_title, file_uuid))

            try:
                shutil.move(file_path, final_path)
                logging.info(f"Файл {file_uuid} завершён ({doc_title}) и перемещён в {final_path}.")
            except Exception as move_err:
                logging.error(f"Файл {file_uuid}: данные сохранены, но сбой перемещения в {final_path}: {move_err}")
                with conn.transaction():
                    db_execute(conn, "UPDATE_FILE_STATUS_AND_PATH", (status_needs_review, file_path, file_uuid))

        except ValueError as ve:
            logging.error(f"Файл {file_uuid} отправлен на ручную проверку (NEEDS_REVIEW): {ve}")
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (status_needs_review, file_uuid))
        except Exception as e:
            logging.error(f"Файл {file_uuid} завершился с ошибкой: {e}")
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (status_api_error, file_uuid))

    if iterations >= MAX_ITERATIONS:
        logging.warning(f"Достигнут лимит итераций ({MAX_ITERATIONS}) за один запуск. Остаток очереди будет обработан при следующем запуске.")

    # Шаг 2: Обогащение новых записей в pre_staging_transactions через LLM
    run_enrichment_pipeline(client=client, conn=conn)


if __name__ == "__main__":
    from google import genai

    logging.basicConfig(level=logging.INFO, force=True)

    secrets = get_secrets_for_project(GEMINI_SECRET_PROJECT)
    api_key = (
        secrets.get("GEMINI_API_KEY")
        or secrets.get("GOOGLE_API_KEY")
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
    )
    if not api_key:
        raise RuntimeError(f"GEMINI_API_KEY не найден в Vault ({GEMINI_SECRET_PROJECT}) или окружении.")

    client = genai.Client(api_key=api_key)
    run_receipts_pipeline(
        client=client,
        prompt_text=PROMPT_CONTENT,
        input_dir=DEFAULT_INPUT_DIR,
        temp_dir=DEFAULT_TEMP_DIR,
        output_dir=DEFAULT_OUTPUT_DIR,
    )
