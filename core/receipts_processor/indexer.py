import datetime
import hashlib
import io
import logging
import os
import shutil
import time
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


def validate_file(file_path, file_hash, conn):
    try:
        # 0. Первичная проверка расширения по белому списку
        if not file_path.lower().endswith(VALID_EXTENSIONS):
            return STATUS_REJECTED, f'Unsupported extension: {file_path.split(".")[-1]}'

        # 1. Глобальный дубликат
        if db_fetch_val(conn, "CHECK_FINISHED_BY_HASH", (file_hash,)):
            return STATUS_REJECTED, 'Global Duplicate'

        # 2. Пустой файл
        if os.path.getsize(file_path) == 0:
            return STATUS_REJECTED, 'Empty file'

        # 3. MIME-type через сигнатуру
        file_mime = magic.from_file(file_path, mime=True)

        SUPPORTED_IMAGES = {'image/jpeg', 'image/png', 'image/webp'}
        SUPPORTED_DOCS = {'application/pdf'}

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


def calculate_hash(file_path):
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        while chunk := f.read(8192):
            sha256.update(chunk)
    return sha256.hexdigest()


def build_uuid_dest_path(target_dir, original_filename, file_uuid):
    """Формирует путь назначения в target_dir с именем <file_uuid><ext>."""
    os.makedirs(target_dir, exist_ok=True)
    _, ext = os.path.splitext(original_filename)
    uuid_filename = f"{file_uuid}{ext.lower()}"
    return uuid_filename, os.path.abspath(os.path.join(target_dir, uuid_filename))


def prepare_blob_payload(file_path, file_mime):
    """
    Сжимает файл для сохранения в processing.source_file_blobs.
    Возвращает: (compressed_bytes, stored_mime_type, original_size, compressed_size, compression_ratio)
    """
    original_size = os.path.getsize(file_path)

    if file_mime in {'image/jpeg', 'image/png', 'image/webp'}:
        with Image.open(file_path) as img:
            if img.mode in ('RGBA', 'P', 'LA'):
                img = img.convert('RGB')
            elif img.mode != 'RGB':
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


def index_files(conn, input_dir, temp_dir):
    """Сканирует input_dir, регистрирует файлы в source_files и source_file_blobs под именем UUID и перемещает в temp_dir."""
    input_dir = os.path.abspath(input_dir)
    temp_dir = os.path.abspath(temp_dir)
    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(temp_dir, exist_ok=True)

    files = [
        f for f in os.listdir(input_dir)
        if os.path.isfile(os.path.join(input_dir, f)) and f.lower().endswith(VALID_EXTENSIONS)
    ]
    logging.info(f"Найдено файлов во входной папке ({input_dir}): {len(files)}")

    for filename in files:
        src_path = os.path.abspath(os.path.join(input_dir, filename))
        file_hash = calculate_hash(src_path)

        # Проверяем наличие файла одновременно в source_files и source_file_blobs
        existing = db_fetch_row(conn, "GET_FILE_AND_BLOB_STATUS_BY_HASH", (file_hash,))

        if existing:
            existing_id = str(existing["id"])
            has_blob = bool(existing["has_blob"])

            if has_blob:
                logging.info(f"Полный дубликат (есть и в source_files, и в source_file_blobs): {filename} ({existing_id})")
                # Перемещаем дубликат в подпапку duplicates буфера, чтобы очистить input_dir
                dup_dir = os.path.join(temp_dir, "duplicates")
                _, dup_path = build_uuid_dest_path(dup_dir, filename, str(uuid.uuid4()))
                shutil.move(src_path, dup_path)
                continue

            # Запись в source_files есть, а в source_file_blobs отсутствует — дозаполняем BLOB!
            try:
                file_mime = magic.from_file(src_path, mime=True)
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

        status_code, reason = validate_file(src_path, file_hash, conn)
        status_id = get_status_id(conn, 'source_files', status_code)

        blob_payload = None
        if status_code == STATUS_READY:
            file_mime = magic.from_file(src_path, mime=True)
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

            shutil.move(src_path, temp_path)
            logging.info(f"Индексирован: {filename} -> {uuid_filename} (Статус: {status_code})")
            time.sleep(0.05)
        except Exception as e:
            logging.error(f"Ошибка при индексации/перемещении {filename}: {e}")
            time.sleep(0.5)
            continue


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, force=True)
    with get_conn(VAULT_PROJECT) as conn:
        index_files(conn, DEFAULT_INPUT_DIR, DEFAULT_TEMP_DIR)
    logging.info("Индексация завершена успешно.")
