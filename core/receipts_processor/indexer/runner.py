import datetime
import logging
import os
import shutil
import uuid

import magic

from core.db_utils.db_access import db_execute, db_fetch_row, get_status_id
from receipts_processor.config import STATUS_READY
from receipts_processor.indexer.files import (
    build_uuid_dest_path,
    calculate_hash,
    collect_receipt_files,
    prepare_blob_payload,
    transfer_to_working_dir,
    validate_file,
)


def _handle_existing_file(
    conn,
    existing: dict,
    src_path: str,
    filename: str,
    file_mime: str,
    temp_dir: str,
    is_important: bool,
) -> None:
    existing_id = str(existing["id"])
    if existing["has_blob"]:
        if is_important:
            return
        logging.info(f"Полный дубликат (есть и в source_files, и в source_file_blobs): {filename} ({existing_id})")
        _, dup_path = build_uuid_dest_path(os.path.join(temp_dir, "duplicates"), filename, str(uuid.uuid4()))
        shutil.move(src_path, dup_path)
        return

    try:
        compressed_data, stored_mime, orig_sz, comp_sz, ratio = prepare_blob_payload(src_path, file_mime)
        with conn.transaction():
            db_execute(
                conn,
                "INSERT_SOURCE_FILE_BLOB",
                (existing_id, compressed_data, stored_mime, orig_sz, comp_sz, ratio, False),
            )
        if not is_important:
            _, dup_path = build_uuid_dest_path(os.path.join(temp_dir, "duplicates"), filename, existing_id)
            shutil.move(src_path, dup_path)
        logging.info(f"Дозаписан отсутствующий BLOB для существующего source_file_id={existing_id} ({filename})")
    except Exception as exc:
        logging.error(f"Ошибка при дозаписи BLOB для {filename}: {exc}")


def index_files(conn, input_dir: str, temp_dir: str) -> None:
    """Сканирует input_dir (включая Important), регистрирует файлы в БД и переносит рабочую копию в temp_dir."""
    input_dir = os.path.abspath(input_dir)
    temp_dir = os.path.abspath(temp_dir)
    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(temp_dir, exist_ok=True)

    files = collect_receipt_files(input_dir)
    logging.info(f"Найдено файлов во входной папке ({input_dir}): {len(files)}")

    for src_path, filename, is_important in files:
        try:
            file_hash = calculate_hash(src_path)
            file_mime = magic.from_file(src_path, mime=True)
        except Exception as read_err:
            logging.error(f"Не удалось прочитать файл {filename}: {read_err}")
            continue

        existing = db_fetch_row(conn, "GET_FILE_AND_BLOB_STATUS_BY_HASH", (file_hash,))
        if existing:
            _handle_existing_file(conn, existing, src_path, filename, file_mime, temp_dir, is_important)
            continue

        file_uuid = str(uuid.uuid4())
        uuid_filename, temp_path = build_uuid_dest_path(temp_dir, filename, file_uuid)
        file_size = os.path.getsize(src_path)
        file_date = datetime.datetime.fromtimestamp(os.path.getmtime(src_path)).date()
        ingress_zone = "receipts_income/Important" if is_important else "receipts_income"

        status_code, reason = validate_file(src_path, file_hash, file_mime, conn)
        status_id = get_status_id(conn, "source_files", status_code)
        blob_payload = prepare_blob_payload(src_path, file_mime) if status_code == STATUS_READY else None

        try:
            with conn.transaction():
                inserted_id = db_execute(
                    conn,
                    "INSERT_SOURCE_FILE",
                    (
                        file_uuid,
                        uuid_filename,
                        temp_path,
                        file_size,
                        file_hash,
                        status_id,
                        reason,
                        file_date,
                        ingress_zone,
                        is_important,
                        filename[:255],
                    ),
                )
                if inserted_id and blob_payload is not None:
                    compressed_data, stored_mime, orig_sz, comp_sz, ratio = blob_payload
                    db_execute(
                        conn,
                        "INSERT_SOURCE_FILE_BLOB",
                        (file_uuid, compressed_data, stored_mime, orig_sz, comp_sz, ratio, False),
                    )

            transfer_to_working_dir(src_path, temp_path, is_important)
            action_label = "Скопирован [IMPORTANT]" if is_important else "Индексирован"
            logging.info(f"{action_label}: {filename} -> {uuid_filename} (Статус: {status_code})")
        except Exception as exc:
            logging.error(f"Ошибка при индексации/перемещении {filename}: {exc}")
