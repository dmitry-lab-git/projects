import datetime
import hashlib
import io
import logging
import os
import shutil
import uuid
import zlib

import magic  # pip install python-magic
from PIL import Image  # pip install Pillow
from pypdf import PdfReader

from core.db_utils.db_access import db_execute, db_fetch_row, db_fetch_val, get_status_id

from db_connection import get_conn
from receipts_processor.config import (
    DEFAULT_INPUT_DIR,
    DEFAULT_TEMP_DIR,
    STATUS_READY,
    STATUS_REJECTED,
    STATUS_UNREADABLE,
    VALID_EXTENSIONS,
    VAULT_PROJECT,
)

SUPPORTED_IMAGES = {'image/jpeg', 'image/png', 'image/webp'}
SUPPORTED_DOCS = {'application/pdf'}


def validate_file(file_path: str, file_hash: str, file_mime: str, conn) -> tuple[str, str | None]:
    try:
        # 0. Первичная проверка расширения по белому списку
        if not file_path.lower().endswith(VALID_EXTENSIONS):
            return STATUS_REJECTED, f'Unsupported extension: {os.path.splitext(file_path)[1]}'

        # 1. Глобальный дубликат
        if db_fetch_val(conn, "CHECK_FINISHED_BY_HASH", (file_hash,)):
            return STATUS_REJECTED, 'Global Duplicate'

        # 2. Пустой файл
        if os.path.getsize(file_path) == 0:
            return STATUS_REJECTED, 'Empty file'

        # 3. MIME-type через сигнатуру
        if file_mime not in SUPPORTED_IMAGES and file_mime not in SUPPORTED_DOCS:
            return STATUS_REJECTED, f'Unsupported MIME-type: {file_mime}'

        # 4. Разрешение (для картинок)
        if file_mime in SUPPORTED_IMAGES:
            with Image.open(file_path) as img:
                if img.width < 400 or img.height < 400:
                    return STATUS_REJECTED, 'Low Resolution'

        # 5. Защита паролем (для PDF)
        if file_mime in SUPPORTED_DOCS:
            reader = PdfReader(file_path)
            if reader.is_encrypted:
                return STATUS_REJECTED, 'Locked PDF'

        return STATUS_READY, None

    except Exception as e:
        return STATUS_UNREADABLE, f'Parser crash: {type(e).__name__} - {str(e)}'


def calculate_hash(file_path: str) -> str:
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        while chunk := f.read(65536):
            sha256.update(chunk)
    return sha256.hexdigest()


def build_uuid_dest_path(target_dir: str, original_filename: str, file_uuid: str) -> tuple[str, str]:
    """Формирует путь назначения в target_dir с именем <file_uuid><ext>."""
    os.makedirs(target_dir, exist_ok=True)
    _, ext = os.path.splitext(original_filename)
    uuid_filename = f"{file_uuid}{ext.lower()}"
    return uuid_filename, os.path.abspath(os.path.join(target_dir, uuid_filename))


def prepare_blob_payload(file_path: str, file_mime: str):
    """
    Сжимает файл для сохранения в processing.source_file_blobs.
    Возвращает: (compressed_bytes, stored_mime_type, original_size, compressed_size, compression_ratio)
    """
    original_size = os.path.getsize(file_path)

    if file_mime in SUPPORTED_IMAGES:
        with Image.open(file_path) as img:
            if img.mode != 'RGB':
                img = img.convert('RGB')

            max_side = 1600
            if max(img.width, img.height) > max_side:
                img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            img.save(buf, format='JPEG', quality=75, optimize=True)
            compressed_data = buf.getvalue()
            stored_mime = 'image/jpeg'
    else:
        with open(file_path, 'rb') as f:
            raw_data = f.read()
        compressed_data = zlib.compress(raw_data, level=6)
        stored_mime = file_mime or 'application/octet-stream'

    compressed_size = len(compressed_data)
    ratio = round((1 - (compressed_size / original_size)) * 100, 2) if original_size > 0 else 0.00
    ratio = min(ratio, 999.99)  # защита от переполнения numeric(5, 2)

    return compressed_data, stored_mime, original_size, compressed_size, ratio


def _collect_receipt_files(input_dir: str) -> list[tuple[str, str, bool]]:
    """
    Собирает файлы из input_dir и подпапки Important.
    Возвращает список кортежей: (src_path, filename, is_important)
    """
    collected: list[tuple[str, str, bool]] = []

    # 1. Обычные чеки из корня input_dir
    for f in os.listdir(input_dir):
        full_path = os.path.join(input_dir, f)
        if os.path.isfile(full_path) and not f.startswith(".") and f.lower().endswith(VALID_EXTENSIONS):
            collected.append((os.path.abspath(full_path), f, False))

    # 2. Важные чеки из подпапки Important (остаются на месте после копирования)
    important_dir = os.path.join(input_dir, "Important")
    if os.path.isdir(important_dir):
        for f in os.listdir(important_dir):
            full_path = os.path.join(important_dir, f)
            if os.path.isfile(full_path) and not f.startswith(".") and f.lower().endswith(VALID_EXTENSIONS):
                collected.append((os.path.abspath(full_path), f, True))

    return collected


