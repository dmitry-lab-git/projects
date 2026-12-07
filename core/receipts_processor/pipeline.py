import json
import logging
import os
import shutil

from api_manager.service import secure_api_call
from core.db_utils.db_access import db_execute, db_fetch_row
from db_connection import close_all_pools, get_conn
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

MAX_ITERATIONS = 200  # Жесткий предохранитель от бесконечного цикла за один запуск


def safe_parse_json(result):
    if not result:
        logging.error("safe_parse_json: Получен пустой результат от API.")
        return None
    if isinstance(result, (dict, list)):
        return result
    try:
        clean_result = result.strip()
        if clean_result.startswith('```'):
            parts = clean_result.split('```')
            clean_result = parts[1] if len(parts) > 1 else parts[0]
            if clean_result.lower().startswith('json'):
                clean_result = clean_result[4:]
            clean_result = clean_result.strip()
        return json.loads(clean_result)
    except Exception as e:
        logging.error(f"safe_parse_json: Ошибка парсинга: {e}. Сырой ответ: {result[:100]}...")
        return None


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

        # 1. Защита от повторной выборки одного и того же ID (анти-зацикливание)
        if file_uuid in seen_ids:
            logging.critical(f"АВАРИЙНАЯ ОСТАНОВКА: Файл {file_uuid} повторно попал в выборку! Проверьте UPDATE_FILE_STATUS.")
            break
        seen_ids.add(file_uuid)

        # 2. Защита от отсутствующих на диске файлов (переводим в DELETED без вызова API)
        if not file_path or not os.path.exists(file_path):
            logging.warning(f"Файл {file_uuid} не найден на диске ({file_path}). Переводим в статус DELETED.")
            with conn.transaction():
                db_execute(conn, "UPDATE_FILE_STATUS", (status_deleted, file_uuid))
            continue

        logging.info(f"Взят в работу файл [{iterations}/{MAX_ITERATIONS}]: {file_uuid}")

        try:
            # Переводим в статус PROCESSING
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
            all_docs_saved = True
            save_errors = []

            # Сохраняем все распознанные чеки в одной транзакции
            with conn.transaction():
                for idx, doc in enumerate(documents, start=1):
                    success, error = DocumentProcessor.process_and_save(
                        conn, doc, file_uuid, status_receipt, status_legal
                    )
                    if not success:
                        all_docs_saved = False
                        save_errors.append(f"doc#{idx}: {error}")

                if not all_docs_saved:
                    # Откатываем частичную запись чеков, чтобы не дублировать их при повторной проверке
                    raise ValueError(f"Ошибка сохранения чеков в мульти-документе: {'; '.join(save_errors)}")

                db_execute(conn, "UPDATE_FILE_STATUS_AND_PATH", (status_finished, final_path, file_uuid))

            # Перемещаем файл на диске ПОСЛЕ успешного коммита транзакции в БД
            try:
                shutil.move(file_path, final_path)
                logging.info(f"Файл {file_uuid} успешно завершен и перемещен в {final_path}.")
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


if __name__ == "__main__":
    from google import genai

    logging.basicConfig(level=logging.INFO, force=True)

    try:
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
    finally:
        close_all_pools()
