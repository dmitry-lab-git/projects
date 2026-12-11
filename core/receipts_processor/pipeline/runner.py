import logging
import os
import shutil

from api_manager.service import secure_api_call
from core.db_utils.db_access import db_execute, db_fetch_row
from db_connection import get_conn
from receipts_processor.config import (
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_TEMP_DIR,
    VAULT_PROJECT,
)
from receipts_processor.document_processor import DocumentProcessor
from receipts_processor.indexer import index_files
from receipts_processor.pipeline.parsing import build_receipt_doc_title, safe_parse_json
from receipts_processor.prompt_manager import PROMPT_CONTENT
from receipts_processor.status_manager import StatusRegistry
from receipts_processor.transaction_enricher import run_enrichment_pipeline

MAX_ITERATIONS = 200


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
    for directory in (input_dir, temp_dir, output_dir):
        os.makedirs(directory, exist_ok=True)

    index_files(conn, input_dir, temp_dir)

    registry = StatusRegistry(conn)
    st_legal = registry.get("legal_entities", "UNVERIFIED")
    st_receipt = registry.get("receipts", "NEW")
    st_deleted = registry.get("source_files", "DELETED")
    st_processing = registry.get("source_files", "PROCESSING")
    st_api_error = registry.get("source_files", "API_ERROR")
    st_needs_review = registry.get("source_files", "NEEDS_REVIEW")
    st_finished = registry.get("source_files", "FINISHED")

    seen_ids: set[str] = set()
    for iteration in range(1, MAX_ITERATIONS + 1):
        file_record = db_fetch_row(conn, "GET_NEXT_UNPROCESSED_FILE", ())
        if not file_record:
            logging.info("Очередь пуста. Все файлы обработаны.")
            break

        file_uuid = str(file_record.get("id") or file_record.get("file_uuid"))
        file_path = file_record.get("file_path")
        if file_uuid in seen_ids:
            logging.critical(f"АВАРИЙНАЯ ОСТАНОВКА: Файл {file_uuid} повторно попал в выборку!")
            break
        seen_ids.add(file_uuid)

        if not file_path or not os.path.exists(file_path):
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (st_deleted, file_uuid))
            continue

        logging.info(f"Взят в работу файл [{iteration}/{MAX_ITERATIONS}]: {file_uuid}")
        try:
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (st_processing, file_uuid))

            result = secure_api_call(
                client=client,
                prompt_text=prompt_text,
                conn=conn,
                source_uuid=file_uuid,
                file_path=file_path,
            )
            if not result:
                with conn.transaction():
                    db_execute(conn, "UPDATE_FILE_STATUS", (st_api_error, file_uuid))
                continue

            receipt_data = safe_parse_json(result)
            documents = (receipt_data or {}).get("extracted_documents", [])
            if not documents:
                with conn.transaction():
                    db_execute(conn, "UPDATE_FILE_STATUS", (st_needs_review, file_uuid))
                continue

            final_path = os.path.abspath(os.path.join(output_dir, os.path.basename(file_path)))
            doc_title = build_receipt_doc_title(documents)
            save_errors: list[str] = []

            file_account = ((receipt_data or {}).get("file_meta") or {}).get("payment_account_identifier")
            with conn.transaction():
                for idx, doc in enumerate(documents, start=1):
                    tx = doc.setdefault("transaction", {})
                    if file_account and not tx.get("payment_account_identifier"):
                        tx["payment_account_identifier"] = file_account
                    ok, err = DocumentProcessor.process_and_save(conn, doc, file_uuid, st_receipt, st_legal)
                    if not ok:
                        save_errors.append(f"doc#{idx}: {err}")
                if save_errors:
                    raise ValueError(f"Ошибка сохранения: {'; '.join(save_errors)}")
                db_execute(conn, "UPDATE_FILE_COMPLETED", (st_finished, final_path, doc_title, file_uuid))

            try:
                shutil.move(file_path, final_path)
            except Exception as move_err:
                logging.error(f"Файл {file_uuid}: сбой перемещения в {final_path}: {move_err}")
                with conn.transaction():
                    db_execute(conn, "UPDATE_FILE_STATUS_AND_PATH", (st_needs_review, file_path, file_uuid))
        except ValueError as ve:
            logging.error(f"Файл {file_uuid} -> NEEDS_REVIEW: {ve}")
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (st_needs_review, file_uuid))
        except Exception as exc:
            logging.error(f"Файл {file_uuid} завершился с ошибкой: {exc}")
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (st_api_error, file_uuid))

    run_enrichment_pipeline(client=client, conn=conn)