def _transfer_to_working_dir(src_path: str, dest_path: str, is_important: bool) -> None:
    """Копирует важный файл (оставляя оригинал) или перемещает обычный файл."""
    if is_important:
        shutil.copy2(src_path, dest_path)
    else:
        shutil.move(src_path, dest_path)


def index_files(conn, input_dir: str, temp_dir: str) -> None:
    """Сканирует input_dir (включая Important), регистрирует файлы в БД и переносит рабочую копию в temp_dir."""
    input_dir = os.path.abspath(input_dir)
    temp_dir = os.path.abspath(temp_dir)
    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(temp_dir, exist_ok=True)

    files = _collect_receipt_files(input_dir)
    logging.info(f"Найдено файлов во входной папке ({input_dir}): {len(files)}")

    for src_path, filename, is_important in files:
        try:
            file_hash = calculate_hash(src_path)
            file_mime = magic.from_file(src_path, mime=True)
        except Exception as read_err:
            logging.error(f"Не удалось прочитать файл {filename}: {read_err}")
            continue

        # Проверяем наличие файла одновременно в source_files и source_file_blobs
        existing = db_fetch_row(conn, "GET_FILE_AND_BLOB_STATUS_BY_HASH", (file_hash,))

        if existing:
            existing_id = str(existing["id"])
            has_blob = bool(existing["has_blob"])

            if has_blob:
                if is_important:
                    # Важный файл уже проиндексирован ранее — просто не трогаем его
                    continue
                logging.info(f"Полный дубликат (есть и в source_files, и в source_file_blobs): {filename} ({existing_id})")
                dup_dir = os.path.join(temp_dir, "duplicates")
                _, dup_path = build_uuid_dest_path(dup_dir, filename, str(uuid.uuid4()))
                shutil.move(src_path, dup_path)
                continue

            # Запись в source_files есть, а в source_file_blobs отсутствует — дозаполняем BLOB
            try:
                compressed_data, stored_mime, orig_sz, comp_sz, ratio = prepare_blob_payload(src_path, file_mime)

                with conn.transaction():
                    db_execute(conn, "INSERT_SOURCE_FILE_BLOB", (
                        existing_id,
                        compressed_data,
                        stored_mime,
                        orig_sz,
                        comp_sz,
                        ratio,
                        False,
                    ))

                if not is_important:
                    dup_dir = os.path.join(temp_dir, "duplicates")
                    _, dup_path = build_uuid_dest_path(dup_dir, filename, existing_id)
                    shutil.move(src_path, dup_path)
                logging.info(f"Дозаписан отсутствующий BLOB для существующего source_file_id={existing_id} ({filename})")
            except Exception as e:
                logging.error(f"Ошибка при дозаписи BLOB для {filename}: {e}")
            continue

        # --- Новый файл: полная индексация + BLOB ---
        file_uuid = str(uuid.uuid4())
        uuid_filename, temp_path = build_uuid_dest_path(temp_dir, filename, file_uuid)
        file_size = os.path.getsize(src_path)
        file_date = datetime.datetime.fromtimestamp(os.path.getmtime(src_path)).date()

        status_code, reason = validate_file(src_path, file_hash, file_mime, conn)
        status_id = get_status_id(conn, 'source_files', status_code)

        blob_payload = None
        if status_code == STATUS_READY:
            blob_payload = prepare_blob_payload(src_path, file_mime)

        try:
            with conn.transaction():
                inserted_id = db_execute(conn, "INSERT_SOURCE_FILE", (
                    file_uuid,
                    uuid_filename,
                    temp_path,
                    file_size,
                    file_hash,
                    status_id,
                    reason,
                    file_date,
                ))
                if inserted_id and blob_payload is not None:
                    compressed_data, stored_mime, orig_sz, comp_sz, ratio = blob_payload
                    db_execute(conn, "INSERT_SOURCE_FILE_BLOB", (
                        file_uuid,
                        compressed_data,
                        stored_mime,
                        orig_sz,
                        comp_sz,
                        ratio,
                        False,
                    ))

            _transfer_to_working_dir(src_path, temp_path, is_important)
            action_label = "Скопирован [IMPORTANT]" if is_important else "Индексирован"
            logging.info(f"{action_label}: {filename} -> {uuid_filename} (Статус: {status_code})")
        except Exception as e:
            logging.error(f"Ошибка при индексации/перемещении {filename}: {e}")
            continue


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, force=True)
    with get_conn(VAULT_PROJECT) as conn:
