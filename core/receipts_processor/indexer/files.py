import hashlib
import io
import os
import shutil
import zlib

from PIL import Image
from pypdf import PdfReader

from core.db_utils.db_access import db_fetch_val
from receipts_processor.config import (
    STATUS_READY,
    STATUS_REJECTED,
    STATUS_UNREADABLE,
    VALID_EXTENSIONS,
)

SUPPORTED_IMAGES = {"image/jpeg", "image/png", "image/webp"}
SUPPORTED_DOCS = {"application/pdf"}


def validate_file(file_path: str, file_hash: str, file_mime: str, conn) -> tuple[str, str | None]:
    try:
        if not file_path.lower().endswith(VALID_EXTENSIONS):
            return STATUS_REJECTED, f"Unsupported extension: {os.path.splitext(file_path)[1]}"
        if db_fetch_val(conn, "CHECK_FINISHED_BY_HASH", (file_hash,)):
            return STATUS_REJECTED, "Global Duplicate"
        if os.path.getsize(file_path) == 0:
            return STATUS_REJECTED, "Empty file"
        if file_mime not in SUPPORTED_IMAGES and file_mime not in SUPPORTED_DOCS:
            return STATUS_REJECTED, f"Unsupported MIME-type: {file_mime}"
        if file_mime in SUPPORTED_IMAGES:
            with Image.open(file_path) as img:
                if img.width < 400 or img.height < 400:
                    return STATUS_REJECTED, "Low Resolution"
        if file_mime in SUPPORTED_DOCS:
            if PdfReader(file_path).is_encrypted:
                return STATUS_REJECTED, "Locked PDF"
        return STATUS_READY, None
    except Exception as exc:
        return STATUS_UNREADABLE, f"Parser crash: {type(exc).__name__} - {exc}"


def calculate_hash(file_path: str) -> str:
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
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
    """Сжимает файл для сохранения в processing.source_file_blobs."""
    original_size = os.path.getsize(file_path)
    if file_mime in SUPPORTED_IMAGES:
        with Image.open(file_path) as img:
            if img.mode != "RGB":
                img = img.convert("RGB")
            max_side = 1600
            if max(img.width, img.height) > max_side:
                img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=75, optimize=True)
            compressed_data = buf.getvalue()
            stored_mime = "image/jpeg"
    else:
        with open(file_path, "rb") as f:
            compressed_data = zlib.compress(f.read(), level=6)
        stored_mime = file_mime or "application/octet-stream"

    compressed_size = len(compressed_data)
    ratio = round((1 - (compressed_size / original_size)) * 100, 2) if original_size > 0 else 0.00
    return compressed_data, stored_mime, original_size, compressed_size, min(ratio, 999.99)


def collect_receipt_files(input_dir: str) -> list[tuple[str, str, bool]]:
    """Собирает файлы из input_dir и подпапки Important."""
    collected: list[tuple[str, str, bool]] = []
    zones = [(input_dir, False), (os.path.join(input_dir, "Important"), True)]
    for folder, is_important in zones:
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            full_path = os.path.join(folder, name)
            if os.path.isfile(full_path) and not name.startswith(".") and name.lower().endswith(VALID_EXTENSIONS):
                collected.append((os.path.abspath(full_path), name, is_important))
    return collected


def transfer_to_working_dir(src_path: str, dest_path: str, is_important: bool) -> None:
    """Копирует важный файл (оставляя оригинал) или перемещает обычный файл."""
    if is_important:
        shutil.copy2(src_path, dest_path)
    else:
        shutil.move(src_path, dest_path)
